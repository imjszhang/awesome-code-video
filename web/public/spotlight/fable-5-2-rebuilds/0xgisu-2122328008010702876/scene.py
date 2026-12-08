import sys
from pathlib import Path
import bpy, bmesh, math, mathutils
from mathutils import Matrix, Vector

FPS = 24
FRAME_START = 1
FRAME_END = 240
SAMPLES = 36

Z_FLOOR = 1.60
R_COL = 7.35
Z_COL_TOP = 7.60
Z_ENT_TOP = 9.02
Z_DRUM_WALL = 11.52
Z_DRUM_TOP = 11.85
Z_RING_TOP = 12.81
Z_DOME_C = 11.65
DOME_RX = 6.16
DOME_RZ = 5.05


# ---------------------------------------------------------------------------
# Blender 5.2 Safe Utilities
# ---------------------------------------------------------------------------
def enable_nodes(datablock):
    if hasattr(datablock, 'use_nodes'):
        try:
            datablock.use_nodes = True
        except AttributeError:
            pass
    return datablock.node_tree


def set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def mix_rgba(nt, fac, col_a, col_b, blend='MIX'):
    m = nt.nodes.new('ShaderNodeMix')
    m.data_type = 'RGBA'
    m.blend_type = blend
    a_in = next(s for s in m.inputs if s.name == 'A' and s.type == 'RGBA')
    b_in = next(s for s in m.inputs if s.name == 'B' and s.type == 'RGBA')
    out = next(s for s in m.outputs if s.name == 'Result' and s.type == 'RGBA')
    if isinstance(fac, (int, float)):
        m.inputs[0].default_value = float(fac)
    else:
        nt.links.new(fac, m.inputs[0])
    if isinstance(col_a, tuple):
        a_in.default_value = col_a
    else:
        nt.links.new(col_a, a_in)
    if isinstance(col_b, tuple):
        b_in.default_value = col_b
    else:
        nt.links.new(col_b, b_in)
    return out


def iter_fcurves(datablock):
    ad = getattr(datablock, 'animation_data', None)
    if not ad or not ad.action:
        return []
    act = ad.action
    if hasattr(act, 'fcurves'):
        return list(act.fcurves)
    curves = []
    slot = getattr(ad, 'action_slot', None)
    for layer in getattr(act, 'layers', ()):
        for strip in getattr(layer, 'strips', ()):
            cb = strip.channelbag(slot) if (slot is not None and hasattr(strip, 'channelbag')) else None
            if cb is not None:
                curves.extend(cb.fcurves)
            else:
                for bag in getattr(strip, 'channelbags', ()):
                    curves.extend(bag.fcurves)
    return curves


def style_fcurves(obj, path_prefix, interp='CUBIC', easing='EASE_OUT'):
    for fc in iter_fcurves(obj):
        if fc.data_path.startswith(path_prefix):
            for kp in fc.keyframe_points:
                kp.interpolation = interp
                if interp not in ('CONSTANT', 'LINEAR', 'BEZIER'):
                    kp.easing = easing
            fc.update()


def set_visibility_step(obj, show_frame):
    t0 = max(FRAME_START, int(round(show_frame)))
    if t0 <= FRAME_START:
        obj.hide_viewport = False
        obj.hide_render = False
        return
    obj.hide_viewport = True
    obj.hide_render = True
    obj.keyframe_insert('hide_viewport', frame=FRAME_START)
    obj.keyframe_insert('hide_render', frame=FRAME_START)
    if t0 > FRAME_START + 1:
        obj.keyframe_insert('hide_viewport', frame=t0 - 1)
        obj.keyframe_insert('hide_render', frame=t0 - 1)
    obj.hide_viewport = False
    obj.hide_render = False
    obj.keyframe_insert('hide_viewport', frame=t0)
    obj.keyframe_insert('hide_render', frame=t0)
    style_fcurves(obj, 'hide_', interp='CONSTANT')


def animate_rise(obj, t0, t1, dz):
    t0, t1 = int(round(t0)), max(int(round(t0)) + 2, int(round(t1)))
    rest = obj.location.copy()
    set_visibility_step(obj, t0)
    obj.location = rest + Vector((0.0, 0.0, dz))
    obj.keyframe_insert('location', frame=t0)
    obj.location = rest
    obj.keyframe_insert('location', frame=t1)
    style_fcurves(obj, 'location', interp='CUBIC', easing='EASE_OUT')


def animate_drop(obj, t0, t1, dz=5.2, dy=0.0, spin_z=0.0, scale_in=True, interp='QUART'):
    t0, t1 = int(round(t0)), max(int(round(t0)) + 4, int(round(t1)))
    rest_loc = obj.location.copy()
    rest_rot = obj.rotation_euler.copy()
    rest_scl = obj.scale.copy()
    set_visibility_step(obj, t0)
    obj.location = rest_loc + Vector((0.0, dy, dz))
    obj.keyframe_insert('location', frame=t0)
    obj.location = rest_loc
    obj.keyframe_insert('location', frame=t1)
    style_fcurves(obj, 'location', interp=interp, easing='EASE_OUT')
    if abs(spin_z) > 1e-4:
        obj.rotation_euler.z = rest_rot.z + spin_z
        obj.keyframe_insert('rotation_euler', index=2, frame=t0)
        obj.rotation_euler.z = rest_rot.z
        obj.keyframe_insert('rotation_euler', index=2, frame=t1)
        style_fcurves(obj, 'rotation_euler', interp='CUBIC', easing='EASE_OUT')
    if scale_in:
        t_full = min(t1 - 2, t0 + 4)
        obj.scale = rest_scl * 0.01
        obj.keyframe_insert('scale', frame=t0)
        obj.scale = rest_scl
        obj.keyframe_insert('scale', frame=t_full)
        obj.keyframe_insert('scale', frame=t1)
        style_fcurves(obj, 'scale', interp='QUAD', easing='EASE_OUT')


# ---------------------------------------------------------------------------
# Procedural Materials (Strict Blender 5.2 Principled BSDF Sockets)
# ---------------------------------------------------------------------------
def build_stone_mat(name, col_light, col_dark, col_ao, scale_xyz, noise_scale,
                    rough_range, bump_str, bump_dist=0.014, distortion=0.45,
                    detail=7.0, ao_dist=0.70, vein_mode=False):
    mat = bpy.data.materials.new(name)
    nt = enable_nodes(mat)
    nt.nodes.clear()

    out = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])

    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = scale_xyz
    nt.links.new(tc.outputs['Object'], mp.inputs['Vector'])

    n1 = nt.nodes.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = noise_scale
    n1.inputs['Detail'].default_value = detail
    n1.inputs['Roughness'].default_value = 0.62
    n1.inputs['Distortion'].default_value = distortion
    nt.links.new(mp.outputs['Vector'], n1.inputs['Vector'])

    n2 = nt.nodes.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = noise_scale * 5.5
    n2.inputs['Detail'].default_value = 5.0
    n2.inputs['Roughness'].default_value = 0.7
    nt.links.new(mp.outputs['Vector'], n2.inputs['Vector'])

    ramp = nt.nodes.new('ShaderNodeValToRGB')
    cr = ramp.color_ramp
    if vein_mode:
        cr.elements[0].position, cr.elements[0].color = 0.36, col_light
        cr.elements[1].position, cr.elements[1].color = 0.60, col_light
        mid = cr.elements.new(0.49)
        mid.color = col_dark
    else:
        cr.elements[0].position, cr.elements[0].color = 0.28, col_dark
        cr.elements[1].position, cr.elements[1].color = 0.74, col_light
    nt.links.new(n1.outputs['Fac'], ramp.inputs['Fac'])

    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.samples = 8
    ao.inputs['Distance'].default_value = ao_dist
    ao_ramp = nt.nodes.new('ShaderNodeValToRGB')
    ao_ramp.color_ramp.elements[0].position = 0.15
    ao_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ao_ramp.color_ramp.elements[1].position = 0.88
    ao_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(ao.outputs['AO'], ao_ramp.inputs['Fac'])

    base_col = mix_rgba(nt, ao_ramp.outputs['Color'], col_ao, ramp.outputs['Color'], 'MIX')
    if 'Base Color' in bsdf.inputs:
        nt.links.new(base_col, bsdf.inputs['Base Color'])

    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = 0.25
    mr.inputs['From Max'].default_value = 0.75
    mr.inputs['To Min'].default_value = rough_range[0]
    mr.inputs['To Max'].default_value = rough_range[1]
    nt.links.new(n2.outputs['Fac'], mr.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])

    set_bsdf(bsdf, 'Metallic', 0.0)
    set_bsdf(bsdf, 'IOR', 1.51)

    b_mix = nt.nodes.new('ShaderNodeMath')
    b_mix.operation = 'MULTIPLY_ADD'
    b_mix.inputs[1].default_value = 0.65
    nt.links.new(n1.outputs['Fac'], b_mix.inputs[0])
    nt.links.new(n2.outputs['Fac'], b_mix.inputs[2])

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = bump_str
    bump.inputs['Distance'].default_value = bump_dist
    nt.links.new(b_mix.outputs['Value'], bump.inputs['Height'])
    if 'Normal' in bsdf.inputs:
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def build_metal_mat(name, col_hi, col_lo, col_ao, metallic, rough_range, bump_str=0.03):
    mat = bpy.data.materials.new(name)
    nt = enable_nodes(mat)
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])

    tc = nt.nodes.new('ShaderNodeTexCoord')
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 14.0
    n.inputs['Detail'].default_value = 6.0
    n.inputs['Roughness'].default_value = 0.6
    nt.links.new(tc.outputs['Object'], n.inputs['Vector'])

    c_var = mix_rgba(nt, n.outputs['Fac'], col_lo, col_hi, 'MIX')
    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.samples = 8
    ao.inputs['Distance'].default_value = 0.35
    c_out = mix_rgba(nt, ao.outputs['AO'], col_ao, c_var, 'MIX')
    if 'Base Color' in bsdf.inputs:
        nt.links.new(c_out, bsdf.inputs['Base Color'])

    set_bsdf(bsdf, 'Metallic', metallic)
    set_bsdf(bsdf, 'IOR', 1.50)

    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = 0.25
    mr.inputs['From Max'].default_value = 0.78
    mr.inputs['To Min'].default_value = rough_range[0]
    mr.inputs['To Max'].default_value = rough_range[1]
    nt.links.new(n.outputs['Fac'], mr.inputs['Value'])
    if 'Roughness' in bsdf.inputs:
        nt.links.new(mr.outputs['Result'], bsdf.inputs['Roughness'])

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = bump_str
    bump.inputs['Distance'].default_value = 0.005
    nt.links.new(n.outputs['Fac'], bump.inputs['Height'])
    if 'Normal' in bsdf.inputs:
        nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    return mat


def build_ember_mat(name):
    mat = bpy.data.materials.new(name)
    nt = enable_nodes(mat)
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    set_bsdf(bsdf, 'Base Color', (1.0, 0.56, 0.14, 1.0))
    set_bsdf(bsdf, 'Roughness', 0.35)
    set_bsdf(bsdf, 'Emission Color', (1.0, 0.56, 0.14, 1.0))
    set_bsdf(bsdf, 'Emission Strength', 0.0)
    return mat, bsdf


def create_materials():
    ember_mat, ember_bsdf = build_ember_mat('EmberGlow')
    return {
        'travertine': build_stone_mat(
            'TravertineWarm',
            (0.79, 0.69, 0.55, 1.0), (0.60, 0.50, 0.38, 1.0), (0.39, 0.31, 0.22, 1.0),
            (0.9, 0.9, 4.8), 1.35, (0.56, 0.76), 0.14, 0.015, distortion=0.55, ao_dist=0.80,
        ),
        'travertine_deep': build_stone_mat(
            'TravertineDeep',
            (0.58, 0.47, 0.35, 1.0), (0.42, 0.33, 0.24, 1.0), (0.26, 0.20, 0.14, 1.0),
            (1.0, 1.0, 4.5), 1.60, (0.62, 0.80), 0.18, 0.018, distortion=0.60, ao_dist=0.75,
        ),
        'marble': build_stone_mat(
            'MarbleCream',
            (0.90, 0.86, 0.79, 1.0), (0.68, 0.62, 0.55, 1.0), (0.50, 0.44, 0.37, 1.0),
            (1.0, 1.0, 1.3), 1.15, (0.22, 0.36), 0.045, 0.007, distortion=2.6, ao_dist=0.50,
            vein_mode=True,
        ),
        'marble_dark': build_stone_mat(
            'MarbleDark',
            (0.11, 0.115, 0.11, 1.0), (0.42, 0.33, 0.20, 1.0), (0.05, 0.05, 0.05, 1.0),
            (1.1, 1.1, 1.1), 1.40, (0.14, 0.25), 0.025, 0.005, distortion=3.0, ao_dist=0.45,
            vein_mode=True,
        ),
        'plaza': build_stone_mat(
            'PlazaStone',
            (0.55, 0.47, 0.37, 1.0), (0.40, 0.34, 0.26, 1.0), (0.28, 0.23, 0.17, 1.0),
            (0.32, 0.32, 1.0), 0.95, (0.76, 0.90), 0.18, 0.020, distortion=0.35, ao_dist=1.10,
        ),
        'gold': build_metal_mat(
            'AntiqueGold',
            (0.94, 0.72, 0.29, 1.0), (0.74, 0.53, 0.19, 1.0), (0.38, 0.26, 0.09, 1.0),
            0.97, (0.16, 0.30), 0.025,
        ),
        'bronze': build_metal_mat(
            'DarkBronze',
            (0.22, 0.17, 0.12, 1.0), (0.12, 0.095, 0.07, 1.0), (0.06, 0.05, 0.04, 1.0),
            0.88, (0.32, 0.48), 0.04,
        ),
        'ember': ember_mat,
        'ember_bsdf': ember_bsdf,
    }


# ---------------------------------------------------------------------------
# BMesh Geometry Primitives
# ---------------------------------------------------------------------------
def finalize_mesh(bm, name, mats):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    mesh.update()
    return mesh


def link_obj(col, name, mesh, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0),
             scale=(1.0, 1.0, 1.0), split_angle=None):
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = rot
    obj.scale = scale
    col.objects.link(obj)
    if split_angle is not None:
        mod = obj.modifiers.new('EdgeSplit', 'EDGE_SPLIT')
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_angle)
        mod.use_edge_sharp = True
    return obj


def safe_face(bm, verts, mat_idx=0, smooth=False):
    if len(verts) < 3 or len(set(verts)) != len(verts):
        return None
    try:
        f = bm.faces.new(verts)
        f.material_index = mat_idx
        f.smooth = smooth
        return f
    except ValueError:
        return None


def add_box(bm, cx, cy, cz, sx, sy, sz, mat_idx=0, bevel=0.0, rot_mat=None):
    verts = bmesh.ops.create_cube(bm, size=1.0)['verts']
    bmesh.ops.transform(bm, matrix=Matrix.Diagonal((sx, sy, sz, 1.0)), verts=verts)
    faces = list({f for v in verts for f in v.link_faces})
    for f in faces:
        f.material_index = mat_idx
        f.smooth = False
    if bevel > 0.0:
        edges = list({e for f in faces for e in f.edges})
        bev = bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=1,
                              affect='EDGES', clamp_overlap=True)
        all_f = [f for f in faces if f.is_valid] + list(bev['faces'])
        for f in all_f:
            f.material_index = mat_idx
            f.smooth = False
        verts = list({v for f in all_f for v in f.verts})
    xf = Matrix.Translation((cx, cy, cz))
    if rot_mat is not None:
        xf = xf @ rot_mat
    bmesh.ops.transform(bm, matrix=xf, verts=verts)


def add_lathe(bm, profile, segs=48, mat_idx=0, smooth=True, close_loop=False,
              offset=(0.0, 0.0, 0.0)):
    ox, oy, oz = offset
    rings = []
    for r, z in profile:
        if r <= 1e-4:
            rings.append([bm.verts.new((ox, oy, oz + z))])
        else:
            rings.append([
                bm.verts.new((ox + r * math.cos(2.0 * math.pi * j / segs),
                              oy + r * math.sin(2.0 * math.pi * j / segs),
                              oz + z))
                for j in range(segs)
            ])
    n = len(rings)
    pairs = [(i, i + 1) for i in range(n - 1)]
    if close_loop and n > 2:
        pairs.append((n - 1, 0))
    for i, ni in pairs:
        a, b = rings[i], rings[ni]
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            for j in range(segs):
                safe_face(bm, [a[0], b[j], b[(j + 1) % segs]], mat_idx, smooth)
        elif len(b) == 1:
            for j in range(segs):
                safe_face(bm, [a[j], a[(j + 1) % segs], b[0]], mat_idx, smooth)
        else:
            for j in range(segs):
                jn = (j + 1) % segs
                safe_face(bm, [a[j], a[jn], b[jn], b[j]], mat_idx, smooth)


def add_arc_solid(bm, profile, ang0, ang1, segs=12, mat_idx=0, smooth=True, r_pivot=0.0):
    rings = []
    for j in range(segs + 1):
        a = ang0 + (ang1 - ang0) * (j / segs)
        ca, sa = math.cos(a), math.sin(a)
        rings.append([bm.verts.new((r * ca - r_pivot, r * sa, z)) for r, z in profile])
    np = len(profile)
    for j in range(segs):
        ra, rb = rings[j], rings[j + 1]
        for i in range(np):
            ni = (i + 1) % np
            safe_face(bm, [ra[i], rb[i], rb[ni], ra[ni]], mat_idx, smooth)
    safe_face(bm, list(rings[0]), mat_idx, False)
    safe_face(bm, list(reversed(rings[-1])), mat_idx, False)


def add_torus(bm, r_maj, r_min, u_segs=28, v_segs=12, mat_idx=0, xf=None):
    grid = []
    for i in range(u_segs):
        u = 2.0 * math.pi * i / u_segs
        cu, su = math.cos(u), math.sin(u)
        row = []
        for j in range(v_segs):
            v = 2.0 * math.pi * j / v_segs
            cv, sv = math.cos(v), math.sin(v)
            p = Vector(((r_maj + r_min * cv) * cu, (r_maj + r_min * cv) * su, r_min * sv))
            if xf is not None:
                p = xf @ p
            row.append(bm.verts.new(p))
        grid.append(row)
    for i in range(u_segs):
        ni = (i + 1) % u_segs
        for j in range(v_segs):
            nj = (j + 1) % v_segs
            safe_face(bm, [grid[i][j], grid[ni][j], grid[ni][nj], grid[i][nj]], mat_idx, True)


def add_acanthus_leaf(bm, angle, z0, h, r_base, r_flare, width, mat_idx=0):
    ca, sa = math.cos(angle), math.sin(angle)
    tx, ty = -sa, ca
    steps = [
        (0.00, 0.00, 0.90, 0.044, 0.014),
        (0.28, 0.16, 1.00, 0.040, 0.018),
        (0.56, 0.42, 0.94, 0.036, 0.020),
        (0.80, 0.78, 0.76, 0.030, 0.016),
        (0.95, 1.05, 0.48, 0.022, 0.010),
        (0.89, 1.18, 0.22, 0.014, 0.004),
    ]
    rings = []
    for zt, rt, wt, th, rib in steps:
        z = z0 + h * zt
        r = r_base + (r_flare - r_base) * rt
        hw = 0.5 * width * wt
        pts = [
            (r, -hw),
            (r + th * 0.45 + rib, 0.0),
            (r, hw),
            (r - th, hw * 0.82),
            (r - th * 1.05, 0.0),
            (r - th, -hw * 0.82),
        ]
        rings.append([bm.verts.new((pr * ca + pt * tx, pr * sa + pt * ty, z)) for pr, pt in pts])
    for i in range(len(rings) - 1):
        ra, rb = rings[i], rings[i + 1]
        for k in range(6):
            nk = (k + 1) % 6
            safe_face(bm, [ra[k], ra[nk], rb[nk], rb[k]], mat_idx, True)
    safe_face(bm, list(reversed(rings[0])), mat_idx, False)
    safe_face(bm, list(rings[-1]), mat_idx, True)


# ---------------------------------------------------------------------------
# Architectural Mesh Builders
# ---------------------------------------------------------------------------
def build_column_base_mesh(mats):
    bm = bmesh.new()
    add_box(bm, 0.0, 0.0, 0.08, 0.92, 0.92, 0.16, mat_idx=0, bevel=0.012)
    prof = [
        (0.0, 0.15), (0.415, 0.15), (0.440, 0.19), (0.442, 0.23), (0.415, 0.265),
        (0.395, 0.275), (0.362, 0.315), (0.360, 0.345), (0.388, 0.375),
        (0.402, 0.405), (0.398, 0.438), (0.368, 0.462), (0.346, 0.480), (0.0, 0.480),
    ]
    add_lathe(bm, prof, segs=40, mat_idx=0, smooth=True)
    return finalize_mesh(bm, 'ColumnBase', [mats['marble']])


def build_column_shaft_mesh(mats):
    bm = bmesh.new()
    h = 4.78
    n_flutes = 20
    # 6 samples per flute: crisp fillet [0.00..0.16] + smooth 5-segment concave groove
    u_pts = [0.00, 0.16, 0.328, 0.496, 0.664, 0.832]
    d_pts = [0.0, 0.0, math.sin(math.pi * 0.2), math.sin(math.pi * 0.4),
             math.sin(math.pi * 0.6), math.sin(math.pi * 0.8)]
    z_levels = [0.00, 0.04, 0.09, 0.16, 0.27, 0.70, 1.40, 2.20, 3.00, 3.80,
                4.38, 4.54, 4.65, 4.72, 4.78]
    rings = []
    n_ring = n_flutes * len(u_pts)
    for z in z_levels:
        t = z / h
        r_nom = 0.330 * (1.0 - 0.136 * t + 0.024 * math.sin(math.pi * t))
        if z < 0.09:
            r_nom += 0.018 * ((0.09 - z) / 0.09) ** 1.5
        elif z > 4.65:
            r_nom += 0.014 * ((z - 4.65) / 0.13)
        if z <= 0.16 or z >= 4.54:
            env = 0.0
        elif z < 0.27:
            s = (z - 0.16) / 0.11
            env = s * s * (3.0 - 2.0 * s)
        elif z > 4.38:
            s = (4.54 - z) / 0.16
            env = s * s * (3.0 - 2.0 * s)
        else:
            env = 1.0
        depth = 0.030 * (r_nom / 0.330) * env
        ring = []
        for k in range(n_flutes):
            for u, dw in zip(u_pts, d_pts):
                ang = 2.0 * math.pi * (k + u) / n_flutes
                r = r_nom - depth * dw
                ring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), z)))
        rings.append(ring)
    for i in range(len(rings) - 1):
        ra, rb = rings[i], rings[i + 1]
        for j in range(n_ring):
            jn = (j + 1) % n_ring
            safe_face(bm, [ra[j], ra[jn], rb[jn], rb[j]], 0, True)
    c_bot = bm.verts.new((0.0, 0.0, 0.0))
    c_top = bm.verts.new((0.0, 0.0, h))
    for j in range(n_ring):
        jn = (j + 1) % n_ring
        safe_face(bm, [c_bot, rings[0][jn], rings[0][j]], 0, False)
        safe_face(bm, [c_top, rings[-1][j], rings[-1][jn]], 0, False)
    return finalize_mesh(bm, 'ColumnShaft', [mats['marble']])


def build_column_capital_mesh(mats):
    bm = bmesh.new()
    # Gilded astragal necking collar
    add_lathe(bm, [(0.28, 0.0), (0.312, 0.008), (0.318, 0.026), (0.302, 0.044), (0.28, 0.048)],
              segs=32, mat_idx=1, smooth=True, close_loop=True)
    # Corinthian kalathos bell
    bell = [
        (0.0, 0.01), (0.288, 0.01), (0.292, 0.14), (0.312, 0.30),
        (0.352, 0.46), (0.408, 0.56), (0.418, 0.595), (0.388, 0.615), (0.0, 0.615),
    ]
    add_lathe(bm, bell, segs=32, mat_idx=0, smooth=True)
    # Two staggered tiers of 8 curling acanthus leaves
    for k in range(8):
        add_acanthus_leaf(bm, k * math.pi / 4.0, 0.035, 0.32, 0.294, 0.398, 0.172, mat_idx=0)
        add_acanthus_leaf(bm, (k + 0.5) * math.pi / 4.0, 0.17, 0.40, 0.316, 0.448, 0.180, mat_idx=0)
    # 4 diagonal corner volutes
    for k in range(4):
        ang = (k + 0.5) * math.pi / 2.0
        ca, sa = math.cos(ang), math.sin(ang)
        add_acanthus_leaf(bm, ang, 0.36, 0.24, 0.33, 0.515, 0.11, mat_idx=0)
        xf = Matrix.Translation((0.495 * ca, 0.495 * sa, 0.565)) @ Matrix.Rotation(ang + math.pi / 2.0, 4, 'Z') @ Matrix.Rotation(math.pi / 2.0, 4, 'X')
        add_torus(bm, 0.048, 0.022, u_segs=14, v_segs=8, mat_idx=0, xf=xf)
    # Concave-sided molded abacus (z = 0.595 .. 0.740)
    ab_rings = []
    for z, hw, bow in [(0.595, 0.455, 0.068), (0.640, 0.478, 0.072),
                       (0.700, 0.500, 0.075), (0.740, 0.504, 0.075)]:
        pts = []
        corners = [(-hw, -hw), (hw, -hw), (hw, hw), (-hw, hw)]
        for side in range(4):
            x0, y0 = corners[side]
            x1, y1 = corners[(side + 1) % 4]
            nx, ny = (y1 - y0) / (2 * hw), -(x1 - x0) / (2 * hw)
            for s in range(6):
                u = s / 6.0
                indent = bow * math.sin(math.pi * u)
                pts.append(bm.verts.new((x0 + (x1 - x0) * u - nx * indent,
                                         y0 + (y1 - y0) * u - ny * indent, z)))
        ab_rings.append(pts)
    nr = len(ab_rings[0])
    for i in range(len(ab_rings) - 1):
        ra, rb = ab_rings[i], ab_rings[i + 1]
        for j in range(nr):
            jn = (j + 1) % nr
            safe_face(bm, [ra[j], ra[jn], rb[jn], rb[j]], 0, True)
    safe_face(bm, list(reversed(ab_rings[0])), 0, False)
    safe_face(bm, list(ab_rings[-1]), 0, False)
    # 4 gilded fleuron rosettes on the abacus mid-faces
    for k in range(4):
        ang = k * math.pi / 2.0
        pos = Vector((0.432 * math.cos(ang), 0.432 * math.sin(ang), 0.672))
        xf = Matrix.Translation(pos) @ Matrix.Rotation(ang, 4, 'Z') @ Matrix.Rotation(math.pi / 2.0, 4, 'Y')
        add_torus(bm, 0.044, 0.017, u_segs=14, v_segs=8, mat_idx=1, xf=xf)
        ret = bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=0.026,
                                        matrix=Matrix.Translation(pos + Vector((0.012 * math.cos(ang), 0.012 * math.sin(ang), 0.0))))
        for f in {f for v in ret['verts'] for f in v.link_faces}:
            f.material_index = 1
            f.smooth = True
    return finalize_mesh(bm, 'ColumnCapital', [mats['marble'], mats['gold']])


def build_cella_pier_mesh(mats):
    bm = bmesh.new()
    r_piv = 5.36
    ha = math.radians(14.5)
    # Molded base plinth
    add_arc_solid(bm, [(5.04, 0.0), (5.68, 0.0), (5.68, 0.24), (5.62, 0.30),
                       (5.58, 0.40), (5.14, 0.40), (5.10, 0.30), (5.04, 0.24)],
                  -ha, ha, segs=10, mat_idx=1, r_pivot=r_piv)
    # Main curved wall body
    add_arc_solid(bm, [(5.16, 0.40), (5.56, 0.40), (5.56, 5.58), (5.16, 5.58)],
                  -ha, ha, segs=10, mat_idx=0, r_pivot=r_piv)
    # Recessed-look darker framing band & horizontal marble impost
    add_arc_solid(bm, [(5.11, 2.95), (5.61, 2.95), (5.61, 3.16), (5.11, 3.16)],
                  -ha, ha, segs=10, mat_idx=1, r_pivot=r_piv)
    # Upper capital cornice meeting peristyle soffit at local z = 6.00
    add_arc_solid(bm, [(5.14, 5.58), (5.58, 5.58), (5.65, 5.74), (5.70, 5.88),
                       (5.70, 6.00), (5.02, 6.00), (5.02, 5.88), (5.07, 5.74)],
                  -ha, ha, segs=10, mat_idx=1, r_pivot=r_piv)
    return finalize_mesh(bm, 'CellaPier', [mats['travertine'], mats['marble']]), r_piv


def build_triglyph_mesh(mats):
    bm = bmesh.new()
    add_box(bm, 0.025, 0.0, 0.0, 0.05, 0.31, 0.50, mat_idx=0, bevel=0.004)
    for dy in (-0.105, 0.0, 0.105):
        add_box(bm, 0.068, dy, -0.005, 0.055, 0.064, 0.44, mat_idx=0, bevel=0.008)
    add_box(bm, 0.062, 0.0, 0.23, 0.075, 0.34, 0.05, mat_idx=0, bevel=0.005)
    return finalize_mesh(bm, 'Triglyph', [mats['marble']])


def build_patera_mesh(mats):
    bm = bmesh.new()
    ry = Matrix.Rotation(math.pi / 2.0, 4, 'Y')
    add_torus(bm, 0.165, 0.032, u_segs=22, v_segs=10, mat_idx=0, xf=Matrix.Translation((0.025, 0.0, 0.0)) @ ry)
    add_torus(bm, 0.105, 0.016, u_segs=18, v_segs=8, mat_idx=1, xf=Matrix.Translation((0.024, 0.0, 0.0)) @ ry)
    ret = bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=8, radius=0.068,
                                    matrix=Matrix.Translation((0.030, 0.0, 0.0)) @ Matrix.Diagonal((0.55, 1.0, 1.0, 1.0)))
    for f in {f for v in ret['verts'] for f in v.link_faces}:
        f.material_index = 0
        f.smooth = True
    return finalize_mesh(bm, 'PateraMedallion', [mats['gold'], mats['marble']])


def build_entablature_arc_meshes(mats):
    ha = math.pi / 8.0
    r_piv = R_COL
    # Architrave (local z = 0.00 .. 0.42)
    bm = bmesh.new()
    arch_p = [(6.84, 0.0), (7.72, 0.0), (7.72, 0.12), (7.77, 0.12), (7.77, 0.24),
              (7.82, 0.24), (7.82, 0.35), (7.88, 0.38), (7.88, 0.42), (6.84, 0.42)]
    add_arc_solid(bm, arch_p, -ha, ha, segs=12, mat_idx=0, r_pivot=r_piv)
    m_arch = finalize_mesh(bm, 'CircArchitraveArc', [mats['travertine']])

    # Frieze backing (local z = 0.00 .. 0.56)
    bm = bmesh.new()
    add_arc_solid(bm, [(6.84, 0.0), (7.76, 0.0), (7.76, 0.56), (6.84, 0.56)],
                  -ha, ha, segs=12, mat_idx=0, r_pivot=r_piv)
    m_frieze = finalize_mesh(bm, 'CircFriezeArc', [mats['travertine_deep']])

    # Dentil band & projecting cornice (local z = 0.00 .. 0.44)
    bm = bmesh.new()
    corn_p = [(6.80, 0.0), (7.80, 0.0), (7.80, 0.12), (7.98, 0.15), (8.24, 0.19),
              (8.26, 0.31), (8.34, 0.37), (8.38, 0.44), (6.80, 0.44)]
    add_arc_solid(bm, corn_p, -ha, ha, segs=14, mat_idx=0, r_pivot=r_piv)
    n_dent = 12
    for i in range(n_dent):
        a = -ha + (2.0 * ha) * (i + 0.5) / n_dent
        rm = 7.87
        add_box(bm, rm * math.cos(a) - r_piv, rm * math.sin(a), 0.06,
                0.18, 0.13, 0.11, mat_idx=0, bevel=0.005, rot_mat=Matrix.Rotation(a, 4, 'Z'))
    m_corn = finalize_mesh(bm, 'CircCorniceArc', [mats['marble']])
    return m_arch, m_frieze, m_corn, r_piv


def build_drum_arc_meshes(mats):
    ha = math.pi / 8.0
    r_piv = 6.72
    bm = bmesh.new()
    # Base plinth band
    add_arc_solid(bm, [(6.20, 0.0), (7.38, 0.0), (7.38, 0.24), (7.28, 0.34), (6.20, 0.34)],
                  -ha, ha, segs=12, mat_idx=1, r_pivot=r_piv)
    # Main attic wall (local z = 0.34 .. 2.50)
    add_arc_solid(bm, [(6.20, 0.34), (7.12, 0.34), (7.12, 2.50), (6.20, 2.50)],
                  -ha, ha, segs=12, mat_idx=0, r_pivot=r_piv)
    # Contrasting decorative recessed-frame panel slabs between pilasters
    for pa in (0.0,):
        add_arc_solid(bm, [(7.08, 0.62), (7.17, 0.62), (7.17, 2.18), (7.08, 2.18)],
                      pa - math.radians(6.5), pa + math.radians(6.5), segs=6, mat_idx=2, r_pivot=r_piv)
    for pa in (-ha, ha):
        a0 = max(-ha, pa - math.radians(6.5))
        a1 = min(ha, pa + math.radians(6.5))
        add_arc_solid(bm, [(7.08, 0.62), (7.17, 0.62), (7.17, 2.18), (7.08, 2.18)],
                      a0, a1, segs=4, mat_idx=2, r_pivot=r_piv)
    # 2 marble vertical pilasters aligned strictly above the 16 peristyle columns (±11.25°)
    for pa in (-math.pi / 16.0, math.pi / 16.0):
        rot = Matrix.Rotation(pa, 4, 'Z')
        ca, sa = math.cos(pa), math.sin(pa)
        add_box(bm, 7.18 * ca - r_piv, 7.18 * sa, 1.42, 0.22, 0.56, 2.16, mat_idx=1, bevel=0.01, rot_mat=rot)
        add_box(bm, 7.22 * ca - r_piv, 7.22 * sa, 0.44, 0.28, 0.66, 0.20, mat_idx=1, bevel=0.01, rot_mat=rot)
        add_box(bm, 7.22 * ca - r_piv, 7.22 * sa, 2.38, 0.30, 0.68, 0.22, mat_idx=1, bevel=0.01, rot_mat=rot)
    m_wall = finalize_mesh(bm, 'DrumWallArc', [mats['travertine'], mats['marble'], mats['travertine_deep']])

    bm = bmesh.new()
    cp = [(6.18, 0.0), (7.18, 0.0), (7.28, 0.08), (7.44, 0.14), (7.46, 0.25),
          (7.52, 0.33), (6.18, 0.33)]
    add_arc_solid(bm, cp, -ha, ha, segs=12, mat_idx=0, r_pivot=r_piv)
    m_corn = finalize_mesh(bm, 'DrumCorniceArc', [mats['marble']])
    return m_wall, m_corn, r_piv


def build_gable_saddle_mesh(mats):
    bm = bmesh.new()
    half_w = 4.96
    h_peak = 2.22
    y_front = -10.44
    xs = [-4.68 + 9.36 * i / 16.0 for i in range(17)]
    slices = []
    for x in xs:
        zt = h_peak * (1.0 - abs(x) / half_w)
        yb = -math.sqrt(max(1.0, 6.72 ** 2 - x ** 2))
        slices.append([
            bm.verts.new((x, y_front, 0.0)),
            bm.verts.new((x, y_front, zt)),
            bm.verts.new((x, yb, zt)),
            bm.verts.new((x, yb, 0.0)),
        ])
    for i in range(len(slices) - 1):
        sa, sb = slices[i], slices[i + 1]
        for k in range(4):
            nk = (k + 1) % 4
            mi = 0 if k == 0 else (1 if k == 1 else 0)
            safe_face(bm, [sa[k], sb[k], sb[nk], sa[nk]], mi, False)
    safe_face(bm, list(reversed(slices[0])), 0, False)
    safe_face(bm, list(slices[-1]), 0, False)

    # Standing-seam pitched stone roof ribs
    for side in (-1.0, 1.0):
        ang_slope = -side * math.atan2(h_peak, half_w)
        rmat = Matrix.Rotation(ang_slope, 4, 'Y')
        for ry in (-10.15, -9.45, -8.75, -8.05, -7.35, -6.65):
            r_lim = math.sqrt(max(0.0, 7.05 ** 2 - ry ** 2)) if abs(ry) < 7.05 else 0.0
            x_start = max(0.06, r_lim)
            x_end = 4.66
            if x_end - x_start < 0.35:
                continue
            xm = side * 0.5 * (x_start + x_end)
            span = (x_end - x_start) / math.cos(abs(ang_slope))
            zm = h_peak * (1.0 - abs(xm) / half_w) + 0.045
            add_box(bm, xm, ry, zm, span, 0.11, 0.09, mat_idx=2, bevel=0.008, rot_mat=rmat)
    return finalize_mesh(bm, 'GableSaddle', [mats['travertine_deep'], mats['travertine'], mats['marble']])


def build_raking_cornice_mesh(mats, side):
    bm = bmesh.new()
    half_w = 4.96
    h_peak = 2.22
    slope = h_peak / half_w
    prof_yz = [
        (-10.28, -0.05), (-10.56, -0.05), (-10.64, 0.04), (-10.94, 0.06),
        (-10.98, 0.16), (-11.04, 0.21), (-11.10, 0.30), (-10.28, 0.30),
    ]
    x_end = side * 5.20
    xs = [0.0, x_end]
    rings = []
    for x in xs:
        zb = h_peak - slope * abs(x)
        rings.append([bm.verts.new((x, y, zb + dz)) for y, dz in prof_yz])
    np = len(prof_yz)
    for k in range(np):
        nk = (k + 1) % np
        safe_face(bm, [rings[0][k], rings[1][k], rings[1][nk], rings[0][nk]], 0, False)
    safe_face(bm, list(rings[0]), 0, False)
    safe_face(bm, list(reversed(rings[1])), 0, False)
    # Raking dentils along front underside
    rot_y = Matrix.Rotation(-side * math.atan(slope), 4, 'Y')
    for i in range(18):
        x = side * (0.26 + i * 0.255)
        zb = h_peak - slope * abs(x) - 0.03
        add_box(bm, x, -10.64, zb, 0.12, 0.17, 0.10, mat_idx=0, bevel=0.004, rot_mat=rot_y)
    # Shift pivot to center of beam for balanced drop
    piv_x = side * 2.55
    piv_z = h_peak * 0.5
    bmesh.ops.transform(bm, matrix=Matrix.Translation((-piv_x, 10.68, -piv_z)), verts=bm.verts)
    return finalize_mesh(bm, f'RakingCornice_{"R" if side > 0 else "L"}', [mats['marble']]), (piv_x, -10.68, piv_z)


def build_pediment_relief_mesh(mats):
    bm = bmesh.new()
    rx = Matrix.Rotation(math.pi / 2.0, 4, 'X')
    cz = 0.84
    # Central gilded sunburst medallion (clipeus)
    add_torus(bm, 0.43, 0.055, u_segs=32, v_segs=12, mat_idx=1,
              xf=Matrix.Translation((0.0, -0.05, cz)) @ rx)
    add_torus(bm, 0.30, 0.025, u_segs=26, v_segs=10, mat_idx=0,
              xf=Matrix.Translation((0.0, -0.05, cz)) @ rx)
    ret = bmesh.ops.create_uvsphere(
        bm, u_segments=20, v_segments=12, radius=0.19,
        matrix=Matrix.Translation((0.0, -0.06, cz)) @ Matrix.Diagonal((1.0, 0.48, 1.0, 1.0)),
    )
    for f in {f for v in ret['verts'] for f in v.link_faces}:
        f.material_index = 1
        f.smooth = True
    # 16 sculpted golden sunburst rays
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        r_len = 0.27 if k % 2 == 0 else 0.19
        rm = 0.44 + 0.5 * r_len
        rot = Matrix.Rotation(ang, 4, 'Y')
        add_box(bm, rm * math.sin(ang), -0.045, cz + rm * math.cos(ang),
                0.046 if k % 2 == 0 else 0.032, 0.055, r_len, mat_idx=1, bevel=0.008, rot_mat=rot)
    # Flanking symmetrical carved marble garland swags & gilded rosettes
    for side in (-1.0, 1.0):
        pts = []
        for s in range(13):
            u = s / 12.0
            x = side * (0.72 + u * 2.55)
            z = (0.86 - 0.58 * u) - 0.20 * math.sin(math.pi * u)
            pts.append((x, z))
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            dx, dz = x1 - x0, z1 - z0
            seg_l = math.hypot(dx, dz) * 1.12
            ang = math.atan2(dz, dx)
            thick = 0.115 * (1.0 - 0.48 * (i / len(pts)))
            add_box(bm, 0.5 * (x0 + x1), -0.055, 0.5 * (z0 + z1),
                    seg_l, 0.095, thick, mat_idx=0, bevel=0.018,
                    rot_mat=Matrix.Rotation(-ang, 4, 'Y'))
        # Flanking laurel bosses
        for bx, bz, br in [(1.58, 0.78, 0.125), (2.48, 0.46, 0.095), (3.26, 0.26, 0.068)]:
            add_torus(bm, br, br * 0.28, u_segs=18, v_segs=8, mat_idx=1,
                      xf=Matrix.Translation((side * bx, -0.055, bz)) @ rx)
    return finalize_mesh(bm, 'PedimentRelief', [mats['marble'], mats['gold']])


def build_acroterion_mesh(mats):
    bm = bmesh.new()
    add_box(bm, 0.0, 0.0, 0.08, 0.44, 0.28, 0.16, mat_idx=0, bevel=0.012)
    rx = Matrix.Rotation(math.pi / 2.0, 4, 'X')
    for s in (-1.0, 1.0):
        add_torus(bm, 0.095, 0.036, u_segs=14, v_segs=8, mat_idx=0,
                  xf=Matrix.Translation((s * 0.17, 0.0, 0.20)) @ rx)
    for k in range(-3, 4):
        ang = k * math.radians(17.5)
        plen = 0.44 * (1.0 - 0.13 * abs(k))
        rot = Matrix.Rotation(ang, 4, 'Y')
        add_box(bm, 0.5 * plen * math.sin(ang), 0.0, 0.18 + 0.5 * plen * math.cos(ang),
                0.068 - 0.005 * abs(k), 0.085, plen, mat_idx=1 if k % 2 == 0 else 0,
                bevel=0.014, rot_mat=rot)
    return finalize_mesh(bm, 'Acroterion', [mats['marble'], mats['gold']])


def build_dome_gore_mesh(mats):
    bm = bmesh.new()
    ha = math.pi / 16.0
    r_piv = 4.25
    u_segs = 7
    v_segs = 18
    phi0, phi1 = math.radians(12.6), math.radians(74.8)
    thick = 0.32
    outer, inner = [], []
    for iv in range(v_segs + 1):
        t = iv / v_segs
        phi = phi0 + (phi1 - phi0) * t
        cp, sp = math.cos(phi), math.sin(phi)
        r_o = DOME_RX * cp
        z_o = Z_DOME_C + DOME_RZ * sp - Z_RING_TOP
        # Subtle classical horizontal stone banding
        if iv in (4, 8, 12, 15):
            r_o += 0.020
        nx, nz = DOME_RZ * cp, DOME_RX * sp
        nl = math.hypot(nx, nz)
        nx, nz = nx / nl, nz / nl
        r_i, z_i = r_o - thick * nx, z_o - thick * nz
        ro_row, ri_row = [], []
        for iu in range(u_segs + 1):
            a = -ha + 2.0 * ha * (iu / u_segs)
            ca, sa = math.cos(a), math.sin(a)
            ro_row.append(bm.verts.new((r_o * ca - r_piv, r_o * sa, z_o)))
            ri_row.append(bm.verts.new((r_i * ca - r_piv, r_i * sa, z_i)))
        outer.append(ro_row)
        inner.append(ri_row)
    for iv in range(v_segs):
        for iu in range(u_segs):
            safe_face(bm, [outer[iv][iu], outer[iv][iu + 1], outer[iv + 1][iu + 1], outer[iv + 1][iu]], 0, True)
            safe_face(bm, [inner[iv][iu], inner[iv + 1][iu], inner[iv + 1][iu + 1], inner[iv][iu + 1]], 0, True)
    for iu in range(u_segs):
        safe_face(bm, [inner[0][iu], inner[0][iu + 1], outer[0][iu + 1], outer[0][iu]], 0, False)
        safe_face(bm, [outer[-1][iu], outer[-1][iu + 1], inner[-1][iu + 1], inner[-1][iu]], 0, False)
    for iv in range(v_segs):
        safe_face(bm, [inner[iv][0], outer[iv][0], outer[iv + 1][0], inner[iv + 1][0]], 0, False)
        safe_face(bm, [outer[iv][-1], inner[iv][-1], inner[iv + 1][-1], outer[iv + 1][-1]], 0, False)
    return finalize_mesh(bm, 'DomeGore', [mats['travertine']]), r_piv


def build_dome_rib_mesh(mats):
    bm = bmesh.new()
    r_piv = 4.35
    v_segs = 22
    phi0, phi1 = math.radians(11.8), math.radians(75.4)
    rings = []
    for iv in range(v_segs + 1):
        t = iv / v_segs
        phi = phi0 + (phi1 - phi0) * t
        cp, sp = math.cos(phi), math.sin(phi)
        r_o = DOME_RX * cp
        z_o = Z_DOME_C + DOME_RZ * sp - Z_RING_TOP
        nx, nz = DOME_RZ * cp, DOME_RX * sp
        nl = math.hypot(nx, nz)
        nx, nz = nx / nl, nz / nl
        hw = 0.175 * (1.0 - 0.48 * t)
        proj = 0.235 * (1.0 - 0.36 * t)
        # Stepped 3-tier molded rib cross-section (embed -0.09 inside shell)
        prof = [
            (-0.09, -hw), (proj * 0.55, -hw), (proj * 0.65, -hw * 0.64),
            (proj, -hw * 0.46), (proj, hw * 0.46), (proj * 0.65, hw * 0.64),
            (proj * 0.55, hw), (-0.09, hw),
        ]
        rings.append([bm.verts.new((r_o + dn * nx - r_piv, y, z_o + dn * nz)) for dn, y in prof])
    np = len(rings[0])
    for iv in range(v_segs):
        ra, rb = rings[iv], rings[iv + 1]
        for k in range(np):
            nk = (k + 1) % np
            safe_face(bm, [ra[k], ra[nk], rb[nk], rb[k]], 0, True)
    safe_face(bm, list(reversed(rings[0])), 0, False)
    safe_face(bm, list(rings[-1]), 0, False)
    # Console foot block seated on compression ring 3
    add_box(bm, 6.18 - r_piv, 0.0, 0.14, 0.42, 0.42, 0.30, mat_idx=0, bevel=0.02)
    return finalize_mesh(bm, 'DomeRib', [mats['marble']]), r_piv


def build_lantern_mesh(mats):
    bm = bmesh.new()
    # 8 miniature open cupola colonnettes (local z = 0.0 .. 0.82)
    for k in range(8):
        ang = (k + 0.5) * math.pi / 4.0
        cx, cy = 1.40 * math.cos(ang), 1.40 * math.sin(ang)
        add_lathe(bm, [(0.0, 0.0), (0.13, 0.0), (0.13, 0.08), (0.092, 0.12),
                       (0.080, 0.70), (0.125, 0.76), (0.135, 0.82), (0.0, 0.82)],
                  segs=16, mat_idx=0, smooth=True, offset=(cx, cy, 0.0))
    # Lantern molded cornice ring + inlaid gold trim
    add_lathe(bm, [(1.06, 0.82), (1.58, 0.82), (1.72, 0.90), (1.76, 1.00),
                   (1.66, 1.04), (1.06, 1.04)], segs=40, mat_idx=0, smooth=True, close_loop=True)
    add_torus(bm, 1.73, 0.028, u_segs=40, v_segs=10, mat_idx=1, xf=Matrix.Translation((0.0, 0.0, 0.95)))
    # Miniature curved cupola cap dome (z = 1.02 .. 1.48)
    cap_prof = [(1.48, 1.02)]
    for i in range(1, 11):
        t = i / 10.0
        a = t * math.radians(78.0)
        cap_prof.append((0.40 + 1.08 * math.cos(a), 1.02 + 0.47 * math.sin(a)))
    cap_prof.append((0.0, 1.49))
    cap_prof.append((0.0, 1.02))
    add_lathe(bm, cap_prof, segs=32, mat_idx=0, smooth=True)
    # 8 delicate mini ribs on the cupola cap
    for k in range(8):
        ang = (k + 0.5) * math.pi / 4.0
        rot = Matrix.Rotation(ang, 4, 'Z')
        for i in range(5):
            a = (i + 0.5) / 5.0 * math.radians(72.0)
            r = 0.42 + 1.08 * math.cos(a)
            z = 1.03 + 0.47 * math.sin(a)
            tilt = Matrix.Rotation(a - math.pi / 2.0, 4, 'Y')
            add_box(bm, r * math.cos(ang), r * math.sin(ang), z,
                    0.22, 0.085, 0.08, mat_idx=1, bevel=0.01, rot_mat=rot @ tilt)
    return finalize_mesh(bm, 'LanternCupola', [mats['marble'], mats['gold']])


def build_finial_mesh(mats):
    bm = bmesh.new()
    # Turned bronze/gold pedestal
    ped = [
        (0.0, 0.0), (0.45, 0.0), (0.45, 0.08), (0.37, 0.14), (0.31, 0.22),
        (0.24, 0.28), (0.28, 0.34), (0.20, 0.38), (0.0, 0.38),
    ]
    add_lathe(bm, ped, segs=32, mat_idx=0, smooth=True)
    add_torus(bm, 0.40, 0.032, u_segs=28, v_segs=10, mat_idx=1, xf=Matrix.Translation((0.0, 0.0, 0.11)))
    # 8 miniature lotus calyx petals cradling the golden orb
    for k in range(8):
        add_acanthus_leaf(bm, k * math.pi / 4.0, 0.28, 0.34, 0.20, 0.37, 0.14, mat_idx=0)
    # Burnished golden orb + equatorial molding band
    ret = bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=18, radius=0.34,
                                    matrix=Matrix.Translation((0.0, 0.0, 0.68)))
    for f in {f for v in ret['verts'] for f in v.link_faces}:
        f.material_index = 0
        f.smooth = True
    add_torus(bm, 0.345, 0.030, u_segs=32, v_segs=10, mat_idx=0, xf=Matrix.Translation((0.0, 0.0, 0.68)))
    # Tapered crowning spire & sunburst collar (z = 0.98 .. 1.87)
    spire = [
        (0.0, 0.96), (0.16, 0.98), (0.19, 1.04), (0.12, 1.09), (0.15, 1.15),
        (0.11, 1.24), (0.068, 1.48), (0.032, 1.72), (0.052, 1.76), (0.008, 1.87), (0.0, 1.88),
    ]
    add_lathe(bm, spire, segs=24, mat_idx=0, smooth=True)
    for k in range(8):
        ang = k * math.pi / 4.0
        add_box(bm, 0.19 * math.cos(ang), 0.19 * math.sin(ang), 1.05,
                0.15, 0.030, 0.036, mat_idx=0, bevel=0.005, rot_mat=Matrix.Rotation(ang, 4, 'Z'))
    return finalize_mesh(bm, 'GoldenFinial', [mats['gold'], mats['bronze']])


def build_armillary_meshes(mats):
    # Marble & dark-marble altar pedestal (local z = 0.0 .. 1.88)
    bm = bmesh.new()
    add_lathe(bm, [(0.0, 0.0), (1.42, 0.0), (1.42, 0.18), (1.14, 0.18), (1.14, 0.38), (0.0, 0.38)],
              segs=32, mat_idx=1, smooth=True)
    add_lathe(bm, [(0.0, 0.38), (0.86, 0.38), (0.82, 0.50), (0.64, 0.56), (0.60, 1.42),
                   (0.84, 1.54), (0.90, 1.66), (0.0, 1.66)],
              segs=32, mat_idx=0, smooth=True)
    add_torus(bm, 0.65, 0.032, u_segs=32, v_segs=10, mat_idx=2, xf=Matrix.Translation((0.0, 0.0, 1.42)))
    add_lathe(bm, [(0.0, 1.66), (0.46, 1.66), (0.36, 1.80), (0.42, 1.88), (0.0, 1.88)],
              segs=24, mat_idx=3, smooth=True)
    m_ped = finalize_mesh(bm, 'AltarPedestal', [mats['marble'], mats['marble_dark'], mats['gold'], mats['bronze']])

    # Rotating golden armillary meridian rings + glowing eternal flame core
    bm = bmesh.new()
    tilts = [
        Matrix.Rotation(math.radians(24), 4, 'X'),
        Matrix.Rotation(math.radians(68), 4, 'Y') @ Matrix.Rotation(math.radians(30), 4, 'Z'),
        Matrix.Rotation(math.radians(-58), 4, 'X') @ Matrix.Rotation(math.radians(55), 4, 'Y'),
    ]
    for rad, xf in zip((0.80, 0.70, 0.60), tilts):
        add_torus(bm, rad, 0.036, u_segs=36, v_segs=12, mat_idx=0, xf=xf)
    ret = bmesh.ops.create_uvsphere(bm, u_segments=22, v_segments=14, radius=0.25)
    for f in {f for v in ret['verts'] for f in v.link_faces}:
        f.material_index = 1
        f.smooth = True
    m_orb = finalize_mesh(bm, 'ArmillarySphere', [mats['gold'], mats['ember']])
    return m_ped, m_orb


def build_brazier_mesh(mats):
    bm = bmesh.new()
    add_box(bm, 0.0, 0.0, 0.08, 0.78, 0.78, 0.16, mat_idx=0, bevel=0.015)
    add_lathe(bm, [(0.0, 0.16), (0.30, 0.16), (0.20, 0.28), (0.17, 0.42),
                   (0.42, 0.56), (0.50, 0.66), (0.44, 0.68), (0.34, 0.56), (0.0, 0.52)],
              segs=28, mat_idx=1, smooth=True)
    add_torus(bm, 0.47, 0.026, u_segs=28, v_segs=10, mat_idx=2, xf=Matrix.Translation((0.0, 0.0, 0.66)))
    ret = bmesh.ops.create_uvsphere(bm, u_segments=18, v_segments=10, radius=0.31,
                                    matrix=Matrix.Translation((0.0, 0.0, 0.60)) @ Matrix.Diagonal((1.0, 1.0, 0.62, 1.0)))
    for f in {f for v in ret['verts'] for f in v.link_faces}:
        f.material_index = 3
        f.smooth = True
    return finalize_mesh(bm, 'EntranceBrazier', [mats['marble'], mats['bronze'], mats['gold'], mats['ember']])


# ---------------------------------------------------------------------------
# Smooth Monotone Hermite Spline for Orbital Camera
# ---------------------------------------------------------------------------
def eval_hermite(knots, frame):
    if frame <= knots[0][0]:
        return knots[0][1]
    if frame >= knots[-1][0]:
        return knots[-1][1]
    n = len(knots)
    secs = [(knots[i + 1][1] - knots[i][1]) / (knots[i + 1][0] - knots[i][0]) for i in range(n - 1)]
    tang = [0.0] * n
    tang[0] = secs[0] * 0.45
    tang[-1] = secs[-1] * 0.25
    for i in range(1, n - 1):
        tang[i] = 0.0 if secs[i - 1] * secs[i] <= 0.0 else 0.5 * (secs[i - 1] + secs[i])
    for i in range(n - 1):
        t0, y0 = knots[i]
        t1, y1 = knots[i + 1]
        if t0 <= frame <= t1:
            h = t1 - t0
            s = (frame - t0) / h
            s2, s3 = s * s, s * s * s
            return ((2 * s3 - 3 * s2 + 1) * y0 + (s3 - 2 * s2 + s) * h * tang[i]
                    + (-2 * s3 + 3 * s2) * y1 + (s3 - s2) * h * tang[i + 1])
    return knots[-1][1]


# ---------------------------------------------------------------------------
# Render, Cycles Metal GPU & Golden-Hour Sky Setup
# ---------------------------------------------------------------------------
def configure_render_and_world(scene, render_prefix):
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.render.fps = FPS
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.use_file_extension = True
    scene.render.filepath = render_prefix

    scene.render.engine = 'CYCLES'
    try:
        if 'cycles' not in bpy.context.preferences.addons:
            bpy.ops.preferences.addon_enable(module='cycles')
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'METAL'
        prefs.get_devices()
        metal_ok = False
        for dev in prefs.devices:
            is_metal = (dev.type == 'METAL')
            dev.use = is_metal
            if is_metal:
                metal_ok = True
        scene.cycles.device = 'GPU' if metal_ok else 'CPU'
    except Exception:
        scene.cycles.device = 'CPU'

    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.sample_clamp_indirect = 10.0

    scene.display_settings.display_device = 'sRGB'
    scene.view_settings.view_transform = 'AgX'
    for look in ('AgX - Medium High Contrast', 'AgX - Punchy', 'None'):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            pass
    scene.view_settings.exposure = -0.10

    # Physical Golden-Hour Sky Bounce + Matched Explicit Sun Lamp
    sun_az = math.radians(54.0)
    sun_el = math.radians(16.5)

    world = bpy.data.worlds.new('GoldenHourSky')
    scene.world = world
    nt = enable_nodes(world)
    nt.nodes.clear()

    w_out = nt.nodes.new('ShaderNodeOutputWorld')
    sky = nt.nodes.new('ShaderNodeTexSky')
    chosen_sky = None
    for st in ('MULTIPLE_SCATTERING', 'SINGLE_SCATTERING', 'NISHITA', 'HOSEK_WILKIE'):
        try:
            sky.sky_type = st
            chosen_sky = st
            break
        except TypeError:
            pass
    for attr, val in (
        ('sun_disc', False),
        ('sun_elevation', sun_el),
        ('sun_rotation', sun_az),
        ('sun_intensity', 1.0),
        ('sun_size', math.radians(1.2)),
        ('altitude', 180.0),
        ('air_density', 1.30),
        ('dust_density', 1.95),
        ('ozone_density', 1.50),
    ):
        if hasattr(sky, attr):
            setattr(sky, attr, val)

    is_phys = chosen_sky in ('MULTIPLE_SCATTERING', 'SINGLE_SCATTERING', 'NISHITA')
    bg_lit = nt.nodes.new('ShaderNodeBackground')
    bg_lit.inputs['Strength'].default_value = 0.19 if is_phys else 0.75
    nt.links.new(sky.outputs['Color'], bg_lit.inputs['Color'])

    bg_cam = nt.nodes.new('ShaderNodeBackground')
    bg_cam.inputs['Strength'].default_value = 0.22 if is_phys else 0.85
    nt.links.new(sky.outputs['Color'], bg_cam.inputs['Color'])

    lp = nt.nodes.new('ShaderNodeLightPath')
    mix_s = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mix_s.inputs['Fac'])
    nt.links.new(bg_lit.outputs['Background'], mix_s.inputs[1])
    nt.links.new(bg_cam.outputs['Background'], mix_s.inputs[2])
    nt.links.new(mix_s.outputs['Shader'], w_out.inputs['Surface'])

    # Warm Golden-Hour Key Sun (front-left raking cross-light)
    dir_to_sun = Vector((-math.sin(sun_az) * math.cos(sun_el),
                         -math.cos(sun_az) * math.cos(sun_el),
                         math.sin(sun_el)))
    sun_data = bpy.data.lights.new('GoldenSun', type='SUN')
    sun_data.color = (1.0, 0.79, 0.54)
    sun_data.energy = 5.6
    sun_data.angle = math.radians(1.35)
    sun_obj = bpy.data.objects.new('GoldenSun', sun_data)
    sun_obj.rotation_euler = (-dir_to_sun).to_track_quat('-Z', 'Y').to_euler()
    scene.collection.objects.link(sun_obj)


# ---------------------------------------------------------------------------
# Main Monument Assembly & Choreography
# ---------------------------------------------------------------------------
def build_scene():
    base_dir = Path(__file__).resolve().parent
    blend_path = base_dir / 'monument.blend'
    render_dir = base_dir / 'render'
    render_dir.mkdir(parents=True, exist_ok=True)
    render_prefix = str(render_dir / 'frame_')

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_render_and_world(scene, render_prefix)

    col = bpy.data.collections.new('Monument')
    scene.collection.children.link(col)
    mats = create_materials()

    # -----------------------------------------------------------------------
    # Vast Sunlit Forum Ground Plane (always visible)
    # -----------------------------------------------------------------------
    bm = bmesh.new()
    add_lathe(bm, [(0.0, -0.25), (145.0, -0.25), (145.0, 0.0), (0.0, 0.0)],
              segs=96, mat_idx=0, smooth=False)
    m_ground = finalize_mesh(bm, 'ForumGround', [mats['plaza']])
    link_obj(col, 'ForumGround', m_ground)

    # -----------------------------------------------------------------------
    # STAGE 1 (Frames 1–40): Radial Outer Apron, Stepped Plinth & Grand Stairs
    # -----------------------------------------------------------------------
    bm = bmesh.new()
    ha_w = math.radians(6.95)
    r_w_piv = 13.45
    add_arc_solid(bm, [(11.55, -0.02), (15.35, -0.02), (15.35, 0.045), (15.32, 0.06),
                       (11.58, 0.06), (11.55, 0.045)], -ha_w, ha_w, segs=4, mat_idx=0, r_pivot=r_w_piv)
    m_wedge = finalize_mesh(bm, 'ApronWedge', [mats['travertine_deep']])
    for k in range(24):
        ang = math.radians(-90.0 + 7.5 + k * 15.0)
        # Leave clean passage right at the front grand staircase
        wx, wy = r_w_piv * math.cos(ang), r_w_piv * math.sin(ang)
        if wy < -10.5 and abs(wx) < 5.0:
            continue
        obj = link_obj(col, f'ApronWedge_{k:02d}', m_wedge,
                       loc=(wx, wy, 0.0), rot=(0.0, 0.0, ang), split_angle=35)
        dist_ang = abs(math.atan2(math.sin(ang + math.pi / 2.0), math.cos(ang + math.pi / 2.0))) / math.pi
        t0 = 1 + dist_ang * 12.0
        animate_rise(obj, t0, t0 + 9, dz=-0.10)

    # 5 concentric circular stepped plinth rings (crepidoma -> Z = 1.60)
    step_radii = [11.40, 10.65, 9.90, 9.15, 8.40]
    step_h = 0.32
    for i, r_out in enumerate(step_radii):
        z0 = i * step_h
        bm = bmesh.new()
        add_lathe(bm, [(0.0, -0.02), (r_out, -0.02), (r_out, step_h - 0.018),
                       (r_out - 0.018, step_h), (0.0, step_h)],
                  segs=80, mat_idx=0, smooth=True)
        m_step = finalize_mesh(bm, f'PlinthStep_{i}', [mats['travertine']])
        obj = link_obj(col, f'PlinthStep_{i}', m_step, loc=(0.0, 0.0, z0), split_angle=35)
        animate_rise(obj, 5 + i * 3.8, 16 + i * 3.8, dz=-(step_h + 0.03))

    # Projecting Front Portico Podium (flush threshold at Z = 1.604)
    bm = bmesh.new()
    add_box(bm, 0.0, -8.70, 0.802, 9.52, 4.20, 1.604, mat_idx=0, bevel=0.02)
    add_box(bm, 0.0, -8.70, 1.56, 9.66, 4.30, 0.09, mat_idx=1, bevel=0.014)
    m_pod = finalize_mesh(bm, 'PorticoPodium', [mats['travertine'], mats['marble']])
    pod_obj = link_obj(col, 'PorticoPodium', m_pod)
    animate_rise(pod_obj, 15, 29, dz=-1.64)

    # 8 Grand Front Approach Stair Treads (Y = -10.80 .. -14.00)
    for s in range(8):
        zs = (7 - s) * 0.20
        yc = -11.00 - s * 0.40
        h_s = zs + 0.20
        bm = bmesh.new()
        add_box(bm, 0.0, yc, 0.5 * h_s, 7.90, 0.42, h_s, mat_idx=0, bevel=0.012)
        m_st = finalize_mesh(bm, f'StairTread_{s}', [mats['travertine']])
        st_obj = link_obj(col, f'StairTread_{s}', m_st)
        animate_rise(st_obj, 19 + s * 1.4, 27 + s * 1.4, dz=-(h_s + 0.02))

    # Flanking Cheek Walls (parotids) along the grand staircase
    for side, tag in ((-1.0, 'L'), (1.0, 'R')):
        bm = bmesh.new()
        cx = side * 4.40
        add_box(bm, cx, -12.48, 0.90, 0.92, 3.44, 1.80, mat_idx=0, bevel=0.018)
        add_box(bm, cx, -12.48, 1.84, 1.04, 3.56, 0.10, mat_idx=1, bevel=0.015)
        add_box(bm, cx, -12.48, 0.14, 1.04, 3.56, 0.28, mat_idx=1, bevel=0.015)
        m_cw = finalize_mesh(bm, f'CheekWall_{tag}', [mats['travertine_deep'], mats['marble']])
        cw_obj = link_obj(col, f'CheekWall_{tag}', m_cw)
        animate_rise(cw_obj, 22, 35, dz=-1.92)

    # Stylized Inlaid Marble Floor Medallion & 16-Point Antique Gold Compass Star
    bm = bmesh.new()
    add_lathe(bm, [(0.0, 0.0), (6.20, 0.0), (6.20, 0.026), (0.0, 0.026)], segs=72, mat_idx=1, smooth=False)
    add_lathe(bm, [(0.0, 0.024), (5.55, 0.024), (5.55, 0.032), (0.0, 0.032)], segs=72, mat_idx=0, smooth=False)
    add_lathe(bm, [(2.85, 0.030), (3.12, 0.030), (3.12, 0.037), (2.85, 0.037)],
              segs=64, mat_idx=1, smooth=False, close_loop=True)
    for k in range(16):
        ang = k * math.pi / 8.0
        r_len = 4.65 if k % 2 == 0 else 3.35
        w_ray = 0.22 if k % 2 == 0 else 0.13
        add_box(bm, 0.5 * r_len * math.cos(ang), 0.5 * r_len * math.sin(ang), 0.037,
                r_len, w_ray, 0.014, mat_idx=2, rot_mat=Matrix.Rotation(ang, 4, 'Z'))
    m_med = finalize_mesh(bm, 'FloorMedallion', [mats['marble'], mats['marble_dark'], mats['gold']])
    med_obj = link_obj(col, 'FloorMedallion', m_med, loc=(0.0, 0.0, Z_FLOOR))
    animate_rise(med_obj, 26, 39, dz=-0.06)

    # -----------------------------------------------------------------------
    # STAGE 2 (Frames 34–96): Inner Cella Piers, Sanctuary, Braziers & 22 Columns
    # -----------------------------------------------------------------------
    m_pier, r_pier = build_cella_pier_mesh(mats)
    for i, deg in enumerate((45.0, 135.0, 225.0, 315.0)):
        ang = math.radians(deg)
        p_obj = link_obj(col, f'CellaPier_{i}', m_pier,
                         loc=(r_pier * math.cos(ang), r_pier * math.sin(ang), Z_FLOOR),
                         rot=(0.0, 0.0, ang), split_angle=38)
        animate_drop(p_obj, 34 + i * 3.0, 49 + i * 3.0, dz=5.8)

    # Central Eternal-Flame Altar & Rotating Golden Armillary Sphere
    m_altar, m_arm = build_armillary_meshes(mats)
    altar_obj = link_obj(col, 'AltarPedestal', m_altar, loc=(0.0, 0.0, Z_FLOOR + 0.032), split_angle=38)
    animate_drop(altar_obj, 39, 53, dz=4.8)

    arm_obj = link_obj(col, 'ArmillarySphere', m_arm, loc=(0.0, 0.0, Z_FLOOR + 2.66))
    animate_drop(arm_obj, 46, 61, dz=5.0, spin_z=math.pi)
    # Slow majestic perpetual spin after locking in
    arm_obj.rotation_euler.z = 0.0
    arm_obj.keyframe_insert('rotation_euler', index=2, frame=61)
    arm_obj.rotation_euler.z = math.radians(150.0)
    arm_obj.keyframe_insert('rotation_euler', index=2, frame=FRAME_END)

    # Entrance Bronze Braziers on Cheek Wall Pedestals
    m_braz = build_brazier_mesh(mats)
    brazier_lights = []
    for i, sx in enumerate((-4.40, 4.40)):
        b_obj = link_obj(col, f'EntranceBrazier_{i}', m_braz, loc=(sx, -13.55, 1.89), split_angle=38)
        animate_drop(b_obj, 42 + i * 3, 55 + i * 3, dz=3.8)
        ld = bpy.data.lights.new(f'BrazierLight_{i}', type='POINT')
        ld.color = (1.0, 0.58, 0.20)
        ld.shadow_soft_size = 0.35
        ld.energy = 0.0
        lo = bpy.data.objects.new(f'BrazierLight_{i}', ld)
        lo.location = (sx, -13.55, 2.86)
        col.objects.link(lo)
        brazier_lights.append((ld, 210.0))

    # Central Sanctuary Warm Interior Glow Point Light
    core_ld = bpy.data.lights.new('SanctuaryGlow', type='POINT')
    core_ld.color = (1.0, 0.62, 0.24)
    core_ld.shadow_soft_size = 0.55
    core_ld.energy = 0.0
    core_lo = bpy.data.objects.new('SanctuaryGlow', core_ld)
    core_lo.location = (0.0, 0.0, Z_FLOOR + 2.66)
    col.objects.link(core_lo)
    brazier_lights.append((core_ld, 680.0))

    # Animate Flame Ignition & Subtle Golden Shimmer
    em_sock = mats['ember_bsdf'].inputs.get('Emission Strength')
    if em_sock is not None:
        em_sock.default_value = 0.0
        em_sock.keyframe_insert('default_value', frame=54)
        em_sock.default_value = 18.0
        em_sock.keyframe_insert('default_value', frame=64)
        for f in range(72, FRAME_END + 1, 12):
            em_sock.default_value = 18.0 + 2.2 * math.sin(f * 0.35)
            em_sock.keyframe_insert('default_value', frame=f)
    for idx, (ld, base_e) in enumerate(brazier_lights):
        ld.energy = 0.0
        ld.keyframe_insert('energy', frame=54)
        ld.energy = base_e
        ld.keyframe_insert('energy', frame=64)
        for f in range(72, FRAME_END + 1, 12):
            ld.energy = base_e * (1.0 + 0.11 * math.sin(f * 0.37 + idx * 1.9))
            ld.keyframe_insert('energy', frame=f)

    # 22 Fluted Corinthian Columns (16 Peristyle + 4 Front Portico + 2 Flank Portico)
    m_base = build_column_base_mesh(mats)
    m_shaft = build_column_shaft_mesh(mats)
    m_cap = build_column_capital_mesh(mats)

    col_specs = []
    for k in range(16):
        ang = math.radians(-90.0 + 11.25 + k * 22.5)
        cx, cy = R_COL * math.cos(ang), R_COL * math.sin(ang)
        # Wave parameter: 0 at front portico (-Y), 1 at rear (+Y)
        wave = abs(math.atan2(math.sin(ang + math.pi / 2.0), math.cos(ang + math.pi / 2.0))) / math.pi
        col_specs.append((f'Rot_{k:02d}', cx, cy, ang, wave))
    x_in = R_COL * math.sin(math.radians(11.25))
    x_out = R_COL * math.sin(math.radians(33.75))
    for i, (cx, cy, w) in enumerate([
        (-x_in, -10.10, 0.00), (x_in, -10.10, 0.00),
        (-x_out, -10.10, 0.08), (x_out, -10.10, 0.08),
        (-x_out, -8.10, 0.14), (x_out, -8.10, 0.14),
    ]):
        col_specs.append((f'Port_{i}', cx, cy, 0.0, w))

    for tag, cx, cy, rot_z, w in col_specs:
        b_obj = link_obj(col, f'ColBase_{tag}', m_base, loc=(cx, cy, Z_FLOOR),
                         rot=(0.0, 0.0, rot_z), split_angle=38)
        animate_drop(b_obj, 36 + w * 14.0, 45 + w * 14.0, dz=3.2)

        s_obj = link_obj(col, f'ColShaft_{tag}', m_shaft, loc=(cx, cy, Z_FLOOR + 0.48),
                         rot=(0.0, 0.0, rot_z), split_angle=40)
        animate_drop(s_obj, 48 + w * 21.0, 62 + w * 21.0, dz=6.6)

        c_obj = link_obj(col, f'ColCap_{tag}', m_cap, loc=(cx, cy, Z_FLOOR + 5.26),
                         rot=(0.0, 0.0, rot_z), split_angle=42)
        animate_drop(c_obj, 68 + w * 18.0, 79 + w * 18.0, dz=4.4)

    # -----------------------------------------------------------------------
    # STAGE 3 (Frames 86–142): Entablature, Carved Frieze & Triangular Pediment
    # -----------------------------------------------------------------------
    # Peristyle coffered soffit ceiling ring (bridges inner cella piers to architrave)
    bm = bmesh.new()
    add_lathe(bm, [(5.18, 0.0), (6.92, 0.0), (6.92, 0.34), (5.18, 0.34)],
              segs=64, mat_idx=0, smooth=False, close_loop=True)
    for k in range(16):
        ang = math.radians(-90.0 + 11.25 + k * 22.5)
        add_box(bm, 6.06 * math.cos(ang), 6.06 * math.sin(ang), -0.02,
                1.74, 0.38, 0.14, mat_idx=1, bevel=0.01, rot_mat=Matrix.Rotation(ang, 4, 'Z'))
    m_sof = finalize_mesh(bm, 'PeristyleSoffit', [mats['travertine_deep'], mats['marble']])
    sof_obj = link_obj(col, 'PeristyleSoffit', m_sof, loc=(0.0, 0.0, Z_COL_TOP + 0.02))
    animate_drop(sof_obj, 86, 100, dz=4.6)

    m_arch, m_frieze, m_corn, r_ent = build_entablature_arc_meshes(mats)
    for j in range(8):
        ang = j * math.pi / 4.0
        px, py = r_ent * math.cos(ang), r_ent * math.sin(ang)
        wave = abs(math.atan2(math.sin(ang + math.pi / 2.0), math.cos(ang + math.pi / 2.0))) / math.pi

        ao = link_obj(col, f'CircArch_{j}', m_arch, loc=(px, py, Z_COL_TOP),
                      rot=(0.0, 0.0, ang), split_angle=35)
        animate_drop(ao, 89 + wave * 11.0, 100 + wave * 11.0, dz=4.8)

        fo = link_obj(col, f'CircFrieze_{j}', m_frieze, loc=(px, py, Z_COL_TOP + 0.42),
                      rot=(0.0, 0.0, ang), split_angle=35)
        animate_drop(fo, 100 + wave * 11.0, 111 + wave * 11.0, dz=4.6)

        co = link_obj(col, f'CircCornice_{j}', m_corn, loc=(px, py, Z_COL_TOP + 0.98),
                      rot=(0.0, 0.0, ang), split_angle=35)
        animate_drop(co, 110 + wave * 11.0, 121 + wave * 11.0, dz=4.6)

    # Carved Triglyphs & Gilded Patera Medallions around circular frieze
    m_trig = build_triglyph_mesh(mats)
    m_pat = build_patera_mesh(mats)
    for k in range(32):
        ang = math.radians(k * 11.25)
        tx, ty = 7.75 * math.cos(ang), 7.75 * math.sin(ang)
        wave = abs(math.atan2(math.sin(ang + math.pi / 2.0), math.cos(ang + math.pi / 2.0))) / math.pi
        if not (ty < -6.10 and abs(tx) < 4.42):
            to = link_obj(col, f'CircTrig_{k:02d}', m_trig, loc=(tx, ty, Z_COL_TOP + 0.70),
                          rot=(0.0, 0.0, ang))
            animate_drop(to, 104 + wave * 11.0, 113 + wave * 11.0, dz=2.2)
        pang = math.radians(k * 11.25 + 5.625)
        mx, my = 7.75 * math.cos(pang), 7.75 * math.sin(pang)
        if not (my < -6.10 and abs(mx) < 4.42):
            po = link_obj(col, f'CircPat_{k:02d}', m_pat, loc=(mx, my, Z_COL_TOP + 0.70),
                          rot=(0.0, 0.0, pang), split_angle=45)
            animate_drop(po, 106 + wave * 11.0, 115 + wave * 11.0, dz=1.8)

    # Projecting Portico Architrave + Coffered Ceiling
    bm = bmesh.new()
    add_box(bm, 0.0, -10.10, 0.21, 9.04, 0.84, 0.42, mat_idx=0, bevel=0.012)
    add_box(bm, 0.0, -10.10, 0.39, 9.18, 0.96, 0.07, mat_idx=1, bevel=0.008)
    for sx in (-4.09, 4.09):
        add_box(bm, sx, -7.95, 0.21, 0.84, 4.30, 0.42, mat_idx=0, bevel=0.012)
        add_box(bm, sx, -7.95, 0.39, 0.96, 4.42, 0.07, mat_idx=1, bevel=0.008)
    # Recessed coffered soffit ceiling panel
    add_box(bm, 0.0, -8.35, 0.35, 7.60, 3.30, 0.16, mat_idx=2)
    for bx in (-1.43, 1.43):
        add_box(bm, bx, -8.35, 0.22, 0.36, 3.35, 0.18, mat_idx=1, bevel=0.008)
    add_box(bm, 0.0, -8.35, 0.22, 7.60, 0.36, 0.18, mat_idx=1, bevel=0.008)
    m_parch = finalize_mesh(bm, 'PorticoArchitrave', [mats['travertine'], mats['marble'], mats['travertine_deep']])
    animate_drop(link_obj(col, 'PorticoArchitrave', m_parch, loc=(0.0, 0.0, Z_COL_TOP)), 94, 107, dz=4.8)

    # Projecting Portico Carved Frieze + Front & Side Triglyphs/Medallions
    bm = bmesh.new()
    add_box(bm, 0.0, -10.08, 0.28, 8.92, 0.78, 0.56, mat_idx=0, bevel=0.008)
    for sx in (-4.07, 4.07):
        add_box(bm, sx, -7.95, 0.28, 0.78, 4.26, 0.56, mat_idx=0, bevel=0.008)
    m_pfrieze = finalize_mesh(bm, 'PorticoFrieze', [mats['travertine_deep']])
    animate_drop(link_obj(col, 'PorticoFrieze', m_pfrieze, loc=(0.0, 0.0, Z_COL_TOP + 0.42)), 103, 115, dz=4.6)

    for i, x in enumerate([-4.20 + 1.05 * n for n in range(9)]):
        to = link_obj(col, f'PortTrigF_{i}', m_trig, loc=(x, -10.46, Z_COL_TOP + 0.70),
                      rot=(0.0, 0.0, -math.pi / 2.0))
        animate_drop(to, 108 + abs(x) * 0.9, 117 + abs(x) * 0.9, dz=0.4, dy=-1.4)
    for i, x in enumerate([-3.675 + 1.05 * n for n in range(8)]):
        po = link_obj(col, f'PortPatF_{i}', m_pat, loc=(x, -10.46, Z_COL_TOP + 0.70),
                      rot=(0.0, 0.0, -math.pi / 2.0), split_angle=45)
        animate_drop(po, 110 + abs(x) * 0.9, 119 + abs(x) * 0.9, dz=0.2, dy=-1.4)
    for sx, rz, tag in ((-4.45, math.pi, 'L'), (4.45, 0.0, 'R')):
        for i, y in enumerate((-9.65, -8.65, -7.65, -6.65)):
            to = link_obj(col, f'PortTrig{tag}_{i}', m_trig, loc=(sx, y, Z_COL_TOP + 0.70), rot=(0.0, 0.0, rz))
            animate_drop(to, 109 + i * 1.2, 118 + i * 1.2, dz=2.0)
        for i, y in enumerate((-9.15, -8.15, -7.15)):
            po = link_obj(col, f'PortPat{tag}_{i}', m_pat, loc=(sx, y, Z_COL_TOP + 0.70),
                          rot=(0.0, 0.0, rz), split_angle=45)
            animate_drop(po, 111 + i * 1.2, 120 + i * 1.2, dz=1.8)

    # Portico Horizontal Projecting Cornice & Dentils
    bm = bmesh.new()
    add_box(bm, 0.0, -8.32, 0.07, 9.10, 5.26, 0.14, mat_idx=0, bevel=0.008)
    add_box(bm, 0.0, -8.34, 0.25, 9.92, 5.30, 0.22, mat_idx=0, bevel=0.015)
    add_box(bm, 0.0, -8.35, 0.40, 10.04, 5.36, 0.09, mat_idx=0, bevel=0.010)
    for i in range(39):
        dx = -4.56 + i * 0.24
        add_box(bm, dx, -10.66, 0.06, 0.12, 0.20, 0.11, mat_idx=0, bevel=0.004)
    for sx in (-4.66, 4.66):
        for i in range(16):
            dy = -10.42 + i * 0.24
            if math.hypot(sx, dy) > 7.86:
                add_box(bm, sx, dy, 0.06, 0.20, 0.12, 0.11, mat_idx=0, bevel=0.004)
    m_pcorn = finalize_mesh(bm, 'PorticoCornice', [mats['marble']])
    animate_drop(link_obj(col, 'PorticoCornice', m_pcorn, loc=(0.0, 0.0, Z_COL_TOP + 0.98)), 114, 126, dz=4.6)

    # Triangular Pediment Tympanum, Pitched Roof Saddle & Carved Sunburst Relief
    m_gable = build_gable_saddle_mesh(mats)
    animate_drop(link_obj(col, 'GableSaddle', m_gable, loc=(0.0, 0.0, Z_ENT_TOP)), 119, 132, dz=4.8)

    m_relief = build_pediment_relief_mesh(mats)
    rel_obj = link_obj(col, 'PedimentRelief', m_relief, loc=(0.0, -10.44, Z_ENT_TOP), split_angle=45)
    animate_drop(rel_obj, 124, 136, dz=0.5, dy=-2.2)

    # Left & Right Mitered Raking Geison Cornices
    for side, tag in ((-1.0, 'L'), (1.0, 'R')):
        m_rk, (px, py, pz) = build_raking_cornice_mesh(mats, side)
        rk_obj = link_obj(col, f'RakingCornice_{tag}', m_rk, loc=(px, py, Z_ENT_TOP + pz))
        animate_drop(rk_obj, 127, 139, dz=4.4)

    # 3 Carved Palmette Acroteria (Apex + Left/Right Eaves)
    m_acro = build_acroterion_mesh(mats)
    for tag, loc, scl, t0 in [
        ('L', (-4.96, -10.68, Z_ENT_TOP + 0.28), 0.92, 132),
        ('R', (4.96, -10.68, Z_ENT_TOP + 0.28), 0.92, 132),
        ('Apex', (0.0, -10.68, Z_ENT_TOP + 2.51), 1.28, 134),
    ]:
        ao = link_obj(col, f'Acroterion_{tag}', m_acro, loc=loc, scale=(scl, scl, scl), split_angle=40)
        animate_drop(ao, t0, t0 + 9, dz=3.2)

    # -----------------------------------------------------------------------
    # STAGE 4 (Frames 133–190): Attic Drum, Stepped Rings, Ribbed Dome & Lantern
    # -----------------------------------------------------------------------
    m_dwall, m_dcorn, r_drum = build_drum_arc_meshes(mats)
    for j in range(8):
        ang = j * math.pi / 4.0
        px, py = r_drum * math.cos(ang), r_drum * math.sin(ang)
        wave = j / 8.0
        wo = link_obj(col, f'DrumWall_{j}', m_dwall, loc=(px, py, Z_ENT_TOP),
                      rot=(0.0, 0.0, ang), split_angle=35)
        animate_drop(wo, 133 + wave * 9.0, 144 + wave * 9.0, dz=4.8)

        dco = link_obj(col, f'DrumCornice_{j}', m_dcorn, loc=(px, py, Z_DRUM_WALL),
                       rot=(0.0, 0.0, ang), split_angle=35)
        animate_drop(dco, 142 + wave * 8.0, 152 + wave * 8.0, dz=4.2)

    # 3 Pantheon-style Stepped Compression Rings (Z = 11.85 .. 12.81)
    for i, (r_in, r_out) in enumerate([(6.14, 7.04), (5.96, 6.70), (5.74, 6.36)]):
        bm = bmesh.new()
        add_lathe(bm, [(r_in, 0.0), (r_out, 0.0), (r_out, 0.30), (r_out - 0.02, 0.32), (r_in, 0.32)],
                  segs=72, mat_idx=0, smooth=True, close_loop=True)
        m_cr = finalize_mesh(bm, f'CompRing_{i}', [mats['travertine']])
        cro = link_obj(col, f'CompRing_{i}', m_cr, loc=(0.0, 0.0, Z_DRUM_TOP + i * 0.32), split_angle=35)
        animate_drop(cro, 146 + i * 4.0, 156 + i * 4.0, dz=4.2)

    # 16 Bold Radial Marble Dome Ribs (spiraling lock-in wave aligned above columns!)
    m_rib, r_rib = build_dome_rib_mesh(mats)
    for k in range(16):
        ang = math.radians(-90.0 + 11.25 + k * 22.5)
        ro = link_obj(col, f'DomeRib_{k:02d}', m_rib,
                      loc=(r_rib * math.cos(ang), r_rib * math.sin(ang), Z_RING_TOP),
                      rot=(0.0, 0.0, ang), split_angle=36)
        animate_drop(ro, 152 + k * 1.15, 164 + k * 1.15, dz=5.2)

    # 16 Curved Travertine Dome Shell Gores weaving cleanly between ribs
    m_gore, r_gore = build_dome_gore_mesh(mats)
    for k in range(16):
        ang = math.radians(-90.0 + k * 22.5)
        go = link_obj(col, f'DomeGore_{k:02d}', m_gore,
                      loc=(r_gore * math.cos(ang), r_gore * math.sin(ang), Z_RING_TOP),
                      rot=(0.0, 0.0, ang), split_angle=36)
        animate_drop(go, 159 + k * 1.05, 170 + k * 1.05, dz=4.6)

    # Oculus Collar Ring locking all 16 ribs & gores
    bm = bmesh.new()
    add_lathe(bm, [(1.18, 0.0), (2.04, 0.0), (2.06, 0.16), (1.96, 0.24),
                   (2.02, 0.34), (1.92, 0.42), (1.18, 0.42)],
              segs=56, mat_idx=0, smooth=True, close_loop=True)
    add_torus(bm, 2.04, 0.036, u_segs=56, v_segs=10, mat_idx=1, xf=Matrix.Translation((0.0, 0.0, 0.32)))
    m_oc = finalize_mesh(bm, 'OculusCollar', [mats['marble'], mats['gold']])
    oc_obj = link_obj(col, 'OculusCollar', m_oc, loc=(0.0, 0.0, 16.40), split_angle=36)
    animate_drop(oc_obj, 173, 184, dz=4.5)

    # Open Classical Lantern Cupola (8 colonnettes + mini ribbed dome)
    m_lant = build_lantern_mesh(mats)
    lant_obj = link_obj(col, 'LanternCupola', m_lant, loc=(0.0, 0.0, 16.82), split_angle=38)
    animate_drop(lant_obj, 178, 190, dz=4.8)

    # -----------------------------------------------------------------------
    # STAGE 5 (Frames 184–240): Crowning Golden Finial & Hero Reveal
    # -----------------------------------------------------------------------
    m_fin = build_finial_mesh(mats)
    fin_obj = link_obj(col, 'GoldenFinial', m_fin, loc=(0.0, 0.0, 18.28), split_angle=42)
    animate_drop(fin_obj, 184, 206, dz=6.4, spin_z=math.pi * 0.5, interp='QUINT')

    # -----------------------------------------------------------------------
    # Sweeping Orbital Camera (Smooth Monotone Hermite Polar Arc)
    # -----------------------------------------------------------------------
    cam_data = bpy.data.cameras.new('HeroCamera')
    cam_data.lens = 30.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.2
    cam_data.clip_end = 400.0
    cam_obj = bpy.data.objects.new('HeroCamera', cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    target_obj = bpy.data.objects.new('CamTarget', None)
    scene.collection.objects.link(target_obj)
    track = cam_obj.constraints.new(type='TRACK_TO')
    track.target = target_obj
    track.track_axis = 'TRACK_NEGATIVE_Z'
    track.up_axis = 'UP_Y'

    # Knots: continuous heroic sweep from low right-side -> high 3/4 dome reveal -> low majestic front-right hero
    k_theta = [(1, 90.0), (60, 70.0), (120, 48.0), (180, 30.0), (240, 21.0)]
    k_rad   = [(1, 30.0), (60, 33.5), (120, 38.2), (180, 43.2), (240, 45.6)]
    k_cz    = [(1,  5.2), (60,  6.5), (120, 10.2), (180, 13.0), (240,  7.4)]
    k_ty    = [(1, -2.0), (60, -1.8), (120, -1.4), (180, -1.1), (240, -1.2)]
    k_tz    = [(1,  2.2), (60,  5.0), (120,  8.0), (180, 10.2), (240,  9.4)]

    for f in range(FRAME_START, FRAME_END + 1, 2):
        th = math.radians(eval_hermite(k_theta, f))
        r = eval_hermite(k_rad, f)
        cz = eval_hermite(k_cz, f)
        cam_obj.location = (r * math.sin(th), -r * math.cos(th), cz)
        cam_obj.keyframe_insert('location', frame=f)
        target_obj.location = (0.0, eval_hermite(k_ty, f), eval_hermite(k_tz, f))
        target_obj.keyframe_insert('location', frame=f)
    if FRAME_END % 2 != 0 or True:
        th = math.radians(eval_hermite(k_theta, FRAME_END))
        r = eval_hermite(k_rad, FRAME_END)
        cam_obj.location = (r * math.sin(th), -r * math.cos(th), eval_hermite(k_cz, FRAME_END))
        cam_obj.keyframe_insert('location', frame=FRAME_END)
        target_obj.location = (0.0, eval_hermite(k_ty, FRAME_END), eval_hermite(k_tz, FRAME_END))
        target_obj.keyframe_insert('location', frame=FRAME_END)

    scene.frame_set(220)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))

    if '--render' in sys.argv:
        scene.frame_set(FRAME_START)
        bpy.ops.render.render(animation=True)


if __name__ == '__main__':
    build_scene()
