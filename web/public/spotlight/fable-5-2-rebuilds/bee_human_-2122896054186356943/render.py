#!/usr/bin/env python3
"""
STARSHIP: LAUNCH TO CATCH — Pure-Code 24s Cinematic Short Film (1280x720 @ 30fps)
Uses only Python stdlib, NumPy, Pillow, and /opt/homebrew/bin/ffmpeg (piped raw RGB24).
Outputs: Path(__file__).resolve().parent / "output.mp4" (H.264 yuv420p + stereo AAC)
"""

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
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FPS = 30
DURATION = 24.0
N_FRAMES = int(round(DURATION * FPS))  # 720
SR = 44100
FFMPEG_PATH = "/opt/homebrew/bin/ffmpeg"
BICUBIC = Image.Resampling.BICUBIC if hasattr(Image, "Resampling") else Image.BICUBIC


# ---------------------------------------------------------------------------
# Math & Color Utilities
# ---------------------------------------------------------------------------
def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else (hi if v > hi else v)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(edge0, edge1, x):
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(edge0, edge1, x):
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def np_smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def make_gradient_y(stops, h=H, w=W):
    """Interpolate vertical RGB gradient from list of (y_frac, (r, g, b))."""
    yf = np.linspace(0.0, 1.0, h, dtype=np.float32)
    pos = np.array([s[0] for s in stops], dtype=np.float32)
    cols = np.array([s[1] for s in stops], dtype=np.float32)
    out_y = np.empty((h, 3), dtype=np.float32)
    for c in range(3):
        out_y[:, c] = np.interp(yf, pos, cols[:, c])
    return np.broadcast_to(out_y[:, None, :], (h, w, 3)).copy()


def build_fbm(h, w, octaves, seed, persistence=0.52):
    """Fast procedural multi-octave FBM noise via Pillow bicubic upscaling."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    amp_sum = 0.0
    for oh, ow in octaves:
        grid = rng.integers(0, 256, size=(oh, ow), dtype=np.uint8)
        up = np.asarray(Image.fromarray(grid).resize((w, h), BICUBIC), dtype=np.float32)
        acc += (up * (1.0 / 255.0)) * amp
        amp_sum += amp
        amp *= persistence
    acc /= max(amp_sum, 1e-6)
    lo, hi = float(acc.min()), float(acc.max())
    if hi > lo + 1e-5:
        acc = (acc - lo) / (hi - lo)
    return acc


def load_font(candidates, size):
    """Load verified macOS system fonts cleanly with graceful fallback."""
    for path, idx in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, index=idx)
            except Exception:
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    pass
    return ImageFont.load_default()


def text_size(draw, text, font):
    if hasattr(draw, "textbbox"):
        x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=font)
        return x1 - x0, y1 - y0
    return font.getsize(text)


def draw_rrect(draw, box, radius, fill=None, outline=None, width=1):
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle(box, fill=fill, outline=outline, width=width)


# ---------------------------------------------------------------------------
# Fast Vectorized Compositing & Post-Processing
# ---------------------------------------------------------------------------
def shift_frame(buf, sx, sy):
    """Clamped slice-based frame shift for acoustic camera shake (zero wrap)."""
    ix, iy = int(round(sx)), int(round(sy))
    if ix == 0 and iy == 0:
        return buf
    bh, bw = buf.shape[:2]
    ix = max(-36, min(36, ix))
    iy = max(-36, min(36, iy))
    out = np.empty_like(buf)
    sy0, sy1 = max(0, -iy), min(bh, bh - iy)
    dy0, dy1 = max(0, iy), min(bh, bh + iy)
    sx0, sx1 = max(0, -ix), min(bw, bw - ix)
    dx0, dx1 = max(0, ix), min(bw, bw + ix)
    out[dy0:dy1, dx0:dx1] = buf[sy0:sy1, sx0:sx1]
    if dy0 > 0:
        out[:dy0] = out[dy0 : dy0 + 1]
    if dy1 < bh:
        out[dy1:] = out[dy1 - 1 : dy1]
    if dx0 > 0:
        out[:, :dx0] = out[:, dx0 : dx0 + 1]
    if dx1 < bw:
        out[:, dx1:] = out[:, dx1 - 1 : dx1]
    return out


def apply_chroma(buf, px):
    px = int(round(px))
    if px <= 0:
        return
    r = buf[:, :, 0].copy()
    b = buf[:, :, 2].copy()
    buf[:, px:, 0] = r[:, :-px]
    buf[:, :-px, 2] = b[:, px:]


def blend_rgba(buf, pil_rgba, cx=None, cy=None, x0=None, y0=None,
               opacity=1.0, rgb_gain=1.0, clip_x=None):
    """Alpha-composite a Pillow RGBA image onto a float32 (H, W, 3) buffer."""
    if opacity <= 1e-4:
        return
    arr = np.asarray(pil_rgba, dtype=np.float32) * (1.0 / 255.0)
    sh, sw = arr.shape[:2]
    if x0 is None:
        x0 = int(round(cx - sw * 0.5))
    if y0 is None:
        y0 = int(round(cy - sh * 0.5))
    bh, bw = buf.shape[:2]
    min_x = 0 if clip_x is None else max(0, int(clip_x[0]))
    max_x = bw if clip_x is None else min(bw, int(clip_x[1]))
    dx0 = max(min_x, x0)
    dy0 = max(0, y0)
    dx1 = min(max_x, x0 + sw)
    dy1 = min(bh, y0 + sh)
    if dx0 >= dx1 or dy0 >= dy1:
        return
    sx0 = dx0 - x0
    sy0 = dy0 - y0
    sub = arr[sy0 : sy0 + (dy1 - dy0), sx0 : sx0 + (dx1 - dx0)]
    a = np.clip(sub[:, :, 3] * opacity, 0.0, 1.0)
    roi = buf[dy0:dy1, dx0:dx1]
    roi *= 1.0 - a[:, :, None]
    if rgb_gain != 1.0:
        roi += sub[:, :, :3] * (a[:, :, None] * rgb_gain)
    else:
        roi += sub[:, :, :3] * a[:, :, None]


def add_radial_glow(buf, cx, cy, rx, ry, color, power=2.0, clip_x=None):
    """Additive elliptical radial glow strictly within a clipped ROI."""
    if rx < 1.0 or ry < 1.0:
        return
    bh, bw = buf.shape[:2]
    min_x = 0 if clip_x is None else max(0, int(clip_x[0]))
    max_x = bw if clip_x is None else min(bw, int(clip_x[1]))
    x0 = max(min_x, int(cx - rx))
    x1 = min(max_x, int(cx + rx) + 1)
    y0 = max(0, int(cy - ry))
    y1 = min(bh, int(cy + ry) + 1)
    if x0 >= x1 or y0 >= y1:
        return
    xs = (np.arange(x0, x1, dtype=np.float32) + 0.5 - cx) / rx
    ys = (np.arange(y0, y1, dtype=np.float32) + 0.5 - cy) / ry
    r2 = ys[:, None] ** 2 + xs[None, :] ** 2
    g = np.exp(-power * r2) * np.clip(1.0 - r2 * 0.92, 0.0, 1.0)
    col = np.asarray(color, dtype=np.float32)[None, None, :]
    buf[y0:y1, x0:x1] += g[:, :, None] * col


def stamp_puff(buf, density_k, shade_k, cx, cy, rx, ry, col_dark, col_lit,
               alpha, col_heat=None, heat_amt=0.0, clip_x=None):
    """Stamp a noise-textured 3D-shaded volumetric smoke/steam puff into ROI."""
    if alpha <= 0.002 or rx < 1.5 or ry < 1.5:
        return
    bh, bw = buf.shape[:2]
    min_x = 0 if clip_x is None else max(0, int(clip_x[0]))
    max_x = bw if clip_x is None else min(bw, int(clip_x[1]))
    x0 = max(min_x, int(cx - rx))
    x1 = min(max_x, int(cx + rx))
    y0 = max(0, int(cy - ry))
    y1 = min(bh, int(cy + ry))
    if x0 >= x1 or y0 >= y1:
        return
    ks = density_k.shape[0]
    ux = ((np.arange(x0, x1, dtype=np.float32) + 0.5 - cx) / rx * 0.5 + 0.5) * (ks - 1)
    uy = ((np.arange(y0, y1, dtype=np.float32) + 0.5 - cy) / ry * 0.5 + 0.5) * (ks - 1)
    ix = np.clip(ux.astype(np.int32), 0, ks - 1)
    iy = np.clip(uy.astype(np.int32), 0, ks - 1)
    d = density_k[iy[:, None], ix[None, :]]
    sh = shade_k[iy[:, None], ix[None, :]]
    a = np.clip(d * alpha, 0.0, 0.98)
    cd = np.asarray(col_dark, dtype=np.float32)[None, None, :]
    cl = np.asarray(col_lit, dtype=np.float32)[None, None, :]
    col = cd + sh[:, :, None] * (cl - cd)
    if col_heat is not None and heat_amt > 0.01:
        ch = np.asarray(col_heat, dtype=np.float32)[None, None, :]
        hm = np.clip((d ** 1.45) * heat_amt, 0.0, 1.8)
        col = col + hm[:, :, None] * ch
    roi = buf[y0:y1, x0:x1]
    roi *= 1.0 - a[:, :, None]
    roi += col * a[:, :, None]


def aces_tonemap(buf):
    """Filmic ACES approximation preserving bright HDR plume & sunrise roll-off."""
    x = np.maximum(buf, 0.0)
    num = x * (2.51 * x + 0.03)
    den = x * (2.43 * x + 0.59) + 0.14
    return np.clip(num / den, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Precomputed Procedural Assets
# ---------------------------------------------------------------------------
def precompute_assets():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    # Smooth sky cloud & haze textures
    clouds_dawn = build_fbm(360, W, [(6, 12), (12, 24), (24, 52), (48, 108), (96, 210)], seed=11)
    clouds_high = build_fbm(H, W, [(6, 10), (14, 24), (32, 56), (64, 112)], seed=23)

    # 4 distinct volumetric smoke puff kernels (density + directional normal shade)
    ks = 96
    ky, kx = np.mgrid[0:ks, 0:ks].astype(np.float32)
    knx = (kx / (ks - 1)) * 2.0 - 1.0
    kny = (ky / (ks - 1)) * 2.0 - 1.0
    kr = np.sqrt(knx * knx + kny * kny)
    radial = np.clip(1.0 - kr, 0.0, 1.0)
    puff_d, puff_s = [], []
    for i in range(4):
        n = build_fbm(ks, ks, [(4, 4), (8, 8), (16, 16), (32, 32)], seed=101 + i * 17)
        d = np.clip((radial ** 0.78) * (0.48 + 0.92 * n) - 0.14, 0.0, 1.0)
        d = d * d * (3.0 - 2.0 * d)
        # Pseudo-normal highlight (warm rim toward top-right + FBM billow ridges)
        gx = np.gradient(n, axis=1)
        gy = np.gradient(n, axis=0)
        sh = np.clip(0.52 + 0.36 * knx - 0.34 * kny + 2.4 * (gx - gy), 0.0, 1.0)
        puff_d.append(d.astype(np.float32))
        puff_s.append(sh.astype(np.float32))

    # Static starfields (two layers: faint rich background + bright tinted stars)
    rng = np.random.default_rng(777)
    star_buf = np.zeros((H, W, 3), dtype=np.float32)
    n_stars = 920
    sx = rng.integers(1, W - 1, size=n_stars)
    sy = rng.integers(1, H - 1, size=n_stars)
    sb = (rng.random(n_stars) ** 3.6) * 1.45 + 0.10
    tints = np.array([
        [0.82, 0.89, 1.00],
        [1.00, 0.98, 0.95],
        [1.00, 0.89, 0.75],
        [0.72, 0.84, 1.00],
    ], dtype=np.float32)
    sc = tints[rng.integers(0, len(tints), size=n_stars)] * sb[:, None]
    star_buf[sy, sx] += sc
    bright = sb > 0.62
    for ox, oy, wgt in [(-1, 0, 0.34), (1, 0, 0.34), (0, -1, 0.34), (0, 1, 0.34)]:
        star_buf[sy[bright] + oy, sx[bright] + ox] += sc[bright] * wgt
    # Subtle diagonal Milky Way dust glow
    mw = np.exp(-(((yy - 0.36 * xx - 80.0) / 145.0) ** 2))
    mw_n = build_fbm(H, W, [(6, 10), (14, 24), (32, 56)], seed=555)
    star_buf += (mw * mw_n * 0.065)[:, :, None] * np.array([0.45, 0.58, 0.92], dtype=np.float32)[None, None, :]

    # Earth planetary textures for Acts 4 & 6
    eh, ew = 512, 1024
    e_land = build_fbm(eh, ew, [(5, 10), (10, 20), (22, 44), (48, 96)], seed=303)
    e_cloud_base = build_fbm(eh, ew, [(6, 12), (14, 28), (32, 64), (72, 144), (144, 288)], seed=404)
    # Swirl cloud bands slightly along latitude
    e_y, e_x = np.mgrid[0:eh, 0:ew]
    warp = (np.sin(e_y * 0.045 + e_land * 4.5) * 28.0).astype(np.int32)
    e_clouds = e_cloud_base[e_y, (e_x + warp) % ew]
    e_clouds = np_smoothstep(0.42, 0.78, e_clouds)
    # Coastal & metropolitan golden city-light clusters on land
    rng_c = np.random.default_rng(909)
    coast = np.exp(-(((e_land - 0.56) / 0.085) ** 2))
    cluster = build_fbm(eh, ew, [(12, 24), (28, 56), (64, 128)], seed=911)
    speck = (rng_c.random((eh, ew)) ** 10.0).astype(np.float32)
    e_cities = np.clip((coast * 0.85 + np_smoothstep(0.55, 0.72, e_land) * 0.45)
                       * np_smoothstep(0.45, 0.78, cluster) * (0.25 + 6.5 * speck), 0.0, 2.2)

    # Precomputed subtle film grain & smooth vignette
    rng_g = np.random.default_rng(42)
    grain = (rng_g.standard_normal((H, W)).astype(np.float32)) * 0.011
    vnx = (xx / W - 0.5) * 2.0
    vny = (yy / H - 0.5) * 2.0
    vignette = np.clip(1.0 - 0.25 * (vnx * vnx * 0.78 + vny * vny), 0.52, 1.0).astype(np.float32)

    # Dawn static Starbase sky & coastal skyline base
    dawn_sky = make_gradient_y([
        (0.00, (0.04, 0.07, 0.19)),
        (0.24, (0.09, 0.14, 0.32)),
        (0.46, (0.24, 0.23, 0.40)),
        (0.60, (0.58, 0.34, 0.36)),
        (0.70, (1.02, 0.54, 0.30)),
        (0.75, (1.30, 0.76, 0.42)),
        (1.00, (0.14, 0.13, 0.17)),
    ])
    # Morning bright golden-blue Starbase sky for Booster Catch (Acts 5 & 6)
    catch_sky = make_gradient_y([
        (0.00, (0.09, 0.22, 0.48)),
        (0.28, (0.20, 0.39, 0.66)),
        (0.54, (0.48, 0.62, 0.78)),
        (0.69, (0.98, 0.78, 0.58)),
        (0.76, (1.22, 0.90, 0.62)),
        (1.00, (0.18, 0.19, 0.22)),
    ])

    # Precomputed spark / particle seeds
    rng_p = np.random.default_rng(2026)
    sparks = {
        "ang": rng_p.uniform(0, 2 * math.pi, 160),
        "spd": rng_p.uniform(0.35, 1.25, 160),
        "phase": rng_p.uniform(0, 1.0, 160),
        "size": rng_p.uniform(1.3, 3.4, 160),
        "side": rng_p.choice([-1.0, 1.0], 160),
        "elev": rng_p.uniform(-0.35, 0.65, 160),
    }

    # Verified macOS fonts
    disp_cands = [
        ("/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf", 0),
        ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
        ("/System/Library/Fonts/Helvetica.ttc", 1),
        ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
        ("/System/Library/Fonts/SFNS.ttf", 0),
    ]
    sans_cands = [
        ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
        ("/System/Library/Fonts/Helvetica.ttc", 0),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
        ("/System/Library/Fonts/SFNS.ttf", 0),
    ]
    mono_cands = [
        ("/System/Library/Fonts/Menlo.ttc", 1),
        ("/System/Library/Fonts/Menlo.ttc", 0),
        ("/System/Library/Fonts/SFNSMono.ttf", 0),
        ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 0),
    ]
    fonts = {
        "hero": load_font(disp_cands, 66),
        "sub": load_font(sans_cands, 19),
        "clock": load_font(mono_cands, 25),
        "val": load_font(disp_cands, 22),
        "lbl": load_font(sans_cands, 11),
        "badge": load_font(disp_cands, 14),
        "tiny": load_font(mono_cands, 10),
        "card": load_font(disp_cands, 36),
    }

    # Ring stainless steel reflectance variations
    rng_r = np.random.default_rng(33)
    ring_var = rng_r.uniform(-0.045, 0.045, 64).astype(np.float32)

    return {
        "xx": xx,
        "yy": yy,
        "clouds_dawn": clouds_dawn,
        "clouds_high": clouds_high,
        "puff_d": puff_d,
        "puff_s": puff_s,
        "stars": star_buf,
        "e_land": e_land,
        "e_clouds": e_clouds,
        "e_cities": e_cities,
        "grain": grain,
        "vignette": vignette,
        "dawn_sky": dawn_sky,
        "catch_sky": catch_sky,
        "sparks": sparks,
        "fonts": fonts,
        "ring_var": ring_var,
    }


# ---------------------------------------------------------------------------
# High-Detail Stainless Steel Starship & Super Heavy Sprite Builders
# ---------------------------------------------------------------------------
def make_booster_sprite(body_h, radius, ring_var, light_x=0.72, sun_col=(1.0, 0.80, 0.56),
                        sky_col=(0.24, 0.34, 0.58), under_glow=0.0, frost=0.5,
                        scorch=0.0, hs_glow=0.0, engine_glow=0.0, grid_deploy=1.0,
                        show_hotstage=True):
    """Build upright Super Heavy Booster RGBA sprite with cylindrical metallic shading."""
    sw = max(24, int(round(radius * 4.6)) // 2 * 2)
    pad_t = max(8, int(round(radius * 0.7)))
    pad_b = max(10, int(round(radius * 1.1)))
    sh = (int(round(body_h)) + pad_t + pad_b) // 2 * 2
    cx = sw * 0.5
    y_top = float(pad_t)
    y_bot = y_top + body_h

    # Base hardware appendages drawn via Pillow first (grid fins, catch pins, chines, bells)
    hw = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(hw)

    # Engine bells protruding at bottom
    n_bells = 7
    for i in range(n_bells):
        frac = (i / (n_bells - 1)) * 2.0 - 1.0
        bx = cx + frac * (radius * 0.80)
        bw = max(2.2, radius * 0.19)
        bh = max(4.0, radius * 0.42)
        shade = int(lerp(42, 95, 0.5 + 0.5 * frac * light_x))
        bell_poly = [
            (bx - bw * 0.65, y_bot - 1),
            (bx + bw * 0.65, y_bot - 1),
            (bx + bw, y_bot + bh),
            (bx - bw, y_bot + bh),
        ]
        d.polygon(bell_poly, fill=(shade, shade + 2, shade + 6, 255))
        if engine_glow > 0.02:
            gc = (
                int(min(255, 210 * engine_glow + 45)),
                int(min(255, 225 * engine_glow + 30)),
                int(min(255, 255 * engine_glow)),
                int(min(255, 255 * min(1.0, engine_glow))),
            )
            d.ellipse((bx - bw * 0.85, y_bot + bh - 2.4, bx + bw * 0.85, y_bot + bh + 1.8), fill=gc)

    # Side COPV aerodynamic chines
    ch_w = max(2.0, radius * 0.17)
    ch_y0 = y_top + body_h * 0.24
    ch_y1 = y_bot - body_h * 0.04
    for side in (-1.0, 1.0):
        c_val = int(lerp(62, 165, 0.5 + 0.5 * side * light_x))
        x_in = cx + side * (radius - 0.5)
        x_out = cx + side * (radius + ch_w)
        d.polygon([
            (x_in, ch_y0),
            (x_out, ch_y0 + body_h * 0.05),
            (x_out, ch_y1),
            (x_in, ch_y1),
        ], fill=(c_val, c_val + 4, c_val + 10, 255))

    # Twin forward catch pins (just below grid fins)
    pin_y = y_top + body_h * 0.135
    pin_len = radius * 0.34
    pin_h = max(2.2, radius * 0.16)
    for side in (-1.0, 1.0):
        px0 = cx + side * (radius - 1)
        px1 = cx + side * (radius + pin_len)
        d.rectangle((min(px0, px1), pin_y - pin_h * 0.5, max(px0, px1), pin_y + pin_h * 0.5),
                    fill=(205, 210, 218, 255))

    # 4 heavy dark waffle grid fins near upper booster collar
    gf_y = y_top + body_h * 0.095
    gf_w = radius * (0.48 + 0.44 * grid_deploy)
    gf_h = max(4.5, radius * 0.42)
    for side in (-1.0, 1.0):
        gx0 = cx + side * (radius - 1.0)
        gx1 = cx + side * (radius + gf_w)
        lx, rx = min(gx0, gx1), max(gx0, gx1)
        d.rectangle((lx, gf_y - gf_h * 0.5, rx, gf_y + gf_h * 0.5),
                    fill=(30, 33, 38, 255), outline=(76, 82, 90, 255), width=1)
        # Waffle grid struts
        if gf_w > 6:
            for k in range(1, 4):
                xx_g = lerp(lx, rx, k / 4.0)
                d.line((xx_g, gf_y - gf_h * 0.5, xx_g, gf_y + gf_h * 0.5),
                       fill=(64, 70, 78, 255), width=1)
            d.line((lx, gf_y, rx, gf_y), fill=(64, 70, 78, 255), width=1)

    base = np.asarray(hw, dtype=np.float32) * (1.0 / 255.0)
    rgb = base[:, :, :3]
    alpha = base[:, :, 3]

    # Cylindrical stainless-steel hull (vectorized PBR-like anisotropic shading)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    dx = xx + 0.5 - cx
    nx = np.clip(dx / max(radius, 1.0), -1.0, 1.0)
    nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx))
    v_mask = np.clip(yy + 0.5 - y_top, 0.0, 1.0) * np.clip(y_bot - (yy + 0.5), 0.0, 1.0)
    cyl_a = np.clip(radius - np.abs(dx) + 0.55, 0.0, 1.0) * v_mask

    yf = np.clip((yy - y_top) / max(body_h, 1.0), 0.0, 1.0)
    lx_n = clamp(light_x, -0.95, 0.95)
    lz_n = math.sqrt(max(0.05, 1.0 - lx_n * lx_n))
    ndotl = np.maximum(0.0, nx * lx_n + nz * lz_n)
    # Brushed steel half-vector specular
    hx = lx_n
    hz = lz_n + 1.0
    hl = math.sqrt(hx * hx + hz * hz)
    ndoth = np.maximum(0.0, nx * (hx / hl) + nz * (hz / hl))
    spec_sharp = ndoth ** 30.0
    spec_broad = ndoth ** 5.5
    rim_opp = np.maximum(0.0, -nx * np.sign(lx_n + 1e-4) * 0.75 + (1.0 - nz) * 0.35) ** 2.0

    # Stacked welded stainless steel ring seams
    ring_count = 30.0
    ring_idx = np.clip((yf * ring_count).astype(np.int32), 0, len(ring_var) - 1)
    ring_tint = 1.0 + ring_var[ring_idx]
    seam = np.exp(-(((yf * ring_count) % 1.0 - 0.04) / 0.065) ** 2) * 0.14

    # Cryogenic LOX (bottom) & CH4 (mid-upper) white frost bands
    frost_lox = np_smoothstep(0.56, 0.61, yf) * (1.0 - np_smoothstep(0.89, 0.93, yf))
    frost_ch4 = np_smoothstep(0.20, 0.25, yf) * (1.0 - np_smoothstep(0.50, 0.54, yf))
    frost_m = np.clip((frost_lox * 0.95 + frost_ch4 * 0.62) * frost, 0.0, 0.9)

    # Re-entry / plume thermal soot & scorch patina
    scorch_m = np.clip(scorch * (0.28 + 0.72 * np.maximum(yf ** 1.1, (1.0 - yf) ** 2.8)
                                 * (0.65 + 0.35 * np.sin(nx * 5.0 + yf * 19.0))), 0.0, 0.78)

    albedo = (0.58 * ring_tint - seam) * (1.0 - 0.58 * scorch_m)
    sc = np.asarray(sun_col, dtype=np.float32)[None, None, :]
    sk = np.asarray(sky_col, dtype=np.float32)[None, None, :]

    steel = (
        albedo[:, :, None] * (0.14 + 0.70 * ndotl[:, :, None]) * sc
        + albedo[:, :, None] * (0.34 * (1.0 - ndotl[:, :, None]) + 0.35 * rim_opp[:, :, None]) * sk
        + (0.58 * spec_sharp + 0.24 * spec_broad)[:, :, None] * (0.45 + 0.55 * sc) * (1.0 - 0.65 * frost_m[:, :, None])
    )
    # Matte cold frost overlay
    frost_col = (0.36 + 0.64 * ndotl[:, :, None]) * (0.55 * sc + 0.45 * np.array([0.84, 0.91, 1.0], dtype=np.float32)[None, None, :])
    hull = steel * (1.0 - frost_m[:, :, None]) + frost_col * frost_m[:, :, None]

    # Subtle vertical dark LOX raceway & black aft engine skirt stripe
    aft_skirt = np_smoothstep(0.935, 0.95, yf)
    hull *= 1.0 - 0.52 * aft_skirt[:, :, None]

    # Vented black hot-stage interstage ring at very top (0.0 .. 0.048)
    if show_hotstage:
        hs_m = 1.0 - np_smoothstep(0.044, 0.052, yf)
        vent = np.clip(np.sin(nx * 24.0) * 1.6, 0.0, 1.0) * np_smoothstep(0.008, 0.014, yf) * (1.0 - np_smoothstep(0.036, 0.042, yf))
        dark_ring = np.array([0.11, 0.12, 0.14], dtype=np.float32)[None, None, :] * (0.4 + 0.8 * ndotl[:, :, None])
        vent_col = np.array([0.03, 0.03, 0.04], dtype=np.float32)[None, None, :]
        if hs_glow > 0.01:
            vent_col = vent_col + hs_glow * np.array([1.2, 0.62, 0.22], dtype=np.float32)[None, None, :]
        hs_rgb = dark_ring * (1.0 - vent[:, :, None]) + vent_col * vent[:, :, None]
        hull = hull * (1.0 - hs_m[:, :, None]) + hs_rgb * hs_m[:, :, None]

    # Warm orange-gold underside bounce light from Raptor plumes
    if under_glow > 0.01:
        ug = np.exp(-((1.0 - yf) / 0.48)) * (0.35 + 0.65 * nz) * under_glow
        hull += ug[:, :, None] * np.array([1.15, 0.56, 0.20], dtype=np.float32)[None, None, :]

    # Front center grid fin badge + weld highlights
    rgb = rgb * (1.0 - cyl_a[:, :, None]) + np.clip(hull, 0.0, 1.0) * cyl_a[:, :, None]
    alpha = np.clip(alpha + cyl_a * (1.0 - alpha), 0.0, 1.0)

    out_u8 = np.empty((sh, sw, 4), dtype=np.uint8)
    out_u8[:, :, :3] = (np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    out_u8[:, :, 3] = (np.clip(alpha, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    pil = Image.fromarray(out_u8)

    # Small center front grid fin detail right on centerline
    df = ImageDraw.Draw(pil)
    cfg_w = max(2.2, radius * 0.26)
    cfg_h = max(4.0, radius * 0.36)
    df.rectangle((cx - cfg_w, gf_y - cfg_h * 0.5, cx + cfg_w, gf_y + cfg_h * 0.5),
                 fill=(38, 42, 48, 255), outline=(92, 98, 108, 255), width=1)

    return pil, (sh * 0.5 - y_top), (y_bot - sh * 0.5)


def make_ship_sprite(body_h, radius, ring_var, light_x=0.72, sun_col=(1.0, 0.82, 0.60),
                     sky_col=(0.24, 0.34, 0.58), under_glow=0.0, frost=0.35,
                     tile_side=-1.0, rim_boost=0.0, engine_cool=0.0):
    """Build upright Starship Upper Stage RGBA sprite (ogive nose, TPS tiles, flaps)."""
    sw = max(28, int(round(radius * 5.0)) // 2 * 2)
    pad_t = max(8, int(round(radius * 0.65)))
    pad_b = max(8, int(round(radius * 0.75)))
    sh = (int(round(body_h)) + pad_t + pad_b) // 2 * 2
    cx = sw * 0.5
    y_top = float(pad_t)
    y_bot = y_top + body_h
    nose_h = body_h * 0.39

    # Aero flaps drawn behind hull lip
    hw = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(hw)
    for side in (-1.0, 1.0):
        dark_face = (side * tile_side > 0)
        base_v = 30 if dark_face else int(lerp(88, 175, 0.5 + 0.5 * side * light_x))
        edge_v = 86 if dark_face else min(245, base_v + 55)
        fc = (base_v, base_v + 3, base_v + 8, 255)
        ec = (edge_v, edge_v + 3, edge_v + 8, 255)
        # Forward flap (near nosecone)
        fy0 = y_top + body_h * 0.145
        fy1 = y_top + body_h * 0.285
        d.polygon([
            (cx + side * (radius * 0.52), fy0),
            (cx + side * (radius * 1.48), fy0 + body_h * 0.068),
            (cx + side * (radius * 1.42), fy1),
            (cx + side * (radius * 0.88), fy1),
        ], fill=fc, outline=ec)
        # Aft flap (large delta flap at rear)
        ay0 = y_top + body_h * 0.715
        ay1 = y_bot - 1.0
        d.polygon([
            (cx + side * (radius * 0.92), ay0),
            (cx + side * (radius * 1.92), ay0 + body_h * 0.125),
            (cx + side * (radius * 1.92), ay1 - body_h * 0.012),
            (cx + side * (radius * 0.92), ay1),
        ], fill=fc, outline=ec)

    # Optional faint cooling RVac engine bell glow inside aft skirt (orbit SECO)
    if engine_cool > 0.01:
        for f in (-0.42, 0.0, 0.42):
            bx = cx + f * radius
            bw = max(2.2, radius * 0.26)
            d.ellipse((bx - bw, y_bot - 2.0, bx + bw, y_bot + bw * 1.05),
                      fill=(int(240 * engine_cool), int(95 * engine_cool), int(38 * engine_cool), 235))

    base = np.asarray(hw, dtype=np.float32) * (1.0 / 255.0)
    rgb = base[:, :, :3]
    alpha = base[:, :, 3]

    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    dx = xx + 0.5 - cx
    u = np.clip((yy + 0.5 - y_top) / max(nose_h, 1.0), 0.0, 1.0)
    # Smooth tangent-like Starship ogive profile
    r_y = radius * (np.maximum(0.0, 1.0 - (1.0 - u) ** 1.95) ** 0.58)
    v_mask = np.clip(yy + 0.5 - y_top, 0.0, 1.0) * np.clip(y_bot - (yy + 0.5), 0.0, 1.0)
    hull_a = np.clip(r_y - np.abs(dx) + 0.55, 0.0, 1.0) * v_mask

    nx = np.clip(dx / np.maximum(r_y, 1.0), -1.0, 1.0)
    ny = -0.52 * (1.0 - u) * np.where(u < 1.0, 1.0, 0.0)
    nz = np.sqrt(np.maximum(0.0, 1.0 - np.minimum(1.0, nx * nx + ny * ny * 0.5)))

    yf = np.clip((yy - y_top) / max(body_h, 1.0), 0.0, 1.0)
    lx_n = clamp(light_x, -0.95, 0.95)
    ly_n = -0.22
    lz_n = math.sqrt(max(0.05, 1.0 - lx_n * lx_n - ly_n * ly_n * 0.25))
    ndotl = np.maximum(0.0, nx * lx_n + ny * ly_n + nz * lz_n)

    hx, hy, hz = lx_n, ly_n, lz_n + 1.0
    hl = math.sqrt(hx * hx + hy * hy + hz * hz)
    ndoth = np.maximum(0.0, nx * (hx / hl) + ny * (hy / hl) + nz * (hz / hl))
    spec_sharp = ndoth ** 34.0
    spec_broad = ndoth ** 6.0
    rim = np.maximum(0.0, 1.0 - nz) ** 2.3

    ring_count = 22.0
    ring_idx = np.clip((yf * ring_count).astype(np.int32), 0, len(ring_var) - 1)
    ring_tint = 1.0 + ring_var[ring_idx]
    seam = np.exp(-(((yf * ring_count) % 1.0 - 0.04) / 0.07) ** 2) * 0.13

    sc = np.asarray(sun_col, dtype=np.float32)[None, None, :]
    sk = np.asarray(sky_col, dtype=np.float32)[None, None, :]

    albedo = 0.62 * ring_tint - seam
    steel = (
        albedo[:, :, None] * (0.12 + 0.72 * ndotl[:, :, None]) * sc
        + albedo[:, :, None] * (0.30 * (1.0 - ndotl[:, :, None])) * sk
        + (0.64 * spec_sharp + 0.24 * spec_broad)[:, :, None] * (0.4 + 0.6 * sc)
    )
    if rim_boost > 0.01:
        sun_rim = rim * np.maximum(0.0, nx * np.sign(lx_n) + 0.25)
        earth_rim = rim * np.maximum(0.0, -nx * np.sign(lx_n) + 0.25)
        steel += (sun_rim * rim_boost)[:, :, None] * sc
        steel += (earth_rim * rim_boost * 0.55)[:, :, None] * np.array([0.30, 0.64, 1.0], dtype=np.float32)[None, None, :]

    # Cryogenic propellant frost bands on leeward steel side
    frost_m = np.clip(frost * np_smoothstep(0.55, 0.61, yf) * (1.0 - np_smoothstep(0.86, 0.90, yf)), 0.0, 0.75)
    frost_col = (0.38 + 0.62 * ndotl[:, :, None]) * (0.5 * sc + 0.5 * np.array([0.85, 0.92, 1.0], dtype=np.float32)[None, None, :])
    steel = steel * (1.0 - frost_m[:, :, None]) + frost_col * frost_m[:, :, None]

    # Black ceramic TPS heatshield tiles on windward side
    tile_coord = nx * tile_side
    tile_m = np_smoothstep(-0.08, 0.06, tile_coord)
    tile_grid = 0.88 + 0.12 * np.sin(nx * 36.0) * np.sin(yf * 110.0)
    tile_rgb = (
        (0.085 * tile_grid)[:, :, None] * (0.28 + 0.72 * ndotl[:, :, None]) * (0.6 * sc + 0.4)
        + (0.09 * ndoth ** 12.0)[:, :, None] * sc
        + (0.11 * rim)[:, :, None] * sk
    )
    hull = steel * (1.0 - tile_m[:, :, None]) + tile_rgb * tile_m[:, :, None]

    if under_glow > 0.01:
        ug = np.exp(-((1.0 - yf) / 0.52)) * (0.35 + 0.65 * nz) * under_glow
        hull += ug[:, :, None] * np.array([1.15, 0.58, 0.22], dtype=np.float32)[None, None, :]

    rgb = rgb * (1.0 - hull_a[:, :, None]) + np.clip(hull, 0.0, 1.0) * hull_a[:, :, None]
    alpha = np.clip(alpha + hull_a * (1.0 - alpha), 0.0, 1.0)

    out_u8 = np.empty((sh, sw, 4), dtype=np.uint8)
    out_u8[:, :, :3] = (np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    out_u8[:, :, 3] = (np.clip(alpha, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return Image.fromarray(out_u8), (sh * 0.5 - y_top), (y_bot - sh * 0.5)


def blit_rotated_sprite(buf, sprite, cx, cy, tilt_cw_deg=0.0, rgb_gain=1.18, clip_x=None):
    """Rotate upright sprite clockwise by tilt_cw_deg and composite centered at (cx, cy)."""
    if abs(tilt_cw_deg) > 0.05:
        rot = sprite.rotate(-tilt_cw_deg, resample=BICUBIC, expand=True)
    else:
        rot = sprite
    blend_rgba(buf, rot, cx=cx, cy=cy, rgb_gain=rgb_gain, clip_x=clip_x)


# ---------------------------------------------------------------------------
# Volumetric Methalox Exhaust Plume & Mach Shock Diamonds
# ---------------------------------------------------------------------------
def draw_plume(buf, ox, oy, dx, dy, length, radius, intensity, t,
               n_diamonds=7, vacuum=0.0, warm_mix=0.45, clip_x=None):
    """Vectorized ROI methalox exhaust plume with oscillating Mach shock diamonds."""
    if intensity <= 0.01 or length < 4.0 or radius < 1.0:
        return
    ln = math.hypot(dx, dy)
    dx, dy = dx / ln, dy / ln
    nx, ny = -dy, dx

    max_w = radius * (2.6 + 5.6 * vacuum) + 42.0
    ex = ox + dx * (length * 1.18)
    ey = oy + dy * (length * 1.18)
    pad = max_w
    bh, bw = buf.shape[:2]
    min_x = 0 if clip_x is None else max(0, int(clip_x[0]))
    max_x = bw if clip_x is None else min(bw, int(clip_x[1]))
    x0 = max(min_x, int(min(ox, ex) - pad))
    x1 = min(max_x, int(max(ox, ex) + pad) + 1)
    y0 = max(0, int(min(oy, ey) - pad))
    y1 = min(bh, int(max(oy, ey) + pad) + 1)
    if x0 >= x1 or y0 >= y1:
        return

    xs = np.arange(x0, x1, dtype=np.float32) + 0.5 - ox
    ys = np.arange(y0, y1, dtype=np.float32) + 0.5 - oy
    s = xs[None, :] * dx + ys[:, None] * dy
    u = xs[None, :] * nx + ys[:, None] * ny

    sn = s / max(length, 1.0)
    sn_pos = np.maximum(sn, 0.0)
    exit_mask = np_smoothstep(-4.5, 2.8, s) * (1.0 - np_smoothstep(0.95, 1.18, sn))

    # Acoustic turbulence along jet
    turb_amp = radius * (0.04 + 0.24 * (sn_pos ** 1.1)) * (1.0 - 0.72 * vacuum)
    u_t = u + turb_amp * (
        0.60 * np.sin(sn_pos * 27.0 - t * 68.0)
        + 0.40 * np.cos(sn_pos * 49.0 - t * 105.0 + 1.1)
    )
    flicker = 0.93 + 0.07 * math.sin(t * 73.0) + 0.04 * math.cos(t * 119.0)
    inten = intensity * flicker

    # Plume envelope width: tight supersonic column -> huge space-jellyfish in vacuum
    w_sea = radius * (0.94 + 0.78 * (sn_pos ** 0.85) + 0.08 * np.sin(sn_pos * 24.0 - t * 52.0))
    w_vac = radius * (1.02 + 5.1 * (sn_pos ** 1.28))
    w = w_sea * (1.0 - vacuum) + w_vac * vacuum

    # Outer luminous sheath (warm amber-gold near ground, violet-magenta-blue aloft)
    outer = np.exp(-0.5 * (u_t / np.maximum(w * (1.58 + 0.3 * vacuum), 1.0)) ** 2)
    outer *= np.exp(-(1.65 - 0.25 * vacuum) * sn_pos) * exit_mask
    # Vacuum shell rim enhancement (authentic SpaceX jellyfish edges)
    if vacuum > 0.2:
        shell = np.exp(-0.5 * ((np.abs(u) - w * 0.92) / np.maximum(w * 0.28, 2.0)) ** 2)
        shell *= np.exp(-1.55 * sn_pos) * exit_mask * vacuum
        outer = outer + shell * 0.55

    # Inner bright methalox plasma core (electric pale cyan-white)
    core_w = w * (0.50 * (1.0 - vacuum) + 0.34 * vacuum)
    core = np.exp(-0.5 * (u_t / np.maximum(core_w, 1.0)) ** 2)
    core *= np.exp(-(2.55 + 0.65 * vacuum) * sn_pos) * exit_mask

    # Crisp axial Mach shock diamonds (L1 rhombus nodes)
    diamonds = np.zeros_like(s)
    diam_rim = np.zeros_like(s)
    d_vis = max(0.0, 1.0 - vacuum * 1.25)
    if n_diamonds > 0 and d_vis > 0.02:
        for k in range(n_diamonds):
            sk = (k + 0.44) / n_diamonds * 0.78 + 0.008 * math.sin(t * 58.0 + k * 1.9)
            ld = (0.52 / n_diamonds) * (1.0 - 0.14 * (k / max(1, n_diamonds)))
            wd = radius * (0.62 + 0.24 * sk)
            rhomb = np.abs(sn - sk) / ld + np.abs(u_t) / max(wd, 1.0)
            dec = math.exp(-1.55 * sk) * (0.90 + 0.10 * math.sin(t * 82.0 - k * 2.4))
            diamonds += np.exp(-((rhomb * 2.25) ** 2)) * dec
            diam_rim += np.exp(-(((rhomb - 0.58) * 3.4) ** 2)) * dec * 0.55
        diamonds *= exit_mask * d_vis
        diam_rim *= exit_mask * d_vis

    # Wide atmospheric nozzle halation
    halo = np.exp(-0.5 * (u / (w * 3.1 + 14.0)) ** 2) * np.exp(-2.8 * sn_pos) * np_smoothstep(-radius * 2.2, 6.0, s)

    c_outer_warm = np.array([1.35, 0.62, 0.22], dtype=np.float32)
    c_outer_meth = np.array([0.62, 0.42, 1.15], dtype=np.float32)
    c_outer = (c_outer_warm * warm_mix + c_outer_meth * (1.0 - warm_mix))[None, None, :]
    c_core = np.array([1.75, 1.92, 2.35], dtype=np.float32)[None, None, :]
    c_diam = np.array([2.85, 2.65, 2.95], dtype=np.float32)[None, None, :]
    c_drim = np.array([1.45, 0.74, 1.12], dtype=np.float32)[None, None, :]
    c_halo = (np.array([0.85, 0.42, 0.16], dtype=np.float32) * warm_mix
              + np.array([0.32, 0.45, 0.95], dtype=np.float32) * (1.0 - warm_mix))[None, None, :]

    add = (
        outer[:, :, None] * c_outer * (1.05 * inten)
        + core[:, :, None] * c_core * (1.35 * inten)
        + diamonds[:, :, None] * c_diam * (1.55 * inten)
        + diam_rim[:, :, None] * c_drim * (0.95 * inten)
        + halo[:, :, None] * c_halo * (0.36 * inten)
    )
    buf[y0:y1, x0:x1] += add


# ---------------------------------------------------------------------------
# Mechazilla (Stage 0) Launch & Catch Tower + Starbase Environment
# ---------------------------------------------------------------------------
def draw_starbase_env(buf, assets, t, base_sky, sun_pos, sun_col,
                      horizon_y=528, pad_y=604, ig_glow=0.0, ig_x=678,
                      ig_y=550, cam_y=0.0, x_max=W):
    """Render layered dawn/morning sky, sunlit clouds, shimmering Gulf, and pad deck."""
    xx = assets["xx"][:, :x_max]
    yy = assets["yy"][:, :x_max]
    y_world = yy - cam_y

    # Shift vertical sky gradient cleanly with camera tilt
    sky_idx = np.clip((y_world[:, 0]).astype(np.int32), 0, H - 1)
    buf[:, :x_max] = base_sky[sky_idx, :x_max]

    # Wispy backlit coastal clouds
    c_tex = assets["clouds_dawn"]
    scroll = int(t * 7.5) % W
    ch = c_tex.shape[0]
    cy_idx = np.clip(((y_world[:, 0] - 110.0) * 0.92).astype(np.int32), 0, ch - 1)
    cx_idx = (np.arange(x_max) + scroll) % W
    cm = c_tex[cy_idx[:, None], cx_idx[None, :]]
    c_band = np_smoothstep(85.0, 210.0, y_world) * (1.0 - np_smoothstep(horizon_y - 95.0, horizon_y - 8.0, y_world))
    c_alpha = np_smoothstep(0.47, 0.80, cm) * c_band * 0.44
    # Warmer underneath closer to sun
    sx, sy = sun_pos[0], sun_pos[1] + cam_y
    s_prox = np.exp(-(((xx - sx) / 380.0) ** 2 + ((yy - sy) / 220.0) ** 2))
    c_col = (
        np.array([0.42, 0.40, 0.54], dtype=np.float32)[None, None, :] * (1.0 - s_prox[:, :, None])
        + np.asarray(sun_col, dtype=np.float32)[None, None, :] * (0.95 * s_prox[:, :, None] + 0.15)
    )
    buf[:, :x_max] = buf[:, :x_max] * (1.0 - c_alpha[:, :, None]) + c_col * c_alpha[:, :, None]

    # Faint pre-dawn stars near zenith when camera tilts up or dawn is dark
    if ig_glow < 0.8 and sun_col[0] > 1.1:
        st_m = np.clip((260.0 - y_world) / 260.0, 0.0, 1.0) * 0.42 * (1.0 - 0.7 * ig_glow)
        buf[:, :x_max] += assets["stars"][:, :x_max] * st_m[:, :, None]

    # Sun corona & glowing disc
    add_radial_glow(buf, sx, sy, 340, 190, (sun_col[0] * 0.42, sun_col[1] * 0.28, sun_col[2] * 0.16), 1.8, clip_x=(0, x_max))
    add_radial_glow(buf, sx, sy, 125, 85, (sun_col[0] * 0.90, sun_col[1] * 0.68, sun_col[2] * 0.42), 2.5, clip_x=(0, x_max))
    add_radial_glow(buf, sx, sy, 34, 32, (2.4, 2.05, 1.55), 3.6, clip_x=(0, x_max))

    # Gulf of Mexico water strip (horizon_y .. pad_y)
    hy_s = int(round(horizon_y + cam_y))
    py_s = int(round(pad_y + cam_y))
    wy0, wy1 = max(0, hy_s), min(H, py_s + 2)
    if wy0 < wy1:
        wy = np.arange(wy0, wy1, dtype=np.float32) - hy_s
        wf = np.clip(wy / max(1.0, pad_y - horizon_y), 0.0, 1.0)
        wx = np.arange(x_max, dtype=np.float32)
        wave_s = np.sin(wy[:, None] * (0.95 - 0.35 * wf[:, None]) + t * 2.8 + np.sin(wx[None, :] * 0.025) * 2.0)
        wave_f = np.sin(wx[None, :] * 0.08 - wy[:, None] * 1.4 - t * 3.6)
        w_base = (
            np.array([0.09, 0.14, 0.22], dtype=np.float32)[None, None, :]
            + (1.0 - wf[:, None, None]) * np.asarray(sun_col, dtype=np.float32)[None, None, :] * 0.22
        )
        # Shimmering sun reflection path on water
        glint_w = 24.0 + wf[:, None] * 150.0
        glint = np.exp(-((wx[None, :] - sx) / glint_w) ** 2) * np_smoothstep(0.05, 0.85, wave_s * 0.7 + wave_f * 0.3)
        w_col = w_base + glint[:, :, None] * np.asarray(sun_col, dtype=np.float32)[None, None, :] * 1.15
        # Ignition reflection across the ocean
        if ig_glow > 0.01:
            ig_ref = np.exp(-((wx[None, :] - ig_x) / (140.0 + wf[:, None] * 260.0)) ** 2)
            ig_ref *= 0.45 + 0.55 * np_smoothstep(-0.3, 0.75, wave_s)
            w_col += ig_ref[:, :, None] * np.array([1.45, 0.65, 0.22], dtype=np.float32)[None, None, :] * ig_glow
        buf[wy0:wy1, :x_max] = w_col

    # Distant coastal sand dunes, tank farm silhouettes & concrete launchpad foreground
    if py_s < H:
        fg_y0 = max(0, py_s - 18)
        ov = Image.new("RGBA", (x_max, H - fg_y0), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        local_pad = py_s - fg_y0

        # Distant Starbase GSE tank farm silhouettes (far left)
        tank_col = (
            int(clamp(22 + 52 * ig_glow, 0, 255)),
            int(clamp(24 + 28 * ig_glow, 0, 255)),
            int(clamp(32 + 10 * ig_glow, 0, 255)),
            255,
        )
        for tx, tw, th in [(82, 22, 42), (112, 20, 38), (140, 26, 48), (174, 18, 34), (1055, 24, 32), (1088, 18, 26)]:
            if tx + tw < x_max:
                d.rectangle((tx, local_pad - th + 6, tx + tw, local_pad + 4), fill=tank_col)
                d.ellipse((tx, local_pad - th, tx + tw, local_pad - th + 12), fill=tank_col)

        # Low coastal dunes ridge
        d.polygon([(0, local_pad + 4), (190, local_pad - 6), (420, local_pad - 2),
                   (x_max, local_pad - 5), (x_max, local_pad + 8), (0, local_pad + 8)],
                  fill=(18, 19, 24, 255))

        # Concrete launchpad apron
        pad_c = (
            int(clamp(28 + 58 * ig_glow, 0, 255)),
            int(clamp(30 + 34 * ig_glow, 0, 255)),
            int(clamp(36 + 16 * ig_glow, 0, 255)),
            255,
        )
        d.rectangle((0, local_pad, x_max, H - fg_y0), fill=pad_c)
        # Subtle lit horizon rim on concrete apron
        rim_c = (
            int(clamp(92 + 150 * ig_glow, 0, 255)),
            int(clamp(74 + 92 * ig_glow, 0, 255)),
            int(clamp(68 + 38 * ig_glow, 0, 255)),
            220,
        )
        d.line((0, local_pad, x_max, local_pad), fill=rim_c, width=2)
        blend_rgba(buf, ov, x0=0, y0=fg_y0, clip_x=(0, x_max))

    # Dramatic atmospheric orange-gold bounce light flooding the sky on ignition
    if ig_glow > 0.01:
        add_radial_glow(buf, ig_x, ig_y + cam_y, 580, 420,
                        (0.92 * ig_glow, 0.42 * ig_glow, 0.14 * ig_glow), 1.65, clip_x=(0, x_max))
        add_radial_glow(buf, ig_x, ig_y + cam_y, 260, 200,
                        (1.25 * ig_glow, 0.68 * ig_glow, 0.25 * ig_glow), 2.2, clip_x=(0, x_max))


def draw_mechazilla_layers(tower_x, stack_x, top_y, pad_y, olm_y, arm_y,
                           arm_open=0.25, qd_open=0.0, ig_glow=0.0,
                           sun_side=1.0, show_olm=True, t=0.0, canvas_w=W):
    """Return (back_rgba, front_rgba, strobe_xy) so rocket sits naturally BETWEEN chopsticks."""
    back = Image.new("RGBA", (canvas_w, H), (0, 0, 0, 0))
    front = Image.new("RGBA", (canvas_w, H), (0, 0, 0, 0))
    db = ImageDraw.Draw(back)
    df = ImageDraw.Draw(front)

    tw = 27.0  # half-width of main steel lattice tower
    x_l, x_r = tower_x - tw, tower_x + tw
    n_bays = 10
    bay_h = (pad_y - top_y) / n_bays

    # Steel colors modulated by dawn rim + fiery ignition bounce
    c_back = (
        int(clamp(28 + 68 * ig_glow, 0, 255)),
        int(clamp(32 + 34 * ig_glow, 0, 255)),
        int(clamp(40 + 14 * ig_glow, 0, 255)),
        255,
    )
    c_mid = (
        int(clamp(48 + 98 * ig_glow, 0, 255)),
        int(clamp(54 + 52 * ig_glow, 0, 255)),
        int(clamp(64 + 22 * ig_glow, 0, 255)),
        255,
    )
    c_lit = (
        int(clamp(132 + 120 * ig_glow, 0, 255)),
        int(clamp(112 + 86 * ig_glow, 0, 255)),
        int(clamp(108 + 38 * ig_glow, 0, 255)),
        255,
    )

    # Recessed back lattice frame for 3D depth
    for i in range(n_bays):
        y0 = top_y + i * bay_h
        y1 = y0 + bay_h
        db.line((x_l + 6, y0, x_r - 6, y1), fill=c_back, width=2)
        db.line((x_r - 6, y0, x_l + 6, y1), fill=c_back, width=2)
    db.line((x_l + 6, top_y, x_l + 6, pad_y), fill=c_back, width=3)
    db.line((x_r - 6, top_y, x_r - 6, pad_y), fill=c_back, width=3)

    # Front truss bays (horizontal beams + diagonal X-bracing)
    for i in range(n_bays):
        y0 = top_y + i * bay_h
        y1 = y0 + bay_h
        db.line((x_l, y0, x_r, y0), fill=c_mid, width=3)
        db.line((x_l, y0, x_r, y1), fill=c_mid, width=2)
        db.line((x_r, y0, x_l, y1), fill=c_mid, width=2)
    db.line((x_l, pad_y, x_r, pad_y), fill=c_mid, width=4)

    # Vertical heavy box columns + specular sunlit edge
    db.rectangle((x_l - 3, top_y, x_l + 3, pad_y), fill=c_mid)
    db.rectangle((x_r - 3, top_y, x_r + 3, pad_y), fill=c_mid)
    rx_hi = x_r + 2 if sun_side > 0 else x_l - 2
    db.line((rx_hi, top_y, rx_hi, pad_y), fill=c_lit, width=2)
    # Center cable hoist rail
    db.line((tower_x + tw * 0.55, top_y, tower_x + tw * 0.55, pad_y), fill=c_back, width=2)

    # Tower crown cap, pulley block & lightning mast
    db.rectangle((x_l - 7, top_y - 11, x_r + 7, top_y + 3), fill=c_mid, outline=c_lit, width=1)
    mast_top = top_y - 38
    db.line((tower_x, top_y - 11, tower_x, mast_top), fill=c_lit, width=2)

    # Moving catch-arm carriage collar
    db.rectangle((x_l - 5, arm_y - 16, x_r + 8, arm_y + 16), fill=(62, 68, 78, 255), outline=c_lit, width=1)

    # Quick Disconnect (QD) swing arm
    qd_y = olm_y - (olm_y - top_y) * 0.56
    qd_reach = lerp(stack_x - 14, tower_x + 48, qd_open)
    qd_tip_y = qd_y - 14 * qd_open
    db.polygon([
        (x_r, qd_y - 5), (qd_reach, qd_tip_y - 3),
        (qd_reach, qd_tip_y + 4), (x_r, qd_y + 6),
    ], fill=c_mid, outline=c_lit)

    # Chopstick Catch Arms: BACK arm on `back` layer, FRONT arm on `front` layer!
    arm_reach = stack_x + 28
    spread_y = arm_open * 15.0  # perspective offset when chopsticks swing wide open
    spread_x = arm_open * 8.0
    # Back chopstick arm (slightly higher/recessed behind booster)
    db.polygon([
        (x_r + 2, arm_y - 12),
        (arm_reach - spread_x, arm_y - 7 - spread_y),
        (arm_reach - spread_x, arm_y + 1 - spread_y),
        (x_r + 2, arm_y + 2),
    ], fill=c_back, outline=c_mid)
    # Cushion load rail on back arm
    db.line((x_r + 28, arm_y - 6 - spread_y * 0.85, arm_reach - spread_x - 6, arm_y - 6 - spread_y),
            fill=(175, 180, 188, 220), width=2)

    # Front chopstick arm (passes IN FRONT of the rocket body!)
    df.polygon([
        (x_r + 4, arm_y - 4),
        (arm_reach + spread_x * 0.4, arm_y - 1 + spread_y),
        (arm_reach + spread_x * 0.4, arm_y + 9 + spread_y),
        (x_r + 4, arm_y + 12),
    ], fill=c_mid, outline=c_lit)
    # Crisp bright white/silver hydraulic damping track rail along upper edge
    rail_y0 = arm_y - 2 + spread_y * 0.25
    rail_y1 = arm_y + spread_y
    df.line((x_r + 22, rail_y0, arm_reach + spread_x * 0.4 - 4, rail_y1),
            fill=(230, 232, 236, 255), width=2)
    # Structural rib struts on front arm
    for k in range(1, 5):
        fr = k / 5.0
        rx_s = lerp(x_r + 12, arm_reach - 8, fr)
        ry_s = lerp(arm_y + 4, arm_y + 4 + spread_y, fr)
        df.line((rx_s, ry_s - 4, rx_s + 5, ry_s + 4), fill=c_back, width=2)

    # Orbital Launch Mount (OLM) table & blast columns
    if show_olm:
        ow = 42
        # Back legs
        for lx in (stack_x - 24, stack_x + 24):
            db.polygon([(lx - 4, olm_y + 10), (lx + 4, olm_y + 10),
                        (lx + 7, pad_y + 2), (lx - 7, pad_y + 2)], fill=c_back)
        # Launch ring deck (front + rim)
        df.rectangle((stack_x - ow, olm_y - 2, stack_x + ow, olm_y + 13), fill=c_mid, outline=c_lit, width=1)
        # Heavy outer blast columns
        for side in (-1, 1):
            bx = stack_x + side * 34
            df.polygon([(bx - 6, olm_y + 11), (bx + 6, olm_y + 11),
                        (bx + side * 6 + 7, pad_y + 2), (bx + side * 6 - 7, pad_y + 2)],
                       fill=c_mid, outline=c_lit)
        # Hold-down clamp teeth around rocket base
        for side in (-1, 1):
            df.rectangle((stack_x + side * 20 - 3, olm_y - 8, stack_x + side * 20 + 3, olm_y), fill=c_lit)

    # Aviation strobe blinking coordinate
    strobe_on = (t % 1.2) < 0.22
    if strobe_on:
        df.ellipse((tower_x - 3, mast_top - 3, tower_x + 3, mast_top + 3), fill=(255, 65, 55, 255))
    return back, front, (tower_x, mast_top, strobe_on)


# ---------------------------------------------------------------------------
# Curved Earth Horizon & Orbital Sunrise Renderer
# ---------------------------------------------------------------------------
def draw_earth_horizon(buf, assets, ecx, ecy, radius, sun_dir, scroll_x,
                       sun_screen=None, x_start=0, x_end=W, city_gain=1.0,
                       flare_strength=1.0):
    """Vectorized curved planetary surface, swirling clouds, city lights & limb glow."""
    if x_start >= x_end:
        return
    xx = assets["xx"][:, x_start:x_end]
    yy = assets["yy"][:, x_start:x_end]
    dx = xx - ecx
    dy = yy - ecy
    dist = np.sqrt(dx * dx + dy * dy)
    alt = dist - radius

    # Soft atmospheric Rayleigh-Mie limb halo (drawn outside planet edge)
    outside = np.clip(alt * 0.9 + 0.5, 0.0, 1.0)
    limb_inner = np.exp(-np.maximum(alt, 0.0) / 5.2) * outside
    limb_mid = np.exp(-np.maximum(alt, 0.0) / 18.0) * outside
    limb_outer = np.exp(-np.maximum(alt, 0.0) / 52.0) * outside

    # Normalize sun vector
    sl = math.sqrt(sun_dir[0] ** 2 + sun_dir[1] ** 2 + sun_dir[2] ** 2)
    sdx, sdy, sdz = sun_dir[0] / sl, sun_dir[1] / sl, sun_dir[2] / sl

    # Concentrate golden sunrise scattering near sun angle along the horizon limb
    dir_x = dx / np.maximum(dist, 1.0)
    dir_y = dy / np.maximum(dist, 1.0)
    sun_ang = np.maximum(0.0, dir_x * sdx + dir_y * sdy)
    warm_arc = (sun_ang ** 7.0) * flare_strength

    c_limb = (
        limb_inner[:, :, None] * np.array([0.82, 1.15, 1.65], dtype=np.float32)[None, None, :]
        + limb_mid[:, :, None] * np.array([0.22, 0.62, 1.35], dtype=np.float32)[None, None, :]
        + limb_outer[:, :, None] * np.array([0.06, 0.22, 0.62], dtype=np.float32)[None, None, :]
        + (limb_inner * 1.45 + limb_mid * 0.85)[:, :, None] * warm_arc[:, :, None]
        * np.array([1.75, 0.88, 0.28], dtype=np.float32)[None, None, :]
    )
    buf[:, x_start:x_end] += c_limb

    # Rising Sun partially occluded behind curved Earth disc
    sun_vis = 0.0
    if sun_screen is not None:
        ssx, ssy = sun_screen
        s_alt = math.hypot(ssx - ecx, ssy - ecy) - radius
        sun_vis = clamp((s_alt + 22.0) / 48.0, 0.0, 1.0)
        # Wide behind-limb golden scatter always illuminates space above horizon
        sc_g = (0.35 + 0.65 * sun_vis) * flare_strength
        add_radial_glow(buf, ssx, ssy, 290, 210, (0.95 * sc_g, 0.52 * sc_g, 0.20 * sc_g), 2.1, clip_x=(x_start, x_end))
        add_radial_glow(buf, ssx, ssy, 92, 92, (2.2 * sc_g, 1.55 * sc_g, 0.90 * sc_g), 3.0, clip_x=(x_start, x_end))
        add_radial_glow(buf, ssx, ssy, 24, 24, (5.2 * sc_g, 4.8 * sc_g, 4.1 * sc_g), 3.6, clip_x=(x_start, x_end))

    # Solid Earth sphere masking & textured day/terminator/night shader
    e_alpha = np.clip((radius - dist) * 1.15 + 0.5, 0.0, 1.0)
    if float(e_alpha.max()) > 0.001:
        nx = dx / radius
        ny = dy / radius
        nz = np.sqrt(np.maximum(0.0, 1.0 - np.minimum(1.0, nx * nx + ny * ny)))

        eh, ew = assets["e_land"].shape
        lon = (np.arctan2(nx, nz + 0.45) * 1.65 + scroll_x) % 1.0
        lat = (np.arcsin(np.clip(ny, -1.0, 1.0)) * 2.15 + 0.92) % 1.0
        tx = np.clip((lon * (ew - 1)).astype(np.int32), 0, ew - 1)
        ty = np.clip((lat * (eh - 1)).astype(np.int32), 0, eh - 1)

        land_v = assets["e_land"][ty, tx]
        cloud_v = assets["e_clouds"][ty, tx]
        city_v = assets["e_cities"][ty, tx]

        ndotl = nx * sdx + ny * sdy + nz * sdz
        day = np_smoothstep(-0.08, 0.28, ndotl)
        term = np.exp(-(((ndotl - 0.02) / 0.14) ** 2))
        night = 1.0 - np_smoothstep(-0.14, 0.08, ndotl)

        # Ocean & continent albedo
        land_m = np_smoothstep(0.51, 0.60, land_v)
        ocean = np.array([0.04, 0.16, 0.39], dtype=np.float32)[None, None, :]
        land_c = np.array([0.22, 0.28, 0.20], dtype=np.float32)[None, None, :]
        desert_m = np_smoothstep(0.64, 0.78, land_v)
        land_c = land_c * (1.0 - desert_m[:, :, None]) + np.array([0.46, 0.37, 0.24], dtype=np.float32)[None, None, :] * desert_m[:, :, None]
        surf = ocean * (1.0 - land_m[:, :, None]) + land_c * land_m[:, :, None]

        # Swirled sunlit white clouds + warm terminator glow on cloud tops
        cloud_col = (
            np.array([0.92, 0.96, 1.02], dtype=np.float32)[None, None, :] * day[:, :, None]
            + np.array([1.15, 0.56, 0.28], dtype=np.float32)[None, None, :] * (term * 0.72)[:, :, None]
        )
        lit_surf = (
            surf * (0.04 + 0.98 * day[:, :, None])
            + surf * term[:, :, None] * np.array([1.2, 0.55, 0.26], dtype=np.float32)[None, None, :] * 0.5
        )
        planet = lit_surf * (1.0 - cloud_v[:, :, None] * 0.84) + cloud_col * (cloud_v[:, :, None] * 0.84)

        # Twinkling golden city lights peeking through clear night sky
        c_vis = city_v * night * (1.0 - cloud_v * 0.72) * city_gain
        planet += c_vis[:, :, None] * np.array([1.55, 1.02, 0.42], dtype=np.float32)[None, None, :]

        # Inner blue atmospheric Fresnel haze hugging the curved rim
        fres = np.maximum(0.0, 1.0 - nz) ** 2.6
        planet += (fres * (0.20 + 0.68 * day))[:, :, None] * np.array([0.28, 0.68, 1.25], dtype=np.float32)[None, None, :]
        planet += (fres * warm_arc * 0.95)[:, :, None] * np.array([1.55, 0.76, 0.24], dtype=np.float32)[None, None, :]

        roi = buf[:, x_start:x_end]
        roi *= 1.0 - e_alpha[:, :, None]
        roi += planet * e_alpha[:, :, None]

    # Cinematic anamorphic cyan-gold horizontal lens flare once sun breaches horizon
    if sun_screen is not None and sun_vis > 0.16 and flare_strength > 0.05:
        ssx, ssy = sun_screen
        fl = ((sun_vis - 0.16) / 0.84) ** 1.25 * flare_strength
        dy_s = yy - ssy
        dx_s = xx - ssx
        streak_c = np.exp(-((dy_s / 3.2) ** 2)) * np.exp(-np.abs(dx_s) / 290.0)
        streak_w = np.exp(-((dy_s / 13.0) ** 2)) * np.exp(-np.abs(dx_s) / 180.0)
        buf[:, x_start:x_end] += (
            streak_c[:, :, None] * np.array([0.55, 1.05, 1.85], dtype=np.float32)[None, None, :] * (1.15 * fl)
            + streak_w[:, :, None] * np.array([1.35, 0.88, 0.45], dtype=np.float32)[None, None, :] * (0.42 * fl)
        )
        # Diamond-ring glare crossing in front of Earth edge
        add_radial_glow(buf, ssx, ssy, 58, 58, (2.2 * fl, 1.75 * fl, 1.15 * fl), 2.8, clip_x=(x_start, x_end))
        # Subtle aperture lens ghosts along axis toward panel center
        pcx, pcy = (x_start + x_end) * 0.5, H * 0.5
        for mult, rad, gcol in [
            (-0.42, 26, (0.14, 0.28, 0.46)),
            (-0.88, 42, (0.12, 0.20, 0.16)),
            (-1.35, 18, (0.28, 0.19, 0.10)),
        ]:
            gx = pcx + (ssx - pcx) * mult
            gy = pcy + (ssy - pcy) * mult
            add_radial_glow(buf, gx, gy, rad, rad,
                            (gcol[0] * fl, gcol[1] * fl, gcol[2] * fl), 1.9, clip_x=(x_start, x_end))


# ---------------------------------------------------------------------------
# Volumetric Deluge & Vent Cloud Helpers
# ---------------------------------------------------------------------------
def draw_cryo_vent(buf, assets, ox, oy, t, strength=1.0, wind_x=-58.0, clip_x=None):
    """Drifting backlit blue-white cryogenic LOX vapor stream."""
    if strength <= 0.02:
        return
    pd, ps = assets["puff_d"], assets["puff_s"]
    for i in range(11):
        age = ((t * 0.46 + i / 11.0) % 1.0)
        px = ox + wind_x * (age ** 1.15)
        py = oy + 11.0 * math.sin(age * 4.5 + i * 0.9) - 18.0 * (age ** 1.3)
        rx = 9.0 + age * 40.0
        ry = 6.5 + age * 22.0
        al = math.sin(age * math.pi) * 0.30 * strength
        stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, rx, ry,
                   (0.54, 0.62, 0.78), (1.02, 0.94, 0.92), al, clip_x=clip_x)


def draw_deluge_clouds(buf, assets, cx, pad_y, t, elapsed, intensity, clip_x=None):
    """Massive billowing left/right exhaust trench deluge clouds lit incandescently from within."""
    if intensity <= 0.01 or elapsed <= 0.0:
        return
    pd, ps = assets["puff_d"], assets["puff_s"]
    spread = min(1.0, elapsed / 3.4)
    n_puffs = 34
    for i in range(n_puffs):
        side = -1.0 if (i % 2 == 0) else 1.0
        k = i // 2
        frac = (k + ((elapsed * 0.55 + k * 0.13) % 1.0) * 0.38) / (n_puffs * 0.5)
        dist = (18.0 + frac * 540.0) * (0.28 + 0.72 * spread)
        px = cx + side * dist
        billow = (frac ** 0.72) * 105.0 * (0.4 + 0.6 * spread)
        py = pad_y - 12.0 - billow * (0.55 + 0.45 * abs(math.sin(k * 1.7 + t * 0.9)))
        rx = 42.0 + frac * 112.0 * (0.5 + 0.5 * spread)
        ry = 30.0 + frac * 78.0 * (0.5 + 0.5 * spread)
        heat = max(0.0, 1.0 - frac * 1.55) * (1.55 * intensity)
        al = (1.0 - frac * 0.52) * 0.76 * min(1.0, elapsed * 1.8) * intensity
        c_dark = (0.18 + 0.25 * heat * 0.4, 0.18 + 0.13 * heat * 0.4, 0.24)
        c_lit = (0.96, 0.68, 0.48)
        stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, rx, ry, c_dark, c_lit,
                   al, col_heat=(1.45, 0.62, 0.18), heat_amt=heat, clip_x=clip_x)


def draw_sparks(buf, assets, ox, oy, t, start_t, count, speed_scale,
                color=(2.6, 1.55, 0.55), radial=True, clip_x=None):
    """Fast additive glowing spark/ember streaks."""
    dt = t - start_t
    if dt < 0.0:
        return
    sp = assets["sparks"]
    bh, bw = buf.shape[:2]
    min_x = 0 if clip_x is None else max(0, int(clip_x[0]))
    max_x = bw if clip_x is None else min(bw, int(clip_x[1]))
    col = np.asarray(color, dtype=np.float32)
    for i in range(count):
        if radial:
            age = dt * (0.65 + 0.75 * sp["phase"][i])
            if age > 1.35:
                continue
            ang = sp["ang"][i]
            vx = math.cos(ang) * sp["spd"][i] * speed_scale
            vy = math.sin(ang) * sp["spd"][i] * speed_scale
            px = ox + vx * age
            py = oy + vy * age + 42.0 * age * age * 0.15
            fade = max(0.0, 1.0 - age / 1.35) ** 1.4
        else:
            age = (dt * 1.25 + sp["phase"][i]) % 1.0
            vx = sp["side"][i] * sp["spd"][i] * speed_scale
            vy = -abs(sp["elev"][i]) * speed_scale * 0.36
            px = ox + vx * (age ** 0.85)
            py = oy + vy * age + 28.0 * age * age
            fade = math.sin(age * math.pi)
        ix, iy = int(px), int(py)
        r = max(1, int(sp["size"][i]))
        if min_x + r < ix < max_x - r and r < iy < bh - r:
            buf[iy - r : iy + r + 1, ix - r : ix + r + 1] += col * (fade * 0.55)
            buf[iy, ix] += col * (fade * 1.2)


# ---------------------------------------------------------------------------
# Act Renderers (0.0s .. 24.0s)
# ---------------------------------------------------------------------------
def render_act_pad_liftoff(buf, assets, t):
    """Acts 1 & 2 (0.0..8.5s): Dawn launchpad countdown -> 33-Raptor ignition & liftoff."""
    # Slow dolly-in during countdown, then upward tracking tilt as Starship clears the tower
    liftoff_t = max(0.0, t - 4.45)
    rocket_climb = (liftoff_t ** 2.18) * 34.5
    cam_y = max(0.0, (rocket_climb - 145.0) * 0.90)

    # 33-Raptor staggered ignition ramp (t = 3.55 .. 4.15)
    ig_center = smoothstep(3.55, 3.78, t)
    ig_mid = smoothstep(3.72, 3.96, t)
    ig_outer = smoothstep(3.86, 4.12, t)
    thrust = 0.16 * ig_center + 0.30 * ig_mid + 0.54 * ig_outer
    flick = 0.92 + 0.08 * math.sin(t * 64.0) + 0.05 * math.cos(t * 107.0)
    pad_dist_fade = math.exp(-rocket_climb / 420.0)
    ig_glow = thrust * flick * (0.35 + 0.65 * pad_dist_fade)

    tower_x = 556.0
    stack_x = 678.0
    pad_y = 604.0
    olm_y = 540.0
    top_y = 128.0
    arm_y = 336.0

    # Dawn environment with Gulf reflections & ignition sky illumination
    draw_starbase_env(
        buf, assets, t, assets["dawn_sky"],
        sun_pos=(960.0, 520.0), sun_col=(1.42, 0.80, 0.42),
        horizon_y=528.0, pad_y=pad_y, ig_glow=ig_glow,
        ig_x=stack_x, ig_y=olm_y - min(rocket_climb, 220.0) * 0.4, cam_y=cam_y,
    )

    # Water deluge pre-activation steam mist (t = 2.4..4.4)
    if t > 2.35 and cam_y < 420:
        pre = smoothstep(2.35, 3.65, t) * (1.0 - smoothstep(4.2, 5.2, t))
        if pre > 0.01:
            pd, ps = assets["puff_d"], assets["puff_s"]
            for i in range(14):
                side = -1.0 if i % 2 == 0 else 1.0
                f = (i // 2) / 7.0
                px = stack_x + side * (16.0 + f * 185.0 * pre)
                py = pad_y + cam_y - 10.0 - 24.0 * pre * abs(math.sin(i * 1.3 + t * 2.4))
                stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, 28 + f * 40, 18 + f * 26,
                           (0.36, 0.40, 0.50), (0.95, 0.78, 0.68), 0.36 * pre)

    # Mechazilla tower back/front layers
    qd_open = smoothstep(4.2, 5.4, t)
    arm_open = lerp(0.18, 0.62, smoothstep(4.6, 6.2, t))
    t_back, t_front, strobe = draw_mechazilla_layers(
        tower_x, stack_x, top_y + cam_y, pad_y + cam_y, olm_y + cam_y, arm_y + cam_y,
        arm_open=arm_open, qd_open=qd_open, ig_glow=ig_glow, t=t,
    )
    blend_rgba(buf, t_back, x0=0, y0=0, rgb_gain=1.10)

    # Cryogenic LOX vent plumes streaming in dawn breeze before liftoff
    vent_s = 1.0 - smoothstep(4.5, 5.6, t)
    if vent_s > 0.02:
        draw_cryo_vent(buf, assets, stack_x - 16, olm_y - 252 + cam_y, t, 1.05 * vent_s, wind_x=-92.0)
        draw_cryo_vent(buf, assets, stack_x + 15, olm_y - 118 + cam_y, t + 0.7, 0.72 * vent_s, wind_x=-65.0)
        draw_cryo_vent(buf, assets, stack_x - 14, olm_y - 312 + cam_y, t + 1.5, 0.65 * vent_s, wind_x=-78.0)

    # Build full Starship stack (Super Heavy + Ship)
    b_h, s_h, rad = 216.0, 152.0, 16.5
    sun_c = (lerp(1.0, 1.15, ig_glow), lerp(0.76, 0.66, ig_glow), lerp(0.54, 0.38, ig_glow))
    booster, b_top, b_bot = make_booster_sprite(
        b_h, rad, assets["ring_var"], light_x=0.72, sun_col=sun_c,
        sky_col=(0.24, 0.34, 0.62), under_glow=thrust * 0.95,
        frost=lerp(0.85, 0.55, smoothstep(4.5, 8.5, t)), engine_glow=thrust * 1.4,
    )
    ship, s_top, s_bot = make_ship_sprite(
        s_h, rad, assets["ring_var"], light_x=0.72, sun_col=sun_c,
        sky_col=(0.24, 0.34, 0.62), under_glow=thrust * 0.35,
        frost=0.48, tile_side=-1.0,
    )

    noz_y = olm_y - rocket_climb + cam_y
    b_cy = noz_y - b_bot
    joint_y = b_cy - b_top
    s_cy = joint_y - s_bot

    # Slight aerodynamic gravity-turn kick starting after clearing tower
    tilt_deg = 2.6 * smoothstep(6.2, 8.5, t)
    tr = math.radians(tilt_deg)
    exh_dx, exh_dy = -math.sin(tr), math.cos(tr)

    # 33-Raptor volumetric exhaust plume & crisp Mach shock diamonds
    if thrust > 0.01:
        plume_len = lerp(95.0, 395.0, smoothstep(3.6, 7.2, t)) * (0.45 + 0.55 * thrust)
        # Main merged cluster jet with 8 crisp Mach shock diamonds
        draw_plume(buf, stack_x, noz_y + 4, exh_dx, exh_dy,
                   plume_len, rad * (0.98 + 0.30 * thrust),
                   intensity=thrust * 1.38, t=t, n_diamonds=8, vacuum=0.0, warm_mix=0.46)
        # Twin flanking outer-ring Raptor filaments for 33-engine thickness
        for off in (-9.0, 9.0):
            draw_plume(buf, stack_x + off, noz_y + 3, exh_dx + off * 0.004, exh_dy,
                       plume_len * 0.58, rad * 0.42,
                       intensity=ig_outer * 0.55, t=t + off * 0.1, n_diamonds=4, vacuum=0.0, warm_mix=0.32)

    # Composite rocket between back & front Mechazilla chopsticks
    blit_rotated_sprite(buf, booster, stack_x, b_cy, tilt_cw_deg=tilt_deg, rgb_gain=1.22)
    blit_rotated_sprite(buf, ship, stack_x + math.sin(tr) * (b_top + s_bot), s_cy,
                        tilt_cw_deg=tilt_deg, rgb_gain=1.24)
    blend_rgba(buf, t_front, x0=0, y0=0, rgb_gain=1.10)

    # Red aviation warning strobe halo
    if strobe[2] and 0 <= strobe[1] < H:
        add_radial_glow(buf, strobe[0], strobe[1], 18, 18, (1.4, 0.14, 0.10), 2.5)

    # Massive billowing exhaust trench deluge steam & fiery incandescent core
    if t > 3.55:
        el = t - 3.55
        if pad_y + cam_y < H + 160:
            draw_deluge_clouds(buf, assets, stack_x, pad_y + cam_y, t, el,
                               intensity=min(1.0, el * 2.2) * (0.55 + 0.45 * pad_dist_fade))
            # Incandescent white-gold flash under OLM ring
            add_radial_glow(buf, stack_x, pad_y + cam_y - 18, 175, 58,
                            (2.2 * ig_glow, 1.25 * ig_glow, 0.52 * ig_glow), 2.3)
            draw_sparks(buf, assets, stack_x, pad_y + cam_y - 16, t, 3.65,
                        count=95, speed_scale=460.0, radial=False)

    # Rising exhaust trail clouds behind ascending rocket (t > 5.8s)
    if t > 5.7:
        pd, ps = assets["puff_d"], assets["puff_s"]
        for i in range(12):
            f = i / 12.0
            py = noz_y + 150.0 + f * 310.0
            if py > H + 80:
                continue
            px = stack_x - f * 22.0 + math.sin(i * 2.3 + t * 2.8) * 14.0
            rr = 34.0 + f * 72.0
            heat = max(0.0, 1.0 - f * 1.4) * 0.95
            stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, rr * 1.15, rr * 0.85,
                       (0.32, 0.30, 0.36), (1.02, 0.78, 0.58), 0.50 * (1.0 - f * 0.4),
                       col_heat=(1.35, 0.68, 0.25), heat_amt=heat)

    # Acoustic camera shake peaking at 33-engine ignition & tower clear
    shake_amp = 0.0
    if t > 3.55:
        ign_kick = math.exp(-((t - 3.95) / 0.55) ** 2) * 9.5
        roar_s = thrust * (2.6 + 3.2 * pad_dist_fade)
        shake_amp = ign_kick + roar_s
    chroma = 3 if (3.72 < t < 4.45) else (1 if (4.45 <= t < 5.2) else 0)
    return shake_amp, chroma


def render_act_maxq(buf, assets, t):
    """Act 3 (8.5..12.2s): High-altitude supersonic chase shot with Max-Q vapor cone."""
    lt = (t - 8.5) / 3.7  # 0..1
    xx, yy = assets["xx"], assets["yy"]

    # Deep tilted stratosphere gradient (dark starry indigo top-left -> bright cyan haze bottom-right)
    diag = np.clip((xx * 0.42 + yy * 0.90) / (W * 0.42 + H * 0.90), 0.0, 1.0)
    stops_p = np.array([0.0, 0.34, 0.64, 0.84, 1.0], dtype=np.float32)
    stops_c = np.array([
        [0.015, 0.032, 0.11],
        [0.035, 0.10, 0.28],
        [0.11, 0.28, 0.58],
        [0.42, 0.66, 0.92],
        [0.88, 0.94, 1.04],
    ], dtype=np.float32)
    for c in range(3):
        buf[:, :, c] = np.interp(diag, stops_p, stops_c[:, c])

    # Crisp upper-stratosphere stars peeking through dark top-left sky
    st_mask = np.clip((0.46 - diag) / 0.46, 0.0, 1.0) ** 1.4
    buf += assets["stars"] * (st_mask * 0.85)[:, :, None]

    # Racing sunlit lower cloud deck streaming rapidly bottom-left
    sx_off = int(t * 240.0) % W
    sy_off = int(-t * 145.0) % H
    cl = assets["clouds_high"][(np.arange(H) + sy_off) % H][:, (np.arange(W) + sx_off) % W]
    deck_m = np_smoothstep(0.68, 0.92, diag) * np_smoothstep(0.38, 0.78, cl) * 0.72
    buf = buf * (1.0 - deck_m[:, :, None]) + np.array([1.05, 1.04, 1.08], dtype=np.float32)[None, None, :] * deck_m[:, :, None]

    # High-altitude sun glare cresting upper-right
    add_radial_glow(buf, 1120, 115, 360, 290, (0.48, 0.56, 0.78), 1.8)
    add_radial_glow(buf, 1140, 100, 95, 95, (1.4, 1.38, 1.25), 3.0)

    # Diagonal rocket pose (slicing bottom-left -> upper-right)
    tilt_deg = lerp(47.0, 56.0, lt)
    tr = math.radians(tilt_deg)
    nose_dx, nose_dy = math.sin(tr), -math.cos(tr)
    exh_dx, exh_dy = -nose_dx, -nose_dy
    right_dx, right_dy = math.cos(tr), math.sin(tr)

    # Slight smooth chase-cam push across frame
    jx = lerp(635.0, 690.0, lt)
    jy = lerp(378.0, 338.0, lt)
    rad = 22.0
    b_h, s_h = 278.0, 198.0

    booster, b_top, b_bot = make_booster_sprite(
        b_h, rad, assets["ring_var"], light_x=0.68,
        sun_col=(1.08, 0.98, 0.88), sky_col=(0.18, 0.42, 0.85),
        under_glow=0.52, frost=0.38, scorch=0.06, engine_glow=1.35,
    )
    ship, s_top, s_bot = make_ship_sprite(
        s_h, rad, assets["ring_var"], light_x=0.68,
        sun_col=(1.10, 1.00, 0.90), sky_col=(0.18, 0.42, 0.85),
        under_glow=0.14, frost=0.22, tile_side=-1.0, rim_boost=0.35,
    )

    b_cx = jx - nose_dx * b_top
    b_cy = jy - nose_dy * b_top
    s_cx = jx + nose_dx * s_bot
    s_cy = jy + nose_dy * s_bot
    noz_x = b_cx + exh_dx * b_bot
    noz_y = b_cy + exh_dy * b_bot

    # Long shimmering supersonic exhaust trail & under-expanded methalox plume
    vac = lerp(0.08, 0.34, lt)
    draw_plume(buf, noz_x, noz_y, exh_dx, exh_dy, 620.0, rad * 1.18,
               intensity=1.45, t=t, n_diamonds=8, vacuum=vac, warm_mix=lerp(0.32, 0.14, lt))
    # Faint contrail ribbon continuing down-left
    pd, ps = assets["puff_d"], assets["puff_s"]
    for i in range(9):
        f = (i + (t * 8.5 % 1.0)) / 9.0
        px = noz_x + exh_dx * (260.0 + f * 390.0)
        py = noz_y + exh_dy * (260.0 + f * 390.0)
        rr = 42.0 + f * 65.0
        stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, rr, rr,
                   (0.62, 0.72, 0.92), (1.12, 1.02, 0.98), 0.24 * (1.0 - f * 0.7))

    # Composite full diagonal stack
    blit_rotated_sprite(buf, booster, b_cx, b_cy, tilt_cw_deg=tilt_deg, rgb_gain=1.24)
    blit_rotated_sprite(buf, ship, s_cx, s_cy, tilt_cw_deg=tilt_deg, rgb_gain=1.26)

    # Max-Q Prandtl-Glauert transonic condensation vapor cones! (peak at t = 10.35s)
    mq = math.exp(-((t - 10.35) / 0.88) ** 2)
    if mq > 0.03:
        for anchor_off, cone_len, cone_rad, c_str in [
            (s_bot + s_top * 0.34, 155.0, 128.0, 0.86),  # Nosecone shoulder primary cone
            (0.0, 118.0, 96.0, 0.56),                    # Interstage / grid-fin secondary collar
        ]:
            ax = jx + nose_dx * anchor_off
            ay = jy + nose_dy * anchor_off
            x0, x1 = max(0, int(ax - 220)), min(W, int(ax + 220))
            y0, y1 = max(0, int(ay - 220)), min(H, int(ay + 220))
            if x0 < x1 and y0 < y1:
                rx = xx[y0:y1, x0:x1] - ax
                ry = yy[y0:y1, x0:x1] - ay
                sa = rx * exh_dx + ry * exh_dy  # distance behind collar apex
                ua = np.abs(rx * right_dx + ry * right_dy)
                sa_n = sa / cone_len
                # Shuddering Mach cone surface
                jitter = 1.0 + 0.07 * np.sin(ua * 0.14 - t * 62.0)
                cone_r = (rad * 0.95 + np.maximum(sa, 0.0) * (cone_rad / cone_len)) * jitter
                ring = np.exp(-0.5 * ((ua - cone_r) / (11.0 + np.maximum(sa_n, 0.0) * 18.0)) ** 2)
                fill = np.exp(-0.5 * (ua / np.maximum(cone_r, 1.0)) ** 2) * 0.38
                axial = np_smoothstep(-4.0, 14.0, sa) * np.exp(-2.3 * np.maximum(sa_n, 0.0))
                # Soft turbulent striations
                stri = 0.72 + 0.28 * np.sin(ua * 0.32 + sa * 0.18 - t * 48.0)
                vm = (ring + fill) * axial * stri * mq * c_str
                vc = np.array([1.18, 1.30, 1.48], dtype=np.float32)[None, None, :]
                roi = buf[y0:y1, x0:x1]
                a = np.clip(vm * 0.62, 0.0, 0.82)
                roi *= 1.0 - a[:, :, None]
                roi += vc * a[:, :, None]

        # Subtle supersonic bow shockwave arc off nose tip
        ntx = jx + nose_dx * (s_bot + s_top + 6)
        nty = jy + nose_dy * (s_bot + s_top + 6)
        x0, x1 = max(0, int(ntx - 280)), min(W, int(ntx + 120))
        y0, y1 = max(0, int(nty - 120)), min(H, int(nty + 280))
        if x0 < x1 and y0 < y1:
            rx = xx[y0:y1, x0:x1] - ntx
            ry = yy[y0:y1, x0:x1] - nty
            sa = rx * exh_dx + ry * exh_dy
            ua = np.abs(rx * right_dx + ry * right_dy)
            bow_r = np.sqrt(np.maximum(0.0, sa)) * 12.8
            bow = np.exp(-((ua - bow_r) / 4.2) ** 2) * np_smoothstep(0.0, 18.0, sa) * np.exp(-sa / 190.0)
            buf[y0:y1, x0:x1] += (bow * mq * 0.42)[:, :, None] * np.array([0.85, 1.05, 1.35], dtype=np.float32)[None, None, :]

    # High-speed aerodynamic wind streak lines whipping past camera
    rng_s = assets["sparks"]
    for i in range(28):
        age = ((t * 4.2 + rng_s["phase"][i] * 3.0) % 1.0)
        lat = (i - 14.0) * 52.0
        px = W * 0.5 + right_dx * lat + nose_dx * (480.0 - age * 1100.0)
        py = H * 0.5 + right_dy * lat + nose_dy * (480.0 - age * 1100.0)
        ix, iy = int(px), int(py)
        if 40 < ix < W - 40 and 40 < iy < H - 40:
            for k in range(18):
                sx = int(px + exh_dx * k * 2.2)
                sy = int(py + exh_dy * k * 2.2)
                if 0 <= sx < W and 0 <= sy < H:
                    buf[sy, sx] += np.array([0.16, 0.22, 0.30], dtype=np.float32) * (0.4 + 0.6 * mq)

    # Write modified buf back cleanly in-place
    shake_amp = 1.6 + 6.4 * mq
    chroma = 2 if mq > 0.62 else (1 if mq > 0.32 else 0)
    return buf, shake_amp, chroma


def render_act_hotstage(buf, assets, t):
    """Act 4 (12.2..15.8s): Near-vacuum hot-staging separation, plasma vent blast & flip."""
    lt = t - 12.2  # 0..3.6s
    # Pitch-black deep space with rich starfield
    buf[:] = assets["stars"] * 1.15 + np.array([0.008, 0.012, 0.026], dtype=np.float32)[None, None, :]

    # Sweeping luminous curved Earth limb across bottom-right
    draw_earth_horizon(
        buf, assets, ecx=1060.0, ecy=1520.0, radius=1040.0,
        sun_dir=(0.72, -0.45, 0.52), scroll_x=0.14 + lt * 0.004,
        sun_screen=None, city_gain=0.65, flare_strength=0.45,
    )

    base_tilt = 58.0
    tr = math.radians(base_tilt)
    nose_dx, nose_dy = math.sin(tr), -math.cos(tr)
    exh_dx, exh_dy = -nose_dx, -nose_dy
    right_dx, right_dy = math.cos(tr), math.sin(tr)

    # Separation physics: hot-stage ignition hits hard at t = 13.0s!
    sep_t = max(0.0, t - 13.0)
    sep_dist = (sep_t ** 1.72) * 86.0
    hs_flash = math.exp(-((t - 13.06) / 0.24) ** 2)
    hs_ring = smoothstep(12.96, 13.06, t) * math.exp(-sep_t / 0.72)

    # Booster initiates graceful clockwise flip after clearing Ship
    flip_deg = 122.0 * smootherstep(13.35, 15.8, t)
    b_tilt = base_tilt + flip_deg
    btr = math.radians(b_tilt)
    b_ndx, b_ndy = math.sin(btr), -math.cos(btr)
    b_edx, b_edy = -b_ndx, -b_ndy
    b_rdx, b_rdy = math.cos(btr), math.sin(btr)

    # MECO (33 -> 3 center engines at 12.2..12.6), then 13-engine boostback relight at 14.9s
    b_meco = lerp(1.0, 0.28, smoothstep(12.2, 12.65, t))
    b_bb = smoothstep(14.85, 15.25, t)
    b_thrust = b_meco * (1.0 - 0.55 * smoothstep(13.2, 14.2, t)) + 0.85 * b_bb
    s_thrust = smoothstep(12.96, 13.18, t)

    jx, jy = 620.0, 355.0
    rad = 19.5
    b_h, s_h = 248.0, 178.0

    # Sprites dynamically lit by hot-stage golden blast + crisp sunlight + blue earthshine
    hs_tint = (1.12 + 0.55 * hs_flash, 1.00 + 0.20 * hs_flash, 0.90 - 0.15 * hs_flash)
    booster, b_top, b_bot = make_booster_sprite(
        b_h, rad, assets["ring_var"], light_x=0.64, sun_col=hs_tint,
        sky_col=(0.14, 0.34, 0.72), under_glow=b_thrust * 0.45 + hs_ring * 0.2,
        frost=0.18, scorch=0.16 + 0.12 * smoothstep(13.0, 15.0, t),
        hs_glow=hs_ring * 1.9, engine_glow=b_thrust * 1.25,
    )
    ship, s_top, s_bot = make_ship_sprite(
        s_h, rad, assets["ring_var"], light_x=0.64, sun_col=hs_tint,
        sky_col=(0.14, 0.34, 0.72), under_glow=s_thrust * 0.65 + hs_flash * 0.9,
        frost=0.08, tile_side=-1.0, rim_boost=0.48,
    )

    b_cx = jx - nose_dx * (b_top + sep_dist * 0.38)
    b_cy = jy - nose_dy * (b_top + sep_dist * 0.38) + (sep_t ** 1.6) * 14.0
    s_cx = jx + nose_dx * (s_bot + sep_dist * 0.68)
    s_cy = jy + nose_dy * (s_bot + sep_dist * 0.68)

    b_noz_x, b_noz_y = b_cx + b_edx * b_bot, b_cy + b_edy * b_bot
    b_top_x, b_top_y = b_cx + b_ndx * b_top, b_cy + b_ndy * b_top
    s_noz_x, s_noz_y = s_cx + exh_dx * s_bot, s_cy + exh_dy * s_bot

    # Super Heavy ghostly vacuum plume (3 center engines -> 13 boostback flare)
    draw_plume(buf, b_noz_x, b_noz_y, b_edx, b_edy, 290.0 + 180.0 * b_bb,
               rad * (0.72 + 0.42 * b_bb), intensity=b_thrust * 0.85,
               t=t, n_diamonds=2, vacuum=0.88, warm_mix=0.12)

    # Starship colossal luminous space-jellyfish vacuum plume after hot-staging!
    if s_thrust > 0.01:
        p_len = lerp(110.0, 460.0, smoothstep(13.0, 14.8, t))
        draw_plume(buf, s_noz_x, s_noz_y, exh_dx, exh_dy, p_len,
                   rad * 0.92, intensity=s_thrust * 1.18,
                   t=t, n_diamonds=2, vacuum=0.94, warm_mix=0.18 * (1.0 - smoothstep(13.0, 14.2, t)))

    # Hot-stage radial plasma blast shooting perpendicular out of interstage vents!
    if hs_ring > 0.015:
        for side in (-1.0, 1.0):
            fan_len = 85.0 + 230.0 * smoothstep(12.98, 13.65, t)
            draw_plume(buf, b_top_x, b_top_y, right_dx * side, right_dy * side,
                       fan_len, 16.0 + 26.0 * hs_ring,
                       intensity=hs_ring * 1.55, t=t + side, n_diamonds=0,
                       vacuum=0.62, warm_mix=0.88)
        # Expanding glowing shock ring at separation plane
        add_radial_glow(buf, jx, jy, 240 * (0.4 + 0.8 * sep_t), 190 * (0.4 + 0.8 * sep_t),
                        (1.8 * hs_flash, 0.98 * hs_flash, 0.36 * hs_flash), 2.2)
        add_radial_glow(buf, b_top_x, b_top_y, 92, 92,
                        (2.8 * hs_ring, 1.55 * hs_ring, 0.62 * hs_ring), 2.6)

    # Cold-gas RCS thruster puffs spinning Super Heavy during boostback flip
    rcs_on = smoothstep(13.3, 13.6, t) * (1.0 - smoothstep(15.0, 15.5, t))
    if rcs_on > 0.04:
        draw_plume(buf, b_top_x - b_rdx * (rad * 0.9), b_top_y - b_rdy * (rad * 0.9),
                   -b_rdx, -b_rdy, 88.0 * rcs_on, 4.5,
                   intensity=0.45 * rcs_on, t=t, n_diamonds=0, vacuum=0.85, warm_mix=0.0)

    # Glowing hot-stage slag sparks drifting between vehicles
    if t > 13.0:
        draw_sparks(buf, assets, jx, jy, t, 13.0, count=85, speed_scale=290.0,
                    color=(2.6, 1.45, 0.48), radial=True)

    # Composite separating vehicles
    blit_rotated_sprite(buf, booster, b_cx, b_cy, tilt_cw_deg=b_tilt, rgb_gain=1.22)
    blit_rotated_sprite(buf, ship, s_cx, s_cy, tilt_cw_deg=base_tilt, rgb_gain=1.26)

    # Brief blazing hot-stage screen bloom
    if hs_flash > 0.02:
        add_radial_glow(buf, jx, jy, 520, 360,
                        (0.55 * hs_flash, 0.30 * hs_flash, 0.12 * hs_flash), 1.8)

    shake_amp = hs_flash * 7.8 + b_bb * 1.4 * math.exp(-max(0.0, t - 15.0) * 2.5)
    chroma = 3 if hs_flash > 0.45 else (1 if hs_flash > 0.18 else 0)
    return shake_amp, chroma


def render_act_catch_and_orbit(buf, assets, t):
    """
    Acts 5 & 6 (15.8..24.0s):
      - 15.8..18.2s: Full-frame Super Heavy supersonic descent, sonic boom & landing burn.
      - 18.2..18.9s: Smooth animated split-wipe opening right panel (x: 1280 -> 640).
      - 18.9..24.0s: Dual Triumph — Mechazilla Chopstick Catch (left) ALONGSIDE
                     Starship Orbital Sunrise (right), synced climax at t = 20.60s!
    """
    wipe = smootherstep(18.2, 18.9, t)
    split_x = int(round(W - wipe * (W - 640)))

    # ------------------------------------------------------------------
    # LEFT PANEL (0 .. split_x): Starbase Super Heavy Landing & Catch
    # ------------------------------------------------------------------
    tower_x = 248.0
    catch_x = 374.0
    pad_y = 602.0
    olm_y = 542.0
    top_y = 148.0
    arm_y = 266.0  # exact catch-pin contact height

    b_h, rad = 246.0, 17.0
    pin_above_center = b_h * 0.5 - b_h * 0.135  # matches make_booster_sprite catch pin
    caught_cy = arm_y + pin_above_center        # pins lock dead-on arm_y!

    # Landing trajectory: brisk diagonal brake dive -> smooth hover settle -> catch @ 20.60s
    catch_t = 20.60
    if t < catch_t:
        u = (t - 15.8) / (catch_t - 15.8)  # 0..1
        # Rapid initial descent, smooth exponential deceleration into chopsticks
        ease_y = 1.0 - (1.0 - u) ** 2.65
        ease_x = 1.0 - (1.0 - u) ** 2.35
        bx = lerp(552.0, catch_x, ease_x)
        by = lerp(-75.0, caught_cy, ease_y)
        # Positive CW tilt brakes down-left lateral velocity, straightening cleanly at hover
        b_tilt = 16.5 * ((1.0 - u) ** 1.9) + 1.1 * math.sin(t * 2.8) * (1.0 - u)
    else:
        dt_c = t - catch_t
        # Microscopic damped pendulum swing pivoting cleanly beneath the catch pins
        b_tilt = 1.75 * math.sin(dt_c * 9.2) * math.exp(-dt_c * 1.65)
        tr_c = math.radians(b_tilt)
        bx = catch_x - math.sin(tr_c) * pin_above_center
        by = arm_y + math.cos(tr_c) * pin_above_center

    # Landing burn throttle profile: 13 engines @ 16.45s -> 3 center @ 17.85s -> cutoff @ 20.85s
    burn_13 = smoothstep(16.42, 16.65, t) * (1.0 - smoothstep(17.75, 18.10, t))
    burn_3 = smoothstep(16.42, 16.62, t) * (1.0 - smoothstep(20.72, 21.08, t))
    thrust = 0.72 * burn_13 + 0.56 * burn_3
    # Subtle engine gimbal flicker during final translation
    gimbal_deg = 4.2 * math.sin(t * 4.5) * smoothstep(17.8, 18.6, t) * (1.0 - smoothstep(20.4, 20.7, t))

    btr = math.radians(b_tilt)
    b_edx, b_edy = -math.sin(btr), math.cos(btr)
    gtr = math.radians(b_tilt + gimbal_deg)
    g_edx, g_edy = -math.sin(gtr), math.cos(gtr)

    noz_x = bx + b_edx * (b_h * 0.5)
    noz_y = by + b_edy * (b_h * 0.5)
    ground_prox = clamp(1.0 - max(0.0, pad_y - noz_y) / 340.0, 0.0, 1.0)
    ig_glow = thrust * (0.28 + 0.62 * ground_prox)

    draw_starbase_env(
        buf, assets, t, assets["catch_sky"],
        sun_pos=(96.0, 496.0), sun_col=(1.36, 0.96, 0.64),
        horizon_y=528.0, pad_y=pad_y, ig_glow=ig_glow,
        ig_x=noz_x, ig_y=min(pad_y, noz_y + 45), x_max=split_x,
    )

    # Chopstick arms wait wide open (1.0), then swing clamped shut onto catch pins (0.0) @ 20.60s!
    arm_open = 1.0 - smootherstep(19.55, catch_t, t)
    t_back, t_front, strobe = draw_mechazilla_layers(
        tower_x, catch_x, top_y, pad_y, olm_y, arm_y,
        arm_open=arm_open, qd_open=0.92, ig_glow=ig_glow,
        sun_side=-1.0, show_olm=True, t=t, canvas_w=split_x,
    )
    blend_rgba(buf, t_back, x0=0, y0=0, rgb_gain=1.10, clip_x=(0, split_x))

    # Double sonic boom condensation shock rings during supersonic approach (t = 16.05..16.55s)
    for bt in (16.08, 16.24):
        s_age = t - bt
        if 0.0 < s_age < 0.42:
            sf = s_age / 0.42
            sr = 28.0 + sf * 185.0
            sx0, sx1 = max(0, int(bx - sr - 20)), min(split_x, int(bx + sr + 20))
            sy0, sy1 = max(0, int(by - sr - 20)), min(H, int(by + sr + 20))
            if sx0 < sx1 and sy0 < sy1:
                dx_s = assets["xx"][sy0:sy1, sx0:sx1] - bx
                dy_s = assets["yy"][sy0:sy1, sx0:sx1] - by
                rr_s = np.sqrt(dx_s * dx_s + (dy_s * 1.45) ** 2)
                ring = np.exp(-((rr_s - sr) / (6.5 + sf * 10.0)) ** 2) * (1.0 - sf) * 0.72
                buf[sy0:sy1, sx0:sx1] += ring[:, :, None] * np.array([1.15, 1.25, 1.40], dtype=np.float32)[None, None, :]

    # Landing burn volumetric exhaust plume & crisp Mach shock diamonds
    if thrust > 0.01:
        p_len = min(pad_y - noz_y + 42.0, lerp(165.0, 295.0, burn_13))
        p_rad = rad * (0.58 + 0.56 * burn_13)
        draw_plume(buf, noz_x, noz_y, g_edx, g_edy, max(45.0, p_len), p_rad,
                   intensity=thrust * 1.32, t=t, n_diamonds=6, vacuum=0.0,
                   warm_mix=0.44, clip_x=(0, split_x))

    # Scorched, flight-weathered Super Heavy Booster sprite
    booster, _, _ = make_booster_sprite(
        b_h, rad, assets["ring_var"], light_x=-0.58,
        sun_col=(1.10, 0.90, 0.68), sky_col=(0.28, 0.46, 0.72),
        under_glow=thrust * 0.95, frost=0.0, scorch=0.62,
        engine_glow=thrust * 1.35, grid_deploy=1.0, show_hotstage=False,
    )
    blit_rotated_sprite(buf, booster, bx, by, tilt_cw_deg=b_tilt, rgb_gain=1.20, clip_x=(0, split_x))

    # Front chopstick arm closes IN FRONT of Super Heavy!
    blend_rgba(buf, t_front, x0=0, y0=0, rgb_gain=1.10, clip_x=(0, split_x))
    if strobe[2] and strobe[0] < split_x:
        add_radial_glow(buf, strobe[0], strobe[1], 16, 16, (1.3, 0.14, 0.10), 2.5, clip_x=(0, split_x))

    # Swirling sunlit steam & golden flame wash under tower during landing & post-catch settle
    if t > 17.6:
        w_int = smoothstep(17.6, 19.2, t) * (1.0 - 0.52 * smoothstep(21.0, 23.9, t))
        heat_f = thrust * ground_prox
        pd, ps = assets["puff_d"], assets["puff_s"]
        for i in range(22):
            side = -1.0 if i % 2 == 0 else 1.0
            k = i // 2
            age = ((t * 0.42 + k * 0.09) % 1.0)
            px = catch_x + side * (12.0 + age * 255.0)
            py = pad_y - 10.0 - age * 115.0 - (18.0 * smoothstep(20.9, 23.8, t) * (k % 3))
            rr = 34.0 + age * 76.0
            h_amt = max(0.0, 1.0 - age * 1.65) * heat_f * 1.35
            al = math.sin(age * math.pi) * 0.60 * w_int
            stamp_puff(buf, pd[i % 4], ps[i % 4], px, py, rr * 1.15, rr * 0.80,
                       (0.38, 0.40, 0.46), (1.06, 0.92, 0.80), al,
                       col_heat=(1.45, 0.68, 0.22), heat_amt=h_amt, clip_x=(0, split_x))

    # Bright metallic spark burst right at the twin catch pins upon clamp (t = 20.60s)!
    if t >= catch_t:
        c_flash = math.exp(-((t - catch_t) / 0.16) ** 2)
        if c_flash > 0.02:
            for side in (-1, 1):
                add_radial_glow(buf, catch_x + side * (rad + 3), arm_y, 38, 28,
                                (2.8 * c_flash, 2.0 * c_flash, 0.95 * c_flash), 2.5, clip_x=(0, split_x))
        draw_sparks(buf, assets, catch_x - rad - 2, arm_y, t, catch_t,
                    count=34, speed_scale=150.0, color=(2.8, 1.9, 0.72), radial=True, clip_x=(0, split_x))
        draw_sparks(buf, assets, catch_x + rad + 2, arm_y, t, catch_t,
                    count=34, speed_scale=150.0, color=(2.8, 1.9, 0.72), radial=True, clip_x=(0, split_x))
        # Gentle white post-catch safing steam venting around engine skirt
        draw_cryo_vent(buf, assets, catch_x, noz_y - 6, t,
                       strength=0.75 * smoothstep(20.9, 21.8, t), wind_x=52.0, clip_x=(0, split_x))

    # Shake ONLY the ground camera panel (orbit stays serene and vibration-free!)
    boom_kick = (math.exp(-((t - 16.08) / 0.14) ** 2) + math.exp(-((t - 16.24) / 0.14) ** 2)) * 6.0
    catch_kick = math.exp(-((t - catch_t) / 0.18) ** 2) * 5.8
    burn_shake = thrust * (1.8 + 2.8 * ground_prox)
    sh_amp = boom_kick + catch_kick + burn_shake
    if sh_amp > 0.25 and split_x > 0:
        shx = (math.sin(t * 91.0) * 0.65 + math.cos(t * 147.0) * 0.35) * sh_amp
        shy = (math.cos(t * 83.0) * 0.65 + math.sin(t * 139.0) * 0.35) * sh_amp
        buf[:, :split_x] = shift_frame(buf[:, :split_x], shx, shy)
        if boom_kick > 2.5 or catch_kick > 2.5:
            apply_chroma(buf[:, :split_x], 2)

    # ------------------------------------------------------------------
    # RIGHT PANEL (split_x .. W): Starship Orbital Sunrise (Anchored @ cx=960)
    # ------------------------------------------------------------------
    if split_x < W:
        ot = clamp((t - 18.2) / 5.8, 0.0, 1.0)
        buf[:, split_x:W] = (
            assets["stars"][:, split_x:W] * 1.25
            + np.array([0.006, 0.010, 0.024], dtype=np.float32)[None, None, :]
        )

        # Sun rises over curved Earth horizon — breaching at exact catch moment (t = 20.60s)!
        ecx, ecy, er = 1035.0, 1295.0, 835.0
        sun_x = lerp(1088.0, 1118.0, ot)
        sun_y = lerp(492.0, 404.0, smootherstep(0.0, 1.0, ot))
        sun_rise = smoothstep(19.2, 22.8, t)
        sun_dir = (lerp(0.62, 0.78, ot), lerp(-0.56, -0.44, ot), lerp(-0.18, 0.34, ot))

        draw_earth_horizon(
            buf, assets, ecx=ecx, ecy=ecy, radius=er,
            sun_dir=sun_dir, scroll_x=0.32 + ot * 0.045,
            sun_screen=(sun_x, sun_y), x_start=split_x, x_end=W,
            city_gain=1.35, flare_strength=0.85 + 0.55 * sun_rise,
        )

        # Starship gliding weightlessly in Low Earth Orbit!
        sx = lerp(878.0, 912.0, ot)
        sy = lerp(296.0, 274.0, ot)
        s_tilt = lerp(66.0, 60.0, ot)
        str_r = math.radians(s_tilt)
        s_ndx, s_ndy = math.sin(str_r), -math.cos(str_r)
        s_rdx, s_rdy = math.cos(str_r), math.sin(str_r)

        s_sun = (lerp(1.15, 1.35, sun_rise), lerp(0.76, 1.02, sun_rise), lerp(0.45, 0.78, sun_rise))
        ship, s_top, s_bot = make_ship_sprite(
            218.0, 25.0, assets["ring_var"], light_x=0.78,
            sun_col=s_sun, sky_col=(0.18, 0.48, 0.96),
            under_glow=0.0, frost=0.0, tile_side=1.0,
            rim_boost=0.65 + 0.75 * sun_rise,
            engine_cool=max(0.15, 0.78 - ot * 0.45),
        )
        # Subtle delicate cold-gas RCS station-keeping puffs
        for rt in (19.65, 21.85):
            r_pulse = math.exp(-((t - rt) / 0.24) ** 2)
            if r_pulse > 0.05:
                rx_p = sx + s_ndx * (s_top * 0.68) - s_rdx * 16.0
                ry_p = sy + s_ndy * (s_top * 0.68) - s_rdy * 16.0
                draw_plume(buf, rx_p, ry_p, -s_rdx, -s_rdy, 58.0 * r_pulse, 3.2,
                           intensity=0.38 * r_pulse, t=t, n_diamonds=0, vacuum=0.88,
                           warm_mix=0.0, clip_x=(split_x, W))

        blit_rotated_sprite(buf, ship, sx, sy, tilt_cw_deg=s_tilt, rgb_gain=1.24, clip_x=(split_x, W))

        # Subtle glint sparkling off Starship's nosecone ridge as sun rises
        if sun_rise > 0.25:
            gx = sx + s_ndx * (s_top * 0.45) + s_rdx * 9.0
            gy = sy + s_ndy * (s_top * 0.45) + s_rdy * 9.0
            gl = (sun_rise - 0.25) * 1.15
            add_radial_glow(buf, gx, gy, 24, 14, (1.25 * gl, 1.05 * gl, 0.78 * gl), 2.8, clip_x=(split_x, W))

    return split_x


# ---------------------------------------------------------------------------
# SpaceX-Inspired Telemetry HUD & Cinematic Titles
# ---------------------------------------------------------------------------
def compute_telemetry(t):
    """Return consistent mission clock, speed (km/h), altitude (km), phase, and engine states."""
    if t < 3.8:
        clock = f"T-00:0{max(1, int(math.ceil(3.8 - t)))}"
        if t > 3.55:
            clock = "T-00:00"
        spd, alt = 0, 0.0
        phase = "DELUGE ACTIVE" if t > 2.4 else "TERMINAL COUNT"
        loc = "STARBASE, TEXAS"
        b_lit = 3 if t > 3.58 else (0)
        b_amber = t > 2.95 and b_lit == 0
        s_lit = 0
    elif t < 8.5:
        mt = (t - 3.8) * 5.2
        clock = f"T+00:{int(mt):02d}"
        lf = max(0.0, t - 4.45)
        spd = int((lf ** 1.95) * 42.0)
        alt = round((lf ** 2.15) * 0.19, 1)
        phase = "LIFTOFF · 33 RAPTORS" if t > 4.45 else "IGNITION SEQUENCE"
        loc = "STARBASE, TEXAS"
        b_lit = 33 if t > 3.92 else (13 if t > 3.74 else 3)
        b_amber = False
        s_lit = 0
    elif t < 12.2:
        f = (t - 8.5) / 3.7
        mt = lerp(62, 118, f)
        clock = f"T+{int(mt // 60):02d}:{int(mt % 60):02d}"
        spd = int(lerp(1180, 4120, f ** 1.25))
        alt = round(lerp(11.4, 42.8, f ** 1.2), 1)
        phase = "MAX-Q · PEAK PRESSURE" if 9.5 < t < 11.2 else "SUPERSONIC CLIMB"
        loc = "STRATOSPHERE"
        b_lit, b_amber, s_lit = 33, False, 0
    elif t < 15.8:
        f = (t - 12.2) / 3.6
        mt = lerp(161, 184, f)
        clock = f"T+{int(mt // 60):02d}:{int(mt % 60):02d}"
        spd = int(lerp(5680, 6940, f))
        alt = round(lerp(68.4, 79.2, f), 1)
        if t < 12.96:
            phase, b_lit, s_lit = "MECO · 3 CENTER", 3, 0
        elif t < 14.85:
            phase, b_lit, s_lit = "HOT-STAGE SEPARATION", 3, 6
        else:
            phase, b_lit, s_lit = "BOOSTER BOOSTBACK", 13, 6
        loc = "MESOSPHERE"
        b_amber = False
    else:
        f = clamp((t - 15.8) / 4.8, 0.0, 1.0)
        mt = lerp(392, 424, clamp((t - 15.8) / 8.2, 0.0, 1.0))
        clock = f"T+{int(mt // 60):02d}:{int(mt % 60):02d}"
        if t < 20.60:
            spd = int(1290 * ((1.0 - f) ** 2.35))
            alt = round(0.1 + 4.8 * ((1.0 - f) ** 2.45), 1)
        else:
            spd, alt = 0, 0.1
        if t < 16.45:
            phase, b_lit = "SUPERSONIC APPROACH", 0
        elif t < 17.85:
            phase, b_lit = "LANDING BURN · 13", 13
        elif t < 20.60:
            phase, b_lit = "TOWER CATCH APPROACH", 3
        elif t < 21.05:
            phase, b_lit = "MECHAZILLA CATCH", 3
        else:
            phase, b_lit = "BOOSTER CAUGHT", 0
        loc = "DUAL TELEMETRY" if t > 18.6 else "STARBASE, TEXAS"
        b_amber, s_lit = False, 0

    return clock, spd, alt, phase, loc, b_lit, b_amber, s_lit


def draw_raptor_cluster(draw, cx, cy, b_lit, b_amber, t, s_lit=0, show_ship=False):
    """Iconic SpaceX 33-Raptor concentric indicator (20 outer, 10 mid, 3 center)."""
    draw.ellipse((cx - 27, cy - 27, cx + 27, cy + 27),
                 fill=(10, 15, 24, 175), outline=(140, 170, 210, 100), width=1)
    pulse = 0.85 + 0.15 * math.sin(t * 28.0)
    rings = [
        (3, 5.2, 2.3, b_lit >= 3),
        (10, 12.8, 2.0, b_lit >= 13),
        (20, 21.0, 1.8, b_lit >= 33),
    ]
    for count, rr, dr, is_on in rings:
        for k in range(count):
            a = k * (2.0 * math.pi / count) - math.pi * 0.5
            px = cx + math.cos(a) * rr
            py = cy + math.sin(a) * rr
            if is_on:
                col = (int(155 * pulse + 80), int(225 * pulse + 30), 255, 255)
            elif b_amber:
                col = (255, 178, 66, int(190 * pulse))
            else:
                col = (58, 68, 86, 170)
            draw.ellipse((px - dr, py - dr, px + dr, py + dr), fill=col)

    if show_ship:
        scx = cx + 52
        draw.ellipse((scx - 19, cy - 19, scx + 19, cy + 19),
                     fill=(10, 15, 24, 175), outline=(140, 170, 210, 100), width=1)
        for k in range(3):
            a1 = k * (2.0 * math.pi / 3.0) - math.pi * 0.5
            a2 = a1 + math.pi / 3.0
            c_on = (180, 232, 255, 255) if s_lit >= 6 else (58, 68, 86, 170)
            draw.ellipse((scx + math.cos(a1) * 4.5 - 2.0, cy + math.sin(a1) * 4.5 - 2.0,
                          scx + math.cos(a1) * 4.5 + 2.0, cy + math.sin(a1) * 4.5 + 2.0), fill=c_on)
            draw.ellipse((scx + math.cos(a2) * 11.8 - 2.9, cy + math.sin(a2) * 11.8 - 2.9,
                          scx + math.cos(a2) * 11.8 + 2.9, cy + math.sin(a2) * 11.8 + 2.9), fill=c_on)


def draw_gauge(draw, cx, cy, r, frac, label, value_str, fonts, accent=(110, 215, 255, 240)):
    """Compact SpaceX-inspired semicircular speed/altitude telemetry arc."""
    box = (cx - r, cy - r, cx + r, cy + r)
    draw.arc(box, 145, 395, fill=(130, 155, 190, 75), width=3)
    sweep = clamp(frac, 0.0, 1.0) * 250.0
    if sweep > 1.5:
        draw.arc(box, 145, 145 + sweep, fill=accent, width=3)
    vw, vh = text_size(draw, value_str, fonts["val"])
    draw.text((cx - vw * 0.5, cy - vh * 0.65), value_str, font=fonts["val"], fill=(242, 247, 255, 245))
    lw, _ = text_size(draw, label, fonts["tiny"])
    draw.text((cx - lw * 0.5, cy + 9), label, font=fonts["tiny"], fill=(165, 185, 212, 210))


def build_hud_overlay(assets, t, split_x=W):
    """Render razor-sharp HUD, split-screen headers, and opening/closing title cards."""
    hud = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(hud)
    fonts = assets["fonts"]
    clock, spd, alt, phase, loc, b_lit, b_amber, s_lit = compute_telemetry(t)

    # Split-screen luminous vertical divider & per-panel labels (Act 6)
    if split_x < W - 4:
        d.line((split_x, 0, split_x, H), fill=(195, 224, 255, 215), width=2)
        d.line((split_x - 2, 0, split_x - 2, H), fill=(80, 150, 230, 65), width=2)
        d.line((split_x + 2, 0, split_x + 2, H), fill=(80, 150, 230, 65), width=2)
        lab_a = int(235 * smoothstep(18.55, 19.1, t))
        if lab_a > 5:
            # Left panel badge
            caught = t >= 20.60
            bc = (45, 225, 160, lab_a) if caught else (120, 210, 255, lab_a)
            btxt = "BOOSTER · CAUGHT BY MECHAZILLA" if caught else "BOOSTER · LANDING BURN"
            draw_rrect(d, (22, 56, 294, 82), 6, fill=(8, 13, 22, int(lab_a * 0.68)),
                       outline=(bc[0], bc[1], bc[2], int(lab_a * 0.65)), width=1)
            d.ellipse((32, 65, 40, 73), fill=bc)
            d.text((48, 61), btxt, font=fonts["badge"], fill=(242, 248, 255, lab_a))
            # Right panel badge
            if split_x < W - 280:
                rx = split_x + 22
                draw_rrect(d, (rx, 56, rx + 266, 82), 6, fill=(8, 13, 22, int(lab_a * 0.68)),
                           outline=(255, 198, 118, int(lab_a * 0.65)), width=1)
                d.ellipse((rx + 10, 65, rx + 18, 73), fill=(255, 204, 120, lab_a))
                d.text((rx + 26, 61), "SHIP · ORBITAL SUNRISE (LEO)", font=fonts["badge"],
                       fill=(255, 246, 232, lab_a))

    # Top-left live mission badge
    draw_rrect(d, (22, 18, 294, 46), 6, fill=(8, 13, 22, 148), outline=(150, 180, 215, 78), width=1)
    dot_a = 255 if (t % 1.0) < 0.72 else 110
    d.ellipse((34, 28, 42, 36), fill=(255, 72, 62, dot_a))
    d.text((50, 24), f"STARSHIP  |  {loc}", font=fonts["badge"], fill=(238, 245, 255, 235))

    # Top-right phase status pill
    pw, _ = text_size(d, phase, fonts["badge"])
    px0 = W - pw - 52
    caught_pill = t >= 20.60
    p_out = (60, 235, 170, 165) if caught_pill else (120, 200, 255, 110)
    p_txt = (120, 255, 205, 245) if caught_pill else (225, 240, 255, 240)
    draw_rrect(d, (px0, 18, W - 22, 46), 6, fill=(8, 13, 22, 152), outline=p_out, width=1)
    d.text((px0 + 15, 24), phase, font=fonts["badge"], fill=p_txt)

    # Bottom translucent cinematic telemetry dock
    draw_rrect(d, (22, 628, W - 22, 704), 10, fill=(6, 10, 18, 156), outline=(145, 175, 215, 68), width=1)

    # Bottom-left circular gauges (Speed & Altitude)
    draw_gauge(d, 86, 668, 30, min(1.0, spd / 7500.0), "KM/H", f"{spd:,}", fonts)
    draw_gauge(d, 168, 668, 30, min(1.0, alt / 85.0), "ALT KM", f"{alt:.1f}", fonts,
               accent=(145, 238, 195, 240))
    d.text((214, 650), "STAGE 1" if t < 18.6 else "BOOSTER", font=fonts["tiny"], fill=(150, 178, 210, 195))
    d.text((214, 664), "SUPER HEAVY", font=fonts["badge"], fill=(235, 242, 252, 230))
    d.text((214, 681), f"ENGINES  {b_lit:02d}/33", font=fonts["tiny"],
           fill=(118, 222, 255, 235) if b_lit > 0 else (160, 175, 195, 185))

    # Bottom-center mission clock & milestone timeline bar
    cw, _ = text_size(d, clock, fonts["clock"])
    d.text((W * 0.5 - cw * 0.5, 636), clock, font=fonts["clock"], fill=(246, 250, 255, 250))
    bx0, bx1, by = 430, 850, 680
    d.line((bx0, by, bx1, by), fill=(120, 145, 180, 90), width=2)
    prog_x = lerp(bx0, bx1, clamp(t / DURATION, 0.0, 1.0))
    d.line((bx0, by, prog_x, by), fill=(118, 220, 255, 235), width=2)
    d.ellipse((prog_x - 3.5, by - 3.5, prog_x + 3.5, by + 3.5), fill=(255, 255, 255, 255))
    for mt_s, mlbl in [(3.8, "IGN"), (10.35, "MAX-Q"), (13.0, "HOT-SEP"), (16.5, "BURN"), (20.6, "CATCH")]:
        mx = lerp(bx0, bx1, mt_s / DURATION)
        passed = t >= mt_s
        d.ellipse((mx - 2.5, by - 2.5, mx + 2.5, by + 2.5),
                  fill=(110, 238, 195, 240) if passed else (110, 130, 160, 145))
        mw, _ = text_size(d, mlbl, fonts["tiny"])
        d.text((mx - mw * 0.5, by + 7), mlbl, font=fonts["tiny"],
               fill=(215, 232, 250, 215) if passed else (130, 150, 178, 145))

    # Bottom-right: Ship orbit telemetry in split mode + iconic 33-Raptor cluster indicator
    show_ship_cluster = 12.2 <= t < 18.6
    if t >= 18.6:
        orb_spd = int(27420 + (t - 18.6) * 14.0)
        orb_alt = 151.8 + (t - 18.6) * 0.14
        draw_gauge(d, 1018, 668, 30, 0.94, "LEO KM/H", f"{orb_spd:,}", fonts,
                   accent=(255, 206, 124, 245))
        draw_gauge(d, 1100, 668, 30, 0.88, "LEO KM", f"{orb_alt:.1f}", fonts,
                   accent=(255, 206, 124, 245))
        d.text((898, 650), "STAGE 2", font=fonts["tiny"], fill=(215, 188, 150, 205))
        d.text((898, 664), "STARSHIP", font=fonts["badge"], fill=(255, 245, 232, 235))
        d.text((898, 681), "SECO · NOMINAL", font=fonts["tiny"], fill=(255, 210, 132, 225))
        draw_raptor_cluster(d, 1208, 666, b_lit, b_amber, t, s_lit=0, show_ship=False)
    else:
        rcx = 1152 if show_ship_cluster else 1204
        draw_raptor_cluster(d, rcx, 666, b_lit, b_amber, t, s_lit=s_lit, show_ship=show_ship_cluster)
        lbl_x = rcx - 118
        d.text((lbl_x, 650), "PROPULSION", font=fonts["tiny"], fill=(150, 178, 210, 195))
        d.text((lbl_x, 664), f"{b_lit:02d} RAPTOR", font=fonts["badge"], fill=(235, 244, 255, 235))
        sub_s = f"SHIP {s_lit}/6 RVAC" if show_ship_cluster else ("CHILL / SPIN" if b_amber else "METHALOX")
        d.text((lbl_x, 681), sub_s, font=fonts["tiny"], fill=(140, 206, 245, 210))

    # Opening cinematic title card (0.25 .. 2.75s)
    if 0.2 <= t <= 2.9:
        ta = smoothstep(0.25, 0.85, t) * (1.0 - smoothstep(2.15, 2.85, t))
        if ta > 0.01:
            alpha_t = int(245 * ta)
            title = "S T A R S H I P"
            sub = "LAUNCH TO CATCH  ·  STARBASE FLIGHT FILM"
            tw, th = text_size(d, title, fonts["hero"])
            sw, _ = text_size(d, sub, fonts["sub"])
            tx, ty = W * 0.5 - tw * 0.5, 178
            d.text((tx + 2, ty + 3), title, font=fonts["hero"], fill=(0, 0, 0, int(alpha_t * 0.45)))
            d.text((tx, ty), title, font=fonts["hero"], fill=(248, 246, 242, alpha_t))
            d.line((W * 0.5 - 140, ty + th + 12, W * 0.5 + 140, ty + th + 12),
                   fill=(255, 200, 140, int(alpha_t * 0.72)), width=1)
            d.text((W * 0.5 - sw * 0.5, ty + th + 22), sub, font=fonts["sub"],
                   fill=(232, 224, 216, int(alpha_t * 0.88)))

    # Finale triumphant banner (21.25 .. 23.6s)
    if 21.15 <= t <= 23.8:
        fa = smoothstep(21.25, 21.95, t) * (1.0 - smoothstep(23.25, 23.8, t))
        if fa > 0.01:
            ia = int(245 * fa)
            ft = "TOWER CATCH  ·  ORBIT ACHIEVED"
            fw, fh = text_size(d, ft, fonts["card"])
            fx, fy = W * 0.5 - fw * 0.5, 540
            draw_rrect(d, (fx - 26, fy - 10, fx + fw + 26, fy + fh + 14), 8,
                       fill=(6, 11, 20, int(ia * 0.62)), outline=(210, 232, 255, int(ia * 0.52)), width=1)
            d.text((fx, fy), ft, font=fonts["card"], fill=(246, 250, 255, ia))

    return hud


# ---------------------------------------------------------------------------
# Synthesized Thunderous Stereo Rocket Rumble Soundtrack (44.1 kHz WAV)
# ---------------------------------------------------------------------------
def fft_bandpass(noise, sr, f_lo, f_hi, slope=2.2):
    """Ultra-fast stereo/mono frequency-domain smooth bandpass filter via NumPy rfft."""
    n = len(noise)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr).astype(np.float32)
    h_hp = 1.0 / (1.0 + (f_lo / np.maximum(freqs, 1e-3)) ** (2.0 * slope)) if f_lo > 0 else 1.0
    h_lp = 1.0 / (1.0 + (freqs / max(f_hi, 1.0)) ** (2.0 * slope))
    H_f = (h_hp * h_lp).astype(np.float32)
    H_f[0] = 0.0
    out = np.fft.irfft(np.fft.rfft(noise) * H_f, n=n).astype(np.float32)
    rms = float(np.sqrt(np.mean(out * out)) + 1e-8)
    return out / rms


def synthesize_soundtrack(duration, sr=SR):
    """Generate 24.0s stereo thunderous rocket soundtrack synchronized to every cut."""
    n = int(round(duration * sr))
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(1969)

    # Independent L/R filtered noise stems for massive wide-stereo acoustics
    def make_stems(seed_offset):
        r = np.random.default_rng(300 + seed_offset)
        raw = r.standard_normal(n).astype(np.float32)
        sub = fft_bandpass(raw, sr, 24.0, 74.0, slope=2.5)
        low = fft_bandpass(raw, sr, 72.0, 290.0, slope=2.0)
        mid = fft_bandpass(raw, sr, 290.0, 1450.0, slope=1.8)
        # Supersonic Raptor exhaust "crackle" (spiky impulsive shock noise!)
        imp = (r.standard_normal(n).astype(np.float32) ** 3) * 0.45
        crk = fft_bandpass(np.tanh(imp * 2.4), sr, 850.0, 6400.0, slope=1.6)
        return sub, low, mid, crk

    sub_l, low_l, mid_l, crk_l = make_stems(1)
    sub_r, low_r, mid_r, crk_r = make_stems(2)
    # Keep deep sub-bass mostly mono-centered so headphones/speakers slam cleanly
    sub_c = (sub_l + sub_r) * 0.65
    sub_l = sub_c * 0.85 + sub_l * 0.15
    sub_r = sub_c * 0.85 + sub_r * 0.15

    # Helper smooth envelope in NumPy
    def env_win(t0, t1, t2, t3):
        return np_smoothstep(t0, t1, t) * (1.0 - np_smoothstep(t2, t3, t))

    # 1. Dawn coastal breeze & LOX vent hiss (0..4.5s) + deluge pre-rush (2.35..4.8s)
    e_vent = env_win(0.0, 0.4, 4.2, 5.2) * 0.055
    e_deluge = env_win(2.35, 3.65, 5.5, 8.2) * 0.16

    # 2. 33-Raptor ignition & liftoff colossal roar (3.55..8.5s)
    e_ign_sub = env_win(3.55, 4.05, 8.2, 8.7) * (0.58 + 0.22 * np.exp(-((t - 4.1) / 1.1) ** 2))
    e_ign_low = env_win(3.58, 4.10, 8.2, 8.7) * 0.44
    e_ign_crk = env_win(3.72, 4.18, 7.6, 8.6) * (0.34 + 0.10 * np.sin(t * 14.0))

    # 3. Max-Q climb roar & transonic wind buffeting (8.4..12.2s, peak @ 10.35s)
    mq_peak = np.exp(-((t - 10.35) / 0.95) ** 2)
    e_mq_sub = env_win(8.3, 8.7, 12.0, 12.5) * (0.42 + 0.16 * mq_peak)
    e_mq_mid = env_win(8.3, 8.9, 11.9, 12.4) * (0.14 + 0.24 * mq_peak)
    e_mq_crk = env_win(8.3, 8.8, 11.8, 12.3) * (0.18 + 0.14 * mq_peak)

    # 4. Near-vacuum muffled hull rumble during hot-staging (12.2..15.8s)
    e_vac_sub = env_win(12.0, 12.5, 15.6, 16.0) * (0.20 + 0.14 * np_smoothstep(13.0, 13.4, t))
    e_vac_low = env_win(12.0, 12.5, 15.6, 16.0) * 0.08

    # 5. Super Heavy landing burn (15.8..21.2s) — smoothly pans left when split-screen opens!
    pan_l = np.interp(t, [15.8, 18.2, 19.0, 24.0], [0.50, 0.50, 0.72, 0.74]).astype(np.float32)
    pan_r = (1.0 - pan_l).astype(np.float32)
    e_land_13 = env_win(16.40, 16.65, 17.75, 18.15)
    e_land_3 = env_win(16.40, 16.65, 20.68, 21.15)
    e_land_sub = e_land_13 * 0.34 + e_land_3 * 0.38
    e_land_low = e_land_13 * 0.28 + e_land_3 * 0.30
    e_land_crk = e_land_13 * 0.26 + e_land_3 * 0.18
    e_post_steam = env_win(20.7, 21.2, 23.1, 24.0) * 0.08

    # Mix noise stems to stereo L / R
    left = (
        sub_l * (e_ign_sub + e_mq_sub + e_vac_sub + e_land_sub * (pan_l * 1.45))
        + low_l * (e_ign_low + e_deluge + e_vac_low + e_land_low * (pan_l * 1.45))
        + mid_l * (e_vent + e_deluge * 0.8 + e_mq_mid + e_post_steam * pan_l * 1.4)
        + crk_l * (e_ign_crk + e_mq_crk + e_land_crk * (pan_l * 1.5))
    )
    right = (
        sub_r * (e_ign_sub + e_mq_sub + e_vac_sub + e_land_sub * (pan_r * 1.45))
        + low_r * (e_ign_low + e_deluge + e_vac_low + e_land_low * (pan_r * 1.45))
        + mid_r * (e_vent + e_deluge * 0.8 + e_mq_mid + e_post_steam * pan_r * 1.4)
        + crk_r * (e_ign_crk + e_mq_crk + e_land_crk * (pan_r * 1.5))
    )

    # Helper to add localized transient impacts cleanly
    def add_impact(t_hit, dur, f_start, f_end, gain, pan=0.5, noise_burst=0.0):
        i0 = max(0, int(t_hit * sr))
        i1 = min(n, int((t_hit + dur) * sr))
        if i0 >= i1:
            return
        lt = (np.arange(i1 - i0, dtype=np.float32)) / sr
        env = np.exp(-lt / (dur * 0.26)) * np_smoothstep(0.0, 0.008, lt)
        freq = f_end + (f_start - f_end) * np.exp(-lt / (dur * 0.16))
        phase = 2.0 * math.pi * np.cumsum(freq) / sr
        sig = np.sin(phase) * env * gain
        if noise_burst > 0.0:
            nb = rng.standard_normal(i1 - i0).astype(np.float32) * np.exp(-lt / 0.055) * noise_burst
            sig = sig + nb
        left[i0:i1] += sig * math.sqrt(1.0 - pan)
        right[i0:i1] += sig * math.sqrt(pan)

    # Countdown pips (T-3, T-2, T-1, T-0 mark)
    for pt, pf, pg in [(0.80, 880.0, 0.11), (1.80, 880.0, 0.11), (2.80, 880.0, 0.12), (3.80, 1320.0, 0.14)]:
        i0, i1 = int(pt * sr), min(n, int((pt + 0.16) * sr))
        lt = np.arange(i1 - i0, dtype=np.float32) / sr
        pip = np.sin(2.0 * math.pi * pf * lt) * np.exp(-lt * 24.0) * pg
        left[i0:i1] += pip
        right[i0:i1] += pip

    # Turbopump spin-up whine (t = 2.85..3.95s)
    i0, i1 = int(2.85 * sr), int(3.95 * sr)
    lt = np.arange(i1 - i0, dtype=np.float32) / sr
    tf = 175.0 + 480.0 * (lt / 1.1) ** 2.1
    tw_sig = np.sin(2.0 * math.pi * np.cumsum(tf) / sr) * np_smoothstep(0.0, 0.45, lt) * (1.0 - np_smoothstep(0.85, 1.1, lt)) * 0.075
    left[i0:i1] += tw_sig
    right[i0:i1] += tw_sig

    # Key visceral impacts: 33-Raptor ignition shock, hot-stage thump, DOUBLE SONIC BOOM, chopstick latch!
    add_impact(3.60, 1.25, 108.0, 26.0, 0.58, pan=0.50, noise_burst=0.18)
    add_impact(3.86, 1.40, 88.0, 23.0, 0.62, pan=0.50, noise_burst=0.22)
    add_impact(13.00, 1.15, 96.0, 28.0, 0.68, pan=0.50, noise_burst=0.14)
    # Iconic SpaceX Flight 5 double sonic boom (CRACK-BOOM!)
    add_impact(16.08, 0.55, 135.0, 32.0, 0.72, pan=0.42, noise_burst=0.45)
    add_impact(16.24, 0.65, 118.0, 28.0, 0.66, pan=0.45, noise_burst=0.38)
    # Heavy metallic Mechazilla chopstick catch CLANG (panned left with tower!)
    add_impact(20.60, 0.75, 165.0, 42.0, 0.62, pan=0.28, noise_burst=0.22)
    i0, i1 = int(20.60 * sr), min(n, int(21.45 * sr))
    lt = np.arange(i1 - i0, dtype=np.float32) / sr
    clang = (
        np.sin(2.0 * math.pi * 242.0 * lt) * 0.45
        + np.sin(2.0 * math.pi * 518.0 * lt) * 0.35
        + np.sin(2.0 * math.pi * 894.0 * lt) * 0.22
    ) * np.exp(-lt * 7.5) * 0.26
    left[i0:i1] += clang * 0.86
    right[i0:i1] += clang * 0.50
    # Crisp triumphant catch confirmation chime @ 20.76s
    i0, i1 = int(20.76 * sr), min(n, int(22.1 * sr))
    lt = np.arange(i1 - i0, dtype=np.float32) / sr
    chime = (np.sin(2.0 * math.pi * 1174.66 * lt) * 0.6 + np.sin(2.0 * math.pi * 1760.0 * lt) * 0.4) * np.exp(-lt * 3.8) * 0.11
    left[i0:i1] += chime
    right[i0:i1] += chime

    # 6. Musical cinematic score: tense dawn bass drone -> radiant Dmaj9 orbital sunrise pad!
    e_drone = env_win(0.0, 0.8, 3.7, 5.4) * 0.15
    drone = (
        np.sin(2.0 * math.pi * 36.71 * t) * 0.55
        + np.sin(2.0 * math.pi * 73.42 * t) * 0.30
        + np.sin(2.0 * math.pi * 110.0 * t) * 0.15
    ) * e_drone
    left += drone
    right += drone

    # Lush IMAX-style detuned orbital synth pad blooming at hot-stage (13.1s) & orbital sunrise (18.6..24s)
    e_pad1 = env_win(13.0, 14.3, 15.6, 16.5) * 0.16
    e_pad2 = env_win(18.2, 20.6, 23.0, 24.0) * 0.28
    # D2, A2, D3, F#3, A3, C#4, E4 (radiant Dmaj9!)
    notes = [(73.42, 0.26, 0.25), (110.0, 0.20, -0.30), (146.83, 0.22, 0.35),
             (185.00, 0.18, -0.45), (220.00, 0.16, 0.40), (277.18, 0.11, -0.50), (329.63, 0.10, 0.55)]
    pad_l = np.zeros(n, dtype=np.float32)
    pad_r = np.zeros(n, dtype=np.float32)
    for freq, amp, det in notes:
        vl = np.sin(2.0 * math.pi * (freq + det) * t) + 0.18 * np.sin(4.0 * math.pi * (freq + det) * t)
        vr = np.sin(2.0 * math.pi * (freq - det) * t) + 0.18 * np.sin(4.0 * math.pi * (freq - det) * t)
        pad_l += vl * amp
        pad_r += vr * amp
    pad_env = e_pad1 + e_pad2
    # Slightly right-biased shimmer in split-screen to balance tower audio on the left
    left += pad_l * pad_env * 0.90
    right += pad_r * pad_env * 1.12

    # Master fade-in / fade-out, warm analog tanh limiter & peak normalize (-0.7 dBFS)
    fade = np_smoothstep(0.0, 0.18, t) * (1.0 - np_smoothstep(duration - 0.55, duration, t))
    stereo = np.stack([left * fade, right * fade], axis=1)
    stereo = np.tanh(stereo * 1.18)
    peak = float(np.max(np.abs(stereo)) + 1e-8)
    stereo = (stereo / peak) * 0.92

    tmp = tempfile.NamedTemporaryFile(prefix="starship_sfx_", suffix=".wav", delete=False)
    wav_path = Path(tmp.name)
    tmp.close()
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return wav_path


# ---------------------------------------------------------------------------
# Main Render Pipeline (Pipes Raw RGB24 Directly to ffmpeg stdin)
# ---------------------------------------------------------------------------
def resolve_ffmpeg():
    if os.path.exists(FFMPEG_PATH):
        return FFMPEG_PATH
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(f"ffmpeg not found at {FFMPEG_PATH} or in PATH")


def main():
    t0 = time.time()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = resolve_ffmpeg()

    print(f"[Starship] Synthesizing {DURATION:.1f}s stereo soundtrack @ {SR} Hz...", flush=True)
    wav_path = synthesize_soundtrack(DURATION, SR)

    print(f"[Starship] Precomputing volumetric textures & starfields ({W}x{H})...", flush=True)
    assets = precompute_assets()
    grain = assets["grain"]
    vignette = assets["vignette"]

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "-",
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

    buf = np.empty((H, W, 3), dtype=np.float32)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(N_FRAMES):
            t = f / float(FPS)
            split_x = W
            shake_amp = 0.0
            chroma = 0

            if t < 8.5:
                shake_amp, chroma = render_act_pad_liftoff(buf, assets, t)
            elif t < 12.2:
                buf, shake_amp, chroma = render_act_maxq(buf, assets, t)
            elif t < 15.8:
                shake_amp, chroma = render_act_hotstage(buf, assets, t)
            else:
                split_x = render_act_catch_and_orbit(buf, assets, t)

            # Global acoustic camera shake (Acts 1-4; Act 5-6 shakes left ground panel only)
            if shake_amp > 0.25:
                shx = (math.sin(t * 97.0) * 0.6 + math.cos(t * 151.0) * 0.4) * shake_amp
                shy = (math.cos(t * 89.0) * 0.6 + math.sin(t * 143.0) * 0.4) * shake_amp
                buf = shift_frame(buf, shx, shy)
            if chroma > 0:
                apply_chroma(buf, chroma)

            # Vignette, ACES filmic tone map, and subtle zero-RNG-cost shifted film grain
            buf *= vignette[:, :, None]
            ldr = aces_tonemap(buf)
            gy = (f * 37) % H
            gx = (f * 71) % W
            ldr += np.roll(np.roll(grain, gy, axis=0), gx, axis=1)[:, :, None]

            # Composite crisp post-tonemap Telemetry HUD & Titles
            hud = build_hud_overlay(assets, t, split_x=split_x)
            blend_rgba(ldr, hud, x0=0, y0=0)

            # Subtle optical cut transitions + opening/closing cinema fades
            master = smoothstep(0.0, 0.42, t) * (1.0 - smoothstep(DURATION - 0.50, DURATION, t))
            if master < 0.999:
                ldr *= master

            frame_u8 = (np.clip(ldr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
            proc.stdin.write(frame_u8.tobytes())

            if (f + 1) % 90 == 0 or f == N_FRAMES - 1:
                pct = (f + 1) * 100.0 / N_FRAMES
                el = time.time() - t0
                print(f"[Starship] Rendered {f + 1:3d}/{N_FRAMES} ({pct:5.1f}%)  elapsed {el:.1f}s", flush=True)

        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with status {ret}")
    finally:
        if proc.stdin and not proc.stdin.closed:
            try:
                proc.stdin.close()
            except Exception:
                pass
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        try:
            wav_path.unlink()
        except OSError:
            pass

    size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[Starship] Done -> {out_path} ({size_mb:.2f} MB) in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
