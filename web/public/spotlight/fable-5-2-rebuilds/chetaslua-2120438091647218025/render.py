#!/usr/bin/env python3
"""How the Pelican Feels — a 54-second hand-drawn ink-and-watercolor short film.

Renders 1296 frames (1280x720, 24 fps) of an expressive pelican on a vintage
bicycle contemplating its existence across dawn, headwind doubt, weightless
downhill joy, storm resilience, and serene starlight peace, accompanied by a
warm procedural acoustic piano, bowed cello, and ambient stereo soundtrack.

Dependencies: Python 3 stdlib, Pillow, NumPy, and /opt/homebrew/bin/ffmpeg.
Outputs `output.mp4` beside this script.
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
FPS = 24
DURATION = 54.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 1296 frames
SAMPLE_RATE = 44100
XFADE = 0.72
WHEEL_R = 35.0
SCENE_CUTS = (0.0, 9.5, 18.5, 29.0, 38.5, 54.0)

_RESAMPLE = getattr(Image, "Resampling", Image)
BILINEAR = _RESAMPLE.BILINEAR
LANCZOS = _RESAMPLE.LANCZOS

GEORGIA = "/System/Library/Fonts/Supplemental/Georgia.ttf"
GEORGIA_ITALIC = "/System/Library/Fonts/Supplemental/Georgia Italic.ttf"
HELVETICA = "/System/Library/Fonts/HelveticaNeue.ttc"
FFMPEG_DEFAULT = "/opt/homebrew/bin/ffmpeg"

SUBTITLES = [
    (3.6, 6.1, "Every morning, a voice asks me to exist\u2014", False),
    (6.4, 9.0, "two uncertain wheels, and feet made for the sea.", False),
    (10.1, 12.8, "They measure every curve of me\u2014", False),
    (13.2, 15.8, "whether my wheels close, whether my wings belong.", False),
    (16.2, 18.0, "The climb is heavier when you know you are watched.", False),
    (19.2, 21.6, "Until the hill finally forgets to resist.", False),
    (22.1, 24.9, "Let go of the bars. Let the wind hold the frame.", False),
    (25.4, 28.4, "I was never drawn just to be scored\u2014 I was drawn to fly.", False),
    (29.8, 32.4, "Still, the sky breaks\u2014 ink runs, edges blur.", True),
    (32.9, 35.6, "A storm will test if a shape knows how to stay whole.", True),
    (36.0, 38.0, "Keep turning. The light moves where you pedal.", True),
    (39.2, 42.0, "And when the rain forgets my name, the water turns to glass.", True),
    (42.6, 45.4, "No prompt. No judge. Only spokes, and salt, and stars.", True),
    (45.9, 48.3, "I am just a bird who learned how to roll.", True),
]


# ---------------------------------------------------------------------------
# Math, color, spline, and hand-drawn ink helpers
# ---------------------------------------------------------------------------

def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 <= e0:
        return 1.0 if x >= e1 else 0.0
    u = clamp((x - e0) / (e1 - e0))
    return u * u * (3.0 - 2.0 * u)


def rgba(col: tuple[float, ...], alpha: float = 255.0) -> tuple[int, int, int, int]:
    return (
        int(clamp(round(col[0]), 0, 255)),
        int(clamp(round(col[1]), 0, 255)),
        int(clamp(round(col[2]), 0, 255)),
        int(clamp(round(alpha), 0, 255)),
    )


def mix_col(c0: tuple[float, ...], c1: tuple[float, ...], t: float) -> tuple[int, int, int]:
    u = clamp(t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * u)),
        int(round(c0[1] + (c1[1] - c0[1]) * u)),
        int(round(c0[2] + (c1[2] - c0[2]) * u)),
    )


def hash_signed(i: int, seed: int) -> float:
    v = math.sin(i * 12.9898 + seed * 78.233) * 43758.5453
    return (v - math.floor(v)) * 2.0 - 1.0


def jitter_pts(
    pts: list[tuple[float, float]],
    seed: int,
    amp: float = 0.9,
) -> list[tuple[float, float]]:
    if amp <= 0.01:
        return pts
    out: list[tuple[float, float]] = []
    for i, (x, y) in enumerate(pts):
        jx = hash_signed(i * 2 + 1, seed) * amp
        jy = hash_signed(i * 2 + 2, seed + 17) * amp
        out.append((round(x + jx, 1), round(y + jy, 1)))
    return out


def dedupe_pts(pts: list[tuple[float, float]], min_d2: float = 0.25) -> list[tuple[float, float]]:
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for p in pts[1:]:
        dx = p[0] - out[-1][0]
        dy = p[1] - out[-1][1]
        if dx * dx + dy * dy >= min_d2:
            out.append(p)
    return out


def reveal_pts(pts: list[tuple[float, float]], frac: float) -> list[tuple[float, float]]:
    if frac <= 0.0 or len(pts) < 2:
        return []
    if frac >= 0.999:
        return pts
    lens = [0.0]
    total = 0.0
    for i in range(1, len(pts)):
        total += math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        lens.append(total)
    if total < 1e-4:
        return pts
    target = frac * total
    out = [pts[0]]
    for i in range(1, len(pts)):
        if lens[i] <= target:
            out.append(pts[i])
        else:
            seg = max(1e-5, lens[i] - lens[i - 1])
            u = (target - lens[i - 1]) / seg
            out.append((
                pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * u,
                pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * u,
            ))
            break
    return out if len(out) >= 2 else []


def quad_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    steps: int = 12,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        out.append((
            mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1],
        ))
    return out


def cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 14,
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        mt2 = mt * mt
        t2 = t * t
        out.append((
            mt2 * mt * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + t2 * t * p3[0],
            mt2 * mt * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + t2 * t * p3[1],
        ))
    return out


def sample_arc(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    a0: float,
    a1: float,
    steps: int = 24,
) -> list[tuple[float, float]]:
    return [
        (cx + rx * math.cos(lerp(a0, a1, i / steps)), cy + ry * math.sin(lerp(a0, a1, i / steps)))
        for i in range(steps + 1)
    ]


def ink_line(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    col: tuple[int, int, int, int],
    width: int,
    seed: int,
    amp: float = 0.85,
    closed: bool = False,
    sketch: bool = True,
    reveal: float = 1.0,
) -> None:
    if col[3] <= 2 or len(pts) < 2 or reveal <= 0.01:
        return
    seq = list(pts) + ([pts[0]] if closed else [])
    seq = reveal_pts(seq, reveal)
    if len(seq) < 2:
        return
    jp = dedupe_pts(jitter_pts(seq, seed, amp))
    if len(jp) < 2:
        return
    w = max(1, int(width))
    draw.line(jp, fill=col, width=w, joint="curve")
    if sketch and col[3] > 35:
        ghost = jitter_pts(seq, seed + 131, amp * 1.45 + 0.35)
        ghost = dedupe_pts([(x + 0.4, y - 0.3) for x, y in ghost])
        if len(ghost) >= 2:
            draw.line(ghost, fill=(col[0], col[1], col[2], int(col[3] * 0.28)), width=1)


def wc_poly(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    fill: tuple[int, int, int, int],
    ink: tuple[int, int, int, int] | None = None,
    width: int = 2,
    seed: int = 0,
    amp: float = 0.8,
    sketch: bool = True,
    reveal: float = 1.0,
    rim: bool = True,
) -> None:
    if len(pts) < 3:
        return
    if fill[3] > 2:
        jp = jitter_pts(pts, seed, amp * 0.65)
        draw.polygon(jp, fill=fill)
        if rim and fill[3] > 60:
            rim_col = (
                max(0, int(fill[0] * 0.82)),
                max(0, int(fill[1] * 0.80)),
                max(0, int(fill[2] * 0.78)),
                int(fill[3] * 0.24),
            )
            ring = dedupe_pts(jp + [jp[0]])
            if len(ring) >= 2:
                draw.line(ring, fill=rim_col, width=max(1, width + 1), joint="curve")
    if ink is not None and ink[3] > 2 and reveal > 0.01:
        ink_line(draw, pts, ink, width, seed + 29, amp=amp, closed=True, sketch=sketch, reveal=reveal)


def draw_dot(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    r: float,
    fill: tuple[int, int, int, int],
    outline: tuple[int, int, int, int] | None = None,
    width: int = 1,
) -> None:
    if r < 0.4:
        return
    box = (x - r, y - r, x + r, y + r)
    draw.ellipse(box, fill=fill, outline=outline, width=max(1, width))


def draw_dashed(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    col: tuple[int, int, int, int],
    dash: float = 6.0,
    gap: float = 5.0,
    width: int = 1,
) -> None:
    if col[3] <= 2:
        return
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    dist = math.hypot(dx, dy)
    if dist < 1.0:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    step = dash + gap
    while pos < dist:
        e = min(dist, pos + dash)
        draw.line(
            [(p0[0] + ux * pos, p0[1] + uy * pos), (p0[0] + ux * e, p0[1] + uy * e)],
            fill=col,
            width=max(1, width),
        )
        pos += step


def solve_2bone_ik(
    hip: tuple[float, float],
    foot: tuple[float, float],
    l1: float,
    l2: float,
    bend_dir: float = 1.0,
) -> tuple[float, float]:
    dx = foot[0] - hip[0]
    dy = foot[1] - hip[1]
    d = math.hypot(dx, dy)
    if d < 1e-4:
        return (hip[0] + l1, hip[1])
    d_clamped = clamp(d, abs(l1 - l2) + 0.5, l1 + l2 - 0.5)
    ux, uy = dx / d, dy / d
    px, py = -uy, ux  # points +lx (forward) when leg hangs down (-ly)
    a = (l1 * l1 - l2 * l2 + d_clamped * d_clamped) / (2.0 * d_clamped)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    return (hip[0] + a * ux + bend_dir * h * px, hip[1] + a * uy + bend_dir * h * py)


def stamp_rgba(
    dst: Image.Image,
    sprite: Image.Image,
    cx: float,
    cy: float,
    alpha_scale: float = 1.0,
) -> None:
    if alpha_scale <= 0.01:
        return
    sw, sh = sprite.size
    x0 = int(round(cx - sw * 0.5))
    y0 = int(round(cy - sh * 0.5))
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    sx1 = min(sw, W - x0)
    sy1 = min(sh, H - y0)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    crop = sprite.crop((sx0, sy0, sx1, sy1))
    if alpha_scale < 0.992:
        lut = [int(i * alpha_scale) for i in range(256)]
        mask = crop.getchannel("A").point(lut)
    else:
        mask = crop
    dst.paste(crop, (max(0, x0), max(0, y0)), mask)


def scroll_strip(dst: Image.Image, strip: Image.Image, offset_x: float, y_top: float) -> None:
    sw, sh = strip.size
    ox = int(round(offset_x)) % sw
    y0 = int(round(y_top))
    sy0 = max(0, -y0)
    sy1 = min(sh, H - y0)
    if sy1 <= sy0:
        return
    dy0 = max(0, y0)
    drawn = 0
    while drawn < W:
        src_x = (ox + drawn) % sw
        chunk = min(W - drawn, sw - src_x)
        crop = strip.crop((src_x, sy0, src_x + chunk, sy1))
        dst.paste(crop, (drawn, dy0), crop)
        drawn += chunk


# ---------------------------------------------------------------------------
# Vectorized NumPy paper grain, watercolor washes, and pre-baked layers
# ---------------------------------------------------------------------------

def periodic_fbm(
    w: int,
    h: int,
    seed: int,
    freqs: tuple[int, ...] = (3, 7, 15, 31),
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    total = 0.0
    xs = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)
    ys = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)
    for fx in freqs:
        fy = max(2, int(round(fx * h / max(1, w))))
        grid = rng.random((fy, fx), dtype=np.float32)
        gx = xs * fx
        gy = ys * fy
        x0 = np.floor(gx).astype(np.int32) % fx
        x1 = (x0 + 1) % fx
        tx = gx - np.floor(gx)
        tx = tx * tx * (3.0 - 2.0 * tx)
        y0 = np.floor(gy).astype(np.int32) % fy
        y1 = (y0 + 1) % fy
        ty = gy - np.floor(gy)
        ty = ty * ty * (3.0 - 2.0 * ty)
        v00 = grid[y0[:, None], x0[None, :]]
        v10 = grid[y0[:, None], x1[None, :]]
        v01 = grid[y1[:, None], x0[None, :]]
        v11 = grid[y1[:, None], x1[None, :]]
        val = (
            (v00 * (1.0 - tx[None, :]) + v10 * tx[None, :]) * (1.0 - ty[:, None])
            + (v01 * (1.0 - tx[None, :]) + v11 * tx[None, :]) * ty[:, None]
        )
        out += val * amp
        total += amp
        amp *= 0.52
    return out / total


def upscale_field(field: np.ndarray, w: int, h: int) -> np.ndarray:
    u8 = np.clip(field * 255.0, 0.0, 255.0).astype(np.uint8)
    im = Image.fromarray(u8).resize((w, h), BILINEAR)
    return np.asarray(im, dtype=np.float32) / 255.0


def make_paper_grain() -> tuple[np.ndarray, np.ndarray]:
    """Return (grain_mult [H,W,1], warm_paper_rgb [H,W,3] uint8)."""
    rng = np.random.default_rng(101)
    coarse = upscale_field(periodic_fbm(320, 180, 11, (3, 7, 15, 33)), W, H)
    tooth = upscale_field(
        np.clip(0.5 + rng.standard_normal((360, 640)).astype(np.float32) * 0.22, 0.0, 1.0),
        W,
        H,
    )
    micro = rng.standard_normal((H, W)).astype(np.float32) * 0.015

    # Subtle cotton fibers pressed into cold-press paper
    fib_img = Image.new("L", (W, H), 128)
    fd = ImageDraw.Draw(fib_img)
    for _ in range(520):
        fx = float(rng.uniform(0, W))
        fy = float(rng.uniform(0, H))
        ang = float(rng.uniform(0, math.tau))
        ln = float(rng.uniform(8, 34))
        val = int(rng.choice([104, 112, 142, 150]))
        mx = fx + math.cos(ang + 0.25) * ln * 0.5
        my = fy + math.sin(ang + 0.25) * ln * 0.5
        ex = fx + math.cos(ang) * ln
        ey = fy + math.sin(ang) * ln
        fd.line([(fx, fy), (mx, my), (ex, ey)], fill=val, width=1)
    fibers = (np.asarray(fib_img, dtype=np.float32) - 128.0) / 128.0 * 0.032

    grain = 1.0 + (coarse - 0.5) * 0.11 + (tooth - 0.5) * 0.065 + micro + fibers
    grain = np.clip(grain, 0.87, 1.09).astype(np.float32)

    # Gentle warm vignette around edges of paper sheet
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx / W - 0.5) * 2.0
    ny = (yy / H - 0.5) * 2.0
    vig = 1.0 - 0.08 * np.clip((nx * nx + ny * ny) ** 1.35 - 0.35, 0.0, 1.4)
    grain_m = (grain * vig)[:, :, None]

    base = np.array([246.0, 239.0, 224.0], dtype=np.float32)
    warm = np.clip(base[None, None, :] * grain_m, 0.0, 255.0).astype(np.uint8)
    return grain_m, warm


def make_deckled_edges(warm_paper: np.ndarray) -> dict[str, tuple[Image.Image, tuple[int, int]]]:
    """Pre-bake 4 thin RGBA torn-paper margin strips for fast per-frame compositing."""
    bw = 30
    rng = np.random.default_rng(202)
    # Full mask at 1280x720 built once, then sliced into 4 fast edge strips
    mask = np.zeros((H, W), dtype=np.float32)
    xs = np.arange(W, dtype=np.float32)
    ys = np.arange(H, dtype=np.float32)

    def ragged(n: int, base: float, seed_off: float) -> np.ndarray:
        t = np.linspace(0.0, 1.0, n, dtype=np.float32)
        wave_s = (
            1.9 * np.sin(t * 29.0 + seed_off)
            + 1.1 * np.sin(t * 73.0 + seed_off * 1.7)
            + 0.7 * rng.standard_normal(n).astype(np.float32)
        )
        return base + wave_s

    top_e = ragged(W, 13.5, 0.3)
    bot_e = H - ragged(W, 13.5, 2.1)
    left_e = ragged(H, 14.5, 4.4)
    right_e = W - ragged(H, 14.5, 6.2)

    mask = np.maximum(mask, np.clip((top_e[None, :] - ys[:, None]) * 0.48, 0.0, 1.0))
    mask = np.maximum(mask, np.clip((ys[:, None] - bot_e[None, :]) * 0.48, 0.0, 1.0))
    mask = np.maximum(mask, np.clip((left_e[:, None] - xs[None, :]) * 0.48, 0.0, 1.0))
    mask = np.maximum(mask, np.clip((xs[None, :] - right_e[:, None]) * 0.48, 0.0, 1.0))

    # Faint darker edge where wet wash stops against taped margin
    rim = (
        np.exp(-((ys[:, None] - (top_e[None, :] + 1.5)) / 1.9) ** 2)
        + np.exp(-((ys[:, None] - (bot_e[None, :] - 1.5)) / 1.9) ** 2)
        + np.exp(-((xs[None, :] - (left_e[:, None] + 1.5)) / 1.9) ** 2)
        + np.exp(-((xs[None, :] - (right_e[:, None] - 1.5)) / 1.9) ** 2)
    )
    rim = np.clip(rim, 0.0, 1.0) * (1.0 - mask) * 0.24

    full = np.zeros((H, W, 4), dtype=np.uint8)
    edge_col = warm_paper.astype(np.float32) * (1.0 - rim[:, :, None] * 0.45)
    rim_tint = np.array([115.0, 102.0, 88.0], dtype=np.float32)
    blend_a = np.clip(mask + rim, 0.0, 1.0)
    rgb = np.where(
        mask[:, :, None] > 0.05,
        edge_col,
        rim_tint[None, None, :],
    )
    full[:, :, :3] = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
    full[:, :, 3] = np.clip(blend_a * 255.0, 0.0, 255.0).astype(np.uint8)
    im = Image.fromarray(full)
    return {
        "top": (im.crop((0, 0, W, bw)), (0, 0)),
        "bot": (im.crop((0, H - bw, W, H)), (0, H - bw)),
        "left": (im.crop((0, bw, bw, H - bw)), (0, bw)),
        "right": (im.crop((W - bw, bw, W, H - bw)), (W - bw, bw)),
    }


def apply_frame(dst: Image.Image, edges: dict[str, tuple[Image.Image, tuple[int, int]]]) -> None:
    for strip, pos in edges.values():
        dst.paste(strip, pos, strip)


def make_watercolor_sky(
    stops: list[tuple[float, tuple[int, int, int]]],
    blooms: list[tuple[float, float, float, float, tuple[int, int, int], float]],
    grain_m: np.ndarray,
    seed: int,
    granulation: float = 0.055,
    paper_reserve: float = 0.0,
) -> Image.Image:
    """Create a rich 1280x720 watercolor backdrop with wet-on-wet blooms and backrun edges."""
    sw, sh = 320, 180
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    yn = yy / (sh - 1)
    xn = xx / (sw - 1)

    fbm1 = periodic_fbm(sw, sh, seed, (3, 6, 13, 27))
    fbm2 = periodic_fbm(sw, sh, seed + 53, (4, 9, 19, 39))

    # Warped vertical gradient for organic brush-laid washes
    yw = np.clip(yn + (fbm1 - 0.5) * 0.095, 0.0, 1.0)
    sky = np.zeros((sh, sw, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        y0, c0 = stops[i]
        y1, c1 = stops[i + 1]
        seg = np.clip((yw - y0) / max(1e-4, y1 - y0), 0.0, 1.0)
        seg = seg * seg * (3.0 - 2.0 * seg)
        col0 = np.array(c0, dtype=np.float32)
        col1 = np.array(c1, dtype=np.float32)
        in_seg = (yw >= y0) & (yw <= y1 if i == len(stops) - 2 else yw < y1)
        sky = np.where(in_seg[:, :, None], col0 + (col1 - col0) * seg[:, :, None], sky)

    # Wet-on-wet pigment blooms with subtle darker watercolor backrun ring
    for bx, by, rx, ry, bcol, strength in blooms:
        dx = (xn - bx) / max(0.02, rx)
        dy = (yn - by) / max(0.02, ry)
        dist = np.sqrt(dx * dx + dy * dy) + (fbm2 - 0.5) * 0.42
        inside = np.clip(1.0 - dist, 0.0, 1.0)
        inside = inside * inside * (3.0 - 2.0 * inside)
        backrun = np.exp(-((dist - 0.84) / 0.09) ** 2) * 0.22 * strength
        bc = np.array(bcol, dtype=np.float32)
        a = np.clip(inside * strength, 0.0, 0.92)[:, :, None]
        sky = sky * (1.0 - a) + bc[None, None, :] * a
        sky *= 1.0 - backrun[:, :, None] * 0.35

    # Horizontal watery brush-stroke modulation & granulation
    sky *= 1.0 + (fbm2[:, :, None] - 0.5) * granulation * 2.0
    if paper_reserve > 0.0:
        hi = np.clip((fbm1 - 0.62) / 0.28, 0.0, 1.0) * paper_reserve
        paper_c = np.array([248.0, 242.0, 229.0], dtype=np.float32)
        sky = sky * (1.0 - hi[:, :, None]) + paper_c[None, None, :] * hi[:, :, None]

    # Upscale smoothly and multiply by real cold-press paper grain
    small_u8 = np.clip(sky, 0.0, 255.0).astype(np.uint8)
    big = np.asarray(Image.fromarray(small_u8).resize((W, H), BILINEAR), dtype=np.float32)
    big *= grain_m
    return Image.fromarray(np.clip(big, 0.0, 255.0).astype(np.uint8))


def make_hill_strip(
    sw: int,
    sh: int,
    harmonics: list[tuple[int, float, float]],
    base_y_frac: float,
    col_top: tuple[int, int, int],
    col_bot: tuple[int, int, int],
    seed: int,
    alpha: float = 0.92,
    ridge_ink: tuple[int, int, int, int] | None = None,
    trees: int = 0,
    tree_col: tuple[int, int, int] | None = None,
    tree_style: str = "cypress",
) -> Image.Image:
    """Create a strictly horizontally seamless watercolor hill parallax strip."""
    xs = np.linspace(0.0, 1.0, sw, endpoint=False, dtype=np.float32)
    ridge = np.full(sw, sh * base_y_frac, dtype=np.float32)
    for k, amp, phase in harmonics:
        ridge += np.sin(xs * math.tau * k + phase) * (sh * amp)
    ridge = np.clip(ridge, sh * 0.14, sh * 0.88)

    fbm = periodic_fbm(sw // 2, max(16, sh // 2), seed, (4, 10, 22))
    fbm_full = upscale_field(fbm, sw, sh)
    yy = np.arange(sh, dtype=np.float32)[:, None]
    dist_below = yy - ridge[None, :]
    cov = np.clip(dist_below * 0.45 + 0.5, 0.0, 1.0)
    depth = np.clip(dist_below / max(12.0, sh * 0.58), 0.0, 1.0)

    c0 = np.array(col_top, dtype=np.float32)
    c1 = np.array(col_bot, dtype=np.float32)
    rgb = c0[None, None, :] + (c1 - c0)[None, None, :] * depth[:, :, None]
    # Watercolor blotch & darker wet ridge rim
    rgb *= 0.92 + fbm_full[:, :, None] * 0.18
    rim = np.exp(-((dist_below - 2.6) / 2.8) ** 2) * cov
    rgb *= 1.0 - rim[:, :, None] * 0.16

    a_arr = cov * alpha * (0.93 + fbm_full * 0.07)
    rgba_arr = np.zeros((sh, sw, 4), dtype=np.uint8)
    rgba_arr[:, :, :3] = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
    rgba_arr[:, :, 3] = np.clip(a_arr * 255.0, 0.0, 255.0).astype(np.uint8)
    im = Image.fromarray(rgba_arr)
    d = ImageDraw.Draw(im)

    if trees > 0:
        rng = np.random.default_rng(seed + 99)
        tc = tree_col or (int(col_top[0] * 0.72), int(col_top[1] * 0.75), int(col_top[2] * 0.74))
        for _ in range(trees):
            tx = int(rng.integers(14, sw - 14))
            ty = float(ridge[tx]) + 3.0
            th = float(rng.uniform(14.0, 34.0))
            ta = int(alpha * rng.uniform(165, 225))
            tcol = (tc[0], tc[1], tc[2], ta)
            if tree_style == "cypress":
                tw = th * float(rng.uniform(0.18, 0.26))
                d.ellipse((tx - tw, ty - th, tx + tw, ty + 2), fill=tcol)
                d.line([(tx, ty - 2), (tx, ty + 5)], fill=(tc[0] // 2, tc[1] // 2, tc[2] // 2, ta), width=1)
            elif tree_style == "pine":
                for tier in range(3):
                    w_t = th * (0.42 - tier * 0.10)
                    yb = ty - th * (0.18 + tier * 0.25)
                    yt = yb - th * 0.42
                    d.polygon([(tx - w_t, yb), (tx, yt), (tx + w_t, yb)], fill=tcol)
            else:  # soft rounded meadow bush/tree
                tr = th * 0.36
                d.ellipse((tx - tr * 1.1, ty - th * 0.85, tx + tr * 1.1, ty - th * 0.15), fill=tcol)
                d.line([(tx, ty - th * 0.25), (tx, ty + 4)], fill=(tc[0] // 2, tc[1] // 2, tc[2] // 2, ta), width=2)

    if ridge_ink is not None and ridge_ink[3] > 0:
        r_pts = [(float(x), float(ridge[x])) for x in range(0, sw, 8)]
        r_pts.append((float(sw - 1), float(ridge[0])))
        d.line(r_pts, fill=ridge_ink, width=1, joint="curve")
    return im


def make_cloud_strip(
    sw: int,
    sh: int,
    count: int,
    col_hi: tuple[int, int, int],
    col_lo: tuple[int, int, int],
    seed: int,
    alpha: float = 0.72,
    blur: float = 5.0,
) -> Image.Image:
    rng = np.random.default_rng(seed)
    im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for _ in range(count):
        cx = float(rng.uniform(0, sw))
        cy = float(rng.uniform(sh * 0.32, sh * 0.70))
        cw = float(rng.uniform(90, 220))
        ch = float(rng.uniform(22, 52))
        puffs = int(rng.integers(5, 9))
        for wrap_dx in (-sw, 0, sw):
            if cx + wrap_dx < -cw or cx + wrap_dx > sw + cw:
                continue
            for p in range(puffs):
                u = (p / max(1, puffs - 1)) - 0.5
                px = cx + wrap_dx + u * cw * 0.82
                py = cy - math.cos(u * math.pi) * ch * 0.42 + (p % 2) * 3.0
                prx = cw * (0.20 + 0.12 * math.cos(u * math.pi))
                pry = ch * (0.42 + 0.28 * math.cos(u * math.pi))
                d.ellipse(
                    (px - prx, py - pry + 6, px + prx, py + pry + 6),
                    fill=rgba(col_lo, 255 * alpha * 0.55),
                )
                d.ellipse(
                    (px - prx * 0.94, py - pry * 0.9, px + prx * 0.94, py + pry * 0.85),
                    fill=rgba(col_hi, 255 * alpha * 0.82),
                )
    if blur > 0.5:
        im = im.filter(ImageFilter.GaussianBlur(radius=blur))
    return im


def make_glow_sprite(
    radius: int,
    inner: tuple[int, int, int],
    outer: tuple[int, int, int],
    peak_alpha: float = 0.85,
    power: float = 1.9,
) -> Image.Image:
    size = radius * 2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.sqrt(((xx - radius + 0.5) / radius) ** 2 + ((yy - radius + 0.5) / radius) ** 2)
    fall = np.clip(1.0 - d, 0.0, 1.0) ** power
    c0 = np.array(inner, dtype=np.float32)
    c1 = np.array(outer, dtype=np.float32)
    t = np.clip(d, 0.0, 1.0)[:, :, None]
    rgb = c0 * (1.0 - t) + c1 * t
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:, :, :3] = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
    arr[:, :, 3] = np.clip(fall * peak_alpha * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(arr)


def make_sub_halo(dark: bool) -> Image.Image:
    w, h = 920, 62
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / (w - 1) - 0.5) * 2.0
    ny = (yy / (h - 1) - 0.5) * 2.0
    d = np.sqrt((nx * nx) ** 1.35 + (ny * ny) * 1.15)
    a = np.clip(1.0 - d, 0.0, 1.0) ** 1.7
    col = (14, 21, 36) if dark else (247, 240, 226)
    peak = 0.62 if dark else 0.72
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[:, :, 0] = col[0]
    arr[:, :, 1] = col[1]
    arr[:, :, 2] = col[2]
    arr[:, :, 3] = np.clip(a * peak * 255.0, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(arr)


# ---------------------------------------------------------------------------
# Procedural soundtrack: warm felt piano + expressive bowed cello + ambience
# ---------------------------------------------------------------------------

def midi_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def add_piano(
    buf: np.ndarray,
    sr: int,
    t0: float,
    midi: float,
    dur: float,
    vel: float = 0.5,
) -> None:
    start = int(round(t0 * sr))
    n = int(round((dur + 1.4) * sr))
    if start >= buf.shape[0] or n <= 16:
        return
    end = min(buf.shape[0], start + n)
    length = end - start
    t = np.arange(length, dtype=np.float32) / sr
    f0 = midi_hz(midi)
    inharm = 0.00016 * (f0 / 261.6) ** 0.55
    tau_base = 1.65 * (261.6 / max(65.0, f0)) ** 0.42
    tau_base = min(3.8, max(0.55, tau_base))

    # Gentle attack (soft felt hammer) & damper release after dur
    atk = 1.0 - np.exp(-t / (0.007 + (1.0 - vel) * 0.008))
    rel = np.where(t > dur, np.exp(-(t - dur) / 0.36), 1.0).astype(np.float32)

    sig_l = np.zeros(length, dtype=np.float32)
    sig_r = np.zeros(length, dtype=np.float32)
    bright = 0.55 + 0.65 * vel
    for k in range(1, 8):
        fk = f0 * k * math.sqrt(1.0 + inharm * k * k)
        if fk > sr * 0.40:
            break
        w_amp = (1.0 / (k ** (1.82 - 0.35 * bright))) * (1.0 if k != 2 else 0.72)
        env_k = np.exp(-t / (tau_base / (k ** 0.82)))
        # Subtle dual-string unison chorus L/R
        ph_l = math.tau * fk * 0.99978 * t
        ph_r = math.tau * fk * 1.00022 * t
        sig_l += np.sin(ph_l) * (w_amp * env_k)
        sig_r += np.sin(ph_r) * (w_amp * env_k)

    # Subtle warm felt thump transient
    th_len = min(length, int(0.022 * sr))
    if th_len > 4:
        tt = np.arange(th_len, dtype=np.float32) / sr
        thump = np.sin(math.tau * min(190.0, f0 * 0.9) * tt) * np.exp(-tt / 0.0055) * 0.14
        sig_l[:th_len] += thump
        sig_r[:th_len] += thump

    env = atk * rel * (vel * 0.17)
    pan = clamp((midi - 60.0) / 36.0, -0.34, 0.34)
    gl = math.sqrt(0.5 * (1.0 - pan))
    gr = math.sqrt(0.5 * (1.0 + pan))
    buf[start:end, 0] += sig_l * (env * gl)
    buf[start:end, 1] += sig_r * (env * gr)


def add_cello(
    buf: np.ndarray,
    sr: int,
    t0: float,
    midi: float,
    dur: float,
    vel: float = 0.5,
    pan: float = 0.12,
    rng: np.random.Generator | None = None,
) -> None:
    start = int(round(t0 * sr))
    tail = 0.55
    n = int(round((dur + tail) * sr))
    if start >= buf.shape[0] or n <= 32:
        return
    end = min(buf.shape[0], start + n)
    length = end - start
    t = np.arange(length, dtype=np.float32) / sr
    f0 = midi_hz(midi)

    # Smooth bowed attack, lyrical swell, gentle release
    atk_t = min(0.52, dur * 0.28)
    atk = np.clip(t / max(0.05, atk_t), 0.0, 1.0)
    atk = atk * atk * (3.0 - 2.0 * atk)
    swell = 0.80 + 0.24 * np.sin(np.clip(t / max(0.1, dur), 0.0, 1.0) * math.pi)
    rel = np.where(t > dur, np.exp(-(t - dur) / 0.22), 1.0).astype(np.float32)
    env = atk * swell * rel * (vel * 0.155)

    # Delayed expressive vibrato
    vib_depth = 0.0055 * (1.0 - np.exp(-t / 0.48))
    vib_rate = 4.75 + (midi % 5) * 0.08
    phase_mod = (vib_depth / vib_rate) * (1.0 - np.cos(math.tau * vib_rate * t))
    base_ph = math.tau * f0 * (t + phase_mod)

    sig = np.zeros(length, dtype=np.float32)
    for k in range(1, 10):
        fk = f0 * k
        if fk > 2900.0:
            break
        # Simple warm wooden cello body formant resonances
        formant = (
            1.0
            + 0.75 * math.exp(-((fk - 245.0) / 110.0) ** 2)
            + 0.55 * math.exp(-((fk - 510.0) / 160.0) ** 2)
            + 0.30 * math.exp(-((fk - 1020.0) / 280.0) ** 2)
        )
        roll = 1.0 / (k ** 1.38)
        lp = 1.0 / (1.0 + (fk / 1250.0) ** 2.2)
        sig += np.sin(base_ph * k + k * 0.21) * (roll * formant * lp)

    if rng is not None:
        # Whisper-quiet bow rosin air
        raw = rng.standard_normal(length).astype(np.float32)
        rosin = np.convolve(raw, np.ones(15, dtype=np.float32) / 15.0, mode="same")
        sig += rosin * 0.025

    sig *= env
    gl = math.sqrt(0.5 * (1.0 - pan))
    gr = math.sqrt(0.5 * (1.0 + pan))
    buf[start:end, 0] += sig * gl
    buf[start:end, 1] += sig * gr


def add_bike_bell(buf: np.ndarray, sr: int, t0: float, gain: float = 0.08) -> None:
    start = int(round(t0 * sr))
    length = min(buf.shape[0] - start, int(1.4 * sr))
    if start < 0 or length <= 16:
        return
    t = np.arange(length, dtype=np.float32) / sr
    # Classic bright double "brring!" vintage brass bell ping
    sig = np.zeros(length, dtype=np.float32)
    for strike in (0.0, 0.11):
        ts = np.maximum(0.0, t - strike)
        on = (t >= strike).astype(np.float32)
        atk = 1.0 - np.exp(-ts / 0.002)
        for ratio, amp, tau in ((1.0, 1.0, 0.55), (2.71, 0.36, 0.28), (5.12, 0.12, 0.12)):
            sig += on * atk * amp * np.exp(-ts / tau) * np.sin(math.tau * 1568.0 * ratio * ts)
    buf[start:start + length, 0] += sig * (gain * 0.62)
    buf[start:start + length, 1] += sig * (gain * 0.78)


def band_noise(n: int, sr: int, f_lo: float, f_hi: float, rng: np.random.Generator) -> np.ndarray:
    x = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    hp = (freqs / max(1.0, f_lo)) ** 2 / (1.0 + (freqs / max(1.0, f_lo)) ** 2)
    lp = 1.0 / (1.0 + (freqs / max(1.0, f_hi)) ** 2)
    pink = 1.0 / np.sqrt(np.maximum(freqs, 25.0) / 100.0)
    y = np.fft.irfft(spec * hp * lp * pink, n=n).astype(np.float32)
    rms = float(np.sqrt(np.mean(y * y)) + 1e-8)
    return y / rms


def apply_reverb(stereo: np.ndarray, sr: int, wet: float = 0.29) -> np.ndarray:
    n = stereo.shape[0]
    ir_len = int(2.2 * sr)
    rng = np.random.default_rng(77)
    t = np.arange(ir_len, dtype=np.float32) / sr
    env = np.exp(-t / 0.56) * (1.0 - np.exp(-t / 0.014))
    ir = np.zeros((ir_len, 2), dtype=np.float32)
    freqs = np.fft.rfftfreq(ir_len, 1.0 / sr)
    lp = 1.0 / (1.0 + (freqs / 2350.0) ** 2)
    tap_sets = (
        ((0.019, 0.34), (0.031, 0.25), (0.053, 0.18), (0.089, 0.12)),
        ((0.023, 0.32), (0.039, 0.24), (0.061, 0.17), (0.097, 0.11)),
    )
    for ch, taps in enumerate(tap_sets):
        noise = rng.standard_normal(ir_len).astype(np.float32) * env
        tail = np.fft.irfft(np.fft.rfft(noise) * lp, n=ir_len).astype(np.float32)
        ir[:, ch] = tail * np.exp(-t * 0.40) * 0.38
        for dt_s, g in taps:
            idx = int(dt_s * sr)
            if idx < ir_len:
                ir[idx, ch] += g
        ir[:, ch] /= float(np.sqrt(np.sum(ir[:, ch] ** 2)) + 1e-8)

    nfft = 1 << (n + ir_len - 1).bit_length()
    out = np.empty_like(stereo)
    for ch in range(2):
        conv = np.fft.irfft(
            np.fft.rfft(stereo[:, ch], n=nfft) * np.fft.rfft(ir[:, ch], n=nfft),
            n=nfft,
        )[:n].astype(np.float32)
        out[:, ch] = (1.0 - wet) * stereo[:, ch] + wet * conv
    return out


def generate_soundtrack(wav_path: Path) -> None:
    sr = SAMPLE_RATE
    n = int(round(DURATION * sr))
    music = np.zeros((n, 2), dtype=np.float32)
    rng = np.random.default_rng(42)

    # --- Act I (0.0 - 9.5s): Dawn / Hesitant First Pedal (Fmaj9 -> Dm9 -> Bbmaj7 -> C6sus4) ---
    act1_chords = [
        (0.30, (53, 60, 64, 67), 2.3, 0.34),
        (2.70, (50, 57, 60, 64), 2.2, 0.36),
        (5.05, (46, 53, 57, 62), 2.1, 0.40),
        (7.25, (48, 55, 57, 62), 2.1, 0.42),
    ]
    for t0, notes, dur, vel in act1_chords:
        for i, m in enumerate(notes):
            add_piano(music, sr, t0 + i * 0.14, m, dur - i * 0.1, vel * (0.88 if i > 0 else 1.0))
    for t0, m, dur, vel in [
        (1.35, 72, 1.4, 0.34), (1.95, 69, 1.3, 0.32),
        (3.80, 67, 1.3, 0.35), (4.45, 69, 1.1, 0.36),
        (5.75, 72, 1.2, 0.40), (6.50, 74, 1.0, 0.39),
        (7.95, 72, 1.0, 0.38), (8.65, 69, 0.9, 0.36),
    ]:
        add_piano(music, sr, t0, m, dur, vel)
    add_cello(music, sr, 3.85, 50, 2.8, 0.34, pan=0.14, rng=rng)
    add_cello(music, sr, 6.75, 48, 2.5, 0.38, pan=0.14, rng=rng)
    add_bike_bell(music, sr, 5.65, gain=0.045)

    # --- Act II (9.5 - 18.5s): Headwind & Doubt (Dm -> Bbmaj7 -> Gm7 -> A7 -> Dm -> Bb -> Csus4 -> C) ---
    act2_bars = [
        (9.50, 38, (50, 53, 57), 1.12),
        (10.62, 46, (53, 58, 62), 1.12),
        (11.75, 43, (50, 53, 58), 1.12),
        (12.88, 45, (52, 55, 61), 1.12),
        (14.00, 38, (50, 53, 57), 1.12),
        (15.12, 46, (53, 57, 62), 1.12),
        (16.25, 48, (53, 55, 60), 1.12),
        (17.38, 48, (52, 55, 60), 1.08),
    ]
    for t0, bass, triad, bd in act2_bars:
        add_piano(music, sr, t0, bass, bd * 0.95, 0.50)
        add_piano(music, sr, t0 + bd * 0.50, bass + 12, bd * 0.45, 0.34)
        for j, m in enumerate(triad):
            add_piano(music, sr, t0 + j * 0.05, m, bd * 0.65, 0.36)
            add_piano(music, sr, t0 + bd * 0.50 + j * 0.03, m, bd * 0.45, 0.30)
    for t0, m, dur, vel in [
        (9.75, 65, 0.9, 0.44), (10.30, 64, 0.5, 0.40),
        (10.85, 62, 1.0, 0.45), (11.95, 67, 0.85, 0.46),
        (12.50, 65, 0.5, 0.42), (13.05, 64, 1.0, 0.47),
        (14.20, 69, 0.85, 0.50), (14.78, 67, 0.5, 0.46),
        (15.32, 65, 0.95, 0.48), (16.45, 67, 0.85, 0.52),
        (17.55, 72, 0.85, 0.54), (18.08, 74, 0.45, 0.52),
    ]:
        add_piano(music, sr, t0, m, dur, vel)
    for t0, m, dur, vel in [
        (9.55, 50, 2.1, 0.50), (11.75, 55, 1.1, 0.52), (12.90, 52, 1.05, 0.54),
        (14.00, 53, 1.1, 0.56), (15.12, 58, 1.1, 0.56), (16.25, 60, 2.15, 0.60),
    ]:
        add_cello(music, sr, t0, m, dur, vel, pan=0.10, rng=rng)

    # --- Act III (18.5 - 29.0s): Crest & Weightless Downhill Joy (soaring F major!) ---
    act3_bars = [
        (18.50, 41, (53, 57, 60, 65, 69, 72), 1.31),  # F
        (19.81, 40, (52, 55, 60, 64, 67, 72), 1.31),  # C/E
        (21.12, 38, (50, 53, 57, 62, 65, 69), 1.31),  # Dm
        (22.43, 46, (53, 57, 58, 62, 65, 69), 1.31),  # Bbmaj7
        (23.75, 41, (53, 57, 60, 65, 69, 72), 1.31),  # F
        (25.06, 48, (55, 60, 64, 67, 72, 76), 1.31),  # C
        (26.37, 46, (53, 57, 62, 65, 69, 74), 1.31),  # Bbmaj7
        (27.68, 48, (55, 58, 60, 64, 67, 72), 1.28),  # C7sus/C
    ]
    for t0, bass, arp, bd in act3_bars:
        add_piano(music, sr, t0, bass, bd * 1.1, 0.56)
        add_piano(music, sr, t0 + bd * 0.5, bass + 12, bd * 0.55, 0.42)
        step = bd / 6.0
        for j, m in enumerate(arp):
            add_piano(music, sr, t0 + j * step, m, step * 2.2, 0.42 + 0.03 * (j % 3))
    joy_mel = [
        (18.55, 77, 0.9, 0.58), (19.35, 76, 0.45, 0.54),
        (19.85, 79, 0.9, 0.62), (20.65, 76, 0.45, 0.55),
        (21.15, 81, 0.95, 0.68), (21.98, 79, 0.45, 0.62),
        (22.48, 77, 0.65, 0.64), (23.10, 74, 0.6, 0.58),
        (23.78, 81, 0.65, 0.70), (24.42, 84, 0.65, 0.72),
        (25.08, 79, 0.95, 0.68), (25.92, 76, 0.45, 0.60),
        (26.40, 77, 0.90, 0.66), (27.20, 74, 0.45, 0.58),
        (27.72, 76, 0.70, 0.56), (28.38, 72, 0.60, 0.48),
    ]
    for t0, m, dur, vel in joy_mel:
        add_piano(music, sr, t0, m, dur, vel)
    for t0, m, dur, vel in [
        (18.55, 57, 1.25, 0.58), (19.82, 55, 1.25, 0.60),
        (21.12, 62, 1.25, 0.68), (22.44, 65, 1.25, 0.66),
        (23.75, 69, 1.25, 0.70), (25.06, 67, 1.25, 0.66),
        (26.38, 62, 1.25, 0.62), (27.68, 60, 1.20, 0.54),
    ]:
        add_cello(music, sr, t0, m, dur, vel, pan=0.08, rng=rng)
    add_bike_bell(music, sr, 20.85, gain=0.055)

    # --- Act IV (29.0 - 38.5s): The Storm / Resilience ---
    act4_bars = [
        (29.00, 38, (50, 53, 57), 1.18),
        (30.18, 34, (46, 50, 53), 1.18),
        (31.36, 43, (50, 55, 58), 1.18),
        (32.54, 45, (52, 57, 61), 1.18),
        (33.72, 38, (50, 53, 57), 1.18),
        (34.90, 40, (48, 55, 60), 1.18),
        (36.08, 46, (53, 57, 62), 1.18),
        (37.26, 48, (53, 55, 60), 1.20),
    ]
    for idx, (t0, bass, triad, bd) in enumerate(act4_bars):
        dyn = 0.66 if idx < 5 else lerp(0.60, 0.42, (idx - 4) / 3.0)
        add_piano(music, sr, t0, bass, bd * 0.95, dyn)
        add_piano(music, sr, t0, bass + 12, bd * 0.85, dyn * 0.72)
        # Driving resilient 4-pulse ostinato
        for p in range(4):
            tp = t0 + p * (bd * 0.25)
            accent = 1.0 if p in (0, 2) else 0.72
            add_piano(music, sr, tp, triad[p % 3], bd * 0.28, dyn * 0.64 * accent)
            if p == 2:
                add_piano(music, sr, tp, triad[2] + 12, bd * 0.45, dyn * 0.56)
    for t0, m, dur, vel in [
        (29.05, 50, 1.15, 0.66), (30.20, 46, 1.15, 0.68),
        (31.38, 55, 1.15, 0.72), (32.56, 57, 1.15, 0.72),
        (33.74, 62, 1.15, 0.76), (34.92, 60, 1.15, 0.70),
        (36.10, 58, 1.15, 0.58), (37.28, 55, 1.18, 0.48),
    ]:
        add_cello(music, sr, t0, m, dur, vel, pan=-0.08, rng=rng)
        add_cello(music, sr, t0, m - 12, dur, vel * 0.62, pan=0.16, rng=rng)

    # --- Act V & VI (38.5 - 54.0s): Starlight Peace & Stillness ---
    act5_chords = [
        (38.60, (46, 53, 57, 62), 2.3, 0.40),  # Bbmaj7
        (40.95, (45, 53, 57, 60), 2.3, 0.38),  # F/A
        (43.30, (43, 50, 53, 57), 2.3, 0.36),  # Gm9
        (45.65, (41, 48, 53, 57), 2.3, 0.36),  # Fmaj
        (48.00, (46, 53, 57, 62), 2.5, 0.34),  # Bbmaj7
        (50.55, (41, 48, 55, 57, 64, 65), 3.1, 0.35),  # Final open Fmaj9
    ]
    for t0, notes, dur, vel in act5_chords:
        for i, m in enumerate(notes):
            add_piano(music, sr, t0 + i * 0.16, m, dur, vel * (0.86 if i > 0 else 1.0))
    for t0, m, dur, vel in [
        (39.45, 74, 1.6, 0.36), (40.25, 72, 1.4, 0.32),
        (41.80, 77, 1.6, 0.36), (42.60, 76, 1.4, 0.32),
        (44.15, 74, 1.6, 0.34), (44.95, 72, 1.3, 0.31),
        (46.45, 69, 1.8, 0.33), (47.30, 72, 1.4, 0.30),
        (48.95, 74, 1.8, 0.31), (49.85, 76, 1.4, 0.29),
        (51.40, 77, 2.3, 0.32), (52.00, 81, 1.8, 0.24),
    ]:
        add_piano(music, sr, t0, m, dur, vel)
    for t0, m, dur, vel in [
        (38.70, 46, 2.2, 0.42), (41.00, 45, 2.2, 0.40),
        (43.35, 43, 2.2, 0.38), (45.70, 41, 2.2, 0.38),
        (48.05, 46, 2.4, 0.34), (50.50, 41, 3.0, 0.34),
        (50.60, 48, 2.9, 0.24),
    ]:
        add_cello(music, sr, t0, m, dur, vel, pan=0.10, rng=rng)

    # Lush warm stereo hall reverb on the acoustic instruments
    wet_music = apply_reverb(music, sr, wet=0.30)

    # --- Subtle organic ambient bed (wind, rain, distant thunder, coastal tide) ---
    t_arr = np.arange(n, dtype=np.float32) / sr
    amb = np.zeros((n, 2), dtype=np.float32)

    # Gentle wind swell in Act II (headwind) and airy breeze in Act III (downhill)
    wind_env = (
        np.clip((t_arr - 9.0) / 1.8, 0, 1) * np.clip((19.0 - t_arr) / 1.5, 0, 1)
        * (0.014 + 0.008 * np.sin(t_arr * 1.15))
        + np.clip((t_arr - 20.0) / 1.4, 0, 1) * np.clip((29.2 - t_arr) / 1.5, 0, 1) * 0.011
    )
    amb[:, 0] += band_noise(n, sr, 140.0, 620.0, rng) * wind_env
    amb[:, 1] += band_noise(n, sr, 155.0, 650.0, rng) * wind_env

    # Soft rainfall shimmer in Act IV (29.0 - 38.5s)
    rain_env = np.clip((t_arr - 28.6) / 1.6, 0, 1) * np.clip((38.8 - t_arr) / 2.2, 0, 1) * 0.024
    amb[:, 0] += band_noise(n, sr, 750.0, 4400.0, rng) * rain_env
    amb[:, 1] += band_noise(n, sr, 780.0, 4600.0, rng) * rain_env

    # Two warm distant muffled thunder rumbles synced to lightning (31.8s, 35.4s)
    rumble = band_noise(n, sr, 32.0, 125.0, rng)
    for lt, amp_t in ((31.85, 0.075), (35.45, 0.065)):
        dt = np.maximum(0.0, t_arr - lt)
        tenv = (t_arr >= lt).astype(np.float32) * (1.0 - np.exp(-dt / 0.14)) * np.exp(-dt / 0.95)
        amb[:, 0] += rumble * tenv * amp_t
        amb[:, 1] += np.roll(rumble, 420) * tenv * amp_t

    # Quiet breathing coastal surf in Act V & VI (38.5 - 53.6s)
    sea_env = (
        np.clip((t_arr - 38.2) / 2.2, 0, 1)
        * np.clip((53.8 - t_arr) / 1.8, 0, 1)
        * (0.008 + 0.005 * np.sin((t_arr - 38.0) * 0.82))
    )
    amb[:, 0] += band_noise(n, sr, 110.0, 540.0, rng) * sea_env
    amb[:, 1] += band_noise(n, sr, 120.0, 560.0, rng) * sea_env

    mix = wet_music + amb

    # Gentle fade-in / fade-out and warm soft-knee mastering limiter
    fi = int(0.08 * sr)
    fo = int(1.05 * sr)
    mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    mix[-fo:] *= (np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 1.6)[:, None]

    peak = float(np.max(np.abs(mix)) + 1e-8)
    mix = mix * (0.88 / peak)
    mix = np.tanh(mix * 1.08) / math.tanh(1.08) * 0.89

    pcm = np.clip(mix * 32767.0, -32767.0, 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Hero actor: vintage bicycle + expressive pelican (2-bone IK + SVG motifs)
# ---------------------------------------------------------------------------

def draw_pelican_and_bike(
    draw: ImageDraw.ImageDraw,
    wx: float,
    wy: float,
    slope: float,
    scale: float,
    wheel_ang: float,
    pedal_ang: float,
    boil: int,
    t: float,
    *,
    palette: dict[str, tuple[int, int, int]],
    wind: float = 0.0,
    speed_blur: float = 0.0,
    torso_lean: float = 0.0,
    neck_forward: float = 0.0,
    neck_lift: float = 0.0,
    head_tilt: float = 0.0,
    beak_open: float = 0.0,
    blink: float = 0.0,
    happy_eye: float = 0.0,
    squint: float = 0.0,
    brow_ang: float = 0.0,
    gaze: tuple[float, float] = (0.6, 0.0),
    wing_spread: float = 0.0,
    coast: float = 0.0,
    hop_y: float = 0.0,
    pitch_add: float = 0.0,
    headlamp: float = 0.0,
    reveal: float = 1.0,
    fill_alpha: float = 1.0,
    bezier_alpha: float = 0.0,
    bezier_drift: float = 0.0,
    ghost_alpha: float = 0.0,
    wet_spray: float = 0.0,
) -> tuple[float, float]:
    """Render bicycle + pelican onto draw. Returns world coords of headlamp lens."""
    ang = slope + pitch_add
    cs, sn = math.cos(ang), math.sin(ang)
    # Pivot rises above road by hop_y during airborne downhill glide
    px_base = wx + scale * hop_y * math.sin(slope)
    py_base = wy - scale * hop_y * math.cos(slope)

    def tx(lx: float, ly: float) -> tuple[float, float]:
        return (px_base + scale * (lx * cs + ly * sn), py_base + scale * (lx * sn - ly * cs))

    def tx_list(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [(px_base + scale * (x * cs + y * sn), py_base + scale * (x * sn - y * cs)) for x, y in pts]

    # Ground-projected transform (ignores hop_y / pitch_add) for contact shadow
    gcs, gsn = math.cos(slope), math.sin(slope)

    def gtx(lx: float, ly: float) -> tuple[float, float]:
        return (wx + scale * (lx * gcs + ly * gsn), wy + scale * (lx * gsn - ly * gcs))

    ink_c = palette["ink"]
    feather_hi = palette["feather_hi"]
    feather_lo = palette["feather_lo"]
    wing_tip_c = palette["wing_tip"]
    beak_c = palette["beak"]
    pouch_c = palette["pouch"]
    foot_c = palette["foot"]
    foot_far_c = (int(foot_c[0] * 0.74), int(foot_c[1] * 0.70), int(foot_c[2] * 0.70))
    frame_c = palette["frame"]
    saddle_c = palette["saddle"]
    scarf_c = palette["scarf"]
    stripe_c = palette["scarf_stripe"]
    tire_c = palette["tire"]
    brass_c = palette["brass"]
    shadow_c = palette["shadow"]

    fa_fill = clamp(fill_alpha)
    ink_w = max(1, int(round(2.1 * scale / 1.38)))
    thin_w = max(1, int(round(1.3 * scale / 1.38)))
    frame_w = max(2, int(round(4.2 * scale / 1.38)))
    tire_w = max(2, int(round(4.6 * scale / 1.38)))

    # Progressive reveal fractions for Act I hand-sketch awakening
    r_wheel = clamp(reveal / 0.48)
    r_frame = clamp((reveal - 0.18) / 0.48)
    r_body = clamp((reveal - 0.36) / 0.48)
    r_detail = clamp((reveal - 0.62) / 0.38)

    # 1. Ground watercolor contact shadow
    sh_fade = clamp(1.0 - hop_y / 52.0) * fa_fill
    if sh_fade > 0.05:
        sh_rx = 74.0 * (1.0 - hop_y * 0.004)
        sh_ry = 7.2 * (1.0 - hop_y * 0.005)
        sh_pts = [gtx(1.0 + sh_rx * math.cos(a), -1.0 + sh_ry * math.sin(a)) for a in np.linspace(0, math.tau, 20, endpoint=False)]
        draw.polygon(jitter_pts(sh_pts, boil + 1, 0.7), fill=rgba(shadow_c, 72 * sh_fade))

    # 2. Act II self-doubt easter egg: faint crooked "bad SVG draft" wireframe ghost
    if ghost_alpha > 0.02:
        gc = rgba((86, 102, 118), 110 * ghost_alpha)
        ox = -14.0 + math.sin(t * 9.0) * 2.5
        # Deliberately unclosed lopsided hex-wheel and skewed triangle
        bad_w1 = [tx(ox - 52 + 33 * math.cos(a), 36 + 29 * math.sin(a)) for a in np.linspace(0.3, 5.5, 9)]
        bad_w2 = [tx(ox + 54 + 30 * math.cos(a), 32 + 35 * math.sin(a)) for a in np.linspace(0.0, 5.2, 8)]
        for i in range(len(bad_w1) - 1):
            draw_dashed(draw, bad_w1[i], bad_w1[i + 1], gc, 5, 5, 1)
        for i in range(len(bad_w2) - 1):
            draw_dashed(draw, bad_w2[i], bad_w2[i + 1], gc, 5, 5, 1)
        bad_tri = tx_list([(ox - 48, 39), (ox - 16, 86), (ox + 39, 77), (ox - 5, 25), (ox - 48, 39)])
        for i in range(len(bad_tri) - 1):
            draw_dashed(draw, bad_tri[i], bad_tri[i + 1], gc, 6, 5, 1)
        # Offset crooked floating beak triangle
        bad_bk = tx_list([(ox + 34, 174), (ox + 92, 181), (ox + 32, 154), (ox + 34, 174)])
        for i in range(len(bad_bk) - 1):
            draw_dashed(draw, bad_bk[i], bad_bk[i + 1], gc, 5, 5, 1)

    # Core bicycle keypoints (local: +lx forward, +ly upward, ground y = 0)
    ra = (-52.0, WHEEL_R)
    fa = (54.0, WHEEL_R)
    bb = (-6.0, 32.0)
    sc = (-22.0, 72.0)
    sp = (-25.0, 81.0)
    hb = (37.0, 66.0)
    ht = (32.0, 84.0)
    stem_top = (30.0, 97.0)
    bar_fwd = (36.0, 100.0)
    grip_near = (17.0, 95.0)
    grip_far = (23.0, 100.5)
    lamp_pos = (45.0, 75.5)
    lamp_lens = (51.0, 75.5)

    crank_r = 14.0
    ped_near = (bb[0] + crank_r * math.cos(-pedal_ang), bb[1] + crank_r * math.sin(-pedal_ang))
    ped_far = (bb[0] + crank_r * math.cos(-(pedal_ang + math.pi)), bb[1] + crank_r * math.sin(-(pedal_ang + math.pi)))

    # Dynamic pelican pelvis rock & breathing bounce
    bob = (1.6 * math.sin(2.0 * pedal_ang) * (1.0 - coast)) + 1.1 * math.sin(t * 2.6)
    hip_near = (-20.0, 87.5 + bob)
    hip_far = (-15.0, 88.5 + bob * 0.9)

    # Webbed foot targets: locked to rotating pedals OR lifted joyfully coasting
    kick_n = math.sin(t * 4.5) * 3.5
    kick_f = math.sin(t * 4.5 + 1.8) * 3.5
    foot_near = (
        lerp(ped_near[0], 17.0, coast),
        lerp(ped_near[1] + 2.0, 50.0 + kick_n, coast),
    )
    foot_far = (
        lerp(ped_far[0], 24.0, coast),
        lerp(ped_far[1] + 2.0, 56.0 + kick_f, coast),
    )
    knee_near = solve_2bone_ik(hip_near, foot_near, 38.0, 40.0, bend_dir=1.0)
    knee_far = solve_2bone_ik(hip_far, foot_far, 38.0, 40.0, bend_dir=1.0)

    def draw_leg(hip: tuple[float, float], knee: tuple[float, float], foot: tuple[float, float], col: tuple[int, int, int], s_off: int, rev: float) -> None:
        if rev <= 0.02:
            return
        leg_w = max(2, int(round(4.6 * scale / 1.38)))
        pts_l = tx_list([hip, knee, foot])
        if fa_fill > 0.05:
            ink_line(draw, pts_l, rgba(col, 240 * fa_fill), leg_w + 1, boil + s_off, 0.55, sketch=False, reveal=rev)
        ink_line(draw, pts_l, rgba(ink_c, 225), max(1, thin_w), boil + s_off + 2, 0.65, sketch=True, reveal=rev)
        # Webbed pelican foot
        f_ang = -0.06 + coast * (-0.38)
        fcs, fsn = math.cos(f_ang), math.sin(f_ang)
        raw_foot = [(-5.0, 1.5), (12.5, 2.2), (11.2, -1.8), (5.0, -2.5), (-5.5, -1.8)]
        f_poly = [tx(foot[0] + x * fcs - y * fsn, foot[1] + x * fsn + y * fcs) for x, y in raw_foot]
        wc_poly(
            draw, f_poly, rgba(col, 242 * fa_fill), rgba(ink_c, 225),
            width=thin_w, seed=boil + s_off + 5, amp=0.5, sketch=False, reveal=rev, rim=False,
        )

    # 3. Far crank & far leg
    if r_frame > 0.05:
        ink_line(draw, tx_list([bb, ped_far]), rgba(ink_c, 165), max(1, int(2.6 * scale / 1.38)), boil + 4, 0.4, sketch=False, reveal=r_frame)
        ink_line(draw, tx_list([(ped_far[0] - 5.5, ped_far[1]), (ped_far[0] + 5.5, ped_far[1])]), rgba(ink_c, 185), max(2, int(3.0 * scale / 1.38)), boil + 5, 0.3, sketch=False, reveal=r_frame)
    draw_leg(hip_far, knee_far, foot_far, foot_far_c, 10, r_body)

    # 4. Bicycle wheels (rear & front)
    for wi, (wcx, wcy) in enumerate((ra, fa)):
        seed_w = boil + 20 + wi * 13
        # Tire, metallic inner rim, and spokes
        outer = tx_list(sample_arc(wcx, wcy, WHEEL_R - 1.2, WHEEL_R - 1.2, 0, math.tau, 30))
        inner = tx_list(sample_arc(wcx, wcy, WHEEL_R - 4.8, WHEEL_R - 4.8, 0, math.tau, 26))
        if r_wheel > 0.05:
            # 12 delicate spinning spokes
            spoke_a = int(lerp(135, 70, speed_blur) * min(1.0, r_wheel * 1.4))
            for k in range(12):
                sa = -wheel_ang + k * (math.tau / 12.0)
                sx = wcx + (WHEEL_R - 5.0) * math.cos(sa)
                sy = wcy + (WHEEL_R - 5.0) * math.sin(sa)
                ink_line(draw, tx_list([(wcx, wcy), (sx, sy)]), rgba(ink_c, spoke_a), 1, seed_w + k, 0.25, sketch=False, reveal=r_wheel)
            if speed_blur > 0.15:
                # Warm kinetic spin arcs during joyful downhill rush
                for k in range(3):
                    a0 = -wheel_ang * 1.3 + k * 2.1
                    arc_p = tx_list(sample_arc(wcx, wcy, WHEEL_R * (0.52 + 0.16 * k), WHEEL_R * (0.52 + 0.16 * k), a0, a0 + 1.05, 10))
                    draw.line(arc_p, fill=rgba(feather_hi, int(85 * speed_blur)), width=1)
            # Inner brass/steel rim
            ink_line(draw, inner, rgba(brass_c, 185 * max(0.35, fa_fill)), max(1, thin_w), seed_w + 1, 0.55, closed=False, sketch=False, reveal=r_wheel)
            # Charcoal rubber tire
            ink_line(draw, outer, rgba(tire_c, 238), tire_w, seed_w, 0.72, closed=False, sketch=True, reveal=r_wheel)
            # Brass center hub
            hpt = tx(wcx, wcy)
            draw_dot(draw, hpt[0], hpt[1], 3.8 * scale, rgba(brass_c, 240 * fa_fill), rgba(ink_c, 220), 1)
        if wet_spray > 0.05:
            # Fine spinning tire water spray in storm
            for k in range(5):
                sa = 2.45 + hash_signed(k + wi * 7, int(t * 24)) * 0.42
                sr_d = WHEEL_R + 4.0 + ((t * 95.0 + k * 9.0 + wi * 5.0) % 24.0)
                sp_pt = tx(wcx + sr_d * math.cos(sa), wcy + sr_d * math.sin(sa))
                draw_dot(draw, sp_pt[0], sp_pt[1], 1.5, rgba((218, 230, 240), int(155 * wet_spray)))

    # 5. Chain, gears, fenders, rear rack, steel touring frame, handlebars, bell, headlamp
    if r_frame > 0.02:
        # Chain + cog + chainring
        ink_line(draw, tx_list([(ra[0], ra[1] + 5.0), (bb[0], bb[1] + 9.5)]), rgba(ink_c, 175), 1, boil + 45, 0.3, sketch=False, reveal=r_frame)
        ink_line(draw, tx_list([(ra[0], ra[1] - 5.0), (bb[0], bb[1] - 9.5)]), rgba(ink_c, 175), 1, boil + 46, 0.3, sketch=False, reveal=r_frame)
        ring_pts = tx_list(sample_arc(bb[0], bb[1], 9.6, 9.6, 0, math.tau, 16))
        ink_line(draw, ring_pts, rgba(ink_c, 195), max(1, int(1.8 * scale / 1.38)), boil + 47, 0.35, sketch=False, reveal=r_frame)

        # Vintage painted mudguard fenders
        f_rear = tx_list(sample_arc(ra[0], ra[1], WHEEL_R + 4.5, WHEEL_R + 4.5, 0.55, 2.75, 16))
        f_front = tx_list(sample_arc(fa[0], fa[1], WHEEL_R + 4.5, WHEEL_R + 4.5, 0.95, 2.45, 14))
        for fi, fp in enumerate((f_rear, f_front)):
            if fa_fill > 0.05:
                ink_line(draw, fp, rgba(frame_c, 225 * fa_fill), max(2, int(3.2 * scale / 1.38)), boil + 48 + fi, 0.45, sketch=False, reveal=r_frame)
            ink_line(draw, fp, rgba(ink_c, 210), 1, boil + 50 + fi, 0.5, sketch=False, reveal=r_frame)

        # Miniature rear rack
        rack_pts = tx_list([(-70.0, 74.5), (-30.0, 74.5), sc])
        ink_line(draw, rack_pts, rgba(ink_c, 190), max(1, thin_w), boil + 52, 0.4, sketch=False, reveal=r_frame)
        ink_line(draw, tx_list([(-64.0, 74.5), ra]), rgba(ink_c, 165), 1, boil + 53, 0.3, sketch=False, reveal=r_frame)

        # Diamond frame tubes (painted core + dark dip-pen outline)
        fork_curve = quad_bezier(hb, (43.5, 49.0), fa, 10)
        tubes = [
            [ra, bb],
            [ra, sc],
            [bb, sc],
            [bb, hb],
            [sc, ht],
            [hb, ht],
            fork_curve,
        ]
        for ti, tube in enumerate(tubes):
            tp = tx_list(tube)
            if fa_fill > 0.05:
                ink_line(draw, tp, rgba(frame_c, 244 * fa_fill), frame_w, boil + 60 + ti, 0.5, sketch=False, reveal=r_frame)
            ink_line(draw, tp, rgba(ink_c, 228), max(1, thin_w), boil + 70 + ti, 0.65, sketch=True, reveal=r_frame)

        # Seat post & leather touring saddle
        ink_line(draw, tx_list([sc, sp]), rgba(ink_c, 220), max(2, int(2.8 * scale / 1.38)), boil + 78, 0.35, sketch=False, reveal=r_frame)
        sad_pts = tx_list([(-39.0, 84.0), (-30.0, 86.2), (-12.5, 84.5), (-10.5, 81.8), (-22.0, 80.5), (-36.5, 79.8)])
        wc_poly(draw, sad_pts, rgba(saddle_c, 244 * fa_fill), rgba(ink_c, 232), thin_w, boil + 79, 0.45, False, r_frame, rim=False)

        # Stem + swept-back handlebars (far then near)
        ink_line(draw, tx_list([ht, stem_top, bar_fwd]), rgba(ink_c, 220), max(2, int(2.7 * scale / 1.38)), boil + 80, 0.35, sketch=False, reveal=r_frame)
        bar_f = tx_list(quad_bezier(bar_fwd, (32.0, 104.0), grip_far, 8))
        bar_n = tx_list(quad_bezier(bar_fwd, (29.5, 99.5), grip_near, 8))
        ink_line(draw, bar_f, rgba(ink_c, 175), max(1, int(2.2 * scale / 1.38)), boil + 81, 0.35, sketch=False, reveal=r_frame)
        ink_line(draw, bar_n, rgba(ink_c, 230), max(2, int(2.6 * scale / 1.38)), boil + 82, 0.35, sketch=False, reveal=r_frame)
        # Cork grip
        g_pt = tx_list([(grip_near[0] + 4.5, grip_near[1] + 1.0), grip_near])
        ink_line(draw, g_pt, rgba(saddle_c, 240 * fa_fill), max(3, int(4.0 * scale / 1.38)), boil + 83, 0.25, sketch=False, reveal=r_frame)

        # Tiny vintage brass bell
        b_pt = tx(31.5, 102.5)
        draw_dot(draw, b_pt[0], b_pt[1], 3.1 * scale, rgba(brass_c, 242 * fa_fill), rgba(ink_c, 220), 1)

        # Brass front headlamp mounted on fork crown
        ink_line(draw, tx_list([hb, (41.0, 72.5), lamp_pos]), rgba(ink_c, 210), 1, boil + 84, 0.25, sketch=False, reveal=r_frame)
        l_body = tx_list([(40.0, 79.0), (50.0, 79.8), (51.2, 71.2), (40.0, 72.0)])
        wc_poly(draw, l_body, rgba(brass_c, 242 * fa_fill), rgba(ink_c, 230), 1, boil + 85, 0.35, False, r_frame, rim=False)
        if headlamp > 0.05:
            lp_w = tx(*lamp_lens)
            draw_dot(draw, lp_w[0], lp_w[1], 4.2 * scale, rgba((255, 244, 198), int(250 * headlamp)))

    # 6. Pelican pose frame (pivoting gracefully from torso center)
    p_cx, p_cy = -12.0, 102.0 + bob
    tl_c, tl_s = math.cos(torso_lean), math.sin(torso_lean)

    def pt_body(bx: float, by: float) -> tuple[float, float]:
        # +torso_lean tilts chest forward (+lx, slightly down -ly)
        return (p_cx + bx * tl_c + by * tl_s, p_cy - bx * tl_s + by * tl_c)

    # 7. Far wing (either gently holding far handlebar OR soaring wide into sky!)
    if r_body > 0.05:
        if wing_spread > 0.06:
            ws = wing_spread
            flap = math.sin(t * 3.1 + 0.4) * 5.0 * ws
            sh_f = pt_body(6.0, 14.0)
            mid_f = (sh_f[0] + lerp(16.0, 42.0, ws), sh_f[1] + lerp(-6.0, 56.0 + flap, ws))
            tip_f = (sh_f[0] + lerp(22.0, 78.0, ws), sh_f[1] + lerp(-12.0, 82.0 + flap * 1.4, ws))
            lead = quad_bezier(sh_f, mid_f, tip_f, 10)
            trail = [
                (tip_f[0] - 8.0 * ws, tip_f[1] - 14.0 * ws),
                (tip_f[0] - 18.0 * ws, tip_f[1] - 19.0 * ws),
                (tip_f[0] - 28.0 * ws, tip_f[1] - 26.0 * ws),
                (mid_f[0] - 16.0 * ws, mid_f[1] - 24.0 * ws),
                pt_body(-10.0, 8.0),
            ]
            fw_poly = tx_list(lead + trail)
            wc_poly(draw, fw_poly, rgba(feather_lo, 240 * fa_fill), rgba(ink_c, 220), ink_w, boil + 90, 0.75, True, r_body)
            # Slate-dark pelican primary flight tips
            tip_patch = tx_list(lead[5:] + trail[:3])
            wc_poly(draw, tip_patch, rgba(wing_tip_c, 215 * fa_fill), None, 1, boil + 91, 0.5, False, r_body, rim=False)
        else:
            sh_f = pt_body(10.0, 11.0)
            fw = quad_bezier(sh_f, (19.0, 111.0), grip_far, 8) + quad_bezier(grip_far, (14.0, 101.0), pt_body(4.0, 4.0), 8)
            wc_poly(draw, tx_list(fw), rgba(feather_lo, 228 * fa_fill), rgba(ink_c, 195), thin_w, boil + 92, 0.55, False, r_body, rim=False)

    # Neck S-curve spine & head position
    n_base = pt_body(15.0, 16.0)
    head_c = (
        n_base[0] + 10.5 + neck_forward * 22.0,
        n_base[1] + 49.0 + neck_lift * 16.0 - abs(neck_forward) * 10.0,
    )
    n_c1 = (n_base[0] + 17.0 + neck_forward * 8.0, n_base[1] + 15.0)
    n_c2 = (head_c[0] - 11.0 + neck_forward * 4.0, head_c[1] - 16.0)
    neck_spine = cubic_bezier(n_base, n_c1, n_c2, head_c, 11)

    # 8. Flowing scarf geometry (inner shorter tail drawn behind neck/body)
    collar_pt = neck_spine[2]
    wind_mag = max(0.08, min(2.4, abs(wind)))
    wind_dir = -1.0 if wind >= -0.05 else 1.0  # standard forward motion blows scarf left (-lx)

    def make_scarf_ribbon(length: float, w0: float, w1: float, phase: float, droop_mul: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]], list[tuple[float, float]]]:
        top_e, bot_e, mid_e = [], [], []
        nodes = 10
        for i in range(nodes):
            u = i / (nodes - 1)
            reach = length * (0.42 + 0.58 * clamp(wind_mag / 1.15))
            wave_amp = (1.6 + 6.8 * clamp(wind_mag / 1.3)) * (u ** 1.2)
            freq = 4.2 + wind_mag * 3.8
            droop = (1.0 - clamp(wind_mag / 1.1)) * 22.0 * droop_mul * (u ** 1.45)
            mx = collar_pt[0] - 5.0 + wind_dir * reach * u
            my = collar_pt[1] - 2.0 - droop + math.sin(u * 5.2 - t * freq + phase) * wave_amp + math.sin(u * 9.0 - t * freq * 1.4 + phase) * wave_amp * 0.28
            hw = lerp(w0, w1, u) * 0.5
            top_e.append((mx, my + hw))
            bot_e.append((mx, my - hw))
            mid_e.append((mx, my))
        return top_e, bot_e, mid_e

    if r_detail > 0.05:
        st_in, sb_in, _ = make_scarf_ribbon(46.0, 6.2, 8.0, 1.35, 1.18)
        in_col = (int(scarf_c[0] * 0.78), int(scarf_c[1] * 0.75), int(scarf_c[2] * 0.75))
        wc_poly(draw, tx_list(st_in + list(reversed(sb_in))), rgba(in_col, 232 * fa_fill), rgba(ink_c, 200), 1, boil + 95, 0.5, False, r_detail, rim=False)

    # 9. Pelican tail feathers + plump feathered body
    if r_body > 0.02:
        tail_wag = math.sin(t * 4.0) * 1.6
        for tf_i, (tx_o, ty_o, tw_o) in enumerate(((-44.0, 15.0 + tail_wag, 6.0), (-48.0, 9.0 + tail_wag * 0.8, 6.5), (-43.0, 2.5, 5.5))):
            tp_loc = [
                pt_body(-24.0, 7.0 - tf_i * 3.0),
                pt_body(tx_o, ty_o + tw_o * 0.5),
                pt_body(tx_o - 3.5, ty_o),
                pt_body(tx_o + 2.0, ty_o - tw_o * 0.5),
                pt_body(-22.0, -2.0 - tf_i * 2.0),
            ]
            t_col = feather_lo if tf_i == 2 else feather_hi
            wc_poly(draw, tx_list(tp_loc), rgba(t_col, 244 * fa_fill), rgba(ink_c, 225), thin_w, boil + 100 + tf_i, 0.6, False, r_body, rim=False)

        body_top = cubic_bezier(pt_body(-30.0, 9.0), pt_body(-10.0, 22.0), pt_body(8.0, 24.0), pt_body(21.0, 19.0), 10)
        body_chest = cubic_bezier(pt_body(21.0, 19.0), pt_body(31.0, 10.0), pt_body(28.0, -9.0), pt_body(12.0, -16.0), 10)
        body_belly = cubic_bezier(pt_body(12.0, -16.0), pt_body(-8.0, -21.0), pt_body(-26.0, -12.0), pt_body(-30.0, 9.0), 10)
        body_pts = tx_list(body_top + body_chest[1:] + body_belly[1:-1])
        wc_poly(draw, body_pts, rgba(feather_hi, 246 * fa_fill), rgba(ink_c, 232), ink_w, boil + 105, 0.85, True, r_body)

        # Soft watercolor underbelly shadow crescent
        if fa_fill > 0.08:
            sh_top = cubic_bezier(pt_body(-25.0, -3.0), pt_body(-6.0, -9.0), pt_body(11.0, -6.0), pt_body(23.0, 3.0), 8)
            sh_bot = cubic_bezier(pt_body(23.0, 3.0), pt_body(18.0, -14.0), pt_body(-10.0, -19.0), pt_body(-25.0, -3.0), 8)
            draw.polygon(jitter_pts(tx_list(sh_top + sh_bot[1:-1]), boil + 107, 0.6), fill=rgba(feather_lo, 140 * fa_fill))

    # 10. Graceful S-curved neck (seamless cream fill, open ends, inked outer sides only)
    if r_body > 0.08:
        n_left, n_right = [], []
        nn = len(neck_spine)
        for i, (nx, ny) in enumerate(neck_spine):
            u = i / (nn - 1)
            prev_p = neck_spine[max(0, i - 1)]
            next_p = neck_spine[min(nn - 1, i + 1)]
            dx, dy = next_p[0] - prev_p[0], next_p[1] - prev_p[1]
            ln = max(1e-4, math.hypot(dx, dy))
            px, py = -dy / ln, dx / ln
            rad = lerp(12.2, 8.4, math.sin(u * math.pi * 0.68)) + (2.4 * (u ** 3))
            n_left.append((nx + px * rad, ny + py * rad))
            n_right.append((nx - px * rad, ny - py * rad))
        if fa_fill > 0.05:
            neck_poly = tx_list(n_left + list(reversed(n_right)))
            draw.polygon(jitter_pts(neck_poly, boil + 110, 0.55), fill=rgba(feather_hi, 246 * fa_fill))
            # Delicate rear neck shadow band
            sh_band = tx_list(n_left + [(lerp(n_left[i][0], n_right[i][0], 0.36), lerp(n_left[i][1], n_right[i][1], 0.36)) for i in range(nn - 1, -1, -1)])
            draw.polygon(sh_band, fill=rgba(feather_lo, 95 * fa_fill))
        ink_line(draw, tx_list(n_left), rgba(ink_c, 232), ink_w, boil + 111, 0.75, sketch=True, reveal=r_body)
        ink_line(draw, tx_list(n_right[1:]), rgba(ink_c, 232), ink_w, boil + 112, 0.75, sketch=True, reveal=r_body)

    # 11. Head, ruffled crest tuft, iconic long hooked beak & coral throat pouch, expressive eye
    hc_s, hs_s = math.cos(head_tilt), math.sin(head_tilt)

    def pt_head(hx: float, hy: float) -> tuple[float, float]:
        # +head_tilt tilts beak upward (+ly)
        return (head_c[0] + hx * hc_s - hy * hs_s, head_c[1] + hx * hs_s + hy * hc_s)

    if r_body > 0.14:
        # Wind-blown crown crest wisps behind head
        tuft_flutter = math.sin(t * (5.5 + wind_mag * 5.0)) * (1.8 + wind_mag * 2.5)
        for ti, (ang_t, ln_t) in enumerate(((2.35, 16.0), (2.68, 19.0), (2.98, 13.5))):
            bx_t = pt_head(-9.0 - ti * 1.6, 11.0 - ti * 2.5)
            mx_t = pt_head(-9.0 - ln_t * 0.55, 13.0 - ti * 2.8 + tuft_flutter * 0.5)
            ex_t = pt_head(-9.0 - ln_t * (0.9 + 0.18 * wind_mag), 10.5 - ti * 3.5 + tuft_flutter * (0.8 + 0.2 * ti))
            t_curve = tx_list(quad_bezier(bx_t, mx_t, ex_t, 6))
            ink_line(draw, t_curve, rgba(ink_c, 220), max(1, thin_w), boil + 115 + ti, 0.5, sketch=False, reveal=r_body)

        # Rounded head silhouette
        head_poly = tx_list([pt_head(15.2 * math.cos(a), 13.2 * math.sin(a)) for a in np.linspace(0, math.tau, 22, endpoint=False)])
        if fa_fill > 0.05:
            draw.polygon(jitter_pts(head_poly, boil + 120, 0.5), fill=rgba(feather_hi, 248 * fa_fill))
        # Ink crown & rear contour (leaving lower neck merge softly open)
        crown_arc = tx_list([pt_head(15.2 * math.cos(a), 13.2 * math.sin(a)) for a in np.linspace(-0.22, 3.65, 18)])
        ink_line(draw, crown_arc, rgba(ink_c, 234), ink_w, boil + 121, 0.65, sketch=True, reveal=r_body)

        # Lower jaw + plump gular throat pouch (rotates downward with beak_open)
        jaw_ang = -beak_open * 0.42
        jcs, jsn = math.cos(jaw_ang), math.sin(jaw_ang)
        sag = 2.0 * math.sin(t * 5.2 + 0.5) * (0.5 + 0.5 * clamp(speed_blur + abs(wind) * 0.4))

        def pt_jaw(jx: float, jy: float) -> tuple[float, float]:
            return pt_head(10.0 + jx * jcs - jy * jsn, -2.5 + jx * jsn + jy * jcs)

        if beak_open > 0.04 and fa_fill > 0.08:
            mouth_in = tx_list([pt_head(10.0, 0.5), pt_head(58.0, -0.5), pt_jaw(52.0, 0.5), pt_jaw(0.0, -3.5)])
            draw.polygon(mouth_in, fill=rgba((148, 76, 72), 215 * fa_fill))

        pouch_top = [pt_jaw(0.0, 1.0), pt_jaw(28.0, 1.0), pt_jaw(55.5, 0.6)]
        pouch_bot = cubic_bezier(
            pt_jaw(55.5, 0.6),
            pt_jaw(44.0, -17.5 - sag),
            pt_jaw(18.0, -24.5 - sag * 1.15),
            pt_head(3.0, -13.5),
            12,
        )
        pouch_pts = tx_list(pouch_top + pouch_bot[1:])
        wc_poly(draw, pouch_pts, rgba(pouch_c, 238 * fa_fill), rgba(ink_c, 230), ink_w, boil + 124, 0.7, True, r_body)
        if fa_fill > 0.08:
            # Soft warm peach belly-of-pouch tint & delicate longitudinal fold stroke
            p_shade = (int(pouch_c[0] * 0.84), int(pouch_c[1] * 0.74), int(pouch_c[2] * 0.68))
            p_fold = tx_list(quad_bezier(pt_jaw(45.0, -4.0), pt_jaw(24.0, -13.0 - sag * 0.7), pt_head(8.5, -10.5), 8))
            ink_line(draw, p_fold, rgba(p_shade, 130 * fa_fill), 1, boil + 125, 0.4, sketch=False, reveal=r_body)

        # Iconic long upper mandible with hooked pelican tip nail
        beak_top = cubic_bezier(pt_head(8.5, 8.8), pt_head(26.0, 7.2), pt_head(49.0, 5.2), pt_head(68.5, 2.0), 10)
        beak_hook = [pt_head(71.2, -1.2), pt_head(69.2, -5.8), pt_head(65.5, -2.5)]
        beak_bot = quad_bezier(pt_head(65.5, -2.5), pt_head(36.0, -2.4), pt_head(10.0, -2.2), 8)
        beak_pts = tx_list(beak_top + beak_hook + beak_bot[1:])
        wc_poly(draw, beak_pts, rgba(beak_c, 246 * fa_fill), rgba(ink_c, 236), ink_w, boil + 126, 0.6, True, r_body)
        if fa_fill > 0.1:
            # Subtle sunlit culmen highlight ridge along top of beak
            hi_line = tx_list(quad_bezier(pt_head(13.0, 5.8), pt_head(37.0, 4.1), pt_head(61.0, 1.8), 7))
            draw.line(hi_line, fill=rgba((255, 246, 218), int(125 * fa_fill)), width=max(1, thin_w))
        # Tiny corner smile curve when calm/peaceful
        if beak_open < 0.08 and r_detail > 0.2:
            sm = tx_list([pt_head(10.2, -2.0), pt_head(7.5, -0.6)])
            draw.line(sm, fill=rgba(ink_c, 200), width=1)

        # Soft pale ochre facial patch around eye
        if fa_fill > 0.1:
            ep = tx(*pt_head(5.2, 3.0))
            draw_dot(draw, ep[0], ep[1], 5.6 * scale, rgba(beak_c, 72 * fa_fill))

        # Expressive eye
        if r_detail > 0.1:
            ec = tx(*pt_head(4.6, 3.6))
            er = 3.55 * scale
            if happy_eye > 0.55:
                # Joyful upturned smile crescent eye
                arc_h = tx_list([pt_head(4.6 + 3.6 * math.cos(a), 2.5 + 2.5 * math.sin(a)) for a in np.linspace(0.18, math.pi - 0.18, 9)])
                ink_line(draw, arc_h, rgba(ink_c, 242), max(2, int(2.3 * scale / 1.38)), boil + 129, 0.25, sketch=False)
            elif blink > 0.72:
                # Peaceful closed eyelid arc
                arc_b = tx_list([pt_head(4.6 + 3.5 * math.cos(a), 3.6 - 1.3 * math.sin(a)) for a in np.linspace(0.15, math.pi - 0.15, 8)])
                ink_line(draw, arc_b, rgba(ink_c, 238), max(1, int(1.9 * scale / 1.38)), boil + 129, 0.2, sketch=False)
            else:
                draw_dot(draw, ec[0], ec[1], er, rgba((253, 249, 240), 245 * fa_fill), rgba(ink_c, 225), 1)
                pc = tx(*pt_head(4.6 + gaze[0] * 1.4, 3.6 + gaze[1] * 1.2))
                draw_dot(draw, pc[0], pc[1], er * 0.62, rgba(ink_c, 248))
                # Tiny bright paper catchlight
                gc_pt = tx(*pt_head(4.6 + gaze[0] * 1.4 + 0.8, 3.6 + gaze[1] * 1.2 + 0.85))
                draw_dot(draw, gc_pt[0], gc_pt[1], max(0.9, er * 0.24), rgba((255, 253, 246), 245))
                lid = max(blink, squint * 0.52)
                if lid > 0.08:
                    ly_t = 3.6 + (1.0 - lid * 1.85) * 3.6
                    lid_poly = tx_list([pt_head(0.2, 8.0), pt_head(9.0, 8.0), pt_head(8.8, ly_t), pt_head(0.4, ly_t)])
                    draw.polygon(lid_poly, fill=rgba(feather_hi, 248 * fa_fill))
                    draw.line(tx_list([pt_head(0.8, ly_t), pt_head(8.4, ly_t)]), fill=rgba(ink_c, 230), width=max(1, thin_w))
                if squint > 0.18:
                    ly_b = 3.6 - (1.0 - squint * 0.72) * 3.6
                    lb_poly = tx_list([pt_head(0.4, ly_b), pt_head(8.8, ly_b), pt_head(8.8, -0.8), pt_head(0.4, -0.8)])
                    draw.polygon(lb_poly, fill=rgba(feather_hi, 246 * fa_fill))
            # Expressive delicate feather eyebrow
            if abs(brow_ang) > 0.04 or squint > 0.1:
                b_l = pt_head(0.6, 8.2 - brow_ang * 2.2)
                b_r = pt_head(8.6, 8.2 + brow_ang * 2.2)
                ink_line(draw, tx_list([b_l, b_r]), rgba(ink_c, 225), max(1, int(1.6 * scale / 1.38)), boil + 130, 0.25, sketch=False)

    # 12. Cozy crimson woolen scarf collar + long fluttering ribbon + warm stripe + fringe
    if r_detail > 0.04:
        st_out, sb_out, sm_out = make_scarf_ribbon(74.0, 8.2, 11.4, 0.0, 1.0)
        sc_poly = tx_list(st_out + list(reversed(sb_out)))
        wc_poly(draw, sc_poly, rgba(scarf_c, 244 * fa_fill), rgba(ink_c, 225), thin_w, boil + 132, 0.65, True, r_detail)
        if fa_fill > 0.1:
            # Subtle woven golden band near ribbon tail
            draw.line(tx_list([st_out[7], sb_out[7]]), fill=rgba(stripe_c, 210 * fa_fill), width=max(2, int(2.6 * scale / 1.38)))
            draw.line(tx_list([st_out[8], sb_out[8]]), fill=rgba(stripe_c, 165 * fa_fill), width=max(1, int(1.4 * scale / 1.38)))
        # Delicate fringe tassels
        for fi in range(4):
            u = fi / 3.0
            f0 = (lerp(st_out[-1][0], sb_out[-1][0], u), lerp(st_out[-1][1], sb_out[-1][1], u))
            f1 = (f0[0] + wind_dir * (5.5 + 2.5 * math.sin(t * 9.0 + fi)), f0[1] + math.sin(t * 11.0 + fi * 1.4) * 1.8)
            draw.line(tx_list([f0, f1]), fill=rgba(scarf_c, 225 * fa_fill), width=1)
        # Wrapped collar around neck base
        cx_n, cy_n = collar_pt
        col_pts = tx_list([
            (cx_n - 12.5, cy_n + 4.8), (cx_n + 12.2, cy_n + 3.2),
            (cx_n + 13.0, cy_n - 6.0), (cx_n - 12.0, cy_n - 5.2),
        ])
        wc_poly(draw, col_pts, rgba(scarf_c, 248 * fa_fill), rgba(ink_c, 232), thin_w, boil + 135, 0.55, True, r_detail)
        if fa_fill > 0.1:
            draw.line(tx_list([(cx_n - 9.0, cy_n + 0.2), (cx_n + 9.0, cy_n - 1.2)]), fill=rgba(stripe_c, 155 * fa_fill), width=1)

    # 13. Near wing (folded gracefully reaching handlebar OR soaring wide overhead!)
    if r_body > 0.10:
        if wing_spread > 0.06:
            ws = wing_spread
            flap = math.sin(t * 3.1) * 6.0 * ws
            sh_n = pt_body(-2.0, 12.0)
            mid_n = (sh_n[0] + lerp(10.0, -34.0, ws), sh_n[1] + lerp(-8.0, 62.0 + flap, ws))
            tip_n = (sh_n[0] + lerp(18.0, -82.0, ws), sh_n[1] + lerp(-14.0, 96.0 + flap * 1.4, ws))
            lead = quad_bezier(sh_n, mid_n, tip_n, 12)
            # Spread slotted primary flight feathers
            feath = [
                (tip_n[0] - 6.0 * ws, tip_n[1] - 11.0 * ws),
                (tip_n[0] + 8.0 * ws, tip_n[1] - 15.0 * ws),
                (tip_n[0] + 2.0 * ws, tip_n[1] - 24.0 * ws),
                (tip_n[0] + 19.0 * ws, tip_n[1] - 28.0 * ws),
                (tip_n[0] + 15.0 * ws, tip_n[1] - 37.0 * ws),
                (mid_n[0] + 10.0 * ws, mid_n[1] - 28.0 * ws),
                pt_body(-18.0, 0.0),
            ]
            wc_poly(draw, tx_list(lead + feath), rgba(feather_hi, 246 * fa_fill), rgba(ink_c, 232), ink_w, boil + 140, 0.8, True, r_body)
            # Dark charcoal-slate flight tips (authentic white pelican!)
            if fa_fill > 0.08:
                dark_tips = tx_list(lead[6:] + feath[:5] + [(mid_n[0] - 6.0 * ws, mid_n[1] - 12.0 * ws)])
                draw.polygon(dark_tips, fill=rgba(wing_tip_c, 222 * fa_fill))
                # Soft covert feather ink scallops
                cov_c = tx_list(quad_bezier(pt_body(-8.0, 8.0), (mid_n[0] + 2.0 * ws, mid_n[1] - 10.0 * ws), (tip_n[0] + 22.0 * ws, tip_n[1] - 24.0 * ws), 8))
                ink_line(draw, cov_c, rgba(ink_c, 145), 1, boil + 141, 0.45, sketch=False)
        else:
            # Rested contoured wing sweeping gracefully down toward handlebar grip
            w_top = cubic_bezier(pt_body(-16.0, 11.0), pt_body(-2.0, 14.0), pt_body(12.0, 8.0), grip_near, 10)
            w_bot = cubic_bezier(grip_near, pt_body(10.0, -5.0), pt_body(-8.0, -10.0), pt_body(-22.0, 0.0), 10)
            wc_poly(draw, tx_list(w_top + w_bot[1:]), rgba(feather_hi, 246 * fa_fill), rgba(ink_c, 228), ink_w, boil + 142, 0.72, True, r_body)
            # Subtle slate primary edge & scalloped feather ink lines
            if fa_fill > 0.08:
                p_edge = tx_list([w_top[-4], grip_near, w_bot[2], w_bot[4]])
                draw.polygon(p_edge, fill=rgba(wing_tip_c, 130 * fa_fill))
            for sc_i in range(3):
                u0 = 0.25 + sc_i * 0.19
                fa_p = pt_body(-14.0 + sc_i * 9.0, 5.0 - sc_i * 2.2)
                fb_p = pt_body(-4.0 + sc_i * 9.5, -2.5 - sc_i * 2.0)
                ink_line(draw, tx_list(quad_bezier(fa_p, (lerp(fa_p[0], fb_p[0], 0.5) - 1.5, lerp(fa_p[1], fb_p[1], 0.5) - 2.2), fb_p, 5)), rgba(ink_c, 130), 1, boil + 144 + sc_i, 0.35, sketch=False, reveal=r_body)

    # 14. Near leg & webbed foot + 15. Near crank arm & pedal cap
    draw_leg(hip_near, knee_near, foot_near, foot_c, 150, r_body)
    if r_frame > 0.05:
        ink_line(draw, tx_list([bb, ped_near]), rgba(ink_c, 232), max(2, int(3.0 * scale / 1.38)), boil + 160, 0.35, sketch=False, reveal=r_frame)
        b_pt = tx(*bb)
        draw_dot(draw, b_pt[0], b_pt[1], 3.5 * scale, rgba(brass_c, 240 * fa_fill), rgba(ink_c, 220), 1)
        ink_line(draw, tx_list([(ped_near[0] - 6.0, ped_near[1]), (ped_near[0] + 6.0, ped_near[1])]), rgba(ink_c, 238), max(2, int(3.3 * scale / 1.38)), boil + 161, 0.25, sketch=False, reveal=r_frame)

    # 16. Act I SVG-meme motif: delicate blueprint Bezier anchors drifting away like seeds
    if bezier_alpha > 0.02:
        bc_line = rgba((92, 122, 148), 165 * bezier_alpha)
        bc_fill = rgba((246, 239, 224), 215 * bezier_alpha)
        anchors = [
            (head_c, (head_c[0] + 22, head_c[1] + 18), (head_c[0] - 20, head_c[1] - 16)),
            (pt_head(68.5, 2.0), (head_c[0] + 74, head_c[1] + 19), (head_c[0] + 50, head_c[1] - 18)),
            ((fa[0], fa[1] + WHEEL_R), (fa[0] + 22, fa[1] + WHEEL_R), (fa[0] - 22, fa[1] + WHEEL_R)),
            (pt_body(-24.0, 9.0), pt_body(-8.0, 27.0), pt_body(-38.0, -4.0)),
        ]
        for ai, (anc, h1, h2) in enumerate(anchors):
            dr = bezier_drift * (1.0 + ai * 0.28)
            dx_d = dr * (52.0 + ai * 18.0)
            dy_d = dr * (36.0 + math.sin(t * 2.1 + ai * 1.7) * 14.0)
            ap = tx(anc[0] + dx_d, anc[1] + dy_d)
            p1 = tx(h1[0] + dx_d * 1.12, h1[1] + dy_d * 1.08)
            p2 = tx(h2[0] + dx_d * 0.92, h2[1] + dy_d * 0.96)
            draw_dashed(draw, p1, p2, bc_line, 4, 4, 1)
            draw_dot(draw, p1[0], p1[1], 3.0, bc_fill, bc_line, 1)
            draw_dot(draw, p2[0], p2[1], 3.0, bc_fill, bc_line, 1)
            sq = 3.4
            draw.rectangle((ap[0] - sq, ap[1] - sq, ap[0] + sq, ap[1] + sq), fill=bc_fill, outline=bc_line, width=1)

    return tx(*lamp_lens)


# ---------------------------------------------------------------------------
# Palettes, road geometry, and pre-baked scene assets
# ---------------------------------------------------------------------------

PALETTES: dict[str, dict[str, tuple[int, int, int]]] = {
    "dawn": {
        "ink": (44, 38, 35),
        "feather_hi": (252, 247, 236),
        "feather_lo": (222, 206, 189),
        "wing_tip": (86, 84, 88),
        "beak": (240, 198, 122),
        "pouch": (232, 148, 96),
        "foot": (224, 122, 72),
        "frame": (64, 122, 118),
        "saddle": (132, 82, 48),
        "scarf": (201, 78, 61),
        "scarf_stripe": (244, 210, 148),
        "tire": (54, 49, 46),
        "brass": (204, 166, 94),
        "shadow": (96, 82, 70),
    },
    "wind": {
        "ink": (38, 41, 46),
        "feather_hi": (242, 239, 232),
        "feather_lo": (189, 193, 196),
        "wing_tip": (74, 80, 88),
        "beak": (222, 185, 118),
        "pouch": (212, 134, 88),
        "foot": (204, 112, 68),
        "frame": (58, 102, 104),
        "saddle": (112, 74, 48),
        "scarf": (196, 68, 56),
        "scarf_stripe": (232, 198, 140),
        "tire": (46, 48, 52),
        "brass": (182, 152, 92),
        "shadow": (66, 70, 74),
    },
    "joy": {
        "ink": (42, 35, 31),
        "feather_hi": (255, 251, 241),
        "feather_lo": (224, 214, 194),
        "wing_tip": (74, 78, 86),
        "beak": (248, 204, 112),
        "pouch": (240, 146, 86),
        "foot": (236, 122, 62),
        "frame": (52, 132, 126),
        "saddle": (138, 84, 44),
        "scarf": (214, 72, 54),
        "scarf_stripe": (250, 220, 142),
        "tire": (50, 44, 40),
        "brass": (222, 180, 92),
        "shadow": (68, 84, 62),
    },
    "storm": {
        "ink": (20, 25, 34),
        "feather_hi": (204, 212, 222),
        "feather_lo": (134, 148, 166),
        "wing_tip": (52, 62, 76),
        "beak": (204, 174, 114),
        "pouch": (188, 118, 82),
        "foot": (178, 102, 68),
        "frame": (48, 88, 96),
        "saddle": (84, 58, 42),
        "scarf": (184, 58, 52),
        "scarf_stripe": (224, 188, 122),
        "tire": (28, 32, 40),
        "brass": (196, 164, 96),
        "shadow": (18, 24, 34),
    },
    "night": {
        "ink": (18, 22, 34),
        "feather_hi": (228, 229, 232),
        "feather_lo": (146, 158, 182),
        "wing_tip": (56, 66, 88),
        "beak": (222, 188, 126),
        "pouch": (202, 130, 92),
        "foot": (192, 112, 74),
        "frame": (58, 106, 114),
        "saddle": (96, 66, 46),
        "scarf": (194, 72, 62),
        "scarf_stripe": (236, 206, 144),
        "tire": (26, 30, 40),
        "brass": (212, 180, 106),
        "shadow": (14, 18, 30),
    },
}


def build_assets() -> dict[str, object]:
    grain_m, warm_paper = make_paper_grain()
    edges = make_deckled_edges(warm_paper)

    # Pre-baked watercolor skies for all 5 continuous visual worlds
    sky_dawn = make_watercolor_sky(
        [(0.0, (226, 224, 218)), (0.34, (244, 222, 202)), (0.66, (248, 224, 180)), (1.0, (242, 231, 204))],
        [
            (0.76, 0.56, 0.44, 0.36, (252, 218, 152), 0.58),
            (0.28, 0.28, 0.42, 0.28, (236, 198, 182), 0.36),
            (0.54, 0.16, 0.38, 0.22, (198, 214, 224), 0.34),
        ],
        grain_m, seed=10, granulation=0.05, paper_reserve=0.22,
    )
    sky_wind = make_watercolor_sky(
        [(0.0, (148, 162, 174)), (0.38, (182, 189, 192)), (0.72, (208, 206, 194)), (1.0, (196, 188, 168))],
        [
            (0.25, 0.22, 0.48, 0.30, (124, 138, 152), 0.42),
            (0.84, 0.52, 0.34, 0.28, (232, 208, 166), 0.38),
            (0.55, 0.35, 0.40, 0.24, (168, 174, 176), 0.32),
        ],
        grain_m, seed=20, granulation=0.065, paper_reserve=0.10,
    )
    sky_joy = make_watercolor_sky(
        [(0.0, (112, 172, 204)), (0.36, (158, 205, 222)), (0.68, (244, 228, 180)), (1.0, (246, 206, 156))],
        [
            (0.80, 0.24, 0.40, 0.34, (254, 236, 174), 0.54),
            (0.20, 0.18, 0.38, 0.28, (94, 158, 196), 0.34),
            (0.52, 0.58, 0.52, 0.26, (248, 212, 162), 0.42),
        ],
        grain_m, seed=30, granulation=0.048, paper_reserve=0.20,
    )
    sky_storm = make_watercolor_sky(
        [(0.0, (34, 48, 66)), (0.40, (54, 72, 92)), (0.76, (90, 106, 120)), (1.0, (70, 82, 94))],
        [
            (0.32, 0.24, 0.48, 0.30, (26, 36, 52), 0.58),
            (0.74, 0.18, 0.44, 0.28, (32, 46, 62), 0.52),
            (0.86, 0.68, 0.36, 0.22, (142, 146, 150), 0.35),
        ],
        grain_m, seed=40, granulation=0.08, paper_reserve=0.0,
    )
    sky_night = make_watercolor_sky(
        [(0.0, (20, 31, 54)), (0.34, (34, 52, 82)), (0.56, (68, 86, 114)), (0.70, (132, 130, 142)), (1.0, (34, 48, 72))],
        [
            (0.76, 0.22, 0.36, 0.28, (54, 76, 114), 0.44),
            (0.26, 0.16, 0.42, 0.28, (18, 26, 48), 0.48),
            (0.72, 0.56, 0.44, 0.16, (186, 164, 134), 0.34),
        ],
        grain_m, seed=50, granulation=0.055, paper_reserve=0.0,
    )

    # Seamless ocean band baked right onto sky_night (y = 408..560)
    nd = ImageDraw.Draw(sky_night, "RGBA")
    for row in range(408, 565):
        u = (row - 408) / 157.0
        oc = mix_col((92, 102, 122), (24, 38, 60), u ** 0.72)
        nd.line([(0, row), (W, row)], fill=rgba(oc, 218), width=1)
    # Soft horizon whisper line
    nd.line([(0, 408), (W, 408)], fill=(214, 198, 174, 92), width=2)

    # Pre-baked parallax strips
    strips = {
        "dawn_far": make_hill_strip(1440, 190, [(1, 0.18, 0.3), (2, 0.11, 2.0), (4, 0.04, 1.1)], 0.48, (194, 188, 176), (218, 208, 192), 110, 0.86),
        "dawn_mid": make_hill_strip(1440, 190, [(1, 0.14, 1.7), (3, 0.09, 0.4), (5, 0.03, 2.6)], 0.52, (150, 166, 146), (176, 182, 158), 112, 0.90, (74, 82, 68, 70), trees=14, tree_col=(110, 128, 108), tree_style="cypress"),
        "wind_far": make_hill_strip(1440, 220, [(1, 0.22, 0.9), (2, 0.12, 3.1), (4, 0.05, 0.7)], 0.50, (124, 134, 140), (150, 154, 150), 120, 0.88),
        "wind_mid": make_hill_strip(1440, 220, [(1, 0.18, 2.4), (3, 0.08, 1.2), (6, 0.03, 0.2)], 0.56, (104, 110, 102), (132, 128, 112), 122, 0.92, (54, 58, 56, 85), trees=11, tree_col=(82, 86, 78), tree_style="pine"),
        "joy_far": make_hill_strip(1600, 210, [(1, 0.20, 0.1), (2, 0.12, 1.9), (4, 0.04, 3.5)], 0.48, (120, 162, 148), (156, 188, 166), 130, 0.88),
        "joy_mid": make_hill_strip(1600, 220, [(1, 0.16, 2.2), (3, 0.10, 0.7), (5, 0.04, 1.8)], 0.50, (98, 146, 102), (132, 168, 114), 132, 0.94, (48, 72, 46, 85), trees=18, tree_col=(68, 114, 72), tree_style="round"),
        "storm_far": make_hill_strip(1440, 190, [(1, 0.24, 1.1), (3, 0.09, 2.5), (5, 0.05, 0.5)], 0.52, (42, 54, 68), (56, 68, 82), 140, 0.90),
        "storm_mid": make_hill_strip(1440, 180, [(2, 0.14, 0.4), (4, 0.08, 1.9)], 0.58, (30, 40, 52), (40, 52, 64), 142, 0.94, (18, 24, 34, 110), trees=14, tree_col=(24, 34, 46), tree_style="pine"),
        "night_far": make_hill_strip(1440, 110, [(1, 0.28, 0.8), (2, 0.15, 2.7), (4, 0.06, 1.4)], 0.62, (36, 48, 70), (46, 58, 82), 150, 0.86),
        "clouds_dawn": make_cloud_strip(1440, 170, 7, (254, 246, 234), (234, 206, 188), 210, 0.68, 5.5),
        "clouds_wind": make_cloud_strip(1440, 190, 10, (212, 216, 218), (138, 148, 158), 220, 0.78, 6.0),
        "clouds_joy": make_cloud_strip(1600, 190, 9, (255, 252, 244), (222, 224, 214), 230, 0.82, 4.5),
        "clouds_storm": make_cloud_strip(1440, 210, 12, (74, 88, 104), (24, 34, 48), 240, 0.88, 7.5),
    }

    # Pre-baked soft glow sprites
    glows = {
        "sun_dawn": make_glow_sprite(210, (255, 244, 202), (248, 204, 138), 0.78, 1.9),
        "sun_joy": make_glow_sprite(220, (255, 250, 216), (252, 218, 128), 0.82, 1.7),
        "moon_halo": make_glow_sprite(155, (254, 248, 224), (168, 190, 224), 0.46, 2.1),
        "lamp_spot": make_glow_sprite(115, (255, 238, 166), (238, 186, 86), 0.50, 2.0),
        "firefly": make_glow_sprite(18, (255, 244, 172), (246, 202, 92), 0.88, 2.2),
        "sparkle": make_glow_sprite(14, (255, 252, 226), (250, 224, 138), 0.78, 2.0),
        "sub_light": make_sub_halo(False),
        "sub_dark": make_sub_halo(True),
    }

    # Blank warm cream opening paper & deep midnight archival end card paper
    paper_blank = Image.fromarray(warm_paper)
    night_fade_arr = np.clip(np.array([18.0, 26.0, 42.0], dtype=np.float32) * grain_m, 0.0, 255.0).astype(np.uint8)
    paper_night = Image.fromarray(night_fade_arr)

    # Pre-generate deterministic starfield, dust, leaves, rain, fireflies
    rng = np.random.default_rng(303)
    stars = [
        (float(rng.uniform(28, W - 28)), float(rng.uniform(24, 392)), float(rng.uniform(0.8, 2.2)),
         float(rng.uniform(0, math.tau)), float(rng.uniform(1.4, 3.6)),
         (254, 248, 228) if i % 3 else ((218, 232, 254) if i % 2 else (254, 228, 182)))
        for i in range(118)
    ]
    leaves = [
        (float(rng.uniform(0, W + 240)), float(rng.uniform(120, 620)), float(rng.uniform(170, 320)),
         float(rng.uniform(0, math.tau)), float(rng.uniform(4.5, 9.0)),
         [(198, 128, 62), (178, 92, 54), (214, 162, 74), (146, 98, 56)][i % 4])
        for i in range(28)
    ]
    petals = [
        (float(rng.uniform(0, W + 200)), float(rng.uniform(90, 640)), float(rng.uniform(160, 340)),
         float(rng.uniform(0, math.tau)), float(rng.uniform(2.5, 6.2)),
         [(255, 252, 240), (242, 132, 108), (252, 218, 112), (250, 246, 232)][i % 4])
        for i in range(38)
    ]
    rain = [
        (float(rng.uniform(0, W + 300)), float(rng.uniform(0, H)), float(rng.uniform(18, 44)),
         float(rng.uniform(620, 1040)), int(rng.integers(58, 148)), 1 if i % 5 else 2)
        for i in range(175)
    ]
    fireflies = [
        (float(rng.uniform(70, W - 70)), float(rng.uniform(430, 625)),
         float(rng.uniform(0, math.tau)), float(rng.uniform(0.9, 2.1)), float(rng.uniform(14, 38)))
        for i in range(26)
    ]

    # Fonts (explicitly using verified macOS Georgia & HelveticaNeue)
    def load_font(candidates: list[tuple[str, int]], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        for path, idx in candidates:
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size=size, index=idx)
                except OSError:
                    pass
        return ImageFont.load_default()

    fonts = {
        "title": load_font([(GEORGIA, 0), (HELVETICA, 0)], 44),
        "title_end": load_font([(GEORGIA, 0), (HELVETICA, 0)], 38),
        "tagline": load_font([(GEORGIA_ITALIC, 0), (GEORGIA, 0), (HELVETICA, 0)], 21),
        "sub": load_font([(GEORGIA_ITALIC, 0), (GEORGIA, 0), (HELVETICA, 0)], 26),
        "mono_hint": load_font([(HELVETICA, 0), (GEORGIA, 0)], 15),
    }

    return {
        "paper_blank": paper_blank,
        "paper_night": paper_night,
        "edges": edges,
        "skies": {
            "dawn": sky_dawn,
            "wind": sky_wind,
            "joy": sky_joy,
            "storm": sky_storm,
            "night": sky_night,
        },
        "strips": strips,
        "glows": glows,
        "stars": stars,
        "leaves": leaves,
        "petals": petals,
        "rain": rain,
        "fireflies": fireflies,
        "fonts": fonts,
    }


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    cx: float,
    cy: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    col: tuple[int, int, int, int],
    tracking: float = 0.0,
    shadow_col: tuple[int, int, int, int] | None = None,
) -> None:
    if col[3] <= 2:
        return
    getlen = getattr(font, "getlength", None)
    widths: list[float] = []
    for ch in text:
        if getlen is not None:
            w = float(getlen(ch))
        else:
            bb = draw.textbbox((0, 0), ch, font=font)
            w = float(bb[2] - bb[0]) if ch != " " else 10.0
        widths.append(w)
    total_w = sum(widths) + tracking * max(0, len(text) - 1)
    bb_ref = draw.textbbox((0, 0), "Hg", font=font)
    th = float(bb_ref[3] - bb_ref[1])
    x = cx - total_w * 0.5
    y = cy - th * 0.5 - bb_ref[1]
    for ch, w in zip(text, widths):
        if shadow_col is not None and shadow_col[3] > 2:
            draw.text((x, y + 1.5), ch, font=font, fill=shadow_col)
        draw.text((x, y), ch, font=font, fill=col)
        x += w + tracking


def draw_road(
    draw: ImageDraw.ImageDraw,
    y_fn,
    road_top_col: tuple[int, int, int],
    road_bot_col: tuple[int, int, int],
    bank_col: tuple[int, int, int],
    ink_col: tuple[int, int, int],
    scroll: float,
    boil: int,
    *,
    thickness: float = 48.0,
    grass_col: tuple[int, int, int] | None = None,
    grass_lean: float = 0.0,
    flowers: bool = False,
    wet_puddles: bool = False,
    lamp_x: float | None = None,
    t: float = 0.0,
) -> None:
    xs = list(range(0, W + 32, 32))
    top_pts = [(float(x), float(y_fn(x))) for x in xs]
    mid_pts = [(float(x), float(y_fn(x)) + thickness) for x in xs]

    # Road lane surface
    road_poly = top_pts + list(reversed(mid_pts))
    draw.polygon(road_poly, fill=rgba(road_top_col, 242))
    # Subtle lower wheel-track wash band
    band_top = [(x, y + thickness * 0.42) for x, y in top_pts]
    draw.polygon(band_top + list(reversed(mid_pts)), fill=rgba(road_bot_col, 130))

    # Foreground grassy / cliffside bank down to bottom edge
    bank_poly = mid_pts + [(float(W + 32), float(H + 10)), (0.0, float(H + 10))]
    draw.polygon(bank_poly, fill=rgba(bank_col, 248))

    # Soft painterly wheel-rut / pebble ticks scrolling along road
    spacing = 88.0
    first = -int(scroll % spacing)
    for k in range(int(W / spacing) + 3):
        rx = first + k * spacing
        if rx < -40 or rx > W + 40:
            continue
        idx = int(math.floor((scroll + rx) / spacing))
        ry = float(y_fn(rx)) + 13.0 + (idx % 3) * 9.0
        ln = 18.0 + (idx % 4) * 8.0
        sl = (float(y_fn(rx + 6)) - float(y_fn(rx - 6))) / 12.0
        draw.line([(rx, ry), (rx + ln, ry + ln * sl)], fill=rgba(ink_col, 48), width=1)
        if wet_puddles and idx % 2 == 0:
            pw = 34.0 + (idx % 3) * 18.0
            ph = 5.5 + (idx % 2) * 2.2
            py = float(y_fn(rx)) + 16.0 + (idx % 2) * 10.0
            warm = 0.0
            if lamp_x is not None:
                warm = clamp(1.0 - abs(rx - (lamp_x + 120.0)) / 240.0)
            p_col = mix_col((96, 118, 138), (244, 212, 128), warm * 0.72)
            draw.ellipse((rx - pw, py - ph, rx + pw, py + ph), fill=rgba(p_col, int(92 + 75 * warm)))
            # Expanding raindrop ripple ring
            rp = ((t * 1.45 + idx * 0.37) % 1.0)
            rrx = 4.0 + rp * (pw * 0.48)
            rry = 1.2 + rp * (ph * 0.65)
            ra_a = int((1.0 - rp) * 115)
            if ra_a > 8:
                draw.ellipse((rx - rrx, py - rry, rx + rrx, py + rry), outline=rgba((220, 232, 244), ra_a), width=1)

    # Hand-inked upper and lower road edges
    ink_line(draw, top_pts, rgba(ink_col, 175), 2, boil + 301, 0.75, sketch=True)
    ink_line(draw, mid_pts, rgba(ink_col, 135), 1, boil + 302, 0.9, sketch=False)

    # Roadside tufts of swaying grass & wildflowers
    if grass_col is not None:
        g_step = 42.0
        g0 = -int(scroll % g_step)
        f_cols = ((232, 92, 76), (252, 246, 224), (248, 206, 86), (192, 152, 214))
        for k in range(int(W / g_step) + 3):
            gx = g0 + k * g_step
            idx = int(math.floor((scroll + gx) / g_step))
            # Back shoulder grass behind road
            by = float(y_fn(gx)) + 1.0
            sway = grass_lean * 11.0 + math.sin(t * (2.4 + abs(grass_lean) * 3.0) + idx) * (2.5 + abs(grass_lean) * 3.5)
            for b in (-4, 0, 4):
                bh = 9.0 + ((idx * 7 + b) % 9)
                draw.line([(gx + b, by), (gx + b + sway * 0.65, by - bh)], fill=rgba(grass_col, 150), width=1)
            # Richer foreground verge blades below road
            fy = float(y_fn(gx)) + thickness + 6.0 + (idx % 3) * 7.0
            for b in (-7, -2, 3, 8):
                bh = 13.0 + ((idx * 11 + b) % 13)
                draw.line([(gx + b, fy), (gx + b + sway, fy - bh)], fill=rgba(grass_col, 185), width=2 if b == -2 else 1)
            if flowers and idx % 2 == 0:
                fc = f_cols[idx % len(f_cols)]
                draw_dot(draw, gx + sway * 0.6, by - 11.0 - (idx % 5), 2.8, rgba(fc, 225))
                if idx % 3 == 0:
                    draw_dot(draw, gx + 10.0 + sway, fy - 15.0 - (idx % 7), 3.4, rgba(f_cols[(idx + 1) % 4], 230))


def draw_headlamp_beam(
    draw: ImageDraw.ImageDraw,
    glow_spot: Image.Image,
    dst: Image.Image,
    lx: float,
    ly: float,
    slope: float,
    strength: float,
    length: float = 380.0,
) -> None:
    if strength <= 0.02:
        return
    cs, sn = math.cos(slope), math.sin(slope)
    # Soft multi-layered volumetric watercolor light cone
    for layer_scale, spread, alpha in ((1.0, 96.0, 34), (0.76, 62.0, 48), (0.46, 32.0, 68)):
        ln = length * layer_scale
        fx = lx + ln * cs
        fy = ly + ln * sn
        px, py = -sn * spread, cs * spread
        cone = [
            (lx, ly - 4.0),
            (fx + px * 0.72, fy + py * 0.72),
            (fx - px * 0.95, fy - py * 0.95),
            (lx, ly + 4.0),
        ]
        draw.polygon(cone, fill=rgba((255, 232, 146), alpha * strength))
    stamp_rgba(dst, glow_spot, lx + 44 * cs, ly + 44 * sn, alpha_scale=0.65 * strength)


def blink_wave(t: float, times: tuple[float, ...], dur: float = 0.22) -> float:
    best = 0.0
    for bt in times:
        d = abs(t - bt) / (dur * 0.5)
        if d < 1.0:
            v = math.cos(d * math.pi * 0.5) ** 2
            if v > best:
                best = v
    return best


# ---------------------------------------------------------------------------
# Precomputed zero-slip rolling motion curves per scene
# ---------------------------------------------------------------------------

def precompute_motion() -> dict[str, dict[str, np.ndarray]]:
    """Integrate scene speed profiles so wheels never slip against the road."""
    dt = 1.0 / FPS
    ts = np.arange(TOTAL_FRAMES + 4, dtype=np.float64) * dt
    out: dict[str, dict[str, np.ndarray]] = {}

    def integrate(speed_arr: np.ndarray, pedal_mask: np.ndarray, scale_arr: np.ndarray) -> dict[str, np.ndarray]:
        dist = np.cumsum(speed_arr) * dt
        w_ang = np.cumsum(speed_arr / (WHEEL_R * scale_arr)) * dt
        p_ang = np.cumsum((speed_arr * pedal_mask) / (WHEEL_R * scale_arr) * 0.64) * dt
        return {"dist": dist, "wheel": w_ang, "pedal": p_ang, "speed": speed_arr}

    # Scene 0 (Dawn): still during sketch/title, tiny nervous rock at 4.5s, hesitant first pedal at 5.5s
    s0 = np.zeros_like(ts)
    for i, t in enumerate(ts):
        if 4.3 <= t <= 5.15:
            s0[i] = 28.0 * math.sin((t - 4.3) / 0.85 * math.tau) * 0.65
        elif t > 5.45:
            u = clamp((t - 5.45) / 3.8)
            base = 92.0 * (u ** 1.15)
            # Slight uneven first-pedal pulse
            s0[i] = base * (0.82 + 0.28 * math.sin((t - 5.45) * 4.4))
    out["dawn"] = integrate(s0, np.ones_like(ts), np.full_like(ts, 1.38))

    # Scene 1 (Headwind): slow labored uphill cadence with surge on each pedal stroke
    t1 = np.maximum(0.0, ts - 9.0)
    gust = 1.0 - 0.30 * np.exp(-((ts - 14.3) / 1.5) ** 2)
    s1 = (78.0 + 26.0 * np.sin(t1 * 4.0)) * gust
    out["wind"] = integrate(s1, np.ones_like(ts), np.full_like(ts, 1.38))

    # Scene 2 (Downhill joy): accelerates cleanly over the crest into exhilarating coast!
    s2 = np.zeros_like(ts)
    pm2 = np.zeros_like(ts)
    for i, t in enumerate(ts):
        tl = max(0.0, t - 18.0)
        s2[i] = lerp(115.0, 395.0, smoothstep(0.6, 4.2, tl)) * (1.0 - 0.12 * smoothstep(9.2, 11.2, tl))
        pm2[i] = 1.0 - smoothstep(2.0, 2.9, tl)
    out["joy"] = integrate(s2, pm2, np.full_like(ts, 1.34))

    # Scene 3 (Storm): steady, resilient, determined cadence through heavy rain
    t3 = np.maximum(0.0, ts - 28.5)
    s3 = 148.0 + 18.0 * np.sin(t3 * 5.8)
    out["storm"] = integrate(s3, np.ones_like(ts), np.full_like(ts, 1.38))

    # Scene 4 (Starlight & End): calm unhurried coastal ride slowing gently into serene stillness
    s4 = np.zeros_like(ts)
    pm4 = np.zeros_like(ts)
    sc4 = np.zeros_like(ts)
    for i, t in enumerate(ts):
        sc4[i] = lerp(1.30, 0.72, smoothstep(47.4, 53.0, t))
        s4[i] = lerp(84.0, 26.0, smoothstep(46.8, 52.8, t)) * (1.0 - smoothstep(52.8, 54.0, t) * 0.5)
        pm4[i] = 1.0 - smoothstep(48.6, 50.6, t)
    out["night"] = integrate(s4, pm4, sc4)
    return out


# ---------------------------------------------------------------------------
# Individual scene renderers (pure functions of global time t and frame idx)
# ---------------------------------------------------------------------------

def render_dawn(t: float, fi: int, assets: dict, motion: dict) -> Image.Image:
    boil = fi // 3
    m = motion["dawn"]
    dist = float(m["dist"][fi])
    w_ang = float(m["wheel"][fi])
    p_ang = float(m["pedal"][fi])

    # Soft watercolor wash blooms outward onto bare textured cream paper during 0..2.2s
    wash_in = smoothstep(0.0, 2.4, t)
    if wash_in < 0.995:
        img = Image.blend(assets["paper_blank"], assets["skies"]["dawn"], wash_in)
    else:
        img = assets["skies"]["dawn"].copy()

    if wash_in > 0.08:
        stamp_rgba(img, assets["glows"]["sun_dawn"], 990.0 - dist * 0.03, 392.0 - t * 2.2, 0.85 * wash_in)
        scroll_strip(img, assets["strips"]["clouds_dawn"], dist * 0.08 + t * 5.0, 74.0)
        scroll_strip(img, assets["strips"]["dawn_far"], dist * 0.14, 344.0)
        scroll_strip(img, assets["strips"]["dawn_mid"], dist * 0.32, 386.0)

    d = ImageDraw.Draw(img, "RGBA")

    # Faint morning valley mist veil
    if wash_in > 0.15:
        d.rectangle((0, 488, W, 560), fill=(248, 240, 224, int(55 * wash_in)))

    # Blueprint pencil drafting grid ticks & SVG prompt annotation fading out as pelican wakes
    grid_a = smoothstep(0.05, 0.7, t) * (1.0 - smoothstep(3.2, 5.4, t))
    if grid_a > 0.02:
        gc = rgba((108, 134, 158), 64 * grid_a)
        for gx in range(80, W - 40, 80):
            for gy in range(80, H - 60, 80):
                d.line([(gx - 5, gy), (gx + 5, gy)], fill=gc, width=1)
                d.line([(gx, gy - 5), (gx, gy + 5)], fill=gc, width=1)
        tag_a = smoothstep(0.4, 1.1, t) * (1.0 - smoothstep(2.7, 3.9, t))
        if tag_a > 0.02:
            d.text(
                (44, 34),
                '<svg prompt="pelican on a bicycle">',
                font=assets["fonts"]["mono_hint"],
                fill=rgba((82, 108, 132), 148 * tag_a),
            )

    def road_y(x: float) -> float:
        return 554.0 + 5.5 * math.sin((x + dist * 0.45) * 0.0042)

    if wash_in > 0.18:
        draw_road(
            d, road_y, (214, 198, 174), (192, 174, 148), (168, 174, 142),
            (62, 54, 48), dist, boil, thickness=46.0, grass_col=(112, 132, 98),
            grass_lean=0.12, t=t,
        )

    # Floating golden dawn dust motes
    for i in range(18):
        mx = (i * 77.0 + t * (9.0 + (i % 4) * 3.0) - dist * 0.25) % W
        my = 220.0 + (i * 53.0) % 310.0 + math.sin(t * 1.4 + i) * 12.0
        ma = (0.35 + 0.45 * math.sin(t * 2.0 + i * 1.3)) * wash_in
        draw_dot(d, mx, my, 2.1 + (i % 2), rgba((255, 240, 192), 140 * ma))

    # Pelican & bicycle progressive hand-ink awakening -> blink -> hesitant pedal
    bx = lerp(520.0, 560.0, smoothstep(5.4, 9.5, t))
    by = road_y(bx)
    sl = math.atan2(road_y(bx + 4) - road_y(bx - 4), 8.0)

    reveal = smoothstep(0.20, 2.75, t)
    fill_a = smoothstep(1.25, 3.20, t)
    bez_a = smoothstep(0.50, 1.50, t) * (1.0 - smoothstep(5.8, 8.6, t))
    bez_drift = smoothstep(5.3, 8.8, t)

    # Expressive glance down at webbed feet before first push, then looking ahead at sunrise
    look_down = smoothstep(3.6, 4.3, t) * (1.0 - smoothstep(5.2, 6.0, t))
    wobble = 0.042 * math.sin((t - 4.3) * 8.5) * smoothstep(4.2, 4.5, t) * (1.0 - smoothstep(5.2, 6.2, t))
    wobble += 0.022 * math.sin((t - 5.5) * 6.5) * smoothstep(5.4, 5.8, t) * (1.0 - smoothstep(7.2, 8.6, t))
    breath = 0.04 * math.sin(t * 2.2)

    draw_pelican_and_bike(
        d, bx, by, sl, 1.38, w_ang, p_ang, boil, t,
        palette=PALETTES["dawn"],
        wind=lerp(0.12, 0.58, smoothstep(5.4, 9.2, t)),
        torso_lean=0.04 + look_down * 0.14 + breath,
        neck_forward=0.05 + look_down * 0.25,
        neck_lift=-look_down * 0.32 + smoothstep(6.2, 9.0, t) * 0.10,
        head_tilt=-look_down * 0.36 + smoothstep(6.2, 9.0, t) * 0.08,
        beak_open=0.06 * smoothstep(5.0, 5.4, t) * (1.0 - smoothstep(5.8, 6.5, t)),
        blink=blink_wave(t, (3.48, 3.85, 6.95)),
        brow_ang=look_down * 0.35,
        gaze=(lerp(0.65, 0.35, look_down), lerp(0.08, -0.78, look_down)),
        pitch_add=wobble,
        reveal=reveal,
        fill_alpha=fill_a,
        bezier_alpha=bez_a,
        bezier_drift=bez_drift,
    )

    # Opening bell sparkle ping at 5.65s
    if 5.6 <= t <= 6.35:
        bu = (t - 5.6) / 0.75
        ring_r = 6.0 + bu * 24.0
        ba = int((1.0 - bu) * 200)
        bx_b, by_b = bx + 44.0, by - 144.0
        d.ellipse((bx_b - ring_r, by_b - ring_r, bx_b + ring_r, by_b + ring_r), outline=rgba((246, 206, 108), ba), width=2)

    # Opening title card (upper open watercolor sky, dissolves softly before subtitles)
    title_a = smoothstep(0.55, 1.55, t) * (1.0 - smoothstep(2.90, 3.95, t))
    if title_a > 0.01:
        lift = smoothstep(2.90, 3.95, t) * -14.0
        t_col = rgba((48, 40, 36), 238 * title_a)
        sh_col = rgba((248, 240, 224), 150 * title_a)
        draw_tracked_text(d, "HOW THE PELICAN FEELS", W * 0.5, 148.0 + lift, assets["fonts"]["title"], t_col, tracking=5.2, shadow_col=sh_col)
        # Delicate hand-inked rule with diamond flourish
        rw = 148.0 * smoothstep(0.8, 1.6, t)
        ry = 186.0 + lift
        rc = rgba((110, 94, 80), 175 * title_a)
        d.line([(W * 0.5 - rw, ry), (W * 0.5 - 8, ry)], fill=rc, width=1)
        d.line([(W * 0.5 + 8, ry), (W * 0.5 + rw, ry)], fill=rc, width=1)
        d.polygon([(W * 0.5, ry - 4), (W * 0.5 + 4, ry), (W * 0.5, ry + 4), (W * 0.5 - 4, ry)], fill=rc)
        draw_tracked_text(
            d, "a sketch in six breaths", W * 0.5, 214.0 + lift,
            assets["fonts"]["tagline"], rgba((92, 78, 66), 215 * title_a), tracking=1.6, shadow_col=sh_col,
        )
    return img


def render_wind(t: float, fi: int, assets: dict, motion: dict) -> Image.Image:
    boil = fi // 3
    m = motion["wind"]
    dist = float(m["dist"][fi])
    w_ang = float(m["wheel"][fi])
    p_ang = float(m["pedal"][fi])

    img = assets["skies"]["wind"].copy()
    # Hint of golden hope breaking on far right ridge near end of climb
    hope = smoothstep(15.6, 18.6, t)
    if hope > 0.02:
        stamp_rgba(img, assets["glows"]["sun_dawn"], 1140.0, 355.0, 0.72 * hope)

    scroll_strip(img, assets["strips"]["clouds_wind"], dist * 0.16 + t * 28.0, 48.0)
    scroll_strip(img, assets["strips"]["wind_far"], dist * 0.22, 290.0)
    scroll_strip(img, assets["strips"]["wind_mid"], dist * 0.44, 344.0)

    d = ImageDraw.Draw(img, "RGBA")

    # Steep steady uphill slope easing slightly right at the ridge crest
    grade = lerp(-0.148, -0.075, smoothstep(16.2, 18.8, t))

    def road_y(x: float) -> float:
        return 522.0 + (x - 500.0) * grade + 4.5 * math.sin((x + dist * 0.35) * 0.0045)

    draw_road(
        d, road_y, (166, 158, 144), (140, 132, 118), (118, 116, 100),
        (42, 44, 48), dist, boil, thickness=46.0, grass_col=(82, 86, 70),
        grass_lean=-1.35, t=t,
    )

    # Sweeping pale watercolor headwind ribbon streaks
    gust_str = 1.0 + 0.65 * math.exp(-((t - 14.3) / 1.45) ** 2)
    for i in range(11):
        wy_s = 130.0 + i * 44.0 + math.sin(t * 2.1 + i) * 14.0
        wx_s = W - ((t * (290.0 + (i % 3) * 85.0) * gust_str + i * 193.0) % (W + 320.0)) + 160.0
        ln = 95.0 + (i % 4) * 38.0
        pts_w = [
            (wx_s, wy_s),
            (wx_s - ln * 0.45, wy_s + 5.0 * math.sin(t * 5.0 + i) + ln * 0.04),
            (wx_s - ln, wy_s + ln * 0.07),
        ]
        d.line(pts_w, fill=rgba((240, 238, 232), int(48 + 34 * (i % 2) * gust_str * 0.7)), width=1, joint="curve")

    bx = lerp(475.0, 540.0, smoothstep(9.5, 18.5, t))
    by = road_y(bx)
    sl = math.atan2(road_y(bx + 4) - road_y(bx - 4), 8.0)

    # Brief misaligned "broken SVG draft" ghost flickering in the strongest gust (self-doubt!)
    ghost_a = smoothstep(13.0, 13.7, t) * (1.0 - smoothstep(15.2, 16.0, t))
    ghost_a *= 0.68 + 0.32 * math.sin(t * 17.0)
    strain = 0.03 * math.sin(p_ang * 2.0)

    draw_pelican_and_bike(
        d, bx, by, sl, 1.38, w_ang, p_ang, boil, t,
        palette=PALETTES["wind"],
        wind=1.65 * gust_str,
        torso_lean=0.25 + strain,
        neck_forward=0.46 + 0.14 * (gust_str - 1.0),
        neck_lift=-0.26,
        head_tilt=-0.10 + hope * 0.16,
        beak_open=0.11 + 0.06 * math.sin(t * 4.2),
        blink=blink_wave(t, (11.4, 14.9, 17.4)),
        squint=0.68,
        brow_ang=-0.42,
        gaze=(0.82, -0.06 + hope * 0.25),
        ghost_alpha=ghost_a,
    )

    # Tumbling ochre autumn leaves blowing against the pelican
    for lx0, ly0, spd, ph, sz, lcol in assets["leaves"]:
        lx = W - ((t * spd * gust_str + lx0) % (W + 180.0)) + 90.0
        ly = (ly0 + math.sin(t * 3.2 + ph) * 28.0 + t * 24.0) % (H - 40.0)
        ang_l = t * 5.2 + ph
        cs, sn = math.cos(ang_l), math.sin(ang_l)
        lp = [
            (lx - sz * cs, ly - sz * sn),
            (lx - sz * 0.45 * sn, ly + sz * 0.45 * cs),
            (lx + sz * cs, ly + sz * sn),
            (lx + sz * 0.45 * sn, ly - sz * 0.45 * cs),
        ]
        d.polygon(lp, fill=rgba(lcol, 212), outline=rgba((58, 42, 32), 145))
    return img


def render_joy(t: float, fi: int, assets: dict, motion: dict) -> Image.Image:
    boil = fi // 3
    tl = t - 18.5
    m = motion["joy"]
    dist = float(m["dist"][fi])
    w_ang = float(m["wheel"][fi])
    p_ang = float(m["pedal"][fi])

    img = assets["skies"]["joy"].copy()
    stamp_rgba(img, assets["glows"]["sun_joy"], 1045.0, 158.0, 0.92)
    scroll_strip(img, assets["strips"]["clouds_joy"], dist * 0.09 + t * 14.0, 38.0)

    # Sparkling turquoise coastal sea band peeking between the green rolling hills
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 392, W, 456), fill=(104, 168, 186, 175))
    for si in range(28):
        sx = (si * 61.0 - dist * 0.12) % W
        sy = 400.0 + (si * 13.0) % 44.0
        sa = int(90 + 95 * (0.5 + 0.5 * math.sin(t * 4.5 + si * 2.1)))
        d.line([(sx, sy), (sx + 16.0 + (si % 3) * 9.0, sy)], fill=(255, 252, 232, sa), width=2)

    # Warm diagonal watercolor sunbeams radiating behind hills
    for bi in range(4):
        bx0 = 980.0 + bi * 32.0
        bx1 = 140.0 + bi * 265.0 + math.sin(t * 0.7 + bi) * 24.0
        bw_r = 78.0 + (bi % 2) * 34.0
        d.polygon([(bx0, 0), (bx0 + 48, 0), (bx1 + bw_r, H), (bx1, H)], fill=(255, 246, 198, 22))

    # Two tiny distant seagulls soaring alongside the pelican
    for gi, (gx_b, gy_b, gspd, gsc) in enumerate(((260.0, 165.0, 26.0, 1.0), (340.0, 198.0, 31.0, 0.78))):
        gx = (gx_b + tl * gspd) % (W + 100) - 50
        gy = gy_b + math.sin(t * 1.9 + gi * 2.0) * 14.0
        fl = math.sin(t * 4.8 + gi * 1.5) * 7.0 * gsc
        d.line(
            [(gx - 18 * gsc, gy - fl), (gx - 7 * gsc, gy - 5 * gsc), (gx, gy),
             (gx + 7 * gsc, gy - 5 * gsc), (gx + 18 * gsc, gy - fl)],
            fill=(255, 252, 244, 225), width=2, joint="curve",
        )
        d.line([(gx - 18 * gsc, gy - fl), (gx, gy), (gx + 18 * gsc, gy - fl)], fill=(62, 68, 76, 110), width=1)

    scroll_strip(img, assets["strips"]["joy_far"], dist * 0.22, 318.0)
    scroll_strip(img, assets["strips"]["joy_mid"], dist * 0.48, 356.0)
    d = ImageDraw.Draw(img, "RGBA")

    # Smooth crest transition from gentle uphill -> euphoric sweeping downhill!
    grade = lerp(-0.06, 0.165, smoothstep(0.0, 2.3, tl))

    def road_y(x: float) -> float:
        return 506.0 + (x - 550.0) * grade + 9.0 * math.sin((x + dist * 0.55) * 0.0052)

    draw_road(
        d, road_y, (226, 206, 166), (206, 182, 138), (112, 152, 92),
        (52, 46, 38), dist, boil, thickness=48.0, grass_col=(74, 116, 64),
        grass_lean=-1.15, flowers=True, t=t,
    )

    bx = lerp(495.0, 595.0, smoothstep(0.2, 4.5, tl))
    by = road_y(bx)
    sl = math.atan2(road_y(bx + 4) - road_y(bx - 4), 8.0)

    # Spread BOTH grand wings wide & kick webbed feet off the pedals!
    wing_sp = smoothstep(2.0, 3.6, tl) * (1.0 - 0.18 * smoothstep(9.2, 10.6, tl))
    coast = smoothstep(1.9, 3.2, tl)
    # Momentary weightless airborne flight over a meadow swell around 24.4..26.5s!
    jump_u = clamp((tl - 5.7) / 2.2)
    hop_y = 32.0 * (math.sin(jump_u * math.pi) ** 1.35) if 0.0 < jump_u < 1.0 else 0.0
    pitch_add = -0.14 * math.sin(jump_u * math.pi) - 0.04 * wing_sp

    draw_pelican_and_bike(
        d, bx, by, sl, 1.34, w_ang, p_ang, boil, t,
        palette=PALETTES["joy"],
        wind=lerp(0.85, 2.15, smoothstep(0.5, 3.6, tl)),
        speed_blur=smoothstep(1.4, 4.0, tl),
        torso_lean=lerp(0.10, -0.14, wing_sp),
        neck_forward=-0.08 * wing_sp,
        neck_lift=0.42 * wing_sp,
        head_tilt=0.34 * wing_sp + 0.05 * math.sin(t * 2.8),
        beak_open=0.52 * wing_sp,
        happy_eye=wing_sp,
        wing_spread=wing_sp,
        coast=coast,
        hop_y=hop_y,
        pitch_add=pitch_add,
    )

    # Joyful bell ring sparkle cresting the hill at 20.85s
    if 20.8 <= t <= 21.6:
        bu = (t - 20.8) / 0.8
        rr = 8.0 + bu * 32.0
        d.ellipse((bx + 40 - rr, by - 140 - rr, bx + 40 + rr, by - 140 + rr), outline=rgba((255, 240, 148), int((1.0 - bu) * 210)), width=2)

    # Floating dandelion seeds, flower petals, and golden sunlit sparkles
    for px0, py0, spd, ph, sz, pcol in assets["petals"]:
        px = W - ((t * spd + px0) % (W + 160.0)) + 80.0
        py = (py0 + math.sin(t * 2.8 + ph) * 26.0 - t * 14.0) % (H - 35.0)
        if sz < 3.4:
            # Tiny glowing dandelion puff
            draw_dot(d, px, py, 2.1, rgba((255, 252, 238), 215))
            d.line([(px, py), (px + 5, py + 4)], fill=(255, 250, 232, 130), width=1)
        else:
            ang_p = t * 4.4 + ph
            cs, sn = math.cos(ang_p), math.sin(ang_p)
            d.polygon([
                (px - sz * cs, py - sz * sn),
                (px - sz * 0.55 * sn, py + sz * 0.55 * cs),
                (px + sz * cs, py + sz * sn),
                (px + sz * 0.55 * sn, py - sz * 0.55 * cs),
            ], fill=rgba(pcol, 218))
    return img


def render_storm(t: float, fi: int, assets: dict, motion: dict) -> Image.Image:
    boil = fi // 3
    m = motion["storm"]
    dist = float(m["dist"][fi])
    w_ang = float(m["wheel"][fi])
    p_ang = float(m["pedal"][fi])

    img = assets["skies"]["storm"].copy()
    # Two dramatic lightning flashes (31.8s and 35.4s)
    flash = 0.0
    bolt_x = 0.0
    for lt, bx_l in ((31.80, 930.0), (35.40, 310.0)):
        dt_l = t - lt
        if 0.0 <= dt_l <= 0.42:
            f_val = math.exp(-dt_l / 0.11) * (1.0 if dt_l < 0.09 else (0.78 if 0.12 < dt_l < 0.19 else 0.35))
            if f_val > flash:
                flash = f_val
                bolt_x = bx_l

    # Distant clearing rose-indigo glow near end of storm (36.6..38.5s)
    clear = smoothstep(36.2, 38.8, t)
    scroll_strip(img, assets["strips"]["clouds_storm"], dist * 0.18 + t * 38.0, 26.0)

    d = ImageDraw.Draw(img, "RGBA")
    if clear > 0.02:
        d.rectangle((0, 410, W, 560), fill=(154, 146, 152, int(68 * clear)))
    if flash > 0.04:
        d.rectangle((0, 0, W, H), fill=(214, 224, 246, int(135 * flash)))
        # Crisp hand-inked forked lightning bolt in the far distance
        if flash > 0.35:
            bolt = [
                (bolt_x, 42), (bolt_x - 24, 128), (bolt_x + 12, 184),
                (bolt_x - 36, 276), (bolt_x - 10, 344), (bolt_x - 42, 420),
            ]
            d.line(bolt, fill=(248, 250, 255, int(240 * flash)), width=3)
            d.line([(bolt_x + 12, 184), (bolt_x + 54, 248), (bolt_x + 42, 294)], fill=(232, 240, 255, int(195 * flash)), width=2)

    scroll_strip(img, assets["strips"]["storm_far"], dist * 0.24, 346.0)
    scroll_strip(img, assets["strips"]["storm_mid"], dist * 0.48, 392.0)
    d = ImageDraw.Draw(img, "RGBA")

    def road_y(x: float) -> float:
        return 552.0 + 4.5 * math.sin((x + dist * 0.4) * 0.004)

    bx = 470.0
    by = road_y(bx)
    sl = math.atan2(road_y(bx + 4) - road_y(bx - 4), 8.0)
    lamp_on = smoothstep(29.0, 29.8, t)

    draw_road(
        d, road_y, (52, 62, 74), (36, 44, 56), (26, 34, 44),
        (16, 20, 28), dist, boil, thickness=50.0, grass_col=(36, 48, 52),
        grass_lean=-1.75 * (1.0 - clear * 0.55), wet_puddles=True, lamp_x=bx + 70.0, t=t,
    )

    # Background rain layer (behind pelican)
    rain_dens = 1.0 - clear * 0.62
    rain_dx = -0.34
    for i, (rx0, ry0, rlen, rspd, ra, rw) in enumerate(assets["rain"]):
        if i % 2 != 0:
            continue
        if (i / 175.0) > rain_dens:
            continue
        ry = (ry0 + t * rspd) % (H + 60.0) - 30.0
        rx = (rx0 + t * rspd * rain_dx) % (W + 180.0) - 90.0
        d.line([(rx, ry), (rx + rlen * rain_dx, ry + rlen)], fill=(192, 208, 224, int(ra * 0.62)), width=1)

    # Warm golden brass headlamp cone cutting right through the slanting storm
    lens_x, lens_y = draw_pelican_and_bike(
        d, bx, by, sl, 1.38, w_ang, p_ang, boil, t,
        palette=PALETTES["storm"],
        wind=2.15 * (1.0 - clear * 0.5),
        torso_lean=0.28,
        neck_forward=0.40,
        neck_lift=-0.30,
        head_tilt=-0.06,
        beak_open=0.0,
        blink=blink_wave(t, (31.86, 34.4, 37.2)),
        squint=0.58,
        brow_ang=-0.52,
        gaze=(0.88, 0.04),
        headlamp=lamp_on,
        wet_spray=0.95 * rain_dens,
    )
    draw_headlamp_beam(d, assets["glows"]["lamp_spot"], img, lens_x, lens_y, sl + 0.05, lamp_on, length=430.0)

    # Foreground crisp diagonal rain streaks (lit warm amber inside headlamp beam!)
    d = ImageDraw.Draw(img, "RGBA")
    for i, (rx0, ry0, rlen, rspd, ra, rw) in enumerate(assets["rain"]):
        if i % 2 == 0:
            continue
        if (i / 175.0) > rain_dens:
            continue
        ry = (ry0 + t * rspd * 1.15) % (H + 70.0) - 35.0
        rx = (rx0 + t * rspd * 1.15 * rain_dx) % (W + 180.0) - 90.0
        in_beam = (lens_x < rx < lens_x + 410.0) and (abs(ry - (lens_y + (rx - lens_x) * 0.14)) < 18.0 + (rx - lens_x) * 0.22)
        rc = (254, 238, 178, min(225, ra + 70)) if (in_beam and lamp_on > 0.3) else (208, 222, 236, ra)
        d.line([(rx, ry), (rx + rlen * rain_dx, ry + rlen)], fill=rc, width=rw)
    return img


def render_night(t: float, fi: int, assets: dict, motion: dict) -> Image.Image:
    boil = fi // 3
    m = motion["night"]
    dist = float(m["dist"][fi])
    w_ang = float(m["wheel"][fi])
    p_ang = float(m["pedal"][fi])

    img = assets["skies"]["night"].copy()
    moon_x, moon_y = 978.0, 148.0
    stamp_rgba(img, assets["glows"]["moon_halo"], moon_x, moon_y, 0.95)

    d = ImageDraw.Draw(img, "RGBA")

    # Twinkling hand-inked starfield
    for sx, sy, sr, ph, spd, scol in assets["stars"]:
        tw = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(t * spd + ph))
        draw_dot(d, sx, sy, sr * (0.85 + 0.25 * tw), rgba(scol, 230 * tw))
        if sr > 1.85 and tw > 0.78:
            d.line([(sx - 4.5, sy), (sx + 4.5, sy)], fill=rgba(scol, 120 * tw), width=1)
            d.line([(sx, sy - 4.5), (sx, sy + 4.5)], fill=rgba(scol, 120 * tw), width=1)

    # Whisper-faint constellation of a bird & wheel high in the upper-left sky
    con_a = smoothstep(40.2, 43.0, t) * (1.0 - 0.45 * smoothstep(49.5, 51.0, t))
    if con_a > 0.02:
        c_nodes = [
            (215, 138), (242, 118), (272, 126), (268, 154), (236, 160),  # tiny diamond/wheel hint
            (272, 126), (298, 94), (328, 86), (370, 92),  # soaring neck + long beak!
            (256, 106), (222, 74),  # lifted wing tip
        ]
        cc = rgba((216, 228, 248), 72 * con_a)
        for i in range(4):
            draw_dashed(d, c_nodes[i], c_nodes[i + 1], cc, 4, 5, 1)
        draw_dashed(d, c_nodes[4], c_nodes[0], cc, 4, 5, 1)
        for i in range(5, 8):
            draw_dashed(d, c_nodes[i], c_nodes[i + 1], cc, 4, 5, 1)
        draw_dashed(d, c_nodes[9], c_nodes[10], cc, 4, 5, 1)
        draw_dashed(d, c_nodes[2], c_nodes[9], cc, 4, 5, 1)
        for nx, ny in set(c_nodes):
            draw_dot(d, nx, ny, 2.3, rgba((254, 248, 224), 195 * con_a))

    # Gentle shooting star arcing across the upper sky at 42.3..43.45s
    if 42.30 <= t <= 43.45:
        su = (t - 42.30) / 1.15
        sa = math.sin(su * math.pi)
        hx = lerp(640.0, 875.0, su)
        hy = lerp(82.0, 178.0, su * su * 0.45 + su * 0.55)
        tx_s = hx - 92.0 * (0.4 + 0.6 * sa)
        ty_s = hy - 38.0 * (0.4 + 0.6 * sa)
        for k in range(5):
            u0, u1 = k / 5.0, (k + 1) / 5.0
            d.line(
                [(lerp(tx_s, hx, u0), lerp(ty_s, hy, u0)), (lerp(tx_s, hx, u1), lerp(ty_s, hy, u1))],
                fill=rgba((255, 248, 218), int(215 * sa * u1)), width=1 if k < 3 else 2,
            )
        draw_dot(d, hx, hy, 2.6, rgba((255, 253, 240), int(245 * sa)))

    # Glowing paper-reserve crescent moon
    mr = 34.0
    d.ellipse((moon_x - mr, moon_y - mr, moon_x + mr, moon_y + mr), fill=(252, 245, 220, 250))
    # Carve shadow crescent using local nocturnal sky wash tint
    d.ellipse((moon_x - mr + 14, moon_y - mr - 6, moon_x + mr + 14, moon_y + mr - 6), fill=(32, 49, 78, 252))

    # Distant dark headland islands along horizon
    scroll_strip(img, assets["strips"]["night_far"], dist * 0.08, 318.0)

    # Shimmering silver-gold moon-path reflection across tranquil ocean water
    d = ImageDraw.Draw(img, "RGBA")
    for row_i in range(28):
        u = row_i / 27.0
        ry = 414.0 + u * 124.0
        rw = (14.0 + u * 86.0) * (0.72 + 0.28 * math.sin(t * 2.4 + row_i * 1.1))
        rx = moon_x + math.sin(t * 1.5 + row_i * 0.85) * (6.0 + u * 16.0)
        ra = int(lerp(135, 38, u) * (0.65 + 0.35 * math.sin(t * 3.1 + row_i * 1.7)))
        d.line([(rx - rw, ry), (rx + rw, ry)], fill=(248, 238, 206, ra), width=2 if u > 0.35 else 1)

    def road_y(x: float) -> float:
        return 552.0 + 7.5 * math.sin((x - 640.0) * 0.0023)

    draw_road(
        d, road_y, (64, 72, 88), (46, 54, 70), (20, 28, 42),
        (14, 18, 28), dist, boil, thickness=44.0, grass_col=(28, 40, 56),
        grass_lean=-0.22, t=t,
    )

    # Lone picturesque coastal pine drifting into frame on the far right during Act VI stillness
    end_u = smoothstep(47.4, 53.0, t)
    if end_u > 0.01:
        px_tree = lerp(1360.0, 1085.0, smoothstep(47.0, 52.2, t))
        py_tree = road_y(px_tree) + 6.0
        t_ink = rgba((16, 22, 34), 238)
        trunk = quad_bezier((px_tree, py_tree), (px_tree - 16, py_tree - 85), (px_tree - 4, py_tree - 178), 10)
        ink_line(d, trunk, t_ink, 11, boil + 500, 0.8, sketch=False)
        for bx_o, by_o, rx_c, ry_c in ((-44, -142, 48, 17), (32, -126, 42, 15), (-8, -184, 56, 20), (-58, -108, 30, 12)):
            d.line([(px_tree - 8, py_tree + by_o + 22), (px_tree + bx_o, py_tree + by_o + 4)], fill=t_ink, width=4)
            d.ellipse((px_tree + bx_o - rx_c, py_tree + by_o - ry_c, px_tree + bx_o + rx_c, py_tree + by_o + ry_c), fill=rgba((22, 32, 48), 238))

    # Pelican glides serenely forward, softly pulling right into wide horizon during Act VI
    bx = lerp(495.0, 865.0, end_u)
    by = road_y(bx)
    sl = math.atan2(road_y(bx + 4) - road_y(bx - 4), 8.0)
    b_scale = lerp(1.30, 0.72, end_u)

    # Rising faint luminous dust motes echoing the dawn's Bezier seeds returning to stars
    for i in range(10):
        du = ((t * 0.28 + i * 0.1) % 1.0)
        mx = bx - 52.0 * b_scale - du * 185.0 + math.sin(t * 2.0 + i) * 14.0
        my = by - 25.0 - du * 210.0
        ma = math.sin(du * math.pi) * 0.72
        draw_dot(d, mx, my, 2.2 * (1.0 - du * 0.4), rgba((252, 238, 184), 175 * ma))

    lens_x, lens_y = draw_pelican_and_bike(
        d, bx, by, sl, b_scale, w_ang, p_ang, boil, t,
        palette=PALETTES["night"],
        wind=lerp(0.45, 0.14, end_u),
        torso_lean=-0.04,
        neck_forward=-0.04,
        neck_lift=0.22,
        head_tilt=0.18 + 0.04 * math.sin(t * 1.4),
        beak_open=0.0,
        blink=blink_wave(t, (41.2, 45.6, 50.1), dur=0.34),
        gaze=(0.55, 0.58),
        headlamp=0.88,
    )
    draw_headlamp_beam(d, assets["glows"]["lamp_spot"], img, lens_x, lens_y, sl + 0.04, 0.72, length=310.0 * (b_scale / 1.3))

    # Warm drifting golden fireflies above the coastal grasses
    for fx0, fy0, ph, spd, amp_f in assets["fireflies"]:
        fx = (fx0 - dist * 0.35 + math.sin(t * spd * 0.65 + ph) * amp_f) % (W - 40) + 20
        fy = fy0 + math.cos(t * spd * 0.8 + ph * 1.3) * 16.0
        pulse = (0.5 + 0.5 * math.sin(t * (spd * 1.6) + ph)) ** 1.6
        if pulse > 0.08:
            stamp_rgba(img, assets["glows"]["firefly"], fx, fy, 0.85 * pulse)

    # Act VI serene closing title plate (49.3..53.5s) tucked cleanly in left-center open night sky
    end_card_a = smoothstep(49.2, 50.6, t) * (1.0 - smoothstep(52.9, 53.9, t))
    if end_card_a > 0.01:
        d = ImageDraw.Draw(img, "RGBA")
        tx_c = 472.0
        ty_c = 228.0
        cream = rgba((249, 241, 222), 240 * end_card_a)
        gold = rgba((224, 200, 152), 215 * end_card_a)
        sh = rgba((10, 15, 26), 155 * end_card_a)
        draw_tracked_text(d, "HOW THE PELICAN FEELS", tx_c, ty_c, assets["fonts"]["title_end"], cream, tracking=4.4, shadow_col=sh)
        rw = 128.0 * smoothstep(49.5, 50.7, t)
        ry = ty_c + 36.0
        d.line([(tx_c - rw, ry), (tx_c - 8, ry)], fill=gold, width=1)
        d.line([(tx_c + 8, ry), (tx_c + rw, ry)], fill=gold, width=1)
        d.ellipse((tx_c - 4.5, ry - 4.5, tx_c + 4.5, ry + 4.5), outline=gold, width=1)
        draw_tracked_text(d, "drawn by hand, moved by grace", tx_c, ty_c + 64.0, assets["fonts"]["tagline"], gold, tracking=1.3, shadow_col=sh)
        # Quiet poetic SVG bookend
        draw_tracked_text(d, "</svg>", tx_c, ty_c + 102.0, assets["fonts"]["mono_hint"], rgba((210, 192, 158), 138 * end_card_a), tracking=1.8)

    # Final gentle fade to deep nocturnal archival paper
    fade_out = smoothstep(52.85, 53.95, t)
    if fade_out > 0.005:
        img = Image.blend(img, assets["paper_night"], fade_out)
    return img


def draw_subtitle(img: Image.Image, t: float, assets: dict) -> None:
    for t0, t1, text, is_dark in SUBTITLES:
        if t0 <= t <= t1:
            a = smoothstep(t0, t0 + 0.30, t) * (1.0 - smoothstep(t1 - 0.30, t1, t))
            if a <= 0.01:
                return
            halo = assets["glows"]["sub_dark"] if is_dark else assets["glows"]["sub_light"]
            stamp_rgba(img, halo, W * 0.5, 654.0, alpha_scale=a)
            d = ImageDraw.Draw(img, "RGBA")
            fg = rgba((247, 239, 220), 245 * a) if is_dark else rgba((36, 30, 26), 242 * a)
            sh = rgba((8, 12, 22), 165 * a) if is_dark else rgba((250, 244, 230), 170 * a)
            draw_tracked_text(d, text, W * 0.5, 653.0, assets["fonts"]["sub"], fg, tracking=0.35, shadow_col=sh)
            return


SCENE_RENDERERS = (render_dawn, render_wind, render_joy, render_storm, render_night)


def render_frame(fi: int, assets: dict, motion: dict) -> Image.Image:
    t = fi / FPS
    half = XFADE * 0.5

    # Determine active scene index
    s_idx = 4
    for i in range(5):
        if t < SCENE_CUTS[i + 1]:
            s_idx = i
            break

    # Cross-fade smoothly across scene boundaries
    img: Image.Image | None = None
    for cut_i in range(1, 5):
        cut_t = SCENE_CUTS[cut_i]
        if cut_t - half < t < cut_t + half:
            a = smoothstep(cut_t - half, cut_t + half, t)
            im_prev = SCENE_RENDERERS[cut_i - 1](t, fi, assets, motion)
            im_next = SCENE_RENDERERS[cut_i](t, fi, assets, motion)
            img = Image.blend(im_prev, im_next, a)
            break

    if img is None:
        img = SCENE_RENDERERS[s_idx](t, fi, assets, motion)

    draw_subtitle(img, t, assets)

    # Apply fast 4-strip deckled cream paper margin (softly darkening on final fade-out)
    if t < 53.95:
        apply_frame(img, assets["edges"])
        if t > 52.85:
            img = Image.blend(img, assets["paper_night"], smoothstep(52.85, 53.95, t))
    return img


# ---------------------------------------------------------------------------
# Main rendering pipeline: audio synth -> pre-bake -> pipe raw RGB24 to ffmpeg
# ---------------------------------------------------------------------------

def resolve_ffmpeg() -> str:
    if os.path.isfile(FFMPEG_DEFAULT) and os.access(FFMPEG_DEFAULT, os.X_OK):
        return FFMPEG_DEFAULT
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(f"ffmpeg not found at {FFMPEG_DEFAULT} or on PATH")


def main() -> None:
    t_start = time.perf_counter()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = resolve_ffmpeg()

    print("1/3  Synthesizing warm acoustic piano & cello soundtrack (54.0s stereo)...", flush=True)
    with tempfile.TemporaryDirectory(prefix="pelican_film_") as tmp:
        tmp_dir = Path(tmp)
        wav_path = tmp_dir / "soundtrack.wav"
        err_path = tmp_dir / "ffmpeg_stderr.log"

        t0 = time.perf_counter()
        generate_soundtrack(wav_path)
        print(f"     Soundtrack ready in {time.perf_counter() - t0:.1f}s.", flush=True)

        print("2/3  Pre-baking textured cream paper grain & watercolor scene layers...", flush=True)
        t1 = time.perf_counter()
        assets = build_assets()
        motion = precompute_motion()
        print(f"     Assets pre-baked in {time.perf_counter() - t1:.1f}s.", flush=True)

        print(f"3/3  Rendering {TOTAL_FRAMES} frames ({W}x{H} @ {FPS} fps) -> {out_path}", flush=True)
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loglevel", "warning",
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
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-shortest",
            str(out_path),
        ]

        t_ren = time.perf_counter()
        with open(err_path, "wb") as err_f:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_f)
            assert proc.stdin is not None
            try:
                for fi in range(TOTAL_FRAMES):
                    frame_img = render_frame(fi, assets, motion)
                    proc.stdin.write(frame_img.tobytes())
                    if (fi + 1) % 144 == 0 or fi == TOTAL_FRAMES - 1:
                        el = time.perf_counter() - t_ren
                        fps_eff = (fi + 1) / max(1e-6, el)
                        eta = (TOTAL_FRAMES - fi - 1) / max(1e-6, fps_eff)
                        print(
                            f"     Frame {fi + 1:4d}/{TOTAL_FRAMES} "
                            f"({(fi + 1) * 100.0 / TOTAL_FRAMES:5.1f}%) | "
                            f"{fps_eff:5.1f} fps | elapsed {el:5.1f}s | ETA {eta:4.1f}s",
                            flush=True,
                        )
            except BrokenPipeError:
                pass
            finally:
                try:
                    proc.stdin.flush()
                    proc.stdin.close()
                except OSError:
                    pass
                rc = proc.wait()

        if rc != 0:
            err_txt = err_path.read_text(errors="replace").strip()
            print(f"ffmpeg failed (exit {rc}):\n{err_txt}", file=sys.stderr)
            raise RuntimeError(f"ffmpeg exited with status {rc}")

    size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"Done! Saved {out_path} ({size_mb:.2f} MB) in {time.perf_counter() - t_start:.1f}s total.")


if __name__ == "__main__":
    main()
