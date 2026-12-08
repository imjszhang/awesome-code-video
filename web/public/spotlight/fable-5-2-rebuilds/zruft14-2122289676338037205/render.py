#!/usr/bin/env python3
"""FABLE 5.2 ARCHIVE — Code as Cinema.

Deterministic Swiss International Constructivist motion graphics renderer.
Spec: 1440x1440 px, constant 60 FPS, 18.0 s (1080 frames), H.264 yuv420p + stereo AAC.
Output: Path(__file__).resolve().parent / "output.mp4"
"""

from __future__ import annotations

import math
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Sequence

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Deliverable & Palette Constants
# ---------------------------------------------------------------------------
W = H = 1440
CX = CY = 720.0
FPS = 60
DURATION = 18.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 1080
SR = 48000
SAFE = 104
BPM = 120.0
BEAT = 60.0 / BPM  # 0.50 s

CREAM = (246, 245, 241)   # #F6F5F1 Paper Cream
BLACK = (17, 17, 17)      # #111111 Ink Black
RED = (225, 6, 0)         # #E10600 Signal Red
YELLOW = (242, 194, 0)    # #F2C200 Ochre Yellow
BLUE = (0, 71, 171)       # #0047AB Cobalt Blue

STAR_PAL = np.array(
    [BLACK, CREAM, RED, CREAM, BLACK, YELLOW, CREAM, BLUE, BLACK, CREAM, BLACK, CREAM],
    dtype=np.uint8,
)

ACT_BOUNDS = (0.0, 3.0, 6.5, 10.5, 14.5, 18.0)
ACT_TITLES = (
    "ACT 01 / GRID IGNITION",
    "ACT 02 / PATTERN BURST",
    "ACT 03 / KINETIC THESIS",
    "ACT 04 / ORBITAL PRISM",
    "ACT 05 / ARCHIVE SEAL",
)

OUTPUT_PATH = Path(__file__).resolve().parent / "output.mp4"
DEFAULT_FFMPEG = "/opt/homebrew/bin/ffmpeg"

_RESAMPLE = getattr(Image, "Resampling", Image)
R_BOX = _RESAMPLE.BOX
R_BILINEAR = _RESAMPLE.BILINEAR
R_LANCZOS = _RESAMPLE.LANCZOS

# ---------------------------------------------------------------------------
# Deterministic Timing & Easing Utilities
# ---------------------------------------------------------------------------
def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def seg(t: float, t0: float, t1: float) -> float:
    if t1 <= t0:
        return 1.0 if t >= t0 else 0.0
    return clamp01((t - t0) / (t1 - t0))


def ease_out_cubic(x: float) -> float:
    x = clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def ease_in_cubic(x: float) -> float:
    x = clamp01(x)
    return x * x * x


def ease_in_out_cubic(x: float) -> float:
    x = clamp01(x)
    return 4.0 * x * x * x if x < 0.5 else 1.0 - ((-2.0 * x + 2.0) ** 3) * 0.5


def ease_out_quart(x: float) -> float:
    x = clamp01(x)
    return 1.0 - (1.0 - x) ** 4


def ease_out_expo(x: float) -> float:
    x = clamp01(x)
    return 1.0 if x >= 1.0 else (0.0 if x <= 0.0 else 1.0 - 2.0 ** (-10.0 * x))


def ease_in_expo(x: float) -> float:
    x = clamp01(x)
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else 2.0 ** (10.0 * (x - 1.0)))


def ease_out_back(x: float, s: float = 1.25) -> float:
    x = clamp01(x)
    u = x - 1.0
    return 1.0 + (s + 1.0) * (u ** 3) + s * (u ** 2)


def beat_pulse(t: float, decay: float = 7.5) -> float:
    return math.exp(-decay * ((t / BEAT) % 1.0))


def event_pulse(t: float, t0: float, decay: float = 9.0) -> float:
    return 0.0 if t < t0 else math.exp(-decay * (t - t0))


def mix_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    k = clamp01(k)
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * k)),
        int(round(c1[1] + (c2[1] - c1[1]) * k)),
        int(round(c1[2] + (c2[2] - c1[2]) * k)),
    )


def rot_pt(x: float, y: float, cx: float, cy: float, angle_deg: float) -> tuple[float, float]:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = x - cx, y - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


_ALPHA_LUTS: dict[int, list[int]] = {}


def alpha_lut(alpha: float) -> list[int]:
    q = max(0, min(255, int(round(alpha * 255.0))))
    lut = _ALPHA_LUTS.get(q)
    if lut is None:
        s = q / 255.0
        lut = [int(i * s + 0.5) for i in range(256)]
        _ALPHA_LUTS[q] = lut
    return lut


# ---------------------------------------------------------------------------
# Font Management (verified macOS fonts with safe index probing + fallback)
# ---------------------------------------------------------------------------
class FontBank:
    def __init__(self) -> None:
        self._specs: dict[str, tuple[str | None, int]] = {}
        self._cache: dict[tuple[str, int], ImageFont.ImageFont] = {}
        self._fit_cache: dict[tuple[str, str, int, int, int], int] = {}
        self._probe_fonts()

    @staticmethod
    def _scan_ttc(path: str, max_idx: int = 20) -> list[tuple[int, str]]:
        found: list[tuple[int, str]] = []
        if not Path(path).exists():
            return found
        for idx in range(max_idx):
            try:
                f = ImageFont.truetype(path, 32, index=idx)
                _, style = f.getname()
                found.append((idx, (style or "").lower()))
            except OSError:
                if idx > 0:
                    break
        return found

    @staticmethod
    def _pick(entries: list[tuple[int, str]], prefs: Sequence[str], exact_first: bool = True) -> int | None:
        if not entries:
            return None
        if exact_first:
            for p in prefs:
                for idx, st in entries:
                    if st == p:
                        return idx
        for p in prefs:
            for idx, st in entries:
                if p in st:
                    return idx
        return entries[0][0]

    def _probe_fonts(self) -> None:
        helv = "/System/Library/Fonts/HelveticaNeue.ttc"
        menlo = "/System/Library/Fonts/Menlo.ttc"
        h_entries = self._scan_ttc(helv, 18)
        m_entries = self._scan_ttc(menlo, 8)

        fallback_sans = next(
            (
                p
                for p in (
                    "/System/Library/Fonts/Helvetica.ttc",
                    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                    "/System/Library/Fonts/Supplemental/Arial.ttf",
                )
                if Path(p).exists()
            ),
            None,
        )
        fallback_mono = next(
            (
                p
                for p in (
                    "/System/Library/Fonts/Monaco.ttf",
                    "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
                )
                if Path(p).exists()
            ),
            fallback_sans,
        )

        def assign_sans(role: str, prefs: Sequence[str]) -> None:
            idx = self._pick(h_entries, prefs)
            if idx is not None:
                self._specs[role] = (helv, idx)
            else:
                self._specs[role] = (fallback_sans, 0)

        assign_sans("black", ("condensed black", "black", "heavy", "condensed bold", "bold"))
        assign_sans("bold", ("bold", "condensed bold", "semibold", "medium"))
        assign_sans("medium", ("medium", "regular"))
        assign_sans("regular", ("regular", "light"))

        if m_entries:
            self._specs["mono"] = (menlo, self._pick(m_entries, ("regular",)) or 0)
            self._specs["mono_bold"] = (menlo, self._pick(m_entries, ("bold", "regular")) or 0)
        else:
            self._specs["mono"] = (fallback_mono, 0)
            self._specs["mono_bold"] = (fallback_mono, 0)

    def get(self, role: str, size: float) -> ImageFont.ImageFont:
        sz = max(8, int(round(size)))
        key = (role, sz)
        f = self._cache.get(key)
        if f is None:
            path, idx = self._specs.get(role, (None, 0))
            if path is not None:
                try:
                    f = ImageFont.truetype(path, sz, index=idx)
                except OSError:
                    f = ImageFont.load_default()
            else:
                f = ImageFont.load_default()
            self._cache[key] = f
        return f

    @staticmethod
    def glyph_advance(font: ImageFont.ImageFont, ch: str) -> float:
        try:
            return float(font.getlength(ch))
        except AttributeError:
            bb = font.getbbox(ch)
            return float(bb[2] - bb[0]) if bb else 0.0

    def measure(self, text: str, font: ImageFont.ImageFont, tracking: float = 0.0) -> tuple[float, float, int, int]:
        """Return (visual_width, visual_height, left_offset, top_offset)."""
        if not text:
            return (0.0, 0.0, 0, 0)
        bb = font.getbbox(text)
        fl, ft, fr, fb = bb
        h = float(max(1, fb - ft))
        if abs(tracking) < 0.05 or len(text) == 1:
            return (float(max(1, fr - fl)), h, fl, ft)
        total = 0.0
        for i, ch in enumerate(text):
            total += self.glyph_advance(font, ch)
            if i < len(text) - 1:
                total += tracking
        return (max(1.0, total), h, 0, ft)

    def fit_size(
        self,
        role: str,
        text: str,
        max_w: float,
        target_size: float,
        tracking: float = 0.0,
        min_size: int = 14,
    ) -> int:
        key = (role, text, int(round(max_w)), int(round(target_size)), int(round(tracking)))
        cached = self._fit_cache.get(key)
        if cached is not None:
            return cached
        sz = max(min_size, int(round(target_size)))
        while sz > min_size:
            w, _, _, _ = self.measure(text, self.get(role, sz), tracking)
            if w <= max_w:
                break
            ratio = max_w / max(1.0, w)
            nxt = int(sz * min(0.95, ratio))
            sz = max(min_size, nxt if nxt < sz else sz - 1)
        self._fit_cache[key] = sz
        return sz

    def draw_text(
        self,
        draw: ImageDraw.ImageDraw,
        x: float,
        y: float,
        text: str,
        font: ImageFont.ImageFont,
        fill: tuple[int, int, int] | int,
        tracking: float = 0.0,
        align: str = "l",
        valign: str = "t",
    ) -> tuple[float, float]:
        """Draw crisp cap-height-aligned text with optional letter tracking."""
        if not text:
            return (0.0, 0.0)
        tw, th, fl, ft = self.measure(text, font, tracking)
        ox = x if align == "l" else (x - tw * 0.5 if align == "c" else x - tw)
        oy = y if valign == "t" else (y - th * 0.5 if valign == "m" else y - th)
        if abs(tracking) < 0.05 or len(text) == 1:
            draw.text((ox - fl, oy - ft), text, font=font, fill=fill)
        else:
            cx = ox
            for ch in text:
                draw.text((cx, oy - ft), ch, font=font, fill=fill)
                cx += self.glyph_advance(font, ch) + tracking
        return (tw, th)


# ---------------------------------------------------------------------------
# Tight-Bounding-Box 2x Supersampled Anti-Aliased Canvas
# ---------------------------------------------------------------------------
class AACanvas:
    def __init__(self, img: Image.Image) -> None:
        self.img = img
        self.draw = ImageDraw.Draw(img)

    @staticmethod
    def _clamp_box(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int] | None:
        ix0 = max(0, int(math.floor(x0)))
        iy0 = max(0, int(math.floor(y0)))
        ix1 = min(W, int(math.ceil(x1)))
        iy1 = min(H, int(math.ceil(y1)))
        if ix1 <= ix0 or iy1 <= iy0:
            return None
        return (ix0, iy0, ix1, iy1)

    def _paste_2x(
        self,
        box: tuple[int, int, int, int],
        mask_2x: Image.Image,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.003:
            return
        x0, y0, x1, y1 = box
        m = mask_2x.resize((x1 - x0, y1 - y0), R_BOX)
        if alpha < 0.996:
            m = m.point(alpha_lut(alpha))
        self.img.paste(color, (x0, y0, x1, y1), m)

    def rect(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.003 or x1 <= x0 or y1 <= y0:
            return
        ix0 = max(0, int(round(x0)))
        iy0 = max(0, int(round(y0)))
        ix1 = min(W, int(round(x1)))
        iy1 = min(H, int(round(y1)))
        if ix1 <= ix0 or iy1 <= iy0:
            return
        if alpha >= 0.996:
            self.draw.rectangle([ix0, iy0, ix1 - 1, iy1 - 1], fill=color)
        else:
            m = Image.new("L", (ix1 - ix0, iy1 - iy0), max(1, int(round(alpha * 255.0))))
            self.img.paste(color, (ix0, iy0, ix1, iy1), m)

    def rect_outline(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        width: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        w = max(1.0, width)
        self.rect(x0, y0, x1, y0 + w, color, alpha)
        self.rect(x0, y1 - w, x1, y1, color, alpha)
        self.rect(x0, y0 + w, x0 + w, y1 - w, color, alpha)
        self.rect(x1 - w, y0 + w, x1, y1 - w, color, alpha)

    def poly(
        self,
        pts: Sequence[tuple[float, float]],
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if len(pts) < 3 or alpha <= 0.003:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        box = self._clamp_box(min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        d.polygon([((px - x0) * 2.0, (py - y0) * 2.0) for px, py in pts], fill=255)
        self._paste_2x(box, m2, color, alpha)

    def polyline(
        self,
        pts: Sequence[tuple[float, float]],
        color: tuple[int, int, int],
        width: float = 2.0,
        closed: bool = False,
        alpha: float = 1.0,
    ) -> None:
        if len(pts) < 2 or width <= 0.1 or alpha <= 0.003:
            return
        pad = int(math.ceil(width)) + 3
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        box = self._clamp_box(min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        spts = [((px - x0) * 2.0, (py - y0) * 2.0) for px, py in pts]
        if closed:
            spts.append(spts[0])
        sw = max(1, int(round(width * 2.0)))
        d.line(spts, fill=255, width=sw, joint="curve")
        if sw >= 8:
            r = sw * 0.48
            for sx, sy in spts:
                d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=255)
        self._paste_2x(box, m2, color, alpha)

    def rot_rect(
        self,
        cx: float,
        cy: float,
        w: float,
        h: float,
        angle_deg: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if w <= 0.2 or h <= 0.2 or alpha <= 0.003:
            return
        if abs(angle_deg % 180.0) < 0.04:
            self.rect(cx - w * 0.5, cy - h * 0.5, cx + w * 0.5, cy + h * 0.5, color, alpha)
            return
        hw, hh = w * 0.5, h * 0.5
        pts = [
            rot_pt(cx - hw, cy - hh, cx, cy, angle_deg),
            rot_pt(cx + hw, cy - hh, cx, cy, angle_deg),
            rot_pt(cx + hw, cy + hh, cx, cy, angle_deg),
            rot_pt(cx - hw, cy + hh, cx, cy, angle_deg),
        ]
        self.poly(pts, color, alpha)

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if r <= 0.4 or alpha <= 0.003:
            return
        box = self._clamp_box(cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        sx, sy, sr = (cx - x0) * 2.0, (cy - y0) * 2.0, r * 2.0
        d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=255)
        self._paste_2x(box, m2, color, alpha)

    def ring(
        self,
        cx: float,
        cy: float,
        r: float,
        width: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if r <= 0.4 or width <= 0.2 or alpha <= 0.003:
            return
        r_out = r + width * 0.5
        r_in = r - width * 0.5
        box = self._clamp_box(cx - r_out - 2, cy - r_out - 2, cx + r_out + 2, cy + r_out + 2)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        sx, sy = (cx - x0) * 2.0, (cy - y0) * 2.0
        ro = r_out * 2.0
        d.ellipse([sx - ro, sy - ro, sx + ro, sy + ro], fill=255)
        if r_in > 0.4:
            ri = r_in * 2.0
            d.ellipse([sx - ri, sy - ri, sx + ri, sy + ri], fill=0)
        self._paste_2x(box, m2, color, alpha)

    def arc(
        self,
        cx: float,
        cy: float,
        r: float,
        a0: float,
        a1: float,
        width: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if r <= 0.5 or width <= 0.2 or abs(a1 - a0) < 0.05 or alpha <= 0.003:
            return
        if abs(a1 - a0) >= 359.9:
            self.ring(cx, cy, r, width, color, alpha)
            return
        r_out = r + width * 0.5
        box = self._clamp_box(cx - r_out - 3, cy - r_out - 3, cx + r_out + 3, cy + r_out + 3)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        sx, sy, sr = (cx - x0) * 2.0, (cy - y0) * 2.0, r_out * 2.0
        d.arc([sx - sr, sy - sr, sx + sr, sy + sr], a0, a1, fill=255, width=max(1, int(round(width * 2.0))))
        self._paste_2x(box, m2, color, alpha)

    def pieslice(
        self,
        cx: float,
        cy: float,
        r: float,
        a0: float,
        a1: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if r <= 0.5 or abs(a1 - a0) < 0.05 or alpha <= 0.003:
            return
        box = self._clamp_box(cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        d = ImageDraw.Draw(m2)
        sx, sy, sr = (cx - x0) * 2.0, (cy - y0) * 2.0, r * 2.0
        d.pieslice([sx - sr, sy - sr, sx + sr, sy + sr], a0, a1, fill=255)
        self._paste_2x(box, m2, color, alpha)

    def star(
        self,
        cx: float,
        cy: float,
        r_out: float,
        r_in: float,
        n: int,
        angle_deg: float,
        color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if r_out <= 0.5 or n < 3 or alpha <= 0.003:
            return
        pts = []
        base = math.radians(angle_deg)
        step = math.pi / n
        for i in range(n * 2):
            ang = base + i * step
            rad = r_out if (i % 2 == 0) else r_in
            pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
        self.poly(pts, color, alpha)

    def batch(
        self,
        color: tuple[int, int, int],
        bounds: tuple[float, float, float, float],
        fn: Callable[[ImageDraw.ImageDraw, int, int], None],
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.003:
            return
        box = self._clamp_box(*bounds)
        if box is None:
            return
        x0, y0, x1, y1 = box
        m2 = Image.new("L", ((x1 - x0) * 2, (y1 - y0) * 2), 0)
        fn(ImageDraw.Draw(m2), x0, y0)
        self._paste_2x(box, m2, color, alpha)

    def paste_halftone(self, mask: Image.Image, color: tuple[int, int, int], alpha: float = 1.0) -> None:
        if alpha <= 0.003:
            return
        m = mask if alpha >= 0.996 else mask.point(alpha_lut(alpha))
        self.img.paste(color, (0, 0, W, H), m)

    def paste_rotated_card(
        self,
        card_rgb: Image.Image,
        cx: float,
        cy: float,
        angle_deg: float,
        edge_color: tuple[int, int, int],
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.003:
            return
        cw, ch = card_rgb.size
        if cw <= 0 or ch <= 0:
            return
        if abs(angle_deg) < 0.04:
            px = int(round(cx - cw * 0.5))
            py = int(round(cy - ch * 0.5))
            if alpha >= 0.996:
                self.img.paste(card_rgb, (px, py))
            else:
                m = Image.new("L", (cw, ch), int(round(alpha * 255.0)))
                self.img.paste(card_rgb, (px, py), m)
            return
        mask = Image.new("L", (cw, ch), 255)
        c_rot = card_rgb.rotate(-angle_deg, resample=R_BILINEAR, expand=True, fillcolor=edge_color)
        m_rot = mask.rotate(-angle_deg, resample=R_BILINEAR, expand=True, fillcolor=0)
        if alpha < 0.996:
            m_rot = m_rot.point(alpha_lut(alpha))
        rw, rh = c_rot.size
        self.img.paste(c_rot, (int(round(cx - rw * 0.5)), int(round(cy - rh * 0.5))), m_rot)

    def paste_rotated_text(
        self,
        fonts: FontBank,
        text: str,
        font: ImageFont.ImageFont,
        color: tuple[int, int, int],
        cx: float,
        cy: float,
        angle_deg: float,
        tracking: float = 0.0,
        alpha: float = 1.0,
    ) -> None:
        if not text or alpha <= 0.003:
            return
        if abs(angle_deg) < 0.04 and alpha >= 0.996:
            fonts.draw_text(self.draw, cx, cy, text, font, color, tracking=tracking, align="c", valign="m")
            return
        tw, th, _, _ = fonts.measure(text, font, tracking)
        pad = 18
        mw = max(4, int(math.ceil(tw)) + pad * 2)
        mh = max(4, int(math.ceil(th)) + pad * 2)
        m = Image.new("L", (mw, mh), 0)
        fonts.draw_text(ImageDraw.Draw(m), mw * 0.5, mh * 0.5, text, font, 255, tracking=tracking, align="c", valign="m")
        if abs(angle_deg) >= 0.04:
            m = m.rotate(-angle_deg, resample=R_BILINEAR, expand=True, fillcolor=0)
        if alpha < 0.996:
            m = m.point(alpha_lut(alpha))
        rw, rh = m.size
        px = int(round(cx - rw * 0.5))
        py = int(round(cy - rh * 0.5))
        x0, y0 = max(0, px), max(0, py)
        x1, y1 = min(W, px + rw), min(H, py + rh)
        if x1 <= x0 or y1 <= y0:
            return
        crop = m if (x0 == px and y0 == py and x1 == px + rw and y1 == py + rh) else m.crop((x0 - px, y0 - py, x1 - px, y1 - py))
        self.img.paste(color, (x0, y0, x1, y1), crop)


# ---------------------------------------------------------------------------
# Precomputed Grids, Paper Textures, Halftones & Bauhaus Tile Sprites
# ---------------------------------------------------------------------------
def _make_bauhaus_tile(size: int, kind: int, bg: tuple[int, int, int], fg: tuple[int, int, int], ac: tuple[int, int, int], rot_k: int) -> Image.Image:
    s2 = size * 2
    im = Image.new("RGB", (s2, s2), bg)
    d = ImageDraw.Draw(im)
    if kind == 0:
        d.pieslice([-s2, -s2, s2, s2], 0, 90, fill=fg)
        d.pieslice([-s2 // 2, -s2 // 2, s2 // 2, s2 // 2], 0, 90, fill=ac)
    elif kind == 1:
        d.polygon([(0, 0), (s2, 0), (0, s2)], fill=fg)
        r = s2 // 5
        d.ellipse([s2 * 3 // 4 - r, s2 * 3 // 4 - r, s2 * 3 // 4 + r, s2 * 3 // 4 + r], fill=ac)
    elif kind == 2:
        p = s2 // 8
        d.ellipse([p, p, s2 - p, s2 - p], fill=fg)
        p2 = s2 // 3
        d.ellipse([p2, p2, s2 - p2, s2 - p2], fill=ac)
    elif kind == 3:
        for i in range(4):
            y0 = int(i * s2 / 4)
            y1 = int((i + 0.5) * s2 / 4)
            d.rectangle([0, y0, s2, y1], fill=fg)
        d.rectangle([s2 * 3 // 4, 0, s2, s2], fill=ac)
    elif kind == 4:
        d.pieslice([0, s2 // 2, s2, s2 + s2 // 2], 180, 360, fill=fg)
        d.pieslice([0, -s2 // 2, s2, s2 // 2], 0, 180, fill=ac)
    else:
        t = s2 // 5
        m = s2 // 2
        d.rectangle([m - t, s2 // 8, m + t, s2 - s2 // 8], fill=fg)
        d.rectangle([s2 // 8, m - t, s2 - s2 // 8, m + t], fill=fg)
        d.rectangle([m - t, m - t, m + t, m + t], fill=ac)
    # Thin Swiss grid hair-border
    d.rectangle([0, 0, s2 - 1, 2], fill=BLACK)
    d.rectangle([0, 0, 2, s2 - 1], fill=BLACK)
    out = im.resize((size, size), R_BOX)
    if rot_k % 4:
        out = out.rotate(90 * (rot_k % 4))
    return out


class Assets:
    def __init__(self) -> None:
        coords = (np.arange(W, dtype=np.float32) + 0.5) - CX
        self.DX, self.DY = np.meshgrid(coords, coords)
        self.RR = np.hypot(self.DX, self.DY)
        self.THETA = np.arctan2(self.DY, self.DX)

        rng = np.random.default_rng(1958)
        coarse = rng.normal(0.0, 2.0, (H // 2, W // 2)).astype(np.float32)
        coarse = np.repeat(np.repeat(coarse, 2, axis=0), 2, axis=1)
        weave = rng.normal(0.0, 1.0, (H, 1)).astype(np.float32)
        fine = rng.normal(0.0, 1.6, (H, W)).astype(np.float32)
        grain = np.clip(coarse + weave + fine, -5.0, 5.0)
        self.grain_subtle = np.round(grain * 0.55).astype(np.int16)[..., None]

        self.bg_arr: dict[str, np.ndarray] = {}
        self.bg_img: dict[str, Image.Image] = {}
        for name, col, amp in (
            ("cream", CREAM, 0.95),
            ("black", BLACK, 0.40),
            ("red", RED, 0.58),
            ("blue", BLUE, 0.55),
            ("yellow", YELLOW, 0.65),
        ):
            base = np.empty((H, W, 3), dtype=np.int16)
            base[..., 0], base[..., 1], base[..., 2] = col
            g = np.round(grain * amp).astype(np.int16)[..., None]
            arr = np.clip(base + g, 0, 255).astype(np.uint8)
            self.bg_arr[name] = arr
            self.bg_img[name] = Image.fromarray(arr, mode="RGB")

        # Precomputed 45-degree rotated screenprint halftone masks
        inv_s2 = 0.70710678
        u = (self.DX + self.DY) * inv_s2
        v = (self.DY - self.DX) * inv_s2
        sp = 16.0
        dr = np.hypot((u % sp) - sp * 0.5, (v % sp) - sp * 0.5)

        g_br = np.clip(((self.DX + self.DY) / 1440.0 - 0.16) / 0.84, 0.0, 1.0)
        m_br = np.clip(0.5 + (g_br * 6.0 - dr) / 1.35, 0.0, 1.0)
        self.ht_br = Image.fromarray((m_br * 255.0).astype(np.uint8), mode="L")
        self.ht_tl = self.ht_br.rotate(180)

        g_rad = np.clip((self.RR - 430.0) / 520.0, 0.0, 1.0)
        m_rad = np.clip(0.5 + (g_rad * 5.2 - dr) / 1.35, 0.0, 1.0)
        self.ht_outer = Image.fromarray((m_rad * 255.0).astype(np.uint8), mode="L")

        # Precomputed 6x6 Bauhaus tile pairs for Act 2 flip matrix (2 states per cell)
        trng = np.random.default_rng(5202)
        combos = [
            (CREAM, BLACK, RED),
            (RED, CREAM, BLACK),
            (BLUE, CREAM, YELLOW),
            (YELLOW, BLACK, CREAM),
            (BLACK, CREAM, RED),
            (CREAM, BLUE, YELLOW),
            (BLACK, YELLOW, BLUE),
            (RED, BLACK, YELLOW),
        ]
        self.tiles_a: list[list[Image.Image]] = []
        self.tiles_b: list[list[Image.Image]] = []
        self.tiles_c: list[list[Image.Image]] = []
        for r in range(6):
            ra, rb, rc = [], [], []
            for c in range(6):
                bg, fg, ac = combos[(r * 3 + c * 5) % len(combos)]
                k0 = int(trng.integers(0, 6))
                rk0 = int(trng.integers(0, 4))
                ra.append(_make_bauhaus_tile(240, k0, bg, fg, ac, rk0))
                bg2, fg2, ac2 = combos[(r * 5 + c * 2 + 3) % len(combos)]
                rb.append(_make_bauhaus_tile(240, (k0 + 2) % 6, bg2, fg2, ac2, (rk0 + 1) % 4))
                bg3, fg3, ac3 = combos[(r * 2 + c * 7 + 1) % len(combos)]
                rc.append(_make_bauhaus_tile(240, (k0 + 4) % 6, bg3, fg3, ac3, (rk0 + 2) % 4))
            self.tiles_a.append(ra)
            self.tiles_b.append(rb)
            self.tiles_c.append(rc)

        # 3D Polyhedra geometry for Act 4
        self.oct_verts = np.array(
            [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]],
            dtype=np.float64,
        )
        self.oct_faces = (
            (0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
            (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5),
        )
        self.oct_colors = (RED, BLUE, YELLOW, CREAM, YELLOW, CREAM, RED, BLUE)

        self.cube_verts = (
            np.array([[sx, sy, sz] for sx in (-1.0, 1.0) for sy in (-1.0, 1.0) for sz in (-1.0, 1.0)], dtype=np.float64)
            * 0.42
        )
        self.cube_faces = (
            (4, 5, 7, 6), (0, 2, 3, 1),
            (2, 6, 7, 3), (0, 1, 5, 4),
            (1, 3, 7, 5), (0, 4, 6, 2),
        )

        cv = []
        for s1 in (-1.0, 1.0):
            for s2 in (-1.0, 1.0):
                cv.extend(((s1, s2, 0.0), (s1, 0.0, s2), (0.0, s1, s2)))
        self.cage_verts = np.array(cv, dtype=np.float64) / math.sqrt(2.0)
        edges = []
        for i in range(len(self.cage_verts)):
            for j in range(i + 1, len(self.cage_verts)):
                if abs(float(np.linalg.norm(self.cage_verts[i] - self.cage_verts[j])) - 1.0) < 1e-5:
                    edges.append((i, j))
        self.cage_edges = tuple(edges)

        ang = np.linspace(0.0, 2.0 * math.pi, 96, endpoint=False)
        self.unit_ring = np.stack([np.cos(ang), np.sin(ang), np.zeros_like(ang)], axis=1)


# ---------------------------------------------------------------------------
# Reusable Swiss Graphic Motifs & Persistent Architectural Chrome
# ---------------------------------------------------------------------------
def draw_monogram_f(cv: AACanvas, x: float, y: float, size: float, progress: float = 1.0) -> None:
    """Crisp iconic Constructivist 'F' emblem inside a square Ink Black badge."""
    p = clamp01(progress)
    if p <= 0.001 or size <= 2.0:
        return
    s = size
    # Outer Ink Black square frame
    cv.rect(x, y, x + s, y + s, BLACK)
    # Inner thin Paper Cream hairline frame
    pad = s * 0.055
    cv.rect_outline(x + pad, y + pad, x + s - pad, y + s - pad, max(1.5, s * 0.012), CREAM, alpha=0.85)

    # Stem (Signal Red) slides up from bottom
    p_stem = ease_out_expo(seg(p, 0.0, 0.45))
    sx0, sx1 = x + s * 0.19, x + s * 0.42
    sy0, sy1 = y + s * 0.17, y + s * 0.83
    cv.rect(sx0, lerp(sy1, sy0, p_stem), sx1, sy1, RED)

    # Top chamfered horizontal bar (Ochre Yellow) extends right
    p_top = ease_out_expo(seg(p, 0.18, 0.68))
    if p_top > 0.01:
        tx0 = x + s * 0.42
        tx1 = lerp(tx0, x + s * 0.82, p_top)
        ty0, ty1 = y + s * 0.17, y + s * 0.375
        ch = min(s * 0.065, max(0.0, tx1 - tx0) * 0.45)
        cv.poly([(tx0, ty0), (tx1 - ch, ty0), (tx1, ty0 + ch), (tx1, ty1), (tx0, ty1)], YELLOW)

    # Middle bar (Cobalt Blue) extends right
    p_mid = ease_out_expo(seg(p, 0.34, 0.84))
    if p_mid > 0.01:
        mx0 = x + s * 0.42
        mx1 = lerp(mx0, x + s * 0.72, p_mid)
        my0, my1 = y + s * 0.455, y + s * 0.635
        cv.rect(mx0, my0, mx1, my1, BLUE)

    # Registration disc (Paper Cream) pops in lower-right void
    p_dot = ease_out_back(seg(p, 0.52, 1.0), 1.35)
    if p_dot > 0.01:
        cv.circle(x + s * 0.73, y + s * 0.745, s * 0.074 * p_dot, CREAM)
        cv.circle(x + s * 0.73, y + s * 0.745, s * 0.025 * p_dot, BLACK)


def draw_chrome(cv: AACanvas, fonts: FontBank, frame: int, t: float, act_idx: int, dark: bool) -> None:
    """Minimal Swiss registration brackets, live clock telemetry & progress rail."""
    fg = CREAM if dark else BLACK
    faint = mix_rgb(BLACK if dark else CREAM, fg, 0.28)
    accent = YELLOW if dark else RED

    # Subtle outer corner L-brackets (decorative, outside SAFE=104 zone)
    m, ln, tk = 46, 26, 2
    for cx0, cy0, dx, dy in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
        hx0, hx1 = (cx0, cx0 + ln) if dx > 0 else (cx0 - ln, cx0)
        vy0, vy1 = (cy0, cy0 + ln) if dy > 0 else (cy0 - ln, cy0)
        cv.rect(hx0, cy0 - tk // 2, hx1, cy0 + (tk + 1) // 2, faint)
        cv.rect(cx0 - tk // 2, vy0, cx0 + (tk + 1) // 2, vy1, faint)

    # Top metadata strip (inside SAFE=104)
    f_mono = fonts.get("mono_bold", 18)
    cv.rect(SAFE, 134, W - SAFE, 136, faint)
    cv.rect(SAFE, 108, SAFE + 11, 119, accent)
    fonts.draw_text(cv.draw, SAFE + 20, 113, ACT_TITLES[act_idx], f_mono, fg, tracking=1.6, align="l", valign="m")
    clock_str = f"T {t:05.2f}S   F {frame:04d}/{TOTAL_FRAMES}"
    fonts.draw_text(cv.draw, W - SAFE, 113, clock_str, f_mono, fg, tracking=1.1, align="r", valign="m")

    # Bottom deterministic scrubber rail
    ry = H - SAFE + 8
    rw = W - 2 * SAFE
    cv.rect(SAFE, ry, W - SAFE, ry + 4, faint)
    prog = clamp01(t / DURATION)
    cv.rect(SAFE, ry, SAFE + rw * prog, ry + 4, accent)
    for b in ACT_BOUNDS:
        bx = SAFE + rw * (b / DURATION)
        cv.rect(bx - 1, ry - 4, bx + 1, ry + 8, fg)


# ---------------------------------------------------------------------------
# ACT 01 — Opening Grid Ignition (0.00s – 3.00s)
# ---------------------------------------------------------------------------
def render_act1(assets: Assets, fonts: FontBank, frame: int, t: float) -> Image.Image:
    img = assets.bg_img["cream"].copy()
    cv = AACanvas(img)

    # Subtle radial corner halftone fading in
    ht_a = 0.14 * ease_out_cubic(seg(t, 0.45, 1.10))
    if ht_a > 0.005:
        cv.paste_halftone(assets.ht_br, BLACK, alpha=ht_a)

    # Staggered 12x12 Swiss modular grid expanding from center
    grid_line = mix_rgb(CREAM, BLACK, 0.15)
    grid_bold = mix_rgb(CREAM, BLACK, 0.30)
    cell = (W - 2 * SAFE) / 12.0
    for i in range(13):
        dist = abs(i - 6)
        gp = ease_out_expo(seg(t, dist * 0.032, dist * 0.032 + 0.34))
        if gp <= 0.002:
            continue
        pos = SAFE + i * cell
        half_len = (W * 0.5 - SAFE) * gp
        col = grid_bold if i % 3 == 0 else grid_line
        tk = 2.0 if i % 3 == 0 else 1.0
        cv.rect(pos - tk * 0.5, CY - half_len, pos + tk * 0.5, CY + half_len, col)
        cv.rect(CX - half_len, pos - tk * 0.5, CX + half_len, pos + tk * 0.5, col)

    # Registration crosshairs snapping onto major 4x4 grid intersections
    for r in range(0, 13, 3):
        for c in range(0, 13, 3):
            cp = ease_out_cubic(seg(t, 0.10 + (r + c) * 0.014, 0.30 + (r + c) * 0.014))
            if cp > 0.02:
                gx, gy = SAFE + c * cell, SAFE + r * cell
                arm = 7.5 * cp
                cv.rect(gx - arm, gy - 1, gx + arm, gy + 1, BLACK)
                cv.rect(gx - 1, gy - arm, gx + 1, gy + arm, BLACK)

    # Diagonal jagged Constructivist slash ignition across frame (t=0.22..0.75)
    sp = ease_out_expo(seg(t, 0.20, 0.68))
    if sp > 0.005:
        shift = lerp(-1550.0, 0.0, sp)
        cv.poly(
            [
                (-120 + shift, 1240 - shift * 0.68),
                (1560 + shift, 100 - shift * 0.68),
                (1560 + shift, 235 - shift * 0.68),
                (-120 + shift, 1375 - shift * 0.68),
            ],
            RED,
            alpha=0.92,
        )
        cv.poly(
            [
                (-120 + shift, 1375 - shift * 0.68),
                (1560 + shift, 235 - shift * 0.68),
                (1560 + shift, 258 - shift * 0.68),
                (-120 + shift, 1398 - shift * 0.68),
            ],
            BLACK,
        )

    # Modular geometric poster tiles locking onto exact Swiss grid slots (t=0.45..1.25)
    bp = beat_pulse(t, 8.0)
    # 1) Top-left Cobalt Blue quarter-circle block (cols 0..4, rows 1..5)
    p_blue = ease_out_back(seg(t, 0.42, 0.82), 1.15)
    if p_blue > 0.01:
        bx0, by0 = SAFE, SAFE + cell * 0.9
        bw, bh = cell * 4.0, cell * 3.6
        dx = lerp(-bw - 140.0, 0.0, p_blue)
        cv.rect(bx0 + dx, by0, bx0 + dx + bw, by0 + bh, BLUE)
        cv.pieslice(bx0 + dx, by0 + bh, min(bw, bh) * 0.88, 270, 360, CREAM)
        cv.pieslice(bx0 + dx, by0 + bh, min(bw, bh) * 0.42, 270, 360, YELLOW)

    # 2) Top-right Ink Black aperture housing massive rotating/docking "5.2"
    p_blk = ease_out_expo(seg(t, 0.54, 0.96))
    if p_blk > 0.01:
        kx0, ky0 = SAFE + cell * 8.0, SAFE + cell * 0.9
        kw, kh = cell * 4.0, cell * 3.6
        cur_h = kh * p_blk
        cv.rect(kx0, ky0, kx0 + kw, ky0 + cur_h, BLACK)
        if p_blk > 0.45:
            ia = seg(p_blk, 0.45, 0.95)
            f52 = fonts.get("black", 156)
            ang = lerp(-14.0, 0.0, ease_out_back(seg(t, 0.66, 1.10), 1.2))
            cv.paste_rotated_text(fonts, "5.2", f52, CREAM, kx0 + kw * 0.5, ky0 + kh * 0.48, ang, tracking=-4, alpha=ia)
            cv.rect(kx0 + 26, ky0 + kh - 36, kx0 + kw - 26, ky0 + kh - 24, RED, alpha=ia)

    # 3) Middle-top Ochre Yellow stepped bar card (cols 4..8)
    p_yel = ease_out_expo(seg(t, 0.64, 1.05))
    if p_yel > 0.01:
        yx0, yy0 = SAFE + cell * 4.0, SAFE + cell * 0.9
        yw, yh = cell * 4.0, cell * 3.6
        dy = lerp(-420.0, 0.0, p_yel)
        cv.rect(yx0, yy0 + dy, yx0 + yw, yy0 + dy + yh, YELLOW)
        for s in range(5):
            st_p = ease_out_cubic(seg(t, 0.78 + s * 0.04, 1.08 + s * 0.04))
            bar_w = (yw - 56) * (0.35 + 0.16 * s) * st_p
            by = yy0 + dy + 44 + s * 56
            cv.rect(yx0 + 28, by, yx0 + 28 + bar_w, by + 30, BLACK)

    # 4) Central pristine Paper Cream typography band framing "FABLE 5.2 ARCHIVE"
    p_band = ease_out_expo(seg(t, 0.88, 1.32))
    band_y0, band_y1 = 596.0, 1020.0
    if p_band > 0.01:
        cur_w = (W - 2 * SAFE) * p_band
        cv.rect(SAFE, band_y0, SAFE + cur_w, band_y1, CREAM)
        cv.rect(SAFE, band_y0, SAFE + cur_w, band_y0 + 8, BLACK)
        cv.rect(SAFE, band_y1 - 8, SAFE + cur_w, band_y1, BLACK)

    # Staggered kinetic display typography inside masked central band
    p_fable = ease_out_expo(seg(t, 1.02, 1.48))
    if p_fable > 0.01:
        card = Image.new("RGB", (W - 2 * SAFE, 224), CREAM)
        cd = ImageDraw.Draw(card)
        f_sz = fonts.fit_size("black", "FABLE", 860, 212, tracking=-6)
        f_main = fonts.get("black", f_sz)
        slide_y = lerp(225.0, 112.0, p_fable)
        fonts.draw_text(cd, 22, slide_y, "FABLE", f_main, BLACK, tracking=-6, align="l", valign="m")
        # Red stamp block on right of FABLE
        p_tag = ease_out_back(seg(t, 1.24, 1.64), 1.25)
        if p_tag > 0.01:
            tw_box = 286 * p_tag
            th_box = 152 * p_tag
            tcx, tcy = (W - 2 * SAFE) - 168, 112.0
            cd.rectangle(
                [int(tcx - tw_box * 0.5), int(tcy - th_box * 0.5), int(tcx + tw_box * 0.5), int(tcy + th_box * 0.5)],
                fill=RED,
            )
            if p_tag > 0.5:
                fonts.draw_text(cd, tcx, tcy, "V5.2", fonts.get("black", 88), CREAM, tracking=-2, align="c", valign="m")
        img.paste(card, (SAFE, 622))

    p_arch = ease_out_expo(seg(t, 1.38, 1.82))
    if p_arch > 0.01:
        card2 = Image.new("RGB", (W - 2 * SAFE, 134), CREAM)
        cd2 = ImageDraw.Draw(card2)
        cd2.rectangle([0, 0, W - 2 * SAFE, 4], fill=BLACK)
        a_sz = fonts.fit_size("bold", "ARCHIVE", 740, 86, tracking=20)
        sx = lerp(-560.0, 26.0, p_arch)
        fonts.draw_text(cd2, sx, 70, "ARCHIVE", fonts.get("bold", a_sz), BLACK, tracking=20, align="l", valign="m")
        # Live blinking-style (beat-driven) blue badge
        b_col = BLUE if int(t * 2) % 2 == 0 else BLACK
        cd2.rectangle([824, 34, W - 2 * SAFE - 22, 104], fill=b_col)
        fonts.draw_text(
            cd2,
            (824 + W - 2 * SAFE - 22) * 0.5,
            69,
            "CODE AS CINEMA",
            fonts.get("mono_bold", 26),
            CREAM,
            tracking=2.0,
            align="c",
            valign="m",
        )
        img.paste(card2, (SAFE, 862))

    # Bottom deterministic waveform & specification bar (t=1.25..2.65)
    p_bot = ease_out_expo(seg(t, 1.28, 1.78))
    if p_bot > 0.01:
        by0, by1 = 1072.0, 1268.0
        bw = (W - 2 * SAFE) * p_bot
        cv.rect(SAFE, by0, SAFE + bw, by1, BLACK)
        if p_bot > 0.55:
            ba = seg(p_bot, 0.55, 1.0)
            # Live vectorized deterministic wave strip
            wx0, wx1 = SAFE + 36, SAFE + 720
            wcy = (by0 + by1) * 0.5
            pts = []
            for k in range(65):
                u = k / 64.0
                px = lerp(wx0, wx1, u)
                val = (
                    0.55 * math.sin(u * 4.0 * math.pi + t * 7.0)
                    + 0.28 * math.sin(u * 11.0 * math.pi - t * 12.0)
                    + 0.17 * math.cos(u * 19.0 * math.pi + t * 5.0)
                )
                amp = (48.0 + 14.0 * bp) * math.sin(u * math.pi) ** 0.45
                pts.append((px, wcy + val * amp))
            cv.rect(wx0, wcy - 1, wx1, wcy + 1, mix_rgb(BLACK, CREAM, 0.28), alpha=ba)
            cv.polyline(pts, YELLOW, width=4.0, alpha=ba)
            # Right factual telemetry stack
            rx = SAFE + 772
            cv.rect(rx - 22, by0 + 28, rx - 18, by1 - 28, RED, alpha=ba)
            fm = fonts.get("mono_bold", 22)
            fonts.draw_text(cv.draw, rx, by0 + 48, "1440 x 1440 PX · 1:1", fm, CREAM, tracking=1.4, valign="m")
            fonts.draw_text(cv.draw, rx, by0 + 98, "60.00 FPS · 1080 FRAMES", fm, YELLOW, tracking=1.4, valign="m")
            fonts.draw_text(cv.draw, rx, by0 + 148, "f(t) = frame / 60.0 -> RGB", fm, CREAM, tracking=1.2, valign="m")

    # Small red geometric accent triangle sliding in on beat 4 (2.00s)
    p_tri = ease_out_expo(seg(t, 1.98, 2.28))
    if p_tri > 0.01:
        sz = 72 * p_tri
        cv.poly([(W - SAFE, 1072), (W - SAFE - sz, 1072), (W - SAFE, 1072 + sz)], RED)

    draw_chrome(cv, fonts, frame, t, 0, dark=False)

    # Transition Out (2.65s -> 3.00s): Jagged diagonal Ink Black + Signal Red blade wipe
    tp = seg(t, 2.65, 2.98)
    if tp > 0.0:
        te = ease_in_out_cubic(tp)
        # Leading red edge sweeps diagonally from top-right to bottom-left
        d_shift = lerp(1720.0, -1720.0, te)
        jag_r = []
        jag_k = []
        steps = 8
        for i in range(steps + 1):
            u = i / steps
            bx = lerp(-240.0, 1680.0, u) + d_shift * 0.72
            by = lerp(-240.0, 1680.0, u) - d_shift * 0.72
            tooth = 92.0 if (i % 2 == 0) else -42.0
            jag_r.append((bx - tooth, by + tooth))
            jag_k.append((bx - tooth + 110.0, by + tooth - 110.0))
        poly_r = jag_r + [(2200.0, 2200.0), (2200.0, -800.0), (-800.0, -800.0)]
        poly_k = jag_k + [(2200.0, 2200.0), (2200.0, -800.0), (-800.0, -800.0)]
        cv.poly(poly_r, RED)
        cv.poly(poly_k, BLACK)
        if tp >= 0.99:
            return assets.bg_img["black"].copy()

    return img


# ---------------------------------------------------------------------------
# ACT 02 — Pattern Burst (3.00s – 6.50s)
# ---------------------------------------------------------------------------
def _render_star_field(assets: Assets, phase_shift: float, rot_rad: float, pulse: float) -> np.ndarray:
    n = 8
    period = 2.0 * math.pi / n
    half = period * 0.5
    r_out = 1.0
    r_in = 0.57 + 0.045 * pulse
    a = np.abs(((assets.THETA - rot_rad) % period) - half)
    d_star = assets.RR * (r_in * np.sin(half - a) + r_out * np.sin(a)) / (r_out * r_in * math.sin(half))
    step = 96.0
    u = d_star / step - phase_shift
    idx = np.floor(u).astype(np.int32)
    frac = u - idx
    k = len(STAR_PAL)
    arr = STAR_PAL[idx % k].copy()
    aa = 0.028
    edge = frac < aa
    if np.any(edge):
        w = (frac[edge] / aa)[:, None]
        cp = STAR_PAL[(idx[edge] - 1) % k].astype(np.float32)
        cc = arr[edge].astype(np.float32)
        arr[edge] = (cp * (1.0 - w) + cc * w + 0.5).astype(np.uint8)
    return arr


def _render_bauhaus_matrix(assets: Assets, fonts: FontBank, t: float) -> Image.Image:
    img = assets.bg_img["black"].copy()
    cell = 240
    lt = t - 4.75
    for r in range(6):
        for c in range(6):
            delay = (r + c) * 0.042
            # Two crisp mechanical Solari flip waves at t=5.00s and t=5.65s
            f1 = seg(lt, 0.16 + delay, 0.52 + delay)
            f2 = seg(lt, 0.78 + delay, 1.14 + delay)
            if f2 > 0.0:
                p = ease_in_out_cubic(f2)
                src = assets.tiles_b[r][c] if p < 0.5 else assets.tiles_c[r][c]
                sx = abs(math.cos(math.pi * p))
            elif f1 > 0.0:
                p = ease_in_out_cubic(f1)
                src = assets.tiles_a[r][c] if p < 0.5 else assets.tiles_b[r][c]
                sx = abs(math.cos(math.pi * p))
            else:
                src = assets.tiles_a[r][c]
                sx = 1.0
            x0, y0 = c * cell, r * cell
            if sx >= 0.995:
                img.paste(src, (x0, y0))
            elif sx > 0.02:
                nw = max(2, int(round(cell * sx)))
                strip = src.resize((nw, cell), R_BILINEAR)
                img.paste(strip, (x0 + (cell - nw) // 2, y0))

    cv = AACanvas(img)
    # Clean central Swiss poster card overlaying the pulsing Bauhaus tile mosaic
    pc = ease_out_back(seg(t, 4.92, 5.26), 1.18)
    if pc > 0.02:
        cw = 980.0 * pc
        ch = 408.0 * pc
        x0, y0 = CX - cw * 0.5, CY - ch * 0.5
        # Hard graphic offset drop block
        cv.rect(x0 + 20 * pc, y0 + 20 * pc, x0 + cw + 20 * pc, y0 + ch + 20 * pc, BLACK)
        cv.rect(x0, y0, x0 + cw, y0 + ch, CREAM)
        cv.rect_outline(x0, y0, x0 + cw, y0 + ch, max(2, 10 * pc), BLACK)
        cv.rect(x0, y0, x0 + 26 * pc, y0 + ch, RED)
        if pc > 0.55:
            ta = seg(pc, 0.55, 0.95)
            f_num = fonts.get("black", 142)
            f_sub = fonts.get("bold", 42)
            f_tag = fonts.get("mono_bold", 23)
            cv.paste_rotated_text(fonts, "1080", f_num, BLACK, CX + 12, CY - 78, 0.0, tracking=-4, alpha=ta)
            cv.paste_rotated_text(fonts, "DETERMINISTIC FRAMES", f_sub, BLACK, CX + 12, CY + 42, 0.0, tracking=6, alpha=ta)
            cv.rect(CX - 280, CY + 96, CX + 304, CY + 148, YELLOW, alpha=ta)
            cv.paste_rotated_text(fonts, "ZERO MANUAL KEYFRAMES · PURE MATH", f_tag, BLACK, CX + 12, CY + 122, 0.0, tracking=1.4, alpha=ta)
    return img


def render_act2(assets: Assets, fonts: FontBank, frame: int, t: float) -> Image.Image:
    bp = beat_pulse(t, 7.5)
    lt = t - 3.0

    if t < 5.05:
        phase = lt * 2.65 + 0.14 * (1.0 - bp)
        rot = lt * 0.42 + 0.06 * math.sin(lt * math.pi * 2.0)
        star_arr = _render_star_field(assets, phase, rot, bp)

        # Opening iris reveal from Act 1's Ink Black transition (3.00s -> 3.34s)
        open_p = ease_out_expo(seg(t, 3.00, 3.34))
        if open_p < 0.999:
            r_lim = open_p * 1120.0
            outside = assets.RR > r_lim
            star_arr[outside] = BLACK

        img = Image.fromarray(star_arr, mode="RGB")
        cv = AACanvas(img)

        # Contrasting diagonal corner shards pulsing on beat for parallax depth
        shard = 195.0 + 34.0 * bp
        s_in = ease_out_expo(seg(t, 3.12, 3.55))
        d = shard * s_in
        if d > 2.0:
            cv.poly([(0, 0), (d * 1.45, 0), (0, d * 1.45)], BLACK)
            cv.poly([(0, 0), (d * 0.72, 0), (0, d * 0.72)], RED)
            cv.poly([(W, H), (W - d * 1.45, H), (W, H - d * 1.45)], BLACK)
            cv.poly([(W, H), (W - d * 0.72, H), (W, H - d * 0.72)], YELLOW)
            cv.poly([(W, 0), (W - d, 0), (W, d)], BLUE)
            cv.poly([(0, H), (d, H), (0, H - d)], BLUE)

        # Central framed Bauhaus Cinema Shutter Aperture (pushes gently closer!)
        fp = ease_out_back(seg(t, 3.08, 3.50), 1.2)
        push = lerp(1.0, 1.18, ease_in_out_cubic(seg(t, 3.2, 4.75)))
        fs = 486.0 * fp * push
        if fs > 8.0:
            fx0, fy0 = CX - fs * 0.5, CY - 34 - fs * 0.5
            # Hard offset shadow + outer Ink Black frame + Paper Cream matte
            cv.rect(fx0 + 22, fy0 + 22, fx0 + fs + 22, fy0 + fs + 22, BLACK)
            cv.rect(fx0, fy0, fx0 + fs, fy0 + fs, BLACK)
            ins = fs * 0.055
            cv.rect(fx0 + ins, fy0 + ins, fx0 + fs - ins, fy0 + fs - ins, CREAM)

            # Inner rotating cinema shutter wheel (Maltese-cross / 3-blade sector)
            scy = CY - 34
            sr = fs * 0.36
            cv.circle(CX, scy, sr, RED)
            spin = lt * 165.0
            for b in range(3):
                a0 = spin + b * 120.0
                cv.pieslice(CX, scy, sr * 0.94, a0, a0 + 54.0, BLACK)
            cv.ring(CX, scy, sr, max(3.0, fs * 0.022), BLACK)
            cv.circle(CX, scy, sr * 0.42, YELLOW)
            cv.circle(CX, scy, sr * 0.21, CREAM)
            cv.circle(CX, scy, sr * 0.085, BLUE)
            # Crisp film-gate crosshair ticks
            arm = sr * 1.10
            cv.rect(CX - arm, scy - 2, CX - sr * 0.5, scy + 2, BLACK)
            cv.rect(CX + sr * 0.5, scy - 2, CX + arm, scy + 2, BLACK)
            cv.rect(CX - 2, scy - arm, CX + 2, scy - sr * 0.5, BLACK)
            cv.rect(CX - 2, scy + sr * 0.5, CX + 2, scy + arm, BLACK)
            # Sprocket notches on left & right edge of frame
            for k in range(5):
                sy = fy0 + ins + (fs - 2 * ins) * (k + 0.5) / 5.0
                cv.rect(fx0 + 5, sy - 9, fx0 + ins - 5, sy + 9, CREAM)
                cv.rect(fx0 + fs - ins + 5, sy - 9, fx0 + fs - 5, sy + 9, CREAM)

        # Crisp readable bottom title plaque
        lp = ease_out_expo(seg(t, 3.30, 3.68))
        if lp > 0.02:
            pw, ph = 660.0 * lp, 96.0
            px0, py0 = CX - pw * 0.5, 1072.0
            cv.rect(px0 + 12, py0 + 12, px0 + pw + 12, py0 + ph + 12, RED)
            cv.rect(px0, py0, px0 + pw, py0 + ph, BLACK)
            if lp > 0.6:
                la = seg(lp, 0.6, 1.0)
                cv.paste_rotated_text(
                    fonts,
                    "60 FRAMES PER SECOND",
                    fonts.get("bold", 40),
                    CREAM,
                    CX,
                    py0 + ph * 0.5,
                    0.0,
                    tracking=4.0,
                    alpha=la,
                )

        # Expanding Signal Red diamond wipe transitioning into 6x6 Bauhaus grid (4.70s -> 5.05s)
        dp = seg(t, 4.70, 5.05)
        if dp > 0.0:
            de = ease_in_out_cubic(dp)
            if de > 0.22:
                mat_img = _render_bauhaus_matrix(assets, fonts, t)
                r_inner = max(0.0, (de - 0.22) / 0.78) * 1580.0
                r_outer = de * 1680.0
                manh = np.abs(assets.DX) + np.abs(assets.DY)
                cur = np.asarray(img).copy()
                cur[manh < r_outer] = RED
                if r_inner > 1.0:
                    m_in = manh < r_inner
                    cur[m_in] = np.asarray(mat_img)[m_in]
                img = Image.fromarray(cur, mode="RGB")
            else:
                r_outer = de * 1680.0
                cv.poly([(CX, CY - r_outer), (CX + r_outer, CY), (CX, CY + r_outer), (CX - r_outer, CY)], RED)
    else:
        img = _render_bauhaus_matrix(assets, fonts, t)

    cv = AACanvas(img)
    draw_chrome(cv, fonts, frame, t, 1, dark=True)

    # Transition Out (6.15s -> 6.50s): 4 staggered vertical Ink Black guillotine columns
    gp = seg(t, 6.15, 6.47)
    if gp > 0.0:
        cols = 4
        cw = W / cols
        for i in range(cols):
            cp = ease_in_cubic(seg(gp, i * 0.11, i * 0.11 + 0.64))
            if cp <= 0.001:
                continue
            ch = H * cp
            x0, x1 = i * cw, (i + 1) * cw + 1
            lead = (RED, YELLOW, BLUE, RED)[i]
            if i % 2 == 0:
                cv.rect(x0, 0, x1, ch + 18, lead)
                cv.rect(x0, 0, x1, ch, BLACK)
            else:
                cv.rect(x0, H - ch - 18, x1, H, lead)
                cv.rect(x0, H - ch, x1, H, BLACK)
        if gp >= 0.99:
            return assets.bg_img["black"].copy()

    return img


# ---------------------------------------------------------------------------
# ACT 03 — Kinetic Thesis: "CODE AS CINEMA" (6.50s – 10.50s)
# ---------------------------------------------------------------------------
def _draw_chain_line(cv: AACanvas, x0: float, y0: float, x1: float, y1: float, step: float, phase: float, col: tuple[int, int, int]) -> None:
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 1.0:
        return
    ux, uy = dx / dist, dy / dist
    ang = math.degrees(math.atan2(dy, dx))
    n = int(dist / step) + 2
    off = phase % step
    for i in range(n):
        d = i * step + off - step
        if -step <= d <= dist + step:
            px, py = x0 + ux * d, y0 + uy * d
            if i % 2 == 0:
                cv.rot_rect(px, py, step * 0.72, 16.0, ang, col, alpha=0.22)
                cv.rot_rect(px, py, step * 0.44, 6.0, ang, CREAM, alpha=0.85)
            else:
                cv.circle(px, py, 6.5, col, alpha=0.28)


def _render_thesis_poster(assets: Assets, fonts: FontBank, t: float) -> Image.Image:
    img = assets.bg_img["cream"].copy()
    cv = AACanvas(img)

    # Subtle archival halftone washes in opposing corners
    cv.paste_halftone(assets.ht_tl, BLUE, alpha=0.16)
    cv.paste_halftone(assets.ht_br, RED, alpha=0.16)

    # Light background Swiss vertical column guides
    guide = mix_rgb(CREAM, BLACK, 0.10)
    for i in range(7):
        gx = SAFE + i * (W - 2 * SAFE) / 6.0
        cv.rect(gx, SAFE, gx + 1, H - SAFE, guide)

    lt = max(0.0, t - 7.50)
    bp = beat_pulse(t, 8.5)
    drift = math.sin(lt * 1.4) * 5.0

    # Radiating diagonal constructivist connector struts + moving chain links
    cp = ease_out_expo(seg(t, 7.45, 8.05))
    if cp > 0.01:
        _draw_chain_line(cv, 60, 210, 1380, 1140, 56.0, lt * 34.0, BLACK)
        _draw_chain_line(cv, 1380, 220, 60, 1130, 56.0, -lt * 34.0, BLACK)
        for ang, col, w in ((-32, RED, 9), (32, BLUE, 9), (-16, YELLOW, 6), (16, BLACK, 5)):
            rad = math.radians(ang)
            r_max = 980.0 * cp
            cv.polyline(
                [
                    (CX - math.cos(rad) * r_max, 655 - math.sin(rad) * r_max),
                    (CX + math.cos(rad) * r_max, 655 + math.sin(rad) * r_max),
                ],
                col,
                width=w,
                alpha=0.26,
            )

    # Kicker stamp at y=224
    kp = ease_out_expo(seg(t, 7.52, 7.82))
    if kp > 0.01:
        kw = 284.0 * kp
        cv.rect(CX - kw * 0.5, 202, CX + kw * 0.5, 246, CREAM)
        cv.rect_outline(CX - kw * 0.5, 202, CX + kw * 0.5, 246, 3, BLACK)
        if kp > 0.55:
            cv.paste_rotated_text(fonts, "THESIS // 03", fonts.get("mono_bold", 22), BLACK, CX, 224, 0.0, tracking=3.0)

    # ROW 1: Giant cutout poster word "CODE" (centered y=410, 4 distinct Constructivist tiles)
    code_specs = [
        ("C", None, BLACK, BLUE, -2.8, 0.00),
        ("O", RED, CREAM, BLACK, 2.3, 0.055),
        ("D", YELLOW, BLACK, BLACK, -1.7, 0.110),
        ("E", BLACK, CREAM, RED, 2.5, 0.165),
    ]
    tile_w, tile_h, gap = 250, 254, 24
    total_w = 4 * tile_w + 3 * gap
    start_x = CX - total_w * 0.5 + tile_w * 0.5
    f_code = fonts.get("black", 214)

    for i, (ch, bg, fg, accent, base_ang, dly) in enumerate(code_specs):
        p = ease_out_back(seg(t, 7.48 + dly, 7.84 + dly), 1.24)
        if p <= 0.01:
            continue
        tx = start_x + i * (tile_w + gap)
        ty = lerp(240.0, 410.0, p) + (drift * 0.35 if i % 2 == 0 else -drift * 0.35)
        ang = lerp(base_ang * 4.5, base_ang, p)
        if bg is None:
            # Bare cutout glyph anchored by crisp Cobalt underline slab
            cv.rot_rect(tx + 8, ty + 114, 198, 22, ang, accent, alpha=clamp01(p))
            cv.paste_rotated_text(fonts, ch, f_code, fg, tx, ty - 6, ang, alpha=clamp01(p))
        else:
            card = Image.new("RGB", (tile_w, tile_h), bg)
            cd = ImageDraw.Draw(card)
            if bg == YELLOW:
                cd.rectangle([0, 0, tile_w - 1, tile_h - 1], outline=BLACK, width=9)
            elif bg == BLACK:
                cd.rectangle([0, tile_h - 18, tile_w, tile_h], fill=accent)
            fonts.draw_text(cd, tile_w * 0.5, tile_h * 0.5 - 4, ch, f_code, fg, align="c", valign="m")
            cv.rot_rect(tx + 12, ty + 12, tile_w, tile_h, ang, BLACK, alpha=0.92 * clamp01(p))
            cv.paste_rotated_card(card, tx, ty, ang, edge_color=BLACK if bg == YELLOW else bg, alpha=clamp01(p))

    # ROW 2: Central "AS" inside Cobalt Blue Constructivist seal + flanking arrows (y=655)
    p_as = ease_out_back(seg(t, 7.84, 8.18), 1.32)
    if p_as > 0.01:
        # Brief tasteful 4-frame badge accent pulse on beat 19 (9.50s)
        flash = 9.50 <= t < 9.58
        seal_bg = RED if flash else BLUE
        seal_fg = YELLOW if flash else CREAM
        r_seal = (92.0 + 4.5 * bp) * p_as

        # Flanking directional connector bars
        bar_w = 372.0 * ease_out_expo(seg(t, 7.90, 8.22))
        cv.rect(CX - 122 - bar_w, 650, CX - 122, 660, BLACK)
        cv.rect(CX + 122, 650, CX + 122 + bar_w, 660, BLACK)
        if bar_w > 40:
            cv.poly([(CX - 122, 655), (CX - 146, 639), (CX - 146, 671)], RED)
            cv.poly([(CX + 122, 655), (CX + 146, 639), (CX + 146, 671)], RED)

        cv.star(CX, 655, r_seal * 1.12, r_seal * 0.96, 16, lt * 18.0, BLACK)
        cv.circle(CX, 655, r_seal * 0.96, seal_bg)
        cv.ring(CX, 655, r_seal * 0.80, 3.0, CREAM)
        if p_as > 0.45:
            cv.paste_rotated_text(fonts, "AS", fonts.get("black", 96), seal_fg, CX, 655, 0.0, tracking=2.0)

    # ROW 3: Massive skewed Ink Black ribbon bar housing masked "CINEMA" (y=890)
    p_rib = ease_out_expo(seg(t, 8.10, 8.46))
    if p_rib > 0.01:
        rw, rh = 1136, 214
        cur_ang = lerp(3.2, -1.2, p_rib)
        rcx = lerp(CX + 1180.0, CX, p_rib)
        rcy = 890.0
        # Offset Ochre Yellow shadow slab
        cv.rot_rect(rcx + 15, rcy + 15, rw, rh, cur_ang, YELLOW)
        rib = Image.new("RGB", (rw, rh), BLACK)
        rd = ImageDraw.Draw(rib)
        rd.rectangle([0, 0, 22, rh], fill=RED)
        rd.rectangle([rw - 22, 0, rw, rh], fill=BLUE)
        p_txt = ease_out_expo(seg(t, 8.20, 8.58))
        word = "CINEMA"
        cols = (CREAM, RED, CREAM, CREAM, CREAM, YELLOW)
        c_sz = fonts.fit_size("black", word, 990, 174, tracking=14)
        f_cin = fonts.get("black", c_sz)
        tw, _, _, ft = fonts.measure(word, f_cin, tracking=14)
        _, th, _, _ = fonts.measure(word, f_cin, tracking=14)
        gx = (rw - tw) * 0.5
        gy_base = (rh - th) * 0.5 - ft
        for idx, ch in enumerate(word):
            cp_ch = ease_out_expo(seg(t, 8.18 + idx * 0.032, 8.50 + idx * 0.032))
            sy = gy_base + lerp(190.0, 0.0, cp_ch)
            rd.text((gx, sy), ch, font=f_cin, fill=cols[idx])
            gx += fonts.glyph_advance(f_cin, ch) + 14.0
        cv.paste_rotated_card(rib, rcx, rcy, cur_ang, edge_color=BLACK)

    # ROW 4: Three sequential factual descriptor badges (beats 17, 18, 19 -> 8.50, 9.00, 9.50)
    badges = (
        ("01", "PURE MATH", RED, 8.55),
        ("02", "EXACT TIMING", BLUE, 8.95),
        ("03", "INFINITE REPLAY", YELLOW, 9.35),
    )
    bw, bh, bgap = 356.0, 78.0, 34.0
    bx_start = CX - (3 * bw + 2 * bgap) * 0.5
    f_num = fonts.get("mono_bold", 22)
    f_lbl = fonts.get("bold", 26)
    for i, (num, lbl, col, t0) in enumerate(badges):
        bp_i = ease_out_back(seg(t, t0, t0 + 0.28), 1.15)
        if bp_i <= 0.01:
            continue
        bx = bx_start + i * (bw + bgap)
        by = lerp(1176.0, 1072.0, bp_i)
        cv.rect(bx + 7, by + 7, bx + bw + 7, by + bh + 7, BLACK, alpha=clamp01(bp_i))
        cv.rect(bx, by, bx + bw, by + bh, CREAM, alpha=clamp01(bp_i))
        cv.rect_outline(bx, by, bx + bw, by + bh, 3.5, BLACK, alpha=clamp01(bp_i))
        cv.rect(bx, by, bx + 62, by + bh, col, alpha=clamp01(bp_i))
        n_col = BLACK if col == YELLOW else CREAM
        fonts.draw_text(cv.draw, bx + 31, by + bh * 0.5, num, f_num, n_col, align="c", valign="m")
        fonts.draw_text(cv.draw, bx + 80, by + bh * 0.5, lbl, f_lbl, BLACK, tracking=1.2, align="l", valign="m")

    # Crisp factual equation footer
    ep = ease_out_cubic(seg(t, 8.75, 9.15))
    if ep > 0.01:
        cv.paste_rotated_text(
            fonts,
            "EVERY PIXEL COMPUTED FROM  t = frame / 60.0",
            fonts.get("mono_bold", 21),
            BLACK,
            CX,
            1214,
            0.0,
            tracking=1.8,
            alpha=ep,
        )

    return img


def render_act3(assets: Assets, fonts: FontBank, frame: int, t: float) -> Image.Image:
    # 6.50s -> 7.50s: Stark minimal Ink Black contrast break with white aperture silhouette
    if t < 7.62:
        brk = assets.bg_img["black"].copy()
        cb = AACanvas(brk)
        lt = t - 6.50
        p_in = ease_out_expo(seg(lt, 0.02, 0.44))
        # Fine radiating hairlines
        cb.batch(
            CREAM,
            (0, 0, W, H),
            lambda d, x0, y0: [
                d.line(
                    [
                        ((CX + math.cos(math.radians(a)) * 210 - x0) * 2, (CY + math.sin(math.radians(a)) * 210 - y0) * 2),
                        ((CX + math.cos(math.radians(a)) * (210 + 420 * p_in) - x0) * 2, (CY + math.sin(math.radians(a)) * (210 + 420 * p_in) - y0) * 2),
                    ],
                    fill=255,
                    width=3,
                )
                for a in range(0, 360, 30)
            ],
            alpha=0.22 * p_in,
        )
        # Isolated stark white film-aperture eye silhouette
        r_eye = 188.0 * p_in
        if r_eye > 2.0:
            cb.poly(
                [(CX, CY - r_eye * 0.92), (CX + r_eye * 1.48, CY), (CX, CY + r_eye * 0.92), (CX - r_eye * 1.48, CY)],
                CREAM,
            )
            cb.circle(CX, CY, r_eye * 0.56, BLACK)
            iris = r_eye * (0.30 + 0.08 * beat_pulse(t, 10.0))
            cb.circle(CX, CY, iris, RED)
            cb.circle(CX, CY, iris * 0.34, CREAM)
        ta = ease_out_cubic(seg(lt, 0.16, 0.42)) * (1.0 - seg(lt, 0.78, 0.96))
        if ta > 0.01:
            cb.paste_rotated_text(
                fonts,
                "f(frame / 60.0)  ->  RGB",
                fonts.get("mono_bold", 28),
                CREAM,
                CX,
                CY + 286,
                0.0,
                tracking=3.0,
                alpha=ta,
            )

        # Shared-element expanding diamond bursts straight into the bright poster thesis (7.30 -> 7.62)
        op = seg(t, 7.30, 7.62)
        if op > 0.0:
            oe = ease_in_out_cubic(op)
            poster = _render_thesis_poster(assets, fonts, t)
            d_val = np.abs(assets.DX) * 0.68 + np.abs(assets.DY)
            r_out = lerp(172.0, 1520.0, oe)
            r_in = max(0.0, r_out - 62.0 * (1.0 - oe))
            arr = np.asarray(brk).copy()
            arr[d_val < r_out] = RED
            if r_in > 1.0:
                m = d_val < r_in
                arr[m] = np.asarray(poster)[m]
            img = Image.fromarray(arr, mode="RGB")
            dark_chrome = oe < 0.55
        else:
            img = brk
            dark_chrome = True
    else:
        img = _render_thesis_poster(assets, fonts, t)
        dark_chrome = False

    cv = AACanvas(img)
    draw_chrome(cv, fonts, frame, t, 2, dark=dark_chrome)

    # Transition Out (10.10s -> 10.50s): Three overlapping expanding circular spotlight discs
    sp = seg(t, 10.10, 10.48)
    if sp > 0.0:
        se = ease_in_out_cubic(sp)
        spots = (
            (380.0, 420.0, seg(se, 0.00, 0.72), BLUE),
            (1080.0, 980.0, seg(se, 0.08, 0.78), YELLOW),
            (CX, CY, seg(se, 0.18, 1.00), BLACK),
        )
        for sx, sy, p_s, col in spots:
            if p_s > 0.002:
                cv.circle(sx, sy, ease_in_cubic(p_s) * 1160.0, col)
        if sp >= 0.99:
            return assets.bg_img["black"].copy()

    return img


# ---------------------------------------------------------------------------
# ACT 04 — Hero Geometric Prism / Orbital Machine (10.50s – 14.50s)
# ---------------------------------------------------------------------------
def _rot_matrix(rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return mz @ my @ mx


def _project(pts3: np.ndarray, cam_d: float = 6.2, focal: float = 1640.0, cy_off: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    denom = np.maximum(0.5, cam_d - pts3[:, 2])
    sx = CX + pts3[:, 0] * (focal / denom)
    sy = (CY + cy_off) - pts3[:, 1] * (focal / denom)
    return sx, sy


def _render_prism_stage(assets: Assets, fonts: FontBank, t: float, blueprint: bool) -> Image.Image:
    lt = t - 10.50
    bp = beat_pulse(t, 7.2)

    if blueprint:
        img = assets.bg_img["black"].copy()
        cv = AACanvas(img)
        ring_col = mix_rgb(BLACK, BLUE, 0.55)
        for rad in (220, 360, 500, 640):
            cv.ring(CX, CY, rad, 1.8, ring_col)
        cv.rect(SAFE, CY - 1, W - SAFE, CY + 1, mix_rgb(BLACK, CREAM, 0.16))
        cv.rect(CX - 1, SAFE, CX + 1, H - SAFE, mix_rgb(BLACK, CREAM, 0.16))
        return img

    # Dramatic graphic poster split stage (transitions boldly to Signal Red / Black at beat 24 = 12.00s)
    split_p = ease_out_expo(seg(t, 11.88, 12.22))
    img = assets.bg_img["red" if split_p > 0.5 else "black"].copy()
    cv = AACanvas(img)

    if split_p > 0.01:
        cv.poly([(0, 0), (W, 0), (W, H), (0, H)], RED, alpha=split_p)
        cv.poly([(0, H), (W * 0.84, 0), (W, 0), (W, H)], BLACK, alpha=0.96 * split_p)
        cv.paste_halftone(assets.ht_outer, BLACK, alpha=0.22)
    else:
        cv.paste_halftone(assets.ht_outer, BLUE, alpha=0.24)

    # Hero framing Paper Cream disc behind the 3D orbital sculpture
    disc_r = lerp(455.0, 502.0, split_p) + 8.0 * bp
    cv.circle(CX, CY, disc_r + 18, BLACK)
    cv.circle(CX, CY, disc_r, CREAM)
    cv.ring(CX, CY, disc_r - 18, 3.0, BLACK, alpha=0.28)

    # Outer calibrated Swiss degree dial (72 ticks + cardinal arcs)
    dial_r = disc_r + 52.0
    dial_rot = lt * 12.0

    def draw_dial(d: ImageDraw.ImageDraw, x0: int, y0: int) -> None:
        for i in range(72):
            ang = math.radians(i * 5.0 + dial_rot)
            ca, sa = math.cos(ang), math.sin(ang)
            r0 = dial_r - (18.0 if i % 6 == 0 else (10.0 if i % 3 == 0 else 5.0))
            r1 = dial_r + (10.0 if i % 6 == 0 else 3.0)
            w_tk = 6 if i % 6 == 0 else 2
            d.line(
                [((CX + ca * r0 - x0) * 2, (CY + sa * r0 - y0) * 2), ((CX + ca * r1 - x0) * 2, (CY + sa * r1 - y0) * 2)],
                fill=255,
                width=w_tk,
            )

    cv.batch(CREAM if split_p > 0.3 else YELLOW, (CX - dial_r - 24, CY - dial_r - 24, CX + dial_r + 24, CY + dial_r + 24), draw_dial, alpha=0.82)
    cv.arc(CX, CY, dial_r + 22, dial_rot, dial_rot + 78, 8.0, YELLOW)
    cv.arc(CX, CY, dial_r + 22, dial_rot + 180, dial_rot + 258, 8.0, BLUE)

    # Deterministic 3D Euler rotations
    rx = 0.52 + lt * 0.92 + 0.16 * math.sin(lt * 1.6)
    ry = 0.35 + lt * 1.28
    rz = lt * 0.44
    r_prism = _rot_matrix(rx, ry, rz)
    r_cage = _rot_matrix(-rx * 0.65 + 0.4, -ry * 0.52, rz * 0.85)
    r_core = _rot_matrix(rx * 1.45, -ry * 1.35, -rz)

    # Dramatic shard-split burst at beat 26 (13.00s -> 13.62s) + subtle beat breathe
    exp_up = ease_out_expo(seg(t, 12.96, 13.22))
    exp_dn = ease_in_out_cubic(seg(t, 13.30, 13.68))
    explode = max(0.0, exp_up - exp_dn) * 0.46 + 0.032 * bp

    # Build 3 tilted 3D orbital rings & satellites
    orbit_specs = (
        (1.86, 0.50, 0.28, lt * 1.45, BLUE, RED, "disc"),
        (2.10, -0.66, 0.92, -lt * 1.15 + 1.1, BLACK, YELLOW, "diamond"),
        (2.32, 0.88, -0.74, lt * 0.92 + 2.3, RED, BLUE, "square"),
    )
    back_sats: list[tuple[float, float, float, tuple[int, int, int], str]] = []
    front_sats: list[tuple[float, float, float, tuple[int, int, int], str]] = []
    orbit_proj: list[tuple[np.ndarray, np.ndarray, np.ndarray, tuple[int, int, int]]] = []

    for rad, inc_x, inc_y, phase, ring_col, sat_col, shape in orbit_specs:
        rm = _rot_matrix(inc_x, inc_y + lt * 0.18, 0.0)
        p3 = (assets.unit_ring * rad) @ rm.T
        sx, sy = _project(p3)
        orbit_proj.append((sx, sy, p3[:, 2], ring_col))
        for k in (0.0, math.pi):
            a = phase + k
            sp3 = np.array([[math.cos(a) * rad, math.sin(a) * rad, 0.0]], dtype=np.float64) @ rm.T
            psx, psy = _project(sp3)
            item = (float(sp3[0, 2]), float(psx[0]), float(psy[0]), sat_col if k == 0.0 else BLACK, shape)
            (back_sats if item[0] < 0.0 else front_sats).append(item)

    def draw_orbit_pass(front: bool) -> None:
        for sx, sy, zs, col in orbit_proj:
            n = len(sx)
            w_ln = 5.0 if front else 2.6
            al = 0.92 if front else 0.36
            pts_runs: list[list[tuple[float, float]]] = []
            cur: list[tuple[float, float]] = []
            for i in range(n + 1):
                i0 = i % n
                in_pass = (zs[i0] >= 0.0) if front else (zs[i0] < 0.0)
                if in_pass:
                    cur.append((float(sx[i0]), float(sy[i0])))
                elif cur:
                    if len(cur) >= 2:
                        pts_runs.append(cur)
                    cur = []
            if len(cur) >= 2:
                pts_runs.append(cur)
            for run in pts_runs:
                cv.polyline(run, col, width=w_ln, alpha=al)

    def draw_sats(sats: list[tuple[float, float, float, tuple[int, int, int], str]]) -> None:
        for z, x, y, col, shape in sorted(sats, key=lambda s: s[0]):
            sc = 6.2 / max(1.0, 6.2 - z)
            r = 16.5 * sc
            if shape == "disc":
                cv.circle(x, y, r + 4, BLACK)
                cv.circle(x, y, r, col)
                cv.circle(x, y, r * 0.34, CREAM)
            elif shape == "diamond":
                cv.poly([(x, y - r * 1.25), (x + r * 1.25, y), (x, y + r * 1.25), (x - r * 1.25, y)], BLACK)
                cv.poly([(x, y - r * 0.88), (x + r * 0.88, y), (x, y + r * 0.88), (x - r * 0.88, y)], col)
            else:
                cv.rot_rect(x, y, r * 1.9, r * 1.9, lt * 60.0, BLACK)
                cv.rot_rect(x, y, r * 1.35, r * 1.35, lt * 60.0, col)

    # Cage transformed vertices
    cage3 = (assets.cage_verts * (1.46 + 0.06 * bp)) @ r_cage.T
    csx, csy = _project(cage3)

    def draw_cage_pass(front: bool) -> None:
        for i, j in assets.cage_edges:
            zm = 0.5 * (cage3[i, 2] + cage3[j, 2])
            if (zm >= 0.0) != front:
                continue
            w = 6.2 if front else 3.2
            al = 0.94 if front else 0.36
            cv.polyline([(float(csx[i]), float(csy[i])), (float(csx[j]), float(csy[j]))], BLACK, width=w, alpha=al)
        for i in range(len(cage3)):
            if (cage3[i, 2] >= 0.0) != front:
                continue
            r_nd = 10.5 if front else 6.5
            nc = (RED, YELLOW, BLUE, CREAM)[i % 4] if front else CREAM
            cv.circle(float(csx[i]), float(csy[i]), r_nd + 3.0, BLACK, alpha=0.95 if front else 0.45)
            cv.circle(float(csx[i]), float(csy[i]), r_nd * 0.62, nc, alpha=0.95 if front else 0.45)

    # --- BACK PASS ---
    draw_orbit_pass(front=False)
    draw_sats(back_sats)
    draw_cage_pass(front=False)

    # --- CENTER HERO POLYHEDRA (Painter's depth sort: core cube + outer exploding octahedron) ---
    key_light = np.array([-0.52, 0.72, 0.46], dtype=np.float64)
    key_light /= np.linalg.norm(key_light)
    poly_queue: list[tuple[float, list[tuple[float, float]], tuple[int, int, int], float]] = []

    # Core cube visible during shard-split explosion
    if explode > 0.04:
        core3 = (assets.cube_verts * (0.95 + 0.35 * explode)) @ r_core.T
        for fi, face in enumerate(assets.cube_faces):
            fv = core3[list(face)]
            cen = fv.mean(axis=0)
            n = np.cross(fv[1] - fv[0], fv[2] - fv[0])
            if np.dot(n, cen) < 0:
                n = -n
            n_len = float(np.linalg.norm(n))
            if n_len > 1e-8:
                n /= n_len
            view = np.array([0.0, 0.0, 6.2]) - cen
            if np.dot(n, view) <= 0:
                continue
            nd = float(np.dot(n, key_light))
            col = YELLOW if nd > 0.25 else (RED if fi % 2 == 0 else BLACK)
            px, py = _project(fv)
            poly_queue.append((float(cen[2]), [(float(px[k]), float(py[k])) for k in range(4)], col, 4.0))

    # Outer 8-face Constructivist Octahedral Crystal
    oct_scale = 1.06 + 0.04 * bp
    oct3 = (assets.oct_verts * oct_scale) @ r_prism.T
    for fi, face in enumerate(assets.oct_faces):
        fv = oct3[list(face)].copy()
        cen0 = fv.mean(axis=0)
        n = np.cross(fv[1] - fv[0], fv[2] - fv[0])
        if np.dot(n, cen0) < 0:
            n = -n
        n /= max(1e-8, float(np.linalg.norm(n)))
        if explode > 0.001:
            fv += n * explode
        cen = fv.mean(axis=0)
        view = np.array([0.0, 0.0, 6.2]) - cen
        facing = float(np.dot(n, view)) > 0.0
        if not facing and explode < 0.04:
            continue
        if facing:
            nd = float(np.dot(n, key_light))
            base_c = assets.oct_colors[fi]
            col = BLACK if nd < -0.34 else base_c
        else:
            col = BLACK
        px, py = _project(fv)
        pts2 = [(float(px[k]), float(py[k])) for k in range(3)]
        poly_queue.append((float(cen[2]), pts2, col, 5.5))

    poly_queue.sort(key=lambda item: item[0])
    for _, pts2, col, stroke_w in poly_queue:
        cv.poly(pts2, col)
        cv.polyline(pts2, BLACK, width=stroke_w, closed=True)

    # --- FRONT PASS ---
    draw_cage_pass(front=True)
    draw_orbit_pass(front=True)
    draw_sats(front_sats)

    # Accent dynamic corner shards during shard-burst climax (12.96s -> 13.70s)
    if explode > 0.06:
        k_sh = clamp01((explode - 0.06) / 0.40)
        sl = 165.0 * k_sh
        cv.poly([(115, 220), (115 + sl, 195), (115 + sl * 0.45, 255)], YELLOW)
        cv.poly([(W - 115, H - 220), (W - 115 - sl, H - 195), (W - 115 - sl * 0.45, H - 255)], RED)
        cv.poly([(W - 125, 240), (W - 125 - sl * 0.85, 215), (W - 125 - sl * 0.35, 275)], BLUE)

    # Crisp minimal live 3D telemetry (safely tucked inside margins, away from center disc)
    fm = fonts.get("mono_bold", 20)
    deg_x = int(round(math.degrees(rx))) % 360
    deg_y = int(round(math.degrees(ry))) % 360
    fonts.draw_text(cv.draw, SAFE + 8, 174, f"RX {deg_x:03d}°   RY {deg_y:03d}°", fm, CREAM, tracking=1.4, align="l", valign="m")
    fonts.draw_text(cv.draw, W - SAFE - 8, 174, f"SPLIT {explode:0.2f}U", fm, YELLOW, tracking=1.4, align="r", valign="m")

    cv.rect(SAFE, H - SAFE - 64, SAFE + 312, H - SAFE - 16, BLACK)
    cv.rect(SAFE, H - SAFE - 64, SAFE + 12, H - SAFE - 16, YELLOW)
    fonts.draw_text(cv.draw, SAFE + 26, H - SAFE - 40, "CODE -> GEOMETRY", fonts.get("bold", 24), CREAM, tracking=2.0, align="l", valign="m")

    fonts.draw_text(cv.draw, W - SAFE - 8, H - SAFE - 40, "24 EDGES · 8 FACES · 3 ORBITS", fm, CREAM, tracking=1.1, align="r", valign="m")
    return img


def _apply_spiral_wipe(img: Image.Image, assets: Assets, p: float) -> Image.Image:
    if p <= 0.0:
        return img
    if p >= 1.0:
        return assets.bg_img["cream"].copy()
    pe = ease_in_out_cubic(p)
    blades = 6
    period = 2.0 * math.pi / blades
    twist = 0.0028 * assets.RR - pe * 3.2
    phi = (assets.THETA + twist) % period
    thresh = pe * 1.07 * period
    fade_band = 1.0 - ease_in_expo(seg(pe, 0.72, 1.0))
    band_k = 0.055 * period * fade_band
    band_r = 0.105 * period * fade_band

    src_arr = np.asarray(img)
    arr = src_arr.copy()
    bg_c = assets.bg_arr["cream"]

    arr[phi < thresh] = BLACK
    t_r = thresh - band_k
    if t_r > 0.0:
        arr[phi < t_r] = RED
    t_c = t_r - band_r
    if t_c > 0.0:
        mc = phi < t_c
        arr[mc] = bg_c[mc]

    aa = 0.016 * period
    edge = np.abs(phi - thresh) < aa
    if np.any(edge):
        w = np.clip((thresh - phi[edge]) / (2.0 * aa) + 0.5, 0.0, 1.0)[:, None]
        arr[edge] = (src_arr[edge].astype(np.float32) * (1.0 - w) + np.array(BLACK, dtype=np.float32) * w + 0.5).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def render_act4(assets: Assets, fonts: FontBank, frame: int, t: float) -> Image.Image:
    lit = _render_prism_stage(assets, fonts, t, blueprint=False)

    # 10.50s -> 11.86s: Overlapping circular spotlight portal reveal
    if t < 11.86:
        bp_img = _render_prism_stage(assets, fonts, t, blueprint=True)
        p = seg(t, 10.50, 11.86)
        expand = ease_in_cubic(seg(p, 0.62, 1.0))
        ang = p * 2.4
        orbit_r = lerp(225.0, 0.0, expand)
        c1 = (CX + math.cos(ang) * orbit_r, CY + math.sin(ang) * orbit_r, lerp(250.0 * ease_out_expo(seg(p, 0.0, 0.25)), 1120.0, expand))
        c2 = (CX + math.cos(ang + 2.094) * orbit_r, CY + math.sin(ang + 2.094) * orbit_r, lerp(215.0 * ease_out_expo(seg(p, 0.12, 0.38)), 1080.0, expand))
        c3 = (CX + math.cos(ang + 4.189) * orbit_r, CY + math.sin(ang + 4.189) * orbit_r, lerp(230.0 * ease_out_expo(seg(p, 0.22, 0.48)), 1080.0, expand))

        s1 = np.hypot(assets.DX - (c1[0] - CX), assets.DY - (c1[1] - CY)) - c1[2]
        s2 = np.hypot(assets.DX - (c2[0] - CX), assets.DY - (c2[1] - CY)) - c2[2]
        s3 = np.hypot(assets.DX - (c3[0] - CX), assets.DY - (c3[1] - CY)) - c3[2]
        sdf = np.minimum(np.minimum(s1, s2), s3)

        b_arr = np.asarray(bp_img)
        l_arr = np.asarray(lit)
        out = b_arr.copy()
        inside = sdf < -1.2
        out[inside] = l_arr[inside]
        edge = (sdf >= -1.2) & (sdf <= 1.2)
        if np.any(edge):
            w = np.clip(0.5 - sdf[edge] / 2.4, 0.0, 1.0)[:, None]
            out[edge] = (b_arr[edge].astype(np.float32) * (1.0 - w) + l_arr[edge].astype(np.float32) * w + 0.5).astype(np.uint8)
        img = Image.fromarray(out, mode="RGB")

        cv = AACanvas(img)
        for (sx, sy, sr), col in zip((c1, c2, c3), (RED, YELLOW, BLUE)):
            if 6.0 < sr < 980.0:
                cv.ring(sx, sy, sr, 6.0, col, alpha=1.0 - expand * 0.85)
    else:
        img = lit
        cv = AACanvas(img)

    draw_chrome(cv, fonts, frame, t, 3, dark=True)

    # Transition Out (14.10s -> 14.50s): Rotating 6-blade Bauhaus spiral shutter into Paper Cream
    sp = seg(t, 14.10, 14.48)
    if sp > 0.0:
        img = _apply_spiral_wipe(img, assets, sp)

    return img


# ---------------------------------------------------------------------------
# ACT 05 — Brand Assembly & Bold Final End-Card Hold (14.50s – 18.00s)
# ---------------------------------------------------------------------------
def render_act5(assets: Assets, fonts: FontBank, frame: int, t: float) -> Image.Image:
    img = assets.bg_img["cream"].copy()
    cv = AACanvas(img)
    lt = t - 14.50

    # Subtle bottom-right screenprint halftone wash
    cv.paste_halftone(assets.ht_br, BLACK, alpha=0.10 * ease_out_cubic(seg(lt, 0.10, 0.70)))

    # Delicate 12-column Swiss poster grid hairlines
    guide = mix_rgb(CREAM, BLACK, 0.09)
    col_w = (W - 2 * SAFE) / 12.0
    gp = ease_out_expo(seg(lt, 0.0, 0.55))
    for i in range(13):
        gx = SAFE + i * col_w
        cv.rect(gx, SAFE, gx + 1, SAFE + (H - 2 * SAFE) * gp, guide)

    # Left-edge vertical Swiss Constructivist margin spine (pure edge decoration, x: 0..34)
    p_spine = ease_out_expo(seg(lt, 0.06, 0.65))
    if p_spine > 0.01:
        sh = H * p_spine
        cv.rect(0, 0, 34, min(sh, 540), RED)
        if sh > 540:
            cv.rect(0, 540, 34, min(sh, 958), BLACK)
        if sh > 958:
            cv.rect(0, 958, 34, min(sh, 1210), BLUE)
        if sh > 1210:
            cv.rect(0, 1210, 34, sh, YELLOW)

    # Sweeping converging rings & monumental letter fragments (14.50s -> 15.25s)
    ring_a = (1.0 - ease_in_cubic(seg(lt, 0.42, 0.86))) * 0.85
    if ring_a > 0.01:
        rr_p = ease_out_expo(seg(lt, 0.0, 0.68))
        for r0, r1, a_off, col, w_r in (
            (840, 180, lt * 220, BLACK, 16),
            (720, 150, -lt * 260 + 45, RED, 12),
            (610, 130, lt * 190 + 140, BLUE, 10),
            (500, 110, -lt * 300 + 230, YELLOW, 8),
        ):
            rad = lerp(r0, r1, rr_p)
            cv.arc(258, 370, rad, a_off, a_off + 125, w_r, col, alpha=ring_a)

    # Top exhibition header bar (y=112)
    p_hdr = ease_out_expo(seg(lt, 0.16, 0.62))
    if p_hdr > 0.01:
        hw = (W - 2 * SAFE) * p_hdr
        cv.rect(SAFE, 112, SAFE + hw, 120, BLACK)
        if p_hdr > 0.55:
            ha = seg(p_hdr, 0.55, 1.0)
            fm = fonts.get("mono_bold", 19)
            cv.paste_rotated_text(fonts, "ARCHIVE EDITION // NO. 5.2", fm, BLACK, SAFE + 168, 148, 0.0, tracking=2.0, alpha=ha)
            cv.paste_rotated_text(fonts, "SWISS CONSTRUCTIVIST STUDY", fm, BLACK, W - SAFE - 178, 148, 0.0, tracking=1.8, alpha=ha)
            cv.rect(SAFE, 174, SAFE + hw, 176, mix_rgb(CREAM, BLACK, 0.25))

    # UPPER ZONE (y: 220..520): Iconic Monogram Badge (left) + Geometric Poster Panel (right)
    p_mono = seg(lt, 0.18, 0.92)
    if p_mono > 0.01:
        sc = ease_out_back(seg(lt, 0.18, 0.64), 1.15)
        ms = 300.0 * sc
        mx, my = SAFE + (300.0 - ms) * 0.5, 220.0 + (300.0 - ms) * 0.5
        cv.rect(mx + 14 * sc, my + 14 * sc, mx + ms + 14 * sc, my + ms + 14 * sc, RED, alpha=0.95)
        draw_monogram_f(cv, mx, my, ms, progress=seg(lt, 0.22, 0.94))

    # Right Bauhaus geometric balance panel (x: 448..1336, y: 220..520, w=888, h=300)
    p_geo = ease_out_expo(seg(lt, 0.28, 0.88))
    if p_geo > 0.01:
        px0, py0, pw, ph = 448.0, 220.0, 888.0, 300.0
        # 3 balanced Zurich poster sub-blocks
        # Sub 1: Cobalt quarter-arc tile (448..744)
        s1 = ease_out_expo(seg(lt, 0.28, 0.72))
        cv.rect(px0, py0, px0 + 296 * s1, py0 + ph, BLUE)
        if s1 > 0.35:
            cv.pieslice(px0, py0 + ph, 270 * ease_out_cubic(seg(s1, 0.35, 1.0)), 270, 360, CREAM)
            cv.pieslice(px0, py0 + ph, 136 * ease_out_cubic(seg(s1, 0.45, 1.0)), 270, 360, YELLOW)
        # Sub 2: Paper Cream target disc tile (744..1040)
        s2 = ease_out_back(seg(lt, 0.38, 0.80), 1.12)
        cv.rect_outline(744, py0, 1040, py0 + ph, 4, BLACK, alpha=clamp01(s2))
        cv.circle(892, py0 + 150, 118 * s2, RED)
        cv.circle(892, py0 + 150, 72 * s2, CREAM)
        cv.circle(892, py0 + 150, 34 * s2, BLACK)
        # Sub 3: Ochre Yellow kinetic diagonal stripe tile (1040..1336)
        s3 = ease_out_expo(seg(lt, 0.46, 0.88))
        cv.rect(1040, py0 + ph * (1.0 - s3), 1336, py0 + ph, YELLOW)
        if s3 > 0.35:
            sa = seg(s3, 0.35, 1.0)
            cv.poly([(1040, py0 + ph), (1336, py0), (1336, py0 + 82), (1122, py0 + ph)], BLACK, alpha=sa)
            cv.poly([(1040, py0), (1162, py0), (1040, py0 + 122)], BLACK, alpha=sa)
            cv.circle(1272, py0 + 236, 32 * sa, RED)

    # Structural divider rule (y=556)
    cv.rect(SAFE, 556, SAFE + (W - 2 * SAFE) * ease_out_expo(seg(lt, 0.36, 0.78)), 560, BLACK)

    # MIDDLE HERO WORDMARK: Giant "FABLE" + solid Signal Red "5.2" block (y: 590..784)
    p_word = ease_out_expo(seg(lt, 0.42, 0.92))
    if p_word > 0.01:
        w_box = Image.new("RGB", (810, 198), CREAM)
        wd = ImageDraw.Draw(w_box)
        f_sz = fonts.fit_size("black", "FABLE", 790, 218, tracking=-7)
        wy = lerp(215.0, 99.0, p_word)
        fonts.draw_text(wd, 2, wy, "FABLE", fonts.get("black", f_sz), BLACK, tracking=-7, align="l", valign="m")
        img.paste(w_box, (SAFE, 588))

    p_52 = ease_out_back(seg(lt, 0.56, 1.00), 1.16)
    if p_52 > 0.01:
        bx0, by0, bw, bh = 950.0, 594.0, 386.0, 186.0
        cx52, cy52 = bx0 + bw * 0.5, by0 + bh * 0.5
        cw, ch = bw * p_52, bh * p_52
        cv.rect(cx52 - cw * 0.5 + 11, cy52 - ch * 0.5 + 11, cx52 + cw * 0.5 + 11, cy52 + ch * 0.5 + 11, BLACK)
        cv.rect(cx52 - cw * 0.5, cy52 - ch * 0.5, cx52 + cw * 0.5, cy52 + ch * 0.5, RED)
        if p_52 > 0.5:
            cv.paste_rotated_text(
                fonts,
                "5.2",
                fonts.get("black", 142),
                CREAM,
                cx52,
                cy52 - 2,
                0.0,
                tracking=-3,
                alpha=seg(p_52, 0.5, 0.95),
            )

    # Secondary wide-tracked "ARCHIVE" + bold Ochre Yellow bar (y: 814..918)
    p_arc = ease_out_expo(seg(lt, 0.62, 1.06))
    if p_arc > 0.01:
        a_box = Image.new("RGB", (W - 2 * SAFE, 84), CREAM)
        ad = ImageDraw.Draw(a_box)
        a_sz = fonts.fit_size("bold", "ARCHIVE", 760, 78, tracking=28)
        fonts.draw_text(ad, lerp(-420.0, 4.0, p_arc), 42, "ARCHIVE", fonts.get("bold", a_sz), BLACK, tracking=28, align="l", valign="m")
        # Minimal decorative right index glyph
        if p_arc > 0.55:
            fonts.draw_text(
                ad,
                W - 2 * SAFE - 4,
                44,
                "NO. 05 / 02",
                fonts.get("mono_bold", 26),
                mix_rgb(CREAM, BLACK, 0.65),
                tracking=3.0,
                align="r",
                valign="m",
            )
        img.paste(a_box, (SAFE, 812))
        bar_w = (W - 2 * SAFE - 44) * p_arc
        cv.rect(SAFE, 906, SAFE + bar_w, 922, YELLOW)
        if p_arc > 0.85:
            cv.rect(W - SAFE - 34, 906, W - SAFE, 922, BLUE)

    # Thesis Banner Slab: "CODE AS CINEMA" (y: 958..1064)
    p_ban = ease_out_expo(seg(lt, 0.72, 1.14))
    if p_ban > 0.01:
        bw = (W - 2 * SAFE) * p_ban
        cv.rect(SAFE, 958, SAFE + bw, 1064, BLACK)
        if p_ban > 0.15:
            cv.rect(SAFE, 958, SAFE + 44, 1064, RED)
        if p_ban > 0.92:
            cv.rect(W - SAFE - 44, 958, W - SAFE, 1064, BLUE)
        if p_ban > 0.52:
            t_sz = fonts.fit_size("bold", "CODE AS CINEMA", 960, 56, tracking=14)
            cv.paste_rotated_text(
                fonts,
                "CODE AS CINEMA",
                fonts.get("bold", t_sz),
                CREAM,
                CX,
                1011,
                0.0,
                tracking=14,
                alpha=seg(p_ban, 0.52, 0.96),
            )

    # 3-Column Swiss Exhibition Spec Footer (y: 1122..1286)
    p_ft = ease_out_cubic(seg(lt, 0.82, 1.22))
    if p_ft > 0.01:
        cv.rect(SAFE, 1122, W - SAFE, 1125, BLACK, alpha=p_ft)
        cv.rect(SAFE, 1282, W - SAFE, 1285, mix_rgb(CREAM, BLACK, 0.35), alpha=p_ft)
        cols_spec = (
            (SAFE, "DISCIPLINE", RED, "PROGRAMMATIC", "MOTION GRAPHICS"),
            (548, "DELIVERABLE", BLUE, "1440 x 1440 PX", "60.00 FPS · CFR"),
            (964, "TIMELINE", BLACK, "18.00 S · 1080 FR", "f(frame / 60.0)"),
        )
        fk = fonts.get("mono_bold", 17)
        fv = fonts.get("bold", 26)
        for cx_col, kicker, kcol, line1, line2 in cols_spec:
            if cx_col > SAFE:
                cv.rect(cx_col - 26, 1142, cx_col - 24, 1264, mix_rgb(CREAM, BLACK, 0.22), alpha=p_ft)
            cv.rect(cx_col, 1152, cx_col + 12, 1164, kcol, alpha=p_ft)
            fonts.draw_text(cv.draw, cx_col + 22, 1158, kicker, fk, mix_rgb(CREAM, BLACK, 0.72 * p_ft), tracking=2.2, valign="m")
            fonts.draw_text(cv.draw, cx_col, 1202, line1, fv, mix_rgb(CREAM, BLACK, p_ft), tracking=1.0, valign="m")
            fonts.draw_text(cv.draw, cx_col, 1238, line2, fv, mix_rgb(CREAM, BLACK, p_ft), tracking=1.0, valign="m")

    # Bottom docked completion rule (finishes docking cleanly by t=15.90s -> rock-steady 2.1s poster hold!)
    p_dock = ease_out_expo(seg(lt, 0.75, 1.40))
    cv.rect(SAFE, 1304, W - SAFE, 1310, mix_rgb(CREAM, BLACK, 0.14))
    cv.rect(SAFE, 1304, SAFE + (W - 2 * SAFE) * p_dock, 1310, RED)

    # Subtle outer corner L-brackets matching Acts 1–4
    faint = mix_rgb(CREAM, BLACK, 0.22)
    m, ln = 46, 24
    for cx0, cy0, dx, dy in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
        cv.rect(cx0 if dx > 0 else cx0 - ln, cy0 - 1, cx0 + ln if dx > 0 else cx0, cy0 + 1, faint)
        cv.rect(cx0 - 1, cy0 if dy > 0 else cy0 - ln, cx0 + 1, cy0 + ln if dy > 0 else cy0, faint)

    # Brief sweeping oversized foreground letterform accent flashing across opening assembly (14.50..14.92s)
    if lt < 0.44:
        fp = ease_in_out_cubic(seg(lt, 0.0, 0.44))
        fa = math.sin(fp * math.pi) * 0.22
        if fa > 0.01:
            f_huge = fonts.get("black", 760)
            cv.paste_rotated_text(fonts, "F", f_huge, RED, lerp(-260, 1680, fp), 720, -8.0, alpha=fa)
            cv.paste_rotated_text(fonts, "5", f_huge, BLUE, lerp(1680, -260, fp), 720, 8.0, alpha=fa * 0.85)

    return img


# ---------------------------------------------------------------------------
# Master Deterministic Frame Router
# ---------------------------------------------------------------------------
def render_frame(frame: int, assets: Assets, fonts: FontBank) -> Image.Image:
    t = frame / float(FPS)
    if t < 3.0:
        return render_act1(assets, fonts, frame, t)
    if t < 6.5:
        return render_act2(assets, fonts, frame, t)
    if t < 10.5:
        return render_act3(assets, fonts, frame, t)
    if t < 14.5:
        return render_act4(assets, fonts, frame, t)
    return render_act5(assets, fonts, frame, t)


# ---------------------------------------------------------------------------
# Deterministic Stereo Percussive / Constructivist Synth Soundtrack (48 kHz)
# ---------------------------------------------------------------------------
def _fft_bandpass(sig: np.ndarray, lo_hz: float, hi_hz: float) -> np.ndarray:
    n = len(sig)
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    mask = np.ones_like(freqs)
    if lo_hz > 0:
        mask *= np.clip((freqs - lo_hz * 0.7) / max(1.0, lo_hz * 0.6), 0.0, 1.0)
    if hi_hz < SR * 0.5:
        mask *= np.clip((hi_hz * 1.3 - freqs) / max(1.0, hi_hz * 0.6), 0.0, 1.0)
    return np.fft.irfft(spec * mask, n=n)


def synthesize_audio(wav_path: Path) -> None:
    n_total = int(round(DURATION * SR))
    mix = np.zeros((n_total, 2), dtype=np.float64)
    send = np.zeros((n_total, 2), dtype=np.float64)
    rng = np.random.default_rng(52026)

    def add(start_s: float, sig: np.ndarray, gain: float = 1.0, pan: float = 0.0, wet: float = 0.0) -> None:
        i0 = int(round(start_s * SR))
        if i0 >= n_total:
            return
        s0 = 0
        if i0 < 0:
            s0 = -i0
            i0 = 0
        i1 = min(n_total, i0 + (len(sig) - s0))
        if i1 <= i0:
            return
        seg_s = sig[s0 : s0 + (i1 - i0)] * gain
        p = max(-1.0, min(1.0, pan))
        gl = math.cos((p + 1.0) * math.pi * 0.25)
        gr = math.sin((p + 1.0) * math.pi * 0.25)
        mix[i0:i1, 0] += seg_s * gl
        mix[i0:i1, 1] += seg_s * gr
        if wet > 0.0:
            send[i0:i1, 0] += seg_s * gl * wet
            send[i0:i1, 1] += seg_s * gr * wet

    # Instrument templates
    def make_kick(dur: float = 0.30, f_hi: float = 162.0, f_lo: float = 46.0) -> np.ndarray:
        tt = np.arange(int(dur * SR)) / SR
        freq = f_lo + (f_hi - f_lo) * np.exp(-tt * 34.0)
        phase = 2.0 * math.pi * np.cumsum(freq) / SR
        body = np.sin(phase) * np.exp(-tt * 11.5)
        click = np.sin(2.0 * math.pi * 1650.0 * tt) * np.exp(-tt * 180.0) * 0.28
        return np.tanh((body + click) * 1.45)

    def make_snare(dur: float = 0.16) -> np.ndarray:
        n = int(dur * SR)
        tt = np.arange(n) / SR
        noise = _fft_bandpass(rng.standard_normal(n), 950.0, 7200.0) * np.exp(-tt * 28.0)
        tone = np.sin(2.0 * math.pi * (210.0 - 70.0 * tt / dur) * tt) * np.exp(-tt * 32.0) * 0.55
        return noise * 0.72 + tone

    def make_hat(dur: float = 0.055, open_decay: float = 72.0) -> np.ndarray:
        n = int(dur * SR)
        tt = np.arange(n) / SR
        return _fft_bandpass(rng.standard_normal(n), 6200.0, 15500.0) * np.exp(-tt * open_decay)

    def make_click(freq: float = 2400.0) -> np.ndarray:
        tt = np.arange(int(0.025 * SR)) / SR
        return np.sin(2.0 * math.pi * freq * tt) * np.exp(-tt * 220.0)

    def make_bass(freq: float, dur: float, bright: float = 1.0) -> np.ndarray:
        tt = np.arange(int(dur * SR)) / SR
        env = (1.0 - np.exp(-tt * 140.0)) * np.exp(-tt * (4.2 / max(0.2, dur)))
        out = np.zeros_like(tt)
        for k in range(1, 7):
            cutoff = math.exp(-k * (0.48 / max(0.3, bright))) * np.exp(-tt * k * 1.8)
            out += (np.sin(2.0 * math.pi * freq * k * tt) / k) * cutoff
        return np.tanh(out * 1.35) * env

    def make_pluck(freq: float, dur: float = 0.34, mod_idx: float = 1.6) -> np.ndarray:
        tt = np.arange(int(dur * SR)) / SR
        att = 1.0 - np.exp(-tt * 260.0)
        env = att * np.exp(-tt * 8.5)
        mod = np.sin(2.0 * math.pi * freq * 2.0 * tt) * mod_idx * np.exp(-tt * 20.0)
        return np.sin(2.0 * math.pi * freq * tt + mod) * env

    def make_whoosh(dur: float = 0.38, lo: float = 240.0, hi: float = 4800.0) -> np.ndarray:
        n = int(dur * SR)
        tt = np.arange(n) / SR
        u = tt / dur
        raw = rng.standard_normal(n)
        low_b = _fft_bandpass(raw, lo, 900.0)
        mid_b = _fft_bandpass(raw, 800.0, 2400.0)
        hi_b = _fft_bandpass(raw, 2000.0, hi)
        s = low_b * (1.0 - u) + mid_b * np.sin(u * math.pi) + hi_b * (u ** 1.5)
        env = (u ** 1.8) * (1.0 - np.exp(-(1.0 - u) * 18.0))
        return s * env

    def make_chord_pad(freqs: Sequence[float], dur: float, attack: float = 0.08) -> np.ndarray:
        tt = np.arange(int(dur * SR)) / SR
        att = 1.0 - np.exp(-tt / max(0.005, attack))
        rel = np.exp(-np.maximum(0.0, tt - dur * 0.25) * 1.45)
        out = np.zeros_like(tt)
        for idx, f in enumerate(freqs):
            det = 1.0 + 0.0022 * ((idx % 2) * 2 - 1)
            out += 0.58 * np.sin(2.0 * math.pi * f * tt)
            out += 0.24 * np.sin(2.0 * math.pi * f * det * 2.0 * tt) * np.exp(-tt * 0.9)
            out += 0.08 * np.sin(2.0 * math.pi * f * 3.0 * tt) * np.exp(-tt * 1.8)
        return (out / max(1, len(freqs))) * att * rel

    kick = make_kick()
    kick_big = make_kick(0.55, 178.0, 40.0)
    snare = make_snare()
    hat_c = make_hat(0.05, 84.0)
    hat_o = make_hat(0.14, 24.0)

    # D Dorian / Minor Constructivist scale frequencies
    D2, F2, G2, A2, C3 = 73.42, 87.31, 98.00, 110.00, 130.81
    D3, E3, F3, G3, A3, C4 = 146.83, 164.81, 174.61, 196.00, 220.00, 261.63
    D4, E4, F4, A4 = 293.66, 329.63, 349.23, 440.00

    # --- ACT 01 (0.00s - 3.00s): Grid Ignition ticks + emerging pulse ---
    for i in range(20):
        t_tick = i * 0.125
        add(t_tick, make_click(1900.0 + (i % 4) * 320.0), gain=0.14 if i % 4 == 0 else 0.06, pan=-0.45 if i % 2 == 0 else 0.45, wet=0.22)
    for b_t in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5):
        add(b_t, kick, gain=0.46 if b_t < 1.0 else 0.62)
    for hit, freq, pan in ((0.22, D4, -0.3), (0.45, A3, 0.35), (0.64, F4, -0.2), (1.02, D3, 0.0), (1.38, A3, 0.25), (2.00, E4, -0.25)):
        add(hit, make_pluck(freq, 0.42, 1.8), gain=0.26, pan=pan, wet=0.35)
    add(1.00, make_bass(D2, 0.95, 0.9), gain=0.42)
    add(2.00, make_bass(C3 * 0.5, 0.65, 1.0), gain=0.40)

    # --- ACT 02 (3.00s - 6.50s): Driving Pattern Burst & Solari Tile Flips ---
    for step in range(26):
        ts = 3.00 + step * 0.125
        if step % 4 == 0:
            add(ts, kick, gain=0.72)
        if step % 8 == 4:
            add(ts, snare, gain=0.42, wet=0.25)
        if step % 2 == 1:
            add(ts, hat_o if step % 8 == 6 else hat_c, gain=0.16, pan=-0.35 if (step % 4 == 1) else 0.35)
        elif step % 4 == 2:
            add(ts, hat_c, gain=0.09, pan=0.15)
    bass_seq2 = ((3.0, D2), (3.5, D2), (3.75, F2), (4.0, G2), (4.5, A2), (5.0, D2), (5.375, C3 * 0.5), (5.5, F2), (6.0, G2))
    for tb, fb in bass_seq2:
        add(tb, make_bass(fb, 0.38, 1.25), gain=0.44)
    arp2 = (D4, F4, A4, D4, E4, A3, C4, G3)
    for k in range(12):
        ta = 3.00 + k * 0.25
        add(ta, make_pluck(arp2[k % len(arp2)], 0.24, 2.0), gain=0.19, pan=math.sin(k * 1.1) * 0.55, wet=0.32)
    # Mechanical flip chatter on Bauhaus matrix waves
    for base_w in (4.91, 5.53):
        for k in range(9):
            add(base_w + k * 0.042, make_click(2600 + k * 140), gain=0.10, pan=-0.5 + k * 0.125, wet=0.15)

    # --- ACT 03 (6.50s - 10.50s): Contrast Break + Thesis "CODE AS CINEMA" ---
    add(6.50, kick_big, gain=0.75)
    add(6.52, make_chord_pad((D3, A3), 0.92, attack=0.02), gain=0.24, wet=0.40)
    add(7.00, make_click(1400.0), gain=0.16, wet=0.35)
    # Word slams: CODE (7.48), AS (7.84), CINEMA (8.10)
    add(7.48, kick_big, gain=0.80)
    add(7.48, make_chord_pad((D3, F3, A3, D4), 0.65, attack=0.008), gain=0.30, wet=0.32)
    add(7.84, snare, gain=0.48, pan=-0.1, wet=0.28)
    add(7.84, make_pluck(A4, 0.35, 1.8), gain=0.24, pan=0.25, wet=0.38)
    add(8.10, kick_big, gain=0.78)
    add(8.10, make_bass(D2, 0.85, 1.35), gain=0.48)
    for step in range(16):
        ts = 8.00 + step * 0.125
        if step % 4 == 0 and step > 0:
            add(ts, kick, gain=0.66)
        if step % 8 == 4:
            add(ts, snare, gain=0.38, wet=0.22)
        if step % 2 == 1:
            add(ts, hat_c, gain=0.13, pan=0.3 if step % 4 == 1 else -0.3)
    # Badge chimes (8.55, 8.95, 9.35)
    for tb, fb, pn in ((8.55, D4, -0.4), (8.95, F4, 0.0), (9.35, A4, 0.4)):
        add(tb, make_pluck(fb, 0.38, 1.4), gain=0.24, pan=pn, wet=0.36)
    add(9.00, make_bass(F2, 0.48, 1.15), gain=0.44)
    add(9.50, make_bass(A2, 0.55, 1.25), gain=0.46)
    add(9.50, snare, gain=0.42, wet=0.25)

    # --- ACT 04 (10.50s - 14.50s): Hero Prism / Orbital Machine Climax ---
    for step in range(28):
        ts = 10.50 + step * 0.125
        if ts >= 14.12:
            break
        if step % 4 == 0:
            add(ts, kick, gain=0.74 if ts >= 12.0 else 0.58)
        if step % 8 == 4 and ts >= 11.0:
            add(ts, snare, gain=0.44, wet=0.28)
        if ts >= 11.5 and step % 2 == 1:
            add(ts, hat_o if step % 8 == 7 else hat_c, gain=0.17, pan=-0.42 if step % 4 == 1 else 0.42)
    bass_seq4 = (
        (10.5, D2), (11.0, G2), (11.5, A2),
        (12.0, D2), (12.5, D2), (12.75, F2), (13.0, G2), (13.5, A2), (13.75, C3 * 0.5),
    )
    for tb, fb in bass_seq4:
        add(tb, make_bass(fb, 0.44, 1.45), gain=0.46)
    arp4 = (D4, A3, F4, E4, D4, A4, F4, C4)
    for k in range(22):
        ta = 10.50 + k * 0.16667
        if ta >= 14.10:
            break
        add(ta, make_pluck(arp4[k % len(arp4)], 0.28, 2.2), gain=0.17, pan=math.cos(k * 0.9) * 0.62, wet=0.40)
    # Stage switch accent (12.00s) + shard-split burst (12.96s) + magnetic lock (13.62s)
    add(12.00, kick_big, gain=0.82)
    add(12.00, make_chord_pad((D3, A3, D4, F4), 0.95, attack=0.015), gain=0.28, wet=0.38)
    add(12.96, make_chord_pad((E3, G3, D4, A4), 0.72, attack=0.01), gain=0.30, wet=0.45)
    add(13.62, snare, gain=0.46, wet=0.22)
    add(13.62, make_click(3100.0), gain=0.22, wet=0.25)

    # --- ACT 05 (14.50s - 18.00s): Brand Assembly & Resolute Architectural Hold ---
    add(14.50, kick_big, gain=0.82)
    add(14.68, make_pluck(D4, 0.45, 1.5), gain=0.22, pan=-0.35, wet=0.42)
    add(14.92, make_pluck(A3, 0.45, 1.5), gain=0.22, pan=0.35, wet=0.42)
    add(15.06, make_pluck(E4, 0.50, 1.4), gain=0.22, pan=-0.15, wet=0.44)
    add(15.22, make_pluck(A4, 0.60, 1.2), gain=0.24, pan=0.15, wet=0.48)
    # Final end-card lock chord (open Dsus2/D5 warmth)
    add(15.50, kick_big, gain=0.76)
    add(15.50, make_bass(D2, 2.15, 0.75), gain=0.46)
    add(15.50, make_chord_pad((D3, A3, D4, E4, A4), 2.40, attack=0.025), gain=0.42, wet=0.42)

    # Choreographed transition whooshes strictly on the 4 act boundaries
    for t_w, dur_w, g_w in ((2.63, 0.37, 0.28), (4.68, 0.34, 0.20), (6.13, 0.36, 0.28), (10.08, 0.40, 0.28), (14.08, 0.40, 0.32)):
        add(t_w, make_whoosh(dur_w), gain=g_w, wet=0.25)

    # Subtle 3-tap cross-stereo ambient room/delay tail
    wet_mix = np.zeros_like(mix)
    for d_sec, g_tap, swap in ((0.064, 0.20, True), (0.125, 0.14, False), (0.188, 0.09, True)):
        ds = int(round(d_sec * SR))
        if ds < n_total:
            if swap:
                wet_mix[ds:, 0] += send[:-ds, 1] * g_tap
                wet_mix[ds:, 1] += send[:-ds, 0] * g_tap
            else:
                wet_mix[ds:, 0] += send[:-ds, 0] * g_tap
                wet_mix[ds:, 1] += send[:-ds, 1] * g_tap
    # Gentle moving-average warmth filter on echo bus
    kernel = np.array([0.2, 0.3, 0.3, 0.2], dtype=np.float64)
    wet_mix[:, 0] = np.convolve(wet_mix[:, 0], kernel, mode="same")
    wet_mix[:, 1] = np.convolve(wet_mix[:, 1], kernel, mode="same")
    mix += wet_mix

    # DC removal, gentle mastering soft-clip limiter, exact -1.2 dBFS peak ceiling
    mix -= mix.mean(axis=0, keepdims=True)
    peak_raw = float(np.max(np.abs(mix)))
    if peak_raw > 1e-6:
        mix = mix / peak_raw
        mix = np.tanh(mix * 1.25) / math.tanh(1.25)
        mix *= 0.87 / max(1e-6, float(np.max(np.abs(mix))))

    # Clean fade-in (12 ms) and graceful tail fade-out (0.42 s)
    fi = int(0.012 * SR)
    fo = int(0.42 * SR)
    mix[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    mix[-fo:] *= (np.linspace(1.0, 0.0, fo) ** 1.6)[:, None]

    pcm = np.clip(np.round(mix * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Direct Raw RGB24 Pipe Renderer (zero PNG temp files)
# ---------------------------------------------------------------------------
def resolve_ffmpeg() -> str:
    if Path(DEFAULT_FFMPEG).is_file():
        return DEFAULT_FFMPEG
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(f"ffmpeg not found at {DEFAULT_FFMPEG} or in PATH.")


def main() -> None:
    t_start = time.perf_counter()
    ffmpeg_bin = resolve_ffmpeg()
    print(f"[FABLE 5.2 ARCHIVE] Initializing {W}x{H} @ {FPS} FPS ({TOTAL_FRAMES} frames, {DURATION:.1f}s)...")

    assets = Assets()
    fonts = FontBank()
    print(f"[init] Assets & macOS fonts ready in {time.perf_counter() - t_start:.2f}s")

    with tempfile.TemporaryDirectory(prefix="fable52_") as tmpdir:
        tmp = Path(tmpdir)
        wav_path = tmp / "soundtrack.wav"
        log_path = tmp / "ffmpeg.log"

        t_aud = time.perf_counter()
        synthesize_audio(wav_path)
        print(f"[audio] Synthesized 48 kHz stereo soundtrack in {time.perf_counter() - t_aud:.2f}s")

        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-framerate", str(FPS),
            "-i", "pipe:0",
            "-i", str(wav_path),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "17",
            "-pix_fmt", "yuv420p",
            "-profile:v", "high",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,setsar=1",
            "-color_range", "tv",
            "-colorspace", "bt709",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-r", str(FPS),
            "-video_track_timescale", "60000",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", str(SR),
            "-ac", "2",
            "-t", f"{DURATION:.6f}",
            "-movflags", "+faststart",
            str(OUTPUT_PATH),
        ]

        t_ren = time.perf_counter()
        with open(log_path, "wb") as log_f:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_f)
            assert proc.stdin is not None
            try:
                for frame in range(TOTAL_FRAMES):
                    img = render_frame(frame, assets, fonts)
                    if img.size != (W, H):
                        img = img.resize((W, H), R_LANCZOS)
                    if img.mode != "RGB":
                        img = img.convert("RGB")
                    proc.stdin.write(img.tobytes())
                    if (frame + 1) % 120 == 0 or frame + 1 == TOTAL_FRAMES:
                        el = time.perf_counter() - t_ren
                        fps_eff = (frame + 1) / max(1e-6, el)
                        eta = (TOTAL_FRAMES - frame - 1) / max(1e-6, fps_eff)
                        print(f"[render] {frame + 1:4d}/{TOTAL_FRAMES}  ({(frame + 1) / FPS:5.2f}s)  {fps_eff:5.1f} fr/s  elapsed {el:5.1f}s  eta {eta:4.1f}s")
            except BrokenPipeError:
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
                rc = proc.wait()

        if rc != 0:
            err_msg = log_path.read_text(encoding="utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg failed with exit code {rc}:\n{err_msg}")

    size_mb = OUTPUT_PATH.stat().st_size / (1024.0 * 1024.0)
    print(f"[done] Saved {OUTPUT_PATH} ({size_mb:.2f} MB) in {time.perf_counter() - t_start:.2f}s total.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
