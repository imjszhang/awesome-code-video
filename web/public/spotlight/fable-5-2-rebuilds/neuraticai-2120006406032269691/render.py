#!/usr/bin/env python3
"""Scenic 24-second animated travelogue along Visakhapatnam Beach Road.

Sweeps smoothly northbound past Dolphin's Nose, Ramakrishna (RK) Beach,
INS Kursura Submarine Museum, Kailasagiri Hilltop Overlook, Tenneti Park,
and Rushikonda Beach Cove with the turquoise Bay of Bengal continuously in
view, warm stereo coastal acoustic guitar music, and subtle ocean surf.

Writes `output.mp4` beside this script by piping raw RGB24 frames directly
into `/opt/homebrew/bin/ffmpeg` (no temporary PNG files).
"""

import math
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FPS = 24
DURATION = 24.0
TOTAL_FRAMES = int(FPS * DURATION)  # 576
SAMPLE_RATE = 44100

HORIZON_Y = 306
SEA_BOT = 548
SEA_H = SEA_BOT - HORIZON_Y  # 242
SEAWALL_Y = 544
ROAD_Y = 584

FONT_PATH = "/System/Library/Fonts/HelveticaNeue.ttc"
FFMPEG_BIN = "/opt/homebrew/bin/ffmpeg"

STOPS = [
    {
        "num": "01",
        "name": "Dolphin's Nose",
        "short": "Dolphin's Nose",
        "km": 0.0,
        "coords": "17.67°N  83.29°E",
        "tagline": "Basalt headland & coastal lighthouse over the port channel",
        "wx": 1050.0,
        "cam_x": 400.0,
        "t_center": 2.2,
        "t_in": 2.25,
        "t_out": 4.30,
        "accent": (235, 96, 74),
    },
    {
        "num": "02",
        "name": "Ramakrishna Beach",
        "short": "RK Beach",
        "km": 6.5,
        "coords": "17.71°N  83.32°E",
        "tagline": "Victory at Sea memorial, promenade & painted fishing boats",
        "wx": 2400.0,
        "cam_x": 1760.0,
        "t_center": 6.1,
        "t_in": 4.80,
        "t_out": 7.50,
        "accent": (46, 198, 204),
    },
    {
        "num": "03",
        "name": "INS Kursura Museum",
        "short": "INS Kursura",
        "km": 7.8,
        "coords": "17.72°N  83.33°E",
        "tagline": "Historic Kalvari-class submarine S20 preserved on the sands",
        "wx": 3760.0,
        "cam_x": 3120.0,
        "t_center": 9.9,
        "t_in": 8.35,
        "t_out": 11.40,
        "accent": (244, 184, 72),
    },
    {
        "num": "04",
        "name": "Kailasagiri Overlook",
        "short": "Kailasagiri",
        "km": 12.5,
        "coords": "17.75°N  83.34°E",
        "tagline": "Emerald hilltop park, aerial ropeway & panoramic bay views",
        "wx": 5140.0,
        "cam_x": 4500.0,
        "t_center": 13.8,
        "t_in": 12.25,
        "t_out": 15.30,
        "accent": (94, 204, 126),
    },
    {
        "num": "05",
        "name": "Tenneti Park",
        "short": "Tenneti Park",
        "km": 14.2,
        "coords": "17.75°N  83.35°E",
        "tagline": "Cliffside sea-view terraces, Gulmohar blooms & surf boulders",
        "wx": 6500.0,
        "cam_x": 5860.0,
        "t_center": 17.7,
        "t_in": 16.15,
        "t_out": 19.15,
        "accent": (246, 118, 86),
    },
    {
        "num": "06",
        "name": "Rushikonda Beach",
        "short": "Rushikonda",
        "km": 21.5,
        "coords": "17.78°N  83.39°E",
        "tagline": "Blue Flag golden horseshoe cove framed by twin green hills",
        "wx": 7880.0,
        "cam_x": 7240.0,
        "t_center": 21.8,
        "t_in": 19.85,
        "t_out": 22.10,
        "accent": (255, 178, 82),
    },
]

# Monotonic C1 cubic Hermite camera knots: (time_s, cam_x, velocity_px_per_s)
CAM_KNOTS = [
    (0.0, 140.0, 96.0),
    (2.2, 400.0, 115.0),
    (6.1, 1760.0, 115.0),
    (9.9, 3120.0, 115.0),
    (13.8, 4500.0, 115.0),
    (17.7, 5860.0, 115.0),
    (21.8, 7240.0, 115.0),
    (24.0, 7460.0, 48.0),
]

# Time-of-day color grading keyframes (morning -> azure noon -> warm afternoon -> golden sunset)
PAL_KEYS = [
    (
        0.0,
        {
            "sky_top": (34, 122, 204),
            "sky_mid": (102, 184, 232),
            "sky_hor": (226, 240, 236),
            "sun_col": (255, 248, 224),
            "glow_col": (255, 224, 166),
            "glit_col": (255, 248, 224),
            "sea_far": (20, 120, 162),
            "sea_mid": (16, 160, 180),
            "sea_low": (66, 208, 196),
            "sand_dry": (236, 208, 158),
            "sand_wet": (176, 150, 114),
            "cloud_lit": (255, 252, 245),
            "cloud_shd": (178, 206, 224),
            "foam": (248, 253, 253),
            "ridge": (122, 168, 188),
            "sun_x": 965.0,
            "sun_y": 148.0,
            "warm": 0.14,
            "lamp": 0.0,
        },
    ),
    (
        8.5,
        {
            "sky_top": (20, 106, 198),
            "sky_mid": (74, 174, 236),
            "sky_hor": (196, 236, 244),
            "sun_col": (255, 254, 242),
            "glow_col": (255, 244, 208),
            "glit_col": (255, 253, 240),
            "sea_far": (12, 108, 158),
            "sea_mid": (12, 168, 186),
            "sea_low": (56, 216, 200),
            "sand_dry": (242, 214, 162),
            "sand_wet": (182, 154, 112),
            "cloud_lit": (255, 255, 254),
            "cloud_shd": (166, 204, 228),
            "foam": (250, 254, 255),
            "ridge": (106, 164, 188),
            "sun_x": 910.0,
            "sun_y": 116.0,
            "warm": 0.0,
            "lamp": 0.0,
        },
    ),
    (
        16.5,
        {
            "sky_top": (32, 110, 186),
            "sky_mid": (110, 174, 216),
            "sky_hor": (248, 222, 190),
            "sun_col": (255, 240, 200),
            "glow_col": (255, 200, 132),
            "glit_col": (255, 236, 184),
            "sea_far": (18, 106, 148),
            "sea_mid": (18, 156, 170),
            "sea_low": (72, 202, 186),
            "sand_dry": (236, 196, 142),
            "sand_wet": (174, 138, 98),
            "cloud_lit": (255, 242, 220),
            "cloud_shd": (168, 184, 202),
            "foam": (252, 246, 236),
            "ridge": (118, 152, 168),
            "sun_x": 858.0,
            "sun_y": 170.0,
            "warm": 0.42,
            "lamp": 0.24,
        },
    ),
    (
        24.0,
        {
            "sky_top": (32, 68, 132),
            "sky_mid": (162, 124, 152),
            "sky_hor": (254, 178, 108),
            "sun_col": (255, 232, 166),
            "glow_col": (255, 144, 68),
            "glit_col": (255, 208, 122),
            "sea_far": (26, 94, 128),
            "sea_mid": (20, 136, 148),
            "sea_low": (68, 176, 160),
            "sand_dry": (224, 164, 110),
            "sand_wet": (154, 106, 74),
            "cloud_lit": (255, 202, 136),
            "cloud_shd": (122, 98, 126),
            "foam": (254, 230, 200),
            "ridge": (106, 108, 128),
            "sun_x": 792.0,
            "sun_y": 252.0,
            "warm": 1.0,
            "lamp": 0.94,
        },
    ),
]

# Curated coconut palm positions leaving crisp clear windows around every stop
PALM_SPECS = [
    # (world_x, scale, lean_dir, phase)
    (175, 1.05, 0.22, 0.2),
    (295, 0.88, -0.18, 1.4),
    (440, 1.12, 0.26, 2.7),
    (560, 0.82, -0.14, 0.9),
    (1405, 0.96, 0.20, 1.8),
    (1525, 1.14, -0.22, 3.1),
    (1655, 0.88, 0.24, 0.6),
    (1790, 1.08, 0.16, 2.1),
    (1930, 0.94, -0.20, 4.0),
    (2110, 0.78, -0.16, 1.2),
    (2795, 0.92, 0.22, 2.5),
    (2910, 1.12, -0.18, 3.8),
    (3040, 0.86, 0.26, 0.4),
    (3175, 1.06, -0.14, 1.9),
    (3290, 0.84, 0.18, 3.2),
    (4160, 0.92, 0.24, 0.8),
    (4290, 1.14, -0.20, 2.2),
    (4425, 0.88, 0.18, 3.6),
    (4560, 1.04, -0.22, 1.1),
    (5565, 0.88, 0.22, 2.8),
    (5685, 1.10, -0.18, 0.5),
    (5820, 0.94, 0.24, 1.7),
    (5955, 1.12, -0.16, 3.3),
    (6080, 0.84, 0.20, 4.4),
    (6895, 0.92, 0.22, 1.0),
    (7025, 1.12, -0.20, 2.6),
    (7165, 0.88, 0.24, 3.9),
    (7290, 1.02, -0.15, 0.3),
    (8235, 0.96, 0.22, 1.5),
    (8365, 1.14, -0.18, 2.9),
    (8505, 0.90, 0.25, 4.1),
    (8650, 1.06, -0.20, 0.7),
]

# Vehicles on Indian left-hand Beach Road: near lane northbound (+), far lane southbound (-)
VEHICLES = [
    {"kind": "scooter", "wx0": 340.0, "speed": 175.0, "lane": 1, "col": (46, 178, 176)},
    {"kind": "car", "wx0": 1520.0, "speed": -155.0, "lane": 0, "col": (238, 240, 242)},
    {"kind": "auto", "wx0": 1460.0, "speed": 165.0, "lane": 1, "col": (244, 196, 36)},
    {"kind": "car", "wx0": 2660.0, "speed": 210.0, "lane": 1, "col": (222, 92, 76)},
    {"kind": "scooter", "wx0": 4200.0, "speed": -145.0, "lane": 0, "col": (244, 132, 98)},
    {"kind": "car", "wx0": 4680.0, "speed": 195.0, "lane": 1, "col": (236, 240, 244)},
    {"kind": "auto", "wx0": 6850.0, "speed": -150.0, "lane": 0, "col": (246, 198, 42)},
    {"kind": "scooter", "wx0": 5180.0, "speed": 182.0, "lane": 1, "col": (66, 170, 212)},
    {"kind": "car", "wx0": 8900.0, "speed": -165.0, "lane": 0, "col": (212, 220, 226)},
    {"kind": "auto", "wx0": 6260.0, "speed": 162.0, "lane": 1, "col": (244, 196, 38)},
]

# Pre-seeded clouds (parallax_x, y, scale, drift_speed, layer)
CLOUDS = [
    (110, 92, 1.15, 7.0, 0),
    (430, 128, 0.90, 5.5, 0),
    (770, 78, 1.25, 8.0, 1),
    (1120, 146, 0.82, 6.2, 0),
    (1440, 96, 1.10, 7.5, 1),
    (1790, 122, 0.95, 5.8, 0),
    (2130, 82, 1.22, 8.4, 1),
    (2460, 138, 0.88, 6.4, 0),
    (2810, 102, 1.12, 7.2, 1),
]

# Coastal seagulls (world_x0, y0, speed, amp, freq, phase, scale)
SEAGULLS = [
    (660, 128, 42, 6.0, 4.8, 0.2, 1.0),
    (705, 142, 40, 5.0, 5.2, 1.5, 0.82),
    (1320, 178, -28, 4.5, 4.4, 2.3, 0.78),
    (1980, 118, 36, 5.5, 4.9, 0.8, 0.95),
    (2030, 132, 34, 4.8, 5.1, 2.1, 0.76),
    (2720, 164, 30, 5.2, 4.6, 3.1, 0.88),
    (3480, 134, 38, 5.8, 5.0, 1.0, 0.92),
    (4190, 152, -24, 4.2, 4.5, 2.7, 0.80),
    (4820, 98, 34, 5.0, 4.8, 0.4, 0.86),
    (5590, 126, 40, 5.6, 5.3, 1.9, 0.96),
    (5635, 140, 38, 4.6, 4.7, 3.4, 0.78),
    (6420, 148, 32, 5.2, 5.0, 0.9, 0.90),
    (7180, 132, 36, 5.8, 4.6, 2.2, 0.96),
    (7235, 146, 35, 4.8, 5.1, 3.6, 0.78),
    (7760, 166, 28, 4.4, 4.5, 1.4, 0.84),
]


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0, e1, x):
    if e1 <= e0:
        return 1.0 if x >= e1 else 0.0
    u = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def pulse_window(t, t0, t1, fade=0.38):
    if t <= t0 or t >= t1:
        return 0.0
    return smoothstep(t0, t0 + fade, t) * (1.0 - smoothstep(t1 - fade, t1, t))


def rgb_i(c):
    return (
        int(clamp(round(c[0]), 0, 255)),
        int(clamp(round(c[1]), 0, 255)),
        int(clamp(round(c[2]), 0, 255)),
    )


def rgba_i(c, a=255):
    return (
        int(clamp(round(c[0]), 0, 255)),
        int(clamp(round(c[1]), 0, 255)),
        int(clamp(round(c[2]), 0, 255)),
        int(clamp(round(a), 0, 255)),
    )


def mix_c(c0, c1, u):
    u = clamp(u, 0.0, 1.0)
    return (
        int(clamp(round(c0[0] + (c1[0] - c0[0]) * u), 0, 255)),
        int(clamp(round(c0[1] + (c1[1] - c0[1]) * u), 0, 255)),
        int(clamp(round(c0[2] + (c1[2] - c0[2]) * u), 0, 255)),
    )


def warm_tint(c, warm, target=(255, 186, 118), amt=0.22):
    return mix_c(c, target, warm * amt)


def camera_x(t):
    if t <= CAM_KNOTS[0][0]:
        return CAM_KNOTS[0][1]
    if t >= CAM_KNOTS[-1][0]:
        return CAM_KNOTS[-1][1]
    for i in range(len(CAM_KNOTS) - 1):
        t0, x0, v0 = CAM_KNOTS[i]
        t1, x1, v1 = CAM_KNOTS[i + 1]
        if t <= t1:
            dt = t1 - t0
            u = (t - t0) / dt
            u2 = u * u
            u3 = u2 * u
            h00 = 2.0 * u3 - 3.0 * u2 + 1.0
            h10 = u3 - 2.0 * u2 + u
            h01 = -2.0 * u3 + 3.0 * u2
            h11 = u3 - u2
            return h00 * x0 + h10 * dt * v0 + h01 * x1 + h11 * dt * v1
    return CAM_KNOTS[-1][1]


def palette_at(t):
    t = clamp(t, 0.0, DURATION)
    for i in range(len(PAL_KEYS) - 1):
        t0, p0 = PAL_KEYS[i]
        t1, p1 = PAL_KEYS[i + 1]
        if t <= t1:
            u = smoothstep(t0, t1, t)
            out = {}
            for k in p0:
                v0, v1 = p0[k], p1[k]
                if isinstance(v0, tuple):
                    out[k] = np.array(
                        [v0[j] + (v1[j] - v0[j]) * u for j in range(3)],
                        dtype=np.float32,
                    )
                else:
                    out[k] = float(v0 + (v1 - v0) * u)
            return out
    last = PAL_KEYS[-1][1]
    return {
        k: (np.array(v, dtype=np.float32) if isinstance(v, tuple) else float(v))
        for k, v in last.items()
    }


def shore_y(wx):
    """Smooth continuous shoreline Y across the entire 8900px coastal stretch."""
    y = np.full_like(wx, 468.0, dtype=np.float32)
    bumps = (
        (1050.0, 420.0, 26.0),   # Dolphin's Nose: rocky surf laps close
        (2400.0, 520.0, -34.0),  # RK Beach: wide golden sand
        (3760.0, 500.0, -36.0),  # INS Kursura: broad sand plaza
        (5140.0, 500.0, 12.0),   # Kailasagiri: generous bay water in front
        (6500.0, 430.0, 28.0),   # Tenneti Park: waves surge into boulders
        (7880.0, 490.0, -30.0),  # Rushikonda: wide golden horseshoe cove
    )
    for cx_b, sig, amp in bumps:
        y += amp * np.exp(-((wx - cx_b) / sig) ** 2)
    y += 5.5 * np.sin(wx * 0.0041) + 3.0 * np.cos(wx * 0.0093)
    return np.clip(y, 424.0, 514.0)


def load_fonts():
    """Inspect HelveticaNeue.ttc face names so exact weights load reliably."""
    indices = {"regular": 0, "medium": 0, "bold": 0, "light": 0}
    font_file = FONT_PATH
    if os.path.exists(font_file):
        found = {}
        for idx in range(16):
            try:
                f = ImageFont.truetype(font_file, 20, index=idx)
                _, style = f.getname()
                found[style.lower()] = idx
            except Exception:
                break
        indices["regular"] = found.get("regular", 0)
        indices["medium"] = found.get("medium", indices["regular"])
        indices["bold"] = found.get(
            "bold", found.get("condensed bold", indices["medium"])
        )
        indices["light"] = found.get("light", indices["regular"])

    def make(weight, size):
        if os.path.exists(font_file):
            try:
                return ImageFont.truetype(font_file, size, index=indices[weight])
            except Exception:
                try:
                    return ImageFont.truetype(font_file, size, index=0)
                except Exception:
                    pass
        for fallback in (
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
            if weight == "bold"
            else "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/SFNS.ttf",
        ):
            if os.path.exists(fallback):
                try:
                    return ImageFont.truetype(fallback, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    return {
        "hero": make("bold", 54),
        "hero_sub": make("light", 21),
        "eyebrow": make("medium", 13),
        "card_meta": make("medium", 12),
        "card_title": make("bold", 26),
        "card_tag": make("regular", 13),
        "rail": make("medium", 12),
        "rail_act": make("bold", 12),
        "odo": make("bold", 13),
        "odo_lbl": make("medium", 11),
        "sub_hull": make("bold", 25),
        "sign": make("bold", 11),
        "hill": make("bold", 17),
        "outro": make("bold", 42),
        "outro_sub": make("light", 19),
    }


def text_wh(draw, text, font):
    bx = draw.textbbox((0, 0), text, font=font)
    return bx[2] - bx[0], bx[3] - bx[1], bx[0], bx[1]


def draw_text_shadow(draw, pos, text, font, fill, shadow_a=120, dy=2):
    x, y = float(pos[0]), float(pos[1])
    if shadow_a > 0:
        draw.text((x, y + dy), text, font=font, fill=(6, 16, 28, int(shadow_a)))
    draw.text((x, y), text, font=font, fill=fill)


# ---------------------------------------------------------------------------
# Stereo Acoustic Guitar + Gentle Bay of Bengal Surf Synthesis
# ---------------------------------------------------------------------------

def midi_hz(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def synthesize_audio(wav_path):
    """Synthesize warm coastal fingerstyle acoustic guitar + gentle surf."""
    sr = SAMPLE_RATE
    n_tot = int(round(DURATION * sr))
    rng = np.random.default_rng(2026)
    mix = np.zeros((n_tot, 2), dtype=np.float32)

    def add_guitar_note(start_s, midi, dur_s, amp, pan=0.0, bright=1.0, nylon=False):
        i0 = int(round(start_s * sr))
        if i0 >= n_tot:
            return
        n = min(int(round(dur_s * sr)), n_tot - i0)
        if n <= 8:
            return
        t = np.arange(n, dtype=np.float32) / float(sr)
        f0 = midi_hz(midi)
        # Subtle initial string tension sag right after pluck
        phase_base = (
            2.0 * math.pi * f0 * (t + 0.0028 * 0.024 * (1.0 - np.exp(-t / 0.024)))
        )
        beta = 0.23 if nylon else 0.19
        base_dec = (1.05 if midi < 50 else 1.48) * (1.12 if nylon else 0.96)
        hi_dec = (0.72 if nylon else 0.44) / max(bright, 0.35)
        n_harm = 7 if nylon else 9
        sig = np.zeros(n, dtype=np.float32)
        for k in range(1, n_harm + 1):
            if f0 * k > 7800.0:
                break
            pluck_w = abs(math.sin(k * math.pi * beta))
            rolloff = (1.0 / (k ** (1.28 if nylon else 1.12))) * (0.38 + 0.62 * pluck_w)
            # Warm guitar body resonance around 195 Hz and 420 Hz
            fk = f0 * k
            body = (
                1.0
                + 0.35 * math.exp(-((fk - 195.0) / 70.0) ** 2)
                + 0.25 * math.exp(-((fk - 420.0) / 140.0) ** 2)
            )
            env_k = np.exp(-t * (base_dec + (k ** 1.52) * hi_dec))
            # Mild string inharmonicity
            inharm = 1.0 + 0.00018 * (k * k)
            sig += (rolloff * body) * env_k * np.sin(phase_base * (k * inharm))

        # Smooth fingertip attack + soft end release
        atk = 1.0 - np.exp(-t / (0.0065 if nylon else 0.0042))
        rel_n = min(int(0.06 * sr), n)
        sig *= atk
        if rel_n > 1:
            sig[-rel_n:] *= np.linspace(1.0, 0.0, rel_n, dtype=np.float32)

        # Tiny woody fingertip pluck transient (14 ms)
        pn = min(int(0.014 * sr), n)
        tp = t[:pn]
        p_noise = rng.standard_normal(pn).astype(np.float32)
        p_noise = np.convolve(p_noise, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
        sig[:pn] += 0.08 * amp * (1.0 / max(amp, 0.05)) * p_noise * np.exp(-tp / 0.0035) * (
            0.5 + 0.5 * np.sin(2.0 * math.pi * 240.0 * tp)
        )

        # Equal-power stereo panning
        ang = (clamp(pan, -1.0, 1.0) + 1.0) * (math.pi * 0.25)
        mix[i0 : i0 + n, 0] += sig * (amp * math.cos(ang))
        mix[i0 : i0 + n, 1] += sig * (amp * math.sin(ang))

    # 80 BPM: 8 full bars of 4/4 = exactly 24.000 seconds (3.0 s / bar, 0.375 s / 8th)
    beat = 0.75
    eighth = beat * 0.5

    # Warm G-major coastal chord progression across the 6 stops
    bars = [
        (0, 43, [50, 55, 59, 66, 62]),  # Bar 1: Gmaj7 (Dolphin's Nose)
        (1, 40, [47, 52, 54, 55, 62]),  # Bar 2: Em9
        (2, 48, [55, 59, 64, 67, 64]),  # Bar 3: Cmaj7 (RK Beach)
        (3, 38, [50, 57, 59, 64, 66]),  # Bar 4: D6add9 (INS Kursura)
        (4, 43, [50, 55, 59, 66, 67]),  # Bar 5: Gmaj7 (Kailasagiri)
        (5, 47, [54, 57, 62, 66, 62]),  # Bar 6: Bm7 (Tenneti Park)
    ]

    # Relaxed Travis-style coastal fingerpicking pattern (8th-note steps 0..7)
    pick_seq = [0, 2, 1, 3, 0, 4, 2, 1]
    pick_vel = [0.17, 0.13, 0.12, 0.15, 0.14, 0.15, 0.12, 0.11]

    for b_idx, bass, tones in bars:
        bt = b_idx * 3.0
        # Warm resonant acoustic bass root on beats 1 and 3
        add_guitar_note(bt + 0.0, bass, 2.2, 0.26, pan=-0.04, bright=0.62, nylon=True)
        add_guitar_note(bt + 1.5, bass + 7, 1.5, 0.16, pan=0.04, bright=0.58, nylon=True)
        # Soft brushed chord swell on beat 1
        for si, note in enumerate(tones[:4]):
            add_guitar_note(
                bt + 0.022 * si, note, 2.3, 0.085, pan=0.28 + si * 0.05, bright=0.82, nylon=True
            )
        # Flowing fingerpicked arpeggio slightly left of center
        for step in range(8):
            note = tones[pick_seq[step]]
            jitter = 0.008 if (step % 2 == 1) else 0.0
            add_guitar_note(
                bt + step * eighth + jitter,
                note,
                1.65,
                pick_vel[step],
                pan=-0.28 + 0.07 * (step % 3 - 1),
                bright=0.92,
                nylon=False,
            )

    # Bar 7 (18.0 - 21.0s): Cmaj7 -> D9 leading into Rushikonda golden hour
    bt7 = 18.0
    add_guitar_note(bt7, 48, 1.65, 0.25, pan=-0.04, bright=0.65, nylon=True)
    c7 = [55, 59, 64, 67]
    for step in range(4):
        add_guitar_note(bt7 + step * eighth, c7[step], 1.5, 0.15, pan=-0.26, bright=0.9)
    add_guitar_note(bt7 + 1.5, 50, 1.7, 0.26, pan=0.0, bright=0.66, nylon=True)
    d9 = [57, 60, 64, 66]
    for step in range(4):
        add_guitar_note(
            bt7 + 1.5 + step * eighth, d9[step], 1.7, 0.155, pan=-0.22 + step * 0.06, bright=0.92
        )

    # Bar 8 (21.0 - 24.0s): Lush rolled Gmaj9 sunset resolution
    bt8 = 21.0
    finale_chord = [43, 50, 55, 57, 59, 62, 66, 67, 71]
    for si, note in enumerate(finale_chord):
        add_guitar_note(
            bt8 + si * 0.048,
            note,
            3.0,
            0.16 if si == 0 else 0.115,
            pan=-0.34 + si * 0.085,
            bright=0.88,
            nylon=True,
        )
    # Delicate bell-like coastal harmonic echo
    for t_h, m_h, p_h in ((22.05, 74, 0.30), (22.45, 71, -0.24), (22.85, 67, 0.12)):
        add_guitar_note(t_h, m_h, 1.6, 0.095, pan=p_h, bright=0.72, nylon=True)

    # Lyrical nylon-string lead melody (start_s, midi, dur_s, amp)
    melody = [
        # Bar 1-2: Dolphin's Nose breezy motif
        (0.75, 71, 1.15, 0.16),
        (1.50, 74, 1.05, 0.18),
        (2.25, 71, 0.85, 0.15),
        (2.62, 69, 0.90, 0.14),
        (3.00, 67, 1.45, 0.17),
        (4.12, 66, 0.80, 0.13),
        (4.50, 67, 1.10, 0.16),
        (5.25, 71, 1.25, 0.17),
        # Bar 3-4: RK Beach & INS Kursura lift
        (6.00, 64, 0.95, 0.15),
        (6.75, 67, 0.95, 0.16),
        (7.50, 71, 1.05, 0.18),
        (8.25, 69, 0.80, 0.15),
        (8.62, 67, 0.90, 0.14),
        (9.00, 66, 1.20, 0.16),
        (9.75, 69, 1.10, 0.17),
        (10.50, 74, 1.75, 0.19),
        # Bar 5-6: Kailasagiri & Tenneti soaring phrase
        (12.37, 74, 0.90, 0.17),
        (12.75, 76, 1.15, 0.19),
        (13.50, 74, 0.95, 0.17),
        (14.25, 71, 0.95, 0.16),
        (14.62, 67, 1.00, 0.14),
        (15.00, 66, 1.10, 0.15),
        (15.75, 69, 1.00, 0.16),
        (16.50, 71, 1.05, 0.17),
        (17.25, 74, 1.20, 0.18),
        # Bar 7-8: Rushikonda golden sunset cadence
        (18.00, 76, 1.15, 0.19),
        (18.75, 74, 0.95, 0.17),
        (19.12, 71, 0.90, 0.15),
        (19.50, 69, 1.00, 0.16),
        (20.25, 67, 0.90, 0.15),
        (20.62, 69, 0.95, 0.15),
        (21.05, 71, 2.75, 0.18),
    ]
    for st, md, dr, am in melody:
        add_guitar_note(st, md, dr, am, pan=0.22, bright=1.05, nylon=True)

    # Warm breezy veranda stereo multi-tap reverb (vectorized slice accumulation)
    wet = np.zeros_like(mix)
    taps = (
        (0.043, 0.18, 0.11, True),
        (0.079, 0.11, 0.16, False),
        (0.127, 0.12, 0.09, True),
        (0.183, 0.07, 0.09, False),
        (0.241, 0.05, 0.05, True),
    )
    for d_s, gl, gr, swap in taps:
        ds = int(round(d_s * sr))
        if ds < n_tot:
            src = mix[:-ds]
            if swap:
                wet[ds:, 0] += src[:, 1] * gl
                wet[ds:, 1] += src[:, 0] * gr
            else:
                wet[ds:, 0] += src[:, 0] * gl
                wet[ds:, 1] += src[:, 1] * gr
    # Gently soften reverb highs with a 5-tap smoothing kernel
    kern = np.array([0.12, 0.22, 0.32, 0.22, 0.12], dtype=np.float32)
    wet[:, 0] = np.convolve(wet[:, 0], kern, mode="same")
    wet[:, 1] = np.convolve(wet[:, 1], kern, mode="same")
    mix += wet

    # Gentle stereo Bay of Bengal rolling surf ambience (FFT pink-lowpass shaped)
    freqs = np.fft.rfftfreq(n_tot, d=1.0 / sr).astype(np.float32)
    spec = (1.0 / ((freqs + 70.0) ** 0.88)) * np.exp(-freqs / 1450.0)
    spec[0] = 0.0
    t_arr = np.arange(n_tot, dtype=np.float32) / float(sr)
    surf_l = np.fft.irfft(np.fft.rfft(rng.standard_normal(n_tot)) * spec, n=n_tot).astype(np.float32)
    surf_r = np.fft.irfft(np.fft.rfft(rng.standard_normal(n_tot)) * spec, n=n_tot).astype(np.float32)
    surf_l /= float(np.std(surf_l)) + 1e-8
    surf_r /= float(np.std(surf_r)) + 1e-8
    env_l = 0.45 + 0.35 * np.sin(2.0 * math.pi * t_arr / 6.2 + 0.3) + 0.20 * np.sin(2.0 * math.pi * t_arr / 9.1)
    env_r = 0.45 + 0.35 * np.sin(2.0 * math.pi * t_arr / 6.2 - 0.55) + 0.20 * np.sin(2.0 * math.pi * t_arr / 9.1 + 0.6)
    mix[:, 0] += surf_l * env_l * 0.048
    mix[:, 1] += surf_r * env_r * 0.048

    # Smooth fade-in (0.45s) and gentle sunset fade-out (1.35s)
    fi = int(0.45 * sr)
    fo = int(1.35 * sr)
    fade_in = (0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, fi, dtype=np.float32)))[:, None]
    fade_out = (0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, fo, dtype=np.float32)))[:, None]
    mix[:fi] *= fade_in
    mix[-fo:] *= fade_out

    # Soft warm analog saturation & peak normalization
    peak = float(np.max(np.abs(mix))) + 1e-8
    mix = np.tanh((mix / peak) * 1.12) / math.tanh(1.12)
    mix *= 0.88

    pcm = np.clip(mix * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Fast Vectorized Sky, Sun, Bay of Bengal Ocean & Vignette Engine
# ---------------------------------------------------------------------------

class BackdropEngine:
    """Precomputed vectorized NumPy renderer for sky, sun, ocean & vignette."""

    def __init__(self):
        self.x_row = np.arange(W, dtype=np.float32)[None, :]  # (1, W)
        self.sky_y = np.arange(HORIZON_Y, dtype=np.float32)  # (HORIZON_Y,)
        self.sky_v = self.sky_y / float(HORIZON_Y - 1)
        self.sky_y_col = self.sky_y[:, None]  # (HORIZON_Y, 1)

        self.sea_y = np.arange(SEA_H, dtype=np.float32)  # (SEA_H,)
        self.sea_v = self.sea_y / float(SEA_H - 1)
        self.sea_v_col = self.sea_v[:, None]  # (SEA_H, 1)
        self.sea_z = (1.0 / (self.sea_y + 15.0))[:, None]  # (SEA_H, 1)
        self.sea_fade_h = np.clip(self.sea_y / 34.0, 0.0, 1.0)[:, None]
        self.glit_spread = (50.0 + self.sea_y * 1.18)[:, None]
        self.glit_far = np.exp(-self.sea_y[:, None] / 46.0)
        self.hor_mist_y = np.exp(-((HORIZON_Y - 1.0 - self.sky_y_col) / 36.0) ** 2)
        self.sea_hor_blend = np.exp(-self.sea_y / 14.0)[:, None] * 0.42
        self.crest_col = np.array([28.0, 48.0, 44.0], dtype=np.float32)[None, None, :]
        self.trough_col = np.array([15.0, 28.0, 28.0], dtype=np.float32)[None, None, :]

        # Subtle fixed-point cinematic vignette mask (H, W) in [222..256]
        nx = (np.linspace(-1.0, 1.0, W, dtype=np.float32))[None, :]
        ny = (np.linspace(-1.0, 1.0, H, dtype=np.float32))[:, None]
        r2 = np.clip(nx * nx * 0.78 + ny * ny * 0.95, 0.0, 1.8)
        vig_f = 1.0 - 0.125 * (np.clip((r2 - 0.32) / 1.35, 0.0, 1.0) ** 1.6)
        self.vig_u16 = np.clip(np.round(vig_f * 256.0), 210, 256).astype(np.uint16)

        self.buf = np.empty((H, W, 3), dtype=np.uint8)
        # Constant lower-frame fallback fill (overdrawn by beach/promenade/road)
        self.buf[SEA_BOT:, :, :] = (42, 48, 56)

    def render_base(self, t, cx, pal):
        # --- Sky gradient (HORIZON_Y, W, 3) ---
        v = self.sky_v
        u_lo = np.clip(v / 0.56, 0.0, 1.0)[:, None]
        u_hi = np.clip((v - 0.56) / 0.44, 0.0, 1.0)[:, None]
        sky_top = pal["sky_top"][None, :]
        sky_mid = pal["sky_mid"][None, :]
        sky_hor = pal["sky_hor"][None, :]
        sky_1d = np.where(
            (v < 0.56)[:, None],
            sky_top * (1.0 - u_lo) + sky_mid * u_lo,
            sky_mid * (1.0 - u_hi) + sky_hor * u_hi,
        )
        sky = np.broadcast_to(sky_1d[:, None, :], (HORIZON_Y, W, 3)).copy()

        # Sun disc + warm atmospheric halo
        sun_x = pal["sun_x"]
        sun_y = pal["sun_y"]
        dx = self.x_row - sun_x
        dy = self.sky_y_col - sun_y
        dist2 = dx * dx + dy * dy
        glow_wide = np.exp(-dist2 / (2.0 * 245.0 * 245.0))
        glow_core = np.exp(-dist2 / (2.0 * 54.0 * 54.0))
        sun_disc = np.clip((25.0 - np.sqrt(dist2)) / 2.2, 0.0, 1.0)
        glow_c = pal["glow_col"][None, None, :]
        sun_c = pal["sun_col"][None, None, :]
        warm = pal["warm"]
        sky += glow_wide[:, :, None] * glow_c * (0.30 + 0.24 * warm)
        sky += glow_core[:, :, None] * sun_c * (0.48 + 0.18 * warm)
        horiz_glow = self.hor_mist_y * np.exp(-(dx / 430.0) ** 2)
        sky += horiz_glow[:, :, None] * glow_c * (0.14 + 0.34 * warm)
        sky = sky * (1.0 - sun_disc[:, :, None]) + sun_c * sun_disc[:, :, None]
        self.buf[:HORIZON_Y] = np.clip(sky, 0.0, 255.0).astype(np.uint8)

        # --- Bay of Bengal turquoise sea (SEA_H, W, 3) ---
        sv = self.sea_v
        su0 = np.clip(sv / 0.44, 0.0, 1.0)[:, None]
        su1 = np.clip((sv - 0.44) / 0.56, 0.0, 1.0)[:, None]
        s_far = pal["sea_far"][None, :]
        s_mid = pal["sea_mid"][None, :]
        s_low = pal["sea_low"][None, :]
        sea_1d = np.where(
            (sv < 0.44)[:, None],
            s_far * (1.0 - su0) + s_mid * su0,
            s_mid * (1.0 - su1) + s_low * su1,
        )
        # Subtle sky sheen right along the crisp horizon
        sea_1d = sea_1d * (1.0 - self.sea_hor_blend) + pal["sky_hor"][None, :] * self.sea_hor_blend
        sea = np.broadcast_to(sea_1d[:, None, :], (SEA_H, W, 3)).copy()

        # Perspective-compressed wave ridges moving gently shoreward
        sea_wx = (self.x_row + cx * 0.42) * (self.sea_z * 16.5 + 0.14)
        p1 = self.sea_z * 255.0 + t * 2.15 + np.sin(sea_wx * 0.044 + t * 0.45) * 0.95
        p2 = self.sea_z * 490.0 + t * 3.25 - np.cos(sea_wx * 0.080 - t * 0.32) * 0.85
        wval = 0.58 * np.sin(p1) + 0.42 * np.sin(p2)
        crest = np.maximum(wval, 0.0) * self.sea_fade_h
        trough = np.maximum(-wval, 0.0) * self.sea_fade_h
        sea += crest[:, :, None] * self.crest_col * 0.56
        sea -= trough[:, :, None] * self.trough_col * 0.52

        # Occasional delicate offshore whitecap dashes
        wc = np.clip((wval * np.sin(sea_wx * 0.095 - t * 0.65) - 0.82) / 0.18, 0.0, 1.0)
        wc *= self.sea_fade_h * (1.0 - self.sea_v_col * 0.25) * 0.44
        foam_c = pal["foam"][None, None, :]
        sea = sea * (1.0 - wc[:, :, None]) + foam_c * wc[:, :, None]

        # Shimmering specular sun glitter path across the turquoise swell
        glit_env = np.exp(-((self.x_row - sun_x) / self.glit_spread) ** 2)
        sp_raw = np.sin(p1 * 1.15 + 0.35) * np.cos(sea_wx * 0.155 + t * 1.55)
        sparkle = (np.clip((sp_raw - 0.16) / 0.84, 0.0, 1.0) ** 2) * glit_env
        sheen = glit_env * ((0.12 + 0.16 * warm) + (0.14 + 0.12 * warm) * self.glit_far)
        glit_c = pal["glit_col"][None, None, :]
        sea += (sheen + sparkle * (0.86 + 0.26 * warm))[:, :, None] * glit_c

        self.buf[HORIZON_Y:SEA_BOT] = np.clip(sea, 0.0, 255.0).astype(np.uint8)
        return Image.fromarray(self.buf.copy())

    def apply_vignette(self, img):
        arr = np.asarray(img, dtype=np.uint16)
        out = ((arr * self.vig_u16[:, :, None]) >> 8).astype(np.uint8)
        return Image.fromarray(out)


# ---------------------------------------------------------------------------
# Atmospheric Sky, Clouds, Distant Ridges & Sea Craft
# ---------------------------------------------------------------------------

def draw_clouds(draw, cx, t, pal):
    lit = rgb_i(pal["cloud_lit"])
    shd = rgb_i(pal["cloud_shd"])
    span = 3150.0
    puffs = (
        (-58, 12, 36, 17),
        (-24, -2, 42, 23),
        (16, -8, 46, 26),
        (54, 4, 38, 20),
        (82, 14, 28, 14),
        (0, 12, 74, 16),
    )
    for c_x, c_y, sc, spd, layer in CLOUDS:
        par = 0.09 if layer == 0 else 0.15
        sx = ((c_x - cx * par + t * spd) % span) - 220.0
        if sx < -200.0 or sx > W + 200.0:
            continue
        alpha = 165 if layer == 0 else 208
        # Soft shaded underside
        for ox, oy, rx, ry in puffs:
            x0, y0 = sx + ox * sc - rx * sc, c_y + (oy + 5) * sc - ry * sc * 0.85
            x1, y1 = sx + ox * sc + rx * sc, c_y + (oy + 5) * sc + ry * sc * 0.85
            draw.ellipse([x0, y0, x1, y1], fill=rgba_i(shd, alpha * 0.58))
        # Sunlit top puffs
        for ox, oy, rx, ry in puffs:
            x0, y0 = sx + ox * sc - rx * sc, c_y + oy * sc - ry * sc
            x1, y1 = sx + ox * sc + rx * sc, c_y + oy * sc + ry * sc
            draw.ellipse([x0, y0, x1, y1], fill=rgba_i(lit, alpha))


def draw_distant_ridge(draw, cx, pal):
    """Very faint distant Eastern Ghats coastal headlands on far horizon."""
    col = rgba_i(pal["ridge"], 82)
    par_x = cx * 0.22
    clusters = (
        (180, [(0, 0), (95, -26), (185, -34), (290, -18), (380, 0)]),
        (1120, [(0, 0), (80, -18), (170, -28), (255, -20), (350, 0)]),
        (1860, [(0, 0), (90, -22), (200, -32), (320, -16), (420, 0)]),
    )
    for bx, rel in clusters:
        sx = bx - par_x
        if sx + 440 < 0 or sx > W:
            continue
        pts = [(float(sx + dx), float(HORIZON_Y + dy + 1)) for dx, dy in rel]
        draw.polygon(pts, fill=col)


def draw_sea_craft(draw, cx, t, pal):
    warm = pal["warm"]
    # 1. Distant Vizag port cargo ship off Dolphin's Nose
    ship_x = 1495.0 - cx * 0.72 + t * 5.5
    if -140 < ship_x < W + 140:
        sy = 327.0 + math.sin(t * 1.4) * 1.0
        hull_pts = [
            (ship_x - 62, sy - 8),
            (ship_x + 56, sy - 8),
            (ship_x + 68, sy - 14),
            (ship_x + 58, sy + 2),
            (ship_x - 56, sy + 2),
        ]
        draw.polygon(hull_pts, fill=warm_tint((34, 48, 66), warm, amt=0.18))
        draw.line([(ship_x - 56, sy + 1), (ship_x + 58, sy + 1)], fill=(162, 58, 52), width=2)
        # Stacked containers
        c_cols = [(44, 134, 148), (204, 86, 66), (224, 168, 56), (56, 102, 148)]
        for i in range(4):
            bx = ship_x - 24 + i * 18
            draw.rectangle([bx, sy - 18, bx + 15, sy - 9], fill=warm_tint(c_cols[i], warm, amt=0.15))
        draw.rectangle([ship_x - 10, sy - 25, ship_x + 28, sy - 18], fill=warm_tint((208, 102, 74), warm, amt=0.15))
        # White aft bridge
        draw.rectangle([ship_x - 52, sy - 29, ship_x - 32, sy - 8], fill=warm_tint((238, 242, 245), warm, amt=0.22))
        draw.rectangle([ship_x - 48, sy - 35, ship_x - 38, sy - 29], fill=(186, 62, 54))
        draw.line([(ship_x - 82, sy + 3), (ship_x + 66, sy + 3)], fill=rgba_i(pal["foam"], 120), width=1)

    # 2. Bobbing harbor channel buoy
    bx = 1358.0 - cx
    if -40 < bx < W + 40:
        by = 388.0 + math.sin(t * 2.5) * 2.0
        draw.polygon([(bx - 6, by), (bx + 6, by), (bx + 3, by - 14), (bx - 3, by - 14)], fill=(214, 62, 54))
        draw.rectangle([bx - 3, by - 10, bx + 3, by - 6], fill=(246, 248, 250))
        draw.ellipse([bx - 2, by - 18, bx + 2, by - 14], fill=(255, 224, 110))
        draw.arc([bx - 12, by - 2, bx + 12, by + 5], 0, 180, fill=rgba_i(pal["foam"], 150), width=1)

    # 3. RK Beach traditional catamaran sail gliding gently
    cat_x = 2580.0 - cx * 0.85 - t * 6.0
    if -60 < cat_x < W + 60:
        cy = 358.0 + math.sin(t * 2.1 + 1.0) * 1.4
        draw.polygon([(cat_x - 16, cy), (cat_x + 18, cy), (cat_x + 12, cy + 5), (cat_x - 12, cy + 5)], fill=(48, 92, 138))
        draw.polygon([(cat_x - 1, cy), (cat_x - 1, cy - 28), (cat_x + 14, cy - 3)], fill=warm_tint((248, 242, 226), warm))
        draw.polygon([(cat_x - 3, cy), (cat_x - 3, cy - 21), (cat_x - 13, cy - 3)], fill=warm_tint((240, 166, 78), warm))
        draw.line([(cat_x - 24, cy + 5), (cat_x + 22, cy + 5)], fill=rgba_i(pal["foam"], 115), width=1)

    # 4. Distant crisp sailboats off Tenneti Park
    for ox, oy, sc, spd in ((6420.0, 344.0, 0.85, 5.2), (6690.0, 362.0, 1.05, -4.0)):
        sx = ox - cx * 0.90 + t * spd
        if -50 < sx < W + 50:
            sy = oy + math.sin(t * 1.9 + ox) * 1.2
            draw.polygon(
                [(sx - 14 * sc, sy), (sx + 14 * sc, sy), (sx + 10 * sc, sy + 4 * sc), (sx - 10 * sc, sy + 4 * sc)],
                fill=(238, 240, 244),
            )
            draw.polygon(
                [(sx, sy - 1), (sx, sy - 27 * sc), (sx + 12 * sc, sy - 3 * sc)],
                fill=warm_tint((252, 248, 242), warm, amt=0.28),
            )
            draw.polygon(
                [(sx - 2, sy - 1), (sx - 2, sy - 20 * sc), (sx - 10 * sc, sy - 3 * sc)],
                fill=warm_tint((236, 112, 86), warm, amt=0.25),
            )

    # 5. Rushikonda cove windsurfer & serene yellow kayak
    ws_x = 7730.0 - cx + (t - 20.0) * 16.0
    if -80 < ws_x < W + 80:
        wy = 392.0 + math.sin(t * 2.6) * 1.4
        # Shimmering wake line
        draw.polygon(
            [(ws_x - 64, wy + 7), (ws_x - 8, wy + 2), (ws_x - 8, wy + 5), (ws_x - 64, wy + 12)],
            fill=rgba_i(pal["foam"], 125),
        )
        draw.polygon([(ws_x - 14, wy + 3), (ws_x + 17, wy + 1), (ws_x + 12, wy + 5), (ws_x - 12, wy + 5)], fill=(252, 250, 244))
        # Curved bright windsurf sail
        draw.polygon([(ws_x - 2, wy + 1), (ws_x + 4, wy - 33), (ws_x - 13, wy - 12), (ws_x - 11, wy)], fill=(242, 98, 72))
        draw.polygon([(ws_x - 1, wy - 8), (ws_x + 3, wy - 25), (ws_x - 9, wy - 12)], fill=(255, 206, 86))
        draw.line([(ws_x + 2, wy + 1), (ws_x + 5, wy - 11)], fill=(38, 36, 44), width=2)

    ky_x = 7615.0 - cx + (t - 20.0) * 7.0
    if -60 < ky_x < W + 60:
        ky = 414.0 + math.sin(t * 2.2 + 0.8) * 1.0
        draw.polygon([(ky_x - 19, ky), (ky_x + 20, ky), (ky_x + 13, ky + 5), (ky_x - 13, ky + 5)], fill=(246, 196, 52))
        draw.ellipse([ky_x - 4, ky - 8, ky_x + 2, ky - 2], fill=(42, 40, 48))
        ang = math.sin(t * 4.2) * 0.45
        px, py = math.cos(ang) * 13, math.sin(ang) * 13
        draw.line([(ky_x - px, ky - 2 - py), (ky_x + px, ky - 2 + py)], fill=(54, 48, 44), width=2)
        draw.line([(ky_x - 32, ky + 6), (ky_x + 18, ky + 6)], fill=rgba_i(pal["foam"], 110), width=1)


# ---------------------------------------------------------------------------
# Iconic Headlands & Sea-Anchored Landmarks
# ---------------------------------------------------------------------------

def draw_dolphins_nose(draw, cx, t, pal):
    """Stop 1: Dolphin's Nose basalt headland & banded lighthouse (wx=1050)."""
    base_sx = 1050.0 - cx
    if base_sx < -560 or base_sx > W + 560:
        return
    warm = pal["warm"]
    ox = base_sx

    # Far misty Yarada cliff shoulder behind the nose
    back_pts = [
        (ox - 540, 362), (ox - 470, 272), (ox - 340, 232),
        (ox - 200, 212), (ox - 90, 224), (ox - 40, 362),
    ]
    draw.polygon(back_pts, fill=warm_tint((68, 98, 108), warm, amt=0.20))

    # Main dramatic Dolphin's Nose basalt headland plunging toward the bay
    cliff_pts = [
        (ox - 470, 412), (ox - 440, 278), (ox - 320, 236),
        (ox - 160, 218), (ox + 18, 216), (ox + 102, 226),
        (ox + 158, 252), (ox + 198, 294), (ox + 224, 336),
        (ox + 286, 368), (ox + 318, 396), (ox + 302, 418),
        (ox + 170, 424), (ox - 60, 420), (ox - 290, 418),
    ]
    draw.polygon(cliff_pts, fill=warm_tint((58, 72, 82), warm, amt=0.16))

    # Sunlit eastern cliff facets (sculpted 3D rock volume)
    lit_facets = [
        [(ox + 12, 220), (ox + 102, 226), (ox + 158, 252), (ox + 132, 330), (ox + 26, 355)],
        [(ox + 158, 252), (ox + 198, 294), (ox + 224, 336), (ox + 286, 368), (ox + 314, 396), (ox + 218, 394), (ox + 155, 342)],
        [(ox - 210, 226), (ox - 95, 222), (ox - 58, 340), (ox - 188, 362)],
    ]
    for fp in lit_facets:
        draw.polygon(fp, fill=warm_tint((92, 108, 114), warm, amt=0.22))

    # Deep shadowed basalt gullies
    shd_facets = [
        [(ox - 360, 256), (ox - 245, 232), (ox - 218, 412), (ox - 385, 412)],
        [(ox - 90, 240), (ox + 14, 236), (ox + 24, 418), (ox - 78, 416)],
        [(ox + 130, 325), (ox + 206, 338), (ox + 224, 416), (ox + 122, 418)],
    ]
    for sp in shd_facets:
        draw.polygon(sp, fill=warm_tint((38, 49, 58), warm, amt=0.12))

    # Lush emerald Eastern Ghats canopy cap draped along upper ridge
    cap_pts = [
        (ox - 432, 286), (ox - 320, 232), (ox - 155, 214),
        (ox + 22, 212), (ox + 108, 224), (ox + 162, 252),
        (ox + 146, 272), (ox + 80, 254), (ox - 18, 248),
        (ox - 155, 256), (ox - 295, 272), (ox - 418, 308),
    ]
    draw.polygon(cap_pts, fill=warm_tint((42, 98, 66), warm, amt=0.16))
    for tx, ty, tr in (
        (-285, 244, 18), (-230, 234, 21), (-170, 224, 19), (-115, 222, 18),
        (68, 226, 17), (108, 236, 16), (140, 252, 14),
    ):
        draw.ellipse([ox + tx - tr, ty - tr * 0.72, ox + tx + tr, ty + tr * 0.72],
                     fill=warm_tint((58, 126, 76), warm, amt=0.18))

    # Compound terrace wall & red-roofed lighthouse keeper's cottage
    draw.rectangle([ox - 72, 210, ox + 64, 219], fill=warm_tint((222, 220, 212), warm))
    draw.rectangle([ox + 14, 194, ox + 54, 211], fill=warm_tint((242, 240, 234), warm))
    draw.polygon([(ox + 10, 195), (ox + 34, 182), (ox + 58, 195)], fill=warm_tint((188, 72, 54), warm))
    draw.rectangle([ox + 22, 199, ox + 29, 206], fill=(56, 76, 94))
    draw.rectangle([ox + 39, 199, ox + 46, 206], fill=(56, 76, 94))

    # Revolving warm golden lighthouse beam (drawn before lantern cap)
    lx, ly_top = ox - 20.0, 124.0
    sweep = math.sin(t * 1.35 - 0.4)
    beam_len = 250.0
    beam_ang = -0.06 + sweep * 0.16
    dir_s = 1.0 if math.cos(t * 1.35 - 0.4) >= -0.25 else -1.0
    bx1 = lx + dir_s * math.cos(beam_ang - 0.11) * beam_len
    by1 = ly_top + math.sin(beam_ang - 0.11) * beam_len
    bx2 = lx + dir_s * math.cos(beam_ang + 0.11) * beam_len
    by2 = ly_top + math.sin(beam_ang + 0.11) * beam_len
    b_alpha = int(42 + 28 * abs(math.cos(t * 1.35 - 0.4)))
    draw.polygon([(lx, ly_top), (bx1, by1), (bx2, by2)], fill=(255, 246, 188, b_alpha))
    draw.polygon(
        [(lx, ly_top), (lx + (bx1 - lx) * 0.52, ly_top + (by1 - ly_top) * 0.52),
         (lx + (bx2 - lx) * 0.52, ly_top + (by2 - ly_top) * 0.52)],
        fill=(255, 250, 212, int(b_alpha * 0.85)),
    )

    # Dolphin's Nose iconic red-and-white banded masonry lighthouse tower
    base_y = 212.0
    top_y = 134.0
    bw, tw = 12.5, 8.2
    band_cols = [
        (246, 246, 242), (206, 56, 48), (246, 246, 242),
        (206, 56, 48), (246, 246, 242),
    ]
    for i, bc in enumerate(band_cols):
        u0 = i / 5.0
        u1 = (i + 1) / 5.0
        y0 = base_y + (top_y - base_y) * u0
        y1 = base_y + (top_y - base_y) * u1
        w0 = bw + (tw - bw) * u0
        w1 = bw + (tw - bw) * u1
        draw.polygon(
            [(lx - w0, y0), (lx + w0, y0), (lx + w1, y1), (lx - w1, y1)],
            fill=warm_tint(bc, warm, amt=0.14),
        )
        # Subtle cylindrical left shadow
        draw.polygon(
            [(lx - w0, y0), (lx - w0 * 0.25, y0), (lx - w1 * 0.25, y1), (lx - w1, y1)],
            fill=(18, 28, 38, 48),
        )
    # Tiny doorway & vertical slit windows
    draw.rectangle([lx - 3, base_y - 10, lx + 3, base_y], fill=(42, 48, 56))
    draw.rectangle([lx - 1.5, 184, lx + 1.5, 191], fill=(42, 48, 56))
    draw.rectangle([lx - 1.5, 155, lx + 1.5, 162], fill=(42, 48, 56))
    # Gallery deck, glowing lantern room & crimson cupola dome
    draw.rectangle([lx - 12, top_y - 4, lx + 12, top_y + 1], fill=(44, 52, 60))
    draw.rectangle([lx - 7, top_y - 16, lx + 7, top_y - 4], fill=(255, 242, 162))
    draw.line([(lx - 7, top_y - 16), (lx - 7, top_y - 4)], fill=(48, 54, 62), width=1)
    draw.line([(lx, top_y - 16), (lx, top_y - 4)], fill=(48, 54, 62), width=1)
    draw.line([(lx + 7, top_y - 16), (lx + 7, top_y - 4)], fill=(48, 54, 62), width=1)
    draw.ellipse([lx - 8, top_y - 24, lx + 8, top_y - 10], fill=(196, 52, 44))
    draw.line([(lx, top_y - 31), (lx, top_y - 23)], fill=(54, 60, 68), width=2)
    draw.ellipse([lx - 14, ly_top - 14, lx + 14, ly_top + 14], fill=(255, 248, 196, 78))

    # Waterline boulders & animated crashing whitewater spray around the nose
    for rx, ry, rw, rh in (
        (268, 412, 28, 12), (305, 414, 24, 11), (205, 418, 32, 11),
        (115, 418, 30, 10), (-40, 416, 36, 10),
    ):
        draw.ellipse([ox + rx - rw, ry - rh, ox + rx + rw, ry + rh], fill=(44, 54, 62))
    foam = pal["foam"]
    pulse = 0.5 + 0.5 * math.sin(t * 2.8)
    for fx, fw in ((-240, 110), (-60, 125), (120, 115), (265, 86)):
        fh = 5.5 + 3.0 * pulse
        draw.ellipse([ox + fx - fw, 419 - fh, ox + fx + fw, 424 + fh * 0.5], fill=rgba_i(foam, 175))
    # Bursting splash droplets right at the plunging dolphin tip
    sp = max(0.0, math.sin(t * 2.5)) ** 1.6
    if sp > 0.05:
        for dx_s, dy_s, r_s in ((312, -14, 12), (326, -8, 9), (296, -18, 10), (318, -24, 7)):
            draw.ellipse(
                [ox + dx_s - r_s * sp, 416 + dy_s * sp - r_s * sp,
                 ox + dx_s + r_s * sp, 416 + dy_s * sp + r_s * sp],
                fill=rgba_i(foam, 185 * sp),
            )


def draw_kailasagiri(draw, cx, t, pal, fonts):
    """Stop 4: Kailasagiri emerald hilltop overlook, statues & ropeway (wx=5140)."""
    ox = 5140.0 - cx
    if ox < -560 or ox > W + 560:
        return
    warm = pal["warm"]

    # Soft misty back Eastern Ghats slope
    back = [
        (ox - 470, 344), (ox - 340, 224), (ox - 190, 172),
        (ox - 10, 162), (ox + 190, 184), (ox + 345, 256), (ox + 465, 344),
    ]
    draw.polygon(back, fill=warm_tint((46, 108, 86), warm, amt=0.18))

    # Main grand emerald bluff (leaves 125px of glittering sea right in front!)
    hill = [
        (ox - 430, 356), (ox - 345, 272), (ox - 245, 206),
        (ox - 135, 176), (ox + 95, 172), (ox + 188, 198),
        (ox + 286, 266), (ox + 390, 338), (ox + 445, 356),
    ]
    draw.polygon(hill, fill=warm_tint((42, 118, 68), warm, amt=0.16))

    # Sunlit green lawn summit & terraced eastern ridge
    terr = [
        (ox - 165, 182), (ox - 125, 173), (ox + 95, 170),
        (ox + 178, 196), (ox + 266, 262), (ox + 358, 342),
        (ox + 172, 348), (ox + 48, 252), (ox - 95, 216),
    ]
    draw.polygon(terr, fill=warm_tint((66, 150, 78), warm, amt=0.20))

    # Gentle grassy crown band
    draw.polygon(
        [(ox - 138, 176), (ox + 102, 172), (ox + 124, 188), (ox - 154, 190)],
        fill=warm_tint((102, 178, 88), warm, amt=0.22),
    )

    # Decorative rounded tropical tree clusters along the hill base & flanks
    trees = (
        (-360, 336, 20), (-310, 314, 24), (-255, 286, 22), (-195, 326, 25),
        (-125, 338, 22), (-40, 340, 26), (55, 336, 24), (150, 338, 25),
        (240, 326, 23), (318, 336, 21), (-248, 222, 17), (-198, 202, 16),
        (170, 210, 16), (222, 248, 18), (275, 288, 19),
    )
    for tx, ty, tr in trees:
        draw.ellipse([ox + tx - tr, ty - tr * 0.72, ox + tx + tr, ty + tr * 0.72],
                     fill=warm_tint((34, 96, 56), warm, amt=0.15))
        draw.ellipse([ox + tx - tr * 0.65, ty - tr * 0.68, ox + tx + tr * 0.78, ty + tr * 0.35],
                     fill=warm_tint((58, 134, 72), warm, amt=0.18))

    # Delicate coastal foam fringe hugging Kailasagiri shoreline
    draw.line([(ox - 432, 356), (ox + 445, 356)], fill=rgba_i(pal["foam"], 140), width=2)

    # Iconic giant white hillside lettering: KAILASAGIRI
    label = "K A I L A S A G I R I"
    lw, lh, lx0, ly0 = text_wh(draw, label, fonts["hill"])
    tx = ox - 18.0 - lw * 0.5 - lx0
    ty = 258.0 - lh * 0.5 - ly0
    draw.text((tx + 1, ty + 2), label, font=fonts["hill"], fill=(20, 62, 36, 170))
    draw.text((tx, ty), label, font=fonts["hill"], fill=rgba_i(warm_tint((248, 251, 248), warm, amt=0.12), 236))

    # Summit white circular viewpoint pavilion (left flank)
    gx, gy = ox - 114.0, 174.0
    draw.rectangle([gx - 18, gy - 12, gx + 18, gy], fill=(234, 238, 236))
    for px in (-14, -5, 5, 14):
        draw.line([(gx + px, gy - 12), (gx + px, gy)], fill=(154, 168, 172), width=2)
    draw.polygon([(gx - 22, gy - 12), (gx, gy - 24), (gx + 22, gy - 12)], fill=warm_tint((214, 98, 74), warm))

    # Monumental white marble Shiva-Parvati sculptures on floral summit pedestal
    sx_st, sy_st = ox - 8.0, 172.0
    # Stepped alabaster pedestal + marigold/hibiscus floral rim
    draw.rectangle([sx_st - 48, sy_st - 8, sx_st + 48, sy_st + 2], fill=(218, 224, 226))
    draw.rectangle([sx_st - 40, sy_st - 15, sx_st + 40, sy_st - 7], fill=(244, 246, 244))
    for fi in range(-36, 37, 9):
        fc = (248, 186, 48) if (fi % 18 == 0) else (232, 86, 118)
        draw.ellipse([sx_st + fi - 2.5, sy_st - 10, sx_st + fi + 2.5, sy_st - 5], fill=fc)
    # Soft sunlit halo discs behind the twin alabaster figures
    draw.ellipse([sx_st - 30, sy_st - 64, sx_st - 2, sy_st - 36], fill=(255, 252, 240, 88))
    draw.ellipse([sx_st + 6, sy_st - 58, sx_st + 30, sy_st - 34], fill=(255, 252, 240, 82))
    marble = warm_tint((247, 249, 248), warm, amt=0.14)
    m_shd = warm_tint((202, 212, 218), warm, amt=0.14)
    # Seated Shiva figure (left)
    shiva_x = sx_st - 16.0
    draw.polygon(
        [(shiva_x - 20, sy_st - 15), (shiva_x + 18, sy_st - 15),
         (shiva_x + 12, sy_st - 36), (shiva_x - 12, sy_st - 36)],
        fill=marble,
    )
    draw.polygon(
        [(shiva_x - 20, sy_st - 15), (shiva_x - 6, sy_st - 15),
         (shiva_x - 6, sy_st - 36), (shiva_x - 12, sy_st - 36)],
        fill=m_shd,
    )
    draw.ellipse([shiva_x - 11, sy_st - 44, shiva_x + 11, sy_st - 26], fill=marble)
    draw.ellipse([shiva_x - 6, sy_st - 55, shiva_x + 6, sy_st - 42], fill=marble)
    draw.polygon([(shiva_x - 4, sy_st - 54), (shiva_x, sy_st - 63), (shiva_x + 4, sy_st - 54)], fill=marble)
    # Seated Parvati figure (right)
    parv_x = sx_st + 17.0
    draw.polygon(
        [(parv_x - 17, sy_st - 15), (parv_x + 18, sy_st - 15),
         (parv_x + 10, sy_st - 34), (parv_x - 10, sy_st - 34)],
        fill=marble,
    )
    draw.polygon(
        [(parv_x - 17, sy_st - 15), (parv_x - 5, sy_st - 15),
         (parv_x - 5, sy_st - 34), (parv_x - 10, sy_st - 34)],
        fill=m_shd,
    )
    draw.ellipse([parv_x - 9, sy_st - 41, parv_x + 9, sy_st - 26], fill=marble)
    draw.ellipse([parv_x - 5.2, sy_st - 51, parv_x + 5.2, sy_st - 40], fill=marble)
    draw.polygon([(parv_x - 3.5, sy_st - 50), (parv_x, sy_st - 58), (parv_x + 3.5, sy_st - 50)], fill=marble)

    # Aerial Ropeway: upper summit station -> mid pylon -> lower coastal station
    st_top = (ox + 92.0, 158.0)
    st_mid = (ox + 224.0, 232.0)
    st_bot = (ox + 362.0, 324.0)
    # Station huts & steel pylon towers
    draw.rectangle([st_top[0] - 18, st_top[1] + 2, st_top[0] + 10, st_top[1] + 18], fill=(238, 240, 242))
    draw.rectangle([st_top[0] - 20, st_top[1] - 1, st_top[0] + 12, st_top[1] + 4], fill=(42, 128, 152))
    draw.rectangle([st_bot[0] - 10, st_bot[1] + 6, st_bot[0] + 20, st_bot[1] + 24], fill=(238, 240, 242))
    draw.rectangle([st_bot[0] - 12, st_bot[1] + 3, st_bot[0] + 22, st_bot[1] + 8], fill=(42, 128, 152))
    for px, py, ph in ((st_top[0] + 4, st_top[1], 18), (st_mid[0], st_mid[1], 36), (st_bot[0] - 4, st_bot[1], 24)):
        draw.line([(px - 5, py + ph), (px - 1, py)], fill=(66, 78, 88), width=2)
        draw.line([(px + 5, py + ph), (px + 1, py)], fill=(66, 78, 88), width=2)
        draw.line([(px - 9, py), (px + 9, py)], fill=(54, 64, 74), width=2)

    # Dual gently sagging catenary cable curves
    def cable_pt(u, lane_dy=0.0):
        if u <= 0.5:
            lu = u * 2.0
            x = st_top[0] + (st_mid[0] - st_top[0]) * lu
            y = st_top[1] + (st_mid[1] - st_top[1]) * lu + 8.5 * lu * (1.0 - lu) * 4.0
        else:
            lu = (u - 0.5) * 2.0
            x = st_mid[0] + (st_bot[0] - st_mid[0]) * lu
            y = st_mid[1] + (st_bot[1] - st_mid[1]) * lu + 9.5 * lu * (1.0 - lu) * 4.0
        return x, y + lane_dy

    for ldy in (-1.5, 2.5):
        cpts = [cable_pt(i / 28.0, ldy) for i in range(29)]
        draw.line(cpts, fill=(44, 52, 60, 200), width=1)

    # 4 colorful moving aerial gondola cabins gliding smoothly along the cables
    cabins = (
        (0.14, 1, (226, 68, 58)),
        (0.64, 1, (246, 194, 48)),
        (0.38, -1, (38, 174, 182)),
        (0.86, -1, (242, 122, 74)),
    )
    for u0, direction, col in cabins:
        u = (u0 + direction * t * 0.048) % 1.0
        u_draw = 0.05 + u * 0.90
        gx_c, gy_c = cable_pt(u_draw, -1.5 if direction > 0 else 2.5)
        draw.line([(gx_c, gy_c), (gx_c, gy_c + 7)], fill=(50, 58, 66), width=1)
        draw.rounded_rectangle([gx_c - 6, gy_c + 7, gx_c + 6, gy_c + 16], radius=2, fill=col)
        draw.rectangle([gx_c - 4, gy_c + 9, gx_c + 4, gy_c + 12], fill=(224, 244, 250))


def draw_rushikonda_hills(draw, cx, t, pal):
    """Stop 6: Twin green headlands cradling Rushikonda golden cove (wx=7880)."""
    ox = 7880.0 - cx
    if ox < -720 or ox > W + 720:
        return
    warm = pal["warm"]
    lamp = pal["lamp"]

    # Left green headland sweeping into the bay (leaves sunset sun wide open!)
    lh_back = [
        (ox - 610, 342), (ox - 520, 260), (ox - 395, 224),
        (ox - 285, 252), (ox - 195, 318), (ox - 155, 342),
    ]
    draw.polygon(lh_back, fill=warm_tint((44, 96, 76), warm, amt=0.28))
    lh_front = [
        (ox - 580, 354), (ox - 475, 286), (ox - 370, 266),
        (ox - 275, 294), (ox - 198, 342), (ox - 178, 354),
    ]
    draw.polygon(lh_front, fill=warm_tint((34, 86, 62), warm, amt=0.22))
    draw.line([(ox - 580, 354), (ox - 178, 354)], fill=rgba_i(pal["foam"], 130), width=2)

    # Right emerald headland ridge with warm coastal hilltop resort cottages
    rh_back = [
        (ox + 150, 336), (ox + 260, 256), (ox + 380, 206),
        (ox + 515, 198), (ox + 640, 238), (ox + 710, 336),
    ]
    draw.polygon(rh_back, fill=warm_tint((48, 98, 76), warm, amt=0.28))
    rh_front = [
        (ox + 188, 352), (ox + 298, 280), (ox + 422, 240),
        (ox + 558, 246), (ox + 685, 314), (ox + 710, 352),
    ]
    draw.polygon(rh_front, fill=warm_tint((36, 86, 60), warm, amt=0.20))
    # Warm golden-hour sunlit rim facing west/left sun
    rh_rim = [
        (ox + 188, 352), (ox + 298, 280), (ox + 422, 240),
        (ox + 448, 250), (ox + 332, 292), (ox + 236, 352),
    ]
    draw.polygon(rh_rim, fill=warm_tint((86, 134, 78), warm, target=(255, 190, 108), amt=0.45))

    # Terracotta-roofed coastal cottages nestled on the lush Rushikonda ridge
    cottages = ((342, 268, 1.0), (392, 252, 1.08), (448, 246, 0.96), (498, 254, 0.92))
    for rx, ry, sc in cottages:
        cx_c, cy_c = ox + rx, ry
        w_c, h_c = 15 * sc, 10 * sc
        draw.rectangle([cx_c - w_c, cy_c - h_c, cx_c + w_c, cy_c], fill=warm_tint((242, 232, 214), warm, amt=0.25))
        draw.polygon(
            [(cx_c - w_c - 3, cy_c - h_c), (cx_c, cy_c - h_c - 8 * sc), (cx_c + w_c + 3, cy_c - h_c)],
            fill=warm_tint((188, 78, 52), warm, amt=0.2),
        )
        win_col = mix_c((66, 82, 96), (255, 224, 124), lamp)
        draw.rectangle([cx_c - 7 * sc, cy_c - 6 * sc, cx_c - 2 * sc, cy_c - 2 * sc], fill=win_col)
        draw.rectangle([cx_c + 2 * sc, cy_c - 6 * sc, cx_c + 7 * sc, cy_c - 2 * sc], fill=win_col)

    draw.line([(ox + 188, 352), (ox + 710, 352)], fill=rgba_i(pal["foam"], 135), width=2)


# ---------------------------------------------------------------------------
# Curved Golden Beach & Rolling Bay of Bengal Surf
# ---------------------------------------------------------------------------

def draw_beach_and_surf(draw, cx, t, pal):
    n_pts = 150
    sx = np.linspace(-18.0, W + 18.0, n_pts, dtype=np.float32)
    wx = cx + sx
    sy = shore_y(wx)
    sx_l = sx.tolist()

    sand_dry = rgb_i(pal["sand_dry"])
    sand_wet = rgb_i(pal["sand_wet"])
    foam = rgb_i(pal["foam"])
    sea_low = rgb_i(pal["sea_low"])
    warm = pal["warm"]

    # Two scrolling offshore breaking surf wave lines moving steadily shoreward
    for k in range(2):
        phase = (t * 0.36 + k * 0.5) % 1.0
        dist_off = (1.0 - phase) * 58.0 + 9.0
        alpha = math.sin(phase * math.pi) ** 0.72
        if alpha < 0.04:
            continue
        scallop = (
            3.2 * np.sin(wx * 0.030 + t * 1.1 + k * 2.1)
            + 1.7 * np.cos(wx * 0.068 - t * 0.8 + k * 1.4)
        )
        wy = (sy - dist_off + scallop).tolist()
        # Subtle deeper-teal curl trough shadow in front of the breaking lip
        trough_pts = [(sx_l[i], wy[i] + 3.0) for i in range(n_pts)]
        draw.line(trough_pts, fill=rgba_i((12, 86, 104), 95 * alpha), width=4)
        # Translucent foamy aqua sheet trailing behind crest
        sheet_poly = [(sx_l[i], wy[i] - 5.5 - 4.0 * phase) for i in range(n_pts)] + [
            (sx_l[i], wy[i] + 1.2) for i in range(n_pts - 1, -1, -1)
        ]
        draw.polygon(sheet_poly, fill=rgba_i(mix_c(sea_low, foam, 0.56), 108 * alpha))
        # Crisp bright whitewater crest ribbon
        crest_pts = [(sx_l[i], wy[i]) for i in range(n_pts)]
        draw.line(crest_pts, fill=rgba_i(foam, 215 * alpha), width=3)

    # Dry golden sunlit beach base down to seawall
    sy_l = sy.tolist()
    beach_poly = [(sx_l[i], sy_l[i] + 6.0) for i in range(n_pts)] + [
        (float(W + 18), float(SEAWALL_Y + 6)),
        (-18.0, float(SEAWALL_Y + 6)),
    ]
    draw.polygon(beach_poly, fill=sand_dry)

    # Subtle sunlit warm sand contour ribbons for painterly texture
    for off, col_mix, a in ((26.0, (255, 236, 194), 52), (52.0, (198, 162, 112), 42), (78.0, (250, 224, 174), 38)):
        r_pts = [(sx_l[i], min(SEAWALL_Y + 2.0, sy_l[i] + off + math.sin(wx[i] * 0.015 + off) * 3.0)) for i in range(0, n_pts, 2)]
        draw.line(r_pts, fill=rgba_i(warm_tint(col_mix, warm, amt=0.35), a), width=10)

    # Wet glossy reflective sand margin along the shoreline
    wet_poly = [(sx_l[i], sy_l[i] - 2.0) for i in range(n_pts)] + [
        (sx_l[i], sy_l[i] + 20.0 + 3.0 * math.sin(float(wx[i]) * 0.022)) for i in range(n_pts - 1, -1, -1)
    ]
    draw.polygon(wet_poly, fill=sand_wet)
    # Soft sky/sun specular sheen on the wet sand
    sheen_col = mix_c(rgb_i(pal["sky_hor"]), rgb_i(pal["glit_col"]), 0.45 + 0.35 * warm)
    sheen_poly = [(sx_l[i], sy_l[i] + 1.0) for i in range(n_pts)] + [
        (sx_l[i], sy_l[i] + 11.0) for i in range(n_pts - 1, -1, -1)
    ]
    draw.polygon(sheen_poly, fill=rgba_i(sheen_col, 72))

    # Animated swash foam apron washing up & receding organically across wet sand
    swash = 6.5 * np.sin(t * 1.48 - wx * 0.0046) + 2.8 * np.sin(wx * 0.036 + t * 0.9)
    fy = (sy + 4.0 + swash).tolist()
    apron_poly = [(sx_l[i], sy_l[i] - 8.5) for i in range(n_pts)] + [
        (sx_l[i], fy[i]) for i in range(n_pts - 1, -1, -1)
    ]
    draw.polygon(apron_poly, fill=rgba_i(mix_c(sea_low, foam, 0.42), 182))
    # Trailing secondary lacy foam thread
    lace_pts = [(sx_l[i], fy[i] - 4.2 - 1.5 * math.cos(float(wx[i]) * 0.085 - t)) for i in range(n_pts)]
    draw.line(lace_pts, fill=rgba_i(foam, 148), width=2)
    # Leading crisp bright scalloped foam edge
    lip_pts = [(sx_l[i], fy[i]) for i in range(n_pts)]
    draw.line(lip_pts, fill=rgba_i(foam, 240), width=4)


# ---------------------------------------------------------------------------
# Shoreline & Beach Tourist Landmarks
# ---------------------------------------------------------------------------

def draw_person(draw, x, y, sc=1.0, shirt=(42, 62, 82), legs=(32, 38, 48)):
    draw.ellipse([x - 2.3 * sc, y - 16 * sc, x + 2.3 * sc, y - 11.4 * sc], fill=(64, 48, 42))
    draw.rectangle([x - 2.6 * sc, y - 11.4 * sc, x + 2.6 * sc, y - 5.2 * sc], fill=shirt)
    draw.line([(x - 1.3 * sc, y - 5.2 * sc), (x - 1.8 * sc, y)], fill=legs, width=max(1, int(round(1.6 * sc))))
    draw.line([(x + 1.3 * sc, y - 5.2 * sc), (x + 1.8 * sc, y)], fill=legs, width=max(1, int(round(1.6 * sc))))


def draw_rk_beach(draw, cx, t, pal):
    """Stop 2: Ramakrishna (RK) Beach, Victory at Sea, Kali Temple & boats (wx=2400)."""
    ox = 2400.0 - cx
    if ox < -560 or ox > W + 560:
        return
    warm = pal["warm"]

    # Distant Kali Temple tiered terracotta gopuram peeking behind greenery (left)
    kx, ky = ox - 335.0, 540.0
    for tr_x, tr_r in ((-22, 18), (22, 18), (0, 14)):
        draw.ellipse([kx + tr_x - tr_r, ky - 26 - tr_r * 0.7, kx + tr_x + tr_r, ky - 4],
                     fill=warm_tint((42, 108, 66), warm))
    tiers = ((36, 18), (28, 16), (21, 14), (14, 12))
    cur_y = ky - 14
    for tw, th in tiers:
        draw.rectangle([kx - tw * 0.5, cur_y - th, kx + tw * 0.5, cur_y], fill=warm_tint((214, 104, 52), warm))
        draw.rectangle([kx - tw * 0.5 - 2, cur_y - th, kx + tw * 0.5 + 2, cur_y - th + 3], fill=(246, 212, 152))
        cur_y -= th
    draw.ellipse([kx - 9, cur_y - 10, kx + 9, cur_y + 2], fill=warm_tint((198, 86, 44), warm))
    for dx_k in (-4, 0, 4):
        draw.line([(kx + dx_k, cur_y - 14), (kx + dx_k, cur_y - 9)], fill=(252, 208, 72), width=2)

    # Victory at Sea War Memorial (iconic tall fluted white pylon facing the bay)
    vx, vy = ox - 155.0, 542.0
    # Ground shadow on golden sand
    draw.ellipse([vx - 62, vy - 10, vx + 62, vy + 4], fill=(138, 118, 90, 95))
    # Stepped granite & marble plinth
    draw.rectangle([vx - 46, vy - 12, vx + 46, vy], fill=(186, 184, 178))
    draw.rectangle([vx - 34, vy - 22, vx + 34, vy - 12], fill=(224, 224, 218))
    # Curved memorial side wings
    draw.polygon([(vx - 32, vy - 22), (vx - 11, vy - 46), (vx - 11, vy - 22)], fill=(238, 240, 238))
    draw.polygon([(vx + 32, vy - 22), (vx + 11, vy - 46), (vx + 11, vy - 22)], fill=(214, 218, 220))
    # Tall fluted ivory obelisk pylon
    draw.polygon(
        [(vx - 11, vy - 22), (vx + 11, vy - 22), (vx + 6.5, vy - 116), (vx, vy - 128), (vx - 6.5, vy - 116)],
        fill=warm_tint((247, 248, 245), warm, amt=0.14),
    )
    draw.polygon(
        [(vx, vy - 128), (vx + 6.5, vy - 116), (vx + 11, vy - 22), (vx, vy - 22)],
        fill=warm_tint((214, 220, 224), warm, amt=0.14),
    )
    draw.line([(vx - 4, vy - 112), (vx - 5, vy - 24)], fill=(198, 206, 210), width=1)
    # Golden anchor/torch emblem medallion + eternal flame pedestal
    draw.ellipse([vx - 5, vy - 72, vx + 5, vy - 62], fill=(218, 174, 62))
    draw.rectangle([vx - 7, vy - 30, vx + 7, vy - 22], fill=(76, 82, 90))
    fl_h = 5.0 + 1.5 * math.sin(t * 7.5)
    draw.polygon([(vx - 3, vy - 30), (vx, vy - 30 - fl_h), (vx + 3, vy - 30)], fill=(255, 168, 42))

    # Fluttering Indian tricolor beside the memorial
    fx = vx + 56.0
    draw.line([(fx, vy), (fx, vy - 76)], fill=(228, 232, 236), width=2)
    wave_f = math.sin(t * 5.2) * 2.2
    for bi, fcol in enumerate(((242, 138, 42), (248, 250, 252), (32, 146, 68))):
        by0 = vy - 74 + bi * 5
        pts = [
            (fx + 1, by0), (fx + 12, by0 + wave_f * 0.5), (fx + 24, by0 - wave_f * 0.4),
            (fx + 24, by0 + 5 - wave_f * 0.4), (fx + 12, by0 + 5 + wave_f * 0.5), (fx + 1, by0 + 5),
        ]
        draw.polygon(pts, fill=fcol)
    draw.ellipse([fx + 10.5, vy - 68, fx + 14.5, vy - 64], fill=(28, 56, 138))

    # Colorful painted Andhra wooden fishing boats (teppa) resting on the golden sand
    boats = (
        (-28, 488, (36, 114, 178), (246, 208, 72), 1.05),
        (82, 476, (226, 98, 54), (246, 248, 250), 0.96),
        (178, 496, (26, 148, 142), (244, 182, 62), 1.08),
    )
    for bx, by, hull_c, stripe_c, sc in boats:
        px = ox + bx
        draw.ellipse([px - 36 * sc, by + 5 * sc, px + 36 * sc, by + 13 * sc], fill=(146, 122, 88, 115))
        draw.polygon(
            [(px - 38 * sc, by - 2 * sc), (px - 22 * sc, by - 7 * sc),
             (px + 22 * sc, by - 7 * sc), (px + 40 * sc, by - 3 * sc),
             (px + 28 * sc, by + 9 * sc), (px - 26 * sc, by + 9 * sc)],
            fill=warm_tint(hull_c, warm, amt=0.14),
        )
        draw.line([(px - 31 * sc, by + 1 * sc), (px + 33 * sc, by + 1 * sc)], fill=stripe_c, width=3)
        draw.line([(px - 18 * sc, by - 6 * sc), (px + 20 * sc, by - 6 * sc)], fill=(84, 58, 40), width=2)

    # Bright striped coastal beach umbrellas
    umbrellas = (
        (26, 514, (232, 86, 72), (252, 248, 242)),
        (132, 518, (242, 182, 48), (252, 248, 242)),
        (298, 502, (34, 172, 182), (252, 248, 242)),
    )
    for ux, uy, c1, c2 in umbrellas:
        px = ox + ux
        draw.ellipse([px - 22, uy + 2, px + 24, uy + 10], fill=(146, 122, 88, 95))
        draw.line([(px, uy + 5), (px, uy - 24)], fill=(214, 212, 206), width=2)
        draw.polygon([(px - 26, uy - 16), (px - 12, uy - 27), (px, uy - 30), (px + 12, uy - 27), (px + 26, uy - 16)], fill=c1)
        draw.polygon([(px - 11, uy - 16), (px - 5, uy - 28), (px + 5, uy - 28), (px + 11, uy - 16)], fill=c2)

    # Classic open white-pillared RK Beach viewing gazebo
    gz_x, gz_y = ox + 258.0, 542.0
    draw.rectangle([gz_x - 32, gz_y - 6, gz_x + 32, gz_y], fill=(208, 204, 196))
    for px in (-24, -8, 8, 24):
        draw.rectangle([gz_x + px - 2, gz_y - 34, gz_x + px + 2, gz_y - 6], fill=(244, 246, 246))
    draw.polygon([(gz_x - 38, gz_y - 34), (gz_x, gz_y - 54), (gz_x + 38, gz_y - 34)], fill=warm_tint((196, 82, 58), warm))
    draw.rectangle([gz_x - 35, gz_y - 36, gz_x + 35, gz_y - 32], fill=(244, 244, 240))

    # Cheerful strollers on the warm golden sand
    for px, py, sh in (
        (-78, 496, (232, 92, 76)), (-66, 498, (46, 124, 186)),
        (56, 466, (244, 184, 52)), (226, 474, (216, 78, 124)),
        (238, 476, (244, 246, 248)),
    ):
        draw_person(draw, ox + px, py, sc=0.95, shirt=sh)


def draw_ins_kursura(draw, cx, t, pal, fonts):
    """Stop 3: INS Kursura (S20) Submarine Museum mounted on RK Beach (wx=3760)."""
    ox = 3760.0 - cx
    if ox < -480 or ox > W + 480:
        return
    warm = pal["warm"]

    # Subtle nod to adjacent TU-142 Aircraft Museum tailfin tucked left
    tx, ty = ox - 385.0, 526.0
    draw.polygon([(tx - 18, ty), (tx - 6, ty - 48), (tx + 10, ty - 48), (tx + 2, ty)], fill=(214, 220, 226))
    draw.polygon([(tx - 6, ty - 48), (tx + 10, ty - 48), (tx + 9, ty - 40), (tx - 7, ty - 40)], fill=(218, 96, 44))
    draw.line([(tx - 26, ty - 28), (tx + 18, ty - 28)], fill=(192, 198, 204), width=4)

    # Low paved museum apron & dramatic elliptical ground shadow on golden sand
    draw.polygon(
        [(ox - 296, 542), (ox - 278, 520), (ox + 282, 520), (ox + 298, 542)],
        fill=warm_tint((196, 188, 174), warm, amt=0.14),
    )
    draw.ellipse([ox - 268, 514, ox + 264, 536], fill=(96, 84, 68, 130))

    # 5 sturdy concrete dry-dock cradles supporting the hull
    for cr_x in (-205, -108, 0, 108, 202):
        px = ox + cr_x
        draw.polygon([(px - 14, 528), (px + 14, 528), (px + 10, 492), (px - 10, 492)], fill=(176, 178, 178))
        draw.polygon([(px, 528), (px + 14, 528), (px + 10, 492), (px, 492)], fill=(144, 148, 150))

    # Rear mast & twin gleaming brass propellers + rudder (right / stern)
    st_x = ox + 266.0
    draw.polygon([(st_x - 8, 468), (st_x + 12, 460), (st_x + 12, 494), (st_x - 8, 488)], fill=(34, 42, 50))
    for py_b in (469, 485):
        draw.ellipse([st_x + 8, py_b - 7, st_x + 16, py_b + 7], fill=(198, 158, 64))
        draw.ellipse([st_x + 10, py_b - 2, st_x + 14, py_b + 2], fill=(122, 94, 34))

    # Periscopes, radar scanner, snorkel & antenna masts rising from conning tower
    sail_cx = ox - 18.0
    masts = (
        (-28, 304, 3, (56, 66, 76)),   # Attack periscope
        (-12, 316, 3, (64, 74, 84)),   # Search periscope
        (6, 322, 4, (52, 62, 72)),     # Radar mast
        (24, 328, 4, (60, 70, 80)),    # Snorkel
        (40, 308, 2, (82, 92, 102)),   # Whip antenna
    )
    for mx, my_top, mw, mc in masts:
        draw.line([(sail_cx + mx, 370), (sail_cx + mx, my_top)], fill=mc, width=mw)
    draw.rectangle([sail_cx + 0, 320, sail_cx + 14, 326], fill=(92, 104, 114))
    draw.rectangle([sail_cx - 32, 303, sail_cx - 25, 308], fill=(82, 92, 102))

    # Crisp fluttering Indian Navy ensign pennant on aft mast
    efx, efy = sail_cx + 40.0, 316.0
    fw = math.sin(t * 5.0 + 0.6) * 2.0
    draw.polygon(
        [(efx, efy), (efx + 22, efy + fw), (efx + 22, efy + 13 + fw), (efx, efy + 13)],
        fill=(248, 250, 252),
    )
    draw.line([(efx, efy + 6.5), (efx + 22, efy + 6.5 + fw)], fill=(208, 52, 48), width=2)
    draw.line([(efx + 11, efy), (efx + 11, efy + 13 + fw * 0.5)], fill=(208, 52, 48), width=2)
    draw.rectangle([efx + 1, efy + 1, efx + 9, efy + 5], fill=(242, 138, 42))

    # Streamlined Conning Tower (Sail / Fin)
    sail_pts = [
        (sail_cx - 62, 444), (sail_cx - 56, 374), (sail_cx - 46, 368),
        (sail_cx + 50, 368), (sail_cx + 58, 376), (sail_cx + 62, 444),
    ]
    draw.polygon(sail_pts, fill=(32, 40, 48))
    # Subtle sunlit upper rim & forward fairing highlight
    draw.polygon(
        [(sail_cx - 56, 374), (sail_cx - 46, 368), (sail_cx + 50, 368), (sail_cx + 52, 378), (sail_cx - 54, 378)],
        fill=(64, 76, 88),
    )
    draw.rectangle([sail_cx - 48, 381, sail_cx - 26, 389], fill=(116, 152, 172))
    # Iconic crisp bold white 'S 20' hull number stenciled on the sail
    num_txt = "S 20"
    nw, nh, nx0, ny0 = text_wh(draw, num_txt, fonts["sub_hull"])
    draw.text(
        (sail_cx + 4.0 - nw * 0.5 - nx0, 408.0 - nh * 0.5 - ny0),
        num_txt,
        font=fonts["sub_hull"],
        fill=(246, 249, 252, 245),
    )

    # Massive 565px Foxtrot-class double hull (charcoal-black casing + red oxide keel)
    hull_upper = [
        (ox - 278, 470), (ox - 270, 452), (ox - 244, 441),
        (ox - 190, 438), (ox + 185, 439), (ox + 236, 448),
        (ox + 270, 464), (ox + 272, 486), (ox - 274, 486),
    ]
    draw.polygon(hull_upper, fill=(28, 36, 44))
    # Lower brick-red anti-fouling keel band
    hull_lower = [
        (ox - 274, 485), (ox + 272, 485), (ox + 260, 496),
        (ox + 205, 504), (ox - 210, 504), (ox - 258, 498), (ox - 276, 489),
    ]
    draw.polygon(hull_lower, fill=warm_tint((138, 44, 40), warm, amt=0.14))
    # Crisp white waterline boot-topping stripe
    draw.line([(ox - 274, 485), (ox + 271, 485)], fill=(214, 220, 224), width=2)
    # Sunlit cylindrical metallic sheen along upper pressure hull & casing spine
    draw.polygon(
        [(ox - 252, 446), (ox - 190, 441), (ox + 185, 442), (ox + 240, 452),
         (ox + 236, 459), (ox - 246, 458)],
        fill=(64, 78, 92, 165),
    )
    draw.line([(ox - 238, 441), (ox + 218, 442)], fill=(128, 146, 162, 180), width=2)

    # Free-flooding vent slots along the casing side + bow sonar & hydroplane
    for vx in range(-220, 225, 22):
        draw.rectangle([ox + vx - 4, 464, ox + vx + 4, 469], fill=(14, 19, 24))
    draw.polygon([(ox - 228, 474), (ox - 196, 471), (ox - 198, 479), (ox - 230, 479)], fill=(54, 66, 78))
    # Crisp white vertical bow & stern draft marks
    for dx_m in (-250, 242):
        for dy_m in (462, 468, 474, 480):
            draw.line([(ox + dx_m, dy_m), (ox + dx_m + 5, dy_m)], fill=(224, 230, 234), width=1)

    # Sleek safety deck railings along casing top
    draw.line([(ox - 210, 429), (ox - 84, 429)], fill=(218, 224, 228), width=1)
    draw.line([(ox + 48, 429), (ox + 195, 429)], fill=(218, 224, 228), width=1)
    for rx in list(range(-206, -82, 18)) + list(range(52, 196, 18)):
        draw.line([(ox + rx, 429), (ox + rx, 439)], fill=(208, 214, 218), width=1)

    # Museum visitor steel entry & exit stairways with sleek awning canopies
    for sx0, sx1, dir_w in ((-188, -142, 1), (126, 174, -1)):
        px0, px1 = ox + sx0, ox + sx1
        y_top, y_bot = 468.0, 536.0
        if dir_w > 0:
            draw.line([(px0, y_bot), (px1, y_top)], fill=(224, 228, 232), width=4)
            draw.line([(px0, y_bot - 12), (px1, y_top - 12)], fill=(198, 206, 214), width=2)
            draw.polygon([(px1 - 8, y_top - 14), (px1 + 14, y_top - 14), (px1 + 14, y_top + 6), (px1 - 8, y_top + 6)],
                         fill=(42, 108, 152, 185))
        else:
            draw.line([(px0, y_top), (px1, y_bot)], fill=(224, 228, 232), width=4)
            draw.line([(px0, y_top - 12), (px1, y_bot - 12)], fill=(198, 206, 214), width=2)
            draw.polygon([(px0 - 14, y_top - 14), (px0 + 8, y_top - 14), (px0 + 8, y_top + 6), (px0 - 14, y_top + 6)],
                         fill=(42, 108, 152, 185))

    # Crisp museum plaza sign board
    sg_x, sg_y = ox - 4.0, 526.0
    draw.rectangle([sg_x - 66, sg_y - 12, sg_x + 66, sg_y + 7], fill=(16, 44, 74))
    draw.rectangle([sg_x - 66, sg_y - 12, sg_x + 66, sg_y - 10], fill=(244, 186, 62))
    stxt = "INS KURSURA · S20"
    sw, sh, sx_o, sy_o = text_wh(draw, stxt, fonts["sign"])
    draw.text((sg_x - sw * 0.5 - sx_o, sg_y - 2.5 - sh * 0.5 - sy_o), stxt, font=fonts["sign"], fill=(246, 249, 252))
    draw.rectangle([sg_x - 52, sg_y + 7, sg_x - 48, 542], fill=(208, 214, 218))
    draw.rectangle([sg_x + 48, sg_y + 7, sg_x + 52, 542], fill=(208, 214, 218))

    # Admiring visitors on the museum apron
    for vx_p, sh_c in ((-218, (234, 96, 76)), (-204, (246, 202, 62)), (88, (54, 162, 182)), (196, (244, 246, 248))):
        draw_person(draw, ox + vx_p, 541, sc=0.95, shirt=sh_c)


def draw_tenneti_park(draw, cx, t, pal, fonts):
    """Stop 5: Tenneti Park cliffside balconies, Gulmohar blooms & surf boulders (wx=6500)."""
    ox = 6500.0 - cx
    if ox < -500 or ox > W + 500:
        return
    warm = pal["warm"]
    foam = pal["foam"]

    # Wet coastal granite boulders resting right in the foaming Bay of Bengal surf
    boulders = (
        (-255, 488, 34, 18), (-198, 478, 28, 16), (-142, 492, 32, 16),
        (-52, 474, 38, 19), (22, 486, 30, 15), (96, 470, 42, 20),
        (168, 484, 34, 17), (235, 478, 36, 18), (288, 492, 28, 15),
    )
    for idx, (bx, by, rw, rh) in enumerate(boulders):
        px = ox + bx
        # Animated surging white foam collar around each wet rock
        pul = 0.5 + 0.5 * math.sin(t * 2.6 + idx * 0.9)
        draw.ellipse([px - rw * (1.18 + 0.14 * pul), by + rh * 0.15, px + rw * (1.18 + 0.14 * pul), by + rh * 0.95],
                     fill=rgba_i(foam, 165 + 55 * pul))
        # Dark wet granite base + warm sunlit crown facet
        draw.ellipse([px - rw, by - rh, px + rw, by + rh * 0.72], fill=warm_tint((58, 64, 72), warm, amt=0.16))
        draw.ellipse([px - rw * 0.72, by - rh * 0.88, px + rw * 0.78, by + rh * 0.12],
                     fill=warm_tint((104, 102, 96), warm, amt=0.26))
        # Animated bursting vertical whitewater sea-spray plumes on hero boulders
        if idx in (1, 3, 5, 7):
            sp = max(0.0, math.sin(t * 2.2 + idx * 1.45)) ** 1.8
            if sp > 0.08:
                for sx_o, sy_o, sr in ((-8, -14, 10), (4, -22, 12), (14, -12, 8)):
                    r_c = sr * sp
                    draw.ellipse([px + sx_o - r_c, by - rh + sy_o * sp - r_c,
                                  px + sx_o + r_c, by - rh + sy_o * sp + r_c],
                                 fill=rgba_i(foam, 195 * sp))

    # Tiered warm terracotta-sandstone seawall & arched cliffside viewing terraces
    draw.rectangle([ox - 295, 504, ox + 295, 544], fill=warm_tint((178, 114, 86), warm, amt=0.16))
    for ax in range(-260, 265, 52):
        draw.ellipse([ox + ax - 16, 512, ox + ax + 16, 540], fill=warm_tint((116, 72, 56), warm, amt=0.12))
        draw.rectangle([ox + ax - 16, 526, ox + ax + 16, 544], fill=warm_tint((116, 72, 56), warm, amt=0.12))
    # Lush emerald cliffside manicured park lawn & vivid magenta bougainvillea
    draw.polygon(
        [(ox - 304, 505), (ox - 282, 492), (ox + 282, 492), (ox + 304, 505)],
        fill=warm_tint((56, 138, 68), warm, amt=0.18),
    )
    for bx_f in range(-265, 270, 38):
        if abs(bx_f) < 58:
            continue
        draw.ellipse([ox + bx_f - 12, 488, ox + bx_f + 12, 502], fill=warm_tint((42, 112, 56), warm))
        draw.ellipse([ox + bx_f - 6, 489, ox + bx_f + 5, 497], fill=(224, 64, 116))

    # Crisp white balustrade railing along the oceanfront terrace
    draw.rectangle([ox - 298, 492, ox + 298, 495], fill=(244, 246, 246))
    draw.rectangle([ox - 298, 502, ox + 298, 506], fill=(236, 238, 238))
    for rx in range(-292, 296, 12):
        draw.line([(ox + rx, 494), (ox + rx, 503)], fill=(238, 242, 242), width=2)

    # Central curved white-pillared Tenneti Park viewing gazebo/pavilion
    gx, gy = ox, 495.0
    draw.rectangle([gx - 54, gy - 8, gx + 54, gy + 2], fill=(236, 238, 236))
    for px in (-44, -22, 0, 22, 44):
        draw.rectangle([gx + px - 2.5, gy - 42, gx + px + 2.5, gy - 8], fill=(246, 248, 248))
    draw.rectangle([gx - 58, gy - 47, gx + 58, gy - 41], fill=(242, 244, 242))
    draw.polygon([(gx - 62, gy - 47), (gx, gy - 70), (gx + 62, gy - 47)], fill=warm_tint((198, 76, 56), warm, amt=0.18))
    draw.ellipse([gx - 6, gy - 74, gx + 6, gy - 64], fill=(244, 198, 76))
    # Subtle park nameplate on frieze
    ptxt = "TENNETI PARK"
    pw, ph, px0, py0 = text_wh(draw, ptxt, fonts["sign"])
    draw.text((gx - pw * 0.5 - px0, gy - 44 - ph * 0.5 - py0), ptxt, font=fonts["sign"], fill=(44, 62, 74))

    # Sweeping white stone stairway curving from balcony down toward boulders
    for st_i in range(6):
        sy_s = 504 + st_i * 6.5
        sw_s = 32 + st_i * 4
        draw.rectangle([gx - sw_s, sy_s, gx + sw_s, sy_s + 5], fill=(228, 226, 220))
        draw.line([(gx - sw_s, sy_s + 5), (gx + sw_s, sy_s + 5)], fill=(154, 152, 146), width=1)

    # Iconic blooming coral-crimson Gulmohar (Flame-of-the-Forest) umbrella trees
    for tx, sc in ((-192.0, 1.05), (196.0, 0.98)):
        px, py = ox + tx, 496.0
        # Branching warm-brown trunk
        draw.line([(px, py), (px - 2 * sc, py - 38 * sc)], fill=(92, 66, 48), width=int(6 * sc))
        draw.line([(px - 2 * sc, py - 30 * sc), (px - 28 * sc, py - 50 * sc)], fill=(92, 66, 48), width=3)
        draw.line([(px - 1 * sc, py - 32 * sc), (px + 28 * sc, py - 50 * sc)], fill=(92, 66, 48), width=3)
        # Lush umbrella green foliage & radiant vermilion-coral flower clouds
        for cx_l, cy_l, rx_l, ry_l in ((-30, -52, 26, 15), (0, -60, 34, 18), (30, -52, 26, 15)):
            draw.ellipse([px + cx_l * sc - rx_l * sc, py + cy_l * sc - ry_l * sc,
                          px + cx_l * sc + rx_l * sc, py + cy_l * sc + ry_l * sc],
                         fill=warm_tint((46, 118, 56), warm))
        for cx_f, cy_f, rx_f, ry_f, fc in (
            (-32, -57, 20, 11, (236, 78, 52)), (-8, -66, 24, 13, (244, 96, 56)),
            (18, -64, 22, 12, (232, 72, 48)), (32, -56, 18, 10, (248, 118, 64)),
        ):
            draw.ellipse([px + cx_f * sc - rx_f * sc, py + cy_f * sc - ry_f * sc,
                          px + cx_f * sc + rx_f * sc, py + cy_f * sc + ry_f * sc],
                         fill=warm_tint(fc, warm, amt=0.14))

    # Park visitors enjoying the sea breeze
    for vx_p, sh_c in ((-108, (248, 248, 250)), (-95, (52, 148, 188)), (20, (242, 192, 56)), (118, (232, 88, 98))):
        draw_person(draw, ox + vx_p, 494, sc=0.92, shirt=sh_c)


def draw_rushikonda_beach(draw, cx, t, pal):
    """Stop 6: Rushikonda Blue Flag cove cabanas, boardwalk & pennant (wx=7880)."""
    ox = 7880.0 - cx
    if ox < -500 or ox > W + 500:
        return
    warm = pal["warm"]
    lamp = pal["lamp"]

    # Warm timber eco-beach boardwalk planks along the golden sand
    draw.rectangle([ox - 310, 528, ox + 310, 542], fill=warm_tint((152, 108, 72), warm, amt=0.22))
    for px in range(-302, 306, 14):
        draw.line([(ox + px, 528), (ox + px, 542)], fill=(104, 72, 48), width=1)

    # Three cozy thatched-roof timber beach cabanas with glowing golden lanterns
    for bx, by, sc in ((-255, 514, 0.96), (-12, 504, 1.06), (222, 514, 0.98)):
        px = ox + bx
        draw.ellipse([px - 42 * sc, by + 6 * sc, px + 42 * sc, by + 16 * sc], fill=(116, 82, 54, 115))
        for p_dx in (-26, 26):
            draw.line([(px + p_dx * sc, by + 10 * sc), (px + p_dx * sc, by - 26 * sc)], fill=(112, 76, 48), width=3)
        # Wooden sun deck bench underneath
        draw.rectangle([px - 22 * sc, by + 2 * sc, px + 22 * sc, by + 8 * sc], fill=(144, 98, 62))
        # Conical golden thatch roof
        draw.polygon(
            [(px - 44 * sc, by - 22 * sc), (px, by - 54 * sc), (px + 44 * sc, by - 22 * sc)],
            fill=warm_tint((188, 142, 74), warm, amt=0.25),
        )
        draw.polygon(
            [(px, by - 54 * sc), (px + 44 * sc, by - 22 * sc), (px + 12 * sc, by - 22 * sc)],
            fill=warm_tint((148, 106, 52), warm, amt=0.22),
        )
        # Warm glowing fairy/lantern bulbs under eaves at golden hour
        if lamp > 0.08:
            for l_dx in (-24, -12, 0, 12, 24):
                lx_c, ly_c = px + l_dx * sc, by - 20 * sc
                draw.ellipse([lx_c - 6, ly_c - 6, lx_c + 6, ly_c + 6], fill=(255, 206, 104, int(115 * lamp)))
                draw.ellipse([lx_c - 2, ly_c - 2, lx_c + 2, ly_c + 2], fill=(255, 244, 192, int(235 * lamp)))

    # Colorful leaning surfboards beside central cabana
    for s_dx, ang_x, scol in ((42, 5, (38, 178, 182)), (52, 8, (246, 184, 54)), (62, 10, (236, 92, 68))):
        sbx = ox + s_dx
        draw.polygon(
            [(sbx - 4, 514), (sbx + ang_x - 3, 476), (sbx + ang_x + 1, 470), (sbx + ang_x + 4, 476), (sbx + 3, 514)],
            fill=scol,
        )

    # Iconic waving Blue Flag certified eco-beach pennant on white mast
    fx, fy = ox - 142.0, 530.0
    draw.line([(fx, fy), (fx, fy - 98)], fill=(242, 244, 246), width=3)
    draw.ellipse([fx - 3, fy - 102, fx + 3, fy - 96], fill=(248, 212, 92))
    fw = math.sin(t * 4.8) * 2.8
    draw.polygon(
        [(fx + 1, fy - 95), (fx + 18, fy - 95 + fw * 0.6), (fx + 36, fy - 92 - fw * 0.4),
         (fx + 36, fy - 76 - fw * 0.4), (fx + 18, fy - 73 + fw * 0.6), (fx + 1, fy - 73)],
        fill=(24, 114, 204),
    )
    # Crisp white wave circle motif on the Blue Flag
    draw.ellipse([fx + 12, fy - 89 + fw * 0.3, fx + 24, fy - 77 + fw * 0.3], outline=(248, 252, 255), width=2)
    draw.line([(fx + 14, fy - 83 + fw * 0.3), (fx + 22, fy - 83 + fw * 0.3)], fill=(248, 252, 255), width=1)

    # Silhouetted couples & families gazing at the golden sunset cove
    sil = warm_tint((44, 38, 48), warm, amt=0.14)
    for px_s, py_s in ((-92, 528), (-81, 528), (112, 496), (124, 498), (134, 502)):
        sc_p = 0.72 if px_s == 134 else 0.96
        draw_person(draw, ox + px_s, py_s, sc=sc_p, shirt=sil, legs=sil)


# ---------------------------------------------------------------------------
# Swaying Coconut Palm Trees, Promenade Seawall, Street Lamps & Beach Road
# ---------------------------------------------------------------------------

def draw_palm_tree(draw, sx, base_y, scale, lean, phase, t, pal, fg_dark=False):
    """Graceful arching coconut palm with segmented trunk & waving pinnate fronds."""
    if sx < -180 or sx > W + 180:
        return
    warm = pal["warm"]
    h = 152.0 * scale
    sway = math.sin(t * 1.85 + phase) * 8.5 * scale
    top_x = sx + lean * h + sway
    top_y = base_y - h

    # Curved tapered trunk built from smooth quadratic Bezier quads
    n_seg = 10
    ctrl_x = sx + lean * h * 0.25 + sway * 0.22
    ctrl_y = base_y - h * 0.56
    trunk_pts = []
    for i in range(n_seg + 1):
        u = i / float(n_seg)
        inv = 1.0 - u
        px = inv * inv * sx + 2.0 * inv * u * ctrl_x + u * u * top_x
        py = inv * inv * base_y + 2.0 * inv * u * ctrl_y + u * u * top_y
        w = (6.8 - 3.9 * u) * scale
        trunk_pts.append((px, py, w))

    t_dark = (28, 34, 32) if fg_dark else warm_tint((102, 78, 56), warm, amt=0.22)
    t_lit = (42, 50, 44) if fg_dark else warm_tint((136, 106, 76), warm, amt=0.28)
    for i in range(n_seg):
        x0, y0, w0 = trunk_pts[i]
        x1, y1, w1 = trunk_pts[i + 1]
        col = t_lit if (i % 2 == 0) else t_dark
        draw.polygon([(x0 - w0, y0), (x0 + w0, y0), (x1 + w1, y1), (x1 - w1, y1)], fill=col)

    # Cluster of tiny coconuts tucked under the crown
    nut_c = (32, 34, 28) if fg_dark else warm_tint((98, 78, 42), warm, amt=0.18)
    for dx_n, dy_n in ((-5, 4), (4, 5), (0, 8)):
        r_n = 3.8 * scale
        draw.ellipse([top_x + dx_n * scale - r_n, top_y + dy_n * scale - r_n,
                      top_x + dx_n * scale + r_n, top_y + dy_n * scale + r_n], fill=nut_c)

    # 10 feathered arching pinnate fronds waving gently in the sea breeze
    f_angles = (-2.95, -2.55, -2.12, -1.72, -1.32, -0.92, -0.50, -0.14, 0.22, -3.22)
    c_back = (22, 46, 36) if fg_dark else warm_tint((30, 84, 50), warm, amt=0.16)
    c_mid = (28, 60, 44) if fg_dark else warm_tint((46, 118, 60), warm, amt=0.20)
    c_lit = (42, 78, 52) if fg_dark else warm_tint((74, 148, 68), warm, amt=0.26)

    for fi, ang in enumerate(f_angles):
        flen = (58.0 + (fi % 3) * 10.0) * scale
        f_sway = math.sin(t * 2.3 + phase + fi * 0.65) * 0.11
        ca = math.cos(ang + f_sway)
        sa = math.sin(ang + f_sway)
        droop = (22.0 + 14.0 * abs(ca)) * scale
        col = c_back if fi in (0, 3, 6, 9) else (c_lit if fi in (2, 5, 7) else c_mid)
        spine = []
        for s_i in range(8):
            u = s_i / 7.0
            fx = top_x + ca * flen * u
            fy = top_y + sa * flen * u + droop * (u * u)
            spine.append((fx, fy))
        draw.line(spine, fill=col, width=max(1, int(round(2.4 * scale))))
        # Feathered hanging pinnate leaflets along each frond
        for s_i in range(1, 7):
            u = s_i / 7.0
            fx, fy = spine[s_i]
            nx, ny = spine[s_i + 1]
            leaf_len = (16.5 * math.sin(u * math.pi) + 4.5) * scale
            dx_l = (nx - fx) * 0.45
            # Lower drooping blade
            draw.polygon(
                [(fx, fy), (fx + dx_l + ca * 4 * scale, fy + leaf_len), (nx, ny)],
                fill=col,
            )
            # Shorter upper blade for airy crown fullness
            if abs(ca) < 0.88:
                draw.polygon(
                    [(fx, fy), (fx - sa * leaf_len * 0.55, fy + ca * leaf_len * 0.35), (nx, ny)],
                    fill=col,
                )


def draw_vehicle(draw, v, sx, pal):
    lane = v["lane"]
    sc = 0.88 if lane == 0 else 1.04
    base_y = 612.0 if lane == 0 else 642.0
    facing = 1.0 if v["speed"] >= 0 else -1.0
    warm = pal["warm"]
    lamp = pal["lamp"]
    col = warm_tint(v["col"], warm, amt=0.18)

    # Soft asphalt ground shadow
    sw = (22 if v["kind"] == "scooter" else (28 if v["kind"] == "auto" else 44)) * sc
    draw.ellipse([sx - sw, base_y - 3 * sc, sx + sw, base_y + 4 * sc], fill=(16, 20, 26, 145))

    def px(dx):
        return sx + dx * facing * sc

    if v["kind"] == "car":
        body = [
            (px(-40), base_y - 4 * sc), (px(-40), base_y - 16 * sc),
            (px(-24), base_y - 19 * sc), (px(-13), base_y - 31 * sc),
            (px(14), base_y - 31 * sc), (px(26), base_y - 19 * sc),
            (px(41), base_y - 15 * sc), (px(41), base_y - 4 * sc),
        ]
        draw.polygon(body, fill=col)
        # Tinted windows
        win = [
            (px(-19), base_y - 19 * sc), (px(-11), base_y - 28 * sc),
            (px(12), base_y - 28 * sc), (px(21), base_y - 19 * sc),
        ]
        draw.polygon(win, fill=(52, 74, 94))
        draw.line([(px(1), base_y - 28 * sc), (px(1), base_y - 19 * sc)], fill=col, width=2)
        # Wheels with bright alloy hubs
        for wx_o in (-24, 24):
            cx_w = px(wx_o)
            draw.ellipse([cx_w - 7.5 * sc, base_y - 11 * sc, cx_w + 7.5 * sc, base_y + 3 * sc], fill=(24, 28, 34))
            draw.ellipse([cx_w - 3.8 * sc, base_y - 7.5 * sc, cx_w + 3.8 * sc, base_y - 0.5 * sc], fill=(184, 192, 198))
        # Subtle headlight & tail-light glow at golden hour
        if lamp > 0.12:
            hx = px(41)
            draw.polygon([(hx, base_y - 12 * sc), (hx + facing * 64 * sc, base_y - 20 * sc),
                          (hx + facing * 64 * sc, base_y + 2 * sc)], fill=(255, 238, 168, int(68 * lamp)))
        draw.rectangle([min(px(38), px(42)), base_y - 14 * sc, max(px(38), px(42)), base_y - 9 * sc], fill=(255, 244, 188))
        draw.rectangle([min(px(-42), px(-38)), base_y - 14 * sc, max(px(-42), px(-38)), base_y - 9 * sc], fill=(224, 58, 48))

    elif v["kind"] == "auto":
        # Classic Indian yellow-and-black three-wheeler auto-rickshaw
        draw.polygon(
            [(px(-24), base_y - 4 * sc), (px(-24), base_y - 22 * sc),
             (px(10), base_y - 22 * sc), (px(24), base_y - 14 * sc),
             (px(24), base_y - 4 * sc)],
            fill=(28, 32, 38),
        )
        draw.polygon(
            [(px(-23), base_y - 22 * sc), (px(-20), base_y - 36 * sc),
             (px(12), base_y - 36 * sc), (px(18), base_y - 21 * sc)],
            fill=col,
        )
        # Side & front open passenger windows
        draw.rectangle([min(px(-14), px(6)), base_y - 32 * sc, max(px(-14), px(6)), base_y - 20 * sc], fill=(56, 70, 82))
        draw.line([(px(-23), base_y - 11 * sc), (px(23), base_y - 11 * sc)], fill=col, width=3)
        for wx_o in (-16, 16):
            cx_w = px(wx_o)
            draw.ellipse([cx_w - 5.5 * sc, base_y - 9 * sc, cx_w + 5.5 * sc, base_y + 2 * sc], fill=(20, 24, 28))
            draw.ellipse([cx_w - 2.4 * sc, base_y - 6 * sc, cx_w + 2.4 * sc, base_y - 1 * sc], fill=(176, 182, 188))
        if lamp > 0.12:
            hx = px(24)
            draw.polygon([(hx, base_y - 11 * sc), (hx + facing * 48 * sc, base_y - 18 * sc),
                          (hx + facing * 48 * sc, base_y + 1 * sc)], fill=(255, 236, 158, int(62 * lamp)))

    else:
        # Vintage coastal scooter with cheerful rider
        for wx_o in (-12, 12):
            cx_w = px(wx_o)
            draw.ellipse([cx_w - 5 * sc, base_y - 9 * sc, cx_w + 5 * sc, base_y + 1 * sc], fill=(24, 28, 34))
            draw.ellipse([cx_w - 2 * sc, base_y - 6 * sc, cx_w + 2 * sc, base_y - 2 * sc], fill=(196, 202, 206))
        draw.polygon(
            [(px(-16), base_y - 6 * sc), (px(-14), base_y - 16 * sc),
             (px(4), base_y - 14 * sc), (px(11), base_y - 26 * sc),
             (px(15), base_y - 24 * sc), (px(13), base_y - 6 * sc)],
            fill=col,
        )
        # Rider silhouette + helmet
        draw.line([(px(-4), base_y - 16 * sc), (px(-2), base_y - 31 * sc)], fill=(244, 240, 232), width=int(5 * sc))
        draw.line([(px(-1), base_y - 28 * sc), (px(10), base_y - 25 * sc)], fill=(244, 240, 232), width=2)
        draw.ellipse([px(-3) - 4.5 * sc, base_y - 40 * sc, px(-3) + 4.5 * sc, base_y - 31 * sc], fill=(238, 108, 72))


def draw_promenade_and_road(draw, cx, t, pal):
    warm = pal["warm"]
    lamp = pal["lamp"]

    # Soft cast shadow of seawall on golden sand
    draw.rectangle([0, SEAWALL_Y - 3, W, SEAWALL_Y + 3], fill=(112, 92, 68, 92))
    # Stone-faced coastal seawall & recessed cap
    draw.rectangle([0, SEAWALL_Y, W, SEAWALL_Y + 11], fill=warm_tint((188, 178, 162), warm, amt=0.18))
    draw.rectangle([0, SEAWALL_Y, W, SEAWALL_Y + 3], fill=warm_tint((228, 222, 210), warm, amt=0.18))
    # Paved salmon-buff Beach Road pedestrian promenade
    draw.rectangle([0, SEAWALL_Y + 10, W, ROAD_Y - 5], fill=warm_tint((204, 190, 172), warm, amt=0.22))
    # Subtle expansion joints along the promenade paving
    joint_off = -(cx % 48.0)
    jx = joint_off
    while jx < W + 48:
        draw.line([(jx, SEAWALL_Y + 10), (jx - 6, ROAD_Y - 5)], fill=warm_tint((168, 154, 138), warm, amt=0.18), width=1)
        jx += 48.0

    # Sleek low coastal safety railing & stone bollards along sea edge
    draw.line([(0, SEAWALL_Y - 9), (W, SEAWALL_Y - 9)], fill=warm_tint((222, 226, 228), warm, amt=0.16), width=2)
    b_off = -(cx % 64.0)
    bx = b_off
    while bx < W + 64:
        draw.rectangle([bx - 2, SEAWALL_Y - 12, bx + 2, SEAWALL_Y + 2], fill=warm_tint((174, 172, 166), warm, amt=0.16))
        bx += 64.0

    # Iconic Vizag black-and-white painted granite roadside curb blocks
    cb_w = 34.0
    start_idx = int(math.floor(cx / cb_w))
    for i in range(start_idx, start_idx + int(W / cb_w) + 3):
        x0 = i * cb_w - cx
        ccol = warm_tint((236, 236, 232), warm, amt=0.18) if (i % 2 == 0) else (44, 48, 54)
        draw.rectangle([x0, ROAD_Y - 6, x0 + cb_w + 0.5, ROAD_Y], fill=ccol)

    # Occasional strolling walkers / joggers along the breezy promenade
    walk_specs = (
        (680, 14, (236, 98, 76)), (1680, -12, (42, 148, 176)), (2840, 16, (244, 192, 56)),
        (4340, -14, (226, 86, 122)), (5760, 15, (246, 248, 250)), (7120, -12, (62, 158, 118)),
    )
    for wx0, spd, sh_c in walk_specs:
        px = wx0 + spd * t - cx
        if -30 < px < W + 30:
            bob = abs(math.sin(t * 5.2 + wx0)) * 1.4
            draw_person(draw, px, ROAD_Y - 12 - bob, sc=1.05, shirt=sh_c)

    # Midground swaying coconut palms anchored cleanly along promenade strip
    for p_wx, p_sc, p_lean, p_ph in PALM_SPECS:
        draw_palm_tree(draw, p_wx - cx, SEAWALL_Y + 14.0, p_sc, p_lean, p_ph, t, pal, fg_dark=False)

    # Visakhapatnam Beach Road smooth multi-band asphalt gradient
    road_bands = (
        (ROAD_Y, 608, warm_tint((62, 68, 76), warm, target=(126, 92, 74), amt=0.28)),
        (608, 636, warm_tint((50, 56, 64), warm, target=(108, 78, 66), amt=0.25)),
        (636, 672, warm_tint((40, 46, 54), warm, target=(88, 64, 58), amt=0.22)),
        (672, H, warm_tint((30, 36, 44), warm, target=(64, 48, 46), amt=0.18)),
    )
    for y0, y1, rcol in road_bands:
        draw.rectangle([0, y0, W, y1], fill=rcol)

    # Crisp edge shoulder line & scrolling dashed white center divider
    draw.line([(0, ROAD_Y + 3), (W, ROAD_Y + 3)], fill=rgba_i(warm_tint((240, 212, 108), warm, amt=0.2), 185), width=2)
    dash_step = 92.0
    d0 = -(cx % dash_step)
    dx = d0
    while dx < W + dash_step:
        draw.rectangle([dx, 616, dx + 46, 619], fill=rgba_i(warm_tint((238, 240, 242), warm, amt=0.22), 205))
        dx += dash_step

    # Iconic curved double-arm coastal promenade street lamps (spaced every 260px)
    lamp_step = 260.0
    l0 = int(math.floor((cx - 80) / lamp_step))
    pole_c = warm_tint((54, 62, 72), warm, amt=0.12)
    for li in range(l0, l0 + int(W / lamp_step) + 3):
        lx = li * lamp_step - cx
        if lx < -90 or lx > W + 90:
            continue
        ly_base = ROAD_Y - 12.0
        ly_top = ly_base - 92.0
        draw.rectangle([lx - 4, ly_base - 6, lx + 4, ly_base], fill=pole_c)
        draw.line([(lx, ly_base - 6), (lx, ly_top)], fill=pole_c, width=3)
        # Graceful curved dual arms (one over beach promenade, one over Beach Road)
        for side in (-1, 1):
            ax = lx + side * 19.0
            draw.line([(lx, ly_top + 6), (lx + side * 9, ly_top - 4), (ax, ly_top - 2)], fill=pole_c, width=2)
            bulb_c = mix_c((226, 232, 236), (255, 238, 168), max(0.15, lamp))
            draw.ellipse([ax - 4, ly_top - 2, ax + 4, ly_top + 4], fill=bulb_c)
            if lamp > 0.05:
                draw.ellipse([ax - 24, ly_top - 20, ax + 24, ly_top + 26], fill=(255, 202, 98, int(52 * lamp)))
                draw.ellipse([ax - 11, ly_top - 9, ax + 11, ly_top + 13], fill=(255, 234, 152, int(98 * lamp)))
        # Warm golden lamp reflection pool on dark asphalt at twilight
        if lamp > 0.12:
            draw.ellipse([lx - 46, ROAD_Y + 6, lx + 46, ROAD_Y + 46], fill=(255, 196, 98, int(34 * lamp)))

    # Smoothly gliding coastal vehicles (far lane first, then near lane)
    for lane_id in (0, 1):
        for v in VEHICLES:
            if v["lane"] != lane_id:
                continue
            sx = v["wx0"] + v["speed"] * t - cx
            if -120 < sx < W + 120:
                draw_vehicle(draw, v, sx, pal)


def draw_seagulls(draw, cx, t, pal):
    col = rgba_i(warm_tint((250, 252, 254), pal["warm"], amt=0.25), 228)
    for wx0, y0, spd, amp, freq, ph, sc in SEAGULLS:
        sx = (wx0 + spd * t) - cx * 0.85
        if sx < -40 or sx > W + 40:
            continue
        bob = math.sin(t * 1.4 + ph) * 3.5
        flap = math.sin(t * freq + ph) * amp * sc
        sy = y0 + bob
        span = 11.5 * sc
        pts = [
            (sx - span, sy - flap),
            (sx - span * 0.45, sy - 3.6 * sc - flap * 0.25),
            (sx, sy + 0.8 * sc),
            (sx + span * 0.45, sy - 3.6 * sc - flap * 0.25),
            (sx + span, sy - flap),
        ]
        draw.line(pts, fill=col, width=max(1, int(round(1.9 * sc))))


def draw_foreground_palms(draw, cx, t, pal):
    """Sparse dark-emerald parallax framing palms between stops for cinematic depth."""
    fg_x = (1780.0, 3440.0, 5260.0, 7040.0, 8860.0)
    par_cx = cx * 1.24
    for idx, wx in enumerate(fg_x):
        sx = wx - par_cx
        if sx < -200 or sx > W + 200:
            continue
        draw_palm_tree(draw, sx, H + 30.0, 1.55, 0.16 if idx % 2 == 0 else -0.16, idx * 1.3, t, pal, fg_dark=True)


# ---------------------------------------------------------------------------
# Editorial Title Cards, Stop Callouts, Compass Odometer & Route Progress Rail
# ---------------------------------------------------------------------------

def draw_hud(draw, t, cx, fonts):
    stop_cam_xs = [s["cam_x"] for s in STOPS]
    stop_kms = [s["km"] for s in STOPS]
    stop_idxs = [float(i) for i in range(len(STOPS))]
    prog = float(np.interp(cx, stop_cam_xs, stop_idxs))
    cur_km = float(np.interp(cx, stop_cam_xs, stop_kms))

    # --- 1. Opening Editorial Title Overlay (upper-left open sky, 0.15s - 2.35s) ---
    a_open = pulse_window(t, 0.12, 2.38, fade=0.45)
    if a_open > 0.01:
        slide = (1.0 - smoothstep(0.12, 0.72, t)) * 12.0
        tx, ty = 52.0, 44.0 + slide
        eyebrow = "ANDHRA PRADESH  ·  BAY OF BENGAL"
        draw_text_shadow(draw, (tx, ty), eyebrow, fonts["eyebrow"], (255, 232, 168, int(242 * a_open)), int(130 * a_open), 1)
        draw_text_shadow(draw, (tx, ty + 18), "VISAKHAPATNAM", fonts["hero"], (255, 255, 255, int(252 * a_open)), int(150 * a_open), 2)
        rule_w = 186.0 * smoothstep(0.20, 0.90, t)
        draw.rectangle([tx, ty + 84, tx + rule_w, ty + 87], fill=(255, 214, 120, int(235 * a_open)))
        sub = "Beach Road  —  Dolphin's Nose to Rushikonda  ·  22 km"
        draw_text_shadow(draw, (tx, ty + 96), sub, fonts["hero_sub"], (242, 248, 252, int(244 * a_open)), int(135 * a_open), 1)

    # --- 2. Floating Landmark Callout Card (top-left, one crisp stop at a time) ---
    for s in STOPS:
        a_s = pulse_window(t, s["t_in"], s["t_out"], fade=0.38)
        if a_s <= 0.01:
            continue
        slide = (1.0 - smoothstep(s["t_in"], s["t_in"] + 0.42, t)) * 10.0
        x0, y0 = 44.0, 28.0 + slide
        meta = f"{s['num']} / 06   ·   KM {s['km']:.1f}   ·   {s['coords']}"
        mw, _, _, _ = text_wh(draw, meta, fonts["card_meta"])
        tw, _, _, _ = text_wh(draw, s["name"], fonts["card_title"])
        gw, _, _, _ = text_wh(draw, s["tagline"], fonts["card_tag"])
        cw = max(mw, tw, gw) + 46.0
        ch = 78.0
        # Frosted dark-coastal glass card with thin crisp rim & colored left accent
        draw.rounded_rectangle(
            [x0, y0, x0 + cw, y0 + ch],
            radius=10,
            fill=(10, 26, 40, int(172 * a_s)),
            outline=(255, 255, 255, int(48 * a_s)),
            width=1,
        )
        ac = s["accent"]
        draw.rounded_rectangle(
            [x0 + 10, y0 + 12, x0 + 14.5, y0 + ch - 12],
            radius=2,
            fill=(ac[0], ac[1], ac[2], int(245 * a_s)),
        )
        draw.text((x0 + 26, y0 + 11), meta, font=fonts["card_meta"], fill=(ac[0], ac[1], ac[2], int(235 * a_s)))
        draw.text((x0 + 26, y0 + 25), s["name"], font=fonts["card_title"], fill=(255, 255, 255, int(250 * a_s)))
        draw.text((x0 + 26, y0 + 55), s["tagline"], font=fonts["card_tag"], fill=(214, 228, 238, int(235 * a_s)))

    # --- 3. Top-Right Live Compass & Odometer Pill ---
    a_hud = smoothstep(0.18, 0.75, t) * (1.0 - smoothstep(DURATION - 0.65, DURATION - 0.08, t))
    if a_hud > 0.01:
        px0, py0, px1, py1 = W - 186.0, 28.0, W - 40.0, 62.0
        draw.rounded_rectangle(
            [px0, py0, px1, py1],
            radius=17,
            fill=(10, 26, 40, int(156 * a_hud)),
            outline=(255, 255, 255, int(44 * a_hud)),
            width=1,
        )
        # Tiny geometric compass north-northeast arrow
        ccx, ccy = px0 + 19.0, py0 + 17.0
        draw.ellipse([ccx - 8, ccy - 8, ccx + 8, ccy + 8], outline=(255, 255, 255, int(130 * a_hud)), width=1)
        draw.polygon([(ccx + 2.5, ccy - 5.5), (ccx - 3.5, ccy + 2.5), (ccx + 0.5, ccy + 1.5)],
                     fill=(255, 198, 92, int(240 * a_hud)))
        draw.text((px0 + 34, py0 + 10.5), "NNE", font=fonts["odo_lbl"], fill=(178, 212, 226, int(220 * a_hud)))
        draw.line([(px0 + 66, py0 + 10), (px0 + 66, py0 + 24)], fill=(255, 255, 255, int(60 * a_hud)), width=1)
        odo_txt = f"{cur_km:4.1f} km"
        draw.text((px0 + 76, py0 + 9.0), odo_txt, font=fonts["odo"], fill=(255, 255, 255, int(246 * a_hud)))

    # --- 4. Bottom Frosted 6-Stop Route Progress Rail ---
    if a_hud > 0.01:
        rx0, ry0, rx1, ry1 = 92.0, 658.0, W - 92.0, 704.0
        draw.rounded_rectangle(
            [rx0, ry0, rx1, ry1],
            radius=12,
            fill=(9, 22, 34, int(178 * a_hud)),
            outline=(255, 255, 255, int(42 * a_hud)),
            width=1,
        )
        tx0, tx1, ty_line = rx0 + 62.0, rx1 - 62.0, ry0 + 16.0
        span = tx1 - tx0
        # Base inactive track
        draw.line([(tx0, ty_line), (tx1, ty_line)], fill=(255, 255, 255, int(58 * a_hud)), width=2)
        # Filled glowing coastal progress line
        fill_x = tx0 + span * clamp(prog / 5.0, 0.0, 1.0)
        if fill_x > tx0 + 1.0:
            draw.line([(tx0, ty_line), (fill_x, ty_line)], fill=(66, 216, 206, int(115 * a_hud)), width=5)
            draw.line([(tx0, ty_line), (fill_x, ty_line)], fill=(255, 218, 128, int(240 * a_hud)), width=2)

        active_i = int(round(clamp(prog, 0.0, 5.0)))
        pulse = 0.5 + 0.5 * math.sin(t * 5.2)
        for i, s in enumerate(STOPS):
            nx = tx0 + span * (i / 5.0)
            is_act = (i == active_i)
            is_done = (i <= prog + 0.04)
            ac = s["accent"]
            if is_act:
                rr = 7.5 + 2.5 * pulse
                draw.ellipse([nx - rr, ty_line - rr, nx + rr, ty_line + rr],
                             fill=(ac[0], ac[1], ac[2], int(85 * a_hud)))
                draw.ellipse([nx - 5.2, ty_line - 5.2, nx + 5.2, ty_line + 5.2],
                             fill=(255, 255, 255, int(252 * a_hud)),
                             outline=(ac[0], ac[1], ac[2], int(250 * a_hud)), width=2)
            elif is_done:
                draw.ellipse([nx - 4.0, ty_line - 4.0, nx + 4.0, ty_line + 4.0],
                             fill=(255, 218, 128, int(242 * a_hud)))
            else:
                draw.ellipse([nx - 3.5, ty_line - 3.5, nx + 3.5, ty_line + 3.5],
                             fill=(110, 140, 158, int(190 * a_hud)))

            f_lbl = fonts["rail_act"] if is_act else fonts["rail"]
            lw, _, lx0, _ = text_wh(draw, s["short"], f_lbl)
            l_col = (
                (255, 255, 255, int(250 * a_hud))
                if is_act
                else ((220, 232, 240, int(212 * a_hud)) if is_done else (156, 178, 192, int(178 * a_hud)))
            )
            draw.text((nx - lw * 0.5 - lx0, ty_line + 9.0), s["short"], font=f_lbl, fill=l_col)

    # --- 5. Golden-Hour Finale Title Card (22.05s - 23.90s, centered high above cove) ---
    a_end = pulse_window(t, 22.00, 23.95, fade=0.48)
    if a_end > 0.01:
        ey = "THE JEWEL OF THE EAST COAST"
        ew, _, ex0, _ = text_wh(draw, ey, fonts["eyebrow"])
        draw_text_shadow(draw, (W * 0.5 - ew * 0.5 - ex0, 74), ey, fonts["eyebrow"],
                         (255, 228, 162, int(240 * a_end)), int(130 * a_end), 1)
        mt = "VISAKHAPATNAM BEACH ROAD"
        mw, _, mx0, _ = text_wh(draw, mt, fonts["outro"])
        draw_text_shadow(draw, (W * 0.5 - mw * 0.5 - mx0, 96), mt, fonts["outro"],
                         (255, 255, 255, int(252 * a_end)), int(155 * a_end), 2)
        rw = 140.0 * smoothstep(22.05, 22.70, t)
        draw.rectangle([W * 0.5 - rw * 0.5, 149, W * 0.5 + rw * 0.5, 151.5],
                       fill=(255, 206, 114, int(235 * a_end)))
        sb = "Dolphin's Nose  ·  RK Beach  ·  INS Kursura  ·  Kailasagiri  ·  Tenneti Park  ·  Rushikonda"
        sw, _, sx0, _ = text_wh(draw, sb, fonts["outro_sub"])
        draw_text_shadow(draw, (W * 0.5 - sw * 0.5 - sx0, 161), sb, fonts["outro_sub"],
                         (248, 240, 228, int(240 * a_end)), int(135 * a_end), 1)


# ---------------------------------------------------------------------------
# Main Render & Direct FFmpeg Pipe Pipeline
# ---------------------------------------------------------------------------

def render_frame(frame_idx, engine, fonts):
    t = frame_idx / float(FPS)
    cx = camera_x(t)
    pal = palette_at(t)

    img = engine.render_base(t, cx, pal)
    draw = ImageDraw.Draw(img, "RGBA")

    draw_clouds(draw, cx, t, pal)
    draw_distant_ridge(draw, cx, pal)
    draw_dolphins_nose(draw, cx, t, pal)
    draw_kailasagiri(draw, cx, t, pal, fonts)
    draw_rushikonda_hills(draw, cx, t, pal)
    draw_sea_craft(draw, cx, t, pal)
    draw_beach_and_surf(draw, cx, t, pal)
    draw_rk_beach(draw, cx, t, pal)
    draw_ins_kursura(draw, cx, t, pal, fonts)
    draw_tenneti_park(draw, cx, t, pal, fonts)
    draw_rushikonda_beach(draw, cx, t, pal)
    draw_promenade_and_road(draw, cx, t, pal)
    draw_seagulls(draw, cx, t, pal)
    draw_foreground_palms(draw, cx, t, pal)

    # Subtle vignette before HUD so typography remains crisp and luminous
    img = engine.apply_vignette(img)
    hud_draw = ImageDraw.Draw(img, "RGBA")
    draw_hud(hud_draw, t, cx, fonts)

    arr = np.asarray(img, dtype=np.uint8)

    # Smooth cinema fade-in (0.40s) and fade-out (0.50s) to deep coastal navy
    fade = smoothstep(0.0, 0.40, t) * (1.0 - smoothstep(DURATION - 0.50, DURATION, t))
    if fade < 0.999:
        bg = np.array([8.0, 22.0, 36.0], dtype=np.float32)[None, None, :]
        arr = np.clip(arr.astype(np.float32) * fade + bg * (1.0 - fade), 0.0, 255.0).astype(np.uint8)

    return arr.tobytes()


def main():
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = FFMPEG_BIN if os.path.exists(FFMPEG_BIN) else (shutil.which("ffmpeg") or FFMPEG_BIN)
    if not os.path.exists(ffmpeg_bin):
        raise FileNotFoundError(f"ffmpeg not found at {FFMPEG_BIN}")

    fonts = load_fonts()
    engine = BackdropEngine()

    tmp_file = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    wav_path = Path(tmp_file.name)
    tmp_file.close()

    try:
        synthesize_audio(wav_path)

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
            "-preset", "medium",
            "-crf", "19",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ac", "2",
            "-ar", str(SAMPLE_RATE),
            "-movflags", "+faststart",
            "-shortest",
            str(out_path),
        ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for f_idx in range(TOTAL_FRAMES):
                raw = render_frame(f_idx, engine, fonts)
                proc.stdin.write(raw)
        except BrokenPipeError:
            err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
            proc.wait()
            raise RuntimeError(f"ffmpeg closed stdin early: {err}")
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()

        stderr_msg = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with code {ret}: {stderr_msg}")

        print(f"Rendered {TOTAL_FRAMES} frames ({DURATION:.1f}s @ {FPS} fps) -> {out_path}")
    finally:
        if wav_path.exists():
            wav_path.unlink()


if __name__ == "__main__":
    main()
