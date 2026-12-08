(function (global) {
  'use strict';

  const Cozy = (global.CozyCorner = global.CozyCorner || {});

  // 100% Procedural Web Audio API cozy soundscape (zero external audio files)
  class CozyAudioEngine {
    constructor() {
      this.ctx = null;
      this.enabled = false;
      this.rainActive = false;
      this.masterGain = null;
      this.roomGain = null;
      this.rainGain = null;
      this.chordTimer = null;
    }

    init() {
      if (this.ctx) return;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;

      this.ctx = new AudioCtx();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = 0.0001;
      this.masterGain.connect(this.ctx.destination);

      // Build looped pink-ish noise buffer for warm room tone & soft rain
      const sr = this.ctx.sampleRate;
      const len = sr * 4;
      const noiseBuf = this.ctx.createBuffer(1, len, sr);
      const data = noiseBuf.getChannelData(0);
      let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
      for (let i = 0; i < len; i++) {
        const white = Math.random() * 2 - 1;
        b0 = 0.99886 * b0 + white * 0.0555179;
        b1 = 0.99332 * b1 + white * 0.0750759;
        b2 = 0.96900 * b2 + white * 0.1538520;
        b3 = 0.86650 * b3 + white * 0.3104856;
        b4 = 0.55000 * b4 + white * 0.5329522;
        b5 = -0.7616 * b5 - white * 0.0168980;
        data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.045;
        b6 = white * 0.115926;
      }
      this.noiseBuf = noiseBuf;

      // 1. Soft warm evening room hush (very low-passed pink noise)
      const roomSrc = this.ctx.createBufferSource();
      roomSrc.buffer = noiseBuf;
      roomSrc.loop = true;
      const roomFilter = this.ctx.createBiquadFilter();
      roomFilter.type = 'lowpass';
      roomFilter.frequency.value = 260;
      this.roomGain = this.ctx.createGain();
      this.roomGain.gain.value = 0.24;
      roomSrc.connect(roomFilter);
      roomFilter.connect(this.roomGain);
      this.roomGain.connect(this.masterGain);
      roomSrc.start();

      // 2. Gentle rain patter on windowpanes (bandpassed pink noise)
      const rainSrc = this.ctx.createBufferSource();
      rainSrc.buffer = noiseBuf;
      rainSrc.loop = true;
      const rainFilter = this.ctx.createBiquadFilter();
      rainFilter.type = 'bandpass';
      rainFilter.frequency.value = 1150;
      rainFilter.Q.value = 0.65;
      this.rainGain = this.ctx.createGain();
      this.rainGain.gain.value = 0.0001;
      rainSrc.connect(rainFilter);
      rainFilter.connect(this.rainGain);
      this.rainGain.connect(this.masterGain);
      rainSrc.start();

      // 3. Soft periodic warm lo-fi Rhodes chord swell
      this.scheduleWarmChord();
    }

    scheduleWarmChord() {
      if (this.chordTimer) clearInterval(this.chordTimer);
      const chords = [
        [261.63, 329.63, 392.0, 493.88], // Cmaj7
        [220.0, 261.63, 329.63, 392.0],  // Am7
        [174.61, 220.0, 261.63, 329.63], // Fmaj7
        [196.0, 246.94, 293.66, 392.0],  // G6
      ];
      let idx = 0;
      this.chordTimer = setInterval(() => {
        if (!this.enabled || !this.ctx || this.ctx.state !== 'running') return;
        this.playWarmChord(chords[idx % chords.length]);
        idx++;
      }, 7200);
    }

    playWarmChord(freqs) {
      if (!this.ctx || !this.enabled) return;
      const now = this.ctx.currentTime;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = 720;
      filter.connect(this.masterGain);

      freqs.forEach((f, i) => {
        const osc = this.ctx.createOscillator();
        osc.type = 'triangle';
        osc.frequency.value = f * 0.5; // mellow warm octave
        const g = this.ctx.createGain();
        const start = now + i * 0.08;
        g.gain.setValueAtTime(0.0001, start);
        g.gain.linearRampToValueAtTime(0.018, start + 1.4);
        g.gain.exponentialRampToValueAtTime(0.0001, start + 5.8);
        osc.connect(g);
        g.connect(filter);
        osc.start(start);
        osc.stop(start + 6.0);
      });
    }

    toggle() {
      this.init();
      if (!this.ctx) return false;
      this.enabled = !this.enabled;
      const now = this.ctx.currentTime;
      if (this.enabled) {
        if (this.ctx.state === 'suspended') this.ctx.resume();
        this.masterGain.gain.cancelScheduledValues(now);
        this.masterGain.gain.setTargetAtTime(0.62, now, 0.35);
        this.setRain(this.rainActive);
        this.playWarmChord([261.63, 329.63, 392.0, 493.88]);
      } else {
        this.masterGain.gain.cancelScheduledValues(now);
        this.masterGain.gain.setTargetAtTime(0.0001, now, 0.25);
      }
      return this.enabled;
    }

    setRain(on) {
      this.rainActive = on;
      if (!this.ctx || !this.rainGain) return;
      const now = this.ctx.currentTime;
      this.rainGain.gain.cancelScheduledValues(now);
      this.rainGain.gain.setTargetAtTime(on ? 0.52 : 0.0001, now, 0.45);
    }

    // Subtle crisp paper page-turn rustle
    playPageTurn() {
      if (!this.enabled || !this.ctx || !this.noiseBuf) return;
      const now = this.ctx.currentTime;
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuf;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'bandpass';
      filter.frequency.setValueAtTime(1400, now);
      filter.frequency.exponentialRampToValueAtTime(2600, now + 0.14);
      filter.Q.value = 1.4;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(0.18, now + 0.04);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.24);
      src.connect(filter);
      filter.connect(g);
      g.connect(this.masterGain);
      src.start(now, Math.random() * 2, 0.26);
    }

    // Soft brass pull-chain switch click
    playLampClick() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(920, now);
      osc.frequency.exponentialRampToValueAtTime(240, now + 0.03);
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.08, now);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.04);
      osc.connect(g);
      g.connect(this.masterGain);
      osc.start(now);
      osc.stop(now + 0.045);
    }

    // Gentle candle match/puff whisper
    playCandlePuff() {
      if (!this.enabled || !this.ctx || !this.noiseBuf) return;
      const now = this.ctx.currentTime;
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuf;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = 680;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(0.14, now + 0.04);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 0.28);
      src.connect(filter);
      filter.connect(g);
      g.connect(this.masterGain);
      src.start(now, 0.5, 0.3);
    }

    // Soft contented cat purr rumble
    playCatPurr() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      osc.type = 'sawtooth';
      osc.frequency.value = 26;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.value = 130;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(0.08, now + 0.35);
      g.gain.exponentialRampToValueAtTime(0.0001, now + 1.5);
      osc.connect(filter);
      filter.connect(g);
      g.connect(this.masterGain);
      osc.start(now);
      osc.stop(now + 1.6);
    }
  }

  Cozy.CozyAudioEngine = CozyAudioEngine;
})(window);
