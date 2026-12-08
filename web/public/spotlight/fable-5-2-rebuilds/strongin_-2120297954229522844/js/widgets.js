/* ==========================================================================
   Cockpit Widgets: Analog Tachometer, Speedometer, Draggable H-Shifter & Charts
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  function prepHiDpi(canvas, cssW, cssH) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  // --------------------------------------------------------------------------
  // Analog Tachometer (0 - 7,000 RPM)
  // --------------------------------------------------------------------------
  function drawTachometer(canvas, sim) {
    const w = 118;
    const h = 118;
    const ctx = prepHiDpi(canvas, w, h);
    const cx = w / 2;
    const cy = h / 2 + 2;
    const r = 50;

    ctx.clearRect(0, 0, w, h);

    // Metallic bezel
    const bezel = ctx.createRadialGradient(cx, cy - 12, r * 0.2, cx, cy, r + 5);
    bezel.addColorStop(0, '#1e2531');
    bezel.addColorStop(0.85, '#11161e');
    bezel.addColorStop(1, '#394558');
    ctx.beginPath();
    ctx.arc(cx, cy, r + 4, 0, Math.PI * 2);
    ctx.fillStyle = bezel;
    ctx.fill();

    // Inner dial face
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = '#0d1118';
    ctx.fill();

    const startA = Math.PI * 0.76;
    const sweepA = Math.PI * 1.48;
    const maxRpm = 7000;

    // Stall danger arc (0 - 500 RPM)
    ctx.beginPath();
    ctx.arc(cx, cy, r - 6, startA, startA + (500 / maxRpm) * sweepA);
    ctx.strokeStyle = 'rgba(239, 68, 68, 0.35)';
    ctx.lineWidth = 4;
    ctx.stroke();

    // Optimal shift zone arc (2500 - 4500 RPM)
    ctx.beginPath();
    ctx.arc(
      cx,
      cy,
      r - 6,
      startA + (2200 / maxRpm) * sweepA,
      startA + (4500 / maxRpm) * sweepA
    );
    ctx.strokeStyle = 'rgba(34, 197, 94, 0.32)';
    ctx.lineWidth = 4;
    ctx.stroke();

    // Redline arc (6000 - 7000 RPM)
    ctx.beginPath();
    ctx.arc(
      cx,
      cy,
      r - 6,
      startA + (6000 / maxRpm) * sweepA,
      startA + sweepA
    );
    ctx.strokeStyle = '#ef4444';
    ctx.lineWidth = 5;
    ctx.stroke();

    // Tick marks & numbers
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let i = 0; i <= 14; i++) {
      const val = i * 500;
      const a = startA + (val / maxRpm) * sweepA;
      const major = i % 2 === 0;
      const rIn = major ? r - 11 : r - 7;
      const rOut = r - 3;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * rIn, cy + Math.sin(a) * rIn);
      ctx.lineTo(cx + Math.cos(a) * rOut, cy + Math.sin(a) * rOut);
      ctx.strokeStyle = val >= 6000 ? '#f87171' : major ? '#cbd5e1' : '#58667d';
      ctx.lineWidth = major ? 1.8 : 1;
      ctx.stroke();

      if (major) {
        const lr = r - 19;
        ctx.fillStyle = val >= 6000 ? '#f87171' : '#b8c4d6';
        ctx.font = '700 9.5px "SF Mono", ui-monospace, monospace';
        ctx.fillText(String(val / 1000), cx + Math.cos(a) * lr, cy + Math.sin(a) * lr);
      }
    }

    // Center captions
    ctx.fillStyle = '#6c7c94';
    ctx.font = '700 7.5px -apple-system, sans-serif';
    ctx.fillText('RPM ×1000', cx, cy + 20);

    ctx.fillStyle = sim.stalled ? '#f87171' : '#e2e8f0';
    ctx.font = '700 10.5px "SF Mono", ui-monospace, monospace';
    ctx.fillText(sim.stalled ? 'STALL' : String(Math.round(sim.engineRpm)), cx, cy + 33);

    // Needle
    const clampedRpm = Math.max(0, Math.min(maxRpm, sim.engineRpm));
    const needleA = startA + (clampedRpm / maxRpm) * sweepA;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(needleA);
    ctx.beginPath();
    ctx.moveTo(-9, -1.8);
    ctx.lineTo(r - 9, 0);
    ctx.lineTo(-9, 1.8);
    ctx.closePath();
    ctx.fillStyle = sim.engineRpm >= 6000 ? '#ef4444' : '#f59e0b';
    ctx.fill();
    ctx.restore();

    // Center hub cap
    ctx.beginPath();
    ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
    ctx.fillStyle = '#3b4659';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy, 2.5, 0, Math.PI * 2);
    ctx.fillStyle = '#94a3b8';
    ctx.fill();
  }

  // --------------------------------------------------------------------------
  // Analog Speedometer (0 - 220 km/h)
  // --------------------------------------------------------------------------
  function drawSpeedometer(canvas, sim) {
    const w = 118;
    const h = 118;
    const ctx = prepHiDpi(canvas, w, h);
    const cx = w / 2;
    const cy = h / 2 + 2;
    const r = 50;

    ctx.clearRect(0, 0, w, h);

    const bezel = ctx.createRadialGradient(cx, cy - 12, r * 0.2, cx, cy, r + 5);
    bezel.addColorStop(0, '#1e2531');
    bezel.addColorStop(0.85, '#11161e');
    bezel.addColorStop(1, '#394558');
    ctx.beginPath();
    ctx.arc(cx, cy, r + 4, 0, Math.PI * 2);
    ctx.fillStyle = bezel;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = '#0d1118';
    ctx.fill();

    const startA = Math.PI * 0.76;
    const sweepA = Math.PI * 1.48;
    const maxKmh = 220;

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let v = 0; v <= maxKmh; v += 10) {
      const a = startA + (v / maxKmh) * sweepA;
      const major = v % 40 === 0;
      const med = v % 20 === 0;
      const rIn = major ? r - 11 : med ? r - 8 : r - 5;
      const rOut = r - 3;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * rIn, cy + Math.sin(a) * rIn);
      ctx.lineTo(cx + Math.cos(a) * rOut, cy + Math.sin(a) * rOut);
      ctx.strokeStyle = major ? '#cbd5e1' : '#58667d';
      ctx.lineWidth = major ? 1.6 : 1;
      ctx.stroke();

      if (major) {
        const lr = r - 19;
        ctx.fillStyle = '#b8c4d6';
        ctx.font = '700 8.5px "SF Mono", ui-monospace, monospace';
        ctx.fillText(String(v), cx + Math.cos(a) * lr, cy + Math.sin(a) * lr);
      }
    }

    ctx.fillStyle = '#6c7c94';
    ctx.font = '700 7.5px -apple-system, sans-serif';
    ctx.fillText(sim.velocityMs < -0.2 ? 'REVERSE' : 'KM/H', cx, cy + 20);

    const distKm = Math.abs(sim.distanceM) / 1000;
    ctx.fillStyle = '#94a3b8';
    ctx.font = '600 9px "SF Mono", ui-monospace, monospace';
    ctx.fillText(`${distKm.toFixed(2)} km`, cx, cy + 33);

    const absSpeed = Math.min(maxKmh, Math.abs(sim.speedKmh));
    const needleA = startA + (absSpeed / maxKmh) * sweepA;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(needleA);
    ctx.beginPath();
    ctx.moveTo(-9, -1.7);
    ctx.lineTo(r - 9, 0);
    ctx.lineTo(-9, 1.7);
    ctx.closePath();
    ctx.fillStyle = sim.velocityMs < -0.2 ? '#f87171' : '#38bdf8';
    ctx.fill();
    ctx.restore();

    ctx.beginPath();
    ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
    ctx.fillStyle = '#3b4659';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy, 2.5, 0, Math.PI * 2);
    ctx.fillStyle = '#94a3b8';
    ctx.fill();
  }

  // --------------------------------------------------------------------------
  // Draggable H-Pattern Shifter Widget
  // --------------------------------------------------------------------------
  class HPatternShifter {
    constructor(canvas, onSelectGear) {
      this.canvas = canvas;
      this.onSelectGear = onSelectGear;
      this.w = 190;
      this.h = 126;

      // Gate coordinates in logical pixels
      this.cols = [44, 95, 146];
      this.rowTop = 28;
      this.rowMid = 63;
      this.rowBot = 98;

      this.slots = {
        '1': { x: this.cols[0], y: this.rowTop },
        '2': { x: this.cols[0], y: this.rowBot },
        '3': { x: this.cols[1], y: this.rowTop },
        '4': { x: this.cols[1], y: this.rowBot },
        '5': { x: this.cols[2], y: this.rowTop },
        R: { x: this.cols[2], y: this.rowBot },
        N: { x: this.cols[1], y: this.rowMid }
      };

      this.knobX = this.slots.N.x;
      this.knobY = this.slots.N.y;
      this.dragging = false;
      this.dragTargetGear = 'N';

      this._bindEvents();
    }

    _getLocalPos(e) {
      const rect = this.canvas.getBoundingClientRect();
      const sx = this.w / rect.width;
      const sy = this.h / rect.height;
      return {
        x: (e.clientX - rect.left) * sx,
        y: (e.clientY - rect.top) * sy
      };
    }

    // Project arbitrary pointer (x, y) cleanly onto the machined H-gate channel!
    _constrainToHGate(x, y) {
      const clampedX = Math.max(this.cols[0], Math.min(this.cols[2], x));
      const clampedY = Math.max(this.rowTop, Math.min(this.rowBot, y));

      // Closest vertical leg
      let nearestCol = this.cols[0];
      let minColDist = Infinity;
      for (const c of this.cols) {
        const d = Math.abs(x - c);
        if (d < minColDist) {
          minColDist = d;
          nearestCol = c;
        }
      }

      const distToCrossbar = Math.abs(y - this.rowMid);
      if (distToCrossbar <= minColDist && distToCrossbar < 18) {
        return { x: clampedX, y: this.rowMid };
      }
      if (minColDist < 24) {
        return { x: nearestCol, y: clampedY };
      }
      return { x: clampedX, y: this.rowMid };
    }

    _nearestGearAt(x, y) {
      let best = 'N';
      let bestDist = Infinity;
      for (const [g, pt] of Object.entries(this.slots)) {
        const d = Math.hypot(x - pt.x, y - pt.y);
        if (d < bestDist) {
          bestDist = d;
          best = g;
        }
      }
      return bestDist < 26 ? best : 'N';
    }

    _bindEvents() {
      this.canvas.addEventListener('pointerdown', (e) => {
        this.canvas.setPointerCapture(e.pointerId);
        const p = this._getLocalPos(e);
        this.dragging = true;
        // If user clicked directly on a gear slot label/gate, snap there right away
        const hitGear = this._nearestGearAt(p.x, p.y);
        if (Math.hypot(p.x - this.knobX, p.y - this.knobY) > 22 && hitGear) {
          this.onSelectGear(hitGear);
        } else {
          const c = this._constrainToHGate(p.x, p.y);
          this.knobX = c.x;
          this.knobY = c.y;
        }
      });

      this.canvas.addEventListener('pointermove', (e) => {
        if (!this.dragging) return;
        const p = this._getLocalPos(e);
        const c = this._constrainToHGate(p.x, p.y);
        this.knobX = c.x;
        this.knobY = c.y;

        // Live-trigger gear selection when sliding firmly into a gate pocket
        for (const [g, pt] of Object.entries(this.slots)) {
          if (g === 'N') continue;
          if (Math.hypot(c.x - pt.x, c.y - pt.y) < 12) {
            if (this.dragTargetGear !== g) {
              this.dragTargetGear = g;
              this.onSelectGear(g);
            }
            return;
          }
        }
        if (Math.abs(c.y - this.rowMid) < 9 && this.dragTargetGear !== 'N') {
          this.dragTargetGear = 'N';
          this.onSelectGear('N');
        }
      });

      const endDrag = () => {
        if (!this.dragging) return;
        this.dragging = false;
        const g = this._nearestGearAt(this.knobX, this.knobY);
        this.onSelectGear(g);
      };
      this.canvas.addEventListener('pointerup', endDrag);
      this.canvas.addEventListener('pointercancel', endDrag);
    }

    render(sim) {
      const ctx = prepHiDpi(this.canvas, this.w, this.h);
      ctx.clearRect(0, 0, this.w, this.h);

      // Machined anodized gate plate
      ctx.fillStyle = '#0e131a';
      ctx.strokeStyle = '#334054';
      ctx.lineWidth = 1.5;
      roundRect(ctx, 6, 4, this.w - 12, this.h - 8, 12);
      ctx.fill();
      ctx.stroke();

      // Corner socket bolts
      [[15, 13], [this.w - 15, 13], [15, this.h - 13], [this.w - 15, this.h - 13]].forEach(([bx, by]) => {
        ctx.beginPath();
        ctx.arc(bx, by, 3, 0, Math.PI * 2);
        ctx.fillStyle = '#475569';
        ctx.fill();
      });

      // H-Gate milled channels
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = '#040609';
      ctx.lineWidth = 11;
      this._strokeHPaths(ctx);

      ctx.strokeStyle = '#253041';
      ctx.lineWidth = 7;
      this._strokeHPaths(ctx);

      // Highlight active gate pocket
      const activeGear = sim.shiftState === 'syncing' ? sim.targetGear : sim.gear;
      const targetPt = this.slots[activeGear] || this.slots.N;

      // Smoothly move knob to engaged gear when not dragging
      if (!this.dragging) {
        this.knobX += (targetPt.x - this.knobX) * 0.34;
        this.knobY += (targetPt.y - this.knobY) * 0.34;
        this.dragTargetGear = activeGear;
      }

      // Labels for 1 3 5 / 2 4 R
      ctx.font = '800 10.5px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      const labelOffsets = {
        '1': [0, -16], '3': [0, -16], '5': [0, -16],
        '2': [0, 17], '4': [0, 17], R: [0, 17]
      };
      for (const [g, offset] of Object.entries(labelOffsets)) {
        const pt = this.slots[g];
        const isCurrent = activeGear === g;
        ctx.fillStyle = isCurrent
          ? (g === 'R' ? '#f87171' : '#fbbf24')
          : (g === 'R' ? '#9f4a4a' : '#8b9bb4');
        ctx.fillText(g, pt.x + offset[0], pt.y + offset[1]);
      }

      // Subtle grind vibration
      const jitterX = sim.grindIntensity > 0 ? (Math.random() - 0.5) * 7 * sim.grindIntensity : 0;
      const jitterY = sim.grindIntensity > 0 ? (Math.random() - 0.5) * 7 * sim.grindIntensity : 0;
      const kx = this.knobX + jitterX;
      const ky = this.knobY + jitterY;

      // Shadow under shift knob
      ctx.beginPath();
      ctx.arc(kx, ky + 4, 15, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(0, 0, 0, 0.55)';
      ctx.fill();

      // Machined aluminum & leather shift knob
      const knobGrad = ctx.createRadialGradient(kx - 5, ky - 5, 2, kx, ky, 15);
      if (sim.grindIntensity > 0.1) {
        knobGrad.addColorStop(0, '#fca5a5');
        knobGrad.addColorStop(0.6, '#dc2626');
        knobGrad.addColorStop(1, '#7f1d1d');
      } else {
        knobGrad.addColorStop(0, '#f1f5f9');
        knobGrad.addColorStop(0.45, '#94a3b8');
        knobGrad.addColorStop(1, '#334155');
      }
      ctx.beginPath();
      ctx.arc(kx, ky, 14.5, 0, Math.PI * 2);
      ctx.fillStyle = knobGrad;
      ctx.fill();
      ctx.strokeStyle = activeGear === 'N' ? '#94a3b8' : '#fbbf24';
      ctx.lineWidth = 1.8;
      ctx.stroke();

      // Current gear stamp on knob cap
      ctx.fillStyle = '#0f172a';
      ctx.font = '800 11px "SF Mono", ui-monospace, monospace';
      ctx.fillText(activeGear, kx, ky + 0.5);
    }

    _strokeHPaths(ctx) {
      ctx.beginPath();
      // Horizontal neutral crossbar
      ctx.moveTo(this.cols[0], this.rowMid);
      ctx.lineTo(this.cols[2], this.rowMid);
      // 3 vertical legs
      for (const cx of this.cols) {
        ctx.moveTo(cx, this.rowTop);
        ctx.lineTo(cx, this.rowBot);
      }
      ctx.stroke();
    }
  }

  // --------------------------------------------------------------------------
  // Live Engineering Charts View ("Torque & Gear Curves" Tab)
  // --------------------------------------------------------------------------
  function drawChartsView(ctx, w, h, sim) {
    ctx.fillStyle = '#11151b';
    ctx.fillRect(0, 0, w, h);

    // Blueprint micro-grid
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.06)';
    ctx.lineWidth = 1;
    for (let x = 0; x < w; x += 28) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let y = 0; y < h; y += 28) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    const pad = 22;
    const gap = 24;
    const panelW = (w - pad * 2 - gap) / 2;
    const panelH = h - pad * 2 - 8;

    drawEngineCurveChart(ctx, pad, pad, panelW, panelH, sim);
    drawGearTractionChart(ctx, pad + panelW + gap, pad, panelW, panelH, sim);
  }

  function drawEngineCurveChart(ctx, x, y, w, h, sim) {
    // Card frame
    ctx.fillStyle = 'rgba(21, 27, 36, 0.9)';
    ctx.strokeStyle = '#2d3748';
    ctx.lineWidth = 1;
    roundRect(ctx, x, y, w, h, 10);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 13px -apple-system, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('1. Engine Torque (Nm) & Power (hp) vs RPM', x + 14, y + 22);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 11px -apple-system, sans-serif';
    ctx.fillText('Why an engine needs a gearbox: narrow peak power band + stalls below 420 RPM', x + 14, y + 38);

    const gx = x + 46;
    const gy = y + 54;
    const gw = w - 64;
    const gh = h - 94;

    // Stall zone shading
    const stallW = (500 / 7000) * gw;
    ctx.fillStyle = 'rgba(239, 68, 68, 0.14)';
    ctx.fillRect(gx, gy, stallW, gh);
    ctx.fillStyle = '#fca5a5';
    ctx.font = '700 9px "SF Mono", monospace';
    ctx.fillText('STALL', gx + 4, gy + 14);

    // Redline shading
    const redX = gx + (6500 / 7000) * gw;
    ctx.fillStyle = 'rgba(239, 68, 68, 0.14)';
    ctx.fillRect(redX, gy, gx + gw - redX, gh);

    // Gridlines
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
    ctx.lineWidth = 1;
    for (let r = 0; r <= 7; r++) {
      const px = gx + (r / 7) * gw;
      ctx.beginPath(); ctx.moveTo(px, gy); ctx.lineTo(px, gy + gh); ctx.stroke();
      ctx.fillStyle = '#7c8ba1';
      ctx.font = '600 10px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(`${r}k`, px, gy + gh + 15);
    }
    for (let v = 0; v <= 240; v += 60) {
      const py = gy + gh - (v / 240) * gh;
      ctx.beginPath(); ctx.moveTo(gx, py); ctx.lineTo(gx + gw, py); ctx.stroke();
      ctx.fillStyle = '#7c8ba1';
      ctx.textAlign = 'right';
      ctx.fillText(String(v), gx - 6, py + 3);
    }

    // Torque Curve (amber)
    ctx.beginPath();
    for (let rpm = 500; rpm <= 6800; rpm += 100) {
      const tq = NS.maxEngineTorqueAtRpm(rpm);
      const px = gx + (rpm / 7000) * gw;
      const py = gy + gh - (tq / 240) * gh;
      if (rpm === 500) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = '#f59e0b';
    ctx.lineWidth = 2.6;
    ctx.stroke();

    // Horsepower Curve (cyan)
    ctx.beginPath();
    for (let rpm = 500; rpm <= 6800; rpm += 100) {
      const tq = NS.maxEngineTorqueAtRpm(rpm);
      const hp = (tq * rpm) / 7127;
      const px = gx + (rpm / 7000) * gw;
      const py = gy + gh - (hp / 240) * gh;
      if (rpm === 500) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2.4;
    ctx.stroke();

    // Legend
    ctx.textAlign = 'left';
    ctx.font = '700 10.5px -apple-system, sans-serif';
    ctx.fillStyle = '#f59e0b';
    ctx.fillText('— Max Torque (Nm)', gx + 10, gy + gh - 12);
    ctx.fillStyle = '#38bdf8';
    ctx.fillText('— Max Power (hp)', gx + 132, gy + gh - 12);

    // Live operating point marker
    if (sim.installed.engine) {
      const curX = gx + (Math.min(7000, sim.engineRpm) / 7000) * gw;
      const curTqY = gy + gh - (Math.max(0, Math.min(240, sim.engineTorqueNm)) / 240) * gh;
      const curHpY = gy + gh - (Math.max(0, Math.min(240, sim.getHorsepower())) / 240) * gh;

      ctx.strokeStyle = 'rgba(255, 255, 255, 0.35)';
      ctx.setLineDash([4, 4]);
      ctx.beginPath(); ctx.moveTo(curX, gy); ctx.lineTo(curX, gy + gh); ctx.stroke();
      ctx.setLineDash([]);

      ctx.beginPath(); ctx.arc(curX, curTqY, 5.5, 0, Math.PI * 2);
      ctx.fillStyle = '#fbbf24'; ctx.fill();
      ctx.strokeStyle = '#ffffff'; ctx.lineWidth = 1.5; ctx.stroke();

      ctx.beginPath(); ctx.arc(curX, curHpY, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = '#38bdf8'; ctx.fill();
    }
  }

  function drawGearTractionChart(ctx, x, y, w, h, sim) {
    ctx.fillStyle = 'rgba(21, 27, 36, 0.9)';
    ctx.strokeStyle = '#2d3748';
    ctx.lineWidth = 1;
    roundRect(ctx, x, y, w, h, 10);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = '#f8fafc';
    ctx.font = '700 13px -apple-system, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('2. Wheel Force (kN) vs Speed Across All 5 Gears', x + 14, y + 22);

    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 11px -apple-system, sans-serif';
    ctx.fillText('Low gears multiply torque to launch; high gears trade force for top speed', x + 14, y + 38);

    const gx = x + 46;
    const gy = y + 54;
    const gw = w - 64;
    const gh = h - 94;

    const maxKmh = 220;
    const maxKn = 9.5;

    // Gridlines
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.14)';
    ctx.lineWidth = 1;
    for (let s = 0; s <= 220; s += 40) {
      const px = gx + (s / maxKmh) * gw;
      ctx.beginPath(); ctx.moveTo(px, gy); ctx.lineTo(px, gy + gh); ctx.stroke();
      ctx.fillStyle = '#7c8ba1';
      ctx.font = '600 10px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(`${s}`, px, gy + gh + 15);
    }
    ctx.fillStyle = '#7c8ba1';
    ctx.textAlign = 'right';
    ctx.fillText('km/h', gx + gw, gy + gh + 27);

    for (let kn = 0; kn <= 9; kn += 3) {
      const py = gy + gh - (kn / maxKn) * gh;
      ctx.beginPath(); ctx.moveTo(gx, py); ctx.lineTo(gx + gw, py); ctx.stroke();
      ctx.fillStyle = '#7c8ba1';
      ctx.textAlign = 'right';
      ctx.fillText(`${kn}kN`, gx - 6, py + 3);
    }

    // Tire grip limit dashed horizontal line
    const gripY = gy + gh - (NS.SPEC.rearTireTractionMax / 1000 / maxKn) * gh;
    ctx.strokeStyle = 'rgba(248, 113, 113, 0.5)';
    ctx.setLineDash([5, 4]);
    ctx.beginPath(); ctx.moveTo(gx, gripY); ctx.lineTo(gx + gw, gripY); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = '#f87171';
    ctx.font = '700 9.5px "SF Mono", monospace';
    ctx.textAlign = 'right';
    ctx.fillText('TIRE GRIP LIMIT (6.4 kN)', gx + gw - 6, gripY - 5);

    // Draw Gears 1..5 curves
    const gearColors = {
      '1': '#f59e0b',
      '2': '#fb923c',
      '3': '#34d399',
      '4': '#38bdf8',
      '5': '#a78bfa'
    };

    const wheelCirc = 2 * Math.PI * NS.SPEC.wheelRadius;
    ['1', '2', '3', '4', '5'].forEach((g) => {
      const R = NS.GEAR_RATIOS[g] * NS.FINAL_DRIVE_RATIO;
      const isSelected = sim.gear === g;
      ctx.beginPath();
      let peakX = 0;
      let peakY = 9999;

      for (let rpm = 800; rpm <= 6700; rpm += 150) {
        const kmh = (rpm / R) * wheelCirc * 60 / 1000;
        const tq = NS.maxEngineTorqueAtRpm(rpm);
        const forceKn = (tq * R / NS.SPEC.wheelRadius) / 1000;
        const px = gx + Math.min(1, kmh / maxKmh) * gw;
        const py = gy + gh - Math.min(1, forceKn / maxKn) * gh;
        if (rpm === 800) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
        if (py < peakY) {
          peakY = py;
          peakX = px;
        }
      }
      ctx.strokeStyle = gearColors[g];
      ctx.lineWidth = isSelected ? 3.5 : 1.9;
      ctx.globalAlpha = isSelected || sim.gear === 'N' ? 1.0 : 0.48;
      ctx.stroke();
      ctx.globalAlpha = 1;

      ctx.fillStyle = gearColors[g];
      ctx.font = '800 10px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(`G${g}`, Math.min(gx + gw - 10, peakX + 8), Math.max(gy + 12, peakY - 6));
    });

    // Aerodynamic + Rolling + Current Grade road resistance curve
    const gradeAngle = Math.atan(sim.inputs.roadGradePct / 100);
    ctx.beginPath();
    for (let s = 0; s <= maxKmh; s += 5) {
      const v = s / 3.6;
      const F_aero = 0.5 * NS.SPEC.airDensity * NS.SPEC.aeroCdA * v * v;
      const F_roll = NS.SPEC.rollingCoeff * NS.SPEC.massKg * NS.SPEC.gravity * Math.cos(gradeAngle);
      const F_grade = Math.max(0, NS.SPEC.massKg * NS.SPEC.gravity * Math.sin(gradeAngle));
      const totalKn = (F_aero + F_roll + F_grade) / 1000;
      const px = gx + (s / maxKmh) * gw;
      const py = gy + gh - Math.min(1, totalKn / maxKn) * gh;
      if (s === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 1.6;
    ctx.setLineDash([4, 3]);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = '#cbd5e1';
    ctx.font = '600 9.5px -apple-system, sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText(`Road Drag + ${sim.inputs.roadGradePct}% Hill`, gx + gw - 4, gy + gh - 30);

    // Current live vehicle dot
    if (sim.installed.drivetrain) {
      const curKmh = Math.max(0, Math.min(maxKmh, sim.speedKmh));
      const curForceKn = Math.max(0, Math.min(maxKn, (sim.wheelTorqueNm / NS.SPEC.wheelRadius) / 1000));
      const px = gx + (curKmh / maxKmh) * gw;
      const py = gy + gh - (curForceKn / maxKn) * gh;

      ctx.beginPath(); ctx.arc(px, py, 6, 0, Math.PI * 2);
      ctx.fillStyle = '#ffffff'; ctx.fill();
      ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 2.5; ctx.stroke();
    }
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  NS.drawTachometer = drawTachometer;
  NS.drawSpeedometer = drawSpeedometer;
  NS.HPatternShifter = HPatternShifter;
  NS.drawChartsView = drawChartsView;
  NS.roundRect = roundRect;
})(window.ManualCar);
