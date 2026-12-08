"""90s Old TV / VHS post-processing filter applied after drawing each 480x360 cel frame,
then upscaled to 640x480 with CRT scanlines, barrel distortion, vignette, and rounded corners."""

import numpy as np
from PIL import Image

from .palette_and_fonts import BASE_W, BASE_H, OUT_W, OUT_H, TRANSITION_HEAVY_FRAMES


# --- Precomputed 640x480 CRT optical maps (barrel distortion, vignette, scanlines, rounded mask) ---

def _build_crt_maps():
    yy, xx = np.mgrid[0:OUT_H, 0:OUT_W].astype(np.float32)
    # Normalized coordinates in [-1, 1]
    nx = (xx - (OUT_W - 1) * 0.5) / ((OUT_W - 1) * 0.5)
    ny = (yy - (OUT_H - 1) * 0.5) / ((OUT_H - 1) * 0.5)
    r2 = nx * nx + ny * ny

    # Barrel distortion: edges bulge slightly outward like curved CRT glass!
    # Inverse warp from output CRT screen coords -> flat source coords
    k_barrel = 0.085
    # Slight shrink factor (0.985) so the curved black CRT bezel edges are subtly visible on all 4 sides
    scale = 1.0 + k_barrel * r2
    src_nx = nx * scale * 1.015
    src_ny = ny * scale * 1.015

    # Source pixel coordinates in [0, OUT_W-1] x [0, OUT_H-1]
    src_x = (src_nx * 0.5 + 0.5) * (OUT_W - 1)
    src_y = (src_ny * 0.5 + 0.5) * (OUT_H - 1)

    # Bilinear interpolation indices & weights
    x0 = np.floor(src_x).astype(np.int32)
    y0 = np.floor(src_y).astype(np.int32)
    wx = (src_x - x0).astype(np.float32)
    wy = (src_y - y0).astype(np.float32)

    x0c = np.clip(x0, 0, OUT_W - 1)
    x1c = np.clip(x0 + 1, 0, OUT_W - 1)
    y0c = np.clip(y0, 0, OUT_H - 1)
    y1c = np.clip(y0 + 1, 0, OUT_H - 1)

    # Smooth rounded-rectangle CRT glass tube mask in distorted source coords
    # This makes both the 4 edges slightly bowed outward AND the 4 corners smoothly rounded!
    aspect = OUT_W / float(OUT_H)
    px = np.abs(src_nx) * aspect
    py = np.abs(src_ny)
    corner_r = 0.19  # Rounded corner radius in normalized units (~46px at 640x480)
    bx = aspect - corner_r
    by = 1.0 - corner_r
    qx = np.maximum(px - bx, 0.0)
    qy = np.maximum(py - by, 0.0)
    sdf = np.sqrt(qx * qx + qy * qy) - corner_r
    # Anti-aliased smooth tube mask (1 inside glass, 0 in black TV bezel)
    edge_soft = 0.014
    tube_mask = np.clip(0.5 - sdf / edge_soft, 0.0, 1.0).astype(np.float32)

    # Corner darkening / Vignette (四角變暗)
    vignette = np.clip(1.0 - 0.24 * r2 - 0.05 * (r2 * r2), 0.54, 1.0).astype(np.float32)

    # Crisp CRT scanlines on 640x480 (subtle phosphor alternating rows)
    scan = np.ones((OUT_H, 1), dtype=np.float32)
    scan[1::2, 0] = 0.81
    scan[0::2, 0] = 1.03

    combined_mul = (vignette * scan * tube_mask)[:, :, None]
    bezel_rgb = np.array([8.0, 8.0, 13.0], dtype=np.float32)
    bezel_add = (1.0 - tube_mask)[:, :, None] * bezel_rgb

    return x0c, x1c, y0c, y1c, wx[:, :, None], wy[:, :, None], combined_mul, bezel_add


_CRT_X0, _CRT_X1, _CRT_Y0, _CRT_Y1, _CRT_WX, _CRT_WY, _CRT_MUL, _CRT_BEZEL = _build_crt_maps()


def _rgb_to_yiq(rgb: np.ndarray):
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    i = 0.5959 * r - 0.2746 * g - 0.3213 * b
    q = 0.2115 * r - 0.5227 * g + 0.3112 * b
    return y, i, q


def _yiq_to_rgb(y: np.ndarray, i: np.ndarray, q: np.ndarray) -> np.ndarray:
    r = y + 0.9563 * i + 0.6210 * q
    g = y - 0.2721 * i - 0.6474 * q
    b = y - 1.1070 * i + 1.7046 * q
    return np.clip(np.stack([r, g, b], axis=2), 0.0, 255.0)


def _smear_right(ch: np.ndarray, shift: int = 3, taps: int = 8) -> np.ndarray:
    """Asymmetric rightward color bleed (NTSC VHS chroma delay + smear to the right)."""
    h, w = ch.shape
    out = np.zeros_like(ch)
    weights = np.exp(-np.arange(taps, dtype=np.float32) / 3.0)
    weights /= weights.sum()
    for k, wt in enumerate(weights):
        s = shift + k
        if s == 0:
            out += wt * ch
        elif s < w:
            out[:, s:] += wt * ch[:, :-s]
            out[:, :s] += wt * ch[:, :1]
    return out


def apply_old_tv_filter(img_480: Image.Image, frame_idx: int) -> Image.Image:
    """Apply full VHS signal artifacts at 480x360, upscale to 640x480, then apply CRT optics."""
    assert img_480.size == (BASE_W, BASE_H), f"Expected 480x360, got {img_480.size}"
    rng = np.random.default_rng(seed=901995 + frame_idx * 7919)
    heavy = frame_idx in TRANSITION_HEAVY_FRAMES

    arr = np.asarray(img_480, dtype=np.float32)
    h, w, _ = arr.shape

    # 1. Per-row horizontal jitter (每一列畫面左右微微錯位)
    if heavy:
        # Heavy VHS cut tracking tear!
        row_shifts = rng.integers(-14, 15, size=h)
        # Add 2-3 huge horizontal tear bands
        for _ in range(3):
            by = int(rng.integers(20, h - 40))
            bh = int(rng.integers(14, 42))
            row_shifts[by:by + bh] += int(rng.choice([-28, -20, 22, 32]))
    else:
        # Subtle per-scanline VHS sync wobble (±1-2 px) + slow gentle wave
        wave = np.sin(np.linspace(0, 6.0 * np.pi, h) + frame_idx * 0.9) * 0.85
        jitter = rng.normal(0.0, 0.72, size=h)
        row_shifts = np.round(wave + jitter).astype(np.int32)
        row_shifts = np.clip(row_shifts, -2, 2)
        # Occasional micro-glitch on 1-2 single rows
        if rng.random() < 0.35:
            gy = int(rng.integers(15, h - 25))
            row_shifts[gy:gy + 2] += int(rng.choice([-4, 4]))

    # Bottom VHS head-switching distorted noise band (最底下有幾列歪掉的雜訊帶)
    band_h = 11
    band_start = h - band_h
    for k in range(band_h):
        # Progressive horizontal skew + chaotic tracking wobble in bottom 11 scanlines
        skew = int(8 + k * 2.1 + rng.integers(-6, 7))
        row_shifts[band_start + k] = skew

    # Vectorized per-row horizontal shift (roll/clamp)
    col_idx = np.arange(w)[None, :] - row_shifts[:, None]
    col_idx = np.clip(col_idx, 0, w - 1)
    row_idx = np.arange(h)[:, None]
    arr = arr[row_idx, col_idx]

    # 2. YIQ conversion -> Rightward Chroma Bleed (顏色往右暈開) + Fine Luma Noise (亮度細雜訊)
    y, i, q = _rgb_to_yiq(arr)

    chroma_shift = 7 if heavy else 3
    chroma_taps = 12 if heavy else 7
    i = _smear_right(i, shift=chroma_shift, taps=chroma_taps)
    q = _smear_right(q, shift=chroma_shift + 1, taps=chroma_taps)

    # Slight VHS analog chroma boost & warmth
    i *= 1.06
    q *= 1.04

    # Fine luma grain noise
    luma_sigma = 30.0 if heavy else 6.8
    y += rng.normal(0.0, luma_sigma, size=(h, w)).astype(np.float32)

    # Extra snow static inside bottom head-switching noise band
    band_noise = rng.normal(0.0, 34.0, size=(band_h, w)).astype(np.float32)
    y[band_start:, :] += band_noise
    # Bright static speckles in bottom tracking strip
    specks = rng.random((band_h, w))
    y[band_start:, :][specks > 0.90] = 245.0
    y[band_start:, :][specks < 0.06] = 18.0
    i[band_start:, :] *= 0.45
    q[band_start:, :] *= 0.45

    # 3. Heavy scene-transition VHS tracking bars & snow (切換場景那兩格雜訊特別重)
    if heavy:
        # Salt-and-pepper tape static streaks (noisy pixel-varied, never flat digital bars)
        for _ in range(18):
            sy = int(rng.integers(0, h - 2))
            sx0 = int(rng.integers(0, w - 30))
            slen = int(rng.integers(30, 220))
            sx1 = min(w, sx0 + slen)
            sh = int(rng.integers(1, 3))
            if rng.random() < 0.72:
                streak = rng.uniform(210.0, 255.0, size=(sh, sx1 - sx0)).astype(np.float32)
            else:
                streak = rng.uniform(40.0, 120.0, size=(sh, sx1 - sx0)).astype(np.float32)
            y[sy:sy + sh, sx0:sx1] = streak
            i[sy:sy + sh, sx0:sx1] *= 0.25
            q[sy:sy + sh, sx0:sx1] *= 0.25
        # Translucent noisy white tracking bar across the frame
        bar_y = int(rng.integers(40, h - 70))
        bar_h = int(rng.integers(16, 34))
        bar_static = rng.uniform(140.0, 255.0, size=(bar_h, w)).astype(np.float32)
        y[bar_y:bar_y + bar_h, :] = y[bar_y:bar_y + bar_h, :] * 0.45 + bar_static * 0.55

    # 4. Occasional horizontal white tape scratches (偶爾有白色橫向刮痕)
    # Deterministic sporadic appearance on ~42% of normal frames
    if (not heavy) and (rng.random() < 0.44):
        n_scratches = 1 if rng.random() < 0.72 else 2
        for _ in range(n_scratches):
            sy = int(rng.integers(12, h - 22))
            sx0 = int(rng.integers(10, w - 70))
            slen = int(rng.integers(32, 145))
            sx1 = min(w, sx0 + slen)
            # Crisp bright white horizontal scratch + tiny dark dropout shadow immediately right
            alpha_s = float(rng.uniform(0.75, 0.98))
            y[sy, sx0:sx1] = y[sy, sx0:sx1] * (1.0 - alpha_s) + 252.0 * alpha_s
            i[sy, sx0:sx1] *= 0.15
            q[sy, sx0:sx1] *= 0.15
            if sx1 + 10 < w:
                y[sy, sx1:sx1 + 8] *= 0.45

    rgb_480 = _yiq_to_rgb(y, i, q).astype(np.uint8)

    # 5. Upscale 480x360 -> 640x480!
    img_640 = Image.fromarray(rgb_480, mode="RGB").resize((OUT_W, OUT_H), resample=Image.BICUBIC)
    src = np.asarray(img_640, dtype=np.float32)

    # 6. Apply precomputed CRT Barrel Distortion + Scanlines + Vignette + Rounded Corners!
    c00 = src[_CRT_Y0, _CRT_X0]
    c10 = src[_CRT_Y0, _CRT_X1]
    c01 = src[_CRT_Y1, _CRT_X0]
    c11 = src[_CRT_Y1, _CRT_X1]

    warped = (
        c00 * (1.0 - _CRT_WX) * (1.0 - _CRT_WY) +
        c10 * _CRT_WX * (1.0 - _CRT_WY) +
        c01 * (1.0 - _CRT_WX) * _CRT_WY +
        c11 * _CRT_WX * _CRT_WY
    )

    out_rgb = np.clip(warped * _CRT_MUL + _CRT_BEZEL, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out_rgb, mode="RGB")
