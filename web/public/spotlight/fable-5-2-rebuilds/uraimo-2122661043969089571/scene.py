# Sports Coupe Car — Procedural Blender 5.2.1 Automotive Showcase
# Run: blender -b -P car.py            (builds & saves car.blend)
# Run: blender -b -P car.py -- --render (builds, saves, and renders 240 PNG frames)

import sys
import math
from pathlib import Path
import bpy
import bmesh
import mathutils
from mathutils import Vector, Matrix

# ---------------------------------------------------------------------------
# Constants & Vehicle Proportions (meters; +Y = front, +X = right, Z = 0 floor)
# ---------------------------------------------------------------------------
Y_F, Y_R = 1.34, -1.34
R_TIRE_F, W_TIRE_F, X_WHEEL_F = 0.345, 0.270, 0.795
R_TIRE_R, W_TIRE_R, X_WHEEL_R = 0.360, 0.320, 0.808
R_ARCH_F, R_ARCH_R = 0.385, 0.402

FRAMES = 240
FPS = 24
SAMPLES = 40


# ---------------------------------------------------------------------------
# Math & Curve Helpers
# ---------------------------------------------------------------------------
def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def lerp(a, b, t):
    return a + (b - a) * t


def smoothstep(e0, e1, x):
    if e0 == e1:
        return 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def eval_spline(pts, y):
    """Fritsch-Carlson monotone cubic Hermite interpolation (C1, overshoot-free)."""
    if y <= pts[0][0]:
        return pts[0][1]
    if y >= pts[-1][0]:
        return pts[-1][1]
    for i in range(len(pts) - 1):
        y0, v0 = pts[i]
        y1, v1 = pts[i + 1]
        if y0 <= y <= y1:
            h = y1 - y0
            t = (y - y0) / h
            sec = (v1 - v0) / h
            if i == 0:
                m0 = sec
            else:
                yp, vp = pts[i - 1]
                m0 = 0.5 * (sec + (v0 - vp) / (y0 - yp))
            if i == len(pts) - 2:
                m1 = sec
            else:
                yn, vn = pts[i + 2]
                m1 = 0.5 * ((vn - v1) / (yn - y1) + sec)
            if abs(sec) < 1e-9:
                m0 = m1 = 0.0
            else:
                if m0 * sec < 0.0:
                    m0 = 0.0
                if m1 * sec < 0.0:
                    m1 = 0.0
                r = math.hypot(m0 / sec, m1 / sec)
                if r > 3.0:
                    s = 3.0 / r
                    m0 *= s
                    m1 *= s
            t2 = t * t
            t3 = t2 * t
            return (
                (2.0 * t3 - 3.0 * t2 + 1.0) * v0
                + (t3 - 2.0 * t2 + t) * h * m0
                + (-2.0 * t3 + 3.0 * t2) * v1
                + (t3 - t2) * h * m1
            )
    return pts[-1][1]


def iter_fcurves(anim_data):
    """Iterate F-Curves safely across Blender 4.x and Blender 5.x layered actions."""
    if not anim_data or not anim_data.action:
        return
    action = anim_data.action
    if hasattr(action, 'fcurves'):
        yield from action.fcurves
        return
    for layer in getattr(action, 'layers', ()):
        for strip in getattr(layer, 'strips', ()):
            for cb in getattr(strip, 'channelbags', ()):
                yield from getattr(cb, 'fcurves', ())


# ---------------------------------------------------------------------------
# BMesh & Object Helpers (pure data API, zero active_object reliance)
# ---------------------------------------------------------------------------
def make_mesh_obj(name, bm, mat=None, parent=None, smooth=True, collection=None):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth and len(mesh.polygons):
        mesh.polygons.foreach_set('use_smooth', [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    col = collection or bpy.context.scene.collection
    col.objects.link(obj)
    if mat is not None:
        obj.data.materials.append(mat)
    if parent is not None:
        obj.parent = parent
    return obj


def add_mirror(obj, merge_thresh=0.002):
    mod = obj.modifiers.new('Mirror', 'MIRROR')
    mod.use_axis = (True, False, False)
    mod.use_clip = True
    mod.merge_threshold = merge_thresh
    return mod


def add_subsurf(obj, levels=2, render_levels=2):
    mod = obj.modifiers.new('Subsurf', 'SUBSURF')
    mod.levels = levels
    mod.render_levels = render_levels
    return mod


def add_bevel(obj, width=0.008, segments=2, angle_deg=32.0):
    mod = obj.modifiers.new('Bevel', 'BEVEL')
    mod.width = width
    mod.segments = segments
    mod.limit_method = 'ANGLE'
    mod.angle_limit = math.radians(angle_deg)
    mod.use_clamp_overlap = True
    return mod


def safe_face(bm, verts):
    if len({v.index for v in verts}) < 3 and len(set(verts)) < 3:
        return None
    try:
        return bm.faces.new(verts)
    except ValueError:
        return None


def add_solid_patch(bm, pts_in, pts_out, cap_i0=True, cap_i1=True, cap_j0=True, cap_j1=True):
    """Build a watertight quad shell between matching (nu x nv) inner/outer grids."""
    nu, nv = len(pts_in), len(pts_in[0])
    vi = [[bm.verts.new(p) for p in row] for row in pts_in]
    vo = [[bm.verts.new(p) for p in row] for row in pts_out]
    for i in range(nu - 1):
        for j in range(nv - 1):
            safe_face(bm, (vo[i][j], vo[i][j + 1], vo[i + 1][j + 1], vo[i + 1][j]))
            safe_face(bm, (vi[i][j], vi[i + 1][j], vi[i + 1][j + 1], vi[i][j + 1]))
    if cap_i0:
        for j in range(nv - 1):
            safe_face(bm, (vi[0][j], vi[0][j + 1], vo[0][j + 1], vo[0][j]))
    if cap_i1:
        for j in range(nv - 1):
            safe_face(bm, (vo[-1][j], vo[-1][j + 1], vi[-1][j + 1], vi[-1][j]))
    if cap_j0:
        for i in range(nu - 1):
            safe_face(bm, (vo[i][0], vo[i + 1][0], vi[i + 1][0], vi[i][0]))
    if cap_j1:
        for i in range(nu - 1):
            safe_face(bm, (vi[i][-1], vi[i + 1][-1], vo[i + 1][-1], vo[i][-1]))


def add_tube(bm, points, rx, rz, sides=10, cap_start=True, cap_end=True, up_hint=Vector((0, 0, 1))):
    """Sweep an elliptical/chamfered tube along a 3D polyline."""
    n = len(points)
    rings = []
    for i, p in enumerate(points):
        p = Vector(p)
        if i == 0:
            tang = Vector(points[1]) - p
        elif i == n - 1:
            tang = p - Vector(points[i - 1])
        else:
            tang = Vector(points[i + 1]) - Vector(points[i - 1])
        if tang.length < 1e-7:
            tang = Vector((0, 1, 0))
        else:
            tang.normalize()
        hint = up_hint if abs(tang.dot(up_hint)) < 0.94 else Vector((1, 0, 0))
        side = tang.cross(hint).normalized()
        up = side.cross(tang).normalized()
        rx_i = rx[i] if isinstance(rx, (list, tuple)) else rx
        rz_i = rz[i] if isinstance(rz, (list, tuple)) else rz
        ring = []
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides
            offset = side * (math.cos(ang) * rx_i) + up * (math.sin(ang) * rz_i)
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(sides):
            sn = (s + 1) % sides
            safe_face(bm, (r0[s], r0[sn], r1[sn], r1[s]))
    if cap_start:
        safe_face(bm, list(reversed(rings[0])))
    if cap_end:
        safe_face(bm, rings[-1])


def spin_profile_x(bm, profile_xr, segs=56, closed_profile=True):
    """Revolve a 2D (x, radius) profile around the local X axis."""
    rings = []
    for s in range(segs):
        ang = 2.0 * math.pi * s / segs
        ca, sa = math.cos(ang), math.sin(ang)
        rings.append([bm.verts.new((x, r * ca, r * sa)) for x, r in profile_xr])
    np = len(profile_xr)
    p_count = np if closed_profile else np - 1
    for s in range(segs):
        r0, r1 = rings[s], rings[(s + 1) % segs]
        for p in range(p_count):
            pn = (p + 1) % np
            safe_face(bm, (r0[p], r0[pn], r1[pn], r1[p]))


# ---------------------------------------------------------------------------
# Blender 5.2-Safe Material Library (strict Principled BSDF socket allowlist)
# ---------------------------------------------------------------------------
ALLOWED_BSDF_SOCKETS = frozenset({
    'Base Color',
    'Metallic',
    'Roughness',
    'IOR',
    'Transmission Weight',
    'Emission Color',
    'Emission Strength',
})


def set_bsdf(bsdf, **kwargs):
    for sock, val in kwargs.items():
        if sock in ALLOWED_BSDF_SOCKETS and sock in bsdf.inputs:
            bsdf.inputs[sock].default_value = val


def new_mat(name):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None and hasattr(mat, 'use_nodes'):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    out.location = (620, 0)
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (180, 0)
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    return mat, nt, bsdf, out


def make_simple_mat(name, color, metallic=0.0, roughness=0.4, ior=1.48,
                    transmission=0.0, emission_color=None, emission_strength=0.0):
    mat, _, bsdf, _ = new_mat(name)
    set_bsdf(
        bsdf,
        **{
            'Base Color': (*color, 1.0) if len(color) == 3 else color,
            'Metallic': metallic,
            'Roughness': roughness,
            'IOR': ior,
            'Transmission Weight': transmission,
            'Emission Strength': emission_strength,
        },
    )
    if emission_color is not None:
        ec = (*emission_color, 1.0) if len(emission_color) == 3 else emission_color
        set_bsdf(bsdf, **{'Emission Color': ec})
    return mat


def make_crimson_paint():
    """Two-layer candy-crimson metallic clearcoat using strict BSDF sockets + Glossy coat."""
    mat, nt, bsdf, out = new_mat('CrimsonMetallicPaint')
    lw = nt.nodes.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.34
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    elts = ramp.color_ramp.elements
    elts[0].position, elts[0].color = 0.0, (0.52, 0.015, 0.022, 1.0)
    elts[1].position, elts[1].color = 1.0, (0.028, 0.001, 0.003, 1.0)
    mid = ramp.color_ramp.elements.new(0.56)
    mid.color = (0.20, 0.004, 0.010, 1.0)
    nt.links.new(lw.outputs['Facing'], ramp.inputs['Fac'])
    if 'Base Color' in bsdf.inputs:
        nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])

    # Micro metallic flake roughness shimmer
    tc = nt.nodes.new('ShaderNodeTexCoord')
    flake = nt.nodes.new('ShaderNodeTexNoise')
    flake.inputs['Scale'].default_value = 460.0
    flake.inputs['Detail'].default_value = 4.0
    flake.inputs['Roughness'].default_value = 0.65
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = 0.32
    mr.inputs['From Max'].default_value = 0.68
    mr.inputs['To Min'].default_value = 0.13
    mr.inputs['To Max'].default_value = 0.22
    nt.links.new(tc.outputs['Object'], flake.inputs['Vector'])
    nt.links.new(flake.outputs['Fac'], mr.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])
    set_bsdf(bsdf, Metallic=0.88, IOR=1.52)

    # Crisp clearcoat reflection layer blended via Fresnel
    coat = nt.nodes.new('ShaderNodeBsdfGlossy')
    if 'Color' in coat.inputs:
        coat.inputs['Color'].default_value = (1.0, 0.99, 0.99, 1.0)
    if 'Roughness' in coat.inputs:
        coat.inputs['Roughness'].default_value = 0.022
    fres = nt.nodes.new('ShaderNodeFresnel')
    fres.inputs['IOR'].default_value = 1.56
    f_map = nt.nodes.new('ShaderNodeMapRange')
    f_map.inputs['From Min'].default_value = 0.0
    f_map.inputs['From Max'].default_value = 1.0
    f_map.inputs['To Min'].default_value = 0.07
    f_map.inputs['To Max'].default_value = 0.86
    nt.links.new(fres.outputs['Fac'], f_map.inputs['Value'])
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(f_map.outputs['Result'], mix.inputs[0])
    nt.links.new(bsdf.outputs['BSDF'], mix.inputs[1])
    nt.links.new(coat.outputs['BSDF'], mix.inputs[2])
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    return mat


def make_carbon_mat():
    mat, nt, bsdf, out = new_mat('SatinCarbonFiber')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    wave = nt.nodes.new('ShaderNodeTexWave')
    wave.wave_type = 'BANDS'
    wave.bands_direction = 'DIAGONAL'
    wave.inputs['Scale'].default_value = 190.0
    wave.inputs['Distortion'].default_value = 1.4
    nt.links.new(tc.outputs['Object'], wave.inputs['Vector'])

    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.018, 0.020, 0.024, 1.0)
    ramp.color_ramp.elements[1].color = (0.044, 0.047, 0.054, 1.0)
    nt.links.new(wave.outputs['Fac'], ramp.inputs['Fac'])
    if 'Base Color' in bsdf.inputs:
        nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])

    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['To Min'].default_value = 0.19
    mr.inputs['To Max'].default_value = 0.30
    nt.links.new(wave.outputs['Fac'], mr.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])
    set_bsdf(bsdf, Metallic=0.22, IOR=1.50)

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.03
    bump.inputs['Distance'].default_value = 0.002
    nt.links.new(wave.outputs['Fac'], bump.inputs['Height'])
    if 'Normal' in bsdf.inputs:
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])

    coat = nt.nodes.new('ShaderNodeBsdfGlossy')
    if 'Roughness' in coat.inputs:
        coat.inputs['Roughness'].default_value = 0.08
    fres = nt.nodes.new('ShaderNodeFresnel')
    fres.inputs['IOR'].default_value = 1.48
    fm = nt.nodes.new('ShaderNodeMapRange')
    fm.inputs['To Min'].default_value = 0.04
    fm.inputs['To Max'].default_value = 0.38
    nt.links.new(fres.outputs['Fac'], fm.inputs['Value'])
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(fm.outputs['Result'], mix.inputs[0])
    nt.links.new(bsdf.outputs['BSDF'], mix.inputs[1])
    nt.links.new(coat.outputs['BSDF'], mix.inputs[2])
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    return mat


def make_tinted_glass():
    mat, nt, bsdf, out = new_mat('TintedCabinGlass')
    set_bsdf(
        bsdf,
        **{
            'Base Color': (0.014, 0.018, 0.026, 1.0),
            'Metallic': 0.0,
            'Roughness': 0.014,
            'IOR': 1.52,
            'Transmission Weight': 0.28,
        },
    )
    # Clean shadow pass for firefly-free 40-sample Cycles interior visibility
    lp = nt.nodes.new('ShaderNodeLightPath')
    trans = nt.nodes.new('ShaderNodeBsdfTransparent')
    trans.inputs['Color'].default_value = (0.09, 0.11, 0.14, 1.0)
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Shadow Ray'], mix.inputs[0])
    nt.links.new(bsdf.outputs['BSDF'], mix.inputs[1])
    nt.links.new(trans.outputs['BSDF'], mix.inputs[2])
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    return mat


def make_rotor_mat():
    mat, nt, bsdf, _ = new_mat('BrushedBrakeRotor')
    tc = nt.nodes.new('ShaderNodeTexCoord')
    wave = nt.nodes.new('ShaderNodeTexWave')
    wave.wave_type = 'RINGS'
    wave.rings_direction = 'X'
    wave.inputs['Scale'].default_value = 55.0
    wave.inputs['Detail'].default_value = 3.0
    nt.links.new(tc.outputs['Object'], wave.inputs['Vector'])

    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['To Min'].default_value = 0.18
    mr.inputs['To Max'].default_value = 0.36
    nt.links.new(wave.outputs['Fac'], mr.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])
    set_bsdf(bsdf, **{'Base Color': (0.50, 0.52, 0.56, 1.0), 'Metallic': 0.96, 'IOR': 1.5})

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.06
    bump.inputs['Distance'].default_value = 0.002
    nt.links.new(wave.outputs['Fac'], bump.inputs['Height'])
    if 'Normal' in bsdf.inputs:
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def make_concrete_mat(name, c_dark, c_light, r_min, r_max, brush_scale=(14.0, 120.0, 14.0), bump_str=0.045):
    mat, nt, bsdf, _ = new_mat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = brush_scale
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])

    brush = nt.nodes.new('ShaderNodeTexNoise')
    brush.inputs['Scale'].default_value = 1.6
    brush.inputs['Detail'].default_value = 8.0
    brush.inputs['Roughness'].default_value = 0.62
    nt.links.new(mp.outputs['Vector'], brush.inputs['Vector'])

    mottle = nt.nodes.new('ShaderNodeTexNoise')
    mottle.inputs['Scale'].default_value = 0.85
    mottle.inputs['Detail'].default_value = 6.0
    mottle.inputs['Roughness'].default_value = 0.58
    nt.links.new(tc.outputs['Object'], mottle.inputs['Vector'])

    comb = nt.nodes.new('ShaderNodeMath')
    comb.operation = 'MULTIPLY_ADD'
    comb.inputs[1].default_value = 0.55
    nt.links.new(mottle.outputs['Fac'], comb.inputs[0])
    mul_b = nt.nodes.new('ShaderNodeMath')
    mul_b.operation = 'MULTIPLY'
    mul_b.inputs[1].default_value = 0.45
    nt.links.new(brush.outputs['Fac'], mul_b.inputs[0])
    nt.links.new(mul_b.outputs['Value'], comb.inputs[2])

    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.28, (*c_dark, 1.0)
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.72, (*c_light, 1.0)
    nt.links.new(comb.outputs['Value'], ramp.inputs['Fac'])
    if 'Base Color' in bsdf.inputs:
        nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])

    rm = nt.nodes.new('ShaderNodeMapRange')
    rm.inputs['From Min'].default_value = 0.25
    rm.inputs['From Max'].default_value = 0.75
    rm.inputs['To Min'].default_value = r_min
    rm.inputs['To Max'].default_value = r_max
    nt.links.new(comb.outputs['Value'], rm.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(rm.outputs['Result'], bsdf.inputs['Roughness'])
    set_bsdf(bsdf, Metallic=0.03, IOR=1.50)

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = bump_str
    bump.inputs['Distance'].default_value = 0.004
    nt.links.new(comb.outputs['Value'], bump.inputs['Height'])
    if 'Normal' in bsdf.inputs:
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def build_materials():
    return {
        'paint': make_crimson_paint(),
        'carbon': make_carbon_mat(),
        'glass': make_tinted_glass(),
        'gloss_black': make_simple_mat('PianoBlack', (0.010, 0.011, 0.014), metallic=0.06, roughness=0.035, ior=1.52),
        'trim': make_simple_mat('SatinBlackTrim', (0.018, 0.019, 0.023), metallic=0.0, roughness=0.56),
        'interior': make_simple_mat('InteriorAlcantara', (0.022, 0.023, 0.027), metallic=0.0, roughness=0.86),
        'alloy': make_simple_mat('ForgedAlloy', (0.64, 0.66, 0.70), metallic=0.96, roughness=0.15),
        'barrel': make_simple_mat('AlloyInnerBarrel', (0.13, 0.14, 0.16), metallic=0.90, roughness=0.28),
        'chrome': make_simple_mat('ChromeTitanium', (0.80, 0.79, 0.77), metallic=0.98, roughness=0.11),
        'tire': make_concrete_mat('TireRubber', (0.017, 0.018, 0.020), (0.027, 0.028, 0.031), 0.50, 0.62,
                                  brush_scale=(60.0, 60.0, 60.0), bump_str=0.025),
        'rotor': make_rotor_mat(),
        'caliper': make_simple_mat('BrakeCaliperGold', (0.84, 0.48, 0.055), metallic=0.74, roughness=0.18),
        'grille': make_simple_mat('GrilleDarkMetal', (0.028, 0.030, 0.035), metallic=0.58, roughness=0.40),
        'led_head': make_simple_mat('LEDHeadlight', (0.94, 0.97, 1.0), roughness=0.08,
                                    emission_color=(0.88, 0.95, 1.0), emission_strength=22.0),
        'led_tail': make_simple_mat('LEDTaillight', (0.65, 0.02, 0.01), roughness=0.08,
                                    emission_color=(1.0, 0.036, 0.016), emission_strength=24.0),
        'led_halo': make_simple_mat('TurntableHaloLED', (0.85, 0.91, 1.0), roughness=0.15,
                                    emission_color=(0.80, 0.88, 1.0), emission_strength=4.6),
        'concrete': make_concrete_mat('BrushedConcreteTurntable', (0.046, 0.048, 0.054),
                                      (0.108, 0.112, 0.120), 0.21, 0.44,
                                      brush_scale=(2.2, 34.0, 4.0), bump_str=0.042),
        'turntable_rim': make_simple_mat('TurntableAluminumRim', (0.28, 0.30, 0.34), metallic=0.92, roughness=0.22),
        'studio_cyc': make_concrete_mat('StudioCyclorama', (0.018, 0.020, 0.025),
                                        (0.036, 0.039, 0.046), 0.56, 0.72,
                                        brush_scale=(1.0, 1.0, 1.0), bump_str=0.022),
        'softbox': make_simple_mat('SoftboxDiffuser', (1.0, 1.0, 1.0), roughness=0.2,
                                   emission_color=(0.96, 0.98, 1.0), emission_strength=7.5),
    }


# ---------------------------------------------------------------------------
# Parametric Sports Coupe Surface Definition
# ---------------------------------------------------------------------------
CURVE_Z_CENTER = [
    (-2.14, 0.886), (-2.04, 0.876), (-1.78, 0.888), (-1.34, 0.896),
    (-0.78, 0.876), (-0.25, 0.848), (0.30, 0.822), (0.64, 0.798),
    (0.98, 0.742), (1.34, 0.692), (1.76, 0.625), (2.02, 0.562),
    (2.16, 0.506), (2.24, 0.462),
]
CURVE_Z_CREST = [
    (-2.14, 0.880), (-2.00, 0.900), (-1.74, 0.930), (-1.34, 0.954),
    (-0.82, 0.916), (-0.30, 0.862), (0.24, 0.834), (0.64, 0.824),
    (0.98, 0.824), (1.34, 0.832), (1.72, 0.768), (1.98, 0.665),
    (2.14, 0.566), (2.24, 0.478),
]
CURVE_X_CREST = [
    (-2.14, 0.68), (-1.94, 0.74), (-1.34, 0.79), (-0.75, 0.77),
    (0.00, 0.76), (0.72, 0.75), (1.34, 0.76), (1.82, 0.73),
    (2.08, 0.65), (2.24, 0.46),
]
CURVE_X_WAIST = [
    (-2.14, 0.82), (-1.98, 0.90), (-1.74, 0.960), (-1.34, 0.992),
    (-0.86, 0.960), (-0.42, 0.896), (0.08, 0.876), (0.62, 0.895),
    (0.96, 0.932), (1.34, 0.956), (1.74, 0.936), (1.98, 0.892),
    (2.14, 0.785), (2.24, 0.565),
]
CURVE_Z_BASE = [
    (-2.14, 0.360), (-1.98, 0.255), (-1.84, 0.175), (-1.762, 0.155),
    (-0.910, 0.146), (0.00, 0.141), (0.928, 0.138), (1.752, 0.148),
    (1.96, 0.156), (2.10, 0.186), (2.18, 0.258), (2.24, 0.365),
]


def eval_z_low(y):
    """Bottom edge of outer body panel including crisp circular front/rear wheel arches."""
    if Y_R - R_ARCH_R <= y <= Y_R + R_ARCH_R:
        dy = y - Y_R
        return R_TIRE_R + math.sqrt(max(0.0, R_ARCH_R * R_ARCH_R - dy * dy))
    if -1.762 < y < Y_R - R_ARCH_R:
        t = (y - (-1.762)) / ((Y_R - R_ARCH_R) - (-1.762))
        return lerp(0.155, R_TIRE_R, t)
    if Y_R + R_ARCH_R < y < -0.910:
        t = (y - (Y_R + R_ARCH_R)) / (-0.910 - (Y_R + R_ARCH_R))
        return lerp(R_TIRE_R, 0.146, t)

    if Y_F - R_ARCH_F <= y <= Y_F + R_ARCH_F:
        dy = y - Y_F
        return R_TIRE_F + math.sqrt(max(0.0, R_ARCH_F * R_ARCH_F - dy * dy))
    if 0.928 < y < Y_F - R_ARCH_F:
        t = (y - 0.928) / ((Y_F - R_ARCH_F) - 0.928)
        return lerp(0.138, R_TIRE_F, t)
    if Y_F + R_ARCH_F < y < 1.752:
        t = (y - (Y_F + R_ARCH_F)) / (1.752 - (Y_F + R_ARCH_F))
        return lerp(R_TIRE_F, 0.148, t)

    return eval_spline(CURVE_Z_BASE, y)


def apply_plan_sweep(x, y, x_ref):
    """Wrap nose and tail cleanly backward/forward toward the outer corners (monotonic in Y)."""
    u = clamp(abs(x) / max(x_ref, 0.12), 0.0, 1.0)
    if y > 1.76:
        y -= 0.22 * smoothstep(1.76, 2.24, y) * (u ** 2.0)
    elif y < -1.78:
        y += 0.14 * smoothstep(-1.78, -2.14, y) * (u ** 2.0)
    return y


def body_section_points(y):
    """Return 12 (x, y_swept, z) cross-section points on right half (+X) at station y."""
    zc = eval_spline(CURVE_Z_CENTER, y)
    zcr = eval_spline(CURVE_Z_CREST, y)
    xcr = eval_spline(CURVE_X_CREST, y)
    xw = eval_spline(CURVE_X_WAIST, y)
    zlow = eval_z_low(y)

    # Subtle hood power bulge
    dome = 0.022 * smoothstep(0.65, 1.15, y) * (1.0 - smoothstep(1.62, 2.08, y))
    # Subtle rear ducktail kick
    duck = 0.018 * smoothstep(-1.92, -2.14, y)
    zc += duck

    # Beveled wheel-arch fender flares
    flare_f = 0.024 * math.exp(-((y - Y_F) / 0.34) ** 2)
    flare_r = 0.032 * math.exp(-((y - Y_R) / 0.37) ** 2)
    flare = max(flare_f, flare_r)

    # Concave Coke-bottle side door scallop feeding rear intake
    scoop = 0.056 * smoothstep(0.66, 0.12, y) * (1.0 - smoothstep(-0.74, -0.96, y))
    # Lower rocker taper
    xlip = xw + flare * 0.35 - 0.032 * (1.0 - min(1.0, flare / 0.020))

    dz = max(0.055, zcr - zlow)
    bh_in = min(0.014, 0.14 * dz)
    bh_out = min(0.038, 0.34 * dz)
    rem = dz - bh_out
    z_mlo = zlow + bh_out + 0.28 * rem
    z_mhi = zlow + bh_out + 0.68 * rem

    raw = [
        (0.0, zc + dome),
        (0.26 * xcr, zc + 0.07 * (zcr - zc) + 0.62 * dome),
        (0.56 * xcr, zc + 0.22 * (zcr - zc)),
        (0.82 * xcr, zc + 0.72 * (zcr - zc)),
        (xcr, zcr),
        (lerp(xcr, xw, 0.56), lerp(zcr, z_mhi, 0.42) + 0.010 * (dz / 0.45)),
        (xw + flare * 0.48, z_mhi),
        (xw - scoop + flare * 0.88, z_mlo),
        (xlip + 0.015 + flare * 0.42, zlow + bh_out),
        (xlip + 0.004, zlow + bh_in),
        (xlip - 0.014, zlow),
        (max(0.0, xlip - 0.068), zlow + 0.008),
    ]
    return [Vector((max(0.0, x), apply_plan_sweep(x, y, xw), z)) for x, z in raw]


def sample_body(y, s_idx):
    """Evaluate smooth position and outward unit normal on the right body shell."""
    def _eval(yy, ss):
        pts = body_section_points(yy)
        ss = clamp(ss, 0.0, len(pts) - 1.0001)
        i = int(ss)
        return pts[i].lerp(pts[i + 1], ss - i)

    p = _eval(y, s_idx)
    py = _eval(clamp(y + 0.015, -2.14, 2.24), s_idx) - _eval(clamp(y - 0.015, -2.14, 2.24), s_idx)
    ps = _eval(y, clamp(s_idx + 0.08, 0.0, 11.0)) - _eval(y, clamp(s_idx - 0.08, 0.0, 11.0))
    n = ps.cross(py)
    if n.length < 1e-7:
        n = Vector((0, 0, 1))
    else:
        n.normalize()
    return p, n


# ---------------------------------------------------------------------------
# Greenhouse Cabin Parametric Surface
# ---------------------------------------------------------------------------
CAB_Z_RAIL = [
    (-1.82, 0.865), (-1.45, 0.995), (-0.98, 1.132), (-0.50, 1.204),
    (-0.08, 1.184), (0.28, 1.025), (0.64, 0.768),
]
CAB_Z_BASE = [
    (-1.82, 0.835), (-1.34, 0.860), (-0.78, 0.840), (-0.25, 0.805),
    (0.30, 0.780), (0.64, 0.740),
]
CAB_X_RAIL = [
    (-1.82, 0.36), (-1.40, 0.44), (-0.92, 0.515), (-0.42, 0.560),
    (-0.04, 0.556), (0.34, 0.585), (0.64, 0.645),
]
CAB_X_BASE = [
    (-1.82, 0.44), (-1.34, 0.58), (-0.75, 0.695), (-0.18, 0.735),
    (0.32, 0.720), (0.64, 0.680),
]


def sample_cabin(y, u):
    """Evaluate teardrop greenhouse half-surface (+X); u=0 center, u=0.55 rail, u=1 beltline."""
    zr = eval_spline(CAB_Z_RAIL, y)
    zb = eval_spline(CAB_Z_BASE, y)
    xr = eval_spline(CAB_X_RAIL, y)
    xb = eval_spline(CAB_X_BASE, y)
    crown = 0.048 * smoothstep(-1.82, -1.15, y) * (1.0 - smoothstep(0.18, 0.64, y)) + 0.010

    if u <= 0.55:
        w = u / 0.55
        x = xr * w
        z = zr + crown * (1.0 - w ** 2.15)
    else:
        w = (u - 0.55) / 0.45
        bulge = 0.028 * math.sin(math.pi * w) * smoothstep(-1.78, -1.0, y) * (1.0 - smoothstep(0.35, 0.64, y))
        x = lerp(xr, xb, w) + bulge
        z = lerp(zr, zb, w)

    # Plan-view wrap on raked windshield and fastback rear glass
    uf = clamp(u, 0.0, 1.0)
    yw = y - 0.095 * smoothstep(-0.08, 0.64, y) * (uf ** 1.9)
    yw += 0.055 * smoothstep(-1.10, -1.82, y) * (uf ** 1.9)
    return Vector((x, yw, z))


def sample_cabin_normal(y, u):
    py = sample_cabin(clamp(y + 0.015, -1.82, 0.64), u) - sample_cabin(clamp(y - 0.015, -1.82, 0.64), u)
    pu = sample_cabin(y, clamp(u + 0.02, 0.0, 1.0)) - sample_cabin(y, clamp(u - 0.02, 0.0, 1.0))
    n = pu.cross(py)
    return n.normalized() if n.length > 1e-7 else Vector((0, 0, 1))


# ---------------------------------------------------------------------------
# Car Component Builders
# ---------------------------------------------------------------------------
def build_chassis_body(mats, parent):
    rear_arch = [Y_R + R_ARCH_R * math.cos(math.pi * (1.0 - k / 12.0)) for k in range(13)]
    front_arch = [Y_F + R_ARCH_F * math.cos(math.pi * (1.0 - k / 12.0)) for k in range(13)]
    ys = (
        [-2.14, -2.115, -2.06, -1.96, -1.85, -1.775, -1.762, -1.749]
        + rear_arch
        + [-0.931, -0.910, -0.84, -0.70, -0.52, -0.32, -0.10, 0.12, 0.34, 0.56, 0.76, 0.89, 0.928, 0.946]
        + front_arch
        + [1.733, 1.752, 1.785, 1.88, 1.99, 2.09, 2.17, 2.215, 2.24]
    )

    bm = bmesh.new()
    grid = [[bm.verts.new(p) for p in body_section_points(y)] for y in ys]

    # Rear & front lip return rings for solid sheet-metal thickness under Subsurf
    def _inset_ring(pts, dy_shift, dz_drop, dx_in):
        out = []
        for idx, p in enumerate(pts):
            nx = 0.0 if idx == 0 else max(0.0, p.x - dx_in * smoothstep(1.0, 8.0, idx))
            nz = p.z - dz_drop * (1.0 - smoothstep(4.0, 10.0, idx))
            out.append(bm.verts.new((nx, p.y + dy_shift, nz)))
        return out

    rear_pts = body_section_points(ys[0])
    front_pts = body_section_points(ys[-1])
    grid.insert(0, _inset_ring(rear_pts, 0.036, 0.016, 0.022))
    grid.append(_inset_ring(front_pts, -0.042, 0.014, 0.022))

    rows, cols = len(grid), len(grid[0])
    for i in range(rows - 1):
        for j in range(cols - 1):
            safe_face(bm, (grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j]))

    obj = make_mesh_obj('CoupeChassis', bm, mats['paint'], parent)
    add_mirror(obj)
    add_subsurf(obj, levels=2, render_levels=2)
    return obj


def build_underbody_and_liners(mats, parent):
    bm = bmesh.new()
    # Flat dark center spine (safely inboard of all 4 tires) + wide mid-cabin floor
    floor_segs = [
        (-2.06, 0.56), (-0.90, 0.56), (-0.86, 0.85),
        (0.86, 0.85), (0.90, 0.56), (2.06, 0.56),
    ]
    z0, z1 = 0.146, 0.215
    for i in range(len(floor_segs) - 1):
        ya, xa = floor_segs[i]
        yb, xb = floor_segs[i + 1]
        pts_in = [[(0.0, ya, z0), (xa, ya, z0)], [(0.0, yb, z0), (xb, yb, z0)]]
        pts_out = [[(0.0, ya, z1), (xa, ya, z1)], [(0.0, yb, z1), (xb, yb, z1)]]
        add_solid_patch(bm, pts_in, pts_out, cap_j0=False)

    # Inner dark wheel-well liner tubs (clamped safely below hood/fender valley)
    for y_c, z_c, r_arch, x_in, x_out, z_cap in (
        (Y_F, R_TIRE_F, R_ARCH_F, 0.605, 0.905, 0.738),
        (Y_R, R_TIRE_R, R_ARCH_R, 0.580, 0.938, 0.785),
    ):
        r_tub = r_arch + 0.014
        arc_in, arc_out = [], []
        for k in range(19):
            ang = lerp(-0.36, math.pi + 0.36, k / 18.0)
            yy = y_c + r_tub * math.cos(ang)
            zz = clamp(z_c + r_tub * math.sin(ang), 0.148, z_cap)
            arc_in.append(bm.verts.new((x_in, yy, zz)))
            arc_out.append(bm.verts.new((x_out, yy, zz)))
        for k in range(18):
            safe_face(bm, (arc_in[k], arc_in[k + 1], arc_out[k + 1], arc_out[k]))
        # Solid vertical inner bulkhead disc closing the wheel well
        center_v = bm.verts.new((x_in, y_c, z_c - 0.12))
        for k in range(18):
            safe_face(bm, (center_v, arc_in[k + 1], arc_in[k]))

    obj = make_mesh_obj('UnderbodyAndLiners', bm, mats['trim'], parent, smooth=False)
    add_mirror(obj)
    return obj


def build_greenhouse(mats, parent):
    # 1. Tinted glass teardrop canopy
    ys = [lerp(-1.82, 0.64, i / 28.0) for i in range(29)]
    us = [lerp(0.0, 1.0, j / 16.0) for j in range(17)]
    pts_out, pts_in = [], []
    for y in ys:
        ro, ri = [], []
        for u in us:
            p = sample_cabin(y, u)
            n = sample_cabin_normal(y, u)
            po = p
            pi = p - n * 0.010
            if u == 0.0:
                po = Vector((0.0, po.y, po.z))
                pi = Vector((0.0, pi.y, pi.z))
            ro.append(po)
            ri.append(pi)
        pts_out.append(ro)
        pts_in.append(ri)

    bm_g = bmesh.new()
    add_solid_patch(bm_g, pts_in, pts_out, cap_j0=False)
    glass = make_mesh_obj('GreenhouseGlass', bm_g, mats['glass'], parent)
    add_mirror(glass)
    add_subsurf(glass, levels=1, render_levels=2)

    # 2. Crimson A-pillar -> Cant Rail -> C-pillar flying buttress arch
    py_s = [lerp(-1.82, 0.60, i / 26.0) for i in range(27)]
    pi_grid, po_grid = [], []
    for y in py_s:
        buttress = smoothstep(-0.88, -1.68, y)
        u0 = lerp(0.475, 0.435, buttress)
        u1 = lerp(0.615, 0.810, buttress)
        thick = lerp(0.018, 0.030, buttress)
        ri, ro = [], []
        for j in range(5):
            u = lerp(u0, u1, j / 4.0)
            p = sample_cabin(y, u)
            n = sample_cabin_normal(y, u)
            crown_t = thick * (0.65 + 0.35 * math.sin(math.pi * j / 4.0))
            ri.append(p - n * 0.002)
            ro.append(p + n * crown_t)
        pi_grid.append(ri)
        po_grid.append(ro)

    bm_p = bmesh.new()
    add_solid_patch(bm_p, pi_grid, po_grid)
    pillars = make_mesh_obj('RoofPillars', bm_p, mats['paint'], parent)
    add_mirror(pillars)
    add_subsurf(pillars, levels=1, render_levels=2)

    # 3. Piano-black panoramic roof panel
    ry_s = [lerp(-0.92, -0.04, i / 12.0) for i in range(13)]
    ru_s = [lerp(0.0, 0.495, j / 8.0) for j in range(9)]
    r_in, r_out = [], []
    for y in ry_s:
        ri, ro = [], []
        for u in ru_s:
            p = sample_cabin(y, u)
            n = sample_cabin_normal(y, u)
            p0, p1 = p + n * 0.002, p + n * 0.015
            if u == 0.0:
                p0.x = p1.x = 0.0
            ri.append(p0)
            ro.append(p1)
        r_in.append(ri)
        r_out.append(ro)
    bm_r = bmesh.new()
    add_solid_patch(bm_r, r_in, r_out, cap_j0=False)
    roof = make_mesh_obj('PanoramicRoof', bm_r, mats['gloss_black'], parent)
    add_mirror(roof)
    add_subsurf(roof, levels=1, render_levels=2)

    # 4. Satin-black B-pillar divider + lower side window beltline molding + rear louvers
    bm_t = bmesh.new()
    bi, bo = [], []
    for y in (-0.52, -0.47, -0.42):
        ri, ro = [], []
        for j in range(6):
            u = lerp(0.56, 1.0, j / 5.0)
            p, n = sample_cabin(y, u), sample_cabin_normal(y, u)
            ri.append(p + n * 0.001)
            ro.append(p + n * 0.011)
        bi.append(ri)
        bo.append(ro)
    add_solid_patch(bm_t, bi, bo)

    # Lower window trim molding
    mi, mo = [], []
    for i in range(18):
        y = lerp(-1.46, 0.56, i / 17.0)
        ri, ro = [], []
        for u in (0.935, 0.995):
            p, n = sample_cabin(y, u), sample_cabin_normal(y, u)
            ri.append(p)
            ro.append(p + n * 0.011)
        mi.append(ri)
        mo.append(ro)
    add_solid_patch(bm_t, mi, mo)

    # Slanted rear fastback engine-cover louvers
    for y_l in (-1.08, -1.26, -1.44, -1.62):
        li, lo = [], []
        for dy, dz in ((-0.045, 0.004), (0.045, 0.022)):
            ri, ro = [], []
            for j in range(6):
                u = lerp(0.0, 0.41, j / 5.0)
                p = sample_cabin(y_l + dy, u)
                p0 = Vector((0.0 if j == 0 else p.x, p.y, p.z + dz - 0.008))
                p1 = Vector((0.0 if j == 0 else p.x, p.y, p.z + dz))
                ri.append(p0)
                ro.append(p1)
            li.append(ri)
            lo.append(ro)
        add_solid_patch(bm_t, li, lo, cap_j0=False)

    trim = make_mesh_obj('GreenhouseTrim', bm_t, mats['trim'], parent)
    add_mirror(trim)
    add_bevel(trim, width=0.003, segments=1)

    # 5. Dark interior silhouette (seats, headrests, dashboard) for realistic tint depth
    bm_i = bmesh.new()
    # Seat backs & bolsters (right side, mirrored to left)
    bmesh.ops.create_cube(
        bm_i, size=1.0,
        matrix=Matrix.Translation((0.33, -0.34, 0.78))
        @ Matrix.Rotation(math.radians(-20.0), 4, 'X')
        @ Matrix.Diagonal((0.40, 0.13, 0.52, 1.0)),
    )
    bmesh.ops.create_cube(
        bm_i, size=1.0,
        matrix=Matrix.Translation((0.33, -0.44, 1.02))
        @ Matrix.Rotation(math.radians(-14.0), 4, 'X')
        @ Matrix.Diagonal((0.23, 0.10, 0.17, 1.0)),
    )
    # Dashboard cowl
    bmesh.ops.create_cube(
        bm_i, size=1.0,
        matrix=Matrix.Translation((0.32, 0.30, 0.77))
        @ Matrix.Diagonal((0.64, 0.38, 0.18, 1.0)),
    )
    interior = make_mesh_obj('CabinInterior', bm_i, mats['interior'], parent)
    add_mirror(interior)
    add_bevel(interior, width=0.03, segments=2)

    # Steering wheel on left driver side
    bm_sw = bmesh.new()
    sw_pts = [
        Vector((-0.34 + 0.145 * math.cos(a), 0.12 + 0.04 * math.sin(a), 0.85 + 0.140 * math.sin(a)))
        for a in (2.0 * math.pi * k / 21.0 for k in range(22))
    ]
    add_tube(bm_sw, sw_pts, 0.015, 0.015, sides=8, cap_start=False, cap_end=False)
    make_mesh_obj('SteeringWheel', bm_sw, mats['interior'], parent)


def build_front_aero_and_grille(mats, parent):
    # 1. Aggressive beveled carbon front splitter + outer corner winglet endplates
    bm_s = bmesh.new()
    nu, nv = 12, 6
    pi, po = [], []
    for i in range(nu):
        u = i / (nu - 1.0)
        x = u * 0.905
        y_front = 2.305 - 0.275 * (u ** 2.0)
        y_back = 1.775
        ri, ro = [], []
        for j in range(nv):
            v = j / (nv - 1.0)
            y = lerp(y_back, y_front, v)
            z_b = 0.112 + 0.008 * (u ** 2.2)
            thick = lerp(0.034, 0.020, v)
            ri.append(Vector((x, y, z_b)))
            ro.append(Vector((x, y, z_b + thick)))
        pi.append(ri)
        po.append(ro)
    add_solid_patch(bm_s, pi, po, cap_i0=False)

    # Outer front splitter vertical aero endplate flick
    ep_in, ep_out = [], []
    for y, z_top in ((1.79, 0.245), (1.92, 0.215), (2.03, 0.165)):
        ep_in.append([Vector((0.892, y, 0.118)), Vector((0.892, y, z_top))])
        ep_out.append([Vector((0.912, y, 0.118)), Vector((0.912, y, z_top))])
    add_solid_patch(bm_s, ep_in, ep_out)

    # Twin recessed carbon hood extractor vents
    for s_off in (0.0,):
        vi, vo = [], []
        for i in range(6):
            y = lerp(1.16, 1.50, i / 5.0)
            taper = 1.0 - 0.30 * (i / 5.0)
            ri, ro = [], []
            for j in range(4):
                s_idx = lerp(1.18, 1.18 + 0.95 * taper, j / 3.0)
                p, n = sample_body(y, s_idx)
                ri.append(p - n * 0.004)
                ro.append(p + n * (0.005 if j in (0, 3) or i in (0, 5) else 0.002))
            vi.append(ri)
            vo.append(ro)
        add_solid_patch(bm_s, vi, vo)
        for y_slat in (1.24, 1.32, 1.40):
            pts = [sample_body(y_slat, lerp(1.22, 1.98, k / 5.0)) for k in range(6)]
            add_tube(bm_s, [p + n * 0.007 for p, n in pts], 0.008, 0.004, sides=6)

    splitter = make_mesh_obj('FrontSplitterAndVents', bm_s, mats['carbon'], parent)
    add_mirror(splitter)
    add_bevel(splitter, width=0.005, segments=2)

    # 2. Recessed front air dam grille bulkhead & crisp horizontal intake slats
    bm_g = bmesh.new()
    gi, go = [], []
    for i in range(13):
        u = i / 12.0
        x = u * 0.80
        y_face = 2.155 - 0.225 * (u ** 2.0)
        z_hi = lerp(0.455, 0.315, u ** 1.6)
        ri, ro = [], []
        for z in (0.132, z_hi):
            ri.append(Vector((x, y_face - 0.14, z)))
            ro.append(Vector((x, y_face, z)))
        gi.append(ri)
        go.append(ro)
    add_solid_patch(bm_g, gi, go, cap_i0=False)

    # Horizontal metallic aero intake bars
    for z_bar in (0.185, 0.242, 0.298, 0.352):
        u_max = 0.96 if z_bar < 0.30 else 0.78
        pts = [
            Vector((u * 0.78, 2.185 - 0.225 * (u ** 2.0), z_bar))
            for u in (lerp(0.0, u_max, k / 10.0) for k in range(11))
        ]
        add_tube(bm_g, pts, 0.016, 0.006, sides=6, cap_start=False)

    # Vertical intake divider fangs
    for x_f, y_f in ((0.44, 2.11), (0.64, 2.04)):
        bmesh.ops.create_cube(
            bm_g, size=1.0,
            matrix=Matrix.Translation((x_f, y_f, 0.245))
            @ Matrix.Rotation(math.radians(-12.0), 4, 'Z')
            @ Matrix.Diagonal((0.022, 0.12, 0.21, 1.0)),
        )

    grille = make_mesh_obj('FrontGrille', bm_g, mats['grille'], parent)
    add_mirror(grille)
    add_bevel(grille, width=0.003, segments=1)


def build_side_details(mats, parent):
    # 1. Tapered carbon side skirts + rear upturned aero fin + side intake scoop blade
    bm_sk = bmesh.new()
    si, so = [], []
    for i in range(14):
        t = i / 13.0
        y = lerp(-0.915, 0.915, t)
        xw = eval_spline(CURVE_X_WAIST, y)
        flare = 0.024 * math.exp(-((y - (-0.86)) / 0.22) ** 2)
        x_out = xw - 0.002 + flare
        x_in = x_out - 0.13
        z_bot = lerp(0.118, 0.112, t)
        si.append([Vector((x_in, y, z_bot)), Vector((x_out, y, z_bot))])
        so.append([Vector((x_in, y, z_bot + 0.032)), Vector((x_out, y, z_bot + 0.026))])
    add_solid_patch(bm_sk, si, so)

    # Upturned mini aero blade just ahead of rear wheel
    fi, fo = [], []
    for y, zt in ((-0.915, 0.245), (-0.79, 0.195), (-0.64, 0.145)):
        xw = eval_spline(CURVE_X_WAIST, y) + 0.008
        fi.append([Vector((xw - 0.016, y, 0.120)), Vector((xw - 0.016, y, zt))])
        fo.append([Vector((xw + 0.006, y, 0.120)), Vector((xw + 0.006, y, zt))])
    add_solid_patch(bm_sk, fi, fo)

    # Sculpted rear flank side air-intake dark carbon insert
    ii, io = [], []
    for i in range(7):
        y = lerp(-0.88, -0.58, i / 6.0)
        span = smoothstep(-0.56, -0.78, y)
        ri, ro = [], []
        for j in range(5):
            s_idx = lerp(6.85 - 0.55 * span, 7.65 + 0.35 * span, j / 4.0)
            p, n = sample_body(y, s_idx)
            ri.append(p - n * 0.005)
            ro.append(p + n * (0.014 if i == 0 else 0.007))
        ii.append(ri)
        io.append(ro)
    add_solid_patch(bm_sk, ii, io)

    # Flush satin door handle strip
    hi, ho = [], []
    for i in range(4):
        y = lerp(-0.38, -0.22, i / 3.0)
        ri, ro = [], []
        for s_idx in (5.75, 5.95):
            p, n = sample_body(y, s_idx)
            ri.append(p - n * 0.002)
            ro.append(p + n * 0.007)
        hi.append(ri)
        ho.append(ro)
    add_solid_patch(bm_sk, hi, ho)

    # Aerodynamic side mirror stalk
    stalk_pts = [
        Vector((0.80, 0.40, 0.785)),
        Vector((0.91, 0.35, 0.835)),
        Vector((1.00, 0.30, 0.885)),
    ]
    add_tube(bm_sk, stalk_pts, [0.024, 0.018, 0.014], [0.010, 0.009, 0.008], sides=8)

    skirts = make_mesh_obj('SideAeroAndStalks', bm_sk, mats['carbon'], parent)
    add_mirror(skirts)
    add_bevel(skirts, width=0.004, segments=2)

    # 2. Sculpted crimson teardrop side mirror cap
    bm_m = bmesh.new()
    m_pts = [
        Vector((0.945, 0.305, 0.892)),
        Vector((1.015, 0.295, 0.902)),
        Vector((1.085, 0.275, 0.900)),
        Vector((1.125, 0.258, 0.893)),
    ]
    add_tube(bm_m, m_pts, [0.042, 0.058, 0.048, 0.022], [0.026, 0.037, 0.031, 0.016], sides=12)
    mirror_cap = make_mesh_obj('SideMirrorCaps', bm_m, mats['paint'], parent)
    add_mirror(mirror_cap)
    add_subsurf(mirror_cap, levels=1, render_levels=2)


def build_rear_aero_and_exhaust(mats, parent):
    # 1. Recessed piano-black rear fascia panel + subtle license-plate pocket
    bm_f = bmesh.new()
    fi, fo = [], []
    for i in range(15):
        u = i / 14.0
        x = u * 0.812
        y_back = -2.116 + 0.14 * (u ** 2.0)
        z_hi = lerp(0.866, 0.858, u ** 2)
        z_lo = lerp(0.352, 0.335, u ** 2)
        fi.append([Vector((x, y_back + 0.12, z_lo)), Vector((x, y_back + 0.12, z_hi))])
        fo.append([Vector((x, y_back, z_lo)), Vector((x, y_back, z_hi))])
    add_solid_patch(bm_f, fi, fo, cap_i0=False)
    fascia = make_mesh_obj('RearFascia', bm_f, mats['gloss_black'], parent)
    add_mirror(fascia)

    # 2. Aggressive multi-fin carbon rear diffuser
    bm_d = bmesh.new()
    di, do = [], []
    for i in range(15):
        u = i / 14.0
        x = u * 0.805
        y_aft = -2.205 + 0.155 * (u ** 2.0)
        ri, ro = [], []
        for j in range(6):
            v = j / 5.0
            y = lerp(-1.82, y_aft, v)
            z = lerp(0.142, 0.348 - 0.045 * (u ** 2), v ** 1.35)
            ri.append(Vector((x, y, z)))
            ro.append(Vector((x, y, z + 0.032)))
        di.append(ri)
        do.append(ro)
    add_solid_patch(bm_d, di, do, cap_i0=False)

    # Upper diffuser frame bar
    bar_pts = [
        Vector((u * 0.80, -2.165 + 0.145 * (u ** 2.0), 0.365 - 0.03 * (u ** 2)))
        for u in (k / 12.0 for k in range(13))
    ]
    add_tube(bm_d, bar_pts, 0.022, 0.015, sides=6, cap_start=False)

    # 6 sharp vertical diffuser strake fins (3 per side, mirrored)
    for x_fin in (0.145, 0.365, 0.675):
        u = x_fin / 0.805
        y_aft = -2.215 + 0.155 * (u ** 2.0)
        z_hi = 0.352 - 0.042 * (u ** 2)
        li, lo = [], []
        for v in (0.0, 0.45, 0.82, 1.0):
            y = lerp(-1.85, y_aft, v)
            zt = lerp(0.165, z_hi, v ** 1.25)
            zb = lerp(0.132, 0.148 + 0.02 * u, v)
            li.append([Vector((x_fin - 0.008, y, zb)), Vector((x_fin - 0.008, y, zt))])
            lo.append([Vector((x_fin + 0.008, y, zb)), Vector((x_fin + 0.008, y, zt))])
        add_solid_patch(bm_d, li, lo)

    # 3. Swan-neck carbon rear GT wing (inverted downforce airfoil)
    nx_w, np_w = 13, 18
    w_rings = []
    for i in range(nx_w):
        u = i / (nx_w - 1.0)
        x = u * 0.815
        y_le = -2.00 - 0.055 * (u ** 1.8)
        chord = 0.245 - 0.032 * (u ** 1.6)
        z_c = 1.042 - 0.024 * (u ** 2.0)
        pitch = math.radians(6.5)  # nose-down downforce angle
        cp, sp = math.cos(pitch), math.sin(pitch)
        ring = []
        for k in range(np_w):
            th = 2.0 * math.pi * k / np_w
            cx = 0.5 * (1.0 - math.cos(th))  # 0 at leading edge, 1 at trailing edge
            thick = 0.115 * chord * (
                0.2969 * math.sqrt(max(cx, 1e-6)) - 0.126 * cx - 0.3516 * cx ** 2
                + 0.2843 * cx ** 3 - 0.1015 * cx ** 4
            ) * 3.8
            camber = -0.048 * chord * math.sin(math.pi * cx)  # inverted wing camber
            ly = -cx * chord
            lz = camber + (thick if math.sin(th) >= 0.0 else -thick)
            ry = ly * cp - lz * sp
            rz = ly * sp + lz * cp
            ring.append(bm_d.verts.new((x, y_le + ry, z_c + rz)))
        w_rings.append(ring)
    for i in range(nx_w - 1):
        r0, r1 = w_rings[i], w_rings[i + 1]
        for k in range(np_w):
            kn = (k + 1) % np_w
            safe_face(bm_d, (r0[k], r0[kn], r1[kn], r1[k]))
    safe_face(bm_d, w_rings[-1])

    # Swan-neck uprights clamping onto top of wing
    pylon_pts = [
        Vector((0.285, -1.89, 0.852)),
        Vector((0.285, -1.93, 0.950)),
        Vector((0.285, -1.97, 1.038)),
        Vector((0.285, -2.025, 1.074)),
        Vector((0.285, -2.095, 1.068)),
        Vector((0.285, -2.125, 1.032)),
    ]
    add_tube(bm_d, pylon_pts, 0.010, [0.026, 0.022, 0.018, 0.015, 0.014, 0.016], sides=8,
             up_hint=Vector((0, 1, 0)))

    diffuser_wing = make_mesh_obj('RearDiffuserAndWing', bm_d, mats['carbon'], parent)
    add_mirror(diffuser_wing)
    add_bevel(diffuser_wing, width=0.003, segments=1)

    # Sculpted crimson GT wing endplates
    bm_ep = bmesh.new()
    ep_loop = [
        (-1.99, 0.968), (-2.06, 0.955), (-2.28, 0.985),
        (-2.30, 1.072), (-2.04, 1.062),
    ]
    v_in = [bm_ep.verts.new((0.808, y, z)) for y, z in ep_loop]
    v_out = [bm_ep.verts.new((0.828, y, z)) for y, z in ep_loop]
    safe_face(bm_ep, list(reversed(v_in)))
    safe_face(bm_ep, v_out)
    for k in range(len(ep_loop)):
        kn = (k + 1) % len(ep_loop)
        safe_face(bm_ep, (v_in[k], v_in[kn], v_out[kn], v_out[k]))
    endplates = make_mesh_obj('WingEndplates', bm_ep, mats['paint'], parent, smooth=False)
    add_mirror(endplates)
    add_bevel(endplates, width=0.004, segments=2)

    # 4. Quad brushed-titanium thin-walled exhaust tips + dark inner cores
    bm_ex = bmesh.new()
    bm_core = bmesh.new()
    for x_ex, y_shift in ((0.465, 0.0), (0.575, 0.022)):
        r_out, r_in = 0.043, 0.036
        y0, y1 = -2.06 + y_shift, -2.215 + y_shift
        segs = 28
        rings = []
        for y, r in ((y0, r_out), (y1 + 0.008, r_out), (y1, r_out - 0.003), (y1, r_in), (y0, r_in)):
            rings.append([
                bm_ex.verts.new((
                    x_ex + r * math.cos(2.0 * math.pi * s / segs),
                    y + 0.012 * math.sin(2.0 * math.pi * s / segs),  # slash-cut tip
                    0.278 + r * math.sin(2.0 * math.pi * s / segs),
                ))
                for s in range(segs)
            ])
        for ri in range(len(rings) - 1):
            for s in range(segs):
                sn = (s + 1) % segs
                safe_face(bm_ex, (rings[ri][s], rings[ri][sn], rings[ri + 1][sn], rings[ri + 1][s]))
        core_ring = [
            bm_core.verts.new((
                x_ex + r_in * 0.98 * math.cos(2.0 * math.pi * s / segs),
                y0 + 0.02,
                0.278 + r_in * 0.98 * math.sin(2.0 * math.pi * s / segs),
            ))
            for s in range(segs)
        ]
        safe_face(bm_core, core_ring)

    ex_obj = make_mesh_obj('QuadExhaustTips', bm_ex, mats['chrome'], parent)
    add_mirror(ex_obj)
    core_obj = make_mesh_obj('ExhaustCores', bm_core, mats['trim'], parent, smooth=False)
    add_mirror(core_obj)


def build_lighting_blades(mats, parent):
    # 1. Recessed glossy-black headlight housings flush on sculpted front fenders
    bm_hl_bg = bmesh.new()
    hi, ho = [], []
    for i in range(10):
        t = i / 9.0
        y = lerp(1.77, 2.14, t)
        s0 = lerp(4.15, 2.60, t ** 0.85)
        s1 = lerp(4.92, 4.45, t)
        ri, ro = [], []
        for j in range(6):
            s = lerp(s0, s1, j / 5.0)
            p, n = sample_body(y, s)
            edge = 0.0 if (i in (0, 9) or j in (0, 5)) else 1.0
            ri.append(p - n * 0.004)
            ro.append(p + n * (0.002 + 0.005 * edge))
        hi.append(ri)
        ho.append(ro)
    add_solid_patch(bm_hl_bg, hi, ho)
    hl_bg = make_mesh_obj('HeadlightHousings', bm_hl_bg, mats['gloss_black'], parent)
    add_mirror(hl_bg)
    add_subsurf(hl_bg, levels=1, render_levels=1)

    # 2. Glowing LED razor-blade DRLs + triple jewel projector cubes
    bm_hl = bmesh.new()
    drl_spec = [
        (2.125, 2.75), (2.105, 3.30), (2.075, 3.88), (2.040, 4.38),
        (1.975, 4.62), (1.895, 4.76), (1.805, 4.82),
    ]
    drl_pts = []
    for y, s in drl_spec:
        p, n = sample_body(y, s)
        drl_pts.append(p + n * 0.011)
    add_tube(bm_hl, drl_pts, [0.007, 0.010, 0.011, 0.012, 0.010, 0.008, 0.004],
             [0.005, 0.007, 0.008, 0.009, 0.007, 0.006, 0.003], sides=8)

    # Secondary crisp upper eyebrow LED blade
    brow_spec = [(2.095, 2.82), (2.01, 3.32), (1.92, 3.78), (1.83, 4.18)]
    brow_pts = [sample_body(y, s)[0] + sample_body(y, s)[1] * 0.010 for y, s in brow_spec]
    add_tube(bm_hl, brow_pts, [0.004, 0.006, 0.006, 0.003], [0.003, 0.004, 0.004, 0.002], sides=6)

    # Triple micro-LED projector lenses inside each housing
    for y_p, s_p in ((2.045, 3.46), (1.975, 3.84), (1.905, 4.18)):
        p, n = sample_body(y_p, s_p)
        rot = n.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        bmesh.ops.create_cube(
            bm_hl, size=1.0,
            matrix=Matrix.Translation(p + n * 0.011) @ rot @ Matrix.Diagonal((0.026, 0.032, 0.012, 1.0)),
        )

    # Thin mirror turn-signal LED strip
    sig_pts = [Vector((0.97, 0.348, 0.896)), Vector((1.04, 0.345, 0.903)), Vector((1.10, 0.312, 0.898))]
    add_tube(bm_hl, sig_pts, 0.004, 0.003, sides=6)

    hl_obj = make_mesh_obj('HeadlightLEDBlades', bm_hl, mats['led_head'], parent)
    add_mirror(hl_obj)

    # 3. Full-width glowing crimson LED taillight bar + lower scarlet filament + optical fins
    bm_tl = bmesh.new()
    nu = 20
    bar_pts = []
    for i in range(nu):
        u = i / (nu - 1.0)
        x = u * 0.805
        y = -2.142 + 0.14 * (u ** 2.0) + 0.006
        z = 0.762 + 0.014 * (u ** 2.2)
        bar_pts.append(Vector((x, y, z)))
    rz_profile = [lerp(0.011, 0.017, smoothstep(0.50, 0.95, i / (nu - 1.0))) for i in range(nu)]
    add_tube(bm_tl, bar_pts, 0.014, rz_profile, sides=8, cap_start=False)

    # Secondary lower outer LED blade
    low_pts = []
    for i in range(11):
        u = lerp(0.48, 0.97, i / 10.0)
        x = u * 0.805
        y = -2.142 + 0.14 * (u ** 2.0) + 0.010
        z = 0.722 + 0.012 * (u ** 2.2)
        low_pts.append(Vector((x, y, z)))
    add_tube(bm_tl, low_pts, 0.011, 0.006, sides=6)

    # 5 angled 3D optical vertical light ticks per flank
    for k in range(5):
        u = lerp(0.56, 0.92, k / 4.0)
        x = u * 0.805
        y = -2.142 + 0.14 * (u ** 2.0) + 0.009
        z0 = 0.724 + 0.012 * (u ** 2.2)
        z1 = 0.764 + 0.014 * (u ** 2.2)
        add_tube(bm_tl, [Vector((x - 0.006, y, z0)), Vector((x + 0.006, y, z1))], 0.006, 0.005, sides=6)

    # Central F1-style diffuser rain light
    bmesh.ops.create_cube(
        bm_tl, size=1.0,
        matrix=Matrix.Translation((0.0, -2.185, 0.258)) @ Matrix.Diagonal((0.026, 0.024, 0.068, 1.0)),
    )

    tl_obj = make_mesh_obj('TaillightLEDBar', bm_tl, mats['led_tail'], parent)
    add_mirror(tl_obj)

    # Slim chrome rear emblem bar & subtle front badge crest
    bm_em = bmesh.new()
    em_pts = [Vector((u * 0.14, -2.126 + 0.14 * ((u * 0.14 / 0.82) ** 2), 0.818)) for u in (0.0, 0.5, 1.0)]
    add_tube(bm_em, em_pts, 0.006, 0.005, sides=6, cap_start=False)
    p_nose, n_nose = sample_body(2.145, 0.0)
    rot_n = n_nose.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    bmesh.ops.create_cube(
        bm_em, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, p_nose.y, p_nose.z)) + n_nose * 0.004)
        @ rot_n @ Matrix.Diagonal((0.044, 0.056, 0.008, 1.0)),
    )
    em_obj = make_mesh_obj('EmblemTrim', bm_em, mats['chrome'], parent)
    add_mirror(em_obj)


def build_wheel_assembly(name, loc, r_tire, width, is_front, is_right, mats, parent):
    """Build a staggered multi-spoke concave Y-spoke alloy wheel, tire, rotor & gold caliper."""
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    root.parent = parent
    root.location = loc
    if not is_right:
        root.rotation_euler = (0.0, 0.0, math.pi)  # +X always points outward

    hw = width * 0.5
    r_rim = r_tire * 0.752
    r_inner = r_rim - 0.020
    r_disc = r_rim * 0.765

    # 1. Low-profile grooved tire
    bm_t = bmesh.new()
    g_d = 0.0065
    tire_prof = [
        (-hw * 0.88, r_rim - 0.004),
        (-hw * 0.99, lerp(r_rim, r_tire, 0.36)),
        (-hw * 1.00, lerp(r_rim, r_tire, 0.72)),
        (-hw * 0.90, r_tire - 0.004),
        (-hw * 0.78, r_tire),
        (-hw * 0.44, r_tire),
        (-hw * 0.40, r_tire - g_d),
        (-hw * 0.34, r_tire - g_d),
        (-hw * 0.30, r_tire),
        (-hw * 0.04, r_tire),
        (-hw * 0.02, r_tire - g_d),
        (hw * 0.02, r_tire - g_d),
        (hw * 0.04, r_tire),
        (hw * 0.30, r_tire),
        (hw * 0.34, r_tire - g_d),
        (hw * 0.40, r_tire - g_d),
        (hw * 0.44, r_tire),
        (hw * 0.78, r_tire),
        (hw * 0.90, r_tire - 0.004),
        (hw * 1.00, lerp(r_rim, r_tire, 0.72)),
        (hw * 0.99, lerp(r_rim, r_tire, 0.36)),
        (hw * 0.93, r_rim + 0.004),   # crisp rim-protector bead lip
        (hw * 0.86, r_rim - 0.004),
    ]
    spin_profile_x(bm_t, tire_prof, segs=56, closed_profile=True)
    make_mesh_obj(f'{name}_Tire', bm_t, mats['tire'], root)

    # 2. Inner dark gunmetal wheel barrel
    bm_b = bmesh.new()
    barrel_prof = [
        (-hw * 0.88, r_rim + 0.001),
        (-hw * 0.88, r_inner - 0.004),
        (hw * 0.66, r_inner - 0.004),
        (hw * 0.74, r_inner + 0.003),
        (hw * 0.74, r_rim + 0.001),
    ]
    spin_profile_x(bm_b, barrel_prof, segs=56, closed_profile=True)
    make_mesh_obj(f'{name}_Barrel', bm_b, mats['barrel'], root)

    # 3. Machined forged alloy stepped outer rim lip + hub + 10 concave Y-spokes
    bm_a = bmesh.new()
    lip_prof = [
        (hw * 0.72, r_rim + 0.002),
        (hw * 0.92, r_rim + 0.003),
        (hw * 0.96, r_rim - 0.004),
        (hw * 0.94, r_rim - 0.014),
        (hw * 0.78, r_inner + 0.002),
        (hw * 0.72, r_inner + 0.001),
    ]
    spin_profile_x(bm_a, lip_prof, segs=56, closed_profile=True)

    dish_hub = hw * (0.48 if is_front else 0.34)  # deeper concave dish on rear!
    hub_prof = [
        (dish_hub - 0.035, 0.005),
        (dish_hub - 0.035, 0.068),
        (dish_hub + 0.014, 0.066),
        (dish_hub + 0.020, 0.044),
        (dish_hub + 0.016, 0.005),
    ]
    spin_profile_x(bm_a, hub_prof, segs=32, closed_profile=True)

    # 5 bifurcated split-Y spoke pairs (= 10 sleek tapered concave alloy spokes)
    r_mid = lerp(0.056, r_inner, 0.42)
    r_tip = r_inner + 0.006
    x_mid = lerp(dish_hub + 0.006, hw * 0.84, 0.48)
    x_tip = hw * 0.87
    for k in range(5):
        base_ang = 2.0 * math.pi * k / 5.0
        for sgn in (-1.0, 1.0):
            radii = (0.054, lerp(0.054, r_mid, 0.55), r_mid, lerp(r_mid, r_tip, 0.55), r_tip)
            angs = (
                base_ang + sgn * 0.13,
                base_ang + sgn * 0.11,
                base_ang + sgn * 0.14,
                base_ang + sgn * 0.25,
                base_ang + sgn * 0.35,
            )
            xs = (
                dish_hub + 0.004,
                lerp(dish_hub + 0.004, x_mid, 0.52),
                x_mid,
                lerp(x_mid, x_tip, 0.54),
                x_tip,
            )
            tws = (0.014, 0.012, 0.011, 0.0095, 0.0085)
            dxs = (0.013, 0.012, 0.011, 0.010, 0.009)
            rings = []
            for r, a, xx, tw, dx in zip(radii, angs, xs, tws, dxs):
                ca, sa = math.cos(a), math.sin(a)
                c = Vector((xx, r * ca, r * sa))
                tvec = Vector((0.0, -sa, ca))
                xvec = Vector((1.0, 0.0, 0.0))
                # Faceted 6-point machined diamond-trapezoid cross-section
                prof = [
                    c + xvec * dx + tvec * (tw * 0.58),
                    c + xvec * (dx * 0.2) + tvec * tw,
                    c - xvec * dx + tvec * (tw * 0.72),
                    c - xvec * dx - tvec * (tw * 0.72),
                    c + xvec * (dx * 0.2) - tvec * tw,
                    c + xvec * dx - tvec * (tw * 0.58),
                ]
                rings.append([bm_a.verts.new(pt) for pt in prof])
            for ri in range(len(rings) - 1):
                for si in range(6):
                    sn = (si + 1) % 6
                    safe_face(bm_a, (rings[ri][si], rings[ri][sn], rings[ri + 1][sn], rings[ri + 1][si]))
            safe_face(bm_a, list(reversed(rings[0])))
            safe_face(bm_a, rings[-1])

    alloy_obj = make_mesh_obj(f'{name}_Alloy', bm_a, mats['alloy'], root)
    add_bevel(alloy_obj, width=0.002, segments=1)

    # Crimson center-cap ring accent + 5 chrome lug bolts
    bm_cap = bmesh.new()
    cap_pts = [
        Vector((dish_hub + 0.020, 0.030 * math.cos(a), 0.030 * math.sin(a)))
        for a in (2.0 * math.pi * i / 20.0 for i in range(21))
    ]
    add_tube(bm_cap, cap_pts, 0.0035, 0.0035, sides=6, cap_start=False, cap_end=False)
    make_mesh_obj(f'{name}_CenterAccent', bm_cap, mats['paint'], root)

    bm_lug = bmesh.new()
    for k in range(5):
        a = 2.0 * math.pi * (k + 0.5) / 5.0
        bmesh.ops.create_cone(
            bm_lug, cap_ends=True, cap_tris=False, segments=6,
            radius1=0.0085, radius2=0.0075, depth=0.018,
            matrix=Matrix.Translation((dish_hub + 0.012, 0.049 * math.cos(a), 0.049 * math.sin(a)))
            @ Matrix.Rotation(math.pi * 0.5, 4, 'Y'),
        )
    make_mesh_obj(f'{name}_LugBolts', bm_lug, mats['chrome'], root, smooth=False)

    # 4. Vented brushed steel brake rotor disc + dark hat
    x_rot = hw * 0.06
    bm_d = bmesh.new()
    disc_prof = [
        (x_rot - 0.015, 0.088),
        (x_rot - 0.015, r_disc),
        (x_rot - 0.012, r_disc + 0.002),
        (x_rot + 0.012, r_disc + 0.002),
        (x_rot + 0.015, r_disc),
        (x_rot + 0.015, 0.088),
    ]
    spin_profile_x(bm_d, disc_prof, segs=48, closed_profile=True)
    make_mesh_obj(f'{name}_Rotor', bm_d, mats['rotor'], root)

    bm_hat = bmesh.new()
    bmesh.ops.create_cone(
        bm_hat, cap_ends=True, cap_tris=False, segments=32,
        radius1=0.092, radius2=0.086, depth=0.048,
        matrix=Matrix.Translation((x_rot + 0.008, 0.0, 0.0))
        @ Matrix.Rotation(math.pi * 0.5, 4, 'Y'),
    )
    make_mesh_obj(f'{name}_RotorHat', bm_hat, mats['barrel'], root)

    # 5. Metallic gold 6-piston monoblock brake caliper (weight-centralized inboard orientation)
    cal_center = (math.pi - 0.22) if (is_front == is_right) else 0.22
    bm_cal = bmesh.new()
    cal_rings = []
    n_arc = 9
    for i in range(n_arc):
        t = (i / (n_arc - 1.0)) * 2.0 - 1.0
        ang = cal_center + t * 0.52
        ca, sa = math.cos(ang), math.sin(ang)
        taper = 1.0 - 0.16 * (t * t)
        r_lo = r_disc * 0.66
        r_hi = r_disc + 0.019 * taper
        x_in_c = x_rot - 0.036 * taper
        x_out_c = x_rot + 0.040 * taper
        prof = [
            (x_in_c, r_lo),
            (x_in_c, r_hi - 0.006),
            (x_in_c + 0.008, r_hi),
            (x_out_c - 0.010, r_hi),
            (x_out_c, r_hi - 0.008),
            (x_out_c, r_lo + 0.005),
            (x_out_c - 0.006, r_lo),
        ]
        cal_rings.append([bm_cal.verts.new((xx, rr * ca, rr * sa)) for xx, rr in prof])
    for i in range(n_arc - 1):
        for s in range(7):
            sn = (s + 1) % 7
            safe_face(bm_cal, (cal_rings[i][s], cal_rings[i][sn], cal_rings[i + 1][sn], cal_rings[i + 1][s]))
    safe_face(bm_cal, list(reversed(cal_rings[0])))
    safe_face(bm_cal, cal_rings[-1])
    cal_obj = make_mesh_obj(f'{name}_Caliper', bm_cal, mats['caliper'], root)
    add_bevel(cal_obj, width=0.005, segments=2)


# ---------------------------------------------------------------------------
# Dark Brushed Concrete Turntable Studio & Softbox Strip Lighting
# ---------------------------------------------------------------------------
def build_studio(mats, turntable_rig):
    segs = 96
    # 1. Raised brushed concrete turntable pedestal (exact top surface at Z = 0.0)
    bm_tt = bmesh.new()
    tt_prof = [
        (0.0, 0.0),
        (2.86, 0.0),
        (2.875, -0.004), (2.890, 0.0),    # machined concentric detail groove
        (3.02, 0.0),
        (3.035, -0.004), (3.050, 0.0),
        (3.155, 0.0),
        (3.205, -0.032),
        (3.205, -0.072),
        (3.115, -0.072),
        (3.115, -0.112),
    ]
    rings = []
    for r, z in tt_prof[1:]:
        rings.append([
            bm_tt.verts.new((r * math.cos(2.0 * math.pi * s / segs),
                             r * math.sin(2.0 * math.pi * s / segs), z))
            for s in range(segs)
        ])
    c_top = bm_tt.verts.new((0.0, 0.0, 0.0))
    for s in range(segs):
        sn = (s + 1) % segs
        safe_face(bm_tt, (c_top, rings[0][s], rings[0][sn]))
    for ri in range(len(rings) - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            safe_face(bm_tt, (rings[ri][s], rings[ri + 1][s], rings[ri + 1][sn], rings[ri][sn]))
    make_mesh_obj('ConcreteTurntable', bm_tt, mats['concrete'], turntable_rig)

    # 2. Brushed aluminum outer turntable bevel bezel ring
    bm_rim = bmesh.new()
    rim_prof = [(3.152, 0.001), (3.214, -0.030), (3.214, -0.074), (3.198, -0.074), (3.198, -0.034), (3.148, -0.002)]
    rrings = [
        [bm_rim.verts.new((r * math.cos(2.0 * math.pi * s / segs),
                           r * math.sin(2.0 * math.pi * s / segs), z))
         for s in range(segs)]
        for r, z in rim_prof
    ]
    for ri in range(len(rrings)):
        rn = (ri + 1) % len(rrings)
        for s in range(segs):
            sn = (s + 1) % segs
            safe_face(bm_rim, (rrings[ri][s], rrings[rn][s], rrings[rn][sn], rrings[ri][sn]))
    make_mesh_obj('TurntableTrimRing', bm_rim, mats['turntable_rim'], turntable_rig)

    # 3. Recessed cool-white undercut halo LED ring beneath turntable lip
    bm_halo = bmesh.new()
    halo_pts = [
        Vector((3.128 * math.cos(2.0 * math.pi * s / segs),
                3.128 * math.sin(2.0 * math.pi * s / segs), -0.088))
        for s in range(segs + 1)
    ]
    add_tube(bm_halo, halo_pts, 0.012, 0.010, sides=6, cap_start=False, cap_end=False)
    make_mesh_obj('TurntableHaloLED', bm_halo, mats['led_halo'], turntable_rig)

    # 4. Seamless 360-degree dark brushed concrete studio floor & circular cyclorama cove
    bm_cyc = bmesh.new()
    cyc_prof = [(3.05, -0.112), (6.5, -0.112), (10.5, -0.112), (13.6, -0.112)]
    for k in range(1, 13):
        ang = -0.5 * math.pi + 0.5 * math.pi * (k / 12.0)
        cyc_prof.append((13.6 + 4.8 * math.cos(ang), 4.688 + 4.8 * math.sin(ang)))
    cyc_prof.append((18.4, 11.2))
    crings = [
        [bm_cyc.verts.new((r * math.cos(2.0 * math.pi * s / segs),
                           r * math.sin(2.0 * math.pi * s / segs), z))
         for s in range(segs)]
        for r, z in cyc_prof
    ]
    c_floor = bm_cyc.verts.new((0.0, 0.0, -0.112))
    for s in range(segs):
        sn = (s + 1) % segs
        safe_face(bm_cyc, (c_floor, crings[0][s], crings[0][sn]))
    for ri in range(len(crings) - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            safe_face(bm_cyc, (crings[ri][s], crings[ri + 1][s], crings[ri + 1][sn], crings[ri][sn]))
    make_mesh_obj('StudioCyclorama', bm_cyc, mats['studio_cyc'])


def add_softbox_strip(name, pos, target, width, length, energy, color, spread_deg,
                      mats, physical_fixture=True):
    col = bpy.context.scene.collection
    direction = (Vector(target) - Vector(pos)).normalized()
    up_axis = 'Y' if abs(direction.dot(Vector((0, 1, 0)))) < 0.92 else 'Z'
    quat = direction.to_track_quat('-Z', up_axis)

    # Cycles MIS Area Light (drives clean crisp reflections & soft diffuse with low noise)
    ldata = bpy.data.lights.new(name, type='AREA')
    ldata.shape = 'RECTANGLE'
    ldata.size = width
    ldata.size_y = length
    ldata.energy = energy
    ldata.color = color
    if hasattr(ldata, 'spread'):
        ldata.spread = math.radians(spread_deg)
    lobj = bpy.data.objects.new(name, ldata)
    col.objects.link(lobj)
    lobj.location = pos
    lobj.rotation_mode = 'QUATERNION'
    lobj.rotation_quaternion = quat
    lobj.visible_camera = False

    if physical_fixture:
        # Visible architectural softbox frame & glowing diffuser pane (camera-only so zero shadow/double-light)
        hw, hl = width * 0.5, length * 0.5
        bm_fr = bmesh.new()
        bmesh.ops.create_cube(
            bm_fr, size=1.0,
            matrix=Matrix.Translation((0.0, 0.0, 0.085)) @ Matrix.Diagonal((width + 0.09, length + 0.09, 0.11, 1.0)),
        )
        fobj = make_mesh_obj(f'{name}_Frame', bm_fr, mats['trim'], smooth=False)
        fobj.location = pos
        fobj.rotation_mode = 'QUATERNION'
        fobj.rotation_quaternion = quat
        fobj.visible_shadow = False
        fobj.visible_glossy = False

        bm_p = bmesh.new()
        verts = [
            bm_p.verts.new((-hw, -hl, 0.024)),
            bm_p.verts.new((hw, -hl, 0.024)),
            bm_p.verts.new((hw, hl, 0.024)),
            bm_p.verts.new((-hw, hl, 0.024)),
        ]
        safe_face(bm_p, list(reversed(verts)))
        pobj = make_mesh_obj(f'{name}_Diffuser', bm_p, mats['softbox'], smooth=False)
        pobj.location = pos
        pobj.rotation_mode = 'QUATERNION'
        pobj.rotation_quaternion = quat
        pobj.visible_shadow = False
        pobj.visible_diffuse = False
        pobj.visible_glossy = False


def build_studio_lights(scene, mats):
    # Subtle deep charcoal studio ambient world
    world = bpy.data.worlds.new('StudioWorld')
    scene.world = world
    if world.node_tree is None and hasattr(world, 'use_nodes'):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    w_out = nt.nodes.new('ShaderNodeOutputWorld')
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Color'].default_value = (0.010, 0.012, 0.017, 1.0)
    bg.inputs['Strength'].default_value = 0.45
    nt.links.new(bg.outputs['Background'], w_out.inputs['Surface'])

    # Overhead linear softbox light strips (long clean automotive specular ribbons)
    add_softbox_strip('Softbox_CenterSpine', (0.0, 0.05, 3.65), (0.0, 0.05, 0.55),
                      1.25, 6.4, 620.0, (0.96, 0.98, 1.0), 92.0, mats)
    add_softbox_strip('Softbox_OverheadLeft', (-2.25, 0.05, 3.18), (0.0, 0.05, 0.65),
                      0.62, 5.9, 430.0, (0.93, 0.97, 1.0), 78.0, mats)
    add_softbox_strip('Softbox_OverheadRight', (2.25, 0.05, 3.18), (0.0, 0.05, 0.65),
                      0.62, 5.9, 430.0, (1.0, 0.97, 0.93), 78.0, mats)
    add_softbox_strip('Softbox_OuterLeft', (-3.90, 0.05, 3.55), (-0.8, 0.05, 0.45),
                      0.32, 6.6, 175.0, (0.90, 0.95, 1.0), 76.0, mats)
    add_softbox_strip('Softbox_OuterRight', (3.90, 0.05, 3.55), (0.8, 0.05, 0.45),
                      0.32, 6.6, 175.0, (1.0, 0.96, 0.92), 76.0, mats)

    # Wide perimeter side/rim fill strips outside camera orbit (invisible to camera)
    add_softbox_strip('RimStrip_FrontRight', (5.4, 6.4, 1.75), (0.0, 0.6, 0.58),
                      4.2, 0.72, 340.0, (1.0, 0.97, 0.93), 74.0, mats, physical_fixture=False)
    add_softbox_strip('RimStrip_RearLeft', (-5.6, -6.2, 1.95), (0.0, -0.5, 0.65),
                      4.4, 0.68, 320.0, (0.88, 0.94, 1.0), 74.0, mats, physical_fixture=False)
    add_softbox_strip('RimStrip_RightFlank', (7.8, -0.4, 1.45), (0.0, 0.0, 0.48),
                      5.4, 0.52, 230.0, (0.98, 0.97, 0.96), 70.0, mats, physical_fixture=False)


# ---------------------------------------------------------------------------
# Hero Sweeping Camera & Subtle Turntable Animation (240 frames @ 24 fps)
# ---------------------------------------------------------------------------
def setup_camera_and_animation(scene, turntable_rig):
    col = scene.collection
    target = bpy.data.objects.new('CameraTarget', None)
    col.objects.link(target)

    cam_data = bpy.data.cameras.new('HeroCamera')
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 100.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = target
    cam_data.dof.aperture_fstop = 8.0

    cam_obj = bpy.data.objects.new('HeroCamera', cam_data)
    col.objects.link(cam_obj)
    scene.camera = cam_obj

    track = cam_obj.constraints.new('TRACK_TO')
    track.target = target
    track.track_axis = 'TRACK_NEGATIVE_Z'
    track.up_axis = 'UP_Y'

    # Polar car-relative hero waypoints: (frame, value)
    # 0 deg = dead front (+Y), +90 = right profile (+X), +180 = dead rear (-Y)
    wp_angle = [(1, -24.0), (48, 32.0), (96, 78.0), (144, 118.0), (192, 154.0), (240, 198.0)]
    wp_radius = [(1, 5.35), (48, 5.45), (96, 5.85), (144, 6.10), (192, 5.35), (240, 5.15)]
    wp_height = [(1, 0.66), (48, 0.74), (96, 0.64), (144, 1.92), (192, 0.78), (240, 0.92)]
    wp_lens = [(1, 38.0), (48, 36.0), (96, 35.0), (144, 35.0), (192, 38.0), (240, 40.0)]
    wp_ty = [(1, 0.25), (48, 0.22), (96, 0.04), (144, -0.06), (192, -0.26), (240, -0.22)]
    wp_tz = [(1, 0.54), (48, 0.55), (96, 0.54), (144, 0.58), (192, 0.57), (240, 0.59)]

    # Dense polar-to-Cartesian sampling keeps orbital arc circular with zero chord cutting
    sample_frames = list(range(1, FRAMES, 8)) + [FRAMES]
    for f in sample_frames:
        u = (f - 1.0) / (FRAMES - 1.0)
        yaw = math.radians(-28.0) * smoothstep(0.0, 1.0, u)
        turntable_rig.rotation_euler = (0.0, 0.0, yaw)
        turntable_rig.keyframe_insert(data_path='rotation_euler', frame=f)

        rel = math.radians(eval_spline(wp_angle, f))
        r = eval_spline(wp_radius, f)
        z = eval_spline(wp_height, f)
        lens = eval_spline(wp_lens, f)
        ty = eval_spline(wp_ty, f)
        tz = eval_spline(wp_tz, f)

        cy, sy = math.cos(yaw), math.sin(yaw)
        lx, ly = r * math.sin(rel), r * math.cos(rel)
        cam_obj.location = (lx * cy - ly * sy, lx * sy + ly * cy, z)
        cam_obj.keyframe_insert(data_path='location', frame=f)

        target.location = (-ty * sy, ty * cy, tz)
        target.keyframe_insert(data_path='location', frame=f)

        cam_data.lens = lens
        cam_data.keyframe_insert(data_path='lens', frame=f)

    # Smooth Bezier handles safely across Blender 5.2 layered actions
    for holder in (turntable_rig, cam_obj, target, cam_data):
        for fc in iter_fcurves(holder.animation_data):
            for kp in fc.keyframe_points:
                kp.interpolation = 'BEZIER'
                kp.handle_left_type = 'AUTO_CLAMPED'
                kp.handle_right_type = 'AUTO_CLAMPED'
            fc.update()


# ---------------------------------------------------------------------------
# Cycles METAL GPU & Output Configuration
# ---------------------------------------------------------------------------
def configure_render(scene, render_prefix):
    scene.frame_start = 1
    scene.frame_end = FRAMES
    scene.frame_set(1)
    scene.render.fps = FPS
    scene.render.fps_base = 1.0

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.filepath = render_prefix
    scene.render.use_file_extension = True

    scene.render.engine = 'CYCLES'
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_direct = 15.0
    scene.cycles.sample_clamp_indirect = 8.0

    # Safely enable Cycles METAL GPU devices
    try:
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'METAL'
        prefs.get_devices()
        metal_found = False
        for dev in prefs.devices:
            is_metal = (dev.type == 'METAL')
            dev.use = is_metal
            if is_metal:
                metal_found = True
        scene.cycles.device = 'GPU' if metal_found else 'CPU'
    except Exception:
        scene.cycles.device = 'CPU'

    # AgX color management
    try:
        scene.view_settings.view_transform = 'AgX'
    except TypeError:
        pass
    for look in ('AgX - Medium High Contrast', 'AgX - High Contrast', 'AgX - Base Contrast', 'None'):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            pass
    scene.view_settings.exposure = 0.15


# ---------------------------------------------------------------------------
# Main Scene Assembly
# ---------------------------------------------------------------------------
def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mats = build_materials()

    turntable_rig = bpy.data.objects.new('TurntableRig', None)
    scene.collection.objects.link(turntable_rig)

    car_root = bpy.data.objects.new('SportsCoupeRoot', None)
    scene.collection.objects.link(car_root)
    car_root.parent = turntable_rig

    # Build procedural sports coupe
    build_chassis_body(mats, car_root)
    build_underbody_and_liners(mats, car_root)
    build_greenhouse(mats, car_root)
    build_front_aero_and_grille(mats, car_root)
    build_side_details(mats, car_root)
    build_rear_aero_and_exhaust(mats, car_root)
    build_lighting_blades(mats, car_root)

    # Staggered 4-corner alloy wheels, rotors & brake calipers (tires rest on Z = 0.0)
    build_wheel_assembly('Wheel_FR', (X_WHEEL_F, Y_F, R_TIRE_F), R_TIRE_F, W_TIRE_F, True, True, mats, car_root)
    build_wheel_assembly('Wheel_FL', (-X_WHEEL_F, Y_F, R_TIRE_F), R_TIRE_F, W_TIRE_F, True, False, mats, car_root)
    build_wheel_assembly('Wheel_RR', (X_WHEEL_R, Y_R, R_TIRE_R), R_TIRE_R, W_TIRE_R, False, True, mats, car_root)
    build_wheel_assembly('Wheel_RL', (-X_WHEEL_R, Y_R, R_TIRE_R), R_TIRE_R, W_TIRE_R, False, False, mats, car_root)

    # Build dark brushed concrete turntable studio, overhead softboxes & hero camera sweep
    build_studio(mats, turntable_rig)
    build_studio_lights(scene, mats)
    setup_camera_and_animation(scene, turntable_rig)

    # Save .blend and configure PNG frame output
    base_dir = Path(__file__).resolve().parent
    blend_path = base_dir / 'car.blend'
    render_dir = base_dir / 'render'
    render_dir.mkdir(parents=True, exist_ok=True)
    render_prefix = str(base_dir / 'render' / 'frame_')

    configure_render(scene, render_prefix)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    if '--render' in sys.argv:
        bpy.ops.render.render(animation=True)


if __name__ == '__main__':
    main()
