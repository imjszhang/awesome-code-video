"""Original cel-animated protagonist (Huhu the sleepy lop-eared bunny),
fictional product (Cloud-Bunny Marshmallow & retro snack pack), brand badge, and stickers."""

import math
from typing import List, Tuple
from PIL import Image, ImageDraw

from .palette_and_fonts import (
    INK, PURE_WHITE, CREAM, CREAM_SHADE,
    HOT_PINK, PINK_DARK, BRIGHT_YELLOW, YELLOW_SHADE,
    CYAN_TEAL, TEAL_DARK, VIBRANT_PURPLE, PURPLE_DARK,
    BLUSH_PINK, NIGHTCAP_LAV, NIGHTCAP_LAV_SHADE, ORANGE_POP,
    S1_BUNNY_CREAM, S1_BUNNY_SHADE, S1_CAP, S1_CAP_SHADE,
    S1_CAP_POM, S1_BAGS,
)
from .cel_draw import (
    sample_ellipse, sample_rounded_rect, draw_cel_poly, draw_cel_line,
    draw_cel_ellipse, draw_starburst, draw_pop_text, draw_sparkle,
)


def _transform_pts(
    pts: List[Tuple[float, float]],
    cx: float, cy: float,
    scale: float, sx: float, sy: float,
    rot_deg: float,
) -> List[Tuple[float, float]]:
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    out = []
    for lx, ly in pts:
        x = lx * scale * sx
        y = ly * scale * sy
        out.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return out


def _xf_pt(
    lx: float, ly: float,
    cx: float, cy: float,
    scale: float, sx: float, sy: float,
    rot_deg: float,
) -> Tuple[float, float]:
    rad = math.radians(rot_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    x = lx * scale * sx
    y = ly * scale * sy
    return (cx + x * ca - y * sa, cy + x * sa + y * ca)


def draw_huhu(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float = 1.0,
    sx: float = 1.0,
    sy: float = 1.0,
    rot_deg: float = 0.0,
    mood: str = "happy",
    ear_lift: float = 0.2,
    arm_pose: str = "up",
    gloomy: bool = False,
    boil_seed: int = 0,
    tag: str = "huhu",
    cap_flop: float = 0.0,
):
    """Draw original mascot Huhu — a chubby cream-white sleepy lop-eared bunny with a nightcap.

    Local coordinate system: (0, 0) is center of bunny, bottom of feet is around y = +52.
    """
    body_col = S1_BUNNY_CREAM if gloomy else CREAM
    shade_col = S1_BUNNY_SHADE if gloomy else CREAM_SHADE
    ear_inner = (176, 146, 158) if gloomy else BLUSH_PINK
    cap_col = S1_CAP if gloomy else NIGHTCAP_LAV
    cap_shade = S1_CAP_SHADE if gloomy else NIGHTCAP_LAV_SHADE
    pom_col = S1_CAP_POM if gloomy else BRIGHT_YELLOW
    cheek_col = (165, 130, 148) if gloomy else BLUSH_PINK
    w = max(2, int(round(3.2 * scale)))

    def xf(pts):
        return _transform_pts(pts, cx, cy, scale, sx, sy, rot_deg)

    def poly(pts, fill, sid, width=w, outline=INK, amp=1.15):
        draw_cel_poly(draw, xf(pts), fill=fill, outline=outline, width=width,
                      shape_id=f"{tag}_{sid}", boil_seed=boil_seed, boil_amp=amp)

    def line(pts, sid, color=INK, width=w, amp=0.9):
        draw_cel_line(draw, xf(pts), color=color, width=width,
                      shape_id=f"{tag}_{sid}", boil_seed=boil_seed, boil_amp=amp, subdivide=0)

    # 1. Back fluffy tail (peeking slightly on right side when dancing/sitting)
    tail_pts = sample_ellipse(40, 26, 13, 12, steps=14)
    poly(tail_pts, PURE_WHITE if not gloomy else shade_col, "tail")

    # 2. Long floppy lop ears (left & right), clearly visible outside the round mochi body!
    # ear_lift = 0 -> drooping gently outward/downward (58 deg); 0.5 -> flared out; 1.0 -> lifted high (-42 deg)!
    ear_polys = []
    for side in (-1, 1):
        base_x = side * 41
        base_y = -16
        lift_deg = 56.0 - ear_lift * 96.0
        ang = math.radians(lift_deg)
        ear_len = 58.0
        ear_w = 16.5
        epts = []
        steps = 20
        for i in range(steps):
            th = 2.0 * math.pi * i / steps
            u = (math.cos(th) + 1.0) * 0.5  # 0 at base, 1 at tip
            r_w = ear_w * (0.58 + 0.52 * math.sin(u * math.pi * 0.80))
            ex = u * ear_len
            ey = math.sin(th) * r_w
            rx = base_x + side * (ex * math.cos(ang) - ey * math.sin(ang))
            ry = base_y + (ex * math.sin(ang) + ey * math.cos(ang))
            epts.append((rx, ry))

        in_pts = []
        for i in range(14):
            th = 2.0 * math.pi * i / 14
            u = 0.24 + (math.cos(th) + 1.0) * 0.34
            ex = u * ear_len
            ey = math.sin(th) * (ear_w * 0.48)
            rx = base_x + side * (ex * math.cos(ang) - ey * math.sin(ang))
            ry = base_y + (ex * math.sin(ang) + ey * math.cos(ang))
            in_pts.append((rx, ry))
        ear_polys.append((side, epts, in_pts))
        poly(epts, body_col, f"ear_{side}")
        poly(in_pts, ear_inner, f"earin_{side}", outline=None, width=0, amp=0.6)

    # 3. Stubby feet (bottom left & right)
    foot_y = 44 if mood != "dance" else 42
    for side in (-1, 1):
        f_ang = -15 * side if mood == "dance" else 0
        fpts = sample_ellipse(side * 20, foot_y, 14, 9, steps=14, angle_deg=f_ang)
        poly(fpts, body_col, f"foot_{side}")

    # 4. Round plump mochi body + head unified silhouette (ultra cute round teardrop/daifuku shape!)
    body_pts = []
    steps = 30
    for i in range(steps):
        th = 2.0 * math.pi * i / steps
        # Slightly wider lower cheeks/belly, super round and squishy!
        ca, sa = math.cos(th), math.sin(th)
        rx = 46.0 + (5.5 if sa > 0 else -2.0) * abs(sa)
        ry = 45.0
        body_pts.append((ca * rx, sa * ry))
    poly(body_pts, body_col, "body")

    # Flat cel shadow crescent along bottom-right of body (zero gradient!)
    sh_pts = []
    for i in range(14):
        th = math.radians(-10 + i * 14.5)
        sh_pts.append((math.cos(th) * 44.0, math.sin(th) * 42.0))
    for i in range(13, -1, -1):
        th = math.radians(-10 + i * 14.5)
        sh_pts.append((math.cos(th) * 35.0 - 4.0, math.sin(th) * 32.0 - 4.0))
    poly(sh_pts, shade_col, "body_shade", outline=None, width=0, amp=0.5)

    # Re-stroke body outline cleanly on top of flat shadow so ink stays crisp
    draw_cel_poly(draw, xf(body_pts), fill=None, outline=INK, width=w,
                  shape_id=f"{tag}_body", boil_seed=boil_seed, boil_amp=1.15)

    # 5. Cute little arms
    if arm_pose == "down":
        arm_specs = [(-38, 18, 12, 8, 55), (38, 18, 12, 8, -55)]
    elif arm_pose == "up":
        arm_specs = [(-44, -2, 13, 8, 35), (44, -2, 13, 8, -35)]
    elif arm_pose == "wave_l":
        arm_specs = [(-45, -10, 14, 8, 48), (40, 14, 13, 8, -30)]
    elif arm_pose == "wave_r":
        arm_specs = [(-40, 14, 13, 8, 30), (45, -10, 14, 8, -48)]
    else:  # hug
        arm_specs = [(-32, 16, 13, 9, 20), (32, 16, 13, 9, -20)]

    for ai, (ax, ay, arx, ary, aang) in enumerate(arm_specs):
        apts = sample_ellipse(ax, ay, arx, ary, steps=14, angle_deg=aang)
        poly(apts, body_col, f"arm_{ai}")

    # 6. Tilted sleeping nightcap on top of head!
    # Cap flop swings left/right with movement
    tip_x = 34 + cap_flop * 16.0
    tip_y = -62 + abs(cap_flop) * 6.0
    cap_pts = [
        (-28, -35),
        (-22, -58),
        (-2, -70),
        (18, -68),
        (tip_x, tip_y),
        (24, -46),
        (26, -34),
    ]
    poly(cap_pts, cap_col, "cap")
    # Flat darker fold on cap
    fold_pts = [(0, -56), (tip_x - 3, tip_y + 3), (22, -45), (10, -40)]
    poly(fold_pts, cap_shade, "cap_fold", outline=None, width=0, amp=0.5)
    draw_cel_poly(draw, xf(cap_pts), fill=None, outline=INK, width=w,
                  shape_id=f"{tag}_cap", boil_seed=boil_seed, boil_amp=1.1)

    # White fluffy trim cuff of nightcap
    cuff_pts = sample_ellipse(-1, -36, 30, 8.5, steps=18, angle_deg=-5)
    poly(cuff_pts, PURE_WHITE if not gloomy else body_col, "cap_cuff")

    # Yellow pom-pom at tip of nightcap
    pom_pts = sample_ellipse(tip_x + 4, tip_y + 4, 9.5, 9.5, steps=14)
    poly(pom_pts, pom_col, "cap_pom")

    # 7. Facial features!
    # Rosy oval cheeks
    for side in (-1, 1):
        cpts = sample_ellipse(side * 24, 4, 9.5, 5.5, steps=12)
        poly(cpts, cheek_col, f"cheek_{side}", outline=None, width=0, amp=0.5)

    # Eyes by mood
    if mood == "sleepy":
        for side in (-1, 1):
            ex = side * 16
            ey = -7
            # Sleepy under-eye bags (dark crescent)
            bag_pts = [(ex - 8, ey + 6), (ex, ey + 9), (ex + 8, ey + 6)]
            line(bag_pts, f"bag_{side}", color=S1_BAGS, width=max(2, int(2.2 * scale)), amp=0.4)
            # Half-closed heavy eye (dark lower dot + flat heavy top eyelid line)
            e_dot = sample_ellipse(ex, ey + 1, 5.5, 4.0, steps=10)
            poly(e_dot, INK, f"eye_{side}", outline=None, width=0, amp=0.4)
            # Droopy top eyelid covering top half
            lid_pts = [(ex - 9, ey - 1), (ex, ey + 0.5), (ex + 9, ey - 2)]
            line(lid_pts, f"lid_{side}", color=INK, width=max(2, int(3.0 * scale)), amp=0.5)
        # Tiny droopy tired wavy mouth
        mpts = [(-6, 10), (-2, 8), (2, 11), (6, 9)]
        line(mpts, "mouth_sleepy", color=INK, width=max(2, int(2.4 * scale)), amp=0.4)

    elif mood == "shock":
        # Giant bright yellow sparkling star eyes!
        for side in (-1, 1):
            ex, ey = _xf_pt(side * 16, -8, cx, cy, scale, sx, sy, rot_deg)
            draw_starburst(
                draw, ex, ey,
                r_outer=11.5 * scale, r_inner=4.8 * scale,
                points=4, angle_deg=rot_deg + 45,
                fill=BRIGHT_YELLOW, outline=INK, width=max(2, int(2.2 * scale)),
                shape_id=f"{tag}_stareye_{side}", boil_seed=boil_seed, boil_amp=0.6,
            )
            # Tiny white center glint
            draw_cel_ellipse(
                draw, ex, ey, 2.5 * scale, 2.5 * scale,
                fill=PURE_WHITE, outline=None, width=0, steps=8,
                shape_id=f"{tag}_glint_{side}", boil_seed=boil_seed, boil_amp=0.2,
            )
        # Big surprised 'O' mouth!
        mpts = sample_ellipse(0, 10, 8.5, 10.5, steps=14)
        poly(mpts, HOT_PINK, "mouth_shock", width=max(2, int(2.5 * scale)))

    elif mood == "dance":
        # Big gleaming joyful shiny eyes!
        for side in (-1, 1):
            ex, ey = side * 16, -8
            epts = sample_ellipse(ex, ey, 6.8, 8.0, steps=14)
            poly(epts, INK, f"eye_d_{side}", outline=None, width=0, amp=0.4)
            hpts = sample_ellipse(ex - 2.2, ey - 2.6, 2.7, 3.0, steps=10)
            poly(hpts, PURE_WHITE, f"eyeh_{side}", outline=None, width=0, amp=0.2)
            h2 = sample_ellipse(ex + 2.0, ey + 2.5, 1.4, 1.4, steps=8)
            poly(h2, PURE_WHITE, f"eyeh2_{side}", outline=None, width=0, amp=0.1)
        # Wide open ecstatic D-shaped laughing mouth with pink tongue!
        mpts = [(-11, 4), (11, 4), (9, 14), (4, 18), (-4, 18), (-9, 14)]
        poly(mpts, PINK_DARK, "mouth_dance", width=max(2, int(2.5 * scale)))
        tpts = sample_ellipse(0, 14, 6.5, 3.8, steps=10)
        poly(tpts, BLUSH_PINK, "tongue", outline=None, width=0, amp=0.3)

    else:  # "happy" or "hug"
        # Blissful curved happy eyes ^ ^
        for side in (-1, 1):
            ex, ey = side * 16, -7
            arc = [(ex - 8, ey + 2), (ex - 3, ey - 5), (ex + 3, ey - 5), (ex + 8, ey + 2)]
            line(arc, f"heye_{side}", color=INK, width=max(2, int(3.2 * scale)), amp=0.5)
        # Sweet bunny :3 smile!
        s1 = [(-8, 6), (-4, 11), (0, 7), (4, 11), (8, 6)]
        line(s1, "mouth_happy", color=INK, width=max(2, int(2.5 * scale)), amp=0.4)

    # Tiny cute pink triangular nose
    npts = [(-3.2, -1), (3.2, -1), (0, 2.8)]
    poly(npts, HOT_PINK if not gloomy else (150, 115, 130), "nose",
         outline=INK, width=max(1, int(1.6 * scale)), amp=0.3)


def draw_marshmallow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float = 1.0,
    sx: float = 1.0,
    sy: float = 1.0,
    rot_deg: float = 0.0,
    boil_seed: int = 0,
    tag: str = "msh",
):
    """Draw the fictional product: '雲朵兔兔棉花糖' (puffy bunny-shaped marshmallow)."""
    w = max(2, int(round(3.2 * scale)))

    def xf(pts):
        return _transform_pts(pts, cx, cy, scale, sx, sy, rot_deg)

    def poly(pts, fill, sid, width=w, outline=INK, amp=1.1):
        draw_cel_poly(draw, xf(pts), fill=fill, outline=outline, width=width,
                      shape_id=f"{tag}_{sid}", boil_seed=boil_seed, boil_amp=amp)

    # Cute mini puffy bunny ears sticking out the sides of the marshmallow
    for side in (-1, 1):
        epts = sample_ellipse(side * 34, -2, 12, 22, steps=16, angle_deg=side * -24)
        poly(epts, PURE_WHITE, f"mear_{side}")
        # Inner pink blush tint on ear
        inpts = sample_ellipse(side * 34, 0, 5.5, 12, steps=12, angle_deg=side * -24)
        poly(inpts, (255, 206, 226), f"mearin_{side}", outline=None, width=0, amp=0.4)

    # Fluffy cloud-scalloped marshmallow body (6 soft lobes fused into a pillowy bunny puff!)
    lobes = [
        (0, -18, 28, 22),
        (-20, -10, 22, 20),
        (20, -10, 22, 20),
        (-22, 10, 23, 20),
        (22, 10, 23, 20),
        (0, 14, 30, 22),
    ]
    # Build unified smooth puffy cloud contour using polar modulation
    cpts = []
    steps = 36
    for i in range(steps):
        th = 2.0 * math.pi * i / steps
        # 6 gentle pillowy cloud scallops
        bump = 1.0 + 0.065 * math.cos(6 * th)
        rx = 38.0 * bump
        ry = 31.0 * bump
        cpts.append((rx * math.cos(th), ry * math.sin(th)))
    poly(cpts, PURE_WHITE, "mbody")

    # Flat soft pastel-pink/cream cel shadow on bottom curve (no gradient!)
    sh = []
    for i in range(15):
        th = math.radians(10 + i * 11.5)
        sh.append((35.5 * math.cos(th), 28.5 * math.sin(th)))
    for i in range(14, -1, -1):
        th = math.radians(10 + i * 11.5)
        sh.append((28.0 * math.cos(th), 20.5 * math.sin(th) - 2))
    poly(sh, (255, 226, 238), "mshade", outline=None, width=0, amp=0.5)

    # Re-outline body cleanly
    draw_cel_poly(draw, xf(cpts), fill=None, outline=INK, width=w,
                  shape_id=f"{tag}_mbody", boil_seed=boil_seed, boil_amp=1.1)

    # Glossy flat white/cream marshmallow top shine bean
    hl = sample_ellipse(-15, -15, 8.5, 4.2, steps=12, angle_deg=-22)
    poly(hl, BRIGHT_YELLOW, "mhl", outline=None, width=0, amp=0.3)
    hl2 = sample_ellipse(-15, -15, 6.5, 3.0, steps=10, angle_deg=-22)
    poly(hl2, PURE_WHITE, "mhl2", outline=None, width=0, amp=0.2)

    # Adorable kawaii stamped face on the marshmallow
    for side in (-1, 1):
        epts = sample_ellipse(side * 12, -2, 3.8, 4.4, steps=10)
        poly(epts, INK, f"meye_{side}", outline=None, width=0, amp=0.3)
        ch = sample_ellipse(side * 19, 4, 6.0, 3.4, steps=10)
        poly(ch, BLUSH_PINK, f"mchk_{side}", outline=None, width=0, amp=0.3)
    smile = [(-6, 3), (-3, 7), (0, 4.5), (3, 7), (6, 3)]
    draw_cel_line(draw, xf(smile), color=INK, width=max(2, int(2.2 * scale)),
                  shape_id=f"{tag}_msmile", boil_seed=boil_seed, boil_amp=0.3, subdivide=0)


def draw_product_pack(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float = 1.0,
    sx: float = 1.0,
    sy: float = 1.0,
    rot_deg: float = 0.0,
    boil_seed: int = 0,
    tag: str = "pack",
):
    """Draw the retro 90s '雲朵兔兔棉花糖' snack pouch in hot pink, cyan-teal, and yellow."""
    w = max(2, int(round(3.2 * scale)))

    def xf(pts):
        return _transform_pts(pts, cx, cy, scale, sx, sy, rot_deg)

    def poly(pts, fill, sid, width=w, outline=INK, amp=1.0):
        draw_cel_poly(draw, xf(pts), fill=fill, outline=outline, width=width,
                      shape_id=f"{tag}_{sid}", boil_seed=boil_seed, boil_amp=amp)

    # Crimped zig-zag top & bottom seal tabs (classic 90s candy pillow pack!)
    bw, bh = 54, 68
    crimp_top = [(-bw, -bh)]
    for i in range(9):
        x = -bw + (2 * bw) * (i + 0.5) / 9
        crimp_top.append((x, -bh - 7))
        crimp_top.append((-bw + (2 * bw) * (i + 1) / 9, -bh))
    crimp_top.extend([(bw, -bh + 14), (-bw, -bh + 14)])
    poly(crimp_top, CYAN_TEAL, "ctop")

    crimp_bot = [(-bw, bh - 14), (bw, bh - 14), (bw, bh)]
    for i in range(9, 0, -1):
        x = -bw + (2 * bw) * (i - 0.5) / 9
        crimp_bot.append((x, bh + 7))
        crimp_bot.append((-bw + (2 * bw) * (i - 1) / 9, bh))
    poly(crimp_bot, CYAN_TEAL, "cbot")

    # Main pillowy hot-pink pouch body
    body_pts = sample_rounded_rect(-bw, -bh + 10, bw, bh - 10, radius=10)
    poly(body_pts, HOT_PINK, "pbody")

    # Decorative diagonal cyan-teal stripes (flat cel bands clipped visually inside body)
    stripe1 = [(-bw + 3, -bh + 14), (-bw + 24, -bh + 14), (-bw + 3, -bh + 35)]
    poly(stripe1, CYAN_TEAL, "st1", outline=None, width=0, amp=0.4)
    stripe2 = [(bw - 26, bh - 14), (bw - 3, bh - 14), (bw - 3, bh - 37)]
    poly(stripe2, BRIGHT_YELLOW, "st2", outline=None, width=0, amp=0.4)

    # Flat cel shadow strip on right edge of pouch
    rshade = [(bw - 14, -bh + 12), (bw - 2, -bh + 12), (bw - 2, bh - 12), (bw - 14, bh - 12)]
    poly(rshade, PINK_DARK, "pshade", outline=None, width=0, amp=0.4)

    # Re-outline pouch body
    draw_cel_poly(draw, xf(body_pts), fill=None, outline=INK, width=w,
                  shape_id=f"{tag}_pbody", boil_seed=boil_seed, boil_amp=1.0)

    # Bright yellow scalloped/oval label emblem in the center of the pack
    lbl_pts = sample_ellipse(0, -4, 43, 35, steps=22)
    poly(lbl_pts, BRIGHT_YELLOW, "plbl")

    # Cute mini bunny marshmallow drawn right on the package label!
    mx, my = _xf_pt(0, -4, cx, cy, scale, sx, sy, rot_deg)
    draw_marshmallow(
        draw, mx, my,
        scale=scale * 0.62, sx=sx, sy=sy, rot_deg=rot_deg,
        boil_seed=boil_seed, tag=f"{tag}_mini",
    )

    # Purple bottom banner strip on pack
    ban_pts = sample_rounded_rect(-44, 34, 44, 52, radius=6)
    poly(ban_pts, VIBRANT_PURPLE, "pban", width=max(2, int(2.4 * scale)))

    # Crisp mini text on the pack banner (3 clean bold chars so it never clips!)
    if scale >= 0.72:
        bx, by = _xf_pt(0, 43, cx, cy, scale, sx, sy, rot_deg)
        draw_pop_text(
            img, "雲朵糖", bx, by,
            base_size=int(round(14 * scale)),
            fill=BRIGHT_YELLOW, shadow_color=HOT_PINK, outline_color=INK,
            scale=min(sx, sy), angle_deg=-rot_deg,
            shadow_offset=(2, 2), stroke_ratio=0.14,
            boil_seed=boil_seed, shape_id=f"{tag}_ptxt", extra_bold=False,
        )


def draw_brand_logo(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float = 1.0,
    boil_seed: int = 0,
):
    """Original brand logo plaque: '啵啵雲朵屋' with puffy cloud frame & 'ㄅㄛ ㄅㄛ' tag."""
    if scale <= 0.08:
        return
    # Puffy cloud silhouette behind the brand name (offset cyan shadow + pure white fill + thick ink!)
    cloud_pts = []
    steps = 40
    for i in range(steps):
        th = 2.0 * math.pi * i / steps
        bump = 1.0 + 0.085 * math.cos(8 * th)
        rx = 114.0 * scale * bump
        ry = 34.0 * scale * bump
        cloud_pts.append((cx + rx * math.cos(th), cy + ry * math.sin(th)))

    shadow_pts = [(x + 5 * scale, y + 5 * scale) for (x, y) in cloud_pts]
    draw_cel_poly(draw, shadow_pts, fill=VIBRANT_PURPLE, outline=INK, width=3,
                  shape_id="logo_sh", boil_seed=boil_seed, boil_amp=1.0)
    draw_cel_poly(draw, cloud_pts, fill=PURE_WHITE, outline=INK, width=3,
                  shape_id="logo_bg", boil_seed=boil_seed, boil_amp=1.0)

    # Small playful Zhuyin tag perched cleanly on top-left of cloud: ㄅㄛ ㄅㄛ
    draw_pop_text(
        img, "ㄅㄛ ㄅㄛ", cx - 50 * scale, cy - 29 * scale,
        base_size=15, fill=BRIGHT_YELLOW, shadow_color=HOT_PINK,
        outline_color=INK, scale=scale, angle_deg=-5.0,
        shadow_offset=(2, 2), stroke_ratio=0.15,
        boil_seed=boil_seed, shape_id="logo_zy", extra_bold=False,
    )

    # Main brand name: 啵啵雲朵屋 (crisp high-contrast hot pink + cyan shadow + dark outline on white!)
    draw_pop_text(
        img, "啵啵雲朵屋", cx, cy + 3 * scale,
        base_size=33, fill=HOT_PINK, shadow_color=CYAN_TEAL,
        outline_color=INK, scale=scale, angle_deg=0.0,
        shadow_offset=(3, 3), stroke_ratio=0.11,
        boil_seed=boil_seed, shape_id="logo_main", extra_bold=True,
    )


def draw_new_sticker(
    img: Image.Image,
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float = 1.0,
    angle_deg: float = 11.0,
    boil_seed: int = 0,
):
    """Classic 90s Taiwanese TV commercial '新上市！' 14-point starburst sticker."""
    if scale <= 0.08:
        return
    # High-contrast double starburst: Bright Yellow outer spikes + Hot Pink center + Pure White bold text!
    draw_starburst(
        draw, cx + 3, cy + 3,
        r_outer=52 * scale, r_inner=37 * scale,
        points=14, angle_deg=angle_deg,
        fill=INK, outline=INK, width=2,
        shape_id="new_st_sh", boil_seed=boil_seed, boil_amp=0.9,
    )
    draw_starburst(
        draw, cx, cy,
        r_outer=51 * scale, r_inner=36 * scale,
        points=14, angle_deg=angle_deg,
        fill=BRIGHT_YELLOW, outline=INK, width=3,
        shape_id="new_st_o", boil_seed=boil_seed, boil_amp=1.0,
    )
    draw_starburst(
        draw, cx, cy,
        r_outer=42 * scale, r_inner=31 * scale,
        points=14, angle_deg=angle_deg,
        fill=HOT_PINK, outline=INK, width=2,
        shape_id="new_st_i", boil_seed=boil_seed, boil_amp=0.8,
    )
    draw_pop_text(
        img, "新上市！", cx + 1, cy + 1,
        base_size=21, fill=PURE_WHITE, shadow_color=VIBRANT_PURPLE,
        outline_color=INK, scale=scale, angle_deg=-angle_deg * 0.6,
        shadow_offset=(2, 2), stroke_ratio=0.12,
        boil_seed=boil_seed, shape_id="new_txt", extra_bold=True,
    )
