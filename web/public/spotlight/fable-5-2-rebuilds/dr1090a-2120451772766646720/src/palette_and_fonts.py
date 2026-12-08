"""Color palettes (strictly flat cel colors) and Traditional Chinese font loader."""

import glob
import os
from functools import lru_cache
from PIL import ImageFont

# Base cel canvas size (4:3) before upscaling to 640x480
BASE_W = 480
BASE_H = 360
OUT_W = 640
OUT_H = 480
FPS = 12
DURATION_SEC = 15.0
TOTAL_FRAMES = int(FPS * DURATION_SEC)  # 180 frames

# 120 BPM = 2 beats/sec = 6 frames/beat at 12 fps
BPM = 120.0
FRAMES_PER_BEAT = int(round(FPS * 60.0 / BPM))  # 6

# Scene boundaries (frame indices)
SCENE_CUTS = [0, 48, 78, 138, 180]
# Frames where heavy VHS scene-cut noise is applied (2 frames per cut)
TRANSITION_HEAVY_FRAMES = {0, 1, 48, 49, 78, 79, 138, 139}

# --- Strict Flat Cel Color Palettes (NO gradients!) ---

# Deep ink outline
INK = (25, 14, 46)
INK_DARK = (16, 10, 30)
PURE_WHITE = (255, 255, 255)
CREAM = (255, 247, 230)
CREAM_SHADE = (237, 222, 198)  # Flat cel shadow for bunny/marshmallow

# High-saturation 90s palette
HOT_PINK = (255, 43, 136)      # 桃紅
PINK_DARK = (210, 20, 102)
BRIGHT_YELLOW = (255, 232, 26) # 亮黃
YELLOW_SHADE = (235, 190, 0)
CYAN_TEAL = (0, 229, 184)      # 青綠
TEAL_DARK = (0, 178, 142)
VIBRANT_PURPLE = (138, 46, 255)# 亮紫
PURPLE_DARK = (96, 22, 198)
BLUSH_PINK = (255, 133, 179)
NIGHTCAP_LAV = (182, 128, 255)
NIGHTCAP_LAV_SHADE = (140, 84, 218)
ORANGE_POP = (255, 122, 24)

# Scene 1: Desaturated, gloomy late-night bedroom palette
S1_WALL = (46, 51, 78)
S1_WALL_STRIPE = (39, 43, 68)
S1_FLOOR = (32, 36, 58)
S1_BASEBOARD = (58, 63, 92)
S1_WINDOW_SKY = (24, 29, 52)
S1_WINDOW_FRAME = (66, 72, 102)
S1_MOON = (214, 208, 162)
S1_TABLE = (56, 52, 74)
S1_MUG = (118, 126, 152)
S1_CLOUD = (94, 102, 130)
S1_BUNNY_CREAM = (206, 202, 192)
S1_BUNNY_SHADE = (176, 172, 166)
S1_CAP = (114, 98, 146)
S1_CAP_SHADE = (88, 74, 118)
S1_CAP_POM = (196, 184, 116)
S1_BAGS = (110, 116, 154)
S1_CLOCK_FACE = (186, 190, 204)
S1_VCR_BG = (18, 22, 40)
S1_VCR_TEXT = (224, 232, 255)


def _discover_cjk_font():
    """Find best installed Traditional Chinese + Zhuyin bold font on macOS."""
    candidates = []

    # 1. PingFang TC Semibold (best Taiwan Traditional Chinese glyph shapes + Zhuyin)
    for p in sorted(glob.glob(
        "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*.asset/AssetData/PingFang.ttc"
    )):
        candidates.append((p, 10))  # PingFang TC Semibold
        candidates.append((p, 6))   # PingFang TC Medium

    # 2. Standard macOS system fonts with full TC + Zhuyin support
    candidates.extend([
        ("/System/Library/Fonts/STHeiti Medium.ttc", 0),       # Heiti TC Medium
        ("/System/Library/Fonts/Hiragino Sans GB.ttc", 2),     # Hiragino Sans GB W6
        ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0),
    ])

    for path, idx in candidates:
        if os.path.exists(path):
            try:
                f = ImageFont.truetype(path, 32, index=idx)
                # Sanity check that Traditional Chinese + Zhuyin render
                if f.getbbox("睡") and f.getbbox("ㄅ"):
                    return path, idx
            except Exception:
                continue
    raise RuntimeError("No Traditional Chinese font found on this system.")


FONT_PATH, FONT_INDEX = _discover_cjk_font()


@lru_cache(maxsize=64)
def get_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_PATH, max(8, int(round(size))), index=FONT_INDEX)
