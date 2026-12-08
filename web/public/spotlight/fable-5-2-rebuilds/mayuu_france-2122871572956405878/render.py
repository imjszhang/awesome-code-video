#!/usr/bin/env python3
"""
"Between the Pages" — A 16-second poetic motion-design short film (1280x720, 24 fps).

A cat is drafted in delicate graphite pencil construction lines on textured cream
spiral-sketchbook paper, inked cleanly stroke-by-stroke with tapered sumi ribbons,
awakens off its own pencil blueprint, and leaps into the plunging open sketchbook
across 3D curling turning pages with true linear-light subframe motion blur,
accompanied by a synthesized stereo felt-piano & tactile foley soundtrack.

Dependencies: Python stdlib, Pillow, NumPy, /opt/homebrew/bin/ffmpeg.
Output: output.mp4 beside this script (H.264 yuv420p + stereo AAC, no PNG temp files).
"""
from __future__ import annotations

import math
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
W, H = 1280, 720
FPS = 24
DURATION = 16.0
N_FRAMES = int(round(FPS * DURATION))  # 384 frames
SR = 44100
N_SAMPLES = int(round(DURATION * SR))  # 705,600 stereo frames
OUT_PATH = Path(__file__).resolve().parent / "output.mp4"

_RESAMPLE = getattr(Image, "Resampling", Image)
BILINEAR = _RESAMPLE.BILINEAR
BICUBIC = _RESAMPLE.BICUBIC

SERIF_ITALIC_FONTS = [
    "/System/Library/Fonts/Supplemental/Georgia Italic.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
    "/System/Library/Fonts/Palatino.ttc",
    "/System/Library/Fonts/Supplemental/Baskerville.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
]
SERIF_REG_FONTS = [
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Palatino.ttc",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Baskerville.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
]
MONO_FONTS = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]

# Palette (RGB)
COL_DESK_DARK = (40, 30, 22)
COL_BOARD = (58, 48, 39)
COL_CREAM = (244, 236, 216)
COL_CREAM_BRIGHT = (252, 246, 232)
COL_CREAM_SHADE = (214, 200, 170)
COL_CREAM_EDGE = (176, 159, 128)
COL_BLUE_GUIDE = (118, 138, 154)
COL_GRAPHITE = (78, 73, 66)
COL_GRAPHITE_DARK = (56, 52, 47)
COL_SUMI = (23, 20, 19)
COL_SUMI_SOFT = (38, 34, 32)
COL_RULE_BLUE = (158, 174, 184)
COL_RULE_ROSE = (196, 146, 136)
COL_AMBER = (224, 152, 48)
COL_AMBER_GLOW = (248, 204, 110)
COL_VERMILION = (182, 65, 44)
COL_WIRE_DARK = (48, 43, 39)
COL_WIRE_SPEC = (198, 189, 172)


# ---------------------------------------------------------------------------
# Math & Easing Helpers
# ---------------------------------------------------------------------------
def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 <= e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def smootherstep(e0: float, e1: float, x: float) -> float:
    if e1 <= e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def ease_out_cubic(t: float) -> float:
    u = 1.0 - clamp(t)
    return 1.0 - u * u * u


def ease_in_cubic(t: float) -> float:
    u = clamp(t)
    return u * u * u


def ease_in_out_cubic(t: float) -> float:
    u = clamp(t)
    return 4.0 * u * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 3) * 0.5


def rgba(col: tuple[int, int, int], alpha: float = 1.0) -> tuple[int, int, int, int]:
    a = int(round(clamp(alpha) * 255.0))
    return (
        max(0, min(255, int(col[0]))),
        max(0, min(255, int(col[1]))),
        max(0, min(255, int(col[2]))),
        a,
    )


def rgb_mix(
    c0: tuple[int, int, int], c1: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    u = clamp(t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * u)),
        int(round(c0[1] + (c1[1] - c0[1]) * u)),
        int(round(c0[2] + (c1[2] - c0[2]) * u)),
    )


def rgb_shade(col: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return (
        max(0, min(255, int(round(col[0] * k)))),
        max(0, min(255, int(round(col[1] * k)))),
        max(0, min(255, int(round(col[2] * k)))),
    )


def safe_ellipse(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
    rx = max(0.5, float(rx))
    ry = max(0.5, float(ry))
    box = (float(cx - rx), float(cy - ry), float(cx + rx), float(cy + ry))
    draw.ellipse(box, fill=fill, outline=outline, width=max(1, int(round(width))))


# ---------------------------------------------------------------------------
# Font & Cached Text Stamps
# ---------------------------------------------------------------------------
def load_font(candidates: list[str], size: int) -> ImageFont.ImageFont:
    px = max(8, int(round(size)))
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, px)
            except OSError:
                continue
    return ImageFont.load_default()


def make_text_stamp(
    text: str,
    font: ImageFont.ImageFont,
    color: tuple[int, int, int],
    pad: int = 12,
) -> Image.Image:
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    try:
        x0, y0, x1, y1 = probe.textbbox((0, 0), text, font=font)
    except AttributeError:
        tw, th = probe.textsize(text, font=font)
        x0, y0, x1, y1 = 0, 0, tw, th
    tw = max(4, int(math.ceil(x1 - x0)))
    th = max(4, int(math.ceil(y1 - y0)))
    im = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.text((pad - x0, pad - y0), text, font=font, fill=(color[0], color[1], color[2], 255))
    return im


def paste_stamp(
    dst: Image.Image,
    stamp: Image.Image,
    cx: float,
    cy: float,
    scale: float = 1.0,
    angle_deg: float = 0.0,
    alpha: float = 1.0,
) -> None:
    if alpha <= 0.01 or scale <= 0.02:
        return
    nw = int(round(stamp.width * scale))
    nh = int(round(stamp.height * scale))
    if nw < 2 or nh < 2 or nw > W * 3 or nh > H * 3:
        return
    s = stamp.resize((nw, nh), BILINEAR)
    if abs(angle_deg) > 0.15:
        s = s.rotate(-angle_deg, resample=BILINEAR, expand=True)
    px = int(round(cx - s.width * 0.5))
    py = int(round(cy - s.height * 0.5))
    if px >= W or py >= H or px + s.width <= 0 or py + s.height <= 0:
        return
    mask = s.getchannel("A")
    if alpha < 0.99:
        k = clamp(alpha)
        mask = mask.point(lambda v: int(v * k))
    dst.paste(s, (px, py), mask)


# ---------------------------------------------------------------------------
# Procedural Texture Synthesis (Precomputed Once)
# ---------------------------------------------------------------------------
def smooth_noise(
    h: int, w: int, gh: int, gw: int, rng: np.random.Generator
) -> np.ndarray:
    grid = rng.random((gh, gw), dtype=np.float32)
    im = Image.fromarray((grid * 255.0).astype(np.uint8), mode="L")
    up = im.resize((w, h), BICUBIC)
    return np.asarray(up, dtype=np.float32) * (1.0 / 255.0)


def build_assets() -> dict:
    rng = np.random.default_rng(42)
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]  # (H, 1)
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]  # (1, W)

    # Multi-octave cold-press paper tooth (H, W) in roughly [0, 1]
    n_coarse = smooth_noise(H, W, 8, 14, rng)
    n_mid = smooth_noise(H, W, 32, 56, rng)
    n_fine = smooth_noise(H, W, 128, 224, rng)
    n_grain = rng.normal(0.5, 0.14, (H, W)).astype(np.float32)
    fiber_h = smooth_noise(H, W, 180, 26, rng)
    fiber_v = smooth_noise(H, W, 24, 220, rng)
    tooth = np.clip(
        0.24 * n_coarse
        + 0.22 * n_mid
        + 0.24 * n_fine
        + 0.14 * n_grain
        + 0.08 * fiber_h
        + 0.08 * fiber_v,
        0.0,
        1.0,
    )

    # Two subtle shifted tooth maps for quiet organic cold-press boil
    tooth_mod_a = (0.935 + 0.080 * tooth).astype(np.float32)
    tooth_mod_b = np.roll(np.roll(tooth_mod_a, 3, axis=0), 5, axis=1)

    # Interior sunlit sketchbook background (H, W, 3)
    cream_base = np.zeros((H, W, 3), dtype=np.float32)
    cream_base[:, :, 0] = 244.0
    cream_base[:, :, 1] = 235.0
    cream_base[:, :, 2] = 213.0
    mottle = (0.955 + 0.065 * n_coarse + 0.025 * (n_mid - 0.5)).astype(np.float32)
    horizon_glow = np.exp(-((yy - 0.36) ** 2) * 3.8).astype(np.float32)
    sun_diag = np.clip(1.0 - np.abs((xx * 0.72 + yy * 0.55) - 0.52) * 1.4, 0.0, 1.0)
    interior = cream_base * mottle[:, :, None]
    interior += np.array([10.0, 8.0, 4.0], dtype=np.float32) * (
        0.55 * horizon_glow + 0.45 * sun_diag
    )[:, :, None]
    # Delicate cotton flecks
    fleck_mask = (rng.random((H, W)) > 0.9965).astype(np.float32)
    interior = interior * (1.0 - 0.22 * fleck_mask[:, :, None]) + np.array(
        [156.0, 134.0, 102.0], dtype=np.float32
    ) * (0.22 * fleck_mask[:, :, None])
    interior_u8 = np.clip(interior, 0, 255).astype(np.uint8)
    interior_pil = Image.fromarray(interior_u8, mode="RGB")

    # Warm walnut studio desk texture (H, W, 3)
    wood_long = smooth_noise(H, W, 180, 10, rng)
    wood_ring = smooth_noise(H, W, 64, 18, rng)
    wood_var = smooth_noise(H, W, 10, 12, rng)
    rings = 0.5 + 0.5 * np.sin((yy * 28.0 + wood_ring * 5.2 + xx * 0.8) * math.pi)
    grain_w = (0.52 * wood_long + 0.26 * rings + 0.22 * wood_var).astype(np.float32)
    plank_seam = (
        np.exp(-((yy - 0.26) * 210.0) ** 2)
        + np.exp(-((yy - 0.54) * 210.0) ** 2)
        + np.exp(-((yy - 0.81) * 210.0) ** 2)
    ).astype(np.float32)
    desk = np.zeros((H, W, 3), dtype=np.float32)
    desk[:, :, 0] = 44.0 + 34.0 * grain_w
    desk[:, :, 1] = 32.0 + 25.0 * grain_w
    desk[:, :, 2] = 23.0 + 18.0 * grain_w
    desk *= (1.0 - 0.42 * np.clip(plank_seam, 0.0, 1.0))[:, :, None]
    # Diagonal warm afternoon window light across desk
    beam = (
        np.exp(-(((xx * 0.82 - yy * 0.58) + 0.05) * 3.1) ** 2)
        + 0.65 * np.exp(-(((xx * 0.82 - yy * 0.58) - 0.36) * 3.6) ** 2)
    ).astype(np.float32)
    desk += np.array([46.0, 34.0, 18.0], dtype=np.float32) * beam[:, :, None]
    desk_pil = Image.fromarray(np.clip(desk, 0, 255).astype(np.uint8), mode="RGB")

    # Soft poetic vignette mask (H, W)
    dx = (xx - 0.5) * 1.15
    dy = (yy - 0.5) * 1.05
    r2 = dx * dx + dy * dy
    vig = np.clip(1.0 - 0.46 * (r2 ** 1.35), 0.50, 1.0).astype(np.float32)

    # Precomputed tiny film-grain banks (4 deterministic frames cycled cleanly)
    grains = [
        rng.normal(0.0, 1.45, (H, W)).astype(np.float32) for _ in range(4)
    ]

    # Fonts & cached high-res RGBA text stamps
    f_title = load_font(SERIF_ITALIC_FONTS, 44)
    f_sub = load_font(SERIF_REG_FONTS, 20)
    f_note = load_font(SERIF_ITALIC_FONTS, 24)
    f_num = load_font(MONO_FONTS, 19)

    stamps = {
        "title": make_text_stamp("Between the Pages", f_title, (48, 42, 37)),
        "study": make_text_stamp("Study IV — Felis", f_note, (92, 86, 78)),
        "folio4": make_text_stamp("FOLIO  IV", f_sub, (112, 104, 92)),
        "folio14": make_text_stamp("FOLIO  XIV", f_sub, (108, 98, 86)),
        "traj": make_text_stamp("trajectory", f_note, (106, 114, 120)),
        "arc3": make_text_stamp("arc iii", f_note, (112, 104, 94)),
        "p04": make_text_stamp("04", f_num, (124, 114, 98)),
        "p06": make_text_stamp("06", f_num, (124, 114, 98)),
        "p08": make_text_stamp("08", f_num, (124, 114, 98)),
        "p10": make_text_stamp("10", f_num, (124, 114, 98)),
        "p12": make_text_stamp("12", f_num, (124, 114, 98)),
        "p14": make_text_stamp("14", f_num, (124, 114, 98)),
    }

    # Deterministic floating sunlit dust motes
    motes = []
    for _ in range(48):
        motes.append((
            float(rng.uniform(0.0, W)),
            float(rng.uniform(0.0, H)),
            float(rng.uniform(1.0, 2.8)),
            float(rng.uniform(0.0, math.tau)),
            float(rng.uniform(0.4, 1.3)),
            float(rng.uniform(12.0, 38.0)),
        ))

    return {
        "tooth_a": tooth_mod_a,
        "tooth_b": tooth_mod_b,
        "interior_pil": interior_pil,
        "desk_pil": desk_pil,
        "vig": vig,
        "grains": grains,
        "stamps": stamps,
        "motes": motes,
    }


# ---------------------------------------------------------------------------
# Spline & Calligraphic Vector Geometry
# ---------------------------------------------------------------------------
def catmull_rom(
    pts: list[tuple[float, float]], samples_per_seg: int = 8, closed: bool = False
) -> list[tuple[float, float]]:
    n = len(pts)
    if n <= 2:
        return [(float(p[0]), float(p[1])) for p in pts]
    out: list[tuple[float, float]] = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = pts[(i - 1) % n] if closed else pts[max(0, i - 1)]
        p1 = pts[i % n]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(n - 1, i + 2)]
        steps = samples_per_seg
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
        out.append((float(pts[-1][0]), float(pts[-1][1])))
    return out


def arc_points(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    a0: float,
    a1: float,
    n: int = 36,
    rot: float = 0.0,
) -> list[tuple[float, float]]:
    cr, sr = math.cos(rot), math.sin(rot)
    pts: list[tuple[float, float]] = []
    for i in range(n + 1):
        a = a0 + (a1 - a0) * (i / n)
        lx = rx * math.cos(a)
        ly = ry * math.sin(a)
        pts.append((cx + lx * cr - ly * sr, cy + lx * sr + ly * cr))
    return pts


def wobble_pts(
    pts: list[tuple[float, float]], amp: float, freq: float, seed: float
) -> list[tuple[float, float]]:
    n = len(pts)
    if n < 2 or amp <= 1e-4:
        return pts
    out: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        u = i / max(1, n - 1)
        wx = math.sin(u * freq * math.tau + seed * 1.73) * amp
        wy = math.cos(u * freq * 1.19 * math.tau + seed * 2.91) * amp
        out.append((x + wx, y + wy))
    return out


def slice_polyline(
    pts: list[tuple[float, float]], prog: float
) -> tuple[list[tuple[float, float]], tuple[float, float], float]:
    n = len(pts)
    if n == 0:
        return [], (0.0, 0.0), 0.0
    if n == 1:
        return [pts[0]], pts[0], 0.0
    p = clamp(prog)
    dx0 = pts[1][0] - pts[0][0]
    dy0 = pts[1][1] - pts[0][1]
    ang0 = math.atan2(dy0, dx0) if (dx0 * dx0 + dy0 * dy0) > 1e-9 else 0.0
    if p <= 0.0:
        return [], pts[0], ang0
    cum = [0.0]
    tot = 0.0
    for i in range(1, n):
        tot += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        cum.append(tot)
    if tot <= 1e-6:
        return [pts[0]], pts[0], ang0
    if p >= 1.0:
        dx = pts[-1][0] - pts[-2][0]
        dy = pts[-1][1] - pts[-2][1]
        return list(pts), pts[-1], math.atan2(dy, dx)
    target = p * tot
    out = [pts[0]]
    for i in range(1, n):
        if cum[i] < target:
            out.append(pts[i])
        else:
            seg = max(1e-6, cum[i] - cum[i - 1])
            f = (target - cum[i - 1]) / seg
            tx = lerp(pts[i - 1][0], pts[i][0], f)
            ty = lerp(pts[i - 1][1], pts[i][1], f)
            out.append((tx, ty))
            ang = math.atan2(pts[i][1] - pts[i - 1][1], pts[i][0] - pts[i - 1][0])
            return out, (tx, ty), ang
    return out, out[-1], ang0


def taper_widths(
    n: int,
    base_w: float,
    start_t: float = 0.20,
    end_t: float = 0.24,
    mid_boost: float = 1.25,
    seed: float = 0.0,
) -> list[float]:
    if n <= 0:
        return []
    if n == 1:
        return [max(0.4, base_w * 0.5)]
    ws: list[float] = []
    for i in range(n):
        u = i / (n - 1)
        s = smoothstep(0.0, max(0.01, start_t), u) if start_t > 0 else 1.0
        e = smoothstep(0.0, max(0.01, end_t), 1.0 - u) if end_t > 0 else 1.0
        swell = 1.0 + (mid_boost - 1.0) * math.sin(math.pi * u)
        organic = 1.0 + 0.10 * math.sin(u * 9.5 + seed * 3.1)
        w = base_w * max(0.14, s * e) * swell * organic
        ws.append(max(0.38, w))
    return ws


def draw_ribbon(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    widths: list[float],
    fill: tuple[int, int, int, int],
) -> None:
    if not pts or fill[3] <= 0:
        return
    # Deduplicate near-identical consecutive vertices
    clean_p = [pts[0]]
    clean_w = [widths[0]]
    for i in range(1, len(pts)):
        if math.hypot(pts[i][0] - clean_p[-1][0], pts[i][1] - clean_p[-1][1]) > 0.28:
            clean_p.append(pts[i])
            clean_w.append(widths[min(i, len(widths) - 1)])
    m = len(clean_p)
    if m == 1:
        r = max(0.5, clean_w[0] * 0.5)
        safe_ellipse(draw, clean_p[0][0], clean_p[0][1], r, r, fill=fill)
        return
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for i in range(m):
        if i == 0:
            tx = clean_p[1][0] - clean_p[0][0]
            ty = clean_p[1][1] - clean_p[0][1]
        elif i == m - 1:
            tx = clean_p[-1][0] - clean_p[-2][0]
            ty = clean_p[-1][1] - clean_p[-2][1]
        else:
            t1x = clean_p[i][0] - clean_p[i - 1][0]
            t1y = clean_p[i][1] - clean_p[i - 1][1]
            l1 = math.hypot(t1x, t1y) or 1.0
            t2x = clean_p[i + 1][0] - clean_p[i][0]
            t2y = clean_p[i + 1][1] - clean_p[i][1]
            l2 = math.hypot(t2x, t2y) or 1.0
            tx = t1x / l1 + t2x / l2
            ty = t1y / l2 + t2y / l2  # harmless approx if degenerate; refine below
            tx = t1x / l1 + t2x / l2
            ty = t1y / l1 + t2y / l2
            if math.hypot(tx, ty) < 1e-4:
                tx, ty = t2x / l2, t2y / l2
        ln = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / ln, tx / ln
        hw = clean_w[i] * 0.5
        px, py = clean_p[i]
        left.append((float(px + nx * hw), float(py + ny * hw)))
        right.append((float(px - nx * hw), float(py - ny * hw)))
    poly = left + right[::-1]
    if len(poly) >= 3:
        draw.polygon(poly, fill=fill)


def draw_graphite_stroke(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    width: float,
    col: tuple[int, int, int],
    alpha: float,
    prog: float = 1.0,
    seed: float = 0.0,
    passes: int = 2,
) -> tuple[tuple[float, float], float] | None:
    if prog <= 0.002 or alpha <= 0.008 or len(pts) < 2:
        return None
    sub, tip, ang = slice_polyline(pts, prog)
    if len(sub) < 2:
        return tip, ang
    base_w = max(0.7, width)
    for k in range(passes):
        amp = (0.45 + 0.55 * k) * max(0.7, base_w * 0.42)
        p_sub = wobble_pts(sub, amp, 2.3 + k * 1.4, seed + k * 5.7)
        a_k = alpha * (0.72 if k == 0 else 0.34)
        ws = taper_widths(
            len(p_sub),
            base_w * (1.0 if k == 0 else 0.72),
            start_t=0.12,
            end_t=0.14,
            mid_boost=1.08,
            seed=seed + k * 3.1,
        )
        draw_ribbon(draw, p_sub, ws, rgba(col, a_k))
    return tip, ang


def draw_ink_stroke(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    width: float,
    col: tuple[int, int, int],
    alpha: float,
    prog: float = 1.0,
    seed: float = 0.0,
    start_t: float = 0.16,
    end_t: float = 0.22,
    mid_boost: float = 1.28,
) -> tuple[tuple[float, float], float] | None:
    if prog <= 0.002 or alpha <= 0.008 or len(pts) < 2:
        return None
    sub, tip, ang = slice_polyline(pts, prog)
    if len(sub) < 2:
        return tip, ang
    ws = taper_widths(
        len(sub),
        max(0.8, width),
        start_t=start_t,
        end_t=end_t * (0.55 + 0.45 * clamp(prog)),
        mid_boost=mid_boost,
        seed=seed,
    )
    draw_ribbon(draw, sub, ws, rgba(col, alpha))
    return tip, ang


# ---------------------------------------------------------------------------
# 2.5D Perspective Camera for Open Spiral Sketchbook
# ---------------------------------------------------------------------------
def project_pt(
    wx: float, wy: float, cam: tuple[float, float, float, float, float]
) -> tuple[float, float]:
    cx, cy, zoom, rot_deg, pitch = cam
    dx = wx - cx
    dy = wy - cy
    rad = math.radians(rot_deg)
    cr, sr = math.cos(rad), math.sin(rad)
    rx = dx * cr - dy * sr
    ry = dx * sr + dy * cr
    z = max(0.20, 1.0 - pitch * (ry / 640.0))
    return (W * 0.5 + (rx * zoom) / z, H * 0.5 + (ry * zoom) / z)


def project_pts(
    pts: list[tuple[float, float]], cam: tuple[float, float, float, float, float]
) -> list[tuple[float, float]]:
    cx, cy, zoom, rot_deg, pitch = cam
    rad = math.radians(rot_deg)
    cr, sr = math.cos(rad), math.sin(rad)
    hw, hh = W * 0.5, H * 0.5
    out: list[tuple[float, float]] = []
    for wx, wy in pts:
        dx = wx - cx
        dy = wy - cy
        rx = dx * cr - dy * sr
        ry = dx * sr + dy * cr
        z = 1.0 - pitch * (ry / 640.0)
        if z < 0.20:
            z = 0.20
        inv = zoom / z
        out.append((hw + rx * inv, hh + ry * inv))
    return out


# ---------------------------------------------------------------------------
# Artist Tools: Wooden Graphite Pencil & Gold-Collared Fountain Pen
# ---------------------------------------------------------------------------
def draw_pencil_tool(
    draw: ImageDraw.ImageDraw,
    tip: tuple[float, float],
    tilt_rad: float,
    lift: float,
    scale: float,
    alpha: float = 1.0,
) -> None:
    if alpha <= 0.02:
        return
    tx, ty = tip
    dx, dy = math.cos(tilt_rad), math.sin(tilt_rad)
    nx, ny = -dy, dx
    s = scale

    def pt(along: float, across: float, ox: float = 0.0, oy: float = 0.0) -> tuple[float, float]:
        return (
            float(tx + ox + (dx * along + nx * across) * s),
            float(ty + oy + (dy * along + ny * across) * s),
        )

    # Soft elongated studio drop shadow shifting away with lift height
    sh_x = (5.0 + lift * 42.0) * s
    sh_y = (6.0 + lift * 30.0) * s
    sh_a = alpha * lerp(0.26, 0.08, clamp(lift))
    sh_poly = [
        pt(0, 0, sh_x * 0.35, sh_y * 0.35),
        pt(46, -8.5, sh_x, sh_y),
        pt(330, -10.0, sh_x * 1.45, sh_y * 1.45),
        pt(330, 10.0, sh_x * 1.45, sh_y * 1.45),
        pt(46, 8.5, sh_x, sh_y),
    ]
    draw.polygon(sh_poly, fill=rgba((36, 28, 20), sh_a))

    # Lift visual offset
    lx, ly = lift * 14.0 * s, -lift * 22.0 * s
    # Sharpened pale basswood cone
    draw.polygon(
        [pt(0, 0, lx, ly), pt(48, -8.8, lx, ly), pt(48, 8.8, lx, ly)],
        fill=rgba((224, 194, 152), alpha),
    )
    draw.polygon(
        [pt(0, 0, lx, ly), pt(48, 2.8, lx, ly), pt(48, 8.8, lx, ly)],
        fill=rgba((186, 154, 114), alpha),
    )
    # Dark graphite lead tip
    draw.polygon(
        [pt(0, 0, lx, ly), pt(15.5, -2.9, lx, ly), pt(15.5, 2.9, lx, ly)],
        fill=rgba((52, 49, 46), alpha),
    )
    # Three-faceted hexagonal warm cedar shaft
    facets = [
        (-8.8, -3.1, (226, 174, 92)),
        (-3.1, 3.1, (198, 140, 62)),
        (3.1, 8.8, (152, 100, 38)),
    ]
    for a0, a1, col in facets:
        draw.polygon(
            [
                pt(46, a0, lx, ly),
                pt(290, a0, lx, ly),
                pt(290, a1, lx, ly),
                pt(46, a1, lx, ly),
            ],
            fill=rgba(col, alpha),
        )
    # Brass ferrule + dusty-rose eraser
    draw.polygon(
        [
            pt(290, -9.0, lx, ly),
            pt(318, -9.0, lx, ly),
            pt(318, 9.0, lx, ly),
            pt(290, 9.0, lx, ly),
        ],
        fill=rgba((198, 166, 94), alpha),
    )
    draw.polygon(
        [
            pt(318, -8.6, lx, ly),
            pt(342, -7.8, lx, ly),
            pt(342, 7.8, lx, ly),
            pt(318, 8.6, lx, ly),
        ],
        fill=rgba((198, 128, 120), alpha),
    )


def draw_pen_tool(
    draw: ImageDraw.ImageDraw,
    tip: tuple[float, float],
    tilt_rad: float,
    lift: float,
    scale: float,
    alpha: float = 1.0,
) -> None:
    if alpha <= 0.02:
        return
    tx, ty = tip
    dx, dy = math.cos(tilt_rad), math.sin(tilt_rad)
    nx, ny = -dy, dx
    s = scale

    def pt(along: float, across: float, ox: float = 0.0, oy: float = 0.0) -> tuple[float, float]:
        return (
            float(tx + ox + (dx * along + nx * across) * s),
            float(ty + oy + (dy * along + ny * across) * s),
        )

    sh_x = (6.0 + lift * 42.0) * s
    sh_y = (7.0 + lift * 30.0) * s
    sh_a = alpha * lerp(0.28, 0.08, clamp(lift))
    draw.polygon(
        [
            pt(0, 0, sh_x * 0.3, sh_y * 0.3),
            pt(42, -9.0, sh_x, sh_y),
            pt(340, -11.0, sh_x * 1.4, sh_y * 1.4),
            pt(340, 11.0, sh_x * 1.4, sh_y * 1.4),
            pt(42, 9.0, sh_x, sh_y),
        ],
        fill=rgba((30, 24, 18), sh_a),
    )

    lx, ly = lift * 14.0 * s, -lift * 22.0 * s
    # Steel-gold split nib
    nib_poly = [
        pt(0, 0, lx, ly),
        pt(22, -6.4, lx, ly),
        pt(42, -5.0, lx, ly),
        pt(42, 5.0, lx, ly),
        pt(22, 6.4, lx, ly),
    ]
    draw.polygon(nib_poly, fill=rgba((206, 186, 134), alpha))
    draw.polygon(
        [pt(0, 0, lx, ly), pt(22, 1.5, lx, ly), pt(42, 5.0, lx, ly), pt(22, 6.4, lx, ly)],
        fill=rgba((148, 130, 86), alpha),
    )
    # Wet ink tip & slit line + breather hole
    draw.line([pt(0, 0, lx, ly), pt(24, 0, lx, ly)], fill=rgba(COL_SUMI, alpha), width=max(1, int(round(1.4 * s))))
    bx, by = pt(25, 0, lx, ly)
    safe_ellipse(draw, bx, by, 1.8 * s, 1.8 * s, fill=rgba(COL_SUMI, alpha))
    # Gold collar ring
    draw.polygon(
        [
            pt(41, -7.4, lx, ly),
            pt(56, -8.4, lx, ly),
            pt(56, 8.4, lx, ly),
            pt(41, 7.4, lx, ly),
        ],
        fill=rgba((218, 178, 92), alpha),
    )
    # Tapered glossy ebony lacquer barrel
    draw.polygon(
        [
            pt(56, -8.6, lx, ly),
            pt(150, -11.2, lx, ly),
            pt(345, -7.2, lx, ly),
            pt(345, 7.2, lx, ly),
            pt(150, 11.2, lx, ly),
            pt(56, 8.6, lx, ly),
        ],
        fill=rgba((30, 27, 25), alpha),
    )
    # Crisp ivory specular highlight streak along barrel
    draw.polygon(
        [
            pt(60, -5.8, lx, ly),
            pt(155, -7.6, lx, ly),
            pt(335, -4.6, lx, ly),
            pt(335, -2.5, lx, ly),
            pt(155, -4.6, lx, ly),
            pt(60, -3.5, lx, ly),
        ],
        fill=rgba((146, 138, 128), alpha * 0.55),
    )


# ---------------------------------------------------------------------------
# Hero Seated Cat (Drafting -> Inking -> Awakening -> Crouch -> Settle)
# ---------------------------------------------------------------------------
def build_seated_cat(
    origin: tuple[float, float],
    scale: float,
    crouch: float = 0.0,
    ear_twitch: float = 0.0,
    tail_phase: float = 0.0,
    head_look: float = 0.0,
) -> dict:
    """
    Build world-space spline data for the seated cat facing 3/4 right.
    crouch in [0, 1]: drops head & chest into predatory coiled launch.
    head_look in [-1, 0]: gently glances back toward center/left on landing.
    """
    ox, oy = origin
    c = clamp(crouch)
    sw = math.sin(tail_phase)
    sw2 = math.cos(tail_phase * 0.7)
    et = ear_twitch

    # Head center shifts forward & down during crouch
    hx = lerp(0.25, 0.56, c)
    hy = lerp(-1.24, -0.68, c)
    hl = head_look * 0.14  # gentle feature shift across face sphere

    def Wp(lx: float, ly: float) -> tuple[float, float]:
        return (ox + lx * scale, oy + ly * scale)

    def Wl(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(ox + x * scale, oy + y * scale) for x, y in pts]

    # 1. Pale blue-grey & 2H construction geometry (always built at crouch=0 blueprint!)
    guide_strokes = [
        (Wl([(-0.88, 0.03), (0.68, 0.03)]), 1.1, COL_BLUE_GUIDE),  # ground baseline
        (
            Wl(catmull_rom([(-0.62, -0.06), (-0.56, -0.46), (-0.24, -0.82), (0.06, -1.04), (0.25, -1.24)], 8)),
            1.2,
            COL_BLUE_GUIDE,
        ),  # action spine S-curve
        (Wl(arc_points(-0.33, -0.34, 0.36, 0.35, -0.2, math.tau + 0.35, 36)), 1.1, COL_BLUE_GUIDE),  # haunch
        (Wl(arc_points(0.06, -0.71, 0.29, 0.34, 0.3, math.tau + 0.65, 34, -0.28)), 1.0, COL_BLUE_GUIDE),  # ribcage
        (Wl(arc_points(0.25, -1.24, 0.28, 0.26, -0.4, math.tau + 0.35, 34)), 1.15, COL_BLUE_GUIDE),  # head circle
        (Wl([(-0.06, -1.23), (0.60, -1.25)]), 0.85, COL_BLUE_GUIDE),  # eye axis
        (Wl([(0.34, -1.58), (0.36, -0.92)]), 0.85, COL_BLUE_GUIDE),  # vertical face axis
        (Wl([(0.00, -1.36), (0.03, -1.82), (0.16, -1.46)]), 0.9, COL_GRAPHITE),  # near ear triangle
        (Wl([(0.35, -1.47), (0.53, -1.81), (0.50, -1.40)]), 0.9, COL_GRAPHITE),  # far ear triangle
        (
            Wl(catmull_rom([(-0.66, -0.10), (-0.98, -0.11), (-1.15, -0.34), (-1.12, -0.66), (-0.92, -0.81), (-0.86, -0.60)], 7)),
            0.9,
            COL_BLUE_GUIDE,
        ),  # tail flow guide
        # Subtle draftsman tick marks
        (Wl([(-0.74, -1.78), (-0.64, -1.78)]), 0.85, COL_GRAPHITE),
        (Wl([(-0.69, -1.83), (-0.69, 0.08)]), 0.65, COL_BLUE_GUIDE),
        (Wl([(-0.74, 0.03), (-0.64, 0.03)]), 0.85, COL_GRAPHITE),
    ]

    # Dynamic key splines (smoothly morphed by crouch, ear_twitch, tail_phase, head_look)
    e1_tip = (hx - 0.22 - 0.06 * et - 0.08 * c, hy - 0.54 + 0.08 * et + 0.08 * c)
    e2_tip = (hx + 0.26 + 0.03 * et - 0.04 * c, hy - 0.52 + 0.04 * et + 0.08 * c)

    near_ear = catmull_rom(
        [(hx - 0.24, hy - 0.12), (hx - 0.27, hy - 0.33), e1_tip, (hx - 0.12, hy - 0.37), (hx - 0.09, hy - 0.22)],
        7,
    )
    crown = catmull_rom([(hx - 0.10, hy - 0.22), (hx + 0.02, hy - 0.27), (hx + 0.13, hy - 0.23)], 6)
    far_ear = catmull_rom(
        [(hx + 0.12, hy - 0.23), (hx + 0.20, hy - 0.40), e2_tip, (hx + 0.28, hy - 0.34), (hx + 0.24, hy - 0.17)],
        7,
    )
    right_cheek = catmull_rom(
        [
            (hx + 0.24, hy - 0.17),
            (hx + 0.30, hy - 0.05),
            (hx + 0.31 + hl * 0.25, hy + 0.07),
            (hx + 0.24, hy + 0.20),
            (hx + 0.10, hy + 0.26),
        ],
        7,
    )
    left_cheek = catmull_rom(
        [
            (hx - 0.24, hy - 0.12),
            (hx - 0.29, hy + 0.02),
            (hx - 0.25, hy + 0.14),
            (hx - 0.17, hy + 0.21),
            (hx - 0.06, hy + 0.26),
        ],
        7,
    )
    back_curve = catmull_rom(
        [
            (hx - 0.22, hy + 0.06),
            (lerp(-0.14, 0.12, c), lerp(-1.01, -0.58, c)),
            (lerp(-0.35, -0.18, c), lerp(-0.80, -0.52, c)),
            (lerp(-0.56, -0.48, c), lerp(-0.57, -0.48, c)),
            (lerp(-0.69, -0.66, c), lerp(-0.32, -0.30, c)),
            (lerp(-0.67, -0.62, c), lerp(-0.09, -0.07, c)),
            (lerp(-0.50, -0.46, c), 0.02),
            (lerp(-0.28, -0.25, c), 0.02),
        ],
        8,
    )
    chest_curve = catmull_rom(
        [
            (hx + 0.10, hy + 0.26),
            (lerp(0.34, 0.52, c), lerp(-0.85, -0.38, c)),
            (lerp(0.42, 0.50, c), lerp(-0.66, -0.26, c)),
            (lerp(0.37, 0.42, c), lerp(-0.46, -0.20, c)),
            (lerp(0.31, 0.36, c), lerp(-0.34, -0.18, c)),
        ],
        7,
    )
    far_leg = catmull_rom(
        [
            (lerp(0.32, 0.38, c), lerp(-0.42, -0.24, c)),
            (lerp(0.36, 0.45, c), lerp(-0.22, -0.11, c)),
            (lerp(0.37, 0.47, c), -0.04),
            (lerp(0.45, 0.56, c), -0.01),
            (lerp(0.48, 0.59, c), 0.02),
            (lerp(0.33, 0.43, c), 0.02),
            (lerp(0.28, 0.36, c), -0.05),
            (lerp(0.27, 0.31, c), lerp(-0.26, -0.17, c)),
        ],
        6,
    )
    near_leg = catmull_rom(
        [
            (lerp(0.11, 0.20, c), lerp(-0.50, -0.28, c)),
            (lerp(0.16, 0.25, c), lerp(-0.26, -0.14, c)),
            (lerp(0.18, 0.28, c), -0.04),
            (lerp(0.26, 0.37, c), 0.00),
            (lerp(0.30, 0.40, c), 0.03),
            (lerp(0.13, 0.22, c), 0.03),
            (lerp(0.08, 0.16, c), -0.04),
            (lerp(0.05, 0.10, c), lerp(-0.27, -0.16, c)),
            (lerp(0.03, 0.08, c), lerp(-0.48, -0.26, c)),
        ],
        6,
    )
    thigh_fold = catmull_rom(
        [
            (lerp(-0.11, -0.14, c), lerp(-0.46, -0.35, c)),
            (lerp(-0.28, -0.32, c), lerp(-0.42, -0.32, c)),
            (lerp(-0.39, -0.44, c), lerp(-0.28, -0.22, c)),
            (lerp(-0.37, -0.42, c), -0.10),
            (lerp(-0.22, -0.28, c), -0.01),
            (lerp(-0.04, -0.08, c), 0.02),
            (lerp(0.07, 0.06, c), 0.02),
        ],
        6,
    )
    tail_curve = catmull_rom(
        [
            (lerp(-0.65, -0.62, c), lerp(-0.11, -0.18, c)),
            (lerp(-0.92, -0.95, c), lerp(-0.09, -0.22 + 0.05 * sw, c)),
            (lerp(-1.12, -1.24, c), lerp(-0.27 + 0.03 * sw, -0.14 - 0.06 * sw, c)),
            (lerp(-1.14 + 0.04 * sw, -1.46, c), lerp(-0.58 + 0.04 * sw2, -0.24 + 0.08 * sw, c)),
            (lerp(-0.97 + 0.07 * sw, -1.62, c), lerp(-0.79 + 0.05 * sw, -0.34 - 0.06 * sw2, c)),
            (lerp(-0.85 + 0.09 * sw, -1.68, c), lerp(-0.68 + 0.06 * sw2, -0.24 + 0.05 * sw, c)),
        ],
        8,
    )
    inner_ear_l = catmull_rom(
        [(hx - 0.21, hy - 0.16), (hx - 0.23, hy - 0.34), (e1_tip[0] + 0.01, e1_tip[1] + 0.10), (hx - 0.13, hy - 0.24)],
        4,
    )
    inner_ear_r = catmull_rom(
        [(hx + 0.16, hy - 0.22), (e2_tip[0] - 0.02, e2_tip[1] + 0.11), (hx + 0.24, hy - 0.21)],
        4,
    )

    # Facial features (in cat-local coordinates)
    eye_l = (hx - 0.04 + hl, hy + 0.00)
    eye_r = (hx + 0.18 + hl * 0.85, hy + 0.00)
    nose_c = (hx + 0.10 + hl * 1.05, hy + 0.11)

    mouth_l = catmull_rom([(nose_c[0], nose_c[1] + 0.02), (nose_c[0] - 0.03, nose_c[1] + 0.06), (nose_c[0] - 0.08, nose_c[1] + 0.04)], 4)
    mouth_r = catmull_rom([(nose_c[0], nose_c[1] + 0.02), (nose_c[0] + 0.03, nose_c[1] + 0.06), (nose_c[0] + 0.07, nose_c[1] + 0.04)], 4)

    whiskers = [
        catmull_rom([(hx - 0.07 + hl, hy + 0.11), (hx - 0.28 + hl, hy + 0.07), (hx - 0.48 + hl, hy + 0.09)], 5),
        catmull_rom([(hx - 0.08 + hl, hy + 0.14), (hx - 0.30 + hl, hy + 0.14), (hx - 0.50 + hl, hy + 0.19)], 5),
        catmull_rom([(hx - 0.06 + hl, hy + 0.17), (hx - 0.25 + hl, hy + 0.21), (hx - 0.42 + hl, hy + 0.27)], 5),
        catmull_rom([(hx + 0.24 + hl * 0.7, hy + 0.11), (hx + 0.42, hy + 0.06), (hx + 0.59, hy + 0.08)], 5),
        catmull_rom([(hx + 0.24 + hl * 0.7, hy + 0.14), (hx + 0.43, hy + 0.13), (hx + 0.61, hy + 0.17)], 5),
        catmull_rom([(hx + 0.22 + hl * 0.7, hy + 0.17), (hx + 0.39, hy + 0.20), (hx + 0.53, hy + 0.26)], 5),
    ]

    # Diagonal graphite cross-hatching shadows (for Act I static pose)
    hatch_strokes: list[tuple[list[tuple[float, float]], float]] = []
    # Haunch shadow hatches
    for i in range(9):
        u = i / 8.0
        x0 = lerp(-0.63, -0.36, u)
        y0 = lerp(-0.22, -0.02, u)
        ln = lerp(0.14, 0.22, math.sin(u * math.pi))
        hatch_strokes.append((Wl([(x0, y0), (x0 + ln * 0.72, y0 - ln * 0.78)]), 0.95))
    # Back/neck curve shadow
    for i in range(6):
        u = i / 5.0
        x0 = lerp(-0.46, -0.14, u)
        y0 = lerp(-0.62, -0.94, u)
        hatch_strokes.append((Wl([(x0, y0), (x0 + 0.11, y0 + 0.09)]), 0.85))
    # Under-chin & chest shadow
    for i in range(6):
        u = i / 5.0
        x0 = lerp(0.08, 0.32, u)
        y0 = lerp(-0.92, -0.84, u)
        hatch_strokes.append((Wl([(x0, y0), (x0 - 0.07, y0 + 0.11)]), 0.85))
    # Ground contact shadow beneath paws & haunch
    for i in range(11):
        u = i / 10.0
        x0 = lerp(-0.64, 0.48, u)
        y0 = 0.045 + 0.015 * math.sin(u * 5.0)
        hatch_strokes.append((Wl([(x0 - 0.06, y0 + 0.03), (x0 + 0.08, y0 - 0.015)]), 1.1))

    # Closed tuxedo sumi-black body wash silhouette & delicate cream accents
    body_sil = Wl(
        near_ear
        + crown[1:]
        + far_ear[1:]
        + right_cheek[1:]
        + chest_curve[1:]
        + far_leg[1:6]
        + near_leg[3:7]
        + thigh_fold[::-1][1:3]
        + back_curve[::-1][1:]
    )
    head_sil = Wl(near_ear + crown[1:] + far_ear[1:] + right_cheek[1:] + left_cheek[::-1][1:])
    chest_bib = Wl(
        catmull_rom(
            [
                (hx + 0.02, hy + 0.24),
                (hx + 0.14, hy + 0.25),
                (lerp(0.39, 0.48, c), lerp(-0.68, -0.28, c)),
                (lerp(0.30, 0.35, c), lerp(-0.42, -0.20, c)),
                (lerp(0.15, 0.22, c), lerp(-0.49, -0.26, c)),
                (lerp(0.14, 0.26, c), lerp(-0.78, -0.40, c)),
            ],
            6,
            closed=True,
        )
    )
    muzzle_cream = Wl(
        catmull_rom(
            [
                (nose_c[0] - 0.10, nose_c[1] + 0.03),
                (nose_c[0], nose_c[1] - 0.01),
                (nose_c[0] + 0.10, nose_c[1] + 0.03),
                (nose_c[0] + 0.07, nose_c[1] + 0.13),
                (nose_c[0] - 0.05, nose_c[1] + 0.13),
            ],
            5,
            closed=True,
        )
    )
    dorsal_rim = Wl(
        catmull_rom(
            [
                (lerp(-0.16, 0.06, c), lerp(-0.94, -0.55, c)),
                (lerp(-0.36, -0.20, c), lerp(-0.74, -0.49, c)),
                (lerp(-0.55, -0.46, c), lerp(-0.52, -0.44, c)),
                (lerp(-0.63, -0.59, c), lerp(-0.28, -0.28, c)),
            ],
            7,
        )
    )

    paw_near = Wp(lerp(0.20, 0.30, c), 0.005)
    paw_far = Wp(lerp(0.39, 0.49, c), 0.002)
    paw_hind = Wp(lerp(-0.12, -0.16, c), 0.005)

    pencil_strokes = [
        (Wl(near_ear), 2.1, 1.0),
        (Wl(crown), 1.9, 2.0),
        (Wl(far_ear), 2.0, 3.0),
        (Wl(right_cheek), 2.0, 4.0),
        (Wl(left_cheek), 1.9, 5.0),
        (Wl(back_curve), 2.4, 6.0),
        (Wl(chest_curve), 2.0, 7.0),
        (Wl(near_leg), 2.0, 8.0),
        (Wl(far_leg), 1.9, 9.0),
        (Wl(thigh_fold), 2.1, 10.0),
        (Wl(tail_curve), 2.4, 11.0),
        (Wl(inner_ear_l), 1.3, 12.0),
        (Wl(inner_ear_r), 1.2, 13.0),
        (Wl(arc_points(eye_l[0], eye_l[1], 0.068, 0.048, 0, math.tau, 18, -0.12)), 1.4, 14.0),
        (Wl(arc_points(eye_r[0], eye_r[1], 0.056, 0.045, 0, math.tau, 18, 0.10)), 1.4, 15.0),
        (Wl(mouth_l), 1.2, 16.0),
        (Wl(mouth_r), 1.2, 17.0),
    ] + [(Wl(w), 1.0, 20.0 + i) for i, w in enumerate(whiskers)]

    ink_strokes = [
        (Wl(near_ear), 4.8, 1.0, 0.14, 0.18, 1.35),
        (Wl(crown), 4.2, 2.0, 0.18, 0.18, 1.20),
        (Wl(far_ear), 4.5, 3.0, 0.14, 0.20, 1.30),
        (Wl(right_cheek), 4.4, 4.0, 0.15, 0.22, 1.28),
        (Wl(left_cheek), 4.0, 5.0, 0.15, 0.25, 1.25),
        (Wl(back_curve), 6.4, 6.0, 0.12, 0.18, 1.38),
        (Wl(chest_curve), 4.5, 7.0, 0.16, 0.22, 1.25),
        (Wl(near_leg), 4.6, 8.0, 0.14, 0.18, 1.22),
        (Wl(far_leg), 4.2, 9.0, 0.14, 0.18, 1.20),
        (Wl(thigh_fold), 4.8, 10.0, 0.18, 0.28, 1.30),
        (Wl(tail_curve), 11.8, 11.0, 0.08, 0.30, 1.15),
    ]

    return {
        "guide_strokes": guide_strokes,
        "pencil_strokes": pencil_strokes,
        "hatch_strokes": hatch_strokes,
        "ink_strokes": ink_strokes,
        "body_sil": body_sil,
        "head_sil": head_sil,
        "tail_curve": Wl(tail_curve),
        "chest_bib": chest_bib,
        "muzzle_cream": muzzle_cream,
        "dorsal_rim": dorsal_rim,
        "inner_ear_l": Wl(inner_ear_l),
        "inner_ear_r": Wl(inner_ear_r),
        "paw_near": paw_near,
        "paw_far": paw_far,
        "paw_hind": paw_hind,
        "eye_l": Wp(*eye_l),
        "eye_r": Wp(*eye_r),
        "nose_c": Wp(*nose_c),
        "mouth_l": Wl(mouth_l),
        "mouth_r": Wl(mouth_r),
        "whiskers": [Wl(w) for w in whiskers],
        "scale": scale,
    }


def draw_seated_cat_eyes_face(
    draw: ImageDraw.ImageDraw,
    data: dict,
    cam: tuple[float, float, float, float, float],
    ink_alpha: float,
    blink: float,
    eye_glow: float,
    whisker_prog: float,
    wash_alpha: float,
) -> tuple[tuple[float, float], float] | None:
    if ink_alpha <= 0.01:
        return None
    zoom = cam[2]
    sc = data["scale"] * zoom
    open_f = max(0.08, 1.0 - clamp(blink))

    for idx, key in enumerate(("eye_l", "eye_r")):
        ex, ey = project_pt(*data[key], cam)
        rx = (0.068 if idx == 0 else 0.056) * sc
        ry = (0.048 if idx == 0 else 0.045) * sc * open_f
        tilt = -0.11 if idx == 0 else 0.09
        if open_f > 0.16:
            iris_col = rgb_mix((242, 234, 214), COL_AMBER, clamp(eye_glow))
            eye_poly = arc_points(ex, ey, rx, ry, 0, math.tau, 18, tilt)
            draw.polygon(eye_poly, fill=rgba(iris_col, ink_alpha))
            if eye_glow > 0.05:
                # Warm inner amber gleam
                inner_poly = arc_points(ex, ey + ry * 0.12, rx * 0.72, ry * 0.62, 0, math.tau, 14, tilt)
                draw.polygon(inner_poly, fill=rgba(COL_AMBER_GLOW, ink_alpha * eye_glow * 0.68))
            # Crisp dark vertical feline slit pupil
            prx = rx * lerp(0.32, 0.24, eye_glow)
            pry = ry * 0.84
            safe_ellipse(draw, ex + rx * 0.06, ey, prx, pry, fill=rgba(COL_SUMI, ink_alpha))
            # Luminous white specular catchlight
            cr = max(1.2, rx * 0.20)
            safe_ellipse(
                draw,
                ex - rx * 0.22,
                ey - ry * 0.28,
                cr,
                cr,
                fill=rgba(COL_CREAM_BRIGHT, ink_alpha * (0.65 + 0.35 * eye_glow)),
            )
            # Crisp upper eyeliner lash curve
            lash = arc_points(ex, ey, rx * 1.06, ry * 1.04, math.pi + 0.15, math.tau - 0.15, 12, tilt)
            draw_ribbon(
                draw,
                lash,
                taper_widths(len(lash), max(1.2, 2.8 * zoom), 0.2, 0.2, 1.3),
                rgba(COL_SUMI, ink_alpha),
            )
        else:
            # Peaceful closed curved eyelid smile
            lid = arc_points(ex, ey + 0.01 * sc, rx * 1.02, 0.024 * sc, 0.2, math.pi - 0.2, 12, tilt)
            draw_ribbon(
                draw,
                lid,
                taper_widths(len(lid), max(1.3, 2.7 * zoom), 0.2, 0.2, 1.25),
                rgba(COL_CREAM_BRIGHT if wash_alpha > 0.5 else COL_SUMI, ink_alpha * 0.92),
            )

    # Tiny rounded nose triangle + delicate mouth
    nx, ny = project_pt(*data["nose_c"], cam)
    nr = max(1.5, 0.032 * sc)
    nose_poly = [(nx - nr, ny - nr * 0.55), (nx + nr, ny - nr * 0.55), (nx, ny + nr * 0.72)]
    draw.polygon(nose_poly, fill=rgba((186, 112, 104) if wash_alpha > 0.5 else COL_SUMI, ink_alpha))
    for mp in (data["mouth_l"], data["mouth_r"]):
        sp = project_pts(mp, cam)
        draw_ink_stroke(draw, sp, 1.6 * zoom, COL_SUMI, ink_alpha * 0.9, 1.0)

    # Expressive tapered whiskers (drawn progressively during inking)
    tip_info = None
    if whisker_prog > 0.001:
        nw = len(data["whiskers"])
        for i, wp in enumerate(data["whiskers"]):
            p_i = clamp(whisker_prog * nw - i)
            if p_i <= 0.002:
                continue
            sp = project_pts(wp, cam)
            w_col = COL_SUMI
            # Subtle pale base glow where whiskers cross the dark cheek
            if wash_alpha > 0.45:
                sub_base, _, _ = slice_polyline(sp, min(p_i, 0.36))
                if len(sub_base) >= 2:
                    draw_ribbon(
                        draw,
                        sub_base,
                        taper_widths(len(sub_base), 1.9 * zoom, 0.1, 0.5, 1.0),
                        rgba(COL_CREAM_BRIGHT, ink_alpha * wash_alpha * 0.75),
                    )
            ti = draw_ink_stroke(draw, sp, 1.75 * zoom, w_col, ink_alpha * 0.88, p_i, seed=30 + i, start_t=0.05, end_t=0.72, mid_boost=1.0)
            if 0.0 < p_i < 1.0:
                tip_info = ti
    return tip_info


def draw_ink_splatters(
    draw: ImageDraw.ImageDraw,
    origin_screen: tuple[float, float],
    age: float,
    scale: float,
    seed: int,
    count: int = 6,
    dir_rad: float = 0.0,
) -> None:
    if age < 0.0 or age > 1.2:
        return
    fade = 1.0 - smoothstep(0.65, 1.2, age)
    ox, oy = origin_screen
    for i in range(count):
        ang = dir_rad + math.sin(seed * 3.7 + i * 2.41) * 1.15
        spd = (22.0 + ((seed * 17 + i * 31) % 44)) * scale
        dist = spd * ease_out_cubic(min(1.0, age * 3.2))
        px = ox + math.cos(ang) * dist
        py = oy + math.sin(ang) * dist + 14.0 * scale * (age * age)
        r = (0.9 + ((seed + i * 7) % 10) * 0.17) * scale
        safe_ellipse(draw, px, py, r, r * 0.85, fill=rgba(COL_SUMI, 0.78 * fade))


# ---------------------------------------------------------------------------
# Articulated Biomechanical Leaping / Running Cat (Acts III, IV, V)
# ---------------------------------------------------------------------------
def draw_leaping_cat(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float,
    phase: float,
    pitch: float,
    stretch: float = 1.0,
    speed: float = 1.0,
    tail_t: float = 0.0,
    alpha: float = 1.0,
    eye_glow: float = 1.0,
) -> None:
    """
    Fluid articulated tuxedo sumi-ink feline in dynamic gallop/leap cycle.
    phase in [0, 1): 0.0 = takeoff extension, 0.25 = soaring full stretch,
    0.55 = forepaw reach/landing, 0.78 = athletic gathered mid-air tuck.
    """
    if alpha <= 0.01 or scale <= 2.0:
        return
    ang_p = phase * math.tau
    # arch: -1 = long extended flight, +1 = tightly gathered tuck
    arch = -math.cos(ang_p - 0.55)
    ext = stretch * (1.06 - 0.24 * max(0.0, arch))

    cp, sp = math.cos(pitch), math.sin(pitch)

    def T(lx: float, ly: float) -> tuple[float, float]:
        rx = lx * cp - ly * sp
        ry = lx * sp + ly * cp
        return (cx + rx * scale, cy + ry * scale)

    # Spine control points (cat-local, facing +x right, -y up)
    pelvis = (-0.54 * ext, 0.06 + 0.07 * arch)
    mid_sp = (-0.02 * ext, -0.05 - 0.24 * max(-0.45, arch))
    shldr = (0.48 * ext, -0.03 + 0.04 * arch)
    neck = (0.72 * ext, -0.17 - 0.03 * (1.0 - abs(arch)))
    head_c = (0.93 * ext, -0.25 - 0.04 * clamp(-arch))

    spine = catmull_rom([pelvis, mid_sp, shldr, neck], 5)
    top_env: list[tuple[float, float]] = []
    bot_env: list[tuple[float, float]] = []
    n_sp = len(spine)
    for i in range(n_sp):
        u = i / max(1, n_sp - 1)
        p_prev = spine[max(0, i - 1)]
        p_next = spine[min(n_sp - 1, i + 1)]
        tx = p_next[0] - p_prev[0]
        ty = p_next[1] - p_prev[1]
        ln = math.hypot(tx, ty) or 1.0
        # Dorsal (UP in -y) normal
        dnx, dny = ty / ln, -tx / ln
        # Sleek muscular feline profile: round rump -> athletic waist -> deep ribcage -> neck
        if u < 0.18:
            rt = lerp(0.11, 0.21, u / 0.18)
            rb = lerp(0.10, 0.20, u / 0.18)
        elif u < 0.50:
            f = (u - 0.18) / 0.32
            rt = lerp(0.21, 0.16, f)
            rb = lerp(0.20, 0.115, f)
        elif u < 0.80:
            f = (u - 0.50) / 0.30
            rt = lerp(0.16, 0.205, f)
            rb = lerp(0.115, 0.225, f)
        else:
            f = (u - 0.80) / 0.20
            rt = lerp(0.205, 0.125, f)
            rb = lerp(0.225, 0.125, f)
        px, py = spine[i]
        top_env.append(T(px + dnx * rt, py + dny * rt))
        bot_env.append(T(px - dnx * rb, py - dny * rb))

    def fk_pt(base: tuple[float, float], a: float, length: float) -> tuple[float, float]:
        return (base[0] + math.sin(a) * length, base[1] + math.cos(a) * length)

    def draw_hindleg(p_off: float, col: tuple[int, int, int], w_mul: float) -> tuple[float, float]:
        q = (phase + p_off) * math.tau
        # Full backward extension around q ~ 0.8, tight forward gather around q ~ 4.4
        g = -math.cos(q - 0.65)  # -1 extended back, +1 gathered forward
        h1 = lerp(-0.74, 1.02, 0.5 + 0.5 * g)
        h2 = lerp(-1.18, -0.34, 0.5 + 0.5 * g) - 0.18 * math.sin(q)
        h3 = lerp(-0.98, 0.78, 0.5 + 0.5 * g) + 0.12 * math.sin(q)
        hip = (pelvis[0] + 0.04, pelvis[1] + 0.03)
        knee = fk_pt(hip, h1, 0.34)
        hock = fk_pt(knee, h2, 0.34)
        paw = fk_pt(hock, h3, 0.27)
        toe = fk_pt(paw, h3 + 0.42, 0.085)
        pts = [T(*p) for p in catmull_rom([hip, knee, hock, paw, toe], 4)]
        m = len(pts)
        ws = []
        for i in range(m):
            u = i / max(1, m - 1)
            if u < 0.30:
                w = lerp(0.29, 0.16, u / 0.30)
            elif u < 0.65:
                w = lerp(0.16, 0.095, (u - 0.30) / 0.35)
            else:
                w = lerp(0.095, 0.068, (u - 0.65) / 0.35)
            ws.append(w * scale * w_mul)
        draw_ribbon(draw, pts, ws, rgba(col, alpha))
        # Cute cream paw sock
        tp = T(*toe)
        safe_ellipse(draw, tp[0], tp[1], 0.048 * scale, 0.034 * scale, fill=rgba(COL_CREAM_BRIGHT, alpha * 0.95))
        return tp

    def draw_foreleg(p_off: float, col: tuple[int, int, int], w_mul: float) -> tuple[float, float]:
        q = (phase + p_off) * math.tau
        r = math.cos(q - 1.15)  # +1 reaching far forward, -1 swept back under belly
        a1 = lerp(-0.80, 0.72, 0.5 + 0.5 * r)
        a2 = lerp(0.08, 1.18, 0.5 + 0.5 * r) + 0.16 * max(0.0, math.sin(q))
        a3 = a2 - lerp(0.68, 0.38, 0.5 + 0.5 * r)
        sh = (shldr[0] + 0.03, shldr[1] + 0.06)
        elbow = fk_pt(sh, a1, 0.31)
        wrist = fk_pt(elbow, a2, 0.32)
        paw = fk_pt(wrist, a3, 0.13)
        pts = [T(*p) for p in catmull_rom([sh, elbow, wrist, paw], 4)]
        m = len(pts)
        ws = [lerp(0.20, 0.066, i / max(1, m - 1)) * scale * w_mul for i in range(m)]
        draw_ribbon(draw, pts, ws, rgba(col, alpha))
        pp = T(*paw)
        safe_ellipse(draw, pp[0], pp[1], 0.046 * scale, 0.032 * scale, fill=rgba(COL_CREAM_BRIGHT, alpha * 0.95))
        return pp

    # 1. Far legs (slightly softer sumi tone for depth separation)
    draw_hindleg(-0.10, (44, 39, 36), 0.92)
    draw_foreleg(-0.11, (44, 39, 36), 0.92)

    # 2. Long whip-like sinusoidal ink tail
    tail_ctrl = []
    for k in range(7):
        u = k / 6.0
        tx = pelvis[0] - 0.10 - u * (0.98 + 0.12 * clamp(speed))
        wave = (
            math.sin(u * 4.4 - tail_t * 10.5) * (0.04 + 0.19 * u)
            + 0.10 * arch * u
            - 0.14 * u * u
        )
        tail_ctrl.append(T(tx, pelvis[1] - 0.03 + wave))
    tail_pts = catmull_rom(tail_ctrl, 5)
    t_ws = [
        lerp(0.096, 0.028, (i / max(1, len(tail_pts) - 1)) ** 0.85) * scale
        for i in range(len(tail_pts))
    ]
    draw_ribbon(draw, tail_pts, t_ws, rgba(COL_SUMI, alpha))
    # Subtle cream accent brush tip on tail
    if len(tail_pts) >= 4:
        draw_ribbon(draw, tail_pts[-4:], [w * 0.92 for w in t_ws[-4:]], rgba(COL_CREAM_BRIGHT, alpha * 0.82))

    # 3. Torso silhouette + luminous dorsal highlight & cream chest ruff
    torso_poly = top_env + bot_env[::-1]
    if len(torso_poly) >= 3:
        draw.polygon(torso_poly, fill=rgba(COL_SUMI, alpha))
    # Sunlit cream dorsal rim line
    rim_pts = top_env[2:-2]
    if len(rim_pts) >= 3:
        rim_in = []
        for i, (rx, ry) in enumerate(rim_pts):
            rim_in.append((rx - sp * 0.032 * scale, ry + cp * 0.032 * scale))
        draw_ribbon(
            draw,
            rim_in,
            taper_widths(len(rim_in), max(1.0, 0.026 * scale), 0.25, 0.25, 1.2),
            rgba(COL_CREAM_BRIGHT, alpha * 0.52),
        )
    # Cream chest ruff tuft
    bib_pts = [
        T(shldr[0] + 0.05, shldr[1] + 0.08),
        T(shldr[0] + 0.24, shldr[1] + 0.03),
        T(shldr[0] + 0.22, shldr[1] + 0.18),
        T(shldr[0] + 0.03, shldr[1] + 0.21),
    ]
    draw.polygon(catmull_rom(bib_pts, 4, closed=True), fill=rgba(COL_CREAM_BRIGHT, alpha * 0.92))

    # 4. Near legs
    hp_near = draw_hindleg(0.0, COL_SUMI, 1.0)
    fp_near = draw_foreleg(0.0, COL_SUMI, 1.0)

    # 5. Aerodynamic head (counter-rotated subtly toward horizon for real feline balance)
    h_sx, h_sy = T(*head_c)
    h_ang = pitch * 0.58
    ch, sh_a = math.cos(h_ang), math.sin(h_ang)

    def Hpt(lx: float, ly: float) -> tuple[float, float]:
        return (
            float(h_sx + (lx * ch - ly * sh_a) * scale),
            float(h_sy + (lx * sh_a + ly * ch) * scale),
        )

    ear_pin = clamp(speed * 0.55) * 0.12
    # Far ear
    draw.polygon(
        [Hpt(-0.02, -0.14), Hpt(-0.04 - ear_pin, -0.37 + ear_pin * 0.4), Hpt(0.11, -0.16)],
        fill=rgba((42, 37, 34), alpha),
    )
    # Sleek rounded cranium + graceful muzzle
    head_poly = catmull_rom(
        [
            Hpt(-0.22, -0.02),
            Hpt(-0.18, -0.17),
            Hpt(0.02, -0.20),
            Hpt(0.18, -0.11),
            Hpt(0.28, -0.02),
            Hpt(0.27, 0.08),
            Hpt(0.14, 0.14),
            Hpt(-0.08, 0.16),
            Hpt(-0.20, 0.11),
        ],
        4,
        closed=True,
    )
    draw.polygon(head_poly, fill=rgba(COL_SUMI, alpha))
    # Subtle cream chin highlight
    draw.polygon(
        [Hpt(0.13, 0.05), Hpt(0.26, 0.04), Hpt(0.24, 0.10), Hpt(0.11, 0.12)],
        fill=rgba(COL_CREAM_BRIGHT, alpha * 0.88),
    )
    # Near ear + inner cream flick
    draw.polygon(
        [Hpt(-0.14, -0.11), Hpt(-0.20 - ear_pin, -0.38 + ear_pin * 0.5), Hpt(0.01, -0.16)],
        fill=rgba(COL_SUMI, alpha),
    )
    draw.polygon(
        [Hpt(-0.12, -0.14), Hpt(-0.16 - ear_pin * 0.8, -0.29 + ear_pin * 0.4), Hpt(-0.04, -0.16)],
        fill=rgba(COL_CREAM_BRIGHT, alpha * 0.48),
    )
    # Gleaming amber-gold eye
    ex, ey = Hpt(0.10, -0.04)
    erx, ery = max(1.6, 0.056 * scale), max(1.2, 0.036 * scale)
    eye_p = arc_points(ex, ey, erx, ery, 0, math.tau, 12, h_ang - 0.12)
    draw.polygon(eye_p, fill=rgba(rgb_mix(COL_CREAM_BRIGHT, COL_AMBER, eye_glow), alpha))
    safe_ellipse(draw, ex + erx * 0.14, ey, erx * 0.28, ery * 0.82, fill=rgba(COL_SUMI, alpha))
    safe_ellipse(draw, ex - erx * 0.22, ey - ery * 0.24, max(0.9, erx * 0.20), max(0.9, erx * 0.20), fill=rgba(COL_CREAM_BRIGHT, alpha))

    # Swept aerodynamic whiskers
    for k, wy in enumerate((-0.01, 0.025, 0.055)):
        w_pts = catmull_rom(
            [Hpt(0.16, wy), Hpt(-0.06, wy + 0.03 * k - 0.01), Hpt(-0.29, wy + 0.06 * k - 0.03)],
            4,
        )
        draw_ribbon(
            draw,
            w_pts,
            taper_widths(len(w_pts), max(0.8, 0.014 * scale), 0.05, 0.75, 1.0),
            rgba(COL_SUMI, alpha * 0.72),
        )

    # Tiny flying sumi-ink droplets & dry-brush motion wisps behind paws & tail
    if speed > 0.45:
        vis = clamp((speed - 0.45) * 1.4) * alpha
        for idx, (bx, by) in enumerate((tail_pts[-1], hp_near, fp_near)):
            for j in range(2):
                lag = (18.0 + j * 24.0 + (idx * 7)) * (scale / 145.0)
                jit = math.sin(tail_t * 14.0 + idx * 3.1 + j * 1.9) * 8.0
                dx_i = bx - cp * lag
                dy_i = by - sp * lag + jit
                r_d = (1.9 - j * 0.55) * (scale / 145.0)
                safe_ellipse(draw, dx_i, dy_i, r_d * 1.4, r_d * 0.85, fill=rgba(COL_SUMI, vis * 0.55))


# ---------------------------------------------------------------------------
# Open Spiral Sketchbook & Faded Margin Studies (Acts I, II, III, V)
# ---------------------------------------------------------------------------
def draw_moon_margin_study(
    draw: ImageDraw.ImageDraw,
    center_w: tuple[float, float],
    radius_w: float,
    cam: tuple[float, float, float, float, float],
    alpha: float,
    with_stars: bool = False,
) -> None:
    if alpha <= 0.01:
        return
    mx, my = center_w
    z = cam[2]
    # Delicate drafted compass circle around moon
    circ = project_pts(arc_points(mx, my, radius_w * 1.38, radius_w * 1.38, -0.4, math.tau + 0.2, 40), cam)
    draw_ribbon(draw, circ, taper_widths(len(circ), 0.9 * z, 0.1, 0.1, 1.0), rgba(COL_BLUE_GUIDE, alpha * 0.52))
    # Crosshair ticks
    for a, b in (
        ((mx - radius_w * 1.56, my), (mx - radius_w * 1.22, my)),
        ((mx + radius_w * 1.22, my), (mx + radius_w * 1.56, my)),
        ((mx, my - radius_w * 1.56), (mx, my - radius_w * 1.22)),
        ((mx, my + radius_w * 1.22), (mx, my + radius_w * 1.56)),
    ):
        draw.line(project_pts([a, b], cam), fill=rgba(COL_BLUE_GUIDE, alpha * 0.45), width=max(1, int(round(0.9 * z))))

    # Crescent moon silhouette
    outer = arc_points(mx, my, radius_w, radius_w, -1.25, 1.85, 22)
    inner = arc_points(mx + radius_w * 0.46, my - radius_w * 0.10, radius_w * 0.86, radius_w * 0.86, 1.98, -1.02, 20)
    cres = project_pts(outer + inner, cam)
    if len(cres) >= 3:
        draw.polygon(cres, fill=rgba((96, 90, 82), alpha * 0.34))
    draw_ribbon(draw, project_pts(outer, cam), taper_widths(len(outer), 2.1 * z, 0.18, 0.18, 1.25), rgba(COL_GRAPHITE, alpha * 0.72))
    draw_ribbon(draw, project_pts(inner, cam), taper_widths(len(inner), 1.4 * z, 0.2, 0.2, 1.1), rgba(COL_GRAPHITE, alpha * 0.58))

    if with_stars:
        star_pts = [
            (mx - radius_w * 1.65, my - radius_w * 0.82),
            (mx - radius_w * 1.10, my - radius_w * 1.42),
            (mx + radius_w * 0.95, my - radius_w * 1.20),
            (mx + radius_w * 1.48, my - radius_w * 0.42),
            (mx + radius_w * 1.15, my + radius_w * 0.92),
        ]
        sp = project_pts(star_pts, cam)
        draw.line(sp, fill=rgba(COL_BLUE_GUIDE, alpha * 0.38), width=max(1, int(round(0.8 * z))))
        for i, (sx, sy) in enumerate(sp):
            r = (4.2 if i % 2 == 0 else 2.8) * z
            star = [(sx, sy - r), (sx + r * 0.35, sy - r * 0.35), (sx + r, sy), (sx + r * 0.35, sy + r * 0.35),
                    (sx, sy + r), (sx - r * 0.35, sy + r * 0.35), (sx - r, sy), (sx - r * 0.35, sy - r * 0.35)]
            draw.polygon(star, fill=rgba(COL_AMBER if i in (0, 2, 4) else COL_GRAPHITE, alpha * 0.82))


def draw_vermilion_stamp(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    alpha: float,
) -> None:
    if alpha <= 0.01 or size < 2.0:
        return
    hs = size * 0.5
    box = [(cx - hs, cy - hs), (cx + hs, cy - hs), (cx + hs, cy + hs), (cx - hs, cy + hs)]
    draw.polygon(box, fill=rgba(COL_VERMILION, alpha * 0.90))
    ins = hs * 0.78
    draw.line(
        [(cx - ins, cy - ins), (cx + ins, cy - ins), (cx + ins, cy + ins), (cx - ins, cy + ins), (cx - ins, cy - ins)],
        fill=rgba(COL_CREAM_BRIGHT, alpha * 0.78),
        width=max(1, int(round(size * 0.055))),
    )
    # Tiny stylized cream cat-ear glyph inside the hanko seal
    g = [
        (cx - hs * 0.42, cy + hs * 0.32),
        (cx - hs * 0.42, cy - hs * 0.36),
        (cx - hs * 0.14, cy - hs * 0.08),
        (cx + hs * 0.14, cy - hs * 0.08),
        (cx + hs * 0.42, cy - hs * 0.36),
        (cx + hs * 0.42, cy + hs * 0.32),
    ]
    draw.line(g, fill=rgba(COL_CREAM_BRIGHT, alpha * 0.88), width=max(1, int(round(size * 0.075))))


def draw_open_sketchbook(
    im: Image.Image,
    draw: ImageDraw.ImageDraw,
    cam: tuple[float, float, float, float, float],
    fan_open: float = 0.0,
    sun_shift: float = 0.0,
) -> None:
    hw, hh = 520.0, 278.0
    bw, bh = 540.0, 294.0
    z = cam[2]

    # Ambient drop shadow on walnut desk
    for k, (ox, oy, a) in enumerate(((26, 28, 0.24), (14, 16, 0.32), (6, 8, 0.36))):
        sh = project_pts([(-bw + ox, -bh + oy), (bw + ox, -bh + oy), (bw + ox, bh + oy), (-bw + ox, bh + oy)], cam)
        draw.polygon(sh, fill=rgba((14, 10, 7), a))

    # Hardcover linen board
    board = project_pts([(-bw, -bh), (bw, -bh), (bw, bh), (-bw, bh)], cam)
    draw.polygon(board, fill=rgba(COL_BOARD, 1.0))
    # Subtle stitched warm rim along hardcover edge
    rim = project_pts([(-bw + 6, -bh + 6), (bw - 6, -bh + 6), (bw - 6, bh - 6), (-bw + 6, bh - 6), (-bw + 6, -bh + 6)], cam)
    draw.line(rim, fill=rgba((86, 72, 58), 0.55), width=max(1, int(round(1.1 * z))))

    # Stacked page-block edges showing physical paper thickness
    for i in range(4, 0, -1):
        off = i * 3.2
        c_edge = rgb_shade(COL_CREAM_SHADE, 0.84 + 0.03 * (4 - i))
        draw.polygon(
            project_pts([(-hw - off, -hh + off * 0.4), (-12, -hh + off * 0.4), (-12, hh + off), (-hw - off, hh + off)], cam),
            fill=rgba(c_edge, 1.0),
        )
        draw.polygon(
            project_pts([(12, -hh + off * 0.4), (hw + off, -hh + off * 0.4), (hw + off, hh + off), (12, hh + off)], cam),
            fill=rgba(c_edge, 1.0),
        )

    # Left cream page + gentle curvature shading toward centerfold gutter
    left_strips = 10
    for i in range(left_strips):
        u0, u1 = i / left_strips, (i + 1) / left_strips
        x0 = lerp(-hw, -10.0, u0)
        x1 = lerp(-hw, -10.0, u1)
        um = 0.5 * (u0 + u1)
        # Soft bowl dip into spine
        sh = 1.0 - 0.16 * (um ** 4.2) + 0.025 * math.sin(um * math.pi)
        col = rgb_shade(COL_CREAM, sh)
        draw.polygon(project_pts([(x0, -hh), (x1, -hh), (x1, hh), (x0, hh)], cam), fill=rgba(col, 1.0))

    # Right cream page + subtle gutter curvature
    for i in range(left_strips):
        u0, u1 = i / left_strips, (i + 1) / left_strips
        x0 = lerp(10.0, hw, u0)
        x1 = lerp(10.0, hw, u1)
        um = 0.5 * (u0 + u1)
        sh = 0.985 - 0.19 * ((1.0 - um) ** 4.0) + 0.02 * math.sin(um * math.pi)
        col = rgb_shade(COL_CREAM, sh)
        draw.polygon(project_pts([(x0, -hh), (x1, -hh), (x1, hh), (x0, hh)], cam), fill=rgba(col, 1.0))

    # Subtle ruled guide lines on right page (very faint archival feel)
    for r in range(1, 13):
        ry = lerp(-hh + 34, hh - 34, r / 13.0)
        draw.line(project_pts([(44, ry), (hw - 28, ry)], cam), fill=rgba(COL_RULE_BLUE, 0.18), width=max(1, int(round(0.8 * z))))
    draw.line(project_pts([(-hw + 28, -hh + 32), (-44, -hh + 32)], cam), fill=rgba(COL_RULE_BLUE, 0.14), width=max(1, int(round(0.8 * z))))

    # Subtle dark gap along spiral spine between sheets
    draw.polygon(project_pts([(-11, -hh), (11, -hh), (11, hh), (-11, hh)], cam), fill=rgba((34, 27, 21), 0.92))

    # Diagonal golden sunlight sheen across the open spread
    s_off = sun_shift * 22.0
    sun_poly = project_pts(
        [(-hw + 30 + s_off, -hh), (-hw + 260 + s_off, -hh), (120 + s_off, hh), (-130 + s_off, hh)],
        cam,
    )
    draw.polygon(sun_poly, fill=rgba((255, 246, 222), 0.16))

    # Rising fanned cream pages parting open during Act III plunge
    if fan_open > 0.01:
        for k in range(3):
            fk = clamp(fan_open * 1.25 - k * 0.16)
            if fk <= 0.01:
                continue
            arch_x = lerp(hw, 24.0 + k * 75.0, fk * 0.72)
            lift_y = -fk * (88.0 + k * 36.0)
            p_col = rgb_shade(COL_CREAM_BRIGHT, 0.92 + 0.04 * k)
            # Soft shadow on sheet beneath
            sh_p = project_pts([(12, -hh), (arch_x + 38, -hh), (arch_x + 28, hh), (12, hh)], cam)
            draw.polygon(sh_p, fill=rgba((96, 82, 62), 0.14 * fk))
            # Curling fanned leaf
            top_e = catmull_rom([(10, -hh), (arch_x * 0.45, -hh + lift_y * 0.55), (arch_x, -hh + lift_y)], 5)
            bot_e = catmull_rom([(10, hh), (arch_x * 0.45, hh - lift_y * 0.35), (arch_x, hh - lift_y * 0.65)], 5)
            leaf = project_pts(top_e + bot_e[::-1], cam)
            if len(leaf) >= 3:
                draw.polygon(leaf, fill=rgba(p_col, 0.94))
                draw.line(project_pts([top_e[-1], bot_e[-1]], cam), fill=rgba(COL_CREAM_EDGE, 0.85), width=max(1, int(round(1.6 * z))))

    # Twin-wire metal spiral binding (17 pairs of punched holes + double loops)
    n_rings = 17
    for i in range(n_rings):
        ry = lerp(-hh + 22.0, hh - 22.0, i / (n_rings - 1))
        for side in (-23.0, 23.0):
            hx, hy = project_pt(side, ry, cam)
            safe_ellipse(draw, hx, hy, 4.1 * z, 4.4 * z, fill=rgba((38, 30, 23), 0.92))
        for dw in (-3.1, 3.1):
            # Shadow on right page
            s_arc = project_pts(catmull_rom([(-18, ry + dw + 3), (4, ry + dw - 2), (28, ry + dw + 5)], 4), cam)
            draw.line(s_arc, fill=rgba((42, 34, 24), 0.30), width=max(1, int(round(2.4 * z))))
            # Dark pewter wire loop
            w_arc = project_pts(catmull_rom([(-23, ry + dw), (0, ry + dw - 7.5), (23, ry + dw)], 5), cam)
            draw.line(w_arc, fill=rgba(COL_WIRE_DARK, 1.0), width=max(1, int(round(2.8 * z))))
            # Crisp metallic specular glint
            sp_arc = project_pts(catmull_rom([(-12, ry + dw - 4.8), (0, ry + dw - 7.8), (8, ry + dw - 5.5)], 3), cam)
            draw.line(sp_arc, fill=rgba(COL_WIRE_SPEC, 0.78), width=max(1, int(round(1.0 * z))))


# ---------------------------------------------------------------------------
# Floating Sunlit Dust Motes
# ---------------------------------------------------------------------------
def draw_dust_motes(
    draw: ImageDraw.ImageDraw,
    motes: list[tuple[float, float, float, float, float, float]],
    t: float,
    alpha: float,
    drift_x: float = 0.0,
    gold_mix: float = 0.25,
) -> None:
    if alpha <= 0.01:
        return
    col = rgb_mix(COL_CREAM_BRIGHT, COL_AMBER_GLOW, gold_mix)
    for x0, y0, r, ph, freq, amp in motes:
        x = (x0 + drift_x * (0.4 + r * 0.25) + math.sin(t * freq + ph) * amp) % (W + 40) - 20
        y = (y0 - t * (5.0 + r * 3.0) + math.cos(t * freq * 0.8 + ph) * (amp * 0.5)) % (H + 40) - 20
        tw = 0.45 + 0.55 * math.sin(t * (2.1 + freq) + ph * 2.0)
        safe_ellipse(draw, x, y, r, r, fill=rgba(col, alpha * tw * 0.65))


# ---------------------------------------------------------------------------
# Interior 3D Turning-Page Micro-Worlds (Act IV: 8.55s - 13.80s)
# ---------------------------------------------------------------------------
def draw_page_theme(
    im: Image.Image,
    draw: ImageDraw.ImageDraw,
    theme: int,
    t: float,
    scroll: float,
    stamps: dict[str, Image.Image],
) -> None:
    """Render poetic minimalist ink-and-graphite artwork on the revealed cream spread."""
    # Gentle vanishing ruled lines curving slightly into the paper landscape
    ground_y = 556.0
    if theme in (0, 3):
        for r in range(11):
            y = 112.0 + r * 46.0
            pts = [
                (0.0, y + 6.0 * math.sin(scroll * 0.004)),
                (W * 0.5, y - 8.0),
                (float(W), y + 4.0 * math.cos(scroll * 0.004)),
            ]
            draw.line(catmull_rom(pts, 6), fill=rgba(COL_RULE_BLUE, 0.30), width=1)
        mx = (230.0 - scroll * 0.18) % (W + 300) - 100
        draw.line([(mx, 0), (mx - 18, H)], fill=rgba(COL_RULE_ROSE, 0.32), width=2)

    if theme == 0:
        # Page 1: Ruled Meadow & Wind-Swept Sumi-Ink Reeds
        paste_stamp(im, stamps["p06"], W - 76, 54, scale=1.0, alpha=0.68)
        # Soft graphite horizon ground wash
        h_pts = catmull_rom(
            [(0, ground_y + 18), (320, ground_y - 4), (680, ground_y + 10), (1020, ground_y - 10), (W, ground_y + 6)],
            8,
        )
        draw.polygon(h_pts + [(W, H), (0, H)], fill=rgba((226, 215, 190), 0.72))
        draw_ribbon(draw, h_pts, taper_widths(len(h_pts), 3.4, 0.05, 0.05, 1.15), rgba(COL_GRAPHITE, 0.55))
        # Swaying tall sumi-ink grass blades & reeds
        for i in range(38):
            bx = ((i * 58.0 + (i * 23) % 31) - scroll * 0.65) % (W + 180) - 90
            bh = 75.0 + ((i * 47) % 135)
            bend = -34.0 - 28.0 * math.sin(t * 4.2 + i * 0.7) - bh * 0.22
            blade = catmull_rom(
                [(bx, ground_y + 30), (bx + bend * 0.35, ground_y - bh * 0.45), (bx + bend, ground_y - bh)],
                5,
            )
            ws = [lerp(5.2, 0.6, k / max(1, len(blade) - 1)) for k in range(len(blade))]
            col = COL_SUMI_SOFT if i % 3 == 0 else COL_GRAPHITE
            draw_ribbon(draw, blade, ws, rgba(col, 0.62 if i % 2 == 0 else 0.38))
            if i % 6 == 0:
                tx, ty = blade[-1]
                safe_ellipse(draw, tx, ty, 3.8, 12.0, fill=rgba(COL_SUMI_SOFT, 0.62))
        # Wind-blown seed wisps
        for i in range(14):
            sx = (i * 115.0 - t * 240.0) % (W + 100) - 50
            sy = 210.0 + ((i * 73) % 270) + math.sin(t * 3.5 + i) * 24.0
            draw.line([(sx, sy), (sx + 18, sy - 4)], fill=rgba(COL_GRAPHITE, 0.36), width=1)
            safe_ellipse(draw, sx, sy, 2.0, 2.0, fill=rgba(COL_SUMI, 0.45))

    elif theme == 1:
        # Page 2: Huge Hand-Drafted Crescent Moon, Sketched Rooftops & Amber Fireflies
        paste_stamp(im, stamps["p08"], W - 76, 54, scale=1.0, alpha=0.68)
        mx = 695.0 - (t - 10.3) * 42.0
        my = 258.0
        mr = 158.0
        # Soft cream halo behind moon
        safe_ellipse(draw, mx, my, mr * 1.55, mr * 1.55, fill=rgba((255, 249, 232), 0.58))
        # Drafting compass circle + cross marks
        comp = arc_points(mx, my, mr * 1.24, mr * 1.24, 0, math.tau, 56)
        draw.line(comp, fill=rgba(COL_BLUE_GUIDE, 0.34), width=1)
        # Hand-shaded graphite full disc shadow + luminous ivory crescent
        safe_ellipse(draw, mx, my, mr, mr, fill=rgba((206, 196, 174), 0.48))
        outer = arc_points(mx, my, mr, mr, -1.32, 1.90, 32)
        inner = arc_points(mx + mr * 0.42, my - mr * 0.12, mr * 0.86, mr * 0.86, 2.02, -1.06, 28)
        draw.polygon(outer + inner, fill=rgba((253, 248, 234), 0.96))
        # Diagonal graphite shading hatches along dark inner moon edge
        for k in range(14):
            u = k / 13.0
            hy = lerp(my - mr * 0.68, my + mr * 0.72, u)
            hx = mx + mr * 0.18 + math.sin(u * math.pi) * mr * 0.25
            draw.line([(hx, hy), (hx + 34, hy - 22)], fill=rgba(COL_GRAPHITE, 0.24), width=1)
        draw_ribbon(draw, outer, taper_widths(len(outer), 3.6, 0.18, 0.18, 1.25), rgba(COL_GRAPHITE_DARK, 0.72))
        draw_ribbon(draw, inner, taper_widths(len(inner), 2.1, 0.22, 0.22, 1.15), rgba(COL_GRAPHITE, 0.52))

        # Loose sketched gabled rooftops along lower horizon
        roofs = [
            (60, 560, 210, 495, 340, 560),
            (290, 580, 430, 512, 565, 580),
            (540, 568, 690, 488, 845, 568),
            (815, 580, 960, 505, 1110, 580),
            (1070, 562, 1210, 496, 1360, 562),
        ]
        shift_r = (t - 10.3) * 165.0
        for idx, (x0, y0, xp, yp, x1, y1) in enumerate(roofs):
            sx0 = x0 - shift_r + 120
            sxp = xp - shift_r + 120
            sx1 = x1 - shift_r + 120
            poly = [(sx0, H), (sx0, y0), (sxp, yp), (sx1, y1), (sx1, H)]
            draw.polygon(poly, fill=rgba((214, 203, 180) if idx % 2 == 0 else (202, 190, 166), 0.92))
            draw.line([(sx0 - 14, y0 + 6), (sxp, yp), (sx1 + 14, y1 + 6)], fill=rgba(COL_GRAPHITE_DARK, 0.72), width=3)
            # Tiny warm amber glowing attic window
            wx, wy = sxp - 9, yp + 42
            draw.polygon([(wx, wy), (wx + 18, wy), (wx + 18, wy + 22), (wx, wy + 22)], fill=rgba(COL_AMBER_GLOW, 0.78))
            draw.line([(wx, wy), (wx + 18, wy), (wx + 18, wy + 22), (wx, wy + 22), (wx, wy)], fill=rgba(COL_GRAPHITE, 0.65), width=1)

        # Glowing amber fireflies
        for i in range(18):
            fx = (i * 92.0 - t * 95.0 + math.sin(t * 2.8 + i) * 32.0) % (W + 60) - 30
            fy = 150.0 + ((i * 67) % 360) + math.cos(t * 2.3 + i * 1.4) * 28.0
            glow = 0.45 + 0.55 * math.sin(t * 5.2 + i * 2.1)
            safe_ellipse(draw, fx, fy, 8.5, 8.5, fill=rgba(COL_AMBER_GLOW, 0.22 * glow))
            safe_ellipse(draw, fx, fy, 2.6, 2.6, fill=rgba(COL_AMBER, 0.85 * glow))

    elif theme == 2:
        # Page 3: Starry Compass Geometry, Parabolic Trajectory & Golden Constellations
        paste_stamp(im, stamps["p10"], W - 76, 54, scale=1.0, alpha=0.70)
        cx_g = 640.0 - (t - 12.15) * 65.0
        cy_g = 385.0
        for rad, a in ((165, 0.30), (260, 0.26), (370, 0.20)):
            pts = arc_points(cx_g, cy_g, rad, rad, -2.6, 0.55, 56)
            draw.line(pts, fill=rgba(COL_BLUE_GUIDE, a), width=1)
        # Dotted parabolic flight arc echoing our leaping cat!
        for k in range(34):
            u = k / 33.0
            px = lerp(120.0, 1160.0, u) - (t - 12.15) * 45.0
            py = 510.0 - 305.0 * math.sin(math.pi * u)
            if k % 2 == 0:
                safe_ellipse(draw, px, py, 2.1, 2.1, fill=rgba(COL_GRAPHITE, 0.44))
        # Radial drafting lines
        for ang_d in (-150, -120, -90, -60, -30):
            ar = math.radians(ang_d)
            draw.line(
                [(cx_g + math.cos(ar) * 140, cy_g + math.sin(ar) * 140),
                 (cx_g + math.cos(ar) * 410, cy_g + math.sin(ar) * 410)],
                fill=rgba(COL_BLUE_GUIDE, 0.22),
                width=1,
            )
        paste_stamp(im, stamps["traj"], cx_g - 210, 182, scale=0.92, angle_deg=-16.0, alpha=0.58)
        paste_stamp(im, stamps["arc3"], cx_g + 235, 198, scale=0.92, angle_deg=14.0, alpha=0.58)

        # Golden constellations
        stars = [
            (210, 210), (315, 148), (455, 192), (560, 118), (730, 134),
            (865, 196), (995, 138), (1105, 224), (350, 310), (920, 325),
        ]
        sh_s = (t - 12.15) * 85.0
        s_pos = [(x - sh_s, y) for x, y in stars]
        draw.line(s_pos[:8], fill=rgba(COL_GRAPHITE, 0.26), width=1)
        draw.line([s_pos[2], s_pos[8], s_pos[1]], fill=rgba(COL_BLUE_GUIDE, 0.24), width=1)
        draw.line([s_pos[5], s_pos[9], s_pos[6]], fill=rgba(COL_BLUE_GUIDE, 0.24), width=1)
        for i, (sx, sy) in enumerate(s_pos):
            tw = 0.72 + 0.28 * math.sin(t * 6.0 + i * 1.7)
            r = (9.5 if i in (1, 3, 4, 6) else 6.0) * tw
            safe_ellipse(draw, sx, sy, r * 1.6, r * 1.6, fill=rgba(COL_AMBER_GLOW, 0.20 * tw))
            star = [
                (sx, sy - r), (sx + r * 0.28, sy - r * 0.28),
                (sx + r, sy), (sx + r * 0.28, sy + r * 0.28),
                (sx, sy + r), (sx - r * 0.28, sy + r * 0.28),
                (sx - r, sy), (sx - r * 0.28, sy - r * 0.28),
            ]
            draw.polygon(star, fill=rgba(COL_AMBER if i % 2 == 0 else COL_SUMI_SOFT, 0.82))

    else:
        # Page 4: Cascading Minimal Ink Hills & Swirling Paper Leaves
        paste_stamp(im, stamps["p12"], W - 76, 54, scale=1.0, alpha=0.65)
        hill = catmull_rom(
            [(0, 560), (260, 492), (620, 548), (940, 476), (W, 535)],
            8,
        )
        draw.polygon(hill + [(W, H), (0, H)], fill=rgba((222, 210, 184), 0.78))
        draw_ribbon(draw, hill, taper_widths(len(hill), 4.2, 0.05, 0.05, 1.3), rgba(COL_GRAPHITE_DARK, 0.48))
        for i in range(16):
            lx = (i * 104.0 - t * 320.0) % (W + 140) - 70
            ly = 140.0 + ((i * 89) % 410) + math.sin(t * 4.6 + i * 1.3) * 38.0
            ang = t * 3.2 + i * 1.1
            ca, sa = math.cos(ang), math.sin(ang)
            leaf = [
                (lx - ca * 14, ly - sa * 14),
                (lx - sa * 5, ly + ca * 5),
                (lx + ca * 14, ly + sa * 14),
                (lx + sa * 5, ly - ca * 5),
            ]
            draw.polygon(leaf, fill=rgba(COL_SUMI_SOFT if i % 3 == 0 else COL_GRAPHITE, 0.48))


def draw_curling_page_3d(
    draw: ImageDraw.ImageDraw,
    turn: float,
    tilt: float = 0.0,
    curl_amp: float = 115.0,
    spine_x: float = W * 0.5,
) -> None:
    """
    Draw a single dynamic 3D curling cream sketchbook sheet flipping right-to-left.
    turn in [0, 1]: 0 = flat right, 0.5 = rising crest wave overhead, 1 = flat left.
    """
    if turn <= 0.005 or turn >= 0.995:
        return
    theta = clamp(turn) * math.pi
    ct = math.cos(theta)
    st = math.sin(theta)
    n_strips = 14
    page_w = 780.0

    def sheet_edge(u: float) -> tuple[float, float, float, float, float]:
        # Cylindrical cloth-like lag on outer edge
        lag = st * curl_amp * (u * u)
        angle_u = theta - (lag / 420.0)
        x_base = spine_x + math.cos(angle_u) * page_w * u
        z_lift = math.sin(angle_u) * page_w * u * 0.42
        # Perspective vertical flaring as page towers closer to camera
        persp = 1.0 + z_lift / 960.0
        cy = H * 0.52 - z_lift * 0.14 + tilt * u * 55.0
        half_h = 370.0 * persp
        y_top = cy - half_h - st * 48.0 * math.sin(u * math.pi)
        y_bot = cy + half_h * 0.92 + st * 28.0 * math.sin(u * math.pi)
        # Normal-based warm top-left sunlight Lambertian shading
        nx = -math.sin(angle_u)
        nz = math.cos(angle_u)
        ndotl = nx * (-0.52) + abs(nz) * 0.85
        shade = clamp(0.76 + 0.28 * ndotl, 0.68, 1.04)
        if angle_u > math.pi * 0.5:
            shade *= 0.94  # slightly warmer verso underside
        return x_base, y_top, x_base - st * 34.0 * u, y_bot, shade

    # Sweeping soft cast shadow onto the page underneath
    x_tip = spine_x + ct * page_w
    sh_w = 120.0 + 170.0 * st
    sh_poly = [
        (spine_x, -20),
        (x_tip + sh_w * (1.0 if ct >= 0 else 0.45), -20),
        (x_tip + sh_w * 0.72, H + 20),
        (spine_x, H + 20),
    ]
    draw.polygon(sh_poly, fill=rgba((86, 72, 52), 0.17 * st))

    edges = [sheet_edge(i / n_strips) for i in range(n_strips + 1)]
    for i in range(n_strips):
        xt0, yt0, xb0, yb0, sh0 = edges[i]
        xt1, yt1, xb1, yb1, sh1 = edges[i + 1]
        if max(xt0, xt1, xb0, xb1) < -40 or min(xt0, xt1, xb0, xb1) > W + 40:
            continue
        col = rgb_shade(COL_CREAM, 0.5 * (sh0 + sh1))
        quad = [(xt0, yt0), (xt1, yt1), (xb1, yb1), (xb0, yb0)]
        draw.polygon(quad, fill=rgba(col, 0.97))
        # Curved faint ruled lines mapped onto the turning sheet
        for r in range(2, 10):
            vf = r / 11.0
            lx0 = lerp(xt0, xb0, vf)
            ly0 = lerp(yt0, yb0, vf)
            lx1 = lerp(xt1, xb1, vf)
            ly1 = lerp(yt1, yb1, vf)
            draw.line([(lx0, ly0), (lx1, ly1)], fill=rgba(COL_RULE_BLUE, 0.24), width=1)

    # Crisp leading deckle edge highlight & thin border
    xt_e, yt_e, xb_e, yb_e, _ = edges[-1]
    draw.line([(xt_e, yt_e), (xb_e, yb_e)], fill=rgba(COL_CREAM_BRIGHT, 0.90), width=4)
    draw.line([(xt_e + 2, yt_e), (xb_e + 2, yb_e)], fill=rgba(COL_CREAM_EDGE, 0.85), width=2)


def draw_foreground_spiral_bridge(
    draw: ImageDraw.ImageDraw, scroll: float, rise: float = 0.0
) -> None:
    """Giant perspective twin-wire spiral coils rushing along the lower edge."""
    base_y = H - 22.0 - rise * 105.0
    spacing = 88.0
    offset = -(scroll % spacing)
    n_coils = int(W / spacing) + 3
    for i in range(-1, n_coils):
        cx = offset + i * spacing
        arch_h = 54.0 + rise * 48.0 + 18.0 * math.sin((cx / W) * math.pi)
        # Punched binding slot in foreground cream edge
        safe_ellipse(draw, cx, base_y + 10.0, 9.5, 6.2, fill=rgba((40, 32, 24), 0.78))
        for dw in (-6.5, 6.5):
            ring = catmull_rom(
                [(cx + dw - 14, base_y + 42), (cx + dw - 8, base_y - arch_h * 0.55),
                 (cx + dw + 4, base_y - arch_h), (cx + dw + 14, base_y + 12)],
                5,
            )
            draw.line(ring, fill=rgba(COL_WIRE_DARK, 0.82), width=6)
            spec = ring[4:10]
            if len(spec) >= 2:
                draw.line(spec, fill=rgba(COL_WIRE_SPEC, 0.68), width=2)


def draw_peel_wipe(
    old_im: Image.Image, new_im: Image.Image, u: float
) -> Image.Image:
    """
    Physical in-camera turning-page wipe from right to left.
    Reveals new_im on the right side of a curving 3D shaded cream lip.
    """
    p = smootherstep(0.0, 1.0, u)
    if p <= 0.002:
        return old_im
    if p >= 0.998:
        return new_im
    n_pts = 20
    curve: list[tuple[float, float]] = []
    bow = 92.0 * math.sin(math.pi * p)
    base_x = lerp(W + 130.0, -130.0, p)
    for i in range(n_pts + 1):
        vf = i / n_pts
        y = vf * H
        x = base_x + bow * math.sin(math.pi * vf) - 38.0 * (vf - 0.5)
        curve.append((x, y))

    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.polygon(curve + [(W + 160, H), (W + 160, 0)], fill=255)
    out = Image.composite(new_im, old_im, mask)

    d = ImageDraw.Draw(out, "RGBA")
    # Sweeping shadow cast onto newly uncovered right sheet
    sh_w = 55.0 + 95.0 * math.sin(math.pi * p)
    sh_poly = curve + [(x + sh_w, y) for x, y in reversed(curve)]
    d.polygon(sh_poly, fill=rgba((52, 42, 30), 0.28 * math.sin(math.pi * p)))
    # Shaded 3D curling cream cylinder lip sweeping across the cut
    lip_w = 48.0 + 115.0 * math.sin(math.pi * p)
    n_lip = 8
    for k in range(n_lip):
        f0, f1 = k / n_lip, (k + 1) / n_lip
        fm = 0.5 * (f0 + f1)
        sh = 0.78 + 0.26 * math.sin(fm * math.pi)
        col = rgb_shade(COL_CREAM_BRIGHT, sh)
        strip = [(x - lip_w * f0, y) for x, y in curve] + [
            (x - lip_w * f1, y) for x, y in reversed(curve)
        ]
        d.polygon(strip, fill=rgba(col, 0.98))
    d.line(curve, fill=rgba(COL_CREAM_EDGE, 0.88), width=3)
    return out


# ---------------------------------------------------------------------------
# Cat Interior Leap Trajectory (Act IV: 8.55s - 13.80s)
# ---------------------------------------------------------------------------
def cat_interior_pos(t: float) -> tuple[float, float, float, float, float]:
    """
    Return (sx, sy, scale, stride_phase, speed_norm) across the interior book canyon.
    Includes a subtle poetic hang-time dilation near the heroic starry apex (t ~ 12.18s).
    """
    if t < 9.48:
        # Bound A: soaring in from the opening plunge wipe
        u = clamp((t - 8.55) / (9.48 - 8.55))
        sx = lerp(310.0, 540.0, ease_out_cubic(u))
        sy = 468.0 - 210.0 * math.sin(math.pi * clamp(u * 0.92 + 0.08))
        sc = lerp(172.0, 146.0, u)
        ph = 0.16 + u * 0.78
        spd = 1.25
    elif t < 10.34:
        # Bound B: energetic spring over wind-swept ink reeds
        u = clamp((t - 9.48) / (10.34 - 9.48))
        sx = lerp(540.0, 495.0, u) + 58.0 * math.sin(math.pi * u)
        sy = 472.0 - 235.0 * math.sin(math.pi * u)
        sc = 148.0 + 10.0 * math.sin(math.pi * u)
        ph = (0.94 + u * 0.98) % 1.0
        spd = 1.15
    elif t < 11.58:
        # Bound C: iconic leap right across the giant crescent moon!
        u = clamp((t - 10.34) / (11.58 - 10.34))
        sx = lerp(495.0, 695.0, u)
        sy = 468.0 - 268.0 * math.sin(math.pi * u)
        sc = 152.0 + 18.0 * math.sin(math.pi * u)
        ph = (0.92 + u * 0.88) % 1.0
        spd = 1.05
    elif t < 12.84:
        # Bound D: heroic highest starry-compass leap with subtle slow-motion apex!
        raw_u = clamp((t - 11.58) / (12.84 - 11.58))
        # Smooth monotonic hang-time warp slowing gracefully near raw_u = 0.5
        u = raw_u - 0.075 * math.sin(math.tau * raw_u)
        sx = lerp(455.0, 790.0, u)
        sy = 462.0 - 302.0 * math.sin(math.pi * u)
        sc = 158.0 + 28.0 * math.sin(math.pi * u)
        ph = (0.86 + u * 0.62) % 1.0
        apex_calm = math.exp(-((raw_u - 0.50) * 4.4) ** 2)
        spd = lerp(1.22, 0.42, apex_calm)
    else:
        # Bound E: graceful diving swoop through cascading sheets out to Folio XIV
        u = clamp((t - 12.84) / (13.80 - 12.84))
        sx = lerp(520.0, 960.0, ease_in_out_cubic(u))
        sy = 435.0 - 175.0 * math.sin(math.pi * u) + 55.0 * (u * u)
        sc = lerp(164.0, 145.0, u)
        ph = (0.04 + u * 0.82) % 1.0
        spd = 1.35
    return sx, sy, sc, ph, spd


def render_interior_scene(t: float, assets: dict) -> Image.Image:
    im = assets["interior_pil"].copy()
    draw = ImageDraw.Draw(im, "RGBA")
    stamps = assets["stamps"]

    # Determine active revealed theme & scroll distance
    if t < 10.30:
        theme = 0
    elif t < 11.56:
        theme = 1
    elif t < 12.82:
        theme = 2
    else:
        theme = 3

    scroll = (t - 8.55) * 460.0

    # Background receding paper-edge wings gently fluttering along sides
    for k in range(3):
        bx = 34.0 + k * 14.0 + 6.0 * math.sin(t * 2.5 + k)
        draw.line([(bx, -10), (bx - 12, H + 10)], fill=rgba(COL_CREAM_EDGE, 0.42 - k * 0.1), width=2)
        rx = W - 32.0 - k * 14.0 + 6.0 * math.cos(t * 2.3 + k)
        draw.line([(rx, -10), (rx + 12, H + 10)], fill=rgba(COL_CREAM_EDGE, 0.42 - k * 0.1), width=2)

    # Render backing theme (plus clean split reveal underneath curling page turns!)
    turns = [
        (9.88, 10.76, 0, 1, -0.35),
        (11.14, 12.02, 1, 2, 0.30),
        (12.38, 13.26, 2, 3, -0.25),
    ]
    active_turn = None
    for t0, t1, old_th, new_th, tilt in turns:
        if t0 <= t <= t1:
            active_turn = (smoothstep(t0, t1, t), old_th, new_th, tilt)
            break

    if active_turn is not None:
        tu, old_th, new_th, tilt = active_turn
        draw_page_theme(im, draw, old_th, t, scroll, stamps)
        if tu > 0.04:
            # Reveal the new sheet on the right side of the turning spine line
            next_im = assets["interior_pil"].copy()
            nd = ImageDraw.Draw(next_im, "RGBA")
            draw_page_theme(next_im, nd, new_th, t, scroll, stamps)
            spine_x = lerp(W * 0.62, W * 0.36, tu)
            split_x = int(round(clamp(spine_x + math.cos(tu * math.pi) * 620.0, 0, W)))
            if split_x < W:
                crop = next_im.crop((split_x, 0, W, H))
                im.paste(crop, (split_x, 0))
            draw = ImageDraw.Draw(im, "RGBA")
        # Draw the curling 3D cream page physically flipping behind the soaring cat!
        draw_curling_page_3d(draw, tu, tilt=tilt, curl_amp=125.0, spine_x=lerp(W * 0.62, W * 0.36, tu))
    else:
        draw_page_theme(im, draw, theme, t, scroll, stamps)

    # Diagonal golden sunlight beams drifting inside the open-book canyon
    beam_x = 320.0 + math.sin(t * 0.7) * 90.0
    draw.polygon(
        [(beam_x, 0), (beam_x + 250, 0), (beam_x - 40, H), (beam_x - 290, H)],
        fill=rgba((255, 248, 226), 0.14),
    )

    # Soft moving ground shadow directly beneath the leaping cat
    sx, sy, sc, ph, spd = cat_interior_pos(t)
    dt = 0.012
    sx0, sy0, _, _, _ = cat_interior_pos(max(8.55, t - dt))
    sx1, sy1, _, _, _ = cat_interior_pos(min(13.80, t + dt))
    # Include horizontal world scroll bias so upward/downward pitch matches air flight!
    vx = (sx1 - sx0) / (2.0 * dt) + 520.0
    vy = (sy1 - sy0) / (2.0 * dt)
    pitch = clamp(math.atan2(vy, vx), -0.58, 0.56)

    h_above = max(0.0, 540.0 - sy)
    sh_rx = lerp(95.0, 42.0, clamp(h_above / 380.0))
    sh_a = lerp(0.24, 0.05, clamp(h_above / 380.0))
    safe_ellipse(draw, sx, 558.0, sh_rx, 11.0, fill=rgba((58, 48, 36), sh_a))

    # Crisp calligraphic speed lines streaming across fast flight moments
    if spd > 0.78:
        ls_a = clamp((spd - 0.78) * 0.55) * 0.28
        for i in range(7):
            ly = 115.0 + ((i * 83) % 420)
            lx = (i * 240.0 - t * 1450.0) % (W + 320) - 160
            ln = 85.0 + (i % 3) * 55.0
            draw.line([(lx, ly), (lx + ln, ly + 4.0)], fill=rgba(COL_GRAPHITE, ls_a), width=1)

    # The inked cat leaping!
    stretch = lerp(1.0, 1.15, clamp((spd - 0.6) * 0.8))
    draw_leaping_cat(
        draw,
        sx,
        sy,
        scale=sc,
        phase=ph,
        pitch=pitch,
        stretch=stretch,
        speed=spd,
        tail_t=t,
        alpha=1.0,
        eye_glow=1.0,
    )

    # Foreground giant spiral-wire binding bridge rising prominently in Page 3
    bridge_rise = smoothstep(11.35, 11.95, t) * (1.0 - smoothstep(12.55, 13.15, t))
    draw_foreground_spiral_bridge(draw, scroll * 1.15, rise=bridge_rise)

    # Sunlit dust & warm golden motes streaming past in foreground parallax
    gold_m = 0.75 if theme in (1, 2) else 0.30
    draw_dust_motes(draw, assets["motes"], t, alpha=0.65, drift_x=-scroll * 0.75, gold_mix=gold_m)
    return im


# ---------------------------------------------------------------------------
# Acts I, II, III: Open Spiral Sketchbook (Drafting -> Inking -> Plunge)
# ---------------------------------------------------------------------------
def render_opening_book_scene(t: float, assets: dict) -> Image.Image:
    im = assets["desk_pil"].copy()
    draw = ImageDraw.Draw(im, "RGBA")
    stamps = assets["stamps"]

    # Camera trajectory across Acts I -> II -> III
    if t < 4.0:
        u = smootherstep(0.0, 4.0, t)
        cam = (lerp(-78.0, -118.0, u), lerp(4.0, -2.0, u), lerp(1.10, 1.16, u), lerp(-1.8, -0.7, u), lerp(0.03, 0.04, u))
    elif t < 6.6:
        u = smootherstep(4.0, 6.6, t)
        cam = (lerp(-118.0, -195.0, u), lerp(-2.0, -6.0, u), lerp(1.16, 1.32, u), lerp(-0.7, -0.2, u), lerp(0.04, 0.06, u))
    elif t < 7.22:
        u = smootherstep(6.6, 7.22, t)
        cam = (lerp(-195.0, -172.0, u), lerp(-6.0, -4.0, u), lerp(1.32, 1.28, u), lerp(-0.2, 0.0, u), lerp(0.06, 0.07, u))
    else:
        # Dramatic exponential plunge straight into the open spiral sketchbook!
        u = clamp((t - 7.22) / (9.02 - 7.22))
        ue = u * u * (2.2 - 1.2 * u)
        zoom = 1.28 * (3.65 ** (u ** 1.45))
        cx = lerp(-172.0, 88.0, ue)
        cy = lerp(-4.0, -24.0, ue)
        rot = 3.2 * math.sin(math.pi * u)
        pitch = lerp(0.07, 0.58, ease_in_out_cubic(u))
        cam = (cx, cy, zoom, rot, pitch)

    fan_open = smoothstep(7.35, 8.75, t)
    draw_open_sketchbook(im, draw, cam, fan_open=fan_open, sun_shift=math.sin(t * 0.45))

    z = cam[2]
    # Right-page companion editorial title & faint crescent moon study
    title_a = smoothstep(0.25, 1.15, t) * (1.0 - smoothstep(6.6, 7.6, t))
    if title_a > 0.01:
        tx, ty = project_pt(250.0, -148.0, cam)
        paste_stamp(im, stamps["title"], tx, ty, scale=0.62 * z, angle_deg=cam[3], alpha=0.82 * title_a)
        fx, fy = project_pt(250.0, -104.0, cam)
        paste_stamp(im, stamps["folio4"], fx, fy, scale=0.68 * z, angle_deg=cam[3], alpha=0.62 * title_a)
        draw_moon_margin_study(draw, (248.0, 56.0), 66.0, cam, alpha=0.58 * title_a, with_stars=False)
        px, py = project_pt(465.0, -238.0, cam)
        paste_stamp(im, stamps["p04"], px, py, scale=0.72 * z, angle_deg=cam[3], alpha=0.55 * title_a)

    # Left-page small study caption
    sx_c, sy_c = project_pt(-400.0, -234.0, cam)
    paste_stamp(im, stamps["study"], sx_c, sy_c, scale=0.72 * z, angle_deg=cam[3], alpha=0.56 * smoothstep(0.15, 0.9, t))

    cat_origin = (-258.0, 148.0)
    cat_scale = 166.0

    # 1. Static graphite blueprint printed flat on the paper (remains behind when cat leaps!)
    blueprint = build_seated_cat(cat_origin, cat_scale, crouch=0.0)
    guide_fade = lerp(0.86, 0.25, smoothstep(4.6, 6.4, t))
    pencil_fade = lerp(0.92, 0.22, smoothstep(5.0, 6.5, t))
    hatch_fade = lerp(0.68, 0.20, smoothstep(5.2, 6.5, t))

    active_pencil_tip: tuple[float, float] | None = None
    pencil_lift = 1.0

    # Draw blue-grey construction lines (0.22s - 1.22s)
    g_list = blueprint["guide_strokes"]
    g_prog_all = clamp((t - 0.22) / (1.22 - 0.22))
    if g_prog_all > 0.0:
        ng = len(g_list)
        for i, (pts, w, col) in enumerate(g_list):
            p_i = clamp(g_prog_all * ng - i)
            if p_i <= 0.002:
                continue
            sp = project_pts(pts, cam)
            ti = draw_graphite_stroke(draw, sp, w * z, col, guide_fade * 0.72, p_i, seed=i + 0.3, passes=1)
            if 0.0 < p_i < 1.0 and ti is not None:
                active_pencil_tip = ti[0]
                pencil_lift = 0.0

    # Draw HB graphite contours (1.22s - 2.84s)
    p_list = blueprint["pencil_strokes"]
    p_prog_all = clamp((t - 1.22) / (2.84 - 1.22))
    if p_prog_all > 0.0:
        np_s = len(p_list)
        for i, (pts, w, seed) in enumerate(p_list):
            p_i = clamp(p_prog_all * np_s - i)
            if p_i <= 0.002:
                continue
            sp = project_pts(pts, cam)
            ti = draw_graphite_stroke(draw, sp, w * z, COL_GRAPHITE, pencil_fade, p_i, seed=seed, passes=2)
            if 0.0 < p_i < 1.0 and ti is not None:
                active_pencil_tip = ti[0]
                pencil_lift = 0.0

    # Draw diagonal graphite cross-hatching shadows (2.84s - 3.92s)
    h_list = blueprint["hatch_strokes"]
    h_prog_all = clamp((t - 2.84) / (3.92 - 2.84))
    if h_prog_all > 0.0:
        nh = len(h_list)
        for i, (pts, w) in enumerate(h_list):
            p_i = clamp(h_prog_all * nh - i)
            if p_i <= 0.002:
                continue
            sp = project_pts(pts, cam)
            ti = draw_graphite_stroke(draw, sp, w * z, COL_GRAPHITE_DARK, hatch_fade, p_i, seed=50.0 + i, passes=1)
            if 0.0 < p_i < 1.0 and ti is not None:
                active_pencil_tip = ti[0]
                pencil_lift = 0.0

    # Animated wooden graphite pencil entry / active drafting / withdrawal
    if 0.04 <= t <= 4.18:
        if t < 0.22:
            u = ease_out_cubic((t - 0.04) / 0.18)
            first_pt = project_pt(*g_list[0][0][0], cam)
            tip = (lerp(first_pt[0] + 190, first_pt[0], u), lerp(first_pt[1] + 160, first_pt[1], u))
            draw_pencil_tool(draw, tip, 0.68, lift=1.0 - u, scale=0.88 * z, alpha=u)
        elif t <= 3.92:
            if active_pencil_tip is None:
                active_pencil_tip = project_pt(*h_list[-1][0][-1], cam)
                pencil_lift = 0.22
            tilt = 0.68 + 0.05 * math.sin(t * 14.0)
            draw_pencil_tool(draw, active_pencil_tip, tilt, lift=pencil_lift, scale=0.88 * z, alpha=1.0)
        else:
            u = ease_in_cubic((t - 3.92) / 0.26)
            last_pt = project_pt(*h_list[-1][0][-1], cam)
            tip = (lerp(last_pt[0], last_pt[0] + 240, u), lerp(last_pt[1], last_pt[1] + 200, u))
            draw_pencil_tool(draw, tip, 0.68 - 0.12 * u, lift=u * 1.4, scale=0.88 * z, alpha=1.0 - u)

    # 2. Living Inked Cat (Inked 4.05-6.38s -> Awakens 6.55-6.85s -> Crouches 6.85-7.24s -> Launches 7.24s+)
    if t >= 4.05 and t < 7.25:
        ear_tw = math.sin(clamp((t - 6.56) / 0.18) * math.pi) * (1.0 if t < 6.76 else 0.0)
        blink = math.sin(clamp((t - 6.62) / 0.16) * math.pi) if 6.62 <= t <= 6.78 else 0.0
        eye_glow = smoothstep(6.66, 6.92, t)
        tail_ph = max(0.0, t - 6.45) * 4.8
        crouch = smootherstep(6.84, 7.24, t)

        cat = build_seated_cat(cat_origin, cat_scale, crouch=crouch, ear_twitch=ear_tw, tail_phase=tail_ph)
        active_pen_tip: tuple[float, float] | None = None
        pen_lift = 0.0

        # Sumi-black tuxedo coat brush wash fill (5.54s - 6.26s)
        wash_prog = clamp((t - 5.54) / (6.26 - 5.54))
        if wash_prog > 0.0:
            # First wash head cap, then sleek arched body leaving crisp cream chest bib & paws
            w_head = smoothstep(0.0, 0.45, wash_prog)
            w_body = smoothstep(0.28, 0.92, wash_prog)
            if w_body > 0.01:
                draw.polygon(project_pts(cat["body_sil"], cam), fill=rgba(COL_SUMI, w_body * 0.97))
                # Soft ground contact shadow under crouched living cat
                gx, gy = project_pt(cat_origin[0] - 12 + crouch * 30, cat_origin[1] + 5, cam)
                safe_ellipse(draw, gx, gy, (94 + crouch * 20) * z, 11 * z, fill=rgba((42, 34, 26), 0.18 * w_body))
            if w_head > 0.01:
                draw.polygon(project_pts(cat["head_sil"], cam), fill=rgba(COL_SUMI, w_head * 0.97))
                draw.polygon(project_pts(cat["inner_ear_l"], cam), fill=rgba(COL_CREAM, w_head * 0.56))
                draw.polygon(project_pts(cat["inner_ear_r"], cam), fill=rgba(COL_CREAM, w_head * 0.46))
            if w_body > 0.01:
                # Crisp cream negative-space tuxedo chest ruff, dorsal sunlit rim, cute white paws
                draw.polygon(project_pts(cat["chest_bib"], cam), fill=rgba(COL_CREAM_BRIGHT, w_body * 0.95))
                draw.polygon(project_pts(cat["muzzle_cream"], cam), fill=rgba(COL_CREAM_BRIGHT, w_body * 0.92))
                rim_s = project_pts(cat["dorsal_rim"], cam)
                draw_ribbon(draw, rim_s, taper_widths(len(rim_s), 3.4 * z, 0.25, 0.25, 1.25), rgba(COL_CREAM_BRIGHT, w_body * 0.56))
                for pk, prx in (("paw_far", 14.5), ("paw_near", 16.0), ("paw_hind", 15.0)):
                    px, py = project_pt(*cat[pk], cam)
                    safe_ellipse(draw, px, py, prx * z, 7.6 * z, fill=rgba(COL_CREAM_BRIGHT, w_body * 0.95))
            if 0.0 < wash_prog < 1.0:
                # Sweeping nib position across the coat during ink-wash pass
                sw_u = wash_prog
                wx = lerp(-215.0, -345.0, sw_u) + math.sin(sw_u * 26.0) * 28.0
                wy = lerp(-68.0, 128.0, sw_u)
                active_pen_tip = project_pt(wx, wy, cam)

        # Calligraphic variable-width ink contours drawn stroke-by-stroke (4.05s - 5.56s)
        ink_list = cat["ink_strokes"]
        ink_prog_all = clamp((t - 4.05) / (5.56 - 4.05))
        n_ink = len(ink_list)
        for i, (pts, w, seed, st, et, mb) in enumerate(ink_list):
            p_i = clamp(ink_prog_all * n_ink - i)
            if p_i <= 0.002:
                continue
            sp = project_pts(pts, cam)
            ti = draw_ink_stroke(draw, sp, w * z, COL_SUMI, 0.98, p_i, seed=seed, start_t=st, end_t=et, mid_boost=mb)
            if 0.0 < p_i < 1.0 and ti is not None:
                active_pen_tip = ti[0]

        # Subtle cream tip highlight on bold inked tail
        if ink_prog_all > 0.96:
            tail_s = project_pts(cat["tail_curve"][-7:], cam)
            if len(tail_s) >= 2:
                draw_ribbon(draw, tail_s, taper_widths(len(tail_s), 5.6 * z, 0.35, 0.35, 1.0), rgba(COL_CREAM_BRIGHT, 0.80))

        # Eyes, nose, mouth & whisking whiskers (5.92s - 6.38s)
        face_a = smoothstep(5.40, 5.75, t)
        wh_prog = clamp((t - 5.96) / (6.38 - 5.96))
        w_tip = draw_seated_cat_eyes_face(draw, cat, cam, face_a, blink, eye_glow, wh_prog, wash_prog)
        if w_tip is not None:
            active_pen_tip = w_tip[0]

        # Delicate fresh wet-ink micro-splatters on bold tail flick & whisker flick
        if t >= 5.52:
            draw_ink_splatters(draw, project_pt(*cat["tail_curve"][-1], cam), t - 5.52, z * 0.72, seed=11, count=5, dir_rad=-0.8)
        if t >= 6.34:
            draw_ink_splatters(draw, project_pt(*cat["whiskers"][-1][-1], cam), t - 6.34, z * 0.55, seed=23, count=4, dir_rad=0.2)

        # Gold-collared ebony fountain pen animation (3.88s - 6.62s)
        if t <= 6.62:
            if t < 4.05:
                pass
            elif t <= 6.38:
                if active_pen_tip is None:
                    active_pen_tip = project_pt(*cat["whiskers"][-1][-1], cam)
                    pen_lift = 0.25
                draw_pen_tool(draw, active_pen_tip, 0.62 + 0.06 * math.cos(t * 11.0), lift=pen_lift, scale=0.92 * z, alpha=1.0)
            else:
                u = ease_in_cubic((t - 6.38) / 0.24)
                lp = project_pt(*cat["whiskers"][-1][-1], cam)
                tip = (lerp(lp[0], lp[0] + 280, u), lerp(lp[1], lp[1] + 220, u))
                draw_pen_tool(draw, tip, 0.62 - 0.14 * u, lift=u * 1.5, scale=0.92 * z, alpha=1.0 - u)

    elif 3.88 <= t < 4.05:
        u = ease_out_cubic((t - 3.88) / 0.17)
        first_ink = project_pt(*blueprint["ink_strokes"][0][0][0], cam)
        tip = (lerp(first_ink[0] + 220, first_ink[0], u), lerp(first_ink[1] + 180, first_ink[1], u))
        draw_pen_tool(draw, tip, 0.62, lift=1.0 - u, scale=0.92 * z, alpha=u)

    elif t >= 7.25:
        # 3. EXPLOSIVE LAUNCH across the spiral spine as camera plunges!
        u = clamp((t - 7.25) / (8.95 - 7.25))
        wx = lerp(-252.0, 290.0, u ** 0.92)
        wy = lerp(78.0, 22.0, u) - 185.0 * math.sin(math.pi * clamp(u * 1.05))
        # Kick-off shadow fading away from the empty graphite blueprint
        shx, shy = project_pt(wx, 148.0, cam)
        safe_ellipse(draw, shx, shy, lerp(78.0, 32.0, u) * z, 9.5 * z, fill=rgba((40, 32, 24), 0.22 * (1.0 - u)))
        # Fresh launch ink splatters bursting from the blueprint origin!
        draw_ink_splatters(draw, project_pt(-260.0, 142.0, cam), t - 7.25, z * 1.15, seed=77, count=9, dir_rad=-2.45)
        sx, sy = project_pt(wx, wy, cam)
        dt = 0.015
        u0, u1 = max(0.0, u - dt), min(1.0, u + dt)
        wx0 = lerp(-252.0, 290.0, u0 ** 0.92)
        wy0 = lerp(78.0, 22.0, u0) - 185.0 * math.sin(math.pi * clamp(u0 * 1.05))
        wx1 = lerp(-252.0, 290.0, u1 ** 0.92)
        wy1 = lerp(78.0, 22.0, u1) - 185.0 * math.sin(math.pi * clamp(u1 * 1.05))
        p0 = project_pt(wx0, wy0, cam)
        p1 = project_pt(wx1, wy1, cam)
        pitch = clamp(math.atan2(p1[1] - p0[1], max(1.0, p1[0] - p0[0])), -0.62, 0.55)
        # Scale swells heroically with the diving lens
        draw_leaping_cat(
            draw,
            sx,
            sy,
            scale=124.0 * z * (1.0 - 0.14 * u),
            phase=(0.06 + u * 1.12) % 1.0,
            pitch=pitch,
            stretch=1.12 + 0.08 * math.sin(math.pi * u),
            speed=1.45,
            tail_t=t,
            alpha=1.0,
            eye_glow=1.0,
        )

    draw_dust_motes(draw, assets["motes"], t, alpha=0.42, drift_x=-t * 14.0, gold_mix=0.25)
    return im


# ---------------------------------------------------------------------------
# Act V: Quiet Landing & Open Sketchbook Pull-Back (13.35s - 16.00s)
# ---------------------------------------------------------------------------
def render_closing_book_scene(t: float, assets: dict) -> Image.Image:
    im = assets["desk_pil"].copy()
    draw = ImageDraw.Draw(im, "RGBA")
    stamps = assets["stamps"]

    # Camera pulls smoothly back out to reveal the full sunlit open sketchbook
    u_cam = smootherstep(13.45, 14.95, t)
    cam = (
        lerp(148.0, 0.0, u_cam),
        lerp(-18.0, 2.0, u_cam),
        lerp(2.15, 0.99, u_cam),
        lerp(-1.4, 0.9, u_cam),
        lerp(0.32, 0.03, u_cam),
    )
    z = cam[2]

    # Subtle resting artist tools quietly flanking the sketchbook on the walnut desk
    if u_cam > 0.25:
        tool_a = smoothstep(0.25, 0.72, u_cam)
        draw_pencil_tool(draw, project_pt(-588.0, -90.0, cam), 1.48, lift=0.0, scale=0.68 * z, alpha=tool_a)
        draw_pen_tool(draw, project_pt(586.0, 75.0, cam), -1.66, lift=0.0, scale=0.68 * z, alpha=tool_a)

    draw_open_sketchbook(im, draw, cam, fan_open=0.0, sun_shift=math.sin(t * 0.45) + 0.25)

    # Left page: faded poetic echo of the crescent moon & golden constellations from the leap!
    draw_moon_margin_study(draw, (-262.0, -48.0), 78.0, cam, alpha=0.72, with_stars=True)
    title_a = smoothstep(14.62, 15.22, t)
    if title_a > 0.01:
        tx, ty = project_pt(-262.0, 148.0, cam)
        paste_stamp(im, stamps["title"], tx, ty, scale=0.66 * z, angle_deg=cam[3], alpha=0.88 * title_a)
        fx, fy = project_pt(-262.0, 194.0, cam)
        paste_stamp(im, stamps["folio14"], fx, fy, scale=0.68 * z, angle_deg=cam[3], alpha=0.66 * title_a)
    px, py = project_pt(465.0, -238.0, cam)
    paste_stamp(im, stamps["p14"], px, py, scale=0.74 * z, angle_deg=cam[3], alpha=0.58)

    # Soft faint ink trail landing arc on right page
    land_origin = (242.0, 146.0)
    land_scale = 160.0

    if t < 14.08:
        # Swooping down cleanly from upper-left across the spiral spine
        u = clamp((t - 13.35) / (14.08 - 13.35))
        wx = lerp(-175.0, 218.0, ease_out_cubic(u))
        wy = lerp(-128.0, 82.0, ease_in_cubic(u * 0.85 + 0.15)) - 42.0 * math.sin(math.pi * u)
        sx, sy = project_pt(wx, wy, cam)
        shx, shy = project_pt(wx, 148.0, cam)
        safe_ellipse(draw, shx, shy, lerp(42.0, 96.0, u) * z, 10.0 * z, fill=rgba((42, 34, 26), 0.22 * u))
        pitch = lerp(0.40, 0.14, u)
        draw_leaping_cat(
            draw,
            sx,
            sy,
            scale=122.0 * z,
            phase=lerp(0.36, 0.62, u),
            pitch=pitch,
            stretch=lerp(1.10, 0.94, u),
            speed=lerp(1.2, 0.55, u),
            tail_t=t,
            alpha=1.0,
            eye_glow=1.0,
        )
    else:
        # Cushioned landing settle -> serene seated pose -> peaceful slow blink!
        age = t - 14.08
        # Soft graphite dust puff & 3 tiny wet ink beads on touch-down
        if age < 0.75:
            pf = 1.0 - smoothstep(0.15, 0.75, age)
            for sgn in (-1.0, 1.0):
                dx_p = sgn * (36.0 + age * 115.0)
                px_d, py_d = project_pt(land_origin[0] + dx_p, land_origin[1] + 4.0 - age * 18.0, cam)
                safe_ellipse(draw, px_d, py_d, (16.0 + age * 28.0) * z, (6.0 + age * 9.0) * z, fill=rgba((168, 156, 134), 0.24 * pf))
        draw_ink_splatters(draw, project_pt(land_origin[0] + 48.0, land_origin[1] + 2.0, cam), age, z * 0.75, seed=91, count=4, dir_rad=-0.25)

        # Gentle damped spring cushion from low crouch into proud serene sit
        crouch = (1.0 - smootherstep(0.0, 0.62, age)) * 0.88
        head_look = -0.82 * smootherstep(0.45, 1.08, age)
        blink = math.sin(clamp((t - 15.04) / 0.26) * math.pi) if 15.04 <= t <= 15.30 else 0.0
        tail_ph = t * 1.85
        cat = build_seated_cat(
            land_origin, land_scale, crouch=crouch, ear_twitch=0.0, tail_phase=tail_ph, head_look=head_look
        )
        # Soft ground contact shadow
        gx, gy = project_pt(land_origin[0] - 12.0, land_origin[1] + 5.0, cam)
        safe_ellipse(draw, gx, gy, (94.0 + crouch * 18.0) * z, 11.0 * z, fill=rgba((42, 34, 26), 0.20))

        # Full rich tuxedo sumi-ink seated cat
        draw.polygon(project_pts(cat["body_sil"], cam), fill=rgba(COL_SUMI, 0.98))
        draw.polygon(project_pts(cat["head_sil"], cam), fill=rgba(COL_SUMI, 0.98))
        draw.polygon(project_pts(cat["inner_ear_l"], cam), fill=rgba(COL_CREAM, 0.56))
        draw.polygon(project_pts(cat["inner_ear_r"], cam), fill=rgba(COL_CREAM, 0.46))
        draw.polygon(project_pts(cat["chest_bib"], cam), fill=rgba(COL_CREAM_BRIGHT, 0.95))
        draw.polygon(project_pts(cat["muzzle_cream"], cam), fill=rgba(COL_CREAM_BRIGHT, 0.92))
        rim_s = project_pts(cat["dorsal_rim"], cam)
        draw_ribbon(draw, rim_s, taper_widths(len(rim_s), 3.2 * z, 0.25, 0.25, 1.25), rgba(COL_CREAM_BRIGHT, 0.56))
        for pk, prx in (("paw_far", 14.5), ("paw_near", 16.0), ("paw_hind", 15.0)):
            px_p, py_p = project_pt(*cat[pk], cam)
            safe_ellipse(draw, px_p, py_p, prx * z, 7.6 * z, fill=rgba(COL_CREAM_BRIGHT, 0.95))
        for pts, w, seed, st, et, mb in cat["ink_strokes"]:
            draw_ink_stroke(draw, project_pts(pts, cam), w * z, COL_SUMI, 0.98, 1.0, seed=seed, start_t=st, end_t=et, mid_boost=mb)
        tail_s = project_pts(cat["tail_curve"][-7:], cam)
        if len(tail_s) >= 2:
            draw_ribbon(draw, tail_s, taper_widths(len(tail_s), 5.6 * z, 0.35, 0.35, 1.0), rgba(COL_CREAM_BRIGHT, 0.80))
        draw_seated_cat_eyes_face(draw, cat, cam, 1.0, blink, 1.0, 1.0, 1.0)

    # Traditional vermilion artist hanko seal stamping gently at bottom-right
    if t >= 15.02:
        su = clamp((t - 15.02) / 0.22)
        pop = lerp(1.30, 1.0, ease_out_cubic(su))
        sx_st, sy_st = project_pt(444.0, 212.0, cam)
        draw_vermilion_stamp(draw, sx_st, sy_st, size=34.0 * z * pop, alpha=ease_out_cubic(su))

    draw_dust_motes(draw, assets["motes"], t, alpha=0.45, drift_x=-t * 10.0, gold_mix=0.48)
    return im


def render_subframe(t: float, assets: dict) -> Image.Image:
    """Evaluate exact continuous scene state at timestamp t (in seconds)."""
    if t < 8.55:
        return render_opening_book_scene(t, assets)
    if t < 9.03:
        u = (t - 8.55) / (9.03 - 8.55)
        return draw_peel_wipe(
            render_opening_book_scene(t, assets),
            render_interior_scene(t, assets),
            u,
        )
    if t < 13.35:
        return render_interior_scene(t, assets)
    if t < 13.78:
        u = (t - 13.35) / (13.78 - 13.35)
        return draw_peel_wipe(
            render_interior_scene(t, assets),
            render_closing_book_scene(t, assets),
            u,
        )
    return render_closing_book_scene(t, assets)


def shutter_params(t: float) -> tuple[int, float]:
    """Return (subframe_count, shutter_duration_sec) for adaptive true motion blur."""
    if t < 6.60:
        return 3, 0.50 / FPS
    if t < 7.20:
        return 5, 0.62 / FPS
    if t < 9.06:
        # High-velocity plunge & opening page wipe
        return 11, 0.90 / FPS
    if t < 13.80:
        # Brief razor-crisp poetic hang-time contrast at starry apex (t ~ 12.18s)
        apex = math.exp(-((t - 12.18) * 3.8) ** 2)
        n_sub = 7 if apex > 0.55 else (11 if (t > 13.30 or abs(t - 10.32) < 0.25 or abs(t - 11.58) < 0.25) else 9)
        sh = lerp(0.88, 0.44, apex) / FPS
        return n_sub, sh
    if t < 14.55:
        return 7, 0.72 / FPS
    return 2, 0.45 / FPS


# ---------------------------------------------------------------------------
# Stereo Soundtrack Synthesis (Warm Felt Piano + Synchronized Tactile Foley)
# ---------------------------------------------------------------------------
def fft_bandpass(sig: np.ndarray, sr: int, f_lo: float, f_hi: float) -> np.ndarray:
    n = len(sig)
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    lo_edge = max(10.0, f_lo * 0.55)
    hi_edge = min(sr * 0.49, f_hi * 1.45)
    hp = np.clip((freqs - lo_edge) / max(1.0, f_lo - lo_edge), 0.0, 1.0)
    lp = np.clip((hi_edge - freqs) / max(1.0, hi_edge - f_hi), 0.0, 1.0)
    mask = 0.5 * (1.0 - np.cos(math.pi * hp)) * 0.5 * (1.0 - np.cos(math.pi * lp))
    return np.fft.irfft(spec * mask, n=n).astype(np.float32)


def add_felt_piano_note(
    L: np.ndarray,
    R: np.ndarray,
    t_sec: float,
    midi: float,
    dur: float,
    vel: float,
    rng: np.random.Generator,
) -> None:
    i0 = int(round(t_sec * SR))
    if i0 >= N_SAMPLES:
        return
    m = int(round(max(0.25, dur) * SR))
    i1 = min(N_SAMPLES, i0 + m)
    k_len = i1 - i0
    if k_len <= 0:
        return
    t = np.arange(k_len, dtype=np.float32) * (1.0 / SR)
    f0 = 440.0 * (2.0 ** ((midi - 69.0) / 12.0))
    # Gentle felt attack (soft hammer cushion) + long natural string decay
    atk = 1.0 - np.exp(-t / 0.011)
    rel_env = np.where(t < dur * 0.78, 1.0, np.exp(-(t - dur * 0.78) / max(0.08, dur * 0.22)))
    base_decay = max(0.55, 2.35 * (261.6 / max(70.0, f0)) ** 0.45)

    # Warm felt-piano harmonic partials with subtle string inharmonicity
    tone = np.zeros(k_len, dtype=np.float32)
    weights = (1.00, 0.42, 0.16, 0.065, 0.025, 0.010)
    for k, w in enumerate(weights, start=1):
        fk = f0 * k * math.sqrt(1.0 + 0.00018 * k * k)
        if fk > SR * 0.44:
            break
        dk = base_decay / (k ** 1.25)
        tone += (w * np.sin(math.tau * fk * t) * np.exp(-t / dk)).astype(np.float32)
    # Subtle warm unison detune for rich acoustic bloom
    tone += (0.14 * np.sin(math.tau * (f0 * 1.0014) * t) * np.exp(-t / (base_decay * 0.85))).astype(np.float32)

    # Soft low-passed wooden felt hammer thump (first ~24ms)
    th_len = min(k_len, int(0.028 * SR))
    thump = rng.normal(0.0, 1.0, th_len).astype(np.float32) * np.exp(
        -np.arange(th_len, dtype=np.float32) / (0.0045 * SR)
    )
    tone[:th_len] += 0.055 * np.convolve(thump, np.ones(14, dtype=np.float32) / 14.0, mode="same")

    sig = (tone * atk * rel_env * vel * 0.19).astype(np.float32)
    # Natural pianist-perspective stereo pan (low slightly left, high slightly right)
    pan = clamp((midi - 60.0) / 36.0, -1.0, 1.0) * 0.42
    gl = math.cos((pan + 1.0) * math.pi * 0.25)
    gr = math.sin((pan + 1.0) * math.pi * 0.25)
    L[i0:i1] += sig * gl
    R[i0:i1] += sig * gr


def add_warm_pad(
    L: np.ndarray, R: np.ndarray, t0: float, t1: float, midis: list[float], amp: float
) -> None:
    i0 = max(0, int(round(t0 * SR)))
    i1 = min(N_SAMPLES, int(round(t1 * SR)))
    n = i1 - i0
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float32) * (1.0 / SR)
    u = t / max(1e-4, t1 - t0)
    env = np.sin(np.clip(u, 0.0, 1.0) * math.pi) ** 1.35
    sl = np.zeros(n, dtype=np.float32)
    sr_b = np.zeros(n, dtype=np.float32)
    for idx, m in enumerate(midis):
        f = 440.0 * (2.0 ** ((m - 69.0) / 12.0))
        sl += np.sin(math.tau * f * 0.9985 * t + idx) + 0.22 * np.sin(math.tau * f * 2.0 * t)
        sr_b += np.sin(math.tau * f * 1.0015 * t + idx * 1.7) + 0.22 * np.sin(math.tau * f * 2.002 * t)
    k = amp / max(1, len(midis))
    L[i0:i1] += (sl * env * k).astype(np.float32)
    R[i0:i1] += (sr_b * env * k).astype(np.float32)


def add_page_flutter(
    L: np.ndarray, R: np.ndarray, t_mid: float, dur: float, amp: float, rng: np.random.Generator
) -> None:
    n = int(round(dur * SR))
    i0 = int(round((t_mid - dur * 0.5) * SR))
    if i0 + n <= 0 or i0 >= N_SAMPLES or n < 32:
        return
    raw = rng.normal(0.0, 1.0, n).astype(np.float32)
    crisp = fft_bandpass(raw, SR, 850.0, 3900.0)
    thump = fft_bandpass(raw, SR, 120.0, 380.0)
    u = np.linspace(0.0, 1.0, n, dtype=np.float32)
    env = (np.sin(math.pi * u) ** 1.6) * (0.68 + 0.32 * np.sin(u * 26.0))
    sig = (crisp * 0.72 + thump * 1.05) * env * amp
    # Stereo sweep from right (+0.58) to left (-0.58) matching the turning page!
    pan = np.linspace(0.58, -0.58, n, dtype=np.float32)
    gl = np.cos((pan + 1.0) * (math.pi * 0.25))
    gr = np.sin((pan + 1.0) * (math.pi * 0.25))
    s0 = max(0, -i0)
    d0 = max(0, i0)
    cnt = min(n - s0, N_SAMPLES - d0)
    if cnt > 0:
        L[d0:d0 + cnt] += (sig[s0:s0 + cnt] * gl[s0:s0 + cnt]).astype(np.float32)
        R[d0:d0 + cnt] += (sig[s0:s0 + cnt] * gr[s0:s0 + cnt]).astype(np.float32)


def apply_stereo_reverb(L: np.ndarray, R: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    wet_l = np.zeros_like(L)
    wet_r = np.zeros_like(R)
    taps = [
        (0.037, 0.24, True),
        (0.059, 0.20, False),
        (0.089, 0.16, True),
        (0.127, 0.13, False),
        (0.173, 0.10, True),
        (0.229, 0.08, False),
        (0.307, 0.055, True),
        (0.397, 0.038, False),
    ]
    for delay_s, gain, cross in taps:
        d = int(round(delay_s * SR))
        if d >= N_SAMPLES:
            continue
        if cross:
            wet_l[d:] += R[:-d] * gain
            wet_r[d:] += L[:-d] * gain
        else:
            wet_l[d:] += L[:-d] * gain
            wet_r[d:] += R[:-d] * gain
    # Warm hall low-pass damping on reverb tail
    wet_l = fft_bandpass(wet_l, SR, 80.0, 3200.0)
    wet_r = fft_bandpass(wet_r, SR, 80.0, 3200.0)
    return L + wet_l * 0.56, R + wet_r * 0.56


def synthesize_soundtrack(wav_path: Path) -> None:
    rng = np.random.default_rng(108)
    L_p = np.zeros(N_SAMPLES, dtype=np.float32)
    R_p = np.zeros(N_SAMPLES, dtype=np.float32)

    # Poetic felt-piano score in F major / D minor (t_sec, midi, dur, vel)
    notes = [
        # Act I (0.0 - 4.0s): delicate sparse sketchbook waltz (Fmaj9 -> Dm9)
        (0.12, 53, 2.5, 0.44), (0.58, 60, 2.0, 0.36), (1.04, 64, 2.1, 0.34), (1.48, 69, 2.2, 0.40),
        (2.05, 50, 2.5, 0.44), (2.52, 57, 2.0, 0.36), (2.98, 60, 2.0, 0.34), (3.44, 67, 2.0, 0.38),
        (3.78, 65, 1.8, 0.34),
        # Act II (4.0 - 7.2s): deepening warm inking melody (Bbmaj7 -> C6/9)
        (4.10, 46, 2.5, 0.50), (4.42, 53, 2.1, 0.38), (4.76, 57, 2.0, 0.40), (5.10, 62, 2.1, 0.48),
        (5.48, 65, 1.9, 0.45),
        (5.76, 48, 2.2, 0.50), (6.06, 55, 1.9, 0.40), (6.36, 62, 1.9, 0.46),
        # Awakening crystalline eye-gleam harmonic chime (6.66s)
        (6.66, 81, 1.8, 0.42), (6.72, 88, 1.6, 0.24),
        # Act III (7.2 - 9.2s): surging bloom & rising arpeggio into the sketchbook
        (7.24, 41, 3.0, 0.72), (7.28, 53, 2.6, 0.56), (7.40, 60, 2.2, 0.52),
        (7.56, 64, 2.0, 0.52), (7.74, 67, 2.0, 0.54), (7.94, 69, 2.1, 0.60),
        (8.16, 72, 2.2, 0.64), (8.48, 76, 2.2, 0.62), (8.82, 74, 1.9, 0.54),
        # Act IV (9.2 - 13.8s): joyful rippling leaps across the turning pages
        # Bbmaj7 (Meadow & Reeds)
        (9.18, 46, 2.1, 0.66), (9.38, 53, 1.6, 0.46), (9.58, 57, 1.5, 0.48),
        (9.78, 62, 1.6, 0.56), (9.98, 69, 1.7, 0.60), (10.16, 65, 1.4, 0.48),
        # C9sus4 -> C (Crescent Moon Rooftop Vault)
        (10.36, 48, 2.1, 0.68), (10.56, 55, 1.5, 0.48), (10.76, 62, 1.5, 0.52),
        (10.96, 67, 1.6, 0.62), (11.16, 72, 1.8, 0.66), (11.36, 76, 1.6, 0.60),
        # Dm9 (Heroic Starry Compass Apex around 12.18s!)
        (11.58, 50, 2.4, 0.70), (11.78, 57, 1.9, 0.50), (11.98, 64, 1.9, 0.54),
        (12.14, 77, 2.2, 0.70), (12.22, 81, 2.2, 0.46), (12.46, 76, 1.7, 0.58), (12.66, 72, 1.6, 0.52),
        # Gm9 -> C7sus4 (Cascading Descent)
        (12.84, 43, 1.8, 0.60), (13.02, 50, 1.4, 0.46), (13.20, 57, 1.4, 0.48),
        (13.38, 65, 1.4, 0.52), (13.56, 48, 1.8, 0.54), (13.72, 62, 1.4, 0.46),
        # Act V (13.8 - 16.0s): tender resting Fmaj9 cadence
        (14.04, 41, 2.8, 0.58), (14.08, 53, 2.6, 0.48), (14.13, 60, 2.5, 0.46),
        (14.18, 64, 2.4, 0.44), (14.23, 69, 2.4, 0.52),
        (14.72, 67, 1.8, 0.42), (15.10, 65, 2.0, 0.44), (15.15, 72, 2.0, 0.34),
    ]
    for ts, midi, dur, vel in notes:
        add_felt_piano_note(L_p, R_p, ts, midi, dur, vel, rng)

    # Velvety low warm shimmer pad floating softly inside the notebook world
    add_warm_pad(L_p, R_p, 7.20, 10.60, [53, 60, 64, 69], 0.085)
    add_warm_pad(L_p, R_p, 10.10, 14.35, [50, 57, 62, 69, 72], 0.095)

    # Hall reverb on musical bed
    L, R = apply_stereo_reverb(L_p, R_p)

    # 1. Tactile graphite pencil scratches (0.22s - 3.92s, panned slightly left)
    p_noise = rng.normal(0.0, 1.0, N_SAMPLES).astype(np.float32)
    graphite_tex = fft_bandpass(p_noise, SR, 1300.0, 4700.0)
    paper_rub = fft_bandpass(p_noise, SR, 480.0, 1300.0)
    t_arr = np.arange(N_SAMPLES, dtype=np.float32) * (1.0 / SR)

    p_env = np.zeros(N_SAMPLES, dtype=np.float32)
    # Construction & contour rhythmic strokes (0.22 - 2.84s)
    m_c = (t_arr >= 0.22) & (t_arr <= 2.84)
    tc = t_arr[m_c]
    stroke_pulse = np.clip(np.sin(tc * 11.2) * 0.55 + 0.52, 0.0, 1.0) ** 1.4
    p_env[m_c] = stroke_pulse * (0.42 + 0.35 * np.sin(tc * 3.1) ** 2) * 0.14
    # Quick diagonal cross-hatching zig-zags (2.84 - 3.92s)
    m_h = (t_arr >= 2.84) & (t_arr <= 3.92)
    th = t_arr[m_h]
    hatch_zig = np.abs(np.sin(th * 34.0)) ** 1.8
    p_env[m_h] = hatch_zig * 0.18

    pencil_sig = (graphite_tex * 0.85 + paper_rub * 0.55) * p_env
    L += pencil_sig * 0.80
    R += pencil_sig * 0.58

    # 2. Fountain-pen metallic nib glide (4.05s - 6.38s)
    nib_tex = fft_bandpass(rng.normal(0.0, 1.0, N_SAMPLES).astype(np.float32), SR, 2300.0, 6200.0)
    n_env = np.zeros(N_SAMPLES, dtype=np.float32)
    m_i = (t_arr >= 4.05) & (t_arr <= 6.38)
    ti = t_arr[m_i]
    n_env[m_i] = (np.clip(np.sin(ti * 8.6) * 0.5 + 0.55, 0.0, 1.0) ** 1.3) * 0.095
    ink_sig = (nib_tex * 0.72 + paper_rub * 0.40) * n_env
    L += ink_sig * 0.76
    R += ink_sig * 0.64

    # 3. Plunging air whoosh into the open spiral sketchbook (7.18s - 9.00s)
    w_raw = rng.normal(0.0, 1.0, N_SAMPLES).astype(np.float32)
    w_lo = fft_bandpass(w_raw, SR, 110.0, 420.0)
    w_mid = fft_bandpass(w_raw, SR, 380.0, 1450.0)
    m_w = (t_arr >= 7.18) & (t_arr <= 9.02)
    uw = (t_arr[m_w] - 7.18) / (9.02 - 7.18)
    w_env = (np.sin(math.pi * uw) ** 1.45) * 0.24
    whoosh = (w_lo[m_w] * (1.1 - 0.5 * uw) + w_mid[m_w] * (0.3 + 0.7 * uw)) * w_env
    L[m_w] += whoosh * 0.72
    R[m_w] += whoosh * 0.74

    # 4. Crisp 3D turning-page flutters panning right-to-left
    for t_mid, dur, amp in (
        (8.78, 0.52, 0.28),
        (10.30, 0.56, 0.24),
        (11.56, 0.56, 0.25),
        (12.80, 0.54, 0.24),
        (13.56, 0.48, 0.26),
    ):
        add_page_flutter(L, R, t_mid, dur, amp, rng)

    # 5. Soft feline paw touch-down thud (14.08s)
    i_ld = int(round(14.08 * SR))
    m_ld = min(int(0.11 * SR), N_SAMPLES - i_ld)
    if m_ld > 0:
        tl = np.arange(m_ld, dtype=np.float32) * (1.0 / SR)
        thud = np.sin(math.tau * (128.0 * np.exp(-tl * 12.0)) * tl) * np.exp(-tl / 0.026) * 0.16
        L[i_ld:i_ld + m_ld] += thud * 0.62
        R[i_ld:i_ld + m_ld] += thud * 0.78

    # 6. Delicate wooden vermilion stamp tap (15.04s)
    i_st = int(round(15.04 * SR))
    m_st = min(int(0.06 * SR), N_SAMPLES - i_st)
    if m_st > 0:
        ts_a = np.arange(m_st, dtype=np.float32) * (1.0 / SR)
        tap = np.sin(math.tau * 390.0 * ts_a) * np.exp(-ts_a / 0.011) * 0.10
        L[i_st:i_st + m_st] += tap * 0.52
        R[i_st:i_st + m_st] += tap * 0.85

    # Subtle warm afternoon studio air room tone
    air = fft_bandpass(rng.normal(0.0, 1.0, N_SAMPLES).astype(np.float32), SR, 140.0, 900.0) * 0.0022
    L += air
    R += np.roll(air, 173)

    # Soft-clip mastering limiter, normalize to -1.1 dBFS, smooth fade-in/out
    L = np.tanh(L * 1.15) / math.tanh(1.15)
    R = np.tanh(R * 1.15) / math.tanh(1.15)
    peak = float(max(np.max(np.abs(L)), np.max(np.abs(R)), 1e-6))
    gain = 0.88 / peak
    L *= gain
    R *= gain

    fi = int(0.06 * SR)
    fo = int(0.55 * SR)
    L[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    R[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    fade_o = np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 1.6
    L[-fo:] *= fade_o
    R[-fo:] *= fade_o

    stereo = np.empty(N_SAMPLES * 2, dtype=np.int16)
    stereo[0::2] = np.clip(np.round(L * 32767.0), -32768, 32767).astype(np.int16)
    stereo[1::2] = np.clip(np.round(R * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(stereo.tobytes())


# ---------------------------------------------------------------------------
# Main Render Pipeline (Pipes Raw RGB24 Directly to FFmpeg Stdin)
# ---------------------------------------------------------------------------
def main() -> None:
    ffmpeg_bin = "/opt/homebrew/bin/ffmpeg"
    if not Path(ffmpeg_bin).is_file():
        found = shutil.which("ffmpeg")
        if not found:
            raise FileNotFoundError("Could not find /opt/homebrew/bin/ffmpeg or ffmpeg on PATH.")
        ffmpeg_bin = found

    print("Precomputing cold-press paper & desk textures...", flush=True)
    assets = build_assets()
    vig = assets["vig"]
    tooth_a = assets["tooth_a"]
    tooth_b = assets["tooth_b"]
    grains = assets["grains"]

    accum = np.empty((H, W, 3), dtype=np.float32)
    tmp = np.empty((H, W, 3), dtype=np.float32)
    bg_umber = np.array([18.0, 13.0, 9.0], dtype=np.float32)

    with tempfile.TemporaryDirectory(prefix="sketchbook_audio_") as td:
        wav_path = Path(td) / "soundtrack.wav"
        print("Synthesizing stereo felt-piano & foley soundtrack...", flush=True)
        synthesize_soundtrack(wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-nostats",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(wav_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SR),
            "-ac", "2",
            "-shortest",
            str(OUT_PATH),
        ]
        print(f"Rendering {N_FRAMES} frames ({W}x{H} @ {FPS} fps) to {OUT_PATH}...", flush=True)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stderr is not None

        try:
            for f in range(N_FRAMES):
                t_center = (f + 0.5) / FPS
                n_sub, sh_dur = shutter_params(t_center)

                # Smooth optical raised-cosine shutter weights normalized to 1.0
                if n_sub == 1:
                    offsets = [0.0]
                    weights = [1.0]
                else:
                    raw_w = [
                        0.28 + 0.72 * (math.sin(math.pi * (i + 0.5) / n_sub) ** 0.55)
                        for i in range(n_sub)
                    ]
                    w_sum = sum(raw_w)
                    weights = [w / w_sum for w in raw_w]
                    offsets = [(((i + 0.5) / n_sub) - 0.5) * sh_dur for i in range(n_sub)]

                # Linear-light (gamma 2.0) subframe accumulation for true optical motion blur
                accum.fill(0.0)
                for off, w in zip(offsets, weights):
                    ts = clamp(t_center + off, 0.0, DURATION - 1e-5)
                    sub_im = render_subframe(ts, assets)
                    np.copyto(tmp, np.asarray(sub_im))
                    tmp *= tmp
                    tmp *= np.float32(w)
                    accum += tmp

                np.clip(accum, 0.0, 65025.0, out=accum)
                np.sqrt(accum, out=accum)

                # Archival 12fps subtle cold-press paper tooth + vignette + micro film grain
                tooth = tooth_a if ((f // 2) % 2 == 0) else tooth_b
                accum *= tooth[:, :, None]
                accum *= vig[:, :, None]
                accum += grains[f & 3][:, :, None]

                # Gentle poetic fade-in (0.0-0.42s) & warm espresso fade-out (15.48-16.0s)
                fade = smoothstep(0.0, 0.42, t_center) * (1.0 - smoothstep(15.48, 15.98, t_center))
                if fade < 0.999:
                    ff = np.float32(fade)
                    accum *= ff
                    accum += bg_umber * np.float32(1.0 - fade)

                frame_u8 = np.clip(accum, 0.0, 255.0).astype(np.uint8)
                proc.stdin.write(frame_u8.tobytes())

                if (f + 1) % 48 == 0 or f == N_FRAMES - 1:
                    print(f"  frame {f + 1:3d}/{N_FRAMES}  (t={t_center:5.2f}s, subframes={n_sub:2d})", flush=True)
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

        err_bytes = proc.stderr.read()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg failed (exit {rc}): {err_bytes.decode('utf-8', 'replace')}")

    size_mb = OUT_PATH.stat().st_size / (1024.0 * 1024.0)
    print(f"Done: {OUT_PATH} ({size_mb:.2f} MB)", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
