#!/usr/bin/env python3
"""Calibre AG-01 Chrono-Optic — 20-Part Exploded Mechanical Disassembly & Reassembly.

Renders exactly 335 frames at 30 fps (1280x720, ~11.17s) directly into
``output.mp4`` (H.264 yuv420p + 48 kHz stereo AAC synthesized mechanical audio)
by piping raw RGB24 bytes to ``/opt/homebrew/bin/ffmpeg`` with zero PNG temp files.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Sequence, Tuple
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Global Specification
# ---------------------------------------------------------------------------
WIDTH = 1280
HEIGHT = 720
FPS = 30
TOTAL_FRAMES = 335
SAMPLE_RATE = 48000
ACTIVE_SAMPLES = (SAMPLE_RATE // FPS) * TOTAL_FRAMES  # 536,000 exact samples
PAD_SAMPLES = 4800  # trailing silence so -shortest clips cleanly at frame 335
OUTPUT_PATH = Path(__file__).resolve().parent / "output.mp4"

# Supersampled 3D + leader-line viewport (centered, covers assembly & elbows)
SS = 2
VP_X0 = 256
VP_Y0 = 12
VP_W = 768
VP_H = 696
CX_GLOBAL = WIDTH * 0.5
CY_GLOBAL = 366.0

RESAMPLE_HQ = getattr(Image, "Resampling", Image).LANCZOS

# Color Palette (RGB tuples)
COL_CYAN = (92, 225, 230)
COL_GOLD = (224, 182, 92)
COL_CHAMPAGNE = (220, 202, 146)
COL_COPPER = (206, 134, 94)
COL_BLUE = (62, 132, 232)
COL_RUBY = (214, 34, 96)
COL_CRIMSON = (232, 72, 85)
COL_SILVER = (182, 194, 208)
COL_TI = (146, 158, 174)
COL_GUNMETAL = (88, 98, 114)
COL_DLC = (42, 49, 60)
COL_RUBBER = (36, 41, 48)
COL_DIAL = (28, 35, 48)
COL_TEXT = (238, 243, 249)
COL_SUB = (132, 148, 168)
COL_EMERALD = (74, 222, 158)

# Precomputed 3-point studio lighting (unit vectors toward lights)
def _norm3(x: float, y: float, z: float) -> Tuple[float, float, float]:
    inv = 1.0 / math.sqrt(x * x + y * y + z * z + 1e-12)
    return (x * inv, y * inv, z * inv)


LIGHT_KEY = _norm3(-0.50, -0.58, 0.64)
LIGHT_FILL = _norm3(0.68, -0.26, 0.68)
LIGHT_RIM = _norm3(0.14, 0.84, 0.52)

# Precomputed unit circles for fast geometry generation
_CIRCLE_CACHE: Dict[int, List[Tuple[float, float]]] = {}


def unit_circle(n: int) -> List[Tuple[float, float]]:
    pts = _CIRCLE_CACHE.get(n)
    if pts is None:
        step = (2.0 * math.pi) / n
        pts = [(math.cos(i * step), math.sin(i * step)) for i in range(n)]
        _CIRCLE_CACHE[n] = pts
    return pts


def clamp_u8(v: float) -> int:
    iv = int(v + 0.5)
    return 0 if iv < 0 else (255 if iv > 255 else iv)


def rgba(rgb: Tuple[float, float, float], a: int = 255) -> Tuple[int, int, int, int]:
    return (clamp_u8(rgb[0]), clamp_u8(rgb[1]), clamp_u8(rgb[2]), clamp_u8(a))


def blend_rgb(
    c0: Tuple[float, float, float], c1: Tuple[float, float, float], t: float
) -> Tuple[float, float, float]:
    s = 1.0 - t
    return (c0[0] * s + c1[0] * t, c0[1] * s + c1[1] * t, c0[2] * s + c1[2] * t)


# ---------------------------------------------------------------------------
# Easing & Camera Math
# ---------------------------------------------------------------------------
def smootherstep(t: float) -> float:
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def ease_explode(t: float) -> float:
    """Crisp servo-driven outward glide with subtle damped arrest."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    u = 1.0 - t
    base = 1.0 - u * u * u * u
    settle = math.sin(t * math.pi * 1.5) * 0.022 * (1.0 - t) * t * 4.0
    return base + settle


def ease_lock_in(t: float) -> float:
    """Accelerating mechanical pull-in with tight detent snap at end."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    if t < 0.88:
        u = t / 0.88
        return 1.014 * (u * u * (2.2 - 1.2 * u))
    u = (t - 0.88) / 0.12
    return 1.0 + 0.014 * math.cos(u * math.pi * 0.5) * (1.0 - u)


def catmull_rom(keys: Sequence[Tuple[float, float]], x: float) -> float:
    if x <= keys[0][0]:
        return keys[0][1]
    if x >= keys[-1][0]:
        return keys[-1][1]
    i = 0
    while i < len(keys) - 2 and keys[i + 1][0] < x:
        i += 1
    x0, y0 = keys[max(0, i - 1)]
    x1, y1 = keys[i]
    x2, y2 = keys[i + 1]
    x3, y3 = keys[min(len(keys) - 1, i + 2)]
    span = max(1e-6, x2 - x1)
    t = (x - x1) / span
    m1 = (y2 - y0) / max(1e-6, x2 - x0) * span if i > 0 else (y2 - y1)
    m2 = (y3 - y1) / max(1e-6, x3 - x1) * span if i < len(keys) - 2 else (y2 - y1)
    t2 = t * t
    t3 = t2 * t
    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * y1
        + (t3 - 2.0 * t2 + t) * m1
        + (-2.0 * t3 + 3.0 * t2) * y2
        + (t3 - t2) * m2
    )


YAW_KEYS = [
    (0.0, -34.0),
    (28.0, -14.0),
    (72.0, 4.0),
    (116.0, 14.0),
    (144.0, 24.0),
    (184.0, -23.0),
    (217.0, -9.0),
    (260.0, -4.0),
    (302.0, -22.0),
    (334.0, -34.0),
]

PITCH_KEYS = [
    (0.0, 35.0),
    (28.0, 34.0),
    (72.0, 29.0),
    (116.0, 26.0),
    (144.0, 21.5),
    (184.0, 30.5),
    (217.0, 26.0),
    (260.0, 30.0),
    (302.0, 34.5),
    (334.0, 35.0),
]


class OrthoCamera:
    """Right-handed 3D orthographic/isometric camera mapped to the 2x viewport."""

    __slots__ = (
        "yaw_deg", "pitch_deg", "scale", "cx_vp", "cy_vp",
        "rx", "ry", "rz", "ux", "uy", "uz", "fx", "fy", "fz",
    )

    def __init__(self, frame_f: float) -> None:
        self.yaw_deg = catmull_rom(YAW_KEYS, frame_f)
        self.pitch_deg = catmull_rom(PITCH_KEYS, frame_f)
        if frame_f < 28.0:
            s = 1.98 - 0.02 * smootherstep(frame_f / 28.0)
            cy_off = 6.0
        elif frame_f < 116.0:
            u = smootherstep((frame_f - 28.0) / 88.0)
            s = 1.96 + (1.21 - 1.96) * u
            cy_off = 6.0 - 4.0 * u
        elif frame_f < 217.0:
            u = (frame_f - 116.0) / 101.0
            s = 1.21 + 0.036 * math.sin(u * math.pi)
            cy_off = 2.0
        elif frame_f < 302.0:
            u = smootherstep((frame_f - 217.0) / 85.0)
            s = 1.21 + (1.98 - 1.21) * u
            cy_off = 2.0 + 4.0 * u
        else:
            s = 1.98
            cy_off = 6.0

        self.scale = s * SS
        self.cx_vp = (CX_GLOBAL - VP_X0) * SS
        self.cy_vp = (CY_GLOBAL + cy_off - VP_Y0) * SS

        yr = math.radians(self.yaw_deg)
        pr = math.radians(self.pitch_deg)
        cy, sy = math.cos(yr), math.sin(yr)
        cp, sp = math.cos(pr), math.sin(pr)

        self.rx, self.ry, self.rz = cy, sy, 0.0
        self.ux, self.uy, self.uz = -sy * sp, cy * sp, cp
        self.fx, self.fy, self.fz = sy * cp, -cy * cp, sp

    def proj(self, x: float, y: float, z: float) -> Tuple[float, float]:
        sx = self.cx_vp + self.scale * (x * self.rx + y * self.ry)
        sy = self.cy_vp - self.scale * (x * self.ux + y * self.uy + z * self.uz)
        return (sx, sy)

    def proj_global(self, x: float, y: float, z: float) -> Tuple[float, float]:
        sx, sy = self.proj(x, y, z)
        return (sx / SS + VP_X0, sy / SS + VP_Y0)

    def depth(self, x: float, y: float, z: float) -> float:
        return x * self.fx + y * self.fy + z * self.fz

    def shade(
        self,
        base: Tuple[float, float, float],
        nx: float,
        ny: float,
        nz: float,
        metallic: float = 0.82,
        spec_pow: float = 18.0,
        spec_int: float = 0.62,
        alpha: int = 255,
    ) -> Tuple[int, int, int, int]:
        d1 = max(0.0, nx * LIGHT_KEY[0] + ny * LIGHT_KEY[1] + nz * LIGHT_KEY[2])
        d2 = max(0.0, nx * LIGHT_FILL[0] + ny * LIGHT_FILL[1] + nz * LIGHT_FILL[2])
        d3 = max(0.0, nx * LIGHT_RIM[0] + ny * LIGHT_RIM[1] + nz * LIGHT_RIM[2])

        # Blinn-Phong specular from key light
        hx = LIGHT_KEY[0] + self.fx
        hy = LIGHT_KEY[1] + self.fy
        hz = LIGHT_KEY[2] + self.fz
        h_inv = 1.0 / math.sqrt(hx * hx + hy * hy + hz * hz + 1e-12)
        ndh = max(0.0, (nx * hx + ny * hy + nz * hz) * h_inv)
        sp1 = (ndh ** spec_pow) * spec_int

        # Soft fill specular
        hx2 = LIGHT_FILL[0] + self.fx
        hy2 = LIGHT_FILL[1] + self.fy
        hz2 = LIGHT_FILL[2] + self.fz
        h2_inv = 1.0 / math.sqrt(hx2 * hx2 + hy2 * hy2 + hz2 * hz2 + 1e-12)
        ndh2 = max(0.0, (nx * hx2 + ny * hy2 + nz * hz2) * h2_inv)
        sp2 = (ndh2 ** (spec_pow * 0.6)) * (spec_int * 0.28)

        diff_r = 0.21 + 0.78 * d1 * 1.04 + 0.30 * d2 * 0.85 + 0.24 * d3 * 0.78
        diff_g = 0.23 + 0.78 * d1 * 1.01 + 0.30 * d2 * 0.96 + 0.24 * d3 * 0.98
        diff_b = 0.27 + 0.78 * d1 * 0.95 + 0.30 * d2 * 1.15 + 0.24 * d3 * 1.22

        sr = base[0] * metallic + 255.0 * (1.0 - metallic)
        sg = base[1] * metallic + 255.0 * (1.0 - metallic)
        sb = base[2] * metallic + 255.0 * (1.0 - metallic)

        spec = sp1 + sp2
        r = base[0] * diff_r + sr * spec * 1.02 + 255.0 * sp1 * 0.28
        g = base[1] * diff_g + sg * spec * 1.00 + 255.0 * sp1 * 0.28
        b = base[2] * diff_b + sb * spec * 0.98 + 255.0 * sp1 * 0.30
        return rgba((r, g, b), alpha)


# ---------------------------------------------------------------------------
# 20 Distinct Mechanical / Optical Parts Manifest
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PartSpec:
    code: str
    name: str
    sub: str
    side: str          # "L" or "R"
    slot: int          # 0..9 top-to-bottom within column
    order: int         # 0..19 disassembly cascade index
    group: int         # 0..4 showcase subsystem group
    sound: str         # acoustic material class
    accent: Tuple[int, int, int]
    apos: Tuple[float, float, float]  # assembled (x, y, z0)
    epos: Tuple[float, float, float]  # exploded (x, y, z0)
    height: float      # nominal thickness along Z
    exp_start: float
    exp_dur: float
    ret_start: float
    ret_dur: float


SUBSYSTEMS = [
    ("OPTICS & SEAL", COL_CYAN),
    ("BEZEL & DIAL", COL_CRIMSON),
    ("ESCAPEMENT", COL_GOLD),
    ("GEAR & POWER", COL_COPPER),
    ("CHASSIS & I/O", COL_SILVER),
]

_RAW_PARTS = [
    # code, name, sub, side, slot, order, grp, sound, accent, apos, epos, h
    ("01", "SAPPHIRE CRYSTAL",      "AR-COATED CORUNDUM",  "L", 0, 2,  0, "glass",    COL_CYAN,      (0.0, 0.0, 33.6),     (0.0, 0.0, 206.0),     4.0),
    ("02", "BEZEL GASKET",          "VITON SEAL O-RING",   "R", 0, 3,  0, "rubber",   COL_CYAN,      (0.0, 0.0, 31.4),     (0.0, 0.0, 182.0),     2.2),
    ("03", "TACHYMETER BEZEL",      "DLC GRADE-5 TI",      "L", 1, 4,  1, "bezel",    COL_CRIMSON,   (0.0, 0.0, 23.4),     (0.0, 0.0, 152.0),     8.0),
    ("04", "OPTICAL APERTURE RING", "7-BLADE IRIS",        "R", 1, 5,  0, "iris",     COL_CYAN,      (0.0, 0.0, 20.2),     (0.0, 0.0, 126.0),     3.2),
    ("05", "HAND SET",              "HEAT-BLUED STEEL",    "L", 2, 7,  1, "titanium", COL_BLUE,      (0.0, 0.0, 16.5),     (0.0, 0.0, 101.0),     3.5),
    ("06", "CHAPTER & DIAL PLATE",  "OPEN-HEART SLATE",    "R", 2, 8,  1, "titanium", COL_GOLD,      (0.0, 0.0, 13.2),     (0.0, 0.0, 76.0),      3.0),
    ("07", "RETAINING SCREWS",      "M1.2 BLUED (x4)",     "L", 3, 10, 1, "screw",    COL_BLUE,      (0.0, 0.0, 10.0),     (0.0, 0.0, 54.0),      3.2),
    ("08", "GEAR TRAIN BRIDGE",     "RHODIUM GENEVA",      "L", 4, 11, 2, "titanium", COL_SILVER,    (0.0, 0.0, 6.5),      (-24.0, 8.0, 36.0),    3.6),
    ("09", "BALANCE WHEEL",         "FREE-SPRUNG 18K AU",  "R", 3, 13, 2, "brass",    COL_GOLD,      (44.0, 10.0, 2.5),    (96.0, 38.0, 21.0),    3.6),
    ("10", "ANCHOR ESCAPEMENT",     "SWISS LEVER · RUBY",  "R", 4, 14, 2, "brass",    COL_RUBY,      (34.0, 26.0, 0.5),    (74.0, 46.0, 4.0),     2.2),
    ("11", "ESCAPE WHEEL",          "15T CLUB-TOOTH",      "R", 5, 15, 2, "brass",    COL_CHAMPAGNE, (18.0, 38.0, -3.5),   (44.0, 68.0, -11.0),   3.2),
    ("12", "CENTER WHEEL",          "44T SATIN BRASS",     "L", 7, 16, 3, "brass",    COL_GOLD,      (0.0, 0.0, -3.5),     (0.0, 0.0, -27.0),     3.6),
    ("13", "THIRD & FOURTH GEARS",  "DUAL ROSE BRASS",     "L", 5, 17, 3, "brass",    COL_COPPER,    (-34.0, 24.0, -5.5),  (-82.0, 48.0, -17.0),  5.2),
    ("14", "MAINSPRING BARREL",     "72H COILED DRUM",     "L", 8, 18, 3, "brass",    COL_GOLD,      (-34.0, -22.0, -7.0), (-84.0, -46.0, -55.0), 8.2),
    ("15", "RATCHET & CLICK WHEEL", "SUNBURST 316L",       "L", 6, 12, 3, "bezel",    COL_SILVER,    (-34.0, -22.0, 1.4),  (-84.0, -46.0, 17.0),  3.6),
    ("16", "CROWN & WINDING STEM",  "FLUTED SCREW-DOWN",   "R", 6, 0,  4, "screw",    COL_CRIMSON,   (115.0, 0.0, 3.0),    (186.0, 0.0, -4.0),    4.0),
    ("17", "CHRONO PUSHER",         "COIL-SPRING PISTON",  "R", 7, 1,  4, "spring",   COL_CRIMSON,   (98.0, -61.2, 3.0),   (156.0, -97.5, -16.0), 4.0),
    ("18", "MAINPLATE CHASSIS",     "PERLAGE TITANIUM",    "R", 8, 19, 4, "titanium", COL_SILVER,    (0.0, 0.0, -14.0),    (0.0, 0.0, -88.0),     7.2),
    ("19", "CASE MIDDLE RING",      "CNC GRADE-5 TI",      "L", 9, 9,  4, "titanium", COL_TI,        (0.0, 0.0, -14.0),    (0.0, 0.0, -150.0),    34.0),
    ("20", "EXHIBITION CASEBACK",   "6-NOTCH SAPPHIRE",    "R", 9, 6,  0, "screw",    COL_CYAN,      (0.0, 0.0, -21.0),    (0.0, 0.0, -191.0),    7.0),
]

PARTS: List[PartSpec] = []
for _row in _RAW_PARTS:
    _ord = _row[5]
    _exp_s = 28.0 + _ord * 3.4
    _exp_d = 23.0
    _ret_s = 217.0 + (19 - _ord) * 3.3
    _ret_d = 22.0
    PARTS.append(PartSpec(*_row, exp_start=_exp_s, exp_dur=_exp_d, ret_start=_ret_s, ret_dur=_ret_d))

PARTS_BY_CODE: Dict[str, PartSpec] = {p.code: p for p in PARTS}


def part_factor(p: PartSpec, f: float) -> float:
    if f <= p.exp_start:
        return 0.0
    if f < p.exp_start + p.exp_dur:
        return ease_explode((f - p.exp_start) / p.exp_dur)
    if f <= p.ret_start:
        return 1.0
    if f < p.ret_start + p.ret_dur:
        return max(0.0, 1.0 - ease_lock_in((f - p.ret_start) / p.ret_dur))
    return 0.0


def part_label_alpha(p: PartSpec, f: float) -> float:
    in_s = p.exp_start + p.exp_dur * 0.45
    in_e = p.exp_start + p.exp_dur * 0.98
    out_s = p.ret_start - 4.0
    out_e = p.ret_start + p.ret_dur * 0.48
    if f <= in_s or f >= out_e:
        return 0.0
    if f < in_e:
        return smootherstep((f - in_s) / (in_e - in_s))
    if f > out_s:
        return 1.0 - smootherstep((f - out_s) / (out_e - out_s))
    return 1.0


def part_pos(p: PartSpec, f: float) -> Tuple[float, float, float, float]:
    e = part_factor(p, f)
    # Subtle phased harmonic micro-float strictly during full showcase hold
    float_env = 0.0
    if 108.0 < f < 224.0:
        a = smootherstep((f - 108.0) / 16.0)
        b = 1.0 - smootherstep((f - 208.0) / 16.0)
        float_env = a * b * e
    dz_float = math.sin(f * 0.075 + p.order * 0.58) * 1.35 * float_env
    x = p.apos[0] + (p.epos[0] - p.apos[0]) * e
    y = p.apos[1] + (p.epos[1] - p.apos[1]) * e
    z = p.apos[2] + (p.epos[2] - p.apos[2]) * e + dz_float
    return (x, y, z, e)


# ---------------------------------------------------------------------------
# macOS Font Loader
# ---------------------------------------------------------------------------
def load_font(candidates: Sequence[Tuple[str, Optional[str]]], size: int) -> ImageFont.FreeTypeFont:
    for path_str, want_style in candidates:
        p = Path(path_str)
        if not p.exists():
            continue
        if path_str.endswith(".ttc") and want_style:
            ws = want_style.lower()
            for idx in range(14):
                try:
                    f = ImageFont.truetype(path_str, size, index=idx)
                    _, style = f.getname()
                    if ws in style.lower():
                        return f
                except OSError:
                    break
        try:
            return ImageFont.truetype(path_str, size)
        except OSError:
            continue
    return ImageFont.load_default()  # type: ignore[return-value]


def load_font_pack() -> Dict[str, ImageFont.FreeTypeFont]:
    bold_sans = [
        ("/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf", None),
        ("/System/Library/Fonts/Avenir Next.ttc", "Demi Bold"),
        ("/System/Library/Fonts/Avenir Next.ttc", "Bold"),
        ("/System/Library/Fonts/HelveticaNeue.ttc", "Bold"),
        ("/System/Library/Fonts/Helvetica.ttc", "Bold"),
        ("/System/Library/Fonts/SFNS.ttf", None),
        ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", None),
    ]
    med_sans = [
        ("/System/Library/Fonts/Avenir Next.ttc", "Medium"),
        ("/System/Library/Fonts/HelveticaNeue.ttc", "Medium"),
        ("/System/Library/Fonts/SFNS.ttf", None),
        ("/System/Library/Fonts/Helvetica.ttc", "Regular"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", None),
    ]
    mono_reg = [
        ("/System/Library/Fonts/SFNSMono.ttf", None),
        ("/System/Library/Fonts/Menlo.ttc", "Regular"),
        ("/System/Library/Fonts/Supplemental/Courier New.ttf", None),
    ]
    mono_bold = [
        ("/System/Library/Fonts/Menlo.ttc", "Bold"),
        ("/System/Library/Fonts/SFNSMono.ttf", None),
        ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", None),
    ]
    return {
        "title": load_font(bold_sans, 21),
        "subtitle": load_font(mono_reg, 10),
        "status": load_font(mono_bold, 11),
        "label": load_font(bold_sans, 12),
        "code": load_font(mono_bold, 10),
        "sub": load_font(mono_reg, 9),
        "hud": load_font(mono_reg, 10),
        "hud_b": load_font(mono_bold, 10),
        "tiny": load_font(mono_reg, 9),
        "dial": load_font(bold_sans, 14),
    }


def draw_text_aligned(
    draw: ImageDraw.ImageDraw,
    x: float,
    cy: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int, int],
    align: str = "left",
) -> Tuple[float, float]:
    x0, y0, x1, y1 = draw.textbbox((0, 0), text, font=font)
    w = x1 - x0
    if align == "right":
        px = x - w - x0
    elif align == "center":
        px = x - (x0 + x1) * 0.5
    else:
        px = x - x0
    py = cy - (y0 + y1) * 0.5
    draw.text((px, py), text, font=font, fill=fill)
    return (w, y1 - y0)


# ---------------------------------------------------------------------------
# Compositing & Vectorized Studio Background
# ---------------------------------------------------------------------------
def safe_alpha_composite(dst: Image.Image, src: Image.Image, ox: int, oy: int) -> None:
    dw, dh = dst.size
    sw, sh = src.size
    x0 = max(0, ox)
    y0 = max(0, oy)
    x1 = min(dw, ox + sw)
    y1 = min(dh, oy + sh)
    if x0 >= x1 or y0 >= y1:
        return
    sx = x0 - ox
    sy = y0 - oy
    cw = x1 - x0
    ch = y1 - y0
    patch = src if (sx == 0 and sy == 0 and cw == sw and ch == sh) else src.crop((sx, sy, sx + cw, sy + ch))
    dst.alpha_composite(patch, dest=(x0, y0))


def build_background_rgb() -> np.ndarray:
    """Precompute high-craft obsidian aerospace-horology studio backdrop (H,W,3) float32."""
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    nx = (xx - WIDTH * 0.5) / (WIDTH * 0.5)
    ny = (yy - HEIGHT * 0.50) / (HEIGHT * 0.5)

    r_center = np.sqrt((nx * 1.15) ** 2 + (ny * 0.92) ** 2)
    glow = np.exp(-r_center * r_center * 2.15)
    top_light = np.exp(-((nx + 0.18) ** 2 * 1.6 + (ny + 0.95) ** 2 * 1.4)) * 0.42
    cyan_wash = np.exp(-((nx - 0.0) ** 2 * 3.8 + (ny - 0.05) ** 2 * 1.2)) * 0.24

    c_edge = np.array([9.0, 12.0, 18.0], dtype=np.float32)
    c_mid = np.array([25.0, 34.0, 48.0], dtype=np.float32)
    c_warm = np.array([38.0, 44.0, 56.0], dtype=np.float32)
    c_cyan = np.array([22.0, 58.0, 74.0], dtype=np.float32)

    bg = (
        c_edge[None, None, :]
        + glow[:, :, None] * (c_mid - c_edge)[None, None, :]
        + top_light[:, :, None] * c_warm[None, None, :]
        + cyan_wash[:, :, None] * c_cyan[None, None, :]
    )

    # Subtle technical drafting grid & fine dot matrix
    gx = (xx % 32.0) == 0.0
    gy = (yy % 32.0) == 0.0
    grid_mask = np.where(gx | gy, 1.0, 0.0).astype(np.float32)
    dot_mask = np.where(gx & gy, 1.0, 0.0).astype(np.float32)
    grid_fade = np.clip(1.0 - r_center * 0.72, 0.08, 1.0)
    bg += (grid_mask * grid_fade * 2.6)[:, :, None] * np.array([0.65, 0.85, 1.1], dtype=np.float32)[None, None, :]
    bg += (dot_mask * grid_fade * 10.5)[:, :, None] * np.array([0.75, 1.0, 1.18], dtype=np.float32)[None, None, :]

    # Ultra-fine side column drafting border tint
    side_mask = np.where((xx < 268.0) | (xx > WIDTH - 268.0), 1.0, 0.0).astype(np.float32)
    bg *= (1.0 - side_mask * 0.14)[:, :, None]

    # Radial vignette
    vig = np.clip(1.06 - 0.36 * (nx * nx * 0.75 + ny * ny * 0.95), 0.55, 1.0)
    bg *= vig[:, :, None]

    # Subtle deterministic studio film grain
    rng = np.random.default_rng(42)
    grain = rng.normal(0.0, 1.15, size=(HEIGHT, WIDTH)).astype(np.float32)
    bg += grain[:, :, None]
    return np.clip(bg, 0.0, 255.0)


# ---------------------------------------------------------------------------
# 3D Procedural Solid & Mechanical Primitives
# ---------------------------------------------------------------------------
def draw_ring_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r_in: float,
    r_out: float,
    base_rgb: Tuple[float, float, float],
    n_seg: int = 48,
    metallic: float = 0.85,
    spec_pow: float = 20.0,
    spec_int: float = 0.65,
    top_rgb: Optional[Tuple[float, float, float]] = None,
    sunburst: bool = False,
    bevel: float = 0.0,
    knurl_n: int = 0,
    knurl_amp: float = 0.0,
    rot: float = 0.0,
    half: str = "all",
    rim_highlight: bool = True,
    alpha: int = 255,
) -> None:
    """Draw a shaded 3D solid disc or hollow annular cylinder with optional bevel/knurl."""
    t_rgb = top_rgb if top_rgb is not None else base_rgb
    cr, sr = math.cos(rot), math.sin(rot)
    uc = unit_circle(n_seg)
    r_top_out = max(r_in + 0.5, r_out - bevel)
    z_bev = z1 - bevel if bevel > 0.0 else z1

    # Compute perimeter directions and radii
    dirs: List[Tuple[float, float]] = []
    ro_list: List[float] = []
    for i in range(n_seg):
        ux0, uy0 = uc[i]
        ux = ux0 * cr - uy0 * sr
        uy = ux0 * sr + uy0 * cr
        dirs.append((ux, uy))
        if knurl_n > 0:
            ang = i * (2.0 * math.pi / n_seg)
            ro_list.append(r_out + knurl_amp * (1.0 if (int(ang * knurl_n / math.pi) & 1) == 0 else -1.0))
        else:
            ro_list.append(r_out)

    # 1. Inner wall (visible when -u · cam_xy > 0, i.e., back half of hollow ring)
    if r_in > 0.2 and half in ("all", "back"):
        inner_quads: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
        for i in range(n_seg):
            j = (i + 1) % n_seg
            ux0, uy0 = dirs[i]
            ux1, uy1 = dirs[j]
            mx, my = ux0 + ux1, uy0 + uy1
            ml = math.hypot(mx, my) + 1e-12
            nx, ny = -mx / ml, -my / ml
            if nx * cam.fx + ny * cam.fy > -0.02:
                x0, y0 = cx + r_in * ux0, cy + r_in * uy0
                x1, y1 = cx + r_in * ux1, cy + r_in * uy1
                col = cam.shade(
                    (base_rgb[0] * 0.78, base_rgb[1] * 0.78, base_rgb[2] * 0.78),
                    nx, ny, -0.08, metallic=metallic, spec_pow=spec_pow * 0.7,
                    spec_int=spec_int * 0.5, alpha=alpha,
                )
                d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
                pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                       cam.proj(x1, y1, z1), cam.proj(x0, y0, z1)]
                inner_quads.append((d, pts, col))
        inner_quads.sort(key=lambda q: q[0])
        for _, pts, col in inner_quads:
            draw.polygon(pts, fill=col, outline=col)

    # 2. Outer wall (visible when u · cam_xy > 0, i.e., front half)
    if half in ("all", "front"):
        outer_quads: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
        for i in range(n_seg):
            j = (i + 1) % n_seg
            ux0, uy0 = dirs[i]
            ux1, uy1 = dirs[j]
            r0, r1 = ro_list[i], ro_list[j]
            x0, y0 = cx + r0 * ux0, cy + r0 * uy0
            x1, y1 = cx + r1 * ux1, cy + r1 * uy1
            dx, dy = x1 - x0, y1 - y0
            dl = math.hypot(dx, dy) + 1e-12
            nx, ny = dy / dl, -dx / dl
            if nx * cam.fx + ny * cam.fy > -0.03:
                col = cam.shade(base_rgb, nx, ny, 0.0, metallic=metallic,
                                spec_pow=spec_pow, spec_int=spec_int, alpha=alpha)
                d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z_bev) * 0.5)
                pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                       cam.proj(x1, y1, z_bev), cam.proj(x0, y0, z_bev)]
                outer_quads.append((d, pts, col))
        outer_quads.sort(key=lambda q: q[0])
        for _, pts, col in outer_quads:
            draw.polygon(pts, fill=col, outline=col)

    # 3. Top cap (solid or annular; can be split back/front for hollow housing)
    if r_in <= 0.2:
        if half in ("all", "front"):
            if sunburst:
                pc = cam.proj(cx, cy, z1)
                for i in range(n_seg):
                    j = (i + 1) % n_seg
                    ux0, uy0 = dirs[i]
                    ux1, uy1 = dirs[j]
                    ang = math.atan2(uy0 + uy1, ux0 + ux1)
                    aniso = 0.80 + 0.30 * (math.cos(2.0 * (ang + 0.55)) ** 2)
                    c_mod = (t_rgb[0] * aniso, t_rgb[1] * aniso, t_rgb[2] * aniso)
                    col = cam.shade(c_mod, 0.0, 0.0, 1.0, metallic=metallic,
                                    spec_pow=spec_pow, spec_int=spec_int * 0.45, alpha=alpha)
                    pts = [pc, cam.proj(cx + r_top_out * ux0, cy + r_top_out * uy0, z1),
                           cam.proj(cx + r_top_out * ux1, cy + r_top_out * uy1, z1)]
                    draw.polygon(pts, fill=col, outline=col)
            else:
                col = cam.shade(t_rgb, 0.0, 0.0, 1.0, metallic=metallic,
                                spec_pow=spec_pow, spec_int=spec_int * 0.38, alpha=alpha)
                pts = [cam.proj(cx + r_top_out * ux, cy + r_top_out * uy, z1) for ux, uy in dirs]
                draw.polygon(pts, fill=col)
    else:
        for i in range(n_seg):
            j = (i + 1) % n_seg
            ux0, uy0 = dirs[i]
            ux1, uy1 = dirs[j]
            mx, my = (ux0 + ux1) * 0.5, (uy0 + uy1) * 0.5
            is_front = (mx * cam.fx + my * cam.fy) >= 0.0
            if half == "back" and is_front:
                continue
            if half == "front" and not is_front:
                continue
            if sunburst:
                ang = math.atan2(my, mx)
                aniso = 0.80 + 0.28 * (math.cos(2.0 * (ang + 0.55)) ** 2)
                c_mod = (t_rgb[0] * aniso, t_rgb[1] * aniso, t_rgb[2] * aniso)
            else:
                c_mod = t_rgb
            col = cam.shade(c_mod, 0.0, 0.0, 1.0, metallic=metallic,
                            spec_pow=spec_pow, spec_int=spec_int * 0.42, alpha=alpha)
            pts = [
                cam.proj(cx + r_in * ux0, cy + r_in * uy0, z1),
                cam.proj(cx + r_top_out * ux0, cy + r_top_out * uy0, z1),
                cam.proj(cx + r_top_out * ux1, cy + r_top_out * uy1, z1),
                cam.proj(cx + r_in * ux1, cy + r_in * uy1, z1),
            ]
            draw.polygon(pts, fill=col, outline=col)

    # 4. Outer chamfer bevel
    if bevel > 0.0:
        for i in range(n_seg):
            j = (i + 1) % n_seg
            ux0, uy0 = dirs[i]
            ux1, uy1 = dirs[j]
            mx, my = ux0 + ux1, uy0 + uy1
            ml = math.hypot(mx, my) + 1e-12
            is_front = (mx * cam.fx + my * cam.fy) >= 0.0
            if half == "back" and is_front:
                continue
            if half == "front" and not is_front:
                continue
            nx, ny, nz = (mx / ml) * 0.707, (my / ml) * 0.707, 0.707
            if nx * cam.fx + ny * cam.fy + nz * cam.fz > 0.0:
                r0, r1 = ro_list[i], ro_list[j]
                col = cam.shade(blend_rgb(base_rgb, (255.0, 255.0, 255.0), 0.16),
                                nx, ny, nz, metallic=metallic,
                                spec_pow=spec_pow * 1.4, spec_int=spec_int * 1.15, alpha=alpha)
                pts = [
                    cam.proj(cx + r0 * ux0, cy + r0 * uy0, z_bev),
                    cam.proj(cx + r1 * ux1, cy + r1 * uy1, z_bev),
                    cam.proj(cx + r_top_out * ux1, cy + r_top_out * uy1, z1),
                    cam.proj(cx + r_top_out * ux0, cy + r_top_out * uy0, z1),
                ]
                draw.polygon(pts, fill=col, outline=col)

    # 5. Subtle specular edge highlight line
    if rim_highlight and alpha > 180:
        hi = rgba(blend_rgb(t_rgb, (255.0, 255.0, 255.0), 0.42), min(alpha, 165))
        if half == "all":
            ring_pts = [cam.proj(cx + r_top_out * ux, cy + r_top_out * uy, z1) for ux, uy in dirs]
            draw.line(ring_pts + [ring_pts[0]], fill=hi, width=1)
            if r_in > 0.2:
                in_hi = rgba(blend_rgb(t_rgb, (255.0, 255.0, 255.0), 0.30), min(alpha, 140))
                in_pts = [cam.proj(cx + r_in * ux, cy + r_in * uy, z1) for ux, uy in dirs]
                draw.line(in_pts + [in_pts[0]], fill=in_hi, width=1)
        else:
            for i in range(n_seg):
                j = (i + 1) % n_seg
                ux0, uy0 = dirs[i]
                ux1, uy1 = dirs[j]
                is_front = ((ux0 + ux1) * cam.fx + (uy0 + uy1) * cam.fy) >= 0.0
                if (half == "front" and is_front) or (half == "back" and not is_front):
                    draw.line(
                        [cam.proj(cx + r_top_out * ux0, cy + r_top_out * uy0, z1),
                         cam.proj(cx + r_top_out * ux1, cy + r_top_out * uy1, z1)],
                        fill=hi, width=1,
                    )


def draw_jewel_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    cx: float,
    cy: float,
    z: float,
    r: float = 4.2,
    chaton: bool = True,
) -> None:
    """Draw a synthetic magenta ruby jewel bearing inside a chamfered gold chaton."""
    if chaton:
        draw_ring_3d(draw, cam, cx, cy, z - 0.2, z + 0.5, r * 0.72, r * 1.32,
                     COL_GOLD, n_seg=16, spec_pow=28.0, spec_int=0.9, rim_highlight=False)
    uc = unit_circle(16)
    ruby_pts = [cam.proj(cx + r * ux, cy + r * uy, z + 0.6) for ux, uy in uc]
    draw.polygon(ruby_pts, fill=rgba((186, 18, 76)), outline=rgba((110, 10, 44)))
    inner_pts = [cam.proj(cx + r * 0.55 * ux, cy + r * 0.55 * uy, z + 0.85) for ux, uy in uc]
    draw.polygon(inner_pts, fill=rgba((245, 74, 134)))
    gx, gy = cam.proj(cx - r * 0.26, cy - r * 0.18, z + 1.0)
    gr = max(1.4, r * 0.26 * cam.scale / SS * 1.4)
    draw.ellipse((gx - gr, gy - gr, gx + gr, gy + gr), fill=(255, 226, 238, 240))
    # Tiny steel pivot dot
    px, py = cam.proj(cx, cy, z + 0.95)
    pr = max(1.1, r * 0.18 * cam.scale / SS * 1.1)
    draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=(210, 222, 236, 255))


def draw_gear_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    cx: float,
    cy: float,
    z0: float,
    z1: float,
    r_tip: float,
    r_root: float,
    r_rim_in: float,
    r_hub: float,
    n_teeth: int,
    n_spokes: int,
    rot: float,
    base_rgb: Tuple[float, float, float],
    style: str = "involute",
    spoke_w: float = 3.2,
    sunburst: bool = True,
    pinion_h: float = 0.0,
    pinion_r: float = 0.0,
    jewel_r: float = 0.0,
) -> None:
    """Draw a true 3D spoked gear with genuinely transparent cutout windows."""
    step = (2.0 * math.pi) / n_teeth
    perim: List[Tuple[float, float]] = []
    teeth_caps: List[List[Tuple[float, float]]] = []

    for i in range(n_teeth):
        a = rot + i * step
        if style == "sawtooth":
            a0, a1, a2, a3 = a, a + step * 0.14, a + step * 0.30, a + step * 0.90
            r0, r1, r2, r3 = r_root, r_tip, r_tip * 0.985, r_root
        elif style == "club":
            a0, a1, a2, a3 = a, a + step * 0.34, a + step * 0.49, a + step * 0.42
            r0, r1, r2, r3 = r_root, r_tip, r_tip * 0.99, r_root
        else:
            a0, a1, a2, a3 = a + step * 0.08, a + step * 0.24, a + step * 0.54, a + step * 0.70
            r0, r1, r2, r3 = r_root, r_tip, r_tip, r_root
        p0 = (cx + r0 * math.cos(a0), cy + r0 * math.sin(a0))
        p1 = (cx + r1 * math.cos(a1), cy + r1 * math.sin(a1))
        p2 = (cx + r2 * math.cos(a2), cy + r2 * math.sin(a2))
        p3 = (cx + r3 * math.cos(a3), cy + r3 * math.sin(a3))
        perim.extend([p0, p1, p2, p3])
        teeth_caps.append([p0, p1, p2, p3])

    # Back-to-front outer tooth sidewalls (backface culled)
    m = len(perim)
    wall_quads: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
    for i in range(m):
        x0, y0 = perim[i]
        x1, y1 = perim[(i + 1) % m]
        dx, dy = x1 - x0, y1 - y0
        dl = math.hypot(dx, dy)
        if dl < 1e-5:
            continue
        nx, ny = dy / dl, -dx / dl
        if nx * cam.fx + ny * cam.fy > -0.02:
            col = cam.shade(base_rgb, nx, ny, 0.0, metallic=0.88, spec_pow=22.0, spec_int=0.72)
            d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
            pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                   cam.proj(x1, y1, z1), cam.proj(x0, y0, z1)]
            wall_quads.append((d, pts, col))

    # Inner rim wall (back half visible inside cutouts)
    if r_rim_in > r_hub + 1.0 and n_spokes > 0:
        n_rim = max(24, min(48, n_teeth))
        uc = unit_circle(n_rim)
        for i in range(n_rim):
            ux0, uy0 = uc[i]
            ux1, uy1 = uc[(i + 1) % n_rim]
            mx, my = ux0 + ux1, uy0 + uy1
            ml = math.hypot(mx, my) + 1e-12
            nx, ny = -mx / ml, -my / ml
            if nx * cam.fx + ny * cam.fy > 0.0:
                x0, y0 = cx + r_rim_in * ux0, cy + r_rim_in * uy0
                x1, y1 = cx + r_rim_in * ux1, cy + r_rim_in * uy1
                col = cam.shade((base_rgb[0] * 0.72, base_rgb[1] * 0.72, base_rgb[2] * 0.72),
                                nx, ny, -0.05, metallic=0.85, spec_pow=14.0, spec_int=0.45)
                d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
                pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                       cam.proj(x1, y1, z1), cam.proj(x0, y0, z1)]
                wall_quads.append((d, pts, col))

    # Spoke sidewalls
    spoke_tops: List[List[Tuple[float, float]]] = []
    if n_spokes > 0 and r_rim_in > r_hub + 1.0:
        hw = spoke_w * 0.5
        for k in range(n_spokes):
            sa = rot + k * (2.0 * math.pi / n_spokes)
            ca, sna = math.cos(sa), math.sin(sa)
            tx, ty = -sna, ca
            r_a, r_b = r_hub * 0.85, r_rim_in + 0.8
            sp_poly = [
                (cx + r_a * ca - hw * 1.15 * tx, cy + r_a * sna - hw * 1.15 * ty),
                (cx + r_b * ca - hw * 0.82 * tx, cy + r_b * sna - hw * 0.82 * ty),
                (cx + r_b * ca + hw * 0.82 * tx, cy + r_b * sna + hw * 0.82 * ty),
                (cx + r_a * ca + hw * 1.15 * tx, cy + r_a * sna + hw * 1.15 * ty),
            ]
            spoke_tops.append(sp_poly)
            for e_i in (0, 2):
                x0, y0 = sp_poly[e_i]
                x1, y1 = sp_poly[(e_i + 1) % 4]
                dx, dy = x1 - x0, y1 - y0
                dl = math.hypot(dx, dy) + 1e-12
                nx, ny = dy / dl, -dx / dl
                if nx * cam.fx + ny * cam.fy > 0.0:
                    col = cam.shade((base_rgb[0] * 0.82, base_rgb[1] * 0.82, base_rgb[2] * 0.82),
                                    nx, ny, 0.0, metallic=0.86, spec_pow=18.0, spec_int=0.55)
                    d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
                    pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                           cam.proj(x1, y1, z1), cam.proj(x0, y0, z1)]
                    wall_quads.append((d, pts, col))

    wall_quads.sort(key=lambda q: q[0])
    for _, pts, col in wall_quads:
        draw.polygon(pts, fill=col, outline=col)

    # Top face: tooth caps
    top_base = cam.shade(base_rgb, 0.0, 0.0, 1.0, metallic=0.88, spec_pow=22.0, spec_int=0.45)
    for tc in teeth_caps:
        ang = math.atan2(tc[1][1] - cy, tc[1][0] - cx)
        aniso = 0.88 + 0.20 * (math.cos(2.0 * (ang + 0.55)) ** 2) if sunburst else 1.0
        col = cam.shade((base_rgb[0] * aniso, base_rgb[1] * aniso, base_rgb[2] * aniso),
                        0.0, 0.0, 1.0, metallic=0.88, spec_pow=22.0, spec_int=0.46)
        pts = [cam.proj(px, py, z1) for px, py in tc]
        draw.polygon(pts, fill=col, outline=col)

    # Top face: annular rim or solid disc
    if n_spokes == 0 or r_rim_in <= 0.5:
        draw_ring_3d(draw, cam, cx, cy, z1 - 0.1, z1, 0.0, r_root + 0.25, base_rgb,
                     n_seg=max(28, min(48, n_teeth)), sunburst=sunburst,
                     rim_highlight=True, spec_pow=26.0, spec_int=0.72)
    else:
        n_rim = max(24, min(48, n_teeth))
        uc = unit_circle(n_rim)
        for i in range(n_rim):
            ux0, uy0 = uc[i]
            ux1, uy1 = uc[(i + 1) % n_rim]
            ang = math.atan2(uy0 + uy1, ux0 + ux1)
            aniso = 0.82 + 0.28 * (math.cos(2.0 * (ang + 0.55)) ** 2) if sunburst else 1.0
            col = cam.shade((base_rgb[0] * aniso, base_rgb[1] * aniso, base_rgb[2] * aniso),
                            0.0, 0.0, 1.0, metallic=0.88, spec_pow=24.0, spec_int=0.48)
            pts = [
                cam.proj(cx + r_rim_in * ux0, cy + r_rim_in * uy0, z1),
                cam.proj(cx + (r_root + 0.35) * ux0, cy + (r_root + 0.35) * uy0, z1),
                cam.proj(cx + (r_root + 0.35) * ux1, cy + (r_root + 0.35) * uy1, z1),
                cam.proj(cx + r_rim_in * ux1, cy + r_rim_in * uy1, z1),
            ]
            draw.polygon(pts, fill=col, outline=col)

        # Crisp bevel ring on inner rim cutout
        hi = rgba(blend_rgb(base_rgb, (255.0, 255.0, 255.0), 0.45), 175)
        in_pts = [cam.proj(cx + r_rim_in * ux, cy + r_rim_in * uy, z1) for ux, uy in uc]
        draw.line(in_pts + [in_pts[0]], fill=hi, width=1)

        # Top faces of spokes
        for sp_poly in spoke_tops:
            pts = [cam.proj(px, py, z1) for px, py in sp_poly]
            draw.polygon(pts, fill=top_base, outline=hi)

        # Hub boss
        draw_ring_3d(draw, cam, cx, cy, z0, z1 + 0.6, 0.0, r_hub, base_rgb,
                     n_seg=20, bevel=0.45, sunburst=False, spec_pow=26.0, spec_int=0.75)

    # Optional steel cannon pinion / arbor
    if pinion_h > 0.0 and pinion_r > 0.0:
        draw_ring_3d(draw, cam, cx, cy, z1 + 0.4, z1 + 0.4 + pinion_h, 0.0, pinion_r,
                     COL_SILVER, n_seg=18, knurl_n=10, knurl_amp=pinion_r * 0.14,
                     rot=rot, bevel=0.35, spec_pow=30.0, spec_int=0.88)
    if jewel_r > 0.0:
        draw_jewel_3d(draw, cam, cx, cy, z1 + 0.5 + pinion_h, r=jewel_r)


def draw_axial_cyl_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    p0: Tuple[float, float, float],
    axis: Tuple[float, float, float],
    r: float,
    length: float,
    base_rgb: Tuple[float, float, float],
    n_seg: int = 28,
    flutes: int = 0,
    flute_amp: float = 0.0,
    spin: float = 0.0,
    metallic: float = 0.88,
    spec_pow: float = 24.0,
    cap_end: bool = True,
    cap_rgb: Optional[Tuple[float, float, float]] = None,
) -> None:
    """Draw a 3D cylinder oriented along a horizontal axis vector."""
    ax, ay, az = axis
    ux, uy, uz = -ay, ax, 0.0
    ul = math.hypot(ux, uy) + 1e-12
    ux, uy = ux / ul, uy / ul
    vx, vy, vz = 0.0, 0.0, 1.0
    p0x, p0y, p0z = p0
    p1x, p1y, p1z = p0x + ax * length, p0y + ay * length, p0z + az * length

    ring0: List[Tuple[float, float, float]] = []
    ring1: List[Tuple[float, float, float]] = []
    for i in range(n_seg):
        th = spin + i * (2.0 * math.pi / n_seg)
        rad = r + (flute_amp * math.cos(flutes * (th - spin)) if flutes > 0 else 0.0)
        ct, st = math.cos(th), math.sin(th)
        ox = rad * (ct * ux + st * vx)
        oy = rad * (ct * uy + st * vy)
        oz = rad * (ct * uz + st * vz)
        ring0.append((p0x + ox, p0y + oy, p0z + oz))
        ring1.append((p1x + ox, p1y + oy, p1z + oz))

    # Back cap if visible
    if -(ax * cam.fx + ay * cam.fy + az * cam.fz) > 0.02:
        col = cam.shade(base_rgb, -ax, -ay, -az, metallic=metallic, spec_pow=spec_pow)
        draw.polygon([cam.proj(*pt) for pt in ring0], fill=col)

    quads: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        a0, a1 = ring0[i], ring0[j]
        b0, b1 = ring1[i], ring1[j]
        # Outward normal via radial vector of edge midpoint
        mx = (a0[0] + a1[0]) * 0.5 - p0x
        my = (a0[1] + a1[1]) * 0.5 - p0y
        mz = (a0[2] + a1[2]) * 0.5 - p0z
        ml = math.sqrt(mx * mx + my * my + mz * mz + 1e-12)
        nx, ny, nz = mx / ml, my / ml, mz / ml
        if nx * cam.fx + ny * cam.fy + nz * cam.fz > -0.04:
            col = cam.shade(base_rgb, nx, ny, nz, metallic=metallic, spec_pow=spec_pow, spec_int=0.72)
            d = cam.depth((a0[0] + b1[0]) * 0.5, (a0[1] + b1[1]) * 0.5, (a0[2] + b1[2]) * 0.5)
            pts = [cam.proj(*a0), cam.proj(*a1), cam.proj(*b1), cam.proj(*b0)]
            quads.append((d, pts, col))
    quads.sort(key=lambda q: q[0])
    for _, pts, col in quads:
        draw.polygon(pts, fill=col, outline=col)

    # Outer end cap
    if cap_end and (ax * cam.fx + ay * cam.fy + az * cam.fz) > 0.01:
        crgb = cap_rgb if cap_rgb is not None else base_rgb
        col = cam.shade(crgb, ax, ay, az, metallic=metallic, spec_pow=spec_pow)
        pts = [cam.proj(*pt) for pt in ring1]
        hi = rgba(blend_rgb(crgb, (255.0, 255.0, 255.0), 0.4), 190)
        draw.polygon(pts, fill=col)
        draw.line(pts + [pts[0]], fill=hi, width=1)


def draw_convex_hex_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    verts: Sequence[Tuple[float, float, float]],
    base_rgb: Tuple[float, float, float],
    metallic: float = 0.86,
) -> None:
    """Draw a 6-face tapered 3D hexahedron (verts 0..3 bottom, 4..7 top)."""
    cx = sum(v[0] for v in verts) / 8.0
    cy = sum(v[1] for v in verts) / 8.0
    cz = sum(v[2] for v in verts) / 8.0
    faces = [
        (0, 1, 2, 3), (4, 5, 6, 7),
        (0, 1, 5, 4), (1, 2, 6, 5),
        (2, 3, 7, 6), (3, 0, 4, 7),
    ]
    vis: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
    for fidx in faces:
        p0, p1, p2, p3 = (verts[k] for k in fidx)
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        fcx = (p0[0] + p1[0] + p2[0] + p3[0]) * 0.25
        fcy = (p0[1] + p1[1] + p2[1] + p3[1]) * 0.25
        fcz = (p0[2] + p1[2] + p2[2] + p3[2]) * 0.25
        if nx * (fcx - cx) + ny * (fcy - cy) + nz * (fcz - cz) < 0.0:
            nx, ny, nz = -nx, -ny, -nz
        if nx * cam.fx + ny * cam.fy + nz * cam.fz > 0.0:
            col = cam.shade(base_rgb, nx, ny, nz, metallic=metallic, spec_pow=22.0, spec_int=0.68)
            vis.append((cam.depth(fcx, fcy, fcz),
                        [cam.proj(*p0), cam.proj(*p1), cam.proj(*p2), cam.proj(*p3)], col))
    vis.sort(key=lambda q: q[0])
    hi = rgba(blend_rgb(base_rgb, (255.0, 255.0, 255.0), 0.35), 115)
    for _, pts, col in vis:
        draw.polygon(pts, fill=col, outline=hi)


def draw_dashed_line_3d(
    draw: ImageDraw.ImageDraw,
    cam: OrthoCamera,
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    color: Tuple[int, int, int, int],
    dash_px: float = 10.0,
    gap_px: float = 8.0,
    width: int = 2,
) -> None:
    x0, y0 = cam.proj(*p0)
    x1, y1 = cam.proj(*p1)
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 2.0:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    step = dash_px + gap_px
    while pos < dist:
        end = min(dist, pos + dash_px)
        draw.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)],
                  fill=color, width=width)
        pos += step


# ---------------------------------------------------------------------------
# Individual Bespoke Renderers for All 20 Parts
# ---------------------------------------------------------------------------
def draw_floor_reticle(
    draw: ImageDraw.ImageDraw, canvas: Image.Image, cam: OrthoCamera, avg_e: float, f: float
) -> None:
    z_floor = -30.0 + (-213.0 - (-30.0)) * smootherstep(min(1.0, avg_e * 1.15))
    # Soft ambient contact shadow
    sh_r = 124.0 * (1.0 - 0.16 * avg_e)
    sh_alpha = int(118 * (1.0 - 0.45 * avg_e))
    pts_s = [cam.proj(sh_r * ux, sh_r * uy, z_floor) for ux, uy in unit_circle(36)]
    xs = [p[0] for p in pts_s]
    ys = [p[1] for p in pts_s]
    bx0, by0 = int(min(xs)) - 8, int(min(ys)) - 8
    bw, bh = max(4, int(max(xs)) - bx0 + 16), max(4, int(max(ys)) - by0 + 16)
    sh_img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh_img)
    for k in (1.0, 0.78, 0.56):
        rp = [((p[0] - bx0 - bw * 0.5) * k + bw * 0.5,
               (p[1] - by0 - bh * 0.5) * k + bh * 0.5) for p in pts_s]
        sd.polygon(rp, fill=(2, 4, 8, int(sh_alpha * 0.42)))
    safe_alpha_composite(canvas, sh_img, bx0, by0)

    # Graduated drafting rings on floor plane
    for rad, al, w in ((144.0, 62, 2), (126.0, 38, 1), (86.0, 30, 1)):
        ring = [cam.proj(rad * ux, rad * uy, z_floor + 0.4) for ux, uy in unit_circle(64)]
        draw.line(ring + [ring[0]], fill=(92, 225, 230, al), width=w)
    rot_s = f * 0.004
    for i in range(36):
        ang = rot_s + i * (math.pi / 18.0)
        ca, sa = math.cos(ang), math.sin(ang)
        major = (i % 9 == 0)
        r_a = 136.0 if major else 140.0
        r_b = 152.0 if major else 146.0
        draw.line([cam.proj(r_a * ca, r_a * sa, z_floor + 0.5),
                   cam.proj(r_b * ca, r_b * sa, z_floor + 0.5)],
                  fill=(92, 225, 230, 96 if major else 48), width=2 if major else 1)
    # Crosshair axes
    for ca, sa in ((1.0, 0.0), (0.0, 1.0)):
        draw_dashed_line_3d(draw, cam, (-158 * ca, -158 * sa, z_floor + 0.4),
                            (158 * ca, 158 * sa, z_floor + 0.4),
                            (92, 225, 230, 34), dash_px=12, gap_px=12, width=1)


def draw_coaxial_guides(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, states: Dict[str, Tuple[float, float, float, float]]
) -> None:
    """Draw fine dashed CAD coaxial trajectory lines during disassembly & showcase."""
    e_top = states["01"][3]
    e_bot = states["20"][3]
    main_a = int(min(1.0, max(e_top, e_bot)) * 90)
    if main_a > 4:
        draw_dashed_line_3d(
            draw, cam,
            (0.0, 0.0, states["20"][2] - 8.0),
            (0.0, 0.0, states["01"][2] + 10.0),
            (92, 225, 230, main_a), dash_px=9, gap_px=9, width=2,
        )
    # Barrel <-> Ratchet coaxial spindle
    bx, by, bz, be = states["14"]
    rx, ry, rz, re = states["15"]
    if max(be, re) > 0.08:
        al = int(min(1.0, max(be, re)) * 88)
        draw_dashed_line_3d(draw, cam, (bx, by, bz), (rx, ry, rz + 4.0),
                            (224, 182, 92, al), dash_px=7, gap_px=7, width=2)
    # Offset gears / escapement mounting vectors to chassis
    ch_z = states["18"][2] + 7.2
    for code, col in (("09", COL_GOLD), ("10", COL_RUBY), ("11", COL_CHAMPAGNE),
                      ("13", COL_COPPER), ("14", COL_GOLD)):
        p = PARTS_BY_CODE[code]
        px, py, pz, pe = states[code]
        if pe > 0.08:
            al = int(pe * 64)
            draw_dashed_line_3d(draw, cam, (p.apos[0], p.apos[1], ch_z), (px, py, pz),
                                (col[0], col[1], col[2], al), dash_px=6, gap_px=8, width=1)
    # 4 screw axes descending to bridge / chassis
    _, _, sz, se = states["07"]
    if se > 0.08:
        al = int(se * 74)
        for ang_d in (42.0, 138.0, 222.0, 318.0):
            ar = math.radians(ang_d)
            r_a, r_e = 67.0, 67.0 + 7.0 * se
            draw_dashed_line_3d(draw, cam, (r_a * math.cos(ar), r_a * math.sin(ar), ch_z),
                                (r_e * math.cos(ar), r_e * math.sin(ar), sz),
                                (88, 158, 255, al), dash_px=5, gap_px=7, width=1)
    # Radial Crown & Pusher axes
    cx, cy, cz, ce = states["16"]
    if ce > 0.06:
        draw_dashed_line_3d(draw, cam, (92.0, 0.0, cz), (cx, cy, cz),
                            (232, 72, 85, int(ce * 95)), dash_px=7, gap_px=7, width=2)
    px, py, pz, pe = states["17"]
    if pe > 0.06:
        pa = math.radians(-32.0)
        draw_dashed_line_3d(draw, cam, (84.0 * math.cos(pa), 84.0 * math.sin(pa), pz), (px, py, pz),
                            (232, 72, 85, int(pe * 92)), dash_px=7, gap_px=7, width=2)


def draw_case_middle_half(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, half: str
) -> None:
    """Part 19: CNC Grade-5 Titanium Case Middle Ring + 4 sculpted lugs + sockets."""
    z1 = z0 + 34.0
    lug_angles = (64.0, 116.0, -64.0, -116.0)

    def _draw_lug(adeg: float) -> None:
        ar = math.radians(adeg)
        dx, dy = math.cos(ar), math.sin(ar)
        tx, ty = -dy, dx
        # Two tapered hexahedral segments per lug
        specs = [
            (108.0, 17.5, z0 + 1.0, z1 - 1.2, 127.0, 13.0, z0 - 2.0, z1 - 5.5),
            (127.0, 13.0, z0 - 2.0, z1 - 5.5, 142.0, 8.2,  z0 - 5.8, z1 - 12.0),
        ]
        for d0, w0, b0, t0, d1, w1, b1, t1 in specs:
            vs = [
                (x + d0 * dx - w0 * tx, y + d0 * dy - w0 * ty, b0),
                (x + d1 * dx - w1 * tx, y + d1 * dy - w1 * ty, b1),
                (x + d1 * dx + w1 * tx, y + d1 * dy + w1 * ty, b1),
                (x + d0 * dx + w0 * tx, y + d0 * dy + w0 * ty, b0),
                (x + d0 * dx - w0 * tx, y + d0 * dy - w0 * ty, t0),
                (x + d1 * dx - w1 * tx, y + d1 * dy - w1 * ty, t1),
                (x + d1 * dx + w1 * tx, y + d1 * dy + w1 * ty, t1),
                (x + d0 * dx + w0 * tx, y + d0 * dy + w0 * ty, t0),
            ]
            draw_convex_hex_3d(draw, cam, vs, COL_TI, metallic=0.88)

    if half == "back":
        for ad in lug_angles:
            ar = math.radians(ad)
            if math.cos(ar) * cam.fx + math.sin(ar) * cam.fy < 0.0:
                _draw_lug(ad)
        draw_ring_3d(draw, cam, x, y, z0, z1, 99.0, 116.0, COL_TI, n_seg=56,
                     bevel=2.2, sunburst=True, half="back", spec_pow=24.0, spec_int=0.72)
    else:
        draw_ring_3d(draw, cam, x, y, z0, z1, 99.0, 116.0, COL_TI, n_seg=56,
                     bevel=2.2, sunburst=True, half="front", spec_pow=24.0, spec_int=0.72)
        # Decorative brushed recessed flank stripe on outer front wall
        uc = unit_circle(56)
        zm = z0 + 17.0
        for i in range(56):
            ux0, uy0 = uc[i]
            ux1, uy1 = uc[(i + 1) % 56]
            if (ux0 + ux1) * cam.fx + (uy0 + uy1) * cam.fy > 0.08:
                draw.line([cam.proj(x + 116.3 * ux0, y + 116.3 * uy0, zm - 3.5),
                           cam.proj(x + 116.3 * ux1, y + 116.3 * uy1, zm - 3.5)],
                          fill=(56, 64, 76, 145), width=2)
                draw.line([cam.proj(x + 116.3 * ux0, y + 116.3 * uy0, zm + 3.5),
                           cam.proj(x + 116.3 * ux1, y + 116.3 * uy1, zm + 3.5)],
                          fill=(228, 236, 246, 110), width=1)
        # Machined crown tube socket & chrono pusher socket on exterior wall
        for ang_d, rad_s in ((0.0, 8.8), (-32.0, 6.8)):
            ar = math.radians(ang_d)
            ax, ay = math.cos(ar), math.sin(ar)
            if ax * cam.fx + ay * cam.fy > -0.15:
                draw_axial_cyl_3d(draw, cam, (x + 112.0 * ax, y + 112.0 * ay, zm),
                                  (ax, ay, 0.0), rad_s, 4.8, COL_GUNMETAL,
                                  n_seg=18, cap_rgb=(16, 20, 26))
        for ad in lug_angles:
            ar = math.radians(ad)
            if math.cos(ar) * cam.fx + math.sin(ar) * cam.fy >= 0.0:
                _draw_lug(ad)


def draw_caseback(
    draw: ImageDraw.ImageDraw, canvas: Image.Image, cam: OrthoCamera,
    x: float, y: float, z0: float, e: float
) -> None:
    """Part 20: 6-Notch Exhibition Sapphire Caseback."""
    rot = e * math.pi * 0.52  # unscrews ~94 deg
    z1 = z0 + 7.0
    draw_ring_3d(draw, cam, x, y, z0, z1, 74.0, 112.0, COL_SILVER, n_seg=48,
                 bevel=1.6, sunburst=True, rot=rot, spec_pow=26.0, spec_int=0.76)
    # 6 spanner wrench notches recessed around perimeter
    for k in range(6):
        a = rot + k * (math.pi / 3.0)
        da = 0.095
        pts = [
            cam.proj(x + 95.0 * math.cos(a - da), y + 95.0 * math.sin(a - da), z1 + 0.15),
            cam.proj(x + 110.5 * math.cos(a - da), y + 110.5 * math.sin(a - da), z1 + 0.15),
            cam.proj(x + 110.5 * math.cos(a + da), y + 110.5 * math.sin(a + da), z1 + 0.15),
            cam.proj(x + 95.0 * math.cos(a + da), y + 95.0 * math.sin(a + da), z1 + 0.15),
        ]
        draw.polygon(pts, fill=(32, 39, 50, 255), outline=(210, 222, 236, 170))
    # Inner chamfered gold retaining ring
    draw_ring_3d(draw, cam, x, y, z1 - 1.5, z1 + 0.2, 71.0, 76.0, COL_GOLD,
                 n_seg=36, rim_highlight=False)
    # Translucent exhibition sapphire glass overlay
    uc = unit_circle(36)
    gpts = [cam.proj(x + 71.5 * ux, y + 71.5 * uy, z1 - 0.8) for ux, uy in uc]
    xs, ys = [p[0] for p in gpts], [p[1] for p in gpts]
    bx0, by0 = int(min(xs)) - 4, int(min(ys)) - 4
    bw, bh = max(4, int(max(xs)) - bx0 + 8), max(4, int(max(ys)) - by0 + 8)
    gl = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)
    loc = [(p[0] - bx0, p[1] - by0) for p in gpts]
    gd.polygon(loc, fill=(116, 198, 240, 48), outline=(176, 232, 255, 130))
    # Subtle rear specular band
    band = [
        cam.proj(x - 52, y - 34, z1 - 0.5),
        cam.proj(x - 32, y - 48, z1 - 0.5),
        cam.proj(x + 48, y + 32, z1 - 0.5),
        cam.proj(x + 28, y + 46, z1 - 0.5),
    ]
    gd.polygon([(p[0] - bx0, p[1] - by0) for p in band], fill=(220, 246, 255, 38))
    safe_alpha_composite(canvas, gl, bx0, by0)


def draw_mainplate(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float
) -> None:
    """Part 18: CNC Perlage Mainplate Chassis with pockets & ruby bearings."""
    z1 = z0 + 7.2
    draw_ring_3d(draw, cam, x, y, z0, z1, 0.0, 97.0, COL_GUNMETAL, n_seg=48,
                 bevel=1.5, sunburst=True, top_rgb=(104, 114, 130), spec_pow=20.0)
    # Perlage circular engine-turning rings across top deck
    uc16 = unit_circle(16)
    for ring_r, count in ((78.0, 18), (56.0, 12), (32.0, 7)):
        for k in range(count):
            a = k * (2.0 * math.pi / count) + ring_r * 0.04
            px, py = x + ring_r * math.cos(a), y + ring_r * math.sin(a)
            pts = [cam.proj(px + 9.2 * ux, py + 9.2 * uy, z1 + 0.05) for ux, uy in uc16]
            draw.line(pts + [pts[0]], fill=(166, 178, 196, 56), width=1)
    # Machined recessed pockets for barrel, balance wheel, third/fourth
    for ox, oy, pr, col in (
        (-34.0, -22.0, 37.5, (56, 64, 76, 235)),
        (44.0, 10.0, 30.0, (50, 58, 70, 235)),
        (-34.0, 24.0, 24.0, (60, 68, 82, 220)),
    ):
        pts = [cam.proj(x + ox + pr * ux, y + oy + pr * uy, z1 + 0.1) for ux, uy in unit_circle(28)]
        draw.polygon(pts, fill=col, outline=(176, 190, 208, 120))
    # 4 threaded brass mounting standoffs matching retaining screws
    for ang_d in (42.0, 138.0, 222.0, 318.0):
        ar = math.radians(ang_d)
        sx, sy = x + 67.0 * math.cos(ar), y + 67.0 * math.sin(ar)
        draw_ring_3d(draw, cam, sx, sy, z1, z1 + 1.8, 2.5, 5.8, COL_GOLD,
                     n_seg=14, rim_highlight=False)
    # Ruby jewel bearings in mainplate
    for jx, jy, jr in ((0.0, 0.0, 4.6), (-34.0, -22.0, 4.2), (44.0, 10.0, 4.4),
                       (-34.0, 24.0, 3.6), (18.0, 38.0, 3.4)):
        draw_jewel_3d(draw, cam, x + jx, y + jy, z1 + 0.1, r=jr)


def draw_mainspring_barrel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rot: float
) -> None:
    """Part 14: 36-Tooth Mainspring Barrel with visible coiled blued spiral spring."""
    # Lower toothed brass flange
    draw_gear_3d(draw, cam, x, y, z0, z0 + 3.0, 38.5, 34.8, 0.0, 8.0,
                 n_teeth=36, n_spokes=0, rot=rot, base_rgb=COL_GOLD, sunburst=False)
    # Back inner wall of drum
    z_top = z0 + 8.2
    draw_ring_3d(draw, cam, x, y, z0 + 2.8, z_top, 30.8, 34.8, COL_SILVER,
                 n_seg=36, half="back", rim_highlight=False)
    # Dark barrel floor cavity
    fl = [cam.proj(x + 30.8 * ux, y + 30.8 * uy, z0 + 3.1) for ux, uy in unit_circle(28)]
    draw.polygon(fl, fill=(24, 30, 40, 255))
    # Tightly wound 6-turn coiled heat-blued steel mainspring inside drum
    n_pts = 110
    turns = 5.8
    r_start, r_end = 9.0, 29.0
    coil_lo: List[Tuple[float, float]] = []
    coil_hi: List[Tuple[float, float]] = []
    for i in range(n_pts):
        u = i / (n_pts - 1)
        th = rot + u * turns * 2.0 * math.pi
        rr = r_start + (r_end - r_start) * u
        px, py = x + rr * math.cos(th), y + rr * math.sin(th)
        coil_lo.append(cam.proj(px, py, z0 + 4.4))
        coil_hi.append(cam.proj(px, py, z_top - 1.2))
    draw.line(coil_lo, fill=(26, 58, 118, 255), width=4)
    draw.line(coil_hi, fill=(88, 152, 245, 255), width=2)
    # Central steel barrel arbor
    draw_ring_3d(draw, cam, x, y, z0 + 3.0, z_top + 1.8, 0.0, 8.2, COL_SILVER,
                 n_seg=20, bevel=0.7, spec_pow=30.0)
    draw_ring_3d(draw, cam, x, y, z_top + 1.7, z_top + 2.8, 0.0, 3.8, COL_BLUE, n_seg=12)
    # Front outer wall of drum
    draw_ring_3d(draw, cam, x, y, z0 + 2.8, z_top, 30.8, 34.8, COL_SILVER,
                 n_seg=36, half="front", bevel=0.7, rim_highlight=True)


def draw_ratchet_wheel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rot: float
) -> None:
    """Part 15: Sunburst 316L Ratchet & Click Wheel."""
    draw_gear_3d(draw, cam, x, y, z0, z0 + 3.6, 33.0, 28.6, 0.0, 7.0,
                 n_teeth=30, n_spokes=0, rot=rot, base_rgb=COL_SILVER,
                 style="sawtooth", sunburst=True)
    # Recessed ring line & central heat-blued retaining screw
    ring = [cam.proj(x + 21.0 * ux, y + 21.0 * uy, z0 + 3.65) for ux, uy in unit_circle(28)]
    draw.line(ring + [ring[0]], fill=(82, 92, 108, 160), width=1)
    draw_ring_3d(draw, cam, x, y, z0 + 3.6, z0 + 4.9, 0.0, 6.2, COL_BLUE,
                 n_seg=18, bevel=0.6, spec_pow=32.0, spec_int=0.9)
    ca, sa = math.cos(rot + 0.4), math.sin(rot + 0.4)
    draw.line([cam.proj(x - 4.8 * ca, y - 4.8 * sa, z0 + 5.0),
               cam.proj(x + 4.8 * ca, y + 4.8 * sa, z0 + 5.0)],
              fill=(18, 34, 66, 255), width=3)
    # Miniature curved click pawl sitting at perimeter
    pa = -0.55
    px, py = x + 36.5 * math.cos(pa), y + 36.5 * math.sin(pa)
    pawl = [
        cam.proj(px - 6.0, py - 2.0, z0 + 3.4),
        cam.proj(px + 2.0, py - 9.0, z0 + 3.4),
        cam.proj(px + 6.5, py - 3.5, z0 + 3.4),
        cam.proj(px + 2.5, py + 7.5, z0 + 3.4),
        cam.proj(px - 3.0, py + 9.5, z0 + 3.4),
    ]
    draw.polygon(pawl, fill=cam.shade(COL_SILVER, 0.0, 0.0, 1.0), outline=(240, 246, 255, 200))
    draw_ring_3d(draw, cam, px + 1.5, py - 1.5, z0 + 3.4, z0 + 4.6, 0.0, 2.4, COL_GOLD, n_seg=10)


def draw_third_fourth_gears(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rot: float
) -> None:
    """Part 13: Dual Meshed Copper-Rose & Gold Third/Fourth Intermediate Gears."""
    draw_gear_3d(draw, cam, x - 6.0, y - 4.0, z0, z0 + 2.6, 27.5, 24.2, 18.8, 6.2,
                 n_teeth=30, n_spokes=5, rot=rot, base_rgb=COL_COPPER,
                 spoke_w=2.4, pinion_h=3.6, pinion_r=4.6)
    draw_gear_3d(draw, cam, x + 13.0, y + 8.0, z0 + 2.4, z0 + 5.0, 20.5, 17.6, 13.2, 5.2,
                 n_teeth=22, n_spokes=4, rot=-rot * 1.36 + 0.2, base_rgb=COL_GOLD,
                 spoke_w=2.1, jewel_r=2.8)


def draw_center_wheel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rot: float
) -> None:
    """Part 12: 44-Tooth Satin Brass Center Main Drive Wheel."""
    draw_gear_3d(draw, cam, x, y, z0, z0 + 3.6, 44.5, 40.4, 33.0, 10.5,
                 n_teeth=44, n_spokes=5, rot=rot, base_rgb=COL_GOLD,
                 spoke_w=3.6, pinion_h=6.8, pinion_r=6.4, jewel_r=3.6)


def draw_escape_wheel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rot: float
) -> None:
    """Part 11: 15-Tooth Club-Tooth Champagne Brass Escape Wheel."""
    draw_gear_3d(draw, cam, x, y, z0, z0 + 2.9, 23.0, 17.6, 13.4, 4.8,
                 n_teeth=15, n_spokes=5, rot=rot, base_rgb=COL_CHAMPAGNE,
                 style="club", spoke_w=1.9, pinion_h=3.0, pinion_r=3.2, jewel_r=2.4)


def draw_anchor_escapement(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, rock: float
) -> None:
    """Part 10: Swiss Lever Anchor Escapement with dual ruby pallet stones."""
    z1 = z0 + 2.2
    ang = rock - 0.65
    ca, sa = math.cos(ang), math.sin(ang)

    def _xform(lx: float, ly: float) -> Tuple[float, float]:
        return (x + lx * ca - ly * sa, y + lx * sa + ly * ca)

    # Lever arm + fork body
    lever_local = [
        (-18.5, -4.5), (-13.0, -4.2), (-14.5, -1.6), (-11.0, -1.6),
        (-11.0, 1.6), (-14.5, 1.6), (-13.0, 4.2), (-18.5, 4.5),
        (-10.5, 5.2), (-7.5, 2.2), (10.5, 2.2), (10.5, -2.2), (-7.5, -2.2), (-10.5, -5.2),
    ]
    # Curved anchor horns
    horn_local = [
        (7.5, -15.5), (12.8, -16.8), (15.6, -7.2), (16.4, 0.0),
        (15.6, 7.2), (12.8, 16.8), (7.5, 15.5), (11.2, 6.2), (11.6, 0.0), (11.2, -6.2),
    ]
    for poly_loc in (lever_local, horn_local):
        pts_w = [_xform(lx, ly) for lx, ly in poly_loc]
        # Side extrude shadow strip
        bot_pts = [cam.proj(px, py, z0) for px, py in pts_w]
        top_pts = [cam.proj(px, py, z1) for px, py in pts_w]
        draw.polygon(bot_pts, fill=(84, 94, 110, 255))
        draw.polygon(top_pts, fill=cam.shade(COL_SILVER, 0.0, 0.0, 1.0, spec_pow=32.0, spec_int=0.9),
                     outline=(240, 246, 255, 210))

    # Dual magenta ruby pallet stones
    for sgn in (-1.0, 1.0):
        stone = [
            _xform(11.4, sgn * 14.0), _xform(17.8, sgn * 16.6),
            _xform(16.0, sgn * 20.6), _xform(9.8, sgn * 17.6),
        ]
        draw.polygon([cam.proj(px, py, z1 + 0.35) for px, py in stone],
                     fill=(228, 30, 98, 255), outline=(255, 146, 186, 240))
    # Central pivot boss & ruby cap
    draw_ring_3d(draw, cam, x, y, z0, z1 + 0.8, 0.0, 4.2, COL_SILVER, n_seg=14)
    draw_jewel_3d(draw, cam, x, y, z1 + 0.8, r=2.3, chaton=False)


def draw_balance_wheel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, osc: float
) -> None:
    """Part 09: Free-Sprung 18K Gold Balance Wheel + breathing blued spiral hairspring."""
    z1 = z0 + 3.4
    draw_ring_3d(draw, cam, x, y, z0, z1, 22.8, 29.2, COL_GOLD, n_seg=36,
                 bevel=0.75, sunburst=True, rot=osc, spec_pow=28.0, spec_int=0.82)
    # 3 slender beveled spokes
    for k in range(3):
        a = osc + k * (2.0 * math.pi / 3.0)
        ca, sa = math.cos(a), math.sin(a)
        tx, ty = -sa * 1.4, ca * 1.4
        sp = [
            cam.proj(x + 5.5 * ca - tx, y + 5.5 * sa - ty, z1 - 0.5),
            cam.proj(x + 23.4 * ca - tx * 0.75, y + 23.4 * sa - ty * 0.75, z1 - 0.5),
            cam.proj(x + 23.4 * ca + tx * 0.75, y + 23.4 * sa + ty * 0.75, z1 - 0.5),
            cam.proj(x + 5.5 * ca + tx, y + 5.5 * sa + ty, z1 - 0.5),
        ]
        draw.polygon(sp, fill=cam.shade(COL_GOLD, 0.0, 0.0, 1.0), outline=(255, 236, 178, 190))
    # 8 gold micro-inertia timing weights around outer perimeter
    for k in range(8):
        a = osc + k * (math.pi * 0.25)
        wx, wy = x + 31.2 * math.cos(a), y + 31.2 * math.sin(a)
        draw_ring_3d(draw, cam, wx, wy, z0 + 0.4, z1 - 0.2, 0.0, 2.3,
                     (244, 212, 128), n_seg=10, rim_highlight=False)
    # Breathing heat-blued Archimedean hairspring hovering above center
    breath = 1.0 + 0.08 * math.sin(osc * 2.2)
    h_pts: List[Tuple[float, float]] = []
    n_h = 84
    for i in range(n_h):
        u = i / (n_h - 1)
        th = osc * (1.0 - u) + u * 4.4 * 2.0 * math.pi
        rr = 4.8 + (16.8 * breath - 4.8) * u
        h_pts.append(cam.proj(x + rr * math.cos(th), y + rr * math.sin(th), z1 + 1.15))
    draw.line(h_pts, fill=(96, 168, 255, 240), width=2)
    # Incabloc ruby shock bearing at center
    draw_jewel_3d(draw, cam, x, y, z1 + 0.8, r=4.0)


def draw_gear_train_bridge(
    draw: ImageDraw.ImageDraw, canvas: Image.Image, cam: OrthoCamera,
    x: float, y: float, z0: float
) -> None:
    """Part 08: Sculpted Rhodium-Plated Gear Train Bridge with Côtes de Genève."""
    z1 = z0 + 3.6
    # Sculpted curved bridge perimeter (CCW) wrapping center, 3rd/4th, and escape pivots
    ctrl = [
        (-52.0, 12.0), (-58.0, 28.0), (-48.0, 48.0), (-26.0, 56.0),
        (-2.0, 58.0), (24.0, 54.0), (36.0, 40.0), (30.0, 24.0),
        (14.0, 18.0), (14.0, -4.0), (2.0, -18.0), (-16.0, -14.0),
        (-24.0, 2.0), (-38.0, 2.0),
    ]
    # Catmull-Rom smooth interpolation around closed contour
    perim: List[Tuple[float, float]] = []
    nc = len(ctrl)
    sub = 4
    for i in range(nc):
        p0, p1 = ctrl[(i - 1) % nc], ctrl[i]
        p2, p3 = ctrl[(i + 1) % nc], ctrl[(i + 2) % nc]
        for s in range(sub):
            t = s / sub
            t2, t3 = t * t, t * t * t
            px = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            py = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            perim.append((x + px, y + py))

    # Ensure positive signed area (CCW) so outward normal is (dy, -dx)
    area2 = sum(perim[i][0] * perim[(i + 1) % len(perim)][1] - perim[(i + 1) % len(perim)][0] * perim[i][1]
                for i in range(len(perim)))
    if area2 < 0.0:
        perim.reverse()

    # Extruded side walls
    quads: List[Tuple[float, List[Tuple[float, float]], Tuple[int, int, int, int]]] = []
    np_len = len(perim)
    for i in range(np_len):
        x0, y0 = perim[i]
        x1, y1 = perim[(i + 1) % np_len]
        dx, dy = x1 - x0, y1 - y0
        dl = math.hypot(dx, dy) + 1e-12
        nx, ny = dy / dl, -dx / dl
        if nx * cam.fx + ny * cam.fy > -0.02:
            col = cam.shade(COL_SILVER, nx, ny, 0.0, metallic=0.88, spec_pow=26.0, spec_int=0.8)
            d = cam.depth((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5)
            pts = [cam.proj(x0, y0, z0), cam.proj(x1, y1, z0),
                   cam.proj(x1, y1, z1), cam.proj(x0, y0, z1)]
            quads.append((d, pts, col))
    quads.sort(key=lambda q: q[0])
    for _, pts, col in quads:
        draw.polygon(pts, fill=col, outline=col)

    # Top plate with Geneva stripes (Côtes de Genève) masked in compact RGBA patch
    top_pts = [cam.proj(px, py, z1) for px, py in perim]
    xs, ys = [p[0] for p in top_pts], [p[1] for p in top_pts]
    bx0, by0 = int(min(xs)) - 4, int(min(ys)) - 4
    bw, bh = max(4, int(max(xs)) - bx0 + 8), max(4, int(max(ys)) - by0 + 8)
    mask = Image.new("L", (bw, bh), 0)
    loc = [(p[0] - bx0, p[1] - by0) for p in top_pts]
    ImageDraw.Draw(mask).polygon(loc, fill=255)

    plate = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    pd = ImageDraw.Draw(plate)
    base_top = cam.shade((178, 189, 204), 0.0, 0.0, 1.0, spec_pow=20.0, spec_int=0.35)
    pd.rectangle((0, 0, bw, bh), fill=base_top)
    # 11 diagonal brushed Geneva ribs
    stripe_w = max(8, bw // 11)
    for sx in range(-bh, bw + bh, stripe_w):
        for sub_i in range(0, stripe_w, 3):
            u = sub_i / stripe_w
            lum = 0.86 + 0.24 * math.sin(u * math.pi)
            sc = rgba((base_top[0] * lum, base_top[1] * lum, base_top[2] * lum))
            pd.line([(sx + sub_i, 0), (sx + sub_i - int(bh * 0.28), bh)], fill=sc, width=3)
    plate.putalpha(mask)
    safe_alpha_composite(canvas, plate, bx0, by0)

    # Chamfered champagne-gold bevel outline (anglage)
    draw.line(top_pts + [top_pts[0]], fill=(238, 214, 152, 230), width=3)
    # 3 synthetic ruby jewel bearings in gold chatons + 2 micro screw heads
    for jx, jy, jr in ((0.0, 0.0, 4.6), (-34.0, 24.0, 4.1), (18.0, 38.0, 3.6)):
        draw_jewel_3d(draw, cam, x + jx, y + jy, z1 + 0.05, r=jr)
    for sx, sy in ((-46.0, 32.0), (-12.0, 46.0)):
        draw_ring_3d(draw, cam, x + sx, y + sy, z1, z1 + 1.0, 0.0, 3.2, COL_BLUE, n_seg=12)


def draw_retaining_screws(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, e: float
) -> None:
    """Part 07: Set of 4 M1.2 Heat-Blued Slotted Machine Screws (spinning as they lift)."""
    r = 67.0 + 7.0 * e
    spin = e * 4.0 * math.pi  # 2 full unscrew rotations
    screws: List[Tuple[float, float, float, float]] = []
    for ang_d in (42.0, 138.0, 222.0, 318.0):
        ar = math.radians(ang_d)
        sx, sy = x + r * math.cos(ar), y + r * math.sin(ar)
        screws.append((cam.depth(sx, sy, z0), sx, sy, ar))
    screws.sort(key=lambda item: item[0])

    for _, sx, sy, ar in screws:
        # Threaded stainless shank (visible during explosion)
        if e > 0.03:
            shank_len = 9.5 * min(1.0, e * 2.2)
            draw_ring_3d(draw, cam, sx, sy, z0 - shank_len, z0 + 0.2, 0.0, 2.7,
                         COL_SILVER, n_seg=14, rim_highlight=False)
            for ti in range(4):
                tz = z0 - 1.8 - ti * 1.9
                if tz > z0 - shank_len:
                    tr = [cam.proj(sx + 2.85 * ux, sy + 2.85 * uy, tz) for ux, uy in unit_circle(12)]
                    draw.line(tr + [tr[0]], fill=(54, 62, 74, 210), width=1)
        # Wide chamfered heat-blued head
        draw_ring_3d(draw, cam, sx, sy, z0, z0 + 3.2, 0.0, 6.2, COL_BLUE,
                     n_seg=20, bevel=1.0, spec_pow=36.0, spec_int=0.95)
        # Rotating screwdriver slot
        sa = ar + spin + 0.4
        cs, sn = math.cos(sa), math.sin(sa)
        draw.line([cam.proj(sx - 4.7 * cs, sy - 4.7 * sn, z0 + 3.28),
                   cam.proj(sx + 4.7 * cs, sy + 4.7 * sn, z0 + 3.28)],
                  fill=(14, 28, 58, 255), width=3)
        draw.line([cam.proj(sx - 4.5 * cs, sy - 4.5 * sn, z0 + 3.35),
                   cam.proj(sx + 4.5 * cs, sy + 4.5 * sn, z0 + 3.35)],
                  fill=(148, 198, 255, 160), width=1)


def draw_dial_plate(
    draw: ImageDraw.ImageDraw, canvas: Image.Image, cam: OrthoCamera,
    x: float, y: float, z0: float, f: float
) -> None:
    """Part 06: Guilloché Anthracite Open-Heart Dial with true see-through aperture."""
    z1 = z0 + 3.0
    r_dial = 95.5
    uc = unit_circle(56)
    outer_pts = [cam.proj(x + r_dial * ux, y + r_dial * uy, z1) for ux, uy in uc]
    bot_pts = [cam.proj(x + r_dial * ux, y + r_dial * uy, z0) for ux, uy in uc]
    xs = [p[0] for p in outer_pts] + [p[0] for p in bot_pts]
    ys = [p[1] for p in outer_pts] + [p[1] for p in bot_pts]
    bx0, by0 = int(min(xs)) - 8, int(min(ys)) - 8
    bw, bh = max(8, int(max(xs)) - bx0 + 16), max(8, int(max(ys)) - by0 + 16)

    layer = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)

    def _p(px: float, py: float, pz: float) -> Tuple[float, float]:
        gx, gy = cam.proj(px, py, pz)
        return (gx - bx0, gy - by0)

    # Outer cylindrical edge of dial plate
    for i in range(56):
        ux0, uy0 = uc[i]
        ux1, uy1 = uc[(i + 1) % 56]
        nx, ny = (ux0 + ux1) * 0.5, (uy0 + uy1) * 0.5
        if nx * cam.fx + ny * cam.fy > -0.02:
            col = cam.shade(COL_GOLD, nx, ny, 0.0, metallic=0.88, spec_pow=24.0)
            ld.polygon([_p(x + r_dial * ux0, y + r_dial * uy0, z0),
                        _p(x + r_dial * ux1, y + r_dial * uy1, z0),
                        _p(x + r_dial * ux1, y + r_dial * uy1, z1),
                        _p(x + r_dial * ux0, y + r_dial * uy0, z1)], fill=col, outline=col)

    # Radially brushed sunburst slate top
    pc = _p(x, y, z1)
    for i in range(56):
        ux0, uy0 = uc[i]
        ux1, uy1 = uc[(i + 1) % 56]
        ang = math.atan2(uy0 + uy1, ux0 + ux1)
        aniso = 0.78 + 0.36 * (math.cos(2.0 * (ang + 0.5)) ** 2)
        c_mod = (COL_DIAL[0] * aniso, COL_DIAL[1] * aniso, COL_DIAL[2] * aniso)
        col = cam.shade(c_mod, 0.0, 0.0, 1.0, metallic=0.65, spec_pow=16.0, spec_int=0.32)
        ld.polygon([pc, _p(x + r_dial * ux0, y + r_dial * uy0, z1),
                    _p(x + r_dial * ux1, y + r_dial * uy1, z1)], fill=col, outline=col)

    # Concentric guilloché rings & slanted chapter minute track
    for gr, ga in ((88.0, 75), (80.0, 105), (62.0, 42), (48.0, 34)):
        rp = [_p(x + gr * ux, y + gr * uy, z1 + 0.05) for ux, uy in uc]
        ld.line(rp + [rp[0]], fill=(168, 186, 210, ga), width=1)

    for i in range(60):
        a = i * (math.pi / 30.0)
        ca, sa = math.cos(a), math.sin(a)
        is_hr = (i % 5 == 0)
        r_a = 80.5 if is_hr else 83.2
        r_b = 88.0
        ld.line([_p(x + r_a * ca, y + r_a * sa, z1 + 0.08),
                 _p(x + r_b * ca, y + r_b * sa, z1 + 0.08)],
                fill=(232, 238, 246, 215 if is_hr else 115), width=2 if is_hr else 1)

    # Twin recessed chronograph sub-dials (9 o'clock & 6 o'clock)
    uc28 = unit_circle(28)
    for sx, sy, sr, h_ang in ((-42.0, 0.0, 21.5, f * 0.045), (0.0, -44.0, 19.5, -f * 0.018 + 1.1)):
        sp = [_p(x + sx + sr * ux, y + sy + sr * uy, z1 + 0.06) for ux, uy in uc28]
        ld.polygon(sp, fill=(18, 24, 34, 255), outline=(196, 168, 104, 185))
        for k in range(12):
            ka = k * (math.pi / 6.0)
            ld.line([_p(x + sx + (sr - 4.2) * math.cos(ka), y + sy + (sr - 4.2) * math.sin(ka), z1 + 0.1),
                     _p(x + sx + (sr - 1.2) * math.cos(ka), y + sy + (sr - 1.2) * math.sin(ka), z1 + 0.1)],
                    fill=(210, 222, 236, 170), width=2 if k % 3 == 0 else 1)
        ld.line([_p(x + sx, y + sy, z1 + 0.18),
                 _p(x + sx + (sr - 4.0) * math.cos(h_ang), y + sy + (sr - 4.0) * math.sin(h_ang), z1 + 0.18)],
                fill=(232, 72, 85, 245), width=2)
        cxp, cyp = _p(x + sx, y + sy, z1 + 0.2)
        ld.ellipse((cxp - 3, cyp - 3, cxp + 3, cyp + 3), fill=(235, 200, 118, 255))

    # Punch TRUE transparent open-heart window right over Balance Wheel (44, 10)
    hx, hy, hr = x + 44.0, y + 10.0, 27.2
    hole_pts = [_p(hx + hr * ux, hy + hr * uy, z1) for ux, uy in unit_circle(36)]
    ld.polygon(hole_pts, fill=(0, 0, 0, 0))

    # Gold beveled aperture frame around the punched open-heart cutout
    uc36 = unit_circle(36)
    for i in range(36):
        ux0, uy0 = uc36[i]
        ux1, uy1 = uc36[(i + 1) % 36]
        col = cam.shade(COL_GOLD, 0.0, 0.0, 1.0, spec_pow=30.0, spec_int=0.85)
        ld.polygon([
            _p(hx + hr * ux0, hy + hr * uy0, z1 + 0.1),
            _p(hx + (hr + 3.4) * ux0, hy + (hr + 3.4) * uy0, z1 + 0.4),
            _p(hx + (hr + 3.4) * ux1, hy + (hr + 3.4) * uy1, z1 + 0.4),
            _p(hx + hr * ux1, hy + hr * uy1, z1 + 0.1),
        ], fill=col, outline=col)
    ld.line(hole_pts + [hole_pts[0]], fill=(255, 238, 184, 220), width=2)

    # Applied faceted gold hour baton indices + Super-LumiNova dots (skip 3h window)
    for h in range(12):
        a = math.pi * 0.5 - h * (math.pi / 6.0)
        if h in (2, 3):
            continue
        ca, sa = math.cos(a), math.sin(a)
        tx, ty = -sa, ca
        hw = 2.6 if h in (0, 6, 9) else 1.8
        r_i = 65.5 if h in (0, 6, 9) else 68.5
        r_o = 79.5
        bp = [
            _p(x + r_i * ca - hw * tx, y + r_i * sa - hw * ty, z1 + 0.6),
            _p(x + r_o * ca - hw * tx, y + r_o * sa - hw * ty, z1 + 0.6),
            _p(x + r_o * ca + hw * tx, y + r_o * sa + hw * ty, z1 + 0.6),
            _p(x + r_i * ca + hw * tx, y + r_i * sa + hw * ty, z1 + 0.6),
        ]
        ld.polygon(bp, fill=(242, 206, 122, 255), outline=(120, 88, 32, 210))
        # Luminous mint Super-LumiNova strip
        ld.line([_p(x + (r_i + 2.2) * ca, y + (r_i + 2.2) * sa, z1 + 0.8),
                 _p(x + (r_o - 2.2) * ca, y + (r_o - 2.2) * sa, z1 + 0.8)],
                fill=(188, 252, 232, 235), width=2)

    # 12 o'clock miniature gold crown emblem plaque
    em = [_p(x, y + 48.0, z1 + 0.25), _p(x - 6.0, y + 39.0, z1 + 0.25),
          _p(x, y + 34.0, z1 + 0.25), _p(x + 6.0, y + 39.0, z1 + 0.25)]
    ld.polygon(em, fill=(235, 196, 108, 235), outline=(255, 240, 192, 200))

    # Crisp outer rim highlight
    top_ring = [_p(x + r_dial * ux, y + r_dial * uy, z1 + 0.1) for ux, uy in uc]
    ld.line(top_ring + [top_ring[0]], fill=(238, 208, 134, 195), width=2)
    safe_alpha_composite(canvas, layer, bx0, by0)


def draw_hand_set(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, f: float
) -> None:
    """Part 05: Three-tier Faceted Heat-Blued Dauphine Hands + Sweeping Chrono Seconds."""
    t_sec = f / FPS
    # Classic horological 10:10 hero framing with live smooth sweep
    ang_hr = math.radians(146.0 - t_sec * 0.08)
    ang_min = math.radians(32.0 - t_sec * 0.65)
    # Crisp 8 Hz mechanical stepping sweep on chronograph seconds hand
    step_t = math.floor(t_sec * 8.0) / 8.0
    ang_sec = math.radians(90.0 - step_t * 6.0 * 3.0)

    def _dauphine(ang: float, length: float, tail: float, hw: float, z: float) -> None:
        ca, sa = math.cos(ang), math.sin(ang)
        tx, ty = -sa, ca
        p_tail = cam.proj(x - tail * ca, y - tail * sa, z)
        p_tip = cam.proj(x + length * ca, y + length * sa, z)
        p_mid = cam.proj(x + 6.0 * ca, y + 6.0 * sa, z + 0.7)
        p_l = cam.proj(x + 6.0 * ca + hw * tx, y + 6.0 * sa + hw * ty, z)
        p_r = cam.proj(x + 6.0 * ca - hw * tx, y + 6.0 * sa - hw * ty, z)
        draw.polygon([p_tail, p_l, p_tip, p_mid], fill=(104, 174, 255, 255), outline=(186, 222, 255, 220))
        draw.polygon([p_tail, p_mid, p_tip, p_r], fill=(28, 72, 152, 255), outline=(14, 38, 86, 220))
        # Luminous center stripe
        draw.line([cam.proj(x + 14.0 * ca, y + 14.0 * sa, z + 0.8),
                   cam.proj(x + length * 0.74 * ca, y + length * 0.74 * sa, z + 0.8)],
                  fill=(196, 255, 236, 240), width=2)

    draw_ring_3d(draw, cam, x, y, z0, z0 + 1.4, 0.0, 6.2, COL_SILVER, n_seg=16)
    _dauphine(ang_hr, 52.0, 14.0, 5.2, z0 + 1.1)
    _dauphine(ang_min, 78.0, 16.0, 4.1, z0 + 2.2)

    # Chronograph crimson seconds hand with open ring counterweight
    cs, sn = math.cos(ang_sec), math.sin(ang_sec)
    draw.line([cam.proj(x - 24.0 * cs, y - 24.0 * sn, z0 + 3.2),
               cam.proj(x + 83.0 * cs, y + 83.0 * sn, z0 + 3.2)],
              fill=(236, 74, 88, 255), width=3)
    cw_x, cw_y = x - 20.0 * cs, y - 20.0 * sn
    cw_pts = [cam.proj(cw_x + 4.4 * ux, cw_y + 4.4 * uy, z0 + 3.25) for ux, uy in unit_circle(14)]
    draw.line(cw_pts + [cw_pts[0]], fill=(236, 74, 88, 255), width=3)
    # Central gold pinion cap
    draw_ring_3d(draw, cam, x, y, z0 + 2.6, z0 + 4.2, 0.0, 4.4, COL_GOLD, n_seg=16, bevel=0.5)


def draw_optical_aperture(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, e: float, f: float
) -> None:
    """Part 04: 7-Blade Precision Camera / Optical Iris Diaphragm Ring."""
    z1 = z0 + 3.2
    # Outer retaining ring (back half)
    draw_ring_3d(draw, cam, x, y, z0, z1, 86.0, 102.0, COL_GUNMETAL,
                 n_seg=48, bevel=0.8, half="back", rim_highlight=False)

    # Animated iris stop-down: wide open when assembled, dramatically stopped down during showcase
    stop_wave = 0.0
    if 116.0 < f < 217.0:
        u = (f - 116.0) / 101.0
        stop_wave = 0.24 * math.sin(u * math.pi * 2.0) ** 2
    r_outer = 88.2
    r_v = 84.5 - 37.5 * smootherstep(min(1.0, e * 1.15)) - 13.0 * stop_wave
    r_v = max(31.0, min(85.0, r_v))

    n_blades = 7
    step = (2.0 * math.pi) / n_blades
    twist = 0.18 + 0.45 * e
    z_b = z0 + 1.6

    blade_edges: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for k in range(n_blades):
        a0 = twist + k * step
        a1 = twist + (k + 1) * step
        vx0, vy0 = r_v * math.cos(a0), r_v * math.sin(a0)
        vx1, vy1 = r_v * math.cos(a1), r_v * math.sin(a1)
        dx, dy = vx1 - vx0, vy1 - vy0
        dl = math.hypot(dx, dy) + 1e-12
        dx, dy = dx / dl, dy / dl
        # Exact ray-circle intersection |V0 + t*d|^2 = r_outer^2
        b_dot = vx0 * dx + vy0 * dy
        c_val = vx0 * vx0 + vy0 * vy0 - r_outer * r_outer
        t_hit = -b_dot + math.sqrt(max(0.0, b_dot * b_dot - c_val))
        ex, ey = vx0 + t_hit * dx, vy0 + t_hit * dy
        ang_end = math.atan2(ey, ex)
        ang_start = a0 - 0.16
        # Ensure arc walks backward from ang_end to ang_start cleanly
        while ang_end < ang_start:
            ang_end += 2.0 * math.pi
        arc_pts: List[Tuple[float, float]] = []
        n_arc = 6
        for ai in range(n_arc + 1):
            aa = ang_end - (ang_end - ang_start) * (ai / n_arc)
            arc_pts.append((x + r_outer * math.cos(aa), y + r_outer * math.sin(aa)))
        poly = [(x + vx0, y + vy0), (x + vx1, y + vy1), (x + ex, y + ey)] + arc_pts[1:]
        shade_shift = 0.76 + 0.24 * ((k % 3) * 0.42 + 0.12 * math.cos(a0 + 0.8))
        b_col = cam.shade((72.0 * shade_shift, 82.0 * shade_shift, 98.0 * shade_shift),
                          0.0, 0.0, 1.0, metallic=0.78, spec_pow=26.0, spec_int=0.55)
        proj_poly = [cam.proj(px, py, z_b) for px, py in poly]
        draw.polygon(proj_poly, fill=b_col, outline=(42, 48, 58, 220))
        p_s = cam.proj(x + vx0, y + vy0, z_b + 0.15)
        p_e = cam.proj(x + ex, y + ey, z_b + 0.15)
        draw.line([p_s, p_e], fill=(164, 212, 232, 200), width=2)
        blade_edges.append((p_s, p_e))

    # Redraw blade 0 inner edge highlight for cyclic overlap polish
    if blade_edges:
        draw.line([blade_edges[0][0], blade_edges[0][1]], fill=(182, 228, 245, 220), width=2)

    # Outer retaining ring (front half) + 7 copper actuation pivot pins
    draw_ring_3d(draw, cam, x, y, z0, z1, 86.0, 102.0, COL_GUNMETAL,
                 n_seg=48, bevel=0.8, half="front", rim_highlight=True)
    for k in range(n_blades):
        a = twist + k * step
        px, py = x + 94.0 * math.cos(a), y + 94.0 * math.sin(a)
        draw_ring_3d(draw, cam, px, py, z1, z1 + 0.9, 0.0, 2.5, COL_COPPER,
                     n_seg=10, rim_highlight=False)


def draw_tachymeter_bezel(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, e: float
) -> None:
    """Part 03: Knurled DLC Titanium Tachymeter Bezel with 60 engraved ticks & crimson 12h pip."""
    rot = e * math.radians(28.0)  # twists cleanly on unlock
    z1 = z0 + 8.0
    # Fluted titanium grip outer wall + matte black DLC ceramic insert top
    draw_ring_3d(draw, cam, x, y, z0, z1, 87.5, 114.5, COL_TI, top_rgb=COL_DLC,
                 n_seg=72, bevel=1.8, knurl_n=36, knurl_amp=1.35, rot=rot,
                 metallic=0.84, spec_pow=24.0, spec_int=0.72)
    # Inner chamfered silver lip
    draw_ring_3d(draw, cam, x, y, z1 - 0.8, z1 + 0.2, 86.2, 89.2, COL_SILVER,
                 n_seg=48, rim_highlight=False)
    # 60 calibrated tachymeter ticks + cardinal gold accents
    for i in range(60):
        a = rot + math.pi * 0.5 - i * (math.pi / 30.0)
        ca, sa = math.cos(a), math.sin(a)
        if i == 0:
            # Iconic horological crimson 12 o'clock triangle marker
            tx, ty = -sa, ca
            tri = [
                cam.proj(x + 90.5 * ca, y + 90.5 * sa, z1 + 0.3),
                cam.proj(x + 109.0 * ca - 6.8 * tx, y + 109.0 * sa - 6.8 * ty, z1 + 0.3),
                cam.proj(x + 109.0 * ca + 6.8 * tx, y + 109.0 * sa + 6.8 * ty, z1 + 0.3),
            ]
            draw.polygon(tri, fill=(234, 68, 82, 255), outline=(255, 196, 200, 220))
            lx, ly = cam.proj(x + 102.0 * ca, y + 102.0 * sa, z1 + 0.45)
            draw.ellipse((lx - 3.2, ly - 3.2, lx + 3.2, ly + 3.2), fill=(214, 255, 240, 255))
            continue
        is_maj = (i % 5 == 0)
        is_card = (i % 15 == 0)
        r_a = 92.0 if is_maj else 96.5
        r_b = 109.5 if is_card else (107.5 if is_maj else 104.5)
        col = (242, 210, 128, 245) if is_card else ((236, 242, 250, 230) if is_maj else (164, 178, 196, 155))
        draw.line([cam.proj(x + r_a * ca, y + r_a * sa, z1 + 0.25),
                   cam.proj(x + r_b * ca, y + r_b * sa, z1 + 0.25)],
                  fill=col, width=4 if is_card else (3 if is_maj else 1))


def draw_bezel_gasket(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float
) -> None:
    """Part 02: Viton Elastomer Waterproof Seal O-Ring."""
    draw_ring_3d(draw, cam, x, y, z0, z0 + 2.4, 91.5, 97.5, COL_RUBBER,
                 top_rgb=(46, 56, 66), n_seg=48, bevel=0.8, metallic=0.2,
                 spec_pow=14.0, spec_int=0.42)
    # Subtle teal anti-friction coating glint on top crest
    crest = [cam.proj(x + 94.5 * ux, y + 94.5 * uy, z0 + 2.45) for ux, uy in unit_circle(48)]
    draw.line(crest + [crest[0]], fill=(92, 225, 230, 110), width=1)


def draw_sapphire_crystal(
    canvas: Image.Image, cam: OrthoCamera, x: float, y: float, z0: float, f: float
) -> None:
    """Part 01: AR-Coated Domed Optical Sapphire Crystal with animated specular sweep."""
    r = 95.5
    dome_h = 8.2
    uc = unit_circle(56)
    ring_bot = [cam.proj(x + r * ux, y + r * uy, z0) for ux, uy in uc]
    ring_top = [cam.proj(x + r * ux, y + r * uy, z0 + 3.2) for ux, uy in uc]
    peak = cam.proj(x, y, z0 + 3.2 + dome_h)
    xs = [p[0] for p in ring_bot] + [p[0] for p in ring_top] + [peak[0]]
    ys = [p[1] for p in ring_bot] + [p[1] for p in ring_top] + [peak[1]]
    bx0, by0 = int(min(xs)) - 8, int(min(ys)) - 8
    bw, bh = max(8, int(max(xs)) - bx0 + 16), max(8, int(max(ys)) - by0 + 16)

    gl = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gl)

    def _p(px: float, py: float, pz: float) -> Tuple[float, float]:
        gx, gy = cam.proj(px, py, pz)
        return (gx - bx0, gy - by0)

    # Thick optical refractive vertical edge wall
    for i in range(56):
        ux0, uy0 = uc[i]
        ux1, uy1 = uc[(i + 1) % 56]
        nx, ny = (ux0 + ux1) * 0.5, (uy0 + uy1) * 0.5
        if nx * cam.fx + ny * cam.fy > -0.05:
            hi = max(0.0, nx * LIGHT_KEY[0] + ny * LIGHT_KEY[1])
            al = int(95 + 95 * hi)
            col = (clamp_u8(130 + 115 * hi), clamp_u8(216 + 38 * hi), 255, al)
            gd.polygon([_p(x + r * ux0, y + r * uy0, z0),
                        _p(x + r * ux1, y + r * uy1, z0),
                        _p(x + r * ux1, y + r * uy1, z0 + 3.4),
                        _p(x + r * ux0, y + r * uy0, z0 + 3.4)], fill=col)

    # Sheer anti-reflective cyan dome layers (concentric rings for curved optical feel)
    dome_mask = Image.new("L", (bw, bh), 0)
    top_loc = [_p(x + r * ux, y + r * uy, z0 + 3.4) for ux, uy in uc]
    ImageDraw.Draw(dome_mask).polygon(top_loc, fill=255)
    gd.polygon(top_loc, fill=(116, 206, 250, 38))

    for frac, al in ((0.88, 22), (0.72, 14), (0.48, 12)):
        rr = r * frac
        zz = z0 + 3.4 + dome_h * (1.0 - frac * frac)
        rp = [_p(x + rr * ux, y + rr * uy, zz) for ux, uy in uc]
        gd.polygon(rp, fill=(176, 234, 255, al))

    # Sweeping luxury studio softbox specular reflection clipped to crystal dome
    spec = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spec)
    # Periodic smooth glint sweeps (prominent on intro, showcase, and final locked hero!)
    if f < 28.0:
        sweep = -1.2 + 2.4 * (f / 28.0)
    elif f >= 302.0:
        sweep = -1.35 + 2.7 * ((f - 302.0) / 30.0)
    else:
        sweep = -0.35 + 0.55 * math.sin(f * 0.042)
    off = sweep * 108.0
    for band_off, hw, al in ((off, 21.0, 56), (off + 28.0, 6.5, 44)):
        bpts = [
            _p(x + band_off - hw - 65, y - 98, z0 + 7.2),
            _p(x + band_off + hw - 65, y - 98, z0 + 7.2),
            _p(x + band_off + hw + 65, y + 98, z0 + 7.2),
            _p(x + band_off - hw + 65, y + 98, z0 + 7.2),
        ]
        sd.polygon(bpts, fill=(236, 250, 255, al))
    # Clip specular to dome mask using NumPy-free channel min via composite
    spec_a = spec.split()[3]
    clipped_a = Image.fromarray(
        np.minimum(np.asarray(spec_a, dtype=np.uint8), np.asarray(dome_mask, dtype=np.uint8))
    )
    spec.putalpha(clipped_a)
    gl.alpha_composite(spec)

    # Crisp curved AR-coated perimeter bevel highlights & crescent rim glints
    gd.line(top_loc + [top_loc[0]], fill=(172, 232, 255, 195), width=3)
    in_loc = [_p(x + (r - 4.5) * ux, y + (r - 4.5) * uy, z0 + 4.4) for ux, uy in uc]
    gd.line(in_loc + [in_loc[0]], fill=(255, 255, 255, 115), width=1)
    # Upper-left bright Fresnel arc
    arc_pts = [_p(x + (r - 9.0) * math.cos(a), y + (r - 9.0) * math.sin(a), z0 + 5.6)
               for a in [math.radians(d) for d in range(118, 198, 4)]]
    gd.line(arc_pts, fill=(255, 255, 255, 165), width=3)
    safe_alpha_composite(canvas, gl, bx0, by0)


def draw_crown_and_stem(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, e: float
) -> None:
    """Part 16: Fluted Grade-5 Titanium Screw-Down Crown & Threaded Winding Stem (+X axis)."""
    axis = (1.0, 0.0, 0.0)
    spin = e * 5.0 * math.pi  # unscrews 2.5 full turns
    # Winding stem + clutch pinion (retracted smoothly when assembled inside case wall)
    stem_len = 52.0 * min(1.0, e * 1.45)
    if stem_len > 2.0:
        p_stem = (x - stem_len, y, z0)
        draw_axial_cyl_3d(draw, cam, p_stem, axis, 4.6, min(8.0, stem_len * 0.25),
                          COL_GOLD, n_seg=14, flutes=10, flute_amp=0.65, spin=spin)
        draw_axial_cyl_3d(draw, cam, p_stem, axis, 2.3, stem_len, COL_SILVER, n_seg=14)
        # Waterproof black O-ring & crimson anodized collar
        draw_axial_cyl_3d(draw, cam, (x - 8.5, y, z0), axis, 5.8, 3.0, COL_RUBBER,
                          n_seg=18, metallic=0.2)
    draw_axial_cyl_3d(draw, cam, (x - 3.0, y, z0), axis, 8.4, 4.5, COL_CRIMSON,
                      n_seg=22, metallic=0.45)
    # Wide fluted titanium crown body
    draw_axial_cyl_3d(draw, cam, (x + 1.2, y, z0), axis, 15.2, 16.5, COL_TI,
                      n_seg=40, flutes=20, flute_amp=1.25, spin=spin,
                      cap_rgb=COL_SILVER)
    # Small gold embossed hexagon logo on crown end face (when facing camera)
    if cam.fx > 0.05:
        ex = x + 18.0
        hp = [cam.proj(ex, y + 6.2 * math.cos(spin + k * math.pi / 3.0),
                       z0 + 6.2 * math.sin(spin + k * math.pi / 3.0)) for k in range(6)]
        draw.polygon(hp, fill=(232, 194, 108, 225), outline=(255, 240, 192, 235))


def draw_chrono_pusher(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, x: float, y: float, z0: float, e: float
) -> None:
    """Part 17: Radial Chrono Start/Reset Pusher with live 3D helical gold return spring."""
    ar = math.radians(-32.0)
    ax, ay = math.cos(ar), math.sin(ar)
    axis = (ax, ay, 0.0)
    ux, uy = -ay, ax

    # Live extending 3D helical gold coil spring
    spring_len = 34.0 * min(1.0, e * 1.5)
    if spring_len > 2.5:
        p_base = (x - spring_len, y - 0.0, z0)
        # Inner steel plunger rod
        draw_axial_cyl_3d(draw, cam, (x - spring_len * ax, y - spring_len * ay, z0),
                          axis, 2.0, spring_len, COL_SILVER, n_seg=12)
        n_s = 68
        turns = 5.5
        r_c = 5.2
        segs: List[Tuple[float, Tuple[float, float], Tuple[float, float], Tuple[int, int, int, int]]] = []
        pts3: List[Tuple[float, float, float, float, float, float]] = []
        for i in range(n_s):
            u = i / (n_s - 1)
            th = u * turns * 2.0 * math.pi
            ct, st = math.cos(th), math.sin(th)
            dist = -spring_len + u * spring_len
            px = x + dist * ax + r_c * ct * ux
            py = y + dist * ay + r_c * ct * uy
            pz = z0 + r_c * st
            pts3.append((px, py, pz, ct * ux, ct * uy, st))
        for i in range(n_s - 1):
            a0, a1 = pts3[i], pts3[i + 1]
            col = cam.shade(COL_GOLD, (a0[3] + a1[3]) * 0.5, (a0[4] + a1[4]) * 0.5,
                            (a0[5] + a1[5]) * 0.5, spec_pow=28.0, spec_int=0.85)
            d = cam.depth((a0[0] + a1[0]) * 0.5, (a0[1] + a1[1]) * 0.5, (a0[2] + a1[2]) * 0.5)
            segs.append((d, cam.proj(a0[0], a0[1], a0[2]), cam.proj(a1[0], a1[1], a1[2]), col))
        segs.sort(key=lambda s: s[0])
        for _, q0, q1, col in segs:
            draw.line([q0, q1], fill=col, width=3)

    # Threaded collar + crimson anodized seal ring + flared brushed mushroom plunger cap
    draw_axial_cyl_3d(draw, cam, (x - 1.5 * ax, y - 1.5 * ay, z0), axis, 6.2, 5.5,
                      COL_GUNMETAL, n_seg=18)
    draw_axial_cyl_3d(draw, cam, (x + 3.8 * ax, y + 3.8 * ay, z0), axis, 7.0, 3.0,
                      COL_CRIMSON, n_seg=18, metallic=0.4)
    draw_axial_cyl_3d(draw, cam, (x + 6.6 * ax, y + 6.6 * ay, z0), axis, 10.6, 8.8,
                      COL_SILVER, n_seg=24, cap_rgb=COL_TI)


def draw_lock_pulse_rings(
    draw: ImageDraw.ImageDraw, cam: OrthoCamera, f: float,
    states: Dict[str, Tuple[float, float, float, float]]
) -> None:
    """Crisp expanding detent confirmation rings on unlock and reassembly seating."""
    # Unlock pulse at frame 23..35
    if 22.0 <= f <= 36.0:
        u = (f - 22.0) / 14.0
        al = int((1.0 - u) * (1.0 - u) * 185)
        rr = 114.0 + u * 42.0
        pts = [cam.proj(rr * ux, rr * uy, 14.0) for ux, uy in unit_circle(48)]
        draw.line(pts + [pts[0]], fill=(92, 225, 230, al), width=3)

    # Per-part seating rings during reassembly
    for p in PARTS:
        t_lock = p.ret_start + p.ret_dur
        if t_lock - 1.0 <= f <= t_lock + 10.0:
            u = max(0.0, (f - (t_lock - 1.0)) / 11.0)
            al = int((1.0 - u) ** 2 * 155)
            if al < 6:
                continue
            px, py, pz, _ = states[p.code]
            rad = (26.0 if p.code in ("09", "10", "11", "13", "14", "15", "16", "17") else 92.0) + u * 26.0
            c = p.accent
            pts = [cam.proj(px + rad * ux, py + rad * uy, pz + p.height * 0.5) for ux, uy in unit_circle(36)]
            draw.line(pts + [pts[0]], fill=(c[0], c[1], c[2], al), width=2)

    # Authoritative master lock ring at frame 301..322
    if 301.0 <= f <= 324.0:
        u = (f - 301.0) / 23.0
        al = int((1.0 - u) ** 2 * 210)
        rr = 112.0 + u * 64.0
        pts = [cam.proj(rr * ux, rr * uy, 18.0) for ux, uy in unit_circle(56)]
        draw.line(pts + [pts[0]], fill=(74, 222, 158, al), width=4)


# ---------------------------------------------------------------------------
# Leader-Line 3D Anchor Points (Camera-Aligned Tangent Edges -> Zero Crossings)
# ---------------------------------------------------------------------------
def part_anchor_3d(
    p: PartSpec, st: Tuple[float, float, float, float], cam: OrthoCamera
) -> Tuple[float, float, float]:
    x, y, z, e = st
    sgn = -1.0 if p.side == "L" else 1.0
    c = p.code
    if c == "01":
        r, dz = 95.0, 4.0
    elif c == "02":
        r, dz = 96.5, 1.2
    elif c == "03":
        r, dz = 114.0, 4.5
    elif c == "04":
        r, dz = 101.0, 1.8
    elif c == "05":
        r, dz = 54.0, 2.4
    elif c == "06":
        r, dz = 95.0, 1.8
    elif c == "07":
        # Anchor directly onto front/back-left screw at 138 deg
        sr = 67.0 + 7.0 * e
        ar = math.radians(138.0)
        return (x + sr * math.cos(ar), y + sr * math.sin(ar), z + 2.2)
    elif c == "08":
        return (x - 48.0, y + 26.0, z + 2.2)
    elif c == "09":
        r, dz = 29.0, 2.0
    elif c == "10":
        return (x + 14.0, y + 6.0, z + 1.5)
    elif c == "11":
        r, dz = 22.0, 1.8
    elif c == "12":
        r, dz = 44.0, 2.0
    elif c == "13":
        return (x - 28.0, y - 4.0, z + 1.6)
    elif c == "14":
        r, dz = 36.0, 5.2
    elif c == "15":
        r, dz = 32.0, 2.2
    elif c == "16":
        return (x + 17.5, y, z)
    elif c == "17":
        ar = math.radians(-32.0)
        return (x + 15.0 * math.cos(ar), y + 15.0 * math.sin(ar), z)
    elif c == "18":
        r, dz = 96.5, 4.0
    elif c == "19":
        r, dz = 116.0, 17.0
    else:  # "20"
        r, dz = 111.5, 3.8
    return (x + sgn * r * cam.rx, y + sgn * r * cam.ry, z + dz)


def label_row_y(slot: int) -> float:
    return 94.0 + slot * 58.6


def active_showcase_group(f: float) -> Optional[int]:
    if 120.0 <= f <= 214.0:
        idx = int((f - 120.0) / 18.8)
        return min(4, max(0, idx))
    return None


# ---------------------------------------------------------------------------
# Full Frame Renderer (2x Supersampled Assembly + Crisp 1x Typography HUD)
# ---------------------------------------------------------------------------
def render_frame_rgb(
    frame_idx: int,
    bg_f32: np.ndarray,
    fonts: Dict[str, ImageFont.FreeTypeFont],
) -> bytes:
    f = float(frame_idx)
    t_sec = f / FPS
    cam = OrthoCamera(f)

    states: Dict[str, Tuple[float, float, float, float]] = {p.code: part_pos(p, f) for p in PARTS}
    avg_e = sum(st[3] for st in states.values()) / len(PARTS)

    # Live mechanical kinematics (4 Hz Swiss balance oscillation = 28,800 vph!)
    osc = 0.50 * math.sin(t_sec * 4.0 * 2.0 * math.pi)
    rock = 0.22 * math.tanh(3.8 * math.sin(t_sec * 4.0 * 2.0 * math.pi))
    rot_escape = t_sec * 1.45 + 0.04 * math.sin(t_sec * 8.0 * 2.0 * math.pi)
    rot_center = t_sec * 0.24
    rot_third = -rot_center * 1.65
    rot_barrel = -t_sec * 0.14
    rot_ratchet = rot_barrel

    # 2x supersampled RGBA viewport for razor-sharp polygons, gears, iris, glass & diagonal lines
    vp2 = Image.new("RGBA", (VP_W * SS, VP_H * SS), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(vp2)

    draw_floor_reticle(d2, vp2, cam, avg_e, f)
    draw_coaxial_guides(d2, cam, states)

    # Exact painter's-order Z-layer sorting with split hollow Case Middle Ring (19)
    c_x, c_y, c_z0, _ = states["19"]
    c_z1 = c_z0 + 34.0
    draw_queue: List[Tuple[float, float, str]] = [
        (c_z0 - 0.5, -1e6, "19_back"),
        (c_z1 + 0.5, 1e6, "19_front"),
    ]
    for p in PARTS:
        if p.code == "19":
            continue
        px, py, pz, _ = states[p.code]
        z_key = pz + p.height * 0.5
        cd = cam.depth(px, py, z_key)
        if p.code == "16" and (c_z0 - 16.0 <= pz <= c_z1 + 16.0):
            z_key = (c_z1 + 1.1) if cam.fx >= 0.0 else (c_z0 - 1.1)
        elif p.code == "17" and (c_z0 - 14.0 <= pz <= c_z1 + 14.0):
            pa = math.radians(-32.0)
            in_front = (math.cos(pa) * cam.fx + math.sin(pa) * cam.fy) >= 0.0
            z_key = (c_z1 + 1.2) if in_front else (c_z0 - 1.2)
        draw_queue.append((z_key, cd, p.code))
    draw_queue.sort(key=lambda item: (item[0], item[1]))

    for _, _, key in draw_queue:
        if key == "19_back":
            draw_case_middle_half(d2, cam, c_x, c_y, c_z0, "back")
        elif key == "19_front":
            draw_case_middle_half(d2, cam, c_x, c_y, c_z0, "front")
        else:
            px, py, pz, pe = states[key]
            if key == "20":
                draw_caseback(d2, vp2, cam, px, py, pz, pe)
            elif key == "18":
                draw_mainplate(d2, cam, px, py, pz)
            elif key == "14":
                draw_mainspring_barrel(d2, cam, px, py, pz, rot_barrel)
            elif key == "13":
                draw_third_fourth_gears(d2, cam, px, py, pz, rot_third)
            elif key == "12":
                draw_center_wheel(d2, cam, px, py, pz, rot_center)
            elif key == "11":
                draw_escape_wheel(d2, cam, px, py, pz, rot_escape)
            elif key == "10":
                draw_anchor_escapement(d2, cam, px, py, pz, rock)
            elif key == "09":
                draw_balance_wheel(d2, cam, px, py, pz, osc)
            elif key == "15":
                draw_ratchet_wheel(d2, cam, px, py, pz, rot_ratchet)
            elif key == "08":
                draw_gear_train_bridge(d2, vp2, cam, px, py, pz)
            elif key == "07":
                draw_retaining_screws(d2, cam, px, py, pz, pe)
            elif key == "06":
                draw_dial_plate(d2, vp2, cam, px, py, pz, f)
            elif key == "05":
                draw_hand_set(d2, cam, px, py, pz, f)
            elif key == "04":
                draw_optical_aperture(d2, cam, px, py, pz, pe, f)
            elif key == "03":
                draw_tachymeter_bezel(d2, cam, px, py, pz, pe)
            elif key == "02":
                draw_bezel_gasket(d2, cam, px, py, pz)
            elif key == "01":
                draw_sapphire_crystal(vp2, cam, px, py, pz, f)
            elif key == "16":
                draw_crown_and_stem(d2, cam, px, py, pz, pe)
            elif key == "17":
                draw_chrono_pusher(d2, cam, px, py, pz, pe)

    draw_lock_pulse_rings(d2, cam, f, states)

    # Anti-aliased CAD elbow leader lines & 3D anchor target pips inside 2x viewport
    hi_grp = active_showcase_group(f)
    for p in PARTS:
        la = part_label_alpha(p, f)
        if la < 0.02:
            continue
        is_hi = (hi_grp is not None and p.group == hi_grp)
        dim = 1.0 if (hi_grp is None or is_hi) else 0.72
        al_line = int(la * dim * (232 if is_hi else 168))

        ax3, ay3, az3 = part_anchor_3d(p, states[p.code], cam)
        tx, ty = cam.proj(ax3, ay3, az3)
        ry = (label_row_y(p.slot) - VP_Y0) * SS
        sx = (264.0 - VP_X0) * SS if p.side == "L" else (1016.0 - VP_X0) * SS
        ex = (296.0 - VP_X0) * SS if p.side == "L" else (984.0 - VP_X0) * SS

        # Progressive polyline draw-out from part anchor to label shelf
        pts_full = [(tx, ty), (ex, ry), (sx, ry)]
        seg0 = math.hypot(ex - tx, ry - ty)
        seg1 = abs(sx - ex)
        tot = max(1e-3, seg0 + seg1)
        reach = tot * min(1.0, la * 1.25)
        ac = p.accent if is_hi else blend_rgb(p.accent, (195.0, 212.0, 228.0), 0.35)
        lw = 3 if is_hi else 2
        if reach <= seg0:
            u = reach / max(1e-3, seg0)
            mx, my = tx + (ex - tx) * u, ty + (ry - ty) * u
            d2.line([(tx, ty), (mx, my)], fill=(6, 9, 14, int(al_line * 0.75)), width=lw + 2)
            d2.line([(tx, ty), (mx, my)], fill=rgba(ac, al_line), width=lw)
        else:
            u = (reach - seg0) / max(1e-3, seg1)
            mx = ex + (sx - ex) * u
            poly_l = [(tx, ty), (ex, ry), (mx, ry)]
            d2.line(poly_l, fill=(6, 9, 14, int(al_line * 0.75)), width=lw + 2)
            d2.line(poly_l, fill=rgba(ac, al_line), width=lw)

        # Target ring + dark halo at 3D anchor point
        rr = 7.2 if is_hi else 5.6
        d2.ellipse((tx - rr - 2, ty - rr - 2, tx + rr + 2, ty + rr + 2),
                   fill=(8, 12, 18, int(la * 210)))
        d2.ellipse((tx - rr, ty - rr, tx + rr, ty + rr),
                   outline=rgba(p.accent, int(la * 245)), width=2)
        d2.ellipse((tx - 2.6, ty - 2.6, tx + 2.6, ty + 2.6),
                   fill=(248, 252, 255, int(la * 250)))

    # Downsample 2x supersampled viewport to 1x with LANCZOS and vector-blend over studio backdrop
    vp1 = vp2.resize((VP_W, VP_H), RESAMPLE_HQ)
    vp_arr = np.asarray(vp1, dtype=np.float32)
    alpha = vp_arr[:, :, 3] * (1.0 / 255.0)  # (VP_H, VP_W)

    comp = bg_f32.copy()
    roi = comp[VP_Y0:VP_Y0 + VP_H, VP_X0:VP_X0 + VP_W]
    comp[VP_Y0:VP_Y0 + VP_H, VP_X0:VP_X0 + VP_W] = (
        roi * (1.0 - alpha[:, :, None]) + vp_arr[:, :, :3] * alpha[:, :, None]
    )

    frame_img = Image.fromarray(np.clip(comp, 0.0, 255.0).astype(np.uint8), mode="RGB")
    hud = ImageDraw.Draw(frame_img, "RGBA")

    # -----------------------------------------------------------------------
    # 1x Razor-Sharp Callout Labels (10 Left + 10 Right = All 20 Parts)
    # -----------------------------------------------------------------------
    for p in PARTS:
        la = part_label_alpha(p, f)
        if la < 0.02:
            continue
        is_hi = (hi_grp is not None and p.group == hi_grp)
        dim = 1.0 if (hi_grp is None or is_hi) else 0.78
        a_main = int(la * dim * 252)
        a_sub = int(la * dim * 195)
        ry = label_row_y(p.slot)
        ac = p.accent

        if p.side == "L":
            px0, px1 = 22.0, 264.0
            slide = -10.0 * (1.0 - la)
            hud.rounded_rectangle(
                (px0 + slide, ry - 17.5, px1 + slide, ry + 17.5), radius=4,
                fill=(10, 15, 23, int(la * (206 if is_hi else 160))),
                outline=rgba(ac, int(la * (190 if is_hi else 56))), width=1,
            )
            # Crisp accent bar on inner edge
            hud.rectangle((px1 - 3.0 + slide, ry - 14.0, px1 + slide, ry + 14.0),
                          fill=rgba(ac, int(la * (255 if is_hi else 195))))
            # Part index badge
            hud.rounded_rectangle(
                (px1 - 30.0 + slide, ry - 9.0, px1 - 7.0 + slide, ry + 9.0), radius=3,
                fill=rgba(ac, int(la * (58 if is_hi else 30))),
                outline=rgba(ac, int(la * (215 if is_hi else 120))), width=1,
            )
            draw_text_aligned(hud, px1 - 18.5 + slide, ry, p.code, fonts["code"],
                              rgba(ac if is_hi else blend_rgb(ac, (255, 255, 255), 0.38), a_main), "center")
            draw_text_aligned(hud, px1 - 36.0 + slide, ry - 5.5, p.name, fonts["label"],
                              rgba(COL_TEXT, a_main), "right")
            draw_text_aligned(hud, px1 - 36.0 + slide, ry + 7.2, p.sub, fonts["sub"],
                              rgba(COL_SUB, a_sub), "right")
        else:
            px0, px1 = 1016.0, 1258.0
            slide = 10.0 * (1.0 - la)
            hud.rounded_rectangle(
                (px0 + slide, ry - 17.5, px1 + slide, ry + 17.5), radius=4,
                fill=(10, 15, 23, int(la * (206 if is_hi else 160))),
                outline=rgba(ac, int(la * (190 if is_hi else 56))), width=1,
            )
            hud.rectangle((px0 + slide, ry - 14.0, px0 + 3.0 + slide, ry + 14.0),
                          fill=rgba(ac, int(la * (255 if is_hi else 195))))
            hud.rounded_rectangle(
                (px0 + 7.0 + slide, ry - 9.0, px0 + 30.0 + slide, ry + 9.0), radius=3,
                fill=rgba(ac, int(la * (58 if is_hi else 30))),
                outline=rgba(ac, int(la * (215 if is_hi else 120))), width=1,
            )
            draw_text_aligned(hud, px0 + 18.5 + slide, ry, p.code, fonts["code"],
                              rgba(ac if is_hi else blend_rgb(ac, (255, 255, 255), 0.38), a_main), "center")
            draw_text_aligned(hud, px0 + 36.0 + slide, ry - 5.5, p.name, fonts["label"],
                              rgba(COL_TEXT, a_main), "left")
            draw_text_aligned(hud, px0 + 36.0 + slide, ry + 7.2, p.sub, fonts["sub"],
                              rgba(COL_SUB, a_sub), "left")

    # -----------------------------------------------------------------------
    # Minimal Cinema Engineering HUD (Header & Bottom Timeline)
    # -----------------------------------------------------------------------
    # Subtle top/bottom hairline rules & corner calibration brackets
    hud.line([(22, 54), (1258, 54)], fill=(92, 225, 230, 38), width=1)
    hud.line([(22, 672), (1258, 672)], fill=(92, 225, 230, 38), width=1)
    for bx, by, sx, sy in ((14, 14, 1, 1), (1266, 14, -1, 1),
                           (14, 706, 1, -1), (1266, 706, -1, -1)):
        hud.line([(bx, by), (bx + sx * 12, by)], fill=(92, 225, 230, 95), width=1)
        hud.line([(bx, by), (bx, by + sy * 12)], fill=(92, 225, 230, 95), width=1)

    # Top-left title block
    hud.rectangle((24, 19, 28, 45), fill=rgba(COL_GOLD, 240))
    draw_text_aligned(hud, 37, 26, "CALIBRE AG-01", fonts["title"], rgba(COL_TEXT, 248), "left")
    draw_text_aligned(hud, 37, 42, "CHRONO-OPTIC ASSEMBLY  ·  20 PARTS  ·  3D ISOMETRIC",
                      fonts["subtitle"], rgba(COL_SUB, 210), "left")

    # Phase status pill (top-right)
    if frame_idx < 28:
        st_txt, st_col = "ASSEMBLED · HERO", COL_GOLD
    elif frame_idx < 116:
        st_txt, st_col = "DISASSEMBLING", COL_CYAN
    elif frame_idx < 217:
        st_txt, st_col = "ORBITAL SHOWCASE", COL_GOLD
    elif frame_idx < 302:
        st_txt, st_col = "REASSEMBLING", COL_CRIMSON
    else:
        st_txt, st_col = "LOCKED · 20/20 SEATED", COL_EMERALD

    pill_w = 186
    px_r = 1256
    hud.rounded_rectangle((px_r - pill_w, 17, px_r, 38), radius=10,
                          fill=(12, 18, 27, 215), outline=rgba(st_col, 165), width=1)
    pulse = 0.65 + 0.35 * math.sin(f * 0.35)
    hud.ellipse((px_r - pill_w + 10, 23.5, px_r - pill_w + 18, 31.5),
                fill=rgba(st_col, int(255 * pulse)))
    draw_text_aligned(hud, px_r - pill_w + 25, 27.5, st_txt, fonts["status"],
                      rgba(st_col, 245), "left")

    tc = f"F {frame_idx + 1:03d}/{TOTAL_FRAMES}  ·  00:{t_sec:05.2f}  ·  {FPS} FPS"
    draw_text_aligned(hud, px_r, 45.5, tc, fonts["tiny"], rgba(COL_SUB, 200), "right")

    # Showcase subsystem pills (compact horizontal strip directly under top rule)
    if hi_grp is not None:
        env = min(1.0, (f - 120.0) / 8.0, (214.0 - f) / 8.0)
        tot_w = 5 * 108 + 4 * 8
        start_x = (WIDTH - tot_w) * 0.5
        for gi, (gname, gcol) in enumerate(SUBSYSTEMS):
            gx = start_x + gi * 116
            act = (gi == hi_grp)
            hud.rounded_rectangle(
                (gx, 21, gx + 108, 39), radius=4,
                fill=rgba(gcol, int(env * (48 if act else 12))),
                outline=rgba(gcol, int(env * (220 if act else 55))), width=1,
            )
            draw_text_aligned(hud, gx + 54, 30, gname, fonts["sub"],
                              rgba(COL_TEXT if act else COL_SUB, int(env * (250 if act else 150))), "center")

    # Bottom telemetry bar & phase timeline
    exp_pct = int(round(avg_e * 100.0))
    draw_text_aligned(hud, 26, 691, f"EXP {exp_pct:03d}%", fonts["hud_b"],
                      rgba(COL_CYAN if exp_pct > 0 else COL_EMERALD, 235), "left")
    seated = sum(1 for st in states.values() if st[3] < 0.02)
    draw_text_aligned(hud, 108, 691, f"LOCK {seated:02d}/20", fonts["hud"],
                      rgba(COL_SUB, 205), "left")

    bx0, bx1, by = 224.0, 1044.0, 691.0
    bw = bx1 - bx0
    hud.rounded_rectangle((bx0, by - 2.5, bx1, by + 2.5), radius=2,
                          fill=(30, 39, 54, 215))
    prog = frame_idx / (TOTAL_FRAMES - 1)
    hud.rounded_rectangle((bx0, by - 2.5, bx0 + bw * prog, by + 2.5), radius=2,
                          fill=rgba(st_col, 230))
    for mark_f in (28, 116, 217, 302):
        mx = bx0 + bw * (mark_f / (TOTAL_FRAMES - 1))
        hud.line([(mx, by - 7), (mx, by + 7)], fill=(128, 146, 170, 125), width=1)
    ph_x = bx0 + bw * prog
    hud.ellipse((ph_x - 5.0, by - 5.0, ph_x + 5.0, by + 5.0),
                fill=rgba(COL_TEXT, 255), outline=rgba(st_col, 255), width=2)

    draw_text_aligned(hud, 1254, 691,
                      f"YAW {cam.yaw_deg:+05.1f}°   PIT {cam.pitch_deg:+04.1f}°",
                      fonts["hud"], rgba(COL_SUB, 210), "right")

    return frame_img.tobytes()


# ---------------------------------------------------------------------------
# Vectorized Stereo Mechanical Audio Synthesizer (48 kHz PCM)
# ---------------------------------------------------------------------------
def _mix_pan(buf: np.ndarray, start: int, mono: np.ndarray, gain: float, pan: float) -> None:
    """Constant-power stereo pan and bounds-safe additive mix into (N, 2) float64 buffer."""
    n = mono.shape[0]
    if start >= buf.shape[0] or start + n <= 0:
        return
    s0 = max(0, start)
    m0 = s0 - start
    length = min(buf.shape[0] - s0, n - m0)
    if length <= 0:
        return
    ang = (max(-1.0, min(1.0, pan)) + 1.0) * (math.pi * 0.25)
    gl = gain * math.cos(ang)
    gr = gain * math.sin(ang)
    seg = mono[m0:m0 + length]
    buf[s0:s0 + length, 0] += seg * gl
    buf[s0:s0 + length, 1] += seg * gr


def _band_noise(rng: np.random.Generator, n: int, smooth: int = 4) -> np.ndarray:
    x = rng.standard_normal(n)
    if smooth > 1:
        k = np.ones(smooth, dtype=np.float64) / smooth
        hp = x - np.convolve(x, k, mode="same")
        k2 = np.ones(max(2, smooth // 2), dtype=np.float64) / max(2, smooth // 2)
        return np.convolve(hp, k2, mode="same")
    return x


def _make_tick(rng: np.random.Generator, pitch_mul: float = 1.0) -> np.ndarray:
    """Authentic 3-impulse Swiss lever escapement tick (~18 ms)."""
    n = int(SAMPLE_RATE * 0.022)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    sig = np.zeros(n, dtype=np.float64)
    for d_ms, amp, f1, f2 in ((0.0, 0.45, 2900.0, 6400.0),
                              (2.1, 1.00, 2450.0, 5100.0),
                              (4.6, 0.58, 3600.0, 7800.0)):
        i0 = int(d_ms * 0.001 * SAMPLE_RATE)
        m = n - i0
        if m <= 0:
            continue
        lt = t[:m]
        env = np.exp(-lt * 460.0)
        tone = np.sin(2.0 * math.pi * f1 * pitch_mul * lt) + 0.55 * np.sin(2.0 * math.pi * f2 * pitch_mul * lt)
        nz = _band_noise(rng, m, 3) * np.exp(-lt * 1200.0) * 0.85
        sig[i0:] += amp * (tone * env * 0.65 + nz)
    return sig


def _make_release_sfx(rng: np.random.Generator, kind: str, pitch: float) -> np.ndarray:
    sr = SAMPLE_RATE
    if kind == "glass":
        t = np.arange(int(sr * 0.24), dtype=np.float64) / sr
        ring = (np.sin(2 * math.pi * 3180 * pitch * t) * np.exp(-t * 24.0)
                + 0.55 * np.sin(2 * math.pi * 5420 * pitch * t) * np.exp(-t * 36.0))
        pop = np.sin(2 * math.pi * (420 * np.exp(-t * 30.0)) * t) * np.exp(-t * 95.0) * 0.5
        return ring * 0.55 + pop
    if kind == "rubber":
        t = np.arange(int(sr * 0.11), dtype=np.float64) / sr
        ph = np.cumsum(2 * math.pi * (210.0 * np.exp(-t * 28.0) + 72.0) / sr)
        return np.sin(ph) * np.exp(-t * 48.0) * 0.85 + _band_noise(rng, len(t), 12) * np.exp(-t * 85.0) * 0.25
    if kind == "screw":
        out = np.zeros(int(sr * 0.34), dtype=np.float64)
        for k in range(6):
            i0 = int(k * 0.044 * sr)
            ln = int(0.032 * sr)
            lt = np.arange(ln, dtype=np.float64) / sr
            fp = (2100.0 + k * 140.0) * pitch
            click = (np.sin(2 * math.pi * fp * lt) * 0.6 + np.sin(2 * math.pi * fp * 1.92 * lt) * 0.4
                     + _band_noise(rng, ln, 4) * 0.5) * np.exp(-lt * 220.0)
            out[i0:i0 + ln] += click * (0.65 + 0.08 * k)
        return out
    if kind == "bezel":
        out = np.zeros(int(sr * 0.19), dtype=np.float64)
        for k in range(3):
            i0 = int(k * 0.048 * sr)
            ln = int(0.042 * sr)
            lt = np.arange(ln, dtype=np.float64) / sr
            c = (np.sin(2 * math.pi * 1780 * pitch * lt) + 0.6 * np.sin(2 * math.pi * 4120 * pitch * lt)
                 + _band_noise(rng, ln, 3) * 0.65) * np.exp(-lt * 190.0)
            out[i0:i0 + ln] += c * 0.8
        return out
    if kind == "iris":
        t = np.arange(int(sr * 0.28), dtype=np.float64) / sr
        env = np.sin(np.clip(t / 0.28, 0.0, 1.0) * math.pi) ** 0.7 * np.exp(-t * 4.5)
        ph = np.cumsum(2 * math.pi * (2450.0 + 1350.0 * (t / 0.28)) * pitch / sr)
        shing = _band_noise(rng, len(t), 5) * 0.75 + np.sin(ph) * 0.28
        return shing * env * 0.65
    if kind == "spring":
        t = np.arange(int(sr * 0.22), dtype=np.float64) / sr
        ph = np.cumsum(2 * math.pi * (760.0 + 480.0 * (1.0 - np.exp(-t * 22.0))) * pitch / sr)
        twang = np.sin(ph) * np.exp(-t * 20.0) * 0.55
        snap = _band_noise(rng, len(t), 4) * np.exp(-t * 180.0) * 0.7
        return twang + snap
    if kind == "brass":
        t = np.arange(int(sr * 0.16), dtype=np.float64) / sr
        tone = (np.sin(2 * math.pi * 2050 * pitch * t) * np.exp(-t * 36.0)
                + 0.55 * np.sin(2 * math.pi * 3680 * pitch * t) * np.exp(-t * 52.0)
                + 0.25 * np.sin(2 * math.pi * 6100 * pitch * t) * np.exp(-t * 78.0))
        return tone * 0.55 + _band_noise(rng, len(t), 3) * np.exp(-t * 260.0) * 0.45
    # titanium / default CNC detent
    t = np.arange(int(sr * 0.15), dtype=np.float64) / sr
    body = np.sin(2 * math.pi * 155.0 * t) * np.exp(-t * 62.0) * 0.55
    metal = (np.sin(2 * math.pi * 920 * pitch * t) * np.exp(-t * 58.0)
             + 0.6 * np.sin(2 * math.pi * 2380 * pitch * t) * np.exp(-t * 90.0)) * 0.55
    return body + metal + _band_noise(rng, len(t), 4) * np.exp(-t * 240.0) * 0.55


def _make_lock_sfx(rng: np.random.Generator, kind: str, pitch: float) -> np.ndarray:
    """Punchy tactile double-transient mechanical seating & latch lock clack."""
    sr = SAMPLE_RATE
    n = int(sr * 0.18)
    t = np.arange(n, dtype=np.float64) / sr
    # Primary seating impact thud + sharp metallic transient
    ph_thud = np.cumsum(2 * math.pi * (195.0 * np.exp(-t * 45.0) + 68.0) / sr)
    thud = np.sin(ph_thud) * np.exp(-t * 54.0) * (0.85 if kind == "titanium" else 0.58)
    f_ring = 2950.0 if kind == "glass" else (2150.0 if kind == "brass" else 1480.0)
    ring = (np.sin(2 * math.pi * f_ring * pitch * t) * np.exp(-t * 48.0)
            + 0.55 * np.sin(2 * math.pi * f_ring * 2.18 * pitch * t) * np.exp(-t * 82.0)) * 0.60
    imp = _band_noise(rng, n, 3) * np.exp(-t * 320.0) * 0.85
    out = thud + ring + imp
    # Crisp secondary detent latch click 14 ms later
    i2 = int(0.014 * sr)
    m = n - i2
    lt = t[:m]
    latch = (np.sin(2 * math.pi * 3400.0 * pitch * lt) + _band_noise(rng, m, 3) * 0.7) * np.exp(-lt * 290.0) * 0.55
    out[i2:] += latch
    return out


def synthesize_audio_wav(wav_path: Path) -> None:
    rng = np.random.default_rng(2026)
    total_n = ACTIVE_SAMPLES + PAD_SAMPLES
    buf = np.zeros((total_n, 2), dtype=np.float64)
    t = np.arange(ACTIVE_SAMPLES, dtype=np.float64) / SAMPLE_RATE

    # 1. Warm minimalist obsidian studio room bed
    bed = (np.sin(2 * math.pi * 55.0 * t) * 0.045
           + np.sin(2 * math.pi * 82.5 * t) * 0.025
           + np.sin(2 * math.pi * 110.0 * t + 0.4) * 0.014)
    bed_env = np.minimum(1.0, t / 0.28) * np.minimum(1.0, np.maximum(0.0, (ACTIVE_SAMPLES / SAMPLE_RATE - t) / 0.42))
    buf[:ACTIVE_SAMPLES, 0] += bed * bed_env
    buf[:ACTIVE_SAMPLES, 1] += bed * bed_env * 0.96

    # 2. Exact aggregate motion velocity envelope driving precision servo hum
    frame_axis = np.linspace(0.0, float(TOTAL_FRAMES), ACTIVE_SAMPLES // 80, endpoint=False)
    vel_exp = np.zeros_like(frame_axis)
    vel_ret = np.zeros_like(frame_axis)
    for p in PARTS:
        u_e = (frame_axis - p.exp_start) / p.exp_dur
        m_e = (u_e > 0.0) & (u_e < 1.0)
        vel_exp[m_e] += 4.0 * ((1.0 - u_e[m_e]) ** 3)
        u_r = (frame_axis - p.ret_start) / p.ret_dur
        m_r = (u_r > 0.0) & (u_r < 1.0)
        vel_ret[m_r] += np.sin(u_r[m_r] * math.pi) ** 0.85

    x_full = np.linspace(0.0, len(frame_axis) - 1, ACTIVE_SAMPLES)
    ve = np.clip(np.interp(x_full, np.arange(len(frame_axis)), vel_exp) / 7.5, 0.0, 1.0)
    vr = np.clip(np.interp(x_full, np.arange(len(frame_axis)), vel_ret) / 6.5, 0.0, 1.0)

    # Rising disassembly electric brushless servo hum
    f_up = 132.0 + 108.0 * np.clip((t - 0.9) / 3.0, 0.0, 1.0) + 28.0 * ve
    ph_up = np.cumsum(2 * math.pi * f_up / SAMPLE_RATE)
    stator_u = 0.82 + 0.18 * np.sin(2 * math.pi * 24.0 * t)
    servo_up = (np.sin(ph_up) * 0.55 + np.sin(ph_up * 2.0) * 0.25 + np.sin(ph_up * 3.01) * 0.14
                + np.sin(ph_up * 5.0) * 0.06) * ve * stator_u * 0.15

    # Descending reassembly precision-torque servo hum
    f_dn = 228.0 - 112.0 * np.clip((t - 7.2) / 2.8, 0.0, 1.0) + 24.0 * vr
    ph_dn = np.cumsum(2 * math.pi * f_dn / SAMPLE_RATE)
    stator_d = 0.82 + 0.18 * np.sin(2 * math.pi * 28.0 * t)
    servo_dn = (np.sin(ph_dn) * 0.58 + np.sin(ph_dn * 2.0) * 0.28 + np.sin(ph_dn * 2.99) * 0.16) * vr * stator_d * 0.16

    # Pneumatic air-bearing micro-whoosh tied to motion energy
    whoosh = _band_noise(rng, ACTIVE_SAMPLES, 14) * (ve * 0.048 + vr * 0.055)
    # Silky magnetic-orbit shimmer during showcase hold (f=116..217)
    orb_env = np.clip((t - 3.7) / 0.45, 0.0, 1.0) * np.clip((7.35 - t) / 0.45, 0.0, 1.0)
    orb_l = np.sin(2 * math.pi * 165.0 * t) * 0.028 * orb_env
    orb_r = np.sin(2 * math.pi * 166.4 * t) * 0.028 * orb_env

    buf[:ACTIVE_SAMPLES, 0] += servo_up * 0.96 + servo_dn * 1.04 + whoosh + orb_l
    buf[:ACTIVE_SAMPLES, 1] += servo_up * 1.04 + servo_dn * 0.96 + whoosh * 0.92 + orb_r

    # 3. Authentic 8 Hz Swiss escapement ticking (28,800 vph)
    tick_a = _make_tick(rng, 1.00)
    tick_b = _make_tick(rng, 1.065)
    beat = 0
    while True:
        tb = beat * 0.125
        if tb >= (TOTAL_FRAMES - 2) / FPS:
            break
        fb = tb * FPS
        if fb < 27.0:
            g = 0.17
        elif fb < 116.0:
            g = 0.055
        elif fb < 217.0:
            g = 0.095
        elif fb < 302.0:
            g = 0.050
        else:
            g = 0.18
        sig = tick_a if (beat & 1) == 0 else tick_b
        _mix_pan(buf, int(tb * SAMPLE_RATE), sig, g * (1.0 if (beat & 1) == 0 else 0.84),
                 0.16 if (beat & 1) == 0 else 0.22)
        beat += 1

    # Master unlock latch pulse at frame 23
    _mix_pan(buf, int((23.0 / FPS) * SAMPLE_RATE), _make_lock_sfx(rng, "titanium", 1.25), 0.28, 0.0)

    # 4. 20 Synchronized Disassembly Release Clicks + Subtle Arrival Settle Ticks
    for p in PARTS:
        pan = -0.38 if p.side == "L" else 0.38
        if p.code in ("16", "17"):
            pan = 0.56
        pitch = 0.88 + 0.015 * (19 - p.order)
        sfx = _make_release_sfx(rng, p.sound, pitch)
        _mix_pan(buf, int((p.exp_start / FPS) * SAMPLE_RATE), sfx, 0.22, pan)
        # Soft arrival air-brake tick
        arr_t = (p.exp_start + p.exp_dur * 0.94) / FPS
        _mix_pan(buf, int(arr_t * SAMPLE_RATE), _make_tick(rng, 1.35 * pitch), 0.08, pan)

    # 5. Subtle Subsystem Showcase Focus Pips
    for gi in range(5):
        pf = 120.0 + gi * 18.8
        ln = int(0.065 * SAMPLE_RATE)
        lt = np.arange(ln, dtype=np.float64) / SAMPLE_RATE
        freq = 1175.0 * (1.12 ** gi)
        pip = (np.sin(2 * math.pi * freq * lt) + 0.35 * np.sin(2 * math.pi * freq * 1.5 * lt)) * np.exp(-lt * 52.0)
        _mix_pan(buf, int((pf / FPS) * SAMPLE_RATE), pip, 0.055, (gi - 2) * 0.20)

    # 6. 20 Synchronized Reassembly Torque Zips & Mechanical Lock Clacks
    for p in PARTS:
        pan = -0.38 if p.side == "L" else 0.38
        if p.code in ("16", "17"):
            pan = 0.56
        rev_idx = 19 - p.order
        pitch = 0.84 + 0.022 * rev_idx
        t_lock = (p.ret_start + p.ret_dur) / FPS
        if p.sound == "screw":
            _mix_pan(buf, int((t_lock - 0.22) * SAMPLE_RATE),
                     _make_release_sfx(rng, "screw", pitch * 1.12), 0.14, pan)
        _mix_pan(buf, int(t_lock * SAMPLE_RATE), _make_lock_sfx(rng, p.sound, pitch), 0.26, pan)

    # 7. Authoritative Master Lock Thud & Steel Harmonic Seal Chime (frame 302)
    i_master = int((301.8 / FPS) * SAMPLE_RATE)
    mlen = int(0.95 * SAMPLE_RATE)
    mt = np.arange(mlen, dtype=np.float64) / SAMPLE_RATE
    sub_ph = np.cumsum(2 * math.pi * (128.0 * np.exp(-mt * 22.0) + 46.0) / SAMPLE_RATE)
    sub = np.sin(sub_ph) * np.exp(-mt * 11.5) * 0.52
    clack = _make_lock_sfx(rng, "titanium", 0.92)
    chime = (np.sin(2 * math.pi * 880.0 * mt) * 0.16 * np.exp(-mt * 4.6)
             + np.sin(2 * math.pi * 1320.0 * mt) * 0.11 * np.exp(-mt * 5.8)
             + np.sin(2 * math.pi * 1760.0 * mt) * 0.07 * np.exp(-mt * 7.2))
    master_sig = sub + chime
    master_sig[:len(clack)] += clack * 0.55
    _mix_pan(buf, i_master, master_sig, 0.58, 0.0)

    # 8. Fast vectorized cross-fed studio micro-reverb (metallic room air)
    wet = np.zeros_like(buf)
    for d_ms, g, flip in ((17.0, 0.14, True), (31.0, 0.10, False),
                          (49.0, 0.07, True), (73.0, 0.04, False)):
        d = int(d_ms * 0.001 * SAMPLE_RATE)
        if d < total_n:
            src = buf[:-d, ::-1] if flip else buf[:-d]
            wet[d:] += src * g
    buf += wet

    # Soft limiting, normalize to -1.0 dBFS, clean edge fades, write 16-bit stereo WAV
    buf = np.tanh(buf * 1.18) / math.tanh(1.18)
    peak = float(np.max(np.abs(buf[:ACTIVE_SAMPLES])))
    if peak > 1e-6:
        buf *= 0.89 / peak

    fin = int(0.018 * SAMPLE_RATE)
    fout = int(0.140 * SAMPLE_RATE)
    buf[:fin] *= np.linspace(0.0, 1.0, fin)[:, None]
    buf[ACTIVE_SAMPLES - fout:ACTIVE_SAMPLES] *= np.linspace(1.0, 0.0, fout)[:, None]
    buf[ACTIVE_SAMPLES:] = 0.0

    pcm = np.clip(buf * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Direct FFmpeg Raw RGB24 Streaming Entry Point
# ---------------------------------------------------------------------------
def resolve_ffmpeg() -> str:
    hb = Path("/opt/homebrew/bin/ffmpeg")
    if hb.exists():
        return str(hb)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError("ffmpeg not found at /opt/homebrew/bin/ffmpeg or on PATH.")


def main() -> None:
    t0 = time.perf_counter()
    ffmpeg_bin = resolve_ffmpeg()
    fonts = load_font_pack()
    bg_f32 = build_background_rgb()

    with tempfile.TemporaryDirectory(prefix="ag01_audio_") as tmpdir:
        wav_path = Path(tmpdir) / "audio.wav"
        print("Synthesizing 48 kHz stereo mechanical audio...", flush=True)
        synthesize_audio_wav(wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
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
            "-preset", "medium",
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ac", "2",
            "-ar", str(SAMPLE_RATE),
            "-frames:v", str(TOTAL_FRAMES),
            "-shortest",
            str(OUTPUT_PATH),
        ]

        print(f"Rendering {TOTAL_FRAMES} frames ({WIDTH}x{HEIGHT} @ {FPS} fps) -> {OUTPUT_PATH.name}...", flush=True)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stderr is not None
        expected_bytes = WIDTH * HEIGHT * 3
        try:
            for idx in range(TOTAL_FRAMES):
                raw = render_frame_rgb(idx, bg_f32, fonts)
                if len(raw) != expected_bytes:
                    raise RuntimeError(f"Frame {idx} byte length mismatch: {len(raw)} != {expected_bytes}")
                proc.stdin.write(raw)
                if (idx + 1) % 67 == 0 or idx == TOTAL_FRAMES - 1:
                    elapsed = time.perf_counter() - t0
                    pct = (idx + 1) * 100.0 / TOTAL_FRAMES
                    print(f"  [{idx + 1:3d}/{TOTAL_FRAMES}] {pct:5.1f}%  ({elapsed:.1f}s elapsed)", flush=True)
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
            stderr_out = proc.stderr.read().decode("utf-8", errors="replace")
            ret = proc.wait()

        if ret != 0:
            raise RuntimeError(f"ffmpeg failed (exit {ret}):\n{stderr_out}")

    size_mb = OUTPUT_PATH.stat().st_size / (1024.0 * 1024.0)
    total_s = time.perf_counter() - t0
    print(f"Done: {OUTPUT_PATH} ({size_mb:.2f} MB, {TOTAL_FRAMES} frames @ {FPS} fps, {total_s:.1f}s)", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
