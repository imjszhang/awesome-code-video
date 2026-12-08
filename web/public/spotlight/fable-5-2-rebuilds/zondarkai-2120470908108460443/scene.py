import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

FPS = 24
FRAME_START = 1
FRAME_END = 240


# ---------------------------------------------------------------------------
# Scene, Render & Blender 5.2 Slotted-Action Animation Helpers
# ---------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if scene is None:
        scene = bpy.data.scenes.new("Scene")
        bpy.context.window.scene = scene
    return scene


def make_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def configure_render(scene, render_dir: Path):
    render_dir.mkdir(parents=True, exist_ok=True)
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.frame_step = 1
    scene.render.film_transparent = False
    scene.render.filepath = str(render_dir / "frame_")
    scene.render.use_file_extension = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    scene.cycles.samples = 48
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    if hasattr(scene.cycles, "denoiser"):
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.volume_bounces = 1
    scene.cycles.sample_clamp_indirect = 10.0

    # Safely enable Cycles Metal GPU on macOS with CPU fallback
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        metal_found = False
        for dev in prefs.devices:
            if dev.type == "METAL":
                dev.use = True
                metal_found = True
            else:
                dev.use = False
        scene.cycles.device = "GPU" if metal_found else "CPU"
    except Exception:
        scene.cycles.device = "CPU"

    # AgX color management with safe look fallback
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        scene.view_settings.view_transform = "Filmic"
    for look in ("AgX - Punchy", "AgX - High Contrast", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue
    scene.view_settings.exposure = 0.15
    scene.view_settings.gamma = 1.0

    # Dark cool hangar ambient world
    world = bpy.data.worlds.new("Hangar_World")
    scene.world = world
    if hasattr(world, "use_nodes") and not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.009, 0.016, 0.028, 1.0)
    bg.inputs["Strength"].default_value = 0.65
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def iter_fcurves(anim_data):
    if not anim_data or not anim_data.action:
        return []
    act = anim_data.action
    if hasattr(act, "layers"):
        out = []
        slot = getattr(anim_data, "action_slot", None)
        for layer in act.layers:
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    if slot is None or bag.slot_handle == slot.handle:
                        out.extend(bag.fcurves)
        return out
    return list(getattr(act, "fcurves", []))


def style_fcurves(id_block, interp="BEZIER", handle="AUTO_CLAMPED"):
    ad = getattr(id_block, "animation_data", None)
    for fc in iter_fcurves(ad):
        for kp in fc.keyframe_points:
            kp.interpolation = interp
            if interp == "BEZIER":
                kp.handle_left_type = handle
                kp.handle_right_type = handle
        fc.update()


def kf_socket(sock, keys):
    for frame, val in keys:
        sock.default_value = val
        sock.keyframe_insert(data_path="default_value", frame=frame)


def kf_prop(block, data_path, keys):
    for frame, val in keys:
        setattr(block, data_path, val)
        block.keyframe_insert(data_path=data_path, frame=frame)


# ---------------------------------------------------------------------------
# Procedural Materials (Strict Principled BSDF Socket Safety)
# ---------------------------------------------------------------------------
def set_bsdf(bsdf, name, value):
    if name in bsdf.inputs:
        bsdf.inputs[name].default_value = value


def make_pbr_mat(
    name,
    color,
    metallic=0.1,
    roughness=0.32,
    ior=1.48,
    noise_scale=6.0,
    rough_var=0.06,
    color_var=0.08,
    bump_str=0.03,
    bump_dist=0.008,
    emit_color=None,
    emit_strength=0.0,
):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    set_bsdf(bsdf, "Base Color", (*color, 1.0))
    set_bsdf(bsdf, "Metallic", metallic)
    set_bsdf(bsdf, "Roughness", roughness)
    set_bsdf(bsdf, "IOR", ior)
    if emit_color is not None:
        set_bsdf(bsdf, "Emission Color", (*emit_color, 1.0))
        set_bsdf(bsdf, "Emission Strength", emit_strength)

    if noise_scale > 0.0 and (rough_var > 0.0 or color_var > 0.0 or bump_str > 0.0):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        if "Scale" in noise.inputs:
            noise.inputs["Scale"].default_value = noise_scale
        if "Detail" in noise.inputs:
            noise.inputs["Detail"].default_value = 6.0
        if "Roughness" in noise.inputs:
            noise.inputs["Roughness"].default_value = 0.58
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])

        if color_var > 0.0 and "Base Color" in bsdf.inputs:
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            c0 = tuple(max(0.0, c * (1.0 - color_var)) for c in color)
            c1 = tuple(min(1.0, c * (1.0 + color_var * 0.6)) for c in color)
            ramp.color_ramp.elements[0].position = 0.25
            ramp.color_ramp.elements[0].color = (*c0, 1.0)
            ramp.color_ramp.elements[1].position = 0.78
            ramp.color_ramp.elements[1].color = (*c1, 1.0)
            nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])

        if rough_var > 0.0 and "Roughness" in bsdf.inputs:
            mr = nt.nodes.new("ShaderNodeMapRange")
            mr.clamp = True
            mr.inputs["From Min"].default_value = 0.25
            mr.inputs["From Max"].default_value = 0.78
            mr.inputs["To Min"].default_value = max(0.04, roughness - rough_var)
            mr.inputs["To Max"].default_value = min(0.96, roughness + rough_var)
            nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
            nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])

        if bump_str > 0.0 and "Normal" in bsdf.inputs:
            bump = nt.nodes.new("ShaderNodeBump")
            bump.inputs["Strength"].default_value = bump_str
            bump.inputs["Distance"].default_value = bump_dist
            nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
            nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat, bsdf


def make_mist_mat(name, color, density=0.14, scale=2.6):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, 1.0)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.4
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])

    n_map = nt.nodes.new("ShaderNodeMapRange")
    n_map.clamp = True
    n_map.inputs["From Min"].default_value = 0.34
    n_map.inputs["From Max"].default_value = 0.78
    n_map.inputs["To Min"].default_value = 0.0
    n_map.inputs["To Max"].default_value = 1.0
    nt.links.new(noise.outputs["Fac"], n_map.inputs["Value"])

    # Smooth circular radial falloff on XY generated coordinates
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    sx = nt.nodes.new("ShaderNodeMath")
    sx.operation = "SUBTRACT"
    sx.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["X"], sx.inputs[0])
    sy = nt.nodes.new("ShaderNodeMath")
    sy.operation = "SUBTRACT"
    sy.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["Y"], sy.inputs[0])
    px = nt.nodes.new("ShaderNodeMath")
    px.operation = "MULTIPLY"
    nt.links.new(sx.outputs["Value"], px.inputs[0])
    nt.links.new(sx.outputs["Value"], px.inputs[1])
    py = nt.nodes.new("ShaderNodeMath")
    py.operation = "MULTIPLY"
    nt.links.new(sy.outputs["Value"], py.inputs[0])
    nt.links.new(sy.outputs["Value"], py.inputs[1])
    r2 = nt.nodes.new("ShaderNodeMath")
    r2.operation = "ADD"
    nt.links.new(px.outputs["Value"], r2.inputs[0])
    nt.links.new(py.outputs["Value"], r2.inputs[1])

    rf = nt.nodes.new("ShaderNodeMapRange")
    rf.clamp = True
    rf.inputs["From Min"].default_value = 0.0
    rf.inputs["From Max"].default_value = 0.23
    rf.inputs["To Min"].default_value = 1.0
    rf.inputs["To Max"].default_value = 0.0
    nt.links.new(r2.outputs["Value"], rf.inputs["Value"])

    rpow = nt.nodes.new("ShaderNodeMath")
    rpow.operation = "POWER"
    rpow.inputs[1].default_value = 1.8
    nt.links.new(rf.outputs["Result"], rpow.inputs[0])

    # Soft grazing angle fade so horizontal mist cards never show hard edges
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    inv_f = nt.nodes.new("ShaderNodeMath")
    inv_f.operation = "SUBTRACT"
    inv_f.use_clamp = True
    inv_f.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv_f.inputs[1])

    m1 = nt.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    nt.links.new(n_map.outputs["Result"], m1.inputs[0])
    nt.links.new(rpow.outputs["Value"], m1.inputs[1])

    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    nt.links.new(m1.outputs["Value"], m2.inputs[0])
    nt.links.new(inv_f.outputs["Value"], m2.inputs[1])

    m3 = nt.nodes.new("ShaderNodeMath")
    m3.operation = "MULTIPLY"
    m3.inputs[1].default_value = density
    nt.links.new(m2.outputs["Value"], m3.inputs[0])

    lp = nt.nodes.new("ShaderNodeLightPath")
    cam_mask = nt.nodes.new("ShaderNodeMath")
    cam_mask.operation = "MULTIPLY"
    cam_mask.use_clamp = True
    nt.links.new(m3.outputs["Value"], cam_mask.inputs[0])
    nt.links.new(lp.outputs["Is Camera Ray"], cam_mask.inputs[1])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color, 1.0)
    emit.inputs["Strength"].default_value = 1.15
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cam_mask.outputs["Value"], mix.inputs[0])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat, mp, emit


def make_godray_mat(name, color, strength=0.14):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    # Horizontal fade across card width (X)
    dx = nt.nodes.new("ShaderNodeMath")
    dx.operation = "SUBTRACT"
    dx.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["X"], dx.inputs[0])
    ax = nt.nodes.new("ShaderNodeMath")
    ax.operation = "ABSOLUTE"
    nt.links.new(dx.outputs["Value"], ax.inputs[0])
    wx = nt.nodes.new("ShaderNodeMapRange")
    wx.clamp = True
    wx.inputs["From Min"].default_value = 0.0
    wx.inputs["From Max"].default_value = 0.48
    wx.inputs["To Min"].default_value = 1.0
    wx.inputs["To Max"].default_value = 0.0
    nt.links.new(ax.outputs["Value"], wx.inputs["Value"])
    wpow = nt.nodes.new("ShaderNodeMath")
    wpow.operation = "POWER"
    wpow.inputs[1].default_value = 2.2
    nt.links.new(wx.outputs["Result"], wpow.inputs[0])

    # Vertical fade along shaft length (Z: bottom=0, top=1)
    zb = nt.nodes.new("ShaderNodeMapRange")
    zb.clamp = True
    zb.inputs["From Min"].default_value = 0.0
    zb.inputs["From Max"].default_value = 0.55
    zb.inputs["To Min"].default_value = 0.0
    zb.inputs["To Max"].default_value = 1.0
    nt.links.new(sep.outputs["Z"], zb.inputs["Value"])
    zt = nt.nodes.new("ShaderNodeMapRange")
    zt.clamp = True
    zt.inputs["From Min"].default_value = 0.84
    zt.inputs["From Max"].default_value = 1.0
    zt.inputs["To Min"].default_value = 1.0
    zt.inputs["To Max"].default_value = 0.0
    nt.links.new(sep.outputs["Z"], zt.inputs["Value"])
    zmul = nt.nodes.new("ShaderNodeMath")
    zmul.operation = "MULTIPLY"
    nt.links.new(zb.outputs["Result"], zmul.inputs[0])
    nt.links.new(zt.outputs["Result"], zmul.inputs[1])

    # Subtle vertical streak noise
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (8.0, 1.0, 1.1)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.0
    noise.inputs["Detail"].default_value = 3.0
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    nm = nt.nodes.new("ShaderNodeMapRange")
    nm.clamp = True
    nm.inputs["From Min"].default_value = 0.25
    nm.inputs["From Max"].default_value = 0.80
    nm.inputs["To Min"].default_value = 0.45
    nm.inputs["To Max"].default_value = 1.0
    nt.links.new(noise.outputs["Fac"], nm.inputs["Value"])

    # Edge-on grazing fade
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.5
    inv_f = nt.nodes.new("ShaderNodeMath")
    inv_f.operation = "SUBTRACT"
    inv_f.use_clamp = True
    inv_f.inputs[0].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], inv_f.inputs[1])
    fpow = nt.nodes.new("ShaderNodeMath")
    fpow.operation = "POWER"
    fpow.inputs[1].default_value = 2.6
    nt.links.new(inv_f.outputs["Value"], fpow.inputs[0])

    a1 = nt.nodes.new("ShaderNodeMath")
    a1.operation = "MULTIPLY"
    nt.links.new(wpow.outputs["Value"], a1.inputs[0])
    nt.links.new(zmul.outputs["Value"], a1.inputs[1])
    a2 = nt.nodes.new("ShaderNodeMath")
    a2.operation = "MULTIPLY"
    nt.links.new(a1.outputs["Value"], a2.inputs[0])
    nt.links.new(nm.outputs["Result"], a2.inputs[1])
    a3 = nt.nodes.new("ShaderNodeMath")
    a3.operation = "MULTIPLY"
    nt.links.new(a2.outputs["Value"], a3.inputs[0])
    nt.links.new(fpow.outputs["Value"], a3.inputs[1])
    a4 = nt.nodes.new("ShaderNodeMath")
    a4.operation = "MULTIPLY"
    a4.inputs[1].default_value = strength
    nt.links.new(a3.outputs["Value"], a4.inputs[0])

    lp = nt.nodes.new("ShaderNodeLightPath")
    cam_mask = nt.nodes.new("ShaderNodeMath")
    cam_mask.operation = "MULTIPLY"
    cam_mask.use_clamp = True
    nt.links.new(a4.outputs["Value"], cam_mask.inputs[0])
    nt.links.new(lp.outputs["Is Camera Ray"], cam_mask.inputs[1])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color, 1.0)
    emit.inputs["Strength"].default_value = 1.6
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cam_mask.outputs["Value"], mix.inputs[0])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat, a4.inputs[1]


def make_halo_mat(name, color):
    mat = bpy.data.materials.new(name)
    if hasattr(mat, "use_nodes") and not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])

    dx = nt.nodes.new("ShaderNodeMath")
    dx.operation = "SUBTRACT"
    dx.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["X"], dx.inputs[0])
    dz = nt.nodes.new("ShaderNodeMath")
    dz.operation = "SUBTRACT"
    dz.inputs[1].default_value = 0.5
    nt.links.new(sep.outputs["Z"], dz.inputs[0])
    px = nt.nodes.new("ShaderNodeMath")
    px.operation = "MULTIPLY"
    nt.links.new(dx.outputs["Value"], px.inputs[0])
    nt.links.new(dx.outputs["Value"], px.inputs[1])
    pz = nt.nodes.new("ShaderNodeMath")
    pz.operation = "MULTIPLY"
    nt.links.new(dz.outputs["Value"], pz.inputs[0])
    nt.links.new(dz.outputs["Value"], pz.inputs[1])
    r2 = nt.nodes.new("ShaderNodeMath")
    r2.operation = "ADD"
    nt.links.new(px.outputs["Value"], r2.inputs[0])
    nt.links.new(pz.outputs["Value"], r2.inputs[1])

    rf = nt.nodes.new("ShaderNodeMapRange")
    rf.clamp = True
    rf.inputs["From Min"].default_value = 0.0
    rf.inputs["From Max"].default_value = 0.24
    rf.inputs["To Min"].default_value = 1.0
    rf.inputs["To Max"].default_value = 0.0
    nt.links.new(r2.outputs["Value"], rf.inputs["Value"])

    rpow = nt.nodes.new("ShaderNodeMath")
    rpow.operation = "POWER"
    rpow.inputs[1].default_value = 3.2
    nt.links.new(rf.outputs["Result"], rpow.inputs[0])

    gain = nt.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY"
    gain.use_clamp = True
    gain.inputs[1].default_value = 0.0
    nt.links.new(rpow.outputs["Value"], gain.inputs[0])

    lp = nt.nodes.new("ShaderNodeLightPath")
    cam_mask = nt.nodes.new("ShaderNodeMath")
    cam_mask.operation = "MULTIPLY"
    cam_mask.use_clamp = True
    nt.links.new(gain.outputs["Value"], cam_mask.inputs[0])
    nt.links.new(lp.outputs["Is Camera Ray"], cam_mask.inputs[1])

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*color, 1.0)
    emit.inputs["Strength"].default_value = 10.0
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(cam_mask.outputs["Value"], mix.inputs[0])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat, gain.inputs[1], emit.inputs["Strength"]


def build_materials():
    m = {}
    ctrl = {}

    # RX-78-2 Bandai PG Unleashed / Ver.Ka color-blocked armor palette
    m["white"], _ = make_pbr_mat("RX_White", (0.79, 0.81, 0.83), 0.08, 0.31, noise_scale=2.2, rough_var=0.06, color_var=0.05, bump_str=0.02)
    m["white_alt"], _ = make_pbr_mat("RX_LightGray", (0.54, 0.57, 0.61), 0.14, 0.34, noise_scale=2.8, rough_var=0.06, color_var=0.05, bump_str=0.025)
    m["blue"], _ = make_pbr_mat("RX_Blue", (0.042, 0.125, 0.39), 0.15, 0.30, noise_scale=2.5, rough_var=0.06, color_var=0.07, bump_str=0.025)
    m["blue_alt"], _ = make_pbr_mat("RX_DarkBlue", (0.022, 0.062, 0.21), 0.22, 0.33, noise_scale=3.0, rough_var=0.06, color_var=0.06, bump_str=0.025)
    m["red"], _ = make_pbr_mat("RX_Red", (0.49, 0.032, 0.026), 0.12, 0.29, noise_scale=2.6, rough_var=0.06, color_var=0.06, bump_str=0.022)
    m["yellow"], _ = make_pbr_mat("RX_Yellow", (0.78, 0.45, 0.024), 0.18, 0.30, noise_scale=3.2, rough_var=0.05, color_var=0.05, bump_str=0.02)
    m["frame"], _ = make_pbr_mat("RX_InnerFrame", (0.075, 0.082, 0.096), 0.84, 0.38, noise_scale=4.5, rough_var=0.09, color_var=0.08, bump_str=0.04)
    m["backpack"], _ = make_pbr_mat("RX_Backpack", (0.055, 0.068, 0.095), 0.56, 0.35, noise_scale=3.8, rough_var=0.07, color_var=0.06, bump_str=0.03)
    m["chrome"], _ = make_pbr_mat("RX_Chrome", (0.80, 0.83, 0.87), 0.98, 0.11, noise_scale=0.0, rough_var=0.0, color_var=0.0, bump_str=0.0)
    m["gold"], _ = make_pbr_mat("RX_GoldJoint", (0.76, 0.47, 0.14), 0.94, 0.20, noise_scale=0.0, rough_var=0.0, color_var=0.0, bump_str=0.0)
    m["cavity"], _ = make_pbr_mat("RX_Cavity", (0.012, 0.014, 0.018), 0.15, 0.80, noise_scale=0.0, rough_var=0.0, color_var=0.0, bump_str=0.0)

    # Animated mobile-suit emissive shaders
    m["eye"], eye_bsdf = make_pbr_mat("RX_EyeVisor", (0.14, 0.09, 0.01), 0.1, 0.12, noise_scale=0.0, emit_color=(1.0, 0.72, 0.07), emit_strength=0.0)
    m["cam_lens"], cam_bsdf = make_pbr_mat("RX_MainCamera", (0.02, 0.12, 0.08), 0.1, 0.10, noise_scale=0.0, emit_color=(0.12, 1.0, 0.56), emit_strength=0.0)
    m["vent_glow"], vent_bsdf = make_pbr_mat("RX_VentGlow", (0.02, 0.01, 0.01), 0.2, 0.5, noise_scale=0.0, emit_color=(1.0, 0.46, 0.06), emit_strength=0.0)
    m["thruster"], thr_bsdf = make_pbr_mat("RX_ThrusterGlow", (0.04, 0.06, 0.10), 0.4, 0.25, noise_scale=0.0, emit_color=(0.18, 0.72, 1.0), emit_strength=0.0)
    m["saber_pip"], sab_bsdf = make_pbr_mat("RX_SaberPip", (0.12, 0.02, 0.06), 0.1, 0.20, noise_scale=0.0, emit_color=(1.0, 0.16, 0.48), emit_strength=0.0)
    m["eye_halo"], halo_gain, halo_emit = make_halo_mat("RX_EyeHalo", (1.0, 0.74, 0.10))

    # Hangar industrial materials
    m["steel"], _ = make_pbr_mat("HG_Steel", (0.062, 0.074, 0.092), 0.72, 0.46, noise_scale=0.75, rough_var=0.14, color_var=0.15, bump_str=0.06, bump_dist=0.02)
    m["wall"], _ = make_pbr_mat("HG_Wall", (0.088, 0.102, 0.122), 0.30, 0.60, noise_scale=0.45, rough_var=0.15, color_var=0.14, bump_str=0.08, bump_dist=0.025)
    m["floor"], _ = make_pbr_mat("HG_Floor", (0.042, 0.050, 0.062), 0.40, 0.30, noise_scale=0.38, rough_var=0.17, color_var=0.14, bump_str=0.05, bump_dist=0.015)
    m["deck"], _ = make_pbr_mat("HG_Deck", (0.072, 0.082, 0.096), 0.58, 0.34, noise_scale=0.85, rough_var=0.12, color_var=0.10, bump_str=0.04, bump_dist=0.012)
    m["orange"], _ = make_pbr_mat("HG_Orange", (0.56, 0.15, 0.018), 0.26, 0.42, noise_scale=1.6, rough_var=0.09, color_var=0.08, bump_str=0.03)
    m["hazard"], _ = make_pbr_mat("HG_HazardYellow", (0.68, 0.42, 0.022), 0.14, 0.44, noise_scale=1.8, rough_var=0.10, color_var=0.08, bump_str=0.03)
    m["stencil"], _ = make_pbr_mat("HG_Stencil", (0.50, 0.53, 0.56), 0.05, 0.58, noise_scale=1.2, rough_var=0.08, color_var=0.06, bump_str=0.02)
    m["cable"], _ = make_pbr_mat("HG_Cable", (0.022, 0.024, 0.028), 0.18, 0.52, noise_scale=4.0, rough_var=0.08, color_var=0.05, bump_str=0.04)

    # Hangar emissive shaders
    m["beacon_a"], ba_bsdf = make_pbr_mat("HG_BeaconA", (0.25, 0.07, 0.01), 0.0, 0.15, noise_scale=0.0, emit_color=(1.0, 0.32, 0.02), emit_strength=18.0)
    m["beacon_b"], bb_bsdf = make_pbr_mat("HG_BeaconB", (0.25, 0.07, 0.01), 0.0, 0.15, noise_scale=0.0, emit_color=(1.0, 0.32, 0.02), emit_strength=6.0)
    m["bay_light"], bl_bsdf = make_pbr_mat("HG_BayLight", (0.6, 0.82, 1.0), 0.0, 0.20, noise_scale=0.0, emit_color=(0.66, 0.88, 1.0), emit_strength=3.0)
    m["turb_back"], tb_bsdf = make_pbr_mat("HG_TurbineGlow", (0.18, 0.45, 0.85), 0.0, 0.40, noise_scale=0.0, emit_color=(0.24, 0.64, 1.0), emit_strength=6.0)
    m["floor_led"], fl_bsdf = make_pbr_mat("HG_FloorLED", (0.12, 0.45, 0.65), 0.0, 0.20, noise_scale=0.0, emit_color=(0.25, 0.82, 1.0), emit_strength=2.0)

    # Atmosphere mist & light-shaft shaders
    m["mist_cool"], mist_mp_c, _ = make_mist_mat("HG_MistCool", (0.42, 0.64, 0.86), density=0.15, scale=1.9)
    m["mist_warm"], mist_mp_w, _ = make_mist_mat("HG_MistWarm", (0.85, 0.48, 0.20), density=0.11, scale=2.5)
    m["godray"], ray_gain = make_godray_mat("HG_GodRay", (0.45, 0.76, 1.0), strength=0.08)

    ctrl.update(
        eye=(m["eye"], eye_bsdf.inputs["Emission Strength"]),
        cam=(m["cam_lens"], cam_bsdf.inputs["Emission Strength"]),
        vent=(m["vent_glow"], vent_bsdf.inputs["Emission Strength"]),
        thruster=(m["thruster"], thr_bsdf.inputs["Emission Strength"]),
        saber=(m["saber_pip"], sab_bsdf.inputs["Emission Strength"]),
        halo_gain=(m["eye_halo"], halo_gain),
        halo_emit=(m["eye_halo"], halo_emit),
        beacon_a=(m["beacon_a"], ba_bsdf.inputs["Emission Strength"]),
        beacon_b=(m["beacon_b"], bb_bsdf.inputs["Emission Strength"]),
        bay_light=(m["bay_light"], bl_bsdf.inputs["Emission Strength"]),
        turb_back=(m["turb_back"], tb_bsdf.inputs["Emission Strength"]),
        floor_led=(m["floor_led"], fl_bsdf.inputs["Emission Strength"]),
        mist_cool_loc=(m["mist_cool"], mist_mp_c.inputs["Location"]),
        mist_warm_loc=(m["mist_warm"], mist_mp_w.inputs["Location"]),
        ray_gain=(m["godray"], ray_gain),
    )
    return m, ctrl


# ---------------------------------------------------------------------------
# BMesh Procedural Geometry Toolkit
# ---------------------------------------------------------------------------
def xform(center=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    return Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()


def bm_box(bm, size, center=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    sx, sy, sz = size
    mat = xform(center, rot) @ Matrix.Diagonal((sx, sy, sz, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=mat)


def bm_frustum(bm, sx0, sy0, sx1, sy1, h, center=(0.0, 0.0, 0.0), shift_top=(0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    tx, ty = shift_top
    hz = h * 0.5
    coords = [
        (-sx0 * 0.5, -sy0 * 0.5, -hz),
        (sx0 * 0.5, -sy0 * 0.5, -hz),
        (sx0 * 0.5, sy0 * 0.5, -hz),
        (-sx0 * 0.5, sy0 * 0.5, -hz),
        (-sx1 * 0.5 + tx, -sy1 * 0.5 + ty, hz),
        (sx1 * 0.5 + tx, -sy1 * 0.5 + ty, hz),
        (sx1 * 0.5 + tx, sy1 * 0.5 + ty, hz),
        (-sx1 * 0.5 + tx, sy1 * 0.5 + ty, hz),
    ]
    mat = xform(center, rot)
    vs = [bm.verts.new(mat @ Vector(c)) for c in coords]
    faces = (
        (3, 2, 1, 0),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    )
    for fi in faces:
        bm.faces.new([vs[i] for i in fi])


def bm_cyl(bm, r0, r1, h, segs=24, center=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), cap=True):
    bmesh.ops.create_cone(
        bm,
        cap_ends=cap,
        cap_tris=False,
        segments=segs,
        radius1=r0,
        radius2=r1,
        depth=h,
        matrix=xform(center, rot),
    )


def bm_sphere(bm, r, segs=20, rings=12, center=(0.0, 0.0, 0.0)):
    bmesh.ops.create_uvsphere(
        bm,
        u_segments=segs,
        v_segments=rings,
        radius=r,
        matrix=Matrix.Translation(Vector(center)),
    )


def bm_tube(bm, p0, p1, r0, r1=None, segs=8):
    if r1 is None:
        r1 = r0
    v0, v1 = Vector(p0), Vector(p1)
    d = v1 - v0
    length = d.length
    if length < 1e-5:
        return
    z_ax = Vector((0.0, 0.0, 1.0))
    dn = d / length
    if z_ax.dot(dn) < -0.9999:
        rm = Matrix.Rotation(math.pi, 4, "X")
    else:
        rm = z_ax.rotation_difference(dn).to_matrix().to_4x4()
    mat = Matrix.Translation((v0 + v1) * 0.5) @ rm
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r0, radius2=r1, depth=length, matrix=mat)


def bm_extrude_2d(bm, pts, depth, plane="XZ", center=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    hd = depth * 0.5
    if plane == "XZ":
        v3 = [Vector((u, -hd, v)) for u, v in pts]
        dv = Vector((0.0, depth, 0.0))
    elif plane == "YZ":
        v3 = [Vector((-hd, u, v)) for u, v in pts]
        dv = Vector((depth, 0.0, 0.0))
    else:
        v3 = [Vector((u, v, -hd)) for u, v in pts]
        dv = Vector((0.0, 0.0, depth))
    base_verts = [bm.verts.new(p) for p in v3]
    face = bm.faces.new(base_verts)
    res = bmesh.ops.extrude_face_region(bm, geom=[face])
    top_verts = [g for g in res["geom"] if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=top_verts, vec=dv)
    all_verts = list(set(base_verts + top_verts))
    bmesh.ops.transform(bm, matrix=xform(center, rot), verts=all_verts)


def bm_plane(bm, w, h, plane="XY"):
    hw, hh = w * 0.5, h * 0.5
    if plane == "XY":
        cs = [(-hw, -hh, 0.0), (hw, -hh, 0.0), (hw, hh, 0.0), (-hw, hh, 0.0)]
    else:
        cs = [(-hw, 0.0, -hh), (hw, 0.0, -hh), (hw, 0.0, hh), (-hw, 0.0, hh)]
    vs = [bm.verts.new(c) for c in cs]
    bm.faces.new(vs)


def make_obj(
    name,
    bm,
    mat,
    col,
    parent=None,
    loc=(0.0, 0.0, 0.0),
    rot=(0.0, 0.0, 0.0),
    bevel_w=0.0,
    bevel_seg=2,
    smooth=False,
    edge_split_deg=None,
    no_shadow=False,
):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth and len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    if mat is not None:
        mesh.materials.append(mat)

    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    obj.location = loc
    obj.rotation_euler = rot

    if bevel_w > 0.0:
        mod = obj.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel_w
        mod.segments = bevel_seg
        mod.limit_method = "ANGLE"
        mod.angle_limit = math.radians(28.0)
        mod.use_clamp_overlap = True

    if edge_split_deg is not None:
        es = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
        es.split_angle = math.radians(edge_split_deg)

    if no_shadow:
        for attr in ("visible_shadow", "visible_diffuse", "visible_glossy", "visible_transmission"):
            if hasattr(obj, attr):
                setattr(obj, attr, False)
    return obj


def make_empty(name, col, parent=None, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0)):
    e = bpy.data.objects.new(name, None)
    e.empty_display_type = "PLAIN_AXES"
    e.empty_display_size = 0.5
    col.objects.link(e)
    if parent is not None:
        e.parent = parent
    e.location = loc
    e.rotation_euler = rot
    return e


class BucketBuilder:
    """Collects BMesh parts by (mat_key, smooth, bevel_w) for fast, crisp objects."""

    def __init__(self, prefix, mats, col, parent=None):
        self.prefix = prefix
        self.mats = mats
        self.col = col
        self.parent = parent
        self.bms = {}

    def get(self, mat_key, bevel_w=0.022, smooth=False, edge_split=None):
        key = (mat_key, round(bevel_w, 4), smooth, edge_split)
        if key not in self.bms:
            self.bms[key] = bmesh.new()
        return self.bms[key]

    def flush(self):
        objs = []
        for idx, ((mat_key, bevel_w, smooth, edge_split), bm) in enumerate(self.bms.items()):
            if len(bm.verts) == 0:
                bm.free()
                continue
            objs.append(
                make_obj(
                    f"{self.prefix}_{mat_key}_{idx}",
                    bm,
                    self.mats[mat_key],
                    self.col,
                    parent=self.parent,
                    bevel_w=bevel_w,
                    bevel_seg=2,
                    smooth=smooth,
                    edge_split_deg=edge_split,
                )
            )
        self.bms.clear()
        return objs


# ---------------------------------------------------------------------------
# Heroic 18 m RX-78-2 Mobile Suit Assembly (Facing -Y, +Z Up)
# ---------------------------------------------------------------------------
def build_vfin_wing(bm, side):
    rings = [
        (Vector((side * 0.05, -0.96, 1.44)), 0.145, 0.068),
        (Vector((side * 0.42, -0.90, 1.63)), 0.130, 0.060),
        (Vector((side * 1.05, -0.76, 1.99)), 0.095, 0.048),
        (Vector((side * 1.84, -0.54, 2.54)), 0.020, 0.016),
    ]
    v_rings = []
    for c, hh, ht in rings:
        r = [
            bm.verts.new(c + Vector((0.0, -ht, 0.0))),
            bm.verts.new(c + Vector((0.0, 0.0, hh))),
            bm.verts.new(c + Vector((0.0, ht, 0.0))),
            bm.verts.new(c + Vector((0.0, 0.0, -hh))),
        ]
        v_rings.append(r)
    for i in range(len(v_rings) - 1):
        a, b = v_rings[i], v_rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new([a[k], a[kn], b[kn], b[k]])
    bm.faces.new(v_rings[0][::-1])
    bm.faces.new(v_rings[-1])


def add_vernier_bell(bb, center, rot, r_top=0.22, r_bot=0.40, depth=0.58, with_glow=True):
    bm_cyl(bb.get("frame", 0.0, True, 40), r_bot, r_top, depth, segs=24, center=center, rot=rot)
    bm_cyl(bb.get("chrome", 0.0, True, 40), r_bot * 0.86, r_top * 0.90, depth * 0.92, segs=20, center=center, rot=rot)
    if with_glow:
        offset = Euler(rot, "XYZ").to_matrix() @ Vector((0.0, 0.0, -depth * 0.28))
        bm_cyl(bb.get("thruster", 0.0, True), r_bot * 0.62, r_top * 0.65, depth * 0.25, segs=18, center=Vector(center) + offset, rot=rot)


def build_leg(side, mats, col, parent):
    tag = "L" if side > 0 else "R"
    bb = BucketBuilder(f"Leg_{tag}", mats, col, parent)

    foot_x = side * 2.15
    foot_y = -0.22
    yaw = side * math.radians(13.0)
    f_rot = (0.0, 0.0, yaw)
    fm = xform((foot_x, foot_y, 0.0), f_rot)

    def f_pt(lx, ly, lz):
        return fm @ Vector((lx, ly, lz))

    # Grounded dark gunmetal tread soles (exact Z = 0.000 bottom)
    bm_box(bb.get("frame", 0.015), (1.36, 1.52, 0.28), f_pt(0.0, -0.78, 0.14), f_rot)
    bm_box(bb.get("frame", 0.015), (1.28, 1.18, 0.28), f_pt(0.0, 0.68, 0.14), f_rot)
    bm_box(bb.get("frame", 0.012), (1.10, 0.42, 0.22), f_pt(0.0, 0.04, 0.11), f_rot)
    for ty in (-1.30, -0.92, -0.54, 0.42, 0.86):
        bm_box(bb.get("cavity", 0.0), (1.40, 0.06, 0.12), f_pt(0.0, ty, 0.09), f_rot)

    # Iconic RX-78 crimson armored shoes (split toe & heel)
    bm_frustum(bb.get("red", 0.026), 1.38, 1.62, 1.06, 1.12, 0.62, f_pt(0.0, -0.82, 0.58), shift_top=(0.0, 0.22), rot=f_rot)
    bm_frustum(bb.get("red", 0.024), 1.08, 0.88, 0.90, 0.68, 0.26, f_pt(0.0, -0.54, 0.98), shift_top=(0.0, 0.16), rot=f_rot)
    bm_frustum(bb.get("red", 0.026), 1.30, 1.24, 1.10, 0.98, 0.66, f_pt(0.0, 0.64, 0.60), shift_top=(0.0, -0.06), rot=f_rot)
    bm_box(bb.get("white_alt", 0.018), (0.86, 0.54, 0.20), f_pt(0.0, -0.25, 1.12), f_rot)
    bm_box(bb.get("frame", 0.014), (1.18, 0.56, 0.34), f_pt(0.0, 0.02, 0.68), f_rot)
    # Heel bumper tab
    bm_frustum(bb.get("white_alt", 0.018), 0.72, 0.26, 0.60, 0.16, 0.46, f_pt(0.0, 1.22, 0.56), rot=f_rot)

    # Exposed ankle inner frame & chrome twin hydraulic pistons
    ankle = Vector((side * 2.08, 0.05, 1.32))
    bm_cyl(bb.get("frame", 0.0, True, 40), 0.42, 0.42, 0.96, 20, ankle + Vector((0, 0, 0.12)), (0, 0, yaw))
    bm_cyl(bb.get("frame", 0.0, True, 40), 0.36, 0.36, 1.18, 20, ankle + Vector((0, 0, 0.05)), (0, math.pi * 0.5, yaw))
    bm_cyl(bb.get("gold", 0.0, True, 40), 0.22, 0.22, 1.24, 20, ankle + Vector((0, 0, 0.05)), (0, math.pi * 0.5, yaw))
    for px in (-0.28, 0.28):
        bm_tube(bb.get("chrome", 0.0, True, 40), f_pt(px, -0.44, 0.96), f_pt(px * 1.05, -0.20, 1.88), 0.065, segs=12)
        bm_tube(bb.get("chrome", 0.0, True, 40), f_pt(px, 0.52, 0.96), f_pt(px * 1.05, 0.42, 1.92), 0.065, segs=12)

    # Floating white ankle guard cuff
    cuff_rot = (math.radians(-6.0), 0.0, yaw)
    bm_frustum(bb.get("white", 0.025), 1.48, 1.44, 1.28, 1.22, 0.74, f_pt(0.0, 0.06, 1.46), shift_top=(0.0, 0.06), rot=cuff_rot)
    bm_frustum(bb.get("white_alt", 0.018), 0.56, 0.26, 0.46, 0.18, 0.58, f_pt(0.0, -0.72, 1.42), rot=cuff_rot)

    # Lower leg / shin (Ankle -> Knee)
    knee = Vector((side * 1.72, -0.18, 5.55))
    shin_mid = (ankle + knee) * 0.5 + Vector((0.0, 0.06, 0.12))
    d_shin = knee - ankle
    s_ry = math.atan2(d_shin.x, d_shin.z)
    s_rx = -math.atan2(d_shin.y, d_shin.z)
    s_rot = (s_rx, s_ry, yaw * 0.65)
    sm = xform(shin_mid, s_rot)

    def s_pt(lx, ly, lz):
        return sm @ Vector((lx, ly, lz))

    # Inner dark frame spine
    bm_box(bb.get("frame", 0.015), (0.96, 1.12, 3.85), s_pt(0, 0, 0), s_rot)
    # Sculpted primary white shin armor
    bm_frustum(bb.get("white", 0.028), 1.38, 1.56, 1.62, 1.88, 3.68, s_pt(0.0, 0.04, 0.0), shift_top=(0.0, -0.05), rot=s_rot)
    # Sharp raised central shin crest plate
    bm_frustum(bb.get("white", 0.022), 0.72, 0.42, 0.90, 0.48, 3.35, s_pt(0.0, -0.82, 0.12), shift_top=(0.0, -0.04), rot=s_rot)
    # RG/PGU dual-tone secondary light-gray side armor panels
    for sx in (-1, 1):
        bm_frustum(bb.get("white_alt", 0.020), 0.16, 1.02, 0.18, 1.24, 2.35, s_pt(sx * 0.78, 0.10, -0.18), rot=s_rot)
        bm_box(bb.get("frame", 0.012), (0.10, 0.46, 0.16), s_pt(sx * 0.82, -0.35, 1.15), s_rot)
    # Recessed shin micro-vent slots
    for vz in (1.18, 0.96):
        bm_box(bb.get("cavity", 0.0), (0.48, 0.10, 0.08), s_pt(0.0, -1.04, vz), s_rot)
    # Rear calf flare housing with recessed twin vernier thrusters
    bm_frustum(bb.get("white", 0.026), 1.18, 0.62, 1.38, 0.88, 2.05, s_pt(0.0, 0.92, 0.56), shift_top=(0.0, 0.16), rot=s_rot)
    bm_frustum(bb.get("frame", 0.016), 0.98, 0.42, 1.12, 0.54, 1.22, s_pt(0.0, 0.88, -0.78), rot=s_rot)
    for vx in (-0.28, 0.28):
        add_vernier_bell(bb, s_pt(vx, 0.96, -0.44), (s_rx + math.radians(22), s_ry, yaw * 0.65), 0.14, 0.24, 0.38, with_glow=False)

    # Double-axis mechanical Knee Joint & stepped RX-78 kneecap
    k_rot = (math.radians(3.0), s_ry * 0.5, yaw * 0.55)
    km = xform(knee, k_rot)

    def k_pt(lx, ly, lz):
        return km @ Vector((lx, ly, lz))

    bm_cyl(bb.get("frame", 0.0, True, 40), 0.56, 0.56, 1.54, 24, k_pt(0, 0.08, 0.0), (0, math.pi * 0.5, yaw * 0.55))
    bm_cyl(bb.get("gold", 0.0, True, 40), 0.30, 0.30, 1.62, 20, k_pt(0, 0.08, 0.0), (0, math.pi * 0.5, yaw * 0.55))
    bm_box(bb.get("frame", 0.016), (1.16, 1.18, 1.18), k_pt(0, 0.12, 0.08), k_rot)
    # Iconic double-step white armored kneecap
    bm_frustum(bb.get("white", 0.025), 1.06, 0.58, 0.90, 0.46, 1.12, k_pt(0.0, -0.82, 0.08), shift_top=(0.0, 0.08), rot=k_rot)
    bm_frustum(bb.get("white_alt", 0.020), 0.80, 0.36, 0.64, 0.28, 0.58, k_pt(0.0, -1.04, 0.24), rot=k_rot)
    bm_box(bb.get("cavity", 0.0), (0.56, 0.08, 0.10), k_pt(0.0, -1.16, -0.18), k_rot)
    # Rear knee hydraulic rods
    for px in (-0.30, 0.30):
        bm_tube(bb.get("chrome", 0.0, True, 40), k_pt(px, 0.66, -0.58), k_pt(px, 0.64, 0.62), 0.075, segs=12)

    # Thigh (Knee -> Hip)
    hip = Vector((side * 1.38, 0.0, 9.15))
    th_mid = (knee + hip) * 0.5
    d_th = hip - knee
    t_ry = math.atan2(d_th.x, d_th.z)
    t_rx = -math.atan2(d_th.y, d_th.z)
    t_rot = (t_rx, t_ry, yaw * 0.35)
    tm = xform(th_mid, t_rot)

    def t_pt(lx, ly, lz):
        return tm @ Vector((lx, ly, lz))

    bm_box(bb.get("frame", 0.015), (1.02, 1.08, 3.45), t_pt(0, 0, 0), t_rot)
    bm_frustum(bb.get("white", 0.028), 1.44, 1.62, 1.62, 1.82, 3.05, t_pt(0.0, 0.0, 0.02), rot=t_rot)
    bm_frustum(bb.get("white", 0.022), 0.96, 0.32, 1.08, 0.34, 2.62, t_pt(0.0, -0.82, 0.08), rot=t_rot)
    bm_frustum(bb.get("white_alt", 0.020), 0.18, 1.10, 0.20, 1.24, 2.38, t_pt(side * 0.78, 0.04, 0.12), rot=t_rot)
    bm_box(bb.get("white_alt", 0.018), (0.88, 0.24, 2.30), t_pt(0.0, 0.86, 0.05), t_rot)
    # Hip ball socket
    bm_sphere(bb.get("frame", 0.0, True), 0.62, 20, 14, hip)
    bb.flush()


def build_pelvis(mats, col, pelvis_rig):
    bb = BucketBuilder("Pelvis", mats, col, pelvis_rig)
    # Local z = world_z - 9.65
    bm_box(bb.get("frame", 0.018), (3.10, 1.65, 1.15), (0.0, 0.0, -0.15))
    bm_cyl(bb.get("frame", 0.0, True, 40), 0.36, 0.36, 3.05, 18, (0.0, 0.0, -0.50), (0, math.pi * 0.5, 0))

    # Central red codpiece shield + white upper hub
    bm_frustum(bb.get("white", 0.024), 1.08, 1.98, 1.18, 2.15, 0.72, (0.0, -0.05, 0.28))
    bm_frustum(bb.get("red", 0.025), 0.86, 1.55, 1.12, 2.02, 1.02, (0.0, -0.22, -0.44), shift_top=(0.0, -0.14))
    bm_frustum(bb.get("white_alt", 0.018), 0.92, 0.42, 1.04, 0.46, 0.48, (0.0, -1.04, 0.24))

    # Iconic 3D sculpted yellow crotch V emblem
    for side in (-1, 1):
        bm_box(bb.get("yellow", 0.012), (0.48, 0.18, 0.16), (side * 0.22, -1.24, -0.28), (0.0, side * math.radians(30.0), 0.0))
    bm_box(bb.get("yellow", 0.012), (0.20, 0.20, 0.20), (0.0, -1.25, -0.40))

    # Upper red waist belt ring
    bm_frustum(bb.get("red", 0.024), 3.36, 2.08, 3.22, 1.96, 0.52, (0.0, 0.0, 0.84))
    bm_box(bb.get("white", 0.020), (1.02, 0.34, 0.56), (0.0, -1.02, 0.84))

    # Hinged Front Skirt Armor with recessed yellow Helium Core vents
    for side in (-1, 1):
        rot_f = (math.radians(-11.0), side * math.radians(-4.0), side * math.radians(8.0))
        cx, cy, cz = side * 1.18, -1.10, -0.18
        bm_frustum(bb.get("white", 0.025), 1.36, 0.34, 1.18, 0.30, 1.38, (cx, cy, cz), rot=rot_f)
        bm_box(bb.get("white_alt", 0.016), (1.06, 0.10, 0.32), (cx, cy - 0.16, cz + 0.42), rot_f)
        # Yellow Helium Core frame + inner louvers
        bm_box(bb.get("yellow", 0.014), (0.76, 0.22, 0.44), (cx, cy - 0.16, cz - 0.12), rot_f)
        bm_box(bb.get("cavity", 0.0), (0.60, 0.16, 0.30), (cx, cy - 0.21, cz - 0.12), rot_f)
        for lz in (-0.08, 0.0, 0.08):
            bm_box(bb.get("yellow", 0.006), (0.58, 0.14, 0.038), (cx, cy - 0.24, cz - 0.12 + lz), (rot_f[0] + math.radians(24), rot_f[1], rot_f[2]))

        # Side Skirt Armor pods
        rot_s = (0.0, side * math.radians(-10.0), 0.0)
        bm_frustum(bb.get("white", 0.024), 0.36, 1.56, 0.30, 1.34, 1.24, (side * 1.94, 0.04, -0.14), rot=rot_s)
        bm_box(bb.get("white_alt", 0.016), (0.12, 0.92, 0.36), (side * 2.12, 0.04, -0.34), rot_s)
        bm_box(bb.get("frame", 0.012), (0.14, 0.42, 0.24), (side * 2.08, 0.04, 0.24), rot_s)

        # Rear Skirt Armor shields
        rot_r = (math.radians(12.0), side * math.radians(-3.0), side * math.radians(-6.0))
        bm_frustum(bb.get("white", 0.025), 1.44, 0.34, 1.24, 0.30, 1.56, (side * 1.18, 1.12, -0.22), rot=rot_r)
        bm_box(bb.get("white_alt", 0.016), (0.96, 0.12, 0.46), (side * 1.18, 1.28, -0.45), rot_r)
    # Central rear weapon-latch block
    bm_box(bb.get("frame", 0.018), (0.92, 0.48, 0.72), (0.0, 1.14, 0.12))
    bb.flush()


def build_torso(mats, col, torso_rig):
    bb = BucketBuilder("Torso", mats, col, torso_rig)
    # Local z = world_z - 10.65 (waist ball joint at lz = 0)
    bm_box(bb.get("frame", 0.020), (2.75, 1.62, 1.45), (0.0, 0.0, 0.85))
    # Crimson Core-Fighter abdomen armor block
    bm_frustum(bb.get("red", 0.026), 2.95, 1.88, 3.26, 2.06, 1.12, (0.0, -0.02, 0.96))
    bm_box(bb.get("white", 0.020), (1.06, 0.26, 0.92), (0.0, -0.96, 0.96))
    # Exposed lateral chrome hydraulic abdominal pistons
    for side in (-1, 1):
        for py in (-0.42, 0.42):
            bm_tube(bb.get("chrome", 0.0, True, 40), (side * 1.48, py, 0.35), (side * 1.58, py, 1.58), 0.085, segs=12)
        bm_box(bb.get("white_alt", 0.016), (0.28, 1.12, 0.48), (side * 1.56, 0.0, 0.98))

    # Heroic Cobalt-Blue Armored Chest (multi-faceted Ver.Ka sweeps)
    bm_frustum(bb.get("blue", 0.032), 3.68, 2.24, 4.78, 2.66, 2.62, (0.0, 0.04, 2.86))
    for side in (-1, 1):
        # Swept left/right sculpted breast pods
        r_pod = (math.radians(-6.0), side * math.radians(4.0), side * math.radians(10.0))
        bm_frustum(bb.get("blue", 0.028), 1.68, 1.46, 1.86, 1.12, 2.18, (side * 1.42, -0.78, 2.82), shift_top=(0.0, 0.16), rot=r_pod)
        # Dual-tone dark slate-blue ribcage flank panels
        bm_frustum(bb.get("blue_alt", 0.022), 0.46, 1.82, 0.56, 2.02, 1.98, (side * 2.14, 0.12, 2.62), rot=(0.0, side * math.radians(12.0), 0.0))
        # Upper sloped pectoral armor plate
        bm_frustum(bb.get("blue", 0.024), 1.66, 1.24, 1.48, 0.92, 0.48, (side * 1.38, -0.50, 4.08), rot=(math.radians(20.0), side * math.radians(4.0), side * math.radians(7.0)))
        # Upper chest sensor slot bars
        bm_box(bb.get("yellow", 0.012), (0.76, 0.24, 0.20), (side * 1.36, -0.96, 3.88), (math.radians(18.0), 0.0, side * math.radians(8.0)))
        bm_box(bb.get("cavity", 0.0), (0.58, 0.16, 0.08), (side * 1.36, -1.04, 3.88), (math.radians(18.0), 0.0, side * math.radians(8.0)))

        # Iconic Twin Yellow Chest Intake Vents (4 slanted inner louver fins + glowing radiator core!)
        vx, vy, vz = side * 1.36, -1.46, 2.66
        v_rot = (math.radians(-8.0), 0.0, side * math.radians(10.0))
        # Outer thick yellow frame (4 perimeter bars)
        bm_box(bb.get("yellow", 0.016), (1.16, 0.42, 0.12), (vx, vy, vz + 0.42), v_rot)
        bm_box(bb.get("yellow", 0.016), (1.16, 0.42, 0.12), (vx, vy, vz - 0.42), v_rot)
        bm_box(bb.get("yellow", 0.016), (0.12, 0.42, 0.94), (vx - 0.52, vy, vz), v_rot)
        bm_box(bb.get("yellow", 0.016), (0.12, 0.42, 0.94), (vx + 0.52, vy, vz), v_rot)
        # Deep radiator backing & faint warm reactor glow strips
        bm_box(bb.get("cavity", 0.0), (0.96, 0.14, 0.76), (vx, vy + 0.12, vz), v_rot)
        bm_box(bb.get("vent_glow", 0.0), (0.86, 0.06, 0.62), (vx, vy + 0.08, vz), v_rot)
        for fin_z in (-0.25, -0.08, 0.09, 0.26):
            bm_box(bb.get("yellow", 0.008), (0.94, 0.28, 0.055), (vx, vy - 0.05, vz + fin_z), (math.radians(24.0), 0.0, side * math.radians(10.0)))

        # Exposed mechanical shoulder socket drums & gold rings
        bm_cyl(bb.get("frame", 0.0, True, 40), 0.66, 0.66, 0.88, 24, (side * 2.42, 0.04, 3.62), (0, math.pi * 0.5, 0))
        bm_cyl(bb.get("gold", 0.0, True, 40), 0.48, 0.48, 0.96, 20, (side * 2.42, 0.04, 3.62), (0, math.pi * 0.5, 0))
        # Iconic white shoulder-top tie-down straps / collar vents
        bm_box(bb.get("white_alt", 0.018), (0.48, 1.38, 0.24), (side * 1.98, 0.10, 4.18), (0.0, side * math.radians(-8.0), 0.0))

    # Central stepped RX-78 Red & White Cockpit Hatch
    bm_frustum(bb.get("blue_alt", 0.022), 1.18, 0.56, 1.06, 0.48, 2.55, (0.0, -1.26, 2.86))
    bm_frustum(bb.get("red", 0.022), 0.94, 0.54, 0.86, 0.42, 1.24, (0.0, -1.48, 2.26), shift_top=(0.0, -0.06))
    bm_frustum(bb.get("white", 0.022), 0.92, 0.48, 0.78, 0.36, 1.08, (0.0, -1.42, 3.44), shift_top=(0.0, 0.16))
    bm_box(bb.get("red", 0.014), (0.52, 0.18, 0.34), (0.0, -1.62, 2.98), (math.radians(-16.0), 0.0, 0.0))
    bm_box(bb.get("cavity", 0.0), (0.64, 0.12, 0.09), (0.0, -1.58, 3.84))

    # Iconic White Sculpted Collar Cowling framing the head
    bm_frustum(bb.get("white", 0.024), 2.18, 1.88, 1.98, 1.66, 0.42, (0.0, -0.02, 4.30))
    for side in (-1, 1):
        bm_frustum(bb.get("white", 0.022), 0.34, 1.64, 0.26, 1.42, 0.62, (side * 0.98, 0.06, 4.66), rot=(0.0, side * math.radians(14.0), 0.0))
        bm_box(bb.get("yellow", 0.012), (0.42, 0.26, 0.22), (side * 0.84, -0.84, 4.44), (math.radians(14.0), 0.0, side * math.radians(16.0)))
    bm_frustum(bb.get("white", 0.022), 1.92, 0.32, 1.72, 0.24, 0.68, (0.0, 0.86, 4.68), rot=(math.radians(-12.0), 0.0, 0.0))
    bm_box(bb.get("white_alt", 0.018), (1.32, 0.24, 0.22), (0.0, -0.86, 4.40), (math.radians(18.0), 0.0, 0.0))

    # Ribbed dark mechanical Neck column & twin pistons
    bm_cyl(bb.get("frame", 0.0, True, 40), 0.48, 0.44, 0.98, 22, (0.0, -0.04, 4.78))
    for rz in (4.54, 4.76, 4.98):
        bm_cyl(bb.get("white_alt", 0.0, True, 40), 0.54, 0.54, 0.08, 22, (0.0, -0.04, rz))
    for side in (-1, 1):
        bm_tube(bb.get("chrome", 0.0, True, 40), (side * 0.46, 0.26, 4.32), (side * 0.36, 0.14, 5.18), 0.065, segs=12)

    bb.flush()


def build_head(mats, col, head_rig):
    bb = BucketBuilder("Head", mats, col, head_rig)
    # Local z = world_z - 15.75 (head camera peak at hz = 2.28 -> world Z = 18.03 m)
    # Inner dark skull core & recessed matte-black eye cavity
    bm_box(bb.get("cavity", 0.0), (1.36, 1.38, 1.34), (0.0, -0.08, 0.96))
    bm_box(bb.get("cavity", 0.0), (1.16, 0.42, 0.34), (0.0, -0.68, 0.90))

    # Tapered white faceplate mask with twin recessed cooling mouth slits
    bm_frustum(bb.get("white", 0.018), 0.82, 0.48, 1.04, 0.56, 0.58, (0.0, -0.64, 0.56), shift_top=(0.0, -0.05))
    bm_frustum(bb.get("white", 0.014), 0.54, 0.20, 0.72, 0.24, 0.52, (0.0, -0.82, 0.58), shift_top=(0.0, -0.04))
    for sz, sw in ((0.60, 0.44), (0.46, 0.36)):
        bm_box(bb.get("cavity", 0.0), (sw, 0.10, 0.045), (0.0, -0.92, sz))
    # Iconic crimson-red trapezoidal chin guard
    bm_frustum(bb.get("red", 0.015), 0.34, 0.34, 0.48, 0.42, 0.28, (0.0, -0.78, 0.22), shift_top=(0.0, -0.04))

    # Twin sharply angled golden optical visor eyes
    for side in (-1, 1):
        e_rot = (math.radians(-6.0), side * math.radians(14.0), side * math.radians(16.0))
        bm_frustum(bb.get("eye", 0.006), 0.36, 0.12, 0.40, 0.12, 0.16, (side * 0.30, -0.82, 0.90), rot=e_rot)
        # Sharp inner black center bridge between the twin optics
    bm_box(bb.get("cavity", 0.0), (0.14, 0.24, 0.28), (0.0, -0.84, 0.90))

    # Sculpted multi-plate white helmet dome
    bm_frustum(bb.get("white", 0.026), 1.66, 1.88, 1.42, 1.64, 0.68, (0.0, 0.06, 1.38))
    bm_frustum(bb.get("white", 0.026), 1.42, 1.64, 1.02, 1.24, 0.34, (0.0, 0.10, 1.84))
    # Fierce angled brow overhang framing eyes
    for side in (-1, 1):
        bm_box(bb.get("white", 0.016), (0.64, 0.44, 0.16), (side * 0.34, -0.82, 1.12), (math.radians(10.0), side * math.radians(13.0), side * math.radians(15.0)))
        # Flared side cheek armor guards with vent notches
        c_rot = (math.radians(-5.0), side * math.radians(-10.0), side * math.radians(12.0))
        bm_frustum(bb.get("white", 0.022), 0.36, 1.48, 0.30, 1.68, 0.98, (side * 0.78, -0.02, 0.66), rot=c_rot)
        bm_frustum(bb.get("white", 0.018), 0.26, 0.62, 0.24, 0.56, 0.48, (side * 0.64, -0.64, 0.38), rot=(0.0, side * math.radians(-14.0), side * math.radians(28.0)))
        bm_box(bb.get("cavity", 0.0), (0.08, 0.36, 0.08), (side * 0.88, -0.44, 0.54), c_rot)
        bm_box(bb.get("cavity", 0.0), (0.08, 0.32, 0.08), (side * 0.88, -0.44, 0.38), c_rot)
        # Circular ear sensor ducts
        bm_cyl(bb.get("white_alt", 0.0, True, 40), 0.34, 0.30, 0.24, 20, (side * 0.88, 0.14, 0.96), (0, math.pi * 0.5, 0))
        bm_cyl(bb.get("frame", 0.0, True, 40), 0.21, 0.21, 0.28, 18, (side * 0.88, 0.14, 0.96), (0, math.pi * 0.5, 0))
        # Twin 60mm temple Vulcan gun pods
        bm_cyl(bb.get("yellow", 0.0, True, 40), 0.13, 0.11, 0.32, 16, (side * 0.48, -0.78, 1.48), (math.pi * 0.5, 0, side * math.radians(8.0)))
        bm_cyl(bb.get("cavity", 0.0, True), 0.075, 0.075, 0.36, 12, (side * 0.48, -0.80, 1.48), (math.pi * 0.5, 0, side * math.radians(8.0)))
        # Side secondary head fins
        bm_box(bb.get("white_alt", 0.012), (0.10, 0.92, 0.24), (side * 0.66, 0.28, 1.66), (math.radians(-8.0), side * math.radians(18.0), 0.0))

    # Rear helmet armored nape skirt
    bm_frustum(bb.get("white", 0.024), 1.62, 0.54, 1.48, 0.44, 0.88, (0.0, 0.84, 0.66), rot=(math.radians(14.0), 0.0, 0.0))
    bm_box(bb.get("white_alt", 0.016), (0.86, 0.18, 0.38), (0.0, 1.08, 0.56), (math.radians(14.0), 0.0, 0.0))

    # Towering central Mohawk main camera ridge (Z peak = 18.03 m)
    bm_frustum(bb.get("white", 0.020), 0.56, 1.88, 0.46, 1.68, 0.68, (0.0, 0.08, 1.94))
    bm_box(bb.get("cavity", 0.0), (0.38, 0.14, 0.34), (0.0, -0.82, 1.96))
    bm_box(bb.get("cam_lens", 0.006), (0.32, 0.10, 0.26), (0.0, -0.86, 1.96))
    bm_box(bb.get("cavity", 0.0), (0.36, 0.14, 0.28), (0.0, 0.96, 1.94))
    bm_box(bb.get("cam_lens", 0.006), (0.30, 0.10, 0.22), (0.0, 1.00, 1.94))

    # Crimson pentagonal forehead jewel & swept 3D faceted V-Fin crest
    jewel_pts = [(-0.18, -0.18), (0.18, -0.18), (0.24, 0.06), (0.0, 0.26), (-0.24, 0.06)]
    bm_extrude_2d(bb.get("red", 0.014), jewel_pts, 0.28, "XZ", (0.0, -0.96, 1.44), (math.radians(8.0), 0.0, 0.0))
    for side in (-1, 1):
        build_vfin_wing(bb.get("white", 0.008), side)

    bb.flush()

    # Soft additive-style optical bloom halos right in front of twin eyes
    for side in (-1, 1):
        bm_h = bmesh.new()
        bm_plane(bm_h, 0.82, 0.52, "XZ")
        make_obj(
            f"Head_EyeHalo_{'L' if side > 0 else 'R'}",
            bm_h,
            mats["eye_halo"],
            col,
            parent=head_rig,
            loc=(side * 0.30, -0.92, 0.90),
            rot=(0.0, 0.0, side * math.radians(14.0)),
            no_shadow=True,
        )


def build_arm(side, mats, col, torso_rig):
    tag = "L" if side > 0 else "R"
    sh_rig = make_empty(f"Shoulder_{tag}_Rig", col, torso_rig, loc=(side * 2.72, 0.04, 3.68))
    bb_u = BucketBuilder(f"UpperArm_{tag}", mats, col, sh_rig)

    # Multi-layered RX-78 chamfered shoulder pauldron
    px = side * 0.48
    bm_frustum(bb_u.get("white", 0.030), 1.92, 2.12, 1.66, 1.84, 1.72, (px, 0.0, 0.26))
    bm_box(bb_u.get("frame", 0.016), (1.72, 1.90, 0.26), (px, 0.0, -0.56))
    # Dual-tone light-gray outer corner cap & top ridge
    bm_frustum(bb_u.get("white_alt", 0.020), 1.24, 1.96, 1.08, 1.72, 0.22, (px + side * 0.14, 0.0, 1.12))
    bm_frustum(bb_u.get("white_alt", 0.018), 0.22, 1.48, 0.18, 1.32, 0.88, (px + side * 0.92, 0.0, 0.22), rot=(0.0, side * math.radians(-8.0), 0.0))
    # Recessed outer thruster vent slot + marker strip
    bm_box(bb_u.get("cavity", 0.0), (0.14, 0.84, 0.24), (px + side * 1.00, 0.0, -0.22))
    bm_box(bb_u.get("yellow", 0.008), (0.12, 0.72, 0.06), (px + side * 1.02, 0.0, -0.22))
    bm_box(bb_u.get("red", 0.010), (0.28, 0.42, 0.10), (px + side * 0.56, -0.68, 1.18))
    # Front/rear beveled pauldron panel stripes
    for py in (-1, 1):
        bm_box(bb_u.get("white_alt", 0.015), (1.16, 0.14, 0.42), (px, py * 1.00, 0.48))
        bm_box(bb_u.get("frame", 0.010), (0.56, 0.12, 0.16), (px + side * 0.16, py * 1.02, -0.26))

    # Inner shoulder ball & sleek rectangular-beveled bicep
    bm_sphere(bb_u.get("frame", 0.0, True), 0.56, 18, 12, (px * 0.75, 0.0, 0.0))
    bm_box(bb_u.get("frame", 0.014), (0.78, 0.82, 2.28), (px, 0.0, -1.26))
    bm_frustum(bb_u.get("white", 0.025), 1.04, 1.14, 1.12, 1.22, 1.82, (px, 0.0, -1.28))
    bm_box(bb_u.get("white_alt", 0.016), (1.10, 1.18, 0.34), (px, 0.0, -0.68))
    bb_u.flush()

    # Elbow Rig + Forearm + Articulated 5-Finger Hand
    el_rig = make_empty(f"Elbow_{tag}_Rig", col, sh_rig, loc=(px, 0.0, -2.52))
    bb_l = BucketBuilder(f"Forearm_{tag}", mats, col, el_rig)

    # Exposed dual-hinge elbow drum with copper-gold magnetic-coating discs
    bm_cyl(bb_l.get("frame", 0.0, True, 40), 0.46, 0.46, 1.12, 22, (0.0, 0.0, 0.0), (0, math.pi * 0.5, 0))
    bm_cyl(bb_l.get("gold", 0.0, True, 40), 0.27, 0.27, 1.20, 20, (0.0, 0.0, 0.0), (0, math.pi * 0.5, 0))
    bm_box(bb_l.get("frame", 0.014), (0.80, 0.86, 2.28), (0.0, 0.0, -1.22))

    # Tapered beveled RX-78 forearm gauntlet
    bm_frustum(bb_l.get("white", 0.026), 0.96, 1.02, 1.18, 1.28, 2.08, (0.0, 0.0, -1.24))
    bm_box(bb_l.get("white_alt", 0.016), (0.20, 0.72, 1.56), (side * 0.56, 0.0, -1.22))
    bm_box(bb_l.get("white_alt", 0.016), (0.58, 0.16, 1.42), (0.0, -0.58, -1.16))
    bm_box(bb_l.get("frame", 0.014), (0.34, 0.48, 0.62), (side * 0.62, 0.0, -1.08))
    # Wrist cuff collar
    bm_frustum(bb_l.get("frame", 0.014), 0.72, 0.74, 0.86, 0.88, 0.30, (0.0, 0.0, -2.36))

    # Articulated armored hand (palm + white guard + thumb + 4 segmented curled fingers)
    bm_box(bb_l.get("frame", 0.012), (0.48, 0.70, 0.56), (0.0, 0.0, -2.72))
    bm_box(bb_l.get("white", 0.014), (0.14, 0.66, 0.48), (side * 0.26, 0.0, -2.72))
    for i, fy in enumerate((-0.24, -0.08, 0.08, 0.24)):
        bm_box(bb_l.get("frame", 0.008), (0.16, 0.13, 0.32), (side * 0.10, fy, -3.12), (0.0, side * math.radians(18.0), 0.0))
        bm_box(bb_l.get("frame", 0.008), (0.28, 0.12, 0.15), (-side * 0.06, fy, -3.26))
    bm_box(bb_l.get("frame", 0.008), (0.18, 0.22, 0.30), (-side * 0.22, -0.34, -2.86), (math.radians(32.0), side * math.radians(-22.0), 0.0))
    bb_l.flush()

    if side > 0:
        build_shield(mats, col, el_rig)
    else:
        build_beam_rifle(mats, col, el_rig)
    return sh_rig, el_rig


def build_shield(mats, col, elbow_l_rig):
    # Mounted to left forearm; +X face is outer emblem side, angled forward toward -Y
    sh_mount = make_empty(
        "RX_Shield_Mount",
        col,
        elbow_l_rig,
        loc=(0.94, -0.16, -1.24),
        rot=(0.0, math.radians(5.0), math.radians(-26.0)),
    )
    bb = BucketBuilder("Shield", mats, col, sh_mount)

    # Classic hexagonal RX-78 coffin shield silhouette (in YZ plane, extruded along X)
    outer_pts = [
        (-1.26, 2.75),
        (1.26, 2.75),
        (1.42, 1.55),
        (1.16, -2.25),
        (0.0, -3.15),
        (-1.16, -2.25),
        (-1.42, 1.55),
    ]
    inner_pts = [
        (-0.96, 2.42),
        (0.96, 2.42),
        (1.10, 1.46),
        (0.88, -2.02),
        (0.0, -2.74),
        (-0.88, -2.02),
        (-1.10, 1.46),
    ]
    # Dark rear backing & structural truss bracing
    bm_extrude_2d(bb.get("frame", 0.020), inner_pts, 0.20, "YZ", (-0.16, 0.0, 0.0))
    for bz in (-1.4, -0.2, 1.0, 2.0):
        bm_box(bb.get("frame", 0.014), (0.18, 1.65, 0.16), (-0.28, 0.0, bz))
    bm_box(bb.get("frame", 0.016), (0.48, 0.52, 0.86), (-0.42, 0.05, 0.18))

    # Thick white beveled outer frame border
    bm_extrude_2d(bb.get("white", 0.032), outer_pts, 0.30, "YZ", (0.0, 0.0, 0.0))
    # Raised crimson armored inner plate with crisp central ridge
    bm_extrude_2d(bb.get("red", 0.026), inner_pts, 0.24, "YZ", (0.14, 0.0, 0.0))
    bm_frustum(bb.get("red", 0.020), 0.10, 0.90, 0.08, 0.42, 3.85, (0.28, 0.0, -0.32), rot=(0.0, 0.0, 0.0))

    # Upper recessed observation viewport slit
    bm_box(bb.get("white", 0.016), (0.18, 1.18, 0.48), (0.24, 0.0, 1.68))
    bm_box(bb.get("cavity", 0.0), (0.20, 0.92, 0.22), (0.26, 0.0, 1.68))

    # Iconic protruding beveled yellow Cross Emblem (+)
    bm_box(bb.get("yellow", 0.022), (0.22, 0.44, 2.28), (0.34, 0.0, -0.58))
    bm_box(bb.get("yellow", 0.022), (0.22, 1.56, 0.44), (0.34, 0.0, -0.18))
    bm_box(bb.get("white_alt", 0.010), (0.08, 0.32, 0.32), (0.42, 0.0, -0.18))
    bb.flush()


def build_beam_rifle(mats, col, elbow_r_rig):
    # BOWA XBR-M-79-07G Beam Rifle seated in right hand, pointing forward & downward (-Y, -Z)
    rf_mount = make_empty(
        "RX_BeamRifle_Mount",
        col,
        elbow_r_rig,
        loc=(-0.06, -0.12, -2.92),
        rot=(math.radians(32.0), math.radians(-4.0), math.radians(4.0)),
    )
    bb = BucketBuilder("BeamRifle", mats, col, rf_mount)

    # Pistol grip locked inside curled hand
    bm_box(bb.get("frame", 0.014), (0.26, 0.36, 0.72), (0.0, 0.05, 0.06), (math.radians(-14.0), 0.0, 0.0))
    # Main receiver housing extending forward along -Y
    bm_frustum(bb.get("backpack", 0.024), 0.54, 2.38, 0.46, 2.16, 0.76, (0.0, -0.78, 0.56))
    bm_box(bb.get("frame", 0.018), (0.62, 0.88, 0.52), (0.0, -0.35, 0.54))
    bm_box(bb.get("white_alt", 0.014), (0.64, 0.56, 0.30), (0.0, -1.25, 0.62))
    # Rear stock / energy capacitor pack
    bm_frustum(bb.get("backpack", 0.020), 0.46, 0.92, 0.40, 0.74, 0.64, (0.0, 0.76, 0.58))
    bm_cyl(bb.get("chrome", 0.0, True, 40), 0.16, 0.16, 0.24, 16, (0.0, 1.24, 0.62), (math.pi * 0.5, 0, 0))
    # Precision cylindrical barrel, cooling collar & flared muzzle tip
    bm_cyl(bb.get("backpack", 0.0, True, 40), 0.19, 0.17, 2.35, 22, (0.0, -2.96, 0.58), (math.pi * 0.5, 0, 0))
    bm_cyl(bb.get("frame", 0.0, True, 40), 0.25, 0.25, 0.52, 20, (0.0, -2.28, 0.58), (math.pi * 0.5, 0, 0))
    bm_cyl(bb.get("chrome", 0.0, True, 40), 0.12, 0.12, 0.95, 16, (0.0, -2.75, 0.34), (math.pi * 0.5, 0, 0))
    bm_cyl(bb.get("backpack", 0.0, True, 40), 0.24, 0.16, 0.42, 22, (0.0, -4.18, 0.58), (math.pi * 0.5, 0, 0))
    bm_cyl(bb.get("cavity", 0.0, True), 0.13, 0.13, 0.16, 16, (0.0, -4.38, 0.58), (math.pi * 0.5, 0, 0))
    # Iconic bright yellow cylindrical top optical targeting scope
    bm_box(bb.get("frame", 0.012), (0.20, 0.36, 0.36), (0.0, -0.78, 1.06))
    bm_cyl(bb.get("yellow", 0.0, True, 40), 0.24, 0.24, 0.86, 20, (0.0, -0.84, 1.32), (math.pi * 0.5, 0, 0))
    bm_cyl(bb.get("cam_lens", 0.0, True), 0.18, 0.18, 0.08, 18, (0.0, -1.28, 1.32), (math.pi * 0.5, 0, 0))
    # Folded white secondary side foregrip
    bm_box(bb.get("white_alt", 0.012), (0.58, 0.22, 0.18), (0.42, -1.86, 0.46), (0.0, 0.0, math.radians(-18.0)))
    bb.flush()


def build_backpack(mats, col, torso_rig):
    bp_rig = make_empty("Backpack_Rig", col, torso_rig, loc=(0.0, 1.52, 2.95))
    bb = BucketBuilder("Backpack", mats, col, bp_rig)

    # Dual-tone dark navy-slate armored housing
    bm_frustum(bb.get("backpack", 0.028), 3.04, 1.48, 2.74, 1.24, 2.76, (0.0, 0.18, 0.02))
    bm_frustum(bb.get("frame", 0.020), 1.32, 0.52, 1.12, 0.42, 2.26, (0.0, 0.84, 0.08))
    bm_box(bb.get("white_alt", 0.016), (0.86, 0.22, 0.54), (0.0, 1.06, 0.58))

    # Twin primary + twin compact outer angled vernier thruster bells
    for side in (-1, 1):
        bm_frustum(bb.get("backpack", 0.020), 0.94, 0.84, 0.78, 0.72, 0.56, (side * 0.86, 0.44, -1.16), rot=(math.radians(22.0), 0.0, 0.0))
        add_vernier_bell(bb, (side * 0.86, 0.56, -1.56), (math.radians(24.0), side * math.radians(4.0), 0.0), 0.26, 0.48, 0.72, with_glow=True)
        add_vernier_bell(bb, (side * 1.42, 0.36, -0.96), (math.radians(26.0), side * math.radians(16.0), 0.0), 0.14, 0.24, 0.38, with_glow=True)
        # Upper exhaust vents & cooling grates
        bm_box(bb.get("frame", 0.014), (0.58, 0.38, 0.46), (side * 0.72, 0.78, 0.92), (math.radians(-14.0), 0.0, 0.0))
        bm_box(bb.get("cavity", 0.0), (0.44, 0.14, 0.32), (side * 0.72, 0.96, 0.92), (math.radians(-14.0), 0.0, 0.0))

        # Dual Iconic Angled Beam Saber Hilts on top swivel brackets
        bm_box(bb.get("frame", 0.016), (0.48, 0.56, 0.64), (side * 1.18, 0.22, 1.38))
        sb_rot = (math.radians(-14.0), side * math.radians(11.0), 0.0)
        sb_base = Vector((side * 1.24, 0.24, 1.54))
        sb_m = xform(sb_base, sb_rot)
        bm_cyl(bb.get("white", 0.0, True, 40), 0.145, 0.145, 2.15, 20, sb_m @ Vector((0, 0, 1.05)), sb_rot)
        for gz in (0.42, 0.82, 1.56):
            bm_cyl(bb.get("frame", 0.0, True, 40), 0.165, 0.165, 0.09, 20, sb_m @ Vector((0, 0, gz)), sb_rot)
        # Stepped flared beam emitter collar & pink charge pip
        bm_cyl(bb.get("white_alt", 0.0, True, 40), 0.155, 0.215, 0.34, 20, sb_m @ Vector((0, 0, 2.22)), sb_rot)
        bm_cyl(bb.get("frame", 0.0, True, 40), 0.21, 0.17, 0.14, 20, sb_m @ Vector((0, 0, 2.42)), sb_rot)
        bm_cyl(bb.get("saber_pip", 0.0, True), 0.11, 0.11, 0.08, 16, sb_m @ Vector((0, 0, 2.48)), sb_rot)

    bb.flush()
    return bp_rig


def build_gundam(mats, col):
    root = make_empty("Gundam_Root", col, loc=(0.0, 0.0, 0.0))
    for side in (-1, 1):
        build_leg(side, mats, col, root)

    pelvis = make_empty("Pelvis_Rig", col, root, loc=(0.0, 0.0, 9.65))
    build_pelvis(mats, col, pelvis)

    torso = make_empty("Torso_Rig", col, pelvis, loc=(0.0, 0.0, 1.00))
    build_torso(mats, col, torso)

    head = make_empty("Head_Rig", col, torso, loc=(0.0, -0.05, 5.10))
    build_head(mats, col, head)

    sh_l, el_l = build_arm(+1, mats, col, torso)
    sh_r, el_r = build_arm(-1, mats, col, torso)
    backpack = build_backpack(mats, col, torso)

    return {
        "root": root,
        "pelvis": pelvis,
        "torso": torso,
        "head": head,
        "sh_l": sh_l,
        "el_l": el_l,
        "sh_r": sh_r,
        "el_r": el_r,
        "backpack": backpack,
    }


# ---------------------------------------------------------------------------
# Towering Maintenance Hangar Bay Architecture, Gantries & Props
# ---------------------------------------------------------------------------
def add_lattice_column(bm, x, y, z0, z1, wx, wy, bays, r_chord=0.14, r_brace=0.065):
    hx, hy = wx * 0.5, wy * 0.5
    corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    for cx, cy in corners:
        bm_tube(bm, (x + cx, y + cy, z0), (x + cx, y + cy, z1), r_chord, segs=6)
    dz = (z1 - z0) / bays
    for i in range(bays):
        za = z0 + i * dz
        zb = za + dz
        for k in range(4):
            a0 = (x + corners[k][0], y + corners[k][1], za)
            a1 = (x + corners[(k + 1) % 4][0], y + corners[(k + 1) % 4][1], za)
            b0 = (x + corners[k][0], y + corners[k][1], zb)
            b1 = (x + corners[(k + 1) % 4][0], y + corners[(k + 1) % 4][1], zb)
            bm_tube(bm, a0, a1, r_brace, segs=6)
            bm_tube(bm, a0, b1, r_brace * 0.85, segs=6)
            bm_tube(bm, a1, b0, r_brace * 0.85, segs=6)


def add_stencil_78(bm, x0, y, z0, scale=1.0):
    t = 0.24 * scale
    d = 0.08
    # Digit '7'
    bm_box(bm, (1.55 * scale, d, t), (x0 + 0.78 * scale, y, z0 + 2.20 * scale))
    bm_tube(bm, (x0 + 1.46 * scale, y, z0 + 2.15 * scale), (x0 + 0.42 * scale, y, z0), t * 0.56, segs=4)
    # Digit '8' (7-segment military stencil blocks)
    ox = x0 + 2.15 * scale
    w, h = 1.48 * scale, 2.20 * scale
    for sz in (0.0, h * 0.5, h):
        bm_box(bm, (w - t * 0.8, d, t), (ox + w * 0.5, y, z0 + sz))
    for sx in (0.0, w):
        for sz in (h * 0.25, h * 0.75):
            bm_box(bm, (t, d, h * 0.42), (ox + sx, y, z0 + sz))


def add_beacon(bb, pos, beacon_positions, phase_key="beacon_a", add_light=True):
    x, y, z = pos
    bm_cyl(bb.get("steel", 0.0, True, 40), 0.22, 0.26, 0.16, 12, (x, y, z - 0.08))
    bm_sphere(bb.get(phase_key, 0.0, True), 0.18, 14, 10, (x, y, z + 0.12))
    bm_cyl(bb.get("steel", 0.0, True, 40), 0.23, 0.23, 0.05, 12, (x, y, z + 0.28))
    if add_light:
        beacon_positions.append(((x, y, z + 0.16), phase_key))


def add_catwalk(bb, x0, x1, y0, y1, z, rail_sides=("inner",), support_wall_x=None):
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    wx, wy = abs(x1 - x0), abs(y1 - y0)
    bm_box(bb.get("steel", 0.015), (wx, wy, 0.22), (cx, cy, z - 0.11))
    # Cross ribs along walkway length
    if wy >= wx:
        steps = max(2, int(wy // 2.4))
        for i in range(steps + 1):
            yy = y0 + (y1 - y0) * (i / steps)
            bm_box(bb.get("steel", 0.0), (wx + 0.08, 0.14, 0.34), (cx, yy, z - 0.22))
            if support_wall_x is not None and i % 2 == 0:
                inner_x = x0 if abs(x0 - support_wall_x) > abs(x1 - support_wall_x) else x1
                bm_tube(bb.get("steel", 0.0), (support_wall_x, yy, z - 2.1), (inner_x, yy, z - 0.22), 0.09, segs=6)
    else:
        steps = max(2, int(wx // 2.6))
        for i in range(steps + 1):
            xx = x0 + (x1 - x0) * (i / steps)
            bm_box(bb.get("steel", 0.0), (0.14, wy + 0.08, 0.34), (xx, cy, z - 0.22))

    # Yellow kickboards, stanchion posts & double horizontal safety rails
    for rs in rail_sides:
        if rs in ("xmin", "xmax"):
            rx = x0 + 0.08 if rs == "xmin" else x1 - 0.08
            bm_box(bb.get("hazard", 0.0), (0.06, wy, 0.18), (rx, cy, z + 0.09))
            for hz in (0.62, 1.12):
                bm_tube(bb.get("steel", 0.0), (rx, y0, z + hz), (rx, y1, z + hz), 0.032, segs=6)
            n = max(2, int(wy // 2.2))
            for i in range(n + 1):
                yy = y0 + (y1 - y0) * (i / n)
                bm_tube(bb.get("steel", 0.0), (rx, yy, z), (rx, yy, z + 1.14), 0.035, segs=6)
        elif rs in ("ymin", "ymax"):
            ry = y0 + 0.08 if rs == "ymin" else y1 - 0.08
            bm_box(bb.get("hazard", 0.0), (wx, 0.06, 0.18), (cx, ry, z + 0.09))
            for hz in (0.62, 1.12):
                bm_tube(bb.get("steel", 0.0), (x0, ry, z + hz), (x1, ry, z + hz), 0.032, segs=6)
            n = max(2, int(wx // 2.2))
            for i in range(n + 1):
                xx = x0 + (x1 - x0) * (i / n)
                bm_tube(bb.get("steel", 0.0), (xx, ry, z), (xx, ry, z + 1.14), 0.035, segs=6)


def build_hangar(mats, col_struct, col_gantry, col_props):
    bb = BucketBuilder("Hangar", mats, col_struct)
    beacon_positions = []

    # 1. Main recessed damp-reflection hangar floor (Z = -0.38) & raised central octagonal launch deck (Z = 0.000)
    bm_box(bb.get("floor", 0.0), (40.0, 48.0, 0.40), (0.0, -6.5, -0.58))
    # Floor expansion trench grates
    for fx in (-12.5, -8.5, 8.5, 12.5):
        bm_box(bb.get("steel", 0.0), (0.45, 44.0, 0.08), (fx, -6.5, -0.36))
    for fy in (-20.0, -14.0, -8.0, 8.0, 12.0):
        bm_box(bb.get("steel", 0.0), (36.0, 0.45, 0.08), (0.0, fy, -0.36))

    # Central raised octagonal maintenance turntable pad (exact top surface at Z = 0.000)
    bm_cyl(bb.get("deck", 0.03, False), 7.65, 7.20, 0.40, segs=8, center=(0.0, 0.0, -0.20), rot=(0.0, 0.0, math.pi / 8.0))
    bm_cyl(bb.get("steel", 0.02, False), 5.60, 5.52, 0.04, segs=16, center=(0.0, 0.0, -0.022))
    # 8 perimeter hazard chevron strips & glowing floor guide LED inlays
    for i in range(8):
        ang = i * (math.pi / 4.0)
        rm = Matrix.Rotation(ang, 4, "Z")
        p_haz = rm @ Vector((0.0, -6.38, -0.004))
        bm_box(bb.get("hazard", 0.0), (3.45, 0.46, 0.012), p_haz, (0.0, 0.0, ang))
        for k in (-1.2, -0.4, 0.4, 1.2):
            ps = rm @ Vector((k, -6.38, 0.001))
            bm_box(bb.get("cavity", 0.0), (0.28, 0.48, 0.008), ps, (0.0, 0.0, ang + 0.45))
        p_led = rm @ Vector((0.0, -5.78, 0.002))
        bm_box(bb.get("floor_led", 0.0), (2.20, 0.14, 0.012), p_led, (0.0, 0.0, ang))
    # Radial turntable joint grooves & Gundam foot-lock restraint clamps
    for side in (-1, 1):
        bm_box(bb.get("steel", 0.025), (0.85, 2.25, 0.42), (side * 3.55, -0.25, 0.21))
        bm_box(bb.get("hazard", 0.015), (0.28, 1.85, 0.22), (side * 3.12, -0.25, 0.14))
        bm_tube(bb.get("chrome", 0.0, True, 40), (side * 3.45, -0.85, 0.28), (side * 2.95, -0.68, 0.18), 0.07, segs=10)
        bm_tube(bb.get("chrome", 0.0, True, 40), (side * 3.45, 0.35, 0.28), (side * 2.95, 0.22, 0.18), 0.07, segs=10)
        # Front ramp walkways stepping onto turntable
        bm_box(bb.get("floor_led", 0.0), (0.20, 12.0, 0.02), (side * 3.85, -13.6, -0.37))

    # 2. Monumental Back Blast Wall (Y = +13.6) with open square bay behind rotating Turbine (X in [-5.6, 5.6], Z in [9.2, 20.4])
    wy = 13.8
    bm_box(bb.get("wall", 0.0), (13.2, 1.4, 31.0), (-12.2, wy, 15.0))
    bm_box(bb.get("wall", 0.0), (13.2, 1.4, 31.0), (12.2, wy, 15.0))
    bm_box(bb.get("wall", 0.0), (12.0, 1.4, 9.6), (0.0, wy, 4.4))
    bm_box(bb.get("wall", 0.0), (12.0, 1.4, 10.2), (0.0, wy, 25.5))
    # Rear blast-door armored ribs & painted warning stripes
    for rx in (-15.0, -11.5, -8.0, 8.0, 11.5, 15.0):
        bm_box(bb.get("steel", 0.02), (0.65, 0.85, 30.0), (rx, wy - 0.72, 15.0))
    for rz in (5.2, 8.8, 20.8, 25.0):
        bm_box(bb.get("steel", 0.02), (37.0, 0.65, 0.72), (0.0, wy - 0.70, rz))
    bm_box(bb.get("orange", 0.0), (11.5, 0.10, 0.85), (-11.8, wy - 0.75, 6.8))
    bm_box(bb.get("orange", 0.0), (11.5, 0.10, 0.85), (11.8, wy - 0.75, 6.8))
    # Vertical cool bay light columns framing the turbine
    for side in (-1, 1):
        bm_box(bb.get("bay_light", 0.0), (0.34, 0.14, 18.0), (side * 6.85, wy - 0.82, 14.8))
        bm_box(bb.get("bay_light", 0.0), (0.28, 0.14, 21.0), (side * 13.4, wy - 0.82, 14.5))
    # Procedural geometric "78" stencil markings high on upper back wall
    add_stencil_78(bb.get("stencil", 0.0), 7.6, wy - 0.78, 21.6, scale=1.15)
    add_stencil_78(bb.get("stencil", 0.0), -11.8, wy - 0.78, 21.6, scale=1.15)

    # Rear Exhaust Turbine Circular Shroud Ring (center: X=0, Y=13.25, Z=14.8, R=5.65)
    tc_z = 14.8
    for i in range(24):
        a0 = i * (2.0 * math.pi / 24.0)
        sx = math.cos(a0) * 5.85
        sz = tc_z + math.sin(a0) * 5.85
        bm_box(bb.get("steel", 0.02), (1.72, 1.35, 0.92), (sx, 13.30, sz), (0.0, -a0 + math.pi * 0.5, 0.0))
    # Subtle glowing rim segments inside turbine throat
    for i in range(16):
        a0 = i * (2.0 * math.pi / 16.0)
        sx = math.cos(a0) * 5.25
        sz = tc_z + math.sin(a0) * 5.25
        bm_box(bb.get("turb_back", 0.0), (1.65, 0.24, 0.22), (sx, 13.85, sz), (0.0, -a0 + math.pi * 0.5, 0.0))

    # Enclosed side & far front walls (front wall at Y = -28.5 safely behind camera)
    for side in (-1, 1):
        bm_box(bb.get("wall", 0.0), (1.2, 46.0, 31.0), (side * 18.2, -6.5, 15.0))
    bm_box(bb.get("wall", 0.0), (38.0, 1.2, 31.0), (0.0, -29.0, 15.0))
    bm_box(bb.get("wall", 0.0), (38.0, 46.0, 1.0), (0.0, -6.5, 30.2))

    # 3. Heavy Side Structural Buttress Mega-Columns & Overhead Warren Roof Trusses
    col_ys = (-24.0, -16.5, -9.0, -1.5, 6.0, 12.6)
    for cy in col_ys:
        for side in (-1, 1):
            bx = side * 16.9
            bm_box(bb.get("steel", 0.025), (1.65, 1.35, 30.0), (bx, cy, 14.8))
            bm_box(bb.get("steel", 0.015), (2.25, 0.32, 29.0), (bx - side * 0.3, cy, 14.5))
            # Diagonal upper knee brace supporting roof truss
            bm_tube(bb.get("steel", 0.0), (bx - side * 0.7, cy, 21.5), (bx - side * 4.6, cy, 26.8), 0.22, segs=6)
            # Vertical industrial accent stripe
            bm_box(bb.get("hazard", 0.0), (0.12, 1.40, 1.6), (bx - side * 0.86, cy, 2.2))

        # Spanning Overhead Warren Roof Truss (Z = 26.8 to 29.4)
        bm_box(bb.get("steel", 0.015), (34.0, 0.48, 0.42), (0.0, cy, 26.8))
        bm_box(bb.get("steel", 0.015), (34.0, 0.48, 0.42), (0.0, cy, 29.3))
        n_tr = 10
        for k in range(n_tr):
            xa = -16.5 + k * (33.0 / n_tr)
            xb = xa + (33.0 / n_tr)
            za, zb = (26.8, 29.3) if k % 2 == 0 else (29.3, 26.8)
            bm_tube(bb.get("steel", 0.0), (xa, cy, za), (xb, cy, zb), 0.13, segs=6)
            bm_tube(bb.get("steel", 0.0), (xa, cy, 26.8), (xa, cy, 29.3), 0.11, segs=6)

    # Overhead longitudinal crane rails & bright amber-orange Bridge Crane (at Y = +6.6, Z = 24.4)
    for side in (-1, 1):
        bm_box(bb.get("steel", 0.02), (0.75, 42.0, 0.95), (side * 15.6, -6.5, 23.6))
    for gy in (5.6, 7.6):
        bm_box(bb.get("orange", 0.025), (32.0, 0.68, 1.25), (0.0, gy, 24.6))
    bm_box(bb.get("steel", 0.02), (3.8, 2.8, 0.85), (-6.8, 6.6, 25.4))
    bm_box(bb.get("hazard", 0.018), (1.3, 1.1, 0.65), (-6.8, 6.6, 19.6))
    for hx in (-7.2, -6.4):
        bm_tube(bb.get("cable", 0.0), (hx, 6.6, 25.0), (hx, 6.6, 19.8), 0.045, segs=6)

    # Recessed overhead cool fluorescent skylight banks
    for ly in (-12.8, -5.2, 2.2, 9.2):
        for lx in (-7.8, 7.8):
            bm_box(bb.get("steel", 0.0), (6.8, 2.4, 0.35), (lx, ly, 29.55))
            bm_box(bb.get("bay_light", 0.0), (6.1, 1.75, 0.12), (lx, ly, 29.36))

    # 4. Three-Tier Side Steel Hangar Catwalks & Rear High Connecting Bridges
    for side in (-1, 1):
        wall_x = side * 16.9
        x_in = side * 13.0
        x_out = side * 16.3
        xa, xb = (x_in, x_out) if side > 0 else (x_out, x_in)
        rail_in = "xmin" if side > 0 else "xmax"
        for tier_z in (4.5, 10.5, 16.2):
            add_catwalk(bb, xa, xb, -18.0, 12.2, tier_z, rail_sides=(rail_in,), support_wall_x=wall_x)
        # Angled steel inspection stairs between Tier 1 -> 2 -> 3 at Y = 6.0..11.2
        for z_lo, z_hi in ((4.5, 10.5), (10.5, 16.2)):
            sx = side * 13.7
            bm_tube(bb.get("steel", 0.0), (sx, 5.4, z_lo), (sx, 11.4, z_hi), 0.08, segs=6)
            bm_tube(bb.get("steel", 0.0), (sx + side * 1.1, 5.4, z_lo), (sx + side * 1.1, 11.4, z_hi), 0.08, segs=6)
            for st in range(1, 10):
                t = st / 10.0
                bm_box(bb.get("steel", 0.0), (1.05, 0.38, 0.06), (sx + side * 0.55, 5.4 + 6.0 * t, z_lo + (z_hi - z_lo) * t))

    # Rear connecting high bridges (Y = 10.2 to 12.6, behind Gundam)
    add_catwalk(bb, -13.0, 13.0, 10.2, 12.6, 8.6, rail_sides=("ymin",))
    add_catwalk(bb, -13.0, 13.0, 10.2, 12.6, 20.6, rail_sides=("ymin",))

    # Hangar perimeter caution beacons
    for side in (-1, 1):
        ph = "beacon_a" if side > 0 else "beacon_b"
        ph_alt = "beacon_b" if side > 0 else "beacon_a"
        add_beacon(bb, (side * 6.9, -4.8, 0.38), beacon_positions, ph, add_light=True)
        add_beacon(bb, (side * 12.8, -5.5, 11.65), beacon_positions, ph_alt, add_light=True)
        add_beacon(bb, (side * 12.8, 4.5, 17.35), beacon_positions, ph, add_light=True)
        add_beacon(bb, (side * 8.2, 10.2, 9.75), beacon_positions, ph_alt, add_light=False)
    bb.flush()

    # Soft rear turbine backlit diffuser disc (no shadow casting so spotlight beams slice through fan blades!)
    bm_td = bmesh.new()
    bm_cyl(bm_td, 5.35, 5.35, 0.12, 32, (0.0, 15.2, tc_z), (math.pi * 0.5, 0.0, 0.0))
    make_obj("Hangar_TurbineDiffuser", bm_td, mats["turb_back"], col_struct, no_shadow=True)

    # Spinning Rear Exhaust Turbine Rotor (12 pitched heavy industrial fan blades)
    turbine_rotor = make_empty("Turbine_Rotor", col_struct, loc=(0.0, 13.65, tc_z))
    bb_tr = BucketBuilder("TurbineBlades", mats, col_struct, turbine_rotor)
    bm_cyl(bb_tr.get("steel", 0.0, True, 40), 1.45, 1.15, 0.95, 24, (0.0, 0.0, 0.0), (math.pi * 0.5, 0.0, 0.0))
    bm_cyl(bb_tr.get("orange", 0.0, True, 40), 0.72, 0.62, 1.08, 18, (0.0, 0.0, 0.0), (math.pi * 0.5, 0.0, 0.0))
    for i in range(12):
        ang = i * (2.0 * math.pi / 12.0)
        rm = Matrix.Rotation(ang, 4, "Y")
        pos = rm @ Vector((3.20, 0.0, 0.0))
        b_mat = Matrix.Translation(pos) @ rm @ Matrix.Rotation(math.radians(28.0), 4, "X") @ Matrix.Diagonal((4.15, 0.16, 1.18, 1.0))
        bmesh.ops.create_cube(bb_tr.get("steel", 0.015), size=1.0, matrix=b_mat)
    bb_tr.flush()

    # 5. Towering Open-Lattice Vertical Gantry Truss Towers & Animated Retractable Service Bridges
    bb_gt = BucketBuilder("GantryTowers", mats, col_gantry)
    gantry_arms = {}
    for side in (-1, 1):
        tag = "L" if side > 0 else "R"
        tx, ty = side * 9.6, 3.2
        add_lattice_column(bb_gt.get("steel", 0.0), tx, ty, -0.38, 22.8, 1.95, 1.95, bays=10, r_chord=0.14, r_brace=0.065)
        bm_box(bb_gt.get("orange", 0.02), (2.45, 2.45, 0.65), (tx, ty, 0.0))
        bm_box(bb_gt.get("orange", 0.02), (2.35, 2.35, 0.52), (tx, ty, 22.95))
        # Structural tie-back bridge anchoring lattice tower to side catwalk wall
        for tz in (10.5, 16.2):
            bm_box(bb_gt.get("steel", 0.015), (3.8, 1.65, 0.34), (side * 11.4, ty, tz - 0.15))
        add_beacon(bb_gt, (tx, ty - 0.95, 23.35), beacon_positions, "beacon_a" if side < 0 else "beacon_b", add_light=True)

        # Draped catenary umbilical power cables hanging behind each tower
        for ci, (cz0, sag) in enumerate(((18.5, 3.4), (14.2, 2.8), (9.6, 2.2))):
            p_prev = None
            for s in range(13):
                u = s / 12.0
                cx = side * (9.6 + 6.4 * u)
                cy = 3.9 + 5.8 * u
                cz = cz0 - sag * 4.0 * u * (1.0 - u) - 1.2 * u
                p_cur = (cx, cy, cz)
                if p_prev is not None:
                    bm_tube(bb_gt.get("cable", 0.0), p_prev, p_cur, 0.11 - 0.015 * ci, segs=8)
                p_prev = p_cur

        # Animated Retractable Service Boarding Arms (slide smoothly outward along ±X!)
        arm_rig = make_empty(f"Gantry_Arm_{tag}", col_gantry, loc=(0.0, 0.0, 0.0))
        bb_a = BucketBuilder(f"GantryArm_{tag}", mats, col_gantry, arm_rig)
        for az, reach_in in ((6.2, 5.2), (12.6, 5.6), (17.0, 4.4)):
            ax0 = side * reach_in
            ax1 = side * 10.6
            mid_x = (ax0 + ax1) * 0.5
            span = abs(ax1 - ax0)
            bm_box(bb_a.get("steel", 0.016), (span, 1.48, 0.28), (mid_x, ty - 1.15, az))
            bm_box(bb_a.get("orange", 0.016), (0.38, 1.58, 0.44), (ax0, ty - 1.15, az + 0.04))
            # Open side-truss rails on each retractable bridge
            for ry in (ty - 1.82, ty - 0.48):
                bm_tube(bb_a.get("hazard", 0.0), (ax0, ry, az + 1.05), (ax1, ry, az + 1.05), 0.04, segs=6)
                for k in range(5):
                    px = ax0 + (ax1 - ax0) * (k / 4.0)
                    bm_tube(bb_a.get("steel", 0.0), (px, ry, az), (px, ry, az + 1.08), 0.038, segs=6)
                    if k < 4:
                        pxn = ax0 + (ax1 - ax0) * ((k + 1) / 4.0)
                        bm_tube(bb_a.get("steel", 0.0), (px, ry, az), (pxn, ry, az + 1.05), 0.026, segs=5)
            # Hydraulic retraction cylinder rod
            bm_tube(bb_a.get("chrome", 0.0, True, 40), (ax0 + side * 0.6, ty - 1.15, az - 0.34), (ax1 + side * 0.5, ty - 1.15, az - 0.34), 0.09, segs=10)
            # Tip beacon lamp
            bm_sphere(bb_a.get("beacon_a" if side > 0 else "beacon_b", 0.0, True), 0.14, 10, 8, (ax0, ty - 1.82, az + 1.24))
        bb_a.flush()
        gantry_arms[tag] = arm_rig
    bb_gt.flush()

    # 6. Scale-Selling Floor Industrial Props (~1.75 m human-scale reference)
    bb_p = BucketBuilder("HangarProps", mats, col_props)
    # Cargo containers & stacked crates along bay perimeter
    crate_specs = [
        ((-13.4, -8.5, 0.48), (2.4, 4.2, 1.72), "steel", 0.08),
        ((-13.2, -3.2, 0.32), (2.0, 2.4, 1.40), "orange", -0.14),
        ((-13.1, -3.2, 1.42), (1.5, 1.8, 0.85), "steel", 0.22),
        ((13.2, -9.2, 0.48), (2.3, 3.8, 1.72), "steel", -0.10),
        ((13.4, -4.0, 0.28), (1.9, 2.2, 1.32), "hazard", 0.18),
        ((10.8, 8.2, 0.52), (2.8, 2.2, 1.80), "steel", 0.05),
        ((-10.8, 8.0, 0.52), (2.6, 2.4, 1.80), "orange", -0.06),
    ]
    for pos, sz, mk, rz in crate_specs:
        bm_box(bb_p.get(mk, 0.025), sz, pos, (0.0, 0.0, rz))
        bm_box(bb_p.get("steel", 0.01), (sz[0] + 0.08, sz[1] * 0.14, sz[2] + 0.06), pos, (0.0, 0.0, rz))

    # Human-scale ground control terminal consoles & safety bollards near turntable rim
    for side in (-1, 1):
        cx, cy = side * 8.6, -7.8
        rot_c = (0.0, 0.0, side * math.radians(-32.0))
        bm_box(bb_p.get("steel", 0.018), (1.65, 0.88, 1.22), (cx, cy, 0.23), rot_c)
        bm_box(bb_p.get("floor_led", 0.0), (1.28, 0.08, 0.42), (cx, cy + 0.16, 1.02), (math.radians(-28.0), 0.0, rot_c[2]))
        # Safety bollards
        for by in (-11.2, -9.2, -6.2, -3.5):
            bx = side * 8.8
            bm_cyl(bb_p.get("hazard", 0.0, True, 40), 0.14, 0.12, 1.05, 12, (bx, by, 0.14))
            bm_cyl(bb_p.get("cavity", 0.0, True), 0.148, 0.148, 0.18, 12, (bx, by, 0.36))
        # Floor umbilical power cable conduits running toward turntable
        for off in (-0.28, 0.0, 0.28):
            bm_tube(bb_p.get("cable", 0.0), (side * 16.0, -1.8 + off, -0.26), (side * 7.2, -0.6 + off, -0.26), 0.095, segs=8)
            bm_tube(bb_p.get("cable", 0.0), (side * 15.8, 5.2 + off, -0.26), (side * 7.0, 3.0 + off, -0.26), 0.095, segs=8)

    # Compact mobile twin-head floodlight tripods near front launch-bay corners
    for side in (-1, 1):
        fx, fy = side * 10.6, -12.8
        bm_box(bb_p.get("orange", 0.02), (1.35, 1.85, 0.85), (fx, fy, 0.05))
        bm_tube(bb_p.get("chrome", 0.0, True, 40), (fx, fy, 0.45), (fx, fy, 3.85), 0.075, segs=10)
        bm_box(bb_p.get("steel", 0.015), (1.25, 0.36, 0.48), (fx, fy, 3.95), (math.radians(-26.0), 0.0, side * math.radians(38.0)))
        bm_box(bb_p.get("bay_light", 0.0), (1.05, 0.08, 0.34), (fx - side * 0.12, fy + 0.15, 3.96), (math.radians(-26.0), 0.0, side * math.radians(38.0)))
    bb_p.flush()

    return {
        "turbine_rotor": turbine_rotor,
        "gantry_l": gantry_arms["L"],
        "gantry_r": gantry_arms["R"],
        "beacon_positions": beacon_positions,
    }


# ---------------------------------------------------------------------------
# Layered Drifting Mist Planes & Volumetric-Style God-Ray Shafts
# ---------------------------------------------------------------------------
def build_atmosphere(mats, col_atmo):
    # Ground-hugging layered drifting steam/mist sheets (camera-ray only, zero shadows)
    mist_specs = [
        ("Mist_Cool_0", 30.0, 30.0, (0.0, -3.5, 0.24), 0.10, "mist_cool"),
        ("Mist_Cool_1", 32.0, 28.0, (-1.2, -1.0, 0.82), -0.45, "mist_cool"),
        ("Mist_Cool_2", 34.0, 30.0, (1.5, 1.5, 1.65), 0.72, "mist_cool"),
        ("Mist_Cool_3", 36.0, 32.0, (0.0, 3.2, 2.75), -0.25, "mist_cool"),
        ("Mist_Warm_0", 22.0, 22.0, (0.0, -4.5, 0.52), 0.35, "mist_warm"),
        ("Mist_Warm_1", 24.0, 20.0, (0.5, 0.8, 1.25), -0.82, "mist_warm"),
    ]
    for name, w, h, loc, rz, mk in mist_specs:
        bm = bmesh.new()
        bm_plane(bm, w, h, "XY")
        make_obj(name, bm, mats[mk], col_atmo, loc=loc, rot=(0.0, 0.0, rz), no_shadow=True)

    # Crossed slanted volumetric god-ray beam shafts (edge-faded smoothly with LayerWeight)
    ray_specs = [
        ("Ray_Turb_A", 11.5, 24.0, (-2.8, 6.2, 13.6), (math.radians(-28.0), math.radians(10.0), math.radians(-16.0))),
        ("Ray_Turb_B", 11.5, 24.0, (2.8, 6.2, 13.6), (math.radians(-28.0), math.radians(-10.0), math.radians(16.0))),
        ("Ray_Sky_L1", 8.5, 26.0, (-5.6, -1.8, 17.5), (math.radians(-10.0), math.radians(16.0), math.radians(22.0))),
        ("Ray_Sky_L2", 8.5, 26.0, (-5.6, -1.8, 17.5), (math.radians(-10.0), math.radians(16.0), math.radians(-34.0))),
        ("Ray_Sky_R1", 8.5, 26.0, (5.6, -1.2, 17.5), (math.radians(-10.0), math.radians(-16.0), math.radians(-22.0))),
        ("Ray_Sky_R2", 8.5, 26.0, (5.6, -1.2, 17.5), (math.radians(-10.0), math.radians(-16.0), math.radians(34.0))),
    ]
    for name, w, h, loc, rot in ray_specs:
        bm = bmesh.new()
        bm_plane(bm, w, h, "XZ")
        make_obj(name, bm, mats["godray"], col_atmo, loc=loc, rot=rot, no_shadow=True)


# ---------------------------------------------------------------------------
# Cinematic Hangar & Hero Mobile-Suit Lighting
# ---------------------------------------------------------------------------
def add_tracked_light(name, ltype, col, loc, target_obj, energy, color, **kwargs):
    ldata = bpy.data.lights.new(name, type=ltype)
    ldata.energy = energy
    ldata.color = color
    for k, v in kwargs.items():
        if hasattr(ldata, k):
            setattr(ldata, k, v)
    lobj = bpy.data.objects.new(name, ldata)
    col.objects.link(lobj)
    lobj.location = loc
    if target_obj is not None:
        con = lobj.constraints.new("TRACK_TO")
        con.target = target_obj
        con.track_axis = "TRACK_NEGATIVE_Z"
        con.up_axis = "UP_Y"
    return lobj, ldata


def build_lighting(rig, beacon_positions, col_light):
    tgt_mid = make_empty("Light_Target_Mid", col_light, loc=(0.0, 0.0, 10.6))
    tgt_head = make_empty("Light_Target_Head", col_light, loc=(0.0, -0.3, 15.8))

    # Hero cool-white front-right key spotlight
    _, key_l = add_tracked_light(
        "Key_Spot_Hero", "SPOT", col_light, (-11.2, -18.2, 22.0), tgt_mid, 3200.0, (0.87, 0.93, 1.0),
        spot_size=math.radians(56.0), spot_blend=0.45, shadow_soft_size=1.1,
    )
    # Tight upper-chest/head accent key spotlight for eye ignition & portrait reveal
    _, head_l = add_tracked_light(
        "Key_Spot_Head", "SPOT", col_light, (6.5, -12.5, 21.8), tgt_head, 600.0, (0.90, 0.95, 1.0),
        spot_size=math.radians(34.0), spot_blend=0.55, shadow_soft_size=0.65,
    )
    # Sculptural icy-cyan dual rim spotlights
    _, rim_l = add_tracked_light(
        "Rim_Spot_L", "SPOT", col_light, (13.6, 8.2, 20.6), tgt_mid, 14000.0, (0.42, 0.78, 1.0),
        spot_size=math.radians(58.0), spot_blend=0.42, shadow_soft_size=0.9,
    )
    _, rim_r = add_tracked_light(
        "Rim_Spot_R", "SPOT", col_light, (-13.6, 8.2, 20.6), tgt_mid, 14000.0, (0.42, 0.78, 1.0),
        spot_size=math.radians(58.0), spot_blend=0.42, shadow_soft_size=0.9,
    )
    # Dramatic rear turbine backlight slicing through the spinning fan blades!
    _, turb_l = add_tracked_light(
        "Turbine_BackSpot", "SPOT", col_light, (0.0, 16.6, 15.6), tgt_mid, 24000.0, (0.30, 0.68, 1.0),
        spot_size=math.radians(68.0), spot_blend=0.38, shadow_soft_size=0.35,
    )
    # Subtle cool front fill area light so deep frame crevices read crisply
    _, fill_l = add_tracked_light(
        "Fill_Area_Front", "AREA", col_light, (11.5, -19.5, 9.6), tgt_mid, 500.0, (0.68, 0.80, 1.0),
        shape="RECTANGLE", size=9.0, size_y=8.5, spread=math.radians(95.0),
    )
    # Warm amber-orange launch-pit up-lights kissing feet, shins, skirts & chin shadow
    pit_lights = []
    for side in (-1, 1):
        _, pl = add_tracked_light(
            f"Pit_WarmUp_{'L' if side > 0 else 'R'}", "AREA", col_light,
            (side * 6.8, -7.2, 0.35), tgt_mid, 1100.0, (1.0, 0.42, 0.10),
            shape="RECTANGLE", size=3.6, size_y=1.8, spread=math.radians(82.0),
        )
        pit_lights.append(pl)

    # 4 overhead hangar bay fluorescent area banks (staggered power-up sequence!)
    bay_areas = []
    for idx, (bx, by) in enumerate(((-7.5, -4.5), (7.5, -4.5), (-7.5, 3.8), (7.5, 3.8))):
        ldata = bpy.data.lights.new(f"Bay_Area_{idx}", type="AREA")
        ldata.energy = 280.0
        ldata.color = (0.76, 0.89, 1.0)
        ldata.shape = "RECTANGLE"
        ldata.size = 6.2
        ldata.size_y = 2.4
        if hasattr(ldata, "spread"):
            ldata.spread = math.radians(78.0)
        lobj = bpy.data.objects.new(f"Bay_Area_{idx}", ldata)
        col_light.objects.link(lobj)
        lobj.location = (bx, by, 28.8)
        bay_areas.append(ldata)

    # Micro golden point light parented in front of visor eyes for authentic cheek-armor glint
    eye_ldata = bpy.data.lights.new("Eye_Glint_Point", type="POINT")
    eye_ldata.energy = 0.0
    eye_ldata.color = (1.0, 0.74, 0.10)
    eye_ldata.shadow_soft_size = 0.08
    eye_lobj = bpy.data.objects.new("Eye_Glint_Point", eye_ldata)
    col_light.objects.link(eye_lobj)
    eye_lobj.parent = rig["head"]
    eye_lobj.location = (0.0, -1.10, 0.89)

    # Backpack thruster idle plasma bounce point light
    thr_ldata = bpy.data.lights.new("Thruster_Plasma_Point", type="POINT")
    thr_ldata.energy = 0.0
    thr_ldata.color = (0.18, 0.74, 1.0)
    thr_ldata.shadow_soft_size = 0.35
    thr_lobj = bpy.data.objects.new("Thruster_Plasma_Point", thr_ldata)
    col_light.objects.link(thr_lobj)
    thr_lobj.parent = rig["backpack"]
    thr_lobj.location = (0.0, 0.95, -1.95)

    # Pulsing warm orange hangar beacon point lights
    beacons_a, beacons_b = [], []
    for idx, (pos, ph_key) in enumerate(beacon_positions):
        bd = bpy.data.lights.new(f"Beacon_Pt_{idx}", type="POINT")
        bd.energy = 900.0
        bd.color = (1.0, 0.30, 0.025)
        bd.shadow_soft_size = 0.25
        bo = bpy.data.objects.new(f"Beacon_Pt_{idx}", bd)
        col_light.objects.link(bo)
        bo.location = pos
        (beacons_a if ph_key == "beacon_a" else beacons_b).append(bd)

    return {
        "key": key_l,
        "head": head_l,
        "rim_l": rim_l,
        "rim_r": rim_r,
        "turb": turb_l,
        "fill": fill_l,
        "pit": pit_lights,
        "bay_areas": bay_areas,
        "eye_pt": eye_ldata,
        "thr_pt": thr_ldata,
        "beacons_a": beacons_a,
        "beacons_b": beacons_b,
    }


# ---------------------------------------------------------------------------
# Camera & 240-Frame (10.0 s @ 24 fps) Dramatic Reveal Choreography
# ---------------------------------------------------------------------------
def build_camera(scene, col_light):
    cam_target = make_empty("Cam_Target", col_light, loc=(0.0, -0.2, 4.6))
    cam_data = bpy.data.cameras.new("Hero_Camera")
    cam_data.sensor_width = 36.0
    cam_data.lens = 36.0
    cam_data.clip_start = 0.2
    cam_data.clip_end = 250.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = cam_target
    cam_data.dof.aperture_fstop = 5.6

    cam_obj = bpy.data.objects.new("Hero_Camera", cam_data)
    col_light.objects.link(cam_obj)
    cam_obj.location = (-7.0, -11.8, 1.35)
    con = cam_obj.constraints.new("TRACK_TO")
    con.target = cam_target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    scene.camera = cam_obj
    return cam_obj, cam_data, cam_target


def animate_scene(rig, hangar, ctrl, lights, cam_obj, cam_data, cam_target):
    # 1. Sweeping low-angle orbital reveal camera (collision-free front bay hemisphere)
    cam_locs = [
        (1, (-7.0, -11.8, 1.35)),     # Ground-level towering feet/shins in mist
        (46, (5.8, -11.0, 6.2)),      # Low sweep upward past waist & cross shield
        (76, (4.3, -7.4, 13.5)),      # Dramatic upward 3/4 bust close-up (eye ignition!)
        (110, (-3.8, -7.9, 14.3)),    # Slow glide across face as head lifts & scans
        (156, (-11.2, -14.2, 9.6)),   # Sweeping pull-back highlighting beam rifle & gantries
        (196, (-6.8, -21.2, 4.1)),    # Descending low orbital wide arc
        (218, (0.0, -22.5, 3.4)),     # Symmetrical cathedral monument pass
        (240, (6.4, -21.6, 3.1)),     # Classic heroic low-angle Bandai box-art finale
    ]
    tgt_locs = [
        (1, (0.0, -0.3, 4.4)),
        (46, (0.3, -0.3, 10.6)),
        (76, (0.0, -0.65, 16.45)),
        (110, (0.0, -0.55, 16.05)),
        (156, (0.0, 0.1, 11.4)),
        (196, (0.0, 0.0, 9.6)),
        (218, (0.0, 0.0, 9.5)),
        (240, (0.0, 0.0, 9.4)),
    ]
    lens_keys = [
        (1, 36.0),
        (46, 40.0),
        (76, 52.0),
        (110, 48.0),
        (156, 29.0),
        (196, 22.0),
        (240, 20.5),
    ]
    kf_prop(cam_obj, "location", cam_locs)
    kf_prop(cam_target, "location", tgt_locs)
    kf_prop(cam_data, "lens", lens_keys)
    style_fcurves(cam_obj)
    style_fcurves(cam_target)
    style_fcurves(cam_data)

    # 2. RX-78-2 Heavy 60-Ton Mechanical Wake-Up Articulation (+X rot = tilt nose down)
    kf_prop(rig["head"], "rotation_euler", [
        (1, (math.radians(18.0), 0.0, math.radians(6.0))),
        (78, (math.radians(17.5), 0.0, math.radians(6.0))),
        (104, (math.radians(4.0), 0.0, math.radians(-11.0))),
        (134, (math.radians(2.5), 0.0, math.radians(8.0))),
        (172, (math.radians(3.0), 0.0, math.radians(0.0))),
        (240, (math.radians(2.0), 0.0, math.radians(4.0))),
    ])
    kf_prop(rig["torso"], "rotation_euler", [
        (1, (math.radians(4.5), 0.0, math.radians(-2.0))),
        (68, (math.radians(4.0), 0.0, math.radians(-2.0))),
        (128, (math.radians(-1.5), 0.0, math.radians(2.5))),
        (188, (math.radians(-1.0), 0.0, math.radians(0.0))),
        (240, (math.radians(-1.2), 0.0, math.radians(1.5))),
    ])
    # Subtle shoulder abduction (-side*ry moves arm outward) & elbow ready flexion (-rx = forward)
    kf_prop(rig["sh_l"], "rotation_euler", [
        (1, (math.radians(4.0), math.radians(-7.5), 0.0)),
        (64, (math.radians(4.0), math.radians(-7.5), 0.0)),
        (136, (math.radians(2.0), math.radians(-12.0), math.radians(3.0))),
        (240, (math.radians(1.5), math.radians(-12.5), math.radians(4.0))),
    ])
    kf_prop(rig["el_l"], "rotation_euler", [
        (1, (math.radians(-14.0), 0.0, math.radians(-6.0))),
        (140, (math.radians(-22.0), 0.0, math.radians(-10.0))),
        (240, (math.radians(-24.0), 0.0, math.radians(-11.0))),
    ])
    kf_prop(rig["sh_r"], "rotation_euler", [
        (1, (math.radians(5.0), math.radians(8.0), 0.0)),
        (64, (math.radians(5.0), math.radians(8.0), 0.0)),
        (136, (math.radians(-2.0), math.radians(12.5), math.radians(-3.0))),
        (240, (math.radians(-3.0), math.radians(13.0), math.radians(-4.0))),
    ])
    kf_prop(rig["el_r"], "rotation_euler", [
        (1, (math.radians(-22.0), math.radians(4.0), 0.0)),
        (140, (math.radians(-31.0), math.radians(6.0), 0.0)),
        (240, (math.radians(-33.0), math.radians(6.5), 0.0)),
    ])
    for k in ("head", "torso", "sh_l", "el_l", "sh_r", "el_r"):
        style_fcurves(rig[k])

    # 3. Retracting Gantry Service Bridges & Continuous Spinning Rear Exhaust Turbine
    kf_prop(hangar["gantry_l"], "location", [(1, (0.0, 0.0, 0.0)), (22, (0.0, 0.0, 0.0)), (134, (3.1, 0.0, 0.0)), (240, (3.1, 0.0, 0.0))])
    kf_prop(hangar["gantry_r"], "location", [(1, (0.0, 0.0, 0.0)), (22, (0.0, 0.0, 0.0)), (134, (-3.1, 0.0, 0.0)), (240, (-3.1, 0.0, 0.0))])
    style_fcurves(hangar["gantry_l"])
    style_fcurves(hangar["gantry_r"])

    kf_prop(hangar["turbine_rotor"], "rotation_euler", [(1, (0.0, 0.0, 0.0)), (240, (0.0, math.pi * 3.0, 0.0))])
    style_fcurves(hangar["turbine_rotor"], interp="LINEAR")

    # 4. Iconic Mid-Reveal Twin Optical Visor Eye Ignition (frames 72 -> 92 with crisp surge flash!)
    eye_mat, eye_s = ctrl["eye"]
    kf_socket(eye_s, [(1, 0.0), (71, 0.0), (75, 48.0), (79, 10.0), (88, 32.0), (240, 32.0)])
    style_fcurves(eye_mat.node_tree)

    halo_mat, h_gain = ctrl["halo_gain"]
    _, h_emit = ctrl["halo_emit"]
    kf_socket(h_gain, [(1, 0.0), (71, 0.0), (75, 0.62), (79, 0.16), (88, 0.28), (240, 0.28)])
    kf_socket(h_emit, [(1, 0.0), (71, 0.0), (75, 16.0), (88, 8.5), (240, 8.5)])
    style_fcurves(halo_mat.node_tree)

    kf_prop(lights["eye_pt"], "energy", [(1, 0.0), (71, 0.0), (75, 120.0), (79, 22.0), (88, 52.0), (240, 52.0)])
    style_fcurves(lights["eye_pt"])

    cam_mat, cam_s = ctrl["cam"]
    kf_socket(cam_s, [(1, 0.0), (79, 0.0), (85, 30.0), (94, 22.0), (240, 22.0)])
    style_fcurves(cam_mat.node_tree)

    vent_mat, vent_s = ctrl["vent"]
    kf_socket(vent_s, [(1, 0.0), (62, 0.0), (105, 3.8), (240, 4.2)])
    style_fcurves(vent_mat.node_tree)

    sab_mat, sab_s = ctrl["saber"]
    kf_socket(sab_s, [(1, 0.0), (118, 0.0), (146, 11.0), (240, 11.0)])
    style_fcurves(sab_mat.node_tree)

    thr_mat, thr_s = ctrl["thruster"]
    kf_socket(thr_s, [(1, 0.0), (154, 0.0), (186, 28.0), (214, 22.0), (240, 30.0)])
    style_fcurves(thr_mat.node_tree)
    kf_prop(lights["thr_pt"], "energy", [(1, 0.0), (154, 0.0), (188, 1900.0), (240, 2200.0)])
    style_fcurves(lights["thr_pt"])

    # 5. Hangar Power-Up Lighting Sweep & Pulsing Dual-Phase Warm Orange Caution Beacons
    kf_prop(lights["key"], "energy", [(1, 3400.0), (52, 5200.0), (108, 18500.0), (170, 29500.0), (240, 31000.0)])
    kf_prop(lights["head"], "energy", [(1, 450.0), (60, 1600.0), (96, 6200.0), (150, 4200.0), (240, 4800.0)])
    kf_prop(lights["rim_l"], "energy", [(1, 14000.0), (90, 22000.0), (180, 28000.0), (240, 28000.0)])
    kf_prop(lights["rim_r"], "energy", [(1, 14000.0), (90, 22000.0), (180, 28000.0), (240, 28000.0)])
    kf_prop(lights["turb"], "energy", [(1, 24000.0), (100, 34000.0), (185, 42000.0), (240, 42000.0)])
    kf_prop(lights["fill"], "energy", [(1, 450.0), (95, 1600.0), (175, 2900.0), (240, 3100.0)])
    for k in ("key", "head", "rim_l", "rim_r", "turb", "fill"):
        style_fcurves(lights[k])

    for pl in lights["pit"]:
        kf_prop(pl, "energy", [(1, 1250.0), (95, 1650.0), (190, 1450.0), (240, 1550.0)])
        style_fcurves(pl)

    # Staggered overhead bay fluorescent bank activation
    for idx, ba in enumerate(lights["bay_areas"]):
        t0 = 28 + idx * 18
        kf_prop(ba, "energy", [(1, 220.0), (t0, 260.0), (t0 + 6, 2600.0), (t0 + 10, 1400.0), (t0 + 16, 2350.0), (240, 2450.0)])
        style_fcurves(ba)

    bl_mat, bl_s = ctrl["bay_light"]
    kf_socket(bl_s, [(1, 2.5), (36, 3.5), (112, 14.0), (240, 15.0)])
    style_fcurves(bl_mat.node_tree)

    tb_mat, tb_s = ctrl["turb_back"]
    kf_socket(tb_s, [(1, 5.0), (100, 8.5), (185, 11.5), (240, 11.5)])
    style_fcurves(tb_mat.node_tree)

    fl_mat, fl_s = ctrl["floor_led"]
    kf_socket(fl_s, [(1, 2.2), (48, 5.5), (96, 12.0), (240, 14.0)])
    style_fcurves(fl_mat.node_tree)

    ray_mat, ray_s = ctrl["ray_gain"]
    kf_socket(ray_s, [(1, 0.055), (85, 0.095), (180, 0.115), (240, 0.11)])
    style_fcurves(ray_mat.node_tree)

    # Dual-phase pulsing warm orange caution beacons (every 12 frames = 0.5 s half-cycle)
    ba_mat, ba_sock = ctrl["beacon_a"]
    bb_mat, bb_sock = ctrl["beacon_b"]
    keys_a_mat, keys_b_mat = [], []
    keys_a_pt, keys_b_pt = [], []
    for f in range(1, FRAME_END + 1, 12):
        hi = (f // 12) % 2 == 0
        keys_a_mat.append((f, 30.0 if hi else 3.0))
        keys_b_mat.append((f, 3.0 if hi else 30.0))
        keys_a_pt.append((f, 1450.0 if hi else 120.0))
        keys_b_pt.append((f, 120.0 if hi else 1450.0))
    kf_socket(ba_sock, keys_a_mat)
    kf_socket(bb_sock, keys_b_mat)
    style_fcurves(ba_mat.node_tree)
    style_fcurves(bb_mat.node_tree)
    for bd in lights["beacons_a"]:
        kf_prop(bd, "energy", keys_a_pt)
        style_fcurves(bd)
    for bd in lights["beacons_b"]:
        kf_prop(bd, "energy", keys_b_pt)
        style_fcurves(bd)

    # 6. Drifting Hangar Floor Mist Animation
    mc_mat, mc_loc = ctrl["mist_cool_loc"]
    mw_mat, mw_loc = ctrl["mist_warm_loc"]
    kf_socket(mc_loc, [(1, (0.0, 0.0, 0.0)), (240, (0.95, -0.55, 0.0))])
    kf_socket(mw_loc, [(1, (0.0, 0.0, 0.0)), (240, (-0.75, 0.45, 0.0))])
    style_fcurves(mc_mat.node_tree, interp="LINEAR")
    style_fcurves(mw_mat.node_tree, interp="LINEAR")


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------
def main():
    base_dir = Path(__file__).resolve().parent
    blend_path = base_dir / "gundam.blend"
    render_dir = base_dir / "render"

    scene = reset_scene()
    configure_render(scene, render_dir)

    col_gundam = make_collection("Gundam")
    col_struct = make_collection("Hangar_Structure")
    col_gantry = make_collection("Hangar_Gantry")
    col_props = make_collection("Hangar_Props")
    col_atmo = make_collection("Atmosphere")
    col_light = make_collection("Lighting_Camera")

    mats, ctrl = build_materials()
    rig = build_gundam(mats, col_gundam)
    hangar = build_hangar(mats, col_struct, col_gantry, col_props)
    build_atmosphere(mats, col_atmo)
    lights = build_lighting(rig, hangar["beacon_positions"], col_light)
    cam_obj, cam_data, cam_target = build_camera(scene, col_light)

    animate_scene(rig, hangar, ctrl, lights, cam_obj, cam_data, cam_target)
    scene.frame_set(FRAME_START)

    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    print(f"[GUNDAM] Saved scene to {blend_path} | Output: {scene.render.filepath} | Device: {scene.cycles.device}")
    print("[GUNDAM] Suggested smoke-test keyframes: 1 (low feet/mist), 76 (eye ignition flash), 110 (head rise), 160 (rifle/gantry), 240 (full heroic reveal)")

    if "--render" in sys.argv:
        print(f"[GUNDAM] Rendering frames {FRAME_START}..{FRAME_END} @ {FPS} fps...")
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
