#!/usr/bin/env python3
"""
Popular science explainer video rendered procedurally with Pillow, NumPy, and FFmpeg.

Topic: 为什么基于“文字接龙”的大语言模型可以生成视频？
Output: output.mp4 (written beside this script)
Specs: 1280x720, 30 FPS, 68.0 seconds (2040 frames), H.264 + AAC stereo procedural soundtrack.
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
# 1. Global Video Configuration & Color Palette
# =============================================================================

WIDTH = 1280
HEIGHT = 720
FPS = 30
DURATION = 68.0
TOTAL_FRAMES = int(round(DURATION * FPS))

SCRIPT_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = SCRIPT_DIR / "output.mp4"

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR

# Modern science-explainer dark editorial palette
BG_TOP = (15, 23, 46)
BG_BOTTOM = (7, 11, 24)
CARD_BG = (19, 28, 54)
CARD_BG_DARK = (12, 18, 36)
CARD_BORDER = (46, 63, 108)

CYAN = (56, 189, 248)
CYAN_BRIGHT = (125, 211, 252)
CYAN_SOFT = (16, 48, 78)

AMBER = (245, 158, 11)
AMBER_BRIGHT = (252, 211, 77)
AMBER_SOFT = (62, 42, 14)

CORAL = (251, 113, 133)
CORAL_BRIGHT = (253, 164, 175)
CORAL_SOFT = (66, 22, 38)

VIOLET = (167, 139, 250)
VIOLET_BRIGHT = (221, 214, 254)
VIOLET_SOFT = (42, 30, 78)

EMERALD = (52, 211, 153)
EMERALD_BRIGHT = (110, 231, 183)
EMERALD_SOFT = (15, 56, 44)

WHITE = (248, 250, 252)
TEXT_MAIN = (226, 232, 240)
TEXT_MUTED = (148, 163, 184)
TEXT_DIM = (100, 116, 139)

# Scene timing table: (start_sec, end_sec, badge_text, header_title, accent_rgb)
SCENES = [
    (0.0, 10.5, "01 · 悬念引入", "只会“文字接龙”的AI，怎么拍出电影？", CYAN),
    (10.5, 23.0, "02 · 秘密之一", "把视频切碎，翻译成“视觉积木”", AMBER),
    (23.0, 36.5, "03 · 秘密之二", "从“文字接龙”升级为“时空接龙”", VIOLET),
    (36.5, 50.0, "04 · 秘密之三", "看遍世界懂物理，扩散去噪变高清", EMERALD),
    (50.0, 60.0, "05 · 全景串联", "一条流水线看懂AI如何“写”出视频", CYAN),
    (60.0, 68.0, "06 · 核心总结", "万物皆可 Token，一切皆可“接龙”", AMBER),
]

# Synchronized Chinese narration captions: (start_sec, end_sec, text)
CAPTIONS = [
    (0.3, 3.8, "你可能听说过，大语言模型的绝活其实就是“文字接龙”——根据前面的字，猜下一个字。"),
    (3.8, 7.2, "可如今，同样基于这套思路的AI，输入一句话就能直接生成流畅逼真的视频！"),
    (7.2, 10.3, "只会猜下一个字的“文字大脑”，究竟是怎么学会拍电影的呢？"),
    (10.8, 14.5, "第一个秘密：在AI眼里，文字和视频没有本质区别，都要先切成“小积木”。"),
    (14.5, 18.8, "AI会把连续视频画面切成无数个“时空小方块”，再用视觉词典给每块编上数字号码。"),
    (18.8, 22.8, "这样文字是一串数字积木，视频也是一串数字积木——它们终于说同一种语言了！"),
    (23.3, 27.2, "既然文字和画面变成了同一种积木，大模型无需换大脑，直接把文字接龙升级为“时空接龙”。"),
    (27.2, 31.8, "读懂你的提示词后，注意力机制会把每个词和对应画面连起来，逐块猜出最合理的画面。"),
    (31.8, 36.2, "猜完第一帧的所有方块，再顺着时间继续猜第二帧、第三帧，静态画面就这样动了起来！"),
    (36.8, 41.0, "你可能会问：光靠猜方块，画面不会乱闪吗？为什么球会往下掉、海浪会往前涌？"),
    (41.0, 45.5, "因为AI看过海量真实视频，在亿万次接龙练习中，悄悄学会了重力、运动和光影规律。"),
    (45.5, 49.8, "再配合“扩散去噪”技术，像雕塑家打磨作品一样，把粗糙噪点一步步还原成高清画面！"),
    (50.3, 55.0, "把全过程连起来看：输入文字、切成统一积木、大模型时空接龙预测、再去噪解码成片。"),
    (55.0, 59.7, "看似天差地别的“写文章”和“拍视频”，底层竟然共享着同一套预测未来的数学魔法！"),
    (60.3, 64.4, "下次再看到惊艳的AI视频，记住这句话：万物皆可变成积木，一切皆可序列接龙。"),
    (64.4, 67.6, "当大模型学会预测下一个字，也学会预测下一帧画面，它便推开了模拟世界的大门。"),
]


# =============================================================================
# 2. Math, Easing & Color Utilities
# =============================================================================

def clamp01(x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    u = clamp01((x - edge0) / (edge1 - edge0))
    return u * u * (3.0 - 2.0 * u)


def ease_out_cubic(t: float) -> float:
    u = 1.0 - clamp01(t)
    return 1.0 - u * u * u


def ease_in_out_cubic(t: float) -> float:
    u = clamp01(t)
    if u < 0.5:
        return 4.0 * u * u * u
    v = -2.0 * u + 2.0
    return 1.0 - (v * v * v) / 2.0


def ease_out_back(t: float) -> float:
    u = clamp01(t)
    c1 = 1.70158
    c3 = c1 + 1.0
    v = u - 1.0
    return 1.0 + c3 * v * v * v + c1 * v * v


def rgba(rgb: Tuple[int, int, int], alpha: float) -> Tuple[int, int, int, int]:
    a = max(0, min(255, int(round(alpha))))
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), a)


def lerp_color(
    c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    u = clamp01(t)
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * u)),
        int(round(c1[1] + (c2[1] - c1[1]) * u)),
        int(round(c1[2] + (c2[2] - c1[2]) * u)),
    )


def cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    t: float,
) -> Tuple[float, float]:
    u = clamp01(t)
    inv = 1.0 - u
    b0 = inv * inv * inv
    b1 = 3.0 * inv * inv * u
    b2 = 3.0 * inv * u * u
    b3 = u * u * u
    return (
        b0 * p0[0] + b1 * p1[0] + b2 * p2[0] + b3 * p3[0],
        b0 * p0[1] + b1 * p1[1] + b2 * p2[1] + b3 * p3[1],
    )


def quad_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    t: float,
) -> Tuple[float, float]:
    u = clamp01(t)
    inv = 1.0 - u
    return (
        inv * inv * p0[0] + 2.0 * inv * u * p1[0] + u * u * p2[0],
        inv * inv * p0[1] + 2.0 * inv * u * p1[1] + u * u * p2[1],
    )


# =============================================================================
# 3. Cross-Platform CJK Font Discovery & Typography Helpers
# =============================================================================

class FontBook:
    """Discovers crisp Simplified Chinese regular & bold fonts locally and caches sizes."""

    def __init__(self) -> None:
        self.reg_spec, self.bold_spec = self._discover_cjk_fonts()
        self.faux_bold = self.reg_spec == self.bold_spec
        self._cache: Dict[Tuple[int, bool], ImageFont.FreeTypeFont] = {}
        self._ref_metrics: Dict[Tuple[int, bool], Tuple[float, float]] = {}

    @staticmethod
    def _has_cjk_glyphs(font: ImageFont.FreeTypeFont) -> bool:
        try:
            bitmaps = []
            for ch in ("中", "龙", "视"):
                im = Image.new("L", (40, 40), 0)
                dr = ImageDraw.Draw(im)
                dr.text((4, 4), ch, font=font, fill=255)
                arr = np.asarray(im, dtype=np.uint8)
                if int(arr.sum()) < 400:
                    return False
                bitmaps.append(arr)
            if np.array_equal(bitmaps[0], bitmaps[1]) or np.array_equal(bitmaps[1], bitmaps[2]):
                return False
            return True
        except Exception:
            return False

    @staticmethod
    def _score_face(path: str, family: str, style: str, want_bold: bool) -> int:
        p_low = path.lower()
        fam = (family or "").lower()
        sty = (style or "").lower()
        score = 0

        # Prefer clean sans-serif Simplified Chinese families
        if any(k in fam or k in p_low for k in ("pingfang", "noto sans cjk", "source han sans", "yahei", "msyh", "hiragino sans gb", "heiti", "dengxian", "wqy")):
            score += 40
        if any(k in fam or k in p_low for k in ("sc", "hans", "gb", "cn", "msyh", "simhei", "wqy")):
            score += 30
        if "hk" in fam or "tc" in fam or "jp" in fam or "kr" in fam:
            score -= 10
        if "song" in fam or "serif" in fam or "kai" in fam or "fangsong" in fam:
            score -= 15

        if want_bold:
            if any(k in sty or k in p_low for k in ("bold", "semibold", "demibold", "w6", "heavy", "msyhbd", "dengb")):
                score += 45
            elif "medium" in sty:
                score += 25
            elif any(k in sty for k in ("ultralight", "thin", "light", "extralight")):
                score -= 35
        else:
            if any(k in sty for k in ("regular", "normal", "book", "w3")):
                score += 40
            elif "medium" in sty:
                score += 22
            elif any(k in sty for k in ("ultralight", "thin", "extralight")):
                score -= 40
            elif "light" in sty:
                score -= 15
            elif "bold" in sty or "heavy" in sty:
                score -= 12

        return score

    def _collect_candidate_paths(self) -> List[str]:
        candidates: List[str] = []
        env_font = os.environ.get("EXPLAINER_FONT")
        if env_font and os.path.isfile(env_font):
            candidates.append(env_font)

        known_paths = [
            # macOS
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
            # Linux
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.otf",
            "/usr/share/fonts/truetype/noto/NotoSansSC-Bold.otf",
            "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf",
            "/usr/share/fonts/opentype/source-han-sans/SourceHanSansCN-Regular.otf",
            "/usr/share/fonts/opentype/source-han-sans/SourceHanSansCN-Bold.otf",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
            # Windows
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/Deng.ttf",
            "C:/Windows/Fonts/Dengb.ttf",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/simsun.ttc",
        ]
        for p in known_paths:
            if os.path.isfile(p) and p not in candidates:
                candidates.append(p)

        # Query fontconfig if available
        if shutil.which("fc-list"):
            try:
                res = subprocess.run(
                    ["fc-list", ":lang=zh", "-f", "%{file}\n"],
                    capture_output=True,
                    text=True,
                    timeout=4,
                    check=False,
                )
                for line in res.stdout.splitlines():
                    fp = line.strip()
                    if fp and os.path.isfile(fp) and fp not in candidates:
                        candidates.append(fp)
            except Exception:
                pass

        # Fallback scan of standard font directories if still sparse
        if len(candidates) < 2:
            scan_dirs = [
                "/System/Library/Fonts",
                "/Library/Fonts",
                os.path.expanduser("~/Library/Fonts"),
                "/usr/share/fonts",
                "/usr/local/share/fonts",
                os.path.expanduser("~/.local/share/fonts"),
                "C:/Windows/Fonts",
            ]
            cjk_hints = ("cjk", "noto", "pingfang", "heiti", "yahei", "msyh", "han", "wqy", "hiragino", "song", "deng", "sim", "fallback", "unicode")
            for base in scan_dirs:
                if not os.path.isdir(base):
                    continue
                for root, _dirs, files in os.walk(base):
                    for fn in files:
                        low = fn.lower()
                        if low.endswith((".ttc", ".ttf", ".otf")) and any(h in low for h in cjk_hints):
                            fp = os.path.join(root, fn)
                            if fp not in candidates:
                                candidates.append(fp)
        return candidates

    def _discover_cjk_fonts(self) -> Tuple[Tuple[str, int], Tuple[str, int]]:
        candidates = self._collect_candidate_paths()
        best_reg: Optional[Tuple[int, str, int]] = None
        best_bold: Optional[Tuple[int, str, int]] = None

        for path in candidates[:45]:
            max_idx = 18 if path.lower().endswith(".ttc") else 1
            for idx in range(max_idx):
                try:
                    f = ImageFont.truetype(path, 24, index=idx)
                except OSError:
                    break
                except Exception:
                    continue
                if not self._has_cjk_glyphs(f):
                    # If index 0 fails on a non-CJK font, skip remaining indices
                    if idx == 0 and max_idx > 1:
                        try:
                            fam0, _ = f.getname()
                            if fam0 and not any(k in fam0.lower() for k in ("pingfang", "noto", "hiragino", "heiti", "song", "yahei", "han", "cjk", "wqy", "sim", "deng")):
                                break
                        except Exception:
                            pass
                    continue
                try:
                    family, style = f.getname()
                except Exception:
                    family, style = ("", "")

                s_reg = self._score_face(path, family, style, want_bold=False)
                s_bold = self._score_face(path, family, style, want_bold=True)
                if best_reg is None or s_reg > best_reg[0]:
                    best_reg = (s_reg, path, idx)
                if best_bold is None or s_bold > best_bold[0]:
                    best_bold = (s_bold, path, idx)

        if best_reg is None:
            raise RuntimeError(
                "No usable Chinese (CJK) TrueType/OpenType font found on this system. "
                "Please install Noto Sans CJK SC (or set EXPLAINER_FONT=/path/to/cjk_font.ttf)."
            )
        if best_bold is None:
            best_bold = best_reg
        return (best_reg[1], best_reg[2]), (best_bold[1], best_bold[2])

    def get(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (int(size), bool(bold))
        if key not in self._cache:
            path, idx = self.bold_spec if bold else self.reg_spec
            self._cache[key] = ImageFont.truetype(path, int(size), index=idx)
        return self._cache[key]

    def ref_vertical(self, size: int, bold: bool = False) -> Tuple[float, float]:
        key = (int(size), bool(bold))
        if key not in self._ref_metrics:
            f = self.get(size, bold)
            dummy = Image.new("RGB", (8, 8))
            dr = ImageDraw.Draw(dummy)
            b = dr.textbbox((0, 0), "中文Ag", font=f)
            self._ref_metrics[key] = (float(b[1]), float(b[3] - b[1]))
        return self._ref_metrics[key]


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> Tuple[float, float]:
    if not text:
        return (0.0, 0.0)
    b = draw.textbbox((0, 0), text, font=font)
    return (float(b[2] - b[0]), float(b[3] - b[1]))


def draw_text(
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    xy: Tuple[float, float],
    text: str,
    size: int,
    fill: Tuple[int, ...],
    bold: bool = False,
    align_x: str = "left",
    align_y: str = "top",
    max_width: Optional[float] = None,
) -> Tuple[float, float]:
    """Draws crisp CJK/Latin text with optional auto-shrinking and baseline-stable alignment."""
    if not text:
        return (0.0, 0.0)

    cur_size = int(size)
    font = fonts.get(cur_size, bold=bold)
    b = draw.textbbox((0, 0), text, font=font)
    tw = float(b[2] - b[0])
    if max_width is not None and tw > max_width and cur_size > 12:
        while tw > max_width and cur_size > 12:
            cur_size -= 1
            font = fonts.get(cur_size, bold=bold)
            b = draw.textbbox((0, 0), text, font=font)
            tw = float(b[2] - b[0])

    ref_y0, ref_h = fonts.ref_vertical(cur_size, bold=bold)
    x, y = float(xy[0]), float(xy[1])

    if align_x == "center":
        tx = x - tw * 0.5 - b[0]
    elif align_x == "right":
        tx = x - tw - b[0]
    else:
        tx = x - b[0]

    if align_y == "center":
        ty = y - ref_h * 0.5 - ref_y0
    elif align_y == "bottom":
        ty = y - ref_h - ref_y0
    else:
        ty = y - ref_y0

    use_faux = bold and fonts.faux_bold and cur_size >= 20 and (len(fill) < 4 or fill[3] >= 200)
    if use_faux:
        draw.text((tx, ty), text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
    else:
        draw.text((tx, ty), text, font=font, fill=fill)
    return (tw, ref_h)


def wrap_text_cjk(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: float,
) -> List[str]:
    """Wraps Chinese/mixed text cleanly without breaking ASCII words or dangling punctuation."""
    no_start = set("，。？！：；、”）》】.,?!:;)")
    tokens: List[str] = []
    buf = ""
    for ch in text:
        if ch.isascii() and (ch.isalnum() or ch in "._-+/%#"):
            buf += ch
        else:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
    if buf:
        tokens.append(buf)

    lines: List[str] = []
    cur = ""
    for tok in tokens:
        if tok == "\n":
            lines.append(cur)
            cur = ""
            continue
        cand = cur + tok
        w, _ = text_size(draw, cand, font)
        if w <= max_width or not cur:
            cur = cand
        else:
            if tok in no_start and len(cur) > 1:
                lines.append(cur + tok)
                cur = ""
            else:
                lines.append(cur.rstrip())
                cur = tok.lstrip()
    if cur:
        lines.append(cur.rstrip())
    return lines


def draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    x: float,
    y: float,
    text: str,
    size: int,
    max_width: float,
    fill: Tuple[int, ...],
    bold: bool = False,
    align_x: str = "left",
    line_gap: float = 8.0,
) -> float:
    font = fonts.get(size, bold=bold)
    lines = wrap_text_cjk(draw, text, font, max_width)
    _, ref_h = fonts.ref_vertical(size, bold=bold)
    step = ref_h + line_gap
    cy = y
    for line in lines:
        draw_text(draw, fonts, (x, cy), line, size=size, fill=fill, bold=bold, align_x=align_x, align_y="top")
        cy += step
    return len(lines) * step - line_gap if lines else 0.0


# =============================================================================
# 4. Drawing Primitives, Glows & Procedural Sunset Mini-Video Engine
# =============================================================================

def safe_rounded_rect(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[float, float, float, float],
    radius: float,
    fill: Optional[Tuple[int, ...]] = None,
    outline: Optional[Tuple[int, ...]] = None,
    width: int = 1,
) -> None:
    x0, y0, x1, y1 = xy
    if x1 - x0 < 1.0 or y1 - y0 < 1.0:
        return
    r = max(0.0, min(float(radius), (x1 - x0) * 0.5, (y1 - y0) * 0.5))
    draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=width)


def make_radial_glow(radius: int, color: Tuple[int, int, int], max_alpha: int = 90) -> Image.Image:
    size = radius * 2
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx = (xx - radius) / float(radius)
    dy = (yy - radius) / float(radius)
    dist2 = dx * dx + dy * dy
    falloff = np.exp(-dist2 * 3.4) * np.clip(1.0 - np.sqrt(dist2), 0.0, 1.0)
    alpha = np.clip(falloff * max_alpha, 0, 255).astype(np.uint8)
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:, :, 0] = color[0]
    arr[:, :, 1] = color[1]
    arr[:, :, 2] = color[2]
    arr[:, :, 3] = alpha
    return Image.fromarray(arr, mode="RGBA")


def paste_glow(img: Image.Image, glow_sprite: Image.Image, cx: float, cy: float) -> None:
    w, h = glow_sprite.size
    img.paste(glow_sprite, (int(round(cx - w * 0.5)), int(round(cy - h * 0.5))), glow_sprite)


def draw_arrow_segment(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    color: Tuple[int, ...],
    width: int = 3,
    head_len: float = 11.0,
    head_half_w: float = 6.0,
) -> None:
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 2.0:
        return
    ux, uy = dx / dist, dy / dist
    px, py = -uy, ux
    tip_base_x = x1 - ux * head_len
    tip_base_y = y1 - uy * head_len
    draw.line([(x0, y0), (tip_base_x, tip_base_y)], fill=color, width=width)
    pts = [
        (x1, y1),
        (tip_base_x + px * head_half_w, tip_base_y + py * head_half_w),
        (tip_base_x - px * head_half_w, tip_base_y - py * head_half_w),
    ]
    draw.polygon(pts, fill=color)


def draw_checkmark(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    color: Tuple[int, ...],
    width: int = 3,
) -> None:
    pts = [
        (cx - r * 0.55, cy + r * 0.02),
        (cx - r * 0.12, cy + r * 0.45),
        (cx + r * 0.62, cy - r * 0.42),
    ]
    draw.line(pts, fill=color, width=width, joint="curve")


def draw_cross(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    color: Tuple[int, ...],
    width: int = 3,
) -> None:
    d = r * 0.48
    draw.line([(cx - d, cy - d), (cx + d, cy + d)], fill=color, width=width)
    draw.line([(cx + d, cy - d), (cx - d, cy + d)], fill=color, width=width)


def draw_play_triangle(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    color: Tuple[int, ...],
) -> None:
    pts = [
        (cx - size * 0.42, cy - size * 0.52),
        (cx - size * 0.42, cy + size * 0.52),
        (cx + size * 0.58, cy),
    ]
    draw.polygon(pts, fill=color)


def draw_film_icon(draw: ImageDraw.ImageDraw, x: float, y: float, size: float, color: Tuple[int, ...]) -> None:
    safe_rounded_rect(draw, (x, y, x + size, y + size * 0.76), 4, outline=color, width=2)
    h = size * 0.76
    for i in range(3):
        sy = y + 4 + i * ((h - 10) / 2.2)
        draw.rectangle([x + 3, sy, x + 6, sy + 3], fill=color)
        draw.rectangle([x + size - 6, sy, x + size - 3, sy + 3], fill=color)
    draw_play_triangle(draw, x + size * 0.52, y + h * 0.5, size * 0.34, color)


def draw_text_icon(draw: ImageDraw.ImageDraw, x: float, y: float, size: float, color: Tuple[int, ...]) -> None:
    safe_rounded_rect(draw, (x, y, x + size, y + size * 0.82), 4, outline=color, width=2)
    draw.line([(x + 5, y + size * 0.26), (x + size - 5, y + size * 0.26)], fill=color, width=2)
    draw.line([(x + 5, y + size * 0.46), (x + size - 8, y + size * 0.46)], fill=color, width=2)
    draw.line([(x + 5, y + size * 0.66), (x + size * 0.58, y + size * 0.66)], fill=color, width=2)


class SunsetVideoEngine:
    """Fast vectorized procedural '夕阳下的海浪与海鸥' mini-video generator."""

    def __init__(self) -> None:
        self._grids: Dict[Tuple[int, int], Tuple[np.ndarray, np.ndarray]] = {}
        rng = np.random.default_rng(2026)
        self._fixed_noise = rng.normal(128.0, 74.0, size=(238, 410, 3)).astype(np.float32)
        self._fixed_noise = np.clip(self._fixed_noise, 0.0, 255.0)

    def _get_grid(self, w: int, h: int) -> Tuple[np.ndarray, np.ndarray]:
        key = (w, h)
        if key not in self._grids:
            xx = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
            yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
            self._grids[key] = (xx, yy)
        return self._grids[key]

    def render(self, w: int, h: int, phase: float) -> Image.Image:
        xx, yy = self._get_grid(w, h)
        aspect = float(w) / float(h)
        horizon = 0.56

        # Sky gradient: deep twilight -> rose magenta -> coral -> warm gold at horizon
        sky_t = np.clip(yy / horizon, 0.0, 1.0)
        sky_r = 20.0 + 185.0 * (sky_t ** 1.35) + 50.0 * (sky_t ** 3.0)
        sky_g = 28.0 + 72.0 * (sky_t ** 1.6) + 102.0 * (sky_t ** 3.2)
        sky_b = 76.0 + 48.0 * np.sin(sky_t * math.pi * 0.78) - 24.0 * (sky_t ** 2.5)

        # Soft drifting warm clouds
        cloud_y1 = np.exp(-((yy - 0.24) / 0.085) ** 2)
        cloud_x1 = 0.5 + 0.5 * np.sin(xx * 8.2 - phase * 0.45 + 0.8 * np.sin(xx * 3.1))
        cloud_m1 = np.clip((cloud_x1 - 0.46) * 2.1, 0.0, 1.0) * cloud_y1

        cloud_y2 = np.exp(-((yy - 0.37) / 0.06) ** 2)
        cloud_x2 = 0.5 + 0.5 * np.sin(xx * 10.5 - phase * 0.72 + 2.2)
        cloud_m2 = np.clip((cloud_x2 - 0.55) * 2.2, 0.0, 1.0) * cloud_y2

        cloud_mask = np.clip(cloud_m1 * 0.55 + cloud_m2 * 0.48, 0.0, 0.85)
        sky_r = sky_r * (1.0 - cloud_mask) + 255.0 * cloud_mask
        sky_g = sky_g * (1.0 - cloud_mask) + 178.0 * cloud_mask
        sky_b = sky_b * (1.0 - cloud_mask) + 148.0 * cloud_mask

        # Glowing sun
        sx = 0.48 + 0.02 * math.sin(phase * 0.35)
        sy = 0.41 + 0.018 * math.sin(phase * 0.5)
        dist = np.sqrt(((xx - sx) * aspect) ** 2 + (yy - sy) ** 2)
        halo = np.exp(-dist * 3.8)
        disc = np.clip((0.115 - dist) / 0.018, 0.0, 1.0)

        sky_r = np.clip(sky_r + halo * 105.0, 0.0, 255.0)
        sky_g = np.clip(sky_g + halo * 86.0, 0.0, 255.0)
        sky_b = np.clip(sky_b + halo * 38.0, 0.0, 255.0)

        sky_r = sky_r * (1.0 - disc) + 255.0 * disc
        sky_g = sky_g * (1.0 - disc) + 245.0 * disc
        sky_b = sky_b * (1.0 - disc) + 206.0 * disc

        # Distant dark violet mountain silhouettes along horizon
        mtn_h = (
            0.055 * np.exp(-((xx - 0.14) / 0.13) ** 2)
            + 0.042 * np.exp(-((xx - 0.27) / 0.10) ** 2)
            + 0.048 * np.exp(-((xx - 0.86) / 0.14) ** 2)
        )
        is_mtn = (yy < horizon) & (yy > (horizon - mtn_h))
        sky_r = np.where(is_mtn, 36.0, sky_r)
        sky_g = np.where(is_mtn, 28.0, sky_g)
        sky_b = np.where(is_mtn, 58.0, sky_b)

        # Animated ocean below horizon
        dy = np.clip((yy - horizon) / (1.0 - horizon), 0.0, 1.0)
        sea_r = 68.0 * (1.0 - dy) + 12.0 * dy
        sea_g = 52.0 * (1.0 - dy) + 34.0 * dy
        sea_b = 98.0 * (1.0 - dy) + 74.0 * dy

        # Rolling surface ripples
        wave1 = np.sin(dy * 38.0 - phase * 4.4 + 1.4 * np.sin(xx * 10.0 + phase * 1.1))
        wave2 = np.sin(dy * 64.0 - phase * 6.2 - 1.0 * np.cos(xx * 15.0 - phase * 0.9))
        ripples = 0.62 * wave1 + 0.38 * wave2

        # Sun reflection shimmer path across water
        spread = 0.055 + 0.19 * (dy ** 0.9)
        sun_col = np.exp(-((xx - sx) / spread) ** 2)
        shimmer = np.clip((ripples + 0.35) * 1.15, 0.0, 1.0) * sun_col
        sparkle = np.clip((ripples - 0.52) * 3.6, 0.0, 1.0) * sun_col

        sea_r = np.clip(sea_r + shimmer * 185.0 + sparkle * 75.0 + ripples * 10.0, 0.0, 255.0)
        sea_g = np.clip(sea_g + shimmer * 132.0 + sparkle * 72.0 + ripples * 12.0, 0.0, 255.0)
        sea_b = np.clip(sea_b + shimmer * 42.0 + sparkle * 55.0 + ripples * 18.0, 0.0, 255.0)

        # Foreground dynamic wave crest with bright foam edge
        crest_y = 0.835 + 0.032 * np.sin(xx * 7.5 + phase * 2.6) + 0.014 * np.sin(xx * 15.0 - phase * 3.8)
        in_crest = yy > crest_y
        foam = np.exp(-((yy - crest_y) / 0.014) ** 2) * (yy >= horizon)
        sea_r = np.where(in_crest, 10.0 + (yy - crest_y) * 50.0, sea_r)
        sea_g = np.where(in_crest, 36.0 + (yy - crest_y) * 85.0, sea_g)
        sea_b = np.where(in_crest, 76.0 + (yy - crest_y) * 120.0, sea_b)

        sea_r = np.clip(sea_r + foam * 185.0, 0.0, 255.0)
        sea_g = np.clip(sea_g + foam * 205.0, 0.0, 255.0)
        sea_b = np.clip(sea_b + foam * 220.0, 0.0, 255.0)

        # Combine sky & sea
        is_sea = yy >= horizon
        rr = np.where(is_sea, sea_r, sky_r)
        gg = np.where(is_sea, sea_g, sky_g)
        bb = np.where(is_sea, sea_b, sky_b)

        rgb = np.stack([rr, gg, bb], axis=-1).astype(np.uint8)
        im = Image.fromarray(rgb, mode="RGB")

        # Draw two animated gliding seagulls with flapping wings
        dr = ImageDraw.Draw(im)
        birds = [
            ((0.64 + 0.095 * math.sin(phase * 0.55)) % 1.0, 0.29 + 0.025 * math.cos(phase * 0.9), 1.0, phase * 7.5),
            ((0.76 + 0.08 * math.sin(phase * 0.55 + 0.6)) % 1.0, 0.21 + 0.02 * math.sin(phase * 0.8 + 1.0), 0.72, phase * 8.2 + 1.4),
        ]
        for bx_n, by_n, sc, flap_ph in birds:
            bx = bx_n * w
            by = by_n * h
            span = max(8.0, w * 0.055 * sc)
            lift = math.sin(flap_ph) * span * 0.42
            lw = max(2, int(round(w * 0.008 * sc)))
            bird_col = (24, 20, 42)
            # Left wing curve (3-point polyline)
            dr.line(
                [
                    (bx - span, by - lift),
                    (bx - span * 0.45, by - span * 0.22 - lift * 0.35),
                    (bx, by + span * 0.06),
                ],
                fill=bird_col,
                width=lw,
                joint="curve",
            )
            # Right wing curve
            dr.line(
                [
                    (bx, by + span * 0.06),
                    (bx + span * 0.45, by - span * 0.22 - lift * 0.35),
                    (bx + span, by - lift),
                ],
                fill=bird_col,
                width=lw,
                joint="curve",
            )

        return im

    def render_denoising(self, w: int, h: int, phase: float, clarity: float) -> Image.Image:
        """Renders the sunset scene progressively transitioning from Gaussian noise to crisp HD."""
        c = clamp01(clarity)
        clean = self.render(w, h, phase)

        # Progressive Gaussian blur for coarse-to-fine denoising
        blur_rad = max(0.0, (1.0 - smoothstep(0.12, 0.84, c)) * 9.5)
        base_img = clean.filter(ImageFilter.GaussianBlur(radius=blur_rad)) if blur_rad > 0.35 else clean
        base_arr = np.asarray(base_img, dtype=np.float32)

        noise = self._fixed_noise
        if noise.shape[0] != h or noise.shape[1] != w:
            noise_im = Image.fromarray(noise.astype(np.uint8), mode="RGB").resize((w, h), RESAMPLE_BILINEAR)
            noise = np.asarray(noise_im, dtype=np.float32)

        # Subtle deterministic grain shimmer while noisy
        shift_x = int(phase * 18) % w
        noise_rolled = np.roll(noise, shift_x, axis=1)
        noise_mix = 0.82 * noise + 0.18 * noise_rolled

        noise_weight = (1.0 - smoothstep(0.0, 0.90, c)) ** 1.35
        out = base_arr * (1.0 - noise_weight) + noise_mix * noise_weight
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB")


# =============================================================================
# 5. Pre-rendered Background, Particles, Header & Subtitles
# =============================================================================

class StudioAssets:
    """Caches static canvas background, glow sprites, and ambient particle seeds."""

    def __init__(self) -> None:
        self.base_bg = self._build_background()
        self.black_img = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        self.glows = {
            "cyan": make_radial_glow(220, CYAN, max_alpha=46),
            "amber": make_radial_glow(220, AMBER, max_alpha=44),
            "violet": make_radial_glow(230, VIOLET, max_alpha=48),
            "emerald": make_radial_glow(220, EMERALD, max_alpha=42),
            "coral": make_radial_glow(170, CORAL, max_alpha=52),
            "small_amber": make_radial_glow(80, AMBER, max_alpha=75),
            "small_cyan": make_radial_glow(80, CYAN, max_alpha=75),
        }
        rng = np.random.default_rng(42)
        self.particles = [
            (
                float(rng.uniform(0, WIDTH)),
                float(rng.uniform(0, HEIGHT)),
                float(rng.uniform(6.0, 18.0)),
                float(rng.uniform(1.4, 3.2)),
                float(rng.uniform(0.0, math.tau)),
                [CYAN, AMBER, VIOLET, EMERALD][i % 4],
            )
            for i in range(34)
        ]

    @staticmethod
    def _build_background() -> Image.Image:
        yy = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]

        # Subtle radial highlight centered in upper-middle stage
        rad = np.exp(-(((xx - 0.5) * 1.4) ** 2 + ((yy - 0.36) * 1.6) ** 2) * 1.8)
        r = BG_TOP[0] * (1.0 - yy) + BG_BOTTOM[0] * yy + rad * 18.0
        g = BG_TOP[1] * (1.0 - yy) + BG_BOTTOM[1] * yy + rad * 26.0
        b = BG_TOP[2] * (1.0 - yy) + BG_BOTTOM[2] * yy + rad * 52.0

        arr = np.stack([np.clip(r, 0, 255), np.clip(g, 0, 255), np.clip(b, 0, 255)], axis=-1).astype(np.uint8)
        im = Image.fromarray(arr, mode="RGB")

        # Subtle scientific coordinate dot-grid
        dr = ImageDraw.Draw(im, "RGBA")
        for gx in range(32, WIDTH, 48):
            for gy in range(32, HEIGHT, 48):
                dr.ellipse([gx - 1, gy - 1, gx + 1, gy + 1], fill=(148, 163, 184, 20))
        return im

    def fresh_canvas(self, t: float, accent: Tuple[int, int, int]) -> Image.Image:
        img = self.base_bg.copy()
        # Ambient drifting glows matching scene mood
        if accent == CYAN:
            paste_glow(img, self.glows["cyan"], 240 + 40 * math.sin(t * 0.25), 220)
            paste_glow(img, self.glows["violet"], 1040, 480 + 30 * math.cos(t * 0.3))
        elif accent == AMBER:
            paste_glow(img, self.glows["amber"], 280, 240 + 30 * math.sin(t * 0.3))
            paste_glow(img, self.glows["cyan"], 1010 + 35 * math.cos(t * 0.25), 460)
        elif accent == VIOLET:
            paste_glow(img, self.glows["violet"], 340, 260)
            paste_glow(img, self.glows["amber"], 960, 420 + 25 * math.sin(t * 0.3))
        else:
            paste_glow(img, self.glows["emerald"], 320, 320)
            paste_glow(img, self.glows["violet"], 980, 340)

        # Gentle floating stardust particles
        dr = ImageDraw.Draw(img, "RGBA")
        for px0, py0, speed, rad, ph, col in self.particles:
            px = (px0 + t * speed * 0.45) % WIDTH
            py = (py0 - t * speed * 0.35 + 8.0 * math.sin(t * 0.8 + ph)) % HEIGHT
            alpha = int(28 + 26 * (0.5 + 0.5 * math.sin(t * 1.4 + ph)))
            dr.ellipse([px - rad, py - rad, px + rad, py + rad], fill=rgba(col, alpha))
        return img


def draw_card(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[float, float, float, float],
    radius: float = 18.0,
    fill: Tuple[int, int, int] = CARD_BG,
    fill_alpha: int = 232,
    border: Tuple[int, int, int] = CARD_BORDER,
    border_alpha: int = 190,
    border_width: int = 2,
    top_accent: Optional[Tuple[int, int, int]] = None,
) -> None:
    x0, y0, x1, y1 = xy
    # Subtle drop shadow
    safe_rounded_rect(draw, (x0 + 4, y0 + 6, x1 + 4, y1 + 8), radius, fill=(3, 6, 16, 115))
    safe_rounded_rect(
        draw,
        (x0, y0, x1, y1),
        radius,
        fill=rgba(fill, fill_alpha),
        outline=rgba(border, border_alpha),
        width=border_width,
    )
    if top_accent is not None:
        safe_rounded_rect(
            draw,
            (x0 + 22, y0 + 1, x1 - 22, y0 + 5),
            2,
            fill=rgba(top_accent, 220),
        )


def draw_header(
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    scene_idx: int,
    t_local: float,
) -> None:
    _, _, badge_text, title_text, accent = SCENES[scene_idx]
    enter = ease_out_cubic(clamp01(t_local / 0.45))
    dy = (1.0 - enter) * -14.0
    alpha = int(255 * enter)

    # Chapter pill
    bx0, by0, bx1, by1 = 46, 30 + dy, 214, 68 + dy
    safe_rounded_rect(
        draw,
        (bx0, by0, bx1, by1),
        19,
        fill=rgba(lerp_color(CARD_BG, accent, 0.24), int(235 * enter)),
        outline=rgba(accent, int(215 * enter)),
        width=2,
    )
    draw_text(
        draw,
        fonts,
        ((bx0 + bx1) * 0.5, (by0 + by1) * 0.5),
        badge_text,
        size=18,
        fill=rgba(WHITE, alpha),
        bold=True,
        align_x="center",
        align_y="center",
    )

    # Scene title
    draw_text(
        draw,
        fonts,
        (234, 49 + dy),
        title_text,
        size=28,
        fill=rgba(WHITE, alpha),
        bold=True,
        align_x="left",
        align_y="center",
        max_width=790,
    )

    # Top-right 6-step progress capsules
    sx = 1054
    sy = 44
    for i in range(len(SCENES)):
        is_cur = i == scene_idx
        is_done = i < scene_idx
        w = 34 if is_cur else 20
        col = accent if is_cur else (TEXT_MUTED if is_done else CARD_BORDER)
        a = 245 if is_cur else (165 if is_done else 110)
        safe_rounded_rect(draw, (sx, sy, sx + w, sy + 10), 5, fill=rgba(col, a))
        sx += w + 8

    # Subtle separator line under header
    draw.line([(46, 86), (WIDTH - 46, 86)], fill=(51, 65, 102, 110), width=1)


def draw_subtitle_and_progress(
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    t: float,
    accent: Tuple[int, int, int],
) -> None:
    # Find active caption
    active_text = ""
    cap_alpha = 0.0
    for s0, s1, txt in CAPTIONS:
        if s0 <= t <= s1:
            active_text = txt
            fade_in = smoothstep(s0, s0 + 0.28, t)
            fade_out = 1.0 - smoothstep(s1 - 0.26, s1, t)
            cap_alpha = min(fade_in, fade_out)
            break

    if active_text and cap_alpha > 0.02:
        box = (78, 604, WIDTH - 78, 692)
        safe_rounded_rect(
            draw,
            box,
            18,
            fill=(10, 15, 32, int(222 * cap_alpha)),
            outline=rgba(accent, int(135 * cap_alpha)),
            width=2,
        )
        # Left colored indicator strip
        safe_rounded_rect(
            draw,
            (92, 620, 98, 676),
            3,
            fill=rgba(accent, int(240 * cap_alpha)),
        )

        # Auto-wrap subtitle neatly (1 or 2 lines vertically centered)
        font_sz = 23
        f = fonts.get(font_sz, bold=False)
        lines = wrap_text_cjk(draw, active_text, f, max_width=WIDTH - 220)
        if len(lines) > 2:
            font_sz = 20
            f = fonts.get(font_sz, bold=False)
            lines = wrap_text_cjk(draw, active_text, f, max_width=WIDTH - 220)
        _, ref_h = fonts.ref_vertical(font_sz, bold=False)
        gap = 8.0
        total_h = len(lines) * ref_h + max(0, len(lines) - 1) * gap
        start_y = 648.0 - total_h * 0.5
        for idx, line in enumerate(lines[:2]):
            draw_text(
                draw,
                fonts,
                (WIDTH * 0.5 + 8, start_y + idx * (ref_h + gap)),
                line,
                size=font_sz,
                fill=rgba(WHITE, int(248 * cap_alpha)),
                bold=False,
                align_x="center",
                align_y="top",
            )

    # Bottom hairline timeline bar
    draw.rectangle([0, HEIGHT - 5, WIDTH, HEIGHT], fill=(24, 34, 62, 180))
    prog_w = int(round(WIDTH * clamp01(t / DURATION)))
    if prog_w > 0:
        draw.rectangle([0, HEIGHT - 5, prog_w, HEIGHT], fill=rgba(accent, 235))


# =============================================================================
# 6. Six Complete Animated Science Scenes
# =============================================================================

def render_scene_1(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 1 (0.0 - 10.5s): The Hook — Next-word prediction vs AI Video."""
    left_enter = ease_out_cubic(clamp01(tl / 0.75))
    mid_enter = ease_out_back(clamp01((tl - 3.6) / 0.7))
    right_enter = ease_out_cubic(clamp01((tl - 3.0) / 0.85))

    # --- LEFT CARD: LLM Text Prediction ---
    lx_off = (1.0 - left_enter) * -45.0
    lx0, ly0, lx1, ly1 = 52 + lx_off, 124, 542 + lx_off, 566
    draw_card(draw, (lx0, ly0, lx1, ly1), border=CYAN, border_alpha=155, top_accent=CYAN)

    draw_text_icon(draw, lx0 + 24, ly0 + 20, 26, rgba(CYAN_BRIGHT, 240))
    draw_text(draw, fonts, (lx0 + 62, ly0 + 31), "大语言模型：文字接龙", size=23, fill=WHITE, bold=True, align_y="center")

    # Prompt display area
    px0, py0, px1, py1 = lx0 + 24, ly0 + 68, lx1 - 24, ly0 + 150
    safe_rounded_rect(draw, (px0, py0, px1, py1), 12, fill=rgba(CARD_BG_DARK, 240), outline=rgba(CARD_BORDER, 200), width=1)
    draw_text(draw, fonts, (px0 + 16, py0 + 12), "输入上文，预测下一个字：", size=15, fill=TEXT_MUTED)

    base_prompt = "夕阳下的海面，海鸥正"
    # Typewriter reveal of base_prompt in first 2.0s
    n_chars = int(round(clamp01((tl - 0.3) / 1.8) * len(base_prompt)))
    shown_prompt = base_prompt[:n_chars]
    pw, _ = draw_text(draw, fonts, (px0 + 16, py0 + 42), shown_prompt, size=22, fill=TEXT_MAIN, bold=False)

    cur_x = px0 + 18 + pw
    # Token 1 "飞" pops in at tl = 3.0s
    if tl >= 2.9:
        p1 = ease_out_back(clamp01((tl - 2.9) / 0.4))
        bw = 34 * p1
        safe_rounded_rect(draw, (cur_x, py0 + 36, cur_x + bw, py0 + 70), 8, fill=rgba(CYAN_SOFT, 240), outline=rgba(CYAN, 235), width=2)
        if p1 > 0.45:
            draw_text(draw, fonts, (cur_x + bw * 0.5, py0 + 53), "飞", size=21, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")
        cur_x += bw + 6

    # Token 2 "翔" pops in at tl = 4.6s
    if tl >= 4.5:
        p2 = ease_out_back(clamp01((tl - 4.5) / 0.4))
        bw2 = 34 * p2
        safe_rounded_rect(draw, (cur_x, py0 + 36, cur_x + bw2, py0 + 70), 8, fill=rgba(EMERALD_SOFT, 240), outline=rgba(EMERALD, 235), width=2)
        if p2 > 0.45:
            draw_text(draw, fonts, (cur_x + bw2 * 0.5, py0 + 53), "翔", size=21, fill=EMERALD_BRIGHT, bold=True, align_x="center", align_y="center")
        cur_x += bw2 + 6

    # Blinking cursor
    if int(tl * 2.5) % 2 == 0:
        draw.rectangle([cur_x + 2, py0 + 40, cur_x + 5, py0 + 66], fill=rgba(CYAN_BRIGHT, 230))

    # Probability bars section
    is_second_step = tl >= 3.8
    step_t = clamp01((tl - (3.8 if is_second_step else 1.5)) / 0.7)
    bar_e = ease_out_cubic(step_t)
    if not is_second_step:
        candidates = [("飞", 0.78, CYAN), ("盘", 0.12, TEXT_MUTED), ("落", 0.06, TEXT_MUTED), ("睡", 0.01, TEXT_DIM)]
        prob_label = "候选字概率分布（第 1 步）："
    else:
        candidates = [("翔", 0.86, EMERALD), ("过", 0.09, TEXT_MUTED), ("舞", 0.04, TEXT_MUTED), ("走", 0.01, TEXT_DIM)]
        prob_label = "候选字概率分布（第 2 步）："

    draw_text(draw, fonts, (lx0 + 24, ly0 + 168), prob_label, size=16, fill=TEXT_MUTED)
    for idx, (ch, prob, col) in enumerate(candidates):
        ry = ly0 + 202 + idx * 43
        is_top = idx == 0
        # Character pill
        safe_rounded_rect(
            draw,
            (lx0 + 24, ry, lx0 + 66, ry + 32),
            8,
            fill=rgba(lerp_color(CARD_BG_DARK, col, 0.25 if is_top else 0.08), 235),
            outline=rgba(col, 220 if is_top else 90),
            width=2 if is_top else 1,
        )
        draw_text(draw, fonts, (lx0 + 45, ry + 16), ch, size=19, fill=WHITE if is_top else TEXT_MUTED, bold=is_top, align_x="center", align_y="center")

        # Bar track
        bx0, bx1 = lx0 + 78, lx1 - 92
        safe_rounded_rect(draw, (bx0, ry + 5, bx1, ry + 27), 8, fill=(22, 31, 58, 220))
        fill_w = max(8.0, (bx1 - bx0) * prob * bar_e)
        safe_rounded_rect(draw, (bx0, ry + 5, bx0 + fill_w, ry + 27), 8, fill=rgba(col, 230 if is_top else 125))
        pct = int(round(prob * 100 * bar_e))
        draw_text(draw, fonts, (lx1 - 26, ry + 16), f"{pct}%", size=17, fill=col if is_top else TEXT_MUTED, bold=is_top, align_x="right", align_y="center")

    # Footer pill
    safe_rounded_rect(draw, (lx0 + 24, ly1 - 54, lx1 - 24, ly1 - 16), 10, fill=rgba(CYAN_SOFT, 190), outline=rgba(CYAN, 110), width=1)
    draw_text(draw, fonts, ((lx0 + lx1) * 0.5, ly1 - 35), "核心工作：根据前文，逐个猜下一个字", size=17, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")

    # --- RIGHT CARD: Live Procedural AI Video ---
    if right_enter > 0.01:
        rx_off = (1.0 - right_enter) * 55.0
        rx0, ry0, rx1, ry1 = 738 + rx_off, 124, 1228 + rx_off, 566
        draw_card(draw, (rx0, ry0, rx1, ry1), border=AMBER, border_alpha=int(170 * right_enter), top_accent=AMBER)

        draw_film_icon(draw, rx0 + 24, ry0 + 22, 28, rgba(AMBER_BRIGHT, 240))
        draw_text(draw, fonts, (rx0 + 64, ry0 + 32), "AI 直接生成的动态视频", size=23, fill=WHITE, bold=True, align_y="center")

        # Video viewport
        vx0, vy0, vw, vh = int(round(rx0 + 35)), int(round(ry0 + 70)), 420, 248
        safe_rounded_rect(draw, (vx0 - 4, vy0 - 4, vx0 + vw + 4, vy0 + vh + 4), 14, fill=(8, 12, 26, 255), outline=rgba(AMBER, 165), width=2)
        vid = sunset.render(300, 177, t * 1.15).resize((vw, vh), RESAMPLE_BILINEAR)
        img.paste(vid, (vx0, vy0))

        # Overlay subtle HUD inside video viewport
        safe_rounded_rect(draw, (vx0 + 12, vy0 + 12, vx0 + 114, vy0 + 38), 12, fill=(10, 14, 28, 185))
        pulse = 0.55 + 0.45 * math.sin(t * 5.0)
        draw.ellipse([vx0 + 22, vy0 + 20, vx0 + 32, vy0 + 30], fill=rgba(CORAL, int(180 + 75 * pulse)))
        draw_text(draw, fonts, (vx0 + 40, vy0 + 25), "AI VIDEO", size=14, fill=WHITE, bold=True, align_y="center")

        tc_sec = (t % 6.0)
        safe_rounded_rect(draw, (vx0 + vw - 78, vy0 + 12, vx0 + vw - 12, vy0 + 38), 10, fill=(10, 14, 28, 185))
        draw_text(draw, fonts, (vx0 + vw - 45, vy0 + 25), f"00:0{tc_sec:.1f}", size=13, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")

        # Mini scrub bar at bottom of video
        bar_y = vy0 + vh - 12
        draw.rectangle([vx0 + 14, bar_y, vx0 + vw - 14, bar_y + 4], fill=(255, 255, 255, 80))
        fill_px = int((vw - 28) * ((t * 0.16) % 1.0))
        draw.rectangle([vx0 + 14, bar_y, vx0 + 14 + fill_px, bar_y + 4], fill=rgba(AMBER_BRIGHT, 240))

        # Prompt caption box underneath
        safe_rounded_rect(draw, (rx0 + 35, ry0 + 338, rx1 - 35, ry1 - 18), 12, fill=rgba(AMBER_SOFT, 165), outline=rgba(AMBER, 130), width=1)
        draw_text(draw, fonts, (rx0 + 52, ry0 + 352), "提示词：“夕阳下的海浪与飞鸟”", size=18, fill=WHITE, bold=True)
        draw_text(draw, fonts, (rx0 + 52, ry0 + 384), "输出：连贯波浪 + 自然光影 + 飞鸟动作", size=16, fill=AMBER_BRIGHT)

    # --- CENTER PARADOX BRIDGE ---
    if mid_enter > 0.01:
        cx, cy = 640.0, 344.0
        # Animated dashed energy line
        for k in range(10):
            u = ((k / 10.0) + tl * 0.35) % 1.0
            sx = lerp(548, 732, u)
            dot_col = lerp_color(CYAN, AMBER, u)
            draw.ellipse([sx - 3, cy - 3, sx + 3, cy + 3], fill=rgba(dot_col, int(210 * clamp01(mid_enter))))

        paste_glow(img, assets.glows["coral"], cx, cy)
        rad = 52.0 * clamp01(mid_enter)
        # Pulsing outer halo ring
        ring_p = (tl * 0.7) % 1.0
        ring_r = rad + ring_p * 28.0
        ring_a = int((1.0 - ring_p) * 145 * clamp01(mid_enter))
        draw.ellipse([cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r], outline=rgba(CORAL, ring_a), width=2)

        draw.ellipse(
            [cx - rad, cy - rad, cx + rad, cy + rad],
            fill=rgba(CORAL_SOFT, 245),
            outline=rgba(CORAL_BRIGHT, 245),
            width=3,
        )
        if mid_enter > 0.35:
            draw_text(draw, fonts, (cx, cy - 2), "?", size=56, fill=WHITE, bold=True, align_x="center", align_y="center")
            draw_text(draw, fonts, (cx, cy + 78), "文字怎么变视频？", size=18, fill=CORAL_BRIGHT, bold=True, align_x="center", align_y="center")


def render_scene_2(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 2 (10.5 - 23.0s): Secret #1 — Patchifying video frames into visual tokens."""
    # Upper row panels
    # 1) Left Panel: 3D Video Frame Stack + 4x3 Laser Grid Slicing
    lx0, ly0, lx1, ly1 = 52, 118, 412, 368
    draw_card(draw, (lx0, ly0, lx1, ly1), border=AMBER, border_alpha=150, top_accent=AMBER)
    draw_text(draw, fonts, (lx0 + 20, ly0 + 16), "1. 视频按帧切分成小方块", size=18, fill=WHITE, bold=True)

    # Stacked temporal frames (t-2, t-1, t)
    fw, fh = 264, 156
    fx, fy = lx0 + 58, ly0 + 62
    for depth in (2, 1):
        ox, oy = fx - depth * 14, fy - depth * 8
        safe_rounded_rect(draw, (ox - 2, oy - 2, ox + fw + 2, oy + fh + 2), 8, fill=(14, 22, 44, 230), outline=rgba(AMBER, 80), width=1)
        back_im = sunset.render(160, 95, t * 0.9 - depth * 0.55).resize((fw, fh), RESAMPLE_BILINEAR)
        # Darken rear frames slightly for depth perception
        dark_overlay = Image.new("RGB", (fw, fh), (10, 16, 36))
        back_im = Image.blend(back_im, dark_overlay, 0.35 + depth * 0.15)
        img.paste(back_im, (int(ox), int(oy)))

    front_im = sunset.render(264, 156, t * 0.9)
    safe_rounded_rect(draw, (fx - 3, fy - 3, fx + fw + 3, fy + fh + 3), 8, fill=(8, 12, 24, 255), outline=rgba(AMBER_BRIGHT, 210), width=2)
    img.paste(front_im, (int(fx), int(fy)))

    # Laser grid slicing animation (tl: 2.2s -> 4.3s)
    slice_p = ease_in_out_cubic(clamp01((tl - 2.0) / 2.0))
    cols, rows = 4, 3
    pw, ph = fw / cols, fh / rows
    if slice_p > 0.01:
        for c in range(1, cols):
            gx = fx + c * pw
            gy_end = fy + fh * slice_p
            draw.line([(gx, fy), (gx, gy_end)], fill=rgba(AMBER_BRIGHT, 225), width=2)
        for r in range(1, rows):
            gy = fy + r * ph
            gx_end = fx + fw * slice_p
            draw.line([(fx, gy), (gx_end, gy)], fill=rgba(AMBER_BRIGHT, 225), width=2)

    draw_text(draw, fonts, ((lx0 + lx1) * 0.5, ly1 - 22), "每帧切成 4x3 时空方块 (Patches)", size=14, fill=AMBER_BRIGHT, align_x="center", align_y="center")

    # 2) Center Module: Visual Tokenizer / Dictionary
    ex0, ey0, ex1, ey1 = 456, 164, 636, 324
    enc_pulse = 0.5 + 0.5 * math.sin(tl * 4.2) if 4.0 <= tl <= 8.5 else 0.0
    if enc_pulse > 0.05:
        paste_glow(img, assets.glows["violet"], (ex0 + ex1) * 0.5, (ey0 + ey1) * 0.5)
    draw_card(
        draw,
        (ex0, ey0, ex1, ey1),
        border=lerp_color(VIOLET, AMBER_BRIGHT, enc_pulse * 0.5),
        border_alpha=215,
        fill=lerp_color(CARD_BG, VIOLET_SOFT, 0.35),
    )
    # Vector prism / encoder emblem
    ecx, ecy = (ex0 + ex1) * 0.5, ey0 + 48
    pts = [(ecx, ecy - 22), (ecx + 24, ecy), (ecx, ecy + 22), (ecx - 24, ecy)]
    draw.polygon(pts, fill=rgba(VIOLET_SOFT, 240), outline=rgba(VIOLET_BRIGHT, 240))
    draw.ellipse([ecx - 7, ecy - 7, ecx + 7, ecy + 7], fill=rgba(AMBER_BRIGHT, 240))
    draw_text(draw, fonts, (ecx, ey0 + 96), "视觉词典编码", size=20, fill=WHITE, bold=True, align_x="center", align_y="center")
    draw_text(draw, fonts, (ecx, ey0 + 126), "画面块 -> 数字编号", size=14, fill=VIOLET_BRIGHT, align_x="center", align_y="center")

    # Connector arrows Left -> Encoder -> Right
    draw_arrow_segment(draw, lx1 + 6, 244, ex0 - 6, 244, rgba(AMBER, 195), width=3)
    draw_arrow_segment(draw, ex1 + 6, 244, 676, 244, rgba(VIOLET_BRIGHT, 195), width=3)

    # 3) Right Panel: Visual Token Cards Tray
    rx0, ry0, rx1, ry1 = 682, 118, 1228, 368
    draw_card(draw, (rx0, ry0, rx1, ry1), border=VIOLET, border_alpha=150, top_accent=VIOLET)
    draw_text(draw, fonts, (rx0 + 20, ry0 + 16), "2. 翻译为“视觉积木” (Visual Tokens)", size=18, fill=WHITE, bold=True)

    # 4 representative patches cropped LIVE from front_im
    # (grid_col, grid_row, label, token_id, launch_time)
    patch_specs = [
        (1, 1, "夕阳", "#204", 4.1),
        (0, 0, "晚霞", "#107", 4.9),
        (2, 0, "海鸥", "#891", 5.7),
        (1, 2, "海浪", "#518", 6.5),
    ]
    cropped_thumbs: List[Image.Image] = []
    for col_i, row_i, _lbl, _tid, _st in patch_specs:
        box = (int(col_i * pw), int(row_i * ph), int((col_i + 1) * pw), int((row_i + 1) * ph))
        cropped_thumbs.append(front_im.crop(box))

    card_w = 116
    gap = 14
    start_tx = rx0 + 20
    for idx, (col_i, row_i, lbl, tid, st) in enumerate(patch_specs):
        tx0 = start_tx + idx * (card_w + gap)
        ty0, ty1 = ry0 + 54, ry1 - 20
        arrive_p = ease_out_back(clamp01((tl - (st + 0.85)) / 0.45))

        # Highlight source patch on the left video frame while flying
        if st <= tl <= st + 1.1:
            sx0 = fx + col_i * pw
            sy0 = fy + row_i * ph
            draw.rectangle([sx0, sy0, sx0 + pw, sy0 + ph], outline=rgba(CYAN_BRIGHT, 250), width=3)

        # Draw flying patch traveling from left video -> encoder -> right slot
        if st <= tl <= st + 0.95:
            fly_u = ease_in_out_cubic((tl - st) / 0.95)
            p_start = (fx + (col_i + 0.5) * pw, fy + (row_i + 0.5) * ph)
            p_mid1 = (490.0, 210.0 - idx * 12.0)
            p_mid2 = (605.0, 240.0 + idx * 8.0)
            p_end = (tx0 + card_w * 0.5, ty0 + 48.0)
            bx, by = cubic_bezier(p_start, p_mid1, p_mid2, p_end, fly_u)
            fly_w, fly_h = 56, 38
            paste_glow(img, assets.glows["small_amber"], bx, by)
            th_im = cropped_thumbs[idx].resize((fly_w, fly_h), RESAMPLE_BILINEAR)
            safe_rounded_rect(draw, (bx - fly_w / 2 - 2, by - fly_h / 2 - 2, bx + fly_w / 2 + 2, by + fly_h / 2 + 2), 6, fill=rgba(AMBER_BRIGHT, 240))
            img.paste(th_im, (int(round(bx - fly_w / 2)), int(round(by - fly_h / 2))))

        # Token slot background (dashed placeholder before arrival, glowing card after)
        if arrive_p < 0.05:
            safe_rounded_rect(draw, (tx0, ty0, tx0 + card_w, ty1), 12, fill=(14, 21, 42, 160), outline=(55, 72, 118, 120), width=1)
            draw_text(draw, fonts, (tx0 + card_w * 0.5, (ty0 + ty1) * 0.5), "...", size=20, fill=TEXT_DIM, align_x="center", align_y="center")
        else:
            sc_y = (1.0 - clamp01(arrive_p)) * 18.0
            safe_rounded_rect(
                draw,
                (tx0, ty0 + sc_y, tx0 + card_w, ty1 + sc_y),
                12,
                fill=rgba(CARD_BG_DARK, 245),
                outline=rgba(AMBER, int(215 * clamp01(arrive_p))),
                width=2,
            )
            thumb = cropped_thumbs[idx].resize((88, 58), RESAMPLE_BILINEAR)
            img.paste(thumb, (int(tx0 + 14), int(ty0 + 14 + sc_y)))
            draw.rectangle([tx0 + 14, ty0 + 14 + sc_y, tx0 + 102, ty0 + 72 + sc_y], outline=rgba(AMBER_BRIGHT, 175), width=1)
            draw_text(draw, fonts, (tx0 + card_w * 0.5, ty0 + 92 + sc_y), lbl, size=18, fill=WHITE, bold=True, align_x="center", align_y="center")
            safe_rounded_rect(draw, (tx0 + 16, ty0 + 114 + sc_y, tx0 + card_w - 16, ty0 + 148 + sc_y), 8, fill=rgba(AMBER_SOFT, 235), outline=rgba(AMBER, 200), width=1)
            draw_text(draw, fonts, (tx0 + card_w * 0.5, ty0 + 131 + sc_y), tid, size=16, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")

    # --- LOWER SECTION: Unified "Aha!" Comparison Card (enters at tl = 7.6s) ---
    low_p = ease_out_cubic(clamp01((tl - 7.5) / 0.8))
    if low_p > 0.01:
        dy = (1.0 - low_p) * 32.0
        ux0, uy0, ux1, uy1 = 52, 386 + dy, 1228, 572 + dy
        draw_card(draw, (ux0, uy0, ux1, uy1), border=EMERALD, border_alpha=int(180 * low_p), top_accent=EMERALD)

        draw_text(
            draw,
            fonts,
            (ux0 + 24, uy0 + 22),
            "大一统秘密：文字和视频都变成了同一套“数字积木”",
            size=20,
            fill=EMERALD_BRIGHT,
            bold=True,
            align_y="center",
        )

        # Row 1: Text tokens
        r1y = uy0 + 48
        safe_rounded_rect(draw, (ux0 + 24, r1y, ux0 + 142, r1y + 46), 10, fill=rgba(CYAN_SOFT, 230), outline=rgba(CYAN, 200), width=1)
        draw_text(draw, fonts, (ux0 + 83, r1y + 23), "文字句子", size=17, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")
        text_toks = [("夕阳", "#042"), ("海浪", "#319"), ("海鸥", "#605"), ("飞翔", "#771")]
        for i, (wtxt, wid) in enumerate(text_toks):
            bx = ux0 + 162 + i * 190
            safe_rounded_rect(draw, (bx, r1y, bx + 172, r1y + 46), 10, fill=rgba(CARD_BG_DARK, 235), outline=rgba(CYAN, 145), width=1)
            draw_text(draw, fonts, (bx + 44, r1y + 23), wtxt, size=18, fill=WHITE, bold=True, align_x="center", align_y="center")
            draw_text(draw, fonts, (bx + 124, r1y + 23), wid, size=16, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")

        # Row 2: Visual tokens
        r2y = uy0 + 110
        safe_rounded_rect(draw, (ux0 + 24, r2y, ux0 + 142, r2y + 46), 10, fill=rgba(AMBER_SOFT, 230), outline=rgba(AMBER, 200), width=1)
        draw_text(draw, fonts, (ux0 + 83, r2y + 23), "视频画面", size=17, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")
        for i, (_c, _r, _l, tid, _st) in enumerate(patch_specs):
            bx = ux0 + 162 + i * 190
            safe_rounded_rect(draw, (bx, r2y, bx + 172, r2y + 46), 10, fill=rgba(CARD_BG_DARK, 235), outline=rgba(AMBER, 155), width=1)
            mini = cropped_thumbs[i].resize((46, 30), RESAMPLE_BILINEAR)
            img.paste(mini, (int(bx + 14), int(r2y + 8)))
            draw.rectangle([bx + 14, r2y + 8, bx + 60, r2y + 38], outline=rgba(AMBER_BRIGHT, 160), width=1)
            draw_text(draw, fonts, (bx + 118, r2y + 23), tid, size=17, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")

        # Right callout box
        cx0, cy0, cx1, cy1 = ux0 + 936, r1y, ux1 - 24, r2y + 46
        glow_pulse = 0.5 + 0.5 * math.sin(tl * 4.0)
        safe_rounded_rect(
            draw,
            (cx0, cy0, cx1, cy1),
            14,
            fill=rgba(EMERALD_SOFT, 225),
            outline=rgba(EMERALD_BRIGHT, int(175 + 75 * glow_pulse)),
            width=2,
        )
        draw_text(draw, fonts, ((cx0 + cx1) * 0.5, cy0 + 36), "同一套数字语言！", size=20, fill=WHITE, bold=True, align_x="center", align_y="center")
        draw_text(draw, fonts, ((cx0 + cx1) * 0.5, cy0 + 74), "大模型不用换大脑", size=16, fill=EMERALD_BRIGHT, align_x="center", align_y="center")


def render_scene_3(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 3 (23.0 - 36.5s): Secret #2 — Spatiotemporal Next-Token Prediction & Attention."""
    # --- TOP UNIFIED SEQUENCE BAR ---
    tx0, ty0, tx1, ty1 = 52, 114, 1228, 194
    draw_card(draw, (tx0, ty0, tx1, ty1), radius=14, border=VIOLET, border_alpha=155)
    draw_text(draw, fonts, (tx0 + 22, ty0 + 40), "统一序列", size=17, fill=TEXT_MUTED, bold=True, align_y="center")

    prompt_words = ["夕阳", "海面", "海浪", "海鸥"]
    word_anchors: List[Tuple[float, float]] = []
    for i, w in enumerate(prompt_words):
        bx = tx0 + 114 + i * 94
        safe_rounded_rect(draw, (bx, ty0 + 16, bx + 82, ty0 + 64), 10, fill=rgba(CYAN_SOFT, 235), outline=rgba(CYAN, 220), width=2)
        draw_text(draw, fonts, (bx + 41, ty0 + 40), w, size=19, fill=WHITE, bold=True, align_x="center", align_y="center")
        word_anchors.append((bx + 41, ty0 + 68))

    # Divider badge
    div_x0, div_x1 = tx0 + 498, tx0 + 610
    safe_rounded_rect(draw, (div_x0, ty0 + 18, div_x1, ty0 + 62), 20, fill=rgba(VIOLET_SOFT, 240), outline=rgba(VIOLET_BRIGHT, 220), width=2)
    draw_text(draw, fonts, ((div_x0 + div_x1) * 0.5 - 6, ty0 + 40), "生成视频", size=15, fill=WHITE, bold=True, align_x="center", align_y="center")
    draw_play_triangle(draw, div_x1 - 16, ty0 + 40, 10, rgba(AMBER_BRIGHT, 240))

    # Generation progress: Frame 1 (12 patches, tl 1.8->7.2), Frame 2 (12 patches, tl 7.8->12.6)
    f1_count = int(clamp01((tl - 1.8) / 5.4) * 12.99)
    f1_count = min(12, max(0, f1_count))
    f2_count = int(clamp01((tl - 7.8) / 4.8) * 12.99)
    f2_count = min(12, max(0, f2_count))

    # Output visual tokens on top bar
    out_labels = ["F1·1", "F1·2", "F1·5", "F1·9", "F2·1", "F2·6"]
    out_thresholds = [1, 2, 5, 9, 13, 18]
    total_gen = f1_count + f2_count
    for i, (olbl, thr) in enumerate(zip(out_labels, out_thresholds)):
        bx = tx0 + 626 + i * 88
        active = total_gen >= thr
        is_latest = active and (i == len(out_thresholds) - 1 or total_gen < out_thresholds[i + 1])
        col = EMERALD if olbl.startswith("F2") else AMBER
        if active:
            safe_rounded_rect(
                draw,
                (bx, ty0 + 16, bx + 80, ty0 + 64),
                10,
                fill=rgba(lerp_color(CARD_BG_DARK, col, 0.30), 240),
                outline=rgba(col, 250 if is_latest else 175),
                width=3 if is_latest else 1,
            )
            draw_text(draw, fonts, (bx + 40, ty0 + 40), olbl, size=16, fill=WHITE, bold=True, align_x="center", align_y="center")
        else:
            safe_rounded_rect(draw, (bx, ty0 + 16, bx + 80, ty0 + 64), 10, fill=(14, 20, 40, 150), outline=(55, 70, 112, 100), width=1)
            draw_text(draw, fonts, (bx + 40, ty0 + 40), "?", size=18, fill=TEXT_DIM, align_x="center", align_y="center")

    # --- BOTTOM LEFT: Transformer Brain + Next-Patch Probability ---
    # Top sub-card: Neural Transformer graph
    nx0, ny0, nx1, ny1 = 52, 214, 466, 382
    draw_card(draw, (nx0, ny0, nx1, ny1), border=VIOLET, border_alpha=170, top_accent=VIOLET)
    draw_text(draw, fonts, (nx0 + 20, ny0 + 22), "大模型大脑 (Transformer)", size=19, fill=WHITE, bold=True, align_y="center")

    layers_x = [nx0 + 68, nx0 + 162, nx0 + 256, nx0 + 350]
    layers_y = [ny0 + 62, ny0 + 96, ny0 + 130]
    # Connections
    for li in range(len(layers_x) - 1):
        for r1, y1_n in enumerate(layers_y):
            for r2, y2_n in enumerate(layers_y):
                pulse = 0.5 + 0.5 * math.sin(tl * 5.0 - li * 1.1 + r1 * 0.7 + r2 * 0.9)
                draw.line([(layers_x[li], y1_n), (layers_x[li + 1], y2_n)], fill=rgba(VIOLET, int(35 + 95 * pulse)), width=1)
    # Nodes
    for li, lx_n in enumerate(layers_x):
        col = [CYAN, VIOLET, VIOLET_BRIGHT, AMBER][li]
        for r1, y1_n in enumerate(layers_y):
            p = 0.5 + 0.5 * math.sin(tl * 4.5 - li * 0.9 + r1 * 1.2)
            rad = 8.0 + 2.5 * p
            draw.ellipse([lx_n - rad, y1_n - rad, lx_n + rad, y1_n + rad], fill=rgba(col, 230), outline=rgba(WHITE, 200), width=1)

    draw_text(draw, fonts, ((nx0 + nx1) * 0.5, ny1 - 16), "同一套网络，既懂语义也懂空间与时间", size=14, fill=VIOLET_BRIGHT, align_x="center", align_y="center")

    # Bottom sub-card: Next-Patch Probability (mirrors Scene 1!)
    px0, py0, px1, py1 = 52, 398, 466, 572
    draw_card(draw, (px0, py0, px1, py1), border=AMBER, border_alpha=155, top_accent=AMBER)
    is_f2_stage = tl >= 7.8
    draw_text(
        draw,
        fonts,
        (px0 + 20, py0 + 22),
        "猜下一帧方块概率：" if is_f2_stage else "猜下一块画面概率：",
        size=18,
        fill=WHITE,
        bold=True,
        align_y="center",
    )

    if not is_f2_stage:
        patch_cands = [
            ("金色波浪延续", 0.84, EMERALD, (220, 145, 72)),
            ("突然变成森林", 0.02, TEXT_MUTED, (44, 115, 68)),
            ("纯黑噪点块", 0.01, TEXT_DIM, (28, 34, 48)),
        ]
    else:
        patch_cands = [
            ("海鸥向右飞移", 0.89, EMERALD, (165, 92, 115)),
            ("海鸥原地消失", 0.03, TEXT_MUTED, (92, 58, 98)),
            ("天空变白雪", 0.01, TEXT_DIM, (195, 208, 224)),
        ]

    for idx, (clbl, prob, col, sw_rgb) in enumerate(patch_cands):
        ry = py0 + 48 + idx * 40
        is_top = idx == 0
        # Tiny color swatch representing candidate visual patch
        safe_rounded_rect(draw, (px0 + 20, ry + 3, px0 + 50, ry + 27), 5, fill=rgba(sw_rgb, 245), outline=rgba(col, 220), width=2 if is_top else 1)
        draw_text(draw, fonts, (px0 + 60, ry + 15), clbl, size=15, fill=WHITE if is_top else TEXT_MUTED, bold=is_top, align_y="center")
        bx0, bx1 = px0 + 186, px1 - 66
        safe_rounded_rect(draw, (bx0, ry + 6, bx1, ry + 24), 7, fill=(22, 31, 56, 220))
        bw = max(6.0, (bx1 - bx0) * prob)
        safe_rounded_rect(draw, (bx0, ry + 6, bx0 + bw, ry + 24), 7, fill=rgba(col, 235 if is_top else 120))
        draw_text(draw, fonts, (px1 - 18, ry + 15), f"{int(prob * 100)}%", size=15, fill=col if is_top else TEXT_MUTED, bold=is_top, align_x="right", align_y="center")

    # --- BOTTOM RIGHT: Live Patch-by-Patch Assembly of Frame 1 & Frame 2 ---
    rx0, ry0, rx1, ry1 = 492, 214, 1228, 572
    draw_card(draw, (rx0, ry0, rx1, ry1), border=AMBER, border_alpha=155, top_accent=AMBER)
    draw_text(draw, fonts, (rx0 + 24, ry0 + 22), "按空间与时间顺序，逐块“接龙”拼出视频", size=20, fill=WHITE, bold=True, align_y="center")

    # Render two distinct sequential frames so motion between Frame 1 and Frame 2 is obvious!
    fw, fh = 296, 186
    cols, rows = 4, 3
    pw, ph = fw // cols, fh // rows
    frame1_im = sunset.render(fw, fh, 1.2)
    frame2_im = sunset.render(fw, fh, 2.55)  # Visibly moved seagulls & waves

    f1x, f1y = rx0 + 26, ry0 + 76
    f2x, f2y = rx0 + 412, ry0 + 76

    draw_text(draw, fonts, (f1x + fw * 0.5, f1y - 18), "第 1 帧 (t = 0.0s)", size=16, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")
    draw_text(draw, fonts, (f2x + fw * 0.5, f2y - 18), "第 2 帧 (t = 0.1s，海浪与飞鸟前移)", size=16, fill=EMERALD_BRIGHT, bold=True, align_x="center", align_y="center")

    def draw_patch_canvas(ox: int, oy: int, src_im: Image.Image, count: int, border_col: Tuple[int, int, int]) -> None:
        safe_rounded_rect(draw, (ox - 3, oy - 3, ox + fw + 3, oy + fh + 3), 10, fill=(10, 16, 34, 240), outline=rgba(border_col, 160), width=2)
        for idx in range(cols * rows):
            r = idx // cols
            c = idx % cols
            cx0, cy0 = ox + c * pw, oy + r * ph
            if idx < count:
                patch = src_im.crop((c * pw, r * ph, (c + 1) * pw, (r + 1) * ph))
                img.paste(patch, (cx0, cy0))
                is_cur = idx == count - 1
                draw.rectangle(
                    [cx0, cy0, cx0 + pw - 1, cy0 + ph - 1],
                    outline=rgba(WHITE if is_cur else border_col, 245 if is_cur else 65),
                    width=3 if is_cur else 1,
                )
            else:
                draw.rectangle([cx0 + 2, cy0 + 2, cx0 + pw - 3, cy0 + ph - 3], fill=(16, 24, 48, 220), outline=(48, 64, 106, 95), width=1)
                draw_text(draw, fonts, (cx0 + pw * 0.5, cy0 + ph * 0.5), f"#{idx + 1}", size=13, fill=TEXT_DIM, align_x="center", align_y="center")

    draw_patch_canvas(f1x, f1y, frame1_im, f1_count, AMBER)
    draw_patch_canvas(f2x, f2y, frame2_im, f2_count, EMERALD)

    # Time arrow between Frame 1 and Frame 2
    arr_alpha = int(235 * smoothstep(6.8, 7.8, tl))
    if arr_alpha > 10:
        draw_arrow_segment(draw, f1x + fw + 14, f1y + fh * 0.5, f2x - 14, f2y + fh * 0.5, rgba(EMERALD_BRIGHT, arr_alpha), width=4, head_len=14, head_half_w=8)
        draw_text(draw, fonts, ((f1x + fw + f2x) * 0.5, f1y + fh * 0.5 - 22), "时间推移", size=14, fill=rgba(EMERALD_BRIGHT, arr_alpha), bold=True, align_x="center", align_y="center")
        draw_text(draw, fonts, ((f1x + fw + f2x) * 0.5, f1y + fh * 0.5 + 22), "+0.1s", size=14, fill=rgba(WHITE, arr_alpha), bold=True, align_x="center", align_y="center")

    # Bottom explanation pill inside right card
    safe_rounded_rect(draw, (rx0 + 26, ry1 - 66, rx1 - 26, ry1 - 18), 10, fill=rgba(VIOLET_SOFT, 185), outline=rgba(VIOLET, 130), width=1)
    draw_text(
        draw,
        fonts,
        ((rx0 + rx1) * 0.5, ry1 - 42),
        "注意力连线：把“夕阳”“海浪”“海鸥”精准对应到每个时空方块",
        size=16,
        fill=VIOLET_BRIGHT,
        bold=True,
        align_x="center",
        align_y="center",
    )

    # --- GLOWING ATTENTION ARCS (word tokens -> generated patches) ---
    arc_specs = [
        # (word_index, target_xy, color, show_after_tl)
        (0, (f1x + 1.5 * pw, f1y + 1.2 * ph), AMBER_BRIGHT, 3.4),  # 夕阳 -> Sun
        (2, (f1x + 1.5 * pw, f1y + 2.5 * ph), CYAN_BRIGHT, 5.2),   # 海浪 -> Waves
        (3, (f1x + 2.6 * pw, f1y + 0.7 * ph), CORAL_BRIGHT, 4.0),  # 海鸥 -> Gull F1
        (3, (f2x + 2.9 * pw, f2y + 0.7 * ph), EMERALD_BRIGHT, 9.2),  # 海鸥 -> Gull F2
    ]
    for w_idx, tgt, acol, show_t in arc_specs:
        ap = smoothstep(show_t, show_t + 0.75, tl)
        if ap <= 0.01:
            continue
        p0 = word_anchors[w_idx]
        ctrl = ((p0[0] + tgt[0]) * 0.5, min(p0[1], tgt[1]) + 28.0)
        steps = 26
        pts = [quad_bezier(p0, ctrl, tgt, (k / steps) * ap) for k in range(steps + 1)]
        draw.line(pts, fill=rgba(acol, int(150 * ap)), width=2)
        # Animated light bead traveling along the attention arc
        bead_u = ((tl * 0.65 + w_idx * 0.27) % 1.0) * ap
        bx, by = quad_bezier(p0, ctrl, tgt, bead_u)
        draw.ellipse([bx - 5, by - 5, bx + 5, by + 5], fill=rgba(WHITE, int(235 * ap)))
        draw.ellipse([bx - 8, by - 8, bx + 8, by + 8], outline=rgba(acol, int(210 * ap)), width=2)


def render_scene_4(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 4 (36.5 - 50.0s): Secret #3 — Emergent Physics & Diffusion Denoising."""
    # --- LEFT CARD: Learned Physics & Continuity ---
    lx0, ly0, lx1, ly1 = 52, 120, 622, 572
    draw_card(draw, (lx0, ly0, lx1, ly1), border=EMERALD, border_alpha=165, top_accent=EMERALD)
    draw_text(draw, fonts, (lx0 + 24, ly0 + 28), "1. 海量视频练出“物理与因果直觉”", size=21, fill=WHITE, bold=True, align_y="center")

    # Physics stage viewport
    px0, py0, px1, py1 = lx0 + 24, ly0 + 62, lx1 - 24, ly0 + 324
    safe_rounded_rect(draw, (px0, py0, px1, py1), 14, fill=(10, 16, 34, 245), outline=rgba(CARD_BORDER, 180), width=2)

    # Subtle grid inside physics stage
    for gx in range(int(px0 + 30), int(px1), 36):
        draw.line([(gx, py0 + 10), (gx, py1 - 10)], fill=(36, 48, 82, 70), width=1)
    for gy in range(int(py0 + 30), int(py1), 36):
        draw.line([(px0 + 10, gy), (px1 - 10, gy)], fill=(36, 48, 82, 70), width=1)

    # Top legend pills inside physics box (safely above ball motion)
    safe_rounded_rect(draw, (px0 + 14, py0 + 12, px0 + 248, py0 + 42), 10, fill=rgba(EMERALD_SOFT, 230), outline=rgba(EMERALD, 190), width=1)
    draw_checkmark(draw, px0 + 30, py0 + 27, 10, rgba(EMERALD_BRIGHT, 245), width=2)
    draw_text(draw, fonts, (px0 + 46, py0 + 27), "符合重力规律：96%", size=15, fill=EMERALD_BRIGHT, bold=True, align_y="center")

    safe_rounded_rect(draw, (px1 - 246, py0 + 12, px1 - 14, py0 + 42), 10, fill=rgba(CORAL_SOFT, 230), outline=rgba(CORAL, 190), width=1)
    draw_cross(draw, px1 - 230, py0 + 27, 10, rgba(CORAL_BRIGHT, 245), width=2)
    draw_text(draw, fonts, (px1 - 214, py0 + 27), "凭空飘浮：0.1%", size=15, fill=CORAL_BRIGHT, bold=True, align_y="center")

    # Table ledge and floor
    floor_y = py1 - 26
    ledge_y = py0 + 114
    ledge_x1 = px0 + 132
    safe_rounded_rect(draw, (px0 + 10, ledge_y, ledge_x1, floor_y), 6, fill=rgba(CYAN_SOFT, 235), outline=rgba(CYAN, 185), width=2)
    draw.line([(px0 + 10, floor_y), (px1 - 10, floor_y)], fill=rgba(TEXT_MUTED, 190), width=3)

    # Compute realistic rolling -> parabolic fall -> bounce physics trajectory
    ball_r = 14.0
    start_x = px0 + 38.0
    roll_end_x = ledge_x1 + 4.0
    ball_ledge_y = ledge_y - ball_r
    ball_floor_y = floor_y - ball_r

    def ball_pos(u: float) -> Tuple[float, float]:
        # u in [0, 1] over one 3.4s cycle
        if u < 0.28:
            p = u / 0.28
            return (lerp(start_x, roll_end_x, p), ball_ledge_y)
        if u < 0.62:
            p = (u - 0.28) / 0.34
            bx = lerp(roll_end_x, roll_end_x + 150.0, p)
            by = ball_ledge_y + (ball_floor_y - ball_ledge_y) * (p * p)
            return (bx, by)
        if u < 0.86:
            p = (u - 0.62) / 0.24
            bx = lerp(roll_end_x + 150.0, roll_end_x + 258.0, p)
            bounce_h = (ball_floor_y - ball_ledge_y) * 0.48
            by = ball_floor_y - bounce_h * (4.0 * p * (1.0 - p))
            return (bx, by)
        p = (u - 0.86) / 0.14
        bx = lerp(roll_end_x + 258.0, roll_end_x + 322.0, p)
        bounce_h2 = (ball_floor_y - ball_ledge_y) * 0.18
        by = ball_floor_y - bounce_h2 * (4.0 * p * (1.0 - p))
        return (bx, by)

    # Draw impossible straight/upward red dashed path
    for k in range(14):
        sx = roll_end_x + 12 + k * 21
        sy = ball_ledge_y - k * 2.2
        if sx < px1 - 36:
            draw.line([(sx, sy), (sx + 10, sy - 1.0)], fill=rgba(CORAL, 165), width=2)
    # Ghost ball + cross on impossible path
    gx_bad, gy_bad = roll_end_x + 250, ball_ledge_y - 26
    draw.ellipse([gx_bad - ball_r, gy_bad - ball_r, gx_bad + ball_r, gy_bad + ball_r], outline=rgba(CORAL, 165), width=2)
    draw_cross(draw, gx_bad, gy_bad, 11, rgba(CORAL_BRIGHT, 225), width=3)

    # Draw dotted true physical path
    for k in range(34):
        uu = k / 33.0
        tx, ty = ball_pos(uu)
        draw.ellipse([tx - 2.5, ty - 2.5, tx + 2.5, ty + 2.5], fill=rgba(EMERALD, 155))

    # Draw animated ball with glowing motion trail
    cycle_u = (tl / 3.4) % 1.0
    for tr in range(5, 0, -1):
        tu = max(0.0, cycle_u - tr * 0.022)
        tx, ty = ball_pos(tu)
        tr_r = ball_r * (1.0 - tr * 0.11)
        draw.ellipse([tx - tr_r, ty - tr_r, tx + tr_r, ty + tr_r], fill=rgba(AMBER, int(110 - tr * 18)))

    bx, by = ball_pos(cycle_u)
    paste_glow(img, assets.glows["small_amber"], bx, by)
    draw.ellipse([bx - ball_r, by - ball_r, bx + ball_r, by + ball_r], fill=rgba(AMBER, 255), outline=rgba(WHITE, 235), width=2)
    draw.ellipse([bx - 6, by - 7, bx - 1, by - 2], fill=rgba(WHITE, 210))

    # Bottom explanation inside Left Card
    safe_rounded_rect(draw, (lx0 + 24, ly0 + 340, lx1 - 24, ly1 - 18), 12, fill=rgba(EMERALD_SOFT, 160), outline=rgba(EMERALD, 125), width=1)
    draw_text(draw, fonts, (lx0 + 42, ly0 + 356), "海量视频训练 -> 记住“因果与连续性”", size=18, fill=WHITE, bold=True)
    draw_text(draw, fonts, (lx0 + 42, ly0 + 388), "没背过物理公式，也能高概率猜出合理运动", size=16, fill=EMERALD_BRIGHT)

    # --- RIGHT CARD: Diffusion Denoising ---
    rx0, ry0, rx1, ry1 = 658, 120, 1228, 572
    draw_card(draw, (rx0, ry0, rx1, ry1), border=VIOLET, border_alpha=175, top_accent=VIOLET)
    draw_text(draw, fonts, (rx0 + 24, ry0 + 28), "2. 扩散去噪：从噪点打磨成高清", size=21, fill=WHITE, bold=True, align_y="center")

    # Denoising progress ramps cleanly across Scene 4 (tl: 3.5s -> 11.2s, holds crisp at end!)
    denoise_p = ease_in_out_cubic(clamp01((tl - 3.2) / 8.0))
    vx0, vy0, vw, vh = rx0 + 78, ry0 + 62, 414, 242
    safe_rounded_rect(draw, (vx0 - 4, vy0 - 4, vx0 + vw + 4, vy0 + vh + 4), 14, fill=(8, 12, 26, 255), outline=rgba(lerp_color(VIOLET, AMBER_BRIGHT, denoise_p), 215), width=2)

    den_im = sunset.render_denoising(410, 238, t * 0.95, denoise_p).resize((vw, vh), RESAMPLE_BILINEAR)
    img.paste(den_im, (int(vx0), int(vy0)))

    # Stage badge overlay inside denoising viewport
    if denoise_p < 0.25:
        st_idx, st_txt = 0, "阶段 1/4：随机雪花噪点"
    elif denoise_p < 0.55:
        st_idx, st_txt = 1, "阶段 2/4：色彩轮廓浮现"
    elif denoise_p < 0.86:
        st_idx, st_txt = 2, "阶段 3/4：补全海浪与光影"
    else:
        st_idx, st_txt = 3, "阶段 4/4：高清成片输出！"

    safe_rounded_rect(draw, (vx0 + 12, vy0 + 12, vx0 + 258, vy0 + 42), 10, fill=(10, 14, 28, 200), outline=rgba(VIOLET_BRIGHT, 160), width=1)
    draw_text(draw, fonts, (vx0 + 24, vy0 + 27), st_txt, size=15, fill=WHITE, bold=True, align_y="center")

    safe_rounded_rect(draw, (vx0 + vw - 74, vy0 + 12, vx0 + vw - 12, vy0 + 42), 10, fill=(10, 14, 28, 200))
    draw_text(draw, fonts, (vx0 + vw - 43, vy0 + 27), f"{int(round(denoise_p * 100))}%", size=15, fill=AMBER_BRIGHT, bold=True, align_x="center", align_y="center")

    # Bottom 4-Stage Stepper & Progress Bar
    sy_box = (rx0 + 24, ry0 + 324, rx1 - 24, ry1 - 18)
    safe_rounded_rect(draw, sy_box, 12, fill=rgba(CARD_BG_DARK, 225), outline=rgba(VIOLET, 120), width=1)

    bar_x0, bar_x1, bar_y = rx0 + 48, rx1 - 48, ry0 + 350
    safe_rounded_rect(draw, (bar_x0, bar_y, bar_x1, bar_y + 10), 5, fill=(26, 36, 68, 230))
    fw_bar = max(10.0, (bar_x1 - bar_x0) * denoise_p)
    safe_rounded_rect(draw, (bar_x0, bar_y, bar_x0 + fw_bar, bar_y + 10), 5, fill=rgba(lerp_color(VIOLET, EMERALD_BRIGHT, denoise_p), 240))

    step_names = ["随机噪点", "模糊轮廓", "细节浮现", "高清成片"]
    for i, sname in enumerate(step_names):
        sx = lerp(bar_x0 + 24, bar_x1 - 24, i / 3.0)
        is_active = i <= st_idx
        col = EMERALD_BRIGHT if (i == 3 and denoise_p > 0.88) else (VIOLET_BRIGHT if is_active else TEXT_DIM)
        draw.ellipse([sx - 6, bar_y - 1, sx + 6, bar_y + 11], fill=rgba(col, 245))
        draw_text(draw, fonts, (sx, bar_y + 30), sname, size=15, fill=WHITE if i == st_idx else col, bold=(i == st_idx), align_x="center", align_y="center")

    draw_text(
        draw,
        fonts,
        ((rx0 + rx1) * 0.5, ry1 - 36),
        "先由大模型规划时空结构，再逐步去除噪点精修画质",
        size=15,
        fill=TEXT_MUTED,
        align_x="center",
        align_y="center",
    )


def render_scene_5(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 5 (50.0 - 60.0s): End-to-End Pipeline + Live Cinema Playback."""
    # --- TOP 4-STEP ANIMATED PIPELINE ---
    stages = [
        ("STEP 1", "文字输入", "读懂提示词含义", CYAN, 0.3),
        ("STEP 2", "统一积木", "画面切块编码为Token", AMBER, 1.5),
        ("STEP 3", "时空接龙", "大模型预测每一帧", VIOLET, 2.7),
        ("STEP 4", "去噪解码", "还原流畅高清画面", EMERALD, 3.9),
    ]
    card_w, card_h = 250, 174
    gap = 58
    start_x = 52
    top_y = 120

    # Active packet pulse traveling across pipeline
    packet_u = (tl / 5.2) % 1.0

    for i, (tag, title, sub, col, act_t) in enumerate(stages):
        cx0 = start_x + i * (card_w + gap)
        cy0 = top_y
        cx1, cy1 = cx0 + card_w, cy0 + card_h
        lit = smoothstep(act_t, act_t + 0.65, tl)
        pulse = 0.5 + 0.5 * math.sin(tl * 3.8 - i * 1.1) if tl > 5.0 else lit

        draw_card(
            draw,
            (cx0, cy0, cx1, cy1),
            radius=15,
            border=lerp_color(CARD_BORDER, col, 0.35 + 0.65 * lit),
            border_alpha=int(150 + 95 * lit),
            border_width=2 if lit > 0.5 else 1,
            top_accent=col if lit > 0.25 else None,
        )

        # Step badge pill
        safe_rounded_rect(draw, (cx0 + 16, cy0 + 14, cx0 + 92, cy0 + 38), 10, fill=rgba(lerp_color(CARD_BG_DARK, col, 0.3), 235), outline=rgba(col, 190), width=1)
        draw_text(draw, fonts, (cx0 + 54, cy0 + 26), tag, size=13, fill=WHITE, bold=True, align_x="center", align_y="center")

        # Procedural micro-illustration for each stage (y = cy0+46 .. cy0+104)
        mx, my = (cx0 + cx1) * 0.5, cy0 + 75
        if i == 0:
            safe_rounded_rect(draw, (mx - 64, my - 20, mx + 64, my + 20), 8, fill=rgba(CYAN_SOFT, 220), outline=rgba(CYAN, 190), width=1)
            draw_text(draw, fonts, (mx, my), "“夕阳海浪”", size=16, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")
        elif i == 1:
            cols_sw = [AMBER, CORAL, CYAN, VIOLET]
            for k in range(4):
                sx = mx - 58 + k * 31
                safe_rounded_rect(draw, (sx, my - 15, sx + 25, my + 15), 5, fill=rgba(cols_sw[k], 220), outline=rgba(WHITE, 180), width=1)
        elif i == 2:
            # Mini 3-node chain
            for k in range(3):
                nx = mx - 46 + k * 46
                draw.ellipse([nx - 12, my - 12, nx + 12, my + 12], fill=rgba(VIOLET_SOFT, 240), outline=rgba(VIOLET_BRIGHT, 230), width=2)
                draw_text(draw, fonts, (nx, my), f"t{k+1}", size=12, fill=WHITE, bold=True, align_x="center", align_y="center")
                if k < 2:
                    draw_arrow_segment(draw, nx + 13, my, nx + 33, my, rgba(VIOLET_BRIGHT, 220), width=2, head_len=6, head_half_w=4)
        else:
            # Split noise -> crisp mini swatch
            mini_clean = sunset.render(92, 42, t * 1.1)
            mini_noisy = sunset.render_denoising(92, 42, t * 1.1, 0.15)
            # Left half noisy, right half crisp
            half_w = 46
            img.paste(mini_noisy.crop((0, 0, half_w, 42)), (int(mx - 46), int(my - 21)))
            img.paste(mini_clean.crop((half_w, 0, 92, 42)), (int(mx), int(my - 21)))
            draw.rectangle([mx - 46, my - 21, mx + 46, my + 21], outline=rgba(EMERALD_BRIGHT, 220), width=2)
            draw.line([(mx, my - 21), (mx, my + 21)], fill=rgba(WHITE, 230), width=2)

        draw_text(draw, fonts, (mx, cy0 + 122), title, size=21, fill=WHITE, bold=True, align_x="center", align_y="center")
        draw_text(draw, fonts, (mx, cy0 + 150), sub, size=14, fill=lerp_color(TEXT_MUTED, col, 0.35 * pulse), align_x="center", align_y="center")

        # Arrow connector to next stage
        if i < 3:
            ax0, ax1 = cx1 + 6, cx1 + gap - 6
            ay = cy0 + card_h * 0.5
            draw_arrow_segment(draw, ax0, ay, ax1, ay, rgba(lerp_color(col, stages[i + 1][3], 0.5), 210), width=3)
            # Moving data packet orb
            seg_u = (packet_u * 3.0) - i
            if 0.0 <= seg_u <= 1.0:
                px = lerp(ax0, ax1, seg_u)
                draw.ellipse([px - 5, ay - 5, px + 5, ay + 5], fill=rgba(WHITE, 250))

    # --- BOTTOM CINEMA SHOWCASE ---
    by0, by1 = 318, 572
    # Left Prompt Card
    draw_card(draw, (52, by0, 326, by1), border=CYAN, border_alpha=145, top_accent=CYAN)
    draw_text(draw, fonts, (74, by0 + 28), "输入一句自然语言", size=18, fill=CYAN_BRIGHT, bold=True, align_y="center")
    safe_rounded_rect(draw, (72, by0 + 56, 306, by0 + 178), 12, fill=rgba(CARD_BG_DARK, 235), outline=rgba(CYAN, 110), width=1)
    draw_wrapped_text(
        draw,
        fonts,
        86,
        by0 + 72,
        "“金色的夕阳洒在海面上，海浪轻轻涌动，两只海鸥迎风飞翔。”",
        size=17,
        max_width=206,
        fill=WHITE,
        line_gap=9.0,
    )
    safe_rounded_rect(draw, (72, by1 - 54, 306, by1 - 18), 10, fill=rgba(CYAN_SOFT, 195))
    draw_text(draw, fonts, (189, by1 - 36), "零拍摄 · 纯AI推演", size=15, fill=CYAN_BRIGHT, bold=True, align_x="center", align_y="center")

    # Center Wide Cinema Player
    cx0, cx1 = 352, 928
    draw_card(draw, (cx0, by0, cx1, by1), border=AMBER, border_alpha=185, top_accent=AMBER)
    vw, vh = 524, 198
    vx0, vy0 = int((cx0 + cx1 - vw) * 0.5), by0 + 16
    safe_rounded_rect(draw, (vx0 - 3, vy0 - 3, vx0 + vw + 3, vy0 + vh + 3), 10, fill=(6, 10, 22, 255), outline=rgba(AMBER_BRIGHT, 190), width=2)
    cinema_im = sunset.render(360, 136, t * 1.25).resize((vw, vh), RESAMPLE_BILINEAR)
    img.paste(cinema_im, (vx0, vy0))

    # Cinema HUD playbar underneath video
    pby = vy0 + vh + 18
    draw_play_triangle(draw, vx0 + 8, pby, 11, rgba(AMBER_BRIGHT, 240))
    draw.rectangle([vx0 + 26, pby - 3, vx0 + vw - 76, pby + 3], fill=(40, 52, 86, 220))
    play_prog = clamp01(tl / 10.0)
    fill_len = int((vw - 102) * play_prog)
    draw.rectangle([vx0 + 26, pby - 3, vx0 + 26 + fill_len, pby + 3], fill=rgba(AMBER_BRIGHT, 245))
    draw.ellipse([vx0 + 26 + fill_len - 5, pby - 5, vx0 + 26 + fill_len + 5, pby + 5], fill=WHITE)
    draw_text(draw, fonts, (vx0 + vw - 4, pby), f"00:{tl:04.1f}", size=14, fill=TEXT_MAIN, bold=True, align_x="right", align_y="center")

    # Right Quality Features Card
    draw_card(draw, (954, by0, 1228, by1), border=EMERALD, border_alpha=145, top_accent=EMERALD)
    draw_text(draw, fonts, (976, by0 + 28), "最终成片特征", size=18, fill=EMERALD_BRIGHT, bold=True, align_y="center")
    feats = [
        ("语义精准对应", "文字画面一一锚定"),
        ("时间连贯流畅", "帧与帧自然衔接"),
        ("光影物理逼真", "波纹反射符合直觉"),
    ]
    for idx, (ftitle, fsub) in enumerate(feats):
        fy = by0 + 62 + idx * 60
        safe_rounded_rect(draw, (974, fy, 1208, fy + 48), 10, fill=rgba(CARD_BG_DARK, 225), outline=rgba(EMERALD, 115), width=1)
        draw.ellipse([986, fy + 14, 1006, fy + 34], fill=rgba(EMERALD_SOFT, 240), outline=rgba(EMERALD, 220), width=2)
        draw_checkmark(draw, 996, fy + 24, 9, rgba(EMERALD_BRIGHT, 245), width=2)
        draw_text(draw, fonts, (1018, fy + 15), ftitle, size=16, fill=WHITE, bold=True, align_y="center")
        draw_text(draw, fonts, (1018, fy + 34), fsub, size=13, fill=TEXT_MUTED, align_y="center")


def render_scene_6(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
    t: float,
    tl: float,
) -> None:
    """Scene 6 (60.0 - 68.0s): Memorable Closing Summary."""
    paste_glow(img, assets.glows["amber"], WIDTH * 0.5, 220)
    paste_glow(img, assets.glows["cyan"], 240, 420)
    paste_glow(img, assets.glows["violet"], 1040, 420)

    # Kicker pill
    k_p = ease_out_cubic(clamp01(tl / 0.5))
    safe_rounded_rect(
        draw,
        (WIDTH * 0.5 - 120, 126 + (1.0 - k_p) * 14, WIDTH * 0.5 + 120, 162 + (1.0 - k_p) * 14),
        18,
        fill=rgba(AMBER_SOFT, int(230 * k_p)),
        outline=rgba(AMBER, int(220 * k_p)),
        width=2,
    )
    draw_text(
        draw,
        fonts,
        (WIDTH * 0.5, 144 + (1.0 - k_p) * 14),
        "一句话记住核心原理",
        size=17,
        fill=rgba(AMBER_BRIGHT, int(250 * k_p)),
        bold=True,
        align_x="center",
        align_y="center",
    )

    # Hero Headline
    h_p = ease_out_cubic(clamp01((tl - 0.25) / 0.7))
    draw_text(
        draw,
        fonts,
        (WIDTH * 0.5, 212 + (1.0 - h_p) * 18),
        "万物皆可 Token，一切皆可“接龙”",
        size=44,
        fill=rgba(WHITE, int(255 * h_p)),
        bold=True,
        align_x="center",
        align_y="center",
    )

    # Expanding luminous divider line
    line_w = 540.0 * ease_out_cubic(clamp01((tl - 0.55) / 0.7))
    if line_w > 4.0:
        lx0 = WIDTH * 0.5 - line_w * 0.5
        lx1 = WIDTH * 0.5 + line_w * 0.5
        draw.line([(lx0, 254), (WIDTH * 0.5, 254)], fill=rgba(CYAN_BRIGHT, 235), width=3)
        draw.line([(WIDTH * 0.5, 254), (lx1, 254)], fill=rgba(AMBER_BRIGHT, 235), width=3)

    # Three Takeaway Cards with staggered entry
    takeaways = [
        ("1", "画面切块变积木", "把视频切分成时空方块并编号，让文字与画面共享同一种数字语言。", CYAN, 0.85),
        ("2", "接龙跨越时间轴", "同一个大模型既能猜下一个字，也能借注意力猜出下一块画面与下一帧。", VIOLET, 1.55),
        ("3", "看遍世界懂规律", "海量视频练就物理与光影直觉，配合扩散去噪打磨出流畅高清影像。", AMBER, 2.25),
    ]
    cw, ch = 368, 210
    gap = 32
    sx0 = 56
    cy0 = 282

    for idx, (num, heading, body, col, delay) in enumerate(takeaways):
        cp = ease_out_cubic(clamp01((tl - delay) / 0.65))
        if cp <= 0.01:
            continue
        x0 = sx0 + idx * (cw + gap)
        y0 = cy0 + (1.0 - cp) * 28.0
        draw_card(
            draw,
            (x0, y0, x0 + cw, y0 + ch),
            radius=16,
            border=col,
            border_alpha=int(195 * cp),
            top_accent=col,
        )
        # Numbered circle badge
        bcx, bcy = x0 + 44, y0 + 46
        draw.ellipse([bcx - 21, bcy - 21, bcx + 21, bcy + 21], fill=rgba(lerp_color(CARD_BG_DARK, col, 0.32), int(245 * cp)), outline=rgba(col, int(235 * cp)), width=2)
        draw_text(draw, fonts, (bcx, bcy), num, size=22, fill=rgba(WHITE, int(255 * cp)), bold=True, align_x="center", align_y="center")

        draw_text(draw, fonts, (x0 + 78, bcy), heading, size=23, fill=rgba(WHITE, int(255 * cp)), bold=True, align_y="center")
        draw_wrapped_text(
            draw,
            fonts,
            x0 + 26,
            y0 + 92,
            body,
            size=19,
            max_width=cw - 52,
            fill=rgba(TEXT_MAIN, int(245 * cp)),
            line_gap=10.0,
        )

    # Closing poetic takeaway pill
    foot_p = ease_out_cubic(clamp01((tl - 3.6) / 0.8))
    if foot_p > 0.01:
        fy0 = 516 + (1.0 - foot_p) * 14
        safe_rounded_rect(
            draw,
            (250, fy0, WIDTH - 250, fy0 + 50),
            25,
            fill=rgba(CARD_BG, int(225 * foot_p)),
            outline=rgba(EMERALD, int(175 * foot_p)),
            width=2,
        )
        draw_text(
            draw,
            fonts,
            (WIDTH * 0.5, fy0 + 25),
            "理解了语言的序列，AI 也就推开了模拟世界的大门",
            size=20,
            fill=rgba(EMERALD_BRIGHT, int(250 * foot_p)),
            bold=True,
            align_x="center",
            align_y="center",
        )


SCENE_RENDERERS = [
    render_scene_1,
    render_scene_2,
    render_scene_3,
    render_scene_4,
    render_scene_5,
    render_scene_6,
]


# =============================================================================
# 7. Procedural Ambient Stereo Audio Synthesizer (Pure NumPy + wave)
# =============================================================================

def generate_audio_wav(wav_path: Path) -> None:
    """Synthesizes a warm, calm ambient science-explainer soundtrack with subtle UI chimes."""
    sr = 44100
    n_samples = int(round(DURATION * sr))
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Warm ambient chord progression: Cmaj7 -> Am9 -> Fmaj7 -> G6 (4s per chord)
    chords = [
        (130.81, 196.00, 246.94, 329.63),  # Cmaj7
        (110.00, 164.81, 196.00, 246.94),  # Am9
        (87.31, 130.81, 164.81, 220.00),   # Fmaj7
        (98.00, 146.83, 164.81, 246.94),   # G6
    ]
    chord_dur = 4.0
    n_chords = int(math.ceil(DURATION / chord_dur))

    for ci in range(n_chords):
        t0 = ci * chord_dur
        t1 = min(DURATION, t0 + chord_dur + 0.6)
        i0 = int(t0 * sr)
        i1 = min(n_samples, int(t1 * sr))
        if i1 <= i0:
            continue
        seg_t = np.arange(i1 - i0, dtype=np.float64) / sr
        seg_len = seg_t[-1] if len(seg_t) > 1 else 1.0

        # Smooth raised-cosine pad envelope (zero clicks)
        fade_in = np.clip(seg_t / 0.85, 0.0, 1.0)
        fade_out = np.clip((seg_len - seg_t) / 0.95, 0.0, 1.0)
        env = 0.5 * (1.0 - np.cos(math.pi * fade_in)) * 0.5 * (1.0 - np.cos(math.pi * fade_out))
        lfo = 0.88 + 0.12 * np.sin(2.0 * math.pi * 0.25 * seg_t)

        freqs = chords[ci % len(chords)]
        pad_l = np.zeros_like(seg_t)
        pad_r = np.zeros_like(seg_t)
        for fi, freq in enumerate(freqs):
            w = 0.28 if fi == 0 else 0.19
            # Slight stereo detune for lush warmth
            pad_l += w * (np.sin(2.0 * math.pi * (freq - 0.22) * seg_t) + 0.16 * np.sin(4.0 * math.pi * freq * seg_t))
            pad_r += w * (np.sin(2.0 * math.pi * (freq + 0.22) * seg_t) + 0.16 * np.sin(4.0 * math.pi * freq * seg_t))

        left[i0:i1] += pad_l * env * lfo * 0.19
        right[i0:i1] += pad_r * env * lfo * 0.19

    def add_chime(start_s: float, freq: float, dur: float = 0.9, gain: float = 0.065, pan: float = 0.5) -> None:
        i0 = int(round(start_s * sr))
        i1 = min(n_samples, i0 + int(round(dur * sr)))
        if i0 < 0 or i1 <= i0:
            return
        st = np.arange(i1 - i0, dtype=np.float64) / sr
        atk = np.clip(st / 0.012, 0.0, 1.0)
        dec = np.exp(-st * (5.2 / max(0.25, dur)))
        sig = (np.sin(2.0 * math.pi * freq * st) + 0.22 * np.sin(4.0 * math.pi * freq * st)) * atk * dec * gain
        left[i0:i1] += sig * (1.0 - pan * 0.45)
        right[i0:i1] += sig * (0.55 + pan * 0.45)

    # Gentle pentatonic felt-marimba pulse throughout
    penta = [523.25, 587.33, 659.25, 783.99, 880.00, 783.99, 659.25, 587.33]
    for step in range(int(DURATION * 1.25)):
        ts = 0.6 + step * 0.8
        if ts >= DURATION - 2.4:
            break
        note = penta[(step + (step // 8)) % len(penta)]
        pan = 0.25 if step % 2 == 0 else 0.75
        add_chime(ts, note, dur=0.75, gain=0.036, pan=pan)

    # Synchronized story sound accents
    # Scene 1 token pops & question reveal
    add_chime(2.95, 523.25, dur=0.55, gain=0.075, pan=0.25)
    add_chime(4.55, 659.25, dur=0.65, gain=0.075, pan=0.3)

    # Scene transition chimes
    for tr_t in (10.5, 23.0, 36.5, 50.0, 60.0):
        add_chime(tr_t, 587.33, dur=1.1, gain=0.065, pan=0.35)
        add_chime(tr_t + 0.12, 783.99, dur=1.2, gain=0.070, pan=0.65)

    # Scene 2 flying patch ticks
    for k, pt in enumerate((14.6, 15.4, 16.2, 17.0)):
        add_chime(pt, [523.25, 587.33, 659.25, 783.99][k], dur=0.45, gain=0.06, pan=0.3 + k * 0.14)

    # Scene 5 pipeline cascade
    for k, pt in enumerate((50.3, 51.5, 52.7, 53.9)):
        add_chime(pt, [523.25, 659.25, 783.99, 1046.50][k], dur=0.75, gain=0.065, pan=0.2 + k * 0.2)

    # Scene 6 warm finale chord bloom
    for f_note, p_val in ((261.63, 0.3), (392.00, 0.5), (523.25, 0.4), (659.25, 0.65), (783.99, 0.75)):
        add_chime(60.4, f_note, dur=3.8, gain=0.052, pan=p_val)

    # Master fade-in / fade-out and soft saturation limiting
    t_all = np.arange(n_samples, dtype=np.float64) / sr
    master_env = np.clip(t_all / 1.0, 0.0, 1.0) * np.clip((DURATION - t_all) / 2.2, 0.0, 1.0)
    left = np.tanh(left * master_env * 1.4) * 0.56
    right = np.tanh(right * master_env * 1.4) * 0.56

    stereo = np.empty(n_samples * 2, dtype=np.int16)
    stereo[0::2] = np.clip(left * 32767.0, -32767, 32767).astype(np.int16)
    stereo[1::2] = np.clip(right * 32767.0, -32767, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


# =============================================================================
# 8. Master Frame Dispatcher & FFmpeg Streaming Renderer
# =============================================================================

def detect_video_encoder(ffmpeg_bin: str) -> List[str]:
    """Selects H.264 (libx264) when available, falling back cleanly if needed."""
    try:
        res = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        out = res.stdout
        if "libx264" in out:
            return ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
        if "libopenh264" in out:
            return ["-c:v", "libopenh264", "-b:v", "4500k", "-pix_fmt", "yuv420p"]
    except Exception:
        pass
    return ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"]


def render_frame(
    frame_idx: int,
    fonts: FontBook,
    sunset: SunsetVideoEngine,
    assets: StudioAssets,
) -> Image.Image:
    t = frame_idx / float(FPS)

    # Locate active scene
    scene_idx = len(SCENES) - 1
    for i, (s0, s1, _b, _title, _acc) in enumerate(SCENES):
        if s0 <= t < s1:
            scene_idx = i
            break

    s0, s1, _badge, _title, accent = SCENES[scene_idx]
    tl = t - s0
    s_dur = s1 - s0

    # Continuous deep-space canvas
    bg = assets.fresh_canvas(t, accent)
    scene_img = bg.copy()
    draw = ImageDraw.Draw(scene_img, "RGBA")

    draw_header(draw, fonts, scene_idx, tl)
    SCENE_RENDERERS[scene_idx](scene_img, draw, fonts, sunset, assets, t, tl)

    # Smooth scene crossfade onto shared background (no jarring cuts)
    fade_in = smoothstep(0.0, 0.38, tl) if scene_idx > 0 else 1.0
    fade_out = 1.0 - smoothstep(s_dur - 0.38, s_dur, tl) if scene_idx < len(SCENES) - 1 else 1.0
    scene_alpha = min(fade_in, fade_out)

    if scene_alpha < 0.999:
        frame = Image.blend(bg, scene_img, scene_alpha)
    else:
        frame = scene_img

    # Subtitles & progress bar sit smoothly above scene transitions
    ov_draw = ImageDraw.Draw(frame, "RGBA")
    draw_subtitle_and_progress(ov_draw, fonts, t, accent)

    # Global cinematic fade from/to black
    if t < 0.55:
        frame = Image.blend(assets.black_img, frame, smoothstep(0.0, 0.55, t))
    elif t > DURATION - 0.95:
        frame = Image.blend(frame, assets.black_img, smoothstep(DURATION - 0.95, DURATION, t))

    return frame


def main() -> None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg was not found in PATH. Please install ffmpeg and try again.")

    t_start = time.time()
    print(f"[Init] Initializing Chinese fonts & procedural visual engine...", flush=True)
    fonts = FontBook()
    print(f"[Init] Regular font: {fonts.reg_spec[0]} (index {fonts.reg_spec[1]})", flush=True)
    print(f"[Init] Bold font:    {fonts.bold_spec[0]} (index {fonts.bold_spec[1]})", flush=True)

    sunset = SunsetVideoEngine()
    assets = StudioAssets()
    vcodec_args = detect_video_encoder(ffmpeg_bin)

    tmp_dir = Path(tempfile.mkdtemp(prefix="llm_video_explainer_"))
    wav_path = tmp_dir / "soundtrack.wav"
    err_path = tmp_dir / "ffmpeg_stderr.log"

    try:
        print(f"[Audio] Synthesizing {DURATION:.1f}s stereo ambient soundtrack...", flush=True)
        generate_audio_wav(wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "-",
            "-i", str(wav_path),
            *vcodec_args,
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(OUTPUT_PATH),
        ]

        print(f"[Render] Streaming {TOTAL_FRAMES} frames ({WIDTH}x{HEIGHT} @ {FPS}fps) to {OUTPUT_PATH}...", flush=True)
        with open(err_path, "wb") as err_file:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err_file)
            assert proc.stdin is not None
            try:
                report_step = max(1, TOTAL_FRAMES // 10)
                for idx in range(TOTAL_FRAMES):
                    frame = render_frame(idx, fonts, sunset, assets)
                    proc.stdin.write(frame.tobytes())
                    if (idx + 1) % report_step == 0 or idx + 1 == TOTAL_FRAMES:
                        pct = int(round((idx + 1) * 100.0 / TOTAL_FRAMES))
                        elapsed = time.time() - t_start
                        print(f"[Render] {pct:3d}% ({idx + 1}/{TOTAL_FRAMES} frames) - {elapsed:.1f}s elapsed", flush=True)
            finally:
                try:
                    proc.stdin.flush()
                    proc.stdin.close()
                except Exception:
                    pass

            ret = proc.wait()

        if ret != 0:
            err_msg = err_path.read_text(encoding="utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg exited with status {ret}:\n{err_msg}")

        if not OUTPUT_PATH.is_file() or OUTPUT_PATH.stat().st_size == 0:
            raise RuntimeError(f"Expected output video was not created cleanly at {OUTPUT_PATH}")

        size_mb = OUTPUT_PATH.stat().st_size / (1024.0 * 1024.0)
        total_sec = time.time() - t_start
        print(f"[Done] Saved {OUTPUT_PATH} ({size_mb:.2f} MB) in {total_sec:.1f}s.", flush=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
