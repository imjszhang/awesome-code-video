/* ==========================================================================
   HiDPI 2D Mechanical Cutaway & Component Close-Up Renderer
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  const TWO_PI = Math.PI * 2;
  const roundRect = NS.roundRect;

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  // --------------------------------------------------------------------------
  // Precision Mechanical Primitives
  // --------------------------------------------------------------------------

  // Face-on meshing involute-style spur gear
  function drawGearFace(ctx, cx, cy, pitchR, teeth, angle, opts = {}) {
    const addendum = opts.toothH || Math.max(3, pitchR * 0.14);
    const dedendum = addendum * 1.1;
    const outerR = pitchR + addendum;
    const rootR = Math.max(4, pitchR - dedendum);
    const step = TWO_PI / teeth;

    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(angle);

    ctx.beginPath();
    for (let i = 0; i < teeth; i++) {
      const a0 = i * step;
      const a1 = a0 + step * 0.18;
      const a2 = a0 + step * 0.34;
      const a3 = a0 + step * 0.56;
      const a4 = a0 + step * 0.72;
      if (i === 0) ctx.moveTo(Math.cos(a0) * rootR, Math.sin(a0) * rootR);
      else ctx.lineTo(Math.cos(a0) * rootR, Math.sin(a0) * rootR);
      ctx.lineTo(Math.cos(a1) * rootR, Math.sin(a1) * rootR);
      ctx.lineTo(Math.cos(a2) * outerR, Math.sin(a2) * outerR);
      ctx.lineTo(Math.cos(a3) * outerR, Math.sin(a3) * outerR);
      ctx.lineTo(Math.cos(a4) * rootR, Math.sin(a4) * rootR);
    }
    ctx.closePath();

    const grad = ctx.createRadialGradient(-pitchR * 0.25, -pitchR * 0.25, rootR * 0.15, 0, 0, outerR);
    grad.addColorStop(0, opts.fillLight || '#b4c0d0');
    grad.addColorStop(0.65, opts.fill || '#6f7d90');
    grad.addColorStop(1, opts.fillDark || '#434d5c');
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.strokeStyle = opts.stroke || '#252d38';
    ctx.lineWidth = opts.lineWidth || 1.2;
    ctx.stroke();

    // Inner recessed web
    if (rootR > 12) {
      ctx.beginPath();
      ctx.arc(0, 0, rootR * 0.78, 0, TWO_PI);
      ctx.fillStyle = opts.webFill || '#28313e';
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,0.12)';
      ctx.lineWidth = 1;
      ctx.stroke();

      // Lightening holes
      const holes = opts.holes || 5;
      if (rootR > 18) {
        const holeR = rootR * 0.17;
        const holeDist = rootR * 0.48;
        ctx.fillStyle = '#131820';
        for (let h = 0; h < holes; h++) {
          const ha = (h / holes) * TWO_PI;
          ctx.beginPath();
          ctx.arc(Math.cos(ha) * holeDist, Math.sin(ha) * holeDist, holeR, 0, TWO_PI);
          ctx.fill();
        }
      }
    }

    // Center hub + keyway
    const hubR = Math.max(4, Math.min(rootR * 0.3, opts.hubR || 8));
    ctx.beginPath();
    ctx.arc(0, 0, hubR, 0, TWO_PI);
    ctx.fillStyle = opts.hubFill || '#94a3b8';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(0, 0, hubR * 0.45, 0, TWO_PI);
    ctx.fillStyle = '#131820';
    ctx.fill();

    ctx.restore();
  }

  // Side-elevation rotating horizontal steel shaft (3D scrolling stripe bands show direction & speed!)
  function drawRotatingShaft(ctx, x1, x2, cy, radius, angle, opts = {}) {
    const w = x2 - x1;
    if (w <= 0) return;

    const grad = ctx.createLinearGradient(0, cy - radius, 0, cy + radius);
    grad.addColorStop(0, opts.top || '#5c697b');
    grad.addColorStop(0.32, opts.hi || '#cfd8e3');
    grad.addColorStop(0.7, opts.mid || '#6e7c8f');
    grad.addColorStop(1, opts.bot || '#2d3644');

    ctx.fillStyle = grad;
    ctx.fillRect(x1, cy - radius, w, radius * 2);

    // Animated rotating bands projecting cylindrical spin (vertical motion across shaft face!)
    ctx.save();
    ctx.beginPath();
    ctx.rect(x1, cy - radius, w, radius * 2);
    ctx.clip();

    const stripes = 4;
    ctx.strokeStyle = opts.stripeColor || 'rgba(15, 23, 42, 0.42)';
    ctx.lineWidth = Math.max(1.2, radius * 0.25);
    for (let i = 0; i < stripes; i++) {
      const phase = ((angle + (i / stripes) * TWO_PI) % TWO_PI + TWO_PI) % TWO_PI;
      if (phase < Math.PI) {
        const yOff = Math.cos(phase) * (radius * 0.88);
        ctx.beginPath();
        ctx.moveTo(x1, cy + yOff);
        ctx.lineTo(x2, cy + yOff);
        ctx.stroke();
      }
    }
    ctx.restore();

    ctx.strokeStyle = opts.border || '#1f2631';
    ctx.lineWidth = 1;
    ctx.strokeRect(x1, cy - radius, w, radius * 2);
  }

  // Side-elevation spur/helical gear (shows 3D foreshortened teeth moving up/down across face!)
  function drawGearSide(ctx, cx, cy, halfH, width, angle, teeth, opts = {}) {
    const x = cx - width / 2;
    const y = cy - halfH;
    const active = Boolean(opts.active);
    const accent = opts.accent || '#f59e0b';

    const grad = ctx.createLinearGradient(0, y, 0, y + halfH * 2);
    if (active) {
      grad.addColorStop(0, '#78480a');
      grad.addColorStop(0.28, '#fcd34d');
      grad.addColorStop(0.65, '#d97706');
      grad.addColorStop(1, '#583307');
    } else if (opts.brass) {
      grad.addColorStop(0, '#6e4e18');
      grad.addColorStop(0.3, '#f0c46c');
      grad.addColorStop(0.68, '#b8832c');
      grad.addColorStop(1, '#4b340e');
    } else {
      grad.addColorStop(0, '#465264');
      grad.addColorStop(0.28, '#b8c5d6');
      grad.addColorStop(0.66, '#64748b');
      grad.addColorStop(1, '#2a3340');
    }

    ctx.save();
    roundRect(ctx, x, y, width, halfH * 2, 2.5);
    ctx.fillStyle = grad;
    ctx.fill();
    ctx.clip();

    // Project teeth across visible half-cylinder [0..PI] so gear rotation direction & exact speed are unmistakable!
    const step = TWO_PI / teeth;
    for (let i = 0; i < teeth; i++) {
      const a = ((angle + i * step) % TWO_PI + TWO_PI) % TWO_PI;
      if (a <= Math.PI) {
        const ty = cy - Math.cos(a) * halfH;
        const thickness = Math.max(1.2, Math.sin(a) * (halfH * 2 / teeth) * 1.45);
        ctx.fillStyle = active ? 'rgba(69, 32, 4, 0.55)' : 'rgba(15, 23, 42, 0.52)';
        ctx.fillRect(x, ty - thickness * 0.45, width, thickness * 0.9);

        // Specular highlight edge on each tooth
        ctx.fillStyle = active ? 'rgba(255, 248, 220, 0.42)' : 'rgba(255, 255, 255, 0.24)';
        ctx.fillRect(x + 1, ty - thickness * 0.45, width - 2, Math.max(0.8, thickness * 0.22));
      }
    }
    ctx.restore();

    roundRect(ctx, x, y, width, halfH * 2, 2.5);
    ctx.strokeStyle = active ? accent : (opts.stroke || '#1e2530');
    ctx.lineWidth = active ? 1.8 : 1.1;
    ctx.stroke();
  }

  // Animated glowing torque flow chevron ribbon
  function drawTorquePath(ctx, pts, time, powerRatio, isBraking) {
    if (pts.length < 2 || powerRatio < 0.03) return;
    const color = isBraking ? '#38bdf8' : '#f59e0b';
    const glow = isBraking ? 'rgba(56, 189, 248, 0.35)' : 'rgba(245, 158, 11, 0.35)';

    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    // Soft glow base
    ctx.beginPath();
    pts.forEach(([px, py], i) => (i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)));
    ctx.strokeStyle = glow;
    ctx.lineWidth = 7;
    ctx.stroke();

    // Animated marching dashes showing direction of torque transfer!
    ctx.beginPath();
    pts.forEach(([px, py], i) => (i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)));
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.6;
    ctx.setLineDash([9, 10]);
    const dir = isBraking ? 1 : -1;
    ctx.lineDashOffset = dir * time * (45 + powerRatio * 120);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();
  }

  function drawBlueprintGrid(ctx, w, h) {
    ctx.fillStyle = '#11151b';
    ctx.fillRect(0, 0, w, h);

    ctx.strokeStyle = 'rgba(148, 163, 184, 0.055)';
    ctx.lineWidth = 1;
    for (let x = 0; x < w; x += 28) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let y = 0; y < h; y += 28) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }
  }

  function drawMountingBay(ctx, x, y, w, h, label, actionText, time, isHovered, isCurrentStage) {
    const pulse = 0.5 + 0.5 * Math.sin(time * 4);
    ctx.save();
    roundRect(ctx, x, y, w, h, 8);
    ctx.fillStyle = isHovered
      ? 'rgba(245, 158, 11, 0.18)'
      : isCurrentStage
        ? `rgba(245, 158, 11, ${0.07 + pulse * 0.08})`
        : 'rgba(148, 163, 184, 0.05)';
    ctx.fill();

    ctx.setLineDash([6, 4]);
    ctx.strokeStyle = isHovered || isCurrentStage
      ? `rgba(251, 191, 36, ${0.6 + pulse * 0.4})`
      : 'rgba(148, 163, 184, 0.35)';
    ctx.lineWidth = isCurrentStage ? 1.8 : 1.2;
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = isCurrentStage ? '#fcd34d' : '#94a3b8';
    ctx.font = '700 10.5px "SF Mono", ui-monospace, monospace';
    ctx.fillText(label, x + w / 2, y + h / 2 - (actionText ? 7 : 0));
    if (actionText) {
      ctx.fillStyle = isCurrentStage ? '#fbbf24' : '#64748b';
      ctx.font = '600 9.5px -apple-system, sans-serif';
      ctx.fillText(actionText, x + w / 2, y + h / 2 + 8);
    }
    ctx.restore();
  }

  // --------------------------------------------------------------------------
  // Main Renderer Controller
  // --------------------------------------------------------------------------
  class CutawayRenderer {
    constructor(canvas) {
      this.canvas = canvas;
      this.time = 0;
      this.hitRegions = [];
      this.hoverId = null;
      this.installAnim = {
        engine: 1,
        flywheel: 1,
        clutch: 1,
        gearbox: 1,
        synchros: 1,
        drivetrain: 1,
        controls: 1
      };
      this.sparks = [];
    }

    triggerInstallAnim(partKey) {
      this.installAnim[partKey] = 0;
    }

    spawnGrindSparks(cx, cy, count = 14) {
      for (let i = 0; i < count; i++) {
        const a = Math.random() * TWO_PI;
        const spd = 45 + Math.random() * 140;
        this.sparks.push({
          x: cx,
          y: cy,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd - 35,
          life: 0.25 + Math.random() * 0.25,
          maxLife: 0.45
        });
      }
    }

    hitTest(localX, localY) {
      for (let i = this.hitRegions.length - 1; i >= 0; i--) {
        const r = this.hitRegions[i];
        if (localX >= r.x && localX <= r.x + r.w && localY >= r.y && localY <= r.y + r.h) {
          return r;
        }
      }
      return null;
    }

    render(dt, sim, uiState) {
      this.time += dt;

      // Advance bolt-in spring animations
      for (const key of Object.keys(this.installAnim)) {
        if (this.installAnim[key] < 1) {
          this.installAnim[key] = Math.min(1, this.installAnim[key] + dt * 2.8);
        }
      }

      // Advance sparks
      for (let i = this.sparks.length - 1; i >= 0; i--) {
        const sp = this.sparks[i];
        sp.x += sp.vx * dt;
        sp.y += sp.vy * dt;
        sp.vy += 260 * dt;
        sp.life -= dt;
        if (sp.life <= 0) this.sparks.splice(i, 1);
      }

      // Resize HiDPI backing store cleanly
      const rect = this.canvas.getBoundingClientRect();
      const cssW = Math.max(320, Math.round(rect.width));
      const cssH = Math.max(280, Math.round(rect.height));
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (this.canvas.width !== Math.round(cssW * dpr) || this.canvas.height !== Math.round(cssH * dpr)) {
        this.canvas.width = Math.round(cssW * dpr);
        this.canvas.height = Math.round(cssH * dpr);
      }

      const ctx = this.canvas.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.hitRegions = [];

      if (uiState.viewMode === 'charts') {
        NS.drawChartsView(ctx, cssW, cssH, sim);
        return;
      }

      if (uiState.viewMode === 'closeup') {
        const stageId = NS.STAGES[uiState.stageIndex].id;
        if (stageId === 'engine') this.renderEngineCloseUp(ctx, cssW, cssH, sim, uiState);
        else if (stageId === 'clutch') this.renderClutchCloseUp(ctx, cssW, cssH, sim, uiState);
        else if (stageId === 'synchros') this.renderSynchroCloseUp(ctx, cssW, cssH, sim, uiState);
        else if (stageId === 'drivetrain') this.renderDiffCloseUp(ctx, cssW, cssH, sim, uiState);
        else this.renderGearboxCloseUp(ctx, cssW, cssH, sim, uiState);
        return;
      }

      this.renderFullCar(ctx, cssW, cssH, sim, uiState);
    }

    // ========================================================================
    // VIEW 1: FULL CAR X-RAY CUTAWAY + LIVE ROLLING ROAD
    // ========================================================================
    renderFullCar(ctx, w, h, sim, uiState) {
      drawBlueprintGrid(ctx, w, h);

      const gradeAngle = sim.installed.drivetrain ? -Math.atan(sim.inputs.roadGradePct / 100) * 0.85 : 0;
      const cx = w * 0.5;
      const roadBaseY = h * 0.78;

      ctx.save();
      ctx.translate(cx, roadBaseY);
      ctx.rotate(gradeAngle);

      // Distant subtle silhouette hills (parallax scrolling)
      const hillScroll = ((sim.distanceM * 5) % 420 + 420) % 420;
      ctx.fillStyle = 'rgba(30, 41, 59, 0.42)';
      ctx.beginPath();
      ctx.moveTo(-w, 0);
      for (let x = -w - 420; x <= w + 420; x += 210) {
        const sx = x - hillScroll;
        ctx.quadraticCurveTo(sx + 105, -62, sx + 210, 0);
      }
      ctx.lineTo(w, 120);
      ctx.lineTo(-w, 120);
      ctx.closePath();
      ctx.fill();

      // Roadbed & Asphalt surface
      ctx.fillStyle = '#181e28';
      ctx.fillRect(-w, 0, w * 2, 160);
      ctx.strokeStyle = '#3b475c';
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(-w, 0); ctx.lineTo(w, 0); ctx.stroke();

      // Scrolling dashed road center stripes & distance markers
      const pxPerMeter = 36;
      const roadOffset = ((sim.distanceM * pxPerMeter) % 72 + 72) % 72;
      ctx.strokeStyle = 'rgba(245, 158, 11, 0.35)';
      ctx.lineWidth = 2.5;
      for (let x = -w - 72; x < w + 72; x += 72) {
        ctx.beginPath();
        ctx.moveTo(x - roadOffset, 18);
        ctx.lineTo(x - roadOffset + 32, 18);
        ctx.stroke();
      }

      // Distance posts every 20 meters
      const postSpacing = 20 * pxPerMeter;
      const postOffset = ((sim.distanceM * pxPerMeter) % postSpacing + postSpacing) % postSpacing;
      ctx.fillStyle = '#475569';
      for (let x = -w - postSpacing; x < w + postSpacing; x += postSpacing) {
        const px = x - postOffset;
        ctx.fillRect(px, -22, 3, 22);
        ctx.fillStyle = '#f59e0b';
        ctx.fillRect(px, -22, 3, 6);
        ctx.fillStyle = '#475569';
      }

      // Scale car cleanly to fit viewport width
      const carScale = clamp(Math.min(w / 820, h / 410), 0.62, 1.15);
      ctx.scale(carScale, carScale);

      // Subtle engine stall shudder + acceleration squat/dive
      const shudderY = sim.engineShudder > 0 ? Math.sin(this.time * 68) * 3.5 * sim.engineShudder : 0;
      const wheelR = 46;
      const frontWheelX = -218;
      const rearWheelX = 214;
      const axleY = -wheelR;

      // Chassis body group (squats/dives around rear axle)
      ctx.save();
      ctx.translate(0, shudderY);
      ctx.rotate(sim.chassisPitch);

      // Sleek FR Sports Coupe X-Ray Body Silhouette
      this._drawCarSilhouette(ctx, frontWheelX, rearWheelX, axleY, wheelR, sim.installed.drivetrain);

      // Powertrain centerline Y (crankshaft -> clutch -> gearbox -> driveshaft -> rear axle)
      const shaftY = axleY - 46;

      // 1. ENGINE BAY (Left / Front)
      const engX = -266;
      const engY = shaftY - 58;
      const engW = 132;
      const engH = 104;
      const curStageId = NS.STAGES[uiState.stageIndex].id;

      if (sim.installed.engine) {
        const anim = easeOutBack(this.installAnim.engine);
        ctx.save();
        ctx.translate(0, (1 - anim) * -45);
        this._drawMiniEngine(ctx, engX, engY, engW, engH, shaftY, sim);
        ctx.restore();
        this._registerHit(ctx, 'engine', 'inspect', engX, engY, engW, engH);
      } else {
        drawMountingBay(ctx, engX, engY, engW, engH, 'ENGINE BAY', 'Click to Drop In', this.time, this.hoverId === 'slot_engine', curStageId === 'engine');
        this._registerHit(ctx, 'slot_engine', 'install_engine', engX, engY, engW, engH);
      }

      // 2. CLUTCH HOUSING (Between Engine and Gearbox)
      const clX = -126;
      const clY = shaftY - 46;
      const clW = 72;
      const clH = 92;
      if (sim.installed.clutch) {
        const anim = easeOutBack(this.installAnim.clutch);
        ctx.save();
        ctx.translate(0, (1 - anim) * -36);
        this._drawMiniClutch(ctx, clX, clY, clW, clH, shaftY, sim);
        ctx.restore();
        this._registerHit(ctx, 'clutch', 'inspect', clX, clY, clW, clH);
      } else {
        drawMountingBay(ctx, clX, clY, clW, clH, 'CLUTCH', 'Stage 2', this.time, this.hoverId === 'slot_clutch', curStageId === 'clutch');
        this._registerHit(ctx, 'slot_clutch', 'install_clutch', clX, clY, clW, clH);
      }

      // 3. 5-SPEED + REVERSE GEARBOX (Center Transmission Tunnel)
      const gbX = -46;
      const gbY = shaftY - 50;
      const gbW = 166;
      const gbH = 106;
      if (sim.installed.gearbox) {
        const anim = easeOutBack(this.installAnim.gearbox);
        ctx.save();
        ctx.translate(0, (1 - anim) * -36);
        this._drawMiniGearbox(ctx, gbX, gbY, gbW, gbH, shaftY, sim);
        ctx.restore();
        this._registerHit(ctx, 'gearbox', 'inspect', gbX, gbY, gbW, gbH);
      } else {
        drawMountingBay(ctx, gbX, gbY, gbW, gbH, '5-SPEED GEARBOX', 'Stage 3', this.time, this.hoverId === 'slot_gearbox', curStageId === 'gearbox' || curStageId === 'synchros');
        this._registerHit(ctx, 'slot_gearbox', 'install_gearbox', gbX, gbY, gbW, gbH);
      }

      // 4. DRIVESHAFT & REAR DIFFERENTIAL
      const diffX = 128;
      const diffY = shaftY - 26;
      const diffW = 104;
      const diffH = 62;
      if (sim.installed.drivetrain) {
        const anim = easeOutBack(this.installAnim.drivetrain);
        ctx.save();
        ctx.globalAlpha = clamp(anim, 0, 1);
        // Spinning driveshaft connecting gearbox output to rear differential
        ctx.save();
        const dsX1 = gbX + gbW - 4;
        const dsY1 = shaftY - 4;
        const dsX2 = rearWheelX - 18;
        const dsY2 = axleY;
        const dsLen = Math.hypot(dsX2 - dsX1, dsY2 - dsY1);
        const dsAng = Math.atan2(dsY2 - dsY1, dsX2 - dsX1);
        ctx.translate(dsX1, dsY1);
        ctx.rotate(dsAng);
        drawRotatingShaft(ctx, 0, dsLen, 0, 6.5, sim.outputAngle, { stripeColor: 'rgba(245, 158, 11, 0.45)' });
        ctx.restore();

        // Differential housing around rear axle
        ctx.beginPath();
        ctx.arc(rearWheelX, axleY, 24, 0, TWO_PI);
        ctx.fillStyle = '#252e3c';
        ctx.fill();
        ctx.strokeStyle = '#64748b';
        ctx.lineWidth = 2;
        ctx.stroke();

        // Visible internal final drive bevel gear
        drawGearFace(ctx, rearWheelX, axleY, 15, 14, sim.wheelAngle, {
          fill: '#94a3b8',
          fillLight: '#e2e8f0',
          hubR: 5,
          holes: 4
        });
        ctx.restore();
        this._registerHit(ctx, 'differential', 'inspect', diffX, diffY, diffW, diffH);
      } else {
        drawMountingBay(ctx, diffX, diffY, diffW, diffH, 'DRIVESHAFT + DIFF', 'Stage 5', this.time, this.hoverId === 'slot_drivetrain', curStageId === 'drivetrain');
        this._registerHit(ctx, 'slot_drivetrain', 'install_drivetrain', diffX, diffY, diffW, diffH);
      }

      // Live Torque Flow Overlay Ribbon across full powertrain
      if (uiState.showPowerFlow && sim.installed.engine && sim.engineRpm > 80) {
        const isBraking = sim.clutchTorqueNm < -6 && sim.installed.drivetrain && sim.gear !== 'N';
        const torqueMag = clamp(Math.abs(sim.clutchTorqueNm) / 140, 0.15, 1);
        const pathPts = [[engX + 20, shaftY], [engX + engW - 2, shaftY]];
        if (sim.installed.clutch && sim.clutchEngagement > 0.05) {
          pathPts.push([clX + clW, shaftY]);
          if (sim.installed.gearbox && sim.gear !== 'N') {
            if (sim.gear === '4') {
              // Direct drive straight across top!
              pathPts.push([gbX + gbW, shaftY - 4]);
            } else {
              // Through countershaft and back up!
              pathPts.push([gbX + 28, shaftY - 4]);
              pathPts.push([gbX + 28, shaftY + 34]);
              pathPts.push([gbX + gbW - 44, shaftY + 34]);
              pathPts.push([gbX + gbW - 44, shaftY - 4]);
              pathPts.push([gbX + gbW, shaftY - 4]);
            }
            if (sim.installed.drivetrain) {
              pathPts.push([rearWheelX, axleY]);
            }
          }
        }
        drawTorquePath(ctx, pathPts, this.time, torqueMag, isBraking);
      }

      ctx.restore(); // end chassis squat group

      // Front & Rear Wheels (drawn over chassis fenders when drivetrain installed, dashed blueprint before)
      this._drawCarWheel(ctx, frontWheelX, axleY, wheelR, sim.wheelAngle, sim.installed.drivetrain, false, sim);
      this._drawCarWheel(ctx, rearWheelX, axleY, wheelR, sim.wheelAngle, sim.installed.drivetrain, true, sim);
      if (sim.installed.drivetrain) {
        this._registerHit(ctx, 'wheels', 'inspect', rearWheelX - wheelR, axleY - wheelR, wheelR * 2, wheelR * 2);
      }

      // Rear tire traction arrow + slight smoke on wheelspin
      if (sim.installed.drivetrain && Math.abs(sim.wheelTorqueNm) > 80) {
        const forceDir = Math.sign(sim.wheelTorqueNm);
        const arrowLen = clamp(Math.abs(sim.wheelTorqueNm) / 35, 18, 86);
        ctx.save();
        ctx.strokeStyle = forceDir > 0 ? '#f59e0b' : '#38bdf8';
        ctx.fillStyle = forceDir > 0 ? '#f59e0b' : '#38bdf8';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(rearWheelX, -4);
        ctx.lineTo(rearWheelX - forceDir * arrowLen, -4);
        ctx.stroke();
        // Arrowhead pointing the direction tire pushes road (reaction pushes car opposite!)
        const tipX = rearWheelX + forceDir * arrowLen;
        ctx.beginPath();
        ctx.moveTo(rearWheelX, -14);
        ctx.lineTo(tipX, -14);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(tipX, -14);
        ctx.lineTo(tipX - forceDir * 9, -19);
        ctx.lineTo(tipX - forceDir * 9, -9);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      // Render sparks (e.g. from gear grind)
      for (const sp of this.sparks) {
        ctx.fillStyle = `rgba(253, 224, 71, ${clamp(sp.life / sp.maxLife, 0, 1)})`;
        ctx.beginPath();
        ctx.arc(sp.x, sp.y, 2.2, 0, TWO_PI);
        ctx.fill();
      }

      ctx.restore(); // end road tilt transform

      // Top-left subtle scene caption + hint
      ctx.fillStyle = 'rgba(148, 163, 184, 0.85)';
      ctx.font = '600 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      const gradeTag = sim.inputs.roadGradePct !== 0 ? ` · GRADE ${sim.inputs.roadGradePct > 0 ? '+' : ''}${sim.inputs.roadGradePct}%` : '';
      ctx.fillText(`FR MANUAL COUPE X-RAY${gradeTag}  |  CLICK ANY COMPONENT TO INSPECT`, 14, 22);
    }

    _drawCarSilhouette(ctx, frontX, rearX, axleY, wheelR, hasDrivetrain) {
      ctx.save();
      ctx.beginPath();
      // Sleek fastback coupe contour
      ctx.moveTo(frontX - 92, axleY + 4);
      ctx.lineTo(frontX - 96, axleY - 38);
      ctx.quadraticCurveTo(frontX - 88, axleY - 78, frontX - 18, axleY - 94);
      // Hood
      ctx.lineTo(-92, axleY - 102);
      // Windshield & Roofline
      ctx.lineTo(-14, axleY - 158);
      ctx.lineTo(108, axleY - 158);
      // Fastback rear glass
      ctx.quadraticCurveTo(192, axleY - 146, rearX + 66, axleY - 94);
      ctx.lineTo(rearX + 86, axleY - 82);
      ctx.lineTo(rearX + 88, axleY - 12);
      ctx.lineTo(rearX + 60, axleY + 6);
      // Underbody
      ctx.lineTo(rearX + wheelR + 10, axleY + 6);
      ctx.arc(rearX, axleY, wheelR + 10, 0, Math.PI, true);
      ctx.lineTo(frontX + wheelR + 10, axleY + 6);
      ctx.arc(frontX, axleY, wheelR + 10, 0, Math.PI, true);
      ctx.closePath();

      ctx.fillStyle = hasDrivetrain ? 'rgba(30, 41, 59, 0.34)' : 'rgba(30, 41, 59, 0.16)';
      ctx.fill();
      ctx.strokeStyle = hasDrivetrain ? '#4b5c74' : 'rgba(148, 163, 184, 0.32)';
      ctx.lineWidth = 2;
      if (!hasDrivetrain) ctx.setLineDash([7, 5]);
      ctx.stroke();
      ctx.setLineDash([]);

      // Cabin interior / Steering wheel / Seat silhouette
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.24)';
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      // Side window outline
      ctx.moveTo(-64, axleY - 104);
      ctx.lineTo(-8, axleY - 149);
      ctx.lineTo(100, axleY - 149);
      ctx.lineTo(164, axleY - 104);
      ctx.closePath();
      ctx.stroke();

      // Steering wheel inside cockpit
      ctx.beginPath();
      ctx.moveTo(-58, axleY - 106);
      ctx.lineTo(-32, axleY - 118);
      ctx.moveTo(-36, axleY - 130);
      ctx.lineTo(-27, axleY - 106);
      ctx.stroke();

      // Subtle floor pan frame rail
      ctx.strokeStyle = 'rgba(100, 116, 139, 0.45)';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(frontX + wheelR + 14, axleY + 2);
      ctx.lineTo(rearX - wheelR - 14, axleY + 2);
      ctx.stroke();
      ctx.restore();
    }

    _drawCarWheel(ctx, cx, cy, r, angle, installed, isDriven, sim) {
      ctx.save();
      ctx.translate(cx, cy);

      if (!installed) {
        ctx.setLineDash([6, 5]);
        ctx.beginPath();
        ctx.arc(0, 0, r, 0, TWO_PI);
        ctx.strokeStyle = 'rgba(148, 163, 184, 0.32)';
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();
        return;
      }

      // Tire rubber
      ctx.beginPath();
      ctx.arc(0, 0, r, 0, TWO_PI);
      ctx.fillStyle = '#0c0f14';
      ctx.fill();
      ctx.strokeStyle = isDriven && sim.tireSlip > 0.2 ? '#f59e0b' : '#2f3a4a';
      ctx.lineWidth = 3;
      ctx.stroke();

      // Alloy rim
      const rimR = r * 0.67;
      ctx.beginPath();
      ctx.arc(0, 0, rimR, 0, TWO_PI);
      ctx.fillStyle = '#1b232e';
      ctx.fill();
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 2.4;
      ctx.stroke();

      // Brake rotor & caliper (glows red when braking!)
      const brakeGlow = sim.inputs.brake > 0.05 || (isDriven && sim.inputs.handbrake);
      ctx.beginPath();
      ctx.arc(0, 0, rimR * 0.68, 0, TWO_PI);
      ctx.fillStyle = brakeGlow ? 'rgba(239, 68, 68, 0.32)' : '#334155';
      ctx.fill();

      // Brake caliper fixed on left/right
      ctx.fillStyle = brakeGlow ? '#ef4444' : '#b91c1c';
      roundRect(ctx, -rimR * 0.78, -9, 10, 18, 3);
      ctx.fill();

      // Rotating 5-spoke wheel rim
      ctx.save();
      ctx.rotate(angle);
      for (let i = 0; i < 5; i++) {
        const a = (i / 5) * TWO_PI;
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.lineTo(Math.cos(a) * (rimR - 2), Math.sin(a) * (rimR - 2));
        ctx.strokeStyle = '#cbd5e1';
        ctx.lineWidth = 4;
        ctx.stroke();
      }
      // Subtle tire tread marker ticks so wheel speed is obvious
      ctx.strokeStyle = 'rgba(255,255,255,0.22)';
      ctx.lineWidth = 2;
      for (let t = 0; t < 8; t++) {
        const ta = (t / 8) * TWO_PI;
        ctx.beginPath();
        ctx.moveTo(Math.cos(ta) * (r - 8), Math.sin(ta) * (r - 8));
        ctx.lineTo(Math.cos(ta) * (r - 2), Math.sin(ta) * (r - 2));
        ctx.stroke();
      }
      ctx.restore();

      // Hub cap
      ctx.beginPath();
      ctx.arc(0, 0, 7, 0, TWO_PI);
      ctx.fillStyle = isDriven ? '#f59e0b' : '#64748b';
      ctx.fill();

      ctx.restore();
    }

    _drawMiniEngine(ctx, x, y, w, h, shaftY, sim) {
      // Aluminum cylinder block
      roundRect(ctx, x, y, w - 16, h, 8);
      ctx.fillStyle = '#1d2430';
      ctx.fill();
      ctx.strokeStyle = '#536278';
      ctx.lineWidth = 1.6;
      ctx.stroke();

      // 4 mini cylinders side-by-side (firing order 1-3-4-2)
      const firingOffsets = [0, Math.PI, Math.PI * 3, Math.PI * 2]; // 720-deg cycle offsets
      const cylSpacing = 24;
      const startX = x + 19;
      const boreTop = y + 12;
      const stroke = 20;

      for (let c = 0; c < 4; c++) {
        const cx = startX + c * cylSpacing;
        const cycle = ((sim.crankAngle + firingOffsets[c]) % (TWO_PI * 2) + TWO_PI * 2) % (TWO_PI * 2);
        const phaseIdx = Math.floor(cycle / Math.PI); // 0:Power, 1:Exhaust, 2:Intake, 3:Compression
        const pistonNorm = (1 - Math.cos(cycle)) * 0.5; // 0 = TDC, 1 = BDC
        const py = boreTop + 10 + pistonNorm * stroke;

        // Cylinder chamber fill by stroke!
        let chamberColor = 'rgba(56, 189, 248, 0.2)';
        if (sim.engineRunning) {
          if (phaseIdx === 0) {
            const flash = Math.max(0, 1 - (cycle / Math.PI) * 1.4);
            chamberColor = `rgba(251, 146, 60, ${0.22 + flash * 0.72})`;
          } else if (phaseIdx === 1) {
            chamberColor = 'rgba(148, 163, 184, 0.22)';
          } else if (phaseIdx === 2) {
            chamberColor = 'rgba(56, 189, 248, 0.26)';
          } else {
            chamberColor = 'rgba(250, 204, 21, 0.34)';
          }
        } else {
          chamberColor = 'rgba(30, 41, 59, 0.5)';
        }

        // Bore wall & gas chamber
        ctx.fillStyle = '#0f141c';
        ctx.fillRect(cx - 8, boreTop, 16, 44);
        ctx.fillStyle = chamberColor;
        ctx.fillRect(cx - 7, boreTop + 1, 14, py - boreTop);

        // Spark flash at TDC start of Power stroke
        if (sim.engineRunning && phaseIdx === 0 && cycle < 0.45) {
          ctx.beginPath();
          ctx.arc(cx, boreTop + 4, 4.5, 0, TWO_PI);
          ctx.fillStyle = '#fef08a';
          ctx.fill();
        }

        // Connecting rod
        const crankPinY = shaftY + Math.sin(cycle) * 8;
        ctx.strokeStyle = '#94a3b8';
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(cx, py + 7);
        ctx.lineTo(cx, crankPinY);
        ctx.stroke();

        // Piston crown
        ctx.fillStyle = '#cbd5e1';
        ctx.fillRect(cx - 7, py, 14, 11);
        ctx.strokeStyle = '#334155';
        ctx.lineWidth = 1;
        ctx.strokeRect(cx - 7, py, 14, 11);
      }

      // Crankshaft bar
      drawRotatingShaft(ctx, x + 6, x + w - 12, shaftY, 6, sim.flywheelAngle);

      // Bolted Flywheel disc on right edge of engine
      if (sim.installed.flywheel) {
        drawGearSide(ctx, x + w - 6, shaftY, 34, 12, sim.flywheelAngle, 24, {
          stroke: '#94a3b8'
        });
      }

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 9px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('2.0L I-4', x + (w - 16) / 2, y + h - 7);
    }

    _drawMiniClutch(ctx, x, y, w, h, shaftY, sim) {
      // Bellhousing outline
      roundRect(ctx, x, y, w, h, 8);
      ctx.fillStyle = 'rgba(24, 31, 42, 0.88)';
      ctx.fill();
      ctx.strokeStyle = '#475569';
      ctx.lineWidth = 1.4;
      ctx.stroke();

      // Gap closes linearly as engagement goes 0 -> 1
      const gap = (1 - sim.clutchEngagement) * 14;
      const fwX = x + 9;
      const discX = fwX + 10 + gap;
      const ppX = discX + 9;

      // Friction heat glow when slipping
      const heatAlpha = clamp((sim.clutchHeatWatts / 4500) + (sim.clutchTempC - 60) / 260, 0, 0.9);
      if (heatAlpha > 0.06) {
        const glow = ctx.createRadialGradient(discX - 3, shaftY, 2, discX - 3, shaftY, 34);
        glow.addColorStop(0, `rgba(255, 107, 43, ${heatAlpha})`);
        glow.addColorStop(1, 'rgba(255, 107, 43, 0)');
        ctx.fillStyle = glow;
        ctx.fillRect(x, y, w, h);
      }

      // Flywheel contact face
      drawGearSide(ctx, fwX, shaftY, 32, 7, sim.flywheelAngle, 18);

      // Organic Friction Disc (splined to Input Shaft)
      drawRotatingShaft(ctx, discX, x + w, shaftY, 5, sim.inputAngle);
      drawGearSide(ctx, discX, shaftY, 28, 6, sim.inputAngle, 16, {
        brass: true,
        active: heatAlpha > 0.15,
        accent: '#ff6b2b'
      });

      // Pressure plate + diaphragm spring fingers
      ctx.fillStyle = '#64748b';
      ctx.fillRect(ppX, shaftY - 29, 7, 58);

      // Flexing diaphragm spring
      ctx.strokeStyle = '#cbd5e1';
      ctx.lineWidth = 2;
      const bearX = x + w - 16 - (1 - sim.clutchEngagement) * 8;
      ctx.beginPath();
      ctx.moveTo(ppX + 7, shaftY - 24);
      ctx.lineTo(bearX, shaftY - 8);
      ctx.moveTo(ppX + 7, shaftY + 24);
      ctx.lineTo(bearX, shaftY + 8);
      ctx.stroke();

      // Throw-out bearing collar
      ctx.fillStyle = '#e0a84b';
      ctx.fillRect(bearX - 3, shaftY - 10, 8, 20);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 9px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('CLUTCH', x + w / 2, y + h - 7);
    }

    _drawMiniGearbox(ctx, x, y, w, h, shaftY, sim) {
      roundRect(ctx, x, y, w, h, 8);
      ctx.fillStyle = 'rgba(22, 28, 38, 0.92)';
      ctx.fill();
      ctx.strokeStyle = sim.grindIntensity > 0.1 ? '#ef4444' : '#536278';
      ctx.lineWidth = 1.6;
      ctx.stroke();

      const topY = shaftY - 4;
      const botY = shaftY + 34;

      // Input shaft (left) & Output shaft (right, collinear)
      drawRotatingShaft(ctx, x, x + 36, topY, 4.5, sim.inputAngle);
      drawRotatingShaft(ctx, x + 40, x + w, topY, 4.5, sim.outputAngle);
      // Countershaft (bottom)
      drawRotatingShaft(ctx, x + 16, x + w - 14, botY, 4.5, sim.counterAngle);

      // Head constant-mesh pair (left)
      const headActive = sim.gear !== 'N' && sim.gear !== '4';
      drawGearSide(ctx, x + 26, topY, 13, 9, sim.inputAngle, 14, { active: headActive });
      drawGearSide(ctx, x + 26, botY, 21, 9, sim.counterAngle, 20, { active: headActive });

      // Speed gear pairs (4-direct, 3, 2, 1, 5, R)
      const pairs = [
        { g: '3', gx: x + 64, topH: 17, botH: 17 },
        { g: '2', gx: x + 88, topH: 20, botH: 14 },
        { g: '1', gx: x + 112, topH: 23, botH: 11 },
        { g: '5', gx: x + 134, topH: 13, botH: 21 },
        { g: 'R', gx: x + 152, topH: 16, botH: 11 }
      ];

      for (const p of pairs) {
        const active = sim.gear === p.g;
        drawGearSide(ctx, p.gx, topY, p.topH, 8, sim.gearAngles[p.g], 16, { active });
        drawGearSide(ctx, p.gx, botY, p.botH, 8, sim.counterAngle, 14, { active });
      }

      // 3 Sliding Brass Synchro Sleeves on top shaft
      const sleeves = [
        { x: x + 48 + sim.sleevePos['34'] * 9, active: sim.gear === '3' || sim.gear === '4' },
        { x: x + 100 + sim.sleevePos['12'] * 8, active: sim.gear === '1' || sim.gear === '2' },
        { x: x + 143 + sim.sleevePos['5R'] * 6, active: sim.gear === '5' || sim.gear === 'R' }
      ];
      for (const sl of sleeves) {
        ctx.fillStyle = sl.active ? '#f59e0b' : '#b8832c';
        roundRect(ctx, sl.x - 4, topY - 10, 8, 20, 2);
        ctx.fill();
        ctx.strokeStyle = '#1f2631';
        ctx.lineWidth = 1;
        ctx.stroke();
      }

      // Label
      ctx.fillStyle = sim.gear === 'N' ? '#94a3b8' : '#fcd34d';
      ctx.font = '700 9px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(
        sim.gear === 'N' ? '5-SPD GEARBOX (N)' : `GEAR ${sim.gear} (${sim.activeGearRatio.toFixed(2)}:1)`,
        x + w / 2,
        y + h - 6
      );
    }

    // ========================================================================
    // VIEW 2A: STAGE 1 CLOSE-UP — 4-CYLINDER ENGINE, 4-STROKE & FLYWHEEL
    // ========================================================================
    renderEngineCloseUp(ctx, w, h, sim, uiState) {
      drawBlueprintGrid(ctx, w, h);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('STAGE 1 CLOSE-UP: 4-CYLINDER FOUR-STROKE ENGINE & STEEL FLYWHEEL', 16, 22);

      if (!sim.installed.engine) {
        drawMountingBay(
          ctx, w * 0.14, h * 0.18, w * 0.72, h * 0.64,
          'EMPTY ENGINE BAY', 'Click here or press "Drop In Engine" to install the 2.0L Inline-4',
          this.time, this.hoverId === 'slot_engine', true
        );
        this._registerHit(ctx, 'slot_engine', 'install_engine', w * 0.14, h * 0.18, w * 0.72, h * 0.64);
        return;
      }

      const anim = easeOutBack(this.installAnim.engine);
      ctx.save();
      ctx.translate(0, (1 - anim) * -40);

      // Left Panel: 4-Cylinder Engine Cutaway
      const engLeft = 26;
      const engW = w * 0.57;
      const engTop = 44;
      const engH = h - 72;

      // Engine block casing
      roundRect(ctx, engLeft, engTop, engW, engH, 12);
      ctx.fillStyle = '#181f2a';
      ctx.fill();
      ctx.strokeStyle = '#3b485c';
      ctx.lineWidth = 2;
      ctx.stroke();

      // Overhead valve cover
      roundRect(ctx, engLeft + 10, engTop + 8, engW - 20, 30, 6);
      ctx.fillStyle = '#253041';
      ctx.fill();
      ctx.strokeStyle = '#475569';
      ctx.lineWidth = 1.2;
      ctx.stroke();

      ctx.fillStyle = '#cbd5e1';
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText('DOHC 16V CYLINDER HEAD  ·  FIRING ORDER: 1 – 3 – 4 – 2', engLeft + engW / 2, engTop + 26);

      const crankY = engTop + engH - 54;
      const boreTop = engTop + 48;
      const crankR = 25;
      const rodLen = Math.max(66, crankY - boreTop - 68);
      const firingOffsets = [0, Math.PI, Math.PI * 3, Math.PI * 2]; // 1-3-4-2 across 720°
      const strokeLabels = ['POWER', 'EXHAUST', 'INTAKE', 'COMPRESS'];
      const strokeColors = ['#fb923c', '#94a3b8', '#38bdf8', '#facc15'];

      const cylCount = 4;
      const spacing = (engW - 50) / cylCount;
      const boreW = Math.min(54, spacing * 0.66);

      // Crankshaft main centerline
      drawRotatingShaft(ctx, engLeft + 16, engLeft + engW - 14, crankY, 9, sim.flywheelAngle);

      for (let c = 0; c < cylCount; c++) {
        const cx = engLeft + 25 + spacing * (c + 0.5);
        const cycle = ((sim.crankAngle + firingOffsets[c]) % (TWO_PI * 2) + TWO_PI * 2) % (TWO_PI * 2);
        const phase = Math.floor(cycle / Math.PI); // 0=Power, 1=Exhaust, 2=Intake, 3=Compress
        const theta = cycle % TWO_PI; // 0 = TDC, PI = BDC

        // Exact slider-crank piston geometry
        const pinX = cx + Math.sin(theta) * crankR * 0.58; // Slight foreshortened perspective
        const pinY = crankY - Math.cos(theta) * crankR;
        const pistonPinY = boreTop + 34 + (1 - Math.cos(theta)) * crankR;
        const pistonTopY = pistonPinY - 14;

        // Cylinder bore cavity
        ctx.fillStyle = '#0c1017';
        ctx.fillRect(cx - boreW / 2, boreTop, boreW, crankY - boreTop - 22);
        ctx.strokeStyle = '#475569';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(cx - boreW / 2, boreTop, boreW, crankY - boreTop - 22);

        // Combustion gas chamber coloring
        const gasH = Math.max(4, pistonTopY - boreTop);
        let fillGas = 'rgba(30, 41, 59, 0.4)';
        if (sim.engineRunning) {
          if (phase === 0) {
            const intensity = Math.max(0, 1 - (cycle / Math.PI) * 1.15);
            const g = ctx.createLinearGradient(0, boreTop, 0, pistonTopY);
            g.addColorStop(0, `rgba(254, 240, 138, ${0.3 + intensity * 0.7})`);
            g.addColorStop(0.5, `rgba(249, 115, 22, ${0.25 + intensity * 0.65})`);
            g.addColorStop(1, `rgba(220, 38, 38, ${0.12 + intensity * 0.3})`);
            fillGas = g;
          } else if (phase === 1) {
            fillGas = 'rgba(148, 163, 184, 0.28)';
          } else if (phase === 2) {
            fillGas = 'rgba(56, 189, 248, 0.28)';
          } else {
            const squeeze = (cycle - Math.PI * 3) / Math.PI;
            fillGas = `rgba(250, 204, 21, ${0.15 + squeeze * 0.45})`;
          }
        }
        ctx.fillStyle = fillGas;
        ctx.fillRect(cx - boreW / 2 + 1, boreTop + 1, boreW - 2, gasH);

        // Intake (left) & Exhaust (right) poppet valves opening during their strokes!
        const intakeLift = phase === 2 ? Math.sin(cycle - Math.PI * 2) * 8 : 0;
        const exhaustLift = phase === 1 ? Math.sin(cycle - Math.PI) * 8 : 0;

        // Intake valve (blue stem)
        ctx.strokeStyle = '#38bdf8';
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(cx - boreW * 0.24, boreTop - 10 + intakeLift);
        ctx.lineTo(cx - boreW * 0.24, boreTop + 3 + intakeLift);
        ctx.moveTo(cx - boreW * 0.36, boreTop + 3 + intakeLift);
        ctx.lineTo(cx - boreW * 0.12, boreTop + 3 + intakeLift);
        ctx.stroke();

        // Exhaust valve (orange-gray stem)
        ctx.strokeStyle = '#fb923c';
        ctx.beginPath();
        ctx.moveTo(cx + boreW * 0.24, boreTop - 10 + exhaustLift);
        ctx.lineTo(cx + boreW * 0.24, boreTop + 3 + exhaustLift);
        ctx.moveTo(cx + boreW * 0.12, boreTop + 3 + exhaustLift);
        ctx.lineTo(cx + boreW * 0.36, boreTop + 3 + exhaustLift);
        ctx.stroke();

        // Center spark plug & spark burst at ignition!
        ctx.fillStyle = '#e2e8f0';
        ctx.fillRect(cx - 2, boreTop - 9, 4, 11);
        if (sim.engineRunning && phase === 0 && cycle < 0.42) {
          ctx.beginPath();
          ctx.arc(cx, boreTop + 5, 8, 0, TWO_PI);
          ctx.fillStyle = 'rgba(254, 249, 195, 0.92)';
          ctx.fill();
        }

        // Crank web & counterweights
        ctx.strokeStyle = '#475569';
        ctx.lineWidth = 7;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(cx, crankY);
        ctx.lineTo(pinX, pinY);
        ctx.stroke();

        // Connecting rod
        ctx.strokeStyle = '#cbd5e1';
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.moveTo(cx, pistonPinY);
        ctx.lineTo(pinX, pinY);
        ctx.stroke();

        // Piston body & compression rings
        const pGrad = ctx.createLinearGradient(cx - boreW / 2, 0, cx + boreW / 2, 0);
        pGrad.addColorStop(0, '#64748b');
        pGrad.addColorStop(0.4, '#e2e8f0');
        pGrad.addColorStop(1, '#475569');
        ctx.fillStyle = pGrad;
        roundRect(ctx, cx - boreW / 2 + 2, pistonTopY, boreW - 4, 26, 3);
        ctx.fill();
        ctx.strokeStyle = '#1e293b';
        ctx.lineWidth = 1.2;
        ctx.stroke();

        // Piston rings
        ctx.strokeStyle = '#334155';
        ctx.beginPath();
        ctx.moveTo(cx - boreW / 2 + 3, pistonTopY + 5);
        ctx.lineTo(cx + boreW / 2 - 3, pistonTopY + 5);
        ctx.moveTo(cx - boreW / 2 + 3, pistonTopY + 9);
        ctx.lineTo(cx + boreW / 2 - 3, pistonTopY + 9);
        ctx.stroke();

        // Wrist pin & crank journal dot
        ctx.fillStyle = '#1e293b';
        ctx.beginPath(); ctx.arc(cx, pistonPinY, 3.5, 0, TWO_PI); ctx.fill();
        ctx.fillStyle = '#f59e0b';
        ctx.beginPath(); ctx.arc(pinX, pinY, 4, 0, TWO_PI); ctx.fill();

        // Cylinder number + live 4-stroke label underneath
        ctx.textAlign = 'center';
        ctx.fillStyle = '#94a3b8';
        ctx.font = '700 9.5px "SF Mono", monospace';
        ctx.fillText(`CYL ${c + 1}`, cx, engTop + engH - 22);
        ctx.fillStyle = sim.engineRunning ? strokeColors[phase] : '#64748b';
        ctx.font = '800 9.5px "SF Mono", monospace';
        ctx.fillText(sim.engineRunning ? strokeLabels[phase] : 'IDLE', cx, engTop + engH - 9);
      }

      // Right Panel: Flywheel Assembly (Top) + Live RPM Ripple Oscilloscope (Bottom)
      const rightX = engLeft + engW + 18;
      const rightW = w - rightX - 24;
      const fwBoxH = (engH - 14) * 0.57;

      roundRect(ctx, rightX, engTop, rightW, fwBoxH, 12);
      ctx.fillStyle = '#181f2a';
      ctx.fill();
      ctx.strokeStyle = '#3b485c';
      ctx.lineWidth = 1.6;
      ctx.stroke();

      const fwCx = rightX + rightW / 2;
      const fwCy = engTop + fwBoxH * 0.54;
      const fwR = Math.min(rightW * 0.34, fwBoxH * 0.37);

      ctx.fillStyle = '#e2e8f0';
      ctx.font = '700 11px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillText(sim.installed.flywheel ? 'STEEL FLYWHEEL (BOLTED)' : 'BARE CRANK FLANGE', fwCx, engTop + 19);

      if (sim.installed.flywheel) {
        drawGearFace(ctx, fwCx, fwCy, fwR, 38, sim.flywheelAngle, {
          fill: '#7c8b9e',
          fillLight: '#dce4f0',
          fillDark: '#3f4a5a',
          webFill: '#475569',
          toothH: 4,
          holes: 6,
          hubR: fwR * 0.25
        });
        // Machined clutch friction track ring
        ctx.beginPath();
        ctx.arc(fwCx, fwCy, fwR * 0.72, 0, TWO_PI);
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.5)';
        ctx.lineWidth = 6;
        ctx.stroke();
      } else {
        // Bare flange + dashed outline prompting flywheel bolt-on!
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.arc(fwCx, fwCy, fwR, 0, TWO_PI);
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.75)';
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();

        drawGearFace(ctx, fwCx, fwCy, fwR * 0.36, 8, sim.flywheelAngle, {
          fill: '#64748b',
          hubR: 7
        });
        ctx.fillStyle = '#fbbf24';
        ctx.font = '700 10px -apple-system, sans-serif';
        ctx.fillText('Click "Bolt On Flywheel" →', fwCx, engTop + fwBoxH - 12);
        this._registerHit(ctx, 'slot_flywheel', 'install_flywheel', rightX, engTop, rightW, fwBoxH);
      }

      // Bottom Right: Live RPM Smoothness Oscilloscope
      const scopeY = engTop + fwBoxH + 14;
      const scopeH = engH - fwBoxH - 14;
      roundRect(ctx, rightX, scopeY, rightW, scopeH, 10);
      ctx.fillStyle = '#0e131a';
      ctx.fill();
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 1.4;
      ctx.stroke();

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.textAlign = 'left';
      ctx.fillText('LIVE RPM SMOOTHNESS TRACE', rightX + 12, scopeY + 17);
      ctx.textAlign = 'right';
      ctx.fillStyle = sim.installed.flywheel ? '#4ade80' : '#fb923c';
      ctx.fillText(sim.installed.flywheel ? 'DAMPED (0.23 kg·m²)' : 'PULSING (0.055 kg·m²)', rightX + rightW - 12, scopeY + 17);

      // Draw scrolling RPM waveform centered around current RPM so pulsation is dramatic!
      const hist = sim.rpmHistory;
      const len = hist.length;
      let sum = 0;
      for (let i = 0; i < len; i++) sum += hist[i];
      const avg = sum / len;

      const gx = rightX + 12;
      const gw = rightW - 24;
      const gy = scopeY + 26;
      const gh = scopeH - 36;

      // Centerline
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.2)';
      ctx.beginPath(); ctx.moveTo(gx, gy + gh / 2); ctx.lineTo(gx + gw, gy + gh / 2); ctx.stroke();

      ctx.beginPath();
      for (let i = 0; i < len; i++) {
        const idx = (sim.rpmHistoryIdx + i) % len;
        const delta = hist[idx] - avg;
        const px = gx + (i / (len - 1)) * gw;
        const py = clamp(gy + gh / 2 - delta * 0.26, gy + 4, gy + gh - 4);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = sim.installed.flywheel ? '#4ade80' : '#f59e0b';
      ctx.lineWidth = 2.2;
      ctx.stroke();

      ctx.restore();
    }

    // ========================================================================
    // VIEW 2B: STAGE 2 CLOSE-UP — SINGLE-PLATE CLUTCH CROSS-SECTION
    // ========================================================================
    renderClutchCloseUp(ctx, w, h, sim) {
      drawBlueprintGrid(ctx, w, h);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('STAGE 2 CLOSE-UP: DRY SINGLE-PLATE CLUTCH & FRICTION BITE POINT', 16, 22);

      if (!sim.installed.clutch) {
        drawMountingBay(
          ctx, w * 0.14, h * 0.18, w * 0.72, h * 0.64,
          'OPEN BELLHOUSING', 'Click here or press "Bolt On Clutch" to install Friction Disc & Pressure Plate',
          this.time, this.hoverId === 'slot_clutch', true
        );
        this._registerHit(ctx, 'slot_clutch', 'install_clutch', w * 0.14, h * 0.18, w * 0.72, h * 0.64);
        return;
      }

      const cy = h * 0.45;
      const cx = w * 0.48;
      const gap = (1 - sim.clutchEngagement) * 34; // Exaggerated crisp mechanical travel

      const fwX = cx - 96;
      const discX = fwX + 26 + gap;
      const ppX = discX + 24 + gap * 0.35;
      const bearX = cx + 110 - (1 - sim.clutchEngagement) * 28;

      // Engine crankshaft entering from left
      drawRotatingShaft(ctx, 26, fwX, cy, 14, sim.flywheelAngle);

      // Transmission input shaft exiting right (splined to clutch hub!)
      drawRotatingShaft(ctx, discX, w - 34, cy, 11, sim.inputAngle, {
        stripeColor: 'rgba(56, 189, 248, 0.55)'
      });

      // Friction slip ember glow at contact face
      const heatGlow = clamp(sim.clutchHeatWatts / 3600 + (sim.clutchTempC - 55) / 220, 0, 1);
      if (heatGlow > 0.05) {
        const g = ctx.createRadialGradient(fwX + 18, cy, 8, fwX + 18, cy, 118);
        g.addColorStop(0, `rgba(255, 107, 43, ${0.75 * heatGlow})`);
        g.addColorStop(0.6, `rgba(245, 158, 11, ${0.28 * heatGlow})`);
        g.addColorStop(1, 'rgba(245, 158, 11, 0)');
        ctx.fillStyle = g;
        ctx.fillRect(fwX - 60, cy - 120, 180, 240);
      }

      // 1. Heavy Steel Flywheel (bolted to crankshaft)
      drawGearSide(ctx, fwX, cy, 98, 26, sim.flywheelAngle, 30, { stroke: '#94a3b8' });

      // Clutch Cover Basket (bolts to flywheel outer rim, encloses pressure plate & diaphragm spring)
      ctx.strokeStyle = '#64748b';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(fwX + 13, cy - 94);
      ctx.lineTo(ppX + 46, cy - 94);
      ctx.lineTo(ppX + 74, cy - 58);
      ctx.moveTo(fwX + 13, cy + 94);
      ctx.lineTo(ppX + 46, cy + 94);
      ctx.lineTo(ppX + 74, cy + 58);
      ctx.stroke();

      // 2. Organic Friction Disc + Torsional Damper Springs (moves axially on input shaft splines!)
      drawGearSide(ctx, discX, cy, 82, 14, sim.inputAngle, 22, {
        brass: true,
        active: heatGlow > 0.15,
        accent: '#ff6b2b'
      });
      // Splined hub center
      ctx.fillStyle = '#38bdf8';
      roundRect(ctx, discX - 10, cy - 18, 22, 36, 4);
      ctx.fill();
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 1.4;
      ctx.stroke();

      // 3. Cast-Iron Pressure Plate
      drawGearSide(ctx, ppX, cy, 84, 18, sim.flywheelAngle, 24, { stroke: '#94a3b8' });

      // 4. Radial Diaphragm Spring Fingers (pivots over fulcrum ring!)
      const fulcrumX = ppX + 36;
      ctx.strokeStyle = '#e2e8f0';
      ctx.lineWidth = 4;
      ctx.lineCap = 'round';
      // Top finger
      ctx.beginPath();
      ctx.moveTo(ppX + 9, cy - 72);
      ctx.lineTo(fulcrumX, cy - 52);
      ctx.lineTo(bearX - 10, cy - 22);
      // Bottom finger
      ctx.moveTo(ppX + 9, cy + 72);
      ctx.lineTo(fulcrumX, cy + 52);
      ctx.lineTo(bearX - 10, cy + 22);
      ctx.stroke();

      // Fulcrum pivot rings
      ctx.fillStyle = '#f59e0b';
      ctx.beginPath(); ctx.arc(fulcrumX, cy - 52, 4.5, 0, TWO_PI); ctx.fill();
      ctx.beginPath(); ctx.arc(fulcrumX, cy + 52, 4.5, 0, TWO_PI); ctx.fill();

      // 5. Throw-out (Release) Bearing + Hydraulic Fork
      roundRect(ctx, bearX - 10, cy - 28, 24, 56, 5);
      ctx.fillStyle = '#d49b38';
      ctx.fill();
      ctx.strokeStyle = '#1e293b';
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Clutch release fork pushing bearing left when pedal is pressed
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(bearX + 14, cy + 16);
      ctx.lineTo(bearX + 36, cy + 76);
      ctx.stroke();

      // Force clamping arrows showing pressure plate squeeze!
      if (sim.clutchEngagement > 0.08) {
        const alpha = sim.clutchEngagement;
        ctx.strokeStyle = `rgba(251, 191, 36, ${alpha})`;
        ctx.fillStyle = `rgba(251, 191, 36, ${alpha})`;
        ctx.lineWidth = 2.5;
        [-48, 48].forEach((dy) => {
          ctx.beginPath();
          ctx.moveTo(ppX + 26, cy + dy);
          ctx.lineTo(ppX + 12, cy + dy);
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(ppX + 10, cy + dy);
          ctx.lineTo(ppX + 17, cy + dy - 4);
          ctx.lineTo(ppX + 17, cy + dy + 4);
          ctx.closePath();
          ctx.fill();
        });
      }

      // Crisp Component Labels
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.textAlign = 'center';
      ctx.fillStyle = '#cbd5e1';
      ctx.fillText('FLYWHEEL', fwX, cy - 110);
      ctx.fillStyle = '#fbbf24';
      ctx.fillText('FRICTION DISC', discX, cy - 110);
      ctx.fillStyle = '#94a3b8';
      ctx.fillText('PRESSURE PLATE', ppX + 12, cy - 124);
      ctx.fillStyle = '#d49b38';
      ctx.fillText('THROW-OUT BEARING', bearX + 10, cy - 42);

      ctx.fillStyle = '#f59e0b';
      ctx.textAlign = 'left';
      ctx.fillText(`CRANKSHAFT`, 30, cy - 22);
      ctx.fillStyle = '#38bdf8';
      ctx.textAlign = 'right';
      ctx.fillText(`TO GEARBOX INPUT →`, w - 30, cy - 20);

      // Bottom Live Speed-Matching Bar Panel
      const barY = h - 72;
      roundRect(ctx, 24, barY, w - 48, 54, 9);
      ctx.fillStyle = 'rgba(15, 20, 28, 0.92)';
      ctx.fill();
      ctx.strokeStyle = '#2d3748';
      ctx.lineWidth = 1.2;
      ctx.stroke();

      const maxBarW = w - 280;
      const engFrac = clamp(sim.engineRpm / 6500, 0, 1);
      const inpFrac = clamp(sim.inputRpm / 6500, 0, 1);

      ctx.textAlign = 'left';
      ctx.font = '700 10.5px "SF Mono", monospace';
      ctx.fillStyle = '#fbbf24';
      ctx.fillText(`FLYWHEEL   ${String(Math.round(sim.engineRpm)).padStart(4, ' ')} RPM`, 38, barY + 20);
      ctx.fillStyle = '#1e293b';
      ctx.fillRect(190, barY + 11, maxBarW, 10);
      ctx.fillStyle = '#f59e0b';
      ctx.fillRect(190, barY + 11, maxBarW * engFrac, 10);

      ctx.fillStyle = '#38bdf8';
      ctx.fillText(`INPUT SHFT ${String(Math.round(sim.inputRpm)).padStart(4, ' ')} RPM`, 38, barY + 40);
      ctx.fillStyle = '#1e293b';
      ctx.fillRect(190, barY + 31, maxBarW, 10);
      ctx.fillStyle = '#38bdf8';
      ctx.fillRect(190, barY + 31, maxBarW * inpFrac, 10);

      // Lock / Slip badge on right
      const stateText = sim.clutchEngagement < 0.02
        ? 'DISCONNECTED'
        : sim.clutchLocked
          ? 'LOCKED 1:1'
          : `SLIPPING ${Math.round(sim.clutchTempC)}°C`;
      ctx.textAlign = 'right';
      ctx.fillStyle = sim.clutchLocked && sim.clutchEngagement > 0.05 ? '#4ade80' : sim.clutchEngagement < 0.02 ? '#94a3b8' : '#fb923c';
      ctx.fillText(stateText, w - 38, barY + 31);
    }

    // ========================================================================
    // VIEW 2C: STAGE 3 CLOSE-UP — 5-SPEED + REVERSE CONSTANT-MESH GEARBOX
    // ========================================================================
    renderGearboxCloseUp(ctx, w, h, sim, uiState) {
      drawBlueprintGrid(ctx, w, h);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('5-SPEED + REVERSE CONSTANT-MESH GEARBOX  ·  ALL SPEED GEARS ALWAYS MESHED', 16, 22);

      if (!sim.installed.gearbox) {
        drawMountingBay(
          ctx, w * 0.14, h * 0.18, w * 0.72, h * 0.64,
          'EMPTY TRANSMISSION TUNNEL', 'Click here or press "Install Gearbox" to bolt in the 5-Speed + Reverse gearset',
          this.time, this.hoverId === 'slot_gearbox', true
        );
        this._registerHit(ctx, 'slot_gearbox', 'install_gearbox', w * 0.14, h * 0.18, w * 0.72, h * 0.64);
        return;
      }

      const boxX = 36;
      const boxY = 44;
      const boxW = w - 72;
      const boxH = h - 102;

      // Cast aluminum gearbox housing
      roundRect(ctx, boxX, boxY, boxW, boxH, 14);
      ctx.fillStyle = '#161c26';
      ctx.fill();
      ctx.strokeStyle = sim.grindIntensity > 0.1 ? '#ef4444' : '#3d4c63';
      ctx.lineWidth = 2;
      ctx.stroke();

      const topY = boxY + boxH * 0.34;
      const botY = boxY + boxH * 0.72;
      const shaftGap = botY - topY;

      const xInEnd = boxX + boxW * 0.21;
      const xOutStart = boxX + boxW * 0.23;

      // Input Shaft (left top)
      drawRotatingShaft(ctx, 10, xInEnd, topY, 9, sim.inputAngle, { stripeColor: 'rgba(245, 158, 11, 0.55)' });
      // Output Shaft (collinear right top)
      drawRotatingShaft(ctx, xOutStart, w - 10, topY, 9, sim.outputAngle, { stripeColor: 'rgba(56, 189, 248, 0.55)' });
      // Countershaft / Layshaft (bottom)
      drawRotatingShaft(ctx, boxX + 36, boxX + boxW - 26, botY, 9, sim.counterAngle, { stripeColor: 'rgba(148, 163, 184, 0.55)' });

      // Constant-mesh Head Gear Pair (Input -> Countershaft)
      const headX = boxX + boxW * 0.15;
      const headTopR = shaftGap * 0.41;
      const headBotR = shaftGap - headTopR;
      const headActive = sim.gear !== 'N' && sim.gear !== '4';
      drawGearSide(ctx, headX, topY, headTopR, 20, sim.inputAngle, 18, { active: headActive });
      drawGearSide(ctx, headX, botY, headBotR, 20, sim.counterAngle, 26, { active: headActive });

      // Gear columns along Output Shaft (exact mechanical proportions!)
      // 4th is direct lock onto Input Shaft tip (xInEnd)
      const cols = [
        { g: '3', fx: 0.38, topFrac: 0.52, label: '3rd', sub: '1.38:1' },
        { g: '2', fx: 0.51, topFrac: 0.61, label: '2nd', sub: '2.05:1' },
        { g: '1', fx: 0.67, topFrac: 0.69, label: '1st', sub: '3.55:1' },
        { g: '5', fx: 0.80, topFrac: 0.37, label: '5th OD', sub: '0.78:1' },
        { g: 'R', fx: 0.92, topFrac: 0.46, label: 'REV', sub: '-3.30:1' }
      ];

      // Draw direct-drive 4th dog clutch cone on input shaft tip
      const is4 = sim.gear === '4';
      drawGearSide(ctx, xInEnd - 3, topY, 20, 11, sim.inputAngle, 14, { active: is4 });

      for (const c of cols) {
        const gx = boxX + boxW * c.fx;
        const active = sim.gear === c.g;
        const topR = shaftGap * c.topFrac;
        const botR = c.g === 'R' ? shaftGap * 0.28 : (shaftGap - topR);

        // Top gear (free-spinning on needle bearings around Output Shaft!)
        drawGearSide(ctx, gx, topY, topR, 18, sim.gearAngles[c.g], Math.round(topR * 0.65), { active });

        // Bottom gear (fixed to Countershaft!)
        drawGearSide(ctx, gx, botY, botR, 18, sim.counterAngle, Math.round(botR * 0.65), { active });

        // Extra Reverse Idler Gear sitting between Countershaft & Output Reverse Gear!
        if (c.g === 'R') {
          const idlerY = topY + topR + (botY - botR - (topY + topR)) / 2;
          const idlerR = Math.max(10, (botY - botR - (topY + topR)) / 2 + 2);
          drawGearSide(ctx, gx + 10, idlerY, idlerR, 14, sim.gearAngles.idler, 12, {
            active,
            accent: '#f87171',
            brass: !active
          });
          ctx.fillStyle = active ? '#fca5a5' : '#94a3b8';
          ctx.font = '700 8.5px "SF Mono", monospace';
          ctx.textAlign = 'center';
          ctx.fillText('IDLER', gx + 10, idlerY + 3);
        }

        // Labels above top gear
        ctx.textAlign = 'center';
        ctx.fillStyle = active ? '#fbbf24' : '#cbd5e1';
        ctx.font = '800 10px "SF Mono", monospace';
        ctx.fillText(c.label, gx, boxY + 17);
        ctx.fillStyle = active ? '#fde68a' : '#64748b';
        ctx.font = '600 9px "SF Mono", monospace';
        ctx.fillText(c.sub, gx, boxY + 29);
      }

      // Label 4th Direct
      ctx.textAlign = 'center';
      ctx.fillStyle = is4 ? '#fbbf24' : '#cbd5e1';
      ctx.font = '800 10px "SF Mono", monospace';
      ctx.fillText('4th DIRECT', boxX + boxW * 0.25, boxY + 17);
      ctx.fillStyle = is4 ? '#fde68a' : '#64748b';
      ctx.font = '600 9px "SF Mono", monospace';
      ctx.fillText('1.00:1', boxX + boxW * 0.25, boxY + 29);

      // 3 Sliding Brass Synchronizer Selector Hubs & Shift Forks on Output Shaft
      const sleeveDefs = [
        { key: '34', baseX: boxX + boxW * 0.30, shiftPx: 26, pos: -sim.sleevePos['34'], active: sim.gear === '3' || sim.gear === '4', name: '4–3' },
        { key: '12', baseX: boxX + boxW * 0.59, shiftPx: 26, pos: -sim.sleevePos['12'], active: sim.gear === '1' || sim.gear === '2', name: '2–1' },
        { key: '5R', baseX: boxX + boxW * 0.86, shiftPx: 20, pos: sim.sleevePos['5R'], active: sim.gear === '5' || sim.gear === 'R', name: '5–R' }
      ];

      // Smoothly interpolated brass sleeve slide along output shaft toward engaged gear
      const s34Off = -sim.sleevePos['34'] * 24;
      const s12Off = -sim.sleevePos['12'] * 22;
      const s5rOff = sim.sleevePos['5R'] * 18;
      const offsets = [s34Off, s12Off, s5rOff];

      sleeveDefs.forEach((sl, idx) => {
        const sx = sl.baseX + offsets[idx];
        // Brass synchro sleeve body
        roundRect(ctx, sx - 11, topY - 22, 22, 44, 4);
        ctx.fillStyle = sl.active ? '#f59e0b' : '#b8832c';
        ctx.fill();
        ctx.strokeStyle = '#1e293b';
        ctx.lineWidth = 1.5;
        ctx.stroke();

        // Shift fork groove & vertical rod up to shifter linkage
        ctx.fillStyle = '#0f172a';
        ctx.fillRect(sx - 3, topY - 22, 6, 44);
        ctx.strokeStyle = sl.active ? '#fcd34d' : '#64748b';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(sx, topY - 22);
        ctx.lineTo(sx, topY - 38);
        ctx.stroke();
      });

      // Live Torque Flow Path through exact active gear mesh!
      if (uiState.showPowerFlow && sim.gear !== 'N' && Math.abs(sim.inputRpm) > 40) {
        const isBraking = sim.clutchTorqueNm < -5 && sim.installed.drivetrain;
        const pwr = clamp(Math.abs(sim.clutchTorqueNm) / 120, 0.25, 1);
        let pts;
        if (sim.gear === '4') {
          // Direct drive bypasses countershaft!
          pts = [[14, topY], [w - 14, topY]];
        } else {
          const activeCol = cols.find((c) => c.g === sim.gear);
          const gx = boxX + boxW * activeCol.fx;
          pts = [
            [14, topY],
            [headX, topY],
            [headX, botY],
            [gx, botY],
            [gx, topY],
            [w - 14, topY]
          ];
        }
        drawTorquePath(ctx, pts, this.time, pwr, isBraking);
      }

      // Shaft speed labels inside gearbox
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.textAlign = 'left';
      ctx.fillStyle = '#fbbf24';
      ctx.fillText(`INPUT: ${Math.round(sim.inputRpm)} RPM`, boxX + 12, topY - 26);

      ctx.fillStyle = '#94a3b8';
      ctx.fillText(`COUNTERSHAFT: ${Math.round(sim.counterRpm)} RPM (REVERSED)`, boxX + 12, boxY + boxH - 10);

      ctx.textAlign = 'right';
      ctx.fillStyle = '#38bdf8';
      ctx.fillText(`OUTPUT: ${Math.round(sim.outputRpm)} RPM`, boxX + boxW - 12, topY - 26);

      // Bottom Equation Summary Strip
      const eqY = h - 46;
      roundRect(ctx, 36, eqY, w - 72, 34, 8);
      ctx.fillStyle = 'rgba(15, 20, 28, 0.92)';
      ctx.fill();
      ctx.strokeStyle = '#2d3748';
      ctx.stroke();

      ctx.textAlign = 'center';
      ctx.font = '700 11.5px "SF Mono", monospace';
      if (sim.gear === 'N') {
        ctx.fillStyle = '#94a3b8';
        ctx.fillText('NEUTRAL: All speed gears spin freely on bearings — Output Shaft uncoupled', w / 2, eqY + 21);
      } else {
        const r = sim.activeGearRatio;
        ctx.fillStyle = '#fcd34d';
        ctx.fillText(
          `GEAR ${sim.gear} (${r.toFixed(2)}:1)   ·   Output Speed = Input ÷ ${Math.abs(r).toFixed(2)}   ·   Torque × ${Math.abs(r).toFixed(2)}${sim.gear === '4' ? ' (DIRECT DRIVE!)' : sim.gear === '5' ? ' (OVERDRIVE!)' : sim.gear === 'R' ? ' (REVERSED!)' : ''}`,
          w / 2,
          eqY + 21
        );
      }
    }

    // ========================================================================
    // VIEW 2D: STAGE 4 CLOSE-UP — BRASS CONE SYNCHRONIZER & DOG CLUTCH
    // ========================================================================
    renderSynchroCloseUp(ctx, w, h, sim) {
      drawBlueprintGrid(ctx, w, h);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('STAGE 4 CLOSE-UP: BRASS BLOCKER RING (SYNCHRONIZER) & DOG CLUTCH MECHANISM', 16, 22);

      if (!sim.installed.synchros) {
        drawMountingBay(
          ctx, w * 0.14, h * 0.18, w * 0.72, h * 0.64,
          'SYNCHRONIZER ASSEMBLY', 'Click here or press "Install Synchros" to inspect brass blocker cones & dog teeth',
          this.time, this.hoverId === 'slot_synchros', true
        );
        this._registerHit(ctx, 'slot_synchros', 'install_synchros', w * 0.14, h * 0.18, w * 0.72, h * 0.64);
        return;
      }

      const cx = w * 0.5;
      const cy = h * 0.48;
      const gearDist = Math.min(185, w * 0.25);
      const leftX = cx - gearDist;
      const rightX = cx + gearDist;

      // Determine slide position (-1 = locked to 1st on left, +1 = locked to 2nd on right, 0 = Neutral)
      const slide = sim.sleevePos['12'];
      const grindShake = sim.grindIntensity > 0 ? Math.sin(this.time * 95) * 9 * sim.grindIntensity : 0;
      const sleeveX = cx + slide * (gearDist - 78) + grindShake;

      // Central Splined Output Shaft
      drawRotatingShaft(ctx, 32, w - 32, cy, 18, sim.outputAngle, {
        stripeColor: 'rgba(56, 189, 248, 0.55)'
      });

      // Left Gear (1st Gear — free-spinning on needle bearings!)
      drawGearSide(ctx, leftX, cy, 92, 42, sim.gearAngles['1'], 26, {
        active: sim.gear === '1'
      });
      // Needle roller bearing dots around output shaft inside 1st gear
      for (let i = -1; i <= 1; i += 2) {
        ctx.fillStyle = '#e2e8f0';
        for (let bx = -14; bx <= 14; bx += 7) {
          ctx.beginPath();
          ctx.arc(leftX + bx, cy + i * 21, 2.6, 0, TWO_PI);
          ctx.fill();
        }
      }
      // 1st Gear Conical Synchro Surface + Dog Teeth pointing right
      ctx.fillStyle = '#94a3b8';
      ctx.beginPath();
      ctx.moveTo(leftX + 21, cy - 48);
      ctx.lineTo(leftX + 44, cy - 38);
      ctx.lineTo(leftX + 44, cy + 38);
      ctx.lineTo(leftX + 21, cy + 48);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = '#1e293b';
      ctx.stroke();

      // Dog teeth ring on 1st gear
      drawGearSide(ctx, leftX + 30, cy, 48, 12, sim.gearAngles['1'], 18, { active: sim.gear === '1' });

      // Right Gear (2nd Gear — free-spinning on needle bearings!)
      drawGearSide(ctx, rightX, cy, 76, 42, sim.gearAngles['2'], 22, {
        active: sim.gear === '2'
      });
      for (let i = -1; i <= 1; i += 2) {
        ctx.fillStyle = '#e2e8f0';
        for (let bx = -14; bx <= 14; bx += 7) {
          ctx.beginPath();
          ctx.arc(rightX + bx, cy + i * 21, 2.6, 0, TWO_PI);
          ctx.fill();
        }
      }
      // 2nd Gear Conical Synchro Surface + Dog Teeth pointing left
      ctx.fillStyle = '#94a3b8';
      ctx.beginPath();
      ctx.moveTo(rightX - 21, cy - 48);
      ctx.lineTo(rightX - 44, cy - 38);
      ctx.lineTo(rightX - 44, cy + 38);
      ctx.lineTo(rightX - 21, cy + 48);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = '#1e293b';
      ctx.stroke();
      drawGearSide(ctx, rightX - 30, cy, 48, 12, sim.gearAngles['2'], 18, { active: sim.gear === '2' });

      // Brass Synchronizer Blocker Rings (only drawn when Synchros checkbox is ON!)
      if (sim.inputs.synchrosEnabled) {
        const leftTouch = slide < -0.2;
        const rightTouch = slide > 0.2;
        drawGearSide(ctx, leftX + 49, cy, 42, 13, leftTouch ? sim.outputAngle : sim.gearAngles['1'], 20, {
          brass: true,
          active: leftTouch && sim.shiftState === 'syncing'
        });
        drawGearSide(ctx, rightX - 49, cy, 42, 13, rightTouch ? sim.outputAngle : sim.gearAngles['2'], 20, {
          brass: true,
          active: rightTouch && sim.shiftState === 'syncing'
        });
      }

      // Fixed Splined Hub in center (always rotates at Output Shaft speed!)
      drawGearSide(ctx, cx, cy, 46, 36, sim.outputAngle, 16, { stroke: '#38bdf8' });

      // Sliding Selector Sleeve (slides left/right over hub & locks onto gear dog teeth!)
      ctx.save();
      roundRect(ctx, sleeveX - 28, cy - 58, 56, 18, 4);
      roundRect(ctx, sleeveX - 28, cy + 40, 56, 18, 4);
      ctx.fillStyle = sim.grindIntensity > 0.1 ? '#ef4444' : '#e2e8f0';
      ctx.fill();
      ctx.strokeStyle = '#0f172a';
      ctx.lineWidth = 1.6;
      ctx.stroke();

      // Top & bottom collar halves
      ctx.fillStyle = sim.grindIntensity > 0.1 ? '#dc2626' : '#cbd5e1';
      roundRect(ctx, sleeveX - 28, cy - 58, 56, 18, 4);
      ctx.fill(); ctx.stroke();
      roundRect(ctx, sleeveX - 28, cy + 40, 56, 18, 4);
      ctx.fill(); ctx.stroke();

      // Shift Fork engaging the sleeve groove from above
      ctx.fillStyle = '#d49b38';
      roundRect(ctx, sleeveX - 9, cy - 92, 18, 40, 4);
      ctx.fill();
      ctx.strokeStyle = '#1e293b';
      ctx.stroke();

      // Shift rail bar
      ctx.fillStyle = '#64748b';
      ctx.fillRect(cx - 120, cy - 96, 240, 8);
      ctx.restore();

      // Grind sparks right at the dog teeth!
      if (sim.grindIntensity > 0.15) {
        this.spawnGrindSparks(sleeveX - 22, cy - 42, 3);
        ctx.fillStyle = '#f87171';
        ctx.font = '800 13px "SF Mono", monospace';
        ctx.textAlign = 'center';
        ctx.fillText('⚡ DOG TEETH CLASHING — SPEED MISMATCH! ⚡', cx, cy + 88);
      }
      for (const sp of this.sparks) {
        ctx.fillStyle = `rgba(253, 224, 71, ${clamp(sp.life / sp.maxLife, 0, 1)})`;
        ctx.beginPath(); ctx.arc(sp.x, sp.y, 2.5, 0, TWO_PI); ctx.fill();
      }

      // Clean Engineering Callout Labels
      ctx.textAlign = 'center';
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.fillStyle = '#cbd5e1';
      ctx.fillText('1ST GEAR (FREE-SPINNING)', leftX, cy - 104);
      ctx.fillText('2ND GEAR (FREE-SPINNING)', rightX, cy - 90);
      ctx.fillStyle = '#d49b38';
      ctx.fillText('SHIFT FORK + SLEEVE', sleeveX, cy - 106);

      if (sim.inputs.synchrosEnabled) {
        ctx.fillStyle = '#f0c46c';
        ctx.fillText('BRASS SYNCHRO', leftX + 52, cy + 62);
        ctx.fillText('BRASS SYNCHRO', rightX - 52, cy + 62);
      } else {
        ctx.fillStyle = '#f87171';
        ctx.fillText('NO SYNCHROS (CRASH-BOX MODE!)', cx, cy + 66);
      }

      // Live Speed Comparison Readout Box at bottom
      const rY = h - 54;
      roundRect(ctx, 24, rY, w - 48, 40, 8);
      ctx.fillStyle = 'rgba(15, 20, 28, 0.92)';
      ctx.fill();
      ctx.strokeStyle = '#2d3748';
      ctx.stroke();

      const g1Rpm = Math.round(sim.inputRpm / NS.GEAR_RATIOS['1']);
      const g2Rpm = Math.round(sim.inputRpm / NS.GEAR_RATIOS['2']);
      const outRpm = Math.round(sim.outputRpm);

      ctx.font = '700 11px "SF Mono", monospace';
      ctx.textAlign = 'left';
      ctx.fillStyle = '#fbbf24';
      ctx.fillText(`1ST GEAR: ${g1Rpm} RPM`, 42, rY + 24);
      ctx.textAlign = 'center';
      ctx.fillStyle = '#38bdf8';
      ctx.fillText(`OUTPUT SHAFT & SLEEVE: ${outRpm} RPM`, w / 2, rY + 24);
      ctx.textAlign = 'right';
      ctx.fillStyle = '#fbbf24';
      ctx.fillText(`2ND GEAR: ${g2Rpm} RPM`, w - 42, rY + 24);
    }

    // ========================================================================
    // VIEW 2E: STAGE 5 CLOSE-UP — TOP-DOWN OPEN DIFFERENTIAL & AXLES
    // ========================================================================
    renderDiffCloseUp(ctx, w, h, sim) {
      drawBlueprintGrid(ctx, w, h);

      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 11px "SF Mono", ui-monospace, monospace';
      ctx.textAlign = 'left';
      ctx.fillText('STAGE 5 CLOSE-UP: 3.90:1 FINAL DRIVE & OPEN DIFFERENTIAL (TOP-DOWN VIEW)', 16, 22);

      if (!sim.installed.drivetrain) {
        drawMountingBay(
          ctx, w * 0.14, h * 0.18, w * 0.72, h * 0.64,
          'REAR AXLE & DIFFERENTIAL BAY', 'Click here or press "Bolt On Drivetrain" to install Final Drive, Diff & Tires',
          this.time, this.hoverId === 'slot_drivetrain', true
        );
        this._registerHit(ctx, 'slot_drivetrain', 'install_drivetrain', w * 0.14, h * 0.18, w * 0.72, h * 0.64);
        return;
      }

      const cx = w * 0.5;
      const cy = h * 0.54;

      // Vertical Driveshaft coming down from Gearbox at top center
      ctx.save();
      ctx.translate(cx, 38);
      ctx.rotate(Math.PI / 2);
      drawRotatingShaft(ctx, 0, cy - 118, 0, 10, sim.outputAngle, { stripeColor: 'rgba(245, 158, 11, 0.55)' });
      ctx.restore();

      // Pinion Bevel Gear (at end of driveshaft)
      ctx.save();
      ctx.translate(cx, cy - 72);
      ctx.rotate(Math.PI / 2);
      drawGearSide(ctx, 0, 0, 22, 20, sim.outputAngle, 14, { active: Math.abs(sim.wheelTorqueNm) > 20 });
      ctx.restore();

      // Left & Right Axle Half-Shafts
      const wheelOffset = Math.min(245, w * 0.34);
      drawRotatingShaft(ctx, cx - wheelOffset, cx - 32, cy, 11, sim.wheelLeftAngle, { stripeColor: 'rgba(56, 189, 248, 0.6)' });
      drawRotatingShaft(ctx, cx + 32, cx + wheelOffset, cy, 11, sim.wheelRightAngle, { stripeColor: 'rgba(56, 189, 248, 0.6)' });

      // Differential Carrier Cage (rotates with Ring Gear at average wheel speed!)
      roundRect(ctx, cx - 72, cy - 58, 144, 116, 14);
      ctx.fillStyle = 'rgba(30, 41, 59, 0.85)';
      ctx.fill();
      ctx.strokeStyle = '#64748b';
      ctx.lineWidth = 3;
      ctx.stroke();

      // Large 3.90:1 Ring Gear mounted on left side of carrier
      drawGearSide(ctx, cx - 54, cy, 66, 18, sim.wheelAngle, 34, {
        active: Math.abs(sim.wheelTorqueNm) > 20
      });

      // Left & Right Side Bevel Gears (splined to Left & Right axles)
      drawGearSide(ctx, cx - 26, cy, 30, 14, sim.wheelLeftAngle, 16, { brass: true });
      drawGearSide(ctx, cx + 26, cy, 30, 14, sim.wheelRightAngle, 16, { brass: true });

      // Top & Bottom Spider Bevel Gears (ONLY spin on their own pin when Left RPM != Right RPM!)
      const spiderSpinning = Math.abs(sim.spiderRpm) > 3;
      ctx.save();
      ctx.translate(cx, cy - 34);
      ctx.rotate(Math.PI / 2);
      drawGearSide(ctx, 0, 0, 18, 13, sim.spiderAngle, 12, {
        active: spiderSpinning,
        accent: '#38bdf8'
      });
      ctx.restore();

      ctx.save();
      ctx.translate(cx, cy + 34);
      ctx.rotate(Math.PI / 2);
      drawGearSide(ctx, 0, 0, 18, 13, -sim.spiderAngle, 12, {
        active: spiderSpinning,
        accent: '#38bdf8'
      });
      ctx.restore();

      // Spider cross-pin
      ctx.strokeStyle = '#94a3b8';
      ctx.lineWidth = 4;
      ctx.beginPath(); ctx.moveTo(cx, cy - 52); ctx.lineTo(cx, cy + 52); ctx.stroke();

      // Left & Right Rear Tires (Top-Down rolling tread!)
      this._drawTopDownTire(ctx, cx - wheelOffset - 22, cy, 42, 108, sim.wheelLeftAngle, sim.wheelLeftRpm, 'LEFT TIRE');
      this._drawTopDownTire(ctx, cx + wheelOffset + 22, cy, 42, 108, sim.wheelRightAngle, sim.wheelRightRpm, 'RIGHT TIRE');

      // Labels & Cornering Info
      ctx.textAlign = 'center';
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.fillStyle = '#fbbf24';
      ctx.fillText('DRIVESHAFT + PINION', cx, 42);
      ctx.fillStyle = '#cbd5e1';
      ctx.fillText('3.90:1 RING GEAR', cx - 108, cy - 54);
      ctx.fillStyle = spiderSpinning ? '#38bdf8' : '#94a3b8';
      ctx.fillText(
        spiderSpinning
          ? `SPIDER GEARS SPINNING (${Math.round(Math.abs(sim.spiderRpm))} RPM)`
          : 'SPIDER GEARS STATIONARY (DRIVING STRAIGHT)',
        cx,
        cy + 82
      );

      // Steering Angle Mini Indicator top-right
      const steer = sim.inputs.steerDeg;
      ctx.textAlign = 'right';
      ctx.fillStyle = Math.abs(steer) > 1 ? '#fbbf24' : '#94a3b8';
      ctx.fillText(
        steer === 0 ? 'STEERING: STRAIGHT (0°)' : `STEERING: ${steer > 0 ? 'RIGHT' : 'LEFT'} ${Math.abs(steer)}°`,
        w - 22,
        42
      );
    }

    _drawTopDownTire(ctx, cx, cy, tw, th, angle, rpm, label) {
      const x = cx - tw / 2;
      const y = cy - th / 2;
      roundRect(ctx, x, y, tw, th, 8);
      ctx.fillStyle = '#0c1016';
      ctx.fill();
      ctx.strokeStyle = '#475569';
      ctx.lineWidth = 2;
      ctx.stroke();

      // Animated scrolling tire tread chevrons
      ctx.save();
      roundRect(ctx, x + 2, y + 2, tw - 4, th - 4, 6);
      ctx.clip();
      const treadStep = 18;
      const offset = ((angle * 16) % treadStep + treadStep) % treadStep;
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 2.4;
      for (let ty = y - treadStep; ty < y + th + treadStep; ty += treadStep) {
        const yy = ty + offset;
        ctx.beginPath();
        ctx.moveTo(x + 4, yy);
        ctx.lineTo(cx, yy - 6);
        ctx.lineTo(x + tw - 4, yy);
        ctx.stroke();
      }
      ctx.restore();

      ctx.textAlign = 'center';
      ctx.fillStyle = '#cbd5e1';
      ctx.font = '700 10px "SF Mono", monospace';
      ctx.fillText(label, cx, y - 10);
      ctx.fillStyle = '#38bdf8';
      ctx.font = '700 11.5px "SF Mono", monospace';
      ctx.fillText(`${Math.round(rpm)} RPM`, cx, y + th + 16);
    }

    // Record hitbox in CSS viewport coordinates (using current canvas transform)
    _registerHit(ctx, id, action, x, y, w, h) {
      const m = ctx.getTransform();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const p1 = m.transformPoint(new DOMPoint(x, y));
      const p2 = m.transformPoint(new DOMPoint(x + w, y + h));
      const rx = Math.min(p1.x, p2.x) / dpr;
      const ry = Math.min(p1.y, p2.y) / dpr;
      const rw = Math.abs(p2.x - p1.x) / dpr;
      const rh = Math.abs(p2.y - p1.y) / dpr;

      this.hitRegions.push({ id, action, x: rx, y: ry, w: rw, h: rh });

      // Subtle hover highlight ring directly on the canvas
      if (this.hoverId === id && action === 'inspect') {
        ctx.save();
        roundRect(ctx, x - 3, y - 3, w + 6, h + 6, 10);
        ctx.strokeStyle = 'rgba(251, 191, 36, 0.85)';
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  function easeOutBack(t) {
    const c1 = 1.70158;
    const c3 = c1 + 1;
    const u = clamp(t, 0, 1);
    return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2);
  }

  NS.CutawayRenderer = CutawayRenderer;
})(window.ManualCar);
