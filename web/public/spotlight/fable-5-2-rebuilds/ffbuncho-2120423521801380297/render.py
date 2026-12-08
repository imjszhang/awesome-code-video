#!/usr/bin/env python3
"""
Fable 5.2 Motion Graphics Engine & Showcase Renderer
====================================================
Cohesive single-file deliverable honoring:
  1. A reusable procedural motion-graphics engine ("Fable 5.2 Engine"):
     - Color & palette interpolation system
     - Easing library, cubic Bézier solver, analytical spring physics, keyframe tracks
     - macOS CJK font registry & kinetic typography (masked reveal, staggered spring,
       vertical Japanese tategaki, glitch/decode, outlined editorial echo)
     - 2D camera rig & high-speed Pillow/NumPy compositing canvas
     - Vectorized 3D/4D projection engine (icosahedron, torus, faceted crystal,
       4D hypercube/tesseract, audio-reactive neon terrain)
     - Quarter-resolution procedural NumPy shaders (aurora, warp tunnel, contours, prism)
     - Deterministic particle fields, silk flow ribbons, shockwave rings, broadcast HUD
     - Non-linear scene transitions (slice wipe, zoom punch, hex iris, glitch cut,
       curtain slam, radial flash)
     - Optical post-processing pipeline (quarter-res dual bloom, chromatic aberration,
       vignette, scanlines, animated film grain, anamorphic cinema letterbox)
     - Vectorized stereo procedural synthesizer (128 BPM electronic-cinematic score)
       with sample-accurate batched FFT audio-reactive telemetry
  2. Full 125.0-second (3750 frames @ 1280x720, 30 fps) showcase video:
     "Fable 5.2 の本気" (8 acts, 64 musical bars + 5s finale tail)
     saved beside this script at Path(__file__).resolve().parent / "output.mp4".

Dependencies: Python 3.9+ stdlib, Pillow (PIL), NumPy, and ffmpeg.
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Global Render & Compatibility Constants
# ---------------------------------------------------------------------------

WIDTH = 1280
HEIGHT = 720
FPS = 30
DURATION = 125.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 3750 frames

SAMPLE_RATE = 44100
BPM = 128.0
BEAT_SEC = 60.0 / BPM          # 0.46875 s
BAR_SEC = BEAT_SEC * 4.0       # 1.875 s  (64 bars = 120.0s exact + 5.0s tail = 125.0s)
STEP16_SEC = BEAT_SEC / 4.0    # 0.1171875 s

SHADER_W = 320
SHADER_H = 180

_RESAMPLE = getattr(Image, "Resampling", Image)
RESAMPLE_BILINEAR = _RESAMPLE.BILINEAR
RESAMPLE_BICUBIC = _RESAMPLE.BICUBIC
RESAMPLE_LANCZOS = _RESAMPLE.LANCZOS

CJK_FONT_PATHS: Tuple[str, ...] = (
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/AquaKana.ttc",
)

MONO_FONT_PATHS: Tuple[str, ...] = (
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/AquaKana.ttc",
)

RGB = Tuple[int, int, int]
RGBA = Tuple[int, int, int, int]


# ===========================================================================
# 1. Math, Color & Safe Geometry Utilities
# ===========================================================================

def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def inv_lerp(a: float, b: float, x: float) -> float:
    if abs(b - a) < 1e-9:
        return 0.0
    return clamp((x - a) / (b - a), 0.0, 1.0)


def remap(x: float, a0: float, a1: float, b0: float, b1: float, do_clamp: bool = True) -> float:
    t = inv_lerp(a0, a1, x) if do_clamp else ((x - a0) / (a1 - a0) if abs(a1 - a0) > 1e-9 else 0.0)
    return lerp(b0, b1, t)


def rgb_int(c: Sequence[float]) -> RGB:
    return (
        int(clamp(round(c[0]), 0, 255)),
        int(clamp(round(c[1]), 0, 255)),
        int(clamp(round(c[2]), 0, 255)),
    )


def rgba_int(c: Sequence[float], alpha: float = 1.0) -> RGBA:
    a = int(clamp(round(alpha * 255.0), 0, 255)) if alpha <= 1.0 else int(clamp(round(alpha), 0, 255))
    return (
        int(clamp(round(c[0]), 0, 255)),
        int(clamp(round(c[1]), 0, 255)),
        int(clamp(round(c[2]), 0, 255)),
        a,
    )


def lerp_color(c0: RGB, c1: RGB, t: float) -> RGB:
    u = clamp(t, 0.0, 1.0)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * u)),
        int(round(c0[1] + (c1[1] - c0[1]) * u)),
        int(round(c0[2] + (c1[2] - c0[2]) * u)),
    )


def scale_color(c: RGB, factor: float) -> RGB:
    return (
        int(clamp(round(c[0] * factor), 0, 255)),
        int(clamp(round(c[1] * factor), 0, 255)),
        int(clamp(round(c[2] * factor), 0, 255)),
    )


def hsv_to_rgb255(h: float, s: float, v: float) -> RGB:
    h = h % 1.0
    s = clamp(s, 0.0, 1.0)
    v = clamp(v, 0.0, 1.0)
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    m = i % 6
    if m == 0:
        r, g, b = v, t, p
    elif m == 1:
        r, g, b = q, v, p
    elif m == 2:
        r, g, b = p, v, t
    elif m == 3:
        r, g, b = p, q, v
    elif m == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return (int(r * 255.0), int(g * 255.0), int(b * 255.0))


@dataclass
class Palette:
    bg: RGB
    bg_alt: RGB
    primary: RGB
    secondary: RGB
    accent: RGB
    text: RGB = (246, 249, 255)
    muted: RGB = (145, 162, 190)


PALETTES: Dict[str, Palette] = {
    "boot": Palette(
        bg=(5, 8, 16), bg_alt=(12, 20, 38),
        primary=(0, 240, 255), secondary=(68, 118, 255), accent=(255, 42, 95),
    ),
    "tokyo": Palette(
        bg=(7, 9, 20), bg_alt=(18, 16, 40),
        primary=(0, 242, 255), secondary=(255, 46, 84), accent=(255, 208, 48),
    ),
    "architect": Palette(
        bg=(6, 10, 24), bg_alt=(14, 24, 56),
        primary=(0, 238, 255), secondary=(82, 113, 255), accent=(255, 194, 52),
    ),
    "telemetry": Palette(
        bg=(4, 12, 18), bg_alt=(10, 28, 36),
        primary=(0, 255, 178), secondary=(178, 102, 255), accent=(210, 255, 48),
    ),
    "calm": Palette(
        bg=(10, 8, 22), bg_alt=(30, 14, 34),
        primary=(255, 208, 108), secondary=(255, 72, 118), accent=(120, 225, 255),
    ),
    "overdrive": Palette(
        bg=(10, 5, 20), bg_alt=(36, 8, 48),
        primary=(255, 24, 138), secondary=(0, 245, 255), accent=(255, 226, 48),
    ),
    "editorial": Palette(
        bg=(8, 10, 16), bg_alt=(22, 26, 38),
        primary=(0, 238, 255), secondary=(255, 56, 92), accent=(255, 204, 64),
    ),
    "finale": Palette(
        bg=(5, 8, 18), bg_alt=(16, 22, 46),
        primary=(255, 214, 122), secondary=(68, 232, 255), accent=(255, 92, 138),
    ),
}


def safe_rect(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    fill: Optional[Any] = None,
    outline: Optional[Any] = None,
    width: int = 1,
) -> None:
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if x1 - x0 < 0.5 or y1 - y0 < 0.5:
        return
    draw.rectangle((x0, y0, x1, y1), fill=fill, outline=outline, width=max(1, int(width)))


def safe_rounded_rect(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill: Optional[Any] = None,
    outline: Optional[Any] = None,
    width: int = 1,
) -> None:
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    w = x1 - x0
    h = y1 - y0
    if w < 1.0 or h < 1.0:
        return
    r = max(0.0, min(radius, w * 0.49, h * 0.49))
    draw.rounded_rectangle((x0, y0, x1, y1), radius=r, fill=fill, outline=outline, width=max(1, int(width)))


def safe_ellipse(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    fill: Optional[Any] = None,
    outline: Optional[Any] = None,
    width: int = 1,
) -> None:
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if x1 - x0 < 0.5 or y1 - y0 < 0.5:
        return
    draw.ellipse((x0, y0, x1, y1), fill=fill, outline=outline, width=max(1, int(width)))


def safe_arc(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    start: float,
    end: float,
    fill: Any,
    width: int = 2,
) -> None:
    if not (math.isfinite(x0) and math.isfinite(y0) and math.isfinite(x1) and math.isfinite(y1)):
        return
    if x1 <= x0 + 1.0 or y1 <= y0 + 1.0:
        return
    draw.arc((x0, y0, x1, y1), start=start, end=end, fill=fill, width=max(1, int(width)))


def safe_line(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    fill: Any,
    width: int = 1,
) -> None:
    if len(pts) < 2:
        return
    clean = [(float(p[0]), float(p[1])) for p in pts if math.isfinite(p[0]) and math.isfinite(p[1])]
    if len(clean) < 2:
        return
    draw.line(clean, fill=fill, width=max(1, int(round(width))))


def safe_polygon(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[Tuple[float, float]],
    fill: Optional[Any] = None,
    outline: Optional[Any] = None,
) -> None:
    if len(pts) < 3:
        return
    clean = [(float(p[0]), float(p[1])) for p in pts if math.isfinite(p[0]) and math.isfinite(p[1])]
    if len(clean) < 3:
        return
    draw.polygon(clean, fill=fill, outline=outline)


def regular_polygon_pts(cx: float, cy: float, radius: float, sides: int, rot_deg: float = 0.0) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    base = math.radians(rot_deg)
    step = (2.0 * math.pi) / max(3, sides)
    for i in range(sides):
        ang = base + i * step
        pts.append((cx + math.cos(ang) * radius, cy + math.sin(ang) * radius))
    return pts


# ===========================================================================
# 2. Easing, Cubic Bézier, Analytical Spring Physics & Keyframe Tracks
# ===========================================================================

class CubicBezier:
    """Analytical cubic Bézier timing curve matching CSS/AE motion graphs."""

    def __init__(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.x1, self.y1, self.x2, self.y2 = x1, y1, x2, y2
        self.cx = 3.0 * x1
        self.bx = 3.0 * (x2 - x1) - self.cx
        self.ax = 1.0 - self.cx - self.bx
        self.cy = 3.0 * y1
        self.by = 3.0 * (y2 - y1) - self.cy
        self.ay = 1.0 - self.cy - self.by

    def _sample_x(self, u: float) -> float:
        return ((self.ax * u + self.bx) * u + self.cx) * u

    def _sample_dx(self, u: float) -> float:
        return (3.0 * self.ax * u + 2.0 * self.bx) * u + self.cx

    def _sample_y(self, u: float) -> float:
        return ((self.ay * u + self.by) * u + self.cy) * u

    def __call__(self, x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        u = x
        for _ in range(6):
            dx = self._sample_dx(u)
            if abs(dx) < 1e-6:
                break
            err = self._sample_x(u) - x
            if abs(err) < 1e-6:
                return self._sample_y(u)
            u = clamp(u - err / dx, 0.0, 1.0)
        lo, hi = 0.0, 1.0
        for _ in range(12):
            mid = 0.5 * (lo + hi)
            if self._sample_x(mid) < x:
                lo = mid
            else:
                hi = mid
        return self._sample_y(0.5 * (lo + hi))


class Easing:
    """Studio-grade easing curve library."""

    snap_out = CubicBezier(0.16, 1.0, 0.30, 1.0)
    dramatic = CubicBezier(0.76, 0.0, 0.24, 1.0)
    editorial = CubicBezier(0.22, 1.0, 0.36, 1.0)
    whip = CubicBezier(0.86, 0.0, 0.07, 1.0)

    @staticmethod
    def linear(t: float) -> float:
        return clamp(t)

    @staticmethod
    def in_quad(t: float) -> float:
        t = clamp(t)
        return t * t

    @staticmethod
    def out_quad(t: float) -> float:
        t = clamp(t)
        return 1.0 - (1.0 - t) ** 2

    @staticmethod
    def in_out_quad(t: float) -> float:
        t = clamp(t)
        return 2.0 * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 2) * 0.5

    @staticmethod
    def in_cubic(t: float) -> float:
        t = clamp(t)
        return t * t * t

    @staticmethod
    def out_cubic(t: float) -> float:
        t = clamp(t)
        return 1.0 - (1.0 - t) ** 3

    @staticmethod
    def in_out_cubic(t: float) -> float:
        t = clamp(t)
        return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5

    @staticmethod
    def out_quart(t: float) -> float:
        t = clamp(t)
        return 1.0 - (1.0 - t) ** 4

    @staticmethod
    def out_quint(t: float) -> float:
        t = clamp(t)
        return 1.0 - (1.0 - t) ** 5

    @staticmethod
    def in_out_quint(t: float) -> float:
        t = clamp(t)
        return 16.0 * (t ** 5) if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 5) * 0.5

    @staticmethod
    def in_expo(t: float) -> float:
        t = clamp(t)
        return 0.0 if t <= 0.0 else (2.0 ** (10.0 * t - 10.0))

    @staticmethod
    def out_expo(t: float) -> float:
        t = clamp(t)
        return 1.0 if t >= 1.0 else 1.0 - (2.0 ** (-10.0 * t))

    @staticmethod
    def in_out_expo(t: float) -> float:
        t = clamp(t)
        if t <= 0.0:
            return 0.0
        if t >= 1.0:
            return 1.0
        if t < 0.5:
            return (2.0 ** (20.0 * t - 10.0)) * 0.5
        return (2.0 - 2.0 ** (-20.0 * t + 10.0)) * 0.5

    @staticmethod
    def in_sine(t: float) -> float:
        t = clamp(t)
        return 1.0 - math.cos((t * math.pi) * 0.5)

    @staticmethod
    def out_sine(t: float) -> float:
        t = clamp(t)
        return math.sin((t * math.pi) * 0.5)

    @staticmethod
    def in_out_sine(t: float) -> float:
        t = clamp(t)
        return -(math.cos(math.pi * t) - 1.0) * 0.5

    @staticmethod
    def out_back(t: float, overshoot: float = 1.70158) -> float:
        t = clamp(t)
        c3 = overshoot + 1.0
        return 1.0 + c3 * ((t - 1.0) ** 3) + overshoot * ((t - 1.0) ** 2)

    @staticmethod
    def in_back(t: float, overshoot: float = 1.70158) -> float:
        t = clamp(t)
        c3 = overshoot + 1.0
        return c3 * t * t * t - overshoot * t * t

    @staticmethod
    def out_elastic(t: float) -> float:
        t = clamp(t)
        if t <= 0.0:
            return 0.0
        if t >= 1.0:
            return 1.0
        c4 = (2.0 * math.pi) / 3.0
        return (2.0 ** (-10.0 * t)) * math.sin((t * 10.0 - 0.75) * c4) + 1.0

    @staticmethod
    def smoothstep(t: float) -> float:
        t = clamp(t)
        return t * t * (3.0 - 2.0 * t)

    @staticmethod
    def smootherstep(t: float) -> float:
        t = clamp(t)
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


@dataclass
class Spring:
    """Seek-safe closed-form damped harmonic oscillator (0 -> 1)."""
    stiffness: float = 240.0
    damping: float = 18.0
    mass: float = 1.0

    def evaluate(self, t: float) -> float:
        if t <= 0.0:
            return 0.0
        w0 = math.sqrt(self.stiffness / self.mass)
        zeta = self.damping / (2.0 * math.sqrt(self.stiffness * self.mass))
        if zeta < 0.999:
            wd = w0 * math.sqrt(1.0 - zeta * zeta)
            env = math.exp(-zeta * w0 * t)
            return 1.0 - env * (math.cos(wd * t) + (zeta * w0 / wd) * math.sin(wd * t))
        if zeta <= 1.001:
            env = math.exp(-w0 * t)
            return 1.0 - env * (1.0 + w0 * t)
        s = math.sqrt(zeta * zeta - 1.0)
        r1 = -w0 * (zeta - s)
        r2 = -w0 * (zeta + s)
        c1 = r2 / (r2 - r1)
        c2 = -r1 / (r2 - r1)
        return 1.0 - (c1 * math.exp(r1 * t) + c2 * math.exp(r2 * t))


SPRING_SNAPPY = Spring(stiffness=320.0, damping=20.0, mass=1.0)
SPRING_BOUNCY = Spring(stiffness=260.0, damping=14.0, mass=1.0)
SPRING_SILKY = Spring(stiffness=160.0, damping=22.0, mass=1.0)


@dataclass
class Keyframe:
    time: float
    value: Any
    ease: Callable[[float], float] = Easing.in_out_cubic


class KeyframeTrack:
    """Multi-keyframe interpolator supporting scalars and tuples/colors."""

    def __init__(self, keyframes: Sequence[Keyframe]) -> None:
        self.keyframes = sorted(keyframes, key=lambda k: k.time)

    def evaluate(self, t: float) -> Any:
        if not self.keyframes:
            return 0.0
        if t <= self.keyframes[0].time:
            return self.keyframes[0].value
        if t >= self.keyframes[-1].time:
            return self.keyframes[-1].value
        for i in range(len(self.keyframes) - 1):
            k0 = self.keyframes[i]
            k1 = self.keyframes[i + 1]
            if k0.time <= t <= k1.time:
                u = inv_lerp(k0.time, k1.time, t)
                e = k1.ease(u)
                if isinstance(k0.value, (tuple, list)):
                    return tuple(lerp(float(a), float(b), e) for a, b in zip(k0.value, k1.value))
                return lerp(float(k0.value), float(k1.value), e)
        return self.keyframes[-1].value


# ===========================================================================
# 3. Procedural Stereo Synthesizer & Audio-Reactive Telemetry
# ===========================================================================

def midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _mix_add(buf: np.ndarray, start: int, sig: np.ndarray) -> None:
    """Safely add mono or stereo signal into target buffer with clipping bounds."""
    n_buf = buf.shape[0]
    n_sig = sig.shape[0]
    s0 = max(0, start)
    s1 = min(n_buf, start + n_sig)
    if s1 <= s0:
        return
    src0 = s0 - start
    src1 = src0 + (s1 - s0)
    buf[s0:s1] += sig[src0:src1]


def _bandlimited_saw(t: np.ndarray, freq: float, max_harmonics: int = 8) -> np.ndarray:
    nyq = 0.44 * SAMPLE_RATE
    max_k = min(max_harmonics, max(1, int(nyq / max(freq, 20.0))))
    out = np.zeros_like(t, dtype=np.float32)
    w = np.float32(2.0 * math.pi * freq)
    for k in range(1, max_k + 1):
        out += np.sin(w * np.float32(k) * t) * np.float32(1.0 / k)
    return out * np.float32(0.58)


def _apply_pingpong_delay(
    stereo: np.ndarray,
    delay_sec: float,
    feedback: float = 0.36,
    mix: float = 0.28,
) -> np.ndarray:
    d = max(1, int(round(delay_sec * SAMPLE_RATE)))
    n = stereo.shape[0]
    out = stereo.copy()
    gain = np.float32(mix)
    fb = np.float32(feedback)
    for tap in range(1, 6):
        off = d * tap
        if off >= n:
            break
        if tap % 2 == 1:
            out[off:, 0] += stereo[:n - off, 1] * gain
            out[off:, 1] += stereo[:n - off, 0] * (gain * np.float32(0.55))
        else:
            out[off:, 0] += stereo[:n - off, 0] * (gain * np.float32(0.55))
            out[off:, 1] += stereo[:n - off, 1] * gain
        gain *= fb
    return out


@dataclass
class AudioTelemetry:
    """Sample-accurate per-frame audio features extracted from the rendered soundtrack."""
    rms: np.ndarray          # (TOTAL_FRAMES,)
    bass: np.ndarray         # (TOTAL_FRAMES,)
    mid: np.ndarray          # (TOTAL_FRAMES,)
    high: np.ndarray         # (TOTAL_FRAMES,)
    kick: np.ndarray         # (TOTAL_FRAMES,)
    snare: np.ndarray        # (TOTAL_FRAMES,)
    bands: np.ndarray        # (TOTAL_FRAMES, 32)
    waveform: np.ndarray     # (TOTAL_FRAMES, 64)
    beat_phase: np.ndarray   # (TOTAL_FRAMES,) 0..1 within each beat


class SynthEngine:
    """128 BPM procedural stereo soundtrack generator for 'Fable 5.2 の本気'."""

    def __init__(self, duration: float = DURATION, sample_rate: int = SAMPLE_RATE) -> None:
        self.duration = duration
        self.sr = sample_rate
        self.total_samples = int(round(duration * sample_rate))
        self.rng = np.random.default_rng(5202026)

    def _make_kick(self) -> np.ndarray:
        n = int(0.32 * self.sr)
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        freq = 44.0 + 135.0 * np.exp(-t / 0.024)
        phase = np.cumsum(2.0 * math.pi * freq / self.sr).astype(np.float32)
        body = np.sin(phase) * np.exp(-t / 0.135)
        click = np.sin(2.0 * math.pi * 2400.0 * t) * np.exp(-t / 0.0045) * 0.35
        env = np.minimum(1.0, t / 0.0018) * np.clip((0.32 - t) / 0.02, 0.0, 1.0)
        sig = np.tanh((body + click) * 1.55) * env
        return sig.astype(np.float32)

    def _make_snare(self) -> np.ndarray:
        n = int(0.28 * self.sr)
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        freq = 125.0 + 85.0 * np.exp(-t / 0.022)
        phase = np.cumsum(2.0 * math.pi * freq / self.sr).astype(np.float32)
        body = np.sin(phase) * np.exp(-t / 0.055) * 0.55
        # Crisp stereo noise with multi-tap clap envelope
        noise_l = self.rng.standard_normal(n).astype(np.float32)
        noise_r = self.rng.standard_normal(n).astype(np.float32)
        # Simple high-pass via 1st difference
        hp_l = np.diff(noise_l, prepend=0.0) * 0.65
        hp_r = np.diff(noise_r, prepend=0.0) * 0.65
        clap_env = (
            np.exp(-t / 0.011) * 0.7
            + np.where(t > 0.011, np.exp(-(t - 0.011) / 0.012), 0.0) * 0.6
            + np.where(t > 0.022, np.exp(-(t - 0.022) / 0.075), 0.0) * 0.9
        ).astype(np.float32)
        out = np.empty((n, 2), dtype=np.float32)
        out[:, 0] = np.tanh((body + hp_l * clap_env) * 1.25)
        out[:, 1] = np.tanh((body + hp_r * clap_env) * 1.25)
        fade = np.clip((0.28 - t) / 0.02, 0.0, 1.0)
        out *= fade[:, None]
        return out

    def _make_hat(self, open_hat: bool = False) -> np.ndarray:
        dur = 0.22 if open_hat else 0.048
        decay = 0.068 if open_hat else 0.014
        n = int(dur * self.sr)
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        raw = self.rng.standard_normal(n).astype(np.float32)
        # Double-differentiated metallic brightness
        hp = np.diff(np.diff(raw, prepend=0.0), prepend=0.0) * 0.28
        metal = (
            np.sin(2.0 * math.pi * 4120.0 * t)
            + np.sin(2.0 * math.pi * 6230.0 * t)
            + np.sin(2.0 * math.pi * 8410.0 * t)
        ) * 0.08
        env = np.minimum(1.0, t / 0.0012) * np.exp(-t / decay) * np.clip((dur - t) / 0.008, 0.0, 1.0)
        return ((hp + metal) * env).astype(np.float32)

    def _make_boom(self, dur: float = 2.4) -> np.ndarray:
        n = int(dur * self.sr)
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        freq = 30.0 + 75.0 * np.exp(-t / 0.14)
        phase = np.cumsum(2.0 * math.pi * freq / self.sr).astype(np.float32)
        sub = np.sin(phase) * np.exp(-t / 0.72)
        noise = self.rng.standard_normal(n).astype(np.float32)
        rumble = np.convolve(noise, np.ones(14, dtype=np.float32) / 14.0, mode="same")
        impact = rumble * np.exp(-t / 0.28) * 0.45
        env = np.minimum(1.0, t / 0.004) * np.clip((dur - t) / 0.12, 0.0, 1.0)
        mono = np.tanh((sub * 1.15 + impact) * 1.35) * env
        return np.stack([mono, mono * 0.98], axis=1).astype(np.float32)

    def _make_riser(self, dur: float) -> np.ndarray:
        n = int(dur * self.sr)
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        u = t / np.float32(dur)
        # Rising dual pitch saw + sweeping noise
        f1 = 110.0 * (2.0 ** (u * 3.1))
        f2 = f1 * 1.008
        p1 = np.cumsum(2.0 * math.pi * f1 / self.sr).astype(np.float32)
        p2 = np.cumsum(2.0 * math.pi * f2 / self.sr).astype(np.float32)
        saw_l = (np.sin(p1) + 0.45 * np.sin(2.0 * p1) + 0.25 * np.sin(3.0 * p1)) * 0.30
        saw_r = (np.sin(p2) + 0.45 * np.sin(2.0 * p2) + 0.25 * np.sin(3.0 * p2)) * 0.30
        nl = np.diff(self.rng.standard_normal(n).astype(np.float32), prepend=0.0) * 0.22
        nr = np.diff(self.rng.standard_normal(n).astype(np.float32), prepend=0.0) * 0.22
        env = (u ** 2.3) * np.clip((dur - t) / 0.025, 0.0, 1.0)
        # Tremolo pulse accelerating with u
        trem = 0.72 + 0.28 * np.sin(2.0 * math.pi * (4.0 + 16.0 * u * u) * t)
        out = np.empty((n, 2), dtype=np.float32)
        out[:, 0] = (saw_l + nl * (0.3 + 0.9 * u)) * env * trem
        out[:, 1] = (saw_r + nr * (0.3 + 0.9 * u)) * env * trem
        return out

    def _add_pad_chord(
        self,
        bus: np.ndarray,
        start_sec: float,
        dur_sec: float,
        midis: Sequence[int],
        gain: float = 0.22,
        harmonics: int = 6,
        attack: float = 0.28,
        release: float = 0.55,
    ) -> None:
        total_d = dur_sec + release
        n = int(round(total_d * self.sr))
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        env = np.minimum(1.0, t / max(0.01, attack)) * np.clip((total_d - t) / max(0.02, release), 0.0, 1.0)
        env = (env * env).astype(np.float32)
        l_acc = np.zeros(n, dtype=np.float32)
        r_acc = np.zeros(n, dtype=np.float32)
        per_note = np.float32(gain / max(1.0, math.sqrt(len(midis))))
        for idx, m in enumerate(midis):
            hz = midi_to_hz(m)
            det = 1.0042 if (idx % 2 == 0) else 0.9958
            s_l = _bandlimited_saw(t, hz * det, max_harmonics=harmonics)
            s_r = _bandlimited_saw(t, hz / det, max_harmonics=harmonics)
            l_acc += s_l * per_note
            r_acc += s_r * per_note
        stereo = np.stack([l_acc * env, r_acc * env], axis=1)
        _mix_add(bus, int(round(start_sec * self.sr)), stereo)

    def _add_bass_note(
        self,
        bus: np.ndarray,
        start_sec: float,
        dur_sec: float,
        midi: int,
        gain: float = 0.34,
        punch: float = 1.0,
    ) -> None:
        n = int(round((dur_sec + 0.04) * self.sr))
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        hz = midi_to_hz(midi)
        w = np.float32(2.0 * math.pi * hz)
        filt_env = np.exp(-t / (0.085 + 0.06 * punch)).astype(np.float32)
        sig = (
            np.sin(w * t) * 0.78
            + np.sin(2.0 * w * t) * (0.28 + 0.25 * filt_env)
            + np.sin(3.0 * w * t) * (0.12 + 0.22 * filt_env)
            + np.sin(4.0 * w * t) * (0.14 * filt_env)
        )
        amp = np.minimum(1.0, t / 0.004) * np.clip((dur_sec + 0.04 - t) / 0.04, 0.0, 1.0)
        mono = (np.tanh(sig * 1.25) * amp * np.float32(gain)).astype(np.float32)
        stereo = np.stack([mono, mono], axis=1)
        _mix_add(bus, int(round(start_sec * self.sr)), stereo)

    def _add_pluck_or_bell(
        self,
        bus: np.ndarray,
        start_sec: float,
        dur_sec: float,
        midi: int,
        gain: float = 0.20,
        pan: float = 0.0,
        bell_mode: bool = False,
    ) -> None:
        n = int(round(dur_sec * self.sr))
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        hz = midi_to_hz(midi)
        w = np.float32(2.0 * math.pi * hz)
        if bell_mode:
            # Crystalline FM koto-bell lead
            mod_idx = np.float32(2.1) * np.exp(-t / 0.14)
            mod = np.sin(w * np.float32(2.0) * t) * mod_idx
            carrier = np.sin(w * t + mod) + 0.30 * np.sin(w * np.float32(3.0) * t) * np.exp(-t / 0.09)
            env = np.minimum(1.0, t / 0.004) * np.exp(-t / (dur_sec * 0.42)) * np.clip((dur_sec - t) / 0.03, 0.0, 1.0)
            sig = carrier * env * np.float32(gain)
        else:
            # Crisp synth arp pluck
            bright = np.exp(-t / 0.055)
            wave_s = (
                np.sin(w * t) * 0.72
                + np.sin(2.0 * w * t) * (0.36 * bright)
                + np.sin(3.0 * w * t) * (0.24 * bright)
                + np.sin(4.0 * w * t) * (0.14 * bright)
            )
            env = np.minimum(1.0, t / 0.0025) * np.exp(-t / (dur_sec * 0.46)) * np.clip((dur_sec - t) / 0.02, 0.0, 1.0)
            sig = wave_s * env * np.float32(gain)
        pan_l = np.float32(math.cos((pan + 1.0) * 0.25 * math.pi))
        pan_r = np.float32(math.sin((pan + 1.0) * 0.25 * math.pi))
        stereo = np.stack([sig * pan_l, sig * pan_r], axis=1)
        _mix_add(bus, int(round(start_sec * self.sr)), stereo)

    def _add_lead_note(
        self,
        bus: np.ndarray,
        start_sec: float,
        dur_sec: float,
        midi: int,
        gain: float = 0.24,
        vibrato: float = 0.005,
    ) -> None:
        total_d = dur_sec + 0.12
        n = int(round(total_d * self.sr))
        t = np.arange(n, dtype=np.float32) / np.float32(self.sr)
        hz = midi_to_hz(midi)
        vib = 1.0 + vibrato * np.minimum(1.0, t / 0.18) * np.sin(2.0 * math.pi * 5.6 * t)
        ph_l = np.cumsum(2.0 * math.pi * hz * 1.003 * vib / self.sr).astype(np.float32)
        ph_r = np.cumsum(2.0 * math.pi * hz * 0.997 * vib / self.sr).astype(np.float32)
        sl = np.sin(ph_l) * 0.65 + np.sin(2.0 * ph_l) * 0.34 + np.sin(3.0 * ph_l) * 0.18 + np.sin(4.0 * ph_l) * 0.10
        sr_w = np.sin(ph_r) * 0.65 + np.sin(2.0 * ph_r) * 0.34 + np.sin(3.0 * ph_r) * 0.18 + np.sin(4.0 * ph_r) * 0.10
        env = np.minimum(1.0, t / 0.015) * (0.72 + 0.28 * np.exp(-t / 0.18)) * np.clip((total_d - t) / 0.12, 0.0, 1.0)
        stereo = np.stack([sl * env * gain, sr_w * env * gain], axis=1).astype(np.float32)
        _mix_add(bus, int(round(start_sec * self.sr)), stereo)

    def synthesize(self, wav_path: Path) -> AudioTelemetry:
        n = self.total_samples
        drums_bus = np.zeros((n, 2), dtype=np.float32)
        bass_bus = np.zeros((n, 2), dtype=np.float32)
        pad_bus = np.zeros((n, 2), dtype=np.float32)
        lead_bus = np.zeros((n, 2), dtype=np.float32)
        fx_bus = np.zeros((n, 2), dtype=np.float32)

        kick_sample = self._make_kick()
        snare_sample = self._make_snare()
        hat_c = self._make_hat(open_hat=False)
        hat_o = self._make_hat(open_hat=True)
        boom_sample = self._make_boom(2.6)

        kick_times: List[float] = []
        snare_times: List[float] = []

        # Chord definitions in F minor / Ab major + heroic Fadd9 finale
        chords: Dict[str, List[int]] = {
            "Fm9":    [41, 53, 56, 60, 63, 67],
            "Dbmaj7": [37, 49, 53, 56, 60, 65],
            "Abmaj7": [44, 51, 56, 60, 63, 67],
            "Eb69":   [39, 51, 55, 58, 60, 65],
            "Bbm9":   [46, 53, 56, 60, 61, 65],
            "Cm7":    [48, 55, 58, 60, 63, 67],
            "Fadd9":  [41, 53, 57, 60, 65, 67],
        }
        prog_main = ["Fm9", "Dbmaj7", "Abmaj7", "Eb69"]
        prog_lift = ["Dbmaj7", "Eb69", "Fm9", "Cm7"]
        prog_climax = ["Fm9", "Dbmaj7", "Abmaj7", "Eb69", "Bbm9", "Dbmaj7", "Abmaj7", "Eb69"]

        # -------------------------------------------------------------------
        # Schedule Drums, Bass, Pads, Arps, Melodies across 64 bars (0..120s)
        # -------------------------------------------------------------------
        for bar in range(64):
            t_bar = bar * BAR_SEC

            # Determine active chord for this bar
            if bar < 8:
                ch_name = "Fm9" if (bar % 4) < 2 else "Dbmaj7"
            elif bar < 32:
                ch_name = prog_main[bar % 4]
            elif bar < 40:
                ch_name = prog_lift[(bar - 32) % 4]
            elif bar < 52:
                ch_name = prog_climax[(bar - 40) % 8]
            elif bar < 60:
                ch_name = prog_lift[(bar - 52) % 4]
            else:
                ch_name = "Fm9" if bar < 62 else "Fadd9"

            ch = chords[ch_name]
            root = ch[0]

            # --- Pads & Supersaws ---
            if bar < 8:
                if bar % 2 == 0:
                    self._add_pad_chord(pad_bus, t_bar, BAR_SEC * 2.0, ch[1:], gain=0.19, harmonics=5, attack=0.65, release=0.7)
            elif bar < 32:
                self._add_pad_chord(pad_bus, t_bar, BAR_SEC, ch[1:], gain=0.18, harmonics=7, attack=0.12, release=0.35)
            elif bar < 36:
                self._add_pad_chord(pad_bus, t_bar, BAR_SEC, ch[1:], gain=0.25, harmonics=6, attack=0.35, release=0.65)
            elif bar < 40:
                self._add_pad_chord(pad_bus, t_bar, BAR_SEC, ch[1:], gain=0.23, harmonics=8, attack=0.08, release=0.25)
            elif bar < 52:
                # Overdrive supersaw chords!
                self._add_pad_chord(pad_bus, t_bar, BAR_SEC, ch, gain=0.33, harmonics=11, attack=0.04, release=0.22)
            elif bar < 60:
                self._add_pad_chord(pad_bus, t_bar, BAR_SEC, ch[1:], gain=0.26, harmonics=9, attack=0.05, release=0.25)
            elif bar in (60, 62):
                # Grand finale sustained resolution chords
                dur_f = BAR_SEC * (2.0 if bar == 60 else 4.2)
                self._add_pad_chord(pad_bus, t_bar, dur_f, ch, gain=0.28, harmonics=7, attack=0.25, release=2.4)

            # --- Drums ---
            has_groove = (8 <= bar < 32) or (40 <= bar < 60)
            if has_groove:
                is_climax = 40 <= bar < 52
                k_gain = 0.88 if is_climax else 0.74
                s_gain = 0.68 if is_climax else 0.56
                for beat in range(4):
                    tb = t_bar + beat * BEAT_SEC
                    # Skip final beat before big drop or transition fill
                    if bar == 31 and beat == 3:
                        continue
                    idx = int(round(tb * self.sr))
                    _mix_add(drums_bus, idx, np.stack([kick_sample, kick_sample], axis=1) * k_gain)
                    kick_times.append(tb)
                    if beat in (1, 3):
                        _mix_add(drums_bus, idx, snare_sample * s_gain)
                        snare_times.append(tb)

                # 16th-note Hi-Hats
                for step in range(16):
                    ts = t_bar + step * STEP16_SEC
                    idx = int(round(ts * self.sr))
                    if step % 4 == 2 and (bar >= 16):
                        h = hat_o
                        hg = 0.24 if is_climax else 0.18
                    elif step % 2 == 0 or (bar >= 24):
                        h = hat_c
                        hg = (0.20 if step % 4 == 2 else 0.11) * (1.2 if is_climax else 1.0)
                    else:
                        continue
                    pan = 0.35 * math.sin(step * 0.9)
                    pl = math.cos((pan + 1.0) * 0.25 * math.pi) * hg
                    pr = math.sin((pan + 1.0) * 0.25 * math.pi) * hg
                    _mix_add(drums_bus, idx, np.stack([h * pl, h * pr], axis=1))

                # Extra snare fill at end of 8-bar sections
                if bar in (15, 23, 31, 47, 51, 59):
                    for sub in range(4):
                        tf = t_bar + 3.0 * BEAT_SEC + sub * STEP16_SEC
                        _mix_add(drums_bus, int(round(tf * self.sr)), snare_sample * (0.35 + 0.12 * sub))
                        snare_times.append(tf)

            elif bar < 8:
                # Boot pulse ticks + countdown snare hits on bar 7
                for step in range(0, 16, 2):
                    ts = t_bar + step * STEP16_SEC
                    hg = 0.07 + 0.08 * (bar / 8.0)
                    _mix_add(drums_bus, int(round(ts * self.sr)), np.stack([hat_c, hat_c], axis=1) * hg)
                if bar == 7:
                    for b in range(4):
                        tb = t_bar + b * BEAT_SEC
                        _mix_add(drums_bus, int(round(tb * self.sr)), snare_sample * (0.45 + 0.12 * b))
                        snare_times.append(tb)

            elif 36 <= bar < 40:
                # Accelerating snare riser into 75.0s OVERDRIVE DROP!
                if bar == 36:
                    subdiv = 4
                elif bar == 37:
                    subdiv = 8
                elif bar == 38:
                    subdiv = 16
                else:
                    subdiv = 24
                for s in range(subdiv):
                    if bar == 39 and s >= subdiv - 3:
                        continue  # Brief dramatic silence right before 75.0s drop!
                    ts = t_bar + (s / subdiv) * BAR_SEC
                    u_r = ((bar - 36) + s / subdiv) / 4.0
                    _mix_add(drums_bus, int(round(ts * self.sr)), snare_sample * (0.28 + 0.55 * u_r))
                    snare_times.append(ts)

            # --- Rolling Bassline ---
            if has_groove:
                is_climax = 40 <= bar < 52
                b_gain = 0.36 if is_climax else 0.30
                for step in range(8):
                    ts = t_bar + step * (BEAT_SEC * 0.5)
                    note = root + (12 if (step % 2 == 1 and step != 7) else 0)
                    if step == 7:
                        note = root + 7
                    self._add_bass_note(bass_bus, ts, BEAT_SEC * 0.44, note, gain=b_gain, punch=1.15 if is_climax else 0.9)
            elif bar < 8:
                # Deep intro sub drone
                if bar % 2 == 0:
                    self._add_bass_note(bass_bus, t_bar, BAR_SEC * 1.92, root, gain=0.22, punch=0.4)

            # --- Shimmering 16th-Note Arpeggiator ---
            if (4 <= bar < 32) or (37 <= bar < 60):
                arp_notes = [ch[1] + 12, ch[2] + 12, ch[3] + 12, ch[4] + 12, ch[3] + 12, ch[2] + 12, ch[4] + 12, ch[5] + 12]
                arp_gain = 0.11 if bar < 8 else (0.17 if 40 <= bar < 52 else 0.14)
                for step in range(16):
                    if bar == 39 and step >= 14:
                        continue
                    ts = t_bar + step * STEP16_SEC
                    m = arp_notes[step % len(arp_notes)]
                    if 40 <= bar < 52 and step % 4 == 0:
                        m += 12
                    pan = 0.68 * math.sin(step * 0.72 + bar * 0.5)
                    self._add_pluck_or_bell(lead_bus, ts, STEP16_SEC * 1.65, m, gain=arp_gain, pan=pan, bell_mode=False)

            # --- Heroic Japanese-Inflected Melodies & Bell Motifs ---
            if 16 <= bar < 24:
                # Act 2: Crystalline FM Bell Architecture Motif
                motif_a = [
                    (0.0, 77, 0.75), (0.75, 79, 0.75), (1.5, 80, 1.0), (2.5, 84, 0.75), (3.25, 80, 0.75),
                ]
                motif_b = [
                    (0.0, 82, 0.75), (0.75, 80, 0.75), (1.5, 79, 1.0), (2.5, 77, 0.75), (3.25, 72, 0.75),
                ]
                seq = motif_a if (bar % 2 == 0) else motif_b
                for b_off, m, b_len in seq:
                    self._add_pluck_or_bell(
                        lead_bus, t_bar + b_off * BEAT_SEC, b_len * BEAT_SEC * 1.35, m,
                        gain=0.22, pan=0.28 * math.sin(bar + b_off), bell_mode=True,
                    )

            elif 24 <= bar < 32:
                # Act 3: Syncopated Cyber Lead Riff
                riff = [
                    (0.0, 77, 0.5), (0.75, 80, 0.5), (1.5, 84, 0.75),
                    (2.25, 82, 0.5), (3.0, 80, 0.5), (3.5, 79, 0.5),
                ]
                shift = 0 if (bar % 4) in (0, 2) else -2
                for b_off, m, b_len in riff:
                    self._add_lead_note(lead_bus, t_bar + b_off * BEAT_SEC, b_len * BEAT_SEC, m + shift, gain=0.19)

            elif 32 <= bar < 36:
                # Act 4: Poetic Sparse Japanese Bell Chimes
                chime_seq = [(0.0, 80), (1.5, 84), (3.0, 77)] if (bar % 2 == 0) else [(0.0, 79), (2.0, 72)]
                for b_off, m in chime_seq:
                    self._add_pluck_or_bell(
                        lead_bus, t_bar + b_off * BEAT_SEC, 2.2, m,
                        gain=0.25, pan=0.45 * (-1 if (bar % 2) else 1), bell_mode=True,
                    )

            elif 40 <= bar < 52:
                # Act 5: OVERDRIVE CLIMAX — Soaring Heroic Lead Melody!
                phrase = (bar - 40) % 4
                if phrase == 0:
                    mel = [(0.0, 84, 1.0), (1.0, 80, 0.5), (1.5, 82, 0.5), (2.0, 84, 1.0), (3.0, 87, 1.0)]
                elif phrase == 1:
                    mel = [(0.0, 89, 1.5), (1.5, 87, 0.5), (2.0, 84, 1.0), (3.0, 80, 1.0)]
                elif phrase == 2:
                    mel = [(0.0, 82, 1.0), (1.0, 84, 0.5), (1.5, 87, 0.5), (2.0, 89, 1.0), (3.0, 91, 1.0)]
                else:
                    mel = [(0.0, 92, 1.5), (1.5, 89, 0.5), (2.0, 87, 1.0), (3.0, 84, 1.0)]
                for b_off, m, b_len in mel:
                    self._add_lead_note(lead_bus, t_bar + b_off * BEAT_SEC, b_len * BEAT_SEC * 0.95, m, gain=0.24)
                    self._add_pluck_or_bell(lead_bus, t_bar + b_off * BEAT_SEC, b_len * BEAT_SEC * 1.1, m, gain=0.14, pan=0.25, bell_mode=True)

            elif 52 <= bar < 60:
                # Act 6: High-Velocity Architecture Showcase Stabs
                stabs = [(0.0, 84, 0.45), (0.75, 84, 0.45), (1.5, 87, 0.5), (2.5, 89, 0.5), (3.25, 84, 0.6)]
                for b_off, m, b_len in stabs:
                    self._add_lead_note(lead_bus, t_bar + b_off * BEAT_SEC, b_len * BEAT_SEC, m, gain=0.20)

            elif bar in (60, 62):
                # Act 7: Cascading Crystalline Finale Arpeggio Chimes
                finale_chimes = [65, 69, 72, 77, 79, 84, 89] if bar == 62 else [65, 68, 72, 75, 79, 84]
                for ci, m in enumerate(finale_chimes):
                    self._add_pluck_or_bell(
                        lead_bus, t_bar + ci * 0.34, 3.2, m,
                        gain=0.19, pan=-0.6 + 1.2 * (ci / max(1, len(finale_chimes) - 1)), bell_mode=True,
                    )

        # --- Cinematic Booms & Risers ---
        for impact_sec in (0.05, 15.0, 30.0, 45.0, 75.0, 97.5, 112.5):
            _mix_add(fx_bus, int(round(impact_sec * self.sr)), boom_sample * 0.72)

        _mix_add(fx_bus, int(round(11.25 * self.sr)), self._make_riser(3.72) * 0.65)
        _mix_add(fx_bus, int(round(67.50 * self.sr)), self._make_riser(7.35) * 0.92)
        _mix_add(fx_bus, int(round(108.75 * self.sr)), self._make_riser(3.72) * 0.65)

        # --- Sidechain Pumping Envelope Driven by Exact Kick Hits ---
        sc_env = np.ones(n, dtype=np.float32)
        sc_len = int(0.24 * self.sr)
        t_sc = np.arange(sc_len, dtype=np.float32) / np.float32(self.sr)
        duck_curve = (1.0 - 0.68 * np.exp(-t_sc / 0.068) * np.minimum(1.0, t_sc / 0.004)).astype(np.float32)
        for kt in kick_times:
            s0 = int(round(kt * self.sr))
            s1 = min(n, s0 + sc_len)
            if s1 > s0:
                sc_env[s0:s1] = np.minimum(sc_env[s0:s1], duck_curve[:s1 - s0])

        pad_bus *= sc_env[:, None]
        bass_bus *= (0.45 + 0.55 * sc_env)[:, None]

        # --- Ping-Pong Stereo Delay on Lead & Pad ---
        lead_wet = _apply_pingpong_delay(lead_bus, delay_sec=STEP16_SEC * 3.0, feedback=0.42, mix=0.34)
        pad_wet = _apply_pingpong_delay(pad_bus, delay_sec=BEAT_SEC * 0.5, feedback=0.30, mix=0.20)

        # --- Master Bus Mix & Soft Limiting ---
        master = drums_bus * 0.92 + bass_bus * 0.96 + pad_wet * 0.88 + lead_wet * 0.94 + fx_bus * 0.88
        # Remove tiny DC offset & apply warm soft-clip mastering limiter
        master -= np.mean(master, axis=0, keepdims=True)
        drive = np.float32(1.22)
        master = np.tanh(master * drive) / np.float32(math.tanh(float(drive)))
        peak = float(np.max(np.abs(master))) + 1e-6
        master *= np.float32(0.93 / peak)

        # Smooth fade-in (0.08s) and cinematic fade-out (3.2s)
        fi = int(0.08 * self.sr)
        fo = int(3.2 * self.sr)
        master[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
        master[-fo:] *= (np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 1.6)[:, None]

        # Write 16-bit PCM Stereo WAV
        pcm = np.clip(master * 32767.0, -32767.0, 32767.0).astype(np.int16)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(self.sr)
            wf.writeframes(pcm.tobytes())

        return self._extract_telemetry(master, kick_times, snare_times)

    def _extract_telemetry(
        self,
        stereo: np.ndarray,
        kick_times: Sequence[float],
        snare_times: Sequence[float],
    ) -> AudioTelemetry:
        mono = (0.5 * (stereo[:, 0] + stereo[:, 1])).astype(np.float32)
        win_size = 2048
        half = win_size // 2
        padded = np.pad(mono, (half, half), mode="constant")

        # Build batched frame windows (3750, 2048)
        centers = np.round((np.arange(TOTAL_FRAMES, dtype=np.float64) + 0.5) * (self.sr / FPS)).astype(np.int64) + half
        centers = np.clip(centers, half, len(padded) - half)
        offsets = np.arange(-half, half, dtype=np.int64)
        windows = padded[centers[:, None] + offsets[None, :]]

        # Live 64-sample oscilloscope waveform per frame
        wf_slice = windows[:, half - 256:half + 256:8].copy()

        # RMS per frame
        rms_raw = np.sqrt(np.mean(windows * windows, axis=1) + 1e-9).astype(np.float32)
        rms = np.clip(rms_raw * 2.4, 0.0, 1.0)

        # Batched Real FFT
        hann = np.hanning(win_size).astype(np.float32)
        spec = np.abs(np.fft.rfft(windows * hann[None, :], axis=1)).astype(np.float32)
        freqs = np.fft.rfftfreq(win_size, d=1.0 / self.sr)

        # 32 logarithmically spaced bands (45 Hz .. 14000 Hz)
        edges = np.geomspace(45.0, 14000.0, 33)
        bands = np.zeros((TOTAL_FRAMES, 32), dtype=np.float32)
        for b in range(32):
            mask = (freqs >= edges[b]) & (freqs < edges[b + 1])
            if not np.any(mask):
                idx = int(np.argmin(np.abs(freqs - 0.5 * (edges[b] + edges[b + 1]))))
                vals = spec[:, idx]
            else:
                vals = np.mean(spec[:, mask], axis=1)
            # Perceptual tilt so highs remain visually vibrant
            weight = 0.85 + 1.85 * (b / 31.0)
            bands[:, b] = np.log1p(vals * 0.08 * weight) / 3.4

        bands = np.clip(bands, 0.0, 1.0)
        # Fast attack / smooth release envelope smoothing
        for f in range(1, TOTAL_FRAMES):
            prev = bands[f - 1]
            curr = bands[f]
            bands[f] = np.where(curr > prev, prev * 0.25 + curr * 0.75, prev * 0.72 + curr * 0.28)

        bass = np.clip(np.mean(bands[:, 0:6], axis=1) * 1.25, 0.0, 1.0)
        mid = np.clip(np.mean(bands[:, 6:18], axis=1) * 1.25, 0.0, 1.0)
        high = np.clip(np.mean(bands[:, 18:32], axis=1) * 1.35, 0.0, 1.0)

        # Exact kick & snare impulse envelopes
        t_frames = np.arange(TOTAL_FRAMES, dtype=np.float32) / np.float32(FPS)
        kick_env = np.zeros(TOTAL_FRAMES, dtype=np.float32)
        for kt in kick_times:
            dt = t_frames - np.float32(kt)
            m = (dt >= 0.0) & (dt < 0.35)
            kick_env[m] = np.maximum(kick_env[m], np.exp(-dt[m] / 0.095))

        snare_env = np.zeros(TOTAL_FRAMES, dtype=np.float32)
        for st in snare_times:
            dt = t_frames - np.float32(st)
            m = (dt >= 0.0) & (dt < 0.28)
            snare_env[m] = np.maximum(snare_env[m], np.exp(-dt[m] / 0.075))

        beat_phase = ((t_frames / np.float32(BEAT_SEC)) % 1.0).astype(np.float32)

        return AudioTelemetry(
            rms=rms,
            bass=bass,
            mid=mid,
            high=high,
            kick=kick_env,
            snare=snare_env,
            bands=bands,
            waveform=wf_slice,
            beat_phase=beat_phase,
        )


# ===========================================================================
# 4. Typography & Kinetic Text Engine (Verified macOS CJK Fonts)
# ===========================================================================

class FontManager:
    """Loads & caches verified macOS Japanese/CJK fonts with safe TTC index probing."""

    def __init__(self) -> None:
        self._specs: Dict[str, Tuple[Optional[str], int, bool]] = {}
        self._font_cache: Dict[Tuple[str, int], ImageFont.ImageFont] = {}
        self._bbox_cache: Dict[Tuple[str, int, str], Tuple[int, int, int, int]] = {}
        self._discover_fonts()

    def _probe_ttc_faces(self, path: str) -> List[Tuple[int, str]]:
        faces: List[Tuple[int, str]] = []
        if not os.path.isfile(path):
            return faces
        for idx in range(6):
            try:
                f = ImageFont.truetype(path, 24, index=idx)
                name_info = f.getname()
                style = " ".join(str(x) for x in name_info if x)
                faces.append((idx, style))
            except Exception:
                break
        return faces

    def _discover_fonts(self) -> None:
        reg_spec: Tuple[Optional[str], int, bool] = (None, 0, False)
        bold_spec: Tuple[Optional[str], int, bool] = (None, 0, True)

        # Probe verified macOS Japanese/CJK paths in strict priority order
        found_regular = False
        found_bold = False
        for path in CJK_FONT_PATHS:
            faces = self._probe_ttc_faces(path)
            if not faces:
                continue
            if not found_regular:
                reg_spec = (path, faces[0][0], False)
                found_regular = True
            for idx, style in faces:
                low = style.lower()
                if any(k in low for k in ("w6", "w7", "w8", "bold", "heavy", "medium")):
                    if not found_bold:
                        bold_spec = (path, idx, False)
                        found_bold = True
            if found_regular and found_bold:
                break

        if not found_bold and found_regular:
            # Synthesize crisp bold via subtle stroke on regular CJK font
            bold_spec = (reg_spec[0], reg_spec[1], True)

        # Monospace/HUD font (ASCII telemetry) with CJK fallback
        mono_spec = reg_spec
        for path in MONO_FONT_PATHS:
            if os.path.isfile(path):
                try:
                    ImageFont.truetype(path, 20, index=0)
                    mono_spec = (path, 0, False)
                    break
                except Exception:
                    continue

        self._specs["regular"] = reg_spec
        self._specs["bold"] = bold_spec
        self._specs["mono"] = mono_spec

    def get(self, role: str, size: int) -> Tuple[ImageFont.ImageFont, bool]:
        sz = max(8, int(round(size)))
        spec = self._specs.get(role, self._specs["regular"])
        key = (role, sz)
        if key not in self._font_cache:
            path, idx, _ = spec
            if path is not None:
                try:
                    self._font_cache[key] = ImageFont.truetype(path, sz, index=idx)
                except Exception:
                    self._font_cache[key] = ImageFont.load_default()
            else:
                self._font_cache[key] = ImageFont.load_default()
        return self._font_cache[key], spec[2]

    def measure(self, text: str, role: str, size: int) -> Tuple[int, int, int, int]:
        """Returns (width, height, left_offset, top_offset)."""
        if not text:
            return (0, max(8, int(size)), 0, 0)
        sz = max(8, int(round(size)))
        key = (role, sz, text)
        cached = self._bbox_cache.get(key)
        if cached is not None:
            return cached
        font, _ = self.get(role, sz)
        try:
            box = font.getbbox(text)
            if box is None:
                res = (max(1, sz // 2), sz, 0, 0)
            else:
                x0, y0, x1, y1 = box
                res = (max(1, int(x1 - x0)), max(1, int(y1 - y0)), int(x0), int(y0))
        except Exception:
            w, h = font.getsize(text)
            res = (max(1, int(w)), max(1, int(h)), 0, 0)
        if len(self._bbox_cache) > 8192:
            self._bbox_cache.clear()
        self._bbox_cache[key] = res
        return res


DECODE_GLYPHS = "アイウエオカキクケコサシスセソタチツテト0123456789ABCDEF#/%+"


def decode_string(target: str, progress: float, seed: int = 0) -> str:
    p = clamp(progress, 0.0, 1.0)
    if p >= 0.999:
        return target
    n = len(target)
    locked = int(p * n)
    out: List[str] = []
    for i, ch in enumerate(target):
        if ch in (" ", "\n", "　"):
            out.append(ch)
        elif i < locked:
            out.append(ch)
        elif i < locked + 4:
            idx = (seed * 17 + i * 31 + int(p * 47)) % len(DECODE_GLYPHS)
            out.append(DECODE_GLYPHS[idx])
        else:
            out.append("")
    return "".join(out)


# ===========================================================================
# 5. 2D Camera Rig & High-Speed Motion Canvas
# ===========================================================================

@dataclass
class Camera2D:
    x: float = 0.0
    y: float = 0.0
    zoom: float = 1.0
    shake_x: float = 0.0
    shake_y: float = 0.0

    def project(self, px: float, py: float) -> Tuple[float, float]:
        cx = WIDTH * 0.5
        cy = HEIGHT * 0.5
        sx = (px - cx - self.x) * self.zoom + cx + self.shake_x
        sy = (py - cy - self.y) * self.zoom + cy + self.shake_y
        return (sx, sy)


class MotionCanvas:
    """Fast RGB compositing canvas with tight-cropped RGBA overlay pasting."""

    def __init__(self, base: Optional[Image.Image] = None, bg_color: RGB = (6, 8, 16)) -> None:
        if base is not None:
            self.image = base.convert("RGB") if base.mode != "RGB" else base.copy()
        else:
            self.image = Image.new("RGB", (WIDTH, HEIGHT), bg_color)
        self.draw = ImageDraw.Draw(self.image)

    def paste_rgba(self, patch: Image.Image, x: float, y: float) -> None:
        ix = int(round(x))
        iy = int(round(y))
        pw, ph = patch.size
        if ix >= WIDTH or iy >= HEIGHT or ix + pw <= 0 or iy + ph <= 0:
            return
        if ix < 0 or iy < 0 or ix + pw > WIDTH or iy + ph > HEIGHT:
            sx0 = max(0, -ix)
            sy0 = max(0, -iy)
            sx1 = min(pw, WIDTH - ix)
            sy1 = min(ph, HEIGHT - iy)
            if sx1 <= sx0 or sy1 <= sy0:
                return
            sub = patch.crop((sx0, sy0, sx1, sy1))
            self.image.paste(sub, (max(0, ix), max(0, iy)), sub)
        else:
            self.image.paste(patch, (ix, iy), patch)

    def blend_layer(self, draw_fn: Callable[[ImageDraw.ImageDraw], None]) -> None:
        layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        draw_fn(d)
        self.image.paste(layer, (0, 0), layer)

    def add_rgb_image(self, other: Image.Image, scale: float = 1.0) -> None:
        if scale <= 0.001:
            return
        if abs(scale - 1.0) < 0.01:
            self.image = ImageChops.add(self.image, other)
        else:
            a = np.asarray(self.image, dtype=np.uint16)
            b = np.asarray(other, dtype=np.float32) * np.float32(scale)
            out = np.clip(a + b, 0, 255).astype(np.uint8)
            self.image = Image.fromarray(out, mode="RGB")
        self.draw = ImageDraw.Draw(self.image)


class KineticText:
    """High-craft kinetic typography engine built on MotionCanvas + FontManager."""

    def __init__(self, fonts: FontManager) -> None:
        self.fonts = fonts

    def _measure_tracked(self, text: str, role: str, size: int, tracking: float) -> Tuple[int, int, List[Tuple[str, int]]]:
        chars: List[Tuple[str, int]] = []
        total_w = 0.0
        max_h = max(8, int(size))
        for i, ch in enumerate(text):
            cw, ch_h, _, _ = self.fonts.measure(ch, role, size)
            if ch in (" ", "　"):
                cw = max(cw, int(size * (0.34 if ch == " " else 0.9)))
            chars.append((ch, cw))
            total_w += cw
            if i < len(text) - 1:
                total_w += tracking
            if ch_h > max_h:
                max_h = ch_h
        return (max(1, int(math.ceil(total_w))), max_h, chars)

    def draw_text(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        size: int,
        color: RGB,
        role: str = "bold",
        align: str = "center",
        valign: str = "center",
        alpha: float = 1.0,
        tracking: float = 0.0,
        stroke_width: int = 0,
        stroke_color: Optional[RGB] = None,
        fill_transparent: bool = False,
        shadow: bool = False,
    ) -> None:
        if not text or alpha <= 0.01:
            return
        if role == "mono" and any(ord(ch) > 127 for ch in text):
            role = "regular"
        font, synth_bold = self.fonts.get(role, size)
        sw = stroke_width
        sc = stroke_color
        if synth_bold and sw == 0 and not fill_transparent:
            sw = max(1, int(size // 42))
            sc = color

        # Fast direct path on opaque RGB canvas
        if alpha >= 0.995 and abs(tracking) < 0.25 and not shadow and not fill_transparent:
            w, h, ox, oy = self.fonts.measure(text, role, size)
            dx = x - w * 0.5 if align == "center" else (x - w if align == "right" else x)
            dy = y - h * 0.5 if valign == "center" else (y - h if valign == "bottom" else y)
            kw: Dict[str, Any] = {"font": font, "fill": rgb_int(color)}
            if sw > 0:
                kw["stroke_width"] = sw
                kw["stroke_fill"] = rgb_int(sc if sc is not None else color)
            canvas.draw.text((dx - ox, dy - oy), text, **kw)
            return

        # Cropped RGBA patch path (fast & exact alpha + tracking + outline)
        pad = max(12, sw * 2 + (10 if shadow else 4))
        if abs(tracking) < 0.25:
            w, h, ox, oy = self.fonts.measure(text, role, size)
            pw = w + pad * 2
            ph = h + pad * 2
            patch = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            pd = ImageDraw.Draw(patch)
            if shadow:
                pd.text((pad - ox + 3, pad - oy + 4), text, font=font, fill=(0, 0, 0, int(150 * clamp(alpha))))
            fill_rgba = (0, 0, 0, 0) if fill_transparent else rgba_int(color, alpha)
            kw_p: Dict[str, Any] = {"font": font, "fill": fill_rgba}
            if sw > 0:
                kw_p["stroke_width"] = sw
                kw_p["stroke_fill"] = rgba_int(sc if sc is not None else color, alpha)
            pd.text((pad - ox, pad - oy), text, **kw_p)
        else:
            w, h, chars = self._measure_tracked(text, role, size, tracking)
            pw = w + pad * 2 + 12
            ph = h + pad * 2 + 12
            patch = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
            pd = ImageDraw.Draw(patch)
            cx = float(pad)
            fill_rgba = (0, 0, 0, 0) if fill_transparent else rgba_int(color, alpha)
            stroke_rgba = rgba_int(sc if sc is not None else color, alpha)
            for ch, cw in chars:
                if ch not in (" ", "　"):
                    _, _, cox, coy = self.fonts.measure(ch, role, size)
                    if shadow:
                        pd.text((cx - cox + 3, pad - coy + 4), ch, font=font, fill=(0, 0, 0, int(145 * clamp(alpha))))
                    kw_c: Dict[str, Any] = {"font": font, "fill": fill_rgba}
                    if sw > 0:
                        kw_c["stroke_width"] = sw
                        kw_c["stroke_fill"] = stroke_rgba
                    pd.text((cx - cox, pad - coy), ch, **kw_c)
                cx += cw + tracking

        dx = x - w * 0.5 if align == "center" else (x - w if align == "right" else x)
        dy = y - h * 0.5 if valign == "center" else (y - h if valign == "bottom" else y)
        canvas.paste_rgba(patch, dx - pad, dy - pad)

    def draw_masked_reveal(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        size: int,
        color: RGB,
        progress: float,
        direction: str = "up",
        role: str = "bold",
        align: str = "center",
        tracking_start: float = 0.0,
        alpha: float = 1.0,
        shadow: bool = False,
    ) -> None:
        p = clamp(progress, 0.0, 1.0)
        if not text or p <= 0.005 or alpha <= 0.01:
            return
        if role == "mono" and any(ord(ch) > 127 for ch in text):
            role = "regular"
        e = Easing.snap_out(p)
        tracking = lerp(tracking_start, 0.0, e)
        font, synth_bold = self.fonts.get(role, size)
        sw = max(1, int(size // 42)) if synth_bold else 0

        if abs(tracking) < 0.2:
            w, h, ox, oy = self.fonts.measure(text, role, size)
            chars = None
        else:
            w, h, chars = self._measure_tracked(text, role, size, tracking)
            ox, oy = 0, 0

        pad_x = 14
        pad_y = 10
        box_w = w + pad_x * 2
        box_h = h + pad_y * 2
        patch = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)

        shift_x = 0.0
        shift_y = 0.0
        if direction == "up":
            shift_y = (1.0 - e) * (h + pad_y + 8)
        elif direction == "down":
            shift_y = -(1.0 - e) * (h + pad_y + 8)
        elif direction == "left":
            shift_x = (1.0 - e) * (w + pad_x + 12)
        elif direction == "right":
            shift_x = -(1.0 - e) * (w + pad_x + 12)

        a_eff = alpha * clamp(p * 3.0, 0.0, 1.0)
        fill_rgba = rgba_int(color, a_eff)

        if chars is None:
            if shadow:
                pd.text((pad_x - ox + shift_x + 3, pad_y - oy + shift_y + 4), text, font=font, fill=(0, 0, 0, int(150 * a_eff)))
            kw: Dict[str, Any] = {"font": font, "fill": fill_rgba}
            if sw > 0:
                kw["stroke_width"] = sw
                kw["stroke_fill"] = fill_rgba
            pd.text((pad_x - ox + shift_x, pad_y - oy + shift_y), text, **kw)
        else:
            cx = float(pad_x) + shift_x
            for ch, cw in chars:
                if ch not in (" ", "　"):
                    _, _, cox, coy = self.fonts.measure(ch, role, size)
                    kw_c: Dict[str, Any] = {"font": font, "fill": fill_rgba}
                    if sw > 0:
                        kw_c["stroke_width"] = sw
                        kw_c["stroke_fill"] = fill_rgba
                    pd.text((cx - cox, pad_y - coy + shift_y), ch, **kw_c)
                cx += cw + tracking

        dx = x - w * 0.5 if align == "center" else (x - w if align == "right" else x)
        dy = y - h * 0.5
        canvas.paste_rgba(patch, dx - pad_x, dy - pad_y)

    def draw_staggered(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        size: int,
        color: RGB,
        t_local: float,
        stagger: float = 0.032,
        rise: float = 34.0,
        role: str = "bold",
        align: str = "center",
        tracking: float = 2.0,
        alpha: float = 1.0,
    ) -> None:
        if not text or t_local <= 0.0 or alpha <= 0.01:
            return
        w, _, chars = self._measure_tracked(text, role, size, tracking)
        start_x = x - w * 0.5 if align == "center" else (x - w if align == "right" else x)
        cx = start_x
        for idx, (ch, cw) in enumerate(chars):
            lt = t_local - idx * stagger
            if lt > 0.0 and ch not in (" ", "　"):
                sp = SPRING_SNAPPY.evaluate(lt)
                a = clamp(lt / 0.14, 0.0, 1.0) * alpha
                dy = (1.0 - sp) * rise
                self.draw_text(
                    canvas, ch, cx + cw * 0.5, y + dy, size, color,
                    role=role, align="center", valign="center", alpha=a, shadow=True,
                )
            cx += cw + tracking

    def draw_vertical(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        size: int,
        color: RGB,
        t_local: float = 10.0,
        stagger: float = 0.038,
        spacing: float = 1.15,
        role: str = "bold",
        alpha: float = 1.0,
    ) -> None:
        """Authentic Japanese vertical typography (縦書き)."""
        if not text or alpha <= 0.01 or t_local <= 0.0:
            return
        step = size * spacing
        for idx, ch in enumerate(text):
            lt = t_local - idx * stagger
            if lt <= 0.0:
                continue
            e = Easing.snap_out(clamp(lt / 0.42, 0.0, 1.0))
            a = clamp(lt / 0.22, 0.0, 1.0) * alpha
            px = x
            py = y + idx * step - (1.0 - e) * 18.0
            if ch in ("、", "。"):
                px += size * 0.28
                py -= size * 0.22
            elif ch in ("ー", "―", "−"):
                # Draw crisp vertical prolonged sound bar
                bh = size * 0.68
                safe_line(
                    canvas.draw,
                    [(px, py - bh * 0.5), (px, py + bh * 0.5)],
                    fill=rgb_int(scale_color(color, a)),
                    width=max(2, int(size // 11)),
                )
                continue
            self.draw_text(canvas, ch, px, py, size, color, role=role, align="center", valign="center", alpha=a)

    def draw_glitch_text(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        size: int,
        color: RGB,
        intensity: float,
        seed: int,
        role: str = "bold",
        align: str = "center",
    ) -> None:
        if not text:
            return
        if intensity <= 0.02:
            self.draw_text(canvas, text, x, y, size, color, role=role, align=align, shadow=True)
            return
        shift = 2.0 + intensity * 12.0
        self.draw_text(canvas, text, x - shift, y, size, (255, 36, 98), role=role, align=align, alpha=0.65 * intensity)
        self.draw_text(canvas, text, x + shift, y, size, (0, 245, 255), role=role, align=align, alpha=0.65 * intensity)
        jitter_x = ((seed * 37 % 11) - 5) * intensity * 2.5
        self.draw_text(canvas, text, x + jitter_x, y, size, color, role=role, align=align, alpha=1.0, shadow=True)

    def draw_pill_badge(
        self,
        canvas: MotionCanvas,
        text: str,
        x: float,
        y: float,
        bg: RGB,
        fg: RGB,
        border: Optional[RGB] = None,
        size: int = 16,
        role: str = "mono",
        pad_x: int = 16,
        pad_y: int = 7,
        align: str = "center",
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.01:
            return
        if role == "mono" and any(ord(ch) > 127 for ch in text):
            role = "regular"
        w, h, _, _ = self.fonts.measure(text, role, size)
        bw = w + pad_x * 2
        bh = h + pad_y * 2
        x0 = x - bw * 0.5 if align == "center" else (x - bw if align == "right" else x)
        y0 = y - bh * 0.5
        patch = Image.new("RGBA", (bw + 4, bh + 4), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)
        safe_rounded_rect(
            pd, 2, 2, bw + 2, bh + 2, radius=bh * 0.5,
            fill=rgba_int(bg, alpha * 0.85),
            outline=rgba_int(border if border else fg, alpha),
            width=2,
        )
        canvas.paste_rgba(patch, x0 - 2, y0 - 2)
        self.draw_text(canvas, text, x0 + bw * 0.5, y, size, fg, role=role, align="center", valign="center", alpha=alpha)


# ===========================================================================
# 6. Vectorized 3D / 4D Projection Engine
# ===========================================================================

@dataclass
class Mesh3D:
    vertices: np.ndarray              # (V, 3) float32
    edges: np.ndarray                 # (E, 2) int32
    faces: Optional[np.ndarray] = None  # (F, 3) or (F, 4) int32

    @staticmethod
    def _edges_from_faces(faces: np.ndarray) -> np.ndarray:
        edge_set = set()
        for f in faces:
            m = len(f)
            for i in range(m):
                a, b = int(f[i]), int(f[(i + 1) % m])
                edge_set.add((min(a, b), max(a, b)))
        return np.array(sorted(edge_set), dtype=np.int32)

    @classmethod
    def icosahedron(cls, radius: float = 1.0, subdivisions: int = 1) -> Mesh3D:
        phi = (1.0 + math.sqrt(5.0)) * 0.5
        verts = [
            (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
            (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
            (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
        ]
        faces = [
            (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
            (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
            (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
            (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
        ]
        v_list = [np.array(v, dtype=np.float32) for v in verts]
        v_list = [v / np.linalg.norm(v) for v in v_list]

        for _ in range(subdivisions):
            mid_cache: Dict[Tuple[int, int], int] = {}

            def get_mid(i1: int, i2: int) -> int:
                key = (min(i1, i2), max(i1, i2))
                if key in mid_cache:
                    return mid_cache[key]
                vm = (v_list[i1] + v_list[i2]) * 0.5
                vm = vm / np.linalg.norm(vm)
                idx = len(v_list)
                v_list.append(vm)
                mid_cache[key] = idx
                return idx

            new_faces: List[Tuple[int, int, int]] = []
            for a, b, c in faces:
                ab = get_mid(a, b)
                bc = get_mid(b, c)
                ca = get_mid(c, a)
                new_faces.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
            faces = new_faces

        v_arr = np.array(v_list, dtype=np.float32) * np.float32(radius)
        f_arr = np.array(faces, dtype=np.int32)
        e_arr = cls._edges_from_faces(f_arr)
        return cls(vertices=v_arr, edges=e_arr, faces=f_arr)

    @classmethod
    def torus(cls, major_r: float = 1.35, minor_r: float = 0.48, seg_u: int = 24, seg_v: int = 12) -> Mesh3D:
        verts: List[Tuple[float, float, float]] = []
        for i in range(seg_u):
            u = 2.0 * math.pi * i / seg_u
            cu, su = math.cos(u), math.sin(u)
            for j in range(seg_v):
                v = 2.0 * math.pi * j / seg_v
                cv, sv = math.cos(v), math.sin(v)
                r = major_r + minor_r * cv
                verts.append((r * cu, minor_r * sv, r * su))
        faces: List[Tuple[int, int, int, int]] = []
        for i in range(seg_u):
            inext = (i + 1) % seg_u
            for j in range(seg_v):
                jnext = (j + 1) % seg_v
                a = i * seg_v + j
                b = inext * seg_v + j
                c = inext * seg_v + jnext
                d = i * seg_v + jnext
                faces.append((a, b, c, d))
        v_arr = np.array(verts, dtype=np.float32)
        f_arr = np.array(faces, dtype=np.int32)
        e_arr = cls._edges_from_faces(f_arr)
        return cls(vertices=v_arr, edges=e_arr, faces=f_arr)

    @classmethod
    def prism_crystal(cls, radius: float = 1.0, height: float = 2.3, sides: int = 6) -> Mesh3D:
        verts: List[Tuple[float, float, float]] = [(0.0, -height * 0.5, 0.0), (0.0, height * 0.5, 0.0)]
        ring_y = height * 0.16
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            verts.append((math.cos(ang) * radius, -ring_y, math.sin(ang) * radius))
        for i in range(sides):
            ang = 2.0 * math.pi * (i + 0.5) / sides
            verts.append((math.cos(ang) * radius * 0.92, ring_y, math.sin(ang) * radius * 0.92))
        faces: List[Tuple[int, int, int]] = []
        for i in range(sides):
            inext = (i + 1) % sides
            u0, u1 = 2 + i, 2 + inext
            l0, l1 = 2 + sides + i, 2 + sides + inext
            faces.append((0, u1, u0))
            faces.append((u0, u1, l0))
            faces.append((u1, l1, l0))
            faces.append((1, l0, l1))
        v_arr = np.array(verts, dtype=np.float32)
        f_arr = np.array(faces, dtype=np.int32)
        e_arr = cls._edges_from_faces(f_arr)
        return cls(vertices=v_arr, edges=e_arr, faces=f_arr)


class Hypercube4D:
    """4D Tesseract projected 4D -> 3D -> 2D with smooth six-plane rotations."""

    def __init__(self) -> None:
        verts = []
        for i in range(16):
            verts.append((
                -1.0 if (i & 1) == 0 else 1.0,
                -1.0 if (i & 2) == 0 else 1.0,
                -1.0 if (i & 4) == 0 else 1.0,
                -1.0 if (i & 8) == 0 else 1.0,
            ))
        self.vertices = np.array(verts, dtype=np.float32)
        edges = []
        for i in range(16):
            for bit in (1, 2, 4, 8):
                j = i ^ bit
                if i < j:
                    edges.append((i, j))
        self.edges = np.array(edges, dtype=np.int32)

    def render(
        self,
        canvas: MotionCanvas,
        t: float,
        center: Tuple[float, float],
        scale: float = 220.0,
        c_outer: RGB = (0, 240, 255),
        c_inner: RGB = (255, 194, 52),
        energy: float = 0.0,
    ) -> None:
        v = self.vertices.copy()
        a_xw = t * 0.85
        a_yz = t * 0.55
        a_zw = t * 0.42
        a_xy = t * 0.25

        def rot_plane(arr: np.ndarray, i: int, j: int, ang: float) -> None:
            c, s = math.cos(ang), math.sin(ang)
            vi = arr[:, i].copy()
            vj = arr[:, j].copy()
            arr[:, i] = vi * c - vj * s
            arr[:, j] = vi * s + vj * c

        rot_plane(v, 0, 3, a_xw)
        rot_plane(v, 1, 2, a_yz)
        rot_plane(v, 2, 3, a_zw)
        rot_plane(v, 0, 1, a_xy)

        # 4D -> 3D perspective
        w_dist = 2.85 - 0.18 * energy
        persp4 = 1.0 / np.maximum(0.4, w_dist - v[:, 3])
        p3 = v[:, :3] * persp4[:, None]

        # 3D -> 2D perspective
        z_dist = 3.1
        persp3 = scale * (1.0 + 0.08 * energy) / np.maximum(0.4, z_dist - p3[:, 2])
        sx = center[0] + p3[:, 0] * persp3
        sy = center[1] + p3[:, 1] * persp3
        depth = p3[:, 2] + v[:, 3] * 0.5

        # Sort edges back-to-front
        e_depths = 0.5 * (depth[self.edges[:, 0]] + depth[self.edges[:, 1]])
        order = np.argsort(e_depths)

        for idx in order:
            a, b = int(self.edges[idx, 0]), int(self.edges[idx, 1])
            d_norm = clamp((float(e_depths[idx]) + 1.2) / 2.4, 0.0, 1.0)
            is_w_edge = (a ^ b) == 8
            col = lerp_color(scale_color(c_inner if is_w_edge else c_outer, 0.45), c_inner if is_w_edge else c_outer, d_norm)
            w_px = 3 if d_norm > 0.62 else 2
            safe_line(canvas.draw, [(sx[a], sy[a]), (sx[b], sy[b])], fill=col, width=w_px)

        # Glowing nodes
        for i in range(16):
            d_norm = clamp((float(depth[i]) + 1.2) / 2.4, 0.0, 1.0)
            r = 2.8 + 3.2 * d_norm + 1.8 * energy
            nc = lerp_color(c_outer, (255, 255, 255), d_norm)
            safe_ellipse(canvas.draw, sx[i] - r, sy[i] - r, sx[i] + r, sy[i] + r, fill=nc)


class Renderer3D:
    """Fast vectorized 3D wireframe & flat-shaded translucent mesh renderer."""

    @staticmethod
    def rotation_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float32)
        my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32)
        mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float32)
        return (mz @ my @ mx).astype(np.float32)

    @classmethod
    def render_mesh(
        cls,
        canvas: MotionCanvas,
        mesh: Mesh3D,
        rx: float,
        ry: float,
        rz: float,
        center: Tuple[float, float] = (WIDTH * 0.5, HEIGHT * 0.5),
        cam_dist: float = 4.2,
        fov: float = 560.0,
        scale: float = 1.0,
        edge_color: RGB = (0, 240, 255),
        face_color: Optional[RGB] = None,
        face_alpha: float = 0.22,
        edge_width: int = 2,
        node_radius: float = 0.0,
        node_color: RGB = (255, 255, 255),
        vertex_displace: Optional[np.ndarray] = None,
    ) -> None:
        verts = mesh.vertices
        if vertex_displace is not None:
            verts = verts * vertex_displace[:, None]
        rot = cls.rotation_matrix(rx, ry, rz)
        v3 = (verts * np.float32(scale)) @ rot.T
        z_cam = v3[:, 2] + np.float32(cam_dist)
        z_safe = np.maximum(z_cam, 0.35)
        inv_z = np.float32(fov) / z_safe
        sx = center[0] + v3[:, 0] * inv_z
        sy = center[1] + v3[:, 1] * inv_z

        # Optional flat-shaded translucent faces on one RGBA layer
        if face_color is not None and mesh.faces is not None and face_alpha > 0.01:
            faces = mesh.faces
            f_z = np.mean(z_cam[faces], axis=1)
            f_order = np.argsort(-f_z)  # painter's order (far to near)
            light = np.array([0.38, -0.58, -0.72], dtype=np.float32)
            light /= np.linalg.norm(light)

            def _draw_faces(d: ImageDraw.ImageDraw) -> None:
                for fi in f_order:
                    idx = faces[fi]
                    if np.any(z_cam[idx] <= 0.35):
                        continue
                    p0, p1, p2 = v3[idx[0]], v3[idx[1]], v3[idx[2]]
                    normal = np.cross(p1 - p0, p2 - p0)
                    n_len = float(np.linalg.norm(normal))
                    if n_len < 1e-6:
                        continue
                    normal /= n_len
                    # Backface cull check using view vector to camera (0, 0, -cam_dist)
                    view = np.array([0.0, 0.0, -1.0], dtype=np.float32)
                    facing = abs(float(np.dot(normal, view)))
                    diff = max(0.18, abs(float(np.dot(normal, light))))
                    lit = scale_color(face_color, 0.45 + 0.75 * diff)
                    pts = [(float(sx[k]), float(sy[k])) for k in idx]
                    if any(abs(px) > 3000 or abs(py) > 3000 for px, py in pts):
                        continue
                    safe_polygon(d, pts, fill=rgba_int(lit, face_alpha * (0.45 + 0.55 * facing)))

            canvas.blend_layer(_draw_faces)

        # Wireframe edges sorted far-to-near
        edges = mesh.edges
        e_z = 0.5 * (z_cam[edges[:, 0]] + z_cam[edges[:, 1]])
        z_min, z_max = float(np.min(e_z)), float(np.max(e_z))
        z_span = max(0.01, z_max - z_min)
        e_order = np.argsort(-e_z)
        for ei in e_order:
            a, b = int(edges[ei, 0]), int(edges[ei, 1])
            if z_cam[a] <= 0.35 or z_cam[b] <= 0.35:
                continue
            if abs(sx[a]) > 2600 or abs(sy[a]) > 2600 or abs(sx[b]) > 2600 or abs(sy[b]) > 2600:
                continue
            near = 1.0 - (float(e_z[ei]) - z_min) / z_span
            col = scale_color(edge_color, 0.36 + 0.72 * near)
            safe_line(canvas.draw, [(float(sx[a]), float(sy[a])), (float(sx[b]), float(sy[b]))], fill=col, width=edge_width)

        if node_radius > 0.5:
            for vi in range(len(v3)):
                if z_cam[vi] <= 0.35 or abs(sx[vi]) > 1800 or abs(sy[vi]) > 1200:
                    continue
                r = node_radius * clamp(cam_dist / float(z_cam[vi]), 0.5, 1.5)
                safe_ellipse(canvas.draw, sx[vi] - r, sy[vi] - r, sx[vi] + r, sy[vi] + r, fill=node_color)

    @staticmethod
    def render_audio_terrain(
        canvas: MotionCanvas,
        t: float,
        bands: np.ndarray,
        palette: Palette,
        horizon_y: float = 250.0,
        energy: float = 0.5,
    ) -> None:
        """Vectorized scrolling 3D cyber-topography displaced by live FFT spectrum."""
        nx, nz = 28, 22
        xs = np.linspace(-6.8, 6.8, nx, dtype=np.float32)
        z_scroll = (t * 4.2) % 1.0
        zs = np.linspace(1.6, 17.5, nz, dtype=np.float32) - np.float32(z_scroll * 0.72)
        gx, gz = np.meshgrid(xs, zs)  # (nz, nx)

        # Map column distance from center to FFT band index
        col_norm = np.abs(xs) / 6.8
        band_idx = np.clip((col_norm * 22.0).astype(np.int32), 0, 31)
        spec_row = bands[band_idx]  # (nx,)

        # Canyon valley in center, towering reactive mountains on flanks
        canyon = np.clip((np.abs(gx) - 1.15) / 3.4, 0.0, 1.0) ** 1.35
        wave = (
            np.sin(gx * 0.85 + gz * 0.55 - t * 2.4) * 0.55
            + np.cos(gx * 1.35 - gz * 0.42 + t * 1.8) * 0.38
        )
        gy = 1.95 - canyon * (1.15 + spec_row[None, :] * (2.25 + energy * 1.2) + 0.65 * wave)
        gy -= np.exp(-((gx * 0.55) ** 2)) * (0.28 * bands[2] * np.sin(gz * 1.2 - t * 5.0))

        fov = 660.0
        inv_z = fov / np.maximum(0.8, gz)
        sx = WIDTH * 0.5 + gx * inv_z
        sy = horizon_y + gy * inv_z

        # Draw back-to-front rows & longitudinal rails
        for r in range(nz - 1, -1, -1):
            depth_t = 1.0 - (r / max(1, nz - 1))  # 1 = closest, 0 = horizon
            row_col = lerp_color(scale_color(palette.secondary, 0.25), palette.primary, depth_t)
            pts = [(float(sx[r, c]), float(sy[r, c])) for c in range(nx)]
            safe_line(canvas.draw, pts, fill=row_col, width=2 if depth_t > 0.55 else 1)

        for c in range(0, nx, 2):
            edge_t = abs(c - nx * 0.5) / (nx * 0.5)
            col = lerp_color(palette.primary, palette.accent, edge_t * 0.7)
            pts = [(float(sx[r, c]), float(sy[r, c])) for r in range(nz - 1, -1, -1)]
            safe_line(canvas.draw, pts, fill=scale_color(col, 0.65), width=1)


# ===========================================================================
# 7. Quarter-Resolution Procedural NumPy Shaders
# ===========================================================================

class ShaderBG:
    """Fast 320x180 vectorized NumPy atmospheric shader fields upscaled smoothly to 1280x720."""

    def __init__(self) -> None:
        x = np.linspace(-WIDTH / HEIGHT, WIDTH / HEIGHT, SHADER_W, dtype=np.float32)
        y = np.linspace(-1.0, 1.0, SHADER_H, dtype=np.float32)
        self.gx, self.gy = np.meshgrid(x, y)
        self.r = np.sqrt(self.gx * self.gx + self.gy * self.gy + 1e-6).astype(np.float32)
        self.theta = np.arctan2(self.gy, self.gx).astype(np.float32)
        self.y_grad = np.broadcast_to(
            np.linspace(0.0, 1.0, SHADER_H, dtype=np.float32)[:, None],
            (SHADER_H, SHADER_W),
        ).copy()

    @staticmethod
    def _to_full(arr_small: np.ndarray) -> Image.Image:
        u8 = np.clip(arr_small, 0.0, 255.0).astype(np.uint8)
        return Image.fromarray(u8, mode="RGB").resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)

    def aurora_field(self, t: float, pal: Palette, energy: float = 0.0) -> Image.Image:
        w1 = np.sin(self.gx * 2.1 + t * 0.75 + np.cos(self.gy * 2.6 - t * 0.45))
        w2 = np.cos(self.gy * 3.1 - t * 0.62 + np.sin(self.gx * 1.7 + t * 0.5))
        ribbon = np.exp(-((self.gy + 0.28 * w1) ** 2) * 3.8)
        glow = np.clip(0.5 + 0.5 * (w1 * 0.55 + w2 * 0.45), 0.0, 1.0)
        rad = np.exp(-self.r * 1.05)

        bg = np.array(pal.bg, dtype=np.float32)[None, None, :]
        bg2 = np.array(pal.bg_alt, dtype=np.float32)[None, None, :]
        c1 = np.array(pal.primary, dtype=np.float32)[None, None, :]
        c2 = np.array(pal.secondary, dtype=np.float32)[None, None, :]

        img = bg * (1.0 - self.y_grad[..., None]) + bg2 * self.y_grad[..., None]
        img += c1 * (ribbon[..., None] * (0.20 + 0.22 * energy))
        img += c2 * ((glow * rad)[..., None] * (0.24 + 0.18 * energy))
        return self._to_full(img)

    def warp_tunnel(self, t: float, pal: Palette, speed: float = 2.6, energy: float = 0.0) -> Image.Image:
        inv_r = 1.25 / (self.r + 0.18)
        rings = 0.5 + 0.5 * np.sin(inv_r * 5.2 - t * speed * 3.2 + np.cos(self.theta * 3.0 + t * 0.7))
        spokes = 0.5 + 0.5 * np.cos(self.theta * 8.0 + inv_r * 1.2 - t * 1.4)
        mask = np.clip(self.r * 1.15, 0.0, 1.0)
        core = np.exp(-self.r * 3.2)

        bg = np.array(pal.bg, dtype=np.float32)[None, None, :]
        c1 = np.array(pal.primary, dtype=np.float32)[None, None, :]
        c2 = np.array(pal.secondary, dtype=np.float32)[None, None, :]
        c3 = np.array(pal.accent, dtype=np.float32)[None, None, :]

        img = bg + c1 * ((rings ** 2.2) * mask)[..., None] * (0.34 + 0.26 * energy)
        img += c2 * ((spokes ** 2.6) * mask)[..., None] * (0.24 + 0.22 * energy)
        img += c3 * core[..., None] * (0.35 + 0.45 * energy)
        return self._to_full(img)

    def contour_waves(self, t: float, pal: Palette, energy: float = 0.0) -> Image.Image:
        field = (
            np.sin(self.gx * 2.4 + t * 0.8) * np.cos(self.gy * 2.2 - t * 0.6)
            + 0.5 * np.sin(self.r * 4.5 - t * 1.7)
        )
        iso = np.exp(-((np.abs(np.sin(field * 5.2))) ** 2) * 28.0)
        bg = np.array(pal.bg, dtype=np.float32)[None, None, :]
        bg2 = np.array(pal.bg_alt, dtype=np.float32)[None, None, :]
        c1 = np.array(pal.primary, dtype=np.float32)[None, None, :]
        c2 = np.array(pal.secondary, dtype=np.float32)[None, None, :]

        img = bg * (1.0 - self.y_grad[..., None]) + bg2 * self.y_grad[..., None]
        img += c1 * iso[..., None] * (0.28 + 0.28 * energy)
        img += c2 * (np.clip(field * 0.5 + 0.5, 0.0, 1.0) * 0.16)[..., None]
        return self._to_full(img)

    def prism_overdrive(self, t: float, pal: Palette, energy: float = 0.0, beat: float = 0.0) -> Image.Image:
        diag = self.gx * 1.4 + self.gy * 0.9
        w1 = np.sin(diag * 3.0 - t * 3.8 + np.sin(self.r * 4.0 - t * 2.5))
        w2 = np.cos(self.gx * 2.2 - self.gy * 2.8 + t * 2.9)
        burst = np.exp(-self.r * (2.2 - 0.8 * beat))

        bg = np.array(pal.bg, dtype=np.float32)[None, None, :]
        c1 = np.array(pal.primary, dtype=np.float32)[None, None, :]
        c2 = np.array(pal.secondary, dtype=np.float32)[None, None, :]
        c3 = np.array(pal.accent, dtype=np.float32)[None, None, :]

        img = bg.copy()
        img = img + c1 * (np.clip(w1, 0.0, 1.0) ** 1.8)[..., None] * (0.36 + 0.32 * energy)
        img += c2 * (np.clip(w2, 0.0, 1.0) ** 1.8)[..., None] * (0.34 + 0.30 * energy)
        img += c3 * burst[..., None] * (0.25 + 0.40 * beat)
        return self._to_full(img)

    def studio_backdrop(self, pal: Palette, glow_pos: Tuple[float, float] = (0.0, 0.0), strength: float = 0.32) -> Image.Image:
        dx = self.gx - glow_pos[0]
        dy = self.gy - glow_pos[1]
        d = np.sqrt(dx * dx + dy * dy + 1e-6)
        pool = np.exp(-(d * d) * 1.45)
        bg = np.array(pal.bg, dtype=np.float32)[None, None, :]
        bg2 = np.array(pal.bg_alt, dtype=np.float32)[None, None, :]
        c1 = np.array(pal.primary, dtype=np.float32)[None, None, :]
        img = bg * (1.0 - self.y_grad[..., None]) + bg2 * self.y_grad[..., None]
        img += c1 * pool[..., None] * np.float32(strength)
        return self._to_full(img)


# ===========================================================================
# 8. Deterministic Particles, Flow Ribbons, Geometric Widgets & HUD
# ===========================================================================

class StarfieldWarp:
    """Deterministic 3D radial warp starfield (seek-safe, vectorized)."""

    def __init__(self, count: int = 220, seed: int = 52) -> None:
        rng = np.random.default_rng(seed)
        ang = rng.uniform(0.0, 2.0 * math.pi, count).astype(np.float32)
        rad = rng.uniform(0.18, 2.2, count).astype(np.float32)
        self.x = np.cos(ang) * rad
        self.y = np.sin(ang) * rad * 0.72
        self.z0 = rng.uniform(0.0, 1.0, count).astype(np.float32)
        self.tint = rng.uniform(0.0, 1.0, count).astype(np.float32)

    def render(
        self,
        canvas: MotionCanvas,
        t: float,
        speed: float = 0.55,
        c1: RGB = (0, 240, 255),
        c2: RGB = (255, 255, 255),
        trail: float = 0.045,
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.01:
            return
        z = (self.z0 - t * speed) % 1.0
        z = np.maximum(z, 0.03)
        z_prev = np.minimum(1.0, z + trail)

        cx, cy = WIDTH * 0.5, HEIGHT * 0.5
        fov = 560.0
        x1 = cx + (self.x / z) * fov
        y1 = cy + (self.y / z) * fov
        x0 = cx + (self.x / z_prev) * fov
        y0 = cy + (self.y / z_prev) * fov

        for i in range(len(z)):
            if x1[i] < -40 or x1[i] > WIDTH + 40 or y1[i] < -40 or y1[i] > HEIGHT + 40:
                continue
            bright = clamp((1.0 - float(z[i])) * 1.25, 0.1, 1.0) * alpha
            col = scale_color(lerp_color(c1, c2, float(self.tint[i])), bright)
            w = 3 if z[i] < 0.22 else (2 if z[i] < 0.55 else 1)
            safe_line(canvas.draw, [(float(x0[i]), float(y0[i])), (float(x1[i]), float(y1[i]))], fill=col, width=w)


class FloatingSparks:
    """Deterministic floating bokeh/ember particles with optional vortex convergence."""

    def __init__(self, count: int = 110, seed: int = 520) -> None:
        rng = np.random.default_rng(seed)
        self.px = rng.uniform(0.0, WIDTH, count).astype(np.float32)
        self.py = rng.uniform(0.0, HEIGHT, count).astype(np.float32)
        self.vx = rng.uniform(-18.0, 18.0, count).astype(np.float32)
        self.vy = rng.uniform(-55.0, -14.0, count).astype(np.float32)
        self.rad = rng.uniform(1.6, 5.2, count).astype(np.float32)
        self.phase = rng.uniform(0.0, 2.0 * math.pi, count).astype(np.float32)
        self.mix = rng.uniform(0.0, 1.0, count).astype(np.float32)

    def render(
        self,
        canvas: MotionCanvas,
        t: float,
        c1: RGB,
        c2: RGB,
        converge: float = 0.0,
        alpha: float = 0.85,
    ) -> None:
        if alpha <= 0.01:
            return
        x = (self.px + self.vx * t + np.sin(t * 1.4 + self.phase) * 24.0) % WIDTH
        y = (self.py + self.vy * t) % HEIGHT
        if converge > 0.001:
            e = clamp(converge, 0.0, 0.96)
            x = x * (1.0 - e) + (WIDTH * 0.5) * e
            y = y * (1.0 - e) + (HEIGHT * 0.5) * e

        for i in range(len(x)):
            twinkle = 0.55 + 0.45 * math.sin(t * 3.8 + float(self.phase[i]))
            col = scale_color(lerp_color(c1, c2, float(self.mix[i])), twinkle * alpha)
            r = float(self.rad[i]) * (0.85 + 0.35 * twinkle)
            safe_ellipse(canvas.draw, float(x[i]) - r, float(y[i]) - r, float(x[i]) + r, float(y[i]) + r, fill=col)


def draw_silk_ribbons(
    canvas: MotionCanvas,
    t: float,
    c1: RGB,
    c2: RGB,
    c3: RGB,
    center_y: float = HEIGHT * 0.5,
    amp: float = 120.0,
    strands: int = 9,
    energy: float = 0.0,
) -> None:
    """Multi-strand harmonic silk flow ribbons."""
    xs = np.linspace(-20.0, WIDTH + 20.0, 96, dtype=np.float32)
    xn = xs / np.float32(WIDTH)
    env = np.sin(np.clip(xn, 0.0, 1.0) * math.pi) ** 0.7

    for s in range(strands):
        frac = s / max(1, strands - 1)
        ph = frac * 1.9 + t * (0.95 + 0.15 * frac)
        y = (
            center_y
            + (frac - 0.5) * 95.0
            + env * amp * (1.0 + 0.35 * energy) * (
                0.65 * np.sin(xn * 5.2 + ph)
                + 0.35 * np.cos(xn * 9.6 - t * 1.65 + frac * 3.1)
            )
        )
        col = lerp_color(c1, c2, frac) if frac < 0.5 else lerp_color(c2, c3, (frac - 0.5) * 2.0)
        pts = [(float(xs[i]), float(y[i])) for i in range(len(xs))]
        w = 3 if s == strands // 2 else (2 if abs(s - strands // 2) <= 2 else 1)
        safe_line(canvas.draw, pts, fill=scale_color(col, 0.55 + 0.45 * (1.0 - abs(frac - 0.5) * 1.6)), width=w)


def draw_shockwave(
    canvas: MotionCanvas,
    cx: float,
    cy: float,
    age: float,
    duration: float,
    max_r: float,
    color: RGB,
    sides: int = 0,
    rot: float = 0.0,
) -> None:
    if age < 0.0 or age > duration:
        return
    p = clamp(age / duration)
    e = Easing.out_expo(p)
    r = max_r * e
    fade = (1.0 - p) ** 1.5
    col = scale_color(color, fade)
    w = max(1, int(round(7.0 * (1.0 - p) + 1.0)))
    if sides >= 3:
        pts = regular_polygon_pts(cx, cy, r, sides, rot + p * 35.0)
        pts.append(pts[0])
        safe_line(canvas.draw, pts, fill=col, width=w)
    else:
        safe_ellipse(canvas.draw, cx - r, cy - r, cx + r, cy + r, outline=col, width=w)


def draw_tech_grid(canvas: MotionCanvas, color: RGB, step: int = 64, offset_x: float = 0.0, offset_y: float = 0.0) -> None:
    ox = int(offset_x) % step
    oy = int(offset_y) % step
    for x in range(ox, WIDTH, step):
        safe_line(canvas.draw, [(x, 0), (x, HEIGHT)], fill=color, width=1)
    for y in range(oy, HEIGHT, step):
        safe_line(canvas.draw, [(0, y), (WIDTH, y)], fill=color, width=1)


def draw_broadcast_hud(
    canvas: MotionCanvas,
    ktext: KineticText,
    t: float,
    frame_idx: int,
    act_num: int,
    act_label: str,
    pal: Palette,
    audio_rms: float,
    opacity: float = 1.0,
) -> None:
    """Minimal, high-precision Japanese broadcast HUD chrome."""
    if opacity <= 0.02:
        return
    c_line = scale_color(pal.muted, 0.55 * opacity)
    c_hi = scale_color(pal.primary, 0.90 * opacity)
    c_txt = scale_color(pal.text, 0.78 * opacity)

    # Corner registration brackets
    m = 26
    blen = 18
    for (cx, cy, dx, dy) in (
        (m, m, blen, blen),
        (WIDTH - m, m, -blen, blen),
        (m, HEIGHT - m, blen, -blen),
        (WIDTH - m, HEIGHT - m, -blen, -blen),
    ):
        safe_line(canvas.draw, [(cx, cy), (cx + dx, cy)], fill=c_hi, width=2)
        safe_line(canvas.draw, [(cx, cy), (cx, cy + dy)], fill=c_hi, width=2)

    # Timecode TC HH:MM:SS:FF
    sec_int = int(t)
    mins = sec_int // 60
    secs = sec_int % 60
    ff = frame_idx % FPS
    tc = f"TC 00:{mins:02d}:{secs:02d}:{ff:02d}"

    ktext.draw_text(canvas, "FABLE 5.2 ENGINE", 56, 36, 13, c_hi, role="mono", align="left", valign="center", alpha=opacity)
    ktext.draw_text(canvas, f"// ACT 0{act_num}  {act_label}", 206, 36, 13, c_txt, role="mono", align="left", valign="center", alpha=opacity * 0.85)
    ktext.draw_text(canvas, f"{tc}  |  128 BPM", WIDTH - 56, 36, 13, c_txt, role="mono", align="right", valign="center", alpha=opacity)

    # Bottom subtle timeline progress bar & live RMS meter
    bar_x0, bar_x1, bar_y = 56, WIDTH - 56, HEIGHT - 32
    safe_line(canvas.draw, [(bar_x0, bar_y), (bar_x1, bar_y)], fill=c_line, width=2)
    prog_x = lerp(bar_x0, bar_x1, clamp(t / DURATION))
    safe_line(canvas.draw, [(bar_x0, bar_y), (prog_x, bar_y)], fill=c_hi, width=2)
    safe_ellipse(canvas.draw, prog_x - 3, bar_y - 3, prog_x + 3, bar_y + 3, fill=pal.accent)

    # Compact 8-bar audio level meter at bottom-right
    mx = WIDTH - 140
    my = HEIGHT - 46
    for i in range(8):
        active = audio_rms >= (i + 1) / 9.0
        col = pal.accent if (active and i >= 6) else (pal.primary if active else scale_color(pal.muted, 0.3))
        safe_rect(canvas.draw, mx + i * 10, my - 5, mx + i * 10 + 6, my + 2, fill=scale_color(col, opacity))


# ===========================================================================
# 9. Post-Processing Pipeline (Bloom, CA, Vignette, Scanlines, Grain, Bars)
# ===========================================================================

@dataclass
class PostFXParams:
    bloom_strength: float = 0.42
    bloom_thresh: float = 135.0
    bloom_radius: float = 5.5
    chromatic_px: float = 0.0
    vignette: float = 0.42
    scanlines: float = 0.045
    grain: float = 5.5
    flash: float = 0.0
    exposure: float = 1.0
    letterbox_px: int = 0
    invert_mix: float = 0.0


class PostFX:
    """Fast vectorized optical post-processing stack."""

    def __init__(self) -> None:
        # Precompute vignette falloff (720, 1280, 1)
        x = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)
        y = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)
        gx, gy = np.meshgrid(x, y)
        r2 = np.clip(gx * gx * 0.78 + gy * gy * 1.05, 0.0, 1.8)
        self._vig_falloff = np.clip((r2 - 0.25) * 0.72, 0.0, 0.92).astype(np.float32)[..., None]

        # Precompute subtle scanline vector (720, 1, 1)
        sl = np.zeros((HEIGHT, 1, 1), dtype=np.float32)
        sl[1::2, 0, 0] = 1.0
        self._scanline_vec = sl

        # Precompute fast tile-sliceable film grain sheet (HEIGHT+64, WIDTH+64, 1)
        rng = np.random.default_rng(5252)
        self._grain_sheet = rng.uniform(-1.0, 1.0, (HEIGHT + 64, WIDTH + 64, 1)).astype(np.float32)

    def apply(self, img: Image.Image, params: PostFXParams, frame_idx: int) -> np.ndarray:
        arr = np.asarray(img, dtype=np.uint8)

        # 1. Fast slice-based horizontal Chromatic Aberration
        dx = int(round(params.chromatic_px))
        if dx > 0:
            dx = min(dx, 24)
            ca = arr.copy()
            ca[:, dx:, 0] = arr[:, :-dx, 0]
            ca[:, :-dx, 2] = arr[:, dx:, 2]
            arr = ca

        buf = arr.astype(np.float32)

        # 2. Quarter-resolution Optical Bloom
        if params.bloom_strength > 0.01:
            small = img.resize((SHADER_W, SHADER_H), RESAMPLE_BILINEAR)
            s_arr = np.asarray(small, dtype=np.float32)
            lum = s_arr[..., 0] * 0.299 + s_arr[..., 1] * 0.587 + s_arr[..., 2] * 0.114
            denom = max(1.0, 255.0 - params.bloom_thresh)
            mask = np.clip((lum - params.bloom_thresh) / denom, 0.0, 1.0)
            emissive = np.clip(s_arr * (mask[..., None] ** 1.15) * 1.45, 0.0, 255.0).astype(np.uint8)
            glow_img = Image.fromarray(emissive, mode="RGB").filter(
                ImageFilter.GaussianBlur(radius=params.bloom_radius)
            )
            glow_full = np.asarray(glow_img.resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR), dtype=np.float32)
            buf += glow_full * np.float32(params.bloom_strength)

        # 3. Optional Brutalist Editorial Inversion Flash
        if params.invert_mix > 0.01:
            im = np.float32(clamp(params.invert_mix))
            buf = buf * (1.0 - im) + (255.0 - np.clip(buf, 0.0, 255.0)) * im

        # 4. Exposure & Flash Lift
        if abs(params.exposure - 1.0) > 0.005:
            buf *= np.float32(params.exposure)
        if params.flash > 0.005:
            buf += np.float32(params.flash * 255.0)

        # 5. Vignette & Scanlines
        if params.vignette > 0.005:
            buf *= (np.float32(1.0) - np.float32(params.vignette) * self._vig_falloff)
        if params.scanlines > 0.002:
            buf *= (np.float32(1.0) - np.float32(params.scanlines) * self._scanline_vec)

        # 6. Animated Film Grain (fast sheet slice)
        if params.grain > 0.1:
            ox = (frame_idx * 19) % 64
            oy = (frame_idx * 31) % 64
            buf += self._grain_sheet[oy:oy + HEIGHT, ox:ox + WIDTH] * np.float32(params.grain)

        # 7. Anamorphic Cinema Letterbox Bars
        bh = max(0, min(HEIGHT // 2 - 2, int(round(params.letterbox_px))))
        if bh > 0:
            buf[:bh, :, :] = 0.0
            buf[HEIGHT - bh:, :, :] = 0.0

        return np.clip(buf, 0.0, 255.0).astype(np.uint8)


# ===========================================================================
# 10. Non-Linear Scene Transitions
# ===========================================================================

class Transitions:
    """Broadcast-grade non-linear compositing transitions."""

    @staticmethod
    def apply(
        kind: str,
        img_a: Image.Image,
        img_b: Image.Image,
        progress: float,
        accent: RGB = (0, 240, 255),
        frame_idx: int = 0,
    ) -> Image.Image:
        p = clamp(progress, 0.0, 1.0)
        if p <= 0.001:
            return img_a
        if p >= 0.999:
            return img_b

        if kind == "slice_wipe":
            a = np.asarray(img_a, dtype=np.uint8)
            b = np.asarray(img_b, dtype=np.uint8)
            out = a.copy()
            strips = 10
            sh = HEIGHT // strips
            ac = np.array(accent, dtype=np.uint8)
            for i in range(strips):
                y0 = i * sh
                y1 = HEIGHT if i == strips - 1 else (i + 1) * sh
                local_p = clamp((p * 1.45) - (i / strips) * 0.45)
                e = Easing.snap_out(local_p)
                cut_x = int(round(WIDTH * e))
                if i % 2 == 0:
                    if cut_x > 0:
                        out[y0:y1, :cut_x] = b[y0:y1, :cut_x]
                    if 4 < cut_x < WIDTH - 4:
                        out[y0:y1, cut_x - 4:cut_x + 4] = ac
                else:
                    rx = WIDTH - cut_x
                    if rx < WIDTH:
                        out[y0:y1, rx:] = b[y0:y1, rx:]
                    if 4 < rx < WIDTH - 4:
                        out[y0:y1, rx - 4:rx + 4] = ac
            return Image.fromarray(out, mode="RGB")

        if kind == "zoom_punch":
            e = Easing.dramatic(p)
            if p < 0.5:
                u = p * 2.0
                z = 1.0 + 0.34 * Easing.in_cubic(u)
                cw, ch = int(WIDTH / z), int(HEIGHT / z)
                x0, y0 = (WIDTH - cw) // 2, (HEIGHT - ch) // 2
                res = img_a.crop((x0, y0, x0 + cw, y0 + ch)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)
            else:
                u = (p - 0.5) * 2.0
                z = 1.24 - 0.24 * Easing.out_expo(u)
                cw, ch = int(WIDTH / z), int(HEIGHT / z)
                x0, y0 = (WIDTH - cw) // 2, (HEIGHT - ch) // 2
                res = img_b.crop((x0, y0, x0 + cw, y0 + ch)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)
            # Peak luminous flash at midpoint
            flash = math.sin(p * math.pi) ** 3 * 0.55
            if flash > 0.02:
                arr = np.asarray(res, dtype=np.float32) + np.float32(flash * 255.0)
                return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
            return res

        if kind == "hex_iris":
            e = Easing.in_out_quint(p)
            mask = Image.new("L", (WIDTH, HEIGHT), 0)
            md = ImageDraw.Draw(mask)
            r = e * 820.0
            if r > 2.0:
                pts = regular_polygon_pts(WIDTH * 0.5, HEIGHT * 0.5, r, 6, rot_deg=e * 90.0)
                safe_polygon(md, pts, fill=255)
            out = Image.composite(img_b, img_a, mask)
            if 4.0 < r < 790.0:
                od = ImageDraw.Draw(out)
                pts = regular_polygon_pts(WIDTH * 0.5, HEIGHT * 0.5, r, 6, rot_deg=e * 90.0)
                pts.append(pts[0])
                safe_line(od, pts, fill=accent, width=4)
            return out

        if kind == "glitch_cut":
            a = np.asarray(img_a, dtype=np.uint8)
            b = np.asarray(img_b, dtype=np.uint8)
            out = (a if p < 0.5 else b).copy()
            bands = 16
            bh = HEIGHT // bands
            for i in range(bands):
                h_val = ((i * 37 + frame_idx * 13) % 100) / 100.0
                y0 = i * bh
                y1 = HEIGHT if i == bands - 1 else (i + 1) * bh
                src = b if h_val < p else a
                shift = int(round(((h_val - 0.5) * 90.0) * math.sin(p * math.pi)))
                out[y0:y1] = np.roll(src[y0:y1], shift, axis=1)
            return Image.fromarray(out, mode="RGB")

        if kind == "curtain_slam":
            # Sweeping diagonal editorial accent curtain
            e = Easing.dramatic(p)
            cx = int(round((e * 1.45 - 0.22) * WIDTH))
            a = np.asarray(img_a, dtype=np.uint8)
            b = np.asarray(img_b, dtype=np.uint8)
            out = a.copy()
            ac = np.array(accent, dtype=np.uint8)
            band_w = int(round(130 * math.sin(p * math.pi) + 16))
            for y in range(0, HEIGHT, 4):
                slant = int((y - HEIGHT * 0.5) * 0.25)
                x_cut = clamp(cx + slant, 0, WIDTH)
                ix = int(x_cut)
                y1 = min(HEIGHT, y + 4)
                if ix > 0:
                    out[y:y1, :ix] = b[y:y1, :ix]
                bx0 = max(0, ix - band_w // 2)
                bx1 = min(WIDTH, ix + band_w // 2)
                if bx1 > bx0:
                    out[y:y1, bx0:bx1] = ac
            return Image.fromarray(out, mode="RGB")

        if kind == "radial_flash":
            base = Image.blend(img_a, img_b, Easing.smoothstep(p))
            flare = (math.sin(p * math.pi) ** 2.0) * 0.92
            arr = np.asarray(base, dtype=np.float32) + np.float32(flare * 255.0)
            return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

        return Image.blend(img_a, img_b, Easing.smoothstep(p))


# ===========================================================================
# 11. Scene Context & The 8 Showcase Acts ("Fable 5.2 の本気")
# ===========================================================================

@dataclass
class FrameContext:
    t: float
    frame_idx: int
    audio: AudioTelemetry
    shaders: ShaderBG
    ktext: KineticText
    stars: StarfieldWarp
    sparks: FloatingSparks
    ico_mesh: Mesh3D
    torus_mesh: Mesh3D
    crystal_mesh: Mesh3D
    hypercube: Hypercube4D

    @property
    def rms(self) -> float:
        return float(self.audio.rms[self.frame_idx])

    @property
    def bass(self) -> float:
        return float(self.audio.bass[self.frame_idx])

    @property
    def mid(self) -> float:
        return float(self.audio.mid[self.frame_idx])

    @property
    def high(self) -> float:
        return float(self.audio.high[self.frame_idx])

    @property
    def kick(self) -> float:
        return float(self.audio.kick[self.frame_idx])

    @property
    def snare(self) -> float:
        return float(self.audio.snare[self.frame_idx])

    @property
    def bands(self) -> np.ndarray:
        return self.audio.bands[self.frame_idx]

    @property
    def waveform(self) -> np.ndarray:
        return self.audio.waveform[self.frame_idx]

    @property
    def beat_phase(self) -> float:
        return float(self.audio.beat_phase[self.frame_idx])


# --- ACT 0: SYSTEM BOOT & SILENT TENSION (0.0s - 15.0s) ---

def render_act0_boot(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["boot"]
    bg = ctx.shaders.studio_backdrop(pal, glow_pos=(0.0, 0.0), strength=0.18 + 0.25 * clamp(lt / 12.0))
    canvas = MotionCanvas(bg)

    # Subtle calibrated grid waking up
    grid_a = clamp((lt - 0.8) / 2.2)
    if grid_a > 0.02:
        draw_tech_grid(canvas, scale_color(pal.primary, 0.08 * grid_a), step=64)

    # Horizontal laser aperture line at start (0.0 - 2.2s)
    open_p = Easing.out_expo(clamp(lt / 2.2))
    bar_h = int(round((1.0 - open_p) * (HEIGHT * 0.49)))

    if lt < 2.5:
        beam_w = WIDTH * Easing.out_expo(clamp(lt / 0.9))
        beam_a = clamp(1.0 - max(0.0, lt - 1.2) / 1.3)
        safe_line(
            canvas.draw,
            [(WIDTH * 0.5 - beam_w * 0.5, HEIGHT * 0.5), (WIDTH * 0.5 + beam_w * 0.5, HEIGHT * 0.5)],
            fill=scale_color(pal.primary, beam_a),
            width=3,
        )

    # Floating subtle embers
    ctx.sparks.render(canvas, ctx.t, pal.primary, pal.secondary, converge=0.0, alpha=0.45 * open_p)

    # Concentric calibrated telemetry rings spinning up (2.0s - 15.0s)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5
    ring_p = SPRING_SILKY.evaluate(max(0.0, lt - 1.8))
    if ring_p > 0.01:
        r_outer = (225.0 + 18.0 * ctx.kick) * ring_p
        r_mid = (165.0 + 12.0 * ctx.bass) * ring_p
        safe_ellipse(canvas.draw, cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer, outline=scale_color(pal.primary, 0.32), width=1)
        a0 = (lt * 42.0) % 360.0
        safe_arc(canvas.draw, cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer, a0, a0 + 75, fill=pal.primary, width=3)
        safe_arc(canvas.draw, cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer, a0 + 180, a0 + 235, fill=pal.accent, width=3)
        a1 = (-lt * 65.0) % 360.0
        safe_arc(canvas.draw, cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid, a1, a1 + 115, fill=pal.secondary, width=2)

        # Precision radial degree ticks
        for k in range(36):
            ang = math.radians(k * 10.0 + lt * 8.0)
            tlen = 12.0 if (k % 3 == 0) else 5.0
            r0 = r_outer + 8.0
            r1 = r0 + tlen
            safe_line(
                canvas.draw,
                [(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0), (cx + math.cos(ang) * r1, cy + math.sin(ang) * r1)],
                fill=scale_color(pal.primary, 0.55 if k % 3 == 0 else 0.25),
                width=2 if k % 3 == 0 else 1,
            )

    # Emerging 3D geodesic core seed (5.5s - 15.0s)
    if lt > 5.2:
        core_sp = SPRING_BOUNCY.evaluate(lt - 5.2)
        c_scale = (0.95 + 0.14 * ctx.bass + 0.25 * clamp((lt - 11.25) / 3.75)) * core_sp
        Renderer3D.render_mesh(
            canvas, ctx.ico_mesh,
            rx=lt * 0.55, ry=lt * 0.85, rz=lt * 0.22,
            center=(cx, cy), cam_dist=4.2, fov=540.0, scale=c_scale,
            edge_color=lerp_color(pal.primary, pal.accent, clamp((lt - 11.25) / 3.75)),
            face_color=pal.secondary, face_alpha=0.14, edge_width=2,
            node_radius=2.4, node_color=(255, 255, 255),
        )

    # Left terminal boot log (1.5s - 11.0s)
    boot_lines = [
        (1.4, "SYS.BOOT // FABLE_CORE_5.2"),
        (2.3, "VECTOR_ENGINE .... [ONLINE]"),
        (3.2, "3D/4D_PROJECTION . [LOCKED]"),
        (4.1, "STEREO_DSP_128BPM  [SYNCED]"),
        (5.0, "OPTICAL_POST_FX .. [ARMED]"),
        (6.4, "LIMITER_STATUS ... [STANDBY]"),
    ]
    log_fade = clamp(1.0 - max(0.0, lt - 11.5) / 1.5)
    for idx, (t0, line) in enumerate(boot_lines):
        if lt >= t0 and log_fade > 0.02:
            txt = decode_string(line, clamp((lt - t0) / 0.65), seed=ctx.frame_idx + idx)
            ctx.ktext.draw_text(
                canvas, txt, 76, 170 + idx * 28, 15,
                pal.primary if idx == 0 else pal.muted,
                role="mono", align="left", alpha=0.92 * log_fade,
            )

    # Vertical Japanese thesis on right margin (3.8s - 12.2s)
    if 3.6 < lt < 12.6:
        va = clamp(1.0 - max(0.0, lt - 11.2) / 1.2)
        ctx.ktext.draw_vertical(
            canvas, "限界を、書き換える。", WIDTH - 108, 155, 32, pal.text,
            t_local=lt - 3.6, stagger=0.06, spacing=1.22, role="bold", alpha=0.95 * va,
        )
        safe_line(
            canvas.draw,
            [(WIDTH - 142, 145), (WIDTH - 142, 145 + 340 * Easing.out_expo(clamp((lt - 3.8) / 1.2)))],
            fill=scale_color(pal.accent, va),
            width=2,
        )

    # Center decoded brand preview (7.5s - 11.2s)
    if 7.4 < lt < 11.4:
        p_in = clamp((lt - 7.4) / 0.85)
        p_out = clamp(1.0 - max(0.0, lt - 10.7) / 0.65)
        label = decode_string("FABLE 5.2", p_in, seed=ctx.frame_idx)
        ctx.ktext.draw_text(
            canvas, label, cx, cy + 255, 42, pal.text,
            role="bold", align="center", tracking=lerp(18.0, 8.0, Easing.out_expo(p_in)), alpha=p_out,
        )

    # Final Ignition Countdown on Bar 7 (13.125s - 15.0s, synced to the 4 snare beats!)
    if lt >= 13.125:
        beat_idx = int((lt - 13.125) / BEAT_SEC)
        local_b = ((lt - 13.125) % BEAT_SEC) / BEAT_SEC
        labels = ["03", "02", "01", "GO"]
        lbl = labels[min(3, beat_idx)]
        sp = SPRING_BOUNCY.evaluate(local_b * 0.6)
        sz = int(124 + 44 * (1.0 - local_b))
        draw_shockwave(canvas, cx, cy, local_b * BEAT_SEC, BEAT_SEC * 0.95, 460.0, pal.accent if beat_idx == 3 else pal.primary, sides=6)
        ctx.ktext.draw_glitch_text(canvas, lbl, cx, cy, sz, (255, 255, 255), intensity=0.55 * (1.0 - local_b), seed=ctx.frame_idx)
        ctx.ktext.draw_text(canvas, "IGNITION SEQUENCE // 本気モード起動", cx, cy + 120, 20, pal.accent, role="bold", alpha=clamp(sp))

    draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 0, "SYSTEM BOOT", pal, ctx.rms, opacity=open_p * 0.85)

    riser = clamp((lt - 11.25) / 3.75)
    fx = PostFXParams(
        bloom_strength=0.45 + 0.45 * riser + 0.25 * ctx.snare,
        bloom_thresh=130.0,
        chromatic_px=1.5 * riser + 5.5 * ctx.snare,
        vignette=0.48,
        scanlines=0.055,
        grain=5.5,
        flash=0.14 * ctx.snare if lt >= 13.125 else 0.0,
        letterbox_px=max(bar_h, 36 if lt > 2.2 else bar_h),
    )
    return canvas.image, fx


# --- ACT 1: TITLE DROP — 「Fable 5.2 の本気」 (15.0s - 30.0s) ---

def render_act1_title(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["tokyo"]
    bg = ctx.shaders.aurora_field(ctx.t, pal, energy=0.35 + 0.65 * ctx.kick)
    canvas = MotionCanvas(bg)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Diagonal kinetic speed grid lines
    shift = (lt * 95.0) % 80.0
    for k in range(-6, 22):
        x0 = k * 80.0 + shift
        safe_line(canvas.draw, [(x0, 0), (x0 - 220, HEIGHT)], fill=scale_color(pal.primary, 0.10), width=1)

    # Impact shockwave right on drop (lt == 0.0)
    draw_shockwave(canvas, cx, cy, lt, 1.2, 760.0, pal.primary, sides=0)
    draw_shockwave(canvas, cx, cy, lt - 0.14, 1.1, 640.0, pal.secondary, sides=6, rot=15.0)

    # Phase 1A (0.0 - 5.625s, 3 bars): MASSIVE HERO TITLE LOCKUP
    if lt < 5.7:
        fade_out = clamp(1.0 - max(0.0, lt - 5.1) / 0.55)
        # Giant scrolling hollow editorial echo typography behind hero
        echo_x = cx + math.sin(lt * 1.4) * 36.0
        for row_i, ry in enumerate((155, 360, 565)):
            dir_s = 1 if row_i % 2 == 0 else -1
            ex = ((lt * 110.0 * dir_s) % 620.0) - 310.0
            ctx.ktext.draw_text(
                canvas, "FABLE 5.2  FABLE 5.2", cx + ex, ry, 138, pal.primary,
                role="bold", align="center", alpha=0.14 * fade_out,
                stroke_width=2, stroke_color=pal.primary, fill_transparent=True,
            )

        # Geometric hero frame box expanding with spring
        sp_box = SPRING_SNAPPY.evaluate(lt)
        bw = 940.0 * sp_box
        bh = 250.0 * sp_box
        pulse = 1.0 + 0.025 * ctx.kick
        bw *= pulse
        bh *= pulse
        canvas.blend_layer(lambda d: safe_rounded_rect(
            d, cx - bw * 0.5, cy - bh * 0.5, cx + bw * 0.5, cy + bh * 0.5, 16,
            fill=rgba_int(pal.bg, 0.72 * fade_out),
            outline=rgba_int(pal.primary, 0.85 * fade_out), width=2,
        ))

        # Accent vermilion tag above title
        ctx.ktext.draw_pill_badge(
            canvas, "FULL THROTTLE MOTION SHOWCASE", cx, cy - 82,
            bg=pal.secondary, fg=(255, 255, 255), border=pal.accent,
            size=16, role="mono", alpha=clamp(lt / 0.35) * fade_out,
        )

        # HERO JAPANESE TITLE: 「Fable 5.2 の本気」
        ctx.ktext.draw_masked_reveal(
            canvas, "Fable 5.2 の本気", cx, cy + 8, 86, pal.text,
            progress=clamp((lt - 0.12) / 0.75), direction="up", role="bold",
            tracking_start=16.0, alpha=fade_out, shadow=True,
        )

        # Subtitle beneath
        ctx.ktext.draw_masked_reveal(
            canvas, "最高レベルのモーショングラフィックスを、純粋コードで。", cx, cy + 82, 24, pal.primary,
            progress=clamp((lt - 0.45) / 0.75), direction="up", role="regular", alpha=fade_out * 0.95,
        )

        # Red Japanese hanko/seal square stamp on right side
        if lt > 0.65:
            st_p = SPRING_BOUNCY.evaluate(lt - 0.65)
            sx, sy = cx + 415, cy - 72
            sr = 30.0 * st_p
            safe_rounded_rect(canvas.draw, sx - sr, sy - sr, sx + sr, sy + sr, 6, fill=pal.secondary, outline=pal.accent, width=2)
            ctx.ktext.draw_text(canvas, "本気", sx, sy, int(max(10, 22 * st_p)), (255, 255, 255), role="bold", alpha=fade_out)

    # Phase 1B (5.625 - 11.25s, 3 bars): KINETIC MANIFESTO TRILOGY (1 bar each!)
    elif lt < 11.25:
        sub_t = lt - 5.625
        card_idx = min(2, int(sub_t / BAR_SEC))
        ct = sub_t - card_idx * BAR_SEC
        entries = [
            ("01", "速度", "VECTORIZED PRECISION", "全3750フレームを高速演算で描き切る。", pal.primary),
            ("02", "表現", "PROCEDURAL CINEMA", "光学ブルーム・物理スプリング・多層演出。", pal.secondary),
            ("03", "構造", "PURE CODE MOTION", "映像も立体も音響も、すべてが一つの設計図。", pal.accent),
        ]
        num, kanji, eng, desc, col = entries[card_idx]

        # Dynamic split screen geometric panel
        split_e = Easing.snap_out(clamp(ct / 0.45))
        panel_w = int(round(520 * split_e))
        canvas.blend_layer(lambda d: safe_rect(d, 0, 0, panel_w, HEIGHT, fill=rgba_int(scale_color(col, 0.22), 0.78)))
        safe_line(canvas.draw, [(panel_w, 0), (panel_w, HEIGHT)], fill=col, width=4)

        # Giant index watermark
        ctx.ktext.draw_text(canvas, num, 110, 150, 160, col, role="bold", align="left", alpha=0.22, stroke_width=2, fill_transparent=True)
        # Giant Kanji Pillar on left panel
        ctx.ktext.draw_masked_reveal(canvas, kanji, 260, cy + 10, 154, (255, 255, 255), clamp(ct / 0.48), direction="up", shadow=True)

        # Right side manifesto copy + kinetic geometric bar
        rx = 590
        bar_len = 560 * Easing.out_expo(clamp(ct / 0.55))
        safe_rect(canvas.draw, rx, cy - 92, rx + bar_len, cy - 86, fill=col)
        ctx.ktext.draw_masked_reveal(canvas, eng, rx, cy - 42, 46, col, clamp((ct - 0.08) / 0.52), direction="left", align="left")
        ctx.ktext.draw_masked_reveal(canvas, desc, rx, cy + 32, 28, pal.text, clamp((ct - 0.20) / 0.55), direction="up", align="left", role="regular")

        # Animated kinetic pulse bars underneath
        for bi in range(16):
            bh = 10.0 + 78.0 * float(ctx.bands[bi * 2])
            bx = rx + bi * 34
            safe_rect(canvas.draw, bx, cy + 165 - bh, bx + 20, cy + 165, fill=lerp_color(col, pal.text, bi / 16.0))

    # Phase 1C (11.25 - 15.0s, 2 bars): SWISS-TOKYO POSTER GRID + ENGINE MODULES
    else:
        sub_t = lt - 11.25
        # Animated vertical Japanese centerpiece + bouncing feature badges
        ctx.ktext.draw_vertical(
            canvas, "すべてのフレームに、意志を宿す。", cx - 340, 105, 36, pal.text,
            t_local=sub_t, stagger=0.045, spacing=1.08, role="bold",
        )
        # Right kinetic grid of engine capabilities
        badges = [
            ("SPRING PHYSICS", pal.primary),
            ("CUBIC BEZIER", pal.secondary),
            ("4D PROJECTION", pal.accent),
            ("QUARTER-RES BLOOM", pal.primary),
            ("128BPM STEREO DSP", pal.secondary),
            ("FFT AUDIO SYNC", pal.accent),
        ]
        for idx, (label, bcol) in enumerate(badges):
            col_i = idx % 2
            row_i = idx // 2
            sp = SPRING_BOUNCY.evaluate(max(0.0, sub_t - 0.12 * idx))
            bx = 610 + col_i * 290
            by = 210 + row_i * 125 + (1.0 - sp) * 60.0
            if sp > 0.01:
                ctx.ktext.draw_pill_badge(
                    canvas, label, bx, by, bg=pal.bg_alt, fg=pal.text, border=bcol,
                    size=18, role="mono", pad_x=22, pad_y=14, alpha=clamp(sp),
                )
        # Closing portal ring anticipating Act 2
        if sub_t > 2.6:
            p_zoom = Easing.in_cubic(clamp((sub_t - 2.6) / 1.15))
            r = lerp(520.0, 80.0, p_zoom)
            pts = regular_polygon_pts(cx, cy, r, 6, rot_deg=p_zoom * 60.0)
            pts.append(pts[0])
            safe_line(canvas.draw, pts, fill=pal.primary, width=4)

    ctx.sparks.render(canvas, ctx.t, pal.primary, pal.accent, alpha=0.55)
    draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 1, "FABLE 5.2 の本気", pal, ctx.rms, opacity=0.92)

    fx = PostFXParams(
        bloom_strength=0.48 + 0.25 * ctx.kick,
        bloom_thresh=130.0,
        chromatic_px=3.5 * ctx.kick + (5.0 if lt < 0.3 else 0.0),
        vignette=0.38,
        scanlines=0.04,
        grain=5.0,
        flash=0.22 * clamp(1.0 - lt / 0.25) + 0.06 * ctx.kick,
        letterbox_px=24,
    )
    return canvas.image, fx


# --- ACT 2: 3D GEOMETRIC ARCHITECTURE & 4D HYPERCUBE (30.0s - 45.0s) ---

def render_act2_3d_arch(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["architect"]
    bg = ctx.shaders.contour_waves(ctx.t, pal, energy=0.30 + 0.55 * ctx.mid)
    canvas = MotionCanvas(bg)
    cx, cy = WIDTH * 0.5 + 115.0, HEIGHT * 0.5

    # Gyroscope orbital astrolabe rings behind 3D subject
    for ri, (rad, spd, col) in enumerate((
        (255.0, 26.0, pal.primary),
        (210.0, -40.0, pal.secondary),
        (305.0, 14.0, pal.accent),
    )):
        rr = rad + 12.0 * ctx.kick * (1 if ri % 2 == 0 else -1)
        a0 = (ctx.t * spd + ri * 90.0) % 360.0
        safe_ellipse(canvas.draw, cx - rr, cy - rr, cx + rr, cy + rr, outline=scale_color(col, 0.22), width=1)
        safe_arc(canvas.draw, cx - rr, cy - rr, cx + rr, cy + rr, a0, a0 + 100.0, fill=col, width=3)

    # First half (0 - 7.5s): 4D TESSERACT (HYPERCUBE) PROJECTION
    if lt < 7.5:
        enter = SPRING_SILKY.evaluate(lt)
        ctx.hypercube.render(
            canvas, ctx.t, center=(cx, cy), scale=265.0 * enter,
            c_outer=pal.primary, c_inner=pal.accent, energy=ctx.kick,
        )
        # Left editorial chapter stack
        ctx.ktext.draw_pill_badge(canvas, "CHAPTER 01 // 4D TESSERACT", 76, 130, pal.bg_alt, pal.primary, pal.primary, 14, align="left")
        ctx.ktext.draw_masked_reveal(canvas, "次元構造", 76, 220, 74, pal.text, clamp(lt / 0.65), align="left", shadow=True)
        ctx.ktext.draw_masked_reveal(canvas, "エンジン", 76, 300, 74, pal.primary, clamp((lt - 0.14) / 0.65), align="left", shadow=True)
        ctx.ktext.draw_masked_reveal(canvas, "多次元プロジェクション演算", 76, 376, 24, pal.accent, clamp((lt - 0.30) / 0.65), align="left", role="regular")

        # Live 4D Matrix Telemetry Readout
        xw_deg = (ctx.t * 48.7) % 360.0
        zw_deg = (ctx.t * 24.1) % 360.0
        lines = [
            f"VERTICES_4D : 16  |  EDGES : 32",
            f"ROT_XW      : {xw_deg:06.2f} DEG",
            f"ROT_ZW      : {zw_deg:06.2f} DEG",
            f"PERSP_W     : {2.85 - 0.18 * ctx.kick:05.3f}",
        ]
        for i, ln in enumerate(lines):
            ctx.ktext.draw_text(canvas, ln, 76, 445 + i * 26, 15, pal.muted, role="mono", align="left")

    # Second half (7.5 - 15.0s): SHADED 3D TORUS + ORBITING GEODESIC CORE
    else:
        st = lt - 7.5
        sp = SPRING_SNAPPY.evaluate(st)
        draw_shockwave(canvas, cx, cy, st, 0.9, 540.0, pal.accent, sides=8)

        # Render faceted shaded 3D Torus
        Renderer3D.render_mesh(
            canvas, ctx.torus_mesh,
            rx=ctx.t * 0.68, ry=ctx.t * 0.92, rz=ctx.t * 0.34,
            center=(cx, cy), cam_dist=4.5, fov=620.0, scale=(0.98 + 0.08 * ctx.kick) * sp,
            edge_color=pal.primary, face_color=pal.secondary, face_alpha=0.22, edge_width=2,
        )
        # Inner counter-rotating crystal
        Renderer3D.render_mesh(
            canvas, ctx.crystal_mesh,
            rx=-ctx.t * 0.9, ry=ctx.t * 1.4, rz=ctx.t * 0.5,
            center=(cx, cy), cam_dist=4.5, fov=620.0, scale=(0.46 + 0.12 * ctx.high) * sp,
            edge_color=pal.accent, face_color=pal.accent, face_alpha=0.26, edge_width=2,
            node_radius=3.0, node_color=(255, 255, 255),
        )

        ctx.ktext.draw_pill_badge(canvas, "CHAPTER 01B // SHADED GEOMETRY", 76, 130, pal.bg_alt, pal.accent, pal.accent, 14, align="left")
        ctx.ktext.draw_masked_reveal(canvas, "立体造形の", 76, 220, 68, pal.text, clamp(st / 0.65), align="left", shadow=True)
        ctx.ktext.draw_masked_reveal(canvas, "完全制御。", 76, 298, 68, pal.accent, clamp((st - 0.14) / 0.65), align="left", shadow=True)
        ctx.ktext.draw_masked_reveal(canvas, "深度ソート + 指向性シェーディング", 76, 374, 22, pal.primary, clamp((st - 0.28) / 0.65), align="left", role="regular")

        # Animated scrolling spec ticker bar along bottom
        ticker = "FABLE 5.2 VECTORIZED 3D PIPELINE  ///  DEPTH-SORTED FACETS  ///  ZERO EXTERNAL 3D ENGINE  ///  NUMPY MATRIX CORE  ///  "
        tx = WIDTH - ((st * 150.0) % 1400.0)
        ctx.ktext.draw_text(canvas, ticker + ticker, tx, HEIGHT - 76, 15, scale_color(pal.primary, 0.72), role="mono", align="left")

    ctx.sparks.render(canvas, ctx.t, pal.primary, pal.accent, alpha=0.45)
    draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 2, "3D ARCHITECTURE", pal, ctx.rms)

    fx = PostFXParams(
        bloom_strength=0.46 + 0.26 * ctx.kick,
        bloom_thresh=125.0,
        chromatic_px=2.5 * ctx.kick + 1.8 * ctx.snare,
        vignette=0.40,
        scanlines=0.045,
        grain=4.8,
        letterbox_px=20,
    )
    return canvas.image, fx


# --- ACT 3: AUDIO-REACTIVE SPECTRUM & CYBER TERRAIN (45.0s - 60.0s) ---

def render_act3_telemetry(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["telemetry"]
    bg = ctx.shaders.aurora_field(ctx.t, pal, energy=0.35 + 0.60 * ctx.bass)
    canvas = MotionCanvas(bg)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Phase 3A (0.0 - 7.5s): 360-DEGREE CIRCULAR HARMONIC AUDIO VISUALIZER
    if lt < 7.5:
        sp = SPRING_SILKY.evaluate(lt)
        # Beat-reactive expanding shockwaves
        beat_age = ctx.beat_phase * BEAT_SEC
        draw_shockwave(canvas, cx, cy, beat_age, BEAT_SEC * 1.15, 420.0, pal.primary, sides=0)

        # 64 radial mirrored spectrum bars driven by live 32-band FFT!
        base_r = (138.0 + 26.0 * ctx.bass) * sp
        n_bars = 64
        for i in range(n_bars):
            band_i = i if i < 32 else (63 - i)
            val = float(ctx.bands[band_i])
            ang = (2.0 * math.pi * i / n_bars) - math.pi * 0.5 + ctx.t * 0.18
            bar_len = (18.0 + val * 165.0) * sp
            x0 = cx + math.cos(ang) * base_r
            y0 = cy + math.sin(ang) * base_r
            x1 = cx + math.cos(ang) * (base_r + bar_len)
            y1 = cy + math.sin(ang) * (base_r + bar_len)
            col = lerp_color(pal.primary, pal.accent if val > 0.58 else pal.secondary, clamp(val * 1.1))
            safe_line(canvas.draw, [(x0, y0), (x1, y1)], fill=col, width=5)
            # Floating peak cap dot
            px = cx + math.cos(ang) * (base_r + bar_len + 10.0)
            py = cy + math.sin(ang) * (base_r + bar_len + 10.0)
            safe_ellipse(canvas.draw, px - 2.5, py - 2.5, px + 2.5, py + 2.5, fill=(255, 255, 255))

        # Inner live oscilloscope ring (64 waveform samples!)
        wf = ctx.waveform
        ring_pts: List[Tuple[float, float]] = []
        for i in range(len(wf)):
            ang = 2.0 * math.pi * i / len(wf)
            rr = (86.0 + float(wf[i]) * 48.0) * sp
            ring_pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
        if ring_pts:
            ring_pts.append(ring_pts[0])
            safe_line(canvas.draw, ring_pts, fill=pal.accent, width=3)

        # Center telemetry readout
        ctx.ktext.draw_text(canvas, f"{int(ctx.rms * 100):02d}%", cx, cy - 10, 38, (255, 255, 255), role="mono")
        ctx.ktext.draw_text(canvas, "AUDIO SYNC", cx, cy + 26, 13, pal.primary, role="mono")

        # Left & Right crisp chapter titles
        ctx.ktext.draw_pill_badge(canvas, "CHAPTER 02 // REALTIME FFT", 72, 124, pal.bg_alt, pal.primary, pal.primary, 14, align="left")
        ctx.ktext.draw_masked_reveal(canvas, "音と光、", 72, 200, 56, pal.text, clamp(lt / 0.6), align="left")
        ctx.ktext.draw_masked_reveal(canvas, "完全同期。", 72, 266, 56, pal.accent, clamp((lt - 0.14) / 0.6), align="left")

        ctx.ktext.draw_vertical(
            canvas, "波形がそのまま映像になる。", WIDTH - 94, 150, 28, pal.text,
            t_local=lt - 0.35, stagger=0.04, spacing=1.18, alpha=0.92,
        )

        # Live Bass / Mid / High vertical meters bottom-left
        for mi, (lbl, val, mcol) in enumerate((
            ("LOW", ctx.bass, pal.primary),
            ("MID", ctx.mid, pal.secondary),
            ("HI", ctx.high, pal.accent),
        )):
            mx = 76 + mi * 76
            my_bot = 595
            mh = 120.0 * val
            safe_rect(canvas.draw, mx, my_bot - 125, mx + 44, my_bot, outline=scale_color(mcol, 0.4), width=1)
            safe_rect(canvas.draw, mx + 4, my_bot - mh, mx + 40, my_bot - 2, fill=mcol)
            ctx.ktext.draw_text(canvas, lbl, mx + 22, my_bot + 18, 13, pal.muted, role="mono")

    # Phase 3B (7.5 - 15.0s): 3D AUDIO-REACTIVE CYBER TERRAIN + LIVE WAVEFORM MONITOR
    else:
        st = lt - 7.5
        # Glowing sun / horizon orb pulsing to bass
        sun_r = 105.0 + 22.0 * ctx.kick
        safe_ellipse(canvas.draw, cx - sun_r, 205 - sun_r, cx + sun_r, 205 + sun_r, fill=scale_color(pal.secondary, 0.35), outline=pal.accent, width=3)
        # Horizontal synthwave slice cutouts across sun
        for sy in range(160, 290, 18):
            safe_line(canvas.draw, [(cx - sun_r - 5, sy), (cx + sun_r + 5, sy)], fill=pal.bg, width=4)

        # 3D Reactive Wireframe Topography
        Renderer3D.render_audio_terrain(canvas, ctx.t, ctx.bands, pal, horizon_y=235.0, energy=ctx.rms)

        # Top-center bold headline over horizon
        ctx.ktext.draw_masked_reveal(canvas, "音響連動・リアルタイム地形", cx, 118, 46, pal.text, clamp(st / 0.65), shadow=True)
        ctx.ktext.draw_text(canvas, "32-BAND LOGARITHMIC FFT DISPLACEMENT  //  44.1KHZ STEREO SYNTH", cx, 166, 15, pal.primary, role="mono")

        # Floating telemetry callouts pointing to reactive terrain peaks
        peak_x = 240 + 40 * math.sin(ctx.t * 1.8)
        peak_y = 430 - 95 * ctx.bass
        safe_ellipse(canvas.draw, peak_x - 6, peak_y - 6, peak_x + 6, peak_y + 6, outline=pal.accent, width=2)
        safe_line(canvas.draw, [(peak_x, peak_y), (peak_x - 55, peak_y - 52), (peak_x - 165, peak_y - 52)], fill=pal.accent, width=2)
        ctx.ktext.draw_text(canvas, f"PEAK +{ctx.bass * 18.0:04.1f}dB", peak_x - 165, peak_y - 68, 14, pal.accent, role="mono", align="left")

        # Bottom-right live oscilloscope card
        ox0, oy0, ox1, oy1 = WIDTH - 380, 520, WIDTH - 64, 640
        canvas.blend_layer(lambda d: safe_rounded_rect(d, ox0, oy0, ox1, oy1, 10, fill=rgba_int(pal.bg, 0.78), outline=rgba_int(pal.primary, 0.75), width=2))
        wf = ctx.waveform
        w_pts = [(lerp(ox0 + 14, ox1 - 14, i / (len(wf) - 1)), (oy0 + oy1) * 0.5 + float(wf[i]) * 44.0) for i in range(len(wf))]
        safe_line(canvas.draw, w_pts, fill=pal.accent, width=2)
        ctx.ktext.draw_text(canvas, "LIVE OSCILLOSCOPE", ox0 + 14, oy0 + 16, 12, pal.primary, role="mono", align="left")

    draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 3, "AUDIO TELEMETRY", pal, ctx.rms)

    fx = PostFXParams(
        bloom_strength=0.52 + 0.28 * ctx.kick,
        bloom_thresh=122.0,
        chromatic_px=3.0 * ctx.kick + 2.0 * ctx.snare,
        vignette=0.38,
        scanlines=0.05,
        grain=5.0,
        letterbox_px=20,
    )
    return canvas.image, fx


# --- ACT 4: CALM BEFORE THE STORM & MASSIVE RISER (60.0s - 75.0s) ---

def render_act4_calm_riser(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["calm"]
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Phase 4A (0.0 - 7.5s): POETIC SILENCE, SILK RIBBONS & ANAMORPHIC CINEMA BARS
    if lt < 7.5:
        bg = ctx.shaders.aurora_field(ctx.t * 0.65, pal, energy=0.22 + 0.25 * ctx.rms)
        canvas = MotionCanvas(bg)
        draw_silk_ribbons(canvas, ctx.t * 0.75, pal.primary, pal.secondary, pal.accent, center_y=cy + 20, amp=115.0, strands=11, energy=ctx.rms * 0.6)
        ctx.sparks.render(canvas, ctx.t * 0.6, pal.primary, (255, 255, 255), converge=0.0, alpha=0.80)

        # Poetic phrase 1 (0.4 - 3.9s)
        if lt < 4.1:
            a1 = clamp((lt - 0.3) / 0.8) * clamp(1.0 - max(0.0, lt - 3.3) / 0.75)
            ctx.ktext.draw_masked_reveal(canvas, "静寂の中に、", cx, cy - 12, 62, pal.text, clamp((lt - 0.3) / 1.1), tracking_start=12.0, alpha=a1, shadow=True)
            ctx.ktext.draw_text(canvas, "IN THE STILLNESS BEFORE IGNITION", cx, cy + 54, 16, pal.primary, role="mono", tracking=5.0, alpha=a1 * 0.85)
        # Poetic phrase 2 (3.9 - 7.5s)
        else:
            st = lt - 3.9
            a2 = clamp(st / 0.75) * clamp(1.0 - max(0.0, st - 3.0) / 0.55)
            ctx.ktext.draw_masked_reveal(canvas, "次元の壁を越える力が眠る。", cx, cy - 12, 54, pal.primary, clamp(st / 1.0), tracking_start=8.0, alpha=a2, shadow=True)
            ctx.ktext.draw_text(canvas, "POWER BEYOND THE LIMITER AWAITS", cx, cy + 54, 16, pal.text, role="mono", tracking=4.5, alpha=a2 * 0.82)

        # Smooth anamorphic 2.35:1 cinema bars breathing in
        bars = int(lerp(20, 72, Easing.in_out_sine(clamp(lt / 1.8))))
        fx = PostFXParams(
            bloom_strength=0.58,
            bloom_thresh=128.0,
            bloom_radius=6.8,
            chromatic_px=0.5,
            vignette=0.52,
            scanlines=0.025,
            grain=6.0,
            letterbox_px=bars,
        )
        return canvas.image, fx

    # Phase 4B (7.5 - 15.0s): MASSIVE ACCELERATING RISER TO 75.0s OVERDRIVE DROP!
    rt = lt - 7.5
    u = clamp(rt / 7.5)  # 0.0 -> 1.0 tension curve
    u_pow = u * u

    # Brief 3-frame dead-black impact anticipation right before 75.0s!
    if rt >= 7.36:
        black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        return black, PostFXParams(bloom_strength=0.0, vignette=0.0, scanlines=0.0, grain=0.0, letterbox_px=0)

    bg = ctx.shaders.warp_tunnel(ctx.t, pal, speed=1.4 + 4.8 * u_pow, energy=0.35 + 1.15 * u_pow)
    canvas = MotionCanvas(bg)

    # Converging vortex embers sucked into center singularity
    ctx.sparks.render(canvas, ctx.t * (1.0 + 3.0 * u), pal.primary, pal.secondary, converge=u * 0.90, alpha=0.95)
    ctx.stars.render(canvas, ctx.t, speed=0.4 + 2.2 * u_pow, c1=pal.primary, c2=(255, 255, 255), trail=0.04 + 0.09 * u, alpha=0.85 * u)

    # Spinning converging hexagonal containment rings
    for k in range(5):
        rr = lerp(440.0 - k * 55.0, 95.0 + k * 28.0, Easing.in_quad(u)) + 16.0 * ctx.snare
        rot = ctx.t * (35.0 + 180.0 * u_pow) * (1 if k % 2 == 0 else -1)
        pts = regular_polygon_pts(cx, cy, rr, 6, rot_deg=rot)
        pts.append(pts[0])
        col = lerp_color(pal.primary, pal.secondary, k / 4.0)
        safe_line(canvas.draw, pts, fill=col, width=2 + int(u * 2))

    # Central singularity core swelling
    core_r = 18.0 + 95.0 * u_pow + 22.0 * ctx.snare
    safe_ellipse(canvas.draw, cx - core_r, cy - core_r, cx + core_r, cy + core_r, fill=lerp_color(pal.secondary, (255, 255, 255), u))

    # Rapid kinetic warning phrases escalating with the snare roll!
    shake_x = math.sin(ctx.t * 68.0) * 14.0 * u_pow
    shake_y = math.cos(ctx.t * 54.0) * 10.0 * u_pow
    if u < 0.36:
        phrase, sub = "準備はいいか。", "SYSTEM OUTPUT : 120%"
    elif u < 0.70:
        phrase, sub = "リミッター解除。", "WARNING // OVERDRIVE ENGAGED"
    else:
        phrase, sub = "本気、解放。", "LIMITER : OFF  ///  MAX POWER"

    ctx.ktext.draw_glitch_text(
        canvas, phrase, cx + shake_x, cy - 12 + shake_y,
        int(76 + 26 * u), (255, 255, 255), intensity=0.25 + 0.75 * u_pow, seed=ctx.frame_idx,
    )
    ctx.ktext.draw_pill_badge(
        canvas, sub, cx, cy + 92, bg=pal.secondary if u > 0.5 else pal.bg_alt,
        fg=(255, 255, 255), border=pal.primary, size=17,
    )

    # Anamorphic cinema bars dramatically retracting wide open!
    bars = int(round(72 * (1.0 - Easing.in_expo(u))))
    fx = PostFXParams(
        bloom_strength=0.55 + 0.85 * u_pow + 0.25 * ctx.snare,
        bloom_thresh=110.0,
        bloom_radius=6.5,
        chromatic_px=2.0 + 11.0 * u_pow + 4.0 * ctx.snare,
        vignette=0.44,
        scanlines=0.05 + 0.04 * u,
        grain=5.5 + 3.0 * u,
        flash=0.28 * ctx.snare * u,
        letterbox_px=bars,
    )
    return canvas.image, fx


# --- ACT 5: 「本気解放」 OVERDRIVE CLIMAX (75.0s - 97.5s, 22.5s!) ---

def render_act5_overdrive(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["overdrive"]
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Phase 5A (0.0 - 7.5s): EXPLOSIVE DROP + 「本気解放」 + TWIN ENERGY HELIX
    if lt < 7.5:
        bg = ctx.shaders.prism_overdrive(ctx.t, pal, energy=0.70 + 0.50 * ctx.rms, beat=ctx.kick)
        canvas = MotionCanvas(bg)
        ctx.stars.render(canvas, ctx.t, speed=1.45 + 0.65 * ctx.kick, c1=pal.secondary, c2=pal.accent, trail=0.085)

        # Massive radial shockwaves on drop & every bar
        draw_shockwave(canvas, cx, cy, lt, 1.35, 900.0, (255, 255, 255), sides=0)
        draw_shockwave(canvas, cx, cy, lt - 0.12, 1.25, 780.0, pal.secondary, sides=6, rot=30.0)
        bar_age = lt % BAR_SEC
        draw_shockwave(canvas, cx, cy, bar_age, 0.72, 560.0, pal.primary, sides=0)

        # Twin DNA Energy Ribbons twisting horizontally across the frame
        xs = np.linspace(0, WIDTH, 90, dtype=np.float32)
        xn = xs / np.float32(WIDTH)
        for strand in (0, 1):
            ph = strand * math.pi + ctx.t * 4.2
            ys = cy + np.sin(xn * 9.5 - ph) * (150.0 + 48.0 * ctx.kick)
            col = pal.secondary if strand == 0 else pal.primary
            pts = [(float(xs[i]), float(ys[i])) for i in range(len(xs))]
            safe_line(canvas.draw, pts, fill=col, width=4)
            # Energy rungs connecting strands
            if strand == 0:
                ys2 = cy + np.sin(xn * 9.5 - (ph + math.pi)) * (150.0 + 48.0 * ctx.kick)
                for i in range(0, len(xs), 6):
                    safe_line(canvas.draw, [(float(xs[i]), float(ys[i])), (float(xs[i]), float(ys2[i]))], fill=scale_color(pal.accent, 0.65), width=2)

        # Giant rainbow-prism outlined echo behind hero kanji
        for ei in (3, 2, 1):
            ec = hsv_to_rgb255((ctx.t * 0.35 + ei * 0.16) % 1.0, 0.85, 1.0)
            off = ei * (12.0 + 10.0 * ctx.kick)
            ctx.ktext.draw_text(canvas, "本気解放", cx, cy - off, 146, ec, role="bold", alpha=0.32, stroke_width=3, fill_transparent=True)
            ctx.ktext.draw_text(canvas, "本気解放", cx, cy + off, 146, ec, role="bold", alpha=0.32, stroke_width=3, fill_transparent=True)

        # Hero Impact Typography with beat-synced camera punch!
        sp = SPRING_BOUNCY.evaluate(lt)
        hero_sz = int((142 + 16 * ctx.kick) * clamp(sp, 0.3, 1.2))
        ctx.ktext.draw_glitch_text(canvas, "本気解放", cx, cy - 8, hero_sz, (255, 255, 255), intensity=0.45 * ctx.kick + 0.35 * ctx.snare, seed=ctx.frame_idx)
        ctx.ktext.draw_pill_badge(
            canvas, "FABLE 5.2 OVERDRIVE  ///  FULL POWER UNLEASHED", cx, cy + 112,
            bg=pal.bg, fg=pal.accent, border=pal.secondary, size=18, pad_x=26, pad_y=10,
        )

    # Phase 5B (7.5 - 15.0s): HYPERSPACE PRISM CRYSTAL & MANDALA POWER STATEMENTS
    elif lt < 15.0:
        st = lt - 7.5
        bg = ctx.shaders.warp_tunnel(ctx.t, pal, speed=3.6, energy=0.65 + 0.65 * ctx.kick)
        canvas = MotionCanvas(bg)
        ctx.stars.render(canvas, ctx.t, speed=1.85, c1=pal.primary, c2=pal.secondary, trail=0.10)

        # Symmetrical kaleidoscopic neon mandala rings synced to 128 BPM kick
        for k in range(4):
            rr = 140.0 + k * 75.0 + 28.0 * ctx.kick
            sides = 6 + (k % 2) * 2
            rot = ctx.t * (38.0 + k * 20.0) * (1 if k % 2 == 0 else -1)
            pts = regular_polygon_pts(cx, cy, rr, sides, rot_deg=rot)
            pts.append(pts[0])
            col = hsv_to_rgb255((ctx.t * 0.25 + k * 0.22) % 1.0, 0.9, 1.0)
            safe_line(canvas.draw, pts, fill=col, width=3)

        # Audio-displaced 3D Prism Crystal Monolith spinning center stage!
        n_v = len(ctx.crystal_mesh.vertices)
        disp = np.ones(n_v, dtype=np.float32) + np.float32(0.16 * ctx.kick)
        Renderer3D.render_mesh(
            canvas, ctx.crystal_mesh,
            rx=ctx.t * 0.95, ry=ctx.t * 1.55, rz=ctx.t * 0.42,
            center=(cx, cy), cam_dist=3.9, fov=640.0, scale=1.08 + 0.14 * ctx.bass,
            edge_color=(255, 255, 255), face_color=pal.primary, face_alpha=0.32,
            edge_width=3, node_radius=4.0, node_color=pal.accent, vertex_displace=disp,
        )

        # Rhythmic Japanese power statements cycling every 2.5s
        stmts = [
            ("妥協なき演算美。", "UNCOMPROMISING PROCEDURAL CRAFT"),
            ("一秒三十枚の芸術。", "THIRTY MASTERPIECES EVERY SECOND"),
            ("限界突破・FABLE 5.2", "BEYOND EVERY CREATIVE BOUNDARY"),
        ]
        si = min(2, int(st / 2.5))
        sl = st - si * 2.5
        jp_s, en_s = stmts[si]
        # Clean top/bottom banner lockups framing the crystal
        ctx.ktext.draw_masked_reveal(canvas, jp_s, cx, 118, 66, (255, 255, 255), clamp(sl / 0.42), shadow=True)
        ctx.ktext.draw_pill_badge(canvas, en_s, cx, HEIGHT - 102, pal.bg, pal.secondary, pal.primary, size=17)

    # Phase 5C (15.0 - 22.5s): MULTI-PANEL BROADCAST SPLIT-SCREEN SHOWCASE (4 LIVE VIEWPORTS!)
    else:
        st = lt - 15.0
        bg = ctx.shaders.studio_backdrop(pal, strength=0.25)
        canvas = MotionCanvas(bg)

        # Animated split-screen dividers gliding with spring physics
        sp_div = SPRING_SNAPPY.evaluate(st)
        mid_x = int(lerp(WIDTH * 0.35, WIDTH * 0.50, 0.5 + 0.5 * math.sin(st * 0.9)))
        mid_y = int(HEIGHT * 0.50)

        # Subtle tinted panel backgrounds
        panels = [
            (28, 64, mid_x - 10, mid_y - 10, pal.secondary, "VP-01 // GEODESIC 3D"),
            (mid_x + 10, 64, WIDTH - 28, mid_y - 10, pal.primary, "VP-02 // LIVE SPECTRUM"),
            (28, mid_y + 10, mid_x - 10, HEIGHT - 56, pal.accent, "VP-03 // KINETIC TYPE"),
            (mid_x + 10, mid_y + 10, WIDTH - 28, HEIGHT - 56, (185, 110, 255), "VP-04 // HARMONIC ORBIT"),
        ]
        for (x0, y0, x1, y1, pcol, plbl) in panels:
            safe_rounded_rect(canvas.draw, x0, y0, x1, y1, 12, fill=(10, 12, 24), outline=pcol, width=2)
            ctx.ktext.draw_text(canvas, plbl, x0 + 16, y0 + 20, 13, pcol, role="mono", align="left")

        # VP-01: Spinning 3D Icosahedron
        p1x, p1y = (28 + mid_x - 10) * 0.5, (64 + mid_y - 10) * 0.5 + 10
        Renderer3D.render_mesh(
            canvas, ctx.ico_mesh,
            rx=ctx.t * 1.1, ry=ctx.t * 1.4, rz=ctx.t * 0.5,
            center=(p1x, p1y), cam_dist=4.5, fov=420.0, scale=(0.82 + 0.14 * ctx.kick) * sp_div,
            edge_color=pal.secondary, face_color=pal.primary, face_alpha=0.18, edge_width=2,
        )

        # VP-02: Live 32-Band Spectrum Equalizer
        x0, y0, x1, y1 = mid_x + 26, 100, WIDTH - 44, mid_y - 26
        bw = max(4.0, (x1 - x0) / 32.0)
        for bi in range(32):
            v = float(ctx.bands[bi])
            bh = v * (y1 - y0 - 16)
            bx = x0 + bi * bw
            col = lerp_color(pal.primary, pal.accent, bi / 31.0)
            safe_rect(canvas.draw, bx + 1, y1 - bh, bx + bw - 2, y1, fill=col)

        # VP-03: Kinetic Scrolling Japanese Editorial Typography
        p3x, p3y = (28 + mid_x - 10) * 0.5, (mid_y + 10 + HEIGHT - 56) * 0.5 + 8
        words = ["超絶技巧", "精密演出", "完全制御", "本気解放"]
        w_cur = words[int(st / BEAT_SEC) % len(words)]
        ctx.ktext.draw_glitch_text(canvas, w_cur, p3x, p3y - 14, 62, pal.accent, intensity=0.45 * ctx.kick, seed=ctx.frame_idx)
        ctx.ktext.draw_text(canvas, "MULTI-LAYER COMPOSITOR", p3x, p3y + 46, 15, pal.text, role="mono")

        # VP-04: Glowing Harmonic Lissajous Ribbon Orbit
        p4x, p4y = (mid_x + 10 + WIDTH - 28) * 0.5, (mid_y + 10 + HEIGHT - 56) * 0.5 + 10
        rx_a = (WIDTH - 28 - mid_x - 50) * 0.38
        ry_a = (HEIGHT - 56 - mid_y - 46) * 0.36
        l_pts: List[Tuple[float, float]] = []
        for k in range(120):
            u_l = k / 119.0 * 2.0 * math.pi
            lx = p4x + math.sin(u_l * 3.0 + ctx.t * 2.4) * rx_a * (0.9 + 0.12 * ctx.kick)
            ly = p4y + math.sin(u_l * 4.0 - ctx.t * 1.9) * ry_a
            l_pts.append((lx, ly))
        safe_line(canvas.draw, l_pts, fill=(210, 145, 255), width=3)
        safe_ellipse(canvas.draw, l_pts[-1][0] - 6, l_pts[-1][1] - 6, l_pts[-1][0] + 6, l_pts[-1][1] + 6, fill=(255, 255, 255))

        # Floating center diamond emblem tying all 4 viewports together
        d_pts = regular_polygon_pts(mid_x, mid_y, 38.0 + 8.0 * ctx.kick, 4, rot_deg=0.0)
        safe_polygon(canvas.draw, d_pts, fill=pal.primary, outline=(255, 255, 255))
        ctx.ktext.draw_text(canvas, "5.2", mid_x, mid_y, 20, (255, 255, 255), role="bold")

    draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 5, "OVERDRIVE CLIMAX", pal, ctx.rms, opacity=0.88)

    fx = PostFXParams(
        bloom_strength=0.65 + 0.38 * ctx.kick,
        bloom_thresh=115.0,
        bloom_radius=6.2,
        chromatic_px=4.5 * ctx.kick + 3.0 * ctx.snare + (10.0 if lt < 0.25 else 0.0),
        vignette=0.34,
        scanlines=0.04,
        grain=5.2,
        flash=0.45 * clamp(1.0 - lt / 0.22) + 0.09 * ctx.kick,
        letterbox_px=0,
    )
    return canvas.image, fx


# --- ACT 6: ENGINE ARCHITECTURE & VELOCITY MONTAGE (97.5s - 112.5s) ---

def render_act6_montage(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["editorial"]
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Phase 6A (0.0 - 7.5s, 4 bars = 1 bar per engine pillar): LIVE ENGINE MODULE CARDS!
    if lt < 7.5:
        card_i = min(3, int(lt / BAR_SEC))
        ct = lt - card_i * BAR_SEC
        bg = ctx.shaders.studio_backdrop(pal, glow_pos=(-0.35 if card_i % 2 == 0 else 0.35, 0.0), strength=0.35)
        canvas = MotionCanvas(bg)
        draw_tech_grid(canvas, scale_color(pal.primary, 0.07), step=48)

        modules = [
            ("ENGINE 01", "スプリング物理 & ベジェ曲線", "ANALYTICAL SPRING + CUBIC BEZIER GRAPH", pal.primary),
            ("ENGINE 02", "キネティック・タイポグラフィ", "MASKED REVEALS · TATEGAKI · GLITCH DECODE", pal.secondary),
            ("ENGINE 03", "プロシージャル 3D & シェーダー", "NUMPY VECTORIZED MESHES · QUARTER-RES FX", pal.accent),
            ("ENGINE 04", "リアルタイム音響合成 & DSP", "128 BPM STEREO SYNTH · SIDECHAIN · PING-PONG", (120, 255, 195)),
        ]
        tag, jp_t, en_t, mcol = modules[card_i]

        # Header section
        ctx.ktext.draw_pill_badge(canvas, tag, 84, 118, pal.bg_alt, mcol, mcol, 16, align="left")
        ctx.ktext.draw_masked_reveal(canvas, jp_t, 84, 192, 54, pal.text, clamp(ct / 0.45), align="left", shadow=True)
        ctx.ktext.draw_text(canvas, en_t, 84, 248, 16, mcol, role="mono", align="left")

        # Live interactive visual demo stage below header!
        sx0, sy0, sx1, sy1 = 84, 288, WIDTH - 84, HEIGHT - 96
        canvas.blend_layer(lambda d: safe_rounded_rect(d, sx0, sy0, sx1, sy1, 14, fill=rgba_int(pal.bg, 0.72), outline=rgba_int(mcol, 0.8), width=2))

        if card_i == 0:
            # Live animated Spring + Bezier curve graph with racing glowing spheres!
            gx0, gy0, gx1, gy1 = sx0 + 48, sy0 + 48, sx1 - 48, sy1 - 48
            safe_line(canvas.draw, [(gx0, gy1), (gx1, gy1)], fill=pal.muted, width=2)
            safe_line(canvas.draw, [(gx0, gy0), (gx0, gy1)], fill=pal.muted, width=2)
            u_cur = clamp(ct / (BAR_SEC * 0.85))
            pts_sp, pts_bz = [], []
            for k in range(80):
                uk = k / 79.0
                px = lerp(gx0, gx1, uk)
                py_sp = lerp(gy1, gy0 + 36, SPRING_BOUNCY.evaluate(uk * 1.15))
                py_bz = lerp(gy1, gy0 + 36, Easing.snap_out(uk))
                pts_sp.append((px, py_sp))
                pts_bz.append((px, py_bz))
            safe_line(canvas.draw, pts_bz, fill=pal.secondary, width=3)
            safe_line(canvas.draw, pts_sp, fill=mcol, width=4)
            # Racing indicator dots
            rx = lerp(gx0, gx1, u_cur)
            ry_s = lerp(gy1, gy0 + 36, SPRING_BOUNCY.evaluate(u_cur * 1.15))
            ry_b = lerp(gy1, gy0 + 36, Easing.snap_out(u_cur))
            safe_ellipse(canvas.draw, rx - 10, ry_s - 10, rx + 10, ry_s + 10, fill=(255, 255, 255), outline=mcol, width=3)
            safe_ellipse(canvas.draw, rx - 8, ry_b - 8, rx + 8, ry_b + 8, fill=pal.secondary)
            ctx.ktext.draw_text(canvas, "SPRING(k=260, c=14)", gx1 - 12, gy0 + 14, 15, mcol, role="mono", align="right")
            ctx.ktext.draw_text(canvas, "BEZIER(0.16, 1.0, 0.30, 1.0)", gx1 - 12, gy0 + 38, 15, pal.secondary, role="mono", align="right")

        elif card_i == 1:
            # Multi-directional kinetic Japanese/Latin typography cascade
            for row_i, phrase in enumerate(("一文字ごとの物理演算", "MASKED CLIP REVEAL", "縦書き・グリッチ・高速描画")):
                ry = lerp(sy0 + 75, sy1 - 75, row_i / 2.0)
                ctx.ktext.draw_staggered(
                    canvas, phrase, cx, ry, 42 if row_i != 1 else 36,
                    mcol if row_i == 1 else pal.text, t_local=ct - row_i * 0.16, stagger=0.025, rise=28.0,
                )

        elif card_i == 2:
            # Live 3D rotating triple-mesh showcase side-by-side
            y_mid = (sy0 + sy1) * 0.5
            Renderer3D.render_mesh(canvas, ctx.ico_mesh, ctx.t, ctx.t * 1.3, 0.2, center=(sx0 + 200, y_mid), cam_dist=4.5, fov=360.0, scale=0.88, edge_color=pal.primary, face_color=pal.primary, face_alpha=0.16)
            Renderer3D.render_mesh(canvas, ctx.torus_mesh, ctx.t * 0.8, ctx.t * 1.1, 0.4, center=(cx, y_mid), cam_dist=4.6, fov=360.0, scale=0.72, edge_color=mcol, face_color=mcol, face_alpha=0.18)
            Renderer3D.render_mesh(canvas, ctx.crystal_mesh, -ctx.t * 0.7, ctx.t * 1.5, 0.3, center=(sx1 - 200, y_mid), cam_dist=4.5, fov=360.0, scale=0.86, edge_color=pal.secondary, face_color=pal.secondary, face_alpha=0.22)

        else:
            # Live stereo waveform + beat step sequencer grid!
            y_mid = sy0 + 100
            wf = ctx.waveform
            w_pts = [(lerp(sx0 + 36, sx1 - 36, i / (len(wf) - 1)), y_mid + float(wf[i]) * 78.0) for i in range(len(wf))]
            safe_line(canvas.draw, w_pts, fill=mcol, width=3)
            # 16-step animated drum/synth sequencer indicator
            active_step = int((ctx.t / STEP16_SEC)) % 16
            step_w = (sx1 - sx0 - 72) / 16.0
            for s in range(16):
                bx0 = sx0 + 36 + s * step_w
                is_on = (s == active_step)
                col = (255, 255, 255) if is_on else (mcol if s % 4 == 0 else scale_color(pal.muted, 0.35))
                safe_rounded_rect(canvas.draw, bx0 + 3, sy1 - 92, bx0 + step_w - 3, sy1 - 32, 6, fill=col)

        draw_broadcast_hud(canvas, ctx.ktext, ctx.t, ctx.frame_idx, 6, "ENGINE ARCHITECTURE", pal, ctx.rms)
        fx = PostFXParams(
            bloom_strength=0.44 + 0.25 * ctx.kick,
            chromatic_px=3.0 * ctx.kick,
            vignette=0.36,
            scanlines=0.04,
            grain=4.5,
            letterbox_px=18,
        )
        return canvas.image, fx

    # Phase 6B (7.5 - 15.0s): THE FINAL SPRINT — RAPID RHYTHMIC KINETIC CRESCENDO!
    st = lt - 7.5
    u = clamp(st / 7.5)
    bg = ctx.shaders.prism_overdrive(ctx.t * 1.3, PALETTES["overdrive"], energy=0.65 + 0.7 * u, beat=ctx.kick)
    canvas = MotionCanvas(bg)
    ctx.stars.render(canvas, ctx.t, speed=1.9 + 1.8 * u, c1=pal.primary, c2=pal.accent, trail=0.11)

    # Rhythmic power verbs synced cleanly to every 2 beats (0.9375s each!)
    sprint_words = [
        ("創る。", "CREATE", pal.primary),
        ("動く。", "ANIMATE", pal.secondary),
        ("響く。", "RESONATE", pal.accent),
        ("輝く。", "ILLUMINATE", (255, 255, 255)),
        ("超える。", "TRANSCEND", pal.primary),
        ("魅せる。", "CAPTIVATE", pal.secondary),
        ("解き放つ。", "UNLEASH", pal.accent),
        ("FABLE 5.2", "THE PINNACLE", (255, 255, 255)),
    ]
    slot = min(len(sprint_words) - 1, int(st / (BEAT_SEC * 2.0)))
    slot_t = st - slot * (BEAT_SEC * 2.0)
    jp_w, en_w, wcol = sprint_words[slot]

    # Dynamic geometric frame slamming in on each word
    draw_shockwave(canvas, cx, cy, slot_t, 0.72, 720.0, wcol, sides=4 if slot % 2 == 0 else 6, rot=45.0)
    sp = SPRING_BOUNCY.evaluate(slot_t)
    sz = int(lerp(158, 122, clamp(slot_t / 0.35)) + 16 * ctx.kick)
    ctx.ktext.draw_text(canvas, en_w, cx, cy - 110, 26, wcol, role="mono", tracking=10.0, alpha=0.92)
    ctx.ktext.draw_glitch_text(canvas, jp_w, cx, cy + 4, sz, (255, 255, 255), intensity=0.5 * clamp(1.0 - slot_t / 0.28) + 0.25 * ctx.kick, seed=ctx.frame_idx)

    # Momentary crisp white brutalist inversion flash on heavy snare beats!
    invert_flash = 0.85 if (slot in (1, 3, 5) and slot_t < 0.08) else 0.0
    # Radiant crescendo bloom building into Act 7 Finale
    final_white = Easing.in_expo(clamp((st - 6.4) / 1.1))

    fx = PostFXParams(
        bloom_strength=0.62 + 0.65 * u,
        bloom_thresh=110.0,
        chromatic_px=5.5 * ctx.kick + 6.0 * u,
        vignette=0.35,
        scanlines=0.035,
        grain=5.0,
        flash=0.14 * ctx.kick + 0.88 * final_white,
        invert_mix=invert_flash,
        letterbox_px=0,
    )
    return canvas.image, fx


# --- ACT 7: GRAND FINALE & BRAND LOCKUP (112.5s - 125.0s, 12.5s) ---

def render_act7_finale(ctx: FrameContext, lt: float, dur: float) -> Tuple[Image.Image, PostFXParams]:
    pal = PALETTES["finale"]
    bg = ctx.shaders.aurora_field(ctx.t * 0.52, pal, energy=0.30 * clamp(1.0 - lt / dur) + 0.18)
    canvas = MotionCanvas(bg)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Graceful golden & cyan silk ribbons breathing behind emblem
    ribbon_a = clamp(1.0 - max(0.0, lt - 9.8) / 2.4)
    if ribbon_a > 0.01:
        draw_silk_ribbons(
            canvas, ctx.t * 0.55,
            scale_color(pal.primary, ribbon_a),
            scale_color(pal.secondary, ribbon_a),
            scale_color(pal.accent, ribbon_a * 0.8),
            center_y=cy - 18, amp=95.0, strands=9, energy=ctx.rms * 0.5,
        )

    # Gentle rising golden bokeh sparks
    ctx.sparks.render(canvas, ctx.t * 0.45, pal.primary, pal.secondary, converge=0.0, alpha=0.75 * ribbon_a)

    # Custom Vector Fable 5.2 Geometric Emblem assembling with silky spring physics
    em_y = cy - 92.0
    sp_em = SPRING_SILKY.evaluate(max(0.0, lt - 0.15))
    outer_r = 78.0 * sp_em
    inner_r = 46.0 * sp_em
    rot_em = 30.0 + (1.0 - sp_em) * 90.0 + lt * 5.0

    # Outer golden hexagon + counter-rotated cyan inner prism triangles
    h_pts = regular_polygon_pts(cx, em_y, outer_r, 6, rot_deg=rot_em)
    h_pts.append(h_pts[0])
    safe_line(canvas.draw, h_pts, fill=pal.primary, width=4)

    t1 = regular_polygon_pts(cx, em_y, inner_r, 3, rot_deg=-90.0 + lt * 12.0)
    t1.append(t1[0])
    t2 = regular_polygon_pts(cx, em_y, inner_r, 3, rot_deg=90.0 - lt * 12.0)
    t2.append(t2[0])
    safe_line(canvas.draw, t1, fill=pal.secondary, width=3)
    safe_line(canvas.draw, t2, fill=(255, 255, 255), width=2)
    safe_ellipse(canvas.draw, cx - 7, em_y - 7, cx + 7, em_y + 7, fill=pal.primary)

    # Subtle halo ring pulsing gently
    halo_r = (112.0 + 6.0 * math.sin(lt * 2.2)) * sp_em
    safe_ellipse(canvas.draw, cx - halo_r, em_y - halo_r, cx + halo_r, em_y + halo_r, outline=scale_color(pal.secondary, 0.35), width=1)

    # Hero Brand Lockup: FABLE 5.2
    ctx.ktext.draw_masked_reveal(
        canvas, "FABLE 5.2", cx, cy + 48, 86, (255, 255, 255),
        progress=clamp((lt - 0.45) / 1.15), direction="up", role="bold",
        tracking_start=26.0, shadow=True,
    )

    # Golden divider accent bar
    div_w = 340.0 * Easing.out_expo(clamp((lt - 1.1) / 1.0))
    safe_line(canvas.draw, [(cx - div_w * 0.5, cy + 106), (cx + div_w * 0.5, cy + 106)], fill=pal.primary, width=2)

    # Refined Japanese Finale Tagline
    ctx.ktext.draw_masked_reveal(
        canvas, "本気の、その先へ。", cx, cy + 148, 34, pal.primary,
        progress=clamp((lt - 1.45) / 1.25), direction="up", role="bold",
        tracking_start=10.0, shadow=True,
    )

    # Technical colophon footer
    if lt > 2.4:
        fa = clamp((lt - 2.4) / 1.2)
        ctx.ktext.draw_text(
            canvas, "PROCEDURAL MOTION GRAPHICS ENGINE  ·  1280×720  ·  30FPS  ·  STEREO DSP AUDIO",
            cx, HEIGHT - 84, 14, pal.muted, role="mono", tracking=2.0, alpha=fa * 0.85,
        )

    # Smooth fade-from-white at entry and graceful fade-to-black at end (10.0 - 12.5s)
    entry_flash = 0.85 * (1.0 - Easing.out_cubic(clamp(lt / 0.85)))
    end_fade = 1.0 - Easing.in_out_cubic(clamp((lt - 9.8) / 2.55))
    bars = int(round(lerp(42, 76, Easing.in_out_sine(clamp((lt - 8.5) / 3.8)))))

    fx = PostFXParams(
        bloom_strength=0.60 * end_fade,
        bloom_thresh=125.0,
        bloom_radius=6.8,
        chromatic_px=1.2 * clamp(1.0 - lt / 1.5),
        vignette=0.48,
        scanlines=0.02,
        grain=4.5 * end_fade,
        flash=entry_flash,
        exposure=end_fade,
        letterbox_px=bars,
    )
    return canvas.image, fx


# ===========================================================================
# 12. Declarative Timeline Sequencer & FFmpeg Video Pipe Renderer
# ===========================================================================

@dataclass
class SceneClip:
    name: str
    start: float
    end: float
    render_fn: Callable[[FrameContext, float, float], Tuple[Image.Image, PostFXParams]]
    transition_in: str = "crossfade"
    transition_dur: float = 0.55
    transition_accent: RGB = (0, 240, 255)


def build_showcase_timeline() -> List[SceneClip]:
    """Full 125.0-second (64 bars @ 128 BPM + 5.0s finale tail) storyboard."""
    return [
        SceneClip("Act 0: System Boot",         0.0,   15.0,  render_act0_boot,        "crossfade",    0.0,  (0, 240, 255)),
        SceneClip("Act 1: Fable 5.2 の本気",    15.0,  30.0,  render_act1_title,       "curtain_slam", 0.45, (255, 46, 84)),
        SceneClip("Act 2: 3D Architecture",     30.0,  45.0,  render_act2_3d_arch,     "hex_iris",     0.65, (0, 240, 255)),
        SceneClip("Act 3: Audio Telemetry",     45.0,  60.0,  render_act3_telemetry,   "slice_wipe",   0.55, (0, 255, 178)),
        SceneClip("Act 4: Calm & Riser",        60.0,  75.0,  render_act4_calm_riser,  "zoom_punch",   0.60, (255, 208, 108)),
        SceneClip("Act 5: 本気解放 Overdrive",  75.0,  97.5,  render_act5_overdrive,   "crossfade",    0.08, (255, 24, 138)),
        SceneClip("Act 6: Engine Montage",      97.5,  112.5, render_act6_montage,     "glitch_cut",   0.50, (0, 242, 255)),
        SceneClip("Act 7: Grand Finale",        112.5, 125.0, render_act7_finale,      "radial_flash", 0.55, (255, 214, 122)),
    ]


def blend_fx(a: PostFXParams, b: PostFXParams, u: float) -> PostFXParams:
    u = clamp(u)
    return PostFXParams(
        bloom_strength=lerp(a.bloom_strength, b.bloom_strength, u),
        bloom_thresh=lerp(a.bloom_thresh, b.bloom_thresh, u),
        bloom_radius=lerp(a.bloom_radius, b.bloom_radius, u),
        chromatic_px=lerp(a.chromatic_px, b.chromatic_px, u),
        vignette=lerp(a.vignette, b.vignette, u),
        scanlines=lerp(a.scanlines, b.scanlines, u),
        grain=lerp(a.grain, b.grain, u),
        flash=max(a.flash, b.flash),
        exposure=lerp(a.exposure, b.exposure, u),
        letterbox_px=int(round(lerp(a.letterbox_px, b.letterbox_px, u))),
        invert_mix=lerp(a.invert_mix, b.invert_mix, u),
    )


def find_ffmpeg() -> str:
    candidates = [
        "/opt/homebrew/bin/ffmpeg",
        shutil.which("ffmpeg"),
        "/usr/local/bin/ffmpeg",
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    raise RuntimeError("ffmpeg binary not found at /opt/homebrew/bin/ffmpeg or on PATH.")


def render_showcase() -> Path:
    t_start = time.perf_counter()
    output_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = find_ffmpeg()

    print("=" * 72)
    print("  FABLE 5.2 MOTION GRAPHICS ENGINE  //  「Fable 5.2 の本気」")
    print(f"  Resolution : {WIDTH}x{HEIGHT} @ {FPS} fps | Duration: {DURATION:.1f}s ({TOTAL_FRAMES} frames)")
    print(f"  FFmpeg     : {ffmpeg_bin}")
    print(f"  Output     : {output_path}")
    print("=" * 72, flush=True)

    # Initialize reusable Fable 5.2 engine subsystems
    fonts = FontManager()
    ktext = KineticText(fonts)
    shaders = ShaderBG()
    postfx = PostFX()
    stars = StarfieldWarp(count=210, seed=52)
    sparks = FloatingSparks(count=105, seed=520)
    ico_mesh = Mesh3D.icosahedron(radius=1.18, subdivisions=1)
    torus_mesh = Mesh3D.torus(major_r=1.32, minor_r=0.45, seg_u=22, seg_v=11)
    crystal_mesh = Mesh3D.prism_crystal(radius=1.02, height=2.25, sides=6)
    hypercube = Hypercube4D()
    timeline = build_showcase_timeline()

    with tempfile.TemporaryDirectory(prefix="fable52_") as tmp_dir:
        tmp = Path(tmp_dir)
        wav_path = tmp / "soundtrack.wav"
        ffmpeg_log_path = tmp / "ffmpeg.log"

        # Step 1: Synthesize 125.0s procedural stereo soundtrack & extract FFT telemetry
        print("[1/2] Synthesizing 125.0s stereo soundtrack (128 BPM) & FFT telemetry...", flush=True)
        t_aud0 = time.perf_counter()
        synth = SynthEngine(duration=DURATION, sample_rate=SAMPLE_RATE)
        telemetry = synth.synthesize(wav_path)
        print(f"      Audio synthesis + FFT analysis completed in {time.perf_counter() - t_aud0:.2f}s.", flush=True)

        # Step 2: Launch FFmpeg raw RGB24 pipe + audio mux
        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "warning",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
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
            "-ar", str(SAMPLE_RATE),
            "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            str(output_path),
        ]

        print(f"[2/2] Rendering {TOTAL_FRAMES} frames & piping to FFmpeg...", flush=True)
        t_vid0 = time.perf_counter()

        with open(ffmpeg_log_path, "wb") as log_file:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_file)
            assert proc.stdin is not None
            try:
                for f_idx in range(TOTAL_FRAMES):
                    t = f_idx / float(FPS)
                    ctx = FrameContext(
                        t=t,
                        frame_idx=f_idx,
                        audio=telemetry,
                        shaders=shaders,
                        ktext=ktext,
                        stars=stars,
                        sparks=sparks,
                        ico_mesh=ico_mesh,
                        torus_mesh=torus_mesh,
                        crystal_mesh=crystal_mesh,
                        hypercube=hypercube,
                    )

                    # Locate active scene clip
                    clip_idx = len(timeline) - 1
                    for idx, sc in enumerate(timeline):
                        if sc.start <= t < sc.end:
                            clip_idx = idx
                            break

                    clip = timeline[clip_idx]
                    lt = max(0.0, t - clip.start)
                    dur = clip.end - clip.start
                    img_curr, fx_curr = clip.render_fn(ctx, lt, dur)

                    # Blend non-linear transition if within clip's entrance transition window
                    if clip_idx > 0 and clip.transition_dur > 0.01 and lt < clip.transition_dur:
                        prev_clip = timeline[clip_idx - 1]
                        prev_lt = max(0.0, t - prev_clip.start)
                        img_prev, fx_prev = prev_clip.render_fn(ctx, prev_lt, prev_clip.end - prev_clip.start)
                        tp = clamp(lt / clip.transition_dur)
                        img_curr = Transitions.apply(
                            clip.transition_in, img_prev, img_curr, tp,
                            accent=clip.transition_accent, frame_idx=f_idx,
                        )
                        fx_curr = blend_fx(fx_prev, fx_curr, tp)

                    # Apply optical Post-FX stack & pipe raw RGB24 bytes to FFmpeg
                    frame_rgb = postfx.apply(img_curr, fx_curr, f_idx)
                    proc.stdin.write(frame_rgb.tobytes())

                    if (f_idx + 1) % 150 == 0 or f_idx == TOTAL_FRAMES - 1:
                        elapsed = time.perf_counter() - t_vid0
                        fps_now = (f_idx + 1) / max(0.001, elapsed)
                        eta = (TOTAL_FRAMES - f_idx - 1) / max(0.001, fps_now)
                        pct = (f_idx + 1) * 100.0 / TOTAL_FRAMES
                        print(
                            f"      [{pct:5.1f}%] Frame {f_idx + 1:4d}/{TOTAL_FRAMES}  "
                            f"t={t:6.2f}s  ({fps_now:5.1f} fps, ETA {eta:5.1f}s)  [{clip.name}]",
                            flush=True,
                        )
            finally:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                ret = proc.wait()

        if ret != 0:
            err_txt = ffmpeg_log_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg exited with code {ret}:\n{err_txt}")

    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError(f"Expected output file missing or empty: {output_path}")

    size_mb = output_path.stat().st_size / (1024.0 * 1024.0)
    total_elapsed = time.perf_counter() - t_start
    print("=" * 72)
    print(f"  DONE! Rendered '{output_path.name}' ({size_mb:.2f} MB) in {total_elapsed:.1f}s.")
    print(f"  Saved to: {output_path}")
    print("=" * 72, flush=True)
    return output_path


if __name__ == "__main__":
    render_showcase()
