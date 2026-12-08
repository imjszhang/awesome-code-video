#!/usr/bin/env python3
"""Procedural 16-second 1280x720@30fps short film: Rorschach inkblot study.

Pure Python stdlib + NumPy + Pillow + /opt/homebrew/bin/ffmpeg (raw RGB24 pipe,
no PNG temp files). Writes `output.mp4` beside this script with H.264 yuv420p
video and synthesized stereo AAC ambient cello, chime, and drop-foley audio.
"""
from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Film & audio parameters
# ---------------------------------------------------------------------------
W, H = 1280, 720
FPS = 30
DURATION = 16.0
N_FRAMES = int(round(DURATION * FPS))  # 480 frames
SR = 44100
N_AUDIO = int(round(DURATION * SR))

CX = (W - 1) * 0.5
CY = 338.0
SCALE = 342.0

T_PINCH = 1.12      # Pendant ink drop pinches off glass pipette
T_IMP = 2.35        # Main ink drop impacts archival paper
T_SAT_START = 1.14  # Trailing micro-satellite droplet born from filament
T_SAT_IMP = 2.66    # Trailing micro-satellite strikes expanding pool

FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"
SEED = 4207

MAC_SERIF_FONTS = (
    "/System/Library/Fonts/Supplemental/Baskerville.ttc",
    "/System/Library/Fonts/Supplemental/Didot.ttc",
    "/System/Library/Fonts/Palatino.ttc",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/System/Library/Fonts/Times.ttc",
    "/System/Library/Fonts/NewYork.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


# ---------------------------------------------------------------------------
# Vectorized math & procedural noise helpers
# ---------------------------------------------------------------------------
def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32, copy=False)


def smoothstep_f(e0: float, e1: float, x: float) -> float:
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def smin(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0.0, 1.0)
    return (b * (1.0 - h) + a * h - k * h * (1.0 - h)).astype(np.float32, copy=False)


def smax(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return -smin(-a, -b, k)


def box_blur3(a: np.ndarray) -> np.ndarray:
    """Fast 3x3 binomial Gaussian blur for silky specular normals."""
    out = a.copy()
    out[1:-1, 1:-1] = (
        a[1:-1, 1:-1] * 4.0
        + (a[1:-1, :-2] + a[1:-1, 2:] + a[:-2, 1:-1] + a[2:, 1:-1]) * 2.0
        + (a[:-2, :-2] + a[:-2, 2:] + a[2:, :-2] + a[2:, 2:])
    ) * np.float32(1.0 / 16.0)
    return out


def fft_noise(
    h: int,
    w: int,
    rng: np.random.Generator,
    f_min: float,
    f_max: float,
    beta: float = 1.5,
) -> np.ndarray:
    """Isotropic bandpassed spectral noise normalized to zero mean, unit std."""
    white = rng.standard_normal((h, w)).astype(np.float32)
    spec = np.fft.rfft2(white)
    fy = np.fft.fftfreq(h).astype(np.float32)[:, None] * float(h)
    fx = np.fft.rfftfreq(w).astype(np.float32)[None, :] * float(h)
    fr = np.sqrt(fx * fx + fy * fy)
    if f_min > 0.0:
        lo = smoothstep(f_min * 0.55, f_min, fr)
    else:
        lo = np.where(fr > 0.0, 1.0, 0.0).astype(np.float32)
    hi = 1.0 - smoothstep(f_max, f_max * 1.45, fr)
    amp = (lo * hi) / (np.maximum(fr, 1.0) ** beta)
    amp[0, 0] = 0.0
    out = np.fft.irfft2(spec * amp, s=(h, w)).astype(np.float32)
    return out / (float(out.std()) + 1e-6)


def sym_noise(
    h: int,
    w: int,
    rng: np.random.Generator,
    f_min: float,
    f_max: float,
    beta: float = 1.5,
) -> np.ndarray:
    """Smooth C-infinity bilaterally symmetric spectral noise across x = CX."""
    n = fft_noise(h, w, rng, f_min, f_max, beta)
    s = 0.5 * (n + n[:, ::-1])
    return s / (float(s.std()) + 1e-6)


def sample_bilinear(field: np.ndarray, px: np.ndarray, py: np.ndarray) -> np.ndarray:
    """Vectorized bilinear lookup with strict index bounds."""
    h, w = field.shape
    px_c = np.clip(px, 0.0, float(w) - 1.002)
    py_c = np.clip(py, 0.0, float(h) - 1.002)
    x0 = np.clip(px_c.astype(np.int32), 0, w - 2)
    y0 = np.clip(py_c.astype(np.int32), 0, h - 2)
    fx = (px_c - x0).astype(np.float32, copy=False)
    fy = (py_c - y0).astype(np.float32, copy=False)
    v00 = field[y0, x0]
    v10 = field[y0, x0 + 1]
    v01 = field[y0 + 1, x0]
    v11 = field[y0 + 1, x0 + 1]
    return (v00 * (1.0 - fx) + v10 * fx) * (1.0 - fy) + (
        v01 * (1.0 - fx) + v11 * fx
    ) * fy


def capsule_field(
    x: np.ndarray,
    y: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    r0: float,
    r1: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Signed tapered capsule field (>0 inside), distance to spine, and param s."""
    vx = x1 - x0
    vy = y1 - y0
    len2 = vx * vx + vy * vy
    if len2 < 1e-8:
        s = np.zeros_like(x, dtype=np.float32)
        dx = x - x0
        dy = y - y0
    else:
        s = np.clip(((x - x0) * vx + (y - y0) * vy) / len2, 0.0, 1.0).astype(np.float32)
        dx = x - (x0 + vx * s)
        dy = y - (y0 + vy * s)
    d = np.sqrt(dx * dx + dy * dy + 1e-8).astype(np.float32)
    r = (r0 + (r1 - r0) * s).astype(np.float32)
    return r - d, d, s


def central_grad(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:-1] = a[:, 2:] - a[:, :-2]
    gy[1:-1, :] = a[2:, :] - a[:-2, :]
    return gx, gy


# ---------------------------------------------------------------------------
# Typography overlays (verified macOS system serif fonts)
# ---------------------------------------------------------------------------
def load_serif_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for fpath in MAC_SERIF_FONTS:
        if Path(fpath).exists():
            try:
                return ImageFont.truetype(fpath, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def glyph_advance(draw: ImageDraw.ImageDraw, ch: str, font) -> float:
    if hasattr(draw, "textlength"):
        return float(draw.textlength(ch, font=font))
    bb = draw.textbbox((0, 0), ch, font=font)
    return float(max(bb[2] - bb[0], 5))


def draw_tracked_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    text: str,
    font,
    tracking: float,
    fill: int = 255,
) -> None:
    advs = [glyph_advance(draw, ch, font) for ch in text]
    total = sum(advs) + tracking * max(0, len(text) - 1)
    x = cx - total * 0.5
    for ch, adv in zip(text, advs):
        draw.text((x, y), ch, font=font, fill=fill)
        x += adv + tracking


def build_text_overlays() -> dict[str, np.ndarray]:
    """Pre-rasterize subtle museum plate typography onto float32 alpha masks."""
    f_open = load_serif_font(12)
    f_title = load_serif_font(17)
    f_sub = load_serif_font(10)

    # Opening whisper caption
    im_open = Image.new("L", (W, H), 0)
    d_open = ImageDraw.Draw(im_open)
    draw_tracked_centered(d_open, CX, 636, "A STUDY IN SYMMETRY", f_open, 5.2, 255)

    # Closing Plate I title + delicate hairline rule
    im_title = Image.new("L", (W, H), 0)
    d_title = ImageDraw.Draw(im_title)
    d_title.line([(int(CX) - 34, 629), (int(CX) + 34, 629)], fill=145, width=1)
    draw_tracked_centered(d_title, CX, 638, "PLATE I", f_title, 7.5, 255)

    # Closing subtitle & upper-right folio index
    im_sub = Image.new("L", (W, H), 0)
    d_sub = ImageDraw.Draw(im_sub)
    draw_tracked_centered(
        d_sub, CX, 661, "RORSCHACH  ·  INDIGO ON COLD-PRESS RAG", f_sub, 3.4, 255
    )
    draw_tracked_centered(d_sub, 1168, 52, "FIG. 01", f_sub, 2.8, 200)

    return {
        "open": np.asarray(im_open, dtype=np.float32) * (1.0 / 255.0),
        "title": np.asarray(im_title, dtype=np.float32) * (1.0 / 255.0),
        "sub": np.asarray(im_sub, dtype=np.float32) * (1.0 / 255.0),
    }


# ---------------------------------------------------------------------------
# Cold-press archival cotton-rag paper texture
# ---------------------------------------------------------------------------
def build_paper(rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Synthesize warm 300gsm cold-press rag paper with fibers, crease & plate mark."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    macro = fft_noise(H, W, rng, 0.8, 7.5, beta=1.7)
    tooth_mid = fft_noise(H, W, rng, 18.0, 95.0, beta=0.65)
    tooth_fine = fft_noise(H, W, rng, 85.0, 260.0, beta=0.35)
    # Rounded dimpled valleys characteristic of cold-press cotton rag
    tooth = (0.68 * np.tanh(tooth_mid * 0.95) + 0.42 * tooth_fine).astype(np.float32)
    tooth /= float(tooth.std()) + 1e-6

    # Microscopic cotton rag fibers drawn softly via Pillow
    fib_light = Image.new("L", (W, H), 0)
    fib_dark = Image.new("L", (W, H), 0)
    dl = ImageDraw.Draw(fib_light)
    dd = ImageDraw.Draw(fib_dark)
    for _ in range(720):
        x0 = float(rng.uniform(0, W))
        y0 = float(rng.uniform(0, H))
        ang = float(rng.uniform(0, 2.0 * math.pi))
        length = float(rng.uniform(9.0, 36.0))
        bend = float(rng.uniform(-5.5, 5.5))
        xm = x0 + math.cos(ang) * length * 0.5 - math.sin(ang) * bend
        ym = y0 + math.sin(ang) * length * 0.5 + math.cos(ang) * bend
        x1 = x0 + math.cos(ang) * length
        y1 = y0 + math.sin(ang) * length
        val = int(rng.integers(24, 92))
        drawer = dl if rng.random() < 0.54 else dd
        drawer.line([(x0, y0), (xm, ym), (x1, y1)], fill=val, width=1)

    # Sparse natural archival cotton flecks
    for _ in range(210):
        fx = float(rng.uniform(10, W - 10))
        fy = float(rng.uniform(10, H - 10))
        fr = float(rng.uniform(0.6, 1.5))
        dd.ellipse([fx - fr, fy - fr, fx + fr, fy + fr], fill=int(rng.integers(45, 130)))

    fl = np.asarray(fib_light.filter(ImageFilter.GaussianBlur(0.55)), dtype=np.float32) / 255.0
    fd = np.asarray(fib_dark.filter(ImageFilter.GaussianBlur(0.55)), dtype=np.float32) / 255.0
    fiber_relief = (fl - fd).astype(np.float32)

    # Subtle vertical center fold crease with organic handmade wander
    y_norm = np.linspace(0.0, 1.0, H, dtype=np.float32)
    wander = 1.15 * np.sin(y_norm * 13.0 + 0.7) + 0.55 * np.sin(y_norm * 31.0 + 2.1)
    dx_crease = xx - (CX + wander[:, None])
    crease_h = -np.exp(-0.5 * (dx_crease / 3.4) ** 2).astype(np.float32)
    crease_broad = -0.35 * np.exp(-0.5 * (dx_crease / 19.0) ** 2).astype(np.float32)

    # Blind-debossed rectangular archival plate impression
    px0, px1, py0, py1 = 62.0, W - 62.0, 36.0, H - 36.0
    in_x = smoothstep(px0 - 4.0, px0 + 4.0, xx) * (1.0 - smoothstep(px1 - 4.0, px1 + 4.0, xx))
    in_y = smoothstep(py0 - 4.0, py0 + 4.0, yy) * (1.0 - smoothstep(py1 - 4.0, py1 + 4.0, yy))
    plate_h = -0.55 * (in_x * in_y)

    # Base warm ivory-cream archival rag albedo
    base_rgb = np.empty((H, W, 3), dtype=np.float32)
    base_rgb[:, :, 0] = 0.946 + 0.012 * macro + 0.011 * tooth + 0.022 * fl - 0.042 * fd
    base_rgb[:, :, 1] = 0.919 + 0.011 * macro + 0.011 * tooth + 0.020 * fl - 0.046 * fd
    base_rgb[:, :, 2] = 0.864 + 0.013 * macro + 0.012 * tooth + 0.016 * fl - 0.052 * fd
    # Whisper of warm sepia aging in outer sheet deckle border
    outer_border = (1.0 - in_x * in_y).astype(np.float32)
    base_rgb[:, :, 0] -= 0.012 * outer_border
    base_rgb[:, :, 1] -= 0.015 * outer_border
    base_rgb[:, :, 2] -= 0.019 * outer_border

    # Paper surface micro-relief gradients for dynamic raking studio lighting
    h_paper = (
        0.55 * macro
        + 0.34 * tooth
        + 0.28 * fiber_relief
        + 1.35 * plate_h
    ).astype(np.float32)
    pgx, pgy = central_grad(h_paper)
    cgx, _ = central_grad(crease_h + crease_broad)

    # Soft studio vignette centered optically around (CX, CY)
    vx = (xx - CX) / (W * 0.58)
    vy = (yy - CY) / (H * 0.68)
    vig = np.clip(1.0 - 0.21 * (vx * vx + vy * vy) ** 1.15, 0.68, 1.0).astype(np.float32)

    return {
        "base_rgb": np.clip(base_rgb, 0.0, 1.0),
        "tooth": tooth,
        "fiber": fiber_relief,
        "pgx": pgx,
        "pgy": pgy,
        "cgx": cgx,
        "crease_ao": np.exp(-0.5 * (dx_crease / 5.5) ** 2).astype(np.float32),
        "vig": vig,
        "xx": xx,
        "yy": yy,
    }


# ---------------------------------------------------------------------------
# Sculpted Rorschach capillary geometry, domain warping & splatters
# ---------------------------------------------------------------------------
def build_rorschach_fields(
    paper: dict[str, np.ndarray], rng: np.random.Generator
) -> dict[str, np.ndarray | list]:
    """Precompute bilaterally symmetric Rorschach inkblot & capillary maps."""
    xx = paper["xx"]
    yy = paper["yy"]
    tooth = paper["tooth"]
    fiber = paper["fiber"]

    xn = (xx - CX) * np.float32(1.0 / SCALE)
    yn = (yy - CY) * np.float32(1.0 / SCALE)

    # C-infinity smooth bilateral mirror coordinate across vertical crease
    ax = (np.sqrt(xn * xn + 0.0028 * 0.0028) - 0.0028).astype(np.float32)
    rad_raw = np.sqrt(xn * xn + yn * yn + 1e-8).astype(np.float32)
    rad_sym = np.sqrt(ax * ax + yn * yn + 1e-8).astype(np.float32)
    ang_sym = np.arctan2(yn, ax + 1e-4).astype(np.float32)
    ang_raw = np.arctan2(yn, xn).astype(np.float32)

    # Symmetric & subtly asymmetric spectral noises for recursive domain warping
    w1x = sym_noise(H, W, rng, 1.5, 6.5, beta=1.7)
    w1y = sym_noise(H, W, rng, 1.5, 6.5, beta=1.7)
    w2x = sym_noise(H, W, rng, 6.0, 22.0, beta=1.35)
    w2y = sym_noise(H, W, rng, 6.0, 22.0, beta=1.35)
    asym_x = fft_noise(H, W, rng, 3.0, 18.0, beta=1.3)
    asym_y = fft_noise(H, W, rng, 3.0, 18.0, beta=1.3)

    # Zero-warp envelope right on crease keeps spine continuous without tearing
    crease_fade = smoothstep(0.0, 0.095, ax)
    asym_fade = smoothstep(0.0, 0.14, ax)

    # Stage 1 macro organic warp
    u1 = ax + 0.058 * w1x * crease_fade
    v1 = yn + 0.058 * w1y
    px1 = CX + u1 * SCALE
    py1 = CY + v1 * SCALE

    # Stage 2 recursive mid-scale fluid curl warp
    w2x_r = sample_bilinear(w2x, px1, py1)
    w2y_r = sample_bilinear(w2y, px1, py1)
    wx = u1 + (0.032 * w2x_r + 0.011 * asym_x * asym_fade) * crease_fade
    wy = v1 + 0.032 * w2y_r + 0.011 * asym_y * asym_fade
    px2 = CX + wx * SCALE
    py2 = CY + wy * SCALE

    # Iconic Rorschach Plate I skeleton in warped bilateral space (ax >= 0, Y down)
    # Tuple: (x0, y0, x1, y1, r0, r1, t_start, t_end)
    lobes = [
        # Central heart, upper thorax, narrow waist & tail needle
        (0.00,  0.00, 0.00,  0.00, 0.215, 0.215, 0.00, 0.07),
        (0.00, -0.02, 0.00, -0.34, 0.148, 0.096, 0.05, 0.28),
        (0.00,  0.05, 0.00,  0.39, 0.132, 0.082, 0.07, 0.34),
        (0.00,  0.39, 0.00,  0.61, 0.066, 0.019, 0.33, 0.62),
        # Crown brow, stag/moth antlers & outer fork tines
        (0.00, -0.31, 0.13, -0.44, 0.104, 0.064, 0.22, 0.42),
        (0.11, -0.42, 0.24, -0.58, 0.062, 0.037, 0.39, 0.59),
        (0.24, -0.58, 0.16, -0.72, 0.037, 0.018, 0.56, 0.76),
        (0.21, -0.55, 0.38, -0.66, 0.043, 0.017, 0.52, 0.74),
        # Primary sweeping bat/moth upper wings + crest spur + forked feather tip
        (0.09, -0.14, 0.43, -0.31, 0.184, 0.156, 0.09, 0.34),
        (0.43, -0.31, 0.83, -0.41, 0.155, 0.106, 0.31, 0.58),
        (0.83, -0.41, 1.14, -0.31, 0.101, 0.032, 0.55, 0.79),
        (0.66, -0.39, 0.90, -0.57, 0.068, 0.023, 0.49, 0.75),
        (0.99, -0.36, 1.19, -0.44, 0.038, 0.015, 0.64, 0.83),
        # Mid-wing secondary arch, outer fan & scalloped barb
        (0.17, -0.02, 0.58, -0.07, 0.154, 0.124, 0.14, 0.40),
        (0.58, -0.07, 0.95, -0.02, 0.118, 0.044, 0.37, 0.64),
        (0.76, -0.04, 1.04,  0.11, 0.052, 0.020, 0.53, 0.78),
        # Lower hip mantle, luna-moth hindwing, swallowtail & outer spur
        (0.11,  0.14, 0.41,  0.24, 0.136, 0.128, 0.16, 0.42),
        (0.41,  0.24, 0.69,  0.41, 0.124, 0.068, 0.39, 0.64),
        (0.56,  0.37, 0.44,  0.62, 0.066, 0.022, 0.54, 0.79),
        (0.67,  0.40, 0.87,  0.34, 0.050, 0.018, 0.59, 0.80),
        # Inner draped robe / twin figure legs
        (0.08,  0.28, 0.24,  0.50, 0.092, 0.050, 0.28, 0.55),
        (0.24,  0.50, 0.17,  0.65, 0.048, 0.019, 0.52, 0.76),
    ]

    d_base = np.full((H, W), -2.0, dtype=np.float32)
    t_arr = np.full((H, W), 2.5, dtype=np.float32)

    for x0, y0, x1, y1, r0, r1, ts, te in lobes:
        phi, dist, s = capsule_field(wx, wy, x0, y0, x1, y1, r0, r1)
        d_base = smax(d_base, phi, 0.068)
        ti = ts + (te - ts) * s + 0.56 * dist
        t_arr = smin(t_arr, ti, 0.055)

    # Multi-scale domain-warped capillary & dendritic veining noises
    n_mid = sample_bilinear(sym_noise(H, W, rng, 10.0, 36.0, beta=1.15), px2, py2)
    n_fine = sample_bilinear(sym_noise(H, W, rng, 34.0, 125.0, beta=0.85), px2, py2)
    n_fine_b = sample_bilinear(sym_noise(H, W, rng, 38.0, 130.0, beta=0.85), px1, py1)
    n_wash = sample_bilinear(sym_noise(H, W, rng, 4.5, 22.0, beta=1.25), px2, py2)
    n_vein1 = sample_bilinear(sym_noise(H, W, rng, 7.5, 32.0, beta=1.05), px2, py2)
    n_vein2 = sample_bilinear(sym_noise(H, W, rng, 20.0, 78.0, beta=0.90), px2, py2)

    # Saffman-Taylor radial harmonic viscous fingers (with bifurcating phase drift)
    finger_sym = (
        0.42 * np.cos(7.0 * ang_sym + 0.5)
        + 0.34 * np.cos(13.0 * ang_sym + 2.4 * rad_sym)
        + 0.26 * np.cos(21.0 * ang_sym - 3.1 * rad_sym + 0.8)
        + 0.18 * np.cos(33.0 * ang_sym + 3.8 * rad_sym)
        + 0.12 * np.cos(49.0 * ang_sym - 1.9 * rad_sym)
    ).astype(np.float32)
    finger_asym = (
        0.45 * np.cos(8.0 * ang_raw + 1.1)
        + 0.32 * np.cos(15.0 * ang_raw - 2.3 * rad_raw + 0.4)
        + 0.20 * np.cos(27.0 * ang_raw + 3.0 * rad_raw)
    ).astype(np.float32)

    # Fine ragged capillary wicking tightly localized near the ink boundary
    near_edge = np.exp(-np.maximum(0.0, -d_base) * 8.5).astype(np.float32)
    d_final = (
        d_base
        + (
            0.036 * np.tanh(n_mid * 0.78)
            + 0.021 * np.tanh(n_fine * 0.85)
            + 0.017 * finger_sym * smoothstep(0.14, 0.58, rad_sym)
            - 0.010 * np.tanh(tooth * 0.9)
            + 0.006 * fiber
        )
        * near_edge
    ).astype(np.float32)

    # Detached mirrored Rorschach satellite islands (added cleanly after macro noise)
    islands = [
        (0.51, -0.57, 0.038, 0.78),
        (0.60, -0.63, 0.021, 0.83),
        (1.25, -0.35, 0.028, 0.84),
        (1.32, -0.26, 0.016, 0.88),
        (1.13, -0.14, 0.024, 0.81),
        (1.11,  0.20, 0.020, 0.84),
        (0.81,  0.54, 0.032, 0.80),
        (0.73,  0.60, 0.017, 0.85),
        (0.32,  0.66, 0.022, 0.82),
        (0.06, -0.75, 0.018, 0.82),
        (0.29, -0.73, 0.016, 0.85),
    ]
    d_isl = np.full((H, W), -2.0, dtype=np.float32)
    for ix, iy, ir, it in islands:
        phi_i, dist_i, _ = capsule_field(wx, wy, ix, iy, ix, iy, ir, ir)
        phi_i += 0.0075 * np.tanh(n_fine * 0.9) - 0.004 * np.tanh(tooth)
        d_isl = np.maximum(d_isl, phi_i)
        ti = it + 0.55 * dist_i
        t_arr = smin(t_arr, ti, 0.035)
    d_final = smax(d_final, d_isl, 0.010)

    # Gentle containment frame so typography and debossed plate border stay pristine
    margin_x = 1.44 - np.abs(xn)
    margin_top = yn + 0.81
    margin_bot = 0.73 - yn
    bound_sdf = np.minimum(margin_x, np.minimum(margin_top, margin_bot))
    d_final = smin(d_final, bound_sdf, 0.04)

    # Pierced internal negative-space paper windows (famous Rorschach Plate I eyes)
    # Tuple: (cx, cy, rx, ry, angle_deg, depth_scale)
    voids = [
        (0.165, -0.225, 0.064, 0.041, -26.0, 0.115),  # Upper thoracic eyes
        (0.198,  0.055, 0.065, 0.038,  20.0, 0.110),  # Mid-rib windows
        (0.525, -0.210, 0.072, 0.037, -14.0, 0.105),  # Moth-wing ocelli
        (0.320,  0.145, 0.047, 0.029,  28.0, 0.095),  # Lower hip fenestrations
        (0.106,  0.252, 0.037, 0.049, -10.0, 0.095),  # Lower pelvis slits
        (0.000, -0.172, 0.022, 0.050,   0.0, 0.055),  # Delicate spine throat slit
    ]
    d_void = np.full((H, W), 1.0, dtype=np.float32)
    for vx, vy, rx, ry, deg, rsc in voids:
        ca = math.cos(math.radians(deg))
        sa = math.sin(math.radians(deg))
        dx = wx - vx
        dy = wy - vy
        ex = (dx * ca + dy * sa) / rx
        ey = (-dx * sa + dy * ca) / ry
        e = np.sqrt(ex * ex + ey * ey + 1e-6).astype(np.float32)
        v_sdf = (e - 1.0) * rsc + 0.011 * np.tanh(n_fine * 0.85) - 0.004 * tooth
        d_void = np.minimum(d_void, v_sdf)

    # Capillary arrival time modulated by dendritic rivers & paper valleys
    river_fast = (1.0 - np.abs(np.tanh(n_vein1 * 0.85))) ** 2
    t_arr = np.clip(
        t_arr
        - 0.068 * river_fast
        + 0.036 * np.tanh(n_mid * 0.8)
        - 0.020 * finger_sym * smoothstep(0.05, 0.45, rad_sym)
        + 0.016 * np.tanh(tooth * 0.9),
        0.0,
        1.10,
    ).astype(np.float32)

    # Peeled-paper ridged multifractal chiaroscuro veining
    ridge_lace = ((1.0 - np.minimum(np.abs(n_vein1) * 0.72, 1.0)) ** 2.6).astype(np.float32)
    ridge_pool = ((1.0 - np.minimum(np.abs(n_vein2) * 0.78, 1.0)) ** 3.2).astype(np.float32)
    terrace = (0.5 + 0.5 * np.sin(t_arr * 32.0 + 2.1 * n_mid)) ** 4

    # Ballistic radial micro-splatters (fly through air on impact, then wick into paper)
    d_splat = np.full((H, W), -1.0, dtype=np.float32)
    t_splat = np.full((H, W), 99.0, dtype=np.float32)
    airborne: list[tuple[float, float, float, float, float, float]] = []

    def stamp_dot(
        xc: float, yc: float, rad_px: float, elong: float, ang: float, t_land: float
    ) -> None:
        pad = int(math.ceil(rad_px * elong)) + 5
        x0, x1 = max(0, int(xc) - pad), min(W, int(xc) + pad + 1)
        y0, y1 = max(0, int(yc) - pad), min(H, int(yc) + pad + 1)
        if x1 <= x0 or y1 <= y0:
            return
        bx = xx[y0:y1, x0:x1] - xc
        by = yy[y0:y1, x0:x1] - yc
        ca, sa = math.cos(ang), math.sin(ang)
        lx = (bx * ca + by * sa) / (rad_px * elong)
        ly = (-bx * sa + by * ca) / rad_px
        sd = (1.0 - np.sqrt(lx * lx + ly * ly + 1e-6)) * (rad_px / SCALE)
        sd -= 0.0022 * tooth[y0:y1, x0:x1]
        cur = d_splat[y0:y1, x0:x1]
        better = sd > cur
        cur[better] = sd[better]
        t_cur = t_splat[y0:y1, x0:x1]
        t_cur[better] = np.minimum(t_cur[better], t_land)

    for i in range(34):
        ang = (i / 34.0) * 2.0 * math.pi + float(rng.uniform(-0.11, 0.11))
        r_land = float(rng.uniform(76.0, 295.0))
        t_land = T_IMP + float(rng.uniform(0.11, 0.62)) * (r_land / 220.0) ** 0.55
        rad_px = float(rng.uniform(1.3, 4.1)) * (1.15 - 0.35 * (r_land / 300.0))
        elong = float(rng.uniform(1.15, 2.15))
        tx = CX + math.cos(ang) * r_land
        ty = CY + math.sin(ang) * r_land
        if 85 < tx < W - 85 and 60 < ty < 600:
            stamp_dot(tx, ty, rad_px, elong, ang, t_land)
            airborne.append((ang, r_land, t_land, rad_px, elong, float(rng.uniform(28, 66))))

    # Mirrored delicate outer Rorschach spray droplets blooming during wing unfurl
    for _ in range(30):
        sax = float(rng.uniform(0.36, 1.36))
        sy = float(rng.uniform(-0.72, 0.67))
        # Favor perimeter clusters near wingtips, antlers & hindwings
        if sax < 0.85 and abs(sy) < 0.42:
            sax += 0.42
        rad_px = float(rng.uniform(1.2, 3.6))
        elong = float(rng.uniform(1.0, 1.55))
        ang = math.atan2(sy, sax) + float(rng.uniform(-0.35, 0.35))
        t_land = float(rng.uniform(7.4, 12.2))
        jx = float(rng.uniform(-2.0, 2.0))
        jy = float(rng.uniform(-2.0, 2.0))
        stamp_dot(CX + sax * SCALE, CY + sy * SCALE, rad_px, elong, ang, t_land)
        stamp_dot(
            CX - sax * SCALE + jx,
            CY + sy * SCALE + jy,
            rad_px * float(rng.uniform(0.90, 1.08)),
            elong,
            math.pi - ang,
            t_land + float(rng.uniform(-0.08, 0.08)),
        )

    return {
        "rad_raw": rad_raw,
        "rad_sym": rad_sym,
        "d_final": d_final,
        "d_void": d_void,
        "t_arr": t_arr,
        "finger_sym": finger_sym,
        "finger_asym": finger_asym,
        "n_fine": n_fine,
        "n_fine_b": n_fine_b,
        "n_wash": n_wash,
        "ridge_lace": ridge_lace,
        "ridge_pool": ridge_pool,
        "terrace": terrace.astype(np.float32),
        "d_splat": d_splat,
        "t_splat": t_splat,
        "airborne": airborne,
    }


# ---------------------------------------------------------------------------
# Analytic 3D glossy drop, hanging meniscus, glass tip & cast shadows
# ---------------------------------------------------------------------------
def draw_soft_shadow(
    rgb: np.ndarray,
    xc: float,
    yc: float,
    rx: float,
    ry: float,
    alpha: float,
) -> None:
    if alpha <= 1e-4:
        return
    pad_x = int(math.ceil(rx * 2.8)) + 2
    pad_y = int(math.ceil(ry * 2.8)) + 2
    x0, x1 = max(0, int(xc) - pad_x), min(W, int(xc) + pad_x + 1)
    y0, y1 = max(0, int(yc) - pad_y), min(H, int(yc) + pad_y + 1)
    if x1 <= x0 or y1 - y0 < 2:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    r2 = ((xx - xc) / rx) ** 2 + ((yy - yc) / ry) ** 2
    sh = alpha * np.exp(-0.95 * r2)
    # Warm-indigo tinted studio shadow
    tint = np.array([1.0, 0.99, 0.94], dtype=np.float32)[None, None, :]
    rgb[y0:y1, x0:x1] *= 1.0 - sh[:, :, None] * tint


def shade_liquid_normals(
    nx: np.ndarray,
    ny: np.ndarray,
    nz: np.ndarray,
    bounce_strength: float,
    l1: np.ndarray,
    l2: np.ndarray,
) -> np.ndarray:
    """Physically inspired shading for a translucent glossy black-indigo ink drop."""
    h1 = l1 + np.array([0.0, 0.0, 1.0], dtype=np.float32)
    h1 /= float(np.linalg.norm(h1))
    h2 = l2 + np.array([0.0, 0.0, 1.0], dtype=np.float32)
    h2 /= float(np.linalg.norm(h2))

    ndh1 = np.maximum(0.0, nx * h1[0] + ny * h1[1] + nz * h1[2])
    ndh2 = np.maximum(0.0, nx * h2[0] + ny * h2[1] + nz * h2[2])
    fres = (1.0 - np.clip(nz, 0.0, 1.0)) ** 2.6

    # Deep obsidian-indigo core + refracted cobalt caustic lower-right
    caustic = np.maximum(0.0, (nx * 0.58 + ny * 0.72) * (1.0 - nz * 0.45)) ** 2.0
    col = np.empty(nx.shape + (3,), dtype=np.float32)
    col[:, :, 0] = 0.022 + 0.07 * caustic
    col[:, :, 1] = 0.032 + 0.14 * caustic
    col[:, :, 2] = 0.068 + 0.29 * caustic

    # Warm paper bounce light on bottom crescent as drop approaches paper
    bot_bounce = np.maximum(0.0, ny * 0.85 - nz * 0.18) ** 2.0 * bounce_strength
    col[:, :, 0] += 0.34 * bot_bounce
    col[:, :, 1] += 0.31 * bot_bounce
    col[:, :, 2] += 0.27 * bot_bounce

    # Soft studio window reflection + crisp double specular highlight
    s12 = (ndh1 * ndh1) ** 6
    s48 = s12 * s12 * s12 * s12
    s192 = s48 * s48 * s48 * s48
    rim = (ndh2 * ndh2) ** 8

    col[:, :, 0] += 0.22 * s12 + 0.86 * s48 + 0.65 * s192 + 0.18 * rim + 0.16 * fres
    col[:, :, 1] += 0.24 * s12 + 0.85 * s48 + 0.64 * s192 + 0.24 * rim + 0.20 * fres
    col[:, :, 2] += 0.30 * s12 + 0.82 * s48 + 0.62 * s192 + 0.34 * rim + 0.29 * fres
    return np.clip(col, 0.0, 1.0)


def draw_droplet_3d(
    rgb: np.ndarray,
    xc: float,
    yc: float,
    rx: float,
    ry: float,
    tail: float,
    opacity: float,
    bounce: float,
    l1: np.ndarray,
    l2: np.ndarray,
) -> None:
    """Render an analytic 3D wobbling teardrop using exact surface-of-revolution normals."""
    if opacity <= 1e-4 or rx < 0.4 or ry < 0.4:
        return
    top_ext = ry * (1.0 + 0.85 * tail)
    y0 = max(0, int(math.floor(yc - top_ext - 3)))
    y1 = min(H, int(math.ceil(yc + ry + 3)))
    x0 = max(0, int(math.floor(xc - rx - 3)))
    x1 = min(W, int(math.ceil(xc + rx + 3)))
    if x1 <= x0 or y1 - y0 < 2:
        return

    ys = np.arange(y0, y1, dtype=np.float32)
    yn = (ys - yc) / ry  # -1-tail .. +1
    hw = np.zeros_like(ys)

    # Lower hemisphere
    lo_m = (yn >= 0.0) & (yn < 1.0)
    hw[lo_m] = rx * np.sqrt(np.maximum(0.0, 1.0 - yn[lo_m] ** 2))

    # Upper hemisphere tapering into teardrop filament tail right after pinch-off
    top_lim = 1.0 + 0.82 * tail
    hi_m = (yn < 0.0) & (yn > -top_lim)
    s = -yn[hi_m] / top_lim  # 0 at equator -> 1 at top tip
    taper = (1.0 - s) ** (0.5 + 1.05 * tail) * (1.0 + 0.38 * tail * s)
    hw[hi_m] = rx * np.sqrt(np.maximum(0.0, 1.0 - s * s)) * (1.0 - tail) + rx * taper * tail

    r2_y = hw * hw
    ny_un = -0.5 * np.gradient(r2_y)
    dx = np.arange(x0, x1, dtype=np.float32)[None, :] - xc
    hw2 = hw[:, None]
    alpha = np.clip((hw2 - np.abs(dx)) + 0.5, 0.0, 1.0) * (hw2 > 0.15) * opacity
    if not np.any(alpha > 1e-4):
        return

    nz_un = np.sqrt(np.maximum(0.0, r2_y[:, None] - dx * dx))
    ny_2d = np.broadcast_to(ny_un[:, None], nz_un.shape)
    inv_l = 1.0 / np.sqrt(dx * dx + ny_2d * ny_2d + nz_un * nz_un + 1e-6)
    col = shade_liquid_normals(dx * inv_l, ny_2d * inv_l, nz_un * inv_l, bounce, l1, l2)
    a3 = alpha[:, :, None]
    rgb[y0:y1, x0:x1] = rgb[y0:y1, x0:x1] * (1.0 - a3) + col * a3


def render_glass_tip_and_pendant(
    rgb: np.ndarray, t: float, l1: np.ndarray, l2: np.ndarray
) -> None:
    """Render top-edge smoked-glass pipette tip & Plateau-Rayleigh pendant drop."""
    if t > 2.15:
        return
    # Gentle entry at start and graceful upward retraction after pinch-off
    retract = smoothstep_f(1.24, 2.08, t)
    enter = smoothstep_f(0.0, 0.28, t)
    tip_y = -18.0 + 40.0 * enter - 66.0 * retract

    # Pendant swelling before pinch-off
    if t < T_PINCH:
        sw = smoothstep_f(0.06, T_PINCH, t)
        neck_p = smoothstep_f(0.68, T_PINCH, t)
        r_belly = 6.5 + 19.0 * (sw ** 0.72)
        drop_cy = tip_y + 4.0 + 62.0 * (sw ** 1.38)
        r_neck = max(1.1, (11.5 * (1.0 - 0.89 * (neck_p ** 1.55))))
        y_end = min(H, int(math.ceil(drop_cy + r_belly + 3)))
        y_start = max(0, int(math.floor(tip_y - 2)))
        if y_end - y_start >= 2:
            ys = np.arange(y_start, y_end, dtype=np.float32)
            # Bulbous lower belly
            yb = (ys - drop_cy) / r_belly
            hw_belly = np.where(
                np.abs(yb) < 1.0,
                r_belly * np.sqrt(np.maximum(0.0, 1.0 - yb * yb)),
                0.0,
            ).astype(np.float32)
            # Hourglass capillary neck bridging pipette rim to drop belly
            span = max(1.0, drop_cy - tip_y)
            u = np.clip((ys - tip_y) / span, 0.0, 1.0)
            in_neck = (ys >= tip_y) & (ys <= drop_cy)
            hw_neck = np.where(
                in_neck,
                r_neck
                + (12.8 - r_neck) * ((1.0 - u) ** 2.4)
                + (r_belly * 0.92 - r_neck) * (u ** 2.9),
                0.0,
            ).astype(np.float32)
            hw = np.maximum(hw_belly, hw_neck)
            # Smooth small junction crease cleanly
            hw[1:-1] = 0.25 * hw[:-2] + 0.5 * hw[1:-1] + 0.25 * hw[2:]

            x0 = max(0, int(CX - r_belly - 6))
            x1 = min(W, int(CX + r_belly + 6))
            r2_y = hw * hw
            ny_un = -0.5 * np.gradient(r2_y)
            dx = np.arange(x0, x1, dtype=np.float32)[None, :] - CX
            hw2 = hw[:, None]
            alpha = np.clip((hw2 - np.abs(dx)) + 0.5, 0.0, 1.0) * (hw2 > 0.2)
            nz_un = np.sqrt(np.maximum(0.0, r2_y[:, None] - dx * dx))
            ny_2d = np.broadcast_to(ny_un[:, None], nz_un.shape)
            inv_l = 1.0 / np.sqrt(dx * dx + ny_2d * ny_2d + nz_un * nz_un + 1e-6)
            col = shade_liquid_normals(
                dx * inv_l, ny_2d * inv_l, nz_un * inv_l, 0.16, l1, l2
            )
            a3 = alpha[:, :, None]
            rgb[y_start:y_end, x0:x1] = rgb[y_start:y_end, x0:x1] * (1.0 - a3) + col * a3
    else:
        # Tiny recoiling residual ink bead at the pipette nozzle
        dt_r = t - T_PINCH
        wob = math.exp(-dt_r * 7.5) * math.cos(dt_r * 36.0)
        draw_droplet_3d(
            rgb,
            CX,
            tip_y + 2.0 + 6.5 * wob,
            9.2 - 2.2 * wob,
            5.8 + 4.8 * wob,
            0.0,
            1.0,
            0.12,
            l1,
            l2,
        )

    # Smoked borosilicate glass pipette nozzle at top center
    gy1 = min(H, int(math.ceil(tip_y + 2)))
    if gy1 <= 0:
        return
    ys = np.arange(0, gy1, dtype=np.float32)
    dist_tip = np.maximum(0.0, tip_y - ys)
    hw_g = 12.6 + 0.14 * dist_tip
    x0 = max(0, int(CX - 26))
    x1 = min(W, int(CX + 26))
    dx = np.arange(x0, x1, dtype=np.float32)[None, :] - CX
    u = dx / hw_g[:, None]
    alpha_g = np.clip((hw_g[:, None] - np.abs(dx)) + 0.5, 0.0, 1.0)
    # Softly beveled glass nozzle rim
    rim_cap = np.clip((tip_y - ys[:, None]) + 1.0, 0.0, 1.0)
    alpha_g *= rim_cap
    spec_l = np.exp(-((u + 0.50) / 0.12) ** 2)
    spec_r = np.exp(-((u - 0.62) / 0.09) ** 2)
    edge_d = np.clip(np.abs(u), 0.0, 1.0) ** 2.2
    gcol = np.empty(u.shape + (3,), dtype=np.float32)
    gcol[:, :, 0] = 0.08 + 0.06 * (1.0 - edge_d) + 0.72 * spec_l + 0.32 * spec_r
    gcol[:, :, 1] = 0.09 + 0.07 * (1.0 - edge_d) + 0.73 * spec_l + 0.36 * spec_r
    gcol[:, :, 2] = 0.13 + 0.09 * (1.0 - edge_d) + 0.76 * spec_l + 0.44 * spec_r
    a3 = (alpha_g * 0.94)[:, :, None]
    rgb[0:gy1, x0:x1] = rgb[0:gy1, x0:x1] * (1.0 - a3) + np.clip(gcol, 0.0, 1.0) * a3


# ---------------------------------------------------------------------------
# Stereo ambient cello, singing-bowl chimes & liquid drop foley synthesis
# ---------------------------------------------------------------------------
def synth_cello_note(
    dur: float, freq: float, amp: float, atk: float, rel: float, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    n = max(1, int(round(dur * SR)))
    lt = np.arange(n, dtype=np.float64) / SR
    vib_env = np.clip((lt - 0.38) / 0.95, 0.0, 1.0)
    vib_rate = 4.45 + float(rng.uniform(-0.25, 0.25))
    vib = 0.0031 * vib_env * np.sin(2.0 * math.pi * vib_rate * lt + float(rng.uniform(0, 6.28)))

    out_l = np.zeros(n, dtype=np.float64)
    out_r = np.zeros(n, dtype=np.float64)

    # Two slightly detuned chamber strings spread gently in stereo
    for detune, gl, gr in ((0.99915, 0.62, 0.38), (1.00085, 0.38, 0.62)):
        inst_f = freq * detune * (1.0 + vib)
        phase = 2.0 * math.pi * np.cumsum(inst_f) / SR
        sig = np.zeros(n, dtype=np.float64)
        for k in range(1, 13):
            fk = freq * k
            if fk > 4200.0:
                break
            # Cello wooden body formants + silky upper rolloff
            f1 = 0.95 * math.exp(-((fk - 210.0) / 115.0) ** 2)
            f2 = 0.62 * math.exp(-((fk - 475.0) / 175.0) ** 2)
            f3 = 0.28 * math.exp(-((fk - 960.0) / 260.0) ** 2)
            lpf = 1.0 / (1.0 + (fk / 1380.0) ** 2.4)
            w = (1.0 / (k ** 1.28)) * (0.40 + f1 + f2 + f3) * lpf
            sig += w * np.sin(k * phase + float(rng.uniform(0, 0.35)))
        out_l += sig * gl
        out_r += sig * gr

    # Subtle bandpassed bow-rosin breath noise
    bow = rng.standard_normal(n)
    bspec = np.fft.rfft(bow)
    bfreq = np.fft.rfftfreq(n, 1.0 / SR)
    bfilt = np.exp(-0.5 * ((bfreq - 720.0) / 360.0) ** 2)
    bow_f = np.fft.irfft(bspec * bfilt, n=n)
    bow_f /= float(np.std(bow_f)) + 1e-9

    # Smooth cosine bow attack / release envelope + gentle expression swell
    env = np.ones(n, dtype=np.float64)
    na = min(n, max(1, int(round(atk * SR))))
    nr = min(n, max(1, int(round(rel * SR))))
    env[:na] *= 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, na))
    env[n - nr :] *= 0.5 - 0.5 * np.cos(math.pi * np.linspace(1.0, 0.0, nr))
    env *= 0.86 + 0.14 * np.sin(math.pi * lt / max(dur, 1e-4))

    out_l = (out_l + 0.022 * bow_f) * env * amp
    out_r = (out_r - 0.018 * bow_f) * env * amp
    return out_l, out_r


def synth_chime(
    dur: float, freq: float, amp: float, decay: float
) -> np.ndarray:
    n = max(1, int(round(dur * SR)))
    lt = np.arange(n, dtype=np.float64) / SR
    sig = np.zeros(n, dtype=np.float64)
    partials = (
        (1.000, 1.00, 1.00),
        (2.000, 0.38, 1.55),
        (2.756, 0.19, 2.35),
        (4.070, 0.08, 3.40),
        (5.404, 0.035, 4.65),
    )
    for ratio, wt, r_dec in partials:
        fk = freq * ratio
        if fk > 11000.0:
            break
        beat = 0.55 + 0.18 * ratio
        tone = np.sin(2.0 * math.pi * fk * lt) + 0.34 * np.sin(
            2.0 * math.pi * (fk + beat) * lt
        )
        sig += wt * tone * np.exp(-lt / (decay / r_dec))
    atk = np.minimum(1.0, lt / 0.008)
    rel_n = min(n, int(0.18 * SR))
    sig *= atk * amp
    sig[n - rel_n :] *= np.linspace(1.0, 0.0, rel_n)
    return sig


def add_stereo(
    left: np.ndarray,
    right: np.ndarray,
    t0: float,
    sig_l: np.ndarray,
    sig_r: np.ndarray | None = None,
    pan: float = 0.0,
) -> None:
    i0 = int(round(t0 * SR))
    if i0 >= len(left):
        return
    i1 = min(len(left), i0 + len(sig_l))
    m = i1 - i0
    if m <= 0:
        return
    gl = math.sqrt(0.5 * (1.0 - pan))
    gr = math.sqrt(0.5 * (1.0 + pan))
    if sig_r is None:
        left[i0:i1] += sig_l[:m] * gl
        right[i0:i1] += sig_l[:m] * gr
    else:
        left[i0:i1] += sig_l[:m] * (0.72 + 0.28 * gl)
        right[i0:i1] += sig_r[:m] * (0.72 + 0.28 * gr)


def synthesize_audio(wav_path: Path, seed: int) -> None:
    """Compose warm D-minor/Dorian ambient cello, stereo chimes & ink-drop foley."""
    rng = np.random.default_rng(seed + 99)
    left = np.zeros(N_AUDIO, dtype=np.float64)
    right = np.zeros(N_AUDIO, dtype=np.float64)

    # 1. Grounding low cello open-fifth drone (D2 + A2)
    for freq, amp, t0, dur, atk, rel, pan in (
        (73.42,  0.195, 0.00, 15.9, 1.9, 2.5, -0.10),  # D2
        (110.00, 0.130, 0.15, 15.7, 2.2, 2.7,  0.12),  # A2
        (146.83, 0.088, 2.28, 13.4, 1.1, 2.8,  0.00),  # D3 swells on impact
    ):
        sl, sr_ = synth_cello_note(dur, freq, amp, atk, rel, rng)
        add_stereo(left, right, t0, sl, sr_, pan)

    # 2. Expressive legato solo cello motif synchronized to visual acts
    melody = (
        (0.45, 4.1, 220.00, 0.068, 1.1, 1.4, -0.22),  # A3 suspense
        (2.40, 5.2, 174.61, 0.095, 0.8, 1.6,  0.16),  # F3 lush impact bloom
        (5.20, 4.8, 164.81, 0.072, 1.1, 1.6, -0.18),  # E3 fold mirror breath
        (6.15, 4.6, 293.66, 0.068, 1.2, 1.6,  0.24),  # D4 wings unfurl
        (8.75, 4.3, 261.63, 0.064, 1.0, 1.5, -0.24),  # C4 antler crown
        (10.15, 5.1, 220.00, 0.074, 1.1, 2.0,  0.14), # A3 marbled stillness
        (11.60, 4.2, 174.61, 0.072, 1.2, 2.1, -0.12), # F3 warm resolution
        (12.20, 3.6, 329.63, 0.036, 1.1, 1.9,  0.22), # E4 delicate add9 halo
    )
    for t0, dur, freq, amp, atk, rel, pan in melody:
        sl, sr_ = synth_cello_note(dur, freq, amp, atk, rel, rng)
        add_stereo(left, right, t0, sl, sr_, pan)

    # 3. Crystalline singing-bowl chimes panned symmetrically across stereo field
    chimes = (
        (T_PINCH, 880.00, 0.036, 1.6,  0.00),  # A5 pinch-off glint
        (2.37,    293.66, 0.135, 3.4, -0.06),  # D4 deep impact bowl
        (2.39,    440.00, 0.078, 2.9,  0.08),  # A4 impact harmonic
        (4.10,    659.25, 0.052, 2.6, -0.46),  # E5 left
        (5.35,    523.25, 0.058, 2.8,  0.44),  # C5 right (fold wave)
        (6.85,    440.00, 0.062, 3.0, -0.56),  # A4 left wing
        (7.20,    880.00, 0.034, 2.4,  0.56),  # A5 mirrored right echo
        (8.60,    587.33, 0.060, 3.1,  0.38),  # D5 antler bloom
        (10.15,   659.25, 0.048, 2.8, -0.36),  # E5 delicate tendrils
        (11.45,   523.25, 0.046, 2.9,  0.28),  # C5 outer satellites
        (12.80,   440.00, 0.056, 3.1, -0.30),  # A4 Plate I reveal L
        (12.88,   587.33, 0.054, 3.1,  0.30),  # D5 Plate I reveal R
    )
    for t0, freq, amp, dec, pan in chimes:
        add_stereo(left, right, t0, synth_chime(min(5.0, DURATION - t0), freq, amp, dec), pan=pan)

    # 4. Liquid ink drop foley (pinch tick, Minnaert bubble plop, paper thump)
    def add_plop(t0: float, f0: float, f1: float, tau_f: float, tau_a: float, amp: float, pan: float) -> None:
        n = int(0.18 * SR)
        lt = np.arange(n, dtype=np.float64) / SR
        f = f0 + (f1 - f0) * (1.0 - np.exp(-lt / tau_f))
        ph = 2.0 * math.pi * np.cumsum(f) / SR
        sig = np.sin(ph) * np.exp(-lt / tau_a) * np.minimum(1.0, lt / 0.0025) * amp
        add_stereo(left, right, t0, sig, pan=pan)

    add_plop(T_PINCH, 1280.0, 1740.0, 0.008, 0.011, 0.032, 0.0)
    add_plop(T_IMP,    195.0,  445.0, 0.022, 0.030, 0.250, 0.0)
    add_plop(T_IMP,     88.0,   40.0, 0.035, 0.068, 0.280, 0.0)  # Soft paper thump
    add_plop(T_SAT_IMP, 365.0, 695.0, 0.014, 0.019, 0.105, 0.08)

    # Soft capillary wet-paper absorption shimmer (2.35s - 11.2s)
    cap_dur = 9.2
    nc = int(cap_dur * SR)
    ct = np.arange(nc, dtype=np.float64) / SR
    cfreq = np.fft.rfftfreq(nc, 1.0 / SR)
    cfilt = np.exp(-0.5 * ((cfreq - 520.0) / 310.0) ** 2)
    cl = np.fft.irfft(np.fft.rfft(rng.standard_normal(nc)) * cfilt, n=nc)
    cr = np.fft.irfft(np.fft.rfft(rng.standard_normal(nc)) * cfilt, n=nc)
    cenv = (1.0 - np.exp(-ct / 0.22)) * np.exp(-ct / 3.4) * 0.028
    add_stereo(left, right, T_IMP, cl / (np.std(cl) + 1e-9) * cenv, cr / (np.std(cr) + 1e-9) * cenv)

    # 5. Lush warm stereo FFT convolution reverb
    ir_len = int(2.7 * SR)
    rt = np.arange(ir_len, dtype=np.float64) / SR
    rfreq = np.fft.rfftfreq(ir_len, 1.0 / SR)
    damp = (rfreq / (rfreq + 70.0)) / (1.0 + (rfreq / 2050.0) ** 2)
    n_fft = 1 << (N_AUDIO + ir_len - 1).bit_length()

    wet_pair = []
    for dry, primes in (
        (left,  (0.019, 0.031, 0.047, 0.061, 0.079)),
        (right, (0.023, 0.037, 0.053, 0.067, 0.083)),
    ):
        ir = rng.standard_normal(ir_len) * np.exp(-rt / 0.86)
        ir = np.fft.irfft(np.fft.rfft(ir) * damp, n=ir_len)
        for k, td in enumerate(primes):
            idx = int(td * SR)
            ir[idx] += 0.34 * (0.76 ** k) * (1.0 if k % 2 == 0 else -1.0)
        ir /= math.sqrt(float(np.sum(ir * ir)) + 1e-12)
        conv = np.fft.irfft(np.fft.rfft(dry, n_fft) * np.fft.rfft(ir, n_fft), n=n_fft)[:N_AUDIO]
        wet_pair.append(conv)

    # Subtle cross-feed for natural gallery hall envelopment
    mix_l = 0.72 * left + 0.30 * wet_pair[0] + 0.12 * wet_pair[1]
    mix_r = 0.72 * right + 0.30 * wet_pair[1] + 0.12 * wet_pair[0]

    # Soft tape saturation, smooth edges & normalize to -1.2 dBFS
    mix_l = np.tanh(mix_l * 1.15)
    mix_r = np.tanh(mix_r * 1.15)
    peak = max(float(np.max(np.abs(mix_l))), float(np.max(np.abs(mix_r))), 1e-6)
    gain = 0.87 / peak
    mix_l *= gain
    mix_r *= gain

    fi = int(0.14 * SR)
    fo = int(1.15 * SR)
    fade_in = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fi))
    fade_out = 0.5 - 0.5 * np.cos(math.pi * np.linspace(1.0, 0.0, fo))
    mix_l[:fi] *= fade_in
    mix_r[:fi] *= fade_in
    mix_l[-fo:] *= fade_out
    mix_r[-fo:] *= fade_out

    pcm = np.empty((N_AUDIO, 2), dtype=np.int16)
    pcm[:, 0] = np.clip(mix_l * 32767.0, -32767.0, 32767.0).astype(np.int16)
    pcm[:, 1] = np.clip(mix_r * 32767.0, -32767.0, 32767.0).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Main rendering loop (pipes raw RGB24 directly to ffmpeg stdin)
# ---------------------------------------------------------------------------
def render_film() -> None:
    out_path = Path(__file__).resolve().parent / "output.mp4"
    rng = np.random.default_rng(SEED)

    print("Precomputing cold-press paper, Rorschach capillary fields & overlays...", flush=True)
    paper = build_paper(rng)
    fields = build_rorschach_fields(paper, rng)
    overlays = build_text_overlays()

    # Precomputed 35mm optical micro-grain sheet (sliced with prime offsets per frame)
    grain_sheet = (rng.standard_normal((H + 128, W + 128)).astype(np.float32)) * np.float32(0.0062)

    # Subtle out-of-focus floating gallery dust motes
    n_motes = 15
    mote_x0 = rng.uniform(60, W - 60, n_motes)
    mote_y0 = rng.uniform(50, H - 50, n_motes)
    mote_vx = rng.uniform(-7.0, 9.0, n_motes)
    mote_vy = rng.uniform(-4.5, 4.5, n_motes)
    mote_r = rng.uniform(2.2, 5.2, n_motes)
    mote_ph = rng.uniform(0.0, 2.0 * math.pi, n_motes)

    # Constant spectral Beer-Lambert absorption & studio light tint vectors
    base_absorb = np.array([4.65, 3.55, 2.38], dtype=np.float32)[None, None, :]
    chrom_shift = np.array([-0.55, 0.72, -0.82], dtype=np.float32)[None, None, :]  # Prussian-violet rim
    ink_scatter = np.array([0.020, 0.030, 0.064], dtype=np.float32)[None, None, :]
    halo_tint = np.array([0.13, 0.135, 0.145], dtype=np.float32)[None, None, :]
    satin_col = np.array([0.56, 0.71, 0.96], dtype=np.float32)[None, None, :]
    warm_spec = np.array([1.00, 0.97, 0.91], dtype=np.float32)[None, None, :]
    cool_spec = np.array([0.74, 0.88, 1.00], dtype=np.float32)[None, None, :]
    glint_col = np.array([1.00, 0.99, 0.96], dtype=np.float32)[None, None, :]
    open_col = np.array([0.30, 0.28, 0.26], dtype=np.float32)[None, None, :]
    title_col = np.array([0.12, 0.15, 0.22], dtype=np.float32)[None, None, :]
    sub_col = np.array([0.35, 0.33, 0.32], dtype=np.float32)[None, None, :]

    # Unpack hot arrays
    base_rgb = paper["base_rgb"]
    tooth = paper["tooth"]
    pgx, pgy, cgx = paper["pgx"], paper["pgy"], paper["cgx"]
    crease_ao = paper["crease_ao"]
    vig = paper["vig"]
    granulation = (1.0 - 0.25 * np.tanh(tooth * 0.90)).astype(np.float32)

    rad_raw = fields["rad_raw"]
    rad_sym = fields["rad_sym"]
    d_final = fields["d_final"]
    d_void = fields["d_void"]
    t_arr = fields["t_arr"]
    finger_sym = fields["finger_sym"]
    finger_asym = fields["finger_asym"]
    n_fine = fields["n_fine"]
    n_fine_b = fields["n_fine_b"]
    n_wash = fields["n_wash"]
    ridge_lace = fields["ridge_lace"]
    ridge_pool = fields["ridge_pool"]
    terrace = fields["terrace"]
    d_splat = fields["d_splat"]
    t_splat = fields["t_splat"]
    airborne = fields["airborne"]

    # Normalized directional paper glow gradient
    gx_norm = ((paper["xx"] - CX) * np.float32(1.0 / W)).astype(np.float32)
    gy_norm = ((paper["yy"] - CY) * np.float32(1.0 / H)).astype(np.float32)

    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "audio.wav"
        err_path = Path(tmpdir) / "ffmpeg.log"

        print("Synthesizing stereo ambient cello, chimes & drop foley...", flush=True)
        synthesize_audio(wav_path, SEED)

        cmd = [
            FFMPEG_BIN,
            "-y",
            "-hide_banner",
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
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SR),
            "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ]

        print(f"Encoding {N_FRAMES} frames ({W}x{H} @ {FPS}fps) -> {out_path}", flush=True)
        with open(err_path, "wb") as err_f:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err_f)
            assert proc.stdin is not None
            try:
                for fi in range(N_FRAMES):
                    t = fi / float(FPS)
                    frac = t / DURATION

                    # Gently gliding dual studio softbox lights (makes wet sheen sweep)
                    az1 = -2.36 + 0.68 * frac
                    el1 = 0.90 + 0.05 * math.sin(frac * math.pi)
                    l1 = np.array(
                        [
                            math.cos(el1) * math.cos(az1),
                            math.cos(el1) * math.sin(az1),
                            math.sin(el1),
                        ],
                        dtype=np.float32,
                    )
                    az2 = 0.56 + 0.42 * frac
                    el2 = 0.78
                    l2 = np.array(
                        [
                            math.cos(el2) * math.cos(az2),
                            math.cos(el2) * math.sin(az2),
                            math.sin(el2),
                        ],
                        dtype=np.float32,
                    )
                    h1 = l1 + np.array([0.0, 0.0, 1.0], dtype=np.float32)
                    h1 /= float(np.linalg.norm(h1))
                    h2 = l2 + np.array([0.0, 0.0, 1.0], dtype=np.float32)
                    h2 /= float(np.linalg.norm(h2))

                    # Subtle phantom center-fold compression pulse around t = 4.5..6.4s
                    fold_pulse = math.exp(-((t - 5.35) / 0.85) ** 2)
                    crease_strength = 0.48 + 0.34 * fold_pulse

                    # Opening studio light breath-in (never a dead black frame)
                    open_warm = 0.86 + 0.14 * smoothstep_f(0.0, 0.65, t)

                    # Lit cold-press archival paper surface
                    paper_grad = (
                        1.0
                        + 0.095 * (gx_norm * l1[0] + gy_norm * l1[1])
                        - 0.052 * (pgx * l1[0] + pgy * l1[1])
                        - 0.085 * crease_strength * (cgx * l1[0])
                        - (0.018 + 0.022 * fold_pulse) * crease_ao
                    )
                    illum = (paper_grad * vig * open_warm).astype(np.float32)
                    rgb = base_rgb * illum[:, :, None]

                    # -------------------------------------------------------
                    # Post-impact Rorschach capillary bloom & wet specular
                    # -------------------------------------------------------
                    if t >= T_IMP:
                        dt = t - T_IMP
                        tau = dt / (DURATION - T_IMP)
                        # Smooth viscous bloom curve: fast start, rich middle, hypnotic tail
                        p = 1.18 * (1.0 - (1.0 - tau) ** 1.72)

                        # 1) Explosive radial Saffman-Taylor impact splash disc
                        r_splash = 0.068 + 0.232 * (1.0 - math.exp(-dt * 2.75))
                        f_amp = smoothstep_f(0.0, 0.38, dt)
                        asym_w = math.exp(-dt / 1.35)
                        fingers = (
                            (0.036 * finger_sym + 0.028 * asym_w * finger_asym)
                            * f_amp
                            * smoothstep(0.05, 0.24, rad_sym)
                        )
                        s_splash = r_splash - (rad_raw * asym_w + rad_sym * (1.0 - asym_w)) + fingers

                        # 2) Geodesic capillary blossoming across sculpted Rorschach skeleton
                        micro_drift = 0.0055 * (
                            math.sin(dt * 0.65) * n_fine + (math.cos(dt * 0.52) - 1.0) * n_fine_b
                        ) * smoothstep_f(0.4, 4.0, dt)
                        age = (p - t_arr).astype(np.float32)
                        s_blot = smin(d_final + micro_drift, age * np.float32(0.56), 0.036)
                        s_raw = smax(s_blot, s_splash, 0.032)

                        # 3) Internal negative-space window carving (eyes/ribs/wing ocelli)
                        void_amt = smoothstep_f(0.92, 3.65, dt)
                        if void_amt > 1e-4:
                            v_eff = d_void + np.float32((1.0 - void_amt) * 0.62)
                            s_raw = smin(s_raw, v_eff, 0.028)

                        # 4) Landed radial ballistic micro-splatters & mirrored wing spray
                        dt_sp = (t - t_splat).astype(np.float32)
                        sp_grow = smoothstep(0.0, 0.28, dt_sp)
                        s_sp = np.where(
                            dt_sp >= 0.0,
                            d_splat - np.float32(0.006) * (1.0 - sp_grow),
                            np.float32(-1.0),
                        )
                        s_ink = np.maximum(s_raw, s_sp)

                        # Crisp anti-aliased capillary pigment alpha (~2.4px transition)
                        ink_alpha = smoothstep(-0.0038, 0.0042, s_ink)

                        # Damp solvent capillary halo advancing slightly ahead of ink front
                        halo_front = smoothstep(-0.048, 0.015, age) * smoothstep(-0.032, 0.006, d_final)
                        halo_rim = smoothstep(-0.030, 0.002, s_ink)
                        halo = np.maximum(halo_front * 0.65, halo_rim) * (1.0 - ink_alpha)
                        rgb *= 1.0 - (halo[:, :, None] * halo_tint)

                        # Soft feathered translucent indigo watercolor veil (Rorschach shading)
                        wash_env = smoothstep(-0.082, 0.036, d_final + 0.046 * n_wash)
                        wash_gate = smoothstep(-0.020, 0.16, age) * smoothstep_f(0.35, 3.2, dt)
                        if void_amt > 1e-4:
                            wash_env *= smoothstep(-0.055, 0.030, d_void + np.float32((1.0 - void_amt) * 0.62))
                        od_wash = (0.24 * wash_env * wash_gate * granulation * (1.0 - 0.65 * ink_alpha)).astype(
                            np.float32
                        )

                        # Internal optical depth: core pool, coffee rings, terraces & marbled lace
                        pos_s = np.maximum(s_ink, 0.0)
                        od_core = 0.42 + 1.55 * smoothstep(0.0, 0.135, pos_s) + 0.85 * smoothstep(0.10, 0.28, pos_s)
                        coffee_ring = 0.52 * np.exp(-((pos_s - 0.012) / 0.010) ** 2)
                        mid_band = smoothstep(0.010, 0.042, pos_s) * (1.0 - 0.72 * smoothstep(0.11, 0.25, pos_s))
                        # Subtle internal convective vein shimmer while ink stays wet
                        conv = np.float32(0.88 + 0.12 * math.sin(dt * 0.9))
                        lace_carve = 0.66 * ridge_lace * mid_band * conv
                        vein_boost = 0.56 * ridge_pool * smoothstep(0.012, 0.12, pos_s)
                        terrace_ring = 0.25 * terrace * smoothstep(0.015, 0.16, pos_s)

                        od_ink = np.maximum(
                            0.18,
                            (od_core + coffee_ring + vein_boost + terrace_ring - lace_carve) * granulation,
                        )
                        od_total = od_wash + ink_alpha * od_ink

                        # Chromatographic Prussian-blue / smoky-violet edge separation
                        chrom_edge = (
                            smoothstep(-0.012, 0.008, s_ink) * (1.0 - smoothstep(0.008, 0.042, s_ink))
                            + 0.42 * wash_env * wash_gate * (1.0 - ink_alpha)
                            + 0.30 * ridge_lace * mid_band * ink_alpha
                        ).astype(np.float32)
                        absorb = base_absorb + chrom_edge[:, :, None] * chrom_shift
                        trans = np.exp(-od_total[:, :, None] * absorb)
                        rgb = rgb * trans + (1.0 - trans) * ink_scatter

                        # ---------------------------------------------------
                        # Wetness map (dries outer thin margins -> thick spine)
                        # ---------------------------------------------------
                        dry_cap = 0.17 + 2.35 * np.minimum(pos_s, 0.34) + 0.18 * ridge_pool
                        # Active advancing lip always stays 100% wet
                        lead_wet = np.exp(-((np.maximum(age, 0.0)) / 0.11) ** 2)
                        sp_wet = np.where(
                            dt_sp >= 0.0, np.exp(-np.maximum(dt_sp, 0.0) / 3.2), 0.0
                        ).astype(np.float32)
                        pool_wet = np.clip(
                            1.0 - np.maximum(0.0, age - 0.24 * dry_cap) / (0.62 + 1.15 * dry_cap),
                            0.10,
                            1.0,
                        )
                        wet = np.maximum(pool_wet, np.maximum(lead_wet, sp_wet)).astype(np.float32)

                        # ---------------------------------------------------
                        # 3D liquid meniscus heightfield & impact shock ripples
                        # ---------------------------------------------------
                        h_dome = np.tanh(pos_s * 19.0) * (0.56 + 1.45 * pos_s)
                        adv_lip = 0.21 * np.exp(-((age - 0.026) / 0.024) ** 2) * ink_alpha
                        h_vein = (0.20 * ridge_pool - 0.11 * ridge_lace * mid_band) * ink_alpha

                        # Primary impact liquid crown ring & damped capillary waves
                        h_ripple = np.zeros_like(pos_s)
                        if dt < 3.6:
                            crown_w = 0.024 + 0.022 * dt
                            crown = math.exp(-dt * 2.45) * np.exp(
                                -((rad_sym - r_splash * 0.85) / crown_w) ** 2
                            )
                            wave1 = (
                                0.19
                                * math.exp(-dt * 1.45)
                                * np.sin(rad_sym * 62.0 - dt * 20.0)
                                * np.exp(-rad_sym * 4.2)
                            )
                            h_ripple += (0.56 * crown + wave1) * ink_alpha

                        # Secondary concentric ripple from trailing satellite droplet
                        if t >= T_SAT_IMP and (t - T_SAT_IMP) < 2.6:
                            ds = t - T_SAT_IMP
                            wave2 = (
                                0.30
                                * math.exp(-ds * 2.2)
                                * np.sin(rad_sym * 86.0 - ds * 25.0)
                                * np.exp(-rad_sym * 6.8)
                            )
                            h_ripple += wave2 * ink_alpha

                        # Wet liquid bridges paper tooth; drying ink sinks into cotton valleys
                        h_tooth = (0.065 * (1.0 - 0.76 * wet) * tooth) * ink_alpha
                        h_surf = (h_dome + adv_lip + h_vein + h_ripple + h_tooth).astype(np.float32)

                        igx, igy = central_grad(h_surf)
                        igx = box_blur3(igx)
                        igy = box_blur3(igy)

                        bump = np.float32(5.9)
                        nx = -igx * bump
                        ny = -igy * bump
                        inv_n = 1.0 / np.sqrt(nx * nx + ny * ny + 1.0)
                        nx *= inv_n
                        ny *= inv_n
                        nz = inv_n

                        # Fast Blinn-Phong powers via repeated squaring
                        ndh1 = np.maximum(0.0, nx * h1[0] + ny * h1[1] + nz * h1[2])
                        ndh2 = np.maximum(0.0, nx * h2[0] + ny * h2[1] + nz * h2[2])

                        a2 = ndh1 * ndh1
                        a4 = a2 * a2
                        a8 = a4 * a4
                        a16 = a8 * a8
                        a32 = a16 * a16
                        a64 = a32 * a32
                        a128 = a64 * a64
                        a256 = a128 * a128

                        b2 = ndh2 * ndh2
                        b4 = b2 * b2
                        b8 = b4 * b4
                        b16 = b8 * b8
                        b32 = b16 * b16
                        b64 = b32 * b32

                        # Matte-to-gloss specular gating (pinpoint glints recede as margins dry)
                        gloss_broad = ink_alpha * (0.11 + 0.89 * wet)
                        gloss_crisp = ink_alpha * (0.04 + 0.96 * (wet * wet))
                        gloss_pin = ink_alpha * (wet * wet * wet)

                        # Subtle meniscus shadow darkening opposite the key light
                        ndotl_neg = np.maximum(0.0, -(nx * l1[0] + ny * l1[1])) * ink_alpha * wet
                        rgb *= 1.0 - 0.24 * ndotl_neg[:, :, None]

                        rgb += (
                            ((0.17 * a16 + 0.12 * b16) * gloss_broad)[:, :, None] * satin_col
                            + (0.74 * a64 * gloss_crisp)[:, :, None] * warm_spec
                            + (0.40 * b64 * gloss_crisp)[:, :, None] * cool_spec
                            + (0.68 * a256 * gloss_pin)[:, :, None] * glint_col
                        )

                        # Tiny ballistic ink droplets mid-flight right after impact
                        if dt < 0.72:
                            for ang, r_land, t_land, rad_px, elong, arc_h in airborne:
                                if t < t_land:
                                    u = dt / max(t_land - T_IMP, 1e-4)
                                    prog = 1.0 - (1.0 - u) ** 1.65
                                    rr = 20.0 + (r_land - 20.0) * prog
                                    alt_d = math.sin(u * math.pi)
                                    dx_d = CX + math.cos(ang) * rr
                                    dy_d = CY + math.sin(ang) * rr - alt_d * arc_h * 0.22
                                    draw_soft_shadow(
                                        rgb,
                                        CX + math.cos(ang) * rr + 16.0 * alt_d,
                                        CY + math.sin(ang) * rr + 12.0 * alt_d,
                                        rad_px * (1.2 + 1.1 * alt_d),
                                        rad_px * (1.0 + 1.1 * alt_d),
                                        0.20 * (1.0 - 0.45 * alt_d),
                                    )
                                    draw_droplet_3d(
                                        rgb,
                                        dx_d,
                                        dy_d,
                                        rad_px * 1.15,
                                        rad_px * (1.0 + 0.25 * (1.0 - u)),
                                        0.0,
                                        0.96,
                                        0.25,
                                        l1,
                                        l2,
                                    )

                    # -------------------------------------------------------
                    # Act I: Hanging meniscus, falling teardrop & satellite
                    # -------------------------------------------------------
                    if t < T_PINCH:
                        sw = smoothstep_f(0.06, T_PINCH, t)
                        alt = 1.0 + 0.14 * (1.0 - sw)
                        draw_soft_shadow(
                            rgb,
                            CX + 126.0 * alt,
                            CY + 94.0 * alt,
                            34.0 + 18.0 * alt,
                            29.0 + 16.0 * alt,
                            0.095 * sw,
                        )
                    elif t < T_IMP + 0.13:
                        if t < T_IMP:
                            u = (t - T_PINCH) / (T_IMP - T_PINCH)
                            prog = u ** 1.92
                            drop_y = 88.0 + (CY - 88.0) * prog
                            alt = 1.0 - prog
                            dt_f = t - T_PINCH
                            # Damped Rayleigh capillary oscillation during freefall
                            wob = math.exp(-dt_f * 1.65) * math.cos(dt_f * 20.5)
                            rx = 25.2 * (1.0 - 0.15 * wob)
                            ry = 25.2 * (1.0 + 0.19 * wob)
                            tail = math.exp(-dt_f * 6.8)
                            op = 1.0
                            bounce = 0.18 + 0.68 * (prog ** 2.2)
                            draw_soft_shadow(
                                rgb,
                                CX + 126.0 * alt,
                                CY + 94.0 * alt,
                                18.0 + 34.0 * alt,
                                15.0 + 30.0 * alt,
                                0.095 + 0.34 * (prog ** 2.0),
                            )
                        else:
                            # Seamless impact squash pancake into emerging wet crown
                            dsq = (t - T_IMP) / 0.13
                            drop_y = CY + 2.0 * dsq
                            rx = 25.5 + 21.0 * (dsq ** 0.72)
                            ry = max(4.5, 24.0 * ((1.0 - dsq) ** 1.45))
                            tail = 0.0
                            op = 1.0 - smoothstep_f(0.28, 1.0, dsq)
                            bounce = 0.55 * (1.0 - dsq)
                        draw_droplet_3d(rgb, CX, drop_y, rx, ry, tail, op, bounce, l1, l2)

                    # Trailing micro-satellite droplet from snapped filament
                    if T_SAT_START <= t < T_SAT_IMP:
                        us = (t - T_SAT_START) / (T_SAT_IMP - T_SAT_START)
                        ps = us ** 1.88
                        sy = 58.0 + (CY - 58.0) * ps
                        alt_s = 1.0 - ps
                        if t < T_IMP:
                            draw_soft_shadow(
                                rgb,
                                CX + 112.0 * alt_s,
                                CY + 84.0 * alt_s,
                                5.5 + 10.0 * alt_s,
                                5.0 + 9.0 * alt_s,
                                0.05 + 0.14 * ps,
                            )
                        wobs = math.sin((t - T_SAT_START) * 34.0) * math.exp(-(t - T_SAT_START) * 2.0)
                        draw_droplet_3d(
                            rgb,
                            CX,
                            sy,
                            5.6 * (1.0 - 0.12 * wobs),
                            5.9 * (1.0 + 0.14 * wobs),
                            0.35 * math.exp(-(t - T_SAT_START) * 7.5),
                            0.98,
                            0.25 + 0.45 * ps,
                            l1,
                            l2,
                        )

                    # Smoked glass pipette & swelling pendant meniscus at top center
                    render_glass_tip_and_pendant(rgb, t, l1, l2)

                    # -------------------------------------------------------
                    # Subtle drifting archival dust motes in gallery light
                    # -------------------------------------------------------
                    for mi in range(n_motes):
                        mx = (mote_x0[mi] + mote_vx[mi] * t) % W
                        my = (mote_y0[mi] + mote_vy[mi] * t + 8.0 * math.sin(t * 0.45 + mote_ph[mi])) % H
                        mr = mote_r[mi]
                        ma = 0.045 * (0.5 + 0.5 * math.sin(t * 0.9 + mote_ph[mi] * 2.0))
                        rad_i = int(mr * 2.5) + 1
                        x0, x1 = max(0, int(mx) - rad_i), min(W, int(mx) + rad_i + 1)
                        y0, y1 = max(0, int(my) - rad_i), min(H, int(my) + rad_i + 1)
                        if x1 > x0 and y1 > y0:
                            by = paper["yy"][y0:y1, x0:x1] - my
                            bx = paper["xx"][y0:y1, x0:x1] - mx
                            mg = (ma * np.exp(-0.5 * (bx * bx + by * by) / (mr * mr))).astype(
                                np.float32
                            )
                            rgb[y0:y1, x0:x1] += mg[:, :, None] * warm_spec

                    # -------------------------------------------------------
                    # Delicate museum plate typography overlays
                    # -------------------------------------------------------
                    a_open = (
                        smoothstep_f(0.20, 0.78, t)
                        * (1.0 - smoothstep_f(1.55, 2.18, t))
                        * 0.56
                    )
                    if a_open > 1e-4:
                        m = (overlays["open"] * a_open)[:, :, None]
                        rgb = rgb * (1.0 - m) + open_col * m

                    a_plate = smoothstep_f(12.55, 13.95, t)
                    if a_plate > 1e-4:
                        mt = (overlays["title"] * (0.82 * a_plate))[:, :, None]
                        rgb = rgb * (1.0 - mt) + title_col * mt
                        ms = (overlays["sub"] * (0.62 * a_plate))[:, :, None]
                        rgb = rgb * (1.0 - ms) + sub_col * ms

                    # 35mm optical film micro-grain (eliminates 8-bit gradient banding)
                    oy = (fi * 47) & 127
                    ox = (fi * 83) & 127
                    rgb += grain_sheet[oy : oy + H, ox : ox + W, None]

                    # Pipe raw RGB24 bytes directly to ffmpeg stdin
                    frame_u8 = np.clip(rgb * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
                    proc.stdin.write(frame_u8.tobytes())

                    if (fi + 1) % 60 == 0 or fi == N_FRAMES - 1:
                        print(f"  frame {fi + 1:3d}/{N_FRAMES}  (t = {t:5.2f}s)", flush=True)
            finally:
                proc.stdin.close()
                rc = proc.wait()

        if rc != 0:
            err_msg = err_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"ffmpeg exited with code {rc}:\n{err_msg}")

    size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"Done: {out_path} ({size_mb:.2f} MB)", flush=True)


if __name__ == "__main__":
    render_film()
