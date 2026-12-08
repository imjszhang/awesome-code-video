(function () {
  'use strict';

  const UOL = (window.UpOverLava = window.UpOverLava || {});

  class SoundEngine {
    constructor() {
      this.ctx = null;
      this.masterGain = null;
      this.musicGain = null;
      this.sfxGain = null;
      this.noiseBuffer = null;
      this.muted = false;
      this.initialized = false;

      // Procedural upbeat adventure waltz/galop loop state
      this.musicRunning = false;
      this.musicStep = 0;
      this.musicTimer = 0;
      this.tempoFactor = 1.0;
      this.dangerLevel = 0;
      this.creakCooldown = 0;
    }

    init() {
      if (this.initialized) {
        if (this.ctx && this.ctx.state === 'suspended') {
          this.ctx.resume().catch(() => {});
        }
        return;
      }
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;

      try {
        this.ctx = new AudioCtx();
        this.masterGain = this.ctx.createGain();
        this.masterGain.gain.value = this.muted ? 0 : 0.72;
        this.masterGain.connect(this.ctx.destination);

        this.sfxGain = this.ctx.createGain();
        this.sfxGain.gain.value = 0.9;
        this.sfxGain.connect(this.masterGain);

        this.musicGain = this.ctx.createGain();
        this.musicGain.gain.value = 0.28;
        this.musicGain.connect(this.masterGain);

        // Pre-bake white noise buffer for pops, whooshes, lava sizzles
        const sr = this.ctx.sampleRate;
        const len = sr * 1.5;
        this.noiseBuffer = this.ctx.createBuffer(1, len, sr);
        const data = this.noiseBuffer.getChannelData(0);
        for (let i = 0; i < len; i++) {
          data[i] = Math.random() * 2 - 1;
        }
        this.initialized = true;
      } catch (e) {
        // Ignore if audio context cannot be created in headless mode
      }
    }

    toggleMute() {
      this.muted = !this.muted;
      if (this.masterGain && this.ctx) {
        this.masterGain.gain.setTargetAtTime(this.muted ? 0 : 0.72, this.ctx.currentTime, 0.03);
      }
      return this.muted;
    }

    setMusicActive(active) {
      this.musicRunning = active;
      if (!active) this.musicStep = 0;
    }

    updateMusic(dt, tempoFactor, dangerLevel) {
      this.tempoFactor = tempoFactor || 1.0;
      this.dangerLevel = dangerLevel || 0;
      if (this.creakCooldown > 0) this.creakCooldown -= dt;

      if (!this.initialized || !this.ctx || this.muted || !this.musicRunning) return;
      if (this.ctx.state !== 'running') return;

      // Playful Up-inspired jaunty 3/4 -> lively adventure pizzicato & marimba motif
      const stepDur = 0.175 / UOL.clamp(this.tempoFactor, 0.9, 1.38);
      this.musicTimer += dt;
      if (this.musicTimer < stepDur) return;
      this.musicTimer -= stepDur;

      const t = this.ctx.currentTime + 0.01;
      const step = this.musicStep % 24;
      this.musicStep++;

      // Bouncy waltz bass (oom-pah-pah feel) in F major / D minor adventure colors
      const bassPattern = [
        174.61, 0, 261.63, 220.0, 0, 261.63, // F
        146.83, 0, 220.0,  196.0, 0, 220.0,  // Dm
        116.54, 0, 174.61, 146.83, 0, 174.61,// Bb
        130.81, 0, 196.0,  164.81, 0, 196.0, // C7
      ];
      // Playful marimba/celesta melody
      const melodyPattern = [
        523.25, 0, 659.25, 698.46, 0, 587.33,
        523.25, 0, 440.0,  587.33, 0, 0,
        466.16, 0, 587.33, 698.46, 659.25, 587.33,
        523.25, 0, 587.33, 659.25, 0, 783.99,
      ];

      const bassFreq = bassPattern[step];
      if (bassFreq) {
        const isDownbeat = step % 6 === 0;
        this._playMusicNote(bassFreq, t, isDownbeat ? 0.14 : 0.09, 'triangle', isDownbeat ? 0.34 : 0.18);
      }

      const melFreq = melodyPattern[step];
      if (melFreq) {
        this._playMusicNote(melFreq, t, 0.15, 'sine', 0.22);
        this._playMusicNote(melFreq * 2, t, 0.07, 'triangle', 0.06);
      }

      // Subtle bongo / shaker pulse when intense
      if (step % 3 === 0 || (this.tempoFactor > 1.1 && step % 3 === 2)) {
        this._playSoftPerc(t, step % 6 === 0 ? 0.14 : 0.07);
      }
    }

    _playMusicNote(freq, startTime, duration, type, vol) {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, startTime);
      gain.gain.setValueAtTime(0.001, startTime);
      gain.gain.linearRampToValueAtTime(vol, startTime + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0008, startTime + duration);
      osc.connect(gain);
      gain.connect(this.musicGain);
      osc.start(startTime);
      osc.stop(startTime + duration + 0.02);
    }

    _playSoftPerc(startTime, vol) {
      if (!this.noiseBuffer) return;
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'bandpass';
      filter.frequency.value = 1800 + Math.random() * 600;
      filter.Q.value = 2.5;
      const gain = this.ctx.createGain();
      gain.gain.setValueAtTime(vol, startTime);
      gain.gain.exponentialRampToValueAtTime(0.001, startTime + 0.035);
      src.connect(filter);
      filter.connect(gain);
      gain.connect(this.musicGain);
      src.start(startTime, Math.random() * 0.5, 0.05);
    }

    // Crisp, realistic latex balloon POP!
    playPop(pitchScale = 1) {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      // 1. Sharp broadband transient crack
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const hp = this.ctx.createBiquadFilter();
      hp.type = 'bandpass';
      hp.frequency.setValueAtTime(2200 * pitchScale, t);
      hp.Q.value = 0.85;

      const nGain = this.ctx.createGain();
      nGain.gain.setValueAtTime(0.75, t);
      nGain.gain.exponentialRampToValueAtTime(0.001, t + 0.065);
      src.connect(hp);
      hp.connect(nGain);
      nGain.connect(this.sfxGain);
      src.start(t, Math.random() * 0.5, 0.08);

      // 2. Resonant air-snap body
      const osc = this.ctx.createOscillator();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(420 * pitchScale, t);
      osc.frequency.exponentialRampToValueAtTime(70, t + 0.055);
      const oGain = this.ctx.createGain();
      oGain.gain.setValueAtTime(0.55, t);
      oGain.gain.exponentialRampToValueAtTime(0.001, t + 0.06);
      osc.connect(oGain);
      oGain.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.07);
    }

    // Helium inflate: airy puff + playful upward rubber bloop!
    playInflate(hasBalloon = true) {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      // Helium hiss
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const bp = this.ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.setValueAtTime(1400, t);
      bp.frequency.exponentialRampToValueAtTime(3400, t + 0.11);
      bp.Q.value = 2.0;

      const ng = this.ctx.createGain();
      ng.gain.setValueAtTime(0.22, t);
      ng.gain.exponentialRampToValueAtTime(0.001, t + 0.13);
      src.connect(bp);
      bp.connect(ng);
      ng.connect(this.sfxGain);
      src.start(t, Math.random() * 0.5, 0.15);

      // Bouncy inflate pitch rise
      const osc = this.ctx.createOscillator();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(hasBalloon ? 270 : 190, t);
      osc.frequency.exponentialRampToValueAtTime(hasBalloon ? 640 : 310, t + 0.12);
      const og = this.ctx.createGain();
      og.gain.setValueAtTime(hasBalloon ? 0.28 : 0.15, t);
      og.gain.exponentialRampToValueAtTime(0.001, t + 0.14);
      osc.connect(og);
      og.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.15);
    }

    // Musical ascending chime when catching stray balloons / pickups
    playCatch(combo = 1, isSpecial = false) {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;
      const pentatonic = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5, 1174.66, 1318.5];
      const base = pentatonic[Math.min(combo - 1, pentatonic.length - 1)];

      const notes = isSpecial ? [base, base * 1.25, base * 1.5] : [base, base * 1.25];
      notes.forEach((f, idx) => {
        const st = t + idx * 0.048;
        const osc = this.ctx.createOscillator();
        osc.type = isSpecial ? 'triangle' : 'sine';
        osc.frequency.setValueAtTime(f, st);
        const g = this.ctx.createGain();
        g.gain.setValueAtTime(0.001, st);
        g.gain.linearRampToValueAtTime(isSpecial ? 0.34 : 0.26, st + 0.01);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.22);
        osc.connect(g);
        g.connect(this.sfxGain);
        osc.start(st);
        osc.stop(st + 0.24);
      });
    }

    // Toss heavy furniture out the door!
    playFurnitureDrop() {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      // Wooden door kick + comic descending slide whistle
      const osc = this.ctx.createOscillator();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(520, t);
      osc.frequency.exponentialRampToValueAtTime(145, t + 0.26);
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.32, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.28);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.3);

      // Upward house buoyancy lift whoosh
      const lift = this.ctx.createOscillator();
      lift.type = 'sine';
      lift.frequency.setValueAtTime(200, t);
      lift.frequency.exponentialRampToValueAtTime(480, t + 0.14);
      const lg = this.ctx.createGain();
      lg.gain.setValueAtTime(0.2, t);
      lg.gain.exponentialRampToValueAtTime(0.001, t + 0.16);
      lift.connect(lg);
      lg.connect(this.sfxGain);
      lift.start(t);
      lift.stop(t + 0.17);
    }

    // Direct furniture SMASH on a hazard or geyser!
    playSmash(isBig = false) {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      // Punchy wooden/brass KA-BONK!
      const osc = this.ctx.createOscillator();
      osc.type = 'square';
      osc.frequency.setValueAtTime(isBig ? 280 : 340, t);
      osc.frequency.exponentialRampToValueAtTime(65, t + 0.16);
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.38, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.18);
      osc.connect(g);
      g.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.19);

      // Bright celebratory ding
      const ding = this.ctx.createOscillator();
      ding.type = 'triangle';
      ding.frequency.setValueAtTime(isBig ? 880 : 740, t + 0.03);
      ding.frequency.exponentialRampToValueAtTime(isBig ? 1320 : 1046, t + 0.2);
      const dg = this.ctx.createGain();
      dg.gain.setValueAtTime(0.28, t + 0.03);
      dg.gain.exponentialRampToValueAtTime(0.001, t + 0.25);
      ding.connect(dg);
      dg.connect(this.sfxGain);
      ding.start(t + 0.03);
      ding.stop(t + 0.27);
    }

    // Molten lava splash & sizzle
    playLavaSplash(intensity = 0.5) {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      // Sizzle noise
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const bp = this.ctx.createBiquadFilter();
      bp.type = 'highpass';
      bp.frequency.setValueAtTime(1600, t);
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.24 * intensity, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.34);
      src.connect(bp);
      bp.connect(g);
      g.connect(this.sfxGain);
      src.start(t, Math.random() * 0.5, 0.38);

      // Deep magma bloop
      const osc = this.ctx.createOscillator();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(115, t);
      osc.frequency.exponentialRampToValueAtTime(52, t + 0.22);
      const og = this.ctx.createGain();
      og.gain.setValueAtTime(0.32 * intensity, t);
      og.gain.exponentialRampToValueAtTime(0.001, t + 0.24);
      osc.connect(og);
      og.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.26);
    }

    // House body hit / wood rattle
    playHouseHit() {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;

      const osc = this.ctx.createOscillator();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(155, t);
      osc.frequency.exponentialRampToValueAtTime(48, t + 0.22);
      const lp = this.ctx.createBiquadFilter();
      lp.type = 'lowpass';
      lp.frequency.value = 520;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.48, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.25);
      osc.connect(lp);
      lp.connect(g);
      g.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.27);

      this.playPop(0.85);
    }

    // Geyser eruption roar
    playGeyserRoar() {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;
      const src = this.ctx.createBufferSource();
      src.buffer = this.noiseBuffer;
      const bp = this.ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.setValueAtTime(340, t);
      bp.frequency.exponentialRampToValueAtTime(920, t + 0.35);
      bp.Q.value = 1.2;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.01, t);
      g.gain.linearRampToValueAtTime(0.32, t + 0.08);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.55);
      src.connect(bp);
      bp.connect(g);
      g.connect(this.sfxGain);
      src.start(t, Math.random() * 0.5, 0.6);
    }

    // Frost shield absorb sound
    playShieldBlock() {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;
      [987.77, 1318.5, 1567.98].forEach((f, i) => {
        const osc = this.ctx.createOscillator();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(f, t + i * 0.03);
        const g = this.ctx.createGain();
        g.gain.setValueAtTime(0.22, t + i * 0.03);
        g.gain.exponentialRampToValueAtTime(0.001, t + i * 0.03 + 0.22);
        osc.connect(g);
        g.connect(this.sfxGain);
        osc.start(t + i * 0.03);
        osc.stop(t + i * 0.03 + 0.24);
      });
    }

    // Creaking wooden warning when dangerously low on balloons
    playCreakWarning() {
      if (!this.initialized || this.muted || this.creakCooldown > 0) return;
      this.creakCooldown = 1.15;
      const t = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(195, t);
      osc.frequency.linearRampToValueAtTime(245, t + 0.14);
      osc.frequency.linearRampToValueAtTime(175, t + 0.26);
      const bp = this.ctx.createBiquadFilter();
      bp.type = 'bandpass';
      bp.frequency.value = 600;
      bp.Q.value = 4;
      const g = this.ctx.createGain();
      g.gain.setValueAtTime(0.11, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.28);
      osc.connect(bp);
      bp.connect(g);
      g.connect(this.sfxGain);
      osc.start(t);
      osc.stop(t + 0.3);
    }

    // Zone transition fanfare
    playZoneUp() {
      if (!this.initialized || this.muted) return;
      const t = this.ctx.currentTime;
      [392.0, 493.88, 587.33, 783.99].forEach((f, i) => {
        const st = t + i * 0.075;
        const osc = this.ctx.createOscillator();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(f, st);
        const g = this.ctx.createGain();
        g.gain.setValueAtTime(0.22, st);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.36);
        osc.connect(g);
        g.connect(this.sfxGain);
        osc.start(st);
        osc.stop(st + 0.38);
      });
    }

    // Dramatic plunge into lava
    playGameOver() {
      if (!this.initialized || this.muted) return;
      this.playLavaSplash(1.4);
      const t = this.ctx.currentTime;
      [392.0, 349.23, 311.13, 261.63].forEach((f, i) => {
        const st = t + i * 0.12;
        const osc = this.ctx.createOscillator();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(f, st);
        const g = this.ctx.createGain();
        g.gain.setValueAtTime(0.26, st);
        g.gain.exponentialRampToValueAtTime(0.001, st + 0.42);
        osc.connect(g);
        g.connect(this.sfxGain);
        osc.start(st);
        osc.stop(st + 0.45);
      });
    }
  }

  UOL.SoundEngine = SoundEngine;
})();
