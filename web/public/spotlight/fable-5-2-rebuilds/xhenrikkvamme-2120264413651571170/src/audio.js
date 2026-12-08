/* ==========================================================================
   AETHER — Procedural Web Audio Generative Cosmic Soundscape
   ========================================================================== */

window.AetherAudio = (function () {
  'use strict';

  function createAudioEngine() {
    let ctx = null;
    let masterGain = null;
    let filter = null;
    let subOsc = null;
    let subGain = null;
    let padOscs = [];
    let noiseGain = null;
    let enabled = false;

    // Open celestial harmonic frequencies per scene (Hz)
    const SCENE_CHORDS = {
      system:    [65.41, 130.81, 196.00, 293.66], // C2, C3, G3, D4 (open luminous fifth+ninth)
      blackhole: [41.20,  82.41, 123.47, 155.56], // E1, E2, B2, D#3 (deep ominous gravitational resonance)
      nebula:    [55.00, 164.81, 220.00, 329.63], // A1, E3, A3, E4 (ethereal warm shimmer)
      galaxy:    [58.27, 116.54, 174.61, 261.63], // Bb1, Bb2, F3, C4 (majestic orchestral fifth)
      cosmicweb: [49.00, 146.83, 220.00, 293.66], // G1, D3, A3, D4 (vast crystalline emptiness)
      bigbang:   [73.42, 146.83, 220.00, 329.63], // D2, D3, A3, E4 (radiant harmonic expansion)
    };

    function init() {
      if (ctx) return;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;

      ctx = new AudioCtx();
      masterGain = ctx.createGain();
      masterGain.gain.value = 0.0;
      masterGain.connect(ctx.destination);

      filter = ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = 540;
      filter.Q.value = 1.4;
      filter.connect(masterGain);

      // Deep gravitational sub-bass drone
      subOsc = ctx.createOscillator();
      subOsc.type = 'sine';
      subOsc.frequency.value = 48;
      subGain = ctx.createGain();
      subGain.gain.value = 0.24;
      subOsc.connect(subGain);
      subGain.connect(masterGain);
      subOsc.start();

      // 4 detuned ethereal cosmic pad voices
      const baseChord = SCENE_CHORDS.system;
      for (let i = 0; i < 4; i++) {
        const osc = ctx.createOscillator();
        osc.type = i % 2 === 0 ? 'triangle' : 'sine';
        osc.frequency.value = baseChord[i];
        osc.detune.value = (i - 1.5) * 4.5;

        const g = ctx.createGain();
        g.gain.value = i === 0 ? 0.14 : 0.085;
        osc.connect(g);
        g.connect(filter);
        osc.start();
        padOscs.push(osc);
      }

      // Soft filtered brown-noise solar wind wash
      const bufSize = ctx.sampleRate * 3;
      const noiseBuf = ctx.createBuffer(1, bufSize, ctx.sampleRate);
      const data = noiseBuf.getChannelData(0);
      let last = 0;
      for (let i = 0; i < bufSize; i++) {
        const white = Math.random() * 2 - 1;
        last = (last + 0.02 * white) / 1.02;
        data[i] = last * 2.5;
      }
      const noiseSrc = ctx.createBufferSource();
      noiseSrc.buffer = noiseBuf;
      noiseSrc.loop = true;

      const noiseFilter = ctx.createBiquadFilter();
      noiseFilter.type = 'bandpass';
      noiseFilter.frequency.value = 320;
      noiseFilter.Q.value = 0.9;

      noiseGain = ctx.createGain();
      noiseGain.gain.value = 0.07;

      noiseSrc.connect(noiseFilter);
      noiseFilter.connect(noiseGain);
      noiseGain.connect(masterGain);
      noiseSrc.start();
    }

    function toggle() {
      init();
      if (!ctx) return false;
      if (ctx.state === 'suspended') {
        ctx.resume().catch(() => {});
      }
      enabled = !enabled;
      const now = ctx.currentTime;
      masterGain.gain.cancelScheduledValues(now);
      masterGain.gain.setTargetAtTime(enabled ? 0.28 : 0.0, now, 0.35);
      return enabled;
    }

    function update(sceneId, camDist) {
      if (!ctx || !enabled) return;
      const now = ctx.currentTime;
      const chord = SCENE_CHORDS[sceneId] || SCENE_CHORDS.system;

      for (let i = 0; i < padOscs.length; i++) {
        padOscs[i].frequency.setTargetAtTime(chord[i], now, 1.1);
      }

      const subFreq = sceneId === 'blackhole' ? 36.7 : sceneId === 'cosmicweb' ? 43.6 : 55.0;
      subOsc.frequency.setTargetAtTime(subFreq, now, 0.9);

      // Proximity to center opens filter slightly & boosts sub-bass resonance near black hole
      const proximity = Math.max(0, Math.min(1, 1.0 - camDist / 90.0));
      const cutoff = 340 + proximity * 640;
      filter.frequency.setTargetAtTime(cutoff, now, 0.4);
      subGain.gain.setTargetAtTime(sceneId === 'blackhole' ? 0.34 : 0.16 + proximity * 0.12, now, 0.5);
    }

    function playWarpChime() {
      if (!ctx || !enabled) return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(320, now);
      osc.frequency.exponentialRampToValueAtTime(640, now + 0.55);
      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(0.11, now + 0.08);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.75);
      osc.connect(g);
      g.connect(masterGain);
      osc.start(now);
      osc.stop(now + 0.8);
    }

    function playSupernovaBoom() {
      if (!ctx || !enabled) return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(115, now);
      osc.frequency.exponentialRampToValueAtTime(24, now + 1.8);
      g.gain.setValueAtTime(0.001, now);
      g.gain.linearRampToValueAtTime(0.45, now + 0.05);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 2.2);
      osc.connect(g);
      g.connect(masterGain);
      osc.start(now);
      osc.stop(now + 2.3);
    }

    return {
      toggle,
      update,
      playWarpChime,
      playSupernovaBoom,
      isEnabled: () => enabled,
    };
  }

  return { createAudioEngine };
})();
