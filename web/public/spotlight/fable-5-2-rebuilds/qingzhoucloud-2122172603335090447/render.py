#!/usr/bin/env python3
"""《昆仑》 (KUNLUN) — 60-second Chinese Xianxia ink-wash concept short film.

Renders 1280x720 @ 24 fps (1440 frames) procedural ink-wash visuals + stereo
pentatonic guzheng & bamboo-flute score directly via Pillow, NumPy, and ffmpeg
raw RGB24 pipe (zero PNG temp files) to `output.mp4` beside this script.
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

# ---------------------------------------------------------------------------
# Global video / audio constants
# ---------------------------------------------------------------------------
W, H = 1280, 720
FPS = 24
DUR = 60.0
N_FRAMES = int(round(DUR * FPS))  # 1440 frames
SR = 44100
BAR = 52  # Cinema letterbox bar height (top & bottom)
GLOW_W, GLOW_H = 320, 180
HALF_W, HALF_H = 640, 360

ACT_BOUNDS = (0.0, 9.5, 19.5, 30.5, 41.5, 50.0, 60.0)
XF_HALF = 0.55  # 1.1s smooth cross-dissolve between acts

RESAMPLE_BILINEAR = (
    Image.Resampling.BILINEAR if hasattr(Image, "Resampling") else Image.BILINEAR
)
RESAMPLE_BICUBIC = (
    Image.Resampling.BICUBIC if hasattr(Image, "Resampling") else Image.BICUBIC
)

VERIFIED_CJK_FONTS = (
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
)


# ---------------------------------------------------------------------------
# Math & array helpers
# ---------------------------------------------------------------------------
def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def ss(a: float, b: float, x: float) -> float:
    if abs(b - a) < 1e-8:
        return 1.0 if x >= b else 0.0
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ss_np(a: float, b: float, x: np.ndarray) -> np.ndarray:
    denom = np.float32(max(1e-6, b - a))
    t = np.clip((x.astype(np.float32) - np.float32(a)) / denom, 0.0, 1.0)
    return t * t * (np.float32(3.0) - np.float32(2.0) * t)


def rgb3(r: float, g: float, b: float) -> np.ndarray:
    return np.array([[[r, g, b]]], dtype=np.float32)


def mix_rgb(c0: np.ndarray, c1: np.ndarray, t: float) -> np.ndarray:
    k = np.float32(clamp(t))
    return c0 * (np.float32(1.0) - k) + c1 * k


def smooth_1d(arr: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return arr.astype(np.float32, copy=False)
    k = np.arange(-radius, radius + 1, dtype=np.float32)
    w = np.maximum(0.0, 1.0 - np.abs(k) / np.float32(radius + 1))
    w /= w.sum()
    padded = np.pad(arr.astype(np.float32), radius, mode="edge")
    return np.convolve(padded, w, mode="valid").astype(np.float32)


def periodic_fbm_2d(
    h: int,
    w: int,
    freqs: list[tuple[int, int]],
    weights: list[float],
    rng: np.random.Generator,
) -> np.ndarray:
    """Bit-exact horizontally/vertically periodic quintic-interpolated fBm."""
    out = np.zeros((h, w), dtype=np.float32)
    u_base = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)
    v_base = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)
    for (fy, fx), wt in zip(freqs, weights):
        fy = max(2, int(fy))
        fx = max(2, int(fx))
        g = rng.random((fy, fx)).astype(np.float32)
        x = u_base * np.float32(fx)
        y = v_base * np.float32(fy)
        xf = np.floor(x)
        yf = np.floor(y)
        x0 = xf.astype(np.int32) % fx
        y0 = yf.astype(np.int32) % fy
        x1 = (x0 + 1) % fx
        y1 = (y0 + 1) % fy
        tx = x - xf
        ty = y - yf
        sx = tx * tx * tx * (tx * (tx * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
        sy = ty * ty * ty * (ty * (ty * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
        g00 = g[y0[:, None], x0[None, :]]
        g10 = g[y0[:, None], x1[None, :]]
        g01 = g[y1[:, None], x0[None, :]]
        g11 = g[y1[:, None], x1[None, :]]
        top = g00 + (g10 - g00) * sx[None, :]
        bot = g01 + (g11 - g01) * sx[None, :]
        out += (top + (bot - top) * sy[:, None]) * np.float32(wt)
    mn = float(out.min())
    mx = float(out.max())
    if mx - mn > 1e-6:
        out = (out - np.float32(mn)) / np.float32(mx - mn)
    return out


def upsample_f32(arr: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    im = Image.fromarray(arr.astype(np.float32)).resize((out_w, out_h), RESAMPLE_BILINEAR)
    return np.asarray(im, dtype=np.float32)


def ridged_1d(
    n: int,
    octaves: list[tuple[int, float, float]],
    rng: np.random.Generator,
) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    u = np.linspace(0.0, 1.0, n, endpoint=True, dtype=np.float32)
    amp_sum = 0.0
    for freq, amp, power in octaves:
        freq = max(2, int(freq))
        g = rng.uniform(-1.0, 1.0, size=freq).astype(np.float32)
        x = u * np.float32(freq - 1)
        xf = np.floor(x)
        x0 = np.clip(xf.astype(np.int32), 0, freq - 1)
        x1 = np.clip(x0 + 1, 0, freq - 1)
        t = x - xf
        s = t * t * t * (t * (t * np.float32(6.0) - np.float32(15.0)) + np.float32(10.0))
        val = g[x0] + (g[x1] - g[x0]) * s
        ridge = np.power(np.clip(np.float32(1.0) - np.abs(val), 0.0, 1.0), np.float32(power))
        out += ridge * np.float32(amp)
        amp_sum += amp
    if amp_sum > 1e-6:
        out /= np.float32(amp_sum)
    return out


def build_skyline(
    sw: int,
    peaks: list[tuple[float, float, float, float]],
    noise_amp: float,
    seed: int,
    base_floor: float = 0.06,
    serration: float = 1.0,
) -> np.ndarray:
    """Compose jagged Himalayan/Kunlun skyline from intentional spires + ridge fBm."""
    rng = np.random.default_rng(seed)
    x = np.linspace(0.0, 1.0, sw, dtype=np.float32)
    env = np.full(sw, base_floor, dtype=np.float32)
    for cx, height, hw, sharp in peaks:
        d = np.abs(x - np.float32(cx)) / np.float32(max(1e-4, hw))
        spire = np.power(np.clip(np.float32(1.0) - d, 0.0, 1.0), np.float32(sharp))
        # Subtle asymmetric crag shoulder
        shoulder = np.exp(-((x - np.float32(cx + hw * 0.16)) / np.float32(hw * 0.52)) ** 2)
        profile = np.maximum(spire, shoulder * np.float32(0.62)) * np.float32(height)
        env = np.maximum(env, profile)
    r_macro = ridged_1d(
        sw,
        [(9, 0.45, 1.45), (21, 0.32, 1.6), (48, 0.16 * serration, 1.7), (112, 0.07 * serration, 1.5)],
        rng,
    )
    r_fine = ridged_1d(sw, [(190, 0.65, 1.4), (360, 0.35, 1.3)], rng)
    out = env * (np.float32(0.76) + np.float32(0.36) * r_macro) + r_macro * np.float32(noise_amp)
    out += (r_fine - np.float32(0.5)) * np.float32(0.036 * serration) * (np.float32(0.4) + env)
    return np.clip(out, 0.0, 1.05).astype(np.float32)


def make_sky_grad(stops: list[tuple[float, tuple[float, float, float]]]) -> np.ndarray:
    """Return vertical sky gradient of shape (H, 1, 3) float32 in [0, 255]."""
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)
    out = np.zeros((H, 3), dtype=np.float32)
    pts = [p for p, _ in stops]
    for ch in range(3):
        vals = [c[ch] for _, c in stops]
        out[:, ch] = np.interp(y, pts, vals).astype(np.float32)
    return out[:, None, :]


# ---------------------------------------------------------------------------
# Verified macOS CJK font loader
# ---------------------------------------------------------------------------
class FontBook:
    def __init__(self) -> None:
        hira = Path(VERIFIED_CJK_FONTS[0])
        heit = Path(VERIFIED_CJK_FONTS[1])
        if hira.exists():
            self.reg_path, self.reg_idx = str(hira), 0
        elif heit.exists():
            self.reg_path, self.reg_idx = str(heit), 0
        else:
            raise FileNotFoundError(
                f"Neither verified macOS CJK font found: {VERIFIED_CJK_FONTS}"
            )

        self.bold_path, self.bold_idx = self.reg_path, self.reg_idx
        found_w6 = False
        if hira.exists():
            for idx in range(6):
                try:
                    f = ImageFont.truetype(str(hira), 32, index=idx)
                    style = str(f.getname()[1]).upper()
                    if "W6" in style or "W7" in style or "W8" in style or "BOLD" in style:
                        self.bold_path, self.bold_idx = str(hira), idx
                        found_w6 = True
                        break
                except Exception:
                    break
        if not found_w6 and heit.exists():
            self.bold_path, self.bold_idx = str(heit), 0
        self._cache: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (int(size), bool(bold))
        if key not in self._cache:
            path, idx = (
                (self.bold_path, self.bold_idx) if bold else (self.reg_path, self.reg_idx)
            )
            try:
                self._cache[key] = ImageFont.truetype(path, key[0], index=idx)
            except Exception:
                self._cache[key] = ImageFont.truetype(path, key[0], index=0)
        return self._cache[key]


# ---------------------------------------------------------------------------
# Sprite & compositing primitives
# ---------------------------------------------------------------------------
def rgba_to_sprite(im: Image.Image) -> dict:
    arr = np.asarray(im.convert("RGBA"), dtype=np.float32)
    a = (arr[:, :, 3] * np.float32(1.0 / 255.0))[:, :, None]
    return {
        "pm": arr[:, :, :3] * a,
        "inv_a": np.float32(1.0) - a,
        "w": int(arr.shape[1]),
        "h": int(arr.shape[0]),
    }


def blit_sprite(
    buf: np.ndarray,
    sp: dict,
    x: float,
    y: float,
    alpha: float = 1.0,
) -> None:
    if alpha <= 1e-4:
        return
    ix = int(round(x))
    iy = int(round(y))
    sw, sh = sp["w"], sp["h"]
    dx0 = max(0, ix)
    dx1 = min(W, ix + sw)
    dy0 = max(0, iy)
    dy1 = min(H, iy + sh)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sx0, sx1 = dx0 - ix, dx1 - ix
    sy0, sy1 = dy0 - iy, dy1 - iy
    sub = buf[dy0:dy1, dx0:dx1]
    if alpha >= 0.999:
        sub *= sp["inv_a"][sy0:sy1, sx0:sx1]
        sub += sp["pm"][sy0:sy1, sx0:sx1]
    else:
        k = np.float32(alpha)
        sub *= (np.float32(1.0) - k) + sp["inv_a"][sy0:sy1, sx0:sx1] * k
        sub += sp["pm"][sy0:sy1, sx0:sx1] * k


def blit_add(
    buf: np.ndarray,
    rgb_arr: np.ndarray,
    x: float,
    y: float,
    gain: float = 1.0,
) -> None:
    if gain <= 1e-4:
        return
    ix = int(round(x))
    iy = int(round(y))
    sh, sw = rgb_arr.shape[:2]
    dx0 = max(0, ix)
    dx1 = min(W, ix + sw)
    dy0 = max(0, iy)
    dy1 = min(H, iy + sh)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sx0, sx1 = dx0 - ix, dx1 - ix
    sy0, sy1 = dy0 - iy, dy1 - iy
    buf[dy0:dy1, dx0:dx1] += rgb_arr[sy0:sy1, sx0:sx1] * np.float32(gain)


def blit_title_wipe(
    buf: np.ndarray,
    layer: dict,
    x: float,
    y: float,
    alpha: float,
    wipe: float,
) -> None:
    """Blit pre-baked title/caption with organic wet-ink Xuan-paper reveal."""
    if alpha <= 1e-4 or wipe <= 1e-4:
        return
    ix, iy = int(round(x)), int(round(y))
    sw, sh = layer["w"], layer["h"]
    dx0 = max(0, ix)
    dx1 = min(W, ix + sw)
    dy0 = max(0, iy)
    dy1 = min(H, iy + sh)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sx0, sx1 = dx0 - ix, dx1 - ix
    sy0, sy1 = dy0 - iy, dy1 - iy
    sub = buf[dy0:dy1, dx0:dx1]
    if wipe >= 0.995:
        k = np.float32(alpha)
        sub *= (np.float32(1.0) - k) + layer["inv_a"][sy0:sy1, sx0:sx1] * k
        sub += layer["pm"][sy0:sy1, sx0:sx1] * k
    else:
        wn = layer["wipe_map"][sy0:sy1, sx0:sx1]
        thresh = np.float32(wipe * 1.28)
        m = np.clip((thresh - wn) * np.float32(3.6), 0.0, 1.0) * np.float32(alpha)
        m3 = m[:, :, None]
        sub *= (np.float32(1.0) - m3) + layer["inv_a"][sy0:sy1, sx0:sx1] * m3
        sub += layer["pm"][sy0:sy1, sx0:sx1] * m3


def blit_strip(
    buf: np.ndarray,
    strip: dict,
    ox: float,
    dy: float = 0.0,
    rim_col: np.ndarray | None = None,
    rim_gain: float = 0.0,
    alpha_mul: float = 1.0,
    subpixel: bool = True,
) -> None:
    if alpha_mul <= 1e-4:
        return
    sw = strip["sw"]
    sh = strip["sh"]
    ox_c = clamp(float(ox), 0.0, float(max(0, sw - W - 2)))
    ix = int(ox_c)
    fx = ox_c - ix
    y0 = strip["y0"] + int(round(dy))
    dy0 = max(0, y0)
    dy1 = min(H, y0 + sh)
    if dy1 <= dy0:
        return
    sy0 = dy0 - y0
    sy1 = dy1 - y0
    sub = buf[dy0:dy1]
    if subpixel and fx > 0.015 and ix + W < sw:
        f1 = np.float32(fx)
        f0 = np.float32(1.0 - fx)
        ia = strip["inv_a"][sy0:sy1, ix:ix + W] * f0 + strip["inv_a"][sy0:sy1, ix + 1:ix + W + 1] * f1
        pm = strip["pm"][sy0:sy1, ix:ix + W] * f0 + strip["pm"][sy0:sy1, ix + 1:ix + W + 1] * f1
    else:
        ia = strip["inv_a"][sy0:sy1, ix:ix + W]
        pm = strip["pm"][sy0:sy1, ix:ix + W]
    if alpha_mul >= 0.999:
        sub *= ia
        sub += pm
    else:
        k = np.float32(alpha_mul)
        sub *= (np.float32(1.0) - k) + ia * k
        sub += pm * k
    if rim_col is not None and rim_gain > 1e-4 and strip["rim"] is not None:
        r = strip["rim"][sy0:sy1, ix:ix + W]
        sub += r * (rim_col * np.float32(rim_gain * alpha_mul))


def blit_cloud(
    buf: np.ndarray,
    tile: dict,
    ox: float,
    y0: float,
    col_dark: np.ndarray,
    col_light: np.ndarray,
    opacity: float,
) -> None:
    if opacity <= 1e-4:
        return
    ix = int(math.floor(ox)) % W
    iy = int(round(y0))
    ch = tile["ch"]
    dy0 = max(0, iy)
    dy1 = min(H, iy + ch)
    if dy1 <= dy0:
        return
    sy0 = dy0 - iy
    sy1 = dy1 - iy
    a = tile["alpha"][sy0:sy1, ix:ix + W] * np.float32(opacity)
    lum = tile["lum"][sy0:sy1, ix:ix + W]
    col = col_dark + lum * (col_light - col_dark)
    sub = buf[dy0:dy1]
    sub *= np.float32(1.0) - a
    sub += col * a


def add_hdr_glow(buf: np.ndarray, glow: np.ndarray, blur_r: float = 5.0, scale: float = 2.2) -> None:
    """Blur 1/4-res float32 HDR glow buffer and additively blend to full frame."""
    u8 = np.clip(glow * np.float32(1.0 / scale), 0.0, 255.0).astype(np.uint8)
    im = Image.fromarray(u8)
    if blur_r > 0.2:
        im = im.filter(ImageFilter.GaussianBlur(radius=blur_r))
    up = np.asarray(im.resize((W, H), RESAMPLE_BILINEAR), dtype=np.float32)
    buf += up * np.float32(scale)


def add_radial_glow(
    glow: np.ndarray,
    gx_grid: np.ndarray,
    gy_grid: np.ndarray,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    col: np.ndarray,
    strength: float,
    power: float = 1.6,
) -> None:
    d2 = ((gx_grid - np.float32(cx)) / np.float32(max(1.0, rx))) ** 2 + (
        (gy_grid - np.float32(cy)) / np.float32(max(1.0, ry))
    ) ** 2
    g = np.exp(-np.power(np.maximum(d2, np.float32(0.0)), np.float32(power * 0.5)))
    glow += g[:, :, None] * (col * np.float32(strength))


# ---------------------------------------------------------------------------
# Pre-baked ink-wash mountain strips & cloud sea tiles
# ---------------------------------------------------------------------------
def make_mountain_strip(
    sw: int,
    base_y: float,
    peak_y: float,
    skyline_norm: np.ndarray,
    col_shadow: tuple[float, float, float],
    col_mid: tuple[float, float, float],
    col_lit: tuple[float, float, float],
    col_snow: tuple[float, float, float],
    col_mist: tuple[float, float, float],
    seed: int,
    light_mode: str = "left",
    snow_amt: float = 0.58,
    snow_line: float = 0.56,
    mist_frac: float = 0.42,
    mist_alpha_fade: float = 0.84,
    bottom_y: int = H,
    stroke_amt: float = 0.44,
    ink_edge: float = 0.34,
    make_rim: bool = False,
) -> dict:
    rng = np.random.default_rng(seed)
    skyline = (np.float32(base_y) - skyline_norm * np.float32(base_y - peak_y)).astype(np.float32)
    y0 = max(0, int(math.floor(float(skyline.min()))) - 6)
    y1 = min(H, int(bottom_y))
    sh = max(4, y1 - y0)

    # Half-resolution noise upsampled for rich organic sumi-e grain & fast startup
    nh, nw = max(8, sh // 2), max(16, sw // 2)
    ridge_low = periodic_fbm_2d(
        nh, nw, [(4, 10), (9, 22), (18, 46), (36, 92)], [0.46, 0.28, 0.16, 0.10], rng
    )
    ridge_n = upsample_f32(ridge_low, sh, sw)

    # Diagonal axe-cut sumi-e rock brushstrokes (斧劈皴)
    ch_n, cw_n = max(8, sh // 3), max(16, sw // 2)
    cun_raw = periodic_fbm_2d(ch_n, cw_n, [(6, 26), (14, 62), (28, 120)], [0.45, 0.35, 0.20], rng)
    cun_up = upsample_f32(cun_raw, sh, sw)
    yy_i = np.arange(sh, dtype=np.int32)[:, None]
    xx_i = np.arange(sw, dtype=np.int32)[None, :]
    shear = int(1) if light_mode != "right" else int(-1)
    cun_tex = cun_up[yy_i, (xx_i + shear * (yy_i * 3 // 5)) % sw]

    yy = np.arange(y0, y1, dtype=np.float32)[:, None]
    depth = yy - skyline[None, :]
    edge_a = np.clip((depth + np.float32(1.4)) * np.float32(0.36), 0.0, 1.0)
    span_h = max(20.0, float(base_y - peak_y))
    rel_h = np.clip((np.float32(base_y) - yy) / np.float32(span_h), 0.0, 1.2)

    dx = np.gradient(skyline).astype(np.float32)
    face_slope = smooth_1d(dx, 14) * np.float32(0.72) + smooth_1d(dx, 4) * np.float32(0.55)
    gx = np.gradient(ridge_n, axis=1).astype(np.float32)

    if light_mode == "left":
        ldir = np.full(sw, -1.0, dtype=np.float32)
    elif light_mode == "right":
        ldir = np.full(sw, 1.0, dtype=np.float32)
    else:
        # Illuminated from central chasm / central sunrise notch
        cx = np.float32(sw * 0.5)
        ldir = np.tanh((np.arange(sw, dtype=np.float32) - cx) / np.float32(sw * 0.08))

    slope_val = (
        face_slope[None, :] * ldir[None, :] * np.float32(1.05)
        + gx * ldir[None, :] * np.float32(18.0)
        + (ridge_n - np.float32(0.46)) * np.float32(0.85)
    )
    lit = ss_np(-0.95, 1.05, slope_val)

    # Dark ink crevice ribs descending steeply down flanks
    ribs = np.abs(ridge_n - np.float32(0.5)) * np.float32(2.0)
    lit = np.clip(lit * (np.float32(0.76) + np.float32(0.36) * ribs), 0.0, 1.0)

    c_sh = rgb3(*col_shadow)
    c_md = rgb3(*col_mid)
    c_lt = rgb3(*col_lit)
    c_sn = rgb3(*col_snow)
    c_ms = rgb3(*col_mist)

    t_low = np.clip(lit * np.float32(2.0), 0.0, 1.0)[:, :, None]
    t_hi = np.clip((lit - np.float32(0.5)) * np.float32(2.0), 0.0, 1.0)[:, :, None]
    rock = np.where(lit[:, :, None] < np.float32(0.5), c_sh + (c_md - c_sh) * t_low, c_md + (c_lt - c_md) * t_hi)

    # Apply axe-cut ink brush texture
    brush_mod = np.float32(1.0) - np.float32(stroke_amt) * (np.float32(0.52) - cun_tex) * (
        np.float32(1.15) - lit * np.float32(0.45)
    )
    rock *= brush_mod[:, :, None]

    # Subtle sumi-e dark ink contour along shadowed crest edge
    contour = (
        np.exp(-((depth - np.float32(1.4)) / np.float32(2.5)) ** 2)
        * (np.float32(1.0) - lit * np.float32(0.68))
        * np.float32(ink_edge)
    )
    rock *= (np.float32(1.0) - contour)[:, :, None]

    # Wind-swept snow accumulation clinging to upper ridges & lit chutes
    snow_mask = np.zeros((sh, sw), dtype=np.float32)
    if snow_amt > 1e-3:
        crest_snow = np.exp(-np.maximum(depth, np.float32(0.0)) / (np.float32(18.0) + np.float32(82.0) * lit))
        alt_ok = ss_np(1.0 - snow_line - 0.25, 1.0 - snow_line + 0.30, rel_h + (ridge_n - np.float32(0.5)) * np.float32(0.28))
        chute = ss_np(0.44, 0.78, lit * np.float32(0.72) + ridge_n * np.float32(0.45) - cun_tex * np.float32(0.18))
        snow_mask = np.clip(
            (crest_snow * np.float32(0.92) + chute * alt_ok * np.float32(0.82)) * np.float32(snow_amt),
            0.0,
            0.96,
        )
        snow_mask *= ss_np(-0.08, 0.22, rel_h + np.float32(0.18))
        # Subtle bluish-cool tint in shadowed snow vs crisp highlight
        snow_col = c_sn * (np.float32(0.84) + np.float32(0.16) * lit)[:, :, None]
        rock = rock * (np.float32(1.0) - snow_mask)[:, :, None] + snow_col * snow_mask[:, :, None]

    # Atmospheric mist rising organically into valleys (云锁山腰)
    mist_span = max(24.0, float(sh) * mist_frac)
    mist_start = float(y1) - mist_span
    m_raw = (yy - np.float32(mist_start)) / np.float32(mist_span) + (ridge_n - np.float32(0.5)) * np.float32(0.32)
    mist_m = ss_np(0.0, 1.0, m_raw)
    rock = rock * (np.float32(1.0) - mist_m * np.float32(0.86))[:, :, None] + c_ms * (mist_m * np.float32(0.86))[:, :, None]

    alpha = edge_a * (np.float32(1.0) - np.power(mist_m, np.float32(1.65)) * np.float32(mist_alpha_fade))
    alpha = np.clip(alpha, 0.0, 1.0)
    a3 = alpha[:, :, None]

    rim = None
    if make_rim:
        edge_glow = np.exp(-np.maximum(depth, np.float32(0.0)) / np.float32(12.0))
        r_val = (
            alpha
            * np.clip(snow_mask * np.float32(0.95) + edge_glow * np.float32(0.75), 0.0, 1.0)
            * np.clip(lit * np.float32(1.15) + np.float32(0.22), 0.0, 1.0)
            * (np.float32(1.0) - mist_m * np.float32(0.85))
        )
        rim = r_val[:, :, None].astype(np.float32)

    return {
        "y0": y0,
        "sh": sh,
        "sw": sw,
        "pm": (rock * a3).astype(np.float32),
        "inv_a": (np.float32(1.0) - a3).astype(np.float32),
        "rim": rim,
        "skyline": skyline,
    }


def make_cloud_tile(
    ch: int,
    seed: int,
    density: float = 0.85,
    billow: float = 0.34,
    fade_bottom: float = 0.55,
    wispy: bool = False,
) -> dict:
    """Create horizontally seamless tileable cloud strip doubled to width 2*W."""
    rng = np.random.default_rng(seed)
    freqs = [(3, 5), (6, 11), (12, 22), (24, 44)] if not wispy else [(4, 4), (8, 9), (16, 18), (30, 38)]
    wts = [0.46, 0.28, 0.16, 0.10]
    n_lo = periodic_fbm_2d(max(12, ch // 2), W // 2, freqs, wts, rng)
    n = upsample_f32(n_lo, ch, W)

    u = np.linspace(0.0, 2.0 * math.pi, W, endpoint=False, dtype=np.float32)
    wave = (
        np.float32(0.5)
        + np.float32(0.26) * np.sin(u * np.float32(2.0) + np.float32(seed))
        + np.float32(0.16) * np.sin(u * np.float32(5.0) - np.float32(seed * 0.7))
        + np.float32(0.08) * np.cos(u * np.float32(9.0) + np.float32(seed * 1.3))
    )
    yv = np.linspace(0.0, 1.0, ch, dtype=np.float32)[:, None]
    top_edge = np.float32(0.08) + wave[None, :] * np.float32(billow) - (n - np.float32(0.5)) * np.float32(0.36)
    top_a = ss_np(0.0, 0.32 if not wispy else 0.42, yv - top_edge)
    if fade_bottom > 0.01:
        bot_a = np.float32(1.0) - ss_np(1.0 - fade_bottom, 1.0, yv) * np.float32(0.92 if wispy else 0.78)
    else:
        bot_a = np.ones_like(yv)

    body = ss_np(0.20 if not wispy else 0.34, 0.80, n)
    alpha = np.clip(top_a * bot_a * (np.float32(0.42) + np.float32(0.75) * body) * np.float32(density), 0.0, 1.0)

    # Vertical billow top-lighting highlight
    gy = np.gradient(n, axis=0).astype(np.float32)
    top_lit = np.float32(1.0) - ss_np(0.0, 0.72, yv - top_edge * np.float32(0.75))
    lum = np.clip(top_lit * np.float32(0.68) + n * np.float32(0.45) + gy * np.float32(9.5), 0.0, 1.0)

    a2 = np.concatenate([alpha, alpha], axis=1)[:, :, None].astype(np.float32)
    l2 = np.concatenate([lum, lum], axis=1)[:, :, None].astype(np.float32)
    return {"ch": ch, "alpha": a2, "lum": l2}


def make_paper_vignette(seed: int = 77) -> np.ndarray:
    """Pre-bake subtle fibrous Xuan-paper tooth + soft radial ink vignette."""
    rng = np.random.default_rng(seed)
    coarse = upsample_f32(
        periodic_fbm_2d(H // 4, W // 4, [(4, 6), (10, 16), (22, 36)], [0.5, 0.3, 0.2], rng),
        H,
        W,
    )
    fibers = upsample_f32(
        periodic_fbm_2d(H // 2, W // 6, [(48, 8), (96, 16)], [0.6, 0.4], rng),
        H,
        W,
    )
    micro = rng.uniform(-0.018, 0.018, size=(H, W)).astype(np.float32)
    paper = np.float32(0.965) + (coarse - np.float32(0.5)) * np.float32(0.065) + (fibers - np.float32(0.5)) * np.float32(0.045) + micro

    yy = np.linspace(-1.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, W, dtype=np.float32)[None, :]
    r2 = xx * xx * np.float32(0.82) + yy * yy * np.float32(1.12)
    vig = np.float32(1.0) - np.clip(r2 - np.float32(0.28), 0.0, 1.6) * np.float32(0.18)
    return np.clip(paper * vig, 0.68, 1.06)[:, :, None].astype(np.float32)


# ---------------------------------------------------------------------------
# Pre-baked hero sprites: Jade Monoliths, Lone Pavilion, Cranes, Titles, Seal
# ---------------------------------------------------------------------------
def make_monolith_sprite(w: int, h: int, seed: int, has_gate: bool = False) -> dict:
    """Create faceted floating obsidian-and-jade monolith + pulsing rune glow layer."""
    rng = np.random.default_rng(seed)
    cx = w * 0.5
    top_y = h * (0.14 if has_gate else 0.06)
    mid_y = h * 0.44
    bot_y = h * 0.90
    hw_top = w * 0.27
    hw_mid = w * 0.34

    # Outer faceted stele-crag silhouette
    pts = [
        (cx - hw_top * 0.72, top_y + h * 0.02),
        (cx - hw_top * 0.22, top_y - h * 0.015),
        (cx + hw_top * 0.30, top_y - h * 0.01),
        (cx + hw_top * 0.76, top_y + h * 0.025),
        (cx + hw_mid * 0.98, top_y + h * 0.14),
        (cx + hw_mid * 0.88, mid_y),
        (cx + hw_mid * 0.64, mid_y + h * 0.18),
        (cx + hw_mid * 0.34, bot_y - h * 0.14),
        (cx + hw_mid * 0.20, bot_y - h * 0.04),
        (cx + hw_mid * 0.04, bot_y + h * 0.04),
        (cx - hw_mid * 0.09, bot_y - h * 0.06),
        (cx - hw_mid * 0.24, bot_y - h * 0.01),
        (cx - hw_mid * 0.36, bot_y - h * 0.16),
        (cx - hw_mid * 0.68, mid_y + h * 0.15),
        (cx - hw_mid * 0.94, mid_y - h * 0.03),
        (cx - hw_mid * 0.98, top_y + h * 0.16),
    ]
    pts = [(float(x + rng.uniform(-3.0, 3.0)), float(y + rng.uniform(-2.5, 2.5))) for x, y in pts]

    mask_im = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask_im)
    md.polygon(pts, fill=255)
    # Jagged side spur crags
    spur_l = [
        (cx - hw_mid * 0.88, top_y + h * 0.18),
        (cx - hw_mid * 1.15, top_y + h * 0.26),
        (cx - hw_mid * 0.96, mid_y + h * 0.12),
        (cx - hw_mid * 0.72, mid_y + h * 0.04),
    ]
    spur_r = [
        (cx + hw_mid * 0.86, top_y + h * 0.22),
        (cx + hw_mid * 1.12, top_y + h * 0.31),
        (cx + hw_mid * 0.88, mid_y + h * 0.14),
        (cx + hw_mid * 0.68, mid_y + h * 0.02),
    ]
    md.polygon(spur_l, fill=235)
    md.polygon(spur_r, fill=235)

    # Optional miniature ancient stone archway (石阙) + tiny ink pine atop hero monolith
    if has_gate:
        gy = top_y + h * 0.01
        pw_g = max(2.0, w * 0.018)
        for dx in (-w * 0.09, -w * 0.035, w * 0.035, w * 0.09):
            x0, x1 = cx + dx - pw_g, cx + dx + pw_g
            md.rectangle([x0, gy - h * 0.075, x1, gy + 4], fill=255)
        # Sweeping arch roof beam
        md.polygon(
            [
                (cx - w * 0.15, gy - h * 0.078),
                (cx, gy - h * 0.105),
                (cx + w * 0.15, gy - h * 0.078),
                (cx + w * 0.12, gy - h * 0.062),
                (cx - w * 0.12, gy - h * 0.062),
            ],
            fill=255,
        )
        md.rectangle([cx - w * 0.11, gy - h * 0.048, cx + w * 0.11, gy - h * 0.038], fill=240)
        # Tiny lone pine silhouette on left crown
        px_p = cx - w * 0.18
        md.line([(px_p, gy + 3), (px_p - 4, gy - h * 0.045)], fill=245, width=max(2, int(w * 0.012)))
        for ox_p, oy_p, rx_p, ry_p in [(-8, -h * 0.048, 12, 4), (-2, -h * 0.06, 9, 3.5), (3, -h * 0.038, 8, 3)]:
            md.ellipse([px_p + ox_p - rx_p, gy + oy_p - ry_p, px_p + ox_p + rx_p, gy + oy_p + ry_p], fill=240)

    mask_im = mask_im.filter(ImageFilter.GaussianBlur(radius=0.7))
    alpha = np.asarray(mask_im, dtype=np.float32) * np.float32(1.0 / 255.0)

    # Shaded obsidian-ink & translucent celadon-jade rock surface
    tex = periodic_fbm_2d(h, w, [(5, 4), (12, 8), (28, 18), (56, 34)], [0.46, 0.28, 0.16, 0.10], rng)
    xx = (np.arange(w, dtype=np.float32)[None, :] - np.float32(cx)) / np.float32(max(1.0, hw_mid))
    yy = (np.arange(h, dtype=np.float32)[:, None] - np.float32(top_y)) / np.float32(max(1.0, bot_y - top_y))

    # Three distinct geometric facets: lit left-center, glowing jade core, dark right flank
    facet = np.where(
        xx < np.float32(-0.34),
        np.float32(0.45) + (xx + np.float32(1.0)) * np.float32(0.35),
        np.where(xx < np.float32(0.32), np.float32(0.86) - np.abs(xx) * np.float32(0.4), np.float32(0.28)),
    )
    jade_core = (
        np.exp(-((xx / np.float32(0.48)) ** 2))
        * ss_np(0.08, 0.30, yy)
        * (np.float32(1.0) - ss_np(0.58, 0.94, yy))
        * (np.float32(0.65) + np.float32(0.55) * tex)
    )
    jade_core = np.clip(jade_core, 0.0, 1.0)

    c_obs = rgb3(18, 30, 36)
    c_mid = rgb3(38, 68, 72)
    c_jade = rgb3(82, 196, 168)
    c_snow = rgb3(212, 236, 234)
    c_rim = rgb3(135, 240, 212)

    shade = np.clip(facet * (np.float32(0.68) + np.float32(0.58) * tex), 0.0, 1.0)
    col = c_obs + (c_mid - c_obs) * shade[:, :, None]
    col = col * (np.float32(1.0) - jade_core * np.float32(0.76))[:, :, None] + c_jade * (jade_core * np.float32(0.76))[:, :, None]

    # Snow dusting near crown ledge
    snow = np.exp(-((yy - np.float32(0.02)) / np.float32(0.055)) ** 2) * ss_np(0.25, 0.72, tex + np.float32(0.25))
    snow *= (yy >= np.float32(-0.02)).astype(np.float32) * np.float32(0.85)
    col = col * (np.float32(1.0) - snow)[:, :, None] + c_snow * snow[:, :, None]

    # Subtle glowing jade edge rim
    rim_l = np.exp(-((xx + np.float32(0.34)) / np.float32(0.07)) ** 2) * np.float32(0.28)
    rim_r = np.exp(-((xx - np.float32(0.32)) / np.float32(0.06)) ** 2) * np.float32(0.22)
    col += c_rim * ((rim_l + rim_r) * ss_np(0.04, 0.20, yy) * (np.float32(1.0) - ss_np(0.65, 0.95, yy)))[:, :, None]

    # Subtle dark horizontal fissure cracks
    cracks = ss_np(0.86, 0.96, np.abs(np.sin(yy * np.float32(19.0) + tex * np.float32(5.5))))
    col *= (np.float32(1.0) - cracks * np.float32(0.34))[:, :, None]

    # Glowing ancient geometric seal-script rune column (separate additive glow layer!)
    rune_im = Image.new("L", (w, h), 0)
    rd = ImageDraw.Draw(rune_im)
    rw = max(6.0, w * 0.085)
    y_start = top_y + h * 0.14
    y_end = mid_y + h * 0.24
    n_glyphs = 6 if h >= 320 else 4
    step = (y_end - y_start) / n_glyphs
    lw = max(1, int(round(w / 86.0)))
    # Vertical framing hairlines
    rd.line([(cx - rw * 1.35, y_start - 4), (cx - rw * 1.35, y_end + 4)], fill=125, width=max(1, lw - 1))
    rd.line([(cx + rw * 1.35, y_start - 4), (cx + rw * 1.35, y_end + 4)], fill=125, width=max(1, lw - 1))
    for gi in range(n_glyphs):
        gy0 = y_start + gi * step + 4
        gy1 = gy0 + step - 10
        gm = 0.5 * (gy0 + gy1)
        # Symmetrical Zhuanshu-inspired geometric seal motif
        rd.rectangle([cx - rw * 0.85, gy0, cx + rw * 0.85, gy1], outline=215, width=lw)
        rd.line([(cx, gy0 - 2), (cx, gy1 + 2)], fill=245, width=lw)
        if (gi + seed) % 3 == 0:
            rd.line([(cx - rw * 0.85, gm), (cx + rw * 0.85, gm)], fill=240, width=lw)
            rd.rectangle([cx - rw * 0.42, gy0 + (gy1 - gy0) * 0.26, cx + rw * 0.42, gy1 - (gy1 - gy0) * 0.26], outline=255, width=lw)
        elif (gi + seed) % 3 == 1:
            rd.polygon([(cx, gy0 + 2), (cx + rw * 0.68, gm), (cx, gy1 - 2), (cx - rw * 0.68, gm)], outline=255, width=lw)
        else:
            rd.line([(cx - rw * 0.9, gy0 + (gy1 - gy0) * 0.33), (cx + rw * 0.9, gy0 + (gy1 - gy0) * 0.33)], fill=235, width=lw)
            rd.line([(cx - rw * 0.55, gy1 - (gy1 - gy0) * 0.3), (cx + rw * 0.55, gy1 - (gy1 - gy0) * 0.3)], fill=235, width=lw)
            rd.line([(cx - rw * 0.55, gy0 + 2), (cx - rw * 0.55, gy1 - (gy1 - gy0) * 0.3)], fill=220, width=lw)
            rd.line([(cx + rw * 0.55, gy0 + 2), (cx + rw * 0.55, gy1 - (gy1 - gy0) * 0.3)], fill=220, width=lw)

    # Diagonal energy vein hairline cracks radiating out
    for side in (-1.0, 1.0):
        vy = top_y + h * (0.28 + rng.uniform(0.0, 0.14))
        rd.line(
            [(cx + side * rw * 1.35, vy), (cx + side * hw_mid * 0.72, vy + h * 0.06), (cx + side * hw_mid * 0.52, vy + h * 0.17)],
            fill=170,
            width=max(1, lw - 1),
        )

    rune_core = np.asarray(rune_im, dtype=np.float32) * np.float32(1.0 / 255.0) * alpha
    rune_soft = np.asarray(rune_im.filter(ImageFilter.GaussianBlur(radius=4.5)), dtype=np.float32) * np.float32(1.0 / 255.0)
    rune_wide = np.asarray(rune_im.filter(ImageFilter.GaussianBlur(radius=12.0)), dtype=np.float32) * np.float32(1.0 / 255.0)
    rune_rgb = (
        rune_core[:, :, None] * rgb3(220, 255, 248)
        + rune_soft[:, :, None] * rgb3(85, 245, 205) * np.float32(0.85)
        + rune_wide[:, :, None] * rgb3(45, 190, 160) * np.float32(0.45)
    ).astype(np.float32)

    # Silvery vertical mist-waterfall threads clinging near monolith flanks
    wf = np.zeros((h, w), dtype=np.float32)
    for fx_off, wy0, w_len in [(-0.48, 0.18, 0.72), (0.50, 0.24, 0.64)]:
        wx = cx + hw_mid * fx_off
        band = np.exp(-((np.arange(w, dtype=np.float32)[None, :] - np.float32(wx)) / np.float32(max(1.5, w * 0.014))) ** 2)
        vy = ss_np(wy0, wy0 + 0.08, yy) * (np.float32(1.0) - ss_np(wy0 + w_len * 0.55, wy0 + w_len, yy))
        wf = np.maximum(wf, band * vy * (np.float32(0.55) + np.float32(0.45) * tex))
    alpha_full = np.clip(np.maximum(alpha, wf * np.float32(0.52)), 0.0, 1.0)
    col = col * (np.float32(1.0) - wf * np.float32(0.55))[:, :, None] + rgb3(196, 238, 236) * (wf * np.float32(0.55))[:, :, None]

    a3 = alpha_full[:, :, None]
    return {
        "pm": (col * a3).astype(np.float32),
        "inv_a": (np.float32(1.0) - a3).astype(np.float32),
        "rune_rgb": rune_rgb,
        "w": w,
        "h": h,
    }


def make_pavilion_cliff() -> dict:
    """Create detailed Song-style cliffside two-tier pavilion, pines & lone swordsman."""
    pw, ph = 680, 520
    im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink_dark = (14, 17, 25, 255)
    ink_mid = (24, 29, 41, 255)
    ink_soft = (34, 41, 56, 255)
    snow_c = (196, 206, 224, 215)

    # Helper for sweeping concave upturned Chinese eave curve (quadratic Bezier)
    def qbez(p0, p1, p2, n=20):
        out = []
        for i in range(n + 1):
            t = i / n
            mt = 1.0 - t
            out.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                        mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
        return out

    # --- Jagged overhanging cliff promontory (anchored firmly at right & bottom) ---
    cliff_pts = [
        (118, 266), (144, 257), (205, 260), (262, 258), (300, 261),
        (510, 259), (568, 248), (628, 236), (680, 226), (680, 520),
        (206, 520), (222, 468), (252, 428), (196, 386), (170, 354),
        (202, 326), (154, 296), (124, 280),
    ]
    d.polygon(cliff_pts, fill=ink_dark)
    # Secondary faceted rock plane highlights for axe-cut ink depth
    d.polygon([(144, 257), (262, 258), (224, 304), (156, 286)], fill=ink_mid)
    d.polygon([(284, 264), (495, 264), (446, 355), (258, 336)], fill=ink_mid)
    d.polygon([(475, 264), (680, 226), (680, 378), (432, 350)], fill=ink_soft)
    # Faint snow rim along upper cliff terrace
    d.line([(122, 264), (146, 257), (206, 260), (275, 258)], fill=(185, 196, 216, 175), width=3)
    d.line([(505, 259), (568, 248), (628, 236), (680, 226)], fill=(180, 192, 212, 160), width=3)

    # --- Right background gnarled cliff pine ---
    d.line([(558, 252), (576, 202), (602, 152), (620, 118)], fill=ink_dark, width=10)
    d.line([(578, 196), (528, 178), (488, 184)], fill=ink_dark, width=6)
    d.line([(598, 158), (545, 134), (508, 138)], fill=ink_dark, width=5)
    d.line([(606, 146), (656, 128), (680, 132)], fill=ink_dark, width=5)
    for px, py, rx, ry in [
        (492, 180, 34, 9), (534, 172, 38, 10), (512, 134, 34, 9),
        (558, 126, 42, 11), (618, 112, 48, 12), (656, 126, 36, 10), (594, 98, 34, 9),
    ]:
        d.ellipse([px - rx, py - ry, px + rx, py + ry], fill=ink_dark)
        d.arc([px - rx + 4, py - ry, px + rx - 4, py + ry], 195, 345, fill=snow_c, width=2)

    # --- Two-tier octagonal Chinese pavilion (重檐孤亭) ---
    cx, ty = 392, 262
    # Stepped stone terrace & podium
    d.rectangle([288, ty - 14, 496, ty + 4], fill=ink_dark)
    d.rectangle([276, ty - 5, 508, ty + 6], fill=ink_mid)
    # 4 slender vertical columns (hollow background between them!)
    for px in (316, 360, 424, 468):
        d.rectangle([px - 3, 184, px + 3, ty - 14], fill=ink_dark)
    # Decorative lintel & bracket beam under lower eave
    d.rectangle([308, 184, 476, 193], fill=ink_dark)
    for bx in range(314, 474, 14):
        d.rectangle([bx - 2, 192, bx + 2, 198], fill=ink_dark)
    # Waist balustrade railings (left & right bays, center open)
    for x0, x1 in ((316, 360), (424, 468)):
        d.line([(x0, 226), (x1, 226)], fill=ink_dark, width=3)
        d.line([(x0, 239), (x1, 239)], fill=ink_dark, width=2)
        for rx_b in range(x0 + 8, x1, 9):
            d.line([(rx_b, 226), (rx_b, ty - 14)], fill=ink_dark, width=2)

    # Lower sweeping concave upturned roof (飞檐)
    l_top = qbez((238, 170), (288, 184), (328, 146), 22)
    r_top = qbez((456, 146), (496, 184), (546, 170), 22)
    r_bot = qbez((546, 170), (506, 196), (464, 187), 16)
    l_bot = qbez((320, 187), (278, 196), (238, 170), 16)
    d.polygon(l_top + [(328, 146), (456, 146)] + r_top + r_bot + l_bot, fill=ink_dark)
    # Upturned eave horn finials
    d.polygon([(238, 170), (229, 158), (247, 171)], fill=ink_dark)
    d.polygon([(546, 170), (555, 158), (537, 171)], fill=ink_dark)
    # Snow resting cleanly along upper curved roof ridge
    d.line(l_top, fill=snow_c, width=3)
    d.line(r_top, fill=(176, 186, 206, 175), width=2)

    # Upper octagonal lantern story
    for px in (342, 374, 410, 442):
        d.rectangle([px - 2.5, 120, px + 2.5, 148], fill=ink_dark)
    d.rectangle([336, 120, 448, 127], fill=ink_dark)
    d.line([(338, 140), (446, 140)], fill=ink_dark, width=2)

    # Upper steep sweeping concave roof
    ul_top = qbez((280, 112), (334, 119), (392, 66), 24)
    ur_top = qbez((392, 66), (450, 119), (504, 112), 24)
    ur_bot = qbez((504, 112), (464, 130), (434, 123), 14)
    ul_bot = qbez((350, 123), (320, 130), (280, 112), 14)
    d.polygon(ul_top + ur_top + ur_bot + ul_bot, fill=ink_dark)
    d.polygon([(280, 112), (272, 102), (288, 113)], fill=ink_dark)
    d.polygon([(504, 112), (512, 102), (496, 113)], fill=ink_dark)
    d.line(ul_top, fill=snow_c, width=3)
    d.line(ur_top, fill=(176, 186, 206, 175), width=2)
    # Ornate apex finial (宝顶)
    d.line([(cx, 40), (cx, 68)], fill=ink_dark, width=3)
    d.ellipse([cx - 5, 56, cx + 5, 65], fill=ink_dark)
    d.ellipse([cx - 3.5, 48, cx + 3.5, 55], fill=ink_dark)

    # --- Hero overhanging gnarled cliff pine (迎客松) reaching leftward ---
    d.line([(260, 264), (242, 232), (218, 210), (168, 198), (112, 196), (56, 210)], fill=ink_dark, width=9)
    d.line([(218, 210), (190, 176), (144, 158), (94, 158)], fill=ink_dark, width=5)
    d.line([(244, 234), (212, 236), (174, 242)], fill=ink_dark, width=4)
    d.line([(134, 197), (96, 224), (62, 232)], fill=ink_dark, width=3)
    for px, py, rx, ry in [
        (56, 206, 36, 8), (104, 192, 42, 10), (156, 190, 38, 9),
        (94, 154, 34, 8), (142, 150, 40, 10), (186, 164, 34, 8),
        (68, 228, 28, 7), (214, 198, 28, 8),
    ]:
        d.ellipse([px - rx, py - ry, px + rx, py + ry], fill=ink_dark)
        d.arc([px - rx + 4, py - ry, px + rx - 4, py + ry], 195, 340, fill=snow_c, width=2)

    # --- Lone robed swordsman silhouette gazing out across Kunlun (foot at 176, 261) ---
    sx, sy = 176, 261
    # Flowing dark ink robe & wide sleeves
    d.polygon(
        [
            (sx - 12, sy), (sx - 8, sy - 24), (sx - 11, sy - 38),
            (sx - 5, sy - 46), (sx + 6, sy - 46), (sx + 10, sy - 34),
            (sx + 9, sy - 18), (sx + 14, sy),
        ],
        fill=(11, 14, 21, 255),
    )
    # Head & high traditional topknot (发髻)
    d.ellipse([sx - 4.5, sy - 57, sx + 4.5, sy - 47], fill=(11, 14, 21, 255))
    d.ellipse([sx - 2, sy - 62, sx + 3.5, sy - 56], fill=(11, 14, 21, 255))
    # Diagonal sheathed sword behind back
    d.line([(sx + 12, sy - 52), (sx - 15, sy - 16)], fill=(18, 22, 32, 255), width=2)
    d.line([(sx + 9, sy - 50), (sx + 15, sy - 45)], fill=(110, 215, 200, 220), width=2)

    # Subtle rock ink texture modulated inside cliff body
    rng = np.random.default_rng(505)
    sp = rgba_to_sprite(im)
    tex = upsample_f32(periodic_fbm_2d(ph // 2, pw // 2, [(6, 8), (16, 20)], [0.6, 0.4], rng), ph, pw)
    cliff_region = (np.arange(ph, dtype=np.float32)[:, None] > np.float32(258.0)).astype(np.float32)
    sp["pm"] *= (np.float32(1.0) + cliff_region * (tex - np.float32(0.5)) * np.float32(0.45))[:, :, None]

    # Pre-baked warm lantern rim-light mask on eave undersides & inner pillars
    rim_im = Image.new("L", (pw, ph), 0)
    rd = ImageDraw.Draw(rim_im)
    # Warm glow under outer left eave + central pavilion bay
    rd.ellipse([236, 168, 328, 240], fill=135)
    rd.ellipse([348, 178, 438, 256], fill=165)
    rd.ellipse([362, 120, 424, 148], fill=90)
    rim_a = np.asarray(rim_im.filter(ImageFilter.GaussianBlur(radius=14.0)), dtype=np.float32) * np.float32(1.0 / 255.0)
    solid = np.float32(1.0) - sp["inv_a"][:, :, 0]
    sp["warm_rim"] = (rim_a * solid)[:, :, None] * rgb3(255, 138, 52) * np.float32(0.55)
    return sp


def make_crane_frames(n_frames: int = 16) -> list[dict]:
    """Pre-bake tiny graceful ink-and-white soaring crane wing-flap cycle."""
    frames = []
    cw, ch = 44, 28
    for i in range(n_frames):
        ph = 2.0 * math.pi * i / n_frames
        flap = math.sin(ph) * 8.2
        flap2 = math.sin(ph - 0.55) * 6.5
        im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        cy = 14.0 - math.sin(ph) * 1.4
        body_col = (232, 238, 244, 225)
        tip_col = (24, 30, 40, 220)
        # Outstretched neck & trailing legs (flying rightward)
        d.line([(10, cy + 0.8), (22, cy), (34, cy - 1.2)], fill=body_col, width=2)
        d.line([(34, cy - 1.2), (38, cy - 0.8)], fill=tip_col, width=1)
        # Back wing
        d.polygon([(19, cy), (14, cy - flap2 * 0.85), (25, cy - 0.5)], fill=(198, 208, 218, 185))
        # Front sweeping wing + ink tip
        wx, wy = 16.0 - abs(flap) * 0.15, cy - flap
        d.polygon([(18, cy), (wx, wy), (26, cy + 0.4)], fill=body_col)
        d.line([(wx, wy), (wx - 3.5, wy - flap * 0.22)], fill=tip_col, width=2)
        frames.append(rgba_to_sprite(im))
    return frames


def make_seal_sprite(fonts: FontBook, size: int = 50) -> dict:
    """Traditional weathered cinnabar intaglio seal stamp (朱印: 昆仑)."""
    w, h = size, int(round(size * 1.38))
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    red = (176, 38, 32, 242)
    ivory = (246, 236, 222, 245)
    d.rounded_rectangle([2, 2, w - 3, h - 3], radius=5, fill=red)
    d.rounded_rectangle([5, 5, w - 6, h - 6], radius=3, outline=ivory, width=1)
    f = fonts.get(int(round(size * 0.50)), bold=True)
    for ch, cy in (("昆", h * 0.30), ("仑", h * 0.72)):
        bb = d.textbbox((0, 0), ch, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text((w * 0.5 - tw * 0.5 - bb[0], cy - th * 0.5 - bb[1]), ch, font=f, fill=ivory)

    # Subtle weathered carved-stone tooth
    rng = np.random.default_rng(909)
    arr = np.asarray(im, dtype=np.float32)
    grain = periodic_fbm_2d(h, w, [(10, 8), (22, 18)], [0.55, 0.45], rng)
    erode = ss_np(0.14, 0.42, grain)
    arr[:, :, 3] *= np.float32(0.84) + np.float32(0.16) * erode
    speck = (rng.random((h, w)) > 0.05).astype(np.float32)
    arr[:, :, 3] *= np.float32(0.45) + np.float32(0.55) * speck
    a = (arr[:, :, 3] * np.float32(1.0 / 255.0))[:, :, None]
    return {"pm": arr[:, :, :3] * a, "inv_a": np.float32(1.0) - a, "w": w, "h": h}


def make_hero_title_layer(
    fonts: FontBook,
    color: tuple[int, int, int],
    shadow: tuple[int, int, int],
    sub_color: tuple[int, int, int],
    wash_color: tuple[int, int, int],
    size: int = 128,
    tracking: int = 58,
    seed: int = 11,
) -> dict:
    """Pre-bake grand spaced hero title '昆  仑' + 'K U N L U N' + subtle ink wash."""
    f_main = fonts.get(size, bold=True)
    f_sub = fonts.get(18, bold=False)
    pad_x, pad_y = 120, 68
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    boxes = [td.textbbox((0, 0), ch, font=f_main) for ch in ("昆", "仑")]
    ws = [b[2] - b[0] for b in boxes]
    hs = [b[3] - b[1] for b in boxes]
    main_w = ws[0] + tracking + ws[1]
    main_h = max(hs)

    sub_txt = "K  U  N  L  U  N"
    sb = td.textbbox((0, 0), sub_txt, font=f_sub)
    sub_w, sub_h = sb[2] - sb[0], sb[3] - sb[1]

    cw = max(main_w, sub_w) + pad_x * 2
    ch = main_h + sub_h + 44 + pad_y * 2

    # Soft horizontal ink-wash brush mist behind characters
    wash = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wash)
    wd.ellipse([pad_x - 62, pad_y + 12, cw - pad_x + 62, pad_y + main_h + 26], fill=(*wash_color, 58))
    wash = wash.filter(ImageFilter.GaussianBlur(radius=28.0))

    # Crisp text mask + soft sumi-e shadow halo
    txt_mask = Image.new("L", (cw, ch), 0)
    md = ImageDraw.Draw(txt_mask)
    x_cur = (cw - main_w) * 0.5
    for idx, glyph in enumerate(("昆", "仑")):
        b = boxes[idx]
        yy = pad_y + (main_h - hs[idx]) * 0.5 - b[1]
        md.text((x_cur - b[0], yy), glyph, font=f_main, fill=255)
        x_cur += ws[idx] + tracking

    # Subtle distressed Xuan-paper brush tooth on large glyphs
    rng = np.random.default_rng(seed)
    tooth = periodic_fbm_2d(ch, cw, [(12, 24), (28, 56)], [0.55, 0.45], rng)
    tm_arr = np.asarray(txt_mask, dtype=np.float32) * (np.float32(0.86) + np.float32(0.14) * tooth)
    txt_soft = np.asarray(txt_mask.filter(ImageFilter.GaussianBlur(radius=11.0)), dtype=np.float32)

    canvas = np.asarray(wash, dtype=np.float32)
    ca = canvas[:, :, 3:4] * np.float32(1.0 / 255.0)
    pm = canvas[:, :, :3] * ca

    # Shadow layer
    sa = (txt_soft * np.float32(0.55 / 255.0))[:, :, None]
    pm = pm * (np.float32(1.0) - sa) + rgb3(*shadow) * sa
    ca = ca + sa * (np.float32(1.0) - ca)

    # Main title glyph fill
    ga = np.clip(tm_arr * np.float32(1.0 / 255.0), 0.0, 1.0)[:, :, None]
    pm = pm * (np.float32(1.0) - ga) + rgb3(*color) * ga
    ca = ca + ga * (np.float32(1.0) - ca)

    # Subtle hairline & ASCII tracking subtitle beneath
    sub_im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sub_im)
    rule_y = pad_y + main_h + 18
    sd.line([(cw * 0.5 - 110, rule_y), (cw * 0.5 - 12, rule_y)], fill=(*sub_color, 130), width=1)
    sd.line([(cw * 0.5 + 12, rule_y), (cw * 0.5 + 110, rule_y)], fill=(*sub_color, 130), width=1)
    sd.polygon([(cw * 0.5, rule_y - 3), (cw * 0.5 + 3, rule_y), (cw * 0.5, rule_y + 3), (cw * 0.5 - 3, rule_y)], fill=(*sub_color, 185))
    sd.text(((cw - sub_w) * 0.5 - sb[0], rule_y + 11 - sb[1]), sub_txt, font=f_sub, fill=(*sub_color, 215))
    s_arr = np.asarray(sub_im, dtype=np.float32)
    s_a = (s_arr[:, :, 3] * np.float32(1.0 / 255.0))[:, :, None]
    pm = pm * (np.float32(1.0) - s_a) + s_arr[:, :, :3] * s_a
    ca = ca + s_a * (np.float32(1.0) - ca)

    # Radial + horizontal wet-ink bleed reveal map
    xx = np.abs(np.linspace(-1.0, 1.0, cw, dtype=np.float32))[None, :]
    wipe_map = np.clip(xx * np.float32(0.74) + (np.float32(1.0) - tooth) * np.float32(0.38), 0.0, 1.0)
    return {
        "pm": pm.astype(np.float32),
        "inv_a": (np.float32(1.0) - np.clip(ca, 0.0, 1.0)).astype(np.float32),
        "wipe_map": wipe_map.astype(np.float32),
        "w": cw,
        "h": ch,
    }


def make_caption_layer(
    fonts: FontBook,
    tag: str,
    phrase: str,
    color: tuple[int, int, int],
    shadow: tuple[int, int, int],
    accent: tuple[int, int, int] = (188, 52, 44),
    size: int = 28,
    seed: int = 21,
) -> dict:
    """Pre-bake refined cinematic poetic Chinese caption plate."""
    f_main = fonts.get(size, bold=False)
    f_tag = fonts.get(15, bold=True)
    spaced = " ".join(list(phrase))
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    mb = td.textbbox((0, 0), spaced, font=f_main)
    mw, mh = mb[2] - mb[0], mb[3] - mb[1]
    tb = td.textbbox((0, 0), tag, font=f_tag) if tag else (0, 0, 0, 0)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]

    pad_x, pad_y = 40, 26
    tag_gap = (th + 14) if tag else 0
    cw = max(mw, tw + 44) + pad_x * 2
    ch = mh + tag_gap + pad_y * 2

    shad = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    shd = ImageDraw.Draw(shad)
    my = pad_y + tag_gap - mb[1]
    mx = (cw - mw) * 0.5 - mb[0]
    shd.text((mx, my + 1), spaced, font=f_main, fill=(*shadow, 200))
    shad = shad.filter(ImageFilter.GaussianBlur(radius=6.0))

    fg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    if tag:
        tx = (cw - tw) * 0.5
        ty = pad_y
        fd.rectangle([tx - 9, ty - 2, tx + tw + 9, ty + th + 4], fill=(*accent, 210))
        fd.text((tx - tb[0], ty + 1 - tb[1]), tag, font=f_tag, fill=(246, 240, 232, 245))
        ry = ty + th + 10
        fd.line([(cw * 0.5 - mw * 0.42, ry), (cw * 0.5 + mw * 0.42, ry)], fill=(*color, 85), width=1)
    fd.text((mx, my), spaced, font=f_main, fill=(*color, 242))

    comp = Image.alpha_composite(shad, fg)
    sp = rgba_to_sprite(comp)
    rng = np.random.default_rng(seed)
    noise = periodic_fbm_2d(ch, cw, [(6, 16), (14, 34)], [0.6, 0.4], rng)
    xx = np.linspace(0.0, 1.0, cw, dtype=np.float32)[None, :]
    sp["wipe_map"] = np.clip(xx * np.float32(0.76) + noise * np.float32(0.32), 0.0, 1.0).astype(np.float32)
    return sp


# ---------------------------------------------------------------------------
# Particles & glowing calligraphic sword-light ribbons
# ---------------------------------------------------------------------------
def make_dot_stamps() -> dict[int, np.ndarray]:
    stamps = {}
    for r in (1, 2, 3, 4):
        sz = 2 * r + 1
        g = np.arange(-r, r + 1, dtype=np.float32)
        d2 = (g[:, None] ** 2 + g[None, :] ** 2) / np.float32(max(0.6, (r * 0.68) ** 2))
        stamps[r] = np.exp(-d2)[:, :, None].astype(np.float32)
    return stamps


def draw_particles(
    buf: np.ndarray,
    stamps: dict[int, np.ndarray],
    pdata: dict,
    t: float,
    col: np.ndarray,
    opacity: float = 1.0,
    glow: np.ndarray | None = None,
    glow_gain: float = 0.0,
    warm_point: tuple[float, float, float, np.ndarray] | None = None,
) -> None:
    if opacity <= 1e-3:
        return
    act_h = float(H - 2 * BAR)
    tf = np.float32(t)
    xs = (pdata["x0"] + pdata["vx"] * tf + pdata["ax"] * np.sin(pdata["fr"] * tf + pdata["ph"])) % np.float32(W)
    ys = (pdata["y0"] + pdata["vy"] * tf + pdata["ay"] * np.cos(pdata["fr"] * np.float32(0.7) * tf + pdata["ph"])) % np.float32(act_h) + np.float32(BAR)
    tw = pdata["al"] * (np.float32(0.55) + np.float32(0.45) * np.sin(pdata["tw"] * tf + pdata["ph"])) * np.float32(opacity)

    rs = pdata["r"]
    n = len(xs)
    c_base = col[0, 0]
    for i in range(n):
        a = float(tw[i])
        if a < 0.04:
            continue
        ix = int(xs[i])
        iy = int(ys[i])
        r = int(rs[i])
        if ix < r or ix >= W - r or iy < BAR + r or iy >= H - BAR - r:
            continue
        pc = c_base
        if warm_point is not None:
            wx, wy, wr, wcol = warm_point
            d2 = (ix - wx) ** 2 + (iy - wy) ** 2
            if d2 < wr * wr:
                wk = np.float32(math.exp(-d2 / (wr * wr * 0.36)))
                pc = c_base * (np.float32(1.0) - wk) + wcol[0, 0] * wk
        buf[iy - r:iy + r + 1, ix - r:ix + r + 1] += stamps[r] * (pc * np.float32(a))
        if glow is not None and glow_gain > 0.0 and r >= 2:
            gx, gy = ix >> 2, iy >> 2
            if 0 <= gx < GLOW_W and 0 <= gy < GLOW_H:
                glow[gy, gx] += pc * np.float32(a * glow_gain)


def make_particle_set(
    n: int,
    vx_rng: tuple[float, float],
    vy_rng: tuple[float, float],
    r_choices: tuple[int, ...],
    seed: int,
) -> dict:
    rng = np.random.default_rng(seed)
    return {
        "x0": rng.uniform(0, W, size=n).astype(np.float32),
        "y0": rng.uniform(0, H - 2 * BAR, size=n).astype(np.float32),
        "vx": rng.uniform(vx_rng[0], vx_rng[1], size=n).astype(np.float32),
        "vy": rng.uniform(vy_rng[0], vy_rng[1], size=n).astype(np.float32),
        "ax": rng.uniform(4.0, 22.0, size=n).astype(np.float32),
        "ay": rng.uniform(2.0, 10.0, size=n).astype(np.float32),
        "fr": rng.uniform(0.45, 1.45, size=n).astype(np.float32),
        "tw": rng.uniform(1.2, 3.8, size=n).astype(np.float32),
        "ph": rng.uniform(0.0, 2.0 * math.pi, size=n).astype(np.float32),
        "al": rng.uniform(0.28, 0.92, size=n).astype(np.float32),
        "r": rng.choice(np.array(r_choices, dtype=np.int32), size=n),
    }


def eval_cubic(p0, p1, p2, p3, u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mt = np.float32(1.0) - u
    b0 = mt * mt * mt
    b1 = np.float32(3.0) * mt * mt * u
    b2 = np.float32(3.0) * mt * u * u
    b3 = u * u * u
    x = b0 * p0[0] + b1 * p1[0] + b2 * p2[0] + b3 * p3[0]
    y = b0 * p0[1] + b1 * p1[1] + b2 * p2[1] + b3 * p3[1]
    return x, y


def draw_sword_ribbon(
    core_draw: ImageDraw.ImageDraw,
    glow_draw: ImageDraw.ImageDraw,
    buf_sparks: list[tuple[float, float, float, tuple[float, float, float]]],
    curve_fn,
    prog: float,
    tail_len: float,
    max_w: float,
    aura_rgb: tuple[int, int, int],
    core_rgb: tuple[int, int, int] = (248, 254, 255),
    alpha: float = 1.0,
    seed: int = 1,
    n_pts: int = 44,
    star_tip: bool = True,
) -> None:
    """Draw a tapered calligraphic glowing sword-light crescent ribbon."""
    if alpha <= 0.01 or prog <= 0.0 or prog >= 1.0 + tail_len:
        return
    u1 = clamp(prog, 0.0, 1.0)
    u0 = clamp(prog - tail_len, 0.0, 1.0)
    if u1 - u0 < 0.008:
        return
    fade = alpha * ss(0.0, 0.08, prog) * (1.0 - ss(0.92, 1.0 + tail_len, prog))
    if fade <= 0.01:
        return

    us = np.linspace(u0, u1, n_pts, dtype=np.float32)
    px, py = curve_fn(us)
    tx = np.gradient(px).astype(np.float32)
    ty = np.gradient(py).astype(np.float32)
    ln = np.hypot(tx, ty) + np.float32(1e-5)
    nx, ny = -ty / ln, tx / ln

    s = np.linspace(0.0, 1.0, n_pts, dtype=np.float32)
    prof = np.power(s, np.float32(1.42)) * np.power(np.maximum(np.float32(1.0) - s, np.float32(0.0)), np.float32(0.42)) * np.float32(2.7)
    hw_aura = prof * np.float32(max_w * (0.55 + 0.45 * fade))
    hw_core = prof * np.float32(max(1.2, max_w * 0.34))

    # Glow polygon (1/4 resolution)
    gl_l = [(float((px[i] + nx[i] * hw_aura[i]) * 0.25), float((py[i] + ny[i] * hw_aura[i]) * 0.25)) for i in range(n_pts)]
    gl_r = [(float((px[i] - nx[i] * hw_aura[i]) * 0.25), float((py[i] - ny[i] * hw_aura[i]) * 0.25)) for i in range(n_pts - 1, -1, -1)]
    ac = tuple(int(clamp(c * fade * 0.95, 0, 255)) for c in aura_rgb)
    glow_draw.polygon(gl_l + gl_r, fill=ac)

    # Crisp mid-aura & blazing white core polygon (1/2 resolution)
    cl_m = [(float((px[i] + nx[i] * hw_core[i] * 1.85) * 0.5), float((py[i] + ny[i] * hw_core[i] * 1.85) * 0.5)) for i in range(n_pts)]
    cr_m = [(float((px[i] - nx[i] * hw_core[i] * 1.85) * 0.5), float((py[i] - ny[i] * hw_core[i] * 1.85) * 0.5)) for i in range(n_pts - 1, -1, -1)]
    mc = tuple(int(clamp(c * fade * 0.72, 0, 255)) for c in aura_rgb)
    core_draw.polygon(cl_m + cr_m, fill=mc)

    cl_i = [(float((px[i] + nx[i] * hw_core[i] * 0.72) * 0.5), float((py[i] + ny[i] * hw_core[i] * 0.72) * 0.5)) for i in range(n_pts)]
    cr_i = [(float((px[i] - nx[i] * hw_core[i] * 0.72) * 0.5), float((py[i] - ny[i] * hw_core[i] * 0.72) * 0.5)) for i in range(n_pts - 1, -1, -1)]
    cc = tuple(int(clamp(c * fade, 0, 255)) for c in core_rgb)
    core_draw.polygon(cl_i + cr_i, fill=cc)

    # Diamond starburst flare at leading sword tip
    if star_tip and prog < 0.98:
        tip_x, tip_y = float(px[-1]), float(py[-1])
        ux, uy = float(tx[-1] / ln[-1]), float(ty[-1] / ln[-1])
        vnx, vny = -uy, ux
        l_maj = max_w * 2.1 * fade
        l_min = max_w * 0.85 * fade
        star = [
            ((tip_x + ux * l_maj) * 0.5, (tip_y + uy * l_maj) * 0.5),
            ((tip_x + vnx * 3.0) * 0.5, (tip_y + vny * 3.0) * 0.5),
            ((tip_x - ux * l_maj * 0.8) * 0.5, (tip_y - uy * l_maj * 0.8) * 0.5),
            ((tip_x - vnx * 3.0) * 0.5, (tip_y - vny * 3.0) * 0.5),
        ]
        cross = [
            ((tip_x + vnx * l_min) * 0.5, (tip_y + vny * l_min) * 0.5),
            ((tip_x + ux * 2.5) * 0.5, (tip_y + uy * 2.5) * 0.5),
            ((tip_x - vnx * l_min) * 0.5, (tip_y - vny * l_min) * 0.5),
            ((tip_x - ux * 2.5) * 0.5, (tip_y - uy * 2.5) * 0.5),
        ]
        core_draw.polygon(star, fill=cc)
        core_draw.polygon(cross, fill=cc)
        gr = max(2.5, max_w * 0.34)
        glow_draw.ellipse([tip_x * 0.25 - gr, tip_y * 0.25 - gr, tip_x * 0.25 + gr, tip_y * 0.25 + gr], fill=cc)

    # Deterministic trailing energy sparks along wake
    for k in range(14):
        uk = (k + 0.37 * ((seed * 7 + k * 13) % 5)) / 14.0
        if u0 <= uk <= u1:
            age = (prog - uk) / max(0.05, tail_len)
            idx = int(clamp((uk - u0) / max(1e-4, u1 - u0) * (n_pts - 1), 0, n_pts - 1))
            ang = seed * 3.1 + k * 2.39996
            drift = age * (14.0 + (k % 4) * 9.0)
            sx = float(px[idx]) + math.cos(ang) * drift
            sy = float(py[idx]) + math.sin(ang) * drift + age * age * 14.0
            sa = (1.0 - age) * fade * 0.92
            buf_sparks.append((sx, sy, sa, (float(aura_rgb[0]), float(aura_rgb[1]), float(aura_rgb[2]))))


def stamp_sparks(buf: np.ndarray, stamps: dict[int, np.ndarray], sparks: list) -> None:
    for sx, sy, sa, col in sparks:
        if sa < 0.05:
            continue
        ix, iy = int(sx), int(sy)
        r = 2 if sa > 0.45 else 1
        if r <= ix < W - r and BAR + r <= iy < H - BAR - r:
            c = np.array([min(255.0, col[0] * 0.7 + 76.0), min(255.0, col[1] * 0.7 + 76.0), min(255.0, col[2] * 0.7 + 76.0)], dtype=np.float32)
            buf[iy - r:iy + r + 1, ix - r:ix + r + 1] += stamps[r] * (c * np.float32(sa))


def composite_half_layer(buf: np.ndarray, im_half: Image.Image, gain: float = 1.0) -> None:
    up = np.asarray(im_half.resize((W, H), RESAMPLE_BILINEAR), dtype=np.float32)
    buf += up * np.float32(gain)


# ---------------------------------------------------------------------------
# Stereo pentatonic guzheng, bamboo flute, chimes, wind & sword SFX synthesis
# ---------------------------------------------------------------------------
def add_stereo(buf: np.ndarray, start_s: float, sig: np.ndarray, pan: float = 0.0, gain: float = 1.0) -> None:
    i0 = int(round(start_s * SR))
    if i0 >= buf.shape[0] or sig.size == 0:
        return
    if i0 < 0:
        sig = sig[-i0:]
        i0 = 0
    n = min(sig.size, buf.shape[0] - i0)
    if n <= 0:
        return
    s = sig[:n].astype(np.float32) * np.float32(gain)
    ang = (clamp(pan, -1.0, 1.0) + 1.0) * (0.25 * math.pi)
    buf[i0:i0 + n, 0] += s * np.float32(math.cos(ang))
    buf[i0:i0 + n, 1] += s * np.float32(math.sin(ang))


def synth_guzheng(freq: float, dur: float, bright: float = 1.0, bend_semi: float = 0.0, rng=None) -> np.ndarray:
    """Expressive multi-harmonic modal plucked guzheng string with optional pitch glide."""
    n = max(1, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float32) / np.float32(SR)
    # Slight initial pitch glide (滑音) + gentle late finger vibrato (揉弦)
    ratio = np.ones(n, dtype=np.float32)
    if abs(bend_semi) > 1e-3:
        b0 = math.pow(2.0, bend_semi / 12.0) - 1.0
        ratio += np.float32(b0) * np.exp(-t * np.float32(7.5))
    vib = np.float32(0.0022) * (np.float32(1.0) - np.exp(-t * np.float32(2.6))) * np.sin(np.float32(2.0 * math.pi * 4.6) * t)
    phase_base = np.cumsum(np.float32(2.0 * math.pi * freq / SR) * (ratio + vib)).astype(np.float32)

    out = np.zeros(n, dtype=np.float32)
    inharm = 0.00028 if freq < 400 else 0.00045
    d0 = 0.62 + 0.00055 * freq
    for k in range(1, 10):
        fk = k * math.sqrt(1.0 + inharm * k * k)
        if freq * fk > SR * 0.44:
            break
        amp = (1.0 / (k ** (1.32 - 0.16 * bright))) * (1.0 if k % 4 != 0 else 0.72)
        dec = d0 + 0.34 * (k ** 1.48)
        out += np.float32(amp) * np.sin(phase_base * np.float32(fk)) * np.exp(-t * np.float32(dec))

    # Crisp fingernail/plectrum pluck transient
    if rng is not None:
        pn = min(n, int(0.022 * SR))
        nz = rng.standard_normal(pn).astype(np.float32)
        env_p = np.exp(-np.arange(pn, dtype=np.float32) / np.float32(0.004 * SR))
        out[:pn] += nz * env_p * np.float32(0.11 * bright)

    atk = min(n, int(0.0035 * SR))
    if atk > 1:
        out[:atk] *= np.linspace(0.0, 1.0, atk, dtype=np.float32)
    rel = min(n, int(0.08 * SR))
    if rel > 1:
        out[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return out * np.float32(0.46)


def synth_flute(
    freq: float,
    dur: float,
    rng: np.random.Generator,
    slide_from: float | None = None,
    breath: float = 0.09,
    dizi: bool = False,
) -> np.ndarray:
    """Breathy expressive Chinese xiao / dizi bamboo flute note."""
    n = max(1, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float32) / np.float32(SR)
    f_curve = np.full(n, freq, dtype=np.float32)
    if slide_from is not None:
        tau = min(0.18, dur * 0.25)
        f_curve += np.float32(slide_from - freq) * np.exp(-t / np.float32(max(0.03, tau)))
    vib_env = ss_np(0.22, min(0.85, dur * 0.55), t)
    vib_rate = 5.4 if dizi else 4.6
    vib_depth = 0.0062 if dizi else 0.0048
    f_curve *= np.float32(1.0) + np.float32(vib_depth) * vib_env * np.sin(np.float32(2.0 * math.pi * vib_rate) * t)
    ph = np.cumsum(f_curve * np.float32(2.0 * math.pi / SR)).astype(np.float32)

    # Xiao (hollow warm) vs Dizi (brighter dimo membrane shimmer)
    harms = (1.0, 0.36, 0.22, 0.09, 0.04) if dizi else (1.0, 0.22, 0.14, 0.04, 0.015)
    sig = np.zeros(n, dtype=np.float32)
    for k, amp in enumerate(harms, start=1):
        if freq * k < SR * 0.44:
            sig += np.float32(amp) * np.sin(ph * np.float32(k))

    # Band-limited airy breath chiff via FFT
    nz = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(nz)
    freqs = np.fft.rfftfreq(n, 1.0 / SR).astype(np.float32)
    bp = np.exp(-((freqs - np.float32(freq * 1.9)) / np.float32(max(260.0, freq * 0.9))) ** 2)
    bp += np.float32(0.45) * np.exp(-((freqs - np.float32(2400.0)) / np.float32(950.0)) ** 2)
    air = np.fft.irfft(spec * bp, n=n).astype(np.float32)
    air /= np.float32(np.std(air) + 1e-5)
    chiff = np.float32(1.0) + np.float32(1.8) * np.exp(-t * np.float32(14.0))

    atk = min(0.24 if not dizi else 0.11, dur * 0.32)
    rel = min(0.32, dur * 0.36)
    env = ss_np(0.0, atk, t) * (np.float32(1.0) - ss_np(dur - rel, dur, t))
    # Subtle expressive swell inside sustained phrase
    env *= np.float32(0.86) + np.float32(0.18) * np.sin(np.float32(math.pi) * t / np.float32(max(0.1, dur)))
    return (sig * np.float32(0.34) + air * chiff * np.float32(breath * 0.14)) * env


def synth_bell(freq: float, dur: float, metallic: float = 0.5) -> np.ndarray:
    """Resonant ancient bronze temple bell / jade chime."""
    n = max(1, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float32) / np.float32(SR)
    partials = [(1.0, 1.0, 0.34), (2.0, 0.42, 0.52), (2.76, 0.24 * metallic, 0.78),
                (3.98, 0.14 * metallic, 1.05), (5.40, 0.08 * metallic, 1.45)]
    out = np.zeros(n, dtype=np.float32)
    for mult, amp, dec in partials:
        if freq * mult < SR * 0.44:
            beat = np.float32(1.0) + np.float32(0.08) * np.sin(np.float32(2.0 * math.pi * 1.4) * t)
            out += np.float32(amp) * np.sin(np.float32(2.0 * math.pi * freq * mult) * t) * np.exp(-t * np.float32(dec)) * beat
    atk = min(n, int(0.008 * SR))
    if atk > 1:
        out[:atk] *= np.linspace(0.0, 1.0, atk, dtype=np.float32)
    return out * np.float32(0.42)


def synth_taiko(dur: float = 1.6, base_f: float = 58.0, rng=None) -> np.ndarray:
    n = max(1, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float32) / np.float32(SR)
    f = np.float32(base_f) + np.float32(68.0) * np.exp(-t * np.float32(18.0))
    ph = np.cumsum(f * np.float32(2.0 * math.pi / SR)).astype(np.float32)
    body = np.sin(ph) * np.exp(-t * np.float32(2.9)) + np.float32(0.32) * np.sin(ph * np.float32(1.58)) * np.exp(-t * np.float32(7.5))
    if rng is not None:
        pn = min(n, int(0.06 * SR))
        nz = rng.standard_normal(pn).astype(np.float32) * np.exp(-np.arange(pn, dtype=np.float32) / np.float32(0.014 * SR))
        body[:pn] += nz * np.float32(0.28)
    atk = min(n, int(0.004 * SR))
    if atk > 1:
        body[:atk] *= np.linspace(0.0, 1.0, atk, dtype=np.float32)
    return body * np.float32(0.65)


def add_sword_whoosh(
    buf: np.ndarray,
    start_s: float,
    dur: float,
    pan0: float,
    pan1: float,
    ring_f: float,
    gain: float,
    rng: np.random.Generator,
) -> None:
    """Swept stereo air-slice whoosh + shimmering crystalline sword ring (剑鸣)."""
    n = max(1, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float32) / np.float32(SR)
    u = t / np.float32(max(0.05, dur))
    # Low-passed noise ring-modulated by swept frequency for realistic blade slice
    nz = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(nz)
    ff = np.fft.rfftfreq(n, 1.0 / SR).astype(np.float32)
    lp = np.exp(-((ff / np.float32(290.0)) ** 2))
    band = np.fft.irfft(spec * lp, n=n).astype(np.float32)
    band /= np.float32(np.std(band) + 1e-5)

    sweep_f = np.float32(360.0) + np.float32(2150.0) * np.sin(np.float32(math.pi) * np.power(u, np.float32(0.75)))
    ph = np.cumsum(sweep_f * np.float32(2.0 * math.pi / SR)).astype(np.float32)
    whoosh = band * (np.sin(ph) + np.float32(0.5) * np.sin(ph * np.float32(1.62)))
    w_env = np.sin(np.float32(math.pi) * u) ** np.float32(1.4)

    # Metallic sword-song harmonic ping
    rt = np.maximum(t - np.float32(dur * 0.22), np.float32(0.0))
    r_on = (t >= np.float32(dur * 0.22)).astype(np.float32)
    ring = r_on * (
        np.sin(np.float32(2.0 * math.pi * ring_f) * rt) * np.exp(-rt * np.float32(2.8))
        + np.float32(0.42) * np.sin(np.float32(2.0 * math.pi * ring_f * 2.41) * rt) * np.exp(-rt * np.float32(4.6))
    )
    mono = (whoosh * w_env * np.float32(0.32) + ring * np.float32(0.22)) * np.float32(gain)

    i0 = int(round(start_s * SR))
    if i0 < 0 or i0 >= buf.shape[0]:
        return
    m = min(n, buf.shape[0] - i0)
    pan_arr = np.linspace(pan0, pan1, m, dtype=np.float32)
    ang = (np.clip(pan_arr, -1.0, 1.0) + np.float32(1.0)) * np.float32(0.25 * math.pi)
    buf[i0:i0 + m, 0] += mono[:m] * np.cos(ang)
    buf[i0:i0 + m, 1] += mono[:m] * np.sin(ang)


def synthesize_score(wav_path: Path) -> None:
    """Synthesize complete 60s stereo pentatonic Xianxia score & save 16-bit WAV."""
    rng = np.random.default_rng(2026)
    n_tot = int(round(DUR * SR))
    dry = np.zeros((n_tot, 2), dtype=np.float32)
    amb = np.zeros((n_tot, 2), dtype=np.float32)

    # Pure D-major / B-minor pentatonic scale (宫商角徵羽: D E F# A B)
    N = {
        "F#1": 46.25, "A1": 55.00, "B1": 61.74,
        "D2": 73.42, "E2": 82.41, "F#2": 92.50, "A2": 110.00, "B2": 123.47,
        "D3": 146.83, "E3": 164.81, "F#3": 185.00, "A3": 220.00, "B3": 246.94,
        "D4": 293.66, "E4": 329.63, "F#4": 369.99, "A4": 440.00, "B4": 493.88,
        "D5": 587.33, "E5": 659.25, "F#5": 739.99, "A5": 880.00, "B5": 987.77,
        "D6": 1174.66, "E6": 1318.51, "F#6": 1479.98,
    }
    scale_order = [
        "D2", "E2", "F#2", "A2", "B2", "D3", "E3", "F#3", "A3", "B3",
        "D4", "E4", "F#4", "A4", "B4", "D5", "E5", "F#5", "A5", "B5", "D6",
    ]

    def pluck(ts: float, note: str, dur: float = 2.8, gain: float = 0.34, bright: float = 1.0, bend: float = 0.0, pan: float | None = None):
        f = N[note]
        if pan is None:
            pan = clamp((math.log2(f / 260.0)) * 0.28, -0.62, 0.62)
        add_stereo(dry, ts, synth_guzheng(f, dur, bright=bright, bend_semi=bend, rng=rng), pan=pan, gain=gain)

    def gliss(ts: float, i_start: int, i_end: int, span: float, gain: float = 0.20, bright: float = 1.15):
        step = 1 if i_end >= i_start else -1
        idxs = list(range(i_start, i_end + step, step))
        cnt = max(1, len(idxs) - 1)
        for j, si in enumerate(idxs):
            u = j / cnt
            p = -0.55 + 1.1 * u if step > 0 else 0.55 - 1.1 * u
            pluck(ts + u * span, scale_order[si], dur=2.2, gain=gain * (0.7 + 0.45 * math.sin(math.pi * u)), bright=bright, pan=p)

    # --- 1. Atmospheric mountain wind & warm modal drone bed ---
    freqs_full = np.fft.rfftfreq(n_tot, 1.0 / SR).astype(np.float32)
    wind_eq = np.float32(1.0) / np.power(freqs_full + np.float32(38.0), np.float32(1.08)) * np.exp(-((freqs_full / np.float32(820.0)) ** 2))
    t_all = np.arange(n_tot, dtype=np.float32) / np.float32(SR)
    # Wind intensity surges in Act II (canyon flight) & Act IV (sword tempest)
    w_mod = (
        np.float32(0.065)
        + np.float32(0.045) * ss_np(9.0, 12.0, t_all) * (np.float32(1.0) - ss_np(18.5, 21.0, t_all))
        + np.float32(0.055) * ss_np(30.0, 33.0, t_all) * (np.float32(1.0) - ss_np(40.0, 42.5, t_all))
        + np.float32(0.018) * np.sin(t_all * np.float32(0.42))
    )
    for ch in range(2):
        nz = rng.standard_normal(n_tot).astype(np.float32)
        w_sig = np.fft.irfft(np.fft.rfft(nz) * wind_eq, n=n_tot).astype(np.float32)
        w_sig /= np.float32(np.std(w_sig) + 1e-5)
        sway = np.float32(0.85) + np.float32(0.25) * np.sin(t_all * np.float32(0.27) + np.float32(ch * 1.9))
        amb[:, ch] += w_sig * w_mod * sway

    # Modal warm sub-pad: B-Yu (B1+F#2+D3) Acts I-V -> triumphant D-Gong (D2+A2+D3+F#3) Act VI
    to_dawn = ss_np(48.8, 52.2, t_all)
    pad_b = (
        np.float32(0.55) * np.sin(np.float32(2.0 * math.pi * N["B1"]) * t_all)
        + np.float32(0.32) * np.sin(np.float32(2.0 * math.pi * N["F#2"]) * t_all)
        + np.float32(0.16) * np.sin(np.float32(2.0 * math.pi * N["B2"]) * t_all)
    )
    pad_d = (
        np.float32(0.55) * np.sin(np.float32(2.0 * math.pi * N["D2"]) * t_all)
        + np.float32(0.36) * np.sin(np.float32(2.0 * math.pi * N["A2"]) * t_all)
        + np.float32(0.22) * np.sin(np.float32(2.0 * math.pi * N["D3"]) * t_all)
        + np.float32(0.15) * np.sin(np.float32(2.0 * math.pi * N["F#3"]) * t_all)
    )
    pad_env = (
        ss_np(0.0, 2.8, t_all)
        * (np.float32(0.075) + np.float32(0.055) * ss_np(19.5, 23.0, t_all)
           - np.float32(0.045) * ss_np(41.2, 43.0, t_all)
           + np.float32(0.115) * ss_np(49.5, 53.5, t_all))
        * (np.float32(1.0) - ss_np(56.8, 59.9, t_all))
    )
    pad = (pad_b * (np.float32(1.0) - to_dawn) + pad_d * to_dawn) * pad_env
    amb[:, 0] += pad * (np.float32(0.95) + np.float32(0.08) * np.sin(t_all * np.float32(0.31)))
    amb[:, 1] += pad * (np.float32(0.95) - np.float32(0.08) * np.sin(t_all * np.float32(0.31)))

    # --- 2. Deep bronze temple bells & shimmering jade chimes ---
    add_stereo(dry, 0.20, synth_bell(N["B1"], 8.5, 0.65), pan=0.0, gain=0.40)
    add_stereo(dry, 19.60, synth_bell(N["F#2"], 7.5, 0.55), pan=-0.08, gain=0.34)
    add_stereo(dry, 37.35, synth_bell(N["B1"], 6.5, 0.85), pan=0.0, gain=0.38)
    add_stereo(dry, 41.65, synth_bell(N["E2"], 7.0, 0.45), pan=0.05, gain=0.32)
    add_stereo(dry, 50.10, synth_bell(N["D2"], 9.2, 0.62), pan=0.0, gain=0.46)
    # Ethereal jade chime sparkles in Act III
    for ts, note, p in [
        (20.6, "F#5", -0.58), (22.3, "B5", 0.55), (24.1, "D6", -0.45),
        (25.8, "A5", 0.60), (27.5, "E6", -0.52), (29.0, "F#6", 0.42),
    ]:
        add_stereo(dry, ts, synth_bell(N[note], 3.8, 0.25), pan=p, gain=0.11)

    # --- 3. Act I (0.0 - 9.5s): Vast sparse snow-peak opening ---
    for ts, note, g, bend in [
        (0.6, "B2", 0.36, 0.0), (1.5, "F#3", 0.29, 0.0), (2.4, "B3", 0.30, 0.0),
        (3.1, "D4", 0.33, -1.2), (4.6, "A2", 0.32, 0.0), (5.3, "E3", 0.27, 0.0),
        (6.0, "F#4", 0.34, -1.5), (7.1, "E4", 0.28, 0.0), (8.0, "D4", 0.30, 0.0),
        (8.6, "B2", 0.35, 0.0),
    ]:
        pluck(ts, note, dur=3.4, gain=g, bright=0.88, bend=bend)
    for ts, note, dur, sl, g in [
        (3.2, "B4", 2.1, "A4", 0.28), (5.2, "A4", 1.3, None, 0.25),
        (6.4, "F#4", 1.7, "E4", 0.28), (8.0, "E4", 1.3, None, 0.22),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.11, dizi=False), pan=-0.12, gain=g)
    gliss(8.95, 4, 15, 0.58, gain=0.19)

    # --- 4. Act II (9.5 - 19.5s): Rolling cloud-sea arpeggios & soaring xiao ---
    arp_bars = [
        (9.5,  ["B2", "F#3", "B3", "D4", "F#4", "D4", "B3", "F#3"]),
        (11.9, ["A2", "E3", "A3", "D4", "E4", "D4", "A3", "E3"]),
        (14.3, ["E2", "B2", "E3", "F#3", "A3", "B3", "A3", "F#3"]),
        (16.7, ["F#2", "D3", "F#3", "A3", "B3", "D4", "A3", "F#3"]),
    ]
    for bar_t, notes in arp_bars:
        for i, nt in enumerate(notes):
            pluck(bar_t + i * 0.295, nt, dur=2.2, gain=0.25 if i % 4 else 0.34, bright=0.96)
    for ts, note, dur, sl, g in [
        (10.0, "D5", 1.7, "B4", 0.31), (11.6, "E5", 1.2, None, 0.30),
        (12.7, "F#5", 1.9, "E5", 0.34), (14.6, "A5", 1.4, "F#5", 0.32),
        (15.9, "F#5", 1.1, None, 0.29), (16.9, "E5", 1.0, None, 0.27),
        (17.8, "D5", 1.5, "E5", 0.29),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.09, dizi=False), pan=0.14, gain=g)
    gliss(19.02, 5, 17, 0.56, gain=0.21, bright=1.2)

    # --- 5. Act III (19.5 - 30.5s): Suspended jade monolith sanctuary ---
    jade_chords = [
        (19.7, "D2", "A2", ["D4", "F#4", "A4", "D5", "F#5"]),
        (22.4, "E2", "B2", ["E4", "F#4", "B4", "E5", "B4"]),
        (25.1, "B1", "F#2", ["D4", "A4", "B4", "D5", "A5"]),
        (27.8, "F#2", "D3", ["F#4", "A4", "D5", "F#5", "A5"]),
    ]
    for ct, b1, b2, highs in jade_chords:
        pluck(ct, b1, dur=4.0, gain=0.35, bright=0.72, pan=-0.32)
        pluck(ct + 0.14, b2, dur=3.8, gain=0.29, bright=0.76, pan=0.28)
        for j, hn in enumerate(highs):
            pluck(ct + 0.55 + j * 0.41, hn, dur=2.9, gain=0.24, bright=1.25, bend=(-1.0 if j == 3 else 0.0))
    for ts, note, dur, sl, g in [
        (20.8, "F#5", 2.0, "E5", 0.28), (22.9, "A5", 1.7, "F#5", 0.30),
        (24.7, "B5", 1.8, "A5", 0.27), (26.6, "A5", 1.3, None, 0.25),
        (27.9, "F#5", 1.8, "D5", 0.27),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.10, dizi=False), pan=-0.16, gain=g)
    gliss(29.85, 16, 4, 0.36, gain=0.22, bright=1.3)
    gliss(30.22, 4, 18, 0.34, gain=0.24, bright=1.35)

    # --- 6. Act IV (30.5 - 41.5s): Sword-light canyon tempest (fast guzheng + dizi + taiko + SFX) ---
    ostinato = ["B2", "B3", "F#3", "D4", "B3", "A3", "F#3", "B3"]
    roots = [(30.5, "B2"), (32.0, "A2"), (33.5, "E2"), (35.0, "F#2"), (36.5, "B2"), (38.0, "D2")]
    for rt, rnote in roots:
        pluck(rt, rnote, dur=2.2, gain=0.40, bright=1.15, pan=-0.25)
        for step_i in range(8):
            st = rt + step_i * 0.185
            if st > 39.2:
                break
            nt = ostinato[step_i]
            if rnote == "E2" and nt == "D4":
                nt = "E4"
            pluck(st, nt, dur=1.25, gain=0.23 if step_i % 2 else 0.30, bright=1.28)
    # Rapid culminating guzheng tremolo burst leading into the grand cleave at 37.35s
    for k in range(10):
        pluck(35.85 + k * 0.145, scale_order[10 + (k % 9)], dur=1.3, gain=0.22 + 0.016 * k, bright=1.35)
    gliss(37.32, 19, 3, 0.32, gain=0.28, bright=1.4)

    # Resonant driving taiko drums
    for dt, g_d, bf in [
        (30.55, 0.48, 56), (31.30, 0.28, 66), (32.05, 0.50, 56),
        (33.50, 0.52, 54), (34.25, 0.32, 66), (35.00, 0.54, 58),
        (35.75, 0.38, 64), (36.35, 0.46, 60), (36.85, 0.52, 58),
        (37.35, 0.80, 48), (38.90, 0.34, 54),
    ]:
        add_stereo(dry, dt, synth_taiko(1.6, base_f=bf, rng=rng), pan=0.0, gain=g_d)

    # Heroic bright dizi bamboo flute soaring over sword clash
    for ts, note, dur, sl, g in [
        (30.9, "F#5", 1.1, "E5", 0.32), (31.95, "A5", 1.0, "F#5", 0.34),
        (32.9, "B5", 1.5, "A5", 0.36), (34.4, "A5", 0.8, None, 0.32),
        (35.15, "F#5", 0.85, None, 0.33), (35.95, "A5", 0.75, None, 0.36),
        (36.65, "B5", 0.75, None, 0.38), (37.38, "D6", 2.1, "B5", 0.36),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.08, dizi=True), pan=0.10, gain=g)

    # Precision-synced stereo sword-light whooshes & rings (matching Act IV choreography!)
    add_sword_whoosh(dry, 31.12, 1.35, -0.85, 0.85, 1480.0, 0.62, rng)
    add_sword_whoosh(dry, 32.32, 1.25, 0.80, -0.80, 1760.0, 0.58, rng)
    add_sword_whoosh(dry, 33.65, 1.65, -0.78, 0.78, 1975.0, 0.66, rng)
    add_sword_whoosh(dry, 33.85, 1.50, -0.55, 0.88, 2349.0, 0.42, rng)
    add_sword_whoosh(dry, 35.85, 1.25, -0.60, 0.00, 2637.0, 0.45, rng)
    add_sword_whoosh(dry, 36.15, 1.15, 0.60, 0.00, 2217.0, 0.45, rng)
    add_sword_whoosh(dry, 37.30, 1.75, 0.72, -0.72, 1174.7, 0.88, rng)
    add_sword_whoosh(dry, 38.85, 1.35, -0.45, 0.78, 1760.0, 0.42, rng)

    # --- 7. Act V (41.5 - 50.0s): Stillness at the lone snow pavilion ---
    for ts, note, g, bend in [
        (42.1, "E3", 0.28, 0.0), (43.2, "B3", 0.24, 0.0), (44.3, "D4", 0.26, -1.0),
        (45.5, "A2", 0.28, 0.0), (46.5, "E3", 0.24, 0.0), (47.4, "F#4", 0.27, -1.2),
        (48.3, "A3", 0.25, 0.0), (49.0, "D4", 0.28, 0.0),
    ]:
        pluck(ts, note, dur=3.8, gain=g, bright=0.78, bend=bend)
    for ts, note, dur, sl, g in [
        (42.4, "A4", 1.7, "F#4", 0.28), (44.0, "F#4", 1.5, None, 0.27),
        (45.4, "E4", 1.3, None, 0.24), (46.6, "D4", 1.6, "E4", 0.26),
        (48.1, "F#4", 1.7, "E4", 0.28),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.13, dizi=False), pan=-0.18, gain=g)
    gliss(49.25, 0, 16, 0.80, gain=0.22, bright=1.08)

    # --- 8. Act VI (50.0 - 60.0s): Radiant D-major pentatonic golden sunrise ---
    dawn_chords = [
        (50.1, ["D2", "A2", "D3", "F#3", "A3", "D4", "F#4", "A4"]),
        (52.4, ["B2", "F#3", "B3", "D4", "F#4", "A4", "D5"]),
        (54.5, ["A2", "E3", "A3", "D4", "E4", "A4", "D5"]),
        (56.2, ["D2", "A2", "D3", "F#3", "A3", "D4", "F#4", "A4", "D5"]),
    ]
    for dt, notes in dawn_chords:
        sp_step = 0.16 if dt < 56.0 else 0.23
        for j, nt in enumerate(notes):
            pluck(dt + j * sp_step, nt, dur=4.2, gain=0.33 if j < 2 else 0.27, bright=1.05)
    # Final crystalline harmonic sparkle
    pluck(58.25, "D6", dur=3.0, gain=0.24, bright=1.32, pan=0.08)
    for ts, note, dur, sl, g in [
        (50.5, "D5", 1.5, "A4", 0.34), (51.9, "F#5", 1.5, "E5", 0.36),
        (53.3, "A5", 1.8, "F#5", 0.38), (55.0, "F#5", 1.2, "A5", 0.32),
        (56.1, "E5", 1.0, None, 0.27), (57.0, "D5", 2.7, "E5", 0.30),
    ]:
        add_stereo(dry, ts, synth_flute(N[note], dur, rng, N[sl] if sl else None, breath=0.09, dizi=False), pan=0.0, gain=g)

    # --- 9. Vast mountain-valley multi-tap stereo canyon reverb ---
    wet = np.zeros_like(dry)
    taps = [
        (0.089, 0.34, False), (0.143, 0.28, True), (0.217, 0.23, False),
        (0.311, 0.19, True), (0.449, 0.15, False), (0.619, 0.12, True),
        (0.857, 0.085, False), (1.181, 0.055, True), (1.597, 0.035, False),
    ]
    for d_s, g, swap in taps:
        ds = int(round(d_s * SR))
        if ds < n_tot:
            if swap:
                wet[ds:, 0] += dry[:-ds, 1] * np.float32(g)
                wet[ds:, 1] += dry[:-ds, 0] * np.float32(g)
            else:
                wet[ds:, 0] += dry[:-ds, 0] * np.float32(g)
                wet[ds:, 1] += dry[:-ds, 1] * np.float32(g)
    # Gentle smoothing low-pass on reverb tail for warm misty atmosphere
    wet[1:-1] = (wet[:-2] + wet[1:-1] * np.float32(2.0) + wet[2:]) * np.float32(0.25)

    mix = dry + wet * np.float32(0.58) + amb
    # Smooth master fade-in / fade-out + warm tanh soft limiter
    fi = int(0.35 * SR)
    fo = int(1.65 * SR)
    mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    peak = float(np.max(np.abs(mix))) + 1e-6
    mix = np.tanh(mix * np.float32(1.18 / max(0.85, peak))) * np.float32(0.92)

    pcm = np.clip(mix * np.float32(32767.0), -32767.0, 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Scene asset builder (pre-bakes all parallax strips & hero sprites once)
# ---------------------------------------------------------------------------
def build_assets(fonts: FontBook) -> dict:
    assets: dict = {}
    assets["paper_vig"] = make_paper_vignette(77)
    assets["stamps"] = make_dot_stamps()
    assets["cranes"] = make_crane_frames(16)
    assets["seal"] = make_seal_sprite(fonts, 50)

    # Low-res glow coordinate grids
    assets["gx"] = np.arange(GLOW_W, dtype=np.float32)[None, :]
    assets["gy"] = np.arange(GLOW_H, dtype=np.float32)[:, None]

    # Twinkling stars for Acts I & V
    srng = np.random.default_rng(108)
    assets["stars"] = {
        "x": srng.integers(12, W - 12, size=85),
        "y": srng.integers(BAR + 8, 355, size=85),
        "b": srng.uniform(55.0, 185.0, size=85).astype(np.float32),
        "ph": srng.uniform(0.0, 2.0 * math.pi, size=85).astype(np.float32),
        "fr": srng.uniform(0.9, 2.8, size=85).astype(np.float32),
    }

    # Seamless doubled rolling cloud-sea tiles (re-tinted per act!)
    assets["cloud_dense"] = make_cloud_tile(265, seed=31, density=0.90, billow=0.32, fade_bottom=0.22, wispy=False)
    assets["cloud_mid"] = make_cloud_tile(235, seed=53, density=0.78, billow=0.38, fade_bottom=0.52, wispy=False)
    assets["cloud_wisp"] = make_cloud_tile(195, seed=89, density=0.60, billow=0.42, fade_bottom=0.65, wispy=True)

    # Particle sets (closed-form stateless evaluation)
    assets["snow_slow"] = make_particle_set(95, (14, 34), (10, 26), (1, 1, 2, 2, 3), seed=201)
    assets["snow_fast"] = make_particle_set(115, (-95, -45), (14, 40), (1, 1, 2, 2), seed=202)
    assets["jade_motes"] = make_particle_set(88, (-10, 10), (-26, -9), (1, 2, 2, 3), seed=203)
    assets["gold_motes"] = make_particle_set(118, (-14, 18), (-22, -7), (1, 1, 2, 2, 3), seed=204)

    # --- Pre-baked Typography & Titles (strictly verified macOS CJK fonts!) ---
    assets["title_open"] = make_hero_title_layer(
        fonts, color=(240, 244, 248), shadow=(10, 16, 26), sub_color=(196, 212, 224), wash_color=(14, 22, 34), size=128, tracking=66, seed=11
    )
    assets["title_end"] = make_hero_title_layer(
        fonts, color=(255, 247, 228), shadow=(48, 26, 12), sub_color=(250, 226, 178), wash_color=(52, 28, 12), size=132, tracking=70, seed=12
    )
    assets["cap1"] = make_caption_layer(fonts, "壹  序", "万山之祖  气脉所宗", (228, 236, 244), (10, 15, 24), (168, 42, 36), size=27, seed=31)
    assets["cap2"] = make_caption_layer(fonts, "贰  境", "云海翻涌  积雪千秋", (228, 240, 246), (10, 20, 30), (62, 138, 146), size=26, seed=32)
    assets["cap3"] = make_caption_layer(fonts, "叁  秘", "太虚悬玉  古篆长明", (218, 248, 240), (8, 24, 26), (52, 152, 130), size=26, seed=33)
    assets["cap4"] = make_caption_layer(fonts, "肆  锋", "一剑霜寒  斩破苍茫", (236, 246, 254), (8, 14, 26), (72, 144, 186), size=27, seed=34)
    assets["cap5"] = make_caption_layer(fonts, "伍  悟", "孤亭听雪  静候天光", (242, 232, 218), (12, 14, 24), (186, 86, 46), size=26, seed=35)
    assets["cap6"] = make_caption_layer(fonts, "陆  晓", "问道昆仑  山海长青", (255, 244, 216), (48, 24, 10), (178, 44, 34), size=27, seed=36)
    assets["credit"] = make_caption_layer(fonts, "", "水墨仙侠概念短片", (236, 216, 182), (34, 18, 8), size=16, seed=37)

    # --- Sky gradients ---
    assets["sky1"] = make_sky_grad([(0.0, (13, 21, 34)), (0.35, (32, 49, 68)), (0.68, (88, 114, 132)), (1.0, (148, 168, 178))])
    assets["sky2"] = make_sky_grad([(0.0, (16, 31, 46)), (0.32, (42, 72, 92)), (0.66, (108, 142, 156)), (1.0, (176, 198, 206))])
    assets["sky3"] = make_sky_grad([(0.0, (10, 24, 32)), (0.34, (22, 58, 66)), (0.68, (54, 118, 118)), (1.0, (112, 168, 162))])
    assets["sky4"] = make_sky_grad([(0.0, (9, 14, 25)), (0.36, (20, 34, 52)), (0.72, (46, 72, 94)), (1.0, (86, 114, 132))])
    assets["sky5_a"] = make_sky_grad([(0.0, (11, 15, 29)), (0.40, (24, 33, 55)), (0.75, (58, 66, 92)), (1.0, (98, 96, 118))])
    assets["sky5_b"] = make_sky_grad([(0.0, (18, 23, 44)), (0.38, (46, 52, 78)), (0.70, (132, 104, 112)), (1.0, (214, 152, 118))])
    assets["sky6_a"] = make_sky_grad([(0.0, (26, 28, 52)), (0.35, (72, 58, 78)), (0.68, (186, 118, 86)), (1.0, (240, 176, 116))])
    assets["sky6_b"] = make_sky_grad([(0.0, (44, 56, 86)), (0.28, (118, 102, 112)), (0.58, (228, 158, 96)), (0.84, (254, 214, 140)), (1.0, (255, 238, 188))])

    # --- Act I (序) mountain strips ---
    sw1 = 1480
    assets["a1_m"] = [
        make_mountain_strip(
            sw1, 565, 225,
            build_skyline(sw1, [(0.16, 0.62, 0.22, 1.45), (0.44, 0.56, 0.20, 1.5), (0.74, 0.86, 0.26, 1.38), (0.94, 0.58, 0.18, 1.5)], 0.18, 101),
            (68, 88, 104), (94, 116, 132), (128, 148, 162), (206, 220, 230), (144, 164, 176),
            seed=101, light_mode="left", snow_amt=0.68, snow_line=0.66, mist_frac=0.52, mist_alpha_fade=0.92, stroke_amt=0.25, ink_edge=0.20,
        ),
        make_mountain_strip(
            sw1, 610, 240,
            build_skyline(sw1, [(0.12, 0.72, 0.20, 1.52), (0.34, 0.48, 0.18, 1.4), (0.68, 0.96, 0.24, 1.45), (0.88, 0.70, 0.20, 1.55)], 0.16, 102),
            (38, 52, 68), (58, 76, 94), (92, 114, 132), (218, 230, 238), (126, 148, 162),
            seed=102, light_mode="left", snow_amt=0.72, snow_line=0.60, mist_frac=0.46, mist_alpha_fade=0.88, stroke_amt=0.40,
        ),
        make_mountain_strip(
            sw1, 668, 328,
            build_skyline(sw1, [(0.08, 0.88, 0.22, 1.55), (0.28, 0.58, 0.17, 1.6), (0.60, 0.44, 0.16, 1.5), (0.86, 0.90, 0.24, 1.48)], 0.13, 103),
            (19, 28, 40), (34, 48, 64), (62, 82, 100), (204, 218, 228), (104, 126, 144),
            seed=103, light_mode="left", snow_amt=0.55, snow_line=0.52, mist_frac=0.42, mist_alpha_fade=0.82, stroke_amt=0.48,
        ),
        make_mountain_strip(
            sw1, 718, 452,
            build_skyline(sw1, [(0.05, 0.92, 0.19, 1.45), (0.95, 0.86, 0.18, 1.5)], 0.08, 104, base_floor=0.01),
            (11, 16, 24), (20, 29, 40), (38, 52, 68), (170, 188, 202), (76, 98, 116),
            seed=104, light_mode="left", snow_amt=0.32, snow_line=0.42, mist_frac=0.35, mist_alpha_fade=0.45, stroke_amt=0.52,
        ),
    ]

    # --- Act II (境 · 云海雪脊) deep sweeping canyon strips ---
    sw2 = 1660
    assets["a2_m"] = [
        make_mountain_strip(
            sw2, 540, 205,
            build_skyline(sw2, [(0.15, 0.74, 0.18, 1.5), (0.36, 0.68, 0.16, 1.55), (0.56, 0.82, 0.19, 1.42), (0.78, 0.72, 0.18, 1.5), (0.94, 0.62, 0.14, 1.5)], 0.17, 201),
            (72, 102, 118), (102, 134, 148), (138, 168, 180), (222, 236, 242), (164, 188, 198),
            seed=201, light_mode="left", snow_amt=0.76, snow_line=0.68, mist_frac=0.50, mist_alpha_fade=0.92, stroke_amt=0.28,
        ),
        make_mountain_strip(
            sw2, 592, 218,
            build_skyline(sw2, [(0.10, 0.82, 0.17, 1.6), (0.30, 0.94, 0.19, 1.48), (0.64, 0.78, 0.18, 1.58), (0.86, 0.92, 0.20, 1.46)], 0.16, 202),
            (36, 60, 76), (58, 90, 108), (98, 132, 148), (228, 240, 246), (144, 172, 184),
            seed=202, light_mode="left", snow_amt=0.74, snow_line=0.62, mist_frac=0.48, mist_alpha_fade=0.88, stroke_amt=0.42,
        ),
        make_mountain_strip(
            sw2, 650, 265,
            build_skyline(sw2, [(0.06, 0.92, 0.16, 1.62), (0.24, 0.66, 0.14, 1.55), (0.48, 0.88, 0.15, 1.65), (0.74, 0.62, 0.15, 1.55), (0.93, 0.95, 0.16, 1.5)], 0.12, 203),
            (20, 36, 50), (36, 58, 76), (72, 102, 120), (218, 234, 242), (118, 148, 162),
            seed=203, light_mode="left", snow_amt=0.66, snow_line=0.56, mist_frac=0.46, mist_alpha_fade=0.86, stroke_amt=0.48,
        ),
        make_mountain_strip(
            sw2, 710, 355,
            build_skyline(sw2, [(0.14, 0.96, 0.14, 1.58), (0.62, 0.78, 0.12, 1.68), (0.88, 0.94, 0.14, 1.5)], 0.06, 204, base_floor=0.0),
            (12, 22, 32), (24, 40, 54), (48, 74, 92), (194, 216, 228), (94, 126, 142),
            seed=204, light_mode="left", snow_amt=0.50, snow_line=0.48, mist_frac=0.44, mist_alpha_fade=0.85, stroke_amt=0.52,
        ),
    ]

    # --- Act III (秘 · 悬空玉碑) amphitheater mountains + floating jade monoliths ---
    sw3 = 1440
    assets["a3_m"] = [
        make_mountain_strip(
            sw3, 575, 225,
            build_skyline(sw3, [(0.12, 0.88, 0.22, 1.45), (0.30, 0.54, 0.16, 1.5), (0.70, 0.56, 0.16, 1.5), (0.88, 0.90, 0.22, 1.45)], 0.13, 301),
            (28, 66, 70), (48, 98, 100), (76, 142, 138), (184, 228, 224), (96, 152, 148),
            seed=301, light_mode="center", snow_amt=0.56, snow_line=0.58, mist_frac=0.52, mist_alpha_fade=0.92, stroke_amt=0.30,
        ),
        make_mountain_strip(
            sw3, 640, 240,
            build_skyline(sw3, [(0.08, 0.95, 0.21, 1.52), (0.24, 0.62, 0.15, 1.6), (0.76, 0.64, 0.15, 1.6), (0.92, 0.96, 0.21, 1.52)], 0.10, 302, base_floor=0.02),
            (15, 34, 40), (28, 62, 66), (56, 114, 110), (178, 224, 218), (74, 128, 124),
            seed=302, light_mode="center", snow_amt=0.48, snow_line=0.54, mist_frac=0.46, mist_alpha_fade=0.88, stroke_amt=0.46,
        ),
        make_mountain_strip(
            sw3, 718, 395,
            build_skyline(sw3, [(0.05, 0.98, 0.19, 1.45), (0.95, 0.96, 0.19, 1.45)], 0.05, 303, base_floor=0.0),
            (9, 19, 24), (18, 38, 42), (38, 78, 78), (144, 196, 192), (48, 92, 92),
            seed=303, light_mode="center", snow_amt=0.28, snow_line=0.45, mist_frac=0.36, mist_alpha_fade=0.55, stroke_amt=0.54,
        ),
    ]
    assets["mono_hero"] = make_monolith_sprite(224, 430, seed=310, has_gate=True)
    assets["mono_mid_l"] = make_monolith_sprite(148, 315, seed=311, has_gate=False)
    assets["mono_mid_r"] = make_monolith_sprite(136, 290, seed=312, has_gate=False)
    assets["mono_far"] = make_monolith_sprite(86, 185, seed=313, has_gate=False)

    # Orbiting rock shards metadata around monoliths
    sh_rng = np.random.default_rng(319)
    assets["shards"] = [
        (float(sh_rng.uniform(-1.0, 1.0)), float(sh_rng.uniform(-0.8, 0.9)),
         int(sh_rng.integers(4, 11)), int(sh_rng.integers(6, 16)),
         float(sh_rng.uniform(0.0, 6.28)), float(sh_rng.uniform(0.6, 1.4)))
        for _ in range(18)
    ]

    # --- Act IV (锋 · 剑气裂谷) dramatic V-shaped gorge (extra margin for camera shake!) ---
    sw4 = 1520
    assets["a4_m"] = [
        make_mountain_strip(
            sw4, 595, 225,
            build_skyline(sw4, [(0.22, 0.62, 0.16, 1.65), (0.50, 0.86, 0.14, 1.72), (0.78, 0.66, 0.16, 1.62)], 0.14, 401, serration=1.25),
            (28, 44, 62), (46, 70, 92), (82, 116, 140), (192, 218, 236), (72, 102, 124),
            seed=401, light_mode="center", snow_amt=0.62, snow_line=0.60, mist_frac=0.48, mist_alpha_fade=0.90, stroke_amt=0.38,
        ),
        make_mountain_strip(
            sw4, 665, 165,
            build_skyline(sw4, [(0.14, 0.92, 0.24, 1.38), (0.34, 0.44, 0.14, 1.7), (0.66, 0.48, 0.14, 1.7), (0.86, 0.94, 0.24, 1.38)], 0.10, 402, base_floor=0.02, serration=1.3),
            (14, 24, 38), (28, 44, 64), (58, 88, 114), (194, 222, 240), (54, 82, 104),
            seed=402, light_mode="center", snow_amt=0.52, snow_line=0.54, mist_frac=0.42, mist_alpha_fade=0.84, stroke_amt=0.52,
        ),
        make_mountain_strip(
            sw4, 720, 120,
            build_skyline(sw4, [(0.05, 1.00, 0.22, 1.25), (0.95, 1.00, 0.22, 1.25)], 0.04, 403, base_floor=0.0, serration=1.35),
            (8, 13, 21), (16, 26, 39), (34, 54, 74), (156, 188, 210), (34, 54, 72),
            seed=403, light_mode="center", snow_amt=0.34, snow_line=0.46, mist_frac=0.30, mist_alpha_fade=0.40, stroke_amt=0.58,
        ),
    ]

    # Deterministic climax burst sparks & ink splatter streaks
    brng = np.random.default_rng(444)
    assets["burst"] = {
        "ang": brng.uniform(0.0, 2.0 * math.pi, size=84).astype(np.float32),
        "spd": brng.uniform(95.0, 460.0, size=84).astype(np.float32),
        "gold": brng.random(84) > 0.56,
        "r": brng.choice(np.array([1, 2, 2, 3], dtype=np.int32), size=84),
        "ink_u": brng.uniform(0.08, 0.92, size=18).astype(np.float32),
        "ink_side": brng.choice(np.array([-1.0, 1.0], dtype=np.float32), size=18),
        "ink_spd": brng.uniform(60.0, 240.0, size=18).astype(np.float32),
        "ink_len": brng.uniform(16.0, 46.0, size=18).astype(np.float32),
    }

    # --- Act V (悟 · 孤亭守雪) Song-style tranquil left vistas + right cliff pavilion ---
    sw5 = 1420
    assets["a5_m"] = [
        make_mountain_strip(
            sw5, 570, 315,
            build_skyline(sw5, [(0.14, 0.72, 0.22, 1.42), (0.38, 0.84, 0.24, 1.45), (0.62, 0.58, 0.20, 1.5)], 0.14, 501),
            (46, 52, 74), (68, 72, 96), (118, 104, 120), (208, 192, 194), (112, 102, 120),
            seed=501, light_mode="left", snow_amt=0.56, snow_line=0.60, mist_frac=0.54, mist_alpha_fade=0.92, stroke_amt=0.25, make_rim=True,
        ),
        make_mountain_strip(
            sw5, 625, 372,
            build_skyline(sw5, [(0.09, 0.80, 0.20, 1.48), (0.29, 0.64, 0.18, 1.52), (0.52, 0.46, 0.18, 1.48)], 0.12, 502),
            (26, 32, 48), (42, 49, 68), (76, 78, 98), (190, 186, 198), (82, 82, 102),
            seed=502, light_mode="left", snow_amt=0.48, snow_line=0.54, mist_frac=0.48, mist_alpha_fade=0.88, stroke_amt=0.38, make_rim=True,
        ),
        make_mountain_strip(
            sw5, 680, 448,
            build_skyline(sw5, [(0.05, 0.88, 0.18, 1.46), (0.22, 0.52, 0.16, 1.5)], 0.08, 503, base_floor=0.02),
            (15, 20, 31), (26, 33, 48), (46, 54, 72), (160, 168, 186), (56, 62, 80),
            seed=503, light_mode="left", snow_amt=0.36, snow_line=0.46, mist_frac=0.46, mist_alpha_fade=0.82, stroke_amt=0.46, make_rim=True,
        ),
    ]
    assets["pavilion"] = make_pavilion_cliff()

    # --- Act VI (晓 · 金阳破晓) twin crown peaks (双峰夹日) with real-time 日照金山 gold rims ---
    sw6 = 1440
    assets["a6_m"] = [
        make_mountain_strip(
            sw6, 560, 260,
            build_skyline(sw6, [(0.16, 0.72, 0.20, 1.46), (0.40, 0.66, 0.18, 1.5), (0.60, 0.68, 0.18, 1.5), (0.84, 0.76, 0.20, 1.46)], 0.14, 601),
            (82, 64, 76), (118, 86, 86), (176, 128, 100), (242, 214, 178), (212, 158, 114),
            seed=601, light_mode="center", snow_amt=0.72, snow_line=0.66, mist_frac=0.52, mist_alpha_fade=0.92, stroke_amt=0.25, make_rim=True,
        ),
        # Hero twin crown peaks framing exact central notch at x=0.50!
        make_mountain_strip(
            sw6, 605, 222,
            build_skyline(sw6, [(0.10, 0.66, 0.18, 1.5), (0.31, 0.96, 0.19, 1.42), (0.69, 0.98, 0.19, 1.42), (0.90, 0.68, 0.18, 1.5)], 0.10, 602, base_floor=0.08),
            (38, 32, 42), (66, 50, 54), (128, 88, 66), (236, 204, 162), (186, 134, 92),
            seed=602, light_mode="center", snow_amt=0.74, snow_line=0.62, mist_frac=0.46, mist_alpha_fade=0.88, stroke_amt=0.42, make_rim=True,
        ),
        make_mountain_strip(
            sw6, 660, 305,
            build_skyline(sw6, [(0.08, 0.92, 0.20, 1.48), (0.25, 0.56, 0.15, 1.55), (0.75, 0.58, 0.15, 1.55), (0.92, 0.92, 0.20, 1.48)], 0.10, 603, base_floor=0.02),
            (22, 19, 26), (42, 34, 38), (88, 62, 48), (216, 184, 146), (146, 104, 72),
            seed=603, light_mode="center", snow_amt=0.58, snow_line=0.54, mist_frac=0.44, mist_alpha_fade=0.84, stroke_amt=0.48, make_rim=True,
        ),
        make_mountain_strip(
            sw6, 720, 435,
            build_skyline(sw6, [(0.04, 0.98, 0.18, 1.4), (0.96, 0.98, 0.18, 1.4)], 0.05, 604, base_floor=0.0),
            (13, 12, 17), (25, 21, 26), (52, 38, 32), (174, 146, 114), (104, 74, 52),
            seed=604, light_mode="center", snow_amt=0.36, snow_line=0.44, mist_frac=0.35, mist_alpha_fade=0.48, stroke_amt=0.54, make_rim=True,
        ),
    ]
    return assets


# ---------------------------------------------------------------------------
# Reusable subtle scene detail renderers
# ---------------------------------------------------------------------------
def draw_stars(buf: np.ndarray, stars: dict, t: float, opacity: float) -> None:
    if opacity <= 0.02:
        return
    xs, ys, bs, phs, frs = stars["x"], stars["y"], stars["b"], stars["ph"], stars["fr"]
    vals = bs * (np.float32(0.5) + np.float32(0.5) * np.sin(frs * np.float32(t) + phs)) * np.float32(opacity)
    for i in range(len(xs)):
        v = float(vals[i])
        if v < 6.0:
            continue
        x, y = int(xs[i]), int(ys[i])
        c = np.array([v * 0.88, v * 0.94, v], dtype=np.float32)
        buf[y, x] += c
        if v > 95.0:
            c2 = c * np.float32(0.38)
            buf[y, x - 1] += c2
            buf[y, x + 1] += c2
            buf[y - 1, x] += c2
            buf[y + 1, x] += c2


def draw_crane_flock(
    buf: np.ndarray,
    cranes: list[dict],
    t: float,
    specs: list[tuple[float, float, float, float, float, float]],
    alpha: float = 0.85,
) -> None:
    """Each spec: (x0, y0, vx, vy, phase_off, flap_hz)."""
    nf = len(cranes)
    for x0, y0, vx, vy, po, hz in specs:
        x = x0 + vx * t
        y = y0 + vy * t + math.sin(t * 1.4 + po) * 4.5
        if -50 < x < W + 50 and BAR - 20 < y < H - BAR + 20:
            fi = int((t * hz + po) * nf) % nf
            blit_sprite(buf, cranes[fi], x, y, alpha=alpha)


def draw_caption_timed(buf: np.ndarray, cap: dict, t: float, t_in: float, t_out: float, x: float, y: float) -> None:
    if t < t_in or t > t_out:
        return
    fade_in = ss(t_in, t_in + 0.95, t)
    fade_out = 1.0 - ss(t_out - 0.95, t_out, t)
    wipe = ss(t_in, t_in + 1.15, t)
    blit_title_wipe(buf, cap, x, y, alpha=fade_in * fade_out * 0.96, wipe=wipe)


# ---------------------------------------------------------------------------
# Six cinematic act renderers
# ---------------------------------------------------------------------------
def render_act1(buf: np.ndarray, t: float, A: dict) -> None:
    """Act I — 序 · 混沌初开 / 万山之祖 (0.0s - 9.5s)."""
    lt = t - ACT_BOUNDS[0]
    buf[:] = A["sky1"]
    draw_stars(buf, A["stars"], t, opacity=0.72)

    # Pale haloed jade-moon upper left
    glow = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    mx, my = 278.0 + lt * 1.8, 168.0 - lt * 0.6
    add_radial_glow(glow, A["gx"], A["gy"], mx * 0.25, my * 0.25, 42.0, 42.0, rgb3(145, 180, 206), 0.34, 1.35)
    add_radial_glow(glow, A["gx"], A["gy"], mx * 0.25, my * 0.25, 14.0, 14.0, rgb3(222, 236, 246), 0.85, 1.8)
    add_radial_glow(glow, A["gx"], A["gy"], mx * 0.25, my * 0.25, 5.4, 5.4, rgb3(250, 253, 255), 1.95, 3.8)
    add_hdr_glow(buf, glow, blur_r=2.2, scale=2.0)

    m0, m1, m2, m3 = A["a1_m"]
    c_dk = rgb3(84, 106, 124)
    c_lt = rgb3(198, 214, 226)
    c_fdk = rgb3(62, 84, 102)
    c_flt = rgb3(178, 198, 212)

    blit_strip(buf, m0, ox=25.0 + lt * 5.0, dy=math.sin(lt * 0.35) * 1.5)
    blit_cloud(buf, A["cloud_wisp"], ox=lt * 10.0, y0=385.0, col_dark=c_dk, col_light=c_lt, opacity=0.38)
    draw_crane_flock(
        buf, A["cranes"], lt,
        [(160, 248, 28, -2.2, 0.0, 1.6), (122, 260, 27, -2.0, 0.3, 1.55),
         (188, 268, 29, -2.3, 0.7, 1.65), (92, 246, 26, -1.8, 1.1, 1.5),
         (148, 278, 28, -2.1, 1.4, 1.62), (218, 256, 30, -2.4, 0.5, 1.58)],
        alpha=0.72,
    )
    blit_strip(buf, m1, ox=18.0 + lt * 10.5)
    blit_cloud(buf, A["cloud_mid"], ox=320.0 + lt * 18.0, y0=438.0, col_dark=c_dk, col_light=c_lt, opacity=0.64)
    blit_strip(buf, m2, ox=10.0 + lt * 16.5)
    blit_cloud(buf, A["cloud_dense"], ox=110.0 + lt * 26.0, y0=496.0, col_dark=c_fdk, col_light=c_flt, opacity=0.82)
    blit_strip(buf, m3, ox=4.0 + lt * 21.0)
    blit_cloud(buf, A["cloud_wisp"], ox=620.0 + lt * 34.0, y0=535.0, col_dark=c_fdk, col_light=c_lt, opacity=0.45)

    draw_particles(buf, A["stamps"], A["snow_slow"], t, rgb3(228, 238, 248), opacity=0.65)

    # Opening poetic line (1.3s - 4.7s)
    c1 = A["cap1"]
    draw_caption_timed(buf, c1, t, 1.25, 4.75, (W - c1["w"]) * 0.5, 540.0)

    # Grand hero title '昆  仑' + cinnabar seal (4.6s - 9.2s)
    if 4.5 <= t <= 9.6:
        ta = ss(4.6, 5.7, t) * (1.0 - ss(8.35, 9.45, t))
        tw = ss(4.6, 6.0, t)
        ht = A["title_open"]
        hx = (W - ht["w"]) * 0.5
        hy = 194.0 - ss(4.6, 9.2, t) * 8.0
        blit_title_wipe(buf, ht, hx, hy, alpha=ta, wipe=tw)
        sa = ss(5.35, 6.05, t) * (1.0 - ss(8.35, 9.45, t))
        blit_sprite(buf, A["seal"], hx + ht["w"] - 102.0, hy + 114.0, alpha=sa * 0.94)


def render_act2(buf: np.ndarray, t: float, A: dict) -> None:
    """Act II — 境 · 云海雪脊 (9.5s - 19.5s)."""
    lt = t - ACT_BOUNDS[1]
    buf[:] = A["sky2"]

    glow = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    add_radial_glow(glow, A["gx"], A["gy"], 92.0, 52.0, 95.0, 56.0, rgb3(186, 218, 230), 0.28, 1.3)

    m0, m1, m2, m3 = A["a2_m"]
    c_dk1, c_lt1 = rgb3(92, 126, 144), rgb3(218, 234, 242)
    c_dk2, c_lt2 = rgb3(58, 92, 112), rgb3(204, 226, 236)
    c_dk3, c_lt3 = rgb3(38, 66, 86), rgb3(184, 212, 224)

    bob = math.sin(lt * 0.65) * 4.0
    blit_strip(buf, m0, ox=10.0 + lt * 9.0, dy=bob * 0.3)
    blit_cloud(buf, A["cloud_wisp"], ox=lt * 22.0, y0=320.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.40)
    blit_strip(buf, m1, ox=14.0 + lt * 18.0, dy=bob * 0.5)
    blit_cloud(buf, A["cloud_mid"], ox=200.0 + lt * 36.0, y0=400.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.68)
    blit_strip(buf, m2, ox=18.0 + lt * 28.0, dy=bob * 0.8)
    # High-altitude spindrift snow veil
    blit_cloud(buf, A["cloud_wisp"], ox=500.0 + lt * 58.0, y0=258.0, col_dark=rgb3(156, 186, 200), col_light=rgb3(236, 246, 252), opacity=0.22)
    blit_cloud(buf, A["cloud_dense"], ox=440.0 + lt * 52.0, y0=465.0, col_dark=c_dk2, col_light=c_lt2, opacity=0.80)
    blit_strip(buf, m3, ox=12.0 + lt * 37.5, dy=bob)
    blit_cloud(buf, A["cloud_mid"], ox=780.0 + lt * 68.0, y0=520.0, col_dark=c_dk3, col_light=c_lt3, opacity=0.72)

    # Beckoning jade spirit-wisp trail weaving gracefully across the snow canyon
    if 1.4 <= lt <= 9.6:
        core_im = Image.new("RGB", (HALF_W, HALF_H), (0, 0, 0))
        glow_im = Image.new("RGB", (GLOW_W, GLOW_H), (0, 0, 0))
        sparks: list = []
        prog = (lt - 1.4) / 6.4

        def wisp_fn(u):
            x = np.float32(-30.0) + u * np.float32(1340.0)
            y = np.float32(418.0) - u * np.float32(72.0) + np.sin(u * np.float32(11.0) - np.float32(0.8)) * np.float32(58.0)
            return x, y

        draw_sword_ribbon(
            ImageDraw.Draw(core_im), ImageDraw.Draw(glow_im), sparks,
            wisp_fn, prog=prog, tail_len=0.30, max_w=7.5,
            aura_rgb=(86, 232, 204), core_rgb=(235, 255, 250), alpha=0.82, seed=22, n_pts=42, star_tip=True,
        )
        glow += np.asarray(glow_im, dtype=np.float32) * np.float32(1.4)
        composite_half_layer(buf, core_im, gain=0.85)
        stamp_sparks(buf, A["stamps"], sparks)

    add_hdr_glow(buf, glow, blur_r=4.2, scale=2.0)
    draw_particles(buf, A["stamps"], A["snow_fast"], t, rgb3(228, 240, 248), opacity=0.76)

    c2 = A["cap2"]
    draw_caption_timed(buf, c2, t, 11.1, 17.9, (W - c2["w"]) * 0.5, 566.0)


def render_act3(buf: np.ndarray, t: float, A: dict) -> None:
    """Act III — 秘 · 悬空玉碑 (19.5s - 30.5s)."""
    lt = t - ACT_BOUNDS[2]
    buf[:] = A["sky3"]
    gx, gy = A["gx"], A["gy"]

    # Ethereal celestial light shafts pouring from above into the jade chasm
    glow = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    ang = np.arctan2(gy + np.float32(55.0), gx - np.float32(160.0))
    shafts = (
        np.power(np.float32(0.5) + np.float32(0.5) * np.sin(ang * np.float32(16.0) + np.float32(lt * 0.25)), np.float32(2.4))
        * np.exp(-((gx - np.float32(160.0)) / np.float32(105.0)) ** 2)
        * (np.float32(1.0) - ss_np(75.0, 175.0, gy))
    )
    glow += shafts[:, :, None] * rgb3(108, 224, 204) * np.float32(0.42)
    add_radial_glow(glow, gx, gy, 160.0, 74.0, 72.0, 62.0, rgb3(82, 224, 192), 0.36, 1.35)

    m0, m1, m2 = A["a3_m"]
    c_dk1, c_lt1 = rgb3(38, 92, 92), rgb3(144, 214, 204)
    c_dk2, c_lt2 = rgb3(20, 56, 62), rgb3(114, 192, 182)
    pan = lt * 6.5

    blit_strip(buf, m0, ox=36.0 + pan * 0.6)
    blit_cloud(buf, A["cloud_wisp"], ox=lt * 12.0, y0=365.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.46)

    # Distant floating jade monoliths tucked into back valley mist
    mf = A["mono_far"]
    for fx, fy, ph in ((408.0 - pan * 0.4, 218.0, 0.4), (792.0 - pan * 0.4, 206.0, 2.1)):
        by = fy + math.sin(lt * 0.72 + ph) * 8.0
        blit_sprite(buf, mf, fx, by, alpha=0.68)
        blit_add(buf, mf["rune_rgb"], fx, by, gain=0.42 + 0.18 * math.sin(lt * 1.9 + ph))

    blit_cloud(buf, A["cloud_mid"], ox=240.0 + lt * 20.0, y0=432.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.64)
    blit_strip(buf, m1, ox=22.0 + pan * 1.1)

    # Tiny distant soaring cranes near floating sanctuary for mythic scale
    draw_crane_flock(
        buf, A["cranes"], lt,
        [(460, 174, 17, -0.8, 0.2, 1.5), (426, 190, 16, -0.6, 0.7, 1.48), (488, 188, 18, -0.9, 1.1, 1.55)],
        alpha=0.62,
    )

    # Flanking midground jade monoliths
    ml, mr = A["mono_mid_l"], A["mono_mid_r"]
    pulse_l = 0.72 + 0.36 * math.sin(lt * 2.1 + 1.1)
    pulse_r = 0.72 + 0.36 * math.sin(lt * 2.1 + 2.8)
    lx, ly = 216.0 - pan * 0.9, 198.0 + math.sin(lt * 0.85 + 1.2) * 11.0
    rx, ry = 928.0 - pan * 0.9, 212.0 + math.sin(lt * 0.78 + 2.9) * 12.0
    blit_sprite(buf, ml, lx, ly)
    blit_add(buf, ml["rune_rgb"], lx, ly, gain=pulse_l)
    blit_sprite(buf, mr, rx, ry)
    blit_add(buf, mr["rune_rgb"], rx, ry, gain=pulse_r)
    add_radial_glow(glow, gx, gy, (lx + ml["w"] * 0.5) * 0.25, (ly + ml["h"] * 0.44) * 0.25, 24.0, 38.0, rgb3(70, 236, 198), 0.28 * pulse_l, 1.5)
    add_radial_glow(glow, gx, gy, (rx + mr["w"] * 0.5) * 0.25, (ry + mr["h"] * 0.44) * 0.25, 22.0, 36.0, rgb3(70, 236, 198), 0.28 * pulse_r, 1.5)

    # Colossal central hero jade monolith (with stone archway & pine!)
    mh = A["mono_hero"]
    hx = (W - mh["w"]) * 0.5 - pan * 0.35
    hy = 122.0 + math.sin(lt * 0.68) * 10.5
    pulse_h = 0.80 + 0.40 * math.sin(lt * 2.05)
    add_radial_glow(glow, gx, gy, (hx + mh["w"] * 0.5) * 0.25, (hy + mh["h"] * 0.46) * 0.25, 36.0, 56.0, rgb3(78, 246, 206), 0.38 * pulse_h, 1.45)
    blit_sprite(buf, mh, hx, hy)
    blit_add(buf, mh["rune_rgb"], hx, hy, gain=pulse_h * 1.15)

    # Shimmering animated falling waterfall vapor highlights & orbiting rock shards
    hc_x, hc_y = hx + mh["w"] * 0.5, hy + mh["h"] * 0.52
    for ox_s, oy_s, sw_s, sh_s, ph_s, spd_s in A["shards"]:
        sx = int(round(hc_x + ox_s * 175.0 + math.sin(lt * 0.45 * spd_s + ph_s) * 10.0))
        sy = int(round(hc_y + oy_s * 165.0 + math.cos(lt * 1.15 * spd_s + ph_s) * 14.0))
        if abs(ox_s) < 0.45 and abs(oy_s) < 0.45:
            continue
        x0, x1 = max(0, sx), min(W, sx + sw_s)
        y0, y1 = max(BAR, sy), min(H - BAR, sy + sh_s)
        if x1 > x0 and y1 > y0:
            buf[y0:y1, x0:x1] = buf[y0:y1, x0:x1] * np.float32(0.18) + rgb3(22, 46, 52) * np.float32(0.82)
            # Jade lit edge pixel strip
            buf[y0:y0 + 1, x0:x1] += rgb3(75, 198, 174) * np.float32(0.45)

    blit_cloud(buf, A["cloud_dense"], ox=520.0 + lt * 28.0, y0=492.0, col_dark=c_dk2, col_light=c_lt2, opacity=0.80)
    blit_strip(buf, m2, ox=16.0 + pan * 1.6)
    blit_cloud(buf, A["cloud_wisp"], ox=80.0 + lt * 38.0, y0=542.0, col_dark=c_dk2, col_light=c_lt1, opacity=0.38)

    draw_particles(buf, A["stamps"], A["jade_motes"], t, rgb3(120, 252, 218), opacity=0.88, glow=glow, glow_gain=1.55)
    add_hdr_glow(buf, glow, blur_r=4.6, scale=2.2)

    c3 = A["cap3"]
    draw_caption_timed(buf, c3, t, 21.3, 28.9, (W - c3["w"]) * 0.5, 566.0)


def render_act4(buf: np.ndarray, t: float, A: dict) -> None:
    """Act IV — 锋 · 剑气裂谷 (30.5s - 41.5s) — dramatic interleaved sword-light trails."""
    lt = t - ACT_BOUNDS[3]
    buf[:] = A["sky4"]

    # Damped camera impact shake right on the grand cleave (t = 37.38s)
    dt_hit = t - 37.42
    shk_x = shk_y = 0.0
    if 0.0 <= dt_hit < 1.35:
        env = math.exp(-dt_hit * 4.8)
        shk_x = math.sin(dt_hit * 47.0) * 11.5 * env
        shk_y = math.cos(dt_hit * 39.0) * 8.5 * env

    m0, m1, m2 = A["a4_m"]
    c_dk1, c_lt1 = rgb3(34, 56, 76), rgb3(132, 168, 192)
    c_dk2, c_lt2 = rgb3(18, 32, 48), rgb3(102, 138, 164)

    base_ox = 60.0 + lt * 7.5
    blit_strip(buf, m0, ox=base_ox * 0.8 + shk_x * 0.4, dy=shk_y * 0.35)
    blit_cloud(buf, A["cloud_wisp"], ox=lt * 34.0, y0=368.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.45)

    # --- Mid-depth sword-light passes (WEAVING BEHIND foreground cliffs!) ---
    glow_bg = Image.new("RGB", (GLOW_W, GLOW_H), (0, 0, 0))
    core_bg = Image.new("RGB", (HALF_W, HALF_H), (0, 0, 0))
    gdb, cdb = ImageDraw.Draw(glow_bg), ImageDraw.Draw(core_bg)
    sparks_bg: list = []

    # Pass 1 (31.1s): jade-cyan arc slicing deep across the chasm
    draw_sword_ribbon(
        cdb, gdb, sparks_bg,
        lambda u: eval_cubic((-30, 190), (360, 520), (880, 440), (1320, 150), u),
        prog=(t - 31.05) / 1.18, tail_len=0.58, max_w=17.0,
        aura_rgb=(58, 232, 224), alpha=0.98, seed=41,
    )
    # Pass 2 (32.3s): ice-blue counter-slash right-to-left
    draw_sword_ribbon(
        cdb, gdb, sparks_bg,
        lambda u: eval_cubic((1320, 235), (840, 420), (410, 225), (-40, 465), u),
        prog=(t - 32.28) / 1.12, tail_len=0.55, max_w=16.0,
        aura_rgb=(88, 196, 255), alpha=0.96, seed=42,
    )
    # Pass 5a (35.8s): 万剑归宗 — 6 ascending blades converging to apex halo (640, 196)!
    apex = (640.0, 196.0)
    array_starts = [
        (80, 570, 220, 320, 0.00, (70, 226, 255)),
        (1200, 570, 1060, 320, 0.08, (70, 226, 255)),
        (190, 620, 340, 410, 0.16, (92, 244, 210)),
        (1090, 620, 940, 410, 0.24, (92, 244, 210)),
        (330, 640, 440, 390, 0.32, (255, 212, 112)),
        (950, 640, 840, 390, 0.40, (255, 212, 112)),
    ]
    for si, (sx0, sy0, cx1, cy1, delay, acol) in enumerate(array_starts):
        p_arr = (t - (35.65 + delay)) / 1.10
        draw_sword_ribbon(
            cdb, gdb, sparks_bg,
            lambda u, x0=sx0, y0=sy0, c1=cx1, c2=cy1: eval_cubic((x0, y0), (c1, c2), (apex[0] + (x0 - 640) * 0.2, 280), apex, u),
            prog=p_arr, tail_len=0.52, max_w=10.5, aura_rgb=acol, alpha=0.92, seed=50 + si, n_pts=34,
        )

    # Ancient geometric sword-formation halo (剑阵光轮) at apex (36.0s - 38.0s)
    if 35.95 <= t <= 38.05:
        ha = ss(35.95, 36.65, t) * (1.0 - ss(37.42, 38.02, t))
        hr = (34.0 + ss(35.95, 37.35, t) * 58.0) * 0.5
        hx_h, hy_h = apex[0] * 0.5, apex[1] * 0.5
        col_h = (int(130 * ha), int(238 * ha), int(255 * ha))
        col_g = (int(255 * ha), int(214 * ha), int(120 * ha))
        cdb.ellipse([hx_h - hr, hy_h - hr, hx_h + hr, hy_h + hr], outline=col_h, width=2)
        cdb.ellipse([hx_h - hr * 0.68, hy_h - hr * 0.68, hx_h + hr * 0.68, hy_h + hr * 0.68], outline=col_g, width=1)
        for k in range(8):
            a_r = k * (math.pi / 4.0) + lt * 1.45
            cdb.line([
                (hx_h + math.cos(a_r) * hr * 0.68, hy_h + math.sin(a_r) * hr * 0.68),
                (hx_h + math.cos(a_r) * hr * 1.24, hy_h + math.sin(a_r) * hr * 1.24),
            ], fill=col_h, width=1)
        gr = hr * 0.5
        gdb.ellipse([apex[0] * 0.25 - gr, apex[1] * 0.25 - gr, apex[0] * 0.25 + gr, apex[1] * 0.25 + gr], outline=col_g, width=2)

    blit_strip(buf, m1, ox=base_ox * 1.15 + shk_x * 0.7, dy=shk_y * 0.65)
    add_hdr_glow(buf, np.asarray(glow_bg, dtype=np.float32) * np.float32(1.9), blur_r=4.2, scale=2.2)
    composite_half_layer(buf, core_bg, gain=0.95)
    stamp_sparks(buf, A["stamps"], sparks_bg)

    blit_cloud(buf, A["cloud_mid"], ox=180.0 + lt * 54.0, y0=452.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.72)
    blit_strip(buf, m2, ox=base_ox * 1.45 + shk_x, dy=shk_y)
    blit_cloud(buf, A["cloud_dense"], ox=520.0 + lt * 72.0, y0=530.0, col_dark=c_dk2, col_light=c_lt2, opacity=0.78)

    # --- Foreground hero sword-light ribbons (IN FRONT of canyon walls!) ---
    glow_fg = Image.new("RGB", (GLOW_W, GLOW_H), (0, 0, 0))
    core_fg = Image.new("RGB", (HALF_W, HALF_H), (0, 0, 0))
    gdf, cdf = ImageDraw.Draw(glow_fg), ImageDraw.Draw(core_fg)
    sparks_fg: list = []

    # Pass 3 & 4 (33.6s): Twin braided frost-cyan & astral-gold spiral dragons!
    def braid_curve(u, sign):
        bx, by = eval_cubic((-40, 560), (420, 420), (860, 260), (1330, 125), u)
        swirl = np.sin(u * np.float32(15.0) + np.float32(sign * math.pi)) * np.float32(46.0) * np.sin(u * np.float32(math.pi))
        return bx - swirl * np.float32(0.32), by + swirl

    draw_sword_ribbon(
        cdf, gdf, sparks_fg, lambda u: braid_curve(u, 0.0),
        prog=(t - 33.58) / 1.48, tail_len=0.56, max_w=19.0,
        aura_rgb=(64, 224, 255), alpha=1.0, seed=43, n_pts=52,
    )
    draw_sword_ribbon(
        cdf, gdf, sparks_fg, lambda u: braid_curve(u, 1.0),
        prog=(t - 33.72) / 1.48, tail_len=0.54, max_w=16.5,
        aura_rgb=(255, 206, 102), core_rgb=(255, 252, 236), alpha=0.98, seed=44, n_pts=52,
    )

    # Pass 5b (37.26s): COLOSSAL DIAGONAL GRAND CLEAVE!
    draw_sword_ribbon(
        cdf, gdf, sparks_fg,
        lambda u: eval_cubic((1140, 55), (820, 215), (490, 415), (120, 665), u),
        prog=(t - 37.24) / 0.62, tail_len=0.92, max_w=34.0,
        aura_rgb=(255, 216, 122), core_rgb=(255, 255, 248), alpha=1.0, seed=45, n_pts=48,
    )
    draw_sword_ribbon(
        cdf, gdf, sparks_fg,
        lambda u: eval_cubic((1160, 72), (835, 232), (505, 432), (140, 678), u),
        prog=(t - 37.28) / 0.72, tail_len=0.88, max_w=24.0,
        aura_rgb=(78, 238, 255), alpha=0.92, seed=46, n_pts=48, star_tip=False,
    )

    # Expanding elliptical shockwave ring + burst sparks + calligraphic ink splatter!
    if 0.0 <= dt_hit <= 1.95:
        u_sh = dt_hit / 1.95
        sa = (1.0 - ss(0.0, 1.0, u_sh)) ** 1.4
        rx_s = (24.0 + (u_sh ** 0.58) * 520.0) * 0.5
        ry_s = rx_s * 0.36
        cx_s, cy_s = 635.0 * 0.5, 345.0 * 0.5
        sc_c = (int(165 * sa), int(242 * sa), int(255 * sa))
        sc_g = (int(255 * sa), int(222 * sa), int(142 * sa))
        cdf.ellipse([cx_s - rx_s, cy_s - ry_s, cx_s + rx_s, cy_s + ry_s], outline=sc_c, width=max(1, int(4 * sa)))
        gdf.ellipse([cx_s * 0.5 - rx_s * 0.5, cy_s * 0.5 - ry_s * 0.5, cx_s * 0.5 + rx_s * 0.5, cy_s * 0.5 + ry_s * 0.5], outline=sc_g, width=2)

        # Calligraphic flung dark sumi-e ink droplets along the cleave
        bd = A["burst"]
        ink_a = (1.0 - ss(0.25, 1.85, dt_hit)) * 0.65
        if ink_a > 0.04:
            for k in range(len(bd["ink_u"])):
                iu = float(bd["ink_u"][k])
                bx_i = 1100.0 - iu * 940.0
                by_i = 85.0 + iu * 540.0
                sd = float(bd["ink_side"][k])
                dist_i = dt_hit * float(bd["ink_spd"][k])
                ix0 = int(bx_i + sd * 0.52 * dist_i)
                iy0 = int(by_i + sd * 0.84 * dist_i)
                x0, x1 = max(0, ix0 - 3), min(W, ix0 + 4)
                y0, y1 = max(BAR, iy0 - 2), min(H - BAR, iy0 + 3)
                if x1 > x0 and y1 > y0:
                    buf[y0:y1, x0:x1] *= np.float32(1.0 - ink_a)

        # Glowing exploding sparks streaming outward
        for k in range(len(bd["ang"])):
            dist_k = (dt_hit ** 0.72) * float(bd["spd"][k])
            px_k = 635.0 + math.cos(float(bd["ang"][k])) * dist_k
            py_k = 345.0 + math.sin(float(bd["ang"][k])) * dist_k * 0.72 + dt_hit * dt_hit * 48.0
            ck = (255.0, 212.0, 118.0) if bd["gold"][k] else (88.0, 236.0, 255.0)
            sparks_fg.append((px_k, py_k, sa * 0.95, ck))

    # Pass 6 (38.8s): graceful fading pale-gold lingering ribbon exiting upper right
    draw_sword_ribbon(
        cdf, gdf, sparks_fg,
        lambda u: eval_cubic((180, 495), (560, 390), (880, 215), (1320, 115), u),
        prog=(t - 38.78) / 1.55, tail_len=0.52, max_w=12.0,
        aura_rgb=(246, 208, 128), core_rgb=(255, 252, 240), alpha=0.86, seed=47,
    )

    glow_arr = np.asarray(glow_fg, dtype=np.float32) * np.float32(2.35)
    add_hdr_glow(buf, glow_arr, blur_r=4.8, scale=2.6)
    composite_half_layer(buf, core_fg, gain=1.08)
    stamp_sparks(buf, A["stamps"], sparks_fg)

    # Brief atmospheric cleave flash
    if 0.0 <= dt_hit < 0.75:
        fl = math.exp(-dt_hit * 7.2) * 0.42
        buf += rgb3(210, 242, 255) * np.float32(fl)

    draw_particles(buf, A["stamps"], A["snow_fast"], t, rgb3(198, 228, 246), opacity=0.58)

    c4 = A["cap4"]
    draw_caption_timed(buf, c4, t, 31.8, 39.9, (W - c4["w"]) * 0.5, 566.0)


def render_act5(buf: np.ndarray, t: float, A: dict) -> None:
    """Act V — 悟 · 孤亭守雪 (41.5s - 50.0s) — Song-style lone pavilion silhouette."""
    lt = t - ACT_BOUNDS[4]
    warm = ss(0.0, 8.5, lt)
    buf[:] = A["sky5_a"] * np.float32(1.0 - warm) + A["sky5_b"] * np.float32(warm)
    draw_stars(buf, A["stars"], t, opacity=0.68 * (1.0 - warm * 0.82))

    # First blush of pre-dawn amber along distant left horizon
    glow = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    add_radial_glow(
        glow, A["gx"], A["gy"], 68.0, 122.0, 118.0, 58.0,
        rgb3(246, 152, 92), strength=0.14 + 0.44 * warm, power=1.35,
    )

    m0, m1, m2 = A["a5_m"]
    rim_c = rgb3(248, 168, 108)
    c_dk1 = mix_rgb(rgb3(52, 58, 82), rgb3(124, 96, 104), warm)
    c_lt1 = mix_rgb(rgb3(122, 126, 152), rgb3(228, 174, 144), warm)
    c_dk2 = mix_rgb(rgb3(30, 36, 54), rgb3(78, 66, 78), warm)
    c_lt2 = mix_rgb(rgb3(92, 98, 124), rgb3(186, 142, 124), warm)

    pan = lt * 4.2
    blit_strip(buf, m0, ox=12.0 + pan * 0.4, rim_col=rim_c, rim_gain=0.16 + 0.42 * warm)
    draw_crane_flock(
        buf, A["cranes"], lt,
        [(460, 248, -16, -2.5, 0.2, 1.38), (496, 260, -15, -2.3, 0.7, 1.35)],
        alpha=0.72,
    )
    blit_cloud(buf, A["cloud_wisp"], ox=180.0 - lt * 8.0, y0=382.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.45)
    blit_strip(buf, m1, ox=18.0 + pan * 0.75, rim_col=rim_c, rim_gain=0.12 + 0.34 * warm)
    blit_cloud(buf, A["cloud_mid"], ox=420.0 - lt * 14.0, y0=452.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.68)
    blit_strip(buf, m2, ox=20.0 + pan * 1.05, rim_col=rim_c, rim_gain=0.08 + 0.22 * warm)
    blit_cloud(buf, A["cloud_dense"], ox=90.0 - lt * 20.0, y0=516.0, col_dark=c_dk2, col_light=c_lt2, opacity=0.80)

    # Hero right-foreground cliff promontory, two-tier pavilion & lone swordsman
    pav = A["pavilion"]
    px = 638.0 - lt * 3.8  # stays >= 604; 604 + 680 = 1284 > W (zero right gap!)
    py = 210.0
    flicker = 0.88 + 0.08 * math.sin(lt * 5.7) + 0.05 * math.sin(lt * 11.3 + 0.9)

    # Inner pavilion lantern warm glow (behind silhouette pillars!)
    in_lx, in_ly = px + 392.0, py + 206.0
    add_radial_glow(glow, A["gx"], A["gy"], in_lx * 0.25, in_ly * 0.25, 22.0, 18.0, rgb3(255, 138, 48), 0.75 * flicker, 1.55)
    add_hdr_glow(buf, glow, blur_r=4.2, scale=2.0)

    blit_sprite(buf, pav, px, py)
    blit_add(buf, pav["warm_rim"], px, py, gain=flicker)

    # Dynamic animated swaying hanging eave lantern + fluttering swordsman scarf!
    sway = math.sin(lt * 1.95) * 4.2
    anchor_x, anchor_y = px + 278.0, py + 187.0
    lan_x, lan_y = anchor_x + sway, anchor_y + 19.0
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    # Outer lantern cord + vermilion-gold lantern body + tassel
    od.line([(anchor_x, anchor_y), (lan_x, lan_y - 7)], fill=(20, 18, 22, 235), width=1)
    od.ellipse([lan_x - 5.5, lan_y - 7.5, lan_x + 5.5, lan_y + 7.5], fill=(248, 124, 42, 250))
    od.ellipse([lan_x - 3.0, lan_y - 4.5, lan_x + 3.0, lan_y + 4.5], fill=(255, 224, 146, 255))
    od.line([(lan_x, lan_y + 7.5), (lan_x + sway * 0.35, lan_y + 15.0)], fill=(182, 46, 30, 225), width=1)
    # Inner pavilion lantern
    od.ellipse([in_lx - 4.5, in_ly - 6.0, in_lx + 4.5, in_ly + 6.0], fill=(255, 164, 74, 240))
    od.ellipse([in_lx - 2.2, in_ly - 3.2, in_lx + 2.2, in_ly + 3.2], fill=(255, 238, 178, 255))

    # Fluttering dark ink silk scarf ribbons streaming leftward from swordsman
    sx0, sy0 = px + 174.0, py + 218.0
    for r_i, (rlen, amp, ph, w_px) in enumerate([(44.0, 5.5, 0.0, 3), (34.0, 4.2, 1.3, 2)]):
        rpts = []
        for k in range(10):
            u = k / 9.0
            rx = sx0 - u * rlen
            ry = sy0 + r_i * 2.0 + math.sin(u * 6.2 - lt * 4.4 + ph) * amp * u + u * u * 6.0
            rpts.append((rx, ry))
        od.line(rpts, fill=(14, 18, 27, 235), width=w_px)
    # Faint jade glint on sword hilt
    jg = 0.55 + 0.45 * math.sin(lt * 2.8)
    hx_g, hy_g = px + 188.0, py + 210.0
    od.ellipse([hx_g - 2.0, hy_g - 2.0, hx_g + 2.0, hy_g + 2.0], fill=(128, 246, 224, int(195 * jg)))
    blit_sprite(buf, rgba_to_sprite(ov), 0, 0)

    # Warm foreground bloom from swaying lantern
    glow2 = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    add_radial_glow(glow2, A["gx"], A["gy"], lan_x * 0.25, lan_y * 0.25, 20.0, 20.0, rgb3(255, 128, 42), 0.72 * flicker, 1.45)
    add_radial_glow(glow2, A["gx"], A["gy"], lan_x * 0.25, lan_y * 0.25, 6.0, 6.0, rgb3(255, 220, 138), 1.05 * flicker, 2.2)
    add_hdr_glow(buf, glow2, blur_r=3.2, scale=2.0)

    # Gentle snow catching warm amber lantern light nearby!
    draw_particles(
        buf, A["stamps"], A["snow_slow"], t, rgb3(218, 226, 240), opacity=0.72,
        warm_point=(lan_x, lan_y, 210.0, rgb3(255, 188, 108)),
    )

    c5 = A["cap5"]
    draw_caption_timed(buf, c5, t, 42.9, 48.8, 120.0, 560.0)


def render_act6(buf: np.ndarray, t: float, A: dict) -> None:
    """Act VI — 晓 · 金阳破晓 (50.0s - 60.0s) — golden sunrise & skyline-occluded god-rays."""
    lt = t - ACT_BOUNDS[5]
    rise = ss(0.0, 7.6, lt)
    buf[:] = A["sky6_a"] * np.float32(1.0 - rise) + A["sky6_b"] * np.float32(rise)
    gx, gy = A["gx"], A["gy"]

    # Sun ascends gracefully through the central twin-peak Kunlun notch!
    sx_g = 160.0
    sy_g = 114.0 - rise * 48.0  # screen y: 456 -> 264

    # Solar disc & inner corona BEHIND central crown peaks
    sun_back = np.zeros((GLOW_H, GLOW_W, 3), dtype=np.float32)
    add_radial_glow(sun_back, gx, gy, sx_g, sy_g, 88.0, 58.0, rgb3(255, 154, 62), 0.55 + 0.35 * rise, 1.3)
    add_radial_glow(sun_back, gx, gy, sx_g, sy_g, 28.0, 28.0, rgb3(255, 214, 120), 1.05 + 0.45 * rise, 1.65)
    add_radial_glow(sun_back, gx, gy, sx_g, sy_g, 11.2, 11.2, rgb3(255, 250, 224), 2.40, 3.6)
    add_hdr_glow(buf, sun_back, blur_r=2.4, scale=2.6)

    m0, m1, m2, m3 = A["a6_m"]
    rim_gold = rgb3(255, 192, 82)
    g_pow = 0.22 + 0.96 * rise
    pan = lt * 4.5
    ox1 = 80.0 - pan * 0.5  # centered twin crown peaks (sw6=1440, 80 centers x=0.50!)

    blit_strip(buf, m0, ox=80.0 - pan * 0.25, rim_col=rim_gold, rim_gain=g_pow * 0.65)

    # Subtle distant jade monolith silhouettes catching golden dawn light (world continuity!)
    mf = A["mono_far"]
    for fx, fy, ph in ((244.0, 234.0, 0.5), (956.0, 224.0, 1.9)):
        by = fy + math.sin(lt * 0.6 + ph) * 6.0
        blit_sprite(buf, mf, fx, by, alpha=0.40)
        blit_add(buf, mf["rune_rgb"] * rgb3(1.15, 0.85, 0.45), fx, by, gain=0.22 * (0.5 + 0.5 * rise))

    blit_strip(buf, m1, ox=ox1, rim_col=rim_gold, rim_gain=g_pow * 1.12)

    # --- Real-time skyline-occluded volumetric crepuscular god-rays! ---
    ix1 = int(clamp(ox1, 0.0, float(m1["sw"] - W - 1)))
    sky_g = m1["skyline"][ix1:ix1 + W:4] * np.float32(0.25)  # shape (320,)
    dx_g = gx - np.float32(sx_g)
    dy_g = gy - np.float32(sy_g)
    dist = np.hypot(dx_g, dy_g)
    ang = np.arctan2(dy_g, dx_g)

    vis = np.ones((GLOW_H, GLOW_W), dtype=np.float32)
    for frac in (0.20, 0.40, 0.60, 0.78, 0.92):
        f32 = np.float32(frac)
        px_i = np.clip((np.float32(sx_g) + dx_g * f32).astype(np.int32), 0, GLOW_W - 1)
        py_f = np.float32(sy_g) + dy_g * f32
        vis *= np.clip((sky_g[px_i] - py_f + np.float32(2.6)) * np.float32(0.20), 0.16, 1.0)

    beams = (
        np.float32(0.46)
        + np.float32(0.42) * np.power(np.float32(0.5) + np.float32(0.5) * np.sin(ang * np.float32(11.0) + np.float32(lt * 0.28)), np.float32(2.2))
        + np.float32(0.32) * np.power(np.float32(0.5) + np.float32(0.5) * np.sin(ang * np.float32(19.0) - np.float32(lt * 0.19 + 1.2)), np.float32(3.0))
    )
    rad_dec = np.exp(-dist / np.float32(82.0 + 72.0 * rise))
    ray_field = vis * beams * rad_dec * np.float32(0.58 + 0.56 * rise)
    rays_rgb = ray_field[:, :, None] * rgb3(255, 198, 108)

    # Subtle horizontal warm anamorphic lens streak peaking as sun breaches the notch
    breach = math.exp(-((rise - 0.52) / 0.36) ** 2)
    flare = np.exp(-np.abs(dy_g) / np.float32(2.8)) * np.exp(-np.abs(dx_g) / np.float32(118.0)) * np.float32(0.65 * breach + 0.22 * rise)
    rays_rgb += flare[:, :, None] * rgb3(255, 224, 152)

    c_dk1 = mix_rgb(rgb3(106, 76, 72), rgb3(186, 126, 78), rise)
    c_lt1 = mix_rgb(rgb3(222, 166, 118), rgb3(255, 232, 174), rise)
    c_dk2 = mix_rgb(rgb3(68, 48, 50), rgb3(136, 88, 58), rise)
    c_lt2 = mix_rgb(rgb3(196, 138, 94), rgb3(252, 212, 144), rise)

    blit_cloud(buf, A["cloud_mid"], ox=140.0 + lt * 16.0, y0=426.0, col_dark=c_dk1, col_light=c_lt1, opacity=0.68)
    draw_crane_flock(
        buf, A["cranes"], lt,
        [(280, 226, 26, -2.0, 0.1, 1.55), (242, 238, 25, -1.9, 0.5, 1.5),
         (312, 240, 27, -2.1, 0.9, 1.6), (344, 224, 28, -2.3, 1.2, 1.58),
         (214, 226, 24, -1.8, 0.3, 1.52), (372, 236, 27, -2.0, 0.8, 1.56)],
        alpha=0.78,
    )
    blit_strip(buf, m2, ox=80.0 - pan * 0.9, rim_col=rim_gold, rim_gain=g_pow * 0.92)
    blit_cloud(buf, A["cloud_dense"], ox=420.0 + lt * 24.0, y0=488.0, col_dark=c_dk2, col_light=c_lt2, opacity=0.82)
    blit_strip(buf, m3, ox=80.0 - pan * 1.3, rim_col=rim_gold, rim_gain=g_pow * 0.55)
    blit_cloud(buf, A["cloud_wisp"], ox=760.0 + lt * 32.0, y0=534.0, col_dark=c_dk2, col_light=c_lt1, opacity=0.40)

    # Overlay golden dust motes & volumetric god-rays wrapping softly across the ridges!
    draw_particles(buf, A["stamps"], A["gold_motes"], t, rgb3(255, 228, 152), opacity=0.45 + 0.50 * rise, glow=rays_rgb, glow_gain=1.1)
    add_hdr_glow(buf, rays_rgb, blur_r=3.2, scale=2.4)

    # Grand finale title card (52.9s - 58.9s)
    if 52.8 <= t <= 59.4:
        ta = ss(52.9, 54.1, t) * (1.0 - ss(58.0, 59.1, t))
        tw = ss(52.9, 54.4, t)
        ht = A["title_end"]
        hx = (W - ht["w"]) * 0.5
        hy = 128.0 - ss(52.9, 58.8, t) * 7.0
        blit_title_wipe(buf, ht, hx, hy, alpha=ta, wipe=tw)
        sa = ss(53.75, 54.45, t) * (1.0 - ss(58.0, 59.1, t))
        blit_sprite(buf, A["seal"], hx + ht["w"] - 102.0, hy + 116.0, alpha=sa * 0.96)

    c6 = A["cap6"]
    draw_caption_timed(buf, c6, t, 53.9, 58.9, (W - c6["w"]) * 0.5, 514.0)
    cr = A["credit"]
    draw_caption_timed(buf, cr, t, 54.7, 58.7, (W - cr["w"]) * 0.5, 594.0)


ACT_FUNCS = (render_act1, render_act2, render_act3, render_act4, render_act5, render_act6)


# ---------------------------------------------------------------------------
# Main render pipeline (raw RGB24 piped directly to ffmpeg stdin)
# ---------------------------------------------------------------------------
def find_ffmpeg() -> str:
    preferred = Path("/opt/homebrew/bin/ffmpeg")
    if preferred.exists():
        return str(preferred)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("ffmpeg not found at /opt/homebrew/bin/ffmpeg or in PATH")


def main() -> None:
    t_start = time.perf_counter()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = find_ffmpeg()

    print("[1/3] Loading verified macOS CJK fonts & pre-baking parallax ink-wash assets...", flush=True)
    fonts = FontBook()
    assets = build_assets(fonts)
    paper_vig = assets["paper_vig"]
    print(f"      Font regular: {fonts.reg_path} (idx {fonts.reg_idx}) | bold: {fonts.bold_path} (idx {fonts.bold_idx})", flush=True)
    print(f"      Assets pre-baked in {time.perf_counter() - t_start:.2f}s", flush=True)

    t_aud = time.perf_counter()
    print("[2/3] Synthesizing 60s stereo pentatonic guzheng & bamboo-flute score...", flush=True)
    tmp_fd, tmp_wav = tempfile.mkstemp(prefix="kunlun_score_", suffix=".wav")
    os.close(tmp_fd)
    wav_path = Path(tmp_wav)

    proc = None
    try:
        synthesize_score(wav_path)
        print(f"      Audio synthesized in {time.perf_counter() - t_aud:.2f}s", flush=True)

        cmd = [
            ffmpeg_bin,
            "-y",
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
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SR),
            "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ]
        print(f"[3/3] Rendering {N_FRAMES} frames ({W}x{H} @ {FPS}fps) -> {out_path}", flush=True)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None

        buf_main = np.empty((H, W, 3), dtype=np.float32)
        buf_xf = np.empty((H, W, 3), dtype=np.float32)
        bar_col = np.array([6.0, 7.0, 10.0], dtype=np.float32)
        line_tint = np.array([218.0, 212.0, 198.0], dtype=np.float32)

        t_ren = time.perf_counter()
        for fi in range(N_FRAMES):
            t = fi / float(FPS)
            # Determine active act index (0..5)
            idx = 5
            for k in range(6):
                if t < ACT_BOUNDS[k + 1]:
                    idx = k
                    break

            # Smooth 1.1s cross-dissolve across act boundaries
            if idx < 5 and t > ACT_BOUNDS[idx + 1] - XF_HALF:
                w_xf = ss(ACT_BOUNDS[idx + 1] - XF_HALF, ACT_BOUNDS[idx + 1] + XF_HALF, t)
                ACT_FUNCS[idx](buf_main, t, assets)
                ACT_FUNCS[idx + 1](buf_xf, t, assets)
                buf_main *= np.float32(1.0 - w_xf)
                buf_main += buf_xf * np.float32(w_xf)
            elif idx > 0 and t < ACT_BOUNDS[idx] + XF_HALF:
                w_xf = ss(ACT_BOUNDS[idx] - XF_HALF, ACT_BOUNDS[idx] + XF_HALF, t)
                ACT_FUNCS[idx - 1](buf_main, t, assets)
                ACT_FUNCS[idx](buf_xf, t, assets)
                buf_main *= np.float32(1.0 - w_xf)
                buf_main += buf_xf * np.float32(w_xf)
            else:
                ACT_FUNCS[idx](buf_main, t, assets)

            # Xuan-paper grain & subtle radial ink vignette
            buf_main *= paper_vig

            # Gentle opening fade-in & serene finale fade-out
            if t < 1.25:
                buf_main *= np.float32(ss(0.0, 1.25, t))
            elif t > 58.65:
                buf_main *= np.float32(1.0 - ss(58.65, 59.95, t))

            # Cinema letterbox bars + delicate 1px hairline border
            buf_main[:BAR, :] = bar_col
            buf_main[H - BAR:, :] = bar_col
            buf_main[BAR, :] = buf_main[BAR, :] * np.float32(0.84) + line_tint * np.float32(0.16)
            buf_main[H - BAR - 1, :] = buf_main[H - BAR - 1, :] * np.float32(0.84) + line_tint * np.float32(0.16)

            np.clip(buf_main, 0.0, 255.0, out=buf_main)
            proc.stdin.write(buf_main.astype(np.uint8).tobytes())

            if (fi + 1) % 144 == 0 or fi + 1 == N_FRAMES:
                el = time.perf_counter() - t_ren
                fps_cur = (fi + 1) / max(1e-3, el)
                pct = 100.0 * (fi + 1) / N_FRAMES
                print(f"      {fi + 1:4d}/{N_FRAMES} ({pct:5.1f}%) | {fps_cur:5.1f} fps | elapsed {el:5.1f}s", flush=True)

        proc.stdin.close()
        stderr_data = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret}:\n{stderr_data}")

        size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
        print(f"Done! Wrote {out_path} ({size_mb:.2f} MB) in {time.perf_counter() - t_start:.1f}s total.", flush=True)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            proc.wait()
        if wav_path.exists():
            try:
                wav_path.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    main()
