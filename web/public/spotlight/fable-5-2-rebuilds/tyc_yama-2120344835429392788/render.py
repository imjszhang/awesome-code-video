#!/usr/bin/env python3
"""
極限演算 // OVERDRIVE — 100% Procedural Cinematic Audiovisual Showcase
Original prompt: 「今の実力を見せつける最強の動画を見せて」

Generates a 19.2-second (12 bars @ 150 BPM, 576 frames @ 30 FPS, 1280x720)
beat-synchronized audiovisual showcase using only Python standard library,
NumPy, Pillow, and ffmpeg:

  - Act 1 (0.0s - 3.2s): 覚醒 // IGNITION
      3D raymarched gyroid-carved obsidian singularity with molten core +
      projected 3D geodesic wireframe containment cage & orbital rings.
  - Act 2 (3.2s - 6.4s): 電脳回廊 // HYPER-GRID
      High-speed 3D raymarched cybernetic megastructure tunnel +
      helical 3D Akira light ribbons & warp-speed particle streaks.
  - Act 3 (6.4s - 11.2s): 銀河創成 // COSMIC SINGULARITY
      General-relativity curved-geodesic black hole with Einstein lensing,
      Doppler-beamed spiral accretion disk & eclipsed 3,200-star 3D galaxy.
  - Act 4 (11.2s - 16.0s): 神域覚醒 // OVERDRIVE CLIMAX
      Anime impact frames + domain-warped iridescent plasma nebula +
      solid-shaded Blinn-Phong 3D morphing (3,5) torus knot + gyroscope rings +
      2,400 curl-noise energy particles & expanding 3D shockwaves.
  - Act 5 (16.0s - 19.2s): 余韻 // BEYOND THE LIMIT
      3D faceted prismatic crystal emblem, golden astrolabe rings,
      floating bokeh embers, and light-swept final signature typography.

All frames are rendered in HDR float32 with multi-scale optical bloom,
anamorphic horizontal lens flares, dynamic chromatic aberration, ACES filmic
tone mapping, live FFT-driven HUD telemetry, and a synthesized stereo
electronic-orchestral soundtrack muxed into `output.mp4` beside this script.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# 1. GLOBAL CONFIGURATION & TIMELINE CONSTANTS
# =============================================================================

WIDTH = 1280
HEIGHT = 720
ASPECT = WIDTH / HEIGHT

# Half-scale HDR shader canvas (exact 16:9 ratio, fast & smooth bilinear upscale)
SW = 480
SH = 270

FPS = 30
BPM = 150.0
BEAT_SEC = 60.0 / BPM          # 0.400s = exactly 12 frames per beat
BAR_SEC = BEAT_SEC * 4.0       # 1.600s = exactly 48 frames per bar
TOTAL_BARS = 12
TOTAL_FRAMES = int(round(TOTAL_BARS * BAR_SEC * FPS))  # 576 frames
DURATION = TOTAL_FRAMES / FPS                          # 19.200 seconds

SAMPLE_RATE = 44100
TOTAL_SAMPLES = int(round(DURATION * SAMPLE_RATE))

SCRIPT_DIR = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
OUTPUT_PATH = SCRIPT_DIR / "output.mp4"

RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR


# =============================================================================
# 2. MATH, EASING & COLOR UTILITIES
# =============================================================================

def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp01((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(x: float) -> float:
    t = clamp01(x)
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(x: float) -> float:
    t = clamp01(x)
    return 1.0 - (1.0 - t) ** 4


def ease_in_out_cubic(x: float) -> float:
    t = clamp01(x)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def ease_out_expo(x: float) -> float:
    t = clamp01(x)
    return 1.0 if t >= 1.0 else 1.0 - (2.0 ** (-10.0 * t))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float32)


def rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float32)


def rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)


def cosine_palette(
    t: np.ndarray,
    a: Tuple[float, float, float],
    b: Tuple[float, float, float],
    c: Tuple[float, float, float],
    d: Tuple[float, float, float],
) -> np.ndarray:
    """Inigo Quilez procedural cosine color palette."""
    t_e = t[..., None]
    av = np.array(a, dtype=np.float32)
    bv = np.array(b, dtype=np.float32)
    cv = np.array(c, dtype=np.float32)
    dv = np.array(d, dtype=np.float32)
    return np.maximum(0.0, av + bv * np.cos(6.2831853 * (cv * t_e + dv)))


# =============================================================================
# 3. FONT DISCOVERY & CJK VERIFICATION
# =============================================================================

class FontManager:
    """Cross-platform font discovery with verified CJK glyph rendering."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[str, int], ImageFont.ImageFont] = {}
        self.cjk_bold_spec: Optional[Tuple[str, int]] = None
        self.cjk_reg_spec: Optional[Tuple[str, int]] = None
        self.latin_bold_spec: Optional[Tuple[str, int]] = None
        self.mono_spec: Optional[Tuple[str, int]] = None
        self._discover()

    @staticmethod
    def _load_spec(path: str, index: int, size: int) -> Optional[ImageFont.FreeTypeFont]:
        try:
            return ImageFont.truetype(path, size=size, index=index)
        except Exception:
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                return None

    @staticmethod
    def _supports_cjk(font: ImageFont.FreeTypeFont) -> bool:
        try:
            img1 = Image.new("L", (48, 48), 0)
            img2 = Image.new("L", (48, 48), 0)
            ImageDraw.Draw(img1).text((4, 4), "最", font=font, fill=255)
            ImageDraw.Draw(img2).text((4, 4), "強", font=font, fill=255)
            a1 = np.asarray(img1)
            a2 = np.asarray(img2)
            return bool(a1.any() and a2.any() and not np.array_equal(a1, a2))
        except Exception:
            return False

    def _probe_candidates(
        self, candidates: Sequence[Tuple[str, int]], require_cjk: bool
    ) -> Optional[Tuple[str, int]]:
        for path, idx in candidates:
            if not os.path.isfile(path):
                continue
            font = self._load_spec(path, idx, 32)
            if font is None:
                continue
            if require_cjk and not self._supports_cjk(font):
                continue
            return (path, idx)
        return None

    def _scan_cjk_fallback(self) -> Optional[Tuple[str, int]]:
        keywords = (
            "ヒラギノ角ゴ", "hiragino", "notosanscjk", "notosansjp",
            "sourcehan", "ipag", "takao", "yugothic", "meiryo",
            "pingfang", "cjk", "japanese", "gothic",
        )
        roots = [
            "/System/Library/Fonts",
            "/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
            "/usr/share/fonts",
            "/usr/local/share/fonts",
        ]
        for root in roots:
            if not os.path.isdir(root):
                continue
            for dirpath, _, filenames in os.walk(root):
                for fn in sorted(filenames):
                    low = fn.lower()
                    if not low.endswith((".ttc", ".otf", ".ttf")):
                        continue
                    if not any(k in low for k in keywords):
                        continue
                    full = os.path.join(dirpath, fn)
                    font = self._load_spec(full, 0, 32)
                    if font is not None and self._supports_cjk(font):
                        return (full, 0)
        return None

    def _discover(self) -> None:
        cjk_bold_candidates = [
            ("/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc", 0),
            ("/System/Library/Fonts/ヒラギノ角ゴシック W7.ttc", 0),
            ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", 0),
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 1),
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
            ("/System/Library/Fonts/ヒラギノ明朝 ProN.ttc", 1),
            ("/System/Library/Fonts/PingFang.ttc", 0),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc", 0),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),
            ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 0),
            ("/usr/share/fonts/truetype/noto/NotoSansJP-Black.otf", 0),
            ("/usr/share/fonts/truetype/noto/NotoSansJP-Bold.otf", 0),
            ("/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf", 0),
            ("/usr/share/fonts/truetype/takao-gothic/TakaoPGothic.ttf", 0),
            ("/usr/share/fonts/truetype/fonts-japanese-gothic.ttf", 0),
        ]
        cjk_reg_candidates = [
            ("/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", 0),
            ("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc", 0),
            ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", 0),
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
            ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 0),
            ("/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf", 0),
        ]
        latin_bold_candidates = [
            ("/System/Library/Fonts/Supplemental/Futura.ttc", 2),
            ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
            ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
            ("/System/Library/Fonts/SFNS.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
            ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 0),
            ("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf", 0),
        ]
        mono_candidates = [
            ("/System/Library/Fonts/Menlo.ttc", 1),
            ("/System/Library/Fonts/Menlo.ttc", 0),
            ("/System/Library/Fonts/SFNSMono.ttf", 0),
            ("/System/Library/Fonts/Monaco.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 0),
            ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
            ("/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf", 0),
        ]

        self.cjk_bold_spec = self._probe_candidates(cjk_bold_candidates, require_cjk=True)
        if self.cjk_bold_spec is None:
            self.cjk_bold_spec = self._scan_cjk_fallback()

        self.cjk_reg_spec = self._probe_candidates(cjk_reg_candidates, require_cjk=True)
        if self.cjk_reg_spec is None:
            self.cjk_reg_spec = self.cjk_bold_spec

        self.latin_bold_spec = self._probe_candidates(latin_bold_candidates, require_cjk=False)
        if self.latin_bold_spec is None:
            self.latin_bold_spec = self.cjk_bold_spec

        self.mono_spec = self._probe_candidates(mono_candidates, require_cjk=False)
        if self.mono_spec is None:
            self.mono_spec = self.latin_bold_spec

    @property
    def has_cjk(self) -> bool:
        return self.cjk_bold_spec is not None

    def get(self, style: str, size: int) -> ImageFont.ImageFont:
        size = max(8, int(size))
        key = (style, size)
        if key in self._cache:
            return self._cache[key]
        spec_map = {
            "cjk_bold": self.cjk_bold_spec or self.latin_bold_spec,
            "cjk_reg": self.cjk_reg_spec or self.latin_bold_spec,
            "latin_bold": self.latin_bold_spec,
            "mono": self.mono_spec,
        }
        spec = spec_map.get(style, self.latin_bold_spec)
        font: Optional[ImageFont.ImageFont] = None
        if spec is not None:
            font = self._load_spec(spec[0], spec[1], size)
        if font is None:
            try:
                font = ImageFont.load_default(size=size)
            except TypeError:
                font = ImageFont.load_default()
        self._cache[key] = font
        return font


# =============================================================================
# 4. PROCEDURAL ELECTRONIC-ORCHESTRAL AUDIO ENGINE & FFT ANALYZER
# =============================================================================

def _midi_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _mix(buf: np.ndarray, start_idx: int, clip: np.ndarray, gain: float = 1.0) -> None:
    if len(clip) == 0:
        return
    n = len(buf)
    c0 = 0
    if start_idx < 0:
        c0 = -start_idx
        start_idx = 0
    end_idx = min(n, start_idx + (len(clip) - c0))
    if end_idx <= start_idx:
        return
    buf[start_idx:end_idx] += clip[c0 : c0 + (end_idx - start_idx)] * gain


def _synth_kick(sr: int, punch: float = 1.0) -> np.ndarray:
    dur = 0.28
    t = np.arange(int(dur * sr), dtype=np.float64) / sr
    # Smooth integrated exponential pitch sweep 160 Hz -> 42 Hz
    f0, f1, k = 162.0, 42.0, 26.0
    phase = 2.0 * np.pi * (f1 * t + ((f0 - f1) / k) * (1.0 - np.exp(-k * t)))
    body = np.sin(phase) * np.exp(-t * 11.5)
    click = np.sin(2.0 * np.pi * 1600.0 * t) * np.exp(-t * 220.0) * 0.35
    sig = np.tanh((body * 1.45 + click) * punch) * 0.95
    return sig


def _synth_sub_boom(sr: int, dur: float = 1.45) -> np.ndarray:
    t = np.arange(int(dur * sr), dtype=np.float64) / sr
    f0, f1, k = 88.0, 34.0, 5.5
    phase = 2.0 * np.pi * (f1 * t + ((f0 - f1) / k) * (1.0 - np.exp(-k * t)))
    env = (1.0 - np.exp(-t * 140.0)) * np.exp(-t * 2.5)
    sub = (np.sin(phase) + 0.25 * np.sin(2.0 * phase) * np.exp(-t * 6.0)) * env
    return np.tanh(sub * 1.35)


def _synth_snare(sr: int, rng: np.random.Generator, pitch_mul: float = 1.0, dur: float = 0.22) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    f0, f1, k = 215.0 * pitch_mul, 128.0 * pitch_mul, 34.0
    phase = 2.0 * np.pi * (f1 * t + ((f0 - f1) / k) * (1.0 - np.exp(-k * t)))
    body = np.sin(phase) * np.exp(-t * 22.0) * 0.65
    noise = rng.standard_normal(n)
    # High-pass emphasize snap
    hp = noise - np.convolve(noise, np.ones(5) / 5.0, mode="same")
    snap = hp * np.exp(-t * 17.0) * 0.62
    return np.tanh((body + snap) * 1.25)


def _synth_hat(sr: int, rng: np.random.Generator, open_hat: bool = False) -> np.ndarray:
    dur = 0.16 if open_hat else 0.055
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    noise = rng.standard_normal(n)
    hp = np.diff(noise, prepend=0.0)
    hp = np.diff(hp, prepend=0.0)
    decay = 20.0 if open_hat else 68.0
    return hp * np.exp(-t * decay) * 0.22


def _synth_supersaw_chord(
    sr: int, midis: Sequence[float], dur: float, beat_sec: float, sidechain: float = 0.65
) -> Tuple[np.ndarray, np.ndarray]:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    detunes = (-0.15, -0.06, 0.0, 0.06, 0.15)
    pans = (0.15, 0.35, 0.50, 0.65, 0.85)
    harmonics = (1, 2, 3, 4, 5, 6)

    for midi in midis:
        base_f = _midi_hz(midi)
        for dt_semi, pan in zip(detunes, pans):
            f = base_f * (2.0 ** (dt_semi / 12.0))
            ph0 = (midi * 1.31 + pan * 5.7) % 6.283
            voice = np.zeros(n, dtype=np.float64)
            for h in harmonics:
                if f * h < 13000.0:
                    voice += np.sin(2.0 * np.pi * f * h * t + ph0 * h) / (h ** 1.15)
            voice *= 0.065
            left += voice * math.cos(pan * math.pi * 0.5)
            right += voice * math.sin(pan * math.pi * 0.5)

    atk = np.minimum(1.0, t / 0.045)
    rel = np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.12))
    env = atk * rel
    if sidechain > 0.0:
        beat_ph = (t % beat_sec) / beat_sec
        pump = 1.0 - sidechain * np.exp(-beat_ph * 8.5)
        env *= pump
    return left * env, right * env


def _synth_cyber_bass(sr: int, midi: float, dur: float) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    f = _midi_hz(midi)
    sig = np.zeros(n, dtype=np.float64)
    for h in range(1, 7):
        # Upper harmonics decay faster -> authentic resonant filter pluck
        h_env = np.exp(-t * (2.8 + h * 4.2))
        sig += (np.sin(2.0 * np.pi * f * h * t) / (h ** 0.85)) * h_env
    atk = np.minimum(1.0, t / 0.004)
    rel = np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.02))
    return np.tanh(sig * 1.45) * atk * rel


def _synth_crystal_arp(sr: int, midi: float, dur: float = 0.24) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    f = _midi_hz(midi)
    # Clean FM bell/pluck
    mod = np.sin(2.0 * np.pi * f * 2.0 * t) * (1.8 * np.exp(-t * 16.0))
    car = np.sin(2.0 * np.pi * f * t + mod)
    shimmer = 0.35 * np.sin(2.0 * np.pi * f * 3.0 * t) * np.exp(-t * 22.0)
    env = (1.0 - np.exp(-t * 240.0)) * np.exp(-t * 11.0)
    return (car + shimmer) * env


def _synth_hero_lead(sr: int, midi: float, dur: float) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    f = _midi_hz(midi)
    vib = 1.0 + 0.0055 * np.sin(2.0 * np.pi * 5.8 * t) * np.minimum(1.0, t / 0.14)
    ph = 2.0 * np.pi * np.cumsum(f * vib) / sr
    sig = (
        np.sin(ph)
        + 0.55 * np.sin(2.0 * ph + 0.2)
        + 0.32 * np.sin(3.0 * ph + 0.5)
        + 0.18 * np.sin(4.0 * ph)
        + 0.10 * np.sin(5.0 * ph)
    )
    atk = np.minimum(1.0, t / 0.015)
    rel = np.minimum(1.0, np.maximum(0.0, (dur - t) / 0.06))
    return np.tanh(sig * 0.72) * atk * rel


def _synth_riser(sr: int, rng: np.random.Generator, dur: float) -> Tuple[np.ndarray, np.ndarray]:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float64) / sr
    u = t / max(dur, 1e-6)
    freq = 110.0 * (2.0 ** (u * 4.2))
    ph = 2.0 * np.pi * np.cumsum(freq) / sr
    tone = (np.sin(ph) + 0.4 * np.sin(2.0 * ph)) * (u ** 2.2) * 0.24
    noise = rng.standard_normal(n)
    hp = np.diff(noise, prepend=0.0)
    sweep = hp * (u ** 2.8) * 0.22
    pan_l = np.cos((0.5 + 0.35 * np.sin(u * 14.0)) * np.pi * 0.5)
    pan_r = np.sin((0.5 + 0.35 * np.sin(u * 14.0)) * np.pi * 0.5)
    return (tone + sweep) * pan_l, (tone - sweep * 0.6) * pan_r


def synthesize_soundtrack(wav_path: Path) -> Dict[str, np.ndarray]:
    """
    Synthesize 19.2s beat-synced stereo electronic-orchestral soundtrack in D minor,
    write 16-bit PCM WAV, and return per-frame audio analysis arrays.
    """
    rng = np.random.default_rng(20261205)
    sr = SAMPLE_RATE
    n = TOTAL_SAMPLES
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    kick = _synth_kick(sr, 1.0)
    kick_heavy = _synth_kick(sr, 1.35)
    boom = _synth_sub_boom(sr, 1.55)
    snare = _synth_snare(sr, rng, 1.0)
    hat_c = _synth_hat(sr, rng, False)
    hat_o = _synth_hat(sr, rng, True)

    # Chord progression in D minor: Dm9 -> BbMaj7 -> Cadd9 -> A7sus4/A7
    chords = [
        [38, 45, 53, 57, 60, 64],  # Dm9
        [34, 41, 50, 53, 57, 62],  # BbMaj7
        [36, 43, 52, 55, 62, 67],  # Cadd9
        [33, 40, 49, 55, 57, 64],  # A7
    ]
    bass_roots = [38, 34, 36, 33]
    arp_notes = [
        [62, 65, 69, 72, 74, 69, 65, 64],  # Dm9
        [58, 62, 65, 69, 74, 69, 65, 62],  # BbMaj7
        [60, 64, 67, 74, 79, 74, 67, 64],  # Cadd9
        [57, 61, 64, 67, 73, 69, 64, 61],  # A7
    ]

    # --- ACT 1 (Bars 0-2, 0.0s - 3.2s): Deep ignition drone, sonar pings, tension build ---
    _mix(left, 0, boom, 0.65)
    _mix(right, 0, boom, 0.65)
    # Deep cinematic D1/D2 drone pad swelling across Act 1
    p_l, p_r = _synth_supersaw_chord(sr, [38, 45, 50, 57], 3.2, BEAT_SEC, sidechain=0.25)
    swell = np.linspace(0.18, 0.95, len(p_l))
    _mix(left, 0, p_l * swell, 0.55)
    _mix(right, 0, p_r * swell, 0.55)
    # Sonar pings on beats 0..7
    for b in range(8):
        s0 = int(round(b * BEAT_SEC * sr))
        ping = _synth_crystal_arp(sr, 74 if b % 2 == 0 else 69, 0.38)
        pan = 0.35 if b % 2 == 0 else 0.65
        _mix(left, s0, ping, 0.32 * (1.0 - pan))
        _mix(right, s0, ping, 0.32 * pan)
        if b >= 4:
            _mix(left, s0, kick, 0.52)
            _mix(right, s0, kick, 0.52)
            _mix(left, s0 + int(0.5 * BEAT_SEC * sr), hat_c, 0.45)
            _mix(right, s0 + int(0.5 * BEAT_SEC * sr), hat_c, 0.45)
    # Riser into Bar 2 drop (1.6s -> 3.16s)
    r_l, r_r = _synth_riser(sr, rng, 1.56)
    _mix(left, int(1.6 * sr), r_l, 0.85)
    _mix(right, int(1.6 * sr), r_r, 0.85)

    # --- ACT 2 (Bars 2-4, 3.2s - 6.4s): Hyper-Grid Drop! Four-on-the-floor + Cyber Bass + Arp ---
    _mix(left, int(round(3.2 * sr)), boom, 0.82)
    _mix(right, int(round(3.2 * sr)), boom, 0.82)
    for bar_offset in range(2):
        bar = 2 + bar_offset
        bar_t = bar * BAR_SEC
        ci = bar_offset % 4
        # Sidechained chord pad
        c_l, c_r = _synth_supersaw_chord(sr, chords[ci], BAR_SEC, BEAT_SEC, sidechain=0.72)
        _mix(left, int(round(bar_t * sr)), c_l, 0.68)
        _mix(right, int(round(bar_t * sr)), c_r, 0.68)
        # Drums
        for b in range(4):
            bt = bar_t + b * BEAT_SEC
            s0 = int(round(bt * sr))
            _mix(left, s0, kick, 0.88)
            _mix(right, s0, kick, 0.88)
            if b in (1, 3):
                _mix(left, s0, snare, 0.72)
                _mix(right, s0, snare, 0.72)
            # 16th-note hats
            for sub in range(4):
                hs = int(round((bt + sub * 0.25 * BEAT_SEC) * sr))
                hc = hat_o if sub == 2 else hat_c
                g = 0.52 if sub == 2 else (0.18 if sub == 0 else 0.28)
                _mix(left, hs, hc, g * (0.85 if sub % 2 == 0 else 1.15))
                _mix(right, hs, hc, g * (1.15 if sub % 2 == 0 else 0.85))
        # Rolling 16th cyber bass & stereo crystal arp
        root = bass_roots[ci]
        arp = arp_notes[ci]
        for step in range(16):
            st = bar_t + step * 0.25 * BEAT_SEC
            s0 = int(round(st * sr))
            b_midi = root + (12 if step % 4 == 2 else (7 if step == 15 else 0))
            b_clip = _synth_cyber_bass(sr, b_midi, 0.095)
            _mix(left, s0, b_clip, 0.42)
            _mix(right, s0, b_clip, 0.42)
            if step % 2 == 0:
                a_midi = arp[(step // 2) % len(arp)]
                a_clip = _synth_crystal_arp(sr, a_midi, 0.20)
                pan = 0.25 + 0.50 * ((step // 2) % 2)
                _mix(left, s0, a_clip, 0.34 * (1.0 - pan))
                _mix(right, s0, a_clip, 0.34 * pan)

    # --- ACT 3 (Bars 4-7, 6.4s - 11.2s): Cosmic Singularity Breakdown & Snare Build ---
    _mix(left, int(round(6.4 * sr)), boom, 0.90)
    _mix(right, int(round(6.4 * sr)), boom, 0.90)
    for bar_offset in range(3):
        bar = 4 + bar_offset
        bar_t = bar * BAR_SEC
        ci = (bar_offset + 1) % 4  # BbMaj7 -> Cadd9 -> A7 (epic lift into drop!)
        c_l, c_r = _synth_supersaw_chord(sr, chords[ci], BAR_SEC + 0.05, BEAT_SEC, sidechain=0.22)
        gain = 0.78 if bar_offset < 2 else 0.92
        _mix(left, int(round(bar_t * sr)), c_l, gain)
        _mix(right, int(round(bar_t * sr)), c_r, gain)
        # Shimmering slow cosmic chimes in Bars 4-5
        arp = arp_notes[ci]
        for step in range(8):
            st = bar_t + step * 0.5 * BEAT_SEC
            if bar == 6 and step >= 7:
                continue  # Leave breathless 0.1s gap right before climax drop!
            s0 = int(round(st * sr))
            chime = _synth_crystal_arp(sr, arp[step % len(arp)] + 12, 0.42)
            pan = 0.2 + 0.6 * (step / 7.0)
            _mix(left, s0, chime, 0.26 * (1.0 - pan))
            _mix(right, s0, chime, 0.26 * pan)
        # Heartbeat low pulses on Bars 4-5
        if bar_offset < 2:
            for b in (0, 2):
                s0 = int(round((bar_t + b * BEAT_SEC) * sr))
                _mix(left, s0, kick, 0.65)
                _mix(right, s0, kick, 0.65)

    # Accelerating epic snare roll + riser across Bar 6 (9.6s -> 11.10s)
    r2_l, r2_r = _synth_riser(sr, rng, 1.50)
    _mix(left, int(round(9.6 * sr)), r2_l, 1.15)
    _mix(right, int(round(9.6 * sr)), r2_r, 1.15)
    roll_times = (
        [9.6 + i * 0.20 for i in range(4)]     # 8th notes (0.8s)
        + [10.4 + i * 0.10 for i in range(4)]  # 16th notes (0.4s)
        + [10.8 + i * 0.05 for i in range(6)]  # 32nd notes (0.3s) -> stops at 11.10s!
    )
    for idx_r, rt in enumerate(roll_times):
        u = idx_r / max(1, len(roll_times) - 1)
        sn = _synth_snare(sr, rng, pitch_mul=0.95 + 0.65 * u, dur=0.14)
        s0 = int(round(rt * sr))
        _mix(left, s0, sn, 0.45 + 0.48 * u)
        _mix(right, s0, sn, 0.45 + 0.48 * u)

    # --- ACT 4 (Bars 7-10, 11.2s - 16.0s): OVERDRIVE CLIMAX! Maximum Power! ---
    _mix(left, int(round(11.2 * sr)), boom, 1.10)
    _mix(right, int(round(11.2 * sr)), boom, 1.10)
    # Heroic melodic theme (16 eighth-note / quarter-note phrasing across 3 bars)
    # Bar 7 (Dm), Bar 8 (Bb -> C), Bar 9 (Dm -> A7 -> climax peak!)
    lead_events = [
        # (time_from_11.2, midi, dur)
        (0.0, 74, 0.38), (0.4, 77, 0.38), (0.8, 76, 0.38), (1.2, 72, 0.38),
        (1.6, 74, 0.58), (2.2, 69, 0.20), (2.4, 70, 0.38), (2.8, 72, 0.38),
        (3.2, 74, 0.38), (3.6, 76, 0.38), (4.0, 77, 0.38), (4.4, 81, 0.40),
    ]
    for dt_ev, midi, dur in lead_events:
        s0 = int(round((11.2 + dt_ev) * sr))
        ld = _synth_hero_lead(sr, midi, dur)
        _mix(left, s0, ld, 0.42)
        _mix(right, s0, ld, 0.42)

    for bar_offset in range(3):
        bar = 7 + bar_offset
        bar_t = bar * BAR_SEC
        ci = [0, 1, 2][bar_offset]
        c_l, c_r = _synth_supersaw_chord(sr, chords[ci], BAR_SEC, BEAT_SEC, sidechain=0.78)
        _mix(left, int(round(bar_t * sr)), c_l, 0.92)
        _mix(right, int(round(bar_t * sr)), c_r, 0.92)
        for b in range(4):
            bt = bar_t + b * BEAT_SEC
            s0 = int(round(bt * sr))
            _mix(left, s0, kick_heavy, 0.98)
            _mix(right, s0, kick_heavy, 0.98)
            if b in (1, 3):
                _mix(left, s0, snare, 0.88)
                _mix(right, s0, snare, 0.88)
            for sub in range(4):
                hs = int(round((bt + sub * 0.25 * BEAT_SEC) * sr))
                hc = hat_o if sub == 2 else hat_c
                g = 0.62 if sub == 2 else 0.32
                _mix(left, hs, hc, g)
                _mix(right, hs, hc, g)
        root = bass_roots[ci]
        arp = arp_notes[ci]
        for step in range(16):
            st = bar_t + step * 0.25 * BEAT_SEC
            s0 = int(round(st * sr))
            b_midi = root + (12 if step % 2 == 1 else 0)
            b_clip = _synth_cyber_bass(sr, b_midi, 0.095)
            _mix(left, s0, b_clip, 0.52)
            _mix(right, s0, b_clip, 0.52)
            a_clip = _synth_crystal_arp(sr, arp[step % len(arp)] + 12, 0.16)
            pan = 0.20 + 0.60 * (step % 2)
            _mix(left, s0, a_clip, 0.24 * (1.0 - pan))
            _mix(right, s0, a_clip, 0.24 * pan)

    # --- ACT 5 (Bars 10-12, 16.0s - 19.2s): Grand Resolution Chord & Shimmering Tail ---
    s_fin = int(round(16.0 * sr))
    _mix(left, s_fin, boom, 0.95)
    _mix(right, s_fin, boom, 0.95)
    # Lush final Dmaj9 / Dsus2 heroic resolution chord ringing out smoothly
    fin_l, fin_r = _synth_supersaw_chord(sr, [38, 45, 50, 57, 64, 69, 74], 3.15, BEAT_SEC, sidechain=0.0)
    tail_env = np.exp(-np.linspace(0.0, 2.8, len(fin_l)))
    _mix(left, s_fin, fin_l * tail_env, 0.88)
    _mix(right, s_fin, fin_r * tail_env, 0.88)
    # Descending crystal chime resolution
    for idx_c, midi_c in enumerate([86, 81, 76, 74]):
        sc = int(round((16.0 + idx_c * 0.35) * sr))
        ch = _synth_crystal_arp(sr, midi_c, 0.95)
        pan = 0.25 + 0.50 * (idx_c / 3.0)
        _mix(left, sc, ch, 0.34 * (1.0 - pan))
        _mix(right, sc, ch, 0.34 * pan)

    # --- MASTERING: Stereo Dotted-8th Ping-Pong Delay + Shimmer Taps + Soft Limiter ---
    d_dotted = int(round(0.30 * sr))  # Dotted 8th at 150 BPM!
    d_l = np.zeros_like(left)
    d_r = np.zeros_like(right)
    d_l[d_dotted:] += right[:-d_dotted] * 0.22
    d_r[d_dotted:] += left[:-d_dotted] * 0.22
    d_l[2 * d_dotted :] += left[: -2 * d_dotted] * 0.11
    d_r[2 * d_dotted :] += right[: -2 * d_dotted] * 0.11
    # Multi-tap spacious reverb tail
    for tap_ms, g_l, g_r in ((37, 0.10, 0.05), (67, 0.05, 0.10), (113, 0.07, 0.06), (179, 0.05, 0.06)):
        tap = int(tap_ms * sr / 1000)
        d_l[tap:] += left[:-tap] * g_l + right[:-tap] * (g_r * 0.5)
        d_r[tap:] += right[:-tap] * g_r + left[:-tap] * (g_l * 0.5)

    left = left + d_l
    right = right + d_r

    # Clean fade-in (15ms) and fade-out (0.75s)
    fi = int(0.015 * sr)
    fo = int(0.75 * sr)
    left[:fi] *= np.linspace(0.0, 1.0, fi)
    right[:fi] *= np.linspace(0.0, 1.0, fi)
    left[-fo:] *= np.linspace(1.0, 0.0, fo) ** 1.5
    right[-fo:] *= np.linspace(1.0, 0.0, fo) ** 1.5

    # Normalize & soft-clip master bus
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    scale = 1.12 / peak
    left = np.tanh(left * scale) * 0.92
    right = np.tanh(right * scale) * 0.92

    # Write 16-bit PCM stereo WAV
    interleaved = np.empty(n * 2, dtype=np.int16)
    interleaved[0::2] = np.clip(left * 32767.0, -32768, 32767).astype(np.int16)
    interleaved[1::2] = np.clip(right * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(interleaved.tobytes())

    # --- PRECOMPUTE PER-FRAME AUDIO-REACTIVE FFT FEATURES ---
    mono = 0.5 * (left + right)
    fft_size = 2048
    hann = np.hanning(fft_size)
    freqs = np.fft.rfftfreq(fft_size, d=1.0 / sr)
    band_edges = np.geomspace(38.0, 11500.0, 33)
    band_masks = [
        (freqs >= band_edges[i]) & (freqs < band_edges[i + 1]) for i in range(32)
    ]
    bass_mask = (freqs >= 32.0) & (freqs <= 145.0)
    mid_mask = (freqs >= 220.0) & (freqs <= 2400.0)

    spectrum = np.zeros((TOTAL_FRAMES, 32), dtype=np.float32)
    bass_env = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    mid_env = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    rms_env = np.zeros(TOTAL_FRAMES, dtype=np.float32)

    for f in range(TOTAL_FRAMES):
        center = int((f + 0.5) * sr / FPS)
        i0 = center - fft_size // 2
        i1 = i0 + fft_size
        win = np.zeros(fft_size, dtype=np.float64)
        s0 = max(0, i0)
        s1 = min(n, i1)
        if s1 > s0:
            win[s0 - i0 : s1 - i0] = mono[s0:s1]
        rms_env[f] = float(np.sqrt(np.mean(win * win)))
        mag = np.abs(np.fft.rfft(win * hann))
        bass_env[f] = float(np.mean(mag[bass_mask]))
        mid_env[f] = float(np.mean(mag[mid_mask]))
        for bi, bm in enumerate(band_masks):
            if np.any(bm):
                spectrum[f, bi] = float(np.log1p(np.mean(mag[bm]) * 0.14))

    # Normalize & apply crisp attack / smooth release smoothing
    for arr in (bass_env, mid_env, rms_env):
        mx = float(np.percentile(arr, 98)) + 1e-6
        arr[:] = np.clip(arr / mx, 0.0, 1.35)
    sp_max = float(np.percentile(spectrum, 99)) + 1e-6
    spectrum = np.clip(spectrum / sp_max, 0.0, 1.0)
    for f in range(1, TOTAL_FRAMES):
        spectrum[f] = np.maximum(spectrum[f], spectrum[f - 1] * 0.78)
        bass_env[f] = max(bass_env[f], bass_env[f - 1] * 0.62)

    return {
        "spectrum": spectrum,
        "bass": bass_env,
        "mid": mid_env,
        "rms": rms_env,
    }


# =============================================================================
# 5. CAMERA3D, HDR UPSCALING, MULTI-SCALE BLOOM & CINEMATIC POST-PROCESSING
# =============================================================================

class Camera3D:
    """Shared right-handed 3D camera aligning raymarched shaders & 1280x720 geometry."""

    def __init__(
        self,
        pos: Sequence[float],
        target: Sequence[float],
        focal: float = 1.65,
        roll: float = 0.0,
    ) -> None:
        self.pos = np.array(pos, dtype=np.float32)
        self.target = np.array(target, dtype=np.float32)
        self.focal = float(focal)
        fwd = self.target - self.pos
        fwd_norm = float(np.linalg.norm(fwd)) + 1e-8
        self.forward = fwd / fwd_norm
        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        if abs(float(np.dot(self.forward, world_up))) > 0.99:
            world_up = np.array([0.0, 0.0, 1.0], dtype=np.float32)
        r0 = np.cross(world_up, self.forward)
        r0 = r0 / (float(np.linalg.norm(r0)) + 1e-8)
        u0 = np.cross(self.forward, r0)
        cr, sr_v = math.cos(roll), math.sin(roll)
        self.right = (r0 * cr + u0 * sr_v).astype(np.float32)
        self.up = (-r0 * sr_v + u0 * cr).astype(np.float32)

    def rays(self, ndc_x: np.ndarray, ndc_y: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        dx = self.forward[0] * self.focal + self.right[0] * ndc_x + self.up[0] * ndc_y
        dy = self.forward[1] * self.focal + self.right[1] * ndc_x + self.up[1] * ndc_y
        dz = self.forward[2] * self.focal + self.right[2] * ndc_x + self.up[2] * ndc_y
        inv = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz + 1e-8)
        return dx * inv, dy * inv, dz * inv

    def project(self, pts: np.ndarray, near: float = 0.12) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Project (N, 3) world points -> (sx, sy, cz, valid_mask)."""
        rel = pts - self.pos[None, :]
        cx = rel @ self.right
        cy = rel @ self.up
        cz = rel @ self.forward
        valid = cz > near
        inv_z = self.focal / np.where(valid, cz, 1.0)
        sx = (WIDTH * 0.5) + cx * inv_z * (HEIGHT * 0.5)
        sy = (HEIGHT * 0.5) - cy * inv_z * (HEIGHT * 0.5)
        return sx, sy, cz, valid


class FastImageOps:
    """Precomputed vectorized HDR bilinear upscaler, cumsum blur, bloom & ACES tonemapper."""

    def __init__(self) -> None:
        # Shader NDC grids (SH, SW)
        xs = (np.arange(SW, dtype=np.float32) + 0.5 - SW * 0.5) / (SH * 0.5)
        ys = (SH * 0.5 - (np.arange(SH, dtype=np.float32) + 0.5)) / (SH * 0.5)
        self.s_ndc_x, self.s_ndc_y = np.meshgrid(xs, ys)

        # Bilinear upscale tables: (SH, SW) -> (HEIGHT, WIDTH)
        self._up_shader = self._build_upscale_table(SH, SW, HEIGHT, WIDTH)
        # Bilinear upscale tables: (HEIGHT//4, WIDTH//4) -> (HEIGHT, WIDTH)
        self._up_q4 = self._build_upscale_table(HEIGHT // 4, WIDTH // 4, HEIGHT, WIDTH)

        # Full-res coordinate & radial dispersion grids for vignette + chromatic aberration
        gx, gy = np.meshgrid(
            np.arange(WIDTH, dtype=np.float32),
            np.arange(HEIGHT, dtype=np.float32),
        )
        self.gx = gx
        self.gy = gy
        nx = (gx - WIDTH * 0.5) / (WIDTH * 0.5)
        ny = (gy - HEIGHT * 0.5) / (HEIGHT * 0.5)
        r2 = nx * nx + ny * ny
        self.rad_dx = nx * (0.35 + 0.65 * r2)
        self.rad_dy = ny * (0.35 + 0.65 * r2)
        self.vignette = np.clip(1.04 - 0.34 * r2, 0.32, 1.0)[..., None].astype(np.float32)

        # Precompute tileable subtle film grain pool (8 frames cycled)
        rng = np.random.default_rng(777)
        self.grain_pool = [
            rng.normal(0.0, 1.0, (HEIGHT // 2, WIDTH // 2, 1)).astype(np.float32)
            for _ in range(8)
        ]

    @staticmethod
    def _build_upscale_table(
        sh: int, sw: int, th: int, tw: int
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        yp = np.clip((np.arange(th, dtype=np.float32) + 0.5) * (sh / th) - 0.5, 0.0, sh - 1.0001)
        iy0 = np.floor(yp).astype(np.int32)
        iy1 = np.minimum(iy0 + 1, sh - 1)
        wy = (yp - iy0)[:, None, None].astype(np.float32)
        xp = np.clip((np.arange(tw, dtype=np.float32) + 0.5) * (sw / tw) - 0.5, 0.0, sw - 1.0001)
        ix0 = np.floor(xp).astype(np.int32)
        ix1 = np.minimum(ix0 + 1, sw - 1)
        wx = (xp - ix0)[None, :, None].astype(np.float32)
        return iy0, iy1, wy, ix0, ix1, wx

    @staticmethod
    def _apply_upscale(
        small: np.ndarray,
        table: Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    ) -> np.ndarray:
        iy0, iy1, wy, ix0, ix1, wx = table
        tmp = small[iy0] * (1.0 - wy) + small[iy1] * wy
        return tmp[:, ix0] * (1.0 - wx) + tmp[:, ix1] * wx

    def upscale_shader(self, small: np.ndarray) -> np.ndarray:
        return self._apply_upscale(small, self._up_shader)

    def upscale_q4(self, q4: np.ndarray) -> np.ndarray:
        return self._apply_upscale(q4, self._up_q4)

    @staticmethod
    def box_blur_h(arr: np.ndarray, r: int) -> np.ndarray:
        if r <= 0:
            return arr
        padded = np.pad(arr, ((0, 0), (r + 1, r), (0, 0)), mode="edge")
        cs = np.cumsum(padded, axis=1, dtype=np.float64)
        return ((cs[:, 2 * r + 1 :, :] - cs[:, : -(2 * r + 1), :]) * (1.0 / (2 * r + 1))).astype(
            np.float32
        )

    @staticmethod
    def box_blur_v(arr: np.ndarray, r: int) -> np.ndarray:
        if r <= 0:
            return arr
        padded = np.pad(arr, ((r + 1, r), (0, 0), (0, 0)), mode="edge")
        cs = np.cumsum(padded, axis=0, dtype=np.float64)
        return ((cs[2 * r + 1 :, :, :] - cs[: -(2 * r + 1), :, :]) * (1.0 / (2 * r + 1))).astype(
            np.float32
        )

    def gaussian_approx(self, arr: np.ndarray, rx: int, ry: int, passes: int = 2) -> np.ndarray:
        out = arr
        for _ in range(passes):
            if rx > 0:
                out = self.box_blur_h(out, rx)
            if ry > 0:
                out = self.box_blur_v(out, ry)
        return out

    def postprocess(
        self,
        hdr: np.ndarray,
        frame_idx: int,
        bloom_strength: float = 0.62,
        bloom_thresh: float = 0.68,
        flare_strength: float = 0.32,
        flare_tint: Tuple[float, float, float] = (0.45, 0.85, 1.35),
        ca_pixels: float = 2.0,
        exposure: float = 1.05,
        grain_strength: float = 0.018,
    ) -> np.ndarray:
        """Apply multi-scale HDR bloom, anamorphic lens streak, chromatic aberration & ACES."""
        # 1. Quarter-resolution (180x320) bright-pass extraction
        q4 = hdr.reshape(HEIGHT // 4, 4, WIDTH // 4, 4, 3).mean(axis=(1, 3))
        luma = q4[..., 0] * 0.2126 + q4[..., 1] * 0.7152 + q4[..., 2] * 0.0722
        knee = np.maximum(0.0, luma - bloom_thresh) / (luma + 1e-4)
        bright = q4 * knee[..., None]

        # 2. Dual-scale isotropic bloom + wide horizontal anamorphic lens flare
        b_tight = self.gaussian_approx(bright, 4, 4, passes=2)
        b_wide = self.gaussian_approx(bright, 14, 14, passes=2)
        glow_q4 = b_tight * (bloom_strength * 0.68) + b_wide * (bloom_strength * 0.55)

        if flare_strength > 0.001:
            flare_src = np.maximum(0.0, q4 - (bloom_thresh + 0.35))
            streak = self.gaussian_approx(flare_src, 44, 1, passes=2)
            tint = np.array(flare_tint, dtype=np.float32)[None, None, :]
            glow_q4 = glow_q4 + streak * tint * flare_strength

        comp = hdr + self.upscale_q4(glow_q4)

        # 3. Radial chromatic aberration (disperses R outward, B inward)
        if ca_pixels > 0.35:
            xr = np.clip(np.rint(self.gx - self.rad_dx * ca_pixels).astype(np.int32), 0, WIDTH - 1)
            yr = np.clip(np.rint(self.gy - self.rad_dy * ca_pixels).astype(np.int32), 0, HEIGHT - 1)
            xb = np.clip(np.rint(self.gx + self.rad_dx * ca_pixels).astype(np.int32), 0, WIDTH - 1)
            yb = np.clip(np.rint(self.gy + self.rad_dy * ca_pixels).astype(np.int32), 0, HEIGHT - 1)
            ca_out = np.empty_like(comp)
            ca_out[..., 0] = comp[yr, xr, 0]
            ca_out[..., 1] = comp[..., 1]
            ca_out[..., 2] = comp[yb, xb, 2]
            comp = ca_out

        # 4. Exposure, optical vignette & ACES filmic tone mapping
        x = np.maximum(0.0, comp * (exposure * self.vignette))
        aces = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)
        ldr = np.clip(aces, 0.0, 1.0)

        # 5. sRGB-like gamma curve + fine animated film grain
        ldr = np.power(ldr, 1.0 / 1.12)
        if grain_strength > 0.0:
            g = self.grain_pool[frame_idx % len(self.grain_pool)]
            g_full = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)
            ldr = np.clip(ldr + g_full * grain_strength, 0.0, 1.0)

        return (ldr * 255.0 + 0.5).astype(np.uint8)


# =============================================================================
# 6. ADDITIVE PARTICLE SPLATTER & NATIVE 1280x720 3D MESH/WIREFRAME ENGINE
# =============================================================================

def splat_particles(
    hdr: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    colors: np.ndarray,
    kernel_size: int = 3,
) -> None:
    """Fast vectorized additive HDR splatting with soft circular bokeh kernel."""
    if len(xs) == 0:
        return
    xi = np.rint(xs).astype(np.int32)
    yi = np.rint(ys).astype(np.int32)
    margin = 2 if kernel_size >= 5 else 1
    m = (xi >= margin) & (xi < WIDTH - margin) & (yi >= margin) & (yi < HEIGHT - margin)
    if not np.any(m):
        return
    xi = xi[m]
    yi = yi[m]
    c = colors[m]

    np.add.at(hdr, (yi, xi), c)
    if kernel_size >= 3:
        c4 = c * 0.46
        np.add.at(hdr, (yi, xi - 1), c4)
        np.add.at(hdr, (yi, xi + 1), c4)
        np.add.at(hdr, (yi - 1, xi), c4)
        np.add.at(hdr, (yi + 1, xi), c4)
        c_diag = c * 0.20
        np.add.at(hdr, (yi - 1, xi - 1), c_diag)
        np.add.at(hdr, (yi - 1, xi + 1), c_diag)
        np.add.at(hdr, (yi + 1, xi - 1), c_diag)
        np.add.at(hdr, (yi + 1, xi + 1), c_diag)
    if kernel_size >= 5:
        c2 = c * 0.14
        np.add.at(hdr, (yi, xi - 2), c2)
        np.add.at(hdr, (yi, xi + 2), c2)
        np.add.at(hdr, (yi - 2, xi), c2)
        np.add.at(hdr, (yi + 2, xi), c2)


def splat_trails(
    hdr: np.ndarray,
    x0: np.ndarray,
    y0: np.ndarray,
    x1: np.ndarray,
    y1: np.ndarray,
    colors: np.ndarray,
    steps: int = 6,
) -> None:
    """Vectorized additive HDR motion-blur streak splatter from (x0,y0) -> (x1,y1)."""
    if len(x0) == 0:
        return
    ts = np.linspace(0.0, 1.0, steps, dtype=np.float32)
    weights = (0.16 + 0.84 * (ts ** 1.6))[:, None, None]
    px = x0[None, :] + (x1 - x0)[None, :] * ts[:, None]
    py = y0[None, :] + (y1 - y0)[None, :] * ts[:, None]
    cols = colors[None, :, :] * weights
    splat_particles(hdr, px.reshape(-1), py.reshape(-1), cols.reshape(-1, 3), kernel_size=3)


def composite_rgba_additive(hdr: np.ndarray, img_rgba: Image.Image, gain: float = 1.0) -> None:
    """Additively blend a native 1280x720 Pillow RGBA layer onto the HDR float32 canvas."""
    arr = np.asarray(img_rgba, dtype=np.float32) * (1.0 / 255.0)
    alpha = arr[..., 3:4]
    hdr += arr[..., :3] * (alpha * gain)


def composite_rgba_over(hdr: np.ndarray, img_rgba: Image.Image, emission_boost: float = 1.15) -> None:
    """Alpha-over blend a solid-shaded native 1280x720 Pillow RGBA layer onto HDR."""
    arr = np.asarray(img_rgba, dtype=np.float32) * (1.0 / 255.0)
    alpha = arr[..., 3:4]
    hdr[:] = hdr * (1.0 - alpha) + arr[..., :3] * (alpha * emission_boost)


def build_geodesic_sphere(radius: float = 1.62) -> Tuple[np.ndarray, List[Tuple[int, int]]]:
    """Build a 1x subdivided icosahedron (42 vertices, 120 edges) with zero hardcoded face typos."""
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    raw = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    verts = np.array(raw, dtype=np.float32)
    verts /= np.linalg.norm(verts, axis=1, keepdims=True)

    # Discover base icosahedron edges (exact edge length ~1.0515 on unit sphere)
    base_edges = set()
    for i in range(len(verts)):
        for j in range(i + 1, len(verts)):
            if float(np.linalg.norm(verts[i] - verts[j])) < 1.18:
                base_edges.add((i, j))

    # Discover faces and subdivide each triangle into 4
    v_list = [v.copy() for v in verts]
    mid_cache: Dict[Tuple[int, int], int] = {}

    def get_mid(a: int, b: int) -> int:
        key = (min(a, b), max(a, b))
        if key not in mid_cache:
            m = v_list[a] + v_list[b]
            m /= float(np.linalg.norm(m))
            mid_cache[key] = len(v_list)
            v_list.append(m)
        return mid_cache[key]

    sub_edges = set()
    for i in range(len(verts)):
        for j in range(i + 1, len(verts)):
            if (i, j) not in base_edges:
                continue
            for k in range(j + 1, len(verts)):
                if (i, k) in base_edges and (j, k) in base_edges:
                    ab = get_mid(i, j)
                    bc = get_mid(j, k)
                    ca = get_mid(k, i)
                    for p, q in (
                        (i, ab), (ab, ca), (ca, i),
                        (j, bc), (bc, ab), (ab, j),
                        (k, ca), (ca, bc), (bc, k),
                        (ab, bc), (bc, ca), (ca, ab),
                    ):
                        sub_edges.add((min(p, q), max(p, q)))

    return np.array(v_list, dtype=np.float32) * radius, sorted(sub_edges)


def build_crystal_mesh() -> Tuple[np.ndarray, np.ndarray]:
    """Build an auto-oriented faceted prismatic crystal (18 vertices, 32 triangles)."""
    verts = [[0.0, 1.62, 0.0]]  # Top apex (0)
    n_ring = 8
    for i in range(n_ring):
        a = 2.0 * math.pi * i / n_ring
        verts.append([0.96 * math.cos(a), 0.36, 0.96 * math.sin(a)])
    for i in range(n_ring):
        a = 2.0 * math.pi * (i + 0.5) / n_ring
        verts.append([0.84 * math.cos(a), -0.44, 0.84 * math.sin(a)])
    verts.append([0.0, -1.62, 0.0])  # Bottom apex (17)
    v_arr = np.array(verts, dtype=np.float32)

    faces = []
    for i in range(n_ring):
        ni = (i + 1) % n_ring
        u0, u1 = 1 + i, 1 + ni
        l0, l1 = 1 + n_ring + i, 1 + n_ring + ni
        faces.append([0, u0, u1])
        faces.append([u0, l0, u1])
        faces.append([u1, l0, l1])
        faces.append([17, l1, l0])

    # Auto-orient every triangle so cross(p1-p0, p2-p0) points strictly outward
    oriented = []
    for f in faces:
        p0, p1, p2 = v_arr[f[0]], v_arr[f[1]], v_arr[f[2]]
        nrm = np.cross(p1 - p0, p2 - p0)
        cen = (p0 + p1 + p2) / 3.0
        if float(np.dot(nrm, cen)) < 0.0:
            oriented.append([f[0], f[2], f[1]])
        else:
            oriented.append(f)
    return v_arr, np.array(oriented, dtype=np.int32)


def draw_3d_ring(
    draw: ImageDraw.ImageDraw,
    cam: Camera3D,
    radius: float,
    rot_mat: np.ndarray,
    color_rgba: Tuple[int, int, int, int],
    segments: int = 84,
    width: int = 2,
    ticks: int = 0,
    center: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    """Project and draw a sleek 3D precision orbital ring with optional radial tick marks."""
    ang = np.linspace(0.0, 2.0 * math.pi, segments + 1, dtype=np.float32)
    pts = np.stack([np.cos(ang) * radius, np.zeros_like(ang), np.sin(ang) * radius], axis=1)
    pts = pts @ rot_mat.T + np.array(center, dtype=np.float32)[None, :]
    sx, sy, _, valid = cam.project(pts)
    for i in range(segments):
        if valid[i] and valid[i + 1]:
            draw.line(
                [(float(sx[i]), float(sy[i])), (float(sx[i + 1]), float(sy[i + 1]))],
                fill=color_rgba,
                width=width,
            )
    if ticks > 0:
        t_ang = np.linspace(0.0, 2.0 * math.pi, ticks, endpoint=False, dtype=np.float32)
        p_in = np.stack([np.cos(t_ang) * (radius * 0.94), np.zeros_like(t_ang), np.sin(t_ang) * (radius * 0.94)], axis=1)
        p_out = np.stack([np.cos(t_ang) * (radius * 1.06), np.zeros_like(t_ang), np.sin(t_ang) * (radius * 1.06)], axis=1)
        c_off = np.array(center, dtype=np.float32)[None, :]
        p_in = p_in @ rot_mat.T + c_off
        p_out = p_out @ rot_mat.T + c_off
        x0, y0, _, v0 = cam.project(p_in)
        x1, y1, _, v1 = cam.project(p_out)
        for i in range(ticks):
            if v0[i] and v1[i]:
                draw.line([(float(x0[i]), float(y0[i])), (float(x1[i]), float(y1[i]))], fill=color_rgba, width=max(1, width - 1))


def draw_speed_lines(
    hdr: np.ndarray,
    seed: int,
    intensity: float,
    color: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    count: int = 96,
    inner_r: float = 0.42,
) -> None:
    """Draw razor-sharp anime radial speed lines (集中線) around screen perimeter."""
    if intensity <= 0.02:
        return
    rng = np.random.default_rng(seed)
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5
    max_r = math.hypot(cx, cy) * 1.08
    col_rgb = (
        int(np.clip(color[0] * 255, 0, 255)),
        int(np.clip(color[1] * 255, 0, 255)),
        int(np.clip(color[2] * 255, 0, 255)),
    )
    angles = rng.uniform(0.0, 2.0 * math.pi, count)
    r_starts = rng.uniform(inner_r, inner_r + 0.30, count) * (HEIGHT * 0.68)
    widths = rng.uniform(0.004, 0.015, count)
    alphas = rng.uniform(0.45, 1.0, count) * clamp01(intensity)

    for a, r0, da, al in zip(angles, r_starts, widths, alphas):
        p0 = (cx + math.cos(a) * r0, cy + math.sin(a) * r0)
        p1 = (cx + math.cos(a - da) * max_r, cy + math.sin(a - da) * max_r)
        p2 = (cx + math.cos(a + da) * max_r, cy + math.sin(a + da) * max_r)
        draw.polygon([p0, p1, p2], fill=(*col_rgb, int(al * 240)))

    composite_rgba_additive(hdr, img, gain=1.25)


# =============================================================================
# 7. FIVE PROCEDURAL VISUAL SCENE ENGINES
# =============================================================================

class SceneAssets:
    """Precomputed 3D meshes, starfields, curl-particle seeds & ribbon paths."""

    def __init__(self) -> None:
        self.geo_verts, self.geo_edges = build_geodesic_sphere(1.66)
        self.crystal_verts, self.crystal_faces = build_crystal_mesh()

        rng = np.random.default_rng(42069)

        # Act 1 ambient orbital dust (600 particles)
        a1_r = rng.uniform(1.9, 5.2, 600).astype(np.float32)
        a1_th = rng.uniform(0.0, 2.0 * math.pi, 600).astype(np.float32)
        a1_y = rng.normal(0.0, 0.95, 600).astype(np.float32)
        self.a1_r = a1_r
        self.a1_th = a1_th
        self.a1_y = a1_y
        self.a1_spd = rng.uniform(0.35, 1.15, 600).astype(np.float32)
        self.a1_col = np.where(
            rng.random((600, 1)) > 0.35,
            np.array([[0.25, 0.95, 1.45]], dtype=np.float32),
            np.array([[1.45, 0.95, 0.25]], dtype=np.float32),
        )

        # Act 2 warp streaks (1,500 particles in cylindrical hyper-corridor)
        n2 = 1500
        a2_ang = rng.uniform(0.0, 2.0 * math.pi, n2).astype(np.float32)
        a2_rad = rng.uniform(0.55, 2.15, n2).astype(np.float32)
        self.a2_x = np.cos(a2_ang) * a2_rad
        self.a2_y = np.sin(a2_ang) * a2_rad
        self.a2_z0 = rng.uniform(0.0, 32.0, n2).astype(np.float32)
        c2_pick = rng.random(n2)
        self.a2_col = np.zeros((n2, 3), dtype=np.float32)
        self.a2_col[c2_pick < 0.48] = (0.15, 1.15, 1.55)   # Electric Cyan
        self.a2_col[(c2_pick >= 0.48) & (c2_pick < 0.84)] = (1.55, 0.18, 0.72)  # Hot Magenta
        self.a2_col[c2_pick >= 0.84] = (1.55, 1.15, 0.35)  # Solar Gold

        # Act 3 3D spiral galaxy & background starfield (3,200 stars)
        n3_gal = 2200
        arm = rng.integers(0, 3, n3_gal)
        rad = np.power(rng.uniform(0.0, 1.0, n3_gal), 0.72).astype(np.float32) * 14.5 + 2.6
        base_ang = arm * (2.0 * math.pi / 3.0) + rad * 0.42 + rng.normal(0.0, 0.42, n3_gal)
        self.a3_gal_r = rad
        self.a3_gal_ang = base_ang.astype(np.float32)
        self.a3_gal_y = rng.normal(0.0, 0.42 + 0.08 * rad, n3_gal).astype(np.float32)
        self.a3_gal_col = np.zeros((n3_gal, 3), dtype=np.float32)
        warm = np.clip(1.3 - rad / 14.0, 0.0, 1.0)
        self.a3_gal_col[:, 0] = 0.55 + 1.05 * warm
        self.a3_gal_col[:, 1] = 0.60 + 0.65 * warm
        self.a3_gal_col[:, 2] = 1.45 - 0.85 * warm
        self.a3_gal_col *= rng.uniform(0.35, 1.35, (n3_gal, 1)).astype(np.float32)

        # Distant spherical star dome (1,000 stars)
        n3_sky = 1000
        u_sky = rng.uniform(-1.0, 1.0, n3_sky)
        phi_sky = rng.uniform(0.0, 2.0 * math.pi, n3_sky)
        s_sky = np.sqrt(1.0 - u_sky * u_sky)
        self.a3_sky_pts = (
            np.stack([s_sky * np.cos(phi_sky), u_sky, s_sky * np.sin(phi_sky)], axis=1).astype(np.float32)
            * 34.0
        )
        tint = rng.uniform(0.0, 1.0, n3_sky).astype(np.float32)
        self.a3_sky_col = np.stack(
            [0.75 + 0.55 * tint, 0.80 + 0.30 * (1.0 - np.abs(tint - 0.5)), 1.35 - 0.55 * tint],
            axis=1,
        ) * rng.uniform(0.35, 1.30, (n3_sky, 1)).astype(np.float32)

        # Act 4 explosive curl-noise particles (2,400 sparks)
        n4 = 2400
        u4 = rng.uniform(-1.0, 1.0, n4)
        p4 = rng.uniform(0.0, 2.0 * math.pi, n4)
        s4 = np.sqrt(1.0 - u4 * u4)
        self.a4_dir = np.stack([s4 * np.cos(p4), u4, s4 * np.sin(p4)], axis=1).astype(np.float32)
        self.a4_spd = rng.uniform(1.1, 4.8, n4).astype(np.float32)
        self.a4_phase = rng.uniform(0.0, 6.283, n4).astype(np.float32)
        self.a4_hue = rng.uniform(0.0, 1.0, n4).astype(np.float32)

        # Act 5 rising golden bokeh embers (360 particles)
        n5 = 360
        self.a5_x = rng.uniform(-5.5, 5.5, n5).astype(np.float32)
        self.a5_y0 = rng.uniform(-3.6, 3.6, n5).astype(np.float32)
        self.a5_z = rng.uniform(-3.8, 4.2, n5).astype(np.float32)
        self.a5_spd = rng.uniform(0.28, 0.92, n5).astype(np.float32)
        self.a5_ph = rng.uniform(0.0, 6.283, n5).astype(np.float32)
        self.a5_col = np.where(
            rng.random((n5, 1)) > 0.30,
            np.array([[1.45, 1.02, 0.36]], dtype=np.float32),
            np.array([[0.45, 1.05, 1.55]], dtype=np.float32),
        ) * rng.uniform(0.35, 1.15, (n5, 1)).astype(np.float32)


# -----------------------------------------------------------------------------
# ACT 1 (0.0s - 3.2s): 覚醒 // IGNITION — Raymarched Gyroid Core + Geodesic Cage
# -----------------------------------------------------------------------------

def _eval_core_sdf(
    px: np.ndarray,
    py: np.ndarray,
    pz: np.ndarray,
    t: float,
    pulse: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lipschitz-safe carved obsidian gyroid sphere + glowing molten inner core."""
    r = np.sqrt(px * px + py * py + pz * pz + 1e-8)
    disp = 0.13 * np.sin(3.1 * px + t * 2.5) * np.sin(3.1 * py - t * 2.0) * np.sin(3.1 * pz + t * 2.2)
    gyr = (
        np.sin(px * 5.0) * np.cos(py * 5.0)
        + np.sin(py * 5.0) * np.cos(pz * 5.0)
        + np.sin(pz * 5.0) * np.cos(px * 5.0)
    )
    # Carve glowing channels where |gyr| < 0.36
    d_gyr = (0.36 - np.abs(gyr)) / 9.2
    d_shell = np.maximum(r - (1.12 + disp + 0.04 * pulse), d_gyr)
    d_inner = r - (0.77 + 0.09 * pulse + 0.04 * np.sin(8.0 * r - t * 9.0))
    return np.minimum(d_shell, d_inner), d_inner, np.abs(gyr)


def render_act1_ignition(
    ops: FastImageOps,
    assets: SceneAssets,
    t: float,
    t_local: float,
    bass: float,
    beat_pulse: float,
) -> np.ndarray:
    # Camera sweeps gently around the core, then warps into it in final 0.38s
    warp = smoothstep(2.75, 3.20, t_local)
    cam_dist = lerp(4.15, 3.35, ease_in_out_cubic(t_local / 2.75)) - warp * 2.25
    az = t_local * 0.42 - 0.5
    elev = 0.18 * math.sin(t_local * 0.9)
    cam_pos = (
        cam_dist * math.sin(az) * math.cos(elev),
        cam_dist * math.sin(elev),
        -cam_dist * math.cos(az) * math.cos(elev),
    )
    focal = 1.68 - warp * 0.65 + beat_pulse * 0.05
    cam = Camera3D(cam_pos, (0.0, 0.0, 0.0), focal=focal, roll=math.sin(t_local * 0.8) * 0.05)

    # Background volumetric glow & opening laser slit (0.0s - 0.65s)
    ndc_x, ndc_y = ops.s_ndc_x, ops.s_ndc_y
    rdx, rdy, rdz = cam.rays(ndc_x, ndc_y)
    r_screen = np.sqrt(ndc_x * ndc_x + ndc_y * ndc_y + 1e-6)

    small = np.zeros((SH, SW, 3), dtype=np.float32)
    # Deep atmospheric abyss + diagonal volumetric rays + core halo
    bg_halo = np.exp(-r_screen * 1.9) * (0.48 + 0.35 * beat_pulse)
    diag = np.exp(-np.abs(ndc_y * 1.4 - ndc_x * 0.42) * 3.8) * np.exp(-r_screen * 0.9)
    small[..., 0] = 0.015 + bg_halo * 0.14 + diag * 0.18
    small[..., 1] = 0.025 + bg_halo * 0.42 + diag * 0.48
    small[..., 2] = 0.060 + bg_halo * 0.82 + diag * 0.85

    # Bounding-sphere culling for super-fast 24-step 3D SDF raymarching
    ro_x, ro_y, ro_z = float(cam.pos[0]), float(cam.pos[1]), float(cam.pos[2])
    r_bound = 1.48
    b_dot = ro_x * rdx + ro_y * rdy + ro_z * rdz
    c_val = ro_x * ro_x + ro_y * ro_y + ro_z * ro_z - r_bound * r_bound
    disc = b_dot * b_dot - c_val
    sqrt_d = np.sqrt(np.maximum(disc, 0.0))
    t_exit = -b_dot + sqrt_d
    mask = (disc > 0.0) & (t_exit > 0.0)

    if np.any(mask):
        dx = rdx[mask]
        dy = rdy[mask]
        dz = rdz[mask]
        t_cur = np.maximum(0.0, -b_dot[mask] - sqrt_d[mask])
        t_max = t_exit[mask]

        # Object rotation matrix (spin the gyroid core smoothly in 3D)
        rmat = rot_y(t_local * 0.72) @ rot_x(t_local * 0.48)
        m00, m01, m02 = float(rmat[0, 0]), float(rmat[0, 1]), float(rmat[0, 2])
        m10, m11, m12 = float(rmat[1, 0]), float(rmat[1, 1]), float(rmat[1, 2])
        m20, m21, m22 = float(rmat[2, 0]), float(rmat[2, 1]), float(rmat[2, 2])

        vol_glow = np.zeros_like(t_cur)
        hit = np.zeros(t_cur.shape, dtype=np.bool_)
        hit_inner = np.zeros(t_cur.shape, dtype=np.bool_)
        hit_gyr = np.ones_like(t_cur)

        for _ in range(24):
            active = (~hit) & (t_cur < t_max)
            if not np.any(active):
                break
            wx = ro_x + dx * t_cur
            wy = ro_y + dy * t_cur
            wz = ro_z + dz * t_cur
            lx = m00 * wx + m01 * wy + m02 * wz
            ly = m10 * wx + m11 * wy + m12 * wz
            lz = m20 * wx + m21 * wy + m22 * wz

            d, d_in, agyr = _eval_core_sdf(lx, ly, lz, t, bass)
            vol_glow += np.where(active, np.exp(-np.maximum(d_in, 0.0) * 6.2) * 0.11, 0.0)
            newly_hit = active & (d < 0.006)
            hit |= newly_hit
            hit_inner = np.where(newly_hit, d_in <= d + 0.004, hit_inner)
            hit_gyr = np.where(newly_hit, agyr, hit_gyr)
            t_cur = np.where(active & (~newly_hit), t_cur + np.maximum(d * 0.74, 0.012), t_cur)

        # Shade surface hits with finite-difference normals + dual colored rim lights
        col_r = vol_glow * (0.25 + 1.05 * beat_pulse)
        col_g = vol_glow * (0.85 + 0.45 * beat_pulse)
        col_b = vol_glow * (1.35 + 0.20 * beat_pulse)

        if np.any(hit):
            hx = ro_x + dx[hit] * t_cur[hit]
            hy = ro_y + dy[hit] * t_cur[hit]
            hz = ro_z + dz[hit] * t_cur[hit]
            lx = m00 * hx + m01 * hy + m02 * hz
            ly = m10 * hx + m11 * hy + m12 * hz
            lz = m20 * hx + m21 * hy + m22 * hz

            eps = 0.008
            d0, _, _ = _eval_core_sdf(lx, ly, lz, t, bass)
            nx = _eval_core_sdf(lx + eps, ly, lz, t, bass)[0] - d0
            ny = _eval_core_sdf(lx, ly + eps, lz, t, bass)[0] - d0
            nz = _eval_core_sdf(lx, ly, lz + eps, t, bass)[0] - d0
            n_inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
            nx, ny, nz = nx * n_inv, ny * n_inv, nz * n_inv
            # Transform normal back to world space (rmat.T)
            wnx = m00 * nx + m10 * ny + m20 * nz
            wny = m01 * nx + m11 * ny + m21 * nz
            wnz = m02 * nx + m12 * ny + m22 * nz

            vx, vy, vz = -dx[hit], -dy[hit], -dz[hit]
            ndotv = np.clip(wnx * vx + wny * vy + wnz * vz, 0.0, 1.0)
            fresnel = (1.0 - ndotv) ** 2.6

            # Key light 1 (Cyan upper-left) & Key light 2 (Molten Gold lower-right)
            l1x, l1y, l1z = -0.58, 0.64, -0.50
            l2x, l2y, l2z = 0.68, -0.42, -0.60
            diff1 = np.maximum(0.0, wnx * l1x + wny * l1y + wnz * l1z)
            diff2 = np.maximum(0.0, wnx * l2x + wny * l2y + wnz * l2z)

            h1x, h1y, h1z = l1x + vx, l1y + vy, l1z + vz
            h1i = 1.0 / np.sqrt(h1x * h1x + h1y * h1y + h1z * h1z + 1e-8)
            spec1 = np.maximum(0.0, (wnx * h1x + wny * h1y + wnz * h1z) * h1i) ** 28.0

            h2x, h2y, h2z = l2x + vx, l2y + vy, l2z + vz
            h2i = 1.0 / np.sqrt(h2x * h2x + h2y * h2y + h2z * h2z + 1e-8)
            spec2 = np.maximum(0.0, (wnx * h2x + wny * h2y + wnz * h2z) * h2i) ** 22.0

            # Glowing molten veins along carved gyroid edges
            vein = np.exp(-np.maximum(0.0, hit_gyr[hit] - 0.36) * 14.0) * (0.95 + 0.90 * beat_pulse)

            shell_r = 0.04 + 0.14 * diff1 + 0.45 * diff2 + 0.30 * spec1 + 1.35 * spec2 + fresnel * 0.45 + vein * 1.45
            shell_g = 0.06 + 0.38 * diff1 + 0.24 * diff2 + 1.15 * spec1 + 0.90 * spec2 + fresnel * 1.15 + vein * 0.95
            shell_b = 0.11 + 0.58 * diff1 + 0.10 * diff2 + 1.45 * spec1 + 0.35 * spec2 + fresnel * 1.65 + vein * 0.35

            # Incandescent white-gold inner core
            in_b = 1.55 + 0.95 * beat_pulse + 0.85 * fresnel
            inner_r = in_b * 1.35
            inner_g = in_b * 1.05
            inner_b = in_b * 0.65

            is_in = hit_inner[hit]
            col_r[hit] = np.where(is_in, inner_r, shell_r) + vol_glow[hit] * 0.55
            col_g[hit] = np.where(is_in, inner_g, shell_g) + vol_glow[hit] * 0.80
            col_b[hit] = np.where(is_in, inner_b, shell_b) + vol_glow[hit] * 1.05

        small[mask, 0] += col_r
        small[mask, 1] += col_g
        small[mask, 2] += col_b

    hdr = ops.upscale_shader(small)

    # Native 1280x720 3D Geodesic Wireframe Cage + Precision Orbital Rings
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    cage_rot = rot_y(-t_local * 0.35) @ rot_x(t_local * 0.22)
    cage_scale = 1.0 + 0.04 * beat_pulse + warp * 0.45
    g_pts = (assets.geo_verts * cage_scale) @ cage_rot.T
    sx, sy, cz, valid = cam.project(g_pts)
    for i, j in assets.geo_edges:
        if valid[i] and valid[j]:
            depth = clamp01(1.35 - 0.18 * (cz[i] + cz[j]) * 0.5)
            al = int(depth * (125 + 65 * beat_pulse))
            draw.line([(float(sx[i]), float(sy[i])), (float(sx[j]), float(sy[j]))], fill=(55, 225, 255, al), width=1)
    # Glowing vertex nodes on front hemisphere
    for i in range(len(sx)):
        if valid[i] and cz[i] < cam_dist + 0.2:
            x, y = float(sx[i]), float(sy[i])
            r_pt = 2.6 if cz[i] < cam_dist - 0.5 else 1.8
            draw.ellipse([x - r_pt, y - r_pt, x + r_pt, y + r_pt], fill=(255, 215, 110, 210))

    draw_3d_ring(draw, cam, 2.05 * cage_scale, rot_x(0.45 + t_local * 0.28) @ rot_y(t_local * 0.5), (40, 225, 255, 165), ticks=36)
    draw_3d_ring(draw, cam, 2.38 * cage_scale, rot_z(-0.55 - t_local * 0.22) @ rot_x(1.15), (255, 185, 65, 145), width=1, ticks=24)
    draw_3d_ring(draw, cam, 2.72 * cage_scale, rot_y(t_local * 0.18) @ rot_x(0.18), (120, 175, 255, 90), width=1)

    # Expanding beat shockwave ring on 1.6s title slam
    if 1.6 <= t_local <= 2.35:
        sp = (t_local - 1.6) / 0.75
        ring_r = 0.6 + ease_out_expo(sp) * 3.8
        ring_al = int((1.0 - sp) ** 1.6 * 220)
        draw_3d_ring(draw, cam, ring_r, rot_x(math.pi * 0.5), (120, 240, 255, ring_al), width=3)

    composite_rgba_additive(hdr, overlay, gain=1.18)

    # Ambient 3D orbital dust particles
    ang_cur = assets.a1_th + t_local * assets.a1_spd
    p3 = np.stack(
        [np.cos(ang_cur) * assets.a1_r, assets.a1_y + 0.15 * np.sin(ang_cur * 2.0), np.sin(ang_cur) * assets.a1_r],
        axis=1,
    )
    px, py, pz, pv = cam.project(p3)
    splat_particles(hdr, px[pv], py[pv], assets.a1_col[pv] * (0.45 + 0.45 * beat_pulse), kernel_size=3)

    # Opening laser-slit vertical reveal (0.0s - 0.62s)
    if t_local < 0.65:
        op = ease_out_quart(t_local / 0.62)
        half_open = max(2.0, op * (HEIGHT * 0.55))
        dist_y = np.abs(ops.gy - HEIGHT * 0.5)
        gate = np.clip((half_open - dist_y) / 14.0, 0.0, 1.0)[..., None]
        slit_glow = np.exp(-np.abs(dist_y - half_open) * 0.18)[..., None] * (1.0 - op * 0.85)
        hdr = hdr * gate + slit_glow * np.array([[[0.55, 1.45, 2.20]]], dtype=np.float32)

    # Warp white-cyan flash at end of Act 1 -> Act 2
    if warp > 0.01:
        draw_speed_lines(hdr, seed=100 + int(t_local * 30), intensity=warp * 1.1, color=(0.55, 0.92, 1.0))
        hdr += (warp ** 2.6) * np.array([[[0.95, 1.55, 2.15]]], dtype=np.float32)

    return hdr


# -----------------------------------------------------------------------------
# ACT 2 (3.2s - 6.4s): 電脳回廊 // HYPER-GRID — Infinite 3D Cyber Megastructure
# -----------------------------------------------------------------------------

def render_act2_hypergrid(
    ops: FastImageOps,
    assets: SceneAssets,
    t: float,
    t_local: float,
    bass: float,
    beat_pulse: float,
) -> np.ndarray:
    cam_z = t_local * 14.5
    # Sinuous flight path along the megastructure tunnel
    cx0 = 0.52 * math.sin(cam_z * 0.18)
    cy0 = 0.36 * math.cos(cam_z * 0.14)
    look_z = cam_z + 4.8
    cx1 = 0.52 * math.sin(look_z * 0.18)
    cy1 = 0.36 * math.cos(look_z * 0.14)
    roll = 0.24 * math.sin(t_local * 1.85) + 0.04 * beat_pulse * math.cos(t_local * 7.0)
    focal = 1.28 + 0.14 * beat_pulse
    cam = Camera3D((cx0, cy0, cam_z), (cx1, cy1, look_z), focal=focal, roll=roll)

    # 18-step vectorized 3D SDF Cybernetic Corridor Raymarch on (SH, SW)
    rdx, rdy, rdz = cam.rays(ops.s_ndc_x, ops.s_ndc_y)
    t_dist = np.full((SH, SW), 0.35, dtype=np.float32)
    hit = np.zeros((SH, SW), dtype=np.bool_)
    hit_ang = np.zeros((SH, SW), dtype=np.float32)
    hit_z = np.zeros((SH, SW), dtype=np.float32)
    hit_rib = np.zeros((SH, SW), dtype=np.float32)

    ro_x, ro_y, ro_z = float(cam.pos[0]), float(cam.pos[1]), float(cam.pos[2])

    for _ in range(18):
        active = (~hit) & (t_dist < 28.0)
        if not np.any(active):
            break
        wx = ro_x + rdx * t_dist
        wy = ro_y + rdy * t_dist
        wz = ro_z + rdz * t_dist
        px = wx - 0.52 * np.sin(wz * 0.18)
        py = wy - 0.36 * np.cos(wz * 0.14)
        tw = wz * 0.075
        ct, st = np.cos(tw), np.sin(tw)
        rx = px * ct - py * st
        ry = px * st + py * ct
        # Rounded square architectural corridor (super-ellipse p=4)
        r_sq = np.sqrt(np.sqrt(rx * rx * rx * rx + ry * ry * ry * ry + 1e-6))
        z_rep = (wz % 2.2) - 1.1
        rib = 0.26 * np.exp(-((z_rep / 0.16) ** 2))
        d_wall = 2.38 - r_sq - rib

        newly = active & (d_wall < 0.045)
        if np.any(newly):
            hit |= newly
            hit_ang = np.where(newly, np.arctan2(ry, rx), hit_ang)
            hit_z = np.where(newly, wz, hit_z)
            hit_rib = np.where(newly, rib, hit_rib)
        t_dist = np.where(active & (~newly), t_dist + np.maximum(d_wall * 0.80, 0.08), t_dist)

    # Procedural cybernetic wall emissive texture
    u_ang = (hit_ang / (2.0 * math.pi)) * 12.0
    v_z = hit_z * 0.55
    grid_a = np.exp(-np.abs(((u_ang + 0.5) % 1.0) - 0.5) * 26.0)
    grid_z = np.exp(-np.abs(((v_z + 0.5) % 1.0) - 0.5) * 22.0)
    # Racing beat-locked light waves rushing down the corridor
    wave = np.exp(-((((hit_z * 0.11 - t * 3.8) % 1.0) - 0.5) ** 2) * 42.0)
    rib_glow = np.clip(hit_rib * 4.2, 0.0, 1.0) ** 2.0
    # Neon racing strips on the four walls
    side_strip = np.exp(-np.abs(np.sin(hit_ang * 2.0)) * 10.0)
    floor_rail = np.exp(-np.abs(np.cos(hit_ang * 2.0)) * 12.0)

    fog = np.exp(-t_dist * 0.085)
    # Vanishing point core glow at horizon
    vanish = np.exp(-t_dist * 0.0) * np.where(hit, 0.0, 1.0)
    c_dist = np.sqrt(ops.s_ndc_x ** 2 + ops.s_ndc_y ** 2)
    horizon_glow = np.exp(-c_dist * 3.2) * (0.95 + 0.65 * beat_pulse)

    # Combine Electric Cyan, Hot Magenta, and Deep Indigo-Obsidian
    w_r = (0.04 + 0.25 * grid_a + 1.55 * rib_glow * (0.65 + 0.7 * bass) + 1.25 * wave * side_strip + 0.95 * floor_rail * grid_z) * fog
    w_g = (0.06 + 1.15 * grid_a + 0.18 * rib_glow + 1.15 * wave * (0.5 + 0.5 * floor_rail) + 0.72 * floor_rail * grid_z) * fog
    w_b = (0.14 + 1.55 * grid_a + 0.95 * rib_glow + 1.65 * wave + 0.30 * floor_rail) * fog

    small = np.zeros((SH, SW, 3), dtype=np.float32)
    small[..., 0] = np.where(hit, w_r, 0.12) + horizon_glow * 1.15 + vanish * 0.55
    small[..., 1] = np.where(hit, w_g, 0.06) + horizon_glow * 0.55 + vanish * 0.95
    small[..., 2] = np.where(hit, w_b, 0.24) + horizon_glow * 1.65 + vanish * 1.45

    hdr = ops.upscale_shader(small)

    # Native 1280x720 3D Akira Light Ribbons weaving helically ahead of the camera
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    ribbon_specs = [
        (0.0, 1.52, (0, 240, 255, 220), 4),
        (math.pi, 1.52, (255, 35, 130, 220), 4),
        (math.pi * 0.5, 1.28, (255, 195, 55, 200), 3),
        (math.pi * 1.5, 1.28, (60, 210, 255, 195), 3),
        (0.75, 1.82, (255, 65, 175, 165), 2),
        (3.89, 1.82, (30, 255, 225, 165), 2),
    ]
    z_samples = np.linspace(cam_z + 0.4, cam_z + 24.0, 44, dtype=np.float32)
    for ph0, rad_r, col_rgba, w_px in ribbon_specs:
        ang_r = z_samples * 0.32 + ph0 - t_local * 2.2
        rx = 0.52 * np.sin(z_samples * 0.18) + np.cos(ang_r) * rad_r
        ry = 0.36 * np.cos(z_samples * 0.14) + np.sin(ang_r) * rad_r
        pts = np.stack([rx, ry, z_samples], axis=1)
        sx, sy, _, valid = cam.project(pts, near=0.2)
        seg = [(float(sx[i]), float(sy[i])) for i in range(len(sx)) if valid[i]]
        if len(seg) >= 2:
            draw.line(seg, fill=col_rgba, width=w_px)
            # Hot white core inside main ribbons
            if w_px >= 3:
                draw.line(seg, fill=(255, 255, 255, 190), width=1)

    # Beat-synced glowing hexagonal energy gates zooming past the camera
    gate_spacing = 6.5
    first_gate = math.floor(cam_z / gate_spacing) * gate_spacing + gate_spacing
    for gi in range(4):
        gz = first_gate + gi * gate_spacing
        g_cx = 0.52 * math.sin(gz * 0.18)
        g_cy = 0.36 * math.cos(gz * 0.14)
        g_al = int(clamp01(1.0 - (gz - cam_z) / 25.0) * (160 + 85 * beat_pulse))
        g_col = (0, 245, 255, g_al) if gi % 2 == 0 else (255, 45, 145, g_al)
        draw_3d_ring(
            draw, cam, 1.92, rot_x(math.pi * 0.5) @ rot_y(gz * 0.08),
            g_col, segments=6, width=2, center=(g_cx, g_cy, gz),
        )

    composite_rgba_additive(hdr, overlay, gain=1.22)

    # 1,500 Hyper-speed 3D warp particle streaks
    z_curr = ((assets.a2_z0 - cam_z * 1.35) % 32.0) + cam_z + 0.35
    z_prev = z_curr + 1.35 + 0.65 * beat_pulse
    cx_p = 0.52 * np.sin(z_curr * 0.18)
    cy_p = 0.36 * np.cos(z_curr * 0.14)
    p_head = np.stack([assets.a2_x + cx_p, assets.a2_y + cy_p, z_curr], axis=1)
    p_tail = np.stack([assets.a2_x + cx_p, assets.a2_y + cy_p, z_prev], axis=1)
    hx, hy, hz, hv = cam.project(p_head, near=0.25)
    tx, ty, _, tv = cam.project(p_tail, near=0.25)
    ok = hv & tv
    depth_fade = np.clip(1.0 - (hz[ok] - 0.5) / 28.0, 0.05, 1.0)[:, None]
    splat_trails(hdr, tx[ok], ty[ok], hx[ok], hy[ok], assets.a2_col[ok] * depth_fade * 0.95, steps=5)

    # Subtle speed lines pulsing on kick hits
    if beat_pulse > 0.35:
        draw_speed_lines(hdr, seed=200 + int(t_local * 30), intensity=(beat_pulse - 0.35) * 0.55, color=(0.35, 0.90, 1.0), count=56, inner_r=0.56)

    return hdr


# -----------------------------------------------------------------------------
# ACT 3 (6.4s - 11.2s): 銀河創成 // COSMIC SINGULARITY — GR Black Hole & 3D Galaxy
# -----------------------------------------------------------------------------

def render_act3_singularity(
    ops: FastImageOps,
    assets: SceneAssets,
    t: float,
    t_local: float,
    bass: float,
    beat_pulse: float,
) -> np.ndarray:
    prog = t_local / 4.8  # 0..1 across 3 bars
    # Final 0.36s dramatic implosion collapse before Act 4 Supernova!
    collapse = smoothstep(4.44, 4.80, t_local)

    # Sweeping cinematic crane orbit around the relativistic black hole
    cam_dist = lerp(11.6, 8.2, ease_in_out_cubic(prog)) - collapse * 1.4
    az = -0.35 + prog * 0.92
    elev = lerp(0.14, 0.33, ease_in_out_cubic(prog))
    cam_pos = (
        cam_dist * math.sin(az) * math.cos(elev),
        cam_dist * math.sin(elev),
        -cam_dist * math.cos(az) * math.cos(elev),
    )
    focal = 1.62 + 0.06 * beat_pulse + collapse * 0.55
    cam = Camera3D(cam_pos, (0.0, 0.0, 0.0), focal=focal, roll=0.14 - prog * 0.10)

    rdx, rdy, rdz = cam.rays(ops.s_ndc_x, ops.s_ndc_y)
    ro_x, ro_y, ro_z = float(cam.pos[0]), float(cam.pos[1]), float(cam.pos[2])

    # General Relativity Null Geodesic Tracer (Schwarzschild r_s = 1.0, photon sphere = 1.5)
    # Only integrate rays entering the R_bound = 8.4 gravitational influence sphere
    r_bound = 8.4
    b_dot = ro_x * rdx + ro_y * rdy + ro_z * rdz
    c_val = ro_x * ro_x + ro_y * ro_y + ro_z * ro_z - r_bound * r_bound
    disc = b_dot * b_dot - c_val
    sqrt_d = np.sqrt(np.maximum(disc, 0.0))
    mask = (disc > 0.0) & ((-b_dot + sqrt_d) > 0.0)

    # Background curved-ray exit directions (start straight for non-masked rays)
    exit_vx = rdx.copy()
    exit_vy = rdy.copy()
    exit_vz = rdz.copy()
    captured_full = np.zeros((SH, SW), dtype=np.bool_)

    acc_r_full = np.zeros((SH, SW), dtype=np.float32)
    acc_g_full = np.zeros((SH, SW), dtype=np.float32)
    acc_b_full = np.zeros((SH, SW), dtype=np.float32)
    trans_full = np.ones((SH, SW), dtype=np.float32)

    if np.any(mask):
        vx = rdx[mask]
        vy = rdy[mask]
        vz = rdz[mask]
        t_enter = np.maximum(0.0, -b_dot[mask] - sqrt_d[mask])
        px = ro_x + vx * t_enter
        py = ro_y + vy * t_enter
        pz = ro_z + vz * t_enter

        # Conserved specific angular momentum squared h^2 = |p x v|^2
        hx = py * vz - pz * vy
        hy = pz * vx - px * vz
        hz = px * vy - py * vx
        h2 = hx * hx + hy * hy + hz * hz

        acc_r = np.zeros_like(px)
        acc_g = np.zeros_like(px)
        acc_b = np.zeros_like(px)
        trans = np.ones_like(px)
        alive = np.ones(px.shape, dtype=np.bool_)
        captured = np.zeros(px.shape, dtype=np.bool_)

        # Slightly shrink accretion disk inward during final implosion
        disk_shrink = 1.0 - 0.32 * collapse

        for _ in range(30):
            if not np.any(alive):
                break
            r2 = px * px + py * py + pz * pz
            r = np.sqrt(r2 + 1e-8)

            # Event horizon capture (r < 1.04)
            cap_now = alive & (r < 1.04)
            captured |= cap_now
            alive &= ~cap_now

            # Escaped rays moving outward beyond r = 9.0
            outward = (px * vx + py * vy + pz * vz) > 0.0
            alive &= ~((r > 9.0) & outward)

            # Adaptive geodesic step size (finer near photon sphere r=1.5)
            dt = np.clip(0.19 * (r - 0.85), 0.065, 0.56)

            # Razor-sharp incandescent photon-ring halo near r = 1.52
            ph_halo = np.where(
                alive,
                np.exp(-(((r - 1.52) / 0.14) ** 2)) * dt * 0.34 * trans,
                0.0,
            )
            acc_r += ph_halo * 1.45
            acc_g += ph_halo * 1.05
            acc_b += ph_halo * 0.55

            prev_px, prev_py, prev_pz = px, py, pz

            # Exact GR photon deflection: a = -1.5 * h^2 * p / r^5
            inv_r5 = 1.0 / (r2 * r2 * r + 1e-6)
            af = np.where(alive, -1.5 * h2 * inv_r5 * dt, 0.0)
            vx = vx + px * af
            vy = vy + py * af
            vz = vz + pz * af
            v_inv = 1.0 / np.sqrt(vx * vx + vy * vy + vz * vz + 1e-8)
            vx, vy, vz = vx * v_inv, vy * v_inv, vz * v_inv

            step = np.where(alive, dt, 0.0)
            px = px + vx * step
            py = py + vy * step
            pz = pz + vz * step

            # Detect equatorial accretion disk crossing (y = 0)
            crossed = alive & (((prev_py > 0.0) & (py <= 0.0)) | ((prev_py < 0.0) & (py >= 0.0)))
            if np.any(crossed):
                apy0 = np.abs(prev_py[crossed])
                apy1 = np.abs(py[crossed])
                frac = apy0 / (apy0 + apy1 + 1e-6)
                xc = prev_px[crossed] + (px[crossed] - prev_px[crossed]) * frac
                zc = prev_pz[crossed] + (pz[crossed] - prev_pz[crossed]) * frac
                rc = np.sqrt(xc * xc + zc * zc) / max(disk_shrink, 0.3)

                in_disk = (rc > 1.78) & (rc < 7.45)
                if np.any(in_disk):
                    rc_d = rc[in_disk]
                    xc_d = xc[in_disk]
                    zc_d = zc[in_disk]
                    ang = np.arctan2(zc_d, xc_d)
                    # Differential Keplerian swirl (faster near inner edge)
                    phi = ang + (2.8 / (rc_d ** 1.15)) * t_local * 2.1 - 3.8 * np.log(rc_d + 0.1)
                    rings = 0.52 + 0.48 * np.sin(rc_d * 5.6 - t_local * 2.8 + 1.1 * np.sin(phi * 2.0))
                    fil = 0.50 + 0.50 * np.sin(phi * 3.0 + rc_d * 2.2) * np.cos(phi * 5.0 - rc_d * 2.9 + t_local * 1.9)
                    rad_env = (
                        np.clip((rc_d - 1.78) / 0.45, 0.0, 1.0)
                        * np.exp(-np.maximum(0.0, rc_d - 2.25) * 0.46)
                        * np.clip((7.45 - rc_d) / 1.15, 0.0, 1.0)
                    )
                    dens = rad_env * (0.35 + 0.65 * rings) * (0.42 + 0.88 * fil)

                    # Relativistic Doppler beaming (approaching side glows incandescent white-gold)
                    tx_d = -zc_d / (rc_d * disk_shrink + 1e-6)
                    tz_d = xc_d / (rc_d * disk_shrink + 1e-6)
                    v_orb = np.clip(0.64 / np.sqrt(rc_d), 0.0, 0.54)
                    dop = (tx_d * (-vx[crossed][in_disk]) + tz_d * (-vz[crossed][in_disk])) * v_orb
                    beam = (1.0 + 1.42 * dop) ** 2.15
                    hot = np.clip(0.50 + 0.85 * dop + 0.55 * np.exp(-(rc_d - 2.0) * 0.95), 0.0, 1.35)

                    # Blackbody solar-gold / incandescent-white / crimson palette
                    dr = 0.95 + 0.65 * hot
                    dg = 0.22 + 0.92 * (hot ** 1.25)
                    db = 0.05 + 0.88 * (hot ** 2.25)

                    c_idx = np.flatnonzero(crossed)[in_disk]
                    tr_d = trans[c_idx]
                    emit = dens * beam * (1.75 + 0.45 * bass + 0.95 * collapse) * tr_d
                    acc_r[c_idx] += emit * dr
                    acc_g[c_idx] += emit * dg
                    acc_b[c_idx] += emit * db
                    trans[c_idx] *= np.exp(-dens * 0.92)

        acc_r_full[mask] = acc_r
        acc_g_full[mask] = acc_g
        acc_b_full[mask] = acc_b
        trans_full[mask] = trans
        captured_full[mask] = captured
        exit_vx[mask] = vx
        exit_vy[mask] = vy
        exit_vz[mask] = vz

    # Gravitationally-lensed cosmic Milky Way nebula band sampled from bent exit rays!
    gal_band = np.exp(-((exit_vy * 1.9 + exit_vx * 0.45) ** 2) * 3.8)
    neb_tex = 0.5 + 0.5 * np.sin(exit_vx * 6.0 + exit_vz * 5.0) * np.cos(exit_vy * 7.5 - exit_vx * 4.0)
    bg_mask = np.where(captured_full, 0.0, trans_full)
    small = np.zeros((SH, SW, 3), dtype=np.float32)
    small[..., 0] = acc_r_full + bg_mask * (0.015 + gal_band * (0.14 + 0.14 * neb_tex))
    small[..., 1] = acc_g_full + bg_mask * (0.020 + gal_band * (0.12 + 0.12 * neb_tex))
    small[..., 2] = acc_b_full + bg_mask * (0.048 + gal_band * (0.28 + 0.24 * neb_tex))

    hdr = ops.upscale_shader(small)

    # Native 1280x720 3D Spiral Galaxy & Distant Star Dome (eclipsed by Event Horizon!)
    bh_cx, bh_cy, bh_cz, _ = cam.project(np.zeros((1, 3), dtype=np.float32))
    bh_sx, bh_sy, bh_depth = float(bh_cx[0]), float(bh_cy[0]), float(bh_cz[0])
    # Apparent shadow pixel radius = focal * b_crit / bh_depth * (H/2)
    shadow_r_px = (cam.focal * 2.52 / max(bh_depth, 1.0)) * (HEIGHT * 0.5)

    # 3D Spiral galaxy particles orbiting the black hole
    gal_ang = assets.a3_gal_ang + t_local * (0.95 / np.sqrt(assets.a3_gal_r))
    g_pts = np.stack(
        [np.cos(gal_ang) * assets.a3_gal_r, assets.a3_gal_y, np.sin(gal_ang) * assets.a3_gal_r],
        axis=1,
    )
    # Tilt galaxy gently
    g_pts = g_pts @ rot_z(0.14).T
    gx, gy, gz, gv = cam.project(g_pts, near=0.4)
    in_shadow = (gz > bh_depth) & (((gx - bh_sx) ** 2 + (gy - bh_sy) ** 2) < (shadow_r_px ** 2))
    g_ok = gv & (~in_shadow)
    splat_particles(hdr, gx[g_ok], gy[g_ok], assets.a3_gal_col[g_ok], kernel_size=3)

    # Distant background stars (also occluded behind black hole shadow)
    sx, sy, sz, sv = cam.project(assets.a3_sky_pts, near=0.5)
    sky_shadow = ((sx - bh_sx) ** 2 + (sy - bh_sy) ** 2) < ((shadow_r_px * 1.04) ** 2)
    s_ok = sv & (~sky_shadow)
    splat_particles(hdr, sx[s_ok], sy[s_ok], assets.a3_sky_col[s_ok], kernel_size=3)

    # Implosion energy suction lines & blinding central pinpoint right before Act 4 Supernova!
    if collapse > 0.02:
        draw_speed_lines(hdr, seed=300 + int(t_local * 30), intensity=collapse * 1.25, color=(1.0, 0.85, 0.45), count=110, inner_r=0.18)
        pin_r = np.sqrt((ops.gx - bh_sx) ** 2 + (ops.gy - bh_sy) ** 2)
        pin = np.exp(-pin_r / (18.0 + 75.0 * (1.0 - collapse)))[..., None] * (collapse ** 1.5) * 4.5
        hdr += pin * np.array([[[1.5, 1.25, 0.85]]], dtype=np.float32)

    return hdr


# -----------------------------------------------------------------------------
# ACT 4 (11.2s - 16.0s): 神域覚醒 // OVERDRIVE CLIMAX — Plasma + 3D Torus Knot
# -----------------------------------------------------------------------------

def _build_torus_knot_mesh(
    t_local: float, bass: float, beat_pulse: float, nu: int = 76, nv: int = 10
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Generate a live-morphing 3D (3, 5) Torus Knot solid tube mesh (verts, quad_faces, u_norm)."""
    p, q = 3.0, 5.0
    u = np.linspace(0.0, 2.0 * math.pi, nu, endpoint=False, dtype=np.float32)
    morph = 0.18 * math.sin(t_local * 1.7)
    r_k = (2.05 + (0.76 + morph) * np.cos(q * u)) * 0.72
    cx = r_k * np.cos(p * u)
    cy = r_k * np.sin(p * u)
    cz = (0.78 + morph * 0.8) * np.sin(q * u) * 0.72
    center = np.stack([cx, cy, cz], axis=1)  # (nu, 3)

    # Tangent via cyclic central difference
    tang = np.roll(center, -1, axis=0) - np.roll(center, 1, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-8
    # Stable radial-orthogonal normal frame
    rad = center / (np.linalg.norm(center, axis=1, keepdims=True) + 1e-8)
    nrm = rad - np.sum(rad * tang, axis=1, keepdims=True) * tang
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-8
    binrm = np.cross(tang, nrm)

    v = np.linspace(0.0, 2.0 * math.pi, nv, endpoint=False, dtype=np.float32)
    cv, sv = np.cos(v)[None, :, None], np.sin(v)[None, :, None]
    # Audio-reactive harmonic breathing along the tube!
    tube_r = (0.21 + 0.065 * np.sin(u * 6.0 - t_local * 7.5) + 0.055 * bass + 0.035 * beat_pulse)[:, None, None]
    verts = center[:, None, :] + tube_r * (cv * nrm[:, None, :] + sv * binrm[:, None, :])
    verts = verts.reshape(nu * nv, 3)

    # Build quad indices (nu * nv, 4) with outward winding:
    # (i,j) -> (i,j+1) -> (i+1,j+1) -> (i+1,j) ensures cross(p1-p0, p3-p0) = cross(e_v, e_u) = OUTWARD!
    i_idx = np.arange(nu, dtype=np.int32)[:, None]
    j_idx = np.arange(nv, dtype=np.int32)[None, :]
    ni = (i_idx + 1) % nu
    nj = (j_idx + 1) % nv
    q0 = i_idx * nv + j_idx
    q1 = i_idx * nv + nj
    q2 = ni * nv + nj
    q3 = ni * nv + j_idx
    quads = np.stack([q0, q1, q2, q3], axis=-1).reshape(-1, 4)
    u_face = np.repeat(u / (2.0 * math.pi), nv)
    return verts, quads, u_face


def render_act4_overdrive(
    ops: FastImageOps,
    assets: SceneAssets,
    t: float,
    t_local: float,
    bass: float,
    beat_pulse: float,
) -> np.ndarray:
    # Dynamic heroic orbital camera with kick-synced FOV punch & shake
    cam_dist = 4.65 - 0.35 * math.sin(t_local * 1.1) - 0.22 * beat_pulse
    az = t_local * 0.58
    elev = 0.22 * math.sin(t_local * 1.25)
    cam_pos = (
        cam_dist * math.sin(az) * math.cos(elev),
        cam_dist * math.sin(elev),
        -cam_dist * math.cos(az) * math.cos(elev),
    )
    roll = 0.14 * math.sin(t_local * 1.4) + 0.035 * beat_pulse * math.sin(t * 25.0)
    cam = Camera3D(cam_pos, (0.0, 0.0, 0.0), focal=1.55 + 0.12 * beat_pulse, roll=roll)

    # Layer 1 (480x270): Multi-octave domain-warped prismatic fluid nebula
    nx, ny = ops.s_ndc_x, ops.s_ndc_y
    r = np.sqrt(nx * nx + ny * ny + 1e-6)
    ang = np.arctan2(ny, nx)
    px = nx * 1.45
    py = ny * 1.45
    qx = np.sin(px * 1.8 + t * 1.1) * np.cos(py * 1.9 - t * 0.9)
    qy = np.cos(px * 2.1 - t * 1.0) * np.sin(py * 1.7 + t * 1.2)
    rx = np.sin((px + 1.45 * qx) * 2.2 - t * 1.6)
    ry = np.cos((py + 1.45 * qy) * 2.2 + t * 1.4)
    val = 0.5 + 0.5 * np.sin((px + 1.3 * rx) * 2.4 + (py + 1.3 * ry) * 2.1 + r * 2.2 - t * 2.8)
    # Radial shockwave rings rippling out on every beat
    shock = np.exp(-(((r - (0.25 + (1.0 - beat_pulse) * 1.45)) / 0.12) ** 2)) * (0.45 + 0.55 * bass)
    # Prismatic cyberpunk-gold palette
    pal = cosine_palette(
        val * 0.85 + r * 0.22 - t * 0.20,
        (0.24, 0.18, 0.34),
        (0.36, 0.30, 0.42),
        (1.0, 1.0, 0.85),
        (0.05, 0.32, 0.62),
    )
    radial_falloff = np.exp(-r * 0.55)[..., None]
    small = pal * (0.38 + 0.58 * radial_falloff + 0.38 * bass)
    small += shock[..., None] * np.array([[[0.55, 1.05, 1.45]]], dtype=np.float32)
    # Blinding core burst right behind the 3D torus knot
    core_b = np.exp(-r * 2.8)[..., None] * (0.95 + 0.85 * beat_pulse)
    small += core_b * np.array([[[1.35, 0.92, 0.55]]], dtype=np.float32)
    # Radial plasma rays
    rays = (0.5 + 0.5 * np.sin(ang * 10.0 + t * 3.0 + rx * 2.0)) ** 4.0 * np.exp(-r * 0.9) * 0.28
    small += rays[..., None] * np.array([[[0.25, 0.95, 1.35]]], dtype=np.float32)

    hdr = ops.upscale_shader(small)

    # Layer 2 (Native 1280x720): Solid Blinn-Phong + Iridescent Fresnel 3D Torus Knot
    verts, quads, u_face = _build_torus_knot_mesh(t_local, bass, beat_pulse)
    obj_rot = rot_y(t_local * 0.92) @ rot_x(t_local * 0.64) @ rot_z(t_local * 0.31)
    w_verts = verts @ obj_rot.T
    sx, sy, cz, valid = cam.project(w_verts, near=0.35)

    p0 = w_verts[quads[:, 0]]
    p1 = w_verts[quads[:, 1]]
    p2 = w_verts[quads[:, 2]]
    p3 = w_verts[quads[:, 3]]
    centers = 0.25 * (p0 + p1 + p2 + p3)
    normals = np.cross(p1 - p0, p3 - p0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-8

    view_v = cam.pos[None, :] - centers
    view_v /= np.linalg.norm(view_v, axis=1, keepdims=True) + 1e-8
    ndotv = np.sum(normals * view_v, axis=1)

    q_valid = valid[quads[:, 0]] & valid[quads[:, 1]] & valid[quads[:, 2]] & valid[quads[:, 3]]
    vis = q_valid & (ndotv > -0.05)

    if np.any(vis):
        vis_idx = np.flatnonzero(vis)
        z_cent = 0.25 * (cz[quads[vis_idx, 0]] + cz[quads[vis_idx, 1]] + cz[quads[vis_idx, 2]] + cz[quads[vis_idx, 3]])
        order = vis_idx[np.argsort(-z_cent)]

        # Vectorized Blinn-Phong + iridescent Fresnel lighting for all visible quads
        n_v = normals[order]
        vv = view_v[order]
        fres = (1.0 - np.clip(ndotv[order], 0.0, 1.0)) ** 2.4

        l1 = np.array([-0.55, 0.72, -0.42], dtype=np.float32)  # Electric Cyan key
        l2 = np.array([0.70, -0.35, -0.62], dtype=np.float32)  # Hot Magenta / Gold key
        d1 = np.maximum(0.0, n_v @ l1)
        d2 = np.maximum(0.0, n_v @ l2)

        h1 = l1[None, :] + vv
        h1 /= np.linalg.norm(h1, axis=1, keepdims=True) + 1e-8
        sp1 = np.maximum(0.0, np.sum(n_v * h1, axis=1)) ** 24.0

        h2 = l2[None, :] + vv
        h2 /= np.linalg.norm(h2, axis=1, keepdims=True) + 1e-8
        sp2 = np.maximum(0.0, np.sum(n_v * h2, axis=1)) ** 18.0

        # Iridescent metallic base hue shifting cleanly along the knot parameter u
        irid = cosine_palette(
            u_face[order] * 2.0 + fres * 0.45 - t_local * 0.35,
            (0.45, 0.42, 0.55),
            (0.45, 0.38, 0.45),
            (1.0, 1.0, 1.0),
            (0.00, 0.33, 0.67),
        )
        # Beat-synced neon pulse racing along the knot
        pulse_band = np.exp(-((((u_face[order] * 3.0 - t_local * 2.2) % 1.0) - 0.5) ** 2) * 35.0)

        col_r = irid[:, 0] * (0.14 + 0.55 * d1 + 0.65 * d2) + 0.25 * sp1 + 1.05 * sp2 + fres * 0.75 + pulse_band * 0.95
        col_g = irid[:, 1] * (0.14 + 0.68 * d1 + 0.35 * d2) + 0.95 * sp1 + 0.65 * sp2 + fres * 0.95 + pulse_band * 0.75
        col_b = irid[:, 2] * (0.18 + 0.78 * d1 + 0.52 * d2) + 1.20 * sp1 + 0.55 * sp2 + fres * 1.15 + pulse_band * 0.45

        rgb_u8 = np.clip(np.stack([col_r, col_g, col_b], axis=1) * 255.0, 0, 255).astype(np.uint8)
        edge_a = int(125 + 115 * beat_pulse)

        mesh_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        mdraw = ImageDraw.Draw(mesh_img)
        for k, q_idx in enumerate(order):
            qi = quads[q_idx]
            poly = [
                (float(sx[qi[0]]), float(sy[qi[0]])),
                (float(sx[qi[1]]), float(sy[qi[1]])),
                (float(sx[qi[2]]), float(sy[qi[2]])),
                (float(sx[qi[3]]), float(sy[qi[3]])),
            ]
            r8, g8, b8 = int(rgb_u8[k, 0]), int(rgb_u8[k, 1]), int(rgb_u8[k, 2])
            er = min(255, r8 + 75)
            eg = min(255, g8 + 95)
            eb = min(255, b8 + 110)
            mdraw.polygon(poly, fill=(r8, g8, b8, 245), outline=(er, eg, eb, edge_a))

        composite_rgba_over(hdr, mesh_img, emission_boost=1.22)

    # Layer 3 (Native 1280x720): Interlocking Sacred Geometry 3D Gyroscope Rings + Beat Shockwaves
    gyro_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(gyro_img)
    draw_3d_ring(gdraw, cam, 2.38 + 0.08 * beat_pulse, rot_x(t_local * 1.1) @ rot_y(t_local * 0.7), (0, 245, 255, 200), width=2, ticks=48)
    draw_3d_ring(gdraw, cam, 2.74 - 0.06 * beat_pulse, rot_z(-t_local * 0.9) @ rot_x(0.95), (255, 50, 155, 190), width=2, ticks=36)
    draw_3d_ring(gdraw, cam, 3.12 + 0.12 * bass, rot_y(t_local * 0.65) @ rot_z(0.52), (255, 205, 70, 175), width=2, ticks=24)

    # Beat-triggered expanding 3D tilted energy shockwave ring
    beat_phase = (t_local % BEAT_SEC) / BEAT_SEC
    sw_r = 0.85 + ease_out_expo(beat_phase) * 4.4
    sw_a = int(((1.0 - beat_phase) ** 1.5) * 235)
    draw_3d_ring(gdraw, cam, sw_r, rot_x(0.35 * math.sin(t_local)) @ rot_z(0.25 * math.cos(t_local)), (255, 235, 160, sw_a), width=3)
    composite_rgba_additive(hdr, gyro_img, gain=1.25)

    # Layer 4 (Native 1280x720): 2,400 Explosive Curl-Swirl Energy Sparks with Motion Trails
    # Particles explode out on 11.2s drop, then continually stream & orbit in curl trajectories!
    life = (t_local * assets.a4_spd * 0.55 + assets.a4_phase * 0.18) % 2.4
    rad_p = 0.45 + life * 2.15 + 0.35 * beat_pulse
    swirl_a = life * 1.35 + assets.a4_phase * 0.3
    cs_a, sn_a = np.cos(swirl_a), np.sin(swirl_a)
    dx, dy, dz = assets.a4_dir[:, 0], assets.a4_dir[:, 1], assets.a4_dir[:, 2]
    px = (dx * cs_a - dz * sn_a) * rad_p
    py = (dy + 0.25 * np.sin(swirl_a * 2.0)) * rad_p
    pz = (dx * sn_a + dz * cs_a) * rad_p

    # Previous trail position slightly behind in swirl & radius
    rad_prev = np.maximum(0.2, rad_p - (0.28 + 0.20 * beat_pulse))
    sw_prev = swirl_a - 0.10
    csp, snp = np.cos(sw_prev), np.sin(sw_prev)
    p_curr = np.stack([px, py, pz], axis=1)
    p_prev = np.stack([(dx * csp - dz * snp) * rad_prev, (dy + 0.25 * np.sin(sw_prev * 2.0)) * rad_prev, (dx * snp + dz * csp) * rad_prev], axis=1)

    hx, hy, _, hv = cam.project(p_curr, near=0.3)
    tx, ty, _, tv = cam.project(p_prev, near=0.3)
    ok = hv & tv
    spark_cols = cosine_palette(
        assets.a4_hue[ok] + t_local * 0.22,
        (0.75, 0.55, 0.75),
        (0.65, 0.55, 0.65),
        (1.0, 1.0, 1.0),
        (0.02, 0.28, 0.58),
    ) * (1.25 * np.clip(1.15 - life[ok] / 2.4, 0.1, 1.0))[:, None]
    splat_trails(hdr, tx[ok], ty[ok], hx[ok], hy[ok], spark_cols, steps=5)

    # Anime radial speed lines on major beat slams & supernova detonation
    det_burst = max(0.0, 1.0 - t_local / 0.55)
    if det_burst > 0.05 or beat_pulse > 0.52:
        sl_int = max(det_burst * 1.1, (beat_pulse - 0.52) * 1.35)
        draw_speed_lines(hdr, seed=400 + int(t_local * 30), intensity=sl_int, color=(1.0, 0.94, 0.78), count=84, inner_r=0.46)

    # Final Act 4 -> Act 5 white-gold supernova wash (15.65s - 16.0s)
    out_wash = smoothstep(4.45, 4.80, t_local)
    if out_wash > 0.01:
        hdr += (out_wash ** 2.2) * np.array([[[2.4, 2.15, 1.85]]], dtype=np.float32)

    return hdr


# -----------------------------------------------------------------------------
# ACT 5 (16.0s - 19.2s): 余韻 // BEYOND THE LIMIT — Faceted Crystal & Emblem
# -----------------------------------------------------------------------------

def render_act5_finale(
    ops: FastImageOps,
    assets: SceneAssets,
    t: float,
    t_local: float,
    rms: float,
) -> np.ndarray:
    prog = t_local / 3.2
    # Serene slow pullback revealing the jewel-like crystal emblem above the title lockup
    cam_dist = lerp(4.75, 5.45, ease_out_cubic(prog))
    az = -0.25 + prog * 0.55
    cam = Camera3D(
        (cam_dist * math.sin(az), 0.35, -cam_dist * math.cos(az)),
        (0.0, -0.28, 0.0),
        focal=1.75,
        roll=0.0,
    )

    # Pristine deep midnight-sapphire radial cathedral glow (480x270 -> HDR)
    nx, ny = ops.s_ndc_x, ops.s_ndc_y
    cy_off = ny - 0.24
    r = np.sqrt(nx * nx + cy_off * cy_off + 1e-6)
    halo = np.exp(-r * 1.75) * (0.62 + 0.28 * rms)
    horizon = np.exp(-np.abs(ny + 0.14) * 9.5) * np.exp(-np.abs(nx) * 0.85) * 0.42
    small = np.zeros((SH, SW, 3), dtype=np.float32)
    small[..., 0] = 0.014 + halo * 0.28 + horizon * 0.95
    small[..., 1] = 0.022 + halo * 0.46 + horizon * 0.72
    small[..., 2] = 0.056 + halo * 0.95 + horizon * 0.36
    hdr = ops.upscale_shader(small)

    # 3D Faceted Prismatic Crystal centered gently in upper third (y = +0.42)
    c_rot = rot_y(t_local * 0.62 + 0.4) @ rot_x(0.24 * math.sin(t_local * 0.7))
    c_verts = (assets.crystal_verts * 0.82) @ c_rot.T + np.array([[0.0, 0.48, 0.0]], dtype=np.float32)
    sx, sy, cz, valid = cam.project(c_verts, near=0.3)

    faces = assets.crystal_faces
    p0 = c_verts[faces[:, 0]]
    p1 = c_verts[faces[:, 1]]
    p2 = c_verts[faces[:, 2]]
    cens = (p0 + p1 + p2) / 3.0
    nrms = np.cross(p1 - p0, p2 - p0)
    nrms /= np.linalg.norm(nrms, axis=1, keepdims=True) + 1e-8
    vdir = cam.pos[None, :] - cens
    vdir /= np.linalg.norm(vdir, axis=1, keepdims=True) + 1e-8
    ndotv = np.sum(nrms * vdir, axis=1)
    vis = valid[faces[:, 0]] & valid[faces[:, 1]] & valid[faces[:, 2]] & (ndotv > -0.02)

    if np.any(vis):
        v_idx = np.flatnonzero(vis)
        z_c = (cz[faces[v_idx, 0]] + cz[faces[v_idx, 1]] + cz[faces[v_idx, 2]]) / 3.0
        order = v_idx[np.argsort(-z_c)]

        l1 = np.array([-0.45, 0.82, -0.35], dtype=np.float32)
        l2 = np.array([0.72, 0.22, -0.65], dtype=np.float32)
        c_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        cdraw = ImageDraw.Draw(c_img)

        for fi in order:
            nv = nrms[fi]
            vv = vdir[fi]
            fres = (1.0 - clamp01(float(ndotv[fi]))) ** 2.1
            d1 = max(0.0, float(np.dot(nv, l1)))
            d2 = max(0.0, float(np.dot(nv, l2)))
            h1 = l1 + vv
            h1 /= float(np.linalg.norm(h1)) + 1e-8
            sp1 = max(0.0, float(np.dot(nv, h1))) ** 34.0
            h2 = l2 + vv
            h2 /= float(np.linalg.norm(h2)) + 1e-8
            sp2 = max(0.0, float(np.dot(nv, h2))) ** 24.0

            # Diamond-cyan & champagne-gold crystalline refraction
            rr = 0.14 + 0.35 * d1 + 0.65 * d2 + 0.95 * sp1 + 1.15 * sp2 + fres * 0.85
            gg = 0.24 + 0.58 * d1 + 0.52 * d2 + 1.10 * sp1 + 0.95 * sp2 + fres * 1.05
            bb = 0.42 + 0.82 * d1 + 0.32 * d2 + 1.25 * sp1 + 0.65 * sp2 + fres * 1.25

            f_ids = faces[fi]
            poly = [(float(sx[k]), float(sy[k])) for k in f_ids]
            cdraw.polygon(
                poly,
                fill=(int(min(255, rr * 255)), int(min(255, gg * 255)), int(min(255, bb * 255)), 235),
                outline=(235, 248, 255, 225),
            )
        composite_rgba_over(hdr, c_img, emission_boost=1.20)

    # Delicate Golden Concentric Astrolabe Rings orbiting the Crystal
    ring_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ring_img)
    c_pos = (0.0, 0.48, 0.0)
    draw_3d_ring(rdraw, cam, 1.55, rot_x(0.45 + t_local * 0.22) @ rot_y(t_local * 0.4), (255, 210, 105, 195), width=2, ticks=36, center=c_pos)
    draw_3d_ring(rdraw, cam, 1.92, rot_z(-0.35 - t_local * 0.18) @ rot_x(1.12), (90, 220, 255, 165), width=1, ticks=24, center=c_pos)
    composite_rgba_additive(hdr, ring_img, gain=1.18)

    # Gently rising soft bokeh golden embers
    ey = ((assets.a5_y0 + t_local * assets.a5_spd + 3.6) % 7.2) - 3.6
    ex = assets.a5_x + 0.18 * np.sin(t_local * 1.6 + assets.a5_ph)
    e_pts = np.stack([ex, ey, assets.a5_z], axis=1)
    psx, psy, _, pv = cam.project(e_pts, near=0.4)
    twinkle = (0.55 + 0.45 * np.sin(t_local * 4.2 + assets.a5_ph[pv]))[:, None]
    splat_particles(hdr, psx[pv], psy[pv], assets.a5_col[pv] * twinkle, kernel_size=5)

    # Supernova white-gold clearance entry wash (16.0s - 16.55s)
    if t_local < 0.55:
        wash = (1.0 - ease_out_cubic(t_local / 0.55)) ** 1.8
        hdr += wash * np.array([[[2.4, 2.15, 1.85]]], dtype=np.float32)

    return hdr


# =============================================================================
# 8. KINETIC JAPANESE / ENGLISH TYPOGRAPHY & LIVE FFT TELEMETRY HUD
# =============================================================================

def _measure_tracked(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, tracking: float
) -> Tuple[float, float, List[Tuple[str, float, float, float]]]:
    """Measure tracked glyph advances and baseline offsets cleanly with Pillow textbbox."""
    glyphs: List[Tuple[str, float, float, float]] = []
    total_w = 0.0
    max_h = 0.0
    for idx, ch in enumerate(text):
        bb = draw.textbbox((0, 0), ch, font=font)
        gw = float(bb[2] - bb[0])
        gh = float(bb[3] - bb[1])
        glyphs.append((ch, gw, float(bb[0]), float(bb[1])))
        total_w += gw
        if idx < len(text) - 1:
            total_w += tracking
        max_h = max(max_h, gh)
    return total_w, max_h, glyphs


def composite_kinetic_title(
    hdr: np.ndarray,
    ops: FastImageOps,
    fonts: FontManager,
    main_jp: str,
    main_en_fallback: str,
    sub_text: str,
    t_now: float,
    t_start: float,
    t_end: float,
    y_center: int = 360,
    size_main: int = 104,
    size_sub: int = 22,
    accent: Tuple[float, float, float] = (0.25, 0.92, 1.35),
    glitch_on_enter: bool = True,
    slit_reveal: bool = True,
    tracking_start: float = 28.0,
    tracking_end: float = 8.0,
) -> None:
    """Render pro-grade metallic kinetic title with dark halo backplate, bloom, glitch & glint."""
    if t_now < t_start or t_now > t_end:
        return
    dur = max(0.05, t_end - t_start)
    dt_in = t_now - t_start
    dt_out = t_end - t_now

    in_p = ease_out_quart(min(1.0, dt_in / min(0.28, dur * 0.45)))
    out_p = smoothstep(0.0, min(0.22, dur * 0.35), dt_out)
    alpha = in_p * out_p
    if alpha <= 0.01:
        return

    use_cjk = fonts.has_cjk
    main_text = main_jp if use_cjk else main_en_fallback
    font_main = fonts.get("cjk_bold" if use_cjk else "latin_bold", size_main if use_cjk else int(size_main * 0.78))
    font_sub = fonts.get("mono", size_sub)

    tracking = lerp(tracking_start, tracking_end, in_p) + (1.0 - out_p) * 14.0
    slide_y = (1.0 - in_p) * (36.0 if slit_reveal else 18.0)

    # Render crisp alpha mask of main title onto native 1280x720 L-buffer
    mask_img = Image.new("L", (WIDTH, HEIGHT), 0)
    mdraw = ImageDraw.Draw(mask_img)
    tw, th, glyphs = _measure_tracked(mdraw, main_text, font_main, tracking)
    cur_x = (WIDTH - tw) * 0.5
    base_y = y_center - th * 0.55 + slide_y

    for ch, gw, bx0, by0 in glyphs:
        mdraw.text((cur_x - bx0, base_y - by0), ch, font=font_main, fill=255)
        cur_x += gw + tracking

    mask_f = np.asarray(mask_img, dtype=np.float32) * (alpha / 255.0)

    # Optional razor-sharp horizontal clip plane for slit-reveal motion
    if slit_reveal and in_p < 0.99:
        clip_y = y_center + th * 0.56
        mask_f *= (ops.gy <= clip_y).astype(np.float32)

    # Optional chromatic horizontal glitch slice on kinetic impact slam
    glitch_amt = max(0.0, 1.0 - dt_in / 0.16) if glitch_on_enter else 0.0
    r_mask = mask_f
    g_mask = mask_f
    b_mask = mask_f
    if glitch_amt > 0.05:
        rng_g = np.random.default_rng(int(t_now * 1000) + 17)
        r_mask = mask_f.copy()
        g_mask = mask_f.copy()
        b_mask = mask_f.copy()
        y0 = max(0, int(y_center - th * 0.85))
        y1 = min(HEIGHT, int(y_center + th * 0.85))
        band_h = max(8, (y1 - y0) // 6)
        for by in range(y0, y1, band_h):
            by_end = min(y1, by + band_h)
            shift = int(rng_g.integers(-22, 23) * glitch_amt)
            if shift != 0:
                r_mask[by:by_end] = np.roll(r_mask[by:by_end], shift + int(7 * glitch_amt), axis=1)
                g_mask[by:by_end] = np.roll(g_mask[by:by_end], shift, axis=1)
                b_mask[by:by_end] = np.roll(b_mask[by:by_end], shift - int(7 * glitch_amt), axis=1)

    # Soft dark radial backplate halo behind text -> guarantees 100% contrast over blazing plasma!
    y_span = max(48.0, th * 0.95)
    x_span = max(180.0, tw * 0.68)
    back_dist = ((ops.gx - WIDTH * 0.5) / x_span) ** 2 + ((ops.gy - y_center) / y_span) ** 2
    back_dim = np.exp(-back_dist * 1.45) * (0.58 * alpha)
    hdr *= (1.0 - back_dim)[..., None]

    # Soft colored neon bloom behind the glyph mask (fast quarter-res blur)
    m_q4 = mask_f.reshape(HEIGHT // 4, 4, WIDTH // 4, 4).mean(axis=(1, 3))[..., None]
    m_blur = ops.gaussian_approx(m_q4, 5, 5, passes=2)
    glow_full = ops.upscale_q4(np.repeat(m_blur, 3, axis=2))
    acc_v = np.array(accent, dtype=np.float32)[None, None, :]
    hdr += glow_full * acc_v * 0.95

    # Pearlescent metallic vertical gradient + diagonal specular glint sweep across letters
    v_grad = np.clip((ops.gy - (y_center - th * 0.5)) / max(th, 1.0), 0.0, 1.0)
    metal_r = (1.32 - 0.28 * v_grad) + 0.14 * accent[0]
    metal_g = (1.32 - 0.24 * v_grad) + 0.14 * accent[1]
    metal_b = (1.36 - 0.18 * v_grad) + 0.14 * accent[2]

    sweep_u = (dt_in - 0.14) / max(0.45, dur * 0.55)
    glint = 0.0
    if -0.2 <= sweep_u <= 1.2:
        sweep_x = (WIDTH * 0.5 - tw * 0.65) + sweep_u * (tw * 1.35)
        diag_d = (ops.gx - sweep_x) + (ops.gy - y_center) * 0.48
        glint = np.exp(-((diag_d / 34.0) ** 2)) * 1.45

    hdr[..., 0] = hdr[..., 0] * (1.0 - r_mask * 0.88) + r_mask * (metal_r + glint)
    hdr[..., 1] = hdr[..., 1] * (1.0 - g_mask * 0.88) + g_mask * (metal_g + glint)
    hdr[..., 2] = hdr[..., 2] * (1.0 - b_mask * 0.88) + b_mask * (metal_b + glint)

    # Crisp tracked subtitle + hairline accent divider
    if sub_text:
        sub_img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(sub_img)
        sub_track = 5.5 + (1.0 - in_p) * 8.0
        stw, sth, sglyphs = _measure_tracked(sdraw, sub_text, font_sub, sub_track)
        sub_y = y_center + th * 0.64 + 18.0
        sx0 = (WIDTH - stw) * 0.5

        # Animated hairline bar above subtitle
        bar_w = max(stw * 0.58, 120.0) * in_p
        bar_y = sub_y - 12.0
        ac_u8 = (
            int(np.clip(accent[0] * 210, 0, 255)),
            int(np.clip(accent[1] * 210, 0, 255)),
            int(np.clip(accent[2] * 210, 0, 255)),
            int(alpha * 220),
        )
        sdraw.line([(WIDTH * 0.5 - bar_w, bar_y), (WIDTH * 0.5 + bar_w, bar_y)], fill=ac_u8, width=2)

        cx = sx0
        for ch, gw, bx0, by0 in sglyphs:
            sdraw.text((cx - bx0, sub_y - by0), ch, font=font_sub, fill=(238, 245, 255, int(alpha * 235)))
            cx += gw + sub_track

        composite_rgba_additive(hdr, sub_img, gain=1.08)


def render_cinematic_hud(
    hdr: np.ndarray,
    fonts: FontManager,
    frame_idx: int,
    t: float,
    act_label: str,
    spectrum_row: np.ndarray,
    beat_pulse: float,
    accent_rgb: Tuple[int, int, int],
    bar_height: int = 64,
    hud_alpha: float = 0.85,
) -> None:
    """Apply cinematic 2.35:1 letterbox framing + precision telemetry HUD + live FFT bars."""
    # Deep velvety letterbox bars
    if bar_height > 0:
        hdr[:bar_height, :, :] *= 0.08
        hdr[HEIGHT - bar_height :, :, :] *= 0.08

    if hud_alpha <= 0.02:
        return

    hud = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(hud)
    f_small = fonts.get("mono", 14)
    a_main = int(195 * hud_alpha)
    a_dim = int(110 * hud_alpha)
    ac = (*accent_rgb, int(215 * hud_alpha))

    # Razor-thin hairline frame borders on the letterbox edges
    draw.line([(0, bar_height), (WIDTH, bar_height)], fill=(*accent_rgb, int(75 * hud_alpha)), width=1)
    draw.line([(0, HEIGHT - bar_height), (WIDTH, HEIGHT - bar_height)], fill=(*accent_rgb, int(75 * hud_alpha)), width=1)

    # Corner L-brackets inside active viewport
    m = 26
    y_top = bar_height + 16
    y_bot = HEIGHT - bar_height - 16
    blen = 18
    for x0, y0, dx, dy in (
        (m, y_top, 1, 1),
        (WIDTH - m, y_top, -1, 1),
        (m, y_bot, 1, -1),
        (WIDTH - m, y_bot, -1, -1),
    ):
        draw.line([(x0, y0), (x0 + dx * blen, y0)], fill=ac, width=2)
        draw.line([(x0, y0), (x0, y0 + dy * blen)], fill=ac, width=2)

    # Top-left: Act identifier + live status indicator
    draw.text((34, max(8, bar_height // 2 - 9)), act_label, font=f_small, fill=(225, 238, 250, a_main))

    # Top-right: SMPTE timecode + live 150 BPM pulse dot
    sec_i = int(t)
    fr_i = frame_idx % FPS
    tc = f"00:00:{sec_i:02d}:{fr_i:02d}  //  150 BPM"
    bb = draw.textbbox((0, 0), tc, font=f_small)
    tc_w = bb[2] - bb[0]
    tx = WIDTH - 36 - tc_w
    ty = max(8, bar_height // 2 - 9)
    draw.text((tx, ty), tc, font=f_small, fill=(225, 238, 250, a_main))

    # Beat-synced LED dot
    dot_r = 3.5 + 2.5 * beat_pulse
    dot_x = tx - 16
    dot_y = ty + 7
    draw.ellipse(
        [dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r],
        fill=(*accent_rgb, int((110 + 145 * beat_pulse) * hud_alpha)),
    )

    # Bottom-left: Procedural engine telemetry tag
    draw.text(
        (34, HEIGHT - bar_height + max(8, bar_height // 2 - 9)),
        "PROCEDURAL ENGINE // NUMPY + PILLOW",
        font=f_small,
        fill=(185, 205, 225, a_dim),
    )

    # Bottom-right: Progress bar + percentage
    prog = frame_idx / max(1, TOTAL_FRAMES - 1)
    p_x0, p_x1 = WIDTH - 196, WIDTH - 36
    p_y = HEIGHT - bar_height + max(16, bar_height // 2)
    draw.line([(p_x0, p_y), (p_x1, p_y)], fill=(120, 140, 165, a_dim), width=2)
    draw.line([(p_x0, p_y), (p_x0 + (p_x1 - p_x0) * prog, p_y)], fill=ac, width=2)

    # Bottom-center: Live 32-band mirrored FFT Audio Spectrum Visualizer
    n_bars = len(spectrum_row)
    bar_w = 5
    gap = 4
    total_eq_w = n_bars * (bar_w + gap) - gap
    eq_x0 = (WIDTH - total_eq_w) * 0.5
    eq_base_y = HEIGHT - bar_height + max(24, int(bar_height * 0.68))
    max_bh = max(12.0, bar_height * 0.52)

    for i in range(n_bars):
        # Mirror bass in center, highs outward for iconic cinema symmetry
        idx = abs(i - n_bars // 2) * 2
        idx = min(n_bars - 1, idx)
        val = float(spectrum_row[idx])
        bh = max(2.0, val * max_bh)
        bx = eq_x0 + i * (bar_w + gap)
        draw.rectangle(
            [bx, eq_base_y - bh, bx + bar_w, eq_base_y],
            fill=(*accent_rgb, int((110 + 140 * val) * hud_alpha)),
        )

    composite_rgba_additive(hdr, hud, gain=1.0)


# =============================================================================
# 9. FRAME ORCHESTRATOR, ANIME IMPACT FRAMES & FFMPEG PIPE ENCODER
# =============================================================================

def render_frame(
    frame_idx: int,
    ops: FastImageOps,
    assets: SceneAssets,
    fonts: FontManager,
    audio: Dict[str, np.ndarray],
) -> np.ndarray:
    t = frame_idx / FPS
    bass = float(audio["bass"][frame_idx])
    rms = float(audio["rms"][frame_idx])
    spec = audio["spectrum"][frame_idx]

    # Sharp beat pulse synchronized exactly to 150 BPM (12 frames per beat)
    beat_phase = (t % BEAT_SEC) / BEAT_SEC
    beat_pulse = math.exp(-beat_phase * 5.8) * (0.45 + 0.55 * bass)

    # Dispatch to the active Act's dedicated 3D/shader rendering engine
    if t < 3.2:
        # ACT 1: 覚醒 // IGNITION
        hdr = render_act1_ignition(ops, assets, t, t, bass, beat_pulse)
        act_label = "ACT 01 // 覚醒 IGNITION" if fonts.has_cjk else "ACT 01 // IGNITION"
        accent_f = (0.28, 0.95, 1.40)
        accent_u8 = (55, 225, 255)
        flare_tint = (0.38, 0.92, 1.45)
        ca_px = 1.6 + 2.2 * beat_pulse
        bloom_str = 0.62 + 0.16 * beat_pulse
        bar_h = 68

        composite_kinetic_title(
            hdr, ops, fonts,
            "演算覚醒", "NEURAL IGNITION",
            "100% PROCEDURAL REAL-TIME RENDER PIPELINE",
            t, 0.35, 1.48, y_center=362, size_main=82, size_sub=18,
            accent=(0.25, 0.92, 1.45), glitch_on_enter=False, tracking_start=34.0, tracking_end=14.0,
        )
        composite_kinetic_title(
            hdr, ops, fonts,
            "限界突破", "LIMIT OVERDRIVE",
            "UNLEASHING FULL ALGORITHMIC POWER",
            t, 1.60, 3.05, y_center=360, size_main=118, size_sub=22,
            accent=(1.35, 0.95, 0.30), glitch_on_enter=True, tracking_start=40.0, tracking_end=10.0,
        )

    elif t < 6.4:
        # ACT 2: 電脳回廊 // HYPER-GRID
        t_loc = t - 3.2
        hdr = render_act2_hypergrid(ops, assets, t, t_loc, bass, beat_pulse)
        act_label = "ACT 02 // 電脳回廊 HYPER-GRID" if fonts.has_cjk else "ACT 02 // HYPER-GRID"
        accent_f = (1.45, 0.25, 0.85)
        accent_u8 = (255, 55, 155)
        flare_tint = (1.15, 0.35, 1.45)
        ca_px = 2.6 + 4.4 * beat_pulse
        bloom_str = 0.68 + 0.20 * beat_pulse
        bar_h = 58

        # Entry impact flash right at 3.2s drop
        if t_loc < 0.28:
            fl = (1.0 - t_loc / 0.28) ** 2.2
            hdr += fl * np.array([[[1.3, 1.7, 2.2]]], dtype=np.float32)

        composite_kinetic_title(
            hdr, ops, fonts,
            "光速領域", "HYPERSPACE",
            "RAYMARCHED CYBERNETIC MEGASTRUCTURE",
            t, 3.45, 4.78, y_center=356, size_main=114, size_sub=21,
            accent=(0.22, 0.98, 1.45), glitch_on_enter=True, tracking_start=36.0, tracking_end=8.0,
        )
        composite_kinetic_title(
            hdr, ops, fonts,
            "圧倒的描写", "PURE POWER",
            "REAL-TIME 3D VOLUMETRIC SHADING + MOTION",
            t, 4.95, 6.28, y_center=356, size_main=108, size_sub=21,
            accent=(1.45, 0.28, 0.85), glitch_on_enter=True, tracking_start=34.0, tracking_end=6.0,
        )

    elif t < 11.2:
        # ACT 3: 銀河創成 // COSMIC SINGULARITY
        t_loc = t - 6.4
        hdr = render_act3_singularity(ops, assets, t, t_loc, bass, beat_pulse)
        act_label = "ACT 03 // 銀河創成 SINGULARITY" if fonts.has_cjk else "ACT 03 // SINGULARITY"
        accent_f = (1.45, 0.95, 0.30)
        accent_u8 = (255, 190, 75)
        flare_tint = (1.45, 0.95, 0.42)
        ca_px = 1.4 + 2.4 * beat_pulse + 4.5 * smoothstep(4.2, 4.8, t_loc)
        bloom_str = 0.72 + 0.18 * bass
        bar_h = 70

        composite_kinetic_title(
            hdr, ops, fonts,
            "宇宙規模の演算", "COSMIC SCALE",
            "RELATIVISTIC GRAVITATIONAL LENSING",
            t, 6.95, 9.35, y_center=512, size_main=76, size_sub=19,
            accent=(1.45, 0.98, 0.35), glitch_on_enter=False, slit_reveal=False,
            tracking_start=26.0, tracking_end=12.0,
        )
        # Accelerating countdown hits synced to Bar 6 snare build
        composite_kinetic_title(
            hdr, ops, fonts, "零", "ZERO", "SINGULARITY LOCK",
            t, 9.60, 9.98, y_center=360, size_main=142, size_sub=18,
            accent=(1.45, 0.90, 0.28), glitch_on_enter=True, tracking_start=12.0, tracking_end=4.0,
        )
        composite_kinetic_title(
            hdr, ops, fonts, "壱", "IGNITE", "CRITICAL MASS",
            t, 10.00, 10.38, y_center=360, size_main=142, size_sub=18,
            accent=(1.55, 0.55, 0.22), glitch_on_enter=True, tracking_start=12.0, tracking_end=4.0,
        )
        composite_kinetic_title(
            hdr, ops, fonts, "極", "APEX", "OVERDRIVE ENGAGED",
            t, 10.40, 10.95, y_center=360, size_main=156, size_sub=20,
            accent=(1.55, 1.25, 0.65), glitch_on_enter=True, tracking_start=18.0, tracking_end=4.0,
        )

    elif t < 16.0:
        # ACT 4: 神域覚醒 // OVERDRIVE CLIMAX
        t_loc = t - 11.2
        hdr = render_act4_overdrive(ops, assets, t, t_loc, bass, beat_pulse)
        act_label = "ACT 04 // 神域覚醒 OVERDRIVE" if fonts.has_cjk else "ACT 04 // OVERDRIVE"
        accent_f = (0.45, 1.15, 1.45)
        accent_u8 = (85, 235, 255)
        flare_tint = (0.75, 1.05, 1.55)
        ca_px = 3.0 + 5.2 * beat_pulse
        bloom_str = 0.74 + 0.22 * beat_pulse
        bar_h = 52  # Opens wider for climactic IMAX impact!

        composite_kinetic_title(
            hdr, ops, fonts,
            "これが、今の実力。", "THIS IS MY POWER.",
            "SHADED 3D GEOMETRY + FLUID PLASMA + AUDIO SYNTHESIS",
            t, 11.35, 12.75, y_center=360, size_main=96, size_sub=20,
            accent=(1.45, 1.02, 0.32), glitch_on_enter=True, tracking_start=26.0, tracking_end=6.0,
        )
        # Rapid beat-locked 1-beat kinetic punch sequence (every 0.4s beat!)
        for idx_w, (w_jp, w_en, w_sub, w_col) in enumerate([
            ("演算", "COMPUTE", "VECTORIZED MATHEMATICS", (0.25, 1.05, 1.50)),
            ("造形", "SCULPT", "3D PARAMETRIC RASTER", (1.50, 0.30, 0.90)),
            ("光彩", "ILLUMINATE", "HDR ACES OPTICAL BLOOM", (1.50, 1.05, 0.28)),
            ("超越", "TRANSCEND", "ZERO EXTERNAL ASSETS", (0.45, 1.45, 1.15)),
        ]):
            wt0 = 12.80 + idx_w * 0.40
            composite_kinetic_title(
                hdr, ops, fonts, w_jp, w_en, w_sub,
                t, wt0, wt0 + 0.38, y_center=360, size_main=136, size_sub=20,
                accent=w_col, glitch_on_enter=True, tracking_start=32.0, tracking_end=6.0,
            )
        composite_kinetic_title(
            hdr, ops, fonts,
            "最強の証明", "ABSOLUTE PROOF",
            "PURE CODE  //  UNBOUNDED IMAGINATION",
            t, 14.45, 15.85, y_center=360, size_main=118, size_sub=22,
            accent=(1.45, 1.15, 0.45), glitch_on_enter=True, tracking_start=38.0, tracking_end=10.0,
        )

    else:
        # ACT 5: 余韻 // BEYOND THE LIMIT
        t_loc = t - 16.0
        hdr = render_act5_finale(ops, assets, t, t_loc, rms)
        act_label = "ACT 05 // 余韻 BEYOND THE LIMIT" if fonts.has_cjk else "ACT 05 // BEYOND THE LIMIT"
        accent_f = (1.40, 1.05, 0.45)
        accent_u8 = (255, 210, 115)
        flare_tint = (1.35, 1.05, 0.55)
        ca_px = 1.2
        bloom_str = 0.66
        bar_h = 72

        composite_kinetic_title(
            hdr, ops, fonts,
            "限界の先へ", "BEYOND THE LIMIT",
            "100% PROCEDURAL PYTHON  //  NUMPY + PILLOW + FFMPEG",
            t, 16.25, 18.95, y_center=476, size_main=92, size_sub=19,
            accent=(1.45, 1.12, 0.48), glitch_on_enter=False, slit_reveal=False,
            tracking_start=28.0, tracking_end=14.0,
        )

    # --- ANIME IMPACT FRAMES (黒白閃光 + 集中線) ON MAJOR ACT DROPS ---
    # Frame 192 (6.4s Act 2->3 cut) and Frames 336-337 (11.2s Supernova Climax drop!)
    if frame_idx in (192, 336, 337):
        luma = hdr[..., 0] * 0.299 + hdr[..., 1] * 0.587 + hdr[..., 2] * 0.114
        if frame_idx == 336:
            # High-contrast ink-black silhouette + blazing white radial speed lines
            bw = np.where(luma > 0.55, 2.2, 0.02).astype(np.float32)
            hdr = np.stack([bw, bw, bw], axis=-1)
            draw_speed_lines(hdr, seed=999, intensity=1.35, color=(1.0, 1.0, 1.0), count=140, inner_r=0.22)
        else:
            # Inverted monochrome flash with electric cyan/gold silhouette edge
            bw = np.where(luma > 0.45, 0.04, 2.4).astype(np.float32)
            hdr = np.stack([bw * 1.05, bw * 1.02, bw * 1.12], axis=-1)
            draw_speed_lines(hdr, seed=1001 + frame_idx, intensity=1.15, color=(0.05, 0.08, 0.15), count=120, inner_r=0.26)
        ca_px = 7.5
        bloom_str = 0.45

    # Cinematic letterbox + live FFT HUD (fades cleanly out with final blackout)
    end_fade = 1.0 - smoothstep(DURATION - 0.85, DURATION, t)
    hud_alpha = 0.86 * smoothstep(0.15, 0.65, t) * end_fade
    render_cinematic_hud(
        hdr, fonts, frame_idx, t, act_label, spec, beat_pulse, accent_u8,
        bar_height=bar_h, hud_alpha=hud_alpha,
    )

    # Smooth fade-to-black on finale outro
    if end_fade < 0.999:
        hdr *= end_fade

    # Final HDR Bloom + Anamorphic Flare + Chromatic Aberration + ACES Filmic Tone Mapping
    return ops.postprocess(
        hdr,
        frame_idx=frame_idx,
        bloom_strength=bloom_str,
        bloom_thresh=0.68,
        flare_strength=0.34,
        flare_tint=flare_tint,
        ca_pixels=ca_px,
        exposure=1.06,
        grain_strength=0.016,
    )


def main() -> None:
    t0 = time.perf_counter()
    print(f"[INIT] Rendering {WIDTH}x{HEIGHT} @ {FPS}fps ({TOTAL_FRAMES} frames / {DURATION:.2f}s @ {BPM:.0f} BPM)")
    print(f"[INIT] Output target: {OUTPUT_PATH}")

    fonts = FontManager()
    print(f"[FONT] CJK typography active: {fonts.has_cjk} ({fonts.cjk_bold_spec})")

    ops = FastImageOps()
    assets = SceneAssets()

    with tempfile.TemporaryDirectory(prefix="overdrive_render_") as tmp_dir:
        wav_path = Path(tmp_dir) / "soundtrack.wav"
        t_aud = time.perf_counter()
        audio = synthesize_soundtrack(wav_path)
        print(f"[AUDIO] Synthesized {DURATION:.2f}s stereo soundtrack + FFT envelope in {time.perf_counter() - t_aud:.2f}s")

        cmd = [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(wav_path),
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(OUTPUT_PATH),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stderr is not None

        t_ren = time.perf_counter()
        try:
            for f_idx in range(TOTAL_FRAMES):
                frame_u8 = render_frame(f_idx, ops, assets, fonts, audio)
                proc.stdin.write(frame_u8.tobytes())
                if (f_idx + 1) % 48 == 0 or f_idx == TOTAL_FRAMES - 1:
                    elapsed = time.perf_counter() - t_ren
                    fps_eff = (f_idx + 1) / max(elapsed, 1e-6)
                    print(
                        f"[RENDER] {f_idx + 1:3d}/{TOTAL_FRAMES} ({100.0 * (f_idx + 1) / TOTAL_FRAMES:5.1f}%) "
                        f"| {fps_eff:5.1f} fps | elapsed {elapsed:5.1f}s",
                        flush=True,
                    )
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

        stderr_bytes = proc.stderr.read()
        proc.stderr.close()
        ret = proc.wait()
        if ret != 0:
            err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg exited with code {ret}: {err_msg}")

    total_time = time.perf_counter() - t0
    size_mb = OUTPUT_PATH.stat().st_size / (1024.0 * 1024.0) if OUTPUT_PATH.exists() else 0.0
    print(f"[DONE] Finalized {OUTPUT_PATH} ({size_mb:.2f} MB) in {total_time:.1f}s")


if __name__ == "__main__":
    main()
