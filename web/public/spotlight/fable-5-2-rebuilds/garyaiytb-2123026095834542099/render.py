#!/usr/bin/env python3
"""
GTA 系列发展历程 (1997 — Next Era)
Procedural motion-graphics documentary renderer using Pillow, NumPy, and FFmpeg.
Generates procedural multi-era visuals and an era-synced procedural stereo soundtrack,
pipes raw RGB24 frames to FFmpeg, and writes output.mp4 beside this script.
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

# =============================================================================
# 1. CONFIGURATION & CONSTANTS
# =============================================================================

WIDTH = 1280
HEIGHT = 720
FPS = 30
DURATION = 72.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 2160 frames
SAMPLE_RATE = 44100
TRANS_HALF = 0.24  # 0.48s total transition window

SCRIPT_DIR = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
OUTPUT_PATH = SCRIPT_DIR / "output.mp4"

RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

# Timeline scenes: (scene_id, start_s, end_s, transition_in, accent_rgb)
SCENES = [
    ("intro",       0.0,  6.0, "none",   (245, 197,  46)),
    ("era_2d",      6.0, 14.0, "slash",  (245, 184,  46)),
    ("gta3",       14.0, 22.0, "glitch", ( 56, 189, 248)),
    ("vice_city",  22.0, 30.0, "slash",  (255,  77, 166)),
    ("san_andreas",30.0, 38.0, "slash",  ( 74, 222, 128)),
    ("gta4",       38.0, 46.0, "fade",   (209, 174, 108)),
    ("gta5",       46.0, 54.0, "slash",  ( 45, 212, 191)),
    ("evolution",  54.0, 60.0, "fade",   (250, 204,  21)),
    ("gta6",       60.0, 72.0, "fade",   (255, 102, 163)),
]

TIMELINE_STOPS = [
    ( 6.0, "1997 · 2D", (245, 184,  46)),
    (14.0, "2001 · III",( 56, 189, 248)),
    (22.0, "2002 · VC", (255,  77, 166)),
    (30.0, "2004 · SA", ( 74, 222, 128)),
    (38.0, "2008 · IV", (209, 174, 108)),
    (46.0, "2013 · V",  ( 45, 212, 191)),
    (60.0, "NEXT · VI", (255, 102, 163)),
]


# =============================================================================
# 2. MATH, EASING & COLOR UTILITIES
# =============================================================================

def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def phase(t: float, t0: float, t1: float) -> float:
    return clamp((t - t0) / max(1e-6, t1 - t0), 0.0, 1.0)


def ease_out_cubic(t: float) -> float:
    t = clamp(t)
    u = 1.0 - t
    return 1.0 - u * u * u


def ease_in_out_cubic(t: float) -> float:
    t = clamp(t)
    if t < 0.5:
        return 4.0 * t * t * t
    u = -2.0 * t + 2.0
    return 1.0 - (u * u * u) * 0.5


def ease_out_expo(t: float) -> float:
    t = clamp(t)
    return 1.0 if t >= 1.0 else 1.0 - (2.0 ** (-10.0 * t))


def ease_out_back(t: float, s: float = 1.45) -> float:
    t = clamp(t)
    u = t - 1.0
    return 1.0 + (s + 1.0) * (u ** 3) + s * (u ** 2)


def rgb(c: Sequence[float]) -> Tuple[int, int, int]:
    return (
        int(clamp(c[0], 0, 255)),
        int(clamp(c[1], 0, 255)),
        int(clamp(c[2], 0, 255)),
    )


def rgba(c: Sequence[float], a: float = 255) -> Tuple[int, int, int, int]:
    return (
        int(clamp(c[0], 0, 255)),
        int(clamp(c[1], 0, 255)),
        int(clamp(c[2], 0, 255)),
        int(clamp(a, 0, 255)),
    )


def lerp_color(c1: Sequence[float], c2: Sequence[float], t: float) -> Tuple[int, int, int]:
    t = clamp(t)
    return (
        int(lerp(c1[0], c2[0], t)),
        int(lerp(c1[1], c2[1], t)),
        int(lerp(c1[2], c2[2], t)),
    )


def make_vertical_gradient(
    w: int, h: int, stops: Sequence[Tuple[float, Tuple[int, int, int]]]
) -> np.ndarray:
    """Fast vectorized multi-stop vertical RGB gradient (H, W, 3) uint8."""
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    out = np.zeros((h, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        mask = (ys >= p0) & (ys <= p1 if i == len(stops) - 2 else ys < p1)
        if np.any(mask):
            local = (ys[mask] - p0) / max(1e-6, p1 - p0)
            c0_arr = np.array(c0, dtype=np.float32)
            c1_arr = np.array(c1, dtype=np.float32)
            out[mask] = c0_arr[None, :] + (c1_arr - c0_arr)[None, :] * local[:, None]
    col = np.clip(out, 0, 255).astype(np.uint8)
    return np.broadcast_to(col[:, None, :], (h, w, 3)).copy()


def make_vignette_u16(w: int, h: int, strength: float = 0.40) -> np.ndarray:
    """Precomputed fixed-point uint16 vignette multiplier (H, W, 1) scaled by 256."""
    xs = np.linspace(-1.0, 1.0, w, dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, h, dtype=np.float32)
    r2 = xs[None, :] ** 2 * 0.85 + ys[:, None] ** 2 * 1.05
    vig = np.clip(1.0 - strength * np.power(np.clip(r2 - 0.15, 0.0, 2.0), 1.35), 0.42, 1.0)
    return (vig[:, :, None] * 256.0).astype(np.uint16)


def make_grain_bank(w: int, h: int, count: int = 6, amp: float = 5.5) -> List[np.ndarray]:
    rng = np.random.default_rng(1997)
    bank = []
    # Tile a 320x180 noise patch to 1280x720 for ultra-fast precomputation
    tw, th = w // 4, h // 4
    for _ in range(count):
        patch = rng.normal(0.0, amp, (th, tw, 1)).astype(np.int16)
        tiled = np.tile(patch, (4, 4, 3))
        bank.append(tiled)
    return bank


# =============================================================================
# 3. CROSS-PLATFORM FONT MANAGER (VERIFIED CJK GLYPH SUPPORT)
# =============================================================================

class FontManager:
    """Discovers and caches real CJK + Latin display fonts across macOS/Linux/Windows."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[str, int], ImageFont.ImageFont] = {}
        self.cjk_bold: Optional[Tuple[str, int]] = None
        self.cjk_reg: Optional[Tuple[str, int]] = None
        self.latin_bold: Optional[Tuple[str, int]] = None
        self._discover()

    @staticmethod
    def _supports_cjk(path: str, index: int) -> bool:
        try:
            f = ImageFont.truetype(path, 28, index=index)
            m1 = bytes(f.getmask("侠"))
            m2 = bytes(f.getmask("盗"))
            m3 = bytes(f.getmask("车"))
            m4 = bytes(f.getmask("城"))
            return (
                len(m1) > 16
                and len(m2) > 16
                and m1 != m2
                and m2 != m3
                and m3 != m4
            )
        except Exception:
            return False

    @staticmethod
    def _supports_latin(path: str, index: int) -> bool:
        try:
            f = ImageFont.truetype(path, 28, index=index)
            m1 = bytes(f.getmask("G"))
            m2 = bytes(f.getmask("9"))
            return len(m1) > 8 and len(m2) > 8 and m1 != m2
        except Exception:
            return False

    @staticmethod
    def _face_name(path: str, index: int) -> Tuple[str, str]:
        try:
            f = ImageFont.truetype(path, 24, index=index)
            fam, style = f.getname()
            return (fam or "", style or "")
        except Exception:
            return ("", "")

    def _discover(self) -> None:
        cjk_priority_files = [
            # macOS
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
            # Linux
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Bold.otf",
            "/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
            # Windows
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
        ]

        # Check macOS AssetsV2 for PingFang if moved on newer macOS releases
        assets_dir = Path("/System/Library/AssetsV2")
        if assets_dir.exists():
            try:
                for p in assets_dir.glob("com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc"):
                    cjk_priority_files.insert(0, str(p))
            except Exception:
                pass

        # Optionally augment via fc-list if present
        if shutil.which("fc-list"):
            try:
                res = subprocess.run(
                    ["fc-list", ":lang=zh", "-f", "%{file}\n"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                )
                if res.returncode == 0:
                    for line in res.stdout.splitlines():
                        p = line.strip()
                        if p and p not in cjk_priority_files:
                            cjk_priority_files.append(p)
            except Exception:
                pass

        # Also scan standard directories if still thin
        seen = set()
        candidates: List[str] = []
        for p in cjk_priority_files:
            if p not in seen and os.path.isfile(p):
                seen.add(p)
                candidates.append(p)

        if len(candidates) < 2:
            for root_dir in [
                "/System/Library/Fonts",
                "/Library/Fonts",
                os.path.expanduser("~/Library/Fonts"),
                "/usr/share/fonts",
                "/usr/local/share/fonts",
                "C:/Windows/Fonts",
            ]:
                if not os.path.isdir(root_dir):
                    continue
                for r, _, files in os.walk(root_dir):
                    for fn in files:
                        low = fn.lower()
                        if low.endswith((".ttc", ".ttf", ".otf")) and any(
                            k in low
                            for k in (
                                "pingfang", "hiragino", "heiti", "noto", "sourcehan",
                                "wqy", "yahei", "msyh", "simhei", "song", "cjk", "han",
                                "droid", "unicode",
                            )
                        ):
                            full = os.path.join(r, fn)
                            if full not in seen:
                                seen.add(full)
                                candidates.append(full)

        best_bold_score = -10**9
        best_reg_score = -10**9

        for path in candidates:
            max_idx = 14 if path.lower().endswith(".ttc") else 1
            for idx in range(max_idx):
                try:
                    ImageFont.truetype(path, 24, index=idx)
                except Exception:
                    break
                if not self._supports_cjk(path, idx):
                    continue
                fam, style = self._face_name(path, idx)
                tag = f"{Path(path).name} {fam} {style}".lower()

                base_score = 0
                if "pingfang" in tag:
                    base_score += 55
                elif "noto sans cjk" in tag or "source han sans" in tag:
                    base_score += 52
                elif "hiragino sans gb" in tag:
                    base_score += 50
                elif "heiti" in tag or "yahei" in tag or "msyh" in tag:
                    base_score += 42
                elif "wqy" in tag or "zenhei" in tag or "microhei" in tag:
                    base_score += 36
                elif "song" in tag or "ming" in tag or "serif" in tag:
                    base_score += 12
                else:
                    base_score += 22

                if any(k in tag for k in (" sc", "hans", " gb", "chs", "cn")):
                    base_score += 18
                if any(k in tag for k in (" tc", " hk", " jp", " kr", "hant")):
                    base_score -= 10

                b_score = base_score
                if any(k in tag for k in ("bold", "semibold", "w6", "w7", "heavy", "demi", "bd")):
                    b_score += 30
                elif "medium" in tag:
                    b_score += 18
                elif any(k in tag for k in ("light", "thin", "ultralight", "w2", "w3")):
                    b_score -= 15

                r_score = base_score
                if any(k in tag for k in ("regular", "normal", "w3", "w4", "medium")):
                    r_score += 26
                elif any(k in tag for k in ("bold", "heavy", "black", "w7", "w8")):
                    r_score -= 10
                elif any(k in tag for k in ("thin", "ultralight")):
                    r_score -= 14

                if b_score > best_bold_score:
                    best_bold_score = b_score
                    self.cjk_bold = (path, idx)
                if r_score > best_reg_score:
                    best_reg_score = r_score
                    self.cjk_reg = (path, idx)

        if self.cjk_reg is None:
            self.cjk_reg = self.cjk_bold
        if self.cjk_bold is None:
            self.cjk_bold = self.cjk_reg

        # Discover a punchy Latin display bold font for years & GTA titles
        latin_candidates = [
            "/System/Library/Fonts/Supplemental/Impact.ttf",
            "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Avenir Next Condensed.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "C:/Windows/Fonts/impact.ttf",
            "C:/Windows/Fonts/ariblk.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
        for path in latin_candidates:
            if not os.path.isfile(path):
                continue
            max_idx = 12 if path.lower().endswith(".ttc") else 1
            chosen_idx = None
            for idx in range(max_idx):
                try:
                    ImageFont.truetype(path, 24, index=idx)
                except Exception:
                    break
                if not self._supports_latin(path, idx):
                    continue
                _, style = self._face_name(path, idx)
                sl = style.lower()
                if any(k in sl for k in ("condensed bold", "heavy", "black", "bold")):
                    chosen_idx = idx
                    break
                if chosen_idx is None:
                    chosen_idx = idx
            if chosen_idx is not None:
                self.latin_bold = (path, chosen_idx)
                break

        if self.latin_bold is None:
            self.latin_bold = self.cjk_bold

    def get(self, role: str, size: int) -> ImageFont.ImageFont:
        size = max(8, int(size))
        key = (role, size)
        if key in self._cache:
            return self._cache[key]
        spec = (
            self.cjk_bold
            if role == "bold"
            else (self.latin_bold if role == "display" else self.cjk_reg)
        )
        font: ImageFont.ImageFont
        if spec is not None:
            try:
                font = ImageFont.truetype(spec[0], size, index=spec[1])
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


# =============================================================================
# 4. SAFE DRAWING, TEXT & COMPOSITING HELPERS
# =============================================================================

def safe_rect(draw: ImageDraw.ImageDraw, box: Sequence[float], **kw) -> None:
    x0, y0, x1, y1 = box
    if x1 > x0 and y1 > y0:
        draw.rectangle([x0, y0, x1, y1], **kw)


def safe_rounded_rect(
    draw: ImageDraw.ImageDraw, box: Sequence[float], radius: float = 10, **kw
) -> None:
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return
    r = max(0.0, min(float(radius), (x1 - x0) * 0.5, (y1 - y0) * 0.5))
    draw.rounded_rectangle([x0, y0, x1, y1], radius=r, **kw)


def safe_ellipse(draw: ImageDraw.ImageDraw, box: Sequence[float], **kw) -> None:
    x0, y0, x1, y1 = box
    if x1 > x0 and y1 > y0:
        draw.ellipse([x0, y0, x1, y1], **kw)


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> Tuple[int, int, int, int]:
    if not text:
        return (0, 0, 0, 0)
    b = draw.textbbox((0, 0), text, font=font)
    return (b[2] - b[0], b[3] - b[1], b[0], b[1])


def draw_text_left(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
    shadow: bool = True,
    shadow_offset: Tuple[int, int] = (2, 2),
) -> Tuple[int, int]:
    if not text or fill[3] <= 2:
        return (0, 0)
    tw, th, _, _ = text_size(draw, text, font)
    if shadow:
        sa = int(fill[3] * 0.65)
        draw.text((x + shadow_offset[0], y + shadow_offset[1]), text, font=font, fill=(0, 0, 0, sa))
    draw.text((x, y), text, font=font, fill=fill)
    return (tw, th)


def draw_text_center(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
    shadow: bool = True,
    shadow_offset: Tuple[int, int] = (2, 3),
    outline_color: Optional[Tuple[int, int, int, int]] = None,
    outline_px: int = 0,
) -> Tuple[int, int]:
    if not text or fill[3] <= 2:
        return (0, 0)
    tw, th, bx, by = text_size(draw, text, font)
    px = cx - tw * 0.5 - bx
    py = cy - th * 0.5 - by
    if shadow:
        sa = int(fill[3] * 0.72)
        draw.text((px + shadow_offset[0], py + shadow_offset[1]), text, font=font, fill=(0, 0, 0, sa))
    if outline_px > 0 and outline_color is not None:
        oc = (outline_color[0], outline_color[1], outline_color[2], int(outline_color[3] * (fill[3] / 255.0)))
        for dx in range(-outline_px, outline_px + 1):
            for dy in range(-outline_px, outline_px + 1):
                if dx * dx + dy * dy <= outline_px * outline_px + 1 and (dx or dy):
                    draw.text((px + dx, py + dy), text, font=font, fill=oc)
    draw.text((px, py), text, font=font, fill=fill)
    return (tw, th)


def draw_gradient_text(
    base_img: Image.Image,
    x: float,
    y: float,
    text: str,
    font: ImageFont.ImageFont,
    c_top: Tuple[int, int, int],
    c_bot: Tuple[int, int, int],
    center: bool = False,
    outline_px: int = 4,
    outline_rgb: Tuple[int, int, int] = (10, 8, 18),
    alpha: float = 1.0,
) -> None:
    """Renders crisp gradient-filled text with solid outline onto base_img (RGB)."""
    if not text or alpha <= 0.01:
        return
    tmp_draw = ImageDraw.Draw(base_img)
    tw, th, bx, by = text_size(tmp_draw, text, font)
    if tw <= 0 or th <= 0:
        return
    pad = outline_px + 6
    mw, mh = tw + pad * 2, th + pad * 2
    mask = Image.new("L", (mw, mh), 0)
    md = ImageDraw.Draw(mask)
    md.text((pad - bx, pad - by), text, font=font, fill=255)

    grad_np = make_vertical_gradient(mw, mh, [(0.0, c_top), (1.0, c_bot)])
    grad_rgba = Image.fromarray(grad_np, mode="RGB").convert("RGBA")
    if alpha < 0.999:
        m_np = (np.asarray(mask, dtype=np.float32) * clamp(alpha)).astype(np.uint8)
        mask = Image.fromarray(m_np, mode="L")
    grad_rgba.putalpha(mask)

    px = int(round(x - tw * 0.5 - pad)) if center else int(round(x - pad))
    py = int(round(y - th * 0.5 - pad)) if center else int(round(y - pad))

    if outline_px > 0:
        out_mask = mask.filter(ImageFilter.MaxFilter(outline_px * 2 + 1))
        out_rgba = Image.new("RGBA", (mw, mh), (*outline_rgb, 255))
        out_rgba.putalpha(out_mask)
        base_img.paste(out_rgba, (px + 2, py + 3), out_rgba)
        base_img.paste(out_rgba, (px, py), out_rgba)

    base_img.paste(grad_rgba, (px, py), grad_rgba)


def draw_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_outer: float,
    fill: Tuple[int, int, int, int],
    outline: Optional[Tuple[int, int, int, int]] = None,
) -> None:
    r_inner = r_outer * 0.42
    pts = []
    for i in range(10):
        ang = -math.pi * 0.5 + i * math.pi / 5.0
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    draw.polygon(pts, fill=fill, outline=outline)


def add_neon_bloom(base_img: Image.Image, glow_small: Image.Image, intensity: float = 1.0) -> Image.Image:
    """Blurs a 1/4-scale RGB glow canvas and additively composites onto base_img."""
    blurred = glow_small.filter(ImageFilter.GaussianBlur(radius=5.5))
    glow_up = blurred.resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR)
    b_np = np.asarray(base_img, dtype=np.uint16)
    g_np = np.asarray(glow_up, dtype=np.uint16)
    if intensity != 1.0:
        g_np = (g_np * intensity).astype(np.uint16)
    out = np.minimum(b_np + g_np, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGB")


def draw_ring_wedge(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    deg0: float,
    deg1: float,
    fill: Tuple[int, int, int, int],
    outline: Optional[Tuple[int, int, int, int]] = None,
    steps: int = 24,
) -> None:
    pts = []
    for i in range(steps + 1):
        a = math.radians(lerp(deg0, deg1, i / steps))
        pts.append((cx + math.cos(a) * r_out, cy + math.sin(a) * r_out))
    for i in range(steps, -1, -1):
        a = math.radians(lerp(deg0, deg1, i / steps))
        pts.append((cx + math.cos(a) * r_in, cy + math.sin(a) * r_in))
    draw.polygon(pts, fill=fill, outline=outline)


# =============================================================================
# 5. PROCEDURAL MULTI-ERA SOUNDTRACK SYNTHESIZER (PURE NUMPY -> STEREO WAV)
# =============================================================================

def _midi_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _add_stereo(buf: np.ndarray, start_s: float, sig: np.ndarray, gain: float = 1.0, pan: float = 0.0) -> None:
    """Safely mixes mono or stereo signal into stereo buffer buf at start_s."""
    n_total = buf.shape[0]
    i0 = int(round(start_s * SAMPLE_RATE))
    if sig.ndim == 1:
        l_gain = gain * math.sqrt(0.5 * (1.0 - clamp(pan, -1.0, 1.0)))
        r_gain = gain * math.sqrt(0.5 * (1.0 + clamp(pan, -1.0, 1.0)))
        st = np.stack([sig * l_gain, sig * r_gain], axis=1)
    else:
        st = sig * gain
    src_start = 0
    if i0 < 0:
        src_start = -i0
        i0 = 0
    if i0 >= n_total or src_start >= st.shape[0]:
        return
    n_copy = min(n_total - i0, st.shape[0] - src_start)
    if n_copy > 0:
        buf[i0 : i0 + n_copy] += st[src_start : src_start + n_copy]


def _synth_kick(dur: float = 0.28, hi: float = 135.0, lo: float = 44.0) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    freq = lo + (hi - lo) * np.exp(-t * 32.0)
    ph = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.minimum(t / 0.003, 1.0) * np.exp(-t * 12.5)
    return (np.sin(ph) * env).astype(np.float32)


def _synth_snare(rng: np.random.Generator, dur: float = 0.22, gated: bool = False) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # Mild band-shaping with 3-tap average minus low rumble
    smooth = np.convolve(noise, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
    body = np.sin(2.0 * np.pi * (185.0 - 45.0 * np.minimum(t * 14.0, 1.0)) * t) * np.exp(-t * 24.0)
    if gated:
        n_env = np.where(t < dur * 0.78, np.exp(-t * 6.0), np.exp(-(t - dur * 0.78) * 70.0) * math.exp(-dur * 0.78 * 6.0))
    else:
        n_env = np.exp(-t * 18.0)
    env = np.minimum(t / 0.002, 1.0)
    return ((smooth * n_env * 0.65 + body * 0.55) * env).astype(np.float32)


def _synth_hat(rng: np.random.Generator, dur: float = 0.06, decay: float = 55.0) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    raw = rng.normal(0.0, 1.0, n + 1).astype(np.float32)
    hp = raw[1:] - raw[:-1]
    return (hp * np.exp(-t * decay) * 0.35).astype(np.float32)


def _synth_saw_bass(midi: float, dur: float, harmonics: int = 6) -> np.ndarray:
    n = max(16, int(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    hz = _midi_hz(midi)
    sig = np.zeros(n, dtype=np.float32)
    filt_env = np.exp(-t * 6.0)
    for k in range(1, harmonics + 1):
        if hz * k > 9000.0:
            break
        w = (1.0 / k) * (0.45 + 0.55 * (filt_env ** (0.4 * k)))
        sig += np.sin(2.0 * np.pi * hz * k * t) * w
    atk = np.minimum(t / 0.008, 1.0)
    rel = np.minimum((dur - t) / 0.025, 1.0)
    return (sig * atk * np.clip(rel, 0.0, 1.0) * 0.55).astype(np.float32)


def _synth_chip(midi: float, dur: float, duty: float = 0.25) -> np.ndarray:
    n = max(16, int(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    hz = _midi_hz(midi)
    sig = np.zeros(n, dtype=np.float32)
    for k in range(1, 9):
        if hz * k > 10000.0:
            break
        amp = math.sin(math.pi * k * duty) / k
        sig += np.cos(2.0 * np.pi * hz * k * t) * amp
    env = np.minimum(t / 0.004, 1.0) * np.exp(-t * 7.5)
    return (sig * env * 0.55).astype(np.float32)


def _synth_pluck(midi: float, dur: float) -> np.ndarray:
    n = max(16, int(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    hz = _midi_hz(midi)
    sig = (
        np.sin(2.0 * np.pi * hz * t) * np.exp(-t * 3.8)
        + 0.45 * np.sin(2.0 * np.pi * hz * 2.0 * t) * np.exp(-t * 7.5)
        + 0.20 * np.sin(2.0 * np.pi * hz * 3.0 * t) * np.exp(-t * 13.0)
    )
    atk = np.minimum(t / 0.005, 1.0)
    return (sig * atk * 0.42).astype(np.float32)


def _synth_gfunk_lead(midi0: float, midi1: float, dur: float) -> np.ndarray:
    n = max(16, int(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    glide = np.minimum(t / 0.075, 1.0)
    midi_curve = midi0 + (midi1 - midi0) * glide
    vib = 0.16 * np.sin(2.0 * np.pi * 5.6 * t) * np.minimum(t / 0.18, 1.0)
    hz = 440.0 * (2.0 ** ((midi_curve + vib - 69.0) / 12.0))
    ph = 2.0 * np.pi * np.cumsum(hz) / SAMPLE_RATE
    sig = np.sin(ph) + 0.14 * np.sin(2.0 * ph)
    atk = np.minimum(t / 0.02, 1.0)
    rel = np.clip((dur - t) / 0.06, 0.0, 1.0)
    return (sig * atk * rel * 0.36).astype(np.float32)


def _synth_pad_stereo(midis: Sequence[float], dur: float, detune: float = 0.0038, bright: float = 0.35) -> np.ndarray:
    n = max(16, int(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)
    for m in midis:
        hz = _midi_hz(m)
        l_hz = hz * (1.0 - detune)
        r_hz = hz * (1.0 + detune)
        left += np.sin(2.0 * np.pi * l_hz * t) + bright * np.sin(4.0 * np.pi * l_hz * t) + 0.14 * bright * np.sin(6.0 * np.pi * l_hz * t)
        right += np.sin(2.0 * np.pi * r_hz * t) + bright * np.sin(4.0 * np.pi * r_hz * t) + 0.14 * bright * np.sin(6.0 * np.pi * r_hz * t)
    norm = 1.0 / max(1.0, len(midis) * 1.15)
    atk = np.minimum(t / min(0.35, dur * 0.3), 1.0)
    rel = np.clip((dur - t) / min(0.45, dur * 0.35), 0.0, 1.0)
    env = atk * rel * norm
    return np.stack([left * env, right * env], axis=1).astype(np.float32)


def _synth_chime(midi: float, dur: float = 0.32) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    hz = _midi_hz(midi)
    sig = (
        np.sin(2.0 * np.pi * hz * t) * np.exp(-t * 9.0)
        + 0.45 * np.sin(2.0 * np.pi * hz * 2.0 * t) * np.exp(-t * 14.0)
        + 0.22 * np.sin(2.0 * np.pi * hz * 3.01 * t) * np.exp(-t * 20.0)
    )
    return (sig * np.minimum(t / 0.003, 1.0) * 0.40).astype(np.float32)


def _synth_whoosh(rng: np.random.Generator, dur: float = 0.50) -> np.ndarray:
    n = int(dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float32) / SAMPLE_RATE
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    kernel = np.hanning(19).astype(np.float32)
    kernel /= kernel.sum()
    smooth = np.convolve(noise, kernel, mode="same")
    bell = np.sin(np.pi * t / dur) ** 2
    sub = np.sin(2.0 * np.pi * np.cumsum(92.0 - 54.0 * (t / dur)) / SAMPLE_RATE) * np.exp(-t * 7.0)
    return (smooth * bell * 0.30 + sub * 0.35).astype(np.float32)


def generate_soundtrack(wav_path: Path) -> None:
    """Synthesizes a 72.0s era-adaptive procedural stereo soundtrack aligned to 120 BPM."""
    rng = np.random.default_rng(2026)
    n_samples = int(round(DURATION * SAMPLE_RATE))
    mix = np.zeros((n_samples, 2), dtype=np.float32)

    kick = _synth_kick(0.28, 138.0, 44.0)
    kick_heavy = _synth_kick(0.36, 120.0, 38.0)
    snare = _synth_snare(rng, 0.20, gated=False)
    snare_80s = _synth_snare(rng, 0.28, gated=True)
    hat = _synth_hat(rng, 0.055, 60.0)
    hat_open = _synth_hat(rng, 0.14, 22.0)

    # --- Scene 0: Intro (0.0 - 6.0s, D minor dramatic slams + 5 star chimes) ---
    _add_stereo(mix, 0.0, _synth_pad_stereo([38, 45, 50, 53, 57], 6.2, bright=0.35), gain=0.32)
    for t_hit in [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]:
        _add_stereo(mix, t_hit, kick_heavy, gain=0.65)
    for idx, m in enumerate([74, 77, 81, 84, 86]):
        _add_stereo(mix, 2.2 + idx * 0.32, _synth_chime(m, 0.40), gain=0.28, pan=-0.4 + idx * 0.2)

    # --- Scene 1: 1997-1999 2D Era (6.0 - 14.0s, Retro Chiptune D minor) ---
    chords_1 = [[50, 53, 57], [46, 50, 53], [48, 52, 55], [45, 48, 52]]
    bass_1 = [38, 34, 36, 33]
    for bar in range(4):
        bt = 6.0 + bar * 2.0
        ch = chords_1[bar]
        for step in range(8):
            st = bt + step * 0.25
            _add_stereo(mix, st, _synth_chip(ch[step % 3] + 12, 0.22, duty=0.25), gain=0.26, pan=0.25 if step % 2 else -0.25)
            if step in (0, 3, 6):
                _add_stereo(mix, st, _synth_saw_bass(bass_1[bar], 0.24, harmonics=5), gain=0.40)
            if step in (0, 4):
                _add_stereo(mix, st, kick, gain=0.55)
            if step in (2, 6):
                _add_stereo(mix, st, snare, gain=0.38)
            _add_stereo(mix, st, hat, gain=0.18, pan=0.35)

    # --- Scene 2: 2001 GTA III (14.0 - 22.0s, Rainy Noir Liberty City C minor) ---
    chords_2 = [[48, 55, 58, 62, 63], [44, 51, 55, 58, 60], [41, 48, 51, 55, 56], [43, 50, 53, 56, 59]]
    # Subtle continuous rain ambience
    n_rain = int(8.2 * SAMPLE_RATE)
    rain_raw = rng.normal(0.0, 1.0, n_rain).astype(np.float32)
    rain_sm = np.convolve(rain_raw, np.array([0.2, 0.3, 0.3, 0.2], dtype=np.float32), mode="same")
    rt = np.linspace(0.0, 1.0, n_rain, dtype=np.float32)
    rain_env = np.minimum(rt / 0.08, 1.0) * np.minimum((1.0 - rt) / 0.08, 1.0)
    _add_stereo(mix, 14.0, np.stack([rain_sm * rain_env, np.roll(rain_sm, 173) * rain_env], axis=1), gain=0.055)
    for bar in range(4):
        bt = 14.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_2[bar][:4], 2.15, detune=0.003, bright=0.22), gain=0.30)
        for k, m in enumerate(chords_2[bar]):
            _add_stereo(mix, bt + k * 0.14, _synth_pluck(m + 12, 0.85), gain=0.22, pan=-0.35 + k * 0.18)
        _add_stereo(mix, bt, kick_heavy, gain=0.60)
        _add_stereo(mix, bt + 0.75, kick, gain=0.35)
        _add_stereo(mix, bt + 1.0, snare, gain=0.45)
        for s in range(8):
            _add_stereo(mix, bt + s * 0.25, hat, gain=0.14, pan=-0.2)

    # --- Scene 3: 2002 Vice City (22.0 - 30.0s, 1986 Synthwave A minor) ---
    chords_3 = [[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 60], [55, 59, 62, 67]]
    bass_3 = [45, 41, 36, 43]
    for bar in range(4):
        bt = 22.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_3[bar], 2.1, detune=0.005, bright=0.48), gain=0.34)
        for step in range(8):
            st = bt + step * 0.25
            _add_stereo(mix, st, _synth_saw_bass(bass_3[bar], 0.23, harmonics=7), gain=0.44)
            arp_note = chords_3[bar][step % 4] + (12 if step >= 4 else 0)
            _add_stereo(mix, st, _synth_pluck(arp_note, 0.26), gain=0.24, pan=0.42 * math.sin(step * 1.1))
            if step in (0, 4):
                _add_stereo(mix, st, kick, gain=0.62)
            if step in (2, 6):
                _add_stereo(mix, st, snare_80s, gain=0.52)
            _add_stereo(mix, st, hat_open if step % 4 == 2 else hat, gain=0.20, pan=0.28)

    # --- Scene 4: 2004 San Andreas (30.0 - 38.0s, West Coast G-Funk G minor) ---
    chords_4 = [[55, 58, 62, 65], [51, 55, 58, 62], [48, 51, 55, 58], [50, 54, 57, 60]]
    bass_4 = [43, 39, 36, 38]
    gfunk_mel = [
        (0.0, 79, 82, 0.65), (0.75, 82, 84, 0.50), (1.25, 84, 86, 0.65),
        (2.0, 86, 84, 0.70), (2.75, 84, 82, 0.55), (3.35, 82, 79, 0.60),
        (4.0, 79, 84, 0.75), (4.85, 84, 82, 0.50), (5.40, 82, 79, 0.55),
        (6.0, 79, 81, 0.65), (6.75, 81, 79, 0.55), (7.35, 79, 74, 0.60),
    ]
    for bar in range(4):
        bt = 30.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_4[bar], 2.05, detune=0.003, bright=0.28), gain=0.24)
        for off in [0.0, 0.375, 0.75, 1.25, 1.625]:
            _add_stereo(mix, bt + off, _synth_saw_bass(bass_4[bar], 0.32, harmonics=4), gain=0.48)
        for off in [0.0, 0.875, 1.0]:
            _add_stereo(mix, bt + off, kick_heavy, gain=0.58 if off != 0.875 else 0.36)
        for off in [0.5, 1.5]:
            _add_stereo(mix, bt + off, snare, gain=0.46)
        for s in range(8):
            _add_stereo(mix, bt + s * 0.25, hat, gain=0.17, pan=-0.3)
    for off, m0, m1, d in gfunk_mel:
        _add_stereo(mix, 30.0 + off, _synth_gfunk_lead(m0, m1, d), gain=0.34, pan=0.18)

    # --- Scene 5: 2008 GTA IV (38.0 - 46.0s, Dark Cinematic Strings E minor) ---
    chords_5 = [[40, 47, 52, 55, 59], [36, 43, 48, 52, 55], [45, 52, 57, 60, 64], [35, 42, 47, 51, 54]]
    for bar in range(4):
        bt = 38.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_5[bar], 2.15, detune=0.0045, bright=0.32), gain=0.40)
        _add_stereo(mix, bt, _synth_saw_bass(chords_5[bar][0], 1.85, harmonics=4), gain=0.36)
        _add_stereo(mix, bt, kick_heavy, gain=0.66)
        _add_stereo(mix, bt + 1.0, snare, gain=0.50)
        _add_stereo(mix, bt + 1.5, kick, gain=0.44)
        for s in [0.0, 0.5, 1.0, 1.5]:
            _add_stereo(mix, bt + s, _synth_pluck(chords_5[bar][-1] + 12, 0.45), gain=0.16, pan=-0.25 if s % 1.0 == 0 else 0.25)

    # --- Scene 6: 2013 GTA V (46.0 - 54.0s, Sunlit Electro-Funk F#m -> D -> A -> E) ---
    chords_6 = [[54, 57, 61, 64], [50, 54, 57, 61], [57, 61, 64, 69], [52, 56, 59, 64]]
    bass_6 = [42, 38, 45, 40]
    for bar in range(4):
        bt = 46.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_6[bar], 2.05, detune=0.004, bright=0.44), gain=0.30)
        for step in range(8):
            st = bt + step * 0.25
            if step in (0, 2, 3, 5, 6):
                _add_stereo(mix, st, _synth_saw_bass(bass_6[bar] + (12 if step == 6 else 0), 0.22, harmonics=6), gain=0.42)
            if step in (0, 2, 4, 6):
                _add_stereo(mix, st, kick, gain=0.58)
            if step in (2, 6):
                _add_stereo(mix, st, snare, gain=0.44)
            _add_stereo(mix, st, hat_open if step % 2 == 1 else hat, gain=0.18, pan=0.30)
            if step in (0, 3, 5, 7):
                _add_stereo(mix, st, _synth_pluck(chords_6[bar][step % 4] + 12, 0.34), gain=0.25, pan=-0.35 + (step % 4) * 0.22)

    # --- Scene 7: Evolution Panorama (54.0 - 60.0s, Driving Documentary Pulse) ---
    chords_7 = [[50, 57, 62, 65], [46, 53, 58, 62], [48, 55, 60, 64]]
    for bar in range(3):
        bt = 54.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_7[bar], 2.15, detune=0.004, bright=0.38), gain=0.32)
        for step in range(8):
            st = bt + step * 0.25
            _add_stereo(mix, st, _synth_pluck(chords_7[bar][step % 4] + 12, 0.24), gain=0.22, pan=-0.3 + (step % 4) * 0.2)
            if step in (0, 4):
                _add_stereo(mix, st, kick, gain=0.50)
            _add_stereo(mix, st, hat, gain=0.14)
        _add_stereo(mix, bt + 0.1, _synth_chime(chords_7[bar][-1] + 12, 0.35), gain=0.18)

    # --- Scene 8: GTA VI & Finale (60.0 - 72.0s, Expansive Neon Horizon Anthem) ---
    chords_8 = [
        [54, 57, 61, 64, 68],  # F#m9
        [50, 54, 57, 61, 66],  # Dmaj9
        [45, 52, 57, 61, 64],  # Aadd9
        [52, 56, 59, 64, 68],  # Eadd9
    ]
    bass_8 = [42, 38, 45, 40]
    for bar in range(4):
        bt = 60.0 + bar * 2.0
        _add_stereo(mix, bt, _synth_pad_stereo(chords_8[bar], 2.20, detune=0.0055, bright=0.52), gain=0.40)
        for step in range(8):
            st = bt + step * 0.25
            _add_stereo(mix, st, _synth_saw_bass(bass_8[bar], 0.24, harmonics=6), gain=0.38)
            _add_stereo(mix, st, _synth_pluck(chords_8[bar][step % 5] + 12, 0.32), gain=0.21, pan=0.45 * math.sin(step * 0.9))
            if step in (0, 4):
                _add_stereo(mix, st, kick, gain=0.56)
            if step in (2, 6):
                _add_stereo(mix, st, snare_80s, gain=0.44)
    # Final epilogue chord (68.0 - 72.0s): Lush Amaj9 resolution + 5 golden chimes
    _add_stereo(mix, 67.8, _synth_pad_stereo([45, 52, 57, 61, 64, 68, 71], 4.2, detune=0.005, bright=0.42), gain=0.46)
    _add_stereo(mix, 68.0, kick_heavy, gain=0.55)
    for idx, m in enumerate([76, 80, 81, 83, 88]):
        _add_stereo(mix, 68.1 + idx * 0.22, _synth_chime(m, 0.70), gain=0.22, pan=-0.4 + idx * 0.2)

    # Transition whooshes at scene boundaries
    for _, cut_t, _, trans, _ in SCENES[1:]:
        _add_stereo(mix, cut_t - 0.24, _synth_whoosh(rng, 0.48), gain=0.48 if trans != "fade" else 0.28)

    # Master fade-in / fade-out and warm soft-clip normalization
    fade_in = int(0.18 * SAMPLE_RATE)
    fade_out = int(1.90 * SAMPLE_RATE)
    mix[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)[:, None]
    mix[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]

    peak = float(np.max(np.abs(mix))) + 1e-6
    mix = np.tanh((mix / max(peak, 0.9)) * 1.15) * 0.86
    pcm = np.clip(mix * 32767.0, -32767, 32767).astype("<i2")

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# =============================================================================
# 6. SHARED PROCEDURAL SCENIC PRIMITIVES
# =============================================================================

def draw_palm_tree(
    draw: ImageDraw.ImageDraw,
    base_x: float,
    base_y: float,
    height: float,
    lean: float,
    t: float,
    phase_off: float,
    color: Tuple[int, int, int, int] = (12, 8, 22, 255),
    scale: float = 1.0,
) -> None:
    """Draws an organic curved tropical palm silhouette swaying gently in the breeze."""
    sway = math.sin(t * 1.85 + phase_off) * (9.0 * scale)
    tip_x = base_x + lean + sway
    tip_y = base_y - height
    ctrl_x = base_x + lean * 0.35 + sway * 0.35
    ctrl_y = base_y - height * 0.56

    steps = 10
    left_pts = []
    right_pts = []
    for i in range(steps + 1):
        u = i / steps
        inv = 1.0 - u
        px = inv * inv * base_x + 2 * inv * u * ctrl_x + u * u * tip_x
        py = inv * inv * base_y + 2 * inv * u * ctrl_y + u * u * tip_y
        w = lerp(11.0 * scale, 3.2 * scale, u)
        left_pts.append((px - w * 0.5, py))
        right_pts.append((px + w * 0.5, py))
    draw.polygon(left_pts + right_pts[::-1], fill=color)

    # 7 lush drooping palm fronds with leaflet serrations
    frond_specs = [
        (-2.65, 92, 26), (-2.15, 108, 22), (-1.55, 86, 18),
        (-0.85, 90, 20), (-0.35, 112, 26), (0.18, 96, 30), (-3.00, 74, 32),
    ]
    for idx, (ang, length, droop) in enumerate(frond_specs):
        l = length * scale
        a = ang + math.sin(t * 2.3 + phase_off + idx * 0.6) * 0.045
        ex = tip_x + math.cos(a) * l
        ey = tip_y + math.sin(a) * l + droop * scale
        cx = tip_x + math.cos(a) * l * 0.55
        cy = tip_y + math.sin(a) * l * 0.55 - 10.0 * scale
        pts_top = []
        pts_bot = []
        for s in range(9):
            u = s / 8.0
            inv = 1.0 - u
            fx = inv * inv * tip_x + 2 * inv * u * cx + u * u * ex
            fy = inv * inv * tip_y + 2 * inv * u * cy + u * u * ey
            pts_top.append((fx, fy - 2.2 * scale * (1.0 - u)))
            thick = (16.0 * scale) * math.sin(u * math.pi) * (0.65 + 0.35 * (s % 2))
            pts_bot.append((fx, fy + thick + 2.0 * scale))
        draw.polygon(pts_top + pts_bot[::-1], fill=color)


def draw_skyline_layer(
    draw: ImageDraw.ImageDraw,
    buildings: Sequence[Tuple[int, int, int, int, bool]],
    horizon_y: int,
    body_color: Tuple[int, int, int, int],
    win_colors: Sequence[Tuple[int, int, int, int]],
    seed: int,
    t: float,
    beacon_color: Optional[Tuple[int, int, int, int]] = None,
    glow_draw: Optional[ImageDraw.ImageDraw] = None,
) -> None:
    """Draws stylized architectural skyscrapers with deterministic lit windows & spires."""
    rng = np.random.default_rng(seed)
    for bx, bw, bh, style, has_spire in buildings:
        top = horizon_y - bh
        safe_rect(draw, [bx, top, bx + bw, horizon_y], fill=body_color)
        if style == 1:
            # Stepped Art-Deco setback crown
            cw = max(8, bw * 0.56)
            cx0 = bx + (bw - cw) * 0.5
            safe_rect(draw, [cx0, top - 16, cx0 + cw, top], fill=body_color)
            top -= 16
        elif style == 2:
            # Slanted modern glass roof
            draw.polygon([(bx, top), (bx + bw, top - 18), (bx + bw, top)], fill=body_color)
        if has_spire:
            sx = bx + bw * 0.5
            draw.line([(sx, top), (sx, top - 28)], fill=body_color, width=2)
            if beacon_color is not None and math.sin(t * 3.2 + bx * 0.1) > 0.15:
                safe_ellipse(draw, [sx - 3, top - 31, sx + 3, top - 25], fill=beacon_color)
                if glow_draw is not None:
                    safe_ellipse(
                        glow_draw,
                        [sx / 4 - 2, (top - 28) / 4 - 2, sx / 4 + 2, (top - 28) / 4 + 2],
                        fill=rgb(beacon_color),
                    )
        # Lit window rows
        cols = max(1, (bw - 10) // 9)
        rows = max(1, (bh - 16) // 12)
        for r in range(rows):
            wy = horizon_y - bh + 10 + r * 12
            if wy >= horizon_y - 6:
                break
            for c in range(cols):
                if rng.random() < 0.34:
                    wx = bx + 6 + c * 9
                    wc = win_colors[int(rng.integers(0, len(win_colors)))]
                    safe_rect(draw, [wx, wy, wx + 4, wy + 5], fill=wc)
                    if glow_draw is not None and rng.random() < 0.25:
                        safe_rect(glow_draw, [wx / 4, wy / 4, wx / 4 + 1.5, wy / 4 + 1.5], fill=rgb(wc))


def draw_retro_supercar_rear(
    draw: ImageDraw.ImageDraw,
    glow_draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float,
    bob: float,
) -> None:
    """Draws an iconic 1980s low-slung wedge supercar (rear view) with neon underglow."""
    y = cy + bob
    s = scale
    # Neon magenta underglow shadow
    safe_ellipse(draw, [cx - 105 * s, y + 30 * s, cx + 105 * s, y + 52 * s], fill=(255, 45, 165, 90))
    safe_ellipse(glow_draw, [(cx - 95 * s) / 4, (y + 32 * s) / 4, (cx + 95 * s) / 4, (y + 48 * s) / 4], fill=(220, 30, 150))

    # Wide rear tires
    safe_rounded_rect(draw, [cx - 94 * s, y + 8 * s, cx - 56 * s, y + 42 * s], radius=5 * s, fill=(12, 10, 18, 255))
    safe_rounded_rect(draw, [cx + 56 * s, y + 8 * s, cx + 94 * s, y + 42 * s], radius=5 * s, fill=(12, 10, 18, 255))

    # Lower rear chassis
    body_pts = [
        (cx - 96 * s, y + 26 * s),
        (cx - 92 * s, y - 6 * s),
        (cx - 66 * s, y - 34 * s),
        (cx + 66 * s, y - 34 * s),
        (cx + 92 * s, y - 6 * s),
        (cx + 96 * s, y + 26 * s),
    ]
    draw.polygon(body_pts, fill=(32, 18, 52, 255), outline=(255, 120, 210, 180))

    # Cabin greenhouse & rear louvers
    cab_pts = [
        (cx - 62 * s, y - 34 * s),
        (cx - 46 * s, y - 56 * s),
        (cx + 46 * s, y - 56 * s),
        (cx + 62 * s, y - 34 * s),
    ]
    draw.polygon(cab_pts, fill=(18, 12, 34, 255), outline=(90, 225, 255, 190))
    for i in range(4):
        ly = y - 50 * s + i * 5 * s
        lw = lerp(38 * s, 52 * s, i / 3.0)
        draw.line([(cx - lw, ly), (cx + lw, ly)], fill=(255, 110, 185, 120), width=max(1, int(2 * s)))

    # Rear spoiler wing
    safe_rect(draw, [cx - 96 * s, y - 38 * s, cx + 96 * s, y - 32 * s], fill=(24, 14, 42, 255), outline=(255, 95, 190, 210))

    # Twin glowing crimson tail-light bar
    safe_rounded_rect(draw, [cx - 84 * s, y - 6 * s, cx - 26 * s, y + 9 * s], radius=3 * s, fill=(255, 36, 86, 255))
    safe_rounded_rect(draw, [cx + 26 * s, y - 6 * s, cx + 84 * s, y + 9 * s], radius=3 * s, fill=(255, 36, 86, 255))
    safe_rect(draw, [cx - 76 * s, y - 2 * s, cx - 34 * s, y + 4 * s], fill=(255, 180, 195, 255))
    safe_rect(draw, [cx + 34 * s, y - 2 * s, cx + 76 * s, y + 4 * s], fill=(255, 180, 195, 255))

    # Bloom for tail lights
    safe_rect(glow_draw, [(cx - 86 * s) / 4, (y - 7 * s) / 4, (cx - 24 * s) / 4, (y + 10 * s) / 4], fill=(255, 35, 85))
    safe_rect(glow_draw, [(cx + 24 * s) / 4, (y - 7 * s) / 4, (cx + 86 * s) / 4, (y + 10 * s) / 4], fill=(255, 35, 85))

    # Glowing Vice license plate & quad exhausts
    safe_rounded_rect(draw, [cx - 18 * s, y + 3 * s, cx + 18 * s, y + 17 * s], radius=2 * s, fill=(65, 235, 255, 220))
    for ex in (-44, -32, 32, 44):
        safe_ellipse(draw, [cx + (ex - 4) * s, y + 20 * s, cx + (ex + 4) * s, y + 28 * s], fill=(255, 165, 90, 210))


def draw_muscle_coupe_and_duo(
    draw: ImageDraw.ImageDraw,
    glow_draw: ImageDraw.ImageDraw,
    cx: float,
    ground_y: float,
    t: float,
) -> None:
    """Draws a silhouetted Vice muscle coupe with neon glow and Lucia & Jason beside it."""
    # Ground neon reflection pool
    safe_ellipse(draw, [cx - 175, ground_y - 10, cx + 175, ground_y + 18], fill=(255, 65, 165, 78))
    safe_ellipse(glow_draw, [(cx - 155) / 4, (ground_y - 8) / 4, (cx + 155) / 4, (ground_y + 14) / 4], fill=(220, 45, 145))

    # Stylized side-3/4 muscle coupe silhouette
    car_pts = [
        (cx - 158, ground_y - 6),
        (cx - 162, ground_y - 34),
        (cx - 144, ground_y - 46),
        (cx - 82, ground_y - 52),
        (cx - 34, ground_y - 82),
        (cx + 58, ground_y - 82),
        (cx + 102, ground_y - 50),
        (cx + 156, ground_y - 42),
        (cx + 162, ground_y - 10),
    ]
    draw.polygon(car_pts, fill=(14, 9, 24, 255), outline=(255, 115, 195, 160))
    # Sleek cabin window glow
    win_pts = [
        (cx - 66, ground_y - 54),
        (cx - 28, ground_y - 76),
        (cx + 50, ground_y - 76),
        (cx + 88, ground_y - 52),
    ]
    draw.polygon(win_pts, fill=(56, 26, 74, 210), outline=(92, 225, 255, 140))
    # Wheels
    for wx in (cx - 102, cx + 98):
        safe_ellipse(draw, [wx - 26, ground_y - 28, wx + 26, ground_y + 20], fill=(8, 6, 14, 255), outline=(255, 105, 185, 160))
        safe_ellipse(draw, [wx - 13, ground_y - 15, wx + 13, ground_y + 7], fill=(45, 26, 62, 255))
    # Glowing tail-light (left) & warm headlight (right)
    safe_rounded_rect(draw, [cx - 162, ground_y - 40, cx - 142, ground_y - 28], radius=3, fill=(255, 38, 92, 255))
    safe_rounded_rect(draw, [cx + 144, ground_y - 38, cx + 162, ground_y - 28], radius=3, fill=(255, 226, 150, 255))
    safe_rect(glow_draw, [(cx - 166) / 4, (ground_y - 42) / 4, (cx - 138) / 4, (ground_y - 26) / 4], fill=(255, 35, 90))
    safe_rect(glow_draw, [(cx + 140) / 4, (ground_y - 40) / 4, (cx + 166) / 4, (ground_y - 26) / 4], fill=(255, 210, 120))

    # Stylized duo silhouettes (Lucia & Jason) standing to the left of the car facing the bay
    bob = math.sin(t * 1.4) * 1.2
    sil_col = (14, 8, 26, 255)
    rim_col = (255, 130, 195, 190)

    # Jason (taller silhouette)
    jx = cx - 222
    jy = ground_y + 6
    safe_ellipse(draw, [jx - 11, jy - 122 + bob, jx + 11, jy - 100 + bob], fill=sil_col, outline=rim_col)
    draw.polygon([
        (jx - 20, jy - 96 + bob), (jx + 20, jy - 96 + bob),
        (jx + 15, jy - 46), (jx + 16, jy), (jx + 4, jy), (jx, jy - 38),
        (jx - 4, jy), (jx - 16, jy), (jx - 15, jy - 46),
    ], fill=sil_col, outline=rim_col)

    # Lucia (beside Jason)
    lx = cx - 182
    ly = ground_y + 6
    safe_ellipse(draw, [lx - 10, ly - 112 + bob * 0.8, lx + 10, ly - 92 + bob * 0.8], fill=sil_col, outline=(95, 232, 255, 190))
    # Flowing hair accent
    draw.polygon([
        (lx + 4, ly - 110 + bob * 0.8), (lx + 16, ly - 94 + bob * 0.8), (lx + 11, ly - 78 + bob * 0.8), (lx + 2, ly - 88 + bob * 0.8)
    ], fill=sil_col)
    draw.polygon([
        (lx - 15, ly - 88 + bob * 0.8), (lx + 15, ly - 88 + bob * 0.8),
        (lx + 13, ly - 44), (lx + 12, ly), (lx + 2, ly), (lx, ly - 38),
        (lx - 2, ly), (lx - 12, ly), (lx - 13, ly - 44),
    ], fill=sil_col, outline=(95, 232, 255, 190))


# =============================================================================
# 7. EDITORIAL CARD & PERSISTENT TIMELINE HUD COMPONENTS
# =============================================================================

def draw_editorial_card(
    draw: ImageDraw.ImageDraw,
    fonts: FontManager,
    lt: float,
    accent: Tuple[int, int, int],
    chapter_tag: str,
    year_text: str,
    title: str,
    subtitle: str,
    bullets: Sequence[str],
    footer_tag: str,
    card_x: float = 46.0,
    card_y: float = 64.0,
    card_w: float = 542.0,
    card_h: float = 562.0,
    card_alpha_mul: float = 1.0,
) -> None:
    """Draws the clean documentary glass card with staggered kinetic typography."""
    if card_alpha_mul <= 0.01:
        return
    enter = ease_out_cubic(phase(lt, 0.05, 0.65))
    slide_x = lerp(-36.0, 0.0, enter)
    alpha = enter * clamp(card_alpha_mul)

    x0 = card_x + slide_x
    y0 = card_y
    x1 = x0 + card_w
    y1 = y0 + card_h

    # Glass background & subtle edge light
    safe_rounded_rect(draw, [x0, y0, x1, y1], radius=18, fill=rgba((10, 14, 22), 210 * alpha), outline=rgba((255, 255, 255), 42 * alpha), width=1)
    # Crisp vertical accent bar on left edge
    safe_rounded_rect(draw, [x0, y0 + 18, x0 + 6, y1 - 18], radius=3, fill=rgba(accent, 245 * alpha))

    tx = x0 + 32

    # 1. Chapter Pill Badge
    p_pill = ease_out_cubic(phase(lt, 0.15, 0.55)) * clamp(card_alpha_mul)
    f_pill = fonts.get("display", 15)
    pw, ph, _, _ = text_size(draw, chapter_tag, f_pill)
    safe_rounded_rect(
        draw,
        [tx, y0 + 26, tx + pw + 26, y0 + 54],
        radius=14,
        fill=rgba(accent, 42 * p_pill),
        outline=rgba(accent, 200 * p_pill),
        width=1,
    )
    draw_text_center(draw, tx + (pw + 26) * 0.5, y0 + 40, chapter_tag, f_pill, rgba(accent, 255 * p_pill), shadow=False)

    # 2. Giant Year Display
    p_yr = ease_out_cubic(phase(lt, 0.22, 0.72)) * clamp(card_alpha_mul)
    f_yr = fonts.get("display", 60)
    draw_text_left(draw, tx, y0 + 68 + lerp(12, 0, p_yr), year_text, f_yr, rgba(accent, 255 * p_yr), shadow_offset=(3, 4))

    # 3. Chinese Title
    p_ti = ease_out_cubic(phase(lt, 0.38, 0.88)) * clamp(card_alpha_mul)
    f_ti = fonts.get("bold", 34)
    draw_text_left(draw, tx, y0 + 144 + lerp(10, 0, p_ti), title, f_ti, rgba((255, 255, 255), 255 * p_ti), shadow_offset=(2, 3))

    # 4. Subtitle
    p_sub = ease_out_cubic(phase(lt, 0.52, 1.00)) * clamp(card_alpha_mul)
    f_sub = fonts.get("reg", 19)
    draw_text_left(draw, tx, y0 + 194, subtitle, f_sub, rgba((205, 215, 232), 235 * p_sub))

    # 5. Animated Horizontal Divider
    p_div = ease_out_expo(phase(lt, 0.65, 1.30))
    div_w = (card_w - 64) * p_div
    if div_w > 2:
        safe_rect(draw, [tx, y0 + 232, tx + div_w, y0 + 234], fill=rgba(accent, 210 * alpha))

    # 6. Staggered Narrative Beats
    f_body = fonts.get("reg", 20)
    for i, line in enumerate(bullets):
        pb = ease_out_cubic(phase(lt, 0.90 + i * 0.48, 1.42 + i * 0.48)) * clamp(card_alpha_mul)
        if pb <= 0.02:
            continue
        by = y0 + 256 + i * 58 + lerp(12, 0, pb)
        # Diamond bullet marker
        dcx, dcy = tx + 6, by + 13
        draw.polygon(
            [(dcx, dcy - 5), (dcx + 5, dcy), (dcx, dcy + 5), (dcx - 5, dcy)],
            fill=rgba(accent, 250 * pb),
        )
        draw_text_left(draw, tx + 22, by, line, f_body, rgba((240, 244, 250), 250 * pb))

    # 7. Footer Tag Pill
    p_ft = ease_out_cubic(phase(lt, 2.85, 3.45)) * clamp(card_alpha_mul)
    if p_ft > 0.02 and footer_tag:
        fy0 = y1 - 60
        fy1 = y1 - 22
        safe_rounded_rect(
            draw,
            [tx, fy0, x1 - 30, fy1],
            radius=10,
            fill=rgba(accent, 34 * p_ft),
            outline=rgba(accent, 140 * p_ft),
            width=1,
        )
        f_ft = fonts.get("bold", 16)
        draw_text_center(draw, (tx + x1 - 30) * 0.5, (fy0 + fy1) * 0.5, footer_tag, f_ft, rgba((255, 255, 255), 240 * p_ft), shadow=False)


def draw_wanted_stars_hud(
    draw: ImageDraw.ImageDraw,
    lit_count: float,
    accent: Tuple[int, int, int],
    alpha: float = 1.0,
) -> None:
    """Draws the iconic GTA 5-star wanted level emblem in the top-right corner."""
    if alpha <= 0.01:
        return
    base_x = WIDTH - 208
    cy = 34
    for i in range(5):
        sx = base_x + i * 36
        lit = clamp(lit_count - i, 0.0, 1.0)
        if lit > 0.01:
            scale = 1.0 + 0.22 * math.sin(lit * math.pi)
            draw_star(draw, sx, cy, 13.0 * scale, rgba(accent, 255 * alpha), outline=rgba((255, 255, 255), 180 * alpha))
        else:
            draw_star(draw, sx, cy, 12.0, rgba((255, 255, 255), 35 * alpha), outline=rgba((255, 255, 255), 85 * alpha))


def draw_timeline_hud(draw: ImageDraw.ImageDraw, fonts: FontManager, t: float) -> None:
    """Draws the persistent bottom GTA history timeline scrubber (6.0s - 67.4s)."""
    if t < 5.9 or t > 67.6:
        return
    alpha = clamp(phase(t, 5.95, 6.50)) * (1.0 - clamp(phase(t, 66.7, 67.5)))
    if alpha <= 0.01:
        return

    y_top = 664
    safe_rect(draw, [0, y_top, WIDTH, HEIGHT], fill=rgba((8, 11, 18), 220 * alpha))
    safe_rect(draw, [0, y_top, WIDTH, y_top + 1], fill=rgba((255, 255, 255), 38 * alpha))

    x_start = 104.0
    x_end = WIDTH - 104.0
    track_y = 682.0
    n = len(TIMELINE_STOPS)

    # Compute continuous normalized progress across the 7 era stops
    idx_f = 0.0
    for i in range(n - 1):
        t0 = TIMELINE_STOPS[i][0]
        t1 = TIMELINE_STOPS[i + 1][0]
        if t >= t1:
            idx_f = float(i + 1)
        elif t >= t0:
            idx_f = i + (t - t0) / max(1e-6, t1 - t0)
            break
    prog = clamp(idx_f / (n - 1), 0.0, 1.0)
    active_idx = min(n - 1, int(idx_f + 0.001))
    active_col = TIMELINE_STOPS[active_idx][2]

    # Track background + glowing active progress beam
    safe_rounded_rect(draw, [x_start, track_y - 2, x_end, track_y + 2], radius=2, fill=rgba((255, 255, 255), 42 * alpha))
    prog_x = lerp(x_start, x_end, prog)
    if prog_x > x_start + 2:
        safe_rounded_rect(draw, [x_start, track_y - 2.5, prog_x, track_y + 2.5], radius=2, fill=rgba(active_col, 240 * alpha))

    f_lbl = fonts.get("display", 13)
    pulse = 0.5 + 0.5 * math.sin(t * 5.0)
    for i, (t_stop, label, col) in enumerate(TIMELINE_STOPS):
        nx = lerp(x_start, x_end, i / (n - 1))
        reached = t >= t_stop - 0.1
        is_cur = i == active_idx
        if is_cur:
            r_ring = 9.0 + pulse * 3.0
            safe_ellipse(draw, [nx - r_ring, track_y - r_ring, nx + r_ring, track_y + r_ring], outline=rgba(col, (120 + 80 * pulse) * alpha), width=2)
            safe_ellipse(draw, [nx - 6, track_y - 6, nx + 6, track_y + 6], fill=rgba(col, 255 * alpha), outline=rgba((255, 255, 255), 230 * alpha), width=2)
            l_col = rgba((255, 255, 255), 255 * alpha)
        elif reached:
            safe_ellipse(draw, [nx - 4.5, track_y - 4.5, nx + 4.5, track_y + 4.5], fill=rgba(col, 235 * alpha))
            l_col = rgba((205, 214, 228), 215 * alpha)
        else:
            safe_ellipse(draw, [nx - 4, track_y - 4, nx + 4, track_y + 4], fill=rgba((70, 80, 98), 220 * alpha))
            l_col = rgba((130, 142, 162), 175 * alpha)
        draw_text_center(draw, nx, 703, label, f_lbl, l_col, shadow=False)


# =============================================================================
# 8. SCENE RENDERERS (ALL 9 CHAPTERS)
# =============================================================================

class VideoRenderer:
    """Holds cached static backgrounds, masks, fonts, and renders every frame."""

    def __init__(self) -> None:
        self.fonts = FontManager()
        self.vig_u16 = make_vignette_u16(WIDTH, HEIGHT, strength=0.38)
        self.grain_bank = make_grain_bank(WIDTH, HEIGHT, count=6, amp=4.8)

        # Precompute static sky/backdrop arrays for fast per-frame copying
        self.bg_gta3 = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (7, 15, 24)),
            (0.45, (16, 36, 52)),
            (0.74, (28, 54, 70)),
            (1.00, (10, 18, 28)),
        ])
        self.bg_vc = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (22, 8, 52)),
            (0.28, (96, 20, 102)),
            (0.48, (232, 58, 124)),
            (0.54, (255, 160, 74)),
            (0.58, (30, 14, 58)),
            (1.00, (14, 8, 30)),
        ])
        self.bg_sa = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (44, 22, 14)),
            (0.32, (132, 56, 24)),
            (0.56, (226, 134, 46)),
            (0.72, (246, 194, 104)),
            (0.78, (36, 24, 18)),
            (1.00, (18, 14, 14)),
        ])
        self.bg_gta4 = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (12, 17, 24)),
            (0.42, (36, 48, 60)),
            (0.68, (86, 86, 82)),
            (0.76, (30, 36, 44)),
            (1.00, (14, 17, 22)),
        ])
        self.bg_gta5 = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (12, 74, 122)),
            (0.35, (38, 148, 202)),
            (0.60, (134, 206, 232)),
            (0.74, (244, 214, 148)),
            (1.00, (18, 30, 42)),
        ])
        self.bg_evo = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (8, 12, 22)),
            (0.55, (14, 22, 38)),
            (1.00, (7, 10, 18)),
        ])
        self.bg_gta6 = make_vertical_gradient(WIDTH, HEIGHT, [
            (0.00, (14, 8, 42)),
            (0.28, (76, 22, 98)),
            (0.52, (218, 56, 128)),
            (0.62, (255, 144, 86)),
            (0.64, (22, 14, 52)),
            (1.00, (10, 8, 28)),
        ])

        # Precompute Intro 6 comic-panel polygons & masks
        self.intro_panels = [
            [(0, 0), (444, 0), (408, 354), (0, 380)],
            [(456, 0), (854, 0), (824, 344), (420, 354)],
            [(866, 0), (1280, 0), (1280, 370), (836, 344)],
            [(0, 392), (408, 366), (442, 720), (0, 720)],
            [(420, 366), (824, 356), (858, 720), (454, 720)],
            [(836, 356), (1280, 382), (1280, 720), (870, 720)],
        ]
        self.intro_masks: List[Image.Image] = []
        for poly in self.intro_panels:
            m = Image.new("L", (WIDTH, HEIGHT), 0)
            ImageDraw.Draw(m).polygon(poly, fill=255)
            self.intro_masks.append(m)

        # Deterministic skylines
        self.skyline_gta3 = self._gen_buildings(560, 1280, 34, 85, 275, seed=2001)
        self.skyline_gta4 = self._gen_buildings(540, 1280, 30, 95, 290, seed=2008)
        self.skyline_gta5 = self._gen_buildings(560, 1280, 26, 75, 245, seed=2013)
        self.skyline_gta6 = self._gen_buildings(420, 1265, 36, 48, 175, seed=2026)

        # Precompute GTA III rain streaks
        rng_r = np.random.default_rng(3001)
        self.rain_x = rng_r.uniform(0, WIDTH + 200, 140)
        self.rain_y = rng_r.uniform(0, HEIGHT, 140)
        self.rain_v = rng_r.uniform(620, 980, 140)
        self.rain_len = rng_r.uniform(16, 34, 140)

        # Precompute GTA VI twilight stars & bokeh motes
        rng_s = np.random.default_rng(6006)
        self.stars_6 = [
            (float(rng_s.uniform(40, WIDTH - 40)), float(rng_s.uniform(18, 250)), float(rng_s.uniform(1.0, 2.4)), float(rng_s.uniform(0, 6.28)))
            for _ in range(72)
        ]
        self.bokeh_6 = [
            (float(rng_s.uniform(60, WIDTH - 60)), float(rng_s.uniform(0, HEIGHT)), float(rng_s.uniform(14, 38)), float(rng_s.uniform(3.0, 9.0)), int(rng_s.integers(0, 3)))
            for _ in range(28)
        ]

    @staticmethod
    def _gen_buildings(
        x_start: int, x_end: int, count: int, h_min: int, h_max: int, seed: int
    ) -> List[Tuple[int, int, int, int, bool]]:
        rng = np.random.default_rng(seed)
        out = []
        span = (x_end - x_start) / count
        for i in range(count):
            bx = int(x_start + i * span + rng.uniform(-10, 8))
            bw = int(rng.uniform(28, 62))
            bh = int(rng.uniform(h_min, h_max))
            style = int(rng.integers(0, 3))
            spire = bool(bh > (h_min + h_max) * 0.62 and rng.random() < 0.5)
            out.append((bx, bw, bh, style, spire))
        return out

    # -------------------------------------------------------------------------
    # SCENE 0: INTRO COMIC PANEL MONTAGE (0.0s - 6.0s)
    # -------------------------------------------------------------------------
    def render_intro(self, lt: float) -> Image.Image:
        canvas = Image.new("RGB", (WIDTH, HEIGHT), (8, 8, 12))
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        gdraw = ImageDraw.Draw(glow)

        # Render 6 stylized live miniature era panels inside the iconic GTA comic grid
        panel_starts = [0.10, 0.32, 0.54, 0.76, 0.98, 1.20]
        panel_accents = [
            (245, 184, 46), (56, 189, 248), (255, 77, 166),
            (74, 222, 128), (209, 174, 108), (255, 110, 165),
        ]
        panel_tags = ["1997 · 2D", "2001 · III", "2002 · VICE", "2004 · SA", "2008 · IV", "2013-NEXT · V/VI"]
        tag_pos = [(105, 52), (650, 48), (1145, 52), (125, 668), (640, 668), (1115, 668)]

        for idx in range(6):
            p = ease_out_cubic(phase(lt, panel_starts[idx], panel_starts[idx] + 0.42))
            if p <= 0.01:
                continue
            panel_img = Image.new("RGB", (WIDTH, HEIGHT), (12, 14, 20))
            pd = ImageDraw.Draw(panel_img, "RGBA")

            if idx == 0:
                # Mini 2D top-down road & siren pursuit
                safe_rect(pd, [0, 0, 460, 400], fill=(28, 34, 42, 255))
                safe_rect(pd, [150, 0, 290, 400], fill=(42, 46, 54, 255))
                off = (lt * 130) % 52
                for yy in range(-52, 420, 52):
                    safe_rect(pd, [217, yy + off, 223, yy + off + 26], fill=(245, 198, 52, 240))
                safe_rounded_rect(pd, [182, 140, 212, 192], radius=6, fill=(245, 198, 42, 255))
                scol = (255, 42, 72, 255) if int(lt * 9) % 2 == 0 else (45, 150, 255, 255)
                safe_rounded_rect(pd, [230, 225, 260, 278], radius=6, fill=(24, 28, 36, 255), outline=(235, 240, 248, 255), width=2)
                safe_ellipse(pd, [215, 215, 275, 275], fill=rgba(scol, 85))
                safe_rect(pd, [235, 246, 255, 254], fill=scol)
            elif idx == 1:
                # Mini Rainy Liberty City 3D bridge
                panel_img.paste(Image.fromarray(make_vertical_gradient(460, 380, [(0.0, (8, 20, 34)), (1.0, (24, 58, 82))])), (410, 0))
                pd = ImageDraw.Draw(panel_img, "RGBA")
                for bx in range(440, 840, 46):
                    bh = 70 + ((bx * 37) % 130)
                    safe_rect(pd, [bx, 340 - bh, bx + 34, 360], fill=(14, 26, 38, 255))
                draw_arch_y = 265
                draw_pts = [(420 + k * 20, draw_arch_y - 68 * math.sin(k / 20.0 * math.pi)) for k in range(21)]
                pd.line(draw_pts, fill=(56, 189, 248, 220), width=3)
                pd.line([(420, 280), (850, 280)], fill=(120, 210, 250, 200), width=4)
                for k in range(18):
                    rx = 430 + (k * 29 + lt * 45) % 410
                    ry = (k * 53 + lt * 340) % 350
                    pd.line([(rx, ry), (rx - 6, ry + 18)], fill=(140, 220, 255, 130), width=1)
            elif idx == 2:
                # Mini Vice City sunset + palm
                panel_img.paste(Image.fromarray(make_vertical_gradient(460, 390, [(0.0, (36, 10, 74)), (0.55, (238, 62, 134)), (0.8, (255, 168, 76)), (1.0, (38, 12, 66))])), (820, 0))
                pd = ImageDraw.Draw(panel_img, "RGBA")
                safe_ellipse(pd, [985, 118, 1145, 278], fill=(255, 205, 86, 255))
                for s_y in range(205, 280, 12):
                    safe_rect(pd, [980, s_y, 1150, s_y + 4], fill=(238, 68, 132, 255))
                draw_palm_tree(pd, 1215, 375, 230, -52, lt, 0.5, color=(20, 8, 36, 255), scale=0.85)
                draw_palm_tree(pd, 915, 375, 185, 36, lt, 1.8, color=(20, 8, 36, 255), scale=0.72)
            elif idx == 3:
                # Mini San Andreas golden boulevard + Grove green badge
                panel_img.paste(Image.fromarray(make_vertical_gradient(460, 370, [(0.0, (124, 52, 22)), (0.55, (236, 152, 52)), (1.0, (36, 22, 18))])), (0, 355))
                pd = ImageDraw.Draw(panel_img, "RGBA")
                pd.polygon([(0, 620), (140, 505), (275, 585), (445, 530), (445, 720), (0, 720)], fill=(38, 24, 18, 255))
                draw_palm_tree(pd, 82, 720, 210, 32, lt, 1.1, color=(24, 14, 12, 255), scale=0.8)
                draw_palm_tree(pd, 355, 720, 190, -28, lt, 2.3, color=(24, 14, 12, 255), scale=0.75)
                safe_rounded_rect(pd, [132, 475, 308, 522], radius=12, fill=(14, 54, 28, 225), outline=(74, 222, 128, 245), width=2)
                draw_text_center(pd, 220, 498, "GROVE ST.", self.fonts.get("display", 22), (165, 255, 195, 255))
            elif idx == 4:
                # Mini GTA IV moody skyline & Broker cables
                panel_img.paste(Image.fromarray(make_vertical_gradient(470, 380, [(0.0, (24, 34, 44)), (0.55, (72, 78, 82)), (1.0, (16, 22, 28))])), (405, 345))
                pd = ImageDraw.Draw(panel_img, "RGBA")
                for bx in range(440, 840, 42):
                    bh = 95 + ((bx * 23) % 145)
                    safe_rect(pd, [bx, 680 - bh, bx + 32, 720], fill=(18, 24, 32, 255))
                # Gothic bridge cables
                for k in range(10):
                    pd.line([(635, 420), (430 + k * 44, 695)], fill=(209, 174, 108, 120), width=1)
                safe_rect(pd, [618, 420, 652, 720], fill=(28, 32, 38, 255), outline=(209, 174, 108, 170), width=2)
            else:
                # Mini GTA V/VI sunny palm & neon horizon
                panel_img.paste(Image.fromarray(make_vertical_gradient(470, 380, [(0.0, (24, 105, 168)), (0.45, (238, 88, 148)), (0.72, (255, 174, 96)), (1.0, (16, 12, 42))])), (820, 345))
                pd = ImageDraw.Draw(panel_img, "RGBA")
                for bx in range(860, 1240, 36):
                    bh = 55 + ((bx * 19) % 110)
                    safe_rect(pd, [bx, 595 - bh, bx + 26, 610], fill=(22, 16, 48, 255))
                safe_rect(pd, [820, 608, 1280, 720], fill=(18, 14, 46, 220))
                for k in range(8):
                    ly = 620 + k * 12
                    wob = math.sin(lt * 4.0 + k) * 14
                    pd.line([(870 + wob, ly), (1230 + wob, ly)], fill=(255, 105, 180, 110), width=2)
                draw_palm_tree(pd, 1210, 720, 210, -45, lt, 0.7, color=(14, 8, 28, 255), scale=0.78)

            # Darken panel slightly so center title pops with extreme clarity
            pd.rectangle([0, 0, WIDTH, HEIGHT], fill=(6, 8, 14, int(115 + (1.0 - p) * 140)))

            # Small era label inside each comic panel
            draw_text_center(pd, tag_pos[idx][0], tag_pos[idx][1], panel_tags[idx], self.fonts.get("display", 18), rgba(panel_accents[idx], 235 * p))

            canvas.paste(panel_img, (0, 0), self.intro_masks[idx])

            # Brief impact flash along panel border as it slams in
            flash = max(0.0, 1.0 - phase(lt, panel_starts[idx], panel_starts[idx] + 0.35))
            if flash > 0.02:
                cd = ImageDraw.Draw(canvas, "RGBA")
                cd.polygon(self.intro_panels[idx], outline=rgba((255, 255, 255), 220 * flash))

        draw = ImageDraw.Draw(canvas, "RGBA")

        # Bold GTA comic gutters
        for poly in self.intro_panels:
            draw.line(poly + [poly[0]], fill=(6, 6, 10, 255), width=8)

        # Center Hero Title Card slamming in at t = 1.45s
        p_hero = ease_out_back(phase(lt, 1.45, 2.25))
        a_hero = clamp(phase(lt, 1.42, 1.85))
        if a_hero > 0.01:
            hw = 450 * lerp(0.84, 1.0, p_hero)
            hh = 152 * lerp(0.84, 1.0, p_hero)
            cx, cy = WIDTH * 0.5, HEIGHT * 0.5
            # Outer neon glow
            safe_rounded_rect(gdraw, [(cx - hw) / 4, (cy - hh) / 4, (cx + hw) / 4, (cy + hh) / 4], radius=6, outline=(245, 190, 48), width=2)
            # Bold comic-bordered dark hero badge
            safe_rounded_rect(draw, [cx - hw - 6, cy - hh - 6, cx + hw + 6, cy + hh + 6], radius=22, fill=rgba((6, 6, 10), 245 * a_hero))
            safe_rounded_rect(draw, [cx - hw, cy - hh, cx + hw, cy + hh], radius=18, fill=rgba((14, 16, 26), 242 * a_hero), outline=rgba((245, 197, 46), 245 * a_hero), width=3)

            # Top tag
            draw_text_center(draw, cx, cy - 102, "GAMING EVOLUTION · 1997 — NEXT ERA", self.fonts.get("display", 18), rgba((245, 197, 46), 255 * a_hero))

            # Main Title (Gradient gold-to-white with thick GTA black outline)
            draw_gradient_text(
                canvas, cx, cy - 20, "GTA 系列发展历程",
                self.fonts.get("bold", 70),
                (255, 248, 220), (248, 188, 44),
                center=True, outline_px=5, outline_rgb=(8, 8, 12), alpha=a_hero,
            )
            draw = ImageDraw.Draw(canvas, "RGBA")

            # Subtitle
            p_sub = ease_out_cubic(phase(lt, 2.05, 2.75))
            draw_text_center(draw, cx, cy + 62, "从 2D 俯视角实验，到开放世界之王的三十年进化史", self.fonts.get("reg", 24), rgba((232, 238, 248), 245 * p_sub))

            # 5 Wanted Stars lighting up sequentially inside hero badge!
            lit_stars = clamp((lt - 2.20) / 0.32, 0.0, 5.0)
            for i in range(5):
                sx = cx - 96 + i * 48
                sy = cy + 112
                lit = clamp(lit_stars - i, 0.0, 1.0)
                if lit > 0.01:
                    sc = 1.0 + 0.25 * math.sin(lit * math.pi)
                    draw_star(draw, sx, sy, 15.0 * sc, rgba((250, 204, 21), 255 * a_hero), outline=(255, 255, 255, 210))
                    safe_ellipse(gdraw, [(sx - 10) / 4, (sy - 10) / 4, (sx + 10) / 4, (sy + 10) / 4], fill=(245, 190, 40))
                else:
                    draw_star(draw, sx, sy, 14.0, rgba((255, 255, 255), 32 * a_hero), outline=rgba((255, 255, 255), 85 * a_hero))

        return add_neon_bloom(canvas, glow, intensity=0.85)

    # -------------------------------------------------------------------------
    # SCENE 1: 1997-1999 · 2D TOP-DOWN ERA (6.0s - 14.0s)
    # -------------------------------------------------------------------------
    def render_era_2d(self, lt: float) -> Image.Image:
        img = Image.new("RGB", (WIDTH, HEIGHT), (32, 36, 44))
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        scroll_y = lt * 145.0
        # Road grid layout (vertical avenues + scrolling horizontal streets)
        avenues = [640, 915, 1190]
        road_w = 112
        street_pitch = 260

        # Sidewalk base
        safe_rect(draw, [0, 0, WIDTH, HEIGHT], fill=(56, 62, 72, 255))

        # Horizontal streets
        h_off = scroll_y % street_pitch
        h_streets = []
        for y in range(-street_pitch, HEIGHT + street_pitch, street_pitch):
            sy = y + h_off
            h_streets.append(sy)
            safe_rect(draw, [0, sy - road_w * 0.5, WIDTH, sy + road_w * 0.5], fill=(32, 36, 44, 255))
            for x in range(0, WIDTH, 44):
                safe_rect(draw, [x, sy - 2, x + 22, sy + 2], fill=(238, 192, 54, 190))

        # Vertical avenues
        for ax in avenues:
            safe_rect(draw, [ax - road_w * 0.5, 0, ax + road_w * 0.5, HEIGHT], fill=(32, 36, 44, 255))
            d_off = scroll_y % 46
            for y in range(-46, HEIGHT + 46, 46):
                safe_rect(draw, [ax - 2, y + d_off, ax + 2, y + d_off + 24], fill=(238, 192, 54, 210))
            # Crosswalks at intersections
            for sy in h_streets:
                for k in range(-4, 5):
                    safe_rect(draw, [ax + k * 10 - 3, sy - road_w * 0.5 - 12, ax + k * 10 + 3, sy - road_w * 0.5 - 2], fill=(225, 228, 232, 165))
                    safe_rect(draw, [ax + k * 10 - 3, sy + road_w * 0.5 + 2, ax + k * 10 + 3, sy + road_w * 0.5 + 12], fill=(225, 228, 232, 165))

        # Classic GTA 1/2 Faux-3D Extruded Building Rooftops (perspective parallax away from viewport focal center!)
        focal_x, focal_y = 925.0, 355.0
        block_xs = [(460, 574), (706, 848), (982, 1124), (1256, 1340)]
        roof_palettes = [
            ((86, 74, 68), (118, 102, 92)),
            ((68, 82, 96), (96, 114, 130)),
            ((94, 72, 62), (128, 98, 84)),
            ((72, 78, 84), (104, 112, 120)),
        ]
        for row_idx in range(-2, 5):
            by0 = row_idx * street_pitch + h_off + road_w * 0.5 + 10
            by1 = (row_idx + 1) * street_pitch + h_off - road_w * 0.5 - 10
            if by1 < -120 or by0 > HEIGHT + 120:
                continue
            for bi, (bx0, bx1) in enumerate(block_xs):
                h_fac = 0.14 + ((bi * 7 + (row_idx % 3)) % 3) * 0.045
                bcx, bcy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
                dx = (bcx - focal_x) * h_fac
                dy = (bcy - focal_y) * h_fac
                rx0, ry0, rx1, ry1 = bx0 + dx, by0 + dy, bx1 + dx, by1 + dy
                wall_c, roof_c = roof_palettes[(bi + row_idx) % len(roof_palettes)]

                # Building extruded walls
                base_c = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
                roof_c_pts = [(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)]
                for e in range(4):
                    ne = (e + 1) % 4
                    draw.polygon([base_c[e], base_c[ne], roof_c_pts[ne], roof_c_pts[e]], fill=rgba(wall_c, 255), outline=(24, 26, 32, 220))
                # Rooftop surface + industrial rooftop vents / helipad
                safe_rect(draw, [rx0, ry0, rx1, ry1], fill=rgba(roof_c, 255), outline=(42, 46, 54, 255), width=2)
                safe_rect(draw, [rx0 + 10, ry0 + 10, rx1 - 10, ry1 - 10], outline=(62, 68, 78, 170), width=1)
                if (bi + row_idx) % 2 == 0:
                    safe_rect(draw, [rx0 + 18, ry0 + 18, rx0 + 46, ry0 + 40], fill=(74, 80, 90, 255), outline=(42, 46, 54, 255))
                    safe_rect(draw, [rx1 - 44, ry1 - 42, rx1 - 16, ry1 - 18], fill=(74, 80, 90, 255), outline=(42, 46, 54, 255))
                else:
                    # Rooftop helipad H
                    hcx, hcy = (rx0 + rx1) * 0.5, (ry0 + ry1) * 0.5
                    safe_ellipse(draw, [hcx - 24, hcy - 24, hcx + 24, hcy + 24], outline=(245, 200, 62, 195), width=2)
                    draw_text_center(draw, hcx, hcy, "H", self.fonts.get("display", 22), (245, 200, 62, 200), shadow=False)

        # Ambient top-down traffic
        def draw_topdown_car(cx: float, cy: float, w: float, h: float, col: Tuple[int, int, int], police: bool = False, phase_p: float = 0.0) -> None:
            safe_rounded_rect(draw, [cx - w * 0.5 + 4, cy - h * 0.5 + 5, cx + w * 0.5 + 4, cy + h * 0.5 + 5], radius=6, fill=(0, 0, 0, 115))
            safe_rounded_rect(draw, [cx - w * 0.5, cy - h * 0.5, cx + w * 0.5, cy + h * 0.5], radius=6, fill=rgba(col, 255), outline=(18, 20, 26, 255), width=2)
            # Windshield & rear window
            safe_rounded_rect(draw, [cx - w * 0.36, cy - h * 0.28, cx + w * 0.36, cy - h * 0.06], radius=3, fill=(32, 52, 74, 240))
            safe_rounded_rect(draw, [cx - w * 0.34, cy + h * 0.12, cx + w * 0.34, cy + h * 0.28], radius=3, fill=(32, 52, 74, 240))
            # Headlights
            draw.polygon([(cx - w * 0.35, cy - h * 0.5), (cx - w * 0.75, cy - h * 1.45), (cx + w * 0.05, cy - h * 1.45)], fill=(255, 246, 185, 55))
            draw.polygon([(cx + w * 0.35, cy - h * 0.5), (cx - w * 0.05, cy - h * 1.45), (cx + w * 0.75, cy - h * 1.45)], fill=(255, 246, 185, 55))
            if police:
                safe_rect(draw, [cx - w * 0.45, cy - h * 0.14, cx + w * 0.45, cy + h * 0.16], fill=(242, 245, 250, 255))
                red_on = int((lt + phase_p) * 10.0) % 2 == 0
                s_col = (255, 36, 68) if red_on else (42, 148, 255)
                safe_rect(draw, [cx - w * 0.34, cy - 4, cx, cy + 4], fill=(255, 36, 68, 255) if red_on else (110, 30, 42, 255))
                safe_rect(draw, [cx, cy - 4, cx + w * 0.34, cy + 4], fill=(42, 148, 255, 255) if not red_on else (28, 60, 110, 255))
                safe_ellipse(draw, [cx - 48, cy - 48, cx + 48, cy + 48], fill=rgba(s_col, 72))
                safe_ellipse(gdraw, [(cx - 40) / 4, (cy - 40) / 4, (cx + 40) / 4, (cy + 40) / 4], fill=s_col)

        # Ambient cars on side avenues
        draw_topdown_car(622, (lt * 210 + 180) % (HEIGHT + 160) - 80, 32, 62, (196, 64, 58))
        draw_topdown_car(1212, HEIGHT - ((lt * 190 + 120) % (HEIGHT + 160) - 80), 32, 62, (62, 152, 178))

        # Hero yellow sports car weaving smoothly down center avenue (x ≈ 915)
        hero_x = 915 + math.sin(lt * 2.4) * 28.0
        hero_y = 265 + math.cos(lt * 1.7) * 16.0
        draw_topdown_car(hero_x, hero_y, 34, 68, (246, 198, 36))
        # Racing stripes on hero car
        safe_rect(draw, [hero_x - 4, hero_y - 32, hero_x - 1, hero_y + 32], fill=(28, 26, 24, 220))
        safe_rect(draw, [hero_x + 1, hero_y - 32, hero_x + 4, hero_y + 32], fill=(28, 26, 24, 220))

        # Two police cruisers pursuing hero car!
        cop1_x = 890 + math.sin(lt * 2.4 - 0.55) * 24.0
        cop1_y = 395 + math.sin(lt * 1.9) * 14.0
        cop2_x = 946 + math.sin(lt * 2.4 - 0.95) * 22.0
        cop2_y = 465 + math.cos(lt * 1.8) * 14.0
        draw_topdown_car(cop1_x, cop1_y, 34, 68, (28, 32, 40), police=True, phase_p=0.0)
        draw_topdown_car(cop2_x, cop2_y, 34, 68, (28, 32, 40), police=True, phase_p=0.5)

        # Retro Arcade Score HUD (Top-Right)
        score_val = int(12400 + lt * 8650)
        safe_rounded_rect(draw, [1016, 64, 1244, 154], radius=10, fill=(10, 16, 14, 215), outline=(245, 184, 46, 210), width=2)
        draw_text_left(draw, 1034, 74, f"${score_val:07d}", self.fonts.get("display", 28), (245, 206, 62, 255))
        draw_text_left(draw, 1034, 114, "MULTIPLIER  x4   2D TOP-DOWN", self.fonts.get("display", 13), (120, 235, 155, 230))

        # Faint CRT retro scanlines over the right-side gameplay viewport
        arr = np.asarray(add_neon_bloom(img, glow, intensity=0.85), dtype=np.uint8).copy()
        arr[::4, :, :] = (arr[::4, :, :].astype(np.uint16) * 228 >> 8).astype(np.uint8)
        img = Image.fromarray(arr, mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        # Editorial Info Card
        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(245, 184, 46),
            chapter_tag="CHAPTER 01 · 2D ERA",
            year_text="1997 — 1999",
            title="《GTA》 & 《GTA 2》",
            subtitle="从警察 AI 失控 Bug 诞生的自由沙盒",
            bullets=[
                "苏格兰 DMA Design 打造的叛逆犯罪实验",
                "2D 上帝俯视角，打破线性关卡束缚",
                "自由城、罪城、圣安地列斯三城首现",
                "《GTA 2》引入帮派声望与赛博复古都市",
            ],
            footer_tag="核心突破：高自由度开放城市原型",
        )
        draw_wanted_stars_hud(draw, 1.0, (245, 184, 46))
        return img

    # -------------------------------------------------------------------------
    # SCENE 2: 2001 · GTA III — 2D -> 3D REVOLUTION (14.0s - 22.0s)
    # -------------------------------------------------------------------------
    def render_gta3(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_gta3.copy(), mode="RGB")
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        # Phase 1 (0.0 -> 2.4s): True 3D camera pitch morph from 2D top-down grid to 3D wireframe city!
        wire_alpha = 1.0 - ease_in_out_cubic(phase(lt, 1.65, 2.75))
        city_alpha = ease_in_out_cubic(phase(lt, 1.10, 2.50))

        # Draw rainy Liberty City night skyline & Callahan Bridge (fading in cleanly)
        if city_alpha > 0.01:
            horizon_y = 512
            # Harbor water band
            safe_rect(draw, [0, horizon_y, WIDTH, HEIGHT], fill=rgba((9, 18, 28), 255 * city_alpha))

            # Layered skyline silhouette
            draw_skyline_layer(
                draw, self.skyline_gta3, horizon_y,
                body_color=rgba((12, 22, 34), 255 * city_alpha),
                win_colors=[rgba((245, 206, 118), 220 * city_alpha), rgba((110, 205, 245), 185 * city_alpha)],
                seed=2001, t=lt,
                beacon_color=rgba((255, 58, 74), 240 * city_alpha),
                glow_draw=gdraw if city_alpha > 0.4 else None,
            )

            # Iconic Callahan Suspension Bridge sweeping across the harbor
            deck_y = 548
            t1_x, t2_x = 760, 1135
            tower_top = 342
            # Suspension main cables (parabolic catenary!)
            def draw_catenary(x0: float, y0: float, x1: float, y1: float, sag: float) -> None:
                pts = []
                for k in range(21):
                    u = k / 20.0
                    px = lerp(x0, x1, u)
                    py = lerp(y0, y1, u) + sag * 4.0 * u * (1.0 - u)
                    pts.append((px, py))
                draw.line(pts, fill=rgba((82, 182, 232), 210 * city_alpha), width=3)
                for k in range(2, 19, 2):
                    px, py = pts[k]
                    draw.line([(px, py), (px, deck_y)], fill=rgba((92, 165, 205), 115 * city_alpha), width=1)

            draw_catenary(560, deck_y - 12, t1_x, tower_top + 12, 35)
            draw_catenary(t1_x, tower_top + 12, t2_x, tower_top + 12, 145)
            draw_catenary(t2_x, tower_top + 12, 1280, deck_y - 24, 30)

            # Bridge towers
            for tx in (t1_x, t2_x):
                safe_rect(draw, [tx - 11, tower_top, tx + 11, deck_y + 42], fill=rgba((20, 34, 48), 255 * city_alpha), outline=rgba((78, 178, 228), 160 * city_alpha), width=2)
                safe_rect(draw, [tx - 16, tower_top + 18, tx + 16, tower_top + 28], fill=rgba((32, 54, 72), 255 * city_alpha))
                safe_rect(draw, [tx - 15, tower_top + 78, tx + 15, tower_top + 88], fill=rgba((32, 54, 72), 255 * city_alpha))

            # Road deck + streaming car headlights & taillights
            safe_rect(draw, [520, deck_y - 4, WIDTH, deck_y + 14], fill=rgba((14, 24, 34), 255 * city_alpha), outline=rgba((56, 189, 248), 140 * city_alpha), width=1)
            for c_i in range(9):
                hx = 560 + ((c_i * 92 + lt * 125) % 720)
                safe_ellipse(draw, [hx - 6, deck_y - 3, hx + 6, deck_y + 3], fill=rgba((255, 224, 130), 245 * city_alpha))
                safe_ellipse(gdraw, [(hx - 5) / 4, (deck_y - 3) / 4, (hx + 5) / 4, (deck_y + 3) / 4], fill=(255, 210, 100))
                tx_car = 1280 - ((c_i * 104 + lt * 110 + 40) % 720)
                safe_ellipse(draw, [tx_car - 5, deck_y + 2, tx_car + 5, deck_y + 7], fill=rgba((255, 55, 72), 235 * city_alpha))
                safe_ellipse(gdraw, [(tx_car - 4) / 4, (deck_y + 2) / 4, (tx_car + 4) / 4, (deck_y + 7) / 4], fill=(245, 45, 65))

            # Subtle drifting harbor mist
            for m_i in range(3):
                mx = 600 + math.sin(lt * 0.6 + m_i * 2.1) * 80 + m_i * 190
                my = 495 + m_i * 28
                safe_ellipse(draw, [mx - 170, my - 26, mx + 170, my + 26], fill=rgba((86, 148, 178), 28 * city_alpha))

            # Slanting rain streaks
            for k in range(len(self.rain_x)):
                rx = (self.rain_x[k] - lt * self.rain_v[k] * 0.24) % (WIDTH + 160) - 40
                ry = (self.rain_y[k] + lt * self.rain_v[k]) % HEIGHT
                rl = self.rain_len[k]
                draw.line([(rx, ry), (rx - rl * 0.24, ry + rl)], fill=rgba((155, 220, 250), 92 * city_alpha), width=1)

            # Iconic GTA III Circular Minimap Radar (bottom-right)
            rcx, rcy, rr = 1152, 566, 56
            safe_ellipse(draw, [rcx - rr - 4, rcy - rr - 4, rcx + rr + 4, rcy + rr + 4], fill=rgba((8, 14, 22), 235 * city_alpha), outline=rgba((56, 189, 248), 220 * city_alpha), width=3)
            safe_ellipse(draw, [rcx - rr, rcy - rr, rcx + rr, rcy + rr], fill=rgba((18, 42, 62), 220 * city_alpha))
            # Radar mini streets
            for off in (-24, 0, 24):
                draw.line([(rcx - 42, rcy + off), (rcx + 42, rcy + off)], fill=rgba((56, 189, 248), 75 * city_alpha), width=2)
                draw.line([(rcx + off, rcy - 42), (rcx + off, rcy + 42)], fill=rgba((56, 189, 248), 75 * city_alpha), width=2)
            # Rotating player cone & yellow waypoint blip
            pa = lt * 0.9 - 1.2
            draw.polygon([
                (rcx + math.cos(pa) * 11, rcy + math.sin(pa) * 11),
                (rcx + math.cos(pa + 2.4) * 9, rcy + math.sin(pa + 2.4) * 9),
                (rcx + math.cos(pa - 2.4) * 9, rcy + math.sin(pa - 2.4) * 9),
            ], fill=rgba((255, 255, 255), 245 * city_alpha))
            bx_w = rcx + 26
            by_w = rcy - 22
            pulse_r = 5.0 + 3.5 * abs(math.sin(lt * 5.0))
            safe_ellipse(draw, [bx_w - pulse_r, by_w - pulse_r, bx_w + pulse_r, by_w + pulse_r], fill=rgba((250, 204, 21), 240 * city_alpha))
            safe_ellipse(draw, [rcx - 11, rcy - rr - 11, rcx + 11, rcy - rr + 11], fill=rgba((10, 16, 24), 255 * city_alpha), outline=rgba((56, 189, 248), 230 * city_alpha), width=2)
            draw_text_center(draw, rcx, rcy - rr, "N", self.fonts.get("display", 13), rgba((255, 255, 255), 255 * city_alpha), shadow=False)

        # True 2D-to-3D Perspective Wireframe Morph (0.0s -> 2.7s)
        if wire_alpha > 0.01:
            morph = ease_in_out_cubic(phase(lt, 0.25, 1.85))
            elev = math.radians(lerp(85.0, 19.0, morph))
            ce, se = math.cos(elev), math.sin(elev)
            cam_d = 12.5
            focal = 740.0
            scx, scy = 930.0, 355.0

            def proj(wx: float, wy: float, wz: float) -> Optional[Tuple[float, float]]:
                ry = wy - cam_d * se
                rz = wz + cam_d * ce
                cz = -ry * se + rz * ce
                if cz < 1.5:
                    return None
                cy_c = ry * ce + rz * se
                return (scx + (wx / cz) * focal, scy - (cy_c / cz) * focal)

            grid_col = rgba((56, 210, 255), 220 * wire_alpha)
            for gx in range(-4, 5):
                p0, p1 = proj(gx * 1.4, 0.0, -4.5), proj(gx * 1.4, 0.0, 6.0)
                if p0 and p1:
                    draw.line([p0, p1], fill=grid_col, width=2)
            for gz in range(-3, 6):
                p0, p1 = proj(-5.6, 0.0, gz * 1.4), proj(5.6, 0.0, gz * 1.4)
                if p0 and p1:
                    draw.line([p0, p1], fill=grid_col, width=2)

            # Extruding 3D wireframe towers rising directly out of the 2D city blocks!
            extrude = ease_out_cubic(phase(lt, 0.45, 1.85))
            boxes = [
                (-3.6, -1.8, 1.2, 1.2, 2.2), (-1.8, 0.2, 1.3, 1.3, 3.6),
                (0.4, 0.4, 1.2, 1.4, 4.1), (2.2, -1.2, 1.3, 1.2, 2.8),
                (-0.8, 2.4, 1.4, 1.2, 3.1), (1.8, 2.6, 1.2, 1.2, 2.5),
            ]
            w_col = rgba((125, 232, 255), 240 * wire_alpha)
            for bx, bz, bw, bd, bh in boxes:
                h = bh * extrude
                b_pts = [proj(bx, 0, bz), proj(bx + bw, 0, bz), proj(bx + bw, 0, bz + bd), proj(bx, 0, bz + bd)]
                t_pts = [proj(bx, h, bz), proj(bx + bw, h, bz), proj(bx + bw, h, bz + bd), proj(bx, h, bz + bd)]
                if all(b_pts) and all(t_pts):
                    for k in range(4):
                        nk = (k + 1) % 4
                        draw.line([b_pts[k], b_pts[nk]], fill=w_col, width=2)
                        draw.line([t_pts[k], t_pts[nk]], fill=w_col, width=2)
                        draw.line([b_pts[k], t_pts[k]], fill=w_col, width=2)

            # Badge announcing the 2D -> 3D technological leap
            draw_text_center(draw, 930, 108, "2D  ➔  3D  OPEN WORLD", self.fonts.get("display", 28), rgba((125, 232, 255), 255 * wire_alpha))

        img = add_neon_bloom(img, glow, intensity=0.85)
        draw = ImageDraw.Draw(img, "RGBA")

        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(56, 189, 248),
            chapter_tag="CHAPTER 02 · THE 3D REVOLUTION",
            year_text="2001",
            title="《GTA III》",
            subtitle="2D 跃迁全 3D · 开放世界范式确立",
            bullets=[
                "从俯视像素跃入全 3D 阴郁雨夜自由城",
                "沉默主角克劳德，演绎黑帮复仇之路",
                "主线支线、车载电台、通缉星级正式定型",
                "PS2 现象级神作，引爆现代沙盒游戏浪潮",
            ],
            footer_tag="行业地位：现代 3D 开放世界奠基之作",
        )
        draw_wanted_stars_hud(draw, 2.0, (56, 189, 248))
        return img

    # -------------------------------------------------------------------------
    # SCENE 3: 2002 · VICE CITY — 1986 NEON SYNTHWAVE ICON (22.0s - 30.0s)
    # -------------------------------------------------------------------------
    def render_vice_city(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_vc.copy(), mode="RGB")
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        vp_x, vp_y = 935.0, 384.0

        # Giant striped retro 80s sunset sun
        sun_r = 114.0
        sun_cx, sun_cy = vp_x, vp_y - 78.0
        # Build sun gradient disc on a small patch for crisp horizontal scan cutouts
        sun_box = [sun_cx - sun_r, sun_cy - sun_r, sun_cx + sun_r, sun_cy + sun_r]
        safe_ellipse(draw, sun_box, fill=(255, 198, 72, 255))
        safe_ellipse(draw, [sun_cx - sun_r * 0.94, sun_cy - sun_r * 0.25, sun_cx + sun_r * 0.94, sun_cy + sun_r], fill=(255, 102, 114, 185))
        safe_ellipse(gdraw, [(sun_cx - sun_r) / 4, (sun_cy - sun_r) / 4, (sun_cx + sun_r) / 4, (sun_cy + sun_r) / 4], fill=(255, 95, 130))
        # Retro sun scanline cutouts using exact sky row color
        for i, cut_y in enumerate(range(int(sun_cy + 12), int(sun_cy + sun_r), 14)):
            h_cut = 3 + i
            sky_rgb = tuple(int(v) for v in self.bg_vc[min(HEIGHT - 1, cut_y), int(sun_cx)])
            safe_rect(draw, [sun_cx - sun_r - 2, cut_y, sun_cx + sun_r + 2, cut_y + h_cut], fill=(*sky_rgb, 255))

        # Distant Art Deco hotel skyline along horizon
        art_deco = [
            (610, 48, 72), (668, 38, 56), (722, 54, 88), (1120, 58, 96), (1188, 62, 128),
        ]
        for bx, bw, bh in art_deco:
            safe_rect(draw, [bx, vp_y - bh, bx + bw, vp_y], fill=(28, 12, 54, 255), outline=(255, 88, 178, 120), width=1)
            for ry in range(int(vp_y - bh + 12), int(vp_y - 8), 16):
                draw.line([(bx + 8, ry), (bx + bw - 8, ry)], fill=(72, 232, 255, 175), width=2)
        # Iconic vertical neon sign "VICE" on right hotel
        safe_rounded_rect(draw, [1202, 248, 1236, 366], radius=6, fill=(18, 8, 38, 240), outline=(72, 238, 255, 240), width=2)
        safe_rounded_rect(gdraw, [1202 / 4, 248 / 4, 1236 / 4, 366 / 4], radius=2, outline=(72, 238, 255), width=2)
        f_neon = self.fonts.get("display", 20)
        for ci, ch in enumerate("VICE"):
            draw_text_center(draw, 1219, 268 + ci * 26, ch, f_neon, (255, 92, 182, 255), shadow=False)

        # Perspective Synthwave Neon Laser Grid Highway
        safe_rect(draw, [0, vp_y, WIDTH, HEIGHT], fill=(18, 8, 38, 255))
        draw.line([(0, vp_y), (WIDTH, vp_y)], fill=(255, 90, 185, 240), width=2)
        draw.line([(0, vp_y / 4), (WIDTH / 4, vp_y / 4)], fill=(255, 65, 165), width=1)
        # Radiating perspective longitudinal lines
        for lane in range(-8, 9):
            bx = vp_x + lane * 108.0
            col = (72, 238, 255, 210) if abs(lane) == 2 else (235, 58, 168, 130)
            draw.line([(vp_x + lane * 14.0, vp_y), (bx, HEIGHT)], fill=col, width=3 if abs(lane) == 2 else 1)
            if abs(lane) == 2:
                gdraw.line([( (vp_x + lane * 14.0) / 4, vp_y / 4), (bx / 4, HEIGHT / 4)], fill=(65, 225, 255), width=2)
        # Scrolling horizontal perspective depth lines (true 1/z projection!)
        speed = (lt * 2.2) % 1.0
        for k in range(1, 16):
            z = k - speed
            if z <= 0.15:
                continue
            py = vp_y + (HEIGHT - vp_y) / (z * 0.62 + 0.35)
            if vp_y < py < HEIGHT:
                fade = clamp((py - vp_y) / (HEIGHT - vp_y))
                draw.line([(520, py), (WIDTH, py)], fill=rgba((255, 68, 175), 185 * fade), width=2 if fade > 0.45 else 1)

        # Flanking tropical palm trees swaying in Ocean Drive breeze
        draw_palm_tree(draw, 636, 622, 310, 44, lt, 0.3, color=(16, 6, 32, 255), scale=1.08)
        draw_palm_tree(draw, 1236, 626, 335, -52, lt, 1.9, color=(16, 6, 32, 255), scale=1.12)

        # Hero 1986 Wedge Supercar cruising down the neon boulevard
        car_bob = math.sin(lt * 8.5) * 2.4
        car_x = vp_x + math.sin(lt * 1.1) * 18.0
        draw_retro_supercar_rear(draw, gdraw, car_x, 535.0, scale=1.12, bob=car_bob)

        # Vice City Pastel Hot-Pink HUD (top-right)
        draw_text_left(draw, 1025, 68, "$00198600", self.fonts.get("display", 32), (255, 92, 184, 255))
        draw_text_left(draw, 1025, 106, "OCEAN BEACH · 1986", self.fonts.get("display", 15), (96, 238, 255, 240))

        img = add_neon_bloom(img, glow, intensity=0.95)
        draw = ImageDraw.Draw(img, "RGBA")

        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(255, 77, 166),
            chapter_tag="CHAPTER 03 · 1986 NEON ICON",
            year_text="2002",
            title="《GTA：罪恶都市》",
            subtitle="1986 迈阿密霓虹 · 复古美学巅峰",
            bullets=[
                "不到一年极限开发，成就最具风格经典",
                "主角汤米首次全程配音，黑帮电影质感",
                "棕榈落日、霓虹街区与 80 年代金曲电台",
                "加入摩托车、直升机与城市资产帝国玩法",
            ],
            footer_tag="文化图腾：Synthwave 与复古流行教科书",
        )
        draw_wanted_stars_hud(draw, 3.0, (255, 77, 166))
        return img

    # -------------------------------------------------------------------------
    # SCENE 4: 2004 · SAN ANDREAS — TRI-CITY SCALE & RPG KING (30.0s - 38.0s)
    # -------------------------------------------------------------------------
    def render_san_andreas(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_sa.copy(), mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        # Distant warm golden Mount Chiliad & Los Santos boulevard silhouette
        draw.polygon(
            [(500, 560), (680, 415), (840, 485), (985, 388), (1140, 475), (1280, 435), (1280, 720), (500, 720)],
            fill=(44, 26, 18, 215),
        )
        draw_palm_tree(draw, 608, 650, 265, 26, lt, 0.7, color=(26, 14, 12, 230), scale=0.88)
        draw_palm_tree(draw, 1244, 655, 280, -34, lt, 2.2, color=(26, 14, 12, 230), scale=0.92)

        # --- Interactive San Andreas Tri-City State Map Card (top-right) ---
        mx0, my0, mx1, my1 = 626, 70, 1230, 434
        safe_rounded_rect(draw, [mx0, my0, mx1, my1], radius=16, fill=(14, 22, 24, 218), outline=(74, 222, 128, 170), width=2)
        draw_text_left(draw, mx0 + 22, my0 + 14, "STATE OF SAN ANDREAS · 三城史诗版图", self.fonts.get("bold", 18), (146, 244, 178, 250))

        # Subtle map coordinate grid
        for gx in range(mx0 + 40, mx1 - 20, 60):
            draw.line([(gx, my0 + 48), (gx, my1 - 14)], fill=(74, 222, 128, 24), width=1)
        for gy in range(my0 + 68, my1 - 14, 52):
            draw.line([(mx0 + 18, gy), (mx1 - 18, gy)], fill=(74, 222, 128, 24), width=1)

        # Stylized San Andreas state landmass silhouette
        land_pts = [
            (712, 152), (835, 134), (995, 126), (1142, 140), (1176, 198),
            (1148, 272), (1178, 344), (1126, 404), (972, 408), (856, 376),
            (748, 396), (674, 344), (668, 254), (694, 200),
        ]
        draw.polygon(land_pts, fill=(44, 64, 48, 230), outline=(120, 212, 145, 190))
        # Desert region tint (northeast Las Venturas)
        draw.polygon([(955, 130), (1140, 142), (1170, 200), (1135, 256), (985, 242)], fill=(154, 114, 64, 140))

        # Animated golden interstate highway loop connecting the 3 cities
        p_ls = (1062, 362)  # Los Santos (SE)
        p_sf = (728, 254)   # San Fierro (W)
        p_lv = (1084, 184)  # Las Venturas (NE)
        p_mc = (812, 348)   # Mt. Chiliad (SW)
        route_pts = [p_ls, (940, 346), p_mc, p_sf, (845, 178), p_lv, (1126, 276), p_ls]
        route_prog = ease_out_cubic(phase(lt, 0.5, 2.5))
        n_segs = len(route_pts) - 1
        drawn_segs = route_prog * n_segs
        for i in range(n_segs):
            seg_f = clamp(drawn_segs - i, 0.0, 1.0)
            if seg_f <= 0.0:
                break
            x_a, y_a = route_pts[i]
            x_b, y_b = route_pts[i + 1]
            draw.line([(x_a, y_a), (lerp(x_a, x_b, seg_f), lerp(y_a, y_b, seg_f))], fill=(248, 202, 74, 225), width=3)

        # Animated jet/blip cruising along the tri-city loop
        if route_prog > 0.85:
            loop_u = ((lt - 1.5) * 0.22) % 1.0
            f_idx = loop_u * n_segs
            si = int(f_idx) % n_segs
            sf = f_idx - int(f_idx)
            ax = lerp(route_pts[si][0], route_pts[si + 1][0], sf)
            ay = lerp(route_pts[si][1], route_pts[si + 1][1], sf)
            safe_ellipse(draw, [ax - 7, ay - 7, ax + 7, ay + 7], fill=(255, 255, 255, 255), outline=(74, 222, 128, 255), width=2)

        # City Pins & Labels
        cities = [
            (p_ls, "洛圣都 Los Santos", (74, 222, 128), 0.7, (0, 22)),
            (p_sf, "圣菲耶罗 San Fierro", (56, 189, 248), 1.3, (78, -24)),
            (p_lv, "拉斯文图拉斯 Las Venturas", (250, 198, 58), 1.9, (-86, -24)),
            (p_mc, "奇力耶德山", (215, 222, 232), 2.3, (0, 22)),
        ]
        f_city = self.fonts.get("bold", 15)
        for (cx, cy), cname, ccol, t_in, (lox, loy) in cities:
            pc = ease_out_back(phase(lt, t_in, t_in + 0.55))
            if pc <= 0.02:
                continue
            r_pulse = 10.0 + 4.0 * abs(math.sin(lt * 3.8 + t_in))
            safe_ellipse(draw, [cx - r_pulse, cy - r_pulse, cx + r_pulse, cy + r_pulse], outline=rgba(ccol, 165 * pc), width=2)
            safe_ellipse(draw, [cx - 6.5, cy - 6.5, cx + 6.5, cy + 6.5], fill=rgba(ccol, 255 * pc), outline=(255, 255, 255, 240), width=2)
            draw_text_center(draw, cx + lox, cy + loy, cname, f_city, rgba((255, 255, 255), 250 * pc))

        # --- Classic GTA SA RPG Stat Bars Panel (bottom-right) ---
        sx0, sy0, sx1, sy1 = 626, 452, 1230, 626
        safe_rounded_rect(draw, [sx0, sy0, sx1, sy1], radius=16, fill=(14, 22, 18, 220), outline=(74, 222, 128, 170), width=2)
        draw_text_left(draw, sx0 + 22, sy0 + 14, "GROVE STREET · RPG 自由养成系统", self.fonts.get("bold", 17), (74, 222, 128, 255))

        stats = [
            ("肌肉 MUSCLE", 0.88, (74, 222, 128)),
            ("声望 RESPECT", 0.96, (250, 204, 21)),
            ("驾驶 DRIVING", 0.92, (56, 189, 248)),
            ("地图规模 SCALE", 1.00, (251, 146, 60)),
        ]
        f_st = self.fonts.get("bold", 15)
        for idx, (slabel, target, scol) in enumerate(stats):
            col_i = idx % 2
            row_i = idx // 2
            bx = sx0 + 24 + col_i * 292
            by = sy0 + 54 + row_i * 58
            draw_text_left(draw, bx, by, slabel, f_st, (235, 242, 248, 245))
            prog = ease_out_expo(phase(lt, 1.0 + idx * 0.35, 2.4 + idx * 0.35)) * target
            # Bar background & segmented blocks
            safe_rounded_rect(draw, [bx, by + 24, bx + 266, by + 40], radius=5, fill=(32, 42, 38, 230))
            fill_w = 266 * prog
            if fill_w > 4:
                safe_rounded_rect(draw, [bx, by + 24, bx + fill_w, by + 40], radius=5, fill=rgba(scol, 245))
            # Subtle bounce highlight
            pct = int(round(prog * 100))
            draw_text_left(draw, bx + 224, by, f"{pct}%", self.fonts.get("display", 15), rgba(scol, 245), shadow=False)

        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(74, 222, 128),
            chapter_tag="CHAPTER 04 · THE 3D MAGNUM OPUS",
            year_text="2004",
            title="《GTA：圣安地列斯》",
            subtitle="格罗夫街传奇 · 3D 时代体量之王",
            bullets=[
                "CJ 重返洛圣都，跨越三城与广袤乡村沙漠",
                "首创健身发胖、理发纹身等 RPG 养成",
                "帮派地盘争夺、游泳潜水、驾驶战斗机",
                "登顶 PS2 销量冠军，几代玩家的青春符号",
            ],
            footer_tag="核心版图：洛圣都 · 圣菲耶罗 · 拉斯文图拉斯",
        )
        draw_wanted_stars_hud(draw, 4.0, (74, 222, 128))
        return img

    # -------------------------------------------------------------------------
    # SCENE 5: 2008 · GTA IV — HD ERA, RAGE PHYSICS & NOIR REALISM (38.0s - 46.0s)
    # -------------------------------------------------------------------------
    def render_gta4(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_gta4.copy(), mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        horizon_y = 548
        # Overcast harbor water
        safe_rect(draw, [0, horizon_y, WIDTH, HEIGHT], fill=(16, 21, 28, 255))

        # Manhattan-inspired HD Liberty City Skyline (muted steel & warm amber windows)
        draw_skyline_layer(
            draw, self.skyline_gta4, horizon_y,
            body_color=(20, 26, 34, 255),
            win_colors=[(216, 186, 128, 175), (156, 178, 198, 140)],
            seed=2008, t=lt,
            beacon_color=(215, 76, 68, 210),
        )

        # Distant Statue of Happiness silhouette in the misty bay
        stx, sty = 678, 548
        safe_rect(draw, [stx - 16, sty - 28, stx + 16, sty], fill=(24, 30, 38, 240))
        draw.polygon([(stx - 8, sty - 28), (stx + 8, sty - 28), (stx + 4, sty - 72), (stx - 5, sty - 72)], fill=(24, 30, 38, 240))
        draw.line([(stx + 2, sty - 66), (stx + 12, sty - 90)], fill=(24, 30, 38, 240), width=3)
        safe_ellipse(draw, [stx + 9, sty - 96, stx + 16, sty - 89], fill=(238, 196, 112, 210))

        # Grand Broker Bridge (Gothic twin stone towers + spider-web diagonal cable array)
        deck_y = 572
        bt_x = 1020
        bt_top = 368
        # Diagonal web cables sweeping from tower
        for k in range(1, 13):
            draw.line([(bt_x - 16, bt_top + 20), (bt_x - k * 34, deck_y)], fill=(195, 170, 124, 95), width=1)
            draw.line([(bt_x + 16, bt_top + 20), (bt_x + k * 28, deck_y)], fill=(195, 170, 124, 95), width=1)
        # Gothic tower with twin pointed arches
        safe_rect(draw, [bt_x - 28, bt_top, bt_x + 28, deck_y + 44], fill=(28, 32, 38, 255), outline=(188, 162, 114, 145), width=2)
        safe_rounded_rect(draw, [bt_x - 18, bt_top + 38, bt_x - 3, bt_top + 115], radius=8, fill=(58, 66, 74, 220))
        safe_rounded_rect(draw, [bt_x + 3, bt_top + 38, bt_x + 18, bt_top + 115], radius=8, fill=(58, 66, 74, 220))
        safe_rect(draw, [540, deck_y - 4, WIDTH, deck_y + 12], fill=(18, 22, 28, 255), outline=(209, 174, 108, 110), width=1)

        # Drifting atmospheric harbor mist
        for i in range(3):
            mx = 650 + i * 210 + math.sin(lt * 0.55 + i * 1.9) * 55
            safe_ellipse(draw, [mx - 190, 520 + i * 20, mx + 190, 566 + i * 20], fill=(125, 136, 146, 30))

        # --- Top-Right Tech & Acclaim Showcase (x=626..1230, y=72..342) ---
        # Left Card: RAGE Engine + Euphoria Procedural Physics Skeleton
        rx0, ry0, rx1, ry1 = 626, 72, 926, 336
        safe_rounded_rect(draw, [rx0, ry0, rx1, ry1], radius=16, fill=(14, 19, 26, 222), outline=(209, 174, 108, 165), width=2)
        draw_text_left(draw, rx0 + 18, ry0 + 14, "RAGE + EUPHORIA 物理引擎", self.fonts.get("bold", 16), (209, 174, 108, 250))

        # Blueprint wireframe grid inside physics monitor
        for gx in range(rx0 + 24, rx1 - 14, 34):
            draw.line([(gx, ry0 + 48), (gx, ry1 - 18)], fill=(120, 170, 200, 32), width=1)
        for gy in range(ry0 + 54, ry1 - 18, 32):
            draw.line([(rx0 + 18, gy), (rx1 - 18, gy)], fill=(120, 170, 200, 32), width=1)

        # Articulated procedural physics ragdoll skeleton reacting dynamically!
        scx, scy = (rx0 + rx1) * 0.5, ry0 + 178
        w1 = math.sin(lt * 3.1)
        w2 = math.cos(lt * 3.1)
        hip = (scx + w1 * 12, scy + 18)
        chest = (hip[0] + w2 * 10, hip[1] - 48)
        head = (chest[0] + w1 * 6, chest[1] - 28)
        l_sh = (chest[0] - 24, chest[1] + 6)
        r_sh = (chest[0] + 24, chest[1] + 6)
        l_el = (l_sh[0] - 20 + w2 * 10, l_sh[1] + 26 + w1 * 8)
        r_el = (r_sh[0] + 20 - w2 * 10, r_sh[1] + 24 - w1 * 8)
        l_ha = (l_el[0] - 10 + w1 * 14, l_el[1] + 22)
        r_ha = (r_el[0] + 12 - w1 * 14, r_el[1] + 22)
        l_kn = (hip[0] - 18 + w1 * 16, hip[1] + 44)
        r_kn = (hip[0] + 18 - w1 * 16, hip[1] + 44)
        l_ft = (l_kn[0] - 10 + w2 * 14, l_kn[1] + 42)
        r_ft = (r_kn[0] + 10 - w2 * 14, r_kn[1] + 42)

        bones = [
            (head, chest), (chest, hip), (chest, l_sh), (chest, r_sh),
            (l_sh, l_el), (l_el, l_ha), (r_sh, r_el), (r_el, r_ha),
            (hip, l_kn), (l_kn, l_ft), (hip, r_kn), (r_kn, r_ft),
        ]
        for p_a, p_b in bones:
            draw.line([p_a, p_b], fill=(116, 208, 245, 225), width=4)
        safe_ellipse(draw, [head[0] - 11, head[1] - 11, head[0] + 11, head[1] + 11], fill=(24, 42, 56, 255), outline=(209, 174, 108, 250), width=2)
        for jpt in (chest, hip, l_sh, r_sh, l_el, r_el, l_kn, r_kn):
            safe_ellipse(draw, [jpt[0] - 4.5, jpt[1] - 4.5, jpt[0] + 4.5, jpt[1] + 4.5], fill=(209, 174, 108, 255))

        # Force vector telemetry line
        draw.line([(chest[0] + 34, chest[1] - 10), (chest[0] + 74 + w1 * 12, chest[1] - 24)], fill=(250, 204, 21, 210), width=2)
        draw_text_left(draw, rx0 + 18, ry1 - 30, "DYNAMIC RAGDOLL & HD SHADERS", self.fonts.get("display", 12), (162, 198, 222, 225), shadow=False)

        # Right Card: Metacritic 98 Prestige Crest
        mx0, my0, mx1, my1 = 944, 72, 1230, 336
        safe_rounded_rect(draw, [mx0, my0, mx1, my1], radius=16, fill=(14, 19, 26, 222), outline=(209, 174, 108, 165), width=2)
        mcx, mcy = (mx0 + mx1) * 0.5, my0 + 132
        ring_p = ease_out_expo(phase(lt, 0.7, 2.3))
        draw_ring_wedge(draw, mcx, mcy, 62, 76, 0, 360, fill=(42, 50, 60, 220))
        if ring_p > 0.01:
            draw_ring_wedge(draw, mcx, mcy, 62, 76, -90, -90 + 353 * ring_p, fill=(209, 174, 108, 248), steps=36)
        score_now = int(round(98 * ring_p))
        draw_text_center(draw, mcx, mcy - 8, f"{score_now}", self.fonts.get("display", 62), (255, 245, 220, 255))
        draw_text_center(draw, mcx, mcy + 34, "METACRITIC", self.fonts.get("display", 13), (209, 174, 108, 240), shadow=False)
        draw_text_center(draw, mcx, my1 - 32, "系列最高口碑里程碑", self.fonts.get("bold", 16), (235, 240, 248, 245))

        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(209, 174, 108),
            chapter_tag="CHAPTER 05 · THE HD ERA",
            year_text="2008",
            title="《GTA IV》",
            subtitle="HD 高清引擎 · 冷峻现实主义史诗",
            bullets=[
                "自研 RAGE 引擎 + Euphoria 拟真物理登场",
                "东欧移民尼科追寻“美国梦”的沉重悲剧",
                "告别浮夸卡通，迈入电影级深沉写实叙事",
                "媒体均分 98 神话，双资料片交织多线剧情",
            ],
            footer_tag="技术跃迁：次时代物理交互与电影叙事标杆",
        )
        draw_wanted_stars_hud(draw, 4.0, (209, 174, 108))
        return img

    # -------------------------------------------------------------------------
    # SCENE 6: 2013 · GTA V & ONLINE — 3 PROTAGONISTS & 200M TITAN (46.0s - 54.0s)
    # -------------------------------------------------------------------------
    def render_gta5(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_gta5.copy(), mode="RGB")
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        # Sunlit Southern California Vinewood Hills & VINEWOOD Hillside Sign
        draw.polygon(
            [(480, 520), (665, 392), (860, 418), (1055, 378), (1280, 422), (1280, 720), (480, 720)],
            fill=(56, 92, 82, 235),
        )
        draw_text_center(draw, 1068, 405, "VINEWOOD", self.fonts.get("display", 18), (252, 254, 255, 225), shadow_offset=(1, 2))

        # Downtown Los Santos glass towers (including iconic Maze Bank circular crown tower)
        draw_skyline_layer(
            draw, self.skyline_gta5, 576,
            body_color=(24, 52, 74, 240),
            win_colors=[(190, 238, 255, 195), (255, 238, 175, 185)],
            seed=2013, t=lt,
        )
        # Maze Bank Tower silhouette hero peak
        mb_x = 1138
        safe_rect(draw, [mb_x - 22, 342, mb_x + 22, 576], fill=(32, 68, 96, 250), outline=(170, 235, 255, 175), width=2)
        safe_ellipse(draw, [mb_x - 20, 330, mb_x + 20, 354], fill=(220, 245, 255, 220))

        # Sunlit coastal palms
        draw_palm_tree(draw, 616, 655, 235, 22, lt, 0.4, color=(20, 40, 44, 235), scale=0.82)
        draw_palm_tree(draw, 1236, 658, 250, -28, lt, 1.8, color=(20, 40, 44, 235), scale=0.88)

        # Animated Los Santos patrol helicopter gliding across upper-right sky
        hx = 670 + ((lt * 72.0) % 580)
        hy = 98 + math.sin(lt * 2.2) * 8.0
        rotor_w = 24 + 22 * math.sin(lt * 42.0)
        draw.line([(hx - rotor_w, hy - 11), (hx + rotor_w, hy - 11)], fill=(20, 34, 48, 230), width=2)
        draw.line([(hx, hy - 11), (hx, hy - 4)], fill=(20, 34, 48, 255), width=2)
        safe_ellipse(draw, [hx - 16, hy - 5, hx + 16, hy + 8], fill=(24, 40, 56, 250))
        draw.line([(hx - 14, hy + 1), (hx - 36, hy - 3)], fill=(24, 40, 56, 250), width=3)
        safe_ellipse(draw, [hx - 39, hy - 7, hx - 33, hy + 1], outline=(24, 40, 56, 240), width=2)

        # --- HERO 1: Iconic GTA V 3-Protagonist + Online Character Switch Wheel ---
        wcx, wcy = 928.0, 266.0
        r_in, r_out = 54.0, 134.0
        wheel_enter = ease_out_back(phase(lt, 0.35, 1.15))
        active_seg = int(lt // 1.9) % 4

        wedges = [
            (184, 266, (46, 155, 240), "麦克 M", "退休大盗"),
            (274, 356, (56, 201, 107), "富兰克林 F", "街头新星"),
            (  4,  86, (242, 140, 40), "崔佛 T", "狂暴疯子"),
            ( 94, 176, (155,  93, 229), "ONLINE", "无限沙盒"),
        ]
        # Dark glass backdrop behind wheel
        safe_ellipse(draw, [wcx - 154 * wheel_enter, wcy - 154 * wheel_enter, wcx + 154 * wheel_enter, wcy + 154 * wheel_enter], fill=(10, 16, 24, 205), outline=(255, 255, 255, 45), width=2)

        f_w1 = self.fonts.get("bold", 17)
        f_w2 = self.fonts.get("reg", 13)
        for i, (d0, d1, wcol, name, role) in enumerate(wedges):
            is_act = (i == active_seg)
            pop = 10.0 if is_act else 0.0
            ri = r_in * wheel_enter
            ro = (r_out + pop) * wheel_enter
            fill_a = 240 if is_act else 115
            draw_ring_wedge(
                draw, wcx, wcy, ri, ro, d0, d1,
                fill=rgba(wcol, fill_a),
                outline=rgba((255, 255, 255), 245 if is_act else 95),
            )
            mid_a = math.radians((d0 + d1) * 0.5)
            rm = (ri + ro) * 0.5
            lx = wcx + math.cos(mid_a) * rm
            ly = wcy + math.sin(mid_a) * rm
            if wheel_enter > 0.5:
                draw_text_center(draw, lx, ly - 8, name, f_w1, (255, 255, 255, 255 if is_act else 205))
                draw_text_center(draw, lx, ly + 12, role, f_w2, (235, 242, 250, 235 if is_act else 165), shadow=False)
            if is_act:
                safe_ellipse(gdraw, [(lx - 18) / 4, (ly - 18) / 4, (lx + 18) / 4, (ly + 18) / 4], fill=wcol)

        # Wheel Center Hub
        safe_ellipse(draw, [wcx - 46 * wheel_enter, wcy - 46 * wheel_enter, wcx + 46 * wheel_enter, wcy + 46 * wheel_enter], fill=(12, 18, 28, 248), outline=rgba(wedges[active_seg][2], 245), width=3)
        if wheel_enter > 0.5:
            draw_text_center(draw, wcx, wcy - 9, "无缝切换", self.fonts.get("bold", 15), (255, 255, 255, 255), shadow=False)
            draw_text_center(draw, wcx, wcy + 12, "3+1 ROLES", self.fonts.get("display", 12), rgba(wedges[active_seg][2], 255), shadow=False)

        # --- HERO 2: Animated 200,000,000+ Sales Counter & 3-Gen Console Banner ---
        bx0, by0, bx1, by1 = 626, 444, 1230, 624
        safe_rounded_rect(draw, [bx0, by0, bx1, by1], radius=16, fill=(10, 18, 26, 224), outline=(45, 212, 191, 195), width=2)
        cnt_p = ease_out_expo(phase(lt, 0.75, 3.2))
        sales_num = int(round(200_000_000 * cnt_p))
        draw_text_center(draw, (bx0 + bx1) * 0.5, by0 + 28, "GLOBAL COPIES SHIPPED · 商业娱乐奇迹", self.fonts.get("bold", 15), (45, 212, 191, 245))
        draw_gradient_text(
            img, (bx0 + bx1) * 0.5, by0 + 76,
            f"{sales_num:,}+",
            self.fonts.get("display", 54),
            (255, 252, 232), (45, 224, 195),
            center=True, outline_px=3, outline_rgb=(8, 14, 20),
        )
        draw = ImageDraw.Draw(img, "RGBA")
        # Console generation pills: PS3 -> PS4 -> PS5 / PC
        gens = [("PS3 / X360", "2013"), ("PS4 / XONE / PC", "2014-15"), ("PS5 / XSX", "2022+")]
        for gi, (gname, gyr) in enumerate(gens):
            gp = ease_out_cubic(phase(lt, 1.4 + gi * 0.4, 2.0 + gi * 0.4))
            gx0 = bx0 + 26 + gi * 192
            gx1 = gx0 + 168
            safe_rounded_rect(draw, [gx0, by0 + 122, gx1, by0 + 164], radius=9, fill=rgba((45, 212, 191), 36 * gp), outline=rgba((45, 212, 191), 185 * gp), width=1)
            draw_text_center(draw, (gx0 + gx1) * 0.5, by0 + 136, gname, self.fonts.get("display", 14), rgba((255, 255, 255), 250 * gp), shadow=False)
            draw_text_center(draw, (gx0 + gx1) * 0.5, by0 + 154, gyr, self.fonts.get("display", 11), rgba((152, 238, 225), 220 * gp), shadow=False)
            if gi < 2:
                draw_text_center(draw, gx1 + 12, by0 + 143, "➔", self.fonts.get("bold", 16), rgba((250, 204, 21), 225 * gp), shadow=False)

        img = add_neon_bloom(img, glow, intensity=0.65)
        draw = ImageDraw.Draw(img, "RGBA")

        draw_editorial_card(
            draw, self.fonts, lt,
            accent=(45, 212, 191),
            chapter_tag="CHAPTER 06 · THE CULTURAL TITAN",
            year_text="2013 — 2023+",
            title="《GTA V》 & Online",
            subtitle="三主角无缝切换 · 商业娱乐奇迹",
            bullets=[
                "麦克、富兰克林、崔佛三线无缝切换叙事",
                "阳光南加州洛圣都，辛辣讽刺现代社会",
                "横跨三代主机，全球销量强势突破 2 亿份",
                "《GTA Online》打造长盛十余年社交沙盒",
            ],
            footer_tag="历史纪录：娱乐史上最吸金的单项文化作品之一",
        )
        draw_wanted_stars_hud(draw, 5.0, (45, 212, 191))
        return img

    # -------------------------------------------------------------------------
    # SCENE 7: EVOLUTION DATA PANORAMA (54.0s - 60.0s)
    # -------------------------------------------------------------------------
    def render_evolution(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_evo.copy(), mode="RGB")
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        # Subtle architectural grid background
        for gx in range(80, WIDTH, 80):
            draw.line([(gx, 130), (gx, 520)], fill=(255, 255, 255, 16), width=1)
        for gy in range(160, 520, 68):
            draw.line([(76, gy), (WIDTH - 76, gy)], fill=(255, 255, 255, 20), width=1)

        # Top Header
        p_hd = ease_out_cubic(phase(lt, 0.05, 0.65))
        draw_text_center(draw, WIDTH * 0.5, 42, "EVOLUTION OVERVIEW · 1997 — NEXT ERA", self.fonts.get("display", 15), rgba((250, 204, 21), 240 * p_hd))
        draw_text_center(draw, WIDTH * 0.5, 84, "近三十年进化图谱 · 从像素街区到文化帝国", self.fonts.get("bold", 34), rgba((255, 255, 255), 255 * p_hd))
        draw_text_center(draw, WIDTH * 0.5, 120, "各世代代表作商业量级与开放世界技术跃迁（非线性比例）", self.fonts.get("reg", 16), rgba((178, 192, 214), 215 * p_hd))

        # 7-Era Animated Bar + Trend Curve Chart
        chart_base_y = 472.0
        max_bar_h = 282.0
        eras = [
            ("1997-99", "GTA 1/2",  "2D 原型", 0.16, (245, 184,  46)),
            ("2001",    "GTA III",  "1450万",  0.34, ( 56, 189, 248)),
            ("2002",    "罪恶都市", "1750万",  0.42, (255,  77, 166)),
            ("2004",    "圣安地列斯","2750万",  0.56, ( 74, 222, 128)),
            ("2008",    "GTA IV",   "2500万",  0.60, (209, 174, 108)),
            ("2013",    "GTA V",    "2亿+",    0.94, ( 45, 212, 191)),
            ("NEXT",    "GTA VI",   "新纪元",  0.88, (255, 102, 163)),
        ]
        x_left = 148.0
        x_step = 164.0
        bar_w = 82.0

        # Baseline axis
        draw.line([(80, chart_base_y), (WIDTH - 80, chart_base_y)], fill=(255, 255, 255, 95), width=2)

        peak_pts: List[Tuple[float, float]] = []
        f_val = self.fonts.get("bold", 18)
        f_lbl = self.fonts.get("bold", 16)
        f_yr = self.fonts.get("display", 14)

        for i, (yr, name, val_lbl, rel_h, col) in enumerate(eras):
            cx = x_left + i * x_step
            bp = ease_out_expo(phase(lt, 0.35 + i * 0.24, 1.35 + i * 0.24))
            bh = max_bar_h * rel_h * bp
            if i == 6:
                # Subtle living pulse on GTA VI bar
                bh *= (0.96 + 0.05 * math.sin(lt * 4.5))
            top_y = chart_base_y - bh
            peak_pts.append((cx, top_y))

            if bh > 4:
                # Gradient-tinted bar body
                safe_rounded_rect(draw, [cx - bar_w * 0.5, top_y, cx + bar_w * 0.5, chart_base_y], radius=8, fill=rgba(col, 155 if i < 6 else 115), outline=rgba(col, 245), width=2)
                # Glowing top cap
                safe_rect(draw, [cx - bar_w * 0.5 + 4, top_y, cx + bar_w * 0.5 - 4, top_y + 5], fill=(255, 255, 255, 235))
                safe_rect(gdraw, [(cx - bar_w * 0.45) / 4, (top_y - 2) / 4, (cx + bar_w * 0.45) / 4, (top_y + 10) / 4], fill=col)

            if bp > 0.35:
                draw_text_center(draw, cx, top_y - 20, val_lbl, f_val, rgba((255, 255, 255), 255 * bp))
            draw_text_center(draw, cx, chart_base_y + 20, name, f_lbl, rgba((238, 244, 252), 245))
            draw_text_center(draw, cx, chart_base_y + 42, yr, f_yr, rgba(col, 235), shadow=False)

        # Luminous Golden Trend Curve connecting the peaks
        curve_p = ease_out_cubic(phase(lt, 1.8, 3.3))
        if curve_p > 0.05 and len(peak_pts) >= 2:
            n_c = len(peak_pts) - 1
            seg_lim = curve_p * n_c
            for i in range(n_c):
                sf = clamp(seg_lim - i, 0.0, 1.0)
                if sf <= 0.0:
                    break
                p0 = peak_pts[i]
                p1 = (lerp(peak_pts[i][0], peak_pts[i + 1][0], sf), lerp(peak_pts[i][1], peak_pts[i + 1][1], sf))
                draw.line([(p0[0], p0[1] - 40), (p1[0], p1[1] - 40)], fill=(250, 204, 21, 220), width=3)
                gdraw.line([(p0[0] / 4, (p0[1] - 40) / 4), (p1[0] / 4, (p1[1] - 40) / 4)], fill=(250, 195, 30), width=2)
                safe_ellipse(draw, [p0[0] - 5, p0[1] - 45, p0[0] + 5, p0[1] - 35], fill=(255, 255, 255, 255), outline=(250, 204, 21, 255), width=2)
            if curve_p > 0.98:
                lp = peak_pts[-1]
                safe_ellipse(draw, [lp[0] - 6, lp[1] - 46, lp[0] + 6, lp[1] - 34], fill=(255, 110, 175, 255), outline=(255, 255, 255, 255), width=2)

        # Bottom 3 KPI Milestone Cards
        kpis = [
            ("~30 年", "横跨五个主机世代持续进化", (245, 184, 46)),
            ("4 亿+ 份", "系列全球累计销量里程碑", (45, 212, 191)),
            ("行业定义者", "不断重塑开放世界自由度上限", (255, 102, 163)),
        ]
        for ki, (k_big, k_desc, k_col) in enumerate(kpis):
            kp = ease_out_cubic(phase(lt, 2.2 + ki * 0.35, 2.9 + ki * 0.35))
            kx0 = 76 + ki * 384
            kx1 = kx0 + 360
            ky0 = 548 + lerp(16, 0, kp)
            ky1 = ky0 + 94
            safe_rounded_rect(draw, [kx0, ky0, kx1, ky1], radius=14, fill=rgba((16, 24, 38), 225 * kp), outline=rgba(k_col, 175 * kp), width=2)
            draw_text_center(draw, (kx0 + kx1) * 0.5, ky0 + 34, k_big, self.fonts.get("bold", 30), rgba(k_col, 255 * kp))
            draw_text_center(draw, (kx0 + kx1) * 0.5, ky0 + 70, k_desc, self.fonts.get("reg", 16), rgba((225, 232, 245), 240 * kp), shadow=False)

        img = add_neon_bloom(img, glow, intensity=0.80)
        draw = ImageDraw.Draw(img, "RGBA")
        draw_wanted_stars_hud(draw, 5.0, (250, 204, 21))
        return img

    # -------------------------------------------------------------------------
    # SCENE 8: GTA VI (LEONIDA NEXT ERA) & GRAND FINALE (60.0s - 72.0s)
    # -------------------------------------------------------------------------
    def render_gta6_finale(self, lt: float) -> Image.Image:
        img = Image.fromarray(self.bg_gta6.copy(), mode="RGB")
        glow = Image.new("RGB", (WIDTH // 4, HEIGHT // 4), (0, 0, 0))
        draw = ImageDraw.Draw(img, "RGBA")
        gdraw = ImageDraw.Draw(glow)

        horizon_y = 456

        # Twinkling twilight stars in upper violet sky
        for sx, sy, sr, sph in self.stars_6:
            tw = 0.45 + 0.55 * math.sin(lt * 2.6 + sph)
            safe_ellipse(draw, [sx - sr, sy - sr, sx + sr, sy + sr], fill=rgba((255, 236, 245), 210 * tw))

        # Soft sunset horizon glow band
        safe_ellipse(draw, [580, horizon_y - 135, 1280, horizon_y + 85], fill=(255, 118, 128, 70))
        safe_ellipse(gdraw, [580 / 4, (horizon_y - 120) / 4, 1280 / 4, (horizon_y + 45) / 4], fill=(235, 76, 130))

        # Modern Vice City / Leonida neon skyline across the tropical bay
        draw_skyline_layer(
            draw, self.skyline_gta6, horizon_y,
            body_color=(24, 12, 46, 255),
            win_colors=[
                (255, 96, 186, 230),
                (76, 238, 255, 230),
                (255, 210, 112, 220),
            ],
            seed=2026, t=lt,
            beacon_color=(255, 78, 148, 255),
            glow_draw=gdraw,
        )
        # Neon waterfront promenade line
        draw.line([(0, horizon_y), (WIDTH, horizon_y)], fill=(255, 116, 192, 235), width=2)
        gdraw.line([(0, horizon_y / 4), (WIDTH / 4, horizon_y / 4)], fill=(255, 86, 175), width=2)

        # --- Vectorized Rippling Tropical Bay Water Reflection (y = 456..636) ---
        arr = np.asarray(img, dtype=np.uint8).copy()
        w_y0, w_y1 = horizon_y, 636
        h_w = w_y1 - w_y0  # 180 px
        src_band = arr[w_y0 - h_w : w_y0, :, :]
        refl = src_band[::-1, :, :]
        rows = np.arange(h_w, dtype=np.float32)
        shifts = (
            np.sin(rows * 0.26 + lt * 4.2) * (1.8 + rows * 0.042)
            + np.sin(rows * 0.58 - lt * 2.8) * 1.4
        ).astype(np.int32)
        cols = (np.arange(WIDTH, dtype=np.int32)[None, :] + shifts[:, None]) % WIDTH
        warped = refl[np.arange(h_w)[:, None], cols].astype(np.float32)
        fade = np.linspace(0.66, 0.20, h_w, dtype=np.float32)[:, None, None]
        water_tint = np.array([18.0, 12.0, 44.0], dtype=np.float32)[None, None, :]
        arr[w_y0:w_y1, :, :] = np.clip(warped * fade + water_tint * (1.0 - fade * 0.55), 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, mode="RGB")
        draw = ImageDraw.Draw(img, "RGBA")

        # Foreground twilight beach boardwalk silhouette
        safe_rect(draw, [0, 622, WIDTH, HEIGHT], fill=(12, 8, 24, 255))
        draw.line([(0, 622), (WIDTH, 622)], fill=(255, 92, 178, 120), width=2)

        # Framing tropical palms swaying on both edges
        draw_palm_tree(draw, 54, 680, 340, 56, lt, 0.5, color=(14, 7, 28, 255), scale=1.15)
        draw_palm_tree(draw, 1228, 680, 355, -62, lt, 2.0, color=(14, 7, 28, 255), scale=1.18)

        # Hero Muscle Coupe & Stylized Lucia + Jason Silhouettes overlooking the neon bay
        draw_muscle_coupe_and_duo(draw, gdraw, 995.0, 626.0, lt)

        # Rising warm twilight bokeh particles
        bokeh_cols = [(255, 110, 185), (86, 232, 255), (255, 206, 118)]
        for bx, by0, speed, br, bci in self.bokeh_6:
            by = (by0 - lt * speed * 1.6) % (HEIGHT - 60) + 20
            bcol = bokeh_cols[bci]
            safe_ellipse(draw, [bx - br, by - br, bx + br, by + br], fill=rgba(bcol, 48))

        # Apply silky neon bloom before crisp typography
        img = add_neon_bloom(img, glow, intensity=0.90)
        draw = ImageDraw.Draw(img, "RGBA")

        # --- Phase A (lt = 0.0 -> 7.2s): GTA VI Chapter Card ---
        card_out = 1.0 - ease_in_out_cubic(phase(lt, 6.4, 7.2))
        if card_out > 0.01:
            enter = ease_out_cubic(phase(lt, 0.05, 0.65))
            a = enter * card_out
            cx0 = 48 + lerp(-30, 0, enter)
            cy0, cx1, cy1 = 70, cx0 + 546, 616
            safe_rounded_rect(draw, [cx0, cy0, cx1, cy1], radius=18, fill=rgba((14, 10, 30), 205 * a), outline=rgba((255, 110, 180), 165 * a), width=2)
            safe_rounded_rect(draw, [cx0, cy0 + 18, cx0 + 6, cy1 - 18], radius=3, fill=rgba((255, 102, 163), 245 * a))

            tx = cx0 + 32
            # Chapter pill
            safe_rounded_rect(draw, [tx, cy0 + 26, tx + 244, cy0 + 54], radius=14, fill=rgba((255, 102, 163), 48 * a), outline=rgba((255, 116, 182), 220 * a), width=1)
            draw_text_center(draw, tx + 122, cy0 + 40, "CHAPTER 07 · THE NEXT ERA", self.fonts.get("display", 14), rgba((255, 148, 200), 255 * a), shadow=False)

            # Iconic Gradient GTA VI Logo
            draw_gradient_text(
                img, tx, cy0 + 66, "GTA VI",
                self.fonts.get("display", 74),
                (255, 224, 130), (255, 68, 168),
                center=False, outline_px=4, outline_rgb=(18, 8, 36), alpha=a,
            )
            draw = ImageDraw.Draw(img, "RGBA")

            draw_text_left(draw, tx, cy0 + 156, "重返列奥尼达 · 次世代新纪元", self.fonts.get("bold", 28), rgba((255, 255, 255), 255 * a))
            draw_text_left(draw, tx, cy0 + 198, "现代罪恶都市重启 · 开放世界新高峰", self.fonts.get("reg", 18), rgba((132, 232, 255), 235 * a))

            div_w = 480 * ease_out_expo(phase(lt, 0.5, 1.2))
            if div_w > 2:
                safe_rect(draw, [tx, cy0 + 234, tx + div_w, cy0 + 236], fill=rgba((255, 102, 163), 220 * a))

            vi_bullets = [
                "2023 首支预告 24 小时播放破 9000 万",
                "重返现代罪恶都市与热带列奥尼达州",
                "露西亚与杰森双主角演绎当代狂飙故事",
                "极致光影与活态生态，抬高行业天花板",
            ]
            f_b = self.fonts.get("reg", 20)
            for i, line in enumerate(vi_bullets):
                pb = ease_out_cubic(phase(lt, 0.8 + i * 0.45, 1.3 + i * 0.45)) * card_out
                if pb <= 0.02:
                    continue
                by = cy0 + 258 + i * 56 + lerp(10, 0, pb)
                draw.polygon([(tx + 6, by + 8), (tx + 11, by + 13), (tx + 6, by + 18), (tx + 1, by + 13)], fill=rgba((96, 235, 255), 250 * pb))
                draw_text_left(draw, tx + 22, by, line, f_b, rgba((244, 246, 252), 250 * pb))

            # Footer pill
            p_ft = ease_out_cubic(phase(lt, 2.5, 3.1)) * card_out
            if p_ft > 0.02:
                safe_rounded_rect(draw, [tx, cy1 - 58, cx1 - 30, cy1 - 22], radius=10, fill=rgba((96, 235, 255), 34 * p_ft), outline=rgba((96, 235, 255), 165 * p_ft), width=1)
                draw_text_center(draw, (tx + cx1 - 30) * 0.5, cy1 - 40, "期待值拉满：全球玩家的下一个十年传奇", self.fonts.get("bold", 16), rgba((255, 255, 255), 245 * p_ft), shadow=False)

            draw_wanted_stars_hud(draw, 5.0, (255, 102, 163), alpha=card_out)

        # --- Phase B (lt = 7.2 -> 12.0s): Grand Closing Epilogue & Fade to Black ---
        ep = ease_out_cubic(phase(lt, 7.2, 8.2))
        if ep > 0.01:
            # Subtle cinematic center darkened scrim for high contrast
            safe_rounded_rect(draw, [215, 152, 1065, 424], radius=24, fill=rgba((10, 8, 22), 148 * ep), outline=rgba((255, 146, 198), 90 * ep), width=1)

            # Five glowing golden stars
            lit = clamp((lt - 7.3) / 0.22, 0.0, 5.0)
            for i in range(5):
                sx = WIDTH * 0.5 - 104 + i * 52
                sy = 204
                l_i = clamp(lit - i, 0.0, 1.0)
                if l_i > 0.01:
                    sc = 1.0 + 0.22 * math.sin(l_i * math.pi)
                    draw_star(draw, sx, sy, 16.0 * sc, rgba((250, 204, 21), 255 * ep), outline=rgba((255, 255, 255), 220 * ep))

            draw_gradient_text(
                img, WIDTH * 0.5, 276, "从 1997 到次世代",
                self.fonts.get("bold", 56),
                (255, 250, 232), (255, 146, 188),
                center=True, outline_px=4, outline_rgb=(12, 8, 24), alpha=ep,
            )
            draw = ImageDraw.Draw(img, "RGBA")

            ep2 = ease_out_cubic(phase(lt, 7.85, 8.75))
            draw_text_center(draw, WIDTH * 0.5, 344, "自由、叛逆与想象力，永不止步", self.fonts.get("reg", 26), rgba((246, 236, 248), 248 * ep2))
            draw_text_center(draw, WIDTH * 0.5, 392, "GRAND THEFT AUTO  ·  EVOLUTION HISTORY", self.fonts.get("display", 15), rgba((138, 232, 255), 220 * ep2), shadow=False)

        # Smooth fade to black at very end (10.75s -> 12.0s)
        fade_out = ease_in_out_cubic(phase(lt, 10.75, 12.0))
        if fade_out > 0.005:
            out_np = (np.asarray(img, dtype=np.float32) * (1.0 - fade_out)).astype(np.uint8)
            img = Image.fromarray(out_np, mode="RGB")

        return img

    # -------------------------------------------------------------------------
    # DISPATCHER, TRANSITIONS & POST-PROCESS
    # -------------------------------------------------------------------------
    def _render_scene_by_id(self, scene_id: str, lt: float) -> Image.Image:
        lt = max(0.0, lt)
        if scene_id == "intro":
            return self.render_intro(lt)
        if scene_id == "era_2d":
            return self.render_era_2d(lt)
        if scene_id == "gta3":
            return self.render_gta3(lt)
        if scene_id == "vice_city":
            return self.render_vice_city(lt)
        if scene_id == "san_andreas":
            return self.render_san_andreas(lt)
        if scene_id == "gta4":
            return self.render_gta4(lt)
        if scene_id == "gta5":
            return self.render_gta5(lt)
        if scene_id == "evolution":
            return self.render_evolution(lt)
        return self.render_gta6_finale(lt)

    def _blend_transition(
        self, img_a: Image.Image, img_b: Image.Image, p: float, kind: str, accent: Tuple[int, int, int]
    ) -> Image.Image:
        e = ease_in_out_cubic(p)
        a_np = np.asarray(img_a, dtype=np.uint8)
        b_np = np.asarray(img_b, dtype=np.uint8)

        if kind == "slash":
            # Iconic angled GTA comic-panel diagonal wipe with crisp dark slash divider
            ys = np.arange(HEIGHT, dtype=np.float32)[:, None]
            xs = np.arange(WIDTH, dtype=np.float32)[None, :]
            diag = xs + ys * 0.28
            max_d = WIDTH + HEIGHT * 0.28
            cut = lerp(-36.0, max_d + 36.0, e)
            out = np.where((diag < cut)[:, :, None], b_np, a_np)
            bar_mask = np.abs(diag - cut) < 12.0
            out[bar_mask] = (8, 10, 16)
            edge_mask = (diag - cut >= 12.0) & (diag - cut < 16.0)
            out[edge_mask] = accent
            return Image.fromarray(out, mode="RGB")

        if kind == "glitch":
            # 2D -> 3D digital glitch cut with horizontal scan slices & RGB aberration flash
            base = b_np.copy() if p >= 0.5 else a_np.copy()
            intensity = math.sin(p * math.pi)
            shift = int(28 * intensity)
            if shift > 1:
                glitched = base.copy()
                glitched[:, :, 0] = np.roll(base[:, :, 0], shift, axis=1)
                glitched[:, :, 2] = np.roll(base[:, :, 2], -shift, axis=1)
                # Horizontal displaced scan bands
                for k in range(8):
                    y0 = int((k * 89 + p * 310) % (HEIGHT - 36))
                    h = 18 + (k % 3) * 10
                    glitched[y0 : y0 + h] = np.roll(glitched[y0 : y0 + h], (1 if k % 2 == 0 else -1) * shift * 2, axis=1)
                flash = int(125 * (intensity ** 2.2))
                glitched = np.minimum(glitched.astype(np.uint16) + flash, 255).astype(np.uint8)
                return Image.fromarray(glitched, mode="RGB")
            return Image.fromarray(base, mode="RGB")

        # Smooth crossfade
        w_b = int(round(e * 256.0))
        w_a = 256 - w_b
        out = ((a_np.astype(np.uint16) * w_a + b_np.astype(np.uint16) * w_b) >> 8).astype(np.uint8)
        return Image.fromarray(out, mode="RGB")

    def render_frame(self, frame_idx: int) -> bytes:
        t = frame_idx / float(FPS)

        # Check if inside any inter-scene transition window
        frame_img: Optional[Image.Image] = None
        for i in range(1, len(SCENES)):
            cut_t = SCENES[i][1]
            if cut_t - TRANS_HALF <= t <= cut_t + TRANS_HALF:
                prev_id, prev_s, _, _, _ = SCENES[i - 1]
                next_id, next_s, _, trans_kind, next_accent = SCENES[i]
                p = (t - (cut_t - TRANS_HALF)) / (2.0 * TRANS_HALF)
                img_a = self._render_scene_by_id(prev_id, t - prev_s)
                img_b = self._render_scene_by_id(next_id, max(0.0, t - next_s))
                frame_img = self._blend_transition(img_a, img_b, p, trans_kind, next_accent)
                break

        if frame_img is None:
            cur = SCENES[-1]
            for sc in SCENES:
                if sc[1] <= t < sc[2]:
                    cur = sc
                    break
            frame_img = self._render_scene_by_id(cur[0], t - cur[1])

        # Apply subtle cinematic vignette + micro film grain (skip black fade-out tail)
        arr = np.asarray(frame_img, dtype=np.uint8)
        if t < DURATION - 1.2:
            arr = ((arr.astype(np.uint16) * self.vig_u16) >> 8).astype(np.uint8)
            grain = self.grain_bank[frame_idx % len(self.grain_bank)]
            arr = np.clip(arr.astype(np.int16) + grain, 0, 255).astype(np.uint8)
            frame_img = Image.fromarray(arr, mode="RGB")

        # Persistent bottom timeline scrubber overlaid cleanly across cuts
        if 5.9 <= t <= 67.6:
            hud_draw = ImageDraw.Draw(frame_img, "RGBA")
            draw_timeline_hud(hud_draw, self.fonts, t)

        return frame_img.tobytes()


# =============================================================================
# 9. MASTER RENDER PIPELINE (PIPE RAW RGB24 FRAMES + WAV TO FFMPEG)
# =============================================================================

def main() -> None:
    if shutil.which("ffmpeg") is None:
        print("Error: ffmpeg not found on PATH. Please install ffmpeg first.", file=sys.stderr)
        sys.exit(1)

    t_start = time.time()
    print(f"Initializing GTA Evolution documentary renderer ({WIDTH}x{HEIGHT} @ {FPS}fps, {DURATION:.1f}s)...")
    renderer = VideoRenderer()
    print(
        f"Fonts loaded -> CJK Bold: {renderer.fonts.cjk_bold} | "
        f"CJK Reg: {renderer.fonts.cjk_reg} | Display: {renderer.fonts.latin_bold}"
    )

    with tempfile.TemporaryDirectory(prefix="gta_history_") as tmpdir:
        tmp_path = Path(tmpdir)
        wav_path = tmp_path / "soundtrack.wav"
        log_path = tmp_path / "ffmpeg.log"

        print("Synthesizing era-adaptive stereo soundtrack...")
        t_aud = time.time()
        generate_soundtrack(wav_path)
        print(f"Audio ready in {time.time() - t_aud:.2f}s.")

        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-framerate", str(FPS),
            "-i", "-",
            "-i", str(wav_path),
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(OUTPUT_PATH),
        ]

        t_vid = time.time()
        with open(log_path, "wb") as err_log:
            proc = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=err_log,
            )
            assert proc.stdin is not None
            try:
                for f_idx in range(TOTAL_FRAMES):
                    raw = renderer.render_frame(f_idx)
                    proc.stdin.write(raw)
                    if (f_idx + 1) % (FPS * 4) == 0 or f_idx + 1 == TOTAL_FRAMES:
                        elapsed = max(1e-3, time.time() - t_vid)
                        fps_eff = (f_idx + 1) / elapsed
                        eta = (TOTAL_FRAMES - f_idx - 1) / max(fps_eff, 1e-3)
                        pct = (f_idx + 1) * 100.0 / TOTAL_FRAMES
                        print(
                            f"  [{f_idx + 1:4d}/{TOTAL_FRAMES}] {pct:5.1f}% | "
                            f"{fps_eff:5.1f} fps | ETA {eta:4.1f}s",
                            flush=True,
                        )
            finally:
                proc.stdin.close()
                ret = proc.wait()

        if ret != 0:
            err_msg = log_path.read_text(encoding="utf-8", errors="replace")
            print(f"FFmpeg failed with exit code {ret}:\n{err_msg}", file=sys.stderr)
            sys.exit(ret)

    size_mb = OUTPUT_PATH.stat().st_size / (1024 * 1024)
    print(f"Done! Finalized {OUTPUT_PATH} ({size_mb:.2f} MB) in {time.time() - t_start:.1f}s.")


if __name__ == "__main__":
    main()
