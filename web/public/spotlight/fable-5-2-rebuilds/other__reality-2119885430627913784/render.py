#!/usr/bin/env python3
"""Clawd Creates & Releases Claude Fable 5.2 — 24s Orbital Launch Short Film.

Renders 720 frames (1280x720 @ 30 fps) procedurally via stdlib + Pillow + NumPy,
synthesizes a beat-synced stereo soundtrack (120 BPM, 48 kHz) with story SFX,
and pipes raw RGB24 frames directly to /opt/homebrew/bin/ffmpeg -> output.mp4.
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

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Video & Audio Specs
# ---------------------------------------------------------------------------
WIDTH, HEIGHT = 1280, 720
FPS = 30
DURATION = 24.0
TOTAL_FRAMES = int(DURATION * FPS)  # 720 frames
SAMPLE_RATE = 48000
BG_W, BG_H = 320, 180  # 1/4-res vectorized backdrop & glow canvas
BLOOM_W, BLOOM_H = 160, 90
ORB_RES = 112
CARD_W, CARD_H = 112, 66

FFMPEG_DEFAULT = "/opt/homebrew/bin/ffmpeg"
HELVETICA_PATH = "/System/Library/Fonts/HelveticaNeue.ttc"
MENLO_PATH = "/System/Library/Fonts/Menlo.ttc"

_RESAMPLE = getattr(Image, "Resampling", Image)
BILINEAR = _RESAMPLE.BILINEAR
LANCZOS = _RESAMPLE.LANCZOS

# ---------------------------------------------------------------------------
# Color Palette ("Warm Orbital Atelier")
# ---------------------------------------------------------------------------
C_VOID = (6, 8, 16)
C_IVORY = (246, 240, 230)
C_CHAMPAGNE = (232, 200, 154)
C_MUTED = (146, 154, 176)
C_SLATE_DARK = (21, 26, 40)
C_SLATE_MID = (34, 42, 62)
C_SLATE_LIT = (56, 67, 94)

C_CORAL = (217, 119, 87)       # Iconic Clawd coral-terracotta (#D97757)
C_CORAL_LIT = (242, 152, 118)
C_CORAL_HOT = (255, 204, 178)
C_CORAL_DEEP = (138, 60, 37)
C_EYE = (26, 19, 17)
C_CHEEK = (255, 148, 132)

C_CYAN = (94, 234, 212)
C_SKY = (56, 189, 248)
C_GOLD = (251, 191, 36)
C_AMBER = (245, 158, 11)
C_VIOLET = (167, 139, 250)
C_MINT = (52, 211, 153)
C_CRIMSON = (239, 83, 80)

# ---------------------------------------------------------------------------
# Math, Easing & Safe PIL Helpers
# ---------------------------------------------------------------------------


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 1.0 if x >= e1 else 0.0
    u = clamp01((x - e0) / (e1 - e0))
    return u * u * (3.0 - 2.0 * u)


def ease_out_cubic(t: float) -> float:
    u = 1.0 - clamp01(t)
    return 1.0 - u * u * u


def ease_in_cubic(t: float) -> float:
    u = clamp01(t)
    return u * u * u


def ease_in_out_cubic(t: float) -> float:
    u = clamp01(t)
    return 4.0 * u * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 3) * 0.5


def ease_out_back(t: float, s: float = 1.70158) -> float:
    u = clamp01(t) - 1.0
    return 1.0 + (s + 1.0) * u * u * u + s * u * u


def ease_out_elastic(t: float) -> float:
    u = clamp01(t)
    if u <= 0.0 or u >= 1.0:
        return u
    return math.pow(2.0, -9.0 * u) * math.sin((u * 10.0 - 0.75) * (2.0 * math.pi / 3.0)) + 1.0


def rgba(col: tuple[int, int, int], a: float = 255.0) -> tuple[int, int, int, int]:
    return (
        int(clamp(col[0], 0, 255)),
        int(clamp(col[1], 0, 255)),
        int(clamp(col[2], 0, 255)),
        int(clamp(a, 0, 255)),
    )


def mix_col(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    u = clamp01(t)
    return (
        int(c1[0] + (c2[0] - c1[0]) * u),
        int(c1[1] + (c2[1] - c1[1]) * u),
        int(c1[2] + (c2[2] - c1[2]) * u),
    )


def safe_rect(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
    if x1 - x0 < 0.8 or y1 - y0 < 0.8:
        return
    draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=max(1, int(width)))


def safe_rrect(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    r: float = 0.0,
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
    w, h = x1 - x0, y1 - y0
    if w < 1.0 or h < 1.0:
        return
    rad = max(0.0, min(r, w * 0.5, h * 0.5))
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=rad,
        fill=fill,
        outline=outline,
        width=max(1, int(width)),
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
    if rx < 0.5 or ry < 0.5:
        return
    draw.ellipse(
        [cx - rx, cy - ry, cx + rx, cy + ry],
        fill=fill,
        outline=outline,
        width=max(1, int(width)),
    )


def draw_glow_dot(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    col: tuple[int, int, int],
    alpha: float = 255.0,
    hot_core: bool = True,
) -> None:
    if r < 0.4 or alpha < 2.0:
        return
    safe_ellipse(draw, cx, cy, r * 3.1, r * 3.1, fill=rgba(col, alpha * 0.12))
    safe_ellipse(draw, cx, cy, r * 1.85, r * 1.85, fill=rgba(col, alpha * 0.28))
    safe_ellipse(draw, cx, cy, r, r, fill=rgba(col, alpha * 0.85))
    if hot_core and r >= 1.5:
        safe_ellipse(draw, cx, cy, r * 0.45, r * 0.45, fill=rgba(C_IVORY, alpha * 0.92))


def draw_spark4(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_out: float,
    r_in: float,
    rot: float,
    fill: tuple[int, int, int, int],
) -> None:
    if r_out < 1.0 or fill[3] < 2:
        return
    pts = []
    for i in range(8):
        ang = rot + i * (math.pi * 0.25)
        rad = r_out if (i & 1) == 0 else r_in
        pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
    draw.polygon(pts, fill=fill)


def draw_sunburst(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    rays: int,
    rot: float,
    col: tuple[int, int, int],
    alpha: float,
    thick: int = 3,
) -> None:
    if alpha < 2.0 or r_out <= r_in:
        return
    c_main = rgba(col, alpha)
    w = max(1, int(thick))
    for i in range(rays):
        ang = rot + (2.0 * math.pi * i) / rays
        ca, sa = math.cos(ang), math.sin(ang)
        r1 = r_out if (i & 1) == 0 else lerp(r_in, r_out, 0.78)
        x0, y0 = cx + ca * r_in, cy + sa * r_in
        x1, y1 = cx + ca * r1, cy + sa * r1
        draw.line([(x0, y0), (x1, y1)], fill=c_main, width=w)
        if w >= 3:
            hr = w * 0.48
            safe_ellipse(draw, x1, y1, hr, hr, fill=c_main)
    safe_ellipse(draw, cx, cy, max(1.5, r_in * 0.72), max(1.5, r_in * 0.72), fill=rgba(C_IVORY, alpha * 0.95))


def text_advance(draw: ImageDraw.ImageDraw, text: str, font) -> float:
    if not text:
        return 0.0
    if hasattr(font, "getlength"):
        try:
            return float(font.getlength(text))
        except Exception:
            pass
    b_wrap = draw.textbbox((0, 0), "|" + text + "|", font=font)
    b_bar = draw.textbbox((0, 0), "||", font=font)
    return float(max(0, (b_wrap[2] - b_wrap[0]) - (b_bar[2] - b_bar[0])))


def draw_text_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font,
    fill,
    tracking: float = 0.0,
) -> float:
    if not text:
        return 0.0
    if abs(tracking) < 0.05:
        bx0, by0, bx1, by1 = draw.textbbox((0, 0), text, font=font)
        tw, th = bx1 - bx0, by1 - by0
        draw.text((cx - tw * 0.5 - bx0, cy - th * 0.5 - by0), text, font=font, fill=fill)
        return float(tw)
    widths = [text_advance(draw, ch, font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    bx0, by0, bx1, by1 = draw.textbbox((0, 0), text, font=font)
    y_pos = cy - (by1 - by0) * 0.5 - by0
    x_pos = cx - total * 0.5
    for ch, cw in zip(text, widths):
        if ch != " ":
            draw.text((x_pos, y_pos), ch, font=font, fill=fill)
        x_pos += cw + tracking
    return float(total)


def paste_gradient_text(
    canvas: Image.Image,
    cx: float,
    cy: float,
    text: str,
    font,
    top_col: tuple[int, int, int],
    bot_col: tuple[int, int, int],
    alpha: float = 1.0,
    shimmer: float = -1.0,
    glow_col: tuple[int, int, int] = C_CORAL,
) -> tuple[int, int]:
    a = clamp01(alpha)
    if a < 0.01 or not text:
        return (0, 0)
    probe = ImageDraw.Draw(canvas)
    bx0, by0, bx1, by1 = probe.textbbox((0, 0), text, font=font)
    tw = max(1, int(math.ceil(bx1 - bx0)))
    th = max(1, int(math.ceil(by1 - by0)))
    pad = 18
    mw, mh = tw + pad * 2, th + pad * 2

    mask = Image.new("L", (mw, mh), 0)
    ImageDraw.Draw(mask).text((pad - bx0, pad - by0), text, font=font, fill=255)
    mask_f = np.asarray(mask, dtype=np.float32) * a
    mask_u8 = Image.fromarray(np.clip(mask_f, 0, 255).astype(np.uint8))

    px = int(round(cx - tw * 0.5 - pad))
    py = int(round(cy - th * 0.5 - pad))

    # Crisp dark separation shadow + warm outer bloom
    blur_m = mask_u8.filter(ImageFilter.GaussianBlur(radius=7))
    blur_f = np.asarray(blur_m, dtype=np.float32)
    shad_m = Image.fromarray(np.clip(blur_f * 0.62, 0, 255).astype(np.uint8))
    canvas.paste(Image.new("RGB", (mw, mh), (5, 7, 15)), (px, py + 8), shad_m)
    glow_m = Image.fromarray(np.clip(blur_f * 0.34, 0, 255).astype(np.uint8))
    canvas.paste(Image.new("RGB", (mw, mh), glow_col), (px, py), glow_m)

    # Vertical gradient fill + optional liquid-gold diagonal shimmer sweep
    yy = np.linspace(0.0, 1.0, mh, dtype=np.float32)[:, None]
    t_arr = np.array(top_col, dtype=np.float32)
    b_arr = np.array(bot_col, dtype=np.float32)
    grad = np.broadcast_to(t_arr + (b_arr - t_arr) * yy[..., None], (mh, mw, 3)).copy()
    if -0.25 <= shimmer <= 1.35:
        xx = np.linspace(0.0, 1.0, mw, dtype=np.float32)[None, :]
        diag = xx - yy * 0.32 - shimmer
        band = np.exp(-((diag / 0.085) ** 2))
        fine = np.exp(-((diag / 0.025) ** 2)) * 0.65
        spec = np.clip(band * 0.85 + fine, 0.0, 1.4)[..., None]
        grad += spec * np.array([90.0, 72.0, 48.0], dtype=np.float32)

    grad_img = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8))
    canvas.paste(grad_img, (px, py), mask_u8)
    return (tw, th)


# ---------------------------------------------------------------------------
# Safe macOS Font Discovery & Caching
# ---------------------------------------------------------------------------


class FontBank:
    """Safely inspects HelveticaNeue.ttc and Menlo.ttc indices across macOS versions."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, int], object] = {}
        self._styles: dict[str, tuple[str, int]] = {}
        self._probe_ttc(
            HELVETICA_PATH,
            {
                "black": [("condensed black", ()), ("black", ("italic",)), ("heavy", ("italic",)), ("bold", ("italic",))],
                "bold": [("bold", ("italic", "condensed")), ("bold", ("italic",)), ("medium", ("italic",))],
                "med": [("medium", ("italic",)), ("regular", ("italic",))],
                "light": [("light", ("italic", "ultra")), ("thin", ("italic",)), ("regular", ("italic",))],
            },
        )
        self._probe_ttc(
            MENLO_PATH,
            {
                "mono_bold": [("bold", ("italic",)), ("regular", ("italic",))],
                "mono": [("regular", ("italic",))],
            },
        )

    def _probe_ttc(self, path: str, roles: dict[str, list[tuple[str, tuple[str, ...]]]]) -> None:
        entries: list[tuple[int, str]] = []
        if Path(path).is_file():
            for idx in range(18):
                try:
                    f = ImageFont.truetype(path, 20, index=idx)
                    _, style = f.getname()
                    entries.append((idx, (style or "").lower()))
                except Exception:
                    break
        for role, prefs in roles.items():
            chosen = 0
            found = False
            for want, reject in prefs:
                for idx, st in entries:
                    if want in st and not any(bad in st for bad in reject):
                        chosen = idx
                        found = True
                        break
                if found:
                    break
            self._styles[role] = (path, chosen)

    def get(self, role: str, size: int):
        sz = max(8, int(round(size)))
        key = (role, sz)
        if key in self._cache:
            return self._cache[key]
        path, idx = self._styles.get(role, (HELVETICA_PATH, 0))
        font = None
        for try_path, try_idx in ((path, idx), (path, 0), (HELVETICA_PATH, 0), (MENLO_PATH, 0)):
            try:
                if Path(try_path).is_file():
                    font = ImageFont.truetype(try_path, sz, index=try_idx)
                    break
            except Exception:
                continue
        if font is None:
            font = ImageFont.load_default()
        self._cache[key] = font
        return font


# ---------------------------------------------------------------------------
# Precomputed Deterministic Grids, Particles & Masks
# ---------------------------------------------------------------------------


class Assets:
    def __init__(self) -> None:
        rng = np.random.default_rng(52026)

        # Low-res backdrop grid (aspect-corrected)
        gx = np.linspace(0.0, 1.0, BG_W, dtype=np.float32)[None, :]
        gy = np.linspace(0.0, 1.0, BG_H, dtype=np.float32)[:, None]
        self.gx = np.broadcast_to(gx, (BG_H, BG_W))
        self.gy = np.broadcast_to(gy, (BG_H, BG_W))
        aspect = WIDTH / float(HEIGHT)
        self.ax = (self.gx - 0.5) * aspect
        self.ay = self.gy - 0.5

        # Live shader card grids
        sx = np.linspace(-1.4, 1.4, CARD_W, dtype=np.float32)[None, :]
        sy = np.linspace(-0.85, 0.85, CARD_H, dtype=np.float32)[:, None]
        self.sx = np.broadcast_to(sx, (CARD_H, CARD_W))
        self.sy = np.broadcast_to(sy, (CARD_H, CARD_W))
        self.sr = np.sqrt(self.sx * self.sx + self.sy * self.sy)
        self.sa = np.arctan2(self.sy, self.sx)

        # 3D-projected spherical Fable core LUT
        ox = np.linspace(-1.05, 1.05, ORB_RES, dtype=np.float32)[None, :]
        oy = np.linspace(-1.05, 1.05, ORB_RES, dtype=np.float32)[:, None]
        self.ox = np.broadcast_to(ox, (ORB_RES, ORB_RES))
        self.oy = np.broadcast_to(oy, (ORB_RES, ORB_RES))
        or2 = self.ox * self.ox + self.oy * self.oy
        self.orad = np.sqrt(or2)
        self.oz = np.sqrt(np.maximum(1.0 - or2, 0.0))
        self.omask = np.clip((1.0 - self.orad) * 26.0 + 0.5, 0.0, 1.0)
        self.ofres = np.power(np.clip(1.0 - self.oz, 0.0, 1.0), 2.5)
        # Top-left key light direction normalized
        lx, ly, lz = -0.45, -0.52, 0.726
        ndotl = np.clip(self.ox * lx + self.oy * ly + self.oz * lz, 0.0, 1.0)
        self.ospec = np.power(ndotl, 18.0)
        self.ov = np.arcsin(np.clip(self.oy, -1.0, 1.0))

        # Deep space stars (x, y, radius, phase, speed, parallax, color_idx)
        n_stars = 190
        self.stars = []
        star_cols = (C_IVORY, C_CHAMPAGNE, C_SKY, C_CORAL_HOT, C_VIOLET)
        for _ in range(n_stars):
            self.stars.append((
                float(rng.uniform(-60, WIDTH + 60)),
                float(rng.uniform(0, HEIGHT * 0.88)),
                float(rng.choice([0.9, 1.2, 1.6, 2.2], p=[0.48, 0.30, 0.16, 0.06])),
                float(rng.uniform(0.0, math.tau)),
                float(rng.uniform(1.4, 4.2)),
                float(rng.uniform(0.08, 0.28)),
                star_cols[int(rng.choice(len(star_cols), p=[0.52, 0.18, 0.14, 0.09, 0.07]))],
            ))

        # Ambient floating workshop dust motes
        self.motes = [
            (
                float(rng.uniform(0, WIDTH)),
                float(rng.uniform(80, 560)),
                float(rng.uniform(1.0, 2.4)),
                float(rng.uniform(-12.0, 14.0)),
                float(rng.uniform(-8.0, -2.0)),
                float(rng.uniform(0.0, math.tau)),
            )
            for _ in range(38)
        ]

        # 260 3D orbiting core particles (Act III & IV)
        pal_core = (C_CORAL_LIT, C_GOLD, C_CYAN, C_VIOLET, C_IVORY)
        self.core_pts = []
        for i in range(260):
            band = i % 3
            self.core_pts.append((
                float(rng.uniform(0.0, math.tau)),                 # base angle
                float(rng.uniform(1.1, 2.7) * (1 if i % 2 else -1)),  # angular speed
                float(rng.uniform(98.0, 208.0)),                   # orbit radius
                float(rng.uniform(-0.55, 0.55) + (band - 1) * 0.42),  # orbital tilt
                float(rng.uniform(-0.35, 0.35)),                   # inclination z
                float(rng.uniform(1.5, 3.8)),                      # size
                pal_core[int(rng.integers(0, len(pal_core)))],
                i / 260.0,                                         # spawn threshold
            ))

        # 340 radial supernova burst particles & diamond shards (Act V)
        pal_burst = (C_CORAL_HOT, C_CORAL_LIT, C_GOLD, C_CYAN, C_VIOLET, C_IVORY)
        self.burst_pts = []
        for i in range(340):
            ang = float(rng.uniform(0.0, math.tau))
            spd = float(rng.power(0.55) * 760.0 + 75.0)
            kind = 0 if i % 5 else (1 if i % 2 else 2)  # 0=dot/streak, 1=diamond, 2=spark4
            self.burst_pts.append((
                ang,
                spd,
                float(rng.uniform(1.6, 5.2)),
                pal_burst[int(rng.integers(0, len(pal_burst)))],
                kind,
                float(rng.uniform(0.0, math.tau)),
                float(rng.uniform(-3.0, 3.0)),
                float(rng.uniform(0.6, 1.5)),
            ))

        # Subtle vignette multiply mask (pure C ImageChops.multiply)
        vy = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        vx = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
        vr2 = vx * vx * 0.72 + vy * vy * 0.88
        vig = np.clip(1.04 - 0.36 * np.power(vr2, 1.35), 0.56, 1.0)
        vig_u8 = np.repeat((vig * 255.0).astype(np.uint8)[..., None], 3, axis=2)
        self.vignette = Image.fromarray(vig_u8)

        # 4 lightweight monochrome anti-banding dither tiles (0..2)
        self.dithers = []
        for _ in range(4):
            n = rng.integers(0, 3, size=(HEIGHT, WIDTH, 1), dtype=np.uint8)
            self.dithers.append(Image.fromarray(np.repeat(n, 3, axis=2)))

        self.white_frame = Image.new("RGB", (WIDTH, HEIGHT), (255, 245, 234))
        self.black_frame = Image.new("RGB", (WIDTH, HEIGHT), C_VOID)


# ---------------------------------------------------------------------------
# Procedural Stereo Soundtrack & Story-Synced SFX (120 BPM, F Lydian)
# ---------------------------------------------------------------------------


def _box_lp(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 1 or len(x) == 0:
        return x
    cs = np.cumsum(np.pad(x, (k, 0), mode="constant"), dtype=np.float64)
    return ((cs[k:] - cs[:-k]) / float(k)).astype(np.float32)


def _add_mono(buf: np.ndarray, t0: float, sig: np.ndarray, gain: float = 1.0, pan: float = 0.0) -> None:
    total = buf.shape[1]
    i0 = int(round(t0 * SAMPLE_RATE))
    n = len(sig)
    if n == 0 or i0 >= total or i0 + n <= 0:
        return
    s0 = max(0, -i0)
    d0 = max(0, i0)
    cnt = min(n - s0, total - d0)
    ang = (clamp(pan, -1.0, 1.0) + 1.0) * (math.pi * 0.25)
    seg = sig[s0 : s0 + cnt]
    buf[0, d0 : d0 + cnt] += seg * (math.cos(ang) * gain)
    buf[1, d0 : d0 + cnt] += seg * (math.sin(ang) * gain)


def _add_pad_chord(
    buf: np.ndarray,
    t0: float,
    dur: float,
    freqs: list[float],
    gain: float,
    atk: float = 0.45,
    rel: float = 0.65,
    bright: float = 0.35,
) -> None:
    n = int(round((dur + rel) * SAMPLE_RATE))
    if n <= 0:
        return
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    env = np.minimum(t / max(0.01, atk), 1.0)
    tail = np.clip((dur + rel - t) / max(0.01, rel), 0.0, 1.0)
    env = env * env * (3.0 - 2.0 * env) * tail * tail * (3.0 - 2.0 * tail)
    sig_l = np.zeros(n, dtype=np.float32)
    sig_r = np.zeros(n, dtype=np.float32)
    w_scale = 1.0 / max(1.0, math.sqrt(len(freqs)))
    for i, f in enumerate(freqs):
        ph = i * 0.91
        det = 1.0032 if (i & 1) == 0 else 0.9968
        w1 = np.float32(math.tau * f)
        w2 = np.float32(math.tau * f * det)
        vl = np.sin(w1 * t + ph) + bright * 0.42 * np.sin(2.0 * w1 * t + ph) + bright * 0.16 * np.sin(3.0 * w1 * t)
        vr = np.sin(w2 * t + ph + 0.4) + bright * 0.42 * np.sin(2.0 * w2 * t + ph) + bright * 0.16 * np.sin(3.0 * w2 * t)
        sig_l += vl * w_scale
        sig_r += vr * w_scale
    total = buf.shape[1]
    i0 = int(round(t0 * SAMPLE_RATE))
    s0, d0 = max(0, -i0), max(0, i0)
    cnt = min(n - s0, total - d0)
    if cnt > 0:
        e = env[s0 : s0 + cnt] * gain
        buf[0, d0 : d0 + cnt] += sig_l[s0 : s0 + cnt] * e
        buf[1, d0 : d0 + cnt] += sig_r[s0 : s0 + cnt] * e


def _fm_bell(freq: float, dur: float, mod_idx: float = 1.6, decay: float = 4.8) -> np.ndarray:
    n = max(1, int(round(dur * SAMPLE_RATE)))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    atk = np.minimum(t / 0.005, 1.0)
    env = atk * np.exp(-decay * t)
    mod = mod_idx * np.exp(-decay * 1.9 * t) * np.sin(np.float32(math.tau * freq * 2.0) * t)
    return (np.sin(np.float32(math.tau * freq) * t + mod) * env).astype(np.float32)


def _kick(dur: float = 0.26, f_hi: float = 138.0, f_lo: float = 45.0) -> np.ndarray:
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    freq = f_lo + (f_hi - f_lo) * np.exp(-28.0 * t)
    phase = np.cumsum(freq, dtype=np.float64) * (math.tau / SAMPLE_RATE)
    env = np.minimum(t / 0.003, 1.0) * np.exp(-11.5 * t)
    return (np.sin(phase).astype(np.float32) * env).astype(np.float32)


def synthesize_audio(wav_path: Path) -> None:
    n_total = TOTAL_FRAMES * (SAMPLE_RATE // FPS)  # exact 1,152,000 samples (24.000s)
    mix = np.zeros((2, n_total), dtype=np.float32)
    rng = np.random.default_rng(7752)

    # 1. Lush warm analog pad progression (F Lydian — wondrous, bright, cinematic)
    chords = [
        (0.05, 3.85, [87.31, 174.61, 220.00, 261.63, 329.63, 392.00], 0.14, 0.90, 0.85, 0.22),  # Fmaj9
        (4.00, 2.00, [146.83, 220.00, 261.63, 329.63, 349.23],        0.13, 0.35, 0.55, 0.28),  # Dm9
        (6.00, 2.00, [110.00, 164.81, 196.00, 246.94, 261.63],        0.13, 0.35, 0.55, 0.32),  # Am9
        (8.00, 2.00, [87.31, 174.61, 220.00, 261.63, 329.63],         0.15, 0.30, 0.55, 0.42),  # Fmaj7
        (10.0, 2.00, [98.00, 196.00, 246.94, 293.66, 329.63],         0.16, 0.28, 0.55, 0.50),  # G6
        (12.0, 2.50, [110.00, 220.00, 261.63, 329.63, 392.00],        0.18, 0.28, 0.50, 0.60),  # Am7
        (14.5, 2.38, [98.00, 196.00, 261.63, 293.66, 392.00, 440.00], 0.20, 0.40, 0.14, 0.72),  # G9sus4 build
        # Breath silence at 17.00..17.35s, then triumphant release!
        (17.35, 2.15, [87.31, 174.61, 220.00, 261.63, 329.63, 392.00, 523.25], 0.24, 0.08, 0.75, 0.80),
        (19.50, 1.50, [98.00, 196.00, 246.94, 329.63, 392.00, 440.00],         0.21, 0.25, 0.75, 0.68),
        (21.00, 2.35, [87.31, 174.61, 220.00, 261.63, 329.63, 493.88, 523.25], 0.20, 0.35, 0.90, 0.46),
    ]
    for c in chords:
        _add_pad_chord(mix, *c)

    # 2. Sparkling stereo FM arpeggio (1/8 notes @ 120 BPM = 0.25s)
    arp_act2 = [349.23, 440.00, 523.25, 659.25, 587.33, 523.25, 440.00, 392.00]
    for step in range(20):
        ts = 4.0 + step * 0.25
        f = arp_act2[step % len(arp_act2)]
        _add_mono(mix, ts, _fm_bell(f, 0.42, 1.1, 6.0), gain=0.068, pan=math.sin(step * 0.9) * 0.55)

    arp_act3 = [349.23, 523.25, 659.25, 783.99, 880.00, 783.99, 659.25, 523.25]
    for step in range(22):
        ts = 9.0 + step * 0.25
        f = arp_act3[step % len(arp_act3)] * (1.0 if step < 12 else (1.0 if step % 4 else 1.5))
        _add_mono(mix, ts, _fm_bell(f, 0.38, 1.5, 6.4), gain=0.078, pan=math.cos(step * 1.1) * 0.62)

    arp_act5 = [523.25, 659.25, 783.99, 880.00, 1046.50, 880.00, 783.99, 659.25]
    for step in range(18):
        ts = 17.5 + step * 0.25
        fade = 1.0 - max(0.0, (ts - 20.5) / 1.8)
        _add_mono(mix, ts, _fm_bell(arp_act5[step % len(arp_act5)], 0.52, 1.3, 4.8),
                  gain=0.075 * clamp01(fade), pan=math.sin(step * 0.85) * 0.72)

    # 3. Soft electronic groove (kick, brushed hats, warm bass pulse)
    kick_s = _kick(0.26, 136.0, 44.0)
    hat_raw = rng.standard_normal(int(0.055 * SAMPLE_RATE)).astype(np.float32)
    hat_hp = np.empty_like(hat_raw)
    hat_hp[0] = hat_raw[0]
    hat_hp[1:] = hat_raw[1:] - 0.88 * hat_raw[:-1]
    hat_t = np.arange(len(hat_raw), dtype=np.float32) / SAMPLE_RATE
    hat_s = hat_hp * np.exp(-62.0 * hat_t)

    for b in range(12, 29):  # 6.0s .. 14.0s
        tb = b * 0.5
        _add_mono(mix, tb, kick_s, gain=0.19 if b < 18 else 0.27)
        _add_mono(mix, tb + 0.25, hat_s, gain=0.042 if b < 18 else 0.062, pan=0.22 if b % 2 else -0.22)
        if b >= 18 and b % 2 == 1:
            snap = _box_lp(hat_raw, 4) * np.exp(-36.0 * hat_t)
            _add_mono(mix, tb, snap, gain=0.085, pan=0.08)

    # Accelerating ignition pulse (14.5s .. 16.8s)
    t_tick = 14.5
    while t_tick < 16.82:
        p = clamp01((t_tick - 14.5) / 2.3)
        _add_mono(mix, t_tick, kick_s, gain=lerp(0.18, 0.30, p))
        _add_mono(mix, t_tick, _fm_bell(lerp(520.0, 1040.0, p), 0.09, 0.8, 28.0), gain=0.045)
        t_tick += lerp(0.28, 0.085, p * p)

    # Act V celebratory pulse
    for tb in (18.0, 18.5, 19.0, 19.5, 20.0, 20.5, 21.0):
        _add_mono(mix, tb, kick_s, gain=0.24 * (1.0 if tb < 20.5 else 0.6))
        if tb < 20.8:
            _add_mono(mix, tb + 0.25, hat_s, gain=0.048, pan=-0.25 if int(tb * 2) % 2 else 0.25)

    # 4. Story-synced foley & SFX
    # Clawd desk hops (Act I)
    for i, thop in enumerate((0.92, 1.38, 1.82)):
        _add_mono(mix, thop, _fm_bell(290.0 + i * 58.0, 0.14, 0.5, 22.0), gain=0.14, pan=-0.35 + i * 0.1)

    # Holographic easel power-on chime (2.5s)
    for j, f in enumerate((349.23, 523.25, 659.25, 1046.50)):
        _add_mono(mix, 2.50 + j * 0.055, _fm_bell(f, 0.65, 1.4, 4.2), gain=0.11, pan=-0.1 + j * 0.14)

    # Stylus waveform sweeps (Act II)
    for ts, f_ch in ((4.08, 523.25), (5.25, 659.25), (6.35, 783.99)):
        nw = int(0.42 * SAMPLE_RATE)
        tw = np.arange(nw, dtype=np.float32) / SAMPLE_RATE
        wh = _box_lp(rng.standard_normal(nw).astype(np.float32), 18) * np.sin(math.pi * tw / 0.42) ** 2
        _add_mono(mix, ts, wh, gain=0.09, pan=0.15)
        _add_mono(mix, ts + 0.04, _fm_bell(f_ch, 0.55, 1.8, 5.0), gain=0.10, pan=0.2)

    # UI node clicks + swipe morph
    for ts, f_ch in ((7.05, 587.33), (7.45, 783.99), (7.85, 1046.50)):
        _add_mono(mix, ts, _fm_bell(f_ch, 0.25, 0.7, 13.0), gain=0.095, pan=0.35)
    ns = int(0.55 * SAMPLE_RATE)
    ts_arr = np.arange(ns, dtype=np.float32) / SAMPLE_RATE
    sw_freq = 280.0 * np.power(3.4, ts_arr / 0.55)
    sw_ph = np.cumsum(sw_freq, dtype=np.float64) * (math.tau / SAMPLE_RATE)
    _add_mono(mix, 8.28, np.sin(sw_ph).astype(np.float32) * np.sin(math.pi * ts_arr / 0.55) ** 2, gain=0.11)

    # 3 Shader card dock latches (10.0s, 11.0s, 12.0s)
    for i, td in enumerate((10.0, 11.0, 12.0)):
        _add_mono(mix, td, _kick(0.32, 165.0, 42.0), gain=0.34)
        base_f = (698.46, 880.00, 1046.50)[i]
        _add_mono(mix, td, _fm_bell(base_f, 0.78, 2.4, 3.8), gain=0.16, pan=(-0.2, 0.2, 0.0)[i])
        _add_mono(mix, td + 0.03, _fm_bell(base_f * 1.5, 0.65, 1.4, 4.8), gain=0.09)

    # Core ready dual-chime (13.6s)
    _add_mono(mix, 13.60, _fm_bell(783.99, 0.45, 0.9, 6.0), gain=0.12)
    _add_mono(mix, 13.74, _fm_bell(1046.50, 0.70, 1.1, 4.0), gain=0.14)

    # Tension riser (14.6s .. 17.0s)
    nr = int(2.40 * SAMPLE_RATE)
    tr = np.arange(nr, dtype=np.float32) / SAMPLE_RATE
    rp = tr / 2.40
    rf = 110.0 * np.power(8.0, rp * rp)
    rph = np.cumsum(rf, dtype=np.float64) * (math.tau / SAMPLE_RATE)
    r_env = (rp ** 2.2) * np.clip((2.40 - tr) / 0.06, 0.0, 1.0)
    r_sig = (np.sin(rph) + 0.35 * np.sin(2.0 * rph)).astype(np.float32) * r_env
    r_air = _box_lp(rng.standard_normal(nr).astype(np.float32), 10) * r_env * 0.55
    _add_mono(mix, 14.60, r_sig + r_air, gain=0.16)

    # Lever half-ratchet (15.9s) & FULL CLUNK (16.5s) + plasma conduit zip
    _add_mono(mix, 15.90, _kick(0.11, 240.0, 75.0), gain=0.22, pan=0.4)
    _add_mono(mix, 15.90, _fm_bell(1320.0, 0.08, 3.2, 34.0), gain=0.08, pan=0.4)
    _add_mono(mix, 16.50, _kick(0.32, 290.0, 48.0), gain=0.46, pan=0.35)
    clank_n = int(0.14 * SAMPLE_RATE)
    ct = np.arange(clank_n, dtype=np.float32) / SAMPLE_RATE
    clank = _box_lp(rng.standard_normal(clank_n).astype(np.float32), 6) * np.exp(-26.0 * ct)
    _add_mono(mix, 16.50, clank + _fm_bell(420.0, 0.14, 4.2, 20.0), gain=0.24, pan=0.35)

    # Conduit zip (16.52 .. 17.0s)
    nz = int(0.46 * SAMPLE_RATE)
    zt = np.arange(nz, dtype=np.float32) / SAMPLE_RATE
    zf = 240.0 + 1450.0 * (zt / 0.46) ** 1.6
    zph = np.cumsum(zf, dtype=np.float64) * (math.tau / SAMPLE_RATE)
    _add_mono(mix, 16.52, np.sin(zph).astype(np.float32) * np.exp(-2.8 * zt), gain=0.12, pan=-0.2)

    # Dramatic implosion breath dip (17.00 .. 17.34s)
    i_dip0 = int(17.00 * SAMPLE_RATE)
    i_dip1 = int(17.34 * SAMPLE_RATE)
    duck = np.linspace(1.0, 0.08, i_dip1 - i_dip0, dtype=np.float32)
    mix[:, i_dip0:i_dip1] *= duck[None, :]

    # Massive Supernova Drop (17.35s)
    sub_n = int(2.2 * SAMPLE_RATE)
    st = np.arange(sub_n, dtype=np.float32) / SAMPLE_RATE
    sf = 32.0 + 78.0 * np.exp(-9.5 * st)
    sph = np.cumsum(sf, dtype=np.float64) * (math.tau / SAMPLE_RATE)
    sub = np.sin(sph).astype(np.float32) * np.minimum(st / 0.008, 1.0) * np.exp(-1.55 * st)
    _add_mono(mix, 17.35, sub, gain=0.58)
    boom_l = _box_lp(rng.standard_normal(sub_n).astype(np.float32), 14) * np.exp(-2.6 * st)
    boom_r = _box_lp(rng.standard_normal(sub_n).astype(np.float32), 14) * np.exp(-2.6 * st)
    i_b = int(17.35 * SAMPLE_RATE)
    cnt_b = min(sub_n, n_total - i_b)
    mix[0, i_b : i_b + cnt_b] += boom_l[:cnt_b] * 0.34
    mix[1, i_b : i_b + cnt_b] += boom_r[:cnt_b] * 0.34

    # Kinetic title lockup chimes + metallic shimmer + final glint
    for ts, f_ch, pn in ((18.02, 523.25, -0.25), (18.28, 659.25, 0.0), (18.60, 1046.50, 0.35)):
        _add_mono(mix, ts, _fm_bell(f_ch, 0.95, 1.9, 3.2), gain=0.14, pan=pn)
    _add_mono(mix, 20.25, _fm_bell(1318.51, 1.1, 1.2, 2.8), gain=0.075, pan=0.25)
    _add_mono(mix, 20.38, _fm_bell(1567.98, 1.0, 1.1, 2.9), gain=0.065, pan=-0.2)
    _add_mono(mix, 22.88, _fm_bell(1046.50, 0.95, 0.9, 3.4), gain=0.09, pan=0.3)
    _add_mono(mix, 22.92, _fm_bell(1567.98, 0.85, 0.8, 3.6), gain=0.06, pan=0.35)

    # 5. Subtle stereo ping-pong delay ambience + soft mastering limiter
    d1 = int(0.1875 * SAMPLE_RATE)
    d2 = int(0.3750 * SAMPLE_RATE)
    wet = np.zeros_like(mix)
    wet[0, d1:] += mix[1, :-d1] * 0.19
    wet[1, d1:] += mix[0, :-d1] * 0.19
    wet[0, d2:] += mix[0, :-d2] * 0.10
    wet[1, d2:] += mix[1, :-d2] * 0.10
    mix += wet

    mix = np.tanh(mix * 1.18) * 0.90
    fi = int(0.05 * SAMPLE_RATE)
    fo = int(0.70 * SAMPLE_RATE)
    mix[:, :fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[None, :]
    mix[:, -fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[None, :] ** 1.5

    pcm = np.ascontiguousarray(np.clip(mix.T * 32767.0, -32767.0, 32767.0).astype("<i2"))
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Vectorized NumPy Background, Shaders & 3D Core Orb
# ---------------------------------------------------------------------------


def render_background(a: Assets, t: float, cam_pan: float) -> Image.Image:
    ax, ay, gy = a.ax, a.ay, a.gy
    rgb = np.empty((BG_H, BG_W, 3), dtype=np.float32)

    if t < 17.42:
        # Deep orbital midnight vertical gradient
        rgb[..., 0] = 6.0 + 16.0 * gy + 8.0 * (gy * gy)
        rgb[..., 1] = 9.0 + 16.0 * gy + 4.0 * (gy * gy)
        rgb[..., 2] = 19.0 + 25.0 * gy + 7.0 * (gy * gy)

        # Distant low-frequency nebula wisps
        nx = ax + cam_pan * 0.08 + t * 0.012
        w1 = 0.5 + 0.5 * np.sin(nx * 2.4 + np.cos(ay * 3.1 - t * 0.12))
        w2 = 0.5 + 0.5 * np.sin(nx * 1.7 - ay * 2.6 + t * 0.09)
        cloud = np.power(w1 * w2, 2.2) * np.exp(-((ay + 0.16) / 0.34) ** 2)
        rgb[..., 0] += cloud * 28.0
        rgb[..., 1] += cloud * 20.0
        rgb[..., 2] += cloud * 56.0

        # Curved orbital planet limb & twilight sunrise atmosphere
        px = ax - (0.14 - cam_pan * 0.09)
        py = ay - 0.98
        pr = np.sqrt(px * px + py * py)
        p_rad = 0.955
        inside = np.clip((p_rad - pr) * 90.0, 0.0, 1.0)
        atmo = np.exp(-((pr - p_rad) / 0.032) ** 2)
        halo = np.exp(-((np.maximum(pr - p_rad, 0.0)) / 0.115) ** 2) * (1.0 - inside * 0.85)
        sun_bias = np.clip(0.5 + (px + 0.18) * 1.15, 0.0, 1.0)
        # Transition along arc: orbital cyan -> lavender -> warm coral-gold sunrise
        ar = 52.0 + 195.0 * (sun_bias ** 1.35)
        ag = 165.0 + 25.0 * np.sin(sun_bias * math.pi) - 22.0 * sun_bias
        ab = 238.0 - 135.0 * (sun_bias ** 1.2)
        rgb *= (1.0 - inside * 0.72)[..., None]
        rgb[..., 0] += inside * 5.0 + atmo * ar * 0.78 + halo * ar * 0.24
        rgb[..., 1] += inside * 8.0 + atmo * ag * 0.78 + halo * ag * 0.24
        rgb[..., 2] += inside * 17.0 + atmo * ab * 0.78 + halo * ab * 0.24

        # Scene-reactive volumetric ambient glow
        if 2.4 < t < 9.2:
            ew = smoothstep(2.4, 3.2, t) * (1.0 - smoothstep(8.2, 9.0, t))
            g = np.exp(-(((ax - 0.25) / 0.56) ** 2 + ((ay + 0.06) / 0.34) ** 2)) * ew
            rgb[..., 0] += g * 34.0
            rgb[..., 1] += g * 44.0
            rgb[..., 2] += g * 58.0
        if t >= 8.6:
            cx_n = lerp(0.0, -0.35, smoothstep(13.8, 14.6, t))
            cw = smoothstep(8.6, 9.6, t)
            docks = smoothstep(9.9, 10.3, t) + smoothstep(10.9, 11.3, t) + smoothstep(11.9, 12.3, t)
            pulse = 1.0 + 0.14 * math.sin(t * (7.0 if t < 14.5 else 18.0))
            if t > 17.0:
                pulse *= lerp(1.0, 1.75, smoothstep(17.0, 17.36, t))
            g_core = np.exp(-(((ax - cx_n) / 0.42) ** 2 + ((ay + 0.07) / 0.34) ** 2)) * cw * (0.28 + 0.25 * docks) * pulse
            rgb[..., 0] += g_core * 88.0
            rgb[..., 1] += g_core * 46.0
            rgb[..., 2] += g_core * 52.0
        if t >= 14.4:
            lw = smoothstep(14.4, 15.0, t)
            g_lev = np.exp(-(((ax - 0.34) / 0.30) ** 2 + ((ay - 0.12) / 0.26) ** 2)) * lw
            if t < 16.5:
                rgb[..., 0] += g_lev * 54.0
                rgb[..., 1] += g_lev * 34.0
                rgb[..., 2] += g_lev * 12.0
            else:
                rgb[..., 0] += g_lev * 22.0
                rgb[..., 1] += g_lev * 62.0
                rgb[..., 2] += g_lev * 52.0
    else:
        # Act V: Radiant swirling Fable Cosmic Nebula
        dt = t - 17.42
        r2 = ax * ax * 0.72 + (ay + 0.03) ** 2
        rad = np.sqrt(r2)
        ang = np.arctan2(ay + 0.03, ax)

        warp1 = np.sin(ax * 2.5 - dt * 0.32 + np.cos(ay * 3.0 + dt * 0.24))
        warp2 = np.cos(ay * 2.8 + ax * 1.6 + dt * 0.28 + 0.6 * warp1)
        rib_coral = np.exp(-((ay + 0.04 + 0.20 * warp1) / 0.25) ** 2) * (0.55 + 0.45 * np.sin(ax * 2.2 - dt * 0.4))
        rib_iris = np.exp(-((ay - 0.08 - 0.24 * warp2) / 0.30) ** 2) * (0.5 + 0.5 * np.cos(ax * 2.0 + dt * 0.35))
        core_glow = np.exp(-r2 * 3.1) * (0.68 + 0.08 * math.sin(dt * 3.1))
        rays = np.power(0.5 + 0.5 * np.cos(ang * 12.0 - dt * 0.42), 5.0) * np.exp(-rad * 1.65)
        after = math.exp(-dt * 1.8) * np.exp(-r2 * 1.4)

        rgb[..., 0] = 6.0 + rib_coral * 74.0 + rib_iris * 38.0 + core_glow * 105.0 + rays * 48.0 + after * 125.0
        rgb[..., 1] = 8.0 + rib_coral * 36.0 + rib_iris * 30.0 + core_glow * 56.0 + rays * 32.0 + after * 88.0
        rgb[..., 2] = 18.0 + rib_coral * 30.0 + rib_iris * 76.0 + core_glow * 58.0 + rays * 38.0 + after * 76.0

        # Subtle luminous horizon curve along very bottom edge
        pr = np.sqrt(ax * ax + (ay - 1.56) ** 2)
        horizon = np.exp(-((pr - 1.12) / 0.042) ** 2)
        rgb[..., 0] += horizon * 72.0
        rgb[..., 1] += horizon * 46.0
        rgb[..., 2] += horizon * 54.0

    u8 = np.clip(rgb, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(u8).resize((WIDTH, HEIGHT), BILINEAR)


def render_shader_preview(a: Assets, kind: int, t: float) -> Image.Image:
    sx, sy, sr, sa = a.sx, a.sy, a.sr, a.sa
    out = np.empty((CARD_H, CARD_W, 3), dtype=np.float32)
    if kind == 0:
        # sdf_fable.glsl — swirling warm coral-gold plasma contours
        v = (
            np.sin(sx * 3.6 + t * 3.2)
            + np.sin(sy * 4.2 - t * 2.5)
            + np.sin((sx + sy) * 3.0 + t * 2.0)
            + np.sin(sr * 6.5 - t * 4.0)
        ) * 0.25
        u = 0.5 + 0.5 * v
        iso = np.exp(-((np.sin(v * 14.0)) / 0.16) ** 2) * 0.55
        out[..., 0] = 26.0 + 218.0 * np.power(u, 0.78) + iso * 65.0
        out[..., 1] = 18.0 + 150.0 * np.power(u, 1.35) + iso * 55.0
        out[..., 2] = 44.0 + 82.0 * (1.0 - u) + 60.0 * np.power(u, 2.5) + iso * 35.0
    elif kind == 1:
        # irid_bloom.frag — prismatic concentric Fresnel wave rings
        ph = sr * 11.5 - t * 4.8 + 0.55 * np.cos(sa * 4.0 + t * 2.1)
        env = np.exp(-sr * 0.55)
        out[..., 0] = 18.0 + (125.0 + 115.0 * np.sin(ph)) * env
        out[..., 1] = 22.0 + (125.0 + 115.0 * np.sin(ph + 1.9)) * env
        out[..., 2] = 38.0 + (130.0 + 115.0 * np.sin(ph + 3.8)) * env
    else:
        # swarm_sim.comp — luminous caustic energy matrix
        g1 = np.exp(-(((sx - 0.55 * math.cos(t * 2.1)) ** 2 + (sy - 0.35 * math.sin(t * 2.7)) ** 2) * 5.5))
        g2 = np.exp(-(((sx + 0.52 * math.sin(t * 1.8)) ** 2 + (sy + 0.32 * math.cos(t * 2.3)) ** 2) * 5.5))
        g3 = np.exp(-((sr * 1.7) ** 2))
        grid = np.maximum(np.exp(-((np.sin(sx * 9.0 + t)) / 0.10) ** 2),
                          np.exp(-((np.sin(sy * 9.0 - t)) / 0.10) ** 2)) * 0.24
        out[..., 0] = 14.0 + g1 * 235.0 + g3 * 120.0 + grid * 70.0
        out[..., 1] = 24.0 + g2 * 225.0 + g1 * 125.0 + g3 * 170.0 + grid * 165.0
        out[..., 2] = 40.0 + g2 * 235.0 + g3 * 220.0 + grid * 195.0
    return Image.fromarray(np.clip(out, 0.0, 255.0).astype(np.uint8))


def paste_core_orb(
    canvas: Image.Image,
    a: Assets,
    cx: float,
    cy: float,
    radius: float,
    t: float,
    stage: float,
    heat: float = 0.0,
) -> None:
    size = int(round(radius * 2.15))
    if size < 8 or stage < 0.02:
        return
    u = np.arctan2(a.ox, np.maximum(a.oz, 1e-4)) + t * (1.1 + 0.6 * stage + 1.8 * heat)
    v = a.ov
    band1 = np.sin(u * 3.0 + np.cos(v * 4.5 - t * 2.4))
    band2 = np.cos(u * 5.0 - v * 3.5 + t * 3.1)
    swirl = 0.5 + 0.28 * band1 + 0.22 * band2
    core_hot = np.power(a.oz, 1.5) * (0.45 + 0.55 * heat)

    rgb = np.empty((ORB_RES, ORB_RES, 3), dtype=np.float32)
    rgb[..., 0] = 42.0 + 195.0 * swirl + a.ofres * (110.0 + 95.0 * heat) + core_hot * 115.0 + a.ospec * 220.0
    rgb[..., 1] = 24.0 + 115.0 * np.power(swirl, 1.4) + a.ofres * (195.0 - 40.0 * heat) + core_hot * 85.0 + a.ospec * 210.0
    rgb[..., 2] = 56.0 + 108.0 * (1.0 - swirl) * min(1.0, stage * 0.7) + a.ofres * 225.0 + core_hot * 75.0 + a.ospec * 205.0

    # Extra white-gold overcharge intensity before launch
    if heat > 0.01:
        rgb = rgb * (1.0 - heat * 0.48) + np.array([255.0, 238.0, 214.0], dtype=np.float32) * (heat * 0.48)

    orb_img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((size, size), BILINEAR)
    alpha_u8 = np.clip(a.omask * clamp01(stage) * 255.0, 0, 255).astype(np.uint8)
    mask_img = Image.fromarray(alpha_u8).resize((size, size), BILINEAR)
    canvas.paste(orb_img, (int(round(cx - size * 0.5)), int(round(cy - size * 0.5))), mask_img)


# ---------------------------------------------------------------------------
# Clawd Mascot Procedural Rig
# ---------------------------------------------------------------------------


def _rot_pt(
    cx: float, cy: float, lx: float, ly: float, ca: float, sa: float, sx: float, sy: float
) -> tuple[float, float]:
    px, py = lx * sx, ly * sy
    return (cx + px * ca - py * sa, cy + px * sa + py * ca)


def _rot_box(
    cx: float,
    cy: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    ca: float,
    sa: float,
    sx: float,
    sy: float,
) -> list[tuple[float, float]]:
    return [
        _rot_pt(cx, cy, x0, y0, ca, sa, sx, sy),
        _rot_pt(cx, cy, x1, y0, ca, sa, sx, sy),
        _rot_pt(cx, cy, x1, y1, ca, sa, sx, sy),
        _rot_pt(cx, cy, x0, y1, ca, sa, sx, sy),
    ]


def draw_clawd(
    draw: ImageDraw.ImageDraw,
    x: float,
    ground_y: float,
    scale: float = 110.0,
    hop: float = 0.0,
    tilt_deg: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    look_x: float = 0.0,
    look_y: float = 0.0,
    expr: str = "neutral",
    blink: float = 0.0,
    walk_phase: float = 0.0,
    arm_l_ang: float = 0.0,
    arm_r_ang: float = 0.0,
    stylus: bool = False,
    stylus_ang: float = -0.35,
    grip_target: tuple[float, float] | None = None,
    rim_col: tuple[int, int, int] = C_CYAN,
    rim_side: int = 1,
    sweat: float = 0.0,
    alpha: float = 1.0,
) -> tuple[float, float]:
    """Draws Clawd anchored at (x, ground_y - hop) and returns the stylus tip coord."""
    a = clamp01(alpha)
    if a < 0.01 or scale < 4.0:
        return (x, ground_y - hop)

    # Soft grounded contact shadow
    sh_scale = clamp(1.0 - hop / (scale * 1.9), 0.35, 1.0)
    safe_ellipse(
        draw,
        x,
        ground_y + 2.0,
        scale * 0.56 * sx * sh_scale,
        scale * 0.095 * sh_scale,
        fill=(6, 8, 16, int(145 * sh_scale * a)),
    )

    cx = x
    cy = ground_y - hop
    rad = math.radians(tilt_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    s = scale

    def box(x0, y0, x1, y1, col, al=255.0):
        draw.polygon(_rot_box(cx, cy, x0 * s, y0 * s, x1 * s, y1 * s, ca, sa, sx, sy), fill=rgba(col, al * a))

    # Subtle 3D extrusion depth behind torso & legs
    dx, dy = 0.032, 0.028
    leg_xs = (-0.36, -0.17, 0.17, 0.36)
    leg_w = 0.062
    leg_h = 0.21
    for i, lx in enumerate(leg_xs):
        lift = max(0.0, math.sin(walk_phase + i * 1.55)) * 0.055 if abs(walk_phase) > 1e-4 else 0.0
        box(lx - leg_w + dx, -leg_h + dy, lx + leg_w + dx, -lift + dy, C_CORAL_DEEP, 235)
    box(-0.50 + dx, -0.82 + dy, 0.50 + dx, -0.20 + dy, C_CORAL_DEEP, 240)

    # Four signature stubby vertical legs
    for i, lx in enumerate(leg_xs):
        lift = max(0.0, math.sin(walk_phase + i * 1.55)) * 0.055 if abs(walk_phase) > 1e-4 else 0.0
        box(lx - leg_w, -leg_h - 0.02, lx + leg_w, -lift, C_CORAL)
        box(lx - leg_w, -leg_h - 0.02, lx - leg_w + 0.025, -lift, C_CORAL_LIT, 120)

    # Articulated arms (either gripping lever target or swinging freely)
    arm_thick = max(4, int(round(s * 0.135)))
    tip = (cx + 0.65 * s, cy - 0.52 * s)

    if grip_target is not None:
        gx, gy = grip_target
        sh_l = _rot_pt(cx, cy, -0.47 * s, -0.50 * s, ca, sa, sx, sy)
        draw.line([sh_l, (gx, gy)], fill=rgba(C_CORAL_DEEP, 240 * a), width=arm_thick + 3)
        draw.line([sh_l, (gx, gy)], fill=rgba(C_CORAL, 255 * a), width=arm_thick)
        safe_ellipse(draw, gx, gy, arm_thick * 0.55, arm_thick * 0.55, fill=rgba(C_CORAL_LIT, 255 * a))
    else:
        for side, ang in ((-1, arm_l_ang), (1, arm_r_ang)):
            sh = _rot_pt(cx, cy, side * 0.46 * s, -0.48 * s, ca, sa, sx, sy)
            a_tot = rad + ang * side
            ex = sh[0] + side * math.cos(a_tot) * (0.21 * s)
            ey = sh[1] + math.sin(a_tot) * (0.21 * s)
            draw.line([(sh[0] + 2, sh[1] + 2), (ex + 2, ey + 2)], fill=rgba(C_CORAL_DEEP, 210 * a), width=arm_thick)
            draw.line([sh, (ex, ey)], fill=rgba(C_CORAL, 255 * a), width=arm_thick)
            safe_ellipse(draw, ex, ey, arm_thick * 0.44, arm_thick * 0.44, fill=rgba(C_CORAL_LIT, 200 * a))
            if side == 1 and stylus:
                sa_tot = stylus_ang + rad * 0.5
                st_len = 0.44 * s
                p0 = (ex - math.cos(sa_tot) * 0.10 * s, ey - math.sin(sa_tot) * 0.10 * s)
                p1 = (ex + math.cos(sa_tot) * st_len, ey + math.sin(sa_tot) * st_len)
                draw.line([p0, p1], fill=rgba(C_CHAMPAGNE, 245 * a), width=max(2, int(s * 0.052)))
                draw.line([ex, ey, p1[0], p1[1]], fill=rgba(C_IVORY, 210 * a), width=max(1, int(s * 0.022)))
                draw_glow_dot(draw, p1[0], p1[1], s * 0.055, C_GOLD, 250 * a)
                tip = p1

    # Main geometric terracotta body + tactile bevel highlights + ambient rim light
    box(-0.50, -0.82, 0.50, -0.20, C_CORAL)
    box(-0.48, -0.82, 0.48, -0.755, C_CORAL_LIT, 195)   # soft top specular bevel
    box(-0.48, -0.255, 0.48, -0.20, C_CORAL_DEEP, 110)  # soft bottom bounce shade
    box(-0.46, -0.78, -0.41, -0.24, C_CORAL_HOT, 65)    # subtle left studio key edge
    if rim_side > 0:
        box(0.455, -0.81, 0.50, -0.21, rim_col, 130)
    elif rim_side < 0:
        box(-0.50, -0.81, -0.455, -0.21, rim_col, 130)

    # Extra front reaching paw across body during two-handed lever tug
    if grip_target is not None:
        gx, gy = grip_target
        sh_r = _rot_pt(cx, cy, 0.10 * s, -0.43 * s, ca, sa, sx, sy)
        draw.line([sh_r, (gx + 2, gy + 5)], fill=rgba(C_CORAL_DEEP, 180 * a), width=max(3, arm_thick - 1))
        draw.line([sh_r, (gx + 2, gy + 5)], fill=rgba(C_CORAL_LIT, 250 * a), width=max(3, arm_thick - 3))
        safe_ellipse(draw, gx + 2, gy + 5, arm_thick * 0.45, arm_thick * 0.45, fill=rgba(C_CORAL_HOT, 235 * a))

    # Expressive Eyes
    ex_off = clamp(look_x, -1.0, 1.0) * 0.055
    ey_off = clamp(look_y, -1.0, 1.0) * 0.038
    eye_y = -0.555 + ey_off
    ew = 0.050
    eh = 0.098 * (1.0 - clamp01(blink) * 0.90)
    if expr == "awe":
        eh *= 1.18
    elif expr == "focused":
        eh *= 0.80

    for i, ex_base in enumerate((-0.215, 0.215)):
        ex = ex_base + ex_off
        if expr == "happy" or (expr == "wink" and i == 1):
            p_l = _rot_pt(cx, cy, (ex - 0.068) * s, (eye_y + 0.025) * s, ca, sa, sx, sy)
            p_m = _rot_pt(cx, cy, ex * s, (eye_y - 0.052) * s, ca, sa, sx, sy)
            p_r = _rot_pt(cx, cy, (ex + 0.068) * s, (eye_y + 0.025) * s, ca, sa, sx, sy)
            draw.line([p_l, p_m, p_r], fill=rgba(C_EYE, 255 * a), width=max(2, int(s * 0.048)), joint="curve")
        elif expr == "strain":
            sgn = 1 if i == 0 else -1
            p_t = _rot_pt(cx, cy, (ex - sgn * 0.055) * s, (eye_y - 0.052) * s, ca, sa, sx, sy)
            p_m = _rot_pt(cx, cy, (ex + sgn * 0.048) * s, eye_y * s, ca, sa, sx, sy)
            p_b = _rot_pt(cx, cy, (ex - sgn * 0.055) * s, (eye_y + 0.052) * s, ca, sa, sx, sy)
            draw.line([p_t, p_m, p_b], fill=rgba(C_EYE, 255 * a), width=max(2, int(s * 0.046)), joint="curve")
        else:
            box(ex - ew, eye_y - eh, ex + ew, eye_y + eh, C_EYE)
            if blink < 0.45:
                if expr == "awe":
                    sc = _rot_pt(cx, cy, (ex - 0.008) * s, (eye_y - 0.028) * s, ca, sa, sx, sy)
                    draw_spark4(draw, sc[0], sc[1], s * 0.042, s * 0.015, 0.2, rgba(C_IVORY, 245 * a))
                else:
                    box(ex - ew + 0.014, eye_y - eh + 0.016, ex - ew + 0.044, eye_y - eh + 0.048, C_IVORY, 220)
            if expr == "focused":
                tilt_b = 0.032 if i == 0 else -0.032
                b0 = _rot_pt(cx, cy, (ex - 0.068) * s, (eye_y - eh - 0.022 - tilt_b) * s, ca, sa, sx, sy)
                b1 = _rot_pt(cx, cy, (ex + 0.068) * s, (eye_y - eh - 0.022 + tilt_b) * s, ca, sa, sx, sy)
                draw.line([b0, b1], fill=rgba(C_CORAL_DEEP, 240 * a), width=max(2, int(s * 0.032)))

    # Warm rosy cheek blushes when happy or winking
    if expr in ("happy", "wink"):
        for ex_base in (-0.32, 0.32):
            cp = _rot_pt(cx, cy, (ex_base + ex_off * 0.6) * s, -0.43 * s, ca, sa, sx, sy)
            safe_ellipse(draw, cp[0], cp[1], s * 0.062, s * 0.032, fill=rgba(C_CHEEK, 150 * a))

    # Tiny comic effort sweat bead during lever pull
    if sweat > 0.05:
        sp = _rot_pt(cx, cy, 0.56 * s, (-0.84 + sweat * 0.14) * s, ca, sa, sx, sy)
        r_sw = s * 0.048 * (1.0 - sweat * 0.25)
        draw.polygon([(sp[0], sp[1] - r_sw * 1.9), (sp[0] - r_sw, sp[1]), (sp[0] + r_sw, sp[1])],
                     fill=rgba(C_SKY, 220 * (1.0 - sweat * 0.4) * a))
        safe_ellipse(draw, sp[0], sp[1], r_sw, r_sw * 0.9, fill=rgba(C_SKY, 220 * (1.0 - sweat * 0.4) * a))

    return tip


# ---------------------------------------------------------------------------
# Orbital Workshop Environment & HUD
# ---------------------------------------------------------------------------


def draw_stars_and_motes(draw: ImageDraw.ImageDraw, a: Assets, t: float, cam_pan: float, in_workshop: bool) -> None:
    for sx, sy, rad, ph, spd, par, col in a.stars:
        if in_workshop and sy > 542:
            continue
        x = (sx - cam_pan * 180.0 * par) % (WIDTH + 40) - 20
        tw = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(t * spd + ph))
        al = (195 if in_workshop else 235) * tw
        safe_ellipse(draw, x, sy, rad, rad, fill=rgba(col, al))
        if rad >= 2.0 and tw > 0.78:
            draw_spark4(draw, x, sy, rad * 3.1, rad * 0.65, 0.0, rgba(col, al * 0.45))

    if in_workshop:
        for mx, my, mr, vx, vy, ph in a.motes:
            x = (mx + vx * t - cam_pan * 60.0) % WIDTH
            y = 74.0 + (my + vy * t) % 466.0
            al = 42.0 * (0.4 + 0.6 * math.sin(t * 1.6 + ph))
            safe_ellipse(draw, x, y, mr, mr, fill=rgba(C_CHAMPAGNE, al))


def draw_orbital_station(draw: ImageDraw.ImageDraw, t: float, cam_pan: float, fonts: FontBank) -> None:
    # Distant sleek orbital satellite ring arc gliding outside the window
    sat_x = 185.0 + t * 14.0 - cam_pan * 45.0
    sat_y = 148.0 - t * 2.2
    draw.line([(sat_x - 22, sat_y - 3), (sat_x + 22, sat_y + 3)], fill=rgba(C_CHAMPAGNE, 110), width=1)
    draw_glow_dot(draw, sat_x, sat_y, 2.2, C_GOLD, 165)

    # Curved panoramic observation window ribs (parallax midground)
    rib_xs = (-40.0, 290.0, 640.0, 990.0, 1320.0)
    for rx in rib_xs:
        px = rx - cam_pan * 105.0
        lean = (px - WIDTH * 0.5) * 0.08
        poly = [
            (px - 10 + lean, 54),
            (px + 10 + lean, 54),
            (px + 15, 544),
            (px - 15, 544),
        ]
        draw.polygon(poly, fill=(14, 18, 30, 165))
        draw.line([(px - 10 + lean, 54), (px - 15, 544)], fill=rgba(C_SLATE_LIT, 72), width=1)
        draw.line([(px + 10 + lean, 54), (px + 15, 544)], fill=rgba(C_CHAMPAGNE, 38), width=1)

    # Upper bulkhead frame
    safe_rect(draw, 0, 0, WIDTH, 56, fill=(12, 16, 27, 232))
    draw.line([(0, 56), (WIDTH, 56)], fill=rgba(C_SLATE_LIT, 145), width=2)
    draw.line([(0, 59), (WIDTH, 59)], fill=rgba(C_CHAMPAGNE, 55), width=1)

    # Lower perspective drafting workbench
    safe_rect(draw, 0, 540, WIDTH, 578, fill=(28, 35, 52, 248))
    # Subtle perspective drafting grid lines on desk surface
    for i in range(-8, 12):
        gx_top = WIDTH * 0.5 + (i * 92.0 - cam_pan * 150.0)
        gx_bot = WIDTH * 0.5 + (gx_top - WIDTH * 0.5) * 1.18
        draw.line([(gx_top, 540), (gx_bot, 578)], fill=rgba(C_CYAN, 26), width=1)
    draw.line([(0, 540), (WIDTH, 540)], fill=rgba(C_SLATE_LIT, 190), width=2)
    draw.line([(0, 556), (WIDTH, 556)], fill=rgba(C_CYAN, 18), width=1)

    # Brushed champagne-brass front lip & recessed station console panels
    safe_rect(draw, 0, 578, WIDTH, 585, fill=(172, 142, 104, 215))
    safe_rect(draw, 0, 585, WIDTH, HEIGHT, fill=(15, 19, 31, 255))
    for k in range(4):
        bx0 = 42 + k * 308
        safe_rrect(draw, bx0, 604, bx0 + 276, 686, r=8, fill=(20, 26, 41, 255), outline=rgba(C_SLATE_LIT, 88), width=1)
        # Tiny breathing status indicator dots
        lit = 0.5 + 0.5 * math.sin(t * 2.8 + k * 1.4)
        led_c = C_MINT if (t >= 16.5) else (C_AMBER if t >= 14.5 else C_CYAN)
        safe_ellipse(draw, bx0 + 20, 622, 3.2, 3.2, fill=rgba(led_c, 110 + 130 * lit))
        safe_rrect(draw, bx0 + 34, 619, bx0 + 96, 625, r=2, fill=rgba(C_SLATE_LIT, 115))
        safe_rrect(draw, bx0 + 18, 646, bx0 + 258, 668, r=4, fill=(14, 18, 29, 255))

    # Minimal editorial top HUD strip
    if t < 4.0:
        act_lbl = "01 · ATELIER AWAKENING"
    elif t < 9.0:
        act_lbl = "02 · SKETCHING WAVEFORMS"
    elif t < 14.5:
        act_lbl = "03 · SHADERS & PARTICLES"
    else:
        act_lbl = "04 · DEPLOYMENT SEQUENCE"

    f_mono = fonts.get("mono", 12)
    f_mono_b = fonts.get("mono_bold", 12)
    dot_col = C_MINT if t >= 16.5 else (C_GOLD if t >= 14.5 else C_CORAL_LIT)
    draw_glow_dot(draw, 36, 28, 3.8, dot_col, 230)
    draw.text((52, 21), "CLAWD // ORBITAL ATELIER", font=f_mono_b, fill=rgba(C_IVORY, 220))
    draw_text_centered(draw, WIDTH * 0.5, 28, act_lbl, f_mono, rgba(C_CHAMPAGNE, 210), tracking=2.2)
    secs = int(t)
    fr = int((t - secs) * FPS) % FPS
    tc = f"BUILD 5.2-RC  |  00:{secs:02d}:{fr:02d}"
    tw = text_advance(draw, tc, f_mono)
    draw.text((WIDTH - 32 - tw, 21), tc, font=f_mono, fill=rgba(C_MUTED, 200))

    # Delicate timeline progress hairline along bottom edge
    p = clamp01(t / DURATION)
    draw.line([(36, 704), (WIDTH - 36, 704)], fill=rgba(C_SLATE_LIT, 85), width=2)
    draw.line([(36, 704), (36 + (WIDTH - 72) * p, 704)], fill=rgba(C_CORAL_LIT, 210), width=2)


# ---------------------------------------------------------------------------
# Act II: Holographic Waveform Easel
# ---------------------------------------------------------------------------


def draw_waveform_easel(
    draw: ImageDraw.ImageDraw,
    t: float,
    stylus_tip: tuple[float, float],
    fonts: FontBank,
) -> None:
    open_p = ease_out_back(clamp01((t - 2.50) / 0.65), 1.2)
    close_p = ease_in_cubic(clamp01((t - 8.25) / 0.65))
    vis = clamp01(open_p) * (1.0 - close_p)
    if vis < 0.01:
        return

    # Collapses gracefully toward center core at end of Act II
    cx = lerp(824.0, 640.0, close_p)
    cy = lerp(304.0, 310.0, close_p)
    hw = 342.0 * clamp01(open_p) * (1.0 - close_p * 0.85)
    hh = 158.0 * clamp01(open_p) * (1.0 - close_p * 0.85)
    x0, y0, x1, y1 = cx - hw, cy - hh, cx + hw, cy + hh

    # Desk hologram emitter bar & subtle upward light cone
    if close_p < 0.8:
        em_a = (1.0 - close_p) * clamp01(open_p)
        draw.polygon(
            [(560, 548), (1088, 548), (x1 - 24, y1), (x0 + 24, y1)],
            fill=rgba(C_CYAN, 20 * em_a),
        )
        safe_rrect(draw, 548, 544, 1100, 553, r=4, fill=rgba(C_SLATE_LIT, 220 * em_a))
        safe_rrect(draw, 578, 546, 1070, 550, r=2, fill=rgba(C_CYAN, 210 * em_a))

    # Translucent dark glass canvas + technical grid
    safe_rrect(draw, x0, y0, x1, y1, r=14, fill=(11, 18, 32, int(196 * vis)), outline=rgba(C_CYAN, 118 * vis), width=2)
    safe_rrect(draw, x0 + 6, y0 + 6, x1 - 6, y1 - 6, r=10, outline=rgba(C_IVORY, 24 * vis), width=1)

    if hw > 90 and hh > 55:
        for i in range(1, 10):
            gx = x0 + (x1 - x0) * (i / 10.0)
            draw.line([(gx, y0 + 38), (gx, y1 - 52)], fill=rgba(C_CYAN, 20 * vis), width=1)
        for j in range(1, 5):
            gy = y0 + 38 + (y1 - y0 - 90) * (j / 5.0)
            draw.line([(x0 + 18, gy), (x1 - 18, gy)], fill=rgba(C_CYAN, 20 * vis), width=1)

        mid_y = (y0 + 38 + y1 - 52) * 0.5
        draw.line([(x0 + 22, mid_y), (x1 - 22, mid_y)], fill=rgba(C_IVORY, 48 * vis), width=1)

        # Header metadata
        f_m = fonts.get("mono_bold", 12)
        f_s = fonts.get("mono", 11)
        draw_glow_dot(draw, x0 + 26, y0 + 21, 3.2, C_CORAL_LIT, 220 * vis)
        draw.text((x0 + 38, y0 + 14), "SIGNAL // FABLE PROSE HARMONICS", font=f_m, fill=rgba(C_IVORY, 225 * vis))
        freq_str = f"120 BPM · {int(432 + 88 * smoothstep(4.0, 8.0, t))} Hz"
        fw = text_advance(draw, freq_str, f_s)
        draw.text((x1 - 22 - fw, y0 + 15), freq_str, font=f_s, fill=rgba(C_CYAN, 195 * vis))

        # Spectrum equalizer bars along base of waveform region (Layer 3)
        eq_p = smoothstep(6.25, 7.25, t)
        if eq_p > 0.01:
            n_bars = 42
            bx_span = (x1 - x0) - 56
            base_y = y1 - 54
            for b in range(n_bars):
                u = b / float(n_bars - 1)
                env = math.sin(u * math.pi)
                amp = (0.35 + 0.65 * abs(math.sin(u * 9.5 - t * 4.4) * math.cos(u * 4.2 + t * 2.8))) * env
                bh = amp * 52.0 * eq_p * vis
                bx = x0 + 28 + u * bx_span
                bc = mix_col(C_VIOLET, C_CYAN, u)
                safe_rrect(draw, bx - 3, base_y - bh, bx + 3, base_y, r=2, fill=rgba(bc, 95 * eq_p * vis))

        # Progressive multi-layer Fourier waveforms
        layers = [
            (4.05, 5.20, C_CORAL_LIT, 4, 48.0, 2.2, 2.8, 0.0),
            (5.22, 6.32, C_CYAN,      3, 35.0, 3.6, -3.5, 1.1),
            (6.34, 7.35, C_VIOLET,    2, 24.0, 5.4, 4.6, 2.3),
        ]
        active_head = None
        active_col = C_GOLD
        n_seg = 96
        w_left, w_right = x0 + 26, x1 - 26
        lock_boost = 1.0 + 0.16 * smoothstep(7.0, 8.0, t)

        for t0, t1, col, lw, amp, k_freq, spd, ph in layers:
            prog = ease_out_cubic(clamp01((t - t0) / (t1 - t0)))
            if prog <= 0.01:
                continue
            pts = []
            max_i = max(2, int(prog * n_seg))
            for i in range(max_i + 1):
                u = i / float(n_seg)
                env = math.sin(u * math.pi) ** 0.72
                val = (
                    math.sin(u * math.tau * k_freq - t * spd + ph) * 0.68
                    + math.sin(u * math.tau * (k_freq * 1.9) + t * (spd * 0.6)) * 0.32
                ) * amp * env * lock_boost
                pts.append((lerp(w_left, w_right, u), mid_y + val))
            draw.line(pts, fill=rgba(col, 62 * vis), width=lw + 6, joint="curve")
            draw.line(pts, fill=rgba(col, 240 * vis), width=lw, joint="curve")
            draw.line(pts, fill=rgba(C_IVORY, 150 * vis), width=max(1, lw - 2), joint="curve")
            if 0.02 < prog < 0.99:
                active_head = pts[-1]
                active_col = col

        # Glowing energy tether from Clawd's stylus tip to active drawing head
        if active_head is not None and vis > 0.4:
            hx, hy = active_head
            sx, sy = stylus_tip
            mx, my = (sx + hx) * 0.5, min(sy, hy) - 26.0
            tether = [
                (
                    (1 - u) ** 2 * sx + 2 * (1 - u) * u * mx + u * u * hx,
                    (1 - u) ** 2 * sy + 2 * (1 - u) * u * my + u * u * hy,
                )
                for u in (k / 14.0 for k in range(15))
            ]
            draw.line(tether, fill=rgba(active_col, 70 * vis), width=7, joint="curve")
            draw.line(tether, fill=rgba(C_IVORY, 195 * vis), width=2, joint="curve")
            draw_glow_dot(draw, hx, hy, 6.5, active_col, 255 * vis)
            draw_spark4(draw, hx, hy, 16.0, 3.5, t * 5.0, rgba(C_IVORY, 235 * vis))

        # Harmonic resonance diamond sparkles after waves converge
        if t > 6.8:
            res = smoothstep(6.8, 7.6, t) * vis
            for n_i in range(5):
                u = 0.16 + n_i * 0.17
                px = lerp(w_left, w_right, u)
                py = mid_y + math.sin(u * math.tau * 2.2 - t * 2.8) * 34.0 * math.sin(u * math.pi)
                sr = (5.0 + 3.0 * math.sin(t * 7.0 + n_i * 1.4)) * res
                draw_spark4(draw, px, py, sr * 1.9, sr * 0.5, t * 2.0 + n_i, rgba(C_GOLD, 215 * res))

        # Bottom animated parameter pills (HARMONY / CADENCE / WONDER)
        pills = [
            ("HARMONY", 0.94, 6.95, C_CORAL_LIT),
            ("CADENCE", 0.88, 7.35, C_CYAN),
            ("WONDER",  1.00, 7.75, C_GOLD),
        ]
        pw = ((x1 - x0) - 68) / 3.0
        for idx, (lbl, target, ts, pc) in enumerate(pills):
            px0 = x0 + 22 + idx * (pw + 12)
            py0, py1 = y1 - 40, y1 - 14
            fill_p = lerp(0.28, target, ease_out_back(clamp01((t - ts) / 0.55), 1.1))
            fill_p = clamp01(fill_p)
            safe_rrect(draw, px0, py0, px0 + pw, py1, r=6, fill=(18, 27, 46, int(220 * vis)),
                       outline=rgba(pc, 95 * vis), width=1)
            safe_rrect(draw, px0 + 3, py0 + 3, px0 + 3 + (pw - 6) * fill_p, py1 - 3, r=4,
                       fill=rgba(pc, 78 * vis))
            draw.text((px0 + 10, py0 + 6), lbl, font=f_s, fill=rgba(C_IVORY, 225 * vis))
            pct = f"{int(round(fill_p * 100))}%"
            ptw = text_advance(draw, pct, f_s)
            draw.text((px0 + pw - 10 - ptw, py0 + 6), pct, font=f_s, fill=rgba(pc, 240 * vis))

    # Corner registration brackets
    bl = 14.0 * vis
    bc = rgba(C_CHAMPAGNE, 210 * vis)
    for bx, by, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        draw.line([(bx, by + dy * bl), (bx, by), (bx + dx * bl, by)], fill=bc, width=2)

    # Flying fold-in light ribbon transitioning into the center core (8.25..9.0s)
    if 0.02 < close_p < 0.98:
        for k in range(18):
            u = clamp01(close_p * 1.25 - k * 0.03)
            rx = lerp(824.0 + math.cos(k * 1.3) * 180.0, 640.0, ease_in_out_cubic(u))
            ry = lerp(304.0 + math.sin(k * 1.7) * 95.0, 310.0, ease_in_out_cubic(u))
            draw_glow_dot(draw, rx, ry, 4.2 * (1.0 - close_p * 0.5), C_CYAN if k % 2 else C_CORAL_LIT, 225)


# ---------------------------------------------------------------------------
# Act III & IV: Zero-G Shader Core, Cards & 3D Orbiting Particles
# ---------------------------------------------------------------------------


def _draw_gimbal_ring(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rot: float,
    col: tuple[int, int, int],
    alpha: float,
    width: int = 2,
) -> None:
    if alpha < 2.0 or rx < 4.0:
        return
    cr, sr = math.cos(rot), math.sin(rot)
    pts = []
    for i in range(49):
        a = (math.tau * i) / 48.0
        lx, ly = math.cos(a) * rx, math.sin(a) * ry
        pts.append((cx + lx * cr - ly * sr, cy + lx * sr + ly * cr))
    draw.line(pts, fill=rgba(col, alpha), width=max(1, int(width)), joint="curve")


def draw_core_system(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    a: Assets,
    t: float,
    fonts: FontBank,
) -> tuple[float, float]:
    enter = ease_out_cubic(clamp01((t - 8.55) / 0.65))
    if enter < 0.01:
        return (640.0, 310.0)

    pan_act4 = ease_in_out_cubic(clamp01((t - 13.80) / 0.80))
    cx = lerp(640.0, 392.0, pan_act4)
    cy = 308.0 + math.sin(t * 2.4) * 5.0 * (1.0 - smoothstep(16.8, 17.3, t))

    dock_times = (10.0, 11.0, 12.0)
    d1 = smoothstep(9.95, 10.22, t)
    d2 = smoothstep(10.95, 11.22, t)
    d3 = smoothstep(11.95, 12.22, t)
    docks = d1 + d2 + d3

    overcharge = smoothstep(14.6, 17.0, t)
    implode = ease_in_cubic(clamp01((t - 16.96) / 0.40))
    jitter = (2.8 * overcharge + 5.0 * smoothstep(16.5, 17.3, t)) * (1.0 - implode * 0.5)
    if jitter > 0.1:
        cx += math.sin(t * 73.0) * jitter
        cy += math.cos(t * 89.0) * jitter

    # Sleek zero-g brass/slate emitter pedestal on workbench
    base_y = 552.0
    draw.polygon(
        [(cx - 54, base_y - 24), (cx + 54, base_y - 24), (cx + 120 * (1.0 - implode * 0.8), cy + 16),
         (cx - 120 * (1.0 - implode * 0.8), cy + 16)],
        fill=rgba(C_CYAN if docks < 2 else C_GOLD, (20 + 18 * docks * 0.33) * enter),
    )
    safe_rrect(draw, cx - 82, base_y - 12, cx + 82, base_y + 8, r=7, fill=rgba(C_SLATE_MID, 248 * enter),
               outline=rgba(C_CHAMPAGNE, 130 * enter), width=2)
    safe_rrect(draw, cx - 58, base_y - 28, cx + 58, base_y - 10, r=6, fill=rgba(C_SLATE_DARK, 250 * enter),
               outline=rgba(C_CYAN, 150 * enter), width=1)
    safe_rrect(draw, cx - 44, base_y - 24, cx + 44, base_y - 18, r=3,
               fill=rgba(C_GOLD if overcharge > 0.3 else C_CYAN, 225 * enter))

    # Depth-sorted 3D orbiting particle swarm (back half behind orb, front half in front)
    swarm_vis = smoothstep(9.4, 12.6, t) * enter
    back_pts, front_pts = [], []
    if swarm_vis > 0.01:
        r_mult = (1.0 - 0.12 * overcharge) * (1.0 - implode * 0.94)
        spd_mult = 1.0 + 0.85 * d3 + 1.9 * overcharge + 4.0 * implode
        for base_a, spd, orad, tilt, incl, sz, col, thresh in a.core_pts:
            if thresh > clamp01((t - 9.2) / 3.4):
                continue
            ang = base_a + t * spd * spd_mult
            rr = orad * r_mult
            x3 = math.cos(ang) * rr
            z3 = math.sin(ang) * rr
            y3 = z3 * math.sin(incl + 0.25) + math.sin(ang * 2.0 + t * 2.0) * 14.0 * r_mult
            ct, st_v = math.cos(tilt), math.sin(tilt)
            px = cx + x3 * ct - y3 * st_v
            py = cy + x3 * st_v + y3 * ct
            depth = (z3 / max(1.0, orad) + 1.0) * 0.5  # 0=back, 1=front
            item = (px, py, sz * (0.62 + 0.65 * depth), col, (95 + 150 * depth) * swarm_vis)
            (front_pts if z3 >= 0 else back_pts).append(item)

    for px, py, sz, col, al in back_pts:
        safe_ellipse(draw, px, py, sz, sz, fill=rgba(col, al * 0.72))

    # Triple rotating 3D gimbal rings
    ring_scale = enter * (1.0 - implode * 0.86)
    g_spd = 1.0 + 0.9 * docks + 2.4 * overcharge
    _draw_gimbal_ring(draw, cx, cy, 138 * ring_scale, 46 * ring_scale, 0.32 + t * 0.55 * g_spd,
                      C_CHAMPAGNE, (110 + 95 * d2) * enter, 2)
    _draw_gimbal_ring(draw, cx, cy, 118 * ring_scale, 40 * ring_scale, -0.58 - t * 0.72 * g_spd,
                      C_CYAN, (130 + 95 * d1) * enter, 2)
    if d2 > 0.02:
        _draw_gimbal_ring(draw, cx, cy, 156 * ring_scale, 54 * ring_scale, 1.15 + t * 0.42 * g_spd,
                          C_CORAL_LIT, 185 * d2 * enter, 2)

    # Central Orb: wireframe early -> full live vectorized 3D shader orb on dock 1+
    orb_r = (56.0 + 11.0 * d1 + 7.0 * d2 + 6.0 * d3 + 4.5 * math.sin(t * (5.0 + 9.0 * overcharge)))
    orb_r *= enter * (1.0 - implode * 0.82)
    safe_ellipse(draw, cx, cy, orb_r * 1.48, orb_r * 1.48, fill=rgba(C_CORAL, (26 + 34 * overcharge) * enter))
    safe_ellipse(draw, cx, cy, orb_r * 1.16, orb_r * 1.16, fill=rgba(C_CYAN, (32 + 24 * d2) * enter))
    if d1 < 0.98:
        _draw_gimbal_ring(draw, cx, cy, orb_r, orb_r, 0.0, C_CYAN, 175 * enter * (1.0 - d1 * 0.6), 2)
        _draw_gimbal_ring(draw, cx, cy, orb_r, orb_r * 0.36, t * 1.1, C_CORAL_LIT, 150 * enter, 1)
        _draw_gimbal_ring(draw, cx, cy, orb_r * 0.36, orb_r, t * 0.8, C_VIOLET, 150 * enter, 1)
        draw_glow_dot(draw, cx, cy, 11.0 * enter, C_CORAL_HOT, 220 * enter)

    if d1 > 0.02:
        paste_core_orb(canvas, a, cx, cy, orb_r, t, stage=d1 * (0.62 + 0.19 * d2 + 0.19 * d3),
                       heat=clamp01(overcharge * 0.55 + implode * 0.95))
        draw = ImageDraw.Draw(canvas, "RGBA")

    # Rotating 12-ray Fable sunburst suspended inside the completed orb
    if d3 > 0.02:
        sb_r = orb_r * 0.62 * d3
        draw_sunburst(draw, cx, cy, sb_r * 0.28, sb_r, 12, t * 0.9, C_IVORY, 215 * d3,
                      thick=max(2, int(orb_r * 0.048)))

    # Electric plasma overcharge arcs during Act IV
    if overcharge > 0.15 and implode < 0.7:
        for k in range(5):
            ang = k * (math.tau / 5.0) + t * 4.3
            pts = []
            for j in range(6):
                u = j / 5.0
                rr = lerp(orb_r * 0.92, orb_r * 1.85, u)
                wob = math.sin(t * 42.0 + k * 5.0 + j * 3.1) * 0.22 * (1.0 - abs(u - 0.5) * 1.5)
                pts.append((cx + math.cos(ang + wob) * rr, cy + math.sin(ang + wob) * rr))
            draw.line(pts, fill=rgba(C_CYAN if k % 2 else C_GOLD, 190 * overcharge), width=2)

    # Implosion singularity cross-flare right before supernova (16.95..17.42s)
    if implode > 0.05:
        fl = 48.0 + implode * 420.0
        draw.line([(cx - fl, cy), (cx + fl, cy)], fill=rgba(C_IVORY, 245 * implode), width=max(2, int(4 + 7 * implode)))
        draw.line([(cx, cy - fl * 0.55), (cx, cy + fl * 0.55)], fill=rgba(C_CORAL_HOT, 225 * implode), width=max(2, int(3 + 5 * implode)))
        draw_glow_dot(draw, cx, cy, 14.0 + 18.0 * implode, C_IVORY, 255)

    # Front depth-sorted particles
    for px, py, sz, col, al in front_pts:
        draw_glow_dot(draw, px, py, sz * 0.72, col, al, hot_core=(sz > 2.8))

    # Shockwaves & spark bursts when each shader module docks
    for idx, td in enumerate(dock_times):
        dt = t - td
        if 0.0 <= dt <= 0.75:
            p = ease_out_cubic(dt / 0.75)
            al = (1.0 - p) * 240
            sc = (C_CORAL_LIT, C_CYAN, C_GOLD)[idx]
            safe_ellipse(draw, cx, cy, 55 + p * 235, 55 + p * 235, outline=rgba(sc, al), width=max(1, int(5 * (1 - p))))
            for s_i in range(24):
                sa = (math.tau * s_i) / 24.0 + idx * 0.4
                r0 = 48 + p * 175
                r1 = r0 + 22 * (1.0 - p)
                draw.line([(cx + math.cos(sa) * r0, cy + math.sin(sa) * r0),
                           (cx + math.cos(sa) * r1, cy + math.sin(sa) * r1)],
                          fill=rgba(C_IVORY if s_i % 3 == 0 else sc, al), width=2)

    # Three floating live-shader module cards flying into the core (Act III)
    cards = [
        (0, "01 · sdf_fable.glsl",  9.00, 10.00, 412.0, 206.0, C_CORAL_LIT),
        (1, "02 · irid_bloom.frag", 9.55, 11.00, 886.0, 198.0, C_CYAN),
        (2, "03 · swarm_sim.comp",  10.30, 12.00, 892.0, 326.0, C_GOLD),
    ]
    f_card = fonts.get("mono_bold", 10)
    for kind, label, t_in, t_dock, ox, oy, col in cards:
        if t < t_in or t > t_dock + 0.05:
            continue
        ent = ease_out_back(clamp01((t - t_in) / 0.45), 1.15)
        zip_p = ease_in_cubic(clamp01((t - (t_dock - 0.34)) / 0.34))
        px = lerp(ox + (ox - cx) * 0.45 * (1.0 - ent), cx, zip_p)
        py = lerp(oy + math.sin(t * 3.8 + kind * 2.0) * 7.0, cy, zip_p)
        sc = clamp(ent * (1.0 - zip_p * 0.84), 0.1, 1.15)
        al = clamp01(ent) * (1.0 - zip_p * 0.7)
        cw, ch = 152.0 * sc, 104.0 * sc
        if zip_p > 0.02:
            draw.line([(px, py), (cx, cy)], fill=rgba(col, 165 * zip_p), width=4)
            draw.line([(px, py), (cx, cy)], fill=rgba(C_IVORY, 210 * zip_p), width=1)
        x0, y0, x1, y1 = px - cw * 0.5, py - ch * 0.5, px + cw * 0.5, py + ch * 0.5
        safe_rrect(draw, x0, y0, x1, y1, r=9 * sc, fill=(13, 19, 34, int(232 * al)),
                   outline=rgba(col, 210 * al), width=2)
        pw_i, ph_i = int(round(cw - 16 * sc)), int(round(ch - 32 * sc))
        if pw_i >= 12 and ph_i >= 10:
            tex = render_shader_preview(a, kind, t).resize((pw_i, ph_i), BILINEAR)
            rm = Image.new("L", (pw_i, ph_i), 0)
            safe_rrect(ImageDraw.Draw(rm), 0, 0, pw_i, ph_i, r=max(2, 5 * sc), fill=int(240 * al))
            canvas.paste(tex, (int(round(x0 + 8 * sc)), int(round(y0 + 24 * sc))), rm)
            draw = ImageDraw.Draw(canvas, "RGBA")
        if sc > 0.62:
            draw.text((x0 + 10, y0 + 7), label, font=f_card, fill=rgba(C_IVORY, 235 * al))

    # Sleek status checklist widget on far right during Act III
    tel_a = smoothstep(8.9, 9.4, t) * (1.0 - smoothstep(13.85, 14.35, t))
    if tel_a > 0.02:
        tx0, ty0, tx1, ty1 = 984, 398, 1218, 514
        safe_rrect(draw, tx0, ty0, tx1, ty1, r=10, fill=(12, 18, 32, int(208 * tel_a)),
                   outline=rgba(C_SLATE_LIT, 145 * tel_a), width=1)
        f_tb = fonts.get("mono_bold", 11)
        f_t = fonts.get("mono", 11)
        draw.text((tx0 + 14, ty0 + 11), "FABLE 5.2 ENGINE", font=f_tb, fill=rgba(C_CHAMPAGNE, 235 * tel_a))
        items = (("sdf_fable.glsl", 10.0), ("irid_bloom.frag", 11.0), ("swarm_sim.comp", 12.0))
        for i, (nm, td) in enumerate(items):
            done = t >= td
            iy = ty0 + 32 + i * 19
            safe_ellipse(draw, tx0 + 20, iy + 6, 4.0, 4.0,
                         fill=rgba(C_MINT if done else C_SLATE_LIT, 235 * tel_a))
            draw.text((tx0 + 32, iy), nm, font=f_t, fill=rgba(C_IVORY if done else C_MUTED, 225 * tel_a))
            st_txt = "OK" if done else "..."
            draw.text((tx1 - 30, iy), st_txt, font=f_tb, fill=rgba(C_MINT if done else C_MUTED, 230 * tel_a))
        prog_v = clamp01((t - 9.0) / 4.6)
        safe_rrect(draw, tx0 + 14, ty1 - 21, tx1 - 14, ty1 - 11, r=4, fill=(22, 30, 48, int(240 * tel_a)))
        bar_c = C_MINT if prog_v >= 0.99 else C_CORAL_LIT
        safe_rrect(draw, tx0 + 14, ty1 - 21, tx0 + 14 + (tx1 - tx0 - 28) * prog_v, ty1 - 11, r=4,
                   fill=rgba(bar_c, 235 * tel_a))
        if prog_v >= 0.99:
            pulse = 0.65 + 0.35 * math.sin(t * 10.0)
            draw_text_centered(draw, cx, 118, "CORE 100%  ·  READY FOR LAUNCH", f_tb,
                               rgba(C_MINT, 240 * pulse * tel_a), tracking=2.0)

    return (cx, cy)


# ---------------------------------------------------------------------------
# Act IV: Machined Brass Launch Lever Console & Plasma Conduit
# ---------------------------------------------------------------------------


def compute_lever_state(t: float) -> tuple[float, tuple[float, float]]:
    if t < 15.20:
        p = 0.0
    elif t < 15.90:
        u = (t - 15.20) / 0.70
        p = 0.44 * ease_in_out_cubic(u) + math.sin(t * 48.0) * 0.012
    elif t < 16.30:
        p = 0.44 + math.sin(t * 58.0) * 0.014
    elif t < 16.54:
        u = (t - 16.30) / 0.24
        p = lerp(0.44, 1.0, ease_in_cubic(u))
    else:
        dt = t - 16.54
        p = 1.0 + 0.055 * math.exp(-16.0 * dt) * math.sin(dt * 36.0)
    ang = math.radians(lerp(-24.0, 54.0, p))
    piv_x, piv_y, arm_len = 844.0, 486.0, 94.0
    return (p, (piv_x + math.sin(ang) * arm_len, piv_y - math.cos(ang) * arm_len))


def draw_launch_console(
    draw: ImageDraw.ImageDraw,
    t: float,
    core_pos: tuple[float, float],
    fonts: FontBank,
) -> tuple[float, float]:
    rise = ease_out_back(clamp01((t - 14.10) / 0.55), 0.9)
    lever_p, (knob_x, knob_y) = compute_lever_state(t)
    y_shift = (1.0 - rise) * 180.0
    knob = (knob_x, knob_y + y_shift)
    if rise < 0.02:
        return knob

    piv_x, piv_y = 844.0, 486.0 + y_shift
    launched = t >= 16.50

    # Curved braided power conduit linking console to the core pedestal
    c_pts = []
    sx, sy = 774.0, 536.0 + y_shift
    ex, ey = core_pos[0] + 64.0, 544.0
    for i in range(25):
        u = i / 24.0
        px = lerp(sx, ex, u)
        py = lerp(sy, ey, u) + math.sin(u * math.pi) * 20.0
        c_pts.append((px, py))
    draw.line(c_pts, fill=rgba(C_SLATE_DARK, 245), width=12, joint="curve")
    draw.line(c_pts, fill=rgba(C_SLATE_LIT, 200), width=6, joint="curve")
    if launched:
        surge = clamp01((t - 16.50) / 0.46)
        draw.line(c_pts, fill=rgba(C_CYAN, 170), width=4, joint="curve")
        idx = min(24, int(surge * 24))
        px, py = c_pts[idx]
        draw_glow_dot(draw, px, py, 14.0, C_CYAN, 255)
        draw_glow_dot(draw, px, py, 8.0, C_GOLD, 255)
    else:
        for k in range(3):
            u = (t * 0.75 + k / 3.0) % 1.0
            px, py = c_pts[int(u * 24)]
            draw_glow_dot(draw, px, py, 4.0, C_AMBER, 165)

    # Clawd's brushed-steel step platform right beside the console
    safe_rrect(draw, 892, 522 + y_shift, 1084, 558 + y_shift, r=6,
               fill=(38, 46, 68, 250), outline=rgba(C_CHAMPAGNE, 130), width=2)

    # Floating holographic countdown banner above lever
    f_cd = fonts.get("black", 36)
    f_lbl = fonts.get("mono_bold", 11)
    if 15.05 <= t < 16.52:
        num = "3" if t < 15.55 else ("2" if t < 16.05 else "1")
        frac = (t - 15.05) % 0.50
        sc_al = 255 * clamp01(1.0 - frac * 0.55)
        draw_text_centered(draw, piv_x, 266 + y_shift, "RELEASE COUNTDOWN", f_lbl, rgba(C_AMBER, 210), tracking=2.6)
        draw_text_centered(draw, piv_x, 304 + y_shift, num, f_cd, rgba(C_GOLD, sc_al))
    elif launched:
        draw_text_centered(draw, piv_x, 286 + y_shift, "DEPLOYED!", fonts.get("bold", 26), rgba(C_MINT, 248), tracking=3.0)

    # Machined lever pivot arc & heavy chrome shaft
    safe_ellipse(draw, piv_x, piv_y, 38, 32, fill=(24, 30, 46, 250), outline=rgba(C_CHAMPAGNE, 190), width=2)
    draw.line([(piv_x, piv_y), knob], fill=(108, 118, 140, 255), width=13)
    draw.line([(piv_x - 2, piv_y - 1), (knob[0] - 2, knob[1] - 1)], fill=rgba(C_IVORY, 200), width=4)

    # Glossy coral-crimson spherical lever handle knob
    kc = C_MINT if launched else C_CRIMSON
    draw_glow_dot(draw, knob[0], knob[1], 19.0, kc, 250, hot_core=False)
    safe_ellipse(draw, knob[0], knob[1], 19.5, 19.5, fill=rgba(kc, 255), outline=rgba(C_IVORY, 120), width=2)
    safe_ellipse(draw, knob[0] - 6, knob[1] - 6, 6.2, 4.4, fill=rgba(C_IVORY, 205))

    # Console housing cabinet + yellow-black hazard stripe collar
    cx0, cy0, cx1, cy1 = 768, 480 + y_shift, 918, 558 + y_shift
    safe_rrect(draw, cx0, cy0, cx1, cy1, r=10, fill=(28, 35, 54, 255), outline=rgba(C_SLATE_LIT, 210), width=2)
    safe_rrect(draw, cx0 + 10, cy0 + 10, cx1 - 10, cy0 + 34, r=5, fill=(14, 19, 31, 255),
               outline=rgba(C_MINT if launched else C_AMBER, 175), width=1)
    st_text = "STATUS // LIVE" if launched else "DEPLOY // 5.2"
    draw_text_centered(draw, (cx0 + cx1) * 0.5, cy0 + 22, st_text, f_lbl,
                       rgba(C_MINT if launched else C_GOLD, 240))

    # Chasing LED arming bars
    for i in range(6):
        lx0 = cx0 + 14 + i * 21
        active = launched or (lever_p * 6.2 > i) or (int(t * 8) % 6 == i)
        lc = C_MINT if launched else (C_GOLD if i < 4 else C_CRIMSON)
        safe_rrect(draw, lx0, cy0 + 42, lx0 + 15, cy0 + 52, r=2, fill=rgba(lc if active else C_SLATE_MID, 235))

    # Diagonal hazard stripes at bottom bevel
    hy0, hy1 = cy1 - 16, cy1 - 2
    safe_rect(draw, cx0 + 6, hy0, cx1 - 6, hy1, fill=(20, 22, 30, 255))
    for sx_off in range(-8, 148, 20):
        px0 = max(cx0 + 6, cx0 + 6 + sx_off)
        px1 = min(cx1 - 6, cx0 + 16 + sx_off)
        if px1 > px0:
            draw.polygon([(px0, hy1), (px1, hy1), (min(cx1 - 6, px1 + 7), hy0), (min(cx1 - 6, px0 + 7), hy0)],
                         fill=rgba(C_AMBER, 215))

    # Mechanical pivot spark showers at half-pull (15.9s) and full-slam (16.5s)
    for ts_spk, count in ((15.90, 12), (16.50, 26)):
        dt = t - ts_spk
        if 0.0 <= dt <= 0.48:
            p = dt / 0.48
            for k in range(count):
                ang = -math.pi * 0.92 + (math.pi * 0.84) * (k / max(1, count - 1)) + math.sin(k * 7.1) * 0.14
                spd = 135.0 + (k % 5) * 42.0
                sx_p = piv_x + math.cos(ang) * spd * dt
                sy_p = piv_y + math.sin(ang) * spd * dt + 220.0 * dt * dt
                draw_glow_dot(draw, sx_p, sy_p, 3.0 * (1.0 - p), C_GOLD if k % 2 else C_CORAL_HOT, 245 * (1.0 - p))

    return knob


# ---------------------------------------------------------------------------
# Act V: Explosive Kinetic Reveal — "CLAUDE FABLE 5.2"
# ---------------------------------------------------------------------------


def draw_finale_reveal(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    a: Assets,
    t: float,
    fonts: FontBank,
) -> None:
    dt = t - 17.35
    cx, cy = WIDTH * 0.5, 344.0

    # Rotating volumetric light beams behind the reveal
    ray_al = clamp01(1.0 - dt * 0.10) * 0.34 + 0.12
    for i in range(16):
        ang = i * (math.tau / 16.0) + dt * 0.09
        spread = 0.055 if (i & 1) == 0 else 0.032
        r_len = 900.0
        pts = [
            (cx, cy),
            (cx + math.cos(ang - spread) * r_len, cy + math.sin(ang - spread) * r_len),
            (cx + math.cos(ang + spread) * r_len, cy + math.sin(ang + spread) * r_len),
        ]
        rc = C_CORAL_HOT if i % 3 == 0 else (C_GOLD if i % 3 == 1 else C_CYAN)
        draw.polygon(pts, fill=rgba(rc, 26.0 * ray_al))

    # Expanding chromatic supernova shockwave rings
    rings = ((0.00, C_IVORY, 9), (0.06, C_CORAL_LIT, 7), (0.13, C_GOLD, 5), (0.20, C_CYAN, 4))
    for delay, col, w0 in rings:
        rdt = dt - delay
        if 0.0 <= rdt <= 1.35:
            p = ease_out_cubic(rdt / 1.35)
            rad = 28.0 + p * 840.0
            al = (1.0 - p) ** 1.35 * 240.0
            safe_ellipse(draw, cx, cy, rad, rad * 0.94, outline=rgba(col, al), width=max(1, int(w0 * (1.0 - p))))

    # Subtle huge background 12-ray sunburst emblem spinning gracefully behind typography
    bg_sb = smoothstep(0.18, 1.15, dt)
    draw_sunburst(draw, cx, 336.0, 74.0, 265.0, 12, dt * 0.18, C_CORAL_LIT, 34.0 * bg_sb, thick=9)

    # 340 radial burst particles, velocity streaks & floating diamond shards
    drag = 1.0 - math.exp(-dt * 1.45)
    drift_t = max(0.0, dt - 0.8)
    for ang, spd, sz, col, kind, ph, spin, depth in a.burst_pts:
        dist = spd * (0.62 * drag + 0.065 * drift_t) * depth
        swirl_a = ang + drift_t * 0.055 * (1.0 if spin > 0 else -1.0)
        px = cx + math.cos(swirl_a) * dist
        py = cy + math.sin(swirl_a) * dist * 0.82
        if px < -40 or px > WIDTH + 40 or py < -40 or py > HEIGHT + 40:
            continue
        tw = 0.58 + 0.42 * math.sin(t * 4.5 + ph)
        fade = clamp01(1.15 - dist / 960.0) * tw
        al = 235.0 * fade
        if dt < 0.72 and kind == 0:
            streak = (1.0 - dt / 0.72) * spd * 0.075
            x_prev = px - math.cos(swirl_a) * streak
            y_prev = py - math.sin(swirl_a) * streak * 0.82
            draw.line([(x_prev, y_prev), (px, py)], fill=rgba(col, al), width=max(1, int(sz * 0.75)))
        elif kind == 1:
            r_d = sz * 1.45
            rot = ph + dt * spin
            pts = [
                (px + math.cos(rot + k * math.pi * 0.5) * (r_d if k % 2 == 0 else r_d * 0.58),
                 py + math.sin(rot + k * math.pi * 0.5) * (r_d if k % 2 == 0 else r_d * 0.58))
                for k in range(4)
            ]
            draw.polygon(pts, fill=rgba(col, al * 0.88))
        elif kind == 2:
            draw_spark4(draw, px, py, sz * 2.1, sz * 0.55, ph + dt * spin, rgba(col, al))
        else:
            safe_ellipse(draw, px, py, sz * 0.72, sz * 0.72, fill=rgba(col, al))

    # Jewel Fable sunburst icon + hairline wings at top of lockup
    ic_p = ease_out_back(clamp01((t - 18.05) / 0.55), 1.4)
    if ic_p > 0.01:
        iy = 144.0
        wing = 88.0 * clamp01(ic_p)
        draw.line([(cx - 34 - wing, iy), (cx - 34, iy)], fill=rgba(C_CHAMPAGNE, 130 * clamp01(ic_p)), width=1)
        draw.line([(cx + 34, iy), (cx + 34 + wing, iy)], fill=rgba(C_CHAMPAGNE, 130 * clamp01(ic_p)), width=1)
        draw_glow_dot(draw, cx, iy, 12.0 * ic_p, C_CORAL, 110 * clamp01(ic_p), hot_core=False)
        draw_sunburst(draw, cx, iy, 6.5 * ic_p, 21.0 * ic_p, 10, dt * 0.55, C_CORAL_HOT, 245 * clamp01(ic_p), thick=3)

    # Eyebrow badge pill
    eb_p = ease_out_cubic(clamp01((t - 18.70) / 0.48))
    if eb_p > 0.01:
        ey = lerp(206.0, 194.0, eb_p)
        safe_rrect(draw, cx - 150, ey - 13, cx + 150, ey + 13, r=13,
                   fill=(16, 21, 36, int(190 * eb_p)), outline=rgba(C_CHAMPAGNE, 135 * eb_p), width=1)
        draw_text_centered(draw, cx, ey, "ORBITAL RELEASE  ·  NOW LIVE",
                           fonts.get("mono_bold", 11), rgba(C_CHAMPAGNE, 238 * eb_p), tracking=2.1)

    # "C L A U D E" tracked geometric eyebrow title
    cl_p = ease_out_cubic(clamp01((t - 17.92) / 0.65))
    if cl_p > 0.01:
        cy_cl = lerp(280.0, 252.0, cl_p)
        trk = lerp(34.0, 17.0, cl_p)
        f_cl = fonts.get("med", 38)
        draw_text_centered(draw, cx, cy_cl + 3, "CLAUDE", f_cl, (6, 8, 16, int(155 * cl_p)), tracking=trk)
        draw_text_centered(draw, cx, cy_cl, "CLAUDE", f_cl, rgba(C_IVORY, 248 * cl_p), tracking=trk)

    # Hero lockup: "FABLE" + glowing coral "5.2" pill (auto-fit width for any font metrics)
    fb_p = ease_out_back(clamp01((t - 18.12) / 0.62), 1.18)
    v_p = ease_out_elastic(clamp01((t - 18.56) / 0.88))
    if fb_p > 0.01:
        f_size = 132
        f_fable = fonts.get("black", f_size)
        bx0, _, bx1, _ = draw.textbbox((0, 0), "FABLE", font=f_fable)
        fw_est = bx1 - bx0
        if fw_est > 540:
            f_size = int(f_size * 540.0 / fw_est)
            f_fable = fonts.get("black", f_size)
            bx0, _, bx1, _ = draw.textbbox((0, 0), "FABLE", font=f_fable)
            fw_est = bx1 - bx0

        pill_w, pill_h, gap = 196.0, 96.0, 26.0
        total_w = fw_est + gap + pill_w
        fable_cx = cx - total_w * 0.5 + fw_est * 0.5
        pill_cx = cx + total_w * 0.5 - pill_w * 0.5
        hero_y = lerp(396.0, 352.0, clamp(fb_p, 0.0, 1.08))
        shimmer = lerp(-0.22, 1.30, clamp01((t - 20.00) / 1.35)) if 20.0 <= t <= 21.38 else -1.0

        paste_gradient_text(
            canvas,
            fable_cx,
            hero_y,
            "FABLE",
            f_fable,
            top_col=(255, 251, 245),
            bot_col=(244, 198, 166),
            alpha=clamp01(fb_p * 1.15),
            shimmer=shimmer,
            glow_col=C_CORAL,
        )
        draw = ImageDraw.Draw(canvas, "RGBA")

        if v_p > 0.01:
            vs = max(0.05, v_p)
            pw, ph = pill_w * 0.5 * vs, pill_h * 0.5 * vs
            va = clamp01((t - 18.56) / 0.18)
            py_c = 352.0
            # Soft coral glow halo + bevelled terracotta pill
            safe_rrect(draw, pill_cx - pw - 8, py_c - ph - 8, pill_cx + pw + 8, py_c + ph + 8,
                       r=28 * vs, fill=rgba(C_CORAL, 58 * va))
            safe_rrect(draw, pill_cx - pw, py_c - ph + 6, pill_cx + pw, py_c + ph + 6,
                       r=22 * vs, fill=(8, 10, 18, int(165 * va)))
            safe_rrect(draw, pill_cx - pw, py_c - ph, pill_cx + pw, py_c + ph,
                       r=22 * vs, fill=rgba(C_CORAL, 250 * va), outline=rgba(C_CORAL_HOT, 225 * va), width=3)
            safe_rrect(draw, pill_cx - pw + 5, py_c - ph + 4, pill_cx + pw - 5, py_c - 2,
                       r=17 * vs, fill=rgba(C_CORAL_LIT, 120 * va))
            f_ver = fonts.get("black", max(12, int(round(74 * vs))))
            draw_text_centered(draw, pill_cx, py_c + 2, "5.2", f_ver, rgba(C_IVORY, 255 * va))

            # Final crisp star glint sparking off the top-right corner of "5.2" (22.82..23.45s)
            if 22.80 <= t <= 23.50:
                gu = (t - 22.80) / 0.70
                gs = math.sin(gu * math.pi) ** 1.3
                gx, gy = pill_cx + pw - 8, py_c - ph + 8
                draw_glow_dot(draw, gx, gy, 10.0 * gs, C_GOLD, 240 * gs)
                draw_spark4(draw, gx, gy, 34.0 * gs, 5.5 * gs, gu * 1.4, rgba(C_IVORY, 255 * gs))

    # Undulating live harmonic waveform divider ribbon (echoing Act II!)
    wv_p = ease_out_cubic(clamp01((t - 18.92) / 0.65))
    if wv_p > 0.01:
        span = 315.0 * wv_p
        wy = 442.0
        pts = []
        for i in range(65):
            u = i / 64.0
            x = cx - span + u * span * 2.0
            env = math.sin(u * math.pi)
            y = wy + math.sin(u * math.tau * 3.0 - t * 3.8) * 7.5 * env
            pts.append((x, y))
        for i in range(len(pts) - 1):
            c_seg = mix_col(C_CORAL_LIT, C_CYAN, i / 63.0)
            draw.line([pts[i], pts[i + 1]], fill=rgba(c_seg, 210 * wv_p), width=2)

    # Subtitle & minimal footer
    sub_p = ease_out_cubic(clamp01((t - 19.18) / 0.58))
    if sub_p > 0.01:
        sy = lerp(502.0, 484.0, sub_p)
        draw_text_centered(draw, cx, sy, "Crafted for wonder.   Engineered for depth.",
                           fonts.get("light", 24), rgba(C_IVORY, 232 * sub_p), tracking=0.8)
        draw_text_centered(draw, cx, 686.0, "ORBITAL ATELIER  //  CLAUDE FABLE 5.2",
                           fonts.get("mono", 11), rgba(C_MUTED, 145 * sub_p), tracking=2.6)

    # Joyful celebratory Clawd cameo hopping below the title lockup (19.35..24.0s)
    cw_p = ease_out_back(clamp01((t - 19.35) / 0.52), 1.35)
    if cw_p > 0.01:
        gy_c = lerp(740.0, 636.0, clamp(cw_p, 0.0, 1.08))
        # Subtle glowing floating orbital podium line
        safe_ellipse(draw, cx, 639.0, 74.0 * clamp01(cw_p), 9.0, fill=rgba(C_CORAL_LIT, 48 * clamp01(cw_p)),
                     outline=rgba(C_CHAMPAGNE, 115 * clamp01(cw_p)), width=1)
        beat_u = (t * 2.0) % 1.0
        joy_hop = abs(math.sin(beat_u * math.pi)) * 16.0 * (1.0 - smoothstep(22.4, 23.1, t))
        sx_c = 1.0 - 0.08 * math.sin(beat_u * math.pi) if joy_hop > 1.0 else 1.0
        sy_c = 1.0 / sx_c
        wink = 21.55 <= t <= 22.05
        tip = draw_clawd(
            draw,
            x=cx,
            ground_y=gy_c,
            scale=68.0,
            hop=joy_hop,
            tilt_deg=math.sin(t * 4.2) * 5.0 * (1.0 - smoothstep(22.4, 23.2, t)),
            sx=sx_c,
            sy=sy_c,
            expr="wink" if wink else "happy",
            arm_l_ang=-0.75 + math.sin(t * 9.0) * 0.42,
            arm_r_ang=-0.65 - math.sin(t * 9.0) * 0.25,
            stylus=True,
            stylus_ang=-1.05 + math.sin(t * 5.5) * 0.18,
            rim_col=C_GOLD,
            rim_side=1,
            alpha=clamp01(cw_p),
        )
        # Rising tiny golden celebration sparkles off Clawd's stylus tip
        for k in range(5):
            su = ((t - 19.4) * 1.15 + k * 0.2) % 1.0
            sp_x = tip[0] + math.sin(su * 5.0 + k * 1.9) * 18.0 + su * 10.0
            sp_y = tip[1] - su * 44.0
            sr = (1.0 - su) * 6.5 * clamp01(cw_p)
            draw_spark4(draw, sp_x, sp_y, sr, sr * 0.35, t * 3.0 + k,
                        rgba(C_GOLD if k % 2 == 0 else C_CYAN, 210 * (1.0 - su)))


# ---------------------------------------------------------------------------
# Fast Post-Processing (Bloom + Anamorphic Flare + Vignette + Camera Zoom)
# ---------------------------------------------------------------------------


def apply_post(
    canvas: Image.Image,
    a: Assets,
    frame_idx: int,
    bloom_amt: float,
    flare_amt: float,
    zoom: float,
    shake_x: float,
    shake_y: float,
    flash: float,
    fade_black: float,
) -> Image.Image:
    # Smooth camera zoom + impact shake (skipped at identity for razor-sharp pixels)
    eff_zoom = max(zoom, 1.0 + 2.3 * max(abs(shake_x) / WIDTH, abs(shake_y) / HEIGHT))
    if eff_zoom > 1.001 or abs(shake_x) > 0.2 or abs(shake_y) > 0.2:
        cw = WIDTH / eff_zoom
        ch = HEIGHT / eff_zoom
        cx = clamp(WIDTH * 0.5 + shake_x, cw * 0.5, WIDTH - cw * 0.5)
        cy = clamp(HEIGHT * 0.5 + shake_y, ch * 0.5, HEIGHT - ch * 0.5)
        canvas = canvas.crop((cx - cw * 0.5, cy - ch * 0.5, cx + cw * 0.5, cy + ch * 0.5)).resize(
            (WIDTH, HEIGHT), BILINEAR
        )

    # Low-res quadratic highlight bloom + optional anamorphic horizontal cinema streak
    small = np.asarray(canvas.resize((BLOOM_W, BLOOM_H), BILINEAR), dtype=np.float32)
    hi = np.maximum(small - 146.0, 0.0) * (1.0 / 109.0)
    hi_u8 = np.clip((hi * hi) * 255.0, 0.0, 255.0).astype(np.uint8)
    hi_img = Image.fromarray(hi_u8)
    blur = np.asarray(hi_img.filter(ImageFilter.GaussianBlur(radius=5)), dtype=np.float32) * bloom_amt

    if flare_amt > 0.02:
        streak_img = hi_img.resize((26, BLOOM_H), BILINEAR).resize((BLOOM_W, BLOOM_H), BILINEAR)
        streak = np.asarray(streak_img, dtype=np.float32) * flare_amt
        blur[..., 0] += streak[..., 0] * 1.15
        blur[..., 1] += streak[..., 1] * 0.92
        blur[..., 2] += streak[..., 2] * 1.08

    bloom_full = Image.fromarray(np.clip(blur, 0.0, 255.0).astype(np.uint8)).resize((WIDTH, HEIGHT), BILINEAR)
    canvas = ImageChops.add(canvas, bloom_full)

    # Filmic vignette + subtle monochrome anti-banding dither
    canvas = ImageChops.multiply(canvas, a.vignette)
    canvas = ImageChops.add(canvas, a.dithers[frame_idx & 3])

    if flash > 0.005:
        canvas = Image.blend(canvas, a.white_frame, clamp01(flash))
    if fade_black > 0.005:
        canvas = Image.blend(canvas, a.black_frame, clamp01(fade_black))
    return canvas


# ---------------------------------------------------------------------------
# Master Frame Composer
# ---------------------------------------------------------------------------


def _clawd_workshop_pose(t: float, lever_knob: tuple[float, float]) -> dict:
    """Computes Clawd's continuous animation state across Acts I–IV."""
    # Natural periodic blink
    blink = 0.0
    for bt in (2.15, 4.95, 7.65, 10.65, 13.15):
        if abs(t - bt) < 0.09:
            blink = 1.0 - abs(t - bt) / 0.09

    # Act I: 3 bouncy hops onto the illuminated workbench (0.70..2.10s)
    if t < 2.20:
        hop_p = clamp01((t - 0.68) / 1.40)
        x = lerp(-90.0, 316.0, ease_out_cubic(hop_p))
        h_cycle = (hop_p * 3.0) % 1.0 if hop_p < 0.999 else 0.0
        hop = math.sin(h_cycle * math.pi) * (54.0 if hop_p < 0.66 else 36.0) if 0.0 < hop_p < 0.999 else 0.0
        sq = 0.14 * math.sin(h_cycle * math.pi) if hop > 1.0 else 0.0
        return dict(x=x, ground_y=554.0, scale=112.0, hop=hop, tilt_deg=6.0 if hop > 8 else 0.0,
                    sx=1.0 - sq, sy=1.0 + sq, look_x=0.6, look_y=-0.35 if t > 1.8 else 0.0,
                    expr="happy" if hop > 22 else "neutral", blink=blink, walk_phase=t * 14.0 if hop_p < 0.99 else 0.0,
                    arm_l_ang=-0.35, arm_r_ang=-0.45, stylus=False, rim_col=C_CYAN, rim_side=1)

    # Act I -> II: Raises stylus, taps easel awake at 2.5s, sketches waveforms (2.2..9.0s)
    if t < 8.95:
        tap = math.exp(-((t - 2.50) / 0.14) ** 2)
        sketching = 4.00 <= t <= 7.45
        celebrate = 8.10 <= t < 8.95
        x = lerp(316.0, 336.0, smoothstep(2.5, 4.0, t))
        x = lerp(x, 250.0, ease_in_out_cubic(clamp01((t - 8.45) / 0.50)))
        beat = abs(math.sin(t * math.pi * 2.0))
        hop = (beat * 26.0 if celebrate else (beat * 7.0 if sketching else tap * 14.0))
        st_ang = -0.35 + math.sin(t * 5.8) * 0.42 if sketching else (-0.10 + tap * 0.55 if t < 3.0 else -0.85)
        arm_r = -0.25 + math.sin(t * 5.8) * 0.28 if sketching else (-0.65 if celebrate else -0.20)
        expr = "happy" if celebrate else ("focused" if sketching else "neutral")
        return dict(x=x, ground_y=554.0, scale=112.0, hop=hop,
                    tilt_deg=math.sin(t * 4.5) * 4.5 if sketching else (-5.0 * tap),
                    sx=1.0 - hop * 0.003, sy=1.0 + hop * 0.003,
                    look_x=0.85, look_y=-0.45 + (math.sin(t * 5.8) * 0.25 if sketching else 0.0),
                    expr=expr, blink=blink, walk_phase=t * 14.0 if t > 8.45 else 0.0,
                    arm_l_ang=-0.65 if celebrate else 0.20, arm_r_ang=arm_r,
                    stylus=True, stylus_ang=st_ang, rim_col=C_CYAN, rim_side=1)

    # Act III: Conducting floating shader modules into the central core (8.95..14.15s)
    if t < 14.15:
        cond = 9.0 <= t <= 12.25
        ready = t >= 13.55
        hop = abs(math.sin(t * math.pi * 2.0)) * (18.0 if ready else 8.0)
        for td in (10.0, 11.0, 12.0):
            if 0.0 <= t - td < 0.35:
                hop = max(hop, math.sin((t - td) / 0.35 * math.pi) * 28.0)
        return dict(x=248.0, ground_y=554.0, scale=108.0, hop=hop,
                    tilt_deg=math.sin(t * 3.8) * 5.5 if cond else 0.0,
                    sx=1.0 - hop * 0.003, sy=1.0 + hop * 0.003,
                    look_x=0.88, look_y=-0.52,
                    expr="happy" if ready else ("awe" if t > 12.05 else "focused"),
                    blink=blink, arm_l_ang=-0.75 + math.sin(t * 5.2) * 0.38,
                    arm_r_ang=-0.75 + math.cos(t * 5.2) * 0.38,
                    stylus=True, stylus_ang=-0.65 + math.cos(t * 5.2) * 0.32,
                    rim_col=C_GOLD if t > 11.0 else C_CORAL_LIT, rim_side=1)

    # Act IV: Hops across to launch console, grips & yanks lever down! (14.15..17.42s)
    lever_p, _ = compute_lever_state(t)
    if t < 15.05:
        u = ease_in_out_cubic(clamp01((t - 14.15) / 0.85))
        x = lerp(248.0, 898.0, u)
        gy = lerp(554.0, 524.0, smoothstep(0.65, 1.0, u))
        h_c = (u * 3.0) % 1.0
        hop = math.sin(h_c * math.pi) * 48.0 * (1.0 - smoothstep(0.92, 1.0, u))
        return dict(x=x, ground_y=gy, scale=lerp(108.0, 114.0, u), hop=hop,
                    tilt_deg=8.0 * math.sin(u * math.pi), look_x=-0.5 if u > 0.75 else 0.8,
                    look_y=-0.25, expr="focused", blink=0.0, walk_phase=t * 16.0,
                    arm_l_ang=-0.4, arm_r_ang=-0.4, stylus=False, rim_col=C_AMBER, rim_side=-1)

    straining = 15.20 <= t < 16.52
    deployed = t >= 16.52
    x = lerp(898.0, 1002.0, clamp(lever_p, 0.0, 1.05))
    tilt = lerp(-12.0, 19.0, clamp(lever_p, 0.0, 1.08))
    if straining:
        x += math.sin(t * 62.0) * 1.8
        tilt += math.cos(t * 54.0) * 1.6
    recoil = max(0.0, math.sin(clamp01((t - 16.52) / 0.28) * math.pi) * 10.0) if deployed else 0.0
    sweat = ((t - 15.30) * 1.5) % 1.0 if straining else 0.0
    return dict(
        x=x + (10.0 * smoothstep(16.95, 17.35, t)),
        ground_y=524.0,
        scale=114.0,
        hop=recoil,
        tilt_deg=tilt + (7.0 * smoothstep(16.95, 17.35, t)),
        sx=1.06 if straining else 1.0,
        sy=0.94 if straining else 1.0,
        look_x=-0.92,
        look_y=-0.38 if deployed else -0.10,
        expr="awe" if deployed else ("strain" if straining else "focused"),
        blink=0.0,
        grip_target=lever_knob if t < 16.98 else None,
        arm_l_ang=-1.05,
        arm_r_ang=-0.85,
        rim_col=C_IVORY if t > 17.0 else (C_MINT if deployed else C_GOLD),
        rim_side=-1,
        sweat=sweat,
    )


def render_frame(frame_idx: int, a: Assets, fonts: FontBank) -> Image.Image:
    t = frame_idx / float(FPS)
    in_workshop = t < 17.42

    # Smooth continuous horizontal camera drift across workshop acts
    cam_pan = (
        lerp(-0.35, 0.22, ease_in_out_cubic(clamp01((t - 2.0) / 2.2)))
        + lerp(0.0, -0.22, ease_in_out_cubic(clamp01((t - 8.3) / 1.0)))
        + lerp(0.0, 0.30, ease_in_out_cubic(clamp01((t - 13.8) / 0.9)))
    )

    canvas = render_background(a, t, cam_pan)
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw_stars_and_motes(draw, a, t, cam_pan, in_workshop)

    zoom = 1.0
    shake_x = 0.0
    shake_y = 0.0
    bloom_amt = 0.42
    flare_amt = 0.06
    flash = 0.0

    if in_workshop:
        draw_orbital_station(draw, t, cam_pan, fonts)
        core_pos = draw_core_system(canvas, draw, a, t, fonts)
        draw = ImageDraw.Draw(canvas, "RGBA")

        _, knob_raw = compute_lever_state(t)
        if t >= 14.08:
            lever_knob = draw_launch_console(draw, t, core_pos, fonts)
        else:
            lever_knob = knob_raw

        # Draw Clawd, then waveform easel with live stylus tether
        pose = _clawd_workshop_pose(t, lever_knob)
        if 2.45 < t < 9.05:
            # Draw easel behind tether / beside Clawd; compute tip accurately first
            tip = draw_clawd(draw, **pose)
            draw_waveform_easel(draw, t, tip, fonts)
        else:
            draw_clawd(draw, **pose)

        # Subtle micro-shake & flare accents on shader docks and lever slam
        for td in (10.0, 11.0, 12.0):
            if 0.0 <= t - td < 0.35:
                mag = 5.5 * math.exp(-10.0 * (t - td))
                shake_x += math.sin(t * 95.0) * mag
                shake_y += math.cos(t * 112.0) * mag
                flare_amt = max(flare_amt, 0.38 * (1.0 - (t - td) / 0.35))
        if t >= 14.5:
            zoom = lerp(1.0, 1.095, ease_in_out_cubic(clamp01((t - 14.5) / 2.6)))
            if 15.2 <= t < 16.5:
                rum = 1.8 * smoothstep(15.2, 16.4, t)
                shake_x += math.sin(t * 78.0) * rum
                shake_y += math.cos(t * 91.0) * rum
            if 16.50 <= t < 16.95:
                mag = 10.5 * math.exp(-9.0 * (t - 16.50))
                shake_x += math.sin(t * 104.0) * mag
                shake_y += math.cos(t * 87.0) * mag
                flare_amt = max(flare_amt, 0.48 * math.exp(-6.0 * (t - 16.50)))
        if t >= 17.00:
            imp = smoothstep(17.00, 17.41, t)
            bloom_amt = lerp(0.45, 0.88, imp)
            flare_amt = lerp(0.18, 0.78, imp)
            flash = smoothstep(17.24, 17.42, t) * 0.96
    else:
        dt = t - 17.35
        draw_finale_reveal(canvas, draw, a, t, fonts)
        if dt < 0.95:
            mag = 16.0 * math.exp(-5.4 * dt)
            shake_x = math.sin(t * 88.0) * mag
            shake_y = math.cos(t * 102.0) * mag * 0.75
            zoom = 1.0 + 0.055 * math.exp(-4.2 * dt)
        flash = 0.96 * math.exp(-6.5 * max(0.0, t - 17.42))
        bloom_amt = 0.48 + 0.38 * math.exp(-2.8 * dt)
        flare_amt = 0.14 + 0.56 * math.exp(-3.2 * dt)

    fade_black = (1.0 - smoothstep(0.0, 0.62, t)) + smoothstep(23.22, 24.0, t)
    return apply_post(canvas, a, frame_idx, bloom_amt, flare_amt, zoom, shake_x, shake_y, flash, fade_black)


# ---------------------------------------------------------------------------
# Entry Point: Synthesize Audio & Pipe Raw RGB24 Frames to FFmpeg
# ---------------------------------------------------------------------------


def find_ffmpeg() -> str:
    if Path(FFMPEG_DEFAULT).is_file():
        return FFMPEG_DEFAULT
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(f"ffmpeg not found at {FFMPEG_DEFAULT} or on PATH")


def main() -> int:
    t_start = time.perf_counter()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = find_ffmpeg()

    print(f"[init] Building procedural assets & fonts ({WIDTH}x{HEIGHT} @ {FPS}fps, {TOTAL_FRAMES} frames)...", flush=True)
    assets = Assets()
    fonts = FontBank()

    with tempfile.TemporaryDirectory(prefix="clawd_fable_") as tmp_dir:
        wav_path = Path(tmp_dir) / "soundtrack.wav"
        t_aud = time.perf_counter()
        synthesize_audio(wav_path)
        print(f"[audio] Synthesized {DURATION:.1f}s stereo 48kHz soundtrack in {time.perf_counter() - t_aud:.2f}s", flush=True)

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
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-shortest",
            str(out_path),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stderr is not None
        try:
            for idx in range(TOTAL_FRAMES):
                frame = render_frame(idx, assets, fonts)
                if frame.mode != "RGB":
                    frame = frame.convert("RGB")
                proc.stdin.write(frame.tobytes())
                if (idx + 1) % 60 == 0 or idx == TOTAL_FRAMES - 1:
                    elapsed = time.perf_counter() - t_start
                    fps_eff = (idx + 1) / max(1e-6, elapsed)
                    print(f"[render] frame {idx + 1:3d}/{TOTAL_FRAMES} ({(idx + 1) / FPS:4.1f}s) | {fps_eff:5.1f} fps", flush=True)
        except BrokenPipeError:
            err = proc.stderr.read().decode("utf-8", errors="replace")
            print(f"[error] ffmpeg pipe closed early:\n{err}", file=sys.stderr)
            return 1
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

        err_msg = proc.stderr.read().decode("utf-8", errors="replace").strip()
        ret = proc.wait()
        if ret != 0:
            print(f"[error] ffmpeg exited with code {ret}:\n{err_msg}", file=sys.stderr)
            return ret

    total_s = time.perf_counter() - t_start
    size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[done] Saved {out_path} ({size_mb:.2f} MB) in {total_s:.2f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
