/* ==========================================================================
   PRISMA — The Optical Bench (Real-Time 2D Polychromatic Ray Tracer)
   Implements:
   - Exact ray-polygon & ray-mirror intersection
   - Cauchy chromatic dispersion across 7–21 visible wavelengths (410–670nm)
   - Snell's Law refraction, Schlick Fresnel reflection, and Total Internal
     Reflection (TIR)
   - Interactive draggable emitter, aim handle, prisms, diamonds, mirrors, lenses
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  const BENCH_W = 1120;
  const BENCH_H = 540;
  const EPS = 0.08;

  // Approximate perceptual spectral wavelength (nm) -> [r, g, b] in 0..255
  function wavelengthToRGB(nm) {
    let r = 0, g = 0, b = 0;
    if (nm >= 380 && nm < 440) {
      r = -(nm - 440) / (440 - 380);
      b = 1.0;
    } else if (nm >= 440 && nm < 490) {
      g = (nm - 440) / (490 - 440);
      b = 1.0;
    } else if (nm >= 490 && nm < 510) {
      g = 1.0;
      b = -(nm - 510) / (510 - 490);
    } else if (nm >= 510 && nm < 580) {
      r = (nm - 510) / (580 - 510);
      g = 1.0;
    } else if (nm >= 580 && nm < 645) {
      r = 1.0;
      g = -(nm - 645) / (645 - 580);
    } else if (nm >= 645 && nm <= 720) {
      r = 1.0;
    }
    let factor = 1.0;
    if (nm < 420) factor = 0.45 + 0.55 * (nm - 380) / 40;
    else if (nm > 660) factor = 0.45 + 0.55 * (720 - nm) / 60;
    const gamma = 0.82;
    return [
      Math.round(255 * Math.pow(Math.max(0, r * factor), gamma)),
      Math.round(255 * Math.pow(Math.max(0, g * factor), gamma)),
      Math.round(255 * Math.pow(Math.max(0, b * factor), gamma))
    ];
  }

  // Generate local-space CCW vertices for each optical element type
  function buildLocalShape(el) {
    const s = el.size;
    if (el.type === 'prism') {
      // Equilateral triangle centered at centroid
      const r = s;
      const pts = [];
      for (let i = 0; i < 3; i++) {
        const a = -Math.PI / 2 + (i * Math.PI * 2) / 3;
        pts.push({ x: Math.cos(a) * r, y: Math.sin(a) * r });
      }
      return pts;
    }
    if (el.type === 'diamond') {
      // Classic brilliant-cut gemstone profile (table, crown, girdle, pavilion culet)
      return [
        { x: -s * 0.52, y: -s * 0.54 },
        { x: s * 0.52, y: -s * 0.54 },
        { x: s * 0.88, y: -s * 0.16 },
        { x: 0, y: s * 0.92 },
        { x: -s * 0.88, y: -s * 0.16 }
      ];
    }
    if (el.type === 'lens') {
      // Smooth bi-convex optical lens polygon (28 segments)
      const pts = [];
      const halfH = s * 0.92;
      const bulge = s * 0.34;
      const steps = 14;
      for (let i = 0; i <= steps; i++) {
        const t = i / steps;
        const y = -halfH + t * halfH * 2;
        const x = Math.cos((t - 0.5) * Math.PI) * bulge;
        pts.push({ x, y });
      }
      for (let i = steps - 1; i >= 1; i--) {
        const t = i / steps;
        const y = -halfH + t * halfH * 2;
        const x = -Math.cos((t - 0.5) * Math.PI) * bulge;
        pts.push({ x, y });
      }
      return pts;
    }
    if (el.type === 'mirror') {
      return [
        { x: 0, y: -s * 0.95 },
        { x: 0, y: s * 0.95 }
      ];
    }
    return [];
  }

  function transformPoints(el) {
    const local = buildLocalShape(el);
    const c = Math.cos(el.angle);
    const s = Math.sin(el.angle);
    return local.map((p) => ({
      x: el.x + p.x * c - p.y * s,
      y: el.y + p.x * s + p.y * c
    }));
  }

  function pointInPolygon(px, py, pts) {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const xi = pts[i].x, yi = pts[i].y;
      const xj = pts[j].x, yj = pts[j].y;
      const intersect = (yi > py) !== (yj > py) &&
        px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-9) + xi;
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function distToSegment(px, py, a, b) {
    const vx = b.x - a.x, vy = b.y - a.y;
    const len2 = vx * vx + vy * vy + 1e-9;
    const t = Math.max(0, Math.min(1, ((px - a.x) * vx + (py - a.y) * vy) / len2));
    const cx = a.x + t * vx, cy = a.y + t * vy;
    return Math.hypot(px - cx, py - cy);
  }

  function raySegmentIntersect(ox, oy, dx, dy, ax, ay, bx, by) {
    const sx = bx - ax;
    const sy = by - ay;
    const denom = dx * sy - dy * sx;
    if (Math.abs(denom) < 1e-8) return null;
    const qpx = ax - ox;
    const qpy = ay - oy;
    const t = (qpx * sy - qpy * sx) / denom;
    const u = (qpx * dy - qpy * dx) / denom;
    if (t > EPS && u >= 0 && u <= 1) {
      return { t, x: ox + dx * t, y: oy + dy * t };
    }
    return null;
  }

  const PRESETS = {
    newton: () => ({
      emitter: { x: 118, y: 298, angle: -0.14 },
      elements: [
        { id: 1, type: 'prism', x: 470, y: 274, size: 112, angle: 0.04, ior: 1.72, dispersion: 0.088 },
        { id: 2, type: 'mirror', x: 960, y: 318, size: 120, angle: -0.34, ior: 1.5, dispersion: 0 }
      ]
    }),
    diamond: () => ({
      emitter: { x: 165, y: 125, angle: 0.42 },
      elements: [
        { id: 1, type: 'diamond', x: 545, y: 288, size: 126, angle: -0.12, ior: 2.38, dispersion: 0.105 },
        { id: 2, type: 'mirror', x: 930, y: 215, size: 115, angle: 0.35, ior: 1.5, dispersion: 0 },
        { id: 3, type: 'mirror', x: 890, y: 455, size: 105, angle: 1.24, ior: 1.5, dispersion: 0 }
      ]
    }),
    kaleidoscope: () => ({
      emitter: { x: 132, y: 268, angle: 0.06 },
      elements: [
        { id: 1, type: 'prism', x: 410, y: 285, size: 96, angle: 0.16, ior: 1.78, dispersion: 0.095 },
        { id: 2, type: 'mirror', x: 750, y: 110, size: 150, angle: 1.44, ior: 1.5, dispersion: 0 },
        { id: 3, type: 'mirror', x: 760, y: 446, size: 150, angle: -1.42, ior: 1.5, dispersion: 0 },
        { id: 4, type: 'mirror', x: 990, y: 278, size: 125, angle: 0.06, ior: 1.5, dispersion: 0 }
      ]
    }),
    choir: () => ({
      emitter: { x: 98, y: 292, angle: -0.1 },
      elements: [
        { id: 1, type: 'prism', x: 355, y: 274, size: 95, angle: 0.02, ior: 1.66, dispersion: 0.082 },
        { id: 2, type: 'lens', x: 610, y: 292, size: 104, angle: 0.08, ior: 1.54, dispersion: 0.036 },
        { id: 3, type: 'prism', x: 830, y: 298, size: 98, angle: 3.12, ior: 1.68, dispersion: 0.085 }
      ]
    })
  };

  class OpticalBench {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.nextId = 20;
      this.bands = 13;
      this.emitter = { x: 118, y: 298, angle: -0.14 };
      this.elements = [];
      this.selectedId = null;
      this.dragState = null;
      this.hoverTarget = null;
      this.isVisible = true;
      this.time = 0;

      // Transform from virtual bench (BENCH_W x BENCH_H) to CSS pixels
      this.view = { scale: 1, offsetX: 0, offsetY: 0, cssW: 1, cssH: 1 };

      this.loadPreset('newton');
      this._bindUI();
      this._bindPointer();
      this.resize();
      this._startLoop();
    }

    loadPreset(key) {
      const factory = PRESETS[key] || PRESETS.newton;
      const data = factory();
      this.emitter = { ...data.emitter };
      this.elements = data.elements.map((el) => ({ ...el }));
      this.selectedId = this.elements.length ? this.elements[0].id : null;

      document.querySelectorAll('#optics-presets .seg-btn').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.preset === key);
      });
      this._syncInspectorControls();
    }

    addElement(type) {
      if (this.elements.length >= 10) return;
      const jitterX = (Math.random() - 0.5) * 140;
      const jitterY = (Math.random() - 0.5) * 100;
      const id = ++this.nextId;
      const defaults = {
        prism: { size: 96, ior: 1.7, dispersion: 0.085, angle: 0 },
        diamond: { size: 108, ior: 2.38, dispersion: 0.105, angle: 0 },
        mirror: { size: 115, ior: 1.5, dispersion: 0, angle: -0.35 },
        lens: { size: 100, ior: 1.54, dispersion: 0.04, angle: 0 }
      };
      const cfg = defaults[type] || defaults.prism;
      const el = {
        id,
        type,
        x: Math.max(180, Math.min(BENCH_W - 160, 560 + jitterX)),
        y: Math.max(110, Math.min(BENCH_H - 110, 270 + jitterY)),
        ...cfg
      };
      this.elements.push(el);
      this.selectedId = id;
      this._syncInspectorControls();
      if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(id);
    }

    deleteSelected() {
      if (this.selectedId == null) return;
      this.elements = this.elements.filter((el) => el.id !== this.selectedId);
      this.selectedId = this.elements.length ? this.elements[0].id : null;
      this._syncInspectorControls();
    }

    getSelected() {
      return this.elements.find((el) => el.id === this.selectedId) || null;
    }

    _syncInspectorControls() {
      const el = this.getSelected();
      const angleSlider = document.getElementById('optics-angle-slider');
      const angleVal = document.getElementById('optics-angle-val');
      const iorSlider = document.getElementById('optics-ior-slider');
      const iorVal = document.getElementById('optics-ior-val');
      const selStat = document.getElementById('stat-selected');

      if (!el) {
        if (selStat) selStat.textContent = 'EMITTER';
        return;
      }

      const deg = Math.round(((el.angle * 180) / Math.PI) % 360);
      const normDeg = deg > 180 ? deg - 360 : deg < -180 ? deg + 360 : deg;
      if (angleSlider) angleSlider.value = String(normDeg);
      if (angleVal) angleVal.textContent = `${normDeg}°`;

      if (iorSlider) {
        iorSlider.disabled = el.type === 'mirror';
        iorSlider.value = String(el.ior.toFixed(2));
      }
      if (iorVal) {
        iorVal.textContent = el.type === 'mirror' ? 'MIRROR' : el.ior.toFixed(2);
      }
      if (selStat) selStat.textContent = el.type.toUpperCase();
    }

    _bindUI() {
      const presets = document.getElementById('optics-presets');
      if (presets) {
        presets.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-preset]');
          if (!btn) return;
          this.loadPreset(btn.dataset.preset);
          if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(1);
        });
      }

      document.querySelectorAll('[data-add-element]').forEach((btn) => {
        btn.addEventListener('click', () => this.addElement(btn.dataset.addElement));
      });

      const delBtn = document.getElementById('optics-delete-btn');
      if (delBtn) delBtn.addEventListener('click', () => this.deleteSelected());

      const angleSlider = document.getElementById('optics-angle-slider');
      const angleVal = document.getElementById('optics-angle-val');
      if (angleSlider) {
        angleSlider.addEventListener('input', () => {
          const el = this.getSelected();
          if (!el) return;
          const deg = parseFloat(angleSlider.value);
          el.angle = (deg * Math.PI) / 180;
          if (angleVal) angleVal.textContent = `${Math.round(deg)}°`;
        });
      }

      const iorSlider = document.getElementById('optics-ior-slider');
      const iorVal = document.getElementById('optics-ior-val');
      if (iorSlider) {
        iorSlider.addEventListener('input', () => {
          const el = this.getSelected();
          if (!el || el.type === 'mirror') return;
          el.ior = parseFloat(iorSlider.value);
          el.dispersion = 0.045 + (el.ior - 1.32) * 0.068;
          if (iorVal) iorVal.textContent = el.ior.toFixed(2);
        });
      }

      const bandsSlider = document.getElementById('optics-spread-slider');
      const bandsVal = document.getElementById('optics-bands-val');
      if (bandsSlider) {
        bandsSlider.addEventListener('input', () => {
          this.bands = parseInt(bandsSlider.value, 10);
          if (bandsVal) bandsVal.textContent = `${this.bands} λ`;
        });
      }
    }

    _toBenchCoords(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const x = (clientX - rect.left - this.view.offsetX) / this.view.scale;
      const y = (clientY - rect.top - this.view.offsetY) / this.view.scale;
      return { x, y };
    }

    _getAimHandlePos() {
      return {
        x: this.emitter.x + Math.cos(this.emitter.angle) * 68,
        y: this.emitter.y + Math.sin(this.emitter.angle) * 68
      };
    }

    _getRotateHandlePos(el) {
      const r = el.size + 32;
      return {
        x: el.x + Math.cos(el.angle - Math.PI / 2) * r,
        y: el.y + Math.sin(el.angle - Math.PI / 2) * r
      };
    }

    _hitTest(bx, by) {
      // 1. Check emitter aim handle
      const aim = this._getAimHandlePos();
      if (Math.hypot(bx - aim.x, by - aim.y) < 22) {
        return { kind: 'aim' };
      }
      // 2. Check emitter body
      if (Math.hypot(bx - this.emitter.x, by - this.emitter.y) < 30) {
        return { kind: 'emitter' };
      }
      // 3. Check selected element rotation ring/handle
      const sel = this.getSelected();
      if (sel) {
        const rh = this._getRotateHandlePos(sel);
        const distCenter = Math.hypot(bx - sel.x, by - sel.y);
        const ringR = sel.size + 32;
        if (Math.hypot(bx - rh.x, by - rh.y) < 22 || Math.abs(distCenter - ringR) < 12) {
          return { kind: 'rotate', el: sel };
        }
      }
      // 4. Check optical elements (topmost first)
      for (let i = this.elements.length - 1; i >= 0; i--) {
        const el = this.elements[i];
        const pts = transformPoints(el);
        if (el.type === 'mirror') {
          if (distToSegment(bx, by, pts[0], pts[1]) < 18) {
            return { kind: 'element', el };
          }
        } else if (pointInPolygon(bx, by, pts)) {
          return { kind: 'element', el };
        }
      }
      return null;
    }

    _bindPointer() {
      const c = this.canvas;
      window.addEventListener('resize', () => this.resize());

      c.addEventListener('pointerdown', (e) => {
        const pt = this._toBenchCoords(e.clientX, e.clientY);
        const hit = this._hitTest(pt.x, pt.y);
        if (!hit) return;

        try { c.setPointerCapture(e.pointerId); } catch (err) { /* noop */ }

        if (hit.kind === 'aim') {
          this.dragState = { kind: 'aim' };
        } else if (hit.kind === 'emitter') {
          this.dragState = {
            kind: 'emitter',
            dx: this.emitter.x - pt.x,
            dy: this.emitter.y - pt.y
          };
        } else if (hit.kind === 'rotate') {
          this.dragState = {
            kind: 'rotate',
            el: hit.el,
            startMouseAngle: Math.atan2(pt.y - hit.el.y, pt.x - hit.el.x),
            startElAngle: hit.el.angle
          };
        } else if (hit.kind === 'element') {
          this.selectedId = hit.el.id;
          this._syncInspectorControls();
          this.dragState = {
            kind: 'element',
            el: hit.el,
            dx: hit.el.x - pt.x,
            dy: hit.el.y - pt.y
          };
        }
      });

      c.addEventListener('pointermove', (e) => {
        const pt = this._toBenchCoords(e.clientX, e.clientY);
        if (!this.dragState) {
          this.hoverTarget = this._hitTest(pt.x, pt.y);
          c.style.cursor = this.hoverTarget ? 'grab' : 'crosshair';
          return;
        }
        c.style.cursor = 'grabbing';

        if (this.dragState.kind === 'aim') {
          this.emitter.angle = Math.atan2(pt.y - this.emitter.y, pt.x - this.emitter.x);
        } else if (this.dragState.kind === 'emitter') {
          this.emitter.x = Math.max(36, Math.min(BENCH_W - 36, pt.x + this.dragState.dx));
          this.emitter.y = Math.max(36, Math.min(BENCH_H - 36, pt.y + this.dragState.dy));
        } else if (this.dragState.kind === 'rotate') {
          const curAngle = Math.atan2(pt.y - this.dragState.el.y, pt.x - this.dragState.el.x);
          this.dragState.el.angle = this.dragState.startElAngle + (curAngle - this.dragState.startMouseAngle);
          this._syncInspectorControls();
        } else if (this.dragState.kind === 'element') {
          this.dragState.el.x = Math.max(55, Math.min(BENCH_W - 55, pt.x + this.dragState.dx));
          this.dragState.el.y = Math.max(55, Math.min(BENCH_H - 55, pt.y + this.dragState.dy));
        }
      });

      const stop = () => {
        this.dragState = null;
        c.style.cursor = this.hoverTarget ? 'grab' : 'crosshair';
      };
      c.addEventListener('pointerup', stop);
      c.addEventListener('pointercancel', stop);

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
      this.canvas.width = Math.floor(rect.width * dpr);
      this.canvas.height = Math.floor(rect.height * dpr);

      const scaleX = rect.width / BENCH_W;
      const scaleY = rect.height / BENCH_H;
      const scale = Math.min(scaleX, scaleY);
      this.view = {
        scale,
        offsetX: (rect.width - BENCH_W * scale) * 0.5,
        offsetY: (rect.height - BENCH_H * scale) * 0.5,
        cssW: rect.width,
        cssH: rect.height,
        dpr
      };
    }

    _traceAllRays() {
      // Precompute world-space segments & outward normals for all elements
      const edges = [];
      for (const el of this.elements) {
        const pts = transformPoints(el);
        if (el.type === 'mirror') {
          const ax = pts[0].x, ay = pts[0].y;
          const bx = pts[1].x, by = pts[1].y;
          const ex = bx - ax, ey = by - ay;
          const len = Math.hypot(ex, ey) || 1;
          edges.push({
            el, ax, ay, bx, by,
            nx: ey / len, ny: -ex / len
          });
        } else {
          // Ensure outward normal by checking against centroid
          for (let i = 0; i < pts.length; i++) {
            const a = pts[i];
            const b = pts[(i + 1) % pts.length];
            const ex = b.x - a.x, ey = b.y - a.y;
            const len = Math.hypot(ex, ey) || 1;
            let nx = ey / len, ny = -ex / len;
            const mx = (a.x + b.x) * 0.5 - el.x;
            const my = (a.y + b.y) * 0.5 - el.y;
            if (nx * mx + ny * my < 0) {
              nx = -nx;
              ny = -ny;
            }
            edges.push({ el, ax: a.x, ay: a.y, bx: b.x, by: b.y, nx, ny });
          }
        }
      }

      const segments = [];
      const hits = [];
      let tirCount = 0;

      const beamDirX = Math.cos(this.emitter.angle);
      const beamDirY = Math.sin(this.emitter.angle);
      const perpX = -beamDirY;
      const perpY = beamDirX;
      // Three closely spaced sub-beams create a lush physical optical beam width
      const beamOffsets = [-5.5, 0, 5.5];

      const traceRecursive = (ox, oy, dx, dy, nm, rgb, intensity, depth) => {
        if (depth > 11 || intensity < 0.045) return;

        let best = null;
        for (let i = 0; i < edges.length; i++) {
          const edge = edges[i];
          const hit = raySegmentIntersect(ox, oy, dx, dy, edge.ax, edge.ay, edge.bx, edge.by);
          if (hit && (!best || hit.t < best.t)) {
            best = { ...hit, edge };
          }
        }

        if (!best) {
          // Extend ray gracefully out past the optical bench boundary
          segments.push({
            x1: ox, y1: oy,
            x2: ox + dx * 1600, y2: oy + dy * 1600,
            rgb, intensity
          });
          return;
        }

        segments.push({
          x1: ox, y1: oy,
          x2: best.x, y2: best.y,
          rgb, intensity
        });

        if (intensity > 0.25 && depth < 6) {
          hits.push({ x: best.x, y: best.y, rgb, intensity });
        }

        const el = best.edge.el;
        let nx = best.edge.nx;
        let ny = best.edge.ny;
        const dDotN = dx * nx + dy * ny;

        if (el.type === 'mirror') {
          if (dDotN > 0) {
            nx = -nx;
            ny = -ny;
          }
          const dot = dx * nx + dy * ny;
          const rx = dx - 2 * dot * nx;
          const ry = dy - 2 * dot * ny;
          traceRecursive(best.x + nx * 0.25, best.y + ny * 0.25, rx, ry, nm, rgb, intensity * 0.92, depth + 1);
          return;
        }

        // Glass refractive element with Cauchy dispersion
        const entering = dDotN < 0;
        if (!entering) {
          nx = -nx;
          ny = -ny;
        }

        const um = nm / 1000;
        const cauchy = el.ior + el.dispersion * (1 / (um * um) - 1 / (0.54 * 0.54)) * 0.38;
        const nMedium = Math.max(1.08, cauchy);
        const n1 = entering ? 1.0 : nMedium;
        const n2 = entering ? nMedium : 1.0;
        const eta = n1 / n2;

        const cosI = Math.min(1, Math.max(0, -(dx * nx + dy * ny)));
        const sinT2 = eta * eta * (1 - cosI * cosI);

        // Specular reflection vector
        const rx = dx + 2 * cosI * nx;
        const ry = dy + 2 * cosI * ny;

        if (sinT2 > 1.0) {
          // Total Internal Reflection (TIR)
          tirCount++;
          traceRecursive(best.x + nx * 0.25, best.y + ny * 0.25, rx, ry, nm, rgb, intensity * 0.94, depth + 1);
          return;
        }

        // Schlick Fresnel reflectance
        const r0 = Math.pow((n1 - n2) / (n1 + n2), 2);
        const refl = r0 + (1 - r0) * Math.pow(1 - cosI, 5);

        // Refracted transmission ray
        const cosT = Math.sqrt(Math.max(0, 1 - sinT2));
        const tx = eta * dx + (eta * cosI - cosT) * nx;
        const ty = eta * dy + (eta * cosI - cosT) * ny;
        const tLen = Math.hypot(tx, ty) || 1;

        traceRecursive(
          best.x - nx * 0.25, best.y - ny * 0.25,
          tx / tLen, ty / tLen,
          nm, rgb, intensity * (1 - refl) * 0.97, depth + 1
        );

        // Faint Fresnel reflection ray (spawn on center beam to stay crystal clean)
        if (refl * intensity > 0.08 && depth < 5) {
          traceRecursive(
            best.x + nx * 0.25, best.y + ny * 0.25,
            rx, ry,
            nm, rgb, intensity * Math.max(0.14, refl * 1.15), depth + 2
          );
        }
      };

      const numBands = this.bands;
      for (let b = 0; b < numBands; b++) {
        const frac = numBands > 1 ? b / (numBands - 1) : 0.5;
        const nm = 415 + frac * (665 - 415);
        const rgb = wavelengthToRGB(nm);

        for (let k = 0; k < beamOffsets.length; k++) {
          const off = beamOffsets[k];
          const sx = this.emitter.x + beamDirX * 18 + perpX * off;
          const sy = this.emitter.y + beamDirY * 18 + perpY * off;
          const baseWeight = k === 1 ? 1.0 : 0.62;
          traceRecursive(sx, sy, beamDirX, beamDirY, nm, rgb, baseWeight, 0);
        }
      }

      return { segments, hits, tirCount };
    }

    _drawGrid(ctx) {
      ctx.save();
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.032)';
      ctx.lineWidth = 1;
      const step = 40;
      for (let x = 0; x <= BENCH_W; x += step) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, BENCH_H);
        ctx.stroke();
      }
      for (let y = 0; y <= BENCH_H; y += step) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(BENCH_W, y);
        ctx.stroke();
      }

      // Precision center optical bench crosshair
      ctx.strokeStyle = 'rgba(245, 223, 178, 0.07)';
      ctx.setLineDash([4, 6]);
      ctx.beginPath();
      ctx.moveTo(0, BENCH_H * 0.5);
      ctx.lineTo(BENCH_W, BENCH_H * 0.5);
      ctx.moveTo(BENCH_W * 0.5, 0);
      ctx.lineTo(BENCH_W * 0.5, BENCH_H);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.restore();
    }

    _drawElements(ctx) {
      for (const el of this.elements) {
        const pts = transformPoints(el);
        const isSel = el.id === this.selectedId;

        ctx.save();
        if (el.type === 'mirror') {
          // Metallic dielectric mirror backing + front reflective edge
          const a = pts[0], b = pts[1];
          const nx = Math.cos(el.angle);
          const ny = Math.sin(el.angle);

          ctx.lineCap = 'round';
          // Subtle back shadow bar
          ctx.beginPath();
          ctx.moveTo(a.x - nx * 4, a.y - ny * 4);
          ctx.lineTo(b.x - nx * 4, b.y - ny * 4);
          ctx.strokeStyle = 'rgba(120, 145, 200, 0.25)';
          ctx.lineWidth = 7;
          ctx.stroke();

          // Mirror gold-silver reflective face
          const grad = ctx.createLinearGradient(a.x, a.y, b.x, b.y);
          grad.addColorStop(0, '#9fc7ff');
          grad.addColorStop(0.5, '#ffffff');
          grad.addColorStop(1, '#f5dfb2');
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.strokeStyle = grad;
          ctx.lineWidth = isSel ? 4.2 : 3.2;
          ctx.stroke();
        } else {
          // Translucent optical crystal / glass polygon
          ctx.beginPath();
          pts.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
          ctx.closePath();

          const grad = ctx.createLinearGradient(
            el.x - el.size, el.y - el.size,
            el.x + el.size, el.y + el.size
          );
          if (el.type === 'diamond') {
            grad.addColorStop(0, 'rgba(210, 238, 255, 0.16)');
            grad.addColorStop(0.5, 'rgba(130, 192, 255, 0.06)');
            grad.addColorStop(1, 'rgba(248, 222, 180, 0.14)');
          } else {
            grad.addColorStop(0, 'rgba(155, 215, 255, 0.12)');
            grad.addColorStop(0.55, 'rgba(85, 130, 215, 0.05)');
            grad.addColorStop(1, 'rgba(210, 175, 255, 0.11)');
          }

          ctx.fillStyle = grad;
          ctx.fill();

          // Internal facet lines for diamond beauty
          if (el.type === 'diamond' && pts.length === 5) {
            ctx.beginPath();
            ctx.moveTo(pts[2].x, pts[2].y);
            ctx.lineTo(pts[4].x, pts[4].y);
            ctx.moveTo(pts[0].x, pts[0].y);
            ctx.lineTo(pts[3].x, pts[3].y);
            ctx.moveTo(pts[1].x, pts[1].y);
            ctx.lineTo(pts[3].x, pts[3].y);
            ctx.strokeStyle = 'rgba(255, 255, 255, 0.12)';
            ctx.lineWidth = 1;
            ctx.stroke();
          }

          // Sharp crystal border
          ctx.beginPath();
          pts.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
          ctx.closePath();
          ctx.strokeStyle = isSel ? 'rgba(245, 223, 178, 0.85)' : 'rgba(205, 232, 255, 0.44)';
          ctx.lineWidth = isSel ? 2.0 : 1.35;
          ctx.stroke();
        }

        // Precision protractor & rotation handle on selected element
        if (isSel) {
          const ringR = el.size + 32;
          ctx.beginPath();
          ctx.arc(el.x, el.y, ringR, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(245, 223, 178, 0.22)';
          ctx.setLineDash([4, 5]);
          ctx.lineWidth = 1;
          ctx.stroke();
          ctx.setLineDash([]);

          // Degree ticks around protractor
          for (let deg = 0; deg < 360; deg += 30) {
            const rad = (deg * Math.PI) / 180;
            ctx.beginPath();
            ctx.moveTo(el.x + Math.cos(rad) * (ringR - 4), el.y + Math.sin(rad) * (ringR - 4));
            ctx.lineTo(el.x + Math.cos(rad) * (ringR + 4), el.y + Math.sin(rad) * (ringR + 4));
            ctx.strokeStyle = 'rgba(245, 223, 178, 0.26)';
            ctx.stroke();
          }

          const rh = this._getRotateHandlePos(el);
          ctx.beginPath();
          ctx.arc(rh.x, rh.y, 7.5, 0, Math.PI * 2);
          ctx.fillStyle = '#090e1d';
          ctx.fill();
          ctx.strokeStyle = '#f5dfb2';
          ctx.lineWidth = 2;
          ctx.stroke();

          // Subtle IOR label beneath element
          ctx.font = '500 10px "SF Mono", ui-monospace, monospace';
          ctx.fillStyle = 'rgba(245, 223, 178, 0.78)';
          ctx.textAlign = 'center';
          const tag = el.type === 'mirror' ? 'MIRROR' : `${el.type.toUpperCase()} · n=${el.ior.toFixed(2)}`;
          ctx.fillText(tag, el.x, el.y + ringR + 18);
        }
        ctx.restore();
      }
    }

    _drawEmitter(ctx) {
      const { x, y, angle } = this.emitter;
      const aim = this._getAimHandlePos();

      ctx.save();
      // Dashed aim vector guide
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(aim.x, aim.y);
      ctx.strokeStyle = 'rgba(255, 240, 210, 0.34)';
      ctx.setLineDash([3, 4]);
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.setLineDash([]);

      // Emitter radiant halo
      const halo = ctx.createRadialGradient(x, y, 2, x, y, 42);
      halo.addColorStop(0, 'rgba(255, 252, 240, 0.55)');
      halo.addColorStop(0.45, 'rgba(245, 223, 178, 0.14)');
      halo.addColorStop(1, 'rgba(245, 223, 178, 0)');
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(x, y, 42, 0, Math.PI * 2);
      ctx.fill();

      // Rotated machined optical emitter housing
      ctx.translate(x, y);
      ctx.rotate(angle);
      ctx.fillStyle = '#12182b';
      ctx.strokeStyle = 'rgba(245, 223, 178, 0.8)';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(-20, -13, 36, 26, 7);
      ctx.fill();
      ctx.stroke();

      // Glowing white aperture slit
      ctx.fillStyle = '#ffffff';
      ctx.shadowColor = '#ffe9bd';
      ctx.shadowBlur = 14;
      ctx.fillRect(13, -7, 5, 14);
      ctx.restore();

      // Aim reticle drag handle
      ctx.save();
      ctx.beginPath();
      ctx.arc(aim.x, aim.y, 8, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(9, 13, 25, 0.9)';
      ctx.fill();
      ctx.strokeStyle = '#6ef2e6';
      ctx.lineWidth = 1.8;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(aim.x, aim.y, 2.5, 0, Math.PI * 2);
      ctx.fillStyle = '#ffffff';
      ctx.fill();
      ctx.restore();
    }

    _render() {
      const ctx = this.ctx;
      const { dpr, scale, offsetX, offsetY } = this.view;

      ctx.save();
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, this.view.cssW, this.view.cssH);

      // Subtle vignette studio background
      const bg = ctx.createRadialGradient(
        this.view.cssW * 0.5, this.view.cssH * 0.5, 40,
        this.view.cssW * 0.5, this.view.cssH * 0.5, Math.max(this.view.cssW, this.view.cssH) * 0.72
      );
      bg.addColorStop(0, '#0a1022');
      bg.addColorStop(1, '#03050b');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, this.view.cssW, this.view.cssH);

      // Map virtual bench into viewport
      ctx.translate(offsetX, offsetY);
      ctx.scale(scale, scale);

      this._drawGrid(ctx);
      this._drawElements(ctx);

      const { segments, hits, tirCount } = this._traceAllRays();

      // Additive multi-pass volumetric spectral beams
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round';

      const alphaScale = 8.5 / (this.bands * 3);

      // Pass 1: Lush soft bloom envelope
      for (let i = 0; i < segments.length; i++) {
        const s = segments[i];
        const a = Math.min(0.45, s.intensity * alphaScale * 0.42);
        ctx.strokeStyle = `rgba(${s.rgb[0]}, ${s.rgb[1]}, ${s.rgb[2]}, ${a.toFixed(3)})`;
        ctx.lineWidth = 7.2;
        ctx.beginPath();
        ctx.moveTo(s.x1, s.y1);
        ctx.lineTo(s.x2, s.y2);
        ctx.stroke();
      }

      // Pass 2: Razor-sharp bright optical core
      for (let i = 0; i < segments.length; i++) {
        const s = segments[i];
        const a = Math.min(0.92, s.intensity * alphaScale * 1.15);
        ctx.strokeStyle = `rgba(${s.rgb[0]}, ${s.rgb[1]}, ${s.rgb[2]}, ${a.toFixed(3)})`;
        ctx.lineWidth = 1.65;
        ctx.beginPath();
        ctx.moveTo(s.x1, s.y1);
        ctx.lineTo(s.x2, s.y2);
        ctx.stroke();
      }

      // Surface caustic sparkle flares at intersection points
      const stepHit = Math.max(1, Math.floor(hits.length / 45));
      for (let i = 0; i < hits.length; i += stepHit) {
        const h = hits[i];
        const rad = 11 * h.intensity;
        const g = ctx.createRadialGradient(h.x, h.y, 0.5, h.x, h.y, rad);
        g.addColorStop(0, `rgba(255, 255, 255, ${(0.24 * h.intensity).toFixed(2)})`);
        g.addColorStop(0.4, `rgba(${h.rgb[0]}, ${h.rgb[1]}, ${h.rgb[2]}, ${(0.18 * h.intensity).toFixed(2)})`);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(h.x, h.y, rad, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();

      this._drawEmitter(ctx);
      ctx.restore();

      // Update live status metrics
      const statRays = document.getElementById('stat-rays');
      const statTir = document.getElementById('stat-tir');
      if (statRays) statRays.textContent = String(segments.length);
      if (statTir) statTir.textContent = String(tirCount);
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

  window.PRISMA.initOptics = function () {
    const canvas = document.getElementById('optics-canvas');
    if (!canvas) return null;
    const bench = new OpticalBench(canvas);
    window.PRISMA.optics = bench;
    return bench;
  };
})();
