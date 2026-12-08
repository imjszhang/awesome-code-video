#!/usr/bin/env python3
"""
Neon Coast Drive — Self-Contained Procedural Blender 5.2.1 LTS Script (scene.py)

Usage:
    blender -b --factory-startup --python scene.py -- --brand VOLT --frames 1-240 --out ./out_volt
    blender -b --factory-startup --python scene.py -- --brand AURA --frames 1-1 --out ./out_aura
    blender -b --factory-startup --python scene.py -- --brand VOLT --frames 48-48 --out ./out_test --hdri /path/to/sunset.exr
"""

import argparse
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

# =============================================================================
# 1. BRAND CONFIGURATION (Single Source of Truth)
#    Changing this dict / selecting --brand restyles ONLY:
#      - Sea-side billboards (name, tagline, accent_color)
#      - Hero car paint (car_paint)
#      - Building neon rooflines & vertical blade signs (neon_primary, neon_secondary)
# =============================================================================
BRANDS = {
    "VOLT": {
        "name": "VOLT",
        "tagline": "PURE ELECTRIC VELOCITY",
        "accent_color": (0.04, 0.88, 1.00, 1.0),    # Electric cyan
        "car_paint": (0.015, 0.14, 0.42, 1.0),      # Deep metallic sapphire
        "neon_primary": (0.02, 0.85, 1.00, 1.0),    # Cyan neon
        "neon_secondary": (1.00, 0.10, 0.48, 1.0),  # Hot magenta neon
    },
    "AURA": {
        "name": "AURA",
        "tagline": "SCULPTED BY THE HORIZON",
        "accent_color": (1.00, 0.44, 0.06, 1.0),    # Solar amber-gold
        "car_paint": (0.44, 0.022, 0.055, 1.0),     # Deep metallic ruby crimson
        "neon_primary": (1.00, 0.34, 0.04, 1.0),    # Sunset orange neon
        "neon_secondary": (0.64, 0.10, 1.00, 1.0),  # Ultraviolet neon
    },
}

# =============================================================================
# 2. DETERMINISTIC SCENE CONSTANTS
# =============================================================================
MASTER_SEED = 20260521

RES_X = 1080
RES_Y = 1350
FPS = 24
TOTAL_FRAMES = 240              # 10 seconds at 24 fps
CAR_SPEED = 24.0                # m/s (~86 km/h) -> car_y = CAR_SPEED * frame / FPS
HERO_LANE_X = 1.75              # Inner forward lane (+X side)
WHEEL_RADIUS = 0.34             # Tire outer radius (meters)
WHEELBASE_HALF = 1.34           # Front/rear axle Y offsets

ROAD_Y_MIN = -60.0
ROAD_Y_MAX = 620.0
ROAD_HALF_W = 7.0               # 4 lanes x 3.5 m

# Fallback procedural sunset direction (low over the ocean ahead-left)
DEFAULT_SUN_DIR = Vector((-0.38, 0.92, 0.095)).normalized()

# Neutral non-brand coastal signage words for city vertical neon blade signs
BLADE_SIGN_WORDS = (
    "HOTEL",
    "LOUNGE",
    "PALMS",
    "CLUB",
    "CAFE",
    "ARCADE",
    "CINEMA",
    "PLAZA",
    "MARINA",
    "DINER",
    "OASIS",
    "TOWER",
    "STUDIO",
    "BAR",
)

# Neutral non-brand metallic paints for traffic cars
TRAFFIC_PAINTS = (
    (0.46, 0.49, 0.54, 1.0),   # Liquid silver
    (0.72, 0.74, 0.76, 1.0),   # Pearl white
    (0.08, 0.09, 0.11, 1.0),   # Gunmetal graphite
    (0.015, 0.016, 0.020, 1.0),# Obsidian black
    (0.36, 0.27, 0.18, 1.0),   # Champagne bronze
    (0.02, 0.12, 0.075, 1.0),  # British racing green
    (0.14, 0.19, 0.26, 1.0),   # Slate steel blue
)

# =============================================================================
# 3. CLI PARSING
# =============================================================================
def parse_cli_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Render procedural Neon Coast Drive ad shot.")
    parser.add_argument(
        "--brand",
        type=str,
        default="VOLT",
        help=f"Brand key from BRANDS ({', '.join(BRANDS.keys())}).",
    )
    parser.add_argument(
        "--frames",
        type=str,
        default=f"1-{TOTAL_FRAMES}",
        help="Frame range A-B or single frame N (e.g. 1-240 or 48-48).",
    )
    parser.add_argument(
        "--out",
        type=str,
        default="./render_out",
        help="Output directory for rendered PNG frames.",
    )
    parser.add_argument(
        "--hdri",
        type=str,
        default=None,
        help="Optional path to sunset HDRI (.hdr/.exr). Uses procedural dusk sky if omitted.",
    )
    args = parser.parse_args(argv)

    # Resolve brand key (exact or case-insensitive)
    brand_key = args.brand.strip()
    if brand_key not in BRANDS:
        upper_map = {k.upper(): k for k in BRANDS}
        if brand_key.upper() in upper_map:
            brand_key = upper_map[brand_key.upper()]
        else:
            raise ValueError(
                f"Unknown --brand '{args.brand}'. Available brands: {', '.join(BRANDS.keys())}"
            )

    # Parse frame range A-B or A
    f_str = args.frames.strip()
    if "-" in f_str:
        parts = f_str.split("-", 1)
        f_start = int(parts[0].strip())
        f_end = int(parts[1].strip())
    else:
        f_start = f_end = int(f_str)
    if f_end < f_start:
        f_start, f_end = f_end, f_start

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    return brand_key, f_start, f_end, out_dir, args.hdri


# =============================================================================
# 4. SCENE RESET & RENDER / COMPOSITOR SETUP (Blender 5.2 + macOS METAL)
# =============================================================================
def clear_scene():
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for coll in list(bpy.data.collections):
        if coll != scene.collection:
            bpy.data.collections.remove(coll)
    for datablocks in (
        bpy.data.meshes,
        bpy.data.curves,
        bpy.data.materials,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.worlds,
        bpy.data.images,
        bpy.data.actions,
        bpy.data.node_groups,
    ):
        for block in list(datablocks):
            if block.users == 0:
                datablocks.remove(block)


def make_collection(name, parent=None):
    coll = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(coll)
    else:
        parent.children.link(coll)
    return coll


def configure_cycles_render(scene, frame_start, frame_end, out_dir):
    scene.render.engine = "CYCLES"

    # Apple Silicon macOS METAL GPU setup
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        if hasattr(prefs, "refresh_devices"):
            prefs.refresh_devices()
        else:
            prefs.get_devices()
        metal_found = False
        for dev in prefs.devices:
            is_metal = dev.type == "METAL"
            dev.use = is_metal
            if is_metal:
                metal_found = True
        scene.cycles.device = "GPU" if metal_found else "CPU"
        print(f"[Cycles] compute_device_type=METAL, device={scene.cycles.device}, metal_found={metal_found}")
    except Exception as exc:
        print(f"[Cycles] Warning configuring METAL GPU ({exc}); using default device.")
        scene.cycles.device = "GPU"

    # Sampling & OpenImageDenoise
    scene.cycles.samples = 48
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.adaptive_min_samples = 16

    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_input_passes"):
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    if hasattr(scene.cycles, "denoising_prefilter"):
        scene.cycles.denoising_prefilter = "ACCURATE"
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = True

    # Light paths (fast, clean reflections, no firefly blowouts)
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 6
    scene.cycles.volume_bounces = 0
    scene.cycles.sample_clamp_direct = 12.0
    scene.cycles.sample_clamp_indirect = 4.0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False

    # Motion blur
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.5

    # Resolution, frame rate, and output
    scene.render.resolution_x = RES_X
    scene.render.resolution_y = RES_Y
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = frame_start
    scene.frame_end = frame_end
    scene.frame_step = 1

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = os.path.join(out_dir, "frame_####")
    scene.render.use_file_extension = True
    scene.render.use_overwrite = True

    # Color Management: AgX tuned for moody dusk where neon dominates
    scene.view_settings.view_transform = "AgX"
    for look_name in ("AgX - Punchy", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look_name
            break
        except Exception:
            continue
    scene.view_settings.exposure = -0.35
    scene.view_settings.gamma = 1.0


def _try_set_socket_or_prop(node, prop_names, socket_names, candidate_values):
    """Safely configure a compositor node parameter across Blender 4.x and 5.x APIs."""
    # 1. Try matching input sockets (Blender 4.4 / 5.0+ socket-based compositor nodes)
    sock_lookup = {s.name.lower(): s for s in node.inputs}
    for s_name in socket_names:
        sock = sock_lookup.get(s_name.lower())
        if sock is not None and hasattr(sock, "default_value"):
            for val in candidate_values:
                try:
                    if sock.type == "INT" and isinstance(val, float):
                        continue
                    if sock.type == "VALUE" and isinstance(val, int):
                        sock.default_value = float(val)
                        return True
                    sock.default_value = val
                    return True
                except Exception:
                    continue

    # 2. Fall back to direct node properties
    for p_name in prop_names:
        if hasattr(node, p_name):
            for val in candidate_values:
                try:
                    setattr(node, p_name, val)
                    return True
                except Exception:
                    continue
    return False


def setup_compositor_bloom(scene, threshold=3.0):
    """
    Safe compositor bloom setup supporting Blender 5.x scene.compositing_node_group
    as well as legacy scene.node_tree, without crashing if Glare sockets/enums differ.
    """
    try:
        if hasattr(scene.render, "use_compositing"):
            scene.render.use_compositing = True

        tree = None
        use_group_output = False

        if hasattr(scene, "compositing_node_group"):
            tree = bpy.data.node_groups.new("NeonCoastCompositor", "CompositorNodeTree")
            scene.compositing_node_group = tree
            if hasattr(tree, "interface"):
                has_out = any(
                    getattr(item, "in_out", None) == "OUTPUT" and item.name == "Image"
                    for item in tree.interface.items_tree
                )
                if not has_out:
                    tree.interface.new_socket(
                        name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
                    )
            use_group_output = True
        else:
            if hasattr(scene, "use_nodes"):
                scene.use_nodes = True
            tree = getattr(scene, "node_tree", None)

        if tree is None:
            print("[Compositor] No compositor tree available; skipping bloom.")
            return

        tree.nodes.clear()
        rlayers = tree.nodes.new("CompositorNodeRLayers")
        rlayers.location = (-350, 0)

        glare = tree.nodes.new("CompositorNodeGlare")
        glare.location = (0, 0)

        # Configure Glare (Bloom / Fog Glow) defensively across Blender 4.x / 5.x
        _try_set_socket_or_prop(
            glare,
            prop_names=("glare_type",),
            socket_names=("Type", "Glare Type"),
            candidate_values=("BLOOM", "Bloom", "FOG_GLOW", "Fog Glow"),
        )
        _try_set_socket_or_prop(
            glare,
            prop_names=("quality",),
            socket_names=("Quality",),
            candidate_values=("HIGH", "High", "MEDIUM", "Medium"),
        )
        _try_set_socket_or_prop(
            glare,
            prop_names=("threshold",),
            socket_names=("Threshold",),
            candidate_values=(float(threshold),),
        )
        _try_set_socket_or_prop(
            glare,
            prop_names=(),
            socket_names=("Smoothness",),
            candidate_values=(0.25,),
        )
        _try_set_socket_or_prop(
            glare,
            prop_names=(),
            socket_names=("Strength",),
            candidate_values=(0.55,),
        )
        # Size is 0..1 float socket in Blender 4.4/5.x vs 1..9 int property in older builds
        size_sock = next((s for s in glare.inputs if s.name.lower() == "size"), None)
        if size_sock is not None and size_sock.type == "VALUE":
            try:
                size_sock.default_value = 0.72
            except Exception:
                pass
        else:
            _try_set_socket_or_prop(
                glare,
                prop_names=("size",),
                socket_names=("Size",),
                candidate_values=(7, 0.72),
            )
        _try_set_socket_or_prop(
            glare,
            prop_names=("mix",),
            socket_names=("Mix",),
            candidate_values=(-0.35,),
        )

        # Output node: NodeGroupOutput (Blender 5.0+) with fallback to CompositorNodeComposite
        out_node = None
        if use_group_output:
            try:
                out_node = tree.nodes.new("NodeGroupOutput")
            except Exception:
                out_node = None
        if out_node is None:
            out_node = tree.nodes.new("CompositorNodeComposite")
        out_node.location = (350, 0)

        rl_out = rlayers.outputs.get("Image") or rlayers.outputs[0]
        glare_in = glare.inputs.get("Image") or glare.inputs[0]
        glare_out = glare.outputs.get("Image") or glare.outputs[0]
        out_in = out_node.inputs.get("Image") or out_node.inputs[0]

        tree.links.new(rl_out, glare_in)
        tree.links.new(glare_out, out_in)
        print("[Compositor] Bloom configured cleanly.")
    except Exception as exc:
        print(f"[Compositor] Warning: bloom setup failed safely ({exc}); continuing without compositor.")
        try:
            if hasattr(scene, "compositing_node_group"):
                scene.compositing_node_group = None
            if hasattr(scene.render, "use_compositing"):
                scene.render.use_compositing = False
        except Exception:
            pass


# =============================================================================
# 5. ANIMATION HELPERS (Blender 5.2 Slotted Actions Compatible)
# =============================================================================
def iter_action_fcurves(action):
    if action is None:
        return
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                if hasattr(strip, "channelbags"):
                    for bag in strip.channelbags:
                        for fc in bag.fcurves:
                            yield fc
    elif hasattr(action, "fcurves"):
        for fc in action.fcurves:
            yield fc


def set_linear_action(obj):
    anim = obj.animation_data
    if anim is None or anim.action is None:
        return
    for fc in iter_action_fcurves(anim.action):
        fc.extrapolation = "LINEAR"
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def keyframe_linear_y(obj, x, y0, z, speed_y, f0=0, f1=TOTAL_FRAMES + 1):
    """Keyframe pure linear motion y(f) = y0 + speed_y * f / FPS."""
    obj.location = (x, y0 + speed_y * (f0 / FPS), z)
    obj.keyframe_insert(data_path="location", frame=f0)
    obj.location = (x, y0 + speed_y * (f1 / FPS), z)
    obj.keyframe_insert(data_path="location", frame=f1)
    set_linear_action(obj)


def keyframe_linear_wheel_spin(wheel_obj, forward_speed, radius=WHEEL_RADIUS, f0=0, f1=TOTAL_FRAMES + 1):
    """Spin wheel around local X matching ground travel distance (negative X rot moves forward +Y)."""
    rot0 = -(forward_speed * (f0 / FPS)) / radius
    rot1 = -(forward_speed * (f1 / FPS)) / radius
    wheel_obj.rotation_euler = (rot0, 0.0, 0.0)
    wheel_obj.keyframe_insert(data_path="rotation_euler", index=0, frame=f0)
    wheel_obj.rotation_euler = (rot1, 0.0, 0.0)
    wheel_obj.keyframe_insert(data_path="rotation_euler", index=0, frame=f1)
    set_linear_action(wheel_obj)


# =============================================================================
# 6. SHADER & MATERIAL BUILDERS (Blender 5.2 Principled BSDF Inputs)
# =============================================================================
def _get_principled(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return nt, bsdf


def _set_input(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def _mix_rgba(nodes, links, blend_type="MIX", factor=0.5, col_a=None, col_b=None):
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = blend_type
    mix.clamp_factor = True
    fac_in = mix.inputs[0]
    rgba_ins = [s for s in mix.inputs if s.type == "RGBA"]
    rgba_out = [s for s in mix.outputs if s.type == "RGBA"][0]
    fac_in.default_value = factor
    if col_a is not None:
        if hasattr(col_a, "node"):
            links.new(col_a, rgba_ins[0])
        else:
            rgba_ins[0].default_value = col_a
    if col_b is not None:
        if hasattr(col_b, "node"):
            links.new(col_b, rgba_ins[1])
        else:
            rgba_ins[1].default_value = col_b
    return mix, fac_in, rgba_ins[0], rgba_ins[1], rgba_out


def make_principled_mat(
    name,
    base_color=(0.5, 0.5, 0.5, 1.0),
    metallic=0.0,
    roughness=0.5,
    specular_ior_level=0.5,
    coat_weight=0.0,
    coat_roughness=0.05,
    transmission_weight=0.0,
    ior=1.45,
    emission_color=(0.0, 0.0, 0.0, 1.0),
    emission_strength=0.0,
):
    mat = bpy.data.materials.new(name)
    _, bsdf = _get_principled(mat)
    _set_input(bsdf, "Base Color", base_color)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "IOR", ior)
    _set_input(bsdf, "Specular IOR Level", specular_ior_level)
    _set_input(bsdf, "Coat Weight", coat_weight)
    _set_input(bsdf, "Coat Roughness", coat_roughness)
    _set_input(bsdf, "Transmission Weight", transmission_weight)
    _set_input(bsdf, "Emission Color", emission_color)
    _set_input(bsdf, "Emission Strength", emission_strength)
    return mat


def make_car_paint_mat(name, paint_rgba):
    """Metallic flake clear-coat automotive paint using Blender 5.2 Principled inputs."""
    mat = bpy.data.materials.new(name)
    nt, bsdf = _get_principled(mat)
    nodes, links = nt.nodes, nt.links

    # Subtle Fresnel color shift (darker grazing edge, rich metallic face)
    lw = nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.32
    dark_edge = (
        paint_rgba[0] * 0.28,
        paint_rgba[1] * 0.28,
        paint_rgba[2] * 0.34,
        1.0,
    )
    _, fac_in, _, _, col_out = _mix_rgba(nodes, links, "MIX", 0.5, paint_rgba, dark_edge)
    links.new(lw.outputs["Facing"], fac_in)
    links.new(col_out, bsdf.inputs["Base Color"])

    _set_input(bsdf, "Metallic", 0.84)
    _set_input(bsdf, "Roughness", 0.20)
    _set_input(bsdf, "Specular IOR Level", 0.65)
    _set_input(bsdf, "Coat Weight", 1.0)
    _set_input(bsdf, "Coat Roughness", 0.025)
    _set_input(bsdf, "Coat IOR", 1.55)
    return mat


def make_wet_asphalt_mat():
    """Wet reflective asphalt with noise-driven roughness 0.04..0.35 so puddles reflect."""
    mat = bpy.data.materials.new("Mat_WetAsphalt")
    nt, bsdf = _get_principled(mat)
    nodes, links = nt.nodes, nt.links

    tc = nodes.new("ShaderNodeTexCoord")

    # Elongated macro puddle noise along driving axis (+Y)
    mp_macro = nodes.new("ShaderNodeMapping")
    mp_macro.inputs["Scale"].default_value = (1.25, 0.38, 1.0)
    links.new(tc.outputs["Object"], mp_macro.inputs["Vector"])

    noise_macro = nodes.new("ShaderNodeTexNoise")
    noise_macro.inputs["Scale"].default_value = 0.20
    noise_macro.inputs["Detail"].default_value = 5.5
    noise_macro.inputs["Roughness"].default_value = 0.56
    links.new(mp_macro.outputs["Vector"], noise_macro.inputs["Vector"])

    # Medium breakup noise
    noise_med = nodes.new("ShaderNodeTexNoise")
    noise_med.inputs["Scale"].default_value = 1.45
    noise_med.inputs["Detail"].default_value = 6.0
    noise_med.inputs["Roughness"].default_value = 0.64
    links.new(tc.outputs["Object"], noise_med.inputs["Vector"])

    blend_n = nodes.new("ShaderNodeMix")
    blend_n.data_type = "FLOAT"
    blend_n.inputs[0].default_value = 0.28
    links.new(noise_macro.outputs["Fac"], blend_n.inputs[2])
    links.new(noise_med.outputs["Fac"], blend_n.inputs[3])

    # Puddle contrast ramp: 0.0 = mirror-wet puddle, 1.0 = damp satin tarmac
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.40
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(blend_n.outputs[0], ramp.inputs["Fac"])

    # Roughness strictly in [0.04, 0.35]
    rough_map = nodes.new("ShaderNodeMapRange")
    rough_map.clamp = True
    rough_map.inputs["From Min"].default_value = 0.0
    rough_map.inputs["From Max"].default_value = 1.0
    rough_map.inputs["To Min"].default_value = 0.04
    rough_map.inputs["To Max"].default_value = 0.35
    links.new(ramp.outputs["Color"], rough_map.inputs["Value"])
    links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Puddles are darker and carry stronger water clear-coat
    _, col_fac, _, _, col_out = _mix_rgba(
        nodes,
        links,
        "MIX",
        0.5,
        (0.012, 0.013, 0.017, 1.0),  # Deep wet puddle
        (0.036, 0.038, 0.044, 1.0),  # Damp tarmac
    )
    links.new(ramp.outputs["Color"], col_fac)
    links.new(col_out, bsdf.inputs["Base Color"])

    coat_map = nodes.new("ShaderNodeMapRange")
    coat_map.clamp = True
    coat_map.inputs["From Min"].default_value = 0.0
    coat_map.inputs["From Max"].default_value = 1.0
    coat_map.inputs["To Min"].default_value = 0.90
    coat_map.inputs["To Max"].default_value = 0.15
    links.new(ramp.outputs["Color"], coat_map.inputs["Value"])
    links.new(coat_map.outputs["Result"], bsdf.inputs["Coat Weight"])

    _set_input(bsdf, "Coat Roughness", 0.02)
    _set_input(bsdf, "Specular IOR Level", 0.62)
    _set_input(bsdf, "Metallic", 0.0)

    # Fine tarmac aggregate bump, flattened inside puddles
    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 42.0
    noise_fine.inputs["Detail"].default_value = 7.0
    noise_fine.inputs["Roughness"].default_value = 0.70
    links.new(tc.outputs["Object"], noise_fine.inputs["Vector"])

    bump_str = nodes.new("ShaderNodeMapRange")
    bump_str.clamp = True
    bump_str.inputs["From Min"].default_value = 0.0
    bump_str.inputs["From Max"].default_value = 1.0
    bump_str.inputs["To Min"].default_value = 0.01
    bump_str.inputs["To Max"].default_value = 0.16
    links.new(ramp.outputs["Color"], bump_str.inputs["Value"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 0.012
    links.new(bump_str.outputs["Result"], bump.inputs["Strength"])
    links.new(noise_fine.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def make_road_marking_mat(name, color_rgba):
    mat = bpy.data.materials.new(name)
    nt, bsdf = _get_principled(mat)
    nodes, links = nt.nodes, nt.links

    tc = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 0.35
    noise.inputs["Detail"].default_value = 4.0
    links.new(tc.outputs["Object"], noise.inputs["Vector"])

    rmap = nodes.new("ShaderNodeMapRange")
    rmap.clamp = True
    rmap.inputs["From Min"].default_value = 0.35
    rmap.inputs["From Max"].default_value = 0.70
    rmap.inputs["To Min"].default_value = 0.07
    rmap.inputs["To Max"].default_value = 0.34
    links.new(noise.outputs["Fac"], rmap.inputs["Value"])
    links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])

    _set_input(bsdf, "Base Color", color_rgba)
    _set_input(bsdf, "Specular IOR Level", 0.55)
    _set_input(bsdf, "Coat Weight", 0.35)
    _set_input(bsdf, "Coat Roughness", 0.05)
    return mat


def make_concrete_mat(name, base_rgba, wet_gloss=False):
    mat = bpy.data.materials.new(name)
    nt, bsdf = _get_principled(mat)
    nodes, links = nt.nodes, nt.links

    tc = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.6
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.65
    links.new(tc.outputs["Object"], noise.inputs["Vector"])

    dark = (base_rgba[0] * 0.55, base_rgba[1] * 0.55, base_rgba[2] * 0.58, 1.0)
    _, fac_in, _, _, col_out = _mix_rgba(nodes, links, "MIX", 0.5, dark, base_rgba)
    links.new(noise.outputs["Fac"], fac_in)
    links.new(col_out, bsdf.inputs["Base Color"])

    rmap = nodes.new("ShaderNodeMapRange")
    rmap.clamp = True
    rmap.inputs["From Min"].default_value = 0.35
    rmap.inputs["From Max"].default_value = 0.72
    rmap.inputs["To Min"].default_value = 0.14 if wet_gloss else 0.55
    rmap.inputs["To Max"].default_value = 0.48 if wet_gloss else 0.85
    links.new(noise.outputs["Fac"], rmap.inputs["Value"])
    links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.015
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    _set_input(bsdf, "Coat Weight", 0.30 if wet_gloss else 0.0)
    _set_input(bsdf, "Coat Roughness", 0.06)
    _set_input(bsdf, "Specular IOR Level", 0.52)
    return mat


def make_ocean_mat():
    mat = bpy.data.materials.new("Mat_OceanWater")
    nt, bsdf = _get_principled(mat)
    nodes, links = nt.nodes, nt.links

    tc = nodes.new("ShaderNodeTexCoord")

    # Swells oriented roughly parallel to the coastline (stretched along Y)
    mp1 = nodes.new("ShaderNodeMapping")
    mp1.inputs["Scale"].default_value = (0.45, 0.10, 1.0)
    links.new(tc.outputs["Object"], mp1.inputs["Vector"])

    n1 = nodes.new("ShaderNodeTexNoise")
    n1.inputs["Scale"].default_value = 0.55
    n1.inputs["Detail"].default_value = 5.0
    n1.inputs["Roughness"].default_value = 0.55
    links.new(mp1.outputs["Vector"], n1.inputs["Vector"])

    mp2 = nodes.new("ShaderNodeMapping")
    mp2.inputs["Scale"].default_value = (1.6, 0.45, 1.0)
    links.new(tc.outputs["Object"], mp2.inputs["Vector"])

    n2 = nodes.new("ShaderNodeTexNoise")
    n2.inputs["Scale"].default_value = 1.9
    n2.inputs["Detail"].default_value = 6.0
    n2.inputs["Roughness"].default_value = 0.60
    links.new(mp2.outputs["Vector"], n2.inputs["Vector"])

    mix_h = nodes.new("ShaderNodeMix")
    mix_h.data_type = "FLOAT"
    mix_h.inputs[0].default_value = 0.35
    links.new(n1.outputs["Fac"], mix_h.inputs[2])
    links.new(n2.outputs["Fac"], mix_h.inputs[3])

    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.24
    bump.inputs["Distance"].default_value = 0.14
    links.new(mix_h.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    _set_input(bsdf, "Base Color", (0.004, 0.018, 0.032, 1.0))
    _set_input(bsdf, "Metallic", 0.0)
    _set_input(bsdf, "Roughness", 0.055)
    _set_input(bsdf, "IOR", 1.333)
    _set_input(bsdf, "Specular IOR Level", 0.65)
    _set_input(bsdf, "Coat Weight", 0.45)
    _set_input(bsdf, "Coat Roughness", 0.02)
    return mat


def make_neon_mat(name, color_rgba, strength=11.0):
    return make_principled_mat(
        name=name,
        base_color=(color_rgba[0] * 0.4, color_rgba[1] * 0.4, color_rgba[2] * 0.4, 1.0),
        roughness=0.15,
        coat_weight=0.6,
        emission_color=color_rgba,
        emission_strength=strength,
    )


# =============================================================================
# 7. WORLD LIGHTING (HDRI + Brightest-Pixel Sun, or Procedural Dusk Sky)
# =============================================================================
def _find_hdri_brightest_direction(img):
    """Locate the brightest upper-hemisphere pixel in an equirectangular HDRI using NumPy."""
    w, h = img.size[0], img.size[1]
    if w <= 0 or h <= 0:
        return DEFAULT_SUN_DIR.copy()

    pixels = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(pixels)
    rgb = pixels.reshape((h, w, 4))[:, :, :3]

    stride = max(1, min(w, h) // 256)
    sub = rgb[::stride, ::stride, :]
    lum = 0.2126 * sub[:, :, 0] + 0.7152 * sub[:, :, 1] + 0.0722 * sub[:, :, 2]

    half_h = sub.shape[0] // 2
    upper = lum[half_h:, :]
    idx = int(np.argmax(upper))
    py, px = divmod(idx, upper.shape[1])

    u = (px + 0.5) / upper.shape[1]
    v = (half_h + py + 0.5) / sub.shape[0]

    elev = max(math.radians(4.0), min(math.radians(26.0), (v - 0.5) * math.pi))
    azim = (0.5 - u) * 2.0 * math.pi
    return Vector(
        (math.cos(elev) * math.cos(azim), math.cos(elev) * math.sin(azim), math.sin(elev))
    ).normalized()


def setup_world_and_sun(scene, hdri_path, light_coll):
    world = bpy.data.worlds.new("NeonCoastDuskWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (650, 0)
    bg = nodes.new("ShaderNodeBackground")
    bg.location = (420, 0)
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    sun_dir = DEFAULT_SUN_DIR.copy()
    used_hdri = False

    if hdri_path and os.path.isfile(hdri_path):
        try:
            img = bpy.data.images.load(hdri_path, check_existing=True)
            sun_dir = _find_hdri_brightest_direction(img)

            tc = nodes.new("ShaderNodeTexCoord")
            env = nodes.new("ShaderNodeTexEnvironment")
            env.image = img
            links.new(tc.outputs["Generated"], env.inputs["Vector"])
            links.new(env.outputs["Color"], bg.inputs["Color"])
            bg.inputs["Strength"].default_value = 0.90
            used_hdri = True
            print(f"[World] Loaded sunset HDRI: {hdri_path} | brightest dir={tuple(round(c, 3) for c in sun_dir)}")
        except Exception as exc:
            print(f"[World] Failed loading HDRI '{hdri_path}' ({exc}); using procedural dusk sky.")

    if not used_hdri:
        # Rich procedural coastal dusk sunset sky with wispy twilight clouds & sun afterglow
        tc = nodes.new("ShaderNodeTexCoord")
        sep = nodes.new("ShaderNodeSeparateXYZ")
        links.new(tc.outputs["Generated"], sep.inputs["Vector"])

        # Vertical gradient elevation [0..1]
        z_map = nodes.new("ShaderNodeMapRange")
        z_map.clamp = True
        z_map.inputs["From Min"].default_value = -0.04
        z_map.inputs["From Max"].default_value = 0.56
        z_map.inputs["To Min"].default_value = 0.0
        z_map.inputs["To Max"].default_value = 1.0
        links.new(sep.outputs["Z"], z_map.inputs["Value"])

        sky_ramp = nodes.new("ShaderNodeValToRGB")
        cr = sky_ramp.color_ramp
        cr.elements[0].position = 0.00
        cr.elements[0].color = (0.012, 0.015, 0.032, 1.0)  # Below horizon navy
        cr.elements[1].position = 1.00
        cr.elements[1].color = (0.010, 0.014, 0.044, 1.0)  # Midnight indigo zenith
        e1 = cr.elements.new(0.08)
        e1.color = (0.92, 0.25, 0.055, 1.0)                # Sunset tangerine horizon
        e2 = cr.elements.new(0.20)
        e2.color = (0.46, 0.095, 0.17, 1.0)                # Dusk rose-magenta band
        e3 = cr.elements.new(0.46)
        e3.color = (0.065, 0.042, 0.16, 1.0)               # Twilight royal violet
        links.new(z_map.outputs["Result"], sky_ramp.inputs["Fac"])

        # Directional sunset glow + subtle setting sun disc toward DEFAULT_SUN_DIR
        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = (sun_dir.x, sun_dir.y, sun_dir.z)
        links.new(tc.outputs["Generated"], dot.inputs[0])

        dot_clamp = nodes.new("ShaderNodeMapRange")
        dot_clamp.clamp = True
        dot_clamp.inputs["From Min"].default_value = 0.0
        dot_clamp.inputs["From Max"].default_value = 1.0
        dot_clamp.inputs["To Min"].default_value = 0.0
        dot_clamp.inputs["To Max"].default_value = 1.0
        links.new(dot.outputs["Value"], dot_clamp.inputs["Value"])

        # Horizon attenuation so sun glow stays low over the sea
        hor_mask = nodes.new("ShaderNodeMapRange")
        hor_mask.clamp = True
        hor_mask.inputs["From Min"].default_value = 0.0
        hor_mask.inputs["From Max"].default_value = 0.34
        hor_mask.inputs["To Min"].default_value = 1.0
        hor_mask.inputs["To Max"].default_value = 0.0
        links.new(sep.outputs["Z"], hor_mask.inputs["Value"])

        glow_pow = nodes.new("ShaderNodeMath")
        glow_pow.operation = "POWER"
        glow_pow.inputs[1].default_value = 5.5
        links.new(dot_clamp.outputs["Result"], glow_pow.inputs[0])

        glow_fac = nodes.new("ShaderNodeMath")
        glow_fac.operation = "MULTIPLY"
        links.new(glow_pow.outputs["Value"], glow_fac.inputs[0])
        links.new(hor_mask.outputs["Result"], glow_fac.inputs[1])

        _, g_fac, _, _, sky_plus_glow = _mix_rgba(
            nodes,
            links,
            blend_type="ADD",
            factor=0.75,
            col_a=sky_ramp.outputs["Color"],
            col_b=(0.95, 0.34, 0.07, 1.0),
        )
        links.new(glow_fac.outputs["Value"], g_fac)

        # Compact warm sun halo over the ocean horizon
        disc_pow = nodes.new("ShaderNodeMath")
        disc_pow.operation = "POWER"
        disc_pow.inputs[1].default_value = 180.0
        links.new(dot_clamp.outputs["Result"], disc_pow.inputs[0])

        _, d_fac, _, _, sky_plus_sun = _mix_rgba(
            nodes,
            links,
            blend_type="ADD",
            factor=1.0,
            col_a=sky_plus_glow,
            col_b=(2.8, 1.25, 0.32, 1.0),
        )
        links.new(disc_pow.outputs["Value"], d_fac)

        # Wispy dusk clouds catching sunset glow
        mp_cloud = nodes.new("ShaderNodeMapping")
        mp_cloud.inputs["Scale"].default_value = (2.8, 2.8, 14.0)
        links.new(tc.outputs["Generated"], mp_cloud.inputs["Vector"])

        c_noise = nodes.new("ShaderNodeTexNoise")
        c_noise.inputs["Scale"].default_value = 1.35
        c_noise.inputs["Detail"].default_value = 6.0
        c_noise.inputs["Roughness"].default_value = 0.62
        c_noise.inputs["Distortion"].default_value = 0.35
        links.new(mp_cloud.outputs["Vector"], c_noise.inputs["Vector"])

        c_ramp = nodes.new("ShaderNodeValToRGB")
        c_ramp.color_ramp.elements[0].position = 0.48
        c_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        c_ramp.color_ramp.elements[1].position = 0.78
        c_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        links.new(c_noise.outputs["Fac"], c_ramp.inputs["Fac"])

        # Mask clouds to elevation 0.04..0.44
        c_low = nodes.new("ShaderNodeMapRange")
        c_low.clamp = True
        c_low.inputs["From Min"].default_value = 0.03
        c_low.inputs["From Max"].default_value = 0.12
        c_low.inputs["To Min"].default_value = 0.0
        c_low.inputs["To Max"].default_value = 1.0
        links.new(sep.outputs["Z"], c_low.inputs["Value"])

        c_hi = nodes.new("ShaderNodeMapRange")
        c_hi.clamp = True
        c_hi.inputs["From Min"].default_value = 0.22
        c_hi.inputs["From Max"].default_value = 0.48
        c_hi.inputs["To Min"].default_value = 1.0
        c_hi.inputs["To Max"].default_value = 0.0
        links.new(sep.outputs["Z"], c_hi.inputs["Value"])

        c_band = nodes.new("ShaderNodeMath")
        c_band.operation = "MULTIPLY"
        links.new(c_low.outputs["Result"], c_band.inputs[0])
        links.new(c_hi.outputs["Result"], c_band.inputs[1])

        c_mask = nodes.new("ShaderNodeMath")
        c_mask.operation = "MULTIPLY"
        links.new(c_ramp.outputs["Color"], c_mask.inputs[0])
        links.new(c_band.outputs["Value"], c_mask.inputs[1])

        c_amt = nodes.new("ShaderNodeMath")
        c_amt.operation = "MULTIPLY"
        c_amt.inputs[1].default_value = 0.36
        links.new(c_mask.outputs["Value"], c_amt.inputs[0])

        _, cloud_fac_in, _, _, final_sky = _mix_rgba(
            nodes,
            links,
            blend_type="MIX",
            factor=0.35,
            col_a=sky_plus_sun,
            col_b=(0.74, 0.20, 0.22, 1.0),
        )
        links.new(c_amt.outputs["Value"], cloud_fac_in)

        links.new(final_sky, bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.85
        print("[World] Procedural dusk sunset gradient sky configured.")

    # Low orange Sun lamp aimed along sun_dir (rays travel along -sun_dir)
    sun_data = bpy.data.lights.new("DuskSunsetSun", type="SUN")
    sun_data.color = (1.0, 0.45, 0.16)
    sun_data.energy = 1.65
    sun_data.angle = math.radians(3.5)
    sun_obj = bpy.data.objects.new("DuskSunsetSun", sun_data)
    sun_obj.location = (0.0, 0.0, 40.0)
    sun_obj.rotation_euler = (-sun_dir).to_track_quat("-Z", "Y").to_euler()
    light_coll.objects.link(sun_obj)


# =============================================================================
# 8. PROCEDURAL SPORTS CAR (Lofted Quad Cage + Subsurf + Boolean Wheel Arches)
# =============================================================================
# Cross-sections: (y, half_width, floor, shoulder_height, roof_height, roof_half_width)
CAR_SECTIONS = [
    (-2.26, 0.72, 0.26, 0.65, 0.69, 0.56),  # 0: Rear fascia tail tip
    (-2.18, 0.89, 0.22, 0.76, 0.80, 0.68),  # 1: Rear bumper lip / deck edge
    (-1.96, 0.96, 0.16, 0.84, 0.87, 0.68),  # 2: Rear deck
    (-1.54, 0.99, 0.14, 0.86, 0.95, 0.64),  # 3: Wide rear haunch / fastback base
    (-1.12, 0.98, 0.14, 0.85, 1.09, 0.60),  # 4: Fastback mid-slope
    (-0.62, 0.93, 0.14, 0.82, 1.21, 0.57),  # 5: Rear roof peak (C-pillar)
    (-0.10, 0.91, 0.14, 0.80, 1.23, 0.57),  # 6: Cockpit roof apex
    (0.42,  0.92, 0.14, 0.79, 1.19, 0.56),  # 7: Windshield header (A-pillar)
    (0.96,  0.95, 0.14, 0.79, 0.85, 0.65),  # 8: Windshield cowl / base
    (1.48,  0.96, 0.14, 0.78, 0.80, 0.66),  # 9: Front fender arch crown
    (1.92,  0.89, 0.14, 0.64, 0.67, 0.60),  # 10: Sloping front hood
    (2.18,  0.78, 0.15, 0.48, 0.51, 0.52),  # 11: Front bumper nose
    (2.28,  0.64, 0.18, 0.34, 0.36, 0.42),  # 12: Front splitter tip
]


def _make_car_section_ring(sec):
    """Build 12 symmetric cross-section points (pure quad cage topology) from a section tuple."""
    y, hw, fl, sh, rh, rhw = sec
    sill_z = fl + (sh - fl) * 0.36
    tuck_z = sh + (rh - sh) * 0.18
    tuck_x = hw * 0.82 + rhw * 0.18
    return [
        (-hw * 0.42, y, fl),           # 0: bottom-left inner
        (-hw * 0.84, y, fl + 0.015),   # 1: bottom-left rocker
        (-hw * 0.99, y, sill_z),       # 2: left lower sill
        (-hw,        y, sh),           # 3: left shoulder beltline
        (-tuck_x,    y, tuck_z),       # 4: left shoulder deck tuck
        (-rhw,       y, rh),           # 5: left roof / hood rail
        (rhw,        y, rh),           # 6: right roof / hood rail
        (tuck_x,     y, tuck_z),       # 7: right shoulder deck tuck
        (hw,         y, sh),           # 8: right shoulder beltline
        (hw * 0.99,  y, sill_z),       # 9: right lower sill
        (hw * 0.84,  y, fl + 0.015),   # 10: bottom-right rocker
        (hw * 0.42,  y, fl),           # 11: bottom-right inner
    ]


def _build_wheel_arch_cutter_mesh(trim_mat):
    bm = bmesh.new()
    arch_specs = [
        # (center_x, center_y, center_z, radius, depth_x)
        (-0.88, -WHEELBASE_HALF, 0.355, 0.395, 0.92),  # Rear Left
        (0.88,  -WHEELBASE_HALF, 0.355, 0.395, 0.92),  # Rear Right
        (-0.88,  WHEELBASE_HALF, 0.345, 0.382, 0.90),  # Front Left
        (0.88,   WHEELBASE_HALF, 0.345, 0.382, 0.90),  # Front Right
    ]
    rot_y90 = Matrix.Rotation(math.pi / 2.0, 4, "Y")
    for cx, cy, cz, rad, depth in arch_specs:
        mat = Matrix.Translation((cx, cy, cz)) @ rot_y90
        bmesh.ops.create_cone(
            bm,
            cap_ends=True,
            cap_tris=False,
            segments=32,
            radius1=rad,
            radius2=rad,
            depth=depth,
            matrix=mat,
        )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("_TempWheelArchCutter")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(trim_mat)
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    return mesh


def build_car_body_mesh(paint_mat, glass_mat, trim_mat):
    """
    Loft CAR_SECTIONS into a watertight quad cage, mark glass faces directly on the cage,
    apply Subdivision Surface + Boolean cylinder wheel-arch cuts, and return the baked mesh.
    Material slots: 0=paint, 1=glass, 2=matte black trim/wheel-well liner.
    """
    bm = bmesh.new()
    crease_layer = None
    try:
        crease_layer = bm.edges.layers.float.get("crease_edge") or bm.edges.layers.float.new("crease_edge")
    except Exception:
        crease_layer = None

    rings = []
    for sec in CAR_SECTIONS:
        pts = _make_car_section_ring(sec)
        rings.append([bm.verts.new(p) for p in pts])

    n_pts = len(rings[0])
    n_sec = len(rings)

    # Loft quad faces between consecutive cross-section rings
    for i in range(n_sec - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for k in range(n_pts):
            kn = (k + 1) % n_pts
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.smooth = True

            # Mark material index directly on the quad cage
            mat_idx = 0  # Default: car paint
            if k in (0, 10, 11):
                mat_idx = 2  # Matte black underbody floor
            elif k == 5 and i in (3, 4, 7):
                mat_idx = 1  # Rear fastback glass (3, 4) & front windshield (7)
            elif k in (4, 6) and i in (4, 5, 6):
                mat_idx = 1  # Left & right side greenhouse windows
            f.material_index = mat_idx

    # Pure-quad watertight rear cap (ring 0) & front cap (ring -1)
    cap_pairs = ((0, 1, 10, 11), (1, 2, 9, 10), (2, 3, 8, 9), (3, 4, 7, 8), (4, 5, 6, 7))
    rear_r = rings[0]
    for ci, (a, b, c, d) in enumerate(cap_pairs):
        f = bm.faces.new((rear_r[a], rear_r[d], rear_r[c], rear_r[b]))
        f.smooth = True
        f.material_index = 2 if ci >= 1 else 2  # Matte rear fascia pocket

    front_r = rings[-1]
    for ci, (a, b, c, d) in enumerate(cap_pairs):
        f = bm.faces.new((front_r[a], front_r[b], front_r[c], front_r[d]))
        f.smooth = True
        f.material_index = 2 if ci in (1, 2) else 0  # Front grille intake

    # Subtle automotive character-line creases along shoulder, rear tail lip, and window frames
    if crease_layer is not None:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        shoulder_verts = set()
        for i, r in enumerate(rings):
            shoulder_verts.add(r[3])
            shoulder_verts.add(r[8])
        for e in bm.edges:
            v0, v1 = e.verts
            if v0 in shoulder_verts and v1 in shoulder_verts:
                e[crease_layer] = 0.35
            elif len(e.link_faces) == 2:
                m0, m1 = e.link_faces[0].material_index, e.link_faces[1].material_index
                if m0 != m1:
                    e[crease_layer] = 0.55

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    cage_mesh = bpy.data.meshes.new("_TempCarCage")
    bm.to_mesh(cage_mesh)
    bm.free()
    for m in (paint_mat, glass_mat, trim_mat):
        cage_mesh.materials.append(m)

    scene = bpy.context.scene
    temp_car = bpy.data.objects.new("_TempCarBuild", cage_mesh)
    scene.collection.objects.link(temp_car)

    cutter_mesh = _build_wheel_arch_cutter_mesh(trim_mat)
    cutter_obj = bpy.data.objects.new("_TempCarArchCutter", cutter_mesh)
    scene.collection.objects.link(cutter_obj)

    # Modifier 1: Subdivision Surface
    sub = temp_car.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = 2
    sub.render_levels = 2

    # Modifier 2: Boolean cylinder wheel arch cutouts
    bool_mod = temp_car.modifiers.new(name="WheelArchCut", type="BOOLEAN")
    bool_mod.operation = "DIFFERENCE"
    bool_mod.object = cutter_obj
    try:
        bool_mod.solver = "EXACT"
    except Exception:
        pass

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_car = temp_car.evaluated_get(depsgraph)
    baked_mesh = bpy.data.meshes.new_from_object(
        eval_car, preserve_all_data_layers=True, depsgraph=depsgraph
    )
    baked_mesh.name = "SportsCarBodyMesh"

    if len(baked_mesh.materials) == 0:
        for m in (paint_mat, glass_mat, trim_mat):
            baked_mesh.materials.append(m)

    # Clean up temporary modifier build objects
    bpy.data.objects.remove(temp_car, do_unlink=True)
    bpy.data.objects.remove(cutter_obj, do_unlink=True)
    bpy.data.meshes.remove(cage_mesh)
    bpy.data.meshes.remove(cutter_mesh)

    return baked_mesh


def build_wheel_mesh(tire_mat, rim_mat, disc_mat):
    """Build a detailed sports car wheel (sculpted rubber tire, deep alloy rim, 10 spokes, brake disc)."""
    bm = bmesh.new()
    segs = 32
    r_outer = WHEEL_RADIUS      # 0.34 m
    r_rim = 0.235               # 19-inch alloy look
    half_w = 0.135

    # Tire cross-section profile around X axis: (x_offset, radial_dist)
    tire_profile = [
        (-half_w * 0.85, r_rim),
        (-half_w,        r_rim + 0.045),
        (-half_w * 0.96, r_outer - 0.015),
        (-half_w * 0.72, r_outer),
        (half_w * 0.72,  r_outer),
        (half_w * 0.96,  r_outer - 0.015),
        (half_w,         r_rim + 0.045),
        (half_w * 0.85,  r_rim),
    ]
    rings = []
    for s in range(segs):
        ang = (2.0 * math.pi * s) / segs
        ca, sa = math.cos(ang), math.sin(ang)
        rings.append([bm.verts.new((px, ca * pr, sa * pr)) for px, pr in tire_profile])

    np_prof = len(tire_profile)
    for s in range(segs):
        sn = (s + 1) % segs
        for p in range(np_prof - 1):
            f = bm.faces.new((rings[s][p], rings[s][p + 1], rings[sn][p + 1], rings[sn][p]))
            f.smooth = True
            f.material_index = 0  # Rubber tire

    # Alloy rim barrel + outer lip
    rim_profile = [
        (-half_w * 0.85, r_rim),
        (-half_w * 0.82, r_rim - 0.018),
        (half_w * 0.78,  r_rim - 0.022),
        (half_w * 0.86,  r_rim),
    ]
    r_rings = []
    for s in range(segs):
        ang = (2.0 * math.pi * s) / segs
        ca, sa = math.cos(ang), math.sin(ang)
        r_rings.append([bm.verts.new((px, ca * pr, sa * pr)) for px, pr in rim_profile])
    for s in range(segs):
        sn = (s + 1) % segs
        for p in range(len(rim_profile) - 1):
            f = bm.faces.new((r_rings[s][p], r_rings[s][p + 1], r_rings[sn][p + 1], r_rings[sn][p]))
            f.smooth = True
            f.material_index = 1  # Alloy rim

    # Hub cap & brake disc
    rot_y90 = Matrix.Rotation(math.pi / 2.0, 4, "Y")
    res_hub = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=20,
        radius1=0.058,
        radius2=0.052,
        depth=0.14,
        matrix=Matrix.Translation((0.02, 0.0, 0.0)) @ rot_y90,
    )
    for v in res_hub["verts"]:
        for f in v.link_faces:
            f.material_index = 1
            f.smooth = True

    res_disc = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=24,
        radius1=0.175,
        radius2=0.175,
        depth=0.024,
        matrix=Matrix.Translation((-0.03, 0.0, 0.0)) @ rot_y90,
    )
    for v in res_disc["verts"]:
        for f in v.link_faces:
            f.material_index = 2
            f.smooth = True

    # 10 sporty Y-paired alloy spokes
    for pair_idx in range(5):
        base_ang = (2.0 * math.pi * pair_idx) / 5.0
        for delta in (-0.11, 0.11):
            ang = base_ang + delta
            spoke_len = r_rim - 0.048
            mid_r = 0.048 + spoke_len * 0.5
            mat = (
                Matrix.Translation((0.055, math.cos(ang) * mid_r, math.sin(ang) * mid_r))
                @ Matrix.Rotation(ang, 4, "X")
                @ Matrix.Diagonal((0.024, spoke_len, 0.020, 1.0))
            )
            res_sp = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
            for v in res_sp["verts"]:
                for f in v.link_faces:
                    f.material_index = 1
                    f.smooth = False

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("SportsCarWheelMesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (tire_mat, rim_mat, disc_mat):
        mesh.materials.append(m)
    return mesh


def build_car_rear_lightbar_mesh(trim_mat, tail_led_mat):
    """Separate sculpted full-width rear LED light bar + outer signature lamps + 3rd brake strip."""
    bm = bmesh.new()

    def add_curved_strip(xs, y_center, y_curve, z_center, height, depth, mat_idx):
        for i in range(len(xs) - 1):
            x0, x1 = xs[i], xs[i + 1]
            xm = 0.5 * (x0 + x1)
            seg_w = abs(x1 - x0) + 0.004
            ym = y_center + y_curve * (xm * xm)
            ang_z = math.atan2(2.0 * y_curve * xm, 1.0)
            mat = (
                Matrix.Translation((xm, ym, z_center))
                @ Matrix.Rotation(ang_z, 4, "Z")
                @ Matrix.Diagonal((seg_w, depth, height, 1.0))
            )
            res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
            for v in res["verts"]:
                for f in v.link_faces:
                    f.material_index = mat_idx

    # Recessed dark bezel housing across rear fascia
    xs_bezel = [(-0.78 + 1.56 * i / 12) for i in range(13)]
    add_curved_strip(xs_bezel, -2.235, 0.14, 0.695, 0.115, 0.075, 0)

    # Full-width glowing crimson LED blade
    xs_led = [(-0.75 + 1.50 * i / 14) for i in range(15)]
    add_curved_strip(xs_led, -2.268, 0.14, 0.698, 0.036, 0.032, 1)

    # Outer dual tail-lamp signature accent pods
    for side in (-1.0, 1.0):
        mat = (
            Matrix.Translation((side * 0.61, -2.215, 0.698))
            @ Matrix.Rotation(side * 0.16, 4, "Z")
            @ Matrix.Diagonal((0.26, 0.038, 0.072, 1.0))
        )
        res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
        for v in res["verts"]:
            for f in v.link_faces:
                f.material_index = 1

    # Subtle high-mount third brake strip at top of rear fastback
    mat_chmsl = Matrix.Translation((0.0, -0.68, 1.195)) @ Matrix.Diagonal((0.36, 0.03, 0.018, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_chmsl)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = 1

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("SportsCarRearLightBarMesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(trim_mat)
    mesh.materials.append(tail_led_mat)
    return mesh


def build_car_diffuser_mesh(trim_mat, chrome_mat):
    """Separate rear aerodynamic diffuser with vertical strakes, quad exhausts, front splitter & rear spoiler."""
    bm = bmesh.new()

    def add_box(pos, scale, rot_euler=(0.0, 0.0, 0.0), mat_idx=0):
        mat = (
            Matrix.Translation(pos)
            @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
        )
        res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
        for v in res["verts"]:
            for f in v.link_faces:
                f.material_index = mat_idx

    # Main sculpted rear diffuser tray
    add_box((0.0, -2.10, 0.22), (1.42, 0.34, 0.15), (-0.12, 0.0, 0.0), 0)

    # 6 sharp vertical diffuser aero fins
    for fx in (-0.54, -0.34, -0.12, 0.12, 0.34, 0.54):
        add_box((fx, -2.19, 0.21), (0.024, 0.24, 0.16), (-0.10, 0.0, 0.0), 0)

    # Quad brushed-titanium circular exhaust tips
    rot_x90 = Matrix.Rotation(math.pi / 2.0, 4, "X")
    for ex in (-0.64, -0.51, 0.51, 0.64):
        mat = Matrix.Translation((ex, -2.23, 0.235)) @ rot_x90
        res = bmesh.ops.create_cone(
            bm, cap_ends=True, segments=18, radius1=0.044, radius2=0.042, depth=0.14, matrix=mat
        )
        for v in res["verts"]:
            for f in v.link_faces:
                f.material_index = 1
                f.smooth = True

    # Low-profile carbon rear lip spoiler
    add_box((0.0, -2.06, 0.875), (1.36, 0.14, 0.032), (0.14, 0.0, 0.0), 0)
    for sx in (-0.42, 0.42):
        add_box((sx, -2.04, 0.845), (0.04, 0.10, 0.055), (0.0, 0.0, 0.0), 0)

    # Front carbon aerodynamic splitter
    add_box((0.0, 2.23, 0.155), (1.48, 0.22, 0.032), (0.0, 0.0, 0.0), 0)

    # Sleek aerodynamic side mirror housings on stalks
    for side in (-1.0, 1.0):
        add_box((side * 0.94, 0.56, 0.835), (0.12, 0.06, 0.03), (0.0, side * 0.22, 0.0), 0)
        add_box((side * 1.03, 0.55, 0.865), (0.16, 0.12, 0.075), (0.0, 0.0, -side * 0.18), 0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("SportsCarDiffuserMesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(trim_mat)
    mesh.materials.append(chrome_mat)
    return mesh


def build_car_headlights_mesh(trim_mat, head_led_mat):
    """Separate front LED DRL headlight pods."""
    bm = bmesh.new()
    for side in (-1.0, 1.0):
        # Dark housing
        mat_h = (
            Matrix.Translation((side * 0.62, 2.09, 0.54))
            @ Euler((0.18, 0.0, -side * 0.32), "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((0.30, 0.16, 0.075, 1.0))
        )
        res_h = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_h)
        for v in res_h["verts"]:
            for f in v.link_faces:
                f.material_index = 0

        # Glowing crisp LED headlight blade
        mat_l = (
            Matrix.Translation((side * 0.63, 2.13, 0.545))
            @ Euler((0.18, 0.0, -side * 0.32), "XYZ").to_matrix().to_4x4()
            @ Matrix.Diagonal((0.28, 0.06, 0.044, 1.0))
        )
        res_l = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_l)
        for v in res_l["verts"]:
            for f in v.link_faces:
                f.material_index = 1

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("SportsCarHeadlightsMesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(trim_mat)
    mesh.materials.append(head_led_mat)
    return mesh


def build_car_plate_mesh(trim_mat, plate_mat, plate_lamp_mat):
    """Separate rear license plate backing, frame, and tiny overhead plate lamp."""
    bm = bmesh.new()
    # Metallic frame
    mat_f = Matrix.Translation((0.0, -2.245, 0.47)) @ Matrix.Diagonal((0.50, 0.025, 0.125, 1.0))
    res_f = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_f)
    for v in res_f["verts"]:
        for f in v.link_faces:
            f.material_index = 0

    # Reflective white/silver plate face
    mat_p = Matrix.Translation((0.0, -2.258, 0.47)) @ Matrix.Diagonal((0.46, 0.012, 0.102, 1.0))
    res_p = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_p)
    for v in res_p["verts"]:
        for f in v.link_faces:
            f.material_index = 1

    # Subtle plate illumination bar
    mat_l = Matrix.Translation((0.0, -2.262, 0.545)) @ Matrix.Diagonal((0.24, 0.018, 0.014, 1.0))
    res_l = bmesh.ops.create_cube(bm, size=1.0, matrix=mat_l)
    for v in res_l["verts"]:
        for f in v.link_faces:
            f.material_index = 2

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("SportsCarPlateMesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (trim_mat, plate_mat, plate_lamp_mat):
        mesh.materials.append(m)
    return mesh


def spawn_sports_car(
    name,
    coll,
    shared_meshes,
    paint_mat,
    x_pos,
    y0,
    speed_y,
    facing_oncoming=False,
    add_headlight_spots=False,
    add_taillight_bounce=False,
    plate_text_mat=None,
):
    """
    Instantiate a complete animated sports car reusing the shared procedural car meshes.
    Overrides only material slot 0 on the body object so traffic cars share the exact mesh datablock.
    """
    root = bpy.data.objects.new(f"{name}_Root", None)
    root.empty_display_type = "PLAIN_AXES"
    root.empty_display_size = 0.5
    coll.objects.link(root)

    if facing_oncoming:
        root.rotation_euler = (0.0, 0.0, math.pi)

    keyframe_linear_y(root, x_pos, y0, 0.0, speed_y)

    # Body (shared mesh, object-level paint override in slot 0)
    body_obj = bpy.data.objects.new(f"{name}_Body", shared_meshes["body"])
    coll.objects.link(body_obj)
    body_obj.parent = root
    body_obj.material_slots[0].link = "OBJECT"
    body_obj.material_slots[0].material = paint_mat

    # Rear light bar, diffuser, plate, headlights
    for key, suffix in (
        ("lightbar", "LightBar"),
        ("diffuser", "Diffuser"),
        ("plate", "Plate"),
    ):
        part = bpy.data.objects.new(f"{name}_{suffix}", shared_meshes[key])
        coll.objects.link(part)
        part.parent = root

    hl_mesh = shared_meshes["headlights_oncoming"] if facing_oncoming else shared_meshes["headlights_hero"]
    hl_obj = bpy.data.objects.new(f"{name}_Headlights", hl_mesh)
    coll.objects.link(hl_obj)
    hl_obj.parent = root

    # License plate text (neutral coast plate so BRAND swap affects only car paint, billboards, building neon)
    if plate_text_mat is not None:
        pcurve = bpy.data.curves.new(f"{name}_PlateText", type="FONT")
        pcurve.body = "CST 209"
        pcurve.size = 0.068
        pcurve.align_x = "CENTER"
        pcurve.align_y = "CENTER"
        pcurve.extrude = 0.002
        pcurve.space_character = 1.08
        pcurve.materials.append(plate_text_mat)
        p_obj = bpy.data.objects.new(f"{name}_PlateText", pcurve)
        p_obj.location = (0.0, -2.266, 0.47)
        p_obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
        coll.objects.link(p_obj)
        p_obj.parent = root

    # 4 spinning wheels grounded cleanly at z = WHEEL_RADIUS (tires touch z = 0.0)
    forward_speed = -speed_y if facing_oncoming else speed_y
    wheel_coords = [
        ("FL", -0.80,  WHEELBASE_HALF, False),
        ("FR",  0.80,  WHEELBASE_HALF, True),
        ("RL", -0.81, -WHEELBASE_HALF, False),
        ("RR",  0.81, -WHEELBASE_HALF, True),
    ]
    for tag, wx, wy, flip_x in wheel_coords:
        w_obj = bpy.data.objects.new(f"{name}_Wheel_{tag}", shared_meshes["wheel"])
        w_obj.location = (wx, wy, WHEEL_RADIUS)
        w_obj.scale = (-1.0 if flip_x else 1.0, 1.0, 1.0)
        coll.objects.link(w_obj)
        w_obj.parent = root
        keyframe_linear_wheel_spin(w_obj, forward_speed)

    # Optional Cycles headlight spot beams
    if add_headlight_spots:
        beam_energy = 1400.0 if facing_oncoming else 1100.0
        beam_col = (0.86, 0.94, 1.0) if facing_oncoming else (1.0, 0.97, 0.92)
        for side, tag in ((-1.0, "L"), (1.0, "R")):
            ldata = bpy.data.lights.new(f"{name}_HLSpot_{tag}", type="SPOT")
            ldata.energy = beam_energy
            ldata.color = beam_col
            ldata.spot_size = math.radians(64.0)
            ldata.spot_blend = 0.55
            ldata.shadow_soft_size = 0.12
            lobj = bpy.data.objects.new(f"{name}_HLSpot_{tag}", ldata)
            lobj.location = (side * 0.62, 2.22, 0.54)
            # Point forward (+Y) and gently downward (-7 deg)
            lobj.rotation_euler = (math.radians(83.0), 0.0, 0.0)
            coll.objects.link(lobj)
            lobj.parent = root

    # Subtle red rear taillight bounce light on hero car to kiss wet puddles directly behind car
    if add_taillight_bounce:
        tdata = bpy.data.lights.new(f"{name}_TailBounce", type="AREA")
        tdata.shape = "RECTANGLE"
        tdata.size = 1.45
        tdata.size_y = 0.14
        tdata.energy = 38.0
        tdata.color = (1.0, 0.04, 0.02)
        tobj = bpy.data.objects.new(f"{name}_TailBounce", tdata)
        tobj.location = (0.0, -2.32, 0.68)
        # Aim backward (-Y) and downward (-24 deg)
        tobj.rotation_euler = (math.radians(-66.0), 0.0, 0.0)
        coll.objects.link(tobj)
        tobj.parent = root

    return root


# =============================================================================
# 9. STREET, MARKINGS, SIDEWALKS, SEA WALL, SAND & OCEAN
# =============================================================================
def _add_quad_plane(bm, x0, x1, y0, y1, z, mat_idx=0):
    v0 = bm.verts.new((x0, y0, z))
    v1 = bm.verts.new((x1, y0, z))
    v2 = bm.verts.new((x1, y1, z))
    v3 = bm.verts.new((x0, y1, z))
    f = bm.faces.new((v0, v1, v2, v3))
    f.material_index = mat_idx
    return f


def _add_box_bmesh(bm, cx, cy, cz, sx, sy, sz, mat_idx=0, rot_z=0.0):
    mat = (
        Matrix.Translation((cx, cy, cz))
        @ Matrix.Rotation(rot_z, 4, "Z")
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = mat_idx


def build_street_environment(coll):
    y0, y1 = ROAD_Y_MIN, ROAD_Y_MAX
    y_mid = 0.5 * (y0 + y1)
    y_len = y1 - y0

    # 1. Wet Reflective Asphalt Roadway
    asphalt_mat = make_wet_asphalt_mat()
    bm = bmesh.new()
    nx, ny = 12, 160
    verts_grid = []
    for iy in range(ny + 1):
        vy = y0 + y_len * (iy / ny)
        row = []
        for ix in range(nx + 1):
            vx = -ROAD_HALF_W + (2.0 * ROAD_HALF_W) * (ix / nx)
            row.append(bm.verts.new((vx, vy, 0.0)))
        verts_grid.append(row)
    for iy in range(ny):
        for ix in range(nx):
            f = bm.faces.new(
                (verts_grid[iy][ix], verts_grid[iy][ix + 1], verts_grid[iy + 1][ix + 1], verts_grid[iy + 1][ix])
            )
            f.smooth = True
    road_mesh = bpy.data.meshes.new("WetAsphaltRoad")
    bm.to_mesh(road_mesh)
    bm.free()
    road_mesh.materials.append(asphalt_mat)
    road_obj = bpy.data.objects.new("WetAsphaltRoad", road_mesh)
    coll.objects.link(road_obj)

    # 2. Lane Markings (z = 0.004 m above asphalt)
    white_paint = make_road_marking_mat("Mat_RoadPaintWhite", (0.74, 0.76, 0.78, 1.0))
    yellow_paint = make_road_marking_mat("Mat_RoadPaintYellow", (0.82, 0.54, 0.04, 1.0))
    bm = bmesh.new()
    z_mark = 0.004
    # Double yellow center lines
    _add_quad_plane(bm, -0.17, -0.055, y0, y1, z_mark, mat_idx=1)
    _add_quad_plane(bm, 0.055, 0.17, y0, y1, z_mark, mat_idx=1)
    # Solid white shoulder lines
    _add_quad_plane(bm, -6.78, -6.64, y0, y1, z_mark, mat_idx=0)
    _add_quad_plane(bm, 6.64, 6.78, y0, y1, z_mark, mat_idx=0)
    # Dashed white lane dividers at x = -3.5 and x = +3.5
    dash_y = y0
    while dash_y < y1:
        _add_quad_plane(bm, -3.56, -3.44, dash_y, min(dash_y + 3.0, y1), z_mark, mat_idx=0)
        _add_quad_plane(bm, 3.44, 3.56, dash_y, min(dash_y + 3.0, y1), z_mark, mat_idx=0)
        dash_y += 9.0
    mark_mesh = bpy.data.meshes.new("LaneMarkings")
    bm.to_mesh(mark_mesh)
    bm.free()
    mark_mesh.materials.append(white_paint)
    mark_mesh.materials.append(yellow_paint)
    coll.objects.link(bpy.data.objects.new("LaneMarkings", mark_mesh))

    # 3. Curbs, Sidewalks & Coastal Sea Wall
    sidewalk_mat = make_concrete_mat("Mat_Sidewalk", (0.12, 0.125, 0.135, 1.0), wet_gloss=True)
    seawall_mat = make_concrete_mat("Mat_SeaWall", (0.17, 0.165, 0.155, 1.0), wet_gloss=False)
    bm = bmesh.new()
    # Left (sea-side) curb & wide coastal promenade (x = -7.0 to -12.8, top at z = 0.16)
    _add_box_bmesh(bm, -9.90, y_mid, -0.04, 5.80, y_len, 0.40, mat_idx=0)
    # Right (city-side) curb & sidewalk (x = +7.0 to +12.6, top at z = 0.16)
    _add_box_bmesh(bm, 9.80, y_mid, -0.04, 5.60, y_len, 0.40, mat_idx=0)
    # Concrete Sea Wall parapet (x = -12.8 to -13.55, z = -1.6 to +1.02)
    _add_box_bmesh(bm, -13.18, y_mid, -0.29, 0.76, y_len, 2.62, mat_idx=1)
    # Beveled coping cap along sea wall top
    _add_box_bmesh(bm, -13.18, y_mid, 1.08, 0.92, y_len, 0.12, mat_idx=1)
    # Architectural sea wall pilasters every 12 m
    py = y0 + 4.0
    while py < y1:
        _add_box_bmesh(bm, -13.18, py, 0.56, 1.02, 0.55, 1.32, mat_idx=1)
        py += 12.0
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    sw_mesh = bpy.data.meshes.new("SidewalksAndSeaWall")
    bm.to_mesh(sw_mesh)
    bm.free()
    sw_mesh.materials.append(sidewalk_mat)
    sw_mesh.materials.append(seawall_mat)
    coll.objects.link(bpy.data.objects.new("SidewalksAndSeaWall", sw_mesh))

    # 4. Sloping Coastal Beach Sand
    sand_mat = make_concrete_mat("Mat_BeachSand", (0.24, 0.19, 0.135, 1.0), wet_gloss=False)
    bm = bmesh.new()
    sx_n, sy_n = 18, 90
    s_grid = []
    for iy in range(sy_n + 1):
        vy = (y0 - 80.0) + (y_len + 260.0) * (iy / sy_n)
        row = []
        for ix in range(sx_n + 1):
            t = ix / sx_n  # 0 at sea wall (-13.4), 1 underwater (-52.0)
            vx = -13.4 - 38.6 * t
            undul = 0.12 * math.sin(vy * 0.045 + vx * 0.18) * (1.0 - t)
            vz = -0.65 - 1.95 * t + undul
            row.append(bm.verts.new((vx, vy, vz)))
        s_grid.append(row)
    for iy in range(sy_n):
        for ix in range(sx_n):
            f = bm.faces.new(
                (s_grid[iy][ix + 1], s_grid[iy][ix], s_grid[iy + 1][ix], s_grid[iy + 1][ix + 1])
            )
            f.smooth = True
    sand_mesh = bpy.data.meshes.new("CoastalSand")
    bm.to_mesh(sand_mesh)
    bm.free()
    sand_mesh.materials.append(sand_mat)
    coll.objects.link(bpy.data.objects.new("CoastalSand", sand_mesh))

    # 5. Expansive Reflective Ocean Plane
    ocean_mat = make_ocean_mat()
    bm = bmesh.new()
    _add_quad_plane(bm, -1600.0, -24.0, -250.0, 1600.0, -1.55, mat_idx=0)
    ocean_mesh = bpy.data.meshes.new("DuskOcean")
    bm.to_mesh(ocean_mesh)
    bm.free()
    ocean_mesh.materials.append(ocean_mat)
    coll.objects.link(bpy.data.objects.new("DuskOcean", ocean_mesh))


# =============================================================================
# 10. PROCEDURAL PALM TREES (4 Variants with Bent Trunks & ~21 Drooping Fronds)
# =============================================================================
def _build_single_palm_variant(idx, rng, bark_mat, frond_mat, planter_mat):
    bm = bmesh.new()

    # Grounded sidewalk planter collar
    res_p = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=14,
        radius1=0.68,
        radius2=0.62,
        depth=0.06,
        matrix=Matrix.Translation((0.0, 0.0, 0.03)),
    )
    for v in res_p["verts"]:
        for f in v.link_faces:
            f.material_index = 2

    # Bent ringed trunk
    height = rng.uniform(9.4, 13.0)
    lean_x = rng.uniform(0.75, 1.75)
    lean_y = rng.uniform(-0.65, 0.65)
    n_seg = 18
    n_rad = 10
    trunk_rings = []

    def trunk_center(t):
        # Smooth graceful coastal S-arch
        cx = lean_x * (t ** 1.65) + 0.22 * math.sin(t * math.pi)
        cy = lean_y * (t ** 1.5)
        cz = height * t
        return Vector((cx, cy, cz))

    for i in range(n_seg + 1):
        t = i / n_seg
        c = trunk_center(t)
        c_next = trunk_center(min(1.0, t + 0.02))
        c_prev = trunk_center(max(0.0, t - 0.02))
        tangent = (c_next - c_prev).normalized()
        up_ref = Vector((1.0, 0.0, 0.0)) if abs(tangent.x) < 0.9 else Vector((0.0, 1.0, 0.0))
        u_axis = tangent.cross(up_ref).normalized()
        v_axis = tangent.cross(u_axis).normalized()

        # Flared root collar, tapered shaft, subtle palm bark rings
        base_r = 0.28 * (1.0 - 0.48 * t) + (0.11 * ((1.0 - t) ** 4))
        ring_ridge = 1.05 if (i % 2 == 1 and 0 < i < n_seg) else 0.96
        rad = base_r * ring_ridge

        ring = []
        for s in range(n_rad):
            ang = (2.0 * math.pi * s) / n_rad
            pt = c + (u_axis * math.cos(ang) + v_axis * math.sin(ang)) * rad
            ring.append(bm.verts.new(pt))
        trunk_rings.append(ring)

    for i in range(n_seg):
        r0, r1 = trunk_rings[i], trunk_rings[i + 1]
        for s in range(n_rad):
            sn = (s + 1) % n_rad
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.smooth = True
            f.material_index = 0

    crown_pos = trunk_center(1.0)

    # 21 drooping fronds made of slender central rachis + thin leaflet quads
    frond_tiers = [
        # (count, elev_start_deg, droop_drop, length_min, length_max)
        (7, 14.0, 2.05, 2.75, 3.25),   # Lower heavy drooping fronds
        (8, 36.0, 1.55, 2.85, 3.40),   # Mid arching fronds
        (6, 62.0, 0.85, 2.05, 2.55),   # Upper crown fronds
    ]
    golden_angle = 2.39996323
    frond_idx = 0

    for count, elev_deg, droop_amt, l_min, l_max in frond_tiers:
        for _ in range(count):
            azim = frond_idx * golden_angle + rng.uniform(-0.18, 0.18)
            frond_idx += 1
            f_len = rng.uniform(l_min, l_max)
            elev = math.radians(elev_deg + rng.uniform(-6.0, 6.0))
            droop = droop_amt * rng.uniform(0.88, 1.14)

            dir_xy = Vector((math.cos(azim), math.sin(azim), 0.0))
            side_xy = Vector((-math.sin(azim), math.cos(azim), 0.0))

            n_leaf_pairs = 16
            rachis_pts = []
            for j in range(n_leaf_pairs + 1):
                u = j / n_leaf_pairs
                horiz = f_len * u * math.cos(elev * 0.55)
                vert = f_len * u * math.sin(elev) - droop * (u ** 1.95)
                pt = crown_pos + dir_xy * horiz + Vector((0.0, 0.0, vert))
                rachis_pts.append(pt)

            # Slender central rachis ribbon
            for j in range(n_leaf_pairs):
                u = j / n_leaf_pairs
                w0 = 0.032 * (1.0 - 0.72 * u)
                w1 = 0.032 * (1.0 - 0.72 * ((j + 1) / n_leaf_pairs))
                p0, p1 = rachis_pts[j], rachis_pts[j + 1]
                v0 = bm.verts.new(p0 - side_xy * w0)
                v1 = bm.verts.new(p0 + side_xy * w0)
                v2 = bm.verts.new(p1 + side_xy * w1)
                v3 = bm.verts.new(p1 - side_xy * w1)
                f = bm.faces.new((v0, v1, v2, v3))
                f.material_index = 1

            # Thin drooping leaflet quads along both sides of the rachis
            for j in range(1, n_leaf_pairs):
                u = j / n_leaf_pairs
                p_base = rachis_pts[j]
                fwd = (rachis_pts[j + 1] - rachis_pts[j - 1]).normalized()
                # Smooth envelope: short at base, longest in middle, tapered to tip
                env = math.sin(math.pi * (0.12 + 0.86 * u))
                leaf_len = (0.48 + 0.14 * rng.random()) * env
                leaf_half_w = 0.026 * (0.65 + 0.35 * env)

                for side in (-1.0, 1.0):
                    # Sweep slightly forward & downward like real pinnate palm leaflets
                    out_dir = (
                        side_xy * (side * 0.82)
                        + fwd * 0.48
                        + Vector((0.0, 0.0, -0.34 - 0.25 * u))
                    ).normalized()
                    p_mid = p_base + out_dir * (leaf_len * 0.55) + Vector((0.0, 0.0, -0.05 * leaf_len))
                    p_tip = p_base + out_dir * leaf_len + Vector((0.0, 0.0, -0.32 * leaf_len))

                    vb0 = bm.verts.new(p_base - fwd * leaf_half_w)
                    vb1 = bm.verts.new(p_base + fwd * leaf_half_w)
                    vm0 = bm.verts.new(p_mid - fwd * (leaf_half_w * 0.82))
                    vm1 = bm.verts.new(p_mid + fwd * (leaf_half_w * 0.82))
                    vt0 = bm.verts.new(p_tip - fwd * (leaf_half_w * 0.12))
                    vt1 = bm.verts.new(p_tip + fwd * (leaf_half_w * 0.12))

                    f1 = bm.faces.new((vb0, vb1, vm1, vm0))
                    f2 = bm.faces.new((vm0, vm1, vt1, vt0))
                    f1.material_index = 1
                    f2.material_index = 1

    mesh = bpy.data.meshes.new(f"PalmVariantMesh_{idx}")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(bark_mat)
    mesh.materials.append(frond_mat)
    mesh.materials.append(planter_mat)
    return mesh


def build_and_place_palms(coll, billboard_ys, lamp_left_ys, lamp_right_ys):
    rng = random.Random(MASTER_SEED + 101)
    bark_mat = make_concrete_mat("Mat_PalmBark", (0.14, 0.10, 0.072, 1.0), wet_gloss=False)
    frond_mat = make_principled_mat(
        name="Mat_PalmFrond",
        base_color=(0.032, 0.105, 0.026, 1.0),
        roughness=0.40,
        specular_ior_level=0.52,
        coat_weight=0.18,
        coat_roughness=0.25,
    )
    planter_mat = make_principled_mat(
        name="Mat_PalmPlanter",
        base_color=(0.045, 0.042, 0.038, 1.0),
        roughness=0.88,
    )

    variants = [_build_single_palm_variant(i, rng, bark_mat, frond_mat, planter_mat) for i in range(4)]

    # Sea-side promenade palms (left, x ~ -8.8 m), avoiding billboards and street lamps
    y = ROAD_Y_MIN + 10.0
    p_count = 0
    while y < ROAD_Y_MAX - 10.0:
        cand_y = y + rng.uniform(-1.8, 1.8)
        too_close_bb = any(abs(cand_y - by) < 7.5 for by in billboard_ys)
        too_close_lamp = any(abs(cand_y - ly) < 3.6 for ly in lamp_left_ys)
        if not too_close_bb and not too_close_lamp:
            var_mesh = variants[rng.randrange(len(variants))]
            obj = bpy.data.objects.new(f"Palm_Sea_{p_count:03d}", var_mesh)
            px = -9.15 + rng.uniform(-0.45, 0.35)
            obj.location = (px, cand_y, 0.16)
            # Subtle lean mostly toward road or ocean, natural rotation variety
            base_yaw = rng.choice((0.0, math.pi)) + rng.uniform(-0.85, 0.85)
            obj.rotation_euler = (0.0, 0.0, base_yaw)
            sc = rng.uniform(0.88, 1.18)
            obj.scale = (sc, sc, sc)
            coll.objects.link(obj)
            p_count += 1
        y += rng.uniform(14.5, 18.0)

    # City-side boulevard palms (right, x ~ +8.8 m), interspersed with street lamps
    y = ROAD_Y_MIN + 18.0
    while y < ROAD_Y_MAX - 12.0:
        cand_y = y + rng.uniform(-2.0, 2.0)
        too_close_lamp = any(abs(cand_y - ly) < 4.0 for ly in lamp_right_ys)
        if not too_close_lamp:
            var_mesh = variants[rng.randrange(len(variants))]
            obj = bpy.data.objects.new(f"Palm_City_{p_count:03d}", var_mesh)
            px = 8.95 + rng.uniform(-0.30, 0.30)
            obj.location = (px, cand_y, 0.16)
            # Lean gently outward toward the boulevard (-X = pi)
            obj.rotation_euler = (0.0, 0.0, math.pi + rng.uniform(-0.65, 0.65))
            sc = rng.uniform(0.86, 1.14)
            obj.scale = (sc, sc, sc)
            coll.objects.link(obj)
            p_count += 1
        y += rng.uniform(22.0, 29.0)


# =============================================================================
# 11. STREET LAMPS (Instanced Cobra-Arm Poles + Cycles Spot Lights)
# =============================================================================
def _build_street_lamp_mesh(pole_mat, bulb_mat):
    """Lamp pole sitting at z=0 with arm curving toward +X (rotate Z=pi for right side)."""
    bm = bmesh.new()

    # Cast pedestal base
    res_b = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=12,
        radius1=0.20,
        radius2=0.13,
        depth=0.65,
        matrix=Matrix.Translation((0.0, 0.0, 0.325)),
    )
    for v in res_b["verts"]:
        for f in v.link_faces:
            f.material_index = 0
            f.smooth = True

    # Tapered vertical shaft up to z = 6.9 m
    res_s = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=12,
        radius1=0.105,
        radius2=0.062,
        depth=6.4,
        matrix=Matrix.Translation((0.0, 0.0, 3.80)),
    )
    for v in res_s["verts"]:
        for f in v.link_faces:
            f.material_index = 0
            f.smooth = True

    # Curved overhanging arm reaching to x = +2.05, z = 7.45
    arm_pts = [
        (0.00, 0.0, 6.85),
        (0.32, 0.0, 7.22),
        (0.88, 0.0, 7.44),
        (1.52, 0.0, 7.49),
        (2.05, 0.0, 7.45),
    ]
    n_rad = 8
    arm_rings = []
    for i, p in enumerate(arm_pts):
        pv = Vector(p)
        p_next = Vector(arm_pts[min(len(arm_pts) - 1, i + 1)])
        p_prev = Vector(arm_pts[max(0, i - 1)])
        tang = (p_next - p_prev).normalized()
        u = Vector((0.0, 1.0, 0.0))
        v = tang.cross(u).normalized()
        rad = 0.055 * (1.0 - 0.30 * (i / (len(arm_pts) - 1)))
        arm_rings.append(
            [
                bm.verts.new(pv + (u * math.cos(2 * math.pi * k / n_rad) + v * math.sin(2 * math.pi * k / n_rad)) * rad)
                for k in range(n_rad)
            ]
        )
    for i in range(len(arm_rings) - 1):
        r0, r1 = arm_rings[i], arm_rings[i + 1]
        for k in range(n_rad):
            kn = (k + 1) % n_rad
            f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
            f.material_index = 0
            f.smooth = True

    # Sleek flat LED cobra head housing
    _add_box_bmesh(bm, 2.18, 0.0, 7.44, 0.62, 0.28, 0.09, mat_idx=0)
    # Emissive warm-amber underside diffuser lens
    _add_box_bmesh(bm, 2.20, 0.0, 7.385, 0.48, 0.21, 0.022, mat_idx=1)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("StreetLampMesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(pole_mat)
    mesh.materials.append(bulb_mat)
    return mesh


def build_street_lamps(coll, light_coll):
    pole_mat = make_principled_mat(
        name="Mat_LampPole",
        base_color=(0.055, 0.06, 0.07, 1.0),
        metallic=0.85,
        roughness=0.32,
        coat_weight=0.25,
    )
    bulb_mat = make_neon_mat("Mat_LampBulb", (1.0, 0.72, 0.34, 1.0), strength=18.0)
    lamp_mesh = _build_street_lamp_mesh(pole_mat, bulb_mat)

    left_ys = []
    right_ys = []
    spacing = 32.0
    idx = 0

    for side_name, px, rot_z, y_offset, target_list in (
        ("L", -7.55, 0.0, 0.0, left_ys),
        ("R",  7.55, math.pi, spacing * 0.5, right_ys),
    ):
        y = ROAD_Y_MIN + 20.0 + y_offset
        while y < ROAD_Y_MAX - 20.0:
            target_list.append(y)
            obj = bpy.data.objects.new(f"StreetLamp_{side_name}_{idx:02d}", lamp_mesh)
            obj.location = (px, y, 0.16)
            obj.rotation_euler = (0.0, 0.0, rot_z)
            coll.objects.link(obj)

            # Spot lights under street lamps covering the active camera & reflection zone
            if -25.0 <= y <= 460.0:
                sdata = bpy.data.lights.new(f"StreetSpot_{side_name}_{idx:02d}", type="SPOT")
                sdata.color = (1.0, 0.76, 0.44)
                sdata.energy = 2400.0
                sdata.spot_size = math.radians(84.0)
                sdata.spot_blend = 0.58
                sdata.shadow_soft_size = 0.35
                sobj = bpy.data.objects.new(f"StreetSpot_{side_name}_{idx:02d}", sdata)
                head_x = px + (2.20 if side_name == "L" else -2.20)
                sobj.location = (head_x, y, 7.46)
                tilt_y = math.radians(6.0 if side_name == "L" else -6.0)
                sobj.rotation_euler = (0.0, tilt_y, 0.0)
                light_coll.objects.link(sobj)

            idx += 1
            y += spacing

    return left_ys, right_ys


# =============================================================================
# 12. NEON-LIT COASTAL BUILDINGS (+X City Side)
# =============================================================================
def build_buildings(coll, brand):
    rng = random.Random(MASTER_SEED + 202)

    facade_palettes = [
        (0.085, 0.088, 0.105, 1.0),
        (0.115, 0.102, 0.098, 1.0),
        (0.068, 0.075, 0.092, 1.0),
        (0.130, 0.120, 0.115, 1.0),
        (0.092, 0.082, 0.098, 1.0),
    ]
    facade_mats = [
        make_concrete_mat(f"Mat_BldgFacade_{i}", col, wet_gloss=False)
        for i, col in enumerate(facade_palettes)
    ]
    trim_mat = make_principled_mat(
        name="Mat_BldgTrim",
        base_color=(0.032, 0.035, 0.042, 1.0),
        metallic=0.55,
        roughness=0.38,
    )
    glass_dark_mat = make_principled_mat(
        name="Mat_BldgWindowDark",
        base_color=(0.015, 0.025, 0.042, 1.0),
        metallic=0.18,
        roughness=0.06,
        specular_ior_level=0.72,
        coat_weight=0.80,
        coat_roughness=0.02,
    )
    win_warm_mat = make_principled_mat(
        name="Mat_BldgWindowWarm",
        base_color=(0.18, 0.12, 0.06, 1.0),
        roughness=0.12,
        coat_weight=0.5,
        emission_color=(1.0, 0.72, 0.36, 1.0),
        emission_strength=3.1,
    )
    win_cool_mat = make_principled_mat(
        name="Mat_BldgWindowCool",
        base_color=(0.09, 0.14, 0.18, 1.0),
        roughness=0.12,
        coat_weight=0.5,
        emission_color=(0.62, 0.86, 1.0, 1.0),
        emission_strength=2.7,
    )
    shop_warm_mat = make_principled_mat(
        name="Mat_ShopfrontWarm",
        base_color=(0.22, 0.16, 0.09, 1.0),
        roughness=0.08,
        coat_weight=0.8,
        emission_color=(1.0, 0.78, 0.48, 1.0),
        emission_strength=4.6,
    )
    shop_cool_mat = make_principled_mat(
        name="Mat_ShopfrontCool",
        base_color=(0.12, 0.18, 0.22, 1.0),
        roughness=0.08,
        coat_weight=0.8,
        emission_color=(0.74, 0.90, 1.0, 1.0),
        emission_strength=4.0,
    )

    # Brand-controlled building neon materials
    neon_pri_mat = make_neon_mat("Mat_BrandNeonPrimary", brand["neon_primary"], strength=11.5)
    neon_sec_mat = make_neon_mat("Mat_BrandNeonSecondary", brand["neon_secondary"], strength=11.5)
    blade_txt_pri = make_neon_mat("Mat_BladeTextPrimary", brand["neon_primary"], strength=10.5)
    blade_txt_sec = make_neon_mat("Mat_BladeTextSecondary", brand["neon_secondary"], strength=10.5)

    y_cursor = ROAD_Y_MIN + 8.0
    b_idx = 0

    while y_cursor < ROAD_Y_MAX - 10.0:
        width_y = rng.uniform(14.5, 23.5)
        depth_x = rng.uniform(14.0, 20.0)
        setback_x = rng.uniform(11.8, 12.6)
        n_floors = rng.randint(5, 12)
        ground_h = 4.6
        floor_h = 3.35
        total_h = ground_h + n_floors * floor_h
        has_crown = rng.random() < 0.48
        crown_h = rng.uniform(3.2, 6.2) if has_crown else 0.0
        flip_neon = (b_idx % 2 == 1)
        pri_idx = 7 if flip_neon else 6
        sec_idx = 6 if flip_neon else 7

        x_front = setback_x
        x_mid = x_front + depth_x * 0.5
        y_mid = y_cursor + width_y * 0.5
        z_base = 0.16

        bm = bmesh.new()

        # Material indices on each building mesh:
        # 0: facade, 1: trim, 2: dark glass, 3: warm window, 4: cool window,
        # 5: shopfront, 6: neon_primary, 7: neon_secondary
        shop_mat = shop_warm_mat if rng.random() < 0.68 else shop_cool_mat

        # Main structural box
        _add_box_bmesh(bm, x_mid, y_mid, z_base + total_h * 0.5, depth_x, width_y, total_h, mat_idx=0)

        # Parapet coping rim at roof
        _add_box_bmesh(
            bm, x_mid, y_mid, z_base + total_h + 0.30, depth_x + 0.55, width_y + 0.55, 0.60, mat_idx=1
        )

        # Neon roofline tubes wrapping front (-X) and both sides (front half)
        neon_z = z_base + total_h + 0.42
        _add_box_bmesh(bm, x_front - 0.30, y_mid, neon_z, 0.18, width_y + 0.45, 0.22, mat_idx=pri_idx)
        _add_box_bmesh(
            bm, x_front + depth_x * 0.35, y_cursor - 0.28, neon_z, depth_x * 0.72, 0.18, 0.22, mat_idx=pri_idx
        )
        _add_box_bmesh(
            bm, x_front + depth_x * 0.35, y_cursor + width_y + 0.28, neon_z, depth_x * 0.72, 0.18, 0.22, mat_idx=pri_idx
        )
        # Double parallel neon accent stripe slightly below parapet
        _add_box_bmesh(
            bm, x_front - 0.22, y_mid, z_base + total_h - 0.35, 0.12, width_y + 0.12, 0.12, mat_idx=sec_idx
        )

        # Optional Art-Deco stepped crown / penthouse with secondary neon outline
        if has_crown:
            cw = width_y * rng.uniform(0.45, 0.68)
            cd = depth_x * rng.uniform(0.48, 0.68)
            cz = z_base + total_h + 0.60 + crown_h * 0.5
            cx = x_front + 1.4 + cd * 0.5
            _add_box_bmesh(bm, cx, y_mid, cz, cd, cw, crown_h, mat_idx=0)
            _add_box_bmesh(bm, cx, y_mid, z_base + total_h + 0.60 + crown_h + 0.16, cd + 0.35, cw + 0.35, 0.32, mat_idx=1)
            _add_box_bmesh(
                bm, x_front + 1.22, y_mid, z_base + total_h + 0.60 + crown_h + 0.22, 0.16, cw + 0.32, 0.18, mat_idx=sec_idx
            )

        # Vertical neon architectural fin strips on ~45% of buildings
        if rng.random() < 0.45:
            fin_h = total_h - ground_h - 1.2
            fin_z = z_base + ground_h + 0.6 + fin_h * 0.5
            for fy in (y_cursor + 0.55, y_cursor + width_y - 0.55):
                _add_box_bmesh(bm, x_front - 0.18, fy, fin_z, 0.34, 0.28, fin_h, mat_idx=1)
                _add_box_bmesh(bm, x_front - 0.36, fy, fin_z, 0.11, 0.12, fin_h - 0.3, mat_idx=sec_idx)

        # Ground-floor lit shopfronts & awning canopy
        n_bays = max(2, int(width_y // 4.8))
        bay_w = (width_y - 1.4) / n_bays
        for bi in range(n_bays):
            by = y_cursor + 0.7 + (bi + 0.5) * bay_w
            gw = bay_w - 0.52
            gh = ground_h - 1.05
            gz = z_base + 0.35 + gh * 0.5
            # Dark aluminum shopfront frame
            _add_box_bmesh(bm, x_front - 0.08, by, gz, 0.20, gw + 0.22, gh + 0.20, mat_idx=1)
            # Lit interior shopfront window
            is_lit_shop = rng.random() < 0.85
            _add_box_bmesh(
                bm, x_front - 0.15, by, gz, 0.08, gw, gh, mat_idx=(5 if is_lit_shop else 2)
            )
        # Protruding shopfront canopy + neon trim edge
        canopy_z = z_base + ground_h - 0.12
        _add_box_bmesh(bm, x_front - 0.85, y_mid, canopy_z, 1.72, width_y - 0.3, 0.26, mat_idx=1)
        _add_box_bmesh(bm, x_front - 1.72, y_mid, canopy_z, 0.10, width_y - 0.4, 0.11, mat_idx=sec_idx)

        # Upper-floor horizontal ledges & framed windows (front -X facade + -Y side visible to camera)
        n_win_y = max(3, int((width_y - 1.8) // 2.9))
        win_pitch_y = (width_y - 1.8) / n_win_y
        win_w = min(1.85, win_pitch_y * 0.66)
        win_h = floor_h * 0.56

        n_win_side = max(2, int((depth_x * 0.55) // 3.4))
        side_pitch_x = (depth_x * 0.55) / n_win_side

        for fl in range(n_floors):
            fz_bot = z_base + ground_h + fl * floor_h
            # Protruding floor ledge wrapping front and side
            _add_box_bmesh(
                bm, x_mid - 0.14, y_mid, fz_bot, depth_x + 0.36, width_y + 0.36, 0.24, mat_idx=1
            )
            wz = fz_bot + floor_h * 0.52

            # Front facade framed windows
            for wi in range(n_win_y):
                wy = y_cursor + 0.9 + (wi + 0.5) * win_pitch_y
                # Protruding perimeter frame (sill, header, left & right jambs)
                _add_box_bmesh(bm, x_front - 0.10, wy, wz, 0.22, win_w + 0.24, win_h + 0.24, mat_idx=1)
                _add_box_bmesh(
                    bm, x_front - 0.16, wy, wz - win_h * 0.5 - 0.12, 0.28, win_w + 0.36, 0.10, mat_idx=1
                )
                r_val = rng.random()
                if r_val < 0.64:
                    w_mat = 2  # Dark reflective glass
                elif r_val < 0.86:
                    w_mat = 3  # Warm tungsten lit
                else:
                    w_mat = 4  # Cool twilight lit
                _add_box_bmesh(bm, x_front - 0.17, wy, wz, 0.08, win_w, win_h, mat_idx=w_mat)

            # Camera-facing side (-Y) framed windows near front half of building
            for si in range(n_win_side):
                wx = x_front + 1.4 + (si + 0.5) * side_pitch_x
                _add_box_bmesh(bm, wx, y_cursor - 0.09, wz, 1.55, 0.18, win_h + 0.20, mat_idx=1)
                r_val = rng.random()
                w_mat = 2 if r_val < 0.72 else (3 if r_val < 0.90 else 4)
                _add_box_bmesh(bm, wx, y_cursor - 0.15, wz, 1.32, 0.07, win_h, mat_idx=w_mat)

        # Vertical neon blade sign cabinet (with text objects added separately below)
        add_blade = (rng.random() < 0.68) and (total_h >= 21.0)
        blade_info = None
        if add_blade:
            word = BLADE_SIGN_WORDS[rng.randrange(len(BLADE_SIGN_WORDS))]
            font_sz = rng.uniform(0.92, 1.12)
            line_sp = 0.88
            sign_h = max(4.6, len(word) * font_sz * line_sp + 1.15)
            sign_w = 1.42  # Extent along X projecting over sidewalk
            sign_d = 0.24  # Thickness along Y
            sy = y_cursor + rng.uniform(2.2, max(2.6, width_y * 0.36))
            sz = z_base + ground_h + 2.2 + sign_h * 0.5
            sz = min(sz, z_base + total_h - sign_h * 0.5 - 1.0)
            sx = x_front - 0.35 - sign_w * 0.5
            blade_neon_idx = pri_idx if rng.random() < 0.5 else sec_idx

            # Structural steel mounting brackets anchored to facade
            for bz in (sz - sign_h * 0.34, sz + sign_h * 0.34):
                _add_box_bmesh(bm, x_front - 0.24, sy, bz, 0.55, 0.14, 0.16, mat_idx=1)
            # Dark metallic blade sign cabinet
            _add_box_bmesh(bm, sx, sy, sz, sign_w, sign_d, sign_h, mat_idx=1)
            # Neon border frame tubes around the cabinet edge
            _add_box_bmesh(bm, sx - sign_w * 0.5 - 0.05, sy, sz, 0.09, 0.12, sign_h + 0.10, mat_idx=blade_neon_idx)
            _add_box_bmesh(bm, sx + sign_w * 0.5 + 0.05, sy, sz, 0.09, 0.12, sign_h + 0.10, mat_idx=blade_neon_idx)
            _add_box_bmesh(bm, sx, sy, sz + sign_h * 0.5 + 0.05, sign_w + 0.16, 0.12, 0.09, mat_idx=blade_neon_idx)
            _add_box_bmesh(bm, sx, sy, sz - sign_h * 0.5 - 0.05, sign_w + 0.16, 0.12, 0.09, mat_idx=blade_neon_idx)

            use_pri_txt = (blade_neon_idx == 6)
            blade_info = (word, font_sz, line_sp, sx, sy, sz, sign_d, use_pri_txt)

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        b_mesh = bpy.data.meshes.new(f"Building_{b_idx:02d}")
        bm.to_mesh(b_mesh)
        bm.free()
        for m in (
            facade_mats[b_idx % len(facade_mats)],
            trim_mat,
            glass_dark_mat,
            win_warm_mat,
            win_cool_mat,
            shop_mat,
            neon_pri_mat,
            neon_sec_mat,
        ):
            b_mesh.materials.append(m)
        coll.objects.link(bpy.data.objects.new(f"Building_{b_idx:02d}", b_mesh))

        # Vertical neon blade sign text objects (front facing -Y and back facing +Y)
        if blade_info is not None:
            word, font_sz, line_sp, sx, sy, sz, sign_d, use_pri_txt = blade_info
            txt_mat = blade_txt_pri if use_pri_txt else blade_txt_sec
            stacked = "\n".join(list(word))
            for face_tag, dy, rz in (("F", -sign_d * 0.5 - 0.02, 0.0), ("B", sign_d * 0.5 + 0.02, math.pi)):
                fcurve = bpy.data.curves.new(f"BladeText_{b_idx:02d}_{face_tag}", type="FONT")
                fcurve.body = stacked
                fcurve.size = font_sz
                fcurve.space_line = line_sp
                fcurve.align_x = "CENTER"
                fcurve.align_y = "CENTER"
                fcurve.extrude = 0.032
                fcurve.bevel_depth = 0.008
                fcurve.materials.append(txt_mat)
                tobj = bpy.data.objects.new(f"BladeText_{b_idx:02d}_{face_tag}", fcurve)
                tobj.location = (sx, sy + dy, sz)
                tobj.rotation_euler = (math.pi / 2.0, 0.0, rz)
                coll.objects.link(tobj)

        gap = rng.uniform(1.2, 2.8)
        y_cursor += width_y + gap
        b_idx += 1

    # Second background skyline row (fills alley gaps and gives rich coastal metropolis depth)
    bg_y = ROAD_Y_MIN + 15.0
    bg_idx = 0
    while bg_y < ROAD_Y_MAX + 60.0:
        bw = rng.uniform(22.0, 36.0)
        bd = rng.uniform(18.0, 28.0)
        bh = rng.uniform(44.0, 88.0)
        bx = rng.uniform(35.0, 44.0)
        neon_slot = 6 if (bg_idx % 2 == 0) else 7

        bm = bmesh.new()
        _add_box_bmesh(bm, bx + bd * 0.5, bg_y + bw * 0.5, bh * 0.5, bd, bw, bh, mat_idx=0)
        # Crown neon band in BRAND colors
        _add_box_bmesh(bm, bx - 0.18, bg_y + bw * 0.5, bh - 0.8, 0.26, bw + 0.4, 0.42, mat_idx=neon_slot)
        # Sparse upper-story glowing window strips
        for fz in range(28, int(bh) - 4, 4):
            for wy_off in range(3, int(bw) - 3, 5):
                if rng.random() < 0.24:
                    wm = 3 if rng.random() < 0.65 else 4
                    _add_box_bmesh(bm, bx - 0.08, bg_y + wy_off, float(fz), 0.10, 2.2, 1.5, mat_idx=wm)

        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bg_mesh = bpy.data.meshes.new(f"SkylineTower_{bg_idx:02d}")
        bm.to_mesh(bg_mesh)
        bm.free()
        for m in (
            facade_mats[bg_idx % len(facade_mats)],
            trim_mat,
            glass_dark_mat,
            win_warm_mat,
            win_cool_mat,
            shop_warm_mat,
            neon_pri_mat,
            neon_sec_mat,
        ):
            bg_mesh.materials.append(m)
        coll.objects.link(bpy.data.objects.new(f"SkylineTower_{bg_idx:02d}", bg_mesh))

        bg_y += bw + rng.uniform(4.0, 12.0)
        bg_idx += 1


# =============================================================================
# 13. SEA-SIDE BILLBOARDS (Every 50 m, Driven Purely by BRAND Dict)
# =============================================================================
def _build_billboard_frame_mesh(steel_mat, concrete_mat, panel_bg_mat, accent_mat):
    """Reusable grounded monopole billboard frame + backlit emissive panel + accent frame."""
    bm = bmesh.new()

    # Concrete footing collar resting firmly on promenade (z = 0.0..0.58)
    res_c = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=16,
        radius1=0.62,
        radius2=0.52,
        depth=0.58,
        matrix=Matrix.Translation((0.0, 0.0, 0.29)),
    )
    for v in res_c["verts"]:
        for f in v.link_faces:
            f.material_index = 1
            f.smooth = True

    # Heavy steel monopole column up into cabinet
    res_p = bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        segments=18,
        radius1=0.31,
        radius2=0.27,
        depth=5.4,
        matrix=Matrix.Translation((0.0, 0.0, 3.15)),
    )
    for v in res_p["verts"]:
        for f in v.link_faces:
            f.material_index = 0
            f.smooth = True

    # Structural rear diagonal struts
    for sx in (-1.8, 1.8):
        _add_box_bmesh(bm, sx, 0.24, 5.15, 0.16, 0.16, 2.2, mat_idx=0)
    _add_box_bmesh(bm, 0.0, 0.24, 6.20, 6.6, 0.22, 0.26, mat_idx=0)

    # Sleek elevated billboard cabinet (width 7.6 m, height 3.7 m, centered at z = 6.35 m)
    bw, bh, bd = 7.60, 3.70, 0.42
    bz = 6.35
    _add_box_bmesh(bm, 0.0, 0.0, bz, bw, bd, bh, mat_idx=0)

    # Maintenance catwalk rail along bottom front edge
    _add_box_bmesh(bm, 0.0, -0.58, bz - bh * 0.5 - 0.06, bw - 0.4, 0.65, 0.06, mat_idx=0)
    for lx in (-2.4, 0.0, 2.4):
        _add_box_bmesh(bm, lx, -0.82, bz - bh * 0.5 + 0.08, 0.24, 0.20, 0.14, mat_idx=0)

    # Emissive backlit luxury display panel (y = -0.215, facing -Y toward camera)
    pw, ph = 7.16, 3.26
    _add_box_bmesh(bm, 0.0, -0.215, bz, pw, 0.015, ph, mat_idx=2)

    # Emissive BRAND accent border strips + crisp horizontal divider & corner flares
    bar_t = 0.085
    bar_y = -0.228
    _add_box_bmesh(bm, 0.0, bar_y, bz + ph * 0.5 - bar_t * 0.5, pw, 0.02, bar_t, mat_idx=3)
    _add_box_bmesh(bm, 0.0, bar_y, bz - ph * 0.5 + bar_t * 0.5, pw, 0.02, bar_t, mat_idx=3)
    _add_box_bmesh(bm, -pw * 0.5 + bar_t * 0.5, bar_y, bz, bar_t, 0.02, ph, mat_idx=3)
    _add_box_bmesh(bm,  pw * 0.5 - bar_t * 0.5, bar_y, bz, bar_t, 0.02, ph, mat_idx=3)
    # Horizontal accent divider separating brand name and tagline
    _add_box_bmesh(bm, 0.0, bar_y, bz - 0.34, 4.90, 0.022, 0.07, mat_idx=3)
    # Subtle side graphic accent bars
    _add_box_bmesh(bm, -2.95, bar_y, bz + 0.46, 0.12, 0.022, 1.18, mat_idx=3)
    _add_box_bmesh(bm,  2.95, bar_y, bz + 0.46, 0.12, 0.022, 1.18, mat_idx=3)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("BillboardFrameMesh")
    bm.to_mesh(mesh)
    bm.free()
    for m in (steel_mat, concrete_mat, panel_bg_mat, accent_mat):
        mesh.materials.append(m)
    return mesh


def build_billboards(coll, brand):
    """Place one branded billboard every 50 m along the sea side (-X)."""
    ac = brand["accent_color"]

    steel_mat = make_principled_mat(
        name="Mat_BillboardSteel",
        base_color=(0.045, 0.048, 0.056, 1.0),
        metallic=0.82,
        roughness=0.36,
    )
    concrete_mat = make_concrete_mat("Mat_BillboardFooting", (0.14, 0.14, 0.14, 1.0), wet_gloss=False)

    # Dark tinted backlit display face (keeps text high-contrast & avoids blowing out)
    bg_em = (0.015 + ac[0] * 0.055, 0.015 + ac[1] * 0.055, 0.022 + ac[2] * 0.055, 1.0)
    panel_bg_mat = make_principled_mat(
        name="Mat_BillboardPanelBG",
        base_color=(0.012, 0.014, 0.020, 1.0),
        roughness=0.22,
        coat_weight=0.55,
        coat_roughness=0.05,
        emission_color=bg_em,
        emission_strength=1.1,
    )
    accent_mat = make_neon_mat("Mat_BillboardAccent", ac, strength=7.2)

    # Crisp legible white-tinted brand headline & accent-colored tagline
    title_col = (0.62 + 0.38 * ac[0], 0.62 + 0.38 * ac[1], 0.62 + 0.38 * ac[2], 1.0)
    title_mat = make_neon_mat("Mat_BillboardTitle", title_col, strength=6.2)
    tagline_mat = make_neon_mat("Mat_BillboardTagline", ac, strength=4.8)

    frame_mesh = _build_billboard_frame_mesh(steel_mat, concrete_mat, panel_bg_mat, accent_mat)

    # Shared FONT curve datablocks for brand name & tagline (auto-fit width)
    brand_name = brand["name"]
    brand_tag = brand["tagline"]

    title_size = min(1.38, 6.0 / max(1, len(brand_name) * 0.92))
    title_curve = bpy.data.curves.new("BillboardTitleCurve", type="FONT")
    title_curve.body = brand_name
    title_curve.size = title_size
    title_curve.align_x = "CENTER"
    title_curve.align_y = "CENTER"
    title_curve.extrude = 0.045
    title_curve.bevel_depth = 0.010
    title_curve.space_character = 1.16
    title_curve.materials.append(title_mat)

    tag_size = min(0.32, 6.2 / max(1, len(brand_tag) * 0.72))
    tag_curve = bpy.data.curves.new("BillboardTaglineCurve", type="FONT")
    tag_curve.body = brand_tag
    tag_curve.size = tag_size
    tag_curve.align_x = "CENTER"
    tag_curve.align_y = "CENTER"
    tag_curve.extrude = 0.022
    tag_curve.bevel_depth = 0.004
    tag_curve.space_character = 1.18
    tag_curve.materials.append(tagline_mat)

    billboard_ys = []
    y = 35.0
    idx = 0
    while y <= ROAD_Y_MAX - 25.0:
        billboard_ys.append(y)
        root = bpy.data.objects.new(f"Billboard_{idx:02d}", None)
        root.location = (-11.35, y, 0.16)
        # Positive +22 deg Z rotation turns local -Y face normal toward (+X, -Y) — aimed straight at chase camera!
        root.rotation_euler = (0.0, 0.0, math.radians(22.0))
        coll.objects.link(root)

        f_obj = bpy.data.objects.new(f"Billboard_{idx:02d}_Frame", frame_mesh)
        coll.objects.link(f_obj)
        f_obj.parent = root

        t_obj = bpy.data.objects.new(f"Billboard_{idx:02d}_Title", title_curve)
        t_obj.location = (0.0, -0.245, 6.82)
        t_obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
        coll.objects.link(t_obj)
        t_obj.parent = root

        g_obj = bpy.data.objects.new(f"Billboard_{idx:02d}_Tagline", tag_curve)
        g_obj.location = (0.0, -0.245, 5.56)
        g_obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
        coll.objects.link(g_obj)
        g_obj.parent = root

        y += 50.0  # Strictly every 50 m on the sea side
        idx += 1

    return billboard_ys


# =============================================================================
# 14. TRAFFIC (Reuses Procedural Sports Car Mesh with Varied Paints)
# =============================================================================
def build_traffic(coll, shared_meshes, plate_text_mat):
    rng = random.Random(MASTER_SEED + 303)
    traffic_paint_mats = [
        make_car_paint_mat(f"Mat_TrafficPaint_{i}", rgba)
        for i, rgba in enumerate(TRAFFIC_PAINTS)
    ]

    # Oncoming cars (-X lanes: -1.75 inner, -5.25 outer), headlights ON with spot beams
    oncoming_y0s = [42.0, 96.0, 148.0, 205.0, 262.0, 320.0, 382.0, 445.0, 505.0, 565.0]
    for i, y0 in enumerate(oncoming_y0s):
        lane_x = -1.75 if (i % 2 == 0) else -5.25
        spd = -rng.uniform(18.0, 22.0)  # Driving toward -Y
        pmat = traffic_paint_mats[rng.randrange(len(traffic_paint_mats))]
        spawn_sports_car(
            name=f"Traffic_Oncoming_{i:02d}",
            coll=coll,
            shared_meshes=shared_meshes,
            paint_mat=pmat,
            x_pos=lane_x,
            y0=y0,
            speed_y=spd,
            facing_oncoming=True,
            add_headlight_spots=True,
            add_taillight_bounce=False,
            plate_text_mat=None,
        )

    # Same-direction slower cars in outer forward lane (+5.25), smoothly overtaken by hero car
    fwd_y0s = [30.0, 98.0, 172.0, 250.0, 335.0]
    for i, y0 in enumerate(fwd_y0s):
        spd = rng.uniform(14.5, 16.5)  # Slower than CAR_SPEED (24.0 m/s)
        pmat = traffic_paint_mats[(i + 2) % len(traffic_paint_mats)]
        spawn_sports_car(
            name=f"Traffic_Forward_{i:02d}",
            coll=coll,
            shared_meshes=shared_meshes,
            paint_mat=pmat,
            x_pos=5.25,
            y0=y0,
            speed_y=spd,
            facing_oncoming=False,
            add_headlight_spots=False,
            add_taillight_bounce=False,
            plate_text_mat=plate_text_mat,
        )


# =============================================================================
# 15. CHASE CAMERA (Linear Frame-Driven Tracking behind Hero Car)
# =============================================================================
def build_chase_camera(scene, coll):
    # Target empty moving identically to hero car: y(f) = 20.0 + CAR_SPEED * f / FPS
    target = bpy.data.objects.new("ChaseCamTarget", None)
    target.empty_display_type = "SPHERE"
    target.empty_display_size = 0.3
    coll.objects.link(target)
    keyframe_linear_y(target, x=0.55, y0=20.0, z=2.55, speed_y=CAR_SPEED)

    # Rear 3/4 low chase camera (1080x1350 vertical 4:5 commercial framing)
    cam_data = bpy.data.cameras.new("ChaseCamera")
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36.0
    cam_data.lens = 32.0
    cam_data.clip_start = 0.1
    cam_data.clip_end = 2500.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 7.4
    cam_data.dof.aperture_fstop = 5.6

    cam_obj = bpy.data.objects.new("ChaseCamera", cam_data)
    coll.objects.link(cam_obj)
    keyframe_linear_y(cam_obj, x=1.05, y0=-7.80, z=1.58, speed_y=CAR_SPEED)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    scene.camera = cam_obj
    return cam_obj


# =============================================================================
# 16. MAIN BUILD & RENDER ENTRY POINT
# =============================================================================
def build_scene(brand_key, frame_start, frame_end, out_dir, hdri_path=None):
    random.seed(MASTER_SEED)
    brand = BRANDS[brand_key]

    clear_scene()
    scene = bpy.context.scene

    # Organized scene collections
    coll_env = make_collection("01_Street_Environment")
    coll_palms = make_collection("02_Palms")
    coll_city = make_collection("03_City_Buildings")
    coll_bb = make_collection("04_Billboards")
    coll_cars = make_collection("05_Vehicles")
    coll_lights = make_collection("06_Lighting")
    coll_cam = make_collection("07_Camera")

    # Configure Cycles METAL GPU, OIDN denoising, motion blur, AgX, and bloom compositor
    configure_cycles_render(scene, frame_start, frame_end, out_dir)
    setup_compositor_bloom(scene, threshold=3.0)
    setup_world_and_sun(scene, hdri_path, coll_lights)

    # Build street, wet asphalt, markings, sidewalks, sea wall, sand & ocean
    build_street_environment(coll_env)

    # Build street lamps + spot lights & sea-side billboards (every 50 m)
    lamp_left_ys, lamp_right_ys = build_street_lamps(coll_env, coll_lights)
    billboard_ys = build_billboards(coll_bb, brand)

    # Build & instance 4 procedural palm variants
    build_and_place_palms(coll_palms, billboard_ys, lamp_left_ys, lamp_right_ys)

    # Build city buildings with floor ledges, framed windows, shopfronts, brand neon & blade signs
    build_buildings(coll_city, brand)

    # Shared procedural sports car materials & meshes
    hero_paint_mat = make_car_paint_mat("Mat_HeroCarPaint", brand["car_paint"])
    car_glass_mat = make_principled_mat(
        name="Mat_CarGlass",
        base_color=(0.012, 0.018, 0.028, 1.0),
        metallic=0.05,
        roughness=0.03,
        ior=1.52,
        specular_ior_level=0.80,
        coat_weight=1.0,
        coat_roughness=0.015,
        transmission_weight=0.35,
    )
    car_trim_mat = make_principled_mat(
        name="Mat_CarTrim",
        base_color=(0.022, 0.024, 0.028, 1.0),
        metallic=0.15,
        roughness=0.42,
        coat_weight=0.15,
    )
    tire_mat = make_principled_mat(
        name="Mat_CarTire",
        base_color=(0.020, 0.021, 0.023, 1.0),
        roughness=0.58,
        specular_ior_level=0.35,
    )
    rim_mat = make_principled_mat(
        name="Mat_CarRimAlloy",
        base_color=(0.48, 0.50, 0.54, 1.0),
        metallic=0.95,
        roughness=0.18,
        coat_weight=0.45,
    )
    disc_mat = make_principled_mat(
        name="Mat_CarBrakeDisc",
        base_color=(0.24, 0.25, 0.27, 1.0),
        metallic=0.90,
        roughness=0.36,
    )
    chrome_mat = make_principled_mat(
        name="Mat_CarExhaustChrome",
        base_color=(0.76, 0.77, 0.80, 1.0),
        metallic=0.98,
        roughness=0.12,
    )
    tail_led_mat = make_neon_mat("Mat_CarTailLED", (1.0, 0.022, 0.014, 1.0), strength=14.0)
    head_led_hero_mat = make_neon_mat("Mat_CarHeadLED_Hero", (1.0, 0.96, 0.90, 1.0), strength=12.0)
    head_led_oncoming_mat = make_neon_mat("Mat_CarHeadLED_Oncoming", (0.86, 0.94, 1.0, 1.0), strength=24.0)
    plate_face_mat = make_principled_mat(
        name="Mat_PlateFace",
        base_color=(0.78, 0.79, 0.81, 1.0),
        roughness=0.25,
        coat_weight=0.6,
        emission_color=(0.85, 0.87, 0.90, 1.0),
        emission_strength=0.45,
    )
    plate_lamp_mat = make_neon_mat("Mat_PlateLamp", (1.0, 0.95, 0.86, 1.0), strength=3.2)
    plate_text_mat = make_principled_mat(
        name="Mat_PlateText",
        base_color=(0.02, 0.025, 0.04, 1.0),
        roughness=0.35,
    )

    shared_car_meshes = {
        "body": build_car_body_mesh(hero_paint_mat, car_glass_mat, car_trim_mat),
        "wheel": build_wheel_mesh(tire_mat, rim_mat, disc_mat),
        "lightbar": build_car_rear_lightbar_mesh(car_trim_mat, tail_led_mat),
        "diffuser": build_car_diffuser_mesh(car_trim_mat, chrome_mat),
        "plate": build_car_plate_mesh(car_trim_mat, plate_face_mat, plate_lamp_mat),
        "headlights_hero": build_car_headlights_mesh(car_trim_mat, head_led_hero_mat),
        "headlights_oncoming": build_car_headlights_mesh(car_trim_mat, head_led_oncoming_mat),
    }

    # Hero car: y(frame) = CAR_SPEED * frame / FPS
    spawn_sports_car(
        name="HeroCar",
        coll=coll_cars,
        shared_meshes=shared_car_meshes,
        paint_mat=hero_paint_mat,
        x_pos=HERO_LANE_X,
        y0=0.0,
        speed_y=CAR_SPEED,
        facing_oncoming=False,
        add_headlight_spots=True,
        add_taillight_bounce=True,
        plate_text_mat=plate_text_mat,
    )

    # Traffic cars reusing the shared car body mesh with other metallic paints
    build_traffic(coll_cars, shared_car_meshes, plate_text_mat)

    # Linear frame-driven rear 3/4 chase camera
    build_chase_camera(scene, coll_cam)

    # Ensure keyframes cover requested range with linear extrapolation
    scene.frame_start = frame_start
    scene.frame_end = frame_end
    scene.frame_set(frame_start)
    bpy.context.view_layer.update()

    print(
        f"[Scene] Ready | brand={brand_key} | frames={frame_start}-{frame_end} "
        f"| res={RES_X}x{RES_Y}@{FPS}fps | out={out_dir}"
    )
    return scene


def main():
    brand_key, frame_start, frame_end, out_dir, hdri_path = parse_cli_args()
    build_scene(brand_key, frame_start, frame_end, out_dir, hdri_path=hdri_path)
    bpy.ops.render.render(animation=True)
    print(f"[Render] Completed frames {frame_start}-{frame_end} in {out_dir}")


if __name__ == "__main__":
    main()
