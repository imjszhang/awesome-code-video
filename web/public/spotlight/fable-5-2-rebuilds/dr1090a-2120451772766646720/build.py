#!/usr/bin/python3
"""Entry point for building, previewing, rendering, and verifying the 90s TV commercial."""

import argparse
import os
import subprocess
import sys
import time
from PIL import Image, ImageDraw

from src.palette_and_fonts import (
    FPS, TOTAL_FRAMES, OUT_W, OUT_H, get_font,
)
from src.scenes import render_cel_frame
from src.crt_vhs import apply_old_tv_filter


WORKSPACE = os.path.dirname(os.path.abspath(__file__))

# 3 carefully chosen timestamps per scene (12 frames total) covering every text card & action
PREVIEW_FRAMES = [
    # Scene 1: Opening (0.0s - 4.0s)
    (4,   "S1 開場 0.33s (時間字卡)"),
    (20,  "S1 開場 1.67s (嘆氣低落)"),
    (42,  "S1 開場 3.50s (轉折前)"),
    # Scene 2: Reveal (4.0s - 6.5s)
    (48,  "S2 轉折 4.00s (閃白+重切場雜訊)"),
    (52,  "S2 轉折 4.33s (落地擠壓+救星)"),
    (66,  "S2 轉折 5.50s (商品全亮相)"),
    # Scene 3: Climax (6.5s - 11.5s)
    (98,  "S3 高潮 8.17s (同心圓+軟綿Q彈)"),
    (110, "S3 高潮 9.17s (空中360旋轉+ㄅㄛㄅㄛ)"),
    (121, "S3 高潮 10.08s (起跳拉長+高潮大字)"),
    # Scene 4: Ending (11.5s - 15.0s)
    (139, "S4 結尾 11.58s (切場重雜訊)"),
    (150, "S4 結尾 12.50s (標語彈入過頭)"),
    (170, "S4 結尾 14.17s (完整定格+免責聲明)"),
]


def make_contact_sheet(
    items,
    out_path: str,
    cols: int = 3,
    tile_w: int = 480,
    tile_h: int = 360,
):
    """Build a crisp labeled overview contact sheet from (PIL.Image, label) pairs."""
    rows = (len(items) + cols - 1) // cols
    pad = 16
    hdr_h = 30
    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = rows * (tile_h + hdr_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), (24, 24, 32))
    draw = ImageDraw.Draw(sheet)
    font = get_font(16)

    for idx, (im, label) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x = pad + c * (tile_w + pad)
        y = pad + r * (tile_h + hdr_h + pad)
        draw.rectangle((x - 2, y - 2, x + tile_w + 2, y + hdr_h + tile_h + 2),
                       outline=(90, 96, 120), width=2)
        draw.text((x + 6, y + 5), label, font=font, fill=(245, 245, 255))
        resized = im.resize((tile_w, tile_h), resample=Image.LANCZOS)
        sheet.paste(resized, (x, y + hdr_h))

    sheet.save(out_path)
    print(f"Saved contact sheet: {out_path} ({sheet_w}x{sheet_h})")


def cmd_preview():
    t0 = time.time()
    items = []
    for fidx, label in PREVIEW_FRAMES:
        cel = render_cel_frame(fidx)
        tv = apply_old_tv_filter(cel, fidx)
        items.append((tv, f"F{fidx:03d} | {label}"))
    out_path = os.path.join(WORKSPACE, "preview_contact_sheet.png")
    make_contact_sheet(items, out_path, cols=3, tile_w=480, tile_h=360)
    print(f"Preview generated in {time.time() - t0:.2f}s")


def cmd_audio():
    from src.audio_synth import synthesize_commercial_audio
    wav_path = os.path.join(WORKSPACE, "commercial_audio.wav")
    synthesize_commercial_audio(wav_path)


def cmd_render():
    from src.audio_synth import synthesize_commercial_audio

    t0 = time.time()
    frames_dir = os.path.join(WORKSPACE, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    print(f"Rendering {TOTAL_FRAMES} frames (480x360 cel -> 640x480 old TV CRT)...")
    for fidx in range(TOTAL_FRAMES):
        cel = render_cel_frame(fidx)
        tv = apply_old_tv_filter(cel, fidx)
        tv.save(os.path.join(frames_dir, f"frame_{fidx:04d}.png"))
        if (fidx + 1) % 30 == 0 or fidx == TOTAL_FRAMES - 1:
            print(f"  Rendered {fidx + 1}/{TOTAL_FRAMES} frames ({time.time() - t0:.1f}s)")

    wav_path = os.path.join(WORKSPACE, "commercial_audio.wav")
    print("Synthesizing 90s chiptune jingle, drums, SFX, and cassette tape texture...")
    synthesize_commercial_audio(wav_path)

    mp4_path = os.path.join(WORKSPACE, "commercial_90s.mp4")
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(FPS),
        "-i", os.path.join(frames_dir, "frame_%04d.png"),
        "-i", wav_path,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "18",
        "-preset", "medium",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "44100",
        "-shortest",
        "-movflags", "+faststart",
        mp4_path,
    ]
    print("Running ffmpeg:", " ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"Finished rendering {mp4_path} in {time.time() - t0:.1f}s")


def cmd_verify():
    import numpy as np
    import wave

    mp4_path = os.path.join(WORKSPACE, "commercial_90s.mp4")
    if not os.path.exists(mp4_path):
        print(f"ERROR: {mp4_path} does not exist. Run 'render' first.", file=sys.stderr)
        sys.exit(1)

    # 1. Probe streams with ffprobe
    probe = subprocess.check_output([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,sample_rate,channels",
        "-of", "default=noprint_wrappers=1",
        mp4_path,
    ]).decode("utf-8")
    print("=== FFPROBE SUMMARY ===")
    print(probe.strip())

    # 2. Extract 8 representative frames directly from the encoded MP4
    verify_dir = os.path.join(WORKSPACE, "verify_extracted")
    os.makedirs(verify_dir, exist_ok=True)
    sample_times = [
        (0.50,  "MP4 0.50s (S1 開場)"),
        (2.50,  "MP4 2.50s (S1 失眠)"),
        (4.33,  "MP4 4.33s (S2 登場)"),
        (5.67,  "MP4 5.67s (S2 商品)"),
        (7.50,  "MP4 7.50s (S3 軟綿Q)"),
        (8.67,  "MP4 8.67s (S3 旋轉)"),
        (10.50, "MP4 10.50s (S3 高潮)"),
        (14.17, "MP4 14.17s (S4 結尾)"),
    ]
    items = []
    for i, (ts, lbl) in enumerate(sample_times):
        out_png = os.path.join(verify_dir, f"v_{i:02d}.png")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{ts:.3f}",
            "-i", mp4_path,
            "-frames:v", "1",
            out_png,
        ], check=True)
        im = Image.open(out_png).convert("RGB")
        items.append((im, lbl))
    sheet_path = os.path.join(WORKSPACE, "verify_mp4_frames.png")
    make_contact_sheet(items, sheet_path, cols=4, tile_w=360, tile_h=270)

    # 3. Decode audio track from MP4 and check per-segment RMS, peak, and spectral roll-off!
    decoded_wav = os.path.join(verify_dir, "decoded_audio.wav")
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", mp4_path,
        "-vn", "-ac", "1", "-ar", "44100", "-sample_fmt", "s16",
        decoded_wav,
    ], check=True)

    with wave.open(decoded_wav, "rb") as wf:
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = np.frombuffer(wf.readframes(nframes), dtype=np.int16).astype(np.float32) / 32768.0

    dur = nframes / float(sr)
    print(f"\n=== AUDIO VERIFICATION (decoded from MP4: {dur:.3f}s @ {sr} Hz) ===")
    segments = [
        ("Scene 1 (0.0s - 4.0s) 開場",   0.0, 4.0),
        ("Scene 2 (4.0s - 6.5s) 轉折",   4.0, 6.5),
        ("Scene 3 (6.5s - 11.5s) 高潮",  6.5, 11.5),
        ("Scene 4 (11.5s - 15.0s) 結尾", 11.5, 15.0),
    ]
    all_audible = True
    for name, t0, t1 in segments:
        s0 = int(t0 * sr)
        s1 = min(len(raw), int(t1 * sr))
        seg = raw[s0:s1]
        rms = float(np.sqrt(np.mean(seg * seg)))
        peak = float(np.max(np.abs(seg)))
        db = 20.0 * np.log10(rms + 1e-12)
        # Check sub-second windows (0.5s) to ensure no dead silent gaps
        sub_rms = []
        win = int(0.5 * sr)
        for p in range(0, len(seg) - win + 1, win):
            wseg = seg[p:p + win]
            sub_rms.append(float(np.sqrt(np.mean(wseg * wseg))))
        min_sub_db = 20.0 * np.log10(min(sub_rms) + 1e-12) if sub_rms else -120.0
        status = "OK" if rms > 0.01 else "TOO QUIET"
        if rms <= 0.01:
            all_audible = False
        print(f"  {name}: RMS={db:6.1f} dBFS | Peak={peak:.3f} | Min 0.5s={min_sub_db:6.1f} dBFS [{status}]")

    # Verify tape high-frequency roll-off (>8 kHz should be much lower than 200-4000 Hz)
    spec = np.abs(np.fft.rfft(raw))
    freqs = np.fft.rfftfreq(len(raw), 1.0 / sr)
    mid_e = float(np.mean(spec[(freqs >= 200) & (freqs <= 4000)] ** 2))
    hi_e = float(np.mean(spec[(freqs >= 9000) & (freqs <= 18000)] ** 2))
    rolloff_db = 10.0 * np.log10((hi_e + 1e-18) / (mid_e + 1e-18))
    print(f"  Tape HF roll-off (9-18kHz vs 0.2-4kHz): {rolloff_db:.1f} dB")
    if not all_audible:
        print("WARNING: One or more segments failed audio energy check!", file=sys.stderr)
        sys.exit(2)


def main():
    parser = argparse.ArgumentParser(description="90s TV Commercial Procedural Builder")
    parser.add_argument("command", choices=["preview", "audio", "render", "verify"])
    args = parser.parse_args()
    if args.command == "preview":
        cmd_preview()
    elif args.command == "audio":
        cmd_audio()
    elif args.command == "render":
        cmd_render()
    elif args.command == "verify":
        cmd_verify()


if __name__ == "__main__":
    main()
