#!/usr/bin/env python3
"""
Kamishibai (紙芝居) 30-second animated watercolor picture-card theater renderer.

Original characters:
  - 紗夜 (Sayo): cool, quiet dark-haired young woman with a soft heart
  - もち (Mochi): fluffy silver-white kitten with a red cord collar and brass bell

Renders a 1280x720, 24 fps, 30.0-second H.264/AAC MP4 saved beside this script
as `output.mp4`, using only the Python standard library, Pillow, NumPy, and ffmpeg.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Global Video & Stage Constants
# ---------------------------------------------------------------------------

W, H = 1280, 720
FPS = 24
DURATION = 30.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 720 frames
SAMPLE_RATE = 44100

# Inner kamishibai card viewport (centered symmetrically inside wooden theater)
WIN_X, WIN_Y = 156, 42
WIN_W, WIN_H = 968, 532

# Supersampled card resolution (2x for smooth watercolor ink lines)
CW2, CH2 = WIN_W * 2, WIN_H * 2

# Cross-version Pillow constants
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
TRANSFORM_PERSPECTIVE = getattr(Image, "Transform", Image).PERSPECTIVE

OUT_PATH = Path(__file__).resolve().parent / "output.mp4"

# Verified macOS Japanese / CJK font search order
FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/AquaKana.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc",
    "/System/Library/Fonts/Hiragino Maru Gothic ProN.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]

# Timeline specification (exact 30.00 seconds)
OPEN_END = 2.20
DOOR_OPEN_START = 0.92
DOOR_OPEN_END = 2.15

# 6 cards with 0.75s slide-pull transitions between consecutive cards
# Tuple: (card_idx, enter_start, hold_end, pull_end)
# Card 0 is already seated behind the doors from t=0.00
CARD_TIMINGS = [
    (0, 0.00, 6.20, 6.95),
    (1, 6.20, 11.15, 11.90),
    (2, 11.15, 16.10, 16.85),
    (3, 16.10, 20.95, 21.70),
    (4, 20.95, 25.30, 26.05),
    (5, 25.30, 28.55, 30.00),
]

DOOR_CLOSE_START = 28.55
DOOR_CLOSE_END = 29.55

# Narration captions & red hanko stamp glyphs
OPENING_CAPTION = ("序", ["紙芝居「紗夜ともち」 ── さあ、はじまりはじまり。"])
CARD_CAPTIONS: List[Tuple[str, List[str]]] = [
    (
        "一",
        [
            "無口で涼しげな紗夜さんの前に、",
            "ふわふわの白い子猫・もちがちょこんと座りました。",
        ],
    ),
    (
        "二",
        [
            "表情ひとつ変えないまま、紗夜さんの手は",
            "とてもやさしく、もちの頭をなで続けます。",
        ],
    ),
    (
        "三",
        [
            "「……ここか」と小さくつぶやき、あごの下をくすぐれば、",
            "小さな鈴が揺れて、ごろごろが止まりません。",
        ],
    ),
    (
        "四",
        [
            "陽だまりのひざの上でふみふみするもちを、",
            "紗夜さんは宝物のようにそっと見守ります。",
        ],
    ),
    (
        "五",
        [
            "すやすや眠る丸い背中を見つめて、",
            "紗夜さんは誰にも見せない笑顔をこぼしました。",
        ],
    ),
    (
        "六",
        [
            "あたたかい午後の静かな時間は、まだまだ続きます。",
            "── 紙芝居「紗夜ともち」 おしまい。",
        ],
    ),
]


# ---------------------------------------------------------------------------
# Utilities: Math, Easing, Fonts, Blitting, Perspective
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    u = 1.0 - t
    return 1.0 - u * u * u


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    if t < 0.5:
        return 4.0 * t * t * t
    u = -2.0 * t + 2.0
    return 1.0 - (u * u * u) / 2.0


def pull_curve(u: float) -> float:
    """Authentic kamishibai card slide-pull motion: gentle tug then brisk smooth pull."""
    u = clamp(u, 0.0, 1.0)
    if u < 0.14:
        # Storyteller pinches the card edge and nudges it slightly
        return 0.022 * smoothstep(u / 0.14)
    p = (u - 0.14) / 0.86
    # Smooth brisk slide out to the right
    eased = p * p * (2.6 - 1.6 * p) if p < 0.55 else 1.0 - (1.0 - p) ** 2.4 * 1.15
    # Blend smoothly to guarantee exact monotonicity and 0.022 -> 1.0 endpoints
    t = smoothstep(p)
    accel = p ** 1.35
    val = 0.55 * t + 0.45 * accel
    _ = eased
    return 0.022 + 0.978 * clamp(val, 0.0, 1.0)


_FONT_CACHE: Dict[Tuple[int, bool], ImageFont.FreeTypeFont] = {}


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    indices = [2, 1, 0] if bold else [0, 1]
    for path in FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        for idx in indices:
            try:
                f = ImageFont.truetype(path, size=size, index=idx)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                continue
        try:
            f = ImageFont.truetype(path, size=size)
            _FONT_CACHE[key] = f
            return f
        except Exception:
            continue
    return ImageFont.load_default()


def find_ffmpeg() -> str:
    for candidate in (
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/usr/bin/ffmpeg",
    ):
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise RuntimeError("ffmpeg executable not found on PATH or standard macOS paths.")


def blit_rgba(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    """Safely alpha-composite RGBA `src` onto RGBA `dst` at arbitrary (possibly negative) `(x, y)`."""
    dw, dh = dst.size
    sw, sh = src.size
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(dw, x + sw)
    y1 = min(dh, y + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sx0 = x0 - x
    sy0 = y0 - y
    sx1 = sx0 + (x1 - x0)
    sy1 = sy0 + (y1 - y0)
    crop = src if (sx0 == 0 and sy0 == 0 and sx1 == sw and sy1 == sh) else src.crop((sx0, sy0, sx1, sy1))
    dst.alpha_composite(crop, (x0, y0))


def fade_rgba(img: Image.Image, alpha_scale: float) -> Image.Image:
    alpha_scale = clamp(alpha_scale, 0.0, 1.0)
    if alpha_scale >= 0.999:
        return img
    arr = np.array(img, dtype=np.uint8)
    arr[:, :, 3] = (arr[:, :, 3].astype(np.float32) * alpha_scale).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def find_perspective_coeffs(
    dst_pts: Sequence[Tuple[float, float]],
    src_pts: Sequence[Tuple[float, float]],
) -> Tuple[float, ...]:
    """Compute 8 perspective transform coefficients mapping destination (X, Y) -> source (x, y)."""
    mat = []
    rhs = []
    for (X, Y), (x, y) in zip(dst_pts, src_pts):
        mat.append([X, Y, 1.0, 0.0, 0.0, 0.0, -x * X, -x * Y])
        rhs.append(x)
        mat.append([0.0, 0.0, 0.0, X, Y, 1.0, -y * X, -y * Y])
        rhs.append(y)
    A = np.asarray(mat, dtype=np.float64)
    B = np.asarray(rhs, dtype=np.float64)
    res = np.linalg.solve(A, B)
    return tuple(float(v) for v in res)


# ---------------------------------------------------------------------------
# Procedural Textures: Washi Paper & Japanese Cedar Wood
# ---------------------------------------------------------------------------


def smooth_noise_2d(
    h: int,
    w: int,
    grid_h: int,
    grid_w: int,
    rng: np.random.Generator,
) -> np.ndarray:
    small = rng.random((grid_h, grid_w), dtype=np.float32)
    img = Image.fromarray((small * 255.0).astype(np.uint8), mode="L")
    up = img.resize((w, h), RESAMPLE_BILINEAR)
    return np.asarray(up, dtype=np.float32) / 255.0


def build_washi_texture(w: int, h: int, seed: int = 101) -> Tuple[np.ndarray, Image.Image]:
    """Create warm Japanese washi paper multiplicative grain (float32 [0.85..1.02]) and subtle overlay."""
    rng = np.random.default_rng(seed)
    n1 = smooth_noise_2d(h, w, 12, 18, rng)
    n2 = smooth_noise_2d(h, w, 45, 72, rng)
    n3 = smooth_noise_2d(h, w, 140, 220, rng)
    fine = rng.normal(0.0, 0.016, size=(h, w)).astype(np.float32)

    # Organic horizontal & subtle diagonal kozo (mulberry) paper fibers
    fib_img = Image.new("L", (w, h), 128)
    fd = ImageDraw.Draw(fib_img)
    for _ in range(260):
        fx = float(rng.uniform(0, w))
        fy = float(rng.uniform(0, h))
        ang = float(rng.uniform(-0.45, 0.45) + (0.0 if rng.random() < 0.72 else math.pi * 0.5))
        ln = float(rng.uniform(14, 52))
        col = int(rng.integers(106, 152))
        fd.line(
            [(fx, fy), (fx + math.cos(ang) * ln, fy + math.sin(ang) * ln)],
            fill=col,
            width=1,
        )
    fib_img = fib_img.filter(ImageFilter.GaussianBlur(radius=0.6))
    fibers = (np.asarray(fib_img, dtype=np.float32) - 128.0) / 255.0

    # Gentle warm tea-paper edge vignette
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1, w - 1) - 0.5) * 2.0
    ny = (yy / max(1, h - 1) - 0.5) * 2.0
    rad = np.sqrt(nx * nx * 0.92 + ny * ny * 1.05)
    vig = np.clip((rad - 0.76) / 0.65, 0.0, 1.0) ** 1.6

    grain = 0.975 + (n1 - 0.5) * 0.048 + (n2 - 0.5) * 0.036 + (n3 - 0.5) * 0.025 + fine + fibers * 0.14
    r_mul = np.clip(grain - vig * 0.055, 0.80, 1.02)
    g_mul = np.clip(grain - 0.006 - vig * 0.072, 0.78, 1.01)
    b_mul = np.clip(grain - 0.018 - vig * 0.095, 0.74, 1.00)
    mul_rgb = np.stack([r_mul, g_mul, b_mul], axis=-1)

    # Subtle translucent paper texture layer for blending over dynamic sprites
    tint = np.zeros((h, w, 4), dtype=np.uint8)
    tint[:, :, 0] = 246
    tint[:, :, 1] = 236
    tint[:, :, 2] = 216
    alpha_var = np.clip(np.abs(n2 - 0.5) * 26.0 + np.abs(fibers) * 42.0, 0.0, 26.0)
    tint[:, :, 3] = alpha_var.astype(np.uint8)
    return mul_rgb, Image.fromarray(tint, "RGBA")


def apply_washi(img: Image.Image, washi_mul: np.ndarray) -> Image.Image:
    """Multiply warm washi paper grain onto an RGB or RGBA card image."""
    mode = img.mode
    arr = np.asarray(img, dtype=np.float32)
    out = arr.copy()
    out[:, :, :3] = np.clip(arr[:, :, :3] * washi_mul, 0.0, 255.0)
    return Image.fromarray(out.astype(np.uint8), mode=mode)


def make_wood_texture(
    w: int,
    h: int,
    vertical: bool = False,
    seed: int = 7,
    tone: float = 1.0,
) -> Image.Image:
    """Procedural lacquered Japanese cedar/keyaki wood grain."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if vertical:
        u, v = xx, yy
        n_low = smooth_noise_2d(h, w, 10, 28, rng)
        n_hi = smooth_noise_2d(h, w, 30, 110, rng)
    else:
        u, v = yy, xx
        n_low = smooth_noise_2d(h, w, 28, 10, rng)
        n_hi = smooth_noise_2d(h, w, 110, 30, rng)

    # Wood rings with organic distortion
    rings = np.sin((u * 0.17 + n_low * 9.5 + np.sin(v * 0.011) * 2.2))
    rings = 0.5 + 0.5 * rings
    grain = np.clip(0.58 * rings + 0.28 * n_hi + 0.14 * n_low, 0.0, 1.0)
    fine = rng.normal(0.0, 0.015, size=(h, w)).astype(np.float32)
    grain = np.clip(grain + fine, 0.0, 1.0)

    # Warm rich cedar lacquer palette: dark walnut-cedar to warm amber-keyaki
    r = (66.0 + grain * 66.0) * tone
    g = (38.0 + grain * 44.0) * tone
    b = (21.0 + grain * 24.0) * tone
    rgb = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)], axis=-1).astype(np.uint8)
    return Image.fromarray(rgb, "RGB")


# ---------------------------------------------------------------------------
# Watercolor & Ink Illustration Primitives (Operates smoothly at 2x Scale)
# ---------------------------------------------------------------------------


def bezier_quad(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int = 20,
) -> List[Tuple[float, float]]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def bezier_cubic(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    steps: int = 24,
) -> List[Tuple[float, float]]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (
            mt**3 * p0[0]
            + 3.0 * mt**2 * t * p1[0]
            + 3.0 * mt * t**2 * p2[0]
            + t**3 * p3[0]
        )
        y = (
            mt**3 * p0[1]
            + 3.0 * mt**2 * t * p1[1]
            + 3.0 * mt * t**2 * p2[1]
            + t**3 * p3[1]
        )
        pts.append((x, y))
    return pts


def catmull_rom(
    pts: Sequence[Tuple[float, float]],
    closed: bool = True,
    steps: int = 8,
) -> List[Tuple[float, float]]:
    n = len(pts)
    if n < 3:
        return list(pts)
    out: List[Tuple[float, float]] = []
    count = n if closed else n - 1
    for i in range(count):
        if closed:
            p0 = pts[(i - 1) % n]
            p1 = pts[i % n]
            p2 = pts[(i + 1) % n]
            p3 = pts[(i + 2) % n]
        else:
            p0 = pts[max(0, i - 1)]
            p1 = pts[i]
            p2 = pts[min(n - 1, i + 1)]
            p3 = pts[min(n - 1, i + 2)]
        for s in range(steps):
            t = s / steps
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    if not closed:
        out.append(pts[-1])
    return out


def draw_brush_curve(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    color: Tuple[int, int, int, int],
    w_start: float,
    w_mid: float,
    w_end: float,
) -> None:
    """Draw a smooth variable-width ink brush stroke."""
    if len(pts) < 2:
        return
    # Resample evenly by arc length for smooth circles
    dense: List[Tuple[float, float]] = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        dist = math.hypot(x1 - x0, y1 - y0)
        segs = max(1, int(math.ceil(dist / 1.8)))
        for s in range(segs):
            u = s / segs
            dense.append((x0 + (x1 - x0) * u, y0 + (y1 - y0) * u))
    dense.append(pts[-1])
    total = max(1, len(dense) - 1)
    for i, (x, y) in enumerate(dense):
        t = i / total
        if t < 0.5:
            w = lerp(w_start, w_mid, smoothstep(t * 2.0))
        else:
            w = lerp(w_mid, w_end, smoothstep((t - 0.5) * 2.0))
        r = max(0.6, w * 0.5)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def draw_ink_outline(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    color: Tuple[int, int, int, int] = (54, 42, 36, 235),
    width: int = 4,
    closed: bool = True,
) -> None:
    if len(pts) < 2:
        return
    p = list(pts)
    if closed:
        p.append(p[0])
    draw.line(p, fill=color, width=width, joint="curve")
    if not closed:
        r = width * 0.45
        for ex, ey in (p[0], p[-1]):
            draw.ellipse((ex - r, ey - r, ex + r, ey + r), fill=color)


def draw_soft_wash(
    canvas: Image.Image,
    bbox: Tuple[float, float, float, float],
    color: Tuple[int, int, int, int],
    blur: float = 18.0,
    shape: str = "ellipse",
    poly: Optional[Sequence[Tuple[float, float]]] = None,
) -> None:
    """Paint a translucent watercolor glow/wash cleanly onto a cropped scratch layer."""
    cw, ch = canvas.size
    if poly is not None and len(poly) >= 3:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
    else:
        bx0, by0, bx1, by1 = bbox
    pad = int(math.ceil(blur * 2.6)) + 4
    x0 = max(0, int(math.floor(bx0)) - pad)
    y0 = max(0, int(math.floor(by0)) - pad)
    x1 = min(cw, int(math.ceil(bx1)) + pad)
    y1 = min(ch, int(math.ceil(by1)) + pad)
    if x1 <= x0 or y1 <= y0:
        return
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    if poly is not None and len(poly) >= 3:
        shifted = [(px - x0, py - y0) for px, py in poly]
        ld.polygon(shifted, fill=color)
    elif shape == "rect":
        ld.rectangle((bx0 - x0, by0 - y0, bx1 - x0, by1 - y0), fill=color)
    else:
        ld.ellipse((bx0 - x0, by0 - y0, bx1 - x0, by1 - y0), fill=color)
    if blur > 0.3:
        layer = layer.filter(ImageFilter.GaussianBlur(radius=blur))
    canvas.alpha_composite(layer, (x0, y0))


def paint_watercolor_poly(
    canvas: Image.Image,
    pts: Sequence[Tuple[float, float]],
    base_rgba: Tuple[int, int, int, int],
    shade_rgba: Optional[Tuple[int, int, int, int]] = None,
    highlight_rgba: Optional[Tuple[int, int, int, int]] = None,
    outline_rgba: Optional[Tuple[int, int, int, int]] = (56, 44, 38, 225),
    outline_w: int = 4,
    shade_dir: Tuple[float, float] = (0.35, 0.45),
    smooth_closed: bool = True,
) -> None:
    """Paint a richly shaded watercolor shape with gentle internal gradient & sumi outline."""
    if len(pts) < 3:
        return
    curve = catmull_rom(pts, closed=True, steps=8) if smooth_closed else list(pts)
    xs = [p[0] for p in curve]
    ys = [p[1] for p in curve]
    cw, ch = canvas.size
    pad = max(12, outline_w * 3)
    x0 = max(0, int(math.floor(min(xs))) - pad)
    y0 = max(0, int(math.floor(min(ys))) - pad)
    x1 = min(cw, int(math.ceil(max(xs))) + pad)
    y1 = min(ch, int(math.ceil(max(ys))) + pad)
    if x1 <= x0 or y1 <= y0:
        return
    lw, lh = x1 - x0, y1 - y0
    shifted = [(px - x0, py - y0) for px, py in curve]

    # Mask
    mask = Image.new("L", (lw, lh), 0)
    ImageDraw.Draw(mask).polygon(shifted, fill=255)

    # Fill layer with watercolor directional shading & subtle pigment pooling
    fill_img = Image.new("RGBA", (lw, lh), base_rgba)
    fd = ImageDraw.Draw(fill_img, "RGBA")
    if shade_rgba is not None:
        sx = lw * (0.5 + shade_dir[0])
        sy = lh * (0.5 + shade_dir[1])
        rad_x = max(16.0, lw * 0.62)
        rad_y = max(16.0, lh * 0.62)
        sh_layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        ImageDraw.Draw(sh_layer, "RGBA").ellipse(
            (sx - rad_x, sy - rad_y, sx + rad_x, sy + rad_y),
            fill=shade_rgba,
        )
        sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=max(6.0, min(lw, lh) * 0.16)))
        fill_img.alpha_composite(sh_layer)
    if highlight_rgba is not None:
        hx = lw * (0.5 - shade_dir[0] * 0.85)
        hy = lh * (0.5 - shade_dir[1] * 0.85)
        rad_x = max(14.0, lw * 0.45)
        rad_y = max(14.0, lh * 0.45)
        hi_layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
        ImageDraw.Draw(hi_layer, "RGBA").ellipse(
            (hx - rad_x, hy - rad_y, hx + rad_x, hy + rad_y),
            fill=highlight_rgba,
        )
        hi_layer = hi_layer.filter(ImageFilter.GaussianBlur(radius=max(5.0, min(lw, lh) * 0.14)))
        fill_img.alpha_composite(hi_layer)

    # Subtle watercolor edge bloom (inner darkened rim)
    edge_blur = mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, min(lw, lh) * 0.03)))
    m_arr = np.asarray(mask, dtype=np.float32) / 255.0
    e_arr = np.asarray(edge_blur, dtype=np.float32) / 255.0
    rim = np.clip(m_arr - e_arr, 0.0, 1.0) * 0.22
    f_arr = np.asarray(fill_img, dtype=np.float32)
    f_arr[:, :, :3] = np.clip(f_arr[:, :, :3] * (1.0 - rim[:, :, None]), 0.0, 255.0)
    f_arr[:, :, 3] = np.clip(f_arr[:, :, 3] * m_arr, 0.0, 255.0)
    fill_img = Image.fromarray(f_arr.astype(np.uint8), "RGBA")
    canvas.alpha_composite(fill_img, (x0, y0))

    if outline_rgba is not None and outline_w > 0:
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw_ink_outline(draw, curve, color=outline_rgba, width=outline_w, closed=True)
    _ = fd


def render_sprite_2x(
    x1: int,
    y1: int,
    w1: int,
    h1: int,
    draw_fn: Callable[[Image.Image, float, float], None],
) -> Tuple[int, int, Image.Image]:
    """
    Render a 2x-supersampled sprite aligned exactly to 1x card rectangle (x1, y1, w1, h1).
    `draw_fn(img2, ox, oy)` receives shifts `ox = -x1*2`, `oy = -y1*2` so card-space 2x coords
    `(px, py)` map directly to `(px + ox, py + oy)` inside the sprite!
    """
    img2 = Image.new("RGBA", (w1 * 2, h1 * 2), (0, 0, 0, 0))
    draw_fn(img2, float(-x1 * 2), float(-y1 * 2))
    return x1, y1, img2.resize((w1, h1), RESAMPLE_LANCZOS)


# ---------------------------------------------------------------------------
# Original Character Renderers: 紗夜 (Sayo) & もち (Mochi) (at 2x Card Scale)
# ---------------------------------------------------------------------------

INK = (54, 42, 38, 232)
INK_SOFT = (74, 58, 52, 185)
HAIR_BASE = (36, 40, 56, 255)
HAIR_SHADE = (22, 24, 36, 170)
HAIR_HI = (84, 96, 126, 115)
SKIN_BASE = (250, 231, 214, 255)
SKIN_SHADE = (228, 192, 168, 130)
SKIN_HI = (255, 244, 234, 110)
CARDIGAN_BASE = (78, 96, 86, 255)
CARDIGAN_SHADE = (50, 65, 58, 155)
CARDIGAN_HI = (114, 134, 120, 105)
KNIT_CREAM = (242, 233, 216, 255)
KNIT_SHADE = (212, 198, 178, 130)
SKIRT_BASE = (128, 69, 64, 255)
SKIRT_SHADE = (88, 44, 42, 160)
RIBBON_RED = (196, 68, 58, 255)
RIBBON_SHADE = (142, 40, 34, 165)

MOCHI_WHITE = (252, 249, 243, 255)
MOCHI_SILVER = (204, 213, 224, 145)
MOCHI_SILVER_DEEP = (168, 179, 196, 165)
MOCHI_EAR_PINK = (239, 184, 184, 220)
MOCHI_NOSE_PINK = (232, 158, 162, 255)
MOCHI_EYE_GOLD = (218, 154, 58, 255)
MOCHI_EYE_GLOW = (248, 210, 116, 220)
BELL_GOLD = (238, 196, 94, 255)


def draw_sayo_eyes(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    facing: float = 0.25,
    blink: float = 0.0,
    look_x: float = 0.0,
    look_y: float = 0.25,
    soft: bool = False,
) -> None:
    """Draw Sayo's cool slate-teal eyes + calm eyebrows (supports open / half / closed states)."""
    draw = ImageDraw.Draw(img, "RGBA")
    # Horizontal eye offsets adjusted for gentle 3/4 turn (`facing > 0` looks right)
    eye_y = cy + 6.0 * s
    left_x = cx - (31.0 - facing * 14.0) * s
    right_x = cx + (31.0 + facing * 8.0) * s
    left_w = 24.0 * s * (1.0 - max(0.0, -facing) * 0.22)
    right_w = 24.0 * s * (1.0 - max(0.0, facing) * 0.22)

    for ex, ew, side in ((left_x, left_w, -1), (right_x, right_w, 1)):
        # Delicate calm eyebrow
        by = eye_y - (22.0 if not soft else 24.5) * s
        brow_pts = bezier_quad(
            (ex - ew * 0.56, by + (1.5 if soft else 2.2) * s),
            (ex + side * 2.0 * s, by - (2.8 if soft else 1.2) * s),
            (ex + ew * 0.56, by + (2.5 if soft else 1.8) * s),
            steps=14,
        )
        draw_brush_curve(draw, brow_pts, (42, 46, 62, 225), 2.2 * s, 3.8 * s, 1.8 * s)

        if blink >= 0.85:
            # Gently curved closed lashes
            arch = -3.5 * s if soft else 4.2 * s
            lid = bezier_quad(
                (ex - ew * 0.54, eye_y + 1.0 * s),
                (ex, eye_y + arch),
                (ex + ew * 0.54, eye_y + 1.5 * s),
                steps=16,
            )
            draw_brush_curve(draw, lid, (34, 34, 46, 240), 2.8 * s, 5.2 * s, 2.4 * s)
            continue

        # Open or half-lidded cool almond eye
        openness = 1.0 - blink * 0.62
        eh = (16.5 if not soft else 14.8) * s * openness

        # Soft sclera shape
        sclera_pts = [
            (ex - ew * 0.52, eye_y + 0.5 * s),
            (ex - ew * 0.16, eye_y - eh * 0.62),
            (ex + ew * 0.22, eye_y - eh * 0.58),
            (ex + ew * 0.52, eye_y + 0.8 * s),
            (ex + ew * 0.18, eye_y + eh * 0.55),
            (ex - ew * 0.22, eye_y + eh * 0.52),
        ]
        sclera_smooth = catmull_rom(sclera_pts, closed=True, steps=6)
        draw.polygon(sclera_smooth, fill=(252, 250, 246, 250))

        # Cool slate-teal iris with subtle depth gradient
        ix = ex + look_x * ew * 0.22
        iy = eye_y + look_y * eh * 0.22
        irx = ew * 0.30
        iry = min(eh * 0.56, irx * 1.12)
        draw.ellipse((ix - irx, iy - iry, ix + irx, iy + iry), fill=(76, 108, 118, 255))
        # Upper cool shadow inside iris
        draw.pieslice(
            (ix - irx, iy - iry, ix + irx, iy + iry),
            start=185,
            end=355,
            fill=(44, 64, 76, 200),
        )
        # Luminous lower sage-aqua crescent
        draw.ellipse(
            (ix - irx * 0.64, iy + iry * 0.05, ix + irx * 0.64, iy + iry * 0.82),
            fill=(128, 168, 174, 215),
        )
        # Calm pupil
        pr = irx * 0.42
        draw.ellipse((ix - pr, iy - pr * 1.05, ix + pr, iy + pr * 0.95), fill=(28, 36, 48, 245))
        # Twin crisp catchlights
        c1 = max(1.8, 3.0 * s)
        draw.ellipse((ix - irx * 0.48, iy - iry * 0.48, ix - irx * 0.48 + c1 * 1.5, iy - iry * 0.48 + c1 * 1.4), fill=(255, 255, 252, 245))
        c2 = max(1.2, 1.8 * s)
        draw.ellipse((ix + irx * 0.20, iy + iry * 0.24, ix + irx * 0.20 + c2 * 1.3, iy + iry * 0.24 + c2 * 1.3), fill=(255, 253, 245, 210))

        # Upper eyelid skin mask (keeps cool heavy-lidded poise)
        lid_top = bezier_quad(
            (ex - ew * 0.56, eye_y - eh * 0.05),
            (ex, eye_y - eh * 0.85),
            (ex + ew * 0.58, eye_y + eh * 0.02),
            steps=16,
        )
        draw_brush_curve(draw, lid_top, (30, 32, 44, 245), 3.0 * s, 6.2 * s, 3.8 * s)
        # Delicate crease above eyelid
        crease = bezier_quad(
            (ex - ew * 0.36, eye_y - eh * 0.72 - 3.0 * s),
            (ex, eye_y - eh * 1.05 - 3.2 * s),
            (ex + ew * 0.36, eye_y - eh * 0.65 - 2.4 * s),
            steps=12,
        )
        draw_brush_curve(draw, crease, (152, 118, 102, 125), 1.0 * s, 1.8 * s, 1.0 * s)
        # Subtle lower lash shadow
        lower = bezier_quad(
            (ex - ew * 0.35, eye_y + eh * 0.48),
            (ex, eye_y + eh * 0.58),
            (ex + ew * 0.36, eye_y + eh * 0.46),
            steps=12,
        )
        draw_brush_curve(draw, lower, (96, 76, 70, 140), 1.0 * s, 1.8 * s, 1.0 * s)


def draw_sayo_mouth(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    facing: float = 0.25,
    mood: str = "deadpan",
) -> None:
    """Draw Sayo's mouth: 'deadpan', 'soft', or 'secret_smile'."""
    draw = ImageDraw.Draw(img, "RGBA")
    mx = cx + facing * 13.0 * s
    my = cy + 44.0 * s
    if mood == "deadpan":
        pts = bezier_quad(
            (mx - 10.5 * s, my + 0.5 * s),
            (mx, my + 1.2 * s),
            (mx + 10.5 * s, my - 0.3 * s),
            steps=12,
        )
        draw_brush_curve(draw, pts, (124, 78, 72, 220), 1.6 * s, 2.8 * s, 1.5 * s)
    elif mood == "soft":
        pts = bezier_quad(
            (mx - 11.5 * s, my - 0.5 * s),
            (mx, my + 3.6 * s),
            (mx + 12.0 * s, my - 1.5 * s),
            steps=14,
        )
        draw_brush_curve(draw, pts, (138, 82, 76, 225), 1.7 * s, 3.0 * s, 1.6 * s)
    else:  # secret_smile
        # Gentle heartfelt curved smile + tiny soft lower lip shadow
        pts = bezier_quad(
            (mx - 15.5 * s, my - 2.6 * s),
            (mx, my + 7.2 * s),
            (mx + 16.0 * s, my - 3.6 * s),
            steps=16,
        )
        draw_brush_curve(draw, pts, (148, 82, 76, 235), 2.0 * s, 3.4 * s, 2.0 * s)
        draw_soft_wash(
            img,
            (mx - 10.0 * s, my + 3.0 * s, mx + 10.0 * s, my + 11.0 * s),
            (236, 160, 152, 75),
            blur=4.0 * s,
        )


def draw_sayo_bust(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    facing: float = 0.25,
    blush: float = 0.25,
    draw_eyes: bool = True,
    draw_mouth: bool = True,
    blink: float = 0.0,
    look_x: float = 0.15,
    look_y: float = 0.25,
    mood: str = "deadpan",
    soft_eyes: bool = False,
    show_skirt: bool = False,
    head_tilt_deg: float = 0.0,
) -> None:
    """
    Paint 紗夜 (Sayo) — original cool dark-haired young woman in a sage cardigan,
    cream turtleneck, and crimson hair pin. Anchor (cx, cy) is head center in 2x coords.
    """
    # Optional slight tilt by drawing on local rotated canvas if tilted significantly
    if abs(head_tilt_deg) > 0.5:
        # Keep simple: apply mild head shift & curve shear for organic posture
        pass
    tilt = math.radians(head_tilt_deg)
    dx_t = math.sin(tilt) * 14.0 * s

    # 1. Flowing back indigo-black hair behind shoulders
    back_hair = [
        (cx - 88 * s, cy - 30 * s),
        (cx - 106 * s, cy + 70 * s),
        (cx - 118 * s, cy + 185 * s),
        (cx - 90 * s, cy + 250 * s),
        (cx - 35 * s, cy + 258 * s),
        (cx + 42 * s, cy + 252 * s),
        (cx + 96 * s, cy + 230 * s),
        (cx + 104 * s, cy + 130 * s),
        (cx + 90 * s, cy - 18 * s),
        (cx + 58 * s, cy - 88 * s),
        (cx, cy - 106 * s),
        (cx - 60 * s, cy - 88 * s),
    ]
    paint_watercolor_poly(
        img,
        back_hair,
        HAIR_BASE,
        shade_rgba=HAIR_SHADE,
        highlight_rgba=HAIR_HI,
        outline_rgba=INK,
        outline_w=max(2, int(4 * s)),
        shade_dir=(-0.3, 0.4),
    )

    # 2. Torso: Cozy sage-charcoal knit cardigan + cream turtleneck + optional terracotta skirt
    sh_y = cy + 108 * s
    if show_skirt:
        skirt = [
            (cx - 135 * s, sh_y + 185 * s),
            (cx + 145 * s, sh_y + 185 * s),
            (cx + 210 * s, sh_y + 340 * s),
            (cx + 120 * s, sh_y + 375 * s),
            (cx - 120 * s, sh_y + 375 * s),
            (cx - 210 * s, sh_y + 340 * s),
        ]
        paint_watercolor_poly(
            img,
            skirt,
            SKIRT_BASE,
            shade_rgba=SKIRT_SHADE,
            highlight_rgba=(168, 102, 92, 95),
            outline_rgba=INK,
            outline_w=max(2, int(4 * s)),
            shade_dir=(0.25, 0.35),
        )
        # Soft skirt pleat lines
        draw_sk = ImageDraw.Draw(img, "RGBA")
        for px in (-95, -42, 18, 78, 132):
            p_line = bezier_quad(
                (cx + px * 0.72 * s, sh_y + 195 * s),
                (cx + px * 0.92 * s, sh_y + 275 * s),
                (cx + px * 1.10 * s, sh_y + 355 * s),
                steps=12,
            )
            draw_brush_curve(draw_sk, p_line, (76, 36, 34, 125), 2.0 * s, 3.2 * s, 2.2 * s)

    # Oversized sage cardigan body & draped sleeves
    cardigan = [
        (cx - 94 * s, sh_y + 14 * s),
        (cx - 134 * s, sh_y + 92 * s),
        (cx - 146 * s, sh_y + 235 * s),
        (cx - 72 * s, sh_y + 262 * s),
        (cx + 76 * s, sh_y + 262 * s),
        (cx + 142 * s, sh_y + 232 * s),
        (cx + 126 * s, sh_y + 88 * s),
        (cx + 90 * s, sh_y + 12 * s),
        (cx + 42 * s, sh_y - 10 * s),
        (cx - 42 * s, sh_y - 10 * s),
    ]
    paint_watercolor_poly(
        img,
        cardigan,
        CARDIGAN_BASE,
        shade_rgba=CARDIGAN_SHADE,
        highlight_rgba=CARDIGAN_HI,
        outline_rgba=INK,
        outline_w=max(2, int(4 * s)),
        shade_dir=(-0.25, 0.45),
    )

    # Cream knit turtleneck V-insert
    sweater_v = [
        (cx - 42 * s, sh_y - 10 * s),
        (cx + 42 * s, sh_y - 10 * s),
        (cx + 28 * s, sh_y + 95 * s),
        (cx + 4 * s, sh_y + 152 * s),
        (cx - 26 * s, sh_y + 95 * s),
    ]
    paint_watercolor_poly(
        img,
        sweater_v,
        KNIT_CREAM,
        shade_rgba=KNIT_SHADE,
        highlight_rgba=(255, 250, 240, 100),
        outline_rgba=INK_SOFT,
        outline_w=max(2, int(3 * s)),
    )

    # Turtleneck collar roll
    collar = [
        (cx - 32 * s, cy + 76 * s),
        (cx + 32 * s, cy + 76 * s),
        (cx + 38 * s, cy + 112 * s),
        (cx, cy + 120 * s),
        (cx - 38 * s, cy + 112 * s),
    ]
    paint_watercolor_poly(
        img,
        collar,
        KNIT_CREAM,
        shade_rgba=KNIT_SHADE,
        outline_rgba=INK,
        outline_w=max(2, int(3.5 * s)),
    )

    # Subtle turtleneck vertical knit ribs + wooden cardigan buttons
    draw = ImageDraw.Draw(img, "RGBA")
    for rx in (-20, -10, 0, 10, 20):
        draw.line(
            [(cx + rx * s, cy + 80 * s), (cx + rx * s, cy + 114 * s)],
            fill=(196, 182, 162, 130),
            width=max(1, int(2 * s)),
        )
    # Cardigan lapel placket & warm wooden buttons
    for b_idx, by_off in enumerate((155, 202)):
        bx = cx + (10 + b_idx * 1) * s
        by = sh_y + by_off * s
        br = 7.5 * s
        draw.ellipse((bx - br, by - br, bx + br, by + br), fill=(138, 94, 62, 245), outline=INK, width=max(1, int(2 * s)))
        draw.ellipse((bx - br * 0.35, by - br * 0.35, bx + br * 0.1, by + br * 0.1), fill=(182, 136, 96, 190))

    # 3. Graceful neck & chin shadow
    neck = [
        (cx - 19 * s, cy + 48 * s),
        (cx + 19 * s, cy + 48 * s),
        (cx + 22 * s, cy + 88 * s),
        (cx - 22 * s, cy + 88 * s),
    ]
    paint_watercolor_poly(
        img,
        neck,
        SKIN_BASE,
        shade_rgba=(216, 176, 152, 175),
        outline_rgba=INK_SOFT,
        outline_w=max(2, int(3 * s)),
        shade_dir=(0.0, -0.45),
    )

    # 4. Head & delicate face contour
    hcx = cx + dx_t
    face_pts = [
        (hcx - 68 * s, cy - 28 * s),
        (hcx - 64 * s, cy + 20 * s),
        (hcx - 42 * s, cy + 56 * s),
        (hcx + facing * 12 * s, cy + 72 * s),  # soft chin
        (hcx + 46 * s, cy + 54 * s),
        (hcx + 66 * s, cy + 18 * s),
        (hcx + 68 * s, cy - 30 * s),
        (hcx + 48 * s, cy - 76 * s),
        (hcx, cy - 88 * s),
        (hcx - 50 * s, cy - 76 * s),
    ]
    paint_watercolor_poly(
        img,
        face_pts,
        SKIN_BASE,
        shade_rgba=SKIN_SHADE,
        highlight_rgba=SKIN_HI,
        outline_rgba=INK,
        outline_w=max(2, int(4 * s)),
        shade_dir=(-0.35, 0.35),
    )

    # Warm delicate watercolor cheek blush
    blush_a = int(clamp(32 + blush * 95, 20, 130))
    draw_soft_wash(
        img,
        (hcx - 56 * s, cy + 16 * s, hcx - 16 * s, cy + 40 * s),
        (238, 154, 146, blush_a),
        blur=10.0 * s,
    )
    draw_soft_wash(
        img,
        (hcx + 16 * s, cy + 16 * s, hcx + 56 * s, cy + 40 * s),
        (238, 154, 146, blush_a),
        blur=10.0 * s,
    )

    # Subtle tiny nose stroke
    draw = ImageDraw.Draw(img, "RGBA")
    nx = hcx + facing * 16.0 * s
    ny = cy + 24.0 * s
    draw_brush_curve(
        draw,
        [(nx, ny - 3.5 * s), (nx + facing * 2.5 * s, ny + 3.0 * s)],
        (168, 128, 112, 165),
        1.2 * s,
        2.2 * s,
        1.2 * s,
    )

    # 5. Eyes & Mouth (optional when rendered via separate animated sprite layers)
    if draw_eyes:
        draw_sayo_eyes(img, hcx, cy, s, facing=facing, blink=blink, look_x=look_x, look_y=look_y, soft=soft_eyes)
    if draw_mouth:
        draw_sayo_mouth(img, hcx, cy, s, facing=facing, mood=mood)

    # 6. Sleek dark-indigo front bangs & cheek-framing locks
    # Left long side lock
    left_lock = [
        (hcx - 76 * s, cy - 42 * s),
        (hcx - 84 * s, cy + 36 * s),
        (hcx - 76 * s, cy + 128 * s),
        (hcx - 56 * s, cy + 158 * s),
        (hcx - 50 * s, cy + 92 * s),
        (hcx - 56 * s, cy + 14 * s),
        (hcx - 56 * s, cy - 42 * s),
    ]
    paint_watercolor_poly(
        img,
        left_lock,
        HAIR_BASE,
        shade_rgba=HAIR_SHADE,
        highlight_rgba=HAIR_HI,
        outline_rgba=INK,
        outline_w=max(2, int(3.5 * s)),
    )

    # Right long side lock
    right_lock = [
        (hcx + 56 * s, cy - 42 * s),
        (hcx + 58 * s, cy + 16 * s),
        (hcx + 52 * s, cy + 96 * s),
        (hcx + 60 * s, cy + 156 * s),
        (hcx + 78 * s, cy + 118 * s),
        (hcx + 84 * s, cy + 32 * s),
        (hcx + 76 * s, cy - 42 * s),
    ]
    paint_watercolor_poly(
        img,
        right_lock,
        HAIR_BASE,
        shade_rgba=HAIR_SHADE,
        highlight_rgba=HAIR_HI,
        outline_rgba=INK,
        outline_w=max(2, int(3.5 * s)),
    )

    # Crown & softly feathered bangs
    bangs = [
        (hcx - 78 * s, cy - 26 * s),
        (hcx - 64 * s, cy - 12 * s),
        (hcx - 46 * s, cy - 18 * s),
        (hcx - 32 * s, cy - 6 * s),
        (hcx - 14 * s, cy - 20 * s),
        (hcx + 2 * s, cy - 4 * s),
        (hcx + 20 * s, cy - 22 * s),
        (hcx + 38 * s, cy - 8 * s),
        (hcx + 56 * s, cy - 18 * s),
        (hcx + 76 * s, cy - 28 * s),
        (hcx + 72 * s, cy - 72 * s),
        (hcx + 34 * s, cy - 100 * s),
        (hcx, cy - 106 * s),
        (hcx - 36 * s, cy - 100 * s),
        (hcx - 72 * s, cy - 72 * s),
    ]
    paint_watercolor_poly(
        img,
        bangs,
        HAIR_BASE,
        shade_rgba=HAIR_SHADE,
        highlight_rgba=HAIR_HI,
        outline_rgba=INK,
        outline_w=max(2, int(3.8 * s)),
        smooth_closed=True,
    )

    # Soft watercolor indigo sheen across crown
    draw_soft_wash(
        img,
        (hcx - 46 * s, cy - 82 * s, hcx + 46 * s, cy - 52 * s),
        (106, 122, 158, 92),
        blur=11.0 * s,
    )

    # Signature original vermilion-red hair clip & tiny brass stud on left temple
    pin_x = hcx - 56 * s
    pin_y = cy - 42 * s
    pin_poly = [
        (pin_x - 22 * s, pin_y - 10 * s),
        (pin_x + 12 * s, pin_y - 18 * s),
        (pin_x + 15 * s, pin_y - 4 * s),
        (pin_x - 19 * s, pin_y + 4 * s),
    ]
    paint_watercolor_poly(
        img,
        pin_poly,
        RIBBON_RED,
        shade_rgba=RIBBON_SHADE,
        highlight_rgba=(242, 134, 118, 120),
        outline_rgba=INK,
        outline_w=max(2, int(2.6 * s)),
        smooth_closed=False,
    )
    draw = ImageDraw.Draw(img, "RGBA")
    draw.ellipse(
        (pin_x + 3 * s, pin_y - 15 * s, pin_x + 11 * s, pin_y - 7 * s),
        fill=(242, 206, 118, 250),
        outline=INK,
        width=max(1, int(1.5 * s)),
    )


def draw_sayo_hand(
    img: Image.Image,
    x: float,
    y: float,
    s: float,
    pose: str = "pet_down",
    with_sleeve: bool = True,
) -> None:
    """Draw Sayo's soft, graceful petting / chin-scratching / resting hand."""
    if pose == "pet_down":
        # Gentle arched palm extending rightwards to pet Mochi's head
        if with_sleeve:
            sleeve = [
                (x - 165 * s, y - 55 * s),
                (x - 36 * s, y - 34 * s),
                (x - 30 * s, y + 32 * s),
                (x - 160 * s, y + 48 * s),
            ]
            paint_watercolor_poly(
                img,
                sleeve,
                CARDIGAN_BASE,
                shade_rgba=CARDIGAN_SHADE,
                highlight_rgba=CARDIGAN_HI,
                outline_rgba=INK,
                outline_w=max(2, int(4 * s)),
            )
            # Soft cream cuff peek
            cuff = [
                (x - 44 * s, y - 28 * s),
                (x - 24 * s, y - 24 * s),
                (x - 20 * s, y + 26 * s),
                (x - 42 * s, y + 28 * s),
            ]
            paint_watercolor_poly(img, cuff, KNIT_CREAM, shade_rgba=KNIT_SHADE, outline_rgba=INK, outline_w=max(2, int(3 * s)))
        hand = [
            (x - 28 * s, y - 20 * s),
            (x + 12 * s, y - 24 * s),
            (x + 56 * s, y - 14 * s),
            (x + 76 * s, y + 4 * s),
            (x + 68 * s, y + 20 * s),
            (x + 42 * s, y + 24 * s),
            (x + 12 * s, y + 22 * s),
            (x - 26 * s, y + 22 * s),
        ]
        paint_watercolor_poly(
            img,
            hand,
            SKIN_BASE,
            shade_rgba=SKIN_SHADE,
            highlight_rgba=SKIN_HI,
            outline_rgba=INK,
            outline_w=max(2, int(3.5 * s)),
        )
        draw = ImageDraw.Draw(img, "RGBA")
        # Gentle finger separation lines
        for dy_f, lx in ((-2, 46), (7, 52), (14, 42)):
            pts = bezier_quad(
                (x + 22 * s, y + dy_f * s),
                (x + (lx - 6) * s, y + (dy_f + 2) * s),
                (x + lx * s, y + (dy_f + 7) * s),
                steps=10,
            )
            draw_brush_curve(draw, pts, (142, 106, 92, 175), 1.4 * s, 2.2 * s, 1.2 * s)

    elif pose == "chin_tickle":
        # Slender fingers curving upward from lower-left to scratch under Mochi's chin
        if with_sleeve:
            sleeve = [
                (x - 190 * s, y + 125 * s),
                (x - 48 * s, y + 22 * s),
                (x - 8 * s, y + 72 * s),
                (x - 140 * s, y + 195 * s),
            ]
            paint_watercolor_poly(
                img,
                sleeve,
                CARDIGAN_BASE,
                shade_rgba=CARDIGAN_SHADE,
                highlight_rgba=CARDIGAN_HI,
                outline_rgba=INK,
                outline_w=max(2, int(4 * s)),
            )
        # Palm & curled fingers gently touching chin
        palm = [
            (x - 44 * s, y + 26 * s),
            (x - 8 * s, y - 6 * s),
            (x + 34 * s, y - 28 * s),
            (x + 56 * s, y - 18 * s),
            (x + 48 * s, y + 6 * s),
            (x + 22 * s, y + 36 * s),
            (x - 16 * s, y + 58 * s),
        ]
        paint_watercolor_poly(
            img,
            palm,
            SKIN_BASE,
            shade_rgba=SKIN_SHADE,
            highlight_rgba=SKIN_HI,
            outline_rgba=INK,
            outline_w=max(2, int(3.5 * s)),
        )
        # Index & middle finger tips raised delicately
        for fx, fy, fw in ((28, -28, 12), (44, -18, 11)):
            tip = [
                (x + (fx - fw) * s, y + (fy + 16) * s),
                (x + (fx - fw * 0.4) * s, y + (fy - 14) * s),
                (x + (fx + fw * 0.6) * s, y + (fy - 10) * s),
                (x + (fx + fw * 0.8) * s, y + (fy + 16) * s),
            ]
            paint_watercolor_poly(
                img,
                tip,
                SKIN_BASE,
                shade_rgba=SKIN_SHADE,
                outline_rgba=INK,
                outline_w=max(2, int(3.0 * s)),
            )

    elif pose == "cup_left" or pose == "cup_right":
        sgn = -1.0 if pose == "cup_left" else 1.0
        hand = [
            (x + sgn * 36 * s, y + 34 * s),
            (x + sgn * 16 * s, y - 22 * s),
            (x - sgn * 12 * s, y - 34 * s),
            (x - sgn * 24 * s, y - 10 * s),
            (x - sgn * 14 * s, y + 24 * s),
            (x + sgn * 12 * s, y + 42 * s),
        ]
        paint_watercolor_poly(
            img,
            hand,
            SKIN_BASE,
            shade_rgba=SKIN_SHADE,
            outline_rgba=INK,
            outline_w=max(2, int(3.2 * s)),
        )


def draw_fluffy_cloud(
    img: Image.Image,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    lobes: int = 12,
    puff: float = 0.08,
    base_rgba: Tuple[int, int, int, int] = MOCHI_WHITE,
    shade_rgba: Tuple[int, int, int, int] = MOCHI_SILVER,
    outline_w: int = 4,
    phase: float = 0.0,
) -> None:
    """Paint a softly scalloped cloud-like fluffy kitten body or head."""
    pts = []
    n = lobes * 2
    for i in range(n):
        ang = (2.0 * math.pi * i) / n + phase
        amp = 1.0 + (puff if i % 2 == 0 else -puff * 0.45)
        pts.append((cx + math.cos(ang) * rx * amp, cy + math.sin(ang) * ry * amp))
    paint_watercolor_poly(
        img,
        pts,
        base_rgba,
        shade_rgba=shade_rgba,
        highlight_rgba=(255, 254, 250, 145),
        outline_rgba=INK,
        outline_w=outline_w,
        shade_dir=(0.25, 0.42),
        smooth_closed=True,
    )


def draw_mochi_tail(
    img: Image.Image,
    bx: float,
    by: float,
    s: float,
    angle_deg: float = 0.0,
    flip_x: bool = False,
) -> None:
    """Draw Mochi's fluffy silver-tipped plume tail rooted at (bx, by)."""
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    sgn = -1.0 if flip_x else 1.0

    def rot(lx: float, ly: float) -> Tuple[float, float]:
        rx = lx * sgn * ca - ly * sa
        ry = lx * sgn * sa + ly * ca
        return (bx + rx * s, by + ry * s)

    pts = [
        rot(-6, 12),
        rot(26, 2),
        rot(62, -24),
        rot(82, -68),
        rot(68, -108),
        rot(44, -104),
        rot(40, -76),
        rot(46, -42),
        rot(18, -14),
        rot(-12, -6),
    ]
    paint_watercolor_poly(
        img,
        pts,
        MOCHI_WHITE,
        shade_rgba=MOCHI_SILVER_DEEP,
        highlight_rgba=(255, 255, 255, 130),
        outline_rgba=INK,
        outline_w=max(2, int(3.8 * s)),
        shade_dir=(0.4, -0.45),
    )


def draw_mochi_ears(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    droop: float = 0.0,
    tilt_deg: float = 0.0,
) -> None:
    """Draw Mochi's fluffy rounded silver-tipped ears with soft pink interiors."""
    rad = math.radians(tilt_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def xform(lx: float, ly: float) -> Tuple[float, float]:
        return (cx + (lx * ca - ly * sa) * s, cy + (lx * sa + ly * ca) * s)

    for side in (-1.0, 1.0):
        # Outer fluffy ear
        d_out = droop * 18.0
        d_down = droop * 16.0
        outer = [
            xform(side * 22, -46),
            xform(side * (56 + d_out), -84 + d_down),
            xform(side * (66 + d_out * 0.8), -44 + d_down * 0.6),
            xform(side * 54, -14),
        ]
        paint_watercolor_poly(
            img,
            outer,
            MOCHI_WHITE,
            shade_rgba=MOCHI_SILVER_DEEP,
            outline_rgba=INK,
            outline_w=max(2, int(3.8 * s)),
            shade_dir=(0.0, -0.55),
        )
        # Soft pink inner ear
        inner = [
            xform(side * 30, -42),
            xform(side * (52 + d_out * 0.85), -70 + d_down * 0.85),
            xform(side * (56 + d_out * 0.6), -40 + d_down * 0.55),
            xform(side * 46, -24),
        ]
        paint_watercolor_poly(
            img,
            inner,
            MOCHI_EAR_PINK,
            shade_rgba=(222, 148, 152, 130),
            outline_rgba=None,
            outline_w=0,
        )


def draw_mochi_face_features(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    eyes: str = "big",
    look_x: float = 0.0,
    look_y: float = 0.0,
    blush: float = 0.35,
    tilt_deg: float = 0.0,
) -> None:
    """Draw Mochi's forehead silver smudges, sparkling eyes (or blissful arcs), pink nose, ω mouth & whiskers."""
    rad = math.radians(tilt_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def pt(lx: float, ly: float) -> Tuple[float, float]:
        return (cx + (lx * ca - ly * sa) * s, cy + (lx * sa + ly * ca) * s)

    # Two soft silver forehead cloud markings
    for mx in (-12.0, 12.0):
        p = pt(mx, -36.0)
        draw_soft_wash(
            img,
            (p[0] - 9 * s, p[1] - 12 * s, p[0] + 9 * s, p[1] + 12 * s),
            (176, 186, 202, 140),
            blur=4.5 * s,
        )

    # Soft pink kitten cheeks
    ba = int(clamp(35 + blush * 105, 25, 145))
    for side in (-1.0, 1.0):
        cp = pt(side * 38.0, 10.0)
        draw_soft_wash(
            img,
            (cp[0] - 16 * s, cp[1] - 11 * s, cp[0] + 16 * s, cp[1] + 11 * s),
            (244, 166, 170, ba),
            blur=7.0 * s,
        )

    draw = ImageDraw.Draw(img, "RGBA")
    for side in (-1.0, 1.0):
        ex, ey = pt(side * 24.5, -2.0)
        if eyes == "big":
            er = 13.5 * s
            # Warm golden-amber kitten eye
            draw.ellipse((ex - er, ey - er * 1.05, ex + er, ey + er * 1.05), fill=MOCHI_EYE_GOLD, outline=INK, width=max(2, int(3.0 * s)))
            draw.ellipse((ex - er * 0.72, ey + er * 0.05, ex + er * 0.72, ey + er * 0.85), fill=MOCHI_EYE_GLOW)
            # Big curious pupil
            px = ex + look_x * er * 0.25
            py = ey + look_y * er * 0.25
            pr = er * 0.62
            draw.ellipse((px - pr, py - pr * 1.05, px + pr, py + pr * 1.05), fill=(36, 28, 26, 250))
            # Sparkling double highlights
            h1 = er * 0.34
            draw.ellipse((px - er * 0.44, py - er * 0.48, px - er * 0.44 + h1 * 1.5, py - er * 0.48 + h1 * 1.5), fill=(255, 255, 254, 250))
            h2 = er * 0.18
            draw.ellipse((px + er * 0.18, py + er * 0.16, px + er * 0.18 + h2 * 1.4, py + er * 0.16 + h2 * 1.4), fill=(255, 252, 240, 225))
        elif eyes == "happy":
            # Joyful upward-curved ^ ^ arcs
            arc = bezier_quad(
                pt(side * 24.5 - 14.0, 2.0),
                pt(side * 24.5, -13.0),
                pt(side * 24.5 + 14.0, 2.0),
                steps=16,
            )
            draw_brush_curve(draw, arc, INK, 2.6 * s, 5.2 * s, 2.6 * s)
        elif eyes == "half":
            # Cozy drowsy kneading half-closed golden eyes
            er = 12.5 * s
            draw.pieslice((ex - er, ey - er, ex + er, ey + er), start=15, end=165, fill=MOCHI_EYE_GOLD, outline=INK, width=max(2, int(2.6 * s)))
            pr = er * 0.50
            draw.pieslice((ex - pr, ey - pr * 0.6, ex + pr, ey + pr * 1.0), start=10, end=170, fill=(38, 28, 26, 245))
            lid = bezier_quad(
                pt(side * 24.5 - 14.5, -2.0),
                pt(side * 24.5, -7.5),
                pt(side * 24.5 + 14.5, -1.5),
                steps=14,
            )
            draw_brush_curve(draw, lid, INK, 2.6 * s, 4.8 * s, 2.6 * s)
        else:  # sleepy (peaceful downward-curved arcs)
            arc = bezier_quad(
                pt(side * 24.5 - 13.0, -3.0),
                pt(side * 24.5, 6.5),
                pt(side * 24.5 + 13.0, -3.0),
                steps=16,
            )
            draw_brush_curve(draw, arc, INK, 2.2 * s, 4.4 * s, 2.2 * s)

    # Tiny pink triangle nose
    n_top_l = pt(-5.0, 9.5)
    n_top_r = pt(5.0, 9.5)
    n_bot = pt(0.0, 15.5)
    draw.polygon([n_top_l, n_top_r, n_bot], fill=MOCHI_NOSE_PINK, outline=INK)

    # Cute ω kitten mouth
    m_l = bezier_quad(pt(-13.0, 20.0), pt(-6.5, 27.0), pt(0.0, 18.0), steps=12)
    m_r = bezier_quad(pt(0.0, 18.0), pt(6.5, 27.0), pt(13.0, 20.0), steps=12)
    draw_brush_curve(draw, m_l, INK, 2.0 * s, 3.2 * s, 2.2 * s)
    draw_brush_curve(draw, m_r, INK, 2.2 * s, 3.2 * s, 2.0 * s)

    # Delicate fine whiskers (3 per cheek)
    for side in (-1.0, 1.0):
        for wy, dy_end in ((6.0, -4.5), (13.0, 1.5), (20.0, 7.5)):
            w_pts = bezier_quad(
                pt(side * 44.0, wy),
                pt(side * 66.0, wy + dy_end * 0.45),
                pt(side * 86.0, wy + dy_end),
                steps=10,
            )
            draw_brush_curve(draw, w_pts, (72, 60, 56, 175), 1.8 * s, 1.5 * s, 0.8 * s)


def draw_mochi_collar(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    bell_swing_deg: float = 0.0,
    draw_bell: bool = True,
) -> None:
    """Draw Mochi's signature vermilion braided collar and tiny golden brass bell."""
    draw = ImageDraw.Draw(img, "RGBA")
    band = bezier_quad(
        (cx - 42 * s, cy - 4 * s),
        (cx, cy + 16 * s),
        (cx + 42 * s, cy - 4 * s),
        steps=18,
    )
    draw_brush_curve(draw, band, INK, 11.5 * s, 13.5 * s, 11.5 * s)
    draw_brush_curve(draw, band, RIBBON_RED, 7.5 * s, 9.5 * s, 7.5 * s)

    if draw_bell:
        rad = math.radians(bell_swing_deg)
        bx = cx + math.sin(rad) * 14.0 * s
        by = cy + 16.0 * s + math.cos(rad) * 4.0 * s
        br = 10.5 * s
        draw.ellipse((bx - br, by - br, bx + br, by + br), fill=BELL_GOLD, outline=INK, width=max(2, int(2.6 * s)))
        # Tiny bell highlight & bottom slit
        draw.ellipse((bx - br * 0.45, by - br * 0.48, bx - br * 0.05, by - br * 0.08), fill=(255, 248, 212, 235))
        draw.line([(bx - br * 0.52, by + br * 0.25), (bx + br * 0.52, by + br * 0.25)], fill=(120, 82, 34, 220), width=max(1, int(2.2 * s)))
        draw.ellipse((bx - br * 0.16, by + br * 0.12, bx + br * 0.16, by + br * 0.44), fill=(104, 68, 28, 230))


def draw_mochi_sitting(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    draw_face: bool = True,
    eyes: str = "big",
    look_x: float = -0.3,
    look_y: float = -0.25,
    raised_left_paw: bool = False,
) -> None:
    """Sitting plump kitten Mochi (Card 1)."""
    # Plump fluffy body
    draw_fluffy_cloud(img, cx + 6 * s, cy + 68 * s, 64 * s, 68 * s, lobes=10, puff=0.06, outline_w=max(2, int(4 * s)))
    # Soft chest fluff highlight
    draw_soft_wash(img, (cx - 32 * s, cy + 28 * s, cx + 28 * s, cy + 106 * s), (255, 254, 250, 175), blur=10 * s)

    # Tucked front paws
    if not raised_left_paw:
        draw_fluffy_cloud(img, cx - 26 * s, cy + 124 * s, 21 * s, 15 * s, lobes=6, puff=0.05, outline_w=max(2, int(3.2 * s)))
    draw_fluffy_cloud(img, cx + 20 * s, cy + 126 * s, 22 * s, 15 * s, lobes=6, puff=0.05, outline_w=max(2, int(3.2 * s)))

    # Collar & bell
    draw_mochi_collar(img, cx, cy + 36 * s, s * 0.92)

    # Big round fluffy kitten head
    draw_mochi_ears(img, cx, cy - 12 * s, s * 0.98)
    draw_fluffy_cloud(img, cx, cy - 10 * s, 62 * s, 54 * s, lobes=12, puff=0.055, outline_w=max(2, int(4 * s)))
    if draw_face:
        draw_mochi_face_features(img, cx, cy - 10 * s, s * 0.95, eyes=eyes, look_x=look_x, look_y=look_y, blush=0.32)


def draw_mochi_loaf(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    squish: float = 0.0,
    eyes: str = "happy",
) -> None:
    """Fluffy squished mochi-loaf kitten melting under head pats (Card 2)."""
    sq_y = 1.0 - squish * 0.08
    sq_x = 1.0 + squish * 0.06
    # Cozy wide loaf body
    draw_fluffy_cloud(
        img,
        cx + 16 * s,
        cy + 46 * s + squish * 8 * s,
        94 * s * sq_x,
        56 * s * sq_y,
        lobes=12,
        puff=0.065,
        outline_w=max(2, int(4.2 * s)),
    )
    # Tucked front paw nub
    draw_fluffy_cloud(img, cx - 54 * s, cy + 78 * s, 22 * s, 13 * s, lobes=6, puff=0.04, outline_w=max(2, int(3.2 * s)))
    # Head nestled slightly forward & happily flattened
    hcy = cy + squish * 11.0 * s
    hcx = cx - 22 * s
    draw_mochi_collar(img, hcx + 8 * s, hcy + 42 * s, s * 0.95)
    draw_mochi_ears(img, hcx, hcy - 2 * s, s * 0.98, droop=0.55 + squish * 0.35)
    draw_fluffy_cloud(
        img,
        hcx,
        hcy,
        66 * s * sq_x,
        52 * s * sq_y,
        lobes=12,
        puff=0.055,
        outline_w=max(2, int(4.2 * s)),
    )
    draw_mochi_face_features(img, hcx, hcy + 4 * s, s * 0.95, eyes=eyes, blush=0.65)


def draw_mochi_curled(
    img: Image.Image,
    cx: float,
    cy: float,
    s: float,
    breath: float = 0.0,
) -> None:
    """Round snowy-silver sleeping kitten curled snugly into a ball (Cards 5 & 6)."""
    bx = 1.0 + breath * 0.025
    by = 1.0 + breath * 0.032
    # Main curled sleeping body
    draw_fluffy_cloud(
        img,
        cx + 10 * s,
        cy + 14 * s,
        96 * s * bx,
        66 * s * by,
        lobes=14,
        puff=0.055,
        outline_w=max(2, int(4.2 * s)),
    )
    # Soft silver back cloud markings
    draw_soft_wash(
        img,
        (cx - 10 * s, cy - 36 * s, cx + 88 * s, cy + 28 * s),
        (182, 192, 208, 130),
        blur=12 * s,
    )
    # Fluffy tail wrapped warmly around front edge
    tail_wrap = [
        (cx + 82 * s, cy + 22 * s),
        (cx + 96 * s, cy + 56 * s),
        (cx + 46 * s, cy + 78 * s),
        (cx - 24 * s, cy + 74 * s),
        (cx - 48 * s, cy + 52 * s),
        (cx - 22 * s, cy + 44 * s),
        (cx + 38 * s, cy + 50 * s),
        (cx + 68 * s, cy + 34 * s),
    ]
    paint_watercolor_poly(
        img,
        tail_wrap,
        MOCHI_WHITE,
        shade_rgba=MOCHI_SILVER_DEEP,
        outline_rgba=INK,
        outline_w=max(2, int(3.8 * s)),
    )
    # Head tucked peacefully on front paw
    hcx, hcy = cx - 42 * s, cy + 12 * s
    draw_mochi_ears(img, hcx, hcy - 2 * s, s * 0.85, droop=0.35, tilt_deg=-12.0)
    draw_fluffy_cloud(img, hcx, hcy + 4 * s, 54 * s, 44 * s, lobes=12, puff=0.05, outline_w=max(2, int(3.8 * s)))
    draw_mochi_collar(img, hcx + 10 * s, hcy + 36 * s, s * 0.72, bell_swing_deg=0.0, draw_bell=True)
    draw_mochi_face_features(img, hcx, hcy + 6 * s, s * 0.82, eyes="sleepy", blush=0.45, tilt_deg=-12.0)


def draw_teacup(img: Image.Image, cx: float, cy: float, s: float) -> None:
    """Handcrafted Japanese dark ceramic yunomi teacup with warm green tea."""
    cup = [
        (cx - 32 * s, cy - 28 * s),
        (cx + 32 * s, cy - 28 * s),
        (cx + 27 * s, cy + 26 * s),
        (cx + 18 * s, cy + 36 * s),
        (cx - 18 * s, cy + 36 * s),
        (cx - 27 * s, cy + 26 * s),
    ]
    paint_watercolor_poly(
        img,
        cup,
        (94, 80, 74, 255),
        shade_rgba=(58, 48, 44, 175),
        highlight_rgba=(148, 134, 122, 120),
        outline_rgba=INK,
        outline_w=max(2, int(3.5 * s)),
    )
    draw = ImageDraw.Draw(img, "RGBA")
    # Rim & warm sencha tea surface
    draw.ellipse((cx - 32 * s, cy - 37 * s, cx + 32 * s, cy - 19 * s), fill=(116, 102, 92, 255), outline=INK, width=max(2, int(3 * s)))
    draw.ellipse((cx - 26 * s, cy - 34 * s, cx + 26 * s, cy - 22 * s), fill=(144, 162, 96, 255))
    # Subtle cream glaze band
    band = bezier_quad((cx - 28 * s, cy + 4 * s), (cx, cy + 12 * s), (cx + 28 * s, cy + 4 * s), steps=14)
    draw_brush_curve(draw, band, (218, 206, 186, 165), 3.0 * s, 5.5 * s, 3.0 * s)


def draw_sfx_badge(text: str, font_size: int = 30, color: Tuple[int, int, int, int] = (146, 78, 62, 225)) -> Image.Image:
    """Render soft hand-lettered Japanese storybook onomatopoeia with pale washi halo."""
    font = load_font(font_size * 2, bold=True)
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    bb = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
    tw = max(10, bb[2] - bb[0])
    th = max(10, bb[3] - bb[1])
    pad = 24
    img2 = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(img2, "RGBA")
    tx = pad - bb[0]
    ty = pad - bb[1]
    # Soft cream paper halo so floating SFX always reads warmly over any watercolor tone
    for dx in (-4, 0, 4):
        for dy in (-4, 0, 4):
            if dx != 0 or dy != 0:
                d2.text((tx + dx, ty + dy), text, font=font, fill=(252, 245, 232, 210))
    d2.text((tx, ty), text, font=font, fill=color)
    return img2.resize((img2.width // 2, img2.height // 2), RESAMPLE_LANCZOS)


# ---------------------------------------------------------------------------
# Six Watercolor Kamishibai Cards + Pre-Rendered 2x Animated Sprite Kits
# ---------------------------------------------------------------------------


def make_gradient_bg(
    w: int,
    h: int,
    top_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
    mid_rgb: Optional[Tuple[int, int, int]] = None,
) -> Image.Image:
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    t0 = np.array(top_rgb, dtype=np.float32)
    t1 = np.array(bot_rgb, dtype=np.float32)
    if mid_rgb is None:
        grad = t0 * (1.0 - y) + t1 * y
    else:
        tm = np.array(mid_rgb, dtype=np.float32)
        u1 = np.clip(y * 2.0, 0.0, 1.0)
        u2 = np.clip((y - 0.5) * 2.0, 0.0, 1.0)
        grad = np.where(y < 0.5, t0 * (1.0 - u1) + tm * u1, tm * (1.0 - u2) + t1 * u2)
    arr = np.repeat(grad[:, None, :], w, axis=1)
    rgba = np.concatenate([np.clip(arr, 0, 255), np.full((h, w, 1), 255.0, dtype=np.float32)], axis=-1)
    return Image.fromarray(rgba.astype(np.uint8), "RGBA")


def build_card_1(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 1 (一): Quiet sunlit tatami room — Sayo meets fluffy kitten Mochi."""
    img = make_gradient_bg(CW2, CH2, (248, 236, 210), (235, 216, 184))
    draw = ImageDraw.Draw(img, "RGBA")

    # Warm cream shoji sliding screen across upper background
    draw.rectangle((0, 0, CW2, 660), fill=(248, 241, 224, 255))
    draw_soft_wash(img, (220, -60, 1780, 620), (255, 246, 206, 155), blur=65)
    # Soft autumn bamboo & maple shadow cast onto translucent shoji paper
    draw_soft_wash(img, (1240, 40, 1860, 480), (178, 174, 146, 70), blur=26)
    for bx, by, ang in ((1460, 120, -0.35), (1580, 195, -0.55), (1380, 255, -0.2), (1680, 290, -0.4)):
        leaf = [
            (bx, by),
            (bx + math.cos(ang) * 95, by + math.sin(ang) * 95 - 24),
            (bx + math.cos(ang) * 165, by + math.sin(ang) * 165),
            (bx + math.cos(ang) * 95, by + math.sin(ang) * 95 + 24),
        ]
        draw_soft_wash(img, (0, 0, 0, 0), (162, 166, 134, 85), blur=12, poly=leaf)

    # Shoji wooden kumiko lattice
    wood_lt = (158, 122, 88, 215)
    wood_dk = (118, 86, 58, 235)
    for gx in range(80, CW2, 220):
        draw.rectangle((gx, 0, gx + 12, 650), fill=wood_lt)
    for gy in (140, 300, 460, 620):
        draw.rectangle((0, gy, CW2, gy + 12), fill=wood_lt)
    # Heavy sliding rail & wooden baseboard
    draw.rectangle((0, 646, CW2, 686), fill=wood_dk)
    draw.rectangle((952, 0, 986, 650), fill=wood_dk)

    # Pale olive-straw tatami floor
    draw.rectangle((0, 686, CW2, CH2), fill=(214, 204, 162, 255))
    for ty in range(694, CH2, 16):
        draw.line([(0, ty), (CW2, ty)], fill=(194, 184, 142, 110), width=2)
    # Indigo tatami brocade edge (畳縁)
    draw.polygon([(0, 810), (CW2, 780), (CW2, 818), (0, 850)], fill=(66, 78, 96, 220))
    draw.line([(0, 810), (CW2, 780)], fill=INK_SOFT, width=3)

    # Warm diagonal sunlit window patch across tatami
    sun_poly = [(640, 686), (1740, 686), (1920, 1064), (420, 1064)]
    draw_soft_wash(img, (0, 0, 0, 0), (255, 244, 198, 115), blur=34, poly=sun_poly)

    # Zabuton floor cushions (left for Sayo, right for Mochi)
    paint_watercolor_poly(
        img,
        [(310, 865), (860, 865), (900, 980), (280, 985)],
        (114, 126, 118, 255),
        shade_rgba=(76, 88, 82, 150),
        outline_rgba=INK,
        outline_w=5,
    )
    paint_watercolor_poly(
        img,
        [(1140, 835), (1560, 835), (1595, 955), (1110, 955)],
        (92, 106, 128, 255),
        shade_rgba=(60, 72, 92, 155),
        highlight_rgba=(138, 154, 178, 110),
        outline_rgba=INK,
        outline_w=5,
    )
    # Soft shadows under Sayo & Mochi
    draw_soft_wash(img, (390, 885, 810, 965), (70, 56, 46, 95), blur=22)
    draw_soft_wash(img, (1220, 855, 1490, 930), (62, 54, 52, 105), blur=18)

    # Sayo seated calmly on left-center (without eyes so we can animate blinks smoothly)
    sayo_cx, sayo_cy, sayo_s = 610.0, 430.0, 1.85
    draw_sayo_bust(
        img,
        sayo_cx,
        sayo_cy,
        sayo_s,
        facing=0.38,
        blush=0.18,
        draw_eyes=False,
        draw_mouth=True,
        mood="deadpan",
    )

    # Warm chabudai wooden tray corner & steaming yunomi teacup on lower left
    paint_watercolor_poly(
        img,
        [(40, 870), (350, 855), (380, 1060), (20, 1060)],
        (134, 88, 56, 255),
        shade_rgba=(92, 56, 34, 165),
        outline_rgba=INK,
        outline_w=5,
    )
    draw_teacup(img, 245.0, 845.0, 1.55)

    # Mochi sitting on the right cushion (tail & raised paw animated separately!)
    mochi_cx, mochi_cy, mochi_s = 1350.0, 710.0, 1.45
    draw_mochi_sitting(
        img,
        mochi_cx,
        mochi_cy,
        mochi_s,
        draw_face=False,
        raised_left_paw=True,
    )

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Pre-render 2x->1x animated sprite layers
    sayo_eyes_open = render_sprite_2x(
        220, 160, 180, 110,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.38, blink=0.0, look_x=0.35, look_y=0.32),
    )
    sayo_eyes_closed = render_sprite_2x(
        220, 160, 180, 110,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.38, blink=1.0, look_x=0.35, look_y=0.32),
    )
    mochi_face_open = render_sprite_2x(
        595, 290, 160, 130,
        lambda im, ox, oy: draw_mochi_face_features(im, mochi_cx + ox, mochi_cy - 10 * mochi_s + oy, mochi_s * 0.95, eyes="big", look_x=-0.35, look_y=-0.22, blush=0.32),
    )
    mochi_face_blink = render_sprite_2x(
        595, 290, 160, 130,
        lambda im, ox, oy: draw_mochi_face_features(im, mochi_cx + ox, mochi_cy - 10 * mochi_s + oy, mochi_s * 0.95, eyes="happy", blush=0.45),
    )
    # Tail frames at 5 gentle angles
    tail_sprites = [
        render_sprite_2x(
            670, 290, 130, 180,
            lambda im, ox, oy, ang=a: draw_mochi_tail(im, mochi_cx + 68 * mochi_s + ox, mochi_cy + 98 * mochi_s + oy, mochi_s * 1.05, angle_deg=ang),
        )
        for a in (-12.0, -6.0, 0.0, 7.0, 13.0)
    ]
    # Cute raised paw with tiny pink toe pads
    def draw_paw(im: Image.Image, ox: float, oy: float) -> None:
        px, py = mochi_cx - 46 * mochi_s + ox, mochi_cy + 104 * mochi_s + oy
        draw_fluffy_cloud(im, px, py, 22 * mochi_s, 17 * mochi_s, lobes=6, puff=0.05, outline_w=5)
        d = ImageDraw.Draw(im, "RGBA")
        # Tiny pink paw pads
        d.ellipse((px - 10, py - 2, px + 8, py + 12), fill=MOCHI_NOSE_PINK)
        for dx, dy in ((-12, -10), (-2, -14), (8, -10)):
            d.ellipse((px + dx - 4, py + dy - 4, px + dx + 4, py + dy + 4), fill=MOCHI_NOSE_PINK)

    paw_sprite = render_sprite_2x(595, 395, 90, 70, draw_paw)
    sfx_mew = draw_sfx_badge("みゃあ♪", font_size=27, color=(166, 86, 68, 235))

    return {
        "base": base,
        "sayo_eyes": (sayo_eyes_open, sayo_eyes_closed),
        "mochi_face": (mochi_face_open, mochi_face_blink),
        "tails": tail_sprites,
        "paw": paw_sprite,
        "sfx_mew": sfx_mew,
    }


def build_card_2(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 2 (二): Deadpan head-pats — Sayo strokes Mochi gently while keeping a straight face."""
    img = make_gradient_bg(CW2, CH2, (246, 234, 210), (229, 206, 174))
    draw = ImageDraw.Draw(img, "RGBA")

    # Warm cream plaster wall & dark cedar tokonoma pillar on left
    draw.rectangle((0, 0, CW2, 720), fill=(244, 234, 212, 255))
    draw.rectangle((42, 0, 156, 740), fill=(116, 80, 54, 245))
    draw.line([(156, 0), (156, 740)], fill=INK_SOFT, width=4)

    # Softly painted hanging kakejiku scroll in background (moon & autumn twig)
    draw.rectangle((1440, 56, 1760, 570), fill=(224, 214, 192, 225), outline=(146, 128, 104, 210), width=4)
    draw.rectangle((1474, 102, 1726, 514), fill=(247, 240, 224, 245))
    draw_soft_wash(img, (1560, 165, 1666, 270), (242, 216, 146, 185), blur=8)
    branch = bezier_quad((1485, 420), (1585, 345), (1700, 310), steps=16)
    draw_brush_curve(draw, branch, (124, 108, 96, 155), 5.0, 3.8, 1.8)
    draw.rectangle((1420, 564, 1780, 584), fill=(118, 86, 62, 235))

    # Tatami floor & warm golden afternoon sunlight pool
    draw.rectangle((0, 720, CW2, CH2), fill=(214, 202, 158, 255))
    draw.line([(0, 720), (CW2, 720)], fill=(136, 102, 74, 220), width=10)
    draw_soft_wash(img, (480, 580, 1820, 1080), (255, 240, 190, 125), blur=55)

    # Cozy round floor cushion beneath Mochi
    paint_watercolor_poly(
        img,
        [(980, 795), (1560, 795), (1600, 955), (940, 955)],
        (182, 124, 104, 255),
        shade_rgba=(136, 82, 68, 155),
        highlight_rgba=(216, 162, 138, 115),
        outline_rgba=INK,
        outline_w=5,
    )
    draw_soft_wash(img, (1050, 820, 1500, 920), (88, 56, 48, 95), blur=20)

    # Sayo in closer warm medium shot on left, completely deadpan yet gently blushing
    sayo_cx, sayo_cy, sayo_s = 615.0, 385.0, 2.28
    draw_sayo_bust(
        img,
        sayo_cx,
        sayo_cy,
        sayo_s,
        facing=0.42,
        blush=0.38,
        draw_eyes=False,
        draw_mouth=True,
        mood="deadpan",
    )

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Animated sprites: Sayo blinking eyes, Mochi squishing loaf (3 squish states), petting hand, tail
    sayo_eyes_open = render_sprite_2x(
        205, 115, 220, 135,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.42, blink=0.0, look_x=0.38, look_y=0.35),
    )
    sayo_eyes_closed = render_sprite_2x(
        205, 115, 220, 135,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.42, blink=1.0, look_x=0.38, look_y=0.35),
    )

    mochi_cx, mochi_cy, mochi_s = 1280.0, 725.0, 1.65
    mochi_states = [
        render_sprite_2x(
            490, 250, 310, 235,
            lambda im, ox, oy, sq=q: draw_mochi_loaf(im, mochi_cx + ox, mochi_cy + oy, mochi_s, squish=sq, eyes="happy"),
        )
        for q in (0.0, 0.5, 1.0)
    ]
    tail_sprites = [
        render_sprite_2x(
            695, 240, 150, 195,
            lambda im, ox, oy, ang=a: draw_mochi_tail(im, mochi_cx + 150 * mochi_s * 0.72 + ox, mochi_cy + 45 * mochi_s + oy, mochi_s * 1.05, angle_deg=ang),
        )
        for a in (-16.0, -7.0, 3.0, 12.0)
    ]
    hand_sprite = render_sprite_2x(
        405, 215, 265, 135,
        lambda im, ox, oy: draw_sayo_hand(im, 1175.0 + ox, 575.0 + oy, 1.95, pose="pet_down", with_sleeve=True),
    )
    sfx_nade = draw_sfx_badge("なでなで…", font_size=27, color=(146, 82, 66, 230))

    return {
        "base": base,
        "sayo_eyes": (sayo_eyes_open, sayo_eyes_closed),
        "mochi_states": mochi_states,
        "tails": tail_sprites,
        "hand": hand_sprite,
        "sfx_nade": sfx_nade,
    }


def build_card_3(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 3 (三): Intimate close-up — tender chin scratches, swaying bell, endless purrs."""
    img = make_gradient_bg(CW2, CH2, (252, 244, 224), (242, 218, 192))

    # Dreamy watercolor close-up bokeh clouds (warm apricot, cream gold, misty sage)
    draw_soft_wash(img, (-120, -80, 920, 760), (244, 198, 168, 105), blur=85)
    draw_soft_wash(img, (1080, -100, 2060, 720), (248, 224, 164, 120), blur=90)
    draw_soft_wash(img, (860, 420, 1980, 1180), (192, 208, 192, 105), blur=85)
    draw_soft_wash(img, (320, 120, 1640, 920), (255, 250, 236, 150), blur=70)

    # Sayo's calm face framed warmly at the left edge, watching intently
    sayo_cx, sayo_cy, sayo_s = 325.0, 390.0, 2.75
    draw_sayo_bust(
        img,
        sayo_cx,
        sayo_cy,
        sayo_s,
        facing=0.45,
        blush=0.45,
        draw_eyes=False,
        draw_mouth=True,
        mood="soft",
    )

    # Mochi BIG adorable close-up bust on center-right!
    mcx, mcy, ms = 1235.0, 465.0, 2.85
    # Fluffy cloud shoulders / chest
    draw_fluffy_cloud(img, mcx + 35 * ms * 0.4, mcy + 140 * ms * 0.72, 105 * ms * 0.85, 92 * ms * 0.82, lobes=12, puff=0.06, outline_w=7)
    # Collar base (bell drawn separately so it swings & sparkles!)
    draw_mochi_collar(img, mcx - 10, mcy + 178, ms * 0.88, draw_bell=False)

    # Tilted ecstatic fluffy head
    draw_mochi_ears(img, mcx + 20, mcy - 30, ms * 0.92, droop=0.35, tilt_deg=14.0)
    draw_fluffy_cloud(img, mcx + 10, mcy - 18, 66 * ms, 55 * ms, lobes=14, puff=0.055, outline_w=7, phase=0.2)
    draw_mochi_face_features(img, mcx + 12, mcy - 22, ms * 0.92, eyes="happy", blush=0.78, tilt_deg=14.0)

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Animated sprites: Sayo softened gaze blinking, swinging golden bell, scritching fingers
    sayo_eyes_open = render_sprite_2x(
        35, 100, 265, 165,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.45, blink=0.0, look_x=0.42, look_y=0.18, soft=True),
    )
    sayo_eyes_closed = render_sprite_2x(
        35, 100, 265, 165,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.45, blink=1.0, look_x=0.42, look_y=0.18, soft=True),
    )

    def make_bell_sprite(ang: float) -> Tuple[int, int, Image.Image]:
        def _draw(im: Image.Image, ox: float, oy: float) -> None:
            d = ImageDraw.Draw(im, "RGBA")
            rad = math.radians(ang)
            piv_x, piv_y = mcx - 10 + ox, mcy + 205 + oy
            bx = piv_x + math.sin(rad) * 32.0
            by = piv_y + math.cos(rad) * 28.0
            br = 27.0
            d.ellipse((bx - br, by - br, bx + br, by + br), fill=BELL_GOLD, outline=INK, width=6)
            d.ellipse((bx - br * 0.45, by - br * 0.48, bx - br * 0.02, by - br * 0.05), fill=(255, 250, 220, 240))
            d.line([(bx - br * 0.52, by + br * 0.25), (bx + br * 0.52, by + br * 0.25)], fill=(122, 82, 34, 225), width=5)
            d.ellipse((bx - br * 0.17, by + br * 0.12, bx + br * 0.17, by + br * 0.46), fill=(104, 68, 28, 235))
        return render_sprite_2x(565, 315, 95, 95, _draw)

    bell_sprites = [make_bell_sprite(a) for a in (-22.0, -11.0, 0.0, 11.0, 22.0)]
    hand_sprite = render_sprite_2x(
        320, 285, 295, 245,
        lambda im, ox, oy: draw_sayo_hand(im, 1045.0 + ox, 668.0 + oy, 2.25, pose="chin_tickle", with_sleeve=True),
    )
    sfx_goro = draw_sfx_badge("ごろごろ…", font_size=29, color=(154, 86, 62, 235))
    sfx_chirin = draw_sfx_badge("ちりん♪", font_size=24, color=(184, 130, 42, 240))

    return {
        "base": base,
        "sayo_eyes": (sayo_eyes_open, sayo_eyes_closed),
        "bells": bell_sprites,
        "hand": hand_sprite,
        "sfx_goro": sfx_goro,
        "sfx_chirin": sfx_chirin,
    }


def build_card_4(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 4 (四): Golden late-afternoon sunbeams — Mochi kneads (ふみふみ) on Sayo's lap."""
    img = make_gradient_bg(CW2, CH2, (246, 224, 182), (224, 188, 138))
    draw = ImageDraw.Draw(img, "RGBA")

    # Sunlit warm wooden wall & window frame upper right
    draw.rectangle((0, 0, CW2, 620), fill=(240, 218, 178, 255))
    draw.rectangle((1280, 0, CW2, 540), fill=(255, 242, 202, 255))
    # Window muntins
    for wx in (1280, 1580, 1880):
        draw.rectangle((wx, 0, wx + 18, 540), fill=(134, 96, 66, 235))
    for wy in (180, 360, 530):
        draw.rectangle((1280, wy, CW2, wy + 18), fill=(134, 96, 66, 235))

    # Warm honey-lit tatami floor
    draw.rectangle((0, 620, CW2, CH2), fill=(214, 192, 142, 255))
    for ty in range(632, CH2, 18):
        draw.line([(0, ty), (CW2, ty)], fill=(192, 170, 122, 110), width=2)
    draw.rectangle((0, 610, CW2, 636), fill=(122, 86, 58, 235))

    # Soft floor shadow behind Sayo
    draw_soft_wash(img, (450, 740, 1450, 1060), (96, 66, 46, 95), blur=36)

    # Sayo centered, seated calmly with terracotta pleated skirt spread across her lap
    sayo_cx, sayo_cy, sayo_s = 945.0, 275.0, 1.98
    draw_sayo_bust(
        img,
        sayo_cx,
        sayo_cy,
        sayo_s,
        facing=0.05,
        blush=0.42,
        draw_eyes=False,
        draw_mouth=True,
        mood="soft",
        show_skirt=True,
    )

    # Diagonal translucent golden-hour light shafts across room
    for p_beam in (
        [(1320, 0), (1680, 0), (1120, 1064), (720, 1064)],
        [(1690, 0), (1936, 0), (1640, 1064), (1260, 1064)],
    ):
        draw_soft_wash(img, (0, 0, 0, 0), (255, 236, 172, 68), blur=28, poly=p_beam)

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Animated sprites: Sayo eyes, protective cupped hands, Mochi kneading (2 paw phases!) & tail
    sayo_eyes_open = render_sprite_2x(
        380, 72, 190, 115,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.05, blink=0.0, look_x=0.0, look_y=0.45, soft=True),
    )
    sayo_eyes_closed = render_sprite_2x(
        380, 72, 190, 115,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + ox, sayo_cy + oy, sayo_s, facing=0.05, blink=1.0, look_x=0.0, look_y=0.45, soft=True),
    )

    mcx, mcy, ms = 965.0, 770.0, 1.68

    def draw_mochi_knead(im: Image.Image, ox: float, oy: float, left_up: bool) -> None:
        # Plump back & shoulders leaning forward onto Sayo's lap
        draw_fluffy_cloud(im, mcx + ox, mcy + 42 * ms + oy, 76 * ms, 60 * ms, lobes=12, puff=0.06, outline_w=6)
        # Alternating kneading paws (fumi-fumi!)
        l_dy = -16.0 * ms if left_up else 6.0 * ms
        r_dy = 6.0 * ms if left_up else -16.0 * ms
        for side, pdy, lifted in ((-1.0, l_dy, left_up), (1.0, r_dy, not left_up)):
            px = mcx + side * 34 * ms + ox
            py = mcy + 98 * ms + pdy + oy
            draw_fluffy_cloud(im, px, py, 24 * ms, 18 * ms, lobes=6, puff=0.05, outline_w=5)
            if lifted:
                d = ImageDraw.Draw(im, "RGBA")
                d.ellipse((px - 9, py - 2, px + 9, py + 11), fill=MOCHI_NOSE_PINK)
                for dx, dy in ((-10, -9), (0, -13), (10, -9)):
                    d.ellipse((px + dx - 3.5, py + dy - 3.5, px + dx + 3.5, py + dy + 3.5), fill=MOCHI_NOSE_PINK)
        draw_mochi_collar(im, mcx + ox, mcy + 26 * ms + oy, ms * 0.92)
        draw_mochi_ears(im, mcx + ox, mcy - 22 * ms + oy, ms * 0.96, droop=0.25)
        draw_fluffy_cloud(im, mcx + ox, mcy - 18 * ms + oy, 64 * ms, 52 * ms, lobes=12, puff=0.055, outline_w=6)
        draw_mochi_face_features(im, mcx + ox, mcy - 18 * ms + oy, ms * 0.94, eyes="half", blush=0.58)

    mochi_k0 = render_sprite_2x(360, 265, 250, 250, lambda im, ox, oy: draw_mochi_knead(im, ox, oy, True))
    mochi_k1 = render_sprite_2x(360, 265, 250, 250, lambda im, ox, oy: draw_mochi_knead(im, ox, oy, False))

    tail_sprites = [
        render_sprite_2x(
            515, 240, 140, 185,
            lambda im, ox, oy, ang=a: draw_mochi_tail(im, mcx + 68 * ms + ox, mcy + 42 * ms + oy, ms * 1.0, angle_deg=ang),
        )
        for a in (-14.0, -5.0, 5.0, 14.0)
    ]

    hand_l = render_sprite_2x(310, 320, 105, 115, lambda im, ox, oy: draw_sayo_hand(im, 725.0 + ox, 755.0 + oy, 1.85, pose="cup_left", with_sleeve=False))
    hand_r = render_sprite_2x(545, 320, 105, 115, lambda im, ox, oy: draw_sayo_hand(im, 1200.0 + ox, 755.0 + oy, 1.85, pose="cup_right", with_sleeve=False))

    sfx_fumi = draw_sfx_badge("ふみふみ", font_size=26, color=(158, 90, 62, 232))

    return {
        "base": base,
        "sayo_eyes": (sayo_eyes_open, sayo_eyes_closed),
        "mochi_knead": (mochi_k0, mochi_k1),
        "tails": tail_sprites,
        "hand_l": hand_l,
        "hand_r": hand_r,
        "sfx_fumi": sfx_fumi,
    }


def build_card_5(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 5 (五): Amber twilight by the engawa window — Sayo's rare, secret gentle smile."""
    img = make_gradient_bg(CW2, CH2, (112, 114, 152), (242, 166, 118), mid_rgb=(218, 148, 134))
    draw = ImageDraw.Draw(img, "RGBA")

    # Glowing twilight clouds & delicate pale crescent moon outside the window
    draw_soft_wash(img, (1080, 360, 1980, 680), (255, 206, 144, 155), blur=55)
    draw_soft_wash(img, (920, 180, 1680, 420), (240, 174, 152, 95), blur=45)
    # Pale ivory crescent moon
    draw.ellipse((1580, 112, 1664, 196), fill=(255, 246, 212, 235))
    draw.ellipse((1602, 102, 1682, 184), fill=(138, 126, 152, 255))

    # Dark cedar engawa window frame & cozy dimly lit warm interior wall
    draw.rectangle((0, 0, 1020, CH2), fill=(192, 154, 124, 255))
    draw_soft_wash(img, (-80, 80, 1140, 1040), (255, 208, 146, 135), blur=90)
    # Window sill & vertical mullions
    draw.rectangle((1005, 0, 1046, 720), fill=(92, 62, 44, 250))
    draw.rectangle((1005, 675, CW2, 725), fill=(92, 62, 44, 250))
    draw.rectangle((1480, 0, 1500, 680), fill=(104, 72, 52, 225))
    draw.rectangle((1020, 420, CW2, 438), fill=(104, 72, 52, 225))

    # Warm tatami & cozy twilight lamp glow indoors
    draw.rectangle((0, 720, CW2, CH2), fill=(168, 142, 108, 255))
    draw_soft_wash(img, (180, 620, 1740, 1120), (255, 204, 136, 115), blur=65)

    # Soft plum-terracotta floor cushion where Mochi sleeps beside Sayo
    paint_watercolor_poly(
        img,
        [(980, 770), (1680, 770), (1730, 980), (930, 980)],
        (146, 94, 88, 255),
        shade_rgba=(98, 58, 56, 165),
        highlight_rgba=(198, 142, 122, 110),
        outline_rgba=INK,
        outline_w=5,
    )

    # Sayo leaning affectionately toward curled-up Mochi (eyes & mouth animated to bloom into her secret smile!)
    sayo_cx, sayo_cy, sayo_s = 685.0, 415.0, 2.38
    draw_sayo_bust(
        img,
        sayo_cx,
        sayo_cy,
        sayo_s,
        facing=0.35,
        blush=0.55,
        draw_eyes=False,
        draw_mouth=False,
        head_tilt_deg=7.0,
    )
    # Sayo's cozy knit sleeve & tender hand resting softly beside sleeping Mochi
    draw_sayo_hand(img, 1045.0, 785.0, 1.85, pose="pet_down", with_sleeve=True)

    # Warm sunset rim glow along Sayo's right hair edge
    draw_soft_wash(img, (760, 220, 920, 660), (255, 198, 136, 85), blur=26)

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Animated sprites: Sayo calm eyes -> warm softened eyes + calm mouth -> radiant secret smile!
    sayo_eyes_calm = render_sprite_2x(
        235, 125, 235, 145,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + 4.0 + ox, sayo_cy + oy, sayo_s, facing=0.35, blink=0.0, look_x=0.36, look_y=0.34, soft=False),
    )
    sayo_eyes_tender = render_sprite_2x(
        235, 125, 235, 145,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + 4.0 + ox, sayo_cy + oy, sayo_s, facing=0.35, blink=0.18, look_x=0.36, look_y=0.34, soft=True),
    )
    sayo_eyes_closed = render_sprite_2x(
        235, 125, 235, 145,
        lambda im, ox, oy: draw_sayo_eyes(im, sayo_cx + 4.0 + ox, sayo_cy + oy, sayo_s, facing=0.35, blink=1.0, look_x=0.36, look_y=0.34, soft=True),
    )
    sayo_mouth_soft = render_sprite_2x(
        295, 235, 115, 75,
        lambda im, ox, oy: draw_sayo_mouth(im, sayo_cx + 4.0 + ox, sayo_cy + oy, sayo_s, facing=0.35, mood="soft"),
    )
    sayo_mouth_smile = render_sprite_2x(
        295, 235, 115, 75,
        lambda im, ox, oy: draw_sayo_mouth(im, sayo_cx + 4.0 + ox, sayo_cy + oy, sayo_s, facing=0.35, mood="secret_smile"),
    )

    # Curled sleeping Mochi breathing subtly (3 gentle breath frames)
    mcx, mcy, ms = 1320.0, 780.0, 1.98
    mochi_sleep = [
        render_sprite_2x(
            485, 280, 345, 225,
            lambda im, ox, oy, br=b: draw_mochi_curled(im, mcx + ox, mcy + oy, ms, breath=br),
        )
        for b in (0.0, 0.55, 1.0)
    ]
    sfx_supi = draw_sfx_badge("すぴー…", font_size=26, color=(122, 92, 116, 225))

    return {
        "base": base,
        "sayo_eyes": (sayo_eyes_calm, sayo_eyes_tender, sayo_eyes_closed),
        "sayo_mouths": (sayo_mouth_soft, sayo_mouth_smile),
        "mochi_sleep": mochi_sleep,
        "sfx_supi": sfx_supi,
    }


def build_card_6(washi_mul: np.ndarray) -> Dict[str, object]:
    """Card 6 (六): Cozy picture-book finale card — woven cat basket & vertical 「おしまい」."""
    img = make_gradient_bg(CW2, CH2, (250, 241, 220), (238, 222, 192))
    draw = ImageDraw.Draw(img, "RGBA")

    # Warm radial sunlit centerpiece glow
    draw_soft_wash(img, (320, 80, 1780, 980), (255, 248, 224, 175), blur=85)

    # Delicate hand-painted botanical picture-book border
    b_col = (146, 128, 98, 175)
    draw.rounded_rectangle((66, 56, CW2 - 66, CH2 - 56), radius=24, outline=b_col, width=5)
    draw.rounded_rectangle((84, 74, CW2 - 84, CH2 - 74), radius=18, outline=(176, 158, 126, 125), width=3)

    # Cute watercolor corner leaves & tiny cat paw prints
    for cx_c, cy_c, sx, sy in (
        (132, 120, 1, 1),
        (CW2 - 132, 120, -1, 1),
        (132, CH2 - 120, 1, -1),
        (CW2 - 132, CH2 - 120, -1, -1),
    ):
        leaf1 = [
            (cx_c, cy_c),
            (cx_c + sx * 42, cy_c - sy * 10),
            (cx_c + sx * 68, cy_c + sy * 16),
            (cx_c + sx * 24, cy_c + sy * 28),
        ]
        paint_watercolor_poly(img, leaf1, (148, 166, 128, 185), outline_rgba=(98, 112, 84, 150), outline_w=2)
        leaf2 = [
            (cx_c, cy_c),
            (cx_c - sx * 10, cy_c + sy * 44),
            (cx_c + sx * 18, cy_c + sy * 66),
            (cx_c + sx * 28, cy_c + sy * 22),
        ]
        paint_watercolor_poly(img, leaf2, (196, 134, 98, 175), outline_rgba=(138, 86, 60, 145), outline_w=2)

    # Ground shadow under cat basket & teacup
    draw_soft_wash(img, (640, 740, 1560, 915), (126, 98, 72, 115), blur=26)

    # Hand-woven golden-straw round cat basket
    bx, by = 1135.0, 675.0
    basket_outer = [
        (bx - 330, by - 40),
        (bx + 330, by - 40),
        (bx + 295, by + 130),
        (bx + 195, by + 185),
        (bx - 195, by + 185),
        (bx - 295, by + 130),
    ]
    paint_watercolor_poly(
        img,
        basket_outer,
        (198, 158, 102, 255),
        shade_rgba=(144, 104, 58, 170),
        highlight_rgba=(232, 198, 142, 120),
        outline_rgba=INK,
        outline_w=6,
    )
    # Woven horizontal straw texture lines
    for ry in range(int(by - 8), int(by + 165), 24):
        pts = bezier_quad((bx - 295, ry), (bx, ry + 32), (bx + 295, ry), steps=18)
        draw_brush_curve(draw, pts, (132, 92, 48, 145), 3.0, 4.0, 3.0)
    # Soft terracotta blanket lining inside basket
    draw.ellipse((bx - 325, by - 115, bx + 325, by + 48), fill=(176, 104, 92, 255), outline=INK, width=6)
    draw.ellipse((bx - 292, by - 94, bx + 292, by + 32), fill=(196, 126, 112, 255))

    # Resting teacup beside the basket
    draw_teacup(img, 695.0, 792.0, 1.48)

    # Sayo's cozy sage sleeve & slender hand resting affectionately on the basket rim
    draw_sayo_hand(img, 1485.0, 665.0, 1.80, pose="cup_right", with_sleeve=False)
    sleeve_r = [
        (1510, 642),
        (1865, 560),
        (1865, 735),
        (1505, 735),
    ]
    paint_watercolor_poly(
        img,
        sleeve_r,
        CARDIGAN_BASE,
        shade_rgba=CARDIGAN_SHADE,
        highlight_rgba=CARDIGAN_HI,
        outline_rgba=INK,
        outline_w=5,
    )

    # Traditional vertical Japanese finale calligraphy 「おしまい」 + red hanko seal on left!
    fin_font = load_font(96, bold=True)
    sub_font = load_font(42, bold=False)
    for idx, ch in enumerate("おしまい"):
        cy_ch = 215 + idx * 126
        draw.text((315, cy_ch), ch, font=fin_font, fill=(58, 44, 38, 240))
    for idx, ch in enumerate("紗夜ともち"):
        cy_ch = 250 + idx * 54
        draw.text((442, cy_ch), ch, font=sub_font, fill=(116, 94, 78, 215))

    # Vermilion hanko seal stamp beneath 「おしまい」
    sx0, sy0, sx1, sy1 = 318, 745, 404, 831
    draw.rounded_rectangle((sx0, sy0, sx1, sy1), radius=10, fill=(186, 56, 46, 225), outline=(146, 38, 30, 235), width=4)
    hanko_font = load_font(54, bold=True)
    hb = draw.textbbox((0, 0), "完", font=hanko_font)
    hx = (sx0 + sx1 - (hb[2] - hb[0])) / 2 - hb[0]
    hy = (sy0 + sy1 - (hb[3] - hb[1])) / 2 - hb[1]
    draw.text((hx, hy), "完", font=hanko_font, fill=(250, 240, 224, 240))

    base = apply_washi(img.resize((WIN_W, WIN_H), RESAMPLE_LANCZOS), washi_mul)

    # Breathing sleeping Mochi nestled inside the woven basket
    mcx, mcy, ms = 1135.0, 595.0, 2.15
    mochi_sleep = [
        render_sprite_2x(
            405, 195, 365, 220,
            lambda im, ox, oy, br=b: draw_mochi_curled(im, mcx + ox, mcy + oy, ms, breath=br),
        )
        for b in (0.0, 0.55, 1.0)
    ]

    return {
        "base": base,
        "mochi_sleep": mochi_sleep,
    }


# ---------------------------------------------------------------------------
# Per-Card Dynamic Animation Compositors (at 1x Card Resolution: 968 x 532)
# ---------------------------------------------------------------------------


def draw_steam_wisps(canvas: Image.Image, x: float, y: float, t: float, count: int = 3) -> None:
    """Delicate translucent curling tea steam rising gently."""
    layer = Image.new("RGBA", (110, 130), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer, "RGBA")
    for i in range(count):
        phase = (t * 0.42 + i / count) % 1.0
        alpha = int(math.sin(phase * math.pi) * 115)
        if alpha <= 4:
            continue
        pts = []
        for s in range(14):
            u = s / 13.0
            yy = 115.0 - phase * 75.0 - u * 44.0
            xx = 55.0 + (i - 1) * 12.0 + math.sin(u * 4.5 + t * 2.2 + i * 2.1) * 8.5
            pts.append((xx, yy))
        d.line(pts, fill=(255, 250, 240, alpha), width=3, joint="curve")
    layer = layer.filter(ImageFilter.GaussianBlur(radius=1.8))
    blit_rgba(canvas, layer, int(round(x - 55)), int(round(y - 118)))


def draw_dust_motes(
    canvas: Image.Image,
    t: float,
    seed: int,
    count: int = 16,
    warm_rgb: Tuple[int, int, int] = (255, 244, 196),
) -> None:
    """Soft golden sunlit dust motes drifting lazily across the watercolor card."""
    rng = np.random.default_rng(seed)
    xs = rng.uniform(50, WIN_W - 50, count)
    ys = rng.uniform(35, WIN_H - 45, count)
    rs = rng.uniform(1.6, 4.2, count)
    sp = rng.uniform(0.35, 0.95, count)
    ph = rng.uniform(0, math.tau, count)
    d = ImageDraw.Draw(canvas, "RGBA")
    for i in range(count):
        px = xs[i] + math.sin(t * sp[i] + ph[i]) * 18.0
        py = ys[i] - (t * 6.5 * sp[i]) % 65.0 + math.cos(t * 0.7 * sp[i] + ph[i]) * 8.0
        twinkle = 0.45 + 0.55 * math.sin(t * 1.9 * sp[i] + ph[i])
        a = int(twinkle * 118)
        r = rs[i]
        d.ellipse((px - r * 1.8, py - r * 1.8, px + r * 1.8, py + r * 1.8), fill=(warm_rgb[0], warm_rgb[1], warm_rgb[2], a // 3))
        d.ellipse((px - r, py - r, px + r, py + r), fill=(warm_rgb[0], warm_rgb[1], warm_rgb[2], a))


def draw_sparkle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: Tuple[int, int, int, int]) -> None:
    if r < 1.2:
        return
    pts = [
        (cx, cy - r),
        (cx + r * 0.24, cy - r * 0.24),
        (cx + r, cy),
        (cx + r * 0.24, cy + r * 0.24),
        (cx, cy + r),
        (cx - r * 0.24, cy + r * 0.24),
        (cx - r, cy),
        (cx - r * 0.24, cy - r * 0.24),
    ]
    draw.polygon(pts, fill=color)


def is_blinking(t_local: float, times: Sequence[float], dur: float = 0.17) -> bool:
    for bt in times:
        if bt <= t_local <= bt + dur:
            return True
    return False


def render_card_frame(
    card_idx: int,
    kit: Dict[str, object],
    t_local: float,
    t_global: float,
    washi_overlay: Image.Image,
) -> Image.Image:
    """Compose one live animated 968x532 RGBA frame for the given card."""
    card = kit["base"].copy()

    if card_idx == 0:
        # Card 1: Slow deadpan blink, Mochi tail wag, raised greeting paw, tea steam, "みゃあ♪"
        blink_s = is_blinking(t_local, (1.85, 4.75))
        sx, sy, simg = kit["sayo_eyes"][1 if blink_s else 0]
        blit_rgba(card, simg, sx, sy)

        blink_m = is_blinking(t_local, (3.45, 3.65), dur=0.22)
        mx, my, mimg = kit["mochi_face"][1 if blink_m else 0]
        blit_rgba(card, mimg, mx, my)

        tails = kit["tails"]
        ti = int(round((0.5 + 0.5 * math.sin(t_local * 2.5)) * (len(tails) - 1)))
        tx, ty, timg = tails[ti]
        blit_rgba(card, timg, tx, ty)

        # Gentle curious paw lift synced near the kitten mew (t_global ~ 3.60s)
        paw_lift = -int(round(max(0.0, math.sin((t_global - 3.15) * 3.0)) * 10.0)) if 3.0 < t_global < 5.0 else -int(round((0.5 + 0.5 * math.sin(t_local * 1.8)) * 3.0))
        px, py, pimg = kit["paw"]
        blit_rgba(card, pimg, px, py + paw_lift)

        # Rising steam from yunomi teacup
        draw_steam_wisps(card, 122.0, 405.0, t_global)

        # Floating "みゃあ♪" badge right when the kitten mews (3.45s - 5.15s)
        if 3.40 <= t_global <= 5.25:
            u = (t_global - 3.40) / 1.85
            a = smoothstep(min(u / 0.18, (1.0 - u) / 0.25))
            mew = fade_rgba(kit["sfx_mew"], a)
            blit_rgba(card, mew, 558, int(round(274 - u * 18)))

        draw_dust_motes(card, t_global, seed=11, count=14)

    elif card_idx == 1:
        # Card 2: Deadpan Sayo petting Mochi rhythmically; Mochi gently squishes with each stroke!
        blink_s = is_blinking(t_local, (1.45, 3.60))
        sx, sy, simg = kit["sayo_eyes"][1 if blink_s else 0]
        blit_rgba(card, simg, sx, sy)

        # Petting rhythm (~1.15 Hz soothing stroke)
        stroke = 0.5 + 0.5 * math.sin(t_local * 3.8 - 0.6)
        tails = kit["tails"]
        ti = int(round((0.5 + 0.5 * math.sin(t_local * 2.1 + 0.5)) * (len(tails) - 1)))
        tx, ty, timg = tails[ti]
        blit_rgba(card, timg, tx, ty)

        m_states = kit["mochi_states"]
        mi = 2 if stroke > 0.68 else (1 if stroke > 0.30 else 0)
        mx, my, mimg = m_states[mi]
        blit_rgba(card, mimg, mx, my)

        # Hand slides gently forward-back along Mochi's fluffy head
        hx, hy, himg = kit["hand"]
        dx_h = int(round((stroke - 0.5) * 26.0))
        dy_h = int(round(stroke * 7.0))
        blit_rgba(card, himg, hx + dx_h, hy + dy_h)

        # Gentle floating "なでなで…" & tiny happy sparkles
        u_sfx = (t_local * 0.55) % 1.0
        a_sfx = smoothstep(min(u_sfx / 0.22, (1.0 - u_sfx) / 0.28)) * 0.92
        blit_rgba(card, fade_rgba(kit["sfx_nade"], a_sfx), 652, int(round(205 - u_sfx * 22)))

        d = ImageDraw.Draw(card, "RGBA")
        for k, (spx, spy) in enumerate(((576, 224), (735, 250), (696, 198))):
            tw = max(0.0, math.sin(t_local * 3.2 + k * 2.1))
            draw_sparkle(d, spx, spy - tw * 6.0, tw * 9.5, (255, 232, 148, int(tw * 215)))

        draw_dust_motes(card, t_global, seed=22, count=12)

    elif card_idx == 2:
        # Card 3: Intimate close-up chin scratches, swinging brass bell, drifting "ごろごろ…" & "ちりん♪"
        blink_s = is_blinking(t_local, (1.70, 3.80))
        sx, sy, simg = kit["sayo_eyes"][1 if blink_s else 0]
        blit_rgba(card, simg, sx, sy)

        # Swinging brass bell
        bells = kit["bells"]
        bell_wave = math.sin(t_local * 5.2) * (0.85 if 1.0 < t_local < 4.0 else 0.35)
        bi = int(round(clamp((bell_wave * 0.5 + 0.5) * (len(bells) - 1), 0, len(bells) - 1)))
        bx, by, bimg = bells[bi]
        blit_rgba(card, bimg, bx, by)

        # Gentle circular chin-scritching fingers
        hx, hy, himg = kit["hand"]
        sc_x = int(round(math.cos(t_local * 6.4) * 7.5))
        sc_y = int(round(math.sin(t_local * 6.4) * 5.5))
        blit_rgba(card, himg, hx + sc_x, hy + sc_y)

        # Floating "ごろごろ…" rising serenely
        u_g = (t_local * 0.48) % 1.0
        a_g = smoothstep(min(u_g / 0.22, (1.0 - u_g) / 0.28))
        blit_rgba(card, fade_rgba(kit["sfx_goro"], a_g), 742, int(round(145 - u_g * 26)))

        # Bell sparkle & "ちりん♪" synced to audio bells at t_global ~ 13.20s and 14.85s
        d = ImageDraw.Draw(card, "RGBA")
        for bt in (13.20, 14.85):
            dt = t_global - bt
            if 0.0 <= dt <= 1.25:
                u = dt / 1.25
                a = smoothstep(min(u / 0.16, (1.0 - u) / 0.32))
                blit_rgba(card, fade_rgba(kit["sfx_chirin"], a), 648, int(round(324 - u * 20)))
                sp_r = math.sin(min(1.0, u * 1.5) * math.pi) * 13.0
                draw_sparkle(d, 636, 355, sp_r, (255, 236, 134, int(a * 235)))
                draw_sparkle(d, 588, 372, sp_r * 0.72, (255, 242, 176, int(a * 210)))

        draw_dust_motes(card, t_global, seed=33, count=15)

    elif card_idx == 3:
        # Card 4: Golden-hour sunbeams & rhythmic fumi-fumi lap kneading
        blink_s = is_blinking(t_local, (1.25, 3.45))
        sx, sy, simg = kit["sayo_eyes"][1 if blink_s else 0]
        blit_rgba(card, simg, sx, sy)

        # Fluffy waving tail behind Mochi
        tails = kit["tails"]
        ti = int(round((0.5 + 0.5 * math.sin(t_local * 2.6)) * (len(tails) - 1)))
        tx, ty, timg = tails[ti]
        blit_rgba(card, timg, tx, ty)

        # Alternating fumi-fumi paw press (~2.3 beats/sec)
        phase = int(math.floor(t_local * 2.35)) % 2
        bounce = int(round(abs(math.sin(t_local * 2.35 * math.pi)) * 3.0))
        mx, my, mimg = kit["mochi_knead"][phase]
        blit_rgba(card, mimg, mx, my + bounce)

        # Sayo's gently hovering protective hands moving in warm sympathy
        hlx, hly, hlim = kit["hand_l"]
        hrx, hry, hrim = kit["hand_r"]
        sway = int(round(math.sin(t_local * 2.35 * math.pi) * 3.5))
        blit_rgba(card, hlim, hlx, hly + sway)
        blit_rgba(card, hrim, hrx, hry - sway)

        # Alternating gentle "ふみふみ" watercolor stamp
        u_f = (t_local * 0.58) % 1.0
        a_f = smoothstep(min(u_f / 0.2, (1.0 - u_f) / 0.28))
        fx = 605 if phase == 0 else 235
        blit_rgba(card, fade_rgba(kit["sfx_fumi"], a_f), fx, int(round(415 - u_f * 18)))

        draw_dust_motes(card, t_global, seed=44, count=22, warm_rgb=(255, 236, 168))

    elif card_idx == 4:
        # Card 5: Twilight engawa — Mochi curls up sleeping; Sayo reveals a rare secret tender smile!
        smile_u = smoothstep((t_local - 0.85) / 0.95)
        blink_s = is_blinking(t_local, (0.68, 2.95))
        if blink_s:
            sx, sy, simg = kit["sayo_eyes"][2]
            blit_rgba(card, simg, sx, sy)
        else:
            sx0, sy0, e0 = kit["sayo_eyes"][0]
            sx1, sy1, e1 = kit["sayo_eyes"][1]
            if smile_u < 0.05:
                blit_rgba(card, e0, sx0, sy0)
            elif smile_u > 0.95:
                blit_rgba(card, e1, sx1, sy1)
            else:
                blended = Image.blend(e0, e1, smile_u)
                blit_rgba(card, blended, sx0, sy0)

        # Mouth blooms smoothly from calm soft line into tender secret smile
        mx0, my0, m0 = kit["sayo_mouths"][0]
        _, _, m1 = kit["sayo_mouths"][1]
        m_img = Image.blend(m0, m1, smile_u)
        blit_rgba(card, m_img, mx0, my0)

        # Gentle breathing curled sleeping Mochi
        br = 0.5 + 0.5 * math.sin(t_local * 1.9)
        bi = 2 if br > 0.68 else (1 if br > 0.32 else 0)
        cx_m, cy_m, m_sl = kit["mochi_sleep"][bi]
        blit_rgba(card, m_sl, cx_m, cy_m)

        # Soft drifting "すぴー…"
        u_z = (t_local * 0.42) % 1.0
        a_z = smoothstep(min(u_z / 0.24, (1.0 - u_z) / 0.30))
        blit_rgba(card, fade_rgba(kit["sfx_supi"], a_z), 748, int(round(320 - u_z * 28)))

        draw_dust_motes(card, t_global, seed=55, count=16, warm_rgb=(255, 224, 166))

    else:
        # Card 6: Cozy picture-book finale card ("おしまい")
        br = 0.5 + 0.5 * math.sin(t_local * 1.75)
        bi = 2 if br > 0.68 else (1 if br > 0.32 else 0)
        cx_m, cy_m, m_sl = kit["mochi_sleep"][bi]
        blit_rgba(card, m_sl, cx_m, cy_m)

        draw_steam_wisps(card, 347.0, 378.0, t_global, count=2)
        draw_dust_motes(card, t_global, seed=66, count=14, warm_rgb=(255, 238, 186))

    # Subtle shared paper-grain harmony over dynamic sprites
    card.alpha_composite(washi_overlay)
    return card


# ---------------------------------------------------------------------------
# Wooden Kamishibai Theater Stage (紙芝居舞台), Hinged Shutter Doors & Captions
# ---------------------------------------------------------------------------


def build_stage_assets() -> Dict[str, Image.Image]:
    """
    Pre-render:
      - Warm nostalgic room backdrop (`bg`)
      - Wooden theater outer frame overlay (`frame_overlay`) with transparent inner window & right card-pull notch
      - Left & right shutter door front/back textures (padded with 1px transparent border for smooth perspective warp)
      - Inner aperture edge shadow mask (`aperture_shadow`)
    """
    # 1. Warm dusk wooden room / cozy stage backdrop
    bg = make_gradient_bg(W, H, (56, 38, 28), (34, 22, 16))
    draw_soft_wash(bg, (160, -80, 1120, 620), (132, 86, 52, 115), blur=110)
    # Wooden tabletop strip at bottom
    table = make_wood_texture(W, 130, vertical=False, seed=41, tone=0.72).convert("RGBA")
    bg.paste(table, (0, 595))
    draw_soft_wash(bg, (95, 592, 1185, 628), (16, 10, 6, 170), blur=12)

    # 2. Wooden kamishibai theater bezel (`frame_overlay`)
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    outer_l, outer_t, outer_r, outer_b = 114, 10, 1166, 606

    # Cast shadow of the whole wooden stage onto the room backdrop
    draw_soft_wash(bg, (outer_l - 12, outer_t + 8, outer_r + 16, outer_b + 20), (14, 8, 5, 195), blur=18)

    # Build top, bottom, left, right cedar rails
    top_rail = make_wood_texture(outer_r - outer_l, WIN_Y - outer_t, vertical=False, seed=12, tone=1.06).convert("RGBA")
    bot_rail = make_wood_texture(outer_r - outer_l, outer_b - (WIN_Y + WIN_H), vertical=False, seed=13, tone=0.94).convert("RGBA")
    left_rail = make_wood_texture(WIN_X - outer_l, WIN_H, vertical=True, seed=14, tone=1.0).convert("RGBA")
    right_rail = make_wood_texture(outer_r - (WIN_X + WIN_W), WIN_H, vertical=True, seed=15, tone=0.96).convert("RGBA")

    frame.paste(top_rail, (outer_l, outer_t))
    frame.paste(bot_rail, (outer_l, WIN_Y + WIN_H))
    frame.paste(left_rail, (outer_l, WIN_Y))
    frame.paste(right_rail, (WIN_X + WIN_W, WIN_Y))

    fd = ImageDraw.Draw(frame, "RGBA")
    # Decorative top crown molding bar
    crown = make_wood_texture(outer_r - outer_l + 24, 10, vertical=False, seed=19, tone=1.16).convert("RGBA")
    frame.paste(crown, (outer_l - 12, outer_t - 4))
    fd.rectangle((outer_l - 12, outer_t - 4, outer_r + 12, outer_t + 6), outline=(44, 24, 14, 220), width=2)

    # Outer frame bevel highlights & dark cedar borders
    fd.rectangle((outer_l, outer_t, outer_r - 1, outer_b - 1), outline=(42, 22, 12, 245), width=3)
    fd.line([(outer_l + 3, outer_t + 3), (outer_r - 3, outer_t + 3)], fill=(178, 126, 84, 145), width=2)
    fd.line([(outer_l + 3, outer_t + 3), (outer_l + 3, outer_b - 3)], fill=(166, 114, 74, 125), width=2)
    fd.line([(outer_l + 3, outer_b - 3), (outer_r - 3, outer_b - 3)], fill=(36, 18, 10, 190), width=2)

    # Inner recessed wooden aperture bevel
    fd.rectangle((WIN_X - 4, WIN_Y - 4, WIN_X + WIN_W + 3, WIN_Y + WIN_H + 3), outline=(46, 26, 14, 240), width=4)
    fd.line([(WIN_X - 1, WIN_Y + WIN_H + 1), (WIN_X + WIN_W + 1, WIN_Y + WIN_H + 1)], fill=(154, 104, 66, 145), width=2)

    # Storyteller's semicircular right-side finger-pull slot cutout (authentic kamishibai detail!)
    notch_cy = WIN_Y + WIN_H // 2
    fd.pieslice(
        (outer_r - 22, notch_cy - 34, outer_r + 22, notch_cy + 34),
        start=90,
        end=270,
        fill=(242, 232, 210, 235),
        outline=(44, 24, 14, 235),
        width=2,
    )
    # Fine lines showing thick stacked paper card edges inside the right pull slot
    for dx in (-11, -8, -5, -2):
        fd.line([(outer_r + dx, notch_cy - 24), (outer_r + dx, notch_cy + 24)], fill=(182, 166, 138, 190), width=1)

    # Antique brass corner L-brackets & rivets on all 4 wooden corners
    brass = (188, 152, 76, 245)
    brass_dk = (118, 88, 38, 245)
    for cx, cy, sx, sy in (
        (outer_l + 2, outer_t + 2, 1, 1),
        (outer_r - 2, outer_t + 2, -1, 1),
        (outer_l + 2, outer_b - 2, 1, -1),
        (outer_r - 2, outer_b - 2, -1, -1),
    ):
        pts = [
            (cx, cy),
            (cx + sx * 36, cy),
            (cx + sx * 36, cy + sy * 11),
            (cx + sx * 11, cy + sy * 11),
            (cx + sx * 11, cy + sy * 36),
            (cx, cy + sy * 36),
        ]
        fd.polygon(pts, fill=brass, outline=brass_dk)
        for rx, ry in ((cx + sx * 24, cy + sy * 5.5), (cx + sx * 5.5, cy + sy * 24)):
            fd.ellipse((rx - 2.5, ry - 2.5, rx + 2.5, ry + 2.5), fill=(232, 204, 132, 255), outline=brass_dk)

    # Brass door hinge barrels on left & right inner stiles
    for hy in (WIN_Y + 86, WIN_Y + WIN_H - 122):
        for hx in (WIN_X - 10, WIN_X + WIN_W + 2):
            fd.rounded_rectangle((hx, hy, hx + 8, hy + 36), radius=3, fill=brass, outline=brass_dk, width=1)

    # 3. Inner aperture soft cast shadow (depth between wooden frame and recessed paper card)
    ap_shadow = Image.new("RGBA", (WIN_W, WIN_H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(ap_shadow, "RGBA")
    for i in range(16):
        a = int(((16 - i) / 16.0) ** 1.8 * 105)
        ad.line([(0, i), (WIN_W, i)], fill=(30, 18, 10, a), width=1)
        ad.line([(i, 0), (i, WIN_H)], fill=(30, 18, 10, int(a * 0.8)), width=1)
        ad.line([(WIN_W - 1 - i, 0), (WIN_W - 1 - i, WIN_H)], fill=(30, 18, 10, int(a * 0.85)), width=1)
        ad.line([(0, WIN_H - 1 - i), (WIN_W, WIN_H - 1 - i)], fill=(30, 18, 10, int(a * 0.45)), width=1)

    # 4. Left & Right Hinged Wooden Shutter Doors (front & inner back faces)
    dw = WIN_W // 2  # 484
    dh = WIN_H       # 532

    def make_door(side: str, front: bool) -> Image.Image:
        wood = make_wood_texture(dw, dh, vertical=True, seed=(31 if side == "L" else 32) + (0 if front else 10), tone=1.02 if front else 0.90).convert("RGBA")
        dd = ImageDraw.Draw(wood, "RGBA")
        # Raised recessed wooden panel trim
        dd.rectangle((0, 0, dw - 1, dh - 1), outline=(42, 22, 12, 250), width=4)
        dd.rectangle((22, 24, dw - 23, dh - 25), outline=(56, 32, 18, 210), width=3)
        dd.rectangle((26, 28, dw - 27, dh - 29), outline=(162, 114, 74, 115), width=2)
        # Subtle vertical plank seam
        dd.line([(dw // 2, 24), (dw // 2, dh - 24)], fill=(48, 26, 14, 120), width=2)

        if front:
            # Small brass clasp near center meeting edge
            clasp_x = dw - 18 if side == "L" else 4
            dd.rounded_rectangle((clasp_x, dh // 2 - 22, clasp_x + 14, dh // 2 + 22), radius=3, fill=brass, outline=brass_dk, width=1)
            # Traditional cream washi title slip (題箋) pasted across the front of the closed doors!
            if side == "L":
                # Left door: small red-bordered "紙芝居" vertical slip on upper-right side
                sx0, sy0, sx1, sy1 = dw - 116, 86, dw - 34, 345
                dd.rounded_rectangle((sx0, sy0, sx1, sy1), radius=4, fill=(248, 240, 222, 248), outline=(142, 92, 62, 220), width=2)
                dd.rectangle((sx0 + 6, sy0 + 6, sx1 - 6, sy1 - 6), outline=(186, 66, 52, 185), width=2)
                f_title = load_font(44, bold=True)
                for idx, ch in enumerate("紙芝居"):
                    bb = dd.textbbox((0, 0), ch, font=f_title)
                    cx = (sx0 + sx1 - (bb[2] - bb[0])) / 2 - bb[0]
                    dd.text((cx, sy0 + 26 + idx * 74), ch, font=f_title, fill=(52, 38, 32, 245))
            else:
                # Right door: main story title slip 「紗夜ともち」 + tiny cat paw stamp
                sx0, sy0, sx1, sy1 = 36, 86, 128, 430
                dd.rounded_rectangle((sx0, sy0, sx1, sy1), radius=4, fill=(248, 240, 222, 248), outline=(142, 92, 62, 220), width=2)
                dd.rectangle((sx0 + 6, sy0 + 6, sx1 - 6, sy1 - 6), outline=(186, 66, 52, 185), width=2)
                f_sub = load_font(42, bold=True)
                for idx, ch in enumerate("紗夜ともち"):
                    bb = dd.textbbox((0, 0), ch, font=f_sub)
                    cx = (sx0 + sx1 - (bb[2] - bb[0])) / 2 - bb[0]
                    dd.text((cx, sy0 + 22 + idx * 54), ch, font=f_sub, fill=(48, 36, 32, 245))
                # Tiny red hanko seal at bottom of title slip
                dd.rounded_rectangle((sx0 + 26, sy1 - 52, sx1 - 26, sy1 - 16), radius=4, fill=(186, 58, 46, 225))
                f_seal = load_font(22, bold=True)
                sb = dd.textbbox((0, 0), "猫", font=f_seal)
                dd.text(((sx0 + sx1 - (sb[2] - sb[0])) / 2 - sb[0], sy1 - 46 - sb[1]), "猫", font=f_seal, fill=(250, 242, 226, 245))

        # Pad by 1px transparent border for clean anti-aliased perspective warp edges
        padded = Image.new("RGBA", (dw + 2, dh + 2), (0, 0, 0, 0))
        padded.paste(wood, (1, 1))
        return padded

    # Pre-render the warm washi caption banner plate at bottom
    cap_plate = Image.new("RGBA", (1046, 88), (0, 0, 0, 0))
    cd = ImageDraw.Draw(cap_plate, "RGBA")
    cd.rounded_rectangle((0, 0, 1045, 87), radius=10, fill=(248, 240, 224, 242), outline=(168, 134, 96, 225), width=2)
    cd.rounded_rectangle((5, 5, 1040, 82), radius=7, outline=(212, 188, 152, 150), width=1)

    return {
        "bg": bg,
        "frame_overlay": frame,
        "aperture_shadow": ap_shadow,
        "door_L_front": make_door("L", True),
        "door_R_front": make_door("R", True),
        "door_L_back": make_door("L", False),
        "door_R_back": make_door("R", False),
        "cap_plate": cap_plate,
    }


def composite_shutter_doors(canvas: Image.Image, stage: Dict[str, Image.Image], open_progress: float) -> None:
    """
    Draw the left & right hinged wooden kamishibai doors with genuine 3D perspective swing.
    `open_progress = 0.0` -> closed flat covering window; `1.0` -> swung open wide (~150 deg).
    """
    theta = clamp(open_progress, 0.0, 1.0) * math.radians(150.0)
    dw = WIN_W // 2
    dh = WIN_H
    cy = WIN_Y + dh * 0.5
    D = 1650.0  # virtual camera focal distance

    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    z = dw * sin_t
    scale = D / max(420.0, D - z)
    half_h_proj = (dh * 0.5) * scale
    oy0 = cy - half_h_proj
    oy1 = cy + half_h_proj

    # Subtle interior cast shadow as doors begin opening
    if open_progress < 0.58:
        sh_alpha = int((1.0 - open_progress / 0.58) * 105)
        sh_w = max(8, int(round(46 * (1.0 - open_progress * 0.6))))
        if cos_t > 0.05:
            ox_l = WIN_X + dw * cos_t * scale
            ox_r = (WIN_X + WIN_W) - dw * cos_t * scale
            if ox_r > ox_l:
                draw_soft_wash(canvas, (ox_l - 8, WIN_Y, ox_l + sh_w, WIN_Y + WIN_H), (20, 12, 6, sh_alpha), blur=12, shape="rect")
                draw_soft_wash(canvas, (ox_r - sh_w, WIN_Y, ox_r + 8, WIN_Y + WIN_H), (20, 12, 6, sh_alpha), blur=12, shape="rect")

    src_pts = [(1.0, 1.0), (dw + 1.0, 1.0), (dw + 1.0, dh + 1.0), (1.0, dh + 1.0)]
    shade = 0.72 + 0.28 * abs(cos_t)

    for side in ("L", "R"):
        hx = float(WIN_X) if side == "L" else float(WIN_X + WIN_W)
        if abs(cos_t) < 0.045:
            # Door is momentarily edge-on (~90 deg): draw warm cedar thickness strip
            d = ImageDraw.Draw(canvas, "RGBA")
            d.rectangle((hx - 7, oy0, hx + 7, oy1), fill=(96, 60, 36, 255), outline=(42, 22, 12, 255), width=2)
            continue

        if side == "L":
            ox = hx + dw * cos_t * scale
            if cos_t > 0:
                door_tex = stage["door_L_front"]
                dst_pts = [(hx, WIN_Y), (ox, oy0), (ox, oy1), (hx, WIN_Y + dh)]
            else:
                door_tex = stage["door_L_back"]
                dst_pts = [(ox, oy0), (hx, WIN_Y), (hx, WIN_Y + dh), (ox, oy1)]
        else:
            ox = hx - dw * cos_t * scale
            if cos_t > 0:
                door_tex = stage["door_R_front"]
                dst_pts = [(ox, oy0), (hx, WIN_Y), (hx, WIN_Y + dh), (ox, oy1)]
            else:
                door_tex = stage["door_R_back"]
                dst_pts = [(hx, WIN_Y), (ox, oy0), (ox, oy1), (hx, WIN_Y + dh)]

        try:
            coeffs = find_perspective_coeffs(dst_pts, src_pts)
        except np.linalg.LinAlgError:
            continue

        warped = door_tex.transform((W, H), TRANSFORM_PERSPECTIVE, coeffs, resample=RESAMPLE_BILINEAR)
        if shade < 0.99:
            arr = np.asarray(warped, dtype=np.float32)
            arr[:, :, :3] *= shade
            warped = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
        canvas.alpha_composite(warped)


def draw_caption_bar(
    canvas: Image.Image,
    stage: Dict[str, Image.Image],
    badge: str,
    lines: Sequence[str],
    alpha: float,
    card_num: int,
) -> None:
    """Draw the warm washi-paper Japanese narration plaque below the wooden stage."""
    alpha = clamp(alpha, 0.0, 1.0)
    if alpha <= 0.01 or not lines:
        return
    plate = stage["cap_plate"].copy()
    d = ImageDraw.Draw(plate, "RGBA")

    # Left vermilion hanko scene badge (序, 一..六)
    bx0, by0, bx1, by1 = 22, 16, 76, 70
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=8, fill=(184, 58, 46, 232), outline=(136, 36, 28, 240), width=2)
    f_badge = load_font(32, bold=True)
    bb = d.textbbox((0, 0), badge, font=f_badge)
    d.text(((bx0 + bx1 - (bb[2] - bb[0])) / 2 - bb[0], (by0 + by1 - (bb[3] - bb[1])) / 2 - bb[1]), badge, font=f_badge, fill=(252, 244, 230, 248))

    # Crisp readable Japanese narration lines
    f_text = load_font(25, bold=False)
    if len(lines) == 1:
        tb = d.textbbox((0, 0), lines[0], font=f_text)
        ty = (88 - (tb[3] - tb[1])) / 2 - tb[1]
        d.text((98, ty), lines[0], font=f_text, fill=(44, 32, 26, 248))
    else:
        for i, line in enumerate(lines[:2]):
            tb = d.textbbox((0, 0), line, font=f_text)
            ty = 13 + i * 33 - tb[1] * 0.25
            d.text((98, ty), line, font=f_text, fill=(44, 32, 26, 248))

    # Subtle 6-card progress pearls on right edge of caption plaque
    if 0 <= card_num < 6:
        for idx in range(6):
            cx = 924 + idx * 18
            cy = 44
            if idx == card_num:
                d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=(184, 62, 48, 235))
            elif idx < card_num:
                d.ellipse((cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5), fill=(154, 126, 98, 210))
            else:
                d.ellipse((cx - 3.5, cy - 3.5, cx + 3.5, cy + 3.5), outline=(164, 138, 110, 190), width=2)

    dy_slide = int(round((1.0 - alpha) * 6.0))
    blit_rgba(canvas, fade_rgba(plate, alpha), 117, 616 + dy_slide)


def compose_card_slide(
    curr_card: Image.Image,
    next_card: Optional[Image.Image],
    pull_u: float,
) -> Image.Image:
    """
    Composite the kamishibai card viewport (968x532):
    During a pull (`pull_u > 0`), `curr_card` slides smoothly rightward out of the wooden slot,
    casting a soft thick-cardstock shadow across `next_card` underneath.
    """
    if next_card is None or pull_u <= 0.0001:
        return curr_card

    p = pull_curve(pull_u)
    offset_x = int(round(p * (WIN_W + 28)))

    # Underneath card gently brightens as top card uncovers it
    dim = lerp(0.93, 1.0, smoothstep(p))
    if dim < 0.999:
        arr = np.asarray(next_card, dtype=np.float32)
        arr[:, :, :3] *= dim
        view = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    else:
        view = next_card.copy()

    if offset_x < WIN_W:
        # Soft cast shadow trailing just left of the sliding card edge
        sh_w = 28
        sh = Image.new("RGBA", (sh_w, WIN_H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh, "RGBA")
        for x in range(sh_w):
            a = int((x / sh_w) ** 1.7 * 118)
            sd.line([(x, 0), (x, WIN_H)], fill=(34, 22, 14, a), width=1)
        blit_rgba(view, sh, offset_x - sh_w, 0)

        # Crisp ivory paper thickness edge on left border of moving card
        edge = Image.new("RGBA", (3, WIN_H), (248, 240, 224, 245))
        blit_rgba(view, edge, offset_x - 2, 0)
        blit_rgba(view, curr_card, offset_x, 0)

    return view


# ---------------------------------------------------------------------------
# Cozy Procedural Kamishibai Audio Engine (Music Box / Koto + Foley SFX)
# ---------------------------------------------------------------------------


def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def add_stereo(
    buf_l: np.ndarray,
    buf_r: np.ndarray,
    start_s: float,
    sig: np.ndarray,
    pan: float = 0.0,
    gain: float = 1.0,
) -> None:
    """Mix mono signal `sig` into stereo buffers at `start_s` with equal-power pan [-1..1]."""
    i0 = int(round(start_s * SAMPLE_RATE))
    if i0 >= len(buf_l) or i0 + len(sig) <= 0:
        return
    s0 = max(0, -i0)
    d0 = max(0, i0)
    n = min(len(sig) - s0, len(buf_l) - d0)
    if n <= 0:
        return
    ang = (clamp(pan, -1.0, 1.0) + 1.0) * (math.pi * 0.25)
    gl = math.cos(ang) * gain
    gr = math.sin(ang) * gain
    seg = sig[s0 : s0 + n]
    buf_l[d0 : d0 + n] += seg * gl
    buf_r[d0 : d0 + n] += seg * gr


def synth_koto_celesta(freq: float, dur: float, vel: float = 1.0) -> np.ndarray:
    """Warm Japanese koto / wooden music-box plucked tone with delicate overtone shimmer."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    # Tiny natural string pluck pitch settle
    pitch = freq * (1.0 + 0.0055 * np.exp(-t * 58.0))
    phase = np.cumsum(2.0 * math.pi * pitch / SAMPLE_RATE)

    sig = (
        1.00 * np.sin(phase) * np.exp(-t * 2.15)
        + 0.36 * np.sin(2.0 * phase + 0.2) * np.exp(-t * 3.8)
        + 0.14 * np.sin(3.0 * phase) * np.exp(-t * 6.5)
        + 0.05 * np.sin(4.02 * phase) * np.exp(-t * 10.0)
    )
    # Soft fingernail/tine pluck attack
    attack = 1.0 - np.exp(-t * 320.0)
    fade_out = np.clip((dur - t) / 0.05, 0.0, 1.0)
    return (sig * attack * fade_out * vel).astype(np.float64)


def synth_marimba(freq: float, dur: float, vel: float = 1.0) -> np.ndarray:
    """Cozy resonant wooden marimba note for gentle broken-chord accompaniment."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    sig = (
        1.00 * np.sin(2.0 * math.pi * freq * t) * np.exp(-t * 4.4)
        + 0.24 * np.sin(2.0 * math.pi * (freq * 3.98) * t) * np.exp(-t * 16.0)
        + 0.08 * np.sin(2.0 * math.pi * (freq * 2.0) * t) * np.exp(-t * 9.0)
    )
    attack = 1.0 - np.exp(-t * 420.0)
    return (sig * attack * vel).astype(np.float64)


def synth_warm_bass(freq: float, dur: float, vel: float = 1.0) -> np.ndarray:
    """Mellow felt-cello / acoustic upright bass pad."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    env = (1.0 - np.exp(-t * 6.5)) * np.exp(-t * 0.55) * np.clip((dur - t) / 0.14, 0.0, 1.0)
    sig = (
        0.78 * np.sin(2.0 * math.pi * freq * t)
        + 0.22 * np.sin(2.0 * math.pi * freq * 2.0 * t) * np.exp(-t * 1.4)
        + 0.06 * np.sin(2.0 * math.pi * freq * 3.0 * t) * np.exp(-t * 2.5)
    )
    return (sig * env * vel).astype(np.float64)


def synth_hyoshigi(rng: np.random.Generator) -> np.ndarray:
    """Authentic crisp Japanese kamishibai wooden hyoshigi clapper (`カチッ！`)."""
    dur = 0.26
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    # Resonant hardwood strike modes
    wood = (
        0.75 * np.sin(2.0 * math.pi * 1380.0 * t) * np.exp(-t * 42.0)
        + 0.62 * np.sin(2.0 * math.pi * 2490.0 * t + 0.4) * np.exp(-t * 58.0)
        + 0.42 * np.sin(2.0 * math.pi * 3840.0 * t + 0.9) * np.exp(-t * 82.0)
        + 0.20 * np.sin(2.0 * math.pi * 5320.0 * t) * np.exp(-t * 120.0)
    )
    # Sharp 4ms wooden click transient
    click = rng.normal(0.0, 1.0, n) * np.exp(-t * 320.0) * 0.55
    sig = (wood + click) * (1.0 - np.exp(-t * 2600.0))
    return sig


def synth_paper_slide(dur: float, rng: np.random.Generator) -> Tuple[np.ndarray, np.ndarray]:
    """Tactile thick kamishibai paper card pull SFX panning naturally from center to right."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = t / max(1e-6, dur)

    # Simple bandpass-like paper friction texture via difference of moving averages
    noise = rng.normal(0.0, 1.0, n)
    # Fast lowpass (cutoff ~3.5 kHz) minus slower lowpass (~650 Hz)
    k_hi = np.ones(12) / 12.0
    k_lo = np.ones(64) / 64.0
    bp = np.convolve(noise, k_hi, mode="same") - np.convolve(noise, k_lo, mode="same")

    # Velocity-shaped envelope matching the physical tug + brisk slide
    env = np.where(
        u < 0.14,
        0.30 * np.sin((u / 0.14) * math.pi),
        np.sin(np.clip((u - 0.12) / 0.88, 0.0, 1.0) * math.pi) ** 0.75,
    )
    # Subtle woody card-slot whisper resonance
    whisper = 0.08 * np.sin(2.0 * math.pi * 420.0 * t + np.cumsum(bp * 0.2)) * env
    mono = (bp * 1.9 + whisper) * env

    # Pan L -> R across the slide pull
    pan = np.linspace(-0.15, 0.72, n)
    ang = (pan + 1.0) * (math.pi * 0.25)
    return mono * np.cos(ang), mono * np.sin(ang)


def synth_door_wood(dur: float, rng: np.random.Generator) -> np.ndarray:
    """Gentle wooden shutter swing & quiet wooden tap settle."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = t / max(1e-6, dur)
    noise = rng.normal(0.0, 1.0, n)
    soft = np.convolve(noise, np.ones(48) / 48.0, mode="same")
    env = np.sin(u * math.pi) ** 1.4
    creak = 0.12 * np.sin(2.0 * math.pi * (290.0 + 45.0 * np.sin(u * 5.0)) * t) * env
    # Soft wooden stop tap near end
    t_tap = np.maximum(0.0, t - dur * 0.88)
    tap = np.where(t >= dur * 0.88, 0.55 * np.sin(2.0 * math.pi * 340.0 * t_tap) * np.exp(-t_tap * 36.0), 0.0)
    return soft * env * 0.35 + creak + tap


def synth_kitten_mew() -> np.ndarray:
    """Tiny soft adorable kitten 'myaa' vocal glide."""
    dur = 0.36
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = t / dur
    # Gentle upward-then-downward kitten pitch contour
    f0 = 840.0 + 270.0 * np.sin(u * math.pi * 0.92) - 110.0 * (u ** 2)
    ph = np.cumsum(2.0 * math.pi * f0 / SAMPLE_RATE)
    # Soft harmonic timbre (sweet, never piercing)
    sig = (
        0.65 * np.sin(ph)
        + 0.28 * np.sin(2.0 * ph) * (0.4 + 0.6 * np.sin(u * math.pi))
        + 0.10 * np.sin(3.0 * ph) * np.exp(-u * 2.0)
    )
    env = (np.sin(u * math.pi) ** 0.85) * (1.0 - np.exp(-t * 45.0))
    return sig * env


def synth_purr(dur: float, rng: np.random.Generator) -> np.ndarray:
    """Soft cozy kitten purr rumble (~26 Hz modulated breathy warmth)."""
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    noise = rng.normal(0.0, 1.0, n)
    low_n = np.convolve(noise, np.ones(110) / 110.0, mode="same")
    # Classic cat purr pulse (~26 Hz) + gentle breath cycle (~0.45 Hz)
    purr_mod = 0.55 + 0.45 * np.sin(2.0 * math.pi * 26.0 * t)
    breath_mod = 0.65 + 0.35 * np.sin(2.0 * math.pi * 0.42 * t)
    tone = 0.45 * np.sin(2.0 * math.pi * 52.0 * t) + 0.25 * np.sin(2.0 * math.pi * 78.0 * t)
    fade = np.clip(t / 0.35, 0.0, 1.0) * np.clip((dur - t) / 0.35, 0.0, 1.0)
    return (low_n * 1.4 + tone * 0.22) * purr_mod * breath_mod * fade


def synth_tiny_bell() -> np.ndarray:
    """Delicate tiny brass collar bell tinkle (`ちりん♪`)."""
    dur = 0.72
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    sig = (
        0.55 * np.sin(2.0 * math.pi * 3140.0 * t) * np.exp(-t * 7.5)
        + 0.32 * np.sin(2.0 * math.pi * 4980.0 * t + 0.5) * np.exp(-t * 11.0)
        + 0.18 * np.sin(2.0 * math.pi * 6720.0 * t + 1.1) * np.exp(-t * 16.0)
    )
    return sig * (1.0 - np.exp(-t * 800.0))


def build_audio_track(wav_path: Path) -> None:
    """Generate the full 30.0s cozy kamishibai stereo soundtrack + synchronized Foley SFX."""
    total_samples = int(round(DURATION * SAMPLE_RATE))
    rng = np.random.default_rng(2026)

    mus_l = np.zeros(total_samples, dtype=np.float64)
    mus_r = np.zeros(total_samples, dtype=np.float64)
    sfx_l = np.zeros(total_samples, dtype=np.float64)
    sfx_r = np.zeros(total_samples, dtype=np.float64)

    # --- 1. Cozy D-Major Pentatonic Lullaby BGM (1.15s to 29.2s) ---
    # 84 BPM gentle unhurried storyteller pace (beat = 0.7143s)
    beat = 60.0 / 84.0
    t0 = 1.25

    # Warm chord progression (each bar = 4 beats ~ 2.857s; 9 bars covers ~26s + resolving finale!)
    # Format: (bar_index, bass_midi, marimba_arpeggio_midis)
    chords = [
        (0, 50, [62, 66, 69, 73, 69, 66, 69, 74]),  # Dmaj7
        (1, 47, [59, 62, 66, 69, 66, 62, 66, 71]),  # Bm7
        (2, 43, [55, 59, 62, 66, 62, 59, 62, 69]),  # Gmaj7
        (3, 45, [57, 62, 64, 69, 64, 62, 64, 69]),  # A6sus4
        (4, 50, [62, 66, 69, 74, 69, 66, 73, 69]),  # Dmaj9
        (5, 47, [59, 62, 66, 71, 69, 66, 62, 66]),  # Bm7
        (6, 43, [55, 59, 64, 66, 62, 59, 64, 69]),  # Gmaj9
        (7, 45, [57, 61, 64, 69, 66, 64, 61, 64]),  # A6
        (8, 50, [62, 66, 69, 74, 78, 74, 69, 66]),  # Dmaj9 warm resolve
    ]

    for bar_idx, bass_m, arp in chords:
        bar_t = t0 + bar_idx * 4.0 * beat
        if bar_t >= 27.6:
            break
        add_stereo(mus_l, mus_r, bar_t, synth_warm_bass(midi_to_hz(bass_m), 4.1 * beat, 0.21), pan=0.0, gain=1.0)
        for step_i, m_note in enumerate(arp):
            nt = bar_t + step_i * 0.5 * beat
            if nt >= 27.4:
                break
            pan_m = -0.28 + 0.56 * ((step_i % 4) / 3.0)
            vel_m = 0.135 if step_i % 2 == 0 else 0.105
            add_stereo(mus_l, mus_r, nt, synth_marimba(midi_to_hz(m_note), 1.05, vel_m), pan=pan_m)

    # Sweet memorable koto / music-box melody (beat_offset, midi_note, dur_beats, vel)
    melody = [
        # Phrase 1 (Card 1: gentle introduction)
        (0.0, 74, 1.5, 0.24), (1.5, 76, 0.5, 0.20), (2.0, 78, 1.5, 0.25), (3.5, 74, 0.5, 0.19),
        (4.0, 71, 1.5, 0.23), (5.5, 74, 0.5, 0.20), (6.0, 69, 2.0, 0.22),
        # Phrase 2 (Card 2: affectionate head pats)
        (8.0, 71, 1.0, 0.23), (9.0, 74, 1.0, 0.24), (10.0, 78, 1.5, 0.26), (11.5, 76, 0.5, 0.21),
        (12.0, 74, 1.5, 0.24), (13.5, 71, 0.5, 0.19), (14.0, 73, 2.0, 0.22),
        # Phrase 3 (Card 3: chin scratch bliss — brighter tender peak)
        (16.0, 78, 1.0, 0.26), (17.0, 81, 1.0, 0.27), (18.0, 78, 1.0, 0.24), (19.0, 76, 1.0, 0.23),
        (20.0, 74, 1.5, 0.25), (21.5, 71, 0.5, 0.20), (22.0, 74, 2.0, 0.24),
        # Phrase 4 (Card 4: golden-hour lap kneading)
        (24.0, 76, 1.0, 0.24), (25.0, 78, 1.0, 0.25), (26.0, 81, 1.5, 0.27), (27.5, 78, 0.5, 0.22),
        (28.0, 76, 1.5, 0.24), (29.5, 74, 0.5, 0.21), (30.0, 73, 2.0, 0.23),
        # Phrase 5 (Card 5: secret smile at twilight — tender high shimmer)
        (32.0, 78, 1.5, 0.25), (33.5, 76, 0.5, 0.21), (34.0, 74, 1.5, 0.24), (35.5, 71, 0.5, 0.20),
    ]
    for b_off, note_m, d_beats, vel in melody:
        nt = t0 + b_off * beat
        if nt < 26.8:
            add_stereo(mus_l, mus_r, nt, synth_koto_celesta(midi_to_hz(note_m), d_beats * beat + 0.65, vel), pan=0.14)

    # Ritardando warm closing music-box arpeggio (Card 6 finale, 26.3s - 29.0s)
    for k, (dt_f, m_f, vel_f) in enumerate((
        (26.35, 62, 0.20),
        (26.62, 66, 0.21),
        (26.92, 69, 0.22),
        (27.28, 74, 0.25),
        (27.72, 78, 0.26),
        (28.22, 86, 0.23),
    )):
        add_stereo(mus_l, mus_r, dt_f, synth_koto_celesta(midi_to_hz(m_f), 2.1, vel_f), pan=-0.18 + k * 0.08)
    add_stereo(mus_l, mus_r, 26.30, synth_warm_bass(midi_to_hz(50), 2.9, 0.19), pan=0.0)

    # Gentle cozy room reverb / multi-tap stereo warmth on music bus
    rev_l = mus_l.copy()
    rev_r = mus_r.copy()
    for d_ms, g_tap in ((47, 0.16), (83, 0.11), (131, 0.075), (189, 0.045)):
        shift = int(round(d_ms * SAMPLE_RATE / 1000.0))
        if shift < total_samples:
            rev_l[shift:] += mus_r[:-shift] * g_tap
            rev_r[shift:] += mus_l[:-shift] * g_tap

    # --- 2. Synchronized Kamishibai & Kitten Foley SFX ---
    # Opening hyoshigi double claps (`カチッ！ カチッ！`) & closing clap
    add_stereo(sfx_l, sfx_r, 0.25, synth_hyoshigi(rng), pan=-0.06, gain=0.52)
    add_stereo(sfx_l, sfx_r, 0.62, synth_hyoshigi(rng), pan=0.06, gain=0.56)
    add_stereo(sfx_l, sfx_r, 29.58, synth_hyoshigi(rng), pan=0.0, gain=0.46)

    # Wooden shutter doors opening & closing
    add_stereo(sfx_l, sfx_r, 0.96, synth_door_wood(1.12, rng), pan=0.0, gain=0.22)
    add_stereo(sfx_l, sfx_r, 28.58, synth_door_wood(0.95, rng), pan=0.0, gain=0.20)

    # 5 Authentic kamishibai card slide-pull transitions (panning L -> R!)
    for pull_t in (6.20, 11.15, 16.10, 20.95, 25.30):
        pl, pr = synth_paper_slide(0.74, rng)
        i0 = int(round(pull_t * SAMPLE_RATE))
        n_s = min(len(pl), total_samples - i0)
        if i0 >= 0 and n_s > 0:
            sfx_l[i0 : i0 + n_s] += pl[:n_s] * 0.44
            sfx_r[i0 : i0 + n_s] += pr[:n_s] * 0.44

    # Cute tiny kitten mew in Card 1 (`みゃあ♪` at 3.58s)
    add_stereo(sfx_l, sfx_r, 3.58, synth_kitten_mew(), pan=0.24, gain=0.16)

    # Soft cozy purring during petting, chin scratches & lap kneading
    add_stereo(sfx_l, sfx_r, 7.60, synth_purr(3.25, rng), pan=0.16, gain=0.14)
    add_stereo(sfx_l, sfx_r, 12.15, synth_purr(3.75, rng), pan=0.14, gain=0.17)
    add_stereo(sfx_l, sfx_r, 17.30, synth_purr(3.25, rng), pan=0.04, gain=0.13)

    # Tiny brass collar bell tinkles (`ちりん♪`) synced to Card 3 & softly in Card 4
    add_stereo(sfx_l, sfx_r, 13.20, synth_tiny_bell(), pan=0.18, gain=0.15)
    add_stereo(sfx_l, sfx_r, 14.85, synth_tiny_bell(), pan=0.18, gain=0.14)
    add_stereo(sfx_l, sfx_r, 18.45, synth_tiny_bell(), pan=0.05, gain=0.09)

    # --- 3. Mix, Warm Soft-Limit & Write 16-bit Stereo WAV ---
    mix_l = rev_l * 0.88 + sfx_l
    mix_r = rev_r * 0.88 + sfx_r

    # Clean smooth boundary fade-in (20ms) and fade-out (180ms)
    fi = int(round(0.02 * SAMPLE_RATE))
    fo = int(round(0.18 * SAMPLE_RATE))
    mix_l[:fi] *= np.linspace(0.0, 1.0, fi)
    mix_r[:fi] *= np.linspace(0.0, 1.0, fi)
    mix_l[-fo:] *= np.linspace(1.0, 0.0, fo)
    mix_r[-fo:] *= np.linspace(1.0, 0.0, fo)

    # Gentle soft limiter + normalization to -1.5 dBFS
    peak = max(1e-6, float(max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r)))))
    scale = 0.84 / peak
    mix_l = np.tanh(mix_l * scale * 1.06) / math.tanh(1.06)
    mix_r = np.tanh(mix_r * scale * 1.06) / math.tanh(1.06)

    stereo = np.empty((total_samples, 2), dtype=np.int16)
    stereo[:, 0] = np.clip(mix_l * 32767.0, -32768, 32767).astype(np.int16)
    stereo[:, 1] = np.clip(mix_r * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(stereo.tobytes())


# ---------------------------------------------------------------------------
# Main 30-Second Frame Pipeline & FFmpeg Muxing
# ---------------------------------------------------------------------------


def get_timeline_state(t: float) -> Tuple[int, Optional[int], float, float, str, List[str], float, int]:
    """
    Resolve exact card indices, pull progress, door open progress, and caption state at time `t`.
    Returns:
      (curr_idx, next_idx, pull_u, door_open, cap_badge, cap_lines, cap_alpha, progress_dot)
    """
    # Door open state: closed (0.0) -> open (1.0) -> closed (0.0)
    if t < DOOR_OPEN_START:
        door_open = 0.0
    elif t < DOOR_OPEN_END:
        door_open = ease_in_out_cubic((t - DOOR_OPEN_START) / (DOOR_OPEN_END - DOOR_OPEN_START))
    elif t < DOOR_CLOSE_START:
        door_open = 1.0
    elif t < DOOR_CLOSE_END:
        door_open = 1.0 - ease_in_out_cubic((t - DOOR_CLOSE_START) / (DOOR_CLOSE_END - DOOR_CLOSE_START))
    else:
        door_open = 0.0

    # Active card & slide-pull transition
    curr_idx = 5
    next_idx: Optional[int] = None
    pull_u = 0.0
    for idx, _enter, hold_end, pull_end in CARD_TIMINGS:
        if t < pull_end or idx == 5:
            curr_idx = idx
            if idx < 5 and t >= hold_end:
                next_idx = idx + 1
                pull_u = clamp((t - hold_end) / (pull_end - hold_end), 0.0, 1.0)
            break

    # Caption badge, lines, and smooth alpha envelope
    if t < OPEN_END:
        cap_badge, cap_lines = OPENING_CAPTION
        cap_alpha = smoothstep(t / 0.35) * smoothstep((OPEN_END - t) / 0.25)
        dot_idx = -1
    elif t >= DOOR_CLOSE_START:
        cap_badge, cap_lines = CARD_CAPTIONS[5]
        cap_alpha = smoothstep((DOOR_CLOSE_START + 0.45 - t) / 0.45)
        dot_idx = 5
    else:
        # Match caption to active visible card (fades out cleanly during slide-pull, fades in as new card settles)
        cap_idx = curr_idx
        if next_idx is not None and pull_u > 0.55:
            cap_idx = next_idx
        cap_badge, cap_lines = CARD_CAPTIONS[cap_idx]
        dot_idx = cap_idx
        if cap_idx == 0:
            c_start, c_end = OPEN_END, CARD_TIMINGS[0][2]
        else:
            c_start = CARD_TIMINGS[cap_idx - 1][3] - 0.18
            c_end = CARD_TIMINGS[cap_idx][2]
        in_a = smoothstep((t - c_start) / 0.28)
        out_a = smoothstep((c_end + 0.18 - t) / 0.24) if cap_idx < 5 else 1.0
        cap_alpha = in_a * out_a

    return curr_idx, next_idx, pull_u, door_open, cap_badge, cap_lines, cap_alpha, dot_idx


def main() -> None:
    ffmpeg_bin = find_ffmpeg()

    print("1/4 Building washi paper & cedar kamishibai stage assets...", flush=True)
    washi_mul, washi_overlay = build_washi_texture(WIN_W, WIN_H, seed=108)
    stage = build_stage_assets()

    print("2/4 Painting 6 hand-crafted watercolor kamishibai cards (2x supersampled)...", flush=True)
    card_kits = [
        build_card_1(washi_mul),
        build_card_2(washi_mul),
        build_card_3(washi_mul),
        build_card_4(washi_mul),
        build_card_5(washi_mul),
        build_card_6(washi_mul),
    ]

    with tempfile.TemporaryDirectory(prefix="kamishibai_sayo_mochi_") as tmpdir:
        tmp_path = Path(tmpdir)
        wav_path = tmp_path / "soundtrack.wav"
        ffmpeg_log_path = tmp_path / "ffmpeg.log"

        print("3/4 Synthesizing cozy pentatonic music & kamishibai/kitten SFX...", flush=True)
        build_audio_track(wav_path)

        print(f"4/4 Rendering {TOTAL_FRAMES} frames (1280x720 @ {FPS} fps) -> {OUT_PATH}", flush=True)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(FPS),
            "-i", "-",
            "-i", str(wav_path),
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(OUT_PATH),
        ]

        with open(ffmpeg_log_path, "wb") as log_file:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=log_file,
            )
            assert proc.stdin is not None

            try:
                for f_idx in range(TOTAL_FRAMES):
                    t = f_idx / float(FPS)
                    curr_idx, next_idx, pull_u, door_open, cap_badge, cap_lines, cap_alpha, dot_idx = get_timeline_state(t)

                    # Start from cozy room backdrop
                    frame = stage["bg"].copy()

                    # Render inner kamishibai card viewport (skipped only if doors are completely shut)
                    if door_open > 0.002:
                        t_curr_local = max(0.0, t - (OPEN_END if curr_idx == 0 else CARD_TIMINGS[curr_idx - 1][3]))
                        curr_img = render_card_frame(curr_idx, card_kits[curr_idx], t_curr_local, t, washi_overlay)
                        next_img = None
                        if next_idx is not None and pull_u > 0.0001:
                            next_img = render_card_frame(next_idx, card_kits[next_idx], 0.0, t, washi_overlay)
                        viewport = compose_card_slide(curr_img, next_img, pull_u)
                        viewport.alpha_composite(stage["aperture_shadow"])
                        frame.paste(viewport, (WIN_X, WIN_Y))

                    # Composite solid cedar wooden kamishibai theater frame OVER card edges
                    frame.alpha_composite(stage["frame_overlay"])

                    # Composite 3D hinged wooden shutter doors (open smoothly at sides, closed at intro/outro)
                    composite_shutter_doors(frame, stage, door_open)

                    # Composite Japanese washi narration caption strip below stage
                    draw_caption_bar(frame, stage, cap_badge, cap_lines, cap_alpha, dot_idx)

                    # Stream raw RGB24 frame directly into ffmpeg
                    proc.stdin.write(frame.convert("RGB").tobytes())

                    if (f_idx + 1) % 120 == 0 or f_idx + 1 == TOTAL_FRAMES:
                        print(f"    rendered {f_idx + 1}/{TOTAL_FRAMES} frames ({t:5.2f}s)", flush=True)
            finally:
                proc.stdin.close()

            rc = proc.wait()

        if rc != 0:
            err_txt = ffmpeg_log_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"ffmpeg failed with exit code {rc}:\n{err_txt}")

    print(f"Done! Saved kamishibai video to: {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
