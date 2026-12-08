#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FABLE 5.2 — Maximum Capability Procedural Showcase Reel
Full HD (1920x1080) @ 30fps, 22.0 seconds, with synchronized 48kHz stereo soundtrack.
Pure local procedural rendering via NumPy + Pillow piped directly to ffmpeg -> output.mp4.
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# =============================================================================
# GLOBAL CONFIGURATION
# =============================================================================
WIDTH = 1920
HEIGHT = 1080
FPS = 30
DURATION = 22.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 660 frames

# Quarter-res atmospheric shader & bloom buffer (exact 16:9)
SW = 480
SH = 270

AUDIO_SR = 48000
AUDIO_SAMPLES = int(round(DURATION * AUDIO_SR))

RESAMPLE_BILINEAR = getattr(getattr(Image, "Resampling", Image), "BILINEAR")
RESAMPLE_BICUBIC = getattr(getattr(Image, "Resampling", Image), "BICUBIC")

RNG = np.random.default_rng(52026)

# Precomputed aspect-corrected coordinate grids at (SH, SW)
_xs = np.linspace(-WIDTH / HEIGHT, WIDTH / HEIGHT, SW, dtype=np.float32)
_ys = np.linspace(-1.0, 1.0, SH, dtype=np.float32)
GX, GY = np.meshgrid(_xs, _ys)
GR = np.sqrt(GX * GX + GY * GY) + 1e-6
GA = np.arctan2(GY, GX)

# Precomputed cinema vignette (full-res, float32)
_vx = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
_vy = np.linspace(-1.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
_vr2 = _vx * _vx * 0.72 + _vy * _vy * 0.92
VIGNETTE = np.clip(1.0 - 0.34 * (_vr2 ** 1.35), 0.56, 1.0).astype(np.float32)[:, :, None]

# Precomputed organic film grain sheet (sliced per frame for zero RNG overhead)
GRAIN_SHEET = RNG.normal(0.0, 2.6, size=(HEIGHT + 128, WIDTH + 128)).astype(np.float32)

# Precomputed starfield for Act 4 twilight sky
_star_n = 320
STARS_X = RNG.uniform(0.0, WIDTH, _star_n).astype(np.float32)
STARS_Y = RNG.uniform(0.0, HEIGHT * 0.52, _star_n).astype(np.float32)
STARS_R = RNG.choice([1.0, 1.2, 1.6, 2.2], size=_star_n, p=[0.55, 0.25, 0.14, 0.06]).astype(np.float32)
STARS_PHASE = RNG.uniform(0.0, math.tau, _star_n).astype(np.float32)
STARS_TINT = RNG.uniform(0.0, 1.0, _star_n).astype(np.float32)

# Precomputed drifting atmospheric embers for Acts 1, 4, 5
_ember_n = 110
EMBERS_X0 = RNG.uniform(0.0, WIDTH, _ember_n).astype(np.float32)
EMBERS_Y0 = RNG.uniform(0.0, HEIGHT, _ember_n).astype(np.float32)
EMBERS_VX = RNG.uniform(-22.0, 22.0, _ember_n).astype(np.float32)
EMBERS_VY = RNG.uniform(-55.0, -16.0, _ember_n).astype(np.float32)
EMBERS_SZ = RNG.uniform(1.5, 4.2, _ember_n).astype(np.float32)
EMBERS_PH = RNG.uniform(0.0, math.tau, _ember_n).astype(np.float32)
EMBERS_GOLD = (RNG.uniform(0.0, 1.0, _ember_n) > 0.42)


# =============================================================================
# MATH & EASING PRIMITIVES
# =============================================================================
def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else (hi if v > hi else v)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0 + 1e-9), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def sub_t(t, t0, t1):
    return clamp((t - t0) / (t1 - t0 + 1e-9), 0.0, 1.0)


def ease_out_cubic(t):
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_cubic(t):
    t = clamp(t)
    return t * t * t


def ease_in_out_cubic(t):
    t = clamp(t)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5


def ease_out_expo(t):
    t = clamp(t)
    return 1.0 if t >= 1.0 else 1.0 - math.pow(2.0, -10.0 * t)


def ease_out_quint(t):
    t = clamp(t)
    return 1.0 - (1.0 - t) ** 5


def rot_matrix(rx, ry, rz):
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float32)
    my = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float32)
    mz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    return (my @ mx @ mz).astype(np.float32)


def rgb_tuple(r, g, b):
    return (
        int(clamp(r, 0, 255)),
        int(clamp(g, 0, 255)),
        int(clamp(b, 0, 255)),
    )


def rgba_tuple(r, g, b, a):
    return (
        int(clamp(r, 0, 255)),
        int(clamp(g, 0, 255)),
        int(clamp(b, 0, 255)),
        int(clamp(a, 0, 255)),
    )


def safe_circle(draw, cx, cy, r, fill=None, outline=None, width=1):
    if r <= 0.4:
        return
    x0, y0, x1, y1 = float(cx - r), float(cy - r), float(cx + r), float(cy + r)
    if x1 < 0 or y1 < 0 or x0 >= WIDTH or y0 >= HEIGHT:
        return
    draw.ellipse([x0, y0, x1, y1], fill=fill, outline=outline, width=max(1, int(width)))


def safe_rect(draw, x0, y0, x1, y1, fill=None, outline=None, width=1):
    xa, xb = (float(x0), float(x1)) if x0 <= x1 else (float(x1), float(x0))
    ya, yb = (float(y0), float(y1)) if y0 <= y1 else (float(y1), float(y0))
    if xb <= xa or yb <= ya:
        return
    draw.rectangle([xa, ya, xb, yb], fill=fill, outline=outline, width=max(1, int(width)))


def safe_arc(draw, cx, cy, r, start_deg, end_deg, fill, width=2):
    if r <= 1.0:
        return
    draw.arc(
        [float(cx - r), float(cy - r), float(cx + r), float(cy + r)],
        start=float(start_deg),
        end=float(end_deg),
        fill=fill,
        width=max(1, int(width)),
    )


# =============================================================================
# PROCEDURAL SHADER & OPTICAL EFFECTS
# =============================================================================
def upsample_rgb(small_f32):
    u8 = np.clip(small_f32, 0.0, 255.0).astype(np.uint8)
    img = Image.fromarray(u8, mode="RGB").resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)
    return np.array(img, dtype=np.float32)


def domain_warp_field(x, y, t, octaves=4):
    """Fast vectorized trigonometric domain-warped fluid field."""
    px = x.astype(np.float32, copy=True)
    py = y.astype(np.float32, copy=True)
    val = np.zeros_like(px)
    amp = 0.56
    freq = 1.55
    c, s = 0.8, 0.6
    for i in range(octaves):
        wx = np.sin(py * freq + t * (0.68 + 0.23 * i))
        wy = np.cos(px * freq - t * (0.58 + 0.19 * i))
        px = px + 0.34 * wx
        py = py + 0.34 * wy
        val += amp * (
            np.sin(px * freq + py * (freq * 0.45) + t * 0.48)
            * np.cos(py * freq - px * (freq * 0.38) - t * 0.36)
        )
        nx = (c * px - s * py) * 1.36 + 0.73
        ny = (s * px + c * py) * 1.36 - 0.41
        px, py = nx, ny
        amp *= 0.54
    return val


def add_anamorphic_flare(small_buf, cx_n, cy_n, intensity, streak_len=1.35, warm=0.35):
    """Add physically inspired horizontal anamorphic lens flare onto (SH, SW, 3) float32."""
    if intensity <= 0.01:
        return
    dx = GX - cx_n
    dy = GY - cy_n

    # Razor horizontal streak (cyan-white core + sapphire wings)
    v_thin = np.exp(-((dy / 0.022) ** 2))
    v_wide = np.exp(-((dy / 0.095) ** 2))
    h_streak = np.exp(-np.abs(dx) / max(0.08, streak_len))
    core = np.exp(-(dx * dx + dy * dy) / 0.045)
    halo = np.exp(-(dx * dx + dy * dy) / 0.32)

    s1 = v_thin * h_streak * intensity
    s2 = v_wide * h_streak * intensity * 0.42
    c1 = core * intensity * 1.35
    h1 = halo * intensity * 0.32

    # Opposite ghost ring
    gx2 = GX + cx_n * 0.55
    gy2 = GY + cy_n * 0.55
    gr2 = np.sqrt(gx2 * gx2 + gy2 * gy2)
    ghost = np.exp(-((gr2 - 0.24) / 0.032) ** 2) * intensity * 0.18

    r_add = s1 * (145 + 110 * warm) + s2 * (60 + 95 * warm) + c1 * 255 + h1 * (90 + 130 * warm) + ghost * 210
    g_add = s1 * (225 + 20 * warm) + s2 * (155 + 45 * warm) + c1 * (240 - 15 * warm) + h1 * (160 + 40 * warm) + ghost * 150
    b_add = s1 * (255 - 35 * warm) + s2 * (255 - 65 * warm) + c1 * (255 - 70 * warm) + h1 * (240 - 90 * warm) + ghost * 255

    small_buf[:, :, 0] += r_add
    small_buf[:, :, 1] += g_add
    small_buf[:, :, 2] += b_add


def draw_embers(draw, t, alpha_scale=1.0, y_min=0.0, y_max=HEIGHT):
    """Draw soft floating luminous dust motes."""
    if alpha_scale <= 0.02:
        return
    for i in range(_ember_n):
        x = (EMBERS_X0[i] + EMBERS_VX[i] * t + 18.0 * math.sin(t * 0.9 + EMBERS_PH[i])) % WIDTH
        y = (EMBERS_Y0[i] + EMBERS_VY[i] * t) % HEIGHT
        if y < y_min or y > y_max:
            continue
        twinkle = 0.45 + 0.55 * math.sin(t * 2.8 + EMBERS_PH[i])
        a = int(clamp(alpha_scale * twinkle * 195.0, 0, 255))
        if a < 12:
            continue
        r = float(EMBERS_SZ[i])
        if EMBERS_GOLD[i]:
            col_outer = rgba_tuple(255, 185, 85, int(a * 0.35))
            col_core = rgba_tuple(255, 240, 200, a)
        else:
            col_outer = rgba_tuple(70, 225, 255, int(a * 0.35))
            col_core = rgba_tuple(220, 250, 255, a)
        safe_circle(draw, x, y, r * 2.3, fill=col_outer)
        safe_circle(draw, x, y, r * 0.85, fill=col_core)


# =============================================================================
# VERIFIED CROSS-PLATFORM FONT & METALLIC TYPOGRAPHY ENGINE
# =============================================================================
class TypographyEngine:
    """Loads verified Japanese & Latin fonts and renders studio-grade metallic titles."""

    def __init__(self):
        self._cache = {}
        self.cjk_bold_path, self.cjk_bold_idx = self._find_cjk_font(bold=True)
        self.cjk_reg_path, self.cjk_reg_idx = self._find_cjk_font(bold=False)
        self.has_cjk = self.cjk_bold_path is not None

        self.latin_bold_path, self.latin_bold_idx = self._find_latin_font(bold=True)
        self.latin_reg_path, self.latin_reg_idx = self._find_latin_font(bold=False)
        self.mono_path, self.mono_idx = self._find_mono_font()

    @staticmethod
    def _verify_cjk_font(path, index=0):
        try:
            f = ImageFont.truetype(path, 36, index=index)
            # Render two distinct Japanese glyphs and ensure non-empty & non-identical (.notdef check)
            im1 = Image.new("L", (48, 48), 0)
            im2 = Image.new("L", (48, 48), 0)
            ImageDraw.Draw(im1).text((4, 4), "限", font=f, fill=255)
            ImageDraw.Draw(im2).text((4, 4), "あ", font=f, fill=255)
            a1 = np.asarray(im1)
            a2 = np.asarray(im2)
            if int(a1.sum()) < 2000 or int(a2.sum()) < 2000:
                return False
            if np.array_equal(a1, a2):
                return False
            return True
        except Exception:
            return False

    @staticmethod
    def _best_ttc_index(path, want_bold=True):
        best_idx = 0
        best_score = -999
        for idx in range(10):
            try:
                f = ImageFont.truetype(path, 24, index=idx)
                _, style = f.getname()
                st = (style or "").lower()
                score = 0
                if want_bold:
                    if any(k in st for k in ("bold", "heavy", "demi", "black", "w6", "w7", "w8")):
                        score += 10
                    if "italic" in st or "oblique" in st or "condensed" in st:
                        score -= 5
                else:
                    if any(k in st for k in ("regular", "medium", "light", "w3", "w4", "w5")):
                        score += 10
                    if "bold" in st or "italic" in st:
                        score -= 4
                if score > best_score:
                    best_score = score
                    best_idx = idx
            except Exception:
                break
        return best_idx

    def _scan_system_fonts(self, keywords):
        roots = [
            "/System/Library/Fonts",
            "/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "C:/Windows/Fonts",
        ]
        hits = []
        for root in roots:
            if not os.path.isdir(root):
                continue
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    low = fn.lower()
                    if not low.endswith((".ttf", ".otf", ".ttc")):
                        continue
                    if any(k in low for k in keywords):
                        hits.append(os.path.join(dirpath, fn))
        return hits

    def _find_cjk_font(self, bold=True):
        if bold:
            candidates = [
                "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
                "/System/Library/Fonts/ヒラギノ角ゴシック W7.ttc",
                "/System/Library/Fonts/ヒラギノ角ゴシック W5.ttc",
                "/System/Library/Fonts/Hiragino Sans GB.ttc",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansJP-Bold.otf",
                "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
                "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
                "C:/Windows/Fonts/YuGothB.ttc",
                "C:/Windows/Fonts/meiryob.ttc",
                "C:/Windows/Fonts/msgothic.ttc",
            ]
        else:
            candidates = [
                "/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc",
                "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
                "/System/Library/Fonts/ヒラギノ角ゴシック W5.ttc",
                "/System/Library/Fonts/Hiragino Sans GB.ttc",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansJP-Regular.otf",
                "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
                "C:/Windows/Fonts/YuGothM.ttc",
                "C:/Windows/Fonts/meiryo.ttc",
            ]
        for p in candidates:
            if os.path.isfile(p):
                idx = self._best_ttc_index(p, want_bold=bold) if p.lower().endswith(".ttc") else 0
                if self._verify_cjk_font(p, idx):
                    return p, idx
                if idx != 0 and self._verify_cjk_font(p, 0):
                    return p, 0

        # Fallback filesystem scan for CJK fonts
        scanned = self._scan_system_fonts(
            ["ヒラギノ", "hiragino", "notosanscjk", "notosansjp", "sourcehan", "ipag", "takao", "yugoth", "meiryo", "wqy", "droidsansfallback", "gothic"]
        )
        for p in scanned:
            idx = self._best_ttc_index(p, want_bold=bold) if p.lower().endswith(".ttc") else 0
            if self._verify_cjk_font(p, idx):
                return p, idx
            if idx != 0 and self._verify_cjk_font(p, 0):
                return p, 0
        return None, 0

    def _find_latin_font(self, bold=True):
        if bold:
            candidates = [
                "/System/Library/Fonts/Supplemental/Avenir Next.ttc",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/Supplemental/Futura.ttc",
                "/System/Library/Fonts/SFNS.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
                "C:/Windows/Fonts/segoeuib.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
            ]
        else:
            candidates = [
                "/System/Library/Fonts/Supplemental/Avenir Next.ttc",
                "/System/Library/Fonts/HelveticaNeue.ttc",
                "/System/Library/Fonts/SFNS.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
                "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arial.ttf",
            ]
        for p in candidates:
            if os.path.isfile(p):
                idx = self._best_ttc_index(p, want_bold=bold) if p.lower().endswith(".ttc") else 0
                try:
                    ImageFont.truetype(p, 32, index=idx)
                    return p, idx
                except Exception:
                    try:
                        ImageFont.truetype(p, 32, index=0)
                        return p, 0
                    except Exception:
                        pass
        scanned = self._scan_system_fonts(["dejavusans", "liberation", "avenir", "helvetica", "freesans", "arial"])
        for p in scanned:
            try:
                ImageFont.truetype(p, 32, index=0)
                return p, 0
            except Exception:
                continue
        return self.cjk_bold_path, self.cjk_bold_idx

    def _find_mono_font(self):
        candidates = [
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/SFNSMono.ttf",
            "/System/Library/Fonts/Monaco.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
            "C:/Windows/Fonts/consola.ttf",
        ]
        for p in candidates:
            if os.path.isfile(p):
                try:
                    ImageFont.truetype(p, 18, index=0)
                    return p, 0
                except Exception:
                    pass
        return self.latin_reg_path, self.latin_reg_idx

    def get_font(self, kind, size):
        size = max(10, int(round(size)))
        key = (kind, size)
        if key in self._cache:
            return self._cache[key]
        mapping = {
            "cjk_bold": (self.cjk_bold_path, self.cjk_bold_idx),
            "cjk_reg": (self.cjk_reg_path, self.cjk_reg_idx),
            "latin_bold": (self.latin_bold_path, self.latin_bold_idx),
            "latin_reg": (self.latin_reg_path, self.latin_reg_idx),
            "mono": (self.mono_path, self.mono_idx),
        }
        path, idx = mapping.get(kind, (self.latin_bold_path, self.latin_bold_idx))
        if path is None:
            path, idx = self.latin_bold_path, self.latin_bold_idx
        try:
            font = ImageFont.truetype(path, size, index=idx) if path else ImageFont.load_default()
        except Exception:
            font = ImageFont.load_default()
        self._cache[key] = font
        return font

    def pick_text(self, jp_text, en_fallback):
        return jp_text if self.has_cjk else en_fallback

    def _char_advance(self, draw, ch, font):
        if hasattr(draw, "textlength"):
            return float(draw.textlength(ch, font=font))
        bb = draw.textbbox((0, 0), ch, font=font)
        return float(bb[2] - bb[0])

    def render_hero_text(
        self,
        canvas_f32,
        text,
        cx,
        cy,
        kind="latin_bold",
        size=72,
        alpha=1.0,
        tracking=0.0,
        clip_progress=1.0,
        align="center",
        palette="metallic_ice",
        glow_color=(65, 220, 255),
        glow_strength=0.65,
        sheen_pos=None,
    ):
        """Render cropped, gradient-lit, glowing kinetic typography directly onto float32 RGB canvas."""
        if alpha <= 0.01 or not text:
            return
        font = self.get_font(kind, size)
        dummy = ImageDraw.Draw(Image.new("L", (4, 4), 0))
        bb = dummy.textbbox((0, 0), text, font=font)
        ink_h = max(4, bb[3] - bb[1])

        if tracking > 0.1 and len(text) > 1:
            advs = [self._char_advance(dummy, ch, font) for ch in text]
            ink_w = int(math.ceil(sum(advs) + tracking * (len(text) - 1))) + 8
        else:
            advs = None
            ink_w = max(4, bb[2] - bb[0]) + 4

        pad = 34
        mw = ink_w + pad * 2
        mh = ink_h + pad * 2

        mask_img = Image.new("L", (mw, mh), 0)
        mdraw = ImageDraw.Draw(mask_img)

        reveal_shift = int((1.0 - ease_out_cubic(clamp(clip_progress))) * (ink_h * 0.65 + 18.0))
        y_draw = pad - bb[1] + reveal_shift

        if advs is not None:
            cursor = float(pad)
            for ch, adv in zip(text, advs):
                mdraw.text((cursor, y_draw), ch, font=font, fill=255)
                cursor += adv + tracking
        else:
            mdraw.text((pad - bb[0], y_draw), text, font=font, fill=255)

        mask_arr = np.array(mask_img, dtype=np.float32) * (1.0 / 255.0)
        if clip_progress < 0.999:
            clip_row = min(mh, pad + ink_h + 6)
            mask_arr[clip_row:, :] = 0.0

        # Compute soft outer glow & shadow on cropped patch
        m_u8 = Image.fromarray(np.clip(mask_arr * 255.0, 0, 255).astype(np.uint8), mode="L")
        glow_arr = np.array(m_u8.filter(ImageFilter.GaussianBlur(radius=11)), dtype=np.float32) * (1.0 / 255.0)
        shad_arr = np.array(m_u8.filter(ImageFilter.GaussianBlur(radius=6)), dtype=np.float32) * (1.0 / 255.0)

        # Build metallic vertical gradient fill
        gy = np.linspace(0.0, 1.0, mh, dtype=np.float32)[:, None]
        gx = np.linspace(0.0, 1.0, mw, dtype=np.float32)[None, :]
        fill_rgb = np.empty((mh, mw, 3), dtype=np.float32)

        if palette == "metallic_gold":
            # Brushed platinum -> luminous champagne gold -> amber reflection
            fill_rgb[:, :, 0] = 252.0 - 4.0 * gy
            fill_rgb[:, :, 1] = 246.0 - 48.0 * gy + 16.0 * np.sin(gy * math.pi)
            fill_rgb[:, :, 2] = 236.0 - 115.0 * (gy ** 0.85)
        elif palette == "ice_cyan":
            fill_rgb[:, :, 0] = 232.0 - 110.0 * gy
            fill_rgb[:, :, 1] = 252.0 - 16.0 * gy
            fill_rgb[:, :, 2] = 255.0
        else:  # metallic_ice
            fill_rgb[:, :, 0] = 248.0 - 26.0 * gy + 14.0 * (gy ** 2)
            fill_rgb[:, :, 1] = 252.0 - 14.0 * gy
            fill_rgb[:, :, 2] = 255.0 - 22.0 * (gy ** 1.5)

        # Optional diagonal specular light sweep across letters
        if sheen_pos is not None:
            diag = gx * 1.0 + gy * 0.28 - sheen_pos
            sheen = np.exp(-((diag / 0.085) ** 2))
            fill_rgb[:, :, 0] = np.minimum(255.0, fill_rgb[:, :, 0] + sheen * 95.0)
            fill_rgb[:, :, 1] = np.minimum(255.0, fill_rgb[:, :, 1] + sheen * 90.0)
            fill_rgb[:, :, 2] = np.minimum(255.0, fill_rgb[:, :, 2] + sheen * 85.0)

        # Destination placement on full canvas
        if align == "center":
            dst_x0 = int(round(cx - (pad + ink_w * 0.5)))
        elif align == "right":
            dst_x0 = int(round(cx - (pad + ink_w)))
        else:
            dst_x0 = int(round(cx - pad))
        dst_y0 = int(round(cy - (pad + ink_h * 0.5)))

        dst_x1 = dst_x0 + mw
        dst_y1 = dst_y0 + mh

        # Safe intersection clipping
        ix0 = max(0, dst_x0)
        iy0 = max(0, dst_y0)
        ix1 = min(WIDTH, dst_x1)
        iy1 = min(HEIGHT, dst_y1)
        if ix1 <= ix0 or iy1 <= iy0:
            return

        sx0 = ix0 - dst_x0
        sy0 = iy0 - dst_y0
        sx1 = sx0 + (ix1 - ix0)
        sy1 = sy0 + (iy1 - iy0)

        roi = canvas_f32[iy0:iy1, ix0:ix1]
        m_sub = (mask_arr[sy0:sy1, sx0:sx1] * alpha)[:, :, None]
        g_sub = (glow_arr[sy0:sy1, sx0:sx1] * alpha * glow_strength)[:, :, None]
        s_sub = (shad_arr[sy0:sy1, sx0:sx1] * alpha * 0.58)[:, :, None]

        # 1. Soft dark halo for razor-sharp contrast over bright visuals
        roi *= (1.0 - s_sub)
        # 2. Additive luminous outer bloom
        gc = np.array(glow_color, dtype=np.float32)[None, None, :]
        roi += g_sub * gc
        # 3. Crisp metallic glyph composite
        roi[:] = roi * (1.0 - m_sub) + fill_rgb[sy0:sy1, sx0:sx1] * m_sub


# =============================================================================
# SYNCHRONIZED PROCEDURAL STEREO SOUNDTRACK (48kHz WAV)
# =============================================================================
def _bandlimited_pad(t_arr, freqs, amp, detune_cents=7.0):
    """Warm analog stereo pad built from detuned band-limited harmonics (zero aliasing)."""
    left = np.zeros_like(t_arr, dtype=np.float32)
    right = np.zeros_like(t_arr, dtype=np.float32)
    d_ratio = 2.0 ** (detune_cents / 1200.0)
    harmonics = [(1, 1.0), (2, 0.42), (3, 0.22), (4, 0.11), (5, 0.05)]
    for idx, f0 in enumerate(freqs):
        ph = idx * 1.37
        fl = f0 * d_ratio
        fr = f0 / d_ratio
        for h, w in harmonics:
            if f0 * h > 9000.0:
                continue
            left += (w * np.sin(math.tau * fl * h * t_arr + ph)).astype(np.float32)
            right += (w * np.sin(math.tau * fr * h * t_arr + ph + 0.5)).astype(np.float32)
    norm = amp / max(1.0, len(freqs) * 1.15)
    return left * norm, right * norm


def _add_chord_segment(mix_l, mix_r, t0, t1, freqs, amp=0.22, attack=0.35, release=0.65):
    i0 = max(0, int(t0 * AUDIO_SR))
    i1 = min(AUDIO_SAMPLES, int((t1 + release) * AUDIO_SR))
    if i1 <= i0:
        return
    n = i1 - i0
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    dur = t1 - t0
    env = np.ones(n, dtype=np.float32)
    if attack > 0:
        env *= np.minimum(1.0, lt / attack)
    rel_mask = lt > dur
    if np.any(rel_mask):
        env[rel_mask] *= np.exp(-3.8 * (lt[rel_mask] - dur) / max(0.05, release))
    l_sig, r_sig = _bandlimited_pad(lt, freqs, amp)
    mix_l[i0:i1] += l_sig * env
    mix_r[i0:i1] += r_sig * env


def _add_kick(mix_l, mix_r, t0, amp=0.58):
    i0 = int(t0 * AUDIO_SR)
    n = min(int(0.36 * AUDIO_SR), AUDIO_SAMPLES - i0)
    if n <= 0 or i0 < 0:
        return
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    # Exponential pitch sweep 135Hz -> 42Hz
    phase = math.tau * (42.0 * lt + (93.0 / 26.0) * (1.0 - np.exp(-26.0 * lt)))
    env = np.exp(-9.2 * lt) * np.minimum(1.0, lt / 0.003)
    click = np.exp(-95.0 * lt) * np.sin(math.tau * 980.0 * lt) * 0.25
    sig = (np.sin(phase) * env + click) * amp
    mix_l[i0 : i0 + n] += sig
    mix_r[i0 : i0 + n] += sig


def _add_impact_drop(mix_l, mix_r, t0, amp=0.68, base_hz=36.71):
    """Deep cinema sub-impact + airy transient burst."""
    i0 = int(t0 * AUDIO_SR)
    n = min(int(1.85 * AUDIO_SR), AUDIO_SAMPLES - i0)
    if n <= 0 or i0 < 0:
        return
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    phase = math.tau * (base_hz * lt + (68.0 / 9.5) * (1.0 - np.exp(-9.5 * lt)))
    sub = np.sin(phase) * np.exp(-1.95 * lt) * np.minimum(1.0, lt / 0.006)
    noise = RNG.normal(0.0, 1.0, n).astype(np.float32)
    # Soft lowpass on noise via FFT
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(n, 1.0 / AUDIO_SR)
    spec *= np.exp(-freqs / 1100.0)
    boom_air = np.fft.irfft(spec, n).astype(np.float32)
    boom_air *= np.exp(-4.2 * lt) * 0.55
    sig = (sub * 0.92 + boom_air) * amp
    mix_l[i0 : i0 + n] += sig
    mix_r[i0 : i0 + n] += sig * 0.98


def _add_hihat(mix_l, mix_r, t0, amp=0.075, decay=42.0, pan=0.0):
    i0 = int(t0 * AUDIO_SR)
    n = min(int(0.11 * AUDIO_SR), AUDIO_SAMPLES - i0)
    if n <= 0 or i0 < 0:
        return
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    noise = RNG.normal(0.0, 1.0, n).astype(np.float32)
    # Simple high-pass difference filter
    hp = np.diff(noise, prepend=0.0)
    sig = hp * np.exp(-decay * lt) * amp
    mix_l[i0 : i0 + n] += sig * (0.5 - 0.35 * pan)
    mix_r[i0 : i0 + n] += sig * (0.5 + 0.35 * pan)


def _add_snare_clap(mix_l, mix_r, t0, amp=0.22):
    i0 = int(t0 * AUDIO_SR)
    n = min(int(0.26 * AUDIO_SR), AUDIO_SAMPLES - i0)
    if n <= 0 or i0 < 0:
        return
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    noise = RNG.normal(0.0, 1.0, n).astype(np.float32)
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(n, 1.0 / AUDIO_SR)
    band = np.exp(-((freqs - 1900.0) / 1400.0) ** 2)
    filt = np.fft.irfft(spec * band, n).astype(np.float32)
    body = np.sin(math.tau * 185.0 * lt * np.exp(-5.0 * lt)) * np.exp(-18.0 * lt) * 0.45
    sig = (filt * np.exp(-13.5 * lt) * 1.4 + body) * amp
    mix_l[i0 : i0 + n] += sig
    mix_r[i0 : i0 + n] += sig


def _add_riser(mix_l, mix_r, t0, t1, amp=0.20):
    i0 = max(0, int(t0 * AUDIO_SR))
    i1 = min(AUDIO_SAMPLES, int(t1 * AUDIO_SR))
    if i1 <= i0:
        return
    n = i1 - i0
    u = np.linspace(0.0, 1.0, n, dtype=np.float32)
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    # Rising pitch harmonic sweep + filtered air swell
    freq = 160.0 * np.power(8.0, u * u)
    phase = np.cumsum(math.tau * freq / AUDIO_SR)
    tone = (np.sin(phase) + 0.4 * np.sin(phase * 1.5)) * (u ** 2.2) * 0.42
    noise = RNG.normal(0.0, 1.0, n).astype(np.float32)
    spec = np.fft.rfft(noise)
    ff = np.fft.rfftfreq(n, 1.0 / AUDIO_SR)
    spec *= np.exp(-((ff - 2600.0) / 2100.0) ** 2)
    air = np.fft.irfft(spec, n).astype(np.float32) * (u ** 2.6) * 0.85
    pan_l = 0.5 + 0.25 * np.sin(lt * 7.0)
    pan_r = 1.0 - pan_l
    sig = (tone + air) * amp
    mix_l[i0:i1] += sig * pan_l
    mix_r[i0:i1] += sig * pan_r


def _add_fm_bell(mix_l, mix_r, t0, freq, amp=0.14, decay=3.6, pan=0.0):
    i0 = int(t0 * AUDIO_SR)
    n = min(int(1.4 * AUDIO_SR), AUDIO_SAMPLES - i0)
    if n <= 0 or i0 < 0:
        return
    lt = np.arange(n, dtype=np.float32) / AUDIO_SR
    mod = np.sin(math.tau * freq * 2.0 * lt) * 1.4 * np.exp(-7.5 * lt)
    carrier = np.sin(math.tau * freq * lt + mod) + 0.22 * np.sin(math.tau * freq * 3.0 * lt) * np.exp(-9.0 * lt)
    env = np.exp(-decay * lt) * np.minimum(1.0, lt / 0.005)
    sig = carrier * env * amp
    mix_l[i0 : i0 + n] += sig * (0.5 - 0.4 * pan)
    mix_r[i0 : i0 + n] += sig * (0.5 + 0.4 * pan)


def synthesize_soundtrack():
    """Synthesize complete 22s 48kHz stereo cinema score & extract per-frame audio features."""
    mix_l = np.zeros(AUDIO_SAMPLES, dtype=np.float32)
    mix_r = np.zeros(AUDIO_SAMPLES, dtype=np.float32)

    # --- Musical Note Frequencies (D minor -> Radiant D(add9) Finale) ---
    D2, F2, G2, A2, Bb2, C3 = 73.42, 87.31, 98.00, 110.00, 116.54, 130.81
    D3, E3, F3, Fs3, G3, A3, Bb3, C4 = 146.83, 164.81, 174.61, 185.00, 196.00, 220.00, 233.08, 261.63
    D4, E4, F4, Fs4, G4, A4, C5, D5, E5, F5, A5 = (
        293.66, 329.63, 349.23, 369.99, 392.00, 440.00, 523.25, 587.33, 659.25, 698.46, 880.00
    )

    # --- Lush Stereo Pad Progression ---
    # Act 1: Mysterious Dm(add9) Genesis
    _add_chord_segment(mix_l, mix_r, 0.0, 3.5, [D2, A2, D3, E4, F4], amp=0.19, attack=0.55, release=0.4)
    # Act 2: Dm9 -> Bbmaj7
    _add_chord_segment(mix_l, mix_r, 3.5, 5.5, [D2, A2, D3, F3, A3, E4], amp=0.25, attack=0.15, release=0.45)
    _add_chord_segment(mix_l, mix_r, 5.5, 8.0, [Bb2, F3, Bb3, D4, A4], amp=0.25, attack=0.22, release=0.45)
    # Act 3: Fmaj9 -> C(add9)
    _add_chord_segment(mix_l, mix_r, 8.0, 10.0, [F2, C3, F3, A3, E4, G4], amp=0.27, attack=0.15, release=0.5)
    _add_chord_segment(mix_l, mix_r, 10.0, 12.5, [C3, G3, C4, D4, E4, G4], amp=0.27, attack=0.2, release=0.55)
    # Act 4: Expansive Cinematic Horizon Bbmaj7 -> Csus4 -> A7sus4
    _add_chord_segment(mix_l, mix_r, 12.5, 14.5, [Bb2, F3, A3, D4, F4], amp=0.29, attack=0.3, release=0.6)
    _add_chord_segment(mix_l, mix_r, 14.5, 16.0, [C3, G3, C4, F4, G4], amp=0.30, attack=0.25, release=0.5)
    _add_chord_segment(mix_l, mix_r, 16.0, 17.0, [A2, E3, A3, D4, E4, G4], amp=0.31, attack=0.15, release=0.4)
    # Act 5: Radiant Heroic Finale Dmaj9 / D(add9)
    _add_chord_segment(mix_l, mix_r, 17.0, 20.6, [D2, A2, D3, Fs3, A3, E4, Fs4, A4], amp=0.34, attack=0.08, release=1.4)

    # --- Major Act Impact Drops & Risers ---
    _add_impact_drop(mix_l, mix_r, 0.02, amp=0.42, base_hz=36.71)
    _add_impact_drop(mix_l, mix_r, 1.00, amp=0.52, base_hz=36.71)
    _add_riser(mix_l, mix_r, 2.55, 3.50, amp=0.26)

    _add_impact_drop(mix_l, mix_r, 3.50, amp=0.72, base_hz=36.71)
    _add_riser(mix_l, mix_r, 7.25, 8.00, amp=0.28)

    _add_impact_drop(mix_l, mix_r, 8.00, amp=0.76, base_hz=43.65)
    _add_riser(mix_l, mix_r, 11.75, 12.50, amp=0.28)

    _add_impact_drop(mix_l, mix_r, 12.50, amp=0.68, base_hz=58.27)
    _add_riser(mix_l, mix_r, 15.95, 17.00, amp=0.34)

    _add_impact_drop(mix_l, mix_r, 17.00, amp=0.84, base_hz=36.71)

    # --- 120 BPM Electronic / Cinematic Percussion ---
    # Act 1 subtle calibration pings
    for idx, tp in enumerate([0.40, 0.70, 1.50, 2.00, 2.50]):
        _add_fm_bell(mix_l, mix_r, tp, [A4, D5, A4, E5, F5][idx], amp=0.10, decay=5.5, pan=(-0.5 if idx % 2 else 0.5))

    # Act 2 & Act 3 driving 120 BPM groove (3.5s -> 12.25s)
    beat_t = 3.5
    step_i = 0
    while beat_t < 12.25:
        _add_kick(mix_l, mix_r, beat_t, amp=0.52 if beat_t < 8.0 else 0.58)
        if step_i % 2 == 1:
            _add_snare_clap(mix_l, mix_r, beat_t, amp=0.19 if beat_t < 8.0 else 0.24)
        _add_hihat(mix_l, mix_r, beat_t + 0.25, amp=0.075, pan=0.35 if step_i % 2 else -0.35)
        if beat_t >= 8.0:
            _add_hihat(mix_l, mix_r, beat_t + 0.125, amp=0.042, decay=58.0, pan=-0.5)
            _add_hihat(mix_l, mix_r, beat_t + 0.375, amp=0.048, decay=55.0, pan=0.5)
        beat_t += 0.5
        step_i += 1

    # Act 4 epic half-time cinema pulses
    for tp in [12.5, 13.5, 14.5, 15.5, 16.0, 16.5]:
        _add_kick(mix_l, mix_r, tp, amp=0.50)
    _add_snare_clap(mix_l, mix_r, 13.5, amp=0.18)
    _add_snare_clap(mix_l, mix_r, 15.5, amp=0.22)

    # --- Crystalline Stereo FM Arpeggios & Heroic Melodic Lead ---
    arp_act2 = [D4, F4, A4, D5, A4, F4, E4, A4, D4, F4, A4, E5, D5, A4, F4, E4]
    for i, note in enumerate(arp_act2):
        tp = 3.75 + i * 0.25
        if tp < 7.75:
            _add_fm_bell(mix_l, mix_r, tp, note, amp=0.12, decay=4.6, pan=math.sin(i * 0.85) * 0.65)

    arp_act3 = [F4, A4, C5, E5, F5, E5, C5, A4, G4, C5, D5, E5, G4, E5, D5, C5, A4]
    for i, note in enumerate(arp_act3):
        tp = 8.25 + i * 0.25
        if tp < 12.25:
            _add_fm_bell(mix_l, mix_r, tp, note, amp=0.145, decay=4.2, pan=math.cos(i * 0.9) * 0.72)

    # Act 4 soaring sunlit chimes
    chimes_act4 = [(12.75, D5), (13.25, F5), (13.75, A5), (14.50, G4 * 2), (15.00, E5), (15.50, C5), (16.00, D5), (16.50, E5)]
    for idx, (tp, note) in enumerate(chimes_act4):
        _add_fm_bell(mix_l, mix_r, tp, note, amp=0.13, decay=2.4, pan=(-0.55 if idx % 2 else 0.55))

    # Act 5 shimmering finale lockup sparkles (synced to metallic sheen sweeps!)
    _add_fm_bell(mix_l, mix_r, 17.02, D5, amp=0.18, decay=1.8, pan=0.0)
    _add_fm_bell(mix_l, mix_r, 17.05, A5, amp=0.14, decay=1.7, pan=-0.35)
    _add_fm_bell(mix_l, mix_r, 17.10, Fs4 * 2, amp=0.14, decay=1.7, pan=0.35)
    _add_fm_bell(mix_l, mix_r, 18.25, A5, amp=0.11, decay=2.2, pan=-0.4)
    _add_fm_bell(mix_l, mix_r, 18.40, D5 * 2, amp=0.09, decay=2.0, pan=0.4)
    _add_fm_bell(mix_l, mix_r, 19.75, Fs4 * 2, amp=0.08, decay=2.1, pan=0.0)

    # --- Lush Multi-Tap Stereo Hall Reverb ---
    wet_l = np.zeros_like(mix_l)
    wet_r = np.zeros_like(mix_r)
    taps = [(0.047, 0.20), (0.089, 0.16), (0.143, 0.13), (0.211, 0.10), (0.317, 0.075), (0.431, 0.05)]
    for idx, (delay_s, gain) in enumerate(taps):
        d = int(delay_s * AUDIO_SR)
        if d < AUDIO_SAMPLES:
            if idx % 2 == 0:
                wet_l[d:] += mix_r[:-d] * gain
                wet_r[d:] += mix_l[:-d] * gain
            else:
                wet_l[d:] += mix_l[:-d] * gain
                wet_r[d:] += mix_r[:-d] * gain

    out_l = mix_l + wet_l * 0.62
    out_r = mix_r + wet_r * 0.62

    # Soft mastering saturation & clean fade-in/fade-out
    peak = max(float(np.max(np.abs(out_l))), float(np.max(np.abs(out_r))), 1e-6)
    drive = 1.12 / max(0.85, peak)
    out_l = np.tanh(out_l * drive) * 0.90
    out_r = np.tanh(out_r * drive) * 0.90

    fade_in = int(0.025 * AUDIO_SR)
    out_l[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    out_r[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)

    fade_out = int(0.85 * AUDIO_SR)
    fo_curve = np.linspace(1.0, 0.0, fade_out, dtype=np.float32) ** 1.6
    out_l[-fade_out:] *= fo_curve
    out_r[-fade_out:] *= fo_curve

    stereo = np.stack([out_l, out_r], axis=-1)

    # --- Extract Real Per-Frame Audio-Reactive Features ---
    mono = 0.5 * (out_l + out_r)
    win_n = 2048
    hann = np.hanning(win_n).astype(np.float32)
    n_bars = 20
    # Log-spaced FFT bin edges from ~45Hz (bin 2) to ~10kHz (bin 430)
    bin_edges = np.unique(np.geomspace(2, 430, n_bars + 1).astype(np.int32))
    while len(bin_edges) <= n_bars:
        bin_edges = np.append(bin_edges, min(500, bin_edges[-1] + 5))

    frame_bass = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    frame_energy = np.zeros(TOTAL_FRAMES, dtype=np.float32)
    frame_spec = np.zeros((TOTAL_FRAMES, n_bars), dtype=np.float32)

    for f in range(TOTAL_FRAMES):
        center = int((f + 0.5) / FPS * AUDIO_SR)
        s0 = center - win_n // 2
        s1 = s0 + win_n
        chunk = np.zeros(win_n, dtype=np.float32)
        src0 = max(0, s0)
        src1 = min(AUDIO_SAMPLES, s1)
        if src1 > src0:
            chunk[src0 - s0 : src1 - s0] = mono[src0:src1]
        frame_energy[f] = float(np.sqrt(np.mean(chunk * chunk)))
        mag = np.abs(np.fft.rfft(chunk * hann))
        frame_bass[f] = float(np.mean(mag[1:8]))
        for b in range(n_bars):
            b0, b1 = int(bin_edges[b]), max(int(bin_edges[b]) + 1, int(bin_edges[b + 1]))
            frame_spec[f, b] = float(np.mean(mag[b0:b1]))

    frame_bass = np.clip(frame_bass / (np.percentile(frame_bass, 97) + 1e-6), 0.0, 1.35)
    frame_energy = np.clip(frame_energy / (np.percentile(frame_energy, 97) + 1e-6), 0.0, 1.25)
    spec_scale = np.percentile(frame_spec, 98, axis=0) + 1e-5
    frame_spec = np.clip(frame_spec / spec_scale[None, :], 0.0, 1.0)
    # Smooth bars slightly for fluid HUD animation
    for f in range(1, TOTAL_FRAMES):
        frame_spec[f] = 0.62 * frame_spec[f] + 0.38 * frame_spec[f - 1]
        frame_bass[f] = 0.72 * frame_bass[f] + 0.28 * frame_bass[f - 1]

    return stereo, frame_bass, frame_energy, frame_spec


def write_wav_file(path, stereo_f32):
    pcm = np.clip(stereo_f32 * 32767.0, -32768.0, 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(AUDIO_SR)
        wf.writeframes(pcm.tobytes())


# =============================================================================
# TRUE 3D GEOMETRY ENGINE (ACTS 2 & 5)
# =============================================================================
def build_parametric_surfaces():
    """Create unified (32x17) 3D parametric grids for seamless Crystal <-> Hyper-Torus morph."""
    nu, nv = 32, 17
    u = np.linspace(0.0, math.tau, nu, endpoint=False, dtype=np.float32)[:, None]

    # Form A: Sculpted Harmonic Crystal Sphere
    phi = np.linspace(0.05, math.pi - 0.05, nv, dtype=np.float32)[None, :]
    r_a = 1.22 + 0.28 * np.sin(3.0 * u) * np.sin(4.0 * phi) + 0.14 * np.cos(5.0 * phi)
    xa = r_a * np.sin(phi) * np.cos(u)
    ya = r_a * np.cos(phi)
    za = r_a * np.sin(phi) * np.sin(u)
    surf_a = np.stack([xa, ya, za], axis=-1).astype(np.float32)

    # Form B: Sculpted Twisted Hyper-Torus
    v = np.linspace(0.0, math.tau, nv, dtype=np.float32)[None, :]
    R = 1.18 + 0.24 * np.cos(3.0 * u)
    r_b = 0.40 + 0.11 * np.sin(3.0 * u + 2.0 * v)
    xb = (R + r_b * np.cos(v)) * np.cos(u)
    yb = r_b * np.sin(v) + 0.30 * np.sin(3.0 * u)
    zb = (R + r_b * np.cos(v)) * np.sin(u)
    surf_b = np.stack([xb, yb, zb], axis=-1).astype(np.float32)

    return surf_a, surf_b


def grid_to_quads(grid):
    nu, nv, _ = grid.shape
    ii = np.arange(nu)[:, None]
    jj = np.arange(nv - 1)[None, :]
    v0 = grid[ii, jj].reshape(-1, 3)
    v1 = grid[(ii + 1) % nu, jj].reshape(-1, 3)
    v2 = grid[(ii + 1) % nu, jj + 1].reshape(-1, 3)
    v3 = grid[ii, jj + 1].reshape(-1, 3)
    return np.stack([v0, v1, v2, v3], axis=1)  # (M, 4, 3)


def _extrude_convex_quad(pts2d, half_depth):
    """Extrude a 4-vertex 2D convex polygon into 6 closed 3D quads."""
    front = np.array([[x, y, half_depth] for (x, y) in pts2d], dtype=np.float32)
    back = np.array([[x, y, -half_depth] for (x, y) in pts2d], dtype=np.float32)
    quads = [front, back[::-1]]
    for k in range(4):
        kn = (k + 1) % 4
        quads.append(np.array([front[k], front[kn], back[kn], back[k]], dtype=np.float32))
    return quads


def build_fable_monolith():
    """Construct sculpted 3D Fable 'F' prism core and surrounding chamfered octagonal frame."""
    core_quads = []
    # Vertical architectural spine (tapered bottom)
    core_quads += _extrude_convex_quad([(-0.42, -0.66), (-0.16, -0.55), (-0.16, 0.66), (-0.42, 0.66)], 0.14)
    # Upper sweeping prism wing
    core_quads += _extrude_convex_quad([(-0.11, 0.42), (0.43, 0.42), (0.55, 0.66), (-0.11, 0.66)], 0.14)
    # Mid kinetic energy bar
    core_quads += _extrude_convex_quad([(-0.11, -0.04), (0.27, -0.04), (0.37, 0.18), (-0.11, 0.18)], 0.14)
    # Floating lower-right diamond gem
    core_quads += _extrude_convex_quad([(0.26, -0.56), (0.42, -0.40), (0.26, -0.24), (0.10, -0.40)], 0.16)

    ring_quads = []
    n_seg = 8
    r_in, r_out = 0.98, 1.12
    for i in range(n_seg):
        a0 = i * math.tau / n_seg + math.pi / 8.0 + 0.04
        a1 = (i + 1) * math.tau / n_seg + math.pi / 8.0 - 0.04
        p0 = (r_in * math.cos(a0), r_in * math.sin(a0))
        p1 = (r_out * math.cos(a0), r_out * math.sin(a0))
        p2 = (r_out * math.cos(a1), r_out * math.sin(a1))
        p3 = (r_in * math.cos(a1), r_in * math.sin(a1))
        ring_quads += _extrude_convex_quad([p0, p1, p2, p3], 0.08)

    return np.array(core_quads, dtype=np.float32), np.array(ring_quads, dtype=np.float32)


def render_3d_quads(
    draw,
    quads_world,
    cam_pos,
    fov_scale,
    cx,
    cy,
    base_color=(16, 30, 56),
    key_color=(85, 225, 255),
    rim_color=(255, 185, 85),
    spec_power=34.0,
    edge_glow=0.65,
    alpha_fill=245,
):
    """Vectorized 3D projection, painter's Z-sorting, 3-point Blinn-Phong + Fresnel shading."""
    # Camera looks along +Z; transform relative to camera
    p = quads_world - cam_pos[None, None, :]  # (M, 4, 3)
    z_all = p[:, :, 2]
    valid = np.all(z_all > 0.35, axis=1)
    if not np.any(valid):
        return
    p = p[valid]

    centroids = np.mean(p, axis=1)  # (K, 3)
    e1 = p[:, 1] - p[:, 0]
    e2 = p[:, 3] - p[:, 0]
    normals = np.cross(e1, e2)
    n_len = np.linalg.norm(normals, axis=1, keepdims=True) + 1e-8
    normals = normals / n_len

    view_dir = -centroids
    v_len = np.linalg.norm(view_dir, axis=1, keepdims=True) + 1e-8
    view_dir = view_dir / v_len

    # Double-sided orientation so exploding/open facets always illuminate cleanly
    ndotv = np.sum(normals * view_dir, axis=1)
    flip = ndotv < 0.0
    normals = np.where(flip[:, None], -normals, normals)
    ndotv = np.abs(ndotv)

    # 3-Point studio lights
    l_key = np.array([-0.55, 0.65, -0.52], dtype=np.float32)
    l_key /= np.linalg.norm(l_key)
    l_rim = np.array([0.68, -0.35, 0.64], dtype=np.float32)
    l_rim /= np.linalg.norm(l_rim)

    diff_key = np.maximum(0.0, np.sum(normals * l_key[None, :], axis=1))
    diff_rim = np.maximum(0.0, np.sum(normals * l_rim[None, :], axis=1))

    half_vec = l_key[None, :] + view_dir
    half_vec /= np.linalg.norm(half_vec, axis=1, keepdims=True) + 1e-8
    spec = np.power(np.maximum(0.0, np.sum(normals * half_vec, axis=1)), spec_power)

    fresnel = np.power(np.clip(1.0 - ndotv, 0.0, 1.0), 2.2)

    base = np.array(base_color, dtype=np.float32)[None, :]
    kc = np.array(key_color, dtype=np.float32)[None, :]
    rc = np.array(rim_color, dtype=np.float32)[None, :]

    col = (
        base
        + kc * (diff_key[:, None] * 0.56 + spec[:, None] * 0.95)
        + rc * (diff_rim[:, None] * 0.42 + fresnel[:, None] * 0.85)
        + np.array([255.0, 250.0, 240.0], dtype=np.float32)[None, :] * (spec[:, None] * 0.55)
    )
    edge_col = col * 0.55 + (kc * 0.5 + rc * 0.5) * (0.35 + edge_glow * fresnel[:, None] + 0.5 * spec[:, None])

    # Project vertices
    inv_z = fov_scale / p[:, :, 2]
    sx = cx + p[:, :, 0] * inv_z
    sy = cy - p[:, :, 1] * inv_z

    # Painter's sort back-to-front by centroid depth
    order = np.argsort(-centroids[:, 2])
    col_u8 = np.clip(col, 0, 255).astype(np.int32)
    edge_u8 = np.clip(edge_col, 0, 255).astype(np.int32)

    for idx in order:
        pts = [
            (float(sx[idx, 0]), float(sy[idx, 0])),
            (float(sx[idx, 1]), float(sy[idx, 1])),
            (float(sx[idx, 2]), float(sy[idx, 2])),
            (float(sx[idx, 3]), float(sy[idx, 3])),
        ]
        fc = (int(col_u8[idx, 0]), int(col_u8[idx, 1]), int(col_u8[idx, 2]), int(alpha_fill))
        ec = (int(edge_u8[idx, 0]), int(edge_u8[idx, 1]), int(edge_u8[idx, 2]), min(255, int(alpha_fill)))
        draw.polygon(pts, fill=fc, outline=ec)


# =============================================================================
# ACT 3 DETERMINISTIC 3D PARTICLE PHYSICS PRE-SIMULATOR
# =============================================================================
def simulate_particles():
    """Pre-simulate 2,500 curl-vortex + binary-attractor 3D particles for Act 3."""
    n_part = 2500
    n_steps = 165  # Covers t = 7.9s -> 13.4s at 30fps
    dt = 1.0 / FPS

    # Initialize on the fractured torus shell for seamless Act 2 -> Act 3 explosion
    u = RNG.uniform(0.0, math.tau, n_part).astype(np.float32)
    v = RNG.uniform(0.0, math.tau, n_part).astype(np.float32)
    R = 1.2 + 0.22 * np.cos(3.0 * u)
    r = 0.42 + RNG.uniform(-0.12, 0.16, n_part).astype(np.float32)
    pos = np.stack(
        [(R + r * np.cos(v)) * np.cos(u), r * np.sin(v) + 0.28 * np.sin(3.0 * u), (R + r * np.cos(v)) * np.sin(u)],
        axis=-1,
    ).astype(np.float32)

    # Radial burst + swirl velocity
    radial = pos / (np.linalg.norm(pos, axis=1, keepdims=True) + 1e-6)
    tangent = np.stack([-radial[:, 2], np.zeros(n_part, dtype=np.float32), radial[:, 0]], axis=-1)
    vel = (
        radial * RNG.uniform(1.6, 4.6, (n_part, 1)).astype(np.float32)
        + tangent * RNG.uniform(1.2, 2.8, (n_part, 1)).astype(np.float32)
        + RNG.normal(0.0, 0.55, (n_part, 3)).astype(np.float32)
    )

    # Curated color roles (cyan / champagne gold / white-hot / ultraviolet)
    role = RNG.uniform(0.0, 1.0, n_part)
    colors = np.zeros((n_part, 3), dtype=np.float32)
    m_cyan = role < 0.46
    m_gold = (role >= 0.46) & (role < 0.80)
    m_white = (role >= 0.80) & (role < 0.94)
    m_violet = role >= 0.94
    colors[m_cyan] = np.array([58.0, 232.0, 255.0], dtype=np.float32)
    colors[m_gold] = np.array([255.0, 186.0, 78.0], dtype=np.float32)
    colors[m_white] = np.array([245.0, 252.0, 255.0], dtype=np.float32)
    colors[m_violet] = np.array([196.0, 108.0, 255.0], dtype=np.float32)

    sizes = RNG.uniform(1.0, 2.8, n_part).astype(np.float32)

    traj = np.empty((n_steps, n_part, 3), dtype=np.float32)
    att_traj = np.empty((n_steps, 2, 3), dtype=np.float32)

    for s in range(n_steps):
        traj[s] = pos
        sim_t = s * dt
        # Two orbiting gravitational cores
        a1 = np.array(
            [1.65 * math.cos(sim_t * 1.45), 0.58 * math.sin(sim_t * 1.15), 1.65 * math.sin(sim_t * 1.45)],
            dtype=np.float32,
        )
        a2 = -a1
        att_traj[s, 0] = a1
        att_traj[s, 1] = a2

        # Softened binary gravity
        d1 = a1[None, :] - pos
        d2 = a2[None, :] - pos
        f1 = d1 / (np.sum(d1 * d1, axis=1, keepdims=True) + 0.55)
        f2 = d2 / (np.sum(d2 * d2, axis=1, keepdims=True) + 0.55)

        # Smooth 3D curl-vortex field
        cx = np.sin(pos[:, 1] * 1.35 + sim_t * 1.9) * 1.7 - pos[:, 2] * 0.72
        cy = np.cos(pos[:, 2] * 1.35 - sim_t * 1.6) * 1.5 - pos[:, 1] * 0.42
        cz = np.sin(pos[:, 0] * 1.35 + sim_t * 1.7) * 1.7 + pos[:, 0] * 0.72
        curl = np.stack([cx, cy, cz], axis=-1)

        acc = (f1 + f2) * 3.1 + curl * 0.95

        # Gentle beat pulse every 0.5s
        if s > 5 and (s % 15 == 0):
            r_dir = pos / (np.linalg.norm(pos, axis=1, keepdims=True) + 0.2)
            vel += r_dir * 0.65

        # Upward aurora sweep for transition into Act 4 (sim_t > 3.75s -> global t > 11.75s)
        if sim_t > 3.75:
            lift = (sim_t - 3.75) * 4.5
            acc[:, 1] += lift

        # Soft outer containment
        dist2 = np.sum(pos * pos, axis=1, keepdims=True)
        acc -= pos * np.maximum(0.0, dist2 - 14.0) * 0.14

        vel = (vel + acc * dt) * 0.968
        pos = pos + vel * dt

    return traj, att_traj, colors, sizes


# =============================================================================
# ACT 1 (0.0s – 3.5s): GENESIS / 覚醒 — Optical Ignition & Volumetric Core
# =============================================================================
def render_act1_genesis(t, bass, energy, typo):
    # Warp acceleration during last 0.9s into Act 2
    warp = ease_in_cubic(sub_t(t, 2.55, 3.50))
    zoom = 1.0 + warp * 4.2
    x = GX / zoom
    y = GY / zoom
    r = np.sqrt(x * x + y * y) + 1e-6
    a = np.arctan2(y, x)

    # Polar volumetric singularity shader
    ignite = ease_out_expo(sub_t(t, 0.85, 1.85))
    swirl = domain_warp_field(x * 1.8 + np.cos(a * 2.0 + t) * 0.2, y * 1.8 + np.sin(a * 2.0 - t) * 0.2, t * 1.35, octaves=4)

    # Obsidian radial base
    small = np.zeros((SH, SW, 3), dtype=np.float32)
    small[:, :, 0] = 5.0 + 10.0 * np.exp(-r * 1.6)
    small[:, :, 1] = 8.0 + 18.0 * np.exp(-r * 1.4)
    small[:, :, 2] = 17.0 + 32.0 * np.exp(-r * 1.2)

    # Energy plasma shell & caustic corona
    shell_r = 0.24 + 0.22 * ignite + 0.04 * bass
    ring_band = np.exp(-((r - shell_r) / (0.11 + 0.08 * ignite)) ** 2)
    caustic = np.maximum(0.0, swirl + 0.45) * np.exp(-r * (1.85 - 0.65 * ignite))
    core_hot = np.exp(-((r / (0.10 + 0.10 * ignite + 0.16 * warp)) ** 2))

    # Color mix: deep electric cyan tendrils + molten gold inner corona
    small[:, :, 0] += (caustic * 72.0 + ring_band * 160.0 + core_hot * 255.0) * (0.25 + 0.85 * ignite)
    small[:, :, 1] += (caustic * 195.0 + ring_band * 225.0 + core_hot * 245.0) * (0.25 + 0.85 * ignite)
    small[:, :, 2] += (caustic * 255.0 + ring_band * 245.0 + core_hot * 235.0) * (0.30 + 0.85 * ignite)

    # Expanding shockwave rings from t=1.0s ignition
    for ring_t0 in (1.00, 1.50, 2.05):
        rt = t - ring_t0
        if 0.0 < rt < 1.6:
            rr = 0.08 + rt * 1.15
            fade = (1.0 - rt / 1.6) ** 1.6
            shock = np.exp(-((r - rr) / 0.022) ** 2) * fade
            small[:, :, 0] += shock * 140.0
            small[:, :, 1] += shock * 225.0
            small[:, :, 2] += shock * 255.0

    # Horizontal ignition beam (t=0.35s -> 1.6s) + warp peak flare
    beam_env = smoothstep(0.30, 0.55, t) * (1.0 - 0.55 * smoothstep(1.3, 2.5, t)) + warp * 1.35
    add_anamorphic_flare(small, 0.0, 0.0, beam_env * (0.75 + 0.35 * bass), streak_len=1.55, warm=0.35 + 0.35 * ignite)

    # Upsample atmospheric shader to Full HD
    frame_f32 = upsample_rgb(small)
    img = Image.fromarray(np.clip(frame_f32, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Precision optical calibration reticle rings (rotating & expanding cleanly)
    ret_in = ease_out_expo(sub_t(t, 0.08, 1.05))
    ret_alpha = int(clamp(ret_in * (1.0 - warp * 0.85) * 165.0, 0, 255))
    if ret_alpha > 8:
        r_base = (195.0 + 75.0 * ignite) * (1.0 + warp * 1.8)
        ang1 = t * 38.0
        ang2 = -t * 26.0
        for off in (0, 90, 180, 270):
            safe_arc(draw, cx, cy, r_base, ang1 + off, ang1 + off + 52, rgba_tuple(95, 232, 255, ret_alpha), width=2)
            safe_arc(draw, cx, cy, r_base * 1.24, ang2 + off + 15, ang2 + off + 58, rgba_tuple(255, 195, 110, int(ret_alpha * 0.72)), width=1)

        # Radial fine tick marks
        n_ticks = 36
        for k in range(n_ticks):
            th = k * math.tau / n_ticks + t * 0.12
            r0 = r_base * 1.08
            r1 = r0 + (16.0 if k % 3 == 0 else 7.0)
            p0 = (cx + math.cos(th) * r0, cy + math.sin(th) * r0)
            p1 = (cx + math.cos(th) * r1, cy + math.sin(th) * r1)
            draw.line([p0, p1], fill=rgba_tuple(130, 235, 255, int(ret_alpha * 0.65)), width=1)

        # Subtle precision crosshairs
        gap = r_base * 1.38
        draw.line([(cx - gap - 140, cy), (cx - gap, cy)], fill=rgba_tuple(120, 225, 255, int(ret_alpha * 0.5)), width=1)
        draw.line([(cx + gap, cy), (cx + gap + 140, cy)], fill=rgba_tuple(120, 225, 255, int(ret_alpha * 0.5)), width=1)

    # Radial warp speed lines during transition into Act 2
    if warp > 0.03:
        for k in range(72):
            th = k * math.tau / 72.0 + math.sin(k * 7.1) * 0.04
            r0 = 90.0 + ((k * 47.0 + t * 900.0) % 420.0) * (0.4 + warp)
            r1 = r0 + 120.0 + 380.0 * warp
            al = int(clamp(warp * 210.0, 0, 255))
            col = rgba_tuple(140, 240, 255, al) if k % 3 else rgba_tuple(255, 210, 130, al)
            draw.line(
                [(cx + math.cos(th) * r0, cy + math.sin(th) * r0), (cx + math.cos(th) * r1, cy + math.sin(th) * r1)],
                fill=col,
                width=2 if k % 4 == 0 else 1,
            )

    draw_embers(draw, t, alpha_scale=smoothstep(0.5, 1.3, t) * (1.0 - warp))

    frame_f32 = np.array(img, dtype=np.float32)

    # Kinetic Opening Typography (1.05s – 2.95s)
    title_in = sub_t(t, 1.05, 1.65)
    title_out = 1.0 - smoothstep(2.55, 2.95, t)
    title_alpha = ease_out_cubic(title_in) * title_out
    if title_alpha > 0.01:
        typo.render_hero_text(
            frame_f32,
            "NEXT-GENERATION VISUAL ENGINE",
            cx,
            cy - 78,
            kind="mono",
            size=20,
            alpha=title_alpha * 0.88,
            tracking=8.0,
            clip_progress=sub_t(t, 1.05, 1.55),
            palette="ice_cyan",
            glow_color=(55, 215, 255),
            glow_strength=0.45,
        )
        typo.render_hero_text(
            frame_f32,
            typo.pick_text("限界を超えろ。", "BEYOND ALL LIMITS."),
            cx,
            cy + 8,
            kind="cjk_bold" if typo.has_cjk else "latin_bold",
            size=96 if typo.has_cjk else 82,
            alpha=title_alpha,
            tracking=12.0 if typo.has_cjk else 6.0,
            clip_progress=sub_t(t, 1.15, 1.75),
            palette="metallic_ice",
            glow_color=(80, 225, 255),
            glow_strength=0.72,
            sheen_pos=lerp(-0.35, 1.35, sub_t(t, 1.55, 2.45)),
        )
        typo.render_hero_text(
            frame_f32,
            "FABLE 5.2  //  AWAKENING",
            cx,
            cy + 94,
            kind="latin_bold",
            size=24,
            alpha=title_alpha * 0.85,
            tracking=10.0,
            clip_progress=sub_t(t, 1.35, 1.90),
            palette="metallic_gold",
            glow_color=(255, 180, 80),
            glow_strength=0.50,
        )

    # Opening fade-in from pure black
    if t < 0.35:
        frame_f32 *= ease_out_cubic(t / 0.35)

    return frame_f32


# =============================================================================
# ACT 2 (3.5s – 8.0s): GEOMETRY ENGINE / 多次元造形 — Morphing 3D Sculpture
# =============================================================================
def render_act2_geometry(t, bass, energy, typo, surf_a, surf_b):
    tl = t - 3.5  # 0.0 -> 4.5s
    morph = ease_in_out_cubic(sub_t(tl, 1.55, 3.25))
    fracture = ease_in_cubic(sub_t(tl, 3.45, 4.48))

    # Rich midnight studio atmosphere with volumetric backlight behind 3D sculpture
    small = np.zeros((SH, SW, 3), dtype=np.float32)
    f_bg = domain_warp_field(GX * 1.1, GY * 1.1, t * 0.45, octaves=3)
    cx_n = 0.22  # Place hero 3D sculpture slightly right of center for editorial balance
    dist_c = np.sqrt((GX - cx_n) ** 2 + GY * GY)
    back_glow = np.exp(-(dist_c * dist_c) / (0.48 + 0.14 * bass + 0.35 * fracture))
    floor_haze = np.exp(-((GY - 0.62) / 0.35) ** 2) * 0.45

    small[:, :, 0] = 6.0 + back_glow * (42.0 + 135.0 * fracture) + np.maximum(0.0, f_bg) * 18.0
    small[:, :, 1] = 10.0 + back_glow * (98.0 + 95.0 * fracture) + floor_haze * 38.0 + np.maximum(0.0, f_bg) * 35.0
    small[:, :, 2] = 22.0 + back_glow * (155.0 + 60.0 * fracture) + floor_haze * 72.0 + np.maximum(0.0, f_bg) * 58.0

    # Golden inner core bleed during fracture
    if fracture > 0.02:
        add_anamorphic_flare(small, cx_n, 0.0, fracture * 1.15, streak_len=1.25, warm=0.78)

    frame_f32 = upsample_rgb(small)
    img = Image.fromarray(np.clip(frame_f32, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Perspective wireframe studio floor receding toward horizon
    sc_cx = WIDTH * 0.5 + cx_n * (HEIGHT * 0.5)  # ~1079px
    sc_cy = HEIGHT * 0.50
    horizon_y = HEIGHT * 0.54
    grid_scroll = (tl * 0.85) % 1.0
    for k in range(1, 14):
        z = (k - grid_scroll) * 0.72 + 0.5
        py = horizon_y + (HEIGHT * 0.48) / z
        if py > HEIGHT:
            continue
        fade = clamp(1.0 - z / 10.5) * 0.42
        draw.line([(0, py), (WIDTH, py)], fill=rgba_tuple(58, 175, 240, int(fade * 140)), width=1)
    for ix in range(-9, 10):
        x_bot = sc_cx + ix * 240.0
        x_top = sc_cx + ix * 24.0
        draw.line([(x_top, horizon_y + 18), (x_bot, HEIGHT)], fill=rgba_tuple(58, 175, 240, 42), width=1)

    # 3D Sculpture coordinates: seamless morph between Crystal A and Hyper-Torus B
    morphed = surf_a * (1.0 - morph) + surf_b * morph
    quads_local = grid_to_quads(morphed)  # (512, 4, 3)

    # Smooth sculptural rotation + subtle beat scale pulse
    entry_scale = 0.72 + 0.28 * ease_out_expo(sub_t(tl, 0.0, 0.85))
    scale = entry_scale * (1.0 + 0.045 * bass)
    Rmat = rot_matrix(0.38 + math.sin(tl * 0.7) * 0.28, tl * 0.92 + 0.4, math.cos(tl * 0.5) * 0.16)
    quads_rot = (quads_local * scale) @ Rmat.T

    # Fracture explosion along face normals (t = 7.0s -> 8.0s)
    if fracture > 0.001:
        f_cent = np.mean(quads_rot, axis=1)
        f_dir = f_cent / (np.linalg.norm(f_cent, axis=1, keepdims=True) + 1e-6)
        jitter = 0.7 + 0.6 * np.sin(np.arange(len(quads_rot), dtype=np.float32) * 1.7)
        quads_rot = quads_rot + f_dir[:, None, :] * (fracture * 1.95 * jitter[:, None, None])

    cam_pos = np.array([0.0, 0.0, -4.65 + 0.35 * math.sin(tl * 0.6)], dtype=np.float32)
    fov = 1120.0

    # Helper to project 3D orbital astrolabe rings (split behind/front of sculpture!)
    def draw_orbital_ring(radius, rx, ry, rz, color_rgba, back_half=True):
        n_pts = 84
        ang = np.linspace(0.0, math.tau, n_pts + 1, dtype=np.float32)
        ring_p = np.stack([radius * np.cos(ang), np.zeros_like(ang), radius * np.sin(ang)], axis=-1)
        ring_p = ring_p @ rot_matrix(rx, ry, rz).T
        rel = ring_p - cam_pos[None, :]
        inv_z = fov / np.maximum(rel[:, 2], 0.3)
        sx = sc_cx + rel[:, 0] * inv_z
        sy = sc_cy - rel[:, 1] * inv_z
        for k in range(n_pts):
            mid_z = 0.5 * (ring_p[k, 2] + ring_p[k + 1, 2])
            if (mid_z >= 0.0) == back_half:
                draw.line([(float(sx[k]), float(sy[k])), (float(sx[k + 1]), float(sy[k + 1]))], fill=color_rgba, width=2)
        # Orbiting luminous beacon node
        node_idx = int((tl * 22.0 + radius * 11.0)) % n_pts
        if (ring_p[node_idx, 2] >= 0.0) == back_half:
            safe_circle(draw, sx[node_idx], sy[node_idx], 5.5, fill=rgba_tuple(255, 240, 200, 235))
            safe_circle(draw, sx[node_idx], sy[node_idx], 13.0, fill=rgba_tuple(95, 230, 255, 75))

    ring_a = int(clamp((1.0 - fracture * 0.9) * 165.0, 0, 255))
    # Back half of orbital rings
    draw_orbital_ring(2.15, 0.45, tl * 0.55, 0.32, rgba_tuple(80, 225, 255, ring_a), back_half=True)
    draw_orbital_ring(2.45, -0.62, -tl * 0.40 + 1.1, -0.25, rgba_tuple(255, 190, 95, int(ring_a * 0.85)), back_half=True)

    # Render the main 3D shaded crystal / hyper-torus!
    render_3d_quads(
        draw,
        quads_rot,
        cam_pos,
        fov,
        sc_cx,
        sc_cy,
        base_color=(14, 24, 48),
        key_color=(72, 230, 255),
        rim_color=(255, 178 + 40 * morph, 78 + 30 * morph),
        spec_power=36.0,
        edge_glow=0.72 + 0.35 * bass,
        alpha_fill=238,
    )

    # Front half of orbital rings
    draw_orbital_ring(2.15, 0.45, tl * 0.55, 0.32, rgba_tuple(110, 240, 255, min(255, int(ring_a * 1.25))), back_half=False)
    draw_orbital_ring(2.45, -0.62, -tl * 0.40 + 1.1, -0.25, rgba_tuple(255, 205, 115, ring_a), back_half=False)

    # Left-side editorial technical accent rule + live telemetry bar
    ui_in = ease_out_cubic(sub_t(tl, 0.25, 0.95))
    ui_out = 1.0 - smoothstep(3.85, 4.35, tl)
    ui_a = ui_in * ui_out
    if ui_a > 0.02:
        lx = 116.0
        bar_h = 215.0 * ui_in
        draw.line([(lx, 365.0), (lx, 365.0 + bar_h)], fill=rgba_tuple(75, 225, 255, int(210 * ui_a)), width=3)
        # Live morph progress bar
        bx0, by0, bw = lx + 28.0, 560.0, 280.0
        safe_rect(draw, bx0, by0, bx0 + bw, by0 + 5.0, fill=rgba_tuple(255, 255, 255, int(45 * ui_a)))
        safe_rect(draw, bx0, by0, bx0 + bw * max(0.02, morph), by0 + 5.0, fill=rgba_tuple(255, 195, 95, int(235 * ui_a)))

    frame_f32 = np.array(img, dtype=np.float32)

    if ui_a > 0.02:
        tx = 144.0
        typo.render_hero_text(
            frame_f32,
            "02  //  REAL-TIME 3D ENGINE",
            tx,
            380.0,
            kind="mono",
            size=19,
            alpha=ui_a * 0.90,
            tracking=5.0,
            clip_progress=sub_t(tl, 0.25, 0.75),
            align="left",
            palette="ice_cyan",
            glow_color=(60, 220, 255),
            glow_strength=0.45,
        )
        typo.render_hero_text(
            frame_f32,
            typo.pick_text("多次元造形", "3D GEOMETRY"),
            tx,
            444.0,
            kind="cjk_bold" if typo.has_cjk else "latin_bold",
            size=72 if typo.has_cjk else 64,
            alpha=ui_a,
            tracking=6.0,
            clip_progress=sub_t(tl, 0.35, 0.95),
            align="left",
            palette="metallic_ice",
            glow_color=(75, 225, 255),
            glow_strength=0.65,
            sheen_pos=lerp(-0.3, 1.3, sub_t(tl, 1.4, 2.8)),
        )
        typo.render_hero_text(
            frame_f32,
            typo.pick_text("光と曲面を、数式で操る。", "PBR FRESNEL & PARAMETRIC MORPH"),
            tx,
            516.0,
            kind="cjk_reg" if typo.has_cjk else "latin_reg",
            size=28 if typo.has_cjk else 22,
            alpha=ui_a * 0.88,
            tracking=3.0,
            clip_progress=sub_t(tl, 0.55, 1.15),
            align="left",
            palette="metallic_gold",
            glow_color=(255, 185, 85),
            glow_strength=0.40,
        )
        typo.render_hero_text(
            frame_f32,
            f"POLYGONS 512   ·   MORPH {int(round(morph * 100)):03d}%",
            tx,
            590.0,
            kind="mono",
            size=17,
            alpha=ui_a * 0.78,
            tracking=3.0,
            align="left",
            palette="ice_cyan",
            glow_strength=0.25,
        )

    return frame_f32


# =============================================================================
# ACT 3 (8.0s – 12.5s): FLUID & PARTICLE PHYSICS / 流体・粒子力学
# =============================================================================
def render_act3_particles(t, bass, energy, typo, part_data):
    traj, att_traj, p_colors, p_sizes = part_data
    tl = t - 8.0  # 0.0 -> 4.5s
    step = int(clamp(round(tl * FPS), 0, len(traj) - 1))
    prev_step = max(0, step - 1)

    # 1. Domain-warped procedural aurora / plasma fluid backdrop (SH x SW)
    f1 = domain_warp_field(GX * 1.25 + math.sin(tl * 0.35) * 0.25, GY * 1.25, t * 0.82, octaves=4)
    f2 = domain_warp_field(GX * 1.85 - 0.6, GY * 1.85 + 0.4, -t * 0.65 + 3.1, octaves=3)
    ridge = np.exp(-((f1 * 1.9) ** 2))
    neb = np.clip(0.5 + 0.52 * f1, 0.0, 1.0)
    vein = np.clip(0.5 + 0.55 * f2, 0.0, 1.0)
    pulse = 0.88 + 0.26 * bass

    small = np.zeros((SH, SW, 3), dtype=np.float32)
    # Deep indigo -> electric cyan -> ultraviolet -> incandescent gold ridges
    small[:, :, 0] = (7.0 + 48.0 * (vein ** 2) + 185.0 * (ridge ** 2.2) * vein) * pulse
    small[:, :, 1] = (12.0 + 112.0 * (neb ** 1.4) + 135.0 * (ridge ** 1.8)) * pulse
    small[:, :, 2] = (28.0 + 168.0 * (neb ** 1.1) + 90.0 * (vein ** 2.0) + 75.0 * ridge) * pulse

    # Opening detonation shockwave at t=8.0s
    if tl < 1.1:
        rr = 0.05 + tl * 1.95
        fade = (1.0 - tl / 1.1) ** 1.7
        shock = np.exp(-((GR - rr) / 0.032) ** 2) * fade
        small[:, :, 0] += shock * 255.0
        small[:, :, 1] += shock * 215.0
        small[:, :, 2] += shock * 165.0

    # 2. Orbiting 3D camera projection for 2,500 particles
    cam_yaw = tl * 0.55 + 0.35
    cam_pitch = 0.18 * math.sin(tl * 0.7)
    Rcam = rot_matrix(cam_pitch, cam_yaw, 0.08 * math.sin(tl * 0.5))
    cam_z = 5.4 - 0.55 * math.sin(tl * 0.8) - 0.18 * bass

    pos_cur = traj[step] @ Rcam.T
    pos_prv = traj[prev_step] @ Rcam.T
    z_cur = pos_cur[:, 2] + cam_z
    z_prv = pos_prv[:, 2] + cam_z

    fov_s = 300.0  # Quarter-res FOV
    sx_s = (SW * 0.5) + (pos_cur[:, 0] / np.maximum(z_cur, 0.4)) * fov_s
    sy_s = (SH * 0.5) - (pos_cur[:, 1] / np.maximum(z_cur, 0.4)) * fov_s
    px_s = (SW * 0.5) + (pos_prv[:, 0] / np.maximum(z_prv, 0.4)) * fov_s
    py_s = (SH * 0.5) - (pos_prv[:, 1] / np.maximum(z_prv, 0.4)) * fov_s

    # Fast NumPy volumetric particle glow cloud (splat 4 trail points per particle!)
    glow_buf = np.zeros((SH, SW, 3), dtype=np.float32)
    vis = z_cur > 0.55
    depth_gain = np.clip(4.2 / np.maximum(z_cur, 0.8), 0.25, 1.65)[:, None]
    p_col_weighted = p_colors * depth_gain * 0.34

    for frac in (0.0, 0.33, 0.66, 1.0):
        ix = np.rint(sx_s * (1.0 - frac) + px_s * frac).astype(np.int32)
        iy = np.rint(sy_s * (1.0 - frac) + py_s * frac).astype(np.int32)
        m = vis & (ix >= 0) & (ix < SW) & (iy >= 0) & (iy < SH)
        np.add.at(glow_buf, (iy[m], ix[m]), p_col_weighted[m])

    # Soften particle cloud slightly & add to fluid backdrop
    g_img = Image.fromarray(np.clip(glow_buf, 0, 255).astype(np.uint8), mode="RGB").filter(ImageFilter.GaussianBlur(radius=2.2))
    small += np.array(g_img, dtype=np.float32) * 1.15

    # Glowing binary attractor cores in small buffer
    att_cur = att_traj[step] @ Rcam.T
    for k in range(2):
        az = float(att_cur[k, 2] + cam_z)
        if az > 0.5:
            ax_n = (float(att_cur[k, 0]) / az) * (fov_s / (SH * 0.5))
            ay_n = -(float(att_cur[k, 1]) / az) * (fov_s / (SH * 0.5))
            add_anamorphic_flare(small, ax_n, ay_n, 0.42 + 0.22 * bass, streak_len=0.55, warm=0.85 if k == 0 else 0.15)

    frame_f32 = upsample_rgb(small)
    img = Image.fromarray(np.clip(frame_f32, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # 3. Crisp Full-HD foreground velocity-stretched particle streaks (nearest 750 particles)
    fov_f = fov_s * 4.0
    sx_f = (WIDTH * 0.5) + (pos_cur[:, 0] / np.maximum(z_cur, 0.4)) * fov_f
    sy_f = (HEIGHT * 0.5) - (pos_cur[:, 1] / np.maximum(z_cur, 0.4)) * fov_f
    px_f = (WIDTH * 0.5) + (pos_prv[:, 0] / np.maximum(z_prv, 0.4)) * fov_f
    py_f = (HEIGHT * 0.5) - (pos_prv[:, 1] / np.maximum(z_prv, 0.4)) * fov_f

    valid_idx = np.where((z_cur > 0.65) & (sx_f > -60) & (sx_f < WIDTH + 60) & (sy_f > -60) & (sy_f < HEIGHT + 60))[0]
    if len(valid_idx) > 0:
        # Pick nearest ~750 hero particles for razor-sharp Full-HD streaks
        nearest = valid_idx[np.argsort(z_cur[valid_idx])[:750]]
        for idx in nearest[::-1]:
            x0, y0 = float(sx_f[idx]), float(sy_f[idx])
            x1, y1 = float(px_f[idx]), float(py_f[idx])
            # Amplify trail slightly for dramatic kinetic motion blur
            tx = x0 + (x1 - x0) * 1.85
            ty = y0 + (y1 - y0) * 1.85
            d_alpha = int(clamp((5.2 / float(z_cur[idx])) * 165.0, 45, 245))
            cr, cg, cb = int(p_colors[idx, 0]), int(p_colors[idx, 1]), int(p_colors[idx, 2])
            w = 2 if z_cur[idx] < 4.5 else 1
            draw.line([(tx, ty), (x0, y0)], fill=(cr, cg, cb, int(d_alpha * 0.8)), width=w)
            rad = float(p_sizes[idx]) * clamp(4.2 / float(z_cur[idx]), 0.5, 1.8)
            safe_circle(draw, x0, y0, rad, fill=(min(255, cr + 50), min(255, cg + 45), min(255, cb + 40), d_alpha))

    # Sweeping luminous ribbon trajectories behind the two attractor cores
    trail_len = min(step, 26)
    if trail_len > 2:
        for k in range(2):
            pts = []
            for s in range(step - trail_len, step + 1):
                ap = att_traj[s, k] @ Rcam.T
                az = float(ap[2] + cam_z)
                if az > 0.5:
                    pts.append((WIDTH * 0.5 + float(ap[0]) / az * fov_f, HEIGHT * 0.5 - float(ap[1]) / az * fov_f))
            if len(pts) >= 2:
                base_c = (255, 200, 105) if k == 0 else (85, 235, 255)
                for j in range(len(pts) - 1):
                    frac = (j + 1) / len(pts)
                    draw.line([pts[j], pts[j + 1]], fill=(base_c[0], base_c[1], base_c[2], int(frac * 150)), width=max(1, int(frac * 4)))

    frame_f32 = np.array(img, dtype=np.float32)

    # Editorial Typography (8.6s – 11.7s) cleanly placed lower-left
    ui_a = ease_out_cubic(sub_t(tl, 0.55, 1.20)) * (1.0 - smoothstep(3.35, 3.85, tl))
    if ui_a > 0.02:
        typo.render_hero_text(
            frame_f32,
            "03  //  FLUID & PARTICLE PHYSICS",
            128.0,
            730.0,
            kind="mono",
            size=19,
            alpha=ui_a * 0.90,
            tracking=5.0,
            clip_progress=sub_t(tl, 0.55, 1.05),
            align="left",
            palette="ice_cyan",
            glow_color=(65, 225, 255),
            glow_strength=0.45,
        )
        typo.render_hero_text(
            frame_f32,
            typo.pick_text("流体と粒子の完全制御", "2,500+ PARTICLE DYNAMICS"),
            128.0,
            794.0,
            kind="cjk_bold" if typo.has_cjk else "latin_bold",
            size=68 if typo.has_cjk else 60,
            alpha=ui_a,
            tracking=5.0,
            clip_progress=sub_t(tl, 0.65, 1.25),
            align="left",
            palette="metallic_ice",
            glow_color=(255, 185, 85),
            glow_strength=0.62,
            sheen_pos=lerp(-0.3, 1.3, sub_t(tl, 1.5, 2.9)),
        )
        typo.render_hero_text(
            frame_f32,
            "CURL VORTEX FIELD   ·   BINARY GRAVITY   ·   DOMAIN-WARPED NEBULA",
            128.0,
            856.0,
            kind="mono",
            size=17,
            alpha=ui_a * 0.82,
            tracking=3.0,
            align="left",
            palette="metallic_gold",
            glow_strength=0.35,
        )

    return frame_f32


# =============================================================================
# ACT 4 (12.5s – 17.0s): CINEMATIC WORLD SYNTHESIS / 光と空間の創造
# =============================================================================
def _terrain_height(wx, wz):
    """Deterministic multi-octave alpine ridge heightfield with central canyon valley."""
    h1 = 1.0 - np.abs(np.sin(wx * 0.36 + wz * 0.14 + 0.6 * np.cos(wz * 0.22)))
    h2 = 1.0 - np.abs(np.sin(wx * 0.82 - wz * 0.31 + 1.1))
    h3 = 0.5 + 0.5 * np.sin(wx * 1.9 + wz * 0.75)
    raw = (h1 ** 1.7) * 2.25 + (h2 ** 1.5) * 0.82 + h3 * 0.24
    # Carve sweeping glacial canyon valley toward the eclipsed sun
    valley = 1.0 - 0.74 * np.exp(-((wx / 2.35) ** 2))
    return raw * valley


def render_act4_world(t, bass, energy, typo):
    tl = t - 12.5  # 0.0 -> 4.5s
    horizon_ratio = 0.56
    horizon_y = int(HEIGHT * horizon_ratio)  # 604
    warp_out = ease_in_cubic(sub_t(tl, 3.65, 4.50))

    # Sun gently rises above the canyon horizon
    sun_x_n = 0.0 + 0.04 * math.sin(tl * 0.5)
    sun_y_n = -0.18 - 0.07 * ease_out_cubic(sub_t(tl, 0.0, 3.5))
    sun_x_px = WIDTH * 0.5 + sun_x_n * (HEIGHT * 0.5)
    sun_y_px = HEIGHT * 0.5 + sun_y_n * (HEIGHT * 0.5)

    # 1. Atmospheric twilight sky + clouds + volumetric god-rays at (SH, SW)
    small = np.zeros((SH, SW, 3), dtype=np.float32)
    sky_u = np.clip((GY + 1.0) / (1.0 + (horizon_ratio * 2.0 - 1.0)), 0.0, 1.0)  # 0 zenith -> 1 horizon

    # Zenith cosmos -> twilight cobalt -> warm amber-gold horizon band
    small[:, :, 0] = 6.0 + 36.0 * (sky_u ** 1.8) + 175.0 * (sky_u ** 5.2)
    small[:, :, 1] = 10.0 + 48.0 * (sky_u ** 1.5) + 115.0 * (sky_u ** 4.5)
    small[:, :, 2] = 28.0 + 78.0 * (sky_u ** 1.2) + 45.0 * (sky_u ** 3.0) - 22.0 * (sky_u ** 6.0)

    # Drifting procedural volumetric clouds lit from below by the sun
    cloud_f = domain_warp_field(GX * 1.45 + tl * 0.06, GY * 2.6 - 0.4, tl * 0.25, octaves=3)
    cloud_mask = np.clip(cloud_f * 0.85 + 0.15, 0.0, 1.0) * np.exp(-((GY + 0.38) / 0.46) ** 2)
    small[:, :, 0] += cloud_mask * (52.0 + 95.0 * sky_u)
    small[:, :, 1] += cloud_mask * (42.0 + 68.0 * sky_u)
    small[:, :, 2] += cloud_mask * (78.0 + 36.0 * (1.0 - sky_u))

    # Volumetric crepuscular god-rays radiating from eclipsed prism sun!
    dx_s = GX - sun_x_n
    dy_s = GY - sun_y_n
    r_s = np.sqrt(dx_s * dx_s + dy_s * dy_s) + 1e-6
    a_s = np.arctan2(dy_s, dx_s)

    rays = (
        0.52
        + 0.28 * np.sin(a_s * 11.0 + tl * 0.35)
        + 0.20 * np.cos(a_s * 19.0 - tl * 0.48)
    )
    rays = np.maximum(0.0, rays) ** 2.2
    ray_env = np.exp(-r_s * (1.25 - 0.35 * warp_out)) * (0.65 + 0.35 * bass + 0.9 * warp_out)
    small[:, :, 0] += rays * ray_env * 165.0
    small[:, :, 1] += rays * ray_env * 135.0
    small[:, :, 2] += rays * ray_env * 110.0

    # Solar eclipse corona & golden-cyan bloom
    corona = np.exp(-((r_s - 0.185) / 0.065) ** 2) * (1.1 + 0.25 * bass)
    inner_orb = np.exp(-((r_s / 0.145) ** 6))
    small[:, :, 0] += corona * 245.0
    small[:, :, 1] += corona * 195.0
    small[:, :, 2] += corona * 135.0
    # Dark obsidian eclipse core with subtle warm rim
    small *= (1.0 - 0.86 * inner_orb)[:, :, None]
    rim_ring = np.exp(-((r_s - 0.148) / 0.014) ** 2)
    small[:, :, 0] += rim_ring * 255.0
    small[:, :, 1] += rim_ring * 238.0
    small[:, :, 2] += rim_ring * 195.0

    # Anamorphic flare building toward finale warp
    add_anamorphic_flare(small, sun_x_n, sun_y_n, 0.32 + 1.35 * warp_out, streak_len=1.45, warm=0.72)

    frame_f32 = upsample_rgb(small)
    img = Image.fromarray(np.clip(frame_f32, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # 2. Twinkling Zenith Starfield & Sleek Planetary Ring around Eclipse
    for i in range(_star_n):
        tw = 0.4 + 0.6 * math.sin(t * 2.4 + STARS_PHASE[i])
        y_fade = clamp(1.0 - STARS_Y[i] / (HEIGHT * 0.44))
        al = int(tw * y_fade * 215.0)
        if al < 14:
            continue
        col = rgba_tuple(215, 240, 255, al) if STARS_TINT[i] > 0.3 else rgba_tuple(255, 228, 185, al)
        safe_circle(draw, STARS_X[i], STARS_Y[i], STARS_R[i], fill=col)

    # Diagonal translucent prism ring around the eclipsed sun
    ring_pts = []
    for k in range(73):
        ang = k * math.tau / 72.0
        rx = math.cos(ang) * 198.0
        ry = math.sin(ang) * 42.0
        # Tilt by -16 degrees
        ct, st = math.cos(-0.28), math.sin(-0.28)
        px = sun_x_px + rx * ct - ry * st
        py = sun_y_px + rx * st + ry * ct
        ring_pts.append((px, py))
    for k in range(len(ring_pts) - 1):
        # Brighter on front arc
        front = k < 36
        al = 145 if front else 55
        draw.line([ring_pts[k], ring_pts[k + 1]], fill=rgba_tuple(255, 222, 160, al), width=2 if front else 1)

    # 3. Seamless 22-Layer Scrolling 3D Perspective Alpine Mountain Terrain!
    dz = 1.05
    scroll = tl * (3.6 + 2.5 * warp_out)
    base_idx = int(math.floor(scroll / dz))
    frac = (scroll / dz) - base_idx

    n_samples = 96
    wx_grid = np.linspace(-13.5, 13.5, n_samples, dtype=np.float32)
    fov_m = 920.0
    cam_y = 2.05 + 0.16 * math.sin(tl * 0.85)
    cam_bank = 0.025 * math.sin(tl * 0.65)
    cb, sb = math.cos(cam_bank), math.sin(cam_bank)

    for k in range(22, 0, -1):
        z_cam = (k - frac) * dz + 1.35
        wz = (base_idx + k) * dz
        depth_t = clamp((z_cam - 1.35) / 23.0)  # 0 near -> 1 far

        hs = _terrain_height(wx_grid, wz)
        inv_z = fov_m / z_cam
        sx = WIDTH * 0.5 + (wx_grid * inv_z)
        sy = horizon_y - (hs - cam_y * (0.28 + 0.72 * (1.0 - depth_t))) * inv_z * 0.72
        # Subtle camera roll
        dx_r = sx - WIDTH * 0.5
        dy_r = sy - horizon_y
        sx_r = WIDTH * 0.5 + dx_r * cb - dy_r * sb
        sy_r = np.minimum(horizon_y + 2.0, horizon_y + dx_r * sb + dy_r * cb)

        # Atmospheric perspective mountain fill
        mr = int(lerp(7.0, 48.0, depth_t ** 0.85))
        mg = int(lerp(12.0, 38.0, depth_t ** 0.85))
        mb = int(lerp(24.0, 68.0, depth_t ** 0.85))
        m_alpha = int(clamp((1.0 - smoothstep(0.86, 1.0, depth_t)) * 250.0, 0, 255))

        poly = [(float(sx_r[0]), float(horizon_y + 2))]
        ridge_pts = []
        for i in range(n_samples):
            pt = (float(sx_r[i]), float(sy_r[i]))
            poly.append(pt)
            ridge_pts.append(pt)
        poly.append((float(sx_r[-1]), float(horizon_y + 2)))

        draw.polygon(poly, fill=(mr, mg, mb, m_alpha))

        # Luminous topographic contour ridgeline (golden near sun canyon, cyan on outer ridges!)
        crest_a = int(clamp((1.0 - depth_t * 0.78) * (155.0 + 45.0 * bass), 12, 235))
        for i in range(n_samples - 1):
            center_warm = math.exp(-((wx_grid[i] / 4.2) ** 2))
            lr = int(lerp(65.0, 255.0, center_warm))
            lg = int(lerp(225.0, 195.0, center_warm))
            lb = int(lerp(255.0, 110.0, center_warm))
            draw.line([ridge_pts[i], ridge_pts[i + 1]], fill=(lr, lg, lb, crest_a), width=2 if k <= 6 else 1)

    draw_embers(draw, t, alpha_scale=0.85, y_min=0.0, y_max=horizon_y - 10)

    # 4. Real-Time Perspective Animated Water Reflection (Full-HD NumPy Gather!)
    full_arr = np.array(img, dtype=np.float32)
    water_h = HEIGHT - horizon_y
    d = np.linspace(0.0, 1.0, water_h, dtype=np.float32)[:, None]
    x_norm = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    inv_d = 1.0 / (d + 0.055)

    wave_y = np.sin(inv_d * 1.85 - t * 5.2 + x_norm * 7.5) * (1.2 + 8.5 * d)
    wave_x = (
        np.sin(inv_d * 2.35 - t * 4.7 + x_norm * 12.0)
        + 0.45 * np.cos(inv_d * 4.0 - t * 6.6 - x_norm * 18.0)
    ) * (2.2 + 19.0 * (d ** 1.25))

    base_sy = (horizon_y - 1.0) - np.arange(water_h, dtype=np.float32)[:, None] * 0.94
    src_y = np.clip((base_sy + wave_y).astype(np.int32), 0, horizon_y - 1)
    src_x = np.clip((np.arange(WIDTH, dtype=np.int32)[None, :] + wave_x.astype(np.int32)), 0, WIDTH - 1)

    water = full_arr[src_y, src_x]

    # Fresnel attenuation + deep twilight cobalt ocean tint
    fresnel = (0.72 - 0.34 * (d ** 0.72))[:, :, None]
    water *= fresnel
    water[:, :, 0] *= 0.88
    water[:, :, 1] *= 0.95
    water[:, :, 2] = np.minimum(255.0, water[:, :, 2] * 1.09 + 7.5 * d)

    # Sparkling solar glitter path dancing across water ripples!
    sun_x_screen_n = (sun_x_px / WIDTH) * 2.0 - 1.0
    sun_dx = (x_norm - sun_x_screen_n) / (0.042 + 0.165 * d)
    glitter_env = np.exp(-sun_dx * sun_dx)
    rip = np.maximum(
        0.0,
        np.sin(inv_d * 3.0 - t * 6.4 + x_norm * 20.0) * np.cos(inv_d * 1.65 + t * 3.1 - x_norm * 13.0),
    )
    glitter = (rip ** 3.6) * glitter_env * (1.35 - 0.25 * d) * (1.0 + 0.35 * bass)
    water[:, :, 0] += glitter * 255.0
    water[:, :, 1] += glitter * 212.0
    water[:, :, 2] += glitter * 145.0

    # Soft misty horizon seam blending water and distant valley
    seam = np.exp(-((d * water_h) / 14.0) ** 2)
    water[:, :, 0] += seam * 68.0
    water[:, :, 1] += seam * 85.0
    water[:, :, 2] += seam * 105.0

    full_arr[horizon_y:, :, :] = water

    # 5. Refined Upper-Sky Editorial Typography (13.1s – 16.2s)
    ui_a = ease_out_cubic(sub_t(tl, 0.55, 1.25)) * (1.0 - smoothstep(3.35, 3.85, tl))
    if ui_a > 0.02:
        typo.render_hero_text(
            full_arr,
            "04  //  WORLD SYNTHESIS",
            WIDTH * 0.5,
            126.0,
            kind="mono",
            size=19,
            alpha=ui_a * 0.92,
            tracking=7.0,
            clip_progress=sub_t(tl, 0.55, 1.05),
            palette="metallic_gold",
            glow_color=(255, 190, 95),
            glow_strength=0.45,
        )
        typo.render_hero_text(
            full_arr,
            typo.pick_text("光と空間を、自在に描く。", "SCULPT LIGHT, SPACE & HORIZONS."),
            WIDTH * 0.5,
            190.0,
            kind="cjk_bold" if typo.has_cjk else "latin_bold",
            size=64 if typo.has_cjk else 54,
            alpha=ui_a,
            tracking=8.0 if typo.has_cjk else 5.0,
            clip_progress=sub_t(tl, 0.70, 1.35),
            palette="metallic_ice",
            glow_color=(255, 195, 110),
            glow_strength=0.58,
            sheen_pos=lerp(-0.3, 1.3, sub_t(tl, 1.6, 3.0)),
        )

    return full_arr


# =============================================================================
# ACT 5 (17.0s – 22.0s): APEX FINALE — FABLE 5.2 Hero Monolith & Lockup
# =============================================================================
def render_act5_finale(t, bass, energy, typo, monolith):
    core_quads, ring_quads = monolith
    tl = t - 17.0  # 0.0 -> 5.0s
    fade_out = 1.0 - ease_in_cubic(sub_t(tl, 4.10, 5.00))

    # Serene luxury obsidian-aurora backdrop
    f_bg = domain_warp_field(GX * 1.15, GY * 1.15, t * 0.36, octaves=3)
    halo = np.exp(-((GX ** 2) * 0.65 + ((GY + 0.18) ** 2) * 1.15) / 0.42)
    neb = np.clip(0.5 + 0.5 * f_bg, 0.0, 1.0)

    small = np.zeros((SH, SW, 3), dtype=np.float32)
    small[:, :, 0] = 5.0 + halo * 52.0 + neb * 16.0
    small[:, :, 1] = 8.0 + halo * 72.0 + neb * 28.0
    small[:, :, 2] = 16.0 + halo * 105.0 + neb * 46.0

    # Grand drop impact shockwave ring & anamorphic lens flare
    if tl < 1.35:
        rr = 0.06 + tl * 1.65
        rfade = (1.0 - tl / 1.35) ** 1.8
        shock = np.exp(-((np.sqrt(GX * GX + (GY + 0.22) ** 2) - rr) / 0.028) ** 2) * rfade
        small[:, :, 0] += shock * 255.0
        small[:, :, 1] += shock * 215.0
        small[:, :, 2] += shock * 145.0

    flare_amt = 0.24 + 1.10 * math.exp(-tl * 2.8) + 0.22 * math.exp(-((tl - 1.35) / 0.25) ** 2)
    add_anamorphic_flare(small, 0.0, -0.24, flare_amt, streak_len=1.55, warm=0.68)

    frame_f32 = upsample_rgb(small)
    img = Image.fromarray(np.clip(frame_f32, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle cathedral dust embers rising gracefully
    draw_embers(draw, t, alpha_scale=0.90 * fade_out)

    # Sculpted 3D Fable Monolith Emblem in upper-center
    emb_cx = WIDTH * 0.5
    emb_cy = HEIGHT * 0.36
    emb_in = ease_out_expo(sub_t(tl, 0.0, 0.95))
    emb_scale = (0.68 + 0.32 * emb_in) * (1.0 + 0.03 * bass)

    # Gentle showcase turn (keeps 'F' proudly legible!)
    yaw_core = math.sin(tl * 0.85) * 0.34 + (1.0 - emb_in) * 0.85
    pitch_core = 0.10 * math.cos(tl * 0.65)
    R_core = rot_matrix(pitch_core, yaw_core, 0.0)
    R_ring = rot_matrix(pitch_core * 0.7, -yaw_core * 0.65, tl * 0.18)

    cam_pos = np.array([0.0, 0.0, -5.2], dtype=np.float32)
    fov = 960.0

    # Fine precision halo circle behind 3D emblem
    safe_circle(draw, emb_cx, emb_cy, 198.0 * emb_scale, outline=rgba_tuple(95, 225, 255, int(65 * emb_in)), width=1)
    safe_circle(draw, emb_cx, emb_cy, 222.0 * emb_scale, outline=rgba_tuple(255, 195, 105, int(52 * emb_in)), width=1)

    # Render outer faceted octagonal prism ring
    render_3d_quads(
        draw,
        (ring_quads * emb_scale) @ R_ring.T,
        cam_pos,
        fov,
        emb_cx,
        emb_cy,
        base_color=(14, 22, 42),
        key_color=(85, 228, 255),
        rim_color=(255, 195, 95),
        spec_power=38.0,
        edge_glow=0.82,
        alpha_fill=242,
    )
    # Render inner sculpted 'F' prism monolith
    render_3d_quads(
        draw,
        (core_quads * emb_scale) @ R_core.T,
        cam_pos,
        fov,
        emb_cx,
        emb_cy,
        base_color=(24, 28, 44),
        key_color=(255, 228, 170),
        rim_color=(80, 230, 255),
        spec_power=44.0,
        edge_glow=0.92,
        alpha_fill=252,
    )

    # Expanding luminous hairline divider below FABLE 5.2
    div_p = ease_out_expo(sub_t(tl, 0.75, 1.55))
    if div_p > 0.01:
        half_w = 340.0 * div_p
        dy = 762.0
        draw.line([(WIDTH * 0.5 - half_w, dy), (WIDTH * 0.5 + half_w, dy)], fill=rgba_tuple(255, 212, 130, int(195 * div_p)), width=2)
        # Center diamond spark
        dm = 6.0 * div_p
        draw.polygon(
            [(WIDTH * 0.5, dy - dm), (WIDTH * 0.5 + dm, dy), (WIDTH * 0.5, dy + dm), (WIDTH * 0.5 - dm, dy)],
            fill=rgba_tuple(255, 245, 220, int(245 * div_p)),
        )

    frame_f32 = np.array(img, dtype=np.float32)

    # Iconic Metallic Hero Title Lockup: FABLE 5.2
    logo_a = ease_out_cubic(sub_t(tl, 0.25, 0.95))
    # Two synchronized diagonal specular light sweeps (at t=18.3s and t=19.8s!)
    sheen = None
    if 0.85 <= tl <= 2.15:
        sheen = lerp(-0.35, 1.38, sub_t(tl, 0.85, 2.15))
    elif 2.40 <= tl <= 3.65:
        sheen = lerp(-0.35, 1.38, sub_t(tl, 2.40, 3.65))

    tracking_anim = lerp(34.0, 20.0, ease_out_cubic(sub_t(tl, 0.25, 1.45)))
    typo.render_hero_text(
        frame_f32,
        "FABLE 5.2",
        WIDTH * 0.5,
        672.0,
        kind="latin_bold",
        size=112,
        alpha=logo_a,
        tracking=tracking_anim,
        clip_progress=sub_t(tl, 0.25, 0.90),
        palette="metallic_gold",
        glow_color=(255, 192, 95),
        glow_strength=0.78,
        sheen_pos=sheen,
    )

    # Japanese Signature Tagline
    tag_a = ease_out_cubic(sub_t(tl, 0.95, 1.65))
    typo.render_hero_text(
        frame_f32,
        typo.pick_text("想像の、その先へ。", "BEYOND IMAGINATION."),
        WIDTH * 0.5,
        822.0,
        kind="cjk_bold" if typo.has_cjk else "latin_bold",
        size=44 if typo.has_cjk else 36,
        alpha=tag_a,
        tracking=10.0 if typo.has_cjk else 8.0,
        clip_progress=sub_t(tl, 0.95, 1.60),
        palette="metallic_ice",
        glow_color=(75, 225, 255),
        glow_strength=0.55,
    )

    # Technical Capability Footer
    foot_a = ease_out_cubic(sub_t(tl, 1.35, 2.05))
    typo.render_hero_text(
        frame_f32,
        "MAXIMUM CAPABILITY SHOWCASE   ·   3D  ·  FLUID  ·  OPTICS  ·  AUDIO",
        WIDTH * 0.5,
        894.0,
        kind="mono",
        size=17,
        alpha=foot_a * 0.78,
        tracking=4.0,
        palette="ice_cyan",
        glow_strength=0.25,
    )

    # Final graceful fade to obsidian black
    frame_f32 *= fade_out
    return frame_f32


# =============================================================================
# CINEMA POST-PROCESSING & LIVE TELEMETRY SHOWCASE HUD
# =============================================================================
def apply_cinema_post(frame_f32, frame_idx, t, bass, spec_bars, typo, impact_strength=0.0):
    """Dual-radius optical bloom, impact chromatic aberration, HDR shoulder, grain, & showcase HUD."""
    # 1. Dual-Radius Optical Bloom (computed at quarter-res for speed & velvety halation)
    small = frame_f32[::4, ::4, :]
    bright = np.clip((small - 132.0) * 1.65, 0.0, 255.0).astype(np.uint8)
    b_img = Image.fromarray(bright, mode="RGB")
    b_tight = b_img.filter(ImageFilter.GaussianBlur(radius=5.5)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)
    b_wide = b_img.filter(ImageFilter.GaussianBlur(radius=16.0)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)

    bloom_boost = 1.0 + 0.25 * bass + 0.45 * impact_strength
    frame_f32 += np.array(b_tight, dtype=np.float32) * (0.36 * bloom_boost)
    frame_f32 += np.array(b_wide, dtype=np.float32) * (0.24 * bloom_boost)

    # 2. Smooth Filmic Highlight Shoulder (prevents harsh digital clipping on white-hot peaks)
    hi = np.maximum(0.0, frame_f32 - 205.0)
    frame_f32 = np.minimum(frame_f32, 205.0) + 50.0 * (1.0 - np.exp(-hi / 62.0))

    # 3. Impact-Triggered RGB Chromatic Aberration (IMAX lens dispersion on major drops)
    ca_px = int(round(impact_strength * 7.5))
    if ca_px >= 1:
        shifted = frame_f32.copy()
        shifted[:, ca_px:, 0] = frame_f32[:, :-ca_px, 0]
        shifted[:, :-ca_px, 2] = frame_f32[:, ca_px:, 2]
        frame_f32 = shifted

    # 4. Vignette + Precomputed Rolling Cinema Film Grain
    frame_f32 *= VIGNETTE
    ox = (frame_idx * 37) % 120
    oy = (frame_idx * 53) % 120
    grain = GRAIN_SHEET[oy : oy + HEIGHT, ox : ox + WIDTH]
    frame_f32 += grain[:, :, None]

    # 5. Sleek Translucent Cinema Letterbox Frame & Live Audio-Synced Micro-HUD
    hud_fade = smoothstep(0.15, 0.65, t) * (1.0 - smoothstep(21.05, 21.85, t))
    if hud_fade > 0.02:
        bar_h = 46
        # Darken top and bottom cinema letterbox strips cleanly
        frame_f32[:bar_h, :, :] *= (1.0 - 0.78 * hud_fade)
        frame_f32[HEIGHT - bar_h :, :, :] *= (1.0 - 0.78 * hud_fade)

    u8 = np.clip(frame_f32, 0.0, 255.0).astype(np.uint8)

    if hud_fade > 0.02:
        img = Image.fromarray(u8, mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")
        bar_h = 46
        al_line = int(68 * hud_fade)
        al_txt = int(185 * hud_fade)
        al_dim = int(125 * hud_fade)

        draw.line([(0, bar_h), (WIDTH, bar_h)], fill=rgba_tuple(110, 225, 255, al_line), width=1)
        draw.line([(0, HEIGHT - bar_h), (WIDTH, HEIGHT - bar_h)], fill=rgba_tuple(110, 225, 255, al_line), width=1)

        mono_sm = typo.get_font("mono", 14)

        # Top-Left Brand Stamp
        draw.text((34, 15), "FABLE 5.2  //  MAXIMUM CAPABILITY REEL", font=mono_sm, fill=rgba_tuple(220, 240, 255, al_txt))

        # Top-Right Live Running Timecode
        sec_int = int(t)
        f_rem = frame_idx % FPS
        tc = f"TC  00:00:{sec_int:02d}:{f_rem:02d}   |   1080P · 30FPS"
        bb_tc = draw.textbbox((0, 0), tc, font=mono_sm)
        draw.text((WIDTH - 34 - (bb_tc[2] - bb_tc[0]), 15), tc, font=mono_sm, fill=rgba_tuple(170, 220, 250, al_dim))

        # Bottom-Left Active Chapter Indicator + Thin Progress Track
        if t < 3.5:
            chap = "01 / 05   GENESIS"
        elif t < 8.0:
            chap = "02 / 05   3D GEOMETRY ENGINE"
        elif t < 12.5:
            chap = "03 / 05   FLUID & PARTICLE PHYSICS"
        elif t < 17.0:
            chap = "04 / 05   CINEMATIC WORLD SYNTHESIS"
        else:
            chap = "05 / 05   FABLE 5.2 APEX"
        draw.text((34, HEIGHT - 31), chap, font=mono_sm, fill=rgba_tuple(255, 212, 145, al_txt))

        # Subtle master timeline progress hairline centered in bottom bar
        prog_w = 420.0
        px0 = (WIDTH - prog_w) * 0.5
        py = HEIGHT - 23.0
        draw.line([(px0, py), (px0 + prog_w, py)], fill=rgba_tuple(255, 255, 255, int(38 * hud_fade)), width=2)
        draw.line([(px0, py), (px0 + prog_w * clamp(t / DURATION), py)], fill=rgba_tuple(95, 232, 255, int(195 * hud_fade)), width=2)

        # Bottom-Right Live 20-Band Audio Spectrum Visualizer (synced to real synthesized WAV!)
        n_b = len(spec_bars)
        bw = 5.0
        gap = 3.0
        total_w = n_b * (bw + gap) - gap
        sx0 = WIDTH - 34.0 - total_w
        base_y = HEIGHT - 12.0
        for b_i in range(n_b):
            val = float(spec_bars[b_i])
            bh = max(2.0, val * 22.0)
            bx = sx0 + b_i * (bw + gap)
            warm = b_i / max(1, n_b - 1)
            cr = int(lerp(75, 255, warm))
            cg = int(lerp(225, 195, warm))
            cb = int(lerp(255, 105, warm))
            safe_rect(draw, bx, base_y - bh, bx + bw, base_y, fill=rgba_tuple(cr, cg, cb, int(205 * hud_fade)))

        u8 = np.asarray(img, dtype=np.uint8)

    return u8


# =============================================================================
# MASTER COMPOSITOR & FFMPEG RENDER PIPELINE
# =============================================================================
def compute_impact_envelope(t):
    """Returns optical flash & chromatic aberration impulse strength around major drops."""
    imp = 0.0
    for ts, peak in ((1.00, 0.45), (3.50, 0.95), (8.00, 1.00), (12.50, 0.85), (17.00, 1.00)):
        dt = t - ts
        if -0.14 <= dt < 0.0:
            imp = max(imp, peak * (1.0 + dt / 0.14) ** 2 * 0.65)
        elif 0.0 <= dt < 0.55:
            imp = max(imp, peak * math.exp(-dt * 7.2))
    return imp


def render_master_frame(frame_idx, t, bass, energy, spec_bars, typo, surf_a, surf_b, part_data, monolith):
    # Seamless Act routing with smooth optical cross-dissolve at Act 3 -> Act 4 aurora transition
    if t < 3.5:
        frame = render_act1_genesis(t, bass, energy, typo)
    elif t < 8.0:
        frame = render_act2_geometry(t, bass, energy, typo, surf_a, surf_b)
    elif t < 12.15:
        frame = render_act3_particles(t, bass, energy, typo, part_data)
    elif t < 12.65:
        # Smooth aurora cross-dissolve unveiling Act 4's horizon
        alpha = smoothstep(12.15, 12.65, t)
        f3 = render_act3_particles(t, bass, energy, typo, part_data)
        f4 = render_act4_world(max(12.50, t), bass, energy, typo)
        frame = f3 * (1.0 - alpha) + f4 * alpha
    elif t < 17.0:
        frame = render_act4_world(t, bass, energy, typo)
    else:
        frame = render_act5_finale(t, bass, energy, typo, monolith)

    # Impact luminous transition flash peaking cleanly on cuts (3.5s, 8.0s, 17.0s)
    impact = compute_impact_envelope(t)
    for ts, col in (
        (3.50, (145.0, 232.0, 255.0)),
        (8.00, (255.0, 208.0, 130.0)),
        (17.00, (255.0, 232.0, 175.0)),
    ):
        dt = abs(t - ts)
        if dt < 0.24:
            flash = math.exp(-((dt / 0.095) ** 2)) * 0.62
            frame[:, :, 0] += col[0] * flash
            frame[:, :, 1] += col[1] * flash
            frame[:, :, 2] += col[2] * flash

    return apply_cinema_post(frame, frame_idx, t, bass, spec_bars, typo, impact_strength=impact)


def main():
    if shutil.which("ffmpeg") is None:
        sys.stderr.write("ERROR: ffmpeg not found on PATH.\n")
        sys.exit(1)

    script_dir = Path(__file__).resolve().parent
    output_path = script_dir / "output.mp4"

    t_start = time.time()
    print(f"[FABLE 5.2] Initializing procedural cinema engine ({WIDTH}x{HEIGHT} @ {FPS}fps, {DURATION:.1f}s)...", flush=True)

    typo = TypographyEngine()
    print(f"[FABLE 5.2] Fonts ready (Japanese CJK verified: {typo.has_cjk})", flush=True)

    print("[FABLE 5.2] Synthesizing 48kHz stereo cinema soundtrack & audio-reactive spectrum...", flush=True)
    audio_stereo, frame_bass, frame_energy, frame_spec = synthesize_soundtrack()

    print("[FABLE 5.2] Pre-building 3D parametric surfaces, Fable monolith & 2,500-particle physics...", flush=True)
    surf_a, surf_b = build_parametric_surfaces()
    monolith = build_fable_monolith()
    part_data = simulate_particles()

    tmp_wav = tempfile.NamedTemporaryFile(prefix="fable52_audio_", suffix=".wav", delete=False)
    tmp_wav_path = Path(tmp_wav.name)
    tmp_wav.close()

    proc = None
    try:
        write_wav_file(tmp_wav_path, audio_stereo)

        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-i", str(tmp_wav_path),
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(AUDIO_SR),
            "-movflags", "+faststart",
            "-shortest",
            str(output_path),
        ]

        proc = subprocess.Popen(
            ffmpeg_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

        print(f"[FABLE 5.2] Rendering {TOTAL_FRAMES} frames -> {output_path}", flush=True)
        for f in range(TOTAL_FRAMES):
            t = f / FPS
            frame_u8 = render_master_frame(
                f,
                t,
                float(frame_bass[f]),
                float(frame_energy[f]),
                frame_spec[f],
                typo,
                surf_a,
                surf_b,
                part_data,
                monolith,
            )
            try:
                proc.stdin.write(frame_u8.tobytes())
            except BrokenPipeError:
                break

            if (f + 1) % 60 == 0 or (f + 1) == TOTAL_FRAMES:
                elapsed = time.time() - t_start
                fps_eff = (f + 1) / max(0.01, elapsed)
                eta = (TOTAL_FRAMES - (f + 1)) / max(0.01, fps_eff)
                print(
                    f"  -> Frame {f + 1:3d}/{TOTAL_FRAMES} ({100.0 * (f + 1) / TOTAL_FRAMES:5.1f}%) | "
                    f"{fps_eff:4.1f} fps | ETA {eta:4.1f}s",
                    flush=True,
                )

        if proc.stdin:
            proc.stdin.close()
        stderr_data = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg failed with exit code {ret}:\n{stderr_data}")

        total_time = time.time() - t_start
        size_mb = output_path.stat().st_size / (1024 * 1024)
        print(f"[FABLE 5.2] Done! Saved {output_path} ({size_mb:.2f} MB) in {total_time:.1f}s.", flush=True)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            if tmp_wav_path.exists():
                tmp_wav_path.unlink()
        except Exception:
            pass


if __name__ == "__main__":
    main()
