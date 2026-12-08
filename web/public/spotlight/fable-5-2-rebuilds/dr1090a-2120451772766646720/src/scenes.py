"""Four-act 90s TV commercial storyboard scenes rendered cleanly at 480x360."""

import math
from PIL import Image, ImageDraw

from .palette_and_fonts import (
    BASE_W, BASE_H, INK, PURE_WHITE, CREAM,
    HOT_PINK, PINK_DARK, BRIGHT_YELLOW, CYAN_TEAL, VIBRANT_PURPLE, PURPLE_DARK,
    S1_WALL, S1_WALL_STRIPE, S1_FLOOR, S1_BASEBOARD, S1_WINDOW_SKY,
    S1_WINDOW_FRAME, S1_MOON, S1_TABLE, S1_MUG, S1_CLOUD, S1_CLOCK_FACE,
    S1_VCR_BG, S1_VCR_TEXT,
    get_font,
)
from .cel_draw import (
    draw_cel_poly, draw_cel_line, draw_cel_ellipse, draw_cel_rounded_rect,
    draw_starburst, draw_pop_text, draw_rotating_rays, draw_expanding_rings,
    draw_floating_shapes, draw_sparkle, overshoot_scale,
)
from .characters import (
    draw_huhu, draw_marshmallow, draw_product_pack,
    draw_brand_logo, draw_new_sticker,
)


def _draw_floor_shadow(draw: ImageDraw.ImageDraw, cx: float, cy: float, rx: float, ry: float,
                       color=PURPLE_DARK, boil_seed: int = 0, tag: str = "fsh"):
    draw_cel_ellipse(
        draw, cx, cy, max(8.0, rx), max(3.5, ry),
        fill=color, outline=None, width=0, steps=18,
        shape_id=tag, boil_seed=boil_seed, boil_amp=0.6,
    )


# =============================================================================
# SCENE 1: 開場 — 失眠的深夜日常 (Frames 0 - 47, 0.0s - 4.0s)
# =============================================================================

def render_scene1(frame_idx: int, boil_seed: int) -> Image.Image:
    img = Image.new("RGB", (BASE_W, BASE_H), S1_WALL)
    draw = ImageDraw.Draw(img)

    # 1. Flat vertical striped dark bedroom wallpaper
    for sx in range(0, BASE_W, 32):
        draw.rectangle((sx, 0, sx + 14, 244), fill=S1_WALL_STRIPE)

    # Baseboard & dark floor
    draw.rectangle((0, 236, BASE_W, 250), fill=S1_BASEBOARD)
    draw.rectangle((0, 250, BASE_W, BASE_H), fill=S1_FLOOR)
    draw_cel_line(draw, [(0, 236), (BASE_W, 236)], color=INK, width=3,
                  shape_id="s1_bb1", boil_seed=boil_seed, boil_amp=0.8)
    draw_cel_line(draw, [(0, 250), (BASE_W, 250)], color=INK, width=3,
                  shape_id="s1_bb2", boil_seed=boil_seed, boil_amp=0.8)

    # 2. Night window on left wall (with crescent moon & stars)
    wx0, wy0, wx1, wy1 = 44, 72, 152, 184
    draw_cel_rounded_rect(draw, wx0 - 6, wy0 - 6, wx1 + 6, wy1 + 6, 4,
                          fill=S1_WINDOW_FRAME, outline=INK, width=3,
                          shape_id="s1_wfr", boil_seed=boil_seed, boil_amp=0.9)
    draw_cel_rounded_rect(draw, wx0, wy0, wx1, wy1, 2,
                          fill=S1_WINDOW_SKY, outline=INK, width=3,
                          shape_id="s1_wsky", boil_seed=boil_seed, boil_amp=0.8)
    # Crescent moon (flat circle + overlapping sky circle)
    draw_cel_ellipse(draw, 118, 108, 17, 17, fill=S1_MOON, outline=INK, width=2,
                     steps=18, shape_id="s1_moon", boil_seed=boil_seed, boil_amp=0.6)
    draw_cel_ellipse(draw, 126, 103, 14, 14, fill=S1_WINDOW_SKY, outline=None, width=0,
                     steps=16, shape_id="s1_moonc", boil_seed=boil_seed, boil_amp=0.3)
    # Little flat stars
    for si, (stx, sty) in enumerate([(68, 96), (86, 122), (132, 152)]):
        r = 3.2 if (frame_idx // 6 + si) % 2 == 0 else 2.2
        draw_cel_ellipse(draw, stx, sty, r, r, fill=S1_MOON, outline=None, width=0,
                         steps=8, shape_id=f"s1_st_{si}", boil_seed=boil_seed, boil_amp=0.2)
    # Window cross muntins
    draw_cel_line(draw, [(wx0, (wy0 + wy1) / 2), (wx1, (wy0 + wy1) / 2)], color=S1_WINDOW_FRAME,
                  width=6, shape_id="s1_wm1", boil_seed=boil_seed, boil_amp=0.5)
    draw_cel_line(draw, [((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1)], color=S1_WINDOW_FRAME,
                  width=6, shape_id="s1_wm2", boil_seed=boil_seed, boil_amp=0.5)
    draw_cel_line(draw, [(wx0, (wy0 + wy1) / 2), (wx1, (wy0 + wy1) / 2)], color=INK,
                  width=2, shape_id="s1_wm1k", boil_seed=boil_seed, boil_amp=0.5)
    draw_cel_line(draw, [((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1)], color=INK,
                  width=2, shape_id="s1_wm2k", boil_seed=boil_seed, boil_amp=0.5)

    # 3. Wall clock showing 11:58 (ticking subtly on every beat!)
    clk_x, clk_y = 390, 108
    tick_jitter = 2.0 if (frame_idx % 6 == 0) else 0.0
    draw_cel_ellipse(draw, clk_x, clk_y, 32, 32, fill=S1_WINDOW_FRAME, outline=INK, width=3,
                     steps=22, shape_id="s1_clko", boil_seed=boil_seed, boil_amp=0.8)
    draw_cel_ellipse(draw, clk_x, clk_y, 26, 26, fill=S1_CLOCK_FACE, outline=INK, width=2,
                     steps=20, shape_id="s1_clki", boil_seed=boil_seed, boil_amp=0.6)
    # 12, 3, 6, 9 tick marks
    for k in range(4):
        a = math.radians(k * 90)
        draw.line([(clk_x + 18 * math.cos(a), clk_y + 18 * math.sin(a)),
                   (clk_x + 23 * math.cos(a), clk_y + 23 * math.sin(a))], fill=INK, width=2)
    # Hour hand (~12) and Minute hand (~11:58)
    draw_cel_line(draw, [(clk_x, clk_y), (clk_x - 2, clk_y - 14)], color=INK, width=3,
                  shape_id="s1_ch", boil_seed=boil_seed, boil_amp=0.3, subdivide=0)
    draw_cel_line(draw, [(clk_x, clk_y), (clk_x - 5 + tick_jitter * 0.4, clk_y - 21)], color=INK, width=2,
                  shape_id="s1_cm", boil_seed=boil_seed, boil_amp=0.3, subdivide=0)
    # Second hand ticks every 12 frames (1 second)
    sec_ang = math.radians(-90 + (frame_idx // 12) * 18 + 30)
    draw.line([(clk_x, clk_y), (clk_x + 20 * math.cos(sec_ang), clk_y + 20 * math.sin(sec_ang))],
              fill=(170, 74, 96), width=2)

    # 4. Low bedside table & cold empty mug on right
    draw_cel_rounded_rect(draw, 336, 224, 434, 240, 3, fill=S1_TABLE, outline=INK, width=3,
                          shape_id="s1_ttop", boil_seed=boil_seed, boil_amp=0.8)
    draw_cel_rounded_rect(draw, 346, 240, 360, 286, 2, fill=S1_TABLE, outline=INK, width=3,
                          shape_id="s1_tl1", boil_seed=boil_seed, boil_amp=0.7)
    draw_cel_rounded_rect(draw, 410, 240, 424, 286, 2, fill=S1_TABLE, outline=INK, width=3,
                          shape_id="s1_tl2", boil_seed=boil_seed, boil_amp=0.7)
    # Empty mug
    draw_cel_ellipse(draw, 404, 210, 8, 7, fill=None, outline=INK, width=3,
                     steps=12, shape_id="s1_mugh", boil_seed=boil_seed, boil_amp=0.5)
    draw_cel_rounded_rect(draw, 374, 198, 402, 224, 3, fill=S1_MUG, outline=INK, width=3,
                          shape_id="s1_mug", boil_seed=boil_seed, boil_amp=0.7)

    # 5. Slow, heavy slumped Huhu sitting on the bedroom floor
    slow_t = frame_idx * 0.14
    breath = math.sin(slow_t)
    # Extra slump during sighs (frames 16-24 and 34-44)
    sigh_phase = 0.0
    if 16 <= frame_idx <= 25:
        sigh_phase = math.sin((frame_idx - 16) / 9.0 * math.pi)
    elif 34 <= frame_idx <= 44:
        sigh_phase = math.sin((frame_idx - 34) / 10.0 * math.pi)

    sx = 1.04 + 0.04 * breath + 0.08 * sigh_phase
    sy = 0.96 - 0.04 * breath - 0.07 * sigh_phase
    sway_deg = math.sin(slow_t * 0.6) * 4.5
    ground_y = 286.0
    huhu_cx = 224.0
    huhu_cy = ground_y - 50.0 * 1.12 * sy

    _draw_floor_shadow(draw, huhu_cx, ground_y - 2, 58 * sx, 11, color=(20, 23, 38),
                       boil_seed=boil_seed, tag="s1_hsh")
    draw_huhu(
        draw, huhu_cx, huhu_cy,
        scale=1.12, sx=sx, sy=sy, rot_deg=sway_deg,
        mood="sleepy", ear_lift=-0.12 - 0.05 * sigh_phase,
        arm_pose="down", gloomy=True, boil_seed=boil_seed,
        tag="s1_huhu", cap_flop=0.35 + 0.15 * sigh_phase,
    )

    # 6. Little gloomy cloud hovering over Huhu's head + faint sigh puff
    cld_x = 248 + math.sin(slow_t) * 6
    cld_y = 114 + math.cos(slow_t * 1.2) * 4
    for ci, (ox, oy, rx, ry) in enumerate([(-18, 4, 15, 11), (0, -3, 19, 14), (18, 4, 15, 11)]):
        draw_cel_ellipse(draw, cld_x + ox, cld_y + oy, rx, ry, fill=S1_CLOUD, outline=INK, width=2,
                         steps=14, shape_id=f"s1_gc_{ci}", boil_seed=boil_seed, boil_amp=0.8)
    # Re-fill center of gloomy cloud flat
    draw_cel_ellipse(draw, cld_x, cld_y + 3, 22, 10, fill=S1_CLOUD, outline=None, width=0,
                     steps=14, shape_id="s1_gcf", boil_seed=boil_seed, boil_amp=0.4)
    # Slow gloomy vertical drizzle lines
    for di in range(3):
        lx = cld_x - 14 + di * 14
        ly = cld_y + 18 + ((frame_idx * 2 + di * 5) % 14)
        draw.line([(lx, ly), (lx - 2, ly + 8)], fill=(120, 134, 168), width=2)

    # Drifting sigh puff when sighing
    if sigh_phase > 0.15:
        puff_dx = 34 + (1.0 - sigh_phase) * 26 if frame_idx > 20 else 34 + sigh_phase * 22
        puff_x = huhu_cx + 38 + sigh_phase * 26
        puff_y = huhu_cy + 8 - sigh_phase * 14
        pr = 7 + sigh_phase * 5
        draw_cel_ellipse(draw, puff_x, puff_y, pr, pr * 0.75, fill=(142, 152, 178),
                         outline=INK, width=2, steps=12, shape_id="s1_sigh", boil_seed=boil_seed)

    # Drifting "Zzz...?"
    z_y = 148 - (frame_idx % 24) * 0.8
    draw_pop_text(
        img, "Zzz...?", 308, z_y,
        base_size=17, fill=(156, 166, 196), shadow_color=(42, 48, 72),
        outline_color=INK, scale=1.0, angle_deg=-8,
        shadow_offset=(2, 2), stroke_ratio=0.14,
        boil_seed=boil_seed, shape_id="s1_zzz", extra_bold=False,
    )

    # 7. Corner VCR-style Time Card: "深夜 11:58" (top-left safely inside CRT rounded bezel)
    draw_cel_rounded_rect(draw, 34, 28, 190, 62, 4, fill=S1_VCR_BG, outline=S1_VCR_TEXT,
                          width=2, shape_id="s1_tcard", boil_seed=boil_seed, boil_amp=0.5)
    # Blinking red REC dot + time text (always readable)
    blink_on = (frame_idx // 6) % 2 == 0
    dot_col = (232, 72, 92) if blink_on else (108, 48, 62)
    draw.ellipse((43, 40, 53, 50), fill=dot_col)
    t_str = "深夜 11:58" if blink_on else "深夜 11 58"
    f_tc = get_font(19)
    draw.text((60, 34), t_str, font=f_tc, fill=S1_VCR_TEXT)

    # 8. Gloomy bottom subtitle (fades/pops in smoothly from frame 5)
    if frame_idx >= 5:
        draw_pop_text(
            img, "翻來覆去睡不著...", 240, 322,
            base_size=22, fill=(198, 206, 230), shadow_color=(52, 58, 86),
            outline_color=INK, scale=1.0, angle_deg=0.0,
            shadow_offset=(3, 3), stroke_ratio=0.13,
            boil_seed=boil_seed, shape_id="s1_sub", extra_bold=False,
        )

    return img


# =============================================================================
# SCENE 2: 轉折 — 畫面閃白、商品華麗登場 (Frames 48 - 77, 4.0s - 6.5s)
# =============================================================================

def render_scene2(frame_idx: int, boil_seed: int) -> Image.Image:
    local = frame_idx - 48  # 0 .. 29
    img = Image.new("RGB", (BASE_W, BASE_H), PURE_WHITE)
    draw = ImageDraw.Draw(img)

    # Frames 48-49 (local 0-1): Blinding white flash + jagged hot-pink/yellow reveal burst!
    if local == 0:
        draw.rectangle((0, 0, BASE_W, BASE_H), fill=PURE_WHITE)
        draw_starburst(draw, 240, 180, 260, 110, points=16, angle_deg=8,
                       fill=BRIGHT_YELLOW, outline=HOT_PINK, width=4,
                       shape_id="s2_fl0", boil_seed=boil_seed, boil_amp=2.0)
        draw_starburst(draw, 240, 180, 170, 75, points=12, angle_deg=22,
                       fill=PURE_WHITE, outline=None, width=0,
                       shape_id="s2_fl0i", boil_seed=boil_seed, boil_amp=1.5)
        return img

    if local == 1:
        draw_rotating_rays(draw, 240, 180, PURE_WHITE, BRIGHT_YELLOW, num_rays=16, angle_deg=14)
        draw_starburst(draw, 240, 180, 210, 95, points=14, angle_deg=18,
                       fill=PURE_WHITE, outline=HOT_PINK, width=3,
                       shape_id="s2_fl1", boil_seed=boil_seed, boil_amp=1.8)
        return img

    # Frames 50-77 (local >= 2): EXPLOSIVE HIGH-SATURATION 90s COLORS!
    ray_ang = local * 5.5
    draw_rotating_rays(draw, 280, 195, HOT_PINK, BRIGHT_YELLOW, num_rays=16, angle_deg=ray_ang)

    # Expanding flat cyan-teal accent burst ring right at impact (local 4..10)
    if 3 <= local <= 12:
        ring_r = 45 + (local - 3) * 28
        draw_cel_ellipse(draw, 298, 212, ring_r, ring_r, fill=None, outline=CYAN_TEAL, width=6,
                         steps=28, shape_id="s2_imp_r", boil_seed=boil_seed, boil_amp=1.4)
        draw_cel_ellipse(draw, 298, 212, ring_r + 6, ring_r + 6, fill=None, outline=INK, width=2,
                         steps=28, shape_id="s2_imp_rk", boil_seed=boil_seed, boil_amp=1.4)

    # Floating geometric 90s shapes
    draw_floating_shapes(draw, frame_idx, boil_seed, seed_tag="s2", count=10)

    # Product drop & massive squash-and-stretch landing!
    # local 2-3: dropping fast; local 4: IMPACT SQUASH; local 5: STRETCH REBOUND; local 6+: lively bounce
    ground_y = 282.0
    if local == 2:
        prod_y_off, psx, psy = -130.0, 0.78, 1.28
    elif local == 3:
        prod_y_off, psx, psy = -50.0, 0.80, 1.25
    elif local == 4:
        prod_y_off, psx, psy = 0.0, 1.35, 0.68
    elif local == 5:
        prod_y_off, psx, psy = -18.0, 0.84, 1.22
    elif local == 6:
        prod_y_off, psx, psy = 0.0, 1.12, 0.90
    else:
        b = abs(math.sin((local - 6) * math.pi / 6.0))
        prod_y_off = -10.0 * b
        psx = 1.0 - 0.06 * b
        psy = 1.0 + 0.07 * b

    # Floor shadow under product
    sh_scale = max(0.45, 1.0 + prod_y_off / 180.0)
    _draw_floor_shadow(draw, 304, ground_y + 2, 92 * sh_scale * psx, 14 * sh_scale,
                       color=PURPLE_DARK, boil_seed=boil_seed, tag="s2_psh")

    # Retro snack pack behind + giant Cloud-Bunny Marshmallow in front!
    pack_cy = ground_y - 70.0 * 1.05 * psy + prod_y_off
    draw_product_pack(
        img, draw, 272, pack_cy,
        scale=1.05, sx=psx, sy=psy, rot_deg=-7.0,
        boil_seed=boil_seed, tag="s2_pack",
    )
    msh_cy = ground_y - 34.0 * 1.12 * psy + prod_y_off * 0.92
    draw_marshmallow(
        draw, 356, msh_cy,
        scale=1.12, sx=psx, sy=psy, rot_deg=6.0,
        boil_seed=boil_seed, tag="s2_msh",
    )

    # Starry-eyed shocked Huhu on the left!
    if local < 4:
        hsx, hsy, hy_off, h_ear = 1.12, 0.88, 0.0, 0.45
    elif local == 4:
        hsx, hsy, hy_off, h_ear = 0.78, 1.26, -34.0, 1.05
    elif local == 5:
        hsx, hsy, hy_off, h_ear = 0.86, 1.16, -24.0, 1.0
    elif local == 6:
        hsx, hsy, hy_off, h_ear = 1.20, 0.82, 0.0, 0.75
    else:
        hb = abs(math.sin((local - 6) * math.pi / 6.0))
        hsx, hsy = 1.0 - 0.07 * hb, 1.0 + 0.08 * hb
        hy_off = -12.0 * hb
        h_ear = 0.85 + 0.15 * hb

    huhu_cx = 114.0
    huhu_cy = ground_y - 50.0 * 1.05 * hsy + hy_off
    _draw_floor_shadow(draw, huhu_cx, ground_y + 2, 48 * hsx, 10,
                       color=PURPLE_DARK, boil_seed=boil_seed, tag="s2_hsh")
    draw_huhu(
        draw, huhu_cx, huhu_cy,
        scale=1.05, sx=hsx, sy=hsy, rot_deg=-5.0 if local >= 4 else 0.0,
        mood="shock", ear_lift=h_ear, arm_pose="up",
        gloomy=False, boil_seed=boil_seed, tag="s2_huhu",
        cap_flop=-0.55 if local >= 4 else 0.1,
    )

    # Sparkles around the hero product
    for si, (sx_p, sy_p, sz) in enumerate([(212, 134, 15), (396, 148, 17), (416, 250, 13), (222, 260, 12)]):
        pulse = 0.8 + 0.35 * math.sin(local * 0.9 + si * 1.7)
        draw_sparkle(draw, sx_p, sy_p, sz * pulse,
                     fill=PURE_WHITE if si % 2 == 0 else CYAN_TEAL,
                     outline=INK, angle_deg=local * 8 + si * 25,
                     shape_id=f"s2_spk_{si}", boil_seed=boil_seed)

    # Brief fading flash wash on local 2 (pure white flat starburst corners)
    if local == 2:
        draw_starburst(draw, 240, 180, 140, 55, points=12, angle_deg=15,
                       fill=PURE_WHITE, outline=None, width=0,
                       shape_id="s2_fl2", boil_seed=boil_seed, boil_amp=1.0)

    # Pop-in Headlines (with overshoot!)
    sc_top = overshoot_scale(frame_idx, 52, settle_pulse=0.05)
    if sc_top > 0:
        draw_pop_text(
            img, "救星登場！", 240, 58,
            base_size=44, fill=BRIGHT_YELLOW, shadow_color=CYAN_TEAL,
            outline_color=INK, scale=sc_top, angle_deg=-3.0,
            shadow_offset=(5, 5), stroke_ratio=0.11,
            boil_seed=boil_seed, shape_id="s2_t1", extra_bold=True,
        )

    sc_bot = overshoot_scale(frame_idx, 59, settle_pulse=0.04)
    if sc_bot > 0:
        draw_pop_text(
            img, "雲朵兔兔棉花糖", 282, 322,
            base_size=28, fill=PURE_WHITE, shadow_color=VIBRANT_PURPLE,
            outline_color=INK, scale=sc_bot, angle_deg=0.0,
            shadow_offset=(4, 4), stroke_ratio=0.12,
            boil_seed=boil_seed, shape_id="s2_t2", extra_bold=True,
        )

    return img


# =============================================================================
# SCENE 3: 高潮 — 節拍跳轉＋背景狂換＋大字一個一個彈出 (Frames 78 - 137, 6.5s - 11.5s)
# =============================================================================

def render_scene3(frame_idx: int, boil_seed: int) -> Image.Image:
    local = frame_idx - 78  # 0 .. 59 (10 beats of 6 frames each!)
    beat_idx = local // 6   # 0 .. 9
    beat_f = local % 6      # 0 .. 5

    img = Image.new("RGB", (BASE_W, BASE_H), VIBRANT_PURPLE)
    draw = ImageDraw.Draw(img)

    # 1. Rapidly switching dynamic 90s pop backgrounds!
    if local < 18:
        # 6.5s - 8.0s: Rotating Hot Pink x Bright Yellow rays
        draw_rotating_rays(draw, 240, 185, HOT_PINK, BRIGHT_YELLOW,
                           num_rays=16, angle_deg=local * 7.5, ink_dividers=False)
    elif local < 36:
        # 8.0s - 9.5s: Expanding concentric rings (Purple, Cyan-Teal, Yellow, Pink)
        draw_expanding_rings(draw, 240, 185,
                             [VIBRANT_PURPLE, CYAN_TEAL, BRIGHT_YELLOW, HOT_PINK],
                             ring_width=32.0, phase=local * 0.34, ink_edges=True)
    else:
        # 9.5s - 11.5s: Beat-alternating hyper pop backgrounds!
        if beat_idx % 2 == 0:
            draw_rotating_rays(draw, 240, 185, CYAN_TEAL, VIBRANT_PURPLE,
                               num_rays=18, angle_deg=-local * 9.0, ink_dividers=False)
        else:
            draw_expanding_rings(draw, 240, 185,
                                 [HOT_PINK, BRIGHT_YELLOW, CYAN_TEAL],
                                 ring_width=30.0, phase=local * 0.42, ink_edges=True)

    # Floating triangles, rings, zigzags
    draw_floating_shapes(draw, frame_idx, boil_seed, seed_tag="s3", count=12)

    # In sub-section 3C (9.5s - 11.5s), add bouncing mini marshmallows orbiting Huhu!
    if local >= 36:
        for mi in range(4):
            a = math.radians(local * 14 + mi * 90)
            mx = 240 + 168 * math.cos(a)
            my = 190 + 78 * math.sin(a)
            draw_marshmallow(draw, mx, my, scale=0.42, rot_deg=math.sin(a) * 20,
                             boil_seed=boil_seed, tag=f"s3_orb_{mi}")

    # 2. Huhu's beat-locked JUMP + SPIN + SQUASH & STRETCH choreography!
    # Every 6 frames = 1 full jump cycle; odd beats do a 360° air flip!
    is_spin_beat = (beat_idx % 2 == 1)
    side_dir = 1 if (beat_idx % 2 == 0) else -1

    # (sx, sy, y_off, rot_deg, ear_lift, arm_pose)
    if beat_f == 0:
        # HEAVY LANDING SQUASH!
        sx, sy, y_off = 1.32, 0.72, 0.0
        rot_deg = 0.0
        ear_lift = 0.12
        arm_pose = "down"
    elif beat_f == 1:
        # EXPLOSIVE JUMP LAUNCH STRETCH!
        sx, sy, y_off = 0.76, 1.30, -34.0
        rot_deg = side_dir * 12.0
        ear_lift = 0.95
        arm_pose = "up"
    elif beat_f == 2:
        # HIGH AIR APEX / SPIN 120°!
        sx, sy, y_off = 0.92, 1.12, -62.0
        rot_deg = 120.0 * side_dir if is_spin_beat else side_dir * -16.0
        ear_lift = 1.10
        arm_pose = "wave_l" if side_dir > 0 else "wave_r"
    elif beat_f == 3:
        # HIGH AIR APEX / SPIN 240°!
        sx, sy, y_off = 1.06, 0.96, -58.0
        rot_deg = 240.0 * side_dir if is_spin_beat else side_dir * 16.0
        ear_lift = 1.05
        arm_pose = "up"
    elif beat_f == 4:
        # FALLING STRETCH / COMPLETING SPIN!
        sx, sy, y_off = 0.80, 1.24, -26.0
        rot_deg = 340.0 * side_dir if is_spin_beat else side_dir * 6.0
        ear_lift = 1.02
        arm_pose = "wave_r" if side_dir > 0 else "wave_l"
    else:
        # PRE-IMPACT TOUCHDOWN
        sx, sy, y_off = 1.16, 0.86, -4.0
        rot_deg = 0.0
        ear_lift = 0.45
        arm_pose = "up"

    ground_y = 268.0
    huhu_cx = 240.0 + math.sin(local * 0.28) * 26.0
    # Anchor feet cleanly to ground when landing; center-pivot when spinning!
    huhu_cy = ground_y - 48.0 * 1.10 * sy + y_off

    # Dynamic grounded stage shadow
    sh_factor = max(0.42, 1.0 + y_off / 110.0)
    _draw_floor_shadow(draw, huhu_cx, ground_y + 4, 56 * sh_factor * sx, 11 * sh_factor,
                       color=INK, boil_seed=boil_seed, tag="s3_hsh")

    # Motion impact puff lines on landing (beat_f == 0)
    if beat_f == 0:
        for side in (-1, 1):
            draw_cel_line(draw, [(huhu_cx + side * 56, ground_y + 2),
                                 (huhu_cx + side * 80, ground_y - 10)],
                          color=PURE_WHITE, width=4, shape_id=f"s3_pfw_{side}",
                          boil_seed=boil_seed, subdivide=0)
            draw_cel_line(draw, [(huhu_cx + side * 62, ground_y + 8),
                                 (huhu_cx + side * 86, ground_y + 4)],
                          color=BRIGHT_YELLOW, width=3, shape_id=f"s3_pfy_{side}",
                          boil_seed=boil_seed, subdivide=0)

    # Celebratory starburst aura behind Huhu on high beats
    if beat_f in (2, 3):
        draw_starburst(draw, huhu_cx, huhu_cy, 74, 52, points=10,
                       angle_deg=local * 12, fill=PURE_WHITE, outline=INK, width=2,
                       shape_id="s3_aura", boil_seed=boil_seed, boil_amp=1.0)

    draw_huhu(
        draw, huhu_cx, huhu_cy,
        scale=1.10, sx=sx, sy=sy, rot_deg=rot_deg,
        mood="dance" if beat_f in (1, 2, 3, 4) else "happy",
        ear_lift=ear_lift, arm_pose=arm_pose,
        gloomy=False, boil_seed=boil_seed, tag="s3_huhu",
        cap_flop=math.sin(local * 0.7) * 0.8,
    )

    # 3. BIG KINETIC POP WORDS appearing ONE BY ONE with overshoot bounce-in!
    if local < 24:
        # Beats 0-3 (6.5s - 8.5s): 4 huge corner words popping in one per beat! (safely inside CRT bezel)
        corner_words = [
            (78, "軟！", 106, 80, BRIGHT_YELLOW, HOT_PINK, -10.0),
            (84, "綿！", 374, 80, CYAN_TEAL, VIBRANT_PURPLE, 10.0),
            (90, "Ｑ！", 108, 278, HOT_PINK, BRIGHT_YELLOW, 8.0),
            (96, "彈！", 374, 278, BRIGHT_YELLOW, CYAN_TEAL, -8.0),
        ]
        for wi, (sf, txt, wx, wy, col, scol, ang) in enumerate(corner_words):
            sc = overshoot_scale(frame_idx, sf, settle_pulse=0.06, peak=1.28)
            if sc > 0:
                draw_pop_text(
                    img, txt, wx, wy,
                    base_size=48, fill=col, shadow_color=scol,
                    outline_color=INK, scale=sc, angle_deg=ang,
                    shadow_offset=(5, 5), stroke_ratio=0.11,
                    boil_seed=boil_seed, shape_id=f"s3_cw_{wi}", extra_bold=True,
                )
    elif local < 36:
        # Beats 4-5 (8.5s - 9.5s): Zhuyin + bouncy headline! (compact width for clean CRT margin)
        sc_a = overshoot_scale(frame_idx, 102, settle_pulse=0.05, peak=1.24)
        draw_pop_text(
            img, "ㄅㄛㄅㄛ彈跳！", 240, 62,
            base_size=35, fill=BRIGHT_YELLOW, shadow_color=HOT_PINK,
            outline_color=INK, scale=sc_a, angle_deg=-2.0 if beat_idx % 2 == 0 else 2.0,
            shadow_offset=(4, 4), stroke_ratio=0.11,
            boil_seed=boil_seed, shape_id="s3_bobo", extra_bold=True,
        )
        sc_b = overshoot_scale(frame_idx, 108, settle_pulse=0.05, peak=1.24)
        if sc_b > 0:
            draw_pop_text(
                img, "超Ｑ超軟綿！", 240, 312,
                base_size=32, fill=PURE_WHITE, shadow_color=CYAN_TEAL,
                outline_color=INK, scale=sc_b, angle_deg=1.8,
                shadow_offset=(4, 4), stroke_ratio=0.11,
                boil_seed=boil_seed, shape_id="s3_soft", extra_bold=True,
            )
    else:
        # Beats 6-9 (9.5s - 11.5s): Hyper climax big text popping at top & bottom!
        sc_top = overshoot_scale(frame_idx, 114, settle_pulse=0.06, peak=1.24)
        top_fill = BRIGHT_YELLOW if beat_idx % 2 == 0 else PURE_WHITE
        top_sh = HOT_PINK if beat_idx % 2 == 0 else VIBRANT_PURPLE
        draw_pop_text(
            img, "一口就超好睡！", 240, 60,
            base_size=38, fill=top_fill, shadow_color=top_sh,
            outline_color=INK, scale=sc_top,
            angle_deg=-2.5 if beat_idx % 2 == 0 else 2.5,
            shadow_offset=(4, 4), stroke_ratio=0.11,
            boil_seed=boil_seed, shape_id="s3_climax1", extra_bold=True,
        )
        sc_bot = overshoot_scale(frame_idx, 120, settle_pulse=0.05, peak=1.22)
        if sc_bot > 0:
            draw_pop_text(
                img, "軟綿綿 彈進夢鄉！", 240, 312,
                base_size=28, fill=CYAN_TEAL if beat_idx % 2 == 0 else BRIGHT_YELLOW,
                shadow_color=HOT_PINK, outline_color=INK, scale=sc_bot,
                angle_deg=0.0, shadow_offset=(4, 4), stroke_ratio=0.12,
                boil_seed=boil_seed, shape_id="s3_climax2", extra_bold=True,
            )

    return img


# =============================================================================
# SCENE 4: 結尾 — 商品特寫＋品牌 Logo＋標語＋新上市爆炸貼紙＋搞笑免責聲明
# (Frames 138 - 179, 11.5s - 15.0s)
# =============================================================================

def render_scene4(frame_idx: int, boil_seed: int) -> Image.Image:
    local = frame_idx - 138  # 0 .. 41
    img = Image.new("RGB", (BASE_W, BASE_H), BRIGHT_YELLOW)
    draw = ImageDraw.Draw(img)

    # 1. Festive rotating rays (Bright Yellow x Hot Pink) + subtle flat halo behind product
    draw_rotating_rays(draw, 165, 210, BRIGHT_YELLOW, HOT_PINK,
                       num_rays=16, angle_deg=local * 3.8)
    # Central flat cyan-teal concentric pop ring accent behind product hero
    ring_r = 96 + 6 * math.sin(local * 0.45)
    draw_cel_ellipse(draw, 152, 214, ring_r, ring_r, fill=CYAN_TEAL, outline=INK, width=3,
                     steps=26, shape_id="s4_halo", boil_seed=boil_seed, boil_amp=1.0)
    draw_cel_ellipse(draw, 152, 214, ring_r * 0.78, ring_r * 0.78, fill=PURE_WHITE,
                     outline=INK, width=2, steps=24, shape_id="s4_haloi",
                     boil_seed=boil_seed, boil_amp=0.8)

    # Floating geometric shapes along outer edges
    draw_floating_shapes(draw, frame_idx, boil_seed, seed_tag="s4", count=8)

    # 2. Hero Product Close-Up (Left side) + adorable peeking Huhu!
    sc_prod = overshoot_scale(frame_idx, 138, settle_pulse=0.03)
    bob = math.sin(local * 0.45) * 3.5

    # Floor grounding shadow
    _draw_floor_shadow(draw, 150, 290, 96 * min(1.1, sc_prod), 13,
                       color=PURPLE_DARK, boil_seed=boil_seed, tag="s4_psh")

    # Peeking cozy Huhu hugging behind the hero marshmallow!
    if sc_prod > 0.2:
        draw_huhu(
            draw, 194, 180 + bob * 0.7,
            scale=0.60 * min(1.05, sc_prod), sx=1.0, sy=1.0,
            rot_deg=8.0 + math.sin(local * 0.4) * 4.0,
            mood="hug", ear_lift=0.50, arm_pose="up",
            gloomy=False, boil_seed=boil_seed, tag="s4_huhu",
            cap_flop=0.25,
        )

        # Retro snack pack close-up (nudged slightly left so mini label stays 100% uncovered)
        draw_product_pack(
            img, draw, 102, 206 + bob * 0.5,
            scale=1.00 * min(1.1, sc_prod), rot_deg=-8.0,
            boil_seed=boil_seed, tag="s4_pack",
        )

        # Giant Cloud-Bunny Marshmallow close-up in foreground!
        m_sx = 1.0 + 0.04 * math.sin(local * 0.55)
        m_sy = 1.0 - 0.04 * math.sin(local * 0.55)
        draw_marshmallow(
            draw, 186, 246 - bob * 0.5,
            scale=1.06 * min(1.1, sc_prod), sx=m_sx, sy=m_sy, rot_deg=4.0,
            boil_seed=boil_seed, tag="s4_msh",
        )

    # Sparkles around product
    for si, (sx_p, sy_p, sz) in enumerate([(48, 146, 14), (234, 142, 13), (240, 268, 12)]):
        p = 0.8 + 0.3 * math.sin(local * 0.8 + si * 2.0)
        draw_sparkle(draw, sx_p, sy_p, sz * p, fill=BRIGHT_YELLOW if si == 1 else PURE_WHITE,
                     outline=INK, angle_deg=local * 6 + si * 20,
                     shape_id=f"s4_spk_{si}", boil_seed=boil_seed)

    # 3. Original Brand Logo: 啵啵雲朵屋 (safely inside top CRT curve)
    sc_logo = overshoot_scale(frame_idx, 140, settle_pulse=0.025, peak=1.18)
    draw_brand_logo(img, draw, 178, 66, scale=0.94 * sc_logo, boil_seed=boil_seed)

    # 4. "新上市！" 14-point Starburst Sticker (top-right inside safe area)
    sc_new = overshoot_scale(frame_idx, 144, settle_pulse=0.05, peak=1.22)
    wiggle = 10.0 + math.sin(local * 0.65) * 5.0
    draw_new_sticker(img, draw, 396, 76, scale=0.94 * sc_new, angle_deg=wiggle, boil_seed=boil_seed)

    # 5. Right-side Product Name + Main Slogan Card (with guaranteed overshoot safe margin!)
    sc_pname = overshoot_scale(frame_idx, 145, settle_pulse=0.02, peak=1.18)
    if sc_pname > 0:
        draw_pop_text(
            img, "雲朵兔兔棉花糖", 346, 152,
            base_size=22, fill=PURE_WHITE, shadow_color=VIBRANT_PURPLE,
            outline_color=INK, scale=sc_pname, angle_deg=0.0,
            shadow_offset=(3, 3), stroke_ratio=0.13,
            boil_seed=boil_seed, shape_id="s4_pname", extra_bold=True,
        )

    sc_slogan = overshoot_scale(frame_idx, 148, settle_pulse=0.04, peak=1.22)
    if sc_slogan > 0:
        # Highlight backing pill behind main slogan for ultra-high readability!
        if sc_slogan >= 0.7:
            draw_cel_rounded_rect(
                draw, 250, 182, 446, 238, 14,
                fill=VIBRANT_PURPLE, outline=INK, width=3,
                shape_id="s4_sbox", boil_seed=boil_seed, boil_amp=0.9,
            )
        draw_pop_text(
            img, "睡前來一顆！", 348, 210,
            base_size=27, fill=BRIGHT_YELLOW, shadow_color=HOT_PINK,
            outline_color=INK, scale=sc_slogan, angle_deg=-1.2,
            shadow_offset=(3, 3), stroke_ratio=0.12,
            boil_seed=boil_seed, shape_id="s4_slogan", extra_bold=True,
        )

    sc_tag = overshoot_scale(frame_idx, 153, settle_pulse=0.03, peak=1.18)
    if sc_tag > 0:
        draw_pop_text(
            img, "軟綿綿 彈進夢鄉裡！", 348, 266,
            base_size=18, fill=PURE_WHITE, shadow_color=CYAN_TEAL,
            outline_color=INK, scale=sc_tag, angle_deg=0.0,
            shadow_offset=(3, 3), stroke_ratio=0.14,
            boil_seed=boil_seed, shape_id="s4_subtag", extra_bold=True,
        )

    # 6. Funny tiny disclaimer at the very bottom (crisp & centered well above bottom VHS noise band!)
    disclaimer = "※本品不含真雲朵、真兔子或睡眠時數，吃太快小心彈到天花板。"
    draw.rectangle((40, 314, 440, 338), fill=INK)
    f_disc = get_font(13)
    bbox = draw.textbbox((0, 0), disclaimer, font=f_disc)
    dw = bbox[2] - bbox[0]
    dh = bbox[3] - bbox[1]
    dx = (BASE_W - dw) / 2.0 - bbox[0]
    dy = 326.0 - dh / 2.0 - bbox[1]
    draw.text((dx, dy), disclaimer, font=f_disc, fill=BRIGHT_YELLOW)

    return img


# =============================================================================
# DISPATCHER
# =============================================================================

def render_cel_frame(frame_idx: int) -> Image.Image:
    """Render raw 480x360 flat cel-art frame for given frame index (0..179)."""
    boil_seed = frame_idx // 2  # Line boil re-jitters every 2 frames!
    if frame_idx < 48:
        return render_scene1(frame_idx, boil_seed)
    elif frame_idx < 78:
        return render_scene2(frame_idx, boil_seed)
    elif frame_idx < 138:
        return render_scene3(frame_idx, boil_seed)
    else:
        return render_scene4(frame_idx, boil_seed)
