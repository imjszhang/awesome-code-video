/* ==========================================================================
   Procedural Web Audio Synthesizer — 4-Cyl Engine, Shifter Clunk, Grind & Bolt
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  class PowertrainAudio {
    constructor() {
      this.enabled = false;
      this.ctx = null;
      this.masterGain = null;
      this.engOsc1 = null;
      this.engOsc2 = null;
      this.engSub = null;
      this.engFilter = null;
      this.engGain = null;
      this.slipGain = null;
      this.slipFilter = null;
    }

    init() {
      if (this.ctx) return true;
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return false;

      try {
        this.ctx = new AudioCtx();
        this.masterGain = this.ctx.createGain();
        this.masterGain.gain.value = 0.0;
        this.masterGain.connect(this.ctx.destination);

        // Engine oscillator bank (4-cylinder firing harmonics)
        this.engFilter = this.ctx.createBiquadFilter();
        this.engFilter.type = 'lowpass';
        this.engFilter.frequency.value = 260;
        this.engFilter.Q.value = 2.4;

        this.engGain = this.ctx.createGain();
        this.engGain.gain.value = 0.001;

        this.engOsc1 = this.ctx.createOscillator();
        this.engOsc1.type = 'sawtooth';
        this.engOsc1.frequency.value = 30;

        this.engOsc2 = this.ctx.createOscillator();
        this.engOsc2.type = 'triangle';
        this.engOsc2.frequency.value = 60;

        this.engSub = this.ctx.createOscillator();
        this.engSub.type = 'sine';
        this.engSub.frequency.value = 15;

        const g1 = this.ctx.createGain();
        g1.gain.value = 0.42;
        const g2 = this.ctx.createGain();
        g2.gain.value = 0.34;
        const gSub = this.ctx.createGain();
        gSub.gain.value = 0.45;

        this.engOsc1.connect(g1).connect(this.engFilter);
        this.engOsc2.connect(g2).connect(this.engFilter);
        this.engSub.connect(gSub).connect(this.engFilter);
        this.engFilter.connect(this.engGain).connect(this.masterGain);

        this.engOsc1.start();
        this.engOsc2.start();
        this.engSub.start();

        // White noise source for clutch friction hiss / airflow
        const bufferSize = this.ctx.sampleRate * 2;
        const noiseBuf = this.ctx.createBuffer(1, bufferSize, this.ctx.sampleRate);
        const data = noiseBuf.getChannelData(0);
        for (let i = 0; i < bufferSize; i++) {
          data[i] = Math.random() * 2 - 1;
        }
        const noiseSrc = this.ctx.createBufferSource();
        noiseSrc.buffer = noiseBuf;
        noiseSrc.loop = true;

        this.slipFilter = this.ctx.createBiquadFilter();
        this.slipFilter.type = 'bandpass';
        this.slipFilter.frequency.value = 1350;
        this.slipFilter.Q.value = 1.6;

        this.slipGain = this.ctx.createGain();
        this.slipGain.gain.value = 0;

        noiseSrc.connect(this.slipFilter).connect(this.slipGain).connect(this.masterGain);
        noiseSrc.start();

        return true;
      } catch (_err) {
        this.ctx = null;
        return false;
      }
    }

    setEnabled(on) {
      if (on) {
        if (!this.init()) return false;
        if (this.ctx.state === 'suspended') {
          this.ctx.resume().catch(() => {});
        }
        this.enabled = true;
        this.masterGain.gain.setTargetAtTime(0.28, this.ctx.currentTime, 0.06);
      } else {
        this.enabled = false;
        if (this.ctx && this.masterGain) {
          this.masterGain.gain.setTargetAtTime(0.0, this.ctx.currentTime, 0.05);
        }
      }
      return this.enabled;
    }

    update(sim) {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const rpm = Math.max(0, sim.engineRpm);

      if (!sim.installed.engine || rpm < 60) {
        this.engGain.gain.setTargetAtTime(0.0001, now, 0.08);
        this.slipGain.gain.setTargetAtTime(0.0001, now, 0.06);
        return;
      }

      // 4-cylinder 4-stroke firing frequency = 2 firings per crank rev = RPM / 30 Hz
      const firingHz = Math.max(12, rpm / 30);
      this.engOsc1.frequency.setTargetAtTime(firingHz, now, 0.025);
      this.engOsc2.frequency.setTargetAtTime(firingHz * 2.0, now, 0.025);
      this.engSub.frequency.setTargetAtTime(firingHz * 0.5, now, 0.025);

      const load = sim.engineRunning ? (0.25 + sim.inputs.throttle * 0.75) : 0.14;
      const cutoff = 150 + (rpm / 6800) * 1450 + load * 420;
      this.engFilter.frequency.setTargetAtTime(cutoff, now, 0.03);

      const vol = sim.engineRunning
        ? 0.14 + load * 0.22 + (rpm / 6800) * 0.12
        : 0.08;
      this.engGain.gain.setTargetAtTime(sim.revLimiterActive ? vol * 0.35 : vol, now, 0.025);

      // Subtle clutch slip hiss when dissipating heat
      const slipLevel = Math.min(0.12, (sim.clutchHeatWatts / 12000) * 0.11);
      this.slipGain.gain.setTargetAtTime(slipLevel, now, 0.05);
    }

    playShiftClunk() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(210, now);
      osc.frequency.exponentialRampToValueAtTime(68, now + 0.075);
      gain.gain.setValueAtTime(0.32, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.085);
      osc.connect(gain).connect(this.masterGain);
      osc.start(now);
      osc.stop(now + 0.09);
    }

    playBoltInstall() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      // Crisp 3-click torque wrench / ratchet sound
      [0, 0.07, 0.15].forEach((offset, i) => {
        const osc = this.ctx.createOscillator();
        const gain = this.ctx.createGain();
        osc.type = 'square';
        osc.frequency.setValueAtTime(420 + i * 160, now + offset);
        osc.frequency.exponentialRampToValueAtTime(160, now + offset + 0.045);
        gain.gain.setValueAtTime(0.22, now + offset);
        gain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.05);
        osc.connect(gain).connect(this.masterGain);
        osc.start(now + offset);
        osc.stop(now + offset + 0.055);
      });
    }

    playGearGrind() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const mod = this.ctx.createOscillator();
      const modGain = this.ctx.createGain();
      const gain = this.ctx.createGain();

      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(175, now);
      osc.frequency.linearRampToValueAtTime(125, now + 0.34);

      mod.type = 'square';
      mod.frequency.setValueAtTime(52, now);
      modGain.gain.setValueAtTime(65, now);

      gain.gain.setValueAtTime(0.38, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.36);

      mod.connect(modGain).connect(osc.frequency);
      osc.connect(gain).connect(this.masterGain);

      osc.start(now);
      mod.start(now);
      osc.stop(now + 0.38);
      mod.stop(now + 0.38);
    }

    playStarterCrank() {
      if (!this.enabled || !this.ctx) return;
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const lfo = this.ctx.createOscillator();
      const lfoGain = this.ctx.createGain();
      const gain = this.ctx.createGain();

      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(86, now);
      lfo.type = 'sine';
      lfo.frequency.setValueAtTime(6.5, now);
      lfoGain.gain.setValueAtTime(18, now);

      gain.gain.setValueAtTime(0.24, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.52);

      lfo.connect(lfoGain).connect(osc.frequency);
      osc.connect(gain).connect(this.masterGain);
      osc.start(now);
      lfo.start(now);
      osc.stop(now + 0.54);
      lfo.stop(now + 0.54);
    }
  }

  NS.PowertrainAudio = PowertrainAudio;
})(window.ManualCar);
