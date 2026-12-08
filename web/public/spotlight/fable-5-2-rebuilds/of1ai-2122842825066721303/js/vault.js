/* ==========================================================================
   PRISMA — The Vault of Facets
   Six live procedural optical phenomena rendered in holographic 3D-tilt
   specimen plates + interactive fullscreen Specimen Inspector & PNG exporter.
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  const SPECIMENS = {
    dispersion: {
      index: 'NO. 01 // DISPERSION',
      title: 'Adamant Dispersion',
      formula: 'n(λ) = A + B / λ²',
      desc: 'In high-index crystals such as diamond (n = 2.417), violet photons encounter greater optical density than crimson photons. Each internal bounce amplifies this angular split, unleashing radiant prismatic fire from pure white light.',
      labels: ['Facet Symmetry', 'Chromatic Spread', 'Rotation Velocity']
    },
    caustics: {
      index: 'NO. 02 // CAUSTICS',
      title: 'Liquid Caustics',
      formula: '∇ · I = κ(θ)',
      desc: 'Whenever curved refractive boundaries bend parallel rays into converging envelopes, light intensity peaks into razor-bright filaments known as optical caustics — nature’s living architecture of focused photons.',
      labels: ['Wave Density', 'Spectral Tint', 'Flow Velocity']
    },
    interference: {
      index: 'NO. 03 // THIN-FILM INTERFERENCE',
      title: 'Thin-Film Iridescence',
      formula: '2nd cosθ = mλ',
      desc: 'When light reflects from both the upper and lower faces of a nanometer-thin membrane, path-length differences reinforce certain wavelengths while cancelling others, conjuring shifting opalescence without pigment.',
      labels: ['Film Thickness', 'Phase Spectrum', 'Drift Velocity']
    },
    birefringence: {
      index: 'NO. 04 // DOUBLE REFRACTION',
      title: 'Iceland Spar Split',
      formula: 'Δn = |nₒ − nₑ|',
      desc: 'Anisotropic calcite crystals possess two distinct refractive indices depending on polarization orientation, cleaving a single incoming wavefront into twin shifted ordinary and extraordinary optical images.',
      labels: ['Calcite Cleavage', 'Polarization Tint', 'Harmonic Pulse']
    },
    diffraction: {
      index: 'NO. 05 // DIFFRACTION GRATING',
      title: 'Aperture Harmonics',
      formula: 'd sinθ = mλ',
      desc: 'Passing through precision polygonal apertures and microscopic gratings, coherent light waves bend around edges and interfere constructively into luminous Airy rings and celestial six-point diffraction stars.',
      labels: ['Grating Harmonics', 'Spectral Orders', 'Aperture Spin']
    },
    luminescence: {
      index: 'NO. 06 // RADIANT LUMINESCENCE',
      title: 'Cherenkov Silk',
      formula: 'E = hc / λ',
      desc: 'Excited photonic wakes and harmonic electron transitions emit coherent azure-violet and champagne-gold radiation, weaving weightless luminous filaments across obsidian vacuum.',
      labels: ['Filament Count', 'Emission Spectrum', 'Orbital Tempo']
    }
  };

  // Offscreen scratch buffer for fast smooth thin-film interference rendering
  const filmBuffer = document.createElement('canvas');
  filmBuffer.width = 132;
  filmBuffer.height = 88;
  const filmCtx = filmBuffer.getContext('2d');
  const filmImg = filmCtx.createImageData(filmBuffer.width, filmBuffer.height);

  function renderDispersion(ctx, w, h, t, params, ptr) {
    const cx = w * (0.5 + ptr.x * 0.12);
    const cy = h * (0.5 + ptr.y * 0.12);
    const r = Math.min(w, h) * 0.36;
    const facets = Math.max(5, Math.round(6 + params.a * 4));
    const spread = params.b;

    ctx.fillStyle = '#04060e';
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Spectral dispersion fans erupting outward from crown facets
    const rays = facets * 3;
    for (let i = 0; i < rays; i++) {
      const baseAngle = (i / rays) * Math.PI * 2 + t * 0.32;
      const hue = (i * 29 * spread + t * 38) % 360;
      const len = r * (1.45 + 0.55 * Math.sin(t * 1.4 + i * 1.7));
      const cone = 0.08 + 0.06 * spread;

      const grad = ctx.createRadialGradient(cx, cy, r * 0.08, cx, cy, len);
      grad.addColorStop(0, `hsla(${hue}, 92%, 82%, 0.42)`);
      grad.addColorStop(0.45, `hsla(${(hue + 28) % 360}, 90%, 62%, 0.18)`);
      grad.addColorStop(1, 'rgba(0,0,0,0)');

      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, len, baseAngle - cone, baseAngle + cone);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();
    }

    // Crisp nested diamond crown geometry
    for (let ring = 0; ring < 3; ring++) {
      const rr = r * (0.38 + ring * 0.31);
      const rot = t * (ring % 2 === 0 ? 0.35 : -0.24) + ring * 0.4;
      ctx.beginPath();
      for (let i = 0; i <= facets; i++) {
        const a = (i / facets) * Math.PI * 2 + rot;
        const x = cx + Math.cos(a) * rr;
        const y = cy + Math.sin(a) * rr;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.strokeStyle = ring === 1 ? 'rgba(255, 240, 210, 0.72)' : 'rgba(130, 225, 255, 0.38)';
      ctx.lineWidth = ring === 1 ? 1.5 : 1;
      ctx.stroke();

      // Star spokes connecting vertices to center
      for (let i = 0; i < facets; i++) {
        const a = (i / facets) * Math.PI * 2 + rot;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.14)';
        ctx.stroke();
      }
    }

    // Blazing diamond core glint
    const core = ctx.createRadialGradient(cx, cy, 1, cx, cy, r * 0.55);
    core.addColorStop(0, 'rgba(255,255,255,0.95)');
    core.addColorStop(0.25, 'rgba(245,223,178,0.45)');
    core.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(cx, cy, r * 0.55, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function renderCaustics(ctx, w, h, t, params, ptr) {
    ctx.fillStyle = '#030816';
    ctx.fillRect(0, 0, w, h);

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    const strands = Math.round(14 + params.a * 12);
    const tintShift = params.b * 70;
    const ox = ptr.x * 38;
    const oy = ptr.y * 28;

    for (let s = 0; s < strands; s++) {
      const norm = s / strands;
      const hue = (182 + norm * 52 + tintShift) % 360;
      const yBase = (norm * 1.2 - 0.1) * h + oy * (0.4 + norm);

      ctx.beginPath();
      const steps = 42;
      for (let i = 0; i <= steps; i++) {
        const u = i / steps;
        const x = u * w;
        const wave1 = Math.sin(u * 6.5 + t * 1.2 + s * 0.65) * 28 * params.a;
        const wave2 = Math.cos(u * 11.2 - t * 0.85 + s * 1.15) * 16;
        const pinch = Math.sin(u * 3.14159 + t * 0.5 + norm * 4) * 22;
        const y = yBase + wave1 + wave2 + pinch * 0.5 + Math.sin(u * 4 + ox * 0.03) * 14;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }

      // Soft caustic ribbon glow
      ctx.strokeStyle = `hsla(${hue}, 90%, 70%, 0.14)`;
      ctx.lineWidth = 5.5;
      ctx.stroke();

      // Razor focused caustic filament
      ctx.strokeStyle = `hsla(${(hue + 22) % 360}, 95%, 85%, 0.34)`;
      ctx.lineWidth = 1.15;
      ctx.stroke();
    }

    // Converging caustic focal intersections
    for (let k = 0; k < 7; k++) {
      const fx = w * (0.15 + 0.7 * (0.5 + 0.5 * Math.sin(t * 0.45 + k * 2.1))) + ox * 0.5;
      const fy = h * (0.2 + 0.6 * (0.5 + 0.5 * Math.cos(t * 0.38 + k * 1.7))) + oy * 0.5;
      const rad = Math.min(w, h) * (0.14 + 0.05 * Math.sin(t + k));
      const g = ctx.createRadialGradient(fx, fy, 1, fx, fy, rad);
      g.addColorStop(0, `hsla(${(195 + k * 18 + tintShift) % 360}, 100%, 88%, 0.38)`);
      g.addColorStop(0.45, `hsla(${(210 + k * 18 + tintShift) % 360}, 85%, 60%, 0.1)`);
      g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(fx, fy, rad, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function renderInterference(ctx, w, h, t, params, ptr) {
    const bw = filmBuffer.width;
    const bh = filmBuffer.height;
    const data = filmImg.data;
    const freq = 2.4 + params.a * 3.1;
    const phaseShift = params.b * 3.4;
    const mx = ptr.x * 1.4;
    const my = ptr.y * 1.4;

    let idx = 0;
    for (let y = 0; y < bh; y++) {
      const ny = (y / bh) * 2 - 1;
      for (let x = 0; x < bw; x++) {
        const nx = (x / bw) * 2 - 1;
        const r = Math.hypot(nx - mx * 0.4, ny - my * 0.4);
        // Optical path thickness field simulating swirling soap film
        const d1 = Math.sin(nx * freq + t * 0.7 + Math.cos(ny * freq * 0.8 - t * 0.45));
        const d2 = Math.cos(r * freq * 1.25 - t * 0.9);
        const opd = (d1 + d2) * 1.75 + phaseShift;

        // Thin-film spectral interference cosines (phase-shifted per RGB wavelength)
        const rVal = 0.5 + 0.5 * Math.cos(opd + 0.0);
        const gVal = 0.5 + 0.5 * Math.cos(opd + 2.094);
        const bVal = 0.5 + 0.5 * Math.cos(opd + 4.188);

        // Dark obsidian glossy sheen mask
        const sheen = 0.24 + 0.76 * Math.pow(0.5 + 0.5 * Math.sin(opd * 0.5 + r), 1.4);
        const vig = Math.max(0.15, 1.0 - r * 0.42);

        data[idx++] = Math.min(255, Math.round((16 + 225 * rVal * sheen) * vig));
        data[idx++] = Math.min(255, Math.round((20 + 228 * gVal * sheen) * vig));
        data[idx++] = Math.min(255, Math.round((34 + 245 * bVal * sheen) * vig));
        data[idx++] = 255;
      }
    }
    filmCtx.putImageData(filmImg, 0, 0);

    ctx.save();
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(filmBuffer, 0, 0, w, h);

    // Subtle crystalline terrace highlight lines
    ctx.globalCompositeOperation = 'screen';
    const sheenGrad = ctx.createLinearGradient(0, 0, w, h);
    sheenGrad.addColorStop(0, 'rgba(255,255,255,0.12)');
    sheenGrad.addColorStop(0.5, 'rgba(0,0,0,0)');
    sheenGrad.addColorStop(1, 'rgba(245,223,178,0.12)');
    ctx.fillStyle = sheenGrad;
    ctx.fillRect(0, 0, w, h);
    ctx.restore();
  }

  function renderBirefringence(ctx, w, h, t, params, ptr) {
    ctx.fillStyle = '#050712';
    ctx.fillRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = h * 0.5;
    const split = (14 + params.a * 22) * (0.7 + 0.3 * Math.sin(t * 0.9));
    const ang = 0.36 + ptr.x * 0.65 + t * 0.14;
    const dx = Math.cos(ang) * split;
    const dy = Math.sin(ang) * split;
    const size = Math.min(w, h) * 0.28;

    const drawSpecimenEmblem = (ox, oy, stroke, glow, phase) => {
      ctx.save();
      ctx.translate(ox, oy);
      ctx.rotate(t * 0.22 + phase);
      ctx.strokeStyle = stroke;
      ctx.shadowColor = glow;
      ctx.shadowBlur = 14;
      ctx.lineWidth = 1.6;

      // Calcite rhomb + concentric optical rings
      ctx.beginPath();
      ctx.moveTo(0, -size);
      ctx.lineTo(size * 0.85, 0);
      ctx.lineTo(0, size);
      ctx.lineTo(-size * 0.85, 0);
      ctx.closePath();
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(0, 0, size * 0.52, 0, Math.PI * 2);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(-size * 0.85, 0);
      ctx.lineTo(size * 0.85, 0);
      ctx.moveTo(0, -size);
      ctx.lineTo(0, size);
      ctx.strokeStyle = glow;
      ctx.lineWidth = 0.9;
      ctx.stroke();
      ctx.restore();
    };

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Subtle background orthogonal polarization wave guides
    const hueA = (186 + params.b * 40) % 360;
    const hueB = (332 + params.b * 40) % 360;
    for (let wave = 0; wave < 2; wave++) {
      ctx.beginPath();
      const col = wave === 0 ? `hsla(${hueA}, 92%, 72%, 0.28)` : `hsla(${hueB}, 92%, 72%, 0.28)`;
      for (let x = 0; x <= w; x += 6) {
        const u = x / w;
        const amp = 22 * params.a * Math.sin(u * Math.PI);
        const y = cy + Math.sin(u * 14 - t * 2.1 + wave * Math.PI * 0.5) * amp + (wave === 0 ? -10 : 10);
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }

    // Ordinary (o-ray) and Extraordinary (e-ray) twin split projections
    drawSpecimenEmblem(cx - dx, cy - dy, `hsla(${hueA}, 95%, 78%, 0.9)`, `hsla(${hueA}, 95%, 65%, 0.7)`, 0);
    drawSpecimenEmblem(cx + dx, cy + dy, `hsla(${hueB}, 95%, 78%, 0.9)`, `hsla(${hueB}, 95%, 65%, 0.7)`, 0.08);
    ctx.restore();
  }

  function renderDiffraction(ctx, w, h, t, params, ptr) {
    ctx.fillStyle = '#04060e';
    ctx.fillRect(0, 0, w, h);

    const cx = w * (0.5 + ptr.x * 0.14);
    const cy = h * (0.5 + ptr.y * 0.14);
    const maxR = Math.min(w, h) * 0.46;
    const orders = Math.max(4, Math.round(5 + params.a * 5));

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    // Chromatic Airy diffraction rings
    for (let m = 1; m <= orders; m++) {
      const baseR = (m / orders) * maxR;
      const pulse = 1 + 0.03 * Math.sin(t * 1.8 - m * 0.8);
      for (let band = 0; band < 5; band++) {
        const bFrac = band / 4;
        const r = baseR * pulse * (0.91 + bFrac * 0.18 * params.b);
        const hue = (275 - bFrac * 245 + t * 14) % 360;
        const alpha = (0.28 / Math.sqrt(m)) * (1 - bFrac * 0.15);
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.strokeStyle = `hsla(${hue}, 94%, 68%, ${alpha.toFixed(3)})`;
        ctx.lineWidth = 2.6 - m * 0.12;
        ctx.stroke();
      }
    }

    // Six-point precision hexagonal aperture diffraction spikes
    const spikes = 6;
    for (let i = 0; i < spikes; i++) {
      const a = (i / spikes) * Math.PI * 2 + t * 0.18;
      const len = maxR * 1.18;
      const grad = ctx.createLinearGradient(cx, cy, cx + Math.cos(a) * len, cy + Math.sin(a) * len);
      const hue = (i * 55 + t * 30 * params.b) % 360;
      grad.addColorStop(0, 'rgba(255, 255, 255, 0.92)');
      grad.addColorStop(0.28, `hsla(${hue}, 92%, 74%, 0.52)`);
      grad.addColorStop(0.7, `hsla(${(hue + 50) % 360}, 90%, 62%, 0.18)`);
      grad.addColorStop(1, 'rgba(0,0,0,0)');

      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(a) * len, cy + Math.sin(a) * len);
      ctx.strokeStyle = grad;
      ctx.lineWidth = 2.2;
      ctx.stroke();
    }

    // Blinding central Airy disk
    const disk = ctx.createRadialGradient(cx, cy, 1, cx, cy, maxR * 0.24);
    disk.addColorStop(0, 'rgba(255, 255, 255, 1)');
    disk.addColorStop(0.35, 'rgba(245, 223, 178, 0.55)');
    disk.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = disk;
    ctx.beginPath();
    ctx.arc(cx, cy, maxR * 0.24, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function renderLuminescence(ctx, w, h, t, params, ptr) {
    ctx.fillStyle = '#030610';
    ctx.fillRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = h * 0.5;
    const rx = w * 0.36;
    const ry = h * 0.33;
    const ribbons = Math.max(4, Math.round(4 + params.a * 5));
    const hueOffset = params.b * 85;

    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    for (let r = 0; r < ribbons; r++) {
      const phase = r * 0.68;
      const hue = (196 + r * 24 + hueOffset) % 360;
      ctx.beginPath();
      const steps = 76;
      for (let i = 0; i <= steps; i++) {
        const u = (i / steps) * Math.PI * 2;
        const x = cx + Math.sin(u * 2 + t * 0.7 + phase) * rx * (0.65 + 0.32 * Math.cos(u * 3 - t * 0.5)) + ptr.x * 26;
        const y = cy + Math.cos(u * 3 - t * 0.6 + phase * 1.3) * ry * (0.68 + 0.28 * Math.sin(u * 2 + t * 0.4)) + ptr.y * 22;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = `hsla(${hue}, 94%, 68%, 0.16)`;
      ctx.lineWidth = 4.6;
      ctx.stroke();

      ctx.strokeStyle = `hsla(${(hue + 28) % 360}, 100%, 86%, 0.42)`;
      ctx.lineWidth = 1.1;
      ctx.stroke();
    }

    // Radiant photon sparks orbiting the ribbons
    for (let p = 0; p < 22; p++) {
      const a = t * (0.9 + (p % 5) * 0.18) + p * 1.37;
      const px = cx + Math.sin(a * 2 + p) * rx * 0.78 + ptr.x * 22;
      const py = cy + Math.cos(a * 3 - p * 0.7) * ry * 0.74 + ptr.y * 18;
      const rad = 5 + (p % 3) * 3.5;
      const hue = (188 + p * 14 + hueOffset) % 360;
      const g = ctx.createRadialGradient(px, py, 0.5, px, py, rad);
      g.addColorStop(0, 'rgba(255,255,255,0.92)');
      g.addColorStop(0.45, `hsla(${hue}, 95%, 72%, 0.55)`);
      g.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(px, py, rad, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  const RENDERERS = {
    dispersion: renderDispersion,
    caustics: renderCaustics,
    interference: renderInterference,
    birefringence: renderBirefringence,
    diffraction: renderDiffraction,
    luminescence: renderLuminescence
  };

  class VaultGallery {
    constructor() {
      this.cards = Array.from(document.querySelectorAll('.facet-card'));
      this.canvases = [];
      this.isVisible = true;
      this.time = 0;

      // Modal inspector state
      this.modalEl = document.getElementById('specimen-modal');
      this.modalCanvas = document.getElementById('modal-canvas');
      this.modalCtx = this.modalCanvas ? this.modalCanvas.getContext('2d') : null;
      this.activeSpecimen = null;
      this.modalParams = { a: 1.0, b: 1.0, c: 1.0 };
      this.modalPtr = { x: 0, y: 0 };

      this._setupCards();
      this._setupModal();
      this._observeVisibility();
      this._startLoop();
    }

    _setupCards() {
      this.cards.forEach((card) => {
        const key = card.dataset.specimen;
        const canvas = card.querySelector('.facet-canvas');
        const ctx = canvas ? canvas.getContext('2d') : null;
        const ptr = { x: 0, y: 0, tx: 0, ty: 0 };

        if (canvas && ctx) {
          this.canvases.push({ key, canvas, ctx, ptr });
        }

        // 3D perspective tilt + holographic foil tracking
        card.addEventListener('pointermove', (e) => {
          const rect = card.getBoundingClientRect();
          const nx = (e.clientX - rect.left) / rect.width;
          const ny = (e.clientY - rect.top) / rect.height;
          const rx = (0.5 - ny) * 11;
          const ry = (nx - 0.5) * 12;

          card.style.setProperty('--mx', `${(nx * 100).toFixed(1)}%`);
          card.style.setProperty('--my', `${(ny * 100).toFixed(1)}%`);
          card.style.setProperty('--rx', `${rx.toFixed(2)}deg`);
          card.style.setProperty('--ry', `${ry.toFixed(2)}deg`);
          card.style.setProperty('--foil-opacity', '1');

          ptr.tx = nx * 2 - 1;
          ptr.ty = ny * 2 - 1;
        });

        card.addEventListener('pointerleave', () => {
          card.style.setProperty('--rx', '0deg');
          card.style.setProperty('--ry', '0deg');
          card.style.setProperty('--foil-opacity', '0');
          ptr.tx = 0;
          ptr.ty = 0;
        });

        const open = () => this.openModal(key);
        card.addEventListener('click', open);
        card.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            open();
          }
        });
      });

      window.addEventListener('resize', () => this.resizeAll());
      this.resizeAll();
    }

    resizeAll() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      this.canvases.forEach((item) => {
        const rect = item.canvas.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        item.canvas.width = Math.floor(rect.width * dpr);
        item.canvas.height = Math.floor(rect.height * dpr);
        item.w = rect.width;
        item.h = rect.height;
        item.dpr = dpr;
      });
      this._resizeModalCanvas();
    }

    _resizeModalCanvas() {
      if (!this.modalCanvas || !this.activeSpecimen) return;
      const rect = this.modalCanvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.modalCanvas.width = Math.floor(rect.width * dpr);
      this.modalCanvas.height = Math.floor(rect.height * dpr);
      this.modalW = rect.width;
      this.modalH = rect.height;
      this.modalDpr = dpr;
    }

    _setupModal() {
      if (!this.modalEl) return;

      const closeBtn = document.getElementById('modal-close-btn');
      if (closeBtn) closeBtn.addEventListener('click', () => this.closeModal());

      this.modalEl.addEventListener('click', (e) => {
        if (e.target === this.modalEl) this.closeModal();
      });

      const bindSlider = (id, valId, key) => {
        const el = document.getElementById(id);
        const out = document.getElementById(valId);
        if (!el) return;
        el.addEventListener('input', () => {
          this.modalParams[key] = parseFloat(el.value);
          if (out) out.textContent = this.modalParams[key].toFixed(2);
        });
      };
      bindSlider('modal-param-a', 'modal-val-a', 'a');
      bindSlider('modal-param-b', 'modal-val-b', 'b');
      bindSlider('modal-param-c', 'modal-val-c', 'c');

      const resetBtn = document.getElementById('modal-reset-btn');
      if (resetBtn) {
        resetBtn.addEventListener('click', () => {
          this.modalParams = { a: 1.0, b: 1.0, c: 1.0 };
          ['a', 'b', 'c'].forEach((k) => {
            const s = document.getElementById(`modal-param-${k}`);
            const v = document.getElementById(`modal-val-${k}`);
            if (s) s.value = '1.0';
            if (v) v.textContent = '1.00';
          });
        });
      }

      const exportBtn = document.getElementById('modal-export-btn');
      if (exportBtn) {
        exportBtn.addEventListener('click', () => this.exportSpecimenPNG());
      }

      if (this.modalCanvas) {
        this.modalCanvas.addEventListener('pointermove', (e) => {
          const rect = this.modalCanvas.getBoundingClientRect();
          this.modalPtr.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
          this.modalPtr.y = ((e.clientY - rect.top) / rect.height) * 2 - 1;
        });
        this.modalCanvas.addEventListener('pointerleave', () => {
          this.modalPtr.x = 0;
          this.modalPtr.y = 0;
        });
      }
    }

    openModal(key) {
      const meta = SPECIMENS[key];
      if (!meta || !this.modalEl) return;

      this.activeSpecimen = key;
      this.modalParams = { a: 1.0, b: 1.0, c: 1.0 };

      document.getElementById('modal-index').textContent = meta.index;
      document.getElementById('modal-title').textContent = meta.title;
      document.getElementById('modal-formula').textContent = meta.formula;
      document.getElementById('modal-desc').textContent = meta.desc;

      ['a', 'b', 'c'].forEach((k, idx) => {
        const lbl = document.getElementById(`modal-label-${k}`);
        const s = document.getElementById(`modal-param-${k}`);
        const v = document.getElementById(`modal-val-${k}`);
        if (lbl) lbl.textContent = meta.labels[idx];
        if (s) s.value = '1.0';
        if (v) v.textContent = '1.00';
      });

      this.modalEl.hidden = false;
      document.body.style.overflow = 'hidden';
      requestAnimationFrame(() => this._resizeModalCanvas());

      if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(3);
    }

    closeModal() {
      if (!this.modalEl || this.modalEl.hidden) return;
      this.modalEl.hidden = true;
      this.activeSpecimen = null;
      document.body.style.overflow = '';
    }

    exportSpecimenPNG() {
      if (!this.activeSpecimen) return;
      const renderer = RENDERERS[this.activeSpecimen];
      const meta = SPECIMENS[this.activeSpecimen];
      const off = document.createElement('canvas');
      off.width = 1600;
      off.height = 1060;
      const octx = off.getContext('2d');
      renderer(octx, off.width, off.height, this.time * this.modalParams.c, this.modalParams, this.modalPtr);

      // Refined gallery print signature
      octx.fillStyle = 'rgba(245, 223, 178, 0.78)';
      octx.font = '500 18px "SF Mono", ui-monospace, monospace';
      octx.fillText(`PRISMA ATELIER  //  ${meta.title.toUpperCase()}  (${meta.formula})`, 42, off.height - 36);

      const link = document.createElement('a');
      link.download = `prisma-${this.activeSpecimen}.png`;
      link.href = off.toDataURL('image/png');
      link.click();
    }

    _observeVisibility() {
      const section = document.getElementById('vault');
      if (!section || !('IntersectionObserver' in window)) return;
      const obs = new IntersectionObserver(
        (entries) => { this.isVisible = entries[0].isIntersecting; },
        { threshold: 0.01 }
      );
      obs.observe(section);
    }

    _startLoop() {
      const defaultParams = { a: 1.0, b: 1.0, c: 1.0 };
      const tick = () => {
        requestAnimationFrame(tick);
        this.time += 0.016;

        if (this.activeSpecimen && this.modalCtx && this.modalW) {
          const fn = RENDERERS[this.activeSpecimen];
          this.modalCtx.save();
          this.modalCtx.setTransform(this.modalDpr, 0, 0, this.modalDpr, 0, 0);
          fn(this.modalCtx, this.modalW, this.modalH, this.time * this.modalParams.c, this.modalParams, this.modalPtr);
          this.modalCtx.restore();
        }

        if (!this.isVisible) return;

        for (let i = 0; i < this.canvases.length; i++) {
          const item = this.canvases[i];
          if (!item.w || !item.h) continue;
          item.ptr.x += (item.ptr.tx - item.ptr.x) * 0.1;
          item.ptr.y += (item.ptr.ty - item.ptr.y) * 0.1;
          item.ctx.save();
          item.ctx.setTransform(item.dpr, 0, 0, item.dpr, 0, 0);
          RENDERERS[item.key](item.ctx, item.w, item.h, this.time + i * 0.9, defaultParams, item.ptr);
          item.ctx.restore();
        }
      };
      requestAnimationFrame(tick);
    }
  }

  window.PRISMA.initVault = function () {
    const vault = new VaultGallery();
    window.PRISMA.vault = vault;
    return vault;
  };
})();
