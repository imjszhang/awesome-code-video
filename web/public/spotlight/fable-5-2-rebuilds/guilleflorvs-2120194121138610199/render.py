#!/usr/bin/env python3
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1280, 720
FPS = 30
DURATION = 45.0
TOTAL_FRAMES = int(DURATION * FPS)
SR = 44100
N_SAMPLES = int(DURATION * SR)

LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
BILINEAR = getattr(Image, "Resampling", Image).BILINEAR

CJK_WEN = "文"
CJK_SEAL = "印"
CJK_ORACLE = ["山", "水", "日", "文"]
CJK_TRAY = list("文字活版印刷永墨言书史传道日月山水木")

WEN_BYTES = CJK_WEN.encode("utf-8")
WEN_HEX = ", ".join(f"0x{b:02X}" for b in WEN_BYTES)
WEN_BITS = " ".join(f"{b:08b}" for b in WEN_BYTES)
WEN_CP = f"U+{ord(CJK_WEN):04X}"

SCENES = [
    ("title", 0.0, 4.0, "none", 0),
    ("cuneiform", 4.0, 9.5, "clay", 14),
    ("hieroglyph", 9.5, 15.0, "papyrus", 15),
    ("phoenician", 15.0, 20.0, "ink", 14),
    ("classical", 20.0, 25.5, "columns", 14),
    ("chinese", 25.5, 31.0, "brush", 15),
    ("gutenberg", 31.0, 36.5, "press", 14),
    ("digital", 36.5, 41.5, "grid", 18),
    ("finale", 41.5, 45.0, "raster", 14),
]

ERA_LABELS = ["3200 BCE", "3000", "1050", "100 CE", "1040", "1440", "NOW"]


def clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_rgb(c0, c1, t: float):
    t = clamp01(t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def rgba(rgb, a: float = 1.0):
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), max(0, min(255, int(round(a * 255.0)))))


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    u = 1.0 - t
    return 1.0 - u * u * u


def ease_in_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5


def ease_out_quint(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 5


def ease_out_back(t: float, s: float = 1.55) -> float:
    t = clamp01(t)
    u = t - 1.0
    return 1.0 + (s + 1.0) * u * u * u + s * u * u


def seg(t: float, t0: float, dur: float, ease=ease_out_cubic) -> float:
    if dur <= 0.0:
        return 1.0 if t >= t0 else 0.0
    return ease((t - t0) / dur)


def safe_ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


class FontBank:
    def __init__(self) -> None:
        self._cache = {}
        self.paths = {
            "serif": self._pick([
                ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", 0),
                ("/System/Library/Fonts/Times.ttc", 0),
            ]),
            "serif_bold": self._pick([
                ("/System/Library/Fonts/Supplemental/Georgia Bold.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf", 0),
            ]),
            "serif_italic": self._pick([
                ("/System/Library/Fonts/Supplemental/Georgia Italic.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Georgia.ttf", 0),
            ]),
            "mono": self._pick([
                ("/System/Library/Fonts/Menlo.ttc", 0),
                ("/System/Library/Fonts/Monaco.ttf", 0),
                ("/System/Library/Fonts/Supplemental/Courier New.ttf", 0),
            ]),
            "mono_bold": self._pick([
                ("/System/Library/Fonts/Menlo.ttc", 1),
                ("/System/Library/Fonts/Menlo.ttc", 0),
                ("/System/Library/Fonts/Supplemental/Courier New Bold.ttf", 0),
            ]),
            "cjk": self._pick([
                ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
                ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
            ]),
            "cjk_bold": self._pick([
                ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
                ("/System/Library/Fonts/Hiragino Sans GB.ttc", 0),
            ]),
        }
        self.has_cjk = self.paths["cjk"] is not None

    @staticmethod
    def _pick(candidates):
        for p, idx in candidates:
            if os.path.exists(p):
                try:
                    ImageFont.truetype(p, 20, index=idx)
                    return (p, idx)
                except OSError:
                    continue
        return None

    def get(self, role: str, size: int):
        size = max(8, int(round(size)))
        key = (role, size)
        if key not in self._cache:
            spec = self.paths.get(role)
            if spec is not None:
                try:
                    self._cache[key] = ImageFont.truetype(spec[0], size, index=spec[1])
                except OSError:
                    self._cache[key] = ImageFont.load_default()
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


def text_box(draw, text: str, font):
    if hasattr(draw, "textbbox"):
        return draw.textbbox((0, 0), text, font=font)
    w, h = font.getsize(text)
    return (0, 0, w, h)


def draw_ascii(draw, pos, text: str, font, fill, anchor: str = "lt") -> None:
    s = safe_ascii(text)
    if not s or (len(fill) == 4 and fill[3] <= 1):
        return
    x, y = pos
    if anchor == "lt":
        draw.text((x, y), s, font=font, fill=fill)
        return
    x0, y0, x1, y1 = text_box(draw, s, font)
    tw, th = x1 - x0, y1 - y0
    if anchor[0] == "m":
        x -= (x0 + x1) * 0.5
    elif anchor[0] == "r":
        x -= x1
    else:
        x -= x0
    if anchor[1] == "m":
        y -= (y0 + y1) * 0.5
    elif anchor[1] == "b":
        y -= y1
    else:
        y -= y0
    draw.text((x, y), s, font=font, fill=fill)


def draw_tracked(draw, pos, text: str, font, fill, tracking: float = 2.0, align: str = "l") -> None:
    s = safe_ascii(text)
    if not s or (len(fill) == 4 and fill[3] <= 1):
        return
    widths = []
    for ch in s:
        x0, _, x1, _ = text_box(draw, ch, font)
        widths.append(max(2.0, x1 - x0 if ch != " " else text_box(draw, "M", font)[2] * 0.45))
    total = sum(widths) + tracking * max(0, len(s) - 1)
    x, y = pos
    if align == "c":
        x -= total * 0.5
    elif align == "r":
        x -= total
    for ch, cw in zip(s, widths):
        if ch != " ":
            x0, _, _, _ = text_box(draw, ch, font)
            draw.text((x - x0, y), ch, font=font, fill=fill)
        x += cw + tracking


def draw_masked_ascii(img_rgb, pos, text: str, font, rgb, p: float, align: str = "l", shift: float = 28.0) -> None:
    if p <= 0.01:
        return
    s = safe_ascii(text)
    tmp_draw = ImageDraw.Draw(img_rgb)
    x0, y0, x1, y1 = text_box(tmp_draw, s, font)
    tw = max(1, int(math.ceil(x1 - x0)))
    th = max(1, int(math.ceil(y1 - y0)))
    pad = 10
    strip = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    sd = ImageDraw.Draw(strip)
    ep = ease_out_quint(p)
    dy = (1.0 - ep) * shift
    alpha = clamp01(p * 1.45)
    sd.text((pad - x0, pad - y0 + dy), s, font=font, fill=rgba(rgb, alpha))
    x, y = pos
    if align == "c":
        x -= tw * 0.5
    elif align == "r":
        x -= tw
    img_rgb.paste(strip, (int(round(x - pad)), int(round(y - pad))), strip)


def draw_cjk(draw, cx: float, cy: float, ch: str, fonts: FontBank, size: int, fill, bold: bool = False) -> None:
    if len(fill) == 4 and fill[3] <= 1:
        return
    if fonts.has_cjk:
        f = fonts.get("cjk_bold" if bold else "cjk", size)
        x0, y0, x1, y1 = text_box(draw, ch, f)
        draw.text((cx - (x0 + x1) * 0.5, cy - (y0 + y1) * 0.5), ch, font=f, fill=fill)
    else:
        r = size * 0.34
        w = max(2, int(size * 0.08))
        draw.line([(cx - r, cy - r * 0.55), (cx + r, cy - r * 0.55)], fill=fill, width=w)
        draw.line([(cx, cy - r * 0.9), (cx, cy - r * 0.55)], fill=fill, width=w)
        draw.line([(cx - r * 0.65, cy - r * 0.4), (cx + r * 0.75, cy + r * 0.85)], fill=fill, width=w)
        draw.line([(cx + r * 0.65, cy - r * 0.4), (cx - r * 0.75, cy + r * 0.85)], fill=fill, width=w)


def draw_rrect(draw, box, radius: float, fill=None, outline=None, width: int = 1) -> None:
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return
    r = max(0.0, min(radius, (x1 - x0) * 0.5, (y1 - y0) * 0.5))
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=width)


def draw_diamond(draw, cx: float, cy: float, r: float, fill) -> None:
    draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=fill)


def blit_sprite(dst_rgb, sprite_rgba, x: float, y: float, alpha: float = 1.0) -> None:
    if alpha <= 0.01:
        return
    ix, iy = int(round(x)), int(round(y))
    if alpha >= 0.995:
        dst_rgb.paste(sprite_rgba, (ix, iy), sprite_rgba)
    else:
        lut = [int(i * alpha) for i in range(256)]
        mask = sprite_rgba.getchannel("A").point(lut)
        dst_rgb.paste(sprite_rgba, (ix, iy), mask)


def draw_arrow_h(draw, x0: float, x1: float, y: float, fill, width: int = 2, head: float = 7.0) -> None:
    if abs(x1 - x0) < 2.0:
        return
    draw.line([(x0, y), (x1, y)], fill=fill, width=width)
    sgn = 1.0 if x1 > x0 else -1.0
    draw.polygon([
        (x1, y),
        (x1 - sgn * head, y - head * 0.55),
        (x1 - sgn * head, y + head * 0.55),
    ], fill=fill)


def fbm_noise(rng, w: int, h: int, octaves=((18, 10, 0.5), (48, 27, 0.3), (128, 72, 0.14), (320, 180, 0.06))):
    acc = np.zeros((h, w), dtype=np.float32)
    tw = 0.0
    for gw, gh, amp in octaves:
        grid = (rng.random((gh, gw), dtype=np.float32) * 255.0).astype(np.uint8)
        up = np.asarray(Image.fromarray(grid).resize((w, h), BILINEAR), dtype=np.float32) / 255.0
        acc += up * amp
        tw += amp
    return acc / max(1e-6, tw)


def build_backgrounds(rng):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / (W - 1)
    yn = yy / (H - 1)
    rad = np.sqrt(((xn - 0.5) * 1.35) ** 2 + ((yn - 0.5) * 1.15) ** 2)
    vig = np.clip(1.0 - 0.42 * (rad ** 1.85), 0.45, 1.0)[..., None]

    n_soft = fbm_noise(rng, W, H)
    n_grain = (rng.normal(0.0, 1.0, (H, W)).astype(np.float32) * 0.5 + 0.5)
    n_fiber_h = fbm_noise(rng, W, H, ((16, 180, 0.65), (40, 360, 0.35)))
    n_fiber_v = fbm_noise(rng, W, H, ((220, 12, 0.65), (420, 36, 0.35)))

    bgs = {}

    def finalize(arr):
        return np.ascontiguousarray(np.clip(arr, 0, 255).astype(np.uint8))

    # 0. Obsidian (Title)
    base = np.zeros((H, W, 3), dtype=np.float32)
    glow = np.exp(-((xn - 0.5) ** 2 * 4.5 + (yn - 0.48) ** 2 * 6.0))[..., None]
    base += np.array([17, 15, 16], dtype=np.float32) + glow * np.array([22, 16, 12], dtype=np.float32)
    base += (n_soft[..., None] - 0.5) * 10.0 + (n_grain[..., None] - 0.5) * 5.0
    bgs["obsidian"] = finalize(base)

    # 1. Vitrine (Cuneiform)
    glow_c = np.exp(-((xn - 0.70) ** 2 * 5.2 + (yn - 0.44) ** 2 * 4.8))[..., None]
    base = np.array([28, 21, 16], dtype=np.float32) + glow_c * np.array([44, 29, 17], dtype=np.float32)
    base += (n_soft[..., None] - 0.5) * 14.0 + (n_grain[..., None] - 0.5) * 6.0
    bgs["vitrine"] = finalize(base * vig)

    # 2. Woven Nile Papyrus (Hieroglyphs)
    weave = 0.55 * (n_fiber_h - 0.5) + 0.45 * (n_fiber_v - 0.5)
    stripe = 0.5 * np.sin(yy * 0.62 + n_soft * 3.0) + 0.35 * np.sin(xx * 0.54 - n_soft * 2.5)
    base = np.array([234, 219, 182], dtype=np.float32) + np.zeros((H, W, 3), dtype=np.float32)
    base += (n_soft[..., None] - 0.5) * 28.0 + weave[..., None] * 26.0 + stripe[..., None] * 3.5
    base += (n_grain[..., None] - 0.5) * 7.0
    edge_warm = np.clip((rad - 0.45) * 0.85, 0.0, 0.35)[..., None]
    base = base * (1.0 - edge_warm) + np.array([156, 124, 78], dtype=np.float32) * edge_warm
    bgs["papyrus"] = finalize(base)

    # 3. Tyrian Dusk (Phoenician)
    glow_p = np.exp(-((xn - 0.52) ** 2 * 3.5 + (yn - 0.46) ** 2 * 5.2))[..., None]
    sea_band = np.clip((yn - 0.68) * 3.2, 0.0, 1.0)[..., None]
    base = np.array([24, 21, 36], dtype=np.float32) + glow_p * np.array([28, 16, 30], dtype=np.float32)
    base = base * (1.0 - sea_band * 0.45) + np.array([16, 26, 46], dtype=np.float32) * (sea_band * 0.45)
    base += (n_soft[..., None] - 0.5) * 11.0 + (n_grain[..., None] - 0.5) * 5.0
    bgs["tyrian"] = finalize(base * np.clip(vig + 0.12, 0.55, 1.0))

    # 4. Carved Travertine Marble (Greek & Roman)
    vein = np.sin(xn * 5.5 + yn * 2.2 + n_soft * 6.5) * 0.5 + 0.5
    sun = np.exp(-((xn * 0.7 + yn * 0.55 - 0.72) ** 2) * 10.0)[..., None]
    base = np.array([235, 229, 218], dtype=np.float32) + sun * np.array([15, 13, 10], dtype=np.float32)
    base -= (1.0 - vein[..., None]) * np.array([11, 10, 9], dtype=np.float32)
    base += (n_fiber_h[..., None] - 0.5) * 12.0 + (n_grain[..., None] - 0.5) * 6.0
    bgs["travertine"] = finalize(base * np.clip(0.84 + 0.16 * vig, 0.80, 1.0))

    # 5. Xuan Rice Paper (Chinese Brush & Type)
    mist_y = 0.84 - 0.14 * np.sin(xn * 4.2 + 0.8) - 0.07 * np.sin(xn * 11.0) - (n_soft - 0.5) * 0.06
    mountain = np.clip((yn - mist_y) * 12.0, 0.0, 1.0) * (1.0 - np.clip((yn - 0.90) * 8.0, 0.0, 0.5))
    base = np.array([243, 237, 224], dtype=np.float32) + (n_soft[..., None] - 0.5) * 18.0
    base += (n_fiber_h[..., None] - 0.5) * 10.0 + (n_grain[..., None] - 0.5) * 5.0
    base -= mountain[..., None] * np.array([26, 25, 22], dtype=np.float32) * 0.65
    bgs["xuan"] = finalize(base * np.clip(0.88 + 0.12 * vig, 0.84, 1.0))

    # 6. Cream Cotton Rag Paper (Gutenberg)
    base = np.array([235, 224, 200], dtype=np.float32) + (n_soft[..., None] - 0.5) * 24.0
    base += (n_fiber_h[..., None] - 0.5) * 9.0 + (n_fiber_v[..., None] - 0.5) * 7.0 + (n_grain[..., None] - 0.5) * 8.0
    seam = np.exp(-((xn - 0.46) / 0.022) ** 2)[..., None] * 14.0
    base -= seam
    bgs["rag"] = finalize(base * np.clip(0.79 + 0.21 * vig, 0.74, 1.0))

    # 7. Phosphor Slate Grid (Digital Unicode)
    glow_d1 = np.exp(-((xn - 0.72) ** 2 * 4.2 + (yn - 0.36) ** 2 * 5.5))[..., None]
    glow_d2 = np.exp(-((xn - 0.25) ** 2 * 5.0 + (yn - 0.70) ** 2 * 5.5))[..., None]
    base = np.array([10, 15, 23], dtype=np.float32)
    base = base + glow_d1 * np.array([12, 34, 42], dtype=np.float32) + glow_d2 * np.array([14, 20, 40], dtype=np.float32)
    minor = ((xx.astype(np.int32) % 16 == 0) | (yy.astype(np.int32) % 16 == 0)).astype(np.float32)[..., None]
    major = ((xx.astype(np.int32) % 64 == 0) | (yy.astype(np.int32) % 64 == 0)).astype(np.float32)[..., None]
    base += minor * np.array([5, 11, 16], dtype=np.float32) + major * np.array([11, 24, 32], dtype=np.float32)
    bgs["digital"] = finalize(base)

    # 8. Finale Obsidian w/ Gold-to-Cyan Ambient Band
    band = np.exp(-((yn - 0.30) ** 2 * 16.0))[..., None]
    tint = (1.0 - xn[..., None]) * np.array([34, 24, 12], dtype=np.float32) + xn[..., None] * np.array([10, 32, 36], dtype=np.float32)
    base = np.array([16, 15, 18], dtype=np.float32) + band * tint + (n_soft[..., None] - 0.5) * 9.0 + (n_grain[..., None] - 0.5) * 4.5
    bgs["finale"] = finalize(base)

    # Transition spatial fields
    tile = 32
    tx, ty = (W + tile - 1) // tile, (H + tile - 1) // tile
    tj = rng.random((ty, tx), dtype=np.float32) * 0.24
    gy_i, gx_i = np.mgrid[0:ty, 0:tx].astype(np.float32)
    t_ord = (gx_i / max(1, tx - 1)) * 0.62 + (gy_i / max(1, ty - 1)) * 0.18 + tj
    t_ord = np.repeat(np.repeat(t_ord, tile, axis=0), tile, axis=1)[:H, :W]
    t_ord = (t_ord - t_ord.min()) / max(1e-6, t_ord.max() - t_ord.min())
    grid_line = ((xx.astype(np.int32) % tile == 0) | (yy.astype(np.int32) % tile == 0)).astype(np.float32)

    fields = {
        "xn": xn,
        "yn": yn,
        "noise": n_soft,
        "tear": fbm_noise(rng, W, H, ((10, 90, 0.55), (24, 240, 0.45))),
        "brush": fbm_noise(rng, W, H, ((10, 120, 0.55), (28, 300, 0.45))),
        "col_i": (xx.astype(np.int32) // 128).astype(np.float32) / 9.0,
        "col_u": (xx % 128.0) / 128.0,
        "tile_ord": t_ord,
        "grid_line": grid_line,
        "stripe": ((yy.astype(np.int32) // 4) % 2).astype(np.float32),
    }
    return bgs, fields


def build_clay_tablet(rng, tw: int = 536, th: int = 392):
    pad = 24
    cw, ch = tw + pad * 2, th + pad * 2
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    nx = (xx - cw * 0.5) / (tw * 0.5)
    ny = (yy - ch * 0.5) / (th * 0.5)
    # Superellipse pillow cushion
    d = (np.abs(nx) ** 6.0 + np.abs(ny) ** 6.0) ** (1.0 / 6.0)
    edge_n = (fbm_noise(rng, cw, ch, ((24, 18, 0.6), (64, 48, 0.4))) - 0.5) * 0.025
    inside = d + edge_n
    alpha = np.clip((1.0 - inside) / 0.022, 0.0, 1.0)
    height = np.clip(1.0 - np.clip(inside, 0.0, 1.0) ** 3.8, 0.0, 1.0) ** 0.55
    silt = fbm_noise(rng, cw, ch, ((32, 24, 0.45), (96, 72, 0.35), (220, 160, 0.20)))
    grain = rng.normal(0.0, 1.0, (ch, cw)).astype(np.float32)
    h_map = height * 18.0 + (silt - 0.5) * 1.4 + grain * 0.22
    gy, gx = np.gradient(h_map)
    nlen = np.sqrt(gx * gx + gy * gy + 1.0)
    light = np.clip((-gx * -0.58 - gy * -0.62 + 1.0 * 0.53) / nlen, 0.18, 1.25)

    col = np.zeros((ch, cw, 4), dtype=np.float32)
    col[..., 0] = (198.0 + (silt - 0.5) * 34.0 + grain * 5.0) * (0.64 + 0.48 * light)
    col[..., 1] = (149.0 + (silt - 0.5) * 26.0 + grain * 4.0) * (0.60 + 0.50 * light)
    col[..., 2] = (98.0 + (silt - 0.5) * 18.0 + grain * 3.0) * (0.56 + 0.52 * light)
    # Subtle dark edge firing burnish
    rim = np.clip((inside - 0.80) * 4.2, 0.0, 0.55)
    col[..., :3] *= (1.0 - rim[..., None] * 0.42)
    col[..., 3] = alpha * 255.0

    # Cast drop shadow behind tablet
    sh_d = (np.abs((xx - cw * 0.5 - 8) / (tw * 0.52)) ** 5.0 + np.abs((yy - ch * 0.5 - 12) / (th * 0.52)) ** 5.0) ** 0.2
    sh_a = np.clip((1.06 - sh_d) / 0.18, 0.0, 1.0) ** 1.8 * 155.0
    shadow = Image.new("RGBA", (cw, ch), (10, 6, 3, 0))
    shadow.putalpha(Image.fromarray(sh_a.astype(np.uint8)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=7))
    tab = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8))
    shadow.alpha_composite(tab)
    return shadow


def draw_wedge(draw, x: float, y: float, angle: float, length: float, head_w: float, alpha: float = 1.0) -> None:
    if alpha <= 0.01:
        return
    fx, fy = math.cos(angle), math.sin(angle)
    px, py = -fy, fx
    hw = head_w * 0.56
    pit = head_w * 0.62
    lx, ly = x + px * hw, y + py * hw
    rx, ry = x - px * hw, y - py * hw
    cx, cy = x + fx * pit, y + fy * pit
    tx, ty = x + fx * length, y + fy * length
    o = 1.6
    draw.polygon([(lx + o, ly + o), (rx + o, ry + o), (tx + o, ty + o)], fill=rgba((238, 206, 162), alpha * 0.50))
    dot = -0.707 * px - 0.707 * py
    c_l = (42, 24, 12) if dot < 0 else (98, 63, 34)
    c_r = (98, 63, 34) if dot < 0 else (42, 24, 12)
    draw.polygon([(lx, ly), (cx, cy), (tx, ty)], fill=rgba(c_l, alpha * 0.96))
    draw.polygon([(rx, ry), (cx, cy), (tx, ty)], fill=rgba(c_r, alpha * 0.96))
    draw.polygon([(lx, ly), (rx, ry), (cx, cy)], fill=rgba((28, 15, 7), alpha))


def draw_winkel(draw, x: float, y: float, sz: float, alpha: float = 1.0) -> None:
    if alpha <= 0.01:
        return
    p0 = (x - sz * 0.48, y)
    p1 = (x + sz * 0.44, y - sz * 0.52)
    p2 = (x + sz * 0.44, y + sz * 0.52)
    pm = (x + sz * 0.14, y)
    o = 1.5
    draw.polygon([(p1[0] + o, p1[1] + o), (p2[0] + o, p2[1] + o), (p0[0] + o, p0[1] + o)], fill=rgba((238, 206, 162), alpha * 0.46))
    draw.polygon([p0, p1, pm], fill=rgba((32, 18, 8), alpha))
    draw.polygon([p0, pm, p2], fill=rgba((88, 56, 30), alpha))


def make_ss_sprite(size: int, fn):
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fn(d, s)
    return img.resize((size, size), LANCZOS)


def build_hieroglyphs(size: int = 72):
    kohl = (28, 23, 19, 255)
    lapis = (27, 73, 120, 255)
    carn = (168, 55, 40, 255)
    gold = (196, 146, 40, 255)
    teal = (34, 108, 104, 255)
    ivory = (248, 241, 224, 255)
    sprites = {}

    def wedjat(d, s):
        w = max(3, s // 22)
        d.arc([s * 0.08, s * 0.16, s * 0.90, s * 0.58], 195, 345, fill=lapis, width=w + 2)
        eye = [(s * 0.14, s * 0.48), (s * 0.34, s * 0.34), (s * 0.62, s * 0.34), (s * 0.80, s * 0.48),
               (s * 0.60, s * 0.58), (s * 0.34, s * 0.58)]
        d.polygon(eye, fill=ivory, outline=kohl)
        d.line(eye + [eye[0]], fill=kohl, width=w)
        d.line([(s * 0.78, s * 0.48), (s * 0.92, s * 0.44)], fill=kohl, width=w)
        d.ellipse([s * 0.40, s * 0.37, s * 0.56, s * 0.54], fill=kohl)
        d.ellipse([s * 0.45, s * 0.42, s * 0.51, s * 0.48], fill=carn)
        d.polygon([(s * 0.44, s * 0.58), (s * 0.52, s * 0.58), (s * 0.49, s * 0.86), (s * 0.42, s * 0.84)], fill=lapis)
        d.line([(s * 0.54, s * 0.57), (s * 0.66, s * 0.82), (s * 0.84, s * 0.82)], fill=lapis, width=w, joint="curve")
        d.arc([s * 0.72, s * 0.66, s * 0.90, s * 0.84], 0, 290, fill=lapis, width=w)

    def ankh(d, s):
        w = max(4, s // 14)
        d.ellipse([s * 0.31, s * 0.10, s * 0.69, s * 0.50], outline=gold, width=w + 4)
        d.ellipse([s * 0.33, s * 0.12, s * 0.67, s * 0.48], outline=lapis, width=w - 1)
        d.polygon([(s * 0.20, s * 0.48), (s * 0.80, s * 0.48), (s * 0.78, s * 0.57), (s * 0.22, s * 0.57)], fill=gold, outline=kohl)
        d.polygon([(s * 0.44, s * 0.50), (s * 0.56, s * 0.50), (s * 0.60, s * 0.90), (s * 0.40, s * 0.90)], fill=gold, outline=kohl)
        d.rectangle([s * 0.44, s * 0.46, s * 0.56, s * 0.59], fill=carn)

    def ra(d, s):
        d.ellipse([s * 0.14, s * 0.14, s * 0.86, s * 0.86], fill=gold, outline=kohl, width=max(2, s // 30))
        d.ellipse([s * 0.23, s * 0.23, s * 0.77, s * 0.77], fill=carn)
        d.ellipse([s * 0.41, s * 0.41, s * 0.59, s * 0.59], fill=gold)
        for ang in range(0, 360, 45):
            r0, r1 = s * 0.39, s * 0.47
            ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            d.line([(s * 0.5 + ca * r0, s * 0.5 + sa * r0), (s * 0.5 + ca * r1, s * 0.5 + sa * r1)], fill=kohl, width=max(2, s // 34))

    def scarab(d, s):
        w = max(2, s // 26)
        d.ellipse([s * 0.41, s * 0.08, s * 0.59, s * 0.26], fill=carn, outline=gold, width=w)
        d.ellipse([s * 0.30, s * 0.30, s * 0.70, s * 0.82], fill=lapis, outline=kohl, width=w)
        d.line([(s * 0.50, s * 0.44), (s * 0.50, s * 0.81)], fill=gold, width=w)
        d.arc([s * 0.30, s * 0.34, s * 0.70, s * 0.54], 0, 180, fill=gold, width=w)
        for sx in (-1, 1):
            cx = s * 0.5
            d.line([(cx + sx * s * 0.18, s * 0.38), (cx + sx * s * 0.34, s * 0.24), (cx + sx * s * 0.28, s * 0.16)], fill=kohl, width=w)
            d.line([(cx + sx * s * 0.20, s * 0.54), (cx + sx * s * 0.40, s * 0.50), (cx + sx * s * 0.42, s * 0.62)], fill=kohl, width=w)
            d.line([(cx + sx * s * 0.18, s * 0.68), (cx + sx * s * 0.36, s * 0.82), (cx + sx * s * 0.26, s * 0.90)], fill=kohl, width=w)

    def water(d, s):
        w = max(3, s // 20)
        for oy in (0.36, 0.64):
            pts = [(s * (0.10 + i * 0.08), s * (oy - 0.08 if i % 2 else oy + 0.08)) for i in range(11)]
            d.line(pts, fill=lapis, width=w, joint="curve")

    def reed(d, s):
        w = max(3, s // 24)
        poly = [(s * 0.42, s * 0.88), (s * 0.42, s * 0.14), (s * 0.62, s * 0.18), (s * 0.68, s * 0.40),
                (s * 0.64, s * 0.60), (s * 0.50, s * 0.64), (s * 0.50, s * 0.88)]
        d.polygon(poly, fill=teal, outline=kohl)
        d.line([(s * 0.46, s * 0.16), (s * 0.46, s * 0.88)], fill=kohl, width=w)
        for fy in (0.26, 0.36, 0.46, 0.55):
            d.line([(s * 0.48, s * fy), (s * 0.62, s * (fy - 0.05))], fill=ivory, width=max(1, w // 2))

    def bread(d, s):
        w = max(3, s // 22)
        d.pieslice([s * 0.14, s * 0.24, s * 0.86, s * 0.92], 180, 360, fill=gold, outline=kohl, width=w)
        d.line([(s * 0.12, s * 0.58), (s * 0.88, s * 0.58)], fill=kohl, width=w)
        d.line([(s * 0.24, s * 0.68), (s * 0.76, s * 0.68)], fill=carn, width=w)

    def mouth(d, s):
        w = max(3, s // 22)
        pts = [(s * 0.10, s * 0.50), (s * 0.34, s * 0.30), (s * 0.66, s * 0.30), (s * 0.90, s * 0.50),
               (s * 0.66, s * 0.70), (s * 0.34, s * 0.70)]
        d.polygon(pts, fill=ivory, outline=carn)
        d.line(pts + [pts[0]], fill=carn, width=w + 1)

    def papyrus_stem(d, s):
        w = max(3, s // 22)
        bell = [(s * 0.24, s * 0.16), (s * 0.76, s * 0.16), (s * 0.60, s * 0.48), (s * 0.40, s * 0.48)]
        d.polygon(bell, fill=teal, outline=kohl)
        for fx in (0.34, 0.44, 0.56, 0.66):
            d.line([(s * 0.50, s * 0.46), (s * fx, s * 0.18)], fill=gold, width=max(2, w // 2))
        d.line([(s * 0.50, s * 0.46), (s * 0.50, s * 0.88)], fill=teal, width=w + 2)
        d.line([(s * 0.36, s * 0.88), (s * 0.64, s * 0.88)], fill=kohl, width=w)

    def house(d, s):
        w = max(4, s // 15)
        d.line([(s * 0.36, s * 0.76), (s * 0.16, s * 0.76), (s * 0.16, s * 0.24),
                (s * 0.84, s * 0.24), (s * 0.84, s * 0.76), (s * 0.64, s * 0.76)], fill=kohl, width=w)

    def akhet(d, s):
        w = max(3, s // 22)
        d.ellipse([s * 0.36, s * 0.24, s * 0.64, s * 0.52], fill=carn, outline=kohl, width=w - 1)
        hills = [(s * 0.10, s * 0.78), (s * 0.26, s * 0.38), (s * 0.42, s * 0.56),
                 (s * 0.58, s * 0.56), (s * 0.74, s * 0.38), (s * 0.90, s * 0.78)]
        d.polygon(hills, fill=gold, outline=kohl)
        d.line(hills + [hills[0]], fill=kohl, width=w)

    def feather(d, s):
        w = max(3, s // 24)
        plume = [(s * 0.44, s * 0.88), (s * 0.44, s * 0.24), (s * 0.54, s * 0.12), (s * 0.72, s * 0.18),
                 (s * 0.74, s * 0.36), (s * 0.58, s * 0.56), (s * 0.52, s * 0.88)]
        d.polygon(plume, fill=lapis, outline=kohl)
        d.line([(s * 0.34, s * 0.88), (s * 0.62, s * 0.88)], fill=gold, width=w + 1)

    for name, fn in [
        ("wedjat", wedjat), ("ankh", ankh), ("ra", ra), ("scarab", scarab),
        ("water", water), ("reed", reed), ("bread", bread), ("mouth", mouth),
        ("papyrus", papyrus_stem), ("house", house), ("akhet", akhet), ("feather", feather),
    ]:
        sprites[name] = make_ss_sprite(size, fn)
    return sprites


PHOENICIAN_SPEC = [
    ("ALF", [((0.76, 0.22), (0.22, 0.50), (0.76, 0.78)), ((0.60, 0.14), (0.48, 0.86))], []),
    ("BET", [((0.64, 0.20), (0.30, 0.35), (0.64, 0.50), (0.64, 0.20)), ((0.64, 0.50), (0.58, 0.78), (0.28, 0.82))], []),
    ("GAML", [((0.28, 0.42), (0.58, 0.18), (0.62, 0.84))], []),
    ("DELT", [((0.68, 0.20), (0.26, 0.52), (0.68, 0.82), (0.68, 0.20))], []),
    ("HE", [((0.68, 0.18), (0.58, 0.84)), ((0.67, 0.24), (0.28, 0.34)), ((0.64, 0.42), (0.30, 0.52)), ((0.62, 0.60), (0.32, 0.70))], []),
    ("WAU", [((0.28, 0.22), (0.50, 0.48), (0.72, 0.22)), ((0.50, 0.48), (0.50, 0.84))], []),
    ("ZAI", [((0.24, 0.24), (0.76, 0.24)), ((0.24, 0.76), (0.76, 0.76)), ((0.50, 0.24), (0.50, 0.76))], []),
    ("HET", [((0.34, 0.18), (0.28, 0.82)), ((0.72, 0.18), (0.66, 0.82)), ((0.33, 0.28), (0.71, 0.28)), ((0.31, 0.50), (0.69, 0.50)), ((0.29, 0.72), (0.67, 0.72))], []),
    ("TET", [((0.30, 0.30), (0.70, 0.70)), ((0.70, 0.30), (0.30, 0.70))], [(0.50, 0.50, 0.30)]),
    ("YOD", [((0.64, 0.20), (0.34, 0.26), (0.64, 0.48), (0.36, 0.72), (0.68, 0.80)), ((0.34, 0.48), (0.64, 0.48))], []),
    ("KAF", [((0.66, 0.18), (0.52, 0.84)), ((0.59, 0.48), (0.24, 0.38)), ((0.53, 0.44), (0.34, 0.20))], []),
    ("LAMD", [((0.44, 0.16), (0.34, 0.80), (0.70, 0.62))], []),
    ("MEM", [((0.20, 0.46), (0.33, 0.22), (0.46, 0.46), (0.59, 0.22), (0.72, 0.44), (0.62, 0.84))], []),
    ("NUN", [((0.28, 0.46), (0.46, 0.20), (0.66, 0.52), (0.52, 0.84))], []),
    ("SEMK", [((0.50, 0.18), (0.50, 0.84)), ((0.24, 0.24), (0.76, 0.24)), ((0.24, 0.40), (0.76, 0.40)), ((0.24, 0.56), (0.76, 0.56))], []),
    ("AIN", [], [(0.50, 0.50, 0.27)]),
    ("PE", [((0.28, 0.42), (0.56, 0.18), (0.64, 0.84))], []),
    ("SADE", [((0.36, 0.20), (0.32, 0.84)), ((0.36, 0.54), (0.68, 0.46), (0.48, 0.38), (0.70, 0.22))], []),
    ("QOF", [((0.50, 0.14), (0.50, 0.86))], [(0.50, 0.38, 0.21)]),
    ("ROSH", [((0.62, 0.18), (0.28, 0.38), (0.62, 0.54), (0.62, 0.18)), ((0.62, 0.54), (0.56, 0.84))], []),
    ("SHIN", [((0.18, 0.26), (0.34, 0.74), (0.50, 0.34), (0.66, 0.74), (0.82, 0.26))], []),
    ("TAU", [((0.22, 0.22), (0.78, 0.78)), ((0.78, 0.22), (0.22, 0.78))], []),
]


def make_stroke_glyph(lines, circles, color, size: int = 56, stroke_ratio: float = 0.085):
    def fn(d, s):
        w = max(3, int(round(s * stroke_ratio)))
        c = rgba(color, 1.0)
        for poly in lines:
            pts = [(px * s, py * s) for px, py in poly]
            d.line(pts, fill=c, width=w, joint="curve")
            for px, py in (pts[0], pts[-1]):
                r = w * 0.46
                d.ellipse([px - r, py - r, px + r, py + r], fill=c)
        for cx, cy, cr in circles:
            d.ellipse([(cx - cr) * s, (cy - cr) * s, (cx + cr) * s, (cy + cr) * s], outline=c, width=w)
    return make_ss_sprite(size, fn)


def build_oracle_sprites(color=(58, 49, 40), size: int = 38):
    specs = {
        "山": ([((0.16, 0.78), (0.84, 0.78)), ((0.18, 0.78), (0.24, 0.38), (0.36, 0.78)),
                ((0.36, 0.78), (0.50, 0.18), (0.64, 0.78)), ((0.64, 0.78), (0.76, 0.38), (0.82, 0.78))], []),
        "水": ([((0.50, 0.14), (0.44, 0.38), (0.56, 0.62), (0.48, 0.86)),
                ((0.26, 0.22), (0.22, 0.40)), ((0.28, 0.60), (0.22, 0.78)),
                ((0.74, 0.22), (0.78, 0.40)), ((0.72, 0.60), (0.78, 0.78))], []),
        "日": ([((0.40, 0.50), (0.60, 0.50))], [(0.50, 0.50, 0.30)]),
        "文": ([((0.50, 0.18), (0.28, 0.42), (0.50, 0.60), (0.72, 0.42), (0.50, 0.18)),
                ((0.28, 0.42), (0.16, 0.56)), ((0.72, 0.42), (0.84, 0.56)),
                ((0.44, 0.58), (0.30, 0.86)), ((0.56, 0.58), (0.70, 0.86))], []),
    }
    return {k: make_stroke_glyph(ls, cs, color, size=size, stroke_ratio=0.075) for k, (ls, cs) in specs.items()}


def build_hero_wen(fonts: FontBank, rng, size: int = 320):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    halo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    draw_cjk(hd, size * 0.5, size * 0.48, CJK_WEN, fonts, int(size * 0.74), (24, 22, 20, 72), bold=True)
    halo = halo.filter(ImageFilter.GaussianBlur(radius=6))
    img.alpha_composite(halo)
    d = ImageDraw.Draw(img)
    draw_cjk(d, size * 0.5, size * 0.48, CJK_WEN, fonts, int(size * 0.74), (20, 19, 18, 255), bold=True)
    arr = np.asarray(img, dtype=np.uint8).copy()
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / (size - 1)
    bristle = fbm_noise(rng, size, size, ((10, 40, 0.55), (28, 96, 0.45)))
    reveal_field = yy * 0.66 + xx * 0.24 + bristle * 0.22
    reveal_field = (reveal_field - reveal_field.min()) / max(1e-6, reveal_field.max() - reveal_field.min())
    return arr, reveal_field


def build_assets(fonts: FontBank):
    rng = np.random.default_rng(42)
    bgs, fields = build_backgrounds(rng)
    tablet = build_clay_tablet(rng)
    hiero_sm = build_hieroglyphs(58)
    hiero_lg = build_hieroglyphs(74)
    phoen_ivory = {name: make_stroke_glyph(ls, cs, (242, 234, 223), 48, 0.085) for name, ls, cs in PHOENICIAN_SPEC}
    phoen_gold = {name: make_stroke_glyph(ls, cs, (216, 166, 78), 48, 0.092) for name, ls, cs in PHOENICIAN_SPEC}
    phoen_dark = {name: make_stroke_glyph(ls, cs, (46, 40, 35), 38, 0.088) for name, ls, cs in PHOENICIAN_SPEC if name in ("ALF", "MEM", "AIN")}

    greek_specs = {
        "ALPHA": ([((0.20, 0.82), (0.50, 0.16), (0.80, 0.82)), ((0.30, 0.58), (0.70, 0.58))], []),
        "MU": ([((0.18, 0.82), (0.22, 0.18), (0.50, 0.58), (0.78, 0.18), (0.82, 0.82))], []),
        "OMICRON": ([], [(0.50, 0.50, 0.31)]),
    }
    greek_dark = {k: make_stroke_glyph(ls, cs, (162, 52, 38) if k in ("ALPHA", "OMICRON") else (38, 36, 33), 38, 0.088)
                  for k, (ls, cs) in greek_specs.items()}

    # Small clean icons for Title, Unicode cards, and Finale constellation
    def cuneiform_icon(color, size):
        def fn(d, s):
            c = rgba(color, 1.0)
            for bx in (0.28, 0.50, 0.72):
                d.polygon([(s * (bx - 0.09), s * 0.18), (s * (bx + 0.09), s * 0.18), (s * bx, s * 0.34)], fill=c)
                d.polygon([(s * (bx - 0.03), s * 0.28), (s * (bx + 0.03), s * 0.28), (s * bx, s * 0.84)], fill=c)
            d.polygon([(s * 0.16, s * 0.44), (s * 0.16, s * 0.60), (s * 0.30, s * 0.52)], fill=c)
        return make_ss_sprite(size, fn)

    def ankh_mono(color, size):
        def fn(d, s):
            w = max(3, int(s * 0.085))
            c = rgba(color, 1.0)
            d.ellipse([s * 0.32, s * 0.12, s * 0.68, s * 0.48], outline=c, width=w)
            d.line([(s * 0.22, s * 0.52), (s * 0.78, s * 0.52)], fill=c, width=w)
            d.line([(s * 0.50, s * 0.48), (s * 0.50, s * 0.88)], fill=c, width=w)
        return make_ss_sprite(size, fn)

    oracle = build_oracle_sprites()
    wen_arr, wen_field = build_hero_wen(fonts, rng, 310)

    # Cuneiform mini evolution sprites (barley pictogram -> rotated -> wedge)
    def evo_pic(d, s):
        c = rgba((232, 198, 152), 1.0)
        w = max(2, s // 22)
        d.line([(s * 0.50, s * 0.84), (s * 0.50, s * 0.18)], fill=c, width=w)
        for oy in (0.34, 0.50, 0.66):
            d.line([(s * 0.50, s * oy), (s * 0.26, s * (oy - 0.14))], fill=c, width=w)
            d.line([(s * 0.50, s * oy), (s * 0.74, s * (oy - 0.14))], fill=c, width=w)

    def evo_rot(d, s):
        c = rgba((232, 198, 152), 1.0)
        w = max(2, s // 22)
        d.line([(s * 0.18, s * 0.50), (s * 0.84, s * 0.50)], fill=c, width=w)
        for ox in (0.34, 0.50, 0.66):
            d.line([(s * ox, s * 0.50), (s * (ox - 0.12), s * 0.24)], fill=c, width=w)
            d.line([(s * ox, s * 0.50), (s * (ox - 0.12), s * 0.76)], fill=c, width=w)

    def evo_wdg(d, s):
        c = rgba((216, 138, 86), 1.0)
        d.polygon([(s * 0.16, s * 0.42), (s * 0.16, s * 0.58), (s * 0.86, s * 0.50)], fill=c)
        for ox in (0.30, 0.48, 0.66):
            d.polygon([(s * (ox - 0.10), s * 0.22), (s * (ox + 0.02), s * 0.28), (s * ox, s * 0.48)], fill=c)
            d.polygon([(s * (ox - 0.10), s * 0.78), (s * (ox + 0.02), s * 0.72), (s * ox, s * 0.52)], fill=c)

    uni_icons = {
        "cunei": cuneiform_icon((229, 169, 82), 54),
        "hiero": ankh_mono((224, 184, 76), 54),
        "phoen": make_stroke_glyph(PHOENICIAN_SPEC[0][1], [], (224, 90, 122), 54, 0.088),
        "greek": make_stroke_glyph(greek_specs["ALPHA"][0], [], (122, 155, 255), 54, 0.088),
    }
    mini_icons = {
        "cunei": cuneiform_icon((216, 160, 96), 34),
        "hiero": ankh_mono((216, 174, 82), 34),
        "phoen": make_stroke_glyph(PHOENICIAN_SPEC[0][1], [], (218, 102, 126), 34, 0.095),
        "greek": make_stroke_glyph(greek_specs["ALPHA"][0], [], (220, 206, 186), 34, 0.095),
    }

    return {
        "bgs": bgs,
        "fields": fields,
        "tablet": tablet,
        "hiero_sm": hiero_sm,
        "hiero_lg": hiero_lg,
        "phoen_ivory": phoen_ivory,
        "phoen_gold": phoen_gold,
        "phoen_dark": phoen_dark,
        "greek_dark": greek_dark,
        "oracle": oracle,
        "wen_arr": wen_arr,
        "wen_field": wen_field,
        "evo": [make_ss_sprite(42, evo_pic), make_ss_sprite(42, evo_rot), make_ss_sprite(42, evo_wdg)],
        "uni_icons": uni_icons,
        "mini_icons": mini_icons,
    }


def draw_chrome(draw, fonts: FontBank, chapter: str, region: str, era: str, active_idx: int,
                prog: float, dark: bool, accent, lt: float) -> None:
    fg = (232, 224, 210) if dark else (38, 33, 28)
    muted = (146, 138, 128) if dark else (112, 102, 88)
    line_a = 0.22 if dark else 0.20
    a_in = seg(lt, 0.05, 0.35)
    f_hdr = fonts.get("mono_bold", 12)
    f_sub = fonts.get("mono", 12)
    draw_tracked(draw, (72, 34), f"{chapter}   /   {region}", f_hdr, rgba(fg, 0.85 * a_in), tracking=2.2)
    draw_tracked(draw, (1208, 34), era, f_sub, rgba(accent, 0.95 * a_in), tracking=2.0, align="r")
    rx = lerp(72.0, 1208.0, seg(lt, 0.0, 0.55, ease_out_quint))
    draw.line([(72, 60), (rx, 60)], fill=rgba(fg, line_a), width=1)
    draw.line([(72, 60), (min(rx, 152.0), 60)], fill=rgba(accent, 0.90), width=2)

    # Bottom persistent timeline rail
    ry = 668
    xs = [lerp(106.0, 1174.0, i / 6.0) for i in range(7)]
    draw.line([(72, ry), (1208, ry)], fill=rgba(fg, 0.16), width=1)
    if active_idx < 6:
        head_x = lerp(xs[active_idx], xs[active_idx + 1], clamp01(prog))
    else:
        head_x = lerp(xs[6], 1208.0, clamp01(prog) * 0.7)
    draw.line([(72, ry), (head_x, ry)], fill=rgba(accent, 0.85), width=2)
    f_tick = fonts.get("mono", 10)
    for i, (nx, lbl) in enumerate(zip(xs, ERA_LABELS)):
        is_act = i == active_idx
        is_past = i < active_idx
        if is_act:
            draw.ellipse([nx - 10, ry - 10, nx + 10, ry + 10], outline=rgba(accent, 0.42), width=1)
            draw.ellipse([nx - 5, ry - 5, nx + 5, ry + 5], fill=rgba(accent, 1.0))
        elif is_past:
            draw.ellipse([nx - 3.5, ry - 3.5, nx + 3.5, ry + 3.5], fill=rgba(accent, 0.80))
        else:
            draw.ellipse([nx - 3, ry - 3, nx + 3, ry + 3], fill=rgba(muted, 0.42))
        col_t = accent if is_act else (fg if is_past else muted)
        draw_ascii(draw, (nx, ry + 18), lbl, f_tick, rgba(col_t, 0.95 if is_act else 0.62), anchor="mm")


def render_title(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["obsidian"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    ivory = (242, 233, 216)
    gold = (212, 162, 76)
    verm = (202, 74, 49)
    stone = (164, 152, 136)

    # Subtle architectural Swiss guide grid
    ga = seg(lt, 0.1, 1.0) * 0.06
    for gx in (72, 280, 640, 1000, 1208):
        d.line([(gx, 48), (gx, 672)], fill=rgba(ivory, ga), width=1)
    for gy in (60, 272, 498, 668):
        d.line([(72, gy), (1208, gy)], fill=rgba(ivory, ga), width=1)

    # Gentle floating archival dust specks
    for i in range(22):
        px = (97 * i + lt * (11 + (i % 5) * 3)) % (W - 140) + 70
        py = (173 * i - lt * (6 + (i % 4) * 2)) % (H - 120) + 60
        pa = (0.12 + 0.10 * math.sin(lt * 1.9 + i)) * seg(lt, 0.2, 0.8)
        r = 1.2 + (i % 3) * 0.6
        d.ellipse([px - r, py - r, px + r, py + r], fill=rgba(gold if i % 3 == 0 else ivory, pa))

    # Top 7-era specimen glyph strip
    icons = [
        ("sprite", assets["mini_icons"]["cunei"]),
        ("sprite", assets["mini_icons"]["hiero"]),
        ("sprite", assets["mini_icons"]["phoen"]),
        ("sprite", assets["mini_icons"]["greek"]),
        ("ascii", "A"),
        ("cjk", CJK_WEN),
        ("ascii", "01"),
    ]
    f_ic_s = fonts.get("serif_bold", 26)
    f_ic_m = fonts.get("mono_bold", 19)
    for i, (kind, val) in enumerate(icons):
        cx = 640 + (i - 3) * 86
        cy = 186
        p = seg(lt, 0.25 + i * 0.10, 0.55)
        if p <= 0.01:
            continue
        dy = (1.0 - p) * 14.0
        d.ellipse([cx - 24, cy - 24 + dy, cx + 24, cy + 24 + dy], outline=rgba(gold, 0.26 * p), width=1)
        if kind == "sprite":
            blit_sprite(img, val, cx - 17, cy - 17 + dy, alpha=0.88 * p)
        elif kind == "cjk":
            draw_cjk(d, cx, cy + dy, val, fonts, 24, rgba((232, 218, 194), 0.90 * p), bold=True)
        else:
            f = f_ic_s if val == "A" else f_ic_m
            col = (232, 224, 210) if val == "A" else (78, 214, 198)
            draw_ascii(d, (cx, cy + dy), val, f, rgba(col, 0.92 * p), anchor="mm")

    # Eyebrow & expanding rule
    ep = seg(lt, 0.45, 0.65)
    draw_tracked(d, (640, 238), "A TYPOGRAPHIC CHRONICLE", fonts.get("mono", 14), rgba(gold, 0.92 * ep), tracking=5.2, align="c")
    rp = seg(lt, 0.35, 0.85, ease_out_quint)
    rw = 230.0 * rp
    d.line([(640 - rw, 272), (640 + rw, 272)], fill=rgba(gold, 0.65), width=1)
    if rp > 0.05:
        draw_diamond(d, 640 - rw, 272, 3.0, rgba(verm, rp))
        draw_diamond(d, 640 + rw, 272, 3.0, rgba(verm, rp))

    # Hero title (masked rise)
    f_t1 = fonts.get("serif_bold", 78)
    f_t2 = fonts.get("serif_italic", 82)
    draw_masked_ascii(img, (640, 302), "The History", f_t1, ivory, seg(lt, 0.55, 0.85), align="c", shift=36)
    draw_masked_ascii(img, (632, 392), "of Writing", f_t2, (248, 241, 228), seg(lt, 0.78, 0.88), align="c", shift=36)
    sp = seg(lt, 1.38, 0.38, ease_out_back)
    if sp > 0.01:
        x0, _, x1, _ = text_box(d, "of Writing", f_t2)
        dx = 632 + (x1 - x0) * 0.5 + 16
        sz = 7.5 * sp
        d.rectangle([dx - sz, 460 - sz, dx + sz, 460 + sz], fill=rgba(verm, clamp01(sp)))

    # Bottom rule, subtitle & span badge
    rp2 = seg(lt, 1.05, 0.75, ease_out_quint)
    d.line([(640 - 310 * rp2, 498), (640 + 310 * rp2, 498)], fill=rgba(ivory, 0.25), width=1)
    sub_p = seg(lt, 1.25, 0.70)
    draw_ascii(d, (640, 534 + (1 - sub_p) * 10), "From wet Mesopotamian clay to universal digital code",
               fonts.get("serif", 21), rgba(stone, 0.92 * sub_p), anchor="mm")
    bp = seg(lt, 1.55, 0.65)
    draw_tracked(d, (640, 580), "[  3200 BCE  --  PRESENT   |   5,200 YEARS  ]",
                 fonts.get("mono", 13), rgba(gold, 0.78 * bp), tracking=2.6, align="c")

    # Subtle bottom timeline preview rising near end
    tp = seg(lt, 2.75, 0.75)
    if tp > 0.01:
        ry = lerp(700, 668, tp)
        d.line([(72, ry), (1208, ry)], fill=rgba(ivory, 0.16 * tp), width=1)
        for i in range(7):
            nx = lerp(106.0, 1174.0, i / 6.0)
            d.ellipse([nx - 2.5, ry - 2.5, nx + 2.5, ry + 2.5], fill=rgba(gold, 0.45 * tp))

    # Corner archival crop ticks
    ca = seg(lt, 0.15, 0.6) * 0.45
    for cx, cy, sx, sy in ((52, 40, 1, 1), (1228, 40, -1, 1), (52, 680, 1, -1), (1228, 680, -1, -1)):
        d.line([(cx, cy), (cx + sx * 16, cy)], fill=rgba(gold, ca), width=1)
        d.line([(cx, cy), (cx, cy + sy * 16)], fill=rgba(gold, ca), width=1)

    # Opening fade from black
    if lt < 0.45:
        fade = ease_out_cubic(lt / 0.45)
        arr = (np.asarray(img, dtype=np.float32) * fade).astype(np.uint8)
        return arr
    return np.asarray(img, dtype=np.uint8)


# Cuneiform sign stroke sets: list of ("w", dx, dy, angle, length, hw) or ("k", dx, dy, sz)
CUNEI_SIGNS = [
    # Row 0: Numerals + SHE (barley) + DINGIR (sky god)
    [("w", -26, -24, 1.57, 48, 11), ("w", -6, -24, 1.57, 48, 11), ("w", 14, -24, 1.57, 48, 11), ("k", 32, 0, 17)],
    [("w", -34, 0, 0.0, 66, 11), ("w", -22, -22, 0.72, 26, 9), ("w", -2, -22, 0.72, 26, 9), ("w", 18, -22, 0.72, 26, 9),
     ("w", -22, 22, -0.72, 26, 9), ("w", 2, 22, -0.72, 26, 9)],
    [("w", -36, 0, 0.0, 72, 11), ("w", 0, -34, 1.57, 68, 11), ("w", -25, -24, 0.76, 68, 10), ("w", -25, 24, -0.76, 68, 10)],
    # Row 1: A (water U+12000) + SAG (head) + LUGAL (king)
    [("w", -30, -28, 1.57, 56, 12), ("w", -10, -28, 1.57, 56, 12), ("w", 14, -28, 1.57, 30, 10), ("w", 14, 4, 1.57, 28, 10), ("w", 32, -28, 1.57, 56, 12)],
    [("w", -34, -18, 0.0, 56, 10), ("w", -34, 18, 0.0, 56, 10), ("w", -26, -26, 1.57, 52, 11), ("w", 18, -28, 1.57, 56, 11), ("k", -4, 0, 18)],
    [("w", -34, -24, 0.0, 64, 10), ("w", -34, 0, 0.0, 64, 10), ("w", -34, 24, 0.0, 64, 10), ("w", -14, -28, 1.57, 56, 11), ("w", 20, -28, 1.57, 56, 12)],
    # Row 2: KI (earth) + EN (lord) + tally sum
    [("k", -24, -12, 17), ("k", -24, 14, 17), ("w", -6, -24, 0.0, 44, 10), ("w", -6, 20, 0.0, 44, 10), ("w", 28, -28, 1.57, 56, 11)],
    [("w", -32, -24, 1.57, 48, 10), ("w", -32, -16, 0.0, 64, 10), ("w", -32, 14, 0.0, 64, 10), ("w", 0, -26, 1.57, 52, 10), ("w", 26, -26, 1.57, 52, 11)],
    [("k", -28, -10, 18), ("k", -10, -10, 18), ("k", 8, -10, 18), ("w", 28, -26, 1.57, 52, 11), ("w", -30, 18, 0.0, 48, 9)],
]
CUNEI_NAMES = ["30+10", "SHE / BARLEY", "DINGIR / GOD", "A / WATER", "SAG / HEAD", "LUGAL / KING", "KI / EARTH", "EN / LORD", "TOTAL"]


def render_cuneiform(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["vitrine"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    ivory = (244, 233, 214)
    clay_hi = (218, 142, 88)
    terra = (182, 82, 51)
    muted = (196, 178, 154)

    draw_chrome(d, fonts, "CHAPTER 01", "MESOPOTAMIA", "c. 3200 BCE", 0, lt / 5.5, True, clay_hi, lt)

    # Left typography
    f_yr = fonts.get("serif_bold", 68)
    draw_masked_ascii(img, (72, 108), "~3200", f_yr, clay_hi, seg(lt, 0.10, 0.65), shift=28)
    yx0, _, yx1, _ = text_box(d, "~3200", f_yr)
    draw_tracked(d, (72 + (yx1 - yx0) + 12, 146), "BCE", fonts.get("mono_bold", 20),
                 rgba(muted, 0.90 * seg(lt, 0.25, 0.50)), tracking=2.5)

    f_h = fonts.get("serif_bold", 42)
    draw_masked_ascii(img, (72, 198), "Sumerian", f_h, ivory, seg(lt, 0.22, 0.65), shift=26)
    draw_masked_ascii(img, (72, 246), "Cuneiform", f_h, ivory, seg(lt, 0.34, 0.65), shift=26)
    rp = seg(lt, 0.42, 0.50)
    d.line([(72, 314), (72 + 124 * rp, 314)], fill=rgba(terra, 0.95), width=3)

    body = [
        "Born in Uruk to tally grain and silver.",
        "A cut reed stylus pressed triangular",
        "wedges into damp alluvial river clay.",
    ]
    f_b = fonts.get("serif", 19)
    for i, line in enumerate(body):
        bp = seg(lt, 0.52 + i * 0.14, 0.55)
        draw_ascii(d, (72, 338 + i * 31 + (1 - bp) * 8), line, f_b, rgba(muted, 0.92 * bp))

    # Archival metadata box
    mp = seg(lt, 0.88, 0.60)
    if mp > 0.01:
        draw_rrect(d, (72, 462, 520, 588), 4, fill=rgba((44, 32, 23), 0.72 * mp), outline=rgba(clay_hi, 0.35 * mp), width=1)
        specs = [("SCRIPT", "LOGOSYLLABIC"), ("MEDIUM", "WET CLAY & REED STYLUS"), ("ORIGIN", "URUK, LOWER MESOPOTAMIA")]
        for i, (k, v) in enumerate(specs):
            sy = 486 + i * 34
            draw_tracked(d, (92, sy), k, fonts.get("mono_bold", 12), rgba(clay_hi, 0.90 * mp), tracking=1.8)
            draw_ascii(d, (206, sy), v, fonts.get("mono", 12), rgba(ivory, 0.84 * mp))
            if i < 2:
                d.line([(92, sy + 24), (500, sy + 24)], fill=rgba(clay_hi, 0.14 * mp), width=1)

    # Right clay tablet showcase
    tp = seg(lt, 0.12, 0.70, ease_out_quint)
    tx, ty = 626, 114 + (1.0 - tp) * 18.0
    tw, th = 536, 392
    blit_sprite(img, assets["tablet"], tx - 24, ty - 24, alpha=tp)

    # Carved accounting register rules
    rl = seg(lt, 0.45, 0.55)
    if rl > 0.01:
        for ry in (ty + 132, ty + 258):
            d.line([(tx + 30, ry), (tx + 30 + (tw - 60) * rl, ry)], fill=rgba((58, 36, 18), 0.58 * tp), width=2)
            d.line([(tx + 30, ry + 2), (tx + 30 + (tw - 60) * rl, ry + 2)], fill=rgba((238, 206, 162), 0.42 * tp), width=1)
        for rx in (tx + 188, tx + 348):
            d.line([(rx, ty + 24), (rx, ty + 24 + (th - 48) * rl)], fill=rgba((58, 36, 18), 0.45 * tp), width=1)

    # Stamp cuneiform signs progressively & track active reed stylus target
    stylus_pt = None
    stylus_dip = 0.0
    flat_idx = 0
    total_wedges = sum(len(s) for s in CUNEI_SIGNS)
    stamp_start, stamp_span = 0.65, 3.85
    f_cn = fonts.get("mono", 9)

    for si, sign in enumerate(CUNEI_SIGNS):
        col_i, row_i = si % 3, si // 3
        cx = tx + 108 + col_i * 160
        cy = ty + 74 + row_i * 124
        sign_t0 = stamp_start + (flat_idx / total_wedges) * stamp_span
        for wspec in sign:
            wt = stamp_start + (flat_idx / total_wedges) * stamp_span
            wp = clamp01((lt - wt) / 0.10)
            if wp > 0.0:
                if wspec[0] == "w":
                    _, dx, dy, ang, ln, hw = wspec
                    sc = 0.55 + 0.45 * ease_out_cubic(wp)
                    draw_wedge(d, cx + dx, cy + dy, ang, ln * sc, hw * sc, alpha=wp * tp)
                    wx, wy = cx + dx, cy + dy
                else:
                    _, dx, dy, sz = wspec
                    sc = 0.55 + 0.45 * ease_out_cubic(wp)
                    draw_winkel(d, cx + dx, cy + dy, sz * sc, alpha=wp * tp)
                    wx, wy = cx + dx, cy + dy
                if lt >= wt - 0.07 and lt <= wt + 0.16:
                    stylus_pt = (wx, wy)
                    stylus_dip = math.sin(clamp01((lt - (wt - 0.04)) / 0.14) * math.pi)
            flat_idx += 1
        la = seg(lt, sign_t0 + 0.18, 0.35)
        draw_ascii(d, (cx, cy + 44), CUNEI_NAMES[si], f_cn, rgba((58, 36, 18), 0.68 * la * tp), anchor="mm")

    # Animated bevel-cut reed stylus stamping the active wedge
    if lt >= stamp_start - 0.15 and lt <= stamp_start + stamp_span + 0.45:
        if stylus_pt is None:
            p_end = clamp01((lt - stamp_start) / stamp_span)
            stylus_pt = (lerp(tx + 90, tx + 470, p_end), lerp(ty + 60, ty + 350, p_end))
        sx, sy = stylus_pt[0] + (1.0 - stylus_dip) * 14.0, stylus_pt[1] - (1.0 - stylus_dip) * 20.0
        sa = clamp01((lt - (stamp_start - 0.15)) / 0.25) * clamp01(((stamp_start + stamp_span + 0.45) - lt) / 0.35)
        ang = -0.68
        ux, uy = math.cos(ang), math.sin(ang)
        px, py = -uy, ux
        # Shadow
        d.line([(sx + 6, sy + 14), (sx + ux * 165 + 14, sy + uy * 165 + 24)], fill=rgba((20, 11, 5), 0.34 * sa), width=14)
        # Bevel tip + shaft
        tip = [(sx, sy), (sx + ux * 20 + px * 5, sy + uy * 20 + py * 5), (sx + ux * 20 - px * 6, sy + uy * 20 - py * 6)]
        shaft = [(sx + ux * 18 + px * 6, sy + uy * 18 + py * 6), (sx + ux * 18 - px * 6, sy + uy * 18 - py * 6),
                 (sx + ux * 195 - px * 8, sy + uy * 195 - py * 8), (sx + ux * 195 + px * 8, sy + uy * 195 + py * 8)]
        d.polygon(shaft, fill=rgba((214, 174, 116), sa), outline=rgba((96, 64, 34), sa))
        d.line([(sx + ux * 20 - px * 2, sy + uy * 20 - py * 2), (sx + ux * 192 - px * 3, sy + uy * 192 - py * 3)],
               fill=rgba((246, 220, 174), 0.65 * sa), width=3)
        d.polygon(tip, fill=rgba((144, 98, 52), sa), outline=rgba((62, 38, 18), sa))

    # Bottom 3-step abstraction strip (barley sign)
    ep = seg(lt, 1.4, 0.65)
    if ep > 0.01:
        labels = ["PICTOGRAM", "ROTATED 90 DEG", "ABSTRACT WEDGE"]
        dates = ["c. 3300 BCE", "c. 2800 BCE", "c. 2400 BCE"]
        for i in range(3):
            bx = tx + i * 186
            by = 532 + (1 - ep) * 10
            draw_rrect(d, (bx, by, bx + 164, by + 80), 4, fill=rgba((42, 30, 21), 0.82 * ep), outline=rgba(clay_hi, 0.30 * ep))
            blit_sprite(img, assets["evo"][i], bx + 12, by + 19, alpha=ep)
            draw_ascii(d, (bx + 62, by + 26), labels[i], fonts.get("mono_bold", 9), rgba(ivory, 0.90 * ep))
            draw_ascii(d, (bx + 62, by + 44), dates[i], fonts.get("mono", 9), rgba(clay_hi, 0.85 * ep))
            if i < 2:
                draw_arrow_h(d, bx + 168, bx + 182, by + 40, rgba(clay_hi, 0.78 * ep), width=2, head=5)

    return np.asarray(img, dtype=np.uint8)


def render_hieroglyph(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["papyrus"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    kohl = (29, 24, 21)
    lapis = (27, 73, 120)
    carn = (168, 55, 40)
    gold = (196, 146, 40)
    ink_sub = (64, 53, 41)

    draw_chrome(d, fonts, "CHAPTER 02", "NILE VALLEY", "c. 3000 BCE", 1, lt / 5.5, False, lapis, lt)

    # Left double-bordered papyrus stela frame
    fp = seg(lt, 0.08, 0.60)
    draw_rrect(d, (72, 98, 566, 518), 4, fill=rgba((244, 232, 202), 0.56 * fp), outline=rgba(carn, 0.78 * fp), width=2)
    draw_rrect(d, (80, 106, 558, 510), 2, outline=rgba(kohl, 0.42 * fp), width=1)
    for rx in (216, 422):
        d.line([(rx, 118), (rx, 498)], fill=rgba(carn, 0.55 * fp), width=2)

    # Left & right vertical scribe columns
    left_col = [("reed", "i"), ("water", "n"), ("bread", "t"), ("mouth", "r")]
    right_col = [("papyrus", "wadj"), ("house", "pr"), ("akhet", "akhet"), ("feather", "maat")]
    f_gl = fonts.get("mono", 10)
    for i, (gn, tr) in enumerate(left_col):
        gp = seg(lt, 0.35 + i * 0.22, 0.45, ease_out_back)
        cy = 160 + i * 94
        blit_sprite(img, assets["hiero_sm"][gn], 148 - 29, cy - 29 + (1 - clamp01(gp)) * 10, alpha=clamp01(gp))
        draw_ascii(d, (148, cy + 36), tr.upper(), f_gl, rgba(ink_sub, 0.68 * clamp01(gp)), anchor="mm")
    for i, (gn, tr) in enumerate(right_col):
        gp = seg(lt, 0.55 + i * 0.22, 0.45, ease_out_back)
        cy = 160 + i * 94
        blit_sprite(img, assets["hiero_sm"][gn], 490 - 29, cy - 29 + (1 - clamp01(gp)) * 10, alpha=clamp01(gp))
        draw_ascii(d, (490, cy + 36), tr.upper(), f_gl, rgba(ink_sub, 0.68 * clamp01(gp)), anchor="mm")

    # Center Royal Cartouche (shen enclosure)
    cp = seg(lt, 0.25, 0.70, ease_out_quint)
    if cp > 0.01:
        draw_rrect(d, (244, 122, 394, 476), 74, fill=rgba((250, 242, 220), 0.72 * cp), outline=rgba(gold, 0.96 * cp), width=7)
        draw_rrect(d, (252, 130, 386, 468), 66, outline=rgba(lapis, 0.90 * cp), width=2)
        draw_rrect(d, (232, 476, 406, 492), 6, fill=rgba(gold, 0.96 * cp), outline=rgba(kohl, 0.75 * cp), width=1)
        d.line([(244, 484), (394, 484)], fill=rgba(carn, 0.80 * cp), width=2)

    hero_glyphs = ["ra", "wedjat", "ankh", "scarab"]
    for i, gn in enumerate(hero_glyphs):
        gp = seg(lt, 0.55 + i * 0.34, 0.52, ease_out_back)
        cy = 178 + i * 78
        shimmer = 1.0 + 0.06 * math.sin(lt * 2.8 - i * 0.9)
        if gp > 0.01:
            blit_sprite(img, assets["hiero_lg"][gn], 319 - 37, cy - 37 + (1 - clamp01(gp)) * 12, alpha=clamp01(gp))
            if shimmer > 1.04:
                d.ellipse([319 - 34, cy - 34, 319 + 34, cy + 34], outline=rgba(gold, 0.22), width=1)

    # 3-tier semantic legend strip
    lp = seg(lt, 1.5, 0.55)
    legend = [("LOGOGRAM", "WHOLE WORD", lapis), ("PHONOGRAM", "CONSONANT", carn), ("DETERMINATIVE", "CATEGORY", gold)]
    for i, (t1, t2, col) in enumerate(legend):
        bx = 72 + i * 168
        draw_rrect(d, (bx, 540, bx + 158, 610), 4, fill=rgba((247, 238, 212), 0.85 * lp), outline=rgba(col, 0.65 * lp), width=1)
        d.rectangle([bx + 12, 554, bx + 22, 596], fill=rgba(col, 0.95 * lp))
        draw_ascii(d, (bx + 32, 558), t1, fonts.get("mono_bold", 10), rgba(kohl, 0.92 * lp))
        draw_ascii(d, (bx + 32, 577), t2, fonts.get("mono", 10), rgba(ink_sub, 0.78 * lp))

    # Right typography column
    f_yr = fonts.get("serif_bold", 68)
    draw_masked_ascii(img, (620, 106), "~3000", f_yr, lapis, seg(lt, 0.12, 0.65), shift=28)
    yx0, _, yx1, _ = text_box(d, "~3000", f_yr)
    draw_tracked(d, (620 + (yx1 - yx0) + 12, 144), "BCE", fonts.get("mono_bold", 20),
                 rgba(carn, 0.92 * seg(lt, 0.26, 0.50)), tracking=2.5)
    f_h = fonts.get("serif_bold", 42)
    draw_masked_ascii(img, (620, 196), "Egyptian", f_h, kohl, seg(lt, 0.24, 0.65), shift=26)
    draw_masked_ascii(img, (620, 244), "Hieroglyphs", f_h, kohl, seg(lt, 0.36, 0.65), shift=26)

    rp = seg(lt, 0.45, 0.50)
    d.line([(620, 310), (620 + 180 * rp, 310)], fill=rgba(carn, 0.92), width=2)
    d.line([(620, 316), (620 + 125 * rp, 316)], fill=rgba(gold, 0.92), width=2)

    body = [
        "Sacred carved words -- medu netjer --",
        "paired vivid pictograms with phonetic",
        "sounds across stone temples and papyrus.",
    ]
    for i, line in enumerate(body):
        bp = seg(lt, 0.54 + i * 0.14, 0.55)
        draw_ascii(d, (620, 336 + i * 31 + (1 - bp) * 8), line, fonts.get("serif", 19), rgba(ink_sub, 0.95 * bp))

    # Rosetta Stone Tri-Script comparison card
    rsp = seg(lt, 1.35, 0.65)
    if rsp > 0.01:
        rx0, ry0, rx1, ry1 = 620, 446, 1208, 610
        draw_rrect(d, (rx0, ry0, rx1, ry1), 6, fill=rgba((42, 44, 48), 0.96 * rsp), outline=rgba(gold, 0.65 * rsp), width=1)
        draw_tracked(d, (rx0 + 20, ry0 + 14), "ROSETTA STONE  --  196 BCE", fonts.get("mono_bold", 11), rgba((238, 214, 160), 0.95 * rsp), tracking=1.6)
        draw_tracked(d, (rx1 - 20, ry0 + 14), "DECIPHERED 1822", fonts.get("mono", 10), rgba((180, 194, 210), 0.80 * rsp), tracking=1.4, align="r")
        bands = [
            ("HIEROGLYPHIC", "SACRED DECREE", gold, 0),
            ("DEMOTIC", "EVERYDAY SCRIPT", (196, 178, 152), 1),
            ("ANCIENT GREEK", "KEY TO DECODING", (128, 184, 224), 2),
        ]
        scan_x = lerp(rx0 + 190, rx1 - 26, (lt * 0.42) % 1.0)
        for bi, (bn, bs, bc, kind) in enumerate(bands):
            by = ry0 + 44 + bi * 38
            bp = seg(lt, 1.55 + bi * 0.22, 0.45)
            d.rectangle([rx0 + 18, by, rx1 - 18, by + 30], fill=rgba((29, 31, 35), 0.85 * bp), outline=rgba(bc, 0.28 * bp))
            draw_ascii(d, (rx0 + 28, by + 8), bn, fonts.get("mono_bold", 10), rgba(bc, 0.95 * bp))
            # Miniature decorative script texture marks
            mx0, mx1 = rx0 + 188, rx1 - 150
            if kind == 0:
                for k in range(14):
                    kx = mx0 + k * 17
                    if k % 3 == 0:
                        d.ellipse([kx, by + 10, kx + 9, by + 19], outline=rgba(bc, 0.72 * bp), width=1)
                    elif k % 3 == 1:
                        d.rectangle([kx + 1, by + 11, kx + 8, by + 19], fill=rgba(bc, 0.58 * bp))
                    else:
                        d.polygon([(kx + 4, by + 9), (kx + 9, by + 20), (kx, by + 20)], outline=rgba(bc, 0.72 * bp))
            elif kind == 1:
                pts = [(mx0 + k * 7, by + 15 + math.sin(k * 1.45) * 4.5 + math.cos(k * 0.6) * 2) for k in range(34)]
                d.line(pts, fill=rgba(bc, 0.65 * bp), width=2)
            else:
                draw_tracked(d, (mx0, by + 9), "BASILEVONTOS PTOLEMAIOV", fonts.get("mono", 10), rgba(bc, 0.78 * bp), tracking=0.8)
            draw_ascii(d, (rx1 - 26, by + 9), bs, fonts.get("mono", 9), rgba((185, 190, 198), 0.65 * bp), anchor="rt")
        d.line([(scan_x, ry0 + 42), (scan_x, ry1 - 12)], fill=rgba(gold, 0.28 * rsp), width=2)

    return np.asarray(img, dtype=np.uint8)


def render_phoenician(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["tyrian"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    ivory = (242, 234, 223)
    gold = (214, 164, 78)
    crimson = (196, 55, 91)
    lav = (198, 188, 210)

    # Subtle nautical compass rhumb arcs in backdrop
    ca = seg(lt, 0.1, 0.8) * 0.08
    for r in (190, 310, 440):
        d.ellipse([1090 - r, 580 - r, 1090 + r, 580 + r], outline=rgba(gold, ca), width=1)
    for ang in range(130, 260, 18):
        rad = math.radians(ang)
        d.line([(1090, 580), (1090 + math.cos(rad) * 520, 580 + math.sin(rad) * 520)], fill=rgba(gold, ca * 0.7), width=1)

    draw_chrome(d, fonts, "CHAPTER 03", "LEVANT & MEDITERRANEAN", "c. 1050 BCE", 2, lt / 5.0, True, gold, lt)

    # Top header row
    f_yr = fonts.get("serif_bold", 54)
    draw_masked_ascii(img, (72, 86), "~1050", f_yr, gold, seg(lt, 0.08, 0.55), shift=22)
    yx0, _, yx1, _ = text_box(d, "~1050", f_yr)
    draw_tracked(d, (72 + (yx1 - yx0) + 10, 114), "BCE", fonts.get("mono_bold", 17), rgba(crimson, 0.95 * seg(lt, 0.2, 0.45)), tracking=2.2)
    draw_masked_ascii(img, (72, 154), "Phoenician Alphabet", fonts.get("serif_bold", 34), ivory, seg(lt, 0.18, 0.60), shift=20)

    # Right editorial lines & compression meter
    for i, line in enumerate([
        "Seafaring merchants trimmed thousands of signs",
        "to 22 consonant letters -- built for speed and trade.",
    ]):
        bp = seg(lt, 0.28 + i * 0.14, 0.50)
        draw_ascii(d, (592, 92 + i * 28), line, fonts.get("serif", 18), rgba(lav, 0.92 * bp))

    cmp_p = seg(lt, 0.85, 1.35, ease_in_out_cubic)
    bx0, bx1, by = 592, 1208, 166
    draw_rrect(d, (bx0, by, bx1, by + 32), 4, fill=rgba((38, 33, 56), 0.90), outline=rgba(gold, 0.28))
    bar_w = lerp(bx1 - bx0 - 8, 124.0, cmp_p)
    bar_col = lerp_rgb((108, 92, 134), crimson, cmp_p)
    draw_rrect(d, (bx0 + 4, by + 4, bx0 + 4 + bar_w, by + 28), 3, fill=rgba(bar_col, 0.92))
    cnt = int(round(lerp(1000, 22, cmp_p)))
    draw_ascii(d, (bx0 + 14, by + 16), f"{cnt} SIGNS" if cmp_p < 0.92 else "22 LETTERS",
               fonts.get("mono_bold", 12), rgba(ivory, 0.96), anchor="lm")
    draw_tracked(d, (bx1 - 12, by + 16), "98% COMPRESSION", fonts.get("mono", 10),
                 rgba(gold, 0.90 * clamp01((cmp_p - 0.5) * 2.0)), tracking=1.4, align="r")

    # RTL indicator
    rtl_p = seg(lt, 0.40, 0.65)
    draw_tracked(d, (1206, 224), "22-LETTER ABJAD   --   READ RIGHT TO LEFT", fonts.get("mono_bold", 11),
                 rgba(gold, 0.88 * rtl_p), tracking=2.0, align="r")
    draw_arrow_h(d, 742, lerp(742, 74, rtl_p), 230, rgba(gold, 0.72 * rtl_p), width=1, head=6)

    # 2 x 11 authentic right-to-left Phoenician Abjad grid
    active_hi = int(((lt - 0.5) * 5.2)) % 22 if lt > 0.5 else -1
    f_num = fonts.get("mono", 9)
    f_nm = fonts.get("mono_bold", 10)
    for idx, (name, _, _) in enumerate(PHOENICIAN_SPEC):
        row = idx // 11
        col_rtl = 10 - (idx % 11)
        tx = 74 + col_rtl * 104
        ty = 254 + row * 130
        tp = seg(lt, 0.42 + idx * 0.085, 0.36, ease_out_back)
        if tp <= 0.01:
            continue
        is_hi = idx == active_hi or name in ("ALF", "BET", "MEM", "AIN") and lt > 3.2
        dy = (1.0 - clamp01(tp)) * 16.0
        bg_c = (64, 30, 52) if is_hi else (35, 31, 51)
        bd_c = gold if is_hi else (130, 118, 152)
        draw_rrect(d, (tx, ty + dy, tx + 92, ty + 114 + dy), 5,
                   fill=rgba(bg_c, 0.90 * clamp01(tp)), outline=rgba(bd_c, (0.85 if is_hi else 0.30) * clamp01(tp)), width=1)
        draw_ascii(d, (tx + 82, ty + 10 + dy), f"{idx + 1:02d}", f_num, rgba(gold if is_hi else lav, 0.58 * clamp01(tp)), anchor="rt")
        spr = assets["phoen_gold"][name] if is_hi else assets["phoen_ivory"][name]
        blit_sprite(img, spr, tx + 22, ty + 28 + dy, alpha=clamp01(tp))
        draw_ascii(d, (tx + 46, ty + 96 + dy), name, f_nm, rgba(gold if is_hi else ivory, 0.88 * clamp01(tp)), anchor="mm")

    # Bottom Mediterranean East-to-West trade route arcs
    ports = [
        ("CARTHAGE", 180, 588),
        ("ROME", 374, 566),
        ("ATHENS", 576, 580),
        ("RHODES", 748, 594),
        ("CYPRUS", 914, 582),
        ("BYBLOS / TYRE", 1104, 574),
    ]
    d.line([(74, 540), (1206, 540)], fill=rgba(gold, 0.20), width=1)
    draw_tracked(d, (74, 524), "MARITIME DIFFUSION ACROSS THE MEDITERRANEAN", fonts.get("mono", 10),
                 rgba(lav, 0.65 * seg(lt, 1.4, 0.5)), tracking=1.6)
    for k in range(len(ports) - 1, 0, -1):
        step = (len(ports) - 1) - k
        ap = seg(lt, 1.85 + step * 0.34, 0.50)
        if ap <= 0.01:
            continue
        x0, y0 = ports[k][1], ports[k][2]
        x1, y1 = ports[k - 1][1], ports[k - 1][2]
        n_pts = max(2, int(20 * ap))
        pts = []
        for s in range(n_pts + 1):
            u = (s / 20.0)
            px = lerp(x0, x1, u)
            py = lerp(y0, y1, u) - math.sin(u * math.pi) * 28.0
            pts.append((px, py))
        d.line(pts, fill=rgba(gold if step < 4 else crimson, 0.82), width=2, joint="curve")
        draw.ellipse if False else d.ellipse([pts[-1][0] - 3, pts[-1][1] - 3, pts[-1][0] + 3, pts[-1][1] + 3], fill=rgba(ivory, 0.95))

    for k, (pname, px, py) in enumerate(ports):
        step = (len(ports) - 1) - k
        np_ = seg(lt, 1.65 + step * 0.30, 0.40)
        if np_ <= 0.01:
            continue
        origin = k == len(ports) - 1
        d.ellipse([px - 8, py - 8, px + 8, py + 8], outline=rgba(crimson if origin else gold, 0.45 * np_), width=1)
        d.ellipse([px - 4, py - 4, px + 4, py + 4], fill=rgba(crimson if origin else gold, np_))
        draw_ascii(d, (px, py + 20), pname, fonts.get("mono_bold" if origin else "mono", 10),
                   rgba(ivory if origin else lav, 0.90 * np_), anchor="mm")

    return np.asarray(img, dtype=np.uint8)


def render_classical(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["travertine"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    basalt = (29, 28, 26)
    stone = (118, 110, 98)
    pomp = (162, 52, 38)
    marble_hi = (252, 248, 240)

    # Subtle carved ashlar stone courses
    for sy in (210, 390, 560):
        d.line([(0, sy), (W, sy)], fill=rgba((140, 130, 116), 0.14), width=1)
        d.line([(0, sy + 1), (W, sy + 1)], fill=rgba(marble_hi, 0.40), width=1)

    draw_chrome(d, fonts, "CHAPTER 04", "GREECE & ROME", "c. 800 BCE - 100 CE", 3, lt / 5.5, False, pomp, lt)

    # Left typography
    draw_tracked(d, (72, 102), "~800 BCE  --  100 CE", fonts.get("mono_bold", 14),
                 rgba(pomp, 0.95 * seg(lt, 0.08, 0.45)), tracking=2.0)
    f_h = fonts.get("serif_bold", 40)
    draw_masked_ascii(img, (72, 134), "Greek Vowels &", f_h, basalt, seg(lt, 0.18, 0.60), shift=24)
    draw_masked_ascii(img, (72, 182), "Roman Capitals", f_h, basalt, seg(lt, 0.30, 0.60), shift=24)
    d.line([(72, 244), (72 + 148 * seg(lt, 0.38, 0.50), 244)], fill=rgba(pomp, 0.92), width=2)

    body = [
        "Greeks adapted Phoenician signs and",
        "introduced true vowels -- A, E, I, O, U.",
        "Roman masons perfected monumental",
        "serifs guided by square and compass.",
    ]
    for i, line in enumerate(body):
        bp = seg(lt, 0.48 + i * 0.12, 0.50)
        draw_ascii(d, (72, 264 + i * 28 + (1 - bp) * 8), line, fonts.get("serif", 18), rgba((66, 61, 54), 0.95 * bp))

    # Evolution table: Phoenician -> Greek -> Roman
    ep = seg(lt, 0.92, 0.55)
    if ep > 0.01:
        draw_rrect(d, (72, 400, 502, 612), 4, fill=rgba((247, 242, 232), 0.85 * ep), outline=rgba(stone, 0.45 * ep), width=1)
        cols = [(146, "PHOENICIAN"), (286, "GREEK"), (428, "ROMAN")]
        for cx, chdr in cols:
            draw_ascii(d, (cx, 420), chdr, fonts.get("mono_bold", 10), rgba(stone, 0.88 * ep), anchor="mm")
        d.line([(92, 434), (482, 434)], fill=rgba(stone, 0.30 * ep), width=1)
        rows = [("ALF", "ALPHA", "A", True), ("MEM", "MU", "M", False), ("AIN", "OMICRON", "O", True)]
        f_rom = fonts.get("serif_bold", 34)
        for ri, (pk, gk, rl, is_v) in enumerate(rows):
            rp = seg(lt, 1.15 + ri * 0.30, 0.45)
            ry = 468 + ri * 56
            blit_sprite(img, assets["phoen_dark"][pk], 146 - 19, ry - 19, alpha=rp)
            draw_arrow_h(d, 192, 238, ry, rgba(stone, 0.65 * rp), width=1, head=5)
            blit_sprite(img, assets["greek_dark"][gk], 286 - 19, ry - 19, alpha=rp)
            draw_arrow_h(d, 334, 380, ry, rgba(pomp if is_v else stone, 0.72 * rp), width=1, head=5)
            draw_ascii(d, (428, ry), rl, f_rom, rgba(pomp if is_v else basalt, 0.96 * rp), anchor="mm")
            if is_v:
                draw_ascii(d, (466, ry), "V", fonts.get("mono_bold", 9), rgba(pomp, 0.78 * rp), anchor="mm")
            if ri < 2:
                d.line([(96, ry + 28), (478, ry + 28)], fill=rgba(stone, 0.16 * ep), width=1)

    # Right showcase: Trajanic Square & Compass Geometric Construction Plate
    pp = seg(lt, 0.16, 0.60)
    px0, py0, px1, py1 = 548, 102, 1208, 444
    draw_rrect(d, (px0, py0, px1, py1), 4, fill=rgba((248, 244, 236), 0.76 * pp), outline=rgba(stone, 0.48 * pp), width=1)
    draw_tracked(d, (878, py0 + 18), "SQUARE & COMPASS PROPORTIONS   /   RATIO 1 : 10",
                 fonts.get("mono_bold", 11), rgba(stone, 0.90 * pp), tracking=1.6, align="c")

    f_big = fonts.get("serif", 158)
    letters = [("A", 1.0), ("O", 1.0), ("M", 1.0)]
    for i, (ch, _) in enumerate(letters):
        sx = 579 + i * 206
        sy = 152
        sw = 186
        gp = seg(lt, 0.42 + i * 0.30, 0.65, ease_out_quint)
        # Construction square & diagonals
        d.rectangle([sx, sy, sx + sw, sy + sw], outline=rgba(pomp, 0.40 * gp), width=1)
        d.line([(sx, sy), (sx + sw * gp, sy + sw * gp)], fill=rgba(pomp, 0.22 * gp), width=1)
        d.line([(sx + sw, sy), (sx + sw * (1 - gp), sy + sw * gp)], fill=rgba(pomp, 0.22 * gp), width=1)
        d.line([(sx + sw * 0.5, sy - 10), (sx + sw * 0.5, sy + sw + 10)], fill=rgba(stone, 0.28 * gp), width=1)
        d.line([(sx - 8, sy + sw * 0.5), (sx + sw + 8, sy + sw * 0.5)], fill=rgba(stone, 0.28 * gp), width=1)
        # Animated compass circle arc
        end_ang = int(-90 + 360 * gp)
        if end_ang > -88:
            d.arc([sx + 4, sy + 4, sx + sw - 4, sy + sw - 4], -90, end_ang, fill=rgba(pomp, 0.48), width=1)
        # Monumental letter with subtle carved shadow
        lp = seg(lt, 0.78 + i * 0.30, 0.55)
        if lp > 0.01:
            draw_ascii(d, (sx + sw * 0.5 + 2, sy + sw * 0.5 + 2), ch, f_big, rgba(marble_hi, 0.90 * lp), anchor="mm")
            draw_ascii(d, (sx + sw * 0.5, sy + sw * 0.5), ch, f_big, rgba(basalt, 0.95 * lp), anchor="mm")
            # Tiny serif bracket callout rings
            if ch in ("A", "M"):
                for rx in (sx + 28, sx + sw - 28):
                    d.ellipse([rx - 10, sy + sw - 38, rx + 10, sy + sw - 18], outline=rgba(pomp, 0.72 * lp), width=1)
        draw_ascii(d, (sx + sw * 0.5, sy + sw + 16), f"1 : 1  [{ch}]", fonts.get("mono", 10), rgba(stone, 0.80 * gp), anchor="mm")

    # 5 Vowel medallions
    draw_tracked(d, (600, 398), "GREEK VOWELS:", fonts.get("mono_bold", 11), rgba(pomp, 0.92 * seg(lt, 1.7, 0.4)), tracking=1.4)
    for vi, vw in enumerate("AEIOU"):
        vp = seg(lt, 1.85 + vi * 0.14, 0.42, ease_out_back)
        vx = 786 + vi * 82
        vy = 404
        if vp > 0.01:
            r = 18 * clamp01(vp)
            d.ellipse([vx - r, vy - r, vx + r, vy + r], fill=rgba(pomp, 0.92 * clamp01(vp)))
            draw_ascii(d, (vx, vy), vw, fonts.get("serif_bold", 20), rgba(marble_hi, clamp01(vp)), anchor="mm")

    # Bottom Carved Stone Plaque: SENATVS . POPVLVSQVE . ROMANVS
    qp = seg(lt, 1.35, 0.55)
    qx0, qy0, qx1, qy1 = 548, 472, 1208, 612
    d.rectangle([qx0, qy0, qx1, qy1], fill=rgba((224, 217, 204), 0.96 * qp), outline=rgba(stone, 0.72 * qp), width=2)
    d.line([(qx0 + 8, qy0 + 8), (qx1 - 8, qy0 + 8), (qx1 - 8, qy1 - 8)], fill=rgba((146, 138, 124), 0.65 * qp), width=2)
    d.line([(qx0 + 8, qy0 + 8), (qx0 + 8, qy1 - 8), (qx1 - 8, qy1 - 8)], fill=rgba(marble_hi, 0.85 * qp), width=2)

    phrase = "SENATVS POPVLVSQVE ROMANVS"
    n_show = int(clamp01((lt - 1.95) / 2.2) * len(phrase))
    f_ins = fonts.get("serif", 26)
    cx_start = 594.0
    step_x = 22.0
    for ci, ch in enumerate(phrase):
        if ci >= n_show:
            break
        cp_ = clamp01(((lt - 1.95) / 2.2 * len(phrase) - ci) * 2.5)
        px = cx_start + ci * step_x
        py = 528
        if ch == " ":
            draw_diamond(d, px + 4, py, 3.6, rgba(pomp, 0.90 * cp_))
        else:
            draw_ascii(d, (px + 1.5, py + 1.5), ch, f_ins, rgba(marble_hi, 0.95 * cp_), anchor="mm")
            draw_ascii(d, (px, py), ch, f_ins, rgba(basalt, 0.96 * cp_), anchor="mm")
    draw_tracked(d, (878, 578), "INSCRIPTION STYLE: TRAJAN'S COLUMN  --  113 CE  --  LTR",
                 fonts.get("mono", 10), rgba(stone, 0.85 * seg(lt, 2.2, 0.5)), tracking=1.6, align="c")

    return np.asarray(img, dtype=np.uint8)


def render_chinese(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["xuan"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    sumi = (22, 21, 20)
    ash = (108, 102, 94)
    cinn = (181, 43, 39)
    paper_hi = (250, 245, 236)

    draw_chrome(d, fonts, "CHAPTER 05", "EAST ASIA", "c. 1200 BCE - 1040 CE", 4, lt / 5.5, False, cinn, lt)

    # Top-left 4 Oracle Bone -> Brush comparison cards
    ora_lbls = ["SHAN / MTN", "SHUI / WATER", "RI / SUN", "WEN / SCRIPT"]
    for i, (ch, lbl) in enumerate(zip(CJK_ORACLE, ora_lbls)):
        op = seg(lt, 0.25 + i * 0.16, 0.48)
        bx = 72 + i * 102
        by = 98
        draw_rrect(d, (bx, by, bx + 92, by + 90), 3, fill=rgba(paper_hi, 0.78 * op), outline=rgba(cinn, 0.30 * op), width=1)
        blit_sprite(img, assets["oracle"][ch], bx + 8, by + 18, alpha=op)
        draw_arrow_h(d, bx + 44, bx + 53, by + 37, rgba(cinn, 0.65 * op), width=1, head=4)
        draw_cjk(d, bx + 72, by + 37, ch, fonts, 28, rgba(sumi, 0.94 * op), bold=True)
        draw_ascii(d, (bx + 46, by + 74), lbl, fonts.get("mono", 8), rgba(ash, 0.85 * op), anchor="mm")

    # Grand Calligraphic Mi-Zi-Ge practice square
    mx0, my0, msz = 92, 212, 356
    mx1, my1 = mx0 + msz, my0 + msz
    mp = seg(lt, 0.14, 0.55)
    d.rectangle([mx0, my0, mx1, my1], fill=rgba(paper_hi, 0.62 * mp), outline=rgba(cinn, 0.68 * mp), width=2)
    d.rectangle([mx0 + 6, my0 + 6, mx1 - 6, my1 - 6], outline=rgba(cinn, 0.28 * mp), width=1)
    # Dashed red guide diagonals & axes
    for k in range(0, msz, 14):
        k2 = min(msz, k + 7)
        d.line([(mx0 + k, my0 + msz * 0.5), (mx0 + k2, my0 + msz * 0.5)], fill=rgba(cinn, 0.24 * mp), width=1)
        d.line([(mx0 + msz * 0.5, my0 + k), (mx0 + msz * 0.5, my0 + k2)], fill=rgba(cinn, 0.24 * mp), width=1)
        d.line([(mx0 + k, my0 + k), (mx0 + k2, my0 + k2)], fill=rgba(cinn, 0.16 * mp), width=1)
        d.line([(mx1 - k, my0 + k), (mx1 - k2, my0 + k2)], fill=rgba(cinn, 0.16 * mp), width=1)

    # Organic bristle-mask brush reveal of monumental CJK character
    bp = seg(lt, 0.55, 1.95, ease_in_out_cubic)
    if bp > 0.01:
        w_arr = assets["wen_arr"]
        rf = assets["wen_field"]
        a_scale = np.clip((bp * 1.28 - rf) / 0.18, 0.0, 1.0)
        dyn = w_arr.copy()
        dyn[..., 3] = (w_arr[..., 3].astype(np.float32) * a_scale).astype(np.uint8)
        spr = Image.fromarray(dyn)
        img.paste(spr, (mx0 + (msz - spr.width) // 2, my0 + (msz - spr.height) // 2), spr)

    # Cinnabar red chop seal stamped with elastic overshoot at t = 2.65s
    sp = seg(lt, 2.65, 0.34, ease_out_back)
    if sp > 0.01:
        sc = lerp(1.42, 1.0, sp)
        ss = 50.0 * sc
        scx, scy = mx1 - 44, my1 - 44
        sa = clamp01((lt - 2.65) / 0.12)
        draw_rrect(d, (scx - ss * 0.5, scy - ss * 0.5, scx + ss * 0.5, scy + ss * 0.5), 3,
                   fill=rgba(cinn, 0.94 * sa), outline=rgba((130, 26, 22), 0.95 * sa), width=2)
        draw_rrect(d, (scx - ss * 0.42, scy - ss * 0.42, scx + ss * 0.42, scy + ss * 0.42), 2,
                   outline=rgba(paper_hi, 0.72 * sa), width=1)
        draw_cjk(d, scx, scy, CJK_SEAL, fonts, max(16, int(ss * 0.62)), rgba(paper_hi, 0.96 * sa), bold=True)

    draw_tracked(d, (mx0 + msz * 0.5, 588), f"WEN ({WEN_CP})  --  SCRIPT, PATTERN, CULTURE",
                 fonts.get("mono", 10), rgba(ash, 0.90 * seg(lt, 0.9, 0.5)), tracking=1.3, align="c")

    # Right editorial typography
    draw_tracked(d, (518, 100), "~1200 BCE  --  1040 CE", fonts.get("mono_bold", 14),
                 rgba(cinn, 0.95 * seg(lt, 0.08, 0.45)), tracking=2.0)
    f_h = fonts.get("serif_bold", 40)
    draw_masked_ascii(img, (518, 130), "Brush, Paper &", f_h, sumi, seg(lt, 0.18, 0.60), shift=24)
    draw_masked_ascii(img, (518, 178), "Movable Type", f_h, sumi, seg(lt, 0.30, 0.60), shift=24)
    d.line([(518, 238), (518 + 148 * seg(lt, 0.38, 0.50), 238)], fill=rgba(cinn, 0.92), width=2)

    body = [
        "From Shang oracle bones to tapered brush",
        "calligraphy on Cai Lun's paper (105 CE).",
        "Bi Sheng baked ceramic movable type in",
        "1040 CE -- four centuries before Mainz.",
    ]
    for i, line in enumerate(body):
        lp = seg(lt, 0.48 + i * 0.12, 0.50)
        draw_ascii(d, (518, 256 + i * 28 + (1 - lp) * 8), line, fonts.get("serif", 18), rgba((62, 58, 52), 0.95 * lp))

    # Bi Sheng's Ceramic Movable Type Tray (6 x 3 blocks)
    trp = seg(lt, 0.95, 0.55)
    tx0, ty0, tx1, ty1 = 518, 384, 1208, 580
    if trp > 0.01:
        draw_rrect(d, (tx0, ty0, tx1, ty1), 6, fill=rgba((46, 37, 30), 0.96 * trp), outline=rgba((96, 78, 62), 0.90 * trp), width=3)
        d.rectangle([tx0 + 12, ty0 + 12, tx1 - 12, ty1 - 12], fill=rgba((28, 22, 18), 0.95 * trp))
        bw, bh, gx, gy = 101, 48, 10, 10
        ox, oy = tx0 + 19, ty0 + 18
        for idx, ch in enumerate(CJK_TRAY):
            c_i, r_i = idx % 6, idx // 6
            blp = seg(lt, 1.20 + idx * 0.08, 0.36, ease_out_back)
            if blp <= 0.01:
                continue
            bx = ox + c_i * (bw + gx)
            by = oy + r_i * (bh + gy) - (1.0 - clamp01(blp)) * 18.0
            is_hi = ch in ("活", "版")
            top_c = (168, 42, 38) if is_hi else (206, 189, 160)
            rim_c = (212, 92, 84) if is_hi else (236, 224, 198)
            sh_c = (104, 24, 21) if is_hi else (126, 110, 88)
            d.rectangle([bx, by + 3, bx + bw, by + bh + 3], fill=rgba(sh_c, clamp01(blp)))
            draw_rrect(d, (bx, by, bx + bw, by + bh - 1), 3, fill=rgba(top_c, clamp01(blp)), outline=rgba(rim_c, 0.72 * clamp01(blp)), width=1)
            draw_cjk(d, bx + bw * 0.5, by + bh * 0.48, ch, fonts, 29,
                     rgba(paper_hi if is_hi else sumi, 0.96 * clamp01(blp)), bold=True)

    draw_tracked(d, (863, 598), "1200 BCE ORACLE  |  105 CE PAPER  |  700 CE WOODBLOCK  |  1040 CE BI SHENG",
                 fonts.get("mono", 10), rgba(ash, 0.90 * seg(lt, 1.4, 0.5)), tracking=1.1, align="c")

    return np.asarray(img, dtype=np.uint8)


def press_curve(lt: float, hit_t: float) -> float:
    dt = lt - hit_t
    if -0.45 <= dt <= 0.0:
        return ((dt + 0.45) / 0.45) ** 3
    if 0.0 < dt <= 0.55:
        return (1.0 - dt / 0.55) ** 2.2
    return 0.0


def render_gutenberg(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["rag"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    lamp = (21, 19, 17)
    iron = (62, 58, 53)
    rub = (158, 38, 32)
    gold = (176, 134, 58)
    cream = (246, 238, 218)

    # Subtle Gutenberg folio plummet margin guide lines
    for gx in (58, 580, 602, 1222):
        d.line([(gx, 66), (gx, 650)], fill=rgba(rub, 0.11), width=1)

    draw_chrome(d, fonts, "CHAPTER 06", "MAINZ, GERMANY", "1440 CE", 5, lt / 5.5, False, rub, lt)

    # Press cycle physics: 2 decisive strikes at t=1.60s and t=3.40s
    p1 = press_curve(lt, 1.60)
    p2 = press_curve(lt, 3.40)
    p_down = max(p1, p2)
    shake = 3.0 * max(math.exp(-((lt - 1.60) / 0.06) ** 2), math.exp(-((lt - 3.40) / 0.06) ** 2))
    stamped_1 = lt >= 1.60
    stamped_2 = lt >= 3.40

    # Left Screw-Press Engraving Panel
    ep = seg(lt, 0.12, 0.55)
    px0, py0, px1, py1 = 72, 102, 566, 486
    draw_rrect(d, (px0, py0, px1, py1), 3, fill=rgba(cream, 0.72 * ep), outline=rgba(iron, 0.72 * ep), width=2)
    d.rectangle([px0 + 6, py0 + 6, px1 - 6, py1 - 6], outline=rgba(iron, 0.28 * ep), width=1)

    phase_txt = "PHASE: PRESS IMPRESSION" if p_down > 0.65 else ("PHASE: SHEET STAMPED" if (stamped_1 and p_down < 0.15) else "PHASE: INK & ALIGN")
    draw_tracked(d, (px0 + 18, py0 + 16), "WOODEN SCREW PRESS", fonts.get("mono_bold", 10), rgba(iron, 0.85 * ep), tracking=1.4)
    draw_tracked(d, (px1 - 18, py0 + 16), phase_txt, fonts.get("mono_bold", 10),
                 rgba(rub if p_down > 0.65 else iron, 0.90 * ep), tracking=1.2, align="r")

    cx = (px0 + px1) * 0.5
    oy = shake
    wood = (84, 58, 38)
    wood_dk = (52, 35, 22)
    # Uprights & crown beam
    d.rectangle([cx - 178, 162 + oy, cx - 146, 456 + oy], fill=rgba(wood, ep), outline=rgba(wood_dk, ep), width=2)
    d.rectangle([cx + 146, 162 + oy, cx + 178, 456 + oy], fill=rgba(wood, ep), outline=rgba(wood_dk, ep), width=2)
    d.rectangle([cx - 196, 150 + oy, cx + 196, 186 + oy], fill=rgba(wood_dk, ep), outline=rgba(lamp, ep), width=2)
    d.rectangle([cx - 150, 218 + oy, cx + 150, 238 + oy], fill=rgba(wood, ep), outline=rgba(wood_dk, ep), width=1)
    # Base press bed (coffin)
    d.rectangle([cx - 192, 418 + oy, cx + 192, 458 + oy], fill=rgba(wood_dk, ep), outline=rgba(lamp, ep), width=2)
    d.rectangle([cx - 134, 404 + oy, cx + 134, 420 + oy], fill=rgba(iron, ep), outline=rgba(lamp, ep), width=1)

    # Fresh paper sheet on press bed showing stamped ink columns
    d.rectangle([cx - 122, 366 + oy, cx + 122, 404 + oy], fill=rgba((252, 246, 232), ep), outline=rgba((140, 126, 104), 0.7 * ep))
    if stamped_1:
        a1 = clamp01((lt - 1.58) / 0.15)
        d.rectangle([cx - 108, 372 + oy, cx - 94, 386 + oy], fill=rgba(rub, 0.95 * a1))
        for li in range(5):
            ly = 373 + li * 5.5 + oy
            d.line([(cx - (90 if li < 3 else 108), ly), (cx - 12, ly)], fill=rgba(lamp, 0.85 * a1), width=2)
    if stamped_2:
        a2 = clamp01((lt - 3.38) / 0.15)
        for li in range(5):
            ly = 373 + li * 5.5 + oy
            d.line([(cx + 12, ly), (cx + 108, ly)], fill=rgba(lamp, 0.85 * a2), width=2)
        d.rectangle([cx + 12, 372 + oy, cx + 22, 382 + oy], fill=rgba(rub, 0.92 * a2))

    # Moving brass helical screw, swinging lever bar & heavy cast-iron platen
    platen_y = lerp(296.0, 354.0, p_down) + oy
    d.rectangle([cx - 18, 186 + oy, cx + 18, platen_y], fill=rgba((168, 134, 68), ep), outline=rgba(wood_dk, ep), width=1)
    th_off = (p_down * 28.0) % 10.0
    sy = 192 + th_off + oy
    while sy < platen_y - 4:
        d.line([(cx - 17, sy), (cx + 17, sy + 4)], fill=rgba(wood_dk, 0.82 * ep), width=2)
        sy += 10.0
    # Swinging wooden lever arm
    lx = lerp(cx + 148, cx - 126, p_down)
    d.rectangle([cx - 26, platen_y - 36, cx + 26, platen_y - 16], fill=rgba(iron, ep), outline=rgba(lamp, ep))
    d.line([(cx, platen_y - 26), (lx, platen_y - 22)], fill=rgba(wood, ep), width=9)
    d.ellipse([lx - 10, platen_y - 31, lx + 10, platen_y - 13], fill=rgba(rub, ep), outline=rgba(lamp, ep))
    # Heavy cast-iron platen plate
    d.polygon([(cx - 108, platen_y), (cx + 108, platen_y), (cx + 126, platen_y + 18), (cx - 126, platen_y + 18)],
              fill=rgba(iron, ep), outline=rgba(lamp, ep))
    d.rectangle([cx - 126, platen_y + 18, cx + 126, platen_y + 28], fill=rgba(lamp, ep))
    if p_down > 0.88:
        ga = (p_down - 0.88) / 0.12
        d.line([(cx - 138, 384 + oy), (cx + 138, 384 + oy)], fill=rgba(rub, 0.72 * ga), width=3)

    # Lower Metal Alloy Composing Stick
    sp = seg(lt, 0.72, 0.55)
    draw_rrect(d, (72, 508, 566, 610), 4, fill=rgba((52, 50, 48), 0.95 * sp), outline=rgba(iron, 0.9 * sp), width=2)
    draw_tracked(d, (92, 520), "HAND-CAST METAL TYPE   /   80% PB  15% SB  5% SN",
                 fonts.get("mono", 10), rgba((216, 206, 188), 0.85 * sp), tracking=1.1)
    word = "GUTENBERG"
    f_sl = fonts.get("serif_bold", 26)
    for i, ch in enumerate(word):
        wp = seg(lt, 0.95 + i * 0.10, 0.35, ease_out_back)
        if wp <= 0.01:
            continue
        sx = 92 + i * 51 + (1.0 - clamp01(wp)) * 32.0
        sy = 544
        draw_rrect(d, (sx, sy, sx + 44, sy + 52), 2, fill=rgba((172, 174, 178), clamp01(wp)), outline=rgba((224, 226, 230), 0.8 * clamp01(wp)), width=1)
        d.rectangle([sx + 2, sy + 46, sx + 42, sy + 51], fill=rgba((96, 98, 102), clamp01(wp)))
        draw_ascii(d, (sx + 22, sy + 24), ch, f_sl, rgba(lamp if i != 0 else rub, clamp01(wp)), anchor="mm")

    # Right Broadsheet Editorial Column
    draw_tracked(d, (618, 98), "FOLIO 42  /  MOVABLE METAL PRESS", fonts.get("mono_bold", 11),
                 rgba(rub, 0.92 * seg(lt, 0.08, 0.45)), tracking=1.8)
    f_yr = fonts.get("serif_bold", 74)
    draw_masked_ascii(img, (618, 118), "1440", f_yr, lamp, seg(lt, 0.14, 0.60), shift=28)
    yx0, _, yx1, _ = text_box(d, "1440", f_yr)
    draw_tracked(d, (618 + (yx1 - yx0) + 12, 160), "CE", fonts.get("mono_bold", 20), rgba(rub, 0.95 * seg(lt, 0.25, 0.45)), tracking=2.2)
    draw_masked_ascii(img, (618, 206), "The Gutenberg Press", fonts.get("serif_bold", 36), lamp, seg(lt, 0.26, 0.60), shift=22)

    # Ornamental diamond rule
    rp = seg(lt, 0.40, 0.50)
    d.line([(618, 260), (618 + 590 * rp, 260)], fill=rgba(lamp, 0.55), width=1)
    d.line([(618, 264), (618 + 590 * rp, 264)], fill=rgba(rub, 0.72), width=1)
    if rp > 0.2:
        draw_diamond(d, 618 + 295 * rp, 262, 5.0, rgba(rub, 0.95))

    # Rubricated Illuminated Drop-Cap Paragraph
    dp = seg(lt, 0.50, 0.55, ease_out_back)
    if dp > 0.01:
        draw_rrect(d, (618, 286, 696, 364), 2, fill=rgba(rub, 0.96 * clamp01(dp)), outline=rgba(lamp, 0.85 * clamp01(dp)), width=2)
        d.rectangle([624, 292, 690, 358], outline=rgba(gold, 0.82 * clamp01(dp)), width=1)
        for dx, dy in ((624, 292), (690, 292), (624, 358), (690, 358)):
            draw_diamond(d, dx, dy, 3.0, rgba(cream, clamp01(dp)))
        draw_ascii(d, (657, 325), "I", fonts.get("serif_bold", 54), rgba(cream, clamp01(dp)), anchor="mm")

    f_b = fonts.get("serif", 19)
    para = [
        (712, 288, "n Mainz, hand-cast metal alloy type,"),
        (712, 316, "oil-based ink, and the screw press"),
        (712, 344, "turned solitary manuscripts into"),
        (618, 378, "mass-produced books for millions across Europe."),
    ]
    for i, (tx, ty, line) in enumerate(para):
        lp = seg(lt, 0.62 + i * 0.14, 0.45)
        draw_ascii(d, (tx, ty), line, f_b, rgba((44, 38, 32), 0.96 * lp))

    # Production Explosion Bar Chart
    cp = seg(lt, 1.35, 0.55)
    if cp > 0.01:
        cx0, cy0, cx1, cy1 = 618, 444, 1208, 610
        draw_rrect(d, (cx0, cy0, cx1, cy1), 4, fill=rgba(cream, 0.85 * cp), outline=rgba(iron, 0.50 * cp), width=1)
        draw_tracked(d, (cx0 + 18, cy0 + 16), "EUROPEAN BOOKS IN CIRCULATION", fonts.get("mono_bold", 11), rgba(lamp, 0.88 * cp), tracking=1.4)
        draw_tracked(d, (cx1 - 18, cy0 + 16), ">650x GROWTH", fonts.get("mono_bold", 11), rgba(rub, 0.95 * seg(lt, 2.5, 0.45)), tracking=1.2, align="r")
        d.line([(cx0 + 18, cy0 + 38), (cx1 - 18, cy0 + 38)], fill=rgba(iron, 0.22 * cp), width=1)

        b1_p = seg(lt, 1.65, 0.45)
        b2_p = seg(lt, 1.95, 1.45, ease_out_quint)
        # 1450 bar
        draw_ascii(d, (cx0 + 18, cy0 + 58), "1450", fonts.get("mono_bold", 13), rgba(iron, 0.92 * cp))
        draw_rrect(d, (cx0 + 78, cy0 + 54, cx0 + 78 + max(6, 12 * b1_p), cy0 + 82), 2, fill=rgba(iron, 0.90 * cp))
        draw_ascii(d, (cx0 + 100, cy0 + 60), "~30,000  SCRIBAL CODICES", fonts.get("mono", 12), rgba(iron, 0.85 * b1_p))
        # 1500 bar
        draw_ascii(d, (cx0 + 18, cy0 + 112), "1500", fonts.get("mono_bold", 13), rgba(rub, 0.96 * cp))
        max_bw = (cx1 - cx0) - 98
        bw2 = max(4.0, max_bw * b2_p)
        draw_rrect(d, (cx0 + 78, cy0 + 106, cx0 + 78 + bw2, cy0 + 138), 2, fill=rgba(rub, 0.94 * cp))
        vol = int(round(lerp(30000, 20000000, b2_p)))
        vol_s = f"~{vol:,}  PRINTED VOLUMES"
        if bw2 > 260:
            draw_ascii(d, (cx0 + 92, cy0 + 122), vol_s, fonts.get("mono_bold", 12), rgba(cream, 0.96), anchor="lm")
        draw_ascii(d, (cx0 + 78, cy0 + 148), "SOURCE: FIFTY YEARS POST-INVENTION ESTIMATE", fonts.get("mono", 9), rgba(iron, 0.65 * cp))

    return np.asarray(img, dtype=np.uint8)


def cubic_bezier(p0, p1, p2, p3, t: float):
    mt = 1.0 - t
    return (
        mt * mt * mt * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t * t * t * p3[0],
        mt * mt * mt * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t * t * t * p3[1],
    )


def render_digital(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["digital"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    chalk = (234, 242, 250)
    cyan = (56, 214, 196)
    amber = (242, 184, 75)
    indigo = (122, 155, 255)
    rose = (224, 90, 122)
    slate = (158, 178, 200)

    # Subtle ambient vertical hex telemetry on far side margins
    f_tiny = fonts.get("mono", 9)
    for col_x in (14, 1236):
        for r in range(18):
            vy = (r * 38 + lt * 24) % (H - 80) + 40
            val = (r * 47 + col_x + int(lt * 3)) & 0xFF
            draw_ascii(d, (col_x, vy), f"{val:02X}", f_tiny, rgba(cyan, 0.14))

    draw_chrome(d, fonts, "CHAPTER 07", "GLOBAL NETWORK", "1963 - PRESENT", 6, lt / 5.0, True, cyan, lt)

    # Left editorial typography
    draw_tracked(d, (72, 100), "1963 ASCII   /   1991 UNICODE", fonts.get("mono_bold", 12),
                 rgba(cyan, 0.96 * seg(lt, 0.08, 0.45)), tracking=2.0)
    f_h = fonts.get("serif_bold", 42)
    draw_masked_ascii(img, (72, 128), "Digital Unicode", f_h, chalk, seg(lt, 0.16, 0.55), shift=24)
    draw_masked_ascii(img, (72, 176), "& Source Code", f_h, chalk, seg(lt, 0.28, 0.55), shift=24)
    rp = seg(lt, 0.36, 0.50)
    d.line([(72, 238), (72 + 168 * rp, 238)], fill=rgba(cyan, 0.95), width=2)

    body = [
        "Every historic script now shares one",
        "universal address space -- encoded as",
        "bytes, rendered by Bezier math on glass.",
    ]
    for i, line in enumerate(body):
        bp = seg(lt, 0.44 + i * 0.12, 0.45)
        draw_ascii(d, (72, 258 + i * 28 + (1 - bp) * 6), line, fonts.get("serif", 18), rgba(slate, 0.94 * bp))

    # Crisp Terminal Window: utf8_encode.py (strictly ASCII)
    tp = seg(lt, 0.42, 0.50)
    tx0, ty0, tx1, ty1 = 72, 372, 566, 612
    draw_rrect(d, (tx0, ty0, tx1, ty1), 8, fill=rgba((14, 22, 34), 0.96 * tp), outline=rgba((44, 72, 98), 0.92 * tp), width=1)
    d.rectangle([tx0 + 1, ty0 + 1, tx1 - 1, ty0 + 28], fill=rgba((20, 32, 48), 0.96 * tp))
    for di, dc in enumerate(((224, 92, 92), amber, (76, 206, 138))):
        d.ellipse([tx0 + 14 + di * 16, ty0 + 10, tx0 + 22 + di * 16, ty0 + 18], fill=rgba(dc, 0.85 * tp))
    draw_ascii(d, (tx0 + 247, ty0 + 14), "utf8_encode.py", fonts.get("mono", 11), rgba(slate, 0.80 * tp), anchor="mm")

    code_lines = [
        ("# Universal UTF-8 character encoding", (102, 134, 162)),
        ('latin  = ("A", "U+0041", 0x41)', chalk),
        (f'han    = ("{WEN_CP}", [{WEN_HEX}])', amber),
        (f'bits   = "{WEN_BITS}"', cyan),
        ("scripts = 168   # living + historic", indigo),
        ('render(glyph, curve="cubic_bezier")', chalk),
        ("> STATUS: ALL HUMAN SCRIPTS ONLINE", (88, 228, 164)),
    ]
    f_code = fonts.get("mono", 13)
    char_budget = max(0, int((lt - 0.65) * 78.0))
    used = 0
    cursor_pos = None
    for li, (text, col) in enumerate(code_lines):
        ly = ty0 + 44 + li * 27
        draw_ascii(d, (tx0 + 16, ly), f"{li + 1}", fonts.get("mono", 11), rgba((72, 96, 120), 0.72 * tp))
        rem = char_budget - used
        if rem > 0:
            shown = text[:rem]
            draw_ascii(d, (tx0 + 40, ly), shown, f_code, rgba(col, 0.95 * tp))
            if rem <= len(text) or li == len(code_lines) - 1:
                x0, _, x1, _ = text_box(d, shown, f_code)
                cursor_pos = (tx0 + 42 + (x1 - x0), ly + 1)
        used += len(text) + 4
    if cursor_pos and int(lt * 3.2) % 2 == 0:
        d.rectangle([cursor_pos[0], cursor_pos[1], cursor_pos[0] + 8, cursor_pos[1] + 15], fill=rgba(cyan, 0.95))

    # Right Top: 2 x 3 Universal Unicode Matrix
    cards = [
        ("U+12000", "CUNEIFORM", amber, "sprite", "cunei"),
        ("U+13000", "HIEROGLYPH", (224, 184, 76), "sprite", "hiero"),
        ("U+10900", "PHOENICIAN", rose, "sprite", "phoen"),
        ("U+0391", "GREEK", indigo, "sprite", "greek"),
        ("U+0041", "LATIN", chalk, "ascii", "A"),
        (WEN_CP, "HAN / CJK", cyan, "cjk", CJK_WEN),
    ]
    focus = int(lt * 1.65) % 6
    for i, (cp_s, lbl, col, kind, val) in enumerate(cards):
        ci, ri = i % 3, i // 3
        cx = 608 + ci * 207
        cy = 102 + ri * 152
        cp_ = seg(lt, 0.25 + i * 0.11, 0.42, ease_out_back)
        if cp_ <= 0.01:
            continue
        is_f = i == focus
        draw_rrect(d, (cx, cy, cx + 186, cy + 134), 6,
                   fill=rgba((20, 34, 48) if is_f else (14, 22, 34), 0.94 * clamp01(cp_)),
                   outline=rgba(col, (0.95 if is_f else 0.34) * clamp01(cp_)), width=2 if is_f else 1)
        draw_ascii(d, (cx + 14, cy + 12), cp_s, fonts.get("mono_bold", 11), rgba(col, 0.96 * clamp01(cp_)))
        if is_f:
            d.ellipse([cx + 166, cy + 14, cx + 174, cy + 22], fill=rgba(col, 0.98))
        gx, gy = cx + 93, cy + 68
        if kind == "sprite":
            blit_sprite(img, assets["uni_icons"][val], gx - 27, gy - 27, alpha=clamp01(cp_))
        elif kind == "cjk":
            draw_cjk(d, gx, gy, val, fonts, 48, rgba(col, 0.96 * clamp01(cp_)), bold=True)
        else:
            draw_ascii(d, (gx, gy), val, fonts.get("serif_bold", 50), rgba(col, 0.96 * clamp01(cp_)), anchor="mm")
        draw_tracked(d, (cx + 93, cy + 108), lbl, fonts.get("mono", 10), rgba(slate, 0.88 * clamp01(cp_)), tracking=1.4, align="c")

    # Right Bottom: Live Cubic Bezier Vector Anatomy Inspector
    bp = seg(lt, 0.72, 0.55)
    bx0, by0, bx1, by1 = 608, 424, 1208, 612
    draw_rrect(d, (bx0, by0, bx1, by1), 8, fill=rgba((13, 21, 32), 0.96 * bp), outline=rgba(cyan, 0.36 * bp), width=1)
    for gx in range(bx0 + 30, bx1, 30):
        d.line([(gx, by0 + 30), (gx, by1 - 8)], fill=rgba(cyan, 0.06 * bp), width=1)
    for gy in range(by0 + 32, by1, 30):
        d.line([(bx0 + 8, gy), (bx1 - 8, gy)], fill=rgba(cyan, 0.06 * bp), width=1)

    t_param = 0.5 - 0.5 * math.cos(lt * 1.45)
    draw_tracked(d, (bx0 + 18, by0 + 14), "VECTOR GLYPH OUTLINE  /  CUBIC BEZIER",
                 fonts.get("mono_bold", 10), rgba(cyan, 0.92 * bp), tracking=1.4)
    draw_ascii(d, (bx1 - 18, by0 + 14), f"t = {t_param:0.2f}", fonts.get("mono_bold", 11), rgba(amber, 0.95 * bp), anchor="rt")

    # Two smooth C1 joined cubic Bezier segments
    p0 = (bx0 + 54, by0 + 150)
    p1 = (bx0 + 112, by0 + 44)
    p2 = (bx0 + 236, by0 + 44)
    p3 = (bx0 + 300, by0 + 116)
    p4 = (bx0 + 364, by0 + 188)
    p5 = (bx0 + 488, by0 + 188)
    p6 = (bx0 + 546, by0 + 78)

    curve1 = [cubic_bezier(p0, p1, p2, p3, k / 32.0) for k in range(33)]
    curve2 = [cubic_bezier(p3, p4, p5, p6, k / 32.0) for k in range(33)]
    full = curve1 + curve2[1:]
    d.line(full, fill=rgba(cyan, 0.28 * bp), width=10, joint="curve")
    d.line(full, fill=rgba(chalk, 0.96 * bp), width=3, joint="curve")

    # Control tangent arms & hollow handles
    for a, b in ((p0, p1), (p3, p2), (p3, p4), (p6, p5)):
        d.line([a, b], fill=rgba(cyan, 0.72 * bp), width=1)
        d.ellipse([b[0] - 5, b[1] - 5, b[0] + 5, b[1] + 5], fill=rgba((13, 21, 32), bp), outline=rgba(cyan, 0.95 * bp), width=2)
    for anc in (p0, p3, p6):
        d.rectangle([anc[0] - 5, anc[1] - 5, anc[0] + 5, anc[1] + 5], fill=rgba(amber, bp), outline=rgba(chalk, 0.9 * bp), width=1)

    # Active de Casteljau tracer point + tangent bar
    if t_param < 0.5:
        u = t_param * 2.0
        q0 = (lerp(p0[0], p1[0], u), lerp(p0[1], p1[1], u))
        q1 = (lerp(p1[0], p2[0], u), lerp(p1[1], p2[1], u))
        q2 = (lerp(p2[0], p3[0], u), lerp(p2[1], p3[1], u))
        r0 = (lerp(q0[0], q1[0], u), lerp(q0[1], q1[1], u))
        r1 = (lerp(q1[0], q2[0], u), lerp(q1[1], q2[1], u))
        pt = cubic_bezier(p0, p1, p2, p3, u)
    else:
        u = (t_param - 0.5) * 2.0
        q0 = (lerp(p3[0], p4[0], u), lerp(p3[1], p4[1], u))
        q1 = (lerp(p4[0], p5[0], u), lerp(p4[1], p5[1], u))
        q2 = (lerp(p5[0], p6[0], u), lerp(p5[1], p6[1], u))
        r0 = (lerp(q0[0], q1[0], u), lerp(q0[1], q1[1], u))
        r1 = (lerp(q1[0], q2[0], u), lerp(q1[1], q2[1], u))
        pt = cubic_bezier(p3, p4, p5, p6, u)
    d.line([r0, r1], fill=rgba(rose, 0.85 * bp), width=1)
    d.ellipse([pt[0] - 11, pt[1] - 11, pt[0] + 11, pt[1] + 11], outline=rgba(cyan, 0.55 * bp), width=2)
    d.ellipse([pt[0] - 5, pt[1] - 5, pt[0] + 5, pt[1] + 5], fill=rgba(chalk, bp))

    return np.asarray(img, dtype=np.uint8)


def render_finale(lt: float, assets, fonts: FontBank):
    img = Image.fromarray(assets["bgs"]["finale"].copy())
    d = ImageDraw.Draw(img, "RGBA")
    ivory = (244, 236, 224)
    gold = (212, 162, 76)
    cyan = (56, 214, 196)
    muted = (158, 150, 140)

    # 7-era constellation across top with warm-gold-to-cyan gradient spline
    cy = 204
    xs = [160 + i * 160 for i in range(7)]
    lp = seg(lt, 0.12, 0.90, ease_out_quint)
    n_seg = 42
    max_s = int(n_seg * lp)
    for s in range(max_s):
        u0, u1 = s / n_seg, (s + 1) / n_seg
        x0, x1 = lerp(xs[0], xs[-1], u0), lerp(xs[0], xs[-1], u1)
        d.line([(x0, cy), (x1, cy)], fill=rgba(lerp_rgb(gold, cyan, u0), 0.72), width=2)

    nodes = [
        ("3200 BCE", "sprite", assets["mini_icons"]["cunei"]),
        ("3000 BCE", "sprite", assets["mini_icons"]["hiero"]),
        ("1050 BCE", "sprite", assets["mini_icons"]["phoen"]),
        ("100 CE", "ascii", "A"),
        ("1040 CE", "cjk", CJK_WEN),
        ("1440 CE", "ascii", "G"),
        ("PRESENT", "ascii", "{}"),
    ]
    for i, (yr, kind, val) in enumerate(nodes):
        np_ = seg(lt, 0.16 + i * 0.09, 0.45, ease_out_back)
        if np_ <= 0.01:
            continue
        nx = xs[i]
        col = lerp_rgb(gold, cyan, i / 6.0)
        pulse = 1.0 + 0.05 * math.sin(lt * 2.5 - i * 0.6)
        r = 30.0 * clamp01(np_) * pulse
        d.ellipse([nx - r, cy - r, nx + r, cy + r], fill=rgba((22, 21, 26), 0.96), outline=rgba(col, 0.90 * clamp01(np_)), width=2)
        if kind == "sprite":
            blit_sprite(img, val, nx - 17, cy - 17, alpha=clamp01(np_))
        elif kind == "cjk":
            draw_cjk(d, nx, cy, val, fonts, 28, rgba(ivory, 0.96 * clamp01(np_)), bold=True)
        else:
            f = fonts.get("mono_bold", 20) if val == "{}" else fonts.get("serif_bold", 28)
            draw_ascii(d, (nx, cy), val, f, rgba(col if val == "{}" else ivory, 0.96 * clamp01(np_)), anchor="mm")
        draw_ascii(d, (nx, cy + 48), yr, fonts.get("mono", 10), rgba(col, 0.88 * clamp01(np_)), anchor="mm")

    # Center closing thesis quote
    draw_masked_ascii(img, (640, 314), "Writing turns voice into memory,",
                      fonts.get("serif_bold", 46), ivory, seg(lt, 0.62, 0.72), align="c", shift=28)
    draw_masked_ascii(img, (640, 378), "and memory into civilization.",
                      fonts.get("serif_italic", 46), (234, 214, 172), seg(lt, 0.88, 0.72), align="c", shift=28)

    # Expanding gold-to-cyan hairline rule
    rp = seg(lt, 1.15, 0.70, ease_out_quint)
    rw = 280.0 * rp
    for s in range(28):
        u0, u1 = s / 28.0, (s + 1) / 28.0
        d.line([(640 - rw + 2 * rw * u0, 466), (640 - rw + 2 * rw * u1, 466)],
               fill=rgba(lerp_rgb(gold, cyan, u0), 0.80 * rp), width=2)

    cp = seg(lt, 1.35, 0.65)
    draw_tracked(d, (640, 506), "THE HISTORY OF WRITING", fonts.get("mono_bold", 15),
                 rgba(ivory, 0.92 * cp), tracking=4.5, align="c")
    draw_tracked(d, (640, 540), "3200 BCE  --  PRESENT   |   SEVEN ERAS OF SCRIPT",
                 fonts.get("mono", 12), rgba(muted, 0.85 * cp), tracking=2.2, align="c")

    # Graceful fade to black over final 0.70s
    arr = np.asarray(img, dtype=np.uint8)
    if lt > 2.80:
        fade = clamp01(1.0 - ease_in_out_cubic((lt - 2.80) / 0.70))
        arr = (arr.astype(np.float32) * fade).astype(np.uint8)
    return arr


RENDERERS = {
    "title": render_title,
    "cuneiform": render_cuneiform,
    "hieroglyph": render_hieroglyph,
    "phoenician": render_phoenician,
    "classical": render_classical,
    "chinese": render_chinese,
    "gutenberg": render_gutenberg,
    "digital": render_digital,
    "finale": render_finale,
}


def blend_transition(prev_arr, curr_arr, p: float, kind: str, f):
    ep = ease_in_out_cubic(p)
    a = prev_arr.astype(np.float32)
    b = curr_arr.astype(np.float32)

    if kind == "clay":
        field = f["xn"] * 0.68 + f["yn"] * 0.32 + (f["noise"] - 0.5) * 0.18
        u = (ep * 1.24 - 0.12 - field) / 0.08
        m = np.clip(u, 0.0, 1.0)[..., None]
        rim = np.exp(-((u - 0.5) * 3.8) ** 2)[..., None] * 0.24
        out = a * (1.0 - m) + b * m + rim * np.array([216, 148, 92], dtype=np.float32)
    elif kind == "papyrus":
        edge = f["xn"] + (f["tear"] - 0.5) * 0.055
        cut = ep * 1.12 - 0.06
        dist = cut - edge
        m = np.clip(dist / 0.018, 0.0, 1.0)[..., None]
        shadow = 1.0 - 0.36 * np.exp(-((dist + 0.018) / 0.022) ** 2)[..., None] * (1.0 - m)
        curl_hi = np.exp(-((dist - 0.012) / 0.014) ** 2)[..., None] * m * 36.0
        out = a * shadow * (1.0 - m) + (b + curl_hi) * m
    elif kind == "ink":
        field = f["xn"] * 0.52 + (1.0 - f["yn"]) * 0.48 + (f["noise"] - 0.5) * 0.26
        u = (ep * 1.32 - 0.16 - field) / 0.07
        m = np.clip(u, 0.0, 1.0)[..., None]
        fringe = 1.0 - 0.30 * np.exp(-((u - 0.5) * 4.2) ** 2)[..., None]
        out = (a * (1.0 - m) + b * m) * fringe
    elif kind == "columns":
        u = (ep * 1.45 - f["col_i"] * 0.42 - f["col_u"]) / 0.10
        m = np.clip(u, 0.0, 1.0)[..., None]
        seam = np.exp(-((u - 0.5) * 5.0) ** 2)[..., None] * 26.0
        out = a * (1.0 - m) + b * m - seam
    elif kind == "brush":
        field = f["xn"] + (f["brush"] - 0.5) * 0.26
        u = (ep * 1.34 - 0.17 - field) / 0.06
        m = np.clip(u, 0.0, 1.0)[..., None]
        ink_edge = np.exp(-((u - 0.5) * 4.5) ** 2)[..., None] * 0.55
        out = (a * (1.0 - m) + b * m) * (1.0 - ink_edge)
    elif kind == "press":
        dist = ep * 1.08 - 0.04 - f["yn"]
        m = (dist >= 0.0).astype(np.float32)[..., None]
        bar = (np.abs(dist) < 0.012).astype(np.float32)[..., None]
        accent = ((dist >= -0.017) & (dist < -0.012)).astype(np.float32)[..., None]
        out = a * (1.0 - m) + b * m
        out = out * (1.0 - bar) + np.array([34, 31, 28], dtype=np.float32) * bar
        out = out * (1.0 - accent) + np.array([158, 38, 32], dtype=np.float32) * accent
    elif kind == "grid":
        # Tactile parchment-to-digital-grid tile flip transition
        u = (ep * 1.36 - f["tile_ord"]) / 0.22
        m = np.clip(u, 0.0, 1.0)[..., None]
        zone = ((u > -0.40) & (u < 1.40)).astype(np.float32)
        gl = (zone * f["grid_line"])[..., None]
        flash = (np.exp(-((u - 0.5) * 4.5) ** 2) * 0.34)[..., None]
        cyan = np.array([56, 214, 196], dtype=np.float32)
        out = a * (1.0 - m) + b * m
        out = out * (1.0 - gl * 0.82) + cyan * (gl * 0.82) + flash * cyan
    else:  # raster sweep
        edge = f["yn"] + (f["stripe"] - 0.5) * 0.035
        dist = ep * 1.12 - 0.06 - edge
        m = np.clip(dist / 0.025, 0.0, 1.0)[..., None]
        beam = np.exp(-((dist) / 0.012) ** 2)[..., None]
        tint = (1.0 - f["xn"][..., None]) * np.array([212, 162, 76], dtype=np.float32) + f["xn"][..., None] * np.array([56, 214, 196], dtype=np.float32)
        out = a * (1.0 - m) + b * m + beam * tint * 0.65

    return np.ascontiguousarray(np.clip(out, 0, 255).astype(np.uint8))


def fft_band(sig: np.ndarray, low: float = 0.0, high: float = 0.0) -> np.ndarray:
    n = len(sig)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    mask = np.ones_like(freqs, dtype=np.float64)
    if low > 0.0:
        mask *= 1.0 / np.sqrt(1.0 + (low / np.maximum(freqs, 1e-3)) ** 4)
    if high > 0.0:
        mask *= 1.0 / np.sqrt(1.0 + (freqs / high) ** 4)
    return np.fft.irfft(np.fft.rfft(sig) * mask, n=n)


def midi_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def synthesize_audio(wav_path: Path) -> None:
    rng = np.random.default_rng(1440)
    left = np.zeros(N_SAMPLES, dtype=np.float64)
    right = np.zeros(N_SAMPLES, dtype=np.float64)

    def mix(t_sec: float, sig: np.ndarray, pan: float = 0.0, gain: float = 1.0) -> None:
        i0 = int(round(t_sec * SR))
        if i0 >= N_SAMPLES or len(sig) == 0:
            return
        s0 = max(0, -i0)
        d0 = max(0, i0)
        cnt = min(len(sig) - s0, N_SAMPLES - d0)
        if cnt <= 0:
            return
        ang = (pan + 1.0) * (math.pi * 0.25)
        gl, gr = math.cos(ang) * gain, math.sin(ang) * gain
        chunk = sig[s0:s0 + cnt]
        left[d0:d0 + cnt] += chunk * gl
        right[d0:d0 + cnt] += chunk * gr

    def add_pad(t0: float, t1: float, notes, amp: float = 0.055, bright: float = 1.0) -> None:
        dur = t1 - t0 + 0.8
        n = int(dur * SR)
        tt = np.arange(n, dtype=np.float64) / SR
        att = min(0.75, dur * 0.28)
        rel = min(1.0, dur * 0.32)
        env = np.clip(tt / att, 0.0, 1.0) * np.clip((dur - tt) / rel, 0.0, 1.0)
        env = env * env * (3.0 - 2.0 * env)
        for idx, m in enumerate(notes):
            f = midi_hz(m)
            det = 1.0 + (0.0022 if idx % 2 else -0.0022)
            w = (
                0.62 * np.sin(2 * math.pi * f * tt)
                + 0.24 * bright * np.sin(2 * math.pi * f * 2.0 * det * tt)
                + 0.10 * bright * np.sin(2 * math.pi * f * 3.0 * tt)
            )
            lfo = 0.88 + 0.12 * np.sin(2 * math.pi * (0.28 + idx * 0.07) * tt)
            pan = -0.38 + 0.76 * (idx / max(1, len(notes) - 1))
            mix(t0, w * env * lfo, pan=pan, gain=amp)

    def add_pluck(t0: float, midi: float, dur: float = 0.85, amp: float = 0.09, pan: float = 0.0,
                  timbre: str = "harp", bend: float = 0.0) -> None:
        n = int(dur * SR)
        tt = np.arange(n, dtype=np.float64) / SR
        f0 = midi_hz(midi)
        if bend != 0.0:
            freq = f0 * (1.0 + bend * np.exp(-tt * 7.5) * np.sin(2 * math.pi * 5.2 * tt))
            ph = 2 * math.pi * np.cumsum(freq) / SR
        else:
            ph = 2 * math.pi * f0 * tt
        att = np.clip(tt / 0.005, 0.0, 1.0)
        if timbre == "harp":
            sig = np.sin(ph) * np.exp(-tt * 4.2) + 0.42 * np.sin(2 * ph) * np.exp(-tt * 7.5) + 0.18 * np.sin(3 * ph) * np.exp(-tt * 12.0)
        elif timbre == "guzheng":
            sig = np.sin(ph) * np.exp(-tt * 3.0) + 0.55 * np.sin(2 * ph) * np.exp(-tt * 5.2) + 0.28 * np.sin(3 * ph) * np.exp(-tt * 9.0) + 0.12 * np.sin(5 * ph) * np.exp(-tt * 15.0)
        elif timbre == "harpsi":
            sig = (np.sin(ph) + 0.55 * np.sin(2 * ph) + 0.38 * np.sin(3 * ph) + 0.24 * np.sin(4 * ph)) * np.exp(-tt * 7.2)
        else:  # crystalline FM digital
            mod = 1.6 * np.exp(-tt * 9.0) * np.sin(2 * ph)
            sig = (np.sin(ph + mod) + 0.30 * np.sin(3 * ph) * np.exp(-tt * 10.0)) * np.exp(-tt * 5.6)
        mix(t0, sig * att, pan=pan, gain=amp)

    def add_drum(t0: float, f_hi: float = 140.0, f_lo: float = 52.0, decay: float = 9.0, amp: float = 0.16, pan: float = 0.0) -> None:
        n = int(0.32 * SR)
        tt = np.arange(n, dtype=np.float64) / SR
        freq = f_lo + (f_hi - f_lo) * np.exp(-tt * 34.0)
        ph = 2 * math.pi * np.cumsum(freq) / SR
        body = np.sin(ph) * np.exp(-tt * decay)
        click = fft_band(rng.normal(0, 1, n), low=400, high=2400) * np.exp(-tt * 55.0) * 0.25
        mix(t0, body + click, pan=pan, gain=amp)

    def add_whoosh(t0: float, dur: float = 0.42, low: float = 280.0, high: float = 2200.0, amp: float = 0.075, pan: float = 0.0) -> None:
        n = int(dur * SR)
        tt = np.arange(n, dtype=np.float64) / SR
        env = np.sin(math.pi * tt / dur) ** 1.6
        nz = fft_band(rng.normal(0, 1, n), low=low, high=high)
        nz /= max(1e-6, np.max(np.abs(nz)))
        mix(t0, nz * env, pan=pan, gain=amp)

    # Evolving harmonic pads across the 9 scenes (D Dorian -> Picardy Dadd9 finale)
    chords = [
        (0.0, 4.0, [38, 45, 53, 57, 64], 0.048, 0.70),    # Dm9 Title
        (4.0, 9.5, [38, 45, 50, 57, 62], 0.052, 0.55),    # D5 Drone Cuneiform
        (9.5, 15.0, [41, 48, 53, 57, 64], 0.050, 0.85),   # Fmaj7 Hieroglyphs
        (15.0, 20.0, [43, 50, 55, 58, 65], 0.048, 0.80),  # Gm7 Phoenician
        (20.0, 25.5, [46, 53, 57, 62, 69], 0.054, 0.95),  # Bbmaj7 Classical
        (25.5, 31.0, [38, 45, 52, 57, 62], 0.046, 0.65),  # Dsus2 Pentatonic Chinese
        (31.0, 36.5, [45, 52, 55, 60, 64], 0.050, 0.90),  # Am7 Gutenberg
        (36.5, 41.5, [41, 48, 55, 60, 64], 0.052, 1.15),  # Fmaj9 Digital
        (41.5, 44.6, [38, 45, 50, 54, 57, 64, 69], 0.062, 1.05),  # Dadd9 Finale lift
    ]
    for t0, t1, ns, amp, br in chords:
        add_pad(t0, t1, ns, amp=amp, bright=br)

    # Title intro chime motif
    for i, m in enumerate([62, 64, 69, 74]):
        add_pluck(0.55 + i * 0.62, m, dur=1.6, amp=0.075, pan=-0.3 + i * 0.2, timbre="harp")

    # Scene 1: Cuneiform frame drums + synced wet-clay stylus taps
    beat = 0.625
    t = 4.1
    while t < 9.3:
        add_drum(t, 132, 48, 8.5, 0.14, pan=-0.12)
        if t + beat * 0.5 < 9.3:
            add_drum(t + beat * 0.5, 220, 95, 18.0, 0.06, pan=0.18)
        t += beat
    for k in range(24):
        st = 4.0 + 0.65 + (k / 24.0) * 3.85
        add_drum(st, 280 + (k % 4) * 35, 120, 42.0, 0.055, pan=0.22 + (k % 3) * 0.12)

    # Scene 2: Egyptian lyre/harp shimmer
    arp2 = [53, 57, 60, 64, 69, 64, 60, 57]
    for k in range(17):
        add_pluck(9.65 + k * 0.3125, arp2[k % len(arp2)], dur=1.05, amp=0.078, pan=math.sin(k * 0.8) * 0.55, timbre="harp")

    # Scene 3: Phoenician maritime oud-like pulse + 22 crisp tile flip ticks
    arp3 = [55, 58, 62, 65, 62, 58, 67, 62]
    for k in range(16):
        add_pluck(15.1 + k * 0.3125, arp3[k % len(arp3)], dur=0.72, amp=0.072, pan=-0.35 + (k % 4) * 0.23, timbre="harp")
        if k % 2 == 0:
            add_drum(15.1 + k * 0.3125, 150, 56, 11.0, 0.10, pan=0.0)
    for idx in range(22):
        add_pluck(15.0 + 0.42 + idx * 0.085, 74 + (idx % 5) * 2, dur=0.09, amp=0.025, pan=0.55 - idx * 0.05, timbre="harpsi")

    # Scene 4: Greek & Roman stately chimes + stone chisel pings
    mel4 = [62, 65, 69, 70, 69, 65, 64, 69]
    for k, m in enumerate(mel4):
        add_pluck(20.2 + k * 0.625, m, dur=1.4, amp=0.082, pan=-0.3 + (k % 3) * 0.3, timbre="harp")
    for k in range(14):
        ct = 20.0 + 1.95 + k * 0.16
        n = int(0.06 * SR)
        tt = np.arange(n, dtype=np.float64) / SR
        ping = (np.sin(2 * math.pi * (2400 + (k % 4) * 260) * tt) * 0.4 + fft_band(rng.normal(0, 1, n), 1800, 6000) * 0.5) * np.exp(-tt * 75.0)
        mix(ct, ping, pan=0.25, gain=0.042)

    # Scene 5: Chinese D-pentatonic guzheng w/ gentle vibrato + cinnabar seal thud
    penta = [62, 64, 67, 69, 74, 76, 74, 69, 67, 64, 69, 74]
    for k, m in enumerate(penta):
        add_pluck(25.7 + k * 0.42, m, dur=1.45, amp=0.082, pan=-0.45 + (k % 5) * 0.22, timbre="guzheng", bend=0.012 if k % 3 == 0 else 0.0)
    # Wet brush sweep + elastic seal stamp at 25.5 + 2.65 = 28.15s
    add_whoosh(26.05, dur=0.85, low=600, high=3200, amp=0.048, pan=-0.35)
    add_drum(25.5 + 2.65, 190, 62, 16.0, 0.22, pan=-0.28)
    for k in range(18):
        add_drum(25.5 + 1.20 + k * 0.08, 620 + (k % 3) * 90, 310, 68.0, 0.028, pan=0.25)

    # Scene 6: Gutenberg clockwork harpsichord + 2 deep mechanical press slams
    arp6 = [57, 60, 64, 69, 64, 60, 62, 65, 69, 74, 69, 65, 67, 70, 74, 69, 64]
    for k, m in enumerate(arp6):
        add_pluck(31.15 + k * 0.3125, m, dur=0.52, amp=0.058, pan=-0.4 + (k % 4) * 0.26, timbre="harpsi")
    for hit_t in (31.0 + 1.60, 31.0 + 3.40):
        add_drum(hit_t, 165, 38, 7.5, 0.34, pan=-0.22)
        add_whoosh(hit_t - 0.14, dur=0.20, low=300, high=2600, amp=0.09, pan=-0.22)

    # Scene 7: Digital Unicode FM crystalline arpeggios + tile-flip & typing blips
    arp7 = [65, 69, 72, 76, 79, 76, 72, 69, 67, 71, 74, 79, 81, 79, 74, 71]
    for k in range(28):
        add_pluck(36.62 + k * 0.165, arp7[k % len(arp7)], dur=0.45, amp=0.052, pan=math.cos(k * 0.9) * 0.62, timbre="fm")
        if k % 4 == 0:
            add_drum(36.62 + k * 0.165, 120, 44, 12.0, 0.12, pan=0.0)
    # Cascading grid-flip chimes on the parchment-to-grid transition
    for k in range(10):
        add_pluck(36.46 + k * 0.052, 72 + k * 2, dur=0.26, amp=0.042, pan=-0.6 + k * 0.13, timbre="fm")

    # Scene 8: Finale Dadd9 shimmering bell cadence
    for i, m in enumerate([62, 66, 69, 74, 76, 81]):
        add_pluck(41.58 + i * 0.24, m, dur=2.6, amp=0.072, pan=-0.45 + i * 0.18, timbre="harp")

    # Synchronized scene transition whooshes
    for _, ts, _, kind, _ in SCENES[1:]:
        if kind == "papyrus":
            add_whoosh(ts - 0.08, dur=0.48, low=850, high=3800, amp=0.072, pan=0.0)
        elif kind == "brush":
            add_whoosh(ts - 0.08, dur=0.46, low=520, high=3400, amp=0.068, pan=-0.1)
        elif kind == "press":
            add_drum(ts + 0.18, 175, 45, 10.0, 0.18, pan=0.0)
        else:
            add_whoosh(ts - 0.08, dur=0.40, low=240, high=2100, amp=0.065, pan=0.05)

    # Lightweight stereo ping-pong multi-tap reverb tail
    wet_l = np.zeros_like(left)
    wet_r = np.zeros_like(right)
    for ti, (dt, dec) in enumerate(((0.083, 0.24), (0.139, 0.18), (0.211, 0.13), (0.313, 0.09), (0.443, 0.06))):
        sh = int(dt * SR)
        if ti % 2 == 0:
            wet_l[sh:] += right[:-sh] * dec
            wet_r[sh:] += left[:-sh] * dec
        else:
            wet_l[sh:] += left[:-sh] * dec
            wet_r[sh:] += right[:-sh] * dec
    wet_l = fft_band(wet_l, high=3600.0)
    wet_r = fft_band(wet_r, high=3600.0)
    left = left + wet_l * 0.72
    right = right + wet_r * 0.72

    # Master fade-in/out & warm tanh soft limiter
    fi = int(0.08 * SR)
    fo = int(0.85 * SR)
    left[:fi] *= np.linspace(0.0, 1.0, fi)
    right[:fi] *= np.linspace(0.0, 1.0, fi)
    fade_out = np.linspace(1.0, 0.0, fo) ** 1.6
    left[-fo:] *= fade_out
    right[-fo:] *= fade_out

    peak = max(1e-6, float(max(np.max(np.abs(left)), np.max(np.abs(right)))))
    norm = min(1.8, 0.92 / peak)
    stereo = np.empty((N_SAMPLES, 2), dtype=np.int16)
    stereo[:, 0] = np.clip(np.tanh(left * norm * 1.15) * 29800.0, -32767, 32767).astype(np.int16)
    stereo[:, 1] = np.clip(np.tanh(right * norm * 1.15) * 29800.0, -32767, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(stereo.tobytes())


def find_ffmpeg() -> str:
    for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", shutil.which("ffmpeg")):
        if cand and os.path.exists(cand):
            return cand
    raise RuntimeError("ffmpeg binary not found (expected /opt/homebrew/bin/ffmpeg)")


def main() -> None:
    t_start = time.perf_counter()
    out_path = Path(__file__).resolve().parent / "output.mp4"
    ffmpeg_bin = find_ffmpeg()

    print("Initializing fonts and procedural visual assets...", flush=True)
    fonts = FontBank()
    assets = build_assets(fonts)

    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_wav.close()
    wav_path = Path(tmp_wav.name)
    tmp_err = tempfile.NamedTemporaryFile(suffix=".log", delete=False)
    tmp_err.close()
    err_path = Path(tmp_err.name)

    try:
        print("Synthesizing 45s stereo soundtrack & SFX...", flush=True)
        synthesize_audio(wav_path)

        cmd = [
            ffmpeg_bin, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
            "-i", str(wav_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
            "-movflags", "+faststart", "-shortest",
            str(out_path),
        ]

        with open(err_path, "wb") as err_fh:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_fh)
            assert proc.stdin is not None
            try:
                for fi in range(TOTAL_FRAMES):
                    t = fi / FPS
                    si = len(SCENES) - 1
                    for idx, (_, s0, s1, _, _) in enumerate(SCENES):
                        if s0 <= t < s1:
                            si = idx
                            break
                    name, s0, _, t_kind, t_frames = SCENES[si]
                    lt = t - s0
                    curr = RENDERERS[name](lt, assets, fonts)
                    start_f = int(round(s0 * FPS))
                    if si > 0 and t_frames > 0 and fi < start_f + t_frames:
                        pname, ps0, _, _, _ = SCENES[si - 1]
                        prev = RENDERERS[pname](t - ps0, assets, fonts)
                        p = (fi - start_f + 0.5) / t_frames
                        frame = blend_transition(prev, curr, p, t_kind, assets["fields"])
                    else:
                        frame = curr
                    proc.stdin.write(np.ascontiguousarray(frame, dtype=np.uint8).tobytes())
                    if (fi + 1) % 150 == 0 or fi == TOTAL_FRAMES - 1:
                        el = time.perf_counter() - t_start
                        print(f"Rendered {fi + 1:4d}/{TOTAL_FRAMES} ({(fi + 1) / FPS:4.1f}s) | {el:5.1f}s elapsed | {(fi + 1) / max(1e-3, el):5.1f} fps", flush=True)
            finally:
                proc.stdin.close()
            rc = proc.wait()

        if rc != 0:
            err_txt = err_path.read_text(errors="replace")[-1200:]
            raise RuntimeError(f"ffmpeg exited with code {rc}:\n{err_txt}")

        mb = out_path.stat().st_size / (1024 * 1024)
        print(f"Done: {out_path} ({mb:.2f} MB) in {time.perf_counter() - t_start:.1f}s", flush=True)
    finally:
        for p in (wav_path, err_path):
            try:
                p.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    main()
