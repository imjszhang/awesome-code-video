"""Luxury 10-second (300 frames @ 30 fps) Obsidian Mirror-Pool Perfume Commercial.

Blender 5.2.1 procedural script:
  - Frames   1-75 : Glowing golden-amber drop falls into a calm obsidian mirror pool,
                    triggering expanding concentric ripple waves.
  - Frames  60-160: Sculpted 16-lobe crown splash & ballistic droplets erupt while an
                    architectural chamfered octagonal crystal flacon ascends.
  - Frames 135-240: Sweeping translucent golden-amber silk ribbons spiral organically
                    around the rising bottle without obstructing the front label.
  - Frames 220-300: Heavy brushed-gold magnetic cap levitates upward, atomizer depresses,
                    and luminous backlit mist droplets fan outward with air drag.

Usage:
  /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --python scene.py
  /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --python scene.py -- --render
"""

import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
import mathutils
from mathutils import Euler, Vector

FPS = 30
FRAME_START = 1
FRAME_END = 300
RES_X = 1280
RES_Y = 720
SAMPLES = 48

BASE_DIR = Path(__file__).resolve().parent
BLEND_PATH = BASE_DIR / "perfume.blend"
RENDER_DIR = BASE_DIR / "render"
RENDER_PREFIX = str(RENDER_DIR / "frame_")

RNG = random.Random(42)

ALLOWED_BSDF_SOCKETS = {
    "Base Color",
    "Metallic",
    "Roughness",
    "IOR",
    "Transmission Weight",
    "Emission Color",
    "Emission Strength",
}


# ---------------------------------------------------------------------------
# Core Scene, Animation & Material Helpers (Blender 5.2 Safe)
# ---------------------------------------------------------------------------

def clear_scene():
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for datablock_group in (
        bpy.data.meshes,
        bpy.data.curves,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.worlds,
        bpy.data.actions,
        bpy.data.images,
    ):
        for item in list(datablock_group):
            if item.users == 0:
                datablock_group.remove(item)
    for col in list(bpy.data.collections):
        if col != scene.collection:
            bpy.data.collections.remove(col)


def get_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(col)
    return col


def link_obj(obj, col=None):
    target = col or bpy.context.scene.collection
    if obj.name not in target.objects:
        target.objects.link(obj)
    return obj


def set_smooth(mesh, smooth=True):
    n = len(mesh.polygons)
    if n:
        mesh.polygons.foreach_set("use_smooth", [smooth] * n)
    mesh.update()


def iter_fcurves(anim_data):
    """Yield FCurves for both Blender 5.0+ slotted actions and legacy actions."""
    if not anim_data or not anim_data.action:
        return
    action = anim_data.action
    if hasattr(action, "fcurves"):
        yield from action.fcurves
        return
    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for bag in getattr(strip, "channelbags", ()):
                yield from bag.fcurves


def polish_fcurves(anim_data, interp="BEZIER", handle="AUTO_CLAMPED"):
    for fc in iter_fcurves(anim_data):
        is_vis = fc.data_path.endswith(("hide_render", "hide_viewport"))
        for kp in fc.keyframe_points:
            if is_vis:
                kp.interpolation = "CONSTANT"
            else:
                kp.interpolation = interp
                if interp == "BEZIER":
                    kp.handle_left_type = handle
                    kp.handle_right_type = handle
        fc.update()


def key_visibility(obj, visible_start, visible_end=None):
    """Keyframe render and viewport visibility cleanly with CONSTANT curves."""
    def _set(frame, hidden):
        obj.hide_render = hidden
        obj.hide_viewport = hidden
        obj.keyframe_insert("hide_render", frame=frame)
        obj.keyframe_insert("hide_viewport", frame=frame)

    if visible_start > FRAME_START:
        _set(FRAME_START, True)
        _set(visible_start - 1, True)
    _set(visible_start, False)
    if visible_end is not None and visible_end < FRAME_END:
        _set(visible_end, False)
        _set(visible_end + 1, True)


def aim_object(obj, target_pos):
    direction = Vector(target_pos) - obj.location
    if direction.length > 1e-6:
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def set_bsdf(bsdf, params):
    for sock, val in params.items():
        if sock in ALLOWED_BSDF_SOCKETS and sock in bsdf.inputs:
            bsdf.inputs[sock].default_value = val


def new_material(name):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    return mat, nt, out


def add_shadow_bypass(nt, surface_socket, out_node, tint=(0.95, 0.90, 0.80, 1.0)):
    """Bypass dark refractive shadows in Cycles so inner amber glows at 48 samples."""
    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (180, 260)
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    trans.location = (180, -180)
    trans.inputs["Color"].default_value = tint
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (410, 0)
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs[0])
    nt.links.new(surface_socket, mix.inputs[1])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out_node.inputs["Surface"])


def configure_render_and_cycles(scene):
    RENDER_DIR.mkdir(parents=True, exist_ok=True)

    scene.render.engine = "CYCLES"
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = FRAME_START
    scene.frame_end = FRAME_END
    scene.frame_step = 1
    scene.render.filepath = RENDER_PREFIX
    scene.render.use_file_extension = True
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.30

    img = scene.render.image_settings
    if hasattr(img, "media_type"):
        img.media_type = "IMAGE"
    img.file_format = "PNG"
    img.color_mode = "RGB"
    img.color_depth = "8"

    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass

    scene.cycles.max_bounces = 12
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 8
    scene.cycles.transmission_bounces = 10
    scene.cycles.transparent_max_bounces = 12
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.cycles.sample_clamp_direct = 10.0
    scene.cycles.sample_clamp_indirect = 5.0

    # Safely enable Metal GPU on macOS
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        if hasattr(prefs, "refresh_devices"):
            prefs.refresh_devices()
        else:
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

    # AgX color management
    scene.view_settings.view_transform = "AgX"
    for look_name in ("AgX - Punchy", "AgX - Medium High Contrast", "AgX - High Contrast", "None"):
        try:
            scene.view_settings.look = look_name
            break
        except Exception:
            continue
    scene.view_settings.exposure = 0.12
    scene.view_settings.gamma = 1.0


# ---------------------------------------------------------------------------
# Procedural Materials
# ---------------------------------------------------------------------------

def build_materials():
    mats = {}

    # 1. Obsidian mirror pool
    m, nt, out = new_material("ObsidianPool")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.008, 0.007, 0.011, 1.0),
        "Metallic": 0.40,
        "IOR": 1.50,
    })
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.65
    noise.inputs["Detail"].default_value = 3.0
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.30
    mr.inputs["From Max"].default_value = 0.70
    mr.inputs["To Min"].default_value = 0.008
    mr.inputs["To Max"].default_value = 0.019
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    if "Roughness" in bsdf.inputs:
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["pool"] = m

    # 2. Studio cyclorama obsidian wall
    m, nt, out = new_material("ObsidianCyclo")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.013, 0.010, 0.012, 1.0),
        "Metallic": 0.05,
        "Roughness": 0.54,
        "IOR": 1.45,
    })
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["cyclo"] = m

    # 3. Falling glowing golden-amber drop
    m, nt, out = new_material("AmberDrop")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (1.0, 0.64, 0.12, 1.0),
        "Metallic": 0.0,
        "Roughness": 0.018,
        "IOR": 1.49,
        "Transmission Weight": 0.92,
        "Emission Color": (1.0, 0.58, 0.10, 1.0),
        "Emission Strength": 5.5,
    })
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (1.0, 0.78, 0.32, 1.0))
    mats["drop"] = m
    mats["drop_bsdf"] = bsdf

    # 4. Drop incandescent heart
    m, nt, out = new_material("AmberDropCore")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (1.0, 0.88, 0.45, 1.0),
        "Roughness": 0.1,
        "Emission Color": (1.0, 0.76, 0.24, 1.0),
        "Emission Strength": 24.0,
    })
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["drop_core"] = m

    # 5. Sculpted crown splash liquid gold
    m, nt, out = new_material("CrownSplashAmber")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.98, 0.62, 0.14, 1.0),
        "Metallic": 0.06,
        "Roughness": 0.022,
        "IOR": 1.42,
        "Transmission Weight": 0.94,
        "Emission Color": (1.0, 0.56, 0.10, 1.0),
        "Emission Strength": 0.85,
    })
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.32
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.72, 0.22, 1.0)
    em.inputs["Strength"].default_value = 3.2
    mix_rim = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lw.outputs["Fresnel"], mix_rim.inputs[0])
    nt.links.new(bsdf.outputs["BSDF"], mix_rim.inputs[1])
    nt.links.new(em.outputs["Emission"], mix_rim.inputs[2])
    add_shadow_bypass(nt, mix_rim.outputs["Shader"], out, (1.0, 0.80, 0.38, 1.0))
    mats["splash"] = m
    mats["splash_bsdf"] = bsdf

    # 6. Crystal glass flacon (heavy optical lead crystal)
    m, nt, out = new_material("CrystalGlass")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.985, 0.975, 0.955, 1.0),
        "Metallic": 0.0,
        "Roughness": 0.011,
        "IOR": 1.54,
        "Transmission Weight": 1.0,
        "Emission Color": (0.0, 0.0, 0.0, 1.0),
        "Emission Strength": 0.0,
    })
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (0.96, 0.92, 0.84, 1.0))
    mats["crystal"] = m

    # 7. Inner glowing amber perfume liquid (vertical cognac-to-honey gradient)
    m, nt, out = new_material("AmberLiquidCore")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Metallic": 0.0,
        "Roughness": 0.025,
        "IOR": 1.38,
        "Transmission Weight": 0.86,
        "Emission Strength": 1.55,
    })
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    e0 = ramp.color_ramp.elements[0]
    e0.position = 0.08
    e0.color = (0.76, 0.22, 0.02, 1.0)
    e1 = ramp.color_ramp.elements[1]
    e1.position = 0.92
    e1.color = (1.0, 0.72, 0.18, 1.0)
    emid = ramp.color_ramp.elements.new(0.48)
    emid.color = (0.98, 0.46, 0.05, 1.0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    if "Base Color" in bsdf.inputs:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (1.0, 0.66, 0.20, 1.0))
    mats["liquid"] = m

    # 8. Quartz dip tube
    m, nt, out = new_material("DipTubeQuartz")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.96, 0.92, 0.84, 1.0),
        "Roughness": 0.08,
        "IOR": 1.46,
        "Transmission Weight": 0.90,
    })
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (0.98, 0.94, 0.86, 1.0))
    mats["diptube"] = m

    # 9. Brushed champagne gold (anisotropic noise-stretched grain)
    m, nt, out = new_material("BrushedGold")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Metallic": 0.98,
        "IOR": 1.50,
    })
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (3.5, 3.5, 92.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 6.5
    noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.65
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.25
    mr.inputs["From Max"].default_value = 0.75
    mr.inputs["To Min"].default_value = 0.14
    mr.inputs["To Max"].default_value = 0.27
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = (0.76, 0.54, 0.19, 1.0)
    ramp.color_ramp.elements[1].position = 0.74
    ramp.color_ramp.elements[1].color = (0.97, 0.80, 0.40, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    if "Roughness" in bsdf.inputs:
        nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])
    if "Base Color" in bsdf.inputs:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["gold"] = m

    # 10. Satin dark obsidian trim & embossed label lettering
    m, nt, out = new_material("ObsidianTrim")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (0.018, 0.014, 0.012, 1.0),
        "Metallic": 0.45,
        "Roughness": 0.22,
        "IOR": 1.52,
    })
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["obsidian_trim"] = m

    # 11. Translucent golden-amber silk ribbon (hero)
    def _make_silk(name, base_col, em_col, em_str, center_alpha, tint):
        ms, nts, outs = new_material(name)
        b = nts.nodes.new("ShaderNodeBsdfPrincipled")
        set_bsdf(b, {
            "Metallic": 0.28,
            "IOR": 1.48,
            "Transmission Weight": 0.65,
            "Emission Color": em_col,
            "Emission Strength": em_str,
        })
        tcs = nts.nodes.new("ShaderNodeTexCoord")
        mps = nts.nodes.new("ShaderNodeMapping")
        mps.inputs["Scale"].default_value = (24.0, 2.5, 2.5)
        ns = nts.nodes.new("ShaderNodeTexNoise")
        ns.inputs["Scale"].default_value = 4.5
        ns.inputs["Detail"].default_value = 5.0
        mrs = nts.nodes.new("ShaderNodeMapRange")
        mrs.inputs["From Min"].default_value = 0.25
        mrs.inputs["From Max"].default_value = 0.75
        mrs.inputs["To Min"].default_value = 0.13
        mrs.inputs["To Max"].default_value = 0.28
        rs = nts.nodes.new("ShaderNodeValToRGB")
        rs.color_ramp.elements[0].position = 0.25
        rs.color_ramp.elements[0].color = (base_col[0] * 0.80, base_col[1] * 0.66, base_col[2] * 0.55, 1.0)
        rs.color_ramp.elements[1].position = 0.78
        rs.color_ramp.elements[1].color = base_col
        nts.links.new(tcs.outputs["Generated"], mps.inputs["Vector"])
        nts.links.new(mps.outputs["Vector"], ns.inputs["Vector"])
        nts.links.new(ns.outputs["Fac"], mrs.inputs["Value"])
        nts.links.new(ns.outputs["Fac"], rs.inputs["Fac"])
        if "Roughness" in b.inputs:
            nts.links.new(mrs.outputs["Result"], b.inputs["Roughness"])
        if "Base Color" in b.inputs:
            nts.links.new(rs.outputs["Color"], b.inputs["Base Color"])

        lws = nts.nodes.new("ShaderNodeLayerWeight")
        lws.inputs["Blend"].default_value = 0.42
        fac_ramp = nts.nodes.new("ShaderNodeValToRGB")
        fac_ramp.color_ramp.elements[0].position = 0.0
        fac_ramp.color_ramp.elements[0].color = (center_alpha, center_alpha, center_alpha, 1.0)
        fac_ramp.color_ramp.elements[1].position = 0.85
        fac_ramp.color_ramp.elements[1].color = (0.97, 0.97, 0.97, 1.0)
        trs = nts.nodes.new("ShaderNodeBsdfTransparent")
        trs.inputs["Color"].default_value = tint
        mix_silk = nts.nodes.new("ShaderNodeMixShader")
        nts.links.new(lws.outputs["Facing"], fac_ramp.inputs["Fac"])
        nts.links.new(fac_ramp.outputs["Color"], mix_silk.inputs[0])
        nts.links.new(trs.outputs["BSDF"], mix_silk.inputs[1])
        nts.links.new(b.outputs["BSDF"], mix_silk.inputs[2])
        add_shadow_bypass(nts, mix_silk.outputs["Shader"], outs, tint)
        return ms

    mats["silk_hero"] = _make_silk(
        "AmberSilkHero",
        base_col=(1.0, 0.68, 0.16, 1.0),
        em_col=(1.0, 0.56, 0.10, 1.0),
        em_str=1.55,
        center_alpha=0.40,
        tint=(1.0, 0.78, 0.34, 1.0),
    )
    mats["silk_wisp"] = _make_silk(
        "AmberSilkWisp",
        base_col=(1.0, 0.82, 0.36, 1.0),
        em_col=(1.0, 0.70, 0.22, 1.0),
        em_str=3.10,
        center_alpha=0.48,
        tint=(1.0, 0.86, 0.50, 1.0),
    )

    # 12. Luminous mist droplets (warm gold + sparkling champagne crystal)
    m, nt, out = new_material("MistGoldGlow")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (1.0, 0.84, 0.46, 1.0),
        "Roughness": 0.03,
        "IOR": 1.38,
        "Transmission Weight": 0.85,
        "Emission Color": (1.0, 0.76, 0.30, 1.0),
        "Emission Strength": 12.0,
    })
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (1.0, 0.90, 0.65, 1.0))
    mats["mist_gold"] = m

    m, nt, out = new_material("MistCrystalSpark")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_bsdf(bsdf, {
        "Base Color": (1.0, 0.95, 0.84, 1.0),
        "Roughness": 0.015,
        "IOR": 1.44,
        "Transmission Weight": 0.92,
        "Emission Color": (1.0, 0.88, 0.64, 1.0),
        "Emission Strength": 20.0,
    })
    add_shadow_bypass(nt, bsdf.outputs["BSDF"], out, (1.0, 0.96, 0.88, 1.0))
    mats["mist_spark"] = m

    # 13. Soft edge-faded backlit golden aerosol vapor plume
    m, nt, out = new_material("AmberVaporPlume")
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.50
    inv = nt.nodes.new("ShaderNodeMapRange")
    inv.inputs["From Min"].default_value = 0.0
    inv.inputs["From Max"].default_value = 1.0
    inv.inputs["To Min"].default_value = 1.0
    inv.inputs["To Max"].default_value = 0.0
    pw = nt.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 3.2

    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    z_ramp = nt.nodes.new("ShaderNodeValToRGB")
    z_ramp.color_ramp.elements[0].position = 0.0
    z_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    z_ramp.color_ramp.elements[1].position = 1.0
    z_ramp.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    zm1 = z_ramp.color_ramp.elements.new(0.14)
    zm1.color = (1.0, 1.0, 1.0, 1.0)
    zm2 = z_ramp.color_ramp.elements.new(0.55)
    zm2.color = (0.58, 0.58, 0.58, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.2
    noise.inputs["Detail"].default_value = 5.0
    nmr = nt.nodes.new("ShaderNodeMapRange")
    nmr.inputs["From Min"].default_value = 0.28
    nmr.inputs["From Max"].default_value = 0.78
    nmr.inputs["To Min"].default_value = 0.35
    nmr.inputs["To Max"].default_value = 1.0

    mul1 = nt.nodes.new("ShaderNodeMath")
    mul1.operation = "MULTIPLY"
    mul2 = nt.nodes.new("ShaderNodeMath")
    mul2.operation = "MULTIPLY"
    mul_op = nt.nodes.new("ShaderNodeMath")
    mul_op.operation = "MULTIPLY"
    mul_op.inputs[1].default_value = 0.0  # Animated opacity driver

    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.78, 0.36, 1.0)
    em.inputs["Strength"].default_value = 1.95
    mix = nt.nodes.new("ShaderNodeMixShader")

    nt.links.new(lw.outputs["Facing"], inv.inputs["Value"])
    nt.links.new(inv.outputs["Result"], pw.inputs[0])
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], z_ramp.inputs["Fac"])
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], nmr.inputs["Value"])
    nt.links.new(pw.outputs["Value"], mul1.inputs[0])
    nt.links.new(z_ramp.outputs["Color"], mul1.inputs[1])
    nt.links.new(mul1.outputs["Value"], mul2.inputs[0])
    nt.links.new(nmr.outputs["Result"], mul2.inputs[1])
    nt.links.new(mul2.outputs["Value"], mul_op.inputs[0])
    nt.links.new(mul_op.outputs["Value"], mix.inputs[0])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    mats["vapor"] = m
    mats["vapor_opacity"] = mul_op.inputs[1]

    return mats


# ---------------------------------------------------------------------------
# Geometry Utility Builders
# ---------------------------------------------------------------------------

def oct_ring(hx, hy, c, z):
    """Counter-clockwise 8-vertex elongated emerald-cut octagonal ring."""
    c = min(c, hx * 0.85, hy * 0.85)
    return [
        (hx - c, -hy, z),
        (hx, -hy + c, z),
        (hx, hy - c, z),
        (hx - c, hy, z),
        (-hx + c, hy, z),
        (-hx, hy - c, z),
        (-hx, -hy + c, z),
        (-hx + c, -hy, z),
    ]


def circle_ring(radius, z, segs=48):
    return [
        (radius * math.cos(2.0 * math.pi * i / segs),
         radius * math.sin(2.0 * math.pi * i / segs),
         z)
        for i in range(segs)
    ]


def loft_rings(bm, rings, cap_bottom=True, cap_top=True, flip=False):
    bm_rings = [[bm.verts.new(p) for p in ring] for ring in rings]
    n = len(bm_rings[0])
    faces = []
    for r in range(len(bm_rings) - 1):
        a, b = bm_rings[r], bm_rings[r + 1]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((a[i], a[j], b[j], b[i])))
    if cap_bottom:
        faces.append(bm.faces.new(list(reversed(bm_rings[0]))))
    if cap_top:
        faces.append(bm.faces.new(bm_rings[-1]))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    if flip:
        bmesh.ops.reverse_faces(bm, faces=faces)
    return bm_rings, faces


def load_luxury_font():
    candidates = (
        "/System/Library/Fonts/Supplemental/Didot.ttc",
        "/System/Library/Fonts/Supplemental/Bodoni 72.ttc",
        "/System/Library/Fonts/Supplemental/Baskerville.ttc",
        "/System/Library/Fonts/Supplemental/Optima.ttc",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/System/Library/Fonts/Palatino.ttc",
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return bpy.data.fonts.load(path)
            except Exception:
                continue
    return None


# ---------------------------------------------------------------------------
# Environment: World, Obsidian Mirror Pool & Cyclorama
# ---------------------------------------------------------------------------

def build_studio(scene, mats, col):
    world = bpy.data.worlds.new("ObsidianStudioWorld")
    scene.world = world
    if world.node_tree is None and hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.004, 0.004, 0.007, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Polar radial disc pool for alias-free concentric ripple rings
    n_rings, n_segs, r_max = 140, 128, 20.0
    bm = bmesh.new()
    center = bm.verts.new((0.0, 0.0, 0.0))
    ring_verts = []
    for i in range(n_rings):
        t = i / (n_rings - 1)
        r = 0.032 + (r_max - 0.032) * (t ** 1.72)
        ring_verts.append([
            bm.verts.new((
                r * math.cos(2.0 * math.pi * s / n_segs),
                r * math.sin(2.0 * math.pi * s / n_segs),
                0.0,
            ))
            for s in range(n_segs)
        ])
    for s in range(n_segs):
        sn = (s + 1) % n_segs
        bm.faces.new((center, ring_verts[0][s], ring_verts[0][sn]))
    for i in range(n_rings - 1):
        a, b = ring_verts[i], ring_verts[i + 1]
        for s in range(n_segs):
            sn = (s + 1) % n_segs
            bm.faces.new((a[s], b[s], b[sn], a[sn]))

    pool_mesh = bpy.data.meshes.new("ObsidianPoolMesh")
    bm.to_mesh(pool_mesh)
    bm.free()
    set_smooth(pool_mesh, True)
    pool_obj = link_obj(bpy.data.objects.new("ObsidianMirrorPool", pool_mesh), col)
    pool_obj.data.materials.append(mats["pool"])

    # Three layered concentric WAVE modifiers synced to drop impact & bottle emergence
    wave_specs = [
        ("RipplePrimary", 41.0, 0.115, 0.58, 2.3, 15.5,
         [(1, 0.0), (40, 0.0), (46, 0.072), (72, 0.050), (125, 0.030), (205, 0.013), (300, 0.006)]),
        ("RippleFine", 44.0, 0.088, 0.25, 3.1, 11.5,
         [(1, 0.0), (43, 0.0), (50, 0.028), (82, 0.017), (155, 0.008), (300, 0.003)]),
        ("RippleEmerge", 64.0, 0.102, 0.50, 2.1, 14.5,
         [(1, 0.0), (63, 0.0), (80, 0.058), (118, 0.040), (185, 0.016), (300, 0.006)]),
    ]
    for name, t_off, spd, width, narrow, falloff, h_keys in wave_specs:
        mod = pool_obj.modifiers.new(name=name, type="WAVE")
        mod.use_x = True
        mod.use_y = True
        mod.use_cyclic = True
        mod.start_position_x = 0.0
        mod.start_position_y = 0.0
        mod.time_offset = t_off
        mod.lifetime = 0.0
        mod.speed = spd
        mod.width = width
        mod.narrowness = narrow
        mod.falloff_radius = falloff
        for frame, h_val in h_keys:
            mod.height = h_val
            mod.keyframe_insert("height", frame=frame)
    polish_fcurves(pool_obj.animation_data)

    # Curved obsidian studio cyclorama wall behind pool
    bm = bmesh.new()
    segs_arc, segs_z, rad = 64, 14, 14.0
    arc_rings = []
    for iz in range(segs_z):
        vz = iz / (segs_z - 1)
        z = -0.3 + 12.5 * vz
        r_cur = rad - (0.9 * (1.0 - vz) ** 2.6)
        row = []
        for ia in range(segs_arc):
            ang = math.radians(-15.0 + 210.0 * ia / (segs_arc - 1))
            row.append(bm.verts.new((r_cur * math.cos(ang), r_cur * math.sin(ang), z)))
        arc_rings.append(row)
    for iz in range(segs_z - 1):
        for ia in range(segs_arc - 1):
            bm.faces.new((
                arc_rings[iz][ia],
                arc_rings[iz][ia + 1],
                arc_rings[iz + 1][ia + 1],
                arc_rings[iz + 1][ia],
            ))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    cyclo_mesh = bpy.data.meshes.new("CycloramaMesh")
    bm.to_mesh(cyclo_mesh)
    bm.free()
    set_smooth(cyclo_mesh, True)
    cyclo_obj = link_obj(bpy.data.objects.new("StudioCyclorama", cyclo_mesh), col)
    cyclo_obj.data.materials.append(mats["cyclo"])
    return pool_obj


# ---------------------------------------------------------------------------
# Beat 1 (Frames 1-75): Glowing Golden-Amber Drop & Impact Recoil
# ---------------------------------------------------------------------------

def make_teardrop_mesh(name, radius=0.145, bottom=-0.145, top=0.255, n_u=36, n_v=26):
    bm = bmesh.new()
    v_bot = bm.verts.new((0.0, 0.0, bottom))
    v_top = bm.verts.new((0.0, 0.0, top))
    rings = []
    for iv in range(1, n_v):
        t = iv / n_v
        z = bottom + (top - bottom) * t
        # Smooth pear/teardrop profile: plump lower belly tapering gracefully upward
        env = math.sin(math.pi * t) * ((1.0 - t) ** 0.58) * 1.48
        r = radius * max(env, 0.002)
        rings.append([
            bm.verts.new((
                r * math.cos(2.0 * math.pi * iu / n_u),
                r * math.sin(2.0 * math.pi * iu / n_u),
                z,
            ))
            for iu in range(n_u)
        ])
    for iu in range(n_u):
        iun = (iu + 1) % n_u
        bm.faces.new((v_bot, rings[0][iun], rings[0][iu]))
        bm.faces.new((v_top, rings[-1][iu], rings[-1][iun]))
    for iv in range(len(rings) - 1):
        a, b = rings[iv], rings[iv + 1]
        for iu in range(n_u):
            iun = (iu + 1) % n_u
            bm.faces.new((a[iu], a[iun], b[iun], b[iu]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    set_smooth(mesh, True)
    return mesh


def build_falling_drop(mats, col):
    drop_mesh = make_teardrop_mesh("AmberDropMesh", radius=0.15, bottom=-0.145, top=0.275)
    drop_obj = link_obj(bpy.data.objects.new("AmberHeroDrop", drop_mesh), col)
    drop_obj.data.materials.append(mats["drop"])

    # Glowing inner heart for jewel-like depth
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.058)
    core_mesh = bpy.data.meshes.new("AmberDropCoreMesh")
    bm.to_mesh(core_mesh)
    bm.free()
    set_smooth(core_mesh, True)
    core_obj = link_obj(bpy.data.objects.new("AmberDropCore", core_mesh), col)
    core_obj.data.materials.append(mats["drop_core"])
    core_obj.parent = drop_obj
    core_obj.location = (0.0, 0.0, -0.025)

    # Dynamic warm glow point light traveling with the drop
    l_data = bpy.data.lights.new("DropGlowLightData", type="POINT")
    l_data.color = (1.0, 0.62, 0.14)
    l_data.shadow_soft_size = 0.22
    l_obj = link_obj(bpy.data.objects.new("DropGlowLight", l_data), col)
    l_obj.parent = drop_obj
    l_obj.location = (0.0, 0.0, -0.02)
    for f, e in ((1, 55.0), (34, 80.0), (41, 140.0), (44, 0.0)):
        l_data.energy = e
        l_data.keyframe_insert("energy", frame=f)
    polish_fcurves(l_data.animation_data)

    # Gravity-accelerated fall with poised release hangtime; impact at frame 42
    sample_frames = (1, 6, 12, 18, 24, 30, 35, 39, 41, 42, 44)
    for f in sample_frames:
        u = min(max((f - 1) / 41.0, 0.0), 1.0)
        z = 3.55 * (1.0 - u ** 2.38) if f <= 42 else -0.22
        if f < 41:
            stretch = 1.02 + 0.42 * (u ** 1.7)
            pinch = 1.0 / math.sqrt(stretch)
        elif f == 41:
            stretch, pinch = 1.40, 0.85
        elif f == 42:
            z = 0.02
            stretch, pinch = 0.42, 1.58
        else:
            stretch, pinch = 0.20, 1.90
        drop_obj.location = (0.0, 0.0, z)
        drop_obj.scale = (pinch, pinch, stretch)
        drop_obj.keyframe_insert("location", frame=f)
        drop_obj.keyframe_insert("scale", frame=f)

    key_visibility(drop_obj, 1, 43)
    key_visibility(core_obj, 1, 43)
    polish_fcurves(drop_obj.animation_data)
    polish_fcurves(core_obj.animation_data)

    # Pulse drop emission right on contact
    em_sock = mats["drop_bsdf"].inputs.get("Emission Strength")
    if em_sock:
        for f, s in ((1, 5.2), (34, 6.8), (41, 12.0), (42, 22.0), (45, 5.0)):
            em_sock.default_value = s
            em_sock.keyframe_insert("default_value", frame=f)
        polish_fcurves(mats["drop"].node_tree.animation_data)

    # Tiny trailing micro-satellite bead behind the main drop
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.038)
    sat_mesh = bpy.data.meshes.new("TrailingBeadMesh")
    bm.to_mesh(sat_mesh)
    bm.free()
    set_smooth(sat_mesh, True)
    sat_obj = link_obj(bpy.data.objects.new("AmberTrailingBead", sat_mesh), col)
    sat_obj.data.materials.append(mats["drop"])
    for f in (1, 10, 20, 30, 38, 43, 45):
        u = min(max((f - 4) / 40.0, 0.0), 1.0)
        z = 3.86 * (1.0 - u ** 2.25) if f <= 44 else -0.15
        sat_obj.location = (0.015, -0.01, z)
        sat_obj.scale = (0.85, 0.85, 1.25 + 0.35 * u)
        sat_obj.keyframe_insert("location", frame=f)
        sat_obj.keyframe_insert("scale", frame=f)
    key_visibility(sat_obj, 6, 44)
    polish_fcurves(sat_obj.animation_data)

    # Worthington central recoil nub bridging impact (f42) -> crown splash (f60)
    jet_mesh = make_teardrop_mesh("ImpactRecoilMesh", radius=0.14, bottom=-0.10, top=0.38, n_u=32, n_v=18)
    jet_obj = link_obj(bpy.data.objects.new("ImpactRecoilJet", jet_mesh), col)
    jet_obj.data.materials.append(mats["splash"])
    for f, z, sxy, sz in (
        (42, -0.14, 0.90, 0.35),
        (48, 0.04, 1.35, 0.85),
        (54, 0.14, 0.82, 1.35),
        (61, 0.06, 1.15, 0.88),
        (68, -0.22, 1.50, 0.30),
    ):
        jet_obj.location = (0.0, 0.0, z)
        jet_obj.scale = (sxy, sxy, sz)
        jet_obj.keyframe_insert("location", frame=f)
        jet_obj.keyframe_insert("scale", frame=f)
    key_visibility(jet_obj, 42, 67)
    polish_fcurves(jet_obj.animation_data)

    # Warm golden pool impact flash light
    fl_data = bpy.data.lights.new("ImpactFlashLightData", type="POINT")
    fl_data.color = (1.0, 0.66, 0.16)
    fl_data.shadow_soft_size = 0.45
    fl_obj = link_obj(bpy.data.objects.new("ImpactFlashLight", fl_data), col)
    fl_obj.location = (0.0, 0.0, 0.24)
    for f, e in ((1, 0.0), (40, 0.0), (43, 360.0), (50, 145.0), (64, 70.0), (88, 12.0), (115, 0.0)):
        fl_data.energy = e
        fl_data.keyframe_insert("energy", frame=f)
    polish_fcurves(fl_data.animation_data)


# ---------------------------------------------------------------------------
# Beat 2 (Frames 60-160): Sculpted Crown Splash & Ballistic Droplets
# ---------------------------------------------------------------------------

def build_crown_splash(mats, col):
    n_lobes = 16
    lobe_angles = [
        2.0 * math.pi * k / n_lobes + RNG.uniform(-0.08, 0.08)
        for k in range(n_lobes)
    ]
    lobe_heights = [RNG.uniform(0.76, 1.24) for _ in range(n_lobes)]
    lobe_widths = [RNG.uniform(2.0, 3.0) for _ in range(n_lobes)]

    def spire_profile(theta):
        best = 0.0
        for ang, amp, pw in zip(lobe_angles, lobe_heights, lobe_widths):
            d = math.cos(theta - ang)
            bump = amp * (max(0.0, 0.5 + 0.5 * d) ** (pw * 4.5))
            if bump > best:
                best = bump
        harm = 0.12 * math.sin(5.0 * theta + 0.4) + 0.08 * math.cos(3.0 * theta - 0.7)
        return max(0.0, best + harm)

    def crown_pt(theta, v, r_base, r_flare, h_wall, h_spire, curl_out, curl_drop, z_shift):
        sp = spire_profile(theta)
        h_max = h_wall + h_spire * sp
        # Smooth upward skirt curving outward into beaded scalloped tips
        r = (
            r_base
            + r_flare * (v ** 1.45) * (0.82 + 0.34 * sp)
            + curl_out * (v ** 4.0) * (0.45 + 0.75 * sp)
            + 0.05 * math.sin(2.0 * theta) * (1.0 - v)
        )
        z = z_shift + h_max * (v ** 0.92) - curl_drop * (v ** 5.2) * (0.35 + 0.65 * sp)
        if v == 0.0:
            z = -0.08
            r += 0.28
        return Vector((r * math.cos(theta), r * math.sin(theta), z))

    n_u, n_v = 160, 24
    bm = bmesh.new()
    grid = []
    for iv in range(n_v):
        v = iv / (n_v - 1)
        row = []
        for iu in range(n_u):
            th = 2.0 * math.pi * iu / n_u
            p = crown_pt(th, v, 0.78, 0.18, 0.10, 0.08, 0.02, 0.0, -0.02)
            row.append(bm.verts.new(p))
        grid.append(row)
    for iv in range(n_v - 1):
        for iu in range(n_u):
            iun = (iu + 1) % n_u
            bm.faces.new((grid[iv][iu], grid[iv][iun], grid[iv + 1][iun], grid[iv + 1][iu]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new("CrownSplashMesh")
    bm.to_mesh(mesh)
    bm.free()
    set_smooth(mesh, True)

    obj = link_obj(bpy.data.objects.new("CrownSplash", mesh), col)
    obj.data.materials.append(mats["splash"])

    # Sculpted fluid evolution shape keys (convex crossfade)
    obj.shape_key_add(name="Basis", from_mix=False)
    states = {
        "Bloom":   (0.92, 0.44, 0.64, 0.86, 0.20, 0.06, -0.01),
        "Flare":   (1.16, 0.68, 0.40, 0.56, 0.34, 0.18, -0.02),
        "Subside": (1.50, 0.42, 0.06, 0.05, 0.06, 0.02, -0.07),
    }
    for sk_name, params in states.items():
        sk = obj.shape_key_add(name=sk_name, from_mix=False)
        idx = 0
        for iv in range(n_v):
            v = iv / (n_v - 1)
            for iu in range(n_u):
                th = 2.0 * math.pi * iu / n_u
                sk.data[idx].co = crown_pt(th, v, *params)
                idx += 1

    keys = mesh.shape_keys.key_blocks
    keys["Bloom"].value = 0.0
    keys["Flare"].value = 0.0
    keys["Subside"].value = 0.0
    timeline = [
        (60,  0.00, 0.00, 0.00),
        (76,  0.62, 0.00, 0.00),
        (96,  1.00, 0.00, 0.00),
        (114, 0.52, 0.50, 0.00),
        (130, 0.00, 1.00, 0.00),
        (148, 0.00, 0.34, 0.68),
        (162, 0.00, 0.00, 1.00),
    ]
    for f, wb, wf, ws in timeline:
        keys["Bloom"].value = wb
        keys["Flare"].value = wf
        keys["Subside"].value = ws
        keys["Bloom"].keyframe_insert("value", frame=f)
        keys["Flare"].keyframe_insert("value", frame=f)
        keys["Subside"].keyframe_insert("value", frame=f)
    polish_fcurves(mesh.shape_keys.animation_data)

    # Double-walled fluid rim & beaded crown rounding
    sol = obj.modifiers.new("Solidify", type="SOLIDIFY")
    sol.thickness = 0.044
    sol.offset = 0.0
    sol.use_rim = True
    sub = obj.modifiers.new("Subsurf", type="SUBSURF")
    sub.levels = 1
    sub.render_levels = 2

    # Gentle organic swirl & final dip beneath mirror pool
    for f, z_loc, rz_deg in (
        (60, -0.05, 0.0),
        (96, 0.00, 10.0),
        (132, 0.00, 19.0),
        (162, -0.10, 26.0),
    ):
        obj.location = (0.0, 0.0, z_loc)
        obj.rotation_euler = (0.0, 0.0, math.radians(rz_deg))
        obj.keyframe_insert("location", frame=f)
        obj.keyframe_insert("rotation_euler", frame=f)
    key_visibility(obj, 60, 162)
    polish_fcurves(obj.animation_data)

    # Splash glow fades from molten impact back to translucent gold
    em_sock = mats["splash_bsdf"].inputs.get("Emission Strength")
    if em_sock:
        for f, s in ((60, 1.25), (95, 0.90), (135, 0.50), (160, 0.25)):
            em_sock.default_value = s
            em_sock.keyframe_insert("default_value", frame=f)
        polish_fcurves(mats["splash"].node_tree.animation_data)

    # 32 ballistic satellite splash droplets detaching from the crown spires
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    sat_mesh = bpy.data.meshes.new("SplashDropSharedMesh")
    bm.to_mesh(sat_mesh)
    bm.free()
    set_smooth(sat_mesh, True)

    grav = 0.0031  # units / frame^2 (slow-motion luxury high-speed gravity)
    for idx in range(32):
        ang = lobe_angles[idx % n_lobes] + RNG.uniform(-0.12, 0.12)
        t_spawn = RNG.randint(70, 92)
        life = RNG.randint(46, 68)
        t_end = min(162, t_spawn + life)
        r0 = RNG.uniform(1.12, 1.48)
        z0 = RNG.uniform(0.78, 1.38)
        vr = RNG.uniform(0.022, 0.048)
        vz = RNG.uniform(0.042, 0.088)
        rad = RNG.uniform(0.022, 0.056)

        d_obj = link_obj(bpy.data.objects.new(f"SplashDrop_{idx:02d}", sat_mesh), col)
        d_obj.data.materials.append(mats["splash"])

        steps = 8
        for s in range(steps + 1):
            frac = s / steps
            f = round(t_spawn + (t_end - t_spawn) * frac)
            dt = f - t_spawn
            rc = r0 + vr * dt
            zc = z0 + vz * dt - 0.5 * grav * (dt ** 2)
            vel = Vector((vr * math.cos(ang), vr * math.sin(ang), vz - grav * dt))
            d_obj.location = (rc * math.cos(ang), rc * math.sin(ang), max(zc, -0.14))
            if vel.length > 1e-5:
                d_obj.rotation_euler = vel.to_track_quat("Z", "X").to_euler()
            stretch = 1.0 + min(0.85, vel.length * 9.5)
            fade = min(1.0, dt / 3.0) if dt < 4 else (0.0 if zc < -0.06 else 1.0)
            sc = rad * fade
            d_obj.scale = (sc / math.sqrt(stretch), sc / math.sqrt(stretch), sc * stretch)
            d_obj.keyframe_insert("location", frame=f)
            d_obj.keyframe_insert("rotation_euler", frame=f)
            d_obj.keyframe_insert("scale", frame=f)
        key_visibility(d_obj, t_spawn, t_end)
        polish_fcurves(d_obj.animation_data)


# ---------------------------------------------------------------------------
# Beat 2 (continued): Architectural Chamfered Octagonal Crystal Perfume Flacon
# ---------------------------------------------------------------------------

def build_perfume_flacon(mats, col):
    rig = link_obj(bpy.data.objects.new("BottleRig", None), col)
    rig.empty_display_type = "PLAIN_AXES"
    rig.empty_display_size = 0.5

    # 1. Heavy double-walled octagonal crystal glass vessel (outer + flipped inner cavity)
    bm = bmesh.new()
    outer_specs = [
        (0.64, 0.40, 0.21, 0.00),
        (0.72, 0.46, 0.24, 0.09),
        (0.72, 0.46, 0.24, 1.54),
        (0.65, 0.41, 0.22, 1.62),
        (0.44, 0.34, 0.16, 1.75),
        (0.29, 0.26, 0.11, 1.80),
        (0.26, 0.25, 0.10, 1.92),
    ]
    _, outer_faces = loft_rings(bm, [oct_ring(*s) for s in outer_specs], cap_bottom=True, cap_top=True)
    for f in outer_faces:
        f.smooth = False
    outer_edges = list({e for f in outer_faces for e in f.edges})
    bev = bmesh.ops.bevel(
        bm,
        geom=outer_edges,
        offset=0.017,
        offset_type="OFFSET",
        segments=3,
        profile=0.5,
        affect="EDGES",
        clamp_overlap=True,
    )
    for f in bev["faces"]:
        f.smooth = True

    # Inner hollow cavity with thick 0.34m crystal punt base
    inner_specs = [
        (0.26, 0.14, 0.07, 0.39),
        (0.58, 0.33, 0.17, 0.34),
        (0.61, 0.35, 0.18, 0.42),
        (0.61, 0.35, 0.18, 1.50),
        (0.52, 0.30, 0.15, 1.59),
        (0.29, 0.22, 0.11, 1.71),
        (0.17, 0.16, 0.07, 1.88),
    ]
    _, inner_faces = loft_rings(bm, [oct_ring(*s) for s in inner_specs], cap_bottom=True, cap_top=True, flip=True)
    for f in inner_faces:
        f.smooth = False

    glass_mesh = bpy.data.meshes.new("CrystalFlaconMesh")
    bm.to_mesh(glass_mesh)
    bm.free()
    glass_mesh.update()
    glass_obj = link_obj(bpy.data.objects.new("CrystalFlacon", glass_mesh), col)
    glass_obj.data.materials.append(mats["crystal"])
    glass_obj.parent = rig

    # 2. Inner glowing amber liquid core with concave meniscus & subtle slosh keys
    bm = bmesh.new()
    liq_rings_spec = [
        (0.24, 0.13, 0.06, 0.402),
        (0.568, 0.318, 0.166, 0.352),
        (0.598, 0.338, 0.174, 0.425),
        (0.598, 0.338, 0.174, 1.486),  # Outer capillary meniscus rim
        (0.46, 0.255, 0.132, 1.466),
        (0.24, 0.135, 0.068, 1.458),
    ]
    liq_bm_rings, liq_faces = loft_rings(
        bm, [oct_ring(*s) for s in liq_rings_spec], cap_bottom=True, cap_top=True
    )
    for f in liq_faces:
        f.smooth = True
    liq_mesh = bpy.data.meshes.new("AmberLiquidMesh")
    bm.to_mesh(liq_mesh)
    bm.free()
    liq_mesh.update()

    liq_obj = link_obj(bpy.data.objects.new("AmberLiquidCore", liq_mesh), col)
    liq_obj.data.materials.append(mats["liquid"])
    liq_obj.parent = rig

    # Gentle slosh shape keys on top meniscus vertices as bottle rises
    liq_obj.shape_key_add(name="Basis", from_mix=False)
    sk_x = liq_obj.shape_key_add(name="SloshX", from_mix=False)
    sk_y = liq_obj.shape_key_add(name="SloshY", from_mix=False)
    for i, v in enumerate(liq_mesh.vertices):
        if v.co.z > 1.35:
            sk_x.data[i].co = Vector((v.co.x, v.co.y, v.co.z + 0.055 * (v.co.x / 0.60)))
            sk_y.data[i].co = Vector((v.co.x, v.co.y, v.co.z + 0.040 * (v.co.y / 0.34)))
    for f, vx, vy in (
        (65, 0.0, 0.0), (88, 0.85, -0.45), (108, -0.68, 0.55),
        (128, 0.44, -0.32), (148, -0.24, 0.18), (170, 0.10, -0.06), (200, 0.0, 0.0),
    ):
        sk_x.value = vx
        sk_y.value = vy
        sk_x.keyframe_insert("value", frame=f)
        sk_y.keyframe_insert("value", frame=f)
    polish_fcurves(liq_mesh.shape_keys.animation_data)

    # Internal amber practical glow light illuminating mirror pool reflections
    cl_data = bpy.data.lights.new("CoreAmberLightData", type="POINT")
    cl_data.color = (1.0, 0.54, 0.10)
    cl_data.shadow_soft_size = 0.34
    cl_obj = link_obj(bpy.data.objects.new("CoreAmberLight", cl_data), col)
    cl_obj.parent = rig
    cl_obj.location = (0.0, 0.0, 0.94)
    for f, e in ((1, 0.0), (65, 0.0), (98, 28.0), (145, 58.0), (240, 66.0), (300, 62.0)):
        cl_data.energy = e
        cl_data.keyframe_insert("energy", frame=f)
    polish_fcurves(cl_data.animation_data)

    # 3. Delicate curved internal dip tube
    dt_data = bpy.data.curves.new("DipTubeCurve", type="CURVE")
    dt_data.dimensions = "3D"
    dt_data.bevel_depth = 0.014
    dt_data.bevel_resolution = 6
    sp = dt_data.splines.new("NURBS")
    tube_pts = [
        (0.00, 0.00, 1.88),
        (0.01, 0.00, 1.48),
        (0.06, 0.02, 1.04),
        (0.19, 0.05, 0.66),
        (0.36, 0.09, 0.38),
    ]
    sp.points.add(len(tube_pts) - 1)
    for i, (x, y, z) in enumerate(tube_pts):
        sp.points[i].co = (x, y, z, 1.0)
    sp.use_endpoint_u = True
    sp.order_u = 4
    dt_obj = link_obj(bpy.data.objects.new("DipTube", dt_data), col)
    dt_obj.data.materials.append(mats["diptube"])
    dt_obj.parent = rig

    # 4. Brushed gold atomizer collar & crimp shroud
    bm = bmesh.new()
    collar_profile = [
        (0.285, 1.84), (0.300, 1.855), (0.300, 1.905), (0.278, 1.915),
        (0.300, 1.925), (0.300, 1.975), (0.282, 1.990),
        (0.218, 1.992), (0.218, 2.085), (0.198, 2.095),
    ]
    loft_rings(bm, [circle_ring(r, z, 56) for r, z in collar_profile], cap_bottom=True, cap_top=True)
    col_mesh = bpy.data.meshes.new("GoldCollarMesh")
    bm.to_mesh(col_mesh)
    bm.free()
    set_smooth(col_mesh, True)
    col_obj = link_obj(bpy.data.objects.new("GoldAtomizerCollar", col_mesh), col)
    col_obj.data.materials.append(mats["gold"])
    col_obj.parent = rig

    # 5. Actuating brushed gold spray nozzle head + orifice pin
    bm = bmesh.new()
    noz_profile = [
        (0.148, 2.065), (0.158, 2.080), (0.158, 2.268),
        (0.148, 2.282), (0.125, 2.284), (0.105, 2.275),
    ]
    loft_rings(bm, [circle_ring(r, z, 56) for r, z in noz_profile], cap_bottom=True, cap_top=True)
    noz_mesh = bpy.data.meshes.new("GoldNozzleMesh")
    bm.to_mesh(noz_mesh)
    bm.free()
    set_smooth(noz_mesh, True)
    noz_obj = link_obj(bpy.data.objects.new("NozzleHead", noz_mesh), col)
    noz_obj.data.materials.append(mats["gold"])
    noz_obj.parent = rig

    # Subtle press-and-release actuator animation during spray burst (f242-268)
    for f, dz in ((1, 0.0), (242, 0.0), (247, -0.032), (256, -0.032), (268, 0.0), (300, 0.0)):
        noz_obj.location = (0.0, 0.0, dz)
        noz_obj.keyframe_insert("location", frame=f)
    polish_fcurves(noz_obj.animation_data)

    # Spray orifice facing azimuth +58 deg (right-front, fans cleanly into backlit dark space)
    spray_az = math.radians(58.0)
    sx, sy = math.sin(spray_az), -math.cos(spray_az)
    bm = bmesh.new()
    loft_rings(bm, [circle_ring(r, z, 24) for r, z in ((0.036, -0.012), (0.036, 0.008), (0.020, 0.010))],
               cap_bottom=True, cap_top=True)
    ori_mesh = bpy.data.meshes.new("NozzleOrificeMesh")
    bm.to_mesh(ori_mesh)
    bm.free()
    set_smooth(ori_mesh, True)
    ori_obj = link_obj(bpy.data.objects.new("NozzleOrifice", ori_mesh), col)
    ori_obj.data.materials.append(mats["obsidian_trim"])
    ori_obj.parent = noz_obj
    ori_obj.location = (0.153 * sx, 0.153 * sy, 2.205)
    ori_obj.rotation_euler = Vector((sx, sy, 0.0)).to_track_quat("Z", "Y").to_euler()

    orifice_tip = link_obj(bpy.data.objects.new("OrificeTip", None), col)
    orifice_tip.parent = noz_obj
    orifice_tip.location = (0.168 * sx, 0.168 * sy, 2.205)
    orifice_tip.empty_display_size = 0.05

    # 6. Front brushed-gold label plate, obsidian border & embossed luxury typography
    def _plaque_mesh(name, hw, hh, ch, depth):
        bm_p = bmesh.new()
        r0 = [(x, 0.0, z) for x, z, _ in oct_ring(hw, hh, ch, 0.0)]
        r1 = [(x, -depth, z) for x, z, _ in oct_ring(hw - 0.008, hh - 0.008, ch * 0.9, 0.0)]
        _, pf = loft_rings(bm_p, [r0, r1], cap_bottom=True, cap_top=True)
        for f in pf:
            f.smooth = False
        bmesh.ops.bevel(bm_p, geom=list(bm_p.edges), offset=0.004, segments=2,
                        affect="EDGES", clamp_overlap=True)
        pm = bpy.data.meshes.new(name)
        bm_p.to_mesh(pm)
        bm_p.free()
        pm.update()
        return pm

    border_obj = link_obj(bpy.data.objects.new(
        "LabelObsidianFrame", _plaque_mesh("LabelFrameMesh", 0.425, 0.365, 0.048, 0.011)), col)
    border_obj.data.materials.append(mats["obsidian_trim"])
    border_obj.parent = rig
    border_obj.location = (0.0, -0.459, 0.96)

    plate_obj = link_obj(bpy.data.objects.new(
        "LabelGoldPlate", _plaque_mesh("LabelPlateMesh", 0.398, 0.338, 0.042, 0.019)), col)
    plate_obj.data.materials.append(mats["gold"])
    plate_obj.parent = rig
    plate_obj.location = (0.0, -0.460, 0.96)

    # Small embossed diamond crest & horizontal hairline rules on gold plaque
    for b_name, bw, bh, bz in (
        ("LabelRuleTop", 0.24, 0.0035, 0.945),
        ("LabelRuleBot", 0.19, 0.0028, 0.805),
    ):
        bm_r = bmesh.new()
        bmesh.ops.create_cube(bm_r, size=1.0)
        for v in bm_r.verts:
            v.co = Vector((v.co.x * bw, v.co.y * 0.005, v.co.z * bh))
        rm = bpy.data.meshes.new(b_name + "Mesh")
        bm_r.to_mesh(rm)
        bm_r.free()
        ro = link_obj(bpy.data.objects.new(b_name, rm), col)
        ro.data.materials.append(mats["obsidian_trim"])
        ro.parent = rig
        ro.location = (0.0, -0.480, bz)

    bm_c = bmesh.new()
    r_c0 = [(x, 0.0, z) for x, z, _ in oct_ring(0.036, 0.044, 0.018, 0.0)]
    r_c1 = [(x, -0.005, z) for x, z, _ in oct_ring(0.032, 0.040, 0.016, 0.0)]
    loft_rings(bm_c, [r_c0, r_c1], cap_bottom=True, cap_top=True)
    cm = bpy.data.meshes.new("LabelCrestMesh")
    bm_c.to_mesh(cm)
    bm_c.free()
    crest_obj = link_obj(bpy.data.objects.new("LabelCrest", cm), col)
    crest_obj.data.materials.append(mats["obsidian_trim"])
    crest_obj.parent = rig
    crest_obj.location = (0.0, -0.478, 1.185)

    lux_font = load_luxury_font()
    for t_name, body, size, spacing, z_pos in (
        ("LabelBrand", "AURELIA", 0.118, 1.24, 1.045),
        ("LabelSub", "NOIR AMBRE", 0.047, 1.38, 0.875),
        ("LabelFoot", "EXTRAIT DE PARFUM", 0.030, 1.32, 0.725),
    ):
        td = bpy.data.curves.new(t_name + "Data", type="FONT")
        td.body = body
        td.align_x = "CENTER"
        td.align_y = "CENTER"
        td.size = size
        td.space_character = spacing
        td.extrude = 0.0038
        td.bevel_depth = 0.0009
        if lux_font is not None:
            td.font = lux_font
        to = link_obj(bpy.data.objects.new(t_name, td), col)
        to.data.materials.append(mats["obsidian_trim"])
        to.parent = rig
        to.location = (0.0, -0.481, z_pos)
        to.rotation_euler = (math.pi * 0.5, 0.0, 0.0)

    # 7. Heavy hollow brushed-gold octagonal magnetic cap (pivoted at center z=2.27)
    bm = bmesh.new()
    cap_specs = [
        # Recessed magnetic interior bore going down -> rim -> outer architectural crown
        (0.238, 0.228, 0.095, 0.18),
        (0.245, 0.235, 0.098, -0.38),
        (0.345, 0.315, 0.125, -0.38),
        (0.365, 0.335, 0.132, -0.35),
        (0.365, 0.335, 0.132, 0.28),
        (0.312, 0.286, 0.112, 0.385),
    ]
    _, cap_faces = loft_rings(bm, [oct_ring(*s) for s in cap_specs], cap_bottom=True, cap_top=True)
    for f in cap_faces:
        f.smooth = False
    cb = bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.012, segments=3,
                         affect="EDGES", clamp_overlap=True)
    for f in cb["faces"]:
        f.smooth = True
    cap_mesh = bpy.data.meshes.new("GoldMagneticCapMesh")
    bm.to_mesh(cap_mesh)
    bm.free()
    cap_mesh.update()

    cap_obj = link_obj(bpy.data.objects.new("GoldMagneticCap", cap_mesh), col)
    cap_obj.data.materials.append(mats["gold"])
    cap_obj.parent = rig
    cap_obj.location = (0.0, 0.0, 2.27)

    # Inlaid satin-obsidian band around lower cap collar
    bm = bmesh.new()
    band_specs = [
        (0.369, 0.339, 0.133, -0.305),
        (0.369, 0.339, 0.133, -0.255),
    ]
    loft_rings(bm, [oct_ring(*s) for s in band_specs], cap_bottom=True, cap_top=True)
    band_mesh = bpy.data.meshes.new("CapObsidianBandMesh")
    bm.to_mesh(band_mesh)
    bm.free()
    band_obj = link_obj(bpy.data.objects.new("CapObsidianBand", band_mesh), col)
    band_obj.data.materials.append(mats["obsidian_trim"])
    band_obj.parent = cap_obj

    # Subtle top octagonal crown medallion
    bm = bmesh.new()
    loft_rings(bm, [oct_ring(0.16, 0.145, 0.058, 0.382), oct_ring(0.145, 0.132, 0.052, 0.398)],
               cap_bottom=True, cap_top=True)
    med_mesh = bpy.data.meshes.new("CapMedallionMesh")
    bm.to_mesh(med_mesh)
    bm.free()
    med_obj = link_obj(bpy.data.objects.new("CapMedallion", med_mesh), col)
    med_obj.data.materials.append(mats["gold"])
    med_obj.parent = cap_obj

    # Cap magnetic lift animation (Frames 220-300)
    cap_keys = [
        (1,   2.27, 0.0,   0.0,  0.0),
        (220, 2.27, 0.0,   0.0,  0.0),
        (228, 2.41, -1.5, -1.8,  3.5),
        (246, 2.86, -5.2, -6.5, 13.0),
        (266, 3.11, -7.8, -9.2, 22.0),
        (285, 3.21, -8.5, -10.2, 27.0),
        (300, 3.24, -8.0, -9.8, 30.0),
    ]
    for f, cz, rx, ry, rz in cap_keys:
        cap_obj.location = (0.0, 0.0, cz)
        cap_obj.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
        cap_obj.keyframe_insert("location", frame=f)
        cap_obj.keyframe_insert("rotation_euler", frame=f)
    polish_fcurves(cap_obj.animation_data)

    # Flacon heroic ascent from the splash (Frames 62-160) & poised float (160-300)
    ascent_keys = [
        (1,   -2.76, -56.0),
        (62,  -2.70, -54.0),
        (76,  -1.65, -44.0),
        (96,  -0.58, -29.0),
        (118,  0.14, -14.0),
        (140,  0.39,  -2.0),
        (160,  0.46,   5.0),
        (200,  0.50,   8.5),
        (245,  0.47,  10.0),
        (300,  0.46,   8.0),
    ]
    for f, bz, rz in ascent_keys:
        rig.location = (0.0, 0.0, bz)
        rig.rotation_euler = (0.0, 0.0, math.radians(rz))
        rig.keyframe_insert("location", frame=f)
        rig.keyframe_insert("rotation_euler", frame=f)
    polish_fcurves(rig.animation_data)

    # Hide bottle assembly until submerged emergence at frame 62
    for child in (glass_obj, liq_obj, dt_obj, col_obj, noz_obj, ori_obj,
                  border_obj, plate_obj, crest_obj, cap_obj, band_obj, med_obj):
        key_visibility(child, 62)
        polish_fcurves(child.animation_data)
    for o in col.objects:
        if o.name.startswith(("LabelRule", "LabelBrand", "LabelSub", "LabelFoot")):
            key_visibility(o, 62)
            polish_fcurves(o.animation_data)

    # Subtle trailing water beads falling off the crystal foot after clearing pool (f124-158)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    drip_mesh = bpy.data.meshes.new("DripBeadMesh")
    bm.to_mesh(drip_mesh)
    bm.free()
    set_smooth(drip_mesh, True)
    for k in range(10):
        ang = 2.0 * math.pi * k / 10.0 + 0.25
        fx = 0.56 * math.cos(ang)
        fy = 0.35 * math.sin(ang)
        t0 = 122 + (k % 5) * 4
        t1 = t0 + 18
        rad = RNG.uniform(0.018, 0.030)
        bo = link_obj(bpy.data.objects.new(f"FootDrip_{k:02d}", drip_mesh), col)
        bo.data.materials.append(mats["splash"])
        for f, z_val, sz in ((t0, 0.36, 1.0), (t0 + 6, 0.28, 1.55), (t0 + 12, 0.11, 1.85), (t1, -0.06, 0.6)):
            bo.location = (fx, fy, z_val)
            bo.scale = (rad * 0.85, rad * 0.85, rad * sz)
            bo.keyframe_insert("location", frame=f)
            bo.keyframe_insert("scale", frame=f)
        key_visibility(bo, t0, t1)
        polish_fcurves(bo.animation_data)

    return rig, orifice_tip


# ---------------------------------------------------------------------------
# Beat 3 (Frames 135-240): Translucent Golden-Amber Silk Ribbons
# ---------------------------------------------------------------------------

def make_ribbon_profile(name, width, thickness, camber, col):
    cd = bpy.data.curves.new(name + "Data", type="CURVE")
    cd.dimensions = "2D"
    cd.resolution_u = 6
    sp = cd.splines.new("NURBS")
    n_half = 8
    pts = []
    for i in range(n_half):
        u = -1.0 + 2.0 * i / (n_half - 1)
        x = 0.5 * width * u
        y_mid = camber * (1.0 - u * u)
        th = 0.5 * thickness * (0.28 + 0.72 * math.sqrt(max(0.0, 1.0 - u * u)))
        pts.append((x, y_mid + th))
    for i in range(n_half - 1, -1, -1):
        u = -1.0 + 2.0 * i / (n_half - 1)
        x = 0.5 * width * u
        y_mid = camber * (1.0 - u * u)
        th = 0.5 * thickness * (0.28 + 0.72 * math.sqrt(max(0.0, 1.0 - u * u)))
        pts.append((x, y_mid - th))
    sp.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        sp.points[i].co = (x, y, 0.0, 1.0)
    sp.use_cyclic_u = True
    sp.order_u = 3
    obj = link_obj(bpy.data.objects.new(name, cd), col)
    obj.hide_render = True
    obj.hide_viewport = True
    return obj


def make_ribbon_taper(name, col):
    cd = bpy.data.curves.new(name + "Data", type="CURVE")
    cd.dimensions = "2D"
    sp = cd.splines.new("NURBS")
    pts = [
        (-1.00, 0.00),
        (-0.82, 0.42),
        (-0.56, 0.92),
        (-0.22, 1.06),
        ( 0.12, 0.86),
        ( 0.48, 1.02),
        ( 0.76, 0.58),
        ( 0.92, 0.18),
        ( 1.00, 0.00),
    ]
    sp.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        sp.points[i].co = (x, y, 0.0, 1.0)
    sp.use_endpoint_u = True
    sp.order_u = 4
    obj = link_obj(bpy.data.objects.new(name, cd), col)
    obj.hide_render = True
    obj.hide_viewport = True
    return obj


def build_silk_ribbons(mats, col):
    rig = link_obj(bpy.data.objects.new("RibbonRig", None), col)
    rig.empty_display_size = 0.4
    for f, z_off, rz_deg in (
        (135, -0.02, 0.0),
        (188,  0.03, 14.0),
        (240,  0.07, 26.0),
        (300,  0.12, 38.0),
    ):
        rig.location = (0.0, 0.0, z_off)
        rig.rotation_euler = (0.0, 0.0, math.radians(rz_deg))
        rig.keyframe_insert("location", frame=f)
        rig.keyframe_insert("rotation_euler", frame=f)
    polish_fcurves(rig.animation_data)

    taper_obj = make_ribbon_taper("SilkRibbonTaper", col)

    def _create_spiral(name, mat, width, camber, theta0, turns, z_base, z_span,
                       r_start, r_mid, r_flare, f_start, f_full, tail_end, phase):
        prof_obj = make_ribbon_profile(name + "Profile", width, 0.010, camber, col)
        cd = bpy.data.curves.new(name + "Curve", type="CURVE")
        cd.dimensions = "3D"
        cd.resolution_u = 36
        cd.twist_mode = "MINIMUM"
        cd.twist_smooth = 4.0
        cd.bevel_mode = "OBJECT"
        cd.bevel_object = prof_obj
        cd.taper_object = taper_obj
        cd.use_map_taper = True
        cd.use_fill_caps = False
        cd.bevel_factor_mapping_start = "SPLINE"
        cd.bevel_factor_mapping_end = "SPLINE"

        n_pts = 64
        sp = cd.splines.new("NURBS")
        sp.points.add(n_pts - 1)
        for i in range(n_pts):
            t = i / (n_pts - 1)
            theta = theta0 + turns * 2.0 * math.pi * t
            # Stays safely outside bottle corner radius (0.753m) and flares left into calligraphic tail
            r_env = r_start * ((1.0 - t) ** 2.2) + r_mid * (1.0 - (1.0 - t) ** 2.2)
            r_wave = 0.13 * math.sin(4.0 * math.pi * t + phase) * math.sin(math.pi * t)
            flare = r_flare * (max(0.0, (t - 0.77) / 0.23) ** 1.65)
            r = max(1.06, r_env + r_wave + flare)
            z = (
                z_base
                + z_span * t
                + 0.11 * math.sin(3.0 * math.pi * t + phase) * math.sin(math.pi * t)
            )
            pt = sp.points[i]
            pt.co = (r * math.cos(theta), r * math.sin(theta), z, 1.0)
            pt.tilt = math.radians(26.0 + 38.0 * math.sin(3.5 * math.pi * t + phase))
            pt.radius = 0.88 + 0.22 * math.sin(5.0 * math.pi * t + phase)
        sp.use_endpoint_u = True
        sp.order_u = 4

        # Unspool across Frames 135-240, then tail glides gracefully through Frame 300
        for f, b_end in (
            (f_start, 0.00),
            (f_start + 28, 0.34),
            (f_start + 64, 0.76),
            (f_full, 1.00),
            (FRAME_END, 1.00),
        ):
            cd.bevel_factor_end = b_end
            cd.keyframe_insert("bevel_factor_end", frame=f)
        for f, b_st in (
            (f_start, 0.00),
            (f_full - 34, 0.00),
            (f_full, tail_end * 0.48),
            (FRAME_END, tail_end),
        ):
            cd.bevel_factor_start = b_st
            cd.keyframe_insert("bevel_factor_start", frame=f)
        polish_fcurves(cd.animation_data)

        obj = link_obj(bpy.data.objects.new(name, cd), col)
        obj.data.materials.append(mat)
        obj.parent = rig
        key_visibility(obj, f_start)
        polish_fcurves(obj.animation_data)
        return obj

    # Primary hero golden-amber ribbon (passes low at z~0.58 and high at z~2.18 across front -Y)
    _create_spiral(
        name="AmberSilkRibbonHero",
        mat=mats["silk_hero"],
        width=0.29,
        camber=0.048,
        theta0=-1.15 * math.pi,
        turns=2.05,
        z_base=0.09,
        z_span=3.16,
        r_start=1.72,
        r_mid=1.18,
        r_flare=1.38,
        f_start=135,
        f_full=240,
        tail_end=0.26,
        phase=0.0,
    )

    # Secondary luminous champagne-gold companion filament
    _create_spiral(
        name="AmberSilkRibbonWisp",
        mat=mats["silk_wisp"],
        width=0.105,
        camber=0.022,
        theta0=-0.94 * math.pi,
        turns=1.92,
        z_base=0.12,
        z_span=3.42,
        r_start=1.92,
        r_mid=1.34,
        r_flare=1.08,
        f_start=146,
        f_full=242,
        tail_end=0.34,
        phase=1.65,
    )


# ---------------------------------------------------------------------------
# Beat 4 (Frames 220-300): Luminous Backlit Mist Spray & Aerosol Plume
# ---------------------------------------------------------------------------

def build_mist_spray(scene, orifice_tip, mats, col):
    # Evaluate exact orifice world origin at spray onset
    scene.frame_set(246)
    bpy.context.view_layer.update()
    origin_base = orifice_tip.matrix_world.translation.copy()

    # Aim diagonally to camera-right, slightly forward and slightly upward into backlit darkness
    aim = Vector((0.91, -0.34, 0.30)).normalized()
    up_ref = Vector((0.0, 0.0, 1.0))
    u_axis = aim.cross(up_ref).normalized()
    v_axis = u_axis.cross(aim).normalized()

    # 112 sparkling fine mist droplets with exponential aerodynamic drag & curl drift
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    mist_mesh = bpy.data.meshes.new("MistDropletSharedMesh")
    bm.to_mesh(mist_mesh)
    bm.free()
    set_smooth(mist_mesh, True)

    for i in range(112):
        spawn = 244 + int((i / 112.0) * 20.0) + RNG.randint(0, 2)
        spawn = min(spawn, 270)
        # Core dense plume vs airy wide stray diamond sparkles
        is_stray = (i % 5 == 0)
        cone_max = math.radians(26.0 if is_stray else 17.5)
        cone_ang = cone_max * math.sqrt(RNG.random())
        phi = RNG.uniform(0.0, 2.0 * math.pi)
        ray = (
            aim * math.cos(cone_ang)
            + (u_axis * math.cos(phi) + v_axis * math.sin(phi)) * math.sin(cone_ang)
        ).normalized()

        v0 = RNG.uniform(0.11, 0.28) if not is_stray else RNG.uniform(0.14, 0.33)
        drag = RNG.uniform(0.055, 0.095)
        drift_z = RNG.uniform(-0.0025, 0.0055)
        swirl_amp = RNG.uniform(0.025, 0.095)
        swirl_freq = RNG.uniform(0.09, 0.17)
        swirl_ph = RNG.uniform(0.0, 2.0 * math.pi)
        rad = RNG.uniform(0.009, 0.029) if (i % 9 != 0) else RNG.uniform(0.030, 0.044)

        origin = origin_base + (u_axis * RNG.uniform(-0.012, 0.012) + v_axis * RNG.uniform(-0.012, 0.012))
        d_obj = link_obj(bpy.data.objects.new(f"MistDrop_{i:03d}", mist_mesh), col)
        d_obj.data.materials.append(mats["mist_spark"] if (i % 3 == 0) else mats["mist_gold"])
        d_obj.visible_shadow = False

        span = FRAME_END - spawn
        n_steps = 8
        for s in range(n_steps + 1):
            f = round(spawn + span * (s / n_steps))
            dt = f - spawn
            # Exponential air-drag displacement integral: (v0/k) * (1 - exp(-k*dt))
            dist = (v0 / drag) * (1.0 - math.exp(-drag * dt))
            turb = (
                u_axis * math.sin(swirl_freq * dt + swirl_ph)
                + v_axis * math.cos(swirl_freq * dt * 0.8 + swirl_ph)
            ) * swirl_amp * min(1.0, dt / 18.0)
            pos = origin + ray * dist + turb + Vector((0.0, 0.0, drift_z * dt))
            twinkle = 0.84 + 0.24 * math.sin(0.32 * dt + swirl_ph)
            pop = min(1.0, dt / 2.5) if dt < 3 else 1.0
            sc = rad * pop * twinkle
            d_obj.location = pos
            d_obj.scale = (sc, sc, sc)
            d_obj.keyframe_insert("location", frame=f)
            d_obj.keyframe_insert("scale", frame=f)

        key_visibility(d_obj, spawn)
        polish_fcurves(d_obj.animation_data)

    # Soft edge-faded backlit golden aerosol vapor plume behind the sharp droplets
    bm = bmesh.new()
    n_u, n_v = 36, 22
    plume_len = 2.95
    v_start = bm.verts.new((0.0, 0.0, 0.0))
    v_end = bm.verts.new((0.0, 0.0, plume_len))
    p_rings = []
    for iv in range(1, n_v):
        t = iv / n_v
        z = plume_len * t
        r = 0.88 * (t ** 0.72) * ((1.0 - t) ** 0.42) * 1.45
        p_rings.append([
            bm.verts.new((r * math.cos(2.0 * math.pi * iu / n_u),
                          r * math.sin(2.0 * math.pi * iu / n_u), z))
            for iu in range(n_u)
        ])
    for iu in range(n_u):
        iun = (iu + 1) % n_u
        bm.faces.new((v_start, p_rings[0][iun], p_rings[0][iu]))
        bm.faces.new((v_end, p_rings[-1][iu], p_rings[-1][iun]))
    for iv in range(len(p_rings) - 1):
        a, b = p_rings[iv], p_rings[iv + 1]
        for iu in range(n_u):
            iun = (iu + 1) % n_u
            bm.faces.new((a[iu], a[iun], b[iun], b[iu]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    vp_mesh = bpy.data.meshes.new("AmberVaporPlumeMesh")
    bm.to_mesh(vp_mesh)
    bm.free()
    set_smooth(vp_mesh, True)

    vp_obj = link_obj(bpy.data.objects.new("AmberVaporPlume", vp_mesh), col)
    vp_obj.data.materials.append(mats["vapor"])
    vp_obj.location = origin_base
    vp_obj.rotation_euler = aim.to_track_quat("Z", "Y").to_euler()
    vp_obj.visible_shadow = False
    vp_obj.visible_diffuse = False
    for f, sxy, sz in (
        (244, 0.08, 0.05),
        (254, 0.58, 0.62),
        (272, 0.94, 0.96),
        (300, 1.18, 1.12),
    ):
        vp_obj.scale = (sxy, sxy, sz)
        vp_obj.keyframe_insert("scale", frame=f)
    key_visibility(vp_obj, 244)
    polish_fcurves(vp_obj.animation_data)

    op_sock = mats["vapor_opacity"]
    for f, val in ((243, 0.0), (253, 0.24), (272, 0.17), (300, 0.10)):
        op_sock.default_value = val
        op_sock.keyframe_insert("default_value", frame=f)
    polish_fcurves(mats["vapor"].node_tree.animation_data)


# ---------------------------------------------------------------------------
# Dramatic Chiaroscuro Studio Lighting & Camera Choreography
# ---------------------------------------------------------------------------

def add_area_light(name, loc, target, color, energy_keys, size, size_y=None,
                   shape="RECTANGLE", spread_deg=50.0, col=None):
    ld = bpy.data.lights.new(name + "Data", type="AREA")
    ld.shape = shape
    ld.size = size
    if shape == "RECTANGLE" and size_y is not None:
        ld.size_y = size_y
    ld.color = color
    ld.spread = math.radians(spread_deg)
    lo = link_obj(bpy.data.objects.new(name, ld), col)
    lo.location = Vector(loc)
    aim_object(lo, target)
    if hasattr(lo, "visible_camera"):
        lo.visible_camera = False
    for f, e in energy_keys:
        ld.energy = e
        ld.keyframe_insert("energy", frame=f)
    polish_fcurves(ld.animation_data)
    return lo


def add_spot_light(name, loc, target, color, energy_keys, spot_deg=48.0, blend=0.55,
                   radius=0.35, col=None):
    ld = bpy.data.lights.new(name + "Data", type="SPOT")
    ld.color = color
    ld.spot_size = math.radians(spot_deg)
    ld.spot_blend = blend
    ld.shadow_soft_size = radius
    lo = link_obj(bpy.data.objects.new(name, ld), col)
    lo.location = Vector(loc)
    aim_object(lo, target)
    for f, e in energy_keys:
        ld.energy = e
        ld.keyframe_insert("energy", frame=f)
    polish_fcurves(ld.animation_data)
    return lo


def build_lighting(col):
    # Tall crisp champagne-ivory left rim strip carving chamfered octagonal bevels
    add_area_light(
        "RimStrip_Left",
        loc=(-3.95, 1.35, 2.75), target=(0.0, 0.0, 1.65),
        color=(1.0, 0.92, 0.78),
        energy_keys=[(1, 420.0), (65, 580.0), (150, 720.0), (245, 780.0), (300, 760.0)],
        size=0.44, size_y=6.0, shape="RECTANGLE", spread_deg=42.0, col=col,
    )
    # Warm molten-gold right rim strip surging during mist spray
    add_area_light(
        "RimStrip_Right",
        loc=(4.20, 1.65, 2.85), target=(0.25, 0.0, 1.85),
        color=(1.0, 0.68, 0.24),
        energy_keys=[(1, 460.0), (70, 680.0), (160, 820.0), (240, 960.0), (262, 1280.0), (300, 1180.0)],
        size=0.52, size_y=6.2, shape="RECTANGLE", spread_deg=46.0, col=col,
    )
    # Transmissive hero backlight disk illuminating inner amber liquid core & silk
    add_area_light(
        "BackAmberHalo",
        loc=(0.0, 4.50, 2.05), target=(0.0, 0.0, 1.55),
        color=(1.0, 0.56, 0.14),
        energy_keys=[(1, 220.0), (60, 380.0), (115, 920.0), (210, 1080.0), (260, 1380.0), (300, 1280.0)],
        size=2.7, shape="DISK", spread_deg=60.0, col=col,
    )
    # Overhead specular softbox for concentric ripple crests & brushed-gold cap crown
    add_area_light(
        "TopCrownSoftbox",
        loc=(0.0, -0.65, 6.90), target=(0.0, 0.0, 1.60),
        color=(1.0, 0.96, 0.90),
        energy_keys=[(1, 260.0), (48, 340.0), (150, 300.0), (235, 440.0), (300, 420.0)],
        size=2.2, size_y=1.4, shape="RECTANGLE", spread_deg=50.0, col=col,
    )
    # Controlled grazing front fill revealing the brushed-gold embossed label plate
    add_area_light(
        "FrontLabelKey",
        loc=(-2.65, -4.90, 2.85), target=(0.0, -0.46, 1.45),
        color=(1.0, 0.92, 0.78),
        energy_keys=[(1, 0.0), (85, 0.0), (132, 165.0), (225, 195.0), (300, 185.0)],
        size=1.35, size_y=1.65, shape="RECTANGLE", spread_deg=44.0, col=col,
    )
    # Dedicated dramatic rim backlight spot igniting the mist spray cloud
    add_spot_light(
        "SprayRimSpot",
        loc=(2.35, 3.85, 4.15), target=(1.45, -0.35, 2.95),
        color=(1.0, 0.80, 0.42),
        energy_keys=[(1, 0.0), (238, 0.0), (249, 1950.0), (275, 1800.0), (300, 1650.0)],
        spot_deg=50.0, blend=0.58, radius=0.45, col=col,
    )
    # Moody warm-amber vignette projected onto the distant obsidian cyclorama wall
    add_spot_light(
        "CycloVignetteSpot",
        loc=(0.0, 5.20, 3.10), target=(0.0, 14.0, 2.30),
        color=(1.0, 0.48, 0.09),
        energy_keys=[(1, 420.0), (44, 1100.0), (96, 1450.0), (200, 1250.0), (260, 1600.0), (300, 1400.0)],
        spot_deg=54.0, blend=0.78, radius=0.85, col=col,
    )


def build_camera(scene, col):
    target = link_obj(bpy.data.objects.new("CameraTarget", None), col)
    target.empty_display_type = "SPHERE"
    target.empty_display_size = 0.18

    focus = link_obj(bpy.data.objects.new("CameraFocus", None), col)
    focus.empty_display_type = "PLAIN_AXES"
    focus.empty_display_size = 0.15

    cam_data = bpy.data.cameras.new("HeroCameraData")
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 100.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = focus
    cam_data.dof.aperture_fstop = 4.5

    cam_obj = link_obj(bpy.data.objects.new("HeroCamera", cam_data), col)
    scene.camera = cam_obj

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # (frame, cam_loc, target_loc, focus_loc, lens_mm)
    choreo = [
        # Beat 1: Poised drop release -> tilt tracking fall -> grazing ripple impact
        (1,   ( 0.34, -5.45, 2.85), (0.00, 0.00, 3.25), (0.00,  0.00, 3.55), 58.0),
        (16,  ( 0.28, -5.38, 2.52), (0.00, 0.00, 2.92), (0.00,  0.00, 3.18), 57.0),
        (28,  ( 0.18, -5.25, 1.80), (0.00, 0.00, 1.92), (0.00,  0.00, 2.15), 55.0),
        (38,  ( 0.06, -5.18, 1.15), (0.00, 0.00, 0.62), (0.00,  0.00, 0.72), 54.0),
        (44,  (-0.04, -5.24, 1.00), (0.00, 0.00, 0.22), (0.00,  0.00, 0.15), 53.0),
        (60,  (-0.55, -5.60, 1.28), (0.00, 0.00, 0.55), (0.00,  0.00, 0.50), 52.0),
        # Beat 2: Crown splash & majestic bottle ascension
        (96,  (-1.45, -6.45, 1.65), (0.00, 0.00, 1.12), (0.00, -0.35, 1.10), 51.0),
        (132, (-1.62, -7.45, 2.02), (0.00, 0.00, 1.54), (0.00, -0.44, 1.42), 50.0),
        (160, (-1.05, -8.20, 2.18), (0.00, 0.00, 1.72), (0.00, -0.46, 1.46), 50.0),
        # Beat 3: Sweeping orbit showcasing spiraling translucent silk ribbons
        (198, ( 0.85, -8.55, 2.38), (0.00, 0.00, 1.82), (0.00, -0.45, 1.50), 50.0),
        (225, (-0.55, -9.15, 2.28), (0.28, 0.00, 1.98), (0.00, -0.42, 1.72), 48.0),
        # Beat 4: Headroom for lifted gold cap + right negative space for mist plume
        (260, (-0.92, -10.05, 2.42), (0.50, 0.00, 2.22), (0.15, -0.38, 2.15), 48.0),
        (300, (-0.62, -10.40, 2.50), (0.60, 0.00, 2.26), (0.22, -0.36, 2.18), 48.0),
    ]
    for f, cloc, tloc, floc, lens in choreo:
        cam_obj.location = Vector(cloc)
        target.location = Vector(tloc)
        focus.location = Vector(floc)
        cam_data.lens = lens
        cam_obj.keyframe_insert("location", frame=f)
        target.keyframe_insert("location", frame=f)
        focus.keyframe_insert("location", frame=f)
        cam_data.keyframe_insert("lens", frame=f)

    polish_fcurves(cam_obj.animation_data)
    polish_fcurves(target.animation_data)
    polish_fcurves(focus.animation_data)
    polish_fcurves(cam_data.animation_data)
    return cam_obj


# ---------------------------------------------------------------------------
# Main Build Entrypoint
# ---------------------------------------------------------------------------

def build_scene():
    clear_scene()
    scene = bpy.context.scene
    configure_render_and_cycles(scene)

    col_studio = get_collection("01_Studio")
    col_drop = get_collection("02_DropAndSplash")
    col_bottle = get_collection("03_PerfumeFlacon")
    col_ribbon = get_collection("04_SilkRibbons")
    col_mist = get_collection("05_MistSpray")
    col_rig = get_collection("06_LightsAndCamera")

    mats = build_materials()
    build_studio(scene, mats, col_studio)
    build_falling_drop(mats, col_drop)
    build_crown_splash(mats, col_drop)
    _, orifice_tip = build_perfume_flacon(mats, col_bottle)
    build_silk_ribbons(mats, col_ribbon)
    build_mist_spray(scene, orifice_tip, mats, col_mist)
    build_lighting(col_rig)
    build_camera(scene, col_rig)

    scene.frame_set(FRAME_START)
    bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=str(BLEND_PATH))
    print(f"[OK] Saved {BLEND_PATH} | Cycles device={scene.cycles.device} | Output={scene.render.filepath}")

    if "--render" in sys.argv:
        print(f"[RENDER] Rendering frames {FRAME_START}-{FRAME_END} ({RES_X}x{RES_Y} @ {FPS}fps)...")
        bpy.ops.render.render(animation=True)
        print("[RENDER] Complete.")


if __name__ == "__main__":
    build_scene()
