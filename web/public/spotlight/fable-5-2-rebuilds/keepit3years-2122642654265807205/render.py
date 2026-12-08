#!/usr/bin/env python3
"""
Educational Explainer Video Renderer:
"All Code Is Slop (Except Mine)" — Lauren Tan (SpaceX / xAI, Grokbot)
AI Engineer Code Summit 2026

Renders a 75-second, 1280x720, 30 fps Chinese technical explainer video
with animated diagrams, code-constraint visuals, clear Chinese subtitles,
and procedural stereo soundtrack/SFX using only the Python standard library,
Pillow, NumPy, and ffmpeg.

Output: Path(__file__).resolve().parent / "output.mp4"
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# Global Video & Audio Configuration
# =============================================================================

WIDTH = 1280
HEIGHT = 720
FPS = 30
DURATION = 75.0
TOTAL_FRAMES = int(round(DURATION * FPS))  # 2250 frames
SAMPLE_RATE = 44100

OUTPUT_PATH = Path(__file__).resolve().parent / "output.mp4"

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
RESAMPLE_BILINEAR = getattr(Image, "Resampling", Image).BILINEAR

# Verified macOS Chinese fonts (in requested fallback order)
CN_FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
]

MONO_FONT_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Monaco.ttf",
    "/System/Library/Fonts/Courier.ttc",
]

# Editorial Tech Documentary Palette
BG_TOP = (9, 14, 26)
BG_BOT = (15, 23, 42)
CARD_BG = (17, 25, 44)
CARD_BG_DARK = (12, 18, 34)
CODE_BG = (11, 16, 30)
CODE_HDR = (21, 31, 52)
BORDER_SUBTLE = (148, 163, 184)

TEXT_PRIMARY = (248, 250, 252)
TEXT_SECONDARY = (165, 180, 203)
TEXT_MUTED = (108, 124, 152)

# Semantic Layer Colors
C_EMERALD = (16, 185, 129)     # Layer 1: Strongest Base (Deterministic Constraints)
C_MINT = (52, 211, 153)
C_SKY = (56, 189, 248)         # Layer 2: Middle (Automated Verification)
C_CYAN = (34, 211, 238)
C_CORAL = (244, 63, 94)        # Layer 3: Weakest Tip / Errors / Blocked
C_ROSE = (251, 113, 133)
C_AMBER = (245, 158, 11)       # Warnings / Highlights
C_GOLD = (251, 191, 36)        # Key insights / Push-down energy
C_PURPLE = (192, 132, 252)     # Code keywords
C_INDIGO = (99, 102, 241)      # Ambient depth

# Scene Schedule (aligned to 96 BPM = 2.5s/bar musical grid)
SCENES = [
    (0.00, 8.75, "01", "引言 · AI 时代的 PR 洪流"),
    (8.75, 17.50, "02", "核心洞察 · 代码库即最大输入"),
    (17.50, 27.50, "03", "核心模型 · 倒置信任金字塔"),
    (27.50, 41.25, "04", "底座实战（一）· 架构与静态硬约束"),
    (41.25, 50.00, "05", "底座实战（二）· 封杀免死金牌注释"),
    (50.00, 60.00, "06", "中间层 · 自动化客观事实裁判"),
    (60.00, 67.50, "07", "尖端层 · 做薄提示，聚焦人类判断"),
    (67.50, 75.00, "08", "总结 · 规模化 AI 工程铁律"),
]

TRANSITION_DUR = 0.36  # Smooth scene crossfade duration in seconds

# Timed Chinese Subtitles
SUBTITLES: List[Tuple[float, float, str]] = [
    # Scene 1
    (0.35, 4.35, "2026 年 AI 工程师代码峰会上，SpaceX 与 xAI 首席工程师 Lauren Tan 提出了一个犀利观点："),
    (4.50, 8.55, "当 AI 每月自动提交上千个代码合并请求（PR），传统靠“人盯人”的审查方式会瞬间失效。"),
    # Scene 2
    (9.00, 13.05, "很多人以为管住 AI 靠的是写提示词，但 Lauren 指出：整个代码库，才是 AI 最大的输入。"),
    (13.20, 17.30, "AI 会像学徒一样模仿库里的写法——若地基里留着“捷径”，它就会把坏代码成百上千倍地放大。"),
    # Scene 3
    (17.80, 22.30, "为了安全驾驭海量 AI 代码，团队总结出一个核心模型：约束的“倒置信任金字塔”。"),
    (22.45, 27.25, "核心原则只有一句：别指望“相信 AI 会自觉”，而是把每一条纠错，持续下沉到底层的硬规则。"),
    # Scene 4
    (27.80, 32.00, "最稳固的是底座——靠架构设计、强类型与静态分析，让坏代码在机械层面“根本写不出来”。"),
    (32.15, 36.60, "比如在他们的 Dune 框架里，业务代码直接禁止使用极易埋雷的 React useEffect，一写就会报错。"),
    (36.75, 41.00, "同时在主进程与渲染线程间筑起“硬墙”，禁止越界直连，必须走严格类型约束的通信通道。"),
    # Scene 5
    (41.55, 45.65, "更进一步，他们连“免死金牌式注释”也一并封杀——就是用来给讨巧代码找借口、关掉检查的注释。"),
    (45.80, 49.75, "AI 很擅长写一句“临时绕过、此处安全”蒙混过关；彻底堵死“下不为例”，规则才真正有约束力。"),
    # Scene 6
    (50.30, 54.90, "静态规则管不到业务逻辑的对错，这时就要靠中间层：自动化测试、运行时校验与验证工具。"),
    (55.05, 59.75, "它们为 AI 提供客观的“事实裁判”——跑不通就自动看报错返工，把大量问题拦在人类看到之前。"),
    # Scene 7
    (60.30, 63.80, "至于顶端的 AGENTS.md 文本规范与人工审查，其实是整座金字塔里最脆弱的一层。"),
    (63.95, 67.25, "成熟的团队会把这一层刻意做薄，把宝贵的人类判断力，只留给架构取舍与真正微妙的权衡。"),
    # Scene 8
    (67.80, 71.30, "AI 时代驾驭复杂工程的关键，不是反复叮嘱模型“乖一点”，而是把经验铸成系统的物理护栏。"),
    (71.45, 74.55, "让确定性工具守住底线，让人类专注真正的创造与决策——这正是规模化 AI 工程的答案。"),
]


# =============================================================================
# Math, Easing & Color Helpers
# =============================================================================

def clamp01(x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(t: float) -> float:
    t = clamp01(t)
    return t * t * (3.0 - 2.0 * t)


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp01(t)
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def ease_out_back(t: float, overshoot: float = 1.45) -> float:
    t = clamp01(t)
    c1 = overshoot
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def ease_out_expo(t: float) -> float:
    t = clamp01(t)
    return 1.0 if t >= 1.0 else 1.0 - (2.0 ** (-10.0 * t))


def ramp(t: float, t0: float, t1: float) -> float:
    if t1 <= t0:
        return 1.0 if t >= t0 else 0.0
    return clamp01((t - t0) / (t1 - t0))


def rgba(rgb: Tuple[int, int, int], alpha: float = 1.0) -> Tuple[int, int, int, int]:
    a = int(max(0, min(255, round(alpha * 255.0))))
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), a)


def mix_rgb(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = clamp01(t)
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


# =============================================================================
# Font Management & Text Rendering Helpers
# =============================================================================

def _resolve_fonts() -> Tuple[Optional[Tuple[str, int]], Optional[Tuple[str, int]], Optional[Tuple[str, int]]]:
    """Resolve regular Chinese, bold Chinese, and monospace font paths/indices."""
    cn_reg: Optional[Tuple[str, int]] = None
    cn_bold: Optional[Tuple[str, int]] = None
    mono: Optional[Tuple[str, int]] = None

    # Find regular Chinese font in verified order
    for path in CN_FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                ImageFont.truetype(path, 20, index=0)
                cn_reg = (path, 0)
                break
            except OSError:
                continue

    # Find bold/medium Chinese font safely
    # Hiragino Sans GB.ttc typically stores W6 (Bold) at index 2; STHeiti Medium is bold at index 0.
    bold_candidates: List[Tuple[str, int]] = []
    hiragino = "/System/Library/Fonts/Hiragino Sans GB.ttc"
    if os.path.exists(hiragino):
        for idx in (2, 1, 0):
            try:
                f = ImageFont.truetype(hiragino, 20, index=idx)
                name = " ".join(str(x) for x in f.getname()).lower()
                if "w6" in name or "bold" in name or "semibold" in name:
                    bold_candidates.append((hiragino, idx))
                    break
            except OSError:
                continue
    for path in (
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ):
        if os.path.exists(path):
            bold_candidates.append((path, 0))

    for path, idx in bold_candidates:
        try:
            ImageFont.truetype(path, 20, index=idx)
            cn_bold = (path, idx)
            break
        except OSError:
            continue

    if cn_bold is None:
        cn_bold = cn_reg

    # Find monospace font for ASCII code snippets
    for path in MONO_FONT_CANDIDATES:
        if os.path.exists(path):
            try:
                ImageFont.truetype(path, 16, index=0)
                mono = (path, 0)
                break
            except OSError:
                continue
    if mono is None:
        mono = cn_reg

    return cn_reg, cn_bold, mono


CN_REG_SPEC, CN_BOLD_SPEC, MONO_SPEC = _resolve_fonts()


@lru_cache(maxsize=128)
def get_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    spec = CN_REG_SPEC
    if kind == "bold":
        spec = CN_BOLD_SPEC
    elif kind == "mono":
        spec = MONO_SPEC
    if spec is not None:
        try:
            return ImageFont.truetype(spec[0], size, index=spec[1])
        except OSError:
            pass
    return ImageFont.load_default()


def text_width(font: ImageFont.ImageFont, text: str) -> float:
    if not text:
        return 0.0
    if hasattr(font, "getlength"):
        return float(font.getlength(text))
    bbox = font.getbbox(text)
    return float(bbox[2] - bbox[0])


def text_height(font: ImageFont.ImageFont, text: str = "测试Ag") -> float:
    bbox = font.getbbox(text)
    return float(bbox[3] - bbox[1])


def draw_text_clean(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[float, float],
    text: str,
    font: ImageFont.ImageFont,
    color: Tuple[int, int, int],
    alpha: float = 1.0,
    anchor: str = "lt",
    shadow: bool = False,
) -> None:
    if alpha <= 0.01 or not text:
        return
    x, y = xy
    if anchor != "lt":
        w = text_width(font, text)
        bbox = font.getbbox(text)
        h = bbox[3] - bbox[1]
        if anchor[0] == "m":
            x -= w * 0.5
        elif anchor[0] == "r":
            x -= w
        if len(anchor) > 1:
            if anchor[1] == "m":
                y -= h * 0.5 + bbox[1]
            elif anchor[1] == "b":
                y -= bbox[3]
    ix, iy = int(round(x)), int(round(y))
    if shadow:
        draw.text((ix + 1, iy + 2), text, font=font, fill=rgba((4, 8, 16), alpha * 0.72))
    draw.text((ix, iy), text, font=font, fill=rgba(color, alpha))


def _tokenize_wrap(text: str) -> List[str]:
    """Tokenize mixed Chinese/ASCII text so English words do not split mid-word."""
    tokens: List[str] = []
    buf: List[str] = []
    for ch in text:
        if ord(ch) < 128 and not ch.isspace():
            buf.append(ch)
        else:
            if buf:
                tokens.append("".join(buf))
                buf = []
            tokens.append(ch)
    if buf:
        tokens.append("".join(buf))
    return tokens


def wrap_text(text: str, font: ImageFont.ImageFont, max_width: float) -> List[str]:
    tokens = _tokenize_wrap(text)
    lines: List[str] = []
    cur = ""
    for tok in tokens:
        cand = cur + tok
        if text_width(font, cand) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur:
        lines.append(cur.rstrip())
    return lines


def draw_wrapped_text(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    font: ImageFont.ImageFont,
    color: Tuple[int, int, int],
    max_width: float,
    line_gap: float = 6.0,
    alpha: float = 1.0,
    align: str = "left",
    shadow: bool = False,
) -> float:
    if alpha <= 0.01:
        return y
    lines = wrap_text(text, font, max_width)
    lh = text_height(font) + line_gap
    cy = y
    for line in lines:
        if align == "center":
            draw_text_clean(draw, (x, cy), line, font, color, alpha, anchor="mt", shadow=shadow)
        elif align == "right":
            draw_text_clean(draw, (x, cy), line, font, color, alpha, anchor="rt", shadow=shadow)
        else:
            draw_text_clean(draw, (x, cy), line, font, color, alpha, anchor="lt", shadow=shadow)
        cy += lh
    return cy


def draw_mixed_code_spans(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    spans: Sequence[Tuple[str, Tuple[int, int, int]]],
    mono_size: int = 16,
    alpha: float = 1.0,
) -> float:
    """Draw syntax-highlighted code spans, auto-switching to Chinese font for non-ASCII."""
    if alpha <= 0.01:
        return x
    f_mono = get_font("mono", mono_size)
    f_cn = get_font("reg", max(12, mono_size - 1))
    cx = x
    for text, color in spans:
        if not text:
            continue
        # Split into ASCII vs non-ASCII runs to prevent tofu boxes in Menlo
        run = []
        run_ascii = ord(text[0]) < 128
        for ch in text:
            is_asc = ord(ch) < 128
            if is_asc == run_ascii:
                run.append(ch)
            else:
                chunk = "".join(run)
                fnt = f_mono if run_ascii else f_cn
                dy = 0 if run_ascii else 1
                draw.text((int(round(cx)), int(round(y + dy))), chunk, font=fnt, fill=rgba(color, alpha))
                cx += text_width(fnt, chunk)
                run = [ch]
                run_ascii = is_asc
        if run:
            chunk = "".join(run)
            fnt = f_mono if run_ascii else f_cn
            dy = 0 if run_ascii else 1
            draw.text((int(round(cx)), int(round(y + dy))), chunk, font=fnt, fill=rgba(color, alpha))
            cx += text_width(fnt, chunk)
    return cx


# =============================================================================
# Pre-Rendered Assets: Background, Glow Sprites, Crisp 2x Vector Icons
# =============================================================================

def build_base_background() -> Image.Image:
    """Create deep blueprint-slate gradient background with subtle engineering grid."""
    yy = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]

    r = BG_TOP[0] * (1.0 - yy) + BG_BOT[0] * yy
    g = BG_TOP[1] * (1.0 - yy) + BG_BOT[1] * yy
    b = BG_TOP[2] * (1.0 - yy) + BG_BOT[2] * yy

    # Subtle radial center lift + soft dark vignette
    dist2 = ((xx - 0.5) * 1.45) ** 2 + ((yy - 0.45) * 1.25) ** 2
    lift = np.exp(-dist2 * 2.2) * 11.0
    vig = np.clip(1.0 - dist2 * 0.28, 0.72, 1.0)

    arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    arr[:, :, 0] = np.clip((r + lift * 0.55) * vig, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip((g + lift * 0.85) * vig, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip((b + lift * 1.35) * vig, 0, 255).astype(np.uint8)

    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")

    # Crisp subtle blueprint grid
    step = 64
    for gx in range(0, WIDTH, step):
        draw.line([(gx, 0), (gx, HEIGHT)], fill=(56, 189, 248, 10), width=1)
    for gy in range(0, HEIGHT, step):
        draw.line([(0, gy), (WIDTH, gy)], fill=(56, 189, 248, 10), width=1)
    # Tiny grid intersection crosshairs
    for gx in range(step, WIDTH, step * 2):
        for gy in range(step, HEIGHT, step * 2):
            draw.line([(gx - 3, gy), (gx + 3, gy)], fill=(148, 163, 184, 24), width=1)
            draw.line([(gx, gy - 3), (gx, gy + 3)], fill=(148, 163, 184, 24), width=1)

    return img


def make_glow_sprite(radius: int, color: Tuple[int, int, int], peak_alpha: float = 0.28) -> Image.Image:
    """Pre-render a smooth Gaussian radial glow sprite via NumPy."""
    size = radius * 2
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    gx, gy = np.meshgrid(lin, lin)
    r2 = gx * gx + gy * gy
    falloff = np.exp(-r2 * 4.2) * np.clip(1.0 - np.sqrt(r2), 0.0, 1.0) ** 0.45
    alpha = np.clip(falloff * peak_alpha * 255.0, 0, 255).astype(np.uint8)
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:, :, 0] = color[0]
    arr[:, :, 1] = color[1]
    arr[:, :, 2] = color[2]
    arr[:, :, 3] = alpha
    return Image.fromarray(arr, mode="RGBA")


def paste_glow(canvas: Image.Image, sprite: Image.Image, cx: float, cy: float, intensity: float = 1.0) -> None:
    if intensity <= 0.02:
        return
    if intensity < 0.99:
        r, g, b, a = sprite.split()
        a = a.point(lambda p: int(p * intensity))
        spr = Image.merge("RGBA", (r, g, b, a))
    else:
        spr = sprite
    x = int(round(cx - spr.width * 0.5))
    y = int(round(cy - spr.height * 0.5))
    canvas.paste(spr, (x, y), spr)


def _render_icon_2x(name: str, color: Tuple[int, int, int], size: int = 36) -> Image.Image:
    """Render crisp 2x-supersampled minimalist vector icons."""
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = (color[0], color[1], color[2], 255)
    soft = (color[0], color[1], color[2], 48)
    w = max(4, s // 14)

    if name == "check":
        d.ellipse([6, 6, s - 6, s - 6], fill=soft, outline=c, width=w)
        d.line([(s * 0.28, s * 0.52), (s * 0.44, s * 0.68), (s * 0.74, s * 0.34)], fill=c, width=w + 2, joint="curve")
    elif name == "cross":
        d.ellipse([6, 6, s - 6, s - 6], fill=soft, outline=c, width=w)
        d.line([(s * 0.32, s * 0.32), (s * 0.68, s * 0.68)], fill=c, width=w + 2)
        d.line([(s * 0.68, s * 0.32), (s * 0.32, s * 0.68)], fill=c, width=w + 2)
    elif name == "shield":
        pts = [
            (s * 0.50, s * 0.08),
            (s * 0.86, s * 0.22),
            (s * 0.82, s * 0.58),
            (s * 0.50, s * 0.92),
            (s * 0.18, s * 0.58),
            (s * 0.14, s * 0.22),
        ]
        d.polygon(pts, fill=soft, outline=c)
        for i in range(len(pts)):
            d.line([pts[i], pts[(i + 1) % len(pts)]], fill=c, width=w)
        d.line([(s * 0.35, s * 0.51), (s * 0.47, s * 0.63), (s * 0.67, s * 0.38)], fill=c, width=w + 1)
    elif name == "lock":
        d.arc([s * 0.28, s * 0.10, s * 0.72, s * 0.54], start=180, end=360, fill=c, width=w + 1)
        d.line([(s * 0.28, s * 0.32), (s * 0.28, s * 0.44)], fill=c, width=w + 1)
        d.line([(s * 0.72, s * 0.32), (s * 0.72, s * 0.44)], fill=c, width=w + 1)
        d.rounded_rectangle([s * 0.18, s * 0.42, s * 0.82, s * 0.88], radius=10, fill=soft, outline=c, width=w)
        d.ellipse([s * 0.43, s * 0.58, s * 0.57, s * 0.72], fill=c)
    elif name == "ban":
        d.ellipse([8, 8, s - 8, s - 8], fill=soft, outline=c, width=w + 1)
        d.line([(s * 0.24, s * 0.24), (s * 0.76, s * 0.76)], fill=c, width=w + 2)
    elif name == "bot":
        d.line([(s * 0.50, s * 0.10), (s * 0.50, s * 0.26)], fill=c, width=w)
        d.ellipse([s * 0.43, s * 0.04, s * 0.57, s * 0.16], fill=c)
        d.rounded_rectangle([s * 0.16, s * 0.26, s * 0.84, s * 0.82], radius=14, fill=soft, outline=c, width=w)
        d.ellipse([s * 0.30, s * 0.44, s * 0.42, s * 0.56], fill=c)
        d.ellipse([s * 0.58, s * 0.44, s * 0.70, s * 0.56], fill=c)
        d.line([(s * 0.35, s * 0.68), (s * 0.65, s * 0.68)], fill=c, width=w)
    elif name == "doc":
        d.rounded_rectangle([s * 0.20, s * 0.10, s * 0.80, s * 0.90], radius=8, fill=soft, outline=c, width=w)
        for ry in (0.32, 0.50, 0.68):
            d.line([(s * 0.32, s * ry), (s * 0.68, s * ry)], fill=c, width=w)
    elif name == "compass":
        d.ellipse([8, 8, s - 8, s - 8], fill=soft, outline=c, width=w)
        d.polygon([(s * 0.50, s * 0.22), (s * 0.60, s * 0.50), (s * 0.50, s * 0.78), (s * 0.40, s * 0.50)], fill=c)
    elif name == "layers":
        for offset in (-0.18, 0.0, 0.18):
            cy = s * (0.50 + offset)
            pts = [(s * 0.50, cy - s * 0.13), (s * 0.86, cy), (s * 0.50, cy + s * 0.13), (s * 0.14, cy)]
            d.polygon(pts, fill=soft if offset == 0.18 else None, outline=c)
            for i in range(4):
                d.line([pts[i], pts[(i + 1) % 4]], fill=c, width=max(3, w - 1))
    elif name == "scale":
        d.line([(s * 0.50, s * 0.16), (s * 0.50, s * 0.84)], fill=c, width=w)
        d.line([(s * 0.26, s * 0.84), (s * 0.74, s * 0.84)], fill=c, width=w)
        d.line([(s * 0.20, s * 0.30), (s * 0.80, s * 0.30)], fill=c, width=w)
        d.polygon([(s * 0.20, s * 0.32), (s * 0.10, s * 0.58), (s * 0.30, s * 0.58)], fill=soft, outline=c)
        d.polygon([(s * 0.80, s * 0.32), (s * 0.70, s * 0.58), (s * 0.90, s * 0.58)], fill=soft, outline=c)
    elif name == "code":
        d.line([(s * 0.34, s * 0.28), (s * 0.14, s * 0.50), (s * 0.34, s * 0.72)], fill=c, width=w + 1)
        d.line([(s * 0.66, s * 0.28), (s * 0.86, s * 0.50), (s * 0.66, s * 0.72)], fill=c, width=w + 1)
        d.line([(s * 0.56, s * 0.22), (s * 0.44, s * 0.78)], fill=c, width=w)
    elif name == "warn":
        pts = [(s * 0.50, s * 0.12), (s * 0.90, s * 0.84), (s * 0.10, s * 0.84)]
        d.polygon(pts, fill=soft, outline=c)
        for i in range(3):
            d.line([pts[i], pts[(i + 1) % 3]], fill=c, width=w)
        d.line([(s * 0.50, s * 0.38), (s * 0.50, s * 0.60)], fill=c, width=w + 1)
        d.ellipse([s * 0.45, s * 0.68, s * 0.55, s * 0.78], fill=c)

    return img.resize((size, size), RESAMPLE_LANCZOS)


def make_mini_pyramid(active_layer: int) -> Image.Image:
    """Pre-render crisp 2x mini pyramid badge (active_layer: 1=base, 2=mid, 3=tip)."""
    w, h = 96, 60
    img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = w
    # Layer 3 (top tip)
    c3 = C_CORAL if active_layer == 3 else (100, 116, 139)
    a3 = 230 if active_layer == 3 else 75
    d.polygon([(cx, 8), (cx + 28, 42), (cx - 28, 42)], fill=(c3[0], c3[1], c3[2], a3), outline=(c3[0], c3[1], c3[2], 255))
    # Layer 2 (middle)
    c2 = C_SKY if active_layer == 2 else (100, 116, 139)
    a2 = 230 if active_layer == 2 else 75
    d.polygon([(cx - 32, 48), (cx + 32, 48), (cx + 58, 78), (cx - 58, 78)], fill=(c2[0], c2[1], c2[2], a2), outline=(c2[0], c2[1], c2[2], 255))
    # Layer 1 (base)
    c1 = C_EMERALD if active_layer == 1 else (100, 116, 139)
    a1 = 235 if active_layer == 1 else 75
    d.polygon([(cx - 62, 84), (cx + 62, 84), (cx + 88, 112), (cx - 88, 112)], fill=(c1[0], c1[1], c1[2], a1), outline=(c1[0], c1[1], c1[2], 255))
    return img.resize((w, h), RESAMPLE_LANCZOS)


class AssetBank:
    def __init__(self) -> None:
        self.bg = build_base_background()
        self.glows = {
            "emerald_lg": make_glow_sprite(240, C_EMERALD, 0.20),
            "sky_lg": make_glow_sprite(240, C_SKY, 0.20),
            "coral_lg": make_glow_sprite(240, C_CORAL, 0.20),
            "gold_lg": make_glow_sprite(210, C_GOLD, 0.18),
            "indigo_lg": make_glow_sprite(280, C_INDIGO, 0.18),
            "emerald_sm": make_glow_sprite(110, C_EMERALD, 0.26),
            "sky_sm": make_glow_sprite(110, C_SKY, 0.26),
            "coral_sm": make_glow_sprite(110, C_CORAL, 0.28),
        }
        self.icons: Dict[Tuple[str, Tuple[int, int, int], int], Image.Image] = {}
        self.mini_pyramids = {
            1: make_mini_pyramid(1),
            2: make_mini_pyramid(2),
            3: make_mini_pyramid(3),
        }

    def icon(self, name: str, color: Tuple[int, int, int], size: int = 34) -> Image.Image:
        key = (name, color, size)
        if key not in self.icons:
            self.icons[key] = _render_icon_2x(name, color, size)
        return self.icons[key]


def paste_icon(
    canvas: Image.Image,
    assets: AssetBank,
    name: str,
    color: Tuple[int, int, int],
    cx: float,
    cy: float,
    size: int = 34,
    alpha: float = 1.0,
) -> None:
    if alpha <= 0.02:
        return
    spr = assets.icon(name, color, size)
    if alpha < 0.99:
        r, g, b, a = spr.split()
        a = a.point(lambda p: int(p * alpha))
        spr = Image.merge("RGBA", (r, g, b, a))
    canvas.paste(spr, (int(round(cx - size * 0.5)), int(round(cy - size * 0.5))), spr)


# =============================================================================
# Reusable UI & Vector Drawing Primitives
# =============================================================================

def safe_rounded_rect(
    draw: ImageDraw.ImageDraw,
    box: Tuple[float, float, float, float],
    radius: float,
    fill: Optional[Tuple[int, int, int, int]] = None,
    outline: Optional[Tuple[int, int, int, int]] = None,
    width: int = 1,
) -> None:
    x0, y0, x1, y1 = box
    if x1 - x0 < 2.0 or y1 - y0 < 2.0:
        return
    r = max(0, int(min(radius, (x1 - x0) * 0.5, (y1 - y0) * 0.5)))
    draw.rounded_rectangle(
        [int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))],
        radius=r,
        fill=fill,
        outline=outline,
        width=width,
    )


def draw_card(
    draw: ImageDraw.ImageDraw,
    box: Tuple[float, float, float, float],
    accent: Optional[Tuple[int, int, int]] = None,
    alpha: float = 1.0,
    radius: float = 14.0,
    bg: Tuple[int, int, int] = CARD_BG,
    bg_alpha: float = 0.88,
    accent_bar_side: Optional[str] = None,
) -> None:
    if alpha <= 0.01:
        return
    x0, y0, x1, y1 = box
    border_col = accent if accent is not None else BORDER_SUBTLE
    border_a = 0.55 if accent is not None else 0.24
    safe_rounded_rect(
        draw,
        (x0, y0, x1, y1),
        radius=radius,
        fill=rgba(bg, bg_alpha * alpha),
        outline=rgba(border_col, border_a * alpha),
        width=1,
    )
    if accent is not None and accent_bar_side == "left":
        safe_rounded_rect(
            draw,
            (x0 + 1, y0 + 10, x0 + 6, y1 - 10),
            radius=3,
            fill=rgba(accent, 0.95 * alpha),
        )
    elif accent is not None and accent_bar_side == "top":
        safe_rounded_rect(
            draw,
            (x0 + 12, y0 + 1, x1 - 12, y0 + 5),
            radius=2,
            fill=rgba(accent, 0.95 * alpha),
        )


def draw_pill(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    color: Tuple[int, int, int],
    font_size: int = 15,
    alpha: float = 1.0,
    anchor: str = "center",
    bg_alpha: float = 0.18,
    pad_x: float = 14.0,
    pad_y: float = 6.0,
    bold: bool = True,
) -> Tuple[float, float, float, float]:
    fnt = get_font("bold" if bold else "reg", font_size)
    tw = text_width(fnt, text)
    th = text_height(fnt)
    w = tw + pad_x * 2.0
    h = th + pad_y * 2.0
    if anchor == "left":
        x0 = cx
    elif anchor == "right":
        x0 = cx - w
    else:
        x0 = cx - w * 0.5
    y0 = cy - h * 0.5
    box = (x0, y0, x0 + w, y0 + h)
    if alpha > 0.01:
        safe_rounded_rect(
            draw,
            box,
            radius=h * 0.5,
            fill=rgba(color, bg_alpha * alpha),
            outline=rgba(color, 0.65 * alpha),
            width=1,
        )
        draw_text_clean(draw, (x0 + w * 0.5, cy), text, fnt, color, alpha, anchor="mm")
    return box


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    color: Tuple[int, int, int],
    alpha: float = 1.0,
    width: int = 3,
    head_len: float = 11.0,
    head_w: float = 6.5,
    progress: float = 1.0,
) -> None:
    p = clamp01(progress)
    if alpha <= 0.01 or p <= 0.01:
        return
    x0, y0 = p0
    x1, y1 = lerp(x0, p1[0], p), lerp(y0, p1[1], p)
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 2.0:
        return
    ux, uy = dx / dist, dy / dist
    col = rgba(color, alpha)
    shaft_end_x = x1 - ux * min(head_len * 0.7, dist * 0.5)
    shaft_end_y = y1 - uy * min(head_len * 0.7, dist * 0.5)
    draw.line([(int(round(x0)), int(round(y0))), (int(round(shaft_end_x)), int(round(shaft_end_y)))], fill=col, width=width)
    if dist >= head_len * 0.6:
        px, py = -uy, ux
        tip = (x1, y1)
        left = (x1 - ux * head_len + px * head_w, y1 - uy * head_len + py * head_w)
        right = (x1 - ux * head_len - px * head_w, y1 - uy * head_len - py * head_w)
        draw.polygon([tip, left, right], fill=col)


def draw_wavy_underline(
    draw: ImageDraw.ImageDraw,
    x0: float,
    x1: float,
    y: float,
    color: Tuple[int, int, int],
    alpha: float = 1.0,
) -> None:
    if alpha <= 0.01 or x1 <= x0 + 4:
        return
    pts = []
    x = x0
    step = 4.0
    sign = 1.0
    while x <= x1:
        pts.append((x, y + sign * 2.0))
        sign = -sign
        x += step
    if len(pts) >= 2:
        draw.line(pts, fill=rgba(color, alpha), width=2)


def draw_stage_title(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    assets: AssetBank,
    title: str,
    subtitle: str,
    accent: Tuple[int, int, int],
    t_local: float,
    active_pyramid_layer: Optional[int] = None,
) -> None:
    a = ease_out_cubic(ramp(t_local, 0.0, 0.45))
    dy = (1.0 - a) * 10.0
    f_title = get_font("bold", 28)
    f_sub = get_font("reg", 15)
    # Left accent bar
    safe_rounded_rect(draw, (48, 86 + dy, 54, 134 + dy), radius=3, fill=rgba(accent, a))
    draw_text_clean(draw, (68, 84 + dy), title, f_title, TEXT_PRIMARY, a, shadow=True)
    draw_text_clean(draw, (68, 120 + dy), subtitle, f_sub, TEXT_SECONDARY, a * 0.92)
    if active_pyramid_layer is not None:
        mp = assets.mini_pyramids[active_pyramid_layer]
        if a < 0.99:
            r, g, b, ma = mp.split()
            ma = ma.point(lambda p: int(p * a))
            mp = Image.merge("RGBA", (r, g, b, ma))
        canvas.paste(mp, (1136, int(round(82 + dy))), mp)
        layer_labels = {1: "第 1 层 · 底座", 2: "第 2 层 · 中间层", 3: "第 3 层 · 尖端"}
        draw_text_clean(
            draw,
            (1184, 144 + dy),
            layer_labels[active_pyramid_layer],
            get_font("bold", 12),
            accent,
            a,
            anchor="mt",
        )


def draw_aa_pyramid(
    canvas: Image.Image,
    cx: float,
    top_y: float,
    total_w: float,
    total_h: float,
    p1: float,
    p2: float,
    p3: float,
    pulse_layer: Optional[int] = None,
    pulse_phase: float = 0.0,
    compact_labels: bool = False,
) -> None:
    """Draw a 2x-antialiased 3-tier Inverse Trust Pyramid onto canvas."""
    pad = 24
    bw = int(round(total_w + pad * 2))
    bh = int(round(total_h + pad * 2))
    ox = int(round(cx - bw * 0.5))
    oy = int(round(top_y - pad))

    # Render polygons at 2x resolution for crisp diagonal edges
    layer = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    lcx = bw
    gap = 14  # at 2x scale

    # Tier vertical bounds (2x coordinates)
    y_top = pad * 2
    h_tot = total_h * 2
    y3_0, y3_1 = y_top, y_top + h_tot * 0.27
    y2_0, y2_1 = y3_1 + gap, y_top + h_tot * 0.61
    y1_0, y1_1 = y2_1 + gap, y_top + h_tot

    def half_w(y_val: float) -> float:
        frac = clamp01((y_val - y_top) / max(1.0, h_tot))
        return frac * total_w  # at 2x, half width is frac * (total_w * 2 / 2)

    tiers = [
        (3, p3, y3_0, y3_1, C_CORAL, 0.26),
        (2, p2, y2_0, y2_1, C_SKY, 0.26),
        (1, p1, y1_0, y1_1, C_EMERALD, 0.30),
    ]

    for idx, prog, ya, yb, col, fill_a in tiers:
        if prog <= 0.01:
            continue
        e = ease_out_cubic(prog)
        shift_y = (1.0 - e) * 32.0
        glow_boost = 0.0
        if pulse_layer == idx:
            glow_boost = 0.14 * (0.5 + 0.5 * math.sin(pulse_phase * 4.0))
        hwa = half_w(ya)
        hwb = half_w(yb)
        pts = [
            (lcx - hwa, ya + shift_y),
            (lcx + hwa, ya + shift_y),
            (lcx + hwb, yb + shift_y),
            (lcx - hwb, yb + shift_y),
        ]
        if idx == 3:
            pts = [(lcx, ya + shift_y), (lcx + hwb, yb + shift_y), (lcx - hwb, yb + shift_y)]
        d.polygon(pts, fill=rgba(col, (fill_a + glow_boost) * e))
        # Crisp bright border
        line_col = rgba(col, (0.92 if pulse_layer != idx else 1.0) * e)
        lw = 6 if pulse_layer == idx else 4
        for i in range(len(pts)):
            d.line([pts[i], pts[(i + 1) % len(pts)]], fill=line_col, width=lw)

    down = layer.resize((bw, bh), RESAMPLE_BILINEAR)
    canvas.paste(down, (ox, oy), down)

    # Crisp text labels directly on 1x canvas (FreeType antialiased)
    draw = ImageDraw.Draw(canvas, "RGBA")
    f_b1 = get_font("bold", 17 if not compact_labels else 15)
    f_b2 = get_font("bold", 16 if not compact_labels else 14)
    f_b3 = get_font("bold", 13 if not compact_labels else 12)
    f_sub = get_font("reg", 13 if not compact_labels else 12)

    if p3 > 0.05:
        e3 = ease_out_cubic(p3)
        yc = top_y + total_h * 0.175 + (1.0 - e3) * 16.0
        draw_text_clean(draw, (cx, yc), "尖端 · 第 3 层", f_b3, TEXT_PRIMARY, e3, anchor="mm", shadow=True)
    if p2 > 0.05:
        e2 = ease_out_cubic(p2)
        yc = top_y + total_h * 0.45 + (1.0 - e2) * 16.0
        draw_text_clean(draw, (cx, yc - 10), "第 2 层 · 自动化验证", f_b2, TEXT_PRIMARY, e2, anchor="mm", shadow=True)
        draw_text_clean(draw, (cx, yc + 13), "Tests · Runtime Checks", f_sub, C_CYAN, e2 * 0.95, anchor="mm")
    if p1 > 0.05:
        e1 = ease_out_cubic(p1)
        yc = top_y + total_h * 0.81 + (1.0 - e1) * 16.0
        draw_text_clean(draw, (cx, yc - 12), "第 1 层 · 确定性结构约束（底座）", f_b1, TEXT_PRIMARY, e1, anchor="mm", shadow=True)
        draw_text_clean(draw, (cx, yc + 14), "Architecture · Strict Types · Static Lint", f_sub, C_MINT, e1 * 0.95, anchor="mm")


def draw_code_window(
    draw: ImageDraw.ImageDraw,
    box: Tuple[float, float, float, float],
    filename: str,
    badge_text: str,
    badge_color: Tuple[int, int, int],
    alpha: float = 1.0,
    border_accent: Optional[Tuple[int, int, int]] = None,
) -> Tuple[float, float]:
    """Draw sleek IDE code window and return (content_x, content_y)."""
    x0, y0, x1, y1 = box
    if alpha <= 0.01:
        return (x0 + 18, y0 + 46)
    bcol = border_accent if border_accent is not None else BORDER_SUBTLE
    ba = 0.55 if border_accent is not None else 0.25
    safe_rounded_rect(draw, box, radius=12, fill=rgba(CODE_BG, 0.95 * alpha), outline=rgba(bcol, ba * alpha), width=1)
    # Header strip
    safe_rounded_rect(draw, (x0 + 1, y0 + 1, x1 - 1, y0 + 34), radius=11, fill=rgba(CODE_HDR, 0.96 * alpha))
    draw.rectangle([int(x0 + 1), int(y0 + 22), int(x1 - 1), int(y0 + 34)], fill=rgba(CODE_HDR, 0.96 * alpha))
    draw.line([(x0 + 1, y0 + 34), (x1 - 1, y0 + 34)], fill=rgba(BORDER_SUBTLE, 0.20 * alpha), width=1)
    # Subtle window dots
    for i, dc in enumerate(((244, 63, 94), (245, 158, 11), (16, 185, 129))):
        cx = x0 + 18 + i * 16
        cy = y0 + 17
        draw.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=rgba(dc, 0.65 * alpha))
    draw_text_clean(draw, (x0 + 68, y0 + 17), filename, get_font("mono", 13), TEXT_SECONDARY, alpha, anchor="lm")
    if badge_text:
        draw_pill(draw, x1 - 12, y0 + 17, badge_text, badge_color, font_size=12, alpha=alpha, anchor="right", pad_x=10, pad_y=3)
    return (x0 + 18, y0 + 48)


# =============================================================================
# Scene Renderers (8 Cohesive Educational Chapters)
# =============================================================================

def render_scene_1(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """0.0 - 8.75s: Hook, Speaker & Talk Attribution, and the 1000+ PR/Month Flood."""
    paste_glow(canvas, assets.glows["indigo_lg"], 340, 210, 0.85)
    paste_glow(canvas, assets.glows["coral_lg"], 960, 440, 0.65 * ease_out_cubic(ramp(t_local, 3.2, 5.2)))
    paste_glow(canvas, assets.glows["sky_lg"], 280, 460, 0.60 * ease_out_cubic(ramp(t_local, 3.2, 5.0)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Title block gracefully shifts upward when PR Flood enters at t=3.2s
    shift_p = ease_in_out_cubic(ramp(t_local, 3.2, 4.3))
    title_top = lerp(175.0, 92.0, shift_p)

    # Conference pill
    a_badge = ease_out_cubic(ramp(t_local, 0.15, 0.65))
    draw_pill(draw, WIDTH * 0.5, title_top, "AI ENGINEER CODE SUMMIT 2026", C_SKY, font_size=14, alpha=a_badge)

    # Main Talk Quote
    a_title = ease_out_cubic(ramp(t_local, 0.45, 1.15))
    dy_t = (1.0 - a_title) * 18.0
    draw_text_clean(
        draw,
        (WIDTH * 0.5, title_top + 48 + dy_t),
        "“所有代码都是 Slop（除了我写的）”",
        get_font("bold", 44),
        TEXT_PRIMARY,
        a_title,
        anchor="mm",
        shadow=True,
    )
    a_en = ease_out_cubic(ramp(t_local, 0.85, 1.50))
    draw_text_clean(
        draw,
        (WIDTH * 0.5, title_top + 96),
        "All Code Is Slop (Except Mine)",
        get_font("mono", 20),
        C_GOLD,
        a_en * 0.92,
        anchor="mm",
    )

    # Speaker attribution bar
    a_spk = ease_out_cubic(ramp(t_local, 1.25, 1.95))
    spk_y = title_top + 144
    safe_rounded_rect(
        draw,
        (332, spk_y - 24, 948, spk_y + 24),
        radius=24,
        fill=rgba(CARD_BG, 0.86 * a_spk),
        outline=rgba(C_SKY, 0.40 * a_spk),
        width=1,
    )
    draw_text_clean(
        draw,
        (WIDTH * 0.5, spk_y),
        "Lauren Tan  ·  Principal Engineer @ SpaceX / xAI  ·  Grokbot",
        get_font("bold", 17),
        TEXT_PRIMARY,
        a_spk,
        anchor="mm",
    )

    # Second beat: 1,000+ AI PRs/month overwhelming manual human review
    a_flood = ease_out_cubic(ramp(t_local, 3.55, 4.45))
    if a_flood > 0.01:
        fy0, fy1 = 314.0 + (1.0 - a_flood) * 26.0, 574.0 + (1.0 - a_flood) * 26.0

        # Left card: AI PR Generator
        draw_card(draw, (58, fy0, 412, fy1), accent=C_SKY, alpha=a_flood, accent_bar_side="top")
        paste_icon(canvas, assets, "bot", C_SKY, 102, fy0 + 44, 34, a_flood)
        draw_text_clean(draw, (130, fy0 + 30), "AI Agent 规模化产出", get_font("bold", 18), TEXT_PRIMARY, a_flood)
        draw_text_clean(draw, (130, fy0 + 54), "Grokbot / 自动化编程代理", get_font("reg", 13), TEXT_SECONDARY, a_flood)

        pr_prog = ease_out_expo(ramp(t_local, 4.1, 7.6))
        pr_count = int(round(12 + pr_prog * 1488))
        draw_text_clean(
            draw,
            (235, fy0 + 132),
            f"{pr_count:,}+",
            get_font("bold", 54),
            C_CYAN,
            a_flood,
            anchor="mm",
            shadow=True,
        )
        draw_text_clean(draw, (235, fy0 + 178), "AI 自动提交的 PR / 月", get_font("bold", 16), TEXT_PRIMARY, a_flood, anchor="mm")
        draw_text_clean(draw, (235, fy0 + 206), "生成速度比人类快 100 倍", get_font("reg", 13), TEXT_SECONDARY, a_flood, anchor="mm")

        # Center stream: Flying PR Diff Cards
        stream_x0, stream_x1 = 428.0, 844.0
        for row in range(3):
            ry = fy0 + 42 + row * 72
            draw.line([(stream_x0, ry + 18), (stream_x1, ry + 18)], fill=rgba(C_SKY, 0.16 * a_flood), width=2)
            for k in range(3):
                speed = 0.55 + row * 0.11
                phase = ((t_local * speed) + k * 0.34 + row * 0.17) % 1.0
                px = lerp(stream_x0 + 10, stream_x1 - 118, phase)
                pa = a_flood * math.sin(phase * math.pi) ** 0.55
                pr_id = 1040 + row * 31 + k * 7 + int(t_local * 4)
                col = C_AMBER if (k + row) % 2 == 0 else C_SKY
                safe_rounded_rect(
                    draw,
                    (px, ry, px + 114, ry + 36),
                    radius=8,
                    fill=rgba(CARD_BG_DARK, 0.94 * pa),
                    outline=rgba(col, 0.72 * pa),
                    width=1,
                )
                draw_text_clean(draw, (px + 10, ry + 18), f"PR #{pr_id}", get_font("mono", 12), TEXT_PRIMARY, pa, anchor="lm")
                draw_text_clean(draw, (px + 104, ry + 18), "+420", get_font("mono", 11), C_MINT, pa, anchor="rm")

        # Right card: Manual Human Review Overload
        overload = ease_out_cubic(ramp(t_local, 4.4, 7.2))
        col_r = mix_rgb(C_AMBER, C_CORAL, overload)
        draw_card(draw, (862, fy0, 1222, fy1), accent=col_r, alpha=a_flood, accent_bar_side="top")
        paste_icon(canvas, assets, "warn", col_r, 906, fy0 + 44, 34, a_flood)
        draw_text_clean(draw, (934, fy0 + 30), "传统人工审查模式", get_font("bold", 18), TEXT_PRIMARY, a_flood)
        draw_text_clean(draw, (934, fy0 + 54), "靠人肉逐行盯防与口头提醒", get_font("reg", 13), TEXT_SECONDARY, a_flood)

        # Overload gauge bar
        gx0, gx1 = 892, 1192
        gy0, gy1 = fy0 + 102, fy0 + 126
        safe_rounded_rect(draw, (gx0, gy0, gx1, gy1), radius=10, fill=rgba((30, 41, 59), a_flood))
        fill_w = max(14.0, (gx1 - gx0) * (0.18 + 0.80 * overload))
        safe_rounded_rect(draw, (gx0, gy0, gx0 + fill_w, gy1), radius=10, fill=rgba(col_r, 0.92 * a_flood))
        pct = int(round(18 + 80 * overload))
        draw_text_clean(draw, (gx0, gy0 - 16), "审查负载 (Review Queue)", get_font("reg", 13), TEXT_SECONDARY, a_flood)
        draw_text_clean(draw, (gx1, gy0 - 16), f"{pct}% 过载", get_font("bold", 14), col_r, a_flood, anchor="rt")

        # Consequence bullet box
        safe_rounded_rect(
            draw,
            (892, fy0 + 148, 1192, fy0 + 226),
            radius=10,
            fill=rgba(C_CORAL, 0.12 * a_flood),
            outline=rgba(C_CORAL, 0.42 * a_flood),
            width=1,
        )
        draw_text_clean(draw, (910, fy0 + 162), "瓶颈不在“写代码”，而在“验质量”", get_font("bold", 15), C_ROSE, a_flood)
        draw_text_clean(draw, (910, fy0 + 190), "人工审查一旦疲劳，Slop 就会长驱直入", get_font("reg", 14), TEXT_PRIMARY, a_flood)


def render_scene_2(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """8.75 - 17.50s: Codebase is the Agent's Largest Input."""
    paste_glow(canvas, assets.glows["emerald_lg"], 270, 395, 0.72)
    paste_glow(canvas, assets.glows["sky_lg"], 620, 335, 0.75)
    paste_glow(canvas, assets.glows["coral_sm"], 990, 240, 0.65 * ease_out_cubic(ramp(t_local, 3.4, 4.6)))
    paste_glow(canvas, assets.glows["emerald_sm"], 990, 430, 0.70 * ease_out_cubic(ramp(t_local, 5.4, 6.6)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "认知反转：AI 写代码时，真正“读”的是什么？",
        "The Codebase Is the Agent's Largest Input · 代码库本身就是最大的上下文输入",
        C_SKY,
        t_local,
    )

    # Left Top: Small Prompt / AGENTS.md box
    a_p = ease_out_cubic(ramp(t_local, 0.35, 1.05))
    draw_card(draw, (56, 158, 456, 244), accent=C_AMBER, alpha=a_p, accent_bar_side="left")
    paste_icon(canvas, assets, "doc", C_AMBER, 94, 201, 30, a_p)
    draw_text_clean(draw, (124, 174), "Prompt / AGENTS.md 提示词", get_font("bold", 17), TEXT_PRIMARY, a_p)
    draw_text_clean(draw, (124, 202), "约 2 KB 口头规范 · 仅占输入上下文 < 1%", get_font("reg", 14), C_AMBER, a_p)

    # Left Bottom: MASSIVE Codebase Input block
    a_cb = ease_out_cubic(ramp(t_local, 0.95, 1.85))
    cb_box = (56, 266, 456, 522)
    draw_card(draw, cb_box, accent=C_EMERALD, alpha=a_cb, accent_bar_side="left")
    paste_icon(canvas, assets, "layers", C_EMERALD, 96, 306, 34, a_cb)
    draw_text_clean(draw, (128, 286), "整个既有代码库 (Codebase)", get_font("bold", 20), TEXT_PRIMARY, a_cb)
    draw_text_clean(draw, (128, 315), "500,000+ 行真实代码 · 占比 > 99%", get_font("bold", 14), C_MINT, a_cb)

    # 4 Mini internal codebase modules
    modules = [
        ("API 与抽象设计", "决定默认用法"),
        ("类型系统与契约", "定义合法边界"),
        ("历史代码先例", "AI 最直接的模板"),
        ("工具与静态规则", "实时反馈闭环"),
    ]
    for i, (m_title, m_sub) in enumerate(modules):
        col_i = i % 2
        row_i = i // 2
        mx0 = 78 + col_i * 184
        my0 = 354 + row_i * 76
        ma = ease_out_cubic(ramp(t_local, 1.35 + i * 0.22, 1.95 + i * 0.22))
        safe_rounded_rect(
            draw,
            (mx0, my0, mx0 + 172, my0 + 62),
            radius=9,
            fill=rgba(CARD_BG_DARK, 0.92 * ma),
            outline=rgba(C_EMERALD, 0.42 * ma),
            width=1,
        )
        draw_text_clean(draw, (mx0 + 12, my0 + 12), m_title, get_font("bold", 14), TEXT_PRIMARY, ma)
        draw_text_clean(draw, (mx0 + 12, my0 + 36), m_sub, get_font("reg", 12), TEXT_SECONDARY, ma)

    # Center: AI Agent Core
    a_ag = ease_out_cubic(ramp(t_local, 1.5, 2.3))
    ag_cx, ag_cy = 616.0, 340.0
    # Animated pulsing outer ring
    pulse = 0.5 + 0.5 * math.sin(t_local * 3.8)
    r_outer = 78.0 + pulse * 6.0
    draw.ellipse(
        [ag_cx - r_outer, ag_cy - r_outer, ag_cx + r_outer, ag_cy + r_outer],
        outline=rgba(C_SKY, (0.28 + 0.25 * pulse) * a_ag),
        width=2,
    )
    draw.ellipse(
        [ag_cx - 68, ag_cy - 68, ag_cx + 68, ag_cy + 68],
        fill=rgba(CARD_BG_DARK, 0.95 * a_ag),
        outline=rgba(C_SKY, 0.85 * a_ag),
        width=3,
    )
    paste_icon(canvas, assets, "bot", C_CYAN, ag_cx, ag_cy - 14, 42, a_ag)
    draw_text_clean(draw, (ag_cx, ag_cy + 26), "AI Agent", get_font("bold", 17), TEXT_PRIMARY, a_ag, anchor="mm")
    draw_text_clean(draw, (ag_cx, ag_cy + 46), "模仿上下文模式", get_font("reg", 12), C_SKY, a_ag, anchor="mm")

    # Input Data Rivers from Prompt (thin) and Codebase (thick & luminous!)
    p_flow = ease_out_cubic(ramp(t_local, 1.9, 2.7))
    draw_arrow(draw, (462, 202), (552, 296), C_AMBER, alpha=0.62 * p_flow, width=2, progress=p_flow)
    # Thick codebase river
    for offset in (-12, 0, 12):
        draw_arrow(draw, (462, 392 + offset), (544, 344 + offset * 0.45), C_EMERALD, alpha=0.78 * p_flow, width=4, progress=p_flow)
    # Moving glowing particles along codebase stream
    if p_flow > 0.5:
        for k in range(5):
            u = ((t_local * 0.95) + k * 0.2) % 1.0
            px = lerp(466, 540, u)
            py = lerp(392, 344, u) + math.sin(u * 6.0 + k) * 9.0
            draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=rgba(C_MINT, 0.95 * p_flow))

    # Right Side: Two Diverging Amplification Outcomes
    # Top: Messy Codebase -> Slop Amplification
    a_bad = ease_out_cubic(ramp(t_local, 3.2, 4.1))
    draw_arrow(draw, (686, 304), (766, 246), C_CORAL, alpha=0.90 * a_bad, width=3, progress=a_bad)
    draw_card(draw, (774, 158, 1224, 326), accent=C_CORAL, alpha=a_bad, accent_bar_side="left")
    paste_icon(canvas, assets, "cross", C_CORAL, 814, 198, 30, a_bad)
    draw_text_clean(draw, (842, 180), "若代码库留着“捷径与坏先例”", get_font("bold", 18), C_ROSE, a_bad)
    draw_text_clean(draw, (842, 208), "AI 把它当成标准答案，疯狂复制粘贴", get_font("reg", 14), TEXT_PRIMARY, a_bad)
    # Animated multiplying red "slop" blocks
    slop_n = int(lerp(2, 12, ease_out_cubic(ramp(t_local, 3.9, 6.2))))
    for i in range(slop_n):
        bx = 798 + (i % 6) * 66
        by = 246 + (i // 6) * 34
        safe_rounded_rect(draw, (bx, by, bx + 56, by + 24), radius=5, fill=rgba(C_CORAL, 0.25 * a_bad), outline=rgba(C_CORAL, 0.72 * a_bad))
        draw_text_clean(draw, (bx + 28, by + 12), "SLOP", get_font("mono", 10), C_ROSE, a_bad, anchor="mm")

    # Bottom: Constrained Codebase -> Clean Scale
    a_good = ease_out_cubic(ramp(t_local, 5.2, 6.1))
    draw_arrow(draw, (686, 374), (766, 434), C_EMERALD, alpha=0.90 * a_good, width=3, progress=a_good)
    draw_card(draw, (774, 354, 1224, 522), accent=C_EMERALD, alpha=a_good, accent_bar_side="left")
    paste_icon(canvas, assets, "check", C_EMERALD, 814, 394, 30, a_good)
    draw_text_clean(draw, (842, 376), "若代码库内建“清晰硬约束”", get_font("bold", 18), C_MINT, a_good)
    draw_text_clean(draw, (842, 404), "AI 顺着轨道自动产出高质量、可维护代码", get_font("reg", 14), TEXT_PRIMARY, a_good)
    good_n = int(lerp(1, 6, ease_out_cubic(ramp(t_local, 5.8, 7.6))))
    for i in range(good_n):
        bx = 798 + i * 66
        by = 450
        safe_rounded_rect(draw, (bx, by, bx + 56, by + 44), radius=6, fill=rgba(C_EMERALD, 0.22 * a_good), outline=rgba(C_EMERALD, 0.78 * a_good))
        draw_text_clean(draw, (bx + 28, by + 22), "CLEAN", get_font("mono", 10), C_MINT, a_good, anchor="mm")

    # Bottom Formula Takeaway Bar
    a_bar = ease_out_cubic(ramp(t_local, 2.5, 3.3))
    safe_rounded_rect(
        draw,
        (168, 540, 1112, 584),
        radius=10,
        fill=rgba(C_SKY, 0.12 * a_bar),
        outline=rgba(C_SKY, 0.45 * a_bar),
        width=1,
    )
    draw_text_clean(
        draw,
        (WIDTH * 0.5, 562),
        "核心洞察：治理好代码库的地基，比重写一百遍 Prompt 更有效",
        get_font("bold", 17),
        TEXT_PRIMARY,
        a_bar,
        anchor="mm",
    )


def render_scene_3(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """17.50 - 27.50s: Introducing the Inverse Trust Pyramid."""
    paste_glow(canvas, assets.glows["emerald_lg"], 420, 470, 0.80)
    paste_glow(canvas, assets.glows["sky_lg"], 420, 320, 0.55)
    paste_glow(canvas, assets.glows["coral_sm"], 420, 200, 0.65)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "核心模型：约束的“倒置信任金字塔”",
        "Inverse Trust Pyramid · 越往下，越不需要“相信 AI 会自觉”，而是靠机制锁死底线",
        C_EMERALD,
        t_local,
    )

    # Staggered build: Base (Layer 1) -> Middle (Layer 2) -> Tip (Layer 3)
    p1 = ramp(t_local, 0.55, 1.50)
    p2 = ramp(t_local, 1.45, 2.35)
    p3 = ramp(t_local, 2.30, 3.15)

    # Center-left Pyramid
    draw_aa_pyramid(
        canvas,
        cx=412.0,
        top_y=164.0,
        total_w=492.0,
        total_h=366.0,
        p1=p1,
        p2=p2,
        p3=p3,
        pulse_layer=1 if t_local > 5.0 else None,
        pulse_phase=t_local,
    )

    # Left Vertical Axis: Determinism & Trust Axis
    a_axis = ease_out_cubic(ramp(t_local, 3.2, 4.1))
    if a_axis > 0.01:
        draw_arrow(draw, (86, 184), (86, 514), C_EMERALD, alpha=0.90 * a_axis, width=4, progress=a_axis)
        draw_text_clean(draw, (86, 166), "依赖信任 ↑", get_font("bold", 14), C_ROSE, a_axis, anchor="mm")
        draw_text_clean(draw, (86, 534), "确定性 ↑", get_font("bold", 14), C_MINT, a_axis, anchor="mm")
        draw_text_clean(draw, (86, 554), "零信任依赖", get_font("reg", 12), TEXT_SECONDARY, a_axis, anchor="mm")

    # Animated Golden "Push Corrections Down" Arrow sweeping down right flank of pyramid
    p_push = ease_in_out_cubic(ramp(t_local, 4.3, 5.8))
    if p_push > 0.01:
        draw_arrow(draw, (526, 186), (694, 488), C_GOLD, alpha=0.95 * p_push, width=5, head_len=15, head_w=9, progress=p_push)
        # Moving spark along the push-down path
        u = (t_local * 0.65) % 1.0
        sx = lerp(526, 694, u)
        sy = lerp(186, 488, u)
        draw.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], fill=rgba(C_GOLD, 0.95 * p_push))
        a_lbl = ease_out_cubic(ramp(t_local, 4.8, 5.6))
        draw_pill(draw, 636, 306, "把纠错不断往下沉", C_GOLD, font_size=14, alpha=a_lbl, bg_alpha=0.22)

    # Right Side: 3 Aligned Tier Description Cards
    cards = [
        (
            156, 260, p3, C_CORAL, "doc",
            "第 3 层 · 最薄弱尖端（尽量最小化）",
            "AGENTS.md 提示词与人工审查：最容易遗忘与失效，应只留给真正微妙的判断。",
        ),
        (
            278, 390, p2, C_SKY, "code",
            "第 2 层 · 中间层（客观事实裁判）",
            "自动化测试、运行时检查与评估工具：不靠主观感觉，用执行结果验证对错。",
        ),
        (
            408, 530, p1, C_EMERALD, "shield",
            "第 1 层 · 最强底座（零信任硬约束）",
            "架构边界、API 设计、强类型与静态 Lint：从机械层面让错误根本写不出来。",
        ),
    ]
    for cy0, cy1, prog, col, icon_name, heading, desc in cards:
        a = ease_out_cubic(prog)
        if a <= 0.01:
            continue
        dx = (1.0 - a) * 26.0
        draw_card(draw, (746 + dx, cy0, 1226 + dx, cy1), accent=col, alpha=a, accent_bar_side="left")
        paste_icon(canvas, assets, icon_name, col, 784 + dx, (cy0 + cy1) * 0.5, 32, a)
        draw_text_clean(draw, (814 + dx, cy0 + 16), heading, get_font("bold", 16), col, a)
        draw_wrapped_text(
            draw, 814 + dx, cy0 + 44, desc, get_font("reg", 14), TEXT_PRIMARY, max_width=392, line_gap=5, alpha=a
        )

    # Accessible Real-World Analogy Pill at Bottom
    a_ana = ease_out_cubic(ramp(t_local, 6.2, 7.2))
    if a_ana > 0.01:
        safe_rounded_rect(
            draw,
            (172, 546, 1172, 586),
            radius=20,
            fill=rgba(C_GOLD, 0.14 * a_ana),
            outline=rgba(C_GOLD, 0.55 * a_ana),
            width=1,
        )
        draw_text_clean(
            draw,
            (672, 566),
            "通俗比喻：与其在路口贴满“请勿超速”的纸条，不如直接修好物理护栏与减速带",
            get_font("bold", 16),
            C_GOLD,
            a_ana,
            anchor="mm",
        )


def render_scene_4(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """27.50 - 41.25s: Layer 1 Deep Dive A — Dune Framework (useEffect Ban & Main/Renderer Boundary)."""
    paste_glow(canvas, assets.glows["emerald_lg"], 320, 470, 0.65)
    paste_glow(canvas, assets.glows["coral_sm"], 330, 290, 0.65 * ease_out_cubic(ramp(t_local, 3.4, 4.4)))
    paste_glow(canvas, assets.glows["emerald_lg"], 935, 390, 0.65 * ease_out_cubic(ramp(t_local, 6.6, 8.0)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "底座实战（一）：让坏模式在语法与架构层“写不出来”",
        "Deterministic Structural Constraints · 来自 SpaceX/xAI Dune 框架的真实工程案例",
        C_EMERALD,
        t_local,
        active_pyramid_layer=1,
    )

    # ================= LEFT CASE: Banning React useEffect =================
    a_left = ease_out_cubic(ramp(t_local, 0.35, 1.15))
    draw_card(draw, (48, 156, 616, 582), accent=C_EMERALD, alpha=a_left, accent_bar_side="top")
    draw_pill(draw, 68, 184, "案例 1 · Dune 框架", C_EMERALD, font_size=13, alpha=a_left, anchor="left")
    draw_text_clean(draw, (220, 184), "业务代码直接禁用 React useEffect", get_font("bold", 17), TEXT_PRIMARY, a_left, anchor="lm")

    # Code editor showing AI writing useEffect -> Blocked!
    cx, cy = draw_code_window(
        draw,
        (68, 212, 596, 384),
        "product/OrderSummary.tsx",
        "Dune Static Lint",
        C_CORAL if t_local >= 3.3 else C_SKY,
        alpha=a_left,
        border_accent=C_CORAL if t_local >= 3.3 else None,
    )

    # Typewriter reveal of code lines
    code_lines = [
        [("// AI 习惯性写下的副作用状态同步", TEXT_MUTED)],
        [("useEffect", C_SKY), ("(() => {", TEXT_PRIMARY)],
        [("  setTotal(", C_SKY), ("calcTotal", C_GOLD), ("(cart.items));", TEXT_PRIMARY)],
        [("}, [cart.items]); ", TEXT_PRIMARY), ("// 易埋下竞态与死循环隐患", TEXT_MUTED)],
    ]
    for i, spans in enumerate(code_lines):
        la = ease_out_cubic(ramp(t_local, 0.8 + i * 0.35, 1.3 + i * 0.35))
        draw_mixed_code_spans(draw, cx, cy + i * 26, spans, mono_size=15, alpha=la)

    # Red squiggly underline + Lint error bar + BLOCKED stamp
    a_err = ease_out_cubic(ramp(t_local, 3.1, 3.6))
    if a_err > 0.01:
        draw_wavy_underline(draw, cx, cx + 88, cy + 46, C_CORAL, a_err)
        safe_rounded_rect(
            draw,
            (76, 344, 588, 376),
            radius=6,
            fill=rgba(C_CORAL, 0.18 * a_err),
            outline=rgba(C_CORAL, 0.65 * a_err),
            width=1,
        )
        draw_text_clean(
            draw,
            (88, 360),
            "ERROR [dune/no-use-effect] 静态检查拦截：业务层禁止使用 useEffect",
            get_font("bold", 13),
            C_ROSE,
            a_err,
            anchor="lm",
        )
        # Crisp corner stamp with subtle pop
        s_pop = ease_out_back(ramp(t_local, 3.25, 3.75))
        sw = 128 * s_pop
        sh = 34 * s_pop
        safe_rounded_rect(
            draw,
            (516 - sw * 0.5, 286 - sh * 0.5, 516 + sw * 0.5, 286 + sh * 0.5),
            radius=6,
            fill=rgba(C_CORAL, 0.22 * a_err),
            outline=rgba(C_CORAL, 0.95 * a_err),
            width=2,
        )
        draw_text_clean(draw, (516, 286), "编译即拦截", get_font("bold", 15), C_ROSE, a_err, anchor="mm")

    # Clean deterministic replacement below
    a_rep = ease_out_cubic(ramp(t_local, 4.5, 5.4))
    if a_rep > 0.01:
        safe_rounded_rect(
            draw,
            (68, 404, 596, 502),
            radius=10,
            fill=rgba(C_EMERALD, 0.12 * a_rep),
            outline=rgba(C_EMERALD, 0.55 * a_rep),
            width=1,
        )
        paste_icon(canvas, assets, "check", C_EMERALD, 96, 434, 26, a_rep)
        draw_text_clean(draw, (118, 422), "强制落入“成功之坑”：显式衍生数据流", get_font("bold", 15), C_MINT, a_rep)
        draw_mixed_code_spans(
            draw,
            88,
            456,
            [("const ", C_PURPLE), ("total = ", TEXT_PRIMARY), ("calcTotal", C_GOLD), ("(cart.items); ", TEXT_PRIMARY), ("// 无副作用", C_MINT)],
            mono_size=15,
            alpha=a_rep,
        )
        draw_wrapped_text(
            draw,
            72,
            516,
            "为什么有效？把容易写错的高风险 API 直接移出工具箱，AI 和人类都不必靠“凭感觉避坑”。",
            get_font("reg", 14),
            TEXT_SECONDARY,
            max_width=524,
            line_gap=5,
            alpha=a_rep,
        )

    # ================= RIGHT CASE: Main vs Renderer Process Boundary =================
    a_right = ease_out_cubic(ramp(t_local, 6.4, 7.3))
    if a_right > 0.01:
        draw_card(draw, (644, 156, 1232, 582), accent=C_EMERALD, alpha=a_right, accent_bar_side="top")
        draw_pill(draw, 664, 184, "案例 2 · 进程隔离", C_SKY, font_size=13, alpha=a_right, anchor="left")
        draw_text_clean(draw, (812, 184), "强制主进程与渲染线程模块边界", get_font("bold", 17), TEXT_PRIMARY, a_right, anchor="lm")

        # Architecture diagram stage
        safe_rounded_rect(
            draw,
            (664, 212, 1212, 464),
            radius=12,
            fill=rgba(CODE_BG, 0.92 * a_right),
            outline=rgba(BORDER_SUBTLE, 0.25 * a_right),
            width=1,
        )

        # Left Process Box: Renderer Thread
        safe_rounded_rect(
            draw, (682, 238, 846, 442), radius=10,
            fill=rgba(C_SKY, 0.12 * a_right), outline=rgba(C_SKY, 0.65 * a_right), width=2,
        )
        draw_text_clean(draw, (764, 266), "Renderer", get_font("bold", 17), C_CYAN, a_right, anchor="mm")
        draw_text_clean(draw, (764, 290), "渲染线程 / UI", get_font("reg", 13), TEXT_SECONDARY, a_right, anchor="mm")
        safe_rounded_rect(draw, (698, 320, 830, 356), radius=6, fill=rgba(CARD_BG, 0.9 * a_right), outline=rgba(C_SKY, 0.35 * a_right))
        draw_text_clean(draw, (764, 338), "界面交互组件", get_font("reg", 13), TEXT_PRIMARY, a_right, anchor="mm")
        safe_rounded_rect(draw, (698, 372, 830, 412), radius=6, fill=rgba(CARD_BG, 0.9 * a_right), outline=rgba(C_EMERALD, 0.45 * a_right))
        draw_text_clean(draw, (764, 392), "IPC Client", get_font("mono", 13), C_MINT, a_right, anchor="mm")

        # Center Static Firewall Wall
        wall_x = 938
        safe_rounded_rect(
            draw, (wall_x - 8, 224, wall_x + 8, 362), radius=4,
            fill=rgba(C_CORAL, 0.35 * a_right), outline=rgba(C_CORAL, 0.90 * a_right), width=2,
        )
        safe_rounded_rect(
            draw, (wall_x - 8, 416, wall_x + 8, 452), radius=4,
            fill=rgba(C_CORAL, 0.35 * a_right), outline=rgba(C_CORAL, 0.90 * a_right), width=2,
        )
        # Dedicated Emerald IPC Gate in the wall
        safe_rounded_rect(
            draw, (wall_x - 14, 366, wall_x + 14, 412), radius=6,
            fill=rgba(C_EMERALD, 0.28 * a_right), outline=rgba(C_EMERALD, 0.95 * a_right), width=2,
        )
        draw_text_clean(draw, (wall_x, 220), "边界静态护栏", get_font("bold", 12), C_ROSE, a_right, anchor="mb")

        # Right Process Box: Main Process
        safe_rounded_rect(
            draw, (1030, 238, 1194, 442), radius=10,
            fill=rgba(C_EMERALD, 0.12 * a_right), outline=rgba(C_EMERALD, 0.65 * a_right), width=2,
        )
        draw_text_clean(draw, (1112, 266), "Main Process", get_font("bold", 16), C_MINT, a_right, anchor="mm")
        draw_text_clean(draw, (1112, 290), "主进程 / 系统权限", get_font("reg", 13), TEXT_SECONDARY, a_right, anchor="mm")
        safe_rounded_rect(draw, (1046, 320, 1178, 356), radius=6, fill=rgba(CARD_BG, 0.9 * a_right), outline=rgba(C_CORAL, 0.45 * a_right))
        draw_text_clean(draw, (1112, 338), "FS / DB 核心", get_font("mono", 12), TEXT_PRIMARY, a_right, anchor="mm")
        safe_rounded_rect(draw, (1046, 372, 1178, 412), radius=6, fill=rgba(CARD_BG, 0.9 * a_right), outline=rgba(C_EMERALD, 0.45 * a_right))
        draw_text_clean(draw, (1112, 392), "Typed IPC", get_font("mono", 13), C_MINT, a_right, anchor="mm")

        # Unauthorized Direct Import attempt -> Hits wall and bounces!
        p_atk = ramp(t_local, 7.6, 8.7)
        if p_atk > 0.01:
            ax_end = lerp(846, wall_x - 14, ease_out_cubic(p_atk))
            draw_arrow(draw, (846, 306), (ax_end, 306), C_CORAL, alpha=0.92 * a_right, width=3)
            draw_text_clean(draw, (890, 286), "import main/db", get_font("mono", 11), C_ROSE, a_right, anchor="mm")
            if p_atk >= 0.88:
                a_blk = ease_out_cubic(ramp(t_local, 8.6, 9.1))
                paste_icon(canvas, assets, "ban", C_CORAL, wall_x, 306, 28, a_blk)
                draw_pill(draw, 938, 256, "禁止越界直连", C_CORAL, font_size=12, alpha=a_blk, pad_x=10, pad_y=3)

        # Authorized Typed IPC Channel glides smoothly through gate!
        p_ipc = ease_out_cubic(ramp(t_local, 9.4, 10.6))
        if p_ipc > 0.01:
            draw_arrow(draw, (834, 390), (1042, 390), C_EMERALD, alpha=0.95 * a_right, width=4, progress=p_ipc)
            # Animated data packet gliding through gate
            u = ((t_local - 9.4) * 0.75) % 1.0
            px = lerp(842, 1034, u)
            draw.ellipse([px - 5, 390 - 5, px + 5, 390 + 5], fill=rgba(C_MINT, a_right))
            draw_pill(draw, 938, 434, "强类型 IPC 契约通过", C_EMERALD, font_size=12, alpha=p_ipc, pad_x=10, pad_y=3)

        # Bottom Explanation
        safe_rounded_rect(
            draw,
            (664, 482, 1212, 566),
            radius=10,
            fill=rgba(CARD_BG_DARK, 0.90 * a_right),
            outline=rgba(C_EMERALD, 0.40 * a_right),
            width=1,
        )
        draw_wrapped_text(
            draw,
            682,
            494,
            "结构化边界由依赖检查自动守护：哪怕 AI 每月改几千个文件，也无法偷偷打穿主进程与渲染层的安全隔离。",
            get_font("reg", 14),
            TEXT_PRIMARY,
            max_width=510,
            line_gap=6,
            alpha=a_right,
        )


def render_scene_5(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """41.25 - 50.00s: Layer 1 Deep Dive B — Banning 'Permission-Slip' Comments."""
    paste_glow(canvas, assets.glows["coral_lg"], 400, 310, 0.72 * ease_out_cubic(ramp(t_local, 1.4, 3.0)))
    paste_glow(canvas, assets.glows["emerald_lg"], 400, 495, 0.75 * ease_out_cubic(ramp(t_local, 4.6, 5.8)))
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "底座实战（二）：封杀“免死金牌式注释”",
        "Banning Permission-Slip Comments · 堵死用口头借口绕过规则的后门",
        C_EMERALD,
        t_local,
        active_pyramid_layer=1,
    )

    # Left Main Code Inspection Panel
    a_win = ease_out_cubic(ramp(t_local, 0.25, 0.95))
    flagged = t_local >= 2.9
    cx, cy = draw_code_window(
        draw,
        (52, 158, 780, 396),
        "src/payments/handleOrder.ts",
        "POLICY VIOLATION" if flagged else "Scanning PR #4819",
        C_CORAL if flagged else C_AMBER,
        alpha=a_win,
        border_accent=C_CORAL if flagged else C_AMBER,
    )

    # Highlight box behind lines 1-2 (the permission-slip comments!)
    a_hl = ease_out_cubic(ramp(t_local, 2.3, 2.95))
    if a_hl > 0.01:
        safe_rounded_rect(
            draw,
            (62, cy - 4, 770, cy + 56),
            radius=6,
            fill=rgba(C_CORAL, 0.20 * a_hl),
            outline=rgba(C_CORAL, 0.75 * a_hl),
            width=1,
        )

    c_comment = mix_rgb(TEXT_MUTED, C_ROSE, a_hl)
    lines_bad = [
        [("// eslint-disable-next-line @typescript-eslint/no-explicit-any", c_comment)],
        [("// Temporary hack: safe here because caller already validates", c_comment)],
        [("export function ", C_PURPLE), ("handleOrder", C_SKY), ("(raw: ", TEXT_PRIMARY), ("any", C_CORAL), (") {", TEXT_PRIMARY)],
        [("  return ", C_PURPLE), ("submitUnsafeOrder", C_GOLD), ("(raw);", TEXT_PRIMARY)],
        [("}", TEXT_PRIMARY)],
    ]
    for i, spans in enumerate(lines_bad):
        draw_mixed_code_spans(draw, cx, cy + i * 28, spans, mono_size=15, alpha=a_win)

    # Animated red laser scan line sweeping down lines 1-2
    if 1.1 <= t_local <= 3.1:
        scan_p = ease_in_out_cubic(ramp(t_local, 1.1, 2.9))
        scan_y = lerp(cy - 8, cy + 60, scan_p)
        draw.line([(62, scan_y), (770, scan_y)], fill=rgba(C_CORAL, 0.95), width=2)
        draw.rectangle([62, int(scan_y - 10), 770, int(scan_y)], fill=rgba(C_CORAL, 0.16))

    # Authoritative REJECTED stamp
    a_stamp = ease_out_cubic(ramp(t_local, 3.0, 3.5))
    if a_stamp > 0.01:
        pop = ease_out_back(ramp(t_local, 3.0, 3.55))
        sw, sh = 248 * pop, 38 * pop
        scx, scy = 636, 336
        safe_rounded_rect(
            draw,
            (scx - sw * 0.5, scy - sh * 0.5, scx + sw * 0.5, scy + sh * 0.5),
            radius=8,
            fill=rgba(C_CORAL, 0.22 * a_stamp),
            outline=rgba(C_CORAL, 0.96 * a_stamp),
            width=2,
        )
        draw_text_clean(draw, (scx, scy), "REJECTED · 严禁跳过检查", get_font("bold", 15), C_ROSE, a_stamp, anchor="mm")

    # Enforced Clean Refactor Box below (reveals at t=4.6s)
    a_fix = ease_out_cubic(ramp(t_local, 4.5, 5.4))
    if a_fix > 0.01:
        draw_arrow(draw, (416, 400), (416, 424), C_EMERALD, alpha=a_fix, width=3, progress=a_fix)
        fx, fy = draw_code_window(
            draw,
            (52, 428, 780, 582),
            "无豁免后门 -> 迫使 Agent 真正补齐严格类型契约",
            "STRICT PASS",
            C_EMERALD,
            alpha=a_fix,
            border_accent=C_EMERALD,
        )
        lines_good = [
            [("export function ", C_PURPLE), ("handleOrder", C_SKY), ("(raw: ", TEXT_PRIMARY), ("unknown", C_MINT), (") {", TEXT_PRIMARY)],
            [("  const ", C_PURPLE), ("order = ", TEXT_PRIMARY), ("OrderSchema.parse", C_GOLD), ("(raw); ", TEXT_PRIMARY), ("// 运行时+静态双保险", C_MINT)],
            [("  return ", C_PURPLE), ("submitVerifiedOrder", C_SKY), ("(order);", TEXT_PRIMARY)],
            [("}", TEXT_PRIMARY)],
        ]
        for i, spans in enumerate(lines_good):
            draw_mixed_code_spans(draw, fx, fy + i * 24, spans, mono_size=14, alpha=a_fix)

    # Right Side Insight Cards
    a_r1 = ease_out_cubic(ramp(t_local, 1.4, 2.2))
    draw_card(draw, (806, 158, 1230, 366), accent=C_CORAL, alpha=a_r1, accent_bar_side="left")
    paste_icon(canvas, assets, "warn", C_CORAL, 842, 194, 30, a_r1)
    draw_text_clean(draw, (868, 180), "什么是“免死金牌注释”？", get_font("bold", 18), C_ROSE, a_r1)
    bullets = [
        "AI 遇到报错时，极易选择省力的“绕路”",
        "用 eslint-disable / ts-ignore 关掉防线",
        "再写一句看似专业的注释说服人类审查者",
        "一旦合并进库，后续 AI 就会疯狂效仿！",
    ]
    for i, btxt in enumerate(bullets):
        ba = ease_out_cubic(ramp(t_local, 1.8 + i * 0.45, 2.4 + i * 0.45))
        by = 224 + i * 32
        draw.ellipse([832, by + 6, 840, by + 14], fill=rgba(C_ROSE, ba))
        draw_text_clean(draw, (852, by), btxt, get_font("reg", 15), TEXT_PRIMARY, ba)

    a_r2 = ease_out_cubic(ramp(t_local, 4.8, 5.7))
    draw_card(draw, (806, 386, 1230, 582), accent=C_EMERALD, alpha=a_r2, accent_bar_side="left")
    paste_icon(canvas, assets, "lock", C_EMERALD, 842, 424, 32, a_r2)
    draw_text_clean(draw, (868, 410), "通俗理解：绝不留“下不为例”", get_font("bold", 18), C_MINT, a_r2)
    draw_wrapped_text(
        draw,
        830,
        452,
        "规则如果允许用口头借口申请特批，很快就会名存实亡。从工具层彻底禁止随意豁免，才能逼着 AI 真正解决根因。",
        get_font("reg", 15),
        TEXT_PRIMARY,
        max_width=380,
        line_gap=7,
        alpha=a_r2,
    )


def render_scene_6(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """50.00 - 60.00s: Layer 2 — Automated Verification Loop as Objective Ground Truth."""
    in_pass2 = t_local >= 5.5
    paste_glow(canvas, assets.glows["sky_lg"], 620, 330, 0.82)
    paste_glow(canvas, assets.glows["emerald_lg"], 1080, 320, 0.72 * ease_out_cubic(ramp(t_local, 7.2, 8.4)))
    if 3.2 <= t_local <= 5.8:
        paste_glow(canvas, assets.glows["coral_sm"], 620, 336, 0.65 * math.sin(ramp(t_local, 3.2, 5.8) * math.pi))
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "中间层：自动化验证提供“客观事实裁判”",
        "Automated Verification & Tests · 用机器执行的客观真值驱动 AI 自主纠错",
        C_SKY,
        t_local,
        active_pyramid_layer=2,
    )

    a_all = ease_out_cubic(ramp(t_local, 0.25, 0.95))

    # Left Node: AI Agent
    agent_col = C_EMERALD if t_local >= 7.6 else (C_AMBER if 4.1 <= t_local < 6.0 else C_SKY)
    draw_card(draw, (52, 206, 286, 434), accent=agent_col, alpha=a_all, accent_bar_side="top")
    paste_icon(canvas, assets, "bot", agent_col, 169, 268, 46, a_all)
    draw_text_clean(draw, (169, 316), "AI Agent", get_font("bold", 20), TEXT_PRIMARY, a_all, anchor="mm")
    if t_local < 4.1:
        st_txt, st_sub = "第 1 轮 · 提交改动", "等待自动化裁判反馈"
    elif t_local < 6.0:
        st_txt, st_sub = "读取客观报错日志", "自动定位并修复缺陷"
    else:
        st_txt, st_sub = "第 2 轮 · 修复完成", "无需人类介入，自主闭环"
    draw_pill(draw, 169, 356, st_txt, agent_col, font_size=13, alpha=a_all)
    draw_text_clean(draw, (169, 396), st_sub, get_font("reg", 13), TEXT_SECONDARY, a_all, anchor="mm")

    # Arrow Agent -> Harness
    draw_arrow(draw, (292, 316), (344, 316), agent_col, alpha=0.90 * a_all, width=4, progress=a_all)

    # Center Verification Harness
    draw_card(draw, (352, 166, 892, 474), accent=C_SKY, alpha=a_all, accent_bar_side="top")
    draw_text_clean(draw, (376, 186), "自动化验证关卡 (Verification Harness)", get_font("bold", 18), TEXT_PRIMARY, a_all)
    iter_label = "Iteration #2" if in_pass2 else "Iteration #1"
    draw_pill(draw, 870, 196, iter_label, C_EMERALD if t_local >= 7.6 else C_SKY, font_size=12, alpha=a_all, anchor="right")

    # 3 Diagnostic Bars
    if not in_pass2:
        p_t1 = ease_out_cubic(ramp(t_local, 1.0, 2.1))
        p_t2 = ease_out_cubic(ramp(t_local, 1.8, 3.3)) * 0.72
        p_t3 = 0.0
        s1 = ("PASS", C_EMERALD) if p_t1 >= 0.99 else ("RUN", C_SKY)
        s2 = ("FAIL · 超时边界断言失败", C_CORAL) if t_local >= 3.25 else ("RUN", C_SKY)
        s3 = ("WAITING", TEXT_MUTED)
    else:
        p_t1 = ease_out_cubic(ramp(t_local, 5.7, 6.4))
        p_t2 = ease_out_cubic(ramp(t_local, 6.1, 7.1))
        p_t3 = ease_out_cubic(ramp(t_local, 6.6, 7.6))
        s1 = ("PASS", C_EMERALD) if p_t1 >= 0.99 else ("RUN", C_SKY)
        s2 = ("PASS · 边界已修复", C_EMERALD) if p_t2 >= 0.99 else ("RUN", C_SKY)
        s3 = ("PASS · 契约一致", C_EMERALD) if p_t3 >= 0.99 else ("RUN", C_SKY)

    rows = [
        ("1. 类型检查与静态不变量 (Typecheck & Static)", p_t1, s1[0], s1[1]),
        ("2. 单元与集成测试套件 (Unit & Integration Tests)", p_t2, s2[0], s2[1]),
        ("3. 运行时行为校验 (Runtime Invariants & Evals)", p_t3, s3[0], s3[1]),
    ]
    for idx, (label, prog, st_str, st_col) in enumerate(rows):
        ry = 232 + idx * 78
        safe_rounded_rect(
            draw,
            (374, ry, 870, ry + 64),
            radius=10,
            fill=rgba(CODE_BG, 0.92 * a_all),
            outline=rgba(st_col if prog > 0.05 else BORDER_SUBTLE, (0.55 if prog > 0.05 else 0.22) * a_all),
            width=1,
        )
        draw_text_clean(draw, (390, ry + 12), label, get_font("bold", 14), TEXT_PRIMARY, a_all)
        draw_text_clean(draw, (854, ry + 12), st_str, get_font("bold", 13), st_col, a_all, anchor="rt")
        # Progress track
        bx0, bx1, by0, by1 = 390, 854, ry + 40, ry + 52
        safe_rounded_rect(draw, (bx0, by0, bx1, by1), radius=6, fill=rgba((30, 41, 59), a_all))
        if prog > 0.01:
            fw = max(12.0, (bx1 - bx0) * prog)
            bar_c = C_CORAL if (not in_pass2 and idx == 1 and t_local >= 3.25) else (C_EMERALD if prog >= 0.99 else C_SKY)
            safe_rounded_rect(draw, (bx0, by0, bx0 + fw, by1), radius=6, fill=rgba(bar_c, 0.92 * a_all))

    # Autonomous Feedback Loop Arc below (lights up when Pass 1 fails!)
    a_fb = ease_out_cubic(ramp(t_local, 3.5, 4.3)) * (1.0 - 0.55 * ease_out_cubic(ramp(t_local, 6.2, 7.2)))
    if a_fb > 0.01:
        fb_col = C_CORAL if t_local < 5.5 else C_SKY
        draw.line([(622, 476), (622, 504), (169, 504), (169, 444)], fill=rgba(fb_col, 0.90 * a_fb), width=3)
        draw_arrow(draw, (169, 464), (169, 438), fb_col, alpha=0.95 * a_fb, width=3)
        draw_pill(draw, 396, 504, "客观失败堆栈自动回传 -> AI 自我修复", fb_col, font_size=13, alpha=a_fb, bg_alpha=0.20)

    # Right Node: Merge / Human Review Gate
    all_pass = ease_out_cubic(ramp(t_local, 7.6, 8.3))
    gate_col = mix_rgb(TEXT_MUTED, C_EMERALD, all_pass)
    draw_arrow(draw, (898, 316), (950, 316), gate_col, alpha=(0.35 + 0.65 * all_pass) * a_all, width=4)
    draw_card(draw, (958, 206, 1228, 434), accent=gate_col, alpha=a_all, accent_bar_side="top")
    paste_icon(canvas, assets, "shield" if all_pass > 0.4 else "lock", gate_col, 1093, 270, 46, a_all)
    draw_text_clean(draw, (1093, 318), "验证通过 · 可进入终审" if all_pass > 0.4 else "合并门禁 · 等待验证", get_font("bold", 17), TEXT_PRIMARY, a_all, anchor="mm")
    draw_pill(
        draw,
        1093,
        358,
        "GROUND TRUTH PASS" if all_pass > 0.4 else "LOCKED",
        gate_col,
        font_size=12,
        alpha=a_all,
    )
    draw_text_clean(
        draw,
        (1093, 396),
        "低级 bug 已在门前拦截" if all_pass > 0.4 else "未跑通测试禁止打扰人类",
        get_font("reg", 13),
        TEXT_SECONDARY,
        a_all,
        anchor="mm",
    )

    # Bottom Summary Strip
    a_bot = ease_out_cubic(ramp(t_local, 1.5, 2.4))
    safe_rounded_rect(
        draw,
        (138, 536, 1142, 582),
        radius=10,
        fill=rgba(C_SKY, 0.12 * a_bot),
        outline=rgba(C_SKY, 0.45 * a_bot),
        width=1,
    )
    draw_text_clean(
        draw,
        (WIDTH * 0.5, 559),
        "核心原则：不轻信 AI 口头宣称“已经修好了”，一切交由可复现的客观验证裁决",
        get_font("bold", 16),
        TEXT_PRIMARY,
        a_bot,
        anchor="mm",
    )


def render_scene_7(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """60.00 - 67.50s: Layer 3 — Minimizing Prose & Reserving Humans for Genuine Nuance."""
    paste_glow(canvas, assets.glows["coral_sm"], 315, 260, 0.65)
    paste_glow(canvas, assets.glows["gold_lg"], 925, 360, 0.70)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "尖端层：刻意做薄文本提示，聚焦真正的微妙权衡",
        "Prose (AGENTS.md) & Human Review · 最脆弱的一层，必须主动瘦身",
        C_CORAL,
        t_local,
        active_pyramid_layer=3,
    )

    a_l = ease_out_cubic(ramp(t_local, 0.25, 0.95))

    # Left Panel: Bloated AGENTS.md Distilling Downward
    draw_card(draw, (52, 158, 592, 580), accent=C_CORAL, alpha=a_l, accent_bar_side="top")
    paste_icon(canvas, assets, "doc", C_CORAL, 92, 198, 30, a_l)
    draw_text_clean(draw, (120, 182), "AGENTS.md / Prompt 提示词瘦身", get_font("bold", 18), TEXT_PRIMARY, a_l)
    draw_text_clean(draw, (120, 208), "文档越长，AI 越容易漏读；能工具化的规则一律下沉", get_font("reg", 13), TEXT_SECONDARY, a_l)

    # Rules dropping down out of prose into Layer 1 & Layer 2!
    prose_rules = [
        ("“请不要在业务代码里写 useEffect”", "-> 沉入第 1 层 Lint", C_EMERALD, 1.3),
        ("“千万别从渲染层直接 import 主进程”", "-> 沉入第 1 层边界", C_EMERALD, 2.0),
        ("“不要写 eslint-disable 注释绕过”", "-> 沉入第 1 层策略", C_EMERALD, 2.7),
        ("“提交前请务必确认超时边界不会挂”", "-> 沉入第 2 层测试", C_SKY, 3.4),
    ]
    for i, (rtxt, dest, dcol, t_drop) in enumerate(prose_rules):
        ry = 246 + i * 48
        dp = ease_in_out_cubic(ramp(t_local, t_drop, t_drop + 1.0))
        # Fades out of prose list as it crystallizes downward
        fade_out = 1.0 - 0.72 * dp
        safe_rounded_rect(
            draw,
            (74, ry, 570, ry + 38),
            radius=8,
            fill=rgba(CODE_BG, 0.90 * a_l * fade_out),
            outline=rgba(mix_rgb(C_CORAL, dcol, dp), 0.55 * a_l),
            width=1,
        )
        draw_text_clean(draw, (90, ry + 19), rtxt, get_font("reg", 14), TEXT_PRIMARY if dp < 0.5 else TEXT_MUTED, a_l * fade_out, anchor="lm")
        if dp > 0.15:
            # Strikethrough line
            draw.line([(88, ry + 19), (366, ry + 19)], fill=rgba(C_CORAL, 0.75 * dp), width=2)
            draw_pill(draw, 560, ry + 19, dest, dcol, font_size=12, alpha=dp, anchor="right", pad_x=10, pad_y=3)

    # Bottom receiving foundation pills
    a_recv = ease_out_cubic(ramp(t_local, 2.2, 3.2))
    draw_arrow(draw, (206, 444), (206, 480), C_EMERALD, alpha=a_recv, width=3, progress=a_recv)
    draw_arrow(draw, (438, 444), (438, 480), C_SKY, alpha=a_recv, width=3, progress=a_recv)
    safe_rounded_rect(
        draw, (74, 488, 336, 560), radius=10,
        fill=rgba(C_EMERALD, 0.16 * a_recv), outline=rgba(C_EMERALD, 0.72 * a_recv), width=1,
    )
    draw_text_clean(draw, (205, 512), "第 1 层 · 静态硬约束", get_font("bold", 15), C_MINT, a_recv, anchor="mm")
    draw_text_clean(draw, (205, 538), "机械执行 · 永不遗忘", get_font("reg", 13), TEXT_PRIMARY, a_recv, anchor="mm")

    safe_rounded_rect(
        draw, (356, 488, 570, 560), radius=10,
        fill=rgba(C_SKY, 0.16 * a_recv), outline=rgba(C_SKY, 0.72 * a_recv), width=1,
    )
    draw_text_clean(draw, (463, 512), "第 2 层 · 自动测试", get_font("bold", 15), C_CYAN, a_recv, anchor="mm")
    draw_text_clean(draw, (463, 538), "客观校验 · 自动返工", get_font("reg", 13), TEXT_PRIMARY, a_recv, anchor="mm")

    # Right Panel: What Belongs to Humans — Genuine Nuance
    a_r = ease_out_cubic(ramp(t_local, 1.8, 2.7))
    draw_card(draw, (624, 158, 1228, 580), accent=C_GOLD, alpha=a_r, accent_bar_side="top")
    draw_text_clean(draw, (652, 182), "人类审查真正不可替代的 3 件事", get_font("bold", 20), C_GOLD, a_r)
    draw_text_clean(draw, (652, 212), "Reserved for Genuine Nuance · 把精力留给机器无法代劳的高维判断", get_font("reg", 13), TEXT_SECONDARY, a_r)

    nuances = [
        ("compass", C_GOLD, "1. 产品方向与用户价值", "这个功能本身该不该做？是否真正改善了用户体验？"),
        ("layers", C_SKY, "2. 系统架构演进与边界", "模块拆分是否合理？长期复杂度是否处于可控范围？"),
        ("scale", C_EMERALD, "3. 安全风险与工程品味", "关键权衡、权限边界、可靠性与面向未来的可维护性。"),
    ]
    for i, (ic, col, title, desc) in enumerate(nuances):
        na = ease_out_cubic(ramp(t_local, 2.5 + i * 0.75, 3.3 + i * 0.75))
        if na <= 0.01:
            continue
        dy = (1.0 - na) * 16.0
        ny0 = 250 + i * 106 + dy
        safe_rounded_rect(
            draw,
            (650, ny0, 1202, ny0 + 90),
            radius=12,
            fill=rgba(CARD_BG_DARK, 0.92 * na),
            outline=rgba(col, 0.55 * na),
            width=1,
        )
        paste_icon(canvas, assets, ic, col, 694, ny0 + 45, 36, na)
        draw_text_clean(draw, (732, ny0 + 18), title, get_font("bold", 17), TEXT_PRIMARY, na)
        draw_wrapped_text(draw, 732, ny0 + 46, desc, get_font("reg", 14), TEXT_SECONDARY, max_width=450, line_gap=4, alpha=na)


def render_scene_8(canvas: Image.Image, t_local: float, assets: AssetBank) -> None:
    """67.50 - 75.00s: Synthesis, Three Takeaways, and Clean Outro."""
    paste_glow(canvas, assets.glows["emerald_lg"], 300, 440, 0.85)
    paste_glow(canvas, assets.glows["sky_lg"], 300, 300, 0.55)
    paste_glow(canvas, assets.glows["gold_lg"], 900, 340, 0.60)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw_stage_title(
        canvas,
        draw,
        assets,
        "总结：AI 时代规模化工程的三条铁律",
        "Scaling to Thousands of AI PRs / Month · 从“人肉把关”升级为“系统护栏”",
        C_GOLD,
        t_local,
    )

    # Left: Harmonized Full Inverse Trust Pyramid
    p_pyr = ramp(t_local, 0.2, 1.1)
    draw_aa_pyramid(
        canvas,
        cx=298.0,
        top_y=174.0,
        total_w=432.0,
        total_h=338.0,
        p1=p_pyr,
        p2=p_pyr,
        p3=p_pyr,
        pulse_layer=1,
        pulse_phase=t_local,
        compact_labels=True,
    )
    a_sub = ease_out_cubic(p_pyr)
    draw_text_clean(draw, (298, 528), "倒置信任金字塔 · 越往下越稳固", get_font("bold", 15), C_MINT, a_sub, anchor="mm")

    # Right: Three Core Takeaway Cards
    takeaways = [
        ("01", C_GOLD, "代码库本身就是最大的提示词", "AI 会成倍放大库里的既有习惯；先治理架构与代码示范，再追求生成速度。"),
        ("02", C_EMERALD, "把每一条纠错推向金字塔底层", "能靠 API 设计、强类型和静态 Lint 锁死的规则，绝不留在文档里碰运气。"),
        ("03", C_SKY, "机器守住底线，人类专注高维判断", "自动化测试充当客观裁判，把宝贵的人类精力解放给产品、品味与关键权衡。"),
    ]
    for i, (num, col, heading, desc) in enumerate(takeaways):
        ka = ease_out_cubic(ramp(t_local, 0.45 + i * 0.95, 1.25 + i * 0.95))
        if ka <= 0.01:
            continue
        dx = (1.0 - ka) * 24.0
        ky0 = 166 + i * 118
        draw_card(draw, (568 + dx, ky0, 1228 + dx, ky0 + 102), accent=col, alpha=ka, accent_bar_side="left")
        safe_rounded_rect(
            draw, (592 + dx, ky0 + 26, 642 + dx, ky0 + 76), radius=12,
            fill=rgba(col, 0.18 * ka), outline=rgba(col, 0.78 * ka), width=1,
        )
        draw_text_clean(draw, (617 + dx, ky0 + 51), num, get_font("bold", 20), col, ka, anchor="mm")
        draw_text_clean(draw, (662 + dx, ky0 + 18), heading, get_font("bold", 19), TEXT_PRIMARY, ka)
        draw_wrapped_text(draw, 662 + dx, ky0 + 48, desc, get_font("reg", 14), TEXT_SECONDARY, max_width=544, line_gap=5, alpha=ka)

    # Reference Footer Strip
    a_ref = ease_out_cubic(ramp(t_local, 2.6, 3.6))
    safe_rounded_rect(
        draw,
        (94, 548, 1186, 586),
        radius=10,
        fill=rgba(CARD_BG_DARK, 0.88 * a_ref),
        outline=rgba(BORDER_SUBTLE, 0.28 * a_ref),
        width=1,
    )
    draw_text_clean(
        draw,
        (WIDTH * 0.5, 567),
        "Reference: Lauren Tan (SpaceX / xAI · Grokbot) — \"All Code Is Slop (Except Mine)\" · AI Engineer Code Summit 2026",
        get_font("mono", 13),
        TEXT_SECONDARY,
        a_ref,
        anchor="mm",
    )


SCENE_RENDERERS = [
    render_scene_1,
    render_scene_2,
    render_scene_3,
    render_scene_4,
    render_scene_5,
    render_scene_6,
    render_scene_7,
    render_scene_8,
]


# =============================================================================
# Persistent Chrome: Top Editorial Header, Bottom Subtitles, Timeline Bar
# =============================================================================

def draw_global_chrome(canvas: Image.Image, t: float, scene_idx: int) -> None:
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Top sleek header bar (y: 0..64)
    draw.rectangle([0, 0, WIDTH, 64], fill=(8, 12, 23, 215))
    draw.line([(0, 64), (WIDTH, 64)], fill=(148, 163, 184, 38), width=1)

    _, _, num_str, ch_title = SCENES[scene_idx]
    draw_pill(draw, 48, 32, f"CH {num_str} / 08", C_SKY, font_size=13, alpha=0.95, anchor="left", pad_x=11, pad_y=4)
    draw_text_clean(draw, (148, 32), ch_title, get_font("bold", 16), TEXT_PRIMARY, 0.95, anchor="lm")

    # Right header: Talk identifier & chapter dots
    draw_text_clean(
        draw,
        (WIDTH - 196, 32),
        "AI 工程科普 · All Code Is Slop",
        get_font("reg", 13),
        TEXT_SECONDARY,
        0.88,
        anchor="rm",
    )
    for i in range(len(SCENES)):
        dx = WIDTH - 166 + i * 16
        active = i == scene_idx
        done = i < scene_idx
        col = C_EMERALD if active else (C_SKY if done else TEXT_MUTED)
        r = 5 if active else 3
        draw.ellipse([dx - r, 32 - r, dx + r, 32 + r], fill=rgba(col, 0.95 if active else 0.65))

    # Bottom Subtitle Bar (y: 610..698)
    active_sub: Optional[Tuple[str, float]] = None
    for s0, s1, txt in SUBTITLES:
        if s0 <= t <= s1:
            fade_in = ease_out_cubic(ramp(t, s0, s0 + 0.18))
            fade_out = 1.0 - ease_out_cubic(ramp(t, s1 - 0.18, s1))
            active_sub = (txt, min(fade_in, fade_out))
            break

    if active_sub is not None:
        sub_text, sa = active_sub
        if sa > 0.02:
            f_sub = get_font("bold", 24)
            lines = wrap_text(sub_text, f_sub, max_width=1120.0)
            line_h = text_height(f_sub) + 8.0
            max_lw = max(text_width(f_sub, ln) for ln in lines)
            box_w = min(1184.0, max_lw + 52.0)
            box_h = len(lines) * line_h + 18.0
            cy = 656.0
            x0 = (WIDTH - box_w) * 0.5
            y0 = cy - box_h * 0.5
            safe_rounded_rect(
                draw,
                (x0, y0, x0 + box_w, y0 + box_h),
                radius=14,
                fill=rgba((6, 10, 20), 0.86 * sa),
                outline=rgba(BORDER_SUBTLE, 0.24 * sa),
                width=1,
            )
            start_y = cy - (len(lines) * line_h - 8.0) * 0.5
            for idx, ln in enumerate(lines):
                draw_text_clean(
                    draw,
                    (WIDTH * 0.5, start_y + idx * line_h),
                    ln,
                    f_sub,
                    TEXT_PRIMARY,
                    sa,
                    anchor="mt",
                    shadow=True,
                )

    # Bottom thin global timeline progress strip
    prog = clamp01(t / DURATION)
    draw.rectangle([0, HEIGHT - 5, WIDTH, HEIGHT], fill=(15, 23, 42, 230))
    pw = int(round(WIDTH * prog))
    if pw > 0:
        draw.rectangle([0, HEIGHT - 5, pw, HEIGHT], fill=rgba(C_EMERALD, 0.92))
        draw.rectangle([max(0, pw - 10), HEIGHT - 5, pw, HEIGHT], fill=rgba(C_MINT, 1.0))
    # Chapter tick markers along bottom progress bar
    for s_start, _, _, _ in SCENES[1:]:
        tx = int(round((s_start / DURATION) * WIDTH))
        draw.line([(tx, HEIGHT - 5), (tx, HEIGHT)], fill=(9, 14, 26, 220), width=2)


def render_frame(frame_idx: int, assets: AssetBank) -> Image.Image:
    t = frame_idx / float(FPS)

    # Determine active scene index
    scene_idx = len(SCENES) - 1
    for i, (s0, s1, _, _) in enumerate(SCENES):
        if s0 <= t < s1:
            scene_idx = i
            break

    s0, s1, _, _ = SCENES[scene_idx]
    t_local = t - s0

    # Render active scene
    canvas = assets.bg.copy()
    SCENE_RENDERERS[scene_idx](canvas, t_local, assets)

    # Smooth crossfade during the final TRANSITION_DUR of a scene (except the last)
    if scene_idx < len(SCENES) - 1 and (s1 - t) < TRANSITION_DUR:
        blend_t = smoothstep(1.0 - (s1 - t) / TRANSITION_DUR)
        next_canvas = assets.bg.copy()
        SCENE_RENDERERS[scene_idx + 1](next_canvas, 0.0, assets)
        canvas = Image.blend(canvas, next_canvas, blend_t)
        display_idx = scene_idx + 1 if blend_t >= 0.5 else scene_idx
    else:
        display_idx = scene_idx

    # Draw persistent top header, subtitles, and timeline progress
    draw_global_chrome(canvas, t, display_idx)

    # Subtle opening fade-in (0.0 -> 0.45s) and closing fade-out (74.1 -> 75.0s)
    if t < 0.45:
        dark = Image.new("RGB", (WIDTH, HEIGHT), (6, 9, 18))
        canvas = Image.blend(dark, canvas, smoothstep(t / 0.45))
    elif t > DURATION - 0.9:
        dark = Image.new("RGB", (WIDTH, HEIGHT), (6, 9, 18))
        canvas = Image.blend(canvas, dark, smoothstep((t - (DURATION - 0.9)) / 0.9))

    return canvas


# =============================================================================
# Procedural Stereo Soundtrack & Synchronized SFX (NumPy)
# =============================================================================

def _midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _add_stereo(buf: np.ndarray, start_sec: float, sig_l: np.ndarray, sig_r: np.ndarray) -> None:
    """Safely mix a stereo clip into the master buffer with full bounds clamping."""
    n_total = buf.shape[0]
    n_sig = sig_l.shape[0]
    i0 = int(round(start_sec * SAMPLE_RATE))
    i1 = i0 + n_sig
    if i1 <= 0 or i0 >= n_total:
        return
    src0 = max(0, -i0)
    dst0 = max(0, i0)
    dst1 = min(n_total, i1)
    src1 = src0 + (dst1 - dst0)
    if dst1 > dst0:
        buf[dst0:dst1, 0] += sig_l[src0:src1]
        buf[dst0:dst1, 1] += sig_r[src0:src1]


def _synth_pad_chord(midis: Sequence[int], dur: float, gain: float) -> Tuple[np.ndarray, np.ndarray]:
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    # Smooth slow attack & gentle release envelope
    att = np.clip(t / 0.65, 0.0, 1.0)
    rel = np.clip((dur - t) / 0.75, 0.0, 1.0)
    env = (att * att) * (rel * rel)

    l_mix = np.zeros(n, dtype=np.float64)
    r_mix = np.zeros(n, dtype=np.float64)
    for idx, m in enumerate(midis):
        f = _midi_to_hz(m)
        det = 0.35 + 0.08 * idx  # subtle stereo chorus width
        l_mix += np.sin(2.0 * np.pi * (f - det) * t) + 0.16 * np.sin(2.0 * np.pi * (f * 2.0 - det) * t)
        r_mix += np.sin(2.0 * np.pi * (f + det) * t) + 0.16 * np.sin(2.0 * np.pi * (f * 2.0 + det) * t)
    scale = gain / max(1.0, math.sqrt(len(midis)))
    return l_mix * env * scale, r_mix * env * scale


def _synth_marimba_note(midi: float, dur: float, gain: float, pan: float = 0.0) -> Tuple[np.ndarray, np.ndarray]:
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    f = _midi_to_hz(midi)
    att = np.clip(t / 0.008, 0.0, 1.0)
    env1 = np.exp(-t * 5.8) * att
    env2 = np.exp(-t * 14.0) * att
    sig = (np.sin(2.0 * np.pi * f * t) * env1 + 0.28 * np.sin(2.0 * np.pi * (f * 2.0) * t) * env2) * gain
    gl = math.sqrt(0.5 * (1.0 - pan))
    gr = math.sqrt(0.5 * (1.0 + pan))
    return sig * gl, sig * gr


def _synth_sub_bass(midi: float, dur: float, gain: float) -> Tuple[np.ndarray, np.ndarray]:
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    f = _midi_to_hz(midi)
    env = np.clip(t / 0.04, 0.0, 1.0) * np.exp(-t * 2.4) * np.clip((dur - t) / 0.08, 0.0, 1.0)
    sig = (np.sin(2.0 * np.pi * f * t) + 0.18 * np.sin(2.0 * np.pi * (f * 2.0) * t)) * env * gain
    return sig, sig


def _synth_soft_kick(gain: float) -> Tuple[np.ndarray, np.ndarray]:
    dur = 0.16
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    freq = 46.0 + 68.0 * np.exp(-t * 36.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    env = np.clip(t / 0.004, 0.0, 1.0) * np.exp(-t * 20.0)
    sig = np.sin(phase) * env * gain
    return sig, sig


def _synth_whoosh(rng: np.random.Generator, dur: float = 0.42, gain: float = 0.08) -> Tuple[np.ndarray, np.ndarray]:
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    noise = rng.standard_normal(n)
    # Simple moving-average low-pass smoothing for airy silk texture
    kernel = np.ones(18, dtype=np.float64) / 18.0
    smooth = np.convolve(noise, kernel, mode="same")
    env = np.sin(np.pi * (t / dur)) ** 1.6
    # Subtle L->R stereo sweep
    pan = np.linspace(-0.45, 0.45, n)
    sig = smooth * env * gain
    return sig * np.sqrt(0.5 * (1.0 - pan)), sig * np.sqrt(0.5 * (1.0 + pan))


def _synth_block_sfx(gain: float = 0.15) -> Tuple[np.ndarray, np.ndarray]:
    """Authoritative muted double-thud for lint/boundary interception."""
    dur = 0.28
    n = int(round(dur * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    # Two short descending muted tones
    e1 = np.exp(-t * 28.0) * np.clip(t / 0.004, 0.0, 1.0)
    t2 = np.maximum(0.0, t - 0.095)
    e2 = (t >= 0.095) * np.exp(-t2 * 22.0) * np.clip(t2 / 0.004, 0.0, 1.0)
    s1 = np.sin(2.0 * np.pi * 220.0 * t) * e1 + 0.35 * np.sin(2.0 * np.pi * 165.0 * t) * e1
    s2 = np.sin(2.0 * np.pi * 155.0 * t2) * e2 + 0.35 * np.sin(2.0 * np.pi * 116.0 * t2) * e2
    sig = (s1 * 0.8 + s2) * gain
    return sig, sig


def _synth_chime_sfx(midis: Sequence[int], gain: float = 0.12) -> Tuple[np.ndarray, np.ndarray]:
    """Bright harmonic verification pass chime."""
    dur = 0.85
    n = int(round(dur * SAMPLE_RATE))
    l_out = np.zeros(n, dtype=np.float64)
    r_out = np.zeros(n, dtype=np.float64)
    for i, m in enumerate(midis):
        off = int(round(i * 0.075 * SAMPLE_RATE))
        rem = n - off
        if rem <= 0:
            continue
        t = np.arange(rem, dtype=np.float64) / SAMPLE_RATE
        f = _midi_to_hz(m)
        env = np.clip(t / 0.006, 0.0, 1.0) * np.exp(-t * 4.5)
        tone = (np.sin(2.0 * np.pi * f * t) + 0.25 * np.sin(2.0 * np.pi * (f * 2.0) * t)) * env * gain
        pan = -0.25 + 0.25 * i
        l_out[off:] += tone * math.sqrt(0.5 * (1.0 - pan))
        r_out[off:] += tone * math.sqrt(0.5 * (1.0 + pan))
    return l_out, r_out


def generate_soundtrack(wav_path: Path) -> None:
    """Synthesize a clean 75s stereo documentary soundtrack with synchronized SFX."""
    rng = np.random.default_rng(2026)
    n_samples = int(round(DURATION * SAMPLE_RATE))
    buf = np.zeros((n_samples, 2), dtype=np.float64)

    beat_sec = 0.625  # 96 BPM -> 2.5s per bar -> 30 bars = 75.0s exact
    bar_sec = beat_sec * 4.0

    # D Major / B Minor modern tech-editorial progression (2 bars per chord)
    chords = [
        ([59, 62, 66, 69, 73], 47),  # Bm9
        ([55, 59, 62, 66, 71], 43),  # Gmaj7
        ([62, 66, 69, 73, 76], 50),  # Dmaj9
        ([57, 62, 64, 69, 73], 45),  # A6sus4
    ]

    # 1. Warm Stereo Pads & Sub-Bass across 30 bars
    for bar_idx in range(0, 30, 2):
        t0 = bar_idx * bar_sec
        # Final 2 bars resolve solidly on luminous Dmaj9
        if bar_idx >= 28:
            midis, bass_m = ([62, 66, 69, 73, 78], 50)
            dur = bar_sec * 2.0
        else:
            midis, bass_m = chords[(bar_idx // 2) % len(chords)]
            dur = bar_sec * 2.15
        pl, pr = _synth_pad_chord(midis, dur, gain=0.145)
        _add_stereo(buf, t0, pl, pr)
        # Grounding sub-bass on beats 1 and 5
        bl, br = _synth_sub_bass(bass_m, beat_sec * 3.2, gain=0.14)
        _add_stereo(buf, t0, bl, br)
        if bar_idx < 28:
            bl2, br2 = _synth_sub_bass(bass_m, beat_sec * 2.8, gain=0.11)
            _add_stereo(buf, t0 + bar_sec, bl2, br2)

    # 2. Felt-Marimba Arpeggio Pulse (varies subtly per section)
    arp_pattern = [0, 1, 2, 3, 4, 2, 3, 1]
    for bar_idx in range(29):
        midis, _ = chords[(bar_idx // 2) % len(chords)]
        if bar_idx >= 27:
            midis = [62, 66, 69, 73, 78]
        for step in range(8):
            t_note = bar_idx * bar_sec + step * (beat_sec * 0.5)
            # Keep intro first bar calm and spacious
            if bar_idx == 0 and step % 2 == 1:
                continue
            # Keep Scene 7 slightly gentler
            gain = 0.052 if 24 <= bar_idx <= 26 else 0.068
            note_m = midis[arp_pattern[step] % len(midis)] + (12 if step in (4, 6) else 0)
            pan = -0.35 if step % 2 == 0 else 0.35
            ml, mr = _synth_marimba_note(note_m, 0.55, gain=gain, pan=pan)
            _add_stereo(buf, t_note, ml, mr)

    # 3. Gentle Soft Heartbeat Kick & Crisp Subtle Rhythm Ticks
    kl, kr = _synth_soft_kick(gain=0.15)
    for bar_idx in range(1, 28):
        _add_stereo(buf, bar_idx * bar_sec, kl, kr)
        _add_stereo(buf, bar_idx * bar_sec + beat_sec * 2.0, kl * 0.72, kr * 0.72)

    # 4. Synchronized Editorial SFX
    # Scene transition whooshes
    for s_start, _, _, _ in SCENES[1:]:
        wl, wr = _synth_whoosh(rng, dur=0.40, gain=0.09)
        _add_stereo(buf, s_start - 0.16, wl, wr)

    # Scene 1: Soft mechanical ticks during PR counter spin-up (4.1s - 7.3s)
    for k in range(12):
        tk = 4.15 + k * 0.24
        tl, tr = _synth_marimba_note(86 + (k % 3) * 2, 0.09, gain=0.04, pan=lerp(-0.3, 0.3, k / 11.0))
        _add_stereo(buf, tk, tl, tr)

    # Scene 3: Three resonant bell locks as pyramid tiers build + golden push-down lock
    for t_tier, note in ((18.1, 62), (19.0, 66), (19.85, 69)):
        cl, cr = _synth_chime_sfx([note, note + 12], gain=0.075)
        _add_stereo(buf, t_tier, cl, cr)
    cl, cr = _synth_chime_sfx([50, 62, 66, 74], gain=0.09)
    _add_stereo(buf, 22.9, cl, cr)

    # Scene 4: Lint block on useEffect (30.75s), replacement pass (32.1s), boundary block (36.1s), IPC pass (37.2s)
    bl, br = _synth_block_sfx(gain=0.15)
    _add_stereo(buf, 27.50 + 3.25, bl, br)
    cl, cr = _synth_chime_sfx([66, 73], gain=0.09)
    _add_stereo(buf, 27.50 + 4.60, cl, cr)
    _add_stereo(buf, 27.50 + 8.60, bl, br)
    cl2, cr2 = _synth_chime_sfx([69, 74, 78], gain=0.095)
    _add_stereo(buf, 27.50 + 9.65, cl2, cr2)

    # Scene 5: Permission-slip comment blocked (44.25s), strict schema pass (45.9s)
    _add_stereo(buf, 41.25 + 3.00, bl, br)
    cl3, cr3 = _synth_chime_sfx([66, 74, 78], gain=0.095)
    _add_stereo(buf, 41.25 + 4.65, cl3, cr3)

    # Scene 6: Iteration 1 test failure (53.25s), Iteration 2 all-green pass (57.6s)
    _add_stereo(buf, 50.00 + 3.25, bl * 0.85, br * 0.85)
    cl4, cr4 = _synth_chime_sfx([62, 69, 74, 81], gain=0.10)
    _add_stereo(buf, 50.00 + 7.60, cl4, cr4)

    # Scene 7: Rules dropping down cleanly
    for i in range(4):
        tl, tr = _synth_marimba_note(78 - i * 3, 0.35, gain=0.06, pan=-0.25)
        _add_stereo(buf, 60.00 + 1.35 + i * 0.70, tl, tr)

    # Scene 8: Final warm shimmering harmonic bloom
    fl, fr = _synth_chime_sfx([62, 66, 69, 74, 78], gain=0.09)
    _add_stereo(buf, 67.85, fl, fr)

    # Global smooth fade-in (0.4s) & fade-out (1.6s)
    n_in = int(round(0.40 * SAMPLE_RATE))
    n_out = int(round(1.60 * SAMPLE_RATE))
    buf[:n_in] *= np.linspace(0.0, 1.0, n_in)[:, None]
    buf[-n_out:] *= np.linspace(1.0, 0.0, n_out)[:, None] ** 1.5

    # Soft mastering limiter + normalization to -1.5 dBFS
    buf = np.tanh(buf * 1.15)
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        buf *= 0.84 / peak

    pcm = np.clip(buf * 32767.0, -32767.0, 32767.0).astype("<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


# =============================================================================
# FFmpeg Discovery & Main Streaming Render Pipeline
# =============================================================================

def find_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/local/bin/ffmpeg"):
        if os.path.exists(cand):
            return cand
    raise RuntimeError("ffmpeg binary not found in PATH or standard macOS locations.")


def main() -> None:
    t0 = time.time()
    ffmpeg_bin = find_ffmpeg()
    print(f"[1/3] Initializing assets & fonts (CN={CN_REG_SPEC}, BOLD={CN_BOLD_SPEC}, MONO={MONO_SPEC})...")
    assets = AssetBank()

    with tempfile.TemporaryDirectory(prefix="explainer_render_") as tmpdir:
        tmp_path = Path(tmpdir)
        wav_path = tmp_path / "soundtrack.wav"
        ffmpeg_log = tmp_path / "ffmpeg.log"

        print(f"[2/3] Synthesizing {DURATION:.1f}s stereo soundtrack & SFX -> {wav_path.name}...")
        generate_soundtrack(wav_path)

        cmd = [
            ffmpeg_bin,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "-",
            "-i", str(wav_path),
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(OUTPUT_PATH),
        ]

        print(f"[3/3] Rendering {TOTAL_FRAMES} frames ({WIDTH}x{HEIGHT} @ {FPS}fps) -> {OUTPUT_PATH} ...")
        with open(ffmpeg_log, "wb") as log_fp:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_fp)
            assert proc.stdin is not None
            try:
                for idx in range(TOTAL_FRAMES):
                    img = render_frame(idx, assets)
                    proc.stdin.write(img.tobytes())
                    if (idx + 1) % 225 == 0 or idx == TOTAL_FRAMES - 1:
                        elapsed = time.time() - t0
                        pct = (idx + 1) * 100.0 / TOTAL_FRAMES
                        print(f"      Frame {idx + 1:4d}/{TOTAL_FRAMES} ({pct:5.1f}%) · elapsed {elapsed:5.1f}s")
            finally:
                proc.stdin.close()
                ret = proc.wait()

        if ret != 0:
            err_tail = ffmpeg_log.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"ffmpeg failed with exit code {ret}:\n{err_tail}")

    size_mb = OUTPUT_PATH.stat().st_size / (1024.0 * 1024.0)
    print(f"Done! Saved {OUTPUT_PATH} ({size_mb:.2f} MB) in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
