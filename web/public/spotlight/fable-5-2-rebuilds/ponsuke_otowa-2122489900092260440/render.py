#!/usr/bin/env python3
"""
『あかりの紙舟』 (Akari no Kamibune — The Little Paper Boat of Light)
====================================================================
Complete standalone procedural watercolor picture-book animated MV renderer.

- Output: 1280x720, 24 fps, 45.0 seconds (1080 frames), H.264 + AAC stereo MP4
          saved beside this script at Path(__file__).resolve().parent / "output.mp4"
- Dependencies: Python standard library, Pillow (PIL), NumPy, /opt/homebrew/bin/ffmpeg
- Audio: Original 45-second 3/4 waltz (96 BPM, F Major, 24 bars) synthesized in stereo
         with felt piano, music-box/celesta, warm detuned bowed strings, harp glissandi,
         delicate rain/breeze/ocean ambience, and FFT concert-hall convolution reverb.
- Visuals: Hand-painted cold-press washi paper grain (8 fps subtle boil), wet-on-wet
           watercolor edge darkening & granulation, 6 completely distinct visual scenes
           and animation styles, 5 unique watercolor/storybook transitions, and
           synchronized original 4-stanza (16-line) poetic Japanese lyrics using
           verified macOS CJK system fonts with automatic .notdef glyph fallback.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Global Video / Audio Constants
# ---------------------------------------------------------------------------
WIDTH = 1280
HEIGHT = 720
FPS = 24
DURATION = 45.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 1080 exact
SAMPLE_RATE = 44100

# Musical timing: 96 BPM in gentle 3/4 picture-book waltz
# 1 beat = 0.625s (15 frames), 1 bar = 1.875s (45 frames), 4 bars = 7.5s (180 frames)
# 24 bars = 45.0s (1080 frames) exact
BPM = 96.0
BEAT_DUR = 60.0 / BPM          # 0.625s
BAR_DUR = 3.0 * BEAT_DUR       # 1.875s
SCENE_DUR = 4.0 * BAR_DUR      # 7.500s

PRIMARY_FONT_PATH = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FALLBACK_FONT_PATH = "/System/Library/Fonts/STHeiti Medium.ttc"
DEFAULT_FFMPEG = "/opt/homebrew/bin/ffmpeg"

# Pillow 9 / 10 / 11 / 12 resampling compatibility
_RESAMPLE = getattr(Image, "Resampling", Image)
RESAMPLE_BILINEAR = _RESAMPLE.BILINEAR
RESAMPLE_BICUBIC = _RESAMPLE.BICUBIC
RESAMPLE_LANCZOS = _RESAMPLE.LANCZOS

# Precomputed alpha scaling lookup tables for fast PIL pasting
ALPHA_LUTS: List[List[int]] = [
    [int(round(v * k / 255.0)) for v in range(256)] for k in range(256)
]

PAPER_CREAM = (250, 242, 228)


# ---------------------------------------------------------------------------
# Original 4-Stanza Poetic Japanese Lyric Story
# ---------------------------------------------------------------------------
TITLE_TEXT = "あかりの紙舟"
TITLE_SUB = "小さな光と、夜明けまでの旅"
END_TEXT = "おわり"

# (start_s, end_s, line1, line2, line2_delay_s, theme)
# theme: "dark" (ivory ink on dusk watercolor wash) | "dawn" (deep sepia ink on cream wash)
LYRIC_COUPLETS: List[Tuple[float, float, str, str, float, str]] = [
    # 【第一連】夕雨の出発 (Stanza 1: Evening rain & departure)
    (3.60, 6.95, "夕雨の　しずくをうけて", "白い紙舟　そっと灯る", 0.90, "dark"),
    (8.15, 12.85, "水たまりの　空をすべり", "静かな川へ　こぎだすよ", 1.15, "dark"),
    # 【第二連】灯りの森 (Stanza 2: The lantern forest)
    (15.60, 18.65, "深い森に　ゆれる灯り", "木々のあいだ　風がかおる", 0.80, "dark"),
    (18.90, 21.95, "迷わないでと　ほたるの火が", "金の道すじ　照らしてる", 0.80, "dark"),
    # 【第三連】星の海と夢の舟団 (Stanza 3: Starry sea & flotilla of dreams)
    (23.15, 27.95, "森をぬければ　星の海", "夜空と波が　ひとつに溶ける", 1.15, "dark"),
    (30.65, 35.65, "銀のさざなみ　歌をのせて", "たくさんの夢　空へひらく", 1.15, "dark"),
    # 【第四連】あたたかな夜明けの港 (Stanza 4: Warm dawn harbor)
    (38.10, 40.65, "淡い朝日が　海を染めて", "あたたかな港　もうすぐそこ", 0.70, "dawn"),
    (40.80, 43.25, "小さな光は　胸にのこる", "新しい朝へ　おはよう", 0.70, "dawn"),
]


# ---------------------------------------------------------------------------
# Basic Math & Color Utilities
# ---------------------------------------------------------------------------
def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    u = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def lerp_color(
    c0: Tuple[int, int, int], c1: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    u = clamp(t, 0.0, 1.0)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * u)),
        int(round(c0[1] + (c1[1] - c0[1]) * u)),
        int(round(c0[2] + (c1[2] - c0[2]) * u)),
    )


def beat_pulse(t: float, period: float = BAR_DUR, decay: float = 4.2) -> float:
    phase = (t % period) / period
    attack = min(1.0, phase * 18.0)
    return attack * math.exp(-phase * decay)


def hash1(n: float) -> float:
    x = math.sin(n * 127.1 + 311.7) * 43758.5453123
    return x - math.floor(x)


# ---------------------------------------------------------------------------
# Procedural Noise & Watercolor Image Helpers
# ---------------------------------------------------------------------------
def value_noise_2d(
    h: int, w: int, grid_h: int, grid_w: int, rng: np.random.Generator
) -> np.ndarray:
    gh = max(1, int(grid_h))
    gw = max(1, int(grid_w))
    grid = rng.random((gh + 1, gw + 1), dtype=np.float32)
    ys = np.linspace(0.0, float(gh), h, endpoint=False, dtype=np.float32)
    xs = np.linspace(0.0, float(gw), w, endpoint=False, dtype=np.float32)
    yi = np.minimum(ys.astype(np.int32), gh - 1)
    xi = np.minimum(xs.astype(np.int32), gw - 1)
    yf = np.clip(ys - yi, 0.0, 1.0)
    xf = np.clip(xs - xi, 0.0, 1.0)
    yf = yf * yf * (3.0 - 2.0 * yf)
    xf = xf * xf * (3.0 - 2.0 * xf)
    v00 = grid[yi[:, None], xi[None, :]]
    v10 = grid[yi[:, None], xi[None, :] + 1]
    v01 = grid[yi[:, None] + 1, xi[None, :]]
    v11 = grid[yi[:, None] + 1, xi[None, :] + 1]
    top = v00 + (v10 - v00) * xf[None, :]
    bot = v01 + (v11 - v01) * xf[None, :]
    return (top + (bot - top) * yf[:, None]).astype(np.float32)


def fbm_noise_2d(
    h: int,
    w: int,
    octaves: Sequence[Tuple[int, int, float]],
    rng: np.random.Generator,
) -> np.ndarray:
    acc = np.zeros((h, w), dtype=np.float32)
    total = 0.0
    for gh, gw, wt in octaves:
        acc += value_noise_2d(h, w, gh, gw, rng) * float(wt)
        total += float(wt)
    if total > 0.0:
        acc /= total
    return acc


def make_vertical_gradient(
    w: int, h: int, stops: Sequence[Tuple[float, Tuple[int, int, int]]]
) -> np.ndarray:
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    ps = np.array([s[0] for s in stops], dtype=np.float32)
    out = np.empty((h, w, 3), dtype=np.float32)
    for ch in range(3):
        cs = np.array([s[1][ch] for s in stops], dtype=np.float32)
        col = np.interp(ys, ps, cs).astype(np.float32)
        out[:, :, ch] = col[:, None]
    return out


def add_watercolor_washes(
    base_f32: np.ndarray,
    rng: np.random.Generator,
    colors: Sequence[Tuple[int, int, int]],
    count: int = 12,
    alpha_range: Tuple[float, float] = (0.08, 0.22),
    radius_range: Tuple[float, float] = (0.18, 0.48),
    gran_strength: float = 0.07,
) -> np.ndarray:
    h, w, _ = base_f32.shape
    out = base_f32.copy()
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    noise = fbm_noise_2d(h, w, [(5, 8, 0.55), (14, 22, 0.30), (36, 56, 0.15)], rng)
    for i in range(count):
        cx = float(rng.uniform(-0.05, 1.05))
        cy = float(rng.uniform(-0.05, 1.05))
        rx = float(rng.uniform(radius_range[0], radius_range[1]))
        ry = rx * float(rng.uniform(0.55, 1.35))
        dist = np.sqrt(((xx - cx) / max(rx, 0.05)) ** 2 + ((yy - cy) / max(ry, 0.05)) ** 2)
        dist = dist + (noise - 0.5) * 0.55
        mask = np.clip(1.0 - dist, 0.0, 1.0)
        mask = mask * mask * (3.0 - 2.0 * mask)
        # Subtle watercolor drying ring around outer edge of wash
        ring = np.clip(mask * (1.0 - mask) * 4.0, 0.0, 1.0)
        a = float(rng.uniform(alpha_range[0], alpha_range[1]))
        c = np.array(colors[i % len(colors)], dtype=np.float32)
        blend = np.clip(mask * a + ring * a * 0.35, 0.0, 0.85)[:, :, None]
        out = out * (1.0 - blend) + c[None, None, :] * blend
    # Pigment granulation across canvas
    fine = value_noise_2d(h, w, max(24, h // 10), max(32, w // 10), rng)
    mod = 1.0 + (noise - 0.5) * gran_strength + (fine - 0.5) * (gran_strength * 0.75)
    out = np.clip(out * mod[:, :, None], 0.0, 255.0)
    return out


def watercolorize_rgba(
    img: Image.Image,
    rng: np.random.Generator,
    edge_darken: float = 0.22,
    gran: float = 0.14,
    blur_r: float = 1.6,
    wobble: float = 0.22,
    sat_rim: float = 0.24,
) -> Image.Image:
    """Apply authentic wet-on-wet edge wobble, pigment drying rim, and granulation."""
    w, h = img.size
    arr = np.asarray(img, dtype=np.float32) / 255.0
    rgb = arr[:, :, :3].copy()
    a_orig = arr[:, :, 3]
    a_band = img.getchannel("A")
    a_blur = (
        np.asarray(a_band.filter(ImageFilter.GaussianBlur(radius=blur_r)), dtype=np.float32)
        / 255.0
    )
    a_wide = (
        np.asarray(
            a_band.filter(ImageFilter.GaussianBlur(radius=max(1.2, blur_r * 2.7))),
            dtype=np.float32,
        )
        / 255.0
    )
    gh1 = max(4, min(28, h // 16))
    gw1 = max(4, min(40, w // 16))
    n1 = value_noise_2d(h, w, gh1, gw1, rng)
    n2 = value_noise_2d(h, w, max(8, min(90, h // 5)), max(8, min(140, w // 5)), rng)
    edge_zone = 4.0 * a_blur * (1.0 - a_blur)
    a_new = np.clip(a_orig * 0.62 + a_blur * 0.38 + (n1 - 0.5) * wobble * edge_zone, 0.0, 1.0)
    # Inner coffee-ring drying rim
    rim = np.clip(a_new * (1.0 - a_wide) * 2.5, 0.0, 1.0)
    rgb *= 1.0 - rim[:, :, None] * edge_darken
    if sat_rim > 0.0:
        lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        rgb = lum[:, :, None] + (rgb - lum[:, :, None]) * (1.0 + rim[:, :, None] * sat_rim)
    wash_mod = 1.0 + (n1 - 0.5) * gran + (n2 - 0.5) * (gran * 0.65)
    rgb = np.clip(rgb * wash_mod[:, :, None], 0.0, 1.0)
    out = np.empty((h, w, 4), dtype=np.uint8)
    out[:, :, :3] = np.clip(rgb * 255.0, 0.0, 255.0).astype(np.uint8)
    out[:, :, 3] = np.clip(a_new * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out)


def safe_ellipse(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    fill: Optional[Tuple[int, ...]] = None,
    outline: Optional[Tuple[int, ...]] = None,
    width: int = 1,
) -> None:
    if rx <= 0.25 or ry <= 0.25:
        return
    box = [cx - rx, cy - ry, cx + rx, cy + ry]
    if outline is not None:
        draw.ellipse(box, fill=fill, outline=outline, width=max(1, int(width)))
    else:
        draw.ellipse(box, fill=fill)


def draw_sketch_line(
    draw: ImageDraw.ImageDraw,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    color: Tuple[int, ...],
    width: int = 1,
    jitter: float = 1.1,
    seed: float = 0.0,
) -> None:
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    dist = math.hypot(dx, dy)
    if dist < 1.0:
        return
    steps = max(2, min(28, int(dist / 12.0)))
    nx = -dy / dist
    ny = dx / dist
    pts: List[Tuple[float, float]] = []
    for i in range(steps + 1):
        u = i / steps
        env = math.sin(math.pi * u)
        off = (hash1(seed + i * 7.31) - 0.5) * 2.0 * jitter * env
        pts.append((p0[0] + dx * u + nx * off, p0[1] + dy * u + ny * off))
    draw.line(pts, fill=color, width=max(1, int(width)))


def draw_sketch_poly(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    color: Tuple[int, ...],
    width: int = 1,
    jitter: float = 1.0,
    seed: float = 0.0,
    closed: bool = True,
) -> None:
    n = len(pts)
    if n < 2:
        return
    count = n if closed else n - 1
    for i in range(count):
        draw_sketch_line(
            draw, pts[i], pts[(i + 1) % n], color, width=width, jitter=jitter, seed=seed + i * 19.7
        )


def composite_rgba(dst: Image.Image, src: Image.Image, x0: int, y0: int) -> None:
    """Clipped alpha_composite of RGBA src onto RGBA dst."""
    dw, dh = dst.size
    sw, sh = src.size
    if x0 >= dw or y0 >= dh or x0 + sw <= 0 or y0 + sh <= 0:
        return
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    cw = min(x0 + sw, dw) - dx0
    ch = min(y0 + sh, dh) - dy0
    if cw <= 0 or ch <= 0:
        return
    if sx0 == 0 and sy0 == 0 and cw == sw and ch == sh:
        dst.alpha_composite(src, (dx0, dy0))
    else:
        dst.alpha_composite(src.crop((sx0, sy0, sx0 + cw, sy0 + ch)), (dx0, dy0))


def paste_rgba(
    dst_rgb: Image.Image,
    sprite: Image.Image,
    cx: float,
    cy: float,
    alpha: float = 1.0,
    scale: float = 1.0,
    angle: float = 0.0,
) -> None:
    """Fast straight-alpha paste of RGBA sprite onto opaque RGB canvas."""
    if alpha <= 0.004 or scale <= 0.005:
        return
    im = sprite
    if abs(scale - 1.0) > 1e-3:
        nw = max(1, int(round(im.width * scale)))
        nh = max(1, int(round(im.height * scale)))
        im = im.resize((nw, nh), RESAMPLE_BILINEAR)
    if abs(angle) > 0.05:
        im = im.rotate(angle, resample=RESAMPLE_BILINEAR, expand=True)
    x0 = int(round(cx - im.width * 0.5))
    y0 = int(round(cy - im.height * 0.5))
    if x0 >= dst_rgb.width or y0 >= dst_rgb.height or x0 + im.width <= 0 or y0 + im.height <= 0:
        return
    a_band = im.getchannel("A")
    if alpha < 0.996:
        k = max(0, min(255, int(round(alpha * 255.0))))
        a_band = a_band.point(ALPHA_LUTS[k])
    dst_rgb.paste(im, (x0, y0), a_band)


def make_glow_kernel(size: int, power: float = 2.3) -> np.ndarray:
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    yy, xx = np.meshgrid(lin, lin, indexing="ij")
    r = np.sqrt(xx * xx + yy * yy)
    outer = np.clip(1.0 - r, 0.0, 1.0) ** power
    core = np.exp(-r * r * 5.6) * (r < 1.0)
    k = 0.58 * outer + 0.42 * core
    k *= np.clip((1.0 - r) * 6.0, 0.0, 1.0)
    return k.astype(np.float32)


def blit_additive(
    arr_u8: np.ndarray,
    kernel: np.ndarray,
    cx: float,
    cy: float,
    color: Tuple[float, float, float],
    strength: float = 1.0,
) -> None:
    """Soft screen-weighted additive glow on bounding-box slice of uint8 RGB array."""
    if strength <= 0.003:
        return
    kh, kw = kernel.shape
    h, w, _ = arr_u8.shape
    x0 = int(round(cx - kw * 0.5))
    y0 = int(round(cy - kh * 0.5))
    x1 = x0 + kw
    y1 = y0 + kh
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        return
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    cw = min(x1, w) - dx0
    ch = min(y1, h) - dy0
    if cw <= 0 or ch <= 0:
        return
    k_slice = kernel[sy0 : sy0 + ch, sx0 : sx0 + cw, None]
    col = np.array(color, dtype=np.float32) * float(strength)
    dst = arr_u8[dy0 : dy0 + ch, dx0 : dx0 + cw].astype(np.float32)
    add = k_slice * col[None, None, :]
    out = dst + add * (1.0 - dst * (0.45 / 255.0))
    arr_u8[dy0 : dy0 + ch, dx0 : dx0 + cw] = np.clip(out, 0.0, 255.0).astype(np.uint8)


def ripple_reflection(
    src_u8: np.ndarray,
    t: float,
    amp_top: float,
    amp_bot: float,
    freq1: float = 28.0,
    spd1: float = 2.6,
    freq2: float = 64.0,
    spd2: float = -4.1,
) -> np.ndarray:
    rh, w, _ = src_u8.shape
    y_norm = np.linspace(0.0, 1.0, rh, dtype=np.float32)
    amp = amp_top + (amp_bot - amp_top) * (y_norm ** 1.15)
    shift = amp * (
        0.65 * np.sin(y_norm * freq1 + t * spd1)
        + 0.35 * np.sin(y_norm * freq2 + t * spd2)
    )
    si = np.round(shift).astype(np.int32)
    yi = np.arange(rh, dtype=np.int32)[:, None]
    xi = np.clip(np.arange(w, dtype=np.int32)[None, :] + si[:, None], 0, w - 1)
    return src_u8[yi, xi]


# ---------------------------------------------------------------------------
# Verified macOS Japanese/CJK Font Loader & Zero-Tofu Renderer
# ---------------------------------------------------------------------------
class JapaneseFontPair:
    def __init__(self, size: int, prefer_bold: bool = False) -> None:
        self.size = size
        self.primary = self._load_face(PRIMARY_FONT_PATH, size, prefer_bold)
        self.fallback = self._load_face(FALLBACK_FONT_PATH, size, prefer_bold)
        if self.primary is None and self.fallback is None:
            raise RuntimeError(
                f"Neither verified macOS CJK font was found: "
                f"{PRIMARY_FONT_PATH}, {FALLBACK_FONT_PATH}"
            )
        if self.primary is None:
            self.primary = self.fallback
        self._notdef_primary = self._get_sig(self.primary, "\u0378")
        self._glyph_cache: Dict[str, ImageFont.FreeTypeFont] = {}

    @staticmethod
    def _load_face(
        path: str, size: int, prefer_bold: bool
    ) -> Optional[ImageFont.FreeTypeFont]:
        if not Path(path).exists():
            return None
        loaded: List[Tuple[int, ImageFont.FreeTypeFont, str]] = []
        for idx in range(6):
            try:
                f = ImageFont.truetype(path, size=size, index=idx)
                style = " ".join(str(x) for x in f.getname()).lower()
                loaded.append((idx, f, style))
            except OSError:
                break
        if not loaded:
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                return None
        if prefer_bold:
            for _, f, style in loaded:
                if any(tok in style for tok in ("w6", "bold", "semibold", "w5", "medium")):
                    return f
        else:
            for _, f, style in loaded:
                if any(tok in style for tok in ("w3", "regular", "light")):
                    return f
        return loaded[0][1]

    @staticmethod
    def _get_sig(
        font: Optional[ImageFont.FreeTypeFont], ch: str
    ) -> Optional[Tuple[Tuple[int, int], bytes]]:
        if font is None:
            return None
        try:
            m = font.getmask(ch)
            return (m.size, bytes(m))
        except Exception:
            return None

    def font_for_char(self, ch: str) -> ImageFont.FreeTypeFont:
        assert self.primary is not None
        if ch.isspace():
            return self.primary
        cached = self._glyph_cache.get(ch)
        if cached is not None:
            return cached
        sig = self._get_sig(self.primary, ch)
        missing = False
        if sig is None or sig[0] == (0, 0):
            missing = True
        elif (
            self._notdef_primary is not None
            and self._notdef_primary[0] != (0, 0)
            and sig == self._notdef_primary
        ):
            missing = True
        chosen = self.fallback if (missing and self.fallback is not None) else self.primary
        self._glyph_cache[ch] = chosen
        return chosen

    def all_primary(self, text: str) -> bool:
        assert self.primary is not None
        return all(self.font_for_char(ch) is self.primary for ch in text)

    def measure(self, text: str, tracking: float = 1.5) -> Tuple[float, float, float]:
        """Returns (width, height, top_offset)."""
        assert self.primary is not None
        if self.all_primary(text) and abs(tracking) < 0.05:
            bb = self.primary.getbbox(text)
            return (float(bb[2] - bb[0]), float(bb[3] - bb[1]), float(bb[1]))
        total_w = 0.0
        min_y = 9999.0
        max_y = -9999.0
        for i, ch in enumerate(text):
            f = self.font_for_char(ch)
            adv = float(f.getlength(ch)) if hasattr(f, "getlength") else float(f.getbbox(ch)[2])
            if not ch.isspace():
                bb = f.getbbox(ch)
                min_y = min(min_y, float(bb[1]))
                max_y = max(max_y, float(bb[3]))
            total_w += adv + (tracking if i < len(text) - 1 else 0.0)
        if min_y > max_y:
            min_y, max_y = 0.0, float(self.size)
        return (total_w, max_y - min_y, min_y)

    def draw_centered(
        self,
        draw: ImageDraw.ImageDraw,
        cx: float,
        cy: float,
        text: str,
        fill: Tuple[int, int, int, int],
        tracking: float = 2.0,
        stroke_width: int = 0,
        stroke_fill: Optional[Tuple[int, int, int, int]] = None,
    ) -> float:
        tw, th, top_off = self.measure(text, tracking=tracking)
        x = cx - tw * 0.5
        y = cy - th * 0.5 - top_off
        for i, ch in enumerate(text):
            f = self.font_for_char(ch)
            if not ch.isspace():
                if stroke_width > 0 and stroke_fill is not None:
                    draw.text(
                        (x, y),
                        ch,
                        font=f,
                        fill=fill,
                        stroke_width=stroke_width,
                        stroke_fill=stroke_fill,
                    )
                else:
                    draw.text((x, y), ch, font=f, fill=fill)
            adv = float(f.getlength(ch)) if hasattr(f, "getlength") else float(f.getbbox(ch)[2])
            x += adv + (tracking if i < len(text) - 1 else 0.0)
        return tw


# ---------------------------------------------------------------------------
# Procedural Stereo Soundtrack Synthesis (Pure NumPy, 44.1 kHz, 3/4 Waltz)
# ---------------------------------------------------------------------------
_NOTE_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_hz(name: str) -> float:
    base = _NOTE_SEMITONES[name[0].upper()]
    idx = 1
    if idx < len(name) and name[idx] == "#":
        base += 1
        idx += 1
    elif idx < len(name) and name[idx] == "b":
        base -= 1
        idx += 1
    octave = int(name[idx:])
    midi = (octave + 1) * 12 + base
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _add_stereo(
    buf_l: np.ndarray,
    buf_r: np.ndarray,
    sig: np.ndarray,
    start_s: float,
    pan: float = 0.0,
    gain: float = 1.0,
) -> None:
    i0 = int(round(start_s * SAMPLE_RATE))
    if i0 >= len(buf_l) or i0 + len(sig) <= 0:
        return
    s0 = max(0, -i0)
    d0 = max(0, i0)
    n = min(len(sig) - s0, len(buf_l) - d0)
    if n <= 0:
        return
    angle = (clamp(pan, -1.0, 1.0) + 1.0) * 0.25 * math.pi
    gl = float(gain) * math.cos(angle)
    gr = float(gain) * math.sin(angle)
    sl = sig[s0 : s0 + n]
    buf_l[d0 : d0 + n] += sl * gl
    buf_r[d0 : d0 + n] += sl * gr


def synth_felt_piano(freq: float, dur: float, vel: float = 0.7) -> np.ndarray:
    """Warm upright felt piano with gentle inharmonicity and soft hammer attack."""
    total = dur + 1.15
    n = max(1, int(total * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    inh = 0.00016
    weights = [1.0, 0.42, 0.19, 0.095, 0.048, 0.022, 0.010]
    brightness = 0.65 + 0.55 * vel
    sig = np.zeros(n, dtype=np.float32)
    two_pi = np.float32(2.0 * math.pi)
    for k, w in enumerate(weights, start=1):
        fk = freq * k * math.sqrt(1.0 + inh * k * k)
        if fk > SAMPLE_RATE * 0.42:
            break
        wk = w * (brightness ** (k - 1))
        dec = 0.78 + 0.68 * (k ** 1.12) + 0.00055 * freq
        # Tiny dual-string unison chorus for warm acoustic richness
        phase1 = two_pi * np.float32(fk * 0.99972) * t
        phase2 = two_pi * np.float32(fk * 1.00028) * t
        sig += np.float32(wk * 0.5) * (np.sin(phase1) + np.sin(phase2)) * np.exp(-dec * t)
    # Soft felt attack (9 ms half-sine ramp)
    atk_n = max(1, int(0.009 * SAMPLE_RATE))
    if atk_n < n:
        u = np.linspace(0.0, 1.0, atk_n, dtype=np.float32)
        sig[:atk_n] *= 0.5 - 0.5 * np.cos(np.pi * u)
    # Subtle warm wood body thump at hammer strike
    thump_n = min(n, int(0.04 * SAMPLE_RATE))
    tt = t[:thump_n]
    sig[:thump_n] += np.float32(0.045 * vel) * np.sin(two_pi * np.float32(freq * 0.5) * tt) * np.exp(-95.0 * tt)
    # Gentle damper release
    rel_i = int(dur * SAMPLE_RATE)
    if rel_i < n:
        rt = np.arange(n - rel_i, dtype=np.float32) / SAMPLE_RATE
        sig[rel_i:] *= np.exp(-3.4 * rt)
    return sig * np.float32(vel * 0.34)


def synth_music_box(freq: float, dur: float, vel: float = 0.6) -> np.ndarray:
    """Delicate crystal music-box / celesta tine with sparkling initial overtone."""
    total = max(dur, 1.6) + 0.9
    n = max(1, int(total * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    two_pi = np.float32(2.0 * math.pi)
    sig = (
        1.00 * np.sin(two_pi * np.float32(freq) * t) * np.exp(-1.45 * t)
        + 0.24 * np.sin(two_pi * np.float32(freq * 2.0) * t) * np.exp(-2.8 * t)
        + 0.09 * np.sin(two_pi * np.float32(freq * 3.0) * t) * np.exp(-4.6 * t)
        + 0.065 * np.sin(two_pi * np.float32(freq * 2.756) * t) * np.exp(-13.5 * t)
        + 0.035 * np.sin(two_pi * np.float32(freq * 4.02) * t) * np.exp(-18.0 * t)
    )
    atk_n = max(1, int(0.0035 * SAMPLE_RATE))
    if atk_n < n:
        sig[:atk_n] *= np.linspace(0.0, 1.0, atk_n, dtype=np.float32)
    return sig.astype(np.float32) * np.float32(vel * 0.24)


def synth_harp(freq: float, dur: float, vel: float = 0.55) -> np.ndarray:
    """Silky plucked concert harp note."""
    total = dur + 1.2
    n = max(1, int(total * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    two_pi = np.float32(2.0 * math.pi)
    sig = np.zeros(n, dtype=np.float32)
    for k in range(1, 6):
        fk = freq * k
        if fk > SAMPLE_RATE * 0.42:
            break
        w = 1.0 / (k ** 1.75)
        sig += np.float32(w) * np.sin(two_pi * np.float32(fk) * t) * np.exp(-(1.2 + 0.9 * k) * t)
    atk_n = max(1, int(0.006 * SAMPLE_RATE))
    if atk_n < n:
        sig[:atk_n] *= np.linspace(0.0, 1.0, atk_n, dtype=np.float32)
    return sig * np.float32(vel * 0.26)


def add_warm_string_note(
    buf_l: np.ndarray,
    buf_r: np.ndarray,
    freq: float,
    start_s: float,
    dur: float,
    vel: float = 0.4,
    pan: float = 0.0,
    attack_s: float = 0.42,
    release_s: float = 0.65,
    rng: Optional[np.random.Generator] = None,
) -> None:
    """5-voice detuned band-limited bowed string ensemble with organic vibrato."""
    total = dur + release_s
    n = max(1, int(total * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    # Smooth bowed envelope
    env = np.ones(n, dtype=np.float32)
    atk_n = min(n, max(1, int(attack_s * SAMPLE_RATE)))
    u_a = np.linspace(0.0, 1.0, atk_n, dtype=np.float32)
    env[:atk_n] = 0.5 - 0.5 * np.cos(np.pi * u_a)
    rel_i = min(n, max(0, int(dur * SAMPLE_RATE)))
    if rel_i < n:
        u_r = np.linspace(0.0, 1.0, n - rel_i, dtype=np.float32)
        env[rel_i:] *= 0.5 + 0.5 * np.cos(np.pi * u_r)
    # Subtle expressive mid-note bow swell
    env *= 0.88 + 0.12 * np.sin(np.pi * np.clip(t / max(dur, 0.2), 0.0, 1.0))

    vib_env = np.clip((t - 0.28) / 0.55, 0.0, 1.0)
    detunes = (-6.5, -2.8, 0.0, 3.1, 6.8)
    pans = (-0.28, -0.14, 0.0, 0.14, 0.28)
    harm_max = 7 if freq < 350.0 else (5 if freq < 700.0 else 4)
    two_pi = 2.0 * math.pi
    v_gain = vel * 0.095 / len(detunes)
    for d_cents, d_pan in zip(detunes, pans):
        f_v = freq * (2.0 ** (d_cents / 1200.0))
        vib_rate = 4.6 + d_cents * 0.06
        ph0 = float(rng.uniform(0.0, two_pi)) if rng is not None else 0.0
        vib_phase = (0.0024 * f_v / vib_rate) * vib_env * np.sin(np.float32(two_pi * vib_rate) * t + ph0)
        base_ph = np.float32(two_pi * f_v) * t + np.float32(two_pi) * vib_phase + np.float32(ph0)
        voice = np.zeros(n, dtype=np.float32)
        for k in range(1, harm_max + 1):
            if f_v * k > 4800.0:
                break
            wk = 1.0 / (k ** 1.48)
            voice += np.float32(wk) * np.sin(base_ph * np.float32(k))
        voice *= env
        _add_stereo(buf_l, buf_r, voice, start_s, pan=clamp(pan + d_pan, -0.88, 0.88), gain=v_gain)


def make_shaped_noise(
    n: int, rng: np.random.Generator, f_low: float, f_high: float, tilt: float = 0.85
) -> np.ndarray:
    wn = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(wn)
    freqs = np.fft.rfftfreq(n, d=1.0 / SAMPLE_RATE).astype(np.float32)
    hp = (freqs / (freqs + np.float32(f_low))) ** 1.5
    lp = 1.0 / (1.0 + (freqs / np.float32(f_high)) ** 2.2)
    pink = 1.0 / ((freqs + 40.0) ** np.float32(tilt))
    filt = hp * lp * pink
    filt[0] = 0.0
    out = np.fft.irfft(spec * filt, n=n).astype(np.float32)
    rms = float(np.sqrt(np.mean(out * out)) + 1e-9)
    return out / rms


def apply_stereo_reverb(
    left: np.ndarray, right: np.ndarray, rng: np.random.Generator, wet: float = 0.30
) -> Tuple[np.ndarray, np.ndarray]:
    """Lush concert-hall FFT convolution reverb with early reflections and warm damping."""
    n = len(left)
    ir_len = int(2.25 * SAMPLE_RATE)
    t = np.arange(ir_len, dtype=np.float32) / SAMPLE_RATE
    env = (0.66 * np.exp(-t / 0.48) + 0.34 * np.exp(-t / 1.18)).astype(np.float32)
    pre_n = int(0.018 * SAMPLE_RATE)
    bloom_n = int(0.028 * SAMPLE_RATE)
    env[:pre_n] = 0.0
    env[pre_n : pre_n + bloom_n] *= np.linspace(0.0, 1.0, bloom_n, dtype=np.float32)

    ir_l = rng.standard_normal(ir_len).astype(np.float32) * env
    ir_r = rng.standard_normal(ir_len).astype(np.float32) * env

    # Cozy early reflections
    taps = [
        (0.021, 0.32, 0.14), (0.031, 0.15, 0.30), (0.043, 0.25, 0.18),
        (0.056, 0.14, 0.24), (0.068, 0.20, 0.16), (0.084, 0.12, 0.19),
    ]
    for td, gl, gr in taps:
        idx = int(td * SAMPLE_RATE)
        ir_l[idx] += gl
        ir_r[idx] += gr

    # Warm high-frequency hall damping
    freqs = np.fft.rfftfreq(ir_len, d=1.0 / SAMPLE_RATE).astype(np.float32)
    damp = (1.0 / (1.0 + (freqs / 2850.0) ** 1.75)).astype(np.float32)
    damp *= (freqs / (freqs + 95.0)).astype(np.float32)
    ir_l = np.fft.irfft(np.fft.rfft(ir_l) * damp, n=ir_len).astype(np.float32)
    ir_r = np.fft.irfft(np.fft.rfft(ir_r) * damp, n=ir_len).astype(np.float32)
    norm_l = float(np.sqrt(np.sum(ir_l * ir_l)) + 1e-8)
    norm_r = float(np.sqrt(np.sum(ir_r * ir_r)) + 1e-8)
    ir_l /= norm_l
    ir_r /= norm_r

    n_fft = 1 << (n + ir_len - 1).bit_length()
    cl = np.fft.irfft(np.fft.rfft(left, n=n_fft) * np.fft.rfft(ir_l, n=n_fft), n=n_fft)[:n]
    cr = np.fft.irfft(np.fft.rfft(right, n=n_fft) * np.fft.rfft(ir_r, n=n_fft), n=n_fft)[:n]
    cl = cl.astype(np.float32)
    cr = cr.astype(np.float32)
    dry = 1.0 - wet * 0.35
    out_l = dry * left + wet * (0.80 * cl + 0.20 * cr)
    out_r = dry * right + wet * (0.80 * cr + 0.20 * cl)
    return out_l, out_r


def generate_soundtrack(wav_path: Path) -> None:
    """Compose & render the full 45s original waltz soundtrack to a 16-bit stereo WAV."""
    rng = np.random.default_rng(20261206)
    total_s = DURATION + 0.06  # 0.06s tail silence so video (45.000s) ends exact under -shortest
    n_samples = int(round(total_s * SAMPLE_RATE))
    buf_l = np.zeros(n_samples, dtype=np.float32)
    buf_r = np.zeros(n_samples, dtype=np.float32)

    def btime(bar_1: int, beat_1: float = 1.0) -> float:
        return (bar_1 - 1) * BAR_DUR + (beat_1 - 1.0) * BEAT_DUR

    # 24-bar harmonic map: (bass, pad_notes, waltz_chord_notes)
    bars_harmony = [
        # Scene 1: Rainy window origami (bars 1-4)
        ("F3", ["F3", "C4", "A4"], ["C4", "G4", "A4"]),
        ("A2", ["A3", "E4", "C5"], ["E4", "G4", "C5"]),
        ("Bb2", ["Bb3", "F4", "D5"], ["F3", "A3", "D4"]),
        ("C3", ["C4", "G4", "D5"], ["G3", "Bb3", "E4"]),
        # Scene 2: Rainy village & stone bridge (bars 5-8)
        ("F2", ["F3", "A3", "C4", "E4"], ["C3", "E3", "A3", "C4"]),
        ("D2", ["D3", "F3", "A3", "E4"], ["A2", "F3", "C4", "E4"]),
        ("G2", ["G3", "Bb3", "D4", "F4"], ["D3", "F3", "Bb3", "D4"]),
        ("C2", ["C3", "G3", "Bb3", "E4"], ["G2", "Bb3", "E3", "C4"]),
        # Scene 3: Lantern forest (bars 9-12)
        ("Bb2", ["Bb3", "D4", "F4", "A4"], ["F3", "A3", "D4", "F4"]),
        ("A2", ["A3", "C4", "E4", "G4"], ["E3", "G3", "C4", "E4"]),
        ("G2", ["G3", "Bb3", "D4", "A4"], ["D3", "F3", "Bb3", "D4"]),
        ("A2", ["A3", "E4", "G4", "C#4"], ["E3", "G3", "A3", "C#4"]),
        # Scene 4: Starry mirror sea (bars 13-16)
        ("D2", ["D3", "A3", "E4", "F4", "C5"], ["A2", "E3", "F3", "C4"]),
        ("Bb2", ["Bb3", "F4", "A4", "D5", "E5"], ["F3", "A3", "D4", "E4"]),
        ("C2", ["C3", "A3", "E4", "F4", "C5"], ["A2", "E3", "F3", "C4"]),
        ("C2", ["C3", "G3", "Bb3", "D4", "F4"], ["G2", "Bb2", "D3", "F3"]),
        # Scene 5: Climax spiral flotilla & aurora (bars 17-20)
        ("Bb2", ["Bb2", "F3", "A3", "D4", "F4"], ["F3", "A3", "D4", "F4"]),
        ("Bb2", ["Bb2", "G3", "C4", "E4", "G4"], ["G3", "C4", "E4", "G4"]),
        ("A2", ["A2", "E3", "G3", "C4", "F4"], ["E3", "G3", "C4", "E4"]),
        ("G2", ["G2", "D3", "F3", "Bb3", "E4"], ["D3", "G3", "Bb3", "E4"]),
        # Scene 6: Warm dawn harbor & coda (bars 21-24)
        ("F2", ["F2", "C3", "A3", "E4", "C5"], ["C3", "E3", "A3", "C4"]),
        ("F2", ["F2", "F3", "A3", "D4", "C5"], ["F3", "A3", "D4", "F4"]),
        ("F2", ["F2", "D3", "G3", "Bb3", "C4"], ["D3", "G3", "Bb3", "C4"]),
        ("F2", ["F2", "C3", "G3", "A3", "E4", "C5"], ["C3", "F3", "A3", "E4"]),
    ]

    # 1) Accompaniment: felt piano waltz + warm strings + sparkling music-box arpeggios
    for idx, (bass, pad_notes, chord) in enumerate(bars_harmony):
        bar = idx + 1
        t0 = btime(bar, 1.0)

        # Scene 1 (bars 1-4): gentle music-box arpeggio + fragile soft high piano echo
        if bar <= 4:
            arp = [bass] + chord + [chord[1], chord[0]]
            for s_i, nm in enumerate(arp):
                ts = t0 + s_i * (BEAT_DUR * 0.5)
                pan = -0.35 + 0.14 * s_i
                sig = synth_music_box(note_hz(nm) * (2.0 if s_i == 0 and bar > 1 else 1.0), 1.4, vel=0.38)
                _add_stereo(buf_l, buf_r, sig, ts, pan=pan, gain=0.92)
            # Subtle soft felt piano bass warmth from bar 2 onward
            if bar >= 2:
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass), BAR_DUR, vel=0.36), t0, pan=-0.18)
            # Whisper of warm string pad waking on bars 3-4
            if bar >= 3:
                for p_i, nm in enumerate(pad_notes[:2]):
                    add_warm_string_note(
                        buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 0.96,
                        vel=0.18 + 0.06 * (bar - 3), pan=-0.35 + 0.7 * p_i,
                        attack_s=0.65, release_s=0.8, rng=rng,
                    )

        # Scene 2 (bars 5-8): classic tender felt piano waltz + cello warmth
        elif bar <= 8:
            _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass), BAR_DUR * 0.95, vel=0.62), t0, pan=-0.22)
            for beat in (2.0, 3.0):
                tb = btime(bar, beat)
                v_ch = 0.42 if beat == 2.0 else 0.34
                for c_i, nm in enumerate(chord[:3]):
                    _add_stereo(
                        buf_l, buf_r,
                        synth_felt_piano(note_hz(nm), BEAT_DUR * 0.95, vel=v_ch),
                        tb + c_i * 0.012,
                        pan=-0.12 + 0.14 * c_i,
                    )
            # Light music-box sparkle on beat 1 & 3
            _add_stereo(buf_l, buf_r, synth_music_box(note_hz(chord[-1]) * 2.0, 1.3, vel=0.28), t0, pan=0.42)
            # Warm cello & viola pad
            for p_i, nm in enumerate(pad_notes[:3]):
                add_warm_string_note(
                    buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 0.96,
                    vel=0.28, pan=-0.42 + 0.42 * p_i, attack_s=0.48, release_s=0.72, rng=rng,
                )

        # Scene 3 (bars 9-12): flowing lantern forest — rolling piano + celesta lanterns + warm strings
        elif bar <= 12:
            _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass), BAR_DUR * 0.98, vel=0.68), t0, pan=-0.24)
            roll = [chord[0], chord[1], chord[2], chord[3], chord[2], chord[1]]
            for s_i, nm in enumerate(roll):
                ts = t0 + s_i * (BEAT_DUR * 0.5)
                if s_i > 0:
                    _add_stereo(
                        buf_l, buf_r,
                        synth_felt_piano(note_hz(nm), BEAT_DUR * 1.1, vel=0.38 if s_i % 2 == 0 else 0.30),
                        ts, pan=-0.20 + 0.09 * s_i,
                    )
                if s_i in (1, 3, 5):
                    _add_stereo(
                        buf_l, buf_r,
                        synth_music_box(note_hz(nm) * 2.0, 1.4, vel=0.30),
                        ts, pan=-0.45 + 0.22 * s_i,
                    )
            # Resolve A7sus4 -> A7 on bar 12 beat 3
            if bar == 12:
                _add_stereo(
                    buf_l, buf_r, synth_felt_piano(note_hz("D4"), BEAT_DUR * 0.9, vel=0.36),
                    btime(12, 2.0), pan=0.18,
                )
            for p_i, nm in enumerate(pad_notes):
                add_warm_string_note(
                    buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 0.98,
                    vel=0.38, pan=-0.50 + 0.33 * p_i, attack_s=0.42, release_s=0.70, rng=rng,
                )

        # Scene 4 (bars 13-16): spacious starry mirror sea — deep open strings & glassy celesta
        elif bar <= 16:
            _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass), BAR_DUR * 1.15, vel=0.66), t0, pan=-0.16)
            for c_i, nm in enumerate(chord):
                _add_stereo(
                    buf_l, buf_r,
                    synth_harp(note_hz(nm), BAR_DUR * 0.9, vel=0.42),
                    t0 + 0.045 * c_i + (0.0 if c_i == 0 else 0.02),
                    pan=-0.38 + 0.26 * c_i,
                )
            # Twinkling high star drops
            star_seq = [chord[2], chord[3], chord[1]]
            for s_i, nm in enumerate(star_seq):
                _add_stereo(
                    buf_l, buf_r,
                    synth_music_box(note_hz(nm) * 2.0, 1.8, vel=0.32),
                    t0 + (s_i + 0.5) * BEAT_DUR,
                    pan=-0.55 + 0.55 * s_i,
                )
            for p_i, nm in enumerate(pad_notes):
                add_warm_string_note(
                    buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 1.02,
                    vel=0.42 if bar < 16 else 0.48,
                    pan=-0.55 + 0.27 * p_i, attack_s=0.52, release_s=0.78, rng=rng,
                )

        # Scene 5 (bars 17-20): emotional orchestral waltz climax!
        elif bar <= 20:
            # Split harmony bars 19 (Am7 -> Dm7) & 20 (Gm7 -> C9)
            if bar == 19:
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz("A2"), BEAT_DUR * 2.0, vel=0.78), t0, pan=-0.22)
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz("D2"), BEAT_DUR * 1.3, vel=0.76), btime(19, 3.0), pan=-0.22)
            elif bar == 20:
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz("G2"), BEAT_DUR * 1.6, vel=0.78), t0, pan=-0.22)
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz("C2"), BEAT_DUR * 1.7, vel=0.80), btime(20, 2.5), pan=-0.22)
            else:
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass), BAR_DUR, vel=0.80), t0, pan=-0.22)
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz(bass) * 0.5, BAR_DUR, vel=0.42), t0, pan=-0.08)

            # Sweeping broken-chord 8th-note piano + sparkling music-box counterline
            for s_i in range(6):
                nm = chord[s_i % len(chord)]
                ts = t0 + s_i * (BEAT_DUR * 0.5)
                _add_stereo(
                    buf_l, buf_r,
                    synth_felt_piano(note_hz(nm), BEAT_DUR * 1.15, vel=0.54 if s_i % 2 == 0 else 0.42),
                    ts, pan=-0.28 + 0.11 * s_i,
                )
                _add_stereo(
                    buf_l, buf_r,
                    synth_music_box(note_hz(nm) * 2.0, 1.5, vel=0.34),
                    ts + 0.01, pan=0.48 - 0.18 * s_i,
                )
            for p_i, nm in enumerate(pad_notes):
                add_warm_string_note(
                    buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 1.0,
                    vel=0.58, pan=-0.62 + 0.31 * p_i, attack_s=0.32, release_s=0.65, rng=rng,
                )

        # Scene 6 (bars 21-24): warm dawn resolution & gentle music-box coda
        else:
            if bar <= 23:
                _add_stereo(buf_l, buf_r, synth_felt_piano(note_hz("F2"), BAR_DUR * 1.05, vel=0.56 - 0.08 * (bar - 21)), t0, pan=-0.16)
                for s_i, nm in enumerate(chord):
                    _add_stereo(
                        buf_l, buf_r,
                        synth_felt_piano(note_hz(nm), BEAT_DUR * 1.35, vel=0.38 - 0.05 * (bar - 21)),
                        t0 + (s_i * 0.5 + 0.5) * BEAT_DUR,
                        pan=-0.22 + 0.16 * s_i,
                    )
                for p_i, nm in enumerate(pad_notes):
                    add_warm_string_note(
                        buf_l, buf_r, note_hz(nm), t0, BAR_DUR * 1.02,
                        vel=0.44 - 0.10 * (bar - 21),
                        pan=-0.52 + 0.26 * p_i, attack_s=0.45, release_s=0.85, rng=rng,
                    )
            else:
                # Final radiant rolled Fmaj9 chord fading gently into morning silence
                final_roll = ["F2", "C3", "F3", "G3", "A3", "C4", "E4", "A4", "C5"]
                for r_i, nm in enumerate(final_roll):
                    _add_stereo(
                        buf_l, buf_r,
                        synth_felt_piano(note_hz(nm), 2.4, vel=0.48 - 0.02 * r_i),
                        t0 + r_i * 0.055, pan=-0.35 + 0.09 * r_i,
                    )
                    _add_stereo(
                        buf_l, buf_r,
                        synth_harp(note_hz(nm), 2.5, vel=0.30),
                        t0 + r_i * 0.055, pan=0.35 - 0.09 * r_i,
                    )
                for p_i, nm in enumerate(["F3", "C4", "A4", "E5"]):
                    add_warm_string_note(
                        buf_l, buf_r, note_hz(nm), t0, 1.35,
                        vel=0.24, pan=-0.45 + 0.30 * p_i, attack_s=0.35, release_s=1.05, rng=rng,
                    )

    # 2) Expressive Original Waltz Melody (bar_1, beat_1, note, dur_beats, vel, voice)
    melody: List[Tuple[int, float, str, float, float, str]] = [
        # Scene 1 — delicate music box awakening
        (1, 1.0, "C5", 1.0, 0.55, "mb"), (1, 2.0, "A4", 1.0, 0.50, "mb"), (1, 3.0, "G4", 1.0, 0.48, "mb"),
        (2, 1.0, "E4", 1.0, 0.48, "mb"), (2, 2.0, "G4", 1.0, 0.52, "mb"), (2, 3.0, "C5", 1.0, 0.58, "mb"),
        (3, 1.0, "D5", 1.2, 0.60, "mb_p"), (3, 2.25, "C5", 0.75, 0.52, "mb_p"), (3, 3.0, "A4", 1.0, 0.52, "mb_p"),
        (4, 1.0, "G4", 2.5, 0.54, "mb_p"),
        # Scene 2 — tender felt piano song
        (5, 1.0, "A4", 1.0, 0.66, "piano"), (5, 2.0, "C5", 1.0, 0.70, "piano"), (5, 3.0, "F5", 1.0, 0.74, "piano"),
        (6, 1.0, "E5", 1.5, 0.72, "piano"), (6, 2.5, "D5", 0.5, 0.62, "piano"), (6, 3.0, "C5", 1.0, 0.64, "piano"),
        (7, 1.0, "D5", 1.0, 0.68, "piano"), (7, 2.0, "Bb4", 1.0, 0.62, "piano"), (7, 3.0, "A4", 0.5, 0.58, "piano"), (7, 3.5, "G4", 0.5, 0.56, "piano"),
        (8, 1.0, "C5", 2.0, 0.66, "piano"), (8, 3.0, "G4", 1.0, 0.56, "piano"),
        # Scene 3 — lantern forest lyrical dance (piano + warm violin doubling)
        (9, 1.0, "D5", 1.0, 0.72, "p_str"), (9, 2.0, "F5", 1.2, 0.76, "p_str"), (9, 3.0, "E5", 1.0, 0.70, "p_str"),
        (10, 1.0, "C5", 1.0, 0.70, "p_str"), (10, 2.0, "E5", 1.2, 0.74, "p_str"), (10, 3.0, "D5", 1.0, 0.68, "p_str"),
        (11, 1.0, "Bb4", 1.0, 0.68, "p_str"), (11, 2.0, "D5", 1.0, 0.72, "p_str"), (11, 3.0, "C5", 0.5, 0.65, "p_str"), (11, 3.5, "Bb4", 0.5, 0.62, "p_str"),
        (12, 1.0, "A4", 1.0, 0.68, "p_str"), (12, 2.0, "D5", 1.0, 0.72, "p_str"), (12, 3.0, "C#5", 1.0, 0.74, "p_str"),
        # Scene 4 — starry mirror sea floating high line
        (13, 1.0, "A5", 1.5, 0.68, "mb_p"), (13, 2.5, "F5", 0.5, 0.58, "mb_p"), (13, 3.0, "E5", 1.0, 0.62, "mb_p"),
        (14, 1.0, "D5", 1.0, 0.64, "mb_p"), (14, 2.0, "E5", 1.0, 0.68, "mb_p"), (14, 3.0, "F5", 1.0, 0.72, "mb_p"),
        (15, 1.0, "E5", 1.5, 0.68, "mb_p"), (15, 2.5, "C5", 0.5, 0.58, "mb_p"), (15, 3.0, "A4", 1.0, 0.60, "mb_p"),
        (16, 1.0, "G4", 1.0, 0.60, "p_str"), (16, 2.0, "A4", 0.5, 0.64, "p_str"), (16, 2.5, "C5", 0.5, 0.68, "p_str"), (16, 3.0, "D5", 1.0, 0.74, "p_str"),
        # Scene 5 — soaring emotional climax (octave strings + rich piano!)
        (17, 1.0, "F5", 1.2, 0.86, "climax"), (17, 2.0, "A5", 1.2, 0.90, "climax"), (17, 3.0, "G5", 1.0, 0.82, "climax"),
        (18, 1.0, "E5", 1.0, 0.84, "climax"), (18, 2.0, "G5", 1.0, 0.88, "climax"), (18, 3.0, "C6", 1.2, 0.94, "climax"),
        (19, 1.0, "C6", 1.0, 0.90, "climax"), (19, 2.0, "A5", 0.5, 0.82, "climax"), (19, 2.5, "G5", 0.5, 0.80, "climax"), (19, 3.0, "F5", 1.1, 0.84, "climax"),
        (20, 1.0, "D5", 1.0, 0.82, "climax"), (20, 2.0, "F5", 0.5, 0.80, "climax"), (20, 2.5, "E5", 0.5, 0.80, "climax"), (20, 3.0, "G5", 1.1, 0.84, "climax"),
        # Scene 6 — warm dawn arrival & tender music-box goodbye
        (21, 1.0, "A5", 1.4, 0.72, "p_str"), (21, 2.25, "F5", 0.75, 0.64, "p_str"), (21, 3.0, "C5", 1.0, 0.62, "p_str"),
        (22, 1.0, "D5", 1.3, 0.64, "piano"), (22, 2.25, "C5", 0.75, 0.58, "piano"), (22, 3.0, "A4", 1.0, 0.56, "piano"),
        (23, 1.0, "Bb4", 1.0, 0.54, "mb_p"), (23, 2.0, "A4", 1.0, 0.50, "mb_p"), (23, 3.0, "G4", 1.0, 0.48, "mb_p"),
        (24, 1.0, "F5", 1.6, 0.52, "mb"),
        (24, 1.75, "C6", 0.9, 0.40, "mb"), (24, 2.15, "A5", 0.9, 0.36, "mb"),
        (24, 2.55, "G5", 0.9, 0.32, "mb"), (24, 2.95, "F5", 1.4, 0.34, "mb"),
    ]
    for bar, beat, nm, d_beats, vel, voice in melody:
        ts = btime(bar, beat)
        dur = d_beats * BEAT_DUR
        f = note_hz(nm)
        if voice == "mb":
            _add_stereo(buf_l, buf_r, synth_music_box(f, dur + 0.5, vel=vel), ts, pan=0.14)
        elif voice == "mb_p":
            _add_stereo(buf_l, buf_r, synth_music_box(f, dur + 0.5, vel=vel * 0.78), ts, pan=0.22)
            _add_stereo(buf_l, buf_r, synth_felt_piano(f, dur + 0.3, vel=vel * 0.62), ts, pan=0.05)
        elif voice == "piano":
            _add_stereo(buf_l, buf_r, synth_felt_piano(f, dur + 0.25, vel=vel), ts, pan=0.08)
        elif voice == "p_str":
            _add_stereo(buf_l, buf_r, synth_felt_piano(f, dur + 0.25, vel=vel * 0.85), ts, pan=0.08)
            add_warm_string_note(
                buf_l, buf_r, f, ts, dur, vel=vel * 0.52, pan=-0.16,
                attack_s=min(0.18, dur * 0.35), release_s=0.35, rng=rng,
            )
        elif voice == "climax":
            _add_stereo(buf_l, buf_r, synth_felt_piano(f, dur + 0.25, vel=vel * 0.85), ts, pan=0.06)
            _add_stereo(buf_l, buf_r, synth_felt_piano(f * 0.5, dur + 0.25, vel=vel * 0.45), ts, pan=-0.10)
            add_warm_string_note(
                buf_l, buf_r, f, ts, dur, vel=vel * 0.72, pan=-0.22,
                attack_s=min(0.14, dur * 0.30), release_s=0.38, rng=rng,
            )
            add_warm_string_note(
                buf_l, buf_r, f * 0.5, ts, dur, vel=vel * 0.45, pan=0.24,
                attack_s=min(0.16, dur * 0.30), release_s=0.38, rng=rng,
            )

    # 3) Sweeping Harp Glissandi at magical scene transitions
    glisses = [
        (14.25, ["F3", "G3", "A3", "C4", "D4", "F4", "G4", "A4", "C5", "D5", "F5"], 0.068, 0.36),
        (21.85, ["A3", "D4", "E4", "F4", "A4", "C5", "D5", "E5", "F5", "A5"], 0.064, 0.34),
        (29.10, ["C3", "D3", "F3", "G3", "A3", "C4", "D4", "F4", "G4", "A4", "C5", "D5", "F5", "A5"], 0.058, 0.46),
        (36.75, ["C4", "E4", "G4", "A4", "C5", "D5", "F5", "A5", "C6"], 0.072, 0.38),
    ]
    for g_start, g_notes, step, g_vel in glisses:
        for gi, nm in enumerate(g_notes):
            pan = -0.55 + 1.10 * (gi / max(1, len(g_notes) - 1))
            _add_stereo(buf_l, buf_r, synth_harp(note_hz(nm), 1.4, vel=g_vel), g_start + gi * step, pan=pan)

    # 4) Subtle Environmental Ambience (soft rain in S1-S2, gentle ocean wash in S4-S6)
    t_all = np.arange(n_samples, dtype=np.float32) / SAMPLE_RATE
    rain_l = make_shaped_noise(n_samples, rng, 350.0, 3600.0, tilt=0.45)
    rain_r = make_shaped_noise(n_samples, rng, 350.0, 3600.0, tilt=0.45)
    rain_env = np.clip(1.0 - np.maximum(t_all - 10.5, 0.0) / 4.2, 0.0, 1.0)
    rain_env *= np.clip(t_all / 0.8, 0.0, 1.0)
    buf_l += rain_l * rain_env * np.float32(0.018)
    buf_r += rain_r * rain_env * np.float32(0.018)

    # Tiny delicate water-droplet chimes in Scene 1 & early Scene 2
    for d_i in range(18):
        td = 0.35 + d_i * 0.67 + float(rng.uniform(-0.15, 0.15))
        if td > 12.6:
            break
        dn = int(0.042 * SAMPLE_RATE)
        dt = np.arange(dn, dtype=np.float32) / SAMPLE_RATE
        f0 = float(rng.uniform(760.0, 1380.0))
        chirp = np.sin(2.0 * math.pi * (f0 * dt + 1900.0 * dt * dt)) * np.exp(-90.0 * dt)
        _add_stereo(buf_l, buf_r, chirp.astype(np.float32), td, pan=float(rng.uniform(-0.7, 0.7)), gain=0.024)

    # Gentle ocean wave hush across starry sea & warm dawn harbor
    sea_l = make_shaped_noise(n_samples, rng, 90.0, 1100.0, tilt=0.92)
    sea_r = make_shaped_noise(n_samples, rng, 90.0, 1100.0, tilt=0.92)
    sea_in = np.clip((t_all - 22.0) / 2.5, 0.0, 1.0)
    sea_swell = (0.55 + 0.45 * np.sin(2.0 * math.pi * 0.16 * t_all)).astype(np.float32)
    buf_l += sea_l * sea_in * sea_swell * np.float32(0.015)
    buf_r += sea_r * sea_in * sea_swell * np.float32(0.015)

    # 5) Lush Stereo Concert-Hall Convolution Reverb
    out_l, out_r = apply_stereo_reverb(buf_l, buf_r, rng, wet=0.31)

    # 6) Warm Master Soft-Knee Normalization & Clean Fades
    peak = max(float(np.max(np.abs(out_l))), float(np.max(np.abs(out_r))), 1e-6)
    scale = 0.96 / peak
    drive = np.float32(1.06)
    norm_tanh = np.float32(0.86 / math.tanh(float(drive)))
    out_l = np.tanh(out_l * np.float32(scale) * drive) * norm_tanh
    out_r = np.tanh(out_r * np.float32(scale) * drive) * norm_tanh

    # Fade in 0.08s; smooth cosine fade out 43.25s -> 44.86s, then pure digital silence
    fi_n = int(0.08 * SAMPLE_RATE)
    fi = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fi_n, dtype=np.float32))
    out_l[:fi_n] *= fi
    out_r[:fi_n] *= fi

    fo0 = int(43.25 * SAMPLE_RATE)
    fo1 = int(44.86 * SAMPLE_RATE)
    fo = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, fo1 - fo0, dtype=np.float32))
    out_l[fo0:fo1] *= fo
    out_r[fo0:fo1] *= fo
    out_l[fo1:] = 0.0
    out_r[fo1:] = 0.0

    inter = np.empty((n_samples, 2), dtype=np.int16)
    inter[:, 0] = np.clip(out_l * 32767.0, -32767, 32767).astype(np.int16)
    inter[:, 1] = np.clip(out_r * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(inter.tobytes())


# ---------------------------------------------------------------------------
# Reusable Watercolor Asset Builders (Pre-baked at Startup)
# ---------------------------------------------------------------------------
def build_washi_paper_set(rng: np.random.Generator) -> Dict[str, object]:
    """Build 3 subtle cold-press washi grain variants for 8fps gentle boil + deckled frame."""
    mult_imgs: List[Image.Image] = []
    fiber_imgs: List[Image.Image] = []

    base_coarse = fbm_noise_2d(
        HEIGHT, WIDTH,
        [(6, 10, 0.35), (18, 32, 0.30), (54, 96, 0.22), (140, 240, 0.13)],
        rng,
    )
    for v_i in range(3):
        fine = value_noise_2d(HEIGHT, WIDTH, 260, 440, rng)
        grain = 0.62 * np.roll(base_coarse, shift=(v_i * 7, v_i * 11), axis=(0, 1)) + 0.38 * fine
        # Warm paper multiply map [227..255] preserving highlight brilliance
        m_r = np.clip(234.0 + grain * 21.0, 224.0, 255.0)
        m_g = np.clip(231.0 + grain * 22.0, 222.0, 255.0)
        m_b = np.clip(225.0 + grain * 24.0, 216.0, 255.0)
        m_arr = np.stack([m_r, m_g, m_b], axis=-1).astype(np.uint8)
        m_img = Image.fromarray(m_arr)

        # Tiny kozo mulberry paper fibers drawn faintly
        f_img = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        fd = ImageDraw.Draw(f_img)
        md = ImageDraw.Draw(m_img)
        for _ in range(360):
            x0 = float(rng.uniform(0, WIDTH))
            y0 = float(rng.uniform(0, HEIGHT))
            ang = float(rng.uniform(0, math.pi * 2.0))
            ln = float(rng.uniform(6.0, 22.0))
            mx = x0 + math.cos(ang) * ln * 0.5 + float(rng.uniform(-2.2, 2.2))
            my = y0 + math.sin(ang) * ln * 0.5 + float(rng.uniform(-2.2, 2.2))
            x1 = x0 + math.cos(ang) * ln
            y1 = y0 + math.sin(ang) * ln
            bright = int(rng.integers(5, 12))
            fd.line([(x0, y0), (mx, my), (x1, y1)], fill=(bright, bright - 1, max(0, bright - 2)), width=1)
            if rng.random() < 0.45:
                dk = int(rng.integers(216, 232))
                md.line([(x0, y0), (mx, my), (x1, y1)], fill=(dk, dk - 2, dk - 5), width=1)
        mult_imgs.append(m_img)
        fiber_imgs.append(f_img)

    # Full cream textured washi backing page for bookend / page-turn back
    paper_base = np.empty((HEIGHT, WIDTH, 3), dtype=np.float32)
    paper_base[:, :, 0] = PAPER_CREAM[0]
    paper_base[:, :, 1] = PAPER_CREAM[1]
    paper_base[:, :, 2] = PAPER_CREAM[2]
    m0 = np.asarray(mult_imgs[0], dtype=np.float32) / 255.0
    paper_rgb = np.clip(paper_base * (0.35 + 0.65 * m0), 0.0, 255.0).astype(np.uint8)

    # Organic deckled rounded-frame distance field (0 interior -> 1 outer edges)
    yy = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    # Superellipse-like soft storybook frame
    edge_d = np.maximum(np.abs(xx), np.abs(yy))
    corner_d = np.sqrt(np.maximum(np.abs(xx) - 0.80, 0.0) ** 2 + np.maximum(np.abs(yy) - 0.72, 0.0) ** 2)
    deckle_noise = fbm_noise_2d(HEIGHT, WIDTH, [(8, 12, 0.55), (24, 38, 0.30), (64, 96, 0.15)], rng)
    field = edge_d + corner_d * 0.45 + (deckle_noise - 0.5) * 0.055

    # Pre-baked transition noise fields
    trans_noise_a = fbm_noise_2d(HEIGHT, WIDTH, [(5, 8, 0.50), (14, 24, 0.32), (38, 60, 0.18)], rng)
    trans_noise_drip = fbm_noise_2d(HEIGHT, WIDTH, [(3, 18, 0.55), (9, 44, 0.30), (26, 90, 0.15)], rng)

    return {
        "mult": mult_imgs,
        "fiber": fiber_imgs,
        "paper_rgb": paper_rgb,
        "deckle_field": field.astype(np.float32),
        "trans_a": trans_noise_a.astype(np.float32),
        "trans_drip": trans_noise_drip.astype(np.float32),
    }


def apply_deckled_border(
    arr_rgb: np.ndarray,
    paper_rgb: np.ndarray,
    field: np.ndarray,
    threshold: float = 0.962,
    feather: float = 0.032,
    rim_strength: float = 0.12,
) -> np.ndarray:
    """Softly blend outer border onto textured cream washi with delicate wet pigment rim."""
    mask = np.clip((field - threshold) / max(feather, 1e-4), 0.0, 1.0)
    mask = mask * mask * (3.0 - 2.0 * mask)
    if float(mask.max()) < 0.002:
        return arr_rgb
    rim = 4.0 * mask * (1.0 - mask) * rim_strength
    src = arr_rgb.astype(np.float32) * (1.0 - rim[:, :, None])
    out = src * (1.0 - mask[:, :, None]) + paper_rgb.astype(np.float32) * mask[:, :, None]
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


def paint_side_paper_boat(
    rng: np.random.Generator,
    paper_light: Tuple[int, int, int] = (255, 248, 236),
    paper_mid: Tuple[int, int, int] = (242, 228, 206),
    paper_shade: Tuple[int, int, int] = (196, 198, 220),
    glow_tint: Tuple[int, int, int] = (255, 204, 108),
    ink_col: Tuple[int, int, int] = (92, 74, 72),
    size: Tuple[int, int] = (220, 150),
    facing: int = 1,
) -> Image.Image:
    """Hand-painted side-profile Japanese origami paper boat (kamibune) with warm glowing heart."""
    w, h = size
    # Initialize transparent pixels with warm cream RGB so bilinear rotation never makes dark fringes
    im = Image.new("RGBA", (w, h), (paper_light[0], paper_light[1], paper_light[2], 0))
    d = ImageDraw.Draw(im)
    cx, cy = w * 0.5, h * 0.64

    def pt(x: float, y: float) -> Tuple[float, float]:
        return (cx + x * facing, cy + y)

    # Back-side inner sail peak catching warm candle glow
    sail_back = [pt(-36, -4), pt(4, -66), pt(38, -4)]
    d.polygon(sail_back, fill=paper_mid + (255,))
    # Right shaded half of central peak
    sail_right = [pt(4, -66), pt(38, -4), pt(2, 8)]
    d.polygon(sail_right, fill=lerp_color(paper_mid, paper_shade, 0.45) + (255,))
    # Warm translucent candle glow painted right inside the central paper peak
    sail_glow = [pt(-22, 2), pt(2, -46), pt(22, 2)]
    d.polygon(sail_glow, fill=lerp_color(paper_light, glow_tint, 0.52) + (215,))
    # Bright lit left face of peak
    sail_left = [pt(-36, -4), pt(4, -66), pt(2, 8)]
    d.polygon(sail_left, fill=lerp_color(paper_light, glow_tint, 0.24) + (235,))

    # Inner hollow pocket glow behind front hull rim
    pocket = [pt(-66, -12), pt(0, -16), pt(70, -14), pt(46, 14), pt(-46, 14)]
    d.polygon(pocket, fill=lerp_color(glow_tint, (255, 238, 178), 0.45) + (240,))

    # Left & right flared triangular origami hull facets
    hull_left = [pt(-84, -18), pt(0, -4), pt(-2, 26), pt(-56, 26)]
    hull_right = [pt(88, -21), pt(0, -4), pt(-2, 26), pt(58, 26)]
    hull_cuff = [pt(-56, 26), pt(58, 26), pt(64, 16), pt(-62, 16)]
    d.polygon(hull_left, fill=lerp_color(paper_light, glow_tint, 0.16) + (255,))
    d.polygon(hull_right, fill=paper_shade + (255,))
    d.polygon(hull_cuff, fill=lerp_color(paper_mid, paper_shade, 0.35) + (210,))

    # Soft watercolor wash inside hull
    im = watercolorize_rgba(im, rng, edge_darken=0.14, gran=0.09, blur_r=1.0, wobble=0.10, sat_rim=0.18)

    # Crisp hand-drawn sepia pencil fold lines & warm rim highlight
    d2 = ImageDraw.Draw(im)
    ink = ink_col + (165,)
    ink_soft = ink_col + (105,)
    draw_sketch_poly(d2, [pt(-36, -4), pt(4, -66), pt(38, -4)], ink, width=2, jitter=0.6, seed=1.0, closed=False)
    draw_sketch_line(d2, pt(4, -66), pt(1, 2), ink_soft, width=1, jitter=0.5, seed=4.0)
    draw_sketch_poly(
        d2, [pt(-84, -18), pt(-56, 26), pt(58, 26), pt(88, -21), pt(0, -4)],
        ink, width=2, jitter=0.65, seed=9.0, closed=True,
    )
    draw_sketch_line(d2, pt(0, -4), pt(-2, 26), ink_soft, width=1, jitter=0.45, seed=14.0)
    draw_sketch_line(d2, pt(-84, -18), pt(-36, -9), ink_soft, width=1, jitter=0.4, seed=18.0)
    draw_sketch_line(d2, pt(88, -21), pt(38, -9), ink_soft, width=1, jitter=0.4, seed=22.0)

    # Tiny warm candle dot tucked in the middle crease
    safe_ellipse(d2, pt(0, -14)[0], pt(0, -14)[1], 11, 13, fill=glow_tint + (150,))
    safe_ellipse(d2, pt(0, -14)[0], pt(0, -14)[1], 5, 7, fill=(255, 252, 232, 235))
    return im


def paint_rear34_paper_boat(rng: np.random.Generator) -> Image.Image:
    """Rear-3/4 follow-cam view of the glowing origami paper boat for Scene 3."""
    w, h = 220, 170
    im = Image.new("RGBA", (w, h), (255, 246, 228, 0))
    d = ImageDraw.Draw(im)
    cx, cy = 110.0, 102.0
    # Outer hull sides receding forward toward prow tip above center
    left_hull = [(cx - 72, cy + 4), (cx - 10, cy - 34), (cx - 8, cy - 10), (cx - 46, cy + 30)]
    right_hull = [(cx + 72, cy + 4), (cx + 10, cy - 34), (cx + 8, cy - 10), (cx + 46, cy + 30)]
    inner_glow = [(cx - 60, cy + 2), (cx, cy - 30), (cx + 60, cy + 2), (cx, cy + 22)]
    d.polygon(inner_glow, fill=(255, 214, 128, 250))
    # Central tall peaked pyramid sail viewed from slightly behind & above
    sail_l = [(cx - 32, cy - 4), (cx, cy - 72), (cx, cy + 4)]
    sail_r = [(cx + 32, cy - 4), (cx, cy - 72), (cx, cy + 4)]
    d.polygon(sail_l, fill=(255, 244, 216, 255))
    d.polygon(sail_r, fill=(238, 210, 176, 255))
    # Glowing inner heart triangle on rear sail face
    d.polygon([(cx - 18, cy), (cx, cy - 46), (cx + 18, cy)], fill=(255, 224, 138, 210))
    # Stern foreground folded lip
    stern_l = [(cx - 72, cy + 4), (cx, cy + 16), (cx, cy + 36), (cx - 44, cy + 30)]
    stern_r = [(cx + 72, cy + 4), (cx, cy + 16), (cx, cy + 36), (cx + 44, cy + 30)]
    d.polygon(left_hull, fill=(246, 236, 216, 255))
    d.polygon(right_hull, fill=(214, 204, 198, 255))
    d.polygon(stern_l, fill=(250, 238, 214, 255))
    d.polygon(stern_r, fill=(208, 196, 192, 255))

    im = watercolorize_rgba(im, rng, edge_darken=0.16, gran=0.10, blur_r=1.0, wobble=0.10)
    d2 = ImageDraw.Draw(im)
    ink = (72, 58, 54, 170)
    draw_sketch_poly(d2, [(cx - 32, cy - 4), (cx, cy - 72), (cx + 32, cy - 4)], ink, width=2, jitter=0.6, seed=3.0, closed=False)
    draw_sketch_line(d2, (cx, cy - 72), (cx, cy + 8), (110, 84, 66, 120), width=1, seed=5.0)
    draw_sketch_poly(
        d2, [(cx - 72, cy + 4), (cx - 44, cy + 30), (cx, cy + 36), (cx + 44, cy + 30), (cx + 72, cy + 4), (cx, cy + 16)],
        ink, width=2, jitter=0.6, seed=8.0, closed=True,
    )
    draw_sketch_line(d2, (cx, cy + 16), (cx, cy + 36), ink, width=1, seed=12.0)
    safe_ellipse(d2, cx, cy - 8, 14, 14, fill=(255, 224, 126, 145))
    safe_ellipse(d2, cx, cy - 8, 6, 6, fill=(255, 252, 236, 235))
    return im


def paint_watercolor_cloud(
    rng: np.random.Generator,
    w: int,
    h: int,
    top_col: Tuple[int, int, int],
    bot_col: Tuple[int, int, int],
    alpha: int = 215,
) -> Image.Image:
    im = Image.new("RGBA", (w, h), (top_col[0], top_col[1], top_col[2], 0))
    d = ImageDraw.Draw(im)
    puffs = int(rng.integers(5, 9))
    for i in range(puffs):
        u = (i + 0.5) / puffs
        px = w * (0.16 + 0.68 * u) + float(rng.uniform(-w * 0.04, w * 0.04))
        arch = math.sin(math.pi * u)
        py = h * (0.64 - 0.24 * arch) + float(rng.uniform(-h * 0.05, h * 0.05))
        rx = w * float(rng.uniform(0.14, 0.24)) * (0.65 + 0.5 * arch)
        ry = h * float(rng.uniform(0.18, 0.30)) * (0.65 + 0.5 * arch)
        # Shaded underside puff
        safe_ellipse(d, px, py + ry * 0.22, rx * 1.02, ry * 0.82, fill=bot_col + (int(alpha * 0.82),))
        # Sunlit upper belly puff
        safe_ellipse(d, px, py - ry * 0.08, rx * 0.96, ry * 0.88, fill=top_col + (alpha,))
    im = im.filter(ImageFilter.GaussianBlur(radius=3.2))
    return watercolorize_rgba(im, rng, edge_darken=0.10, gran=0.09, blur_r=2.2, wobble=0.28, sat_rim=0.14)


def paint_hydrangea_cluster(
    rng: np.random.Generator, size: int = 260, flip: bool = False
) -> Image.Image:
    """Hand-painted rainy hydrangea blossom & leaves for Scene 1 corners."""
    im = Image.new("RGBA", (size, size), (120, 140, 175, 0))
    d = ImageDraw.Draw(im)
    cx, cy = size * 0.44, size * 0.46
    # Broad sage-teal leaves fanning behind
    leaf_cols = [(76, 114, 102), (92, 130, 112), (64, 98, 92)]
    for li, ang in enumerate((-2.3, -0.9, 0.25, 1.35, 2.6)):
        lx = cx + math.cos(ang) * size * 0.30
        ly = cy + math.sin(ang) * size * 0.30
        perp = ang + math.pi * 0.5
        pts = [
            (cx, cy),
            (cx + math.cos(ang) * size * 0.17 + math.cos(perp) * size * 0.11,
             cy + math.sin(ang) * size * 0.17 + math.sin(perp) * size * 0.11),
            (lx, ly),
            (cx + math.cos(ang) * size * 0.17 - math.cos(perp) * size * 0.11,
             cy + math.sin(ang) * size * 0.17 - math.sin(perp) * size * 0.11),
        ]
        col = leaf_cols[li % len(leaf_cols)]
        d.polygon(pts, fill=col + (225,))
        d.line([(cx, cy), (lx, ly)], fill=(48, 76, 68, 120), width=1)

    # Cluster of 4-petal hydrangea florets in dreamy periwinkle / violet / pale rose
    petal_palette = [
        (134, 158, 214), (156, 148, 212), (176, 168, 224),
        (118, 148, 198), (192, 174, 218), (146, 178, 220),
    ]
    for _ in range(28):
        r = size * 0.25 * math.sqrt(float(rng.random()))
        th = float(rng.uniform(0, math.pi * 2.0))
        fx = cx + math.cos(th) * r
        fy = cy + math.sin(th) * r
        pr = float(rng.uniform(8.0, 14.5))
        base_ang = float(rng.uniform(0, math.pi * 0.5))
        col = petal_palette[int(rng.integers(0, len(petal_palette)))]
        for k in range(4):
            pa = base_ang + k * (math.pi * 0.5)
            px = fx + math.cos(pa) * pr * 0.65
            py = fy + math.sin(pa) * pr * 0.65
            safe_ellipse(d, px, py, pr * 0.58, pr * 0.48, fill=col + (218,))
        safe_ellipse(d, fx, fy, 2.3, 2.3, fill=(242, 236, 218, 225))

    im = watercolorize_rgba(im, rng, edge_darken=0.22, gran=0.14, blur_r=1.3, wobble=0.20)
    if flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT).transpose(Image.FLIP_TOP_BOTTOM)
    return im


def paint_lantern(
    rng: np.random.Generator,
    body_col: Tuple[int, int, int],
    core_col: Tuple[int, int, int],
    shape: str = "chochin",
) -> Image.Image:
    """Hand-painted glowing paper lantern with delicate silk tassel and bamboo rims."""
    w, h = 92, 138
    im = Image.new("RGBA", (w, h), (body_col[0], body_col[1], body_col[2], 0))
    d = ImageDraw.Draw(im)
    cx = w * 0.5
    if shape == "chochin":
        safe_ellipse(d, cx, 56, 26, 34, fill=body_col + (245,))
        safe_ellipse(d, cx, 58, 17, 24, fill=core_col + (215,))
        safe_ellipse(d, cx, 60, 8, 12, fill=(255, 252, 230, 235))
        # Subtle curved horizontal ribs
        for ry in (36, 46, 56, 66, 76):
            hw = math.sqrt(max(0.0, 1.0 - ((ry - 56) / 34.0) ** 2)) * 25.0
            d.arc([cx - hw, ry - 4, cx + hw, ry + 5], 0, 180, fill=(92, 48, 36, 95), width=1)
        # Bamboo caps
        d.rounded_rectangle([cx - 12, 19, cx + 12, 26], radius=2, fill=(58, 42, 36, 240))
        d.rounded_rectangle([cx - 11, 86, cx + 11, 93], radius=2, fill=(58, 42, 36, 240))
        # Flowing silk tassel
        d.line([(cx, 93), (cx, 120)], fill=(195, 92, 62, 210), width=2)
        d.line([(cx - 1, 108), (cx - 4, 125)], fill=(215, 118, 72, 175), width=1)
        d.line([(cx + 1, 108), (cx + 4, 125)], fill=(215, 118, 72, 175), width=1)
    else:
        # Botanical bell paper lantern
        pts = [
            (cx - 10, 24), (cx + 10, 24),
            (cx + 24, 52), (cx + 30, 82),
            (cx + 14, 88), (cx, 84), (cx - 14, 88), (cx - 30, 82),
            (cx - 24, 52),
        ]
        d.polygon(pts, fill=body_col + (240,))
        safe_ellipse(d, cx, 62, 16, 20, fill=core_col + (220,))
        safe_ellipse(d, cx, 65, 8, 10, fill=(255, 252, 232, 238))
        d.rounded_rectangle([cx - 11, 20, cx + 11, 27], radius=3, fill=(54, 62, 48, 240))
        d.line([(cx, 84), (cx, 112)], fill=(224, 176, 102, 200), width=2)
        safe_ellipse(d, cx, 114, 3.5, 4.5, fill=(255, 232, 168, 220))
    return watercolorize_rgba(im, rng, edge_darken=0.18, gran=0.10, blur_r=0.9, wobble=0.12)


def paint_watercolor_blossom_ring(
    rng: np.random.Generator, size: int, color: Tuple[int, int, int]
) -> Image.Image:
    """Organic radial wet-on-wet watercolor blossom halo for Scene 5 beat bursts."""
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    yy, xx = np.meshgrid(lin, lin, indexing="ij")
    r = np.sqrt(xx * xx + yy * yy)
    ang = np.arctan2(yy, xx)
    noise = fbm_noise_2d(size, size, [(6, 6, 0.55), (14, 14, 0.30), (30, 30, 0.15)], rng)
    petals = 0.08 * np.sin(ang * 7.0 + 0.5) + 0.05 * np.cos(ang * 11.0 - 1.2)
    rn = r + petals + (noise - 0.5) * 0.18
    disc = np.clip(1.0 - rn / 0.88, 0.0, 1.0)
    ring = np.exp(-((rn - 0.68) / 0.13) ** 2) * (rn < 0.96)
    alpha = np.clip(disc * 0.26 + ring * 0.68, 0.0, 1.0)
    alpha *= np.clip((1.0 - r) * 5.0, 0.0, 1.0)
    arr = np.empty((size, size, 4), dtype=np.uint8)
    for c_i in range(3):
        ch = color[c_i] * (0.85 + 0.25 * (1.0 - disc) + 0.12 * (noise - 0.5))
        arr[:, :, c_i] = np.clip(ch, 0.0, 255.0).astype(np.uint8)
    arr[:, :, 3] = np.clip(alpha * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(arr)


# ---------------------------------------------------------------------------
# Subtitle, Title Card & End Card Pre-renderer
# ---------------------------------------------------------------------------
def make_brush_banner(
    w: int, h: int, color: Tuple[int, int, int], max_alpha: int, rng: np.random.Generator
) -> Image.Image:
    """Organic hand-painted horizontal watercolor brush-stroke banner for lyrics."""
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    noise = fbm_noise_2d(h, w, [(4, 12, 0.55), (10, 30, 0.30), (22, 68, 0.15)], rng)
    # Tapered horizontal watercolor stroke profile
    wx = np.clip(1.0 - np.abs(xx) ** 2.6, 0.0, 1.0)
    wy = np.clip(1.0 - (np.abs(yy) / (0.68 + 0.24 * wx)) ** 2.4, 0.0, 1.0)
    a = wx * wy + (noise - 0.5) * 0.24 * np.sqrt(wx * wy + 1e-4)
    a = np.clip(a, 0.0, 1.0)
    a = a * a * (3.0 - 2.0 * a)
    rim = 4.0 * a * (1.0 - a) * 0.16
    arr = np.empty((h, w, 4), dtype=np.uint8)
    for ci in range(3):
        ch = color[ci] * (1.0 - rim + (noise - 0.5) * 0.08)
        arr[:, :, ci] = np.clip(ch, 0.0, 255.0).astype(np.uint8)
    arr[:, :, 3] = np.clip(a * max_alpha, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(arr)


def render_text_strip(
    font_pair: JapaneseFontPair,
    text: str,
    w: int,
    h: int,
    text_col: Tuple[int, int, int],
    halo_col: Tuple[int, int, int],
    halo_alpha: int = 185,
    halo_blur: float = 4.2,
    tracking: float = 2.6,
    stroke_width: int = 0,
    stroke_col: Optional[Tuple[int, int, int]] = None,
) -> Tuple[Image.Image, float]:
    """Render centered Japanese text with soft luminous/dark watercolor drop halo."""
    halo = Image.new("RGBA", (w, h), (halo_col[0], halo_col[1], halo_col[2], 0))
    hd = ImageDraw.Draw(halo)
    tw = font_pair.draw_centered(
        hd, w * 0.5, h * 0.5 + 1.5, text,
        fill=halo_col + (halo_alpha,), tracking=tracking,
        stroke_width=max(2, stroke_width + 2), stroke_fill=halo_col + (halo_alpha,),
    )
    halo = halo.filter(ImageFilter.GaussianBlur(radius=halo_blur))

    fg = Image.new("RGBA", (w, h), (text_col[0], text_col[1], text_col[2], 0))
    fd = ImageDraw.Draw(fg)
    sc = (stroke_col + (190,)) if stroke_col is not None else None
    font_pair.draw_centered(
        fd, w * 0.5, h * 0.5, text,
        fill=text_col + (252,), tracking=tracking,
        stroke_width=stroke_width, stroke_fill=sc,
    )
    halo.alpha_composite(fg)
    return halo, tw


def build_text_assets(rng: np.random.Generator) -> Dict[str, object]:
    title_font = JapaneseFontPair(size=58, prefer_bold=True)
    sub_font = JapaneseFontPair(size=22, prefer_bold=False)
    lyric_font = JapaneseFontPair(size=29, prefer_bold=False)
    end_font = JapaneseFontPair(size=34, prefer_bold=False)

    # Opening Title Card
    tw_w, tw_h = 840, 210
    title_card = make_brush_banner(tw_w, tw_h, (28, 44, 68), 118, rng)
    main_t, main_w = render_text_strip(
        title_font, TITLE_TEXT, tw_w, 96,
        text_col=(255, 249, 236), halo_col=(18, 30, 50), halo_alpha=195,
        halo_blur=6.0, tracking=10.0, stroke_width=1, stroke_col=(236, 216, 178),
    )
    sub_t, _ = render_text_strip(
        sub_font, TITLE_SUB, tw_w, 54,
        text_col=(246, 236, 212), halo_col=(18, 30, 50), halo_alpha=175,
        halo_blur=4.0, tracking=4.2,
    )
    title_card.alpha_composite(main_t, (0, 24))
    title_card.alpha_composite(sub_t, (0, 128))
    # Delicate golden wave & twin dot ornament between title and subtitle
    td = ImageDraw.Draw(title_card)
    oy = 121.0
    wave_pts = [
        (tw_w * 0.5 - 125 + i * 5.0, oy + math.sin(i * 0.55) * 2.2) for i in range(51)
    ]
    td.line(wave_pts, fill=(255, 218, 132, 200), width=2)
    safe_ellipse(td, tw_w * 0.5 - 140, oy, 3.0, 3.0, fill=(255, 224, 148, 220))
    safe_ellipse(td, tw_w * 0.5 + 140, oy, 3.0, 3.0, fill=(255, 224, 148, 220))
    safe_ellipse(td, tw_w * 0.5 - main_w * 0.5 - 26, 72, 4.0, 4.0, fill=(255, 212, 120, 205))
    safe_ellipse(td, tw_w * 0.5 + main_w * 0.5 + 26, 72, 4.0, 4.0, fill=(255, 212, 120, 205))

    # Closing End Card ("おわり")
    ew, eh = 420, 86
    end_card = make_brush_banner(ew, eh, (252, 244, 230), 175, rng)
    end_t, end_w = render_text_strip(
        end_font, END_TEXT, ew, eh,
        text_col=(78, 56, 48), halo_col=(255, 249, 238), halo_alpha=215,
        halo_blur=4.0, tracking=14.0,
    )
    end_card.alpha_composite(end_t, (0, 0))
    ed = ImageDraw.Draw(end_card)
    safe_ellipse(ed, ew * 0.5 - end_w * 0.5 - 24, eh * 0.5, 3.2, 3.2, fill=(214, 152, 92, 220))
    safe_ellipse(ed, ew * 0.5 + end_w * 0.5 + 24, eh * 0.5, 3.2, 3.2, fill=(214, 152, 92, 220))

    # Pre-rendered Lyric Couplet Cards
    bw, bh = 860, 108
    cards: List[Dict[str, object]] = []
    for t0, t1, l1, l2, l2_delay, theme in LYRIC_COUPLETS:
        if theme == "dark":
            banner = make_brush_banner(bw, bh, (16, 24, 44), 124, rng)
            l1_img, w1 = render_text_strip(
                lyric_font, l1, bw, 52,
                text_col=(255, 249, 238), halo_col=(10, 14, 28), halo_alpha=205,
                halo_blur=4.5, tracking=2.8,
            )
            l2_img, w2 = render_text_strip(
                lyric_font, l2, bw, 52,
                text_col=(252, 242, 220), halo_col=(10, 14, 28), halo_alpha=205,
                halo_blur=4.5, tracking=2.8,
            )
            dot_col = (255, 214, 128, 210)
            line_col = (255, 222, 154, 105)
        else:
            banner = make_brush_banner(bw, bh, (254, 246, 234), 178, rng)
            l1_img, w1 = render_text_strip(
                lyric_font, l1, bw, 52,
                text_col=(66, 46, 42), halo_col=(255, 250, 240), halo_alpha=225,
                halo_blur=3.8, tracking=2.8,
            )
            l2_img, w2 = render_text_strip(
                lyric_font, l2, bw, 52,
                text_col=(82, 56, 48), halo_col=(255, 250, 240), halo_alpha=225,
                halo_blur=3.8, tracking=2.8,
            )
            dot_col = (218, 142, 86, 220)
            line_col = (196, 136, 94, 115)

        mw = max(w1, w2)
        bd = ImageDraw.Draw(banner)
        ox = min(bw * 0.44, mw * 0.5 + 34.0)
        safe_ellipse(bd, bw * 0.5 - ox, bh * 0.5, 3.0, 3.0, fill=dot_col)
        safe_ellipse(bd, bw * 0.5 + ox, bh * 0.5, 3.0, 3.0, fill=dot_col)
        bd.line(
            [(bw * 0.5 - ox + 10, bh * 0.5), (bw * 0.5 - ox + 22, bh * 0.5)],
            fill=line_col, width=1,
        )
        bd.line(
            [(bw * 0.5 + ox - 22, bh * 0.5), (bw * 0.5 + ox - 10, bh * 0.5)],
            fill=line_col, width=1,
        )
        cards.append({
            "t0": t0, "t1": t1, "l2_delay": l2_delay,
            "banner": banner,
            "l1_arr": np.asarray(l1_img, dtype=np.uint8),
            "l2_arr": np.asarray(l2_img, dtype=np.uint8),
            "w1": w1, "w2": w2,
        })

    return {
        "title_card": title_card,
        "end_card": end_card,
        "lyrics": cards,
        "font_name": str(lyric_font.primary.getname()) if lyric_font.primary else "unknown",
    }


def paste_brush_reveal_line(
    dst_rgb: Image.Image,
    line_arr: np.ndarray,
    text_w: float,
    cx: float,
    cy: float,
    reveal: float,
    alpha: float,
) -> None:
    """Reveal a pre-rendered Japanese lyric strip smoothly left-to-right like wet ink."""
    if alpha <= 0.005 or reveal <= 0.005:
        return
    h, w, _ = line_arr.shape
    a = line_arr[:, :, 3].astype(np.float32) * float(alpha)
    if reveal < 0.999:
        half = max(60.0, text_w * 0.5 + 28.0)
        x_start = w * 0.5 - half
        x_end = w * 0.5 + half
        front = x_start + (x_end - x_start + 80.0) * reveal
        xs = np.arange(w, dtype=np.float32)[None, :]
        ramp = np.clip((front - xs) / 80.0, 0.0, 1.0)
        ramp = ramp * ramp * (3.0 - 2.0 * ramp)
        a *= ramp
    mask = Image.fromarray(np.clip(a, 0.0, 255.0).astype(np.uint8))
    rgb = Image.fromarray(line_arr[:, :, :3])
    dst_rgb.paste(rgb, (int(round(cx - w * 0.5)), int(round(cy - h * 0.5))), mask)


def draw_text_overlays(dst_rgb: Image.Image, t: float, text_assets: Dict[str, object]) -> None:
    # 1) Opening Title Card (0.45s - 3.25s)
    if 0.45 <= t <= 3.25:
        fade_in = smoothstep(0.45, 1.25, t)
        fade_out = 1.0 - smoothstep(2.45, 3.25, t)
        a = fade_in * fade_out
        dy = (1.0 - fade_in) * 10.0 - (1.0 - fade_out) * 6.0
        paste_rgba(dst_rgb, text_assets["title_card"], WIDTH * 0.5, 198.0 + dy, alpha=a)  # type: ignore[arg-type]

    # 2) Synchronized 4-Stanza Japanese Lyrics
    for card in text_assets["lyrics"]:  # type: ignore[attr-defined]
        t0 = float(card["t0"])
        t1 = float(card["t1"])
        if t < t0 or t > t1:
            continue
        l2_d = float(card["l2_delay"])
        a_in = smoothstep(t0, t0 + 0.42, t)
        a_out = 1.0 - smoothstep(t1 - 0.48, t1, t)
        a_box = a_in * a_out
        paste_rgba(dst_rgb, card["banner"], WIDTH * 0.5, 636.0, alpha=a_box)

        r1 = smoothstep(t0, t0 + 0.85, t)
        dy1 = (1.0 - smoothstep(t0, t0 + 0.55, t)) * 7.0
        paste_brush_reveal_line(
            dst_rgb, card["l1_arr"], float(card["w1"]),
            WIDTH * 0.5, 616.0 + dy1, reveal=r1, alpha=a_in * a_out,
        )

        t2 = t0 + l2_d
        if t >= t2:
            a2_in = smoothstep(t2, t2 + 0.38, t)
            r2 = smoothstep(t2, t2 + 0.85, t)
            dy2 = (1.0 - smoothstep(t2, t2 + 0.50, t)) * 7.0
            paste_brush_reveal_line(
                dst_rgb, card["l2_arr"], float(card["w2"]),
                WIDTH * 0.5, 656.0 + dy2, reveal=r2, alpha=a2_in * a_out,
            )

    # 3) Closing End Card ("おわり", 43.35s - 44.82s)
    if 43.35 <= t <= 44.82:
        a_in = smoothstep(43.35, 43.85, t)
        a_out = 1.0 - smoothstep(44.45, 44.82, t)
        paste_rgba(dst_rgb, text_assets["end_card"], WIDTH * 0.5, 634.0, alpha=a_in * a_out)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# SCENE 1 (0.0 - 7.5s): Top-Down Wet-on-Wet Rain Puddle & Origami Awakening
# ---------------------------------------------------------------------------
class Scene1RainPuddle:
    def __init__(self, rng: np.random.Generator, paper: Dict[str, object], glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows
        self.paper_rgb = paper["paper_rgb"]

        # Rich wet-on-wet rainy puddle surface reflecting overcast lavender-blue sky
        yy = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        xx = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
        rad = np.sqrt((xx * 0.92) ** 2 + (yy * 1.08) ** 2)
        n = fbm_noise_2d(HEIGHT, WIDTH, [(4, 7, 0.52), (12, 20, 0.30), (32, 54, 0.18)], rng)
        center_pool = np.clip(1.0 - (rad + (n - 0.5) * 0.25) / 1.18, 0.0, 1.0)
        center_pool = center_pool * center_pool * (3.0 - 2.0 * center_pool)

        edge_col = np.array([50.0, 72.0, 96.0], dtype=np.float32)
        mid_col = np.array([106.0, 128.0, 160.0], dtype=np.float32)
        sky_col = np.array([172.0, 186.0, 208.0], dtype=np.float32)
        bg = edge_col[None, None, :] * (1.0 - center_pool[:, :, None]) + mid_col[None, None, :] * center_pool[:, :, None]
        inner = np.clip((center_pool - 0.38) / 0.62, 0.0, 1.0)
        bg = bg * (1.0 - inner[:, :, None] * 0.65) + sky_col[None, None, :] * (inner[:, :, None] * 0.65)

        bg = add_watercolor_washes(
            bg, rng,
            colors=[(82, 102, 138), (132, 134, 178), (64, 96, 118), (188, 198, 218), (118, 146, 166)],
            count=18, alpha_range=(0.08, 0.20), radius_range=(0.16, 0.44), gran_strength=0.09,
        )

        # Soft blurred submerged river pebbles & sunken amber autumn leaves near corners
        sub = Image.new("RGBA", (WIDTH, HEIGHT), (50, 72, 96, 0))
        sd = ImageDraw.Draw(sub)
        for _ in range(42):
            ang = float(rng.uniform(0, math.pi * 2.0))
            dist = float(rng.uniform(0.55, 1.12))
            px = WIDTH * 0.5 + math.cos(ang) * WIDTH * 0.48 * dist
            py = HEIGHT * 0.5 + math.sin(ang) * HEIGHT * 0.48 * dist
            rx = float(rng.uniform(16.0, 48.0))
            ry = rx * float(rng.uniform(0.55, 0.90))
            col = [(44, 62, 78), (66, 82, 96), (78, 92, 94), (54, 70, 86)][int(rng.integers(0, 4))]
            safe_ellipse(sd, px, py, rx, ry, fill=col + (95,))
        # Faint wooden eave reflection band along upper margin
        sd.polygon([(0, 0), (WIDTH, 0), (WIDTH, 58), (0, 82)], fill=(36, 48, 66, 95))
        sub = sub.filter(ImageFilter.GaussianBlur(radius=6.5))
        bg_pil = Image.fromarray(bg.astype(np.uint8))
        bg_pil.paste(sub, (0, 0), sub.getchannel("A"))
        self.bg_base = bg_pil

        # Soft drifting reflected clouds sliding underneath the rain puddle
        self.refl_clouds = [
            (paint_watercolor_cloud(rng, 340, 150, (226, 232, 242), (168, 178, 200), alpha=78), 180.0, 260.0, 18.0),
            (paint_watercolor_cloud(rng, 420, 175, (232, 236, 244), (176, 184, 208), alpha=70), 760.0, 440.0, 14.0),
            (paint_watercolor_cloud(rng, 290, 130, (218, 214, 236), (156, 162, 194), alpha=68), 1020.0, 230.0, 21.0),
        ]

        # Corner hydrangea blossom clusters
        self.hydra_tl = paint_hydrangea_cluster(rng, size=290, flip=False)
        self.hydra_br = paint_hydrangea_cluster(rng, size=310, flip=True)

        # Loose floating hydrangea petals
        self.petals = []
        p_cols = [(164, 178, 228), (186, 170, 226), (144, 170, 218), (206, 188, 228)]
        for i in range(14):
            self.petals.append((
                float(rng.uniform(110, WIDTH - 110)),
                float(rng.uniform(90, HEIGHT - 110)),
                float(rng.uniform(6.0, 11.5)),
                float(rng.uniform(0, math.pi * 2.0)),
                float(rng.uniform(0.5, 1.3)),
                p_cols[i % len(p_cols)],
            ))

        # Periodic raindrop ripple centers
        self.drops = []
        for i in range(28):
            self.drops.append((
                float(rng.uniform(75, WIDTH - 75)),
                float(rng.uniform(65, HEIGHT - 70)),
                float(rng.uniform(0.0, 2.2)),       # initial phase
                float(rng.uniform(1.65, 2.55)),     # cycle period
                float(rng.uniform(52.0, 118.0)),    # max ripple radius
            ))

        # Radial opening wet-bloom noise field
        self.bloom_field = (rad + (n - 0.5) * 0.42).astype(np.float32)

    def _draw_topdown_origami_boat(
        self,
        draw: ImageDraw.ImageDraw,
        cx: float,
        cy: float,
        fold_p: float,
        glow_p: float,
        angle_rad: float,
        scale: float = 1.0,
    ) -> None:
        """Animated 3-stage top-down origami paper-boat fold from flat diamond to glowing kamibune."""
        r = 68.0 * scale
        ca, sa = math.cos(angle_rad), math.sin(angle_rad)

        def xform(pts: Sequence[Tuple[float, float]], ox: float = 0.0, oy: float = 0.0) -> List[Tuple[float, float]]:
            out = []
            for x, y in pts:
                rx = x * r
                ry = y * r
                out.append((cx + ox + rx * ca - ry * sa, cy + oy + rx * sa + ry * ca))
            return out

        def interp_pts(
            a: Sequence[Tuple[float, float]], b: Sequence[Tuple[float, float]], u: float
        ) -> List[Tuple[float, float]]:
            return [(lerp(pa[0], pb[0], u), lerp(pa[1], pb[1], u)) for pa, pb in zip(a, b)]

        stage_a = [
            (-1.02, 0.0), (-0.51, -0.39), (0.0, -0.78), (0.51, -0.39),
            (1.02, 0.0), (0.51, 0.39), (0.0, 0.78), (-0.51, 0.39),
        ]
        stage_b = [
            (-1.20, 0.0), (-0.54, -0.44), (0.0, -0.56), (0.54, -0.44),
            (1.20, 0.0), (0.54, 0.44), (0.0, 0.56), (-0.54, 0.44),
        ]
        stage_c = [
            (-1.46, 0.0), (-0.60, -0.42), (0.0, -0.48), (0.60, -0.42),
            (1.46, 0.0), (0.60, 0.42), (0.0, 0.48), (-0.60, 0.42),
        ]

        if fold_p < 0.5:
            u = smoothstep(0.0, 0.5, fold_p)
            hull = interp_pts(stage_a, stage_b, u)
        else:
            u = smoothstep(0.5, 1.0, fold_p)
            hull = interp_pts(stage_b, stage_c, u)

        # Soft shadow resting on puddle surface
        draw.polygon(xform(hull, ox=4.0, oy=9.0), fill=(30, 44, 66, 92))
        if glow_p > 0.01:
            safe_ellipse(draw, cx, cy + 4, r * 1.45, r * 0.78, fill=(255, 192, 92, int(68 * glow_p)))

        # Outer paper hull sheet (cream warming gently as candle kindles)
        paper_top = lerp_color((248, 245, 240), (255, 246, 224), glow_p)
        paper_bot = lerp_color((216, 220, 234), (242, 224, 196), glow_p)
        draw.polygon(xform(hull), fill=paper_top + (248,))
        # Shaded lower rim facet
        lower_half = [hull[0], hull[4], hull[5], hull[6], hull[7]]
        draw.polygon(xform(lower_half), fill=paper_bot + (215,))

        # Inner origami pocket cavity opening up as fold_p passes 0.25
        open_u = smoothstep(0.22, 0.95, fold_p)
        if open_u > 0.01:
            cavity = [
                (-1.02 * open_u, 0.0), (0.0, -0.33 * open_u),
                (1.02 * open_u, 0.0), (0.0, 0.33 * open_u),
            ]
            cav_col = lerp_color((168, 178, 204), (255, 198, 102), glow_p)
            draw.polygon(xform(cavity), fill=cav_col + (int(235 * open_u),))

        # Diagonal crease folds
        ink_col = lerp_color((86, 94, 118), (104, 78, 66), glow_p)
        crease_a = int(125 * smoothstep(0.02, 0.45, fold_p))
        if crease_a > 5:
            xh = xform(hull)
            draw_sketch_line(draw, xh[0], xh[4], ink_col + (crease_a,), width=1, jitter=0.5, seed=1.0)
            draw_sketch_line(draw, xh[2], xh[6], ink_col + (int(crease_a * 0.75),), width=1, jitter=0.4, seed=2.0)

        # Central raised origami sail triangle emerging during stage B -> C
        peak_u = smoothstep(0.45, 1.0, fold_p)
        if peak_u > 0.01:
            pk_left = [(-0.48 * peak_u, 0.02), (0.0, -0.30 * peak_u), (0.0, 0.24 * peak_u)]
            pk_right = [(0.48 * peak_u, 0.02), (0.0, -0.30 * peak_u), (0.0, 0.24 * peak_u)]
            draw.polygon(
                xform(pk_left),
                fill=lerp_color((252, 250, 246), (255, 240, 196), glow_p) + (int(248 * peak_u),),
            )
            draw.polygon(
                xform(pk_right),
                fill=lerp_color((210, 216, 232), (248, 212, 146), glow_p) + (int(248 * peak_u),),
            )
            xp_l = xform(pk_left)
            xp_r = xform(pk_right)
            draw_sketch_poly(draw, [xp_l[0], xp_l[1], xp_r[0], xp_l[2]], ink_col + (int(155 * peak_u),), width=2, jitter=0.45, seed=6.0)
            draw_sketch_line(draw, xp_l[1], xp_l[2], ink_col + (int(110 * peak_u),), width=1, seed=9.0)

        # Crisp hand-drawn outline
        draw_sketch_poly(draw, xform(hull), ink_col + (185,), width=2, jitter=0.65, seed=12.0)

        # Kindled tiny golden candle heart inside the boat
        if glow_p > 0.02:
            safe_ellipse(draw, cx, cy - 2, 13 * glow_p * scale, 10 * glow_p * scale, fill=(255, 218, 120, int(175 * glow_p)))
            safe_ellipse(draw, cx, cy - 2, 5.5 * glow_p * scale, 5.0 * glow_p * scale, fill=(255, 252, 234, int(245 * glow_p)))

    def render(self, t: float) -> np.ndarray:
        lt = t  # starts at 0.0
        canvas = self.bg_base.copy()

        # Subtle drifting clouds reflected underneath puddle
        for c_img, bx, by, spd in self.refl_clouds:
            rx = (bx + lt * spd) % (WIDTH + 420.0) - 210.0
            paste_rgba(canvas, c_img, rx, by + math.sin(lt * 0.4 + bx) * 6.0, alpha=0.85)

        # RGBA overlay for concentric raindrop ripples, petals, wake, & origami boat
        ov = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)

        # Boat trajectory & fold progression
        fold_p = smoothstep(0.95, 3.45, lt)
        glow_base = smoothstep(3.35, 4.45, lt)
        pulse = beat_pulse(t, period=BAR_DUR, decay=3.8)
        glow_p = clamp(glow_base * (0.86 + 0.14 * pulse + 0.04 * math.sin(lt * 9.5)), 0.0, 1.0)

        drift_u = smoothstep(3.75, 7.80, lt)
        boat_x = 640.0 + drift_u * 135.0 + math.sin(lt * 1.15) * 6.0
        boat_y = 418.0 - drift_u * 38.0 + math.cos(lt * 1.45) * 4.5
        boat_ang = -0.18 * drift_u + math.sin(lt * 1.65) * 0.065

        # Gentle concentric ripple halos radiating from the awakening boat
        if lt > 1.2:
            for k in range(4):
                age = ((lt - 1.2) * 0.58 + k * 0.25) % 1.0
                rx = 58.0 + age * 155.0
                ry = 34.0 + age * 92.0
                a_r = int((1.0 - age) ** 1.6 * (110 + 45 * glow_p))
                r_col = lerp_color((216, 228, 242), (255, 224, 152), glow_p * (1.0 - age * 0.6))
                safe_ellipse(d, boat_x - drift_u * 16.0 * age, boat_y + drift_u * 5.0 * age, rx, ry, outline=r_col + (a_r,), width=2)

        # Expanding wet raindrop ripples across the entire puddle
        for dx, dy, ph, period, rmax in self.drops:
            age = ((lt + ph) % period) / period
            r1 = 3.0 + (age ** 0.72) * rmax
            fade = (1.0 - age) ** 1.75
            # Warm tint if ripple falls near glowing paper boat
            db = math.hypot(dx - boat_x, dy - boat_y)
            warm = glow_p * clamp(1.0 - db / 320.0, 0.0, 1.0)
            ring_hi = lerp_color((224, 234, 246), (255, 228, 162), warm)
            ring_lo = (52, 72, 98)
            safe_ellipse(d, dx, dy + 1.5, r1, r1 * 0.88, outline=ring_lo + (int(fade * 68),), width=2)
            safe_ellipse(d, dx, dy, r1, r1 * 0.88, outline=ring_hi + (int(fade * 145),), width=2)
            if age > 0.14:
                r2 = r1 * 0.64
                safe_ellipse(d, dx, dy, r2, r2 * 0.88, outline=ring_hi + (int(fade * 95),), width=1)
            if age > 0.30:
                r3 = r1 * 0.38
                safe_ellipse(d, dx, dy, r3, r3 * 0.88, outline=ring_hi + (int(fade * 58),), width=1)
            # Tiny rain splash crown bead at exact impact
            if age < 0.09:
                sp = 1.0 - age / 0.09
                safe_ellipse(d, dx, dy, 3.8 * sp, 3.2 * sp, fill=(246, 250, 255, int(230 * sp)))

        # Loose drifting hydrangea petals gently swirling around ripples
        for px0, py0, pr, pang, pspd, pcol in self.petals:
            px = px0 + math.sin(lt * pspd + pang) * 14.0 + lt * 5.0
            py = py0 + math.cos(lt * pspd * 0.8 + pang) * 10.0 - lt * 1.8
            safe_ellipse(d, px + 2, py + 4, pr * 0.9, pr * 0.65, fill=(40, 56, 78, 52))
            safe_ellipse(d, px, py, pr, pr * 0.72, fill=pcol + (205,))
            safe_ellipse(d, px - pr * 0.2, py - pr * 0.15, pr * 0.38, pr * 0.25, fill=(238, 240, 252, 130))

        # Hero Top-Down Folding Paper Boat
        self._draw_topdown_origami_boat(
            d, boat_x, boat_y, fold_p=fold_p, glow_p=glow_p, angle_rad=boat_ang, scale=1.08,
        )

        # Delicate incoming falling rain streaks (tiny foreshortened top-down drops!)
        for ri in range(18):
            u = ((lt * 2.4 + hash1(ri * 13.7)) % 1.0)
            rx = hash1(ri * 31.3 + math.floor(lt * 2.4 + hash1(ri * 13.7)) * 7.1) * WIDTH
            ry = hash1(ri * 53.9 + math.floor(lt * 2.4 + hash1(ri * 13.7)) * 11.3) * HEIGHT
            ln = 18.0 * (1.0 - u)
            if ln > 2.0:
                d.line([(rx - ln * 0.25, ry - ln), (rx, ry)], fill=(235, 242, 252, int(115 * (1.0 - u))), width=1)

        canvas.paste(ov, (0, 0), ov.getchannel("A"))

        # Hydrangea corner clusters trembling softly in the rain
        sway1 = math.sin(lt * 2.1) * 2.2
        sway2 = math.sin(lt * 1.9 + 1.4) * 2.4
        paste_rgba(canvas, self.hydra_tl, 96.0 + sway1, 92.0 + math.cos(lt * 1.7) * 1.8, angle=sway1 * 0.7)
        paste_rgba(canvas, self.hydra_br, WIDTH - 94.0 - sway2, HEIGHT - 84.0 + sway1 * 0.8, angle=-sway2 * 0.6)

        arr = np.asarray(canvas, dtype=np.uint8).copy()

        # Soft additive amber candlelight radiating into the rainy puddle
        if glow_p > 0.01:
            blit_additive(arr, self.glows[420], boat_x, boat_y, (255, 182, 76), strength=0.46 * glow_p)
            blit_additive(arr, self.glows[220], boat_x, boat_y, (255, 224, 134), strength=0.62 * glow_p)
            blit_additive(arr, self.glows[96], boat_x, boat_y - 2, (255, 248, 210), strength=0.55 * glow_p)

        # Opening wet-on-wet watercolor pigment bloom from blank warm washi paper (0.0 -> 1.25s)
        if lt < 1.28:
            bp = smoothstep(0.0, 1.25, lt)
            thresh = lerp(0.56, 1.52, bp)
            m = np.clip((self.bloom_field - thresh) / 0.16, 0.0, 1.0)
            m = m * m * (3.0 - 2.0 * m)
            rim = 4.0 * m * (1.0 - m) * 0.22
            arr_f = arr.astype(np.float32) * (1.0 - rim[:, :, None])
            out = arr_f * (1.0 - m[:, :, None]) + self.paper_rgb.astype(np.float32) * m[:, :, None]
            arr = np.clip(out, 0.0, 255.0).astype(np.uint8)

        return arr


# ---------------------------------------------------------------------------
# SCENE 2 (7.5 - 15.0s): Side-Scrolling 5-Plane Diorama Village & Stone Bridge
# ---------------------------------------------------------------------------
class Scene2RainyTown:
    def __init__(self, rng: np.random.Generator, glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows
        self.water_y = 468

        # Plane 0: Dusk rain-clearing watercolor sky
        sky = make_vertical_gradient(
            WIDTH, self.water_y,
            [
                (0.00, (62, 86, 114)),
                (0.38, (106, 132, 158)),
                (0.72, (162, 174, 186)),
                (0.92, (226, 188, 168)),
                (1.00, (238, 202, 176)),
            ],
        )
        sky = add_watercolor_washes(
            sky, rng,
            colors=[(82, 108, 138), (138, 156, 178), (234, 186, 158), (186, 164, 178)],
            count=14, alpha_range=(0.08, 0.18), radius_range=(0.18, 0.46), gran_strength=0.06,
        )
        self.sky_img = Image.fromarray(sky.astype(np.uint8))

        # Drifting dusk clouds
        self.clouds = [
            (paint_watercolor_cloud(rng, 300, 112, (212, 214, 224), (118, 134, 156), alpha=185), 140.0, 106.0, 14.0),
            (paint_watercolor_cloud(rng, 380, 128, (228, 216, 214), (132, 144, 166), alpha=175), 580.0, 84.0, 11.0),
            (paint_watercolor_cloud(rng, 280, 104, (238, 214, 198), (144, 150, 170), alpha=170), 990.0, 132.0, 16.0),
            (paint_watercolor_cloud(rng, 320, 110, (220, 218, 226), (126, 138, 160), alpha=165), 1320.0, 96.0, 13.0),
        ]

        # Plane 1: Distant misty mountain panorama (1720px wide)
        mw = 1720
        m_img = Image.new("RGBA", (mw, self.water_y), (112, 130, 148, 0))
        md = ImageDraw.Draw(m_img)
        xs = np.linspace(0, mw, 90)
        ridge1 = [(0, self.water_y)] + [
            (float(x), 305.0 - 52.0 * math.sin(x * 0.0042) - 24.0 * math.cos(x * 0.0115))
            for x in xs
        ] + [(mw, self.water_y)]
        md.polygon(ridge1, fill=(122, 140, 158, 175))
        ridge2 = [(0, self.water_y)] + [
            (float(x), 352.0 - 34.0 * math.sin(x * 0.0068 + 1.4) - 16.0 * math.cos(x * 0.017))
            for x in xs
        ] + [(mw, self.water_y)]
        md.polygon(ridge2, fill=(96, 118, 132, 215))
        self.mountains = watercolorize_rgba(m_img, rng, edge_darken=0.14, gran=0.10, blur_r=2.0, wobble=0.14)

        # Plane 2: Hand-painted storybook canal town transitioning into lantern forest (2060px wide)
        tw = 2060
        town = Image.new("RGBA", (tw, self.water_y), (90, 100, 110, 0))
        td = ImageDraw.Draw(town)
        self.lamps_world: List[Tuple[float, float]] = []
        self.chimneys_world: List[Tuple[float, float]] = []
        self.windows_world: List[Tuple[float, float]] = []

        # Stone quay embankment wall
        quay_y = 434
        td.rectangle([0, quay_y, tw, self.water_y], fill=(98, 108, 112, 255))
        for bx in range(0, tw, 38):
            shade = int(rng.integers(-10, 12))
            td.rectangle(
                [bx + 1, quay_y + 2, bx + 36, self.water_y - 2],
                fill=(98 + shade, 108 + shade, 110 + shade, 255),
                outline=(68, 74, 78, 130), width=1,
            )

        wall_cols = [
            (226, 210, 192), (212, 196, 184), (192, 206, 198),
            (232, 204, 184), (206, 202, 214), (222, 216, 196),
        ]
        roof_cols = [
            (158, 98, 84), (88, 108, 128), (138, 102, 90),
            (102, 120, 114), (168, 114, 92), (96, 104, 126),
        ]
        # 12 cozy cottages from x=30..1440, then mossy forest edge x=1440..2060
        cur_x = 18.0
        for hi in range(13):
            hw = float(rng.uniform(86.0, 126.0))
            hh = float(rng.uniform(106.0, 178.0))
            if hi == 4:
                # Slender storybook clock-tower spire
                hw, hh = 74.0, 224.0
            wc = wall_cols[hi % len(wall_cols)]
            rc = roof_cols[hi % len(roof_cols)]
            y_top = quay_y - hh
            td.rectangle([cur_x, y_top, cur_x + hw, quay_y], fill=wc + (255,))
            # Subtle right-side vertical wall shade
            td.rectangle(
                [cur_x + hw * 0.72, y_top, cur_x + hw, quay_y],
                fill=lerp_color(wc, (86, 94, 112), 0.25) + (155,),
            )
            # Pitched gable roof
            roof_h = float(rng.uniform(44.0, 74.0)) if hi != 4 else 88.0
            roof_pts = [
                (cur_x - 9, y_top + 4),
                (cur_x + hw * 0.5, y_top - roof_h),
                (cur_x + hw + 9, y_top + 4),
            ]
            td.polygon(roof_pts, fill=rc + (255,))
            # Chimney + smoke origin
            if hi in (1, 3, 6, 9, 11):
                ch_x = cur_x + hw * 0.74
                ch_y = y_top - roof_h * 0.72
                td.rectangle([ch_x - 7, ch_y - 18, ch_x + 7, y_top - 4], fill=(128, 96, 88, 255))
                self.chimneys_world.append((ch_x, ch_y - 20))
            # Clock dial on tower
            if hi == 4:
                safe_ellipse(td, cur_x + hw * 0.5, y_top + 38, 16, 16, fill=(252, 236, 186, 250), outline=(74, 62, 58, 200), width=2)
                td.line([(cur_x + hw * 0.5, y_top + 38), (cur_x + hw * 0.5, y_top + 27)], fill=(66, 56, 54, 220), width=2)
                td.line([(cur_x + hw * 0.5, y_top + 38), (cur_x + hw * 0.5 + 8, y_top + 40)], fill=(66, 56, 54, 220), width=2)
                self.windows_world.append((cur_x + hw * 0.5, y_top + 38))
            # Cozy glowing arched windows
            cols = 2 if hw < 105 else 3
            rows = 2 if hh < 145 else 3
            for r_i in range(rows):
                for c_i in range(cols):
                    if hi == 4 and r_i == 0:
                        continue
                    wx = cur_x + (c_i + 0.5) * (hw / cols)
                    wy = y_top + 28 + r_i * ((hh - 54) / max(1, rows))
                    lit = rng.random() < 0.74
                    w_col = (255, 214, 122, 250) if lit else (84, 102, 122, 220)
                    td.rounded_rectangle([wx - 8, wy - 11, wx + 8, wy + 10], radius=5, fill=w_col, outline=(74, 62, 58, 175), width=1)
                    td.line([(wx, wy - 10), (wx, wy + 10)], fill=(92, 72, 62, 130), width=1)
                    td.line([(wx - 8, wy), (wx + 8, wy)], fill=(92, 72, 62, 130), width=1)
                    if lit:
                        self.windows_world.append((wx, wy))
            # Flower boxes on lower windows
            td.rectangle([cur_x + 12, quay_y - 8, cur_x + hw - 12, quay_y], fill=(92, 124, 96, 220))
            for fx in range(int(cur_x + 18), int(cur_x + hw - 16), 14):
                fc = (224, 132, 126, 230) if rng.random() < 0.5 else (238, 182, 146, 230)
                safe_ellipse(td, fx, quay_y - 10, 4.5, 3.8, fill=fc)
            # Hand-drawn sepia architectural ink lines
            ink = (68, 56, 54, 140)
            draw_sketch_poly(td, roof_pts, ink, width=2, jitter=0.8, seed=hi * 11.0)
            draw_sketch_line(td, (cur_x, y_top), (cur_x, quay_y), ink, width=1, seed=hi * 17.0)
            draw_sketch_line(td, (cur_x + hw, y_top), (cur_x + hw, quay_y), ink, width=1, seed=hi * 23.0)
            cur_x += hw + float(rng.uniform(4.0, 22.0))

            # Vintage iron streetlamp along quay every second cottage
            if hi % 2 == 0 and cur_x < 1460:
                lx = cur_x - 4.0
                td.line([(lx, quay_y), (lx, quay_y - 54)], fill=(52, 58, 66, 235), width=3)
                td.arc([lx - 12, quay_y - 64, lx + 2, quay_y - 46], 180, 360, fill=(52, 58, 66, 235), width=2)
                safe_ellipse(td, lx - 11, quay_y - 52, 6, 7, fill=(255, 232, 152, 250))
                self.lamps_world.append((lx - 11, quay_y - 52))

        # Lush watercolor trees transitioning into the Lantern Forest on the right!
        for ti in range(22):
            tx = 1360.0 + ti * 33.0 + float(rng.uniform(-12, 12))
            th_h = float(rng.uniform(135.0, 275.0))
            tr_w = float(rng.uniform(7.0, 14.0))
            td.rectangle([tx - tr_w * 0.5, quay_y - th_h * 0.65, tx + tr_w * 0.5, quay_y], fill=(56, 68, 64, 240))
            tcol = [(46, 86, 76), (58, 102, 86), (38, 74, 70), (72, 114, 92)][ti % 4]
            for pi in range(3):
                safe_ellipse(
                    td, tx + float(rng.uniform(-18, 18)), quay_y - th_h + pi * 34,
                    float(rng.uniform(34, 54)), float(rng.uniform(30, 48)),
                    fill=tcol + (228,),
                )
            # Preview hints of warm forest lanterns glowing deep in the right trees!
            if ti % 3 == 1 and tx > 1520:
                ly = quay_y - float(rng.uniform(62, 128))
                safe_ellipse(td, tx + 8, ly, 5, 6.5, fill=(255, 206, 112, 245))
                self.lamps_world.append((tx + 8, ly))

        self.town = watercolorize_rgba(town, rng, edge_darken=0.16, gran=0.10, blur_r=1.0, wobble=0.10)

        # Plane 3: Arched Mossy Stone Bridge with tiny yellow-raincoat umbrella watcher!
        bw, bh = 520, 390
        br = Image.new("RGBA", (bw, bh), (108, 120, 114, 0))
        bd = ImageDraw.Draw(br)
        bcx = bw * 0.5
        deck_y = 148
        arch_r = 122
        arch_cy = 312
        # Build stone bridge face leaving transparent semicircular arch opening
        mask_arr = np.zeros((bh, bw), dtype=np.uint8)
        yy_b, xx_b = np.mgrid[0:bh, 0:bw]
        # Gently humped bridge road profile
        road_y = deck_y + ((xx_b - bcx) / 260.0) ** 2 * 56.0
        in_body = (yy_b >= road_y) & (yy_b <= 372) & (np.abs(xx_b - bcx) <= 235)
        in_arch = ((xx_b - bcx) ** 2 + ((yy_b - arch_cy) * 0.96) ** 2) < (arch_r ** 2)
        in_arch_below = (np.abs(xx_b - bcx) < arch_r) & (yy_b >= arch_cy)
        solid = in_body & ~(in_arch | in_arch_below)
        mask_arr[solid] = 255
        # Paint textured warm grey-sage masonry stones
        stone_rgb = np.zeros((bh, bw, 3), dtype=np.uint8)
        stone_rgb[:, :] = (108, 120, 112)
        br_tmp = Image.fromarray(stone_rgb).convert("RGBA")
        br_d = ImageDraw.Draw(br_tmp)
        for sy in range(deck_y - 4, 376, 20):
            off = 14 if (sy // 20) % 2 == 0 else 0
            for sx in range(20 - off, bw - 20, 32):
                dv = int(rng.integers(-14, 14))
                moss = rng.random() < 0.28
                sc = (88 + dv, 116 + dv, 96 + dv) if moss else (112 + dv, 120 + dv, 116 + dv)
                br_d.rectangle([sx, sy, sx + 30, sy + 18], fill=sc + (255,), outline=(68, 76, 72, 160), width=1)
        # Apply radial stone arch voussoirs ring
        for ai in range(17):
            a0 = math.pi + ai * (math.pi / 17.0)
            a1 = a0 + math.pi / 17.0
            p1 = (bcx + math.cos(a0) * arch_r, arch_cy + math.sin(a0) * arch_r * 1.04)
            p2 = (bcx + math.cos(a0) * (arch_r + 22), arch_cy + math.sin(a0) * (arch_r + 22) * 1.04)
            p3 = (bcx + math.cos(a1) * (arch_r + 22), arch_cy + math.sin(a1) * (arch_r + 22) * 1.04)
            p4 = (bcx + math.cos(a1) * arch_r, arch_cy + math.sin(a1) * arch_r * 1.04)
            dv = int(rng.integers(-10, 12))
            br_d.polygon([p1, p2, p3, p4], fill=(128 + dv, 134 + dv, 126 + dv, 255), outline=(62, 68, 66, 185))
        br_tmp.putalpha(Image.fromarray(mask_arr))
        br.alpha_composite(br_tmp)

        # Stone parapet coping & hanging ivy vines
        parapet_pts = [(float(x), deck_y + ((x - bcx) / 260.0) ** 2 * 56.0) for x in range(25, bw - 24, 12)]
        bd.line(parapet_pts, fill=(142, 148, 138, 255), width=10)
        draw_sketch_poly(bd, parapet_pts, (62, 68, 66, 175), width=2, jitter=0.6, seed=31.0, closed=False)
        for iv_x in (bcx - 160, bcx - 122, bcx + 118, bcx + 152, bcx - 52, bcx + 64):
            y_st = deck_y + ((iv_x - bcx) / 260.0) ** 2 * 56.0 + 4
            ln = float(rng.uniform(28, 62))
            for k in range(int(ln / 8)):
                safe_ellipse(
                    bd, iv_x + math.sin(k * 0.9) * 4, y_st + k * 8,
                    5.5, 4.0, fill=(68, 108, 78, 220),
                )

        # Bridge lamp post + cozy storybook character in yellow raincoat holding coral-red umbrella!
        lp_x, lp_y = bcx + 92, deck_y + ((92) / 260.0) ** 2 * 56.0
        bd.line([(lp_x, lp_y), (lp_x, lp_y - 46)], fill=(48, 54, 62, 240), width=3)
        safe_ellipse(bd, lp_x, lp_y - 50, 6.5, 7.5, fill=(255, 232, 148, 252))

        wx, wy = bcx - 24, deck_y - 1
        # Tiny legs/boots
        bd.line([(wx - 3, wy - 14), (wx - 3, wy - 1)], fill=(64, 58, 66, 240), width=3)
        bd.line([(wx + 3, wy - 14), (wx + 3, wy - 1)], fill=(64, 58, 66, 240), width=3)
        # Pale butter-yellow raincoat cone
        bd.polygon([(wx - 11, wy - 12), (wx + 11, wy - 12), (wx + 6, wy - 38), (wx - 6, wy - 38)], fill=(238, 202, 102, 250))
        # Head & hood
        safe_ellipse(bd, wx, wy - 44, 7.5, 7.5, fill=(242, 206, 108, 250))
        # Umbrella shaft + coral-red painted umbrella canopy
        bd.line([(wx + 5, wy - 30), (wx + 11, wy - 64)], fill=(68, 56, 56, 235), width=2)
        bd.chord([wx - 17, wy - 74, wx + 37, wy - 38], 180, 360, fill=(214, 98, 92, 248), outline=(120, 56, 54, 190), width=1)

        self.bridge = watercolorize_rgba(br, rng, edge_darken=0.16, gran=0.10, blur_r=0.8, wobble=0.09)
        self.bridge_top_y = 192.0  # placed so deck is around y=340 and piers reach into canal y=564
        self.bridge_lamp_off = (lp_x - bcx, lp_y - 50 - bh * 0.5)

        # Plane 5: Foreground soft-focus watercolor reeds & wet leaves
        self.reeds = []
        for ri in range(10):
            rim = Image.new("RGBA", (140, 220), (34, 52, 52, 0))
            rd = ImageDraw.Draw(rim)
            for bi in range(6):
                bx = 30 + bi * 16 + float(rng.uniform(-6, 6))
                tip_x = bx + float(rng.uniform(-24, 24))
                tip_y = float(rng.uniform(22, 110))
                mid_x = (bx + tip_x) * 0.5 + float(rng.uniform(-10, 10))
                mid_y = (220 + tip_y) * 0.5
                rd.line([(bx, 220), (mid_x, mid_y), (tip_x, tip_y)], fill=(36, 56, 56, 210), width=4)
                if bi % 2 == 0:
                    safe_ellipse(rd, tip_x, tip_y + 16, 4.5, 13.0, fill=(58, 48, 44, 225))
            rim = rim.filter(ImageFilter.GaussianBlur(radius=2.0))
            self.reeds.append((rim, ri * 290.0 + float(rng.uniform(0, 120))))

        # Hero side-profile glowing paper boat
        self.boat = paint_side_paper_boat(rng, facing=1)

        # Smoke puff stamp
        puff = Image.new("RGBA", (48, 48), (242, 236, 228, 0))
        safe_ellipse(ImageDraw.Draw(puff), 24, 24, 15, 13, fill=(242, 238, 232, 145))
        self.smoke_puff = puff.filter(ImageFilter.GaussianBlur(radius=4.5))

        # Rain streaks pool
        self.rain = [
            (float(rng.uniform(0, WIDTH + 200)), float(rng.uniform(0, HEIGHT)), float(rng.uniform(18, 36)), float(rng.uniform(460, 680)))
            for _ in range(125)
        ]

    def render(self, t: float) -> np.ndarray:
        lt = clamp(t - 7.5, -1.0, 8.5)
        u = clamp(lt / SCENE_DUR, 0.0, 1.0)
        pulse = beat_pulse(t, period=BAR_DUR, decay=4.0)

        # Build upper scene (0..water_y) first so we can mirror it cleanly into the canal!
        upper = self.sky_img.copy()
        for c_img, bx, by, spd in self.clouds:
            cx = (bx - lt * spd) % (WIDTH + 420.0) - 210.0
            paste_rgba(upper, c_img, cx, by, alpha=0.92)

        # Parallax mountains
        mx = int(round(clamp(lt * 36.0, 0.0, self.mountains.width - WIDTH)))
        m_crop = self.mountains.crop((mx, 0, mx + WIDTH, self.water_y))
        upper.paste(m_crop, (0, 0), m_crop.getchannel("A"))

        # Parallax canal town & forest edge
        tx_scroll = clamp(lt * 96.0 + 30.0, 0.0, self.town.width - WIDTH)
        tx_i = int(round(tx_scroll))
        # Lazy rising chimney smoke puffs
        for ch_x, ch_y in self.chimneys_world:
            sx = ch_x - tx_scroll
            if -60 < sx < WIDTH + 60:
                for pi in range(5):
                    age = (lt * 0.42 + pi * 0.2 + ch_x * 0.01) % 1.0
                    px = sx - age * 28.0 + math.sin(age * 5.0 + lt) * 6.0
                    py = ch_y - age * 68.0
                    paste_rgba(upper, self.smoke_puff, px, py, alpha=(1.0 - age) * 0.62, scale=0.45 + age * 1.15)

        t_crop = self.town.crop((tx_i, 0, tx_i + WIDTH, self.water_y))
        upper.paste(t_crop, (0, 0), t_crop.getchannel("A"))

        upper_arr = np.asarray(upper, dtype=np.uint8).copy()
        # Soft glowing halos on windows & quay streetlamps
        for wx, wy in self.windows_world:
            sx = wx - tx_scroll
            if -40 < sx < WIDTH + 40:
                blit_additive(upper_arr, self.glows[64], sx, wy, (255, 206, 112), strength=0.22)
        for lx, ly in self.lamps_world:
            sx = lx - tx_scroll
            if -120 < sx < WIDTH + 120:
                blit_additive(upper_arr, self.glows[160], sx, ly, (255, 198, 100), strength=0.45 + 0.08 * pulse)

        # Build full frame with real-time rippled water reflection below water_y
        arr = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        arr[: self.water_y] = upper_arr

        rh = HEIGHT - self.water_y
        refl_src = upper_arr[self.water_y - rh : self.water_y][::-1].copy()
        refl_rip = ripple_reflection(refl_src, t, amp_top=1.5, amp_bot=10.5, freq1=34.0, spd1=3.2, freq2=78.0, spd2=-4.6)
        # Tint water with soft dusty dusk teal wash
        y_fade = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None, None]
        water_tint = np.array([46.0, 68.0, 88.0], dtype=np.float32)[None, None, :]
        arr[self.water_y :] = np.clip(
            refl_rip.astype(np.float32) * (0.76 - 0.16 * y_fade) + water_tint * (0.28 + 0.18 * y_fade),
            0.0, 255.0,
        ).astype(np.uint8)

        # Bridge & Boat positions (boat crosses smoothly through the mossy arch at lt ~ 4.9s!)
        boat_x = 285.0 + lt * 58.0
        boat_y = 532.0 + math.sin(lt * 2.55) * 4.5
        boat_pitch = math.sin(lt * 2.55 + 0.8) * 3.8
        bridge_cx = 1280.0 - lt * 145.0
        bridge_cy = self.bridge_top_y + self.bridge.height * 0.5

        # Boat golden shimmering reflection on the water
        for ry_i in range(9):
            ry = boat_y + 20.0 + ry_i * 7.5
            rw = 42.0 - ry_i * 2.2
            rx = boat_x + math.sin(ry * 0.22 + lt * 4.8) * (4.0 + ry_i * 1.1)
            blit_additive(arr, self.glows[96], rx, ry, (255, 200, 100), strength=(0.24 - ry_i * 0.02) * (0.9 + 0.1 * pulse))

        canvas = Image.fromarray(arr)
        wd = ImageDraw.Draw(canvas, "RGBA")

        # Shimmering wake V-ribbon behind the paper boat
        for wi in range(18):
            wu = wi / 17.0
            wx = boat_x - 36.0 - wu * 230.0
            spread = 5.0 + wu * 26.0
            wave = math.sin(lt * 4.5 - wi * 0.65) * 2.5
            wa = int((1.0 - wu) ** 1.4 * 145)
            col = lerp_color((255, 232, 168), (210, 224, 238), wu)
            wd.line([(wx, boat_y + 14 - spread * 0.35 + wave), (wx - 12, boat_y + 14 - spread * 0.42 + wave)], fill=col + (wa,), width=2)
            wd.line([(wx, boat_y + 18 + spread * 0.45 - wave), (wx - 12, boat_y + 18 + spread * 0.55 - wave)], fill=col + (wa,), width=2)

        # Tiny oval raindrop splash ripples hitting the canal (tapering off as rain clears!)
        rain_amt = 1.0 - smoothstep(4.2, 7.2, lt)
        if rain_amt > 0.02:
            for ri in range(16):
                age = (lt * 1.3 + hash1(ri * 23.1)) % 1.0
                rx = hash1(ri * 41.7 + math.floor(lt * 1.3 + hash1(ri * 23.1)) * 5.3) * WIDTH
                ry = self.water_y + 12.0 + hash1(ri * 61.3) * (HEIGHT - self.water_y - 24.0)
                rad = 2.0 + age * 22.0
                safe_ellipse(wd, rx, ry, rad, rad * 0.28, outline=(228, 236, 246, int((1.0 - age) * 125 * rain_amt)), width=1)

        # Hero side-profile origami paper boat (drawn BEFORE stone bridge piers for true occlusion!)
        paste_rgba(canvas, self.boat, boat_x, boat_y, scale=0.72, angle=boat_pitch)

        # Soft bridge arch water shadow right beneath the span
        if -300 < bridge_cx < WIDTH + 300:
            safe_ellipse(wd, bridge_cx, 542, 225, 26, fill=(24, 38, 52, 72))

        # Plane 3: Mossy stone bridge with umbrella watcher passing in front!
        paste_rgba(canvas, self.bridge, bridge_cx, bridge_cy, scale=1.0)

        # Soft diagonal rain curtain (gradually clearing into golden mist!)
        if rain_amt > 0.02:
            for rx0, ry0, rln, rspd in self.rain:
                ry = (ry0 + lt * rspd) % (HEIGHT + 80.0) - 40.0
                rx = (rx0 - lt * rspd * 0.22) % (WIDTH + 160.0) - 80.0
                wd.line(
                    [(rx, ry), (rx - rln * 0.22, ry + rln)],
                    fill=(228, 236, 246, int(92 * rain_amt)), width=1,
                )

        # Plane 5: Soft-focus foreground silhouette reeds sweeping fast across bottom corners
        for r_img, r_base in self.reeds:
            rx = ((r_base - lt * 220.0) % 2800.0) - 220.0
            if -120 < rx < WIDTH + 120:
                paste_rgba(canvas, r_img, rx, HEIGHT - 72.0 + math.sin(lt * 1.9 + r_base) * 3.0, alpha=0.82)

        arr = np.asarray(canvas, dtype=np.uint8).copy()
        # Boat candle glow (slightly dimmed if passing squarely behind solid stone piers)
        dx_br = abs(boat_x - bridge_cx)
        behind_pier = 1.0 if (118.0 < dx_br < 215.0) else 0.0
        g_vis = 1.0 - 0.55 * behind_pier
        blit_additive(arr, self.glows[260], boat_x, boat_y - 4, (255, 192, 88), strength=0.48 * g_vis * (0.9 + 0.1 * pulse))
        blit_additive(arr, self.glows[96], boat_x, boat_y - 8, (255, 242, 192), strength=0.45 * g_vis)

        # Bridge lamp halo
        blx = bridge_cx + self.bridge_lamp_off[0]
        bly = bridge_cy + self.bridge_lamp_off[1]
        if -140 < blx < WIDTH + 140:
            blit_additive(arr, self.glows[160], blx, bly, (255, 210, 118), strength=0.55 + 0.08 * pulse)

        # Emerging golden forest mist rolling in from right near end of Scene 2!
        mist_p = smoothstep(4.6, 7.5, lt)
        if mist_p > 0.01:
            blit_additive(arr, self.glows[420], 980.0 - mist_p * 180.0, 410.0, (255, 216, 138), strength=0.38 * mist_p)
            blit_additive(arr, self.glows[420], 1160.0 - mist_p * 120.0, 320.0, (196, 224, 178), strength=0.22 * mist_p)

        return arr


# ---------------------------------------------------------------------------
# SCENE 3 (15.0 - 22.5s): 1-Point Forward Push-In — The Glowing Lantern Forest
# ---------------------------------------------------------------------------
class Scene3LanternForest:
    def __init__(self, rng: np.random.Generator, glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows

        # Deep emerald-teal atmospheric forest backdrop with glowing golden mist pool at center
        bg = make_vertical_gradient(
            WIDTH, HEIGHT,
            [
                (0.00, (18, 36, 46)),
                (0.28, (28, 62, 60)),
                (0.47, (86, 128, 108)),
                (0.56, (34, 68, 62)),
                (1.00, (14, 34, 38)),
            ],
        )
        bg = add_watercolor_washes(
            bg, rng,
            colors=[(24, 58, 56), (52, 98, 84), (36, 48, 74), (112, 146, 116), (20, 44, 48)],
            count=18, alpha_range=(0.10, 0.22), radius_range=(0.18, 0.45), gran_strength=0.08,
        )
        self.bg_arr = bg.astype(np.uint8)

        # Pre-baked watercolor ancient tree trunk sprites (near dark & misty far variants)
        self.tree_sprites: List[Image.Image] = []
        bark_cols = [(32, 54, 52), (40, 66, 58), (28, 48, 50)]
        leaf_cols = [(30, 74, 62), (44, 92, 74), (24, 60, 56)]
        for ti in range(3):
            tw, th = 220, 580
            tim = Image.new("RGBA", (tw, th), (28, 54, 52, 0))
            td = ImageDraw.Draw(tim)
            bc = bark_cols[ti]
            lc = leaf_cols[ti]
            # Slightly curved organic trunk wider at roots
            pts = [
                (82, th), (92, th * 0.55), (96, 80), (124, 80), (132, th * 0.55), (148, th),
            ]
            td.polygon(pts, fill=bc + (252,))
            # Subtle warm rim bark highlight facing stream side
            td.polygon([(118, 90), (126, 90), (134, th * 0.55), (146, th), (132, th)], fill=(86, 112, 88, 110))
            # Arched boughs stretching out near upper canopy
            td.line([(106, 195), (20, 128)], fill=bc + (235,), width=12)
            td.line([(116, 155), (206, 92)], fill=bc + (235,), width=11)
            td.line([(108, 255), (195, 212)], fill=bc + (220,), width=7)
            # Lush watercolor canopy puffs
            for _ in range(12):
                safe_ellipse(
                    td, float(rng.uniform(22, 198)), float(rng.uniform(24, 175)),
                    float(rng.uniform(34, 62)), float(rng.uniform(26, 48)),
                    fill=lc + (212,),
                )
            # Small moss patch & tiny cream glowing forest mushrooms near root
            safe_ellipse(td, 115, th - 14, 42, 16, fill=(48, 88, 66, 230))
            for mx, my, mr in ((88, th - 18, 6), (100, th - 14, 4.5), (140, th - 20, 5.5)):
                td.line([(mx, my), (mx, my + 8)], fill=(238, 224, 192, 220), width=2)
                td.chord([mx - mr, my - mr, mx + mr, my + mr], 180, 360, fill=(255, 224, 148, 238))
            tim = watercolorize_rgba(tim, rng, edge_darken=0.20, gran=0.12, blur_r=1.2, wobble=0.14)
            self.tree_sprites.append(tim)

        # 4 distinct warm glowing paper lanterns
        self.lantern_sprites = [
            paint_lantern(rng, (242, 118, 72), (255, 222, 128), "chochin"),
            paint_lantern(rng, (252, 174, 78), (255, 240, 168), "chochin"),
            paint_lantern(rng, (246, 146, 118), (255, 232, 172), "bell"),
            paint_lantern(rng, (248, 208, 116), (255, 248, 204), "bell"),
        ]
        self.lantern_glow_cols = [
            (255, 142, 74), (255, 198, 92), (255, 166, 126), (255, 222, 124),
        ]

        # 18 receding perspective tree slots (paired left & right down the corridor)
        self.trees = []
        for i in range(18):
            side = -1.0 if i % 2 == 0 else 1.0
            base_z = (i + 0.5) / 18.0
            x_extra = float(rng.uniform(0.18, 0.72))
            has_lantern = (i % 4 != 3)
            l_idx = i % len(self.lantern_sprites)
            l_phase = float(rng.uniform(0.0, math.pi * 2.0))
            l_hang = float(rng.uniform(0.24, 0.44))
            self.trees.append((side, base_z, x_extra, i % 3, has_lantern, l_idx, l_phase, l_hang))

        # 48 orbiting golden-chartreuse fireflies (Lissajous harmonic ribbons)
        self.fireflies = []
        for i in range(48):
            self.fireflies.append((
                float(rng.uniform(120, WIDTH - 120)),
                float(rng.uniform(110, HEIGHT - 130)),
                float(rng.uniform(32.0, 125.0)),
                float(rng.uniform(18.0, 68.0)),
                float(rng.uniform(0.65, 1.55)),
                float(rng.uniform(0.85, 1.95)),
                float(rng.uniform(0.0, math.pi * 2.0)),
                float(rng.uniform(0.6, 1.35)),
            ))

        # Hero rear-3/4 follow paper boat
        self.boat = paint_rear34_paper_boat(rng)

    def _stream_geom(self, y: float, vp_x: float, vp_y: float, lt: float) -> Tuple[float, float]:
        u = clamp((y - vp_y) / (HEIGHT - vp_y), 0.0, 1.0)
        cx = vp_x + math.sin(u * 4.2 - lt * 1.18) * 58.0 * (u ** 0.85)
        hw = 22.0 + 365.0 * (u ** 1.30)
        return cx, hw

    def render(self, t: float) -> np.ndarray:
        lt = t - 15.0
        pulse = beat_pulse(t, period=BAR_DUR, decay=3.6)
        waltz_sway = math.sin(t * math.pi / BAR_DUR)

        vp_x = WIDTH * 0.5 + math.sin(lt * 0.55) * 24.0
        vp_y = 326.0 + math.cos(lt * 0.48) * 8.0

        arr = self.bg_arr.copy()
        # Luminous warm amber-jade clearing mist right at the vanishing point
        blit_additive(arr, self.glows[420], vp_x, vp_y - 10, (255, 224, 152), strength=0.46 + 0.08 * pulse)
        blit_additive(arr, self.glows[260], vp_x, vp_y + 4, (194, 232, 186), strength=0.30)

        canvas = Image.fromarray(arr)
        d = ImageDraw.Draw(canvas, "RGBA")

        # Diagonal volumetric canopy god-rays drifting across background
        for gi in range(5):
            gx_top = 180.0 + gi * 225.0 + math.sin(lt * 0.32 + gi) * 32.0
            gw = 72.0 + (gi % 2) * 34.0
            ga = int((22 + 12 * math.sin(lt * 0.9 + gi * 1.4) + 8 * pulse))
            poly = [
                (gx_top, 0), (gx_top + gw, 0),
                (gx_top + gw - 190, 440), (gx_top - 220, 440),
            ]
            d.polygon(poly, fill=(218, 244, 198, max(0, ga)))

        # Winding perspective woodland stream & mossy banks (y = vp_y..HEIGHT)
        ys = list(range(int(vp_y), HEIGHT + 12, 14))
        left_bank: List[Tuple[float, float]] = []
        right_bank: List[Tuple[float, float]] = []
        for y in ys:
            scx, shw = self._stream_geom(float(y), vp_x, vp_y, lt)
            left_bank.append((scx - shw, float(y)))
            right_bank.append((scx + shw, float(y)))

        # Dark velvety mossy ground outside stream
        d.polygon([(0, vp_y)] + left_bank + [(0, HEIGHT)], fill=(24, 52, 46, 238))
        d.polygon([(WIDTH, vp_y)] + right_bank + [(WIDTH, HEIGHT)], fill=(24, 52, 46, 238))
        # Winding shallow mirror stream surface
        d.polygon(left_bank + right_bank[::-1], fill=(22, 54, 62, 235))
        # Soft luminous jade-gold horizon center sheen running down the stream
        inner_l = [(lerp(lx, rx, 0.28), y) for (lx, y), (rx, _) in zip(left_bank, right_bank)]
        inner_r = [(lerp(lx, rx, 0.72), y) for (lx, y), (rx, _) in zip(left_bank, right_bank)]
        d.polygon(inner_l + inner_r[::-1], fill=(56, 102, 96, 118))
        # Mossy bank highlight edges
        d.line(left_bank, fill=(84, 134, 102, 135), width=4)
        d.line(right_bank, fill=(84, 134, 102, 135), width=4)

        # Floating glowing lily pads scrolling past along stream margins
        for li in range(10):
            zr = (li * 0.1 + 0.04 - lt * 0.14) % 1.0
            z = 0.08 + 0.92 * zr
            persp = 0.15 / (z + 0.08)
            ly = vp_y + 14.0 + 375.0 * persp
            if ly < HEIGHT + 20:
                scx, shw = self._stream_geom(ly, vp_x, vp_y, lt)
                side = -1.0 if li % 2 == 0 else 1.0
                lx = scx + side * shw * (0.68 + 0.12 * math.sin(li * 3.1))
                rr = 28.0 * persp
                la = int(215 * smoothstep(0.96, 0.78, z))
                safe_ellipse(d, lx, ly, rr, rr * 0.42, fill=(54, 114, 84, la), outline=(92, 152, 112, la // 2), width=1)
                if li % 3 == 0:
                    safe_ellipse(d, lx, ly - rr * 0.12, rr * 0.28, rr * 0.20, fill=(255, 224, 212, la))

        # Sort receding tree & lantern layers back-to-front (painter's algorithm)
        speed = 0.135
        items = []
        for side, base_z, x_extra, s_idx, has_l, l_idx, l_phase, l_hang in self.trees:
            zr = (base_z - lt * speed) % 1.0
            z = 0.06 + 0.94 * zr
            items.append((z, side, x_extra, s_idx, has_l, l_idx, l_phase, l_hang))
        items.sort(key=lambda it: it[0], reverse=True)

        pending_glows: List[Tuple[float, float, int, Tuple[float, float, float], float]] = []
        # Draw reflections of hanging lanterns in the stream BEFORE foreground trees
        for z, side, x_extra, s_idx, has_l, l_idx, l_phase, l_hang in items:
            if not has_l:
                continue
            persp = 0.16 / (z + 0.09)
            sy_base = vp_y + 20.0 + 390.0 * persp
            scx, shw = self._stream_geom(min(HEIGHT, sy_base), vp_x, vp_y, lt)
            tx = scx + side * (shw + 55.0 * persp + x_extra * 230.0 * persp)
            lx = tx - side * 95.0 * persp
            swing = math.sin(t * math.pi / BAR_DUR + l_phase) * 14.0 * persp
            lx += swing
            fade = smoothstep(0.99, 0.80, z) * smoothstep(0.06, 0.12, z)
            if abs(lx - scx) < shw * 1.05 and sy_base < HEIGHT:
                gc = self.lantern_glow_cols[l_idx]
                for rk in range(5):
                    ry = sy_base + 8.0 + rk * 12.0 * persp
                    if ry < HEIGHT:
                        wob = math.sin(ry * 0.18 + lt * 4.5 + l_phase) * 7.0 * persp
                        safe_ellipse(
                            d, lx + wob, ry,
                            max(3.0, 22.0 * persp * (1.0 - rk * 0.12)),
                            max(1.5, 5.0 * persp),
                            fill=(gc[0], gc[1], gc[2], int(78 * fade * (1.0 - rk * 0.16))),
                        )

        # Hero rear-3/4 boat position & twin glowing wake ribbons
        boat_y = 540.0 + math.sin(lt * 2.4) * 5.0
        scx_b, _ = self._stream_geom(boat_y, vp_x, vp_y, lt)
        boat_x = scx_b + math.sin(lt * 0.9) * 16.0
        boat_drawn = False

        for z, side, x_extra, s_idx, has_l, l_idx, l_phase, l_hang in items:
            # Insert hero paper boat at its true depth (z ~ 0.25) so closest foreground trees sweep past it!
            if (not boat_drawn) and z < 0.24:
                for wi in range(16):
                    wu = wi / 15.0
                    wy = boat_y + 22.0 + wu * 165.0
                    wcx, _ = self._stream_geom(wy, vp_x, vp_y, lt)
                    sp = 18.0 + wu * 112.0
                    wa = int((1.0 - wu) ** 1.35 * 145)
                    col = lerp_color((255, 224, 144), (118, 198, 174), wu)
                    d.line([(wcx - sp + (boat_x - scx_b) * (1 - wu), wy), (wcx - sp - 9, wy + 11)], fill=col + (wa,), width=2)
                    d.line([(wcx + sp + (boat_x - scx_b) * (1 - wu), wy), (wcx + sp + 9, wy + 11)], fill=col + (wa,), width=2)
                paste_rgba(canvas, self.boat, boat_x, boat_y, scale=0.80, angle=waltz_sway * 3.2)
                pending_glows.append((boat_x, boat_y - 6, 260, (255, 192, 92), 0.56 + 0.12 * pulse))
                pending_glows.append((boat_x, boat_y - 8, 96, (255, 246, 200), 0.52))
                boat_drawn = True

            persp = 0.16 / (z + 0.09)
            sy_base = vp_y + 20.0 + 390.0 * persp
            scx, shw = self._stream_geom(min(HEIGHT, sy_base), vp_x, vp_y, lt)
            tx = scx + side * (shw + 55.0 * persp + x_extra * 230.0 * persp)
            fade = smoothstep(0.99, 0.78, z) * smoothstep(0.06, 0.12, z)
            if fade <= 0.01:
                continue
            t_scale = persp * 1.48
            t_spr = self.tree_sprites[s_idx]
            ty_center = sy_base - t_spr.height * t_scale * 0.47
            # Subtle atmospheric haze alpha on distant trees
            atm_alpha = fade * (0.48 + 0.52 * (1.0 - z))
            paste_rgba(canvas, t_spr, tx, ty_center, alpha=atm_alpha, scale=t_scale)

            # Pendular swinging hanging paper lantern suspended from inner branch!
            if has_l:
                anchor_x = tx - side * 88.0 * persp
                anchor_y = sy_base - t_spr.height * t_scale * (0.64 + l_hang * 0.25)
                cord_len = 96.0 * persp
                swing_rad = math.sin(t * math.pi / BAR_DUR + l_phase) * 0.21
                lx = anchor_x + math.sin(swing_rad) * cord_len
                ly = anchor_y + math.cos(swing_rad) * cord_len
                if -120 < lx < WIDTH + 120 and -120 < ly < HEIGHT + 120:
                    d.line([(tx, anchor_y - 24 * persp), (anchor_x, anchor_y)], fill=(38, 60, 52, int(200 * fade)), width=max(1, int(4 * persp)))
                    d.line([(anchor_x, anchor_y), (lx, ly - 16 * persp)], fill=(214, 196, 152, int(175 * fade)), width=max(1, int(1.6 * persp)))
                    l_scale = clamp(persp * 0.92, 0.12, 1.35)
                    paste_rgba(
                        canvas, self.lantern_sprites[l_idx], lx, ly,
                        alpha=fade * 0.96, scale=l_scale, angle=-math.degrees(swing_rad) * 1.15,
                    )
                    gk = 260 if persp > 0.55 else (160 if persp > 0.30 else 96)
                    pending_glows.append((
                        lx, ly - 4 * l_scale, gk,
                        self.lantern_glow_cols[l_idx],
                        fade * (0.50 + 0.16 * pulse + 0.06 * math.sin(lt * 5.2 + l_phase)),
                    ))

        if not boat_drawn:
            paste_rgba(canvas, self.boat, boat_x, boat_y, scale=0.80, angle=waltz_sway * 3.2)
            pending_glows.append((boat_x, boat_y - 6, 260, (255, 192, 92), 0.56 + 0.12 * pulse))

        # Subtle overhanging dark emerald canopy silhouette arch across top edge
        for ci in range(9):
            cx_a = ci * 165.0 + math.sin(lt * 0.8 + ci) * 10.0
            safe_ellipse(d, cx_a, -18.0 + (ci % 2) * 16.0, 145, 58, fill=(14, 34, 34, 165))

        # Orbiting firefly ribbons (multi-dot fading harmonic paint trails)
        ff_glows: List[Tuple[float, float, float, float]] = []
        for bx, by, ax, ay, fx, fy, ph, sz in self.fireflies:
            blink = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(lt * 2.8 * fx + ph))
            blink *= 0.85 + 0.25 * pulse
            for tr in range(5, 0, -1):
                tt = lt - tr * 0.055
                tx_f = bx + math.sin(tt * fx + ph) * ax
                ty_f = by + math.sin(tt * fy + ph * 1.7) * ay
                ta = int((1.0 - tr / 6.0) * 120 * blink)
                safe_ellipse(d, tx_f, ty_f, 2.2 * sz * (1.0 - tr * 0.13), 2.2 * sz * (1.0 - tr * 0.13), fill=(238, 255, 162, ta))
            fx_c = bx + math.sin(lt * fx + ph) * ax
            fy_c = by + math.sin(lt * fy + ph * 1.7) * ay
            safe_ellipse(d, fx_c, fy_c, 2.8 * sz, 2.8 * sz, fill=(255, 255, 224, int(245 * blink)))
            ff_glows.append((fx_c, fy_c, sz, blink))

        arr = np.asarray(canvas, dtype=np.uint8).copy()
        for gx, gy, gk, gcol, gstr in pending_glows:
            blit_additive(arr, self.glows[gk], gx, gy, gcol, strength=gstr)
        for fx_c, fy_c, sz, blink in ff_glows:
            gk = 64 if sz > 0.95 else 48
            blit_additive(arr, self.glows[gk], fx_c, fy_c, (226, 255, 134), strength=0.38 * blink)

        return arr


# ---------------------------------------------------------------------------
# SCENE 4 (22.5 - 30.0s): Sumi-Indigo Mirror Sea & Calligraphic Constellations
# ---------------------------------------------------------------------------
class Scene4StarryMirror:
    def __init__(self, rng: np.random.Generator, glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows
        self.horizon = 392

        # Deep Prussian-indigo & lavender-violet Milky Way sky watercolor wash
        sky = make_vertical_gradient(
            WIDTH, self.horizon,
            [
                (0.00, (10, 18, 42)),
                (0.32, (20, 38, 76)),
                (0.68, (36, 62, 108)),
                (0.92, (62, 86, 132)),
                (1.00, (86, 106, 148)),
            ],
        )
        # Diagonal luminous Milky Way nebula ribbon
        yy = np.linspace(0.0, 1.0, self.horizon, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]
        neb_n = fbm_noise_2d(self.horizon, WIDTH, [(4, 9, 0.50), (12, 26, 0.32), (32, 64, 0.18)], rng)
        band_d = np.abs(yy - (0.72 - xx * 0.52) + (neb_n - 0.5) * 0.28)
        band = np.exp(-((band_d / 0.17) ** 2))
        neb_col = np.array([124.0, 114.0, 178.0], dtype=np.float32)
        neb_col2 = np.array([154.0, 182.0, 224.0], dtype=np.float32)
        sky += band[:, :, None] * neb_col[None, None, :] * 0.36
        sky += (band ** 2.2)[:, :, None] * neb_col2[None, None, :] * 0.22 * neb_n[:, :, None]

        sky = add_watercolor_washes(
            sky, rng,
            colors=[(24, 46, 94), (66, 64, 122), (34, 72, 118), (112, 96, 152), (14, 24, 54)],
            count=16, alpha_range=(0.08, 0.18), radius_range=(0.18, 0.44), gran_strength=0.09,
        )
        # Fine salt-speckle watercolor stardust granulation
        speck = rng.random((self.horizon, WIDTH), dtype=np.float32)
        salt = (speck > 0.9965).astype(np.float32) * (0.35 + 0.65 * band)
        sky = np.clip(sky + salt[:, :, None] * 115.0, 0.0, 255.0)
        self.sky_base = Image.fromarray(sky.astype(np.uint8))

        # Oversized hand-painted crescent moon (cream gouache wash)
        ms = 190
        moon = Image.new("RGBA", (ms, ms), (255, 244, 206, 0))
        m_arr = np.zeros((ms, ms), dtype=np.float32)
        my, mx = np.mgrid[0:ms, 0:ms]
        r_outer = np.sqrt((mx - 95.0) ** 2 + (my - 95.0) ** 2)
        r_cut = np.sqrt((mx - 74.0) ** 2 + (my - 86.0) ** 2)
        lit = np.clip((58.0 - r_outer) * 0.6, 0.0, 1.0) * np.clip((r_cut - 47.0) * 0.55, 0.0, 1.0)
        earthshine = np.clip((57.0 - r_outer) * 0.4, 0.0, 1.0) * 0.14
        m_arr = np.clip(lit + earthshine, 0.0, 1.0)
        m_rgba = np.zeros((ms, ms, 4), dtype=np.uint8)
        m_rgba[:, :, 0] = 255
        m_rgba[:, :, 1] = 246
        m_rgba[:, :, 2] = 208
        m_rgba[:, :, 3] = (m_arr * 255.0).astype(np.uint8)
        moon = watercolorize_rgba(Image.fromarray(m_rgba), rng, edge_darken=0.08, gran=0.10, blur_r=1.0, wobble=0.08)
        self.moon = moon

        # Ethereal translucent celestial watercolor whale drifting softly through nebula
        ww, wh = 340, 140
        whale = Image.new("RGBA", (ww, wh), (156, 186, 232, 0))
        wd = ImageDraw.Draw(whale)
        body = [
            (32, 74), (66, 48), (126, 36), (192, 42), (242, 60),
            (280, 68), (308, 42), (324, 48), (300, 74),
            (326, 98), (306, 102), (278, 78),
            (226, 86), (164, 92), (104, 96), (56, 92),
        ]
        wd.polygon(body, fill=(142, 178, 228, 92))
        # Soft graceful pectoral fin
        wd.polygon([(128, 86), (156, 124), (178, 120), (162, 86)], fill=(166, 198, 238, 84))
        # Pale belly sheen + subtle gold stardust dots along back
        wd.polygon([(52, 86), (128, 74), (218, 78), (154, 90)], fill=(214, 228, 248, 74))
        for _ in range(18):
            safe_ellipse(wd, float(rng.uniform(55, 260)), float(rng.uniform(44, 84)), 2.0, 2.0, fill=(255, 240, 186, 165))
        whale = whale.filter(ImageFilter.GaussianBlur(radius=2.2))
        self.whale = watercolorize_rgba(whale, rng, edge_darken=0.12, gran=0.14, blur_r=1.8, wobble=0.20)

        # ~175 twinkling multi-tint stars
        star_cols = [(255, 252, 242), (255, 236, 186), (204, 228, 255), (244, 214, 246)]
        self.stars = []
        for i in range(175):
            self.stars.append((
                float(rng.uniform(12, WIDTH - 12)),
                float(rng.uniform(10, self.horizon - 10)),
                float(rng.uniform(0.9, 3.0)) if i % 9 != 0 else float(rng.uniform(2.8, 4.2)),
                float(rng.uniform(1.2, 3.8)),
                float(rng.uniform(0.0, math.pi * 2.0)),
                star_cols[i % len(star_cols)],
                i % 13 == 0,  # 4-point sparkle cross
            ))

        # 4 progressive calligraphic constellations: (start_lt, end_lt, vertices, edges)
        self.constellations = [
            # 1) Soaring Swallow / Bird (upper left)
            (
                0.55, 2.25,
                [(150, 128), (196, 108), (244, 134), (294, 102), (336, 84), (262, 164), (216, 174), (176, 198)],
                [(0, 1), (1, 2), (2, 3), (3, 4), (2, 5), (5, 6), (6, 7), (6, 2)],
            ),
            # 2) Celestial Music Harp (center-left)
            (
                1.85, 3.45,
                [(432, 82), (484, 68), (528, 92), (512, 166), (456, 198), (424, 152)],
                [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0), (1, 4), (2, 5)],
            ),
            # 3) Starry Paper Boat (upper center-right, echoing our hero!)
            (
                3.05, 4.55,
                [(632, 164), (664, 204), (748, 204), (784, 160), (708, 176), (680, 166), (710, 102), (738, 164)],
                [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (5, 6), (6, 7), (6, 4)],
            ),
            # 4) Compass Crown Star (far right near crescent moon)
            (
                4.10, 5.35,
                [(1072, 122), (1106, 86), (1142, 124), (1182, 92), (1174, 152), (1084, 154)],
                [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 0)],
            ),
        ]

        # Shooting stars: (t_start_lt, dur, x0, y0, x1, y1, color)
        self.meteors = [
            (3.25, 0.85, 860, 42, 540, 210, (255, 242, 196)),
            # Dramatic 3-meteor cascade leading straight into Scene 5 starburst bloom!
            (5.40, 1.05, 195, 32, 636, 368, (255, 232, 168)),
            (5.85, 0.95, 1090, 44, 646, 372, (192, 240, 255)),
            (6.25, 0.92, 600, 14, 642, 378, (255, 212, 224)),
        ]

        self.boat = paint_side_paper_boat(rng, facing=1)

    def render(self, t: float) -> np.ndarray:
        lt = t - 22.5
        pulse = beat_pulse(t, period=BAR_DUR, decay=3.6)

        sky = self.sky_base.copy()

        # Gliding translucent celestial watercolor whale
        wx = 230.0 + lt * 34.0
        wy = 264.0 - math.sin(clamp(lt / SCENE_DUR, 0.0, 1.0) * math.pi) * 42.0
        w_ang = 8.0 - clamp(lt / SCENE_DUR, 0.0, 1.0) * 14.0
        paste_rgba(sky, self.whale, wx, wy, alpha=0.82, scale=0.95, angle=w_ang)

        # Giant painted crescent moon
        moon_x, moon_y = 954.0, 154.0 + math.sin(lt * 0.45) * 4.0
        paste_rgba(sky, self.moon, moon_x, moon_y, alpha=0.98)

        sd = ImageDraw.Draw(sky, "RGBA")

        # Twinkling watercolor starfield
        for sx, sy, sr, spd, ph, scol, cross in self.stars:
            tw = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(lt * spd + ph))
            sa = int(245 * tw)
            safe_ellipse(sd, sx, sy, sr * (0.7 + 0.3 * tw), sr * (0.7 + 0.3 * tw), fill=scol + (sa,))
            if cross and tw > 0.62:
                cl = sr * (2.6 + 2.0 * tw)
                sd.line([(sx - cl, sy), (sx + cl, sy)], fill=scol + (int(155 * tw),), width=1)
                sd.line([(sx, sy - cl), (sx, sy + cl)], fill=scol + (int(155 * tw),), width=1)

        # Progressive calligraphic constellation ink drawing!
        spark_pts: List[Tuple[float, float, Tuple[float, float, float], float]] = []
        for c_s, c_e, verts, edges in self.constellations:
            p = smoothstep(c_s, c_e, lt)
            if p <= 0.002:
                continue
            u = p * len(edges)
            full_cnt = int(u)
            frac = u - full_cnt
            glow_done = 0.8 + 0.25 * pulse if p >= 0.99 else 0.72
            drawn_nodes = set()
            for ei, (i0, i1) in enumerate(edges):
                p0, p1 = verts[i0], verts[i1]
                if ei < full_cnt:
                    sd.line([p0, p1], fill=(255, 232, 168, int(92 * glow_done)), width=4)
                    sd.line([p0, p1], fill=(255, 248, 224, int(218 * glow_done)), width=2)
                    drawn_nodes.add(i0)
                    drawn_nodes.add(i1)
                elif ei == full_cnt and frac > 0.01:
                    pm = (lerp(p0[0], p1[0], frac), lerp(p0[1], p1[1], frac))
                    sd.line([p0, pm], fill=(255, 232, 168, 120), width=4)
                    sd.line([p0, pm], fill=(255, 250, 232, 235), width=2)
                    drawn_nodes.add(i0)
                    spark_pts.append((pm[0], pm[1], (255, 240, 178), 0.72))
            for ni in drawn_nodes:
                nx, ny = verts[ni]
                safe_ellipse(sd, nx, ny, 3.6, 3.6, fill=(255, 250, 226, 245))
                spark_pts.append((nx, ny, (255, 226, 152), 0.26 * glow_done))

        # Sweeping watercolor shooting stars
        for ms, mdur, x0, y0, x1, y1, mcol in self.meteors:
            mp = (lt - ms) / mdur
            if 0.0 <= mp <= 1.25:
                head_u = clamp(mp, 0.0, 1.0)
                tail_u = clamp(mp - 0.36, 0.0, 1.0)
                hx, hy = lerp(x0, x1, head_u), lerp(y0, y1, head_u)
                tx, ty = lerp(x0, x1, tail_u), lerp(y0, y1, tail_u)
                fade = 1.0 - smoothstep(0.75, 1.25, mp)
                for seg in range(10):
                    su0 = seg / 10.0
                    su1 = (seg + 1) / 10.0
                    pa = (lerp(tx, hx, su0), lerp(ty, hy, su0))
                    pb = (lerp(tx, hx, su1), lerp(ty, hy, su1))
                    sd.line([pa, pb], fill=mcol + (int(235 * su1 * fade),), width=max(1, int(1 + su1 * 4)))
                if mp < 1.02:
                    safe_ellipse(sd, hx, hy, 4.5, 4.5, fill=(255, 255, 246, int(250 * fade)))
                    spark_pts.append((hx, hy, mcol, 0.85 * fade))
                else:
                    # Gentle expanding impact ring near horizon
                    br = (mp - 1.0) * 180.0
                    safe_ellipse(sd, x1, y1, br, br * 0.45, outline=mcol + (int(165 * fade),), width=2)

        sky_arr = np.asarray(sky, dtype=np.uint8).copy()
        blit_additive(sky_arr, self.glows[420], moon_x, moon_y, (216, 228, 255), strength=0.30 + 0.06 * pulse)
        blit_additive(sky_arr, self.glows[220], moon_x + 12, moon_y, (255, 238, 178), strength=0.38)
        for sx, sy, scol, sstr in spark_pts:
            blit_additive(sky_arr, self.glows[48], sx, sy, scol, strength=sstr)

        # Symmetrical Salar-de-Uyuni glass mirror sea reflecting EVERY star, moon, whale & constellation!
        arr = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        arr[: self.horizon] = sky_arr
        rh = HEIGHT - self.horizon
        mirror_src = sky_arr[self.horizon - rh : self.horizon][::-1].copy()
        mirror_rip = ripple_reflection(mirror_src, t, amp_top=0.4, amp_bot=5.2, freq1=42.0, spd1=1.8, freq2=96.0, spd2=-2.9)
        y_dep = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None, None]
        sea_tint = np.array([14.0, 26.0, 56.0], dtype=np.float32)[None, None, :]
        arr[self.horizon :] = np.clip(
            mirror_rip.astype(np.float32) * (0.86 - 0.22 * y_dep) + sea_tint * (0.14 + 0.20 * y_dep),
            0.0, 255.0,
        ).astype(np.uint8)

        # Silvery whisper-thin horizon mist seam
        seam_y0 = max(0, self.horizon - 4)
        seam_y1 = min(HEIGHT, self.horizon + 5)
        seam_env = np.array([0.18, 0.42, 0.72, 0.95, 1.0, 0.85, 0.55, 0.30, 0.12], dtype=np.float32)[: seam_y1 - seam_y0]
        arr[seam_y0:seam_y1] = np.clip(
            arr[seam_y0:seam_y1].astype(np.float32) + seam_env[:, None, None] * np.array([58.0, 72.0, 108.0]),
            0.0, 255.0,
        ).astype(np.uint8)

        # Tiny jewel-like hero paper boat gliding across the endless mirror sea
        boat_x = 345.0 + clamp(lt / SCENE_DUR, -0.1, 1.15) * 235.0
        boat_y = 458.0 + math.sin(lt * 1.9) * 2.4

        # Long shimmering gold vertical reflection pillar under boat & moon shimmer path
        for k in range(14):
            ry = boat_y + 14.0 + k * 8.5
            if ry < HEIGHT:
                rx = boat_x + math.sin(ry * 0.28 + lt * 3.1) * (1.8 + k * 0.65)
                blit_additive(arr, self.glows[64], rx, ry, (255, 206, 114), strength=max(0.0, 0.28 - k * 0.017))

        canvas = Image.fromarray(arr)
        cd = ImageDraw.Draw(canvas, "RGBA")
        # Expansive serene golden wake lines fracturing the reflected stars
        for wi in range(28):
            wu = wi / 27.0
            wx = boat_x - 24.0 - wu * 430.0
            if wx < -20:
                continue
            sp = 3.0 + wu * 44.0
            wa = int((1.0 - wu) ** 1.3 * 165)
            col = lerp_color((255, 232, 162), (176, 202, 240), wu * 0.75)
            cd.line([(wx, boat_y + 10 - sp * 0.26), (wx - 15, boat_y + 10 - sp * 0.30)], fill=col + (wa,), width=1)
            cd.line([(wx, boat_y + 12 + sp * 0.38), (wx - 15, boat_y + 12 + sp * 0.44)], fill=col + (wa,), width=2)

        # Gentle moon reflection shimmer dashes on right
        for mi in range(16):
            mu = mi / 15.0
            my = self.horizon + 20.0 + mu * 270.0
            mw = 26.0 + mu * 42.0 + math.sin(lt * 2.2 + mi) * 8.0
            mx = moon_x + math.sin(lt * 1.7 + mi * 1.3) * 10.0
            cd.line([(mx - mw, my), (mx + mw, my)], fill=(255, 246, 208, int((1.0 - mu * 0.6) * 58)), width=2)

        paste_rgba(canvas, self.boat, boat_x, boat_y, scale=0.48, angle=math.sin(lt * 1.9 + 0.6) * 2.0)

        arr = np.asarray(canvas, dtype=np.uint8).copy()
        blit_additive(arr, self.glows[220], boat_x, boat_y - 2, (255, 198, 98), strength=0.46 + 0.12 * pulse)
        blit_additive(arr, self.glows[64], boat_x, boat_y - 4, (255, 250, 218), strength=0.58)
        return arr


# ---------------------------------------------------------------------------
# SCENE 5 (30.0 - 37.5s): Climax — Spiral Paper-Boat Fleet & Watercolor Aurora
# ---------------------------------------------------------------------------
class Scene5SpiralAurora:
    def __init__(self, rng: np.random.Generator, glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows

        # Two sky bases: jewel-box amethyst twilight (t=30) -> warm rose-peach dawn-break (t=37.5)
        sky_a = make_vertical_gradient(
            WIDTH, HEIGHT,
            [
                (0.00, (30, 26, 72)),
                (0.36, (72, 52, 118)),
                (0.70, (124, 72, 132)),
                (1.00, (54, 46, 98)),
            ],
        )
        sky_a = add_watercolor_washes(
            sky_a, rng,
            colors=[(52, 112, 138), (156, 78, 136), (78, 62, 146), (186, 112, 142)],
            count=14, alpha_range=(0.10, 0.22), radius_range=(0.20, 0.48), gran_strength=0.07,
        )
        sky_b = make_vertical_gradient(
            WIDTH, HEIGHT,
            [
                (0.00, (68, 72, 128)),
                (0.34, (148, 96, 144)),
                (0.68, (226, 138, 136)),
                (1.00, (246, 188, 146)),
            ],
        )
        sky_b = add_watercolor_washes(
            sky_b, rng,
            colors=[(242, 162, 128), (212, 118, 146), (112, 166, 178), (252, 212, 148)],
            count=14, alpha_range=(0.10, 0.22), radius_range=(0.20, 0.48), gran_strength=0.07,
        )
        self.sky_a = sky_a.astype(np.float32)
        self.sky_b = sky_b.astype(np.float32)

        # Quarter-res grid for silky fluid watercolor aurora ribbons
        self.aw, self.ah = 320, 180
        self.axs = np.linspace(0.0, 1.0, self.aw, dtype=np.float32)[None, :]
        self.ays = np.linspace(0.0, 1.0, self.ah, dtype=np.float32)[:, None]

        # Pre-baked beat-synced watercolor blossom bursts
        self.blossoms = [
            paint_watercolor_blossom_ring(rng, 280, (255, 214, 138)),
            paint_watercolor_blossom_ring(rng, 280, (124, 232, 214)),
            paint_watercolor_blossom_ring(rng, 280, (248, 152, 186)),
            paint_watercolor_blossom_ring(rng, 280, (255, 228, 168)),
        ]

        # 6 pastel companion origami paper-boat palettes + radiant hero boat
        palettes = [
            ((255, 248, 236), (244, 228, 202), (206, 204, 224), (255, 212, 112)),  # Ivory gold
            ((255, 232, 238), (246, 202, 216), (208, 178, 206), (255, 196, 142)),  # Sakura pink
            ((228, 246, 255), (196, 226, 244), (168, 198, 226), (255, 232, 148)),  # Sky mist
            ((255, 248, 214), (248, 230, 176), (218, 202, 168), (255, 210, 102)),  # Butter yellow
            ((224, 250, 242), (186, 232, 218), (156, 200, 198), (255, 236, 154)),  # Mint jade
            ((240, 232, 255), (216, 202, 242), (184, 176, 218), (255, 218, 146)),  # Lavender
        ]
        self.boat_variants = [
            paint_side_paper_boat(rng, p[0], p[1], p[2], p[3], size=(180, 126), facing=1)
            for p in palettes
        ]
        self.boat_variants_flip = [
            b.transpose(Image.FLIP_LEFT_RIGHT) for b in self.boat_variants
        ]
        self.hero_boat = paint_side_paper_boat(rng, size=(220, 150), facing=1)

        # 28 companion boats on 3 ascending 3D elliptical spiral arms
        self.fleet = []
        for i in range(28):
            arm = i % 3
            theta0 = arm * (2.0 * math.pi / 3.0) + (i / 28.0) * math.pi * 3.4
            radius_base = 115.0 + (i / 28.0) * 430.0 + float(rng.uniform(-22, 22))
            y_off = float(rng.uniform(-34.0, 34.0))
            spd = float(rng.uniform(0.46, 0.64))
            var_i = i % len(self.boat_variants)
            base_sc = float(rng.uniform(0.28, 0.56))
            self.fleet.append((theta0, radius_base, y_off, spd, var_i, base_sc))

        # 75 twinkling gold-leaf flecks & rose petal sparks swirling upward
        self.flecks = [
            (
                float(rng.uniform(0, WIDTH)),
                float(rng.uniform(0, HEIGHT)),
                float(rng.uniform(22.0, 62.0)),
                float(rng.uniform(2.0, 5.2)),
                float(rng.uniform(0, math.pi * 2.0)),
                [(255, 234, 156), (255, 204, 214), (176, 246, 234), (255, 248, 226)][i % 4],
            )
            for i in range(75)
        ]

    def _render_aurora(self, lt: float, warm_u: float) -> np.ndarray:
        xs, ys = self.axs, self.ays
        acc = np.zeros((self.ah, self.aw, 3), dtype=np.float32)
        c1 = np.array([lerp(78, 128, warm_u), lerp(226, 218, warm_u), lerp(206, 198, warm_u)], dtype=np.float32)
        c2 = np.array([lerp(182, 246, warm_u), lerp(124, 148, warm_u), lerp(236, 178, warm_u)], dtype=np.float32)
        c3 = np.array([255.0, lerp(196, 224, warm_u), lerp(128, 148, warm_u)], dtype=np.float32)
        bands = [
            (0.48, 0.11, 5.2, 0.85, 0.05, 11.4, -1.15, 0.0, 0.24, 0.055, 26.0, 1.8, c1, 0.68),
            (0.36, 0.09, 4.4, -0.72, 0.06, 9.8, 0.95, 1.9, 0.26, 0.065, 22.0, -1.5, c2, 0.62),
            (0.60, 0.08, 6.0, 0.62, 0.04, 13.0, -0.85, 3.7, 0.20, 0.050, 30.0, 2.1, c3, 0.56),
        ]
        for by, a1, f1, s1, a2, f2, s2, ph, up_h, dn_h, rf, rs, col, gain in bands:
            cy = by - 0.16 * xs + a1 * np.sin(xs * f1 + lt * s1 + ph) + a2 * np.sin(xs * f2 + lt * s2)
            dy = cy - ys
            curtain = np.where(dy >= 0.0, np.exp(-dy / up_h), np.exp(dy / dn_h))
            rays = 0.60 + 0.40 * np.sin(xs * rf + lt * rs + np.sin(xs * 7.5 + lt * 0.5) * 1.4)
            env = np.sin(np.pi * np.clip(xs, 0.0, 1.0)) ** 0.55
            acc += (curtain * rays * env * gain)[:, :, None] * col[None, None, :]
        au_u8 = np.clip(acc, 0.0, 255.0).astype(np.uint8)
        return np.asarray(
            Image.fromarray(au_u8).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR),
            dtype=np.float32,
        )

    def render(self, t: float) -> np.ndarray:
        lt = t - 30.0
        warm_u = clamp(lt / SCENE_DUR, 0.0, 1.0)
        pulse = beat_pulse(t, period=BAR_DUR, decay=3.2)

        # Sky warms from jewel twilight to rose-gold sunrise-break across the climax
        sky_f = self.sky_a * (1.0 - warm_u) + self.sky_b * warm_u
        aurora = self._render_aurora(lt, warm_u)
        # Soft screen blend aurora curtains onto watercolor sky
        blended = sky_f + aurora * (1.0 - sky_f * (0.62 / 255.0))
        arr = np.clip(blended, 0.0, 255.0).astype(np.uint8)

        # Subtle descending glowing sea rim at the bottom as fleet ascends into sky
        sea_y = int(round(565.0 + warm_u * 90.0))
        if sea_y < HEIGHT:
            rh = HEIGHT - sea_y
            ref = arr[max(0, sea_y - rh) : sea_y][::-1].copy()
            if ref.shape[0] == rh:
                ref_r = ripple_reflection(ref, t, amp_top=2.0, amp_bot=9.0, freq1=36.0, spd1=3.0)
                arr[sea_y:] = np.clip(ref_r.astype(np.float32) * 0.72 + 18.0, 0.0, 255.0).astype(np.uint8)

        canvas = Image.fromarray(arr)
        cx0 = WIDTH * 0.5 + math.sin(lt * 0.45) * 26.0
        cy0 = 352.0 - warm_u * 24.0 + math.cos(lt * 0.52) * 14.0

        # Beat-synced expanding watercolor blossom halos on every waltz downbeat!
        for b_i in range(4):
            bt = b_i * BAR_DUR
            age = (lt - bt) / (BAR_DUR * 1.35)
            if 0.0 <= age <= 1.0:
                sc = 0.45 + (age ** 0.62) * 3.15
                ba = ((1.0 - age) ** 1.45) * 0.52 * smoothstep(0.0, 0.08, age)
                paste_rgba(canvas, self.blossoms[b_i], cx0, cy0, alpha=ba, scale=sc, angle=lt * 9.0 + b_i * 42.0)

        d = ImageDraw.Draw(canvas, "RGBA")

        # 3 sweeping luminous golden spiral current ribbons lifting obliquely toward upper-right
        tilt = -0.26 + math.sin(lt * 0.35) * 0.04  # oblique diagonal waltz plane
        ct, st = math.cos(tilt), math.sin(tilt)
        for arm in range(3):
            a_base = arm * (2.0 * math.pi / 3.0) + lt * 0.48
            pts = []
            for k in range(44):
                ku = k / 43.0
                ang = a_base + ku * math.pi * 2.15
                rad = 55.0 + ku * 520.0
                ex = math.cos(ang) * rad
                ey = math.sin(ang) * rad * 0.40 - ku * 85.0
                sx = cx0 + ex * ct - ey * st
                sy = cy0 + ex * st + ey * ct + 26.0
                pts.append((sx, sy))
            r_col = [(255, 228, 150), (154, 242, 226), (255, 192, 206)][arm]
            for k in range(len(pts) - 1):
                env = math.sin(math.pi * (k / (len(pts) - 1)))
                d.line([pts[k], pts[k + 1]], fill=r_col + (int(82 * env),), width=5)
                d.line([pts[k], pts[k + 1]], fill=(255, 252, 236, int(135 * env)), width=2)

        # Build depth-sorted 3D spiral fleet + hero boat
        draw_list = []
        for th0, r_base, y_off, spd, var_i, b_sc in self.fleet:
            ang = th0 + lt * spd
            # Slowly breathe outward & lift upward during crescendo
            rad = r_base * (0.92 + 0.14 * math.sin(lt * 0.65 + th0))
            depth = math.sin(ang)  # -1 far back, +1 close foreground
            ex = math.cos(ang) * rad
            ey = depth * rad * 0.36 + y_off - (lt * 14.0) * (0.25 + 0.35 * (rad / 550.0))
            sx = cx0 + ex * ct - ey * st
            sy = cy0 + ex * st + ey * ct + 18.0
            # Tangent velocity direction to determine facing & graceful bank angle
            vx = -math.sin(ang)
            vy = math.cos(ang) * 0.36
            facing_right = (vx * ct - vy * st) >= 0.0
            bank = clamp((vx * st + vy * ct) * 18.0, -22.0, 22.0)
            sc = b_sc * (0.58 + 0.56 * (depth + 1.0) * 0.5)
            alpha = 0.58 + 0.40 * (depth + 1.0) * 0.5
            # Tiny shimmering dust wake right behind each companion boat
            t_dir = -1.0 if facing_right else 1.0
            draw_list.append((depth, False, sx, sy, sc, alpha, bank, var_i, facing_right, t_dir))

        # Hero boat rides radiant focal center-front crest
        hx = cx0 - 38.0 + math.sin(lt * 1.1) * 28.0
        hy = cy0 + 22.0 + math.cos(lt * 1.4) * 14.0
        draw_list.append((0.68, True, hx, hy, 0.86 + 0.04 * pulse, 1.0, -7.5 + math.sin(lt * 2.1) * 3.5, 0, True, -1.0))

        draw_list.sort(key=lambda it: it[0])
        boat_glows: List[Tuple[float, float, int, float]] = []
        for depth, is_hero, sx, sy, sc, alpha, bank, var_i, f_right, t_dir in draw_list:
            if sx < -140 or sx > WIDTH + 140 or sy < -120 or sy > HEIGHT + 120:
                continue
            for ti in range(1, 5):
                safe_ellipse(
                    d, sx + t_dir * ti * 16.0 * sc, sy + 6.0 * sc + ti * 2.2 * sc,
                    max(1.2, (4.5 - ti * 0.7) * sc), max(1.0, (2.6 - ti * 0.4) * sc),
                    fill=(255, 240, 186, int(130 * alpha * (1.0 - ti * 0.2))),
                )
            if is_hero:
                paste_rgba(canvas, self.hero_boat, sx, sy, alpha=1.0, scale=sc, angle=bank)
                boat_glows.append((sx, sy - 6, 320, 0.58 + 0.16 * pulse))
                boat_glows.append((sx, sy - 8, 120, 0.56))
            else:
                spr = self.boat_variants[var_i] if f_right else self.boat_variants_flip[var_i]
                paste_rgba(canvas, spr, sx, sy, alpha=alpha, scale=sc, angle=bank)
                if sc > 0.34:
                    boat_glows.append((sx, sy - 4 * sc, 96, 0.26 * alpha * (0.9 + 0.15 * pulse)))

        # Floating gold-leaf flecks & watercolor rose petals rising softly
        for fx0, fy0, fspd, fr, fph, fcol in self.flecks:
            fy = (fy0 - lt * fspd) % (HEIGHT + 40.0) - 20.0
            fx = (fx0 + math.sin(lt * 1.4 + fph) * 28.0 + lt * 16.0) % (WIDTH + 40.0) - 20.0
            spin = abs(math.cos(lt * 2.6 + fph))
            fa = int((110 + 135 * spin) * (0.85 + 0.15 * pulse))
            safe_ellipse(d, fx, fy, max(1.0, fr), max(0.8, fr * (0.35 + 0.65 * spin)), fill=fcol + (min(255, fa),))

        arr = np.asarray(canvas, dtype=np.uint8).copy()
        blit_additive(arr, self.glows[420], cx0, cy0, (255, 214, 154), strength=0.22 + 0.12 * pulse)
        for gx, gy, gk, gstr in boat_glows:
            k = self.glows[260] if gk >= 260 else (self.glows[96] if gk >= 90 else self.glows[64])
            blit_additive(arr, k, gx, gy, (255, 216, 134), strength=gstr)
        return arr


# ---------------------------------------------------------------------------
# SCENE 6 (37.5 - 45.0s): Warm Dawn Harbor & Picture-Book Closing
# ---------------------------------------------------------------------------
class Scene6DawnHarbor:
    def __init__(self, rng: np.random.Generator, paper: Dict[str, object], glows: Dict[int, np.ndarray]) -> None:
        self.glows = glows
        self.paper_rgb = paper["paper_rgb"]
        self.horizon = 418

        # High-key luminous pastel morning watercolor sky
        sky = make_vertical_gradient(
            WIDTH, self.horizon,
            [
                (0.00, (144, 184, 216)),
                (0.28, (186, 206, 224)),
                (0.56, (242, 186, 182)),
                (0.82, (250, 204, 158)),
                (1.00, (255, 234, 182)),
            ],
        )
        sky = add_watercolor_washes(
            sky, rng,
            colors=[(252, 226, 170), (246, 178, 178), (168, 202, 226), (255, 240, 204)],
            count=16, alpha_range=(0.10, 0.20), radius_range=(0.18, 0.46), gran_strength=0.05,
        )
        self.sky_img = Image.fromarray(sky.astype(np.uint8))

        # Billowing sunlit morning clouds
        self.clouds = [
            (paint_watercolor_cloud(rng, 320, 118, (255, 246, 230), (232, 186, 186), alpha=210), 170.0, 96.0, 10.0),
            (paint_watercolor_cloud(rng, 390, 132, (255, 248, 236), (228, 192, 196), alpha=195), 590.0, 74.0, 8.0),
            (paint_watercolor_cloud(rng, 290, 102, (255, 244, 220), (238, 190, 174), alpha=198), 1020.0, 112.0, 12.0),
            (paint_watercolor_cloud(rng, 240, 86, (255, 248, 232), (236, 196, 182), alpha=175), 370.0, 168.0, 14.0),
            (paint_watercolor_cloud(rng, 260, 90, (255, 246, 224), (240, 192, 172), alpha=175), 860.0, 172.0, 9.5),
        ]

        # Pre-baked sunlit coastal harbor panorama (headlands, pastel cottages, blossoms, lighthouse)
        coast = Image.new("RGBA", (WIDTH, self.horizon + 48), (220, 196, 180, 0))
        cd = ImageDraw.Draw(coast)

        # Distant soft lavender-rose mountain headlands across the bay
        cd.polygon(
            [(0, self.horizon), (0, 326), (160, 310), (340, 342), (510, 378), (620, self.horizon)],
            fill=(166, 158, 184, 175),
        )
        cd.polygon(
            [(850, self.horizon), (945, 370), (1080, 336), (1210, 318), (WIDTH, 324), (WIDTH, self.horizon)],
            fill=(172, 162, 186, 180),
        )
        # Right rocky harbor spit supporting the lighthouse
        cd.polygon(
            [(915, self.horizon + 6), (968, 384), (1062, 374), (1188, 360), (WIDTH, 354), (WIDTH, self.horizon + 12)],
            fill=(136, 142, 134, 245),
        )
        # Striped white & coral-red coastal lighthouse
        lhx, lhy = 1022.0, 376.0
        cd.polygon([(lhx - 16, lhy), (lhx + 16, lhy), (lhx + 10, lhy - 86), (lhx - 10, lhy - 86)], fill=(252, 246, 236, 255))
        # Two coral-red watercolor bands
        cd.polygon([(lhx - 14, lhy - 22), (lhx + 14, lhy - 22), (lhx + 12, lhy - 44), (lhx - 12, lhy - 44)], fill=(218, 108, 96, 250))
        cd.polygon([(lhx - 11, lhy - 62), (lhx + 11, lhy - 62), (lhx + 10, lhy - 78), (lhx - 10, lhy - 78)], fill=(218, 108, 96, 250))
        # Lantern cupola & tiny dome
        cd.rectangle([lhx - 13, lhy - 89, lhx + 13, lhy - 84], fill=(92, 82, 82, 245))
        cd.rectangle([lhx - 9, lhy - 104, lhx + 9, lhy - 89], fill=(255, 238, 174, 248), outline=(92, 82, 82, 220), width=1)
        cd.polygon([(lhx - 12, lhy - 104), (lhx, lhy - 118), (lhx + 12, lhy - 104)], fill=(208, 96, 86, 252))
        draw_sketch_poly(cd, [(lhx - 16, lhy), (lhx - 10, lhy - 86), (lhx + 10, lhy - 86), (lhx + 16, lhy)], (96, 78, 74, 155), width=1, seed=55.0)
        self.lighthouse_top = (lhx, lhy - 96.0)

        # Left sunlit green-gold hillside & cozy pastel harbor village
        cd.polygon(
            [(0, self.horizon + 10), (0, 292), (112, 286), (255, 326), (392, 376), (465, self.horizon + 10)],
            fill=(144, 168, 146, 248),
        )
        # Warm stone seawall along harbor edge
        cd.rectangle([0, self.horizon - 14, 456, self.horizon + 12], fill=(198, 182, 164, 255))

        houses = [
            (22, 332, 68, 66, (250, 232, 210), (212, 128, 108)),
            (92, 344, 62, 62, (244, 220, 206), (132, 156, 170)),
            (156, 356, 74, 56, (224, 236, 222), (218, 140, 114)),
            (236, 368, 60, 44, (252, 238, 216), (196, 118, 104)),
            (304, 378, 54, 34, (242, 228, 222), (144, 162, 172)),
            (58, 294, 52, 46, (252, 240, 224), (214, 134, 112)),
            (132, 310, 56, 48, (238, 224, 208), (156, 146, 168)),
        ]
        self.chimneys = []
        for hi, (hx, hy, hw, hh, wc, rc) in enumerate(houses):
            cd.rectangle([hx, hy, hx + hw, hy + hh], fill=wc + (255,))
            # Warm sunlit right glow edge facing rising sun
            cd.rectangle([hx + hw * 0.72, hy, hx + hw, hy + hh], fill=(255, 244, 216, 110))
            rh_p = hw * 0.42
            rpts = [(hx - 6, hy + 2), (hx + hw * 0.5, hy - rh_p), (hx + hw + 6, hy + 2)]
            cd.polygon(rpts, fill=rc + (255,))
            draw_sketch_poly(cd, rpts, (108, 82, 74, 145), width=1, seed=hi * 9.0)
            for wi in range(2):
                wx = hx + (wi + 0.5) * (hw * 0.5)
                wy = hy + hh * 0.40
                cd.rounded_rectangle([wx - 6, wy - 7, wx + 6, wy + 7], radius=3, fill=(255, 232, 166, 235), outline=(112, 86, 76, 165), width=1)
            if hi in (0, 2, 5):
                cx_c = hx + hw * 0.25
                cy_c = hy - rh_p * 0.65
                cd.rectangle([cx_c - 4, cy_c - 12, cx_c + 4, hy], fill=(176, 126, 110, 250))
                self.chimneys.append((cx_c, cy_c - 14))

        # Blooming pale-pink sakura / morning blossom trees nestled among the harbor cottages
        for bx, by, br in ((14, 342, 32), (126, 366, 26), (222, 376, 28), (294, 386, 24), (364, 392, 26), (192, 336, 24)):
            cd.line([(bx, by + br * 0.4), (bx, by + br * 1.15)], fill=(116, 88, 78, 230), width=4)
            for k in range(5):
                safe_ellipse(
                    cd, bx + float(rng.uniform(-br * 0.55, br * 0.55)), by + float(rng.uniform(-br * 0.4, br * 0.3)),
                    br * 0.56, br * 0.46, fill=(250, 206, 212, 228),
                )
            safe_ellipse(cd, bx + br * 0.15, by - br * 0.15, br * 0.35, br * 0.28, fill=(255, 236, 236, 185))

        self.coast = watercolorize_rgba(coast, rng, edge_darken=0.14, gran=0.09, blur_r=1.0, wobble=0.10)

        # Warm weathered wooden harbor pier + waiting child & little cat silhouette!
        pier = Image.new("RGBA", (540, 250), (146, 112, 90, 0))
        pd = ImageDraw.Draw(pier)
        # Vertical wooden pilings stepping down into harbor water
        for px, ph in ((68, 128), (162, 118), (258, 108), (354, 100), (456, 94)):
            py_top = 128 - (px / 540.0) * 18.0
            pd.rectangle([px - 9, py_top, px + 9, py_top + ph], fill=(112, 86, 72, 250))
            pd.rectangle([px + 2, py_top, px + 9, py_top + ph], fill=(176, 138, 104, 155))  # sunlit edge
        # Perspective timber deck tapering gently out toward water center
        deck = [(0, 128), (478, 98), (478, 118), (0, 166)]
        pd.polygon(deck, fill=(166, 126, 98, 255))
        pd.polygon([(0, 128), (478, 98), (478, 106), (0, 139)], fill=(208, 168, 128, 220))
        # Individual painted plank seams
        for pi in range(18):
            u = pi / 17.0
            x_p = u * 474.0
            y_t = lerp(128.0, 98.0, u)
            y_b = lerp(164.0, 117.0, u)
            pd.line([(x_p, y_t), (x_p, y_b)], fill=(96, 70, 58, 145), width=1)
        # Mooring bollards & soft hanging rope
        for bx, by in ((150, 116), (318, 105), (454, 96)):
            pd.rounded_rectangle([bx - 7, by - 16, bx + 7, by + 4], radius=3, fill=(102, 76, 66, 252))
            safe_ellipse(pd, bx, by - 16, 8, 3.5, fill=(186, 148, 114, 240))
        pd.arc([150, 98, 318, 126], 0, 180, fill=(134, 104, 82, 195), width=2)
        # Cozy dockside wooden lantern post
        pd.line([(232, 112), (232, 34)], fill=(96, 74, 64, 248), width=5)
        pd.line([(232, 42), (254, 42)], fill=(96, 74, 64, 248), width=3)
        safe_ellipse(pd, 254, 52, 7.5, 9.0, fill=(255, 236, 174, 240), outline=(98, 76, 66, 200), width=1)

        # Tender storybook child sitting on pier edge next to a little cat watching the boat arrive!
        chx, chy = 420.0, 98.0
        # Dangling legs
        pd.line([(chx + 4, chy + 2), (chx + 10, chy + 26)], fill=(98, 76, 72, 240), width=4)
        pd.line([(chx + 12, chy + 1), (chx + 17, chy + 24)], fill=(98, 76, 72, 240), width=4)
        # Soft coral-cream sweater & warm scarf
        pd.polygon([(chx - 10, chy + 3), (chx + 12, chy + 2), (chx + 8, chy - 24), (chx - 9, chy - 22)], fill=(228, 138, 118, 252))
        pd.line([(chx - 6, chy - 22), (chx - 18, chy - 12)], fill=(248, 224, 152, 240), width=5)
        # Child head & sunlit hair silhouette
        safe_ellipse(pd, chx + 1, chy - 33, 10.5, 10.5, fill=(92, 68, 62, 248))
        safe_ellipse(pd, chx + 5, chy - 35, 6.0, 7.0, fill=(146, 106, 86, 150))  # warm dawn rim
        # Little sitting cat right beside the child (with upright ears & curled tail!)
        catx, caty = 386.0, 100.0
        safe_ellipse(pd, catx, caty - 9, 7.5, 10.5, fill=(84, 66, 62, 245))
        safe_ellipse(pd, catx + 1, caty - 22, 6.2, 5.8, fill=(84, 66, 62, 245))
        pd.polygon([(catx - 4, caty - 25), (catx - 5, caty - 32), (catx, caty - 27)], fill=(84, 66, 62, 245))
        pd.polygon([(catx + 2, caty - 27), (catx + 6, caty - 32), (catx + 6, caty - 25)], fill=(84, 66, 62, 245))
        pd.arc([catx - 18, caty - 14, catx - 2, caty + 2], 40, 260, fill=(84, 66, 62, 235), width=3)

        draw_sketch_poly(pd, deck, (94, 68, 56, 155), width=2, seed=77.0)
        self.pier = watercolorize_rgba(pier, rng, edge_darken=0.14, gran=0.10, blur_r=0.8, wobble=0.07)

        # Tiny docked harbor boats bobbing peacefully in left-mid distance
        self.dock_boats = [(296.0, 454.0, 0.0, (236, 148, 126)), (368.0, 466.0, 1.8, (148, 178, 192)), (192.0, 472.0, 3.3, (238, 206, 142))]

        # Hero origami paper boat coming home (facing LEFT toward waiting pier & child!)
        self.hero_boat = paint_side_paper_boat(rng, facing=-1)

        # Shimmering sun-path diamond glints
        self.glints = []
        for i in range(88):
            u = float(rng.random()) ** 0.82
            gy = self.horizon + 10.0 + u * (HEIGHT - self.horizon - 22.0)
            spread = 32.0 + u * 270.0
            gx = 768.0 + float(rng.uniform(-1.0, 1.0)) * spread * (0.4 + 0.6 * float(rng.random()))
            gw = float(rng.uniform(6.0, 24.0)) * (0.45 + 0.9 * u)
            self.glints.append((gx, gy, gw, float(rng.uniform(2.0, 5.2)), float(rng.uniform(0, math.pi * 2.0))))

        # 6 graceful flapping watercolor seagulls
        self.gulls = [
            (220.0, 148.0, 34.0, 1.0, 3.6, 0.2),
            (278.0, 168.0, 30.0, 0.78, 4.1, 1.7),
            (640.0, 118.0, 28.0, 0.85, 3.8, 2.9),
            (840.0, 156.0, 32.0, 0.92, 3.5, 4.1),
            (910.0, 138.0, 26.0, 0.70, 4.4, 0.9),
            (490.0, 192.0, 24.0, 0.65, 4.2, 3.3),
        ]

        # 24 delicate floating sakura / morning breeze petals
        self.petals = [
            (
                float(rng.uniform(0, WIDTH)),
                float(rng.uniform(60, HEIGHT - 80)),
                float(rng.uniform(26.0, 54.0)),
                float(rng.uniform(10.0, 22.0)),
                float(rng.uniform(3.5, 6.2)),
                float(rng.uniform(0, math.pi * 2.0)),
                (255, 220, 224) if i % 2 == 0 else (255, 246, 228),
            )
            for i in range(24)
        ]

        # Chimney smoke puff
        sp = Image.new("RGBA", (36, 36), (255, 248, 240, 0))
        safe_ellipse(ImageDraw.Draw(sp), 18, 18, 11, 10, fill=(255, 248, 240, 130))
        self.smoke = sp.filter(ImageFilter.GaussianBlur(radius=3.5))

    def render(self, t: float) -> np.ndarray:
        lt = clamp(t - 37.5, -1.0, 8.0)
        u = clamp(lt / SCENE_DUR, 0.0, 1.0)
        pulse = beat_pulse(t, period=BAR_DUR, decay=4.2)

        sun_x = 768.0
        sun_y = 392.0 - u * 44.0

        upper = self.sky_img.copy()
        ud = ImageDraw.Draw(upper, "RGBA")

        # 12 gently rotating translucent sunrise pastel light rays
        for ri in range(12):
            ang = -math.pi + (ri / 11.0) * math.pi + math.sin(lt * 0.18) * 0.06
            half_a = 0.055
            p1 = (sun_x + math.cos(ang - half_a) * 680.0, sun_y + math.sin(ang - half_a) * 680.0)
            p2 = (sun_x + math.cos(ang + half_a) * 680.0, sun_y + math.sin(ang + half_a) * 680.0)
            ud.polygon([(sun_x, sun_y), p1, p2], fill=(255, 244, 206, 26))

        # Rising warm gouache sun disc
        safe_ellipse(ud, sun_x, sun_y, 76, 76, fill=(255, 232, 166, 85))
        safe_ellipse(ud, sun_x, sun_y, 50, 50, fill=(255, 246, 206, 215))
        safe_ellipse(ud, sun_x, sun_y, 38, 38, fill=(255, 252, 232, 248))

        # Drifting sunlit morning clouds
        for c_img, bx, by, spd in self.clouds:
            cx = (bx + lt * spd) % (WIDTH + 420.0) - 210.0
            paste_rgba(upper, c_img, cx, by, alpha=0.92)

        # Gentle breakfast chimney smoke rising from cottages
        for ch_x, ch_y in self.chimneys:
            for pi in range(4):
                age = (lt * 0.36 + pi * 0.25 + ch_x * 0.02) % 1.0
                px = ch_x + age * 24.0 + math.sin(age * 4.5 + lt) * 4.0
                py = ch_y - age * 52.0
                paste_rgba(upper, self.smoke, px, py, alpha=(1.0 - age) * 0.62, scale=0.42 + age * 1.0)

        # Coastal headland, pastel harbor village, sakura trees & striped lighthouse
        coast_crop = self.coast.crop((0, 0, WIDTH, self.horizon))
        upper.paste(coast_crop, (0, 0), coast_crop.getchannel("A"))

        # Fading lighthouse beam powering down gracefully as dawn arrives
        beam_a = int(52 * (1.0 - smoothstep(1.5, 5.8, lt)))
        if beam_a > 2:
            lhx, lhy = self.lighthouse_top
            b_ang = -0.18 + math.sin(lt * 0.9) * 0.28
            ud.polygon(
                [
                    (lhx, lhy),
                    (lhx - math.cos(b_ang - 0.08) * 320, lhy - math.sin(b_ang - 0.08) * 320),
                    (lhx - math.cos(b_ang + 0.08) * 320, lhy - math.sin(b_ang + 0.08) * 320),
                ],
                fill=(255, 244, 186, beam_a),
            )

        # Animated wing-flapping white watercolor seagulls soaring across morning sky
        for gx0, gy0, gspd, gsc, gfreq, gph in self.gulls:
            gx = (gx0 + lt * gspd) % (WIDTH + 160.0) - 80.0
            gy = gy0 + math.sin(lt * 0.9 + gph) * 14.0 - lt * 2.2
            flap = math.sin(lt * gfreq + gph) * 9.5 * gsc
            w_span = 17.0 * gsc
            pts = [
                (gx - w_span, gy - flap * 0.8 + 2 * gsc),
                (gx - w_span * 0.45, gy - abs(flap) * 0.45 - 3.5 * gsc),
                (gx, gy + flap * 0.25),
                (gx + w_span * 0.45, gy - abs(flap) * 0.45 - 3.5 * gsc),
                (gx + w_span, gy - flap * 0.8 + 2 * gsc),
            ]
            ud.line(pts, fill=(132, 134, 152, 120), width=max(2, int(3.2 * gsc)))
            ud.line([(x, y - 1.2) for x, y in pts], fill=(255, 251, 244, 242), width=max(2, int(2.6 * gsc)))

        upper_arr = np.asarray(upper, dtype=np.uint8).copy()
        blit_additive(upper_arr, self.glows[420], sun_x, sun_y, (255, 224, 158), strength=0.45 + 0.06 * pulse)

        # Warm shimmering dawn harbor water with reflected pastel sky & villages
        arr = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
        arr[: self.horizon] = upper_arr
        rh = HEIGHT - self.horizon
        refl_src = upper_arr[self.horizon - rh : self.horizon][::-1].copy()
        refl_rip = ripple_reflection(refl_src, t, amp_top=1.2, amp_bot=8.0, freq1=36.0, spd1=2.1, freq2=82.0, spd2=-3.4)
        y_dep = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None, None]
        sea_warm = np.array([224.0, 194.0, 178.0], dtype=np.float32)[None, None, :]
        sea_deep = np.array([138.0, 162, 184.0], dtype=np.float32)[None, None, :]
        tint = sea_warm * (1.0 - y_dep) + sea_deep * y_dep
        arr[self.horizon :] = np.clip(
            refl_rip.astype(np.float32) * 0.72 + tint * 0.28,
            0.0, 255.0,
        ).astype(np.uint8)

        canvas = Image.fromarray(arr)
        cd = ImageDraw.Draw(canvas, "RGBA")

        # Gentle seawall bottom overlap
        coast_low = self.coast.crop((0, self.horizon, WIDTH, self.coast.height))
        canvas.paste(coast_low, (0, self.horizon), coast_low.getchannel("A"))

        # Shimmering diamond sun-path glints dancing across harbor water
        for gx, gy, gw, gspd, gph in self.glints:
            tw = 0.5 + 0.5 * math.sin(lt * gspd + gph)
            if tw > 0.28:
                ga = int((tw - 0.28) / 0.72 * 225)
                sx = gx + math.sin(lt * 1.4 + gph) * 6.0
                safe_ellipse(cd, sx, gy, gw * (0.5 + 0.5 * tw), 1.8 + 1.1 * tw, fill=(255, 250, 224, ga))

        # Tiny docked wooden harbor boats bobbing asynchronously
        for dbx, dby, dph, dbcol in self.dock_boats:
            bob = math.sin(lt * 1.9 + dph) * 2.5
            cd.polygon(
                [(dbx - 20, dby + bob), (dbx + 20, dby + bob), (dbx + 13, dby + 9 + bob), (dbx - 13, dby + 9 + bob)],
                fill=dbcol + (242,), outline=(98, 78, 72, 175),
            )
            cd.line([(dbx, dby + bob), (dbx, dby - 20 + bob)], fill=(108, 86, 76, 210), width=1)
            safe_ellipse(cd, dbx, dby + 11, 24, 3.5, outline=(255, 246, 226, 95), width=1)

        # Warm wooden pier with waiting child & cat!
        paste_rgba(canvas, self.pier, 254.0, 526.0, alpha=1.0)

        # Hero origami paper boat gliding peacefully home to rest beside the pier!
        arrive = smoothstep(0.0, 5.2, lt)
        ease_out = 1.0 - (1.0 - arrive) ** 2.1
        boat_x = lerp(748.0, 532.0, ease_out)
        boat_y = lerp(562.0, 540.0, ease_out) + math.sin(lt * 2.0) * 3.0
        boat_ang = math.sin(lt * 2.0 + 0.7) * 2.6

        # Delicate resting water ripples circling the arriving paper boat
        for k in range(3):
            age = (lt * 0.45 + k * 0.33) % 1.0
            safe_ellipse(
                cd, boat_x + 10.0 * age, boat_y + 15.0,
                32.0 + age * 68.0, 7.0 + age * 14.0,
                outline=(255, 248, 224, int((1.0 - age) * 145)), width=2,
            )
        paste_rgba(canvas, self.hero_boat, boat_x, boat_y, scale=0.72, angle=boat_ang)

        # Floating pastel sakura / morning breeze petals
        for px0, py0, pvx, pvy, pr, pph, pcol in self.petals:
            px = (px0 + lt * pvx + math.sin(lt * 1.6 + pph) * 18.0) % (WIDTH + 40.0) - 20.0
            py = (py0 + lt * pvy + math.cos(lt * 1.9 + pph) * 10.0) % (HEIGHT + 40.0) - 20.0
            safe_ellipse(cd, px, py, pr, pr * 0.58, fill=pcol + (212,))

        # Gentle cinematic pull-back zoom (1.06 -> 1.00 across lt = 0..4.8s)
        zoom = lerp(1.06, 1.00, smoothstep(0.0, 4.8, lt))
        if zoom > 1.001:
            cw = int(round(WIDTH / zoom))
            ch = int(round(HEIGHT / zoom))
            cx_z = int(round((WIDTH - cw) * 0.5))
            cy_z = int(round((HEIGHT - ch) * 0.52))
            canvas = canvas.crop((cx_z, cy_z, cx_z + cw, cy_z + ch)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)

        arr = np.asarray(canvas, dtype=np.uint8).copy()
        # Boat's gentle warm heart light still glowing tenderly beside the dock
        bx_z = WIDTH * 0.5 + (boat_x - WIDTH * 0.5) * zoom
        by_z = HEIGHT * 0.52 + (boat_y - HEIGHT * 0.52) * zoom
        blit_additive(arr, self.glows[160], bx_z, by_z - 4, (255, 212, 124), strength=0.34 + 0.08 * pulse)
        # Subtle warm dock lantern glow
        blit_additive(arr, self.glows[96], 238.0, 452.0, (255, 224, 146), strength=0.22 * (1.0 - u * 0.5))
        return arr


# ---------------------------------------------------------------------------
# 5 Completely Unique Watercolor / Picture-Book Scene Transitions
# ---------------------------------------------------------------------------
def blend_transition(
    kind: str,
    a: np.ndarray,
    b: np.ndarray,
    p: float,
    paper: Dict[str, object],
) -> np.ndarray:
    p = clamp(p, 0.0, 1.0)
    if p <= 0.001:
        return a
    if p >= 0.999:
        return b
    ps = p * p * (3.0 - 2.0 * p)
    h, w, _ = a.shape
    a_f = a.astype(np.float32)
    b_f = b.astype(np.float32)
    noise_a: np.ndarray = paper["trans_a"]  # type: ignore[assignment]

    if kind == "wet_wipe":
        # 1 -> 2: Diagonal organic wet-watercolor wash bleed with darkened caustic edge!
        xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        d = xx * 0.66 + (1.0 - yy) * 0.34 + (noise_a - 0.5) * 0.34
        thresh = lerp(-0.26, 1.28, ps)
        m = np.clip((thresh - d) / 0.14, 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        rim = 4.0 * m * (1.0 - m) * math.sin(math.pi * ps)
        out = a_f * (1.0 - m[:, :, None]) + b_f * m[:, :, None]
        # Darkened slate-indigo wet pigment edge
        out = out * (1.0 - rim[:, :, None] * 0.30) + np.array([48.0, 66.0, 94.0]) * (rim[:, :, None] * 0.12)
        return np.clip(out, 0.0, 255.0).astype(np.uint8)

    if kind == "mist_iris":
        # 2 -> 3: Golden misty bokeh aperture expanding from the bridge archway!
        xx = (np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :] - 0.56) * 1.45
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None] - 0.60
        rad = np.sqrt(xx * xx + yy * yy) + (noise_a - 0.5) * 0.28
        thresh = lerp(-0.22, 1.48, ps)
        m = np.clip((thresh - rad) / 0.26, 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        fog = (math.sin(math.pi * ps) ** 1.35) * 0.42 * (0.55 + 0.45 * (4.0 * m * (1.0 - m)))
        out = a_f * (1.0 - m[:, :, None]) + b_f * m[:, :, None]
        mist_col = np.array([250.0, 224.0, 162.0], dtype=np.float32)
        out = out * (1.0 - fog[:, :, None]) + mist_col[None, None, :] * fog[:, :, None]
        return np.clip(out, 0.0, 255.0).astype(np.uint8)

    if kind == "ink_curtain":
        # 3 -> 4: Descending deep indigo ink-drop curtain + warm firefly shimmer veil!
        noise_d: np.ndarray = paper["trans_drip"]  # type: ignore[assignment]
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
        d = yy + (noise_d - 0.5) * 0.36
        thresh = lerp(-0.28, 1.30, ps)
        m = np.clip((thresh - d) / 0.16, 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        rim = 4.0 * m * (1.0 - m) * math.sin(math.pi * ps)
        out = a_f * (1.0 - m[:, :, None]) + b_f * m[:, :, None]
        shimmer = (noise_a > 0.60).astype(np.float32) * rim
        out = out * (1.0 - rim[:, :, None] * 0.22) + np.array([240.0, 242.0, 178.0]) * (shimmer[:, :, None] * 0.45)
        return np.clip(out, 0.0, 255.0).astype(np.uint8)

    if kind == "star_bloom":
        # 4 -> 5: Radiant 8-petal starburst pastel pigment bloom from shooting-star point!
        xx = (np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :] - 0.50) * 1.55
        yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None] - 0.53
        rad = np.sqrt(xx * xx + yy * yy)
        ang = np.arctan2(yy, xx)
        petals = 0.07 * np.sin(ang * 8.0 + ps * 2.4)
        d = rad + petals + (noise_a - 0.5) * 0.20
        thresh = lerp(-0.20, 1.38, ps)
        m = np.clip((thresh - d) / 0.22, 0.0, 1.0)
        m = m * m * (3.0 - 2.0 * m)
        ring = 4.0 * m * (1.0 - m) * math.sin(math.pi * ps)
        out = a_f * (1.0 - m[:, :, None]) + b_f * m[:, :, None]
        gold = np.array([255.0, 224.0, 164.0], dtype=np.float32)
        out = out + gold[None, None, :] * (ring[:, :, None] * 0.55) * (1.0 - out * (0.45 / 255.0))
        return np.clip(out, 0.0, 255.0).astype(np.uint8)

    # 5 -> 6 ("page_turn"): Realistic curved picture-book page turn on thick cream washi!
    paper_rgb: np.ndarray = paper["paper_rgb"]  # type: ignore[assignment]
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xs = np.arange(w, dtype=np.float32)[None, :]
    fold_x = (w + 180.0) * (1.0 - ps) - 230.0 * ps + ys * 56.0
    env_p = math.sin(math.pi * ps)
    curl_w = 50.0 + 102.0 * env_p
    dist = xs - fold_x

    right_mask = np.clip((dist + 1.5) * 0.5, 0.0, 1.0)
    sh_str = 0.44 * (env_p ** 0.35)
    shadow_b = 1.0 - sh_str * np.exp(-np.maximum(dist, 0.0) / (34.0 + 38.0 * env_p))
    out = a_f * (1.0 - right_mask[:, :, None]) + (b_f * shadow_b[:, :, None]) * right_mask[:, :, None]

    # Soft bend shadow just to the left of the lifted paper curl
    left_dist = np.maximum(-dist - curl_w, 0.0)
    in_left = (dist < -curl_w).astype(np.float32)
    out *= (1.0 - 0.18 * (env_p ** 0.35) * in_left * np.exp(-left_dist / 42.0))[:, :, None]

    # Curled warm reverse side of thick watercolor paper with faint ink show-through
    u = (dist + curl_w) / max(curl_w, 1.0)
    curl_mask = np.clip(np.minimum(u * 12.0, (1.0 - u) * 14.0), 0.0, 1.0) * (env_p ** 0.25)
    uc = np.clip(u, 0.0, 1.0)
    cyl = 0.78 + 0.25 * (np.sin(np.pi * uc) ** 0.72) - 0.09 * (1.0 - uc)
    back_col = paper_rgb.astype(np.float32) * cyl[:, :, None] * 0.89 + a_f * 0.11
    out = out * (1.0 - curl_mask[:, :, None]) + back_col * curl_mask[:, :, None]
    return np.clip(out, 0.0, 255.0).astype(np.uint8)


# ---------------------------------------------------------------------------
# Main Rendering Pipeline
# ---------------------------------------------------------------------------
def resolve_ffmpeg() -> str:
    if Path(DEFAULT_FFMPEG).exists():
        return DEFAULT_FFMPEG
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        f"ffmpeg binary not found at {DEFAULT_FFMPEG} or on PATH."
    )


def main() -> None:
    t_start = time.perf_counter()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = resolve_ffmpeg()

    print(f"『{TITLE_TEXT}』 — Procedural Watercolor Picture-Book MV Renderer", flush=True)
    print(f"Target: {out_path} ({WIDTH}x{HEIGHT}, {FPS} fps, {TOTAL_FRAMES} frames, {DURATION:.1f}s)", flush=True)

    with tempfile.TemporaryDirectory(prefix="kamibune_mv_") as tmp_dir:
        tmp = Path(tmp_dir)
        wav_path = tmp / "soundtrack.wav"
        err_path = tmp / "ffmpeg_stderr.log"

        # Step 1: Synthesize original stereo soundtrack
        t0 = time.perf_counter()
        print("[1/3] Synthesizing lush 45s 3/4 waltz stereo soundtrack...", flush=True)
        generate_soundtrack(wav_path)
        print(f"      Audio done in {time.perf_counter() - t0:.2f}s ({wav_path.stat().st_size / 1e6:.2f} MB WAV)", flush=True)

        # Step 2: Pre-bake cold-press washi textures, watercolor scenes, & Japanese text cards
        t1 = time.perf_counter()
        print("[2/3] Pre-baking washi paper grain, 6 watercolor scenes & Japanese typography...", flush=True)
        rng = np.random.default_rng(424242)
        paper = build_washi_paper_set(rng)
        glows = {sz: make_glow_kernel(sz, power=2.25) for sz in (48, 64, 96, 160, 220, 260, 420)}
        text_assets = build_text_assets(rng)
        print(f"      Verified CJK font loaded: {text_assets['font_name']}", flush=True)

        scenes = [
            Scene1RainPuddle(rng, paper, glows),
            Scene2RainyTown(rng, glows),
            Scene3LanternForest(rng, glows),
            Scene4StarryMirror(rng, glows),
            Scene5SpiralAurora(rng, glows),
            Scene6DawnHarbor(rng, paper, glows),
        ]
        # Transition schedule: (t_start, t_end, idx_a, idx_b, kind)
        transitions = [
            (7.05, 7.95, 0, 1, "wet_wipe"),
            (14.55, 15.45, 1, 2, "mist_iris"),
            (22.05, 22.95, 2, 3, "ink_curtain"),
            (29.55, 30.45, 3, 4, "star_bloom"),
            (37.00, 38.00, 4, 5, "page_turn"),
        ]
        print(f"      Assets ready in {time.perf_counter() - t1:.2f}s", flush=True)

        # Step 3: Stream 1080 raw RGB24 frames directly into ffmpeg H.264/AAC muxer
        t2 = time.perf_counter()
        print("[3/3] Rendering & encoding 1080 frames...", flush=True)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(wav_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ]

        paper_mult: List[Image.Image] = paper["mult"]  # type: ignore[assignment]
        paper_fiber: List[Image.Image] = paper["fiber"]  # type: ignore[assignment]
        paper_rgb: np.ndarray = paper["paper_rgb"]  # type: ignore[assignment]
        deckle_field: np.ndarray = paper["deckle_field"]  # type: ignore[assignment]

        with open(err_path, "wb") as err_file:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err_file)
            assert proc.stdin is not None
            try:
                for fi in range(TOTAL_FRAMES):
                    t = fi / float(FPS)

                    # Render active scene or unique watercolor transition
                    frame_arr: Optional[np.ndarray] = None
                    for ts, te, ia, ib, kind in transitions:
                        if ts <= t <= te:
                            p = (t - ts) / (te - ts)
                            fa = scenes[ia].render(t)
                            fb = scenes[ib].render(t)
                            frame_arr = blend_transition(kind, fa, fb, p, paper)
                            break
                    if frame_arr is None:
                        s_idx = min(5, max(0, int(t // SCENE_DUR)))
                        frame_arr = scenes[s_idx].render(t)

                    # Subtle organic deckled cream washi picture-book border
                    # Expands gently inward during the closing storybook bookend (41.8 -> 44.5s)
                    close_u = smoothstep(41.8, 44.4, t)
                    open_u = 1.0 - smoothstep(0.0, 1.6, t)
                    b_thresh = 0.964 - open_u * 0.045 - close_u * 0.115
                    b_feather = 0.030 + close_u * 0.025
                    frame_arr = apply_deckled_border(
                        frame_arr, paper_rgb, deckle_field,
                        threshold=b_thresh, feather=b_feather, rim_strength=0.14,
                    )

                    # Gentle 8 fps ("on threes") cold-press washi paper tooth & kozo fiber boil
                    boil_i = (fi // 3) % 3
                    pil_frame = Image.fromarray(frame_arr)
                    pil_frame = ImageChops.multiply(pil_frame, paper_mult[boil_i])
                    pil_frame = ImageChops.add(pil_frame, paper_fiber[boil_i])

                    # Synchronized Japanese lyric subtitles, opening title & closing end card
                    draw_text_overlays(pil_frame, t, text_assets)

                    # Soft poetic fade into warm cream parchment at very end (44.45 -> 44.98s)
                    if t > 44.45:
                        fu = smoothstep(44.45, 44.96, t)
                        cur = np.asarray(pil_frame, dtype=np.float32)
                        fin = cur * (1.0 - fu) + paper_rgb.astype(np.float32) * fu
                        out_bytes = np.clip(fin, 0.0, 255.0).astype(np.uint8).tobytes()
                    else:
                        out_bytes = pil_frame.tobytes()

                    proc.stdin.write(out_bytes)

                    if (fi + 1) % 120 == 0 or fi == TOTAL_FRAMES - 1:
                        el = time.perf_counter() - t2
                        fps_eff = (fi + 1) / max(el, 1e-6)
                        print(
                            f"      Frame {fi + 1:4d}/{TOTAL_FRAMES} ({t + 1.0 / FPS:5.2f}s) "
                            f"— {fps_eff:5.1f} fps ({el:5.1f}s elapsed)",
                            flush=True,
                        )
            finally:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                ret = proc.wait()

        if ret != 0:
            err_txt = err_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"ffmpeg exited with status {ret}:\n{err_txt}")

    if not out_path.exists() or out_path.stat().st_size == 0:
        raise RuntimeError(f"Output file missing or empty: {out_path}")

    size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"Done! Saved {out_path} ({size_mb:.2f} MB) in {time.perf_counter() - t_start:.2f}s total.", flush=True)


if __name__ == "__main__":
    main()
