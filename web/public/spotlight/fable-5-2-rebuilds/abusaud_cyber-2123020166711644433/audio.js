(function () {
  "use strict";

  const root = (window.JellyOrange = window.JellyOrange || {});

  class JellyAudio {
    constructor() {
      this.ctx = null;
      this.enabled = true;
      this.lastPlayTime = 0;
    }

    ensureContext() {
      if (!this.enabled) return null;
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return null;
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    }

    setEnabled(flag) {
      this.enabled = Boolean(flag);
    }

    /**
     * Synthesizes a tactile, soft gelatin "wobble / boing / plop" sound.
     * @param {number} intensity 0.1..1.5
     * @param {"poke"|"drop"|"shake"|"release"} kind
     */
    playWobble(intensity = 0.7, kind = "poke") {
      if (!this.enabled) return;
      const nowMs = performance.now();
      if (nowMs - this.lastPlayTime < 65) return;
      this.lastPlayTime = nowMs;

      const ctx = this.ensureContext();
      if (!ctx) return;

      const t0 = ctx.currentTime;
      const amp = Math.max(0.08, Math.min(1.0, intensity)) * 0.16;

      // Base soft pitch-wobbling gelatin body oscillator
      const osc = ctx.createOscillator();
      const lfo = ctx.createOscillator();
      const lfoGain = ctx.createGain();
      const filter = ctx.createBiquadFilter();
      const gain = ctx.createGain();

      osc.type = "sine";
      lfo.type = "sine";

      const baseFreq =
        kind === "drop" ? 132 :
        kind === "shake" ? 164 :
        kind === "release" ? 196 : 178;

      const wobbleRate =
        kind === "drop" ? 11.5 :
        kind === "shake" ? 13.0 : 14.5;

      const duration =
        kind === "drop" ? 0.56 :
        kind === "shake" ? 0.44 : 0.36;

      osc.frequency.setValueAtTime(baseFreq * 0.78, t0);
      osc.frequency.exponentialRampToValueAtTime(baseFreq * 1.18, t0 + 0.045);
      osc.frequency.exponentialRampToValueAtTime(baseFreq * 0.96, t0 + duration);

      // Vibrato wobble that decays smoothly like gelatin damping
      lfo.frequency.setValueAtTime(wobbleRate, t0);
      lfoGain.gain.setValueAtTime(baseFreq * (0.26 * Math.min(1.2, intensity)), t0);
      lfoGain.gain.exponentialRampToValueAtTime(0.4, t0 + duration);

      filter.type = "lowpass";
      filter.frequency.setValueAtTime(860, t0);
      filter.frequency.exponentialRampToValueAtTime(280, t0 + duration);
      filter.Q.setValueAtTime(3.2, t0);

      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.linearRampToValueAtTime(amp, t0 + 0.014);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + duration);

      lfo.connect(lfoGain);
      lfoGain.connect(osc.frequency);
      osc.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);

      osc.start(t0);
      lfo.start(t0);
      osc.stop(t0 + duration + 0.02);
      lfo.stop(t0 + duration + 0.02);

      // Tiny wet transient bubble "plop" for drop or poke
      if (kind === "drop" || kind === "poke") {
        const popOsc = ctx.createOscillator();
        const popGain = ctx.createGain();
        popOsc.type = "triangle";
        const popStart = kind === "drop" ? 240 : 340;
        const popEnd = kind === "drop" ? 480 : 620;
        popOsc.frequency.setValueAtTime(popStart, t0);
        popOsc.frequency.exponentialRampToValueAtTime(popEnd, t0 + 0.032);

        popGain.gain.setValueAtTime(0.0001, t0);
        popGain.gain.linearRampToValueAtTime(amp * 0.42, t0 + 0.006);
        popGain.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.055);

        popOsc.connect(popGain);
        popGain.connect(ctx.destination);
        popOsc.start(t0);
        popOsc.stop(t0 + 0.065);
      }
    }
  }

  root.JellyAudio = JellyAudio;
})();
