#!/usr/bin/env python3
"""
Procedural 15-Second Motion Design Showreel ("MOTION REEL 2026")
1920x1080 @ 30 FPS (450 frames) | 128 BPM (8 bars / 32 beats exact)
Dependencies: Python 3 stdlib, Pillow, NumPy, ffmpeg (on PATH).
Outputs: output.mp4 beside this script.
"""

from __future__ import annotations

import math
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# =============================================================================
# GLOBAL CONFIGURATION & PALETTE
# =============================================================================

WIDTH = 1920
HEIGHT = 1080
FPS = 30
DURATION = 15.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 450 frames

BPM = 128.0
BEAT = 60.0 / BPM          # 0.46875 s exact
BAR = 4.0 * BEAT           # 1.875 s exact  (8 bars = 15.000 s exact)
SAMPLE_RATE = 48000

# Studio Color System
C_OBSIDIAN = (9, 10, 15)
C_DARK_UI = (13, 16, 23)
C_SLATE = (26, 30, 42)
C_BORDER = (46, 53, 72)
C_ASH = (138, 144, 162)
C_CREAM = (244, 241, 234)
C_WHITE = (255, 255, 255)
C_VERMILION = (255, 59, 31)
C_COBALT = (43, 75, 255)
C_VOLT = (204, 255, 0)
C_LILAC = (168, 155, 255)
C_CYAN = (46, 224, 255)
C_EMERALD = (34, 224, 128)

RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR
RESAMPLE_BICUBIC = getattr(Image, "Resampling", Image).BICUBIC


# =============================================================================
# MATH, EASING, AND MOTION CURVES
# =============================================================================

def clamp01(x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return float(x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(
    c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    u = clamp01(t)
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * u)),
        int(round(c1[1] + (c2[1] - c1[1]) * u)),
        int(round(c1[2] + (c2[2] - c1[2]) * u)),
    )


def ease_out_cubic(x: float) -> float:
    u = clamp01(x)
    return 1.0 - (1.0 - u) ** 3


def ease_in_cubic(x: float) -> float:
    u = clamp01(x)
    return u ** 3


def ease_in_out_cubic(x: float) -> float:
    u = clamp01(x)
    if u < 0.5:
        return 4.0 * u * u * u
    return 1.0 - ((-2.0 * u + 2.0) ** 3) * 0.5


def ease_out_expo(x: float) -> float:
    u = clamp01(x)
    return 1.0 if u >= 1.0 else 1.0 - (2.0 ** (-10.0 * u))


def ease_in_expo(x: float) -> float:
    u = clamp01(x)
    return 0.0 if u <= 0.0 else (2.0 ** (10.0 * u - 10.0))


def ease_in_out_expo(x: float) -> float:
    u = clamp01(x)
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    if u < 0.5:
        return (2.0 ** (20.0 * u - 10.0)) * 0.5
    return (2.0 - (2.0 ** (-20.0 * u + 10.0))) * 0.5


def ease_out_back(x: float, s: float = 1.70158) -> float:
    u = clamp01(x) - 1.0
    return 1.0 + (s + 1.0) * (u ** 3) + s * (u ** 2)


def ease_out_elastic(x: float, freq: float = 2.6, decay: float = 7.0) -> float:
    u = clamp01(x)
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0
    val = 1.0 - math.exp(-decay * u) * math.cos(2.0 * math.pi * freq * u)
    end_err = math.exp(-decay) * math.cos(2.0 * math.pi * freq)
    return val + u * end_err


def cubic_bezier_xy(
    u: float, p1x: float, p1y: float, p2x: float, p2y: float
) -> Tuple[float, float]:
    """Evaluate parametric 2D cubic Bezier from (0,0) to (1,1)."""
    t = clamp01(u)
    mt = 1.0 - t
    b1 = 3.0 * mt * mt * t
    b2 = 3.0 * mt * t * t
    b3 = t * t * t
    return (b1 * p1x + b2 * p2x + b3, b1 * p1y + b2 * p2y + b3)


def eval_css_bezier(
    x_target: float, p1x: float, p1y: float, p2x: float, p2y: float
) -> Tuple[float, float]:
    """Solve y(x) and approximate dy/dx for CSS cubic-bezier(p1x, p1y, p2x, p2y)."""
    x = clamp01(x_target)
    if x <= 0.0:
        slope = p1y / max(0.02, p1x)
        return 0.0, slope
    if x >= 1.0:
        slope = (1.0 - p2y) / max(0.02, 1.0 - p2x)
        return 1.0, slope
    lo, hi = 0.0, 1.0
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        bx, _ = cubic_bezier_xy(mid, p1x, p1y, p2x, p2y)
        if bx < x:
            lo = mid
        else:
            hi = mid
    t = 0.5 * (lo + hi)
    _, y = cubic_bezier_xy(t, p1x, p1y, p2x, p2y)
    dt = 0.002
    x0, y0 = cubic_bezier_xy(max(0.0, t - dt), p1x, p1y, p2x, p2y)
    x1, y1 = cubic_bezier_xy(min(1.0, t + dt), p1x, p1y, p2x, p2y)
    vel = (y1 - y0) / max(1e-4, x1 - x0)
    return y, vel


def beat_pulse(t: float, sharpness: float = 9.0, subdiv: float = 1.0) -> float:
    """Returns 1.0 right on each beat (or subdivision) and decays exponentially."""
    period = BEAT / subdiv
    phase = (t % period) / period
    return math.exp(-sharpness * phase)


def format_timecode(t: float) -> str:
    total_frames = int(round(max(0.0, t) * FPS))
    ff = total_frames % FPS
    ss = (total_frames // FPS) % 60
    mm = total_frames // (FPS * 60)
    return f"00:{mm:02d}:{ss:02d}:{ff:02d}"


# =============================================================================
# CROSS-PLATFORM FONT MANAGER & TYPOGRAPHY PRIMITIVES
# =============================================================================

class FontBank:
    """Discovers clean display, regular, and monospace fonts across macOS/Linux/Win."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[str, int], ImageFont.ImageFont] = {}
        self.bold_spec = self._find_font(
            explicit=[
                ("/System/Library/Fonts/HelveticaNeue.ttc", 1),
                ("/System/Library/Fonts/Helvetica.ttc", 1),
                ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
                ("/Library/Fonts/Arial Bold.ttf", 0),
                ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
                ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 0),
                ("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf", 0),
                ("/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf", 0),
                ("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf", 0),
                ("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 0),
                ("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", 0),
                ("C:/Windows/Fonts/arialbd.ttf", 0),
                ("C:/Windows/Fonts/segoeuib.ttf", 0),
            ],
            keywords=("inter-bold", "montserrat-bold", "helveticaneue", "dejavusans-bold",
                      "liberationsans-bold", "notosans-bold", "freesansbold", "arialbd", "sans-bold"),
        )
        self.reg_spec = self._find_font(
            explicit=[
                ("/System/Library/Fonts/HelveticaNeue.ttc", 0),
                ("/System/Library/Fonts/Helvetica.ttc", 0),
                ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
                ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 0),
                ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", 0),
                ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf", 0),
                ("/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf", 0),
                ("/usr/share/fonts/truetype/freefont/FreeSans.ttf", 0),
                ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 0),
                ("/usr/share/fonts/TTF/DejaVuSans.ttf", 0),
                ("C:/Windows/Fonts/arial.ttf", 0),
                ("C:/Windows/Fonts/segoeui.ttf", 0),
            ],
            keywords=("inter-regular", "dejavusans.ttf", "liberationsans-regular",
                      "notosans-regular", "freesans.ttf", "arial.ttf"),
        )
        self.mono_spec = self._find_font(
            explicit=[
                ("/System/Library/Fonts/Menlo.ttc", 0),
                ("/System/Library/Fonts/SFNSMono.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 0),
                ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 0),
                ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 0),
                ("/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf", 0),
                ("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf", 0),
                ("/usr/share/fonts/truetype/ubuntu/UbuntuMono-B.ttf", 0),
                ("/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf", 0),
                ("C:/Windows/Fonts/consolab.ttf", 0),
                ("C:/Windows/Fonts/courbd.ttf", 0),
            ],
            keywords=("jetbrainsmono", "dejavusansmono", "liberationmono", "menlo", "consola", "mono"),
        )

    @staticmethod
    def _test_font(path: str, index: int) -> bool:
        if not os.path.isfile(path):
            return False
        try:
            ImageFont.truetype(path, size=32, index=index)
            return True
        except Exception:
            return False

    def _find_font(
        self,
        explicit: Sequence[Tuple[str, int]],
        keywords: Sequence[str],
    ) -> Optional[Tuple[str, int]]:
        for path, idx in explicit:
            if self._test_font(path, idx):
                return (path, idx)
        # Search standard system font folders + optional matplotlib bundled fonts
        search_roots = [
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "/Library/Fonts",
            "/System/Library/Fonts",
            os.path.expanduser("~/Library/Fonts"),
            os.path.expanduser("~/.local/share/fonts"),
        ]
        try:
            import matplotlib  # type: ignore
            search_roots.append(str(Path(matplotlib.__file__).resolve().parent / "mpl-data" / "fonts" / "ttf"))
        except Exception:
            pass
        candidates: List[str] = []
        for root in search_roots:
            if not os.path.isdir(root):
                continue
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    low = fn.lower()
                    if low.endswith((".ttf", ".otf", ".ttc")):
                        candidates.append(os.path.join(dirpath, fn))
        for kw in keywords:
            for c in candidates:
                if kw in os.path.basename(c).lower():
                    if self._test_font(c, 0):
                        return (c, 0)
        for c in candidates:
            if self._test_font(c, 0):
                return (c, 0)
        return None

    def get(self, role: str, size: int) -> ImageFont.ImageFont:
        sz = max(8, int(round(size)))
        key = (role, sz)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        spec = self.bold_spec if role == "bold" else (
            self.mono_spec if role == "mono" else self.reg_spec
        )
        if spec is None:
            spec = self.bold_spec or self.reg_spec or self.mono_spec
        font: Optional[ImageFont.ImageFont] = None
        if spec is not None:
            try:
                font = ImageFont.truetype(spec[0], size=sz, index=spec[1])
            except Exception:
                font = None
        if font is None:
            try:
                font = ImageFont.load_default(size=sz)
            except TypeError:
                font = ImageFont.load_default()
        self._cache[key] = font
        return font


def measure_tracked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    tracking: float = 0.0,
) -> Tuple[float, float, float]:
    """Returns (width, height, top_offset) for tracked single-line text."""
    if not text:
        return 0.0, 0.0, 0.0
    if abs(tracking) < 0.1:
        bbox = draw.textbbox((0, 0), text, font=font)
        return float(bbox[2] - bbox[0]), float(bbox[3] - bbox[1]), float(bbox[1])
    total_w = 0.0
    min_y = 1e9
    max_y = -1e9
    for i, ch in enumerate(text):
        adv = float(draw.textlength(ch, font=font))
        bbox = draw.textbbox((0, 0), ch, font=font)
        if bbox[3] > bbox[1]:
            min_y = min(min_y, float(bbox[1]))
            max_y = max(max_y, float(bbox[3]))
        total_w += adv + (tracking if i < len(text) - 1 else 0.0)
    if min_y > max_y:
        min_y, max_y = 0.0, 0.0
    return total_w, max_y - min_y, min_y


def draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: float,
    y: float,
    font: ImageFont.ImageFont,
    fill: Tuple[int, ...],
    tracking: float = 0.0,
    align: str = "center",
    valign: str = "middle",
    stroke_width: int = 0,
    stroke_fill: Optional[Tuple[int, ...]] = None,
) -> Tuple[float, float]:
    """Draws crisp tracked text with exact geometric alignment."""
    if not text:
        return 0.0, 0.0
    tw, th, top_off = measure_tracked_text(draw, text, font, tracking)
    if align == "center":
        sx = x - tw * 0.5
    elif align == "right":
        sx = x - tw
    else:
        sx = x
    if valign == "middle":
        sy = y - th * 0.5 - top_off
    elif valign == "bottom":
        sy = y - th - top_off
    else:
        sy = y - top_off

    kwargs = {}
    if stroke_width > 0 and stroke_fill is not None:
        kwargs["stroke_width"] = int(stroke_width)
        kwargs["stroke_fill"] = stroke_fill

    if abs(tracking) < 0.1:
        bbox = draw.textbbox((0, 0), text, font=font)
        draw.text((sx - bbox[0], sy), text, font=font, fill=fill, **kwargs)
    else:
        cx = sx
        for ch in text:
            draw.text((cx, sy), ch, font=font, fill=fill, **kwargs)
            cx += float(draw.textlength(ch, font=font)) + tracking
    return tw, th


def draw_masked_text(
    canvas: Image.Image,
    text: str,
    box: Tuple[float, float, float, float],
    dx: float,
    dy: float,
    font: ImageFont.ImageFont,
    fill: Tuple[int, ...],
    tracking: float = 0.0,
    align: str = "center",
    stroke_width: int = 0,
    stroke_fill: Optional[Tuple[int, ...]] = None,
) -> None:
    """Clips text cleanly inside box (x0, y0, x1, y1) for editorial kinetic reveals."""
    x0, y0, x1, y1 = int(round(box[0])), int(round(box[1])), int(round(box[2])), int(round(box[3]))
    bw, bh = x1 - x0, y1 - y0
    if bw <= 1 or bh <= 1:
        return
    slot = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(slot)
    ax = (bw * 0.5 if align == "center" else (0.0 if align == "left" else float(bw))) + dx
    ay = bh * 0.5 + dy
    fill_rgba = fill if len(fill) == 4 else (*fill, 255)
    sf_rgba = None
    if stroke_fill is not None:
        sf_rgba = stroke_fill if len(stroke_fill) == 4 else (*stroke_fill, 255)
    draw_tracked_text(
        sd, text, ax, ay, font, fill_rgba,
        tracking=tracking, align=align, valign="middle",
        stroke_width=stroke_width, stroke_fill=sf_rgba,
    )
    canvas.paste(slot, (x0, y0), slot)


# =============================================================================
# SAFE GEOMETRIC DRAWING HELPERS
# =============================================================================

def safe_rect(
    draw: ImageDraw.ImageDraw,
    x0: float, y0: float, x1: float, y1: float,
    fill=None, outline=None, width: int = 1,
) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=max(1, int(width)))


def safe_rounded_rect(
    draw: ImageDraw.ImageDraw,
    x0: float, y0: float, x1: float, y1: float,
    radius: float,
    fill=None, outline=None, width: int = 1,
) -> None:
    if x1 <= x0 or y1 <= y0:
        return
    r = max(0.0, min(float(radius), (x1 - x0) * 0.5, (y1 - y0) * 0.5))
    draw.rounded_rectangle(
        [x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=max(1, int(width))
    )


def safe_circle(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, r: float,
    fill=None, outline=None, width: int = 1,
) -> None:
    if r <= 0.5:
        return
    draw.ellipse(
        [cx - r, cy - r, cx + r, cy + r], fill=fill, outline=outline, width=max(1, int(width))
    )


def safe_arc(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, r: float,
    start_deg: float, end_deg: float,
    fill, width: int = 2,
) -> None:
    if r <= 1.0 or width < 1:
        return
    draw.arc([cx - r, cy - r, cx + r, cy + r], start=start_deg, end=end_deg, fill=fill, width=int(width))


def draw_regular_polygon(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, radius: float, sides: int, angle_rad: float,
    fill=None, outline=None, width: int = 1,
) -> None:
    if radius <= 0.5 or sides < 3:
        return
    pts = [
        (cx + math.cos(angle_rad + 2.0 * math.pi * i / sides) * radius,
         cy + math.sin(angle_rad + 2.0 * math.pi * i / sides) * radius)
        for i in range(sides)
    ]
    draw.polygon(pts, fill=fill, outline=outline)
    if outline is not None and width > 1:
        draw.line(pts + [pts[0]], fill=outline, width=int(width), joint="curve")


def draw_pill(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, w: float, h: float,
    text: str, font: ImageFont.ImageFont,
    bg_color, text_color,
    outline_color=None, outline_width: int = 2,
    tracking: float = 1.5,
) -> None:
    if w <= 2 or h <= 2:
        return
    safe_rounded_rect(
        draw, cx - w * 0.5, cy - h * 0.5, cx + w * 0.5, cy + h * 0.5,
        radius=h * 0.5, fill=bg_color, outline=outline_color, width=outline_width,
    )
    draw_tracked_text(draw, text, cx, cy, font, text_color, tracking=tracking)


def draw_studio_hud(
    draw: ImageDraw.ImageDraw,
    fonts: FontBank,
    t: float,
    scene_label: str,
    dark_bg: bool = True,
    alpha_scale: float = 1.0,
) -> None:
    """Minimal, razor-aligned motion studio framing marks and live SMPTE timecode."""
    if alpha_scale <= 0.02:
        return
    ink = (145, 152, 170) if dark_bg else (115, 112, 105)
    bright = C_WHITE if dark_bg else C_OBSIDIAN
    bg_ref = C_OBSIDIAN if dark_bg else C_CREAM
    ink = lerp_color(bg_ref, ink, alpha_scale)
    bright = lerp_color(bg_ref, bright, alpha_scale)
    accent = lerp_color(bg_ref, C_VERMILION, alpha_scale)

    m_x, m_y = 48, 36
    tick = 18
    # Corner registration brackets
    corners = [
        ((m_x, m_y + tick), (m_x, m_y), (m_x + tick, m_y)),
        ((WIDTH - m_x - tick, m_y), (WIDTH - m_x, m_y), (WIDTH - m_x, m_y + tick)),
        ((m_x, HEIGHT - m_y - tick), (m_x, HEIGHT - m_y), (m_x + tick, HEIGHT - m_y)),
        ((WIDTH - m_x - tick, HEIGHT - m_y), (WIDTH - m_x, HEIGHT - m_y), (WIDTH - m_x, HEIGHT - m_y - tick)),
    ]
    for p0, p1, p2 in corners:
        draw.line([p0, p1, p2], fill=ink, width=2)

    f_mono = fonts.get("mono", 15)
    # Top-left live REC dot + reel label
    pulse = 0.5 + 0.5 * math.sin(t * math.pi * 2.0 / BEAT)
    dot_col = lerp_color(bg_ref, C_VERMILION, alpha_scale * (0.45 + 0.55 * pulse))
    safe_circle(draw, m_x + 30, m_y + 10, 4.5, fill=dot_col)
    draw_tracked_text(
        draw, f"REEL_2026  //  {scene_label}", m_x + 46, m_y + 10,
        f_mono, bright, tracking=1.8, align="left",
    )
    # Top-right live SMPTE timecode
    draw_tracked_text(
        draw, f"{format_timecode(t)}  ·  128 BPM", WIDTH - m_x - 24, m_y + 10,
        f_mono, ink, tracking=1.6, align="right",
    )
    # Bottom progress bar (hairline)
    bar_x0, bar_x1, bar_y = m_x + 26, WIDTH - m_x - 26, HEIGHT - m_y - 8
    draw.line([(bar_x0, bar_y), (bar_x1, bar_y)], fill=lerp_color(bg_ref, ink, 0.3), width=2)
    prog_x = bar_x0 + (bar_x1 - bar_x0) * clamp01(t / DURATION)
    draw.line([(bar_x0, bar_y), (prog_x, bar_y)], fill=accent, width=2)


def draw_monogram(
    canvas: Image.Image,
    cx: float, cy: float,
    scale: float,
    spin_deg: float,
    build_p: float,
    dark_bg: bool = True,
) -> None:
    """Draws the signature interlocking kinetic 'M' aperture emblem with 2x crispness."""
    if scale <= 0.02 or build_p <= 0.01:
        return
    r_outer = 118.0 * scale
    box_r = int(math.ceil(r_outer * 1.45))
    size = max(16, box_r * 2)
    ss = 2
    hi = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    hc = size * ss * 0.5
    s = scale * ss

    primary = C_WHITE if dark_bg else C_OBSIDIAN
    ring_col1 = C_VERMILION
    ring_col2 = C_COBALT
    accent = C_VOLT if dark_bg else C_VERMILION

    # Outer broken orbital aperture rings
    arc_p = ease_out_expo(clamp01(build_p * 1.25))
    sweep = 132.0 * arc_p
    safe_arc(d, hc, hc, 114.0 * s, spin_deg - 45, spin_deg - 45 + sweep, (*ring_col1, 255), int(max(2, 9 * s)))
    safe_arc(d, hc, hc, 114.0 * s, spin_deg + 135, spin_deg + 135 + sweep, (*ring_col2, 255), int(max(2, 9 * s)))

    # Delicate inner technical compass ring
    safe_circle(
        d, hc, hc, 92.0 * s,
        outline=(*(C_ASH if dark_bg else (175, 170, 162)), int(160 * arc_p)),
        width=int(max(1, 2 * s)),
    )

    # Four beveled architectural strokes forming an iconic sculpted 'M'
    m_p = ease_out_back(clamp01((build_p - 0.12) / 0.88), s=1.35)
    h_half = 44.0 * s * m_p
    w_outer = 54.0 * s * m_p
    stroke_w = 18.0 * s

    def poly_offset(pts: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
        return [(hc + px, hc + py) for px, py in pts]

    # Left vertical pillar
    left_bar = poly_offset([
        (-w_outer, h_half),
        (-w_outer, -h_half),
        (-w_outer + stroke_w, -h_half),
        (-w_outer + stroke_w, h_half),
    ])
    # Right vertical pillar
    right_bar = poly_offset([
        (w_outer - stroke_w, h_half),
        (w_outer - stroke_w, -h_half),
        (w_outer, -h_half),
        (w_outer, h_half),
    ])
    # Left diagonal chevron into center apex
    diag_l = poly_offset([
        (-w_outer, -h_half),
        (-w_outer + stroke_w * 1.15, -h_half),
        (0.0, 10.0 * s * m_p),
        (0.0, 10.0 * s * m_p + stroke_w * 1.05),
    ])
    # Right diagonal chevron into center apex
    diag_r = poly_offset([
        (w_outer - stroke_w * 1.15, -h_half),
        (w_outer, -h_half),
        (0.0, 10.0 * s * m_p + stroke_w * 1.05),
        (0.0, 10.0 * s * m_p),
    ])
    d.polygon(left_bar, fill=(*primary, 255))
    d.polygon(right_bar, fill=(*primary, 255))
    d.polygon(diag_l, fill=(*C_VERMILION, 255))
    d.polygon(diag_r, fill=(*C_COBALT, 255))

    # Crisp diamond jewel at the center nexus
    jewel = 9.0 * s * ease_out_elastic(clamp01((build_p - 0.35) / 0.65))
    if jewel > 1.0:
        d.polygon(
            [(hc, hc + 18.0 * s - jewel), (hc + jewel, hc + 18.0 * s),
             (hc, hc + 18.0 * s + jewel), (hc - jewel, hc + 18.0 * s)],
            fill=(*accent, 255),
        )

    # Orbital end-cap dots on outer ring
    for ang_deg, col in ((spin_deg - 45 + sweep, accent), (spin_deg + 135 + sweep, primary)):
        rad = math.radians(ang_deg)
        dx_c = math.cos(rad) * 114.0 * s
        dy_c = math.sin(rad) * 114.0 * s
        safe_circle(d, hc + dx_c, hc + dy_c, 6.5 * s * arc_p, fill=(*col, 255))

    lo = hi.resize((size, size), RESAMPLE_BILINEAR)
    px = int(round(cx - size * 0.5))
    py = int(round(cy - size * 0.5))
    canvas.paste(lo, (px, py), lo)


# =============================================================================
# PRECOMPUTED RESOURCES (SHADERS, 3D MESH, VIGNETTES, GRAIN)
# =============================================================================

class Resources:
    """Precomputes reusable grids, 3D meshes, noise tiles, and font banks once."""

    def __init__(self) -> None:
        self.fonts = FontBank()
        rng = np.random.default_rng(202604)

        # Vignette multipliers (float32, shape (H, W, 1))
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        nx = (xx / (WIDTH * 0.5)) - 1.0
        ny = (yy / (HEIGHT * 0.5)) - 1.0
        r2 = nx * nx * 0.72 + ny * ny
        self.vig_dark = np.clip(1.0 - 0.24 * (r2 ** 1.35), 0.72, 1.0)[..., None]
        self.vig_light = np.clip(1.0 - 0.08 * (r2 ** 1.45), 0.90, 1.0)[..., None]

        # Film grain tile (shifted pseudo-randomly every frame)
        self.grain_tile = rng.normal(0.0, 3.0, size=(HEIGHT + 128, WIDTH + 128, 1)).astype(np.float32)

        # Scene 4 Fluid Shader coordinate grid (640x360 = 1/3 HD for silky speed)
        self.fluid_w = 640
        self.fluid_h = 360
        self.fgx = np.linspace(-16.0 / 9.0, 16.0 / 9.0, self.fluid_w, dtype=np.float32)[None, :]
        self.fgy = np.linspace(-1.0, 1.0, self.fluid_h, dtype=np.float32)[:, None]

        # Scene 3 High-Res 3D Torus Knot Mesh (p=2, q=3 trefoil sculpture)
        self.knot_quads, self.knot_centers, self.knot_outward, self.knot_uv = self._build_torus_knot()

        # Scene 3 Orbiting 3D Octahedron Satellite base mesh
        self.octa_tris, self.octa_normals = self._build_octahedron()

        # Scene 7 Vortex Particles (deterministic)
        n_p = 170
        self.p_ang = rng.uniform(0.0, 2.0 * math.pi, n_p)
        self.p_rad = rng.uniform(0.28, 1.45, n_p)
        self.p_z = rng.uniform(-0.9, 0.9, n_p)
        self.p_spd = rng.uniform(1.4, 3.6, n_p)
        self.p_size = rng.uniform(2.2, 8.5, n_p)
        palette = [C_WHITE, C_VERMILION, C_COBALT, C_VOLT, C_LILAC, C_CYAN]
        self.p_colors = [palette[int(i) % len(palette)] for i in rng.integers(0, len(palette), n_p)]

    @staticmethod
    def _build_torus_knot(
        nu: int = 128, nv: int = 16
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """Builds a watertight sculpted (2, 3) trefoil torus knot quad mesh."""
        u = np.linspace(0.0, 2.0 * math.pi, nu, endpoint=False, dtype=np.float64)
        v = np.linspace(0.0, 2.0 * math.pi, nv, endpoint=False, dtype=np.float64)

        def centerline(t_arr: np.ndarray) -> np.ndarray:
            r = 2.05 + 0.88 * np.cos(3.0 * t_arr)
            return np.stack([
                r * np.cos(2.0 * t_arr),
                r * np.sin(2.0 * t_arr),
                0.98 * np.sin(3.0 * t_arr),
            ], axis=-1)

        c = centerline(u)
        du = 1e-4
        tang = centerline(u + du) - centerline(u - du)
        tang /= np.linalg.norm(tang, axis=-1, keepdims=True) + 1e-9

        # Guaranteed non-singular frame along torus knot using outward radial reference
        c_norm = c / (np.linalg.norm(c, axis=-1, keepdims=True) + 1e-9)
        binorm = np.cross(tang, c_norm)
        binorm /= np.linalg.norm(binorm, axis=-1, keepdims=True) + 1e-9
        norm = np.cross(binorm, tang)
        norm /= np.linalg.norm(norm, axis=-1, keepdims=True) + 1e-9

        # Sculptural fluted cross-section radius
        verts = np.zeros((nu, nv, 3), dtype=np.float64)
        for j in range(nv):
            ang = v[j] + 2.0 * u  # gentle continuous twist
            tube_r = 0.48 + 0.06 * np.cos(4.0 * v[j]) + 0.05 * np.sin(6.0 * u)
            offset = (
                norm * (np.cos(ang)[:, None] * tube_r[:, None])
                + binorm * (np.sin(ang)[:, None] * tube_r[:, None])
            )
            verts[:, j, :] = c + offset

        v00 = verts
        v10 = np.roll(verts, -1, axis=0)
        v11 = np.roll(v10, -1, axis=1)
        v01 = np.roll(verts, -1, axis=1)

        quads = np.stack([v00, v10, v11, v01], axis=2).reshape(-1, 4, 3)
        centers = quads.mean(axis=1)

        c_mid = 0.5 * (c + np.roll(c, -1, axis=0))
        c_rep = np.repeat(c_mid, nv, axis=0)
        outward = centers - c_rep

        # Normalized (u, v) coordinates per face for iridescent shading
        uu = np.repeat(u / (2.0 * math.pi), nv)
        vv = np.tile(v / (2.0 * math.pi), nu)
        uv = np.stack([uu, vv], axis=-1)
        return quads, centers, outward, uv

    @staticmethod
    def _build_octahedron() -> Tuple[np.ndarray, np.ndarray]:
        v = np.array([
            [1, 0, 0], [-1, 0, 0],
            [0, 1, 0], [0, -1, 0],
            [0, 0, 1], [0, 0, -1],
        ], dtype=np.float64)
        idx = [
            (0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
            (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5),
        ]
        tris = np.array([[v[a], v[b], v[c]] for a, b, c in idx], dtype=np.float64)
        e1 = tris[:, 1] - tris[:, 0]
        e2 = tris[:, 2] - tris[:, 0]
        n = np.cross(e1, e2)
        n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
        # Ensure strictly outward
        centers = tris.mean(axis=1)
        flip = np.where(np.sum(n * centers, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)
        return tris, n * flip


def rot_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return mz @ my @ mx


# =============================================================================
# SCENE 1 (0.000s - 1.875s): COLD OPEN & KINETIC IDENTITY SLAM
# =============================================================================

def render_scene_1(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_OBSIDIAN)
    draw = ImageDraw.Draw(img)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5
    pulse = beat_pulse(t, sharpness=8.0)

    # Subtle architectural crosshair grid fading in
    grid_a = ease_out_cubic(local_t / 0.35)
    grid_col = lerp_color(C_OBSIDIAN, (28, 33, 46), grid_a)
    for gx in range(160, WIDTH, 160):
        draw.line([(gx, 0), (gx, HEIGHT)], fill=grid_col, width=1)
    for gy in range(135, HEIGHT, 135):
        draw.line([(0, gy), (WIDTH, gy)], fill=grid_col, width=1)

    # Concentric kinetic radar rings pulsing on the beat
    ring_p = ease_out_expo(local_t / 0.85)
    for i, base_r in enumerate((190, 310, 445, 590)):
        r = base_r * ring_p + pulse * (10 + i * 4)
        col = lerp_color(C_OBSIDIAN, (45, 52, 74), 0.75 - i * 0.14)
        safe_circle(draw, cx, cy, r, outline=col, width=1)
        # Rotating glowing arc accent on alternating rings
        ang = local_t * (55 + i * 28) * (1 if i % 2 == 0 else -1)
        arc_col = C_COBALT if i % 2 == 0 else C_VERMILION
        safe_arc(draw, cx, cy, r, ang, ang + 48, lerp_color(C_OBSIDIAN, arc_col, 0.7 * ring_p), width=3)

    # Initial ignition shockwave (0.00s - 0.55s)
    if local_t < 0.65:
        sw = ease_out_expo(local_t / 0.65)
        sw_col = lerp_color(C_VOLT, C_OBSIDIAN, clamp01(local_t / 0.62))
        safe_circle(draw, cx, cy, 40 + sw * 680, outline=sw_col, width=max(1, int(8 * (1.0 - sw))))

    # Four orbiting geometric design primitives snapping out & framing the headline
    prim_in = ease_out_back(clamp01((local_t - 0.08) / 0.52), s=1.55)
    orbit_ang = ease_in_out_cubic(clamp01((local_t - 0.20) / 1.10)) * (math.pi * 0.65) + 0.35
    spread_x = lerp(0.0, 560.0, prim_in)
    spread_y = lerp(0.0, 260.0, prim_in)
    prim_specs = [
        (0.0, C_VERMILION, "circle"),
        (math.pi * 0.5, C_VOLT, "square"),
        (math.pi, C_COBALT, "triangle"),
        (math.pi * 1.5, C_WHITE, "diamond"),
    ]
    for base_a, col, kind in prim_specs:
        a = base_a + orbit_ang
        px = cx + math.cos(a) * spread_x
        py = cy + math.sin(a) * spread_y
        sz = (24.0 + 6.0 * pulse) * clamp01(prim_in)
        if kind == "circle":
            safe_circle(draw, px, py, sz, fill=col)
            safe_circle(draw, px, py, sz + 11, outline=lerp_color(C_OBSIDIAN, col, 0.45), width=2)
        elif kind == "square":
            draw_regular_polygon(draw, px, py, sz * 1.25, 4, local_t * 2.4 + math.pi * 0.25, fill=col)
        elif kind == "triangle":
            draw_regular_polygon(draw, px, py, sz * 1.35, 3, -local_t * 2.1, fill=col)
        else:
            draw_regular_polygon(draw, px, py, sz * 1.25, 4, local_t * 1.6, outline=col, width=4)

    # Central horizontal surgical seam line expanding before typography emerges
    seam_p = ease_out_expo(clamp01((local_t - 0.22) / 0.42))
    seam_fade = 1.0 - ease_in_cubic(clamp01((local_t - 0.90) / 0.40))
    if seam_p > 0.01 and seam_fade > 0.01:
        half_w = 540.0 * seam_p
        scol = lerp_color(C_OBSIDIAN, C_VOLT, seam_fade)
        draw.line([(cx - half_w, cy), (cx + half_w, cy)], fill=scol, width=3)

    # Masked Hero Kinetic Typography: "MOTION" rises out of center seam, "DESIGN" drops down
    f_hero = res.fonts.get("bold", 196)
    f_sub = res.fonts.get("mono", 22)
    t_top = ease_out_expo(clamp01((local_t - 0.30) / 0.52))
    t_bot = ease_out_expo(clamp01((local_t - 0.40) / 0.54))

    # Anticipation squeeze right before the iris transition
    antic = 1.0 - 0.06 * ease_in_cubic(clamp01((local_t - 1.28) / 0.16))
    top_dy = lerp(210.0, 0.0, t_top) + (1.0 - antic) * 240.0
    bot_dy = lerp(-210.0, 0.0, t_bot) - (1.0 - antic) * 240.0

    # Top word: MOTION (crisp white)
    draw_masked_text(
        img, "MOTION",
        box=(160, cy - 215, WIDTH - 160, cy - 2),
        dx=0.0, dy=top_dy,
        font=f_hero, fill=C_WHITE, tracking=-5.0,
    )
    # Bottom word: DESIGN (starts hollow Vermilion outline, snaps to solid Vermilion fill on beat 2!)
    fill_snap = local_t >= 2.0 * BEAT
    draw_masked_text(
        img, "DESIGN",
        box=(160, cy + 2, WIDTH - 160, cy + 215),
        dx=0.0, dy=bot_dy,
        font=f_hero,
        fill=C_VERMILION if fill_snap else (0, 0, 0, 0),
        tracking=-5.0,
        stroke_width=0 if fill_snap else 4,
        stroke_fill=C_VERMILION,
    )

    # Sub-caption pill gliding cleanly below
    sub_p = ease_out_expo(clamp01((local_t - 0.65) / 0.42))
    if sub_p > 0.01:
        draw_masked_text(
            img, "DIRECTOR'S SHOWREEL  ·  2D / 3D / SYSTEMS",
            box=(300, cy + 235, WIDTH - 300, cy + 288),
            dx=0.0, dy=lerp(60.0, 0.0, sub_p),
            font=f_sub, fill=C_ASH, tracking=5.0,
        )

    # Side kinetic vertical progress ticks
    tick_p = ease_out_expo(clamp01((local_t - 0.45) / 0.5))
    for side_x in (110, WIDTH - 110):
        for k in range(11):
            ty = cy - 200 + k * 40
            w_t = 22 if k % 5 == 0 else 10
            active = abs(k - ((local_t * 14.0) % 11)) < 1.2
            tcol = C_VOLT if active else lerp_color(C_OBSIDIAN, C_ASH, 0.55 * tick_p)
            draw.line([(side_x - w_t * 0.5, ty), (side_x + w_t * 0.5, ty)], fill=tcol, width=2)

    draw_studio_hud(draw, res.fonts, t, "01 // OPEN", dark_bg=True)

    # TRANSITION 1 -> 2 (1.42s - 1.875s): Dual-stage Vermilion -> Cream Kinetic Iris Wipe
    if local_t > 1.40:
        u1 = ease_in_out_expo((local_t - 1.40) / 0.36)
        u2 = ease_in_out_expo((local_t - 1.50) / 0.375)
        max_r = math.hypot(cx, cy) + 40.0
        safe_circle(draw, cx, cy, u1 * max_r, fill=C_VERMILION)
        if u2 > 0.001:
            safe_circle(draw, cx, cy, u2 * max_r, fill=C_CREAM)

    return img


# =============================================================================
# SCENE 2 (1.875s - 3.750s): SWISS KINETIC TYPOGRAPHY & MODULAR GRID
# =============================================================================

def _draw_morph_shape(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, radius: float,
    phase: float, fill, outline=None,
) -> None:
    """Smoothly morphs between 4 geometric forms via polar radius interpolation."""
    n = 96
    idx = int(math.floor(phase)) % 4
    frac = ease_in_out_cubic(phase - math.floor(phase))

    def shape_r(kind: int, theta: float) -> float:
        if kind == 0:  # Circle
            return 1.0
        if kind == 1:  # Rounded Diamond / Superellipse
            return 1.05 / ((abs(math.cos(theta)) ** 1.35 + abs(math.sin(theta)) ** 1.35) ** (1.0 / 1.35) + 1e-6)
        if kind == 2:  # 4-Point Kinetic Star
            return 0.68 + 0.44 * math.cos(4.0 * theta)
        # Hexagon
        sector = ((theta + math.pi / 6.0) % (math.pi / 3.0)) - math.pi / 6.0
        return 0.92 / max(0.5, math.cos(sector))

    rot = phase * 0.55
    pts = []
    for i in range(n):
        th = (2.0 * math.pi * i) / n
        r0 = shape_r(idx, th)
        r1 = shape_r((idx + 1) % 4, th)
        rr = lerp(r0, r1, frac) * radius
        pts.append((cx + math.cos(th + rot) * rr, cy + math.sin(th + rot) * rr))
    draw.polygon(pts, fill=fill, outline=outline)


def render_scene_2(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_CREAM)
    draw = ImageDraw.Draw(img)
    pulse = beat_pulse(t, sharpness=8.5)

    # Subtle Swiss blueprint grid dots on Cream stock
    dot_col = (218, 214, 204)
    for gx in range(72, WIDTH - 40, 48):
        for gy in range(68, HEIGHT - 40, 48):
            draw.point((gx, gy), fill=dot_col)

    # 6 Modular Bento Grid Cells (exact geometry verified to pixel)
    cells = [
        ("hero",   (72, 68, 1180, 620),    0.00),
        ("opart",  (1202, 68, 1848, 333),  0.07),
        ("bounce", (1202, 355, 1848, 620), 0.14),
        ("marq",   (72, 642, 820, 1012),   0.11),
        ("morph",  (842, 642, 1334, 1012), 0.18),
        ("swatch", (1356, 642, 1848, 1012), 0.24),
    ]

    def cell_box(rect: Tuple[int, int, int, int], delay: float) -> Tuple[float, float, float, float, float]:
        p = ease_out_back(clamp01((local_t - delay) / 0.42), s=1.25)
        x0, y0, x1, y1 = rect
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        hw, hh = (x1 - x0) * 0.5 * p, (y1 - y0) * 0.5 * p
        y_off = (1.0 - clamp01((local_t - delay) / 0.35)) * 45.0
        return cx - hw, cy - hh + y_off, cx + hw, cy + hh + y_off, clamp01((local_t - delay) / 0.30)

    # --- CELL 1: Hero Kinetic Typography Card (Obsidian) ---
    x0, y0, x1, y1, vis = cell_box(cells[0][1], cells[0][2])
    if vis > 0.01:
        safe_rounded_rect(draw, x0, y0, x1, y1, 24, fill=C_OBSIDIAN)
        f_big = res.fonts.get("bold", 136)
        f_tag = res.fonts.get("mono", 17)
        draw_tracked_text(draw, "SWISS KINETIC SYSTEM  //  GRID 06", x0 + 44, y0 + 38, f_tag, C_ASH, tracking=2.2, align="left")
        safe_circle(draw, x1 - 44, y0 + 38, 7, fill=C_VOLT)

        words = [
            ("CRAFT", 0.08, C_WHITE, False),
            ("EVERY", 0.18, C_VERMILION, True),
            ("FRAME", 0.28, C_WHITE, False),
        ]
        # Accent highlight bar dynamically expands behind "EVERY" on beat 6 (local_t >= 0.9375)
        bar_p = ease_out_expo(clamp01((local_t - 2.0 * BEAT) / 0.34))
        for idx, (word, w_del, col, is_mid) in enumerate(words):
            wy = y0 + 148 + idx * 140
            wp = ease_out_expo(clamp01((local_t - w_del) / 0.44))
            if is_mid and bar_p > 0.01:
                bx1 = x0 + 40 + (x1 - x0 - 80) * bar_p
                safe_rounded_rect(draw, x0 + 40, wy - 64, bx1, wy + 64, 14, fill=C_VERMILION)
                # Animated arrow badge on the right end of the expanding pill
                if bar_p > 0.45:
                    draw_tracked_text(
                        draw, "→ 30FPS", bx1 - 36, wy,
                        res.fonts.get("mono", 22), C_OBSIDIAN, tracking=2.0, align="right",
                    )
            txt_col = C_OBSIDIAN if (is_mid and bar_p > 0.35) else col
            draw_masked_text(
                img, word,
                box=(x0 + 44, wy - 68, x1 - 44, wy + 68),
                dx=lerp(-40.0, 0.0, wp), dy=lerp(130.0, 0.0, wp),
                font=f_big, fill=txt_col, tracking=-4.0, align="left",
            )

    # --- CELL 2: Op-Art Kinetic Diagonal Ribbon (Vermilion) ---
    x0, y0, x1, y1, vis = cell_box(cells[1][1], cells[1][2])
    if vis > 0.01:
        bw, bh = int(max(2, x1 - x0)), int(max(2, y1 - y0))
        tile = Image.new("RGBA", (bw, bh), (*C_VERMILION, 255))
        td = ImageDraw.Draw(tile)
        # Scrolling diagonal cream & obsidian bars
        stripe_w = 44
        shift = (local_t * 220.0) % (stripe_w * 2)
        for sx in range(-bh - stripe_w * 2, bw + bh + stripe_w * 2, stripe_w * 2):
            px = sx + shift
            td.polygon(
                [(px, bh), (px + stripe_w, bh), (px + stripe_w + bh * 0.7, 0), (px + bh * 0.7, 0)],
                fill=(*C_OBSIDIAN, 255),
            )
        # Center crisp cream pill badge
        draw_pill(
            td, bw * 0.5, bh * 0.5, 290, 74,
            "01  //  RHYTHM", res.fonts.get("bold", 28),
            (*C_CREAM, 255), (*C_OBSIDIAN, 255), tracking=2.0,
        )
        # Rounded mask
        mask = Image.new("L", (bw, bh), 0)
        safe_rounded_rect(ImageDraw.Draw(mask), 0, 0, bw - 1, bh - 1, 24, fill=255)
        img.paste(tile.convert("RGB"), (int(round(x0)), int(round(y0))), mask)

    # --- CELL 3: Disney Squash & Stretch Physics Card (Cobalt) ---
    x0, y0, x1, y1, vis = cell_box(cells[2][1], cells[2][2])
    if vis > 0.01:
        safe_rounded_rect(draw, x0, y0, x1, y1, 24, fill=C_COBALT)
        draw_tracked_text(
            draw, "SQUASH & STRETCH", x0 + 30, y0 + 30,
            res.fonts.get("mono", 16), C_WHITE, tracking=2.0, align="left",
        )
        floor_y = y1 - 44
        draw.line([(x0 + 34, floor_y), (x1 - 34, floor_y)], fill=(115, 140, 255), width=2)

        # Parabolic bounce synced to 128 BPM (2 bounces per bar = 1 bounce per beat!)
        b_phase = (local_t / BEAT) % 1.0
        # Height follows inverted parabola 4*u*(1-u), zero at impact u=0/1
        h_norm = 4.0 * b_phase * (1.0 - b_phase)
        bx = lerp(x0 + 110, x1 - 110, 0.5 + 0.44 * math.sin(local_t * math.pi / BEAT))
        r_base = 34.0
        # Volume-preserving squash right near impact, stretch mid-air!
        impact = math.exp(-((min(b_phase, 1.0 - b_phase)) ** 2) * 160.0)
        sx_scale = 1.0 + 0.42 * impact - 0.16 * (1.0 - h_norm) * (1.0 - impact)
        sy_scale = 1.0 / sx_scale
        rx, ry = r_base * sx_scale, r_base * sy_scale
        by = floor_y - ry - h_norm * 125.0

        # Motion arc breadcrumbs
        for k in range(1, 9):
            kp = (b_phase - k * 0.035) % 1.0
            kh = 4.0 * kp * (1.0 - kp)
            kx = lerp(x0 + 110, x1 - 110, 0.5 + 0.44 * math.sin((local_t - k * 0.035 * BEAT) * math.pi / BEAT))
            ky = floor_y - r_base - kh * 125.0
            safe_circle(draw, kx, ky, max(1.5, 4.5 - k * 0.4), fill=(150, 175, 255))

        # Floor contact shadow
        sh_w = rx * (1.25 - 0.45 * h_norm)
        draw.ellipse([bx - sh_w, floor_y - 4, bx + sh_w, floor_y + 5], fill=(22, 42, 160))
        # Hero Acid-Volt bouncing orb
        draw.ellipse([bx - rx, by - ry, bx + rx, by + ry], fill=C_VOLT)
        # Impact spark ticks at floor
        if impact > 0.35:
            for sgn in (-1, 1):
                draw.line(
                    [(bx + sgn * (rx + 8), floor_y - 4), (bx + sgn * (rx + 26 * impact), floor_y - 18 * impact)],
                    fill=C_WHITE, width=3,
                )

    # --- CELL 4: Counter-Scrolling Infinite Typography Marquee (White) ---
    x0, y0, x1, y1, vis = cell_box(cells[3][1], cells[3][2])
    if vis > 0.01:
        bw, bh = int(max(2, x1 - x0)), int(max(2, y1 - y0))
        card = Image.new("RGBA", (bw, bh), (*C_WHITE, 255))
        cd = ImageDraw.Draw(card)
        f_mq = res.fonts.get("bold", 62)
        rows = [
            ("KINETIC  ✦  TYPOGRAPHY  ✦  KINETIC  ✦  TYPOGRAPHY  ✦  ",  175.0, C_OBSIDIAN, False),
            ("SYSTEMS  ·  DIRECTION  ·  SYSTEMS  ·  DIRECTION  ·  ",    -210.0, C_COBALT,   True),
            ("3D SHADERS  ✦  MOTION  ✦  3D SHADERS  ✦  MOTION  ✦  ",    155.0, C_VERMILION, False),
        ]
        for r_idx, (txt, spd, col, outlined) in enumerate(rows):
            ry_c = 76 + r_idx * 108
            tw, _, _ = measure_tracked_text(cd, txt, f_mq, tracking=1.0)
            tw = max(400.0, tw)
            off = (local_t * spd) % tw
            for rep in (-1, 0, 1):
                draw_tracked_text(
                    cd, txt, off + rep * tw, ry_c, f_mq,
                    fill=(0, 0, 0, 0) if outlined else (*col, 255),
                    tracking=1.0, align="left",
                    stroke_width=3 if outlined else 0,
                    stroke_fill=(*col, 255) if outlined else None,
                )
        safe_rounded_rect(cd, 1, 1, bw - 2, bh - 2, 24, outline=(*C_OBSIDIAN, 255), width=3)
        mask = Image.new("L", (bw, bh), 0)
        safe_rounded_rect(ImageDraw.Draw(mask), 0, 0, bw - 1, bh - 1, 24, fill=255)
        img.paste(card.convert("RGB"), (int(round(x0)), int(round(y0))), mask)

    # --- CELL 5: Continuous Polar Shape Morpher (Acid Volt) ---
    x0, y0, x1, y1, vis = cell_box(cells[4][1], cells[4][2])
    if vis > 0.01:
        safe_rounded_rect(draw, x0, y0, x1, y1, 24, fill=C_VOLT)
        mcx, mcy = (x0 + x1) * 0.5, (y0 + y1) * 0.5 + 8
        # Fine compass ticks around morpher
        for k in range(24):
            a = k * (2.0 * math.pi / 24.0) + local_t * 0.6
            r_in = 128 if k % 3 == 0 else 134
            draw.line(
                [(mcx + math.cos(a) * r_in, mcy + math.sin(a) * r_in),
                 (mcx + math.cos(a) * 144, mcy + math.sin(a) * 144)],
                fill=C_OBSIDIAN, width=2 if k % 3 == 0 else 1,
            )
        _draw_morph_shape(draw, mcx, mcy, 96.0 + 9.0 * pulse, local_t / BEAT * 1.15, fill=C_OBSIDIAN)
        safe_circle(draw, mcx, mcy, 16.0 + 4.0 * pulse, fill=C_VOLT)
        draw_tracked_text(
            draw, "MORPH // 04", x0 + 28, y0 + 28,
            res.fonts.get("mono", 16), C_OBSIDIAN, tracking=2.0, align="left",
        )

    # --- CELL 6: Fanning Studio Color Swatches (Obsidian) ---
    x0, y0, x1, y1, vis = cell_box(cells[5][1], cells[5][2])
    if vis > 0.01:
        safe_rounded_rect(draw, x0, y0, x1, y1, 24, fill=C_OBSIDIAN)
        draw_tracked_text(
            draw, "COLOR SYSTEM", x0 + 28, y0 + 28,
            res.fonts.get("mono", 16), C_ASH, tracking=2.0, align="left",
        )
        swatches = [
            ("#FF3B1F", C_VERMILION, C_WHITE),
            ("#2B4BFF", C_COBALT,    C_WHITE),
            ("#CCFF00", C_VOLT,      C_OBSIDIAN),
            ("#F4F1EA", C_CREAM,     C_OBSIDIAN),
        ]
        fan_p = ease_out_back(clamp01((local_t - 0.30) / 0.55), s=1.3)
        f_hex = res.fonts.get("mono", 18)
        for i, (hex_str, scol, tcol) in enumerate(swatches):
            sy0 = y0 + 68 + i * 68 * fan_p
            sy1 = sy0 + 56
            sx0 = x0 + 28 + (1.0 - fan_p) * (i * 22)
            sx1 = x1 - 28
            safe_rounded_rect(draw, sx0, sy0, sx1, sy1, 12, fill=scol)
            draw_tracked_text(draw, hex_str, sx0 + 22, (sy0 + sy1) * 0.5, f_hex, tcol, tracking=2.0, align="left")
            draw_tracked_text(draw, f"0{i + 1}", sx1 - 22, (sy0 + sy1) * 0.5, f_hex, tcol, tracking=1.0, align="right")

    draw_studio_hud(draw, res.fonts, t, "02 // KINETIC TYPE", dark_bg=False)

    # TRANSITION 2 -> 3 (1.42s - 1.875s): 8-Column Mechanical Obsidian Shutter Collapse
    if local_t > 1.42:
        n_cols = 8
        col_w = WIDTH / n_cols
        for c_idx in range(n_cols):
            dist_center = abs(c_idx - (n_cols - 1) * 0.5) / ((n_cols - 1) * 0.5)
            delay = dist_center * 0.11
            cp = ease_in_out_expo(clamp01((local_t - 1.42 - delay) / 0.34))
            w_bar = (col_w + 4.0) * cp
            bx = c_idx * col_w + col_w * 0.5
            safe_rect(draw, bx - w_bar * 0.5, 0, bx + w_bar * 0.5, HEIGHT, fill=C_OBSIDIAN)
            if 0.05 < cp < 0.92:
                draw.line([(bx - w_bar * 0.5, 0), (bx - w_bar * 0.5, HEIGHT)], fill=C_VOLT, width=2)

    return img


# =============================================================================
# SCENE 3 (3.750s - 5.625s): TRUE 3D IRIDESCENT SCULPTURAL ENGINE
# =============================================================================

def render_scene_3(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_OBSIDIAN)
    draw = ImageDraw.Draw(img)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5
    pulse = beat_pulse(t, sharpness=8.0)

    # Subtle radial studio backlight gradient (computed at quarter-res for speed)
    bg_w, bg_h = 480, 270
    gy, gx = np.mgrid[0:bg_h, 0:bg_w].astype(np.float32)
    dx = (gx / bg_w - 0.5) * 1.8
    dy = (gy / bg_h - 0.5)
    r2 = dx * dx + dy * dy
    glow = np.exp(-r2 * 4.2)
    glow2 = np.exp(-((dx - 0.35) ** 2 + (dy + 0.15) ** 2) * 5.0)
    bg_arr = np.zeros((bg_h, bg_w, 3), dtype=np.float32)
    bg_arr[..., 0] = 9.0 + 34.0 * glow + 48.0 * glow2 * (0.7 + 0.3 * pulse)
    bg_arr[..., 1] = 10.0 + 38.0 * glow + 14.0 * glow2
    bg_arr[..., 2] = 16.0 + 108.0 * glow + 35.0 * glow2
    img.paste(Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8)).resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR))
    draw = ImageDraw.Draw(img)

    # Subtle 3D perspective studio floor grid receding to horizon
    horizon_y = HEIGHT * 0.54
    grid_col = (26, 34, 58)
    for k in range(1, 11):
        z = k * 0.45 - ((local_t * 0.9) % 0.45)
        if z <= 0.08:
            continue
        py = horizon_y + 210.0 / z
        if py > HEIGHT + 20:
            continue
        fade = clamp01(1.0 - z / 4.5) * 0.85
        draw.line([(0, py), (WIDTH, py)], fill=lerp_color(C_OBSIDIAN, (48, 66, 128), fade), width=1)
    for k in range(-9, 10):
        bx = cx + k * 240.0
        draw.line([(cx + k * 36.0, horizon_y), (bx, HEIGHT)], fill=grid_col, width=1)

    # Giant Depth-Layered Editorial Typography BEHIND the 3D Sculpture
    txt_in = ease_out_expo(clamp01(local_t / 0.55))
    f_bg = res.fonts.get("bold", 215)
    draw_masked_text(
        img, "DIMENSION",
        box=(60, cy - 150, WIDTH - 60, cy + 150),
        dx=0.0, dy=lerp(180.0, 0.0, txt_in),
        font=f_bg, fill=(0, 0, 0, 0), tracking=8.0,
        stroke_width=3, stroke_fill=(65, 86, 155, 175),
    )

    # Entry scale & Exit implosion match-cut into Scene 4 metaball center
    enter_s = ease_out_back(clamp01(local_t / 0.52), s=1.35)
    exit_p = ease_in_expo(clamp01((local_t - 1.48) / 0.395))
    scale_3d = enter_s * lerp(1.0, 0.16, exit_p) * (1.0 + 0.035 * pulse)

    # Supersampled 3D viewport (1.5x AA: 2160x1620 -> 1440x1080 centered at screen center)
    lw, lh = 1440, 1080
    ss = 1.5
    sw, sh = int(lw * ss), int(lh * ss)
    layer = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    lcx, lcy = sw * 0.5, sh * 0.5
    focal = 1080.0 * ss

    # Dynamic 3D rotation
    spin_boost = exit_p * 3.8
    R = rot_matrix(
        0.55 + local_t * 1.15 + spin_boost * 0.5,
        local_t * 1.55 + spin_boost,
        0.22 * math.sin(local_t * 2.4),
    )
    cam_dist = 8.4

    # Transform Torus Knot quads in vectorized NumPy
    q_rot = (res.knot_quads * scale_3d) @ R.T
    c_rot = (res.knot_centers * scale_3d) @ R.T
    out_rot = res.knot_outward @ R.T

    # Face normals (guaranteed strictly outward using rotated outward vectors)
    e1 = q_rot[:, 1] - q_rot[:, 0]
    e2 = q_rot[:, 3] - q_rot[:, 0]
    n_face = np.cross(e1, e2)
    n_face /= np.linalg.norm(n_face, axis=-1, keepdims=True) + 1e-9
    flip = np.where(np.sum(n_face * out_rot, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)
    n_face *= flip

    # View vectors from face center to camera at (0, 0, -cam_dist)
    view_v = np.array([0.0, 0.0, -cam_dist]) - c_rot
    view_v /= np.linalg.norm(view_v, axis=-1, keepdims=True) + 1e-9
    ndotv = np.sum(n_face * view_v, axis=-1)

    # Backface culling
    vis_mask = ndotv > -0.05
    q_vis = q_rot[vis_mask]
    n_vis = n_face[vis_mask]
    c_vis = c_rot[vis_mask]
    uv_vis = res.knot_uv[vis_mask]
    ndv_vis = np.clip(ndotv[vis_mask], 0.0, 1.0)

    # Perspective projection
    z_verts = np.maximum(0.4, q_vis[..., 2] + cam_dist)
    px = lcx + (q_vis[..., 0] / z_verts) * focal
    py = lcy + (q_vis[..., 1] / z_verts) * focal
    sx_center = px.mean(axis=1)
    z_depth = c_vis[:, 2] + cam_dist

    # Studio Multi-Light + Iridescent Fresnel PBR-inspired Shading
    L1 = np.array([-0.55, -0.62, -0.56])
    L1 /= np.linalg.norm(L1)
    L2 = np.array([0.75, 0.25, -0.61])
    L2 /= np.linalg.norm(L2)
    L3 = np.array([-0.20, 0.85, -0.49])
    L3 /= np.linalg.norm(L3)

    V_dir = np.array([0.0, 0.0, -1.0])
    H1 = L1 + V_dir
    H1 /= np.linalg.norm(H1)
    H2 = L2 + V_dir
    H2 /= np.linalg.norm(H2)

    diff1 = np.clip(n_vis @ L1, 0.0, 1.0)
    diff2 = np.clip(n_vis @ L2, 0.0, 1.0)
    diff3 = np.clip(n_vis @ L3, 0.0, 1.0)
    spec1 = np.clip(n_vis @ H1, 0.0, 1.0) ** 28.0
    spec2 = np.clip(n_vis @ H2, 0.0, 1.0) ** 14.0
    fresnel = (1.0 - ndv_vis) ** 2.4

    # Iridescent color band mapped along surface orientation + UV
    irid_phase = uv_vis[:, 0] * 6.283 + n_vis[:, 0] * 1.9 + local_t * 2.2
    w_cobalt = 0.5 + 0.5 * np.cos(irid_phase)
    w_verm = 0.5 + 0.5 * np.cos(irid_phase + 2.2)

    col_r = (
        22.0
        + 45.0 * diff1 * (1.0 - w_verm)
        + 215.0 * diff2 * (0.45 + 0.55 * w_verm)
        + 130.0 * fresnel * (0.6 + 0.4 * w_verm)
        + 255.0 * spec1 * 1.15
        + 140.0 * spec2
    )
    col_g = (
        26.0
        + 78.0 * diff1 * (0.6 + 0.4 * w_cobalt)
        + 55.0 * diff2
        + 195.0 * diff3 * 0.55
        + 145.0 * fresnel * w_cobalt
        + 250.0 * spec1 * 1.12
        + 215.0 * spec2 * 0.55
    )
    col_b = (
        54.0
        + 215.0 * diff1 * (0.55 + 0.45 * w_cobalt)
        + 90.0 * diff2
        + 180.0 * fresnel
        + 255.0 * spec1 * 1.15
        + 255.0 * spec2 * 0.35
    )
    rgb = np.clip(np.stack([col_r, col_g, col_b], axis=-1), 0, 255).astype(np.uint8)

    # Wireframe-to-Solid Scanline X position sweeping across the sculpture!
    scan_p = ease_in_out_cubic(clamp01((local_t - 0.16) / 1.15))
    scan_x = lerp(sw * 0.12, sw * 0.90, scan_p)
    scan_active = 0.02 < scan_p < 0.98

    # Painter's sort back-to-front (largest z_depth first)
    order = np.argsort(-z_depth)
    px_list = px.tolist()
    py_list = py.tolist()
    rgb_list = rgb.tolist()
    sx_list = sx_center.tolist()

    for idx in order.tolist():
        pts = [
            (px_list[idx][0], py_list[idx][0]),
            (px_list[idx][1], py_list[idx][1]),
            (px_list[idx][2], py_list[idx][2]),
            (px_list[idx][3], py_list[idx][3]),
        ]
        fx = sx_list[idx]
        if fx <= scan_x - 28.0:
            c = rgb_list[idx]
            col_t = (c[0], c[1], c[2], 255)
            ld.polygon(pts, fill=col_t, outline=col_t)
        elif fx <= scan_x + 28.0 and scan_active:
            # Glowing Volt scanline transition band
            ld.polygon(pts, fill=(40, 62, 30, 255), outline=(*C_VOLT, 255))
        else:
            # Clean hidden-line-removed wireframe aesthetic
            ld.polygon(pts, fill=(13, 18, 34, 255), outline=(66, 132, 255, 255))

    # Orbiting 3D Faceted Octahedron Satellites
    sat_configs = [
        (3.85, 0.0,  0.45, C_VOLT,      1.6),
        (4.10, 2.1, -0.55, C_VERMILION, -1.9),
        (3.65, 4.2,  0.75, C_CYAN,       2.2),
    ]
    for orb_r, ph, tilt, scol, spd in sat_configs:
        ang = ph + local_t * spd
        ox = math.cos(ang) * orb_r * scale_3d
        oy = math.sin(ang) * math.sin(tilt) * orb_r * scale_3d
        oz = math.sin(ang) * math.cos(tilt) * orb_r * scale_3d
        Rs = rot_matrix(local_t * 3.1 + ph, local_t * 2.4, ph)
        tris = (res.octa_tris * (0.42 * scale_3d)) @ Rs.T + np.array([ox, oy, oz])
        n_s = res.octa_normals @ Rs.T
        z_s = tris.mean(axis=1)[:, 2] + cam_dist
        s_ord = np.argsort(-z_s)
        for si in s_ord.tolist():
            if n_s[si, 2] > 0.15:
                continue
            lit = clamp01(0.28 + 0.82 * max(0.0, float(np.dot(n_s[si], L1))))
            fcol = (
                int(min(255, scol[0] * lit + 35 * (lit ** 4))),
                int(min(255, scol[1] * lit + 35 * (lit ** 4))),
                int(min(255, scol[2] * lit + 35 * (lit ** 4))),
                255,
            )
            tpts = []
            for k in range(3):
                zz = max(0.4, float(tris[si, k, 2] + cam_dist))
                tpts.append((lcx + float(tris[si, k, 0]) / zz * focal, lcy + float(tris[si, k, 1]) / zz * focal))
            ld.polygon(tpts, fill=fcol, outline=fcol)

    # Vertical Glowing Scanline Laser Beam
    if scan_active:
        ld.line([(scan_x, sh * 0.14), (scan_x, sh * 0.86)], fill=(*C_VOLT, 235), width=int(4 * ss))
        ld.line([(scan_x, sh * 0.14), (scan_x, sh * 0.86)], fill=(*C_WHITE, 255), width=int(2 * ss))

    # Downsample 1.5x supersampled 3D sculpture for razor-smooth anti-aliased silhouettes
    layer_aa = layer.resize((lw, lh), RESAMPLE_BILINEAR)
    img.paste(layer_aa, ((WIDTH - lw) // 2, 0), layer_aa)

    # Foreground technical annotations
    draw = ImageDraw.Draw(img)
    f_mono = res.fonts.get("mono", 16)
    draw_tracked_text(
        draw, "MESH: TORUS_KNOT(2,3)  ·  SHADER: IRIDESCENT_FRESNEL  ·  WIREFRAME_SWEEP",
        cx, HEIGHT - 92, f_mono, C_ASH, tracking=2.2,
    )

    # TRANSITION 3 -> 4 (1.50s - 1.875s): Match-cut glowing core + radial ripple into Liquid Metaballs
    if exit_p > 0.05:
        core_r = 12.0 + 130.0 * ease_out_cubic(exit_p)
        safe_circle(draw, cx, cy, core_r * 1.45, outline=lerp_color(C_COBALT, C_VOLT, exit_p), width=4)
        safe_circle(draw, cx, cy, core_r, fill=lerp_color(C_COBALT, C_LILAC, exit_p))
        safe_circle(draw, cx - core_r * 0.28, cy - core_r * 0.28, core_r * 0.26, fill=C_WHITE)

    draw_studio_hud(draw, res.fonts, t, "03 // 3D ENGINE", dark_bg=True)
    return img


# =============================================================================
# SCENE 4 (5.625s - 7.500s): FLUID SHADER & CHROMATIC METABALL MORPH
# =============================================================================

def render_scene_4(t: float, local_t: float, res: Resources) -> Image.Image:
    pulse = beat_pulse(t, sharpness=7.5)
    burst = ease_out_expo(clamp01(local_t / 0.55))

    # 7 dynamic glossy liquid metaballs blooming smoothly out of the Scene 3 match-cut center!
    blobs = [
        (0.0,                                       0.0,                                        0.38 + 0.05 * pulse),
        (0.68 * burst * math.cos(local_t * 2.1),    0.46 * burst * math.sin(local_t * 2.7),     0.29 + 0.04 * pulse),
        (0.84 * burst * math.cos(local_t * -1.8 + 1.2), 0.52 * burst * math.sin(local_t * 2.2 + 0.5), 0.27),
        (1.05 * burst * math.sin(local_t * 1.6 + 2.4),  0.48 * burst * math.cos(local_t * 2.5 + 1.1), 0.26),
        (0.92 * burst * math.cos(local_t * 2.4 + 3.7),  0.58 * burst * math.sin(local_t * -1.9 + 2.0), 0.25),
        (1.18 * burst * math.sin(local_t * -2.2 + 4.8), 0.36 * burst * math.cos(local_t * 3.0 + 0.4), 0.22 + 0.03 * pulse),
        (0.55 * burst * math.cos(local_t * 3.1 + 5.3),  0.64 * burst * math.sin(local_t * 1.7 + 3.2), 0.24),
    ]

    gx, gy = res.fgx, res.fgy
    field = np.zeros((res.fluid_h, res.fluid_w), dtype=np.float32)
    df_dx = np.zeros_like(field)
    df_dy = np.zeros_like(field)

    for bx, by, br in blobs:
        dx = gx - np.float32(bx)
        dy = gy - np.float32(by)
        d2 = dx * dx + dy * dy + np.float32(0.0085)
        inv_d2 = np.float32(br * br) / d2
        field += inv_d2
        factor = np.float32(-2.0) * inv_d2 / d2
        df_dx += factor * dx
        df_dy += factor * dy

    # Smooth liquid boundary mask
    mask = np.clip((field - np.float32(0.95)) / np.float32(0.11), 0.0, 1.0)

    # Analytic 3D surface normals from scalar field gradient
    nx = -df_dx * np.float32(0.13)
    ny = -df_dy * np.float32(0.13)
    nz = np.full_like(field, 0.92)
    nlen = np.sqrt(nx * nx + ny * ny + nz * nz + np.float32(1e-6))
    nx /= nlen
    ny /= nlen
    nz /= nlen

    # Studio softbox + iridescent liquid chrome reflection
    h1x, h1y, h1z = -0.34, -0.38, 0.86
    h2x, h2y, h2z = 0.56, 0.28, 0.78
    spec1 = np.clip(nx * h1x + ny * h1y + nz * h1z, 0.0, 1.0) ** 24.0
    spec2 = np.clip(nx * h2x + ny * h2y + nz * h2z, 0.0, 1.0) ** 10.0
    fresnel = (np.float32(1.0) - np.clip(nz, 0.0, 1.0)) ** 2.2

    phase = nx * np.float32(2.6) + ny * np.float32(1.9) + field * np.float32(0.42) + np.float32(local_t * 1.6)
    s_a = np.float32(0.5) + np.float32(0.5) * np.cos(phase)
    s_b = np.float32(0.5) + np.float32(0.5) * np.sin(phase * np.float32(1.15) + np.float32(1.1))

    # Liquid surface RGB (strictly anchored in studio Cobalt / Lilac / Vermilion / Volt / Chrome)
    liq_r = 26.0 + 215.0 * s_b * (0.45 + 0.55 * fresnel) + 70.0 * s_a + 255.0 * spec1 * 1.15 + 165.0 * spec2
    liq_g = 32.0 + 115.0 * s_a + 135.0 * fresnel * s_a + 248.0 * spec1 * 1.12 + 220.0 * spec2 * 0.65
    liq_b = 75.0 + 185.0 * s_a + 140.0 * fresnel + 255.0 * spec1 * 1.15 + 95.0 * spec2

    # Outer dark space with glowing topographic field isolines & boundary aura
    iso = np.exp(-((np.sin(field * np.float32(15.0) - np.float32(local_t * 4.5))) ** 2) * np.float32(34.0))
    iso *= np.clip(field * np.float32(1.05), 0.0, 1.0) * (np.float32(1.0) - mask)
    aura = np.exp(-((field - np.float32(0.96)) ** 2) * np.float32(16.0)) * (np.float32(1.0) - mask * 0.7)

    bg_r = 9.0 + 48.0 * iso + 150.0 * aura * (0.5 + 0.5 * s_b)
    bg_g = 11.0 + 78.0 * iso + 65.0 * aura
    bg_b = 22.0 + 195.0 * iso + 210.0 * aura

    out_r = bg_r * (1.0 - mask) + liq_r * mask
    out_g = bg_g * (1.0 - mask) + liq_g * mask
    out_b = bg_b * (1.0 - mask) + liq_b * mask
    fluid_rgb = np.clip(np.stack([out_r, out_g, out_b], axis=-1), 0, 255).astype(np.uint8)

    img = Image.fromarray(fluid_rgb).resize((WIDTH, HEIGHT), RESAMPLE_BICUBIC)

    # DIFFERENCE-BLEND EDITORIAL TYPOGRAPHY over moving glossy liquid chrome!
    txt_mask = Image.new("L", (WIDTH, HEIGHT), 0)
    td = ImageDraw.Draw(txt_mask)
    f_fluid = res.fonts.get("bold", 184)
    lines = [("FLUID", -165, 0.14), ("SHADER", 15, 0.24), ("MOTION", 195, 0.34)]
    for word, y_off, delay in lines:
        wp = ease_out_expo(clamp01((local_t - delay) / 0.45))
        if wp > 0.01:
            # Clip each row inside its horizontal reveal band
            slot = Image.new("L", (WIDTH, 176), 0)
            sd = ImageDraw.Draw(slot)
            draw_tracked_text(
                sd, word, WIDTH * 0.5, 88.0 + lerp(160.0, 0.0, wp),
                f_fluid, 240, tracking=10.0,
            )
            txt_mask.paste(slot, (0, int(HEIGHT * 0.5 + y_off - 88)), slot)

    # Apply optical Difference blend: |255 - bg| where text is active
    base_np = np.asarray(img, dtype=np.float32)
    inv_np = 255.0 - base_np
    alpha = (np.asarray(txt_mask, dtype=np.float32) / 255.0)[..., None]
    blended = np.clip(base_np * (1.0 - alpha) + inv_np * alpha, 0, 255).astype(np.uint8)
    img = Image.fromarray(blended)
    draw = ImageDraw.Draw(img)

    # Minimal floating technical perimeter caption
    draw_tracked_text(
        draw, "SDF METABALL FIELD  ·  ANALYTIC NORMALS  ·  OPTICAL DIFFERENCE",
        WIDTH * 0.5, HEIGHT - 84, res.fonts.get("mono", 16), C_WHITE, tracking=2.6,
    )
    draw_studio_hud(draw, res.fonts, t, "04 // FLUID SHADER", dark_bg=True)

    # TRANSITION 4 -> 5 (1.44s - 1.875s): 3-Layer Diagonal Ribbon Slice into Dark UI
    if local_t > 1.44:
        ribbons = [
            (0.00, C_VOLT),
            (0.07, C_VERMILION),
            (0.14, C_DARK_UI),
        ]
        for r_del, r_col in ribbons:
            rp = ease_in_out_expo(clamp01((local_t - 1.44 - r_del) / 0.295))
            if rp > 0.001:
                edge = lerp(-HEIGHT * 0.6, WIDTH + HEIGHT * 0.85, rp)
                pts = [
                    (-100, -100),
                    (edge, -100),
                    (edge - HEIGHT * 0.65, HEIGHT + 100),
                    (-100, HEIGHT + 100),
                ]
                draw.polygon(pts, fill=r_col)

    return img


# =============================================================================
# SCENE 5 (7.500s - 9.375s): LIVE MOTION SYSTEMS & GRAPH EDITOR FLEX
# =============================================================================

def _draw_scene_5_core(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_DARK_UI)
    draw = ImageDraw.Draw(img)
    pulse = beat_pulse(t, sharpness=9.0)

    # Subtle UI grid dots
    for gx in range(72, WIDTH - 50, 36):
        for gy in range(68, HEIGHT - 50, 36):
            draw.point((gx, gy), fill=(28, 34, 48))

    # Animated Bezier curve morphing smoothly between 2 iconic motion presets!
    morph_u = ease_in_out_cubic(clamp01((local_t - 0.65) / 0.55))
    # Preset A: Expo-Snap (0.16, 1.00, 0.30, 1.00) -> Preset B: Dynamic Overshoot (0.22, 1.32, 0.36, 1.00)
    p1x = lerp(0.16, 0.24, morph_u)
    p1y = lerp(0.98, 1.34, morph_u)
    p2x = lerp(0.28, 0.42, morph_u)
    p2y = lerp(1.00, 0.96, morph_u)

    # Live playhead sweeps once per 2 beats (0.9375s) so viewer sees 2 full physics cycles!
    cycle_u = (local_t / (2.0 * BEAT)) % 1.0
    curve_y, curve_vel = eval_css_bezier(cycle_u, p1x, p1y, p2x, p2y)

    p_top = ease_out_expo(clamp01(local_t / 0.32))
    p_left = ease_out_expo(clamp01((local_t - 0.05) / 0.38))
    p_right = ease_out_expo(clamp01((local_t - 0.11) / 0.38))
    p_bot = ease_out_expo(clamp01((local_t - 0.16) / 0.38))

    f_mono = res.fonts.get("mono", 16)
    f_mono_b = res.fonts.get("mono", 20)
    f_bold = res.fonts.get("bold", 24)

    # --- TOP STUDIO TOOLBAR (y: 68..122) ---
    ty_off = lerp(-40.0, 0.0, p_top)
    safe_rounded_rect(draw, 72, 68 + ty_off, 1848, 122 + ty_off, 12, fill=C_SLATE, outline=C_BORDER, width=2)
    for i, c in enumerate((C_VERMILION, C_VOLT, C_EMERALD)):
        safe_circle(draw, 102 + i * 24, 95 + ty_off, 6, fill=c)
    draw_tracked_text(
        draw, "MOTION_SYSTEMS_ENGINE  //  LIVE BEZIER GRAPH",
        192, 95 + ty_off, f_mono, C_WHITE, tracking=2.0, align="left",
    )
    draw_pill(
        draw, 1730, 95 + ty_off, 196, 32,
        f"CUBIC ({p1x:.2f}, {p1y:.2f})", res.fonts.get("mono", 14),
        C_COBALT, C_WHITE, tracking=1.0,
    )

    # --- LEFT PANEL: LIVE PHYSICS STAGE (72..1040, 142..710) ---
    lx0, ly0, lx1, ly1 = 72, 142 + lerp(45.0, 0.0, p_left), 1040, 710 + lerp(45.0, 0.0, p_left)
    safe_rounded_rect(draw, lx0, ly0, lx1, ly1, 18, fill=(17, 21, 31), outline=C_BORDER, width=2)
    draw_tracked_text(draw, "01 // LIVE VIEWPORT (BOUND TO GRAPH)", lx0 + 26, ly0 + 28, f_mono, C_ASH, tracking=1.8, align="left")

    # Subtle radar rings in viewport center
    vcx, vcy = (lx0 + lx1) * 0.5, (ly0 + ly1) * 0.5 + 24
    for rr in (90, 165, 240):
        safe_circle(draw, vcx, vcy, rr, outline=(32, 38, 56), width=1)

    # S-curve motion path across the live viewport
    path_x0, path_x1 = lx0 + 130, lx1 - 130
    path_pts = []
    for k in range(61):
        u = k / 60.0
        px = lerp(path_x0, path_x1, u)
        py = vcy - math.sin(u * math.pi * 2.0) * 105.0
        path_pts.append((px, py))
    # Dashed path rendering
    for k in range(0, len(path_pts) - 1, 2):
        draw.line([path_pts[k], path_pts[k + 1]], fill=(68, 82, 120), width=2)
    # Path endpoint anchors
    for px, py in (path_pts[0], path_pts[-1]):
        safe_circle(draw, px, py, 8, fill=C_DARK_UI, outline=C_VOLT, width=3)

    # Draw 6 fading onion-skin motion trails behind the hero object!
    for ghost in range(6, 0, -1):
        gu = (cycle_u - ghost * 0.028) % 1.0
        if gu > cycle_u:
            continue
        gy_val, _ = eval_css_bezier(gu, p1x, p1y, p2x, p2y)
        gx_pos = lerp(path_x0, path_x1, gy_val)
        gy_pos = vcy - math.sin(gy_val * math.pi * 2.0) * 105.0
        fade = (1.0 - ghost / 7.0) * 0.55
        gcol = lerp_color((17, 21, 31), C_COBALT, fade)
        draw_regular_polygon(draw, gx_pos, gy_pos, 34.0 * (0.72 + 0.04 * (6 - ghost)), 4, gy_val * math.pi * 1.5, outline=gcol, width=2)

    # Hero kinetic diamond/capsule driven directly by curve_y & curve_vel!
    hx = lerp(path_x0, path_x1, curve_y)
    hy = vcy - math.sin(curve_y * math.pi * 2.0) * 105.0
    stretch = 1.0 + min(0.38, abs(curve_vel) * 0.09)
    h_ang = curve_y * math.pi * 1.5
    safe_circle(draw, hx, hy, 48.0 + 6.0 * pulse, outline=lerp_color(C_DARK_UI, C_VERMILION, 0.55), width=2)
    draw_regular_polygon(draw, hx, hy, 38.0 * stretch, 4, h_ang, fill=C_VERMILION, outline=C_WHITE, width=3)
    safe_circle(draw, hx, hy, 10.0, fill=C_VOLT)

    # Micro-UI Widgets inside top-right of Live Viewport (Toggle Switch + Radial Gauge)
    # Animated Spring Toggle Switch
    tog_on = ease_out_back(clamp01((local_t - 0.35) / 0.40), s=1.4)
    tx0, ty0 = lx1 - 240, ly0 + 18
    t_bg = lerp_color(C_BORDER, C_EMERALD, clamp01(tog_on))
    safe_rounded_rect(draw, tx0, ty0, tx0 + 78, ty0 + 36, 18, fill=t_bg)
    safe_circle(draw, tx0 + 18 + 42 * clamp01(tog_on), ty0 + 18, 13, fill=C_WHITE)
    # Radial Progress Ring
    rcx, rcy = lx1 - 76, ly0 + 52
    rad_p = ease_out_expo(clamp01((local_t - 0.18) / 1.15))
    safe_circle(draw, rcx, rcy, 32, outline=C_BORDER, width=5)
    safe_arc(draw, rcx, rcy, 32, -90, -90 + 360 * rad_p, C_VOLT, width=5)
    draw_tracked_text(draw, f"{int(rad_p * 100)}%", rcx, rcy, res.fonts.get("mono", 14), C_WHITE, tracking=0.5)

    # --- RIGHT PANEL: LIVE BEZIER GRAPH EDITOR (1062..1848, 142..710) ---
    rx0, ry0, rx1, ry1 = 1062, 142 + lerp(45.0, 0.0, p_right), 1848, 710 + lerp(45.0, 0.0, p_right)
    safe_rounded_rect(draw, rx0, ry0, rx1, ry1, 18, fill=(17, 21, 31), outline=C_BORDER, width=2)
    draw_tracked_text(draw, "02 // SPEED & VALUE GRAPH", rx0 + 26, ry0 + 28, f_mono, C_ASH, tracking=1.8, align="left")
    draw_tracked_text(
        draw, f"VEL {int(abs(curve_vel) * 1240):04d} PX/S",
        rx1 - 26, ry0 + 28, f_mono, C_VOLT, tracking=1.5, align="right",
    )

    # Graph plot coordinate box (leaves room above y=1.0 for overshoot!)
    gx0, gy0, gx1, gy1 = rx0 + 72, ry0 + 130, rx1 - 64, ry1 - 72
    gw, gh = gx1 - gx0, gy1 - gy0

    def g_pt(ux: float, uy: float) -> Tuple[float, float]:
        return (gx0 + ux * gw, gy1 - uy * gh)

    # Coordinate grid lines
    for i in range(5):
        f_i = i / 4.0
        px = gx0 + f_i * gw
        py = gy1 - f_i * gh
        draw.line([(px, gy0 - 52), (px, gy1)], fill=(30, 36, 52), width=1)
        draw.line([(gx0, py), (gx1, py)], fill=(30, 36, 52), width=1)
    # Bold 0..1 axes
    draw.line([(gx0, gy1), (gx1, gy1)], fill=C_ASH, width=2)
    draw.line([(gx0, gy0 - 52), (gx0, gy1)], fill=C_ASH, width=2)
    draw_tracked_text(draw, "1.0", gx0 - 16, gy0, res.fonts.get("mono", 13), C_ASH, align="right")
    draw_tracked_text(draw, "0.0", gx0 - 16, gy1, res.fonts.get("mono", 13), C_ASH, align="right")

    # Bezier tangent handle lines
    hp0 = g_pt(0.0, 0.0)
    hp1 = g_pt(p1x, p1y)
    hp2 = g_pt(p2x, p2y)
    hp3 = g_pt(1.0, 1.0)
    draw.line([hp0, hp1], fill=C_VERMILION, width=3)
    draw.line([hp3, hp2], fill=C_VOLT, width=3)

    # Plot Cubic Bezier curve smoothly with 64 samples
    b_pts = [g_pt(*cubic_bezier_xy(k / 64.0, p1x, p1y, p2x, p2y)) for k in range(65)]
    draw.line(b_pts, fill=C_COBALT, width=10, joint="curve")
    draw.line(b_pts, fill=C_WHITE, width=4, joint="curve")

    # Glowing Handle Knobs
    safe_circle(draw, hp1[0], hp1[1], 11, fill=C_VERMILION, outline=C_WHITE, width=3)
    safe_circle(draw, hp2[0], hp2[1], 11, fill=C_VOLT, outline=C_OBSIDIAN, width=3)
    safe_circle(draw, hp0[0], hp0[1], 7, fill=C_WHITE)
    safe_circle(draw, hp3[0], hp3[1], 7, fill=C_WHITE)

    # Live playhead sweeping across Graph Editor + glowing reticle riding on curve!
    play_x = gx0 + cycle_u * gw
    play_y = gy1 - curve_y * gh
    draw.line([(play_x, gy0 - 52), (play_x, gy1)], fill=C_VERMILION, width=2)
    safe_circle(draw, play_x, play_y, 14 + 4 * pulse, outline=C_VOLT, width=3)
    safe_circle(draw, play_x, play_y, 7, fill=C_WHITE)

    # --- BOTTOM LEFT: MULTI-TRACK KEYFRAME TIMELINE (72..1310, 732..1012) ---
    bx0, by0, bx1, by1 = 72, 732 + lerp(55.0, 0.0, p_bot), 1310, 1012 + lerp(55.0, 0.0, p_bot)
    safe_rounded_rect(draw, bx0, by0, bx1, by1, 18, fill=(17, 21, 31), outline=C_BORDER, width=2)
    draw_tracked_text(draw, "03 // KEYFRAME TIMELINE", bx0 + 26, by0 + 26, f_mono, C_ASH, tracking=1.8, align="left")

    tl_x0, tl_x1 = bx0 + 200, bx1 - 36
    tl_play_x = lerp(tl_x0, tl_x1, cycle_u)
    tracks = [
        ("POSITION", C_VERMILION, [0.04, 0.25, 0.50, 0.78, 0.96]),
        ("ROTATION", C_COBALT,    [0.08, 0.36, 0.62, 0.92]),
        ("SCALE",    C_VOLT,      [0.04, 0.42, 0.55, 0.84, 0.96]),
        ("SHADER",   C_LILAC,     [0.12, 0.30, 0.68, 0.88]),
    ]
    for ti, (tname, tcol, kfs) in enumerate(tracks):
        ty = by0 + 78 + ti * 52
        draw_tracked_text(draw, tname, bx0 + 28, ty, res.fonts.get("mono", 15), C_WHITE, tracking=1.6, align="left")
        safe_rounded_rect(draw, tl_x0, ty - 14, tl_x1, ty + 14, 7, fill=(24, 30, 44))
        # Colored active span bar
        sx0 = lerp(tl_x0, tl_x1, kfs[0])
        sx1 = lerp(tl_x0, tl_x1, kfs[-1])
        safe_rounded_rect(draw, sx0, ty - 7, sx1, ty + 7, 4, fill=lerp_color((24, 30, 44), tcol, 0.45))
        # Diamond keyframes flaring bright when playhead crosses!
        for ku in kfs:
            kx = lerp(tl_x0, tl_x1, ku)
            hit = math.exp(-((cycle_u - ku) ** 2) * 320.0)
            ks = 9.0 + 5.5 * hit
            kcol = lerp_color(tcol, C_WHITE, hit)
            draw.polygon([(kx, ty - ks), (kx + ks, ty), (kx, ty + ks), (kx - ks, ty)], fill=kcol)
            if hit > 0.3:
                safe_circle(draw, kx, ty, 16.0 + 10.0 * (1.0 - hit), outline=kcol, width=2)

    draw.line([(tl_play_x, by0 + 48), (tl_play_x, by1 - 18)], fill=C_VERMILION, width=3)
    draw.polygon([(tl_play_x - 8, by0 + 42), (tl_play_x + 8, by0 + 42), (tl_play_x, by0 + 54)], fill=C_VERMILION)

    # --- BOTTOM RIGHT: LIVE 128-BPM AUDIO SPECTRUM (1332..1848, 732..1012) ---
    ex0, ey0, ex1, ey1 = 1332, 732 + lerp(55.0, 0.0, p_bot), 1848, 1012 + lerp(55.0, 0.0, p_bot)
    safe_rounded_rect(draw, ex0, ey0, ex1, ey1, 18, fill=(17, 21, 31), outline=C_BORDER, width=2)
    draw_tracked_text(draw, "04 // AUDIO REACTIVE", ex0 + 24, ey0 + 26, f_mono, C_ASH, tracking=1.8, align="left")
    draw_tracked_text(draw, "48KHZ", ex1 - 24, ey0 + 26, f_mono, C_EMERALD, tracking=1.5, align="right")

    n_bars = 20
    bar_area_w = (ex1 - ex0) - 52
    bar_step = bar_area_w / n_bars
    base_y = ey1 - 28
    max_h = 178.0
    sub_pulse = beat_pulse(t, sharpness=7.0, subdiv=2.0)
    for bi in range(n_bars):
        norm = bi / (n_bars - 1)
        # Bass bars react to kick, mid/high bars dance to 16th-note arpeggio
        bass_w = math.exp(-norm * 3.2) * pulse * 0.95
        arp_w = (0.35 + 0.65 * abs(math.sin(t * 14.0 + bi * 0.65))) * (0.45 + 0.55 * sub_pulse) * (1.0 - norm * 0.35)
        h = clamp01(0.14 + bass_w + arp_w * 0.62) * max_h
        bx = ex0 + 26 + bi * bar_step
        bcol = lerp_color(C_COBALT, C_VOLT if norm > 0.55 else C_VERMILION, norm)
        safe_rounded_rect(draw, bx + 2, base_y - h, bx + bar_step - 4, base_y, 4, fill=bcol)
        # Peak hold cap
        cap_y = base_y - min(max_h + 6, h + 12)
        safe_rect(draw, bx + 2, cap_y, bx + bar_step - 4, cap_y + 3, fill=C_WHITE)

    draw_studio_hud(draw, res.fonts, t, "05 // MOTION SYSTEMS", dark_bg=True)
    return img


def render_scene_5(t: float, local_t: float, res: Resources) -> Image.Image:
    base = _draw_scene_5_core(t, local_t, res)
    # TRANSITION 5 -> 6 (1.56s - 1.875s): High-Velocity Horizontal Whip-Pan Smear!
    if local_t > 1.56:
        wp = ease_in_expo(clamp01((local_t - 1.56) / 0.315))
        arr = np.asarray(base, dtype=np.float32)
        shift_total = int(wp * WIDTH * 0.95)
        accum = np.zeros_like(arr)
        taps = 6
        for k in range(taps):
            s = min(WIDTH - 1, max(0, shift_total - k * int(22 + 55 * wp)))
            if s == 0:
                accum += arr
            else:
                shifted = np.full_like(arr, 9.0)
                shifted[:, :-s, :] = arr[:, s:, :]
                accum += shifted
        accum /= float(taps)
        # Speed streak lines streaking across dark void
        img = Image.fromarray(np.clip(accum, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(img)
        for i in range(14):
            sy = 65 + i * 74
            sx = WIDTH - int(wp * 1600) + (i * 197) % 450
            col = C_VOLT if i % 3 == 0 else (C_COBALT if i % 3 == 1 else C_VERMILION)
            d.line([(sx, sy), (sx + 480 * wp, sy)], fill=col, width=4 if i % 2 == 0 else 2)
        return img
    return base


# =============================================================================
# SCENE 6 (9.375s - 11.250s): HYPER-CUT 4-BEAT SIZZLE MONTAGE
# =============================================================================

def render_scene_6(t: float, local_t: float, res: Resources) -> Image.Image:
    beat_idx = min(3, int(local_t / BEAT))
    bt = local_t - beat_idx * BEAT
    bu = clamp01(bt / BEAT)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # --- BEAT 20: KINETIC PERSPECTIVE TUNNEL ("SPEED") ---
    if beat_idx == 0:
        img = Image.new("RGB", (WIDTH, HEIGHT), C_OBSIDIAN)
        draw = ImageDraw.Draw(img)
        # Expanding infinite geometric tunnel frames flying toward camera
        for k in range(18, 0, -1):
            z = (k - (bu * 4.8)) % 18.0 + 0.18
            scale = 2600.0 / (z * 1.45)
            ang = z * 0.16 + bu * 0.75
            col = C_VOLT if k % 4 == 0 else (C_COBALT if k % 2 == 0 else C_WHITE)
            fade = clamp01(1.35 - z / 15.0)
            draw_regular_polygon(
                draw, cx, cy, scale, 4, ang + math.pi * 0.25,
                outline=lerp_color(C_OBSIDIAN, col, fade), width=max(1, int(8 * fade)),
            )
        # Punch-zoom bold kinetic word
        sz = int(lerp(290, 210, ease_out_back(bu, s=1.4)))
        draw_tracked_text(draw, "SPEED", cx, cy, res.fonts.get("bold", sz), C_WHITE, tracking=8.0)
        draw_tracked_text(
            draw, "SPEED", cx + 6 * (1.0 - bu), cy - 4 * (1.0 - bu),
            res.fonts.get("bold", sz), (0, 0, 0, 0) if False else C_VOLT,
            tracking=8.0,
        )
        draw_tracked_text(draw, "SPEED", cx, cy, res.fonts.get("bold", sz), C_OBSIDIAN, tracking=8.0, stroke_width=5, stroke_fill=C_WHITE)
        return img

    # --- BEAT 21: BRUTALIST VERMILION TYPOGRAPHIC FLASH ("PRECISION") ---
    if beat_idx == 1:
        img = Image.new("RGB", (WIDTH, HEIGHT), C_VERMILION)
        draw = ImageDraw.Draw(img)
        f_huge = res.fonts.get("bold", 180)
        # 5 counter-sliding rows of giant repeating brutalist typography
        for r in range(5):
            ry = 110 + r * 215
            direction = 1 if r % 2 == 0 else -1
            slide = direction * lerp(-240.0, 240.0, ease_out_cubic(bu))
            txt = "PRECISION  ·  PRECISION  ·  PRECISION"
            is_center = r == 2
            if is_center:
                safe_rect(draw, 0, ry - 98, WIDTH, ry + 98, fill=C_OBSIDIAN)
                draw_tracked_text(draw, txt, cx + slide * 0.35, ry, f_huge, C_VOLT, tracking=-2.0)
            else:
                draw_tracked_text(
                    draw, txt, cx + slide, ry, f_huge,
                    C_OBSIDIAN if r % 2 == 0 else C_CREAM, tracking=-2.0,
                )
        # Center vertical editorial crop frame
        box_w = lerp(520, 960, ease_out_expo(bu))
        safe_rect(draw, cx - box_w * 0.5, 190, cx + box_w * 0.5, HEIGHT - 190, outline=C_WHITE, width=5)
        return img

    # --- BEAT 22: 3D WIREFRAME GYROSCOPE ON SWISS CREAM ("CRAFT") ---
    if beat_idx == 2:
        img = Image.new("RGB", (WIDTH, HEIGHT), C_CREAM)
        draw = ImageDraw.Draw(img)
        # Clean studio grid crosshairs
        draw.line([(cx, 0), (cx, HEIGHT)], fill=(215, 210, 200), width=2)
        draw.line([(0, cy), (WIDTH, cy)], fill=(215, 210, 200), width=2)

        # True 3D projected latitude/longitude wireframe globe + 3 solid orbiting gyroscope rings!
        R = rot_matrix(0.5 + bu * 1.4, bu * 2.2, 0.35)
        rad = lerp(240.0, 340.0, ease_out_back(bu, s=1.4))
        # Longitude rings
        for lon in range(8):
            phi = lon * math.pi / 8.0
            pts = []
            for k in range(49):
                th = k * 2.0 * math.pi / 48.0
                v = np.array([math.sin(th) * math.cos(phi), math.cos(th), math.sin(th) * math.sin(phi)]) @ R.T
                z = max(0.5, 4.2 + v[2])
                pts.append((cx + v[0] * rad * 3.8 / z, cy + v[1] * rad * 3.8 / z))
            draw.line(pts, fill=C_OBSIDIAN, width=2)
        # Latitude rings
        for lat_deg in (-55, -28, 0, 28, 55):
            lat = math.radians(lat_deg)
            pts = []
            for k in range(49):
                phi = k * 2.0 * math.pi / 48.0
                v = np.array([math.cos(lat) * math.cos(phi), math.sin(lat), math.cos(lat) * math.sin(phi)]) @ R.T
                z = max(0.5, 4.2 + v[2])
                pts.append((cx + v[0] * rad * 3.8 / z, cy + v[1] * rad * 3.8 / z))
            draw.line(pts, fill=C_COBALT if lat_deg == 0 else (120, 125, 140), width=4 if lat_deg == 0 else 2)

        # Two bold tilting orbital rings (Vermilion & Cobalt)
        for r_idx, (r_col, rx_a, ry_a, scale_r) in enumerate((
            (C_VERMILION, bu * 3.1, 0.8, 1.30),
            (C_COBALT, -bu * 2.6 + 1.2, -0.7, 1.48),
        )):
            Rr = rot_matrix(rx_a, ry_a, bu * 1.5)
            pts = []
            for k in range(65):
                a = k * 2.0 * math.pi / 64.0
                v = np.array([math.cos(a), math.sin(a), 0.0]) @ Rr.T
                z = max(0.5, 4.2 + v[2])
                pts.append((cx + v[0] * rad * scale_r * 3.8 / z, cy + v[1] * rad * scale_r * 3.8 / z))
            draw.line(pts, fill=r_col, width=8, joint="curve")

        draw_pill(draw, cx, cy, 430, 114, "CRAFT", res.fonts.get("bold", 78), C_OBSIDIAN, C_VOLT, tracking=10.0)
        return img

    # --- BEAT 23: WAVEFORM RIBBON EXPLOSION + IMPLOSION INTO SCENE 7 ("IMPACT") ---
    img = Image.new("RGB", (WIDTH, HEIGHT), C_OBSIDIAN)
    draw = ImageDraw.Draw(img)

    # Implosion factor on final 35% of Beat 23 (anticipation into Scene 7 explosion!)
    implode = ease_in_expo(clamp01((bu - 0.62) / 0.38))
    amp_scale = (1.0 - implode) * (0.75 + 0.45 * math.sin(bu * math.pi))

    # Multi-layered neon harmonic interference waves
    wave_specs = [
        (C_COBALT,    2.2, 0.0,  220, 7),
        (C_VERMILION, 3.1, 1.4,  180, 6),
        (C_VOLT,      4.4, 2.7,  140, 5),
        (C_WHITE,     5.8, 4.1,   95, 3),
        (C_LILAC,     1.7, 5.2,  250, 4),
    ]
    for wcol, freq, ph, amp, wid in wave_specs:
        pts = []
        for k in range(97):
            u = k / 96.0
            px = lerp(0.0, float(WIDTH), u)
            env = math.sin(u * math.pi)
            py = cy + math.sin(u * math.pi * freq + bu * 9.0 + ph) * amp * env * amp_scale
            # Pull toward center during implosion
            px = lerp(px, cx, implode * 0.92)
            py = lerp(py, cy, implode * 0.92)
            pts.append((px, py))
        draw.line(pts, fill=wcol, width=wid, joint="curve")

    # Starburst radial needles
    for k in range(24):
        a = k * (2.0 * math.pi / 24.0) + bu * 0.9
        r0 = lerp(180.0, 8.0, implode)
        r1 = lerp(740.0, 26.0, implode)
        col = C_VOLT if k % 3 == 0 else (C_VERMILION if k % 3 == 1 else C_COBALT)
        draw.line(
            [(cx + math.cos(a) * r0, cy + math.sin(a) * r0),
             (cx + math.cos(a) * r1, cy + math.sin(a) * r1)],
            fill=col, width=3 if k % 2 == 0 else 1,
        )

    if implode < 0.85:
        sz = max(24, int(200 * (1.0 - implode * 0.88)))
        draw_tracked_text(draw, "IMPACT", cx, cy, res.fonts.get("bold", sz), C_WHITE, tracking=10.0)

    # Hot singularity core glowing right before Scene 7 detonation!
    if implode > 0.25:
        cr = 12.0 + 48.0 * implode
        safe_circle(draw, cx, cy, cr * 1.6, fill=C_VOLT)
        safe_circle(draw, cx, cy, cr, fill=C_WHITE)

    return img


# =============================================================================
# SCENE 7 (11.250s - 13.125s): CLIMAX ORBITAL VORTEX -> MONOGRAM CONVERGENCE
# =============================================================================

def render_scene_7(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_OBSIDIAN)
    draw = ImageDraw.Draw(img)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5
    pulse = beat_pulse(t, sharpness=7.5)

    # Two phases:
    # Phase A (0.00 - 1.05s): Explosive 3D ribbon & particle vortex expansion
    # Phase B (1.05 - 1.875s): Rapid magnetic convergence forging the Signature Monogram!
    explode_p = ease_out_expo(clamp01(local_t / 0.52))
    converge_p = ease_in_out_expo(clamp01((local_t - 0.98) / 0.72))
    radius_env = explode_p * lerp(1.0, 0.14, converge_p)

    # Opening shockwave blast from Beat 23 singularity
    if local_t < 0.55:
        sw = ease_out_expo(local_t / 0.55)
        safe_circle(draw, cx, cy, 30 + sw * 980, outline=lerp_color(C_WHITE, C_OBSIDIAN, sw), width=max(1, int(14 * (1 - sw))))
        safe_circle(draw, cx, cy, 15 + sw * 760, outline=lerp_color(C_VOLT, C_OBSIDIAN, sw), width=max(1, int(8 * (1 - sw))))

    # 12 Sweeping 3D Helical Energy Ribbons in perspective space
    n_ribbons = 12
    ribbon_cols = [C_VERMILION, C_COBALT, C_VOLT, C_LILAC, C_CYAN, C_WHITE]
    cam_z = 4.6
    focal = 1080.0
    R = rot_matrix(0.38 + local_t * 0.55, local_t * 1.15, local_t * 0.45)

    for ri in range(n_ribbons):
        base_ang = ri * (2.0 * math.pi / n_ribbons)
        rcol = ribbon_cols[ri % len(ribbon_cols)]
        segs = 32
        prev_pt = None
        for s in range(segs):
            u = s / (segs - 1)  # 0 = tail, 1 = bright leading head
            age = local_t * 2.75 - (1.0 - u) * 0.65
            spiral_r = (0.35 + 1.65 * (0.4 + 0.6 * math.sin(u * math.pi))) * radius_env
            ang = base_ang + age * (2.6 + 1.6 * converge_p) + u * 2.2
            z_off = math.sin(ang * 0.7 + ri) * 1.15 * radius_env
            v = np.array([math.cos(ang) * spiral_r, math.sin(ang) * spiral_r, z_off]) @ R.T
            zz = max(0.6, float(v[2] + cam_z))
            px = cx + float(v[0]) / zz * focal
            py = cy + float(v[1]) / zz * focal
            if prev_pt is not None:
                w = max(1, int((2.0 + 11.0 * (u ** 1.4)) * (3.2 / zz)))
                fade = clamp01(u * 1.2) * (1.0 - 0.35 * converge_p)
                scol = lerp_color(C_OBSIDIAN, C_WHITE if u > 0.88 else rcol, fade)
                draw.line([prev_pt, (px, py)], fill=scol, width=w)
            prev_pt = (px, py)

    # 170 3D Projected Orbital Particles
    p_ang = res.p_ang + local_t * res.p_spd * (1.0 + 1.4 * converge_p)
    p_rad = res.p_rad * (0.25 + 1.45 * radius_env)
    px3 = np.cos(p_ang) * p_rad
    py3 = np.sin(p_ang) * p_rad
    pz3 = res.p_z * radius_env * 1.4
    pts3 = np.stack([px3, py3, pz3], axis=-1) @ R.T
    z_all = np.maximum(0.6, pts3[:, 2] + cam_z)
    sx = cx + (pts3[:, 0] / z_all) * focal
    sy = cy + (pts3[:, 1] / z_all) * focal
    order = np.argsort(-z_all)
    for idx in order.tolist():
        zz = float(z_all[idx])
        pr = float(res.p_size[idx]) * (3.6 / zz) * (0.5 + 0.6 * explode_p)
        if pr < 0.8:
            continue
        pcol = res.p_colors[idx]
        fade = clamp01((5.8 - zz) / 3.2)
        safe_circle(draw, float(sx[idx]), float(sy[idx]), pr, fill=lerp_color(C_OBSIDIAN, pcol, fade))

    # Floating Orbital Capability Callouts (visible during Vortex Peak, vanishing cleanly on convergence)
    tag_alpha = ease_out_cubic(clamp01((local_t - 0.14) / 0.28)) * (1.0 - ease_in_cubic(clamp01((local_t - 0.88) / 0.34)))
    if tag_alpha > 0.02:
        f_tag = res.fonts.get("bold", 30)
        tags = [
            ("BRAND MOTION", -520, -250, C_WHITE),
            ("3D & SHADERS",  510, -210, C_VOLT),
            ("UI SYSTEMS",   -490,  255, C_CYAN),
            ("ART DIRECTION", 500,  230, C_VERMILION),
        ]
        for label, ox, oy, col in tags:
            drift = math.sin(local_t * 3.5 + ox * 0.01) * 14.0
            px = cx + ox * (0.6 + 0.4 * explode_p) * (1.0 - 0.45 * converge_p)
            py = cy + oy * (0.6 + 0.4 * explode_p) * (1.0 - 0.45 * converge_p) + drift
            c_txt = lerp_color(C_OBSIDIAN, col, tag_alpha)
            c_bg = lerp_color(C_OBSIDIAN, C_SLATE, tag_alpha * 0.85)
            draw_pill(draw, px, py, 290, 52, label, f_tag, c_bg, c_txt, outline_color=c_txt, outline_width=2, tracking=2.0)

    # Signature Geometric Monogram forging inside the converging vortex!
    forge_p = clamp01((local_t - 0.96) / 0.66)
    if forge_p > 0.01:
        # Energy halo behind the monogram
        halo_r = (140.0 + 45.0 * pulse) * ease_out_expo(forge_p)
        safe_circle(draw, cx, cy, halo_r, outline=lerp_color(C_COBALT, C_VOLT, forge_p), width=3)
        draw_monogram(
            img, cx, cy,
            scale=lerp(0.55, 1.05, ease_out_back(forge_p, s=1.35)),
            spin_deg=lerp(-140.0, 0.0, ease_out_expo(forge_p)),
            build_p=forge_p,
            dark_bg=True,
        )

    draw_studio_hud(draw, res.fonts, t, "07 // CONVERGENCE", dark_bg=True, alpha_scale=1.0 - clamp01((local_t - 1.55) / 0.25))

    # TRANSITION 7 -> 8 (1.60s - 1.875s): Clean Radial Studio Cream Flash-Iris locking around the Monogram!
    if local_t > 1.60:
        fp = ease_in_out_expo(clamp01((local_t - 1.60) / 0.275))
        max_r = math.hypot(cx, cy) + 30.0
        safe_circle(draw, cx, cy, fp * max_r, fill=C_CREAM)
        # Keep the forged Monogram locked on top at exact center (match-cut to Scene 8!)
        draw_monogram(img, cx, cy, scale=1.05, spin_deg=0.0, build_p=1.0, dark_bg=False)

    return img


# =============================================================================
# SCENE 8 (13.125s - 15.000s): STUDIO END-CARD & RÉSUMÉ SIGN-OFF
# =============================================================================

def render_scene_8(t: float, local_t: float, res: Resources) -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), C_CREAM)
    draw = ImageDraw.Draw(img)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.5

    # Delicate architectural Swiss gallery dot grid
    for gx in range(84, WIDTH - 60, 56):
        for gy in range(72, HEIGHT - 60, 56):
            draw.point((gx, gy), fill=(216, 212, 202))

    # Crisp studio perimeter hairline frame expanding smoothly
    frame_p = ease_out_expo(clamp01(local_t / 0.55))
    safe_rounded_rect(
        draw, 54, 46, WIDTH - 54, HEIGHT - 46, 20,
        outline=lerp_color(C_CREAM, (200, 195, 184), frame_p), width=2,
    )

    # Residual expanding shockwave ring dissolving outward from the Beat 28 impact
    if local_t < 0.65:
        sw = ease_out_expo(local_t / 0.65)
        safe_circle(
            draw, cx, cy, 130.0 + sw * 960.0,
            outline=lerp_color(C_VERMILION, C_CREAM, sw),
            width=max(1, int(8 * (1.0 - sw))),
        )

    # Signature Monogram smoothly glides from exact match-cut center (540) to lockup (305)!
    move_p = ease_out_expo(clamp01(local_t / 0.62))
    mono_y = lerp(cy, 302.0, move_p)
    mono_s = lerp(1.05, 0.96, move_p) + 0.012 * math.sin(local_t * 3.2)
    draw_monogram(
        img, cx, mono_y,
        scale=mono_s,
        spin_deg=local_t * 16.0,  # subtle alive luxury rotation
        build_p=1.0,
        dark_bg=False,
    )

    # Primary Display Headline: "MOTION REEL" + Vermilion "2026" Pill Badge
    f_title = res.fonts.get("bold", 128)
    f_yr = res.fonts.get("bold", 48)
    h_p = ease_out_expo(clamp01((local_t - 0.14) / 0.54))
    badge_p = ease_out_back(clamp01((local_t - 0.30) / 0.48), s=1.45)

    title_w, _, _ = measure_tracked_text(draw, "MOTION REEL", f_title, tracking=-3.0)
    badge_w = 186.0
    gap = 28.0
    total_lockup_w = title_w + gap + badge_w
    title_x = cx - total_lockup_w * 0.5
    title_y = 532.0

    draw_masked_text(
        img, "MOTION REEL",
        box=(title_x - 20, title_y - 84, title_x + title_w + 20, title_y + 84),
        dx=0.0, dy=lerp(140.0, 0.0, h_p),
        font=f_title, fill=C_OBSIDIAN, tracking=-3.0, align="left",
    )

    if badge_p > 0.01:
        bcx = title_x + title_w + gap + badge_w * 0.5
        draw_pill(
            draw, bcx, title_y + 4.0, badge_w * badge_p, 84.0 * badge_p,
            "2026", f_yr, C_VERMILION, C_WHITE, tracking=2.0,
        )

    # Expanding center-out hairline rule
    rule_p = ease_out_expo(clamp01((local_t - 0.34) / 0.52))
    if rule_p > 0.01:
        half_r = 560.0 * rule_p
        draw.line([(cx - half_r, 628), (cx + half_r, 628)], fill=C_OBSIDIAN, width=2)
        safe_circle(draw, cx - half_r, 628, 4, fill=C_VERMILION)
        safe_circle(draw, cx + half_r, 628, 4, fill=C_COBALT)

    # Wide-tracked résumé discipline subtitle
    sub_p = ease_out_expo(clamp01((local_t - 0.42) / 0.48))
    if sub_p > 0.01:
        draw_masked_text(
            img, "ART DIRECTION  ·  KINETIC TYPE  ·  3D & SHADERS  ·  MOTION SYSTEMS",
            box=(160, 654, WIDTH - 160, 712),
            dx=0.0, dy=lerp(56.0, 0.0, sub_p),
            font=res.fonts.get("mono", 22), fill=(52, 56, 68), tracking=4.2,
        )

    # Staggered Capability Pills
    pills = [
        ("BRAND MOTION",   -340, C_OBSIDIAN, C_CREAM,   None,       0.52),
        ("PROCEDURAL 3D",     0, C_COBALT,   C_WHITE,   None,       0.60),
        ("UI & SYSTEMS",    340, C_CREAM,    C_OBSIDIAN, C_OBSIDIAN, 0.68),
    ]
    f_pill = res.fonts.get("mono", 18)
    for label, ox, bg_c, fg_c, out_c, p_del in pills:
        pp = ease_out_back(clamp01((local_t - p_del) / 0.44), s=1.35)
        if pp > 0.01:
            py = 776.0 + lerp(48.0, 0.0, clamp01((local_t - p_del) / 0.38))
            draw_pill(
                draw, cx + ox, py, 290.0 * pp, 54.0 * pp,
                label, f_pill, bg_c, fg_c,
                outline_color=out_c, outline_width=2, tracking=2.4,
            )

    # Clean Résumé Sign-Off Footer
    foot_p = ease_out_expo(clamp01((local_t - 0.68) / 0.45))
    if foot_p > 0.01:
        fy = 964.0
        f_ft = res.fonts.get("mono", 17)
        # Pulsing live availability dot
        dot_glow = 0.55 + 0.45 * math.sin(local_t * 6.0)
        safe_circle(draw, 114, fy, 11.0 * dot_glow, fill=lerp_color(C_CREAM, C_EMERALD, 0.32 * foot_p))
        safe_circle(draw, 114, fy, 6.0, fill=lerp_color(C_CREAM, C_EMERALD, foot_p))
        draw_tracked_text(
            draw, "AVAILABLE FOR SELECT ROLES & STUDIO PROJECTS",
            136, fy, f_ft, lerp_color(C_CREAM, C_OBSIDIAN, foot_p), tracking=2.2, align="left",
        )
        draw_tracked_text(
            draw, "HELLO@MOTION.DESIGN   //   00:15:00",
            WIDTH - 104, fy, f_ft, lerp_color(C_CREAM, (90, 92, 102), foot_p), tracking=2.2, align="right",
        )

    return img


# =============================================================================
# POST-PROCESSING PIPELINE (BLOOM, CHROMATIC ABERRATION, VIGNETTE, FILM GRAIN)
# =============================================================================

def apply_post_fx(
    img: Image.Image,
    frame_idx: int,
    t: float,
    scene_idx: int,
    res: Resources,
) -> np.ndarray:
    arr = np.asarray(img, dtype=np.float32)
    is_light = scene_idx in (1, 7) or (scene_idx == 5 and int((t - 5 * BAR) / BEAT) == 2)

    # 1. Soft Studio Bloom / Halation on dark scenes
    if not is_light:
        small = img.resize((480, 270), RESAMPLE_BILINEAR)
        s_np = np.asarray(small, dtype=np.float32)
        lum = 0.2126 * s_np[..., 0] + 0.7152 * s_np[..., 1] + 0.0722 * s_np[..., 2]
        bright = np.clip((lum - 168.0) / 87.0, 0.0, 1.0)[..., None] * s_np
        b_img = Image.fromarray(np.clip(bright, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=8))
        bloom = np.asarray(b_img.resize((WIDTH, HEIGHT), RESAMPLE_BILINEAR), dtype=np.float32)
        strength = 0.42 if scene_idx in (2, 3, 6) else 0.28
        arr += bloom * strength

    # 2. Beat-Synced Chromatic Aberration on major hits & Montage drops
    ca_px = 0.0
    if scene_idx == 5:
        ca_px = 7.5 * beat_pulse(t, sharpness=11.0)
    elif scene_idx in (0, 2, 3, 6):
        # Subtle 4px split right on bar transitions / impacts, decaying to 0px for crisp holds
        bar_t = t % BAR
        ca_px = 5.5 * math.exp(-15.0 * bar_t)
    shift = int(round(ca_px))
    if 0 < shift < WIDTH // 8:
        shifted = arr.copy()
        shifted[:, shift:, 0] = arr[:, :-shift, 0]
        shifted[:, :-shift, 2] = arr[:, shift:, 2]
        arr = shifted

    # 3. Subtle Vignette
    arr *= res.vig_light if is_light else res.vig_dark

    # 4. Fine Organic 35mm Film Grain (prevents gradient banding & adds studio richness)
    oy = (frame_idx * 41) % 128
    ox = (frame_idx * 73) % 128
    grain_amt = 0.65 if is_light else 1.0
    arr += res.grain_tile[oy : oy + HEIGHT, ox : ox + WIDTH, :] * grain_amt

    return np.clip(arr, 0.0, 255.0).astype(np.uint8)


# =============================================================================
# PROCEDURAL 128-BPM STEREO ELECTRONIC SOUNDTRACK & FOLEY ENGINE (NUMPY)
# =============================================================================

def _add_stereo(
    mix: np.ndarray,
    start: int,
    left: np.ndarray,
    right: Optional[np.ndarray] = None,
) -> None:
    if right is None:
        right = left
    n = mix.shape[0]
    if start >= n:
        return
    end = min(n, start + len(left))
    if end <= start:
        return
    if start < 0:
        off = -start
        start = 0
        if off >= len(left):
            return
        seg_l = left[off : off + (end - start)]
        seg_r = right[off : off + (end - start)]
    else:
        seg_l = left[: end - start]
        seg_r = right[: end - start]
    mix[start:end, 0] += seg_l
    mix[start:end, 1] += seg_r


def synthesize_soundtrack(wav_path: Path) -> None:
    """Synthesizes a 15.0s, 48kHz stereo 128-BPM motion-reel soundtrack with FX."""
    n_samples = int(round(DURATION * SAMPLE_RATE))
    mix = np.zeros((n_samples, 2), dtype=np.float64)
    rng = np.random.default_rng(1282026)

    # --- Reusable Drum & Foley Generators ---
    def make_kick(dur: float = 0.28, punch: float = 1.0) -> np.ndarray:
        t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
        freq = 46.0 + 118.0 * np.exp(-t * 36.0)
        phase = 2.0 * math.pi * np.cumsum(freq) / SAMPLE_RATE
        body = np.sin(phase) * np.exp(-t * 11.5)
        click = np.sin(2.0 * math.pi * 1600.0 * t) * np.exp(-t * 240.0) * 0.28
        return np.tanh((body + click) * 1.45) * 0.58 * punch

    def make_clap(dur: float = 0.20) -> Tuple[np.ndarray, np.ndarray]:
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        noise_l = rng.standard_normal(n)
        noise_r = rng.standard_normal(n)
        # Bandpass approximation via high-pass then smoothing
        for arr in (noise_l, noise_r):
            arr[1:] = arr[1:] - 0.72 * arr[:-1]
        # Multi-tap clap envelope
        env = (
            np.exp(-t * 28.0) * 0.55
            + np.exp(-np.maximum(0.0, t - 0.011) * 42.0) * (t >= 0.011) * 0.48
            + np.exp(-np.maximum(0.0, t - 0.022) * 18.0) * (t >= 0.022) * 0.65
        )
        body = np.sin(2.0 * math.pi * 210.0 * t) * np.exp(-t * 34.0) * 0.26
        return (noise_l * env * 0.28 + body), (noise_r * env * 0.28 + body)

    def make_hat(dur: float = 0.065, open_hat: bool = False) -> Tuple[np.ndarray, np.ndarray]:
        d = 0.16 if open_hat else dur
        n = int(d * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        nl = rng.standard_normal(n)
        nr = rng.standard_normal(n)
        # Crisp high-pass filter
        nl[1:] = nl[1:] - 0.94 * nl[:-1]
        nr[1:] = nr[1:] - 0.94 * nr[:-1]
        decay = 16.0 if open_hat else 58.0
        env = np.exp(-t * decay) * (1.0 - np.exp(-t * 900.0))
        gain = 0.12 if open_hat else 0.09
        return nl * env * gain, nr * env * gain

    def make_pluck(freq: float, dur: float = 0.26, amp: float = 0.16) -> np.ndarray:
        t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
        mod = np.sin(2.0 * math.pi * freq * 2.0 * t) * np.exp(-t * 26.0) * 1.4
        sig = (
            np.sin(2.0 * math.pi * freq * t + mod) * 0.65
            + np.sin(2.0 * math.pi * freq * 2.0 * t) * 0.22 * np.exp(-t * 16.0)
            + np.sin(2.0 * math.pi * freq * 3.0 * t) * 0.10 * np.exp(-t * 28.0)
        )
        env = np.exp(-t * 10.5) * (1.0 - np.exp(-t * 600.0))
        return sig * env * amp

    def make_impact(dur: float = 0.65, amp: float = 0.45) -> Tuple[np.ndarray, np.ndarray]:
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        sub_f = 95.0 * np.exp(-t * 4.5) + 34.0
        sub = np.sin(2.0 * math.pi * np.cumsum(sub_f) / SAMPLE_RATE) * np.exp(-t * 5.2)
        air_l = rng.standard_normal(n) * np.exp(-t * 9.5) * 0.14
        air_r = rng.standard_normal(n) * np.exp(-t * 9.5) * 0.14
        return (sub * 0.8 + air_l) * amp, (sub * 0.8 + air_r) * amp

    def make_riser(dur: float = 0.46, amp: float = 0.22) -> Tuple[np.ndarray, np.ndarray]:
        n = int(dur * SAMPLE_RATE)
        t = np.arange(n) / SAMPLE_RATE
        u = t / max(1e-4, dur)
        nl = rng.standard_normal(n)
        nr = rng.standard_normal(n)
        nl[1:] = nl[1:] - 0.85 * nl[:-1]
        nr[1:] = nr[1:] - 0.85 * nr[:-1]
        sweep = np.sin(2.0 * math.pi * np.cumsum(240.0 + 1850.0 * (u ** 2.4)) / SAMPLE_RATE) * 0.24
        env = (u ** 2.2) * (1.0 - np.exp(-(dur - t) * 140.0))
        return (nl * 0.42 + sweep) * env * amp, (nr * 0.42 + sweep) * env * amp

    def make_click(freq: float = 2400.0, amp: float = 0.08) -> np.ndarray:
        t = np.arange(int(0.024 * SAMPLE_RATE)) / SAMPLE_RATE
        return np.sin(2.0 * math.pi * freq * t) * np.exp(-t * 210.0) * amp

    kick = make_kick()
    clap_l, clap_r = make_clap()
    hat_c_l, hat_c_r = make_hat(open_hat=False)
    hat_o_l, hat_o_r = make_hat(open_hat=True)
    impact_l, impact_r = make_impact()
    riser_l, riser_r = make_riser()

    # --- 1. DRUMS (Kicks, Claps, Hi-Hats synced to 32 beats / 8 bars) ---
    for b in range(32):
        bar = b // 4
        b_in_bar = b % 4
        pos = int(round(b * BEAT * SAMPLE_RATE))

        # Kick pattern: driving 4-on-floor in Bars 1-6, triumphant climax in Bar 7, single resolution hit on Bar 8 beat 0
        if bar == 0:
            if b_in_bar in (0, 2, 3):
                _add_stereo(mix, pos, kick)
        elif bar in (1, 2, 3, 4, 5, 6):
            _add_stereo(mix, pos, kick * (1.12 if bar == 5 else 1.0))
            # Syncopated double-kick pickup right before transitions
            if b_in_bar == 3 and bar in (1, 4, 5):
                _add_stereo(mix, int(round((b + 0.75) * BEAT * SAMPLE_RATE)), kick * 0.72)
        elif bar == 7 and b_in_bar == 0:
            _add_stereo(mix, pos, kick * 1.1)

        # Clap on beats 2 & 4 during Bars 1, 2, 4, 5, 6
        if bar in (1, 2, 4, 5, 6) and b_in_bar in (1, 3):
            _add_stereo(mix, pos, clap_l, clap_r)

        # Crisp 8th / 16th hi-hats
        if bar in (1, 2, 3, 4, 5, 6):
            half_pos = int(round((b + 0.5) * BEAT * SAMPLE_RATE))
            _add_stereo(mix, half_pos, hat_o_l if bar in (5, 6) else hat_c_l, hat_o_r if bar in (5, 6) else hat_c_r)
            if bar in (4, 5, 6):
                for sub in (0.25, 0.75):
                    _add_stereo(mix, int(round((b + sub) * BEAT * SAMPLE_RATE)), hat_c_l * 0.65, hat_c_r * 0.65)

    # --- 2. GROOVING SIDECHAINED SUB-SYNTH BASS (F minor: F1 -> Ab1 -> Eb1 -> C2) ---
    t_full = np.arange(n_samples) / SAMPLE_RATE
    bar_roots = [43.65, 43.65, 51.91, 38.89, 43.65, 58.27, 51.91, 43.65]  # F1, F1, Ab1, Eb1, F1, Bb1, Ab1, F1
    freq_track = np.empty(n_samples, dtype=np.float64)
    for bi, r_hz in enumerate(bar_roots):
        s0 = int(round(bi * BAR * SAMPLE_RATE))
        s1 = min(n_samples, int(round((bi + 1) * BAR * SAMPLE_RATE)))
        freq_track[s0:s1] = r_hz
    phase_b = 2.0 * math.pi * np.cumsum(freq_track) / SAMPLE_RATE
    bass_wave = (
        np.sin(phase_b) * 0.72
        + np.sin(phase_b * 2.0) * 0.24
        + np.sin(phase_b * 3.0) * 0.08
    )
    # Sidechain ducking synced tightly to 128 BPM kick!
    beat_pos = (t_full / BEAT) % 1.0
    sidechain = 1.0 - 0.78 * np.exp(-beat_pos * 12.0)
    # Fade bass cleanly in Bar 8 after final resolution tail
    bass_gate = np.ones(n_samples, dtype=np.float64)
    b8_start = int(round(7 * BAR * SAMPLE_RATE))
    t_b8 = np.arange(n_samples - b8_start) / SAMPLE_RATE
    bass_gate[b8_start:] = np.exp(-t_b8 * 1.9)
    # Slight intro ramp
    bass_gate[: int(0.45 * SAMPLE_RATE)] *= np.linspace(0.0, 1.0, int(0.45 * SAMPLE_RATE))
    bass_sig = np.tanh(bass_wave * 1.35) * sidechain * bass_gate * 0.30
    mix[:, 0] += bass_sig
    mix[:, 1] += bass_sig

    # --- 3. STEREO PLUCKY GLASSY ARPEGGIO (F minor pentatonic) ---
    # F4=349.23, Ab4=415.30, Bb4=466.16, C5=523.25, Eb5=622.25, F5=698.46, G5=783.99
    arp_notes = [349.23, 415.30, 523.25, 622.25, 698.46, 622.25, 523.25, 783.99]
    sixteenth = BEAT / 4.0
    for step in range(int(DURATION / sixteenth)):
        st = step * sixteenth
        bar = int(st / BAR)
        if bar not in (1, 2, 4, 5, 6):
            continue
        if bar == 1 and step % 2 == 1:
            continue
        freq = arp_notes[(step + bar * 2) % len(arp_notes)]
        if bar == 6:
            freq *= 2.0 if (step % 4 == 0) else 1.0
        pl = make_pluck(freq, dur=0.22, amp=0.11 if bar != 5 else 0.13)
        pan = 0.5 + 0.38 * math.sin(step * 0.9)
        pos = int(round(st * SAMPLE_RATE))
        _add_stereo(mix, pos, pl * (1.0 - pan * 0.55), pl * (0.45 + pan * 0.55))
        # Subtle stereo ping-pong echo (dotted 16th)
        dly_pos = pos + int(round(sixteenth * 1.5 * SAMPLE_RATE))
        _add_stereo(mix, dly_pos, pl * 0.22 * (0.45 + pan * 0.55), pl * 0.22 * (1.0 - pan * 0.55))

    # --- 4. LUSH STUDIO CHORD PADS (Scene 4 Fluid + Scene 7 Climax + Scene 8 Final Abmaj9/Fm9 Coda) ---
    def add_chord_pad(start_s: float, dur_s: float, freqs: Sequence[float], amp: float) -> None:
        n = int(dur_s * SAMPLE_RATE)
        tt = np.arange(n) / SAMPLE_RATE
        env = (1.0 - np.exp(-tt * 4.5)) * np.exp(-np.maximum(0.0, tt - dur_s * 0.45) * 2.4)
        l_buf = np.zeros(n, dtype=np.float64)
        r_buf = np.zeros(n, dtype=np.float64)
        for idx, f in enumerate(freqs):
            det = 1.0 + (idx - len(freqs) * 0.5) * 0.0022
            l_buf += np.sin(2.0 * math.pi * f * det * tt) + 0.22 * np.sin(2.0 * math.pi * f * 2.0 * tt)
            r_buf += np.sin(2.0 * math.pi * f / det * tt + 0.4) + 0.22 * np.sin(2.0 * math.pi * f * 2.0 * tt + 0.2)
        scale = amp / max(1, len(freqs))
        _add_stereo(mix, int(round(start_s * SAMPLE_RATE)), l_buf * env * scale, r_buf * env * scale)

    # Bar 4 (Fluid Metaballs): Lush Fm9 pad
    add_chord_pad(3 * BAR, BAR * 1.05, [174.61, 207.65, 261.63, 311.13, 392.00], amp=0.22)
    # Bar 7 (Climax Convergence): Rising bright Abmaj9 swell
    add_chord_pad(6 * BAR, BAR * 1.05, [207.65, 261.63, 311.13, 392.00, 466.16], amp=0.26)
    # Bar 8 (Final Studio End-Card): Sparkling Fm9 resolution chord + high chime
    add_chord_pad(7 * BAR, BAR * 0.98, [174.61, 261.63, 311.13, 392.00, 523.25, 622.25], amp=0.30)
    _add_stereo(mix, int(round(7 * BAR * SAMPLE_RATE)), make_pluck(1046.50, dur=0.9, amp=0.14), make_pluck(1046.50, dur=0.9, amp=0.14))

    # --- 5. MOTION-SYNCED TRANSITION RISERS, IMPACT HITS, AND UI CLICKS ---
    # Scene impacts exactly on every Bar boundary!
    for bar_idx in range(8):
        pos = int(round(bar_idx * BAR * SAMPLE_RATE))
        gain = 1.15 if bar_idx in (0, 5, 6, 7) else 0.85
        _add_stereo(mix, pos, impact_l * gain, impact_r * gain)

    # Risers building smoothly into scene transitions (bars 1->2, 2->3, 4->5, 5->6, 6->7, 7->8)
    for bar_end in (1, 2, 4, 5, 6, 7):
        pos = int(round((bar_end * BAR - 0.45) * SAMPLE_RATE))
        _add_stereo(mix, pos, riser_l, riser_r)

    # Tactile UI micro-clicks synced to Scene 2 grid tile pops & Scene 5 keyframe diamonds
    for delay in (0.00, 0.07, 0.11, 0.14, 0.18, 0.24):
        _add_stereo(mix, int(round((BAR + delay) * SAMPLE_RATE)), make_click(2600 + delay * 1800, amp=0.07))
    for ku in (0.04, 0.25, 0.50, 0.78, 0.96):
        for cyc in (0, 1):
            t_kf = 4 * BAR + (cyc + ku) * (2.0 * BEAT)
            if t_kf < 5 * BAR - 0.05:
                _add_stereo(mix, int(round(t_kf * SAMPLE_RATE)), make_click(3100.0, amp=0.06))

    # --- 6. MASTER SOFT-LIMITER & CLICK-FREE FADES ---
    fade_in = int(0.012 * SAMPLE_RATE)
    fade_out = int(0.18 * SAMPLE_RATE)
    mix[:fade_in] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    mix[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]

    # Soft tanh mastering limiter -> peak at -1.0 dBFS
    mix = np.tanh(mix * 1.15)
    peak = float(np.max(np.abs(mix)))
    if peak > 1e-6:
        mix *= 0.89 / peak

    pcm = np.clip(np.round(mix * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# =============================================================================
# MASTER RENDER ORCHESTRATOR & FFMPEG PIPELINE
# =============================================================================

def render_frame(frame_idx: int, res: Resources) -> np.ndarray:
    t = frame_idx / float(FPS)
    scene_idx = min(7, int(t / BAR))
    local_t = t - scene_idx * BAR

    if scene_idx == 0:
        img = render_scene_1(t, local_t, res)
    elif scene_idx == 1:
        img = render_scene_2(t, local_t, res)
    elif scene_idx == 2:
        img = render_scene_3(t, local_t, res)
    elif scene_idx == 3:
        img = render_scene_4(t, local_t, res)
    elif scene_idx == 4:
        img = render_scene_5(t, local_t, res)
    elif scene_idx == 5:
        img = render_scene_6(t, local_t, res)
    elif scene_idx == 6:
        img = render_scene_7(t, local_t, res)
    else:
        img = render_scene_8(t, local_t, res)

    return apply_post_fx(img, frame_idx, t, scene_idx, res)


def main() -> None:
    try:
        script_dir = Path(__file__).resolve().parent
    except NameError:
        script_dir = Path.cwd()
    output_path = script_dir / "output.mp4"

    print(f"Initializing Motion Reel renderer ({WIDTH}x{HEIGHT} @ {FPS}fps, {DURATION:.1f}s / {TOTAL_FRAMES} frames)...")
    res = Resources()

    with tempfile.TemporaryDirectory(prefix="motion_reel_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        audio_path = tmp_dir / "soundtrack.wav"
        ffmpeg_log = tmp_dir / "ffmpeg.log"

        print("Synthesizing 128-BPM synchronized stereo soundtrack...")
        synthesize_soundtrack(audio_path)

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
            "-i", str(audio_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "16",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(output_path),
        ]

        print(f"Piping frames to ffmpeg -> {output_path}")
        with open(ffmpeg_log, "wb") as log_fh:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log_fh)
            assert proc.stdin is not None
            try:
                for idx in range(TOTAL_FRAMES):
                    frame_rgb = render_frame(idx, res)
                    proc.stdin.write(frame_rgb.tobytes())
                    if (idx + 1) % 45 == 0 or idx == TOTAL_FRAMES - 1:
                        pct = (idx + 1) * 100.0 / TOTAL_FRAMES
                        print(f"  Rendered {idx + 1:3d}/{TOTAL_FRAMES} frames ({pct:5.1f}%)")
                proc.stdin.close()
                ret = proc.wait()
            except BrokenPipeError:
                ret = proc.wait()
            except BaseException:
                proc.kill()
                proc.wait()
                raise

        if ret != 0:
            err_text = ffmpeg_log.read_text(encoding="utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg failed with exit code {ret}:\n{err_text}")

    print(f"Done! Finalized {output_path}")


if __name__ == "__main__":
    main()
