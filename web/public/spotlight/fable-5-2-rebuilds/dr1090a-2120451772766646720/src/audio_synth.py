"""Pure procedural 90s TV commercial audio synthesizer (Python + NumPy, zero external assets):
- 120 BPM square-wave jingle, pulse harmony, bouncy bass
- Synthesized drums (kick, snare, hi-hat, crash)
- Action-synchronized SFX (clock tick, sigh, flash shimmer, squash boing, jump/spin, text pops, logo chime)
- Authentic VHS/cassette tape degradation (wow & flutter pitch drift, HF roll-off, warm saturation, tape hiss)
"""

import math
import wave
import numpy as np

from .palette_and_fonts import DURATION_SEC, FPS, BPM

SR = 44100
BEAT_SEC = 60.0 / BPM  # 0.50s per beat at 120 BPM


def midi_to_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


# Note name helper (MIDI numbers)
NOTE_MAP = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
    "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}


def n2hz(name: str) -> float:
    if name[-1].isdigit():
        octave = int(name[-1])
        pitch = name[:-1]
    else:
        raise ValueError(f"Invalid note: {name}")
    midi = 12 * (octave + 1) + NOTE_MAP[pitch]
    return midi_to_hz(midi)


def _add_at(buf: np.ndarray, start_sec: float, sig: np.ndarray, gain: float = 1.0):
    i0 = int(round(start_sec * SR))
    if i0 >= len(buf) or i0 + len(sig) <= 0:
        return
    src0 = max(0, -i0)
    dst0 = max(0, i0)
    count = min(len(sig) - src0, len(buf) - dst0)
    if count > 0:
        buf[dst0:dst0 + count] += sig[src0:src0 + count] * gain


def _adsr(n: int, attack: float = 0.008, decay: float = 0.05, sustain: float = 0.72, release: float = 0.03) -> np.ndarray:
    env = np.ones(n, dtype=np.float32) * sustain
    na = min(n, max(1, int(attack * SR)))
    nd = min(n - na, max(0, int(decay * SR)))
    nr = min(n, max(1, int(release * SR)))
    env[:na] = np.linspace(0.0, 1.0, na, dtype=np.float32)
    if nd > 0:
        env[na:na + nd] = np.linspace(1.0, sustain, nd, dtype=np.float32)
    env[-nr:] *= np.linspace(1.0, 0.0, nr, dtype=np.float32)
    return env


def synth_pulse(
    freq_hz: float, dur_sec: float, duty: float = 0.5,
    vibrato_hz: float = 0.0, vibrato_cents: float = 0.0,
    bend_end_ratio: float = 1.0,
    attack: float = 0.006, decay: float = 0.05, sustain: float = 0.72, release: float = 0.025,
) -> np.ndarray:
    """Band-gentle retro square/pulse wave note."""
    n = max(16, int(round(dur_sec * SR)))
    t = np.arange(n, dtype=np.float32) / SR
    f = np.full(n, freq_hz, dtype=np.float32)
    if abs(bend_end_ratio - 1.0) > 1e-4:
        f *= np.linspace(1.0, bend_end_ratio, n, dtype=np.float32)
    if vibrato_hz > 0 and vibrato_cents > 0:
        depth = 2.0 ** (vibrato_cents / 1200.0) - 1.0
        # Slight vibrato onset delay
        vib_env = np.clip((t - 0.06) / 0.08, 0.0, 1.0)
        f *= 1.0 + vib_env * depth * np.sin(2.0 * np.pi * vibrato_hz * t)
    phase = np.cumsum(f / SR) % 1.0
    wave_sq = np.where(phase < duty, 1.0, -1.0).astype(np.float32)
    return wave_sq * _adsr(n, attack, decay, sustain, release)


def synth_triangle(freq_hz: float, dur_sec: float, attack: float = 0.004, release: float = 0.03) -> np.ndarray:
    """Punchy NES-style triangle bass note."""
    n = max(16, int(round(dur_sec * SR)))
    t = np.arange(n, dtype=np.float32) / SR
    phase = (freq_hz * t) % 1.0
    tri = 4.0 * np.abs(phase - 0.5) - 1.0
    # Add a tiny bit of 2nd harmonic square warmth for bass punch on small speakers
    sq = np.where(phase < 0.5, 1.0, -1.0) * 0.22
    sig = (tri * 0.85 + sq).astype(np.float32)
    return sig * _adsr(n, attack, decay=0.04, sustain=0.80, release=release)


# --- Synthesized Retro Drums ---

def synth_kick(dur_sec: float = 0.19) -> np.ndarray:
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    freq = 46.0 + 125.0 * np.exp(-t * 36.0)
    phase = np.cumsum(2.0 * np.pi * freq / SR)
    body = np.sin(phase) * np.exp(-t * 16.0)
    click = np.sin(2.0 * np.pi * 1100.0 * t) * np.exp(-t * 140.0) * 0.35
    return (body + click).astype(np.float32)


def synth_snare(rng: np.random.Generator, dur_sec: float = 0.16) -> np.ndarray:
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    # Emphasize snappy midrange via simple diff + decay
    noise_hp = np.concatenate([[0.0], np.diff(noise)]) * 0.7 + noise * 0.45
    tone = np.sin(2.0 * np.pi * 195.0 * t) * np.exp(-t * 26.0) * 0.55
    return (noise_hp * np.exp(-t * 21.0) * 0.75 + tone).astype(np.float32)


def synth_hihat(rng: np.random.Generator, open_hat: bool = False) -> np.ndarray:
    dur = 0.14 if open_hat else 0.055
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    hp = np.concatenate([[0.0], np.diff(noise)])
    decay = 16.0 if open_hat else 58.0
    return (hp * np.exp(-t * decay) * 0.45).astype(np.float32)


def synth_crash(rng: np.random.Generator, dur_sec: float = 0.55) -> np.ndarray:
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    hp = np.concatenate([[0.0], np.diff(noise)]) * 0.8 + noise * 0.3
    return (hp * np.exp(-t * 5.2) * 0.42).astype(np.float32)


# --- Action-Synchronized Sound Effects ---

def sfx_clock_tick(high: bool = True) -> np.ndarray:
    n = int(0.045 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 1650.0 if high else 1240.0
    return (np.sin(2.0 * np.pi * f * t) * np.exp(-t * 95.0) * 0.55).astype(np.float32)


def sfx_sigh(rng: np.random.Generator, dur_sec: float = 0.52) -> np.ndarray:
    """Sleepy downward pitch slide + soft breathy sigh."""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = np.linspace(370.0, 195.0, n, dtype=np.float32)
    ph = np.cumsum(f / SR) % 1.0
    tri = (4.0 * np.abs(ph - 0.5) - 1.0).astype(np.float32)
    breath = rng.normal(0.0, 0.16, size=n).astype(np.float32)
    # Soften breath with 3-point box smooth
    breath = np.convolve(breath, np.ones(5) / 5.0, mode="same").astype(np.float32)
    env = np.sin(np.pi * t / dur_sec) ** 0.8
    return ((tri * 0.45 + breath) * env).astype(np.float32)


def sfx_vhs_cut_burst(rng: np.random.Generator, dur_sec: float = 0.16) -> np.ndarray:
    """Short crunchy VHS tape tracking noise burst synced to 2-frame scene cuts."""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    buzz = np.where((t * 60.0) % 1.0 < 0.25, 0.5, -0.5).astype(np.float32)
    env = np.exp(-t * 15.0) * _adsr(n, attack=0.004, decay=0.04, sustain=0.6, release=0.05)
    return ((noise * 0.72 + buzz * 0.28) * env).astype(np.float32)


def sfx_flash_shimmer(rng: np.random.Generator) -> np.ndarray:
    """Bright sparkling white-flash reveal arpeggio + upward whoosh."""
    dur = 0.48
    n = int(dur * SR)
    out = np.zeros(n, dtype=np.float32)
    notes = ["C5", "E5", "G5", "B5", "C6", "E6", "G6", "C7"]
    for i, nt in enumerate(notes):
        seg = synth_pulse(n2hz(nt), 0.11, duty=0.25, attack=0.003, decay=0.03, sustain=0.5, release=0.04)
        _add_at(out, i * 0.042, seg, 0.35)
    t = np.arange(n, dtype=np.float32) / SR
    noise = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    whoosh = noise * np.sin(np.pi * t / dur) * 0.18
    return out + whoosh


def sfx_boing(start_hz: float = 140.0, peak_hz: float = 470.0, dur_sec: float = 0.26) -> np.ndarray:
    """Rubber cartoon squash-and-stretch BOING!"""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    # Rapid rise then springy wobble
    f = start_hz + (peak_hz - start_hz) * (1.0 - np.exp(-t * 22.0)) + 55.0 * np.sin(2.0 * np.pi * 24.0 * t) * np.exp(-t * 7.0)
    ph = np.cumsum(f / SR) % 1.0
    sq = np.where(ph < 0.35, 1.0, -1.0).astype(np.float32)
    sine = np.sin(2.0 * np.pi * ph).astype(np.float32)
    env = np.exp(-t * 7.5) * np.minimum(1.0, t / 0.008)
    return ((sq * 0.45 + sine * 0.55) * env).astype(np.float32)


def sfx_jump_whoop(dur_sec: float = 0.14) -> np.ndarray:
    """Quick joyful upward cartoon jump sweep."""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 340.0 * (2.0 ** (t / dur_sec * 1.35))
    ph = np.cumsum(f / SR) % 1.0
    sq = np.where(ph < 0.25, 1.0, -1.0).astype(np.float32)
    return (sq * np.exp(-t * 9.0) * _adsr(n, 0.004, 0.02, 0.7, 0.03)).astype(np.float32)


def sfx_landing_bop() -> np.ndarray:
    """Cute bouncy squishy landing 'bop!'"""
    n = int(0.095 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 240.0 * np.exp(-t * 14.0) + 95.0
    ph = np.cumsum(2.0 * np.pi * f / SR)
    return (np.sin(ph) * np.exp(-t * 22.0)).astype(np.float32)


def sfx_spin_twirl(dur_sec: float = 0.22) -> np.ndarray:
    """Sparkling air-spin 'whirrr!'"""
    n = int(dur_sec * SR)
    t = np.arange(n, dtype=np.float32) / SR
    f = 780.0 + 260.0 * np.sin(2.0 * np.pi * 22.0 * t)
    ph = np.cumsum(f / SR) % 1.0
    sq = np.where(ph < 0.25, 1.0, -1.0).astype(np.float32)
    env = np.sin(np.pi * t / dur_sec)
    return (sq * env * 0.45).astype(np.float32)


def sfx_pop_ding(note_name: str = "C6", dur_sec: float = 0.13) -> np.ndarray:
    """Crisp text pop-in 'ding!'"""
    hz = n2hz(note_name)
    s1 = synth_pulse(hz, dur_sec, duty=0.25, attack=0.002, decay=0.04, sustain=0.35, release=0.05)
    s2 = synth_pulse(hz * 2.0, dur_sec * 0.7, duty=0.5, attack=0.002, decay=0.03, sustain=0.2, release=0.03)
    out = s1.copy()
    out[:len(s2)] += s2 * 0.35
    return out


# --- Cassette / VHS Tape Degradation Post-Processing ---

def apply_cassette_tape_texture(sig: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Apply authentic 90s VHS / cassette tape character:
    1. Wow & Flutter (subtle pitch wobble via smooth time-warped resampling)
    2. High-frequency roll-off (~4.8 kHz low-pass) & speaker low-cut (~65 Hz)
    3. Warm analog magnetic tape saturation
    4. Audible cassette tape hiss noise floor + tiny trace of 60 Hz hum
    """
    n = len(sig)
    t = np.arange(n, dtype=np.float64) / SR

    # 1. Wow & Flutter (音高微微飄)
    # Slow capstan wow (~0.65 Hz) + fast flutter (~5.7 Hz)
    dt_warp = (
        0.0017 * np.sin(2.0 * np.pi * 0.65 * t + 0.3)
        + 0.00042 * np.sin(2.0 * np.pi * 5.7 * t + 1.1)
    )
    sample_pos = np.clip((t + dt_warp) * SR, 0.0, n - 1.001)
    warped = np.interp(sample_pos, np.arange(n, dtype=np.float64), sig.astype(np.float64)).astype(np.float32)

    # 2. Warm analog tape soft saturation
    sat = np.tanh(warped * 1.42) / math.tanh(1.42)

    # 3. High-frequency roll-off (高頻削掉) + subtle mid-warmth via smooth FFT filter
    spec = np.fft.rfft(sat)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    # 4th-order Butterworth-like low-pass at 4800 Hz + gentle roll-off above 3 kHz
    fc_hi = 4800.0
    lp = 1.0 / np.sqrt(1.0 + (freqs / fc_hi) ** 8)
    # Gentle TV speaker bass roll-off below 65 Hz
    hp = 1.0 / np.sqrt(1.0 + (65.0 / np.maximum(freqs, 1.0)) ** 4)
    # Subtle analog warmth bump around 280 Hz
    warmth = 1.0 + 0.16 * np.exp(-0.5 * ((freqs - 280.0) / 140.0) ** 2)
    filtered = np.fft.irfft(spec * lp * hp * warmth, n=n).astype(np.float32)

    # 4. Cassette tape hiss (有底噪) — band-limited hiss (~300 Hz - 6200 Hz) + faint 60 Hz hum
    raw_hiss = rng.normal(0.0, 1.0, size=n).astype(np.float32)
    hspec = np.fft.rfft(raw_hiss)
    h_lp = 1.0 / np.sqrt(1.0 + (freqs / 6000.0) ** 6)
    h_hp = 1.0 / np.sqrt(1.0 + (320.0 / np.maximum(freqs, 1.0)) ** 2)
    tape_hiss = np.fft.irfft(hspec * h_lp * h_hp, n=n).astype(np.float32)
    tape_hiss /= (np.std(tape_hiss) + 1e-9)
    # ~ -33 dBFS hiss: audible analog cassette charm, never drowns melody
    hum_60 = (0.0045 * np.sin(2.0 * np.pi * 60.0 * t)).astype(np.float32)

    out = filtered + tape_hiss * 0.020 + hum_60

    # Normalize cleanly to -1.2 dBFS peak with tiny 20ms head/tail de-click ramp
    peak = float(np.max(np.abs(out))) + 1e-9
    out = out * (0.86 / peak)
    fade_in = int(0.015 * SR)
    fade_out = int(0.08 * SR)
    out[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
    return out


# --- Full 15.0-Second Score & SFX Assembly ---

def synthesize_commercial_audio(wav_path: str):
    """Compose and synthesize the complete 15.0s 90s TV commercial soundtrack."""
    rng = np.random.default_rng(19950909)
    total_samples = int(round(DURATION_SEC * SR))
    mix = np.zeros(total_samples, dtype=np.float32)

    # =========================================================================
    # SCENE 1 (0.0s - 4.0s, Beats 0 - 7): Gloomy Sleepy Late-Night Minor Intro
    # =========================================================================
    # Tape startup static right at 0.0s
    _add_at(mix, 0.00, sfx_vhs_cut_burst(rng, 0.14), 0.30)

    # Slow sleepy minor square-wave melody (drooping pitch slightly at note tails)
    s1_melody = [
        (0.0, 0.90, "A4", 0.985),
        (1.0, 0.90, "G4", 0.985),
        (2.0, 0.90, "F4", 0.980),
        (3.0, 0.85, "E4", 0.965),
    ]
    for st, dur, note, bend in s1_melody:
        _add_at(mix, st, synth_pulse(n2hz(note), dur, duty=0.5, bend_end_ratio=bend,
                                     attack=0.02, decay=0.1, sustain=0.55, release=0.08), 0.24)

    # Drowsy low bass notes on beats 0, 2, 4, 6
    for st, note in [(0.0, "A2"), (1.0, "G2"), (2.0, "F2"), (3.0, "E2")]:
        _add_at(mix, st, synth_triangle(n2hz(note), 0.85, attack=0.015, release=0.1), 0.26)

    # Wall clock tick-tock every beat (0.0 .. 3.5s)
    for b in range(8):
        _add_at(mix, b * BEAT_SEC, sfx_clock_tick(high=(b % 2 == 0)), 0.28)
        if b % 2 == 0:
            _add_at(mix, b * BEAT_SEC, synth_kick(0.16), 0.22)

    # Huhu sighs synced to Frames 16 (1.33s) & 34 (2.83s)
    _add_at(mix, 16 / FPS, sfx_sigh(rng, 0.52), 0.42)
    _add_at(mix, 34 / FPS, sfx_sigh(rng, 0.56), 0.44)

    # =========================================================================
    # SCENE 2 (4.0s - 6.5s, Beats 8 - 12): Flash Reveal & Joyful Fanfare!
    # =========================================================================
    # 4.00s (Frame 48): Heavy VHS scene-cut static + dazzling flash shimmer!
    _add_at(mix, 4.00, sfx_vhs_cut_burst(rng, 0.16), 0.36)
    _add_at(mix, 4.02, sfx_flash_shimmer(rng), 0.52)

    # 4.33s (Frame 52): Giant product IMPACT SQUASH + starry-eye twinkle + '救星登場！' pop!
    _add_at(mix, 52 / FPS, synth_kick(0.22), 0.65)
    _add_at(mix, 52 / FPS, sfx_boing(130.0, 480.0, 0.28), 0.52)
    _add_at(mix, 52 / FPS, sfx_pop_ding("G6", 0.16), 0.34)
    # 4.92s (Frame 59): '雲朵兔兔棉花糖' text pop!
    _add_at(mix, 59 / FPS, sfx_pop_ding("C6", 0.15), 0.34)

    # Fanfare square-wave pickup (4.5s - 6.5s)
    s2_lead = [
        (4.50, 0.22, "G4"), (4.75, 0.22, "A4"),
        (5.00, 0.22, "B4"), (5.25, 0.22, "C5"),
        (5.50, 0.22, "E5"), (5.75, 0.22, "D5"),
        (6.00, 0.22, "C5"), (6.25, 0.22, "G5"),
    ]
    for st, dur, note in s2_lead:
        _add_at(mix, st, synth_pulse(n2hz(note), dur, duty=0.5, attack=0.005, release=0.02), 0.36)

    # Scene 2 upbeat bass & drums starting at 4.5s
    s2_bass = [
        (4.50, "G2"), (4.75, "G3"), (5.00, "C3"), (5.25, "C4"),
        (5.50, "F2"), (5.75, "F3"), (6.00, "G2"), (6.25, "G3"),
    ]
    for st, note in s2_bass:
        _add_at(mix, st, synth_triangle(n2hz(note), 0.21), 0.36)
    for b in range(9, 13):  # beats 9, 10, 11, 12 (4.5s - 6.0s)
        bt = b * BEAT_SEC
        _add_at(mix, bt, synth_kick(), 0.52)
        if b % 2 == 1:
            _add_at(mix, bt, synth_snare(rng), 0.44)
        _add_at(mix, bt, synth_hihat(rng), 0.24)
        _add_at(mix, bt + 0.25, synth_hihat(rng, open_hat=(b == 12)), 0.26)
    # Snare pickup into Scene 3
    _add_at(mix, 6.25, synth_snare(rng), 0.40)

    # =========================================================================
    # SCENE 3 (6.5s - 11.5s, Beats 13 - 22): 120 BPM Full Square-Wave Jingle!
    # =========================================================================
    # 6.50s (Frame 78): VHS scene-cut noise burst + crash!
    _add_at(mix, 6.50, sfx_vhs_cut_burst(rng, 0.16), 0.34)
    _add_at(mix, 6.50, synth_crash(rng, 0.45), 0.32)

    # Super catchy 90s snack jingle square-wave melody (10 beats = 5.0 seconds!)
    # Rhythm: bouncy eighth/quarter hook in C major!
    s3_lead = [
        # Beats 13-14 (6.5 - 7.5): C major hook ("軟! 綿!")
        (6.50, 0.21, "C5"), (6.75, 0.21, "E5"), (7.00, 0.21, "G5"), (7.25, 0.21, "E5"),
        # Beats 15-16 (7.5 - 8.5): F -> G bounce ("Q! 彈!")
        (7.50, 0.21, "A5"), (7.75, 0.21, "G5"), (8.00, 0.21, "F5"), (8.25, 0.21, "E5"),
        # Beats 17-18 (8.5 - 9.5): "ㄅㄛㄅㄛ彈跳! 超Q超軟綿!"
        (8.50, 0.21, "D5"), (8.75, 0.21, "E5"), (9.00, 0.21, "F5"), (9.25, 0.21, "G5"),
        # Beats 19-20 (9.5 - 10.5): High ecstatic hook ("一口就超好睡!")
        (9.50, 0.21, "A5"), (9.75, 0.21, "A5"), (10.00, 0.21, "G5"), (10.25, 0.21, "E5"),
        # Beats 21-22 (10.5 - 11.5): Soaring turnaround into ending!
        (10.50, 0.21, "F5"), (10.75, 0.21, "G5"), (11.00, 0.21, "A5"), (11.25, 0.21, "B5"),
    ]
    for st, dur, note in s3_lead:
        _add_at(mix, st, synth_pulse(n2hz(note), dur, duty=0.50,
                                     vibrato_hz=6.5, vibrato_cents=12.0,
                                     attack=0.004, decay=0.03, sustain=0.76, release=0.02), 0.36)

    # 25% pulse-wave energetic offbeat harmony chord stabs!
    s3_chords = [
        (6.50, ["E4", "G4"]), (7.00, ["E4", "G4"]),
        (7.50, ["F4", "A4"]), (8.00, ["G4", "B4"]),
        (8.50, ["F4", "A4"]), (9.00, ["G4", "B4"]),
        (9.50, ["F4", "A4"]), (10.00, ["E4", "G4"]),
        (10.50, ["D4", "F4"]), (11.00, ["G4", "B4"]),
    ]
    for bt, notes in s3_chords:
        for offset in (0.0, 0.25):
            for nt in notes:
                _add_at(mix, bt + offset, synth_pulse(n2hz(nt), 0.14, duty=0.25,
                                                      attack=0.003, decay=0.04, sustain=0.45, release=0.02), 0.13)

    # Pumping 120 BPM octave bassline
    s3_roots = [
        (6.50, "C3"), (7.00, "C3"), (7.50, "F2"), (8.00, "G2"),
        (8.50, "D3"), (9.00, "G2"), (9.50, "F2"), (10.00, "C3"),
        (10.50, "D3"), (11.00, "G2"),
    ]
    for bt, root in s3_roots:
        hz = n2hz(root)
        _add_at(mix, bt, synth_triangle(hz, 0.21), 0.40)
        _add_at(mix, bt + 0.25, synth_triangle(hz * 2.0, 0.19), 0.32)

    # Full 120 BPM Drums + Synchronized Jump/Land/Spin SFX on every beat (beats 13..22)
    for idx, b in enumerate(range(13, 23)):
        bt = b * BEAT_SEC
        # Drums
        _add_at(mix, bt, synth_kick(), 0.56)
        if b % 2 == 0:
            _add_at(mix, bt, synth_snare(rng), 0.46)
        _add_at(mix, bt, synth_hihat(rng), 0.24)
        _add_at(mix, bt + 0.25, synth_hihat(rng, open_hat=(idx % 4 == 3)), 0.26)

        # Action SFX matched to Huhu's 6-frame beat cycle!
        # beat_f == 0 -> Landing squash 'bop!'
        _add_at(mix, bt, sfx_landing_bop(), 0.24)
        # beat_f == 1 (+1/12s = +0.083s) -> Explosive jump launch 'whoop!'
        _add_at(mix, bt + 1.0 / FPS, sfx_jump_whoop(0.13), 0.20)
        # Odd beats -> 360° mid-air spin 'whirrr!'
        if idx % 2 == 1:
            _add_at(mix, bt + 2.0 / FPS, sfx_spin_twirl(0.20), 0.20)

    # Extra energetic snare fill right before Scene 4 cut (11.125s - 11.375s)
    for ft in (11.125, 11.25, 11.375):
        _add_at(mix, ft, synth_snare(rng, 0.12), 0.36)

    # Pop-in text dings locked to exact appearance frames in Scene 3!
    text_pop_events = [
        (78, "C6"),  # 軟！
        (84, "D6"),  # 綿！
        (90, "E6"),  # Ｑ！
        (96, "G6"),  # 彈！
        (102, "A6"), # ㄅㄛㄅㄛ彈跳！
        (108, "G6"), # 超Ｑ超軟綿！
        (114, "C7"), # 一口就超好睡！
        (120, "A6"), # 軟綿綿 彈進夢鄉！
    ]
    for fidx, nt in text_pop_events:
        _add_at(mix, fidx / FPS, sfx_pop_ding(nt, 0.13), 0.24)

    # =========================================================================
    # SCENE 4 (11.5s - 15.0s, Beats 23 - 29): Packshot Finale + Brand Logo Chime!
    # =========================================================================
    # 11.50s (Frame 138): Heavy VHS scene-cut static + crash!
    _add_at(mix, 11.50, sfx_vhs_cut_burst(rng, 0.16), 0.36)
    _add_at(mix, 11.50, synth_crash(rng, 0.60), 0.38)

    # Finale jingle cadence (11.5s - 13.5s)
    s4_lead = [
        (11.50, 0.22, "C6"), (11.75, 0.22, "G5"),
        (12.00, 0.22, "A5"), (12.25, 0.22, "G5"),
        (12.50, 0.22, "E5"), (12.75, 0.22, "D5"),
        (13.00, 0.42, "C5"),
    ]
    for st, dur, note in s4_lead:
        _add_at(mix, st, synth_pulse(n2hz(note), dur, duty=0.50, vibrato_hz=6.0, vibrato_cents=10.0), 0.38)

    s4_bass = [
        (11.50, "C3"), (11.75, "C4"), (12.00, "F2"), (12.25, "F3"),
        (12.50, "G2"), (12.75, "G3"), (13.00, "C3"),
    ]
    for st, note in s4_bass:
        _add_at(mix, st, synth_triangle(n2hz(note), 0.22 if st < 13.0 else 0.45), 0.38)

    for b in range(23, 27):  # 11.5s, 12.0s, 12.5s, 13.0s
        bt = b * BEAT_SEC
        _add_at(mix, bt, synth_kick(), 0.54)
        if b in (24, 26):
            _add_at(mix, bt, synth_snare(rng), 0.44)
        _add_at(mix, bt, synth_hihat(rng), 0.24)
        if b < 26:
            _add_at(mix, bt + 0.25, synth_hihat(rng), 0.22)

    # Ending UI element pop SFX (Logo F140, 新上市 F144, 睡前來一顆 F148)
    _add_at(mix, 140 / FPS, sfx_pop_ding("E6", 0.14), 0.28)
    _add_at(mix, 144 / FPS, sfx_pop_ding("G6", 0.16), 0.34)
    _add_at(mix, 148 / FPS, sfx_boing(220.0, 540.0, 0.22), 0.32)

    # Iconic 90s 4-note brand tag chime: "啵-啵-雲-朵!" (13.50s - 14.85s)
    chime_notes = [
        (13.50, 0.20, "C5"),
        (13.72, 0.20, "E5"),
        (13.94, 0.20, "G5"),
        (14.16, 0.72, "C6"),
    ]
    for st, dur, nt in chime_notes:
        hz = n2hz(nt)
        _add_at(mix, st, synth_pulse(hz, dur, duty=0.25, attack=0.004, decay=0.08, sustain=0.55, release=0.14), 0.32)
        # Sparkling bell harmonic
        _add_at(mix, st, synth_pulse(hz * 2.0, dur * 0.85, duty=0.5, attack=0.003, decay=0.08, sustain=0.25, release=0.12), 0.14)
    # Warm celebratory final C-major chord pad under final chime (14.16s - 14.92s)
    for nt in ("C3", "G3", "C4", "E4", "G4"):
        _add_at(mix, 14.16, synth_pulse(n2hz(nt), 0.76, duty=0.5, attack=0.015, decay=0.12, sustain=0.5, release=0.22), 0.13)
    _add_at(mix, 14.16, synth_kick(0.24), 0.45)

    # =========================================================================
    # APPLY CASSETTE / VHS TAPE TEXTURE!
    # =========================================================================
    final_sig = apply_cassette_tape_texture(mix, rng)

    pcm16 = np.clip(final_sig * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm16.tobytes())

    print(f"Synthesized audio: {wav_path} ({len(pcm16) / SR:.2f}s @ {SR} Hz)")
