/* ==========================================================================
   PRISMA — The Crystal Harp (Clavier à Lumières)
   Twelve beveled resonant crystal bars coupled to additive Web Audio
   quartz synthesis and a live harmonic standing-wave light visualizer.
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  const KEYS = ['A', 'S', 'D', 'F', 'G', 'H', 'J', 'K', 'L', ';', '\'', '↵'];
  const KEY_CODES = ['KeyA', 'KeyS', 'KeyD', 'KeyF', 'KeyG', 'KeyH', 'KeyJ', 'KeyK', 'KeyL', 'Semicolon', 'Quote', 'Enter'];

  // Visible spectrum colors & wavelengths across 12 resonant bars
  const SPECTRUM = [
    { nm: 650, color: '#ff6e9c' },
    { nm: 625, color: '#ff8e72' },
    { nm: 602, color: '#ffb86c' },
    { nm: 582, color: '#ffe184' },
    { nm: 560, color: '#c4f584' },
    { nm: 538, color: '#78f2a9' },
    { nm: 515, color: '#5ef0d6' },
    { nm: 495, color: '#58d9ff' },
    { nm: 475, color: '#6ba8ff' },
    { nm: 455, color: '#8c88ff' },
    { nm: 435, color: '#b47eff' },
    { nm: 415, color: '#df8cff' }
  ];

  const SCALES = {
    lydian: [
      { note: 'C4', freq: 261.63 },
      { note: 'D4', freq: 293.66 },
      { note: 'E4', freq: 329.63 },
      { note: 'F#4', freq: 369.99 },
      { note: 'G4', freq: 392.0 },
      { note: 'A4', freq: 440.0 },
      { note: 'B4', freq: 493.88 },
      { note: 'C5', freq: 523.25 },
      { note: 'D5', freq: 587.33 },
      { note: 'E5', freq: 659.25 },
      { note: 'F#5', freq: 739.99 },
      { note: 'G5', freq: 783.99 }
    ],
    pentatonic: [
      { note: 'C4', freq: 261.63 },
      { note: 'D4', freq: 293.66 },
      { note: 'E4', freq: 329.63 },
      { note: 'G4', freq: 392.0 },
      { note: 'A4', freq: 440.0 },
      { note: 'C5', freq: 523.25 },
      { note: 'D5', freq: 587.33 },
      { note: 'E5', freq: 659.25 },
      { note: 'G5', freq: 783.99 },
      { note: 'A5', freq: 880.0 },
      { note: 'C6', freq: 1046.5 },
      { note: 'D6', freq: 1174.66 }
    ],
    nocturne: [
      { note: 'D4', freq: 293.66 },
      { note: 'E4', freq: 329.63 },
      { note: 'F4', freq: 349.23 },
      { note: 'G4', freq: 392.0 },
      { note: 'A4', freq: 440.0 },
      { note: 'Bb4', freq: 466.16 },
      { note: 'C5', freq: 523.25 },
      { note: 'D5', freq: 587.33 },
      { note: 'E5', freq: 659.25 },
      { note: 'F5', freq: 698.46 },
      { note: 'A5', freq: 880.0 },
      { note: 'C6', freq: 1046.5 }
    ]
  };

  class CrystalHarp {
    constructor(canvas, barsContainer) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.barsContainer = barsContainer;
      this.scaleKey = 'lydian';
      this.barEls = [];
      this.ripples = [];
      this.waves = [];
      this.sparks = [];
      this.isVisible = true;
      this.pointerDown = false;
      this.lastGlideIdx = -1;
      this.autoTimer = null;
      this.autoStep = 0;
      this.time = 0;
      this.cssW = 900;
      this.cssH = 230;
      this.dpr = 1;

      this._buildBars();
      this._bindEvents();
      this.resize();
      this._seedAmbientWave();
      this._startLoop();
    }

    _buildBars() {
      this.barsContainer.innerHTML = '';
      this.barEls = [];
      const scale = SCALES[this.scaleKey];

      for (let i = 0; i < 12; i++) {
        const spec = SPECTRUM[i];
        const pitch = scale[i];
        const heightPct = Math.round(100 - i * 3.4);

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'crystal-bar';
        btn.dataset.index = String(i);
        btn.style.setProperty('--bar-color', spec.color);
        btn.style.setProperty('--bar-height', `${heightPct}%`);
        btn.setAttribute('aria-label', `Play crystal note ${pitch.note} (${spec.nm} nm)`);

        btn.innerHTML = `
          <span class="crystal-bar__prism">
            <span class="crystal-bar__key">${KEYS[i]}</span>
            <span class="crystal-bar__info">
              <span class="crystal-bar__note">${pitch.note}</span>
              <span class="crystal-bar__nm">${spec.nm}nm</span>
            </span>
          </span>
        `;

        this.barsContainer.appendChild(btn);
        this.barEls.push(btn);
      }
    }

    setScale(key) {
      if (!SCALES[key]) return;
      this.scaleKey = key;
      const scale = SCALES[key];

      this.barEls.forEach((btn, i) => {
        const noteEl = btn.querySelector('.crystal-bar__note');
        if (noteEl) noteEl.textContent = scale[i].note;
        btn.setAttribute('aria-label', `Play crystal note ${scale[i].note} (${SPECTRUM[i].nm} nm)`);
      });

      document.querySelectorAll('#harp-scale .seg-btn').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.scale === key);
      });
    }

    strike(index, velocity = 0.36) {
      if (index < 0 || index >= 12) return;
      const scale = SCALES[this.scaleKey];
      const pitch = scale[index];
      const spec = SPECTRUM[index];
      const pan = (index / 11) * 1.4 - 0.7;

      // Play crystal audio
      if (window.PRISMA.audio) {
        window.PRISMA.audio.playCrystalNote(pitch.freq, velocity, pan);
      }

      // Visual bar glow impulse
      const bar = this.barEls[index];
      if (bar) {
        bar.classList.remove('is-struck');
        void bar.offsetWidth;
        bar.classList.add('is-struck');
        clearTimeout(bar._glowTimer);
        bar._glowTimer = setTimeout(() => bar.classList.remove('is-struck'), 460);
      }

      // Update live note telemetry readout
      const readout = document.getElementById('harp-note-readout');
      if (readout) {
        const pitchEl = readout.querySelector('.harp-note-readout__pitch');
        const metaEl = readout.querySelector('.harp-note-readout__meta');
        if (pitchEl) {
          pitchEl.textContent = pitch.note;
          pitchEl.style.textShadow = `0 0 28px ${spec.color}`;
        }
        if (metaEl) {
          metaEl.textContent = `${pitch.freq.toFixed(1)} Hz · λ ${spec.nm} nm`;
        }
      }

      // Spawn synesthetic visualizer waves aligned directly above the struck bar
      const xFrac = (index + 0.5) / 12;
      const x = xFrac * this.cssW;
      const y = this.cssH * 0.76;

      this.ripples.push({
        x, y,
        r: 6,
        maxR: Math.max(this.cssW * 0.22, 160),
        alpha: 0.95,
        color: spec.color
      });

      this.waves.push({
        freq: 2 + index * 0.52,
        amp: 26 + velocity * 36,
        phase: Math.random() * Math.PI * 2,
        life: 1.0,
        color: spec.color
      });
      if (this.waves.length > 8) this.waves.shift();

      for (let k = 0; k < 10; k++) {
        this.sparks.push({
          x: x + (Math.random() - 0.5) * 28,
          y: y + (Math.random() - 0.5) * 10,
          vx: (Math.random() - 0.5) * 1.4,
          vy: -0.9 - Math.random() * 2.1,
          life: 1.0,
          size: 1.4 + Math.random() * 2.4,
          color: spec.color
        });
      }
      if (this.sparks.length > 120) {
        this.sparks.splice(0, this.sparks.length - 120);
      }
    }

    playShimmerChord() {
      const chordIdx = [0, 2, 4, 6, 7, 9, 11];
      chordIdx.forEach((idx, i) => {
        setTimeout(() => this.strike(idx, 0.3), i * 85);
      });
    }

    toggleNocturne() {
      const btn = document.getElementById('harp-compose-btn');
      if (this.autoTimer) {
        clearInterval(this.autoTimer);
        this.autoTimer = null;
        if (btn) {
          btn.textContent = '▶ Play Nocturne';
          btn.setAttribute('aria-pressed', 'false');
          btn.classList.remove('is-active');
        }
        return;
      }

      // Lush generative crystalline arpeggio progression
      const motif = [0, 4, 7, 11, 9, 6, 4, 2, 0, 5, 7, 10, 8, 4, 7, 11];
      const playStep = () => {
        const base = motif[this.autoStep % motif.length];
        const jitter = this.autoStep % 4 === 3 ? (Math.random() < 0.5 ? 1 : -1) : 0;
        const idx = Math.max(0, Math.min(11, base + jitter));
        this.strike(idx, 0.28 + (this.autoStep % 3) * 0.04);

        // Occasional upper crystal sparkle harmonic
        if (this.autoStep % 6 === 2 && idx + 4 < 12) {
          setTimeout(() => this.strike(idx + 4, 0.2), 160);
        }
        this.autoStep++;
      };

      playStep();
      this.autoTimer = setInterval(playStep, 430);
      if (btn) {
        btn.textContent = '■ Stop Nocturne';
        btn.setAttribute('aria-pressed', 'true');
        btn.classList.add('is-active');
      }
    }

    _seedAmbientWave() {
      this.waves.push({
        freq: 3.2,
        amp: 16,
        phase: 0,
        life: 0.55,
        color: '#6ef2e6',
        ambient: true
      });
      this.waves.push({
        freq: 4.8,
        amp: 12,
        phase: 1.5,
        life: 0.45,
        color: '#f5dfb2',
        ambient: true
      });
    }

    _bindEvents() {
      window.addEventListener('resize', () => this.resize());

      const scaleWrap = document.getElementById('harp-scale');
      if (scaleWrap) {
        scaleWrap.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-scale]');
          if (!btn) return;
          this.setScale(btn.dataset.scale);
          this.strike(4, 0.26);
        });
      }

      const compBtn = document.getElementById('harp-compose-btn');
      if (compBtn) compBtn.addEventListener('click', () => this.toggleNocturne());

      const chordBtn = document.getElementById('harp-chord-btn');
      if (chordBtn) chordBtn.addEventListener('click', () => this.playShimmerChord());

      // Click + smooth pointer glissando across crystal bars
      const triggerFromPoint = (clientX, clientY) => {
        const el = document.elementFromPoint(clientX, clientY);
        const bar = el ? el.closest('.crystal-bar') : null;
        if (!bar) return;
        const idx = parseInt(bar.dataset.index, 10);
        if (idx !== this.lastGlideIdx) {
          this.lastGlideIdx = idx;
          this.strike(idx, 0.34);
        }
      };

      this.barsContainer.addEventListener('pointerdown', (e) => {
        this.pointerDown = true;
        this.lastGlideIdx = -1;
        triggerFromPoint(e.clientX, e.clientY);
      });

      this.barsContainer.addEventListener('pointermove', (e) => {
        if (!this.pointerDown) return;
        triggerFromPoint(e.clientX, e.clientY);
      });

      const stopGlide = () => {
        this.pointerDown = false;
        this.lastGlideIdx = -1;
      };
      window.addEventListener('pointerup', stopGlide);
      window.addEventListener('pointercancel', stopGlide);

      // Keyboard instrument shortcuts (A - ')
      window.addEventListener('keydown', (e) => {
        if (e.repeat || e.metaKey || e.ctrlKey || e.altKey) return;
        const tag = document.activeElement ? document.activeElement.tagName : '';
        if (tag === 'INPUT' || tag === 'TEXTAREA') return;
        const modal = document.getElementById('specimen-modal');
        if (modal && !modal.hidden) return;

        const idx = KEY_CODES.indexOf(e.code);
        if (idx !== -1 && (e.code !== 'Enter' || document.activeElement === document.body)) {
          this.strike(idx, 0.36);
        }
      });

      if ('IntersectionObserver' in window) {
        const obs = new IntersectionObserver(
          (entries) => { this.isVisible = entries[0].isIntersecting; },
          { threshold: 0.01 }
        );
        obs.observe(this.canvas);
      }
    }

    resize() {
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.cssW = rect.width;
      this.cssH = rect.height;
      this.dpr = dpr;
      this.canvas.width = Math.floor(rect.width * dpr);
      this.canvas.height = Math.floor(rect.height * dpr);
    }

    _render() {
      const ctx = this.ctx;
      const w = this.cssW;
      const h = this.cssH;

      ctx.save();
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      // Subtle harmonic horizon baseline
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, h * 0.56);
      ctx.lineTo(w, h * 0.56);
      ctx.stroke();

      ctx.globalCompositeOperation = 'lighter';

      // Harmonic standing wave filaments
      for (let i = this.waves.length - 1; i >= 0; i--) {
        const wv = this.waves[i];
        if (!wv.ambient) {
          wv.life -= 0.013;
          if (wv.life <= 0) {
            this.waves.splice(i, 1);
            continue;
          }
        }
        const env = wv.ambient ? 0.28 : wv.life;
        const amp = wv.amp * env;

        ctx.beginPath();
        const steps = 90;
        for (let s = 0; s <= steps; s++) {
          const u = s / steps;
          const x = u * w;
          const windowFn = Math.sin(u * Math.PI);
          const y = h * 0.56 + Math.sin(u * Math.PI * wv.freq + this.time * 5.2 + wv.phase) * amp * windowFn;
          if (s === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = wv.color;
        ctx.globalAlpha = env * 0.24;
        ctx.lineWidth = 5.5;
        ctx.stroke();

        ctx.globalAlpha = env * 0.85;
        ctx.lineWidth = 1.35;
        ctx.stroke();
      }

      // Expanding spectral acoustic shockwave rings
      for (let i = this.ripples.length - 1; i >= 0; i--) {
        const rp = this.ripples[i];
        rp.r += 2.8;
        rp.alpha *= 0.962;
        if (rp.alpha < 0.02 || rp.r > rp.maxR) {
          this.ripples.splice(i, 1);
          continue;
        }
        ctx.beginPath();
        ctx.arc(rp.x, rp.y, rp.r, Math.PI, Math.PI * 2);
        ctx.strokeStyle = rp.color;
        ctx.globalAlpha = rp.alpha * 0.72;
        ctx.lineWidth = 2.0;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(rp.x, rp.y, rp.r * 0.72, Math.PI, Math.PI * 2);
        ctx.globalAlpha = rp.alpha * 0.28;
        ctx.lineWidth = 1.0;
        ctx.stroke();
      }

      // Rising luminous crystal dust sparks
      for (let i = this.sparks.length - 1; i >= 0; i--) {
        const sp = this.sparks[i];
        sp.x += sp.vx;
        sp.y += sp.vy;
        sp.vy *= 0.985;
        sp.life -= 0.017;
        if (sp.life <= 0) {
          this.sparks.splice(i, 1);
          continue;
        }
        ctx.globalAlpha = sp.life;
        ctx.fillStyle = sp.color;
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, sp.size * sp.life, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.restore();
    }

    _startLoop() {
      const tick = () => {
        requestAnimationFrame(tick);
        if (!this.isVisible) return;
        this.time += 0.016;
        this._render();
      };
      requestAnimationFrame(tick);
    }
  }

  window.PRISMA.initHarp = function () {
    const canvas = document.getElementById('harp-canvas');
    const bars = document.getElementById('harp-bars');
    if (!canvas || !bars) return null;
    const harp = new CrystalHarp(canvas, bars);
    window.PRISMA.harp = harp;
    return harp;
  };
})();
