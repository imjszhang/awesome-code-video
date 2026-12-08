#!/usr/bin/env python3
"""AETHER-9 // 15-second pure-code 3D-projected Rocket Launch film (1280x720, 30fps)."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
VW, VH = 640, 360
FPS = 30
DURATION = 15.0
N_FRAMES = 450
SR = 44100
BAR_H = 36
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"
OUT_PATH = Path(__file__).resolve().parent / "output.mp4"
_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(x: float) -> float:
    t = clamp(x, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def norm3(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def rgb_i(c) -> tuple:
    return (
        int(clamp(c[0], 0.0, 255.0)),
        int(clamp(c[1], 0.0, 255.0)),
        int(clamp(c[2], 0.0, 255.0)),
    )


def rgba_i(c, a: float) -> tuple:
    return (
        int(clamp(c[0], 0.0, 255.0)),
        int(clamp(c[1], 0.0, 255.0)),
        int(clamp(c[2], 0.0, 255.0)),
        int(clamp(a, 0.0, 255.0)),
    )


def load_font(candidates: list, size: int):
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


DISPLAY_FONTS = [
    "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
    "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

MONO_FONTS = [
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    "/System/Library/Fonts/Monaco.ttf",
]


def upsample2x(a: np.ndarray) -> np.ndarray:
    """Fast exact 2x bilinear upsample preserving HDR float32 precision."""
    h, w = a.shape[:2]
    ax = np.empty((h, w * 2) + a.shape[2:], dtype=np.float32)
    ax[:, 0::2] = a
    ax[:, 1:-1:2] = 0.5 * (a[:, :-1] + a[:, 1:])
    ax[:, -1] = a[:, -1]
    out = np.empty((h * 2, w * 2) + a.shape[2:], dtype=np.float32)
    out[0::2] = ax
    out[1:-1:2] = 0.5 * (ax[:-1] + ax[1:])
    out[-1] = ax[-1]
    return out


# ---------------------------------------------------------------------------
# Procedural Texture & Sprite Bank (Clouds, Steam, Glow, Vignette, Grain)
# ---------------------------------------------------------------------------

def _value_noise_2d(rng: np.random.Generator, size: int, grid: int) -> np.ndarray:
    g = rng.random((grid + 1, grid + 1), dtype=np.float32)
    u = np.linspace(0.0, grid - 1e-4, size, dtype=np.float32)
    i = u.astype(np.int32)
    f = u - i
    f = f * f * (3.0 - 2.0 * f)
    v00 = g[i[:, None], i[None, :]]
    v10 = g[i[:, None], i[None, :] + 1]
    v01 = g[i[:, None] + 1, i[None, :]]
    v11 = g[i[:, None] + 1, i[None, :] + 1]
    top = v00 * (1.0 - f[None, :]) + v10 * f[None, :]
    bot = v01 * (1.0 - f[None, :]) + v11 * f[None, :]
    return top * (1.0 - f[:, None]) + bot * f[:, None]


def build_puff_sprites(n_sprites: int = 6, size: int = 64) -> list:
    """Multi-lobe FBM cauliflower cloud/steam sprites storing (alpha, nx, ny, core)."""
    rng = np.random.default_rng(4207)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx_g = (xx / (size - 1)) * 2.0 - 1.0
    ny_g = (yy / (size - 1)) * 2.0 - 1.0
    r_edge = np.sqrt(nx_g * nx_g + ny_g * ny_g)
    edge_fade = np.clip(1.0 - np.clip((r_edge - 0.56) / 0.42, 0.0, 1.0), 0.0, 1.0)
    edge_fade = edge_fade * edge_fade * (3.0 - 2.0 * edge_fade)

    sprites = []
    for _ in range(n_sprites):
        hfield = np.zeros((size, size), dtype=np.float32)
        for k in range(6):
            ang = k * (math.tau / 6.0) + float(rng.uniform(-0.35, 0.35))
            rad = float(rng.uniform(0.05, 0.34)) if k > 0 else 0.0
            cx = rad * math.cos(ang)
            cy = rad * math.sin(ang) * 0.88
            sr = float(rng.uniform(0.38, 0.58)) if k > 0 else 0.62
            d2 = ((nx_g - cx) ** 2 + (ny_g - cy) ** 2) / (sr * sr)
            lobe = np.clip(1.0 - d2, 0.0, 1.0) ** 1.35
            hfield = np.maximum(hfield, lobe)
        fbm = (
            0.52 * _value_noise_2d(rng, size, 4)
            + 0.31 * _value_noise_2d(rng, size, 8)
            + 0.17 * _value_noise_2d(rng, size, 16)
        )
        density = np.clip((hfield * 0.86 + (fbm - 0.36) * 0.55) * edge_fade, 0.0, 1.0)
        alpha = np.clip(density * 1.45, 0.0, 1.0) ** 1.05
        alpha *= edge_fade
        height = density * 0.75 + hfield * 0.25 + fbm * 0.18
        gy, gx = np.gradient(height)
        snx = -gx * 9.5 + nx_g * 0.42
        sny = -gy * 9.5 + ny_g * 0.42
        snl = np.sqrt(snx * snx + sny * sny + 1.0)
        sprites.append((
            np.ascontiguousarray(alpha, dtype=np.float32),
            np.ascontiguousarray(snx / snl, dtype=np.float32),
            np.ascontiguousarray(sny / snl, dtype=np.float32),
            np.ascontiguousarray(np.clip(hfield * 0.8 + fbm * 0.25, 0.0, 1.0), dtype=np.float32),
        ))
    return sprites


def build_glow_sprite(size: int = 64) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    u = (xx / (size - 1)) * 2.0 - 1.0
    v = (yy / (size - 1)) * 2.0 - 1.0
    r2 = u * u + v * v
    edge = np.clip(1.0 - np.sqrt(r2), 0.0, 1.0)
    g = np.exp(-3.9 * r2) * (edge * edge * (3.0 - 2.0 * edge) + 0.15 * np.clip(1.0 - r2, 0.0, 1.0))
    g = np.where(r2 >= 1.0, 0.0, g)
    return np.ascontiguousarray(g / max(float(g.max()), 1e-6), dtype=np.float32)


def stamp_puff(
    vol_rgb: np.ndarray,
    vol_a: np.ndarray,
    sprite: tuple,
    sx: float,
    sy: float,
    rx: float,
    ry: float,
    col_dark: np.ndarray,
    col_lit: np.ndarray,
    sun2d: tuple,
    alpha_scale: float,
    flip_x: bool = False,
    flip_y: bool = False,
    fire_col: np.ndarray = None,
    fire_dir: tuple = (0.0, 1.0),
    fire_amt: float = 0.0,
) -> None:
    vh, vw = vol_a.shape
    if rx < 1.2 or ry < 1.2 or alpha_scale <= 0.004:
        return
    max_r = vw * 0.95
    if rx > max_r:
        fade = clamp(1.0 - (rx - max_r) / (vw * 0.65), 0.0, 1.0)
        alpha_scale *= fade
        if alpha_scale <= 0.004:
            return
        sc = max_r / rx
        rx *= sc
        ry *= sc
    px0 = int(sx - rx)
    py0 = int(sy - ry)
    px1 = int(sx + rx)
    py1 = int(sy + ry)
    pw = px1 - px0
    ph = py1 - py0
    if pw < 2 or ph < 2:
        return
    cx0 = max(0, px0)
    cy0 = max(0, py0)
    cx1 = min(vw, px1)
    cy1 = min(vh, py1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    sp_a, sp_nx, sp_ny, sp_core = sprite
    sl = sp_a.shape[0]
    ix = np.clip(
        ((np.arange(cx0, cx1, dtype=np.float32) - px0) * ((sl - 1) / float(pw - 1))).astype(np.int32),
        0,
        sl - 1,
    )
    iy = np.clip(
        ((np.arange(cy0, cy1, dtype=np.float32) - py0) * ((sl - 1) / float(ph - 1))).astype(np.int32),
        0,
        sl - 1,
    )
    if flip_x:
        ix = (sl - 1) - ix
    if flip_y:
        iy = (sl - 1) - iy
    a = sp_a[iy[:, None], ix[None, :]] * float(alpha_scale)
    nx = sp_nx[iy[:, None], ix[None, :]] * (-1.0 if flip_x else 1.0)
    ny = sp_ny[iy[:, None], ix[None, :]] * (-1.0 if flip_y else 1.0)
    core = sp_core[iy[:, None], ix[None, :]]
    lit = np.clip(0.45 + 0.44 * (nx * sun2d[0] + ny * sun2d[1]) + 0.22 * core, 0.0, 1.0)
    c = col_dark[None, None, :] * (1.0 - lit[:, :, None]) + col_lit[None, None, :] * lit[:, :, None]
    if fire_amt > 0.005 and fire_col is not None:
        fd = np.clip(0.38 + 0.62 * (nx * fire_dir[0] + ny * fire_dir[1]) + 0.25 * (1.0 - core), 0.0, 1.45)
        c = c + (float(fire_amt) * fd)[:, :, None] * fire_col[None, None, :]
    inv_a = 1.0 - a
    vol_rgb[cy0:cy1, cx0:cx1] = c * a[:, :, None] + vol_rgb[cy0:cy1, cx0:cx1] * inv_a[:, :, None]
    vol_a[cy0:cy1, cx0:cx1] = a + vol_a[cy0:cy1, cx0:cx1] * inv_a


def stamp_glow(
    glow_buf: np.ndarray,
    glow_spr: np.ndarray,
    sx: float,
    sy: float,
    rx: float,
    ry: float,
    col_rgb: np.ndarray,
) -> None:
    vh, vw = glow_buf.shape[:2]
    if rx < 0.8 or ry < 0.8:
        return
    px0 = int(sx - rx)
    py0 = int(sy - ry)
    px1 = int(sx + rx)
    py1 = int(sy + ry)
    pw = px1 - px0
    ph = py1 - py0
    if pw < 2 or ph < 2:
        return
    cx0 = max(0, px0)
    cy0 = max(0, py0)
    cx1 = min(vw, px1)
    cy1 = min(vh, py1)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    sl = glow_spr.shape[0]
    ix = np.clip(
        ((np.arange(cx0, cx1, dtype=np.float32) - px0) * ((sl - 1) / float(pw - 1))).astype(np.int32),
        0,
        sl - 1,
    )
    iy = np.clip(
        ((np.arange(cy0, cy1, dtype=np.float32) - py0) * ((sl - 1) / float(ph - 1))).astype(np.int32),
        0,
        sl - 1,
    )
    g = glow_spr[iy[:, None], ix[None, :]]
    glow_buf[cy0:cy1, cx0:cx1] += g[:, :, None] * col_rgb[None, None, :]


# ---------------------------------------------------------------------------
# 3D Camera & Geometry Primitives
# ---------------------------------------------------------------------------

class Camera:
    def __init__(self, pos, target, fov_deg: float = 45.0, roll_deg: float = 0.0):
        self.pos = np.asarray(pos, dtype=np.float64)
        self.target = np.asarray(target, dtype=np.float64)
        self.fov_deg = float(fov_deg)
        fwd = norm3(self.target - self.pos)
        up_hint = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        if abs(float(np.dot(fwd, up_hint))) > 0.992:
            up_hint = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        right = norm3(np.cross(fwd, up_hint))
        up = np.cross(right, fwd)
        if abs(roll_deg) > 1e-4:
            rr = math.radians(roll_deg)
            cr, sr = math.cos(rr), math.sin(rr)
            right, up = right * cr + up * sr, -right * sr + up * cr
        self.right = right
        self.up = up
        self.fwd = fwd
        self.basis_T = np.stack([right, up, fwd], axis=1)
        self.focal = (H * 0.5) / math.tan(math.radians(self.fov_deg * 0.5))

    def world_to_cam(self, pts: np.ndarray) -> np.ndarray:
        return (pts - self.pos) @ self.basis_T

    def project_point(self, p: np.ndarray, near: float = 0.45):
        d = p - self.pos
        zc = float(np.dot(d, self.fwd))
        if zc < near:
            return None
        xc = float(np.dot(d, self.right))
        yc = float(np.dot(d, self.up))
        inv = self.focal / zc
        return (W * 0.5 + xc * inv, H * 0.5 - yc * inv, zc)

    def radius_px(self, r_world: float, zc: float) -> float:
        return r_world * (self.focal / max(zc, 0.45))


def clip_poly_near(pts: list, near: float = 0.45) -> list:
    out = []
    n = len(pts)
    for i in range(n):
        p1 = pts[i - 1]
        p2 = pts[i]
        in1 = p1[2] >= near
        in2 = p2[2] >= near
        if in1 and in2:
            out.append(p2)
        elif in1 and not in2:
            t = (near - p1[2]) / (p2[2] - p1[2])
            out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), near))
        elif (not in1) and in2:
            t = (near - p1[2]) / (p2[2] - p1[2])
            out.append((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), near))
            out.append(p2)
    return out


def clip_seg_near(p1: tuple, p2: tuple, near: float = 0.45):
    in1 = p1[2] >= near
    in2 = p2[2] >= near
    if in1 and in2:
        return p1, p2
    if not in1 and not in2:
        return None
    t = (near - p1[2]) / (p2[2] - p1[2])
    pm = (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), near)
    return (p1, pm) if in1 else (pm, p2)


def make_rocket_frame(pos: np.ndarray, pitch_deg: float, roll_rad: float = 0.0) -> tuple:
    pr = math.radians(pitch_deg)
    rz = np.array([math.sin(pr), 0.0, math.cos(pr)], dtype=np.float64)
    rx0 = np.array([math.cos(pr), 0.0, -math.sin(pr)], dtype=np.float64)
    ry0 = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    cr, sr = math.cos(roll_rad), math.sin(roll_rad)
    rx = rx0 * cr + ry0 * sr
    ry = -rx0 * sr + ry0 * cr
    return (np.asarray(pos, dtype=np.float64), rx, ry, rz)


def frame_pt(frame: tuple, lx: float, ly: float, lz: float) -> np.ndarray:
    pos, rx, ry, rz = frame
    return pos + lx * rx + ly * ry + lz * rz


def emit_poly_cam(prims: list, cam: Camera, cpts: list, fill: tuple, outline=None, bias: float = 0.0) -> None:
    clipped = clip_poly_near(cpts, 0.5)
    if len(clipped) < 3:
        return
    f = cam.focal
    hw, hh = W * 0.5, H * 0.5
    spts = []
    z_sum = 0.0
    min_x, max_x, min_y, max_y = 1e9, -1e9, 1e9, -1e9
    for x, y, z in clipped:
        inv = f / z
        sx = hw + x * inv
        sy = hh - y * inv
        spts.append((sx, sy))
        z_sum += z
        if sx < min_x:
            min_x = sx
        if sx > max_x:
            max_x = sx
        if sy < min_y:
            min_y = sy
        if sy > max_y:
            max_y = sy
    if max_x < -40 or min_x > W + 40 or max_y < -40 or min_y > H + 40:
        return
    prims.append((z_sum / len(clipped) + bias, 0, spts, fill, outline))


def emit_line_world(
    prims: list, cam: Camera, p0: np.ndarray, p1: np.ndarray, col: tuple, width_w: float, min_px: float = 1.0, bias: float = 0.0
) -> None:
    d0 = p0 - cam.pos
    d1 = p1 - cam.pos
    c0 = (float(np.dot(d0, cam.right)), float(np.dot(d0, cam.up)), float(np.dot(d0, cam.fwd)))
    c1 = (float(np.dot(d1, cam.right)), float(np.dot(d1, cam.up)), float(np.dot(d1, cam.fwd)))
    seg = clip_seg_near(c0, c1, 0.5)
    if seg is None:
        return
    a, b = seg
    f = cam.focal
    hw, hh = W * 0.5, H * 0.5
    s0 = (hw + a[0] * f / a[2], hh - a[1] * f / a[2])
    s1 = (hw + b[0] * f / b[2], hh - b[1] * f / b[2])
    if max(s0[0], s1[0]) < -40 or min(s0[0], s1[0]) > W + 40 or max(s0[1], s1[1]) < -40 or min(s0[1], s1[1]) > H + 40:
        return
    zm = 0.5 * (a[2] + b[2])
    w_px = max(min_px, min(14.0, width_w * f / zm))
    prims.append((zm + bias, 1, (s0, s1), col, int(round(w_px))))


def shade_faces(
    mid_w: np.ndarray,
    nw: np.ndarray,
    base_rgb: np.ndarray,
    cam: Camera,
    light: dict,
    spec_pow: float = 28.0,
    spec_str: float = 0.35,
    rim_str: float = 0.22,
    emissive: np.ndarray = None,
) -> tuple:
    vd = cam.pos[None, :] - mid_w
    vl = np.sqrt(np.maximum(np.sum(vd * vd, axis=1), 1e-8))
    vd_n = vd / vl[:, None]
    ndv = np.sum(nw * vd_n, axis=1)

    sun_dir = light["sun_dir"]
    sun_col = light["sun_col"]
    ndl = np.maximum(0.0, nw @ sun_dir)
    hv = sun_dir[None, :] + vd_n
    hl = np.sqrt(np.maximum(np.sum(hv * hv, axis=1), 1e-8))
    hv_n = hv / hl[:, None]
    spec = (np.maximum(0.0, np.sum(nw * hv_n, axis=1)) ** spec_pow) * spec_str

    rim = ((1.0 - np.clip(np.abs(ndv), 0.0, 1.0)) ** 2.6) * rim_str * np.clip(nw @ sun_dir + 0.45, 0.15, 1.0)
    hemi = np.clip(0.5 + 0.5 * nw[:, 2], 0.0, 1.0)
    amb = light["amb_bot"][None, :] * (1.0 - hemi[:, None]) + light["amb_top"][None, :] * hemi[:, None]

    col = (
        base_rgb * (amb + ndl[:, None] * sun_col[None, :])
        + spec[:, None] * (sun_col * 255.0)[None, :]
        + rim[:, None] * light["rim_col"][None, :]
    )
    p_pwr = light["plume_pwr"]
    if p_pwr > 0.005:
        lv = light["plume_pos"][None, :] - mid_w
        d2 = np.sum(lv * lv, axis=1) + light["plume_soft"]
        lv_n = lv / np.sqrt(d2)[:, None]
        ndp = np.clip(np.sum(nw * lv_n, axis=1) * 0.85 + 0.20, 0.0, 1.0)
        att = np.clip(p_pwr * ndp * (light["plume_range"] / d2), 0.0, 2.2)
        col = col + att[:, None] * light["plume_col"][None, :]
    if emissive is not None:
        col = col + emissive[None, :]
    return col, ndv


def add_revolved_band(
    prims: list,
    cam: Camera,
    frame: tuple,
    light: dict,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    n_seg: int,
    base_rgb: np.ndarray,
    spec_pow: float = 28.0,
    spec_str: float = 0.34,
    rim_str: float = 0.22,
    flip_n: float = 1.0,
    offset_xy: tuple = (0.0, 0.0),
    emissive: np.ndarray = None,
    alpha: int = 255,
    outline_dark: float = 0.0,
    bias: float = 0.0,
) -> None:
    dz = z1 - z0
    dr = r1 - r0
    seg_l = math.hypot(dz, dr)
    if seg_l < 1e-6:
        return
    pos, rx, ry, rz = frame
    ox, oy = offset_xy
    th = np.linspace(0.0, math.tau, n_seg + 1, dtype=np.float64)
    ct, st = np.cos(th), np.sin(th)
    p0 = pos[None, :] + (ox + r0 * ct)[:, None] * rx + (oy + r0 * st)[:, None] * ry + z0 * rz
    p1 = pos[None, :] + (ox + r1 * ct)[:, None] * rx + (oy + r1 * st)[:, None] * ry + z1 * rz
    c0 = cam.world_to_cam(p0)
    c1 = cam.world_to_cam(p1)

    thm = 0.5 * (th[:-1] + th[1:])
    cm, sm = np.cos(thm), np.sin(thm)
    inv_l = flip_n / seg_l
    nw = (dz * cm * inv_l)[:, None] * rx + (dz * sm * inv_l)[:, None] * ry + (-dr * inv_l) * rz
    rm = 0.5 * (r0 + r1)
    zm = 0.5 * (z0 + z1)
    mid_w = pos[None, :] + (ox + rm * cm)[:, None] * rx + (oy + rm * sm)[:, None] * ry + zm * rz

    b_arr = base_rgb if base_rgb.ndim == 2 else np.broadcast_to(base_rgb[None, :], (n_seg, 3))
    cols, ndv = shade_faces(mid_w, nw, b_arr, cam, light, spec_pow, spec_str, rim_str, emissive)
    for i in range(n_seg):
        if ndv[i] < -0.07:
            continue
        quad = [
            (float(c0[i, 0]), float(c0[i, 1]), float(c0[i, 2])),
            (float(c0[i + 1, 0]), float(c0[i + 1, 1]), float(c0[i + 1, 2])),
            (float(c1[i + 1, 0]), float(c1[i + 1, 1]), float(c1[i + 1, 2])),
            (float(c1[i, 0]), float(c1[i, 1]), float(c1[i, 2])),
        ]
        fill = rgb_i(cols[i]) if alpha >= 255 else rgba_i(cols[i], alpha)
        ol = rgb_i(cols[i] * outline_dark) if outline_dark > 0.0 else fill
        emit_poly_cam(prims, cam, quad, fill, ol, bias=bias)


def add_box(
    prims: list,
    cam: Camera,
    center: np.ndarray,
    ex: np.ndarray,
    ey: np.ndarray,
    ez: np.ndarray,
    hx: float,
    hy: float,
    hz: float,
    base_rgb: np.ndarray,
    light: dict,
    spec_pow: float = 16.0,
    spec_str: float = 0.16,
    bias: float = 0.0,
) -> None:
    vx, vy, vz = ex * hx, ey * hy, ez * hz
    corners = np.array([
        center - vx - vy - vz,
        center + vx - vy - vz,
        center + vx + vy - vz,
        center - vx + vy - vz,
        center - vx - vy + vz,
        center + vx - vy + vz,
        center + vx + vy + vz,
        center - vx + vy + vz,
    ], dtype=np.float64)
    cc = cam.world_to_cam(corners)
    faces = (
        ((0, 1, 5, 4), -ey),
        ((1, 2, 6, 5), ex),
        ((2, 3, 7, 6), ey),
        ((3, 0, 4, 7), -ex),
        ((4, 5, 6, 7), ez),
        ((3, 2, 1, 0), -ez),
    )
    mids = np.array([corners[list(idx)].mean(axis=0) for idx, _ in faces], dtype=np.float64)
    nws = np.array([n for _, n in faces], dtype=np.float64)
    cols, ndv = shade_faces(mids, nws, np.broadcast_to(base_rgb[None, :], (6, 3)), cam, light, spec_pow, spec_str, 0.08)
    for k, (idx, _) in enumerate(faces):
        if ndv[k] < -0.05:
            continue
        quad = [(float(cc[j, 0]), float(cc[j, 1]), float(cc[j, 2])) for j in idx]
        fc = rgb_i(cols[k])
        emit_poly_cam(prims, cam, quad, fc, rgb_i(cols[k] * 0.78), bias=bias)


# ---------------------------------------------------------------------------
# Rocket, Launch Pad, Tower, Gantry Clamps & Supersonic Vapor Cone
# ---------------------------------------------------------------------------

def render_stage1(
    prims: list,
    cam: Camera,
    frame: tuple,
    light: dict,
    soot: float = 0.08,
    bell_glow: float = 0.0,
    grid_deploy: float = 0.0,
    open_interstage: bool = False,
) -> None:
    n_seg = 22
    white = np.array([232.0, 237.0, 244.0], dtype=np.float64)
    dark = np.array([34.0, 40.0, 50.0], dtype=np.float64)
    carbon = np.array([28.0, 33.0, 42.0], dtype=np.float64)
    crimson = np.array([202.0, 50.0, 40.0], dtype=np.float64)
    steel = np.array([92.0, 98.0, 110.0], dtype=np.float64)
    soot_col = np.array([76.0, 68.0, 64.0], dtype=np.float64)

    th = np.linspace(0.0, math.tau, n_seg, endpoint=False)
    soot_var = 0.72 + 0.28 * np.sin(3.0 * th + 0.6) * np.cos(2.0 * th - 0.3)

    def tank_cols(z_mid: float, is_roll: bool = False, is_stripe: bool = False, is_badge: bool = False) -> np.ndarray:
        cols = np.repeat(white[None, :], n_seg, axis=0)
        if is_roll:
            for i in range(n_seg):
                if (i // 5) % 2 == 0:
                    cols[i] = dark
        elif is_stripe:
            cols[:] = crimson
        elif is_badge:
            for i in range(n_seg):
                ang = (th[i] + math.pi) % math.tau
                if 0.75 < ang < 1.18 or 2.02 < ang < 2.28:
                    cols[i] = dark
        s_h = clamp(1.0 - (z_mid - 3.0) / 19.0, 0.0, 1.0) ** 1.25
        s_f = np.clip(soot * s_h * soot_var, 0.0, 0.72)
        return cols * (1.0 - s_f[:, None]) + soot_col[None, :] * s_f[:, None]

    # 5 clustered engine bells (1 center + 4 outer ring)
    bell_offsets = [(0.0, 0.0)]
    for k in range(4):
        a = k * (math.pi * 0.5) + math.pi * 0.25
        bell_offsets.append((1.22 * math.cos(a), 1.22 * math.sin(a)))
    em_in = np.array([255.0, 185.0, 95.0]) * (bell_glow * 1.45) if bell_glow > 0.01 else None
    em_out = np.array([190.0, 62.0, 18.0]) * (bell_glow * 0.38) if bell_glow > 0.01 else None
    for ox, oy in bell_offsets:
        add_revolved_band(prims, cam, frame, light, -2.25, -0.95, 0.64, 0.44, 10, steel * 0.62, 42, 0.55, 0.30, offset_xy=(ox, oy), emissive=em_out)
        add_revolved_band(prims, cam, frame, light, -0.95, 0.15, 0.44, 0.28, 10, steel * 0.48, 36, 0.45, 0.22, offset_xy=(ox, oy))
        if bell_glow > 0.03:
            add_revolved_band(prims, cam, frame, light, -2.24, -1.05, 0.60, 0.38, 8, np.array([255.0, 215.0, 150.0]), 8, 0.0, 0.0, flip_n=-1.0, offset_xy=(ox, oy), emissive=em_in)

    # Aft heatshield / thrust skirt
    add_revolved_band(prims, cam, frame, light, -0.1, 0.1, 2.02, 2.22, n_seg, dark * 0.8, 18, 0.25, 0.18)
    add_revolved_band(prims, cam, frame, light, 0.1, 3.2, 2.22, 2.15, n_seg, dark * 1.05, 32, 0.42, 0.24)

    # Main Stage 1 cryogenic fuselage segments
    bands = [
        (3.2, 4.9, True, False, False),
        (4.9, 11.4, False, False, False),
        (11.4, 12.6, False, True, False),
        (12.6, 13.2, False, False, False),
        (13.2, 16.5, False, False, False),
        (16.5, 22.8, False, False, True),
        (22.8, 28.9, False, False, False),
        (28.9, 30.8, True, False, False),
    ]
    for z0, z1, is_r, is_s, is_b in bands:
        tc = tank_cols(0.5 * (z0 + z1), is_r, is_s, is_b)
        add_revolved_band(prims, cam, frame, light, z0, z1, 2.15, 2.15, n_seg, tc, 34, 0.38, 0.24)

    # Interstage carbon-black collar (hollow if separated)
    add_revolved_band(prims, cam, frame, light, 30.8, 35.6, 2.16, 2.16, n_seg, carbon, 24, 0.28, 0.28)
    if open_interstage:
        add_revolved_band(prims, cam, frame, light, 31.2, 35.6, 2.04, 2.04, 18, carbon * 0.42, 12, 0.08, 0.08, flip_n=-1.0)
        add_revolved_band(prims, cam, frame, light, 35.56, 35.64, 2.04, 2.16, 18, steel * 0.85, 24, 0.35, 0.22)

    # 4 sleek stowed carbon landing legs / aero strakes
    pos, rx, ry, rz = frame
    for k in range(4):
        ang = k * (math.pi * 0.5) + math.pi * 0.25
        rad_dir = math.cos(ang) * rx + math.sin(ang) * ry
        tan_dir = -math.sin(ang) * rx + math.cos(ang) * ry
        c_leg = pos + rad_dir * 2.26 + rz * 4.9
        add_box(prims, cam, c_leg, rad_dir, tan_dir, rz, 0.19, 0.48, 4.45, dark * 0.92, light, 28, 0.34)
        # Tapered tip fairing
        c_tip = pos + rad_dir * 2.18 + rz * 9.8
        add_box(prims, cam, c_tip, rad_dir, tan_dir, rz, 0.11, 0.32, 0.65, dark * 1.12, light, 28, 0.30)

    # Vertical LOX feed/avionics raceway spine
    c_rw = pos - ry * 2.22 + rz * 17.5
    add_box(prims, cam, c_rw, rx, ry, rz, 0.16, 0.14, 13.8, np.array([196.0, 203.0, 214.0]), light, 26, 0.30)

    # 4 Titanium waffle grid fins (pivot open upon stage separation!)
    ang_dep = math.radians(grid_deploy * 86.0)
    for k in range(4):
        ang = k * (math.pi * 0.5) + math.pi * 0.25
        rad_dir = math.cos(ang) * rx + math.sin(ang) * ry
        tan_dir = -math.sin(ang) * rx + math.cos(ang) * ry
        fin_len_dir = -math.cos(ang_dep) * rz + math.sin(ang_dep) * rad_dir
        fin_n_dir = math.sin(ang_dep) * rz + math.cos(ang_dep) * rad_dir
        hinge = pos + rad_dir * 2.20 + rz * 33.9
        c_fin = hinge + fin_len_dir * 1.25
        add_box(prims, cam, c_fin, fin_n_dir, tan_dir, fin_len_dir, 0.11, 0.64, 1.15, steel * 0.68, light, 36, 0.44)


def render_stage2(
    prims: list,
    cam: Camera,
    frame: tuple,
    light: dict,
    show_vac_bell: bool = False,
    vac_heat: float = 0.0,
) -> None:
    """Stage 2 + tangent ogive payload fairing. Local z=0 is Stage 2 aft dome (joined z=35.6)."""
    n_seg = 22
    white = np.array([238.0, 242.0, 248.0], dtype=np.float64)
    navy = np.array([28.0, 42.0, 68.0], dtype=np.float64)
    crimson = np.array([210.0, 54.0, 42.0], dtype=np.float64)
    gold = np.array([218.0, 174.0, 82.0], dtype=np.float64)
    niobium = np.array([104.0, 110.0, 124.0], dtype=np.float64)

    if show_vac_bell:
        # Large parabolic niobium vacuum nozzle bell (exposed cleanly after sep!)
        bell_prof = [(-3.85, 1.56), (-2.85, 1.38), (-1.75, 1.06), (-0.75, 0.66), (0.15, 0.42)]
        for i in range(len(bell_prof) - 1):
            z0, r0 = bell_prof[i]
            z1, r1 = bell_prof[i + 1]
            # Thermal radiative glow strongest toward mid-lower extension
            hf = vac_heat * (1.0 - 0.18 * i)
            em_o = np.array([255.0, 82.0, 22.0]) * (hf * 0.95) if hf > 0.01 else None
            add_revolved_band(prims, cam, frame, light, z0, z1, r0, r1, 18, niobium * 0.72, 48, 0.65, 0.34, emissive=em_o)
            if hf > 0.02:
                em_i = np.array([255.0, 195.0, 125.0]) * (hf * 1.45)
                add_revolved_band(prims, cam, frame, light, z0, z1, r0 * 0.94, r1 * 0.94, 14, np.array([255.0, 210.0, 150.0]), 10, 0.0, 0.0, flip_n=-1.0, emissive=em_i)
        # Exposed white aft equipment ring
        add_revolved_band(prims, cam, frame, light, -0.05, 0.15, 1.65, 2.15, n_seg, np.array([75.0, 82.0, 94.0]), 24, 0.30, 0.20)

    # Stage 2 propellant tank
    add_revolved_band(prims, cam, frame, light, 0.0, 6.8, 2.15, 2.15, n_seg, white, 38, 0.42, 0.26)
    add_revolved_band(prims, cam, frame, light, 6.8, 7.5, 2.15, 2.15, n_seg, gold, 44, 0.55, 0.25)
    add_revolved_band(prims, cam, frame, light, 7.5, 8.4, 2.15, 2.15, n_seg, navy, 30, 0.34, 0.22)

    # Payload fairing boat-tail widening + barrel + smooth tangent ogive
    add_revolved_band(prims, cam, frame, light, 8.4, 10.1, 2.15, 2.50, n_seg, white, 40, 0.44, 0.28)
    add_revolved_band(prims, cam, frame, light, 10.1, 10.65, 2.50, 2.50, n_seg, crimson, 32, 0.34, 0.22)
    add_revolved_band(prims, cam, frame, light, 10.65, 13.6, 2.50, 2.50, n_seg, white, 42, 0.46, 0.28)

    ogive_steps = 6
    z_start, z_end = 13.6, 19.6
    for k in range(ogive_steps):
        u0 = k / float(ogive_steps)
        u1 = (k + 1) / float(ogive_steps)
        r0 = 2.50 * (1.0 - u0 ** 1.72) ** 0.78
        r1 = max(0.06, 2.50 * (1.0 - u1 ** 1.72) ** 0.78)
        col = np.array([182.0, 190.0, 204.0]) if k == ogive_steps - 1 else white
        add_revolved_band(
            prims, cam, frame, light, lerp(z_start, z_end, u0), lerp(z_start, z_end, u1), r0, r1, n_seg, col, 46, 0.52, 0.30
        )


def render_pad_and_tower(
    prims: list,
    cam: Camera,
    light: dict,
    t: float,
    glow_buf: np.ndarray,
    glow_spr: np.ndarray,
    detail: bool = True,
) -> None:
    ex = np.array([1.0, 0.0, 0.0])
    ey = np.array([0.0, 1.0, 0.0])
    ez = np.array([0.0, 0.0, 1.0])
    concrete = np.array([112.0, 114.0, 118.0])
    concrete_dk = np.array([62.0, 65.0, 70.0])
    steel = np.array([76.0, 88.0, 104.0])
    crimson = np.array([196.0, 58.0, 44.0])
    amber = np.array([224.0, 152.0, 42.0])

    # Concrete apron & elevated flame-trench launch mount table
    add_box(prims, cam, np.array([0.0, 0.0, -7.2]), ex, ey, ez, 48.0, 34.0, 0.5, concrete_dk * 0.85, light, 8, 0.06)
    # Left & right launch mount piers framing dual horizontal flame trench chutes
    add_box(prims, cam, np.array([0.0, -8.2, -3.5]), ex, ey, ez, 15.5, 3.2, 3.5, concrete, light, 10, 0.08)
    add_box(prims, cam, np.array([0.0, 8.2, -3.5]), ex, ey, ez, 15.5, 3.2, 3.5, concrete, light, 10, 0.08)
    add_box(prims, cam, np.array([-10.5, 0.0, -0.9]), ex, ey, ez, 5.2, 5.4, 0.9, concrete * 0.92, light, 10, 0.08)
    add_box(prims, cam, np.array([10.5, 0.0, -0.9]), ex, ey, ez, 5.2, 5.4, 0.9, concrete * 0.92, light, 10, 0.08)
    # Glowing dark trench mouth interior & sloped deflector wing walls
    trench_em = np.array([255.0, 145.0, 48.0]) * clamp(light["plume_pwr"] * 0.95, 0.0, 1.3)
    add_box(prims, cam, np.array([0.0, 0.0, -5.8]), ex, ey, ez, 17.0, 4.6, 0.45, concrete_dk * 0.45 + trench_em, light, 6, 0.02)
    add_box(prims, cam, np.array([-23.5, -7.2, -4.8]), ex, ey, ez, 9.5, 1.4, 2.2, concrete * 0.84, light, 8, 0.05)
    add_box(prims, cam, np.array([23.5, -7.2, -4.8]), ex, ey, ez, 9.5, 1.4, 2.2, concrete * 0.84, light, 8, 0.05)
    # Heavy steel launch mount ring right under engine skirt
    pad_frame = (np.array([0.0, 0.0, -1.6]), ex, ey, ez)
    add_revolved_band(prims, cam, pad_frame, light, 0.0, 1.45, 4.8, 4.4, 16, steel * 0.72, 20, 0.25, 0.14)

    # 4 Articulated Hydraulic Hold-Down Clamps (snap open at t=1.15..1.68s with recoil!)
    if detail:
        u_c = clamp((t - 1.15) / 0.52, 0.0, 1.0)
        recoil = 0.08 * math.sin(u_c * math.pi * 3.0) * math.exp(-3.5 * u_c) if u_c > 0.0 else 0.0
        clamp_ang = math.radians(66.0 * (1.0 - (1.0 - u_c) ** 3) + 66.0 * recoil)
        for k in range(4):
            a = k * (math.pi * 0.5) + 0.35
            rd = np.array([math.cos(a), math.sin(a), 0.0])
            td = np.array([-math.sin(a), math.cos(a), 0.0])
            pivot = rd * 3.85 + np.array([0.0, 0.0, -0.35])
            arm_up = math.cos(clamp_ang) * ez + math.sin(clamp_ang) * rd
            arm_in = -math.sin(clamp_ang) * ez + math.cos(clamp_ang) * rd
            add_box(prims, cam, pivot + arm_up * 1.45 - arm_in * 0.45, arm_in, td, arm_up, 0.34, 0.42, 1.55, amber, light, 26, 0.34)
            add_box(prims, cam, pivot + arm_up * 2.85 - arm_in * 1.05, arm_in, td, arm_up, 0.58, 0.36, 0.34, crimson, light, 22, 0.26)
            # Hydraulic piston rod
            p_base = rd * 5.05 + np.array([0.0, 0.0, -1.0])
            p_head = pivot + arm_up * 1.65 - arm_in * 0.15
            emit_line_world(prims, cam, p_base, p_head, (205, 212, 222), 0.16, 1.5)

    # Strongback Launch Integration Tower at x = -11.8, y = 0.0, z = -6.8 .. 59.2
    tx, ty, hw = -11.8, 0.0, 2.75
    n_bays = 11
    z_bot, z_top = -6.8, 59.2
    zs = np.linspace(z_bot, z_top, n_bays + 1)
    # Central elevator core column
    add_box(prims, cam, np.array([tx - 0.55, ty + 0.1, 0.5 * (z_bot + z_top)]), ex, ey, ez, 1.05, 1.05, 0.5 * (z_top - z_bot) - 0.8, steel * 0.58, light, 16, 0.16)

    def beam_col(zm: float, tint=None) -> tuple:
        base = steel if tint is None else tint
        d2 = (tx - light["plume_pos"][0]) ** 2 + (zm - light["plume_pos"][2]) ** 2 + 45.0
        glow = clamp(light["plume_pwr"] * (light["plume_range"] * 0.75 / d2), 0.0, 1.5)
        c = base * (0.58 + 0.45 * clamp(light["sun_dir"][2] + 0.45, 0.2, 1.0)) + light["plume_col"] * glow * 0.85
        return rgb_i(c)

    corners_xy = [(tx - hw, ty - hw), (tx + hw, ty - hw), (tx + hw, ty + hw), (tx - hw, ty + hw)]
    for b in range(n_bays):
        za, zb = float(zs[b]), float(zs[b + 1])
        zm = 0.5 * (za + zb)
        bc = beam_col(zm)
        bc_br = beam_col(zm, steel * 0.82)
        for ci in range(4):
            x0, y0 = corners_xy[ci]
            x1, y1 = corners_xy[(ci + 1) % 4]
            p00 = np.array([x0, y0, za])
            p01 = np.array([x0, y0, zb])
            p10 = np.array([x1, y1, za])
            p11 = np.array([x1, y1, zb])
            emit_line_world(prims, cam, p00, p01, bc, 0.34, 1.4)
            emit_line_world(prims, cam, p01, p11, bc, 0.24, 1.1)
            if detail or (b % 2 == 0):
                emit_line_world(prims, cam, p00, p11, bc_br, 0.14, 1.0)
                emit_line_world(prims, cam, p10, p01, bc_br, 0.14, 1.0)

    # Top crimson hammerhead service crane & blinking aviation beacon
    add_box(prims, cam, np.array([tx + 1.8, ty, z_top + 1.1]), ex, ey, ez, 4.9, 1.1, 0.9, crimson, light, 20, 0.22)
    emit_line_world(prims, cam, np.array([tx, ty, z_top + 1.9]), np.array([tx, ty, z_top + 7.2]), (195, 202, 212), 0.18, 1.2)
    blink = 0.5 + 0.5 * math.sin(t * 7.2)
    if blink > 0.35:
        bp = cam.project_point(np.array([tx, ty, z_top + 7.3]))
        if bp is not None:
            stamp_glow(glow_buf, glow_spr, bp[0] * 0.5, bp[1] * 0.5, 7.0 * blink, 7.0 * blink, np.array([255.0, 48.0, 34.0], dtype=np.float32) * (1.8 * blink))

    # 3 Articulated Gantry Swing Umbilical Arms (staggered retraction at t=1.22, 1.38, 1.54s)
    arm_specs = [(12.2, 1.54, 1.0), (22.0, 1.38, 0.95), (32.8, 1.22, 0.9)]
    for az, t_rel, w_sc in arm_specs:
        ua = clamp((t - t_rel) / 0.95, 0.0, 1.0)
        sw = smoothstep(ua) + (0.045 * math.sin(ua * math.pi * 2.5) * math.exp(-3.0 * ua) if ua > 0.0 else 0.0)
        yaw = math.radians(60.0 * sw)
        arm_dir = np.array([math.cos(yaw), math.sin(yaw), 0.0])
        arm_side = np.array([-math.sin(yaw), math.cos(yaw), 0.0])
        hinge = np.array([tx + hw, ty, az])
        arm_len = 6.95
        tip = hinge + arm_dir * arm_len
        c_arm = beam_col(az, crimson * 1.08)
        emit_line_world(prims, cam, hinge + ez * 0.55, tip + ez * 0.42, c_arm, 0.26 * w_sc, 1.4)
        emit_line_world(prims, cam, hinge - ez * 0.55, tip - ez * 0.42, c_arm, 0.26 * w_sc, 1.4)
        for s in range(4):
            f0, f1 = s / 4.0, (s + 1) / 4.0
            emit_line_world(prims, cam, hinge + arm_dir * (arm_len * f0) - ez * 0.5, hinge + arm_dir * (arm_len * f1) + ez * 0.45, c_arm, 0.13, 1.0)
        add_box(prims, cam, tip, arm_dir, arm_side, ez, 0.42, 0.58 * w_sc, 0.62 * w_sc, np.array([218.0, 224.0, 232.0]), light, 24, 0.28)
        # Drooping cryo umbilical hose catenary
        if detail:
            prev = hinge - ez * 0.7
            for hs in range(1, 6):
                hf = hs / 5.0
                sag = -1.65 * math.sin(hf * math.pi)
                cur = hinge + arm_dir * (arm_len * hf * 0.96) + ez * (-0.55 + sag) - arm_side * 0.35
                emit_line_world(prims, cam, prev, cur, (212, 220, 230), 0.11, 1.0)
                prev = cur

    # 4 Perimeter Lightning Protection Masts + catenary wires
    masts = [(-38.0, -24.0), (38.0, -24.0), (-38.0, 24.0), (38.0, 24.0)]
    mast_h = 70.0
    m_col = rgb_i(steel * 0.92)
    for mx, my in masts:
        emit_line_world(prims, cam, np.array([mx, my, -7.0]), np.array([mx, my, mast_h]), m_col, 0.52, 1.2)
        if blink > 0.4:
            mp = cam.project_point(np.array([mx, my, mast_h + 0.5]))
            if mp is not None:
                stamp_glow(glow_buf, glow_spr, mp[0] * 0.5, mp[1] * 0.5, 4.2 * blink, 4.2 * blink, np.array([255.0, 62.0, 42.0], dtype=np.float32) * (1.2 * blink))
    for i0, i1 in ((0, 1), (2, 3), (0, 2), (1, 3)):
        p_a = np.array([masts[i0][0], masts[i0][1], mast_h - 1.5])
        p_b = np.array([masts[i1][0], masts[i1][1], mast_h - 1.5])
        prev = p_a
        for ks in range(1, 5):
            kf = ks / 4.0
            cur = p_a * (1.0 - kf) + p_b * kf - ez * (4.2 * math.sin(kf * math.pi))
            emit_line_world(prims, cam, prev, cur, (132, 146, 166), 0.06, 1.0)
            prev = cur

    # Distant LOX spherical storage tank (right silhouette)
    lox_frame = (np.array([34.0, 17.0, 2.2]), ex, ey, ez)
    for rk in range(5):
        a0 = -0.5 * math.pi + rk * (math.pi / 5.0)
        a1 = -0.5 * math.pi + (rk + 1) * (math.pi / 5.0)
        add_revolved_band(prims, cam, lox_frame, light, 5.2 * math.sin(a0), 5.2 * math.sin(a1), max(0.2, 5.2 * math.cos(a0)), max(0.2, 5.2 * math.cos(a1)), 12, np.array([218.0, 224.0, 232.0]), 22, 0.24, 0.16)
    for lk in range(4):
        la = lk * 0.5 * math.pi + 0.4
        emit_line_world(prims, cam, np.array([34.0 + 4.1 * math.cos(la), 17.0 + 4.1 * math.sin(la), 0.5]), np.array([34.0 + 4.8 * math.cos(la), 17.0 + 4.8 * math.sin(la), -7.0]), m_col, 0.42, 1.2)


def render_vapor_cone(
    prims: list,
    cam: Camera,
    frame: tuple,
    light: dict,
    mach: float,
    intensity: float,
    t: float,
) -> None:
    """True 3D multi-shell ribbed Prandtl-Glauert supersonic condensation cone."""
    if intensity <= 0.015:
        return
    pos, rx, ry, rz = frame
    # Physical Mach half-angle narrows as Mach rises
    spread = clamp(1.08 / max(mach, 0.88), 0.58, 1.18)
    cones = [
        # (z_apex, length, r_apex, r_base, n_seg, n_rings, op_scale)
        (45.2, 11.8, 2.48, 2.48 + 9.8 * spread, 28, 5, 1.00),
        (44.8, 9.2, 2.52, 2.52 + 6.9 * spread, 24, 3, 0.52),
        (31.8, 7.6, 2.18, 2.18 + 6.1 * spread, 24, 4, 0.68),
    ]
    sun_dir = light["sun_dir"]
    for z_ap, c_len, r_ap, r_ba, n_seg, n_rings, op_sc in cones:
        th = np.linspace(0.0, math.tau, n_seg + 1, dtype=np.float64)
        ct, st = np.cos(th), np.sin(th)
        flute = 1.0 + 0.14 * np.sin(5.0 * th + t * 14.0) + 0.09 * np.cos(9.0 * th - t * 21.0) + 0.05 * np.sin(13.0 * th + t * 29.0)
        for ri in range(n_rings):
            u0 = ri / float(n_rings)
            u1 = (ri + 1) / float(n_rings)
            # Trailing edge ruffled by turbulent supersonic flow
            len0 = c_len * (u0 * (1.0 + 0.24 * (u0 ** 1.6) * (flute - 1.0)))
            len1 = c_len * (u1 * (1.0 + 0.24 * (u1 ** 1.6) * (flute - 1.0)))
            rr0 = r_ap + (r_ba - r_ap) * (u0 ** 0.84) * (1.0 + 0.07 * u0 * (flute - 1.0))
            rr1 = r_ap + (r_ba - r_ap) * (u1 ** 0.84) * (1.0 + 0.07 * u1 * (flute - 1.0))
            p0 = pos[None, :] + (rr0 * ct)[:, None] * rx + (rr0 * st)[:, None] * ry + (z_ap - len0)[:, None] * rz
            p1 = pos[None, :] + (rr1 * ct)[:, None] * rx + (rr1 * st)[:, None] * ry + (z_ap - len1)[:, None] * rz
            c0 = cam.world_to_cam(p0)
            c1 = cam.world_to_cam(p1)

            um = 0.5 * (u0 + u1)
            # Fade sharply at leading lip and softly down trailing ribbons
            axial_op = (smoothstep(um / 0.18) if um < 0.18 else 1.0) * ((1.0 - um) ** 1.15)
            slope_r = (r_ba - r_ap) / max(c_len, 0.1)
            inv_n = 1.0 / math.hypot(1.0, slope_r)
            for i in range(n_seg):
                thm = 0.5 * (th[i] + th[i + 1])
                nw = (math.cos(thm) * rx + math.sin(thm) * ry + slope_r * rz) * inv_n
                pm = 0.25 * (p0[i] + p0[i + 1] + p1[i] + p1[i + 1])
                vd = norm3(cam.pos - pm)
                ndv = abs(float(np.dot(nw, vd)))
                # Hollow shell physics: grazing edges appear denser and brighter!
                fresnel = 0.42 + 0.88 * ((1.0 - ndv) ** 1.45)
                ndl = clamp(float(np.dot(nw, sun_dir)) * 0.55 + 0.55, 0.25, 1.0)
                rib = 0.82 + 0.18 * math.sin(7.0 * thm + t * 18.0 - um * 4.5)
                alpha = clamp(255.0 * intensity * op_sc * axial_op * fresnel * rib * 0.62, 0.0, 222.0)
                if alpha < 3.0:
                    continue
                # Subtle cyan-peach Prandtl-Glauert iridescent shimmer on shock front
                iri = (1.0 - um) * (1.0 - ndv) * 26.0
                base = np.array([
                    lerp(158.0, 254.0, ndl) + iri * 0.45 * math.sin(thm * 2.0),
                    lerp(192.0, 255.0, ndl) + iri * 0.25,
                    lerp(236.0, 255.0, ndl) + iri * 0.65 * math.cos(thm * 2.0),
                ])
                quad = [
                    (float(c0[i, 0]), float(c0[i, 1]), float(c0[i, 2])),
                    (float(c0[i + 1, 0]), float(c0[i + 1, 1]), float(c0[i + 1, 2])),
                    (float(c1[i + 1, 0]), float(c1[i + 1, 1]), float(c1[i + 1, 2])),
                    (float(c1[i, 0]), float(c1[i, 1]), float(c1[i, 2])),
                ]
                emit_poly_cam(prims, cam, quad, rgba_i(base, alpha), None)


def render_mach_ring(prims: list, cam: Camera, frame: tuple, progress: float) -> None:
    """Expanding translucent circular shock ripple right at Mach 1.0 punch-through."""
    if progress <= 0.0 or progress >= 1.0:
        return
    pos, rx, ry, rz = frame
    r_in = 3.2 + 28.0 * (progress ** 0.72)
    r_out = r_in + 1.8 * (1.0 - progress * 0.5)
    z_ring = 44.5 - 26.0 * progress
    alpha = 148.0 * ((1.0 - progress) ** 1.65)
    n_seg = 32
    th = np.linspace(0.0, math.tau, n_seg + 1)
    ct, st = np.cos(th), np.sin(th)
    p0 = pos[None, :] + (r_in * ct)[:, None] * rx + (r_in * st)[:, None] * ry + z_ring * rz
    p1 = pos[None, :] + (r_out * ct)[:, None] * rx + (r_out * st)[:, None] * ry + z_ring * rz
    c0, c1 = cam.world_to_cam(p0), cam.world_to_cam(p1)
    fill = rgba_i((220.0, 242.0, 255.0), alpha)
    for i in range(n_seg):
        quad = [
            (float(c0[i, 0]), float(c0[i, 1]), float(c0[i, 2])),
            (float(c0[i + 1, 0]), float(c0[i + 1, 1]), float(c0[i + 1, 2])),
            (float(c1[i + 1, 0]), float(c1[i + 1, 1]), float(c1[i + 1, 2])),
            (float(c1[i, 0]), float(c1[i, 1]), float(c1[i, 2])),
        ]
        emit_poly_cam(prims, cam, quad, fill, None)


# ---------------------------------------------------------------------------
# Plasma Exhaust Plumes, Shock Diamonds & Anamorphic Lens Flare
# ---------------------------------------------------------------------------

def render_plume(
    glow_buf: np.ndarray,
    glow_spr: np.ndarray,
    prims: list,
    cam: Camera,
    nozzle_pos: np.ndarray,
    axis: np.ndarray,
    power: float,
    t: float,
    atm: float = 1.0,
    pad_z: float = -6.0,
    clamp_pad: bool = False,
    vac_mode: bool = False,
    green_flash: float = 0.0,
    flare_str: float = 1.0,
) -> None:
    if power <= 0.005 and green_flash <= 0.005:
        return
    flicker = 1.0 + 0.08 * math.sin(t * 73.0) + 0.06 * math.cos(t * 119.0 + 0.7)
    pwr = power * flicker

    # TEA-TEB emerald-green pyrophoric igniter flash
    if green_flash > 0.01:
        for k in range(6):
            s = k * 1.4
            wp = nozzle_pos - axis * s
            pr = cam.project_point(wp)
            if pr is not None:
                rp = cam.radius_px(1.9 + s * 0.35, pr[2]) * 0.5
                col = np.array([75.0, 290.0, 115.0], dtype=np.float32) * (green_flash * (1.0 - k / 6.5))
                stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 1.4, rp * 1.4, col)

    if power <= 0.005:
        return

    if vac_mode:
        # Ethereal under-expanded high-altitude / vacuum "jellyfish" expansion plume
        n_steps = 20
        plume_len = 46.0 * (0.55 + 0.45 * pwr)
        for i in range(n_steps):
            u = i / float(n_steps - 1)
            s = 0.4 + u * plume_len
            wp = nozzle_pos - axis * s
            pr = cam.project_point(wp)
            if pr is None:
                continue
            r_outer = (1.6 + 18.5 * (u ** 1.18)) * (0.75 + 0.25 * pwr)
            rp = cam.radius_px(r_outer, pr[2]) * 0.5
            fade = ((1.0 - u) ** 1.65) * pwr
            # Outer violet-magenta ionized halo
            c_out = np.array([150.0, 92.0, 255.0], dtype=np.float32) * (fade * 0.46)
            stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 1.25, rp * 1.12, c_out)
            # Mid apricot-rose sheath
            c_mid = np.array([255.0, 155.0, 110.0], dtype=np.float32) * (fade * (1.0 - u * 0.4) * 0.65)
            stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 0.68, rp * 0.65, c_mid)
            # Hot luminous throat core
            if u < 0.35:
                cf = ((1.0 - u / 0.35) ** 1.4) * pwr
                c_core = np.array([340.0, 315.0, 275.0], dtype=np.float32) * cf
                stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 0.42, rp * 0.42, c_core)
        return

    # Dense atmosphere incandescent plasma torch + Mach shock diamonds
    plume_len = (26.0 + 30.0 * (1.0 - atm)) * (0.45 + 0.55 * power)
    n_steps = 24
    perp1 = norm3(np.cross(axis, np.array([0.0, 1.0, 0.0])))
    for i in range(n_steps):
        u = i / float(n_steps - 1)
        s = 0.25 + u * plume_len
        wp = nozzle_pos - axis * s
        if clamp_pad and wp[2] < pad_z:
            # Deflect blazing plasma horizontally left and right out flame trench!
            extra = (pad_z - wp[2]) * 1.55
            for side in (-1.0, 1.0):
                tp = np.array([wp[0] + side * extra, wp[1] + 0.6 * math.sin(t * 42 + i), pad_z + 0.9 + 0.08 * extra])
                pr = cam.project_point(tp)
                if pr is None:
                    continue
                rw = 3.2 + 0.19 * extra
                rp = cam.radius_px(rw, pr[2]) * 0.5
                fade = ((1.0 - u) ** 0.95) * pwr * 0.85
                stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 1.45, rp * 0.95, np.array([295.0, 138.0, 34.0], dtype=np.float32) * fade)
                if extra < 14.0:
                    stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 0.65, rp * 0.5, np.array([320.0, 265.0, 155.0], dtype=np.float32) * fade)
            continue

        jitter = (0.35 + 1.25 * u) * math.sin(t * 68.0 - i * 1.7)
        wp = wp + perp1 * (jitter * 0.35)
        pr = cam.project_point(wp)
        if pr is None:
            continue
        rw = (2.1 + 3.6 * (u ** 0.72) * (1.0 + 0.65 * (1.0 - atm))) * (0.72 + 0.28 * pwr)
        rp = cam.radius_px(rw, pr[2]) * 0.5
        fade = ((1.0 - u) ** 1.12) * pwr
        # Wide warm atmospheric scatter bloom
        c_halo = np.array([245.0, 108.0, 28.0], dtype=np.float32) * (fade * 0.42)
        if atm < 0.6:
            c_halo += np.array([80.0, 28.0, 140.0], dtype=np.float32) * (fade * (0.6 - atm) * 0.7)
        stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 2.1, rp * 1.9, c_halo)
        # Fiery golden-amber inner flame
        stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 1.05, rp * 1.05, np.array([310.0, 182.0, 58.0], dtype=np.float32) * (fade * 0.85))
        # Blinding white-hot hyper-core
        if u < 0.68:
            cf = ((1.0 - u / 0.68) ** 1.25) * pwr
            stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp * 0.52, rp * 0.52, np.array([370.0, 355.0, 305.0], dtype=np.float32) * cf)

    # Crisp standing Mach shock diamonds along exhaust axis
    for dk in range(7):
        sd = 2.6 + dk * (3.2 + 0.8 * (1.0 - atm)) + 0.18 * math.sin(t * 54.0 + dk)
        if sd > plume_len * 0.88:
            break
        dp = nozzle_pos - axis * sd
        if clamp_pad and dp[2] < pad_z + 1.0:
            break
        pr = cam.project_point(dp)
        if pr is None:
            continue
        df = ((1.0 - dk / 7.2) ** 1.15) * pwr
        dr = cam.radius_px(1.25 * (1.0 - dk * 0.08), pr[2]) * 0.5
        stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, dr * 1.35, dr * 1.1, np.array([420.0, 395.0, 340.0], dtype=np.float32) * df)
        # Sharp crisp diamond polygon highlight
        p_t = cam.project_point(dp + axis * 1.15)
        p_b = cam.project_point(dp - axis * 1.15)
        p_l = cam.project_point(dp - perp1 * (0.95 * (1.0 - dk * 0.07)))
        p_r = cam.project_point(dp + perp1 * (0.95 * (1.0 - dk * 0.07)))
        if p_t and p_b and p_l and p_r:
            prims.append((pr[2] - 0.5, 0, [(p_t[0], p_t[1]), (p_r[0], p_r[1]), (p_b[0], p_b[1]), (p_l[0], p_l[1])], rgba_i((255, 250, 232), 205.0 * clamp(df, 0.0, 1.0)), None))

    # Cinema horizontal anamorphic lens flare streak across incandescent nozzle throat
    if flare_str > 0.05:
        np_p = cam.project_point(nozzle_pos - axis * 1.8)
        if np_p is not None and -80 < np_p[0] < W + 80 and -40 < np_p[1] < H + 40:
            fx, fy = np_p[0] * 0.5, np_p[1] * 0.5
            fl = pwr * flare_str
            stamp_glow(glow_buf, glow_spr, fx, fy, 185.0 * (0.6 + 0.4 * fl), 6.5, np.array([210.0, 148.0, 92.0], dtype=np.float32) * (0.58 * fl))
            stamp_glow(glow_buf, glow_spr, fx, fy, 260.0 * (0.6 + 0.4 * fl), 2.8, np.array([155.0, 200.0, 255.0], dtype=np.float32) * (0.32 * fl))
            stamp_glow(glow_buf, glow_spr, fx, fy, 46.0, 38.0, np.array([255.0, 200.0, 128.0], dtype=np.float32) * (0.62 * fl))


# ---------------------------------------------------------------------------
# Procedural Backgrounds: 3D Dawn Sky / Ocean, Azure Climb, Curved Earth
# ---------------------------------------------------------------------------

class SkyCache:
    def __init__(self):
        yy, xx = np.mgrid[0:VH, 0:VW].astype(np.float32)
        self.nx = (xx - VW * 0.5) / (VH * 0.5)  # normalized by half-height
        self.ny = (VH * 0.5 - yy) / (VH * 0.5)
        self.xx = xx
        self.yy = yy
        # 3D starfield directions & magnitudes
        rng = np.random.default_rng(1969)
        phi = rng.uniform(0.0, math.tau, 340)
        cz = rng.uniform(-0.25, 1.0, 340)
        sz = np.sqrt(np.maximum(0.0, 1.0 - cz * cz))
        self.star_dirs = np.stack([sz * np.cos(phi), sz * np.sin(phi), cz], axis=1).astype(np.float64)
        self.star_mag = (rng.random(340) ** 2.6).astype(np.float32)
        tints = np.array([
            [205, 224, 255],
            [244, 248, 255],
            [255, 240, 214],
            [255, 216, 178],
        ], dtype=np.float32)
        self.star_col = tints[rng.integers(0, 4, 340)]
        self.star_phase = rng.uniform(0.0, math.tau, 340).astype(np.float32)

        # Vignette (full-res HxW)
        vy, vx = np.mgrid[0:H, 0:W].astype(np.float32)
        vxn = (vx - W * 0.5) / (W * 0.58)
        vyn = (vy - H * 0.5) / (H * 0.58)
        self.vignette = np.clip(1.0 - 0.28 * (vxn * vxn + vyn * vyn) ** 1.45, 0.62, 1.0).astype(np.float32)
        # Precomputed subtle tileable 35mm film grain (kills 8-bit sky banding!)
        self.grain = rng.normal(0.0, 2.1, (H, W)).astype(np.float32)


def render_sky_3d(
    sc: SkyCache,
    cam: Camera,
    sun_dir: np.ndarray,
    alt_mix: float,
    t: float,
    plume_pwr: float = 0.0,
    plume_az_x: float = 0.0,
) -> np.ndarray:
    """True 3D ray-marched dawn-to-cobalt sky, cirrus wisps & glittering ocean horizon."""
    tan_h = np.float32(math.tan(math.radians(cam.fov_deg * 0.5)))
    ux = sc.nx * tan_h
    uy = sc.ny * tan_h
    rx = cam.fwd[0] + ux * cam.right[0] + uy * cam.up[0]
    ry = cam.fwd[1] + ux * cam.right[1] + uy * cam.up[1]
    rz = cam.fwd[2] + ux * cam.right[2] + uy * cam.up[2]
    inv_l = 1.0 / np.sqrt(rx * rx + ry * ry + rz * rz + 1e-8)
    rx *= inv_l
    ry *= inv_l
    rz *= inv_l

    elev = np.clip(rz, 0.0, 1.0)
    csun = np.clip(rx * sun_dir[0] + ry * sun_dir[1] + rz * sun_dir[2], 0.0, 1.0)

    # Blend between golden-dawn coastal palette (alt_mix=0) and high-altitude azure/cobalt (alt_mix=1)
    e1 = elev ** 0.46
    e2 = elev ** 1.15
    dawn_hor = np.array([252.0, 174.0, 108.0], dtype=np.float32)
    dawn_mid = np.array([58.0, 118.0, 178.0], dtype=np.float32)
    dawn_zen = np.array([10.0, 26.0, 68.0], dtype=np.float32)

    hi_hor = np.array([106.0, 174.0, 240.0], dtype=np.float32)
    hi_mid = np.array([22.0, 74.0, 166.0], dtype=np.float32)
    hi_zen = np.array([5.0, 15.0, 52.0], dtype=np.float32)

    am = np.float32(clamp(alt_mix, 0.0, 1.0))
    c_hor = dawn_hor * (1.0 - am) + hi_hor * am
    c_mid = dawn_mid * (1.0 - am) + hi_mid * am
    c_zen = dawn_zen * (1.0 - am) + hi_zen * am

    sky = c_hor[None, None, :] * (1.0 - e1[:, :, None]) + c_mid[None, None, :] * e1[:, :, None]
    sky = sky * (1.0 - e2[:, :, None]) + c_zen[None, None, :] * e2[:, :, None]

    # Solar Mie scattering glow & crisp dawn sun corona
    dawn_warm = np.array([255.0, 176.0, 96.0], dtype=np.float32) * (1.0 - 0.55 * am) + np.array([255.0, 242.0, 224.0], dtype=np.float32) * (0.55 * am)
    hor_boost = (1.0 - elev) ** 2.2
    sky += (csun ** 4.0 * (0.52 * hor_boost + 0.14) * (1.0 - 0.45 * am))[:, :, None] * dawn_warm[None, None, :]
    sky += (csun ** 26.0 * 0.72)[:, :, None] * np.array([255.0, 226.0, 172.0], dtype=np.float32)[None, None, :]
    sky += (csun ** 420.0 * 1.9)[:, :, None] * np.array([255.0, 250.0, 236.0], dtype=np.float32)[None, None, :]

    # Delicate high-altitude cirrus cloud wisps
    denom = elev + np.float32(0.11)
    cx = rx / denom * np.float32(1.4) + np.float32(t * 0.015)
    cy = ry / denom * np.float32(0.8)
    wisp = (
        np.sin(cx * 2.1 + np.sin(cy * 1.7) * 1.4)
        * np.cos(cy * 3.2 - cx * 0.9)
        + 0.45 * np.sin(cx * 5.2 + cy * 3.8 + 1.1)
    )
    wisp = np.clip((wisp - 0.32) * 0.65, 0.0, 1.0) * np.clip(elev * 6.5, 0.0, 1.0) * ((1.0 - elev) ** 1.4) * (1.0 - am * 0.72)
    c_wisp = (np.array([255.0, 212.0, 172.0], dtype=np.float32) * (0.55 + 0.45 * csun[:, :, None]))
    sky = sky * (1.0 - wisp[:, :, None] * 0.48) + c_wisp * (wisp[:, :, None] * 0.48)

    # Ground & shimmering Atlantic dawn ocean below horizon (rz < 0)
    if alt_mix < 0.75:
        dep = np.clip(-rz, 0.0, 1.0)
        ocean_mask = np.clip((0.068 - dep) / 0.022, 0.0, 1.0)
        # Ocean color + golden sunrise wave glitter path
        oc = np.array([18.0, 44.0, 74.0], dtype=np.float32)[None, None, :] * (1.0 - np.clip(dep * 8.0, 0.0, 0.65)[:, :, None])
        oc += (np.exp(-dep * 28.0) * 0.55)[:, :, None] * dawn_hor[None, None, :]
        sun_az = np.clip(rx * sun_dir[0] + ry * sun_dir[1], 0.0, 1.0)
        wave = 0.5 + 0.5 * np.sin(rx * 145.0 / (dep + 0.018) + np.cos(dep * 260.0 - t * 3.4) * 2.5)
        glint = (sun_az ** 22.0) * (wave ** 3.0) * np.exp(-dep * 14.0) * 1.65
        oc += glint[:, :, None] * np.array([255.0, 212.0, 132.0], dtype=np.float32)[None, None, :]

        # Coastal scrub & dark wet concrete apron
        gnd = np.array([24.0, 30.0, 34.0], dtype=np.float32)[None, None, :] + (np.exp(-dep * 16.0) * 28.0)[:, :, None]
        if plume_pwr > 0.02:
            pg = np.exp(-((rx - plume_az_x) * 3.2) ** 2) * np.exp(-((dep - 0.08) * 7.5) ** 2) * plume_pwr * 0.85
            gnd = gnd + pg[:, :, None] * np.array([255.0, 132.0, 42.0], dtype=np.float32)[None, None, :]
            oc = oc + (pg * 0.55)[:, :, None] * np.array([255.0, 140.0, 48.0], dtype=np.float32)[None, None, :]

        below = gnd * (1.0 - ocean_mask[:, :, None]) + oc * ocean_mask[:, :, None]
        is_gnd = np.clip((-rz + 0.004) / 0.012, 0.0, 1.0) * (1.0 - clamp(alt_mix / 0.75, 0.0, 1.0))
        sky = sky * (1.0 - is_gnd[:, :, None]) + below * is_gnd[:, :, None]
        # Soft atmospheric dawn horizon mist
        mist = np.exp(-(rz / 0.022) ** 2) * 0.36 * (1.0 - am)
        sky = sky * (1.0 - mist[:, :, None]) + (dawn_hor * 0.92 + csun[:, :, None] * 35.0) * mist[:, :, None]

    return np.clip(sky, 0.0, 320.0)


def render_stratosphere_earth(sc: SkyCache, u: float, t: float) -> tuple:
    """Deep blue stratosphere background + luminous curved Earth horizon & orbital clouds."""
    # Huge gentle curved Earth disk arching across lower third (slightly tilted left-high to right-low)
    R_e = np.float32(1180.0)
    cx = np.float32(VW * 0.36 - 22.0 * u)
    cy = np.float32(VH * 0.66 + R_e + 16.0 * u)
    dx = sc.xx - cx
    dy = sc.yy - cy
    dist = np.sqrt(dx * dx + dy * dy)
    h_limb = dist - R_e  # >0 is sky/space, <=0 is Earth surface

    # Deep velvet midnight-indigo stratosphere zenith
    zen = np.clip((VH - sc.yy) / float(VH), 0.0, 1.0)
    bg = (
        np.array([5.0, 15.0, 46.0], dtype=np.float32)[None, None, :] * (1.0 - zen[:, :, None])
        + np.array([1.5, 4.0, 15.0], dtype=np.float32)[None, None, :] * zen[:, :, None]
    )

    # Triple-band Rayleigh atmospheric scattering limb glow
    hp = np.maximum(0.0, h_limb)
    g_tight = np.exp(-hp / np.float32(4.2))
    g_mid = np.exp(-hp / np.float32(17.5))
    g_wide = np.exp(-hp / np.float32(62.0))
    # Subtle warm sunlit brightening toward right-hand arc of horizon
    arc_sun = np.clip(0.55 + 0.55 * (dx / np.float32(VW * 0.65)), 0.25, 1.25)
    bg += (g_wide * 0.62 * arc_sun)[:, :, None] * np.array([18.0, 74.0, 198.0], dtype=np.float32)[None, None, :]
    bg += (g_mid * 0.92 * arc_sun)[:, :, None] * np.array([62.0, 168.0, 255.0], dtype=np.float32)[None, None, :]
    bg += (g_tight * 1.18 * arc_sun)[:, :, None] * np.array([188.0, 236.0, 255.0], dtype=np.float32)[None, None, :]

    # Earth surface below limb: deep sapphire orbital ocean + swirling sunlit white cloud bands
    depth = np.maximum(0.0, -h_limb)
    limb_haze = np.exp(-depth / np.float32(22.0))
    ocean = (
        np.array([10.0, 44.0, 118.0], dtype=np.float32)[None, None, :] * (1.0 - np.clip(depth / 120.0, 0.0, 0.45)[:, :, None])
        + (limb_haze * 0.72)[:, :, None] * np.array([96.0, 186.0, 248.0], dtype=np.float32)[None, None, :]
    )
    # Perspective-foreshortened scrolling cloud swirls
    p_s = np.float32(1.0) / (depth * np.float32(0.022) + np.float32(0.45))
    ux = dx * np.float32(0.011) * (0.7 + 0.3 * p_s) + np.float32(t * 0.14)
    vy = np.log(depth + np.float32(10.0)) * np.float32(2.3) - np.float32(t * 0.04)
    swirl = (
        np.sin(ux * 1.9 + np.cos(vy * 1.4) * 1.6)
        + 0.55 * np.cos(ux * 4.1 - vy * 2.7 + np.sin(ux * 2.2))
        + 0.30 * np.sin(ux * 8.4 + vy * 5.2)
    )
    cld = np.clip((swirl - 0.18) * 0.62, 0.0, 1.0) * (1.0 - limb_haze * 0.42)
    c_col = np.array([232.0, 242.0, 255.0], dtype=np.float32)
    earth = ocean * (1.0 - cld[:, :, None] * 0.82) + (c_col[None, None, :] * np.clip(arc_sun[:, :, None], 0.55, 1.05)) * (cld[:, :, None] * 0.82)
    # Crisp brilliant bright-cyan razor edge right at limb
    earth += (np.exp(-depth / np.float32(2.6)) * 0.85 * arc_sun)[:, :, None] * np.array([175.0, 234.0, 255.0], dtype=np.float32)[None, None, :]

    e_mask = np.clip((np.float32(1.0) - h_limb) * np.float32(0.65), 0.0, 1.0)
    out = bg * (1.0 - e_mask[:, :, None]) + earth * e_mask[:, :, None]
    return np.clip(out, 0.0, 320.0), (float(cx) * 2.0, float(cy) * 2.0, float(R_e) * 2.0)


def draw_stars(
    buf: np.ndarray,
    sc: SkyCache,
    cam: Camera,
    visibility: float,
    t: float,
    earth_circle=None,
) -> None:
    if visibility <= 0.02:
        return
    dc = sc.star_dirs @ cam.basis_T
    mask = dc[:, 2] > 0.15
    if not np.any(mask):
        return
    dc = dc[mask]
    mags = sc.star_mag[mask]
    cols = sc.star_col[mask]
    ph = sc.star_phase[mask]
    inv = cam.focal / dc[:, 2]
    sx = W * 0.5 + dc[:, 0] * inv
    sy = H * 0.5 - dc[:, 1] * inv
    for i in range(len(sx)):
        ix, iy = int(sx[i]), int(sy[i])
        if ix < 2 or ix >= W - 2 or iy < BAR_H + 2 or iy >= H - BAR_H - 2:
            continue
        fade = visibility
        if earth_circle is not None:
            ecx, ecy, er = earth_circle
            hl = math.hypot(ix - ecx, iy - ecy) - er
            if hl < 18.0:
                continue
            fade *= clamp((hl - 18.0) / 85.0, 0.0, 1.0)
        tw = 0.82 + 0.18 * math.sin(t * 4.5 + float(ph[i]))
        b = (0.28 + 0.95 * float(mags[i])) * fade * tw
        c = cols[i] * b
        buf[iy, ix] += c
        if mags[i] > 0.42:
            c2 = c * 0.48
            buf[iy, ix - 1] += c2
            buf[iy, ix + 1] += c2
            buf[iy - 1, ix] += c2
            buf[iy + 1, ix] += c2
        if mags[i] > 0.78:
            c3 = c * 0.24
            buf[iy, ix - 2] += c3
            buf[iy, ix + 2] += c3
            buf[iy - 2, ix] += c3
            buf[iy + 2, ix] += c3


# ---------------------------------------------------------------------------
# Volumetric Steam, Cumulus Clouds, Contrails & Cold-Gas RCS Puffs
# ---------------------------------------------------------------------------

def build_scene_particles() -> dict:
    rng = np.random.default_rng(2026)
    # Shot 1 & 2 trench steam emitters
    n_st = 150
    steam = {
        "side": rng.choice([-1.0, 1.0], n_st),
        "phase": rng.random(n_st),
        "speed": rng.uniform(0.68, 1.38, n_st),
        "y_off": rng.normal(0.0, 4.6, n_st),
        "rise": rng.uniform(0.22, 0.92, n_st),
        "size": rng.uniform(0.72, 1.48, n_st),
        "sp": rng.integers(0, 6, n_st),
        "fx": rng.random(n_st) < 0.5,
        "fy": rng.random(n_st) < 0.5,
    }
    # Shot 4 cumulus canyon cloud bank (cylindrical corridor + punch decks)
    n_cl = 128
    cl_ang = rng.uniform(0.0, math.tau, n_cl)
    cl_rad = np.where(rng.random(n_cl) < 0.22, rng.uniform(5.0, 26.0, n_cl), rng.uniform(22.0, 88.0, n_cl))
    cl_s = rng.uniform(-60.0, 560.0, n_cl)
    clouds = {
        "ang": cl_ang,
        "rad": cl_rad,
        "s": cl_s,
        "size": rng.uniform(11.0, 29.0, n_cl),
        "sp": rng.integers(0, 6, n_cl),
        "fx": rng.random(n_cl) < 0.5,
        "fy": rng.random(n_cl) < 0.5,
    }
    # Glowing exhaust sparks
    n_sk = 72
    sparks = {
        "phase": rng.random(n_sk),
        "side": rng.choice([-1.0, 1.0], n_sk),
        "spd": rng.uniform(28.0, 64.0, n_sk),
        "ang": rng.uniform(0.0, math.tau, n_sk),
        "spr": rng.uniform(0.12, 0.55, n_sk),
    }
    # Aerodynamic supersonic speed streaks (Shot 4)
    n_sr = 44
    streaks = {
        "x": rng.uniform(-55.0, 55.0, n_sr),
        "y": rng.uniform(-42.0, 38.0, n_sr),
        "phase": rng.random(n_sr),
        "len": rng.uniform(8.0, 22.0, n_sr),
    }
    return {"steam": steam, "clouds": clouds, "sparks": sparks, "streaks": streaks}


def composite_vol_queue(
    queue: list,
    split_z: float,
    back_rgb: np.ndarray,
    back_a: np.ndarray,
    front_rgb: np.ndarray,
    front_a: np.ndarray,
    sprites: list,
) -> None:
    queue.sort(key=lambda item: item[0], reverse=True)
    for item in queue:
        zc, sp_i, sx, sy, rx, ry, cd, cl, s2d, al, fx, fy, fc, fd, fa = item
        if zc > split_z:
            stamp_puff(back_rgb, back_a, sprites[sp_i], sx, sy, rx, ry, cd, cl, s2d, al, fx, fy, fc, fd, fa)
        else:
            stamp_puff(front_rgb, front_a, sprites[sp_i], sx, sy, rx, ry, cd, cl, s2d, al, fx, fy, fc, fd, fa)


# ---------------------------------------------------------------------------
# Post-Processing, HUD Telemetry & Cinematic Callouts
# ---------------------------------------------------------------------------

def apply_bloom_and_tonemap(
    rgb: np.ndarray, glow_buf: np.ndarray, sc: SkyCache, fade_mul: float
) -> np.ndarray:
    # Add half-res HDR plasma/flare glow smoothly upsampled
    rgb = rgb + upsample2x(glow_buf)

    # Soft optical bloom on bright highlights (downsampled 4x -> C GaussianBlur -> upsampled)
    small = np.clip((rgb[0::4, 0::4] - 188.0) * 1.15, 0.0, 255.0).astype(np.uint8)
    bl_img = Image.fromarray(small).filter(ImageFilter.GaussianBlur(radius=9))
    bl_hi = np.asarray(bl_img.resize((W, H), _BILINEAR), dtype=np.float32)
    rgb = rgb + bl_hi * np.float32(0.46)

    # Filmic highlight desaturation + C1-continuous shoulder roll-off above 215
    excess = np.maximum(np.float32(0.0), np.max(rgb, axis=2) - np.float32(242.0))
    rgb = rgb + (excess * np.float32(0.44))[:, :, None]
    hi = np.maximum(np.float32(0.0), rgb - np.float32(215.0))
    rgb = np.minimum(rgb, np.float32(215.0)) + np.float32(40.0) * (hi / (hi + np.float32(40.0)))

    # Subtle radial cinema vignette + fine 35mm film grain (prevents yuv420p gradient banding)
    rgb = rgb * sc.vignette[:, :, None] + sc.grain[:, :, None]
    if fade_mul < 0.999:
        rgb = rgb * np.float32(fade_mul)
    return np.ascontiguousarray(np.clip(rgb, 0.0, 255.0).astype(np.uint8))


def draw_hud_and_titles(
    img: Image.Image,
    t: float,
    fonts: dict,
    cam_label: str,
    phase_label: str,
    mission_s: float,
    alt_km: float,
    vel_ms: float,
    mach: float,
    fade_mul: float,
) -> None:
    draw = ImageDraw.Draw(img, "RGBA")
    # Cinematic letterbox matte bars
    draw.rectangle([0, 0, W, BAR_H], fill=(6, 8, 13, 255))
    draw.rectangle([0, H - BAR_H, W, H], fill=(6, 8, 13, 255))
    line_a = int(125 * fade_mul)
    draw.line([(0, BAR_H), (W, BAR_H)], fill=(68, 92, 128, line_a), width=1)
    draw.line([(0, H - BAR_H), (W, H - BAR_H)], fill=(68, 92, 128, line_a), width=1)

    ta = int(235 * fade_mul)
    dim = int(150 * fade_mul)
    f_mono = fonts["mono"]
    f_mono_b = fonts["mono_b"]

    # Top bar: Mission ID left, camera feed callout right
    draw.text((22, 11), "AETHER-9  //  FLIGHT 04", fill=(224, 232, 244, ta), font=f_mono_b)
    rec_on = (int(t * 2.0) % 2) == 0
    cam_txt = f"{cam_label}"
    cb = draw.textbbox((0, 0), cam_txt, font=f_mono)
    cw = cb[2] - cb[0]
    draw.text((W - 22 - cw, 11), cam_txt, fill=(185, 202, 224, dim), font=f_mono)
    dot_col = (238, 66, 56, ta) if rec_on else (110, 42, 40, dim)
    draw.ellipse([W - 38 - cw, 14, W - 30 - cw, 22], fill=dot_col)

    # Bottom bar left: Mission clock T- / T+ and phase pill
    sign = "-" if mission_s < 0.0 else "+"
    am = abs(mission_s)
    mm = int(am // 60)
    ss = am - mm * 60.0
    clk = f"T{sign}{mm:02d}:{ss:04.1f}"
    draw.text((22, H - 25), clk, fill=(246, 250, 255, ta), font=f_mono_b)
    pill_col = (228, 116, 44, ta) if (0.9 <= t < 12.0) else ((124, 198, 255, ta) if t >= 12.25 else (175, 192, 214, ta))
    draw.rectangle([126, H - 24, 130, H - 11], fill=pill_col)
    draw.text((138, H - 24), phase_label, fill=pill_col, font=f_mono_b)

    # Bottom bar center: Live vector Stage 1 / Stage 2 separation indicator
    cx, cy = W // 2, H - 18
    sep_px = int(clamp((t - 12.25) * 14.0, 0.0, 22.0)) if t >= 12.25 else 0
    s1_x0, s1_x1 = cx - 44 - sep_px, cx - 2 - sep_px
    s2_x0, s2_x1 = cx + 1 + sep_px, cx + 30 + sep_px
    s1_lit = 0.92 <= t < 12.0
    s2_lit = t >= 13.15
    draw.rectangle([s1_x0, cy - 3, s1_x1, cy + 3], fill=(210, 220, 232, ta if t < 12.25 else dim))
    draw.rectangle([s1_x1 - 6, cy - 3, s1_x1, cy + 3], fill=(54, 64, 80, ta))
    draw.polygon([(s2_x0, cy - 3), (s2_x1, cy - 3), (s2_x1 + 9, cy), (s2_x1, cy + 3), (s2_x0, cy + 3)], fill=(238, 244, 252, ta))
    if s1_lit:
        fl = 10 + int(4 * math.sin(t * 50.0))
        draw.polygon([(s1_x0 - fl, cy), (s1_x0, cy - 3), (s1_x0, cy + 3)], fill=(255, 168, 62, ta))
    if s2_lit:
        fl = 9 + int(3 * math.sin(t * 42.0))
        draw.polygon([(s2_x0 - fl, cy), (s2_x0, cy - 3), (s2_x0, cy + 3)], fill=(186, 145, 255, ta))
    # Subtle mission progress hairline
    pw = 220
    px0 = cx - pw // 2
    draw.line([(px0, H - 6), (px0 + pw, H - 6)], fill=(45, 58, 78, dim), width=2)
    draw.line([(px0, H - 6), (px0 + int(pw * (t / DURATION)), H - 6)], fill=(195, 218, 246, ta), width=2)

    # Bottom bar right: ALT / VEL / MACH telemetry
    alt_str = f"ALT {alt_km * 1000.0:5.0f} m" if alt_km < 1.0 else f"ALT {alt_km:5.1f} km"
    tel = f"{alt_str}   VEL {vel_ms:4.0f} m/s   M {mach:4.2f}"
    tb = draw.textbbox((0, 0), tel, font=f_mono)
    draw.text((W - 22 - (tb[2] - tb[0]), H - 25), tel, fill=(214, 226, 242, ta), font=f_mono)

    # Floating minimalist cinema hero callouts
    def callout(t0: float, t1: float, title: str, sub: str, x: int = 44, y: int = H - 122):
        if t < t0 or t > t1:
            return
        fi = smoothstep((t - t0) / 0.28)
        fo = smoothstep((t1 - t) / 0.34)
        a = fi * fo * fade_mul
        if a < 0.02:
            return
        ia = int(242 * a)
        sa = int(190 * a)
        slide = int((1.0 - fi) * 10.0)
        draw.rectangle([x - 14, y + 6 + slide, x - 10, y + 54 + slide], fill=(242, 132, 52, ia))
        draw.text((x, y + slide), title, fill=(250, 252, 255, ia), font=fonts["title"])
        draw.text((x + 2, y + 40 + slide), sub, fill=(204, 218, 236, sa), font=fonts["sub"])

    callout(0.20, 2.15, "AETHER-9", "PAD 39A  //  CLAMP RELEASE & IGNITION")
    callout(2.85, 4.70, "LIFTOFF", "FULL THRUST  //  T+00:00 NOMINAL")
    callout(8.98, 10.85, "MACH 1.0", "MAX-Q  //  SUPERSONIC CONDENSATION")
    callout(12.22, 14.55, "STAGE SEPARATION", "MECO  ->  SES-1 ORBITAL INSERTION")


# ---------------------------------------------------------------------------
# Procedural Stereo Audio Synthesis (44.1 kHz, exact 15.0s = 661,500 samples)
# ---------------------------------------------------------------------------

def _fft_band(sig: np.ndarray, sr: int, f_lo: float, f_hi: float) -> np.ndarray:
    n = len(sig)
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    mask = np.ones_like(freqs, dtype=np.float64)
    if f_lo > 0.0:
        mask *= 1.0 / (1.0 + (f_lo / np.maximum(freqs, 1e-3)) ** 4)
    if f_hi < sr * 0.49:
        mask *= 1.0 / (1.0 + (freqs / f_hi) ** 4)
    mask[0] = 0.0
    return np.fft.irfft(spec * mask, n=n).astype(np.float32)


def _add_tone(buf: np.ndarray, t0: float, dur: float, freq: float, amp: float, pan: float = 0.0, decay: float = 4.0, harm: float = 0.25) -> None:
    i0 = max(0, int(t0 * SR))
    i1 = min(len(buf), int((t0 + dur) * SR))
    if i1 <= i0:
        return
    lt = np.arange(i1 - i0, dtype=np.float32) / float(SR)
    env = np.minimum(1.0, lt / 0.008) * np.exp(-decay * lt) * np.clip((dur - lt) / 0.03, 0.0, 1.0)
    w = (np.sin(math.tau * freq * lt) + harm * np.sin(math.tau * freq * 2.0 * lt) * np.exp(-decay * 1.4 * lt)) * env * amp
    gl = math.sqrt(0.5 * (1.0 - clamp(pan, -1.0, 1.0)))
    gr = math.sqrt(0.5 * (1.0 + clamp(pan, -1.0, 1.0)))
    buf[i0:i1, 0] += w * gl
    buf[i0:i1, 1] += w * gr


def _add_boom(buf: np.ndarray, t0: float, dur: float, f0: float, f1: float, amp: float) -> None:
    i0 = max(0, int(t0 * SR))
    i1 = min(len(buf), int((t0 + dur) * SR))
    if i1 <= i0:
        return
    lt = np.arange(i1 - i0, dtype=np.float32) / float(SR)
    tau = dur * 0.28
    # Integral of f1 + (f0 - f1) * exp(-lt / tau)
    phase = math.tau * (f1 * lt + (f0 - f1) * tau * (1.0 - np.exp(-lt / tau)))
    env = np.minimum(1.0, lt / 0.006) * np.exp(-lt / (dur * 0.34))
    w = np.sin(phase).astype(np.float32) * env * amp
    buf[i0:i1, 0] += w
    buf[i0:i1, 1] += w


def synthesize_audio(wav_path: str) -> None:
    n = int(round(DURATION * SR))
    t = np.arange(n, dtype=np.float32) / float(SR)
    rng = np.random.default_rng(9001)
    audio = np.zeros((n, 2), dtype=np.float32)

    # Decorrelated stereo noise banks
    wl = rng.standard_normal(n).astype(np.float32)
    wr = rng.standard_normal(n).astype(np.float32)
    wc = rng.standard_normal(n).astype(np.float32)

    sub_l = _fft_band(wl * 0.45 + wc * 0.85, SR, 18.0, 78.0)
    sub_r = _fft_band(wr * 0.45 + wc * 0.85, SR, 18.0, 78.0)
    low_l = _fft_band(wl * 0.72 + wc * 0.65, SR, 68.0, 240.0)
    low_r = _fft_band(wr * 0.72 + wc * 0.65, SR, 68.0, 240.0)
    mid_l = _fft_band(wl, SR, 220.0, 1450.0)
    mid_r = _fft_band(wr, SR, 220.0, 1450.0)
    hi_l = _fft_band(wl, SR, 1400.0, 7200.0)
    hi_r = _fft_band(wr, SR, 1400.0, 7200.0)

    # Normalize each band to consistent RMS
    def norm_rms(x: np.ndarray) -> np.ndarray:
        return x / max(float(np.sqrt(np.mean(x * x))), 1e-6)

    sub_l, sub_r = norm_rms(sub_l), norm_rms(sub_r)
    low_l, low_r = norm_rms(low_l), norm_rms(low_r)
    mid_l, mid_r = norm_rms(mid_l), norm_rms(mid_r)
    hi_l, hi_r = norm_rms(hi_l), norm_rms(hi_r)

    # Authentic asymmetric rocket acoustic shock-wave crackle!
    imp_l = np.where(np.abs(wl) > 2.25, np.sign(wl) * (np.abs(wl) - 2.25) ** 1.55, 0.0).astype(np.float32)
    imp_r = np.where(np.abs(wr) > 2.25, np.sign(wr) * (np.abs(wr) - 2.25) ** 1.55, 0.0).astype(np.float32)
    crk_l = norm_rms(_fft_band(imp_l, SR, 280.0, 3400.0))
    crk_r = norm_rms(_fft_band(imp_r, SR, 280.0, 3400.0))

    # Time-aligned gain envelopes across all 5 shots
    env_sub = np.interp(t, [0.0, 0.85, 1.15, 2.5, 5.2, 8.2, 9.2, 11.4, 11.98, 12.12, 13.10, 13.45, 14.6, 15.0],
                           [0.04, 0.07, 0.36, 0.56, 0.48, 0.34, 0.40, 0.16, 0.14, 0.0, 0.0, 0.14, 0.10, 0.0]).astype(np.float32)
    env_low = np.interp(t, [0.0, 0.65, 1.10, 2.6, 5.0, 8.2, 9.3, 11.35, 11.98, 12.10, 13.12, 13.55, 14.7, 15.0],
                           [0.02, 0.05, 0.32, 0.46, 0.38, 0.25, 0.28, 0.08, 0.06, 0.0, 0.0, 0.05, 0.03, 0.0]).astype(np.float32)
    env_mid = np.interp(t, [0.0, 0.58, 0.95, 2.55, 4.9, 8.15, 9.15, 10.9, 11.45, 12.02, 15.0],
                           [0.015, 0.04, 0.18, 0.30, 0.24, 0.16, 0.24, 0.14, 0.02, 0.0, 0.0]).astype(np.float32)
    env_hi = np.interp(t,  [0.0, 0.55, 1.05, 2.6, 5.2, 8.15, 9.15, 10.6, 11.38, 11.98, 15.0],
                           [0.025, 0.06, 0.15, 0.22, 0.15, 0.12, 0.21, 0.15, 0.01, 0.0, 0.0]).astype(np.float32)
    env_crk = np.interp(t, [0.0, 1.05, 1.65, 2.7, 5.1, 7.6, 8.4, 11.4, 15.0],
                           [0.0, 0.0, 0.18, 0.29, 0.26, 0.18, 0.08, 0.0, 0.0]).astype(np.float32)

    # Gentle stereo sweep following the climbing rocket during Shot 3
    pan = np.interp(t, [0.0, 5.2, 6.7, 8.2, 15.0], [0.0, -0.22, 0.05, 0.28, 0.0]).astype(np.float32)
    pl = np.sqrt(0.5 * (1.0 - pan)) * np.float32(1.414)
    pr = np.sqrt(0.5 * (1.0 + pan)) * np.float32(1.414)

    # Pulsating engine rumble LFO
    lfo = (1.0 + 0.12 * np.sin(math.tau * 7.4 * t) + 0.08 * np.cos(math.tau * 11.8 * t)).astype(np.float32)
    audio[:, 0] += (sub_l * env_sub + low_l * env_low * lfo + mid_l * env_mid + hi_l * env_hi + crk_l * env_crk) * pl
    audio[:, 1] += (sub_r * env_sub + low_r * env_low * lfo + mid_r * env_mid + hi_r * env_hi + crk_r * env_crk) * pr

    # Subtle pre-ignition pad sub-drone tension
    pre_env = np.interp(t, [0.0, 0.3, 1.1, 2.6, 4.0], [0.0, 0.07, 0.12, 0.04, 0.0]).astype(np.float32)
    drone = (np.sin(math.tau * 55.0 * t) + 0.45 * np.sin(math.tau * 110.0 * t)) * pre_env
    audio[:, 0] += drone
    audio[:, 1] += drone

    # Countdown aerospace telemetry pips (T-2, T-1, T+0 liftoff)
    _add_tone(audio, 0.06, 0.16, 880.0, 0.12, 0.0, decay=14.0, harm=0.1)
    _add_tone(audio, 1.00, 0.16, 880.0, 0.13, 0.0, decay=14.0, harm=0.1)
    _add_tone(audio, 2.60, 0.32, 1318.5, 0.14, 0.0, decay=7.5, harm=0.12)

    # Ignition TEA-TEB burst boom (t=0.92s)
    _add_boom(audio, 0.92, 0.95, 148.0, 34.0, 0.48)

    # Metallic gantry clamp release CLANKS & staggered pneumatic swing-arm hisses
    for ct, cp, cf in ((1.15, 0.0, 218.0), (1.23, -0.35, 256.0), (1.39, -0.25, 232.0), (1.55, -0.15, 204.0)):
        _add_boom(audio, ct, 0.22, cf * 0.72, 48.0, 0.20)
        for mult, am in ((1.0, 0.09), (1.62, 0.06), (2.41, 0.04), (3.78, 0.025)):
            _add_tone(audio, ct, 0.26, cf * mult, am, cp, decay=19.0, harm=0.0)
        i0, i1 = int(ct * SR), min(n, int((ct + 0.38) * SR))
        lt = np.arange(i1 - i0, dtype=np.float32) / float(SR)
        he = np.minimum(1.0, lt / 0.015) * np.exp(-lt * 7.5) * 0.16
        audio[i0:i1, 0] += hi_l[i0:i1] * he * (1.0 - cp * 0.4)
        audio[i0:i1, 1] += hi_r[i0:i1] * he * (1.0 + cp * 0.4)

    # Cloud deck punch-through muffled whooshes (t=8.38s & 10.62s)
    for wt in (8.38, 10.62):
        _add_boom(audio, wt, 0.48, 86.0, 28.0, 0.22)

    # Mach 1.0 sonic double-thump + crystalline shimmer (t=9.15s)
    _add_boom(audio, 9.14, 0.65, 118.0, 24.0, 0.44)
    _add_boom(audio, 9.24, 0.55, 88.0, 22.0, 0.30)
    _add_tone(audio, 9.16, 1.05, 1046.5, 0.08, -0.25, decay=3.8, harm=0.2)
    _add_tone(audio, 9.19, 1.05, 1568.0, 0.06, 0.25, decay=4.2, harm=0.15)

    # MECO (12.00s): mechanical valve thump + pure aerospace dual chime (C#5 -> F#5)
    _add_boom(audio, 12.00, 0.36, 92.0, 30.0, 0.26)
    _add_tone(audio, 12.00, 0.75, 554.37, 0.14, -0.18, decay=4.8, harm=0.18)
    _add_tone(audio, 12.11, 0.90, 739.99, 0.15, 0.18, decay=3.9, harm=0.18)

    # STAGE SEPARATION (12.25s): crisp pneumatic push + lush shimmering stereo staging chimes!
    _add_boom(audio, 12.25, 0.28, 175.0, 44.0, 0.28)
    _add_tone(audio, 12.25, 0.18, 392.0, 0.09, 0.0, decay=22.0, harm=0.0)
    chime_notes = [
        (12.26, 440.00, 0.18, -0.45, 1.45),   # A4
        (12.37, 659.25, 0.16, 0.42, 1.38),    # E5
        (12.48, 987.77, 0.14, -0.28, 1.32),   # B5
        (12.60, 1108.73, 0.15, 0.32, 1.22),   # C#6
        (12.74, 1318.51, 0.10, 0.0, 1.15),    # E6 shimmer
    ]
    for nt, nf, na, npan, nd in chime_notes:
        _add_tone(audio, nt, 2.2, nf, na, npan, decay=nd, harm=0.22)
        _add_tone(audio, nt + 0.015, 2.0, nf * 1.003, na * 0.45, -npan * 0.8, decay=nd * 1.1, harm=0.10)

    # Delicate cold-gas nitrogen RCS thruster puffs (panned left toward departing Stage 1)
    for rt, rdur in ((12.48, 0.28), (13.08, 0.24), (13.76, 0.30)):
        i0, i1 = int(rt * SR), min(n, int((rt + rdur) * SR))
        lt = np.arange(i1 - i0, dtype=np.float32) / float(SR)
        re = np.minimum(1.0, lt / 0.02) * np.clip((rdur - lt) / 0.08, 0.0, 1.0) * 0.065
        audio[i0:i1, 0] += hi_l[i0:i1] * re * 1.25
        audio[i0:i1, 1] += hi_r[i0:i1] * re * 0.55

    # SES-1 Vacuum Ignition (13.15s): muted deep hull hum + serene inspiring A-maj9 orbital pad
    _add_boom(audio, 13.15, 0.72, 74.0, 42.0, 0.24)
    _add_tone(audio, 13.16, 1.65, 880.0, 0.11, 0.22, decay=2.2, harm=0.14)
    _add_tone(audio, 13.28, 1.55, 1108.73, 0.11, -0.22, decay=2.0, harm=0.14)
    pad_env = np.interp(t, [11.95, 12.6, 13.4, 14.35, 15.0], [0.0, 0.055, 0.095, 0.09, 0.0]).astype(np.float32)
    pad_l = np.zeros(n, dtype=np.float32)
    pad_r = np.zeros(n, dtype=np.float32)
    for pf, pa, dt_det in ((110.0, 0.34, 0.18), (164.81, 0.24, -0.22), (246.94, 0.18, 0.31), (277.18, 0.20, -0.27), (415.30, 0.12, 0.36)):
        pad_l += np.sin(math.tau * (pf - dt_det) * t).astype(np.float32) * pa
        pad_r += np.sin(math.tau * (pf + dt_det) * t).astype(np.float32) * pa
    audio[:, 0] += pad_l * pad_env
    audio[:, 1] += pad_r * pad_env

    # Soft analog saturation, peak leveling & click-free start/end fades
    audio = np.tanh(audio * np.float32(1.12)).astype(np.float32)
    pk = max(float(np.max(np.abs(audio))), 1e-6)
    audio *= np.float32(0.89 / pk)

    fi_n = int(0.05 * SR)
    fo_n = int(0.45 * SR)
    fi = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fi_n, dtype=np.float32))
    fo = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, fo_n, dtype=np.float32))
    audio[:fi_n] *= fi[:, None]
    audio[-fo_n:] *= fo[:, None]

    pcm = np.clip(audio * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Master 5-Act Director & Frame Renderer
# ---------------------------------------------------------------------------

def render_frame(
    fi: int,
    sc: SkyCache,
    sprites: list,
    glow_spr: np.ndarray,
    parts: dict,
    fonts: dict,
) -> bytes:
    t = fi / float(FPS)
    fade_in = smoothstep(t / 0.32) if t < 0.32 else 1.0
    fade_out = smoothstep((DURATION - t) / 0.48) if t > DURATION - 0.48 else 1.0
    fade_mul = fade_in * fade_out

    vol_b_rgb = np.zeros((VH, VW, 3), dtype=np.float32)
    vol_b_a = np.zeros((VH, VW), dtype=np.float32)
    vol_f_rgb = np.zeros((VH, VW, 3), dtype=np.float32)
    vol_f_a = np.zeros((VH, VW), dtype=np.float32)
    glow_buf = np.zeros((VH, VW, 3), dtype=np.float32)
    prims = []
    vol_q = []

    sun_dawn = norm3(np.array([0.78, 0.44, 0.23]))
    fire_col = np.array([255.0, 148.0, 48.0], dtype=np.float32)
    earth_circle = None
    star_vis = 0.0
    split_z = 50.0

    # Reusable organic camera vibration helper
    def shake_vec(amp: float, freq: float = 34.0) -> np.ndarray:
        if amp <= 1e-4:
            return np.zeros(3, dtype=np.float64)
        return np.array([
            math.sin(t * freq * 1.13 + 0.4) * 0.6 + math.cos(t * freq * 2.17) * 0.4,
            0.0,
            math.cos(t * freq * 1.37 + 1.1) * 0.6 + math.sin(t * freq * 2.41) * 0.4,
        ]) * amp

    # Helper to queue a 3D world-space volumetric puff
    def queue_puff(wp, r_world, sp_i, cd, cl, s2d, al, fx=False, fy=False, fa=0.0, fdir=(0.0, 1.0), aspect=1.0, fcol=fire_col):
        pr = cam.project_point(wp, 0.9)
        if pr is None:
            return
        rp = cam.radius_px(r_world, pr[2]) * 0.5
        if pr[0] * 0.5 + rp * aspect < -8 or pr[0] * 0.5 - rp * aspect > VW + 8:
            return
        if pr[1] * 0.5 + rp < -8 or pr[1] * 0.5 - rp > VH + 8:
            return
        vol_q.append((pr[2], int(sp_i), pr[0] * 0.5, pr[1] * 0.5, rp * aspect, rp, cd, cl, s2d, al, bool(fx), bool(fy), fcol, fdir, fa))

    # =======================================================================
    # SHOT 1 (0.0s - 2.6s): Gantry Clamp Release & Main Engine Ignition
    # =======================================================================
    if t < 2.6:
        u = t / 2.6
        cam_label = "CAM-01 // PAD 39A SOUTH"
        mission_s = t - 2.6
        ign = smoothstep((t - 0.92) / 0.85)
        green_f = math.exp(-((t - 0.98) / 0.11) ** 2) * 1.35 if 0.72 < t < 1.32 else 0.0
        deluge = smoothstep((t - 0.58) / 0.65)
        z_r = 2.0 * (smoothstep((t - 1.75) / 0.85) ** 1.7)
        alt_km, vel_ms, mach = z_r * 0.001, 4.5 * smoothstep((t - 1.75) / 0.85), 0.01 * smoothstep((t - 1.75) / 0.85)
        phase_label = "T-MINUS HOLD" if t < 0.88 else ("IGNITION" if t < 1.15 else ("CLAMP RELEASE" if t < 1.85 else "LIFTOFF COMMIT"))

        sh = shake_vec(0.42 * ign + 0.18 * math.exp(-((t - 1.18) / 0.18) ** 2), 42.0)
        cam_pos = np.array([lerp(13.5, 19.5, u), lerp(-39.0, -52.0, u), lerp(9.5, 14.8, u)]) + sh
        cam_tgt = np.array([lerp(-2.4, -2.0, u), 0.0, lerp(14.0, 17.5, u)]) + sh * 0.45
        cam = Camera(cam_pos, cam_tgt, fov_deg=44.0)
        r_pos = np.array([0.0, 0.0, z_r])
        r_frame = make_rocket_frame(r_pos, 0.0, 0.0)
        nozzle_p = np.array([0.0, 0.0, z_r - 2.1])

        light = {
            "sun_dir": sun_dawn,
            "sun_col": np.array([1.14, 0.90, 0.66]),
            "amb_top": np.array([0.24, 0.34, 0.52]),
            "amb_bot": np.array([0.26, 0.22, 0.20]),
            "rim_col": np.array([255.0, 212.0, 152.0]),
            "plume_pos": np.array([0.0, 0.0, z_r - 4.2]),
            "plume_col": np.array([255.0, 142.0, 48.0]) if green_f < 0.4 else np.array([120.0, 255.0, 128.0]),
            "plume_pwr": max(ign * 1.45, green_f * 0.95),
            "plume_range": 290.0,
            "plume_soft": 28.0,
        }
        sky_lo = render_sky_3d(sc, cam, sun_dawn, 0.0, t, ign * 1.1, -0.22)
        rp_mid = cam.project_point(np.array([0.0, 0.0, 12.0]))
        split_z = rp_mid[2] if rp_mid else 45.0

        render_pad_and_tower(prims, cam, light, t, glow_buf, glow_spr, detail=True)
        render_stage1(prims, cam, r_frame, light, soot=0.06, bell_glow=ign)
        render_stage2(prims, cam, make_rocket_frame(frame_pt(r_frame, 0, 0, 35.6), 0.0), light)
        render_plume(glow_buf, glow_spr, prims, cam, nozzle_p, np.array([0.0, 0.0, 1.0]), ign * 1.15, t, atm=1.0, pad_z=-5.6, clamp_pad=True, green_flash=green_f, flare_str=0.85 * ign)

        # Gentle drifting cryo LOX boil-off plumes from fuselage vents + arm disconnect puffs
        c_lt = np.array([248.0, 232.0, 218.0], dtype=np.float32)
        c_dk = np.array([138.0, 152.0, 178.0], dtype=np.float32)
        for vz, vx_s in ((12.2, -2.5), (22.0, -2.5), (32.8, -2.5), (5.8, 2.3)):
            for k in range(7):
                age = (t * 0.55 + k / 7.0) % 1.0
                wp = np.array([vx_s + age * 8.5, 0.8 * math.sin(t + k), vz + age * 2.8 - age * age * 1.2])
                queue_puff(wp, 0.9 + age * 2.5, (k + int(vz)) % 6, c_dk, c_lt, (0.7, -0.5), 0.34 * (1.0 - age), k % 2 == 0, False, ign * 0.45 * clamp(1.0 - vz / 30.0, 0.0, 1.0))

        # Bursting disconnect cryo puffs when swing arms & clamps snap open!
        for az, tr in ((1.8, 1.15), (12.2, 1.54), (22.0, 1.38), (32.8, 1.22)):
            if tr <= t < tr + 0.95:
                da = (t - tr) / 0.95
                for k in range(5):
                    ang = k * 1.25 + az
                    wp = np.array([-2.4 + math.cos(ang) * da * 3.8, math.sin(ang) * da * 2.5, az + da * 1.9])
                    queue_puff(wp, 1.0 + da * 2.6, k % 6, c_dk, c_lt, (0.7, -0.5), 0.52 * (1.0 - da), k % 2 == 1, False, ign * 0.55)

        # Building water deluge & trench ignition steam erupting from under the deck
        if deluge > 0.01:
            st = parts["steam"]
            sd_dk = np.array([104.0, 118.0, 146.0], dtype=np.float32)
            sd_lt = np.array([252.0, 224.0, 196.0], dtype=np.float32)
            for i in range(68):
                age = (t * (0.42 + 0.55 * ign) * st["speed"][i] + st["phase"][i]) % 1.0
                reach = (10.0 + 30.0 * ign) * age
                sx_w = st["side"][i] * (4.0 + reach)
                sz_w = -5.8 + (2.5 + 11.0 * ign) * (age ** 1.1) * st["rise"][i]
                rw = (2.6 + (5.5 + 7.5 * ign) * age) * st["size"][i]
                f_a = clamp(ign * 1.45 * math.exp(-reach / 18.0), 0.0, 1.5)
                f_c = fire_col if green_f < 0.35 else np.array([105.0, 255.0, 130.0], dtype=np.float32)
                al = deluge * 0.66 * smoothstep(age / 0.14) * (1.0 - age ** 1.7)
                queue_puff(np.array([sx_w, st["y_off"][i], sz_w]), rw, st["sp"][i], sd_dk, sd_lt, (0.72, -0.52), al, st["fx"][i], st["fy"][i], f_a, (-st["side"][i] * 0.7, 0.6), 1.15, f_c)

    # =======================================================================
    # SHOT 2 (2.6s - 5.2s): Billowing Trench Steam & Brilliant Plasma Exhaust
    # =======================================================================
    elif t < 5.2:
        u = (t - 2.6) / 2.6
        cam_label = "CAM-02 // FLAME TRENCH WIDE"
        mission_s = t - 2.6
        phase_label = "LIFTOFF // FULL THRUST"
        z_r = 2.0 + 34.0 * (0.34 * u + 0.66 * (u ** 2.0))
        vel_ms = 5.0 + 32.0 * u
        alt_km, mach = z_r * 0.001, vel_ms / 340.0

        sh = shake_vec(0.92 * (1.0 - 0.25 * u), 38.0)
        cam_pos = np.array([lerp(20.0, 10.0, u), lerp(-90.0, -84.0, u), lerp(5.8, 10.2, u)]) + sh
        cam_tgt = np.array([-2.0, 0.0, lerp(16.0, 35.0, u)]) + sh * 0.4
        cam = Camera(cam_pos, cam_tgt, fov_deg=47.0)
        r_pos = np.array([0.0, 0.0, z_r])
        r_frame = make_rocket_frame(r_pos, 1.2 * (u ** 2), 0.0)
        nozzle_p = frame_pt(r_frame, 0.0, 0.0, -2.1)
        axis = r_frame[3]

        light = {
            "sun_dir": sun_dawn,
            "sun_col": np.array([1.16, 0.91, 0.68]),
            "amb_top": np.array([0.24, 0.34, 0.52]),
            "amb_bot": np.array([0.36, 0.24, 0.16]),
            "rim_col": np.array([255.0, 214.0, 154.0]),
            "plume_pos": np.array([0.0, 0.0, max(-4.0, z_r - 9.0)]),
            "plume_col": np.array([255.0, 148.0, 52.0]),
            "plume_pwr": 2.05,
            "plume_range": 620.0,
            "plume_soft": 38.0,
        }
        sky_lo = render_sky_3d(sc, cam, sun_dawn, 0.04, t, 1.65, -0.18)
        rp_mid = cam.project_point(np.array([0.0, 0.0, z_r + 12.0]))
        split_z = rp_mid[2] if rp_mid else 85.0

        render_pad_and_tower(prims, cam, light, t, glow_buf, glow_spr, detail=True)
        render_stage1(prims, cam, r_frame, light, soot=0.10 + 0.06 * u, bell_glow=1.35)
        render_stage2(prims, cam, make_rocket_frame(frame_pt(r_frame, 0, 0, 35.6), 1.2 * (u ** 2)), light)
        render_plume(glow_buf, glow_spr, prims, cam, nozzle_p, axis, 1.38, t, atm=1.0, pad_z=-5.4, clamp_pad=True, flare_str=1.25)

        # Massive dual billowing cauliflower trench steam plumes roaring outward!
        st = parts["steam"]
        sd_dk = np.array([92.0, 108.0, 142.0], dtype=np.float32)
        sd_lt = np.array([254.0, 224.0, 192.0], dtype=np.float32)
        for i in range(150):
            age = (t * 0.52 * st["speed"][i] + st["phase"][i]) % 1.0
            reach = (52.0 + 28.0 * u) * (age ** 0.84)
            sx_w = st["side"][i] * (5.5 + reach)
            # Outer vortex curls dramatically upward like real Saturn V / Falcon trench clouds
            curl_up = (16.0 + 24.0 * u) * (age ** 1.32) * st["rise"][i]
            sy_w = st["y_off"][i] * (1.0 + age * 2.1)
            sz_w = -5.2 + curl_up + 2.5 * math.sin(i * 1.7 + t * 2.0)
            rw = (4.2 + 13.8 * (age ** 0.78)) * st["size"][i]
            d_plume = math.hypot(sx_w, max(0.0, sz_w + 4.0))
            f_a = clamp(1.95 * math.exp(-d_plume / 25.0) + 0.65 * math.exp(-abs(sz_w - (z_r - 12.0)) / 18.0) * math.exp(-abs(sx_w) / 22.0), 0.0, 2.0)
            al = 0.78 * smoothstep(age / 0.12) * (1.0 - age ** 2.0)
            queue_puff(np.array([sx_w, sy_w, sz_w]), rw, st["sp"][i], sd_dk, sd_lt, (0.74, -0.54), al, st["fx"][i], st["fy"][i], f_a, (-st["side"][i] * 0.78, 0.55), 1.18)

        # Central boiling steam column wrapping right behind the rising plasma jet
        for k in range(14):
            kf = k / 13.0
            wp = np.array([math.sin(k * 2.3 + t * 7.0) * 4.5, 4.5 + math.cos(k * 1.9) * 3.0, -4.0 + kf * min(z_r + 2.0, 26.0)])
            queue_puff(wp, 5.2 + (1.0 - kf) * 5.8, k % 6, sd_dk, sd_lt, (0.74, -0.54), 0.72, k % 2 == 0, k % 3 == 0, 1.55 * (1.0 - 0.35 * kf), (0.0, 0.8), 1.1)

        # Flying glowing incandescent trench sparks
        sk = parts["sparks"]
        for i in range(60):
            sa = (t * 1.85 + sk["phase"][i]) % 1.0
            x0 = sk["side"][i] * (4.0 + sk["spd"][i] * sa * 0.95)
            z0 = -4.2 + sa * (16.0 * sk["spr"][i] + 5.0) - 9.0 * sa * sa
            y0 = math.sin(sk["ang"][i]) * sa * 14.0
            p0 = np.array([x0, y0, z0])
            p1 = p0 - np.array([sk["side"][i] * 2.8, 0.0, 0.7 - 1.2 * sa])
            emit_line_world(prims, cam, p0, p1, rgba_i((255, 224, 132), 235.0 * (1.0 - sa)), 0.14, 1.5)

    # =======================================================================
    # SHOT 3 (5.2s - 8.2s): Sweeping Low-Angle Pad Climb & Gravity Turn
    # =======================================================================
    elif t < 8.2:
        u = (t - 5.2) / 3.0
        cam_label = "CAM-03 // TRACKING LOW ARC"
        mission_s = lerp(4.0, 19.0, u)
        phase_label = "TOWER CLEAR // PITCHOVER"
        pitch_deg = 2.0 + 19.5 * (u ** 1.35)
        x_r = 34.0 * (u ** 2.05)
        z_r = 36.0 + 198.0 * (0.40 * u + 0.60 * (u ** 1.95))
        alt_km = lerp(0.08, 1.95, u ** 1.5)
        vel_ms = lerp(46.0, 218.0, u ** 1.2)
        mach = vel_ms / 335.0

        sh = shake_vec(0.55 * (1.0 - 0.35 * u), 32.0)
        cam_pos = np.array([lerp(-36.0, 24.0, u), lerp(-88.0, -68.0, u), lerp(9.0, 76.0, u ** 1.45)]) + sh
        cam_tgt = np.array([x_r * 0.90, 0.0, z_r + lerp(16.0, 6.0, u)]) + sh * 0.35
        roll_deg = -5.8 * math.sin(math.pi * u)
        cam = Camera(cam_pos, cam_tgt, fov_deg=52.0, roll_deg=roll_deg)

        r_pos = np.array([x_r, 0.0, z_r])
        r_frame = make_rocket_frame(r_pos, pitch_deg, 0.25 * u)
        axis = r_frame[3]
        nozzle_p = frame_pt(r_frame, 0.0, 0.0, -2.1)

        sun_dir = norm3(np.array([0.76, 0.40, lerp(0.24, 0.38, u)]))
        light = {
            "sun_dir": sun_dir,
            "sun_col": np.array([lerp(1.16, 1.20, u), lerp(0.92, 1.02, u), lerp(0.70, 0.88, u)]),
            "amb_top": np.array([0.22, 0.34, 0.56]),
            "amb_bot": np.array([0.34, 0.26, 0.22]),
            "rim_col": np.array([255.0, 224.0, 178.0]),
            "plume_pos": nozzle_p - axis * 8.0,
            "plume_col": np.array([255.0, 152.0, 56.0]),
            "plume_pwr": 1.85,
            "plume_range": 520.0,
            "plume_soft": 32.0,
        }
        sky_lo = render_sky_3d(sc, cam, sun_dir, lerp(0.06, 0.52, u), t, 0.9 * (1.0 - u), 0.0)
        rp_mid = cam.project_point(frame_pt(r_frame, 0.0, 0.0, 16.0))
        split_z = rp_mid[2] if rp_mid else 120.0

        if u < 0.72:
            render_pad_and_tower(prims, cam, light, t, glow_buf, glow_spr, detail=False)
        render_stage1(prims, cam, r_frame, light, soot=0.16 + 0.08 * u, bell_glow=1.35)
        render_stage2(prims, cam, make_rocket_frame(frame_pt(r_frame, 0, 0, 35.6), pitch_deg, 0.25 * u), light)
        render_plume(glow_buf, glow_spr, prims, cam, nozzle_p, axis, 1.38, t, atm=lerp(0.98, 0.72, u), flare_str=1.18)

        # Towering sunlit persistent exhaust contrail column back down to pad!
        c_dk = np.array([94.0, 112.0, 152.0], dtype=np.float32)
        c_lt = np.array([254.0, 232.0, 206.0], dtype=np.float32)
        for k in range(62):
            f_tr = k / 61.0  # 0 at pad, 1 right behind nozzle
            ut = u * f_tr
            px = 34.0 * (ut ** 2.05) + math.sin(k * 1.9 + t * 1.6) * (1.2 + (1.0 - f_tr) * 4.5)
            pz = lerp(-2.0, z_r - 12.0, f_tr ** 1.15)
            py = math.cos(k * 2.4 - t * 1.2) * (1.0 + (1.0 - f_tr) * 5.0)
            age_f = 1.0 - f_tr
            rw = 3.4 + 13.5 * (age_f ** 0.85) + 1.8 * math.sin(k * 3.1)
            dist_n = float(np.linalg.norm(np.array([px, py, pz]) - nozzle_p))
            f_a = clamp(1.85 * math.exp(-dist_n / 34.0), 0.0, 1.8)
            al = 0.78 * (0.45 + 0.55 * smoothstep(f_tr / 0.15)) * (1.0 - 0.35 * max(0.0, f_tr - 0.88) / 0.12)
            queue_puff(np.array([px, py, pz]), rw, k % 6, c_dk, c_lt, (0.76, -0.46), al, k % 2 == 0, k % 3 == 0, f_a, (0.15, -0.85), 1.08)

        # Sprawling sunlit ground steam dome anchored around receding pad
        if u < 0.78:
            st = parts["steam"]
            for i in range(44):
                sx_w = st["side"][i] * (12.0 + 62.0 * st["phase"][i])
                sz_w = 2.0 + 26.0 * st["rise"][i]
                queue_puff(np.array([sx_w, st["y_off"][i] * 2.8, sz_w]), 13.0 * st["size"][i], st["sp"][i], c_dk, c_lt, (0.76, -0.46), 0.62 * (1.0 - u * 0.5), st["fx"][i], st["fy"][i], 0.55 * (1.0 - u) * math.exp(-abs(sx_w) / 30.0), (0.0, -0.5), 1.35)

        # Trailing glowing hot exhaust embers
        sk = parts["sparks"]
        for i in range(38):
            sa = (t * 2.2 + sk["phase"][i]) % 1.0
            sd = 6.0 + sa * 56.0
            sp_w = nozzle_p - axis * sd + np.array([math.cos(sk["ang"][i]), math.sin(sk["ang"][i]), 0.0]) * (sa * 6.5 * sk["spr"][i])
            emit_line_world(prims, cam, sp_w, sp_w + axis * 3.8, rgba_i((255, 222, 138), 220.0 * (1.0 - sa)), 0.18, 1.4)

    # =======================================================================
    # SHOT 4 (8.2s - 11.4s): Supersonic Vapor Cone Through Cumulus Clouds
    # =======================================================================
    elif t < 11.4:
        u = (t - 8.2) / 3.2
        cam_label = "CAM-04 // AERO CHASE TELE"
        mission_s = lerp(48.0, 74.0, u)
        mach = 0.76 + 0.96 * (u ** 1.15)  # Crosses Mach 1.00 right at t=9.15s!
        alt_km = lerp(8.2, 19.6, u)
        vel_ms = mach * 298.0
        phase_label = "TRANSONIC // MAX-Q" if mach < 0.98 else ("MACH 1.0 // VAPOR CONE" if mach < 1.28 else "SUPERSONIC ASCENT")

        pitch_deg = 36.0 + 11.0 * u
        # Moving rocket-centered reference frame
        r_frame = make_rocket_frame(np.zeros(3), pitch_deg, 0.45 * u)
        axis = r_frame[3]
        rx_r, ry_r = r_frame[1], r_frame[2]
        mid_r = axis * 28.0
        nozzle_p = frame_pt(r_frame, 0.0, 0.0, -2.1)

        # Aero Max-Q buffet peaks sharply at Mach 1.0 (t=9.15s)
        buffet = 0.34 + 0.58 * math.exp(-((t - 9.18) / 0.48) ** 2)
        sh = shake_vec(buffet, 48.0)
        orb = lerp(-0.32, 0.46, u)
        dist = 76.0 - 11.0 * math.sin(math.pi * u)
        cam_pos = mid_r + np.array([-math.sin(orb) * dist * 0.52 - 5.0, -math.cos(orb) * dist, lerp(-11.0, 12.0, u)]) + sh
        cam_tgt = mid_r + axis * lerp(1.5, 4.5, u) + sh * 0.3
        cam = Camera(cam_pos, cam_tgt, fov_deg=44.0, roll_deg=-4.2)

        sun_dir = norm3(np.array([0.62, -0.32, 0.72]))
        light = {
            "sun_dir": sun_dir,
            "sun_col": np.array([1.22, 1.18, 1.12]),
            "amb_top": np.array([0.20, 0.34, 0.62]),
            "amb_bot": np.array([0.36, 0.44, 0.58]),
            "rim_col": np.array([218.0, 238.0, 255.0]),
            "plume_pos": nozzle_p - axis * 7.5,
            "plume_col": np.array([255.0, 158.0, 72.0]),
            "plume_pwr": 1.65,
            "plume_range": 480.0,
            "plume_soft": 32.0,
        }
        sky_lo = render_sky_3d(sc, cam, sun_dir, lerp(0.58, 0.98, u), t, 0.0)
        star_vis = smoothstep((u - 0.58) / 0.42) * 0.42
        rp_mid = cam.project_point(mid_r)
        split_z = rp_mid[2] if rp_mid else dist

        render_stage1(prims, cam, r_frame, light, soot=0.26 + 0.12 * u, bell_glow=1.35)
        render_stage2(prims, cam, make_rocket_frame(frame_pt(r_frame, 0, 0, 35.6), pitch_deg, 0.45 * u), light)

        # Supersonic Prandtl-Glauert Vapor Cone envelope peaking right across Mach 0.95..1.35!
        vc_env = smoothstep((mach - 0.84) / 0.14) * (1.0 - 0.82 * smoothstep((mach - 1.28) / 0.40))
        vc_shimmer = 0.88 + 0.12 * math.sin(t * 27.0) + 0.07 * math.cos(t * 43.0)
        vc_int = clamp(vc_env * vc_shimmer, 0.0, 1.0)
        render_vapor_cone(prims, cam, r_frame, light, mach, vc_int, t)

        # Expanding circular Mach 1.0 shock wave ripple at t=9.15s
        if 9.13 <= t <= 9.68:
            render_mach_ring(prims, cam, r_frame, (t - 9.13) / 0.55)

        render_plume(glow_buf, glow_spr, prims, cam, nozzle_p, axis, 1.28, t, atm=lerp(0.65, 0.30, u), flare_str=0.95)

        # Towering sunlit cumulus clouds rushing rapidly aft along -axis!
        cl = parts["clouds"]
        cl_dk = np.array([76.0, 108.0, 168.0], dtype=np.float32)
        cl_lt = np.array([254.0, 253.0, 255.0], dtype=np.float32)
        scroll = (t - 8.2) * 145.0
        for i in range(len(cl["s"])):
            s_cur = ((cl["s"][i] - scroll + 120.0) % 620.0) - 120.0
            if s_cur < -105.0 or s_cur > 175.0:
                continue
            rad = cl["rad"][i]
            ang = cl["ang"][i]
            wp = axis * s_cur + (math.cos(ang) * rx_r + math.sin(ang) * ry_r) * rad
            dist_p = float(np.linalg.norm(wp - (nozzle_p - axis * 12.0)))
            fa = clamp(1.35 * math.exp(-dist_p / 30.0), 0.0, 1.4)
            # Soft corridor alpha thinning directly around lens
            al = 0.82 * smoothstep((s_cur + 105.0) / 35.0) * smoothstep((175.0 - s_cur) / 45.0)
            queue_puff(wp, cl["size"][i], cl["sp"][i], cl_dk, cl_lt, (0.58, -0.78), al, cl["fx"][i], cl["fy"][i], fa, (0.0, -0.7), 1.32)

        # Brief dramatic cloud-deck punch-through bursts at t=8.38s & t=10.62s!
        for pt_t, pt_str in ((8.38, 0.65), (10.62, 0.45)):
            dt_p = t - pt_t
            if -0.25 < dt_p < 0.38:
                pf = math.exp(-(dt_p / 0.16) ** 2) * pt_str
                for k in range(10):
                    ka = k * (math.tau / 10.0) + pt_t
                    wp = mid_r + axis * (-dt_p * 110.0) + (math.cos(ka) * rx_r + math.sin(ka) * ry_r) * (8.5 + k * 1.4)
                    queue_puff(wp, 15.0 + (k % 3) * 5.0, k % 6, cl_dk * 1.15, cl_lt, (0.58, -0.78), pf * 0.72, k % 2 == 0, False, 0.35 * pf)

        # Turbulent torn white mist wisps peeling directly off the vapor cone trailing lip!
        if vc_int > 0.08:
            spread = clamp(1.08 / max(mach, 0.88), 0.58, 1.18)
            r_lip = 2.5 + 8.8 * spread
            for k in range(18):
                ka = k * (math.tau / 18.0) + t * 2.4
                age = (t * 4.8 + k / 18.0) % 1.0
                wp = axis * (35.5 - age * 22.0) + (math.cos(ka) * rx_r + math.sin(ka) * ry_r) * (r_lip * (0.85 + age * 0.42))
                queue_puff(wp, 2.2 + age * 3.8, k % 6, np.array([168.0, 204.0, 242.0], dtype=np.float32), cl_lt, (0.58, -0.78), 0.42 * vc_int * (1.0 - age), k % 2 == 0, False)

        # Supersonic slipstream exhaust contrail rushing aft
        for k in range(18):
            kf = k / 17.0
            wp = nozzle_p - axis * (18.0 + kf * 68.0) + rx_r * (math.sin(k * 2.1 + t * 28.0) * (1.0 + kf * 3.0))
            queue_puff(wp, 3.0 + kf * 7.2, k % 6, np.array([132.0, 158.0, 206.0], dtype=np.float32), cl_lt, (0.58, -0.78), 0.56 * (1.0 - kf * 0.55), k % 2 == 1, False, 1.2 * math.exp(-kf * 3.6))

        # High-speed aerodynamic streak lines parallel to velocity vector
        sr = parts["streaks"]
        for i in range(len(sr["x"])):
            sa = (t * 3.8 + sr["phase"][i]) % 1.0
            s_pos = lerp(110.0, -70.0, sa)
            p0 = axis * s_pos + rx_r * sr["x"][i] + ry_r * sr["y"][i]
            p1 = p0 - axis * sr["len"][i]
            emit_line_world(prims, cam, p0, p1, rgba_i((220, 238, 255), 72.0 * (0.4 + 0.6 * vc_int)), 0.08, 1.0)

    # =======================================================================
    # SHOT 5 (11.4s - 15.0s): Clean Stage Separation into Deep Stratosphere
    # =======================================================================
    else:
        u = (t - 11.4) / 3.6
        cam_label = "CAM-05 // ORBITAL STRATOSPHERE"
        mission_s = lerp(152.0, 168.0, u)
        alt_km = lerp(68.4, 98.6, u)
        vel_ms = lerp(2110.0, 2490.0, u)
        mach = vel_ms / 295.0

        t_meco, t_sep, t_ses = 12.00, 12.25, 13.15
        if t < t_meco:
            phase_label = "STAGE 1 BURN // HIGH ALT"
        elif t < t_sep:
            phase_label = "MECO // ZERO THRUST"
        elif t < t_ses:
            phase_label = "STAGE SEPARATION NOMINAL"
        else:
            phase_label = "SES-1 // ORBITAL INSERTION"

        base_pitch = 64.0 + 4.0 * u
        base_frame = make_rocket_frame(np.zeros(3), base_pitch, 0.0)
        base_axis = base_frame[3]
        mid_join = base_axis * 35.6

        # Stage 1 & Stage 2 clean separation physics
        if t < t_sep:
            s1_pos = np.zeros(3)
            s1_pitch = base_pitch
            s2_pos = base_axis * 35.6
            grid_dep = 0.0
            sep_flag = False
        else:
            dt = t - t_sep
            dt_ses = max(0.0, t - t_ses)
            s1_off = -3.4 * dt - 0.45 * (dt ** 2)
            s1_pos = base_axis * s1_off + np.array([0.0, 0.0, -0.42 * (dt ** 2)])
            s1_pitch = base_pitch - 17.5 * smoothstep(dt / 2.65)
            s2_off = 1.45 * dt + 2.35 * (dt_ses ** 1.82)
            s2_pos = base_axis * (35.6 + s2_off)
            grid_dep = smoothstep((dt - 0.18) / 0.85)
            sep_flag = True

        s1_frame = make_rocket_frame(s1_pos, s1_pitch, 0.12 * max(0.0, t - t_sep))
        s2_frame = make_rocket_frame(s2_pos, base_pitch, 0.0)

        # Tiny residual hull vibration only during Stage 1 final burn -> silky zero-G after MECO!
        s1_burn = smoothstep((t_meco - t) / 0.08) if t < t_meco else 0.0
        s1_ember = math.exp(-max(0.0, t - t_meco) / 0.28) if t >= t_meco else 1.0
        s2_burn = smoothstep((t - t_ses) / 0.22) if t >= t_ses else 0.0
        s2_heat = smoothstep((t - t_ses) / 1.35) if t >= t_ses else 0.0
        sh = shake_vec(0.14 * s1_burn, 36.0)

        # Serene gliding telephoto tracking frame holding BOTH stages over curved Earth limb
        track_pt = 0.42 * frame_pt(s1_frame, 0, 0, 26.0) + 0.58 * frame_pt(s2_frame, 0, 0, 4.0)
        cam_dist = lerp(63.0, 82.0, smoothstep(u))
        cam_pos = track_pt + np.array([lerp(-6.0, 4.0, u), -cam_dist, lerp(8.0, 12.0, u)]) + sh
        cam_tgt = track_pt + np.array([0.0, 0.0, -4.5])
        cam = Camera(cam_pos, cam_tgt, fov_deg=44.0, roll_deg=-2.5)

        sun_dir = norm3(np.array([0.52, -0.42, 0.74]))
        sep_flash = math.exp(-((t - t_sep) / 0.11) ** 2) if abs(t - t_sep) < 0.4 else 0.0
        # Active illumination source: Stage 1 before MECO, sep flash, or Stage 2 SES-1 lighting retreating S1!
        if s2_burn > 0.02:
            p_pos = frame_pt(s2_frame, 0.0, 0.0, -5.2)
            p_col = np.array([245.0, 152.0, 196.0])
            p_pwr = s2_burn * 1.45
        elif sep_flash > 0.05:
            p_pos = mid_join
            p_col = np.array([255.0, 232.0, 185.0])
            p_pwr = sep_flash * 1.8
        else:
            p_pos = frame_pt(s1_frame, 0.0, 0.0, -5.0)
            p_col = np.array([240.0, 150.0, 185.0])
            p_pwr = s1_burn * 1.35

        light = {
            "sun_dir": sun_dir,
            "sun_col": np.array([1.28, 1.26, 1.24]),
            "amb_top": np.array([0.05, 0.09, 0.22]),
            "amb_bot": np.array([0.22, 0.42, 0.72]),  # Rich blue Earthshine from curved horizon below!
            "rim_col": np.array([150.0, 212.0, 255.0]),
            "plume_pos": p_pos,
            "plume_col": p_col,
            "plume_pwr": p_pwr,
            "plume_range": 420.0,
            "plume_soft": 22.0,
        }
        sky_lo, earth_circle = render_stratosphere_earth(sc, u, t)
        star_vis = 0.96
        rp_mid = cam.project_point(track_pt)
        split_z = rp_mid[2] if rp_mid else cam_dist

        render_stage1(prims, cam, s1_frame, light, soot=0.44, bell_glow=0.95 * s1_ember, grid_deploy=grid_dep, open_interstage=sep_flag)
        render_stage2(prims, cam, s2_frame, light, show_vac_bell=sep_flag, vac_heat=s2_heat)

        # Stage 1 final high-altitude vacuum plume before MECO
        if s1_burn > 0.01:
            render_plume(glow_buf, glow_spr, prims, cam, frame_pt(s1_frame, 0, 0, -2.2), s1_frame[3], s1_burn * 1.15, t, vac_mode=True)

        # Crisp pneumatic stage-separation ring flash!
        if sep_flash > 0.03:
            sp_p = cam.project_point(frame_pt(s1_frame, 0, 0, 35.6))
            if sp_p is not None:
                sr_px = cam.radius_px(7.5 * (1.4 - 0.4 * sep_flash), sp_p[2]) * 0.5
                stamp_glow(glow_buf, glow_spr, sp_p[0] * 0.5, sp_p[1] * 0.5, sr_px, sr_px, np.array([255.0, 236.0, 198.0], dtype=np.float32) * (1.85 * sep_flash))
                stamp_glow(glow_buf, glow_spr, sp_p[0] * 0.5, sp_p[1] * 0.5, sr_px * 3.8, 3.0, np.array([185.0, 224.0, 255.0], dtype=np.float32) * (0.9 * sep_flash))

        # Cold-gas nitrogen RCS thruster puffs firing cleanly from Stage 1's upper rim!
        for rt0, rdur, rdir in ((12.48, 0.34, 1.0), (13.08, 0.28, -1.0), (13.76, 0.36, 1.0)):
            if rt0 <= t <= rt0 + rdur:
                ru = (t - rt0) / rdur
                re = math.sin(math.pi * ru)
                jet_dir = norm3(s1_frame[1] * rdir + s1_frame[2] * 0.15)
                origin = frame_pt(s1_frame, rdir * 2.25, 0.0, 34.4)
                for jk in range(8):
                    jf = (jk + 0.4) / 8.0
                    jp = origin + jet_dir * (0.6 + jf * 13.5 * (0.4 + 0.6 * ru))
                    pr = cam.project_point(jp)
                    if pr is not None:
                        rp = cam.radius_px(0.55 + jf * 3.4, pr[2]) * 0.5
                        stamp_glow(glow_buf, glow_spr, pr[0] * 0.5, pr[1] * 0.5, rp, rp, np.array([138.0, 205.0, 255.0], dtype=np.float32) * (0.72 * re * (1.0 - jf * 0.72)))

        # Stage 2 SES-1 ethereal vacuum expansion plume + subtle flare!
        if s2_burn > 0.01:
            s2_noz = frame_pt(s2_frame, 0.0, 0.0, -3.7)
            render_plume(glow_buf, glow_spr, prims, cam, s2_noz, s2_frame[3], s2_burn * 1.12, t, vac_mode=True)
            sp_n = cam.project_point(s2_noz)
            if sp_n is not None:
                stamp_glow(glow_buf, glow_spr, sp_n[0] * 0.5, sp_n[1] * 0.5, 135.0 * s2_burn, 3.2, np.array([210.0, 175.0, 255.0], dtype=np.float32) * (0.55 * s2_burn))

    # =======================================================================
    # Layer Composition: Sky -> Stars -> Back Clouds -> 3D Meshes -> Front Clouds -> Bloom -> HUD
    # =======================================================================
    frame_f = upsample2x(sky_lo)
    if star_vis > 0.02:
        draw_stars(frame_f, sc, cam, star_vis, t, earth_circle)

    if vol_q:
        composite_vol_queue(vol_q, split_z, vol_b_rgb, vol_b_a, vol_f_rgb, vol_f_a, sprites)
        if float(vol_b_a.max()) > 0.002:
            ba_hi = upsample2x(vol_b_a)
            frame_f = upsample2x(vol_b_rgb) + frame_f * (1.0 - ba_hi[:, :, None])

    # Render depth-sorted 3D vector meshes & translucent vapor cone cleanly via Pillow
    base_u8 = np.ascontiguousarray(np.clip(frame_f, 0.0, 255.0).astype(np.uint8))
    img = Image.fromarray(base_u8)
    draw = ImageDraw.Draw(img, "RGBA")
    prims.sort(key=lambda p: p[0], reverse=True)
    for item in prims:
        kind = item[1]
        if kind == 0:
            draw.polygon(item[2], fill=item[3], outline=item[4])
        else:
            draw.line(item[2], fill=item[3], width=item[4])
    frame_f = np.asarray(img, dtype=np.float32)

    if vol_q and float(vol_f_a.max()) > 0.002:
        fa_hi = upsample2x(vol_f_a)
        frame_f = upsample2x(vol_f_rgb) + frame_f * (1.0 - fa_hi[:, :, None])

    final_u8 = apply_bloom_and_tonemap(frame_f, glow_buf, sc, fade_mul)
    out_img = Image.fromarray(final_u8)
    draw_hud_and_titles(out_img, t, fonts, cam_label, phase_label, mission_s, alt_km, vel_ms, mach, fade_mul)
    return np.ascontiguousarray(np.asarray(out_img, dtype=np.uint8)).tobytes()


def main() -> None:
    if not os.path.exists(FFMPEG_BIN):
        raise FileNotFoundError(f"Expected ffmpeg binary at {FFMPEG_BIN}")

    fonts = {
        "title": load_font(DISPLAY_FONTS, 36),
        "sub": load_font(MONO_FONTS, 13),
        "mono": load_font(MONO_FONTS, 13),
        "mono_b": load_font(MONO_FONTS, 13),
    }

    print(f"[AETHER-9] Building procedural cloud sprites & starfield...", file=sys.stderr)
    sc = SkyCache()
    sprites = build_puff_sprites(6, 64)
    glow_spr = build_glow_sprite(64)
    parts = build_scene_particles()

    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    wav_path = tmp_wav.name
    tmp_wav.close()

    try:
        print(f"[AETHER-9] Synthesizing stereo audio ({DURATION:.1f}s @ {SR} Hz)...", file=sys.stderr)
        synthesize_audio(wav_path)

        cmd = [
            FFMPEG_BIN,
            "-y",
            "-loglevel", "warning",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", wav_path,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-colorspace", "bt709",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ac", "2",
            "-ar", str(SR),
            "-t", f"{DURATION:.3f}",
            "-movflags", "+faststart",
            str(OUT_PATH),
        ]
        print(f"[AETHER-9] Piping {N_FRAMES} raw RGB24 frames ({W}x{H} @ {FPS}fps) -> {OUT_PATH}", file=sys.stderr)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for fi in range(N_FRAMES):
                proc.stdin.write(render_frame(fi, sc, sprites, glow_spr, parts, fonts))
                if (fi + 1) % 90 == 0 or fi == N_FRAMES - 1:
                    print(f"[AETHER-9] Rendered {fi + 1}/{N_FRAMES} frames ({(fi + 1) / FPS:.1f}s)", file=sys.stderr)
        finally:
            proc.stdin.close()
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"ffmpeg exited with status {rc}")
        print(f"[AETHER-9] Done: {OUT_PATH}", file=sys.stderr)
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


if __name__ == "__main__":
    main()
