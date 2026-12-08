#!/usr/bin/env python3
"""
1960s Rangefinder Film Camera — Hero Product Shot & Desk Vignette (Blender 5.2 LTS)
Procedural geometry and shaders only (no external assets, no add-ons).

Usage (macOS Apple Silicon):
  Test frames (1, 120, 240 -> ./render_test/):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scene.py -- --test
  Frame range (A-B -> ./render/):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scene.py -- --frames 1-240
  Save .blend only:
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scene.py -- --blend camera.blend
  Default (saves ./camera.blend and renders frames 1-240 to ./render/):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python scene.py
"""

import argparse
import math
import os
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector


# =============================================================================
# CLI PARSING
# =============================================================================

def parse_cli_args():
    argv = sys.argv
    if "--" in argv:
        user_argv = argv[argv.index("--") + 1:]
    else:
        user_argv = []

    parser = argparse.ArgumentParser(description="1960s Rangefinder Camera Blender 5.2 Scene")
    parser.add_argument(
        "--test",
        action="store_true",
        help="Render only frames 1, 120, and 240 to ./render_test/",
    )
    parser.add_argument(
        "--frames",
        type=str,
        default=None,
        help="Render frame range A-B (or single frame A) to ./render/",
    )
    parser.add_argument(
        "--blend",
        type=str,
        default=None,
        help="Save .blend file to PATH",
    )
    return parser.parse_args(user_argv)


# =============================================================================
# SCENE & BLENDER 5.2 SAFE HELPERS
# =============================================================================

def clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)
    for pool in (
        bpy.data.meshes,
        bpy.data.curves,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.images,
        bpy.data.actions,
    ):
        for datablock in list(pool):
            if datablock.users == 0:
                pool.remove(datablock)


def get_or_create_collection(name, parent=None):
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        if parent is None:
            bpy.context.scene.collection.children.link(col)
        else:
            parent.children.link(col)
    return col


def ensure_node_tree(owner):
    if getattr(owner, "node_tree", None) is None and hasattr(owner, "use_nodes"):
        try:
            owner.use_nodes = True
        except Exception:
            pass
    return owner.node_tree


def get_mix_sockets(mix_node):
    """Blender 5.2-safe lookup for ShaderNodeMix Factor/A/B/Result sockets."""
    dt = mix_node.data_type
    target_type = "RGBA" if dt == "RGBA" else ("VECTOR" if dt == "VECTOR" else "VALUE")
    fac_in = mix_node.inputs[0]
    typed_ins = [s for s in mix_node.inputs if s.name in ("A", "B") and s.type == target_type]
    a_in, b_in = typed_ins[0], typed_ins[1]
    res_out = next(s for s in mix_node.outputs if s.type == target_type)
    return fac_in, a_in, b_in, res_out


def get_action_fcurves(anim_data):
    """Retrieve F-Curves cleanly on both Blender 5.0+ Slotted Actions and legacy Actions."""
    if not anim_data or not anim_data.action:
        return []
    action = anim_data.action
    if hasattr(action, "fcurves"):
        return list(action.fcurves)

    fcurves = []
    slot = getattr(anim_data, "action_slot", None)
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                if slot is not None and hasattr(strip, "channelbag"):
                    cb = strip.channelbag(slot)
                    if cb is not None and hasattr(cb, "fcurves"):
                        fcurves.extend(cb.fcurves)
                elif hasattr(strip, "channelbags"):
                    for cb in strip.channelbags:
                        if slot is None or getattr(cb, "slot_handle", None) == getattr(slot, "handle", None):
                            fcurves.extend(cb.fcurves)
    return fcurves


def set_smooth(mesh, smooth=True):
    n = len(mesh.polygons)
    if n > 0:
        mesh.polygons.foreach_set("use_smooth", [smooth] * n)


def link_obj(obj, collection=None):
    col = collection if collection is not None else bpy.context.scene.collection
    if obj.name not in col.objects:
        col.objects.link(obj)
    return obj


def make_empty(name, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0), parent=None, collection=None):
    emp = bpy.data.objects.new(name, None)
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.015
    emp.location = location
    emp.rotation_euler = rotation
    link_obj(emp, collection)
    if parent is not None:
        emp.parent = parent
    return emp


def create_mesh_object(
    name,
    bm,
    material=None,
    materials=None,
    smooth=True,
    bevel_width=0.0,
    bevel_segments=3,
    bevel_angle_deg=32.0,
    weighted_normal=False,
    parent=None,
    collection=None,
    location=(0.0, 0.0, 0.0),
    rotation=(0.0, 0.0, 0.0),
):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth(mesh, smooth)
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler = rotation
    link_obj(obj, collection)
    if parent is not None:
        obj.parent = parent

    if materials:
        for mat in materials:
            obj.data.materials.append(mat)
    elif material is not None:
        obj.data.materials.append(material)

    if bevel_width > 0.0:
        bev = obj.modifiers.new(name="Bevel", type="BEVEL")
        bev.width = bevel_width
        bev.segments = bevel_segments
        bev.limit_method = "ANGLE"
        bev.angle_limit = math.radians(bevel_angle_deg)
        bev.miter_outer = "MITER_ARC"
        bev.use_clamp_overlap = True

    if weighted_normal:
        wn = obj.modifiers.new(name="WeightedNormal", type="WEIGHTED_NORMAL")
        wn.keep_sharp = True
        wn.weight = 50

    return obj


def append_bm(dst_bm, src_bm, mat_index=0, xform=None):
    """Merge geometry from src_bm into dst_bm with optional transform and material index."""
    if xform is not None:
        bmesh.ops.transform(src_bm, matrix=xform, verts=src_bm.verts)
    bmesh.ops.recalc_face_normals(src_bm, faces=src_bm.faces)
    vert_map = {}
    for v in src_bm.verts:
        vert_map[v] = dst_bm.verts.new(v.co)
    for f in src_bm.faces:
        try:
            nf = dst_bm.faces.new([vert_map[v] for v in f.verts])
            nf.material_index = mat_index
            nf.smooth = f.smooth
        except ValueError:
            pass
    src_bm.free()


# =============================================================================
# 3D ENGRAVED TEXT UTILITIES (PURE ASCII + PROCEDURAL INFINITY SYMBOL)
# =============================================================================

def font_to_bmesh(text, size, extrude=0.00016, space_char=1.05, resolution=5):
    """Convert built-in Blender Bfont text into a clean bmesh lying in XY plane (+Z normal)."""
    fc = bpy.data.curves.new(name="_tmp_font", type="FONT")
    fc.body = text
    fc.size = size
    fc.extrude = extrude
    fc.align_x = "CENTER"
    fc.align_y = "CENTER"
    fc.space_character = space_char
    fc.resolution_u = resolution
    fc.fill_mode = "BOTH"

    tmp_obj = bpy.data.objects.new("_tmp_font_obj", fc)
    bpy.context.scene.collection.objects.link(tmp_obj)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = tmp_obj.evaluated_get(depsgraph)
    tmp_mesh = bpy.data.meshes.new_from_object(eval_obj)

    bm = bmesh.new()
    bm.from_mesh(tmp_mesh)

    bpy.data.objects.remove(tmp_obj, do_unlink=True)
    bpy.data.curves.remove(fc, do_unlink=True)
    bpy.data.meshes.remove(tmp_mesh, do_unlink=True)
    return bm


def subdivide_long_edges(bm, max_len=0.0007, passes=2):
    for _ in range(passes):
        long_edges = [e for e in bm.edges if e.calc_length() > max_len]
        if not long_edges:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=2, use_grid_fill=False)


def wrap_bm_onto_lens_cylinder(bm, radius, y_center, angle_center_rad=0.0, radial_offset=0.00012):
    """
    Wrap XY text bmesh onto a cylinder whose axis is Y (top of lens = +Z, front = -Y).
    Text reads left-to-right (+X) and bottom-to-top (+Y) when viewing top of barrel from front (-Y).
    """
    subdivide_long_edges(bm, max_len=0.00065, passes=2)
    for v in bm.verts:
        tx, ty, tz = v.co.x, v.co.y, v.co.z
        theta = angle_center_rad + (tx / radius)
        r = radius + radial_offset + tz
        v.co.x = r * math.sin(theta)
        v.co.y = y_center + ty
        v.co.z = r * math.cos(theta)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def build_infinity_symbol_bmesh(width=0.0038, height=0.0019, stroke=0.00032, extrude=0.00018, steps=44):
    """Build a crisp figure-8 infinity symbol in the XY plane so Bfont Unicode gaps never occur."""
    bm = bmesh.new()
    a = width * 0.50
    b = height * 0.50
    pts = []
    for i in range(steps):
        t = (2.0 * math.pi * i) / steps
        # Lemniscate of Gerono: x = a cos(t), y = b sin(2t)
        x = a * math.cos(t)
        y = b * math.sin(t) * math.cos(t) * 2.0
        pts.append(Vector((x, y, 0.0)))

    # Extrude ribbon along tangent normal
    rings = []
    half_s = stroke * 0.5
    for i in range(steps):
        p_prev = pts[(i - 1) % steps]
        p_curr = pts[i]
        p_next = pts[(i + 1) % steps]
        tang = (p_next - p_prev).normalized()
        nrm = Vector((-tang.y, tang.x, 0.0))
        v0 = bm.verts.new(p_curr - nrm * half_s + Vector((0.0, 0.0, -extrude * 0.5)))
        v1 = bm.verts.new(p_curr + nrm * half_s + Vector((0.0, 0.0, -extrude * 0.5)))
        v2 = bm.verts.new(p_curr + nrm * half_s + Vector((0.0, 0.0, extrude * 0.5)))
        v3 = bm.verts.new(p_curr - nrm * half_s + Vector((0.0, 0.0, extrude * 0.5)))
        rings.append((v0, v1, v2, v3))

    for i in range(steps):
        r0 = rings[i]
        r1 = rings[(i + 1) % steps]
        for j in range(4):
            jn = (j + 1) % 4
            try:
                bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def wrap_arc_text_front_bezel(text, radius, y_plane, size, start_deg, end_deg, extrude=0.00014):
    """Arrange crisp ASCII characters along a circular arc on the front lens bezel (facing -Y)."""
    bm_all = bmesh.new()
    chars = list(text)
    n = len(chars)
    if n == 0:
        return bm_all
    for idx, ch in enumerate(chars):
        if ch == " ":
            continue
        t = idx / max(1, n - 1)
        ang = math.radians(start_deg + t * (end_deg - start_deg))
        bm_ch = font_to_bmesh(ch, size=size, extrude=extrude, resolution=4)
        # Map XY font (+X right, +Y up, +Z out) -> XZ plane facing -Y (+X right, +Z up, -Y out)
        # Then rotate around +Y by +ang (clockwise from top +Z)
        rx = Matrix.Rotation(math.pi * 0.5, 4, "X")
        ry = Matrix.Rotation(ang, 4, "Y")
        trans = Matrix.Translation(Vector((radius * math.sin(ang), y_plane, radius * math.cos(ang))))
        append_bm(bm_all, bm_ch, mat_index=0, xform=trans @ ry @ rx)
    return bm_all


# =============================================================================
# GEOMETRY PRIMITIVE BUILDERS (BMESH, REAL BEVELS)
# =============================================================================

def stadium_perimeter_2d(half_straight_x, radius, semi_segs=18):
    """Counterclockwise 2D perimeter points of a classic rangefinder stadium/pill profile."""
    pts = []
    # Right semicircle (-90 deg to +90 deg)
    for i in range(semi_segs + 1):
        a = -math.pi * 0.5 + (math.pi * i) / semi_segs
        pts.append((half_straight_x + radius * math.cos(a), radius * math.sin(a)))
    # Left semicircle (+90 deg to +270 deg)
    for i in range(semi_segs + 1):
        a = math.pi * 0.5 + (math.pi * i) / semi_segs
        pts.append((-half_straight_x + radius * math.cos(a), radius * math.sin(a)))
    return pts


def build_stadium_prism_bm(half_straight_x, radius, z_bottom, z_top, semi_segs=18, top_bevel=0.0, bot_bevel=0.0):
    """Watertight stadium prism with optional integrated top and bottom chamfers."""
    bm = bmesh.new()
    base_pts = stadium_perimeter_2d(half_straight_x, radius, semi_segs=semi_segs)
    n = len(base_pts)

    def offset_pts(inset):
        return stadium_perimeter_2d(half_straight_x, max(0.001, radius - inset), semi_segs=semi_segs)

    levels = []
    if bot_bevel > 0.0:
        levels.append((z_bottom, offset_pts(bot_bevel)))
        levels.append((z_bottom + bot_bevel * 0.55, offset_pts(bot_bevel * 0.30)))
        levels.append((z_bottom + bot_bevel, base_pts))
    else:
        levels.append((z_bottom, base_pts))

    if top_bevel > 0.0:
        levels.append((z_top - top_bevel, base_pts))
        levels.append((z_top - top_bevel * 0.45, offset_pts(top_bevel * 0.30)))
        levels.append((z_top, offset_pts(top_bevel)))
    else:
        levels.append((z_top, base_pts))

    rings = []
    for z, pts in levels:
        rings.append([bm.verts.new((px, py, z)) for (px, py) in pts])

    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        for i in range(n):
            inext = (i + 1) % n
            bm.faces.new((r0[i], r0[inext], r1[inext], r1[i]))

    # Cap bottom and top
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_lathe_ring_bm(profile_ry, segments=72, mat_index=0):
    """
    Revolve a closed 2D profile [(radius, y_pos), ...] around the Y axis (lens optical axis).
    """
    bm = bmesh.new()
    m = len(profile_ry)
    rings = []
    for s in range(segments):
        ang = (2.0 * math.pi * s) / segments
        ca, sa = math.cos(ang), math.sin(ang)
        ring = []
        for r, y in profile_ry:
            ring.append(bm.verts.new((r * sa, y, r * ca)))
        rings.append(ring)

    for s in range(segments):
        r0 = rings[s]
        r1 = rings[(s + 1) % segments]
        for j in range(m):
            jn = (j + 1) % m
            f = bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            f.material_index = mat_index
            f.smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_knurled_cylinder_bm(r_valley, r_peak, y_start, y_end, teeth=72, bevel_y=0.00055, mat_index=0):
    """
    Real 3D knurled grip ring around the Y axis with trapezoidal beveled ridges and chamfered ends.
    """
    bm = bmesh.new()
    # 4 angular sub-steps per tooth: valley_L, peak_L, peak_R, valley_R
    sub_per_tooth = 4
    total_ang = teeth * sub_per_tooth
    radii = []
    angles = []
    dtheta = (2.0 * math.pi) / teeth
    for t in range(teeth):
        base_a = t * dtheta
        angles.extend([
            base_a + dtheta * 0.00,
            base_a + dtheta * 0.22,
            base_a + dtheta * 0.52,
            base_a + dtheta * 0.74,
        ])
        radii.extend([r_valley, r_peak, r_peak, r_valley])

    y_levels = [
        (y_start, 0.0),
        (y_start + bevel_y, 1.0),
        (y_end - bevel_y, 1.0),
        (y_end, 0.0),
    ]
    r_inner = r_valley - 0.0020

    outer_rings = []
    for y_pos, tooth_amp in y_levels:
        ring = []
        for a, r_full in zip(angles, radii):
            r = r_valley + (r_full - r_valley) * tooth_amp
            ring.append(bm.verts.new((r * math.sin(a), y_pos, r * math.cos(a))))
        outer_rings.append(ring)

    inner_ring_start = [
        bm.verts.new((r_inner * math.sin(a), y_start, r_inner * math.cos(a))) for a in angles
    ]
    inner_ring_end = [
        bm.verts.new((r_inner * math.sin(a), y_end, r_inner * math.cos(a))) for a in angles
    ]

    for lv in range(len(outer_rings) - 1):
        r0, r1 = outer_rings[lv], outer_rings[lv + 1]
        for i in range(total_ang):
            inext = (i + 1) % total_ang
            f = bm.faces.new((r0[i], r1[i], r1[inext], r0[inext]))
            f.material_index = mat_index
            f.smooth = False

    # Cap ends and inner bore
    for i in range(total_ang):
        inext = (i + 1) % total_ang
        for quad in (
            (inner_ring_start[i], outer_rings[0][i], outer_rings[0][inext], inner_ring_start[inext]),
            (outer_rings[-1][i], inner_ring_end[i], inner_ring_end[inext], outer_rings[-1][inext]),
            (inner_ring_end[i], inner_ring_start[i], inner_ring_start[inext], inner_ring_end[inext]),
        ):
            f = bm.faces.new(quad)
            f.material_index = mat_index
            f.smooth = True

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_knurled_dial_skirt_bm(r_valley, r_peak, z_start, z_end, teeth=44, bevel_z=0.00035, mat_index=0):
    """Vertical knurled cylinder around Z axis (for shutter dial & rewind knob)."""
    bm = bmesh.new()
    dtheta = (2.0 * math.pi) / teeth
    angles = []
    radii = []
    for t in range(teeth):
        a0 = t * dtheta
        angles.extend([a0, a0 + dtheta * 0.24, a0 + dtheta * 0.54, a0 + dtheta * 0.76])
        radii.extend([r_valley, r_peak, r_peak, r_valley])
    n = len(angles)

    z_levels = [
        (z_start, 0.0),
        (z_start + bevel_z, 1.0),
        (z_end - bevel_z, 1.0),
        (z_end, 0.0),
    ]
    rings = []
    for z, amp in z_levels:
        ring = []
        for a, r_full in zip(angles, radii):
            r = r_valley + (r_full - r_valley) * amp
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
        rings.append(ring)

    for lv in range(len(rings) - 1):
        r0, r1 = rings[lv], rings[lv + 1]
        for i in range(n):
            inext = (i + 1) % n
            f = bm.faces.new((r0[i], r0[inext], r1[inext], r1[i]))
            f.material_index = mat_index
            f.smooth = False

    # Cap top and bottom
    f_bot = bm.faces.new(list(reversed(rings[0])))
    f_bot.material_index = mat_index
    f_top = bm.faces.new(rings[-1])
    f_top.material_index = mat_index
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build_meniscus_lens_bm(radius, y_rim, bulge_front=0.0026, thickness=0.0009, radial_rings=14, segs=64):
    """Thin spherical meniscus optical element (convex toward -Y) for realistic AR coated highlights."""
    bm = bmesh.new()
    front_rings = []
    back_rings = []

    v_f_center = bm.verts.new((0.0, y_rim - bulge_front, 0.0))
    v_b_center = bm.verts.new((0.0, y_rim - bulge_front + thickness, 0.0))

    for ri in range(1, radial_rings + 1):
        u = ri / radial_rings
        r = radius * u
        sag = bulge_front * (1.0 - u * u)
        y_f = y_rim - sag
        y_b = y_f + thickness * (0.85 + 0.15 * u)
        f_ring = []
        b_ring = []
        for s in range(segs):
            a = (2.0 * math.pi * s) / segs
            ca, sa = math.cos(a), math.sin(a)
            f_ring.append(bm.verts.new((r * sa, y_f, r * ca)))
            b_ring.append(bm.verts.new((r * sa, y_b, r * ca)))
        front_rings.append(f_ring)
        back_rings.append(b_ring)

    # Center triangle fans
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((v_f_center, front_rings[0][s], front_rings[0][sn]))
        bm.faces.new((v_b_center, back_rings[0][sn], back_rings[0][s]))

    # Concentric quad bands
    for ri in range(radial_rings - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((front_rings[ri][s], front_rings[ri + 1][s], front_rings[ri + 1][sn], front_rings[ri][sn]))
            bm.faces.new((back_rings[ri][sn], back_rings[ri + 1][sn], back_rings[ri + 1][s], back_rings[ri][s]))

    # Outer rim
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((front_rings[-1][s], back_rings[-1][s], back_rings[-1][sn], front_rings[-1][sn]))

    for f in bm.faces:
        f.smooth = True
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# =============================================================================
# PROCEDURAL MATERIALS LIBRARY (BLENDER 5.2 PRINCIPLED BSDF COMPLIANT)
# =============================================================================

def new_principled_mat(name):
    mat = bpy.data.materials.new(name=name)
    nt = ensure_node_tree(mat)
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def create_materials():
    mats = {}

    # 1. Satin Brushed Vintage Chrome (1960s Leica pearl-satin chrome)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Satin_Chrome")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (14.0, 120.0, 120.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    noise_brush = nt.nodes.new("ShaderNodeTexNoise")
    noise_brush.inputs["Scale"].default_value = 35.0
    noise_brush.inputs["Detail"].default_value = 8.0
    noise_brush.inputs["Roughness"].default_value = 0.65
    nt.links.new(mp.outputs["Vector"], noise_brush.inputs["Vector"])

    noise_bead = nt.nodes.new("ShaderNodeTexNoise")
    noise_bead.inputs["Scale"].default_value = 950.0
    noise_bead.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], noise_bead.inputs["Vector"])

    mix_tex = nt.nodes.new("ShaderNodeMix")
    mix_tex.data_type = "FLOAT"
    fac, a, b, res = get_mix_sockets(mix_tex)
    fac.default_value = 0.45
    nt.links.new(noise_brush.outputs["Fac"], a)
    nt.links.new(noise_bead.outputs["Fac"], b)

    col_mix = nt.nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    cfac, ca, cb, cres = get_mix_sockets(col_mix)
    ca.default_value = (0.79, 0.78, 0.76, 1.0)
    cb.default_value = (0.87, 0.86, 0.85, 1.0)
    nt.links.new(res, cfac)
    nt.links.new(cres, bsdf.inputs["Base Color"])

    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.25
    rough_map.inputs["From Max"].default_value = 0.75
    rough_map.inputs["To Min"].default_value = 0.085
    rough_map.inputs["To Max"].default_value = 0.165
    nt.links.new(res, rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.018
    bump.inputs["Distance"].default_value = 0.0004
    nt.links.new(res, bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Anisotropic"].default_value = 0.22
    bsdf.inputs["Specular IOR Level"].default_value = 0.65
    mats["satin_chrome"] = mat

    # 2. Bright Polished Chrome (bevels, strap lugs, lever pivots, release button)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Polished_Chrome")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n_micro = nt.nodes.new("ShaderNodeTexNoise")
    n_micro.inputs["Scale"].default_value = 600.0
    n_micro.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], n_micro.inputs["Vector"])
    rmap = nt.nodes.new("ShaderNodeMapRange")
    rmap.inputs["To Min"].default_value = 0.035
    rmap.inputs["To Max"].default_value = 0.075
    nt.links.new(n_micro.outputs["Fac"], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Base Color"].default_value = (0.91, 0.905, 0.895, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.80
    mats["polished_chrome"] = mat

    # 3. Black Vulcanite Leatherette (highly visible tactile pebble grain at 1080p)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Black_Leatherette")
    tc = nt.nodes.new("ShaderNodeTexCoord")

    vor1 = nt.nodes.new("ShaderNodeTexVoronoi")
    vor1.feature = "F1"
    vor1.inputs["Scale"].default_value = 780.0
    vor1.inputs["Randomness"].default_value = 0.86
    nt.links.new(tc.outputs["Object"], vor1.inputs["Vector"])

    vor2 = nt.nodes.new("ShaderNodeTexVoronoi")
    vor2.feature = "SMOOTH_F1"
    vor2.inputs["Scale"].default_value = 410.0
    vor2.inputs["Smoothness"].default_value = 0.22
    vor2.inputs["Randomness"].default_value = 0.90
    nt.links.new(tc.outputs["Object"], vor2.inputs["Vector"])

    micro_n = nt.nodes.new("ShaderNodeTexNoise")
    micro_n.inputs["Scale"].default_value = 2600.0
    micro_n.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], micro_n.inputs["Vector"])

    # Invert F1 distance so pebble crowns are high (1.0) and creases are low (0.0)
    inv1 = nt.nodes.new("ShaderNodeMapRange")
    inv1.inputs["From Min"].default_value = 0.0
    inv1.inputs["From Max"].default_value = 0.72
    inv1.inputs["To Min"].default_value = 1.0
    inv1.inputs["To Max"].default_value = 0.0
    nt.links.new(vor1.outputs["Distance"], inv1.inputs["Value"])

    inv2 = nt.nodes.new("ShaderNodeMapRange")
    inv2.inputs["From Min"].default_value = 0.0
    inv2.inputs["From Max"].default_value = 0.75
    inv2.inputs["To Min"].default_value = 1.0
    inv2.inputs["To Max"].default_value = 0.0
    nt.links.new(vor2.outputs["Distance"], inv2.inputs["Value"])

    m_grain = nt.nodes.new("ShaderNodeMix")
    m_grain.data_type = "FLOAT"
    gf, ga, gb, gres = get_mix_sockets(m_grain)
    gf.default_value = 0.35
    nt.links.new(inv1.outputs["Result"], ga)
    nt.links.new(inv2.outputs["Result"], gb)

    m_fin = nt.nodes.new("ShaderNodeMix")
    m_fin.data_type = "FLOAT"
    ff, fa, fb, fres = get_mix_sockets(m_fin)
    ff.default_value = 0.14
    nt.links.new(gres, fa)
    nt.links.new(micro_n.outputs["Fac"], fb)

    col_ramp = nt.nodes.new("ShaderNodeValToRGB")
    col_ramp.color_ramp.elements[0].position = 0.15
    col_ramp.color_ramp.elements[0].color = (0.012, 0.012, 0.014, 1.0)
    col_ramp.color_ramp.elements[1].position = 0.85
    col_ramp.color_ramp.elements[1].color = (0.036, 0.036, 0.040, 1.0)
    nt.links.new(fres, col_ramp.inputs["Fac"])
    nt.links.new(col_ramp.outputs["Color"], bsdf.inputs["Base Color"])

    rough_l = nt.nodes.new("ShaderNodeMapRange")
    rough_l.inputs["From Min"].default_value = 0.0
    rough_l.inputs["From Max"].default_value = 1.0
    rough_l.inputs["To Min"].default_value = 0.68
    rough_l.inputs["To Max"].default_value = 0.28
    nt.links.new(fres, rough_l.inputs["Value"])
    nt.links.new(rough_l.outputs["Result"], bsdf.inputs["Roughness"])

    bump_l = nt.nodes.new("ShaderNodeBump")
    bump_l.inputs["Strength"].default_value = 0.65
    bump_l.inputs["Distance"].default_value = 0.0014
    nt.links.new(fres, bump_l.inputs["Height"])
    nt.links.new(bump_l.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.56
    bsdf.inputs["Coat Weight"].default_value = 0.14
    bsdf.inputs["Coat Roughness"].default_value = 0.34
    mats["leatherette"] = mat

    # 4. Satin Black Anodized Aluminum (lens barrel, focus ring, shutter dial face, lens cap)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Black_Anodized")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (12.0, 260.0, 12.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    lathe = nt.nodes.new("ShaderNodeTexNoise")
    lathe.inputs["Scale"].default_value = 40.0
    lathe.inputs["Detail"].default_value = 6.0
    nt.links.new(mp.outputs["Vector"], lathe.inputs["Vector"])

    rm = nt.nodes.new("ShaderNodeMapRange")
    rm.inputs["From Min"].default_value = 0.2
    rm.inputs["From Max"].default_value = 0.8
    rm.inputs["To Min"].default_value = 0.19
    rm.inputs["To Max"].default_value = 0.30
    nt.links.new(lathe.outputs["Fac"], rm.inputs["Value"])
    nt.links.new(rm.outputs["Result"], bsdf.inputs["Roughness"])

    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.03
    bp.inputs["Distance"].default_value = 0.0004
    nt.links.new(lathe.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Base Color"].default_value = (0.028, 0.029, 0.032, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.84
    bsdf.inputs["Specular IOR Level"].default_value = 0.55
    bsdf.inputs["Coat Weight"].default_value = 0.08
    bsdf.inputs["Coat Roughness"].default_value = 0.25
    mats["black_anodized"] = mat

    # 5. Matte Optical Baffle Black (non-reflective light traps & interior chambers)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Matte_Baffle")
    bsdf.inputs["Base Color"].default_value = (0.007, 0.007, 0.008, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.90
    bsdf.inputs["Specular IOR Level"].default_value = 0.12
    mats["matte_baffle"] = mat

    # 6. Aperture Blade Blued Gunmetal Steel (catches crisp radial grazing sheen at f/2..f/16)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Aperture_Blade")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (180.0, 20.0, 25.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    gn = nt.nodes.new("ShaderNodeTexNoise")
    gn.inputs["Scale"].default_value = 28.0
    gn.inputs["Detail"].default_value = 6.0
    nt.links.new(mp.outputs["Vector"], gn.inputs["Vector"])

    rm = nt.nodes.new("ShaderNodeMapRange")
    rm.inputs["To Min"].default_value = 0.24
    rm.inputs["To Max"].default_value = 0.36
    nt.links.new(gn.outputs["Fac"], rm.inputs["Value"])
    nt.links.new(rm.outputs["Result"], bsdf.inputs["Roughness"])

    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.035
    bp.inputs["Distance"].default_value = 0.0003
    nt.links.new(gn.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Base Color"].default_value = (0.095, 0.100, 0.112, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Anisotropic"].default_value = 0.35
    bsdf.inputs["Specular IOR Level"].default_value = 0.60
    mats["aperture_blade"] = mat

    # 7. Engraved Enamels (White, Vintage Amber-Orange, Crimson Red, Gloss Black)
    for key, name, rgba, rough, coat in [
        ("enamel_white", "Mat_Engraved_White", (0.94, 0.93, 0.88, 1.0), 0.24, 0.15),
        ("enamel_amber", "Mat_Engraved_Amber", (0.96, 0.56, 0.10, 1.0), 0.24, 0.18),
        ("enamel_red", "Mat_Engraved_Red", (0.78, 0.05, 0.04, 1.0), 0.18, 0.45),
        ("enamel_black", "Mat_Engraved_Black", (0.012, 0.012, 0.014, 1.0), 0.22, 0.25),
    ]:
        mat, nt, bsdf, _ = new_principled_mat(name)
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.12
        mats[key] = mat

    # 8. Multi-Coated Optical Glass (Crystal-clear view of aperture + cyan/violet AR Fresnel glints)
    mat = bpy.data.materials.new(name="Mat_Optical_Glass_Coated")
    nt = ensure_node_tree(mat)
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    lp = nt.nodes.new("ShaderNodeLightPath")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = (0.97, 0.99, 0.99, 1.0)

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.18

    ar_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ar_ramp.color_ramp.elements[0].position = 0.0
    ar_ramp.color_ramp.elements[0].color = (0.48, 0.88, 0.78, 1.0)  # emerald-cyan center coating
    e_mid = ar_ramp.color_ramp.elements.new(0.45)
    e_mid.color = (0.64, 0.58, 0.98, 1.0)  # vintage magenta-violet coat
    ar_ramp.color_ramp.elements[-1].position = 0.90
    ar_ramp.color_ramp.elements[-1].color = (0.88, 0.94, 1.0, 1.0)  # grazing white-blue reflection
    nt.links.new(lw.outputs["Facing"], ar_ramp.inputs["Fac"])

    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Roughness"].default_value = 0.014
    nt.links.new(ar_ramp.outputs["Color"], glossy.inputs["Color"])

    # Keep central glass super clear so aperture blades stay 100% readable; stronger reflection at grazing edges
    fresnel_scale = nt.nodes.new("ShaderNodeMapRange")
    fresnel_scale.inputs["From Min"].default_value = 0.0
    fresnel_scale.inputs["From Max"].default_value = 1.0
    fresnel_scale.inputs["To Min"].default_value = 0.045
    fresnel_scale.inputs["To Max"].default_value = 0.58
    nt.links.new(lw.outputs["Fresnel"], fresnel_scale.inputs["Value"])

    mix_glass = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(fresnel_scale.outputs["Result"], mix_glass.inputs[0])
    nt.links.new(transp.outputs["BSDF"], mix_glass.inputs[1])
    nt.links.new(glossy.outputs["BSDF"], mix_glass.inputs[2])

    # Bypass shadows and diffuse rays so direct lighting reaches the 8-blade aperture cleanly
    bypass_or = nt.nodes.new("ShaderNodeMath")
    bypass_or.operation = "MAXIMUM"
    nt.links.new(lp.outputs["Is Shadow Ray"], bypass_or.inputs[0])
    nt.links.new(lp.outputs["Is Diffuse Ray"], bypass_or.inputs[1])

    mix_shadow = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(bypass_or.outputs[0], mix_shadow.inputs[0])
    nt.links.new(mix_glass.outputs["Shader"], mix_shadow.inputs[1])
    nt.links.new(transp.outputs["BSDF"], mix_shadow.inputs[2])
    nt.links.new(mix_shadow.outputs["Shader"], out.inputs["Surface"])
    mats["optical_glass"] = mat

    # 9. Viewfinder Amber/Cyan Tinted Glass & Frosted Brightline Illuminator Glass
    mat, nt, bsdf, _ = new_principled_mat("Mat_Frosted_Illuminator")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 340.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.35
    bp.inputs["Distance"].default_value = 0.001
    nt.links.new(wave.outputs["Fac"], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Base Color"].default_value = (0.82, 0.85, 0.86, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.12
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Transmission Weight"].default_value = 0.55
    bsdf.inputs["Coat Weight"].default_value = 0.50
    bsdf.inputs["Coat Roughness"].default_value = 0.05
    mats["frosted_glass"] = mat

    # 10. Machined Internal Brass (revealed under top plate / baseplate in exploded view & desk lamp)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Machined_Brass")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    bn = nt.nodes.new("ShaderNodeTexNoise")
    bn.inputs["Scale"].default_value = 320.0
    bn.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], bn.inputs["Vector"])
    rm = nt.nodes.new("ShaderNodeMapRange")
    rm.inputs["To Min"].default_value = 0.14
    rm.inputs["To Max"].default_value = 0.26
    nt.links.new(bn.outputs["Fac"], rm.inputs["Value"])
    nt.links.new(rm.outputs["Result"], bsdf.inputs["Roughness"])
    bsdf.inputs["Base Color"].default_value = (0.78, 0.57, 0.24, 1.0)
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Anisotropic"].default_value = 0.20
    mats["brass"] = mat

    # 11. Dark Walnut Desk (rich procedural cathedral wood grain + pores + satin oil lacquer)
    mat, nt, bsdf, _ = new_principled_mat("Mat_Dark_Walnut")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (0.18, 0.42, 0.0)
    mp.inputs["Scale"].default_value = (1.1, 8.2, 4.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    dist_noise = nt.nodes.new("ShaderNodeTexNoise")
    dist_noise.inputs["Scale"].default_value = 2.6
    dist_noise.inputs["Detail"].default_value = 7.0
    dist_noise.inputs["Roughness"].default_value = 0.58
    nt.links.new(mp.outputs["Vector"], dist_noise.inputs["Vector"])

    # Combine stretched coordinates with smooth wood distortion
    vec_mix = nt.nodes.new("ShaderNodeMix")
    vec_mix.data_type = "VECTOR"
    vf, va, vb, vres = get_mix_sockets(vec_mix)
    vf.default_value = 0.12
    nt.links.new(mp.outputs["Vector"], va)
    nt.links.new(dist_noise.outputs["Color"], vb)

    wave_rings = nt.nodes.new("ShaderNodeTexWave")
    wave_rings.wave_type = "BANDS"
    wave_rings.bands_direction = "Y"
    wave_rings.wave_profile = "SIN"
    wave_rings.inputs["Scale"].default_value = 5.5
    wave_rings.inputs["Distortion"].default_value = 6.8
    wave_rings.inputs["Detail"].default_value = 7.0
    wave_rings.inputs["Detail Scale"].default_value = 1.8
    wave_rings.inputs["Detail Roughness"].default_value = 0.62
    nt.links.new(vres, wave_rings.inputs["Vector"])

    # Fine elongated open wood pores
    mp_pore = nt.nodes.new("ShaderNodeMapping")
    mp_pore.inputs["Scale"].default_value = (4.0, 95.0, 20.0)
    nt.links.new(tc.outputs["Object"], mp_pore.inputs["Vector"])
    pore_noise = nt.nodes.new("ShaderNodeTexNoise")
    pore_noise.inputs["Scale"].default_value = 22.0
    pore_noise.inputs["Detail"].default_value = 10.0
    pore_noise.inputs["Roughness"].default_value = 0.70
    nt.links.new(mp_pore.outputs["Vector"], pore_noise.inputs["Vector"])

    grain_mix = nt.nodes.new("ShaderNodeMix")
    grain_mix.data_type = "FLOAT"
    gmf, gma, gmb, gmres = get_mix_sockets(grain_mix)
    gmf.default_value = 0.24
    nt.links.new(wave_rings.outputs["Fac"], gma)
    nt.links.new(pore_noise.outputs["Fac"], gmb)

    walnut_ramp = nt.nodes.new("ShaderNodeValToRGB")
    walnut_ramp.color_ramp.elements[0].position = 0.08
    walnut_ramp.color_ramp.elements[0].color = (0.024, 0.011, 0.005, 1.0)
    e1 = walnut_ramp.color_ramp.elements.new(0.42)
    e1.color = (0.072, 0.034, 0.015, 1.0)
    e2 = walnut_ramp.color_ramp.elements.new(0.75)
    e2.color = (0.125, 0.062, 0.028, 1.0)
    walnut_ramp.color_ramp.elements[-1].position = 0.96
    walnut_ramp.color_ramp.elements[-1].color = (0.175, 0.092, 0.044, 1.0)
    nt.links.new(gmres, walnut_ramp.inputs["Fac"])
    nt.links.new(walnut_ramp.outputs["Color"], bsdf.inputs["Base Color"])

    w_rough = nt.nodes.new("ShaderNodeMapRange")
    w_rough.inputs["From Min"].default_value = 0.0
    w_rough.inputs["From Max"].default_value = 1.0
    w_rough.inputs["To Min"].default_value = 0.42
    w_rough.inputs["To Max"].default_value = 0.22
    nt.links.new(gmres, w_rough.inputs["Value"])
    nt.links.new(w_rough.outputs["Result"], bsdf.inputs["Roughness"])

    w_bump = nt.nodes.new("ShaderNodeBump")
    w_bump.inputs["Strength"].default_value = 0.085
    w_bump.inputs["Distance"].default_value = 0.0012
    nt.links.new(gmres, w_bump.inputs["Height"])
    nt.links.new(w_bump.outputs["Normal"], bsdf.inputs["Normal"])

    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.48
    bsdf.inputs["Coat Weight"].default_value = 0.24
    bsdf.inputs["Coat Roughness"].default_value = 0.24
    mats["walnut"] = mat

    # 12. Warm Saddle Leather Pad & Cognac Camera Case Leather
    def make_brown_leather(mat_name, dark_col, light_col, scale_v=360.0):
        m, nt_, b_, _ = new_principled_mat(mat_name)
        tc_ = nt_.nodes.new("ShaderNodeTexCoord")
        v_ = nt_.nodes.new("ShaderNodeTexVoronoi")
        v_.feature = "SMOOTH_F1"
        v_.inputs["Scale"].default_value = scale_v
        v_.inputs["Smoothness"].default_value = 0.30
        nt_.links.new(tc_.outputs["Object"], v_.inputs["Vector"])

        n_patina = nt_.nodes.new("ShaderNodeTexNoise")
        n_patina.inputs["Scale"].default_value = 16.0
        n_patina.inputs["Detail"].default_value = 6.0
        nt_.links.new(tc_.outputs["Object"], n_patina.inputs["Vector"])

        cm = nt_.nodes.new("ShaderNodeMix")
        cm.data_type = "RGBA"
        cf, ca_, cb_, cres_ = get_mix_sockets(cm)
        ca_.default_value = dark_col
        cb_.default_value = light_col
        nt_.links.new(n_patina.outputs["Fac"], cf)
        nt_.links.new(cres_, b_.inputs["Base Color"])

        rm_ = nt_.nodes.new("ShaderNodeMapRange")
        rm_.inputs["To Min"].default_value = 0.38
        rm_.inputs["To Max"].default_value = 0.62
        nt_.links.new(v_.outputs["Distance"], rm_.inputs["Value"])
        nt_.links.new(rm_.outputs["Result"], b_.inputs["Roughness"])

        bp_ = nt_.nodes.new("ShaderNodeBump")
        bp_.inputs["Strength"].default_value = 0.28
        bp_.inputs["Distance"].default_value = 0.0010
        nt_.links.new(v_.outputs["Distance"], bp_.inputs["Height"])
        nt_.links.new(bp_.outputs["Normal"], b_.inputs["Normal"])

        b_.inputs["Specular IOR Level"].default_value = 0.45
        b_.inputs["Coat Weight"].default_value = 0.10
        b_.inputs["Coat Roughness"].default_value = 0.40
        return m

    mats["leather_pad"] = make_brown_leather(
        "Mat_Leather_Pad",
        (0.068, 0.028, 0.012, 1.0),
        (0.135, 0.058, 0.025, 1.0),
        scale_v=420.0,
    )
    mats["leather_case"] = make_brown_leather(
        "Mat_Leather_Case",
        (0.115, 0.045, 0.016, 1.0),
        (0.225, 0.095, 0.036, 1.0),
        scale_v=310.0,
    )

    # Waxed Cream Linen Stitch Thread
    mat, nt, bsdf, _ = new_principled_mat("Mat_Stitch_Thread")
    bsdf.inputs["Base Color"].default_value = (0.76, 0.64, 0.44, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.78
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    mats["stitch"] = mat

    # 13. Procedural 35mm Film Canister Labels (Banded Classic Amber/Black & Crimson/Black)
    def make_canister_mat(mat_name, primary_rgba, stripe_rgba):
        m, nt_, b_, _ = new_principled_mat(mat_name)
        tc_ = nt_.nodes.new("ShaderNodeTexCoord")
        sep = nt_.nodes.new("ShaderNodeSeparateXYZ")
        nt_.links.new(tc_.outputs["Generated"], sep.inputs["Vector"])

        ramp = nt_.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.015, 0.015, 0.016, 1.0)
        e1 = ramp.color_ramp.elements.new(0.16)
        e1.color = primary_rgba
        e2 = ramp.color_ramp.elements.new(0.46)
        e2.color = (0.018, 0.018, 0.020, 1.0)
        e3 = ramp.color_ramp.elements.new(0.68)
        e3.color = stripe_rgba
        e4 = ramp.color_ramp.elements.new(0.76)
        e4.color = primary_rgba
        ramp.color_ramp.elements[-1].position = 0.88
        ramp.color_ramp.elements[-1].color = (0.015, 0.015, 0.016, 1.0)
        nt_.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
        nt_.links.new(ramp.outputs["Color"], b_.inputs["Base Color"])

        b_.inputs["Metallic"].default_value = 0.32
        b_.inputs["Roughness"].default_value = 0.26
        b_.inputs["Coat Weight"].default_value = 0.45
        b_.inputs["Coat Roughness"].default_value = 0.14
        return m

    mats["canister_yellow"] = make_canister_mat(
        "Mat_Film_Canister_Yellow",
        (0.86, 0.56, 0.04, 1.0),
        (0.88, 0.86, 0.80, 1.0),
    )
    mats["canister_red"] = make_canister_mat(
        "Mat_Film_Canister_Red",
        (0.62, 0.06, 0.05, 1.0),
        (0.85, 0.70, 0.22, 1.0),
    )

    # Translucent Amber-Sepia 35mm Celluloid Film Strip
    mat, nt, bsdf, _ = new_principled_mat("Mat_Film_Strip")
    bsdf.inputs["Base Color"].default_value = (0.28, 0.13, 0.05, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.14
    bsdf.inputs["Transmission Weight"].default_value = 0.42
    bsdf.inputs["Coat Weight"].default_value = 0.55
    bsdf.inputs["Coat Roughness"].default_value = 0.08
    mats["film_strip"] = mat

    # 14. Vintage Desk Lamp Materials
    mat, nt, bsdf, _ = new_principled_mat("Mat_Lamp_Enamel")
    bsdf.inputs["Base Color"].default_value = (0.028, 0.052, 0.036, 1.0)  # deep vintage banker's green-espresso
    bsdf.inputs["Metallic"].default_value = 0.18
    bsdf.inputs["Roughness"].default_value = 0.22
    bsdf.inputs["Coat Weight"].default_value = 0.65
    bsdf.inputs["Coat Roughness"].default_value = 0.12
    mats["lamp_enamel"] = mat

    mat, nt, bsdf, _ = new_principled_mat("Mat_Lamp_Gold_Inner")
    bsdf.inputs["Base Color"].default_value = (0.95, 0.72, 0.34, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = 0.30
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.65, 0.25, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 2.6
    mats["lamp_gold_inner"] = mat

    mat, nt, bsdf, _ = new_principled_mat("Mat_Lamp_Bulb")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.80, 0.45, 1.0)
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.68, 0.28, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 42.0
    mats["lamp_bulb"] = mat

    # 15. Dark Far Backdrop Wall
    mat, nt, bsdf, _ = new_principled_mat("Mat_Dark_Backdrop")
    bsdf.inputs["Base Color"].default_value = (0.010, 0.010, 0.013, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Specular IOR Level"].default_value = 0.10
    mats["backdrop"] = mat

    return mats


def make_softbox_material(name, color_rgba, glossy_strength=8.0, diffuse_strength=0.6):
    """Studio softbox panel shader with radial diffusion falloff & glossy boost for crisp chrome reflections."""
    mat = bpy.data.materials.new(name=name)
    nt = ensure_node_tree(mat)
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])

    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])

    # Soft rectangular-like falloff (bright center, smooth studio edge gradient)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.12, 0.12, 0.12, 1.0)
    e_mid = ramp.color_ramp.elements.new(0.42)
    e_mid.color = (0.85, 0.85, 0.85, 1.0)
    ramp.color_ramp.elements[-1].position = 1.0
    ramp.color_ramp.elements[-1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])

    lp = nt.nodes.new("ShaderNodeLightPath")
    str_mix = nt.nodes.new("ShaderNodeMix")
    str_mix.data_type = "FLOAT"
    sf, sa, sb, sres = get_mix_sockets(str_mix)
    sa.default_value = diffuse_strength
    sb.default_value = glossy_strength
    nt.links.new(lp.outputs["Is Glossy Ray"], sf)

    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    nt.links.new(sres, mul.inputs[1])

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color_rgba
    nt.links.new(mul.outputs[0], em.inputs["Strength"])
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def make_bokeh_material(name, color_rgba, strength=22.0):
    mat = bpy.data.materials.new(name=name)
    nt = ensure_node_tree(mat)
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color_rgba
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


# =============================================================================
# HERO 1960s RANGEFINDER CAMERA BUILDER (18 NAMED PARTS + 8 WORKING BLADES)
# =============================================================================

def build_top_plate_with_windows(mats, parent, col):
    """
    Build the iconic satin-chrome rangefinder top plate with true recessed optical cavities
    (rangefinder window, brightline illuminator, main viewfinder, rear eyepiece) + top-plate engraving.
    """
    bm = bmesh.new()
    z0, z1, z2, z3 = 0.0590, 0.0630, 0.0732, 0.0770
    hx = 0.0525
    rad = 0.0166
    semi_segs = 14

    # Construct ordered CCW 2D perimeter with exact X stations for front/rear window cutouts
    front_xs = [-hx, -0.0410, -0.0320, 0.0065, 0.0225, 0.0315, 0.0485, hx]
    rear_xs = [hx, 0.0450, 0.0350, -hx]

    def build_loop_pts(r_cur):
        pts = []
        # Front straight edge (y = -r_cur), left to right
        for x in front_xs:
            pts.append((x, -r_cur))
        # Right semicircle (-90..+90 excluding endpoints)
        for i in range(1, semi_segs):
            a = -math.pi * 0.5 + (math.pi * i) / semi_segs
            pts.append((hx + r_cur * math.cos(a), r_cur * math.sin(a)))
        # Rear straight edge (y = +r_cur), right to left
        for x in rear_xs:
            pts.append((x, r_cur))
        # Left semicircle (+90..+270 excluding endpoints)
        for i in range(1, semi_segs):
            a = math.pi * 0.5 + (math.pi * i) / semi_segs
            pts.append((-hx + r_cur * math.cos(a), r_cur * math.sin(a)))
        return pts

    pts_outer = build_loop_pts(rad)
    pts_top_mid = build_loop_pts(rad - 0.00035)
    pts_top_in = build_loop_pts(rad - 0.00105)
    n = len(pts_outer)

    # Indices of window quads in the window Z-band
    # front_xs has 8 points -> segments 0..6:
    # seg 1: [-0.0410, -0.0320] rangefinder
    # seg 3: [0.0065, 0.0225] brightline illuminator
    # seg 5: [0.0315, 0.0485] viewfinder
    # rear_xs starts at index len(front_xs) + (semi_segs - 1) -> seg +1 is [0.0450, 0.0350] eyepiece
    rear_start = len(front_xs) + (semi_segs - 1)
    eyepiece_seg = rear_start + 1

    z_levels = [
        (z0, pts_outer),
        (z1, pts_outer),
        (z2, pts_outer),
        (z3 - 0.0010, pts_outer),
        (z3 - 0.0004, pts_top_mid),
        (z3, pts_top_in),
    ]

    rings = []
    for z, pts in z_levels:
        rings.append([bm.verts.new((px, py, z)) for (px, py) in pts])

    window_faces = {}
    for lv in range(len(rings) - 1):
        r0, r1 = rings[lv], rings[lv + 1]
        for i in range(n):
            inext = (i + 1) % n
            f = bm.faces.new((r0[i], r0[inext], r1[inext], r1[i]))
            f.material_index = 0
            f.smooth = True
            if lv == 1 and i in (1, 3, 5, eyepiece_seg):
                window_faces[i] = f

    # Cap bottom and top
    f_bot = bm.faces.new(list(reversed(rings[0])))
    f_bot.material_index = 0
    f_top = bm.faces.new(rings[-1])
    f_top.material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Extrude the 4 optical bays inward to form real hollow recessed dark chambers
    for seg_idx, face in window_faces.items():
        ret = bmesh.ops.extrude_face_region(bm, geom=[face])
        new_verts = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
        depth_vec = Vector((0.0, -0.0070, 0.0)) if seg_idx == eyepiece_seg else Vector((0.0, 0.0072, 0.0))
        bmesh.ops.translate(bm, verts=new_verts, vec=depth_vec)
        cavity_faces = {f for v in new_verts for f in v.link_faces}
        for cf in cavity_faces:
            cf.material_index = 1
            cf.smooth = False

    # Add crisp engraved model lettering on top brushed chrome deck ("VERITAS M3")
    bm_txt = font_to_bmesh("VERITAS  M3", size=0.0029, extrude=0.00010, space_char=1.12, resolution=4)
    append_bm(
        bm,
        bm_txt,
        mat_index=2,
        xform=Matrix.Translation(Vector((0.0275, -0.0010, z3 + 0.00004))),
    )

    # Small recessed circular screw bosses / trim details on top plate shoulders
    for sx in (-0.062, 0.062):
        bm_s = bmesh.new()
        bmesh.ops.create_cone(
            bm_s, cap_ends=True, segments=20, radius1=0.0014, radius2=0.0014, depth=0.0004,
            matrix=Matrix.Translation(Vector((sx, 0.0, z3 + 0.0001))),
        )
        append_bm(bm, bm_s, mat_index=3)

    return create_mesh_object(
        "Camera_Top_Plate",
        bm,
        materials=[mats["satin_chrome"], mats["matte_baffle"], mats["enamel_black"], mats["polished_chrome"]],
        smooth=True,
        bevel_width=0.00028,
        bevel_segments=2,
        bevel_angle_deg=35.0,
        weighted_normal=True,
        parent=parent,
        collection=col,
    )


def build_viewfinder_glass_assembly(mats, parent, col):
    """
    Separate optical assembly containing the 3 front chrome window bezels + coated/frosted glass panes
    and rear optical eyepiece bezel + glass so it slides out cleanly during the exploded view.
    """
    bm = bmesh.new()
    zc = 0.0681
    y_front = -0.0166

    def add_window_frame_and_glass(x0, x1, z0, z1, y_face, glass_mat_idx, bezel_thick=0.0010, depth=0.0022):
        cx = 0.5 * (x0 + x1)
        cz = 0.5 * (z0 + z1)
        w = (x1 - x0)
        h = (z1 - z0)
        # Four beveled chrome bezel bars around the perimeter
        bars = [
            ((cx, y_face + depth * 0.35, z1 - bezel_thick * 0.5), (w, depth, bezel_thick)),
            ((cx, y_face + depth * 0.35, z0 + bezel_thick * 0.5), (w, depth, bezel_thick)),
            ((x0 + bezel_thick * 0.5, y_face + depth * 0.35, cz), (bezel_thick, depth, h - bezel_thick * 2.0)),
            ((x1 - bezel_thick * 0.5, y_face + depth * 0.35, cz), (bezel_thick, depth, h - bezel_thick * 2.0)),
        ]
        for pos, dims in bars:
            b = bmesh.new()
            bmesh.ops.create_cube(
                b, size=1.0,
                matrix=Matrix.Translation(Vector(pos)) @ Matrix.Diagonal((dims[0], dims[1], dims[2], 1.0)),
            )
            append_bm(bm, b, mat_index=0)

        # Optical glass pane recessed slightly behind bezel front
        bg = bmesh.new()
        gw = max(0.002, w - bezel_thick * 1.8)
        gh = max(0.002, h - bezel_thick * 1.8)
        bmesh.ops.create_cube(
            bg, size=1.0,
            matrix=Matrix.Translation(Vector((cx, y_face + 0.0012, cz)))
            @ Matrix.Diagonal((gw, 0.0012, gh, 1.0)),
        )
        append_bm(bm, bg, mat_index=glass_mat_idx)

    # 1. Rangefinder coincidence window (slightly squarer inner frame)
    add_window_frame_and_glass(-0.0410, -0.0320, 0.0638, 0.0724, y_front, glass_mat_idx=1, bezel_thick=0.0011)
    # 2. Brightline illuminator frosted fluted window
    add_window_frame_and_glass(0.0065, 0.0225, 0.0630, 0.0732, y_front, glass_mat_idx=2, bezel_thick=0.0010)
    # 3. Main large viewfinder window
    add_window_frame_and_glass(0.0315, 0.0485, 0.0630, 0.0732, y_front, glass_mat_idx=1, bezel_thick=0.0011)

    # Internal amber-tinted prism splitter behind main viewfinder (visible through coated glass!)
    bm_prism = bmesh.new()
    bmesh.ops.create_cube(
        bm_prism, size=1.0,
        matrix=Matrix.Translation(Vector((0.0400, y_front + 0.0046, zc)))
        @ Matrix.Rotation(math.radians(45.0), 4, "Z")
        @ Matrix.Diagonal((0.0055, 0.0055, 0.0070, 1.0)),
    )
    append_bm(bm, bm_prism, mat_index=1)

    # 4. Rear optical viewfinder eyepiece (at x=+0.040, y=+0.0166, z=0.0681)
    bm_eye_ring = build_lathe_ring_bm(
        [
            (0.0044, 0.0148),
            (0.0068, 0.0148),
            (0.0072, 0.0164),
            (0.0070, 0.0188),
            (0.0062, 0.0195),
            (0.0048, 0.0195),
            (0.0044, 0.0182),
        ],
        segments=40,
        mat_index=0,
    )
    append_bm(bm, bm_eye_ring, mat_index=0, xform=Matrix.Translation(Vector((0.0400, 0.0, zc))))

    # Black rubber eyecup trim ring on rear eyepiece
    bm_rubber = build_lathe_ring_bm(
        [
            (0.0052, 0.0188),
            (0.0067, 0.0188),
            (0.0067, 0.0199),
            (0.0055, 0.0199),
        ],
        segments=40,
        mat_index=3,
    )
    append_bm(bm, bm_rubber, mat_index=3, xform=Matrix.Translation(Vector((0.0400, 0.0, zc))))

    # Rear eyepiece optical glass lens
    bm_eye_glass = build_meniscus_lens_bm(0.0047, 0.0176, bulge_front=-0.0007, thickness=0.0008, radial_rings=6, segs=32)
    append_bm(bm, bm_eye_glass, mat_index=1, xform=Matrix.Translation(Vector((0.0400, 0.0, zc))))

    return create_mesh_object(
        "Camera_Viewfinder_Glass",
        bm,
        materials=[mats["polished_chrome"], mats["optical_glass"], mats["frosted_glass"], mats["black_anodized"]],
        smooth=True,
        bevel_width=0.00018,
        bevel_segments=2,
        bevel_angle_deg=35.0,
        parent=parent,
        collection=col,
    )


def build_shutter_speed_dial(mats, parent, col):
    """Knurled chrome & black enamel shutter speed dial with crisp readable numbers."""
    bm = bmesh.new()
    cx, cy, z_base = -0.0240, -0.0010, 0.0770

    # Stationary brushed-chrome base collar with red index indicator dot on front (-Y)
    bm_col = bmesh.new()
    bmesh.ops.create_cone(
        bm_col, cap_ends=True, segments=44, radius1=0.0106, radius2=0.0101, depth=0.0016,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0008))),
    )
    append_bm(bm, bm_col, mat_index=0)

    bm_dot = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_dot, u_segments=16, v_segments=10, radius=0.00065,
        matrix=Matrix.Translation(Vector((0.0, -0.0102, 0.0012))),
    )
    append_bm(bm, bm_dot, mat_index=3)

    # Knurled bright chrome perimeter skirt
    bm_knurl = build_knurled_dial_skirt_bm(
        r_valley=0.0091, r_peak=0.0097, z_start=0.0016, z_end=0.0076, teeth=44, bevel_z=0.00045, mat_index=1
    )
    append_bm(bm, bm_knurl, mat_index=1)

    # Slightly beveled black-anodized top face plate (where the crisp white/red numbers sit)
    bm_cap = bmesh.new()
    bmesh.ops.create_cone(
        bm_cap, cap_ends=True, segments=48, radius1=0.0089, radius2=0.0085, depth=0.0008,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0079))),
    )
    append_bm(bm, bm_cap, mat_index=2)

    # Central chrome screw cap with tiny screwdriver slot
    bm_ctr = bmesh.new()
    bmesh.ops.create_cone(
        bm_ctr, cap_ends=True, segments=28, radius1=0.0023, radius2=0.0021, depth=0.0005,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0085))),
    )
    append_bm(bm, bm_ctr, mat_index=1)

    # Readable shutter speed numbers arranged tangentially around dial perimeter:
    # 125 aligned dead front (-Y, ang=0) so 30, 60 (red), 125, 250, 500, 1000 face front (Frame 120)
    # and B, 1, 2, 4, 8, 15 face rear (Frame 1)!
    speeds = [
        ("125", 0.0, 4),
        ("250", 30.0, 4),
        ("500", 60.0, 4),
        ("1000", 90.0, 4),
        ("B", 120.0, 4),
        ("1", 150.0, 4),
        ("2", 180.0, 4),
        ("4", 210.0, 4),
        ("8", 240.0, 4),
        ("15", 270.0, 4),
        ("30", 300.0, 4),
        ("60", 330.0, 3),  # Classic red flash-sync 1/60s!
    ]
    r_num = 0.0061
    z_num = 0.00836
    for label, deg, mat_idx in speeds:
        ang = math.radians(deg)
        fsize = 0.00195 if len(label) <= 2 else (0.00172 if len(label) == 3 else 0.00148)
        bm_t = font_to_bmesh(label, size=fsize, extrude=0.00011, space_char=0.95, resolution=4)
        px = r_num * math.sin(ang)
        py = -r_num * math.cos(ang)
        xform = Matrix.Translation(Vector((px, py, z_num))) @ Matrix.Rotation(ang, 4, "Z")
        append_bm(bm, bm_t, mat_index=mat_idx, xform=xform)

        # Tiny radial index tick outside each number
        bm_tk = bmesh.new()
        bmesh.ops.create_cube(
            bm_tk, size=1.0,
            matrix=Matrix.Translation(Vector((0.0079 * math.sin(ang), -0.0079 * math.cos(ang), z_num)))
            @ Matrix.Rotation(ang, 4, "Z")
            @ Matrix.Diagonal((0.00024, 0.00085, 0.00014, 1.0)),
        )
        append_bm(bm, bm_tk, mat_index=mat_idx)

    return create_mesh_object(
        "Camera_Shutter_Dial",
        bm,
        materials=[
            mats["satin_chrome"],
            mats["polished_chrome"],
            mats["black_anodized"],
            mats["enamel_red"],
            mats["enamel_white"],
        ],
        smooth=True,
        location=(cx, cy, z_base),
        parent=parent,
        collection=col,
    )


def build_film_advance_lever(mats, parent, col):
    """Sculpted chrome film advance lever with ergonomic black vulcanite tip, shutter release, and frame counter."""
    bm = bmesh.new()
    px, py, pz = -0.0500, 0.0010, 0.0770

    # Stepped brushed-chrome hub collar
    bm_hub = bmesh.new()
    bmesh.ops.create_cone(
        bm_hub, cap_ends=True, segments=40, radius1=0.0078, radius2=0.0074, depth=0.0032,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0016))),
    )
    append_bm(bm, bm_hub, mat_index=0)

    # Raised shutter release collar + concave chrome plunger + cable release socket
    bm_col = bmesh.new()
    bmesh.ops.create_cone(
        bm_col, cap_ends=True, segments=36, radius1=0.0054, radius2=0.0049, depth=0.0052,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0052))),
    )
    append_bm(bm, bm_col, mat_index=0)

    bm_btn = bmesh.new()
    bmesh.ops.create_cone(
        bm_btn, cap_ends=True, segments=32, radius1=0.0037, radius2=0.0035, depth=0.0038,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0092))),
    )
    append_bm(bm, bm_btn, mat_index=1)

    bm_hole = bmesh.new()
    bmesh.ops.create_cone(
        bm_hole, cap_ends=True, segments=20, radius1=0.0012, radius2=0.0012, depth=0.0005,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0110))),
    )
    append_bm(bm, bm_hole, mat_index=3)

    # Sculpted curved chrome lever arm sweeping backward & outward (classic 25-deg ready standoff)
    arm_pts = [
        (-0.0020, 0.0010, 0.0026, 0.0040),
        (-0.0085, 0.0050, 0.0028, 0.0035),
        (-0.0155, 0.0105, 0.0030, 0.0030),
        (-0.0220, 0.0155, 0.0031, 0.0028),
    ]
    # Build smooth tapered rectangular cross-section loft for the lever arm
    arm_bm = bmesh.new()
    arm_rings = []
    for idx, (ax, ay, az, hw) in enumerate(arm_pts):
        p = Vector((ax, ay, az))
        if idx < len(arm_pts) - 1:
            t = (Vector((arm_pts[idx + 1][0], arm_pts[idx + 1][1], arm_pts[idx + 1][2])) - p).normalized()
        else:
            t = (p - Vector((arm_pts[idx - 1][0], arm_pts[idx - 1][1], arm_pts[idx - 1][2]))).normalized()
        side = Vector((-t.y, t.x, 0.0)).normalized()
        up = Vector((0.0, 0.0, 1.0))
        hh = 0.00155
        v0 = arm_bm.verts.new(p - side * hw - up * hh)
        v1 = arm_bm.verts.new(p + side * hw - up * hh)
        v2 = arm_bm.verts.new(p + side * hw + up * hh)
        v3 = arm_bm.verts.new(p - side * hw + up * hh)
        arm_rings.append((v0, v1, v2, v3))

    for i in range(len(arm_rings) - 1):
        r0, r1 = arm_rings[i], arm_rings[i + 1]
        for j in range(4):
            jn = (j + 1) % 4
            arm_bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
    arm_bm.faces.new(list(reversed(arm_rings[0])))
    arm_bm.faces.new(arm_rings[-1])
    bmesh.ops.bevel(
        arm_bm, geom=list(arm_bm.edges), offset=0.00045, segments=2, affect="EDGES", clamp_overlap=True
    )
    append_bm(bm, arm_bm, mat_index=1)

    # Articulated black vulcanite ergonomic thumb tip
    tip_bm = bmesh.new()
    bmesh.ops.create_cube(
        tip_bm, size=1.0,
        matrix=Matrix.Translation(Vector((-0.0250, 0.0175, 0.0034)))
        @ Matrix.Rotation(math.radians(-38.0), 4, "Z")
        @ Matrix.Diagonal((0.0115, 0.0056, 0.0052, 1.0)),
    )
    bmesh.ops.bevel(
        tip_bm, geom=list(tip_bm.edges), offset=0.0014, segments=3, affect="EDGES", clamp_overlap=True
    )
    append_bm(bm, tip_bm, mat_index=2)

    # Chrome hinge pin on thumb tip
    pin_bm = bmesh.new()
    bmesh.ops.create_cone(
        pin_bm, cap_ends=True, segments=20, radius1=0.0018, radius2=0.0018, depth=0.0058,
        matrix=Matrix.Translation(Vector((-0.0218, 0.0154, 0.0034))),
    )
    append_bm(bm, pin_bm, mat_index=1)

    # Circular Frame Counter window just in front of the advance collar
    fc_x, fc_y = 0.0005, -0.0102
    bm_fc_ring = bmesh.new()
    bmesh.ops.create_cone(
        bm_fc_ring, cap_ends=True, segments=28, radius1=0.0034, radius2=0.0032, depth=0.0007,
        matrix=Matrix.Translation(Vector((fc_x, fc_y, 0.00035))),
    )
    append_bm(bm, bm_fc_ring, mat_index=1)

    bm_fc_disc = bmesh.new()
    bmesh.ops.create_cone(
        bm_fc_disc, cap_ends=True, segments=24, radius1=0.0026, radius2=0.0026, depth=0.0005,
        matrix=Matrix.Translation(Vector((fc_x, fc_y, 0.00055))),
    )
    append_bm(bm, bm_fc_disc, mat_index=3)

    bm_fc_num = font_to_bmesh("24", size=0.0020, extrude=0.00008, resolution=3)
    append_bm(bm, bm_fc_num, mat_index=4, xform=Matrix.Translation(Vector((fc_x, fc_y, 0.00086))))

    return create_mesh_object(
        "Camera_Film_Advance_Lever",
        bm,
        materials=[
            mats["satin_chrome"],
            mats["polished_chrome"],
            mats["black_anodized"],
            mats["matte_baffle"],
            mats["enamel_white"],
        ],
        smooth=True,
        location=(px, py, pz),
        parent=parent,
        collection=col,
    )


def build_rewind_crank(mats, parent, col):
    """Knurled chrome film rewind knob with hinged folding crank lever on photographer's left (+X)."""
    bm = bmesh.new()
    px, py, pz = 0.0510, 0.0000, 0.0770

    # Base stepped bevel plinth
    bm_b = bmesh.new()
    bmesh.ops.create_cone(
        bm_b, cap_ends=True, segments=40, radius1=0.0094, radius2=0.0086, depth=0.0022,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0011))),
    )
    append_bm(bm, bm_b, mat_index=0)

    # Knurled main rewind drum
    bm_k = build_knurled_dial_skirt_bm(
        r_valley=0.0078, r_peak=0.0084, z_start=0.0022, z_end=0.0096, teeth=38, bevel_z=0.00045, mat_index=1
    )
    append_bm(bm, bm_k, mat_index=1)

    # Upper beveled cap
    bm_c = bmesh.new()
    bmesh.ops.create_cone(
        bm_c, cap_ends=True, segments=40, radius1=0.0079, radius2=0.0072, depth=0.0014,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0103))),
    )
    append_bm(bm, bm_c, mat_index=0)

    # Hinged crank arm tucked smoothly along top diameter + revolving chrome flip tip
    bm_arm = bmesh.new()
    bmesh.ops.create_cube(
        bm_arm, size=1.0,
        matrix=Matrix.Translation(Vector((0.0012, 0.0, 0.0114)))
        @ Matrix.Rotation(math.radians(22.0), 4, "Z")
        @ Matrix.Diagonal((0.0110, 0.0028, 0.0016, 1.0)),
    )
    bmesh.ops.bevel(bm_arm, geom=list(bm_arm.edges), offset=0.00035, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_arm, mat_index=1)

    bm_knob = bmesh.new()
    bmesh.ops.create_cone(
        bm_knob, cap_ends=True, segments=20, radius1=0.0018, radius2=0.0015, depth=0.0040,
        matrix=Matrix.Translation(Vector((0.0058, 0.0022, 0.0124))),
    )
    append_bm(bm, bm_knob, mat_index=1)

    # Small red alignment dot on top
    bm_r = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_r, u_segments=14, v_segments=8, radius=0.0006,
        matrix=Matrix.Translation(Vector((-0.0042, -0.0018, 0.0110))),
    )
    append_bm(bm, bm_r, mat_index=2)

    return create_mesh_object(
        "Camera_Rewind_Crank",
        bm,
        materials=[mats["satin_chrome"], mats["polished_chrome"], mats["enamel_red"]],
        smooth=True,
        location=(px, py, pz),
        parent=parent,
        collection=col,
    )


def build_accessory_shoe(mats, parent, col):
    """Chrome accessory cold shoe centered on top plate with side rail tracks & center leaf spring."""
    bm = bmesh.new()
    px, py, pz = 0.0055, 0.0005, 0.0770

    # Base foot plate
    b0 = bmesh.new()
    bmesh.ops.create_cube(
        b0, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0006))) @ Matrix.Diagonal((0.0185, 0.0185, 0.0012, 1.0)),
    )
    append_bm(bm, b0, mat_index=0)

    # Left and right stepped U-rails + back stop
    for sx in (-1.0, 1.0):
        b_side = bmesh.new()
        bmesh.ops.create_cube(
            b_side, size=1.0,
            matrix=Matrix.Translation(Vector((sx * 0.0080, 0.0, 0.0020)))
            @ Matrix.Diagonal((0.0024, 0.0185, 0.0024, 1.0)),
        )
        append_bm(bm, b_side, mat_index=1)

        b_lip = bmesh.new()
        bmesh.ops.create_cube(
            b_lip, size=1.0,
            matrix=Matrix.Translation(Vector((sx * 0.0064, 0.0, 0.0029)))
            @ Matrix.Diagonal((0.0038, 0.0185, 0.0008, 1.0)),
        )
        append_bm(bm, b_lip, mat_index=1)

    b_back = bmesh.new()
    bmesh.ops.create_cube(
        b_back, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, -0.0080, 0.0019)))
        @ Matrix.Diagonal((0.0160, 0.0024, 0.0022, 1.0)),
    )
    append_bm(bm, b_back, mat_index=1)

    # Center tension leaf spring
    b_spr = bmesh.new()
    bmesh.ops.create_cube(
        b_spr, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 0.0010, 0.0015)))
        @ Matrix.Diagonal((0.0068, 0.0110, 0.0005, 1.0)),
    )
    append_bm(bm, b_spr, mat_index=0)

    return create_mesh_object(
        "Camera_Accessory_Shoe",
        bm,
        materials=[mats["satin_chrome"], mats["polished_chrome"]],
        smooth=True,
        bevel_width=0.00018,
        bevel_segments=2,
        bevel_angle_deg=35.0,
        location=(px, py, pz),
        parent=parent,
        collection=col,
    )


def build_strap_lug(name, side_sign, mats, parent, col):
    """Chromed steel eyelet strap lug + split stainless steel triangular ring on each end of the body."""
    bm = bmesh.new()
    x_attach = side_sign * 0.0688
    z_attach = 0.0525

    # Circular base washer & eyelet boss extending outward along side_sign * X
    bm_boss = bmesh.new()
    bmesh.ops.create_cone(
        bm_boss, cap_ends=True, segments=28, radius1=0.0044, radius2=0.0036, depth=0.0048,
        matrix=Matrix.Translation(Vector((side_sign * 0.0020, 0.0, 0.0)))
        @ Matrix.Rotation(math.pi * 0.5, 4, "Y"),
    )
    append_bm(bm, bm_boss, mat_index=0)

    # Eyelet tab with machined torus loop
    bm_loop = bmesh.new()
    segs_u, segs_v = 24, 12
    R_maj, r_min = 0.0032, 0.0011
    rings = []
    for i in range(segs_u):
        a = (2.0 * math.pi * i) / segs_u
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(segs_v):
            b = (2.0 * math.pi * j) / segs_v
            cb, sb = math.cos(b), math.sin(b)
            # Loop in X-Z plane centered at (side_sign * 0.0052, 0, 0)
            lx = side_sign * 0.0052 + (R_maj + r_min * cb) * ca
            ly = r_min * sb
            lz = (R_maj + r_min * cb) * sa
            ring.append(bm_loop.verts.new((lx, ly, lz)))
        rings.append(ring)
    for i in range(segs_u):
        inext = (i + 1) % segs_u
        for j in range(segs_v):
            jn = (j + 1) % segs_v
            bm_loop.faces.new((rings[i][j], rings[inext][j], rings[inext][jn], rings[i][jn]))
    append_bm(bm, bm_loop, mat_index=0)

    # Hanging stainless steel split ring (angled gracefully downward along Z)
    bm_ring = bmesh.new()
    R_s, r_s = 0.0062, 0.00072
    rings2 = []
    for i in range(28):
        a = (2.0 * math.pi * i) / 28
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(10):
            b = (2.0 * math.pi * j) / 10
            cb, sb = math.cos(b), math.sin(b)
            # Ring in Y-Z plane tilted slightly outward
            lx = r_s * sb
            ly = (R_s + r_s * cb) * ca
            lz = (R_s + r_s * cb) * sa
            ring.append(bm_ring.verts.new((lx, ly, lz)))
        rings2.append(ring)
    for i in range(28):
        inext = (i + 1) % 28
        for j in range(10):
            jn = (j + 1) % 10
            bm_ring.faces.new((rings2[i][j], rings2[inext][j], rings2[inext][jn], rings2[i][jn]))
    ring_xf = (
        Matrix.Translation(Vector((side_sign * 0.0074, 0.0, -0.0056)))
        @ Matrix.Rotation(side_sign * math.radians(16.0), 4, "Y")
    )
    append_bm(bm, bm_ring, mat_index=0, xform=ring_xf)

    return create_mesh_object(
        name,
        bm,
        materials=[mats["polished_chrome"]],
        smooth=True,
        location=(x_attach, 0.0, z_attach),
        parent=parent,
        collection=col,
    )


def build_self_timer_lever(mats, parent, col):
    """Iconic vintage chrome mechanical self-timer lever on the front-left of the body."""
    bm = bmesh.new()
    px, py, pz = -0.0445, -0.0170, 0.0360

    # Knurled chrome mounting boss
    bm_b = bmesh.new()
    bmesh.ops.create_cone(
        bm_b, cap_ends=True, segments=28, radius1=0.0052, radius2=0.0046, depth=0.0032,
        matrix=Matrix.Translation(Vector((0.0, -0.0014, 0.0))) @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_b, mat_index=0)

    # Tapered vertical lever arm pointing down
    bm_arm = bmesh.new()
    bmesh.ops.create_cube(
        bm_arm, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, -0.0032, -0.0095)))
        @ Matrix.Diagonal((0.0046, 0.0020, 0.0185, 1.0)),
    )
    bmesh.ops.bevel(bm_arm, geom=list(bm_arm.edges), offset=0.00055, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_arm, mat_index=1)

    # Small recessed start button near bottom of lever
    bm_btn = bmesh.new()
    bmesh.ops.create_cone(
        bm_btn, cap_ends=True, segments=20, radius1=0.0019, radius2=0.0016, depth=0.0026,
        matrix=Matrix.Translation(Vector((0.0, -0.0044, -0.0145))) @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_btn, mat_index=1)

    # Central cap screw
    bm_sc = bmesh.new()
    bmesh.ops.create_cone(
        bm_sc, cap_ends=True, segments=20, radius1=0.0022, radius2=0.0020, depth=0.0018,
        matrix=Matrix.Translation(Vector((0.0, -0.0038, 0.0))) @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_sc, mat_index=1)

    return create_mesh_object(
        "Camera_Self_Timer_Lever",
        bm,
        materials=[mats["satin_chrome"], mats["polished_chrome"]],
        smooth=True,
        location=(px, py, pz),
        parent=parent,
        collection=col,
    )


def build_rear_door_with_asa_dial(mats, parent, col):
    """
    Hinged rear film door with vulcanite leatherette panel, chrome trim molding,
    and detailed brushed-chrome ASA/DIN film reminder dial with readable numbers (visible in Frame 1!).
    """
    bm = bmesh.new()
    zc = 0.0335
    y_back = 0.0165

    # Chrome outer bezel frame of the rear door
    bm_fr = bmesh.new()
    bmesh.ops.create_cube(
        bm_fr, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, y_back - 0.0004, zc)))
        @ Matrix.Diagonal((0.0940, 0.0022, 0.0460, 1.0)),
    )
    bmesh.ops.bevel(bm_fr, geom=list(bm_fr.edges), offset=0.0005, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_fr, mat_index=0)

    # Vulcanite leatherette center panel on door
    bm_l = bmesh.new()
    bmesh.ops.create_cube(
        bm_l, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, y_back + 0.0004, zc)))
        @ Matrix.Diagonal((0.0906, 0.0016, 0.0426, 1.0)),
    )
    bmesh.ops.bevel(bm_l, geom=list(bm_l.edges), offset=0.0004, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_l, mat_index=1)

    # Classic Brushed-Chrome ASA Film Speed Reminder Dial (D=22mm, centered on back door)
    dial_y = y_back + 0.0016
    bm_base = bmesh.new()
    bmesh.ops.create_cone(
        bm_base, cap_ends=True, segments=48, radius1=0.0114, radius2=0.0108, depth=0.0016,
        matrix=Matrix.Translation(Vector((0.0, dial_y, zc))) @ Matrix.Rotation(-math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_base, mat_index=0)

    bm_face = bmesh.new()
    bmesh.ops.create_cone(
        bm_face, cap_ends=True, segments=44, radius1=0.0094, radius2=0.0092, depth=0.0010,
        matrix=Matrix.Translation(Vector((0.0, dial_y + 0.0008, zc))) @ Matrix.Rotation(-math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_face, mat_index=2)

    # Center "ASA" emblem + readable speed values (50, 100, 200, 400) facing +Y (right-side up in Frame 1!)
    rot_rear = Matrix.Rotation(math.pi, 4, "Z") @ Matrix.Rotation(math.pi * 0.5, 4, "X")
    bm_asa = font_to_bmesh("ASA", size=0.0024, extrude=0.00010, resolution=4)
    append_bm(bm, bm_asa, mat_index=3, xform=Matrix.Translation(Vector((0.0, dial_y + 0.00138, zc))) @ rot_rear)

    for label, deg in [("400", 0.0), ("200", 90.0), ("100", 180.0), ("50", 270.0)]:
        a = math.radians(deg)
        r_a = 0.0064
        # Facing +Y: viewer's right is -X, viewer's up is +Z
        px = -r_a * math.sin(a)
        pz = zc + r_a * math.cos(a)
        bm_n = font_to_bmesh(label, size=0.0020, extrude=0.00009, resolution=4)
        append_bm(bm, bm_n, mat_index=3, xform=Matrix.Translation(Vector((px, dial_y + 0.00138, pz))) @ rot_rear)

    # Red index pointer at top of ASA dial
    bm_ptr = bmesh.new()
    bmesh.ops.create_cone(
        bm_ptr, cap_ends=True, segments=3, radius1=0.0014, radius2=0.0001, depth=0.0005,
        matrix=Matrix.Translation(Vector((0.0, dial_y + 0.0011, zc + 0.0102)))
        @ Matrix.Rotation(-math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bm_ptr, mat_index=4)

    # Internal spring-loaded black film pressure plate (visible when rear door slides back in exploded view!)
    bm_pp = bmesh.new()
    bmesh.ops.create_cube(
        bm_pp, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, y_back - 0.0024, zc)))
        @ Matrix.Diagonal((0.0440, 0.0014, 0.0300, 1.0)),
    )
    append_bm(bm, bm_pp, mat_index=2)

    return create_mesh_object(
        "Camera_Rear_Door",
        bm,
        materials=[
            mats["satin_chrome"],
            mats["leatherette"],
            mats["black_anodized"],
            mats["enamel_white"],
            mats["enamel_red"],
        ],
        smooth=True,
        parent=parent,
        collection=col,
    )


def build_body_core_and_bottom_plate(mats, parent, col):
    """Build Camera_Body_Core (leatherette + chrome trims + inner brass chassis) and Camera_Bottom_Plate."""
    # --- Camera_Bottom_Plate (z = 0.000..0.0080) ---
    bm_bot = build_stadium_prism_bm(
        half_straight_x=0.0525, radius=0.0166, z_bottom=0.0000, z_top=0.0080,
        semi_segs=18, top_bevel=0.00035, bot_bevel=0.0012,
    )
    # Recessed folding D-ring baseplate lock key & tripod socket on underside
    bm_tripod = bmesh.new()
    bmesh.ops.create_cone(
        bm_tripod, cap_ends=True, segments=28, radius1=0.0052, radius2=0.0052, depth=0.0010,
        matrix=Matrix.Translation(Vector((-0.0360, 0.0, 0.0003))),
    )
    append_bm(bm_bot, bm_tripod, mat_index=1)

    bm_key = bmesh.new()
    bmesh.ops.create_cone(
        bm_key, cap_ends=True, segments=32, radius1=0.0088, radius2=0.0085, depth=0.0012,
        matrix=Matrix.Translation(Vector((0.0460, 0.0, 0.0002))),
    )
    append_bm(bm_bot, bm_key, mat_index=1)

    bottom_plate = create_mesh_object(
        "Camera_Bottom_Plate",
        bm_bot,
        materials=[mats["satin_chrome"], mats["polished_chrome"]],
        smooth=True,
        bevel_width=0.00022,
        bevel_segments=2,
        bevel_angle_deg=35.0,
        weighted_normal=True,
        parent=parent,
        collection=col,
    )

    # --- Camera_Body_Core (z = 0.0080..0.0590) ---
    bm_body = bmesh.new()
    # Inner satin-chrome top & bottom trim collars exposed cleanly above & below leatherette
    bm_trim = build_stadium_prism_bm(
        half_straight_x=0.0525, radius=0.0163, z_bottom=0.0080, z_top=0.0590,
        semi_segs=18, top_bevel=0.0004, bot_bevel=0.0004,
    )
    append_bm(bm_body, bm_trim, mat_index=0)

    # Proud textured black vulcanite leatherette body wrap
    bm_leath = build_stadium_prism_bm(
        half_straight_x=0.0525, radius=0.0167, z_bottom=0.0094, z_top=0.0576,
        semi_segs=20, top_bevel=0.00055, bot_bevel=0.00055,
    )
    append_bm(bm_body, bm_leath, mat_index=1)

    # Machined internal brass & black rangefinder mechanism deck (revealed when Top Plate lifts in exploded view!)
    bm_deck = bmesh.new()
    bmesh.ops.create_cube(
        bm_deck, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0628))) @ Matrix.Diagonal((0.1060, 0.0230, 0.0076, 1.0)),
    )
    bmesh.ops.bevel(bm_deck, geom=list(bm_deck.edges), offset=0.0006, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm_body, bm_deck, mat_index=2)

    # Brass shutter spindle & wind gear shafts rising from the internal deck
    for gx, gr, gh in [(-0.0500, 0.0046, 0.0110), (-0.0240, 0.0052, 0.0115), (0.0510, 0.0044, 0.0115)]:
        bm_sp = bmesh.new()
        bmesh.ops.create_cone(
            bm_sp, cap_ends=True, segments=24, radius1=gr, radius2=gr * 0.92, depth=gh,
            matrix=Matrix.Translation(Vector((gx, 0.0, 0.0665 + gh * 0.25))),
        )
        append_bm(bm_body, bm_sp, mat_index=2)

    # Internal dark-anodized rangefinder beam-splitter housing block on deck
    bm_rf = bmesh.new()
    bmesh.ops.create_cube(
        bm_rf, size=1.0,
        matrix=Matrix.Translation(Vector((0.0220, -0.0010, 0.0680))) @ Matrix.Diagonal((0.0560, 0.0160, 0.0085, 1.0)),
    )
    append_bm(bm_body, bm_rf, mat_index=3)

    # Internal lower 35mm film spool & take-up drum (visible when bottom plate drops down!)
    for fx, fr in [(-0.0480, 0.0088), (0.0480, 0.0105)]:
        bm_sp = bmesh.new()
        bmesh.ops.create_cone(
            bm_sp, cap_ends=True, segments=24, radius1=fr, radius2=fr, depth=0.0065,
            matrix=Matrix.Translation(Vector((fx, 0.0, 0.0052))),
        )
        append_bm(bm_body, bm_sp, mat_index=2)

    # Dark cloth shutter gate chamber behind the lens mount (so looking into f/2 lens sees a real dark throat)
    bm_throat = bmesh.new()
    bmesh.ops.create_cone(
        bm_throat, cap_ends=True, segments=36, radius1=0.0180, radius2=0.0180, depth=0.0080,
        matrix=Matrix.Translation(Vector((0.0, -0.0135, 0.0335))) @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    append_bm(bm_body, bm_throat, mat_index=4)

    body_core = create_mesh_object(
        "Camera_Body_Core",
        bm_body,
        materials=[
            mats["satin_chrome"],
            mats["leatherette"],
            mats["brass"],
            mats["black_anodized"],
            mats["matte_baffle"],
        ],
        smooth=True,
        parent=parent,
        collection=col,
    )
    return body_core, bottom_plate


def build_lens_assemblies(mats, parent, col):
    """
    Build all 6 named lens sub-assemblies centered at (0.0, 0.0, 0.0335), pointing along -Y:
      1. Lens_Mount_Flange
      2. Lens_Inner_Barrel (with DOF scale & red focus index diamond)
      3. Lens_Focus_Ring (real 3D knurling + curved engraved distance scale in m & ft + infinity + tab)
      4. Lens_Aperture_Ring (engraved f-stops 2..16, rotates in sync with aperture close!)
      5. Lens_Aperture_Blades (carrier ring + 8 working crescent blades Aperture_Blade_01..08)
      6. Lens_Front_Element_Group (curved AR-coated front & rear optics + engraved front bezel)
    """
    lz = 0.0335
    parts = {}

    # -------------------------------------------------------------------------
    # 1. Lens_Mount_Flange (y = -0.0165 .. -0.0225)
    # -------------------------------------------------------------------------
    bm = build_lathe_ring_bm(
        [
            (0.0182, -0.0162),
            (0.0246, -0.0162),
            (0.0246, -0.0205),
            (0.0238, -0.0224),
            (0.0218, -0.0228),
            (0.0182, -0.0228),
        ],
        segments=64,
        mat_index=0,
    )
    # Four tiny recessed mounting screws around bayonet flange
    for ang_deg in (45.0, 135.0, 225.0, 315.0):
        a = math.radians(ang_deg)
        bs = bmesh.new()
        bmesh.ops.create_cone(
            bs, cap_ends=True, segments=16, radius1=0.0010, radius2=0.0010, depth=0.0005,
            matrix=Matrix.Translation(Vector((0.0222 * math.sin(a), -0.0224, 0.0222 * math.cos(a))))
            @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
        )
        append_bm(bm, bs, mat_index=1)

    # Red Leica-style bayonet alignment dot at 11 o'clock
    br = bmesh.new()
    bmesh.ops.create_uvsphere(
        br, u_segments=16, v_segments=10, radius=0.0010,
        matrix=Matrix.Translation(Vector((-0.0075, -0.0226, 0.0210))),
    )
    append_bm(bm, br, mat_index=2)

    # Chrome lens release button on left flank (-X)
    bb = bmesh.new()
    bmesh.ops.create_cone(
        bb, cap_ends=True, segments=28, radius1=0.0044, radius2=0.0038, depth=0.0055,
        matrix=Matrix.Translation(Vector((-0.0278, -0.0195, 0.0)))
        @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    append_bm(bm, bb, mat_index=1)

    parts["Lens_Mount_Flange"] = create_mesh_object(
        "Lens_Mount_Flange",
        bm,
        materials=[mats["satin_chrome"], mats["polished_chrome"], mats["enamel_red"]],
        smooth=True,
        location=(0.0, 0.0, lz),
        parent=parent,
        collection=col,
    )

    # -------------------------------------------------------------------------
    # 2. Lens_Inner_Barrel (y = -0.0225 .. -0.0315) + DOF Scale & Red Index Diamond
    # -------------------------------------------------------------------------
    bm = build_lathe_ring_bm(
        [
            (0.0176, -0.0215),
            (0.0228, -0.0215),
            (0.0246, -0.0232),
            (0.0248, -0.0298),
            (0.0240, -0.0316),
            (0.0176, -0.0316),
        ],
        segments=64,
        mat_index=0,
    )
    # Dark inner baffle tube extending smoothly inside
    bm_tube = build_lathe_ring_bm(
        [
            (0.0160, -0.0205),
            (0.0176, -0.0205),
            (0.0176, -0.0345),
            (0.0160, -0.0345),
        ],
        segments=48,
        mat_index=1,
    )
    append_bm(bm, bm_tube, mat_index=1)

    # Raised red center focus index diamond on top of DOF collar (angle = 0)
    bm_dia = bmesh.new()
    bmesh.ops.create_cube(
        bm_dia, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, -0.0292, 0.02485)))
        @ Matrix.Rotation(math.radians(45.0), 4, "Z")
        @ Matrix.Diagonal((0.0014, 0.0014, 0.0005, 1.0)),
    )
    append_bm(bm, bm_dia, mat_index=2)

    # Symmetrical DOF scale ticks & crisp engraved numbers ("16 8 4 | 4 8 16")
    for label, deg in [("16", -44.0), ("8", -27.0), ("4", -13.0), ("4", 13.0), ("8", 27.0), ("16", 44.0)]:
        bm_t = font_to_bmesh(label, size=0.0020, extrude=0.00011, resolution=4)
        wrap_bm_onto_lens_cylinder(bm_t, radius=0.0248, y_center=-0.0260, angle_center_rad=math.radians(deg))
        append_bm(bm, bm_t, mat_index=3)

        ang = math.radians(deg)
        bm_tk = bmesh.new()
        bmesh.ops.create_cube(
            bm_tk, size=1.0,
            matrix=Matrix.Rotation(ang, 4, "Y")
            @ Matrix.Translation(Vector((0.0, -0.0294, 0.02485)))
            @ Matrix.Diagonal((0.00028, 0.0026, 0.00022, 1.0)),
        )
        append_bm(bm, bm_tk, mat_index=3)

    parts["Lens_Inner_Barrel"] = create_mesh_object(
        "Lens_Inner_Barrel",
        bm,
        materials=[mats["satin_chrome"], mats["matte_baffle"], mats["enamel_red"], mats["enamel_black"]],
        smooth=True,
        location=(0.0, 0.0, lz),
        parent=parent,
        collection=col,
    )

    # -------------------------------------------------------------------------
    # 3. Lens_Focus_Ring (y = -0.0315 .. -0.0465): Distance Scale + Real 3D Knurling + Tab
    # -------------------------------------------------------------------------
    bm = bmesh.new()
    # Rear smooth black-anodized distance-scale cylinder (y = -0.0315 .. -0.0392)
    bm_scale_cyl = build_lathe_ring_bm(
        [
            (0.0218, -0.0315),
            (0.0256, -0.0315),
            (0.0264, -0.0323),
            (0.0264, -0.0388),
            (0.0258, -0.0394),
            (0.0218, -0.0394),
        ],
        segments=72,
        mat_index=0,
    )
    append_bm(bm, bm_scale_cyl, mat_index=0)

    # Thin gleaming chrome accent trim ring between distance scale and knurled grip
    bm_accent = build_lathe_ring_bm(
        [
            (0.0255, -0.0389),
            (0.0267, -0.0391),
            (0.0267, -0.0400),
            (0.0255, -0.0402),
        ],
        segments=72,
        mat_index=1,
    )
    append_bm(bm, bm_accent, mat_index=1)

    # Real 3D Knurled Focus Grip Band (y = -0.0400 .. -0.0465, 72 machined flutes!)
    bm_knurl = build_knurled_cylinder_bm(
        r_valley=0.0256, r_peak=0.0267, y_start=-0.0465, y_end=-0.0400, teeth=72, bevel_y=0.00055, mat_index=0
    )
    append_bm(bm, bm_knurl, mat_index=0)

    # Iconic curved chrome focusing finger tab at 7-o'clock bottom-left
    tab_ang = math.radians(-135.0)
    bm_tab = bmesh.new()
    bmesh.ops.create_cube(
        bm_tab, size=1.0,
        matrix=Matrix.Rotation(tab_ang, 4, "Y")
        @ Matrix.Translation(Vector((0.0, -0.0432, 0.0294)))
        @ Matrix.Diagonal((0.0110, 0.0062, 0.0058, 1.0)),
    )
    bmesh.ops.bevel(bm_tab, geom=list(bm_tab.edges), offset=0.0014, segments=3, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_tab, mat_index=1)

    # ENGRAVED DISTANCE SCALE — READABLE NUMBERS ON CYLINDER!
    # Meters (bright crisp enamel white, front row y = -0.0338)
    r_dist = 0.0264
    meters_marks = [
        ("0.7", -68.0),
        ("1", -48.0),
        ("1.5", -29.0),
        ("2", -12.0),
        ("3", 4.0),
        ("5", 22.0),
        ("10", 42.0),
    ]
    for label, deg in meters_marks:
        bm_m = font_to_bmesh(label, size=0.00285, extrude=0.00014, space_char=0.95, resolution=4)
        wrap_bm_onto_lens_cylinder(bm_m, radius=r_dist, y_center=-0.0340, angle_center_rad=math.radians(deg))
        append_bm(bm, bm_m, mat_index=2)

        # Engraved tick mark under each meter value
        bm_tk = bmesh.new()
        bmesh.ops.create_cube(
            bm_tk, size=1.0,
            matrix=Matrix.Rotation(math.radians(deg), 4, "Y")
            @ Matrix.Translation(Vector((0.0, -0.0321, r_dist + 0.00010)))
            @ Matrix.Diagonal((0.00032, 0.0013, 0.00020, 1.0)),
        )
        append_bm(bm, bm_tk, mat_index=2)

    # Procedural infinity symbol at +64 deg (meters row)
    bm_inf = build_infinity_symbol_bmesh(width=0.0038, height=0.0019, stroke=0.00034, extrude=0.00016)
    wrap_bm_onto_lens_cylinder(bm_inf, radius=r_dist, y_center=-0.0340, angle_center_rad=math.radians(64.0))
    append_bm(bm, bm_inf, mat_index=2)

    bm_tk_inf = bmesh.new()
    bmesh.ops.create_cube(
        bm_tk_inf, size=1.0,
        matrix=Matrix.Rotation(math.radians(64.0), 4, "Y")
        @ Matrix.Translation(Vector((0.0, -0.0321, r_dist + 0.00010)))
        @ Matrix.Diagonal((0.00032, 0.0013, 0.00020, 1.0)),
    )
    append_bm(bm, bm_tk_inf, mat_index=2)

    # Feet scale (classic Leica amber-orange enamel, second row y = -0.0372)
    feet_marks = [
        ("2.5", -64.0),
        ("3.5", -44.0),
        ("5", -26.0),
        ("7", -9.0),
        ("10", 8.0),
        ("15", 26.0),
        ("30", 46.0),
    ]
    for label, deg in feet_marks:
        bm_f = font_to_bmesh(label, size=0.00225, extrude=0.00013, space_char=0.95, resolution=4)
        wrap_bm_onto_lens_cylinder(bm_f, radius=r_dist, y_center=-0.0372, angle_center_rad=math.radians(deg))
        append_bm(bm, bm_f, mat_index=3)

    parts["Lens_Focus_Ring"] = create_mesh_object(
        "Lens_Focus_Ring",
        bm,
        materials=[
            mats["black_anodized"],
            mats["satin_chrome"],
            mats["enamel_white"],
            mats["enamel_amber"],
        ],
        smooth=True,
        location=(0.0, 0.0, lz),
        parent=parent,
        collection=col,
    )

    # -------------------------------------------------------------------------
    # 4. Lens_Aperture_Ring (y = -0.0465 .. -0.0555): Rotates f/2 -> f/16 in frames 120-180!
    # -------------------------------------------------------------------------
    bm = bmesh.new()
    bm_ring = build_lathe_ring_bm(
        [
            (0.0226, -0.0465),
            (0.0246, -0.0465),
            (0.0250, -0.0472),
            (0.0250, -0.0518),
            (0.0244, -0.0524),
            (0.0244, -0.0555),
            (0.0226, -0.0555),
        ],
        segments=72,
        mat_index=0,
    )
    append_bm(bm, bm_ring, mat_index=0)

    # Fine satin-chrome scalloped grip band on front half of aperture ring
    bm_aknurl = build_knurled_cylinder_bm(
        r_valley=0.0242, r_peak=0.0250, y_start=-0.0552, y_end=-0.0522, teeth=54, bevel_y=0.00035, mat_index=1
    )
    append_bm(bm, bm_aknurl, mat_index=1)

    # Engraved f-stop numbers (2 at 0 deg top, advancing +12 deg per stop up to 16 at +72 deg)
    fstops = [
        ("2", 0.0),
        ("2.8", 12.0),
        ("4", 24.0),
        ("5.6", 36.0),
        ("8", 48.0),
        ("11", 60.0),
        ("16", 72.0),
    ]
    for label, deg in fstops:
        bm_a = font_to_bmesh(label, size=0.0023, extrude=0.00013, space_char=0.92, resolution=4)
        wrap_bm_onto_lens_cylinder(bm_a, radius=0.0250, y_center=-0.0493, angle_center_rad=math.radians(deg))
        append_bm(bm, bm_a, mat_index=2)

    parts["Lens_Aperture_Ring"] = create_mesh_object(
        "Lens_Aperture_Ring",
        bm,
        materials=[mats["black_anodized"], mats["satin_chrome"], mats["enamel_white"]],
        smooth=True,
        location=(0.0, 0.0, lz),
        parent=parent,
        collection=col,
    )

    # -------------------------------------------------------------------------
    # 5. Lens_Aperture_Blades (y = -0.0490): Carrier Ring + 8 Working Crescent Iris Blades
    # -------------------------------------------------------------------------
    aperture_root = make_empty(
        "Lens_Aperture_Blades",
        location=(0.0, -0.0490, lz),
        parent=parent,
        collection=col,
    )
    parts["Lens_Aperture_Blades"] = aperture_root

    # Precision machined steel iris housing carrier ring (frames the 8 blades cleanly in exploded view)
    bm_carr = build_lathe_ring_bm(
        [
            (0.0140, -0.0014),
            (0.0225, -0.0014),
            (0.0228, -0.0008),
            (0.0228, 0.0016),
            (0.0220, 0.0020),
            (0.0140, 0.0020),
            (0.0140, 0.0011),
            (0.0216, 0.0011),
            (0.0216, -0.0008),
            (0.0140, -0.0008),
        ],
        segments=64,
        mat_index=0,
    )
    create_mesh_object(
        "Aperture_Carrier_Ring",
        bm_carr,
        materials=[mats["black_anodized"]],
        smooth=True,
        parent=aperture_root,
        collection=col,
    )

    # Exact kinematic 8-blade iris parameters:
    # R_p = 15.6 mm pivot circle, R_open = 12.4 mm (f/2 = 24.8 mm clear opening)
    # At blade_rot_y = -40.7 deg -> R_closed = 12.4 - 2*15.6*sin(20.35 deg) = 1.55 mm (f/16 = 3.1 mm opening!)
    r_pivot = 0.0156
    r_open = 0.0124
    r_outer = 0.0198
    blade_thick = 0.00020
    num_blades = 8
    blades = []

    def build_single_crescent_blade_bm():
        bm_b = bmesh.new()
        steps = 24
        alpha_min = math.radians(-18.0)
        alpha_max = math.radians(118.0)
        y_half = blade_thick * 0.5

        front_in = []
        front_out = []
        back_in = []
        back_out = []

        for k in range(steps + 1):
            t = k / steps
            a = alpha_min + t * (alpha_max - alpha_min)

            # Smooth inner contour: rounds cleanly behind pivot then locks to exact R_open arc
            if t < 0.14:
                u = t / 0.14
                r_in = r_open + 0.0024 * ((1.0 - u) ** 2)
            else:
                r_in = r_open

            # Smooth outer contour: full R_outer coverage, gently tapered near tip
            if t > 0.80:
                u = (t - 0.80) / 0.20
                r_out_k = r_outer - (r_outer - (r_open + 0.0007)) * (u * u)
            else:
                r_out_k = r_outer

            # Subtle helical shingle ramp in Y so adjacent overlapping blades NEVER z-fight
            y_shingle = -0.00028 + 0.00056 * t
            ca, sa = math.cos(a), math.sin(a)

            xi = r_in * ca - r_pivot
            zi = r_in * sa
            xo = r_out_k * ca - r_pivot
            zo = r_out_k * sa

            front_in.append(bm_b.verts.new((xi, y_shingle - y_half, zi)))
            front_out.append(bm_b.verts.new((xo, y_shingle - y_half, zo)))
            back_in.append(bm_b.verts.new((xi, y_shingle + y_half, zi)))
            back_out.append(bm_b.verts.new((xo, y_shingle + y_half, zo)))

        for k in range(steps):
            # Front face, back face, inner aperture rim, outer rim
            bm_b.faces.new((front_in[k], front_out[k], front_out[k + 1], front_in[k + 1]))
            bm_b.faces.new((back_in[k + 1], back_out[k + 1], back_out[k], back_in[k]))
            bm_b.faces.new((front_in[k], front_in[k + 1], back_in[k + 1], back_in[k]))
            bm_b.faces.new((front_out[k + 1], front_out[k], back_out[k], back_out[k + 1]))

        # End caps (heel and tip)
        bm_b.faces.new((front_out[0], front_in[0], back_in[0], back_out[0]))
        bm_b.faces.new((front_in[-1], front_out[-1], back_out[-1], back_in[-1]))

        bmesh.ops.recalc_face_normals(bm_b, faces=bm_b.faces)
        return bm_b

    for i in range(num_blades):
        phi = (2.0 * math.pi * i) / num_blades
        pivot_holder = make_empty(
            f"Aperture_Pivot_{i + 1:02d}",
            location=(0.0, 0.0, 0.0),
            rotation=(0.0, phi, 0.0),
            parent=aperture_root,
            collection=col,
        )
        bm_blade = build_single_crescent_blade_bm()
        blade_obj = create_mesh_object(
            f"Aperture_Blade_{i + 1:02d}",
            bm_blade,
            materials=[mats["aperture_blade"]],
            smooth=False,
            bevel_width=0.00005,
            bevel_segments=2,
            bevel_angle_deg=35.0,
            location=(r_pivot, 0.0, 0.0),
            parent=pivot_holder,
            collection=col,
        )
        blades.append(blade_obj)

    # -------------------------------------------------------------------------
    # 6. Lens_Front_Element_Group (y = -0.0555 .. -0.0635): Front & Rear Coated Glass + Engraved Bezel
    # -------------------------------------------------------------------------
    bm = bmesh.new()

    # Outer black-anodized front filter barrel with stepped internal anti-reflective baffles
    bm_bar = build_lathe_ring_bm(
        [
            (0.0138, -0.0508),  # rear iris baffle throat (27.6mm clear bore!)
            (0.0176, -0.0555),
            (0.0226, -0.0555),
            (0.0241, -0.0562),
            (0.0241, -0.0622),
            (0.0232, -0.0633),  # front filter rim
            (0.0226, -0.0633),
            (0.0224, -0.0616),  # flat nameplate recess plane
            (0.0178, -0.0616),
            (0.0175, -0.0596),  # front glass seat
            (0.0168, -0.0585),
            (0.0156, -0.0560),
            (0.0145, -0.0535),
            (0.0138, -0.0518),
        ],
        segments=72,
        mat_index=0,
    )
    append_bm(bm, bm_bar, mat_index=0)

    # Gleaming thin satin-chrome outer front nose trim ring
    bm_nose = build_lathe_ring_bm(
        [
            (0.0235, -0.0620),
            (0.0243, -0.0620),
            (0.0243, -0.0631),
            (0.0234, -0.0635),
            (0.0229, -0.0633),
            (0.0233, -0.0625),
        ],
        segments=72,
        mat_index=1,
    )
    append_bm(bm, bm_nose, mat_index=1)

    # Curved multi-coated front convex optical meniscus glass element (R = 17.6mm, crystal-clear view of iris!)
    bm_front_glass = build_meniscus_lens_bm(
        radius=0.0176, y_rim=-0.0592, bulge_front=0.0024, thickness=0.00085, radial_rings=14, segs=64
    )
    append_bm(bm, bm_front_glass, mat_index=2)

    # Secondary inner concave doublet reflection glass behind the iris (adds deep multi-coated optical glow!)
    bm_rear_glass = build_meniscus_lens_bm(
        radius=0.0145, y_rim=-0.0435, bulge_front=-0.0014, thickness=0.00075, radial_rings=10, segs=48
    )
    append_bm(bm, bm_rear_glass, mat_index=2)

    # Crisp white engraved lettering around front optical nameplate bezel
    bm_top_arc = wrap_arc_text_front_bezel(
        "SUMMICRON  1:2 / 50mm", radius=0.0201, y_plane=-0.06168, size=0.00195, start_deg=-68.0, end_deg=68.0
    )
    append_bm(bm, bm_top_arc, mat_index=3)

    bm_bot_arc = wrap_arc_text_front_bezel(
        "WETZLAR  NR.1964821", radius=0.0201, y_plane=-0.06168, size=0.00175, start_deg=118.0, end_deg=242.0
    )
    # Keep bottom arc upright relative to viewer by flipping individual chars around local Y?
    # Actually circular radial lettering around bottom bezel reads naturally like real Leica/Zeiss lenses!
    append_bm(bm, bm_bot_arc, mat_index=3)

    parts["Lens_Front_Element_Group"] = create_mesh_object(
        "Lens_Front_Element_Group",
        bm,
        materials=[
            mats["black_anodized"],
            mats["polished_chrome"],
            mats["optical_glass"],
            mats["enamel_white"],
        ],
        smooth=True,
        location=(0.0, 0.0, lz),
        parent=parent,
        collection=col,
    )

    return parts, blades


def build_rangefinder_camera(mats):
    """Assemble the complete 18-part 1960s rangefinder camera under Camera_Rig."""
    col = get_or_create_collection("Hero_Camera")
    rig = make_empty("Camera_Rig", location=(0.0, 0.0, 0.0050), collection=col)

    parts = {}
    body_core, bottom_plate = build_body_core_and_bottom_plate(mats, rig, col)
    parts["Camera_Body_Core"] = body_core
    parts["Camera_Bottom_Plate"] = bottom_plate
    parts["Camera_Top_Plate"] = build_top_plate_with_windows(mats, rig, col)
    parts["Camera_Viewfinder_Glass"] = build_viewfinder_glass_assembly(mats, rig, col)
    parts["Camera_Rear_Door"] = build_rear_door_with_asa_dial(mats, rig, col)
    parts["Camera_Shutter_Dial"] = build_shutter_speed_dial(mats, rig, col)
    parts["Camera_Film_Advance_Lever"] = build_film_advance_lever(mats, rig, col)
    parts["Camera_Rewind_Crank"] = build_rewind_crank(mats, rig, col)
    parts["Camera_Accessory_Shoe"] = build_accessory_shoe(mats, rig, col)
    parts["Camera_Strap_Lug_Left"] = build_strap_lug("Camera_Strap_Lug_Left", -1.0, mats, rig, col)
    parts["Camera_Strap_Lug_Right"] = build_strap_lug("Camera_Strap_Lug_Right", 1.0, mats, rig, col)
    parts["Camera_Self_Timer_Lever"] = build_self_timer_lever(mats, rig, col)

    lens_parts, aperture_blades = build_lens_assemblies(mats, rig, col)
    parts.update(lens_parts)
    return rig, parts, aperture_blades


# =============================================================================
# DESK VIGNETTE & STATIC PROPS BUILDER
# =============================================================================

def build_walnut_desk_and_pad(mats, col):
    # Dark walnut tabletop (top surface at Z = 0.000)
    bm_desk = bmesh.new()
    bmesh.ops.create_cube(
        bm_desk, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 0.22, -0.018))) @ Matrix.Diagonal((1.80, 1.20, 0.036, 1.0)),
    )
    bmesh.ops.bevel(bm_desk, geom=list(bm_desk.edges), offset=0.0035, segments=3, affect="EDGES", clamp_overlap=True)
    create_mesh_object(
        "Desk_Walnut_Surface",
        bm_desk,
        materials=[mats["walnut"]],
        smooth=True,
        collection=col,
    )

    # Round stitched leather camera pad centered at (0, 0, 0), top surface at Z = 0.0050
    bm_pad = bmesh.new()
    pad_r = 0.092
    pad_h = 0.0050
    segs = 80
    # Revolved profile around Z (built via Y-lathe rotated to Z)
    prof_rz = [
        (0.001, 0.0000),
        (pad_r - 0.0014, 0.0000),
        (pad_r, 0.0014),
        (pad_r, pad_h - 0.0015),
        (pad_r - 0.0016, pad_h),
        (pad_r - 0.0055, pad_h),
        (pad_r - 0.0064, pad_h - 0.00045),  # embossed stitch channel groove
        (pad_r - 0.0074, pad_h),
        (0.001, pad_h),
    ]
    rings = []
    for s in range(segs):
        a = (2.0 * math.pi * s) / segs
        ca, sa = math.cos(a), math.sin(a)
        rings.append([bm_pad.verts.new((r * ca, r * sa, z)) for (r, z) in prof_rz])
    m = len(prof_rz)
    for s in range(segs):
        r0, r1 = rings[s], rings[(s + 1) % segs]
        for j in range(m - 1):
            f = bm_pad.faces.new((r0[j], r0[j + 1], r1[j + 1], r1[j]))
            f.material_index = 0
            f.smooth = True

    # Real 3D cream waxed-linen saddle stitching around the leather pad perimeter groove
    n_stitches = 56
    r_st = pad_r - 0.0064
    for i in range(n_stitches):
        a = (2.0 * math.pi * i) / n_stitches
        bm_st = bmesh.new()
        bmesh.ops.create_cube(
            bm_st, size=1.0,
            matrix=Matrix.Translation(Vector((r_st * math.cos(a), r_st * math.sin(a), pad_h - 0.00010)))
            @ Matrix.Rotation(a + math.pi * 0.5 + math.radians(10.0), 4, "Z")
            @ Matrix.Diagonal((0.0054, 0.00085, 0.00065, 1.0)),
        )
        bmesh.ops.bevel(bm_st, geom=list(bm_st.edges), offset=0.00022, segments=2, affect="EDGES", clamp_overlap=True)
        append_bm(bm_pad, bm_st, mat_index=1)

    create_mesh_object(
        "Desk_Leather_Pad",
        bm_pad,
        materials=[mats["leather_pad"], mats["stitch"]],
        smooth=True,
        collection=col,
    )


def build_leather_camera_case(mats, col):
    """Static prop: vintage cognac stitched leather ever-ready rangefinder case near right-back edge."""
    bm = bmesh.new()

    # Main stadium case body (slightly larger than camera: 152mm wide x 48mm deep x 84mm tall)
    bm_body = build_stadium_prism_bm(
        half_straight_x=0.0520, radius=0.0240, z_bottom=0.000, z_top=0.0840,
        semi_segs=16, top_bevel=0.0055, bot_bevel=0.0045,
    )
    append_bm(bm, bm_body, mat_index=0)

    # Molded front leather lens snout (iconic bulging nose of a 1960s rangefinder case!)
    bm_snout = bmesh.new()
    bmesh.ops.create_cone(
        bm_snout, cap_ends=True, segments=36, radius1=0.0320, radius2=0.0275, depth=0.0540,
        matrix=Matrix.Translation(Vector((0.0, -0.0360, 0.0390)))
        @ Matrix.Rotation(math.pi * 0.5, 4, "X"),
    )
    bmesh.ops.bevel(bm_snout, geom=list(bm_snout.edges), offset=0.0042, segments=3, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_snout, mat_index=0)

    # Lid flap seam lip wrapping over top and front
    bm_flap = build_stadium_prism_bm(
        half_straight_x=0.0525, radius=0.0252, z_bottom=0.0540, z_top=0.0860,
        semi_segs=16, top_bevel=0.0058, bot_bevel=0.0022,
    )
    append_bm(bm, bm_flap, mat_index=0)

    # Brass snap closure stud & leather keeper tab on front snout top
    bm_tab = bmesh.new()
    bmesh.ops.create_cube(
        bm_tab, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, -0.0625, 0.0540)))
        @ Matrix.Rotation(math.radians(16.0), 4, "X")
        @ Matrix.Diagonal((0.0180, 0.0035, 0.0260, 1.0)),
    )
    bmesh.ops.bevel(bm_tab, geom=list(bm_tab.edges), offset=0.0010, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_tab, mat_index=0)

    bm_snap = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_snap, u_segments=20, v_segments=12, radius=0.0042,
        matrix=Matrix.Translation(Vector((0.0, -0.0645, 0.0500))) @ Matrix.Diagonal((1.0, 0.45, 1.0, 1.0)),
    )
    append_bm(bm, bm_snap, mat_index=2)

    # Chrome side strap D-rings on the case
    for sx in (-1.0, 1.0):
        bm_dr = bmesh.new()
        bmesh.ops.create_cone(
            bm_dr, cap_ends=True, segments=20, radius1=0.0050, radius2=0.0045, depth=0.0040,
            matrix=Matrix.Translation(Vector((sx * 0.0765, 0.0, 0.0620)))
            @ Matrix.Rotation(math.pi * 0.5, 4, "Y"),
        )
        append_bm(bm, bm_dr, mat_index=3)

    # Real 3D cream saddle stitching along the front lid edge AND circular lens snout seam!
    for i in range(18):
        x_s = -0.048 + (0.096 * i) / 17.0
        bm_st = bmesh.new()
        bmesh.ops.create_cube(
            bm_st, size=1.0,
            matrix=Matrix.Translation(Vector((x_s, -0.0253, 0.0568)))
            @ Matrix.Diagonal((0.0036, 0.0009, 0.0008, 1.0)),
        )
        append_bm(bm, bm_st, mat_index=1)

    for i in range(28):
        a = (2.0 * math.pi * i) / 28
        rs = 0.0256
        bm_st = bmesh.new()
        bmesh.ops.create_cube(
            bm_st, size=1.0,
            matrix=Matrix.Translation(Vector((rs * math.sin(a), -0.0628, 0.0390 + rs * math.cos(a))))
            @ Matrix.Rotation(a, 4, "Y")
            @ Matrix.Diagonal((0.0034, 0.0009, 0.0008, 1.0)),
        )
        append_bm(bm, bm_st, mat_index=1)

    # Side perimeter stitching along left front curve (most visible to render camera!)
    for i in range(12):
        a = math.radians(105.0 + i * 14.0)
        sx = -0.0520 + 0.0254 * math.cos(a)
        sy = 0.0254 * math.sin(a)
        bm_st = bmesh.new()
        bmesh.ops.create_cube(
            bm_st, size=1.0,
            matrix=Matrix.Translation(Vector((sx, sy, 0.0568)))
            @ Matrix.Rotation(a + math.pi * 0.5, 4, "Z")
            @ Matrix.Diagonal((0.0034, 0.0009, 0.0008, 1.0)),
        )
        append_bm(bm, bm_st, mat_index=1)

    create_mesh_object(
        "Prop_Leather_Case",
        bm,
        materials=[mats["leather_case"], mats["stitch"], mats["brass"], mats["polished_chrome"]],
        smooth=True,
        location=(0.158, 0.072, 0.0),
        rotation=(0.0, 0.0, math.radians(-32.0)),
        collection=col,
    )


def build_film_canister(name, label_mat, mats, location, rotation, with_film_leader, col):
    """Authentic 35mm 135-format metal film cassette with crimped caps, spool core, and optional perforated leader."""
    bm = bmesh.new()
    r = 0.0124
    h = 0.0468

    # Main cylindrical labeled shell
    bm_cyl = bmesh.new()
    bmesh.ops.create_cone(
        bm_cyl, cap_ends=True, segments=48, radius1=r, radius2=r, depth=h - 0.0040,
        matrix=Matrix.Translation(Vector((0.0, 0.0, h * 0.5))),
    )
    append_bm(bm, bm_cyl, mat_index=0)

    # Crimped black enameled metal top and bottom end-caps with rolled edges
    for z_cap in (0.0016, h - 0.0016):
        bm_cap = bmesh.new()
        bmesh.ops.create_cone(
            bm_cap, cap_ends=True, segments=48, radius1=r + 0.00055, radius2=r + 0.00055, depth=0.0032,
            matrix=Matrix.Translation(Vector((0.0, 0.0, z_cap))),
        )
        bmesh.ops.bevel(bm_cap, geom=list(bm_cap.edges), offset=0.0006, segments=2, affect="EDGES", clamp_overlap=True)
        append_bm(bm, bm_cap, mat_index=1)

    # Protruding felt-lined film exit lip along +X
    bm_lip = bmesh.new()
    bmesh.ops.create_cube(
        bm_lip, size=1.0,
        matrix=Matrix.Translation(Vector((r + 0.0014, 0.0, h * 0.5)))
        @ Matrix.Diagonal((0.0042, 0.0040, h - 0.0020, 1.0)),
    )
    bmesh.ops.bevel(bm_lip, geom=list(bm_lip.edges), offset=0.0006, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_lip, mat_index=1)

    # Protruding top central plastic/metal drive spool nub
    bm_sp = bmesh.new()
    bmesh.ops.create_cone(
        bm_sp, cap_ends=True, segments=32, radius1=0.0058, radius2=0.0054, depth=0.0085,
        matrix=Matrix.Translation(Vector((0.0, 0.0, h + 0.0040))),
    )
    bmesh.ops.bevel(bm_sp, geom=list(bm_sp.edges), offset=0.0005, segments=2, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_sp, mat_index=1)

    # Recessed silver-chrome inner drive cross inside top spool
    bm_cr = bmesh.new()
    bmesh.ops.create_cube(
        bm_cr, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 0.0, h + 0.0080))) @ Matrix.Diagonal((0.0068, 0.0014, 0.0009, 1.0)),
    )
    append_bm(bm, bm_cr, mat_index=2)

    # Optional gracefully curling 35mm perforated film tongue emerging from the light-trap slot
    if with_film_leader:
        bm_film = bmesh.new()
        steps_u = 18
        # Vertical rows across the 35mm film height (0.0055..0.0405 = 35mm), with perforation bands!
        z_rows = [0.0055, 0.0074, 0.0102, 0.0358, 0.0386, 0.0405]
        # Curve outward along +X and sweep gently toward -Y
        grid = []
        for i in range(steps_u + 1):
            u = i / steps_u
            # Taper the classic tongue cut on the last 35% of the leader
            s = u * 0.046
            x_c = r + 0.0028 + s * math.cos(0.45 * u)
            y_c = -0.011 * (u ** 1.7)
            row_verts = []
            for rj, zr in enumerate(z_rows):
                z_val = zr
                if u > 0.65 and rj >= 3:
                    # Classic diagonal 35mm leader trim notch
                    cut = (u - 0.65) / 0.35
                    z_val = zr - 0.014 * cut
                row_verts.append(bm_film.verts.new((x_c, y_c, z_val)))
            grid.append(row_verts)

        for i in range(steps_u):
            for rj in range(len(z_rows) - 1):
                # Punch real rectangular sprocket holes on every other column in perforation rows 1 and 3
                if rj in (1, 3) and (i % 2 == 1) and not (rj == 3 and i > 11):
                    continue
                bm_film.faces.new((grid[i][rj], grid[i + 1][rj], grid[i + 1][rj + 1], grid[i][rj + 1]))

        # Give thin celluloid physical thickness (0.16 mm)
        bmesh.ops.solidify(bm_film, geom=list(bm_film.faces), thickness=0.00018)
        append_bm(bm, bm_film, mat_index=3)

    create_mesh_object(
        name,
        bm,
        materials=[label_mat, mats["black_anodized"], mats["satin_chrome"], mats["film_strip"]],
        smooth=True,
        location=location,
        rotation=rotation,
        collection=col,
    )


def build_lens_cap(mats, col):
    """Static prop: detached 1960s satin-black aluminum slip-on lens cap resting in lower-right foreground."""
    bm = bmesh.new()
    # Outer knurled rim
    bm_kn = build_knurled_dial_skirt_bm(
        r_valley=0.0242, r_peak=0.0248, z_start=0.0002, z_end=0.0082, teeth=64, bevel_z=0.0005, mat_index=0
    )
    append_bm(bm, bm_kn, mat_index=0)

    # Stepped recessed top face
    bm_top = bmesh.new()
    bmesh.ops.create_cone(
        bm_top, cap_ends=True, segments=56, radius1=0.0238, radius2=0.0226, depth=0.0014,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.0086))),
    )
    append_bm(bm, bm_top, mat_index=0)

    # Crisp chrome decorative ring & embossed "V" classic badge on lens cap center
    bm_ring = bmesh.new()
    segs = 48
    r0, r1 = 0.0176, 0.0184
    z_r = 0.00935
    v_in = [bm_ring.verts.new((r0 * math.cos(2 * math.pi * i / segs), r0 * math.sin(2 * math.pi * i / segs), z_r)) for i in range(segs)]
    v_out = [bm_ring.verts.new((r1 * math.cos(2 * math.pi * i / segs), r1 * math.sin(2 * math.pi * i / segs), z_r)) for i in range(segs)]
    for i in range(segs):
        inext = (i + 1) % segs
        bm_ring.faces.new((v_in[i], v_out[i], v_out[inext], v_in[inext]))
    bmesh.ops.solidify(bm_ring, geom=list(bm_ring.faces), thickness=0.00025)
    append_bm(bm, bm_ring, mat_index=1)

    bm_txt = font_to_bmesh("VERITAS", size=0.0046, extrude=0.00018, space_char=1.18, resolution=4)
    append_bm(bm, bm_txt, mat_index=1, xform=Matrix.Translation(Vector((0.0, 0.0, 0.0094))))

    create_mesh_object(
        "Prop_Lens_Cap",
        bm,
        materials=[mats["black_anodized"], mats["satin_chrome"]],
        smooth=True,
        location=(0.114, -0.056, 0.0),
        rotation=(0.0, 0.0, math.radians(-18.0)),
        collection=col,
    )


def build_vintage_desk_lamp(mats, col):
    """Static prop: small 1960s brass & dark-enamel desk lamp on upper-left edge with warm glowing shade & bulb."""
    lamp_root = make_empty("Prop_Desk_Lamp", location=(-0.185, 0.135, 0.0), collection=col)

    bm = bmesh.new()
    # Weighted stepped antique-brass base sitting flat on desk (Z = 0.0)
    bm_base = bmesh.new()
    bmesh.ops.create_cone(
        bm_base, cap_ends=True, segments=48, radius1=0.054, radius2=0.048, depth=0.012,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.006))),
    )
    bmesh.ops.bevel(bm_base, geom=list(bm_base.edges), offset=0.0022, segments=3, affect="EDGES", clamp_overlap=True)
    append_bm(bm, bm_base, mat_index=0)

    # Brass toggle switch button on lamp base
    bm_sw = bmesh.new()
    bmesh.ops.create_cone(
        bm_sw, cap_ends=True, segments=20, radius1=0.0045, radius2=0.0038, depth=0.0060,
        matrix=Matrix.Translation(Vector((0.022, -0.020, 0.013))),
    )
    append_bm(bm, bm_sw, mat_index=1)

    # Graceful curved slender brass gooseneck arm arching forward-right toward the camera
    arm_ctrl = [
        Vector((0.0, 0.0, 0.010)),
        Vector((-0.012, 0.012, 0.075)),
        Vector((-0.010, 0.008, 0.145)),
        Vector((0.012, -0.015, 0.195)),
        Vector((0.036, -0.036, 0.198)),
        Vector((0.048, -0.046, 0.184)),
    ]
    # Catmull/Bezier-like subdivided smooth tube along arm_ctrl
    tube_pts = []
    n_sub = 24
    for i in range(n_sub + 1):
        t = i / n_sub
        # Evaluate smooth De Casteljau Bezier curve
        pts = list(arm_ctrl)
        while len(pts) > 1:
            pts = [pts[j].lerp(pts[j + 1], t) for j in range(len(pts) - 1)]
        tube_pts.append(pts[0])

    bm_arm = bmesh.new()
    r_tube = 0.0042
    t_segs = 16
    t_rings = []
    for i, p in enumerate(tube_pts):
        if i < len(tube_pts) - 1:
            tang = (tube_pts[i + 1] - p).normalized()
        else:
            tang = (p - tube_pts[i - 1]).normalized()
        up_ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.8 else Vector((0.0, 1.0, 0.0))
        b1 = tang.cross(up_ref).normalized()
        b2 = tang.cross(b1).normalized()
        ring = []
        for s in range(t_segs):
            a = (2.0 * math.pi * s) / t_segs
            ring.append(bm_arm.verts.new(p + (b1 * math.cos(a) + b2 * math.sin(a)) * r_tube))
        t_rings.append(ring)
    for i in range(len(t_rings) - 1):
        for s in range(t_segs):
            sn = (s + 1) % t_segs
            bm_arm.faces.new((t_rings[i][s], t_rings[i][sn], t_rings[i + 1][sn], t_rings[i + 1][s]))
    append_bm(bm, bm_arm, mat_index=1)

    # Aimed hemispherical vintage lamp shade positioned at the tip of the brass arm
    shade_pos = Vector((0.048, -0.046, 0.184))
    aim_dir = (Vector((0.185, -0.145, 0.045)) - shade_pos).normalized()  # toward camera hero in lamp local space
    shade_rot = aim_dir.to_track_quat("-Z", "Y").to_matrix().to_4x4()
    shade_xf = Matrix.Translation(shade_pos) @ shade_rot

    # Brass ventilated top cap of shade
    bm_scap = bmesh.new()
    bmesh.ops.create_cone(
        bm_scap, cap_ends=True, segments=32, radius1=0.017, radius2=0.012, depth=0.016,
        matrix=Matrix.Translation(Vector((0.0, 0.0, 0.006))),
    )
    append_bm(bm, bm_scap, mat_index=1, xform=shade_xf)

    # Outer spun dark-enamel dome & warm glowing gold inner reflector shell
    bm_sh = bmesh.new()
    s_segs = 44
    prof_out = [
        (0.016, 0.000),
        (0.032, -0.007),
        (0.048, -0.022),
        (0.058, -0.042),
        (0.062, -0.060),
    ]
    prof_in = [
        (0.060, -0.060),
        (0.056, -0.042),
        (0.046, -0.023),
        (0.030, -0.009),
        (0.015, -0.002),
    ]
    rings_o = []
    rings_i = []
    for s in range(s_segs):
        a = (2.0 * math.pi * s) / s_segs
        ca, sa = math.cos(a), math.sin(a)
        rings_o.append([bm_sh.verts.new((r * ca, r * sa, z)) for (r, z) in prof_out])
        rings_i.append([bm_sh.verts.new((r * ca, r * sa, z)) for (r, z) in prof_in])

    for s in range(s_segs):
        sn = (s + 1) % s_segs
        for j in range(len(prof_out) - 1):
            f = bm_sh.faces.new((rings_o[s][j], rings_o[sn][j], rings_o[sn][j + 1], rings_o[s][j + 1]))
            f.material_index = 0
            f.smooth = True
        for j in range(len(prof_in) - 1):
            f = bm_sh.faces.new((rings_i[s][j], rings_i[sn][j], rings_i[sn][j + 1], rings_i[s][j + 1]))
            f.material_index = 2
            f.smooth = True
        # Rolled brass rim connecting outer and inner shade lips
        f_rim = bm_sh.faces.new((rings_o[s][-1], rings_o[sn][-1], rings_i[sn][0], rings_i[s][0]))
        f_rim.material_index = 1
        f_rim.smooth = True
    bmesh.ops.transform(bm_sh, matrix=shade_xf, verts=bm_sh.verts)
    # Merge directly preserving material indices (0=enamel, 1=brass, 2=gold_inner)
    vmap = {v: bm.verts.new(v.co) for v in bm_sh.verts}
    for f in bm_sh.faces:
        try:
            nf = bm.faces.new([vmap[v] for v in f.verts])
            nf.material_index = f.material_index
            nf.smooth = f.smooth
        except ValueError:
            pass
    bm_sh.free()

    # Warm glowing tungsten Edison bulb nestled inside the shade
    bm_bulb = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_bulb, u_segments=24, v_segments=16, radius=0.017,
        matrix=Matrix.Translation(Vector((0.0, 0.0, -0.036))) @ Matrix.Diagonal((1.0, 1.0, 1.25, 1.0)),
    )
    append_bm(bm, bm_bulb, mat_index=3, xform=shade_xf)

    create_mesh_object(
        "Prop_Desk_Lamp_Body",
        bm,
        materials=[mats["lamp_enamel"], mats["brass"], mats["lamp_gold_inner"], mats["lamp_bulb"]],
        smooth=True,
        parent=lamp_root,
        collection=col,
    )

    # World position of the bulb mouth for placing the matching warm spot light
    bulb_world = lamp_root.location + (shade_xf @ Vector((0.0, 0.0, -0.056)))
    return bulb_world


def build_background_and_bokeh(mats):
    """Dark far backdrop wall + 22 out-of-focus warm bokeh light orbs (camera-visible only, zero glossy clutter)."""
    col = get_or_create_collection("Backdrop_Bokeh")

    # Dark moody far wall at y = +1.75 m
    bm_wall = bmesh.new()
    bmesh.ops.create_cube(
        bm_wall, size=1.0,
        matrix=Matrix.Translation(Vector((0.0, 1.75, 0.45))) @ Matrix.Diagonal((4.2, 0.05, 2.2, 1.0)),
    )
    create_mesh_object("Backdrop_Dark_Wall", bm_wall, materials=[mats["backdrop"]], smooth=False, collection=col)

    # Curated warm bokeh fairy-light constellation far behind desk (y = 1.15 .. 1.62 m)
    # Produces lush ~65-80px circular warm bokeh discs under 50mm f/4.5 shallow DoF!
    bokeh_specs = [
        # (x, y, z, radius, rgba, strength)
        (-0.52, 1.38, 0.34, 0.016, (1.00, 0.62, 0.22, 1.0), 28.0),
        (-0.44, 1.52, 0.22, 0.013, (1.00, 0.76, 0.42, 1.0), 22.0),
        (-0.36, 1.26, 0.14, 0.011, (0.98, 0.50, 0.14, 1.0), 18.0),
        (-0.31, 1.48, 0.39, 0.018, (1.00, 0.72, 0.36, 1.0), 24.0),
        (-0.24, 1.58, 0.27, 0.010, (1.00, 0.84, 0.58, 1.0), 16.0),
        (-0.18, 1.44, 0.42, 0.014, (1.00, 0.58, 0.18, 1.0), 20.0),
        (-0.12, 1.56, 0.18, 0.012, (0.96, 0.52, 0.16, 1.0), 15.0),
        (-0.04, 1.60, 0.36, 0.015, (1.00, 0.78, 0.46, 1.0), 17.0),
        (0.06, 1.55, 0.44, 0.013, (1.00, 0.66, 0.26, 1.0), 20.0),
        (0.14, 1.48, 0.32, 0.016, (1.00, 0.72, 0.35, 1.0), 22.0),
        (0.21, 1.32, 0.21, 0.012, (1.00, 0.54, 0.16, 1.0), 18.0),
        (0.27, 1.52, 0.40, 0.019, (1.00, 0.80, 0.48, 1.0), 26.0),
        (0.34, 1.38, 0.15, 0.014, (0.98, 0.60, 0.20, 1.0), 24.0),
        (0.39, 1.58, 0.29, 0.015, (1.00, 0.68, 0.28, 1.0), 30.0),
        (0.46, 1.28, 0.36, 0.017, (1.00, 0.75, 0.40, 1.0), 28.0),
        (0.53, 1.46, 0.20, 0.013, (0.98, 0.48, 0.12, 1.0), 22.0),
        (0.58, 1.54, 0.33, 0.016, (1.00, 0.84, 0.56, 1.0), 25.0),
        (-0.56, 1.48, 0.15, 0.014, (1.00, 0.64, 0.24, 1.0), 20.0),
        (-0.41, 1.34, 0.29, 0.011, (1.00, 0.82, 0.52, 1.0), 19.0),
        (0.10, 1.42, 0.12, 0.010, (0.95, 0.54, 0.16, 1.0), 14.0),
        (0.48, 1.60, 0.43, 0.014, (1.00, 0.68, 0.30, 1.0), 21.0),
        (-0.22, 1.30, 0.09, 0.011, (1.00, 0.58, 0.20, 1.0), 16.0),
    ]

    for idx, (bx, by, bz, br, col_rgba, strength) in enumerate(bokeh_specs, start=1):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=br)
        mat = make_bokeh_material(f"Mat_Bokeh_{idx:02d}", col_rgba, strength=strength)
        orb = create_mesh_object(
            f"Bokeh_Orb_{idx:02d}",
            bm,
            materials=[mat],
            smooth=True,
            location=(bx, by, bz),
            collection=col,
        )
        # Keep bokeh purely optical in camera rays without cluttering chrome reflections or shadows
        orb.visible_diffuse = False
        orb.visible_glossy = False
        orb.visible_shadow = False
        orb.visible_volume_scatter = False


def build_desk_vignette(mats):
    col = get_or_create_collection("Desk_Vignette")
    build_walnut_desk_and_pad(mats, col)
    build_leather_camera_case(mats, col)

    # Two 35mm film canisters near left edge (one upright with curling film leader, one lying on its side)
    build_film_canister(
        "Prop_Film_Canister_1",
        mats["canister_yellow"],
        mats,
        location=(-0.126, 0.036, 0.0),
        rotation=(0.0, 0.0, math.radians(-18.0)),
        with_film_leader=True,
        col=col,
    )
    build_film_canister(
        "Prop_Film_Canister_2",
        mats["canister_red"],
        mats,
        location=(-0.156, -0.028, 0.0129),
        rotation=(math.pi * 0.5, 0.0, math.radians(52.0)),
        with_film_leader=False,
        col=col,
    )

    build_lens_cap(mats, col)
    bulb_world = build_vintage_desk_lamp(mats, col)
    build_background_and_bokeh(mats)
    return bulb_world


# =============================================================================
# STUDIO LIGHTING, EMISSIVE SOFTBOXES & FIXED 50MM RENDER CAMERA
# =============================================================================

def aim_object_at(obj, target_vec):
    direction = Vector(target_vec) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_light(name, light_type, location, target, color, energy, col, **kwargs):
    ldata = bpy.data.lights.new(name=name, type=light_type)
    ldata.color = color
    ldata.energy = energy
    for k, v in kwargs.items():
        if hasattr(ldata, k):
            setattr(ldata, k, v)
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    lobj.location = location
    aim_object_at(lobj, target)
    link_obj(lobj, col)
    lobj.visible_camera = False
    return lobj


def add_softbox_panel(name, location, target, size_x, size_y, color_rgba, glossy_str, diffuse_str, col):
    bm = bmesh.new()
    v0 = bm.verts.new((-size_x * 0.5, -size_y * 0.5, 0.0))
    v1 = bm.verts.new((size_x * 0.5, -size_y * 0.5, 0.0))
    v2 = bm.verts.new((size_x * 0.5, size_y * 0.5, 0.0))
    v3 = bm.verts.new((-size_x * 0.5, size_y * 0.5, 0.0))
    bm.faces.new((v0, v1, v2, v3))

    mat = make_softbox_material(name + "_Mat", color_rgba, glossy_strength=glossy_str, diffuse_strength=diffuse_str)
    panel = create_mesh_object(name, bm, materials=[mat], smooth=False, location=location, collection=col)
    # Orient local -Z toward target (plane emits symmetrically on both sides)
    aim_object_at(panel, target)
    panel.visible_camera = False
    panel.visible_shadow = False
    panel.visible_volume_scatter = False
    return panel


def build_lighting_and_camera(lamp_bulb_world):
    scene = bpy.context.scene

    # Dark World — NO environment texture (all light & reflections come from studio fixtures + softboxes)
    world = bpy.data.worlds.new("Studio_Dark_World")
    scene.world = world
    w_nt = ensure_node_tree(world)
    w_nt.nodes.clear()
    w_out = w_nt.nodes.new("ShaderNodeOutputWorld")
    w_bg = w_nt.nodes.new("ShaderNodeBackground")
    w_bg.inputs["Color"].default_value = (0.005, 0.005, 0.007, 1.0)
    w_bg.inputs["Strength"].default_value = 0.15
    w_nt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    lcol = get_or_create_collection("Studio_Lighting")
    hero_target = Vector((0.0, -0.012, 0.052))

    # 1. Warm Desk Lamp Practical Spot (emanating directly from inside the glowing brass shade!)
    add_light(
        "Light_Warm_Lamp_Spot",
        "SPOT",
        location=lamp_bulb_world,
        target=(0.010, -0.015, 0.032),
        color=(1.0, 0.72, 0.36),
        energy=18.0,
        col=lcol,
        spot_size=math.radians(82.0),
        spot_blend=0.58,
        shadow_soft_size=0.032,
    )

    # 2. Warm Sculpting Key Area Light (motivated by lamp side, upper front-left -> illuminates lens, leatherette, dials)
    add_light(
        "Light_Warm_Lamp_Key",
        "AREA",
        location=(-0.32, -0.22, 0.26),
        target=hero_target,
        color=(1.0, 0.84, 0.64),
        energy=28.0,
        col=lcol,
        shape="RECTANGLE",
        size=0.26,
        size_y=0.22,
        spread=math.radians(95.0),
    )

    # 3. Cool Rim Light on the Chrome (right-back -> crisp cool steel-blue rim along chrome shoulders & bevels)
    add_light(
        "Light_Cool_Chrome_Rim",
        "AREA",
        location=(0.35, 0.24, 0.23),
        target=(0.0, 0.0, 0.056),
        color=(0.60, 0.82, 1.0),
        energy=44.0,
        col=lcol,
        shape="RECTANGLE",
        size=0.22,
        size_y=0.38,
        spread=math.radians(88.0),
    )

    # 4. Secondary Cool Top-Back Kicker (pops top chrome plate bevel, shutter dial knurling, advance lever)
    add_light(
        "Light_Cool_Top_Kicker",
        "AREA",
        location=(0.08, 0.32, 0.34),
        target=(0.0, 0.0, 0.072),
        color=(0.72, 0.88, 1.0),
        energy=16.0,
        col=lcol,
        shape="RECTANGLE",
        size=0.34,
        size_y=0.14,
        spread=math.radians(90.0),
    )

    # 5. Subtle Front Optical Catchlight (lights the 8-blade iris cleanly inside the lens barrel without flattening contrast)
    add_light(
        "Light_Front_Aperture_Fill",
        "AREA",
        location=(0.11, -0.45, 0.11),
        target=(0.0, -0.045, 0.040),
        color=(1.0, 0.96, 0.91),
        energy=7.5,
        col=lcol,
        shape="DISK",
        size=0.18,
        spread=math.radians(85.0),
    )

    # 6. Five Strategic Emissive Softbox Reflection Panels (give the chrome rich, graduated studio highlights!)
    # Overhead hero scrim -> sweeps creamy white highlight band across chrome top plate & upper lens barrel
    add_softbox_panel(
        "Softbox_Overhead_Hero",
        location=(0.0, -0.07, 0.42),
        target=(0.0, -0.01, 0.06),
        size_x=0.62,
        size_y=0.32,
        color_rgba=(1.0, 0.95, 0.88, 1.0),
        glossy_str=11.0,
        diffuse_str=0.55,
        col=lcol,
    )
    # Left warm vertical stripbox -> reflects down left rounded chrome curve & shutter dial knurling
    add_softbox_panel(
        "Softbox_Left_Warm_Strip",
        location=(-0.44, -0.16, 0.16),
        target=(0.0, -0.01, 0.05),
        size_x=0.22,
        size_y=0.42,
        color_rgba=(1.0, 0.86, 0.68, 1.0),
        glossy_str=9.5,
        diffuse_str=0.45,
        col=lcol,
    )
    # Right cool vertical stripbox -> creates ice-blue chrome reflection streak on right curve & viewfinder bezel
    add_softbox_panel(
        "Softbox_Right_Cool_Strip",
        location=(0.44, -0.06, 0.18),
        target=(0.0, -0.01, 0.05),
        size_x=0.20,
        size_y=0.44,
        color_rgba=(0.74, 0.90, 1.0, 1.0),
        glossy_str=10.5,
        diffuse_str=0.35,
        col=lcol,
    )
    # Front broad horizon bounce card behind render camera -> ensures flat front chrome never reflects black void
    add_softbox_panel(
        "Softbox_Front_Bounce_Card",
        location=(0.0, -0.68, 0.21),
        target=(0.0, 0.0, 0.055),
        size_x=0.84,
        size_y=0.30,
        color_rgba=(0.96, 0.94, 0.91, 1.0),
        glossy_str=3.6,
        diffuse_str=0.25,
        col=lcol,
    )
    # Low warm rim strip -> catches lower chrome baseplate bevel & underside of knurled lens barrel
    add_softbox_panel(
        "Softbox_Low_Warm_Strip",
        location=(-0.05, -0.36, 0.025),
        target=(0.0, -0.01, 0.028),
        size_x=0.46,
        size_y=0.065,
        color_rgba=(1.0, 0.82, 0.60, 1.0),
        glossy_str=4.0,
        diffuse_str=0.15,
        col=lcol,
    )

    # Fixed 50mm Hero Render Camera with Shallow Depth of Field
    # Distance = 0.382 m, pitch = 12.5 deg: camera fills ~68-70% of 1080p frame from Frame 1,
    # AND all 18 exploded parts stay cleanly framed with generous margins at Frame 240!
    cam_col = get_or_create_collection("Render_Camera")
    cam_data = bpy.data.cameras.new("Hero_50mm_Camera")
    cam_data.lens = 50.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.01
    cam_data.clip_end = 20.0

    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 0.365
    cam_data.dof.aperture_fstop = 4.5
    cam_data.dof.aperture_blades = 7
    cam_data.dof.aperture_ratio = 1.0

    cam_obj = bpy.data.objects.new("Hero_50mm_Camera", cam_data)
    target = Vector((0.0, -0.014, 0.056))
    dist = 0.382
    pitch = math.radians(12.5)
    cam_obj.location = Vector((
        0.0,
        target.y - dist * math.cos(pitch),
        target.z + dist * math.sin(pitch),
    ))
    aim_object_at(cam_obj, target)
    link_obj(cam_obj, cam_col)
    scene.camera = cam_obj
    return cam_obj


# =============================================================================
# ANIMATION CHOREOGRAPHY (240 FRAMES @ 24 FPS)
#   1-120:   Exact 180-deg rotation on the round leather pad (rear-3/4 -> front-3/4 hero)
#   120-180: 8-blade aperture smoothly closes f/2 -> f/16 (synced with aperture ring!)
#   180-240: 18 named parts lift & slide apart along their assembly axes and hold (224-240)
# =============================================================================

def animate_scene(rig, parts, aperture_blades):
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 240
    scene.render.fps = 24

    # 1. Camera_Rig: 180-deg Z-rotation (Frames 1 -> 120), hold (120 -> 240);
    #    Gentle +13mm vertical lift above the leather pad during exploded view (Frames 180 -> 222) so bottom plate clears pad!
    rot_start = math.radians(-165.0)
    rot_front = math.radians(15.0)  # +15 deg front-3/4 hero: exact 180.0 deg rotation, 100% unobstructed iris view!

    rig.rotation_euler = (0.0, 0.0, rot_start)
    rig.location = (0.0, 0.0, 0.0050)
    rig.keyframe_insert(data_path="rotation_euler", index=2, frame=1)
    rig.keyframe_insert(data_path="location", index=2, frame=1)

    rig.rotation_euler = (0.0, 0.0, rot_front)
    rig.keyframe_insert(data_path="rotation_euler", index=2, frame=120)

    rig.keyframe_insert(data_path="rotation_euler", index=2, frame=180)
    rig.location = (0.0, 0.0, 0.0050)
    rig.keyframe_insert(data_path="location", index=2, frame=180)

    rig.location = (0.0, 0.0, 0.0180)  # +13mm hover above pad
    rig.keyframe_insert(data_path="location", index=2, frame=222)

    rig.rotation_euler = (0.0, 0.0, rot_front)
    rig.location = (0.0, 0.0, 0.0180)
    rig.keyframe_insert(data_path="rotation_euler", index=2, frame=240)
    rig.keyframe_insert(data_path="location", index=2, frame=240)

    # 2. Working 8-Blade Aperture Close f/2 -> f/16 (Frames 120 -> 176, hold 176 -> 240)
    # Exact right-handed Y-rotation: 0.0 deg = f/2 (24.8mm bore), -40.7 deg = f/16 (3.1mm octagonal bore)
    closed_rad = -math.radians(40.7)
    for blade in aperture_blades:
        blade.rotation_euler = (0.0, 0.0, 0.0)
        blade.keyframe_insert(data_path="rotation_euler", index=1, frame=1)
        blade.keyframe_insert(data_path="rotation_euler", index=1, frame=120)

        blade.rotation_euler = (0.0, closed_rad, 0.0)
        blade.keyframe_insert(data_path="rotation_euler", index=1, frame=176)
        blade.keyframe_insert(data_path="rotation_euler", index=1, frame=240)

    # Synchronized Lens_Aperture_Ring rotation from engraved "2" -> "16" (-72 deg around Y)
    ap_ring = parts["Lens_Aperture_Ring"]
    ap_ring.rotation_euler = (0.0, 0.0, 0.0)
    ap_ring.keyframe_insert(data_path="rotation_euler", index=1, frame=1)
    ap_ring.keyframe_insert(data_path="rotation_euler", index=1, frame=120)
    ap_ring.rotation_euler = (0.0, -math.radians(72.0), 0.0)
    ap_ring.keyframe_insert(data_path="rotation_euler", index=1, frame=176)
    ap_ring.keyframe_insert(data_path="rotation_euler", index=1, frame=240)

    # 3. Exploded View (Frames 180 -> 224, then HOLD cleanly through Frame 240)
    # Local offsets (dx, dy, dz) in meters along each component's true mechanical assembly axis,
    # with subtle 0-3 frame choreography stagger for cinematic precision.
    explosion_plan = {
        # name: (Vector(dx, dy, dz), start_frame, end_frame)
        "Camera_Body_Core":          (Vector((0.0, 0.0, 0.0)),         180, 222),
        "Camera_Bottom_Plate":       (Vector((0.0, 0.0, -0.0090)),     180, 222),
        "Camera_Top_Plate":          (Vector((0.0, 0.0, 0.0105)),      180, 222),
        "Camera_Rear_Door":          (Vector((0.0, 0.0240, 0.0)),      181, 223),
        "Camera_Shutter_Dial":       (Vector((0.0, 0.0, 0.0205)),      182, 224),
        "Camera_Film_Advance_Lever": (Vector((0.0, 0.0, 0.0185)),      182, 224),
        "Camera_Rewind_Crank":       (Vector((0.0, 0.0, 0.0195)),      182, 224),
        "Camera_Accessory_Shoe":     (Vector((0.0, 0.0, 0.0190)),      182, 224),
        "Camera_Viewfinder_Glass":   (Vector((0.0, -0.0155, 0.0105)),  181, 223),
        "Camera_Strap_Lug_Left":     (Vector((-0.0145, 0.0, 0.0)),     181, 223),
        "Camera_Strap_Lug_Right":    (Vector((0.0145, 0.0, 0.0)),      181, 223),
        "Camera_Self_Timer_Lever":   (Vector((0.0, -0.0135, 0.0)),     181, 223),
        "Lens_Mount_Flange":         (Vector((0.0, -0.0068, 0.0)),     180, 222),
        "Lens_Inner_Barrel":         (Vector((0.0, -0.0140, 0.0)),     181, 222),
        "Lens_Focus_Ring":           (Vector((0.0, -0.0230, 0.0)),     181, 223),
        "Lens_Aperture_Ring":        (Vector((0.0, -0.0315, 0.0)),     182, 223),
        "Lens_Aperture_Blades":      (Vector((0.0, -0.0415, 0.0)),     182, 224),
        "Lens_Front_Element_Group":  (Vector((0.0, -0.0475, 0.0)),     183, 224),
    }

    for part_name, (delta, f_start, f_end) in explosion_plan.items():
        obj = parts[part_name]
        base_loc = obj.location.copy()
        obj.location = base_loc
        obj.keyframe_insert(data_path="location", frame=1)
        obj.keyframe_insert(data_path="location", frame=f_start)

        exploded_loc = base_loc + delta
        obj.location = exploded_loc
        obj.keyframe_insert(data_path="location", frame=f_end)
        obj.keyframe_insert(data_path="location", frame=240)

    # Apply smooth overshoot-free Bezier ease-in/ease-out across all F-Curves (Blender 5.2 slotted-action safe)
    for obj in bpy.data.objects:
        ad = obj.animation_data
        if not ad or not ad.action:
            continue
        for fc in get_action_fcurves(ad):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"
            fc.update()

    scene.frame_set(1)


# =============================================================================
# CYCLES METAL GPU, OPENIMAGEDENOISE & AGX RENDER CONFIGURATION
# =============================================================================

def configure_render_settings():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"

    # Apple Silicon Metal GPU configuration
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.get_devices()
    metal_enabled = False
    for device in prefs.devices:
        if device.type == "METAL":
            device.use = True
            metal_enabled = True
        else:
            device.use = False
    scene.cycles.device = "GPU" if metal_enabled else "CPU"

    # Adaptive sampling @ 64 samples + OpenImageDenoise
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_input_passes"):
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"

    # Ray bounces & indirect clamp (clean multi-element glass + firefly-free chrome)
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.volume_bounces = 0
    scene.cycles.sample_clamp_indirect = 10.0

    # Resolution & frame rate
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 240

    # PNG Output
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True

    # AgX Color Management
    scene.view_settings.view_transform = "AgX"
    for look_candidate in ("AgX - Medium High Contrast", "AgX - Punchy", "AgX - Base Contrast", "None"):
        try:
            scene.view_settings.look = look_candidate
            break
        except Exception:
            continue
    scene.view_settings.exposure = -1.6
    scene.view_settings.gamma = 1.0


def parse_frame_range(spec):
    if "-" in spec:
        a_str, b_str = spec.split("-", 1)
        return int(a_str), int(b_str)
    val = int(spec)
    return val, val


def execute_outputs(args):
    scene = bpy.context.scene
    default_mode = (not args.test) and (args.frames is None) and (args.blend is None)

    # Save .blend file when requested or in default mode
    blend_target = args.blend if args.blend else ("camera.blend" if default_mode else None)
    if blend_target:
        abs_blend = os.path.abspath(blend_target)
        parent_dir = os.path.dirname(abs_blend)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        # Ensure default animation range & output dir are stored cleanly in the saved .blend
        scene.frame_start = 1
        scene.frame_end = 240
        scene.render.filepath = os.path.join(os.path.abspath("./render"), "")
        bpy.ops.wm.save_as_mainfile(filepath=abs_blend)
        print(f"[scene.py] Saved .blend -> {abs_blend}")

    # Render according to CLI mode
    if args.test:
        out_dir = os.path.abspath("./render_test")
        os.makedirs(out_dir, exist_ok=True)
        for frame in (1, 120, 240):
            scene.frame_set(frame)
            scene.render.filepath = os.path.join(out_dir, f"{frame:04d}.png")
            print(f"[scene.py] Rendering test frame {frame} -> {scene.render.filepath}")
            bpy.ops.render.render(write_still=True)
    elif args.frames is not None:
        f_start, f_end = parse_frame_range(args.frames)
        out_dir = os.path.abspath("./render")
        os.makedirs(out_dir, exist_ok=True)
        scene.frame_start = f_start
        scene.frame_end = f_end
        scene.render.filepath = os.path.join(out_dir, "")
        print(f"[scene.py] Rendering frames {f_start}-{f_end} -> {out_dir}")
        bpy.ops.render.render(animation=True)
    elif default_mode:
        out_dir = os.path.abspath("./render")
        os.makedirs(out_dir, exist_ok=True)
        scene.frame_start = 1
        scene.frame_end = 240
        scene.render.filepath = os.path.join(out_dir, "")
        print(f"[scene.py] Rendering full animation 1-240 -> {out_dir}")
        bpy.ops.render.render(animation=True)


# =============================================================================
# MAIN ENTRY POINT
# =============================================================================

def main():
    args = parse_cli_args()
    clear_scene()

    mats = create_materials()
    rig, parts, aperture_blades = build_rangefinder_camera(mats)
    lamp_bulb_world = build_desk_vignette(mats)
    build_lighting_and_camera(lamp_bulb_world)
    animate_scene(rig, parts, aperture_blades)
    configure_render_settings()

    print(
        f"[scene.py] Built 1960s rangefinder camera with {len(parts)} named assemblies "
        f"and {len(aperture_blades)} animated aperture blades."
    )
    execute_outputs(args)


if __name__ == "__main__":
    main()
