#!/usr/bin/env python3
"""Dopamine Reward Prediction Error (Schultz et al., 1997) — 32s Editorial Explainer.

Renders a 1280x720, 30 fps (960 frames) dark-slate neuroscience animation with
synchronized neural spike clicks and warm ambient synth audio directly into
output.mp4 next to this script by piping raw RGB24 bytes to ffmpeg stdin.
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Video & Audio Configuration
# ---------------------------------------------------------------------------
W, H = 1280, 720
FPS = 30
DURATION = 32.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 960
SR = 44100
N_SAMPLES = int(round(DURATION * SR))

FFMPEG_DEFAULT = "/opt/homebrew/bin/ffmpeg"
HELVETICA_PATH = "/System/Library/Fonts/HelveticaNeue.ttc"
MENLO_PATH = "/System/Library/Fonts/Menlo.ttc"

# Trial electrophysiology time axis (seconds relative to cue slot)
T_MIN = -0.8
T_MAX = 2.8
T_SPAN = T_MAX - T_MIN  # 3.6 s
T_CUE = 0.0
T_REWARD = 1.5
BASELINE_HZ = 5.0
Y_MAX_HZ = 26.5
N_TRIALS = 16

# ---------------------------------------------------------------------------
# Color Palette (Sleek Dark-Slate Editorial Data-Viz)
# ---------------------------------------------------------------------------
C_BG = (11, 16, 24)
C_BG_GLOW = (22, 34, 52)
C_CARD = (17, 24, 36)
C_CARD_HI = (28, 39, 57)
C_BORDER = (35, 49, 72)
C_RECESS = (12, 18, 28)
C_GRID = (29, 41, 60)
C_BASE_LINE = (92, 112, 140)

C_TEXT = (241, 245, 249)
C_SUB = (156, 171, 192)
C_MUTED = (100, 116, 139)

C_CYAN = (56, 189, 248)      # tonic baseline dopamine
C_TEAL = (45, 212, 191)      # positive surprise burst (delta > 0)
C_TEAL_HI = (209, 250, 244)  # burst hot core
C_BLUE = (96, 165, 250)      # cue stimulus (CS)
C_GOLD = (251, 191, 36)      # actual reward (R)
C_VIOLET = (167, 139, 250)   # expected reward E[R]
C_CORAL = (251, 113, 133)    # omitted reward dip (delta < 0)
C_SLATE = (148, 163, 184)    # zero error / neutral

# ---------------------------------------------------------------------------
# Timeline Chapters
# ---------------------------------------------------------------------------
INTRO_END = 4.0
SUMMARY_START = 28.0
XFADE = 0.44

CHAPTERS = [
    {
        "id": 0,
        "code": "01",
        "pill": "01  UNEXPECTED",
        "title": "1. Unexpected Reward",
        "short": "Unexpected Reward",
        "tagline": "No warning cue; surprise reward bursts",
        "subtitle": "No warning cue. An unpredicted reward triggers a sharp burst of midbrain dopamine.",
        "start": 4.0,
        "end": 12.0,
        "sweep_off": 0.7,
        "sweep_dur": 5.4,
        "has_cue": False,
        "has_reward": True,
        "accent": C_TEAL,
        "delta_summary": "+1.0",
        "delta_short": "+1",
        "exp_final": 0.0,
        "act_final": 1.0,
    },
    {
        "id": 1,
        "code": "02",
        "pill": "02  LEARNED CUE",
        "title": "2. Learned Cue",
        "short": "Learned Cue",
        "tagline": "Spike shifts to cue; predicted reward flat",
        "subtitle": "After repeated pairing, the dopamine burst shifts forward to the cue. Zero spike at reward.",
        "start": 12.0,
        "end": 20.5,
        "sweep_off": 1.5,
        "sweep_dur": 5.4,
        "has_cue": True,
        "has_reward": True,
        "accent": C_BLUE,
        "delta_summary": "0.0",
        "delta_short": "0",
        "exp_final": 1.0,
        "act_final": 1.0,
    },
    {
        "id": 2,
        "code": "03",
        "pill": "03  OMITTED",
        "title": "3. Omitted Reward",
        "short": "Omitted Reward",
        "tagline": "Expected reward absent; firing pauses",
        "subtitle": "The cue predicts reward — when it fails to arrive, dopamine plunges below baseline.",
        "start": 20.5,
        "end": 28.0,
        "sweep_off": 0.6,
        "sweep_dur": 5.4,
        "has_cue": True,
        "has_reward": False,
        "accent": C_CORAL,
        "delta_summary": "\u22121.0",
        "delta_short": "\u22121",
        "exp_final": 1.0,
        "act_final": 0.0,
    },
]

# Dashboard layout constants
MARGIN_X = 48
PLOT_X0 = 502
PLOT_X1 = 1202
PLOT_W = PLOT_X1 - PLOT_X0
RASTER_Y0, RASTER_Y1 = 216, 388
PSTH_Y0, PSTH_Y1 = 464, 614


# ---------------------------------------------------------------------------
# Math & Easing Helpers
# ---------------------------------------------------------------------------
def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else (hi if x > hi else x)


def smoothstep(e0, e1, x):
    if e1 <= e0:
        return 1.0 if x >= e1 else 0.0
    u = clamp((x - e0) / (e1 - e0))
    return u * u * (3.0 - 2.0 * u)


def ease_out_cubic(u):
    u = clamp(u)
    return 1.0 - (1.0 - u) ** 3


def ease_in_out_cubic(u):
    u = clamp(u)
    return 4.0 * u * u * u if u < 0.5 else 1.0 - ((-2.0 * u + 2.0) ** 3) * 0.5


def ease_out_back(u, s=1.05):
    u = clamp(u)
    t = u - 1.0
    return 1.0 + (s + 1.0) * (t ** 3) + s * (t ** 2)


def mix_col(c1, c2, t):
    t = clamp(t)
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def rgba(c, alpha):
    return (c[0], c[1], c[2], int(round(clamp(alpha) * 255)))


def t_to_x(t_val, x0=PLOT_X0, x1=PLOT_X1):
    return x0 + ((t_val - T_MIN) / T_SPAN) * (x1 - x0)


def hz_to_y(hz, y0=PSTH_Y0, y1=PSTH_Y1, y_max=Y_MAX_HZ):
    return y1 - (hz / y_max) * (y1 - y0)


def trial_to_video_time(ch, t_trial):
    return ch["start"] + ch["sweep_off"] + ((t_trial - T_MIN) / T_SPAN) * ch["sweep_dur"]


def local_to_trial_time(ch, t_local):
    u = clamp((t_local - ch["sweep_off"]) / ch["sweep_dur"])
    return T_MIN + u * T_SPAN


# ---------------------------------------------------------------------------
# Verified macOS Font Loader
# ---------------------------------------------------------------------------
class FontBook:
    def __init__(self):
        self._idx = {}
        self._cache = {}
        self._scan_ttc(HELVETICA_PATH, {
            "sans_reg": ("Regular", "Roman"),
            "sans_med": ("Medium", "DemiBold", "Regular"),
            "sans_bold": ("Bold",),
            "sans_light": ("Light", "Thin", "Regular"),
            "sans_italic": ("Italic", "Oblique", "Regular"),
        }, max_faces=18)
        self._scan_ttc(MENLO_PATH, {
            "mono_reg": ("Regular",),
            "mono_bold": ("Bold",),
        }, max_faces=8)

    def _scan_ttc(self, path, role_prefs, max_faces=16):
        if not os.path.exists(path):
            return
        styles = {}
        for i in range(max_faces):
            try:
                f = ImageFont.truetype(path, 16, index=i)
                _, style = f.getname()
                if style not in styles:
                    styles[style] = i
            except Exception:
                break
        for role, prefs in role_prefs.items():
            chosen = 0
            for p in prefs:
                if p in styles:
                    chosen = styles[p]
                    break
            self._idx[role] = (path, chosen)

    def get(self, role, size):
        key = (role, int(size))
        if key not in self._cache:
            entry = self._idx.get(role)
            if entry is not None:
                path, idx = entry
                try:
                    self._cache[key] = ImageFont.truetype(path, int(size), index=idx)
                except Exception:
                    self._cache[key] = ImageFont.truetype(path, int(size))
            else:
                fallback = MENLO_PATH if "mono" in role else HELVETICA_PATH
                if os.path.exists(fallback):
                    self._cache[key] = ImageFont.truetype(fallback, int(size))
                else:
                    self._cache[key] = ImageFont.load_default()
        return self._cache[key]


# ---------------------------------------------------------------------------
# Electrophysiology Firing-Rate & Spike Raster Model
# ---------------------------------------------------------------------------
def alpha_burst(t, t0, amp, latency=0.055, tau_rise=0.042, tau_decay=0.115):
    x = np.maximum(0.0, t - (t0 + latency))
    raw = (1.0 - np.exp(-x / tau_rise)) * np.exp(-x / tau_decay)
    x_pk = tau_rise * math.log(1.0 + tau_decay / tau_rise)
    pk = (1.0 - math.exp(-x_pk / tau_rise)) * math.exp(-x_pk / tau_decay)
    active = (t > (t0 + latency)).astype(np.float64)
    return amp * (raw / pk) * active


def pause_dip(t, t0, depth=4.85, onset=0.12, offset=0.56, k=0.030):
    s_down = 1.0 / (1.0 + np.exp(-np.clip((t - (t0 + onset)) / k, -40.0, 40.0)))
    s_up = 1.0 / (1.0 + np.exp(-np.clip((t - (t0 + offset)) / (k * 1.55), -40.0, 40.0)))
    return depth * np.clip(s_down - s_up, 0.0, 1.0)


def analytical_rate(ch_id, t):
    r = np.full_like(t, BASELINE_HZ, dtype=np.float64)
    if ch_id == 0:
        r += alpha_burst(t, T_REWARD, 20.2)
    elif ch_id == 1:
        r += alpha_burst(t, T_CUE, 18.8)
    elif ch_id == 2:
        r += alpha_burst(t, T_CUE, 18.8)
        r -= pause_dip(t, T_REWARD, depth=4.88)
    return np.clip(r, 0.12, 32.0)


def build_neural_data():
    """Deterministically generate spike rasters, PSTH histograms, and curves."""
    t_grid = np.linspace(T_MIN, T_MAX, 720, dtype=np.float64)
    dt = 0.002
    t_sim = np.arange(T_MIN, T_MAX, dt, dtype=np.float64)
    refrac = 0.014
    bin_edges = np.linspace(T_MIN, T_MAX, 46, dtype=np.float64)
    bin_w = bin_edges[1] - bin_edges[0]

    data = []
    for ch_id in range(3):
        rng = np.random.default_rng(1997 + ch_id * 137)
        base_r = analytical_rate(ch_id, t_sim)
        # Slightly sharpen burst probability so 16 raster trials form an iconic stripe
        sim_r = np.full_like(t_sim, 5.2, dtype=np.float64)
        if ch_id == 0:
            sim_r += alpha_burst(t_sim, T_REWARD, 44.0, tau_rise=0.036, tau_decay=0.095)
        elif ch_id == 1:
            sim_r += alpha_burst(t_sim, T_CUE, 40.0, tau_rise=0.036, tau_decay=0.095)
        elif ch_id == 2:
            sim_r += alpha_burst(t_sim, T_CUE, 40.0, tau_rise=0.036, tau_decay=0.095)
            sim_r -= pause_dip(t_sim, T_REWARD, depth=5.2, onset=0.09, offset=0.55, k=0.018)
            sim_r = np.where((t_sim >= T_REWARD + 0.07) & (t_sim <= T_REWARD + 0.54), 0.0, sim_r)
        sim_r = np.clip(sim_r, 0.0, 75.0)
        probs = sim_r * dt

        trials = []
        all_spikes = []
        for _ in range(N_TRIALS):
            draws = rng.random(len(t_sim)) < probs
            cand = t_sim[draws]
            kept = []
            last = -99.0
            for st in cand:
                if st - last >= refrac:
                    kept.append(float(st))
                    last = float(st)
            arr = np.array(kept, dtype=np.float64)
            trials.append(arr)
            all_spikes.append(arr)

        merged = np.concatenate(all_spikes) if all_spikes else np.array([])
        counts, _ = np.histogram(merged, bins=bin_edges)
        # Scale histogram visually into the same 0..26.5 Hz envelope as analytical curve
        hist_hz = counts.astype(np.float64) / (N_TRIALS * bin_w)
        # Compress excess sim burst height back to physiological ~25 Hz range
        hist_hz = np.where(
            hist_hz > BASELINE_HZ,
            BASELINE_HZ + (hist_hz - BASELINE_HZ) * 0.58,
            hist_hz,
        )

        # Kernel-smoothed empirical jitter blended lightly into analytical curve
        true_curve = analytical_rate(ch_id, t_grid)
        diff = t_grid[:, None] - merged[None, :]
        sigma = 0.052
        emp = np.exp(-0.5 * (diff / sigma) ** 2).sum(axis=1) / (
            N_TRIALS * sigma * math.sqrt(2.0 * math.pi)
        )
        emp = np.where(emp > BASELINE_HZ, BASELINE_HZ + (emp - BASELINE_HZ) * 0.55, emp)
        curve = 0.84 * true_curve + 0.16 * emp
        if ch_id == 2:
            dip_zone = pause_dip(t_grid, T_REWARD, depth=1.0, onset=0.12, offset=0.56, k=0.030)
            curve = curve * (1.0 - 0.85 * dip_zone) + true_curve * (0.85 * dip_zone)
        curve = np.clip(curve, 0.12, Y_MAX_HZ - 0.8)

        data.append({
            "t_grid": t_grid.astype(np.float32),
            "curve": curve.astype(np.float32),
            "true_curve": true_curve.astype(np.float32),
            "trials": trials,
            "bin_edges": bin_edges.astype(np.float32),
            "hist_hz": np.clip(hist_hz, 0.0, Y_MAX_HZ - 1.0).astype(np.float32),
            "base_sim": base_r,
        })
    return data


# ---------------------------------------------------------------------------
# Audio Synthesis (Neural Action Potential Clicks + Editorial Synth Bed)
# ---------------------------------------------------------------------------
def synthesize_audio(neural_data, wav_path):
    stereo = np.zeros((N_SAMPLES, 2), dtype=np.float64)
    t_all = np.arange(N_SAMPLES, dtype=np.float64) / SR

    def add_mono(t0, sig, pan=0.0, gain=1.0):
        i0 = int(round(t0 * SR))
        n = len(sig)
        s0 = max(0, -i0)
        d0 = max(0, i0)
        cnt = min(n - s0, N_SAMPLES - d0)
        if cnt <= 0:
            return
        ang = (clamp(pan, -1.0, 1.0) + 1.0) * 0.25 * math.pi
        seg = sig[s0:s0 + cnt] * gain
        stereo[d0:d0 + cnt, 0] += seg * math.cos(ang)
        stereo[d0:d0 + cnt, 1] += seg * math.sin(ang)

    # 1. Warm D-Dorian/open-fifth ambient slate pad with subtle stereo detune
    freqs = [(73.42, 0.42, 0.18), (110.00, 0.30, -0.22), (164.81, 0.18, 0.30), (220.00, 0.10, -0.34)]
    pad_l = np.zeros(N_SAMPLES, dtype=np.float64)
    pad_r = np.zeros(N_SAMPLES, dtype=np.float64)
    breathe = 0.84 + 0.16 * np.sin(2.0 * math.pi * 0.14 * t_all)
    for f, w, det in freqs:
        pad_l += w * np.sin(2.0 * math.pi * (f - det) * t_all)
        pad_r += w * np.sin(2.0 * math.pi * (f + det) * t_all)
    # Gentle soft-lowpass warmth via slight 2nd harmonic tint on intro/outro
    env_pad = np.clip(t_all / 1.4, 0.0, 1.0) * np.clip((DURATION - t_all) / 1.3, 0.0, 1.0)
    # Duck ambient pad gently during Ch.3 omission pause so the drop feels stark
    t_omit_vid = trial_to_video_time(CHAPTERS[2], T_REWARD)
    duck = 1.0 - 0.58 * np.exp(-0.5 * ((t_all - (t_omit_vid + 0.48)) / 0.36) ** 2)
    stereo[:, 0] += pad_l * breathe * env_pad * duck * 0.068
    stereo[:, 1] += pad_r * breathe * env_pad * duck * 0.068

    # 2. Helper envelopes for percussive/tonal editorial cues
    def make_spike_click(is_burst=False, pitch_jit=1.0):
        dur = 0.0085 if is_burst else 0.0075
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        f_hi = (1780.0 if is_burst else 1180.0) * pitch_jit
        f_lo = (760.0 if is_burst else 520.0) * pitch_jit
        env = np.exp(-tt / (0.0018 if is_burst else 0.0015)) * np.minimum(1.0, tt / 0.00025)
        sig = (0.68 * np.sin(2.0 * math.pi * f_hi * tt) + 0.32 * np.sin(2.0 * math.pi * f_lo * tt)) * env
        return sig

    def add_bell(t0, freq, dur=0.55, gain=0.14, pan=0.0):
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        atk = np.minimum(1.0, tt / 0.006)
        env = atk * np.exp(-tt / (dur * 0.32))
        sig = (
            0.72 * np.sin(2.0 * math.pi * freq * tt)
            + 0.20 * np.sin(2.0 * math.pi * freq * 2.0 * tt) * np.exp(-tt / (dur * 0.16))
            + 0.08 * np.sin(2.0 * math.pi * freq * 3.0 * tt) * np.exp(-tt / (dur * 0.09))
        ) * env
        add_mono(t0, sig, pan=pan, gain=gain)

    def add_transition_pulse(t0, gain=0.11):
        dur = 0.38
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        freq = 160.0 * np.exp(-tt * 3.2) + 68.0
        phase = 2.0 * math.pi * np.cumsum(freq) / SR
        env = np.sin(math.pi * np.clip(tt / dur, 0.0, 1.0)) ** 1.6
        add_mono(t0, np.sin(phase) * env, pan=0.0, gain=gain)

    def add_burst_chord(t0, gain=0.11):
        add_bell(t0, 440.0, dur=0.68, gain=gain, pan=-0.22)
        add_bell(t0 + 0.028, 659.25, dur=0.64, gain=gain * 0.82, pan=0.22)
        add_bell(t0 + 0.056, 880.0, dur=0.56, gain=gain * 0.56, pan=0.0)

    def add_droplet(t0, bright=True, gain=0.13):
        dur = 0.14
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        f0 = 520.0 if bright else 330.0
        f1 = 980.0 if bright else 440.0
        freq = f0 + (f1 - f0) * (1.0 - np.exp(-tt / 0.032))
        phase = 2.0 * math.pi * np.cumsum(freq) / SR
        env = np.minimum(1.0, tt / 0.004) * np.exp(-tt / 0.038)
        add_mono(t0, np.sin(phase) * env, pan=0.12, gain=gain)

    def add_omission_dip_synth(t0):
        dur = 0.85
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        freq = 196.0 * (0.56 ** np.clip(tt / 0.62, 0.0, 1.0))
        phase = 2.0 * math.pi * np.cumsum(freq) / SR
        env = np.minimum(1.0, tt / 0.04) * np.exp(-tt / 0.34)
        sig = (0.78 * np.sin(phase) + 0.22 * np.sin(phase * 1.5) * np.exp(-tt / 0.18)) * env
        add_mono(t0, sig, pan=0.0, gain=0.21)

    def add_shift_glide(t0, dur=1.15):
        n = int(SR * dur)
        tt = np.arange(n, dtype=np.float64) / SR
        u = tt / dur
        freq = 330.0 + 330.0 * (u * u * (3.0 - 2.0 * u))
        phase = 2.0 * math.pi * np.cumsum(freq) / SR
        env = np.sin(math.pi * u) ** 1.4
        sig = (0.7 * np.sin(phase) + 0.3 * np.sin(phase * 2.0)) * env
        pan_env = 0.45 - 0.90 * u
        i0 = int(round(t0 * SR))
        cnt = min(n, N_SAMPLES - i0)
        if cnt > 0:
            ang = (pan_env[:cnt] + 1.0) * 0.25 * math.pi
            stereo[i0:i0 + cnt, 0] += sig[:cnt] * np.cos(ang) * 0.075
            stereo[i0:i0 + cnt, 1] += sig[:cnt] * np.sin(ang) * 0.075

    # Intro shimmer chord
    add_bell(0.35, 293.66, dur=1.6, gain=0.075, pan=-0.25)
    add_bell(0.55, 440.00, dur=1.5, gain=0.068, pan=0.25)
    add_bell(1.55, 587.33, dur=1.2, gain=0.060, pan=0.0)

    # Chapter transition pulses
    for ts in (4.0, 12.0, 20.5, 28.0):
        add_transition_pulse(ts, gain=0.10)

    # Conditioning shift shimmer in Ch.2 pre-sweep
    add_shift_glide(12.22, dur=1.12)

    # Synchronized electrophysiology clicks from 3 representative raster trials
    rng_a = np.random.default_rng(77)
    for ch in CHAPTERS:
        cid = ch["id"]
        nd = neural_data[cid]
        for ti, pan in ((1, -0.35), (7, 0.0), (13, 0.35)):
            spikes = nd["trials"][ti]
            for st in spikes:
                tv = trial_to_video_time(ch, st)
                is_burst = (
                    (cid == 0 and T_REWARD + 0.04 <= st <= T_REWARD + 0.34)
                    or (cid in (1, 2) and T_CUE + 0.04 <= st <= T_CUE + 0.34)
                )
                jit = float(rng_a.uniform(0.90, 1.12))
                clk = make_spike_click(is_burst=is_burst, pitch_jit=jit)
                add_mono(tv, clk, pan=pan, gain=0.145 if is_burst else 0.068)

        # Event audio hits
        if ch["has_cue"]:
            tc = trial_to_video_time(ch, T_CUE)
            add_bell(tc, 659.25, dur=0.26, gain=0.125, pan=-0.18)
            add_burst_chord(tc + 0.08, gain=0.092)
        if ch["has_reward"]:
            tr = trial_to_video_time(ch, T_REWARD)
            if cid == 0:
                add_droplet(tr, bright=True, gain=0.15)
                add_burst_chord(tr + 0.07, gain=0.115)
            else:
                # Soft understated reward arrival — no dopamine fanfare!
                add_droplet(tr, bright=False, gain=0.085)
        else:
            tr = trial_to_video_time(ch, T_REWARD)
            add_omission_dip_synth(tr + 0.06)

    # Summary resolution chord (warm Dsus2 / Dmaj9)
    add_bell(28.05, 293.66, dur=2.8, gain=0.085, pan=-0.30)
    add_bell(28.20, 440.00, dur=2.6, gain=0.078, pan=0.28)
    add_bell(28.35, 587.33, dur=2.5, gain=0.062, pan=-0.10)
    add_bell(28.50, 739.99, dur=2.4, gain=0.048, pan=0.16)

    # Soft master limiter & fade-out tail
    tail = np.clip((DURATION - t_all) / 0.35, 0.0, 1.0)
    stereo *= tail[:, None]
    stereo = np.tanh(stereo * 1.18) * 0.88
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Fast Vectorized NumPy Canvas & Anti-Aliased Curve Primitives
# ---------------------------------------------------------------------------
def make_background():
    """Pre-render sleek dark-slate radial gradient, dot grid, and fine grain."""
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]

    bg = np.empty((H, W, 3), dtype=np.float32)
    bg[:, :, :] = np.array(C_BG, dtype=np.float32)[None, None, :]

    # Primary soft top-center slate glow
    d1 = ((xx - 0.50) * 1.15) ** 2 + ((yy - 0.08) * 1.55) ** 2
    g1 = np.exp(-d1 * 3.1)
    delta1 = (np.array(C_BG_GLOW, dtype=np.float32) - np.array(C_BG, dtype=np.float32))[None, None, :]
    bg += delta1 * g1[:, :, None]

    # Subtle cool teal ambiance behind right neural plots
    d2 = ((xx - 0.72) * 1.35) ** 2 + ((yy - 0.58) * 1.45) ** 2
    g2 = np.exp(-d2 * 4.5) * 0.032
    bg += np.array(C_CYAN, dtype=np.float32)[None, None, :] * g2[:, :, None]

    # Soft corner vignette
    dv = ((xx - 0.5) * 1.8) ** 2 + ((yy - 0.5) * 1.8) ** 2
    vig = 1.0 - 0.24 * np.clip(dv - 0.38, 0.0, 1.0)
    bg *= vig[:, :, None]

    # Subtle editorial dot-matrix texture
    bg[16::32, 16::32, :] += np.array([10.0, 15.0, 23.0], dtype=np.float32)

    # Anti-banding micro film grain
    rng = np.random.default_rng(2026)
    grain = rng.normal(0.0, 1.05, size=(H, W, 1)).astype(np.float32)
    bg = np.clip(bg + grain, 0.0, 255.0)
    return bg


def add_glow_buf(buf, cx, cy, radius, color, strength=0.5):
    """Bounded additive Gaussian radial glow on float32 (H, W, 3) buffer."""
    if strength <= 0.002 or radius <= 1.0:
        return
    r = int(math.ceil(radius))
    x0 = max(0, int(math.floor(cx)) - r)
    x1 = min(W, int(math.ceil(cx)) + r + 1)
    y0 = max(0, int(math.floor(cy)) - r)
    y1 = min(H, int(math.ceil(cy)) + r + 1)
    if x1 <= x0 or y1 <= y0:
        return
    xs = (np.arange(x0, x1, dtype=np.float32) - float(cx))[None, :]
    ys = (np.arange(y0, y1, dtype=np.float32) - float(cy))[:, None]
    sigma = float(radius) * 0.36
    g = np.exp(-0.5 * (xs * xs + ys * ys) / (sigma * sigma)) * float(strength)
    col = np.array(color, dtype=np.float32)[None, None, :]
    buf[y0:y1, x0:x1] += col * g[:, :, None]


def add_scan_trail_buf(buf, scan_x, plot_x0, plot_x1, y0, y1, color, width=38, strength=0.14):
    sx = int(round(scan_x))
    tx0 = max(plot_x0, sx - width)
    tx1 = min(plot_x1, sx)
    if tx1 <= tx0 or y1 <= y0:
        return
    xs = np.arange(tx0, tx1, dtype=np.float32)
    ramp = np.clip(1.0 - (float(scan_x) - xs) / float(width), 0.0, 1.0) ** 2.2
    mask = np.broadcast_to((ramp * float(strength))[None, :], (y1 - y0, tx1 - tx0))
    col = np.array(color, dtype=np.float32)[None, None, :]
    buf[y0:y1, tx0:tx1] += col * mask[:, :, None]


def draw_psth_buf(
    buf,
    x0,
    y0,
    x1,
    y1,
    t_grid,
    rates,
    y_max,
    baseline_hz,
    t_scan,
    ghost_rates=None,
    ghost_alpha=0.0,
    line_hw=1.55,
    glow_sig=5.2,
    ghost_preview=0.11,
):
    """Vectorized slope-corrected anti-aliased firing-rate curve with polarity fills."""
    pw = x1 - x0
    ph = y1 - y0
    if pw <= 2 or ph <= 2:
        return
    t_cols = np.linspace(T_MIN, T_MAX, pw, dtype=np.float32)
    r_cols = np.interp(t_cols, t_grid, rates).astype(np.float32)
    yc = (float(y1) - (r_cols / float(y_max)) * float(ph)).astype(np.float32)
    y_base = float(y1) - (float(baseline_hz) / float(y_max)) * float(ph)
    py = np.arange(y0, y1, dtype=np.float32)[:, None]
    yc_r = yc[None, :]

    reg = buf[y0:y1, x0:x1].copy()

    # Optional faint dotted ghost trace (e.g., pre-learning burst in Chapter 2)
    if ghost_rates is not None and ghost_alpha > 0.01:
        gr = np.interp(t_cols, t_grid, ghost_rates).astype(np.float32)
        gy = (float(y1) - (gr / float(y_max)) * float(ph)).astype(np.float32)
        gs = np.gradient(gy)
        gd = np.abs(py - gy[None, :]) / np.sqrt(1.0 + gs * gs)[None, :]
        dash = ((np.arange(pw) // 5) % 2 == 0).astype(np.float32)
        gm = np.clip(1.25 - gd + 0.5, 0.0, 1.0) * dash[None, :] * float(ghost_alpha)
        gcol = np.array(C_TEAL, dtype=np.float32)[None, None, :]
        reg = reg * (1.0 - gm[:, :, None]) + gcol * gm[:, :, None]

    vis = np.clip((float(t_scan) - t_cols) / 0.045 + 1.0, 0.0, 1.0)
    vis_line = float(ghost_preview) + (1.0 - float(ghost_preview)) * vis

    c_base = np.array(C_CYAN, dtype=np.float32)[None, :]
    c_burst = np.array(C_TEAL, dtype=np.float32)[None, :]
    c_dip = np.array(C_CORAL, dtype=np.float32)[None, :]
    c_hi = np.array(C_TEAL_HI, dtype=np.float32)[None, :]

    # Positive above-baseline gradient fill
    above = (yc_r < y_base).astype(np.float32)
    m_pos = np.clip(py - yc_r + 0.5, 0.0, 1.0) * np.clip(y_base - py + 0.5, 0.0, 1.0) * above
    span_p = np.maximum(1.0, y_base - yc_r)
    grad_p = np.clip(1.0 - (py - yc_r) / span_p, 0.0, 1.0) ** 1.35
    a_pos = m_pos * (0.05 + 0.34 * grad_p) * vis[None, :]
    reg = reg * (1.0 - a_pos[:, :, None]) + c_burst[None, :, :] * a_pos[:, :, None]

    # Negative below-baseline omission dip gradient fill
    below = (yc_r > y_base + 0.4).astype(np.float32)
    m_neg = np.clip(py - y_base + 0.5, 0.0, 1.0) * np.clip(yc_r - py + 0.5, 0.0, 1.0) * below
    span_n = np.maximum(1.0, yc_r - y_base)
    grad_n = np.clip((py - y_base) / span_n, 0.0, 1.0) ** 0.65
    a_neg = m_neg * (0.28 + 0.50 * grad_n) * vis[None, :]
    reg = reg * (1.0 - a_neg[:, :, None]) + c_dip[None, :, :] * a_neg[:, :, None]

    # Per-column dynamic polarity color
    bw = np.clip((r_cols - (baseline_hz + 1.0)) / 7.5, 0.0, 1.0)[:, None]
    dw = np.clip(((baseline_hz - 0.45) - r_cols) / 2.6, 0.0, 1.0)[:, None]
    pw_hi = np.clip((r_cols - (baseline_hz + 10.5)) / 10.0, 0.0, 1.0)[:, None]
    col = c_base * (1.0 - bw) + c_burst * bw
    col = col * (1.0 - dw) + c_dip * dw
    col_core = col * (1.0 - 0.55 * pw_hi) + c_hi * (0.55 * pw_hi)

    slope = np.gradient(yc)
    d_perp = np.abs(py - yc_r) / np.sqrt(1.0 + slope * slope)[None, :]
    stroke = np.clip(float(line_hw) - d_perp + 0.5, 0.0, 1.0) * vis_line[None, :]
    g_boost = 0.28 + 0.72 * np.maximum(bw[:, 0], dw[:, 0])
    glow = np.exp(-0.5 * (d_perp / float(glow_sig)) ** 2) * 0.45 * g_boost[None, :] * vis[None, :]

    reg += col[None, :, :] * glow[:, :, None]
    reg = reg * (1.0 - stroke[:, :, None]) + col_core[None, :, :] * stroke[:, :, None]
    buf[y0:y1, x0:x1] = np.clip(reg, 0.0, 255.0)


# ---------------------------------------------------------------------------
# Crisp Pillow Vector Drawing Helpers (Zero Unicode Arrow Tofu)
# ---------------------------------------------------------------------------
def safe_rrect(draw, box, radius, fill=None, outline=None, width=1):
    x0, y0, x1, y1 = box
    if x1 <= x0 + 0.4 or y1 <= y0 + 0.4:
        return
    r = max(0.0, min(float(radius), (x1 - x0) * 0.5, (y1 - y0) * 0.5))
    draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=width)


def text_box(draw, text, font):
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    return r - l, b - t, l, t, r, b


def draw_text_center(draw, cx, cy, text, font, fill):
    _, _, l, t, r, b = text_box(draw, text, font)
    draw.text((cx - 0.5 * (l + r), cy - 0.5 * (t + b)), text, font=font, fill=fill)


def draw_text_right(draw, rx, y, text, font, fill):
    _, _, l, t, r, _ = text_box(draw, text, font)
    draw.text((rx - (r - l), y), text, font=font, fill=fill)


def draw_dashed_vline(draw, x, y0, y1, fill, dash=6, gap=5, width=1):
    y = float(y0)
    while y < y1:
        ye = min(y + dash, float(y1))
        draw.line([(x, y), (x, ye)], fill=fill, width=width)
        y += dash + gap


def draw_dashed_hline(draw, x0, x1, y, fill, dash=6, gap=5, width=1):
    x = float(x0)
    while x < x1:
        xe = min(x + dash, float(x1))
        draw.line([(x, y), (xe, y)], fill=fill, width=width)
        x += dash + gap


def draw_dir_glyph(draw, cx, cy, kind, size, fill):
    """Draw tiny crisp triangle/dash indicator ('up', 'down', 'right', 'flat')."""
    s = float(size)
    if kind == "up":
        pts = [(cx, cy - s), (cx - s * 0.85, cy + s * 0.7), (cx + s * 0.85, cy + s * 0.7)]
        draw.polygon(pts, fill=fill)
    elif kind == "down":
        pts = [(cx, cy + s), (cx - s * 0.85, cy - s * 0.7), (cx + s * 0.85, cy - s * 0.7)]
        draw.polygon(pts, fill=fill)
    elif kind == "right":
        pts = [(cx + s, cy), (cx - s * 0.7, cy - s * 0.78), (cx - s * 0.7, cy + s * 0.78)]
        draw.polygon(pts, fill=fill)
    else:
        draw.rounded_rectangle([cx - s, cy - 1.6, cx + s, cy + 1.6], radius=1.5, fill=fill)


def draw_bezier_arrow(draw, p0, p1, p2, progress, fill, width=3, dashed=False, head=9.0):
    progress = clamp(progress)
    if progress <= 0.02:
        return
    steps = 48
    pts = []
    for i in range(steps + 1):
        u = (i / float(steps)) * progress
        mu = 1.0 - u
        x = mu * mu * p0[0] + 2.0 * mu * u * p1[0] + u * u * p2[0]
        y = mu * mu * p0[1] + 2.0 * mu * u * p1[1] + u * u * p2[1]
        pts.append((x, y))
    if dashed:
        for i in range(0, len(pts) - 2, 3):
            draw.line([pts[i], pts[min(i + 1, len(pts) - 1)]], fill=fill, width=width)
    else:
        draw.line(pts, fill=fill, width=width)
    if len(pts) >= 2 and progress > 0.12:
        ex, ey = pts[-1]
        px, py = pts[-3] if len(pts) >= 3 else pts[-2]
        ang = math.atan2(ey - py, ex - px)
        a1 = ang + math.pi * 0.80
        a2 = ang - math.pi * 0.80
        tri = [
            (ex + math.cos(ang) * 2.0, ey + math.sin(ang) * 2.0),
            (ex + math.cos(a1) * head, ey + math.sin(a1) * head),
            (ex + math.cos(a2) * head, ey + math.sin(a2) * head),
        ]
        draw.polygon(tri, fill=fill)


def draw_droplet(draw, cx, cy, r, fill, outline=None, width=2):
    pts = []
    n = 28
    for i in range(n):
        th = (2.0 * math.pi * i) / n
        # Smooth parametric teardrop pointing up
        x = math.sin(th) * (1.0 - 0.35 * math.cos(th)) * r * 0.76
        y = (math.cos(th) * 0.85 + 0.16) * r
        if math.cos(th) < -0.55:
            pull = (-0.55 - math.cos(th)) / 0.45
            y -= pull * r * 0.36
            x *= 1.0 - 0.65 * pull
        pts.append((cx + x, cy + y))
    draw.polygon(pts, fill=fill, outline=outline)
    if outline is not None and width > 1:
        draw.line(pts + [pts[0]], fill=outline, width=width)


def draw_speaker_icon(draw, cx, cy, scale, fill, wave_active=0.0):
    s = float(scale)
    # Compact speaker cone
    body = [
        (cx - s * 0.68, cy - s * 0.28),
        (cx - s * 0.32, cy - s * 0.28),
        (cx + s * 0.08, cy - s * 0.62),
        (cx + s * 0.08, cy + s * 0.62),
        (cx - s * 0.32, cy + s * 0.28),
        (cx - s * 0.68, cy + s * 0.28),
    ]
    draw.polygon(body, fill=fill)
    for k, rad in enumerate((0.44, 0.78)):
        al = 0.45 + 0.55 * wave_active if k == 0 else 0.18 + 0.82 * wave_active
        rr = s * rad
        box = [cx + s * 0.06 - rr, cy - rr, cx + s * 0.06 + rr, cy + rr]
        draw.arc(box, start=-44, end=44, fill=rgba(fill[:3], al), width=2)


def draw_neuron_icon(draw, cx, cy, r, col, activity):
    # 5 radiating dendrites + soma nucleus
    angles = (-2.45, -1.65, -0.78, 0.72, 2.35)
    for ang in angles:
        x1 = cx + math.cos(ang) * (r * 0.45)
        y1 = cy + math.sin(ang) * (r * 0.45)
        x2 = cx + math.cos(ang) * (r * 0.98)
        y2 = cy + math.sin(ang) * (r * 0.98)
        draw.line([(x1, y1), (x2, y2)], fill=rgba(col, 0.55 + 0.35 * activity), width=2)
        for b in (-0.36, 0.36):
            xb = x2 + math.cos(ang + b) * (r * 0.28)
            yb = y2 + math.sin(ang + b) * (r * 0.28)
            draw.line([(x2, y2), (xb, yb)], fill=rgba(col, 0.35 + 0.35 * activity), width=1)
    sr = r * (0.44 + 0.06 * activity)
    draw.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], fill=rgba(col, 0.24 + 0.45 * activity), outline=col, width=2)
    nr = sr * 0.46
    draw.ellipse([cx - nr, cy - nr, cx + nr, cy + nr], fill=mix_col(col, (255, 255, 255), 0.35 * activity))


def draw_card(draw, box, radius=12, fill=C_CARD, border=C_BORDER):
    x0, y0, x1, y1 = box
    safe_rrect(draw, box, radius=radius, fill=fill, outline=border, width=1)
    # Crisp 1px top specular bevel
    draw.line([(x0 + radius, y0 + 1), (x1 - radius, y0 + 1)], fill=C_CARD_HI, width=1)


def draw_footer(draw, fb, t_vid, label_left="δ = R_actual − R_expected  ·  Schultz, Dayan & Montague (1997)"):
    y_bar = 690
    x0, x1 = MARGIN_X, W - MARGIN_X
    bw = x1 - x0
    safe_rrect(draw, (x0, y_bar, x1, y_bar + 4), 2, fill=(24, 34, 50))
    frac = clamp(t_vid / DURATION)
    fx = x0 + bw * frac
    safe_rrect(draw, (x0, y_bar, fx, y_bar + 4), 2, fill=C_TEAL)
    # Chapter divider notches
    for ts in (4.0, 12.0, 20.5, 28.0):
        nx = x0 + bw * (ts / DURATION)
        draw.line([(nx, y_bar - 2), (nx, y_bar + 6)], fill=C_BG, width=2)
    # Metadata above bar
    f_meta = fb.get("mono_reg", 10)
    draw.text((x0, 672), label_left, font=f_meta, fill=C_MUTED)
    tc = f"{int(t_vid):02d}s / {int(DURATION):02d}s"
    draw_text_right(draw, x1, 672, tc, f_meta, C_MUTED)


# ---------------------------------------------------------------------------
# Scene 0: Intro Title Card (0.0 – 4.0 s)
# ---------------------------------------------------------------------------
def render_intro(bg_base, fb, neural_data, t_vid):
    buf = bg_base.copy()

    # Soft decorative glowing waveform drifting in lower background
    nd0 = neural_data[0]
    wave_scan = T_MIN + clamp((t_vid - 0.15) / 2.6) * T_SPAN
    add_glow_buf(buf, W * 0.62, 260, 210, C_TEAL, 0.085 * smoothstep(0.3, 1.5, t_vid))
    add_glow_buf(buf, W * 0.36, 260, 190, C_BLUE, 0.065 * smoothstep(0.2, 1.4, t_vid))
    draw_psth_buf(
        buf, 88, 520, W - 88, 646,
        nd0["t_grid"], nd0["true_curve"],
        y_max=28.0, baseline_hz=5.0, t_scan=wave_scan,
        line_hw=1.3, glow_sig=7.0, ghost_preview=0.0,
    )
    # Dim background waveform slightly so title hierarchy dominates
    buf[515:655, 80:W - 80] = (
        buf[515:655, 80:W - 80] * 0.42 + bg_base[515:655, 80:W - 80] * 0.58
    )

    img = Image.fromarray(np.clip(buf, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Faint decorative baseline under title waveform
    draw_dashed_hline(draw, 88, W - 88, 623, rgba(C_BASE_LINE, 0.22), dash=6, gap=7)

    # Eyebrow badge
    a_eye = ease_out_cubic((t_vid - 0.12) / 0.55)
    if a_eye > 0.01:
        y_off = (1.0 - a_eye) * 12.0
        ew = 414
        ex0, ex1 = W * 0.5 - ew * 0.5, W * 0.5 + ew * 0.5
        ey0, ey1 = 152 + y_off, 182 + y_off
        safe_rrect(draw, (ex0, ey0, ex1, ey1), 15, fill=rgba((20, 34, 52), a_eye), outline=rgba(C_CYAN, 0.42 * a_eye))
        draw_text_center(
            draw, W * 0.5, (ey0 + ey1) * 0.5,
            "NEUROSCIENCE EXPLAINER  \u00b7  SCHULTZ ET AL., 1997",
            fb.get("mono_bold", 11), mix_col(C_BG, C_CYAN, a_eye),
        )

    # Main editorial headline: "Dopamine & Surprise"
    a_title = ease_out_cubic((t_vid - 0.36) / 0.72)
    if a_title > 0.01:
        y_off = (1.0 - a_title) * 20.0
        f_hero = fb.get("sans_bold", 70)
        f_amp = fb.get("sans_light", 64)
        p1, p2, p3 = "Dopamine", " & ", "Surprise"
        w1 = text_box(draw, p1, f_hero)[0]
        w2 = text_box(draw, p2, f_amp)[0]
        w3 = text_box(draw, p3, f_hero)[0]
        total_w = w1 + w2 + w3
        sx = W * 0.5 - total_w * 0.5
        ty = 208 + y_off
        draw.text((sx, ty), p1, font=f_hero, fill=mix_col(C_BG, C_TEXT, a_title))
        draw.text((sx + w1, ty + 4), p2, font=f_amp, fill=mix_col(C_BG, C_MUTED, a_title))
        draw.text((sx + w1 + w2, ty), p3, font=f_hero, fill=mix_col(C_BG, C_TEAL, a_title))

    # Subtitles
    a_sub = ease_out_cubic((t_vid - 0.90) / 0.65)
    if a_sub > 0.01:
        y_off = (1.0 - a_sub) * 14.0
        draw_text_center(
            draw, W * 0.5, 314 + y_off,
            "It doesn't fire for the reward \u2014 it fires for the surprise.",
            fb.get("sans_med", 23), mix_col(C_BG, (218, 226, 237), a_sub),
        )
    a_sub2 = ease_out_cubic((t_vid - 1.28) / 0.65)
    if a_sub2 > 0.01:
        y_off = (1.0 - a_sub2) * 10.0
        draw_text_center(
            draw, W * 0.5, 349 + y_off,
            "Once a reward becomes predictable, the spike moves to the cue.",
            fb.get("sans_reg", 17), mix_col(C_BG, C_SUB, a_sub2),
        )

    # Equation card: δ = ACTUAL REWARD − EXPECTED REWARD
    a_eq = ease_out_cubic((t_vid - 1.68) / 0.65)
    if a_eq > 0.01:
        y_off = (1.0 - a_eq) * 14.0
        cx0, cx1 = 304, W - 304
        cy0, cy1 = 398 + y_off, 488 + y_off
        safe_rrect(draw, (cx0, cy0, cx1, cy1), 14, fill=rgba(C_CARD, 0.95 * a_eq), outline=rgba(C_BORDER, a_eq))
        row_y = cy0 + 34
        f_sym = fb.get("mono_bold", 26)
        f_op = fb.get("mono_bold", 24)
        f_pill = fb.get("mono_bold", 14)

        items = [
            ("box", "\u03b4", 54, C_TEAL, f_sym),
            ("txt", "=", 34, C_MUTED, f_op),
            ("box", "ACTUAL REWARD", 178, C_GOLD, f_pill),
            ("txt", "\u2212", 34, C_MUTED, f_op),
            ("box", "EXPECTED REWARD", 196, C_VIOLET, f_pill),
        ]
        tot = sum(it[2] for it in items) + 12 * (len(items) - 1)
        px = W * 0.5 - tot * 0.5
        for kind, lbl, iw, col, fnt in items:
            if kind == "box":
                safe_rrect(
                    draw, (px, row_y - 19, px + iw, row_y + 19), 9,
                    fill=rgba(col, 0.13 * a_eq), outline=rgba(col, 0.55 * a_eq), width=1,
                )
                draw_text_center(draw, px + iw * 0.5, row_y, lbl, fnt, mix_col(C_CARD, col, a_eq))
            else:
                draw_text_center(draw, px + iw * 0.5, row_y, lbl, fnt, mix_col(C_CARD, col, a_eq))
            px += iw + 12

        draw_text_center(
            draw, W * 0.5, cy0 + 70,
            "REWARD PREDICTION ERROR  \u00b7  MIDBRAIN VTA / SNc DOPAMINE",
            fb.get("mono_reg", 10), mix_col(C_CARD, C_MUTED, a_eq),
        )

    # Bottom 3-chapter roadmap pills
    a_road = ease_out_cubic((t_vid - 2.15) / 0.55)
    if a_road > 0.01:
        labels = [
            ("01", "Unexpected Reward", C_TEAL),
            ("02", "Learned Cue", C_BLUE),
            ("03", "Omitted Reward", C_CORAL),
        ]
        pw, gap = 212, 28
        sx = W * 0.5 - (3 * pw + 2 * gap) * 0.5
        ry = 542
        for i, (num, nm, col) in enumerate(labels):
            hi = smoothstep(2.25 + i * 0.30, 2.55 + i * 0.30, t_vid)
            bx0, bx1 = sx + i * (pw + gap), sx + i * (pw + gap) + pw
            safe_rrect(
                draw, (bx0, ry, bx1, ry + 36), 10,
                fill=rgba(C_CARD, 0.85 * a_road),
                outline=rgba(col if hi > 0.1 else C_BORDER, (0.28 + 0.45 * hi) * a_road),
            )
            draw.ellipse([bx0 + 13, ry + 13, bx0 + 23, ry + 23], fill=rgba(col, (0.35 + 0.65 * hi) * a_road))
            draw.text((bx0 + 32, ry + 10), f"{num}  {nm}", font=fb.get("sans_med", 13), fill=mix_col(C_CARD, C_TEXT, a_road * (0.65 + 0.35 * hi)))
            if i < 2:
                draw.line([(bx1 + 6, ry + 18), (bx1 + gap - 10, ry + 18)], fill=rgba(C_BORDER, a_road), width=1)
                draw_dir_glyph(draw, bx1 + gap - 7, ry + 18, "right", 4, rgba(C_MUTED, a_road))

    draw_footer(draw, fb, t_vid)
    return np.asarray(img, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Scenes 1–3: Main Synchronized Electrophysiology Dashboard
# ---------------------------------------------------------------------------
def chapter_bar_state(cid, t_trial):
    """Return (expected, actual, delta, delta_ctx, verdict_kind, verdict_title, verdict_sub, v_col)."""
    if cid == 0:
        exp_v = 0.0
        act_v = ease_out_back((t_trial - T_REWARD) / 0.22, s=0.7) if t_trial >= T_REWARD else 0.0
        act_v = clamp(act_v, 0.0, 1.04)
        delt = ease_out_cubic((t_trial - T_REWARD) / 0.20) if t_trial >= T_REWARD else 0.0
        if t_trial < T_REWARD:
            return (exp_v, act_v, delt, "baseline", "flat", "BASELINE  \u00b7  ~5 Hz", "No warning cue present", C_CYAN)
        return (exp_v, min(act_v, 1.0), delt, "at Reward (R)", "up", "SURPRISE BURST  (\u03b4 = +1)", "Better than expected", C_TEAL)

    if cid == 1:
        exp_v = ease_out_cubic((t_trial - T_CUE) / 0.22) if t_trial >= T_CUE else 0.0
        act_v = ease_out_cubic((t_trial - T_REWARD) / 0.20) if t_trial >= T_REWARD else 0.0
        if t_trial < T_CUE:
            return (exp_v, act_v, 0.0, "baseline", "flat", "BASELINE  \u00b7  ~5 Hz", "Awaiting stimulus", C_CYAN)
        if t_trial < 0.78:
            rise = ease_out_cubic((t_trial - T_CUE) / 0.14)
            fall = 1.0 - smoothstep(0.38, 0.78, t_trial)
            return (exp_v, act_v, rise * fall, "at Cue (CS)", "up", "CUE BURST  (\u03b4 > 0)", "Spike shifted forward to cue", C_TEAL)
        if t_trial < T_REWARD:
            return (exp_v, act_v, 0.0, "delay period", "right", "EXPECTING REWARD", "E[R] = 1.0  \u00b7  firing at baseline", C_VIOLET)
        return (exp_v, act_v, 0.0, "at Reward (R)", "flat", "NO SURPRISE  (\u03b4 = 0)", "Predicted reward  \u00b7  zero spike", C_SLATE)

    # cid == 2: Omitted reward
    exp_v = ease_out_cubic((t_trial - T_CUE) / 0.22) if t_trial >= T_CUE else 0.0
    act_v = 0.0
    if t_trial < T_CUE:
        return (exp_v, act_v, 0.0, "baseline", "flat", "BASELINE  \u00b7  ~5 Hz", "Awaiting stimulus", C_CYAN)
    if t_trial < 0.78:
        rise = ease_out_cubic((t_trial - T_CUE) / 0.14)
        fall = 1.0 - smoothstep(0.38, 0.78, t_trial)
        return (exp_v, act_v, rise * fall, "at Cue (CS)", "up", "CUE BURST  (\u03b4 > 0)", "Cue predicts reward arrival", C_TEAL)
    if t_trial < T_REWARD:
        return (exp_v, act_v, 0.0, "delay period", "right", "EXPECTING REWARD", "E[R] = 1.0  \u00b7  awaiting drop", C_VIOLET)
    delt = -ease_out_cubic((t_trial - T_REWARD) / 0.22)
    return (exp_v, act_v, delt, "at Omission", "down", "OMISSION DIP  (\u03b4 = \u22121)", "Worse than expected  \u00b7  pause", C_CORAL)


def render_chapter(bg_base, fb, neural_data, ch, t_vid):
    cid = ch["id"]
    nd = neural_data[cid]
    t_local = clamp(t_vid - ch["start"], 0.0, ch["end"] - ch["start"])
    is_sweeping = t_local >= ch["sweep_off"] and t_local <= ch["sweep_off"] + ch["sweep_dur"]
    t_trial = T_MIN if t_local < ch["sweep_off"] else local_to_trial_time(ch, t_local)
    scan_x = t_to_x(t_trial)
    inst_hz = float(np.interp(t_trial, nd["t_grid"], nd["curve"]))

    cue_x = t_to_x(T_CUE)
    rew_x = t_to_x(T_REWARD)
    cue_flash = math.exp(-max(0.0, t_trial - T_CUE) / 0.24) if (ch["has_cue"] and t_trial >= T_CUE) else 0.0
    rew_flash = math.exp(-max(0.0, t_trial - T_REWARD) / 0.28) if t_trial >= T_REWARD else 0.0

    # Conditioning shift animation in Ch.2 pre-sweep (0.12 -> 1.38s)
    shift_u = 0.0
    if cid == 1:
        shift_u = ease_in_out_cubic((t_local - 0.14) / 1.18)

    # First pass: Pillow static/dynamic cards, axes, text, raster spikes
    img = Image.fromarray(bg_base.astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # ---- Top Header & Chapter Rail ----
    draw.text((MARGIN_X, 20), "DOPAMINE REWARD PREDICTION ERROR", font=fb.get("mono_bold", 11), fill=C_MUTED)
    px = 672
    pw, pgap = 178, 13
    for i, cinfo in enumerate(CHAPTERS):
        active = i == cid
        done = i < cid
        x0, x1 = px + i * (pw + pgap), px + i * (pw + pgap) + pw
        acc = cinfo["accent"]
        safe_rrect(
            draw, (x0, 15, x1, 43), 8,
            fill=rgba(acc, 0.15) if active else C_CARD,
            outline=rgba(acc, 0.72) if active else (rgba(C_MUTED, 0.35) if done else C_BORDER),
            width=1,
        )
        draw_text_center(
            draw, (x0 + x1) * 0.5, 28, cinfo["pill"],
            fb.get("mono_bold", 11),
            C_TEXT if active else (C_SUB if done else C_MUTED),
        )
        if active:
            prog = clamp(t_local / (ch["end"] - ch["start"]))
            safe_rrect(draw, (x0 + 6, 40, x0 + 6 + (pw - 12) * prog, 42.5), 1, fill=acc)

    a_head = ease_out_cubic(t_local / 0.45)
    draw.text((MARGIN_X, 42 + (1.0 - a_head) * 6.0), ch["title"], font=fb.get("sans_bold", 30), fill=mix_col(C_BG, C_TEXT, a_head))
    draw.text((MARGIN_X, 80), ch["subtitle"], font=fb.get("sans_reg", 14.5), fill=mix_col(C_BG, C_SUB, a_head))
    draw.line([(MARGIN_X, 109), (W - MARGIN_X, 109)], fill=C_GRID, width=1)

    # ---- Left Column Card A: Expected vs Actual Reward ----
    exp_v, act_v, delt, d_ctx, v_kind, v_title, v_sub, v_col = chapter_bar_state(cid, t_trial)
    draw_card(draw, (48, 126, 412, 430), radius=12)
    draw.text((70, 144), "REWARD COMPARISON", font=fb.get("mono_bold", 11), fill=C_MUTED)
    t_str = f"t = {t_trial:+.2f} s"
    safe_rrect(draw, (304, 139, 392, 161), 6, fill=C_RECESS, outline=C_BORDER)
    draw_text_center(draw, 348, 150, t_str, fb.get("mono_reg", 10.5), C_CYAN if is_sweeping else C_SUB)

    # Shared [0, 1] vertical bar plot
    by_top, by_bot = 196, 316
    bh = by_bot - by_top
    for gv in (0.0, 0.5, 1.0):
        gy = by_bot - gv * bh
        draw.line([(100, gy), (382, gy)], fill=C_BASE_LINE if gv == 0 else C_GRID, width=1)
        draw_text_right(draw, 92, gy - 6, f"{gv:.1f}", fb.get("mono_reg", 10), C_MUTED)

    # Expected bar
    ex_x0, ex_x1 = 132, 212
    eh = clamp(exp_v) * bh
    safe_rrect(draw, (ex_x0, by_top, ex_x1, by_bot), 6, fill=(14, 21, 33))
    if eh > 1.0:
        ey = by_bot - eh
        safe_rrect(draw, (ex_x0, ey, ex_x1, by_bot), 6, fill=rgba(C_VIOLET, 0.85), outline=C_VIOLET)
        safe_rrect(draw, (ex_x0 + 2, ey + 1, ex_x1 - 2, min(ey + 5, by_bot)), 2, fill=(224, 212, 255))
    draw_text_center(draw, (ex_x0 + ex_x1) * 0.5, by_bot - eh - 13, f"{clamp(exp_v):.1f}", fb.get("mono_bold", 13), C_VIOLET if exp_v > 0.05 else C_MUTED)
    draw_text_center(draw, (ex_x0 + ex_x1) * 0.5, 329, "EXPECTED", fb.get("mono_bold", 10.5), C_SUB)

    # Actual bar
    ax_x0, ax_x1 = 264, 344
    ah = clamp(act_v) * bh
    safe_rrect(draw, (ax_x0, by_top, ax_x1, by_bot), 6, fill=(14, 21, 33))
    if ah > 1.0:
        ay = by_bot - ah
        safe_rrect(draw, (ax_x0, ay, ax_x1, by_bot), 6, fill=rgba(C_GOLD, 0.88), outline=C_GOLD)
        safe_rrect(draw, (ax_x0 + 2, ay + 1, ax_x1 - 2, min(ay + 5, by_bot)), 2, fill=(254, 240, 178))
    elif cid == 2 and t_trial >= T_REWARD:
        # Omitted reward dashed ghost box + coral X
        fa = smoothstep(T_REWARD, T_REWARD + 0.20, t_trial)
        draw_dashed_hline(draw, ax_x0, ax_x1, by_top, rgba(C_CORAL, 0.78 * fa), dash=5, gap=4, width=2)
        draw_dashed_vline(draw, ax_x0, by_top, by_bot, rgba(C_CORAL, 0.60 * fa), dash=5, gap=4, width=1)
        draw_dashed_vline(draw, ax_x1, by_top, by_bot, rgba(C_CORAL, 0.60 * fa), dash=5, gap=4, width=1)
        mx, my = (ax_x0 + ax_x1) * 0.5, (by_top + by_bot) * 0.5
        draw.line([(mx - 12, my - 12), (mx + 12, my + 12)], fill=rgba(C_CORAL, 0.9 * fa), width=3)
        draw.line([(mx + 12, my - 12), (mx - 12, my + 12)], fill=rgba(C_CORAL, 0.9 * fa), width=3)
        draw_text_center(draw, mx, my + 24, "ABSENT", fb.get("mono_bold", 9.5), mix_col(C_CARD, C_CORAL, fa))

    act_val_col = C_GOLD if act_v > 0.05 else (C_CORAL if cid == 2 and t_trial >= T_REWARD else C_MUTED)
    draw_text_center(draw, (ax_x0 + ax_x1) * 0.5, by_bot - ah - 13, f"{clamp(act_v):.1f}", fb.get("mono_bold", 13), act_val_col)
    draw_text_center(draw, (ax_x0 + ax_x1) * 0.5, 329, "ACTUAL", fb.get("mono_bold", 10.5), C_SUB)

    # Difference bracket between Expected and Actual at reward outcome
    if t_trial >= T_REWARD + 0.06:
        fa = smoothstep(T_REWARD + 0.06, T_REWARD + 0.25, t_trial)
        ey_line = by_bot - clamp(exp_v) * bh
        ay_line = by_bot - clamp(act_v) * bh
        bx = 238
        if abs(ay_line - ey_line) > 10:
            bcol = C_TEAL if act_v > exp_v else C_CORAL
            draw.line([(ex_x1 + 3, ey_line), (bx, ey_line)], fill=rgba(bcol, 0.55 * fa), width=1)
            draw.line([(ax_x0 - 3, ay_line), (bx, ay_line)], fill=rgba(bcol, 0.55 * fa), width=1)
            draw.line([(bx, ey_line), (bx, ay_line)], fill=rgba(bcol, 0.90 * fa), width=2)
            draw_dir_glyph(draw, bx, ay_line + (6 if act_v > exp_v else -6), "up" if act_v > exp_v else "down", 4.5, rgba(bcol, fa))
        else:
            draw_text_center(draw, bx, by_top + 14, "=", fb.get("mono_bold", 16), mix_col(C_CARD, C_SLATE, fa))

    # Divider & Bipolar Prediction Error Meter (δ = R − E[R])
    draw.line([(70, 348), (390, 348)], fill=C_GRID, width=1)
    draw.text((70, 358), "ERROR  \u03b4", font=fb.get("mono_bold", 11), fill=C_MUTED)
    draw.text((134, 359), f"\u00b7  {d_ctx}", font=fb.get("mono_reg", 10), fill=(116, 134, 158))
    d_col = C_TEAL if delt > 0.08 else (C_CORAL if delt < -0.08 else C_SLATE)
    d_txt = f"{delt:+.1f}".replace("-", "\u2212") if abs(delt) >= 0.05 else " 0.0"
    draw_text_right(draw, 390, 355, d_txt, fb.get("mono_bold", 17), d_col)

    gx0, gx1, gy0, gy1 = 76, 384, 384, 401
    gmid = (gx0 + gx1) * 0.5
    safe_rrect(draw, (gx0, gy0, gx1, gy1), 6, fill=C_RECESS, outline=C_BORDER)
    half = (gx1 - gx0) * 0.5 - 2
    if delt > 0.01:
        safe_rrect(draw, (gmid, gy0 + 2, gmid + half * clamp(delt), gy1 - 2), 4, fill=C_TEAL)
    elif delt < -0.01:
        safe_rrect(draw, (gmid - half * clamp(-delt), gy0 + 2, gmid, gy1 - 2), 4, fill=C_CORAL)
    draw.line([(gmid, gy0 - 2), (gmid, gy1 + 2)], fill=C_TEXT, width=2)
    draw.text((gx0, 405), "\u22121.0", font=fb.get("mono_reg", 9.5), fill=C_MUTED)
    draw_text_center(draw, gmid, 411, "0.0", fb.get("mono_reg", 9.5), C_MUTED)
    draw_text_right(draw, gx1, 405, "+1.0", fb.get("mono_reg", 9.5), C_MUTED)

    # ---- Left Column Card B: Trial Event & VTA Neuron Schematic ----
    draw_card(draw, (48, 446, 412, 658), radius=12)
    draw.text((70, 463), "TRIAL EVENT  &  VTA NEURON", font=fb.get("mono_bold", 11), fill=C_MUTED)

    ny = 528
    cx_cue, cx_vta, cx_rew = 112, 230, 348
    # Connecting pathways
    draw.line([(cx_cue + 28, ny), (cx_vta - 32, ny)], fill=C_BLUE if (ch["has_cue"] and t_trial >= T_CUE) else C_GRID, width=2)
    draw.line([(cx_vta + 32, ny), (cx_rew - 28, ny)], fill=C_GOLD if (ch["has_reward"] and t_trial >= T_REWARD) else (rgba(C_CORAL, 0.55) if (not ch["has_reward"] and t_trial >= T_REWARD) else C_GRID), width=2)
    draw_dir_glyph(draw, cx_vta - 34, ny, "right", 4, C_BLUE if (ch["has_cue"] and t_trial >= T_CUE) else C_MUTED)
    draw_dir_glyph(draw, cx_vta + 35, ny, "right", 4, C_MUTED)

    # Travelling expectancy signal pulse during delay (Ch.2 & Ch.3)
    if ch["has_cue"] and T_CUE <= t_trial <= T_REWARD:
        du = (t_trial - T_CUE) / (T_REWARD - T_CUE)
        dot_x = (cx_cue + 30) + du * ((cx_rew - 30) - (cx_cue + 30))
        if abs(dot_x - cx_vta) > 28:
            draw.ellipse([dot_x - 4, ny - 4, dot_x + 4, ny + 4], fill=C_VIOLET)

    # Cue node
    if ch["has_cue"]:
        if cue_flash > 0.05:
            rr = 26 + (1.0 - cue_flash) * 16
            draw.ellipse([cx_cue - rr, ny - rr, cx_cue + rr, ny + rr], outline=rgba(C_BLUE, 0.7 * cue_flash), width=2)
        safe_rrect(draw, (cx_cue - 25, ny - 25, cx_cue + 25, ny + 25), 25, fill=rgba(C_BLUE, 0.12 + 0.25 * cue_flash), outline=mix_col(C_BORDER, C_BLUE, 0.45 + 0.55 * cue_flash), width=2)
        draw_speaker_icon(draw, cx_cue, ny, 14, mix_col(C_SUB, C_BLUE, 0.35 + 0.65 * cue_flash), wave_active=cue_flash)
        draw_text_center(draw, cx_cue, 569, "CUE (CS)", fb.get("mono_bold", 9.5), C_BLUE if cue_flash > 0.15 else C_SUB)
    else:
        draw.ellipse([cx_cue - 24, ny - 24, cx_cue + 24, ny + 24], fill=C_RECESS, outline=C_GRID, width=1)
        draw_text_center(draw, cx_cue, ny, "NONE", fb.get("mono_reg", 9.5), C_MUTED)
        draw_text_center(draw, cx_cue, 569, "NO CUE", fb.get("mono_reg", 9.5), C_MUTED)

    # VTA Dopamine neuron soma node
    norm_act = clamp((inst_hz - BASELINE_HZ) / 19.0)
    norm_dip = clamp((BASELINE_HZ - inst_hz) / 4.2)
    vta_col = mix_col(C_CYAN, C_TEAL, norm_act) if norm_dip < 0.15 else mix_col(C_CYAN, C_CORAL, norm_dip)
    if norm_act > 0.20:
        rr = 31 + (1.0 - norm_act) * 10
        draw.ellipse([cx_vta - rr, ny - rr, cx_vta + rr, ny + rr], outline=rgba(C_TEAL, 0.55 * norm_act), width=2)
    draw.ellipse([cx_vta - 30, ny - 30, cx_vta + 30, ny + 30], fill=C_RECESS, outline=rgba(vta_col, 0.45 + 0.50 * max(norm_act, norm_dip)), width=2)
    draw_neuron_icon(draw, cx_vta, ny, 22, vta_col, norm_act * (1.0 - norm_dip))
    draw_text_center(draw, cx_vta, 569, "VTA CELL", fb.get("mono_bold", 9.5), vta_col)

    # Reward node
    if ch["has_reward"]:
        if rew_flash > 0.05:
            rr = 26 + (1.0 - rew_flash) * 16
            draw.ellipse([cx_rew - rr, ny - rr, cx_rew + rr, ny + rr], outline=rgba(C_GOLD, 0.72 * rew_flash), width=2)
        safe_rrect(draw, (cx_rew - 25, ny - 25, cx_rew + 25, ny + 25), 25, fill=rgba(C_GOLD, 0.10 + 0.28 * rew_flash), outline=mix_col(C_BORDER, C_GOLD, 0.35 + 0.65 * rew_flash), width=2)
        d_fill = mix_col(C_MUTED, C_GOLD, 0.35 + 0.65 * (1.0 if t_trial >= T_REWARD else 0.0))
        draw_droplet(draw, cx_rew, ny, 13, fill=d_fill)
        draw_text_center(draw, cx_rew, 569, "REWARD (R)", fb.get("mono_bold", 9.5), C_GOLD if t_trial >= T_REWARD else C_SUB)
    else:
        omitted_on = t_trial >= T_REWARD
        ocol = C_CORAL if omitted_on else C_BORDER
        safe_rrect(draw, (cx_rew - 25, ny - 25, cx_rew + 25, ny + 25), 25, fill=rgba(C_CORAL, 0.14 if omitted_on else 0.0), outline=ocol, width=2 if omitted_on else 1)
        draw_droplet(draw, cx_rew, ny, 12, fill=C_RECESS, outline=rgba(C_MUTED, 0.5), width=1)
        if omitted_on:
            draw.line([(cx_rew - 11, ny - 11), (cx_rew + 11, ny + 11)], fill=C_CORAL, width=3)
            draw.line([(cx_rew + 11, ny - 11), (cx_rew - 11, ny + 11)], fill=C_CORAL, width=3)
        draw_text_center(draw, cx_rew, 569, "OMITTED" if omitted_on else "REWARD?", fb.get("mono_bold", 9.5), C_CORAL if omitted_on else C_MUTED)

    # Bottom status verdict pill inside Card B
    safe_rrect(draw, (68, 594, 392, 640), 10, fill=rgba(v_col, 0.11), outline=rgba(v_col, 0.50), width=1)
    draw_dir_glyph(draw, 90, 617, v_kind, 6.0, v_col)
    draw.text((106, 602), v_title, font=fb.get("mono_bold", 12), fill=v_col)
    draw.text((106, 619), v_sub, font=fb.get("sans_reg", 12), fill=C_SUB)

    # ---- Right Column: Stimulus Strip (y = 126..166) ----
    draw_card(draw, (432, 126, 1232, 166), radius=10)
    draw.text((452, 140), "EVENTS", font=fb.get("mono_bold", 10), fill=C_MUTED)
    # Delay expectation progress bar between Cue and Reward
    if ch["has_cue"]:
        draw.line([(cue_x + 42, 146), (rew_x - 48, 146)], fill=C_GRID, width=2)
        if t_trial >= T_CUE:
            du = clamp((t_trial - T_CUE) / (T_REWARD - T_CUE))
            ex_bar = (cue_x + 42) + du * ((rew_x - 48) - (cue_x + 42))
            draw.line([(cue_x + 42, 146), (ex_bar, 146)], fill=rgba(C_VIOLET, 0.85), width=3)
            if du > 0.18:
                draw_text_center(draw, (cue_x + rew_x) * 0.5, 136, "EXPECTING REWARD", fb.get("mono_reg", 8.5), C_VIOLET)

    # Cue pill
    if ch["has_cue"]:
        c_on = t_trial >= T_CUE
        safe_rrect(draw, (cue_x - 40, 134, cue_x + 40, 158), 7, fill=rgba(C_BLUE, 0.28 if c_on else 0.10), outline=rgba(C_BLUE, 0.9 if c_on else 0.45))
        draw_text_center(draw, cue_x, 146, "CUE (CS)", fb.get("mono_bold", 10), C_TEXT if c_on else C_BLUE)
    else:
        safe_rrect(draw, (cue_x - 40, 134, cue_x + 40, 158), 7, fill=C_RECESS, outline=C_GRID)
        draw_text_center(draw, cue_x, 146, "no cue", fb.get("mono_reg", 9.5), C_MUTED)

    # Reward pill
    r_on = t_trial >= T_REWARD
    if ch["has_reward"]:
        safe_rrect(draw, (rew_x - 46, 134, rew_x + 46, 158), 7, fill=rgba(C_GOLD, 0.28 if r_on else 0.10), outline=rgba(C_GOLD, 0.9 if r_on else 0.45))
        draw_text_center(draw, rew_x, 146, "REWARD (R)", fb.get("mono_bold", 10), C_TEXT if r_on else C_GOLD)
    else:
        rc = C_CORAL if r_on else C_MUTED
        safe_rrect(draw, (rew_x - 48, 134, rew_x + 48, 158), 7, fill=rgba(C_CORAL, 0.22 if r_on else 0.05), outline=rgba(rc, 0.85 if r_on else 0.45))
        draw_text_center(draw, rew_x, 146, "NO REWARD" if r_on else "EXPECTED R", fb.get("mono_bold", 9.5), C_TEXT if r_on else C_MUTED)

    # ---- Right Column Card C: Spike Raster Plot ----
    draw_card(draw, (432, 176, 1232, 404), radius=12)
    draw.text((454, 191), f"SPIKE RASTER  \u00b7  {N_TRIALS} RECORDED TRIALS", font=fb.get("mono_bold", 11), fill=C_MUTED)
    # Compact legend top-right
    lx = 1006
    for lbl, col in (("Tonic", C_CYAN), ("Burst", C_TEAL), ("Pause", C_CORAL)):
        draw.rectangle([lx, 193, lx + 3, 202], fill=col)
        draw.text((lx + 8, 191), lbl, font=fb.get("mono_reg", 10), fill=C_SUB)
        lx += 66

    safe_rrect(draw, (PLOT_X0, RASTER_Y0, PLOT_X1, RASTER_Y1), 6, fill=C_RECESS, outline=C_GRID)
    # Vertical time gridlines
    for tv in (-0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5):
        gx = t_to_x(tv)
        if tv == T_CUE and ch["has_cue"]:
            draw_dashed_vline(draw, gx, RASTER_Y0, RASTER_Y1, rgba(C_BLUE, 0.42), dash=4, gap=4)
        elif tv == T_REWARD:
            gcol = C_GOLD if ch["has_reward"] else C_CORAL
            draw_dashed_vline(draw, gx, RASTER_Y0, RASTER_Y1, rgba(gcol, 0.42), dash=4, gap=4)
        else:
            draw.line([(gx, RASTER_Y0), (gx, RASTER_Y1)], fill=(20, 29, 44), width=1)

    # Subtle omission silent-pause trough in Ch.3 raster
    if cid == 2 and t_trial >= T_REWARD + 0.08:
        px0 = t_to_x(T_REWARD + 0.07)
        px1 = min(scan_x, t_to_x(T_REWARD + 0.54))
        if px1 > px0 + 2:
            draw.rectangle([px0, RASTER_Y0 + 1, px1, RASTER_Y1 - 1], fill=rgba(C_CORAL, 0.13))
            if px1 - px0 > 56:
                draw_text_center(draw, (px0 + px1) * 0.5, RASTER_Y0 + 11, "SILENT PAUSE", fb.get("mono_bold", 8.5), C_CORAL)

    # Faint raster ghost band shifting from R -> CS during Ch.2 pre-sweep
    if cid == 1 and t_local < 1.85:
        ga = (1.0 - smoothstep(1.30, 1.85, t_local)) * smoothstep(0.05, 0.25, t_local)
        gx_mid = rew_x + 28 - shift_u * ((rew_x + 28) - (cue_x + 28))
        draw.rectangle([gx_mid - 20, RASTER_Y0 + 2, gx_mid + 20, RASTER_Y1 - 2], fill=rgba(C_TEAL, 0.14 * ga))

    # Row horizontal hairlines & labels
    row_pad = 8
    row_step = (RASTER_Y1 - RASTER_Y0 - 2 * row_pad) / float(N_TRIALS - 1)
    for ti in range(N_TRIALS):
        ry = RASTER_Y0 + row_pad + ti * row_step
        if ti % 4 == 0:
            draw.line([(PLOT_X0 + 1, ry), (PLOT_X1 - 1, ry)], fill=(17, 25, 38), width=1)
        if ti in (0, 7, N_TRIALS - 1):
            draw_text_right(draw, PLOT_X0 - 10, ry - 5, f"T{ti + 1}", fb.get("mono_reg", 9.5), C_MUTED)

        spikes = nd["trials"][ti]
        for st in spikes:
            sx = t_to_x(st)
            is_burst = (
                (cid == 0 and T_REWARD + 0.04 <= st <= T_REWARD + 0.34)
                or (cid in (1, 2) and T_CUE + 0.04 <= st <= T_CUE + 0.34)
            )
            if st <= t_trial:
                fresh = math.exp(-(t_trial - st) / 0.10)
                if is_burst:
                    scol = mix_col(C_TEAL, C_TEAL_HI, 0.25 + 0.70 * fresh)
                    sw = 2.2
                else:
                    scol = mix_col((115, 198, 244), (235, 248, 255), 0.55 * fresh)
                    sw = 1.6
                draw.line([(sx, ry - 3.6), (sx, ry + 3.6)], fill=scol, width=2 if sw >= 2.0 else 1)
            else:
                draw.line([(sx, ry - 3.0), (sx, ry + 3.0)], fill=rgba(C_CYAN, 0.09), width=1)

    # ---- Right Column Card D: Population Firing Rate (PSTH) ----
    draw_card(draw, (432, 418, 1232, 658), radius=12)
    draw.text((454, 433), "POPULATION FIRING RATE  (Hz)", font=fb.get("mono_bold", 11), fill=C_MUTED)
    r_col = C_TEAL if inst_hz > BASELINE_HZ + 2.5 else (C_CORAL if inst_hz < BASELINE_HZ - 1.0 else C_CYAN)
    safe_rrect(draw, (1108, 427, 1202, 449), 6, fill=rgba(r_col, 0.13), outline=rgba(r_col, 0.48))
    draw_text_center(draw, 1155, 438, f"{inst_hz:4.1f} Hz", fb.get("mono_bold", 11.5), r_col)

    safe_rrect(draw, (PLOT_X0, PSTH_Y0, PLOT_X1, PSTH_Y1), 6, fill=C_RECESS, outline=C_GRID)
    # Horizontal Hz gridlines
    for hz in (0, 5, 10, 15, 20, 25):
        gy = hz_to_y(hz)
        if hz == 5:
            draw_dashed_hline(draw, PLOT_X0 + 1, PLOT_X1 - 1, gy, rgba(C_BASE_LINE, 0.65), dash=6, gap=5, width=1)
            draw_text_right(draw, PLOT_X0 - 10, gy - 5, "5", fb.get("mono_bold", 9.5), C_SUB)
        else:
            draw.line([(PLOT_X0 + 1, gy), (PLOT_X1 - 1, gy)], fill=(20, 29, 44), width=1)
            if hz in (0, 10, 20, 25):
                draw_text_right(draw, PLOT_X0 - 10, gy - 5, str(hz), fb.get("mono_reg", 9.5), C_MUTED)

    draw.text((PLOT_X0 + 6, hz_to_y(BASELINE_HZ) - 13), "TONIC BASELINE", font=fb.get("mono_reg", 8.5), fill=C_BASE_LINE)

    # Vertical time gridlines + axis tick labels
    for tv in (-0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5):
        gx = t_to_x(tv)
        if tv == T_CUE and ch["has_cue"]:
            draw_dashed_vline(draw, gx, PSTH_Y0, PSTH_Y1, rgba(C_BLUE, 0.42), dash=4, gap=4)
        elif tv == T_REWARD:
            gcol = C_GOLD if ch["has_reward"] else C_CORAL
            draw_dashed_vline(draw, gx, PSTH_Y0, PSTH_Y1, rgba(gcol, 0.42), dash=4, gap=4)
        else:
            draw.line([(gx, PSTH_Y0), (gx, PSTH_Y1)], fill=(20, 29, 44), width=1)
        lbl = f"{tv:+.1f}s".replace("-", "\u2212") if tv != 0.0 else "0.0s"
        if tv == 0.0 and ch["has_cue"]:
            lbl = "0.0s (CUE)"
            tc = C_BLUE
        elif tv == 1.5:
            lbl = "+1.5s (R)" if ch["has_reward"] else "+1.5s (MISS)"
            tc = C_GOLD if ch["has_reward"] else C_CORAL
        else:
            tc = C_MUTED
        draw_text_center(draw, gx, 631, lbl, fb.get("mono_bold" if tc != C_MUTED else "mono_reg", 9.5), tc)

    # Subtle binned PSTH histogram bars behind smooth curve
    edges = nd["bin_edges"]
    hhz = nd["hist_hz"]
    for bi in range(len(hhz)):
        bt0, bt1 = float(edges[bi]), float(edges[bi + 1])
        if bt0 > t_trial:
            break
        bx0 = t_to_x(bt0) + 1
        bx1 = min(t_to_x(bt1) - 1, scan_x)
        if bx1 <= bx0:
            continue
        val = float(hhz[bi])
        by = hz_to_y(val)
        bcol = C_TEAL if val > BASELINE_HZ + 2.5 else (C_CORAL if val < BASELINE_HZ - 1.8 else C_CYAN)
        if by <= PSTH_Y1 - 1:
            draw.rectangle([bx0, by, bx1, PSTH_Y1 - 1], fill=rgba(bcol, 0.13))

    # Convert to float32 NumPy for vectorized anti-aliased PSTH curve & radial glows
    buf = np.asarray(img, dtype=np.float32)

    # Pre-learning ghost curve in Ch.2 (remembering Ch.1 burst at Reward)
    ghost_r = None
    ghost_a = 0.0
    if cid == 1:
        if t_local < 1.50:
            # Sliding ghost burst gliding smoothly from R (1.5s) -> CS (0.0s)
            t_cur = T_REWARD - shift_u * (T_REWARD - T_CUE)
            ghost_r = (BASELINE_HZ + alpha_burst(nd["t_grid"].astype(np.float64), t_cur, 19.5)).astype(np.float32)
            ghost_a = 0.72 * smoothstep(0.05, 0.22, t_local)
        else:
            ghost_r = neural_data[0]["true_curve"]
            ghost_a = 0.28

    draw_psth_buf(
        buf, PLOT_X0, PSTH_Y0, PLOT_X1, PSTH_Y1,
        nd["t_grid"], nd["curve"],
        y_max=Y_MAX_HZ, baseline_hz=BASELINE_HZ, t_scan=t_trial,
        ghost_rates=ghost_r, ghost_alpha=ghost_a,
        line_hw=1.65, glow_sig=5.4, ghost_preview=0.10,
    )

    # Scanhead trailing light bands across Raster & PSTH
    if t_local >= ch["sweep_off"] and t_trial < T_MAX - 0.005:
        add_scan_trail_buf(buf, scan_x, PLOT_X0, PLOT_X1, RASTER_Y0, RASTER_Y1, r_col, width=38, strength=0.12)
        add_scan_trail_buf(buf, scan_x, PLOT_X0, PLOT_X1, PSTH_Y0, PSTH_Y1, r_col, width=40, strength=0.14)

    # Luminous dot riding PSTH curve at scanhead
    dot_y = hz_to_y(inst_hz)
    if t_local >= ch["sweep_off"]:
        add_glow_buf(buf, scan_x, dot_y, 20, r_col, 0.62 if is_sweeping else 0.30)

    # Ambient flashes on VTA neuron & cue/reward nodes
    if norm_act > 0.1:
        add_glow_buf(buf, cx_vta, ny, 48, C_TEAL, 0.24 * norm_act)
    if cue_flash > 0.05:
        add_glow_buf(buf, cx_cue, ny, 44, C_BLUE, 0.26 * cue_flash)
    if rew_flash > 0.05 and ch["has_reward"]:
        add_glow_buf(buf, cx_rew, ny, 44, C_GOLD, 0.26 * rew_flash)
    if rew_flash > 0.05 and not ch["has_reward"]:
        add_glow_buf(buf, cx_rew, ny, 40, C_CORAL, 0.22 * rew_flash)

    # Second Pillow pass: sharp scanhead line, curved shift arrow, floating callouts
    img = Image.fromarray(np.clip(buf, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Continuous vertical scanhead cursor
    if t_local >= ch["sweep_off"] and t_trial < T_MAX - 0.005:
        draw.line([(scan_x, 166), (scan_x, RASTER_Y1)], fill=rgba(r_col, 0.72), width=1)
        draw.line([(scan_x, PSTH_Y0), (scan_x, PSTH_Y1)], fill=rgba(r_col, 0.85), width=2)
        draw.ellipse([scan_x - 4.5, dot_y - 4.5, scan_x + 4.5, dot_y + 4.5], fill=C_TEXT, outline=r_col, width=2)

    # Chapter 2 curved conditioning transfer arrow (R -> CS)
    if cid == 1:
        arr_a = 0.92 if t_local < 1.50 else 0.34
        arr_p = shift_u if t_local < 1.50 else 1.0
        p0 = (rew_x + 22, PSTH_Y0 + 36)
        p1 = ((cue_x + rew_x) * 0.5 + 14, PSTH_Y0 - 6)
        p2 = (cue_x + 28, PSTH_Y0 + 36)
        draw_bezier_arrow(draw, p0, p1, p2, arr_p, rgba(C_TEAL, arr_a), width=2 if t_local >= 1.5 else 3, dashed=True, head=8.5)
        if t_local < 1.85:
            ba = smoothstep(0.16, 0.40, t_local) * (1.0 - smoothstep(1.38, 1.85, t_local))
            mx = (cue_x + rew_x) * 0.5 + 14
            safe_rrect(draw, (mx - 122, PSTH_Y0 + 18, mx + 122, PSTH_Y0 + 44), 8, fill=rgba(C_CARD, 0.95 * ba), outline=rgba(C_TEAL, 0.80 * ba))
            draw_text_center(draw, mx, PSTH_Y0 + 31, "LEARNED: SPIKE SHIFTS TO CUE", fb.get("mono_bold", 10.5), mix_col(C_CARD, C_TEAL, ba))
        elif t_trial >= T_REWARD + 0.10:
            fa = smoothstep(T_REWARD + 0.10, T_REWARD + 0.35, t_trial)
            draw.text((rew_x + 36, PSTH_Y0 + 26), "old burst", font=fb.get("mono_reg", 9), fill=mix_col(C_RECESS, C_TEAL, 0.52 * fa))

    # Data-viz callout badges (verified zero curve/label collision)
    def draw_callout(bx0, by0, bx1, by1, target, heading, body, col, alpha):
        if alpha <= 0.02:
            return
        dy = (1.0 - alpha) * 6.0
        safe_rrect(draw, (bx0, by0 + dy, bx1, by1 + dy), 8, fill=rgba((14, 21, 34), 0.94 * alpha), outline=rgba(col, 0.78 * alpha), width=1)
        safe_rrect(draw, (bx0, by0 + dy, bx0 + 4, by1 + dy), 2, fill=rgba(col, alpha))
        tx, ty = target
        anchor_x = bx0 if tx < bx0 else (bx1 if tx > bx1 else tx)
        anchor_y = by1 + dy if ty > by1 + dy else (by0 + dy if ty < by0 + dy else (by0 + by1) * 0.5 + dy)
        draw.line([(anchor_x, anchor_y), (tx, ty)], fill=rgba(col, 0.72 * alpha), width=1)
        draw.ellipse([tx - 3, ty - 3, tx + 3, ty + 3], fill=rgba(col, alpha))
        draw.text((bx0 + 12, by0 + 7 + dy), heading, font=fb.get("mono_bold", 10.5), fill=mix_col(C_RECESS, col, alpha))
        draw.text((bx0 + 12, by0 + 23 + dy), body, font=fb.get("sans_reg", 11.5), fill=mix_col(C_RECESS, C_TEXT, alpha))

    if cid == 0:
        ca = ease_out_cubic((t_trial - (T_REWARD + 0.14)) / 0.24)
        pk_x, pk_y = t_to_x(T_REWARD + 0.12), hz_to_y(24.6)
        draw_callout(1008, 472, 1192, 517, (pk_x, pk_y), "SURPRISE BURST", "\u03b4 = +1.0 \u00b7 ~25 Hz peak", C_TEAL, ca)
    elif cid == 1:
        ca1 = ease_out_cubic((t_trial - (T_CUE + 0.14)) / 0.24)
        pk_x, pk_y = t_to_x(T_CUE + 0.12), hz_to_y(23.2)
        draw_callout(712, 472, 898, 517, (pk_x, pk_y), "SPIKE AT CUE", "Predicts upcoming R", C_TEAL, ca1)
        ca2 = ease_out_cubic((t_trial - (T_REWARD + 0.12)) / 0.24)
        draw_callout(988, 516, 1192, 561, (t_to_x(T_REWARD + 0.12), hz_to_y(BASELINE_HZ)), "NO SURPRISE", "\u03b4 = 0 \u00b7 stays at 5 Hz", C_SLATE, ca2)
    elif cid == 2:
        ca1 = ease_out_cubic((t_trial - (T_CUE + 0.14)) / 0.24)
        pk_x, pk_y = t_to_x(T_CUE + 0.12), hz_to_y(23.2)
        draw_callout(712, 472, 892, 517, (pk_x, pk_y), "SPIKE AT CUE", "Expects reward (R)", C_TEAL, ca1)
        ca2 = ease_out_cubic((t_trial - (T_REWARD + 0.20)) / 0.24)
        draw_callout(988, 496, 1192, 541, (t_to_x(T_REWARD + 0.32), hz_to_y(0.4)), "OMISSION DIP", "\u03b4 = \u22121 \u00b7 below baseline", C_CORAL, ca2)

    draw_footer(draw, fb, t_vid)
    return np.asarray(img, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Scene 4: Iconic Stacked 3-Row Schultz Summary Triptych (28.0 – 32.0 s)
# ---------------------------------------------------------------------------
def render_summary(bg_base, fb, neural_data, t_vid):
    t_local = clamp(t_vid - SUMMARY_START, 0.0, DURATION - SUMMARY_START)
    img = Image.fromarray(bg_base.astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Header
    a_h = ease_out_cubic(t_local / 0.45)
    draw.text((56, 22), "SUMMARY  \u00b7  WOLFRAM SCHULTZ ET AL. (1997)", font=fb.get("mono_bold", 11), fill=mix_col(C_BG, C_CYAN, a_h))
    draw.text((56, 41), "Three Responses, One Rule", font=fb.get("sans_bold", 31), fill=mix_col(C_BG, C_TEXT, a_h))
    safe_rrect(draw, (866, 38, 1224, 76), 10, fill=C_CARD, outline=C_BORDER)
    draw_text_center(draw, 1045, 57, "\u03b4  =  ACTUAL  \u2212  EXPECTED", fb.get("mono_bold", 13.5), C_TEAL)

    px0, px1 = 436, 1196
    cue_x = t_to_x(T_CUE, px0, px1)
    rew_x = t_to_x(T_REWARD, px0, px1)

    # Column header pills aligned over continuous vertical dashed guidelines
    safe_rrect(draw, (cue_x - 38, 90, cue_x + 38, 111), 6, fill=rgba(C_BLUE, 0.20), outline=rgba(C_BLUE, 0.72))
    draw_text_center(draw, cue_x, 100.5, "CUE (CS)", fb.get("mono_bold", 9.5), C_BLUE)
    safe_rrect(draw, (rew_x - 44, 90, rew_x + 44, 111), 6, fill=rgba(C_GOLD, 0.20), outline=rgba(C_GOLD, 0.72))
    draw_text_center(draw, rew_x, 100.5, "REWARD (R)", fb.get("mono_bold", 9.5), C_GOLD)

    row_tops = (120, 282, 444)
    row_h = 144

    for i, ch in enumerate(CHAPTERS):
        ra = ease_out_cubic((t_local - i * 0.14) / 0.48)
        if ra <= 0.01:
            continue
        ry = row_tops[i] + (1.0 - ra) * 14.0
        acc = ch["accent"]
        draw_card(draw, (56, ry, 1224, ry + row_h), radius=12)
        safe_rrect(draw, (56, ry, 62, ry + row_h), 3, fill=rgba(acc, ra))

        # Left text & mini bar summary
        safe_rrect(draw, (78, ry + 18, 108, ry + 41), 6, fill=rgba(acc, 0.18), outline=rgba(acc, 0.65))
        draw_text_center(draw, 93, ry + 29.5, ch["code"], fb.get("mono_bold", 11), acc)
        draw.text((118, ry + 17), ch["short"], font=fb.get("sans_bold", 19), fill=C_TEXT)
        draw.text((78, ry + 48), ch["tagline"], font=fb.get("sans_reg", 12.5), fill=C_SUB)

        # Mini horizontal Expected / Actual bars
        for label, val, col, yy in (("E[R]", ch["exp_final"], C_VIOLET, ry + 82), ("R", ch["act_final"], C_GOLD, ry + 107)):
            draw.text((78, yy - 5), label, font=fb.get("mono_bold", 10), fill=C_MUTED)
            bx0, bx1 = 122, 256
            safe_rrect(draw, (bx0, yy - 4, bx1, yy + 7), 3, fill=C_RECESS, outline=C_GRID)
            if val > 0:
                safe_rrect(draw, (bx0, yy - 4, bx0 + (bx1 - bx0) * val * ra, yy + 7), 3, fill=col)
            elif i == 2 and label == "R":
                draw_dashed_hline(draw, bx0 + 2, bx1 - 2, yy + 1.5, rgba(C_CORAL, 0.6), dash=4, gap=4)

        # Compact delta badge
        dcol = C_TEAL if i == 0 else (C_SLATE if i == 1 else C_CORAL)
        safe_rrect(draw, (280, ry + 73, 404, ry + 122), 9, fill=rgba(dcol, 0.13), outline=rgba(dcol, 0.62))
        draw_text_center(draw, 342, ry + 89, "ERROR AT R", fb.get("mono_reg", 8.5), C_MUTED)
        draw_text_center(draw, 342, ry + 107, f"\u03b4 = {ch['delta_short']}", fb.get("mono_bold", 17), dcol)

        # Plot recess on right (mini raster + mini PSTH)
        mr_y0, mr_y1 = int(round(ry + 14)), int(round(ry + 58))
        mp_y0, mp_y1 = int(round(ry + 64)), int(round(ry + 130))
        safe_rrect(draw, (px0, mr_y0, px1, mr_y1), 4, fill=C_RECESS, outline=C_GRID)
        safe_rrect(draw, (px0, mp_y0, px1, mp_y1), 4, fill=C_RECESS, outline=C_GRID)

        if i == 2:
            ox0, ox1 = t_to_x(T_REWARD + 0.07, px0, px1), t_to_x(T_REWARD + 0.54, px0, px1)
            draw.rectangle([ox0, mr_y0 + 1, ox1, mr_y1 - 1], fill=rgba(C_CORAL, 0.16))

        # 8 representative raster trials
        nd = neural_data[i]
        step = (mr_y1 - mr_y0 - 8) / 7.0
        for k in range(8):
            sy = mr_y0 + 4 + k * step
            for st in nd["trials"][k * 2]:
                sx = t_to_x(st, px0, px1)
                is_b = (i == 0 and T_REWARD + 0.04 <= st <= T_REWARD + 0.34) or (i in (1, 2) and T_CUE + 0.04 <= st <= T_CUE + 0.34)
                draw.line([(sx, sy - 2.2), (sx, sy + 2.2)], fill=C_TEAL if is_b else (112, 192, 238), width=2 if is_b else 1)

        # Baseline dashed line in mini PSTH (5 Hz mapped clearly above 0 Hz)
        by_base = hz_to_y(BASELINE_HZ, mp_y0, mp_y1, y_max=25.5)
        draw_dashed_hline(draw, px0 + 1, px1 - 1, by_base, rgba(C_BASE_LINE, 0.55), dash=5, gap=5)

    # Vectorized mini PSTH curves
    buf = np.asarray(img, dtype=np.float32)
    for i in range(3):
        ra = ease_out_cubic((t_local - i * 0.14) / 0.48)
        if ra <= 0.01:
            continue
        ry = row_tops[i] + (1.0 - ra) * 14.0
        mp_y0, mp_y1 = int(round(ry + 64)), int(round(ry + 130))
        nd = neural_data[i]
        t_rev = T_MIN + ease_out_cubic((t_local - 0.10 - i * 0.16) / 0.85) * (T_SPAN + 0.2)
        draw_psth_buf(
            buf, px0, mp_y0, px1, mp_y1,
            nd["t_grid"], nd["true_curve"],
            y_max=25.5, baseline_hz=BASELINE_HZ, t_scan=t_rev,
            line_hw=1.45, glow_sig=4.2, ghost_preview=0.05,
        )

    img = Image.fromarray(np.clip(buf, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Continuous vertical Cue & Reward alignment guides across all 3 rows
    draw_dashed_vline(draw, cue_x, 112, 594, rgba(C_BLUE, 0.48), dash=5, gap=5)
    draw_dashed_vline(draw, rew_x, 112, 594, rgba(C_GOLD, 0.48), dash=5, gap=5)

    # Small inline row outcome tags on right of each PSTH
    tags = [
        (0, rew_x + 56, 198, "BURST AT REWARD", C_TEAL),
        (1, cue_x + 54, 360, "MOVED TO CUE", C_TEAL),
        (1, rew_x + 42, 376, "ZERO EXTRA SPIKE", C_SLATE),
        (2, rew_x + 48, 524, "DIP BELOW BASELINE", C_CORAL),
    ]
    a_tags = ease_out_cubic((t_local - 0.80) / 0.45)
    if a_tags > 0.02:
        for _, tx, ty, txt, col in tags:
            draw.text((tx, ty), txt, font=fb.get("mono_bold", 9.5), fill=mix_col(C_RECESS, col, a_tags))

    # Glowing shift arrow connecting Row 0 reward burst -> Row 1 cue burst
    arr_u = ease_in_out_cubic((t_local - 0.72) / 0.88)
    if arr_u > 0.02:
        p0 = (rew_x + 20, 200)
        p1 = ((cue_x + rew_x) * 0.5 + 16, 273)
        p2 = (cue_x + 34, 344)
        draw_bezier_arrow(draw, p0, p1, p2, arr_u, C_TEAL, width=3, dashed=False, head=9.5)
        if arr_u > 0.45:
            pa = smoothstep(0.45, 0.75, arr_u)
            mx, my = (cue_x + rew_x) * 0.5 + 10, 273
            safe_rrect(draw, (mx - 76, my - 11, mx + 76, my + 11), 6, fill=rgba(C_BG, 0.96 * pa), outline=rgba(C_TEAL, 0.85 * pa))
            draw_text_center(draw, mx, my, "spike shifts to cue", fb.get("mono_bold", 9.5), mix_col(C_BG, C_TEAL, pa))

    # Bottom takeaway editorial banner
    a_ban = ease_out_cubic((t_local - 0.95) / 0.55)
    if a_ban > 0.01:
        safe_rrect(draw, (56, 610, 1224, 659), 11, fill=rgba((18, 29, 44), a_ban), outline=rgba(C_TEAL, 0.42 * a_ban))
        f_reg = fb.get("sans_med", 19.5)
        f_bld = fb.get("sans_bold", 20.5)
        s1, s2 = "Dopamine doesn't fire for the reward \u2014 it fires for the ", "surprise."
        w1 = text_box(draw, s1, f_reg)[0]
        w2 = text_box(draw, s2, f_bld)[0]
        sx = W * 0.5 - (w1 + w2) * 0.5
        cy = 634.5
        _, _, _, t1, _, b1 = text_box(draw, s1, f_reg)
        _, _, _, t2, _, b2 = text_box(draw, s2, f_bld)
        draw.text((sx, cy - 0.5 * (t1 + b1)), s1, font=f_reg, fill=mix_col(C_BG, C_TEXT, a_ban))
        draw.text((sx + w1, cy - 0.5 * (t2 + b2)), s2, font=f_bld, fill=mix_col(C_BG, C_TEAL, a_ban))

    draw_footer(draw, fb, t_vid)
    return np.asarray(img, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Master Frame Router (Smooth Crossfades + Outro Fade)
# ---------------------------------------------------------------------------
def render_frame(bg_base, fb, neural_data, frame_idx):
    t = frame_idx / float(FPS)

    # Determine scene & crossfade blending
    if t < INTRO_END - XFADE:
        out = render_intro(bg_base, fb, neural_data, t)
    elif t < INTRO_END:
        p = ease_in_out_cubic((t - (INTRO_END - XFADE)) / XFADE)
        f_a = render_intro(bg_base, fb, neural_data, t).astype(np.float32)
        f_b = render_chapter(bg_base, fb, neural_data, CHAPTERS[0], CHAPTERS[0]["start"]).astype(np.float32)
        out = np.clip(f_a * (1.0 - p) + f_b * p, 0, 255).astype(np.uint8)
    elif t < CHAPTERS[0]["end"] - XFADE:
        out = render_chapter(bg_base, fb, neural_data, CHAPTERS[0], t)
    elif t < CHAPTERS[0]["end"]:
        p = ease_in_out_cubic((t - (CHAPTERS[0]["end"] - XFADE)) / XFADE)
        f_a = render_chapter(bg_base, fb, neural_data, CHAPTERS[0], t).astype(np.float32)
        f_b = render_chapter(bg_base, fb, neural_data, CHAPTERS[1], CHAPTERS[1]["start"]).astype(np.float32)
        out = np.clip(f_a * (1.0 - p) + f_b * p, 0, 255).astype(np.uint8)
    elif t < CHAPTERS[1]["end"] - XFADE:
        out = render_chapter(bg_base, fb, neural_data, CHAPTERS[1], t)
    elif t < CHAPTERS[1]["end"]:
        p = ease_in_out_cubic((t - (CHAPTERS[1]["end"] - XFADE)) / XFADE)
        f_a = render_chapter(bg_base, fb, neural_data, CHAPTERS[1], t).astype(np.float32)
        f_b = render_chapter(bg_base, fb, neural_data, CHAPTERS[2], CHAPTERS[2]["start"]).astype(np.float32)
        out = np.clip(f_a * (1.0 - p) + f_b * p, 0, 255).astype(np.uint8)
    elif t < CHAPTERS[2]["end"] - XFADE:
        out = render_chapter(bg_base, fb, neural_data, CHAPTERS[2], t)
    elif t < CHAPTERS[2]["end"]:
        p = ease_in_out_cubic((t - (CHAPTERS[2]["end"] - XFADE)) / XFADE)
        f_a = render_chapter(bg_base, fb, neural_data, CHAPTERS[2], t).astype(np.float32)
        f_b = render_summary(bg_base, fb, neural_data, SUMMARY_START).astype(np.float32)
        out = np.clip(f_a * (1.0 - p) + f_b * p, 0, 255).astype(np.uint8)
    else:
        out = render_summary(bg_base, fb, neural_data, t)

    # Gentle intro fade-in (0.0–0.28s) and outro fade to deep slate (31.42–32.0s)
    if t < 0.28:
        a = ease_out_cubic(t / 0.28)
        bg_c = np.array(C_BG, dtype=np.float32)[None, None, :]
        out = np.clip(bg_c * (1.0 - a) + out.astype(np.float32) * a, 0, 255).astype(np.uint8)
    elif t > DURATION - 0.58:
        a = ease_in_out_cubic((DURATION - t) / 0.58)
        bg_c = np.array(C_BG, dtype=np.float32)[None, None, :]
        out = np.clip(bg_c * (1.0 - a) + out.astype(np.float32) * a, 0, 255).astype(np.uint8)

    return out


# ---------------------------------------------------------------------------
# Entry Point — Stream Raw RGB24 Frames Directly to FFmpeg stdin
# ---------------------------------------------------------------------------
def main():
    ffmpeg_bin = FFMPEG_DEFAULT if os.path.exists(FFMPEG_DEFAULT) else (shutil.which("ffmpeg") or FFMPEG_DEFAULT)
    if not os.path.exists(ffmpeg_bin):
        sys.exit(f"ffmpeg not found at {ffmpeg_bin}")

    out_path = Path(__file__).resolve().parent / "output.mp4"
    fb = FontBook()
    bg_base = make_background()
    neural_data = build_neural_data()

    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    wav_path = Path(tmp_wav.name)
    tmp_wav.close()

    try:
        print("Synthesizing synchronized neural pulse & synth audio...", flush=True)
        synthesize_audio(neural_data, wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-nostats",
            "-loglevel", "error",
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
            "-movflags", "+faststart",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SR),
            "-ac", "2",
            "-shortest",
            str(out_path),
        ]

        print(f"Rendering {TOTAL_FRAMES} frames ({W}x{H} @ {FPS} fps) -> {out_path}", flush=True)
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for fi in range(TOTAL_FRAMES):
                frame = render_frame(bg_base, fb, neural_data, fi)
                proc.stdin.write(np.ascontiguousarray(frame, dtype=np.uint8).tobytes())
                if (fi + 1) % 120 == 0 or fi + 1 == TOTAL_FRAMES:
                    pct = 100.0 * (fi + 1) / TOTAL_FRAMES
                    print(f"  frame {fi + 1:3d}/{TOTAL_FRAMES} ({pct:5.1f}%)", flush=True)
        finally:
            proc.stdin.close()

        stderr_bytes = proc.stderr.read() if proc.stderr is not None else b""
        ret = proc.wait()
        if ret != 0:
            err_msg = stderr_bytes.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg exited with code {ret}: {err_msg}")

        size_mb = out_path.stat().st_size / (1024.0 * 1024.0)
        print(f"Done: {out_path} ({size_mb:.2f} MB)", flush=True)
    finally:
        if wav_path.exists():
            wav_path.unlink()


if __name__ == "__main__":
    main()
