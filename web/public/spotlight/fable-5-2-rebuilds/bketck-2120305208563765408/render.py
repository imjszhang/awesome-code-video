#!/usr/bin/env python3
"""
《夜航电台 / Night Ferry Radio》
Pure-code 30-second stereo indie-electronic / lo-fi city-night track synthesizer
and kinetic music video renderer (1280x720, 30 fps, 900 frames).

Dependencies: Python stdlib + NumPy + Pillow + /opt/homebrew/bin/ffmpeg
Output: output.mp4 saved beside this script.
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
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Global Video & Audio Configuration
# ---------------------------------------------------------------------------
W, H = 1280, 720
FPS = 30
DURATION = 30.0
N_FRAMES = int(round(DURATION * FPS))  # 900 frames

SR = 44100
N_SAMPLES = int(round(SR * DURATION))  # 1,323,000 samples

BPM = 80.0
BEAT_SEC = 60.0 / BPM      # 0.75 s (22.5 frames)
BAR_SEC = BEAT_SEC * 4.0   # 3.00 s (90 frames exact; 10 bars = 30.0 s exact)

Y_HORIZON = 442            # Even for exact 2x anti-aliased water reflection
H_WAT = H - Y_HORIZON      # 278 (even)
MOON_CX, MOON_CY = 640, 192
EQ_BOX = 380               # Square additive canvas around moon

_RESAMPLE = getattr(Image, "Resampling", Image)
RESAMPLE_LANCZOS = _RESAMPLE.LANCZOS
RESAMPLE_BILINEAR = _RESAMPLE.BILINEAR
RESAMPLE_BICUBIC = _RESAMPLE.BICUBIC

FFMPEG_DEFAULT = "/opt/homebrew/bin/ffmpeg"

# Verified macOS CJK font candidates (never pass CJK glyphs to ASCII fonts)
CJK_FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Supplemental/Songti.ttc",
]

LATIN_SANS_CANDIDATES = [
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]

LATIN_MONO_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Monaco.ttf",
    "/System/Library/Fonts/Courier.ttc",
]


# ---------------------------------------------------------------------------
# Math, Color, and Fast Clipped Compositing Helpers
# ---------------------------------------------------------------------------
def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 0.0 if x < e0 else 1.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(x: float) -> float:
    t = clamp(x, 0.0, 1.0)
    u = 1.0 - t
    return 1.0 - u * u * u


def ease_in_out_sine(x: float) -> float:
    t = clamp(x, 0.0, 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * t)


def rgb_u8(r: float, g: float, b: float) -> Tuple[int, int, int]:
    return (
        int(clamp(round(r), 0, 255)),
        int(clamp(round(g), 0, 255)),
        int(clamp(round(b), 0, 255)),
    )


def rgba_u8(r: float, g: float, b: float, a: float) -> Tuple[int, int, int, int]:
    return (
        int(clamp(round(r), 0, 255)),
        int(clamp(round(g), 0, 255)),
        int(clamp(round(b), 0, 255)),
        int(clamp(round(a), 0, 255)),
    )


def img_rgba_to_pm(img: Image.Image) -> Tuple[np.ndarray, np.ndarray]:
    """Convert PIL RGBA image into premultiplied float32 RGB [0,1] and alpha (H,W,1)."""
    arr = np.asarray(img.convert("RGBA"), dtype=np.float32) * (1.0 / 255.0)
    alpha = np.ascontiguousarray(arr[:, :, 3:4])
    pm_rgb = np.ascontiguousarray(arr[:, :, :3] * alpha)
    return pm_rgb, alpha


def img_rgb_to_f32(img: Image.Image) -> np.ndarray:
    """Convert PIL RGB image into contiguous float32 RGB [0,1]."""
    return np.ascontiguousarray(np.asarray(img.convert("RGB"), dtype=np.float32) * (1.0 / 255.0))


def blit_alpha(
    dst: np.ndarray,
    pm_rgb: np.ndarray,
    alpha: np.ndarray,
    x: float,
    y: float,
    opacity: float = 1.0,
) -> None:
    """In-place premultiplied alpha composite with exact boundary clipping."""
    if opacity <= 1e-4:
        return
    dh, dw = dst.shape[:2]
    sh, sw = pm_rgb.shape[:2]
    ix = int(round(x))
    iy = int(round(y))
    dx0 = 0 if ix < 0 else ix
    dy0 = 0 if iy < 0 else iy
    dx1 = dw if ix + sw > dw else ix + sw
    dy1 = dh if iy + sh > dh else iy + sh
    if dx0 >= dx1 or dy0 >= dy1:
        return
    sx0 = dx0 - ix
    sy0 = dy0 - iy
    sx1 = sx0 + (dx1 - dx0)
    sy1 = sy0 + (dy1 - dy0)

    region = dst[dy0:dy1, dx0:dx1]
    if opacity >= 0.9999:
        region *= 1.0 - alpha[sy0:sy1, sx0:sx1]
        region += pm_rgb[sy0:sy1, sx0:sx1]
    else:
        a = alpha[sy0:sy1, sx0:sx1] * np.float32(opacity)
        region *= 1.0 - a
        region += pm_rgb[sy0:sy1, sx0:sx1] * np.float32(opacity)


def blit_add(
    dst: np.ndarray,
    rgb: np.ndarray,
    x: float,
    y: float,
    gain: float = 1.0,
) -> None:
    """In-place additive composite with exact boundary clipping."""
    if gain <= 1e-4:
        return
    dh, dw = dst.shape[:2]
    sh, sw = rgb.shape[:2]
    ix = int(round(x))
    iy = int(round(y))
    dx0 = 0 if ix < 0 else ix
    dy0 = 0 if iy < 0 else iy
    dx1 = dw if ix + sw > dw else ix + sw
    dy1 = dh if iy + sh > dh else iy + sh
    if dx0 >= dx1 or dy0 >= dy1:
        return
    sx0 = dx0 - ix
    sy0 = dy0 - iy
    sx1 = sx0 + (dx1 - dx0)
    sy1 = sy0 + (dy1 - dy0)

    if abs(gain - 1.0) <= 1e-4:
        dst[dy0:dy1, dx0:dx1] += rgb[sy0:sy1, sx0:sx1]
    else:
        dst[dy0:dy1, dx0:dx1] += rgb[sy0:sy1, sx0:sx1] * np.float32(gain)


def make_radial_glow(
    size: int,
    color: Tuple[float, float, float],
    power: float = 2.4,
    core_boost: float = 0.0,
) -> np.ndarray:
    """Create a smooth radial float32 glow sprite centered in (size, size, 3)."""
    coords = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    yy, xx = np.meshgrid(coords, coords, indexing="ij")
    r = np.sqrt(xx * xx + yy * yy)
    fall = np.clip(1.0 - r, 0.0, 1.0) ** power
    col = np.array(color, dtype=np.float32).reshape(1, 1, 3)
    out = fall[:, :, None] * col
    if core_boost > 0.0:
        core = np.clip(1.0 - r * 3.0, 0.0, 1.0) ** 2.2
        out += core[:, :, None] * np.float32(core_boost)
    return np.ascontiguousarray(out)


def make_bokeh_disk(size: int, color: Tuple[float, float, float]) -> np.ndarray:
    """Create a cinematic lens bokeh circle with subtle bright outer rim."""
    coords = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    yy, xx = np.meshgrid(coords, coords, indexing="ij")
    r = np.sqrt(xx * xx + yy * yy)
    edge = np.clip((0.92 - r) / 0.22, 0.0, 1.0)
    edge = edge * edge * (3.0 - 2.0 * edge)
    rim = 0.72 + 0.36 * np.exp(-((r - 0.68) / 0.16) ** 2)
    halo = 0.22 * (np.clip(1.0 - r, 0.0, 1.0) ** 2.0)
    val = edge * rim + halo
    col = np.array(color, dtype=np.float32).reshape(1, 1, 3)
    return np.ascontiguousarray(val[:, :, None] * col)


def upscale_2x_bilinear(arr: np.ndarray) -> np.ndarray:
    """Fast pure-NumPy 2x bilinear upscale preserving float32 HDR precision."""
    h2, w2, c = arr.shape
    out = np.empty((h2 * 2, w2 * 2, c), dtype=np.float32)
    out[0::2, 0::2] = arr
    out[0::2, 1:-1:2] = 0.5 * (arr[:, :-1] + arr[:, 1:])
    out[0::2, -1] = arr[:, -1]
    out[1:-1:2] = 0.5 * (out[0:-2:2] + out[2::2])
    out[-1] = out[-2]
    return out


# ---------------------------------------------------------------------------
# Font Management (Strict CJK Safety - Zero Tofu Boxes)
# ---------------------------------------------------------------------------
def has_non_ascii(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def char_advance(font: ImageFont.FreeTypeFont, ch: str) -> float:
    if hasattr(font, "getlength"):
        return float(font.getlength(ch))
    if hasattr(font, "getbbox"):
        box = font.getbbox(ch)
        if box is not None and ch.strip():
            return float(max(1, box[2] - box[0]))
    if hasattr(font, "getsize"):
        return float(font.getsize(ch)[0])
    return 10.0


def measure_tracked(font: ImageFont.FreeTypeFont, text: str, tracking: float = 0.0) -> float:
    if not text:
        return 0.0
    total = 0.0
    for idx, ch in enumerate(text):
        total += char_advance(font, ch)
        if idx < len(text) - 1:
            total += tracking
    return total


def draw_tracked(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, ...],
    tracking: float = 0.0,
) -> None:
    cursor = float(x)
    for ch in text:
        draw.text((cursor, y), ch, font=font, fill=fill)
        cursor += char_advance(font, ch) + tracking


class FontManager:
    """Loads verified macOS CJK fonts and strictly routes all non-ASCII text to them."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[str, int, int], ImageFont.FreeTypeFont] = {}
        self.cjk_reg: Tuple[str, int] = self._find_cjk(bold=False)
        self.cjk_bold: Tuple[str, int] = self._find_cjk(bold=True)
        self.latin_sans_reg: Tuple[str, int] = self._find_latin(LATIN_SANS_CANDIDATES, bold=False)
        self.latin_sans_bold: Tuple[str, int] = self._find_latin(LATIN_SANS_CANDIDATES, bold=True)
        self.latin_mono: Tuple[str, int] = self._find_latin(LATIN_MONO_CANDIDATES, bold=False)

    @staticmethod
    def _probe_ttc(path: str, max_idx: int = 8) -> List[Tuple[int, str, str]]:
        found: List[Tuple[int, str, str]] = []
        if not os.path.isfile(path):
            return found
        for idx in range(max_idx):
            try:
                f = ImageFont.truetype(path, 24, index=idx)
                fam, style = f.getname() if hasattr(f, "getname") else ("", "")
                found.append((idx, (fam or "").lower(), (style or "").lower()))
            except OSError:
                break
        return found

    def _find_cjk(self, bold: bool) -> Tuple[str, int]:
        fallback: Optional[Tuple[str, int]] = None
        for path in CJK_FONT_CANDIDATES:
            faces = self._probe_ttc(path, max_idx=12)
            if not faces:
                continue
            # Prefer Simplified Chinese face when TTC contains both SC and TC
            sc_faces = [fc for fc in faces if "tc" not in fc[1] and "hk" not in fc[1]]
            pool = sc_faces if sc_faces else faces
            if fallback is None:
                fallback = (path, pool[0][0])

            if bold:
                for idx, _fam, st in pool:
                    if any(k in st for k in ("w6", "semibold", "demibold", "bold", "w7", "w5")):
                        return (path, idx)
                for idx, _fam, st in pool:
                    if "medium" in st:
                        return (path, idx)
            else:
                for idx, _fam, st in pool:
                    if any(k in st for k in ("w3", "regular", "normal", "w4")):
                        return (path, idx)
                for idx, _fam, st in pool:
                    if any(k in st for k in ("medium", "light")):
                        return (path, idx)
        if fallback is not None:
            return fallback
        raise RuntimeError(
            "No verified macOS CJK font found. Expected /System/Library/Fonts/Hiragino Sans GB.ttc "
            "or /System/Library/Fonts/STHeiti Medium.ttc."
        )

    def _find_latin(self, candidates: Sequence[str], bold: bool) -> Tuple[str, int]:
        for path in candidates:
            faces = self._probe_ttc(path, max_idx=10)
            if not faces:
                continue
            if bold:
                for idx, _fam, st in faces:
                    if ("medium" in st or "bold" in st) and "italic" not in st and "condensed" not in st:
                        return (path, idx)
            else:
                for idx, _fam, st in faces:
                    if ("regular" in st or "light" in st) and "italic" not in st and "condensed" not in st:
                        return (path, idx)
            return (path, faces[0][0])
        return self.cjk_bold if bold else self.cjk_reg

    def _load(self, path: str, idx: int, size: int) -> ImageFont.FreeTypeFont:
        key = (path, idx, int(size))
        if key not in self._cache:
            self._cache[key] = ImageFont.truetype(path, int(size), index=idx)
        return self._cache[key]

    def get(self, text: str, size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
        """Strictly select verified CJK font if text contains ANY non-ASCII character."""
        if has_non_ascii(text):
            path, idx = self.cjk_bold if bold else self.cjk_reg
            return self._load(path, idx, size)
        if mono:
            path, idx = self.latin_mono
            return self._load(path, idx, size)
        path, idx = self.latin_sans_bold if bold else self.latin_sans_reg
        return self._load(path, idx, size)


# ---------------------------------------------------------------------------
# Audio Synthesis: 《夜航电台 / Night Ferry Radio》 (30s Stereo, 80 BPM, Eb Maj)
# ---------------------------------------------------------------------------
def midi_to_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def add_stereo(buf: np.ndarray, sl: np.ndarray, sr: np.ndarray, start_idx: int) -> None:
    n_buf = buf.shape[0]
    n_sig = sl.shape[0]
    d0 = max(0, start_idx)
    d1 = min(n_buf, start_idx + n_sig)
    if d0 >= d1:
        return
    s0 = d0 - start_idx
    s1 = s0 + (d1 - d0)
    buf[d0:d1, 0] += sl[s0:s1]
    buf[d0:d1, 1] += sr[s0:s1]


def fft_lowpass_stereo(sig: np.ndarray, cutoff_hz: float, order: float = 4.0) -> np.ndarray:
    n = sig.shape[0]
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    resp = 1.0 / np.sqrt(1.0 + (freqs / max(cutoff_hz, 20.0)) ** (2.0 * order))
    out = np.empty_like(sig)
    for ch in (0, 1):
        spec = np.fft.rfft(sig[:, ch])
        out[:, ch] = np.fft.irfft(spec * resp, n=n)
    return out


def fft_bandpass_mono(sig: np.ndarray, lo_hz: float, hi_hz: float, order: float = 3.0) -> np.ndarray:
    n = sig.shape[0]
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    hp = 1.0 / np.sqrt(1.0 + (max(lo_hz, 1.0) / np.maximum(freqs, 1.0)) ** (2.0 * order))
    hp[0] = 0.0
    lp = 1.0 / np.sqrt(1.0 + (freqs / max(hi_hz, lo_hz + 10.0)) ** (2.0 * order))
    return np.fft.irfft(np.fft.rfft(sig) * (hp * lp), n=n)


def fft_convolve_stereo(sig: np.ndarray, ir: np.ndarray) -> np.ndarray:
    n_sig = sig.shape[0]
    n_ir = ir.shape[0]
    n_fft = 1 << (n_sig + n_ir - 1).bit_length()
    out = np.empty((n_sig, 2), dtype=np.float64)
    for ch in (0, 1):
        sf = np.fft.rfft(sig[:, ch], n=n_fft)
        irf = np.fft.rfft(ir[:, ch], n=n_fft)
        out[:, ch] = np.fft.irfft(sf * irf, n=n_fft)[:n_sig]
    return out


def synth_rhodes_note(freq: float, dur: float, vel: float, detune: float = 0.0) -> np.ndarray:
    """Warm Fender Rhodes voice: glassy hammer-tine transient + velvety harmonic body."""
    tail = 1.15
    n = int((dur + tail) * SR)
    t = np.arange(n, dtype=np.float64) / SR
    f = freq + detune

    # Subtle tape wow/flutter pitch drift
    phase = 2.0 * math.pi * f * t + 0.012 * np.sin(2.0 * math.pi * 0.42 * t)

    # Smooth ADSR-like envelope with gentle release
    atk = np.minimum(t / 0.008, 1.0)
    atk = atk * atk * (3.0 - 2.0 * atk)
    decay_body = np.exp(-t / 1.45)
    rel = np.where(t > dur, np.exp(-(t - dur) / 0.28), 1.0)
    env = atk * decay_body * rel

    # Bell-like tine attack (FM ping + upper harmonic burst)
    tine_env = np.exp(-t / 0.075) * atk
    tine_fm = 0.45 * tine_env * np.sin(phase * 7.0 + 0.3)
    tine_ping = 0.14 * np.exp(-t / 0.055) * np.sin(phase * 4.0)

    body = (
        1.00 * np.sin(phase + tine_fm)
        + 0.24 * np.exp(-t / 0.85) * np.sin(phase * 2.0)
        + 0.07 * np.exp(-t / 0.40) * np.sin(phase * 3.0)
        + tine_ping
    )
    sig = np.tanh(body * 1.12) * env * vel
    return sig


def synth_bass_note(freq: float, dur: float, vel: float) -> np.ndarray:
    """Round muted lo-fi electric/sub bass with audible upper harmonics on all speakers."""
    n = int((dur + 0.18) * SR)
    t = np.arange(n, dtype=np.float64) / SR
    atk = np.minimum(t / 0.014, 1.0)
    atk = atk * (2.0 - atk)
    rel = np.where(t > dur, np.exp(-(t - dur) / 0.055), 1.0)
    env = atk * np.exp(-t / 1.15) * rel

    # Subtle finger slide settle
    p = 2.0 * math.pi * freq * t - 0.12 * np.exp(-t / 0.022)
    wave_sig = (
        1.00 * np.sin(p)
        + 0.42 * np.exp(-t / 0.42) * np.sin(2.0 * p + 0.2)
        + 0.11 * np.exp(-t / 0.18) * np.sin(3.0 * p)
    )
    return np.tanh(wave_sig * 1.25) * env * vel


def synth_bell_note(freq: float, dur: float, vel: float) -> np.ndarray:
    """Nostalgic celesta / glassy music-box bell arpeggio voice."""
    n = int((dur + 0.95) * SR)
    t = np.arange(n, dtype=np.float64) / SR
    atk = np.minimum(t / 0.005, 1.0)
    env = atk * np.exp(-t / 0.62)
    w = 2.0 * math.pi * freq * t
    sig = (
        1.00 * np.sin(w)
        + 0.28 * np.exp(-t / 0.28) * np.sin(2.0 * w)
        + 0.13 * np.exp(-t / 0.14) * np.sin(3.0 * w + 0.4)
        + 0.05 * np.exp(-t / 0.065) * np.sin(5.4 * w)
    )
    return sig * env * vel


def synth_lead_note(freq: float, dur: float, vel: float) -> np.ndarray:
    """Dreamy singing glass-flute / synth-bell chorus lead with delayed gentle vibrato."""
    n = int((dur + 0.65) * SR)
    t = np.arange(n, dtype=np.float64) / SR
    atk = np.minimum(t / 0.035, 1.0)
    atk = atk * atk * (3.0 - 2.0 * atk)
    rel = np.where(t > dur, np.exp(-(t - dur) / 0.22), 1.0)
    env = atk * np.exp(-t / 1.35) * rel

    vib_depth = np.clip((t - 0.14) / 0.22, 0.0, 1.0) * 0.0042
    vib = 2.0 * math.pi * freq * np.cumsum(vib_depth * np.sin(2.0 * math.pi * 4.8 * t)) / SR
    w = 2.0 * math.pi * freq * t + vib
    sig = (
        0.92 * np.sin(w)
        + 0.26 * np.exp(-t / 0.55) * np.sin(2.0 * w)
        + 0.09 * np.exp(-t / 0.22) * np.sin(3.0 * w)
    )
    return sig * env * vel


def synth_foghorn(dur: float = 2.4, vel: float = 0.20) -> Tuple[np.ndarray, np.ndarray]:
    """Distant misty harbor ferry foghorn (open fifth Eb2 + Bb2) bathed in atmosphere."""
    n = int((dur + 0.4) * SR)
    t = np.arange(n, dtype=np.float64) / SR
    atk = np.clip(t / 0.65, 0.0, 1.0)
    atk = atk * atk * (3.0 - 2.0 * atk)
    rel = np.clip((dur - t) / 0.95, 0.0, 1.0)
    rel = rel * rel * (3.0 - 2.0 * rel)
    env = atk * rel

    f1 = midi_to_hz(39)  # Eb2 (77.78 Hz)
    f2 = midi_to_hz(46)  # Bb2 (116.54 Hz)
    drift = 1.0 - 0.004 * np.clip(t / dur, 0.0, 1.0)
    p1 = 2.0 * math.pi * np.cumsum(f1 * drift) / SR
    p2 = 2.0 * math.pi * np.cumsum(f2 * drift) / SR

    h1 = np.sin(p1) + 0.36 * np.sin(2.0 * p1) + 0.12 * np.sin(3.0 * p1)
    h2 = 0.68 * (np.sin(p2) + 0.28 * np.sin(2.0 * p2) + 0.08 * np.sin(3.0 * p2))
    sl = np.tanh((h1 + 0.92 * h2) * 0.9) * env * vel
    sr = np.tanh((0.90 * h1 + h2) * 0.9) * env * vel
    return sl, sr


def synthesize_track() -> Tuple[np.ndarray, List[float], List[float]]:
    """Compose and synthesize the full 30-second stereo lo-fi indie-electronic track."""
    rng = np.random.default_rng(20261207)

    rhodes = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    pad = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    bass = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    bells = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    lead = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    drums = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    snare_bus = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    horn = np.zeros((N_SAMPLES, 2), dtype=np.float64)

    # 1. Atmospheric Rain Bed + Warm Vinyl Crackle
    white_l = rng.standard_normal(N_SAMPLES)
    white_r = rng.standard_normal(N_SAMPLES)
    freqs = np.fft.rfftfreq(N_SAMPLES, 1.0 / SR)
    pink_shape = 1.0 / (np.maximum(freqs, 18.0) ** 0.58)
    pink_shape[0] = 0.0
    rain_lp = 1.0 / np.sqrt(1.0 + (freqs / 2150.0) ** 4)
    rain_hp = 1.0 / np.sqrt(1.0 + (170.0 / np.maximum(freqs, 1.0)) ** 4)
    rain_filter = pink_shape * rain_lp * rain_hp

    rain_l = np.fft.irfft(np.fft.rfft(white_l) * rain_filter, n=N_SAMPLES)
    rain_r = np.fft.irfft(np.fft.rfft(white_r) * rain_filter, n=N_SAMPLES)
    rain_norm = max(np.std(rain_l), np.std(rain_r), 1e-6)
    t_full = np.arange(N_SAMPLES, dtype=np.float64) / SR
    rain_swell = 0.85 + 0.15 * np.sin(2.0 * math.pi * 0.11 * t_full)
    ambient = np.column_stack([rain_l, rain_r]) / rain_norm * 0.036 * rain_swell[:, None]

    # Subtle distant vinyl crackle & dusty pops
    crackle_l = np.zeros(N_SAMPLES, dtype=np.float64)
    crackle_r = np.zeros(N_SAMPLES, dtype=np.float64)
    n_pops = 440
    pop_pos = rng.integers(0, N_SAMPLES - 64, size=n_pops)
    pop_amp = (rng.exponential(0.32, size=n_pops) ** 1.45) * 0.055
    pop_pan = rng.uniform(0.15, 0.85, size=n_pops)
    imp_t = np.arange(40, dtype=np.float64) / SR
    imp_base = np.exp(-imp_t / 0.00055) * np.sin(2.0 * math.pi * 2900.0 * imp_t + 0.4)
    for pos, amp, pan in zip(pop_pos, pop_amp, pop_pan):
        sign = 1.0 if rng.random() > 0.5 else -1.0
        a = min(amp, 0.14) * sign
        crackle_l[pos : pos + 40] += imp_base * a * (1.0 - pan)
        crackle_r[pos : pos + 40] += imp_base * a * pan

    # Fine continuous micro-hiss from vinyl groove
    hiss = rng.standard_normal(N_SAMPLES)
    hiss_f = fft_bandpass_mono(hiss, 2800.0, 8800.0, order=2.0)
    hiss_f = hiss_f / max(np.std(hiss_f), 1e-6) * 0.0065
    ambient[:, 0] += crackle_l + hiss_f
    ambient[:, 1] += crackle_r + np.roll(hiss_f, 19)

    # 2. Chord Progressions (5 Cycles x 6.0s = 30.0s exact, Eb Major / C minor)
    # Each entry: (start_sec, dur_sec, bass_midi, rhodes_midis, arp_midis, cycle_idx)
    c_ab9 = [56, 60, 63, 67, 70]
    c_gm7 = [55, 58, 62, 65, 70]
    c_cm9 = [55, 58, 62, 63, 67]
    c_fm9 = [53, 56, 60, 63, 67]
    c_bb9sus = [56, 60, 63, 65, 67]
    c_eb9 = [55, 58, 62, 65, 67]

    # Elevated luminous chorus voicings
    c_ab9_hi = [56, 60, 63, 67, 70, 72]
    c_gm11_hi = [55, 58, 62, 65, 70, 72]
    c_cm9_hi = [55, 58, 62, 63, 67, 74]
    c_fm9_hi = [53, 56, 60, 63, 67, 72]
    c_bb9_hi = [56, 60, 63, 65, 70, 72]

    arp_ab = [75, 79, 82, 79, 84, 82, 79, 75]
    arp_gm = [74, 77, 82, 77, 79, 82, 77, 74]
    arp_cm = [75, 79, 82, 86, 82, 79, 75, 74]
    arp_fm = [75, 79, 80, 84, 80, 79, 75, 72]
    arp_bb = [75, 77, 79, 82, 84, 82, 79, 77]

    chords: List[Tuple[float, float, int, List[int], List[int], int]] = [
        # Cycle 0: Intro (0.0 - 6.0s)
        (0.0, 1.5, 44, c_ab9, arp_ab, 0),
        (1.5, 1.5, 43, c_gm7, arp_gm, 0),
        (3.0, 1.5, 36, c_cm9, arp_cm, 0),
        (4.5, 1.5, 41, c_fm9, arp_fm, 0),
        # Cycle 1: Verse 1 (6.0 - 12.0s)
        (6.0, 1.5, 44, c_ab9, arp_ab, 1),
        (7.5, 1.5, 43, c_gm7, arp_gm, 1),
        (9.0, 1.5, 36, c_cm9, arp_cm, 1),
        (10.5, 1.5, 34, c_bb9sus, arp_bb, 1),
        # Cycle 2: Verse 2 / Lift (12.0 - 18.0s)
        (12.0, 1.5, 44, c_ab9, arp_ab, 2),
        (13.5, 1.5, 43, c_gm7, arp_gm, 2),
        (15.0, 1.5, 36, c_cm9, arp_cm, 2),
        (16.5, 0.75, 41, c_fm9, arp_fm[:4], 2),
        (17.25, 0.75, 34, c_bb9sus, arp_bb[:4], 2),
        # Cycle 3: Chorus / Climax (18.0 - 24.0s)
        (18.0, 1.5, 44, c_ab9_hi, arp_ab, 3),
        (19.5, 1.5, 43, c_gm11_hi, arp_gm, 3),
        (21.0, 1.5, 36, c_cm9_hi, arp_cm, 3),
        (22.5, 0.75, 41, c_fm9_hi, arp_fm[:4], 3),
        (23.25, 0.75, 34, c_bb9_hi, arp_bb[:4], 3),
        # Cycle 4: Outro (24.0 - 30.0s)
        (24.0, 1.5, 44, c_ab9, arp_ab, 4),
        (25.5, 1.5, 43, c_gm7, arp_gm, 4),
        (27.0, 3.0, 39, c_eb9, [], 4),
    ]

    # 3. Synthesize Rhodes Chords + Warm Analog Pad + Bassline + Bell Arpeggio
    for t0, dur, bass_m, notes, arp, cyc in chords:
        vel_scale = {0: 0.78, 1: 0.88, 2: 0.94, 3: 1.04, 4: 0.76}[cyc]
        # Rolled warm Rhodes chord strike
        for j, m in enumerate(notes):
            roll = j * (0.024 if cyc in (0, 4) else 0.017) + rng.uniform(-0.002, 0.002)
            st = int((t0 + max(0.0, roll)) * SR)
            v = (0.145 / (len(notes) ** 0.35)) * vel_scale * rng.uniform(0.92, 1.07)
            if j == len(notes) - 1:
                v *= 1.12
            sig = synth_rhodes_note(midi_to_hz(m), dur - roll * 0.5, v, detune=rng.uniform(-0.28, 0.28))
            # Stereo keyboard spread (lower slightly left, higher slightly right)
            pan = clamp(0.32 + 0.38 * (j / max(1, len(notes) - 1)), 0.2, 0.8)
            add_stereo(rhodes, sig * math.cos(pan * math.pi * 0.5), sig * math.sin(pan * math.pi * 0.5), st)

        # Gentle Rhodes syncopated ghost re-comp in Verse & Chorus
        if cyc in (1, 2, 3) and dur >= 1.5:
            ghost_t = t0 + BEAT_SEC * 1.5  # "and" of beat 2
            for j, m in enumerate(notes[1:4]):
                st = int((ghost_t + j * 0.012) * SR)
                v = 0.052 * vel_scale
                sig = synth_rhodes_note(midi_to_hz(m), 0.32, v, detune=rng.uniform(-0.2, 0.2))
                pan = 0.42 + 0.14 * j
                add_stereo(rhodes, sig * math.cos(pan * math.pi * 0.5), sig * math.sin(pan * math.pi * 0.5), st)

        # Warm Stereo Analog Pad (Cycles 2, 3, 4; faint shimmer in Cycle 1)
        pad_gain = {0: 0.022, 1: 0.032, 2: 0.058, 3: 0.088, 4: 0.052}[cyc]
        n_pad = int((dur + 0.55) * SR)
        tp = np.arange(n_pad, dtype=np.float64) / SR
        p_atk = np.clip(tp / 0.36, 0.0, 1.0)
        p_atk = p_atk * p_atk * (3.0 - 2.0 * p_atk)
        p_rel = np.clip((dur + 0.42 - tp) / 0.46, 0.0, 1.0)
        p_rel = p_rel * p_rel * (3.0 - 2.0 * p_rel)
        p_env = p_atk * p_rel * pad_gain / max(1, len(notes[:4]))
        pl = np.zeros(n_pad, dtype=np.float64)
        pr = np.zeros(n_pad, dtype=np.float64)
        for m in notes[:4]:
            fh = midi_to_hz(m)
            for det, wl, wr in ((-0.45, 0.8, 0.35), (0.0, 0.65, 0.65), (0.48, 0.35, 0.8)):
                w = 2.0 * math.pi * (fh + det) * tp
                tone = np.sin(w) + 0.28 * np.sin(2.0 * w) + 0.09 * np.sin(3.0 * w)
                pl += tone * wl
                pr += tone * wr
        add_stereo(pad, pl * p_env, pr * p_env, int(t0 * SR))

        # Soft Lo-Fi Bassline
        if cyc in (1, 2, 3):
            b_vel = 0.30 if cyc == 3 else 0.26
            if dur >= 1.5:
                # Root on downbeat, subtle warm 5th/octave syncopation
                b_sig1 = synth_bass_note(midi_to_hz(bass_m), 0.92, b_vel)
                add_stereo(bass, b_sig1, b_sig1, int(t0 * SR))
                fifth_m = bass_m + 7 if bass_m <= 41 else bass_m - 5
                b_sig2 = synth_bass_note(midi_to_hz(fifth_m), 0.28, b_vel * 0.56)
                add_stereo(bass, b_sig2, b_sig2, int((t0 + 0.75 * 1.5) * SR))
                # Soft passing pickup into next chord on Verse 2 & Chorus
                if cyc in (2, 3):
                    b_sig3 = synth_bass_note(midi_to_hz(bass_m + 12), 0.14, b_vel * 0.34)
                    add_stereo(bass, b_sig3, b_sig3, int((t0 + 1.32) * SR))
            else:
                b_sig = synth_bass_note(midi_to_hz(bass_m), dur * 0.88, b_vel * 0.95)
                add_stereo(bass, b_sig, b_sig, int(t0 * SR))
        elif cyc == 4 and t0 in (24.0, 27.0):
            # Lingering warm sub-swell in Outro
            b_sig = synth_bass_note(midi_to_hz(bass_m), 2.1 if t0 == 27.0 else 1.35, 0.20)
            add_stereo(bass, b_sig, b_sig, int(t0 * SR))

        # Glassy Bell Arpeggio
        step = BEAT_SEC * 0.25  # 16th note (0.1875s)
        if cyc == 0 and arp and t0 >= 1.5:
            # Sparse dreamlike intro chimes
            for k in (0, 3, 6):
                if k < len(arp):
                    bt = t0 + k * step
                    bs = synth_bell_note(midi_to_hz(arp[k]), 0.45, 0.048)
                    pan = 0.28 if k % 2 == 0 else 0.72
                    add_stereo(bells, bs * (1.0 - pan), bs * pan, int(bt * SR))
        elif cyc == 1 and arp:
            # Gentle open arpeggio hints in Verse 1
            for k in (0, 2, 5):
                if k < len(arp):
                    bt = t0 + k * step
                    bs = synth_bell_note(midi_to_hz(arp[k]), 0.40, 0.052)
                    pan = 0.3 + 0.4 * ((k // 2) % 2)
                    add_stereo(bells, bs * (1.0 - pan), bs * pan, int(bt * SR))
        elif cyc in (2, 3) and arp:
            # Full sparkling stereo lo-fi bell arpeggio (with subtle 16th swing)
            base_v = 0.068 if cyc == 2 else 0.076
            for k, bm in enumerate(arp):
                swing_off = 0.014 if (k % 2 == 1) else 0.0
                bt = t0 + k * step + swing_off
                accent = 1.15 if k % 4 == 0 else (0.76 if k % 2 == 1 else 0.95)
                bs = synth_bell_note(midi_to_hz(bm), 0.34, base_v * accent)
                pan = 0.5 + 0.34 * math.sin(k * 1.15 + t0)
                add_stereo(bells, bs * (1.0 - pan), bs * pan, int(bt * SR))
        elif cyc == 4 and arp:
            # Thinning nostalgic bell echoes
            for k in (0, 2, 4):
                if k < len(arp):
                    bt = t0 + k * step * 1.4
                    bs = synth_bell_note(midi_to_hz(arp[k]), 0.65, 0.052 * (1.0 - 0.18 * k))
                    pan = 0.32 + 0.16 * k
                    add_stereo(bells, bs * (1.0 - pan), bs * pan, int(bt * SR))

    # Final Ebmaj9 shimmering harp-bell resolution roll (27.0 - 29.6s)
    final_roll = [63, 67, 70, 74, 75, 79, 82, 86]
    for idx, bm in enumerate(final_roll):
        bt = 27.04 + idx * 0.155
        bs = synth_bell_note(midi_to_hz(bm), 1.4, 0.058 * (0.95 - 0.04 * idx))
        pan = 0.25 + 0.50 * (idx / (len(final_roll) - 1))
        add_stereo(bells, bs * (1.0 - pan), bs * pan, int(bt * SR))

    # Stereo suitcase Rhodes auto-pan tremolo
    pan_lfo = 0.5 + 0.24 * np.sin(2.0 * math.pi * 2.25 * t_full)
    rhodes[:, 0] *= 0.82 + 0.36 * (1.0 - pan_lfo)
    rhodes[:, 1] *= 0.82 + 0.36 * pan_lfo

    # Warm analog low-pass filter sweep on Intro (0..6s) and Outro (25..30s)
    rhodes_muffled = fft_lowpass_stereo(rhodes, cutoff_hz=640.0, order=3.0)
    open_curve = np.ones(N_SAMPLES, dtype=np.float64)
    intro_mask = t_full < 6.0
    u_in = np.clip(t_full[intro_mask] / 6.0, 0.0, 1.0)
    open_curve[intro_mask] = 0.22 + 0.78 * (u_in ** 1.65)
    outro_mask = t_full > 24.5
    u_out = np.clip((t_full[outro_mask] - 24.5) / 5.5, 0.0, 1.0)
    open_curve[outro_mask] = 1.0 - 0.65 * (u_out ** 1.4)
    rhodes = rhodes_muffled * (1.0 - open_curve[:, None]) + rhodes * open_curve[:, None]

    # 4. Lyrical Chorus Counter-Melody (18.0 - 24.0s, resolving softly at 24.0s)
    melody: List[Tuple[float, float, int, float]] = [
        (18.000, 0.52, 82, 0.095),  # Bb5
        (18.562, 0.20, 84, 0.088),  # C6
        (18.750, 0.36, 82, 0.092),  # Bb5
        (19.125, 0.36, 79, 0.085),  # G5
        (19.500, 0.72, 77, 0.092),  # F5
        (20.250, 0.36, 79, 0.086),  # G5
        (20.625, 0.36, 74, 0.080),  # D5
        (21.000, 0.36, 75, 0.088),  # Eb5
        (21.375, 0.36, 77, 0.090),  # F5
        (21.750, 0.72, 79, 0.098),  # G5
        (22.500, 0.36, 80, 0.094),  # Ab5
        (22.875, 0.36, 79, 0.090),  # G5
        (23.250, 0.38, 77, 0.088),  # F5
        (23.625, 0.36, 75, 0.084),  # Eb5
        (24.000, 1.55, 79, 0.072),  # G5 tender resolution into Outro
    ]
    for mt, mdur, mm, mv in melody:
        ms = synth_lead_note(midi_to_hz(mm), mdur, mv)
        add_stereo(lead, ms * 0.56, ms * 0.48, int(mt * SR))

    # Stereo ping-pong dotted-8th echo on bells & lead
    bell_lead = bells + lead * 0.65
    d_l = int(round(BEAT_SEC * 0.75 * SR))  # dotted 8th
    d_r = int(round(BEAT_SEC * 0.50 * SR))  # 8th
    echo = np.zeros_like(bell_lead)
    tap_l = bell_lead[:, 0].copy()
    tap_r = bell_lead[:, 1].copy()
    fb = 0.42
    for tap in range(1, 5):
        g = fb ** tap
        off_l = tap * d_l
        off_r = tap * d_r + (d_l // 2)
        if off_l < N_SAMPLES:
            echo[off_l:, 0] += (tap_r if tap % 2 else tap_l)[: N_SAMPLES - off_l] * g
        if off_r < N_SAMPLES:
            echo[off_r:, 1] += (tap_l if tap % 2 else tap_r)[: N_SAMPLES - off_r] * g
    echo = fft_lowpass_stereo(echo, cutoff_hz=3400.0, order=2.0)

    # 5. Distant Harbor Ferry Foghorn (Intro & Outro, harmonically consonant)
    hl1, hr1 = synth_foghorn(dur=2.15, vel=0.14)
    add_stereo(horn, hl1 * 0.85, hr1 * 1.0, int(0.18 * SR))
    hl2, hr2 = synth_foghorn(dur=2.65, vel=0.15)
    add_stereo(horn, hl2 * 1.0, hr2 * 0.85, int(26.85 * SR))

    # 6. Lo-Fi Drums (Bars 3..8 = 6.0s .. 24.0s)
    # Pre-synthesize crisp warm one-shots
    tk = np.arange(int(0.32 * SR), dtype=np.float64) / SR
    kf = 45.0 + 96.0 * np.exp(-tk / 0.042)
    kp = 2.0 * math.pi * np.cumsum(kf) / SR
    kick_click = fft_bandpass_mono(rng.standard_normal(len(tk)), 220.0, 1200.0) * np.exp(-tk / 0.008) * 0.14
    kick_one = np.tanh((np.sin(kp) * np.exp(-tk / 0.18) + kick_click) * 1.35) * np.minimum(tk / 0.0025, 1.0)

    ts = np.arange(int(0.24 * SR), dtype=np.float64) / SR
    sn_body = np.sin(2.0 * math.pi * np.cumsum(148.0 + 62.0 * np.exp(-ts / 0.025)) / SR) * np.exp(-ts / 0.068)
    sn_noise = fft_bandpass_mono(rng.standard_normal(len(ts)), 950.0, 5200.0, order=2.0)
    sn_noise = sn_noise / max(np.std(sn_noise), 1e-6) * np.exp(-ts / 0.095) * 0.52
    sn_rim = np.sin(2.0 * math.pi * 820.0 * ts) * np.exp(-ts / 0.011) * 0.25
    snare_one = np.tanh((sn_body * 0.65 + sn_noise + sn_rim) * 1.15) * np.minimum(ts / 0.002, 1.0)

    th = np.arange(int(0.08 * SR), dtype=np.float64) / SR
    hh_raw = fft_bandpass_mono(rng.standard_normal(len(th)), 5200.0, 11800.0, order=2.0)
    hh_closed = hh_raw / max(np.std(hh_raw), 1e-6) * np.exp(-th / 0.022) * np.minimum(th / 0.0015, 1.0)

    tho = np.arange(int(0.24 * SR), dtype=np.float64) / SR
    hho_raw = fft_bandpass_mono(rng.standard_normal(len(tho)), 4800.0, 11500.0, order=2.0)
    hh_open = hho_raw / max(np.std(hho_raw), 1e-6) * np.exp(-tho / 0.088) * np.minimum(tho / 0.003, 1.0)

    kick_times: List[float] = []
    snare_times: List[float] = []

    for bar in range(2, 8):  # bars 2..7 -> 6.0s .. 24.0s
        bar_t = bar * BAR_SEC
        is_chorus = bar >= 6
        is_lift = bar >= 4

        # Kick pattern (in beats)
        k_beats = [(0.0, 1.0), (1.75, 0.56), (2.5, 0.88)]
        if is_lift:
            k_beats.append((3.75, 0.42))
        if is_chorus:
            k_beats.append((0.75, 0.34))

        for kb, kv in k_beats:
            swing = 0.014 if (kb * 4) % 2 == 1 else 0.0
            kt = bar_t + kb * BEAT_SEC + swing
            if kv >= 0.5:
                kick_times.append(kt)
            sig = kick_one * (0.44 if is_chorus else 0.39) * kv
            add_stereo(drums, sig, sig, int(kt * SR))

        # Snare on beats 2 & 4 (slightly laid back +6ms for lo-fi pocket)
        for sb, sv in ((1.0, 0.96), (3.0, 1.0)):
            st_sec = bar_t + sb * BEAT_SEC + 0.006
            snare_times.append(st_sec)
            sig = snare_one * (0.29 if is_chorus else 0.24) * sv
            add_stereo(drums, sig * 0.96, sig * 1.02, int(st_sec * SR))
            add_stereo(snare_bus, sig, sig, int(st_sec * SR))

        # Soft turnaround snare ghost fill entering Chorus (bar 5 beat 3.75)
        if bar == 5:
            for gf, gv in ((3.5, 0.42), (3.75, 0.58)):
                gt = bar_t + gf * BEAT_SEC
                sig = snare_one * 0.22 * gv
                add_stereo(drums, sig, sig, int(gt * SR))
                add_stereo(snare_bus, sig, sig, int(gt * SR))

        # Swung Hi-Hat groove
        n_steps = 16 if is_lift else 8
        step_beats = 4.0 / n_steps
        for s_idx in range(n_steps):
            ht = bar_t + s_idx * step_beats * BEAT_SEC
            if s_idx % 2 == 1:
                ht += 0.020 if n_steps == 8 else 0.014
            if s_idx == n_steps - 1 and bar in (3, 5, 7):
                hv = 0.056 if is_chorus else 0.044
                add_stereo(drums, hh_open * hv * 0.78, hh_open * hv * 1.15, int(ht * SR))
            else:
                if n_steps == 16:
                    hv = 0.056 if s_idx % 4 == 0 else (0.036 if s_idx % 2 == 0 else 0.020)
                else:
                    hv = 0.052 if s_idx % 2 == 0 else 0.030
                hv *= (1.14 if is_chorus else 1.0) * rng.uniform(0.84, 1.14)
                pan_r = 0.58 + 0.08 * math.sin(s_idx)
                add_stereo(drums, hh_closed * hv * (1.0 - pan_r), hh_closed * hv * pan_r, int(ht * SR))

    # 7. Lush Dark-Hall Stereo FFT Reverb
    ir_len = int(2.05 * SR)
    t_ir = np.arange(ir_len, dtype=np.float64) / SR
    pre = int(0.022 * SR)
    ir_env = np.exp(-np.maximum(t_ir - 0.022, 0.0) / 0.54)
    ir_env[:pre] = 0.0
    ir_env[pre : pre + 300] *= np.linspace(0.0, 1.0, 300)
    ir = np.column_stack([
        rng.standard_normal(ir_len) * ir_env,
        rng.standard_normal(ir_len) * ir_env,
    ])
    ir = fft_lowpass_stereo(ir, cutoff_hz=2600.0, order=2.0)
    ir /= max(np.sqrt(np.mean(ir * ir)) * 18.0, 1e-6)

    wet_send = (
        rhodes * 0.34
        + pad * 0.42
        + bells * 0.55
        + lead * 0.52
        + echo * 0.45
        + horn * 0.72
        + snare_bus * 0.22
    )
    reverb = fft_convolve_stereo(wet_send, ir)

    # 8. Master Mix, Tape Warmth, DC Removal, Peak Normalize, Fade In/Out
    mix = (
        ambient
        + rhodes * 0.98
        + pad * 0.86
        + bass * 0.96
        + bells * 0.94
        + lead * 0.96
        + echo * 0.56
        + horn * 0.84
        + drums * 0.96
        + reverb * 0.58
    )
    mix -= np.mean(mix, axis=0, keepdims=True)
    mix = fft_lowpass_stereo(mix, cutoff_hz=14200.0, order=2.0)

    # Gentle warm soft-knee tape saturation
    drive = 1.28
    mix = np.tanh(mix * drive) / math.tanh(drive)

    peak = float(np.max(np.abs(mix)))
    if peak > 1e-6:
        mix *= 0.89 / peak

    # Clean fade-in (0.25s) and lingering fade-out (1.35s)
    fi = int(0.25 * SR)
    fo = int(1.35 * SR)
    mix[:fi] *= np.linspace(0.0, 1.0, fi)[:, None] ** 1.5
    mix[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None] ** 1.7

    return mix, kick_times, snare_times


def write_wav(path: Path, stereo: np.ndarray) -> None:
    pcm = np.round(np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Per-Frame Audio Feature Extraction
# ---------------------------------------------------------------------------
def analyze_audio(
    stereo: np.ndarray,
    kick_times: Sequence[float],
    snare_times: Sequence[float],
) -> Dict[str, np.ndarray]:
    mono = (0.5 * (stereo[:, 0] + stereo[:, 1])).astype(np.float32)
    win = 2048
    half = win // 2
    padded = np.pad(mono, (half, half), mode="constant")
    hann = np.hanning(win).astype(np.float32)
    freqs = np.fft.rfftfreq(win, 1.0 / SR)

    n_bands = 32  # Mirrored left/right into 64 symmetric radial equalizer bars
    edges = np.geomspace(48.0, 10800.0, n_bands + 1)
    band_slices: List[Tuple[int, int, float]] = []
    for i in range(n_bands):
        i0 = int(np.searchsorted(freqs, edges[i]))
        i1 = max(i0 + 1, int(np.searchsorted(freqs, edges[i + 1])))
        fc = 0.5 * (edges[i] + edges[i + 1])
        tilt = (fc / 320.0) ** 0.30
        band_slices.append((i0, min(i1, len(freqs)), float(tilt)))

    raw_spec = np.zeros((N_FRAMES, n_bands), dtype=np.float32)
    bass = np.zeros(N_FRAMES, dtype=np.float32)
    mid = np.zeros(N_FRAMES, dtype=np.float32)
    high = np.zeros(N_FRAMES, dtype=np.float32)
    rms = np.zeros(N_FRAMES, dtype=np.float32)
    wave_ring = np.zeros((N_FRAMES, 128), dtype=np.float32)

    b_mask = (freqs >= 38.0) & (freqs <= 145.0)
    m_mask = (freqs >= 180.0) & (freqs <= 1400.0)
    h_mask = (freqs >= 2100.0) & (freqs <= 10500.0)
    seam_win = np.hanning(128).astype(np.float32)

    for f in range(N_FRAMES):
        center = int((f + 0.5) * SR / FPS)
        seg = padded[center : center + win]
        rms[f] = float(np.sqrt(np.mean(seg * seg)))
        mag = np.abs(np.fft.rfft(seg * hann)).astype(np.float32) / (win * 0.16)

        bass[f] = float(np.sqrt(np.mean(mag[b_mask] ** 2)))
        mid[f] = float(np.sqrt(np.mean(mag[m_mask] ** 2)))
        high[f] = float(np.sqrt(np.mean(mag[h_mask] ** 2)))

        for bi, (i0, i1, tilt) in enumerate(band_slices):
            v = float(np.mean(mag[i0:i1])) * tilt
            raw_spec[f, bi] = math.log1p(v * 3.8)

        # Seamless circular 128-point waveform trace
        w_seg = seg[half - 512 : half + 512 : 8]
        wave_ring[f] = np.clip(w_seg * 1.45, -1.0, 1.0) * (0.28 + 0.72 * seam_win)

    # Normalize & apply smooth analyzer ballistics (fast attack, silky release)
    p98 = float(np.percentile(raw_spec, 98.5))
    raw_spec = np.clip(raw_spec / max(p98, 1e-4), 0.0, 1.0)
    spec = np.zeros_like(raw_spec)
    peaks = np.zeros_like(raw_spec)
    cur = np.zeros(n_bands, dtype=np.float32)
    pk = np.zeros(n_bands, dtype=np.float32)
    for f in range(N_FRAMES):
        target = raw_spec[f]
        alpha = np.where(target > cur, 0.58, 0.21).astype(np.float32)
        cur = cur + alpha * (target - cur)
        # Subtle spatial neighbor blend for fluid curve
        sm = cur.copy()
        sm[1:-1] = 0.20 * cur[:-2] + 0.60 * cur[1:-1] + 0.20 * cur[2:]
        spec[f] = sm
        pk = np.maximum(pk - 0.014, sm)
        peaks[f] = pk

    def norm_smooth(arr: np.ndarray, atk: float, rel: float) -> np.ndarray:
        hi_ref = float(np.percentile(arr, 98.0))
        a = np.clip(arr / max(hi_ref, 1e-5), 0.0, 1.0)
        out = np.zeros_like(a)
        v = 0.0
        for i in range(len(a)):
            k = atk if a[i] > v else rel
            v += k * (float(a[i]) - v)
            out[i] = v
        return out

    bass_s = norm_smooth(bass, 0.65, 0.22)
    mid_s = norm_smooth(mid, 0.45, 0.16)
    high_s = norm_smooth(high, 0.55, 0.20)
    rms_s = norm_smooth(rms, 0.42, 0.15)

    # Exact beat-locked pulse envelopes for shockwaves, neon glow, and micro-chroma
    ts = np.arange(N_FRAMES, dtype=np.float32) / FPS
    kick_pulse = np.zeros(N_FRAMES, dtype=np.float32)
    for kt in kick_times:
        dt = ts - float(kt)
        m = (dt >= 0.0) & (dt < 0.65)
        kick_pulse[m] = np.maximum(kick_pulse[m], np.exp(-dt[m] / 0.145))

    snare_pulse = np.zeros(N_FRAMES, dtype=np.float32)
    for st in snare_times:
        dt = ts - float(st)
        m = (dt >= 0.0) & (dt < 0.50)
        snare_pulse[m] = np.maximum(snare_pulse[m], np.exp(-dt[m] / 0.12))

    # 5-bar mini HUD level meter
    mini_bars = np.zeros((N_FRAMES, 5), dtype=np.float32)
    groups = [(0, 5), (5, 11), (11, 18), (18, 25), (25, 32)]
    for gi, (g0, g1) in enumerate(groups):
        mini_bars[:, gi] = np.mean(spec[:, g0:g1], axis=1)

    return {
        "spec": spec,
        "peaks": peaks,
        "bass": bass_s,
        "mid": mid_s,
        "high": high_s,
        "rms": rms_s,
        "kick_pulse": kick_pulse,
        "snare_pulse": snare_pulse,
        "wave_ring": wave_ring,
        "mini_bars": mini_bars,
    }


# ---------------------------------------------------------------------------
# Pre-rendered Scene Layers (Sky, Clouds, Moon, Skyline, Bridge, Ferry, Water)
# ---------------------------------------------------------------------------
def build_sky_base() -> np.ndarray:
    """Rich nocturnal indigo-to-violet-amber harbor sky backdrop (Y_HORIZON, W, 3)."""
    y = np.linspace(0.0, 1.0, Y_HORIZON, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]

    # Multi-stop vertical gradient (RGB in [0,1])
    stops = [
        (0.00, np.array([0.018, 0.030, 0.075], dtype=np.float32)),
        (0.32, np.array([0.036, 0.072, 0.165], dtype=np.float32)),
        (0.64, np.array([0.068, 0.128, 0.250], dtype=np.float32)),
        (0.86, np.array([0.145, 0.135, 0.275], dtype=np.float32)),
        (1.00, np.array([0.235, 0.160, 0.295], dtype=np.float32)),
    ]
    grad = np.zeros((Y_HORIZON, 3), dtype=np.float32)
    yv = y[:, 0]
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        m = (yv >= p0) & (yv <= p1)
        u = ((yv[m] - p0) / max(p1 - p0, 1e-6))[:, None]
        u = u * u * (3.0 - 2.0 * u)
        grad[m] = c0 * (1.0 - u) + c1 * u

    sky = np.repeat(grad[:, None, :], W, axis=1)

    # Atmospheric horizon city light-pollution domes (warm left, cyan/coral right)
    glow_left = np.exp(-((x - 0.17) / 0.24) ** 2 - ((y - 0.96) / 0.25) ** 2)
    glow_right = np.exp(-((x - 0.84) / 0.23) ** 2 - ((y - 0.95) / 0.26) ** 2)
    glow_center = np.exp(-((x - 0.50) / 0.26) ** 2 - ((y - 0.44) / 0.34) ** 2)

    sky += glow_left[:, :, None] * np.array([0.17, 0.085, 0.065], dtype=np.float32)
    sky += glow_right[:, :, None] * np.array([0.15, 0.065, 0.145], dtype=np.float32)
    sky += glow_center[:, :, None] * np.array([0.025, 0.075, 0.135], dtype=np.float32)

    # Distant hazy coastal headland hills hugging the central horizon
    hx = np.linspace(0.0, 1.0, W, dtype=np.float32)
    ridge = (
        Y_HORIZON
        - 16.0
        - 18.0 * np.exp(-((hx - 0.36) / 0.11) ** 2)
        - 12.0 * np.exp(-((hx - 0.51) / 0.13) ** 2)
        - 22.0 * np.exp(-((hx - 0.67) / 0.10) ** 2)
        - 5.0 * np.sin(hx * 29.0) * np.exp(-((hx - 0.50) / 0.25) ** 2)
    )
    yy = np.arange(Y_HORIZON, dtype=np.float32)[:, None]
    hill_mask = np.clip((yy - ridge[None, :]) * 0.45, 0.0, 1.0)[:, :, None]
    hill_col = np.array([0.038, 0.056, 0.112], dtype=np.float32).reshape(1, 1, 3)
    sky = sky * (1.0 - hill_mask * 0.72) + hill_col * (hill_mask * 0.72)

    return np.ascontiguousarray(sky)


def build_periodic_cloud_strip(seed: int, h: int, w: int, scale_x: float, scale_y: float) -> np.ndarray:
    """Seamlessly horizontally periodic smooth cloud layer via 2D FFT, tiled to (h, w*2, 1)."""
    rng = np.random.default_rng(seed)
    nh, nw = 96, 256
    noise = rng.standard_normal((nh, nw))
    fy = np.fft.fftfreq(nh)[:, None] * scale_y
    fx = np.fft.rfftfreq(nw)[None, :] * scale_x
    r2 = fx * fx + fy * fy
    filt = 1.0 / ((r2 + 0.0018) ** 1.38)
    filt[0, 0] = 0.0
    field = np.fft.irfft2(np.fft.rfft2(noise) * filt, s=(nh, nw))
    field = (field - field.min()) / max(field.max() - field.min(), 1e-6)
    field = np.clip((field - 0.42) / 0.52, 0.0, 1.0) ** 1.45

    pil = Image.fromarray((field * 255.0).astype(np.uint8)).resize((w, h), RESAMPLE_BICUBIC)
    arr = np.asarray(pil, dtype=np.float32) * (1.0 / 255.0)
    # Soft vertical fade at zenith & near horizon
    vy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    env = np.clip(vy / 0.18, 0.0, 1.0) * np.clip((1.0 - vy) / 0.22, 0.0, 1.0)
    arr *= env
    tiled = np.concatenate([arr, arr], axis=1)
    return np.ascontiguousarray(tiled[:, :, None])


def build_moon_assets() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build luminous textured pale moonstone disc + broad atmospheric night halo."""
    sz = 128
    c = np.linspace(-1.0, 1.0, sz, dtype=np.float32)
    yy, xx = np.meshgrid(c, c, indexing="ij")
    r = np.sqrt(xx * xx + yy * yy)

    # Anti-aliased moon disc (radius ~0.72 -> ~46 px)
    rad = 0.72
    alpha = np.clip((rad - r) / 0.045, 0.0, 1.0)
    alpha = alpha * alpha * (3.0 - 2.0 * alpha)

    # Soft lunar maria pattern
    maria = (
        0.5
        + 0.22 * np.sin(xx * 5.2 + 0.6) * np.cos(yy * 4.4 - 0.3)
        + 0.16 * np.sin((xx - yy) * 7.8 + 1.2)
        + 0.12 * np.cos((xx + yy * 1.4) * 9.5)
    )
    maria = np.clip(maria, 0.0, 1.0)
    limb = np.clip(1.0 - (r / rad) ** 2, 0.0, 1.0) ** 0.18
    shade = (0.86 + 0.14 * maria) * (0.88 + 0.12 * limb)
    moon_rgb = np.stack([
        shade * 1.00,
        shade * 0.96,
        shade * 0.89,
    ], axis=-1).astype(np.float32)

    a3 = alpha[:, :, None]
    pm = np.ascontiguousarray(moon_rgb * a3)

    # Broad multi-tint atmospheric moon halo (additive)
    halo_cyan = make_radial_glow(360, (0.16, 0.34, 0.56), power=2.6, core_boost=0.0)
    halo_warm = make_radial_glow(360, (0.52, 0.45, 0.36), power=5.2, core_boost=0.18)
    halo = np.ascontiguousarray(halo_cyan + halo_warm)
    return pm, np.ascontiguousarray(a3), halo


def build_skyline_layers(fonts: FontManager) -> Dict[str, object]:
    """Pre-render suspension bridge, layered skyline, neon signs, harbor pier & blooms."""
    rng = np.random.default_rng(9472026)

    sky_img = Image.new("RGBA", (W, Y_HORIZON), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sky_img, "RGBA")

    warm_glow_img = Image.new("RGB", (W, Y_HORIZON), (0, 0, 0))
    wg = ImageDraw.Draw(warm_glow_img)

    neon_glow_img = Image.new("RGB", (W, Y_HORIZON), (0, 0, 0))
    ng = ImageDraw.Draw(neon_glow_img)

    beacons: List[Tuple[float, float, Tuple[float, float, float], float, float, int]] = []
    twinkle_groups: List[List[Tuple[int, int, int, int, Tuple[float, float, float]]]] = [[] for _ in range(6)]

    # --- 1. Far misty background high-rises across bay wings ---
    far_color = (15, 24, 48, 220)
    far_specs = [
        (10, 260, 52), (56, 232, 48), (112, 248, 60), (195, 218, 56),
        (292, 268, 54), (355, 304, 48), (402, 342, 42),
        (838, 346, 44), (885, 305, 52), (940, 264, 58), (1002, 230, 52),
        (1086, 224, 58), (1152, 250, 56), (1214, 242, 62),
    ]
    for bx, by, bw in far_specs:
        draw.rectangle([bx, by, bx + bw, Y_HORIZON], fill=far_color)
        # Faint distant window pinpoints
        for wy in range(by + 10, Y_HORIZON - 24, 11):
            for wx in range(bx + 6, bx + bw - 6, 9):
                if rng.random() < 0.22:
                    c = (120, 145, 190, 95) if rng.random() < 0.6 else (195, 155, 110, 90)
                    draw.rectangle([wx, wy, wx + 2, wy + 2], fill=c)

    # --- 2. Central Harbor Suspension Bridge (x = 412 .. 868) ---
    bx0, bx1 = 412, 868
    p1x, p2x = 496, 784
    pylon_top = 286
    deck_y = 398
    bridge_col = (18, 29, 54, 245)
    cable_col = (56, 86, 132, 185)

    # Parabolic catenary helper
    def cat_y_mid(xv: float) -> float:
        mid_x = 0.5 * (p1x + p2x)
        span = 0.5 * (p2x - p1x)
        u = (xv - mid_x) / span
        return deck_y - 12.0 - (deck_y - 12.0 - (pylon_top + 10.0)) * (u * u)

    def cat_y_left(xv: float) -> float:
        u = clamp((xv - bx0) / (p1x - bx0), 0.0, 1.0)
        return deck_y - (deck_y - (pylon_top + 10.0)) * (u ** 1.75)

    def cat_y_right(xv: float) -> float:
        u = clamp((bx1 - xv) / (bx1 - p2x), 0.0, 1.0)
        return deck_y - (deck_y - (pylon_top + 10.0)) * (u ** 1.75)

    # Vertical suspender cables
    for sx in range(bx0 + 14, bx1 - 10, 14):
        if abs(sx - p1x) < 10 or abs(sx - p2x) < 10:
            continue
        if sx < p1x:
            cy = cat_y_left(sx)
        elif sx > p2x:
            cy = cat_y_right(sx)
        else:
            cy = cat_y_mid(sx)
        draw.line([(sx, cy), (sx, deck_y)], fill=(42, 64, 102, 110), width=1)

    # Main catenary cables + golden pearl string lights
    pts_left = [(float(x), cat_y_left(x)) for x in range(bx0, p1x + 1, 4)]
    pts_mid = [(float(x), cat_y_mid(x)) for x in range(p1x, p2x + 1, 4)]
    pts_right = [(float(x), cat_y_right(x)) for x in range(p2x, bx1 + 1, 4)]
    for pts in (pts_left, pts_mid, pts_right):
        draw.line(pts, fill=cable_col, width=2)
        for idx, (lx, ly) in enumerate(pts):
            if idx % 3 == 0:
                draw.ellipse([lx - 1.5, ly - 1.5, lx + 1.5, ly + 1.5], fill=(255, 224, 152, 230))
                wg.ellipse([lx - 2, ly - 2, lx + 2, ly + 2], fill=(255, 192, 102))

    # Bridge horizontal deck & underside truss glow
    draw.rectangle([bx0, deck_y, bx1, deck_y + 6], fill=bridge_col)
    draw.line([(bx0, deck_y + 1), (bx1, deck_y + 1)], fill=(120, 185, 225, 90), width=1)
    for lx in range(bx0 + 12, bx1 - 8, 18):
        draw.ellipse([lx - 1.2, deck_y - 2.2, lx + 1.2, deck_y + 0.2], fill=(255, 214, 140, 215))
        wg.ellipse([lx - 2, deck_y - 2, lx + 2, deck_y + 2], fill=(210, 145, 72))

    # Bridge piers reaching into water
    for px in (p1x, p2x):
        # Twin legs of sculpted H-pylon
        draw.rectangle([px - 9, pylon_top, px - 4, Y_HORIZON], fill=(16, 25, 46, 255))
        draw.rectangle([px + 4, pylon_top, px + 9, Y_HORIZON], fill=(16, 25, 46, 255))
        # Subtle cyan architectural edge lighting on pylons
        draw.line([(px - 9, pylon_top + 6), (px - 9, deck_y)], fill=(86, 198, 235, 115), width=1)
        draw.line([(px + 9, pylon_top + 6), (px + 9, deck_y)], fill=(86, 198, 235, 115), width=1)
        ng.line([(px - 9, pylon_top + 8), (px - 9, deck_y)], fill=(36, 120, 165), width=2)
        ng.line([(px + 9, pylon_top + 8), (px + 9, deck_y)], fill=(36, 120, 165), width=2)
        # Cross beams
        for cy in (pylon_top + 12, pylon_top + 48, pylon_top + 86, deck_y + 16):
            draw.rectangle([px - 10, cy, px + 10, cy + 5], fill=(20, 32, 58, 255))
        beacons.append((float(px), float(pylon_top - 2), (1.0, 0.26, 0.34), 3.0, 0.0 if px == p1x else 0.7, 26))

    # --- 3. Iconic Right-Bay Coastal Broadcast Tower (x = 1044) ---
    tx = 1044
    draw.polygon([(tx - 16, Y_HORIZON), (tx - 6, 224), (tx + 6, 224), (tx + 16, Y_HORIZON)], fill=(14, 21, 42, 255))
    draw.line([(tx - 12, Y_HORIZON), (tx - 4, 224)], fill=(72, 215, 245, 120), width=1)
    draw.line([(tx + 12, Y_HORIZON), (tx + 4, 224)], fill=(255, 115, 168, 120), width=1)
    # Lower & upper glowing observation pods
    for oy, rx, ry, col_core, col_glow in (
        (292, 18, 10, (92, 238, 255, 235), (45, 200, 255)),
        (220, 24, 13, (255, 128, 178, 240), (255, 78, 145)),
        (194, 12, 7, (255, 220, 140, 230), (255, 180, 90)),
    ):
        draw.ellipse([tx - rx, oy - ry, tx + rx, oy + ry], fill=(16, 24, 48, 255), outline=col_core, width=2)
        draw.line([(tx - rx + 4, oy), (tx + rx - 4, oy)], fill=col_core, width=2)
        ng.ellipse([tx - rx - 2, oy - ry - 1, tx + rx + 2, oy + ry + 1], outline=col_glow, width=3)
    # Tall slender spire
    draw.line([(tx, 188), (tx, 118)], fill=(150, 195, 235, 210), width=2)
    draw.line([(tx, 118), (tx, 188)], fill=(200, 235, 255, 110), width=1)
    beacons.append((float(tx), 117.0, (1.0, 0.24, 0.36), 2.4, 0.3, 38))

    # --- 4. Helper for Detailed Mid/Near Skyscrapers ---
    def draw_tower(
        x: int,
        top_y: int,
        w: int,
        style: str = "flat",
        body_col: Tuple[int, int, int] = (10, 16, 33),
        accent: Optional[Tuple[int, int, int]] = None,
        warm_bias: float = 0.68,
        win_density: float = 0.42,
        spire_h: int = 0,
    ) -> None:
        x1 = x + w
        # Subtle rooftop form
        if style == "slope_r":
            draw.polygon([(x, top_y + 18), (x1, top_y), (x1, Y_HORIZON), (x, Y_HORIZON)], fill=body_col + (255,))
            if accent:
                draw.line([(x, top_y + 18), (x1, top_y)], fill=accent + (235,), width=2)
                ng.line([(x, top_y + 18), (x1, top_y)], fill=accent, width=3)
            win_top = top_y + 24
        elif style == "slope_l":
            draw.polygon([(x, top_y), (x1, top_y + 18), (x1, Y_HORIZON), (x, Y_HORIZON)], fill=body_col + (255,))
            if accent:
                draw.line([(x, top_y), (x1, top_y + 18)], fill=accent + (235,), width=2)
                ng.line([(x, top_y), (x1, top_y + 18)], fill=accent, width=3)
            win_top = top_y + 24
        elif style == "step":
            inset = max(7, w // 5)
            draw.rectangle([x + inset, top_y, x1 - inset, top_y + 24], fill=body_col + (255,))
            draw.rectangle([x, top_y + 24, x1, Y_HORIZON], fill=body_col + (255,))
            if accent:
                draw.line([(x + inset, top_y + 1), (x1 - inset, top_y + 1)], fill=accent + (235,), width=2)
                draw.line([(x, top_y + 24), (x1, top_y + 24)], fill=accent + (180,), width=1)
                ng.line([(x + inset, top_y + 1), (x1 - inset, top_y + 1)], fill=accent, width=3)
            win_top = top_y + 30
        else:
            draw.rectangle([x, top_y, x1, Y_HORIZON], fill=body_col + (255,))
            if accent:
                draw.line([(x + 1, top_y + 2), (x1 - 1, top_y + 2)], fill=accent + (230,), width=2)
                ng.line([(x + 1, top_y + 2), (x1 - 1, top_y + 2)], fill=accent, width=3)
            win_top = top_y + 12

        # Subtle vertical facade highlight edge catching moonlight
        rim_x = x1 if x < W // 2 else x
        draw.line([(rim_x, win_top - 4), (rim_x, Y_HORIZON - 8)], fill=(64, 108, 162, 58), width=1)

        # Spire & aviation beacon
        if spire_h > 0:
            sx = x + w // 2
            draw.line([(sx, top_y), (sx, top_y - spire_h)], fill=(115, 148, 195, 190), width=1)
            if spire_h >= 24:
                beacons.append((
                    float(sx),
                    float(top_y - spire_h),
                    (1.0, 0.25, 0.34),
                    float(rng.uniform(2.2, 3.6)),
                    float(rng.uniform(0.0, 3.0)),
                    28,
                ))

        # Lit window grid (varied strips & individual warm/cool rooms)
        row_step = int(rng.choice([9, 10, 11]))
        col_step = int(rng.choice([8, 9, 10]))
        ww = max(3, col_step - 4)
        wh = max(3, row_step - 5)
        for wy in range(win_top, Y_HORIZON - 18, row_step):
            floor_lit = rng.random() < (win_density * 1.15)
            if not floor_lit:
                continue
            is_band = rng.random() < 0.16
            if is_band:
                col_c = (255, 206, 128) if rng.random() < warm_bias else (126, 224, 248)
                al = int(rng.uniform(115, 190))
                draw.rectangle([x + 5, wy, x1 - 5, wy + wh - 1], fill=col_c + (al,))
                target_g = wg if col_c[0] > 200 else ng
                target_g.rectangle([x + 5, wy, x1 - 5, wy + wh], fill=rgb_u8(col_c[0] * 0.55, col_c[1] * 0.55, col_c[2] * 0.55))
                continue
            for wx in range(x + 5, x1 - ww - 4, col_step):
                if rng.random() < win_density:
                    r_pick = rng.random()
                    if r_pick < warm_bias * 0.68:
                        wc = (255, 208, 126)  # warm tungsten
                        is_warm = True
                    elif r_pick < warm_bias:
                        wc = (255, 232, 182)  # cream ivory
                        is_warm = True
                    elif r_pick < 0.90:
                        wc = (118, 228, 250)  # cool cyan office
                        is_warm = False
                    else:
                        wc = (255, 132, 174)  # soft rose interior
                        is_warm = False
                    al = int(rng.uniform(110, 235))
                    draw.rectangle([wx, wy, wx + ww, wy + wh], fill=wc + (al,))
                    if al > 185:
                        g_img = wg if is_warm else ng
                        g_img.rectangle([wx, wy, wx + ww, wy + wh], fill=rgb_u8(wc[0] * 0.6, wc[1] * 0.6, wc[2] * 0.6))
                    elif rng.random() < 0.08:
                        grp = int(rng.integers(0, 6))
                        twinkle_groups[grp].append((wx, wy, ww, wh, (wc[0] / 255.0, wc[1] / 255.0, wc[2] / 255.0)))

    # Left harbor financial district (cascading smoothly toward center bay)
    draw_tower(0, 210, 56, "flat", (9, 15, 31), (72, 225, 255), 0.72, 0.44, spire_h=18)
    draw_tower(48, 172, 62, "step", (11, 18, 36), (255, 188, 96), 0.78, 0.48, spire_h=34)
    draw_tower(104, 242, 48, "flat", (8, 14, 29), None, 0.70, 0.40, spire_h=12)
    draw_tower(144, 152, 66, "slope_r", (12, 20, 40), (76, 232, 255), 0.56, 0.46, spire_h=40)
    draw_tower(204, 214, 52, "flat", (9, 16, 32), (255, 112, 162), 0.74, 0.45, spire_h=16)
    draw_tower(248, 186, 58, "step", (11, 19, 38), (255, 196, 108), 0.76, 0.44, spire_h=28)
    draw_tower(300, 272, 54, "flat", (10, 17, 34), None, 0.80, 0.42)
    draw_tower(348, 318, 48, "slope_r", (11, 18, 36), (92, 240, 206), 0.72, 0.38)
    draw_tower(390, 356, 40, "flat", (10, 17, 34), None, 0.78, 0.36)

    # Right harbor neon & arts district (cascading inward from right)
    draw_tower(852, 352, 42, "flat", (10, 17, 34), None, 0.72, 0.36)
    draw_tower(888, 304, 52, "slope_l", (11, 19, 38), (255, 110, 158), 0.62, 0.42)
    draw_tower(934, 248, 56, "step", (10, 17, 35), (72, 230, 255), 0.58, 0.46, spire_h=24)
    draw_tower(982, 278, 46, "flat", (9, 15, 31), None, 0.72, 0.44)
    draw_tower(1072, 176, 66, "slope_l", (12, 20, 40), (76, 232, 255), 0.54, 0.46, spire_h=34)
    draw_tower(1132, 220, 54, "step", (10, 17, 34), (255, 108, 160), 0.66, 0.48, spire_h=26)
    draw_tower(1178, 162, 62, "flat", (11, 19, 37), (255, 194, 106), 0.74, 0.46, spire_h=30)
    draw_tower(1232, 232, 52, "flat", (9, 15, 30), (94, 242, 204), 0.68, 0.42)

    # --- 5. Cozy Waterfront Ferry Terminal Pavilion (left pier x=278..410) ---
    px0, px1, py_top = 282, 406, 392
    draw.polygon([(px0 - 6, py_top + 6), (px0 + 18, py_top - 4), (px1 - 18, py_top - 4), (px1 + 6, py_top + 6)], fill=(16, 26, 48, 255))
    draw.line([(px0 - 6, py_top + 6), (px1 + 6, py_top + 6)], fill=(255, 208, 126, 220), width=2)
    wg.line([(px0 - 4, py_top + 6), (px1 + 4, py_top + 6)], fill=(255, 178, 86), width=3)
    draw.rectangle([px0, py_top + 6, px1, Y_HORIZON], fill=(11, 18, 36, 255))
    for ax in range(px0 + 10, px1 - 16, 18):
        draw.rectangle([ax, py_top + 14, ax + 11, py_top + 30], fill=(255, 208, 124, 210))
        wg.rectangle([ax, py_top + 14, ax + 11, py_top + 30], fill=(240, 164, 72))
    # Horizontal terminal neon sign using verified CJK font
    term_txt = "夜航码头"
    term_font = fonts.get(term_txt, 13, bold=True)
    tw = measure_tracked(term_font, term_txt, 3.0)
    tx_sign = 0.5 * (px0 + px1) - 0.5 * tw
    draw.rectangle([tx_sign - 6, py_top - 22, tx_sign + tw + 6, py_top - 5], fill=(8, 16, 34, 225), outline=(92, 238, 255, 210), width=1)
    draw_tracked(draw, tx_sign, py_top - 21, term_txt, term_font, (175, 248, 255, 250), tracking=3.0)
    ng.rectangle([tx_sign - 6, py_top - 22, tx_sign + tw + 6, py_top - 5], fill=(32, 160, 205))

    # --- 6. Vertical East-Asian Harbor Neon Signs (Verified CJK Font) ---
    def draw_neon_sign(sx: int, sy: int, text: str, col: Tuple[int, int, int], fsize: int = 13) -> None:
        fnt = fonts.get(text, fsize, bold=True)
        pad_x, pad_y = 4, 4
        step_y = fsize + 2
        bw = fsize + pad_x * 2
        bh = len(text) * step_y + pad_y * 2 - 1
        draw.rectangle([sx, sy, sx + bw, sy + bh], fill=(8, 12, 26, 228), outline=col + (225,), width=1)
        core = rgb_u8(col[0] * 0.55 + 115, col[1] * 0.55 + 115, col[2] * 0.55 + 115)
        for ci, ch in enumerate(text):
            cw = char_advance(fnt, ch)
            cx = sx + (bw - cw) * 0.5
            cy = sy + pad_y + ci * step_y - 1
            draw.text((cx, cy), ch, font=fnt, fill=core + (255,))
        ng.rectangle([sx - 1, sy - 1, sx + bw + 1, sy + bh + 1], fill=rgb_u8(col[0] * 0.85, col[1] * 0.85, col[2] * 0.85))

    neon_signs = [
        (36, 276, "港湾", (72, 232, 255), 13),
        (114, 286, "深夜", (255, 108, 162), 12),
        (194, 246, "电台", (255, 198, 92), 13),
        (256, 294, "咖啡", (94, 242, 204), 12),
        (896, 336, "晚风", (94, 242, 204), 12),
        (944, 282, "霓虹", (255, 102, 160), 13),
        (1008, 314, "渡轮", (72, 232, 255), 12),
        (1118, 250, "星海", (255, 196, 98), 13),
        (1168, 284, "夜航", (72, 232, 255), 13),
        (1228, 272, "灯塔", (255, 114, 168), 12),
    ]
    for sx, sy, stxt, scol, fsz in neon_signs:
        draw_neon_sign(sx, sy, stxt, scol, fsz)

    # --- 7. Waterfront Seawall & Warm Sodium Promenade Lamps ---
    draw.rectangle([0, Y_HORIZON - 8, 434, Y_HORIZON], fill=(7, 11, 22, 255))
    draw.rectangle([846, Y_HORIZON - 8, W, Y_HORIZON], fill=(7, 11, 22, 255))
    draw.rectangle([434, Y_HORIZON - 4, 846, Y_HORIZON], fill=(9, 14, 28, 230))
    # Subtle railing bar along left & right piers
    draw.line([(0, Y_HORIZON - 12), (432, Y_HORIZON - 12)], fill=(36, 54, 86, 160), width=1)
    draw.line([(848, Y_HORIZON - 12), (W, Y_HORIZON - 12)], fill=(36, 54, 86, 160), width=1)

    lamp_xs = list(range(22, 428, 38)) + list(range(862, W - 16, 38))
    for lx in lamp_xs:
        draw.line([(lx, Y_HORIZON - 8), (lx, Y_HORIZON - 19)], fill=(30, 44, 72, 220), width=1)
        draw.ellipse([lx - 2.2, Y_HORIZON - 22, lx + 2.2, Y_HORIZON - 17.5], fill=(255, 230, 168, 250))
        wg.ellipse([lx - 4, Y_HORIZON - 24, lx + 4, Y_HORIZON - 15], fill=(255, 186, 84))

    # Harbor breakwater pulse beacon on right headland tip (x=848)
    beacons.append((848.0, float(Y_HORIZON - 16), (0.38, 0.96, 0.78), 3.0, 1.5, 34))
    beacons.append((432.0, float(Y_HORIZON - 16), (1.0, 0.72, 0.34), 3.0, 0.0, 34))

    # Multi-scale Gaussian bloom (tight crisp halo + wide misty halation)
    def multi_bloom(src_rgb: Image.Image, r_small: float, r_wide: float) -> np.ndarray:
        s1 = src_rgb.resize((W // 2, Y_HORIZON // 2), RESAMPLE_BILINEAR).filter(ImageFilter.GaussianBlur(r_small))
        s2 = src_rgb.resize((W // 4, Y_HORIZON // 4), RESAMPLE_BILINEAR).filter(ImageFilter.GaussianBlur(r_wide))
        a1 = img_rgb_to_f32(s1.resize((W, Y_HORIZON), RESAMPLE_BILINEAR))
        a2 = img_rgb_to_f32(s2.resize((W, Y_HORIZON), RESAMPLE_BILINEAR))
        return np.ascontiguousarray(a1 * 0.48 + a2 * 0.56)

    y_crop = 104  # Everything above y=104 is transparent
    pm, al = img_rgba_to_pm(sky_img)
    bloom_warm = multi_bloom(warm_glow_img, 4.5, 9.0)
    bloom_neon = multi_bloom(neon_glow_img, 5.0, 10.5)

    return {
        "y_crop": y_crop,
        "pm": np.ascontiguousarray(pm[y_crop:]),
        "alpha": np.ascontiguousarray(al[y_crop:]),
        "bloom_warm": np.ascontiguousarray(bloom_warm[y_crop:]),
        "bloom_neon": np.ascontiguousarray(bloom_neon[y_crop:]),
        "beacons": beacons,
        "twinkle_groups": twinkle_groups,
        "bridge_deck_y": deck_y,
        "bridge_span": (bx0 + 6, bx1 - 6),
    }


def build_ferry_assets(fonts: FontManager) -> Dict[str, object]:
    """Build 2x supersampled classic coastal night ferry sprite + glow + reflection."""
    sw, sh = 320, 112
    ss = 2
    cw, ch = sw * ss, sh * ss

    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    glow_img = Image.new("RGB", (cw, ch), (0, 0, 0))
    g = ImageDraw.Draw(glow_img)

    wl = 198  # Waterline inside 2x canvas (99 in 1x)

    # --- Mast & radar (behind funnel) ---
    mx = 420
    d.line([(mx, 92), (mx, 28)], fill=(175, 200, 224, 235), width=4)
    d.line([(mx - 20, 52), (mx + 20, 52)], fill=(155, 182, 210, 215), width=3)
    d.line([(mx - 12, 38), (mx + 12, 38)], fill=(180, 210, 232, 200), width=2)
    # Guy wire down to bow & funnel
    d.line([(mx, 36), (566, 148)], fill=(120, 152, 185, 125), width=2)
    d.line([(mx, 44), (272, 74)], fill=(120, 152, 185, 110), width=2)

    # --- Angled smokestack / funnel ---
    funnel = [(248, 100), (264, 52), (310, 52), (304, 100)]
    d.polygon(funnel, fill=(24, 42, 68, 255))
    # Cream & coral nostalgic stripe band on funnel
    d.polygon([(256, 76), (260, 62), (308, 62), (306, 76)], fill=(235, 222, 198, 245))
    d.polygon([(259, 68), (261, 61), (308, 61), (307, 68)], fill=(224, 92, 114, 250))
    d.line([(264, 52), (310, 52)], fill=(14, 22, 38, 255), width=5)

    # --- Elevated Wheelhouse / Bridge (forward upper deck) ---
    d.polygon([(388, 102), (396, 68), (470, 68), (492, 102)], fill=(214, 222, 232, 248))
    d.rectangle([392, 64, 474, 71], fill=(38, 62, 92, 255))
    # Bridge panoramic windows (cool luminous cyan radar/instrument glow)
    d.polygon([(404, 92), (408, 74), (466, 74), (480, 92)], fill=(78, 218, 242, 230))
    g.polygon([(404, 92), (408, 74), (466, 74), (480, 92)], fill=(45, 178, 215))
    for bx in (424, 444, 462):
        d.line([(bx, 74), (bx + 2, 92)], fill=(24, 42, 64, 245), width=3)

    # --- Upper Passenger Cabin Deck ---
    d.rounded_rectangle([126, 98, 504, 146], radius=8, fill=(222, 224, 228, 248))
    d.rectangle([120, 95, 508, 103], fill=(42, 68, 98, 255))
    # Warm glowing panoramic upper windows
    u_wins = list(range(148, 472, 34))
    for idx, wx in enumerate(u_wins):
        d.rounded_rectangle([wx, 110, wx + 25, 134], radius=3, fill=(255, 206, 118, 248))
        d.rectangle([wx + 3, 113, wx + 22, 129], fill=(255, 236, 178, 240))
        g.rectangle([wx - 2, 108, wx + 27, 136], fill=(255, 178, 74))
        # Tiny nostalgic passenger silhouettes inside select windows
        if idx in (1, 3, 4, 7):
            px = wx + 12 + (2 if idx % 2 else -2)
            d.ellipse([px - 4, 118, px + 4, 126], fill=(44, 34, 38, 185))
            d.rounded_rectangle([px - 6, 125, px + 6, 134], radius=2, fill=(44, 34, 38, 185))
        if idx == 4:
            # Companion gazing out together
            d.ellipse([wx + 16, 119, wx + 22, 125], fill=(44, 34, 38, 175))
            d.rounded_rectangle([wx + 14, 125, wx + 23, 134], radius=2, fill=(44, 34, 38, 175))

    # Open stern deck & lifeboat rack
    d.line([(72, 124), (126, 124)], fill=(195, 208, 222, 210), width=2)
    for rx in range(78, 126, 12):
        d.line([(rx, 124), (rx, 146)], fill=(175, 190, 208, 185), width=2)
    # Two miniature cream-orange lifebuoys on side railing
    for lx in (138, 492):
        d.ellipse([lx - 6, 132, lx + 6, 144], outline=(240, 104, 88, 245), width=3)

    # --- Lower Main Cabin Deck ---
    d.rectangle([82, 142, 542, 170], fill=(26, 44, 72, 255))
    d.line([(82, 143), (546, 143)], fill=(232, 228, 218, 245), width=4)
    for wx in range(106, 514, 28):
        d.rounded_rectangle([wx, 149, wx + 19, 165], radius=3, fill=(255, 194, 102, 245))
        d.rectangle([wx + 2, 151, wx + 17, 161], fill=(255, 232, 168, 235))
        g.rectangle([wx - 2, 148, wx + 21, 166], fill=(248, 162, 62))

    # --- Curved Steel Hull (moving left -> right, prow on right) ---
    hull_pts = [
        (52, 154),
        (82, 164),
        (540, 164),
        (606, 148),
        (590, 176),
        (558, wl),
        (78, wl),
        (58, 180),
    ]
    d.polygon(hull_pts, fill=(13, 24, 44, 255))
    # Subtle sheen along upper shear line
    d.line([(54, 155), (84, 164), (540, 164), (604, 149)], fill=(142, 184, 218, 210), width=3)
    # Warm crimson-rust waterline boot stripe
    d.polygon([(70, wl - 9), (566, wl - 9), (558, wl), (78, wl)], fill=(128, 38, 52, 240))
    # Tiny bow anchor hawse & dark keel edge at waterline
    d.ellipse([546, 172, 556, 180], fill=(5, 10, 20, 240))
    d.line([(76, wl), (560, wl)], fill=(5, 9, 18, 255), width=3)

    # Cozy white Chinese nameplate "夜航号" on hull upper white frieze (verified CJK font!)
    plate_txt = "夜航号"
    pf = fonts.get(plate_txt, 17, bold=True)
    draw_tracked(d, 486, 170, plate_txt, pf, (238, 240, 244, 225), tracking=2.0)

    # Downsample 2x -> 1x with LANCZOS for silky edges
    img_1x = img.resize((sw, sh), RESAMPLE_LANCZOS)
    pm, al = img_rgba_to_pm(img_1x)

    glow_blur = glow_img.resize((sw, sh), RESAMPLE_BILINEAR).filter(ImageFilter.GaussianBlur(7.5))
    glow_wide = glow_img.resize((sw // 2, sh // 2), RESAMPLE_BILINEAR).filter(ImageFilter.GaussianBlur(9.0)).resize((sw, sh), RESAMPLE_BILINEAR)
    ferry_glow = np.ascontiguousarray(img_rgb_to_f32(glow_blur) * 0.58 + img_rgb_to_f32(glow_wide) * 0.42)

    # Pre-built vertically flipped & softly blurred ferry reflection (from waterline upward)
    wl_1x = wl // ss  # 99
    above = img_1x.crop((0, 0, sw, wl_1x))
    refl_h = int(wl_1x * 0.92)
    refl_img = above.transpose(Image.FLIP_TOP_BOTTOM).resize((sw, refl_h), RESAMPLE_BILINEAR)
    refl_img = refl_img.filter(ImageFilter.GaussianBlur(1.4))
    r_pm, r_al = img_rgba_to_pm(refl_img)
    # Tint reflection gently with harbor night teal & warm highlight retention
    tint = np.array([0.84, 0.88, 0.96], dtype=np.float32).reshape(1, 1, 3)
    r_pm = np.ascontiguousarray(r_pm * tint)

    # Soft volumetric warm bow headlight beam cone (220 x 96 additive RGB)
    bw, bh = 220, 96
    by_grid, bx_grid = np.meshgrid(
        np.linspace(-1.0, 1.0, bh, dtype=np.float32),
        np.linspace(0.0, 1.0, bw, dtype=np.float32),
        indexing="ij",
    )
    spread = 0.09 + 0.72 * bx_grid
    # Slight downward aim toward water surface
    center_y = 0.24 * bx_grid
    ang_fall = np.exp(-((by_grid - center_y) / spread) ** 2 * 2.2)
    dist_fall = ((1.0 - bx_grid) ** 1.65) * np.clip(bx_grid / 0.04, 0.0, 1.0)
    beam_val = ang_fall * dist_fall
    beam_rgb = np.ascontiguousarray(
        beam_val[:, :, None] * np.array([0.42, 0.38, 0.28], dtype=np.float32)
    )

    return {
        "w": sw,
        "h": sh,
        "wl": wl_1x,
        "pm": pm,
        "alpha": al,
        "glow": ferry_glow,
        "refl_pm": r_pm,
        "refl_alpha": r_al,
        "beam": beam_rgb,
        "funnel_xy": (142.0, 26.0),
        "mast_xy": (210.0, 14.0),
        "starboard_xy": (244.0, 48.0),
        "aft_xy": (44.0, 74.0),
        "bow_lamp_xy": (296.0, 74.0),
    }


def build_distant_boat() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Tiny distant right-to-left harbor water-taxi silhouette for channel depth."""
    w, h = 68, 22
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(4, 15), (14, 19), (58, 19), (64, 14), (56, 13), (12, 13)], fill=(12, 20, 38, 235))
    d.rectangle([18, 8, 52, 13], fill=(22, 34, 58, 235))
    for wx in (22, 29, 36, 43):
        d.rectangle([wx, 9, wx + 4, 11], fill=(255, 212, 134, 215))
    d.ellipse([6, 11, 9, 14], fill=(255, 92, 110, 230))   # Port red beacon (moving R->L)
    d.ellipse([54, 10, 57, 13], fill=(255, 240, 210, 220))
    pm, al = img_rgba_to_pm(img)
    glow = make_radial_glow(36, (0.45, 0.34, 0.18), power=2.8)
    return pm, al, glow


def build_water_assets() -> Dict[str, np.ndarray]:
    """Precompute smooth periodic 2D wave sheets and water optical gradients."""
    h2 = H_WAT // 2      # 139
    w2 = W // 2          # 640
    sky_h2 = Y_HORIZON // 2  # 221

    def periodic_wave_sheet(seed: int, fx_scale: float, fy_scale: float) -> np.ndarray:
        rng = np.random.default_rng(seed)
        nh, nw = h2, w2
        noise = rng.standard_normal((nh, nw))
        fy = np.fft.fftfreq(nh)[:, None] * fy_scale
        fx = np.fft.rfftfreq(nw)[None, :] * fx_scale
        r2 = fx * fx + fy * fy
        filt = np.exp(-r2 * 110.0) * (1.0 - np.exp(-r2 * 900.0))
        fld = np.fft.irfft2(np.fft.rfft2(noise) * filt, s=(nh, nw)).astype(np.float32)
        fld /= max(float(np.std(fld)), 1e-5)
        return np.ascontiguousarray(np.concatenate([fld, fld], axis=1))

    wave_a = periodic_wave_sheet(101, 2.2, 0.32)
    wave_b = periodic_wave_sheet(202, 3.4, 0.24)

    r_idx = np.arange(h2, dtype=np.float32)
    depth = r_idx / max(1.0, float(h2 - 1))  # 0 at horizon -> 1 at bottom

    # Vertical mirror mapping (shows skyline, bridge, neon signs, AND moon EQ ring!)
    src_r_base = np.clip((sky_h2 - 1.0) - (r_idx ** 1.06) * 1.12, 0.0, sky_h2 - 1.0)
    amp_x = (1.2 + 9.8 * (depth ** 1.18)).astype(np.float32)
    amp_y = (0.7 + 4.8 * (depth ** 1.10)).astype(np.float32)
    base_x = np.arange(w2, dtype=np.float32)

    # Full-res water base gradient & reflection Fresnel attenuation
    r_full = np.linspace(0.0, 1.0, H_WAT, dtype=np.float32)[:, None, None]
    water_base = (
        (1.0 - r_full) * np.array([0.022, 0.044, 0.088], dtype=np.float32)
        + r_full * np.array([0.008, 0.015, 0.032], dtype=np.float32)
    )
    refl_gain = (0.68 * (1.0 - 0.56 * (r_full ** 0.85))).astype(np.float32)
    refl_tint = np.array([0.82, 0.91, 1.05], dtype=np.float32).reshape(1, 1, 3)

    # Soft horizon mist strip smoothing sky/water meeting seam
    mist_band = np.exp(-((np.arange(H_WAT, dtype=np.float32) / 14.0) ** 2))[:, None, None]

    # Subtle bottom-third darkening veil for ultra-crisp Chinese subtitle legibility
    sub_y = np.arange(H_WAT, dtype=np.float32)
    sub_veil = np.clip((sub_y - 108.0) / 115.0, 0.0, 1.0)
    sub_veil = (sub_veil * sub_veil * (3.0 - 2.0 * sub_veil) * 0.44)[:, None, None].astype(np.float32)

    # Full-res periodic horizontal shimmer wave parameters
    y_full = np.arange(H_WAT, dtype=np.float32)
    x_full = np.linspace(0.0, 2.0 * math.pi, W, dtype=np.float32)
    crest_row_k = (0.52 + 0.25 * (1.0 - y_full / H_WAT)).astype(np.float32)

    return {
        "wave_a": wave_a,
        "wave_b": wave_b,
        "src_r_base": src_r_base,
        "amp_x": amp_x,
        "amp_y": amp_y,
        "base_x": base_x,
        "water_base": water_base,
        "refl_gain": refl_gain * refl_tint,
        "mist_band": mist_band,
        "sub_veil": sub_veil,
        "y_full": y_full,
        "x_full": x_full,
        "crest_row_k": crest_row_k,
    }


# ---------------------------------------------------------------------------
# Pre-rendered Typography: Title Card, Beat-Synced Chinese Lyrics, HUD
# ---------------------------------------------------------------------------
def render_text_sprite(
    text: str,
    font: ImageFont.FreeTypeFont,
    color: Tuple[int, int, int, int],
    tracking: float = 0.0,
    shadow_alpha: int = 165,
    shadow_blur: float = 4.0,
    glow_color: Optional[Tuple[int, int, int]] = None,
    glow_blur: float = 8.0,
    pad: int = 24,
) -> Dict[str, object]:
    """Render tracked text sprite with soft shadow, optional additive glow & exact ink bounds."""
    tw = measure_tracked(font, text, tracking)
    tmp = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    try:
        bb = td.textbbox((0, 0), text if text else "A", font=font)
        th = max(12, bb[3] - bb[1])
        top_off = bb[1]
    except Exception:
        th = 24
        top_off = 0

    cw = max(16, int(math.ceil(tw)) + pad * 2 + 8)
    ch = max(16, int(math.ceil(th)) + pad * 2 + 8)
    tx = pad + 4
    ty = pad + 4 - top_off

    base_img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    if shadow_alpha > 0:
        sh_img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh_img)
        draw_tracked(sd, tx, ty + 2.0, text, font, (4, 8, 18, shadow_alpha), tracking)
        sh_img = sh_img.filter(ImageFilter.GaussianBlur(shadow_blur))
        base_img = Image.alpha_composite(base_img, sh_img)

    fg_img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg_img)
    draw_tracked(fd, tx, ty, text, font, color, tracking)
    base_img = Image.alpha_composite(base_img, fg_img)

    pm, al = img_rgba_to_pm(base_img)

    glow_rgb: Optional[np.ndarray] = None
    if glow_color is not None:
        g_img = Image.new("RGB", (cw, ch), (0, 0, 0))
        gd = ImageDraw.Draw(g_img)
        draw_tracked(gd, tx, ty, text, font, glow_color, tracking)
        g1 = g_img.filter(ImageFilter.GaussianBlur(glow_blur * 0.45))
        g2 = g_img.filter(ImageFilter.GaussianBlur(glow_blur))
        glow_rgb = np.ascontiguousarray(img_rgb_to_f32(g1) * 0.55 + img_rgb_to_f32(g2) * 0.65)

    return {
        "pm": pm,
        "alpha": al,
        "glow": glow_rgb,
        "w": cw,
        "h": ch,
        "ink_x0": float(tx),
        "ink_x1": float(tx + max(1.0, tw)),
    }


def build_title_and_lyrics(fonts: FontManager) -> Dict[str, object]:
    """Pre-render opening staggered title, all 7 poetic lyric lines, and closing sign-off."""
    # Opening title characters: 夜 航 电 台 (staggered kinetic rise)
    title_chars = []
    f_title = fonts.get("夜航电台", 60, bold=True)
    for ch in ("夜", "航", "电", "台"):
        sp = render_text_sprite(
            ch,
            f_title,
            (248, 244, 236, 255),
            tracking=0.0,
            shadow_alpha=185,
            shadow_blur=6.0,
            glow_color=(120, 224, 255),
            glow_blur=13.0,
            pad=28,
        )
        title_chars.append(sp)

    tag_text = "FM 94.7 · 深夜频率"
    title_tag = render_text_sprite(
        tag_text,
        fonts.get(tag_text, 14, bold=False),
        (138, 232, 255, 240),
        tracking=4.0,
        shadow_alpha=140,
        shadow_blur=3.0,
        glow_color=(62, 210, 255),
        glow_blur=6.0,
        pad=14,
    )
    en_title = "NIGHT FERRY RADIO"
    title_en = render_text_sprite(
        en_title,
        fonts.get(en_title, 15, bold=False, mono=False),
        (255, 224, 168, 225),
        tracking=7.5,
        shadow_alpha=140,
        shadow_blur=3.0,
        glow_color=(255, 190, 96),
        glow_blur=6.0,
        pad=14,
    )
    cap_text = "原创合成器与雨声 · 午夜港湾特辑"
    title_cap = render_text_sprite(
        cap_text,
        fonts.get(cap_text, 13, bold=False),
        (188, 206, 232, 195),
        tracking=2.8,
        shadow_alpha=120,
        shadow_blur=3.0,
        pad=12,
    )

    # Beat-synchronized poetic Chinese lyrics (locked strictly to 80 BPM bar boundaries)
    lyric_specs = [
        (6.0, 9.0, "01 · 启航", "雨丝落在甲板，熄灭了白昼的喧嚣",
         "Rain threads brush the deck, hushing the daytime noise", False),
        (9.0, 12.0, "01 · 启航", "九十四点七兆赫，播送今夜的晚潮",
         "94.7 megahertz, drifting with the evening tide", False),
        (12.0, 15.0, "02 · 霓虹雨", "对岸高楼的倒影，在海面碎成星桥",
         "Distant skyline reflections break into starlit bridges", False),
        (15.0, 18.0, "02 · 霓虹雨", "一盏暖黄的舷窗，载着心事慢慢摇",
         "One warm amber porthole cradles quiet thoughts afloat", False),
        (18.0, 21.0, "03 · 夜航", "风把霓虹吹散，我们只管向月光靠拢",
         "Let the wind scatter neon; we drift toward the moon", True),
        (21.0, 24.0, "03 · 夜航", "黑胶轻转的微光，接住每场失眠的梦",
         "The glow of turning vinyl catches every sleepless dream", True),
        (24.0, 27.2, "04 · 靠岸", "汽笛驶向天明，电台仍为你亮着灯",
         "As the horn fades to dawn, this station keeps its light on", False),
    ]

    lyrics: List[Dict[str, object]] = []
    for t0, t1, sec_tag, zh, en, is_chorus in lyric_specs:
        f_zh = fonts.get(zh, 35 if is_chorus else 33, bold=is_chorus)
        f_en = fonts.get(en, 13, bold=False)
        f_tag = fonts.get(sec_tag, 12, bold=False)

        zh_base = render_text_sprite(
            zh,
            f_zh,
            (236, 236, 240, 212),
            tracking=3.2,
            shadow_alpha=195,
            shadow_blur=5.0,
            pad=26,
        )
        lit_col = (182, 248, 255, 255) if is_chorus else (255, 234, 178, 255)
        glow_col = (78, 224, 255) if is_chorus else (255, 190, 96)
        zh_lit = render_text_sprite(
            zh,
            f_zh,
            lit_col,
            tracking=3.2,
            shadow_alpha=0,
            glow_color=glow_col,
            glow_blur=11.0 if is_chorus else 9.0,
            pad=26,
        )
        en_sp = render_text_sprite(
            en,
            f_en,
            (196, 214, 238, 198),
            tracking=1.5,
            shadow_alpha=155,
            shadow_blur=3.0,
            pad=12,
        )
        tag_col = (255, 148, 190, 228) if is_chorus else (126, 228, 250, 215)
        tag_sp = render_text_sprite(
            sec_tag,
            f_tag,
            tag_col,
            tracking=3.0,
            shadow_alpha=130,
            shadow_blur=2.5,
            pad=10,
        )

        lyrics.append({
            "t0": t0,
            "t1": t1,
            "is_chorus": is_chorus,
            "base": zh_base,
            "lit": zh_lit,
            "en": en_sp,
            "tag": tag_sp,
            "xs": np.arange(zh_lit["w"], dtype=np.float32).reshape(1, -1, 1),
        })

    # Outro sign-off card
    out_zh_txt = "晚安，夜航人"
    out_zh = render_text_sprite(
        out_zh_txt,
        fonts.get(out_zh_txt, 44, bold=True),
        (252, 244, 228, 255),
        tracking=8.0,
        shadow_alpha=185,
        shadow_blur=5.5,
        glow_color=(255, 198, 118),
        glow_blur=12.0,
        pad=26,
    )
    out_en_txt = "GOODNIGHT, NIGHT VOYAGER  /  FM 94.7"
    out_en = render_text_sprite(
        out_en_txt,
        fonts.get(out_en_txt, 13, bold=False),
        (178, 216, 240, 215),
        tracking=4.2,
        shadow_alpha=140,
        shadow_blur=3.0,
        pad=12,
    )

    return {
        "title_chars": title_chars,
        "title_tag": title_tag,
        "title_en": title_en,
        "title_cap": title_cap,
        "lyrics": lyrics,
        "out_zh": out_zh,
        "out_en": out_en,
    }


def build_hud_assets(fonts: FontManager) -> Dict[str, object]:
    """Build ultra-refined editorial midnight FM radio overlay & cached timecodes."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")

    margin = 52
    top_y = 26
    bot_y = 694

    # Delicate corner hairlines & frame accents
    line_col = (195, 220, 248, 52)
    d.line([(margin, top_y + 20), (W - margin, top_y + 20)], fill=line_col, width=1)
    d.line([(margin, bot_y), (W - margin, bot_y)], fill=(195, 220, 248, 62), width=1)

    # Tiny radio ruler ticks along bottom progress bar
    bar_w = W - margin * 2
    for i in range(61):
        tx = margin + bar_w * (i / 60.0)
        th = 6 if i % 10 == 0 else (4 if i % 5 == 0 else 2)
        al = 90 if i % 10 == 0 else 45
        d.line([(tx, bot_y + 1), (tx, bot_y + th)], fill=(185, 218, 248, al), width=1)

    # Subtle bar markers for section shifts (6s, 12s, 18s, 24s)
    for sec in (6.0, 12.0, 18.0, 24.0):
        sx = margin + bar_w * (sec / DURATION)
        d.line([(sx, bot_y - 4), (sx, bot_y + 4)], fill=(120, 232, 255, 115), width=1)

    # Top-left station badge (strictly uses CJK font because of · and Chinese chars)
    left_txt = "FM 94.7  ·  夜航电台"
    lf = fonts.get(left_txt, 14, bold=True)
    draw_tracked(d, margin + 16, top_y - 3, left_txt, lf, (238, 244, 252, 218), tracking=1.6)

    sub_txt = "NIGHT FERRY RADIO"
    sf = fonts.get(sub_txt, 11, bold=False)
    draw_tracked(d, margin + 186, top_y, sub_txt, sf, (148, 198, 232, 148), tracking=2.2)

    # Top-right stereo tag (ASCII only -> mono/sans)
    right_txt = "STEREO / 80 BPM"
    rf = fonts.get(right_txt, 11, mono=True)
    rw = measure_tracked(rf, right_txt, 1.2)
    draw_tracked(d, W - margin - rw - 138, top_y + 1, right_txt, rf, (164, 196, 228, 152), tracking=1.2)

    pm, al = img_rgba_to_pm(img)

    # Pre-render 31 cached timecode sprites (00:00 / 00:30 .. 00:30 / 00:30)
    timecodes: List[Dict[str, object]] = []
    tf = fonts.get("00:00 / 00:30", 12, mono=True)
    for sec_i in range(int(DURATION) + 1):
        txt = f"00:{sec_i:02d} / 00:30"
        timecodes.append(
            render_text_sprite(
                txt,
                tf,
                (224, 236, 250, 212),
                tracking=0.8,
                shadow_alpha=110,
                shadow_blur=2.0,
                pad=4,
            )
        )

    return {
        "pm": pm,
        "alpha": al,
        "timecodes": timecodes,
        "margin": margin,
        "top_y": top_y,
        "bot_y": bot_y,
        "bar_w": bar_w,
    }


# ---------------------------------------------------------------------------
# Dynamic Audio-Reactive Equalizer Rings (Rendered into compact 380x380 box)
# ---------------------------------------------------------------------------
def eq_bar_color(u: float, chorus_mix: float) -> Tuple[int, int, int]:
    """Smooth radial neon gradient: cyan -> violet-lilac -> coral-rose -> champagne gold."""
    # u in [0, 1] from bottom/top pole around circumference
    if u < 0.38:
        k = u / 0.38
        r = 72 + (168 - 72) * k
        g = 232 + (136 - 232) * k
        b = 255 + (255 - 255) * k
    elif u < 0.74:
        k = (u - 0.38) / 0.36
        r = 168 + (255 - 168) * k
        g = 136 + (108 - 136) * k
        b = 255 + (168 - 255) * k
    else:
        k = (u - 0.74) / 0.26
        r = 255
        g = 108 + (212 - 108) * k
        b = 168 + (122 - 168) * k
    boost = 1.0 + 0.14 * chorus_mix
    return rgb_u8(r * boost, g * boost, b * boost)


def render_eq_ring(
    spec32: np.ndarray,
    peaks32: np.ndarray,
    wave128: np.ndarray,
    bass: float,
    high: float,
    kick_pulse: float,
    t: float,
    chorus_mix: float,
    kick_times: Sequence[float],
) -> np.ndarray:
    """Render concentric audio-reactive neon equalizer rings with soft optical bloom."""
    sz = EQ_BOX
    cx = cy = sz * 0.5
    img = Image.new("RGB", (sz, sz), (0, 0, 0))
    d = ImageDraw.Draw(img)

    # Expanding faint beat shockwaves synced to strong kicks
    for kt in kick_times:
        age = t - kt
        if 0.0 <= age < 0.92:
            u = age / 0.92
            rad = 78.0 + 104.0 * ease_out_cubic(u)
            fade = ((1.0 - u) ** 1.9) * (0.34 + 0.22 * chorus_mix)
            col = rgb_u8(96 * fade + 80 * fade * chorus_mix, 212 * fade, 255 * fade)
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=2 if u < 0.3 else 1)

    # Inner slowly-rotating radio compass dial ring
    r_dial = 64.0 + 2.8 * bass
    rot = t * 0.09
    d.ellipse(
        [cx - r_dial, cy - r_dial, cx + r_dial, cy + r_dial],
        outline=rgb_u8(88, 178, 218),
        width=1,
    )
    for k in range(72):
        ang = rot + k * (2.0 * math.pi / 72.0)
        ca, sa = math.cos(ang), math.sin(ang)
        is_maj = (k % 6 == 0)
        tl = 6.5 if is_maj else 3.0
        tc = rgb_u8(168, 232, 255) if is_maj else rgb_u8(78, 146, 186)
        d.line(
            [(cx + (r_dial - tl) * ca, cy + (r_dial - tl) * sa),
             (cx + r_dial * ca, cy + r_dial * sa)],
            fill=tc,
            width=1,
        )

    # Base circle beneath radial spectrum bars
    r_base = 78.0 + 4.5 * bass + 2.5 * kick_pulse
    d.ellipse(
        [cx - r_base, cy - r_base, cx + r_base, cy + r_base],
        outline=rgb_u8(118, 198, 240),
        width=1,
    )

    # 64 mirrored radial spectrum bars (32 on right half, 32 on left half)
    n_bars = 64
    for i in range(n_bars):
        # Map symmetrically starting from top (-pi/2) downward to bottom (+pi/2)
        bi = i if i < 32 else (63 - i)
        val = float(spec32[bi])
        pk = float(peaks32[bi])
        u = bi / 31.0
        ang = -math.pi * 0.5 + (i + 0.5) * (2.0 * math.pi / n_bars)
        ca, sa = math.cos(ang), math.sin(ang)

        bar_len = 4.0 + val * (44.0 + 10.0 * chorus_mix)
        in_len = 2.0 + val * 6.5
        col = eq_bar_color(u, chorus_mix)

        x0 = cx + (r_base - in_len) * ca
        y0 = cy + (r_base - in_len) * sa
        x1 = cx + (r_base + bar_len) * ca
        y1 = cy + (r_base + bar_len) * sa
        d.line([(x0, y0), (x1, y1)], fill=col, width=3)

        # Bright luminous tip cap
        tip_col = rgb_u8(col[0] * 0.55 + 114, col[1] * 0.55 + 114, col[2] * 0.55 + 114)
        d.ellipse([x1 - 1.4, y1 - 1.4, x1 + 1.4, y1 + 1.4], fill=tip_col)

        # Detached floating peak-hold sparkle dot
        pk_r = r_base + 7.5 + pk * (44.0 + 10.0 * chorus_mix)
        px = cx + pk_r * ca
        py = cy + pk_r * sa
        d.ellipse([px - 1.1, py - 1.1, px + 1.1, py + 1.1], fill=tip_col)

    # Outer closed 360-degree seamless audio waveform ribbon
    r_wave = 136.0 + 5.0 * bass
    amp_wave = 11.0 + 9.0 * high + 6.0 * chorus_mix
    pts: List[Tuple[float, float]] = []
    for wi in range(128):
        ang = wi * (2.0 * math.pi / 128.0) - t * 0.14
        rw = r_wave + float(wave128[wi]) * amp_wave + 2.2 * math.sin(wi * 0.2945 + t * 2.4)
        pts.append((cx + rw * math.cos(ang), cy + rw * math.sin(ang)))
    pts.append(pts[0])
    w_col = rgb_u8(130 + 60 * chorus_mix, 212 - 24 * chorus_mix, 250)
    d.line(pts, fill=w_col, width=2)

    # Counter-rotating gossamer dashed outer orbital arc + 3 satellite pips
    r_orb = 156.0 + 3.0 * bass
    orb_rot = -t * 0.16
    for seg in range(18):
        if seg % 2 == 1:
            continue
        a0 = math.degrees(orb_rot + seg * (2.0 * math.pi / 18.0))
        a1 = a0 + 12.0
        d.arc(
            [cx - r_orb, cy - r_orb, cx + r_orb, cy + r_orb],
            start=a0,
            end=a1,
            fill=rgb_u8(120, 168, 224),
            width=1,
        )
    for s_idx in range(3):
        ang = orb_rot * 1.4 + s_idx * (2.0 * math.pi / 3.0)
        sx = cx + r_orb * math.cos(ang)
        sy = cy + r_orb * math.sin(ang)
        sc = (255, 222, 148) if s_idx == 0 else ((108, 240, 255) if s_idx == 1 else (255, 134, 184))
        d.ellipse([sx - 2.6, sy - 2.6, sx + 2.6, sy + 2.6], fill=sc)

    # Compact fast quarter-resolution Gaussian bloom
    crisp = img_rgb_to_f32(img)
    small = img.resize((sz // 4, sz // 4), RESAMPLE_BILINEAR).filter(ImageFilter.GaussianBlur(3.4))
    bloom = img_rgb_to_f32(small.resize((sz, sz), RESAMPLE_BILINEAR))
    return crisp * np.float32(0.72) + bloom * np.float32(0.78 + 0.22 * chorus_mix)


# ---------------------------------------------------------------------------
# Main Rendering Pipeline
# ---------------------------------------------------------------------------
def resolve_ffmpeg() -> str:
    if os.path.isfile(FFMPEG_DEFAULT) and os.access(FFMPEG_DEFAULT, os.X_OK):
        return FFMPEG_DEFAULT
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError(
        f"ffmpeg not found at {FFMPEG_DEFAULT} or on PATH. Please install ffmpeg."
    )


def main() -> None:
    t_start = time.perf_counter()
    out_dir = Path(__file__).resolve().parent
    output_path = out_dir / "output.mp4"
    ffmpeg_bin = resolve_ffmpeg()

    print("[1/4] Checking verified macOS CJK fonts...")
    fonts = FontManager()
    print(f"      CJK Regular: {fonts.cjk_reg[0]} (index {fonts.cjk_reg[1]})")
    print(f"      CJK Bold:    {fonts.cjk_bold[0]} (index {fonts.cjk_bold[1]})")

    print("[2/4] Synthesizing 30s stereo track '《夜航电台 / Night Ferry Radio》' (80 BPM, Eb Maj)...")
    t_a0 = time.perf_counter()
    stereo, kick_times, snare_times = synthesize_track()
    features = analyze_audio(stereo, kick_times, snare_times)
    print(f"      Audio synthesized & analyzed in {time.perf_counter() - t_a0:.2f}s "
          f"({len(kick_times)} kicks, {len(snare_times)} snares)")

    print("[3/4] Pre-rendering nocturnal harbor layers, ferry, reflections & CJK typography...")
    t_p0 = time.perf_counter()
    sky_base = build_sky_base()
    cloud_cool = build_periodic_cloud_strip(42, 300, W, 1.35, 2.2)
    cloud_warm = build_periodic_cloud_strip(99, 250, W, 1.10, 2.5)
    moon_pm, moon_a, moon_halo = build_moon_assets()
    skyline = build_skyline_layers(fonts)
    ferry = build_ferry_assets(fonts)
    d_boat_pm, d_boat_a, d_boat_glow = build_distant_boat()
    water = build_water_assets()
    typo = build_title_and_lyrics(fonts)
    hud = build_hud_assets(fonts)

    # Pre-rendered tiny glow sprites for beacons, steam puffs, bokeh, playhead & REC dot
    beacon_cache: Dict[Tuple[Tuple[float, float, float], int], np.ndarray] = {}
    for _bx, _by, bcol, _per, _ph, bsz in skyline["beacons"]:
        key = (bcol, bsz)
        if key not in beacon_cache:
            beacon_cache[key] = make_radial_glow(bsz, bcol, power=2.8, core_boost=0.55)

    glow_mast = make_radial_glow(32, (1.0, 0.95, 0.84), power=3.0, core_boost=0.7)
    glow_starboard = make_radial_glow(24, (0.28, 1.0, 0.72), power=2.8, core_boost=0.55)
    glow_aft = make_radial_glow(22, (1.0, 0.34, 0.38), power=2.8, core_boost=0.45)
    glow_bow = make_radial_glow(34, (1.0, 0.92, 0.72), power=2.6, core_boost=0.65)
    glow_rec = make_radial_glow(16, (1.0, 0.30, 0.42), power=2.4, core_boost=0.6)
    glow_dot = make_radial_glow(20, (0.45, 0.92, 1.0), power=2.6, core_boost=0.7)
    steam_sprite = make_radial_glow(38, (0.58, 0.68, 0.86), power=1.9)

    # Background stars (upper zenith sky)
    rng_fx = np.random.default_rng(777947)
    n_stars = 95
    star_x = rng_fx.integers(10, W - 10, size=n_stars)
    star_y = rng_fx.integers(12, 225, size=n_stars)
    star_base = rng_fx.uniform(0.18, 0.62, size=n_stars).astype(np.float32) * (1.0 - star_y / 250.0)
    star_freq = rng_fx.uniform(0.9, 2.8, size=n_stars).astype(np.float32)
    star_phase = rng_fx.uniform(0.0, 2.0 * math.pi, size=n_stars).astype(np.float32)
    star_tint = rng_fx.uniform(0.82, 1.0, size=(n_stars, 3)).astype(np.float32)
    star_tint[:, 2] = 1.0

    # Floating luminous mist dust motes rising gently in the night sky
    n_motes = 34
    mote_x0 = rng_fx.uniform(60.0, W - 60.0, size=n_motes)
    mote_y0 = rng_fx.uniform(48.0, Y_HORIZON - 24.0, size=n_motes)
    mote_vy = rng_fx.uniform(6.0, 18.0, size=n_motes)
    mote_sway = rng_fx.uniform(8.0, 26.0, size=n_motes)
    mote_ph = rng_fx.uniform(0.0, 2.0 * math.pi, size=n_motes)
    mote_cols = [
        (0.45, 0.92, 1.0),
        (1.0, 0.82, 0.52),
        (1.0, 0.52, 0.76),
    ]
    mote_sprites = [make_radial_glow(12, c, power=2.5, core_boost=0.5) for c in mote_cols]
    mote_ci = rng_fx.integers(0, 3, size=n_motes)

    # Soft floating ambient bokeh orbs
    bokeh_palette = [
        (0.28, 0.82, 1.0),
        (1.0, 0.72, 0.36),
        (1.0, 0.42, 0.68),
        (0.58, 0.52, 1.0),
    ]
    bokeh_sizes = [26, 36, 48]
    bokeh_sprites = [
        make_bokeh_disk(bokeh_sizes[i % 3], bokeh_palette[i % 4]) for i in range(12)
    ]
    n_bokeh = 22
    bk_x0 = rng_fx.uniform(-20.0, W + 20.0, size=n_bokeh)
    bk_y0 = rng_fx.uniform(60.0, H - 40.0, size=n_bokeh)
    bk_vx = rng_fx.uniform(-11.0, 7.0, size=n_bokeh)
    bk_vy = rng_fx.uniform(-7.0, 5.0, size=n_bokeh)
    bk_alpha = rng_fx.uniform(0.045, 0.115, size=n_bokeh)
    bk_ph = rng_fx.uniform(0.0, 2.0 * math.pi, size=n_bokeh)
    bk_si = rng_fx.integers(0, len(bokeh_sprites), size=n_bokeh)

    # Multi-depth deterministic parallax diagonal neon rain streaks
    def make_rain_layer(count: int, vy_range: Tuple[float, float], len_range: Tuple[float, float],
                        br_range: Tuple[float, float]) -> Dict[str, np.ndarray]:
        vy = rng_fx.uniform(vy_range[0], vy_range[1], size=count)
        return {
            "x0": rng_fx.uniform(0.0, W + 140.0, size=count),
            "y0": rng_fx.uniform(0.0, H + 120.0, size=count),
            "vy": vy,
            "vx": -0.185 * vy,  # Gentle romantic ~10.5 deg wind slant
            "length": rng_fx.uniform(len_range[0], len_range[1], size=count),
            "br": rng_fx.uniform(br_range[0], br_range[1], size=count),
        }

    rain_far = make_rain_layer(195, (410.0, 540.0), (14.0, 24.0), (0.12, 0.24))
    rain_mid = make_rain_layer(145, (620.0, 810.0), (24.0, 42.0), (0.20, 0.40))
    rain_near = make_rain_layer(48, (900.0, 1180.0), (42.0, 68.0), (0.28, 0.56))

    # Expanding elliptical raindrop ripples on the harbor water
    n_ripples = 26
    rip_x = rng_fx.uniform(55.0, W - 55.0, size=n_ripples)
    rip_y = rng_fx.uniform(Y_HORIZON + 26.0, H - 24.0, size=n_ripples)
    rip_per = rng_fx.uniform(1.15, 2.25, size=n_ripples)
    rip_ph = rng_fx.uniform(0.0, 2.5, size=n_ripples)
    rip_rmax = 12.0 + 26.0 * ((rip_y - Y_HORIZON) / H_WAT)

    # Tiny moving bridge traffic cars (headlights left->right, taillights right->left)
    n_cars = 12
    car_dir = np.where(np.arange(n_cars) % 2 == 0, 1.0, -1.0)
    car_x0 = rng_fx.uniform(0.0, 440.0, size=n_cars)
    car_spd = rng_fx.uniform(22.0, 38.0, size=n_cars)

    # Soft vignette & precomputed rolled film-grain sheet (fast, zero tiling seam feel)
    vy = np.linspace(-1.0, 1.0, H, dtype=np.float32)[:, None]
    vx = np.linspace(-1.0, 1.0, W, dtype=np.float32)[None, :]
    vignette = (1.0 - 0.38 * np.clip((vx * vx * 0.72 + vy * vy * 0.88 - 0.22), 0.0, 1.5)).astype(np.float32)
    vignette = np.clip(vignette, 0.48, 1.0)[:, :, None]

    grain_pad = 64
    grain_sheet = (rng_fx.standard_normal((H + grain_pad, W + grain_pad)).astype(np.float32) * 0.015)

    # Subtle dark radial backdrop mist for title card clarity
    title_veil_y = np.linspace(-1.0, 1.0, 240, dtype=np.float32)[:, None]
    title_veil_x = np.linspace(-1.0, 1.0, 720, dtype=np.float32)[None, :]
    title_veil_a = (np.exp(-(title_veil_x ** 2 * 2.4 + title_veil_y ** 2 * 2.8)) * 0.48)[:, :, None].astype(np.float32)
    title_veil_pm = np.zeros((240, 720, 3), dtype=np.float32)

    print(f"      Assets pre-rendered in {time.perf_counter() - t_p0:.2f}s")

    # Reusable frame buffer
    frame = np.empty((H, W, 3), dtype=np.float32)

    # Unpack skyline references for tight loop
    sky_ycrop = int(skyline["y_crop"])
    sky_pm = skyline["pm"]
    sky_al = skyline["alpha"]
    sky_bw = skyline["bloom_warm"]
    sky_bn = skyline["bloom_neon"]
    sky_beacons = skyline["beacons"]
    sky_twinkle = skyline["twinkle_groups"]
    br_y = int(skyline["bridge_deck_y"])
    br_x0, br_x1 = skyline["bridge_span"]
    br_len = float(br_x1 - br_x0)

    # Unpack water references
    w_a = water["wave_a"]
    w_b = water["wave_b"]
    w_src_r = water["src_r_base"]
    w_amp_x = water["amp_x"]
    w_amp_y = water["amp_y"]
    w_bx = water["base_x"]
    w_base = water["water_base"]
    w_gain = water["refl_gain"]
    w_mist = water["mist_band"]
    w_veil = water["sub_veil"]
    w_yfull = water["y_full"]
    w_xfull = water["x_full"]
    w_ck = water["crest_row_k"]
    h2 = H_WAT // 2
    w2 = W // 2
    sky_h2 = Y_HORIZON // 2

    # Unpack ferry references
    f_w = int(ferry["w"])
    f_wl = int(ferry["wl"])
    f_pm = ferry["pm"]
    f_al = ferry["alpha"]
    f_glow = ferry["glow"]
    f_rpm = ferry["refl_pm"]
    f_ral = ferry["refl_alpha"]
    f_beam = ferry["beam"]
    f_refl_h = f_rpm.shape[0]

    # Unpack audio feature arrays
    spec_all = features["spec"]
    peaks_all = features["peaks"]
    wave_all = features["wave_ring"]
    bass_all = features["bass"]
    mid_all = features["mid"]
    high_all = features["high"]
    kp_all = features["kick_pulse"]
    sp_all = features["snare_pulse"]
    mini_all = features["mini_bars"]

    # Helper to draw a raindrop streak tinted by horizontal neon zone + ferry headlight cone
    def draw_rain_layer(
        draw_fx: ImageDraw.ImageDraw,
        layer: Dict[str, np.ndarray],
        t_cur: float,
        chorus_m: float,
        high_e: float,
        beam_x0: float,
        beam_y0: float,
        width: int = 1,
    ) -> None:
        xs = (layer["x0"] + layer["vx"] * t_cur) % (W + 140.0) - 70.0
        ys = (layer["y0"] + layer["vy"] * t_cur) % (H + 120.0) - 60.0
        lens = layer["length"]
        brs = layer["br"]
        gain = 0.85 + 0.25 * chorus_m + 0.16 * high_e

        for i in range(len(xs)):
            x = float(xs[i])
            y = float(ys[i])
            ln = float(lens[i])
            dx = -0.185 * ln
            dy = ln
            b = float(brs[i]) * gain

            # Ambient horizontal neon tint
            if x < 390.0:
                cr, cg, cb = 215.0, 210.0, 235.0
                if y > 220.0:
                    cr, cg, cb = 250.0, 212.0, 168.0
            elif x < 870.0:
                cr = 158.0 + 48.0 * chorus_m
                cg = 228.0 - 16.0 * chorus_m
                cb = 255.0
            else:
                cr, cg, cb = 238.0, 178.0, 228.0
                if y > 250.0:
                    cr, cg, cb = 255.0, 152.0, 206.0

            # Warm golden flare when raindrop crosses the ferry's moving headlight beam!
            dbx = x - beam_x0
            if 0.0 < dbx < 195.0:
                u_b = dbx / 195.0
                if abs((y - beam_y0) - 10.0 * u_b) < (8.0 + 30.0 * u_b):
                    boost = (1.0 - u_b) * 0.58
                    b = min(0.95, b + boost)
                    cr, cg, cb = 255.0, 236.0, 184.0

            xm = x + dx * 0.55
            ym = y + dy * 0.55
            x2 = x + dx
            y2 = y + dy
            draw_fx.line([(x, y), (xm, ym)], fill=rgb_u8(cr * b * 0.42, cg * b * 0.42, cb * b * 0.42), width=width)
            draw_fx.line([(xm, ym), (x2, y2)], fill=rgb_u8(cr * b, cg * b, cb * b), width=width)

    print(f"[4/4] Rendering {N_FRAMES} frames ({W}x{H} @ {FPS} fps) -> {output_path} ...")
    t_r0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="night_ferry_") as tmpdir:
        wav_path = Path(tmpdir) / "night_ferry_radio.wav"
        write_wav(wav_path, stereo)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "warning",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{W}x{H}",
            "-pix_fmt", "rgb24",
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
            str(output_path),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        try:
            for f in range(N_FRAMES):
                t = f / float(FPS)

                bass = float(bass_all[f])
                mid = float(mid_all[f])
                high = float(high_all[f])
                kp = float(kp_all[f])
                sp = float(sp_all[f])

                # Smooth musical-arc mood curve (lifts warmly during Verse 2 & blooms in Chorus)
                lift_mix = smoothstep(11.4, 13.0, t) * (1.0 - smoothstep(24.2, 26.5, t))
                chorus_mix = smoothstep(17.4, 18.6, t) * (1.0 - smoothstep(23.6, 25.4, t))
                master_fade = smoothstep(0.0, 1.05, t) * (1.0 - smoothstep(28.35, 30.0, t))

                # --- A. Sky Backdrop + Scrolling Volumetric Clouds ---
                sky_view = frame[:Y_HORIZON]
                np.copyto(sky_view, sky_base)

                # Subtle chorus magenta/cyan atmospheric horizon lift
                if chorus_mix > 0.005 or lift_mix > 0.005:
                    sky_view[220:] += np.array([
                        0.032 * chorus_mix + 0.010 * lift_mix,
                        0.014 * chorus_mix + 0.014 * lift_mix,
                        0.044 * chorus_mix + 0.020 * lift_mix,
                    ], dtype=np.float32)

                ox1 = int((t * 14.0) % W)
                ox2 = int((W - (t * 9.5) % W) % W)
                c1_col = np.array([0.042, 0.095 + 0.025 * mid, 0.165 + 0.03 * chorus_mix], dtype=np.float32)
                c2_col = np.array([0.095 + 0.055 * chorus_mix, 0.052 + 0.02 * mid, 0.125 + 0.04 * chorus_mix], dtype=np.float32)
                sky_view[12:312] += cloud_cool[:, ox1 : ox1 + W] * c1_col
                sky_view[150:400] += cloud_warm[:, ox2 : ox2 + W] * c2_col

                # Twinkling zenith stars
                st_br = star_base * (0.62 + 0.38 * np.sin(t * star_freq + star_phase))
                sky_view[star_y, star_x] += st_br[:, None] * star_tint

                # --- B. Moon + Audio-Reactive Concentric Equalizer Rings ---
                halo_gain = 0.72 + 0.24 * bass + 0.14 * kp + 0.18 * chorus_mix
                blit_add(sky_view, moon_halo, MOON_CX - 180, MOON_CY - 180, gain=halo_gain)
                blit_alpha(sky_view, moon_pm, moon_a, MOON_CX - 64, MOON_CY - 64, opacity=0.94)

                eq_rgb = render_eq_ring(
                    spec_all[f],
                    peaks_all[f],
                    wave_all[f],
                    bass,
                    high,
                    kp,
                    t,
                    chorus_mix,
                    kick_times,
                )
                eq_gain = 0.68 + 0.22 * smoothstep(0.4, 2.2, t) + 0.16 * chorus_mix
                blit_add(sky_view, eq_rgb, MOON_CX - EQ_BOX // 2, MOON_CY - EQ_BOX // 2, gain=eq_gain)

                # Floating glowing night dust motes rising softly in sky
                for mi in range(n_motes):
                    my = (mote_y0[mi] - mote_vy[mi] * t - 36.0) % (Y_HORIZON - 56.0) + 36.0
                    mx = mote_x0[mi] + mote_sway[mi] * math.sin(t * 0.65 + mote_ph[mi])
                    mg = (0.16 + 0.20 * math.sin(t * 2.1 + mote_ph[mi] * 2.0) ** 2) * (0.75 + 0.65 * high + 0.35 * chorus_mix)
                    blit_add(sky_view, mote_sprites[mote_ci[mi]], mx - 6, my - 6, gain=mg)

                # --- C. Layered Skyline, Suspension Bridge & Breathing Neon Blooms ---
                blit_alpha(sky_view, sky_pm, sky_al, 0, sky_ycrop, opacity=1.0)
                warm_g = 0.68 + 0.26 * mid + 0.10 * sp
                neon_g = 0.72 + 0.28 * high + 0.20 * kp + 0.26 * chorus_mix
                blit_add(sky_view, sky_bw, 0, sky_ycrop, gain=warm_g)
                blit_add(sky_view, sky_bn, 0, sky_ycrop, gain=neon_g)

                # Subtle apartment window twinkle clusters
                for gi, grp in enumerate(sky_twinkle):
                    tw_v = max(0.0, math.sin(t * (0.85 + 0.22 * gi) + gi * 1.4)) ** 2
                    if tw_v < 0.08:
                        continue
                    for wx, wy, ww, wh, wc in grp:
                        sky_view[wy : wy + wh, wx : wx + ww, 0] += wc[0] * tw_v * 0.45
                        sky_view[wy : wy + wh, wx : wx + ww, 1] += wc[1] * tw_v * 0.45
                        sky_view[wy : wy + wh, wx : wx + ww, 2] += wc[2] * tw_v * 0.45

                # Gliding distant traffic headlights & taillights along suspension bridge deck
                for ci in range(n_cars):
                    pos = (car_x0[ci] + car_dir[ci] * car_spd[ci] * t) % br_len
                    cx_car = int(br_x0 + pos)
                    if 0 <= cx_car < W - 2:
                        if car_dir[ci] > 0:
                            sky_view[br_y - 1 : br_y + 1, cx_car : cx_car + 3] += (0.85, 0.78, 0.56)
                        else:
                            sky_view[br_y : br_y + 2, cx_car : cx_car + 3] += (0.90, 0.22, 0.30)

                # Slow-blinking red aviation spire lights & harbor headland beacons
                for bx, by, bcol, bper, bph, bsz in sky_beacons:
                    pulse = 0.22 + 0.78 * (max(0.0, math.sin(2.0 * math.pi * (t + bph) / bper)) ** 4)
                    sp_b = beacon_cache[(bcol, bsz)]
                    blit_add(sky_view, sp_b, bx - bsz * 0.5, by - bsz * 0.5, gain=pulse * 0.95)

                # --- D. Dynamic Rippled Harbor Water Reflection (Vectorized 2x AA) ---
                sky_half = np.float32(0.25) * (
                    sky_view[0::2, 0::2]
                    + sky_view[1::2, 0::2]
                    + sky_view[0::2, 1::2]
                    + sky_view[1::2, 1::2]
                )
                sx_a = int((t * 19.0) % w2)
                sx_b = int((w2 - (t * 14.0) % w2) % w2)
                wa_s = w_a[:, sx_a : sx_a + w2]
                wb_s = w_b[:, sx_b : sx_b + w2]
                wx_field = np.float32(0.62) * wa_s + np.float32(0.38) * wb_s
                wy_field = np.float32(0.55) * wa_s - np.float32(0.45) * wb_s

                # Fine per-row sinusoidal shimmer for classic dancing vertical neon ribbons
                row_shim = (
                    np.sin(np.arange(h2, dtype=np.float32) * 0.58 - t * 4.2) * 0.95
                    + np.sin(np.arange(h2, dtype=np.float32) * 1.15 + t * 5.6) * 0.45
                ) * (0.4 + 0.6 * (np.arange(h2, dtype=np.float32) / h2))

                wx_idx = np.clip(
                    np.round(w_bx[None, :] + w_amp_x[:, None] * wx_field + row_shim[:, None]).astype(np.int32),
                    0,
                    w2 - 1,
                )
                wy_idx1 = np.clip(
                    np.round(w_src_r[:, None] + w_amp_y[:, None] * wy_field).astype(np.int32),
                    0,
                    sky_h2 - 1,
                )
                wy_idx2 = np.clip(wy_idx1 + 3, 0, sky_h2 - 1)
                wy_idx3 = np.clip(wy_idx1 - 2, 0, sky_h2 - 1)

                refl_half = (
                    np.float32(0.54) * sky_half[wy_idx1, wx_idx]
                    + np.float32(0.28) * sky_half[wy_idx2, wx_idx]
                    + np.float32(0.18) * sky_half[wy_idx3, wx_idx]
                )
                refl_full = upscale_2x_bilinear(refl_half)

                # Full-resolution crisp horizontal wave crest specular modulation
                crest = (
                    0.55 * np.sin(w_yfull[:, None] * w_ck[:, None] - t * 3.8 + 0.5 * np.sin(w_xfull[None, :] * 9.0 + t * 1.1))
                    + 0.45 * np.cos(w_yfull[:, None] * 0.92 + t * 4.7 - np.cos(w_xfull[None, :] * 15.0 - t * 1.4))
                ).astype(np.float32)
                fresnel_mod = (0.86 + 0.21 * crest)[:, :, None]

                wat_view = frame[Y_HORIZON:]
                wat_view[:] = w_base + refl_full * w_gain * fresnel_mod
                # Subtle hazy mist glow along horizon seam
                mist_col = np.array([
                    0.095 + 0.04 * chorus_mix,
                    0.088 + 0.02 * mid,
                    0.145 + 0.03 * chorus_mix,
                ], dtype=np.float32)
                wat_view += w_mist * mist_col

                # --- E. Distant Background Water-Taxi (Right -> Left) ---
                db_x = 930.0 - 19.5 * t
                db_y = Y_HORIZON + 11.0 + 0.8 * math.sin(t * 2.1)
                if -70.0 < db_x < W + 20.0:
                    # Subtle faint reflection beneath distant boat
                    blit_add(frame, d_boat_glow, db_x + 16, db_y - 2, gain=0.45)
                    blit_alpha(frame, d_boat_pm, d_boat_a, db_x, db_y - 19, opacity=0.82)

                # --- F. Hero Passing Harbor Ferry (Left -> Right, Crossing Moon at Climax) ---
                ferry_x = -88.0 + (t / DURATION) * 1140.0
                ferry_bob = 2.0 * math.sin(t * 1.75) + 0.6 * math.sin(t * 3.1 + 0.8)
                ferry_water_y = 482.0 + ferry_bob
                ferry_top_y = ferry_water_y - f_wl

                # 1) Ferry rippled reflection in harbor channel water
                for rr in range(f_refl_h):
                    dy = int(round(ferry_water_y + rr))
                    if dy < Y_HORIZON or dy >= H:
                        continue
                    amp_r = 1.4 + 0.14 * rr
                    sh_x = int(round(
                        amp_r * (
                            0.65 * math.sin(rr * 0.30 - t * 4.5)
                            + 0.35 * math.sin(rr * 0.62 + t * 6.4 + ferry_x * 0.02)
                        )
                    ))
                    rfade = 0.56 * math.exp(-rr / 50.0) * (0.78 + 0.22 * math.sin(rr * 0.68 - t * 5.2))
                    ix = int(round(ferry_x)) + sh_x
                    dx0 = 0 if ix < 0 else ix
                    dx1 = W if ix + f_w > W else ix + f_w
                    if dx0 >= dx1:
                        continue
                    sx0 = dx0 - ix
                    sx1 = sx0 + (dx1 - dx0)
                    a_row = f_ral[rr, sx0:sx1] * np.float32(rfade)
                    row_dst = frame[dy, dx0:dx1]
                    row_dst *= 1.0 - a_row
                    row_dst += f_rpm[rr, sx0:sx1] * np.float32(rfade)

                # 2) Trailing translucent ferry steam/vapor puffs from angled smokestack
                fun_x = ferry_x + ferry["funnel_xy"][0]
                fun_y = ferry_top_y + ferry["funnel_xy"][1]
                for pi in range(12):
                    age = (t * 0.85 + pi / 12.0) % 1.0
                    px = fun_x - age * 78.0 - 8.0 * math.sin(age * 5.0 + t * 2.0)
                    py = fun_y - age * 36.0 - 4.0 * math.sin(age * 4.0)
                    pg = 0.13 * math.sin(math.pi * age) * ((1.0 - age) ** 0.7)
                    blit_add(frame, steam_sprite, px - 19, py - 19, gain=pg)

                # 3) Bow warm headlight volumetric mist cone (behind rain so rain catches light)
                bow_x = ferry_x + ferry["bow_lamp_xy"][0]
                bow_y = ferry_top_y + ferry["bow_lamp_xy"][1]
                blit_add(frame, f_beam, bow_x - 4, bow_y - 44, gain=0.68 + 0.12 * mid)

                # 4) Crisp ferry silhouette + breathing warm cabin bloom + nautical nav beacons
                blit_alpha(frame, f_pm, f_al, ferry_x, ferry_top_y, opacity=1.0)
                blit_add(frame, f_glow, ferry_x, ferry_top_y, gain=0.72 + 0.18 * mid + 0.08 * kp)

                mast_pulse = 0.35 + 0.65 * (max(0.0, math.sin(2.0 * math.pi * t / 1.5)) ** 5)
                mx_f = ferry_x + ferry["mast_xy"][0]
                my_f = ferry_top_y + ferry["mast_xy"][1]
                blit_add(frame, glow_mast, mx_f - 16, my_f - 16, gain=mast_pulse)
                blit_add(frame, glow_starboard, ferry_x + ferry["starboard_xy"][0] - 12,
                         ferry_top_y + ferry["starboard_xy"][1] - 12, gain=0.88)
                blit_add(frame, glow_aft, ferry_x + ferry["aft_xy"][0] - 11,
                         ferry_top_y + ferry["aft_xy"][1] - 11, gain=0.75)
                blit_add(frame, glow_bow, bow_x - 17, bow_y - 17, gain=0.85)

                # --- G. Additive FX Overlay: Ferry Wake, Water Rain Ripples & Neon Rain ---
                fx_img = Image.new("RGB", (W, H), (0, 0, 0))
                dfx = ImageDraw.Draw(fx_img)

                # Ferry V-shaped shimmering water wake trailing astern
                stern_x = ferry_x + 42.0
                for wi in range(28):
                    wu = wi / 27.0
                    wx = stern_x - wu * 270.0
                    if wx < -20 or wx > W + 10:
                        continue
                    spread_y = 2.0 + wu * 18.0
                    wv = (1.0 - wu) ** 1.45 * (0.42 + 0.22 * math.sin(wu * 22.0 - t * 6.5))
                    seg_len = 8.0 + wu * 14.0
                    wc = rgb_u8(168 * wv, 224 * wv, 250 * wv)
                    wc_warm = rgb_u8(230 * wv * 0.7, 196 * wv * 0.7, 152 * wv * 0.7)
                    wy_mid = ferry_water_y + 1.5 * math.sin(wu * 12.0 - t * 5.0)
                    dfx.line([(wx - seg_len, wy_mid), (wx, wy_mid)], fill=wc_warm, width=1)
                    dfx.line([(wx - seg_len * 0.85, wy_mid + spread_y), (wx, wy_mid + spread_y * 0.92)], fill=wc, width=1)
                    if wy_mid - spread_y * 0.45 > Y_HORIZON + 2:
                        dfx.line([(wx - seg_len * 0.7, wy_mid - spread_y * 0.45),
                                  (wx, wy_mid - spread_y * 0.40)], fill=rgb_u8(120 * wv, 185 * wv, 225 * wv), width=1)
                # Subtle bow splash highlight
                bx_s = ferry_x + 278.0
                if 0 < bx_s < W:
                    dfx.line([(bx_s - 18, ferry_water_y + 1), (bx_s + 4, ferry_water_y)], fill=(175, 228, 250), width=2)

                # Expanding perspective elliptical raindrop ripples on harbor water
                for ri in range(n_ripples):
                    u = ((t + rip_ph[ri]) % rip_per[ri]) / rip_per[ri]
                    rx = rip_rmax[ri] * ease_out_cubic(u)
                    ry = rx * 0.22
                    if rx >= 1.2 and ry >= 0.6:
                        ra = math.sin(math.pi * u) * (1.0 - u) * 0.44
                        rc = rgb_u8(135 * ra, 212 * ra, 250 * ra)
                        cx_r, cy_r = float(rip_x[ri]), float(rip_y[ri])
                        dfx.ellipse([cx_r - rx, cy_r - ry, cx_r + rx, cy_r + ry], outline=rc, width=1)

                # Multi-depth diagonal neon rain streaks
                draw_rain_layer(dfx, rain_far, t, chorus_mix, high, bow_x, bow_y, width=1)
                draw_rain_layer(dfx, rain_mid, t, chorus_mix, high, bow_x, bow_y, width=1)
                draw_rain_layer(dfx, rain_near, t, chorus_mix, high, bow_x, bow_y, width=2)

                fx_arr = np.frombuffer(fx_img.tobytes(), dtype=np.uint8).reshape(H, W, 3)
                frame += fx_arr.astype(np.float32) * np.float32(1.0 / 255.0)

                # Soft drifting lens bokeh orbs
                for bi in range(n_bokeh):
                    bx = (bk_x0[bi] + bk_vx[bi] * t + 60.0) % (W + 120.0) - 60.0
                    by = (bk_y0[bi] + bk_vy[bi] * t + 60.0) % (H + 120.0) - 60.0
                    sp_bk = bokeh_sprites[bk_si[bi]]
                    b_gain = bk_alpha[bi] * (0.72 + 0.35 * math.sin(t * 1.4 + bk_ph[bi])) * (1.0 + 0.48 * chorus_mix + 0.22 * bass)
                    blit_add(frame, sp_bk, bx - sp_bk.shape[1] * 0.5, by - sp_bk.shape[0] * 0.5, gain=b_gain)

                # Subtle lower-third contrast veil so Chinese lyrics stay crystal clear
                wat_view *= (1.0 - w_veil)

                # --- H. Opening Kinetic Title Card (0.65s - 5.80s) ---
                if 0.65 <= t <= 5.85:
                    card_in = smoothstep(0.65, 1.35, t)
                    card_out = 1.0 - smoothstep(4.85, 5.75, t)
                    card_op = card_in * card_out
                    float_y = (1.0 - ease_out_cubic(card_out)) * -10.0

                    # Soft dark elliptical haze behind title card
                    blit_alpha(frame, title_veil_pm, title_veil_a, W * 0.5 - 360, 444, opacity=card_op * 0.92)

                    # Top tag + expanding flanking hairlines
                    tg = typo["title_tag"]
                    tg_y = 468.0 + (1.0 - ease_out_cubic(card_in)) * 10.0 + float_y
                    blit_add(frame, tg["glow"], (W - tg["w"]) * 0.5, tg_y, gain=card_op * 0.45)
                    blit_alpha(frame, tg["pm"], tg["alpha"], (W - tg["w"]) * 0.5, tg_y, opacity=card_op)

                    rule_len = int(round(78.0 * ease_out_cubic(smoothstep(0.95, 1.85, t)) * card_out))
                    if rule_len > 2:
                        ry = int(round(tg_y + tg["h"] * 0.5))
                        half_tag = int(round((tg["ink_x1"] - tg["ink_x0"]) * 0.5 + 16))
                        if 0 <= ry < H:
                            rc_arr = np.array([0.42, 0.86, 1.0], dtype=np.float32) * np.float32(card_op * 0.65)
                            frame[ry, max(0, W // 2 - half_tag - rule_len) : max(0, W // 2 - half_tag)] += rc_arr
                            frame[ry, min(W, W // 2 + half_tag) : min(W, W // 2 + half_tag + rule_len)] += rc_arr

                    # Staggered kinetic rise for "夜  航  电  台"
                    tchars = typo["title_chars"]
                    spacing = 92.0
                    start_cx = W * 0.5 - 1.5 * spacing
                    sheen_x = W * 0.5 - 240.0 + smoothstep(2.2, 3.8, t) * 480.0
                    for ci, csp in enumerate(tchars):
                        c_in = smoothstep(0.85 + ci * 0.14, 1.55 + ci * 0.14, t)
                        c_op = c_in * card_out
                        if c_op <= 1e-3:
                            continue
                        cx_c = start_cx + ci * spacing
                        cy_c = 502.0 + (1.0 - ease_out_cubic(c_in)) * 20.0 + float_y
                        sheen = math.exp(-((cx_c - sheen_x) / 68.0) ** 2) * 0.55
                        blit_add(frame, csp["glow"], cx_c - csp["w"] * 0.5, cy_c, gain=c_op * (0.42 + 0.18 * mid + sheen))
                        blit_alpha(frame, csp["pm"], csp["alpha"], cx_c - csp["w"] * 0.5, cy_c, opacity=c_op)

                    # English subtitle & album caption
                    ten = typo["title_en"]
                    en_in = smoothstep(1.45, 2.25, t) * card_out
                    ey = 592.0 + (1.0 - ease_out_cubic(smoothstep(1.45, 2.25, t))) * 8.0 + float_y
                    blit_add(frame, ten["glow"], (W - ten["w"]) * 0.5, ey, gain=en_in * 0.35)
                    blit_alpha(frame, ten["pm"], ten["alpha"], (W - ten["w"]) * 0.5, ey, opacity=en_in)

                    tcap = typo["title_cap"]
                    cap_in = smoothstep(1.85, 2.65, t) * card_out
                    blit_alpha(frame, tcap["pm"], tcap["alpha"], (W - tcap["w"]) * 0.5, 624.0 + float_y, opacity=cap_in * 0.88)

                # --- I. Beat-Synchronized Poetic Chinese Lyric Subtitles (6.0s - 27.3s) ---
                for lyr in typo["lyrics"]:
                    t0 = float(lyr["t0"])
                    t1 = float(lyr["t1"])
                    if t < t0 - 0.12 or t > t1 + 0.28:
                        continue
                    fade_in = smoothstep(t0 - 0.08, t0 + 0.30, t)
                    fade_out = 1.0 - smoothstep(t1 - 0.32, t1 + 0.14, t)
                    op = fade_in * fade_out
                    if op <= 1e-3:
                        continue

                    slide_in = (1.0 - ease_out_cubic(fade_in)) * 13.0
                    slide_out = (1.0 - ease_in_out_sine(fade_out)) * -7.0
                    y_off = slide_in + slide_out
                    is_ch = bool(lyr["is_chorus"])

                    # Small section badge + flanked delicate line
                    tsp = lyr["tag"]
                    tx_pos = (W - tsp["w"]) * 0.5
                    ty_pos = 564.0 + y_off * 0.6
                    blit_alpha(frame, tsp["pm"], tsp["alpha"], tx_pos, ty_pos, opacity=op * 0.92)
                    rlen = int(round(32.0 * fade_in * fade_out))
                    if rlen > 1:
                        rly = int(round(ty_pos + tsp["h"] * 0.5))
                        htw = int(round((tsp["ink_x1"] - tsp["ink_x0"]) * 0.5 + 10))
                        if 0 <= rly < H:
                            lc = np.array([1.0, 0.56, 0.74] if is_ch else [0.46, 0.88, 1.0], dtype=np.float32) * np.float32(op * 0.55)
                            frame[rly, W // 2 - htw - rlen : W // 2 - htw] += lc
                            frame[rly, W // 2 + htw : W // 2 + htw + rlen] += lc

                    # Main Chinese lyric with smooth left-to-right karaoke luminescence sweep
                    bsp = lyr["base"]
                    lsp = lyr["lit"]
                    lx_pos = (W - bsp["w"]) * 0.5
                    ly_pos = 579.0 + y_off

                    blit_alpha(frame, bsp["pm"], bsp["alpha"], lx_pos, ly_pos, opacity=op)

                    prog = clamp((t - (t0 + 0.08)) / max(0.25, (t1 - t0 - 0.42)), 0.0, 1.0)
                    ink0 = float(lsp["ink_x0"])
                    ink1 = float(lsp["ink_x1"])
                    sweep_x = ink0 - 18.0 + (ink1 - ink0 + 36.0) * prog
                    xs_1d = lyr["xs"]
                    mask = np.clip((sweep_x - xs_1d + 24.0) / 48.0, 0.0, 1.0)
                    mask = mask * mask * (3.0 - 2.0 * mask)
                    wave_glint = np.exp(-((xs_1d - sweep_x) / 26.0) ** 2).astype(np.float32)

                    lit_pm = lsp["pm"] * mask
                    lit_al = lsp["alpha"] * mask
                    blit_alpha(frame, lit_pm, lit_al, lx_pos, ly_pos, opacity=op * 0.96)

                    glow_amp = op * (0.36 + 0.28 * kp + 0.18 * sp + (0.16 if is_ch else 0.0))
                    glow_masked = lsp["glow"] * (mask * np.float32(glow_amp) + wave_glint * np.float32(op * 0.46))
                    blit_add(frame, glow_masked, lx_pos, ly_pos, gain=1.0)

                    # Subtle English translation subtitle beneath
                    esp = lyr["en"]
                    blit_alpha(frame, esp["pm"], esp["alpha"], (W - esp["w"]) * 0.5, 642.0 + y_off * 0.85, opacity=op * 0.86)

                # --- J. Closing Sign-Off Card (27.15s - 29.85s) ---
                if t >= 27.15:
                    o_in = smoothstep(27.15, 27.95, t)
                    o_op = o_in * (1.0 - smoothstep(28.9, 29.85, t))
                    if o_op > 1e-3:
                        oy = (1.0 - ease_out_cubic(o_in)) * 12.0
                        oz = typo["out_zh"]
                        oe = typo["out_en"]
                        blit_add(frame, oz["glow"], (W - oz["w"]) * 0.5, 558.0 + oy, gain=o_op * 0.52)
                        blit_alpha(frame, oz["pm"], oz["alpha"], (W - oz["w"]) * 0.5, 558.0 + oy, opacity=o_op)
                        blit_alpha(frame, oe["pm"], oe["alpha"], (W - oe["w"]) * 0.5, 634.0 + oy, opacity=o_op * 0.84)

                # --- K. Minimal Editorial Midnight FM Radio HUD ---
                hud_op = 0.88 * smoothstep(0.2, 1.2, t)
                blit_alpha(frame, hud["pm"], hud["alpha"], 0, 0, opacity=hud_op)

                # Blinking soft coral LIVE/ON-AIR dot (top-left)
                rec_on = 0.42 + 0.58 * (0.5 + 0.5 * math.sin(t * math.pi * 2.0 / BEAT_SEC))
                blit_add(frame, glow_rec, hud["margin"] - 1, hud["top_y"] - 2, gain=rec_on * hud_op)

                # Cached second-accurate timecode (top-right)
                sec_i = min(int(DURATION), int(math.floor(t)))
                tc_sp = hud["timecodes"][sec_i]
                blit_alpha(frame, tc_sp["pm"], tc_sp["alpha"],
                           W - hud["margin"] - tc_sp["w"] - 32, hud["top_y"] - 3, opacity=hud_op)

                # Tiny live 5-bar stereo level meter (far top-right)
                mb = mini_all[f]
                mx0 = W - hud["margin"] - 22
                my_base = hud["top_y"] + 12
                for bi in range(5):
                    bh = max(2, int(round(float(mb[bi]) * 13.0)))
                    bx_m = mx0 + bi * 5
                    mc = np.array([0.48, 0.90, 1.0] if bi < 3 else [1.0, 0.56, 0.76], dtype=np.float32) * np.float32(hud_op * 0.9)
                    frame[my_base - bh : my_base, bx_m : bx_m + 3] = (
                        frame[my_base - bh : my_base, bx_m : bx_m + 3] * np.float32(0.25) + mc
                    )

                # Bottom glowing progress bar fill + traveling playhead dot
                p_frac = t / DURATION
                px_end = int(round(hud["margin"] + hud["bar_w"] * p_frac))
                by_p = hud["bot_y"]
                if px_end > hud["margin"]:
                    p_col = np.array([0.48 + 0.35 * chorus_mix, 0.88 - 0.14 * chorus_mix, 1.0], dtype=np.float32) * np.float32(hud_op * 0.85)
                    frame[by_p - 1 : by_p + 1, hud["margin"] : px_end] += p_col
                blit_add(frame, glow_dot, px_end - 10, by_p - 10, gain=hud_op * 0.95)

                # --- L. Filmic Post-Processing: Vignette, Grain, Micro-Chroma & Master Fade ---
                # Subtle chromatic aberration micro-shift on strong kick transients
                if kp > 0.62 and t >= 6.0:
                    shift = 2 if (chorus_mix > 0.5 and kp > 0.82) else 1
                    frame[:, shift:, 0] = 0.65 * frame[:, shift:, 0] + 0.35 * frame[:, :-shift, 0]
                    frame[:, :-shift, 2] = 0.65 * frame[:, :-shift, 2] + 0.35 * frame[:, shift:, 2]

                # Gentle filmic highlight rolloff (prevents harsh flat neon clipping)
                frame *= vignette
                hi_m = frame > 0.82
                if np.any(hi_m):
                    frame[hi_m] = 0.82 + 0.18 * np.tanh((frame[hi_m] - 0.82) * 2.6)

                # Fast organic film grain via pseudo-random slice offset
                gy = (f * 37) % grain_pad
                gx = (f * 53) % grain_pad
                frame += grain_sheet[gy : gy + H, gx : gx + W, None]

                if master_fade < 0.9999:
                    frame *= np.float32(master_fade)

                np.clip(frame, 0.0, 1.0, out=frame)
                out_u8 = (frame * np.float32(255.0)).astype(np.uint8)
                proc.stdin.write(out_u8.tobytes())

                if (f + 1) % 90 == 0 or f == N_FRAMES - 1:
                    el = time.perf_counter() - t_r0
                    fps_eff = (f + 1) / max(el, 1e-4)
                    pct = 100.0 * (f + 1) / N_FRAMES
                    print(f"      Frame {f + 1:3d}/{N_FRAMES} ({pct:5.1f}%) | "
                          f"elapsed {el:5.1f}s | {fps_eff:5.1f} fps", flush=True)
        finally:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            rc = proc.wait()

        if rc != 0:
            raise RuntimeError(f"ffmpeg exited with non-zero status {rc}")

    if not output_path.is_file():
        raise RuntimeError(f"Expected output video not found at {output_path}")

    size_mb = output_path.stat().st_size / (1024.0 * 1024.0)
    total_s = time.perf_counter() - t_start
    print(f"Done! Saved {output_path} ({size_mb:.2f} MB) in {total_s:.1f}s.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
