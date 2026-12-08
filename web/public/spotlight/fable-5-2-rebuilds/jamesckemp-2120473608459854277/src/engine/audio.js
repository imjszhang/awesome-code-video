// ESCAPE 2: THE MERIDIAN SANCTUM — Procedural Web Audio Soundscape & Foley Synthesizer
(function (global) {
  'use strict';

  class SoundEngine {
    constructor() {
      this.ctx = null;
      this.master = null;
      this.ambientGain = null;
      this.sfxGain = null;
      this.muted = false;
      this.volume = 0.65;
      this.activeNodes = [];
      this.ambientTimer = null;
      this.currentLevel = 0;
      this.noiseBuffer = null;
    }

    init() {
      if (this.ctx) {
        if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
        return;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      this.ctx = new AC();
      this.master = this.ctx.createGain();
      this.master.gain.value = this.muted ? 0 : this.volume;
      this.master.connect(this.ctx.destination);

      this.ambientGain = this.ctx.createGain();
      this.ambientGain.gain.value = 0.34;
      this.ambientGain.connect(this.master);

      this.sfxGain = this.ctx.createGain();
      this.sfxGain.gain.value = 0.85;
      this.sfxGain.connect(this.master);

      // Shared 2-second filtered noise buffer
      const sr = this.ctx.sampleRate;
      const buf = this.ctx.createBuffer(1, sr * 2, sr);
      const data = buf.getChannelData(0);
      let b0 = 0, b1 = 0, b2 = 0;
      for (let i = 0; i < data.length; i++) {
        const w = Math.random() * 2 - 1;
        b0 = 0.997 * b0 + w * 0.029;
        b1 = 0.985 * b1 + w * 0.032;
        b2 = 0.950 * b2 + w * 0.048;
        data[i] = (b0 + b1 + b2 + w * 0.12) * 0.6;
      }
      this.noiseBuffer = buf;
    }

    setVolume(v) {
      this.volume = Math.max(0, Math.min(1, v));
      if (this.master && !this.muted) {
        this.master.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.04);
      }
    }

    setMuted(m) {
      this.muted = !!m;
      if (this.master) {
        this.master.gain.setTargetAtTime(this.muted ? 0 : this.volume, this.ctx.currentTime, 0.04);
      }
    }

    stopAmbient() {
      if (this.ambientTimer) {
        clearInterval(this.ambientTimer);
        this.ambientTimer = null;
      }
      for (const n of this.activeNodes) {
        try { n.stop(); } catch (_) {}
        try { n.disconnect(); } catch (_) {}
      }
      this.activeNodes = [];
    }

    startRoomAmbient(levelNum) {
      this.currentLevel = levelNum;
      this.init();
      if (!this.ctx) return;
      this.stopAmbient();

      const ctx = this.ctx;
      const now = ctx.currentTime;

      const addDrone = (freq, type, gainVal, filterFreq) => {
        const osc = ctx.createOscillator();
        const flt = ctx.createBiquadFilter();
        const g = ctx.createGain();
        osc.type = type;
        osc.frequency.value = freq;
        flt.type = 'lowpass';
        flt.frequency.value = filterFreq;
        g.gain.setValueAtTime(0.001, now);
        g.gain.linearRampToValueAtTime(gainVal, now + 1.5);
        osc.connect(flt).connect(g).connect(this.ambientGain);
        osc.start();
        this.activeNodes.push(osc, flt, g);
      };

      const addNoiseLoop = (filterType, freq, q, gainVal) => {
        const src = ctx.createBufferSource();
        src.buffer = this.noiseBuffer;
        src.loop = true;
        const flt = ctx.createBiquadFilter();
        flt.type = filterType;
        flt.frequency.value = freq;
        flt.Q.value = q;
        const g = ctx.createGain();
        g.gain.value = gainVal;
        src.connect(flt).connect(g).connect(this.ambientGain);
        src.start();
        this.activeNodes.push(src, flt, g);
      };

      if (levelNum === 1) {
        // Horologist's Study: warm hearth rumble + muffled rain + clock tick-tock
        addDrone(58, 'sine', 0.14, 180);
        addNoiseLoop('lowpass', 320, 0.8, 0.28);
        let tick = 0;
        this.ambientTimer = setInterval(() => {
          if (!this.ctx || this.ctx.state !== 'running') return;
          // Fireplace crackle burst occasionally
          if (Math.random() < 0.45) this._crackle();
          // Clock tick-tock every second
          this._clockTick(tick % 2 === 0);
          tick++;
        }, 950);
      } else if (levelNum === 2) {
        // Cryo-Optics Lab: 60Hz fluorescent hum + cryo cooling hiss
        addDrone(60, 'sawtooth', 0.045, 220);
        addDrone(120, 'sine', 0.06, 300);
        addNoiseLoop('bandpass', 1400, 1.8, 0.10);
      } else if (levelNum === 3) {
        // Celestial Observatory: cathedral harmonic fifth drone + dome wind
        addDrone(73.4, 'sine', 0.12, 260);   // D2
        addDrone(110.0, 'triangle', 0.07, 340); // A2
        addDrone(146.8, 'sine', 0.04, 480);  // D3
        addNoiseLoop('bandpass', 520, 2.2, 0.14);
      } else if (levelNum === 4) {
        // Sub-Level Core: quantum reactor pulse + bunker ventilation
        addDrone(46, 'sawtooth', 0.09, 140);
        addDrone(92.5, 'sine', 0.11, 240);
        addNoiseLoop('lowpass', 240, 1.0, 0.22);
        this.ambientTimer = setInterval(() => {
          if (!this.ctx || this.ctx.state !== 'running') return;
          this._corePulse();
        }, 2800);
      }
    }

    _crackle() {
      const ctx = this.ctx, t = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const flt = ctx.createBiquadFilter();
      flt.type = 'highpass'; flt.frequency.value = 2600;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.14, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.045);
      src.connect(flt).connect(g).connect(this.ambientGain);
      src.start(t, Math.random() * 1.5, 0.05);
    }

    _clockTick(high) {
      const ctx = this.ctx, t = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(high ? 1320 : 980, t);
      osc.frequency.exponentialRampToValueAtTime(220, t + 0.025);
      g.gain.setValueAtTime(0.09, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.03);
      osc.connect(g).connect(this.ambientGain);
      osc.start(t); osc.stop(t + 0.035);
    }

    _corePulse() {
      const ctx = this.ctx, t = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(110, t);
      osc.frequency.exponentialRampToValueAtTime(55, t + 0.7);
      g.gain.setValueAtTime(0.001, t);
      g.gain.linearRampToValueAtTime(0.16, t + 0.15);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.8);
      osc.connect(g).connect(this.ambientGain);
      osc.start(t); osc.stop(t + 0.85);
    }

    // --- TACTILE FOLEY & PUZZLE SFX ---
    playFootstep(levelNum = 1) {
      if (!this.ctx || this.ctx.state !== 'running') return;
      const ctx = this.ctx, t = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const flt = ctx.createBiquadFilter();
      const g = ctx.createGain();
      if (levelNum === 1) { // Wood thud
        flt.type = 'lowpass'; flt.frequency.value = 340 + Math.random() * 80;
        g.gain.setValueAtTime(0.18, t);
      } else if (levelNum === 2) { // Lab ceramic tap
        flt.type = 'bandpass'; flt.frequency.value = 920 + Math.random() * 140; flt.Q.value = 1.6;
        g.gain.setValueAtTime(0.13, t);
      } else if (levelNum === 3) { // Stone marble echo
        flt.type = 'bandpass'; flt.frequency.value = 640 + Math.random() * 100; flt.Q.value = 2.2;
        g.gain.setValueAtTime(0.15, t);
      } else { // Industrial steel clang
        flt.type = 'bandpass'; flt.frequency.value = 1350 + Math.random() * 200; flt.Q.value = 3.2;
        g.gain.setValueAtTime(0.16, t);
      }
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.085);
      src.connect(flt).connect(g).connect(this.sfxGain);
      src.start(t, Math.random(), 0.09);
    }

    playClick(pitch = 1.0) {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(860 * pitch, t);
      osc.frequency.exponentialRampToValueAtTime(190 * pitch, t + 0.045);
      g.gain.setValueAtTime(0.24, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.05);
      osc.connect(g).connect(this.sfxGain);
      osc.start(t); osc.stop(t + 0.055);
    }

    playGearTurn() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      for (let i = 0; i < 3; i++) {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(280 + i * 75, t + i * 0.032);
        osc.frequency.exponentialRampToValueAtTime(120, t + i * 0.032 + 0.04);
        g.gain.setValueAtTime(0.14, t + i * 0.032);
        g.gain.exponentialRampToValueAtTime(0.001, t + i * 0.032 + 0.045);
        osc.connect(g).connect(this.sfxGain);
        osc.start(t + i * 0.032); osc.stop(t + i * 0.032 + 0.05);
      }
    }

    playUnlock() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      // Heavy metallic clunk + resonant harmonic triad
      const clunk = ctx.createOscillator();
      const cg = ctx.createGain();
      clunk.type = 'square';
      clunk.frequency.setValueAtTime(155, t);
      clunk.frequency.exponentialRampToValueAtTime(52, t + 0.14);
      cg.gain.setValueAtTime(0.28, t);
      cg.gain.exponentialRampToValueAtTime(0.001, t + 0.16);
      clunk.connect(cg).connect(this.sfxGain);
      clunk.start(t); clunk.stop(t + 0.18);

      [440, 554.37, 659.25, 880].forEach((f, idx) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = f;
        const st = t + 0.09 + idx * 0.065;
        g.gain.setValueAtTime(0.001, st);
        g.gain.linearRampToValueAtTime(0.14, st + 0.03);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.65);
        osc.connect(g).connect(this.sfxGain);
        osc.start(st); osc.stop(st + 0.7);
      });
    }

    playError() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      [190, 155].forEach((f, idx) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.value = f;
        const st = t + idx * 0.11;
        g.gain.setValueAtTime(0.14, st);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.13);
        osc.connect(g).connect(this.sfxGain);
        osc.start(st); osc.stop(st + 0.15);
      });
    }

    playPickup() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      [587.3, 880].forEach((f, i) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = f;
        const st = t + i * 0.075;
        g.gain.setValueAtTime(0.18, st);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.28);
        osc.connect(g).connect(this.sfxGain);
        osc.start(st); osc.stop(st + 0.3);
      });
    }

    playBellChime() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      // Westminster-inspired resonant bell chime
      [329.6, 261.6, 293.7, 196.0].forEach((f, idx) => {
        const st = t + idx * 0.42;
        [1, 2.0, 2.76].forEach((mult, hi) => {
          const osc = ctx.createOscillator();
          const g = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.value = f * mult;
          g.gain.setValueAtTime(0.16 / (hi + 1), st);
          g.gain.exponentialRampToValueAtTime(0.0008, st + 1.4 / (hi + 1));
          osc.connect(g).connect(this.sfxGain);
          osc.start(st); osc.stop(st + 1.5);
        });
      });
    }

    playOrganPipe(freq) {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      [1, 2, 3].forEach((h, i) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = i === 0 ? 'triangle' : 'sine';
        osc.frequency.value = freq * h;
        g.gain.setValueAtTime(0.001, t);
        g.gain.linearRampToValueAtTime(0.18 / (i + 1), t + 0.06);
        g.gain.exponentialRampToValueAtTime(0.001, t + 1.15);
        osc.connect(g).connect(this.sfxGain);
        osc.start(t); osc.stop(t + 1.2);
      });
    }

    playSteamHiss() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const flt = ctx.createBiquadFilter();
      flt.type = 'bandpass'; flt.frequency.value = 2400; flt.Q.value = 0.8;
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.001, t);
      g.gain.linearRampToValueAtTime(0.28, t + 0.06);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.72);
      src.connect(flt).connect(g).connect(this.sfxGain);
      src.start(t, 0, 0.75);
    }

    playLaserPulse() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(420, t);
      osc.frequency.exponentialRampToValueAtTime(1260, t + 0.25);
      g.gain.setValueAtTime(0.16, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.35);
      osc.connect(g).connect(this.sfxGain);
      osc.start(t); osc.stop(t + 0.38);
    }

    playDoorOpen() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      const src = ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const flt = ctx.createBiquadFilter();
      flt.type = 'lowpass'; flt.frequency.setValueAtTime(180, t);
      flt.frequency.linearRampToValueAtTime(520, t + 0.7);
      const g = ctx.createGain();
      g.gain.setValueAtTime(0.32, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 1.15);
      src.connect(flt).connect(g).connect(this.sfxGain);
      src.start(t, 0, 1.2);
      this.playUnlock();
    }

    playVictoryChord() {
      this.init();
      if (!this.ctx) return;
      const ctx = this.ctx, t = ctx.currentTime;
      [261.63, 329.63, 392.00, 523.25, 659.25].forEach((f, i) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = i % 2 === 0 ? 'triangle' : 'sine';
        osc.frequency.value = f;
        const st = t + i * 0.11;
        g.gain.setValueAtTime(0.001, st);
        g.gain.linearRampToValueAtTime(0.14, st + 0.18);
        g.gain.exponentialRampToValueAtTime(0.001, st + 2.8);
        osc.connect(g).connect(this.sfxGain);
        osc.start(st); osc.stop(st + 2.9);
      });
    }
  }

  global.SoundEngine = SoundEngine;
})(typeof window !== 'undefined' ? window : globalThis);
