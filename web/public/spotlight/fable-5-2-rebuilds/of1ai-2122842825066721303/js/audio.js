/* ==========================================================================
   PRISMA — Crystalline Web Audio Engine
   Additive glass-armonica synthesis, cathedral convolution reverb,
   ambient celestial drone, and real-time energy telemetry.
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  class CrystalAudioEngine {
    constructor() {
      this.ctx = null;
      this.master = null;
      this.dryBus = null;
      this.wetBus = null;
      this.reverb = null;
      this.analyser = null;
      this.freqData = null;
      this.ambientEnabled = false;
      this.unlocked = false;
      this.padNodes = null;
      this.padGain = null;
      this.listeners = new Set();
    }

    init() {
      if (this.ctx) return true;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return false;

      try {
        const ctx = new AudioCtx();
        this.ctx = ctx;

        // Soft mastering compressor to prevent clipping during rich chords
        const comp = ctx.createDynamicsCompressor();
        comp.threshold.value = -16;
        comp.knee.value = 24;
        comp.ratio.value = 4;
        comp.attack.value = 0.008;
        comp.release.value = 0.22;

        const master = ctx.createGain();
        master.gain.value = 0.52;

        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.84;

        const dryBus = ctx.createGain();
        dryBus.gain.value = 0.72;

        const wetBus = ctx.createGain();
        wetBus.gain.value = 0.44;

        const reverb = ctx.createConvolver();
        reverb.buffer = this._createCathedralImpulse(ctx, 3.1, 2.7);

        dryBus.connect(comp);
        wetBus.connect(reverb);
        reverb.connect(comp);
        comp.connect(master);
        master.connect(analyser);
        analyser.connect(ctx.destination);

        this.master = master;
        this.dryBus = dryBus;
        this.wetBus = wetBus;
        this.reverb = reverb;
        this.analyser = analyser;
        this.freqData = new Uint8Array(analyser.frequencyBinCount);
        return true;
      } catch (err) {
        return false;
      }
    }

    _createCathedralImpulse(ctx, duration, decay) {
      const rate = ctx.sampleRate;
      const length = Math.floor(rate * duration);
      const impulse = ctx.createBuffer(2, length, rate);

      for (let ch = 0; ch < 2; ch++) {
        const data = impulse.getChannelData(ch);
        let lp = 0;
        for (let i = 0; i < length; i++) {
          const t = i / length;
          // Smooth swell-in then silky exponential tail
          const env = Math.min(1, i / (rate * 0.025)) * Math.pow(1 - t, decay);
          const white = Math.random() * 2 - 1;
          // Soft lowpass for warm crystal air without harsh hiss
          lp = lp * 0.62 + white * 0.38;
          // Subtle stereo shimmer modulation
          const shimmer = 0.85 + 0.15 * Math.sin(t * 28 + ch * 1.4);
          data[i] = lp * env * shimmer;
        }
      }
      return impulse;
    }

    async ensureUnlocked() {
      if (!this.init()) return false;
      if (this.ctx.state === 'suspended') {
        try {
          await this.ctx.resume();
        } catch (e) {
          return false;
        }
      }
      this.unlocked = this.ctx.state === 'running';
      return this.unlocked;
    }

    async setAmbient(enabled) {
      if (enabled) {
        const ok = await this.ensureUnlocked();
        if (!ok) return false;
        this.ambientEnabled = true;
        this._startAmbientPad();
        this.playShimmerChord([261.63, 329.63, 392.0, 493.88, 587.33], 0.085);
      } else {
        this.ambientEnabled = false;
        this._stopAmbientPad();
      }
      this._notify();
      return this.ambientEnabled;
    }

    async toggleAmbient() {
      return this.setAmbient(!this.ambientEnabled);
    }

    _startAmbientPad() {
      if (!this.ctx || this.padNodes) return;
      const ctx = this.ctx;
      const now = ctx.currentTime;

      const padGain = ctx.createGain();
      padGain.gain.setValueAtTime(0.0001, now);
      padGain.gain.exponentialRampToValueAtTime(0.095, now + 2.2);

      const filter = ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(920, now);
      filter.Q.value = 0.9;

      // Gentle breathing LFO on filter cutoff
      const lfo = ctx.createOscillator();
      const lfoGain = ctx.createGain();
      lfo.type = 'sine';
      lfo.frequency.value = 0.09;
      lfoGain.gain.value = 340;
      lfo.connect(lfoGain);
      lfoGain.connect(filter.frequency);
      lfo.start(now);

      // Celestial C-Lydian glassy triad + fifth harmonic
      const freqs = [130.81, 196.0, 261.63, 329.63, 370.0, 523.25];
      const oscs = freqs.map((f, idx) => {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = idx % 2 === 0 ? 'sine' : 'triangle';
        osc.frequency.value = f * (1 + (idx - 2.5) * 0.0009);
        g.gain.value = idx < 2 ? 0.22 : 0.11 / (1 + idx * 0.18);
        osc.connect(g);
        g.connect(filter);
        osc.start(now);
        return osc;
      });

      filter.connect(padGain);
      padGain.connect(this.dryBus);
      padGain.connect(this.wetBus);

      this.padGain = padGain;
      this.padNodes = { oscs, lfo, filter };
    }

    _stopAmbientPad() {
      if (!this.ctx || !this.padNodes || !this.padGain) return;
      const now = this.ctx.currentTime;
      const nodes = this.padNodes;
      const gain = this.padGain;
      this.padNodes = null;
      this.padGain = null;

      try {
        gain.gain.cancelScheduledValues(now);
        gain.gain.setValueAtTime(Math.max(0.0001, gain.gain.value), now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.85);
        setTimeout(() => {
          nodes.oscs.forEach((o) => {
            try { o.stop(); } catch (e) { /* noop */ }
          });
          try { nodes.lfo.stop(); } catch (e) { /* noop */ }
        }, 950);
      } catch (e) {
        /* noop */
      }
    }

    /**
     * Play a resonant quartz-crystal tone using additive inharmonic glass modes.
     */
    async playCrystalNote(freq, velocity = 0.34, pan = 0) {
      const ok = await this.ensureUnlocked();
      if (!ok || !this.ctx) return;

      const ctx = this.ctx;
      const now = ctx.currentTime;
      const vel = Math.max(0.04, Math.min(0.6, velocity));

      const voiceOut = ctx.createGain();
      voiceOut.gain.setValueAtTime(1, now);

      let destination = voiceOut;
      if (typeof ctx.createStereoPanner === 'function') {
        const panner = ctx.createStereoPanner();
        panner.pan.setValueAtTime(Math.max(-0.85, Math.min(0.85, pan)), now);
        voiceOut.connect(panner);
        panner.connect(this.dryBus);
        panner.connect(this.wetBus);
      } else {
        voiceOut.connect(this.dryBus);
        voiceOut.connect(this.wetBus);
      }

      // Quartz crystal modal partial ratios
      const partials = [
        { ratio: 1.0, amp: 1.0, decay: 2.55, type: 'sine' },
        { ratio: 2.0018, amp: 0.32, decay: 1.45, type: 'sine' },
        { ratio: 2.756, amp: 0.14, decay: 0.72, type: 'sine' },
        { ratio: 5.404, amp: 0.055, decay: 0.24, type: 'triangle' }
      ];

      partials.forEach((p) => {
        const partialFreq = freq * p.ratio;
        if (partialFreq > 15500) return;

        const osc = ctx.createOscillator();
        const env = ctx.createGain();
        osc.type = p.type;
        osc.frequency.setValueAtTime(partialFreq, now);

        const peak = vel * p.amp * 0.28;
        env.gain.setValueAtTime(0.0001, now);
        env.gain.linearRampToValueAtTime(peak, now + 0.007);
        env.gain.exponentialRampToValueAtTime(0.0001, now + p.decay);

        osc.connect(env);
        env.connect(destination);
        osc.start(now);
        osc.stop(now + p.decay + 0.05);
      });
    }

    /**
     * Arpeggiated celestial shimmer chord.
     */
    playShimmerChord(freqs, spacingSec = 0.075) {
      freqs.forEach((f, i) => {
        const pan = freqs.length > 1 ? (i / (freqs.length - 1)) * 1.3 - 0.65 : 0;
        setTimeout(() => {
          this.playCrystalNote(f, 0.26, pan);
        }, Math.round(i * spacingSec * 1000));
      });
    }

    /**
     * Subtle UI glint chime (fires only if ambient soundscape is already active).
     */
    playFacetGlint(stepIndex = 0) {
      if (!this.ambientEnabled || !this.ctx || this.ctx.state !== 'running') return;
      const scale = [523.25, 587.33, 659.25, 739.99, 783.99, 987.77, 1046.5];
      const freq = scale[Math.abs(stepIndex) % scale.length];
      this.playCrystalNote(freq, 0.13, (Math.random() - 0.5) * 0.6);
    }

    /**
     * Normalized live audio energy (0..1) for reactive visuals.
     */
    getEnergy() {
      if (!this.analyser || !this.freqData || !this.ctx || this.ctx.state !== 'running') {
        return 0;
      }
      this.analyser.getByteFrequencyData(this.freqData);
      let sum = 0;
      const bins = Math.min(48, this.freqData.length);
      for (let i = 0; i < bins; i++) {
        sum += this.freqData[i];
      }
      return Math.min(1, sum / (bins * 165));
    }

    onChange(fn) {
      this.listeners.add(fn);
      return () => this.listeners.delete(fn);
    }

    _notify() {
      this.listeners.forEach((fn) => fn(this.ambientEnabled));
    }
  }

  window.PRISMA.audio = new CrystalAudioEngine();
})();
