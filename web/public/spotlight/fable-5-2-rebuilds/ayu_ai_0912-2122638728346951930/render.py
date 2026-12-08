#!/usr/bin/env python3
"""FOLD & FLIGHT — 10-second Papercraft / Origami stop-motion animated short film.

Renders 1280x720 @ 24 fps (240 frames) using only the Python standard library,
Pillow, NumPy, and /opt/homebrew/bin/ffmpeg piping raw RGB24 directly to stdin
(zero PNG temp files on disk) with synthesized stereo marimba & paper-snap SFX.
"""
from __future__ import annotations

import math
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
FPS = 24
N_FRAMES = 240
DURATION = N_FRAMES / FPS  # 10.0s
SR = 44100
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


# ---------------------------------------------------------------------------
# Math, easing & color helpers
# ---------------------------------------------------------------------------
def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5


def ease_out_back(t: float, s: float = 1.65) -> float:
    t = clamp(t)
    u = t - 1.0
    return 1.0 + (s + 1.0) * (u ** 3) + s * (u ** 2)


def lerp_rgb(c0, c1, t: float):
    t = clamp(t)
    return (
        c0[0] + (c1[0] - c0[0]) * t,
        c0[1] + (c1[1] - c0[1]) * t,
        c0[2] + (c1[2] - c0[2]) * t,
    )


def rgb_t(c):
    return (
        int(max(0, min(255, round(c[0])))),
        int(max(0, min(255, round(c[1])))),
        int(max(0, min(255, round(c[2])))),
    )


def rgba_t(c, a: float = 255.0):
    return (
        int(max(0, min(255, round(c[0])))),
        int(max(0, min(255, round(c[1])))),
        int(max(0, min(255, round(c[2])))),
        int(max(0, min(255, round(a)))),
    )


def poly_pts(pts):
    return [(float(p[0]), float(p[1])) for p in pts]


def v_norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def rotate_axis(pt: np.ndarray, a: np.ndarray, b: np.ndarray, theta: float) -> np.ndarray:
    u = v_norm(b - a)
    v = pt - a
    ct, st = math.cos(theta), math.sin(theta)
    return a + v * ct + np.cross(u, v) * st + u * (float(np.dot(u, v)) * (1.0 - ct))


def rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def load_macos_font(size: int, bold: bool = False):
    candidates = (
        [
            ("/System/Library/Fonts/Supplemental/Georgia Bold.ttf", 0),
            ("/System/Library/Fonts/Avenir Next.ttc", 2),
            ("/System/Library/Fonts/Palatino.ttc", 1),
            ("/System/Library/Fonts/Supplemental/Futura.ttc", 2),
            ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
            ("/System/Library/Fonts/Supplemental/GillSans.ttc", 1),
        ]
        if bold
        else [
            ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
            ("/System/Library/Fonts/Avenir Next.ttc", 0),
            ("/System/Library/Fonts/Palatino.ttc", 0),
            ("/System/Library/Fonts/Supplemental/Futura.ttc", 0),
            ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
            ("/System/Library/Fonts/Supplemental/GillSans.ttc", 0),
        ]
    )
    for path, idx in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size, index=idx)
            except OSError:
                try:
                    return ImageFont.truetype(path, size)
                except OSError:
                    continue
    return ImageFont.load_default()


def draw_tracked_text(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str,
                      font, fill, tracking: float = 0.0):
    advs = []
    max_h = 0
    for ch in text:
        bb = draw.textbbox((0, 0), ch, font=font)
        w = max(1.0, float(bb[2] - bb[0]))
        if ch == " ":
            w = max(w, font.size * 0.34 if hasattr(font, "size") else 6.0)
        advs.append((w, bb[0], bb[1]))
        max_h = max(max_h, bb[3] - bb[1])
    total_w = sum(a[0] for a in advs) + tracking * max(0, len(text) - 1)
    x = cx - total_w * 0.5
    y_top = cy - max_h * 0.5
    for ch, (w, bx0, by0) in zip(text, advs):
        if ch != " ":
            draw.text((x - bx0, y_top - by0), ch, font=font, fill=fill)
        x += w + tracking


# ---------------------------------------------------------------------------
# Precomputed tactile washi cardstock grain & studio lighting maps
# ---------------------------------------------------------------------------
def build_paper_grain() -> np.ndarray:
    """Seamless-oversized (H+256, W+256) fibrous handmade cardstock texture in [-1, 1]."""
    gh, gw = H + 256, W + 256
    rng = np.random.default_rng(42)

    fine = rng.standard_normal((gh, gw)).astype(np.float32)
    fine = (
        fine * 0.52
        + np.roll(fine, 1, axis=1) * 0.14
        + np.roll(fine, -1, axis=1) * 0.14
        + np.roll(fine, 1, axis=0) * 0.10
        + np.roll(fine, -1, axis=0) * 0.10
    )

    # Long subtle cellulose fibers (horizontal + vertical)
    hf = rng.standard_normal((gh, gw)).astype(np.float32)
    hf = (np.roll(hf, -2, 1) + np.roll(hf, -1, 1) + hf + np.roll(hf, 1, 1) + np.roll(hf, 2, 1)) * 0.2
    vf = rng.standard_normal((gh, gw)).astype(np.float32)
    vf = (np.roll(vf, -2, 0) + np.roll(vf, -1, 0) + vf + np.roll(vf, 1, 0) + np.roll(vf, 2, 0)) * 0.2

    # Soft cotton pulp mottle
    low = rng.standard_normal((gh // 10, gw // 10)).astype(np.float32)
    low_u8 = np.clip((low * 42.0 + 128.0), 0, 255).astype(np.uint8)
    low_img = Image.fromarray(low_u8).resize((gw, gh), RESAMPLE_BILINEAR)
    mottle = (np.asarray(low_img, dtype=np.float32) - 128.0) / 42.0

    # Faint warm natural paper flecks
    specks = np.where(rng.random((gh, gw)) > 0.9965, -1.6, 0.0).astype(np.float32)
    specks += np.where(rng.random((gh, gw)) > 0.9975, 1.3, 0.0).astype(np.float32)

    grain = fine * 0.48 + (hf + vf) * 0.26 + mottle * 0.34 + specks * 0.35
    grain /= max(float(np.std(grain)) * 2.4, 1e-6)
    return np.clip(grain, -1.0, 1.0).astype(np.float32)


def build_studio_maps():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W * 0.5) / (W * 0.5)
    ny = (yy - H * 0.5) / (H * 0.5)
    vignette = np.clip(1.0 - 0.16 * (nx * nx + ny * ny), 0.72, 1.0).astype(np.float32)
    lx = (xx - W * 0.24) / (W * 0.85)
    ly = (yy - H * 0.20) / (H * 0.85)
    softbox = np.exp(-(lx * lx + ly * ly) * 1.15).astype(np.float32)
    return vignette, softbox


# ---------------------------------------------------------------------------
# Fast layered cardstock compositor (bevel + grain + crisp dual drop shadow)
# ---------------------------------------------------------------------------
def stamp_layer(
    canvas: np.ndarray,
    layer_img: Image.Image,
    dx: int = 10,
    dy: int = 13,
    blur: float = 7.0,
    sh_alpha: float = 0.40,
    umbra_dx: int = 3,
    umbra_dy: int = 4,
    umbra_alpha: float = 0.20,
    sh_tint=(30, 22, 48),
    grain: np.ndarray | None = None,
    grain_amp: float = 0.042,
    gx: int = 0,
    gy: int = 0,
    bevel: float = 0.85,
):
    """Composite a cutout cardstock RGBA layer with multiplicative dual shadow,
    250gsm cut-edge bevel rim, and locked fibrous paper grain."""
    bbox = layer_img.getbbox()
    if bbox is None:
        return
    x0, y0, x1, y1 = bbox
    cw, ch = x1 - x0, y1 - y0
    if cw <= 0 or ch <= 0:
        return

    crop_rgba = np.asarray(layer_img.crop(bbox), dtype=np.float32)
    crop_a_u8 = crop_rgba[:, :, 3].astype(np.uint8)
    sh_mul = 1.0 - (np.array(sh_tint, dtype=np.float32) / 255.0)[None, None, :]

    def apply_shadow(mask_f: np.ndarray, sx0: int, sy0: int, alpha_scale: float):
        if alpha_scale <= 0.002:
            return
        mh, mw = mask_f.shape
        dst_x0 = max(0, sx0)
        dst_y0 = max(0, sy0)
        dst_x1 = min(W, sx0 + mw)
        dst_y1 = min(H, sy0 + mh)
        if dst_x1 <= dst_x0 or dst_y1 <= dst_y0:
            return
        src_x0 = dst_x0 - sx0
        src_y0 = dst_y0 - sy0
        sa = (mask_f[src_y0:src_y0 + (dst_y1 - dst_y0),
                     src_x0:src_x0 + (dst_x1 - dst_x0)] * alpha_scale)[:, :, None]
        canvas[dst_y0:dst_y1, dst_x0:dst_x1] *= (1.0 - sa * sh_mul)

    # 1. Soft directional penumbra shadow (half-res Gaussian blur on tight padded crop)
    if sh_alpha > 0.002:
        pad = int(blur * 2.2) + 4
        pw, ph = cw + 2 * pad, ch + 2 * pad
        pmask = Image.new("L", (pw, ph), 0)
        pmask.paste(Image.fromarray(crop_a_u8), (pad, pad))
        hw, hh = max(1, pw // 2), max(1, ph // 2)
        small = pmask.resize((hw, hh), RESAMPLE_BILINEAR)
        small = small.filter(ImageFilter.GaussianBlur(radius=max(0.8, blur * 0.5)))
        pen = np.asarray(small.resize((pw, ph), RESAMPLE_BILINEAR), dtype=np.float32) / 255.0
        apply_shadow(pen, x0 - pad + int(dx), y0 - pad + int(dy), sh_alpha)

    # 2. Tight crisp contact umbra shadow
    if umbra_alpha > 0.002:
        apply_shadow(crop_rgba[:, :, 3] / 255.0, x0 + int(umbra_dx), y0 + int(umbra_dy), umbra_alpha)

    # 3. Cut-edge 250gsm cardstock rim bevel + locked fibrous paper grain
    la = crop_rgba[:, :, 3:4] / 255.0
    lrgb = crop_rgba[:, :, :3].copy()

    if grain is not None and grain_amp > 0.0:
        ox = int(gx) % 256
        oy = int(gy) % 256
        g = grain[y0 + oy:y1 + oy, x0 + ox:x1 + ox]
        lrgb = lrgb * (1.0 + g[:, :, None] * grain_amp) + g[:, :, None] * (grain_amp * 40.0)

    if bevel > 0.0 and ch > 4 and cw > 4:
        a0 = la[:, :, 0]
        lit_e = np.zeros_like(a0)
        lit_e[1:, 1:] = np.clip(a0[1:, 1:] - a0[:-1, :-1], 0.0, 1.0)
        lit_e[2:, 2:] = np.maximum(lit_e[2:, 2:], np.clip(a0[2:, 2:] - a0[:-2, :-2], 0.0, 1.0) * 0.55)
        shd_e = np.zeros_like(a0)
        shd_e[:-1, :-1] = np.clip(a0[:-1, :-1] - a0[1:, 1:], 0.0, 1.0)
        shd_e[:-2, :-2] = np.maximum(shd_e[:-2, :-2], np.clip(a0[:-2, :-2] - a0[2:, 2:], 0.0, 1.0) * 0.50)
        lrgb += lit_e[:, :, None] * (bevel * 44.0) - shd_e[:, :, None] * (bevel * 34.0)

    np.clip(lrgb, 0.0, 255.0, out=lrgb)
    canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1.0 - la) + lrgb * la


def add_radial_glow(canvas: np.ndarray, cx: float, cy: float, radius: float,
                    core_rgb, halo_rgb, strength: float = 1.0):
    """Additive warm radial candlelight halo inside a tight bounding box."""
    r = int(math.ceil(radius))
    x0 = max(0, int(math.floor(cx)) - r)
    y0 = max(0, int(math.floor(cy)) - r)
    x1 = min(W, int(math.ceil(cx)) + r + 1)
    y1 = min(H, int(math.ceil(cy)) + r + 1)
    if x1 <= x0 or y1 <= y0 or strength <= 0.002:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    r2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / max(radius * radius, 1.0)
    core = np.exp(-r2 * 15.0)
    halo = np.exp(-r2 * 2.8)
    c_col = np.array(core_rgb, dtype=np.float32)[None, None, :]
    h_col = np.array(halo_rgb, dtype=np.float32)[None, None, :]
    add = (core[:, :, None] * c_col + halo[:, :, None] * h_col) * float(strength)
    canvas[y0:y1, x0:x1] = np.clip(canvas[y0:y1, x0:x1] + add, 0.0, 255.0)


# ---------------------------------------------------------------------------
# 3D Origami lighting & triangle-mesh renderer
# ---------------------------------------------------------------------------
def shade_facet(normal: np.ndarray, base_rgb, key_dir: np.ndarray,
                warm_bounce: float = 0.0, twilight: float = 0.0):
    ndotl = max(0.0, float(np.dot(normal, key_dir)))
    hemi = 0.5 + 0.5 * float(normal[1])
    sky_amb = lerp(0.56, 0.34, twilight)
    diff_k = lerp(0.62, 0.38, twilight)
    lit = sky_amb + diff_k * ndotl + 0.08 * hemi
    r = base_rgb[0] * lit * lerp(1.03, 0.90, twilight)
    g = base_rgb[1] * lit * lerp(1.00, 0.92, twilight)
    b = base_rgb[2] * lit * lerp(0.96, 1.08, twilight)
    if warm_bounce > 0.0:
        b_dir = v_norm(np.array([0.12, -0.86, 0.48], dtype=np.float64))
        bn = max(0.0, float(np.dot(normal, b_dir))) * 0.85 + 0.25
        amt = warm_bounce * bn
        r += 96.0 * amt
        g += 58.0 * amt
        b += 14.0 * amt
    return (r, g, b)


def draw_3d_triangles(
    draw: ImageDraw.ImageDraw,
    tris,
    cx: float,
    cy: float,
    scale: float,
    rot_m: np.ndarray,
    key_dir: np.ndarray,
    persp: float = 9.0,
    warm_bounce: float = 0.0,
    twilight: float = 0.0,
    crease_width: int = 1,
):
    """Project, shade (double-sided origami paper!), painter-sort, and draw 3D tris.
    Each tri is (p0, p1, p2, front_rgb, back_rgb, z_bias).
    """
    view = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    render_list = []
    for p0, p1, p2, f_rgb, b_rgb, z_bias in tris:
        q0 = rot_m @ p0
        q1 = rot_m @ p1
        q2 = rot_m @ p2
        n_raw = np.cross(q1 - q0, q2 - q0)
        area = float(np.linalg.norm(n_raw))
        if area < 1e-6:
            continue
        n = n_raw / area
        if float(np.dot(n, view)) >= 0.0:
            col = f_rgb
            ns = n
        else:
            col = b_rgb
            ns = -n
        cz = (q0[2] + q1[2] + q2[2]) / 3.0 + z_bias
        pts2 = []
        for q in (q0, q1, q2):
            f = persp / max(persp - q[2], 1.5)
            pts2.append((cx + q[0] * scale * f, cy - q[1] * scale * f))
        shaded = shade_facet(ns, col, key_dir, warm_bounce=warm_bounce, twilight=twilight)
        edge = lerp_rgb(shaded, (62, 34, 30) if twilight < 0.5 else (28, 22, 42), 0.24)
        render_list.append((cz, pts2, shaded, edge))

    render_list.sort(key=lambda item: item[0])
    for _, pts2, shaded, edge in render_list:
        draw.polygon(poly_pts(pts2), fill=rgba_t(shaded, 255))
        if crease_width > 0:
            draw.line(poly_pts(pts2 + [pts2[0]]), fill=rgba_t(edge, 195), width=crease_width)


def build_crane_mesh(unfold: float, flap_a1: float, flap_a2: float,
                     coral=(235, 92, 66), coral_d=(212, 72, 49),
                     cream=(251, 241, 222), gold=(243, 186, 74)):
    """Exact 3D double-sided faceted origami crane (Tsuru).
    Local right-handed frame: +x nose, +y left wing, +z dorsal up.
    unfold=0 matches the flat bird-base diamond; unfold=1 is full 3D crane.
    """
    u = clamp(unfold)
    u_body = smoothstep(0.0, 0.72, u)
    u_nt = ease_out_back(clamp((u - 0.05) / 0.72), s=1.1)
    u_nt = clamp(u_nt, 0.0, 1.12)
    u_beak = ease_out_back(clamp((u - 0.56) / 0.36), s=1.35)
    u_wing = ease_out_cubic(clamp((u - 0.06) / 0.78))

    def mk_tri(a, b, c, f_col, b_col, z_bias=0.0, dorsal_pos=True):
        pa = np.array(a, dtype=np.float64)
        pb = np.array(b, dtype=np.float64)
        pc = np.array(c, dtype=np.float64)
        if dorsal_pos and np.cross(pb - pa, pc - pa)[2] < 0.0:
            pb, pc = pc, pb
        return (pa, pb, pc, f_col, b_col, z_bias)

    tris = []

    # Central puffed pyramid body
    nose_b = (lerp(0.50, 0.38, u_body), 0.0, lerp(0.01, 0.04, u_body))
    tail_b = (lerp(-0.50, -0.40, u_body), 0.0, lerp(0.01, 0.04, u_body))
    back_t = (0.0, 0.0, lerp(0.04, 0.24, u_body))
    chest = (0.04, 0.0, lerp(-0.02, -0.22, u_body))
    hip_l = (0.0, lerp(0.32, 0.20, u_body), 0.02)
    hip_r = (0.0, lerp(-0.32, -0.20, u_body), 0.02)

    for s, hip in ((1.0, hip_l), (-1.0, hip_r)):
        tris.append(mk_tri(nose_b, hip, back_t, coral, cream, 0.0))
        tris.append(mk_tri(back_t, hip, tail_b, coral_d, cream, 0.0))
        if u_body > 0.06:
            tris.append(mk_tri(nose_b, chest, hip, coral_d, coral, -0.01, dorsal_pos=False))
            tris.append(mk_tri(tail_b, hip, chest, coral, coral_d, -0.01, dorsal_pos=False))

    # Slender pleated neck & sharp folded head/beak
    head_bob = -0.04 * math.sin(flap_a1) * u_wing
    crown = (lerp(0.76, 0.86, u_nt), 0.0, lerp(0.02, 0.45, u_nt) + head_bob)
    jaw_l = (lerp(0.72, 0.77, u_nt), 0.032, lerp(0.01, 0.35, u_nt) + head_bob)
    jaw_r = (lerp(0.72, 0.77, u_nt), -0.032, lerp(0.01, 0.35, u_nt) + head_bob)
    beak = (
        lerp(0.98, 1.11, u_beak),
        0.0,
        lerp(lerp(0.02, 0.56, u_nt), 0.29, u_beak) + head_bob,
    )
    n_fr = (lerp(0.46, 0.44, u_body), 0.0, lerp(0.0, -0.04, u_body))
    n_bk = (lerp(0.24, 0.20, u_body), 0.0, lerp(0.03, 0.12, u_body))
    n_l = (0.31, lerp(0.14, 0.085, u_body), 0.03)
    n_r = (0.31, lerp(-0.14, -0.085, u_body), 0.03)

    tris.append(mk_tri(n_fr, n_l, crown, cream, coral, 0.005))
    tris.append(mk_tri(n_bk, crown, n_l, coral, cream, 0.005))
    tris.append(mk_tri(n_fr, crown, n_r, cream, coral, 0.005))
    tris.append(mk_tri(n_bk, n_r, crown, coral_d, cream, 0.005))
    # Head beak left & right crisp facets
    tris.append(mk_tri(crown, jaw_l, beak, coral, gold, 0.01, dorsal_pos=False))
    tris.append(mk_tri(crown, beak, jaw_r, coral_d, gold, 0.01, dorsal_pos=False))
    tris.append(mk_tri(jaw_l, jaw_r, beak, gold, cream, 0.008, dorsal_pos=False))

    # Slender swept-back tail spire
    t_tip = (lerp(-0.98, -1.01, u_nt), 0.0, lerp(0.02, 0.44, u_nt) - head_bob * 0.5)
    t_top = (lerp(-0.24, -0.20, u_body), 0.0, lerp(0.03, 0.12, u_body))
    t_bot = (lerp(-0.46, -0.42, u_body), 0.0, lerp(0.0, -0.05, u_body))
    t_l = (-0.31, lerp(0.14, 0.085, u_body), 0.03)
    t_r = (-0.31, lerp(-0.14, -0.085, u_body), 0.03)
    tris.append(mk_tri(t_top, t_l, t_tip, coral, cream, 0.005))
    tris.append(mk_tri(t_bot, t_tip, t_l, coral_d, cream, 0.005))
    tris.append(mk_tri(t_top, t_tip, t_r, coral_d, cream, 0.005))
    tris.append(mk_tri(t_bot, t_r, t_tip, coral, cream, 0.005))

    # Broad articulated two-segment origami wings (coral dorsal, warm cream ventral!)
    a1 = flap_a1 * u_wing
    a2 = flap_a2 * u_wing
    for s in (1.0, -1.0):
        wf = (lerp(0.42, 0.27, u_wing), s * lerp(0.10, 0.11, u_wing), 0.04)
        wb = (lerp(-0.42, -0.28, u_wing), s * lerp(0.10, 0.10, u_wing), 0.04)
        wm = (0.0, s * lerp(0.28, 0.19, u_wing), 0.03)

        r1 = lerp(0.12, 0.54, u_wing)
        r2 = lerp(0.06, 0.72, u_wing)
        c1, s1 = math.cos(a1), math.sin(a1)
        c2, s2 = math.cos(a1 + a2), math.sin(a1 + a2)

        mf = (lerp(0.14, 0.22, u_wing), s * (0.14 + r1 * c1), 0.04 + r1 * s1 + 0.03 * u_wing)
        mb = (lerp(-0.24, -0.34, u_wing), s * (0.13 + r1 * c1 * 0.94), 0.04 + r1 * s1 - 0.03 * u_wing)
        tip = (
            lerp(-0.08, -0.22, u_wing),
            s * (0.14 + r1 * c1 + r2 * c2),
            0.04 + r1 * s1 + r2 * s2,
        )
        # Ensure dorsal (+z when flat) normal maps to coral, ventral to cream
        w_tris = [
            (wf, mf, wm, coral, cream),
            (wm, mb, wb, coral_d, cream),
            (wm, mf, mb, coral, cream),
            (mf, tip, mb, coral, lerp_rgb(cream, gold, 0.28)),
        ]
        for pa, pb, pc, fc, bc in w_tris:
            if s < 0.0:
                pb, pc = pc, pb
            tris.append((
                np.array(pa, dtype=np.float64),
                np.array(pb, dtype=np.float64),
                np.array(pc, dtype=np.float64),
                fc, bc, 0.02 * (1.0 if s < 0.0 else -1.0) * 0.0,
            ))
    return tris


def render_act1_folding_sheet(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    S: float,
    step_f: float,
    key_dir: np.ndarray,
):
    """True 3D hinged origami kite & bird-base folds (frames 0..25)."""
    # Exact Euclidean kite fold coordinates on unit diamond (scaled by S)
    T = np.array([0.0, 1.0, 0.0])
    B = np.array([0.0, -1.0, 0.0])
    L = np.array([-1.0, 0.0, 0.0])
    R = np.array([1.0, 0.0, 0.0])
    mL = np.array([-(2.0 - math.sqrt(2.0)), -(math.sqrt(2.0) - 1.0), 0.0])
    mR = np.array([(2.0 - math.sqrt(2.0)), -(math.sqrt(2.0) - 1.0), 0.0])
    C0 = np.array([0.0, -(math.sqrt(2.0) - 1.0), 0.0])

    ivory = (250, 236, 206)
    ivory_b = (242, 223, 186)
    coral = (235, 92, 66)
    coral_d = (212, 72, 49)
    gold = (243, 186, 74)

    # Fold progress variables
    p_pop = ease_out_back(clamp(step_f / 6.0), s=1.2)
    p_left = ease_in_out_cubic(clamp((step_f - 7.0) / 7.0))
    p_right = ease_in_out_cubic(clamp((step_f - 11.0) / 7.0))
    p_petal = ease_in_out_cubic(clamp((step_f - 18.0) / 7.0))

    scale = S * lerp(0.86, 1.0, p_pop)
    # Turn gently clockwise from pointing up (0) to pointing right (-pi/2) during p_petal
    rot_m = rot_z(-math.pi * 0.5 * p_petal) @ rot_x(-0.04 * (1.0 - p_petal))

    # Slightly narrow mL/mR at end of petal fold so frame 25 seamlessly meets bird-base crane
    mL_s = mL.copy()
    mR_s = mR.copy()
    mL_s[0] = lerp(mL[0], -0.42, p_petal)
    mL_s[1] = lerp(mL[1], 0.0, p_petal)
    mR_s[0] = lerp(mR[0], 0.42, p_petal)
    mR_s[1] = lerp(mR[1], 0.0, p_petal)
    C_s = np.array([0.0, lerp(C0[1], 0.0, p_petal), 0.0])

    th_l = p_left * (math.pi * 0.992)
    th_r = p_right * (math.pi * 0.992)
    L_rot = rotate_axis(L, mL, T, th_l) + np.array([0.0, 0.0, 0.010 * p_left])
    R_rot = rotate_axis(R, T, mR, th_r) + np.array([0.0, 0.0, 0.015 * p_right])

    # Pull folded tips into bird-base center during p_petal
    if p_petal > 0.0:
        L_rot = L_rot * (1.0 - p_petal) + np.array([0.0, -0.02, 0.022]) * p_petal
        R_rot = R_rot * (1.0 - p_petal) + np.array([0.0, -0.02, 0.026]) * p_petal

    tris = [
        # Stationary inner kite base (front=ivory washi, back=coral)
        (T, mL_s, C_s, ivory, coral, -0.02),
        (T, C_s, mR_s, ivory_b, coral_d, -0.02),
        (C_s, mL_s, B, ivory_b, coral, -0.02),
        (C_s, B, mR_s, ivory, coral_d, -0.02),
        # Left hinged kite flap (flips ivory -> coral!)
        (T, L_rot, mL_s, ivory, coral, 0.01 if p_left > 0.5 else 0.0),
        # Right hinged kite flap (flips ivory -> coral!)
        (T, mR_s, R_rot, ivory_b, coral_d, 0.02 if p_right > 0.5 else 0.0),
    ]

    # Subtle decorative gold corner triangle on top tip (fades as petal locks)
    if p_petal < 0.85:
        tg_l = T * 0.78 + mL_s * 0.22 + np.array([0.0, 0.0, 0.002])
        tg_r = T * 0.78 + mR_s * 0.22 + np.array([0.0, 0.0, 0.002])
        tris.append((T + np.array([0.0, 0.0, 0.002]), tg_l, tg_r, gold, coral, -0.012))

    # Third crisp fold (frames 18..25): lower coral petal flaps swing inward covering lower ivory!
    if p_petal > 0.001:
        th_p = p_petal * (math.pi * 0.985)
        pl_out = np.array([-0.74, -0.58, 0.0])
        pr_out = np.array([0.74, -0.58, 0.0])
        h_l = B * 0.52 + mL_s * 0.48
        h_r = B * 0.52 + mR_s * 0.48
        # Blend flap anchor cleanly from mL/mR edge
        pL_rot = rotate_axis(mL_s, B, C_s, -math.pi * 0.01 + (1.0 - p_petal) * 0.0)
        _ = (pl_out, pr_out, h_l, h_r, pL_rot)
        fl = rotate_axis(np.array([-0.46, -0.50, 0.0]), B, mL_s, th_p) + np.array([0.0, 0.0, 0.024])
        fr = rotate_axis(np.array([0.46, -0.50, 0.0]), mR_s, B, th_p) + np.array([0.0, 0.0, 0.028])
        # Constrain final rest position cleanly onto center spine B--C_s
        fl_end = np.array([0.0, -0.02, 0.026])
        fr_end = np.array([0.0, -0.02, 0.030])
        fl = fl * (1.0 - p_petal * 0.55) + fl_end * (p_petal * 0.55)
        fr = fr * (1.0 - p_petal * 0.55) + fr_end * (p_petal * 0.55)
        tris.append((mL_s, B, fl, ivory_b, coral, 0.032))
        tris.append((B, mR_s, fr, ivory, coral_d, 0.035))

    draw_3d_triangles(draw, tris, cx, cy, scale, rot_m, key_dir, persp=8.5, crease_width=2)

    # Faint dashed valley-fold guides on the flat sheet before folds complete
    guide_a = int(125 * (1.0 - smoothstep(4.0, 14.0, step_f)))
    if guide_a > 6:
        def proj(p):
            q = rot_m @ p
            return (cx + q[0] * scale, cy - q[1] * scale)

        for a_pt, b_pt in ((T, B), (L, R), (T, mL), (T, mR)):
            pa, pb = proj(a_pt), proj(b_pt)
            segs = 14
            for k in range(0, segs, 2):
                u0, u1 = k / segs, min(1.0, (k + 1.05) / segs)
                draw.line(
                    [(lerp(pa[0], pb[0], u0), lerp(pa[1], pb[1], u0)),
                     (lerp(pa[0], pb[0], u1), lerp(pa[1], pb[1], u1))],
                    fill=(176, 110, 88, guide_a),
                    width=2,
                )


# ---------------------------------------------------------------------------
# Scene Element Builders
# ---------------------------------------------------------------------------
def draw_sky_bands(canvas: np.ndarray, t: float, grain: np.ndarray,
                   twilight: float, sunset: float, star_phase: float):
    """Layered scalloped/faceted cardstock sky bands with subtle cut-edge shadows."""
    pal_day = [
        (100, 168, 206), (134, 194, 223), (176, 219, 236),
        (236, 229, 208), (247, 213, 178), (244, 192, 152),
    ]
    pal_sun = [
        (72, 114, 164), (112, 138, 182), (188, 138, 150),
        (232, 144, 116), (246, 184, 120), (252, 222, 160),
    ]
    pal_twi = [
        (22, 32, 62), (32, 46, 84), (47, 63, 108),
        (76, 70, 116), (124, 85, 112), (186, 108, 94),
    ]
    cols = []
    for cd, cs, ct in zip(pal_day, pal_sun, pal_twi):
        c = lerp_rgb(cd, cs, sunset)
        c = lerp_rgb(c, ct, twilight)
        cols.append(c)

    sky_img = Image.new("RGB", (W, H), rgb_t(cols[0]))
    d = ImageDraw.Draw(sky_img, "RGBA")
    ys = [0, 108, 208, 304, 396, 486]
    for i in range(1, 6):
        yb = ys[i]
        pts = [(-10, H + 10)]
        step = 160
        for x in range(-10, W + step + 10, step):
            zig = math.sin(x * 0.0085 + i * 1.45) * 14.0 + (7.0 if (x // step + i) % 2 == 0 else -7.0)
            pts.append((float(x), yb + zig))
        pts.append((W + 20, H + 10))
        # Soft upward cardstock seam shadow onto band behind
        for off, al in ((-7, 18), (-4, 28), (-2, 40)):
            spts = [(p[0], p[1] + off) for p in pts]
            d.polygon(spts, fill=(24, 18, 42, al))
        d.polygon(pts, fill=rgba_t(cols[i], 255))
        # Subtle bright cut-edge lip
        top_edge = pts[1:-1]
        lip = lerp_rgb(cols[i], (255, 248, 235), 0.28 * (1.0 - 0.55 * twilight))
        d.line(top_edge, fill=rgba_t(lip, 180), width=2)

    # Punched-out golden diamond stars in Act 4 twilight
    if twilight > 0.08:
        rng = np.random.default_rng(77)
        for k in range(34):
            sx = float(rng.uniform(36, W - 36))
            sy = float(rng.uniform(26, 360))
            sr = float(rng.uniform(2.8, 6.2))
            ph = float(rng.uniform(0.0, math.tau))
            tw = 0.45 + 0.55 * math.sin(star_phase * 2.8 + ph)
            sa = clamp((twilight - 0.08) / 0.65) * tw
            if sa < 0.05:
                continue
            r_in = sr * 0.34
            star_pts = [
                (sx, sy - sr), (sx + r_in, sy - r_in),
                (sx + sr, sy), (sx + r_in, sy + r_in),
                (sx, sy + sr), (sx - r_in, sy + r_in),
                (sx - sr, sy), (sx - r_in, sy - r_in),
            ]
            # Tiny recessed shadow inside punched paper star
            d.polygon([(p[0] - 1.2, p[1] - 1.2) for p in star_pts], fill=(12, 14, 30, int(110 * sa)))
            col_star = lerp_rgb((255, 224, 138), (255, 249, 220), tw)
            d.polygon(star_pts, fill=rgba_t(col_star, 245 * sa))

    arr = np.asarray(sky_img, dtype=np.float32)
    g = grain[:H, :W]
    arr = arr * (1.0 + g[:, :, None] * 0.030) + g[:, :, None] * 1.1
    canvas[:, :, :] = np.clip(arr, 0.0, 255.0)


def draw_pleated_sun(canvas: np.ndarray, sx: float, sy: float, radius: float,
                     rot: float, sunset: float, grain: np.ndarray):
    if radius < 4.0 or sy - radius * 1.8 > H:
        return
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    n_rays = 12
    c_ray_lit = lerp_rgb((252, 214, 92), (249, 168, 76), sunset)
    c_ray_shd = lerp_rgb((238, 166, 54), (224, 112, 56), sunset)
    c_core_lit = lerp_rgb((254, 236, 148), (253, 198, 108), sunset)
    c_core_shd = lerp_rgb((247, 196, 76), (242, 146, 68), sunset)

    r_out = radius * 1.54
    r_mid = radius * 0.94
    for i in range(n_rays):
        a0 = rot + i * (math.tau / n_rays)
        am = a0 + math.tau / (n_rays * 2)
        a1 = a0 + math.tau / n_rays
        p_tip = (sx + math.cos(am) * r_out, sy + math.sin(am) * r_out)
        p_0 = (sx + math.cos(a0) * r_mid, sy + math.sin(a0) * r_mid)
        p_1 = (sx + math.cos(a1) * r_mid, sy + math.sin(a1) * r_mid)
        p_c = (sx + math.cos(am) * (radius * 0.45), sy + math.sin(am) * (radius * 0.45))
        d.polygon([p_c, p_0, p_tip], fill=rgba_t(c_ray_lit, 255))
        d.polygon([p_c, p_tip, p_1], fill=rgba_t(c_ray_shd, 255))
        d.line([p_c, p_tip], fill=rgba_t((255, 246, 200), 170), width=1)

    for i in range(n_rays):
        a0 = rot + i * (math.tau / n_rays)
        a1 = a0 + math.tau / n_rays
        p0 = (sx + math.cos(a0) * radius, sy + math.sin(a0) * radius)
        p1 = (sx + math.cos(a1) * radius, sy + math.sin(a1) * radius)
        col = c_core_lit if math.cos(a0 + 2.2) > -0.05 else c_core_shd
        d.polygon([(sx, sy), p0, p1], fill=rgba_t(col, 255))
        d.line([(sx, sy), p0], fill=rgba_t((255, 248, 218), 110), width=1)

    stamp_layer(canvas, img, dx=9, dy=11, blur=9.0, sh_alpha=0.24,
                umbra_dx=2, umbra_dy=3, umbra_alpha=0.14,
                grain=grain, grain_amp=0.036, gx=41, gy=17, bevel=0.7)


def draw_origami_clouds(canvas: np.ndarray, scroll: float, sunset: float,
                        twilight: float, grain: np.ndarray):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    c_top = lerp_rgb(lerp_rgb((252, 248, 238), (254, 224, 194), sunset), (86, 82, 126), twilight)
    c_mid = lerp_rgb(lerp_rgb((236, 232, 224), (240, 184, 162), sunset), (66, 64, 106), twilight)
    c_bot = lerp_rgb(lerp_rgb((212, 214, 220), (208, 146, 148), sunset), (52, 48, 86), twilight)
    c_rim = lerp_rgb(c_bot, (242, 166, 92), twilight * 0.45)

    specs = [
        (360, 138, 1.05, 0.22),
        (840, 108, 0.86, 0.16),
        (1190, 198, 1.18, 0.26),
        (1580, 146, 0.92, 0.20),
        (1940, 212, 1.02, 0.24),
    ]
    for bx, by, sc, spd in specs:
        cx = ((bx - scroll * spd) % (W + 460)) - 230
        cy = by + math.sin(scroll * 0.008 + bx) * 4.0
        # Faceted angular origami cloud silhouette
        p = lambda dx, dy: (cx + dx * sc, cy + dy * sc)
        fl, fr = p(-98, 22), p(102, 22)
        bl, bm, br = p(-42, 22), p(8, 22), p(52, 22)
        tl, tc, tr = p(-52, -16), p(-2, -44), p(48, -20)
        ml, mr = p(-24, -6), p(28, -4)
        facets = [
            ([fl, tl, ml], c_top), ([fl, ml, bl], c_bot),
            ([tl, tc, ml], c_top), ([tc, mr, ml], c_mid),
            ([tc, tr, mr], c_top), ([tr, fr, mr], c_mid),
            ([ml, bm, bl], c_bot), ([ml, mr, bm], c_mid),
            ([mr, br, bm], c_bot), ([mr, fr, br], c_bot),
        ]
        for pts, col in facets:
            d.polygon(pts, fill=rgba_t(col, 255))
            d.line(pts + [pts[0]], fill=rgba_t(lerp_rgb(col, (120, 110, 128), 0.14), 150), width=1)
        if twilight > 0.25:
            d.line([fl, bl, bm, br, fr], fill=rgba_t(c_rim, int(145 * twilight)), width=2)

    stamp_layer(canvas, img, dx=11, dy=15, blur=9.0, sh_alpha=0.26 * (1.0 - 0.35 * twilight),
                umbra_dx=2, umbra_dy=3, umbra_alpha=0.14,
                grain=grain, grain_amp=0.036, gx=int(-scroll * 0.22), gy=73, bevel=0.75)


def draw_mountain_row(canvas: np.ndarray, peaks, y_base: float, scroll_x: float,
                      pop: float, c_lit, c_shd, c_sub, snow: bool, trees: bool,
                      sunset: float, grain: np.ndarray, gy_seed: int,
                      sh_dx: int, sh_dy: int, sh_blur: float):
    if pop <= 0.015:
        return
    c_l = lerp_rgb(c_lit, (c_lit[0] * 1.12 + 24, c_lit[1] * 0.95 + 8, c_lit[2] * 0.85), sunset * 0.65)
    c_s = lerp_rgb(c_shd, (c_shd[0] * 1.04 + 14, c_shd[1] * 0.86, c_shd[2] * 0.95 + 10), sunset * 0.65)
    c_m = lerp_rgb(c_sub, (c_sub[0] * 1.08 + 18, c_sub[1] * 0.90 + 4, c_sub[2] * 0.90 + 5), sunset * 0.65)
    sn_l = lerp_rgb((252, 247, 236), (255, 218, 178), sunset * 0.72)
    sn_s = lerp_rgb((216, 224, 236), (214, 172, 168), sunset * 0.72)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    hy = lambda y: y_base - (y_base - y) * pop
    skirt_y = min(H + 10, y_base + 230 * clamp(pop))

    any_vis = False
    for px, pw, ph, skew in peaks:
        ax = px - scroll_x
        if ax + pw < -40 or ax - pw > W + 40:
            continue
        any_vis = True
        ay = hy(y_base - ph)
        lx, rx = ax - pw, ax + pw
        mx = ax + pw * skew
        # Left lit face, center sub-facet, right shaded face
        p_apex = (ax, ay)
        p_l = (lx, y_base)
        p_r = (rx, y_base)
        p_m = (mx, y_base)
        p_sl = (lerp(lx, ax, 0.45), hy(y_base - ph * 0.42))
        d.polygon([p_l, p_apex, p_m], fill=rgba_t(c_l, 255))
        d.polygon([p_l, p_sl, p_m], fill=rgba_t(c_m, 255))
        d.polygon([p_apex, p_r, p_m], fill=rgba_t(c_s, 255))
        # Base skirt so no hairline gap beneath hinged mountains
        d.polygon([(lx, y_base - 1), (rx, y_base - 1), (rx, skirt_y), (lx, skirt_y)],
                  fill=rgba_t(lerp_rgb(c_l, c_s, 0.5), 255))
        # Crisp fold snow cap triangles
        if snow and ph > 145:
            sf = 0.34
            sl_x, sl_y = lerp(ax, lx, sf), lerp(ay, y_base, sf)
            sr_x, sr_y = lerp(ax, rx, sf), lerp(ay, y_base, sf)
            sm_x, sm_y = lerp(ax, mx, sf * 1.18), lerp(ay, y_base, sf * 1.18)
            sn_ll = (lerp(sl_x, sm_x, 0.52), lerp(sl_y, sm_y, 0.52) - 8 * pop)
            sn_rr = (lerp(sm_x, sr_x, 0.48), lerp(sm_y, sr_y, 0.48) - 7 * pop)
            d.polygon([p_apex, (sl_x, sl_y), sn_ll, (sm_x, sm_y)], fill=rgba_t(sn_l, 255))
            d.polygon([p_apex, (sm_x, sm_y), sn_rr, (sr_x, sr_y)], fill=rgba_t(sn_s, 255))
        # Crisp central mountain-fold ridge highlight
        ridge_c = lerp_rgb(c_l, (255, 250, 236), 0.42)
        d.line([p_apex, p_m], fill=rgba_t(ridge_c, 195), width=2)

        # Cute layered 3-tier folded origami pine trees tucked along foothills
        if trees and pop > 0.35:
            for frac, th in ((-0.56, 46), (-0.28, 38), (0.24, 52), (0.54, 40)):
                tx = ax + pw * frac
                if tx < -30 or tx > W + 30:
                    continue
                slope_h = ph * (1.0 - abs(frac)) * 0.42
                ty_b = hy(y_base - slope_h)
                ts = th * clamp((pop - 0.2) / 0.8)
                t_l = lerp_rgb((78, 146, 114), (112, 134, 96), sunset * 0.5)
                t_r = lerp_rgb((44, 98, 78), (64, 82, 72), sunset * 0.5)
                for tier in range(3):
                    tw = ts * (0.44 - tier * 0.09)
                    y_bot = ty_b - tier * ts * 0.27
                    y_top = y_bot - ts * 0.42
                    d.polygon([(tx - tw, y_bot), (tx, y_top), (tx, y_bot)], fill=rgba_t(t_l, 255))
                    d.polygon([(tx, y_top), (tx + tw, y_bot), (tx, y_bot)], fill=rgba_t(t_r, 255))

    if not any_vis:
        return
    stamp_layer(canvas, img, dx=sh_dx, dy=sh_dy, blur=sh_blur, sh_alpha=0.38,
                umbra_dx=3, umbra_dy=4, umbra_alpha=0.20,
                grain=grain, grain_amp=0.045, gx=int(-scroll_x), gy=gy_seed, bevel=0.95)


def wave_crest_y(x: float, y_base: float, phase: float, amp: float, wl: float) -> float:
    k = math.tau / wl
    a = x * k + phase
    return y_base - amp * (math.sin(a) + 0.38 * math.sin(2.0 * a + 0.65) + 0.16 * math.cos(3.0 * a))


def draw_paper_boat(canvas: np.ndarray, bx: float, by: float, tilt: float,
                    scale: float, sunset: float, twilight: float, grain: np.ndarray):
    if bx < -120 or bx > W + 120:
        return
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    ct, st = math.cos(tilt), math.sin(tilt)

    def pt(lx, ly):
        return (bx + (lx * ct - ly * st) * scale, by + (lx * st + ly * ct) * scale)

    w_lit = lerp_rgb(lerp_rgb((252, 246, 232), (255, 224, 186), sunset), (178, 174, 198), twilight)
    w_shd = lerp_rgb(lerp_rgb((228, 218, 200), (232, 186, 158), sunset), (126, 124, 156), twilight)
    trim = lerp_rgb((232, 92, 68), (196, 86, 72), twilight)

    # Classic folded Japanese newspaper/origami boat silhouette
    sail_l = [pt(0, -48), pt(-22, -4), pt(0, -4)]
    sail_r = [pt(0, -48), pt(0, -4), pt(22, -4)]
    hull_l = [pt(-56, -12), pt(-14, -4), pt(-32, 20)]
    hull_m1 = [pt(-14, -4), pt(0, 20), pt(-32, 20)]
    hull_m2 = [pt(-14, -4), pt(16, -4), pt(0, 20)]
    hull_m3 = [pt(16, -4), pt(34, 20), pt(0, 20)]
    hull_r = [pt(16, -4), pt(56, -12), pt(34, 20)]
    pennant = [pt(0, -48), pt(-15, -43), pt(0, -37)]

    for poly, col in (
        (sail_l, w_lit), (sail_r, w_shd), (pennant, trim),
        (hull_l, w_lit), (hull_m1, w_shd), (hull_m2, w_lit),
        (hull_m3, w_shd), (hull_r, w_shd),
    ):
        d.polygon(poly, fill=rgba_t(col, 255))
        d.line(poly + [poly[0]], fill=rgba_t(lerp_rgb(col, (60, 48, 56), 0.25), 185), width=1)
    # Coral waterline stripe
    d.line([pt(-42, 4), pt(42, 4)], fill=rgba_t(trim, 230), width=3)

    stamp_layer(canvas, img, dx=6, dy=8, blur=5.0, sh_alpha=0.34,
                umbra_dx=2, umbra_dy=2, umbra_alpha=0.18,
                grain=grain, grain_amp=0.036, gx=19, gy=88, bevel=0.75)


def draw_ocean_wave_row(canvas: np.ndarray, row_idx: int, y_base: float, pop: float,
                        phase: float, amp: float, wl: float, seg_w: int,
                        c_lit, c_shd, c_mid, foam: bool, sunset: float,
                        twilight: float, sun_x: float, lantern_xs, grain: np.ndarray):
    if pop <= 0.015:
        return
    y_shift = (1.0 - pop) * (H - y_base + 65.0)
    yb = y_base + y_shift

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    xs = list(range(-seg_w, W + seg_w * 2, seg_w))
    top_pts = [(float(x), wave_crest_y(float(x), yb, phase, amp, wl)) for x in xs]
    mid_pts = [
        (float(x) + seg_w * 0.45,
         wave_crest_y(float(x) + seg_w * 0.45, yb, phase, amp, wl) + 46.0 + 12.0 * math.sin(i * 1.7 + row_idx))
        for i, x in enumerate(xs)
    ]

    foam_c = lerp_rgb(lerp_rgb((252, 248, 238), (255, 224, 186), sunset * 0.65),
                      (168, 184, 214), twilight * 0.78)
    sun_ref_c = (255, 214, 134)
    lan_ref_c = (255, 178, 78)

    for i in range(len(xs) - 1):
        p0, p1 = top_pts[i], top_pts[i + 1]
        m0, m1 = mid_pts[i], mid_pts[i + 1]
        slope = (p1[1] - p0[1]) / max(seg_w, 1)
        mx = 0.5 * (p0[0] + p1[0])

        # Faceted origami water colors driven by wave slope
        col_a = c_lit if slope < 0.02 else c_shd
        col_b = c_mid if (i % 2 == 0) else lerp_rgb(c_lit, c_shd, 0.62)

        # Warm golden sun reflection diamonds during golden hour
        if sunset > 0.1 and twilight < 0.88:
            d_sun = abs(mx - sun_x) / (155.0 + row_idx * 48.0)
            if d_sun < 1.25:
                refl = math.exp(-d_sun * d_sun * 2.2) * sunset * (1.0 - twilight) * (0.48 if slope < 0.08 else 0.16)
                col_a = lerp_rgb(col_a, sun_ref_c, clamp(refl))

        # Warm amber lantern reflections shimmering across twilight waves!
        if twilight > 0.25 and lantern_xs:
            best_r = 0.0
            for lx, l_int in lantern_xs:
                dl = abs(mx - lx) / (64.0 + row_idx * 16.0)
                if dl < 1.5:
                    shimmer = 0.55 + 0.45 * math.sin(phase * 1.4 + i * 2.1)
                    best_r = max(best_r, math.exp(-dl * dl * 2.4) * l_int * shimmer)
            if best_r > 0.02:
                col_a = lerp_rgb(col_a, lan_ref_c, clamp(best_r * twilight * 0.55))
                col_b = lerp_rgb(col_b, lan_ref_c, clamp(best_r * twilight * 0.24))

        d.polygon([p0, p1, m0], fill=rgba_t(col_a, 255))
        d.polygon([p1, m1, m0], fill=rgba_t(col_b, 255))
        d.polygon([m0, m1, (m1[0], H + 12), (m0[0], H + 12)], fill=rgba_t(c_shd, 255))
        # Crisp origami fold crease between triangles
        crease = lerp_rgb(col_a, (240, 248, 255), 0.18 * (1.0 - 0.5 * twilight))
        d.line([p0, m0], fill=rgba_t(crease, 125), width=1)
        d.line([p1, m0], fill=rgba_t(lerp_rgb(col_b, (10, 24, 38), 0.28), 115), width=1)

        # Sharp triangular origami foam paper crests on peaks
        if foam and i > 0:
            prev_y = top_pts[i - 1][1]
            if p0[1] <= prev_y and p0[1] < p1[1] - 1.5:
                fl = (lerp(p0[0], top_pts[i - 1][0], 0.36), lerp(p0[1], prev_y, 0.36))
                fr = (lerp(p0[0], p1[0], 0.42), lerp(p0[1], p1[1], 0.42))
                fb = (p0[0] + 4.0, p0[1] + 15.0 + row_idx * 2.0)
                d.polygon([p0, fl, fb], fill=rgba_t(foam_c, 250))
                d.polygon([p0, fb, fr], fill=rgba_t(lerp_rgb(foam_c, c_lit, 0.28), 245))

    stamp_layer(canvas, img, dx=0, dy=-10, blur=8.0, sh_alpha=0.34,
                umbra_dx=0, umbra_dy=-3, umbra_alpha=0.18,
                sh_tint=(16, 20, 42), grain=grain, grain_amp=0.040,
                gx=int(phase * wl / math.tau), gy=120 + row_idx * 37, bevel=0.90)


def draw_lantern(d: ImageDraw.ImageDraw, lx: float, ly: float, sc: float,
                 tilt: float, flicker: float, alpha_f: float):
    """Faceted ribbed hexagonal origami sky lantern with glowing core & paper tassel."""
    ct, st = math.cos(tilt), math.sin(tilt)

    def pt(x, y):
        return (lx + (x * ct - y * st) * sc, ly + (x * st + y * ct) * sc)

    a = int(255 * clamp(alpha_f))
    if a <= 4:
        return

    # 3 vertical zones: crown (-54..-36), upper belly (-36..12), lower taper (12..40)
    cols_rib = [
        lerp_rgb((196, 86, 40), (218, 108, 48), flicker),   # far left
        lerp_rgb((242, 160, 56), (252, 184, 72), flicker),  # mid left
        lerp_rgb((255, 232, 138), (255, 248, 198), flicker),  # hot glowing center
        lerp_rgb((238, 148, 50), (249, 174, 68), flicker),  # mid right
        lerp_rgb((176, 72, 34), (198, 92, 42), flicker),    # far right
    ]
    xs_top = [-20, -12, -4.5, 4.5, 12, 20]
    xs_up = [-34, -22, -8, 8, 22, 34]
    xs_lo = [-28, -18, -6.5, 6.5, 18, 28]
    xs_bot = [-17, -11, -4, 4, 11, 17]
    yt, yu, yl, yb = -48, -24, 16, 39

    for i in range(5):
        c_mid = cols_rib[i]
        c_top = lerp_rgb(c_mid, (165, 68, 32), 0.30)
        c_bot = lerp_rgb(c_mid, (255, 244, 190), 0.16 if i in (1, 2, 3) else -0.0)
        # Crown facet
        d.polygon([pt(xs_top[i], yt), pt(xs_top[i + 1], yt),
                   pt(xs_up[i + 1], yu), pt(xs_up[i], yu)], fill=rgba_t(c_top, a))
        # Mid pleated diamond belly (split into 2 crisp triangles!)
        p_tl, p_tr = pt(xs_up[i], yu), pt(xs_up[i + 1], yu)
        p_bl, p_br = pt(xs_lo[i], yl), pt(xs_lo[i + 1], yl)
        d.polygon([p_tl, p_tr, p_br], fill=rgba_t(c_mid, a))
        d.polygon([p_tl, p_br, p_bl], fill=rgba_t(lerp_rgb(c_mid, (255, 244, 186), 0.08), a))
        # Lower taper
        d.polygon([p_bl, p_br, pt(xs_bot[i + 1], yb), pt(xs_bot[i], yb)], fill=rgba_t(c_bot, a))
        # Rib crease lines
        rib_c = rgba_t((130, 48, 24), int(155 * clamp(alpha_f)))
        d.line([pt(xs_top[i], yt), p_tl, p_bl, pt(xs_bot[i], yb)], fill=rib_c, width=max(1, int(round(sc * 1.4))))
    d.line([pt(xs_top[5], yt), pt(xs_up[5], yu), pt(xs_lo[5], yl), pt(xs_bot[5], yb)],
           fill=rgba_t((112, 40, 22), int(165 * clamp(alpha_f))), width=max(1, int(round(sc * 1.4))))

    # Horizontal origami fold seams
    for y_s, xs_s in ((yu, xs_up), (yl, xs_lo)):
        d.line([pt(xs_s[0], y_s), pt(xs_s[-1], y_s)],
               fill=rgba_t((148, 60, 28), int(130 * clamp(alpha_f))), width=1)

    # Top bronze cap & bottom fuel ring + tiny inner candle flame diamond
    cap_c = rgba_t((88, 36, 26), a)
    d.polygon([pt(-22, yt - 5), pt(22, yt - 5), pt(20, yt + 1), pt(-20, yt + 1)], fill=cap_c)
    d.polygon([pt(-19, yb - 1), pt(19, yb - 1), pt(17, yb + 5), pt(-17, yb + 5)], fill=cap_c)
    # Bright glowing candle flame peeking at bottom center
    fh = 9.0 + 3.0 * flicker
    d.polygon([pt(0, yb - fh - 6), pt(5.5, yb - 6), pt(0, yb - 1), pt(-5.5, yb - 6)],
              fill=rgba_t((255, 253, 232), a))
    # Delicate swaying pleated crimson-gold tassel
    sw = math.sin(tilt * 3.0) * 5.0
    d.line([pt(0, yb + 5), pt(sw * 0.5, yb + 18)], fill=rgba_t((238, 178, 72), a), width=max(1, int(round(sc * 1.5))))
    d.polygon([pt(sw * 0.5, yb + 17), pt(sw - 5.0, yb + 33), pt(sw + 5.0, yb + 33)],
              fill=rgba_t((214, 68, 48), a))


def draw_act1_desk(canvas: np.ndarray, y_off: float, title_alpha: float,
                   font_title, font_sub, grain: np.ndarray):
    """Sunlit tabletop kraft/linen cutting board with brass corners & letterpress title."""
    if y_off >= H + 40:
        return
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    yo = float(y_off)

    # Warm kraft-tan tabletop outer surround
    d.rectangle([0, yo, W, H + yo + 4], fill=(202, 181, 152, 255))
    # Subtle cut edge shadow of inner oatmeal-linen diorama board
    bx0, by0, bx1, by1 = 68, 46 + yo, W - 68, H - 46 + yo
    d.rectangle([bx0 + 10, by0 + 12, bx1 + 10, by1 + 12], fill=(92, 74, 58, 78))
    d.rectangle([bx0 + 3, by0 + 4, bx1 + 3, by1 + 4], fill=(92, 74, 58, 56))
    d.rectangle([bx0, by0, bx1, by1], fill=(238, 229, 211, 255))
    # Fine sage hairline craft frame border inside mat
    d.rectangle([bx0 + 18, by0 + 18, bx1 - 18, by1 - 18], outline=(162, 172, 154, 150), width=2)

    # 4 decorative folded gold paper photo-corners
    cs = 34
    for cx, cy, sx, sy in ((bx0, by0, 1, 1), (bx1, by0, -1, 1),
                           (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
        d.polygon([(cx + sx * 3, cy + sy * 4), (cx + sx * (cs + 3), cy + sy * 4),
                   (cx + sx * 3, cy + sy * (cs + 4))], fill=(92, 72, 52, 55))
        d.polygon([(cx, cy), (cx + sx * cs, cy), (cx, cy + sy * cs)], fill=(224, 174, 86, 255))
        d.line([(cx + sx * cs, cy), (cx, cy + sy * cs)], fill=(248, 222, 152, 210), width=2)

    # Subtle decorative scrap origami strips tucked on outer corners (studio craft warmth)
    scraps = [
        ([(118, 86 + yo), (234, 68 + yo), (218, 128 + yo), (104, 140 + yo)], (128, 174, 162)),
        ([(140, 108 + yo), (212, 98 + yo), (222, 158 + yo), (150, 166 + yo)], (242, 198, 134)),
        ([(1062, 558 + yo), (1178, 542 + yo), (1166, 616 + yo), (1050, 628 + yo)], (142, 176, 194)),
        ([(1086, 524 + yo), (1152, 512 + yo), (1168, 578 + yo), (1102, 588 + yo)], (236, 146, 118)),
    ]
    for pts, col in scraps:
        d.polygon([(p[0] + 6, p[1] + 8) for p in pts], fill=(78, 62, 48, 52))
        d.polygon(pts, fill=rgba_t(col, 255))
        d.line([pts[0], pts[2]], fill=rgba_t(lerp_rgb(col, (255, 250, 240), 0.35), 140), width=1)

    # Subtle embossed letterpress title on lower craft mat
    if title_alpha > 0.02:
        a = int(235 * clamp(title_alpha))
        draw_tracked_text(d, W * 0.5, 560 + yo + 1.5, "FOLD  &  FLIGHT",
                          font_title, (255, 250, 240, int(a * 0.85)), tracking=7.5)
        draw_tracked_text(d, W * 0.5, 560 + yo, "FOLD  &  FLIGHT",
                          font_title, (74, 56, 48, a), tracking=7.5)
        draw_tracked_text(d, W * 0.5, 606 + yo, "A  PAPERCRAFT  SHORT",
                          font_sub, (156, 94, 76, int(a * 0.90)), tracking=4.5)

    # Top cut edge drop-shadow when desk falls away like a pop-up book opening!
    stamp_layer(canvas, img, dx=0, dy=-12 if y_off > 2 else 0,
                blur=12.0 if y_off > 2 else 0.0,
                sh_alpha=0.38 if y_off > 2 else 0.0,
                umbra_dx=0, umbra_dy=-3 if y_off > 2 else 0,
                umbra_alpha=0.22 if y_off > 2 else 0.0,
                grain=grain, grain_amp=0.044, gx=12, gy=int(-y_off), bevel=0.9 if y_off > 2 else 0.0)


def crane_trajectory(t: float):
    """Smooth continuous 10-second hero crane path (x, y) in pixels."""
    if t < 1.625:  # frames 0..38 resting/unfolding on desk
        return (640.0, 322.0)
    if t < 1.833:  # frames 39..43 subtle anticipation dip
        u = smoothstep(1.625, 1.833, t)
        return (640.0 - 12.0 * u, 322.0 + 12.0 * math.sin(u * math.pi * 0.85))
    if t < 2.65:   # frames 44..63 energetic liftoff arc into scenic lead room
        u = ease_in_out_cubic((t - 1.833) / (2.65 - 1.833))
        x = lerp(628.0, 470.0, u)
        y = lerp(330.0, 266.0, u) - 42.0 * math.sin(u * math.pi)
        return (x, y)
    if t < 5.50:   # Act 2: joyful gliding over pop-up mountains
        u = (t - 2.65) / (5.50 - 2.65)
        x = lerp(470.0, 548.0, ease_in_out_cubic(u)) + 16.0 * math.sin(u * math.tau)
        y = 258.0 - 34.0 * math.sin(u * math.pi * 2.15) - 10.0 * math.cos(u * math.pi * 3.0)
        return (x, y)
    if t < 8.00:   # Act 3: joyful swoop skimming the faceted ocean wave crest at t≈6.42s!
        u = (t - 5.50) / (8.00 - 5.50)
        x = 548.0 + 78.0 * math.sin(u * math.pi) - 24.0 * u
        skim = math.exp(-((t - 6.42) / 0.56) ** 2)
        y = lerp(256.0, 262.0, u) + 186.0 * skim - 16.0 * math.sin(u * math.pi * 2.0)
        return (x, y)
    # Act 4: serene triumphant climb through glowing sky lanterns
    u = ease_in_out_cubic((t - 8.00) / (10.0 - 8.00))
    x = lerp(524.0, 728.0, u)
    y = lerp(262.0, 198.0, u) - 18.0 * math.sin(u * math.pi)
    return (x, y)


# ---------------------------------------------------------------------------
# Stereo Audio Synthesis: Rosewood Marimba + Paper-Snap SFX + Surf + Chimes
# ---------------------------------------------------------------------------
def fft_bandpass(sig: np.ndarray, lo_hz: float, hi_hz: float) -> np.ndarray:
    m = len(sig)
    freqs = np.fft.rfftfreq(m, 1.0 / SR)
    spec = np.fft.rfft(sig)
    mask = np.clip((freqs - lo_hz * 0.72) / max(lo_hz * 0.35, 1.0), 0.0, 1.0)
    mask *= np.clip((hi_hz * 1.28 - freqs) / max(hi_hz * 0.35, 1.0), 0.0, 1.0)
    return np.fft.irfft(spec * mask, n=m)


def mix_stereo(buf: np.ndarray, t0: float, mono: np.ndarray, pan: float = 0.0, gain: float = 1.0):
    i0 = int(round(t0 * SR))
    if i0 >= len(buf) or i0 + len(mono) <= 0:
        return
    src0 = max(0, -i0)
    dst0 = max(0, i0)
    n = min(len(mono) - src0, len(buf) - dst0)
    if n <= 0:
        return
    ang = (clamp(pan, -1.0, 1.0) + 1.0) * (math.pi * 0.25)
    seg = mono[src0:src0 + n] * gain
    buf[dst0:dst0 + n, 0] += seg * math.cos(ang)
    buf[dst0:dst0 + n, 1] += seg * math.sin(ang)


def synth_audio(wav_path: Path):
    """Synthesize joyful 10.0s stereo marimba score & tactile origami SFX."""
    n_samp = int(round(DURATION * SR))
    buf = np.zeros((n_samp, 2), dtype=np.float64)
    rng = np.random.default_rng(2026)

    def midi_hz(m: float) -> float:
        return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

    def add_marimba(t0: float, midi: float, amp: float, pan: float = 0.0,
                    soft: bool = False, dur: float = 0.95):
        f0 = midi_hz(midi)
        m = int(dur * SR)
        tt = np.arange(m, dtype=np.float64) / SR
        atk = np.clip(tt / (0.0045 if soft else 0.0022), 0.0, 1.0)
        atk = atk * atk * (3.0 - 2.0 * atk)
        tau0 = (0.48 if soft else 0.30) * (64.0 / max(midi, 36.0)) ** 0.75
        tau1 = 0.058 if not soft else 0.042
        tau2 = 0.016
        # Classic rosewood marimba triple-tuned partials: f0, 4*f0 (2 octaves), 9.2*f0
        sig = np.sin(math.tau * f0 * tt) * np.exp(-tt / tau0)
        sig += (0.11 if soft else 0.26) * np.sin(math.tau * f0 * 4.0 * tt) * np.exp(-tt / tau1)
        if not soft and f0 * 9.2 < SR * 0.42:
            sig += 0.055 * np.sin(math.tau * f0 * 9.2 * tt) * np.exp(-tt / tau2)
        # Subtle mallet knock transient
        k_env = np.exp(-tt / 0.0045)
        sig += (0.08 if soft else 0.17) * np.sin(math.tau * min(f0 * 2.5 + 420.0, 3200.0) * tt) * k_env
        sig *= atk * np.clip((dur - tt) / 0.03, 0.0, 1.0)
        mix_stereo(buf, t0, sig, pan=pan, gain=amp)

    def add_chime(t0: float, midi: float, amp: float, pan: float = 0.0, dur: float = 1.45):
        f0 = midi_hz(midi)
        m = int(dur * SR)
        tt = np.arange(m, dtype=np.float64) / SR
        atk = np.clip(tt / 0.003, 0.0, 1.0)
        sig = np.sin(math.tau * f0 * tt) * np.exp(-tt / 0.52)
        if f0 * 2.756 < SR * 0.45:
            sig += 0.24 * np.sin(math.tau * f0 * 2.756 * tt) * np.exp(-tt / 0.19)
        sig *= atk * np.clip((dur - tt) / 0.05, 0.0, 1.0)
        mix_stereo(buf, t0, sig, pan=pan, gain=amp)

    def add_paper_fold(t0: float, dur: float = 0.14, amp: float = 0.26,
                       pan: float = 0.0, snap: bool = True, lo: float = 1500, hi: float = 6800):
        m = int(dur * SR)
        tt = np.arange(m, dtype=np.float64) / SR
        noise = rng.standard_normal(m)
        swipe = fft_bandpass(noise, lo, hi)
        env = np.sin(math.pi * np.clip(tt / dur, 0.0, 1.0)) ** 1.3
        sig = swipe * env * 0.85
        if snap:
            # Crisp crease snap + papery body pop near end of swipe
            sm = int(0.048 * SR)
            ts = np.arange(sm, dtype=np.float64) / SR
            sn = fft_bandpass(rng.standard_normal(sm), 2200, 9200) * np.exp(-ts / 0.0085)
            pop_f = 340.0 * np.exp(-ts * 45.0) + 125.0
            pop = np.sin(math.tau * np.cumsum(pop_f) / SR) * np.exp(-ts / 0.014)
            mix_stereo(buf, t0 + dur * 0.72, sn * 1.15 + pop * 0.42, pan=pan, gain=amp)
        mix_stereo(buf, t0, sig, pan=pan, gain=amp * 0.75)

    def add_cardboard_pop(t0: float, amp: float = 0.24, pitch: float = 1.0, pan: float = 0.0):
        m = int(0.095 * SR)
        tt = np.arange(m, dtype=np.float64) / SR
        freq = (240.0 * pitch) * np.exp(-tt * 28.0) + 78.0 * pitch
        thump = np.sin(math.tau * np.cumsum(freq) / SR) * np.exp(-tt / 0.026)
        rustle = fft_bandpass(rng.standard_normal(m), 1100, 4800) * np.exp(-tt / 0.022)
        mix_stereo(buf, t0, thump * 0.85 + rustle * 0.52, pan=pan, gain=amp)

    def add_wing_flutter(t0: float, amp: float = 0.11, pan: float = 0.0):
        m = int(0.16 * SR)
        tt = np.arange(m, dtype=np.float64) / SR
        w = fft_bandpass(rng.standard_normal(m), 520, 2900)
        env = (tt / 0.045) ** 1.2 * np.exp(-tt / 0.042)
        env /= max(float(np.max(env)), 1e-6)
        mix_stereo(buf, t0, w * env, pan=pan, gain=amp)

    # --- 1. Tactile Origami Paper SFX synced directly to video frames ---
    add_paper_fold(7 / FPS, dur=0.22, amp=0.28, pan=-0.38, snap=True)   # Left kite fold
    add_paper_fold(11 / FPS, dur=0.22, amp=0.28, pan=0.38, snap=True)   # Right kite fold
    add_paper_fold(18 / FPS, dur=0.24, amp=0.30, pan=0.0, snap=True, lo=1200, hi=6200)  # Petal fold
    add_paper_fold(27 / FPS, dur=0.32, amp=0.20, pan=-0.15, snap=False, lo=1600, hi=7200)  # Unfold bloom
    add_paper_fold(35 / FPS, dur=0.07, amp=0.22, pan=0.22, snap=True, lo=2800, hi=9500)  # Crisp beak crease
    add_wing_flutter(44 / FPS, amp=0.28, pan=0.05)                      # Big takeoff flap!
    add_paper_fold(45 / FPS, dur=0.14, amp=0.22, pan=0.12, snap=True, lo=2200, hi=8500)  # Confetti burst
    add_wing_flutter(53 / FPS, amp=0.20, pan=-0.10)
    # Mountain pop-up hinge pops
    add_cardboard_pop(60 / FPS, amp=0.22, pitch=0.86, pan=-0.28)
    add_cardboard_pop(68 / FPS, amp=0.24, pitch=1.02, pan=0.08)
    add_cardboard_pop(76 / FPS, amp=0.26, pitch=1.18, pan=0.30)
    # Airy wingbeat paper flutters during flight
    for wf, wp in ((86, -0.15), (104, -0.05), (122, 0.05), (144, 0.12),
                   (166, 0.04), (192, -0.04), (214, 0.14)):
        add_wing_flutter(wf / FPS, amp=0.095, pan=wp)
    # Wave-skim paper spray rustle at frame 154 (6.42s)
    add_paper_fold(153 / FPS, dur=0.28, amp=0.24, pan=0.18, snap=False, lo=2400, hi=9200)

    # --- 2. Gentle paper-ocean surf shush (Act 3 & faint in Act 4) ---
    surf_m = int(4.6 * SR)
    tsurf = np.arange(surf_m, dtype=np.float64) / SR
    sl = fft_bandpass(rng.standard_normal(surf_m), 260, 1550)
    sr_n = fft_bandpass(rng.standard_normal(surf_m), 280, 1620)
    fade = np.clip(tsurf / 0.75, 0.0, 1.0) * np.clip((4.6 - tsurf) / 1.15, 0.0, 1.0)
    swell = 0.55 + 0.45 * np.sin(math.tau * tsurf * 0.62 - 0.6)
    i_s = int(5.2 * SR)
    n_s = min(surf_m, n_samp - i_s)
    buf[i_s:i_s + n_s, 0] += sl[:n_s] * fade[:n_s] * swell[:n_s] * 0.055
    buf[i_s:i_s + n_s, 1] += sr_n[:n_s] * fade[:n_s] * (1.1 - swell[:n_s] * 0.5) * 0.055

    # --- 3. Joyful Rosewood Marimba Score (C Major Pentatonic / Cmaj9, 120 BPM) ---
    melody = [
        # Act 1: Playful unfolding (0.0 - 1.85s)
        (0.12, 72, 0.18, -0.25), (0.37, 76, 0.16, 0.18), (0.62, 79, 0.18, 0.30),
        (0.95, 81, 0.19, -0.15), (1.18, 79, 0.16, 0.10), (1.42, 76, 0.17, -0.20),
        (1.62, 79, 0.18, 0.15), (1.75, 81, 0.20, 0.25),
        # Takeoff rolled chord + Act 2 joyful mountain bounce (1.88 - 5.4s)
        (1.88, 72, 0.21, -0.35), (1.90, 76, 0.21, -0.10), (1.92, 79, 0.22, 0.15), (1.94, 84, 0.27, 0.35),
        (2.25, 79, 0.18, 0.10), (2.50, 76, 0.21, -0.22), (2.75, 79, 0.22, 0.18),
        (3.00, 84, 0.25, 0.32), (3.25, 83, 0.19, 0.16), (3.50, 79, 0.21, -0.12),
        (3.75, 81, 0.20, 0.08), (4.00, 76, 0.22, -0.24), (4.25, 79, 0.19, 0.05),
        (4.50, 81, 0.23, 0.22), (4.75, 84, 0.24, 0.34), (5.00, 81, 0.20, 0.12),
        (5.25, 79, 0.21, -0.16),
        # Act 3: Soaring ocean wave melody (5.5 - 7.9s)
        (5.50, 77, 0.22, -0.26), (5.75, 81, 0.21, 0.08), (6.00, 84, 0.25, 0.30),
        (6.25, 86, 0.22, 0.38),
        # Sparkling splash arpeggio right at wave skim (6.42s)!
        (6.40, 79, 0.16, -0.20), (6.48, 84, 0.18, 0.0), (6.56, 88, 0.22, 0.25), (6.64, 91, 0.19, 0.42),
        (6.88, 84, 0.20, 0.15), (7.12, 83, 0.21, -0.10), (7.38, 79, 0.21, -0.22),
        (7.62, 81, 0.22, 0.06), (7.85, 84, 0.23, 0.24),
        # Act 4: Warm glowing lantern resolution (8.0 - 9.4s)
        (8.05, 77, 0.20, -0.32), (8.22, 81, 0.20, -0.08), (8.38, 84, 0.21, 0.18), (8.55, 88, 0.22, 0.34),
        # Final lush Cmaj9 rolled marimba chord at 8.78s
        (8.78, 60, 0.22, -0.30), (8.81, 67, 0.20, -0.18), (8.84, 72, 0.20, -0.05),
        (8.87, 76, 0.21, 0.10), (8.90, 79, 0.21, 0.22), (8.93, 83, 0.19, 0.34), (8.96, 86, 0.20, 0.42),
    ]
    for t_n, m_n, a_n, p_n in melody:
        add_marimba(t_n, m_n, a_n, pan=p_n, soft=False, dur=1.05)

    # Warm yarn-mallet bass marimba pulse
    bass = [
        (0.12, 48, 0.18), (1.12, 55, 0.16),
        (1.88, 48, 0.26), (2.50, 55, 0.20), (3.00, 48, 0.24), (3.50, 55, 0.20),
        (4.00, 45, 0.24), (4.50, 52, 0.19), (5.00, 48, 0.20),
        (5.50, 41, 0.25), (6.00, 48, 0.21), (6.50, 48, 0.24), (7.00, 43, 0.24), (7.50, 50, 0.19),
        (8.05, 41, 0.24), (8.42, 43, 0.22), (8.78, 48, 0.27),
    ]
    for t_b, m_b, a_b in bass:
        add_marimba(t_b, m_b, a_b, pan=-0.08, soft=True, dur=1.35)

    # Delicate inner accompaniment ostinato pulses (Acts 2 & 3)
    ost = [
        (2.12, 67), (2.37, 64), (2.62, 67), (2.87, 72),
        (3.12, 67), (3.37, 71), (3.62, 67), (3.87, 62),
        (4.12, 64), (4.37, 69), (4.62, 72), (4.87, 69),
        (5.62, 65), (5.87, 69), (6.12, 72), (6.75, 67),
        (7.25, 67), (7.50, 71),
    ]
    for k, (t_o, m_o) in enumerate(ost):
        add_marimba(t_o, m_o, 0.095, pan=(-0.38 if k % 2 == 0 else 0.38), soft=True, dur=0.55)

    # Sparkling glockenspiel chimes (beak fold + Act 4 ascending lanterns!)
    add_chime(36 / FPS, 91, 0.10, pan=0.28, dur=0.85)
    for tc, mc, pc in (
        (7.92, 88, -0.45), (8.18, 91, 0.38), (8.46, 95, -0.22),
        (8.72, 98, 0.44), (9.02, 96, -0.15), (9.24, 91, 0.28),
    ):
        add_chime(tc, mc, 0.092, pan=pc, dur=1.35)

    # --- 4. Cozy warm studio room stereo reverb (multi-tap cross-delay) ---
    wet = np.zeros_like(buf)
    taps = (
        (0.029, 0.22, False), (0.047, 0.17, True), (0.071, 0.13, False),
        (0.103, 0.095, True), (0.149, 0.065, False), (0.211, 0.042, True),
    )
    for dt, g, swap in taps:
        d_s = int(dt * SR)
        if d_s < n_samp:
            src = buf[:-d_s, ::-1] if swap else buf[:-d_s]
            wet[d_s:] += src * g
    # Warm low-pass on reverb tail
    wet[:, 0] = fft_bandpass(wet[:, 0], 60.0, 4200.0)
    wet[:, 1] = fft_bandpass(wet[:, 1], 60.0, 4200.0)
    buf += wet * 0.62

    # Smooth fade-in/out & soft-knee peak normalization
    fi = int(0.02 * SR)
    fo = int(0.45 * SR)
    buf[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    buf[-fo:] *= (np.linspace(1.0, 0.0, fo) ** 1.6)[:, None]
    peak = max(float(np.max(np.abs(buf))), 1e-6)
    buf = np.tanh(buf / peak * 1.12) * (0.84 / math.tanh(1.12))
    pcm = np.clip(np.round(buf * 32767.0), -32768, 32767).astype("<i2")

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Main procedural video renderer piping raw RGB24 directly to ffmpeg stdin
# ---------------------------------------------------------------------------
def main():
    out_path = Path(__file__).resolve().parent / "output.mp4"
    grain = build_paper_grain()
    vignette, softbox = build_studio_maps()
    font_title = load_macos_font(40, bold=True)
    font_sub = load_macos_font(15, bold=False)
    font_end = load_macos_font(30, bold=True)

    # Deterministic pop-up mountain ranges sloping into the coast at the right
    peaks_far = [
        (120, 220, 215, 0.14), (420, 270, 285, -0.10), (760, 250, 255, 0.12),
        (1080, 290, 305, -0.08), (1410, 260, 240, 0.15), (1710, 230, 185, -0.12),
        (1970, 200, 128, 0.08),
    ]
    peaks_mid = [
        (40, 210, 195, -0.12), (310, 250, 245, 0.10), (640, 270, 268, -0.14),
        (980, 240, 226, 0.12), (1320, 280, 260, -0.10), (1680, 260, 215, 0.14),
        (2020, 240, 165, -0.08), (2310, 200, 108, 0.10),
    ]
    peaks_near = [
        (170, 240, 190, 0.12), (510, 270, 228, -0.10), (880, 250, 204, 0.15),
        (1250, 290, 238, -0.12), (1640, 270, 212, 0.10), (2020, 260, 178, -0.14),
        (2390, 250, 140, 0.12), (2710, 220, 96, -0.08),
    ]

    # Confetti paper sparks burst at crane liftoff (frame 45)
    rng_p = np.random.default_rng(108)
    confetti = []
    conf_cols = [(245, 192, 78), (252, 242, 220), (238, 104, 76), (134, 186, 174)]
    for k in range(16):
        ang = rng_p.uniform(0.0, math.tau)
        spd = rng_p.uniform(85.0, 265.0)
        confetti.append((
            math.cos(ang) * spd - 35.0,
            math.sin(ang) * spd - 45.0,
            float(rng_p.uniform(7.0, 14.0)),
            float(rng_p.uniform(0.0, math.tau)),
            float(rng_p.uniform(-7.0, 7.0)),
            conf_cols[k % len(conf_cols)],
        ))

    # Wave-skim paper spray diamonds spawned at frame 154 (6.42s)
    spray = []
    spray_cols = [(252, 248, 238), (222, 242, 246), (255, 230, 194)]
    for k in range(14):
        ang = rng_p.uniform(-2.65, -0.55)
        spd = rng_p.uniform(95.0, 245.0)
        spray.append((
            math.cos(ang) * spd - 110.0,
            math.sin(ang) * spd - 55.0,
            float(rng_p.uniform(5.5, 11.5)),
            float(rng_p.uniform(0.0, math.tau)),
            float(rng_p.uniform(-8.5, 8.5)),
            spray_cols[k % len(spray_cols)],
        ))

    # 14 multi-depth glowing origami sky lanterns: (depth_group, bx, start_y, rise_spd, scale, drift_x, phase)
    lanterns = [
        # Back tiny dreamy lanterns
        (0, 195, 455, 62, 0.36, -12, 0.4),
        (0, 410, 495, 74, 0.42, -16, 1.7),
        (0, 620, 440, 58, 0.34, -10, 2.9),
        (0, 845, 480, 68, 0.40, -14, 0.9),
        (0, 1025, 450, 64, 0.38, -12, 4.1),
        (0, 1185, 510, 72, 0.36, -15, 2.1),
        # Midground hero lanterns floating around crane
        (1, 295, 540, 112, 0.68, -22, 1.2),
        (1, 495, 590, 104, 0.62, -18, 3.4),
        (1, 765, 560, 118, 0.72, -24, 0.2),
        (1, 955, 515, 108, 0.66, -20, 2.6),
        (1, 650, 635, 96, 0.56, -16, 4.8),
        (1, 1080, 610, 102, 0.60, -22, 5.4),
        # Foreground lush framing lanterns (left & right margins)
        (2, 128, 665, 152, 1.08, -26, 0.7),
        (2, 1152, 645, 144, 1.02, -28, 3.1),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "score.wav"
        synth_audio(wav_path)

        cmd = [
            FFMPEG_BIN, "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(wav_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2",
            "-movflags", "+faststart", "-shortest",
            str(out_path),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        canvas = np.zeros((H, W, 3), dtype=np.float32)

        try:
            for f in range(N_FRAMES):
                t = f / FPS
                # Authentic stop-motion on-twos stepped clock (12 poses/sec)
                step_i = f // 2
                step_f = float(step_i * 2)
                t_step = step_f / FPS
                # Hybrid time for camera glide: lush & smooth with subtle tactile stop-motion pulse
                t_cam = lerp(t, t_step, 0.30)

                # Deterministic tiny rostrum-camera micro-jitter per stepped frame
                jit_x = math.sin(step_i * 12.9898) * 0.45
                jit_y = math.cos(step_i * 78.233) * 0.35

                # Lighting & color-arc envelopes
                sunset = smoothstep(4.5, 6.3, t_cam)
                twilight = smoothstep(7.25, 8.75, t_cam)
                desk_p = ease_in_out_cubic(clamp((t_cam - 2.20) / 0.68))
                desk_y_off = desk_p * (H + 60.0)
                world_scroll = max(0.0, t_cam - 2.35) * 440.0

                key_dir = v_norm(np.array([
                    lerp(-0.48, -0.25, twilight),
                    lerp(0.56, 0.36, twilight),
                    lerp(0.68, 0.78, twilight),
                ], dtype=np.float64))

                # ---------------------------------------------------------------
                # Background sky, sun, clouds, mountains, ocean (visible once desk opens)
                # ---------------------------------------------------------------
                if desk_y_off > 1.0:
                    draw_sky_bands(canvas, t_cam, grain, twilight, sunset, t_step)

                    # Pleated rotating origami sun sinking smoothly into twilight ocean
                    sun_pop = ease_out_back(clamp((t_step - 2.40) / 0.55), s=1.45)
                    sun_x = lerp(218.0, 275.0, smoothstep(2.5, 8.0, t_cam))
                    sun_y = lerp(164.0, 495.0, smoothstep(4.4, 7.95, t_cam)) + (1.0 - sun_pop) * 90.0
                    sun_r = 62.0 * clamp(sun_pop, 0.0, 1.15) * (1.0 - smoothstep(7.55, 8.20, t_cam))
                    if sun_r > 2.0:
                        add_radial_glow(canvas, sun_x, sun_y, sun_r * 3.1,
                                        (255, 240, 178), (255, 184, 96),
                                        strength=(0.24 + 0.16 * sunset) * (1.0 - twilight))
                        draw_pleated_sun(canvas, sun_x, sun_y, sun_r, t_step * 0.28, sunset, grain)

                    draw_origami_clouds(canvas, world_scroll, sunset, twilight, grain)

                    # Soft pastel meadow ground card beneath pop-up mountains before ocean covers it
                    if t_cam < 6.0:
                        g_col = lerp_rgb((186, 206, 178), (192, 168, 146), sunset)
                        canvas[525:, :, :] = np.array(g_col, dtype=np.float32)[None, None, :]

                    # Act 2: 3 parallax rows of hinged pop-up origami mountains!
                    if t_cam < 6.65:
                        pop_far = ease_out_back(clamp((t_step - 2.48) / 0.52), s=1.45)
                        pop_mid = ease_out_back(clamp((t_step - 2.80) / 0.52), s=1.45)
                        pop_near = ease_out_back(clamp((t_step - 3.14) / 0.52), s=1.45)
                        m_sc = max(0.0, t_cam - 2.45)
                        draw_mountain_row(
                            canvas, peaks_far, 540.0, m_sc * 410.0, pop_far,
                            (134, 156, 188), (94, 114, 146), (114, 136, 168),
                            snow=True, trees=False, sunset=sunset, grain=grain,
                            gy_seed=11, sh_dx=10, sh_dy=12, sh_blur=7.0,
                        )
                        draw_mountain_row(
                            canvas, peaks_mid, 608.0, m_sc * 560.0, pop_mid,
                            (96, 158, 146), (62, 114, 106), (78, 138, 128),
                            snow=True, trees=False, sunset=sunset, grain=grain,
                            gy_seed=53, sh_dx=12, sh_dy=14, sh_blur=8.0,
                        )
                        draw_mountain_row(
                            canvas, peaks_near, 682.0, m_sc * 740.0, pop_near,
                            (74, 136, 114), (44, 92, 78), (58, 114, 96),
                            snow=False, trees=True, sunset=sunset, grain=grain,
                            gy_seed=97, sh_dx=13, sh_dy=15, sh_blur=9.0,
                        )

                    # Precompute active lantern positions for Act 4 twilight glow & ocean reflections
                    lan_vis = smoothstep(7.45, 8.20, t_cam)
                    active_lanterns = []
                    lantern_refl = []
                    if lan_vis > 0.005:
                        dt_l = max(0.0, t_cam - 7.35)
                        for grp, bx, sy0, rspd, lsc, dx_v, ph in lanterns:
                            lx = bx + dx_v * dt_l + math.sin(t_step * 1.6 + ph) * (10.0 * lsc)
                            ly = sy0 - rspd * dt_l + math.cos(t_step * 1.1 + ph) * 3.5
                            tilt = math.sin(t_step * 1.85 + ph) * 0.085
                            flick = 0.5 + 0.5 * math.sin(t_step * 9.5 + ph * 3.1)
                            la = lan_vis * smoothstep(720.0, 560.0, ly)
                            if la > 0.02 and -120 < lx < W + 120 and -120 < ly < H + 120:
                                active_lanterns.append((grp, lx, ly, lsc, tilt, flick, la))
                                if ly < 530:
                                    lantern_refl.append((lx, la * lsc * 1.15))

                    # Back lanterns floating behind distant waves & crane
                    if active_lanterns:
                        bl_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        bld = ImageDraw.Draw(bl_img, "RGBA")
                        for grp, lx, ly, lsc, tilt, flick, la in active_lanterns:
                            if grp == 0:
                                add_radial_glow(canvas, lx, ly, 125.0 * lsc,
                                                (255, 226, 130), (242, 128, 42),
                                                strength=0.40 * la * (0.88 + 0.16 * flick))
                                draw_lantern(bld, lx, ly, lsc, tilt, flick, la * 0.94)
                        stamp_layer(canvas, bl_img, dx=3, dy=5, blur=4.0, sh_alpha=0.14,
                                    umbra_alpha=0.0, grain=grain, grain_amp=0.028, bevel=0.35)

                    # Act 3 & 4: 4 layered parallax faceted origami ocean wave strips + paper boat
                    if t_cam >= 5.10:
                        w_pal = [
                            ((62, 126, 152), (38, 86, 110), (48, 104, 128), 494.0, 14.0, 290.0, 62, 2.0, False),
                            ((72, 148, 172), (44, 104, 128), (58, 126, 150), 542.0, 18.0, 340.0, 68, 2.9, True),
                            ((86, 168, 186), (52, 120, 142), (68, 144, 164), 598.0, 22.0, 400.0, 74, 3.9, True),
                            ((48, 110, 136), (26, 70, 94), (36, 90, 114), 660.0, 25.0, 460.0, 82, 5.1, True),
                        ]
                        w_twi = [
                            ((32, 48, 84), (20, 32, 60), (26, 40, 72)),
                            ((36, 56, 94), (22, 36, 66), (28, 46, 80)),
                            ((30, 48, 84), (18, 30, 56), (24, 38, 70)),
                            ((20, 34, 62), (12, 20, 42), (16, 26, 52)),
                        ]
                        for ri, (cl, cs, cm, yb, wamp, wl, sw, spd, has_f) in enumerate(w_pal):
                            w_pop = ease_out_back(clamp((t_step - (5.16 + ri * 0.14)) / 0.56), s=1.05)
                            w_pop = clamp(w_pop, 0.0, 1.04)
                            phase = (t_cam - 5.10) * spd + ri * 1.35
                            cl_t = lerp_rgb(cl, w_twi[ri][0], twilight)
                            cs_t = lerp_rgb(cs, w_twi[ri][1], twilight)
                            cm_t = lerp_rgb(cm, w_twi[ri][2], twilight)
                            draw_ocean_wave_row(
                                canvas, ri, yb, w_pop, phase, wamp * lerp(1.0, 0.62, twilight),
                                wl, sw, cl_t, cs_t, cm_t, has_f, sunset, twilight,
                                sun_x, lantern_refl, grain,
                            )
                            # Cute folded cream origami paper boat tucked between wave rows 1 & 2!
                            if ri == 1 and 5.55 <= t_cam <= 8.35:
                                bx = lerp(1340.0, -110.0, (t_cam - 5.55) / (8.35 - 5.55))
                                w_y = wave_crest_y(bx, yb + (1.0 - w_pop) * 180.0, phase,
                                                   wamp * lerp(1.0, 0.62, twilight), wl)
                                w_y2 = wave_crest_y(bx + 18.0, yb + (1.0 - w_pop) * 180.0, phase,
                                                    wamp * lerp(1.0, 0.62, twilight), wl)
                                tilt_b = math.atan2(w_y2 - w_y, 18.0) * 0.85
                                draw_paper_boat(canvas, bx, w_y - 3.0, tilt_b, 0.92,
                                                sunset, twilight, grain)

                    # Wave-skim diamond paper spray chips (frame 154..176)
                    if 153 <= f <= 178:
                        dt_sp = (t_step - 153 / FPS)
                        if dt_sp >= 0.0:
                            sp_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                            spd_d = ImageDraw.Draw(sp_img, "RGBA")
                            sa_f = clamp(1.0 - dt_sp / 0.95)
                            for vx, vy, sz, r0, vr, sc_col in spray:
                                px = 612.0 + vx * dt_sp
                                py = 468.0 + vy * dt_sp + 360.0 * dt_sp * dt_sp
                                rr = r0 + vr * dt_sp
                                cr, sr_a = math.cos(rr), math.sin(rr)
                                pts = [
                                    (px + cr * sz, py + sr_a * sz),
                                    (px - sr_a * sz * 0.52, py + cr * sz * 0.52),
                                    (px - cr * sz, py - sr_a * sz),
                                    (px + sr_a * sz * 0.52, py - cr * sz * 0.52),
                                ]
                                spd_d.polygon(pts, fill=rgba_t(sc_col, 245 * sa_f))
                            stamp_layer(canvas, sp_img, dx=4, dy=5, blur=3.0, sh_alpha=0.22 * sa_f,
                                        umbra_alpha=0.0, grain=grain, grain_amp=0.02, bevel=0.35)

                    # 2 tiny distant companion cream origami cranes joining in Act 4!
                    if t_cam > 8.15:
                        cc_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        ccd = ImageDraw.Draw(cc_img, "RGBA")
                        cu = ease_out_cubic(clamp((t_cam - 8.15) / 1.85))
                        for idx, (ox, oy, csc, ph_c) in enumerate((
                            (lerp(-50, 445, cu), lerp(315, 250, cu), 36.0, 0.9),
                            (lerp(-110, 365, cu), lerp(240, 178, cu), 26.0, 2.5),
                        )):
                            ca1 = 0.60 * math.sin(t_step * 7.4 + ph_c) + 0.08
                            ca2 = 0.34 * math.sin(t_step * 7.4 + ph_c - 0.72)
                            c_tris = build_crane_mesh(
                                1.0, ca1, ca2,
                                coral=(248, 236, 212), coral_d=(224, 208, 184),
                                cream=(244, 186, 86), gold=(236, 112, 78),
                            )
                            crm = rot_z(0.14) @ rot_y(-0.22) @ rot_x(-1.14)
                            draw_3d_triangles(ccd, c_tris, ox, oy, csc, crm, key_dir,
                                              warm_bounce=0.72 * twilight, twilight=twilight,
                                              crease_width=1)
                        stamp_layer(canvas, cc_img, dx=6, dy=8, blur=5.0, sh_alpha=0.22,
                                    umbra_alpha=0.10, grain=grain, grain_amp=0.025, bevel=0.4)

                    # Midground glowing paper lanterns (behind & beside crane)
                    if active_lanterns:
                        ml_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        mld = ImageDraw.Draw(ml_img, "RGBA")
                        for grp, lx, ly, lsc, tilt, flick, la in active_lanterns:
                            if grp == 1:
                                add_radial_glow(canvas, lx, ly, 165.0 * lsc,
                                                (255, 230, 134), (246, 134, 44),
                                                strength=0.48 * la * (0.88 + 0.16 * flick))
                                draw_lantern(mld, lx, ly, lsc, tilt, flick, la)
                        stamp_layer(canvas, ml_img, dx=6, dy=8, blur=6.0, sh_alpha=0.22,
                                    umbra_dx=2, umbra_dy=2, umbra_alpha=0.12,
                                    grain=grain, grain_amp=0.032, gx=29, gy=44, bevel=0.55)

                # ---------------------------------------------------------------
                # Act 1 Craft Desk Layer (drops open cleanly down off-screen f 53..69)
                # ---------------------------------------------------------------
                if desk_y_off < H + 40:
                    title_a = smoothstep(0.05, 0.42, t) * (1.0 - smoothstep(1.88, 2.25, t))
                    draw_act1_desk(canvas, desk_y_off, title_a, font_title, font_sub, grain)

                # ---------------------------------------------------------------
                # Liftoff origami confetti paper diamonds (frames 44..72)
                # ---------------------------------------------------------------
                if 44 <= f <= 74:
                    dt_c = t_step - 44 / FPS
                    if dt_c >= 0.0:
                        cf_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        cfd = ImageDraw.Draw(cf_img, "RGBA")
                        ca_f = clamp(1.0 - dt_c / 1.15)
                        for vx, vy, sz, r0, vr, cc in confetti:
                            px = 626.0 + vx * dt_c
                            py = 330.0 + vy * dt_c + 145.0 * dt_c * dt_c
                            rr = r0 + vr * dt_c
                            cr, sr_a = math.cos(rr), math.sin(rr)
                            pts = [
                                (px + cr * sz, py + sr_a * sz),
                                (px - sr_a * sz * 0.62, py + cr * sz * 0.62),
                                (px - cr * sz, py - sr_a * sz),
                                (px + sr_a * sz * 0.62, py - cr * sz * 0.62),
                            ]
                            cfd.polygon(pts, fill=rgba_t(cc, 250 * ca_f))
                        stamp_layer(canvas, cf_img, dx=6, dy=9, blur=4.0, sh_alpha=0.25 * ca_f,
                                    umbra_alpha=0.0, grain=grain, grain_amp=0.03, bevel=0.45)

                # ---------------------------------------------------------------
                # Hero Origami Sheet (f 0..24) -> Seamless 3D Paper Crane (f 25..239)
                # ---------------------------------------------------------------
                hero_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                hd = ImageDraw.Draw(hero_img, "RGBA")

                if step_f < 25.0:
                    render_act1_folding_sheet(hd, 640.0 + jit_x, 322.0 + jit_y, 162.0, step_f, key_dir)
                    # Dynamic shadow height lifts softly during each 3D flap fold!
                    lift = (
                        math.sin(clamp((step_f - 7.0) / 7.0) * math.pi)
                        + math.sin(clamp((step_f - 11.0) / 7.0) * math.pi)
                        + math.sin(clamp((step_f - 18.0) / 7.0) * math.pi)
                    )
                    sh_dx = int(10 + 11 * lift)
                    sh_dy = int(13 + 14 * lift)
                    stamp_layer(canvas, hero_img, dx=sh_dx, dy=sh_dy,
                                blur=6.5 + 5.5 * lift, sh_alpha=0.38,
                                umbra_dx=3, umbra_dy=4, umbra_alpha=0.22,
                                grain=grain, grain_amp=0.038, gx=7, gy=19, bevel=0.85)
                else:
                    unfold = clamp((step_f - 25.0) / 14.0)
                    cx, cy = crane_trajectory(t_cam)
                    cx += jit_x
                    cy += jit_y

                    # Smoothly tilt from flat dorsal overhead pose into iconic 3/4 flying profile
                    fly_u = ease_in_out_cubic(clamp((t_cam - 1.56) / 0.72))
                    tilt_x = lerp(0.0, -1.16, fly_u) + 0.08 * math.sin(t_step * 2.2) * fly_u
                    yaw_y = lerp(0.0, -0.25, fly_u)

                    # Automatic trajectory flight pitch
                    _, cy_prev = crane_trajectory(max(0.0, t_cam - 0.06))
                    _, cy_next = crane_trajectory(min(DURATION, t_cam + 0.06))
                    vy = (cy_prev - cy_next) / 0.12  # +up in world coords
                    pitch_z = clamp(vy / 540.0, -0.36, 0.38) * fly_u

                    # Expressive two-segment wingbeat snapped crisply on stop-motion twos!
                    if t_step < 1.62:
                        flap_a1 = lerp(0.45, 0.08, unfold)
                        flap_a2 = lerp(-0.20, 0.06, unfold)
                    elif t_step < 1.84:
                        # Crisp anticipation wing-raise before takeoff!
                        au = smoothstep(1.62, 1.84, t_step)
                        flap_a1 = lerp(0.08, 0.86, au)
                        flap_a2 = lerp(0.06, -0.28, au)
                    else:
                        # Energetic joyful flapping slowing slightly into serene lantern glide
                        freq = lerp(8.8, 6.2, smoothstep(2.0, 9.0, t_step))
                        ph_w = (t_step - 1.84) * freq + 1.15
                        # Brief graceful glide during wave-skim trough
                        glide = 1.0 - 0.42 * math.exp(-((t_step - 6.42) / 0.45) ** 2)
                        flap_a1 = (0.72 * math.cos(ph_w) + 0.06) * glide
                        flap_a2 = (0.40 * math.cos(ph_w - 0.78)) * glide

                    crane_scale = (
                        lerp(160.0, 102.0, ease_in_out_cubic(clamp((t_cam - 1.82) / 1.10)))
                        + 9.0 * math.exp(-((t_cam - 6.42) / 0.65) ** 2)
                        - 8.0 * smoothstep(7.8, 9.6, t_cam)
                    )
                    # Gentle upward wingbeat bob
                    cy -= 7.0 * math.sin(flap_a1) * fly_u

                    c_tris = build_crane_mesh(unfold, flap_a1, flap_a2)
                    rm = rot_z(pitch_z) @ rot_y(yaw_y) @ rot_x(tilt_x)
                    draw_3d_triangles(
                        hd, c_tris, cx, cy, crane_scale, rm, key_dir,
                        persp=9.5, warm_bounce=0.88 * twilight, twilight=twilight,
                        crease_width=2,
                    )
                    # Crisp sparkle on beak crease (frames 36..41)
                    if 36 <= f <= 41:
                        su = 1.0 - abs(f - 38.5) / 2.8
                        if su > 0:
                            sx_b, sy_b = cx + 178.0, cy - 10.0
                            sr_b = 14.0 * su
                            hd.polygon([
                                (sx_b, sy_b - sr_b), (sx_b + sr_b * 0.28, sy_b - sr_b * 0.28),
                                (sx_b + sr_b, sy_b), (sx_b + sr_b * 0.28, sy_b + sr_b * 0.28),
                                (sx_b, sy_b + sr_b), (sx_b - sr_b * 0.28, sy_b + sr_b * 0.28),
                                (sx_b - sr_b, sy_b), (sx_b - sr_b * 0.28, sy_b - sr_b * 0.28),
                            ], fill=rgba_t((255, 244, 178), 245 * su))

                    # Altitude-responsive drop shadow (close on desk -> drops deep as crane flies!)
                    alt = smoothstep(1.75, 2.55, t_cam)
                    stamp_layer(
                        canvas, hero_img,
                        dx=int(lerp(12, 24, alt)),
                        dy=int(lerp(15, 34, alt)),
                        blur=lerp(6.5, 13.5, alt),
                        sh_alpha=lerp(0.42, 0.28, alt) * lerp(1.0, 0.55, twilight),
                        umbra_dx=int(lerp(3, 4, alt)),
                        umbra_dy=int(lerp(4, 6, alt)),
                        umbra_alpha=lerp(0.22, 0.0, alt),
                        grain=grain, grain_amp=0.036, gx=int(cx * 0.1), gy=int(cy * 0.1),
                        bevel=0.92,
                    )

                # ---------------------------------------------------------------
                # Act 4 Foreground Framing Lanterns + Closing Embossed Title Mark
                # ---------------------------------------------------------------
                if desk_y_off > 1.0 and twilight > 0.05:
                    fl_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    fld = ImageDraw.Draw(fl_img, "RGBA")
                    has_fg = False
                    for grp, lx, ly, lsc, tilt, flick, la in active_lanterns:
                        if grp == 2:
                            has_fg = True
                            add_radial_glow(canvas, lx, ly, 210.0 * lsc,
                                            (255, 232, 138), (248, 136, 46),
                                            strength=0.52 * la * (0.88 + 0.16 * flick))
                            draw_lantern(fld, lx, ly, lsc, tilt, flick, la)
                    if has_fg:
                        stamp_layer(canvas, fl_img, dx=10, dy=13, blur=9.0, sh_alpha=0.28,
                                    umbra_dx=2, umbra_dy=3, umbra_alpha=0.14,
                                    grain=grain, grain_amp=0.034, gx=63, gy=11, bevel=0.70)

                if t >= 8.55:
                    end_a = smoothstep(8.55, 9.10, t) * (1.0 - smoothstep(9.65, 9.98, t))
                    if end_a > 0.01:
                        t_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                        td = ImageDraw.Draw(t_img, "RGBA")
                        ea = int(240 * end_a)
                        draw_tracked_text(td, W * 0.5 + 2, 650 + 2, "FOLD  &  FLIGHT",
                                          font_end, (12, 16, 34, int(ea * 0.72)), tracking=8.0)
                        draw_tracked_text(td, W * 0.5, 650, "FOLD  &  FLIGHT",
                                          font_end, (255, 240, 206, ea), tracking=8.0)
                        # Delicate tiny golden origami diamond divider above closing mark
                        dy_m = 620.0
                        td.line([(W * 0.5 - 64, dy_m), (W * 0.5 - 12, dy_m)],
                                fill=(246, 198, 108, int(ea * 0.65)), width=1)
                        td.line([(W * 0.5 + 12, dy_m), (W * 0.5 + 64, dy_m)],
                                fill=(246, 198, 108, int(ea * 0.65)), width=1)
                        td.polygon([(W * 0.5, dy_m - 6), (W * 0.5 + 6, dy_m),
                                    (W * 0.5, dy_m + 6), (W * 0.5 - 6, dy_m)],
                                   fill=(252, 212, 118, ea))
                        ta = np.asarray(t_img, dtype=np.float32)
                        la = ta[:, :, 3:4] / 255.0
                        canvas = canvas * (1.0 - la) + ta[:, :, :3] * la

                # ---------------------------------------------------------------
                # Final Studio Softbox Lamp, Subtle Living Grain Boil & Vignette
                # ---------------------------------------------------------------
                lamp_w = 0.085 * (1.0 - 0.72 * twilight)
                lamp_mul = 1.0 + softbox * lamp_w
                canvas *= (vignette * lamp_mul)[:, :, None]

                # Very subtle living stop-motion paper boil (shifts every 4 frames)
                boil_i = f // 4
                bx_o = (boil_i * 53) % 256
                by_o = (boil_i * 37) % 256
                boil_g = grain[by_o:by_o + H, bx_o:bx_o + W]
                canvas += boil_g[:, :, None] * 2.2

                # Crisp opening 4-frame fade-in & warm 7-frame twilight finale fade-out
                if f < 4:
                    canvas *= (f + 1) / 4.0
                elif f >= N_FRAMES - 7:
                    canvas *= clamp((N_FRAMES - 1 - f) / 6.0)

                frame_u8 = np.ascontiguousarray(np.clip(canvas, 0.0, 255.0), dtype=np.uint8)
                proc.stdin.write(frame_u8.tobytes())
        except BrokenPipeError:
            pass
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            err_msg = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"ffmpeg exited with code {ret}:\n{err_msg}")

    print(f"Rendered {out_path} ({W}x{H}, {FPS} fps, {N_FRAMES} frames, {DURATION:.1f}s)")


if __name__ == "__main__":
    main()
