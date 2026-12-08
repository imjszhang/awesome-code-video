/* ==========================================================================
   PRISMA — The Light Loom
   Generative symmetry light-silk & magnetic starlight constellation studio
   with autonomous Lissajous choreography and high-res PNG export.
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  const PALETTES = {
    prism: (t) => `hsl(${(t * 72) % 360}, 92%, 70%)`,
    gold: (t) => `hsl(${34 + 14 * Math.sin(t * 1.4)}, 82%, ${66 + 16 * Math.cos(t * 2.1)}%)`,
    aurora: (t) => `hsl(${155 + 68 * (0.5 + 0.5 * Math.sin(t * 0.9))}, 88%, 66%)`,
    rose: (t) => `hsl(${318 + 38 * Math.sin(t * 1.1)}, 88%, ${68 + 12 * Math.cos(t * 1.6)}%)`
  };

  class LightLoom {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.symmetry = 6;
      this.paletteKey = 'prism';
      this.autoMode = true;
      this.constellationMode = true;
      this.isVisible = true;

      this.cssW = 900;
      this.cssH = 520;
      this.dpr = 1;
      this.time = 0;

      // Offscreen persistent silk trail layer (retains painting cleanly while particles float above)
      this.trailCanvas = document.createElement('canvas');
      this.trailCtx = this.trailCanvas.getContext('2d');

      this.particles = [];
      this.pointer = { active: false, x: 0, y: 0, prevX: 0, prevY: 0, hasPrev: false };
      this.autoPrev = null;

      this._bindUI();
      this._bindPointer();
      this.resize();
      this._seedInitialGlow();
      this._startLoop();
    }

    _bindUI() {
      const symWrap = document.getElementById('loom-symmetry');
      if (symWrap) {
        symWrap.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-sym]');
          if (!btn) return;
          this.symmetry = parseInt(btn.dataset.sym, 10);
          symWrap.querySelectorAll('.seg-btn').forEach((b) => {
            b.classList.toggle('is-active', b === btn);
          });
          if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(this.symmetry);
        });
      }

      const palWrap = document.getElementById('loom-palette');
      if (palWrap) {
        palWrap.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-pal]');
          if (!btn) return;
          this.paletteKey = btn.dataset.pal;
          palWrap.querySelectorAll('.seg-btn').forEach((b) => {
            b.classList.toggle('is-active', b === btn);
          });
          if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(2);
        });
      }

      const autoBtn = document.getElementById('loom-auto-btn');
      if (autoBtn) {
        autoBtn.addEventListener('click', () => {
          this.autoMode = !this.autoMode;
          this.autoPrev = null;
          autoBtn.classList.toggle('is-active', this.autoMode);
          autoBtn.setAttribute('aria-pressed', String(this.autoMode));
        });
      }

      const constBtn = document.getElementById('loom-constellation-btn');
      if (constBtn) {
        constBtn.classList.add('is-active');
        constBtn.addEventListener('click', () => {
          this.constellationMode = !this.constellationMode;
          constBtn.classList.toggle('is-active', this.constellationMode);
          constBtn.setAttribute('aria-pressed', String(this.constellationMode));
        });
      }

      const clearBtn = document.getElementById('loom-clear-btn');
      if (clearBtn) clearBtn.addEventListener('click', () => this.clear());

      const exportBtn = document.getElementById('loom-export-btn');
      if (exportBtn) exportBtn.addEventListener('click', () => this.exportPNG());
    }

    _bindPointer() {
      const c = this.canvas;
      window.addEventListener('resize', () => this.resize());

      const getPos = (e) => {
        const rect = c.getBoundingClientRect();
        return { x: e.clientX - rect.left, y: e.clientY - rect.top };
      };

      c.addEventListener('pointerdown', (e) => {
        const p = getPos(e);
        this.pointer.active = true;
        this.pointer.x = p.x;
        this.pointer.y = p.y;
        this.pointer.prevX = p.x;
        this.pointer.prevY = p.y;
        this.pointer.hasPrev = true;
        try { c.setPointerCapture(e.pointerId); } catch (err) { /* noop */ }
      });

      c.addEventListener('pointermove', (e) => {
        const p = getPos(e);
        if (!this.pointer.active) {
          // Delicate hover whisper stroke even without pressing down
          if (this.pointer.hasPrev && Math.hypot(p.x - this.pointer.prevX, p.y - this.pointer.prevY) < 90) {
            this._weaveStroke(this.pointer.prevX, this.pointer.prevY, p.x, p.y, 0.45);
          }
          this.pointer.prevX = p.x;
          this.pointer.prevY = p.y;
          this.pointer.hasPrev = true;
          return;
        }
        this._weaveStroke(this.pointer.prevX, this.pointer.prevY, p.x, p.y, 1.0);
        this.pointer.prevX = p.x;
        this.pointer.prevY = p.y;
      });

      const end = () => {
        this.pointer.active = false;
        this.pointer.hasPrev = false;
      };
      c.addEventListener('pointerup', end);
      c.addEventListener('pointerleave', end);
      c.addEventListener('pointercancel', end);

      if ('IntersectionObserver' in window) {
        const obs = new IntersectionObserver(
          (entries) => { this.isVisible = entries[0].isIntersecting; },
          { threshold: 0.01 }
        );
        obs.observe(c);
      }
    }

    resize() {
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);

      // Preserve existing artwork across resize
      let snapshot = null;
      if (this.trailCanvas.width > 0 && this.trailCanvas.height > 0) {
        snapshot = document.createElement('canvas');
        snapshot.width = this.trailCanvas.width;
        snapshot.height = this.trailCanvas.height;
        snapshot.getContext('2d').drawImage(this.trailCanvas, 0, 0);
      }

      this.cssW = rect.width;
      this.cssH = rect.height;
      this.dpr = dpr;

      this.canvas.width = Math.floor(rect.width * dpr);
      this.canvas.height = Math.floor(rect.height * dpr);
      this.trailCanvas.width = this.canvas.width;
      this.trailCanvas.height = this.canvas.height;

      this.trailCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.trailCtx.fillStyle = '#04060e';
      this.trailCtx.fillRect(0, 0, this.cssW, this.cssH);

      if (snapshot) {
        this.trailCtx.drawImage(snapshot, 0, 0, this.cssW, this.cssH);
      }
    }

    clear() {
      this.particles = [];
      this.autoPrev = null;
      this.trailCtx.save();
      this.trailCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this.trailCtx.fillStyle = '#04060e';
      this.trailCtx.fillRect(0, 0, this.cssW, this.cssH);
      this.trailCtx.restore();
    }

    _seedInitialGlow() {
      // Pre-weave a brief luminous crystal motif so first paint looks lush immediately
      for (let i = 0; i < 65; i++) {
        this.time += 0.045;
        this._stepChoreography();
      }
    }

    _weaveStroke(x1, y1, x2, y2, energy) {
      const tctx = this.trailCtx;
      const cx = this.cssW * 0.5;
      const cy = this.cssH * 0.5;
      const colorFn = PALETTES[this.paletteKey] || PALETTES.prism;
      const col = colorFn(this.time + Math.hypot(x2 - cx, y2 - cy) * 0.008);
      const speed = Math.min(40, Math.hypot(x2 - x1, y2 - y1));
      const baseWidth = Math.max(0.9, 2.8 - speed * 0.04) * energy;

      tctx.save();
      tctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      tctx.globalCompositeOperation = 'lighter';
      tctx.lineCap = 'round';

      const drawSeg = (ax, ay, bx, by) => {
        // Outer luminous silk aura
        tctx.strokeStyle = col;
        tctx.globalAlpha = 0.14 * energy;
        tctx.lineWidth = baseWidth * 4.5;
        tctx.beginPath();
        tctx.moveTo(ax, ay);
        tctx.lineTo(bx, by);
        tctx.stroke();

        // Pure incandescent core thread
        tctx.strokeStyle = '#ffffff';
        tctx.globalAlpha = 0.34 * energy;
        tctx.lineWidth = Math.max(0.6, baseWidth * 0.7);
        tctx.beginPath();
        tctx.moveTo(ax, ay);
        tctx.lineTo(bx, by);
        tctx.stroke();
      };

      if (this.symmetry === 1) {
        drawSeg(x1, y1, x2, y2);
        this._spawnSpark(x2, y2, col, energy);
      } else if (this.symmetry === 2) {
        drawSeg(x1, y1, x2, y2);
        drawSeg(this.cssW - x1, y1, this.cssW - x2, y2);
        this._spawnSpark(x2, y2, col, energy);
        this._spawnSpark(this.cssW - x2, y2, col, energy);
      } else {
        const folds = this.symmetry;
        const rx1 = x1 - cx, ry1 = y1 - cy;
        const rx2 = x2 - cx, ry2 = y2 - cy;

        for (let k = 0; k < folds; k++) {
          const a = (k / folds) * Math.PI * 2;
          const ca = Math.cos(a), sa = Math.sin(a);

          const p1x = cx + rx1 * ca - ry1 * sa;
          const p1y = cy + rx1 * sa + ry1 * ca;
          const p2x = cx + rx2 * ca - ry2 * sa;
          const p2y = cy + rx2 * sa + ry2 * ca;
          drawSeg(p1x, p1y, p2x, p2y);

          // Mirrored twin inside each sector creates authentic crystal snowflake geometry
          const m1x = cx + rx1 * ca + ry1 * sa;
          const m1y = cy + rx1 * sa - ry1 * ca;
          const m2x = cx + rx2 * ca + ry2 * sa;
          const m2y = cy + rx2 * sa - ry2 * ca;
          drawSeg(m1x, m1y, m2x, m2y);

          if (k % (folds > 6 ? 3 : 2) === 0 && Math.random() < 0.42) {
            this._spawnSpark(p2x, p2y, col, energy);
          }
        }
      }

      tctx.restore();
    }

    _spawnSpark(x, y, col, energy) {
      if (this.particles.length > 130) {
        this.particles.shift();
      }
      const ang = Math.random() * Math.PI * 2;
      const spd = 0.25 + Math.random() * 0.9;
      this.particles.push({
        x, y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd,
        life: 1.0,
        decay: 0.007 + Math.random() * 0.011,
        size: 1.4 + Math.random() * 2.2 * energy,
        col
      });
    }

    _stepChoreography() {
      const cx = this.cssW * 0.5;
      const cy = this.cssH * 0.5;
      const rad = Math.min(this.cssW, this.cssH) * 0.37;
      const t = this.time * 0.85;

      // Graceful harmonic rose / Lissajous light weaver
      const r = rad * (0.34 + 0.58 * Math.sin(t * 0.62) * Math.cos(t * 0.28));
      const theta = t * 1.15 + Math.sin(t * 0.4) * 1.4;
      const x = cx + Math.cos(theta) * r;
      const y = cy + Math.sin(theta * 1.0 + Math.cos(t * 0.33) * 0.4) * r * 0.86;

      if (this.autoPrev) {
        this._weaveStroke(this.autoPrev.x, this.autoPrev.y, x, y, 0.72);
      }
      this.autoPrev = { x, y };
    }

    exportPNG() {
      const off = document.createElement('canvas');
      off.width = this.canvas.width;
      off.height = this.canvas.height;
      const octx = off.getContext('2d');
      octx.fillStyle = '#04060e';
      octx.fillRect(0, 0, off.width, off.height);
      octx.drawImage(this.canvas, 0, 0);

      octx.fillStyle = 'rgba(245, 223, 178, 0.76)';
      octx.font = `500 ${Math.round(13 * this.dpr)}px "SF Mono", ui-monospace, monospace`;
      octx.fillText(
        `PRISMA ATELIER  //  LIGHT LOOM (${this.symmetry}-FOLD · ${this.paletteKey.toUpperCase()})`,
        Math.round(24 * this.dpr),
        off.height - Math.round(20 * this.dpr)
      );

      const link = document.createElement('a');
      link.download = `prisma-light-loom-${Date.now()}.png`;
      link.href = off.toDataURL('image/png');
      link.click();
    }

    _renderFrame() {
      const ctx = this.ctx;
      const tctx = this.trailCtx;

      // Ultra-gentle trail decay for long-exposure velvet depth
      tctx.save();
      tctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      tctx.globalCompositeOperation = 'source-over';
      tctx.fillStyle = 'rgba(4, 6, 14, 0.016)';
      tctx.fillRect(0, 0, this.cssW, this.cssH);
      tctx.restore();

      if (this.autoMode && !this.pointer.active) {
        this._stepChoreography();
      } else {
        this.autoPrev = null;
      }

      // Composite persistent trail canvas onto visible canvas
      ctx.save();
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, this.cssW, this.cssH);
      ctx.drawImage(this.trailCanvas, 0, 0, this.cssW, this.cssH);

      // Subtle crystalline radial symmetry guides
      if (this.symmetry >= 6) {
        const cx = this.cssW * 0.5;
        const cy = this.cssH * 0.5;
        const guideR = Math.min(this.cssW, this.cssH) * 0.44;
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.032)';
        ctx.lineWidth = 1;
        for (let k = 0; k < this.symmetry; k++) {
          const a = (k / this.symmetry) * Math.PI * 2;
          ctx.beginPath();
          ctx.moveTo(cx, cy);
          ctx.lineTo(cx + Math.cos(a) * guideR, cy + Math.sin(a) * guideR);
          ctx.stroke();
        }
      }

      // Live starlight constellation particles + luminous connecting threads
      ctx.globalCompositeOperation = 'lighter';
      for (let i = this.particles.length - 1; i >= 0; i--) {
        const p = this.particles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.vx *= 0.992;
        p.vy *= 0.992;
        p.life -= p.decay;

        if (p.life <= 0) {
          this.particles.splice(i, 1);
          continue;
        }

        if (this.constellationMode) {
          for (let j = i - 1; j >= Math.max(0, i - 18); j--) {
            const q = this.particles[j];
            const dist = Math.hypot(p.x - q.x, p.y - q.y);
            if (dist < 86) {
              const a = (1 - dist / 86) * Math.min(p.life, q.life) * 0.28;
              ctx.strokeStyle = `rgba(215, 240, 255, ${a.toFixed(3)})`;
              ctx.lineWidth = 0.75;
              ctx.beginPath();
              ctx.moveTo(p.x, p.y);
              ctx.lineTo(q.x, q.y);
              ctx.stroke();
            }
          }
        }

        // Sparkling diamond dust node
        const rad = p.size * (1.2 + p.life * 1.4);
        const g = ctx.createRadialGradient(p.x, p.y, 0.2, p.x, p.y, rad * 2.2);
        g.addColorStop(0, `rgba(255, 255, 255, ${(p.life * 0.9).toFixed(2)})`);
        g.addColorStop(0.4, p.col);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(p.x, p.y, rad * 2.2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    _startLoop() {
      const tick = () => {
        requestAnimationFrame(tick);
        if (!this.isVisible) return;
        this.time += 0.016;
        this._renderFrame();
      };
      requestAnimationFrame(tick);
    }
  }

  window.PRISMA.initLoom = function () {
    const canvas = document.getElementById('loom-canvas');
    if (!canvas) return null;
    const loom = new LightLoom(canvas);
    window.PRISMA.loom = loom;
    return loom;
  };
})();
