"""
Tokyo Dawn Aerial Pullback: Shiodome Skyscrapers -> Ginza East
Target: Blender 5.2.1 (Cycles / Apple METAL GPU / AgX)
Duration: Strictly 504 frames at 24 fps (21.0 seconds), 28 samples.

Usage:
  Build .blend only:  blender --background --python tokyo_dawn.py
  Build and render:   blender --background --python tokyo_dawn.py -- --render
"""

import math
import random
import sys
from pathlib import Path

import bpy
import bmesh
import mathutils
from mathutils import Euler, Matrix, Vector

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
FPS = 24
FRAME_START = 1
FRAME_END = 504  # 504 / 24 = 21.0 s exactly
RES_X = 1280
RES_Y = 720
SAMPLES = 28
SEED = 20260521

BASE_DIR = Path(__file__).resolve().parent
BLEND_PATH = BASE_DIR / "tokyo_dawn.blend"
RENDER_DIR = BASE_DIR / "render"
RENDER_PREFIX = str(RENDER_DIR / "frame_")

# Direction pointing TOWARD the rising rose-gold dawn sun (+X Tokyo Bay, slight +Y)
SUN_DIR = Vector((0.89, 0.37, 0.265)).normalized()


# ---------------------------------------------------------------------------
# Compatibility & Node Helpers (Blender 5.2 safe)
# ---------------------------------------------------------------------------
def ensure_nodes(owner):
    if getattr(owner, "use_nodes", True) is False:
        owner.use_nodes = True
    return owner.node_tree


def set_bsdf(bsdf, **kwargs):
    """Set only approved Principled BSDF sockets after verifying existence."""
    allowed = {
        "Base Color",
        "Metallic",
        "Roughness",
        "IOR",
        "Transmission Weight",
        "Emission Color",
        "Emission Strength",
    }
    for key, val in kwargs.items():
        if key in allowed and key in bsdf.inputs:
            if key in ("Base Color", "Emission Color") and len(val) == 3:
                val = (val[0], val[1], val[2], 1.0)
            bsdf.inputs[key].default_value = val


def smath(nodes, links, op, a, b=None, clamp=False):
    n = nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    if isinstance(a, (int, float)):
        n.inputs[0].default_value = float(a)
    else:
        links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = float(b)
        else:
            links.new(b, n.inputs[1])
    return n.outputs[0]


def mix_rgba(nodes, links, fac, a, b, blend="MIX", clamp_result=False):
    m = nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend
    m.clamp_factor = True
    m.clamp_result = clamp_result
    a_sock = next(s for s in m.inputs if s.name == "A" and s.type == "RGBA")
    b_sock = next(s for s in m.inputs if s.name == "B" and s.type == "RGBA")
    r_sock = next(s for s in m.outputs if s.name == "Result" and s.type == "RGBA")
    if isinstance(fac, (int, float)):
        m.inputs[0].default_value = float(fac)
    else:
        links.new(fac, m.inputs[0])
    for sock, val in ((a_sock, a), (b_sock, b)):
        if isinstance(val, (tuple, list)):
            sock.default_value = (*val[:3], 1.0) if len(val) == 3 else tuple(val)
        else:
            links.new(val, sock)
    return r_sock


def mix_float(nodes, links, fac, a, b):
    m = nodes.new("ShaderNodeMix")
    m.data_type = "FLOAT"
    m.clamp_factor = True
    a_sock = next(s for s in m.inputs if s.name == "A" and s.type == "VALUE")
    b_sock = next(s for s in m.inputs if s.name == "B" and s.type == "VALUE")
    r_sock = next(s for s in m.outputs if s.name == "Result" and s.type == "VALUE")
    if isinstance(fac, (int, float)):
        m.inputs[0].default_value = float(fac)
    else:
        links.new(fac, m.inputs[0])
    for sock, val in ((a_sock, a), (b_sock, b)):
        if isinstance(val, (int, float)):
            sock.default_value = float(val)
        else:
            links.new(val, sock)
    return r_sock


def iter_fcurves(action):
    """Support both Blender 5.x slotted channelbags and legacy action.fcurves."""
    if action is None:
        return []
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    out = []
    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for cb in getattr(strip, "channelbags", ()):
                out.extend(cb.fcurves)
    return out


def set_action_interp(anim_data, interp="BEZIER", handle_type="AUTO_CLAMPED"):
    if not anim_data or not anim_data.action:
        return
    for fc in iter_fcurves(anim_data.action):
        for kp in fc.keyframe_points:
            kp.interpolation = interp
            if interp == "BEZIER":
                kp.handle_left_type = handle_type
                kp.handle_right_type = handle_type


def make_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def link_mesh(bm, name, col, materials, recalc_normals=True, location=(0.0, 0.0, 0.0)):
    if recalc_normals and len(bm.faces) > 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    for m in materials:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    col.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# BMesh Architectural Primitives (with Metric World-Scale UVs)
# ---------------------------------------------------------------------------
def add_box(bm, uv, cx, cy, z0, sx, sy, sz, mat_side=0, mat_top=None, mat_bot=None):
    if sx <= 1e-4 or sy <= 1e-4 or sz <= 1e-4:
        return
    if mat_top is None:
        mat_top = mat_side
    if mat_bot is None:
        mat_bot = mat_top
    hx, hy = sx * 0.5, sy * 0.5
    x0, x1 = cx - hx, cx + hx
    y0, y1 = cy - hy, cy + hy
    z1 = z0 + sz
    v0 = bm.verts.new((x0, y0, z0))
    v1 = bm.verts.new((x1, y0, z0))
    v2 = bm.verts.new((x1, y1, z0))
    v3 = bm.verts.new((x0, y1, z0))
    v4 = bm.verts.new((x0, y0, z1))
    v5 = bm.verts.new((x1, y0, z1))
    v6 = bm.verts.new((x1, y1, z1))
    v7 = bm.verts.new((x0, y1, z1))

    sides = [
        ((v0, v1, v5, v4), ((0.0, z0), (sx, z0), (sx, z1), (0.0, z1))),
        ((v1, v2, v6, v5), ((0.0, z0), (sy, z0), (sy, z1), (0.0, z1))),
        ((v2, v3, v7, v6), ((0.0, z0), (sx, z0), (sx, z1), (0.0, z1))),
        ((v3, v0, v4, v7), ((0.0, z0), (sy, z0), (sy, z1), (0.0, z1))),
    ]
    for verts, uvs in sides:
        f = bm.faces.new(verts)
        f.material_index = mat_side
        for lp, coord in zip(f.loops, uvs):
            lp[uv].uv = coord

    ft = bm.faces.new((v4, v5, v6, v7))
    ft.material_index = mat_top
    for lp in ft.loops:
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)

    fb = bm.faces.new((v3, v2, v1, v0))
    fb.material_index = mat_bot
    for lp in fb.loops:
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)


def add_prism(bm, uv, pts_xy, z0, z1, mat_side=0, mat_top=None, smooth_sides=False, top_zs=None):
    """Convex/simple polygonal vertical prism with exact metric perimeter UVs."""
    if mat_top is None:
        mat_top = mat_side
    area = 0.0
    n = len(pts_xy)
    for i in range(n):
        x0, y0 = pts_xy[i]
        x1, y1 = pts_xy[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    pts = list(pts_xy) if area >= 0 else list(reversed(pts_xy))
    tzs = list(top_zs) if (top_zs is not None and area >= 0) else (
        list(reversed(top_zs)) if top_zs is not None else [z1] * n
    )
    perim = [0.0]
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        perim.append(perim[-1] + math.hypot(x1 - x0, y1 - y0))

    bot = [bm.verts.new((x, y, z0)) for x, y in pts]
    top = [bm.verts.new((pts[i][0], pts[i][1], tzs[i])) for i in range(n)]
    for i in range(n):
        j = (i + 1) % n
        f = bm.faces.new((bot[i], bot[j], top[j], top[i]))
        f.material_index = mat_side
        f.smooth = smooth_sides
        coords = ((perim[i], z0), (perim[i + 1], z0), (perim[i + 1], tzs[j]), (perim[i], tzs[i]))
        for lp, c in zip(f.loops, coords):
            lp[uv].uv = c

    ft = bm.faces.new(top)
    ft.material_index = mat_top
    for lp in ft.loops:
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)
    fb = bm.faces.new(list(reversed(bot)))
    fb.material_index = mat_top


def add_curved_arc_tower(bm, uv, cx, cy, r_in, r_out, a0, a1, segs, z0, z1, mat_side=0, mat_top=1):
    """Pure-quad crescent arc tower (avoids concave n-gon cap triangulation)."""
    ang = [a0 + (a1 - a0) * (i / segs) for i in range(segs + 1)]
    bi = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z0)) for a in ang]
    bo = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z0)) for a in ang]
    ti = [bm.verts.new((cx + r_in * math.cos(a), cy + r_in * math.sin(a), z1)) for a in ang]
    to = [bm.verts.new((cx + r_out * math.cos(a), cy + r_out * math.sin(a), z1)) for a in ang]

    arc_o = abs(a1 - a0) * r_out
    arc_i = abs(a1 - a0) * r_in
    for i in range(segs):
        u0o, u1o = arc_o * (i / segs), arc_o * ((i + 1) / segs)
        u0i, u1i = arc_i * (i / segs), arc_i * ((i + 1) / segs)
        fo = bm.faces.new((bo[i], bo[i + 1], to[i + 1], to[i]))
        fo.material_index = mat_side
        fo.smooth = True
        for lp, c in zip(fo.loops, ((u0o, z0), (u1o, z0), (u1o, z1), (u0o, z1))):
            lp[uv].uv = c

        fi = bm.faces.new((bi[i + 1], bi[i], ti[i], ti[i + 1]))
        fi.material_index = mat_side
        fi.smooth = True
        for lp, c in zip(fi.loops, ((u1i, z0), (u0i, z0), (u0i, z1), (u1i, z1))):
            lp[uv].uv = c

        ft = bm.faces.new((bi[i].co and ti[i], to[i], to[i + 1], ti[i + 1]))
        ft.material_index = mat_top
        for lp in ft.loops:
            lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)

        fb = bm.faces.new((bi[i + 1], bo[i + 1], bo[i], bi[i]))
        fb.material_index = mat_top

    thick = r_out - r_in
    for verts in ((bi[0], bo[0], to[0], ti[0]), (bo[-1], bi[-1], ti[-1], to[-1])):
        fe = bm.faces.new(verts)
        fe.material_index = mat_side
        for lp, c in zip(fe.loops, ((0.0, z0), (thick, z0), (thick, z1), (0.0, z1))):
            lp[uv].uv = c


def add_cylinder(bm, uv, cx, cy, z0, radius, height, segs=12, mat_idx=0, smooth=True):
    ang = [2.0 * math.pi * i / segs for i in range(segs)]
    bot = [bm.verts.new((cx + radius * math.cos(a), cy + radius * math.sin(a), z0)) for a in ang]
    top = [bm.verts.new((cx + radius * math.cos(a), cy + radius * math.sin(a), z0 + height)) for a in ang]
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new((bot[i], bot[j], top[j], top[i]))
        f.material_index = mat_idx
        f.smooth = smooth
        u0, u1 = i / segs * 2.0 * math.pi * radius, (i + 1) / segs * 2.0 * math.pi * radius
        for lp, c in zip(f.loops, ((u0, z0), (u1, z0), (u1, z0 + height), (u0, z0 + height))):
            lp[uv].uv = c
    ft = bm.faces.new(top)
    ft.material_index = mat_idx
    fb = bm.faces.new(list(reversed(bot)))
    fb.material_index = mat_idx


def add_strut(bm, p0, p1, radius, mat_idx=0, segs=6, smooth=False):
    v0, v1 = Vector(p0), Vector(p1)
    d = v1 - v0
    if d.length < 1e-4:
        return
    w = d.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(w.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    u = w.cross(ref).normalized()
    v = w.cross(u)
    ring0, ring1 = [], []
    for i in range(segs):
        a = 2.0 * math.pi * i / segs + math.pi / segs
        off = (u * math.cos(a) + v * math.sin(a)) * radius
        ring0.append(bm.verts.new(v0 + off))
        ring1.append(bm.verts.new(v1 + off))
    for i in range(segs):
        j = (i + 1) % segs
        f = bm.faces.new((ring0[i], ring0[j], ring1[j], ring1[i]))
        f.material_index = mat_idx
        f.smooth = smooth
    bm.faces.new(ring1).material_index = mat_idx
    bm.faces.new(list(reversed(ring0))).material_index = mat_idx


def add_quad_up(bm, uv, x0, y0, x1, y1, z, mat_idx=0):
    v0 = bm.verts.new((x0, y0, z))
    v1 = bm.verts.new((x1, y0, z))
    v2 = bm.verts.new((x1, y1, z))
    v3 = bm.verts.new((x0, y1, z))
    f = bm.faces.new((v0, v1, v2, v3))
    f.material_index = mat_idx
    for lp in f.loops:
        lp[uv].uv = (lp.vert.co.x, lp.vert.co.y)


def add_swept_profile(bm, uv, centers, profile_2d, mat_indices, closed=True):
    """Sweep a 2D cross-section [(lateral, vertical), ...] along 3D polyline centers."""
    rings = []
    n_pts = len(centers)
    for k, c in enumerate(centers):
        if k == 0:
            t = (centers[1] - centers[0]).normalized()
        elif k == n_pts - 1:
            t = (centers[-1] - centers[-2]).normalized()
        else:
            t = (centers[k + 1] - centers[k - 1]).normalized()
        right = t.cross(Vector((0.0, 0.0, 1.0))).normalized()
        up = Vector((0.0, 0.0, 1.0))
        rings.append([bm.verts.new(c + right * px + up * pz) for px, pz in profile_2d])

    m = len(profile_2d)
    seg_count = m if closed else m - 1
    dist = 0.0
    for k in range(n_pts - 1):
        step = (centers[k + 1] - centers[k]).length
        r0, r1 = rings[k], rings[k + 1]
        for i in range(seg_count):
            j = (i + 1) % m
            f = bm.faces.new((r0[i], r1[i], r1[j], r0[j]))
            f.material_index = mat_indices[i] if isinstance(mat_indices, (list, tuple)) else mat_indices
            for lp, coord in zip(f.loops, ((dist, i), (dist + step, i), (dist + step, j), (dist, j))):
                lp[uv].uv = coord
        dist += step
    if closed and m >= 3:
        cap_mat = mat_indices[0] if isinstance(mat_indices, (list, tuple)) else mat_indices
        bm.faces.new(list(reversed(rings[0]))).material_index = cap_mat
        bm.faces.new(rings[-1]).material_index = cap_mat


# ---------------------------------------------------------------------------
# Procedural Materials (Strictly Safe Principled BSDF Sockets)
# ---------------------------------------------------------------------------
def make_simple_mat(name, color, roughness=0.5, metallic=0.0, emission=None, em_strength=0.0,
                    noise_scale=0.0, noise_var=0.0, bump_strength=0.0):
    mat = bpy.data.materials.new(name)
    nt = ensure_nodes(mat)
    nodes, links = nt.nodes, nt.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(
        bsdf,
        **{
            "Base Color": color,
            "Metallic": metallic,
            "Roughness": roughness,
            "IOR": 1.48,
            "Emission Color": emission if emission else (0.0, 0.0, 0.0),
            "Emission Strength": em_strength,
        },
    )
    if noise_scale > 0.0:
        geo = nodes.new("ShaderNodeNewGeometry")
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 6.0
        tex.inputs["Roughness"].default_value = 0.62
        links.new(geo.outputs["Position"], tex.inputs["Vector"])
        if noise_var > 0.0:
            dark = tuple(max(0.0, c * (1.0 - noise_var)) for c in color[:3])
            lite = tuple(min(1.0, c * (1.0 + noise_var * 0.65)) for c in color[:3])
            col_out = mix_rgba(nodes, links, tex.outputs["Fac"], dark, lite)
            links.new(col_out, bsdf.inputs["Base Color"])
            r_out = mix_float(nodes, links, tex.outputs["Fac"],
                              max(0.04, roughness - 0.14), min(0.98, roughness + 0.14))
            links.new(r_out, bsdf.inputs["Roughness"])
        if bump_strength > 0.0 and "Normal" in bsdf.inputs:
            bmp = nodes.new("ShaderNodeBump")
            bmp.inputs["Strength"].default_value = bump_strength
            bmp.inputs["Distance"].default_value = 0.08
            links.new(tex.outputs["Fac"], bmp.inputs["Height"])
            links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_curtain_wall_mat(
    name,
    glass_col,
    mullion_col,
    bay_w=2.8,
    floor_h=4.0,
    mull_x=0.075,
    spandrel_h=0.25,
    lit_prob=0.28,
    em_power=3.0,
    glass_metal=0.68,
    glass_rough=0.055,
    mull_metal=0.80,
    mull_rough=0.34,
    mech_period=13.0,
    suite_span=2.0,
    warm_bias=0.68,
):
    """Architectural metric-UV glass curtain wall with mullions, spandrels,
    mechanical louver bands, oil-canning bump, and clustered glowing rooms."""
    mat = bpy.data.materials.new(name)
    nt = ensure_nodes(mat)
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, IOR=1.52)

    tc = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(tc.outputs["UV"], sep.inputs["Vector"])

    obj_info = nodes.new("ShaderNodeObjectInfo")

    # Grid coordinates
    u_div = smath(nodes, links, "DIVIDE", sep.outputs["X"], bay_w)
    v_div = smath(nodes, links, "DIVIDE", sep.outputs["Y"], floor_h)
    u_frac = smath(nodes, links, "FRACT", u_div)
    v_frac = smath(nodes, links, "FRACT", v_div)
    u_idx = smath(nodes, links, "FLOOR", u_div)
    v_idx = smath(nodes, links, "FLOOR", v_div)

    # Vertical mullion + horizontal spandrel mask (1.0 = frame, 0.0 = glass)
    ml = smath(nodes, links, "LESS_THAN", u_frac, mull_x)
    mr = smath(nodes, links, "GREATER_THAN", u_frac, 1.0 - mull_x)
    mb = smath(nodes, links, "LESS_THAN", v_frac, spandrel_h)
    mt = smath(nodes, links, "GREATER_THAN", v_frac, 0.95)
    frame_h = smath(nodes, links, "MAXIMUM", ml, mr)
    frame_v = smath(nodes, links, "MAXIMUM", mb, mt)
    frame_mask = smath(nodes, links, "MAXIMUM", frame_h, frame_v, clamp=True)

    # Periodic dark mechanical louver floor (realistic high-rise banding)
    if mech_period > 0.0:
        mp = smath(nodes, links, "FRACT", smath(nodes, links, "DIVIDE",
                   smath(nodes, links, "ADD", v_idx, 1.0), mech_period))
        is_mech = smath(nodes, links, "LESS_THAN", mp, 0.95 / mech_period)
        above_base = smath(nodes, links, "GREATER_THAN", v_idx, 4.0)
        mech_mask = smath(nodes, links, "MULTIPLY", is_mech, above_base, clamp=True)
        frame_mask = smath(nodes, links, "MAXIMUM", frame_mask, mech_mask, clamp=True)

    glass_mask = smath(nodes, links, "SUBTRACT", 1.0, frame_mask, clamp=True)

    # Clustered office-suite WhiteNoise hash (+ irrational offset for clean GPU float32)
    suite_x = smath(nodes, links, "FLOOR", smath(nodes, links, "DIVIDE", u_idx, suite_span))
    comb_s = nodes.new("ShaderNodeCombineXYZ")
    links.new(smath(nodes, links, "ADD", suite_x, 0.37), comb_s.inputs["X"])
    links.new(smath(nodes, links, "ADD", v_idx, 0.71), comb_s.inputs["Y"])
    links.new(smath(nodes, links, "MULTIPLY", obj_info.outputs["Random"], 73.1), comb_s.inputs["Z"])
    wn_suite = nodes.new("ShaderNodeTexWhiteNoise")
    wn_suite.noise_dimensions = "3D"
    links.new(comb_s.outputs["Vector"], wn_suite.inputs["Vector"])
    sep_s = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_suite.outputs["Color"], sep_s.inputs["Color"])

    # Per-pane WhiteNoise hash (slight tint & normal oil-canning jitter)
    comb_p = nodes.new("ShaderNodeCombineXYZ")
    links.new(smath(nodes, links, "ADD", u_idx, 0.19), comb_p.inputs["X"])
    links.new(smath(nodes, links, "ADD", v_idx, 0.53), comb_p.inputs["Y"])
    links.new(smath(nodes, links, "MULTIPLY", obj_info.outputs["Random"], 41.7), comb_p.inputs["Z"])
    wn_pane = nodes.new("ShaderNodeTexWhiteNoise")
    wn_pane.noise_dimensions = "3D"
    links.new(comb_p.outputs["Vector"], wn_pane.inputs["Vector"])
    sep_p = nodes.new("ShaderNodeSeparateColor")
    links.new(wn_pane.outputs["Color"], sep_p.inputs["Color"])

    # Slight glass color variation between panes (simulates blinds/interior depth)
    g_dark = tuple(c * 0.58 for c in glass_col)
    g_lite = tuple(min(1.0, c * 1.28) for c in glass_col)
    glass_var = mix_rgba(nodes, links, sep_p.outputs["Green"], g_dark, g_lite)
    base_col = mix_rgba(nodes, links, frame_mask, glass_var, mullion_col)
    links.new(base_col, bsdf.inputs["Base Color"])

    links.new(mix_float(nodes, links, frame_mask, glass_metal, mull_metal), bsdf.inputs["Metallic"])
    g_r = mix_float(nodes, links, sep_p.outputs["Blue"], max(0.025, glass_rough - 0.02), glass_rough + 0.03)
    links.new(mix_float(nodes, links, frame_mask, g_r, mull_rough), bsdf.inputs["Roughness"])

    # Lit morning window glow (clustered suite probability + subtle ceiling-to-sill gradient)
    lit_rand = mix_float(nodes, links, 0.30, sep_s.outputs["Red"], sep_p.outputs["Red"])
    is_lit = smath(nodes, links, "GREATER_THAN", lit_rand, 1.0 - lit_prob)
    room_grad = mix_float(nodes, links, v_frac, 0.42, 1.18)
    room_dim = mix_float(nodes, links, sep_s.outputs["Green"], 0.45, 1.25)
    em_mask = smath(nodes, links, "MULTIPLY", is_lit, glass_mask)
    em_str = smath(nodes, links, "MULTIPLY", em_mask,
                   smath(nodes, links, "MULTIPLY", room_grad,
                         smath(nodes, links, "MULTIPLY", room_dim, em_power)))

    # Color temperature: warm amber / soft warm white / rare crisp dawn fluorescent
    amber = (1.00, 0.67, 0.32)
    warm_w = (1.00, 0.87, 0.66)
    cool_w = (0.82, 0.91, 1.00)
    t_warm = mix_rgba(nodes, links, sep_s.outputs["Blue"], amber, warm_w)
    is_cool = smath(nodes, links, "GREATER_THAN", sep_s.outputs["Blue"], warm_bias + 0.16)
    em_col = mix_rgba(nodes, links, is_cool, t_warm, cool_w)
    links.new(em_col, bsdf.inputs["Emission Color"])
    links.new(em_str, bsdf.inputs["Emission Strength"])

    # Recessed glass pane & subtle architectural glass oil-canning wave bump
    geo = nodes.new("ShaderNodeNewGeometry")
    wave = nodes.new("ShaderNodeTexNoise")
    wave.inputs["Scale"].default_value = 0.22
    wave.inputs["Detail"].default_value = 2.0
    links.new(geo.outputs["Position"], wave.inputs["Vector"])
    pane_tilt = smath(nodes, links, "MULTIPLY",
                      smath(nodes, links, "ADD",
                            smath(nodes, links, "MULTIPLY", sep_p.outputs["Red"], 0.12),
                            smath(nodes, links, "MULTIPLY", wave.outputs["Fac"], 0.18)),
                      glass_mask)
    height = smath(nodes, links, "ADD", smath(nodes, links, "MULTIPLY", frame_mask, 0.85), pane_tilt)
    if "Normal" in bsdf.inputs:
        bmp = nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.18
        bmp.inputs["Distance"].default_value = 0.09
        links.new(height, bmp.inputs["Height"])
        links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_canal_water_mat():
    mat = bpy.data.materials.new("CanalWater")
    nt = ensure_nodes(mat)
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(
        bsdf,
        **{
            "Base Color": (0.016, 0.036, 0.054),
            "Metallic": 0.22,
            "Roughness": 0.048,
            "IOR": 1.333,
        },
    )

    geo = nodes.new("ShaderNodeNewGeometry")
    mp1 = nodes.new("ShaderNodeMapping")
    mp1.inputs["Scale"].default_value = (0.34, 0.95, 1.0)
    links.new(geo.outputs["Position"], mp1.inputs["Vector"])

    # Subtle animated water drift across 504 frames
    mp1.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    mp1.inputs["Location"].keyframe_insert(data_path="default_value", frame=FRAME_START)
    mp1.inputs["Location"].default_value = (3.4, 1.3, 0.0)
    mp1.inputs["Location"].keyframe_insert(data_path="default_value", frame=FRAME_END)
    set_action_interp(nt.animation_data, interp="LINEAR")

    n1 = nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 0.55
    n1.inputs["Detail"].default_value = 6.0
    n1.inputs["Roughness"].default_value = 0.55
    links.new(mp1.outputs["Vector"], n1.inputs["Vector"])

    n2 = nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 2.6
    n2.inputs["Detail"].default_value = 4.0
    n2.inputs["Roughness"].default_value = 0.62
    links.new(mp1.outputs["Vector"], n2.inputs["Vector"])

    h = mix_float(nodes, links, 0.35, n1.outputs["Fac"], n2.outputs["Fac"])
    if "Normal" in bsdf.inputs:
        bmp = nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.075
        bmp.inputs["Distance"].default_value = 0.06
        links.new(h, bmp.inputs["Height"])
        links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_canal_wall_mat():
    mat = bpy.data.materials.new("CanalQuayWall")
    nt = ensure_nodes(mat)
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    geo = nodes.new("ShaderNodeNewGeometry")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(geo.outputs["Position"], sep.inputs["Vector"])

    tex = nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = 0.45
    tex.inputs["Detail"].default_value = 6.0
    links.new(geo.outputs["Position"], tex.inputs["Vector"])

    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -2.75
    mr.inputs["From Max"].default_value = -1.15
    links.new(sep.outputs["Z"], mr.inputs["Value"])

    wet_col = (0.07, 0.085, 0.075)
    dry_col = mix_rgba(nodes, links, tex.outputs["Fac"], (0.24, 0.24, 0.23), (0.37, 0.36, 0.34))
    links.new(mix_rgba(nodes, links, mr.outputs["Result"], wet_col, dry_col), bsdf.inputs["Base Color"])
    links.new(mix_float(nodes, links, mr.outputs["Result"], 0.24, 0.84), bsdf.inputs["Roughness"])
    set_bsdf(bsdf, Metallic=0.02, IOR=1.48)
    if "Normal" in bsdf.inputs:
        bmp = nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.16
        bmp.inputs["Distance"].default_value = 0.08
        links.new(tex.outputs["Fac"], bmp.inputs["Height"])
        links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_mist_volume_mat():
    """Height-attenuated cool morning mist catching rose-gold directional sunbeams."""
    mat = bpy.data.materials.new("MorningMistVolume")
    nt = ensure_nodes(mat)
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    vol = nodes.new("ShaderNodeVolumeScatter")
    vol.inputs["Color"].default_value = (0.80, 0.86, 0.98, 1.0)
    vol.inputs["Anisotropy"].default_value = 0.64

    geo = nodes.new("ShaderNodeNewGeometry")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(geo.outputs["Position"], sep.inputs["Vector"])

    # Soft exponential-like vertical fade from canal floor (-6m) to z = 134m
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -6.0
    mr.inputs["From Max"].default_value = 134.0
    mr.inputs["To Min"].default_value = 1.0
    mr.inputs["To Max"].default_value = 0.0
    links.new(sep.outputs["Z"], mr.inputs["Value"])

    falloff = smath(nodes, links, "POWER", mr.outputs["Result"], 2.35, clamp=True)
    drift = nodes.new("ShaderNodeTexNoise")
    drift.inputs["Scale"].default_value = 0.0055
    drift.inputs["Detail"].default_value = 3.0
    links.new(geo.outputs["Position"], drift.inputs["Vector"])
    mod = mix_float(nodes, links, drift.outputs["Fac"], 0.78, 1.24)
    dens = smath(nodes, links, "MULTIPLY", smath(nodes, links, "MULTIPLY", falloff, mod), 0.00135)
    links.new(dens, vol.inputs["Density"])
    links.new(vol.outputs["Volume"], out.inputs["Volume"])
    return mat


def build_materials():
    mats = {
        # Shiodome hero skyscraper curtain walls
        "glass_champagne": make_curtain_wall_mat(
            "GlassChampagne", (0.24, 0.30, 0.36), (0.58, 0.56, 0.54),
            bay_w=2.7, floor_h=4.1, spandrel_h=0.22, lit_prob=0.29, em_power=3.1,
            glass_metal=0.74, glass_rough=0.048,
        ),
        "glass_silver": make_curtain_wall_mat(
            "GlassSilver", (0.30, 0.35, 0.41), (0.64, 0.66, 0.69),
            bay_w=2.4, floor_h=4.2, mull_x=0.085, spandrel_h=0.20, lit_prob=0.26, em_power=2.9,
            glass_metal=0.78, glass_rough=0.042,
        ),
        "glass_steel_blue": make_curtain_wall_mat(
            "GlassSteelBlue", (0.14, 0.23, 0.34), (0.14, 0.16, 0.19),
            bay_w=3.0, floor_h=4.2, spandrel_h=0.24, lit_prob=0.33, em_power=3.5,
            glass_metal=0.70, glass_rough=0.052, warm_bias=0.76,
        ),
        "glass_bronze": make_curtain_wall_mat(
            "GlassBronze", (0.25, 0.22, 0.20), (0.42, 0.37, 0.33),
            bay_w=2.6, floor_h=3.8, spandrel_h=0.26, lit_prob=0.34, em_power=3.4,
            glass_metal=0.68, glass_rough=0.056, warm_bias=0.82,
        ),
        "glass_teal": make_curtain_wall_mat(
            "GlassTeal", (0.15, 0.26, 0.29), (0.45, 0.48, 0.50),
            bay_w=2.8, floor_h=4.0, spandrel_h=0.23, lit_prob=0.27, em_power=3.0,
            glass_metal=0.72, glass_rough=0.052,
        ),
        "glass_residential": make_curtain_wall_mat(
            "GlassResidential", (0.20, 0.23, 0.28), (0.64, 0.62, 0.59),
            bay_w=3.1, floor_h=3.2, mull_x=0.11, spandrel_h=0.34, lit_prob=0.28, em_power=3.6,
            glass_metal=0.48, glass_rough=0.08, mull_metal=0.12, mull_rough=0.62,
            mech_period=0.0, suite_span=1.0, warm_bias=0.90,
        ),
        # Ginza East mid-rise commercial & office facades
        "ginza_limestone": make_curtain_wall_mat(
            "GinzaLimestone", (0.15, 0.20, 0.26), (0.66, 0.61, 0.54),
            bay_w=2.9, floor_h=3.7, mull_x=0.14, spandrel_h=0.34, lit_prob=0.24, em_power=2.8,
            glass_metal=0.58, glass_rough=0.07, mull_metal=0.04, mull_rough=0.68, mech_period=0.0,
        ),
        "ginza_slate": make_curtain_wall_mat(
            "GinzaSlate", (0.16, 0.22, 0.28), (0.21, 0.22, 0.25),
            bay_w=2.6, floor_h=3.6, mull_x=0.12, spandrel_h=0.31, lit_prob=0.26, em_power=3.0,
            glass_metal=0.62, glass_rough=0.065, mull_metal=0.22, mull_rough=0.52, mech_period=0.0,
        ),
        "ginza_taupe": make_curtain_wall_mat(
            "GinzaTaupe", (0.18, 0.21, 0.25), (0.50, 0.44, 0.39),
            bay_w=2.5, floor_h=3.5, mull_x=0.15, spandrel_h=0.38, lit_prob=0.22, em_power=2.6,
            glass_metal=0.52, glass_rough=0.08, mull_metal=0.05, mull_rough=0.72, mech_period=0.0,
        ),
        "ginza_white": make_curtain_wall_mat(
            "GinzaWhite", (0.20, 0.27, 0.34), (0.76, 0.75, 0.73),
            bay_w=2.8, floor_h=3.9, mull_x=0.13, spandrel_h=0.28, lit_prob=0.25, em_power=2.7,
            glass_metal=0.65, glass_rough=0.055, mull_metal=0.18, mull_rough=0.46, mech_period=0.0,
        ),
        "skyline_far": make_curtain_wall_mat(
            "SkylineFar", (0.20, 0.25, 0.33), (0.36, 0.38, 0.42),
            bay_w=4.2, floor_h=4.6, mull_x=0.14, spandrel_h=0.35, lit_prob=0.16, em_power=2.0,
            glass_metal=0.55, glass_rough=0.14, mull_metal=0.18, mull_rough=0.68, mech_period=0.0,
        ),
        # Structural & urban surfaces
        "silver_metal": make_simple_mat("SilverMetal", (0.64, 0.66, 0.69), 0.28, 0.86),
        "champagne_metal": make_simple_mat("ChampagneMetal", (0.68, 0.62, 0.56), 0.30, 0.82),
        "dark_steel": make_simple_mat("DarkSteel", (0.09, 0.10, 0.13), 0.34, 0.84),
        "bridge_steel": make_simple_mat("BridgeSteel", (0.36, 0.46, 0.56), 0.32, 0.68),
        "concrete": make_simple_mat("ConcreteViaduct", (0.42, 0.41, 0.39), 0.78, 0.02,
                                    noise_scale=0.18, noise_var=0.22, bump_strength=0.10),
        "sidewalk": make_simple_mat("Sidewalk", (0.44, 0.43, 0.42), 0.74, 0.02,
                                    noise_scale=0.6, noise_var=0.14, bump_strength=0.06),
        "roof": make_simple_mat("RoofSlab", (0.28, 0.28, 0.29), 0.84, 0.04,
                                noise_scale=0.25, noise_var=0.20, bump_strength=0.08),
        "hvac": make_simple_mat("HVACMetal", (0.56, 0.57, 0.59), 0.46, 0.55),
        "asphalt": make_simple_mat("Asphalt", (0.065, 0.068, 0.075), 0.42, 0.04,
                                   noise_scale=0.9, noise_var=0.24, bump_strength=0.09),
        "road_mark": make_simple_mat("RoadMarking", (0.86, 0.84, 0.80), 0.48, 0.0),
        "ground_far": make_simple_mat("GroundFar", (0.14, 0.15, 0.17), 0.85, 0.0),
        "canal_bed": make_simple_mat("CanalBed", (0.02, 0.03, 0.04), 0.95, 0.0),
        "canal_water": make_canal_water_mat(),
        "canal_wall": make_canal_wall_mat(),
        "foliage": make_simple_mat("Foliage", (0.085, 0.165, 0.092), 0.74, 0.0,
                                   noise_scale=0.8, noise_var=0.35, bump_strength=0.18),
        "trunk": make_simple_mat("Trunk", (0.14, 0.11, 0.085), 0.88, 0.0),
        "kabuki_plaster": make_simple_mat("KabukiPlaster", (0.82, 0.79, 0.73), 0.66, 0.0),
        "kabuki_tile": make_simple_mat("KabukiTile", (0.085, 0.095, 0.125), 0.28, 0.28,
                                       noise_scale=2.2, noise_var=0.16, bump_strength=0.12),
        "sign_green": make_simple_mat("HighwaySignGreen", (0.03, 0.26, 0.13), 0.36, 0.15,
                                      emission=(0.04, 0.30, 0.15), em_strength=0.45),
        "train_body": make_simple_mat("TrainBody", (0.76, 0.78, 0.82), 0.24, 0.76),
        "train_stripe": make_simple_mat("TrainStripe", (0.14, 0.46, 0.66), 0.26, 0.45),
        # Emissives
        "lamp_glow": make_simple_mat("LampGlow", (1.0, 0.84, 0.56), 0.2, 0.0,
                                     emission=(1.0, 0.75, 0.40), em_strength=20.0),
        "atrium_glow": make_simple_mat("AtriumGlow", (0.98, 0.84, 0.66), 0.12, 0.2,
                                       emission=(1.0, 0.80, 0.54), em_strength=4.6),
        "crown_glow": make_simple_mat("CrownGlow", (1.0, 0.90, 0.76), 0.2, 0.0,
                                      emission=(1.0, 0.84, 0.66), em_strength=5.8),
        "shop_glow": make_simple_mat("ShopGlow", (1.0, 0.88, 0.72), 0.18, 0.1,
                                     emission=(1.0, 0.82, 0.58), em_strength=4.4),
        "beacon_red": make_simple_mat("BeaconRed", (0.9, 0.08, 0.06), 0.2, 0.0,
                                      emission=(1.0, 0.07, 0.05), em_strength=24.0),
        "headlight": make_simple_mat("Headlight", (1.0, 0.96, 0.86), 0.1, 0.0,
                                     emission=(1.0, 0.93, 0.78), em_strength=28.0),
        "taillight": make_simple_mat("Taillight", (1.0, 0.10, 0.08), 0.1, 0.0,
                                     emission=(1.0, 0.08, 0.06), em_strength=24.0),
        "sign_rose": make_simple_mat("SignRose", (0.95, 0.58, 0.56), 0.25, 0.0,
                                     emission=(1.0, 0.56, 0.52), em_strength=5.6),
        "sign_gold": make_simple_mat("SignGold", (0.98, 0.80, 0.48), 0.25, 0.0,
                                     emission=(1.0, 0.78, 0.44), em_strength=6.0),
        "sign_mint": make_simple_mat("SignMint", (0.58, 0.88, 0.86), 0.25, 0.0,
                                     emission=(0.56, 0.88, 0.86), em_strength=4.8),
        "sign_cream": make_simple_mat("SignCream", (0.98, 0.93, 0.84), 0.25, 0.0,
                                      emission=(1.0, 0.92, 0.80), em_strength=5.4),
        # Vehicle paint finishes
        "car_dark": make_simple_mat("CarDark", (0.06, 0.07, 0.10), 0.18, 0.65),
        "car_silver": make_simple_mat("CarSilver", (0.62, 0.64, 0.68), 0.20, 0.78),
        "car_white": make_simple_mat("CarWhite", (0.82, 0.82, 0.80), 0.22, 0.35),
        "car_taxi": make_simple_mat("CarTaxi", (0.78, 0.58, 0.14), 0.22, 0.40),
        "mist_vol": make_mist_volume_mat(),
    }

    # Subtle gentle pulse on rooftop aviation warning beacons
    beacon_bsdf = next(
        n for n in mats["beacon_red"].node_tree.nodes if n.type == "BSDF_PRINCIPLED"
    )
    if "Emission Strength" in beacon_bsdf.inputs:
        es = beacon_bsdf.inputs["Emission Strength"]
        for f in range(FRAME_START, FRAME_END + 1, 24):
            es.default_value = 30.0 if ((f // 24) % 2 == 0) else 5.0
            es.keyframe_insert(data_path="default_value", frame=f)
        set_action_interp(mats["beacon_red"].node_tree.animation_data, interp="BEZIER")

    return mats


# ---------------------------------------------------------------------------
# World Dawn Sky & Lighting
# ---------------------------------------------------------------------------
def setup_world_and_lights(scene, mats):
    col = make_collection("Atmosphere_Lights")

    world = bpy.data.worlds.new("TokyoDawnWorld")
    scene.world = world
    nt = ensure_nodes(world)
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.65

    tc = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    # Vertical dawn sky gradient (warm pastel rose-gold horizon -> cool morning blue zenith)
    mr = nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 0.72
    links.new(sep.outputs["Z"], mr.inputs["Value"])

    ramp = nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    stops = [
        (0.00, (1.00, 0.62, 0.53, 1.0)),  # warm pastel rose-peach horizon
        (0.09, (0.98, 0.69, 0.66, 1.0)),  # soft rose-gold blush
        (0.22, (0.78, 0.68, 0.82, 1.0)),  # pastel lavender-lilac
        (0.42, (0.45, 0.57, 0.82, 1.0)),  # cool morning periwinkle
        (0.72, (0.24, 0.36, 0.64, 1.0)),  # crisp dawn cerulean
        (1.00, (0.12, 0.21, 0.44, 1.0)),  # deep zenith indigo-blue
    ]
    cr.elements[0].position, cr.elements[0].color = stops[0]
    cr.elements[1].position, cr.elements[1].color = stops[-1]
    for pos, col_rgba in stops[1:-1]:
        el = cr.elements.new(pos)
        el.color = col_rgba
    links.new(mr.outputs["Result"], ramp.inputs["Fac"])

    # Directional eastern sun scatter bloom & bright HDR reflection halo
    vdot = nodes.new("ShaderNodeVectorMath")
    vdot.operation = "DOT_PRODUCT"
    vdot.inputs[1].default_value = (SUN_DIR.x, SUN_DIR.y, SUN_DIR.z)
    links.new(tc.outputs["Generated"], vdot.inputs[0])

    pos_dot = smath(nodes, links, "MAXIMUM", vdot.outputs["Value"], 0.0)
    wide_glow = smath(nodes, links, "POWER", pos_dot, 4.5, clamp=True)
    tight_glow = smath(nodes, links, "POWER", pos_dot, 54.0, clamp=True)

    sky_warm = mix_rgba(nodes, links, smath(nodes, links, "MULTIPLY", wide_glow, 0.58),
                        ramp.outputs["Color"], (1.00, 0.74, 0.56))
    sky_hdr = mix_rgba(nodes, links, tight_glow, sky_warm, (2.8, 2.25, 1.75), blend="ADD")

    above_hor = smath(nodes, links, "GREATER_THAN", sep.outputs["Z"], -0.02)
    final_sky = mix_rgba(nodes, links, above_hor, (0.13, 0.16, 0.23), sky_hdr)
    links.new(final_sky, bg.inputs["Color"])
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Rose-gold directional dawn sun light
    sun_data = bpy.data.lights.new("DawnSun", type="SUN")
    sun_data.color = (1.00, 0.73, 0.57)
    sun_data.energy = 6.2
    sun_data.angle = math.radians(1.25)
    sun_obj = bpy.data.objects.new("DawnSun", sun_data)
    sun_obj.rotation_euler = SUN_DIR.to_track_quat("Z", "Y").to_euler("XYZ")
    col.objects.link(sun_obj)

    # Restrained warm hero corridor point lights for rich mist halos & wet asphalt pools
    lamp_specs = [
        # Canal tied-arch bridge warm pools
        (-13.0, 26.0, 6.2, 4200, (1.0, 0.76, 0.44)),
        (13.0, 26.0, 6.2, 4200, (1.0, 0.76, 0.44)),
        (-13.0, 54.0, 6.2, 4200, (1.0, 0.76, 0.44)),
        (13.0, 54.0, 6.2, 4200, (1.0, 0.76, 0.44)),
        # Elevated expressway warm sodium glow
        (-28.0, 80.0, 24.5, 6500, (1.0, 0.72, 0.38)),
        (0.0, 78.0, 24.5, 6500, (1.0, 0.72, 0.38)),
        (28.0, 79.0, 24.5, 6500, (1.0, 0.72, 0.38)),
        (-6.0, 56.0, 18.0, 4800, (1.0, 0.74, 0.42)),
        # Shiodome skydeck & Ginza East Showa-dori canyon pools
        (0.0, 128.0, 14.0, 7200, (1.0, 0.80, 0.54)),
        (0.0, -16.0, 11.5, 5200, (1.0, 0.76, 0.46)),
        (0.0, -72.0, 11.5, 5200, (1.0, 0.76, 0.46)),
        (0.0, -132.0, 11.5, 5200, (1.0, 0.76, 0.46)),
        (0.0, -192.0, 11.5, 5200, (1.0, 0.76, 0.46)),
        (-26.0, -124.0, 9.0, 5500, (1.0, 0.78, 0.50)),  # Kabukiza lantern glow
    ]
    for idx, (lx, ly, lz, power, lcol) in enumerate(lamp_specs):
        ld = bpy.data.lights.new(f"CityGlow_{idx:02d}", type="POINT")
        ld.energy = power
        ld.color = lcol
        ld.shadow_soft_size = 1.25
        lo = bpy.data.objects.new(f"CityGlow_{idx:02d}", ld)
        lo.location = (lx, ly, lz)
        col.objects.link(lo)

    # Bounded volumetric morning mist domain (keeps SUN light unblocked outside box)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    add_box(bm, uv, 20.0, 80.0, -8.0, 1080.0, 1040.0, 146.0, 0)
    mist_obj = link_mesh(bm, "MorningMistDomain", col, [mats["mist_vol"]])
    mist_obj.visible_diffuse = False
    mist_obj.display_type = "WIRE"


# ---------------------------------------------------------------------------
# Expressway Spline Curves (Shared by Geometry & Animated Traffic)
# ---------------------------------------------------------------------------
def expr_c1_pt(t):
    """Shuto Expressway C1 sweeping upper viaduct (t in 0..1 -> x in -280..+280)."""
    x = -280.0 + 560.0 * t
    u = (x / 280.0)
    y = 77.5 + 21.0 * (u ** 2) - 4.5 * math.sin(math.pi * u)
    z = 17.6 + 1.4 * math.sin(math.pi * t)
    return Vector((x, y, z))


def expr_kk_pt(t):
    """Tokyo Expressway KK Line mid-level sweeping S-curve crossing the canal."""
    x = -240.0 + 480.0 * t
    y = 55.5 + 16.5 * math.tanh((x - 10.0) / 115.0) + 4.0 * (x / 240.0) ** 2
    z = 12.2 + 2.4 * t
    return Vector((x, y, z))


def expr_ramp_pt(t):
    """Curved exit ramp descending from C1 down to east-side Ginza riverside road."""
    x = 30.0 + 18.0 * math.sin(math.pi * t)
    y = 77.5 - 108.0 * t
    z = 17.2 * (1.0 - t * t * (3.0 - 2.0 * t))
    return Vector((x, y, z))


def bridge_deck_z(y):
    """Gentle arch crown on Showa-dori canal bridge (y in 14..66)."""
    if y <= 14.0 or y >= 66.0:
        return 0.0
    return 1.35 * math.sin(math.pi * (y - 14.0) / 52.0)


# ---------------------------------------------------------------------------
# Rooftop Equipment Helper
# ---------------------------------------------------------------------------
def add_rooftop_details(bm, uv, rng, cx, cy, z_roof, sx, sy, mat_parapet, mat_roof,
                        mat_hvac, mat_steel, mat_beacon, add_beacon=False):
    pw = 0.42
    ph = 1.15
    # Perimeter parapet wall enclosing recessed roof slab
    add_box(bm, uv, cx, cy - sy * 0.5 + pw * 0.5, z_roof, sx, pw, ph, mat_parapet)
    add_box(bm, uv, cx, cy + sy * 0.5 - pw * 0.5, z_roof, sx, pw, ph, mat_parapet)
    add_box(bm, uv, cx - sx * 0.5 + pw * 0.5, cy, z_roof, pw, max(0.2, sy - 2 * pw), ph, mat_parapet)
    add_box(bm, uv, cx + sx * 0.5 - pw * 0.5, cy, z_roof, pw, max(0.2, sy - 2 * pw), ph, mat_parapet)

    if sx < 6.5 or sy < 6.5:
        return

    # Elevator / stair core penthouse
    px = max(2.8, min(sx * 0.42, rng.uniform(3.2, 8.2)))
    py = max(2.8, min(sy * 0.42, rng.uniform(3.2, 8.2)))
    pz = rng.uniform(2.6, 5.2)
    ox = rng.uniform(-0.22, 0.22) * (sx - px)
    oy = rng.uniform(-0.22, 0.22) * (sy - py)
    add_box(bm, uv, cx + ox, cy + oy, z_roof, px, py, pz, mat_parapet, mat_roof)

    # HVAC chiller clusters
    n_hvac = rng.randint(2, 5)
    for _ in range(n_hvac):
        hx = rng.uniform(1.1, min(3.2, sx * 0.22))
        hy = rng.uniform(1.0, min(2.6, sy * 0.22))
        hz = rng.uniform(0.9, 1.9)
        rx = cx + rng.uniform(-sx * 0.34, sx * 0.34)
        ry = cy + rng.uniform(-sy * 0.34, sy * 0.34)
        add_box(bm, uv, rx, ry, z_roof, hx, hy, hz, mat_hvac)

    # Occasional cylindrical water tank
    if rng.random() < 0.38 and min(sx, sy) > 10.0:
        tx = cx - ox * 0.8 + rng.uniform(-1.5, 1.5)
        ty = cy - oy * 0.8 + rng.uniform(-1.5, 1.5)
        add_cylinder(bm, uv, tx, ty, z_roof + 0.3, rng.uniform(1.0, 1.55),
                     rng.uniform(2.0, 3.0), segs=10, mat_idx=mat_hvac)

    # Slender antenna mast & optional pulsing red aviation beacon
    if add_beacon or rng.random() < 0.42:
        mx, my = cx + ox, cy + oy
        mh = rng.uniform(4.5, 9.5) if add_beacon else rng.uniform(3.0, 6.5)
        add_cylinder(bm, uv, mx, my, z_roof + pz, 0.11, mh, segs=6, mat_idx=mat_steel, smooth=False)
        if add_beacon:
            add_box(bm, uv, mx, my, z_roof + pz + mh, 0.62, 0.62, 0.62, mat_beacon)


# ---------------------------------------------------------------------------
# Zone 1: Shiodome Sio-Site Iconic Skyscrapers
# ---------------------------------------------------------------------------
def build_shiodome(mats, rng):
    col = make_collection("Shiodome")

    # 1) Shiodome City Center (curved crescent glass tower)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_champagne"], mats["roof"], mats["champagne_metal"],
              mats["dark_steel"], mats["atrium_glow"], mats["beacon_red"]]
    cx, cy, r_in, r_out = -88.0, 206.0, 50.0, 70.0
    a0, a1 = math.radians(-42.0), math.radians(14.0)
    h_cc = 192.0
    add_curved_arc_tower(bm, uv, cx, cy, r_in, r_out, a0, a1, 14, 10.0, h_cc, 0, 1)
    # Glowing recessed base lobby
    add_curved_arc_tower(bm, uv, cx, cy, r_in + 1.4, r_out - 1.4, a0 + 0.02, a1 - 0.02, 12, 0.0, 10.5, 4, 2)
    # Recessed horizontal louver collars & projecting aerodynamic wing crown
    for zl in (68.0, 130.0, 184.0):
        add_curved_arc_tower(bm, uv, cx, cy, r_in - 0.35, r_out + 0.35, a0, a1, 14, zl, zl + 2.6, 3, 2)
    add_curved_arc_tower(bm, uv, cx, cy, r_in - 3.6, r_out + 4.2, a0 - 0.03, a1 + 0.03, 14, h_cc, h_cc + 3.2, 2, 1)
    # Crisp vertical structural silver fins along outer face
    for frac in (0.0, 0.33, 0.67, 1.0):
        a = a0 + (a1 - a0) * frac
        fx = cx + (r_out + 0.6) * math.cos(a)
        fy = cy + (r_out + 0.6) * math.sin(a)
        add_box(bm, uv, fx, fy, 0.0, 1.6, 1.6, h_cc + 3.2, 2)
    for frac in (0.12, 0.88):
        a = a0 + (a1 - a0) * frac
        bx = cx + (r_in + 10.0) * math.cos(a)
        by = cy + (r_in + 10.0) * math.sin(a)
        add_cylinder(bm, uv, bx, by, h_cc + 3.2, 0.18, 8.5, 6, 3, False)
        add_box(bm, uv, bx, by, h_cc + 11.7, 0.9, 0.9, 0.9, 5)
    link_mesh(bm, "Shiodome_CityCenter", col, m_list)

    # 2) Dentsu Building (sculpted wedge / boomerang chamfered silver tower)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_silver"], mats["roof"], mats["silver_metal"],
              mats["dark_steel"], mats["atrium_glow"], mats["beacon_red"]]
    dx, dy, h_den = 52.0, 204.0, 188.0
    wedge = [
        (dx - 24.0, dy - 16.0),
        (dx + 16.0, dy - 26.0),
        (dx + 28.0, dy - 6.0),
        (dx + 20.0, dy + 24.0),
        (dx - 8.0, dy + 22.0),
        (dx - 22.0, dy + 2.0),
    ]
    top_zs = [h_den - 10.0, h_den - 2.0, h_den + 2.0, h_den, h_den - 4.0, h_den - 10.0]
    add_prism(bm, uv, wedge, 11.0, h_den, 0, 1, top_zs=top_zs)
    # Recessed illuminated atrium base & chamfered podium
    base_pts = [(dx + (px - dx) * 0.90, dy + (py - dy) * 0.90) for px, py in wedge]
    add_prism(bm, uv, base_pts, 0.0, 11.5, 4, 2)
    add_box(bm, uv, dx + 2.0, dy - 4.0, 0.0, 56.0, 48.0, 6.5, 2, 1)
    # Vertical blade ribs highlighting western prow catching sunrise glare
    for i in range(6):
        f = i / 5.0
        rx = (dx - 24.0) + 2.0 * f
        ry = (dy - 16.0) + 18.0 * f
        add_box(bm, uv, rx - 0.5, ry, 10.0, 0.9, 0.9, h_den - 19.0, 2)
    # Rooftop mechanical crown & spires
    add_box(bm, uv, dx + 4.0, dy + 2.0, h_den - 5.0, 22.0, 18.0, 8.5, 3, 1)
    for sx_off in (-5.0, 8.0):
        add_cylinder(bm, uv, dx + sx_off, dy + 2.0, h_den + 3.5, 0.22, 11.0, 6, 2, False)
        add_box(bm, uv, dx + sx_off, dy + 2.0, h_den + 14.5, 0.95, 0.95, 0.95, 5)
    link_mesh(bm, "Shiodome_Dentsu", col, m_list)

    # 3) Nippon TV Tower (exposed dark-steel perimeter mega-truss & skydeck)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_steel_blue"], mats["roof"], mats["dark_steel"],
              mats["silver_metal"], mats["atrium_glow"], mats["crown_glow"], mats["beacon_red"]]
    nx, ny, w, d, h_ntv = -50.0, 138.0, 34.0, 30.0, 170.0
    # Suspended glass office core & glowing sky-lobby void
    add_box(bm, uv, nx, ny, 22.0, w - 3.6, d - 3.6, h_ntv - 28.0, 0, 1)
    add_box(bm, uv, nx, ny, 0.0, w - 6.0, d - 6.0, 22.0, 4, 2)
    add_box(bm, uv, nx, ny, 92.0, w - 3.0, d - 3.0, 6.0, 4, 2)
    # 4 corner exterior steel mega-columns
    hw, hd = w * 0.5, d * 0.5
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_box(bm, uv, nx + sx * hw, ny + sy * hd, 0.0, 2.7, 2.7, h_ntv + 4.0, 2)
    # Exterior 3D diagonal X-bracing mega-bays wrapping all 4 facades
    bay_zs = [20.0 + i * 21.0 for i in range(8)]
    for k in range(len(bay_zs) - 1):
        za, zb = bay_zs[k], bay_zs[k + 1]
        for sy in (-1, 1):
            y_w = ny + sy * hd
            add_strut(bm, (nx - hw, y_w, za), (nx + hw, y_w, zb), 0.56, 2, 4)
            add_strut(bm, (nx + hw, y_w, za), (nx - hw, y_w, zb), 0.56, 2, 4)
            add_box(bm, uv, nx, y_w, zb, w + 2.4, 1.4, 1.3, 2)
        for sx in (-1, 1):
            x_w = nx + sx * hw
            add_strut(bm, (x_w, ny - hd, za), (x_w, ny + hd, zb), 0.56, 2, 4)
            add_strut(bm, (x_w, ny + hd, za), (x_w, ny - hd, zb), 0.56, 2, 4)
            add_box(bm, uv, x_w, ny, zb, 1.4, d + 2.4, 1.3, 2)
    # Heavy cantilevered roof truss crown & illuminated communication spire
    add_box(bm, uv, nx, ny, h_ntv - 4.0, w + 4.5, d + 4.5, 5.5, 2, 1)
    add_box(bm, uv, nx, ny, h_ntv + 1.5, w - 6.0, d - 6.0, 2.4, 5)
    add_cylinder(bm, uv, nx, ny, h_ntv + 4.0, 0.45, 24.0, 8, 3)
    add_box(bm, uv, nx, ny, h_ntv + 28.0, 0.95, 0.95, 0.95, 6)
    link_mesh(bm, "Shiodome_NipponTV", col, m_list)

    # 4) Shiodome Media Tower (notched glass shaft + cantilevered sky overhang)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_teal"], mats["roof"], mats["silver_metal"],
              mats["dark_steel"], mats["atrium_glow"], mats["beacon_red"]]
    mx, my, h_med = 46.0, 140.0, 152.0
    add_box(bm, uv, mx + 4.0, my, 0.0, 26.0, 32.0, 20.0, 4, 3)
    add_box(bm, uv, mx, my, 20.0, 34.0, 34.0, 102.0, 0, 1)
    # Recessed glowing sky-notch terrace & overhanging upper crown
    add_box(bm, uv, mx + 3.0, my + 2.0, 122.0, 26.0, 28.0, 10.0, 4, 3)
    add_box(bm, uv, mx, my, 132.0, 34.0, 34.0, h_med - 132.0, 0, 1)
    # Corner portal columns supporting cantilever
    for sy in (-15.5, 15.5):
        add_box(bm, uv, mx - 15.5, my + sy, 0.0, 2.6, 2.6, 22.0, 3)
    # Crisp projecting horizontal fin collars
    for zf in range(36, 148, 16):
        add_box(bm, uv, mx, my, zf, 35.4, 35.4, 0.75, 2)
    add_box(bm, uv, mx, my, h_med, 35.6, 35.6, 2.2, 2, 1)
    add_box(bm, uv, mx, my, h_med + 2.2, 14.0, 14.0, 0.6, 3)
    add_cylinder(bm, uv, mx + 8.0, my - 8.0, h_med + 2.2, 0.16, 9.0, 6, 3, False)
    add_box(bm, uv, mx + 8.0, my - 8.0, h_med + 11.2, 0.85, 0.85, 0.85, 5)
    link_mesh(bm, "Shiodome_MediaTower", col, m_list)

    # 5) Shiodome Tower / Royal Park Hotel (deep focal anchor straight down canyon)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_bronze"], mats["roof"], mats["champagne_metal"],
              mats["crown_glow"], mats["atrium_glow"], mats["beacon_red"]]
    rx, ry = 8.0, 266.0
    add_box(bm, uv, rx, ry, 0.0, 42.0, 34.0, 11.0, 4, 2)
    add_box(bm, uv, rx, ry, 11.0, 40.0, 32.0, 104.0, 0, 1)
    add_box(bm, uv, rx, ry, 115.0, 33.0, 27.0, 50.0, 0, 1)
    add_box(bm, uv, rx, ry, 165.0, 24.0, 21.0, 11.0, 3, 2)
    # Glowing vertical crown beacon strips facing the pulling-back camera
    for ox in (-11.0, 11.0):
        add_box(bm, uv, rx + ox, ry - 13.7, 115.0, 0.85, 0.45, 51.0, 3)
        add_box(bm, uv, rx + ox, ry - 16.2, 11.0, 1.3, 0.7, 104.0, 2)
    add_cylinder(bm, uv, rx, ry, 176.0, 0.32, 20.0, 8, 2)
    add_box(bm, uv, rx, ry, 196.0, 0.95, 0.95, 0.95, 5)
    link_mesh(bm, "Shiodome_RoyalPark", col, m_list)

    # 6) Acty Shiodome (residential high-rise with crisp white horizontal balcony slabs)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["glass_residential"], mats["roof"], mats["ginza_white"],
              mats["dark_steel"], mats["beacon_red"]]
    ax, ay, h_act = -102.0, 176.0, 164.0
    add_box(bm, uv, ax, ay, 0.0, 34.0, 32.0, h_act, 0, 1)
    for zb in range(12, int(h_act), 6):
        add_box(bm, uv, ax, ay, zb, 36.2, 34.2, 0.55, 2)
    add_rooftop_details(bm, uv, rng, ax, ay, h_act, 34.0, 32.0, 2, 1, 2, 3, 4, add_beacon=True)
    link_mesh(bm, "Shiodome_Acty", col, m_list)

    # 7) Supporting Shiodome / Shimbashi High-Rise Cluster
    cluster = [
        ("Sumitomo", 104.0, 168.0, 38.0, 34.0, 144.0, "glass_champagne", "champagne_metal"),
        ("WestTowerA", -86.0, 248.0, 36.0, 32.0, 156.0, "glass_silver", "silver_metal"),
        ("EastTowerA", 86.0, 260.0, 34.0, 34.0, 148.0, "glass_steel_blue", "silver_metal"),
        ("WestFront", -108.0, 124.0, 30.0, 26.0, 114.0, "glass_teal", "dark_steel"),
        ("EastFront", 112.0, 122.0, 30.0, 26.0, 118.0, "glass_bronze", "champagne_metal"),
        ("RearCenterW", -36.0, 306.0, 38.0, 32.0, 146.0, "glass_steel_blue", "silver_metal"),
        ("RearCenterE", 48.0, 316.0, 36.0, 32.0, 140.0, "glass_champagne", "champagne_metal"),
        ("RearFarW", -124.0, 294.0, 34.0, 30.0, 132.0, "glass_silver", "dark_steel"),
        ("RearFarE", 136.0, 232.0, 32.0, 30.0, 126.0, "glass_teal", "silver_metal"),
        ("ShimbashiW1", -148.0, 170.0, 28.0, 28.0, 108.0, "ginza_slate", "dark_steel"),
        ("ShimbashiW2", -152.0, 230.0, 32.0, 28.0, 122.0, "glass_bronze", "champagne_metal"),
        ("ShimbashiRear", -4.0, 348.0, 40.0, 32.0, 136.0, "glass_silver", "silver_metal"),
    ]
    for label, tx, ty, sx, sy, h, gm, tm in cluster:
        bm = bmesh.new()
        uv = bm.loops.layers.uv.verify()
        m_list = [mats[gm], mats["roof"], mats[tm], mats["dark_steel"],
                  mats["hvac"], mats["atrium_glow"], mats["beacon_red"]]
        add_box(bm, uv, tx, ty, 0.0, sx + 2.0, sy + 2.0, 8.5, 5, 2)
        h1 = h * 0.72
        add_box(bm, uv, tx, ty, 8.5, sx, sy, h1 - 8.5, 0, 1)
        add_box(bm, uv, tx, ty, h1, sx * 0.84, sy * 0.84, h - h1, 0, 1)
        # Corner accent pilasters
        for ox in (-sx * 0.49, sx * 0.49):
            for oy in (-sy * 0.49, sy * 0.49):
                add_box(bm, uv, tx + ox, ty + oy, 8.5, 1.4, 1.4, h1 - 8.5, 2)
        add_rooftop_details(bm, uv, rng, tx, ty, h, sx * 0.84, sy * 0.84,
                            2, 1, 4, 3, 6, add_beacon=(h >= 135.0))
        link_mesh(bm, f"Shiodome_{label}", col, m_list)

    # 8) Elevated Shiodome Pedestrian Skydecks
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["concrete"], mats["silver_metal"], mats["dark_steel"], mats["lamp_glow"]]
    # Flanking elevated walkways & sleek footbridge crossing corridor at y = 166
    add_box(bm, uv, -28.0, 158.0, 8.2, 8.0, 74.0, 1.1, 0, 0)
    add_box(bm, uv, 28.0, 162.0, 8.2, 8.0, 72.0, 1.1, 0, 0)
    add_box(bm, uv, 0.0, 166.0, 8.4, 52.0, 5.2, 0.9, 1, 0)
    add_box(bm, uv, 0.0, 163.5, 9.3, 52.0, 0.25, 1.2, 2)
    add_box(bm, uv, 0.0, 168.5, 9.3, 52.0, 0.25, 1.2, 2)
    add_box(bm, uv, 0.0, 166.0, 8.25, 44.0, 0.5, 0.15, 3)  # soffit light ribbon
    for px in (-24.0, 24.0):
        for py in (128.0, 150.0, 172.0, 192.0):
            add_cylinder(bm, uv, px, py, 0.0, 0.75, 8.3, 10, 0)
    link_mesh(bm, "Shiodome_Skydecks", col, m_list)


# ---------------------------------------------------------------------------
# Zone 2: Elevated Expressways & Yurikamome / JR Rail Viaduct
# ---------------------------------------------------------------------------
def build_expressways(mats):
    col = make_collection("Expressways")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["concrete"], mats["asphalt"], mats["road_mark"],
              mats["dark_steel"], mats["lamp_glow"], mats["sign_green"]]

    def add_viaduct(pt_fn, steps, half_w, depth, has_median=True, lamp_every=6, pier_ts=()):
        pts = [pt_fn(i / steps) for i in range(steps + 1)]
        # Chamfered concrete box-girder + parapet walls cross-section
        prof = [
            (-half_w * 0.62, -depth),
            (half_w * 0.62, -depth),
            (half_w, -0.45),
            (half_w + 0.35, 1.15),
            (half_w - 0.15, 1.15),
            (half_w - 0.20, 0.0),
            (-half_w + 0.20, 0.0),
            (-half_w + 0.15, 1.15),
            (-half_w - 0.35, 1.15),
            (-half_w, -0.45),
        ]
        f_mats = [0, 0, 0, 0, 0, 1, 0, 0, 0, 0]
        add_swept_profile(bm, uv, pts, prof, f_mats, closed=True)

        if has_median:
            med_prof = [(-0.38, 0.0), (0.38, 0.0), (0.22, 0.85), (-0.22, 0.85)]
            add_swept_profile(bm, uv, pts, med_prof, 0, closed=True)

        # Dashed white lane stripes
        lane_offs = (-half_w * 0.48, half_w * 0.48) if has_median else (0.0,)
        for i in range(0, steps, 2):
            p0, p1 = pts[i], pts[i + 1]
            t = (p1 - p0).normalized()
            r = t.cross(Vector((0.0, 0.0, 1.0))).normalized()
            for lo in lane_offs:
                c0 = p0 + r * lo + Vector((0.0, 0.0, 0.04))
                c1 = p1 + r * lo + Vector((0.0, 0.0, 0.04))
                v0 = bm.verts.new(c0 - r * 0.13)
                v1 = bm.verts.new(c0 + r * 0.13)
                v2 = bm.verts.new(c1 + r * 0.13)
                v3 = bm.verts.new(c1 - r * 0.13)
                bm.faces.new((v0, v1, v2, v3)).material_index = 2

        # Highway curved light poles
        for i in range(2, steps - 1, lamp_every):
            p = pts[i]
            t = (pts[i + 1] - pts[i - 1]).normalized()
            r = t.cross(Vector((0.0, 0.0, 1.0))).normalized()
            if has_median:
                base = p + Vector((0.0, 0.0, 0.8))
                top = base + Vector((0.0, 0.0, 6.6))
                add_strut(bm, base, top, 0.12, 3, 6)
                for sgn in (-1.0, 1.0):
                    arm_end = top + r * (sgn * 2.5) + Vector((0.0, 0.0, 0.45))
                    add_strut(bm, top, arm_end, 0.08, 3, 6)
                    add_box(bm, uv, arm_end.x, arm_end.y, arm_end.z - 0.14, 0.95, 0.42, 0.18, 4)
            else:
                base = p + r * (half_w - 0.05) + Vector((0.0, 0.0, 1.0))
                top = base + Vector((0.0, 0.0, 5.8))
                arm_end = top - r * 2.0 + Vector((0.0, 0.0, 0.35))
                add_strut(bm, base, top, 0.10, 3, 6)
                add_strut(bm, top, arm_end, 0.07, 3, 6)
                add_box(bm, uv, arm_end.x, arm_end.y, arm_end.z - 0.12, 0.8, 0.36, 0.16, 4)

        # Concrete T-piers (keeping wide clear span across central Showa-dori avenue)
        for pt_t in pier_ts:
            p = pt_fn(pt_t)
            if p.z < 2.2:
                continue
            z_base = -5.5 if (14.0 <= p.y <= 66.0) else -0.5
            # Wide portal pier over central road or single T-pier elsewhere
            add_box(bm, uv, p.x, p.y, z_base, 2.7, 2.4, p.z - depth - z_base + 0.2, 0)
            # Seismic steel collar & crosshead hammer
            add_box(bm, uv, p.x, p.y, p.z - depth - 1.1, 3.3, half_w * 1.45, 1.25, 0)
            add_box(bm, uv, p.x, p.y, max(z_base + 0.5, 0.0), 3.05, 2.75, 1.2, 3)

    # Shuto Expressway C1 (upper 4-lane viaduct)
    c1_piers = [t for t in [i / 14.0 for i in range(1, 14)] if abs(expr_c1_pt(t).x) > 19.5]
    c1_piers += [0.456, 0.544]  # flanking portal piers right at x = -24.6 and +24.6
    add_viaduct(expr_c1_pt, 48, half_w=8.6, depth=1.95, has_median=True, lamp_every=4, pier_ts=c1_piers)

    # Wide steel portal beam bracing C1 across central boulevard
    for px in (-22.0, 22.0):
        pc = expr_c1_pt((px + 280.0) / 560.0)
        add_box(bm, uv, px, pc.y, -0.4, 2.5, 3.0, pc.z - 1.6, 3)

    # Overhead steel truss highway gantry sign right across C1 near x = 2
    g_p0 = expr_c1_pt(0.495)
    g_p1 = expr_c1_pt(0.505)
    g_t = (g_p1 - g_p0).normalized()
    g_r = g_t.cross(Vector((0.0, 0.0, 1.0))).normalized()
    gc = expr_c1_pt(0.50)
    for sgn in (-1.0, 1.0):
        post_b = gc + g_r * (sgn * 9.1) + Vector((0.0, 0.0, 0.5))
        post_t = post_b + Vector((0.0, 0.0, 7.6))
        add_strut(bm, post_b, post_t, 0.24, 3, 6)
    for zh in (6.4, 7.8):
        add_strut(bm, gc - g_r * 9.2 + Vector((0, 0, zh)), gc + g_r * 9.2 + Vector((0, 0, zh)), 0.16, 3, 6)
    for k in range(-8, 8):
        add_strut(bm, gc + g_r * k + Vector((0, 0, 6.4)), gc + g_r * (k + 1) + Vector((0, 0, 7.8)), 0.07, 3, 4)
    # Iconic emerald-green Tokyo Shuto overhead signs + white graphic strips
    for off_r in (-4.4, 4.2):
        sp = gc + g_r * off_r + Vector((0.0, 0.0, 6.2))
        add_box(bm, uv, sp.x, sp.y - 0.35, sp.z, 5.4, 0.28, 2.3, 5)
        add_box(bm, uv, sp.x, sp.y - 0.52, sp.z + 1.45, 4.2, 0.06, 0.30, 2)
        add_box(bm, uv, sp.x - 0.5, sp.y - 0.52, sp.z + 0.85, 3.1, 0.06, 0.22, 2)
        add_box(bm, uv, sp.x + 1.2, sp.y - 0.52, sp.z + 0.35, 1.6, 0.06, 0.18, 2)

    # KK Line mid-level sweeping viaduct crossing the canal
    kk_piers = [t for t in [i / 12.0 for i in range(1, 12)] if abs(expr_kk_pt(t).x) > 20.0]
    add_viaduct(expr_kk_pt, 42, half_w=5.4, depth=1.35, has_median=False, lamp_every=5, pier_ts=kk_piers)

    # Sweeping exit ramp descending into Ginza East riverside plaza
    ramp_piers = [0.22, 0.45, 0.68]
    add_viaduct(expr_ramp_pt, 26, half_w=3.8, depth=1.05, has_median=False, lamp_every=5, pier_ts=ramp_piers)

    # Yurikamome / JR elevated twin-track rail viaduct hugging Shiodome edge (y = 108)
    y_rail, z_rail = 108.0, 11.8
    add_box(bm, uv, 0.0, y_rail, z_rail - 1.35, 560.0, 9.4, 1.35, 0)
    add_box(bm, uv, 0.0, y_rail - 4.5, z_rail, 560.0, 0.45, 1.05, 0)
    add_box(bm, uv, 0.0, y_rail + 4.5, z_rail, 560.0, 0.45, 1.05, 0)
    for ry in (-2.4, -1.2, 1.2, 2.4):
        add_box(bm, uv, 0.0, y_rail + ry, z_rail, 560.0, 0.18, 0.18, 3)
    for px in range(-240, 241, 30):
        if abs(px) < 19:
            continue
        add_box(bm, uv, px, y_rail, -0.4, 2.2, 2.4, z_rail - 1.2, 0)
        add_box(bm, uv, px, y_rail, z_rail - 2.1, 2.5, 8.6, 0.9, 0)
    # Catenary portal frames
    for px in range(-220, 221, 32):
        add_strut(bm, (px, y_rail - 4.4, z_rail + 0.8), (px, y_rail - 4.4, z_rail + 6.2), 0.14, 3, 6)
        add_strut(bm, (px, y_rail + 4.4, z_rail + 0.8), (px, y_rail + 4.4, z_rail + 6.2), 0.14, 3, 6)
        add_strut(bm, (px, y_rail - 4.5, z_rail + 5.9), (px, y_rail + 4.5, z_rail + 5.9), 0.12, 3, 6)

    link_mesh(bm, "Tokyo_Expressways_Rail", col, m_list)


# ---------------------------------------------------------------------------
# Zone 3: Shiodome / Tsukiji Canal, Quay Walls, Bridges & River Boat
# ---------------------------------------------------------------------------
def build_canal_and_bridges(mats):
    col = make_collection("Canal_Bridges")

    # Split ground slabs around the canal (y in 14..66) and eastern Tokyo Bay (x > 220)
    bm_g = bmesh.new()
    uv_g = bm_g.loops.layers.uv.verify()
    add_quad_up(bm_g, uv_g, -950.0, 66.0, 220.0, 950.0, -0.16, 0)   # North Shiodome slab
    add_quad_up(bm_g, uv_g, -950.0, -950.0, 220.0, 14.0, -0.16, 0)  # South Ginza East slab
    add_quad_up(bm_g, uv_g, -950.0, -950.0, 950.0, 950.0, -5.6, 1)  # Deep seabed/canal floor
    link_mesh(bm_g, "Ground_Slabs", col, [mats["ground_far"], mats["canal_bed"]], recalc_normals=False)

    # Reflective water plane (canal + wide eastern Tokyo Bay opening for sunrise reflections)
    bm_w = bmesh.new()
    uv_w = bm_w.loops.layers.uv.verify()
    add_quad_up(bm_w, uv_w, -950.0, 13.0, 222.0, 67.0, -2.55, 0)
    add_quad_up(bm_w, uv_w, 218.0, -950.0, 950.0, 950.0, -2.55, 0)
    link_mesh(bm_w, "Canal_And_Bay_Water", col, [mats["canal_water"]], recalc_normals=False)

    # Concrete canal seawalls, stepped waterside promenade, railings & warm bollard lamps
    bm_q = bmesh.new()
    uv_q = bm_q.loops.layers.uv.verify()
    m_q = [mats["canal_wall"], mats["sidewalk"], mats["dark_steel"], mats["lamp_glow"]]
    for y_edge, sgn in ((14.0, -1.0), (66.0, 1.0)):
        add_box(bm_q, uv_q, -60.0, y_edge + sgn * 1.4, -5.5, 560.0, 2.8, 5.75, 0, 1)
        # Waterside lower terrace walkway
        add_box(bm_q, uv_q, -30.0, y_edge - sgn * 1.6, -3.4, 380.0, 3.2, 2.35, 0, 1)
        # Tubular steel railing along promenade
        ry = y_edge - sgn * 3.05
        add_box(bm_q, uv_q, -30.0, ry, -0.15, 380.0, 0.12, 0.10, 2)
        add_box(bm_q, uv_q, -30.0, ry, -0.55, 380.0, 0.08, 0.07, 2)
        for rx in range(-180, 151, 14):
            if abs(rx) < 19:
                continue
            add_box(bm_q, uv_q, rx, ry, -1.05, 0.14, 0.14, 0.98, 2)
            if rx % 28 == 0:
                add_box(bm_q, uv_q, rx, ry + sgn * 0.45, -1.05, 0.24, 0.24, 0.85, 2)
                add_box(bm_q, uv_q, rx, ry + sgn * 0.45, -0.20, 0.26, 0.26, 0.22, 3)
    # Eastern Tokyo Bay waterfront seawall
    add_box(bm_q, uv_q, 220.0, -400.0, -5.5, 3.2, 828.0, 5.75, 0, 1)
    add_box(bm_q, uv_q, 220.0, 460.0, -5.5, 3.2, 788.0, 5.75, 0, 1)
    link_mesh(bm_q, "Canal_Quay_Walls", col, m_q)

    # Hero Central Tied-Arch Steel Bridge (Showa-dori crossing y = 14..66)
    bm_b = bmesh.new()
    uv_b = bm_b.loops.layers.uv.verify()
    m_b = [mats["bridge_steel"], mats["asphalt"], mats["sidewalk"],
           mats["road_mark"], mats["concrete"], mats["dark_steel"], mats["lamp_glow"]]
    segs = 20
    ys = [14.0 + 52.0 * (i / segs) for i in range(segs + 1)]
    centers = [Vector((0.0, y, bridge_deck_z(y))) for y in ys]

    # Bridge deck cross-section (roadway + cantilevered pedestrian walkways + girder belly)
    deck_prof = [
        (-13.5, -1.35), (13.5, -1.35),
        (19.2, -0.55), (19.2, 0.28),
        (14.6, 0.28), (14.6, 0.0),
        (-14.6, 0.0), (-14.6, 0.28),
        (-19.2, 0.28), (-19.2, -0.55),
    ]
    deck_mats = [0, 0, 0, 2, 0, 1, 0, 2, 0, 0]
    add_swept_profile(bm_b, uv_b, centers, deck_prof, deck_mats, closed=True)

    # Center median strip & dashed lane stripes on bridge
    med_prof = [(-1.05, 0.0), (1.05, 0.0), (0.95, 0.22), (-0.95, 0.22)]
    add_swept_profile(bm_b, uv_b, centers, med_prof, 2, closed=True)
    for i in range(0, segs, 2):
        y0, y1 = ys[i], ys[i + 1]
        z0, z1 = bridge_deck_z(y0) + 0.04, bridge_deck_z(y1) + 0.04
        for lx in (-9.6, -5.2, 5.2, 9.6):
            v0 = bm_b.verts.new((lx - 0.12, y0, z0))
            v1 = bm_b.verts.new((lx + 0.12, y0, z0))
            v2 = bm_b.verts.new((lx + 0.12, y1, z1))
            v3 = bm_b.verts.new((lx - 0.12, y1, z1))
            bm_b.faces.new((v0, v1, v2, v3)).material_index = 3

    # Twin graceful blue-silver steel tied-arch ribs, hanger cables & overhead wind bracing
    arch_pts = {s: [] for s in (-1, 1)}
    for i in range(segs + 1):
        u = i / segs
        y = ys[i]
        za = bridge_deck_z(y) + 9.2 * math.sin(math.pi * u)
        for s in (-1, 1):
            arch_pts[s].append(Vector((s * 14.8, y, za)))

    rib_prof = [(-0.48, -0.55), (0.48, -0.55), (0.48, 0.55), (-0.48, 0.55)]
    for s in (-1, 1):
        add_swept_profile(bm_b, uv_b, arch_pts[s], rib_prof, 0, closed=True)
        # Vertical hanger cables
        for i in range(2, segs - 1, 2):
            pa = arch_pts[s][i]
            pd = Vector((pa.x, pa.y, bridge_deck_z(pa.y) + 0.15))
            add_strut(bm_b, pd, pa, 0.085, 5, 6)
        # Outer pedestrian parapet railings
        for i in range(segs):
            p0 = Vector((s * 18.95, ys[i], bridge_deck_z(ys[i]) + 1.18))
            p1 = Vector((s * 18.95, ys[i + 1], bridge_deck_z(ys[i + 1]) + 1.18))
            add_strut(bm_b, p0, p1, 0.08, 5, 6)
            add_strut(bm_b, p0 - Vector((0, 0, 0.92)), p0, 0.06, 5, 4)

    # Overhead transverse arch struts & X-bracing
    for i in range(4, segs - 3, 3):
        add_strut(bm_b, arch_pts[-1][i], arch_pts[1][i], 0.26, 0, 6)
        if i + 3 <= segs - 3:
            add_strut(bm_b, arch_pts[-1][i], arch_pts[1][i + 3], 0.12, 0, 4)
            add_strut(bm_b, arch_pts[1][i], arch_pts[-1][i + 3], 0.12, 0, 4)

    # Four stone abutment lantern obelisks at bridge corners
    for sx in (-17.2, 17.2):
        for sy in (14.2, 65.8):
            add_box(bm_b, uv_b, sx, sy, -5.0, 3.4, 3.6, 7.4, 4)
            add_box(bm_b, uv_b, sx, sy, 2.4, 1.35, 1.35, 1.65, 5)
            add_box(bm_b, uv_b, sx, sy, 4.05, 1.05, 1.05, 1.15, 6)
            add_box(bm_b, uv_b, sx, sy, 5.20, 1.38, 1.38, 0.28, 5)

    # Warm bridge deck lamp posts
    for sy in (26.0, 40.0, 54.0):
        zb = bridge_deck_z(sy)
        for s in (-1, 1):
            px = s * 16.5
            add_strut(bm_b, (px, sy, zb + 0.2), (px, sy, zb + 5.6), 0.11, 5, 6)
            add_strut(bm_b, (px, sy, zb + 5.6), (px - s * 1.4, sy, zb + 5.9), 0.08, 5, 6)
            add_box(bm_b, uv_b, px - s * 1.4, sy, zb + 5.72, 0.65, 0.45, 0.24, 6)

    # Secondary west box-girder road bridge & east pedestrian footbridge
    add_box(bm_b, uv_b, -78.0, 40.0, -0.8, 16.0, 54.0, 1.0, 0, 1)
    for ox in (-7.6, 7.6):
        add_box(bm_b, uv_b, -78.0 + ox, 40.0, 0.2, 0.5, 54.0, 1.1, 5)
    for py in (28.0, 52.0):
        add_box(bm_b, uv_b, -78.0, py, -5.5, 12.0, 1.8, 4.8, 4)

    add_box(bm_b, uv_b, 84.0, 40.0, -0.4, 6.2, 54.0, 0.7, 0, 2)
    for ox in (-2.9, 2.9):
        add_box(bm_b, uv_b, 84.0 + ox, 40.0, 0.3, 0.25, 54.0, 1.1, 5)
    for sy in (24.0, 40.0, 56.0):
        add_box(bm_b, uv_b, 84.0, sy, 3.6, 0.4, 0.4, 0.3, 6)
        add_strut(bm_b, (81.2, sy, 0.3), (81.2, sy, 3.6), 0.08, 5, 4)

    link_mesh(bm_b, "Canal_Bridges_All", col, m_b)

    # Small Tokyo river patrol/waterbus gently drifting along canal toward sunrise
    bm_boat = bmesh.new()
    uv_boat = bm_boat.loops.layers.uv.verify()
    hull = [(-5.8, -1.6), (3.8, -1.7), (6.4, 0.0), (3.8, 1.7), (-5.8, 1.6)]
    add_prism(bm_boat, uv_boat, hull, 0.0, 1.15, 0, 1)
    add_box(bm_boat, uv_boat, -0.8, 0.0, 1.15, 6.2, 2.3, 1.25, 2, 0)
    add_box(bm_boat, uv_boat, -0.8, 0.0, 1.45, 4.6, 2.38, 0.58, 3)
    add_box(bm_boat, uv_boat, 5.6, 0.0, 1.25, 0.38, 0.38, 0.30, 3)
    boat_obj = link_mesh(bm_boat, "Canal_Waterbus", col,
                         [mats["car_white"], mats["dark_steel"], mats["car_dark"], mats["lamp_glow"]],
                         location=(36.0, 35.0, -2.75))
    boat_obj.rotation_euler = (0.0, 0.0, math.radians(6.0))
    boat_obj.keyframe_insert(data_path="location", frame=FRAME_START)
    boat_obj.location = (64.0, 38.0, -2.75)
    boat_obj.keyframe_insert(data_path="location", frame=FRAME_END)
    set_action_interp(boat_obj.animation_data, interp="LINEAR")


# ---------------------------------------------------------------------------
# Zone 4: Ginza East (Higashi-Ginza) Mid-Rise District & Kabukiza Landmark
# ---------------------------------------------------------------------------
def build_kabukiza_landmark(col, mats, rng):
    """Iconic Higashi-Ginza cultural pavilion with tiered swept dark tiles + white tower."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["kabuki_plaster"], mats["kabuki_tile"], mats["dark_steel"],
              mats["shop_glow"], mats["ginza_white"], mats["roof"], mats["hvac"], mats["beacon_red"]]

    cx, cy = -36.5, -128.0
    # Lower plaster hall with warm recessed lantern entrance facing Showa-dori (+X) & Harumi-dori (+Y)
    add_box(bm, uv, cx, cy, 0.0, 26.0, 26.0, 5.2, 0)
    add_box(bm, uv, cx + 12.6, cy, 0.4, 1.1, 18.0, 3.8, 3)
    add_box(bm, uv, cx, cy + 12.6, 0.4, 18.0, 1.1, 3.8, 3)
    for o in (-8.0, -4.0, 0.0, 4.0, 8.0):
        add_box(bm, uv, cx + 13.1, cy + o, 0.0, 0.55, 0.55, 5.2, 2)
        add_box(bm, uv, cx + o, cy + 13.1, 0.0, 0.55, 0.55, 5.2, 2)

    # Three graceful tiered traditional kawara-tiled hipped eaves
    tiers = [
        (5.2, 30.8, 30.8, 25.0, 25.0, 2.2),
        (11.4, 27.6, 27.6, 21.0, 21.0, 2.5),
        (17.8, 24.4, 24.4, 14.0, 16.0, 3.4),
    ]
    for z_base, w0, d0, w1, d1, rh in tiers:
        if z_base > 6.0:
            add_box(bm, uv, cx, cy, z_base - 4.2, w0 - 4.2, d0 - 4.2, 4.2, 0)
            add_box(bm, uv, cx + (w0 - 4.1) * 0.5, cy, z_base - 2.6, 0.35, d0 - 11.0, 1.6, 3)
        # Frustum sloped roof
        v_bot = [
            bm.verts.new((cx - w0 * 0.5, cy - d0 * 0.5, z_base)),
            bm.verts.new((cx + w0 * 0.5, cy - d0 * 0.5, z_base)),
            bm.verts.new((cx + w0 * 0.5, cy + d0 * 0.5, z_base)),
            bm.verts.new((cx - w0 * 0.5, cy + d0 * 0.5, z_base)),
        ]
        v_top = [
            bm.verts.new((cx - w1 * 0.5, cy - d1 * 0.5, z_base + rh)),
            bm.verts.new((cx + w1 * 0.5, cy - d1 * 0.5, z_base + rh)),
            bm.verts.new((cx + w1 * 0.5, cy + d1 * 0.5, z_base + rh)),
            bm.verts.new((cx - w1 * 0.5, cy + d1 * 0.5, z_base + rh)),
        ]
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new((v_bot[i], v_bot[j], v_top[j], v_top[i])).material_index = 1
        bm.faces.new(v_top).material_index = 1
        bm.faces.new(list(reversed(v_bot))).material_index = 2
    # Main roof ridge beam
    add_box(bm, uv, cx, cy, 21.1, 14.6, 1.3, 0.9, 1)

    # Crisp pearl-white minimalist Kabukiza Tower rising directly behind the pavilion
    tx, ty, th = -56.0, -134.0, 78.0
    add_box(bm, uv, tx, ty, 0.0, 26.0, 30.0, th, 4, 5)
    add_rooftop_details(bm, uv, rng, tx, ty, th, 26.0, 30.0, 0, 5, 6, 2, 7, add_beacon=True)

    link_mesh(bm, "Ginza_Kabukiza_Landmark", col, m_list)


def build_ginza_east(mats, rng):
    col = make_collection("Ginza_East")
    build_kabukiza_landmark(col, mats, rng)

    facade_keys = ["ginza_limestone", "ginza_slate", "ginza_taupe", "ginza_white"]
    sign_keys = ["sign_rose", "sign_gold", "sign_mint", "sign_cream"]

    # Block Y spans separated by wide east-west cross streets (letting golden sunrise slits pour through!)
    y_blocks = [
        (-34.0, 11.0),
        (-92.0, -52.0),
        (-156.0, -112.0),
        (-218.0, -174.0),
        (-280.0, -236.0),
        (-334.0, -298.0),
    ]
    # X strips flanking central boulevard [-21.5, +21.5] with secondary narrow Tokyo alleys
    x_strips = [
        (-176.0, -132.0, False),
        (-122.0, -76.0, False),
        (-66.0, -21.8, True),
        (21.8, 66.0, True),
        (76.0, 122.0, False),
        (132.0, 176.0, False),
    ]

    b_idx = 0
    for bi, (yb0, yb1) in enumerate(y_blocks):
        for x0, x1, is_front in x_strips:
            # Subdivide each block into realistic tight Japanese commercial & pencil lots
            y_cur = yb0
            while y_cur < yb1 - 8.5:
                lot_d = rng.uniform(11.5, 22.0) if is_front else rng.uniform(15.0, 26.0)
                if yb1 - (y_cur + lot_d) < 8.5:
                    lot_d = yb1 - y_cur
                cy = y_cur + lot_d * 0.5
                y_cur += lot_d + 1.1

                x_cur = x0
                while x_cur < x1 - 9.0:
                    lot_w = rng.uniform(12.0, 22.0) if is_front else rng.uniform(16.0, 26.0)
                    if x1 - (x_cur + lot_w) < 9.0:
                        lot_w = x1 - x_cur
                    cx = x_cur + lot_w * 0.5
                    x_cur += lot_w + 1.1

                    # Keep open riverside plaza for expressway exit ramp + sunrise canal glow!
                    if bi == 0 and 20.0 <= cx <= 57.0:
                        continue
                    # Reserve corner for Kabukiza landmark
                    if -72.0 <= cx <= -21.0 and -154.0 <= cy <= -112.0:
                        continue

                    sx = max(7.0, lot_w - rng.uniform(0.6, 1.5))
                    sy = max(7.0, lot_d - rng.uniform(0.6, 1.5))

                    # Keep eastern (+X) front blocks slightly more varied/lower so long sun rays slice across the canyon
                    if cx > 0 and is_front:
                        h = rng.uniform(22.0, 46.0)
                    elif is_front:
                        h = rng.uniform(28.0, 58.0)
                    else:
                        h = rng.uniform(26.0, 64.0)

                    # Occasional slightly taller accent corporate office block
                    if rng.random() < 0.14 and abs(cx) > 36.0:
                        h += rng.uniform(10.0, 22.0)

                    fkey = rng.choice(facade_keys)
                    skey = rng.choice(sign_keys)
                    bm = bmesh.new()
                    uv = bm.loops.layers.uv.verify()
                    m_list = [mats[fkey], mats["roof"], mats["concrete"], mats["dark_steel"],
                              mats["hvac"], mats["shop_glow"], mats[skey], mats["beacon_red"]]

                    shop_h = rng.uniform(4.4, 6.4) if is_front else 4.0
                    # Ground-floor illuminated retail vitrine & sleek dark awning canopy
                    add_box(bm, uv, cx, cy, 0.0, sx - 0.35, sy - 0.35, shop_h, 5 if is_front else 2, 2)
                    add_box(bm, uv, cx, cy, shop_h - 0.35, sx + 0.55, sy + 0.55, 0.45, 3)

                    # Archetype variation: corner chamfer, Japanese shasen-seigen setback, or boutique finned shaft
                    arch = rng.random()
                    if arch < 0.25 and min(sx, sy) > 11.0:
                        # 45-degree chamfered corner facade facing intersection
                        c_cut = min(sx, sy) * 0.22
                        hx, hy = sx * 0.5, sy * 0.5
                        pts = [
                            (cx - hx + c_cut, cy - hy), (cx + hx - c_cut, cy - hy),
                            (cx + hx, cy - hy + c_cut), (cx + hx, cy + hy - c_cut),
                            (cx + hx - c_cut, cy + hy), (cx - hx + c_cut, cy + hy),
                            (cx - hx, cy + hy - c_cut), (cx - hx, cy - hy + c_cut),
                        ]
                        add_prism(bm, uv, pts, shop_h, h, 0, 1)
                        add_rooftop_details(bm, uv, rng, cx, cy, h, sx * 0.72, sy * 0.72,
                                            2, 1, 4, 3, 7, add_beacon=(h > 62.0))
                    elif arch < 0.62 and h > 32.0:
                        # Classic Tokyo sun-plane setback (shasen seigen) on upper floors
                        h1 = h * rng.uniform(0.64, 0.78)
                        add_box(bm, uv, cx, cy, shop_h, sx, sy, h1 - shop_h, 0, 1)
                        set_sx = sx * rng.uniform(0.72, 0.86)
                        set_sy = sy * rng.uniform(0.76, 0.90)
                        shift_x = (-0.5 if cx < 0 else 0.5) * (sx - set_sx) * 0.65
                        add_box(bm, uv, cx + shift_x, cy, h1, set_sx, set_sy, h - h1, 0, 1)
                        add_rooftop_details(bm, uv, rng, cx + shift_x, cy, h, set_sx, set_sy,
                                            2, 1, 4, 3, 7, add_beacon=(h > 62.0))
                    else:
                        # Crisp Ginza boutique shaft with vertical architectural pilasters
                        add_box(bm, uv, cx, cy, shop_h, sx, sy, h - shop_h, 0, 1)
                        if is_front and rng.random() < 0.65:
                            face_x = cx + (sx * 0.5 + 0.14) * (1.0 if cx < 0 else -1.0)
                            n_fins = max(2, int(sy / 4.2))
                            for fi in range(n_fins + 1):
                                fy = cy - sy * 0.45 + sy * 0.90 * (fi / n_fins)
                                add_box(bm, uv, face_x, fy, shop_h, 0.34, 0.36, h - shop_h, 2)
                        add_rooftop_details(bm, uv, rng, cx, cy, h, sx, sy,
                                            2, 1, 4, 3, 7, add_beacon=(h > 62.0))

                    # Subtle pastel vertical Ginza blade signs on canyon-facing buildings
                    if is_front and abs(cx) < 35.0 and rng.random() < 0.58:
                        sgn_in = 1.0 if cx < 0 else -1.0
                        wall_x = cx + sgn_in * (sx * 0.5)
                        sh = rng.uniform(4.8, 10.5)
                        sz0 = rng.uniform(shop_h + 1.5, max(shop_h + 2.0, h - sh - 3.0))
                        sy_pos = cy + rng.uniform(-sy * 0.32, sy * 0.32)
                        add_box(bm, uv, wall_x + sgn_in * 0.95, sy_pos, sz0, 1.25, 0.32, sh, 6)
                        add_box(bm, uv, wall_x + sgn_in * 0.32, sy_pos, sz0 + 1.0, 0.65, 0.16, 0.16, 3)
                        add_box(bm, uv, wall_x + sgn_in * 0.32, sy_pos, sz0 + sh - 1.0, 0.65, 0.16, 0.16, 3)

                    link_mesh(bm, f"Ginza_Bldg_{b_idx:03d}", col, m_list)
                    b_idx += 1


# ---------------------------------------------------------------------------
# Streets, Crosswalks, Trees (incl. Hamarikyu Edge) & Streetlamps
# ---------------------------------------------------------------------------
def add_tree(bm, uv, rng, tx, ty, z0, scale, mat_trunk, mat_foliage):
    trunk_h = 2.6 * scale
    add_cylinder(bm, uv, tx, ty, z0, 0.22 * scale, trunk_h, segs=6, mat_idx=mat_trunk, smooth=False)
    for _ in range(3):
        ox = rng.uniform(-0.8, 0.8) * scale
        oy = rng.uniform(-0.8, 0.8) * scale
        oz = rng.uniform(0.0, 1.3) * scale
        r = rng.uniform(1.5, 2.2) * scale
        mat_xform = Matrix.Translation((tx + ox, ty + oy, z0 + trunk_h + r * 0.55 + oz)) @ Matrix.Diagonal((1.0, 1.0, 0.78, 1.0))
        res = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r, matrix=mat_xform)
        for v in res["verts"]:
            for f in v.link_faces:
                f.material_index = mat_foliage
                f.smooth = False


def build_streets_and_props(mats, rng):
    col = make_collection("Streets_Props")

    # 1) Asphalt road surfaces (split north & south of canal so water stays unobstructed)
    bm_r = bmesh.new()
    uv_r = bm_r.loops.layers.uv.verify()
    add_quad_up(bm_r, uv_r, -17.0, -360.0, 17.0, 14.0, 0.0, 0)    # Showa-dori south
    add_quad_up(bm_r, uv_r, -17.0, 66.0, 17.0, 260.0, 0.0, 0)     # Shiodome avenue north
    cross_ys = (-43.0, -102.0, -165.0, -227.0, -289.0)
    cross_hw = (9.0, 10.0, 9.0, 9.0, 9.0)
    for cy, hw in zip(cross_ys, cross_hw):
        add_quad_up(bm_r, uv_r, -210.0, cy - hw, 210.0, cy + hw, 0.005, 0)
    # Secondary parallel alleys
    for ax in (-127.0, -71.0, 71.0, 127.0):
        add_quad_up(bm_r, uv_r, ax - 5.0, -340.0, ax + 5.0, 14.0, 0.004, 0)

    # Dashed white lane markings & crisp zebra crosswalks
    for seg_y0, seg_y1 in ((-350.0, 11.0), (69.0, 240.0)):
        y = seg_y0
        while y < seg_y1:
            in_cross = any(abs(y - cy) < hw + 4.5 for cy, hw in zip(cross_ys, cross_hw))
            if not in_cross:
                for lx in (-10.8, -5.8, 5.8, 10.8):
                    add_quad_up(bm_r, uv_r, lx - 0.13, y, lx + 0.13, y + 4.6, 0.028, 1)
            y += 9.5

    for cy, hw in zip(cross_ys, cross_hw):
        # Stop lines & zebra stripes north/south and east/west
        for side in (-1.0, 1.0):
            zy = cy + side * (hw + 2.1)
            for zx in range(-14, 15, 2):
                if abs(zx) < 1.6:
                    continue
                add_quad_up(bm_r, uv_r, zx - 0.42, zy - 1.6, zx + 0.42, zy + 1.6, 0.032, 1)
            sx = side * 17.6
            for sy_off in range(-int(hw) + 2, int(hw) - 1, 2):
                add_quad_up(bm_r, uv_r, sx - 1.5, cy + sy_off - 0.38, sx + 1.5, cy + sy_off + 0.38, 0.032, 1)
        # East-west dashed lines
        for x in range(-190, 190, 10):
            if abs(x) < 21:
                continue
            add_quad_up(bm_r, uv_r, x, cy - 0.14, x + 4.8, cy + 0.14, 0.028, 1)

    link_mesh(bm_r, "Asphalt_And_Markings", col, [mats["asphalt"], mats["road_mark"]], recalc_normals=False)

    # 2) Sidewalks, raised central landscaped median, streetlamps & trees
    bm_p = bmesh.new()
    uv_p = bm_p.loops.layers.uv.verify()
    m_p = [mats["sidewalk"], mats["dark_steel"], mats["lamp_glow"], mats["trunk"], mats["foliage"]]

    # Sidewalk slabs along Showa-dori and open northeast riverside plaza
    for y0, y1 in ((-34.0, 14.0), (-92.0, -52.0), (-156.0, -112.0),
                   (-218.0, -174.0), (-280.0, -236.0), (-340.0, -298.0)):
        ym, yl = 0.5 * (y0 + y1), y1 - y0
        add_box(bm_p, uv_p, -19.4, ym, 0.0, 4.8, yl, 0.20, 0)
        add_box(bm_p, uv_p, 19.4, ym, 0.0, 4.8, yl, 0.20, 0)
        add_box(bm_p, uv_p, 0.0, ym, 0.0, 2.3, yl - 2.4, 0.22, 0)  # landscaped central median
    add_box(bm_p, uv_p, -19.5, 160.0, 0.0, 5.2, 188.0, 0.20, 0)
    add_box(bm_p, uv_p, 19.5, 160.0, 0.0, 5.2, 188.0, 0.20, 0)
    add_box(bm_p, uv_p, 38.5, -10.0, 0.0, 35.0, 46.0, 0.18, 0)  # riverside pocket park plaza

    # Sleek curved Tokyo streetlamps along boulevard median, sidewalks & cross streets
    def add_lamp(lx, ly, dir_x, dir_y, h=8.2, arm=2.2, dual=False):
        add_strut(bm_p, (lx, ly, 0.2), (lx, ly, h), 0.11, 1, 6)
        dirs = [(dir_x, dir_y), (-dir_x, -dir_y)] if dual else [(dir_x, dir_y)]
        for dx, dy in dirs:
            end = (lx + dx * arm, ly + dy * arm, h + 0.42)
            add_strut(bm_p, (lx, ly, h), end, 0.075, 1, 6)
            add_box(bm_p, uv_p, end[0], end[1], end[2] - 0.14, 0.72, 0.42, 0.19, 2)

    for y in range(-320, 10, 22):
        if any(abs(y - cy) < hw + 3.0 for cy, hw in zip(cross_ys, cross_hw)):
            continue
        add_lamp(0.0, y, 1.0, 0.0, h=8.6, arm=2.1, dual=True)
        add_lamp(-17.8, y + 11.0, 1.0, 0.0, h=7.4, arm=1.8)
        add_lamp(17.8, y + 11.0, -1.0, 0.0, h=7.4, arm=1.8)

    for y in range(74, 235, 24):
        add_lamp(-17.8, y, 1.0, 0.0, h=7.8, arm=1.9)
        add_lamp(17.8, y, -1.0, 0.0, h=7.8, arm=1.9)

    for cy, hw in zip(cross_ys[:4], cross_hw[:4]):
        for x in (-98, -68, -42, 42, 68, 98):
            add_lamp(x, cy - hw - 1.2, 0.0, 1.0, h=7.0, arm=1.6)
            add_lamp(x, cy + hw + 1.2, 0.0, -1.0, h=7.0, arm=1.6)

    # Boulevard street trees (median & sidewalks)
    for y in range(-310, 8, 16):
        if any(abs(y - cy) < hw + 5.0 for cy, hw in zip(cross_ys, cross_hw)):
            continue
        add_tree(bm_p, uv_p, rng, 0.0, y + 6.0, 0.22, rng.uniform(0.95, 1.35), 3, 4)
        if rng.random() < 0.78:
            add_tree(bm_p, uv_p, rng, -19.8, y, 0.20, rng.uniform(0.85, 1.25), 3, 4)
        if rng.random() < 0.78:
            add_tree(bm_p, uv_p, rng, 19.8, y, 0.20, rng.uniform(0.85, 1.25), 3, 4)

    # Pocket riverside park trees near expressway exit touchdown
    for _ in range(14):
        tx = rng.uniform(24.0, 53.0)
        ty = rng.uniform(-30.0, 9.0)
        if abs(tx - (30.0 + 18.0 * math.sin(math.pi * max(0.0, min(1.0, (77.5 - ty) / 108.0))))) < 7.5:
            continue
        add_tree(bm_p, uv_p, rng, tx, ty, 0.18, rng.uniform(1.0, 1.6), 3, 4)

    # Hamarikyu Gardens dark-emerald tree cluster along eastern Shiodome edge
    for _ in range(38):
        tx = rng.uniform(135.0, 212.0)
        ty = rng.uniform(74.0, 195.0)
        add_tree(bm_p, uv_p, rng, tx, ty, 0.0, rng.uniform(1.8, 3.2), 3, 4)

    link_mesh(bm_p, "Sidewalks_Lamps_Trees", col, m_p)


# ---------------------------------------------------------------------------
# Zone 5: Distant Tokyo Skyline Skirt (Seamless Horizon in Morning Mist)
# ---------------------------------------------------------------------------
def build_distant_skyline(mats, rng):
    col = make_collection("Skyline_Backdrop")
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    m_list = [mats["skyline_far"], mats["roof"]]

    for _ in range(135):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        rad = rng.uniform(270.0, 740.0)
        cx = rad * math.cos(ang)
        cy = 40.0 + rad * math.sin(ang)
        # Keep Tokyo Bay channel slightly open toward sunrise (+X) with distant Kachidoki waterfront cluster
        if cx > 215.0 and -240.0 < cy < 260.0:
            if not (420.0 < cx < 680.0 and rng.random() < 0.45):
                continue
        if abs(cx) < 195.0 and -345.0 < cy < 360.0:
            continue
        sx = rng.uniform(18.0, 46.0)
        sy = rng.uniform(18.0, 46.0)
        h = rng.uniform(34.0, 138.0) if cy > 80.0 else rng.uniform(28.0, 88.0)
        add_box(bm, uv, cx, cy, -0.2, sx, sy, h, 0, 1)
        if rng.random() < 0.45:
            add_box(bm, uv, cx, cy, h, sx * 0.65, sy * 0.65, rng.uniform(6.0, 18.0), 0, 1)

    link_mesh(bm, "Tokyo_Distant_Skyline", col, m_list)


# ---------------------------------------------------------------------------
# Animated Morning Traffic (Expressway, Boulevard Cars & Elevated Train)
# ---------------------------------------------------------------------------
def make_car_mesh(name, body_mat, mats):
    """Stylized sedan oriented facing +Y with warm headlights & ruby taillights."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    add_box(bm, uv, 0.0, 0.0, 0.25, 1.82, 4.35, 0.68, 0)
    add_box(bm, uv, 0.0, -0.18, 0.93, 1.56, 2.25, 0.56, 1)
    # Headlights (+Y front) & Taillights (-Y rear)
    for ox in (-0.62, 0.62):
        add_box(bm, uv, ox, 2.20, 0.54, 0.38, 0.09, 0.22, 2)
        add_box(bm, uv, ox, -2.20, 0.56, 0.44, 0.09, 0.20, 3)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in (body_mat, mats["car_dark"], mats["headlight"], mats["taillight"]):
        mesh.materials.append(m)
    return mesh


def build_animated_traffic(mats, rng):
    col = make_collection("Traffic")
    paints = [mats["car_white"], mats["car_silver"], mats["car_dark"], mats["car_taxi"]]
    car_meshes = [make_car_mesh(f"CarMesh_{i}", pm, mats) for i, pm in enumerate(paints)]

    def place_spline_car(name, pt_fn, t0, t1, lane_lat, samples=22):
        obj = bpy.data.objects.new(name, rng.choice(car_meshes))
        col.objects.link(obj)
        prev_eul = None
        for k in range(samples + 1):
            frac = k / samples
            frame = int(round(FRAME_START + (FRAME_END - FRAME_START) * frac))
            t = t0 + (t1 - t0) * frac
            p = pt_fn(t)
            eps = 0.002 if t1 >= t0 else -0.002
            tang = (pt_fn(t + eps) - pt_fn(t - eps)).normalized()
            right = (pt_fn(t + 0.002) - pt_fn(t - 0.002)).normalized().cross(Vector((0, 0, 1))).normalized()
            obj.location = p + right * lane_lat
            eul = tang.to_track_quat("Y", "Z").to_euler("XYZ")
            if prev_eul is not None:
                eul.make_compatible(prev_eul)
            obj.rotation_euler = eul
            prev_eul = eul.copy()
            obj.keyframe_insert(data_path="location", frame=frame)
            obj.keyframe_insert(data_path="rotation_euler", frame=frame)
        set_action_interp(obj.animation_data, interp="LINEAR")

    # Shuto Expressway C1 flowing traffic (eastbound & westbound)
    for i in range(10):
        wb = (i % 2 == 0)
        lane = rng.choice((-5.6, -2.5)) if wb else rng.choice((2.5, 5.6))
        start = 0.14 + 0.068 * i
        if wb:
            place_spline_car(f"Car_C1_{i:02d}", expr_c1_pt, min(0.95, start + 0.24), max(0.04, start - 0.28), lane)
        else:
            place_spline_car(f"Car_C1_{i:02d}", expr_c1_pt, max(0.04, start - 0.22), min(0.96, start + 0.30), lane)

    # KK Line mid-level viaduct cars
    for i in range(6):
        lane = -2.2 if i % 2 == 0 else 2.2
        t_a = 0.08 + 0.11 * i
        t_b = min(0.96, t_a + 0.42)
        if i % 2 == 0:
            place_spline_car(f"Car_KK_{i:02d}", expr_kk_pt, t_b, t_a, lane)
        else:
            place_spline_car(f"Car_KK_{i:02d}", expr_kk_pt, t_a, t_b, lane)

    # Showa-dori boulevard + canal bridge traffic
    for i in range(10):
        nb = (i % 2 == 0)
        lx = rng.choice((-12.5, -8.2, -3.6)) if not nb else rng.choice((3.6, 8.2, 12.5))
        y_start = rng.uniform(-240.0, 20.0) if nb else rng.uniform(-20.0, 210.0)
        y_end = y_start + (185.0 if nb else -185.0)
        obj = bpy.data.objects.new(f"Car_Ave_{i:02d}", rng.choice(car_meshes))
        col.objects.link(obj)
        obj.rotation_euler = (0.0, 0.0, 0.0 if nb else math.pi)
        for k in range(29):
            frac = k / 28.0
            frame = int(round(FRAME_START + (FRAME_END - FRAME_START) * frac))
            yy = y_start + (y_end - y_start) * frac
            obj.location = (lx, yy, bridge_deck_z(yy))
            obj.keyframe_insert(data_path="location", frame=frame)
        set_action_interp(obj.animation_data, interp="LINEAR")

    # Streamlined elevated commuter train gliding past Shiodome base (y = 106.2, z = 12.0)
    bm_t = bmesh.new()
    uv_t = bm_t.loops.layers.uv.verify()
    m_t = [mats["train_body"], mats["train_stripe"], mats["atrium_glow"],
           mats["dark_steel"], mats["headlight"], mats["taillight"]]
    n_cars = 5
    car_len = 16.5
    gap = 0.75
    for c in range(n_cars):
        ox = (c - (n_cars - 1) * 0.5) * (car_len + gap)
        add_box(bm_t, uv_t, ox, 0.0, 0.45, car_len, 2.75, 2.95, 0)
        add_box(bm_t, uv_t, ox, 0.0, 1.25, car_len + 0.04, 2.82, 0.36, 1)
        add_box(bm_t, uv_t, ox, 0.0, 1.85, car_len - 1.2, 2.83, 0.92, 2)  # warm lit windows
        add_box(bm_t, uv_t, ox, 0.0, 3.40, car_len * 0.72, 1.65, 0.32, 3)  # roof AC pod
    front_x = (n_cars * 0.5) * (car_len + gap) - 0.35
    add_box(bm_t, uv_t, front_x, -0.7, 1.0, 0.14, 0.42, 0.28, 4)
    add_box(bm_t, uv_t, front_x, 0.7, 1.0, 0.14, 0.42, 0.28, 4)
    add_box(bm_t, uv_t, -front_x, -0.7, 1.0, 0.14, 0.42, 0.28, 5)
    add_box(bm_t, uv_t, -front_x, 0.7, 1.0, 0.14, 0.42, 0.28, 5)
    train_obj = link_mesh(bm_t, "Yurikamome_Train", col, m_t, location=(-210.0, 106.2, 11.95))
    train_obj.keyframe_insert(data_path="location", frame=FRAME_START)
    train_obj.location = (225.0, 106.2, 11.95)
    train_obj.keyframe_insert(data_path="location", frame=FRAME_END)
    set_action_interp(train_obj.animation_data, interp="LINEAR")


# ---------------------------------------------------------------------------
# Continuous 21-Second Drone Pullback Camera (504 frames @ 24 fps)
# ---------------------------------------------------------------------------
def build_camera(scene):
    col = make_collection("Camera")
    cam_data = bpy.data.cameras.new("DroneCamera")
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.5
    cam_data.clip_end = 2500.0
    cam_obj = bpy.data.objects.new("DroneCamera", cam_data)
    col.objects.link(cam_obj)
    scene.camera = cam_obj

    sample_frames = list(range(FRAME_START, FRAME_END, 8)) + [FRAME_END]
    prev_eul = None
    for frame in sample_frames:
        u = (frame - FRAME_START) / float(FRAME_END - FRAME_START)
        # Silky continuous velocity with gentle C2 ramp at head & tail
        s_ease = u * u * (3.0 - 2.0 * u)
        t = 0.66 * u + 0.34 * s_ease

        # Pull back 365 m from Shiodome glass gateway (y=+110) across expressways & canal to Ginza East (y=-255)
        cam_x = -5.0 + 9.2 * math.sin(math.pi * t) - 2.2 * (t ** 1.35)
        cam_y = 110.0 - 365.0 * t
        cam_z = 36.0 + 48.0 * (t ** 1.48)
        cam_pos = Vector((cam_x, cam_y, cam_z))

        # Pitch: starts tilting +11 deg up inside Shiodome canyon, dips gently to showcase train,
        # curved expressways & sparkling canal bridge, settles at -1.5 deg framing full skyline + Ginza East.
        pitch_deg = 11.0 * ((1.0 - t) ** 2.4) - 4.8 * math.sin(math.pi * (t ** 0.85)) - 1.5 * t
        pitch = math.radians(pitch_deg)
        tgt_x = 3.8 * math.cos(math.pi * t * 0.85)
        look_dist = 220.0
        dx = tgt_x - cam_x
        horiz = math.hypot(dx, look_dist)
        forward = Vector((dx / horiz * math.cos(pitch),
                          look_dist / horiz * math.cos(pitch),
                          math.sin(pitch))).normalized()

        eul = forward.to_track_quat("-Z", "Y").to_euler("XYZ")
        if prev_eul is not None:
            eul.make_compatible(prev_eul)
        prev_eul = eul.copy()

        cam_obj.location = cam_pos
        cam_obj.rotation_euler = eul
        cam_obj.keyframe_insert(data_path="location", frame=frame)
        cam_obj.keyframe_insert(data_path="rotation_euler", frame=frame)

        # Subtle wide-to-medium focal push (24 mm -> 26.5 mm) for monumental skyline compression
        cam_data.lens = 24.0 + 2.5 * t
        cam_data.keyframe_insert(data_path="lens", frame=frame)

    set_action_interp(cam_obj.animation_data, interp="BEZIER", handle_type="AUTO_CLAMPED")
    set_action_interp(cam_data.animation_data, interp="BEZIER", handle_type="AUTO_CLAMPED")
    return cam_obj


# ---------------------------------------------------------------------------
# Cycles METAL GPU, AgX & Output Configuration
# ---------------------------------------------------------------------------
def configure_render(scene):
    scene.render.engine = "CYCLES"

    # Safe Cycles Apple METAL GPU initialization
    prefs = bpy.context.preferences.addons["cycles"].preferences
    has_metal = False
    try:
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for dev in prefs.devices:
            if dev.type == "METAL":
                dev.use = True
                has_metal = True
            else:
                dev.use = False
    except Exception as exc:
        print(f"[tokyo_dawn] METAL device setup notice: {exc}")

    scene.cycles.device = "GPU" if has_metal else "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True

    if hasattr(scene.cycles, "denoiser"):
        enum_ids = [it.identifier for it in scene.cycles.bl_rna.properties["denoiser"].enum_items]
        if "OPENIMAGEDENOISE" in enum_ids:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_input_passes"):
        enum_ids = [it.identifier for it in scene.cycles.bl_rna.properties["denoising_input_passes"].enum_items]
        if "RGB_ALBEDO_NORMAL" in enum_ids:
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"

    # Clean, fast single-scatter mist & firefly clamping
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 3
    scene.cycles.volume_bounces = 0
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.volume_step_rate = 4.0
    scene.cycles.volume_max_steps = 64
    scene.cycles.sample_clamp_direct = 18.0
    scene.cycles.sample_clamp_indirect = 8.0

    # Subtle cinematic shutter for delicate morning traffic light trails
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.25

    # AgX color management
    scene.view_settings.view_transform = "AgX"
    look_ids = [it.identifier for it in scene.view_settings.bl_rna.properties["look"].enum_items]
    for candidate in ("AgX - Medium High Contrast", "AgX - Punchy", "None"):
        if candidate in look_ids:
            scene.view_settings.look = candidate
            break
    scene.view_settings.exposure = 0.15
    scene.view_settings.gamma = 1.0

    # Strictly 504 frames at 24 fps = 21.0 seconds, 1280x720 PNG
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.frame_step = 1
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100

    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = RENDER_PREFIX
    img = scene.render.image_settings
    if hasattr(img, "media_type"):
        img.media_type = "IMAGE"
    img.file_format = "PNG"
    img.color_mode = "RGB"
    img.color_depth = "8"
    img.compression = 15


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------
def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rng = random.Random(SEED)

    mats = build_materials()
    setup_world_and_lights(scene, mats)
    build_shiodome(mats, rng)
    build_expressways(mats)
    build_canal_and_bridges(mats)
    build_ginza_east(mats, rng)
    build_streets_and_props(mats, rng)
    build_distant_skyline(mats, rng)
    build_animated_traffic(mats, rng)
    cam_obj = build_camera(scene)

    configure_render(scene)
    scene.frame_set(FRAME_START)
    bpy.context.view_layer.objects.active = cam_obj
    bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[tokyo_dawn] Saved {BLEND_PATH} ({FRAME_END} frames @ {FPS} fps, device={scene.cycles.device})")

    if "--render" in sys.argv:
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
