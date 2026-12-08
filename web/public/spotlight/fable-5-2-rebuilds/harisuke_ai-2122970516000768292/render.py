#!/usr/bin/env python3
"""
LIMIT BREAKER // 極限証明 — 60-Second Procedural Cinema Showcase
================================================================
100% procedural Python + NumPy + Pillow + FFmpeg.
Zero external assets, zero network access, strictly local dependencies.

Structure: 32 bars @ 128 BPM = 60.000 seconds exact (1,800 frames @ 30 fps, 1280x720)
  ACT I   (00.00s - 07.50s) GENESIS         // 黎明: Geodesic Core + Volumetric God-Rays
  ACT II  (07.50s - 18.75s) RELATIVITY      // 事象の地平線: Schwarzschild GR Black Hole + Doppler Disk
  ACT III (18.75s - 30.00s) HYPERDIMENSION  // 高次元結晶: 3D SDF Cathedral Raymarching + 4D Tesseract
  ACT IV  (30.00s - 41.25s) FRACTAL FLUIDS  // 無限力学系: Orbit-Trap Julia Set + Curl-Noise Fluid Silk
  ACT V   (41.25s - 52.50s) OVERDRIVE       // 極限突破: Hyperspace + 3D Torus Knot + 96-Band FFT + Impact Kanji
  ACT VI  (52.50s - 60.00s) TRANSCENDENCE   // 終焉と証明: Volumetric Aurora + 3D Harmonic Lotus Finale

Audio: Full 44.1 kHz stereo 128 BPM cinematic-electronic soundtrack synthesized in NumPy
       with real-time per-frame FFT spectrum & envelope extraction driving the visuals.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# GLOBAL CONSTANTS
# =============================================================================

WIDTH = 1280
HEIGHT = 720
SW = WIDTH // 2   # 640 (half-res continuous volumetric/raymarch shader canvas)
SH = HEIGHT // 2  # 360
BW = WIDTH // 4   # 320 (quarter-res HDR optical bloom canvas)
BH = HEIGHT // 4  # 180

FPS = 30
BPM = 128.0
BEAT_SEC = 60.0 / BPM        # 0.46875 s
BAR_SEC = BEAT_SEC * 4.0     # 1.87500 s
TOTAL_BARS = 32
DURATION = BAR_SEC * TOTAL_BARS  # 60.00000 s exact
TOTAL_FRAMES = int(round(DURATION * FPS))  # 1800 frames exact

SR = 44100
AUDIO_SAMPLES = int(round(DURATION * SR))  # 2,646,000 samples exact

# Act time boundaries (aligned strictly to bars @ 128 BPM)
T_ACT1_END = 4 * BAR_SEC    #  7.50s
T_ACT2_END = 10 * BAR_SEC   # 18.75s
T_ACT3_END = 16 * BAR_SEC   # 30.00s
T_ACT4_END = 22 * BAR_SEC   # 41.25s
T_ACT5_END = 28 * BAR_SEC   # 52.50s
T_ACT6_END = 32 * BAR_SEC   # 60.00s

RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_BICUBIC = getattr(Image, "Resampling", Image).BICUBIC

# Precomputed coordinate grids
_U_SH = np.linspace(-SW / SH, SW / SH, SW, dtype=np.float32)
_V_SH = np.linspace(1.0, -1.0, SH, dtype=np.float32)
UU_SH, VV_SH = np.meshgrid(_U_SH, _V_SH)
RR_SH = np.sqrt(UU_SH * UU_SH + VV_SH * VV_SH + 1e-10).astype(np.float32)
AA_SH = np.arctan2(VV_SH, UU_SH).astype(np.float32)

# Full-res radial vignette mask
_UX_FULL = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)
_VY_FULL = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)
_UG_F, _VG_F = np.meshgrid(_UX_FULL, _VY_FULL)
VIGNETTE_MASK = np.clip(
    1.08 - 0.42 * (_UG_F * _UG_F * 0.85 + _VG_F * _VG_F * 1.15),
    0.48,
    1.0,
).astype(np.float32)[:, :, None]

# Precomputed film grain tile (avoids per-frame 921k RNG cost)
_GRAIN_RNG = np.random.default_rng(20261205)
GRAIN_TILE = _GRAIN_RNG.normal(0.0, 1.0, size=(HEIGHT + 64, WIDTH + 64, 1)).astype(np.float32)

# Precomputed 4096-entry exact sRGB uint8 LUT for ultra-fast tone mapping
_LIN_TABLE = np.linspace(0.0, 1.0, 4096, dtype=np.float64)
_SRGB_TABLE = np.where(
    _LIN_TABLE <= 0.0031308,
    _LIN_TABLE * 12.92,
    1.055 * np.power(np.maximum(_LIN_TABLE, 1e-12), 1.0 / 2.4) - 0.055,
)
SRGB_LUT_U8 = np.clip(np.round(_SRGB_TABLE * 255.0), 0, 255).astype(np.uint8)


# =============================================================================
# MATH, EASING, SIGNAL PROCESSING & HDR POST-PROCESSING UTILITIES
# =============================================================================

def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_out_expo(t: float) -> float:
    t = clamp(t)
    return 1.0 if t >= 1.0 else 1.0 - math.pow(2.0, -10.0 * t)


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5


def iq_palette(
    t: np.ndarray,
    a: Tuple[float, float, float],
    b: Tuple[float, float, float],
    c: Tuple[float, float, float],
    d: Tuple[float, float, float],
) -> np.ndarray:
    """Inigo Quilez cosine color palette -> (..., 3) float32."""
    tt = t[..., None]
    av = np.array(a, dtype=np.float32)
    bv = np.array(b, dtype=np.float32)
    cv = np.array(c, dtype=np.float32)
    dv = np.array(d, dtype=np.float32)
    return np.clip(av + bv * np.cos(6.2831853 * (cv * tt + dv)), 0.0, 1.5).astype(np.float32)


def upsample_2x(src: np.ndarray) -> np.ndarray:
    """Zero-phase-shift centered bilinear 2x upsample preserving full float32 HDR."""
    h, w, c = src.shape
    prev_y = np.concatenate([src[:1], src[:-1]], axis=0)
    next_y = np.concatenate([src[1:], src[-1:]], axis=0)
    v = np.empty((h * 2, w, c), dtype=np.float32)
    v[0::2] = 0.75 * src + 0.25 * prev_y
    v[1::2] = 0.75 * src + 0.25 * next_y

    prev_x = np.concatenate([v[:, :1], v[:, :-1]], axis=1)
    next_x = np.concatenate([v[:, 1:], v[:, -1:]], axis=1)
    out = np.empty((h * 2, w * 2, c), dtype=np.float32)
    out[:, 0::2] = 0.75 * v + 0.25 * prev_x
    out[:, 1::2] = 0.75 * v + 0.25 * next_x
    return out


def downsample_4x(src: np.ndarray) -> np.ndarray:
    """Area-averaged 4x downsample for anti-aliased HDR bloom."""
    h, w, c = src.shape
    return src.reshape(h // 4, 4, w // 4, 4, c).mean(axis=(1, 3), dtype=np.float32)


def box_blur_rgb(arr: np.ndarray, rx: int, ry: int, passes: int = 2) -> np.ndarray:
    """O(N) separable HDR box blur via prefix sums (2 passes approximates Gaussian)."""
    out = arr
    h, w, c = out.shape
    for _ in range(passes):
        if ry > 0:
            p = np.pad(out, ((ry, ry), (0, 0), (0, 0)), mode="edge")
            cs = np.zeros((h + 2 * ry + 1, w, c), dtype=np.float32)
            np.cumsum(p, axis=0, out=cs[1:])
            out = (cs[2 * ry + 1 :] - cs[:h]) * (1.0 / (2 * ry + 1))
        if rx > 0:
            p = np.pad(out, ((0, 0), (rx, rx), (0, 0)), mode="edge")
            cs = np.zeros((h, w + 2 * rx + 1, c), dtype=np.float32)
            np.cumsum(p, axis=1, out=cs[:, 1:])
            out = (cs[:, 2 * rx + 1 :] - cs[:, :w]) * (1.0 / (2 * rx + 1))
    return out


def splat_particles_bilinear(
    buf: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
    colors: np.ndarray,
    spread: bool = False,
) -> None:
    """Additive subpixel bilinear particle splatter directly into HDR buffer."""
    h, w, _ = buf.shape
    lo = 2.0 if spread else 1.0
    hi_x = w - 3.0 if spread else w - 2.0
    hi_y = h - 3.0 if spread else h - 2.0
    mask = (px >= lo) & (px < hi_x) & (py >= lo) & (py < hi_y)
    if not np.any(mask):
        return
    x = px[mask]
    y = py[mask]
    col = colors[mask]
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = (x - ix)[:, None]
    fy = (y - iy)[:, None]

    w00 = (1.0 - fx) * (1.0 - fy)
    w10 = fx * (1.0 - fy)
    w01 = (1.0 - fx) * fy
    w11 = fx * fy

    np.add.at(buf, (iy, ix), col * w00)
    np.add.at(buf, (iy, ix + 1), col * w10)
    np.add.at(buf, (iy + 1, ix), col * w01)
    np.add.at(buf, (iy + 1, ix + 1), col * w11)

    if spread:
        c_halo = col * 0.26
        np.add.at(buf, (iy - 1, ix), c_halo)
        np.add.at(buf, (iy + 2, ix), c_halo)
        np.add.at(buf, (iy, ix - 1), c_halo)
        np.add.at(buf, (iy, ix + 2), c_halo)


def rotation_matrix_3d(rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float32)
    my = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float32)
    mz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    return (mz @ my @ mx).astype(np.float32)


def rotation_matrix_4d(
    xy: float, xz: float, xw: float, yz: float, yw: float, zw: float
) -> np.ndarray:
    planes = [
        (0, 1, xy),
        (0, 2, xz),
        (0, 3, xw),
        (1, 2, yz),
        (1, 3, yw),
        (2, 3, zw),
    ]
    mat = np.eye(4, dtype=np.float32)
    for i, j, ang in planes:
        if abs(ang) < 1e-8:
            continue
        c, s = math.cos(ang), math.sin(ang)
        g = np.eye(4, dtype=np.float32)
        g[i, i] = c
        g[j, j] = c
        g[i, j] = -s
        g[j, i] = s
        mat = g @ mat
    return mat


def project_3d_points(
    pts: np.ndarray,
    z_cam: float = 4.6,
    fov_scale: float = 680.0,
    cx: float = WIDTH * 0.5,
    cy: float = HEIGHT * 0.5,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Project (N, 3) points to screen space (sx, sy, depth_factor)."""
    dz = np.maximum(z_cam - pts[:, 2], 0.35)
    inv_z = fov_scale / dz
    sx = cx + pts[:, 0] * inv_z
    sy = cy - pts[:, 1] * inv_z
    return sx, sy, inv_z


# =============================================================================
# ROBUST CJK + LATIN FONT DISCOVERY & TYPOGRAPHY ENGINE
# =============================================================================

class FontManager:
    """Discovers verified CJK and Latin fonts across macOS, Linux, and Windows."""

    def __init__(self) -> None:
        self.cjk_path: Optional[str] = self._find_cjk_font()
        self.latin_bold_path: Optional[str] = self._find_latin_font(bold=True)
        self.mono_path: Optional[str] = self._find_mono_font()
        self.has_cjk: bool = self.cjk_path is not None
        self._cache: Dict[Tuple[str, int], ImageFont.ImageFont] = {}

    @staticmethod
    def _verify_cjk_font(path: str) -> bool:
        """Ensure the font renders distinct glyphs for Japanese Kanji (not tofu boxes)."""
        if not os.path.isfile(path):
            return False
        try:
            font = ImageFont.truetype(path, 36)
            img1 = Image.new("L", (48, 48), 0)
            img2 = Image.new("L", (48, 48), 0)
            ImageDraw.Draw(img1).text((4, 4), "極", fill=255, font=font)
            ImageDraw.Draw(img2).text((4, 4), "限", fill=255, font=font)
            a1 = np.asarray(img1, dtype=np.int16)
            a2 = np.asarray(img2, dtype=np.int16)
            if a1.sum() < 400 or a2.sum() < 400:
                return False
            diff = int(np.abs(a1 - a2).sum())
            return diff > 1500
        except Exception:
            return False

    def _find_cjk_font(self) -> Optional[str]:
        candidates = [
            # macOS
            "/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc",
            "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
            "/System/Library/Fonts/ヒラギノ角ゴシック W5.ttc",
            "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
            "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/Library/Fonts/Arial Unicode.ttf",
            # Linux
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansJP-Bold.otf",
            "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
            "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
            "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
            "/usr/share/fonts/truetype/takao-gothic/TakaoPGothic.ttf",
            "/usr/share/fonts/truetype/vlgothic/VL-PGothic-Regular.ttf",
            # Windows
            "C:/Windows/Fonts/YuGothB.ttc",
            "C:/Windows/Fonts/meiryob.ttc",
            "C:/Windows/Fonts/msgothic.ttc",
        ]
        for path in candidates:
            if self._verify_cjk_font(path):
                return path

        pattern = re.compile(
            r"(hiragino|noto.*(cjk|jp|sc|tc)|sourcehan|ipa.*g|yu.*goth|meiryo|takao|vlgothic|ヒラギノ)",
            re.IGNORECASE,
        )
        for root_dir in ("/System/Library/Fonts", "/Library/Fonts", "/usr/share/fonts", "C:/Windows/Fonts"):
            if not os.path.isdir(root_dir):
                continue
            for dirpath, _, filenames in os.walk(root_dir):
                for fname in sorted(filenames):
                    if not fname.lower().endswith((".ttf", ".otf", ".ttc")):
                        continue
                    if pattern.search(fname):
                        full = os.path.join(dirpath, fname)
                        if self._verify_cjk_font(full):
                            return full
        return None

    @staticmethod
    def _find_latin_font(bold: bool = True) -> Optional[str]:
        candidates = [
            # macOS
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/Avenir Next.ttc",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Futura.ttc",
            # Linux
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            # Windows
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
        ]
        for p in candidates:
            if os.path.isfile(p):
                try:
                    ImageFont.truetype(p, 24)
                    return p
                except Exception:
                    pass
        return None

    @staticmethod
    def _find_mono_font() -> Optional[str]:
        candidates = [
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/SFNSMono.ttf",
            "/System/Library/Fonts/Courier.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
            "C:/Windows/Fonts/consola.ttf",
        ]
        for p in candidates:
            if os.path.isfile(p):
                try:
                    ImageFont.truetype(p, 16)
                    return p
                except Exception:
                    pass
        return None

    def get(self, kind: str, size: int) -> ImageFont.ImageFont:
        key = (kind, size)
        if key in self._cache:
            return self._cache[key]
        path: Optional[str] = None
        if kind == "cjk":
            path = self.cjk_path or self.latin_bold_path
        elif kind == "mono":
            path = self.mono_path or self.latin_bold_path
        else:
            path = self.latin_bold_path or self.cjk_path

        font: ImageFont.ImageFont
        if path is not None:
            try:
                font = ImageFont.truetype(path, size)
            except Exception:
                font = self._default_font(size)
        else:
            font = self._default_font(size)
        self._cache[key] = font
        return font

    @staticmethod
    def _default_font(size: int) -> ImageFont.ImageFont:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
    tracking: float = 0.0,
    align: str = "center",
) -> Tuple[float, float]:
    """Draw crisp letter-spaced text anchored cleanly by center or left."""
    if not text:
        return 0.0, 0.0
    if tracking <= 0.1:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = float(bbox[2] - bbox[0])
        th = float(bbox[3] - bbox[1])
        x0 = cx - tw * 0.5 if align == "center" else (cx - tw if align == "right" else cx)
        y0 = cy - th * 0.5 - bbox[1]
        draw.text((x0, y0), text, font=font, fill=fill)
        return tw, th

    widths: List[float] = []
    max_h = 0.0
    min_top = 0.0
    for ch in text:
        bb = draw.textbbox((0, 0), ch, font=font)
        cw = float(max(bb[2] - bb[0], 4))
        ch_h = float(bb[3] - bb[1])
        widths.append(cw)
        if ch_h > max_h:
            max_h = ch_h
            min_top = float(bb[1])
    total_w = sum(widths) + tracking * (len(text) - 1)
    x = cx - total_w * 0.5 if align == "center" else (cx - total_w if align == "right" else cx)
    y = cy - max_h * 0.5 - min_top
    for ch, cw in zip(text, widths):
        draw.text((x, y), ch, font=font, fill=fill)
        x += cw + tracking
    return total_w, max_h


# =============================================================================
# FULL PROCEDURAL 60-SECOND 128 BPM STEREO SOUNDTRACK SYNTHESIZER + FFT ANALYZER
# =============================================================================

def midi_to_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def synthesize_soundtrack(wav_path: Path) -> Dict[str, np.ndarray]:
    """
    Synthesizes a 60.000s, 44.1kHz, 128 BPM cinematic-electronic stereo soundtrack
    in D minor, writes it to wav_path, and returns per-frame audio-reactive features.
    """
    rng = np.random.default_rng(1280720)
    n = AUDIO_SAMPLES

    # Buses: dry_low (kick + sub-bass), melodic_bus (pads + arp + lead -> reverb/delay), perc_bus
    dry_low = np.zeros((2, n), dtype=np.float32)
    mel_bus = np.zeros((2, n), dtype=np.float32)
    arp_bus = np.zeros((2, n), dtype=np.float32)
    perc_bus = np.zeros((2, n), dtype=np.float32)

    # Per-frame procedural event envelopes
    env_kick = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    env_snare = np.zeros(TOTAL_FRAMES, dtype=np.float32)

    # Chord progression in D minor (MIDI notes): Dm9, Bbmaj7, Fmaj9, C/A7sus4
    chords_4bar = [
        ([50, 57, 62, 65, 69, 72, 76], 38),  # Dm9   (root D2)
        ([46, 53, 58, 62, 65, 69, 74], 34),  # BbM7  (root Bb1)
        ([53, 60, 65, 69, 72, 76, 79], 41),  # FM9   (root F2)
        ([48, 55, 60, 64, 67, 74, 76], 36),  # Cadd9 (root C2)
    ]
    chords_alt = [
        ([50, 57, 62, 65, 69, 74, 76], 38),  # Dm9
        ([46, 53, 58, 62, 65, 72, 74], 34),  # BbM9
        ([43, 50, 55, 58, 62, 65, 69], 31),  # Gm9   (root G1)
        ([45, 52, 57, 61, 64, 67, 73], 33),  # A7    (root A1, dramatic tension!)
    ]

    def add_chunk(bus: np.ndarray, start_s: float, stereo_sig: np.ndarray) -> None:
        s0 = int(round(start_s * SR))
        length = stereo_sig.shape[1]
        if s0 >= n or s0 + length <= 0:
            return
        src0 = max(0, -s0)
        dst0 = max(0, s0)
        dst1 = min(n, s0 + length)
        cnt = dst1 - dst0
        if cnt > 0:
            bus[:, dst0:dst1] += stereo_sig[:, src0 : src0 + cnt]

    # -------------------------------------------------------------------------
    # 1. LUSH POLYPHONIC CINEMA PADS + SUB-BASS (Bars 0..31)
    # -------------------------------------------------------------------------
    for bar in range(TOTAL_BARS):
        t0 = bar * BAR_SEC
        prog = chords_alt if (bar // 4) % 2 == 1 else chords_4bar
        notes, root_midi = prog[bar % 4]

        # Pad intensity by act
        if bar < 4:
            pad_gain = 0.14 + 0.04 * bar
            sub_gain = 0.22 + 0.05 * bar
            bright_mix = 0.18
        elif bar < 10:
            pad_gain = 0.28
            sub_gain = 0.36
            bright_mix = 0.30
        elif bar < 16:
            pad_gain = 0.26
            sub_gain = 0.38
            bright_mix = 0.42
        elif bar < 22:
            pad_gain = 0.30 if bar < 19 else 0.34
            sub_gain = 0.24 if bar < 18 else 0.38
            bright_mix = 0.25 + 0.07 * max(0, bar - 18)
        elif bar < 28:
            pad_gain = 0.36
            sub_gain = 0.44
            bright_mix = 0.55
        else:
            # Finale serene decay
            fade_bar = 1.0 - (bar - 28) * 0.22
            pad_gain = 0.30 * max(fade_bar, 0.15)
            sub_gain = 0.26 * max(fade_bar, 0.0)
            bright_mix = 0.22 * max(fade_bar, 0.15)
            if bar == 31:
                notes = [50, 57, 62, 65, 69, 72, 76, 81]  # Final lush Dm9 resolution
                root_midi = 38

        dur = BAR_SEC + 0.40
        m = int(round(dur * SR))
        t = np.arange(m, dtype=np.float32) / SR
        # Smooth clickless cosine attack & release
        att = np.minimum(t / 0.24, 1.0)
        att = 0.5 - 0.5 * np.cos(np.pi * att)
        rel = np.clip((dur - t) / 0.42, 0.0, 1.0)
        rel = 0.5 - 0.5 * np.cos(np.pi * rel)
        env = (att * rel).astype(np.float32)

        pad_l = np.zeros(m, dtype=np.float32)
        pad_r = np.zeros(m, dtype=np.float32)
        for idx_n, midi in enumerate(notes):
            f0 = midi_to_hz(midi)
            pan = 0.5 + 0.34 * math.sin(idx_n * 1.7 + bar * 0.5)
            # 3 detuned voices per note with warm band-limited harmonics
            for detune_cents, voice_w in ((-9.0, 0.30), (0.0, 0.40), (9.5, 0.30)):
                freq = f0 * (2.0 ** (detune_cents / 1200.0))
                ph = (2.0 * np.pi * freq) * t + (idx_n * 0.73 + detune_cents)
                w = (
                    np.sin(ph)
                    + 0.42 * np.sin(2.0 * ph)
                    + bright_mix * 0.24 * np.sin(3.0 * ph)
                    + bright_mix * 0.12 * np.sin(4.0 * ph)
                ) * voice_w
                w = w.astype(np.float32)
                pad_l += w * (1.0 - pan)
                pad_r += w * pan

        norm = pad_gain / max(len(notes) * 0.75, 1.0)
        pad_st = np.stack([pad_l * env * norm, pad_r * env * norm], axis=0)
        add_chunk(mel_bus, t0, pad_st)

        # Deep sub-bass (centered)
        if sub_gain > 0.01:
            f_sub = midi_to_hz(root_midi)
            ph_s = (2.0 * np.pi * f_sub) * t
            sub_w = (np.sin(ph_s) + 0.20 * np.sin(2.0 * ph_s) + 0.07 * np.sin(3.0 * ph_s)).astype(np.float32)
            # Subtle rhythmic pulse on sub-bass during energetic acts
            if 10 <= bar < 16 or 22 <= bar < 28:
                pulse = 0.72 + 0.28 * np.sin(2.0 * np.pi * (t / BEAT_SEC) - np.pi * 0.5)
                sub_w *= pulse.astype(np.float32)
            sub_sig = sub_w * env * sub_gain
            add_chunk(dry_low, t0, np.stack([sub_sig, sub_sig], axis=0))

    # -------------------------------------------------------------------------
    # 2. CRYSTALLINE FM BELL ARPEGGIATOR (Bars 1..30)
    # -------------------------------------------------------------------------
    arp_patterns = [
        [0, 2, 3, 4, 5, 4, 3, 2],
        [0, 1, 3, 5, 4, 6, 5, 3],
        [2, 4, 5, 6, 4, 5, 3, 1],
    ]
    for bar in range(1, 31):
        prog = chords_alt if (bar // 4) % 2 == 1 else chords_4bar
        notes, _ = prog[bar % 4]
        if bar < 4:
            subdiv = 2   # 8th notes sparse
            gain = 0.13
        elif bar < 10:
            subdiv = 2   # 8th notes shimmering
            gain = 0.16
        elif bar < 16:
            subdiv = 4   # 16th notes cyberpunk drive!
            gain = 0.17
        elif bar < 22:
            subdiv = 2 if bar < 18 else 4
            gain = 0.16 if bar < 18 else 0.19
        elif bar < 28:
            subdiv = 4   # Full 16th overdrive!
            gain = 0.20
        else:
            subdiv = 2
            gain = 0.13 * max(0.25, 1.0 - (bar - 28) * 0.30)

        steps_per_bar = 4 * subdiv
        step_sec = BAR_SEC / steps_per_bar
        pat = arp_patterns[(bar // 2) % len(arp_patterns)]
        for st in range(steps_per_bar):
            # Subtle syncopated rests in early bars
            if bar < 4 and (st % 2 == 1):
                continue
            t_note = bar * BAR_SEC + st * step_sec
            idx = pat[st % len(pat)] % len(notes)
            octave_shift = 12 if (bar >= 22 and st % 4 == 2) or (bar >= 28) else 0
            f = midi_to_hz(notes[idx] + octave_shift)
            ndur = 0.34 if subdiv == 2 else 0.22
            nm = int(round(ndur * SR))
            tt = np.arange(nm, dtype=np.float32) / SR
            # FM crystalline pluck
            mod_env = np.exp(-tt * 14.0).astype(np.float32)
            amp_env = ((1.0 - np.exp(-tt * 420.0)) * np.exp(-tt * (7.2 if subdiv == 2 else 11.5))).astype(np.float32)
            mod_sig = 2.1 * mod_env * np.sin(2.0 * np.pi * (f * 2.0) * tt)
            tone = np.sin(2.0 * np.pi * f * tt + mod_sig).astype(np.float32)
            tone += 0.22 * np.sin(2.0 * np.pi * (f * 3.0) * tt).astype(np.float32) * mod_env
            vel = 1.0 if st % subdiv == 0 else 0.72
            pan = 0.5 + 0.38 * math.sin(st * 0.9 + bar)
            sig = tone * amp_env * (gain * vel)
            add_chunk(arp_bus, t_note, np.stack([sig * (1.0 - pan), sig * pan], axis=0))

    # -------------------------------------------------------------------------
    # 3. HEROIC SOARING SYNTH LEAD MELODY (Acts II, III, V)
    # -------------------------------------------------------------------------
    # (bar_offset_in_4bars, beat_in_bar, dur_beats, midi_note)
    hero_motif = [
        (0, 0.0, 1.5, 74),  # D5
        (0, 1.5, 0.5, 76),  # E5
        (0, 2.0, 1.5, 77),  # F5
        (0, 3.5, 0.5, 76),  # E5
        (1, 0.0, 2.0, 74),  # D5
        (1, 2.0, 1.0, 72),  # C5
        (1, 3.0, 1.0, 69),  # A4
        (2, 0.0, 1.5, 72),  # C5
        (2, 1.5, 0.5, 74),  # D5
        (2, 2.0, 2.0, 76),  # E5
        (3, 0.0, 1.5, 79),  # G5
        (3, 1.5, 0.5, 77),  # F5
        (3, 2.0, 2.0, 76),  # E5
    ]
    climax_motif = [
        (0, 0.0, 1.0, 81),  # A5
        (0, 1.0, 0.5, 79),  # G5
        (0, 1.5, 0.5, 77),  # F5
        (0, 2.0, 1.5, 76),  # E5
        (0, 3.5, 0.5, 77),  # F5
        (1, 0.0, 1.5, 74),  # D5
        (1, 1.5, 0.5, 76),  # E5
        (1, 2.0, 2.0, 77),  # F5
        (2, 0.0, 1.0, 81),  # A5
        (2, 1.0, 1.0, 84),  # C6
        (2, 2.0, 1.0, 86),  # D6
        (2, 3.0, 1.0, 84),  # C6
        (3, 0.0, 1.5, 81),  # A5
        (3, 1.5, 0.5, 79),  # G5
        (3, 2.0, 2.0, 81),  # A5
    ]

    def render_lead_phrase(start_bar: int, motif: List[Tuple[int, float, float, int]], gain: float) -> None:
        for b_off, beat_off, d_beats, midi in motif:
            t_s = (start_bar + b_off) * BAR_SEC + beat_off * BEAT_SEC
            dur = d_beats * BEAT_SEC + 0.14
            m = int(round(dur * SR))
            tt = np.arange(m, dtype=np.float32) / SR
            f0 = midi_to_hz(midi)
            att = np.minimum(tt / 0.035, 1.0)
            rel = np.clip((dur - tt) / 0.16, 0.0, 1.0)
            env = (att * rel).astype(np.float32)
            vib = (1.0 + 0.0045 * np.minimum(tt / 0.25, 1.0) * np.sin(2.0 * np.pi * 5.6 * tt)).astype(np.float32)
            ph = np.cumsum((2.0 * np.pi * f0 / SR) * vib, dtype=np.float64).astype(np.float32)
            # Lush detuned harmonic supersaw lead (band-limited to 6 harmonics)
            sig_l = np.zeros(m, dtype=np.float32)
            sig_r = np.zeros(m, dtype=np.float32)
            for det, pan_w in ((-12.0, 0.20), (-5.0, 0.35), (0.0, 0.50), (5.0, 0.65), (12.0, 0.80)):
                mul = 2.0 ** (det / 1200.0)
                p = ph * mul
                v = (
                    np.sin(p)
                    + 0.55 * np.sin(2.0 * p)
                    + 0.34 * np.sin(3.0 * p)
                    + 0.20 * np.sin(4.0 * p)
                    + 0.11 * np.sin(5.0 * p)
                ).astype(np.float32) * 0.20
                sig_l += v * (1.0 - pan_w)
                sig_r += v * pan_w
            add_chunk(mel_bus, t_s, np.stack([sig_l * env * gain, sig_r * env * gain], axis=0))

    render_lead_phrase(6, hero_motif, 0.15)
    render_lead_phrase(12, hero_motif, 0.17)
    render_lead_phrase(22, hero_motif, 0.21)
    render_lead_phrase(24, climax_motif, 0.23)

    # -------------------------------------------------------------------------
    # 4. DRUMS: PUNCHY KICK, CRISP SNARE, HI-HATS, BUILDUPS & SUB-DROPS
    # -------------------------------------------------------------------------
    # Pre-build kick & snare templates
    def make_kick(strength: float = 1.0) -> np.ndarray:
        km = int(0.36 * SR)
        tt = np.arange(km, dtype=np.float32) / SR
        k_decay = 28.0
        phase = 2.0 * np.pi * (46.0 * tt + ((158.0 - 46.0) / k_decay) * (1.0 - np.exp(-k_decay * tt)))
        body = np.sin(phase) * (1.0 - np.exp(-tt * 900.0)) * np.exp(-tt * 8.2)
        click = np.sin(2.0 * np.pi * 1350.0 * tt) * np.exp(-tt * 260.0) * 0.38
        mono = np.tanh((body + click) * 1.35).astype(np.float32) * (0.64 * strength)
        return np.stack([mono, mono], axis=0)

    def make_snare(strength: float = 1.0, tight: bool = False) -> np.ndarray:
        sm = int((0.14 if tight else 0.24) * SR)
        tt = np.arange(sm, dtype=np.float32) / SR
        body_ph = 2.0 * np.pi * (128.0 * tt + (75.0 / 32.0) * (1.0 - np.exp(-32.0 * tt)))
        body = np.sin(body_ph) * np.exp(-tt * (28.0 if tight else 19.0)) * 0.45
        nl = rng.standard_normal(sm).astype(np.float32)
        nr = rng.standard_normal(sm).astype(np.float32)
        # High-pass emphasize snap
        nl[1:] = nl[1:] - 0.65 * nl[:-1]
        nr[1:] = nr[1:] - 0.65 * nr[:-1]
        nenv = np.exp(-tt * (34.0 if tight else 16.5)).astype(np.float32)
        sl = (body + nl * nenv * 0.55) * (0.44 * strength)
        sr_c = (body + nr * nenv * 0.55) * (0.44 * strength)
        return np.stack([sl, sr_c], axis=0)

    def make_hat(open_hat: bool = False, strength: float = 1.0) -> np.ndarray:
        hm = int((0.14 if open_hat else 0.048) * SR)
        tt = np.arange(hm, dtype=np.float32) / SR
        nl = rng.standard_normal(hm).astype(np.float32)
        nr = rng.standard_normal(hm).astype(np.float32)
        # Crisp high-pass (2nd diff)
        nl[2:] = nl[2:] - 1.5 * nl[1:-1] + 0.55 * nl[:-2]
        nr[2:] = nr[2:] - 1.5 * nr[1:-1] + 0.55 * nr[:-2]
        env = np.exp(-tt * (22.0 if open_hat else 85.0)).astype(np.float32)
        g = (0.14 if open_hat else 0.11) * strength
        return np.stack([nl * env * g, nr * env * g], axis=0)

    def make_sub_impact(strength: float = 1.0) -> np.ndarray:
        im = int(1.65 * SR)
        tt = np.arange(im, dtype=np.float32) / SR
        ph = 2.0 * np.pi * (28.0 * tt + (58.0 / 3.2) * (1.0 - np.exp(-3.2 * tt)))
        boom = np.sin(ph) * (1.0 - np.exp(-tt * 300.0)) * np.exp(-tt * 2.1)
        wash = rng.standard_normal(im).astype(np.float32)
        wash_env = (1.0 - np.exp(-tt * 40.0)) * np.exp(-tt * 2.6) * 0.14
        sig = (boom * 0.62 + wash * wash_env) * strength
        return np.stack([sig, sig], axis=0).astype(np.float32)

    def add_riser(end_t: float, dur: float, strength: float = 0.28) -> None:
        rm = int(dur * SR)
        tt = np.arange(rm, dtype=np.float32) / SR
        u = tt / dur
        # Upward noise swell + harmonic pitch sweep
        nl = rng.standard_normal(rm).astype(np.float32)
        nr = rng.standard_normal(rm).astype(np.float32)
        nl[1:] = nl[1:] - 0.5 * nl[:-1]
        nr[1:] = nr[1:] - 0.5 * nr[:-1]
        f_sweep = 160.0 + 1600.0 * (u ** 2.4)
        ph = np.cumsum(2.0 * np.pi * f_sweep / SR, dtype=np.float64).astype(np.float32)
        env = (u ** 2.3) * np.clip((dur - tt) / 0.03, 0.0, 1.0) * strength
        sw_tone = np.sin(ph) * 0.45
        sl = (nl * 0.45 + sw_tone) * env
        sr_c = (nr * 0.45 + sw_tone) * env
        add_chunk(mel_bus, end_t - dur, np.stack([sl, sr_c], axis=0).astype(np.float32))

    kick_full = make_kick(1.0)
    kick_soft = make_kick(0.72)
    snare_full = make_snare(1.0)

    # Track kick timestamps for smooth sidechain ducking
    kick_times: List[float] = []

    for bar in range(TOTAL_BARS):
        for beat in range(4):
            bt = bar * BAR_SEC + beat * BEAT_SEC
            f_idx = min(int(round(bt * FPS)), TOTAL_FRAMES - 1)

            # Act I (0..3): Heartbeat pulse, accelerating snare build in bar 3
            if bar < 4:
                if beat == 0 or (bar >= 2 and beat == 2):
                    add_chunk(dry_low, bt, kick_soft)
                    kick_times.append(bt)
                    env_kick[f_idx] = max(env_kick[f_idx], 0.75)
                if bar == 3:
                    # Accelerating snare roll into Act II
                    n_rolls = 2 if beat < 2 else (4 if beat == 2 else 8)
                    for r in range(n_rolls):
                        rt = bt + r * (BEAT_SEC / n_rolls)
                        prog_r = (beat + r / n_rolls) / 4.0
                        add_chunk(perc_bus, rt, make_snare(0.35 + 0.65 * prog_r, tight=True))
                        rf = min(int(round(rt * FPS)), TOTAL_FRAMES - 1)
                        env_snare[rf] = max(env_snare[rf], 0.4 + 0.55 * prog_r)

            # Act II (4..9): Epic cinematic half-time / driving beat
            elif bar < 10:
                if beat in (0, 2) or (bar >= 8 and beat in (1, 3)):
                    add_chunk(dry_low, bt, kick_full)
                    kick_times.append(bt)
                    env_kick[f_idx] = 1.0
                if beat == 2 or (bar >= 6 and beat == 3 and bar % 2 == 1):
                    add_chunk(perc_bus, bt, snare_full)
                    env_snare[f_idx] = 0.9
                for h_i in range(2):
                    add_chunk(perc_bus, bt + h_i * BEAT_SEC * 0.5, make_hat(h_i == 1 and beat % 2 == 1, 0.75))

            # Act III (10..15): Relentless 4-on-the-floor 128 BPM cyberpunk groove
            elif bar < 16:
                add_chunk(dry_low, bt, kick_full)
                kick_times.append(bt)
                env_kick[f_idx] = 1.0
                if beat in (1, 3):
                    add_chunk(perc_bus, bt, snare_full)
                    env_snare[f_idx] = 1.0
                for h_i in range(4):
                    add_chunk(
                        perc_bus,
                        bt + h_i * BEAT_SEC * 0.25,
                        make_hat(open_hat=(h_i == 2), strength=0.95 if h_i % 2 == 0 else 0.55),
                    )

            # Act IV (16..21): Emotional breakdown (16-18), then massive snare build (19-21)!
            elif bar < 22:
                if bar < 18:
                    if beat == 0:
                        add_chunk(dry_low, bt, kick_soft)
                        kick_times.append(bt)
                        env_kick[f_idx] = 0.55
                elif bar < 20:
                    add_chunk(dry_low, bt, kick_soft)
                    kick_times.append(bt)
                    env_kick[f_idx] = 0.85
                    if beat in (1, 3):
                        add_chunk(perc_bus, bt, make_snare(0.65, tight=True))
                        env_snare[f_idx] = 0.7
                else:
                    # Massive 2-bar snare roll: 8th -> 16th -> 32nd! (micro-silence right before bar 22)
                    if bar == 21 and beat == 3:
                        # Last beat: rapid 16ths then clean vacuum drop!
                        for r in range(3):
                            rt = bt + r * (BEAT_SEC * 0.25)
                            add_chunk(perc_bus, rt, make_snare(0.95, tight=True))
                            rf = min(int(round(rt * FPS)), TOTAL_FRAMES - 1)
                            env_snare[rf] = 1.0
                    else:
                        n_rolls = 2 if bar == 20 else 4
                        for r in range(n_rolls):
                            rt = bt + r * (BEAT_SEC / n_rolls)
                            add_chunk(perc_bus, rt, make_snare(0.55 + 0.45 * ((bar - 20) * 0.5 + beat * 0.12), tight=True))
                            rf = min(int(round(rt * FPS)), TOTAL_FRAMES - 1)
                            env_snare[rf] = 0.85

            # Act V (22..27): FULL-THROTTLE CLIMAX OVERDRIVE!
            elif bar < 28:
                add_chunk(dry_low, bt, make_kick(1.12))
                kick_times.append(bt)
                env_kick[f_idx] = 1.0
                if beat in (1, 3):
                    add_chunk(perc_bus, bt, make_snare(1.12))
                    env_snare[f_idx] = 1.0
                for h_i in range(4):
                    add_chunk(
                        perc_bus,
                        bt + h_i * BEAT_SEC * 0.25,
                        make_hat(open_hat=(h_i == 2), strength=1.05 if h_i % 2 == 0 else 0.70),
                    )
            # Act VI (28..31): Serene cosmic stillness (no drums after impact)

    # Add cinematic risers & sub-impacts right on act transitions
    add_riser(T_ACT1_END, 2.2, 0.24)
    add_chunk(dry_low, T_ACT1_END, make_sub_impact(1.05))
    add_riser(T_ACT2_END, 1.8, 0.22)
    add_chunk(dry_low, T_ACT2_END, make_sub_impact(0.95))
    add_riser(T_ACT4_END - 0.12, 3.6, 0.36)
    add_chunk(dry_low, T_ACT4_END, make_sub_impact(1.25))
    add_chunk(dry_low, T_ACT5_END, make_sub_impact(1.15))

    # -------------------------------------------------------------------------
    # 5. PING-PONG STEREO DELAY (ARP) + CONCERT HALL EARLY-REFLECTIONS REVERB
    # -------------------------------------------------------------------------
    delay_samp = int(round(BEAT_SEC * 0.75 * SR))  # Dotted-8th stereo ping-pong
    arp_wet = arp_bus.copy()
    fb = 0.46
    for tap in range(1, 5):
        d = tap * delay_samp
        if d >= n:
            break
        g = fb ** tap
        if tap % 2 == 1:
            arp_wet[0, d:] += arp_bus[1, :-d] * g
            arp_wet[1, d:] += arp_bus[0, :-d] * g
        else:
            arp_wet[0, d:] += arp_bus[0, :-d] * g
            arp_wet[1, d:] += arp_bus[1, :-d] * g

    mel_bus += arp_wet

    # Lush multi-tap stereo reverb on melodic bus
    rev_bus = mel_bus.copy()
    for d_ms, gain_r, swap in (
        (37, 0.24, True),
        (67, 0.19, False),
        (109, 0.14, True),
        (163, 0.10, False),
        (239, 0.07, True),
    ):
        d = int(round(d_ms * 0.001 * SR))
        if d < n:
            if swap:
                rev_bus[0, d:] += mel_bus[1, :-d] * gain_r
                rev_bus[1, d:] += mel_bus[0, :-d] * gain_r
            else:
                rev_bus[0, d:] += mel_bus[0, :-d] * gain_r
                rev_bus[1, d:] += mel_bus[1, :-d] * gain_r

    # Smooth sidechain pumping on melodic bus from kicks
    sc = np.ones(n, dtype=np.float32)
    sc_len = int(0.26 * SR)
    sc_t = np.arange(sc_len, dtype=np.float32) / SR
    sc_curve = (1.0 - 0.56 * np.exp(-sc_t * 13.0)).astype(np.float32)
    for kt in kick_times:
        s0 = int(round(kt * SR))
        s1 = min(n, s0 + sc_len)
        if 0 <= s0 < s1:
            sc[s0:s1] = np.minimum(sc[s0:s1], sc_curve[: s1 - s0])
    rev_bus *= sc[None, :]

    # Master sum + fade-in/fade-out + warm analog soft-clipping limiter
    mix = dry_low + rev_bus + perc_bus
    # Clean 0.10s micro vacuum right before Act V climax drop!
    v0 = int(round((T_ACT4_END - 0.10) * SR))
    v1 = int(round(T_ACT4_END * SR))
    if 0 <= v0 < v1 <= n:
        mix[:, v0:v1] *= np.linspace(0.6, 0.04, v1 - v0, dtype=np.float32)[None, :]

    fi = int(0.08 * SR)
    fo = int(2.20 * SR)
    mix[:, :fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[None, :]
    mix[:, -fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[None, :]

    peak = float(np.max(np.abs(mix))) + 1e-6
    mix = mix * (1.28 / max(peak, 0.85))
    mix = (np.tanh(mix) / math.tanh(1.25)) * 0.92
    mix = np.clip(mix, -0.98, 0.98)

    # Write 16-bit stereo WAV
    interleaved = np.empty((n * 2,), dtype=np.int16)
    interleaved[0::2] = np.round(mix[0] * 32767.0).astype(np.int16)
    interleaved[1::2] = np.round(mix[1] * 32767.0).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(interleaved.tobytes())

    # -------------------------------------------------------------------------
    # 6. EXTRACT REAL FRAME-ACCURATE FFT SPECTRUM & ENVELOPE CURVES (1800 FRAMES)
    # -------------------------------------------------------------------------
    # Smooth decay on kick/snare impulse envelopes
    for i in range(1, TOTAL_FRAMES):
        env_kick[i] = max(env_kick[i], env_kick[i - 1] * 0.74)
        env_snare[i] = max(env_snare[i], env_snare[i - 1] * 0.70)

    mono = (0.5 * (mix[0] + mix[1])).astype(np.float32)
    win_n = 2048
    hann = np.hanning(win_n).astype(np.float32)
    mono_pad = np.pad(mono, (win_n // 2, win_n), mode="constant")

    freqs = np.fft.rfftfreq(win_n, d=1.0 / SR)
    # 96 log-spaced frequency bands from 35 Hz to 14 kHz
    band_edges = np.geomspace(35.0, 14000.0, 97)
    band_bins: List[Tuple[int, int]] = []
    for b in range(96):
        lo_i = int(np.searchsorted(freqs, band_edges[b]))
        hi_i = max(lo_i + 1, int(np.searchsorted(freqs, band_edges[b + 1])))
        band_bins.append((min(lo_i, len(freqs) - 1), min(hi_i, len(freqs))))

    spec_96 = np.zeros((TOTAL_FRAMES, 96), dtype=np.float32)
    env_bass = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    env_mid = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    env_high = np.zeros(TOTAL_FRAMES, dtype=np.float32)

    for f in range(TOTAL_FRAMES):
        center = int(round((f + 0.5) / FPS * SR)) + win_n // 2
        seg = mono_pad[center - win_n // 2 : center + win_n // 2] * hann
        mag = np.abs(np.fft.rfft(seg)) / (win_n * 0.25)
        for b, (lo_i, hi_i) in enumerate(band_bins):
            spec_96[f, b] = float(np.mean(mag[lo_i:hi_i]))
        env_bass[f] = float(np.mean(spec_96[f, :18]))
        env_mid[f] = float(np.mean(spec_96[f, 18:56]))
        env_high[f] = float(np.mean(spec_96[f, 56:]))

    # Normalize & apply snappy attack / silky release smoothing
    spec_96 = np.log1p(spec_96 * 9.0)
    spec_max = float(np.percentile(spec_96, 99.2)) + 1e-6
    spec_96 = np.clip(spec_96 / spec_max, 0.0, 1.25).astype(np.float32)
    for f in range(1, TOTAL_FRAMES):
        prev = spec_96[f - 1]
        curr = spec_96[f]
        spec_96[f] = np.where(curr > prev, prev * 0.30 + curr * 0.70, prev * 0.78 + curr * 0.22)

    for arr in (env_bass, env_mid, env_high):
        p99 = float(np.percentile(arr, 99.0)) + 1e-6
        arr[:] = np.clip(arr / p99, 0.0, 1.2)
        for f in range(1, TOTAL_FRAMES):
            arr[f] = arr[f - 1] * 0.65 + arr[f] * 0.35

    return {
        "kick": env_kick,
        "snare": env_snare,
        "bass": env_bass,
        "mid": env_mid,
        "high": env_high,
        "spec96": spec_96,
    }


# =============================================================================
# 3D & 4D PROCEDURAL GEOMETRY ASSETS
# =============================================================================

def build_icosahedron(subdivide: int = 1) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns unit-sphere (vertices, edges, faces) of a geodesic icosahedron."""
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    verts = np.array(
        [
            [-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0],
            [0, -1, phi], [0, 1, phi], [0, -1, -phi], [0, 1, -phi],
            [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1],
        ],
        dtype=np.float32,
    )
    verts /= np.linalg.norm(verts, axis=1, keepdims=True)
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    vlist = [v for v in verts]
    for _ in range(subdivide):
        mid_cache: Dict[Tuple[int, int], int] = {}
        new_faces: List[Tuple[int, int, int]] = []

        def get_mid(a: int, b: int) -> int:
            key = (a, b) if a < b else (b, a)
            if key in mid_cache:
                return mid_cache[key]
            m = vlist[a] + vlist[b]
            m = m / float(np.linalg.norm(m))
            idx = len(vlist)
            vlist.append(m.astype(np.float32))
            mid_cache[key] = idx
            return idx

        for a, b, c in faces:
            ab = get_mid(a, b)
            bc = get_mid(b, c)
            ca = get_mid(c, a)
            new_faces.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
        faces = new_faces

    edge_set = set()
    for a, b, c in faces:
        for u, v in ((a, b), (b, c), (c, a)):
            edge_set.add((u, v) if u < v else (v, u))
    return (
        np.array(vlist, dtype=np.float32),
        np.array(sorted(edge_set), dtype=np.int32),
        np.array(faces, dtype=np.int32),
    )


def build_tesseract_4d() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """4D Hypercube (16 vertices, 32 edges, 24 square faces)."""
    verts = np.array(
        [[1.0 if (i >> k) & 1 else -1.0 for k in range(4)] for i in range(16)],
        dtype=np.float32,
    )
    edges = []
    for i in range(16):
        for j in range(i + 1, 16):
            if bin(i ^ j).count("1") == 1:
                edges.append((i, j))
    faces = []
    for b1 in range(4):
        for b2 in range(b1 + 1, 4):
            other = [k for k in range(4) if k not in (b1, b2)]
            for mask in range(4):
                base = 0
                if mask & 1:
                    base |= 1 << other[0]
                if mask & 2:
                    base |= 1 << other[1]
                v0 = base
                v1 = base ^ (1 << b1)
                v2 = v1 ^ (1 << b2)
                v3 = base ^ (1 << b2)
                faces.append((v0, v1, v2, v3))
    return verts, np.array(edges, dtype=np.int32), np.array(faces, dtype=np.int32)


def build_16cell_4d() -> Tuple[np.ndarray, np.ndarray]:
    """4D Dual Orthoplex (8 vertices, 24 edges)."""
    verts = []
    for axis in range(4):
        for sign in (-1.0, 1.0):
            v = [0.0, 0.0, 0.0, 0.0]
            v[axis] = sign * 1.72
            verts.append(v)
    edges = []
    for i in range(8):
        for j in range(i + 1, 8):
            if i // 2 != j // 2:
                edges.append((i, j))
    return np.array(verts, dtype=np.float32), np.array(edges, dtype=np.int32)


# =============================================================================
# SHARED SCENE STATE & PRECOMPUTED GEOMETRIES
# =============================================================================

class SceneAssets:
    def __init__(self) -> None:
        self.rng = np.random.default_rng(777777)

        # Act I: Geodesic core + outer dual cage + cosmic dust
        self.geo_v, self.geo_e, self.geo_f = build_icosahedron(subdivide=1)
        self.ico_v, self.ico_e, self.ico_f = build_icosahedron(subdivide=0)
        n_dust = 1400
        self.dust_r = self.rng.uniform(0.18, 2.2, n_dust).astype(np.float32)
        self.dust_a = self.rng.uniform(0.0, 2.0 * np.pi, n_dust).astype(np.float32)
        self.dust_z = self.rng.uniform(-2.0, 2.0, n_dust).astype(np.float32)
        self.dust_sp = self.rng.uniform(0.25, 1.15, n_dust).astype(np.float32)
        self.dust_hue = self.rng.uniform(0.0, 1.0, n_dust).astype(np.float32)

        # Act II: Relativistic orbital particle sparks around black hole
        n_orb = 1400
        self.orb_r = self.rng.uniform(2.25, 6.4, n_orb).astype(np.float32)
        self.orb_a = self.rng.uniform(0.0, 2.0 * np.pi, n_orb).astype(np.float32)
        self.orb_y = self.rng.normal(0.0, 0.14, n_orb).astype(np.float32) * (self.orb_r / 4.0)
        self.orb_w = (4.8 / np.power(self.orb_r, 1.45)).astype(np.float32)
        self.orb_temp = self.rng.uniform(0.0, 1.0, n_orb).astype(np.float32)

        # Act III: 4D Tesseract + 16-cell + cathedral data sparks
        self.tess_v, self.tess_e, self.tess_f = build_tesseract_4d()
        self.cell16_v, self.cell16_e = build_16cell_4d()
        n_c3 = 900
        self.c3_x = self.rng.uniform(-2.2, 2.2, n_c3).astype(np.float32)
        self.c3_y = self.rng.uniform(-1.5, 1.5, n_c3).astype(np.float32)
        self.c3_z = self.rng.uniform(0.2, 8.0, n_c3).astype(np.float32)

        # Act IV: Persistent curl-noise fluid simulation state (initialized lazily)
        self.n_fluid = 2400
        self.fluid_buf: Optional[np.ndarray] = None
        self.fl_x: Optional[np.ndarray] = None
        self.fl_y: Optional[np.ndarray] = None
        self.fl_age: Optional[np.ndarray] = None
        self.fl_seed: Optional[np.ndarray] = None

        # Act V: Hyperspace stars & 3D Torus Knot template
        n_warp = 1800
        self.warp_ang = self.rng.uniform(0.0, 2.0 * np.pi, n_warp).astype(np.float32)
        self.warp_rad = np.power(self.rng.uniform(0.06, 1.0, n_warp), 0.65).astype(np.float32) * 2.8
        self.warp_z = self.rng.uniform(0.15, 7.5, n_warp).astype(np.float32)
        self.warp_col = self.rng.uniform(0.0, 1.0, n_warp).astype(np.float32)
        self.knot_theta = np.linspace(0.0, 2.0 * np.pi, 320, endpoint=False, dtype=np.float32)

        # Act VI: Golden floating embers & starry twilight particles
        n_emb = 850
        self.emb_x = self.rng.uniform(0.0, WIDTH, n_emb).astype(np.float32)
        self.emb_y = self.rng.uniform(0.0, HEIGHT, n_emb).astype(np.float32)
        self.emb_vy = self.rng.uniform(18.0, 68.0, n_emb).astype(np.float32)
        self.emb_ph = self.rng.uniform(0.0, 2.0 * np.pi, n_emb).astype(np.float32)
        self.emb_sz = self.rng.uniform(0.4, 1.25, n_emb).astype(np.float32)

    def init_fluid_if_needed(self) -> None:
        if self.fluid_buf is not None:
            return
        self.fluid_buf = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
        rng = np.random.default_rng(40404)
        self.fl_x = rng.uniform(40.0, WIDTH - 40.0, self.n_fluid).astype(np.float32)
        self.fl_y = rng.uniform(40.0, HEIGHT - 40.0, self.n_fluid).astype(np.float32)
        self.fl_age = rng.uniform(0.0, 1.0, self.n_fluid).astype(np.float32)
        self.fl_seed = rng.uniform(0.0, 1.0, self.n_fluid).astype(np.float32)

    def release_fluid(self) -> None:
        self.fluid_buf = None
        self.fl_x = None
        self.fl_y = None


# =============================================================================
# ACT I (0.00s - 7.50s): GENESIS // 黎明「零からの覚醒」
# =============================================================================

def render_act1_genesis(
    t: float,
    kick: float,
    bass: float,
    mid: float,
    assets: SceneAssets,
) -> np.ndarray:
    u_act = clamp(t / T_ACT1_END)
    awaken = ease_out_expo(clamp(t / 3.2))
    climax_pull = smoothstep(5.8, 7.5, t)

    # --- Half-res Volumetric God-Rays & Cosmic Plasma Background ---
    r = RR_SH
    ang = AA_SH
    # Rotating volumetric light beams radiating from core
    rays = (
        0.50
        + 0.30 * np.cos(10.0 * ang + 0.65 * t - 1.4 * r)
        + 0.20 * np.cos(17.0 * ang - 1.05 * t + 2.1 * r)
    )
    rays = np.power(np.clip(rays, 0.0, 1.0), 2.4)
    ray_mask = np.exp(-r * (1.85 - 0.55 * awaken)) * (0.35 + 1.35 * awaken) * (1.0 + 0.45 * kick)

    # Expanding Genesis shockwave rings on beats 0, 2, 4, 8
    shock = np.zeros_like(r)
    for bt_s in (0.0, 0.9375, 1.875, 3.75, 5.625):
        dt = t - bt_s
        if 0.0 <= dt < 2.2:
            rad = dt * 1.15
            fade = math.exp(-dt * 1.65)
            shock += np.exp(-((r - rad) ** 2) * 420.0) * fade * 1.2

    # Subtle golden-ratio logarithmic spiral aura
    spiral = np.cos(5.0 * ang - 7.5 * np.log(r + 0.04) + t * 2.2)
    spiral_glow = np.power(np.clip(spiral, 0.0, 1.0), 5.0) * np.exp(-r * 1.25) * smoothstep(0.4, 2.5, t) * 0.55

    # Core incandescent singularity bloom
    core_rad = 0.06 + 0.14 * awaken + 0.05 * kick + 0.25 * (climax_pull ** 2)
    core_glow = np.exp(-(r * r) / (core_rad * core_rad)) * (1.1 + 1.8 * awaken + 2.4 * (climax_pull ** 2))

    # Deep midnight navy -> electric cyan -> champagne gold radiance
    bg = np.empty((SH, SW, 3), dtype=np.float32)
    neb = 0.5 + 0.5 * np.sin(UU_SH * 2.2 + t * 0.4) * np.cos(VV_SH * 2.4 - t * 0.3)
    bg[..., 0] = 0.015 + 0.05 * neb + rays * ray_mask * 0.65 + spiral_glow * 0.95 + shock * 0.45 + core_glow * 1.15
    bg[..., 1] = 0.025 + 0.08 * neb + rays * ray_mask * 0.85 + spiral_glow * 0.72 + shock * 0.95 + core_glow * 1.02
    bg[..., 2] = 0.065 + 0.14 * neb + rays * ray_mask * 1.15 + spiral_glow * 0.42 + shock * 1.35 + core_glow * 0.92

    frame = upsample_2x(bg)

    # --- Full-Res 3D Geodesic Core + Astrolabe Rings + Fibonacci Filaments ---
    overlay = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle polar coordinate sacred telemetry grid
    grid_a = smoothstep(0.6, 2.4, t) * 0.45
    if grid_a > 0.02:
        c_grid = (int(28 * grid_a), int(95 * grid_a), int(145 * grid_a))
        for gr in (140, 235, 330):
            draw.ellipse(
                (WIDTH * 0.5 - gr, HEIGHT * 0.5 - gr, WIDTH * 0.5 + gr, HEIGHT * 0.5 + gr),
                outline=c_grid,
                width=1,
            )
        for k in range(12):
            a = k * (math.pi / 6.0) + t * 0.08
            x1 = WIDTH * 0.5 + math.cos(a) * 125
            y1 = HEIGHT * 0.5 + math.sin(a) * 125
            x2 = WIDTH * 0.5 + math.cos(a) * 355
            y2 = HEIGHT * 0.5 + math.sin(a) * 355
            draw.line((x1, y1, x2, y2), fill=c_grid, width=1)

    # Unfolding 3D Geodesic Polyhedron
    poly_scale = ease_out_expo(clamp((t - 0.55) / 2.6)) * (1.05 + 0.09 * kick + 0.25 * climax_pull)
    if poly_scale > 0.02:
        rot = rotation_matrix_3d(t * 0.55 + 0.4, t * 0.82 + climax_pull * 2.4, t * 0.31)
        v3 = (assets.geo_v @ rot.T) * poly_scale
        sx, sy, _ = project_3d_points(v3, z_cam=4.2, fov_scale=640.0)

        # Painter's algorithm shaded translucent crystal facets
        f_idx = assets.geo_f
        p0, p1, p2 = v3[f_idx[:, 0]], v3[f_idx[:, 1]], v3[f_idx[:, 2]]
        normals = np.cross(p1 - p0, p2 - p0)
        n_len = np.linalg.norm(normals, axis=1, keepdims=True) + 1e-6
        normals /= n_len
        centroids = (p0 + p1 + p2) / 3.0
        light_dir = np.array([0.45, 0.65, 0.61], dtype=np.float32)
        view_dir = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        diff = np.clip(normals @ light_dir, 0.0, 1.0)
        facing = normals @ view_dir
        fresnel = np.power(1.0 - np.clip(np.abs(facing), 0.0, 1.0), 2.2)

        order = np.argsort(centroids[:, 2])
        for idx in order:
            if facing[idx] < -0.15:
                continue
            i0, i1, i2 = f_idx[idx]
            lit = float(diff[idx])
            fr = float(fresnel[idx])
            # Deep obsidian-sapphire crystal with champagne-cyan rim reflection
            cr = int(clamp(16 + 115 * fr + 65 * (lit ** 3) + 45 * kick, 0, 255))
            cg = int(clamp(38 + 155 * fr + 110 * lit + 50 * kick, 0, 255))
            cb = int(clamp(78 + 165 * fr + 130 * lit, 0, 255))
            poly_pts = [
                (float(sx[i0]), float(sy[i0])),
                (float(sx[i1]), float(sy[i1])),
                (float(sx[i2]), float(sy[i2])),
            ]
            draw.polygon(poly_pts, fill=(cr, cg, cb))

        # Crisp luminous geodesic wireframe edges
        for a, b in assets.geo_e:
            z_avg = 0.5 * (float(v3[a, 2]) + float(v3[b, 2]))
            if z_avg < -0.35:
                continue
            depth_w = clamp((z_avg + 1.0) * 0.55, 0.25, 1.0)
            ec = (
                int(120 * depth_w + 95 * kick),
                int(220 * depth_w + 30 * kick),
                int(255 * depth_w),
            )
            draw.line((float(sx[a]), float(sy[a]), float(sx[b]), float(sy[b])), fill=ec, width=1)

        # Outer Counter-Rotating Golden Icosahedron Cage
        rot_out = rotation_matrix_3d(-t * 0.42, -t * 0.65 - climax_pull * 1.8, t * 0.28)
        vo = (assets.ico_v @ rot_out.T) * (poly_scale * 1.48)
        ox, oy, _ = project_3d_points(vo, z_cam=4.2, fov_scale=640.0)
        for a, b in assets.ico_e:
            z_avg = 0.5 * (float(vo[a, 2]) + float(vo[b, 2]))
            dw = clamp((z_avg + 1.6) / 3.2, 0.22, 1.0)
            col_gold = (int(255 * dw), int(202 * dw), int(105 * dw))
            draw.line((float(ox[a]), float(oy[a]), float(ox[b]), float(oy[b])), fill=col_gold, width=2)
        for k in range(len(vo)):
            rad_n = 3.5 if vo[k, 2] > 0 else 2.0
            x_k, y_k = float(ox[k]), float(oy[k])
            draw.ellipse((x_k - rad_n, y_k - rad_n, x_k + rad_n, y_k + rad_n), fill=(255, 240, 190))

        # Three 3D Gyroscopic Astrolabe Rings
        theta_ring = np.linspace(0.0, 2.0 * math.pi, 96, dtype=np.float32)
        ct_r, st_r = np.cos(theta_ring), np.sin(theta_ring)
        for r_idx, (rad_r, angles, col_r) in enumerate(
            [
                (1.75, (t * 0.7, t * 0.35, 0.3), (0, 225, 255)),
                (2.02, (-t * 0.5, t * 0.85, 1.1), (255, 200, 100)),
                (2.28, (t * 0.35, -t * 0.6, 2.1), (130, 165, 255)),
            ]
        ):
            rm = rotation_matrix_3d(*angles)
            rpts = np.stack([ct_r * rad_r * poly_scale, st_r * rad_r * poly_scale, np.zeros_like(ct_r)], axis=1) @ rm.T
            rx_p, ry_p, _ = project_3d_points(rpts, z_cam=4.2, fov_scale=640.0)
            pts_list = [(float(rx_p[i]), float(ry_p[i])) for i in range(len(theta_ring))]
            pts_list.append(pts_list[0])
            draw.line(pts_list, fill=col_r, width=2 if r_idx < 2 else 1)

    ov_f = np.asarray(overlay, dtype=np.float32) * (1.0 / 255.0)
    frame += ov_f * (1.15 + 0.35 * kick)

    # --- Vectorized 3D Spiraling Golden-Cyan Cosmic Dust ---
    ang_p = assets.dust_a + t * assets.dust_sp * (0.45 + 1.4 * climax_pull)
    rad_p = assets.dust_r * (0.35 + 0.85 * awaken) * (1.0 - 0.55 * climax_pull)
    px3 = np.cos(ang_p) * rad_p
    py3 = np.sin(ang_p) * rad_p * 0.72 + np.sin(ang_p * 2.0 + t) * 0.12
    pz3 = assets.dust_z * (1.0 - 0.5 * climax_pull)
    psx, psy, inv_z = project_3d_points(np.stack([px3, py3, pz3], axis=1), z_cam=4.2, fov_scale=640.0)
    bright = np.clip(inv_z / 260.0, 0.25, 2.2) * (0.45 + 0.9 * awaken)
    pcols = np.stack(
        [
            bright * (0.45 + 0.95 * assets.dust_hue),
            bright * (0.85 + 0.25 * (1.0 - assets.dust_hue)),
            bright * (1.20 - 0.55 * assets.dust_hue),
        ],
        axis=1,
    ).astype(np.float32)
    splat_particles_bilinear(frame, psx, psy, pcols, spread=True)

    # Smooth fade-in from pure void at t=0..0.55s
    if t < 0.65:
        frame *= smoothstep(0.0, 0.65, t)

    return frame


# =============================================================================
# ACT II (7.50s - 18.75s): RELATIVITY // 事象の地平線 (TRUE GR RAY-BENDING)
# =============================================================================

def render_act2_blackhole(
    t: float,
    kick: float,
    bass: float,
    mid: float,
    assets: SceneAssets,
) -> np.ndarray:
    tl = t - T_ACT1_END  # 0.0 -> 11.25s
    u_act = clamp(tl / (T_ACT2_END - T_ACT1_END))

    # Sweeping 3D orbital camera around Gargantua singularity
    cam_az = -0.55 + tl * 0.23
    cam_el = 0.16 + 0.13 * math.sin(tl * 0.42)
    cam_dist = 10.6 - 2.3 * ease_in_out_cubic(u_act) - 0.28 * kick
    cam_roll = 0.14 * math.sin(tl * 0.34 + 0.5)

    cx = cam_dist * math.cos(cam_el) * math.cos(cam_az)
    cy = cam_dist * math.sin(cam_el)
    cz = cam_dist * math.cos(cam_el) * math.sin(cam_az)
    cam_pos = np.array([cx, cy, cz], dtype=np.float32)
    fwd = -cam_pos / float(np.linalg.norm(cam_pos))
    world_up = np.array([math.sin(cam_roll), math.cos(cam_roll), 0.0], dtype=np.float32)
    right = np.cross(fwd, world_up)
    right /= float(np.linalg.norm(right)) + 1e-8
    up = np.cross(right, fwd)

    focal = 1.72
    dx = (fwd[0] * focal + UU_SH * right[0] + VV_SH * up[0]).astype(np.float32)
    dy = (fwd[1] * focal + UU_SH * right[1] + VV_SH * up[1]).astype(np.float32)
    dz = (fwd[2] * focal + UU_SH * right[2] + VV_SH * up[2]).astype(np.float32)
    inv_d = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz)
    dx *= inv_d
    dy *= inv_d
    dz *= inv_d

    px = np.full((SH, SW), cx, dtype=np.float32)
    py = np.full((SH, SW), cy, dtype=np.float32)
    pz = np.full((SH, SW), cz, dtype=np.float32)

    # Conserved relativistic squared angular momentum h^2 = |p x d|^2 (exact in Schwarzschild metric!)
    hx = py * dz - pz * dy
    hy = pz * dx - px * dz
    hz = px * dy - py * dx
    h2 = (hx * hx + hy * hy + hz * hz).astype(np.float32)

    alive = np.ones((SH, SW), dtype=bool)
    min_r = np.full((SH, SW), 99.0, dtype=np.float32)
    acc_r = np.zeros((SH, SW), dtype=np.float32)
    acc_g = np.zeros((SH, SW), dtype=np.float32)
    acc_b = np.zeros((SH, SW), dtype=np.float32)
    trans = np.ones((SH, SW), dtype=np.float32)

    # Symplectic Geodesic Integration: d^2p/ds^2 = -1.5 * Rs * h^2 * p / r^5 (Rs = 1.0)
    spin_t = tl * 1.45
    for _ in range(36):
        r2 = px * px + py * py + pz * pz
        r = np.sqrt(np.maximum(r2, 0.25))
        min_r = np.minimum(min_r, r)
        alive &= r > 1.04
        active = alive & (r < 22.0)

        ds = np.clip(0.145 * (r - 0.72), 0.065, 0.56) * active
        fac = -1.5 * h2 / np.maximum(r2 * r2 * r, 0.14)
        dx = dx + (fac * px) * ds
        dy = dy + (fac * py) * ds
        dz = dz + (fac * pz) * ds

        nx = px + dx * ds
        ny = py + dy * ds
        nz = pz + dz * ds

        # Equatorial accretion disk intersection (only compute heavy plasma on crossing pixels!)
        crossed = active & ((py * ny) <= 0.0) & (np.abs(py - ny) > 1e-7)
        if np.any(crossed):
            iy_all, ix_all = np.nonzero(crossed)
            py_c = py[iy_all, ix_all]
            ny_c = ny[iy_all, ix_all]
            frac = np.abs(py_c) / (np.abs(py_c) + np.abs(ny_c) + 1e-8)
            x_hit = px[iy_all, ix_all] + frac * (nx[iy_all, ix_all] - px[iy_all, ix_all])
            z_hit = pz[iy_all, ix_all] + frac * (nz[iy_all, ix_all] - pz[iy_all, ix_all])
            rc = np.sqrt(x_hit * x_hit + z_hit * z_hit)
            in_disk = (rc > 2.02) & (rc < 6.85)
            if np.any(in_disk):
                iy = iy_all[in_disk]
                ix = ix_all[in_disk]
                xh = x_hit[in_disk]
                zh = z_hit[in_disk]
                rh = rc[in_disk]
                dxh = dx[iy, ix]
                dzh = dz[iy, ix]

                # Radial profile: fierce hot inner ISCO edge tapering out softly
                u_r = (rh - 2.02) / (6.85 - 2.02)
                inner_edge = np.clip((rh - 2.02) / 0.35, 0.0, 1.0)
                outer_edge = np.power(np.clip(1.0 - u_r, 0.0, 1.0), 1.55)
                radial_env = inner_edge * outer_edge

                # Differentially sheared multi-arm Keplerian plasma filaments
                phi = np.arctan2(zh, xh)
                omega = 2.8 / np.power(rh, 1.35)
                ph_rot = phi + omega * spin_t + 3.2 * np.log(rh)
                ring_fine = 0.55 + 0.45 * np.sin(rh * 11.5 - spin_t * 1.4 + np.sin(phi * 3.0) * 1.2)
                spiral1 = 0.5 + 0.5 * np.sin(2.0 * ph_rot + rh * 2.4)
                spiral2 = 0.5 + 0.5 * np.sin(5.0 * ph_rot - rh * 4.2 + spin_t * 0.9)
                spiral3 = 0.5 + 0.5 * np.cos(8.0 * ph_rot + rh * 6.5)
                density = radial_env * (0.38 + 0.62 * ring_fine) * (0.45 + 0.35 * spiral1 + 0.25 * spiral2 + 0.12 * spiral3)

                # Relativistic Doppler beaming: tangential velocity v = (-z/r, x/r) * beta
                inv_rh = 1.0 / rh
                tx_v = -zh * inv_rh
                tz_v = xh * inv_rh
                ray_len = np.sqrt(dxh * dxh + dzh * dzh + 1e-6)
                cos_dop = (tx_v * dxh + tz_v * dzh) / ray_len
                beta = np.clip(0.46 / np.sqrt(rh - 1.0), 0.10, 0.42)
                doppler = np.power(np.clip(1.0 - beta * cos_dop, 0.52, 1.58), 2.75)

                # Blackbody color shift: approaching side blue-white, receding side fiery gold-crimson
                hot = np.clip((1.0 - u_r) * 0.78 + (doppler - 0.85) * 0.55, 0.0, 1.35)
                emit = density * doppler * (2.55 + 0.55 * kick + 0.35 * bass)
                tr_here = trans[iy, ix]
                cr = emit * (1.25 + 0.45 * hot)
                cg = emit * (0.48 + 0.78 * np.power(np.clip(hot, 0.0, 1.2), 1.15))
                cb = emit * (0.14 + 0.98 * np.power(np.clip(hot - 0.22, 0.0, 1.2), 1.65))

                acc_r[iy, ix] += cr * tr_here
                acc_g[iy, ix] += cg * tr_here
                acc_b[iy, ix] += cb * tr_here
                trans[iy, ix] = tr_here * np.exp(-density * 1.15)

        px, py, pz = nx, ny, nz

    # Gravitationally-lensed starry Milky Way skybox on final deflected rays!
    d_norm = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz + 1e-8)
    rdx, rdy, rdz = dx * d_norm, dy * d_norm, dz * d_norm

    gal = rdy * 0.82 + rdx * 0.44 - rdz * 0.35
    gal_band = np.exp(-gal * gal * 11.0)
    neb_cloud = 0.5 + 0.5 * np.sin(rdx * 7.5 + rdz * 5.2) * np.cos(rdy * 6.4 - rdx * 4.1)
    sky_r = gal_band * (0.06 + 0.10 * neb_cloud) + 0.008
    sky_g = gal_band * (0.08 + 0.12 * neb_cloud) + 0.012
    sky_b = gal_band * (0.16 + 0.22 * neb_cloud) + 0.028

    # Procedural spherical starfield (naturally stretches into curved Einstein arcs!)
    lon = np.arctan2(rdz, rdx)
    lat = np.arcsin(np.clip(rdy, -1.0, 1.0))
    su = lon * 52.0
    sv = lat * 52.0
    iu = np.floor(su)
    iv = np.floor(sv)
    fu = su - iu
    fv = sv - iv
    h_star = np.mod(np.sin(iu * 127.1 + iv * 311.7) * 43758.5453, 1.0)
    h2 = np.mod(np.sin(iu * 269.5 + iv * 183.3) * 19283.123, 1.0)
    h3 = np.mod(np.sin(iu * 419.2 + iv * 371.9) * 28471.917, 1.0)
    sd2 = (fu - (0.2 + 0.6 * h2)) ** 2 + (fv - (0.2 + 0.6 * h3)) ** 2
    star_val = np.where(h_star > 0.955, np.exp(-sd2 * 75.0) * (1.2 + 1.8 * (h_star - 0.955) * 22.0), 0.0)
    sky_r += star_val * (0.85 + 0.35 * h2)
    sky_g += star_val * 0.95
    sky_b += star_val * (1.15 - 0.30 * h2)

    # Razor-thin relativistic Einstein photon ring at r = 1.50 Rs
    photon_ring = np.exp(-np.abs(min_r - 1.51) * 16.0) * alive.astype(np.float32) * (1.35 + 0.45 * kick)
    outer_corona = np.exp(-np.maximum(min_r - 1.55, 0.0) * 1.95) * alive.astype(np.float32) * 0.24

    alive_f = alive.astype(np.float32)
    bg = np.empty((SH, SW, 3), dtype=np.float32)
    bg[..., 0] = acc_r + (sky_r * trans + photon_ring * 1.35 + outer_corona * 0.95) * alive_f
    bg[..., 1] = acc_g + (sky_g * trans + photon_ring * 1.12 + outer_corona * 0.55) * alive_f
    bg[..., 2] = acc_b + (sky_b * trans + photon_ring * 0.88 + outer_corona * 0.28) * alive_f

    frame = upsample_2x(bg)

    # --- Full-Res 3D Keplerian Plasma Sparks Orbiting the Event Horizon ---
    ang = assets.orb_a + tl * assets.orb_w
    ox = np.cos(ang) * assets.orb_r
    oy = assets.orb_y
    oz = np.sin(ang) * assets.orb_r

    # Transform to camera coordinates (right, up, fwd)
    rel_x = ox - cx
    rel_y = oy - cy
    rel_z = oz - cz
    cam_x = rel_x * right[0] + rel_y * right[1] + rel_z * right[2]
    cam_y = rel_x * up[0] + rel_y * up[1] + rel_z * up[2]
    cam_z = rel_x * fwd[0] + rel_y * fwd[1] + rel_z * fwd[2]

    # Hide sparks occluded directly behind the event horizon shadow
    impact_2d = np.sqrt(cam_x * cam_x + cam_y * cam_y)
    visible = (cam_z > 0.6) & ~((cam_z > cam_dist) & (impact_2d < 2.52))
    if np.any(visible):
        cx_v = cam_x[visible]
        cy_v = cam_y[visible]
        cz_v = cam_z[visible]
        temp_v = assets.orb_temp[visible]
        # Screen projection matching half-res shader focal length exactly!
        px_s = WIDTH * 0.5 + (cx_v / cz_v) * focal * (HEIGHT * 0.5)
        py_s = HEIGHT * 0.5 - (cy_v / cz_v) * focal * (HEIGHT * 0.5)
        br = np.clip(7.5 / cz_v, 0.25, 1.6) * (0.85 + 0.55 * mid)
        cols = np.stack(
            [
                br * (1.35 - 0.25 * temp_v),
                br * (0.72 + 0.45 * temp_v),
                br * (0.28 + 0.95 * temp_v),
            ],
            axis=1,
        ).astype(np.float32)
        splat_particles_bilinear(frame, px_s, py_s, cols, spread=False)

    return frame


# =============================================================================
# ACT III (18.75s - 30.00s): HYPERDIMENSION // 3D SDF CATHEDRAL + 4D TESSERACT
# =============================================================================

def _sdf_cathedral(
    px: np.ndarray, py: np.ndarray, pz: np.ndarray
) -> np.ndarray:
    """Infinite periodic cyber-cathedral SDF with carved central fly-through corridor."""
    # Curved safe fly-through corridor
    ccx = 0.52 * np.sin(0.42 * pz)
    ccy = 0.36 * np.cos(0.36 * pz)
    d_corr = 0.96 - np.sqrt((px - ccx) ** 2 + (py - ccy) ** 2 + 1e-8)

    # Periodic domain (period = 2.6)
    qx = np.mod(px + 1.3, 2.6) - 1.3
    qy = np.mod(py + 1.3, 2.6) - 1.3
    qz = np.mod(pz + 1.3, 2.6) - 1.3
    ax = np.abs(qx)
    ay = np.abs(qy)
    az = np.abs(qz)

    # Intersecting architectural cross-beams
    d_bx = np.maximum(ay, az) - 0.17
    d_by = np.maximum(az, ax) - 0.17
    d_bz = np.maximum(ax, ay) - 0.17
    d_bars = np.minimum(d_bx, np.minimum(d_by, d_bz))

    # Octahedral crystal pillars at lattice junctions
    d_oct = (ax + ay + az - 0.66) * 0.57735

    # Smooth union of beams & octahedra
    h = np.clip(0.5 + 0.5 * (d_oct - d_bars) / 0.16, 0.0, 1.0)
    d_lat = d_oct * (1.0 - h) + d_bars * h - 0.16 * h * (1.0 - h)

    return np.maximum(d_lat, d_corr)


def render_act3_hyperdim(
    t: float,
    kick: float,
    snare: float,
    high: float,
    assets: SceneAssets,
) -> np.ndarray:
    tl = t - T_ACT2_END  # 0.0 -> 11.25s

    # --- Half-Res True 3D SDF Sphere-Tracing Cyber-Cathedral ---
    cam_z = tl * 2.45
    cam_x = 0.52 * math.sin(0.42 * cam_z)
    cam_y = 0.36 * math.cos(0.36 * cam_z)

    look_z = cam_z + 1.8
    look_x = 0.52 * math.sin(0.42 * look_z)
    look_y = 0.36 * math.cos(0.36 * look_z)

    fwd = np.array([look_x - cam_x, look_y - cam_y, look_z - cam_z], dtype=np.float32)
    fwd /= float(np.linalg.norm(fwd))
    roll = 0.24 * math.sin(tl * 0.65)
    up_w = np.array([math.sin(roll), math.cos(roll), 0.0], dtype=np.float32)
    right = np.cross(fwd, up_w)
    right /= float(np.linalg.norm(right)) + 1e-8
    up = np.cross(right, fwd)

    focal = 1.45
    rdx = (fwd[0] * focal + UU_SH * right[0] + VV_SH * up[0]).astype(np.float32)
    rdy = (fwd[1] * focal + UU_SH * right[1] + VV_SH * up[1]).astype(np.float32)
    rdz = (fwd[2] * focal + UU_SH * right[2] + VV_SH * up[2]).astype(np.float32)
    inv_r = 1.0 / np.sqrt(rdx * rdx + rdy * rdy + rdz * rdz)
    rdx *= inv_r
    rdy *= inv_r
    rdz *= inv_r

    dist = np.zeros((SH, SW), dtype=np.float32)
    glow_acc = np.zeros((SH, SW), dtype=np.float32)
    max_d = 17.5

    for _ in range(26):
        px = cam_x + rdx * dist
        py = cam_y + rdy * dist
        pz = cam_z + rdz * dist
        d = _sdf_cathedral(px, py, pz)
        # Accumulate volumetric edge neon glow at near-misses
        glow_acc += 0.016 / (0.045 + np.abs(d))
        step = np.where((d > 0.008) & (dist < max_d), d * 0.86, 0.0)
        dist += step

    hx = cam_x + rdx * dist
    hy = cam_y + rdy * dist
    hz = cam_z + rdz * dist

    # 4-tap tetrahedron surface normal for sharp metallic specular + Fresnel lighting
    eps = 0.018
    d1 = _sdf_cathedral(hx + eps, hy - eps, hz - eps)
    d2 = _sdf_cathedral(hx - eps, hy - eps, hz + eps)
    d3 = _sdf_cathedral(hx - eps, hy + eps, hz - eps)
    d4 = _sdf_cathedral(hx + eps, hy + eps, hz + eps)
    nx = d1 - d2 - d3 + d4
    ny = -d1 - d2 + d3 + d4
    nz = -d1 + d2 - d3 + d4
    inv_n = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    nx *= inv_n
    ny *= inv_n
    nz *= inv_n

    # View-aligned Fresnel + point light ahead of camera
    ndotv = np.clip(-(nx * rdx + ny * rdy + nz * rdz), 0.0, 1.0)
    fresnel = np.power(1.0 - ndotv, 2.6)
    ldx = -rdx * 0.5 + 0.35
    ldy = -rdy * 0.5 + 0.55
    ldz = -rdz * 0.5
    ld_inv = 1.0 / np.sqrt(ldx * ldx + ldy * ldy + ldz * ldz + 1e-6)
    diff = np.clip(nx * ldx * ld_inv + ny * ldy * ld_inv + nz * ldz * ld_inv, 0.0, 1.0)

    # Pulsing cyber energy conduits running along the megastructure
    pulse_wave = np.power(0.5 + 0.5 * np.sin(hz * 2.4 - tl * 7.2), 6.0) * (0.65 + 0.95 * kick)
    grid_line = np.exp(-np.abs(np.sin(hx * 6.0) * np.sin(hy * 6.0)) * 24.0) * 0.55

    fog = np.exp(-dist * 0.145)
    hit = (dist < max_d - 0.25).astype(np.float32)

    # Electric Cyan / Ultraviolet / Laser Magenta Palette
    mat_r = (0.04 + 0.30 * diff + 0.95 * fresnel + 1.35 * pulse_wave) * hit
    mat_g = (0.08 + 0.42 * diff + 0.55 * fresnel + 0.45 * pulse_wave + 0.85 * grid_line) * hit
    mat_b = (0.18 + 0.72 * diff + 1.35 * fresnel + 1.25 * pulse_wave + 1.10 * grid_line) * hit

    g_clamp = np.minimum(glow_acc, 4.2) * (0.14 + 0.09 * kick)
    bg = np.empty((SH, SW, 3), dtype=np.float32)
    bg[..., 0] = mat_r * fog + (1.0 - fog) * 0.05 + g_clamp * (0.35 + 0.65 * snare)
    bg[..., 1] = mat_g * fog + (1.0 - fog) * 0.03 + g_clamp * 0.82
    bg[..., 2] = mat_b * fog + (1.0 - fog) * 0.16 + g_clamp * 1.45

    frame = upsample_2x(bg)

    # --- Full-Res 4D Tesseract (8-Cell) + Dual 16-Cell Polychoron ---
    overlay = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # 6-plane continuous 4D rotation
    r4 = rotation_matrix_4d(
        xy=tl * 0.38,
        xz=tl * 0.27,
        xw=tl * 0.86 + 0.35 * math.sin(tl * 0.5),
        yz=tl * 0.31,
        yw=tl * 0.64,
        zw=tl * 0.52,
    )
    scale_4 = 1.0 + 0.11 * kick

    # Project 4D Tesseract: R^4 -> R^3 -> 2D
    v4 = (assets.tess_v @ r4.T) * scale_4
    w_scale = 2.45 / (3.65 - v4[:, 3])
    v3 = v4[:, :3] * w_scale[:, None]
    sx, sy, inv_z = project_3d_points(v3, z_cam=5.4, fov_scale=760.0)

    # Translucent depth-sorted 4D square faces (iridescent holographic glass!)
    face_depths = np.mean(v3[assets.tess_f, 2], axis=1)
    for fi in np.argsort(face_depths):
        ids = assets.tess_f[fi]
        w_avg = float(np.mean(v4[ids, 3]))
        z_avg = float(face_depths[fi])
        dw = clamp((z_avg + 2.2) / 4.4, 0.12, 0.85)
        # W-coordinate colors shift from deep cyan (w<0) to radiant magenta-gold (w>0)
        w_t = clamp((w_avg + 1.6) / 3.2, 0.0, 1.0)
        fc = (
            int((18 + 95 * w_t) * dw),
            int((55 + 45 * (1.0 - w_t)) * dw),
            int((105 + 40 * w_t) * dw),
        )
        poly = [(float(sx[k]), float(sy[k])) for k in ids]
        draw.polygon(poly, fill=fc)

    # Crisp neon edges of 4D Tesseract
    for a, b in assets.tess_e:
        w_avg = 0.5 * (float(v4[a, 3]) + float(v4[b, 3]))
        w_t = clamp((w_avg + 1.5) / 3.0, 0.0, 1.0)
        z_avg = 0.5 * (float(v3[a, 2]) + float(v3[b, 2]))
        dw = clamp((z_avg + 2.4) / 4.2, 0.35, 1.0)
        # Outer colored glow + razor-sharp white-hot core
        ec_outer = (
            int((35 + 220 * w_t) * dw),
            int((235 - 125 * w_t) * dw),
            int(255 * dw),
        )
        draw.line((float(sx[a]), float(sy[a]), float(sx[b]), float(sy[b])), fill=ec_outer, width=4)
        draw.line((float(sx[a]), float(sy[a]), float(sx[b]), float(sy[b])), fill=(225, 248, 255), width=1)

    # Dual 4D 16-Cell orbiting inside/around in crisp champagne gold
    r4_dual = rotation_matrix_4d(-tl * 0.45, tl * 0.32, -tl * 0.72, tl * 0.25, -tl * 0.58, tl * 0.66)
    c4 = (assets.cell16_v @ r4_dual.T) * (0.92 + 0.08 * snare)
    cw_s = 2.45 / (3.85 - c4[:, 3])
    c3 = c4[:, :3] * cw_s[:, None]
    csx, csy, _ = project_3d_points(c3, z_cam=5.4, fov_scale=760.0)
    for a, b in assets.cell16_e:
        draw.line((float(csx[a]), float(csy[a]), float(csx[b]), float(csy[b])), fill=(255, 195, 85), width=1)

    # Glowing hyper-vertices
    for i in range(16):
        rad = 3.0 + 3.2 * clamp((float(v4[i, 3]) + 1.5) / 3.0, 0.0, 1.0) + 1.5 * kick
        x_i, y_i = float(sx[i]), float(sy[i])
        draw.ellipse((x_i - rad, y_i - rad, x_i + rad, y_i + rad), fill=(255, 255, 255))

    ov_f = np.asarray(overlay, dtype=np.float32) * (1.0 / 255.0)
    frame += ov_f * (1.20 + 0.30 * kick)

    # Streaming cyber data motes flying past the cathedral corridor
    z_m = np.mod(assets.c3_z - tl * 3.8, 7.8) + 0.25
    msx = WIDTH * 0.5 + (assets.c3_x / z_m) * 620.0
    msy = HEIGHT * 0.5 - (assets.c3_y / z_m) * 620.0
    mbr = np.clip(2.4 / z_m, 0.2, 2.0) * (0.7 + 0.6 * high)
    mcol = np.stack([mbr * 0.45, mbr * 1.15, mbr * 1.55], axis=1).astype(np.float32)
    splat_particles_bilinear(frame, msx, msy, mcol, spread=False)

    return frame


# =============================================================================
# ACT IV (30.00s - 41.25s): INFINITE FRACTAL & CURL FLUIDS // 無限力学系
# =============================================================================

def _curl_streamfunction(
    nx: np.ndarray, ny: np.ndarray, t: float
) -> np.ndarray:
    """Multi-octave animated streamfunction for divergence-free 2D fluid flow."""
    return (
        0.48 * np.sin(2.5 * nx + 0.75 * t) * np.cos(2.3 * ny - 0.62 * t)
        + 0.28 * np.sin(4.4 * nx - 2.1 * ny + 1.25 * t)
        + 0.17 * np.cos(5.8 * ny + 2.6 * nx - 1.55 * t)
        + 0.11 * np.sin(8.5 * nx + 6.5 * ny + 2.1 * t)
    )


def render_act4_fractal_fluid(
    t: float,
    kick: float,
    snare: float,
    mid: float,
    assets: SceneAssets,
) -> np.ndarray:
    tl = t - T_ACT3_END  # 0.0 -> 11.25s
    u_act = clamp(tl / (T_ACT4_END - T_ACT3_END))
    buildup = smoothstep(6.2, 11.15, tl)  # Intense gravitational vortex pull before Act V!

    # --- Half-Res Smooth-Iteration Morphing Complex Julia Set + Orbit Traps ---
    zoom = 1.22 + 0.85 * ease_in_out_cubic(u_act) + 0.55 * (buildup ** 2)
    rot_a = tl * 0.16 + 0.45 * (buildup ** 2)
    ca, sa = math.cos(rot_a), math.sin(rot_a)
    zr = (UU_SH * ca - VV_SH * sa) / zoom
    zi = (UU_SH * sa + VV_SH * ca) / zoom

    # Orbit parameter c(t) glides along the fractal boundary's richest filigree regions
    theta_c = 2.02 + tl * 0.115
    c_r = float(0.7885 * math.cos(theta_c) - 0.08 * math.sin(tl * 0.35))
    c_i = float(0.7885 * math.sin(theta_c) + 0.04 * math.cos(tl * 0.28))

    esc_iter = np.zeros((SH, SW), dtype=np.float32)
    escaped = np.zeros((SH, SW), dtype=bool)
    trap_cross = np.full((SH, SW), 10.0, dtype=np.float32)
    trap_ring = np.full((SH, SW), 10.0, dtype=np.float32)
    mag2_esc = np.full((SH, SW), 16.0, dtype=np.float32)

    n_iters = 28
    for k in range(n_iters):
        zr2 = zr * zr
        zi2 = zi * zi
        mag2 = zr2 + zi2
        newly = (~escaped) & (mag2 > 16.0)
        if np.any(newly):
            esc_iter[newly] = float(k)
            mag2_esc[newly] = mag2[newly]
            escaped |= newly

        # Track geometric orbit traps for backlit stained-glass filigree illumination
        trap_cross = np.minimum(trap_cross, np.minimum(np.abs(zr), np.abs(zi)))
        trap_ring = np.minimum(trap_ring, np.abs(np.sqrt(mag2 + 1e-6) - 0.82))

        active = ~escaped
        next_zi = 2.0 * zr * zi + c_i
        next_zr = zr2 - zi2 + c_r
        zr = np.where(active, next_zr, zr)
        zi = np.where(active, next_zi, zi)

    # Continuous smooth potential (zero contour banding!)
    log_zn = 0.5 * np.log(np.maximum(mag2_esc, 1.0001))
    nu = np.log(np.maximum(log_zn / math.log(2.0), 1e-6)) / math.log(2.0)
    smooth_i = np.where(escaped, esc_iter + 1.0 - nu, float(n_iters))
    norm_i = smooth_i / float(n_iters)

    # Iridescent sapphire -> electric teal -> imperial gold -> rose-magenta palette
    pal = iq_palette(
        norm_i * 1.65 + tl * 0.055,
        a=(0.24, 0.26, 0.36),
        b=(0.38, 0.36, 0.42),
        c=(1.00, 1.00, 1.00),
        d=(0.08, 0.32, 0.58),
    )

    # Backlit orbit-trap filaments
    glow_cross = np.exp(-trap_cross * 10.5) * (0.55 + 0.55 * mid + 0.65 * buildup)
    glow_ring = np.exp(-trap_ring * 14.0) * (0.45 + 0.65 * snare)
    interior_mask = (~escaped).astype(np.float32)

    bg = pal * (0.28 + 0.95 * np.power(norm_i, 0.72))[..., None] * (1.0 - 0.68 * interior_mask[..., None])
    bg[..., 0] += glow_cross * 0.95 + glow_ring * 1.15
    bg[..., 1] += glow_cross * 0.72 + glow_ring * 0.92
    bg[..., 2] += glow_cross * 0.35 + glow_ring * 1.35

    # Central singularity build-up glow during bars 20-21
    if buildup > 0.01:
        sing = np.exp(-(RR_SH * RR_SH) / (0.04 + 0.14 * (1.0 - buildup))) * (buildup ** 2) * 3.2
        bg[..., 0] += sing * 1.25
        bg[..., 1] += sing * 1.10
        bg[..., 2] += sing * 1.40

    frame = upsample_2x(bg)

    # --- Full-Res Persistent 2,400-Particle Divergence-Free Curl Fluid Silk ---
    assets.init_fluid_if_needed()
    assert assets.fluid_buf is not None
    assert assets.fl_x is not None and assets.fl_y is not None
    assert assets.fl_age is not None and assets.fl_seed is not None

    # Silky exponential persistence decay
    assets.fluid_buf *= 0.875

    eps = 0.015
    speed = 7.2 + 9.5 * buildup + 3.2 * kick
    px = assets.fl_x
    py = assets.fl_y
    age = assets.fl_age
    seed = assets.fl_seed

    for sub in range(3):
        nx = (px / WIDTH) * 2.0 - 1.0
        ny = (py / HEIGHT) * 2.0 - 1.0
        # Exact curl velocity v = (d_psi/dy, -d_psi/dx)
        vx = (_curl_streamfunction(nx, ny + eps, tl) - _curl_streamfunction(nx, ny - eps, tl)) / (2.0 * eps)
        vy = -(_curl_streamfunction(nx + eps, ny, tl) - _curl_streamfunction(nx - eps, ny, tl)) / (2.0 * eps)

        # Smoothly blend in spiral singularity suction during pre-climax build-up
        if buildup > 0.01:
            dist_c = np.sqrt(nx * nx + ny * ny + 0.02)
            in_x = (-nx - ny * 1.45) / dist_c
            in_y = (-ny + nx * 1.45) / dist_c
            vx = vx * (1.0 - buildup * 0.72) + in_x * (buildup * 3.4)
            vy = vy * (1.0 - buildup * 0.72) + in_y * (buildup * 3.4)

        px = px + vx * speed
        py = py + vy * speed

        # Bioluminescent cyan-gold-magenta silk colors
        life_fade = np.sin(np.clip(age, 0.0, 1.0) * math.pi)
        inten = (0.34 + 0.25 * buildup + 0.22 * snare) * life_fade
        cols = np.stack(
            [
                inten * (0.35 + 1.15 * seed),
                inten * (0.95 + 0.25 * np.sin(seed * 6.28 + tl)),
                inten * (1.35 - 0.55 * seed),
            ],
            axis=1,
        ).astype(np.float32)
        splat_particles_bilinear(assets.fluid_buf, px, py, cols, spread=False)

    age += 0.014
    dead = (age >= 1.0) | (px < 10.0) | (px > WIDTH - 10.0) | (py < 10.0) | (py > HEIGHT - 10.0)
    if np.any(dead):
        n_dead = int(np.sum(dead))
        # Deterministic respawn using frame-varying RNG
        resp_rng = np.random.default_rng(int(tl * 1000) + 999)
        px[dead] = resp_rng.uniform(35.0, WIDTH - 35.0, n_dead).astype(np.float32)
        py[dead] = resp_rng.uniform(35.0, HEIGHT - 35.0, n_dead).astype(np.float32)
        age[dead] = 0.0

    assets.fl_x = px
    assets.fl_y = py
    assets.fl_age = age

    frame += assets.fluid_buf * 1.18

    # Micro-vacuum dramatic dark pull in the final 0.10s right before the Act V drop!
    if tl > 11.12:
        vac = clamp((tl - 11.12) / 0.13)
        frame *= (1.0 - 0.88 * vac)

    return frame


# =============================================================================
# ACT V (41.25s - 52.50s): SINGULARITY OVERDRIVE // 極限突破「全演算融合・超新星」
# =============================================================================

def render_act5_overdrive(
    t: float,
    kick: float,
    snare: float,
    bass: float,
    spec96: np.ndarray,
    assets: SceneAssets,
) -> np.ndarray:
    tl = t - T_ACT4_END  # 0.0 -> 11.25s
    u_act = clamp(tl / (T_ACT5_END - T_ACT4_END))
    beat_phase = (tl / BEAT_SEC) % 1.0
    bar_idx = int(tl // BAR_SEC)  # 0..5

    # Release Act IV persistent fluid buffer to keep RAM lean
    assets.release_fluid()

    # Dynamic palette shift every 2 bars (Cyan-Gold -> Magenta-Cyan -> Incandescent Supernova)
    pal_phase = bar_idx * 0.28 + tl * 0.08

    # --- Half-Res Hyperspace Energy Tunnel + Volumetric Plasma Starburst ---
    r = RR_SH
    ang = AA_SH
    inv_r = 1.0 / (r + 0.085)
    tunnel_z = inv_r * 1.35 - tl * (5.2 + 2.4 * u_act)
    tunnel_a = ang + 0.45 * np.sin(tunnel_z * 0.45) + tl * 0.35

    # Intersecting hyperspace warp plasma ribs
    ribs = np.power(0.5 + 0.5 * np.cos(12.0 * tunnel_a + np.sin(tunnel_z * 1.4) * 1.8), 3.0)
    rings = np.power(0.5 + 0.5 * np.sin(tunnel_z * 3.8), 4.0)
    starburst = np.power(0.5 + 0.5 * np.cos(16.0 * ang - tl * 2.8 + r * 3.5), 4.0) * np.exp(-r * 0.85)

    # Beat-synced radial shockwave tearing across the tunnel
    shock_r = beat_phase * 2.15
    shock = np.exp(-((r - shock_r) ** 2) * 140.0) * (1.0 - beat_phase) * (0.95 + 0.75 * kick)

    tunnel_val = (ribs * 0.55 + rings * 0.72 + ribs * rings * 1.15) * np.clip(r * 1.25, 0.15, 1.35)
    pal = iq_palette(
        tunnel_z * 0.07 + pal_phase,
        a=(0.35, 0.25, 0.42),
        b=(0.55, 0.48, 0.55),
        c=(1.0, 1.0, 1.0),
        d=(0.05, 0.30, 0.62),
    )

    core_nova = np.exp(-(r * r) / (0.065 + 0.055 * kick + 0.12 * (u_act ** 3))) * (1.8 + 1.4 * kick + 2.6 * (u_act ** 3))

    bg = pal * (0.14 + tunnel_val * (0.65 + 0.45 * bass))[..., None]
    bg[..., 0] += starburst * (0.85 + 0.5 * snare) + shock * 1.10 + core_nova * 1.35
    bg[..., 1] += starburst * (0.72 + 0.4 * kick) + shock * 0.95 + core_nova * 1.12
    bg[..., 2] += starburst * 1.25 + shock * 1.35 + core_nova * 1.05

    frame = upsample_2x(bg)

    # --- Full-Res 3D Multi-Strand Torus Knot (p=3, q=5) + 96-Band Radial FFT Mandala ---
    # Beat-synced damped camera shake
    shake_mag = (7.5 * kick + 5.0 * snare) * (0.65 + 0.45 * u_act)
    shake_x = shake_mag * math.sin(tl * 97.3)
    shake_y = shake_mag * math.cos(tl * 113.7)
    cx_s = WIDTH * 0.5 + shake_x
    cy_s = HEIGHT * 0.5 + shake_y

    overlay = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # 1. Symmetrical 96-Bar Audio-Reactive Spectrum Ring
    n_bars = 96
    r_inner = 162.0 + 18.0 * kick
    for i in range(n_bars):
        # Mirror frequency spectrum cleanly left/right for iconic symmetry
        spec_idx = i if i < 48 else (95 - i)
        val = float(spec96[min(spec_idx * 2, 95)])
        ang_b = (i / n_bars) * 2.0 * math.pi - math.pi * 0.5 + tl * 0.25
        ca_b, sa_b = math.cos(ang_b), math.sin(ang_b)
        bar_len = 14.0 + (val ** 1.25) * 145.0 * (0.85 + 0.35 * kick)
        x0 = cx_s + ca_b * r_inner
        y0 = cy_s + sa_b * r_inner
        x1 = cx_s + ca_b * (r_inner + bar_len)
        y1 = cy_s + sa_b * (r_inner + bar_len)
        # Inner mirrored harmonic needle
        x_in = cx_s + ca_b * max(40.0, r_inner - bar_len * 0.32)
        y_in = cy_s + sa_b * max(40.0, r_inner - bar_len * 0.32)

        ct = (spec_idx / 48.0 + pal_phase) % 1.0
        cr = int(clamp(120 + 135 * math.cos(6.283 * (ct + 0.05)), 30, 255))
        cg = int(clamp(135 + 120 * math.cos(6.283 * (ct + 0.34)), 40, 255))
        cb = int(clamp(165 + 90 * math.cos(6.283 * (ct + 0.62)), 60, 255))
        draw.line((x0, y0, x1, y1), fill=(cr, cg, cb), width=3)
        draw.line((x0, y0, x_in, y_in), fill=(cr // 2, cg // 2, cb // 2), width=1)

    # Expanding crisp geometric shockwave ring on every beat
    sw_r = 95.0 + beat_phase * 560.0
    sw_a = max(0.0, 1.0 - beat_phase)
    if sw_a > 0.05:
        sw_c = (int(255 * sw_a), int(225 * sw_a), int(165 * sw_a))
        draw.ellipse((cx_s - sw_r, cy_s - sw_r, cx_s + sw_r, cy_s + sw_r), outline=sw_c, width=2)

    # 2. 3D Intertwined Multi-Strand Torus Knot (p=3, q=5) + Pulsing Core
    rot = rotation_matrix_3d(tl * 1.15, tl * 1.62, tl * 0.72)
    th = assets.knot_theta
    knot_scale = 0.88 + 0.16 * kick + 0.12 * bass
    strand_colors = [
        (255, 215, 95),
        (0, 240, 255),
        (255, 70, 195),
    ]
    for s_idx, col_s in enumerate(strand_colors):
        ph_s = s_idx * (2.0 * math.pi / 3.0) + tl * 1.4
        rk = (1.0 + 0.44 * np.cos(5.0 * th + ph_s)) * knot_scale
        kx = rk * np.cos(3.0 * th)
        ky = rk * np.sin(3.0 * th)
        kz = 0.46 * np.sin(5.0 * th + ph_s) * knot_scale
        kpts = np.stack([kx, ky, kz], axis=1) @ rot.T
        ksx, ksy, _ = project_3d_points(kpts, z_cam=4.6, fov_scale=660.0, cx=cx_s, cy=cy_s)

        # Draw segments depth-modulated for lush 3D crossover clarity
        n_k = len(th)
        for i in range(0, n_k, 2):
            j = (i + 2) % n_k
            zm = 0.5 * (float(kpts[i, 2]) + float(kpts[j, 2]))
            dw = clamp((zm + 1.6) / 3.2, 0.25, 1.0)
            w_seg = 4 if dw > 0.62 else 2
            seg_c = (int(col_s[0] * dw), int(col_s[1] * dw), int(col_s[2] * dw))
            draw.line((float(ksx[i]), float(ksy[i]), float(ksx[j]), float(ksy[j])), fill=seg_c, width=w_seg)
            if dw > 0.68:
                draw.line((float(ksx[i]), float(ksy[i]), float(ksx[j]), float(ksy[j])), fill=(255, 255, 255), width=1)

    # Central spiking crystalline icosahedron core
    core_v = (assets.ico_v @ rotation_matrix_3d(-tl * 2.1, tl * 1.8, -tl * 1.2).T) * (0.58 + 0.22 * kick)
    csx, csy, _ = project_3d_points(core_v, z_cam=4.6, fov_scale=660.0, cx=cx_s, cy=cy_s)
    for a, b in assets.ico_e:
        draw.line((float(csx[a]), float(csy[a]), float(csx[b]), float(csy[b])), fill=(255, 245, 210), width=2)

    ov_f = np.asarray(overlay, dtype=np.float32) * (1.0 / 255.0)
    frame += ov_f * (1.28 + 0.35 * kick)

    # 3. 1,800 Hyperspace Velocity-Stretched Warp Sparks
    warp_speed = 6.8 + 4.5 * u_act + 2.2 * kick
    z_curr = np.mod(assets.warp_z - tl * warp_speed, 7.2) + 0.22
    z_prev = z_curr + 0.38
    wx = np.cos(assets.warp_ang + tl * 0.45) * assets.warp_rad
    wy = np.sin(assets.warp_ang + tl * 0.45) * assets.warp_rad
    x0_w = cx_s + (wx / z_curr) * 580.0
    y0_w = cy_s - (wy / z_curr) * 580.0
    x1_w = cx_s + (wx / z_prev) * 580.0
    y1_w = cy_s - (wy / z_prev) * 580.0
    br_w = np.clip(2.6 / z_curr, 0.2, 2.4)
    col_w = np.stack(
        [
            br_w * (0.65 + 0.95 * assets.warp_col),
            br_w * (0.95 + 0.35 * (1.0 - assets.warp_col)),
            br_w * (1.45 - 0.45 * assets.warp_col),
        ],
        axis=1,
    ).astype(np.float32)
    # Splat 4 interpolated samples along each velocity vector for sleek hyperspace light streaks!
    for s_step in (0.0, 0.33, 0.66, 1.0):
        px_w = x0_w + (x1_w - x0_w) * s_step
        py_w = y0_w + (y1_w - y0_w) * s_step
        splat_particles_bilinear(frame, px_w, py_w, col_w * (1.0 - 0.55 * s_step), spread=False)

    return frame


# =============================================================================
# ACT VI (52.50s - 60.00s): TRANSCENDENCE // 終焉と証明「静寂の結晶」
# =============================================================================

def render_act6_transcendence(
    t: float,
    mid: float,
    assets: SceneAssets,
) -> np.ndarray:
    tl = t - T_ACT5_END  # 0.0 -> 7.50s
    u_act = clamp(tl / (T_ACT6_END - T_ACT5_END))

    # --- Half-Res Volumetric Aurora Borealis Ribbons & Serene Starry Twilight ---
    u = UU_SH
    v = VV_SH
    # Deep arctic twilight sky gradient
    sky_t = np.clip((v + 1.0) * 0.5, 0.0, 1.0)
    bg = np.empty((SH, SW, 3), dtype=np.float32)
    bg[..., 0] = 0.014 + 0.035 * np.power(1.0 - sky_t, 2.5)
    bg[..., 1] = 0.024 + 0.055 * np.power(1.0 - sky_t, 2.0)
    bg[..., 2] = 0.058 + 0.095 * (1.0 - sky_t * 0.5)

    # Four undulating translucent Aurora Borealis curtains with altitude spectral shift
    for layer in range(4):
        f_l = 1.35 + layer * 0.48
        ph_l = tl * (0.42 + layer * 0.14) + layer * 1.7
        base_y = -0.18 + layer * 0.17 + 0.14 * np.sin(u * f_l + ph_l) + 0.07 * np.cos(u * (f_l * 2.1) - ph_l * 1.3)
        dy = v - base_y
        # Sharp bright bottom edge, soft rising vertical curtains
        curtain = np.where(
            dy >= 0.0,
            np.exp(-dy * (2.6 + layer * 0.45)),
            np.exp(dy * 16.0),
        )
        ribbons = 0.55 + 0.45 * np.sin(u * (7.5 + layer * 3.0) + ph_l * 1.8 + np.sin(u * 2.5 + tl) * 2.0)
        aur = curtain * np.power(np.clip(ribbons, 0.0, 1.0), 1.6) * (0.28 + 0.12 * mid)
        alt_t = np.clip(dy * 1.6, 0.0, 1.0)
        # Emerald-aqua base transitioning to royal violet-rose upper atmosphere
        bg[..., 0] += aur * (0.15 + 0.95 * alt_t)
        bg[..., 1] += aur * (1.18 - 0.62 * alt_t)
        bg[..., 2] += aur * (0.78 + 0.58 * alt_t)

    # Subtle starry sky backdrop
    su = (u + 2.0) * 38.0
    sv = (v + 1.5) * 38.0
    iu, iv = np.floor(su), np.floor(sv)
    fu, fv = su - iu, sv - iv
    hs = np.mod(np.sin(iu * 127.1 + iv * 311.7) * 43758.5453, 1.0)
    twinkle = 0.65 + 0.35 * np.sin(tl * 3.5 + hs * 90.0)
    sd2 = (fu - 0.5) ** 2 + (fv - 0.5) ** 2
    st_val = np.where(hs > 0.962, np.exp(-sd2 * 70.0) * twinkle * 1.35, 0.0)
    bg[..., 0] += st_val * 0.95
    bg[..., 1] += st_val * 0.98
    bg[..., 2] += st_val * 1.15

    # Soft central golden horizon bloom
    h_glow = np.exp(-(u * u * 0.55 + (v + 0.05) ** 2 * 3.2)) * 0.38
    bg[..., 0] += h_glow * 1.15
    bg[..., 1] += h_glow * 0.85
    bg[..., 2] += h_glow * 0.52

    frame = upsample_2x(bg)

    # --- Full-Res Slow-Motion 3D Sacred Harmonic Lotus Mandala ---
    overlay = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    rot_lotus = rotation_matrix_3d(0.48 + 0.12 * math.sin(tl * 0.4), tl * 0.26, 0.10 * math.cos(tl * 0.35))
    th_l = np.linspace(0.0, 2.0 * math.pi, 360, dtype=np.float32)

    for petal_layer, (k_freq, scale_p, col_p) in enumerate(
        [
            (6.0, 1.48, (255, 212, 128)),
            (12.0, 1.18, (110, 235, 255)),
            (8.0, 1.82, (205, 155, 255)),
        ]
    ):
        rad_p = (0.65 + 0.38 * np.cos(k_freq * th_l + tl * 0.35 * (1 if petal_layer % 2 == 0 else -1))) * scale_p
        lx = rad_p * np.cos(th_l)
        ly = rad_p * np.sin(th_l)
        lz = 0.28 * np.sin(k_freq * th_l * 0.5 + tl * 0.4) * scale_p
        lpts = np.stack([lx, ly, lz], axis=1) @ rot_lotus.T
        lsx, lsy, _ = project_3d_points(lpts, z_cam=4.8, fov_scale=640.0, cx=WIDTH * 0.5, cy=HEIGHT * 0.48)
        pts_l = [(float(lsx[i]), float(lsy[i])) for i in range(len(th_l))]
        pts_l.append(pts_l[0])
        draw.line(pts_l, fill=col_p, width=2 if petal_layer < 2 else 1)

    ov_f = np.asarray(overlay, dtype=np.float32) * (1.0 / 255.0)
    frame += ov_f * 0.72

    # --- 850 Floating Golden Bokeh Embers Drifting Upward ---
    ex = np.mod(assets.emb_x + np.sin(tl * 0.9 + assets.emb_ph) * 28.0, WIDTH)
    ey = np.mod(assets.emb_y - tl * assets.emb_vy, HEIGHT)
    ebr = assets.emb_sz * (0.55 + 0.45 * np.sin(tl * 2.4 + assets.emb_ph))
    ecol = np.stack([ebr * 1.45, ebr * 1.05, ebr * 0.52], axis=1).astype(np.float32)
    splat_particles_bilinear(frame, ex, ey, ecol, spread=True)

    # Graceful cinema fade to obsidian silence in final 2.0 seconds (58.0s -> 60.0s)
    if t > 58.0:
        fade_out = 1.0 - ease_in_out_cubic((t - 58.0) / 2.0)
        frame *= fade_out

    return frame


# =============================================================================
# CINEMATIC TYPOGRAPHY, BEAT-SYNCED IMPACT FLASHES & LIVE TELEMETRY HUD
# =============================================================================

def render_hud_and_titles(
    t: float,
    frame_idx: int,
    kick: float,
    snare: float,
    fonts: FontManager,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Returns (emissive_glow_rgb_f32, crisp_hud_rgba_f32):
      - emissive_glow_rgb_f32 is added BEFORE HDR bloom for radiant backlit titles
      - crisp_hud_rgba_f32 is alpha-blended AFTER bloom for razor-sharp readability
    """
    glow_img = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    hud_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow_img)
    h_draw = ImageDraw.Draw(hud_img)

    cjk = fonts.has_cjk

    # Determine act metadata
    if t < T_ACT1_END:
        act_num, act_jp, act_en = "01", "黎明 // 零からの覚醒", "GENESIS — GEODESIC CORE"
    elif t < T_ACT2_END:
        act_num, act_jp, act_en = "02", "事象の地平線 // 重力レンズ", "EVENT HORIZON — GR RAYBENDING"
    elif t < T_ACT3_END:
        act_num, act_jp, act_en = "03", "高次元結晶 // 4D幾何", "HYPERDIMENSION — 4D × SDF"
    elif t < T_ACT4_END:
        act_num, act_jp, act_en = "04", "無限力学系 // 流体とフラクタル", "FRACTAL CHAOS — JULIA × CURL"
    elif t < T_ACT5_END:
        act_num, act_jp, act_en = "05", "極限突破 // 超新星演算", "OVERDRIVE — SINGULARITY PEAK"
    else:
        act_num, act_jp, act_en = "06", "終焉と証明 // 静寂の結晶", "TRANSCENDENCE — FINAL PROOF"

    # Global finale fade on HUD chrome
    chrome_fade = 1.0
    if t < 0.8:
        chrome_fade = smoothstep(0.15, 0.8, t)
    elif t > 57.8:
        chrome_fade = 1.0 - smoothstep(57.8, 59.6, t)

    # Dynamic slim 2.35-inspired cinema frame bars (subtle open-breath during climax)
    bar_h = int(round(36 - (10 * kick if T_ACT4_END <= t < T_ACT5_END else 0)))
    bar_a = int(218 * chrome_fade)
    if bar_a > 2:
        h_draw.rectangle((0, 0, WIDTH, bar_h), fill=(4, 6, 12, bar_a))
        h_draw.rectangle((0, HEIGHT - bar_h, WIDTH, HEIGHT), fill=(4, 6, 12, bar_a))
        line_c = (110, 215, 255, int(95 * chrome_fade))
        h_draw.line((0, bar_h, WIDTH, bar_h), fill=line_c, width=1)
        h_draw.line((0, HEIGHT - bar_h, WIDTH, HEIGHT - bar_h), fill=line_c, width=1)

        # Top telemetry bar
        f_mono = fonts.get("mono", 13)
        f_lbl = fonts.get("cjk" if cjk else "latin", 13)
        sec_i = int(t)
        ms_i = int((t - sec_i) * 100)
        tc_str = f"REC ●  00:{sec_i:02d}.{ms_i:02d}  /  01:00.00"
        bpm_str = f"128.0 BPM  ·  BAR {int(t // BAR_SEC) + 1:02d}/32  ·  FRM {frame_idx + 1:04d}/{TOTAL_FRAMES}"
        phase_str = f"PHASE {act_num}  //  {act_jp if cjk else act_en}"

        txt_a = int(205 * chrome_fade)
        h_draw.text((22, 10), tc_str, font=f_mono, fill=(255, 225, 160, txt_a))
        draw_tracked_text(h_draw, WIDTH * 0.5, 17, phase_str, f_lbl, (175, 232, 255, txt_a), tracking=1.5)
        draw_tracked_text(h_draw, WIDTH - 22, 17, bpm_str, f_mono, (185, 200, 225, int(175 * chrome_fade)), align="right")

        # Bottom subtle timeline progress bar
        prog = clamp(t / DURATION)
        px0, px1 = 22, WIDTH - 22
        py = HEIGHT - bar_h // 2
        h_draw.line((px0, py, px1, py), fill=(60, 85, 115, int(110 * chrome_fade)), width=2)
        h_draw.line((px0, py, px0 + (px1 - px0) * prog, py), fill=(80, 235, 255, int(235 * chrome_fade)), width=2)
        # Act tick marks along progress bar
        for act_t in (T_ACT1_END, T_ACT2_END, T_ACT3_END, T_ACT4_END, T_ACT5_END):
            tx = px0 + (px1 - px0) * (act_t / DURATION)
            h_draw.line((tx, py - 4, tx, py + 4), fill=(255, 210, 120, int(160 * chrome_fade)), width=1)

    # -------------------------------------------------------------------------
    # ACT I OPENING HERO TITLE (t = 1.6s -> 6.8s)
    # -------------------------------------------------------------------------
    if 1.55 <= t <= 6.95:
        a_in = smoothstep(1.55, 2.35, t)
        a_out = 1.0 - smoothstep(5.95, 6.95, t)
        al = a_in * a_out
        if al > 0.01:
            tr = 16.0 * (1.0 - ease_out_cubic(clamp((t - 1.55) / 1.4))) + 10.0
            main_txt = "極限証明" if cjk else "LIMIT BREAKER"
            sub_txt = "PROOF OF ABSOLUTE LIMIT  —  60s PROCEDURAL CINEMA"
            f_main = fonts.get("cjk" if cjk else "latin", 86 if cjk else 68)
            f_sub = fonts.get("latin", 18)

            # Radiant cyan-gold glow behind text
            g_col = (int(90 * al), int(215 * al), int(255 * al))
            draw_tracked_text(g_draw, WIDTH * 0.5, HEIGHT * 0.50, main_txt, f_main, (*g_col, 255), tracking=tr)

            # Razor-sharp title & hairline accent
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.50, main_txt, f_main, (255, 250, 240, int(250 * al)), tracking=tr
            )
            rule_w = 240.0 * ease_out_expo(clamp((t - 1.85) / 0.9))
            h_draw.line(
                (WIDTH * 0.5 - rule_w, HEIGHT * 0.585, WIDTH * 0.5 + rule_w, HEIGHT * 0.585),
                fill=(255, 208, 118, int(225 * al)),
                width=2,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.625, sub_txt, f_sub, (185, 232, 255, int(220 * al)), tracking=4.5
            )

    # -------------------------------------------------------------------------
    # ACT II, III, IV SLEEK LOWER-LEFT CHAPTER CALLOUTS
    # -------------------------------------------------------------------------
    chapter_cards = [
        (T_ACT1_END + 0.45, T_ACT1_END + 4.45, "PHASE 02 // RELATIVITY", "事象の地平線" if cjk else "EVENT HORIZON", "SCHWARZSCHILD GEODESIC RAY-BENDING · DOPPLER ACCRETION"),
        (T_ACT2_END + 0.45, T_ACT2_END + 4.45, "PHASE 03 // HYPERDIMENSION", "高次元結晶" if cjk else "4D TESSERACT", "INFINITE 3D SDF RAYMARCHING · 6-PLANE 4D PROJECTION"),
        (T_ACT3_END + 0.45, T_ACT3_END + 4.45, "PHASE 04 // INFINITE CHAOS", "無限力学系" if cjk else "INFINITE FRACTAL", "COMPLEX JULIA ORBIT TRAP · 2400 CURL-NOISE FLUID RIBBONS"),
    ]
    for t0, t1, kicker, title, detail in chapter_cards:
        if t0 <= t <= t1:
            al = smoothstep(t0, t0 + 0.55, t) * (1.0 - smoothstep(t1 - 0.65, t1, t))
            slide = (1.0 - ease_out_cubic(clamp((t - t0) / 0.65))) * 32.0
            x_base = 56.0 - slide
            y_base = HEIGHT - 155.0
            # Vertical luminous accent bar
            h_draw.rectangle(
                (x_base - 14, y_base - 8, x_base - 10, y_base + 82),
                fill=(70, 235, 255, int(240 * al)),
            )
            f_k = fonts.get("mono", 14)
            f_t = fonts.get("cjk" if cjk else "latin", 42)
            f_d = fonts.get("mono", 13)
            h_draw.text((x_base, y_base - 6), kicker, font=f_k, fill=(255, 210, 125, int(230 * al)))
            g_draw.text((x_base, y_base + 14), title, font=f_t, fill=(int(70 * al), int(185 * al), int(240 * al)))
            h_draw.text((x_base, y_base + 14), title, font=f_t, fill=(250, 252, 255, int(248 * al)))
            h_draw.text((x_base, y_base + 68), detail, font=f_d, fill=(175, 215, 245, int(205 * al)))

    # -------------------------------------------------------------------------
    # ACT V BEAT-LOCKED KINETIC KANJI IMPACT FLASHES! (Bars 22, 24, 26)
    # -------------------------------------------------------------------------
    impacts = [
        (T_ACT4_END + 0.00, T_ACT4_END + 3.40, "限界突破" if cjk else "LIMIT BREAKER", "SINGULARITY OVERDRIVE"),
        (T_ACT4_END + 3.75, T_ACT4_END + 7.15, "演算覚醒" if cjk else "AWAKENED", "ALL ENGINES CONVERGED"),
        (T_ACT4_END + 7.50, T_ACT4_END + 10.95, "極限到達" if cjk else "ABSOLUTE PEAK", "TRANSCENDING DIMENSIONS"),
    ]
    for t0, t1, big_txt, sub_txt in impacts:
        if t0 <= t <= t1:
            dt = t - t0
            punch = 1.0 - ease_out_expo(clamp(dt / 0.24))
            fade_out = 1.0 - smoothstep(t1 - 0.42, t1, t)
            al = clamp(smoothstep(0.0, 0.06, dt) * fade_out)
            f_sz = int(round((102 if cjk else 80) * (1.0 + 0.34 * punch)))
            f_big = fonts.get("cjk" if cjk else "latin", f_sz)
            f_sub = fonts.get("latin", 19)
            chroma_dx = 16.0 * punch + 5.0 * kick

            # Chromatic RGB impact ghosting onto emissive bloom layer!
            draw_tracked_text(
                g_draw, WIDTH * 0.5 - chroma_dx, HEIGHT * 0.50, big_txt, f_big,
                (int(255 * al), int(45 * al), int(145 * al), 255), tracking=12.0,
            )
            draw_tracked_text(
                g_draw, WIDTH * 0.5 + chroma_dx, HEIGHT * 0.50, big_txt, f_big,
                (int(25 * al), int(235 * al), int(255 * al), 255), tracking=12.0,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.50, big_txt, f_big,
                (255, 252, 245, int(245 * al)), tracking=12.0,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.615, sub_txt, f_sub,
                (255, 220, 140, int(230 * al)), tracking=7.5,
            )

    # -------------------------------------------------------------------------
    # ACT VI SERENE FINALE TITLE LOCKUP (t = 53.3s -> 59.7s)
    # -------------------------------------------------------------------------
    if t >= T_ACT5_END + 0.75:
        a_in = smoothstep(T_ACT5_END + 0.75, T_ACT5_END + 2.05, t)
        a_out = 1.0 - smoothstep(58.0, 59.75, t)
        al = a_in * a_out
        if al > 0.01:
            tl6 = t - (T_ACT5_END + 0.75)
            track_exp = 10.0 + tl6 * 2.2
            fin_main = "極限証明" if cjk else "TRANSCENDENCE"
            fin_sub = "BEYOND THE LIMIT"
            fin_meta = "100% PROCEDURAL PYTHON · NUMPY + PILLOW · 1800 FRAMES · 128 BPM SYNTH"

            f_m = fonts.get("cjk" if cjk else "latin", 84 if cjk else 66)
            f_s = fonts.get("latin", 22)
            f_mt = fonts.get("mono", 13)

            draw_tracked_text(
                g_draw, WIDTH * 0.5, HEIGHT * 0.45, fin_main, f_m,
                (int(255 * al), int(200 * al), int(105 * al), 255), tracking=track_exp,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.45, fin_main, f_m,
                (255, 252, 244, int(252 * al)), tracking=track_exp,
            )
            rw = 270.0 * ease_out_expo(clamp(tl6 / 1.4))
            h_draw.line(
                (WIDTH * 0.5 - rw, HEIGHT * 0.545, WIDTH * 0.5 + rw, HEIGHT * 0.545),
                fill=(255, 215, 130, int(220 * al)),
                width=2,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.59, fin_sub, f_s,
                (170, 238, 255, int(235 * al)), tracking=9.0,
            )
            draw_tracked_text(
                h_draw, WIDTH * 0.5, HEIGHT * 0.65, fin_meta, f_mt,
                (195, 210, 230, int(180 * al)), tracking=2.0,
            )

    glow_f = np.asarray(glow_img, dtype=np.float32) * (1.0 / 255.0)
    hud_f = np.asarray(hud_img, dtype=np.float32) * (1.0 / 255.0)
    return glow_f, hud_f


# =============================================================================
# CINEMA POST-PROCESSING PIPELINE (BLOOM + ANAMORPHIC FLARE + ACES + CHROMA + GRAIN)
# =============================================================================

def transition_flash_energy(t: float) -> Tuple[float, Tuple[float, float, float]]:
    """Beat-locked optical transition flashes at exact act boundaries."""
    flashes = [
        (T_ACT1_END, 0.34, 1.85, (0.75, 0.95, 1.15)),  # Genesis -> Black Hole
        (T_ACT2_END, 0.32, 1.55, (0.55, 0.90, 1.25)),  # Black Hole -> Hyperdimension
        (T_ACT3_END, 0.42, 1.10, (0.65, 1.05, 0.95)),  # Hyperdimension -> Fractal Fluids
        (T_ACT4_END, 0.46, 2.55, (1.25, 1.05, 0.90)),  # Fractal -> OVERDRIVE DROP!
        (T_ACT5_END, 1.25, 3.10, (1.35, 1.15, 0.85)),  # Overdrive -> Supernova Transcendence!
    ]
    total_e = 0.0
    col = [0.0, 0.0, 0.0]
    for tc, width_s, peak, rgb in flashes:
        dt = t - tc
        if -0.06 <= dt <= width_s:
            if dt < 0.0:
                val = peak * (1.0 + dt / 0.06) * 0.65
            else:
                val = peak * math.exp(-dt * (4.2 / width_s))
            total_e += val
            col[0] += val * rgb[0]
            col[1] += val * rgb[1]
            col[2] += val * rgb[2]
    return total_e, (col[0], col[1], col[2])


def postprocess_frame(
    frame_hdr: np.ndarray,
    glow_txt: np.ndarray,
    hud_rgba: np.ndarray,
    t: float,
    frame_idx: int,
    kick: float,
    snare: float,
) -> np.ndarray:
    """
    Full HDR Cinema Pipeline:
      1. Additive emissive text glow + beat-locked optical transition wash
      2. Quarter-res dual-scale HDR optical bloom + horizontal anamorphic lens streaks
      3. Beat-reactive edge-clamped radial/horizontal chromatic aberration
      4. Radial vignette + ACES Narkowicz filmic tone mapping + 12-bit sRGB LUT
      5. Crisp RGBA HUD/Title alpha composition + subtle organic cinema film grain
    """
    hdr = frame_hdr + glow_txt * 1.35

    # Optical transition flash wash
    fl_e, fl_col = transition_flash_energy(t)
    if fl_e > 0.005:
        hdr[..., 0] += fl_col[0]
        hdr[..., 1] += fl_col[1]
        hdr[..., 2] += fl_col[2]

    # Quarter-res HDR Bloom + Horizontal Anamorphic Cinema Lens Flare
    q = downsample_4x(np.maximum(hdr - 0.52, 0.0))
    bloom_q = box_blur_rgb(q, rx=9, ry=9, passes=2)
    anamorphic_q = box_blur_rgb(np.maximum(q - 0.35, 0.0), rx=38, ry=1, passes=2)
    # Tint anamorphic streak subtle cinema cyan-blue
    anamorphic_q[..., 0] *= 0.45
    anamorphic_q[..., 1] *= 0.85
    anamorphic_q[..., 2] *= 1.35

    bloom_full = upsample_2x(upsample_2x(bloom_q * 0.62 + anamorphic_q * 0.42))
    hdr = hdr + bloom_full

    # Beat-reactive horizontal chromatic aberration (edge-clamped, zero wraparound)
    ca_px = int(round(1.0 + 3.2 * kick + 2.4 * snare + (2.5 if T_ACT4_END <= t < T_ACT5_END else 0.0)))
    if t >= T_ACT5_END:
        ca_px = 0  # Crystal-clear serene optics in Act VI
    if ca_px >= 1:
        r_ch = hdr[..., 0].copy()
        b_ch = hdr[..., 2].copy()
        hdr[:, ca_px:, 0] = r_ch[:, :-ca_px]
        hdr[:, :ca_px, 0] = r_ch[:, :1]
        hdr[:, :-ca_px, 2] = b_ch[:, ca_px:]
        hdr[:, -ca_px:, 2] = b_ch[:, -1:]

    # Vignette + ACES Filmic Tone Mapping
    hdr = np.maximum(hdr, 0.0) * VIGNETTE_MASK * 1.06
    mapped = (hdr * (2.51 * hdr + 0.03)) / (hdr * (2.43 * hdr + 0.59) + 0.14)
    mapped = np.clip(mapped, 0.0, 1.0)

    # Crisp RGBA HUD & Title alpha composite in sRGB-normalized space
    # First map HDR -> sRGB float [0, 1] via LUT for blazing speed, then composite HUD + grain
    lut_idx = np.clip((mapped * 4095.0).astype(np.int32), 0, 4095)
    rgb_u8 = SRGB_LUT_U8[lut_idx]

    # Blend crisp RGBA HUD + subtle micro film grain
    rgb_f = rgb_u8.astype(np.float32)
    alpha = hud_rgba[..., 3:4]
    if float(np.max(alpha)) > 0.002:
        rgb_f = rgb_f * (1.0 - alpha) + (hud_rgba[..., :3] * 255.0) * alpha

    # Subtle animated cinema film grain (precomputed tile shift -> zero RNG overhead!)
    gx = (frame_idx * 17) % 64
    gy = (frame_idx * 31) % 64
    grain = GRAIN_TILE[gy : gy + HEIGHT, gx : gx + WIDTH, :]
    grain_amt = 2.6 if t < 58.2 else 2.6 * clamp((60.0 - t) / 1.8)
    rgb_f += grain * grain_amt

    return np.ascontiguousarray(np.clip(rgb_f, 0.0, 255.0), dtype=np.uint8)


# =============================================================================
# MAIN STREAMING RENDER PIPELINE -> FFMPEG -> output.mp4
# =============================================================================

def main() -> None:
    t_start = time.perf_counter()
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg executable was not found on PATH.")

    script_dir = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    out_path = script_dir / "output.mp4"

    print(
        f"[LIMIT BREAKER] Initializing 60.0s procedural cinema "
        f"({WIDTH}x{HEIGHT} @ {FPS}fps, {TOTAL_FRAMES} frames, {BPM:.0f} BPM)...",
        flush=True,
    )

    fonts = FontManager()
    print(
        f"[LIMIT BREAKER] Typography: CJK={'ON' if fonts.has_cjk else 'FALLBACK-LATIN'} "
        f"({fonts.cjk_path or fonts.latin_bold_path or 'Pillow default'})",
        flush=True,
    )

    # 1. Synthesize full 60.0s stereo soundtrack + extract real per-frame FFT curves
    tmp_fd, tmp_wav_str = tempfile.mkstemp(prefix="limit_breaker_audio_", suffix=".wav")
    os.close(tmp_fd)
    tmp_wav = Path(tmp_wav_str)

    proc: Optional[subprocess.Popen] = None
    try:
        t_a0 = time.perf_counter()
        audio_feat = synthesize_soundtrack(tmp_wav)
        print(
            f"[LIMIT BREAKER] Soundtrack synthesized & FFT-analyzed in "
            f"{time.perf_counter() - t_a0:.2f}s ({SR} Hz stereo).",
            flush=True,
        )

        assets = SceneAssets()

        # 2. Launch ffmpeg encoder piping raw RGB24 video + muxing WAV audio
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
            "-i", "-",
            "-i", str(tmp_wav),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ]
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None

        kick_arr = audio_feat["kick"]
        snare_arr = audio_feat["snare"]
        bass_arr = audio_feat["bass"]
        mid_arr = audio_feat["mid"]
        high_arr = audio_feat["high"]
        spec_arr = audio_feat["spec96"]

        # 3. Render & stream all 1,800 frames sequentially
        t_r0 = time.perf_counter()
        for f in range(TOTAL_FRAMES):
            t = f / float(FPS)
            kick = float(kick_arr[f])
            snare = float(snare_arr[f])
            bass = float(bass_arr[f])
            mid = float(mid_arr[f])
            high = float(high_arr[f])

            if t < T_ACT1_END:
                frame_hdr = render_act1_genesis(t, kick, bass, mid, assets)
            elif t < T_ACT2_END:
                frame_hdr = render_act2_blackhole(t, kick, bass, mid, assets)
            elif t < T_ACT3_END:
                frame_hdr = render_act3_hyperdim(t, kick, snare, high, assets)
            elif t < T_ACT4_END:
                frame_hdr = render_act4_fractal_fluid(t, kick, snare, mid, assets)
            elif t < T_ACT5_END:
                frame_hdr = render_act5_overdrive(t, kick, snare, bass, spec_arr[f], assets)
            else:
                frame_hdr = render_act6_transcendence(t, mid, assets)

            glow_txt, hud_rgba = render_hud_and_titles(t, f, kick, snare, fonts)
            out_rgb = postprocess_frame(frame_hdr, glow_txt, hud_rgba, t, f, kick, snare)

            try:
                proc.stdin.write(out_rgb.tobytes())
            except BrokenPipeError as exc:
                stderr_txt = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
                raise RuntimeError(f"ffmpeg pipe broken at frame {f}: {stderr_txt}") from exc

            if (f + 1) % 150 == 0 or f == TOTAL_FRAMES - 1:
                elapsed = time.perf_counter() - t_r0
                fps_eff = (f + 1) / max(elapsed, 1e-6)
                eta = (TOTAL_FRAMES - (f + 1)) / max(fps_eff, 1e-6)
                print(
                    f"[LIMIT BREAKER] Frame {f + 1:4d}/{TOTAL_FRAMES} "
                    f"({100.0 * (f + 1) / TOTAL_FRAMES:5.1f}%) | "
                    f"{fps_eff:5.1f} fps | elapsed {elapsed:5.1f}s | ETA {eta:5.1f}s",
                    flush=True,
                )

        proc.stdin.close()
        stderr_data = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with status {ret}: {stderr_data}")

        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError(f"Output file was not created properly at {out_path}")

        size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
        total_s = time.perf_counter() - t_start
        print(
            f"[LIMIT BREAKER] COMPLETE -> {out_path} ({size_mb:.2f} MB, {DURATION:.1f}s) "
            f"in {total_s:.1f}s total.",
            flush=True,
        )
    finally:
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        try:
            if tmp_wav.exists():
                tmp_wav.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
