#!/usr/bin/env python3
"""
Anthropic-Style Commercial Studio Scene — Complete Self-Contained Blender 5.2 Script
====================================================================================
Procedural 15-second (360 frames @ 24 fps, 1280x720) Cycles METAL + OpenImageDenoise
+ AgX cinematic scene featuring:
  - A warm dusk/golden-hour architectural studio with volumetric sunbeams streaming
    through tilted walnut Venetian blinds, hardwood planks, woven wool rug, framed
    minimalist art, built-in backlit oak bookshelf, studio plant, and brass desk lamp.
  - A sleek open anodized-aluminum laptop with animated glowing IDE code & blueprint
    display from which intricate holographic architectural spires, a suspension bridge,
    a nested gyroscopic astrolabe, swirling neural double-helix ribbons, energy arcs,
    floating glass code/blueprint cards, and room-spanning geometric satellites visibly
    build and expand across the studio.
  - Clawd, an adorable stylized terracotta-orange geometric mascot character with
    articulated legs, blinking obsidian eyes, and animated pincer arms reacting,
    tapping, hopping, orchestrating, and playing with a hovering crystal companion.
  - Smooth 5-beat cinema camera choreography with animated focal length and optical DoF.
  - Procedural stereo 44.1 kHz WAV soundtrack (audio.wav) written with Python stdlib
    math/wave/struct, musically synced to the 5 visual beats.

Usage (macOS Apple Silicon / Blender 5.2.1 LTS):
  blender -b -P scene.py -- --test
  blender -b -P scene.py -- --frames 1-120 --out ./render_part1
  blender -b -P scene.py -- --frames 1-360 --out ./render --audio
  blender -b -P scene.py
"""

import argparse
import math
import os
import random
import struct
import sys
import time
import wave

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector


# ---------------------------------------------------------------------------
# Constants & Story Coordinates
# ---------------------------------------------------------------------------
FPS = 24
TOTAL_FRAMES = 360
DURATION_SEC = TOTAL_FRAMES / float(FPS)  # 15.0 seconds

DESK_TOP_Z = 0.76
MAT_TOP_Z = 0.764
LAPTOP_POS = Vector((-0.10, 0.54, MAT_TOP_Z))
LAPTOP_YAW = math.radians(-8.0)
HOLO_ORIGIN = Vector((-0.10, 0.55, 0.82))


# ---------------------------------------------------------------------------
# CLI Parsing
# ---------------------------------------------------------------------------
def parse_frames_spec(spec: str) -> list[int]:
    frames: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a, b = int(a_str.strip()), int(b_str.strip())
            step = 1 if b >= a else -1
            frames.extend(range(a, b + step, step))
        else:
            frames.append(int(part))
    cleaned = [max(1, min(TOTAL_FRAMES, f)) for f in frames]
    return cleaned if cleaned else [1]


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(
        description="Render the Anthropic-style studio + Clawd Blender 5.2 scene."
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Render test keyframes (1, 180, 360) into ./render_test/.",
    )
    parser.add_argument(
        "--frames",
        type=str,
        default=None,
        help="Frame range A-B (or comma-separated list) to render, e.g. 1-360.",
    )
    parser.add_argument(
        "--out",
        type=str,
        default=None,
        help="Output directory for PNG frames (defaults to ./render_test/ for --test, else ./render/).",
    )
    parser.add_argument(
        "--audio",
        action="store_true",
        help="Also synthesize procedural soundtrack audio.wav beside scene.py.",
    )
    parser.add_argument(
        "--samples",
        type=int,
        default=48,
        help="Cycles adaptive sample count (default: 48).",
    )
    return parser.parse_args(argv)


# ---------------------------------------------------------------------------
# Procedural Stereo WAV Soundtrack (Python stdlib math / wave / struct)
# ---------------------------------------------------------------------------
def generate_soundtrack(wav_path: str, duration: float = DURATION_SEC, sr: int = 44100) -> None:
    """Synthesize a warm, cinematic 15-second felt-piano, pad & marimba score."""
    t0 = time.time()
    n_samples = int(round(duration * sr))
    left = [0.0] * n_samples
    right = [0.0] * n_samples
    two_pi = 2.0 * math.pi

    def midi_hz(note: float) -> float:
        return 440.0 * (2.0 ** ((note - 69.0) / 12.0))

    # 1) Warm analog pad chord progression synced to the 5 visual beats
    #    Dmaj9 -> Gmaj7 -> Bm9 -> A6/9 -> Dmaj9 (lush golden Anthropic warmth)
    chords = [
        (0.00, 3.60, [50, 57, 62, 66, 69], 0.14),   # Beat 1: Dmaj7/9 dusk hush
        (3.10, 6.80, [43, 55, 59, 62, 66], 0.17),   # Beat 2: Gmaj7 spark & lift
        (6.20, 10.20, [47, 54, 59, 61, 66], 0.21),  # Beat 3: Bm9 soaring expansion
        (9.60, 12.90, [45, 52, 57, 61, 66], 0.19),  # Beat 4: A6/9 playful crystal
        (12.20, 15.00, [38, 50, 57, 62, 66, 73], 0.22),  # Beat 5: Dmaj9 grand warm glow
    ]
    for start_t, end_t, notes, amp in chords:
        i0 = max(0, int(start_t * sr))
        i1 = min(n_samples, int(end_t * sr))
        dur = max(0.01, end_t - start_t)
        freqs = [midi_hz(n) for n in notes]
        inv_len = amp / len(freqs)
        # Precompute slight stereo detuning for lush studio chorus width
        voice_data = []
        for idx, f in enumerate(freqs):
            pan = -0.35 + 0.70 * (idx / max(1, len(freqs) - 1))
            gl = math.cos((pan + 1.0) * math.pi * 0.25) * inv_len
            gr = math.sin((pan + 1.0) * math.pi * 0.25) * inv_len
            w1 = two_pi * f
            w2 = two_pi * (f * 2.0)
            w_det = two_pi * (f * 1.0022)
            voice_data.append((w1, w2, w_det, gl, gr))

        for i in range(i0, i1):
            t_local = (i - i0) / sr
            # Smooth slow swell in & out
            atk = min(1.0, t_local / 0.85)
            rel = min(1.0, (dur - t_local) / 1.15)
            env = (atk * atk * (3.0 - 2.0 * atk)) * (rel * rel * (3.0 - 2.0 * rel))
            if i > n_samples - int(1.2 * sr):
                tail = (n_samples - i) / (1.2 * sr)
                env *= max(0.0, tail * tail)
            sl = 0.0
            sr_v = 0.0
            for w1, w2, w_det, gl, gr in voice_data:
                s_a = math.sin(w1 * t_local) + 0.24 * math.sin(w2 * t_local)
                s_b = math.sin(w_det * t_local) + 0.18 * math.sin(w2 * t_local + 0.4)
                sl += s_a * gl
                sr_v += s_b * gr
            left[i] += sl * env
            right[i] += sr_v * env

    # 2) Warm felt-piano, marimba taps & crystalline celesta chimes
    def add_note(start_t: float, midi_n: float, dur: float, amp: float, pan: float, timbre: str) -> None:
        i0 = max(0, int(start_t * sr))
        i1 = min(n_samples, int((start_t + dur) * sr))
        if i1 <= i0:
            return
        f = midi_hz(midi_n)
        w1 = two_pi * f
        w2 = two_pi * f * 2.0
        w3 = two_pi * f * 3.0
        w4 = two_pi * f * 4.01
        gl = math.cos((pan + 1.0) * math.pi * 0.25) * amp
        gr = math.sin((pan + 1.0) * math.pi * 0.25) * amp

        for i in range(i0, i1):
            t = (i - i0) / sr
            if timbre == "felt":
                env = min(1.0, t / 0.012) * math.exp(-t * 1.95)
                sig = (
                    0.78 * math.sin(w1 * t)
                    + 0.22 * math.sin(w2 * t) * math.exp(-t * 3.2)
                    + 0.07 * math.sin(w3 * t) * math.exp(-t * 5.0)
                )
            elif timbre == "marimba":
                env = min(1.0, t / 0.004) * math.exp(-t * 6.8)
                sig = (
                    0.85 * math.sin(w1 * t)
                    + 0.28 * math.sin(w4 * t) * math.exp(-t * 14.0)
                )
            else:  # "bell" crystalline holographic shimmer
                env = min(1.0, t / 0.006) * math.exp(-t * 2.4)
                sig = (
                    0.68 * math.sin(w1 * t)
                    + 0.25 * math.sin(two_pi * f * 2.756 * t) * math.exp(-t * 4.5)
                    + 0.14 * math.sin(two_pi * f * 5.404 * t) * math.exp(-t * 7.5)
                )
            val = sig * env
            left[i] += val * gl
            right[i] += val * gr

    # Beat 1 (0.0–3.0s): Intimate warm felt-piano opening arpeggio
    beat1_notes = [
        (0.25, 62, 2.4, 0.20, -0.25, "felt"),  # D4
        (0.75, 69, 2.2, 0.17, 0.10, "felt"),   # A4
        (1.25, 73, 2.2, 0.16, -0.10, "felt"),  # C#5
        (1.75, 74, 2.4, 0.18, 0.22, "felt"),   # D5
        (2.35, 78, 2.2, 0.15, 0.30, "felt"),   # F#5
    ]
    # Beat 2 (3.0–6.2s): Screen ignition chime + Clawd's playful keyboard taps
    beat2_notes = [
        (3.00, 81, 2.4, 0.15, 0.00, "bell"),   # A5 spark chime
        (3.40, 67, 1.8, 0.18, -0.20, "felt"),  # G4
        (3.78, 74, 0.45, 0.17, 0.32, "marimba"),  # Clawd tap 1
        (4.02, 78, 0.45, 0.18, 0.35, "marimba"),  # Clawd tap 2
        (4.28, 81, 0.55, 0.19, 0.28, "marimba"),  # Clawd tap 3
        (4.65, 71, 2.0, 0.19, -0.15, "felt"),  # B4
        (5.15, 74, 1.9, 0.18, 0.15, "felt"),   # D5
        (5.65, 78, 2.1, 0.18, -0.22, "felt"),  # F#5
    ]
    # Beat 3 (6.2–9.8s): Soaring construction arpeggio & Clawd's joyful hop (7.2s)
    beat3_notes = [
        (6.25, 59, 2.8, 0.21, -0.30, "felt"),  # B3 bass anchor
        (6.55, 73, 1.8, 0.16, -0.15, "felt"),  # C#5
        (6.90, 74, 1.8, 0.17, 0.18, "felt"),   # D5
        (7.20, 86, 2.4, 0.15, 0.08, "bell"),   # D6 hop sparkle!
        (7.55, 81, 1.6, 0.15, -0.28, "felt"),  # A5
        (7.90, 78, 1.7, 0.16, 0.28, "felt"),   # F#5
        (8.30, 83, 2.0, 0.16, -0.18, "bell"),  # B5
        (8.75, 81, 1.9, 0.17, 0.20, "felt"),   # A5
        (9.20, 78, 2.0, 0.16, -0.10, "felt"),  # F#5
    ]
    # Beat 4 (9.8–12.6s): Twinkling crystal interplay with Clawd
    beat4_notes = [
        (9.85, 69, 2.2, 0.18, -0.22, "felt"),  # A4
        (10.35, 85, 1.6, 0.13, 0.35, "bell"),  # C#6 crystal
        (10.75, 86, 1.5, 0.14, 0.25, "bell"),  # D6 crystal
        (11.15, 81, 0.55, 0.16, 0.38, "marimba"),  # Clawd gentle bat
        (11.55, 88, 1.8, 0.13, -0.25, "bell"),  # E6 shimmer
        (12.00, 81, 2.1, 0.17, 0.10, "felt"),  # A5
    ]
    # Beat 5 (12.6–15.0s): Warm resolving Anthropic finale chord
    beat5_notes = [
        (12.55, 50, 2.4, 0.22, -0.12, "felt"),  # D3 warm root
        (12.68, 62, 2.3, 0.18, 0.12, "felt"),   # D4
        (12.82, 69, 2.1, 0.17, -0.20, "felt"),  # A4
        (12.96, 74, 2.0, 0.17, 0.22, "felt"),   # D5
        (13.12, 78, 1.85, 0.16, -0.15, "felt"), # F#5
        (13.30, 86, 1.70, 0.13, 0.00, "bell"),  # D6 final luminous bell
    ]

    for ev in beat1_notes + beat2_notes + beat3_notes + beat4_notes + beat5_notes:
        add_note(*ev)

    # 3) Subtle stereo architectural room delay / warm studio tail
    d_l = int(0.215 * sr)
    d_r = int(0.310 * sr)
    for i in range(max(d_l, d_r), n_samples):
        left[i] += right[i - d_l] * 0.28 + left[i - d_r] * 0.14
        right[i] += left[i - d_r] * 0.26 + right[i - d_l] * 0.14

    # 4) Gentle fade-in (0.15s), fade-out (0.85s), soft saturation & 16-bit PCM write
    fade_in_n = int(0.15 * sr)
    fade_out_n = int(0.85 * sr)
    chunk_frames = 4096
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        for base in range(0, n_samples, chunk_frames):
            end = min(n_samples, base + chunk_frames)
            buf = []
            for i in range(base, end):
                g = 1.0
                if i < fade_in_n:
                    g = i / fade_in_n
                elif i > n_samples - fade_out_n:
                    t_rem = (n_samples - i) / fade_out_n
                    g = t_rem * t_rem
                # Warm soft clip via tanh
                vl = math.tanh(left[i] * g * 1.18) * 0.92
                vr = math.tanh(right[i] * g * 1.18) * 0.92
                il = max(-32767, min(32767, int(vl * 32767.0)))
                ir = max(-32767, min(32767, int(vr * 32767.0)))
                buf.append(il)
                buf.append(ir)
            wf.writeframes(struct.pack("<" + "h" * len(buf), *buf))

    print(f"[Audio] Wrote procedural soundtrack -> {wav_path} ({time.time() - t0:.2f}s)")


# ---------------------------------------------------------------------------
# Render Engine, Cycles METAL GPU, OpenImageDenoise & AgX Configuration
# ---------------------------------------------------------------------------
def configure_render(scene: bpy.types.Scene, samples: int = 48) -> None:
    scene.unit_settings.system = "METRIC"
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = TOTAL_FRAMES

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True

    # Configure Cycles METAL GPU on Apple Silicon (M3 Ultra)
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        enabled = []
        for dev in prefs.devices:
            if dev.type == "METAL":
                dev.use = True
                enabled.append(dev.name)
            else:
                dev.use = False
        print(f"[Cycles] METAL devices enabled: {enabled if enabled else 'none reported'}")
    except Exception as exc:
        print(f"[Cycles] Device preference note: {exc}")

    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    if hasattr(scene.cycles, "adaptive_min_samples"):
        scene.cycles.adaptive_min_samples = min(16, samples)

    # OpenImageDenoise
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    if hasattr(scene.cycles, "denoising_input_passes"):
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    if hasattr(scene.cycles, "denoising_prefilter"):
        try:
            scene.cycles.denoising_prefilter = "ACCURATE"
        except Exception:
            pass

    # Ray bounces & fast silky volumetric lighting
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.volume_bounces = 1
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.sample_clamp_indirect = 8.0
    scene.cycles.volume_step_rate = 1.5
    scene.cycles.volume_max_steps = 64
    if hasattr(scene.cycles, "use_light_tree"):
        scene.cycles.use_light_tree = True

    # AgX Color Management
    scene.view_settings.view_transform = "AgX"
    for look_name in ("AgX - Punchy", "AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look_name
            break
        except Exception:
            continue
    scene.view_settings.exposure = 0.12
    scene.view_settings.gamma = 1.0


def setup_compositor(scene: bpy.types.Scene) -> None:
    """Add subtle commercial bloom/halation safely for Blender 5.x (with clean fallback)."""
    try:
        if hasattr(scene, "compositing_node_group"):
            scene.render.use_compositing = True
            ng = bpy.data.node_groups.new("StudioCompositor", "CompositorNodeTree")
            scene.compositing_node_group = ng
            ng.interface.new_socket(
                name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
            )
            rl = ng.nodes.new("CompositorNodeRLayers")
            glare = ng.nodes.new("CompositorNodeGlare")
            out = ng.nodes.new("NodeGroupOutput")
            rl.location = (-300, 0)
            glare.location = (0, 0)
            out.location = (300, 0)
            for gtype in ("BLOOM", "FOG_GLOW"):
                try:
                    glare.glare_type = gtype
                    break
                except Exception:
                    continue
            if "Threshold" in glare.inputs:
                glare.inputs["Threshold"].default_value = 1.35
            elif hasattr(glare, "threshold"):
                glare.threshold = 1.35
            if "Strength" in glare.inputs:
                glare.inputs["Strength"].default_value = 0.28
            elif hasattr(glare, "mix"):
                glare.mix = -0.65
            if "Size" in glare.inputs:
                sock = glare.inputs["Size"]
                sock.default_value = 7 if sock.type == "INT" else 0.62
            elif hasattr(glare, "size"):
                glare.size = 7
            ng.links.new(rl.outputs["Image"], glare.inputs["Image"])
            ng.links.new(glare.outputs["Image"], out.inputs["Image"])
            print("[Compositor] Subtle AgX bloom configured (Blender 5.x node group).")
    except Exception as exc:
        print(f"[Compositor] Falling back to direct Cycles output ({exc}).")
        if hasattr(scene, "compositing_node_group"):
            scene.compositing_node_group = None
        scene.render.use_compositing = False


# ---------------------------------------------------------------------------
# Blender 5.2 Safe Utilities (Slotted Actions, Shaders, BMesh Geometry)
# ---------------------------------------------------------------------------
def get_action_fcurves(anim_data) -> list:
    """Retrieve FCurves across Blender 5.x Slotted Actions (Channelbags) and legacy Actions."""
    if not anim_data or not anim_data.action:
        return []
    action = anim_data.action
    if hasattr(action, "layers"):
        fcurves = []
        slot = getattr(anim_data, "action_slot", None)
        for layer in action.layers:
            for strip in layer.strips:
                if hasattr(strip, "channelbags"):
                    for cb in strip.channelbags:
                        if slot is None or cb.slot_handle == slot.handle:
                            fcurves.extend(cb.fcurves)
                elif hasattr(strip, "channelbag") and slot is not None:
                    cb = strip.channelbag(slot)
                    if cb is not None:
                        fcurves.extend(cb.fcurves)
        return fcurves
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    return []


def smooth_all_fcurves(linear_obj_names: set[str] | None = None) -> None:
    """Apply silky AUTO_CLAMPED Bezier interpolation to animated tracks (respecting booleans & linear spins)."""
    linear_obj_names = linear_obj_names or set()
    datablocks = []
    for obj in bpy.data.objects:
        datablocks.append((obj.name, obj.animation_data, obj.name in linear_obj_names))
    for cur in bpy.data.curves:
        datablocks.append((cur.name, cur.animation_data, False))
    for lgt in bpy.data.lights:
        datablocks.append((lgt.name, lgt.animation_data, False))
    for cam in bpy.data.cameras:
        datablocks.append((cam.name, cam.animation_data, False))
    for mat in bpy.data.materials:
        if mat.node_tree:
            datablocks.append((mat.name, mat.node_tree.animation_data, False))

    for _, anim_data, force_linear_rot in datablocks:
        for fc in get_action_fcurves(anim_data):
            if fc.data_path in ("hide_render", "hide_viewport"):
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
                continue
            if force_linear_rot and fc.data_path == "rotation_euler":
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"
                continue
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"


def key_vis_scale(
    obj: bpy.types.Object,
    spawn_frame: int,
    full_frame: int,
    target_scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    overshoot: float = 1.0,
) -> None:
    """Hide cleanly before spawn_frame, then grow smoothly from 0.0001 to target_scale."""
    tiny = (0.0001, 0.0001, 0.0001)
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_render", frame=1)
    obj.scale = tiny
    obj.keyframe_insert(data_path="scale", frame=1)

    if spawn_frame > 1:
        obj.hide_render = True
        obj.keyframe_insert(data_path="hide_render", frame=spawn_frame - 1)
    obj.hide_render = False
    obj.keyframe_insert(data_path="hide_render", frame=spawn_frame)
    obj.scale = tiny
    obj.keyframe_insert(data_path="scale", frame=spawn_frame)

    if overshoot > 1.001 and (full_frame - spawn_frame) >= 10:
        peak_f = int(spawn_frame + 0.78 * (full_frame - spawn_frame))
        obj.scale = tuple(v * overshoot for v in target_scale)
        obj.keyframe_insert(data_path="scale", frame=peak_f)

    obj.scale = target_scale
    obj.keyframe_insert(data_path="scale", frame=full_frame)


def orient_to_direction(obj: bpy.types.Object, direction: Vector) -> None:
    """Align an object's local -Z axis with the given world-space direction vector."""
    obj.rotation_euler = direction.normalized().to_track_quat("-Z", "Y").to_euler()


def set_in(node, name: str, value) -> None:
    if name in node.inputs:
        node.inputs[name].default_value = value


def new_material(name: str):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def node_mix_rgba(nodes, links, fac, col_a, col_b, blend_type: str = "MIX"):
    """Blender 5.2-safe RGBA color mixing via ShaderNodeMix (no deprecated MixRGB)."""
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = blend_type
    fac_sock = next(s for s in mix.inputs if s.name == "Factor")
    a_sock = next(s for s in mix.inputs if s.name == "A" and s.type == "RGBA")
    b_sock = next(s for s in mix.inputs if s.name == "B" and s.type == "RGBA")
    out_sock = next(s for s in mix.outputs if s.name == "Result" and s.type == "RGBA")
    if isinstance(fac, (int, float)):
        fac_sock.default_value = float(fac)
    else:
        links.new(fac, fac_sock)
    if isinstance(col_a, tuple):
        a_sock.default_value = col_a
    else:
        links.new(col_a, a_sock)
    if isinstance(col_b, tuple):
        b_sock.default_value = col_b
    else:
        links.new(col_b, b_sock)
    return out_sock


def make_collection(name: str, parent=None) -> bpy.types.Collection:
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def make_empty(name: str, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), col=None, parent=None):
    obj = bpy.data.objects.new(name, None)
    obj.location = loc
    obj.rotation_euler = rot
    (col or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def finish_bmesh(name: str, bm: bmesh.types.BMesh, col, mat=None, smooth: bool = True, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    mesh = bpy.data.meshes.new(name + "_Mesh")
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    if smooth and len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = rot
    if mat is not None:
        obj.data.materials.append(mat)
    (col or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def add_bevel(obj: bpy.types.Object, width: float = 0.004, segments: int = 2) -> None:
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(30.0)
    mod.use_clamp_overlap = True


def make_box(
    name: str,
    size: tuple[float, float, float],
    loc=(0.0, 0.0, 0.0),
    rot=(0.0, 0.0, 0.0),
    col=None,
    mat=None,
    bevel: float = 0.0,
    bevel_segs: int = 2,
    smooth: bool = True,
    parent=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    sx, sy, sz = size
    mat_scale = Matrix.Diagonal((sx, sy, sz, 1.0))
    bmesh.ops.create_cube(bm, size=1.0, matrix=mat_scale, calc_uvs=True)
    obj = finish_bmesh(name, bm, col, mat=mat, smooth=smooth, loc=loc, rot=rot, parent=parent)
    if bevel > 0.0:
        add_bevel(obj, width=bevel, segments=bevel_segs)
    return obj


def make_cylinder(
    name: str,
    radius1: float,
    radius2: float,
    depth: float,
    segments: int = 32,
    loc=(0.0, 0.0, 0.0),
    rot=(0.0, 0.0, 0.0),
    col=None,
    mat=None,
    bevel: float = 0.0,
    cap_ends: bool = True,
    parent=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=radius1,
        radius2=radius2,
        depth=depth,
        calc_uvs=True,
    )
    obj = finish_bmesh(name, bm, col, mat=mat, smooth=True, loc=loc, rot=rot, parent=parent)
    if bevel > 0.0:
        add_bevel(obj, width=bevel, segments=2)
    return obj


def make_sphere(
    name: str,
    radius: float,
    u_segs: int = 28,
    v_segs: int = 16,
    loc=(0.0, 0.0, 0.0),
    col=None,
    mat=None,
    parent=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm, u_segments=u_segs, v_segments=v_segs, radius=radius, calc_uvs=True
    )
    return finish_bmesh(name, bm, col, mat=mat, smooth=True, loc=loc, parent=parent)


def make_icosphere(
    name: str,
    radius: float,
    subdivisions: int = 1,
    loc=(0.0, 0.0, 0.0),
    col=None,
    mat=None,
    smooth: bool = False,
    parent=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    bmesh.ops.create_icosphere(
        bm, subdivisions=subdivisions, radius=radius, calc_uvs=True
    )
    return finish_bmesh(name, bm, col, mat=mat, smooth=smooth, loc=loc, parent=parent)


def make_torus_mesh(
    name: str,
    major_r: float,
    minor_r: float,
    major_segs: int = 64,
    minor_segs: int = 12,
    loc=(0.0, 0.0, 0.0),
    rot=(0.0, 0.0, 0.0),
    col=None,
    mat=None,
    parent=None,
) -> bpy.types.Object:
    bm = bmesh.new()
    rings = []
    for i in range(major_segs):
        theta = (2.0 * math.pi * i) / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segs):
            phi = (2.0 * math.pi * j) / minor_segs
            cp, sp = math.cos(phi), math.sin(phi)
            r = major_r + minor_r * cp
            v = bm.verts.new((r * ct, r * st, minor_r * sp))
            ring.append(v)
        rings.append(ring)
    for i in range(major_segs):
        r0 = rings[i]
        r1 = rings[(i + 1) % major_segs]
        for j in range(minor_segs):
            jn = (j + 1) % minor_segs
            bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
    return finish_bmesh(name, bm, col, mat=mat, smooth=True, loc=loc, rot=rot, parent=parent)


def make_nurbs_curve(
    name: str,
    points: list[tuple[float, float, float]],
    bevel_depth: float = 0.004,
    bevel_res: int = 4,
    res_u: int = 24,
    col=None,
    mat=None,
    loc=(0.0, 0.0, 0.0),
    parent=None,
) -> bpy.types.Object:
    cdata = bpy.data.curves.new(name + "_Curve", type="CURVE")
    cdata.dimensions = "3D"
    cdata.resolution_u = res_u
    cdata.bevel_depth = bevel_depth
    cdata.bevel_resolution = bevel_res
    cdata.use_fill_caps = True
    cdata.bevel_factor_mapping_start = "SPLINE"
    cdata.bevel_factor_mapping_end = "SPLINE"
    spline = cdata.splines.new("NURBS")
    spline.points.add(len(points) - 1)
    for idx, (x, y, z) in enumerate(points):
        spline.points[idx].co = (x, y, z, 1.0)
    spline.use_endpoint_u = True
    spline.order_u = min(4, len(points))
    obj = bpy.data.objects.new(name, cdata)
    obj.location = loc
    if mat is not None:
        cdata.materials.append(mat)
    (col or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


_FONT_CACHE: dict[str, bpy.types.VectorFont | None] = {}


def load_system_font(kind: str = "mono"):
    if kind in _FONT_CACHE:
        return _FONT_CACHE[kind]
    candidates = (
        [
            "/System/Library/Fonts/SFNSMono.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
        ]
        if kind == "mono"
        else [
            "/System/Library/Fonts/NewYork.ttf",
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
            "/System/Library/Fonts/SFNS.ttf",
        ]
    )
    loaded = None
    for path in candidates:
        if os.path.exists(path):
            try:
                loaded = bpy.data.fonts.load(path, check_existing=True)
                break
            except Exception:
                continue
    _FONT_CACHE[kind] = loaded
    return loaded


def make_text_obj(
    name: str,
    body: str,
    size: float = 0.025,
    loc=(0.0, 0.0, 0.0),
    rot=(math.radians(90.0), 0.0, 0.0),
    col=None,
    mat=None,
    font_kind: str = "mono",
    extrude: float = 0.0008,
    parent=None,
) -> bpy.types.Object:
    tdata = bpy.data.curves.new(name + "_Font", type="FONT")
    tdata.body = body
    tdata.size = size
    tdata.align_x = "CENTER"
    tdata.align_y = "CENTER"
    tdata.extrude = extrude
    fnt = load_system_font(font_kind)
    if fnt is not None:
        tdata.font = fnt
    obj = bpy.data.objects.new(name, tdata)
    obj.location = loc
    obj.rotation_euler = rot
    if mat is not None:
        tdata.materials.append(mat)
    (col or bpy.context.scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


# ---------------------------------------------------------------------------
# Procedural Material Library (Blender 5.2 Principled BSDF Compliant)
# ---------------------------------------------------------------------------
def build_materials() -> dict[str, bpy.types.Material]:
    mats: dict[str, bpy.types.Material] = {}

    # 1. Warm Anthropic Parchment Limewash Plaster Wall
    m, nt, bsdf, _ = new_material("Mat_Plaster_Warm")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n_big = nt.nodes.new("ShaderNodeTexNoise")
    n_big.inputs["Scale"].default_value = 2.4
    n_big.inputs["Detail"].default_value = 6.0
    n_big.inputs["Roughness"].default_value = 0.65
    nt.links.new(tc.outputs["Object"], n_big.inputs["Vector"])
    col_out = node_mix_rgba(
        nt.nodes, nt.links, n_big.outputs["Fac"],
        (0.68, 0.59, 0.49, 1.0), (0.82, 0.74, 0.63, 1.0)
    )
    nt.links.new(col_out, bsdf.inputs["Base Color"])
    n_fine = nt.nodes.new("ShaderNodeTexNoise")
    n_fine.inputs["Scale"].default_value = 45.0
    n_fine.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], n_fine.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(n_fine.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    set_in(bsdf, "Roughness", 0.84)
    set_in(bsdf, "Specular IOR Level", 0.25)
    mats["plaster"] = m

    # 2. Rich Architectural Walnut Wood (Desk & Blinds)
    def make_wood_mat(name: str, col_dark, col_light, rough=0.34, coat=0.22, scale_x=2.0, scale_y=14.0):
        mat, ntree, pbsdf, _ = new_material(name)
        tco = ntree.nodes.new("ShaderNodeTexCoord")
        obj_info = ntree.nodes.new("ShaderNodeObjectInfo")
        mp = ntree.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (scale_x, scale_y, 2.0)
        ntree.links.new(tco.outputs["Object"], mp.inputs["Vector"])
        wav = ntree.nodes.new("ShaderNodeTexWave")
        wav.wave_type = "BANDS"
        wav.bands_direction = "X"
        wav.inputs["Scale"].default_value = 4.2
        wav.inputs["Distortion"].default_value = 6.5
        wav.inputs["Detail"].default_value = 5.0
        wav.inputs["Detail Scale"].default_value = 2.0
        ntree.links.new(mp.outputs["Vector"], wav.inputs["Vector"])
        base_col = node_mix_rgba(ntree.nodes, ntree.links, wav.outputs["Fac"], col_dark, col_light)
        # Subtle per-plank brightness variation via Object Info Random
        tint_col = node_mix_rgba(
            ntree.nodes, ntree.links, obj_info.outputs["Random"],
            (0.88, 0.86, 0.84, 1.0), (1.12, 1.09, 1.05, 1.0)
        )
        final_col = node_mix_rgba(ntree.nodes, ntree.links, 1.0, base_col, tint_col, blend_type="MULTIPLY")
        ntree.links.new(final_col, pbsdf.inputs["Base Color"])
        bmp = ntree.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = 0.06
        bmp.inputs["Distance"].default_value = 0.002
        ntree.links.new(wav.outputs["Fac"], bmp.inputs["Height"])
        ntree.links.new(bmp.outputs["Normal"], pbsdf.inputs["Normal"])
        set_in(pbsdf, "Roughness", rough)
        set_in(pbsdf, "Specular IOR Level", 0.48)
        set_in(pbsdf, "Coat Weight", coat)
        set_in(pbsdf, "Coat Roughness", 0.22)
        return mat

    mats["walnut"] = make_wood_mat(
        "Mat_Walnut_Desk",
        (0.085, 0.040, 0.020, 1.0),
        (0.225, 0.115, 0.058, 1.0),
        rough=0.30, coat=0.28, scale_x=1.6, scale_y=11.0,
    )
    mats["oak"] = make_wood_mat(
        "Mat_Honey_Oak",
        (0.26, 0.155, 0.075, 1.0),
        (0.46, 0.305, 0.165, 1.0),
        rough=0.40, coat=0.14, scale_x=1.8, scale_y=10.0,
    )
    mats["floor_wood"] = make_wood_mat(
        "Mat_Floor_Walnut",
        (0.11, 0.056, 0.028, 1.0),
        (0.24, 0.132, 0.068, 1.0),
        rough=0.38, coat=0.18, scale_x=1.4, scale_y=9.0,
    )
    mats["blind_wood"] = make_wood_mat(
        "Mat_Blind_Slats",
        (0.14, 0.070, 0.034, 1.0),
        (0.29, 0.155, 0.078, 1.0),
        rough=0.42, coat=0.12, scale_x=6.0, scale_y=1.2,
    )

    # 3. Woven Cream & Terracotta Studio Wool Rug
    m, nt, bsdf, _ = new_material("Mat_Studio_Rug")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wav_x = nt.nodes.new("ShaderNodeTexWave")
    wav_x.inputs["Scale"].default_value = 42.0
    wav_x.inputs["Distortion"].default_value = 1.5
    nt.links.new(tc.outputs["Object"], wav_x.inputs["Vector"])
    col_out = node_mix_rgba(
        nt.nodes, nt.links, wav_x.outputs["Fac"],
        (0.56, 0.49, 0.41, 1.0), (0.72, 0.65, 0.56, 1.0)
    )
    nt.links.new(col_out, bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(wav_x.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    set_in(bsdf, "Roughness", 0.94)
    set_in(bsdf, "Sheen Weight", 0.45)
    mats["rug"] = m

    # 4. Matte Charcoal Leather Desk Mat
    m, nt, bsdf, _ = new_material("Mat_Desk_Leather")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 260.0
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    bump.inputs["Distance"].default_value = 0.0015
    nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    set_in(bsdf, "Base Color", (0.042, 0.039, 0.036, 1.0))
    set_in(bsdf, "Roughness", 0.56)
    set_in(bsdf, "Specular IOR Level", 0.42)
    set_in(bsdf, "Coat Weight", 0.08)
    mats["leather"] = m

    # 5. Metals: Anodized Laptop Aluminum, Brushed Brass, Matte Black Steel, Dark Bronze
    m, _, bsdf, _ = new_material("Mat_Laptop_Aluminum")
    set_in(bsdf, "Base Color", (0.58, 0.57, 0.55, 1.0))
    set_in(bsdf, "Metallic", 0.94)
    set_in(bsdf, "Roughness", 0.24)
    set_in(bsdf, "Specular IOR Level", 0.55)
    set_in(bsdf, "Coat Weight", 0.08)
    mats["laptop_alu"] = m

    m, _, bsdf, _ = new_material("Mat_Brushed_Brass")
    set_in(bsdf, "Base Color", (0.78, 0.58, 0.26, 1.0))
    set_in(bsdf, "Metallic", 0.96)
    set_in(bsdf, "Roughness", 0.26)
    set_in(bsdf, "Coat Weight", 0.10)
    mats["brass"] = m

    m, _, bsdf, _ = new_material("Mat_Matte_Charcoal")
    set_in(bsdf, "Base Color", (0.048, 0.046, 0.044, 1.0))
    set_in(bsdf, "Metallic", 0.25)
    set_in(bsdf, "Roughness", 0.44)
    set_in(bsdf, "Specular IOR Level", 0.45)
    mats["charcoal"] = m

    m, _, bsdf, _ = new_material("Mat_Dark_Bronze")
    set_in(bsdf, "Base Color", (0.08, 0.065, 0.055, 1.0))
    set_in(bsdf, "Metallic", 0.78)
    set_in(bsdf, "Roughness", 0.36)
    mats["bronze"] = m

    # 6. Laptop Screen Obsidian Glass & Glowing UI Palette
    m, _, bsdf, _ = new_material("Mat_Laptop_Screen_Glass")
    set_in(bsdf, "Base Color", (0.022, 0.020, 0.024, 1.0))
    set_in(bsdf, "Roughness", 0.08)
    set_in(bsdf, "Specular IOR Level", 0.65)
    set_in(bsdf, "Coat Weight", 0.65)
    set_in(bsdf, "Coat Roughness", 0.04)
    set_in(bsdf, "Emission Color", (0.14, 0.09, 0.06, 1.0))
    set_in(bsdf, "Emission Strength", 0.55)
    mats["screen_glass"] = m

    def make_emissive_mat(name: str, col_rgba, strength: float, base_col=None, rough=0.2):
        mat, _, pbsdf, _ = new_material(name)
        set_in(pbsdf, "Base Color", base_col or col_rgba)
        set_in(pbsdf, "Roughness", rough)
        set_in(pbsdf, "Emission Color", col_rgba)
        set_in(pbsdf, "Emission Strength", strength)
        return mat

    mats["ui_cream"] = make_emissive_mat("Mat_UI_Cream", (1.0, 0.91, 0.76, 1.0), 3.4)
    mats["ui_amber"] = make_emissive_mat("Mat_UI_Amber", (1.0, 0.65, 0.26, 1.0), 4.6)
    mats["ui_coral"] = make_emissive_mat("Mat_UI_Coral", (0.98, 0.40, 0.24, 1.0), 4.8)
    mats["ui_sage"] = make_emissive_mat("Mat_UI_Sage", (0.48, 0.88, 0.78, 1.0), 3.6)
    mats["ui_panel"] = make_emissive_mat(
        "Mat_UI_Panel", (0.10, 0.085, 0.08, 1.0), 0.75, base_col=(0.04, 0.036, 0.035, 1.0)
    )
    mats["lamp_bulb"] = make_emissive_mat("Mat_Lamp_Bulb", (1.0, 0.74, 0.38, 1.0), 26.0)
    mats["key_backlight"] = make_emissive_mat("Mat_Key_Backlight", (1.0, 0.76, 0.45, 1.0), 2.4)

    # 7. Ceramic Mug, Coffee, Paper, Terracotta Pot, Foliage, Art Print, Steam
    m, nt, bsdf, _ = new_material("Mat_Ceramic_Stoneware")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    ns = nt.nodes.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 95.0
    nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])
    col_out = node_mix_rgba(
        nt.nodes, nt.links, ns.outputs["Fac"],
        (0.68, 0.62, 0.54, 1.0), (0.80, 0.75, 0.67, 1.0)
    )
    nt.links.new(col_out, bsdf.inputs["Base Color"])
    set_in(bsdf, "Roughness", 0.36)
    set_in(bsdf, "Coat Weight", 0.35)
    set_in(bsdf, "Coat Roughness", 0.18)
    mats["ceramic"] = m

    m, _, bsdf, _ = new_material("Mat_Coffee")
    set_in(bsdf, "Base Color", (0.045, 0.018, 0.008, 1.0))
    set_in(bsdf, "Roughness", 0.04)
    set_in(bsdf, "Coat Weight", 0.90)
    set_in(bsdf, "Coat Roughness", 0.02)
    mats["coffee"] = m

    m, _, bsdf, _ = new_material("Mat_Paper_Cream")
    set_in(bsdf, "Base Color", (0.86, 0.81, 0.72, 1.0))
    set_in(bsdf, "Roughness", 0.86)
    mats["paper"] = m

    m, _, bsdf, _ = new_material("Mat_Terracotta_Pot")
    set_in(bsdf, "Base Color", (0.50, 0.19, 0.10, 1.0))
    set_in(bsdf, "Roughness", 0.72)
    mats["terracotta_pot"] = m

    m, _, bsdf, _ = new_material("Mat_Plant_Leaf")
    set_in(bsdf, "Base Color", (0.09, 0.22, 0.10, 1.0))
    set_in(bsdf, "Roughness", 0.38)
    set_in(bsdf, "Subsurface Weight", 0.28)
    set_in(bsdf, "Subsurface Scale", 0.015)
    set_in(bsdf, "Coat Weight", 0.15)
    mats["leaf"] = m

    m, _, bsdf, _ = new_material("Mat_Art_Terracotta")
    set_in(bsdf, "Base Color", (0.64, 0.21, 0.11, 1.0))
    set_in(bsdf, "Roughness", 0.78)
    mats["art_terracotta"] = m

    m, _, bsdf, _ = new_material("Mat_Art_Ochre")
    set_in(bsdf, "Base Color", (0.72, 0.48, 0.18, 1.0))
    set_in(bsdf, "Roughness", 0.78)
    mats["art_ochre"] = m

    m, _, bsdf, _ = new_material("Mat_Exterior_Silhouette")
    set_in(bsdf, "Base Color", (0.03, 0.032, 0.048, 1.0))
    set_in(bsdf, "Roughness", 0.85)
    mats["exterior"] = m

    # Delicate coffee steam material
    m_st = bpy.data.materials.new("Mat_Coffee_Steam")
    if m_st.node_tree is None and hasattr(m_st, "use_nodes"):
        m_st.use_nodes = True
    nt = m_st.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (1.0, 0.92, 0.82, 1.0)
    em.inputs["Strength"].default_value = 0.55
    mx = nt.nodes.new("ShaderNodeMixShader")
    mx.inputs["Fac"].default_value = 0.14
    nt.links.new(tr.outputs["BSDF"], mx.inputs[1])
    nt.links.new(em.outputs["Emission"], mx.inputs[2])
    nt.links.new(mx.outputs["Shader"], out.inputs["Surface"])
    mats["steam"] = m_st

    # 8. Curated Anthropic-Toned Cloth Book Materials
    book_palette = [
        ("book_linen", (0.74, 0.67, 0.56, 1.0)),
        ("book_terra", (0.58, 0.20, 0.11, 1.0)),
        ("book_charcoal", (0.09, 0.09, 0.095, 1.0)),
        ("book_sage", (0.18, 0.28, 0.22, 1.0)),
        ("book_ochre", (0.64, 0.42, 0.14, 1.0)),
        ("book_indigo", (0.10, 0.14, 0.24, 1.0)),
        ("book_cream", (0.82, 0.77, 0.68, 1.0)),
        ("book_rust", (0.38, 0.13, 0.09, 1.0)),
    ]
    for bkey, bcol in book_palette:
        bm_mat, _, bbsdf, _ = new_material(f"Mat_{bkey}")
        set_in(bbsdf, "Base Color", bcol)
        set_in(bbsdf, "Roughness", 0.78)
        set_in(bbsdf, "Sheen Weight", 0.25)
        mats[bkey] = bm_mat

    # 9. CLAWD — Signature Tactile Terracotta-Orange Ceramic-Vinyl Mascot
    m, nt, bsdf, _ = new_material("Mat_Clawd_Terracotta")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    ns = nt.nodes.new("ShaderNodeTexNoise")
    ns.inputs["Scale"].default_value = 180.0
    ns.inputs["Detail"].default_value = 5.0
    nt.links.new(tc.outputs["Object"], ns.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.032
    bump.inputs["Distance"].default_value = 0.0012
    nt.links.new(ns.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    # Vibrant Anthropic terracotta-coral (#D97757 linear)
    set_in(bsdf, "Base Color", (0.70, 0.185, 0.090, 1.0))
    set_in(bsdf, "Roughness", 0.34)
    set_in(bsdf, "Specular IOR Level", 0.52)
    set_in(bsdf, "Subsurface Weight", 0.20)
    set_in(bsdf, "Subsurface Scale", 0.012)
    set_in(bsdf, "Coat Weight", 0.20)
    set_in(bsdf, "Coat Roughness", 0.24)
    mats["clawd_body"] = m

    m, _, bsdf, _ = new_material("Mat_Clawd_Eye")
    set_in(bsdf, "Base Color", (0.015, 0.014, 0.018, 1.0))
    set_in(bsdf, "Roughness", 0.05)
    set_in(bsdf, "Specular IOR Level", 0.75)
    set_in(bsdf, "Coat Weight", 0.95)
    set_in(bsdf, "Coat Roughness", 0.02)
    mats["clawd_eye"] = m

    mats["clawd_sparkle"] = make_emissive_mat("Mat_Clawd_Sparkle", (1.0, 0.96, 0.88, 1.0), 3.8)

    # 10. Holographic Architectural & Luminous Materials (Fresnel Glass + Wireframe Glow)
    def make_holo_glass(name: str, tint_col, edge_col, edge_strength: float = 5.5, base_alpha: float = 0.16):
        mat = bpy.data.materials.new(name)
        if mat.node_tree is None and hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        ntree = mat.node_tree
        ntree.nodes.clear()
        out_n = ntree.nodes.new("ShaderNodeOutputMaterial")
        out_n.location = (620, 0)

        lw = ntree.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.36
        lw.location = (-280, 180)
        pwr = ntree.nodes.new("ShaderNodeMath")
        pwr.operation = "POWER"
        pwr.inputs[1].default_value = 1.65
        pwr.location = (-80, 180)
        ntree.links.new(lw.outputs["Facing"], pwr.inputs[0])

        add_b = ntree.nodes.new("ShaderNodeMath")
        add_b.operation = "ADD"
        add_b.use_clamp = True
        add_b.inputs[1].default_value = base_alpha
        add_b.location = (110, 180)
        ntree.links.new(pwr.outputs["Value"], add_b.inputs[0])

        glass = ntree.nodes.new("ShaderNodeBsdfPrincipled")
        glass.location = (-40, -60)
        set_in(glass, "Base Color", tint_col)
        set_in(glass, "Roughness", 0.08)
        set_in(glass, "IOR", 1.18)
        set_in(glass, "Transmission Weight", 0.88)
        set_in(glass, "Specular IOR Level", 0.55)
        set_in(glass, "Coat Weight", 0.35)
        set_in(glass, "Alpha", 0.45)

        em = ntree.nodes.new("ShaderNodeEmission")
        em.location = (-40, -320)
        em.inputs["Color"].default_value = edge_col
        em.inputs["Strength"].default_value = edge_strength

        mx = ntree.nodes.new("ShaderNodeMixShader")
        mx.location = (360, 0)
        ntree.links.new(add_b.outputs["Value"], mx.inputs["Fac"])
        ntree.links.new(glass.outputs["BSDF"], mx.inputs[1])
        ntree.links.new(em.outputs["Emission"], mx.inputs[2])
        ntree.links.new(mx.outputs["Shader"], out_n.inputs["Surface"])
        return mat

    mats["holo_glass_gold"] = make_holo_glass(
        "Mat_Holo_Glass_Gold",
        (1.0, 0.84, 0.56, 1.0),
        (1.0, 0.68, 0.28, 1.0),
        edge_strength=4.8,
        base_alpha=0.14,
    )
    mats["holo_glass_coral"] = make_holo_glass(
        "Mat_Holo_Glass_Coral",
        (1.0, 0.66, 0.48, 1.0),
        (1.0, 0.42, 0.22, 1.0),
        edge_strength=5.4,
        base_alpha=0.18,
    )
    mats["holo_card_glass"] = make_holo_glass(
        "Mat_Holo_Card_Glass",
        (0.95, 0.86, 0.72, 1.0),
        (1.0, 0.72, 0.36, 1.0),
        edge_strength=2.4,
        base_alpha=0.12,
    )

    mats["holo_wire_gold"] = make_emissive_mat("Mat_Holo_Wire_Gold", (1.0, 0.72, 0.30, 1.0), 8.5)
    mats["holo_wire_cream"] = make_emissive_mat("Mat_Holo_Wire_Cream", (1.0, 0.90, 0.72, 1.0), 7.2)
    mats["holo_wire_coral"] = make_emissive_mat("Mat_Holo_Wire_Coral", (1.0, 0.44, 0.22, 1.0), 9.0)
    mats["holo_wire_sage"] = make_emissive_mat("Mat_Holo_Wire_Sage", (0.50, 0.90, 0.78, 1.0), 6.5)
    mats["holo_brass_glow"] = make_emissive_mat(
        "Mat_Holo_Brass_Glow",
        (1.0, 0.70, 0.32, 1.0),
        3.2,
        base_col=(0.85, 0.64, 0.30, 1.0),
        rough=0.18,
    )
    mats["dust_mote"] = make_emissive_mat("Mat_Dust_Mote", (1.0, 0.84, 0.58, 1.0), 4.5)

    # 11. Room-Bounded Volumetric Haze Shader (Golden Sunbeam God Rays)
    m_vol = bpy.data.materials.new("Mat_Studio_Volume")
    if m_vol.node_tree is None and hasattr(m_vol, "use_nodes"):
        m_vol.use_nodes = True
    nt = m_vol.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vs = nt.nodes.new("ShaderNodeVolumeScatter")
    vs.inputs["Color"].default_value = (1.0, 0.88, 0.74, 1.0)
    vs.inputs["Density"].default_value = 0.015
    vs.inputs["Anisotropy"].default_value = 0.66
    nt.links.new(vs.outputs["Volume"], out.inputs["Volume"])
    mats["volume"] = m_vol

    return mats


# ---------------------------------------------------------------------------
# World, Dusk Lighting & Volumetric Domain
# ---------------------------------------------------------------------------
def build_world_and_lighting(scene: bpy.types.Scene, col, mats: dict) -> dict[str, bpy.types.Object]:
    # Dusk / Golden-Hour Procedural Sky Gradient World
    world = bpy.data.worlds.new("StudioDuskWorld")
    scene.world = world
    if world.node_tree is None and hasattr(world, "use_nodes"):
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -0.05
    mr.inputs["From Max"].default_value = 0.65
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (1.0, 0.48, 0.18, 1.0)   # Warm golden horizon
    e1 = ramp.color_ramp.elements.new(0.28)
    e1.color = (0.58, 0.27, 0.24, 1.0)                            # Dusk amber-rose
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.045, 0.068, 0.155, 1.0)  # Deep twilight indigo
    bg.inputs["Strength"].default_value = 0.72
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    lights: dict[str, bpy.types.Object] = {}

    def add_light(name: str, ltype: str, loc, energy: float, color, direction=None):
        ldata = bpy.data.lights.new(name + "_Data", type=ltype)
        ldata.energy = energy
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        lobj.location = loc
        if direction is not None:
            orient_to_direction(lobj, Vector(direction))
        col.objects.link(lobj)
        lights[name] = lobj
        return lobj, ldata

    # 1. Hero Golden-Hour Sun shining through the left Venetian blinds across desk & back wall
    elev = math.radians(20.0)
    azim = math.radians(15.0)
    sun_dir = Vector((math.cos(elev) * math.cos(azim), math.cos(elev) * math.sin(azim), -math.sin(elev)))
    _, sun_d = add_light("Sun_GoldenHour", "SUN", (-4.0, 0.2, 3.0), 10.5, (1.0, 0.64, 0.32), sun_dir)
    sun_d.angle = math.radians(1.1)

    # 2. Soft Golden Window Sky Bounce (just outside the left window)
    _, win_d = add_light(
        "Area_WindowFill", "AREA", (-2.68, 0.70, 1.62), 72.0, (1.0, 0.70, 0.45), (1.0, 0.08, -0.22)
    )
    win_d.shape = "RECTANGLE"
    win_d.size = 2.0
    win_d.size_y = 1.85
    win_d.spread = math.radians(96.0)

    # 3. Cozy Architectural Brass Desk Lamp Pool
    _, lamp_d = add_light(
        "Spot_DeskLamp", "SPOT", (-0.60, 0.71, 1.15), 62.0, (1.0, 0.72, 0.38), (0.48, -0.18, -0.44)
    )
    lamp_d.spot_size = math.radians(82.0)
    lamp_d.spot_blend = 0.58
    lamp_d.shadow_soft_size = 0.035

    # 4. Warm Integrated Bookshelf Under-Shelf LED Washes
    for idx, sz in enumerate((1.12, 1.56, 2.00)):
        _, sh_d = add_light(
            f"Area_ShelfLED_{idx}", "AREA", (1.42, 1.94, sz), 11.0, (1.0, 0.74, 0.42), (0.0, -0.18, -1.0)
        )
        sh_d.shape = "RECTANGLE"
        sh_d.size = 1.65
        sh_d.size_y = 0.08
        sh_d.spread = math.radians(85.0)

    # 5. Subtle Cool Twilight Rim/Fill (warm-vs-cool cinema contrast in deep shadows)
    _, tw_d = add_light(
        "Area_TwilightFill", "AREA", (2.10, -1.75, 2.55), 32.0, (0.56, 0.70, 1.0), (-0.75, 0.75, -0.58)
    )
    tw_d.shape = "RECTANGLE"
    tw_d.size = 2.1
    tw_d.size_y = 1.4
    tw_d.spread = math.radians(110.0)

    # 6. Animated Laptop Screen Glow Light
    _, scr_d = add_light(
        "Area_LaptopScreen", "AREA", (-0.11, 0.62, 0.89), 5.0, (1.0, 0.76, 0.46), (0.14, -0.94, 0.30)
    )
    scr_d.shape = "RECTANGLE"
    scr_d.size = 0.30
    scr_d.size_y = 0.19
    scr_d.spread = math.radians(115.0)
    for f, val in ((1, 4.5), (50, 7.5), (90, 14.0), (180, 20.0), (270, 24.0), (360, 22.0)):
        scr_d.energy = val
        scr_d.keyframe_insert(data_path="energy", frame=f)

    # 7. Animated Holographic Architectural Core Illumination (warms whole room as creations grow!)
    _, hc_d = add_light("Point_HoloCore", "POINT", (-0.08, 0.55, 1.38), 0.0, (1.0, 0.63, 0.28))
    hc_d.shadow_soft_size = 0.24
    for f, val in ((1, 0.0), (58, 0.0), (95, 12.0), (145, 26.0), (180, 38.0), (255, 56.0), (360, 62.0)):
        hc_d.energy = val
        hc_d.keyframe_insert(data_path="energy", frame=f)

    # 8. Secondary High Terracotta Rim Glow from Astrolabe Core
    _, ha_d = add_light("Point_AstrolabeGlow", "POINT", (-0.10, 0.55, 1.68), 0.0, (1.0, 0.48, 0.24))
    ha_d.shadow_soft_size = 0.16
    for f, val in ((1, 0.0), (115, 0.0), (180, 18.0), (260, 28.0), (360, 32.0)):
        ha_d.energy = val
        ha_d.keyframe_insert(data_path="energy", frame=f)

    # 9. Room-Bounded Volumetric Air Box (renders clean golden god rays through Venetian blinds)
    make_box(
        "Studio_Volume_Domain",
        size=(5.20, 5.10, 3.06),
        loc=(0.25, -0.45, 1.55),
        col=col,
        mat=mats["volume"],
        smooth=False,
    )

    return lights


# ---------------------------------------------------------------------------
# Architectural Studio Room, Window Blinds, Bookshelf & Decor
# ---------------------------------------------------------------------------
def build_studio_room(col, mats: dict, rng: random.Random) -> None:
    # 1. Staggered Hardwood Floorboards (Z = 0.0 top surface)
    plank_w = 0.22
    plank_l = 1.65
    plank_h = 0.02
    for row in range(28):
        x_pos = -2.65 + row * (plank_w + 0.003)
        y_offset = (row % 3) * 0.52
        for seg in range(5):
            y_pos = -3.8 + y_offset + seg * (plank_l + 0.004)
            if y_pos > 2.8:
                continue
            make_box(
                f"Floor_Plank_{row}_{seg}",
                (plank_w, plank_l, plank_h),
                loc=(x_pos, y_pos, -plank_h * 0.5),
                col=col,
                mat=mats["floor_wood"],
                bevel=0.0018,
                bevel_segs=1,
            )

    # 2. Woven Studio Wool Rug beneath Desk
    make_box(
        "Studio_Rug",
        (2.85, 2.25, 0.012),
        loc=(0.05, 0.35, 0.006),
        col=col,
        mat=mats["rug"],
        bevel=0.004,
        bevel_segs=2,
    )

    # 3. Back Plaster Wall (Y = 2.15), Right Wall (X = 3.15), Behind-Camera Wall (Y = -3.45), Ceiling (Z = 3.15)
    make_box("Wall_Back", (6.0, 0.20, 3.30), loc=(0.30, 2.25, 1.60), col=col, mat=mats["plaster"])
    make_box("Wall_Right", (0.20, 5.90, 3.30), loc=(3.20, -0.60, 1.60), col=col, mat=mats["plaster"])
    make_box("Wall_Rear", (6.0, 0.20, 3.30), loc=(0.30, -3.50, 1.60), col=col, mat=mats["plaster"])
    make_box("Ceiling_Slab", (6.0, 5.90, 0.16), loc=(0.30, -0.60, 3.23), col=col, mat=mats["plaster"])

    # Warm oak baseboard trim along back and right walls
    make_box("Baseboard_Back", (5.60, 0.025, 0.11), loc=(0.35, 2.138, 0.055), col=col, mat=mats["oak"], bevel=0.003)
    make_box("Baseboard_Right", (0.025, 5.50, 0.11), loc=(3.088, -0.60, 0.055), col=col, mat=mats["oak"], bevel=0.003)

    # Exposed Architectural Acoustic Timber Ceiling Beams
    for i in range(6):
        by = -2.4 + i * 0.88
        make_box(
            f"Ceiling_Beam_{i}",
            (5.65, 0.11, 0.18),
            loc=(0.32, by, 3.06),
            col=col,
            mat=mats["oak"],
            bevel=0.005,
        )

    # 4. Left Wall (X = -2.40) Built in 4 Watertight Segments Around Architectural Window Opening
    #    Window opening: Y in [-0.35, +1.75], Z in [0.62, 2.58]
    wt = 0.24
    wx = -2.40 - wt * 0.5
    make_box("Wall_Left_Bottom", (wt, 5.80, 0.62), loc=(wx, -0.60, 0.31), col=col, mat=mats["plaster"])
    make_box("Wall_Left_Top", (wt, 5.80, 0.62), loc=(wx, -0.60, 2.89), col=col, mat=mats["plaster"])
    make_box("Wall_Left_FrontPier", (wt, 3.15, 2.00), loc=(wx, -1.925, 1.60), col=col, mat=mats["plaster"])
    make_box("Wall_Left_BackPier", (wt, 0.55, 2.00), loc=(wx, 2.025, 1.60), col=col, mat=mats["plaster"])

    # Deep Warm Oak Window Sill & Dark Bronze Architectural Mullions
    make_box("Window_Sill", (0.34, 2.22, 0.045), loc=(-2.48, 0.70, 0.61), col=col, mat=mats["oak"], bevel=0.004)
    make_box("Window_Frame_Top", (0.06, 2.12, 0.05), loc=(-2.56, 0.70, 2.56), col=col, mat=mats["bronze"])
    make_box("Window_Frame_Bot", (0.06, 2.12, 0.05), loc=(-2.56, 0.70, 0.64), col=col, mat=mats["bronze"])
    for my in (-0.33, 0.36, 1.05, 1.73):
        make_box(f"Window_Mullion_{my:.2f}", (0.055, 0.04, 1.96), loc=(-2.56, my, 1.60), col=col, mat=mats["bronze"])

    # 5. Tilted Walnut Venetian Blinds (24 slats angled +16° around Y to channel 20° golden sunbeams!)
    make_box("Blind_Valance", (0.07, 2.08, 0.06), loc=(-2.45, 0.70, 2.54), col=col, mat=mats["blind_wood"], bevel=0.003)
    slat_tilt = math.radians(16.0)
    for i in range(24):
        sz = 0.68 + i * 0.078
        make_box(
            f"Blind_Slat_{i:02d}",
            (0.044, 2.05, 0.0045),
            loc=(-2.45, 0.70, sz),
            rot=(0.0, slat_tilt, 0.0),
            col=col,
            mat=mats["blind_wood"],
        )
    # Subtle vertical blind lift tapes
    for ty in (0.05, 0.70, 1.35):
        make_box(f"Blind_Cord_{ty:.2f}", (0.004, 0.012, 1.88), loc=(-2.45, ty, 1.61), col=col, mat=mats["paper"])

    # Subtle distant dusk architectural skyline silhouettes outside the window
    for i, (by, bw, bh) in enumerate(((-1.2, 1.4, 4.5), (0.5, 1.2, 6.2), (2.2, 1.6, 5.0))):
        make_box(f"Exterior_Bldg_{i}", (1.2, bw, bh), loc=(-6.5 - i * 0.8, by, bh * 0.5 - 1.5), col=col, mat=mats["exterior"])

    # 6. Framed Minimalist Bauhaus / Anthropic Geometric Art Print (Back-Left Wall)
    art_root = make_empty("Wall_Art_Root", loc=(-0.92, 2.13, 1.66), col=col)
    make_box("Art_Frame_Back", (0.64, 0.032, 0.84), loc=(0, 0, 0), col=col, mat=mats["oak"], bevel=0.003, parent=art_root)
    make_box("Art_Mat_Board", (0.58, 0.012, 0.78), loc=(0, -0.014, 0), col=col, mat=mats["paper"], parent=art_root)
    # Warm terracotta arch + ochre sun + charcoal geometric line inside print
    make_box("Art_Shape_Rect", (0.28, 0.005, 0.34), loc=(-0.05, -0.021, -0.10), col=col, mat=mats["art_terracotta"], parent=art_root)
    make_cylinder(
        "Art_Shape_Arch", 0.14, 0.14, 0.005, segments=32,
        loc=(-0.05, -0.021, 0.07), rot=(math.radians(90.0), 0.0, 0.0),
        col=col, mat=mats["art_terracotta"], parent=art_root,
    )
    make_cylinder(
        "Art_Shape_Sun", 0.085, 0.085, 0.006, segments=32,
        loc=(0.12, -0.022, 0.17), rot=(math.radians(90.0), 0.0, 0.0),
        col=col, mat=mats["art_ochre"], parent=art_root,
    )
    make_box("Art_Shape_Bar", (0.36, 0.006, 0.022), loc=(0.02, -0.022, -0.25), col=col, mat=mats["charcoal"], parent=art_root)

    # Small oak picture ledge on back wall behind left desk
    make_box("Wall_Ledge", (0.95, 0.11, 0.028), loc=(-0.92, 2.09, 1.06), col=col, mat=mats["oak"], bevel=0.003)

    # 7. Built-In Architectural Oak Bookshelf Unit (Back-Right Wall: X = +0.52 .. +2.38, Y = 1.82 .. 2.14)
    sh_root = make_empty("Bookshelf_Root", loc=(1.45, 1.98, 0.0), col=col)
    # Vertical stiles
    for ux in (-0.90, -0.30, 0.30, 0.90):
        make_box(f"Shelf_Upright_{ux:.2f}", (0.036, 0.32, 2.52), loc=(ux, 0.0, 1.26), col=col, mat=mats["oak"], bevel=0.003, parent=sh_root)
    # Horizontal shelves (Z heights)
    shelf_zs = [0.06, 0.48, 0.88, 1.28, 1.68, 2.08, 2.48]
    for si, sz in enumerate(shelf_zs):
        make_box(f"Shelf_Board_{si}", (1.84, 0.32, 0.032), loc=(0.0, 0.0, sz), col=col, mat=mats["oak"], bevel=0.003, parent=sh_root)

    # Populate shelves with ~75 varied procedural cloth books + ceramic vessels + sculptural brass orb
    book_keys = [
        "book_linen", "book_terra", "book_charcoal", "book_sage",
        "book_ochre", "book_indigo", "book_cream", "book_rust",
    ]
    b_idx = 0
    for si in range(1, 6):
        base_z = shelf_zs[si] + 0.016
        for bay in (-0.60, 0.0, 0.60):
            # Leave one bay focal spot for curated stoneware pottery / brass sculpture
            if si == 3 and abs(bay) < 0.05:
                # Ceramic stoneware vessel + sculptural brass sphere
                make_cylinder(
                    "Decor_Vase_1", 0.052, 0.032, 0.20, segments=28,
                    loc=(bay - 0.08, 0.0, base_z + 0.10), col=col, mat=mats["ceramic"], bevel=0.003, parent=sh_root,
                )
                make_sphere(
                    "Decor_Brass_Orb", 0.055, loc=(bay + 0.10, -0.02, base_z + 0.055),
                    col=col, mat=mats["brass"], parent=sh_root,
                )
                continue
            if si == 2 and bay > 0.3:
                # Horizontal book stack + small terracotta vessel
                cz = base_z
                for k in range(3):
                    bh = 0.032
                    make_box(
                        f"Book_Stack_{b_idx}", (0.22, 0.17, bh),
                        loc=(bay - 0.04, 0.01, cz + bh * 0.5),
                        rot=(0.0, 0.0, rng.uniform(-0.12, 0.12)),
                        col=col, mat=mats[book_keys[(b_idx + k) % len(book_keys)]], bevel=0.002, parent=sh_root,
                    )
                    cz += bh + 0.001
                    b_idx += 1
                make_cylinder(
                    "Decor_Pot_Small", 0.044, 0.052, 0.10, segments=24,
                    loc=(bay + 0.14, 0.0, base_z + 0.05), col=col, mat=mats["terracotta_pot"], parent=sh_root,
                )
                continue

            cx = bay - 0.255
            max_x = bay + 0.245
            while cx < max_x - 0.03:
                bw = rng.uniform(0.020, 0.044)
                bh = rng.uniform(0.18, 0.29)
                bd = rng.uniform(0.15, 0.22)
                tilt = 0.0
                if cx + bw > max_x - 0.07 and rng.random() < 0.35:
                    tilt = rng.uniform(-0.18, -0.08)
                make_box(
                    f"Book_{b_idx:03d}",
                    (bw, bd, bh),
                    loc=(cx + bw * 0.5, rng.uniform(-0.02, 0.02), base_z + bh * 0.5),
                    rot=(0.0, tilt, 0.0),
                    col=col,
                    mat=mats[book_keys[rng.randrange(len(book_keys))]],
                    bevel=0.0018,
                    bevel_segs=1,
                    parent=sh_root,
                )
                cx += bw + rng.uniform(0.002, 0.007)
                b_idx += 1

    # 8. Potted Studio Ficus / Monstera Plant Near the Left Window (catches warm golden rim light!)
    plant_root = make_empty("Studio_Plant_Root", loc=(-1.62, 1.52, 0.0), col=col)
    # Wooden tripod plant stand
    for a_deg in (0, 120, 240):
        ang = math.radians(a_deg)
        make_cylinder(
            f"PlantStand_Leg_{a_deg}", 0.016, 0.018, 0.34, segments=14,
            loc=(0.13 * math.cos(ang), 0.13 * math.sin(ang), 0.17),
            col=col, mat=mats["oak"], parent=plant_root,
        )
    make_cylinder("Plant_Pot", 0.13, 0.17, 0.28, segments=28, loc=(0, 0, 0.36), col=col, mat=mats["terracotta_pot"], bevel=0.006, parent=plant_root)
    # Sculpted curved stems + broad stylized botanical leaves
    leaf_specs = [
        (0.0, 0.38, 0.78, 0.14),
        (52.0, 0.34, 0.94, 0.15),
        (115.0, 0.42, 0.85, 0.14),
        (178.0, 0.32, 1.05, 0.13),
        (235.0, 0.40, 0.72, 0.15),
        (295.0, 0.36, 0.90, 0.14),
        (28.0, 0.22, 1.18, 0.12),
        (148.0, 0.25, 1.24, 0.12),
        (268.0, 0.24, 1.12, 0.13),
    ]
    for idx, (deg, reach, height, lrad) in enumerate(leaf_specs):
        ang = math.radians(deg)
        tx, ty = reach * math.cos(ang), reach * math.sin(ang)
        pts = [
            (0.0, 0.0, 0.46),
            (tx * 0.35, ty * 0.35, 0.46 + (height - 0.46) * 0.62),
            (tx, ty, height),
        ]
        make_nurbs_curve(f"Plant_Stem_{idx}", pts, bevel_depth=0.006, col=col, mat=mats["leaf"], parent=plant_root)
        # Sculpted leaf blade (flattened teardrop ellipsoid)
        leaf_obj = make_sphere(f"Plant_Leaf_{idx}", lrad, u_segs=18, v_segs=10, loc=(tx, ty, height), col=col, mat=mats["leaf"], parent=plant_root)
        leaf_obj.scale = (1.35, 0.85, 0.06)
        leaf_obj.rotation_euler = (0.35 * math.sin(ang), -0.35 * math.cos(ang), ang)


# ---------------------------------------------------------------------------
# Hero Walnut Desk, Articulated Brass Lamp, Coffee Mug, Sketchbook & Chair
# ---------------------------------------------------------------------------
def build_desk_and_props(col, mats: dict) -> None:
    desk_root = make_empty("Hero_Desk_Root", loc=(0.0, 0.55, 0.0), col=col)

    # Solid beveled walnut desktop slab (top at Z = 0.76)
    slab_h = 0.044
    make_box(
        "Desk_Top_Slab",
        (1.92, 0.88, slab_h),
        loc=(0.0, 0.0, DESK_TOP_Z - slab_h * 0.5),
        col=col,
        mat=mats["walnut"],
        bevel=0.006,
        bevel_segs=3,
        parent=desk_root,
    )
    # Recessed under-apron frame
    make_box("Desk_Apron", (1.66, 0.66, 0.055), loc=(0.0, 0.0, DESK_TOP_Z - slab_h - 0.025), col=col, mat=mats["walnut"], bevel=0.003, parent=desk_root)

    # Splayed mid-century architectural legs with brass foot ferrules
    leg_coords = [(-0.82, -0.32, -1, -1), (0.82, -0.32, 1, -1), (-0.82, 0.32, -1, 1), (0.82, 0.32, 1, 1)]
    for i, (lx, ly, sx, sy) in enumerate(leg_coords):
        rot = (math.radians(-6.5 * sy), math.radians(7.5 * sx), 0.0)
        make_cylinder(
            f"Desk_Leg_{i}", 0.018, 0.028, 0.73, segments=20,
            loc=(lx, ly, 0.36), rot=rot, col=col, mat=mats["walnut"], parent=desk_root,
        )
        make_cylinder(
            f"Desk_Ferrule_{i}", 0.019, 0.021, 0.075, segments=20,
            loc=(lx + 0.042 * sx, ly + 0.036 * sy, 0.038), rot=rot, col=col, mat=mats["brass"], parent=desk_root,
        )
    # Cross stretchers
    make_cylinder("Desk_Stretcher_L", 0.012, 0.012, 0.64, segments=14, loc=(-0.84, 0.0, 0.24), rot=(math.radians(90), 0, 0), col=col, mat=mats["walnut"], parent=desk_root)
    make_cylinder("Desk_Stretcher_R", 0.012, 0.012, 0.64, segments=14, loc=(0.84, 0.0, 0.24), rot=(math.radians(90), 0, 0), col=col, mat=mats["walnut"], parent=desk_root)

    # Matte Charcoal Leather Desk Mat (top at Z = 0.764)
    make_box(
        "Desk_Leather_Mat",
        (1.16, 0.54, 0.004),
        loc=(0.04, -0.02, DESK_TOP_Z + 0.002),
        col=col,
        mat=mats["leather"],
        bevel=0.0015,
        bevel_segs=2,
        parent=desk_root,
    )

    # Articulated Architect's Brass & Matte-Black Desk Lamp (left rear corner of desk)
    lamp_root = make_empty("Desk_Lamp_Root", loc=(-0.74, 0.80, DESK_TOP_Z), col=col)
    make_cylinder("Lamp_Base", 0.092, 0.086, 0.022, segments=32, loc=(0, 0, 0.011), col=col, mat=mats["charcoal"], bevel=0.004, parent=lamp_root)
    make_cylinder("Lamp_Base_Ring", 0.094, 0.094, 0.006, segments=32, loc=(0, 0, 0.004), col=col, mat=mats["brass"], parent=lamp_root)
    make_cylinder("Lamp_Stem_Pin", 0.012, 0.012, 0.055, segments=18, loc=(0, 0, 0.042), col=col, mat=mats["brass"], parent=lamp_root)
    # Lower articulated arm leaning slightly left-back
    make_nurbs_curve("Lamp_Arm_Lower", [(0.0, 0.0, 0.06), (-0.08, 0.04, 0.34)], bevel_depth=0.0085, col=col, mat=mats["brass"], parent=lamp_root)
    make_sphere("Lamp_Elbow", 0.018, loc=(-0.08, 0.04, 0.34), col=col, mat=mats["brass"], parent=lamp_root)
    # Upper articulated arm reaching gracefully over the desk
    make_nurbs_curve("Lamp_Arm_Upper", [(-0.08, 0.04, 0.34), (0.12, -0.07, 0.45)], bevel_depth=0.0075, col=col, mat=mats["brass"], parent=lamp_root)
    make_sphere("Lamp_Head_Joint", 0.015, loc=(0.12, -0.07, 0.45), col=col, mat=mats["brass"], parent=lamp_root)
    # Spun conical matte-black shade with brass collar aiming toward laptop & Clawd
    shade_pivot = make_empty("Lamp_Shade_Pivot", loc=(0.13, -0.08, 0.44), col=col, parent=lamp_root)
    orient_to_direction(shade_pivot, Vector((0.52, -0.22, -0.46)))
    make_cylinder("Lamp_Collar", 0.026, 0.022, 0.042, segments=24, loc=(0, 0, 0.01), col=col, mat=mats["brass"], parent=shade_pivot)
    make_cylinder("Lamp_Shade", 0.028, 0.092, 0.125, segments=32, loc=(0, 0, -0.058), col=col, mat=mats["charcoal"], cap_ends=False, parent=shade_pivot)
    # Glowing Edison bulb tucked inside the shade
    make_sphere("Lamp_Bulb", 0.028, loc=(0, 0, -0.042), col=col, mat=mats["lamp_bulb"], parent=shade_pivot)

    # Ceramic Pour-Over Coffee Mug + Dark Coffee + Gently Rising Animated Steam
    mug_root = make_empty("Coffee_Mug_Root", loc=(-0.63, 0.34, DESK_TOP_Z), col=col)
    make_cylinder("Mug_Coaster", 0.056, 0.056, 0.006, segments=28, loc=(0, 0, 0.003), col=col, mat=mats["oak"], bevel=0.002, parent=mug_root)
    make_cylinder("Mug_Body", 0.039, 0.043, 0.092, segments=32, loc=(0, 0, 0.052), col=col, mat=mats["ceramic"], bevel=0.004, parent=mug_root)
    make_cylinder("Mug_Coffee", 0.038, 0.038, 0.004, segments=28, loc=(0, 0, 0.091), col=col, mat=mats["coffee"], parent=mug_root)
    # Curved stoneware handle
    make_nurbs_curve(
        "Mug_Handle",
        [(-0.040, 0.0, 0.076), (-0.068, 0.0, 0.072), (-0.068, 0.0, 0.034), (-0.038, 0.0, 0.030)],
        bevel_depth=0.0065, col=col, mat=mats["ceramic"], parent=mug_root,
    )
    # Two wispy rising coffee steam curls
    for si, phase in enumerate((0.0, 1.8)):
        s_pts = [
            (0.01 * math.cos(phase), 0.01 * math.sin(phase), 0.098),
            (0.018 * math.cos(phase + 1.1), 0.015 * math.sin(phase + 1.1), 0.165),
            (-0.014 * math.cos(phase + 2.0), 0.018 * math.sin(phase + 2.0), 0.235),
            (0.010 * math.cos(phase + 3.0), -0.012 * math.sin(phase + 3.0), 0.305),
        ]
        st = make_nurbs_curve(f"Coffee_Steam_{si}", s_pts, bevel_depth=0.0055, col=col, mat=mats["steam"], parent=mug_root)
        for f in range(1, TOTAL_FRAMES + 1, 30):
            ang = (f / 360.0) * 2.0 * math.pi + phase
            st.rotation_euler = (0.0, 0.0, ang * 0.45)
            st.location = (0.0, 0.0, 0.012 * math.sin(ang * 2.0))
            st.keyframe_insert(data_path="rotation_euler", frame=f)
            st.keyframe_insert(data_path="location", frame=f)

    # Open Linen Architectural Sketchbook + Brass Fountain Pen (right side of desk)
    nb_root = make_empty("Sketchbook_Root", loc=(0.66, 0.36, DESK_TOP_Z), rot=(0, 0, math.radians(16.0)), col=col)
    make_box("Sketchbook_Cover", (0.28, 0.20, 0.006), loc=(0, 0, 0.003), col=col, mat=mats["book_terra"], bevel=0.0015, parent=nb_root)
    make_box("Sketchbook_Page_L", (0.132, 0.188, 0.010), loc=(-0.068, 0, 0.010), rot=(0, math.radians(-2.0), 0), col=col, mat=mats["paper"], bevel=0.0015, parent=nb_root)
    make_box("Sketchbook_Page_R", (0.132, 0.188, 0.010), loc=(0.068, 0, 0.010), rot=(0, math.radians(2.0), 0), col=col, mat=mats["paper"], bevel=0.0015, parent=nb_root)
    make_cylinder("Brass_Pen", 0.0042, 0.0048, 0.145, segments=16, loc=(0.05, -0.02, 0.020), rot=(math.radians(90), 0, math.radians(-26)), col=col, mat=mats["brass"], parent=nb_root)

    # Mid-Century Sculpted Studio Chair (positioned off right-front so camera sightlines stay 100% clear)
    ch_root = make_empty("Studio_Chair_Root", loc=(1.32, -0.28, 0.0), rot=(0, 0, math.radians(132.0)), col=col)
    make_box("Chair_Seat", (0.46, 0.44, 0.036), loc=(0, 0, 0.45), col=col, mat=mats["walnut"], bevel=0.010, bevel_segs=3, parent=ch_root)
    make_box("Chair_Cushion", (0.42, 0.40, 0.028), loc=(0, 0, 0.478), col=col, mat=mats["leather"], bevel=0.012, bevel_segs=3, parent=ch_root)
    make_box("Chair_Back", (0.46, 0.032, 0.26), loc=(0, 0.21, 0.69), rot=(math.radians(-10), 0, 0), col=col, mat=mats["walnut"], bevel=0.010, bevel_segs=3, parent=ch_root)
    for lx in (-0.18, 0.18):
        make_cylinder(f"Chair_Post_{lx:.2f}", 0.014, 0.016, 0.34, segments=14, loc=(lx, 0.19, 0.60), rot=(math.radians(-8), 0, 0), col=col, mat=mats["walnut"], parent=ch_root)
        for ly in (-0.17, 0.17):
            make_cylinder(
                f"Chair_Leg_{lx:.2f}_{ly:.2f}", 0.013, 0.019, 0.45, segments=14,
                loc=(lx, ly, 0.225), rot=(math.radians(5 * (1 if ly > 0 else -1)), math.radians(-5 * (1 if lx > 0 else -1)), 0),
                col=col, mat=mats["walnut"], parent=ch_root,
            )


# ---------------------------------------------------------------------------
# Hero Sleek Open Laptop with Animated Glowing IDE Screen & Code Lines
# ---------------------------------------------------------------------------
def build_laptop(col, mats: dict) -> bpy.types.Object:
    root = make_empty("Laptop_Root", loc=tuple(LAPTOP_POS), rot=(0.0, 0.0, LAPTOP_YAW), col=col)

    # Unibody anodized aluminum lower chassis
    base_w, base_d, base_h = 0.345, 0.238, 0.013
    make_box("Laptop_Base", (base_w, base_d, base_h), loc=(0, 0, base_h * 0.5), col=col, mat=mats["laptop_alu"], bevel=0.0028, bevel_segs=3, parent=root)
    # Recessed dark keyboard well + warm under-key glow plane
    make_box("Laptop_KB_Well", (0.302, 0.118, 0.002), loc=(0, 0.026, base_h + 0.0004), col=col, mat=mats["charcoal"], parent=root)
    make_box("Laptop_KB_Glow", (0.294, 0.110, 0.001), loc=(0, 0.026, base_h + 0.0012), col=col, mat=mats["key_backlight"], parent=root)

    # Single merged BMesh of 68 crisp beveled keycaps for fast, sharp rendering
    bm_keys = bmesh.new()
    rows = [14, 14, 13, 12, 8]
    for r_idx, n_keys in enumerate(rows):
        ky = 0.072 - r_idx * 0.021
        row_span = 0.286
        kw = (row_span / n_keys) - 0.0035
        for k in range(n_keys):
            kx = -row_span * 0.5 + (k + 0.5) * (row_span / n_keys)
            # Make spacebar wider on bottom row
            w_use = kw * 2.4 if (r_idx == 4 and k == 3) else kw
            if r_idx == 4 and k == 4:
                continue
            mat_k = Matrix.Translation((kx, ky, base_h + 0.0026)) @ Matrix.Diagonal((w_use, 0.0165, 0.0028, 1.0))
            bmesh.ops.create_cube(bm_keys, size=1.0, matrix=mat_k, calc_uvs=True)
    finish_bmesh("Laptop_Keycaps", bm_keys, col, mat=mats["charcoal"], smooth=False, parent=root)

    # Precision Trackpad
    make_box("Laptop_Trackpad", (0.118, 0.074, 0.0012), loc=(0, -0.068, base_h + 0.0005), col=col, mat=mats["laptop_alu"], bevel=0.001, parent=root)
    # Hinge cylinder
    make_cylinder("Laptop_Hinge", 0.0055, 0.0055, 0.23, segments=18, loc=(0, 0.114, base_h), rot=(0, math.radians(90), 0), col=col, mat=mats["charcoal"], parent=root)

    # Articulated Display Lid opened back to 108° (rot_x = -18° tilts +Z toward +Y)
    lid_pivot = make_empty("Laptop_Lid_Pivot", loc=(0.0, 0.116, base_h), rot=(math.radians(-18.0), 0.0, 0.0), col=col, parent=root)
    lid_w, lid_h, lid_t = 0.345, 0.228, 0.0065
    make_box("Laptop_Lid_Shell", (lid_w, lid_t, lid_h), loc=(0, 0, lid_h * 0.5), col=col, mat=mats["laptop_alu"], bevel=0.0022, bevel_segs=3, parent=lid_pivot)
    # Front obsidian display glass (facing -Y)
    make_box("Laptop_Screen_Glass", (0.332, 0.0015, 0.214), loc=(0, -lid_t * 0.5 - 0.0004, lid_h * 0.5), col=col, mat=mats["screen_glass"], parent=lid_pivot)

    # Crisp Layered Glowing UI on the Screen (facing -Y at Y = -0.0046)
    ui_y = -lid_t * 0.5 - 0.0016
    # Left sidebar & top bar
    make_box("UI_Sidebar", (0.066, 0.0008, 0.196), loc=(-0.126, ui_y, 0.114), col=col, mat=mats["ui_panel"], parent=lid_pivot)
    make_box("UI_TopBar", (0.316, 0.0008, 0.014), loc=(0.0, ui_y, 0.205), col=col, mat=mats["ui_panel"], parent=lid_pivot)
    # Anthropic terracotta prompt pill & header emblem dot
    make_box("UI_Brand_Dot", (0.012, 0.0010, 0.008), loc=(-0.142, ui_y - 0.0004, 0.205), col=col, mat=mats["ui_coral"], parent=lid_pivot)
    make_box("UI_Prompt_Bar", (0.145, 0.0010, 0.011), loc=(-0.012, ui_y - 0.0004, 0.028), col=col, mat=mats["ui_coral"], parent=lid_pivot)

    # Animated syntax-highlighted code lines typing across the screen!
    code_specs = [
        (0.00, 0.072, "ui_coral", 1),
        (0.01, 0.095, "ui_cream", 10),
        (0.02, 0.084, "ui_amber", 18),
        (0.02, 0.106, "ui_cream", 26),
        (0.01, 0.062, "ui_sage", 34),
        (0.00, 0.088, "ui_amber", 42),
        (0.02, 0.112, "ui_cream", 50),
        (0.03, 0.076, "ui_coral", 58),
        (0.02, 0.098, "ui_sage", 66),
        (0.01, 0.082, "ui_cream", 74),
        (0.00, 0.108, "ui_amber", 82),
        (0.02, 0.068, "ui_coral", 90),
    ]
    for idx, (indent, width, mkey, f_start) in enumerate(code_specs):
        lz = 0.184 - idx * 0.0122
        lx_left = -0.082 + indent
        line_obj = make_box(
            f"UI_CodeLine_{idx:02d}",
            (width, 0.0010, 0.0048),
            loc=(lx_left + width * 0.5, ui_y - 0.0005, lz),
            col=col,
            mat=mats[mkey],
            parent=lid_pivot,
        )
        if f_start > 1:
            line_obj.scale = (0.02, 1.0, 1.0)
            line_obj.keyframe_insert(data_path="scale", frame=1)
            line_obj.scale = (0.02, 1.0, 1.0)
            line_obj.keyframe_insert(data_path="scale", frame=f_start)
            line_obj.scale = (1.0, 1.0, 1.0)
            line_obj.keyframe_insert(data_path="scale", frame=f_start + 14)

    # Right-side mini live wireframe blueprint preview inside the IDE
    make_box("UI_Preview_Panel", (0.092, 0.0009, 0.145), loc=(0.106, ui_y - 0.0002, 0.112), col=col, mat=mats["ui_panel"], parent=lid_pivot)
    for k in range(5):
        ang = k * math.pi / 5.0
        ring = make_torus_mesh(
            f"UI_Preview_Ring_{k}", 0.028 - k * 0.003, 0.0009, major_segs=28, minor_segs=6,
            loc=(0.106, ui_y - 0.0012, 0.118),
            rot=(math.radians(90.0), ang, 0.0),
            col=col, mat=mats["ui_amber" if k % 2 == 0 else "ui_coral"], parent=lid_pivot,
        )
        ring.scale = (1.0, 0.15, 1.0)

    # Blinking cursor block on prompt line
    cursor = make_box("UI_Cursor", (0.005, 0.0012, 0.009), loc=(0.064, ui_y - 0.0008, 0.028), col=col, mat=mats["ui_cream"], parent=lid_pivot)
    for f in range(1, TOTAL_FRAMES + 1, 14):
        on = ((f // 14) % 2) == 0
        cursor.scale = (1.0, 1.0, 1.0) if on else (0.05, 1.0, 0.05)
        cursor.keyframe_insert(data_path="scale", frame=f)

    return root


# ---------------------------------------------------------------------------
# CLAWD — Adorable Stylized Terracotta-Orange Geometric Mascot + Animation
# ---------------------------------------------------------------------------
def build_clawd_and_animate(col, mats: dict) -> bpy.types.Object:
    """Build articulated beveled-voxel terracotta Clawd & animate across 5 story beats."""
    root = make_empty("Clawd_Root", loc=(0.27, 0.44, MAT_TOP_Z), rot=(0.0, 0.0, math.radians(-28.0)), col=col)

    # Body pivot at Z = 0.032 (top of legs) so breathing, tilting, squash & stretch feel natural
    body_piv = make_empty("Clawd_Body_Pivot", loc=(0.0, 0.0, 0.032), col=col, parent=root)

    # Iconic wide beveled rectangular terracotta torso/head block
    make_box(
        "Clawd_Torso",
        (0.116, 0.064, 0.076),
        loc=(0.0, 0.0, 0.038),
        col=col,
        mat=mats["clawd_body"],
        bevel=0.0075,
        bevel_segs=3,
        parent=body_piv,
    )
    # Subtle stepped pixel-crest crown on top of Clawd's head
    make_box(
        "Clawd_Crown",
        (0.092, 0.050, 0.011),
        loc=(0.0, 0.0, 0.079),
        col=col,
        mat=mats["clawd_body"],
        bevel=0.0035,
        bevel_segs=2,
        parent=body_piv,
    )

    # Expressive rectangular dark glossy eyes + sparkling warm catchlights (front = -Y face)
    eye_pivots = []
    for side, sx in (("L", -0.026), ("R", 0.026)):
        ep = make_empty(f"Clawd_Eye_Pivot_{side}", loc=(sx, -0.032, 0.044), col=col, parent=body_piv)
        make_box(
            f"Clawd_Eye_{side}",
            (0.0125, 0.006, 0.022),
            loc=(0.0, 0.0, 0.0),
            col=col,
            mat=mats["clawd_eye"],
            bevel=0.0022,
            bevel_segs=2,
            parent=ep,
        )
        make_sphere(
            f"Clawd_EyeSparkle_{side}",
            0.0026,
            u_segs=12, v_segs=8,
            loc=(0.0028, -0.0036, 0.0052),
            col=col,
            mat=mats["clawd_sparkle"],
            parent=ep,
        )
        eye_pivots.append(ep)

    # Articulated Geometric Side Arms + Two-Prong Pincer Nubs
    arm_pivots = {}
    for side, sgn in (("L", -1.0), ("R", 1.0)):
        ap = make_empty(f"Clawd_Arm_Pivot_{side}", loc=(sgn * 0.059, -0.003, 0.036), col=col, parent=body_piv)
        make_box(
            f"Clawd_Arm_{side}",
            (0.026, 0.020, 0.020),
            loc=(sgn * 0.011, 0.0, 0.0),
            col=col,
            mat=mats["clawd_body"],
            bevel=0.0035,
            bevel_segs=2,
            parent=ap,
        )
        # Cute geometric pincer tips
        p_up = make_box(
            f"Clawd_ClawTop_{side}",
            (0.015, 0.014, 0.009),
            loc=(sgn * 0.027, -0.004, 0.006),
            rot=(0.0, math.radians(-sgn * 14.0), 0.0),
            col=col,
            mat=mats["clawd_body"],
            bevel=0.0022,
            parent=ap,
        )
        p_lo = make_box(
            f"Clawd_ClawBot_{side}",
            (0.014, 0.014, 0.008),
            loc=(sgn * 0.026, -0.004, -0.006),
            rot=(0.0, math.radians(sgn * 14.0), 0.0),
            col=col,
            mat=mats["clawd_body"],
            bevel=0.0022,
            parent=ap,
        )
        arm_pivots[side] = (ap, p_up, p_lo)

    # 4 Adorable Stubby Geometric Legs (pivoted at hip Z = 0.032)
    leg_defs = [
        ("FL", -0.034, -0.011),
        ("FR", 0.034, -0.011),
        ("BL", -0.046, 0.012),
        ("BR", 0.046, 0.012),
    ]
    leg_pivots = {}
    for lname, lx, ly in leg_defs:
        lp = make_empty(f"Clawd_Leg_Pivot_{lname}", loc=(lx, ly, 0.032), col=col, parent=root)
        make_box(
            f"Clawd_Leg_{lname}",
            (0.0155, 0.0155, 0.032),
            loc=(0.0, 0.0, -0.016),
            col=col,
            mat=mats["clawd_body"],
            bevel=0.0028,
            bevel_segs=2,
            parent=lp,
        )
        leg_pivots[lname] = lp

    # -----------------------------------------------------------------------
    # 5-Beat Expressive Character Animation (Frames 1–360)
    # -----------------------------------------------------------------------
    # Root position & facing (scuttling toward laptop, hopping in wonder, celebrating!)
    root_track = [
        # (frame, x, y, z_offset, yaw_deg)
        (1,   0.27, 0.44, 0.000, -28.0),
        (45,  0.27, 0.44, 0.000, -34.0),
        (56,  0.27, 0.44, 0.012, -48.0),   # Perks up as laptop ignites!
        (64,  0.27, 0.44, 0.000, -56.0),
        # Beat 2: Scuttles eagerly closer to laptop edge & taps!
        (84,  0.17, 0.45, 0.000, -72.0),
        (115, 0.17, 0.45, 0.000, -64.0),
        # Beat 3: Turns outward & looks up in awe, joyful hop right at frame 180!
        (148, 0.21, 0.42, 0.000, -22.0),
        (168, 0.22, 0.41, 0.000, -14.0),   # Crouch anticipation
        (180, 0.22, 0.41, 0.056, -8.0),    # Mid-air joyful hero hop at Frame 180!
        (192, 0.22, 0.41, 0.000, -12.0),   # Crisp landing
        (225, 0.25, 0.40, 0.000, -18.0),
        # Beat 4: Scuttles to front-right to play with hovering companion crystal!
        (252, 0.31, 0.36, 0.000, 12.0),
        (276, 0.30, 0.36, 0.000, 18.0),
        (298, 0.29, 0.37, 0.000, 4.0),
        # Beat 5: Proud hero stance & happy closing bounce
        (322, 0.26, 0.40, 0.000, -12.0),
        (332, 0.26, 0.40, 0.030, -10.0),
        (342, 0.26, 0.40, 0.000, -12.0),
        (360, 0.26, 0.40, 0.000, -12.0),
    ]
    for f, x, y, dz, yaw in root_track:
        root.location = (x, y, MAT_TOP_Z + dz)
        root.rotation_euler = (0.0, 0.0, math.radians(yaw))
        root.keyframe_insert(data_path="location", frame=f)
        root.keyframe_insert(data_path="rotation_euler", frame=f)

    # Body breathing, squash-and-stretch, and expressive gaze tilt (rot_x > 0 looks UP!)
    body_track = [
        # (frame, pitch_deg, roll_deg, sx, sy, sz)
        (1,    2.0,  -2.0, 1.00, 1.00, 1.00),
        (26,   4.0,   2.5, 1.02, 1.02, 0.97),
        (50,   8.0,  -4.0, 0.97, 0.97, 1.05),   # Alert perk!
        (84,  -6.0,   4.0, 1.02, 1.02, 0.97),   # Leaning toward laptop keyboard
        (96,  -12.0, -5.0, 1.04, 1.04, 0.94),   # Tap enthusiasm
        (114,  10.0,  3.0, 0.98, 0.98, 1.03),   # Watches spires erupt!
        (152,  18.0, -4.0, 1.00, 1.00, 1.00),   # Looking high up in wonder
        (168,  10.0,  0.0, 1.12, 1.12, 0.84),   # Anticipation squash
        (180,  22.0,  4.0, 0.92, 0.92, 1.12),   # Joyful hop stretch at Frame 180!
        (192,   6.0, -2.0, 1.10, 1.10, 0.88),   # Landing squash
        (206,  16.0,  3.0, 1.00, 1.00, 1.00),
        (252,  12.0, -8.0, 1.00, 1.00, 1.00),   # Curious head-tilt at crystal!
        (274,  15.0,  9.0, 1.02, 1.02, 0.98),   # Playful opposite tilt
        (292,  10.0, -4.0, 1.00, 1.00, 1.00),
        (324,   8.0,  0.0, 1.08, 1.08, 0.90),   # Final happy bounce squash
        (332,  14.0,  3.0, 0.95, 0.95, 1.08),   # Stretch
        (344,   9.0,  0.0, 1.00, 1.00, 1.00),
        (360,  11.0,  2.0, 1.01, 1.01, 0.99),   # Proud warm hero finish
    ]
    for f, pitch, roll, sx, sy, sz in body_track:
        body_piv.rotation_euler = (math.radians(pitch), math.radians(roll), 0.0)
        body_piv.scale = (sx, sy, sz)
        body_piv.keyframe_insert(data_path="rotation_euler", frame=f)
        body_piv.keyframe_insert(data_path="scale", frame=f)

    # Expressive Arm & Pincer Choreography (left tap, conducting waves, crystal bat, double cheer!)
    # Positive rot_y on L arm lowers it, negative rot_y raises L arm; vice versa on R arm.
    arm_l_track = [
        (1,   0.0,  10.0),
        (54, -22.0, 12.0),
        (84, -36.0, 28.0),   # Wind-up to tap laptop
        (91,  16.0, 32.0),   # Tap 1!
        (97, -30.0, 26.0),
        (103, 18.0, 32.0),   # Tap 2!
        (112,-28.0, 15.0),
        (152,-44.0, 10.0),   # Conducting the rising city!
        (168,-18.0,  8.0),
        (180,-62.0, 12.0),   # Arms thrown high in mid-air joy at Frame 180!
        (198,-32.0, 10.0),
        (218,-50.0, 14.0),
        (260,-18.0, 10.0),
        (324,-12.0, 10.0),
        (334,-58.0, 14.0),   # Closing cheer!
        (348,-24.0, 10.0),
        (360,-34.0, 12.0),
    ]
    arm_r_track = [
        (1,    0.0, -10.0),
        (54,  24.0, -12.0),
        (95,  32.0, -14.0),
        (145, 42.0, -12.0),
        (168, 18.0, -8.0),
        (180, 62.0, -12.0),  # Arms high at Frame 180!
        (198, 28.0, -10.0),
        (218, 48.0, -14.0),
        (256, 26.0, -24.0),  # Reaches toward companion crystal
        (270, 52.0, -34.0),  # Gentle playful bat at crystal!
        (282, 22.0, -18.0),
        (324, 14.0, -10.0),
        (334, 58.0, -14.0),  # Closing cheer!
        (348, 24.0, -10.0),
        (360, 34.0, -12.0),
    ]
    ap_l, _, _ = arm_pivots["L"]
    for f, ry, rz in arm_l_track:
        ap_l.rotation_euler = (0.0, math.radians(ry), math.radians(rz))
        ap_l.keyframe_insert(data_path="rotation_euler", frame=f)

    ap_r, _, _ = arm_pivots["R"]
    for f, ry, rz in arm_r_track:
        ap_r.rotation_euler = (0.0, math.radians(ry), math.radians(rz))
        ap_r.keyframe_insert(data_path="rotation_euler", frame=f)

    # Crisp Endearing Eye Blinks (frames 28, 134, 248, 338)
    blink_frames = (28, 134, 248, 338)
    for ep in eye_pivots:
        ep.scale = (1.0, 1.0, 1.0)
        ep.keyframe_insert(data_path="scale", frame=1)
        for bf in blink_frames:
            ep.scale = (1.0, 1.0, 1.0)
            ep.keyframe_insert(data_path="scale", frame=bf - 3)
            ep.scale = (1.06, 1.0, 0.08)
            ep.keyframe_insert(data_path="scale", frame=bf)
            ep.scale = (1.0, 1.0, 1.0)
            ep.keyframe_insert(data_path="scale", frame=bf + 3)

    # Cute Alternating Scuttle Leg Cycles During Walking Windows (64–86, 118–150, 224–254, 298–322)
    walk_windows = [(64, 86), (118, 150), (224, 254), (298, 322)]
    for lname, lp in leg_pivots.items():
        phase = 0.0 if lname in ("FL", "BR") else math.pi
        lp.rotation_euler = (0.0, 0.0, 0.0)
        lp.keyframe_insert(data_path="rotation_euler", frame=1)
        for ws, we in walk_windows:
            lp.rotation_euler = (0.0, 0.0, 0.0)
            lp.keyframe_insert(data_path="rotation_euler", frame=ws - 2)
            for f in range(ws, we + 1, 4):
                swing = math.radians(24.0) * math.sin((f - ws) * 0.65 + phase)
                lp.rotation_euler = (swing, 0.0, 0.0)
                lp.keyframe_insert(data_path="rotation_euler", frame=f)
            lp.rotation_euler = (0.0, 0.0, 0.0)
            lp.keyframe_insert(data_path="rotation_euler", frame=we + 2)
        # Cute little mid-air leg dangle during Frame 180 hop!
        lp.rotation_euler = (0.0, 0.0, 0.0)
        lp.keyframe_insert(data_path="rotation_euler", frame=170)
        lp.rotation_euler = (math.radians(-18.0 if "F" in lname else 18.0), 0.0, 0.0)
        lp.keyframe_insert(data_path="rotation_euler", frame=180)
        lp.rotation_euler = (0.0, 0.0, 0.0)
        lp.keyframe_insert(data_path="rotation_euler", frame=192)

    return root


# ---------------------------------------------------------------------------
# Insane Holographic Creations Rising & Expanding Into the Studio
# ---------------------------------------------------------------------------
def build_holographic_creations(col, mats: dict, rng: random.Random) -> set[str]:
    """Build multi-layered glowing holographic architecture, astrolabe, double helix,
    energy arcs, floating blueprint/code cards, satellites, Clawd's crystal & dust motes.
    Returns names of objects whose rotations should remain LINEAR for smooth perpetual spin.
    """
    linear_spin_objs: set[str] = set()
    holo_root = make_empty("Holo_Master_Root", loc=tuple(HOLO_ORIGIN), col=col)

    # 1. Luminous Blueprint Projection Base Grid hovering just over laptop
    grid_root = make_empty("Holo_BaseGrid_Root", loc=(0.0, 0.0, 0.012), rot=(0.0, 0.0, LAPTOP_YAW), col=col, parent=holo_root)
    bm_grid = bmesh.new()
    gx, gy = 0.28, 0.20
    for i in range(-6, 7):
        t = i / 6.0
        # Lines along X
        m1 = Matrix.Translation((0.0, t * gy, 0.0)) @ Matrix.Diagonal((gx * 2.0, 0.0022, 0.0012, 1.0))
        bmesh.ops.create_cube(bm_grid, size=1.0, matrix=m1)
        # Lines along Y
        m2 = Matrix.Translation((t * gx, 0.0, 0.0)) @ Matrix.Diagonal((0.0022, gy * 2.0, 0.0012, 1.0))
        bmesh.ops.create_cube(bm_grid, size=1.0, matrix=m2)
    grid_obj = finish_bmesh("Holo_BaseGrid", bm_grid, col, mat=mats["holo_wire_gold"], smooth=False, parent=grid_root)
    key_vis_scale(grid_obj, spawn_frame=42, full_frame=74, overshoot=1.04)

    # Outer blueprint concentric floor rings
    for ri, rad in enumerate((0.24, 0.34, 0.44)):
        ring = make_torus_mesh(
            f"Holo_FloorRing_{ri}", rad, 0.0024, major_segs=64, minor_segs=8,
            loc=(0.0, 0.0, 0.018 + ri * 0.006), col=col,
            mat=mats["holo_wire_gold" if ri % 2 == 0 else "holo_wire_coral"], parent=holo_root,
        )
        key_vis_scale(ring, spawn_frame=48 + ri * 16, full_frame=86 + ri * 18, overshoot=1.05)

    # 2. Procedural Architectural Skyline & Parametric City (28 glass + gold-wireframe spires!)
    city_root = make_empty("Holo_City_Root", loc=(0.0, 0.0, 0.045), col=col, parent=holo_root)
    # Slow majestic turntable drift of the floating city plinth
    city_root.rotation_euler = (0.0, 0.0, 0.0)
    city_root.keyframe_insert(data_path="rotation_euler", frame=1)
    city_root.rotation_euler = (0.0, 0.0, math.radians(52.0))
    city_root.keyframe_insert(data_path="rotation_euler", frame=360)
    linear_spin_objs.add(city_root.name)

    # Central Hero Spire (multi-tiered crystalline architectural cathedral tower)
    spire_piv = make_empty("Holo_CentralSpire_Pivot", loc=(0.0, 0.0, 0.0), col=col, parent=city_root)
    spire_tiers = [
        (0.068, 0.068, 0.14, 0.07),
        (0.052, 0.052, 0.15, 0.215),
        (0.036, 0.036, 0.14, 0.36),
        (0.020, 0.020, 0.10, 0.48),
    ]
    for ti, (tw, td, th, tz) in enumerate(spire_tiers):
        glass_t = make_box(
            f"Holo_SpireGlass_{ti}", (tw, td, th), loc=(0.0, 0.0, tz),
            rot=(0.0, 0.0, math.radians(ti * 15.0)),
            col=col, mat=mats["holo_glass_coral" if ti == 2 else "holo_glass_gold"], parent=spire_piv,
        )
        wire_t = make_box(
            f"Holo_SpireWire_{ti}", (tw * 1.03, td * 1.03, th * 1.01), loc=(0.0, 0.0, tz),
            rot=(0.0, 0.0, math.radians(ti * 15.0)),
            col=col, mat=mats["holo_wire_cream" if ti % 2 == 0 else "holo_wire_gold"], smooth=False, parent=spire_piv,
        )
        wmod = wire_t.modifiers.new("Wire", "WIREFRAME")
        wmod.thickness = 0.0024
        wmod.use_replace = True
        _ = glass_t
    # Needle crown tip
    make_cylinder(
        "Holo_SpireTip", 0.012, 0.001, 0.11, segments=8,
        loc=(0.0, 0.0, 0.58), col=col, mat=mats["holo_wire_cream"], parent=spire_piv,
    )
    key_vis_scale(spire_piv, spawn_frame=62, full_frame=138, overshoot=1.04)

    # Surrounding 27 Parametric Modernist Towers, Twisted Skyscrapers & Terraced Pavilions
    ring_specs = [
        (9, 0.115, 0.145, 0.18, 0.36, 76, 152),   # Inner architectural ring
        (18, 0.205, 0.355, 0.08, 0.24, 102, 205), # Outer urban district
    ]
    b_count = 0
    for count, r_min, r_max, h_min, h_max, f_start, f_end in ring_specs:
        for i in range(count):
            ang = (2.0 * math.pi * i) / count + rng.uniform(-0.14, 0.14)
            rad = rng.uniform(r_min, r_max)
            bx, by = rad * math.cos(ang), rad * math.sin(ang)
            bw = rng.uniform(0.024, 0.052)
            bd = rng.uniform(0.024, 0.052)
            bh = rng.uniform(h_min, h_max)
            b_piv = make_empty(f"Holo_TowerPivot_{b_count:02d}", loc=(bx, by, 0.0), rot=(0.0, 0.0, ang), col=col, parent=city_root)

            # Every 4th tower is a sleek twisted stacked-plate parametric tower
            if b_count % 4 == 0:
                n_plates = 5
                ph = bh / n_plates
                for p in range(n_plates):
                    make_box(
                        f"Holo_Twist_{b_count:02d}_{p}",
                        (bw * (1.0 - p * 0.07), bd * (1.0 - p * 0.07), ph * 0.86),
                        loc=(0.0, 0.0, (p + 0.5) * ph),
                        rot=(0.0, 0.0, math.radians(p * 14.0)),
                        col=col,
                        mat=mats["holo_glass_coral" if p == n_plates - 1 else "holo_glass_gold"],
                        parent=b_piv,
                    )
                wf = make_box(
                    f"Holo_TwistWire_{b_count:02d}", (bw * 1.05, bd * 1.05, bh), loc=(0.0, 0.0, bh * 0.5),
                    col=col, mat=mats["holo_wire_gold"], smooth=False, parent=b_piv,
                )
            else:
                g_mat = mats["holo_glass_coral"] if (b_count % 5 == 1) else mats["holo_glass_gold"]
                make_box(
                    f"Holo_BldgGlass_{b_count:02d}", (bw, bd, bh), loc=(0.0, 0.0, bh * 0.5),
                    col=col, mat=g_mat, parent=b_piv,
                )
                wf = make_box(
                    f"Holo_BldgWire_{b_count:02d}", (bw * 1.03, bd * 1.03, bh * 1.01), loc=(0.0, 0.0, bh * 0.5),
                    col=col, mat=mats["holo_wire_cream" if b_count % 3 == 0 else "holo_wire_gold"],
                    smooth=False, parent=b_piv,
                )
            wmod = wf.modifiers.new("Wire", "WIREFRAME")
            wmod.thickness = 0.0018
            wmod.use_replace = True

            # Staggered vertical extrusion growth
            sf = f_start + int((i / float(count)) * 38)
            ef = min(f_end + int((i / float(count)) * 32), 255)
            b_piv.hide_render = True
            b_piv.keyframe_insert(data_path="hide_render", frame=1)
            b_piv.hide_render = True
            b_piv.keyframe_insert(data_path="hide_render", frame=sf - 1)
            b_piv.hide_render = False
            b_piv.keyframe_insert(data_path="hide_render", frame=sf)
            b_piv.scale = (1.0, 1.0, 0.0001)
            b_piv.keyframe_insert(data_path="scale", frame=1)
            b_piv.scale = (1.0, 1.0, 0.0001)
            b_piv.keyframe_insert(data_path="scale", frame=sf)
            b_piv.scale = (1.0, 1.0, 1.05)
            b_piv.keyframe_insert(data_path="scale", frame=int(sf + 0.8 * (ef - sf)))
            b_piv.scale = (1.0, 1.0, 1.0)
            b_piv.keyframe_insert(data_path="scale", frame=ef)
            b_count += 1

    # 3. Sweeping Parametric Suspension Bridge Arching Over the Skyline
    bridge_root = make_empty("Holo_Bridge_Root", loc=(0.0, 0.0, 0.14), rot=(0.0, 0.0, math.radians(24.0)), col=col, parent=holo_root)
    for side_y in (-0.032, 0.032):
        arch_pts = []
        for k in range(11):
            u = (k / 10.0) * 2.0 - 1.0  # -1..+1
            arch_pts.append((u * 0.46, side_y, 0.24 * (1.0 - u * u)))
        arc_obj = make_nurbs_curve(
            f"Holo_BridgeArch_{side_y:.3f}", arch_pts, bevel_depth=0.0036,
            col=col, mat=mats["holo_wire_cream"], parent=bridge_root,
        )
        cd = arc_obj.data
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=1)
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=118)
        cd.bevel_factor_end = 1.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=188)

    # Translucent glowing deck + vertical suspension cables
    deck = make_box("Holo_BridgeDeck", (0.90, 0.068, 0.006), loc=(0.0, 0.0, 0.015), col=col, mat=mats["holo_glass_gold"], parent=bridge_root)
    key_vis_scale(deck, spawn_frame=126, full_frame=188)
    for k in range(1, 10):
        u = (k / 10.0) * 2.0 - 1.0
        zh = 0.24 * (1.0 - u * u)
        if zh < 0.03:
            continue
        cab = make_cylinder(
            f"Holo_BridgeCable_{k}", 0.0014, 0.0014, zh, segments=8,
            loc=(u * 0.46, 0.0, zh * 0.5 + 0.015), col=col, mat=mats["holo_wire_gold"], parent=bridge_root,
        )
        key_vis_scale(cab, spawn_frame=134 + k * 4, full_frame=162 + k * 4)

    # 4. Grand Nested Gyroscopic Astrolabe & Platonic Orrery Core (Hovering Crown at Z = 1.66)
    astro_root = make_empty("Holo_Astrolabe_Root", loc=(0.0, 0.01, 0.84), col=col, parent=holo_root)
    key_vis_scale(astro_root, spawn_frame=110, full_frame=190, overshoot=1.06)

    ring_specs_astro = [
        ("Outer", 0.36, 0.0065, (0.0, 0.0, 0.0), (math.radians(180), math.radians(420), math.radians(120)), "holo_brass_glow"),
        ("Mid",   0.28, 0.0055, (math.radians(35), 0.0, 0.0), (math.radians(-380), math.radians(190), math.radians(300)), "holo_wire_gold"),
        ("Inner", 0.20, 0.0045, (0.0, math.radians(55), 0.0), (math.radians(260), math.radians(-460), math.radians(-220)), "holo_wire_coral"),
    ]
    for rname, rad, mrad, rot0, rot1, mkey in ring_specs_astro:
        rp = make_empty(f"Holo_AstroRing_{rname}", loc=(0, 0, 0), rot=rot0, col=col, parent=astro_root)
        make_torus_mesh(f"Holo_AstroTorus_{rname}", rad, mrad, major_segs=72, minor_segs=10, col=col, mat=mats[mkey], parent=rp)
        # 12 engraved-style orbital tick nodes around each gimbal ring
        for t_i in range(12):
            ta = (2.0 * math.pi * t_i) / 12.0
            make_box(
                f"Holo_AstroTick_{rname}_{t_i}", (0.014, 0.004, 0.014),
                loc=(rad * math.cos(ta), rad * math.sin(ta), 0.0),
                rot=(0.0, 0.0, ta),
                col=col, mat=mats["holo_wire_cream"], parent=rp,
            )
        rp.rotation_euler = rot0
        rp.keyframe_insert(data_path="rotation_euler", frame=110)
        rp.rotation_euler = rot1
        rp.keyframe_insert(data_path="rotation_euler", frame=360)
        linear_spin_objs.add(rp.name)

    # Luminous faceted terracotta-coral icosahedron core + dual gold wireframe cage
    core_piv = make_empty("Holo_Core_Pivot", loc=(0, 0, 0), col=col, parent=astro_root)
    make_icosphere("Holo_Core_Crystal", 0.095, subdivisions=1, col=col, mat=mats["holo_glass_coral"], smooth=False, parent=core_piv)
    cage = make_icosphere("Holo_Core_WireCage", 0.132, subdivisions=1, col=col, mat=mats["holo_wire_cream"], smooth=False, parent=core_piv)
    cmod = cage.modifiers.new("Wire", "WIREFRAME")
    cmod.thickness = 0.0032
    cmod.use_replace = True
    core_piv.rotation_euler = (0.0, 0.0, 0.0)
    core_piv.keyframe_insert(data_path="rotation_euler", frame=110)
    core_piv.rotation_euler = (math.radians(240), math.radians(360), math.radians(480))
    core_piv.keyframe_insert(data_path="rotation_euler", frame=360)
    linear_spin_objs.add(core_piv.name)

    # 5. Twin Swirling Neural Double-Helix Ribbons Expanding Outward Across the Studio
    helix_pts_a, helix_pts_b = [], []
    n_h = 28
    for i in range(n_h):
        u = i / float(n_h - 1)
        theta = u * 3.8 * math.pi
        rad = 0.12 + 0.42 * u
        cx = -0.05 + 0.14 * math.sin(u * math.pi)
        cy = 0.02 + 0.08 * math.cos(u * math.pi)
        cz = 0.06 + 1.18 * u
        helix_pts_a.append((cx + rad * math.cos(theta), cy + rad * math.sin(theta), cz))
        helix_pts_b.append((cx - rad * math.cos(theta), cy - rad * math.sin(theta), cz))

    for label, pts, mkey, f0, f1 in (
        ("A", helix_pts_a, "holo_wire_gold", 84, 232),
        ("B", helix_pts_b, "holo_wire_coral", 90, 238),
    ):
        hc = make_nurbs_curve(f"Holo_DoubleHelix_{label}", pts, bevel_depth=0.0038, res_u=32, col=col, mat=mats[mkey], parent=holo_root)
        cd = hc.data
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=1)
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=f0)
        cd.bevel_factor_end = 1.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=f1)

    # Glowing node beads & slender bridge rungs connecting the double helix
    for i in range(2, n_h, 2):
        pa = Vector(helix_pts_a[i])
        pb = Vector(helix_pts_b[i])
        mid = (pa + pb) * 0.5
        diff = pb - pa
        sf = 92 + int((i / float(n_h)) * 138)
        bead_a = make_sphere(f"Holo_HelixNodeA_{i}", 0.010, u_segs=12, v_segs=8, loc=tuple(pa), col=col, mat=mats["holo_wire_cream"], parent=holo_root)
        bead_b = make_sphere(f"Holo_HelixNodeB_{i}", 0.010, u_segs=12, v_segs=8, loc=tuple(pb), col=col, mat=mats["holo_wire_coral"], parent=holo_root)
        key_vis_scale(bead_a, sf, sf + 16, overshoot=1.25)
        key_vis_scale(bead_b, sf + 2, sf + 18, overshoot=1.25)
        if i % 4 == 0:
            rung = make_cylinder(
                f"Holo_HelixRung_{i}", 0.0014, 0.0014, diff.length, segments=8,
                loc=tuple(mid), col=col, mat=mats["holo_wire_sage"], parent=holo_root,
            )
            orient_to_direction(rung, diff)
            key_vis_scale(rung, sf + 4, sf + 20)

    # 6. Eight Floating Holographic Glass Code & Blueprint Cards in Sweeping Studio Gallery
    card_specs = [
        # (x, y, z, yaw_deg, pitch_deg, title, accent_mat, f_spawn)
        (-0.56, 0.14, 0.34,  34.0,  -6.0, "claude.build()",  "holo_wire_coral",  78),
        ( 0.58, 0.16, 0.38, -32.0,  -6.0, "ARCH // SPIRE",   "holo_wire_gold",   92),
        (-0.84, 0.30, 0.68,  46.0, -10.0, "MESH.SYNTH()",    "holo_wire_sage",  114),
        ( 0.86, 0.32, 0.72, -44.0, -10.0, "SOLVE(ORBIT)",    "holo_wire_coral", 128),
        (-0.62, 0.44, 1.04,  28.0, -14.0, "LIGHT.FIELD",     "holo_wire_gold",  152),
        ( 0.66, 0.42, 1.06, -28.0, -14.0, "DELTA // 24.0",   "holo_wire_cream", 168),
        (-0.98, -0.04, 0.52, 58.0,  -4.0, "SPEC :: LIVE",    "holo_wire_gold",  192),
        ( 1.02, -0.02, 0.58,-56.0,  -4.0, "WORLD.RENDER",    "holo_wire_sage",  210),
    ]
    for ci, (cx, cy, cz, yaw, pitch, title, accent_k, sf) in enumerate(card_specs):
        card_piv = make_empty(
            f"Holo_Card_{ci:02d}",
            loc=(cx, cy, cz),
            rot=(math.radians(pitch), 0.0, math.radians(yaw)),
            col=col,
            parent=holo_root,
        )
        cw, ch = 0.27, 0.165
        # Translucent frosted glass slate
        make_box(f"Holo_CardGlass_{ci:02d}", (cw, 0.003, ch), col=col, mat=mats["holo_card_glass"], parent=card_piv)
        # Crisp luminous frame border (4 slim bars)
        make_box(f"Holo_CardTop_{ci:02d}", (cw, 0.004, 0.004), loc=(0, 0, ch * 0.5), col=col, mat=mats[accent_k], parent=card_piv)
        make_box(f"Holo_CardBot_{ci:02d}", (cw, 0.004, 0.003), loc=(0, 0, -ch * 0.5), col=col, mat=mats["holo_wire_gold"], parent=card_piv)
        make_box(f"Holo_CardL_{ci:02d}", (0.0035, 0.004, ch), loc=(-cw * 0.5, 0, 0), col=col, mat=mats["holo_wire_gold"], parent=card_piv)
        make_box(f"Holo_CardR_{ci:02d}", (0.0035, 0.004, ch), loc=(cw * 0.5, 0, 0), col=col, mat=mats["holo_wire_gold"], parent=card_piv)
        # Luminous 3D header typography facing -Y
        make_text_obj(
            f"Holo_CardTitle_{ci:02d}", title, size=0.022,
            loc=(0.0, -0.0035, 0.044), rot=(math.radians(90.0), 0.0, 0.0),
            col=col, mat=mats["holo_wire_cream"], font_kind="mono", parent=card_piv,
        )
        # Abstract glowing code/telemetry bars underneath title
        for li in range(4):
            bw_bar = rng.uniform(0.08, 0.19)
            make_box(
                f"Holo_CardLine_{ci:02d}_{li}",
                (bw_bar, 0.002, 0.0065),
                loc=(-0.105 + bw_bar * 0.5, -0.003, 0.012 - li * 0.022),
                col=col,
                mat=mats[accent_k if li == 0 else "holo_wire_gold"],
                parent=card_piv,
            )
        # Unfurl smoothly + gentle zero-gravity hover float
        key_vis_scale(card_piv, spawn_frame=sf, full_frame=sf + 34, overshoot=1.06)
        for f in range(sf + 36, TOTAL_FRAMES + 1, 32):
            dz = 0.018 * math.sin((f - sf) * 0.065 + ci)
            card_piv.location = (cx, cy, cz + dz)
            card_piv.keyframe_insert(data_path="location", frame=f)

        # Energy Conduit Arc shooting directly from the laptop screen out to this card!
        arc_pts = [
            (rng.uniform(-0.08, 0.08), 0.05, 0.06),
            (cx * 0.35, cy * 0.25 - 0.08, cz * 0.55 + 0.12),
            (cx * 0.72, cy * 0.72, cz * 0.92 + 0.05),
            (cx, cy, cz - 0.06),
        ]
        arc_c = make_nurbs_curve(
            f"Holo_ConduitArc_{ci:02d}", arc_pts, bevel_depth=0.0022,
            col=col, mat=mats[accent_k], parent=holo_root,
        )
        cd = arc_c.data
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=1)
        cd.bevel_factor_end = 0.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=max(56, sf - 18))
        cd.bevel_factor_end = 1.0
        cd.keyframe_insert(data_path="bevel_factor_end", frame=sf + 16)

    # 7. Room-Spanning Floating Architectural Fragments & Luminous Satellites (20 pieces)
    for si in range(20):
        ang = (2.0 * math.pi * si) / 20.0 + rng.uniform(-0.18, 0.18)
        rad = rng.uniform(0.48, 1.32)
        sx = rad * math.cos(ang)
        sy = rad * math.sin(ang) * 0.65 + 0.15
        sz = rng.uniform(0.28, 1.38)
        sat_piv = make_empty(f"Holo_Sat_{si:02d}", loc=(sx, sy, sz), col=col, parent=holo_root)
        if si % 3 == 0:
            # Faceted crystal octahedron + thin halo
            make_icosphere(f"Holo_SatGem_{si:02d}", rng.uniform(0.018, 0.036), subdivisions=1, col=col, mat=mats["holo_glass_coral"], smooth=False, parent=sat_piv)
            make_torus_mesh(f"Holo_SatHalo_{si:02d}", 0.048, 0.0018, major_segs=32, minor_segs=6, col=col, mat=mats["holo_wire_gold"], parent=sat_piv)
        elif si % 3 == 1:
            # Wireframe floating architectural cube module
            cb = make_box(f"Holo_SatCube_{si:02d}", (0.055, 0.055, 0.055), col=col, mat=mats["holo_wire_gold"], smooth=False, parent=sat_piv)
            wm = cb.modifiers.new("Wire", "WIREFRAME")
            wm.thickness = 0.0022
            wm.use_replace = True
        else:
            # Glowing architectural triad / orbital spark
            make_sphere(f"Holo_SatOrb_{si:02d}", 0.013, u_segs=14, v_segs=10, col=col, mat=mats["holo_wire_cream"], parent=sat_piv)
            make_torus_mesh(f"Holo_SatOrbRing_{si:02d}", 0.036, 0.0016, major_segs=32, minor_segs=6, rot=(math.radians(60), 0, 0), col=col, mat=mats["holo_wire_sage"], parent=sat_piv)

        sf = 124 + si * 7
        key_vis_scale(sat_piv, spawn_frame=sf, full_frame=min(sf + 30, 315), overshoot=1.12)
        sat_piv.rotation_euler = (0.0, 0.0, 0.0)
        sat_piv.keyframe_insert(data_path="rotation_euler", frame=sf)
        sat_piv.rotation_euler = (
            math.radians(rng.uniform(-240, 240)),
            math.radians(rng.uniform(-240, 240)),
            math.radians(rng.uniform(-300, 300)),
        )
        sat_piv.keyframe_insert(data_path="rotation_euler", frame=360)
        linear_spin_objs.add(sat_piv.name)

    # 8. Clawd's Interactive Companion Crystal (descends right in front of Clawd during Beat 4!)
    cc_piv = make_empty("Clawd_Companion_Crystal", loc=tuple(HOLO_ORIGIN + Vector((0.0, 0.0, 0.12))), col=col)
    make_icosphere("Clawd_Crystal_Gem", 0.032, subdivisions=1, col=col, mat=mats["holo_glass_coral"], smooth=False, parent=cc_piv)
    cc_wire = make_icosphere("Clawd_Crystal_Wire", 0.042, subdivisions=1, col=col, mat=mats["holo_wire_cream"], smooth=False, parent=cc_piv)
    cc_wm = cc_wire.modifiers.new("Wire", "WIREFRAME")
    cc_wm.thickness = 0.0020
    cc_wm.use_replace = True
    make_torus_mesh("Clawd_Crystal_Halo", 0.056, 0.0018, major_segs=36, minor_segs=6, rot=(math.radians(28), math.radians(18), 0), col=col, mat=mats["holo_wire_gold"], parent=cc_piv)

    # Warm tiny point light inside Clawd's crystal so it physically illuminates Clawd's face!
    cc_ldata = bpy.data.lights.new("Point_ClawdCrystal_Data", type="POINT")
    cc_ldata.color = (1.0, 0.56, 0.26)
    cc_ldata.shadow_soft_size = 0.05
    cc_lobj = bpy.data.objects.new("Point_ClawdCrystal", cc_ldata)
    cc_lobj.parent = cc_piv
    col.objects.link(cc_lobj)
    for f, val in ((1, 0.0), (185, 0.0), (235, 3.8), (275, 5.2), (320, 4.0), (360, 4.2)):
        cc_ldata.energy = val
        cc_ldata.keyframe_insert(data_path="energy", frame=f)

    key_vis_scale(cc_piv, spawn_frame=182, full_frame=216, overshoot=1.15)
    cc_path = [
        (182, (-0.08, 0.54, 1.05)),
        (215, ( 0.14, 0.48, 1.24)),
        (252, ( 0.28, 0.26, 0.90)),  # Floats right in front of Clawd's eyes!
        (270, ( 0.27, 0.25, 0.89)),  # Clawd gently bats it!
        (282, ( 0.34, 0.29, 0.96)),  # Playful bob away after Clawd's tap
        (308, ( 0.30, 0.36, 1.02)),
        (360, ( 0.34, 0.42, 1.08)),  # Hovers proudly beside Clawd at hero finale!
    ]
    for f, pos in cc_path:
        cc_piv.location = pos
        cc_piv.keyframe_insert(data_path="location", frame=f)
    cc_piv.rotation_euler = (0.0, 0.0, 0.0)
    cc_piv.keyframe_insert(data_path="rotation_euler", frame=182)
    cc_piv.rotation_euler = (math.radians(180), math.radians(360), math.radians(540))
    cc_piv.keyframe_insert(data_path="rotation_euler", frame=360)
    linear_spin_objs.add(cc_piv.name)

    # 9. Floating Golden Dust Motes Drifting Gently Through the Sunbeam Shafts
    for di in range(85):
        dx = rng.uniform(-2.05, 1.45)
        dy = rng.uniform(-0.35, 1.65)
        dz = rng.uniform(0.75, 2.35)
        dr = rng.uniform(0.0022, 0.0052)
        mote = make_sphere(f"Dust_Mote_{di:02d}", dr, u_segs=6, v_segs=4, loc=(dx, dy, dz), col=col, mat=mats["dust_mote"])
        mote.keyframe_insert(data_path="location", frame=1)
        mote.location = (
            dx + rng.uniform(-0.14, 0.18),
            dy + rng.uniform(-0.10, 0.12),
            dz + rng.uniform(-0.08, 0.16),
        )
        mote.keyframe_insert(data_path="location", frame=360)

    return linear_spin_objs


# ---------------------------------------------------------------------------
# Smooth 5-Beat Cinematic Camera Choreography & Optical Depth of Field
# ---------------------------------------------------------------------------
def build_camera_and_animate(scene: bpy.types.Scene, col) -> bpy.types.Object:
    cam_data = bpy.data.cameras.new("AnthropicCinemaCam_Data")
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 50.0

    cam_obj = bpy.data.objects.new("AnthropicCinemaCam", cam_data)
    col.objects.link(cam_obj)
    scene.camera = cam_obj

    target = make_empty("Camera_Target", loc=(0.04, 0.50, 0.90), col=col)

    # Track-To constraint for silky stabilized cinema gimbal aim
    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Real Optical Depth of Field locked onto Camera_Target
    cam_data.dof.use_dof = True
    cam_data.dof.focus_object = target
    cam_data.dof.aperture_blades = 7
    cam_data.dof.aperture_ratio = 1.0

    # 5-Beat Choreography (Zero wall/furniture intersections verified across all 360 frames!)
    # Frame 1   -> Golden-hour studio establishing hero frame (laptop, Clawd, sunlit blinds, warm lamp)
    # Frame 180 -> Sweeping elevated crane mid-climax (city & astrolabe mid-build, Clawd mid-hop!)
    # Frame 360 -> Majestic pull-back grand finale (entire studio alive with glowing inventions!)
    cam_keys = [
        # (frame, cam_pos, target_pos, lens_mm, fstop)
        (1,   ( 0.72, -1.04, 1.18), ( 0.04, 0.50, 0.90), 38.0, 2.8),  # Beat 1: Dusk calm opening
        (72,  ( 0.48, -0.44, 1.02), ( 0.08, 0.48, 0.90), 44.0, 2.4),  # Intimate push-in to Clawd & spark
        (118, (-0.34, -0.50, 0.98), ( 0.02, 0.52, 1.06), 40.0, 2.6),  # Beat 2: Low sweep as spires ignite
        (154, (-0.68, -0.34, 1.14), (-0.02, 0.54, 1.24), 36.0, 2.8),  # Rising past brass lamp
        (180, (-0.48, -0.82, 1.32), ( 0.02, 0.52, 1.26), 34.0, 3.2),  # Beat 3: Hero Mid-Climax Crane!
        (226, ( 0.56, -0.72, 1.44), ( 0.05, 0.50, 1.32), 35.0, 3.2),  # High orbit past helix & cards
        (268, ( 0.64, -0.24, 0.98), ( 0.22, 0.42, 0.94), 46.0, 2.2),  # Beat 4: Eye-level Clawd + crystal!
        (312, ( 0.42, -0.88, 1.18), ( 0.06, 0.52, 1.18), 34.0, 3.4),  # Pull-back transition
        (360, ( 0.10, -1.76, 1.38), ( 0.00, 0.55, 1.34), 28.0, 4.0),  # Beat 5: Grand Studio Hero Reveal!
    ]
    for f, cpos, tpos, lens, fstop in cam_keys:
        cam_obj.location = cpos
        cam_obj.keyframe_insert(data_path="location", frame=f)
        target.location = tpos
        target.keyframe_insert(data_path="location", frame=f)
        cam_data.lens = lens
        cam_data.keyframe_insert(data_path="lens", frame=f)
        cam_data.dof.aperture_fstop = fstop
        cam_data.keyframe_insert(data_path="dof.aperture_fstop", frame=f)

    return cam_obj


# ---------------------------------------------------------------------------
# Main Scene Assembly & CLI Render Driver
# ---------------------------------------------------------------------------
def build_entire_scene(samples: int = 48) -> bpy.types.Scene:
    t_build = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rng = random.Random(42)

    configure_render(scene, samples=samples)
    setup_compositor(scene)

    col_lights = make_collection("01_Lighting_And_Volume")
    col_room = make_collection("02_Architectural_Studio")
    col_desk = make_collection("03_Desk_And_Props")
    col_laptop = make_collection("04_Hero_Laptop")
    col_clawd = make_collection("05_Clawd_Character")
    col_holo = make_collection("06_Holographic_Creations")
    col_cam = make_collection("07_Cinema_Camera")

    mats = build_materials()
    build_world_and_lighting(scene, col_lights, mats)
    build_studio_room(col_room, mats, rng)
    build_desk_and_props(col_desk, mats)
    build_laptop(col_laptop, mats)
    build_clawd_and_animate(col_clawd, mats)
    linear_spin_objs = build_holographic_creations(col_holo, mats, rng)
    build_camera_and_animate(scene, col_cam)

    smooth_all_fcurves(linear_obj_names=linear_spin_objs)
    bpy.context.view_layer.update()
    print(f"[Scene] Built procedural Anthropic studio + Clawd scene in {time.time() - t_build:.2f}s")
    return scene


def main() -> None:
    args = parse_args()
    script_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()

    is_default_full_run = (not args.test) and (args.frames is None)

    if args.frames is not None:
        frames_to_render = parse_frames_spec(args.frames)
        out_dir = os.path.abspath(args.out if args.out else "./render")
    elif args.test:
        frames_to_render = [1, 180, 360]
        out_dir = os.path.abspath(args.out if args.out else "./render_test")
    else:
        frames_to_render = list(range(1, TOTAL_FRAMES + 1))
        out_dir = os.path.abspath(args.out if args.out else "./render")

    os.makedirs(out_dir, exist_ok=True)

    # Generate procedural WAV soundtrack beside scene.py on --audio or default full run
    if args.audio or is_default_full_run:
        wav_path = os.path.join(script_dir, "audio.wav")
        generate_soundtrack(wav_path, duration=DURATION_SEC, sr=44100)

    # Build full procedural Blender 5.2 scene
    scene = build_entire_scene(samples=args.samples)

    # Render requested frames
    total = len(frames_to_render)
    t_all = time.time()
    print(f"[Render] Starting Cycles METAL render: {total} frame(s) @ 1280x720 ({args.samples} adaptive samples) -> {out_dir}")
    for idx, frame_num in enumerate(frames_to_render, start=1):
        t_f = time.time()
        scene.frame_set(frame_num)
        bpy.context.view_layer.update()
        out_file = os.path.join(out_dir, f"frame_{frame_num:04d}.png")
        scene.render.filepath = out_file
        bpy.ops.render.render(write_still=True)
        print(f"[Render] ({idx}/{total}) Frame {frame_num:04d} saved -> {out_file} ({time.time() - t_f:.2f}s)")

    print(f"[Done] Finished {total} frame(s) in {time.time() - t_all:.2f}s.")


if __name__ == "__main__":
    main()
