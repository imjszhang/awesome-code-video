"""Cel-shaded hand-drawn primitives, 2-frame line boil, pop typography, and 90s backgrounds."""

import math
import hashlib
from typing import List, Tuple, Optional
from PIL import Image, ImageDraw

from .palette_and_fonts import (
    BASE_W, BASE_H, INK, PURE_WHITE,
    HOT_PINK, BRIGHT_YELLOW, CYAN_TEAL, VIBRANT_PURPLE,
    get_font,
)


def _seeded_rng_val(shape_id: str, boil_seed: int, idx: int) -> float:
    """Deterministic pseudo-random float in [-1.0, 1.0] for 2-frame line boil."""
    h = hashlib.md5(f"{shape_id}:{boil_seed}:{idx}".encode("utf-8")).digest()
    v = int.from_bytes(h[:4], "little") / 4294967295.0
    return v * 2.0 - 1.0


def jitter_points(
    pts: List[Tuple[float, float]],
    shape_id: str,
    boil_seed: int,
    amp: float = 1.2,
    closed: bool = True,
) -> List[Tuple[float, float]]:
    """Apply subtle deterministic hand-drawn line boil every 2 frames."""
    if amp <= 0:
        return pts
    out = []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        dx = _seeded_rng_val(shape_id, boil_seed, i * 2) * amp
        dy = _seeded_rng_val(shape_id, boil_seed, i * 2 + 1) * amp
        out.append((x + dx, y + dy))
    return out


def sample_ellipse(
    cx: float, cy: float, rx: float, ry: float,
    steps: int = 28, angle_deg: float = 0.0
) -> List[Tuple[float, float]]:
    """Sample points around a rotated ellipse."""
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    pts = []
    for i in range(steps):
        th = 2.0 * math.pi * i / steps
        lx = rx * math.cos(th)
        ly = ry * math.sin(th)
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return pts


def sample_rounded_rect(
    x0: float, y0: float, x1: float, y1: float,
    radius: float, steps_per_corner: int = 4
) -> List[Tuple[float, float]]:
    """Sample points around a rounded rectangle perimeter (with mid-edge points for boil)."""
    r = min(radius, abs(x1 - x0) / 2.0, abs(y1 - y0) / 2.0)
    pts = []
    corners = [
        (x1 - r, y0 + r, -math.pi / 2, 0.0),
        (x1 - r, y1 - r, 0.0, math.pi / 2),
        (x0 + r, y1 - r, math.pi / 2, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]
    for ci, (ccx, ccy, a0, a1) in enumerate(corners):
        for s in range(steps_per_corner + 1):
            a = a0 + (a1 - a0) * (s / steps_per_corner)
            pts.append((ccx + r * math.cos(a), ccy + r * math.sin(a)))
        # Add an edge midpoint to the next corner for organic line boil
        nxt = corners[(ci + 1) % 4]
        ax, ay = pts[-1]
        bx = nxt[0] + r * math.cos(nxt[2])
        by = nxt[1] + r * math.sin(nxt[2])
        pts.append(((ax + bx) * 0.5, (ay + by) * 0.5))
    return pts


def subdivide_polygon(
    pts: List[Tuple[float, float]], seg_len: float = 18.0, closed: bool = True
) -> List[Tuple[float, float]]:
    """Subdivide long polygon edges so line boil affects straight lines organically."""
    out = []
    n = len(pts)
    limit = n if closed else n - 1
    for i in range(limit):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / seg_len))
        for s in range(steps):
            t = s / steps
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if not closed and n > 0:
        out.append(pts[-1])
    return out


def draw_cel_poly(
    draw: ImageDraw.ImageDraw,
    pts: List[Tuple[float, float]],
    fill: Optional[Tuple[int, int, int]],
    outline: Optional[Tuple[int, int, int]] = INK,
    width: int = 3,
    shape_id: str = "poly",
    boil_seed: int = 0,
    boil_amp: float = 1.15,
    subdivide: float = 0.0,
):
    """Draw a flat-filled cel polygon with thick wobbly ink outline."""
    if subdivide > 0:
        pts = subdivide_polygon(pts, seg_len=subdivide, closed=True)
    jpts = jitter_points(pts, shape_id, boil_seed, amp=boil_amp, closed=True)
    if fill is not None:
        draw.polygon(jpts, fill=fill)
    if outline is not None and width > 0:
        closed_pts = jpts + [jpts[0], jpts[1]]
        draw.line(closed_pts, fill=outline, width=width, joint="curve")


def draw_cel_line(
    draw: ImageDraw.ImageDraw,
    pts: List[Tuple[float, float]],
    color: Tuple[int, int, int] = INK,
    width: int = 3,
    shape_id: str = "line",
    boil_seed: int = 0,
    boil_amp: float = 1.0,
    subdivide: float = 16.0,
):
    """Draw an open wobbly cel ink stroke with round caps."""
    if subdivide > 0 and len(pts) >= 2:
        pts = subdivide_polygon(pts, seg_len=subdivide, closed=False)
    jpts = jitter_points(pts, shape_id, boil_seed, amp=boil_amp, closed=False)
    draw.line(jpts, fill=color, width=width, joint="curve")
    # Rounded endcaps
    r = width * 0.45
    if r >= 1.0 and len(jpts) >= 1:
        for ex, ey in (jpts[0], jpts[-1]):
            draw.ellipse((ex - r, ey - r, ex + r, ey + r), fill=color)


def draw_cel_ellipse(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, rx: float, ry: float,
    fill: Optional[Tuple[int, int, int]],
    outline: Optional[Tuple[int, int, int]] = INK,
    width: int = 3,
    angle_deg: float = 0.0,
    steps: int = 26,
    shape_id: str = "ell",
    boil_seed: int = 0,
    boil_amp: float = 1.1,
):
    pts = sample_ellipse(cx, cy, rx, ry, steps=steps, angle_deg=angle_deg)
    draw_cel_poly(
        draw, pts, fill=fill, outline=outline, width=width,
        shape_id=shape_id, boil_seed=boil_seed, boil_amp=boil_amp,
    )


def draw_cel_rounded_rect(
    draw: ImageDraw.ImageDraw,
    x0: float, y0: float, x1: float, y1: float,
    radius: float,
    fill: Optional[Tuple[int, int, int]],
    outline: Optional[Tuple[int, int, int]] = INK,
    width: int = 3,
    shape_id: str = "rrect",
    boil_seed: int = 0,
    boil_amp: float = 1.1,
):
    pts = sample_rounded_rect(x0, y0, x1, y1, radius)
    draw_cel_poly(
        draw, pts, fill=fill, outline=outline, width=width,
        shape_id=shape_id, boil_seed=boil_seed, boil_amp=boil_amp,
    )


def draw_starburst(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, r_outer: float, r_inner: float,
    points: int = 14, angle_deg: float = 0.0,
    fill: Tuple[int, int, int] = BRIGHT_YELLOW,
    outline: Tuple[int, int, int] = INK,
    width: int = 3,
    shape_id: str = "star",
    boil_seed: int = 0,
    boil_amp: float = 1.1,
):
    pts = []
    for i in range(points * 2):
        r = r_outer if i % 2 == 0 else r_inner
        a = math.radians(angle_deg + i * 180.0 / points)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    draw_cel_poly(
        draw, pts, fill=fill, outline=outline, width=width,
        shape_id=shape_id, boil_seed=boil_seed, boil_amp=boil_amp,
    )


# --- Overshoot Bounce-In Animation Curve ---

def overshoot_scale(
    frame_idx: int, start_frame: int, settle_pulse: float = 0.0, peak: float = 1.32
) -> float:
    """Text/object pop-in scale: overshoots past 1.0 then bounces back."""
    dt = frame_idx - start_frame
    if dt < 0:
        return 0.0
    over = peak - 1.0
    curve = [
        0.34,
        1.0 + over * 0.25,
        peak,
        1.0 + over * 0.38,
        1.0 - over * 0.24,
        1.0 + over * 0.14,
        0.99,
    ]
    if dt < len(curve):
        return curve[dt]
    if settle_pulse > 0:
        # Subtle beat-locked bounce after settling
        phase = ((frame_idx % 6) / 6.0) * 2.0 * math.pi
        return 1.0 + settle_pulse * max(0.0, math.cos(phase))
    return 1.0


# --- Chunky 90s Outlined Text with Offset Colorful Shadow ---

def draw_pop_text(
    img: Image.Image,
    text: str,
    cx: float,
    cy: float,
    base_size: int,
    fill: Tuple[int, int, int] = BRIGHT_YELLOW,
    shadow_color: Tuple[int, int, int] = HOT_PINK,
    outline_color: Tuple[int, int, int] = INK,
    scale: float = 1.0,
    angle_deg: float = 0.0,
    shadow_offset: Tuple[int, int] = (4, 4),
    stroke_ratio: float = 0.11,
    boil_seed: int = 0,
    shape_id: str = "txt",
    extra_bold: bool = True,
):
    """Draw chunky 90s TV pop text centered at (cx, cy) with thick outline & offset colored shadow."""
    if scale <= 0.05 or not text:
        return
    size = max(10, int(round(base_size * scale)))
    font = get_font(size)
    stroke_w = max(2, int(round(size * stroke_ratio)))
    sx = int(round(shadow_offset[0] * max(0.6, scale)))
    sy = int(round(shadow_offset[1] * max(0.6, scale)))

    # Measure text tightly
    dummy = ImageDraw.Draw(img)
    bbox = dummy.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad = max(14, stroke_w * 3 + abs(sx) + abs(sy) + 8)
    cw = tw + pad * 2
    ch = th + pad * 2

    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    tx = pad - bbox[0]
    ty = pad - bbox[1]

    # 1. Offset colorful shadow with its own dark outline (for crisp 90s print/cel pop!)
    ld.text(
        (tx + sx, ty + sy), text, font=font,
        fill=shadow_color + (255,),
        stroke_width=stroke_w,
        stroke_fill=outline_color + (255,),
    )

    # 2. Main letter dark outer outline + flat fill
    ld.text(
        (tx, ty), text, font=font,
        fill=fill + (255,),
        stroke_width=stroke_w,
        stroke_fill=outline_color + (255,),
    )

    # 3. Faux-extra-bold fill thickening for chunky 90s display lettering
    if extra_bold and size >= 22:
        for ox, oy in ((1, 0), (0, 1)):
            ld.text(
                (tx + ox, ty + oy), text, font=font,
                fill=fill + (255,),
            )

    if abs(angle_deg) > 0.2:
        layer = layer.rotate(angle_deg, resample=Image.BICUBIC, expand=True)

    # Subtle 2-frame boil jitter on text placement
    jx = int(round(_seeded_rng_val(shape_id, boil_seed, 0) * 1.1))
    jy = int(round(_seeded_rng_val(shape_id, boil_seed, 1) * 1.1))

    px = int(round(cx - layer.width / 2.0)) + jx
    py = int(round(cy - layer.height / 2.0)) + jy
    img.paste(layer, (px, py), layer)


# --- 90s Pop Dynamic Backgrounds (Flat Solid Colors Only, Zero Gradients) ---

def draw_rotating_rays(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float,
    color_a: Tuple[int, int, int],
    color_b: Tuple[int, int, int],
    num_rays: int = 16,
    angle_deg: float = 0.0,
    ink_dividers: bool = False,
    boil_seed: int = 0,
):
    """Rotating retro radiation rays (flat alternating wedges)."""
    draw.rectangle((0, 0, BASE_W, BASE_H), fill=color_a)
    radius = math.hypot(BASE_W, BASE_H) * 1.15
    step = 360.0 / num_rays
    for i in range(0, num_rays, 2):
        a0 = math.radians(angle_deg + i * step)
        a1 = math.radians(angle_deg + (i + 1) * step)
        pts = [
            (cx, cy),
            (cx + radius * math.cos(a0), cy + radius * math.sin(a0)),
            (cx + radius * math.cos(a1), cy + radius * math.sin(a1)),
        ]
        draw.polygon(pts, fill=color_b)
        if ink_dividers:
            draw.line([pts[0], pts[1]], fill=INK, width=2)
            draw.line([pts[0], pts[2]], fill=INK, width=2)


def draw_expanding_rings(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float,
    colors: List[Tuple[int, int, int]],
    ring_width: float = 34.0,
    phase: float = 0.0,
    ink_edges: bool = True,
    boil_seed: int = 0,
):
    """Expanding concentric flat rings moving outward from (cx, cy)."""
    max_r = math.hypot(BASE_W, BASE_H) * 0.92
    n_colors = len(colors)
    offset = (phase % n_colors) * ring_width
    num_rings = int(max_r / ring_width) + n_colors + 2
    # Draw from largest to smallest so inner rings sit cleanly on top
    for i in range(num_rings, -1, -1):
        r = i * ring_width + (offset % ring_width)
        if r <= 1:
            continue
        col_idx = (i - int(phase)) % n_colors
        col = colors[col_idx]
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
        if ink_edges:
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=INK, width=2)


def draw_floating_shapes(
    draw: ImageDraw.ImageDraw,
    frame_idx: int,
    boil_seed: int,
    seed_tag: str = "bg",
    count: int = 12,
    exclude_center: bool = True,
):
    """Floating 90s geometric shapes: triangles, rings/donuts, and zigzags."""
    palette = [HOT_PINK, BRIGHT_YELLOW, CYAN_TEAL, VIBRANT_PURPLE, PURE_WHITE]
    # Fixed aesthetically spaced lanes around the frame
    specs = [
        (46, 56, "tri", 0, 1.0),
        (432, 62, "ring", 1, -1.2),
        (68, 294, "zig", 2, 0.9),
        (418, 286, "tri", 3, -1.0),
        (140, 42, "ring", 2, 1.3),
        (345, 48, "zig", 0, -0.8),
        (36, 178, "zig", 1, 1.1),
        (444, 182, "ring", 0, -1.1),
        (124, 316, "ring", 1, 0.8),
        (352, 314, "tri", 2, -1.3),
        (238, 34, "tri", 4, 1.0),
        (242, 326, "zig", 4, -0.9),
    ]
    for idx, (bx, by, kind, ci, spd) in enumerate(specs[:count]):
        t = frame_idx * 0.22 * spd
        x = bx + math.sin(t + idx * 1.3) * 14.0
        y = by + math.cos(t * 0.85 + idx * 0.9) * 11.0
        ang = frame_idx * 9.0 * spd + idx * 35.0
        col = palette[(ci + (frame_idx // 12)) % len(palette)]
        sid = f"{seed_tag}_geo_{idx}"

        if kind == "tri":
            r = 13.0
            pts = [
                (x + r * math.cos(math.radians(ang + k * 120)),
                 y + r * math.sin(math.radians(ang + k * 120)))
                for k in range(3)
            ]
            draw_cel_poly(draw, pts, fill=col, outline=INK, width=3,
                          shape_id=sid, boil_seed=boil_seed, boil_amp=1.0)
        elif kind == "ring":
            # Donut ring: thick colored ring with dark inner and outer ink outline
            outer_r = 12.0
            inner_r = 5.5
            draw_cel_ellipse(draw, x, y, outer_r, outer_r, fill=col, outline=INK,
                             width=3, steps=16, shape_id=sid + "o", boil_seed=boil_seed, boil_amp=0.9)
            # Punch-look flat center using contrasting dark ink or highlight ring
            draw_cel_ellipse(draw, x, y, inner_r, inner_r, fill=INK, outline=INK,
                             width=1, steps=12, shape_id=sid + "i", boil_seed=boil_seed, boil_amp=0.6)
        elif kind == "zig":
            # Chunky 90s zigzag squiggle with ink backing
            rad = math.radians(ang * 0.4)
            ca, sa = math.cos(rad), math.sin(rad)
            zpts = []
            for k in range(6):
                lx = (k - 2.5) * 7.5
                ly = 5.5 if k % 2 == 0 else -5.5
                zpts.append((x + lx * ca - ly * sa, y + lx * sa + ly * ca))
            draw_cel_line(draw, zpts, color=INK, width=7, shape_id=sid + "k",
                          boil_seed=boil_seed, boil_amp=0.9, subdivide=0)
            draw_cel_line(draw, zpts, color=col, width=3, shape_id=sid + "c",
                          boil_seed=boil_seed, boil_amp=0.6, subdivide=0)


def draw_sparkle(
    draw: ImageDraw.ImageDraw,
    cx: float, cy: float, size: float,
    fill: Tuple[int, int, int] = PURE_WHITE,
    outline: Tuple[int, int, int] = INK,
    angle_deg: float = 0.0,
    shape_id: str = "spk",
    boil_seed: int = 0,
):
    """4-point cel anime sparkle star."""
    pts = []
    for i in range(8):
        r = size if i % 2 == 0 else size * 0.28
        a = math.radians(angle_deg + i * 45.0)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    draw_cel_poly(draw, pts, fill=fill, outline=outline, width=2,
                  shape_id=shape_id, boil_seed=boil_seed, boil_amp=0.8)
