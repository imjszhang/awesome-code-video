(function () {
  'use strict';

  const UOL = (window.UpOverLava = window.UpOverLava || {});

  class Renderer {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.dpr = 1;
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;

      // Pre-generate deterministic parallax volcanic mountain profiles
      this.farPeaks = this._genMountainChain(18, 220, 390, 1400);
      this.midPeaks = this._genMountainChain(14, 340, 480, 1400);
      // Anchor glowing lava fissure cascades directly onto real mid-mountain peaks so they flow down the cliff face
      this.lavaFalls = [];
      for (let i = 1; i < this.midPeaks.pts.length - 1; i += 4) {
        const peak = this.midPeaks.pts[i];
        this.lavaFalls.push({
          x: peak.x,
          topY: peak.y + 22,
          w: UOL.rand(10, 16),
          drift: UOL.rand(-26, 26),
          phase: UOL.rand(0, Math.PI * 2),
        });
      }
      this.windStreaks = [];
      for (let i = 0; i < 16; i++) {
        this.windStreaks.push({
          x: UOL.rand(0, UOL.WORLD.WIDTH),
          y: UOL.rand(70, 560),
          len: UOL.rand(65, 160),
          speed: UOL.rand(0.8, 1.5),
          alpha: UOL.rand(0.14, 0.35),
        });
      }
    }

    _genMountainChain(count, minY, maxY, span) {
      const pts = [];
      const step = span / count;
      for (let i = 0; i <= count; i++) {
        const isPeak = i % 2 === 1;
        const y = isPeak ? UOL.rand(minY, (minY + maxY) * 0.55) : UOL.rand((minY + maxY) * 0.6, maxY);
        pts.push({ x: i * step, y, hasCrater: isPeak && Math.random() < 0.38 });
      }
      return { pts, span };
    }

    resize() {
      const parent = this.canvas.parentElement || document.body;
      const vw = parent.clientWidth || window.innerWidth;
      const vh = parent.clientHeight || window.innerHeight;
      this.dpr = Math.min(window.devicePixelRatio || 1, 2);

      this.canvas.width = Math.max(1, Math.floor(vw * this.dpr));
      this.canvas.height = Math.max(1, Math.floor(vh * this.dpr));
      this.canvas.style.width = vw + 'px';
      this.canvas.style.height = vh + 'px';

      // Fit virtual 1200x750 playfield inside viewport cleanly (cover-safe letterbox or full fill)
      const scaleX = vw / UOL.WORLD.WIDTH;
      const scaleY = vh / UOL.WORLD.HEIGHT;
      this.scale = Math.min(scaleX, scaleY);
      this.offsetX = (vw - UOL.WORLD.WIDTH * this.scale) * 0.5;
      this.offsetY = (vh - UOL.WORLD.HEIGHT * this.scale) * 0.5;
    }

    screenToWorld(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const x = (clientX - rect.left - this.offsetX) / this.scale;
      const y = (clientY - rect.top - this.offsetY) / this.scale;
      return { x, y };
    }

    render(state) {
      const ctx = this.ctx;
      const vw = this.canvas.width / this.dpr;
      const vh = this.canvas.height / this.dpr;

      ctx.save();
      ctx.scale(this.dpr, this.dpr);

      // Rich volcanic backdrop behind playfield bars
      ctx.fillStyle = '#0d0614';
      ctx.fillRect(0, 0, vw, vh);

      // Transform into 1200x750 logical world space with screen shake
      ctx.save();
      ctx.translate(this.offsetX + state.shakeX * this.scale, this.offsetY + state.shakeY * this.scale);
      ctx.scale(this.scale, this.scale);

      // Clip cleanly to playfield bounds
      ctx.beginPath();
      ctx.rect(0, 0, UOL.WORLD.WIDTH, UOL.WORLD.HEIGHT);
      ctx.clip();

      this._drawSkyAndParallax(ctx, state);
      this._drawWindStreaks(ctx, state);
      this._drawUpdrafts(ctx, state);
      this._drawAmbientEmbers(ctx, state.particles);
      this._drawPickups(ctx, state.pickups, state.time);
      this._drawHazardsBack(ctx, state);
      this._drawFurniture(ctx, state.furniture);

      // Draw escaped loose balloons behind/around house
      this._drawLooseBalloons(ctx, state.house.looseBalloons);

      // Draw the hero Up-inspired Balloon House + Balloon Cluster!
      this._drawBalloonStrings(ctx, state.house);
      this._drawHouse(ctx, state.house, state.time);
      this._drawBalloonBouquet(ctx, state.house, state.time);
      this._drawFrostShield(ctx, state.house, state.time);

      // Foreground lava sea (so sinking house submerges dramatically!)
      this._drawLavaOcean(ctx, state.lavaOcean, state.time);
      this._drawHazardsFront(ctx, state);
      this._drawParticles(ctx, state.particles);
      this._drawCallouts(ctx, state.particles);
      this._drawDangerVignette(ctx, state);

      ctx.restore();
      ctx.restore();
    }

    _drawSkyAndParallax(ctx, state) {
      const W = UOL.WORLD.WIDTH;
      const H = UOL.WORLD.HEIGHT;
      const zA = state.zonePrev;
      const zB = state.zone;
      const blend = state.zoneBlend;

      const skyTop = UOL.lerpColor(zA.skyTop, zB.skyTop, blend);
      const skyMid = UOL.lerpColor(zA.skyMid, zB.skyMid, blend);
      const skyLow = UOL.lerpColor(zA.skyLow, zB.skyLow, blend);

      const grad = ctx.createLinearGradient(0, 0, 0, H);
      grad.addColorStop(0, skyTop);
      grad.addColorStop(0.56, skyMid);
      grad.addColorStop(0.86, skyLow);
      grad.addColorStop(1, '#ff5914');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, W, H);

      // Soft warm volcanic moon / eclipsed caldera haze in upper sky
      const moonX = 960;
      const moonY = 135;
      const moonGlow = ctx.createRadialGradient(moonX, moonY, 12, moonX, moonY, 175);
      moonGlow.addColorStop(0, 'rgba(255, 228, 175, 0.32)');
      moonGlow.addColorStop(0.45, 'rgba(255, 130, 75, 0.12)');
      moonGlow.addColorStop(1, 'rgba(255, 80, 40, 0)');
      ctx.fillStyle = moonGlow;
      ctx.beginPath();
      ctx.arc(moonX, moonY, 175, 0, Math.PI * 2);
      ctx.fill();

      // Subtle glowing volcanic lightning flicker in Zone 3+
      if (state.zone.index >= 2 && Math.sin(state.time * 13.7) * Math.sin(state.time * 5.3) > 0.89) {
        ctx.fillStyle = 'rgba(255, 210, 175, 0.09)';
        ctx.fillRect(0, 0, W, H * 0.6);
      }

      // Far mountain range with glowing crater vents
      const farColor = UOL.lerpColor(zA.mountainFar, zB.mountainFar, blend);
      const farOffset = (state.scrollDist * 0.14) % this.farPeaks.span;
      this._drawMountainLayer(ctx, this.farPeaks, farOffset, farColor, true, state.time);

      // Mid mountain crags + glowing distant lava waterfalls
      const midColor = UOL.lerpColor(zA.mountainMid, zB.mountainMid, blend);
      const midOffset = (state.scrollDist * 0.32) % this.midPeaks.span;
      this._drawMountainLayer(ctx, this.midPeaks, midOffset, midColor, false, state.time);
      this._drawDistantLavaFalls(ctx, midOffset, state.time);

      // Rising bottom lava atmospheric glow
      const heatGrad = ctx.createLinearGradient(0, UOL.WORLD.LAVA_BASE_Y - 240, 0, UOL.WORLD.LAVA_BASE_Y + 20);
      heatGrad.addColorStop(0, 'rgba(255, 95, 20, 0)');
      heatGrad.addColorStop(1, state.zone.lavaGlow);
      ctx.fillStyle = heatGrad;
      ctx.fillRect(0, UOL.WORLD.LAVA_BASE_Y - 240, W, 270);

      // Subtle smoky volcanic ceiling mist at top edge
      const ceilGrad = ctx.createLinearGradient(0, 0, 0, 78);
      ceilGrad.addColorStop(0, 'rgba(15, 7, 22, 0.72)');
      ceilGrad.addColorStop(1, 'rgba(15, 7, 22, 0)');
      ctx.fillStyle = ceilGrad;
      ctx.fillRect(0, 0, W, 78);
    }

    _drawMountainLayer(ctx, chain, offset, color, showCraterGlow, time) {
      const span = chain.span;
      const H = UOL.WORLD.HEIGHT;
      for (let tile = -1; tile <= 1; tile++) {
        const baseX = tile * span - offset;
        if (baseX + span < -20 || baseX > UOL.WORLD.WIDTH + 20) continue;

        if (showCraterGlow) {
          for (let i = 0; i < chain.pts.length; i++) {
            const p = chain.pts[i];
            if (!p.hasCrater) continue;
            const px = baseX + p.x;
            const pulse = 0.65 + Math.sin(time * 2.4 + i) * 0.25;
            const cg = ctx.createRadialGradient(px, p.y, 4, px, p.y - 10, 72);
            cg.addColorStop(0, `rgba(255, 118, 36, ${0.42 * pulse})`);
            cg.addColorStop(1, 'rgba(255, 70, 20, 0)');
            ctx.fillStyle = cg;
            ctx.beginPath();
            ctx.arc(px, p.y - 6, 72, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        ctx.beginPath();
        ctx.moveTo(baseX, H);
        for (let i = 0; i < chain.pts.length; i++) {
          const p = chain.pts[i];
          ctx.lineTo(baseX + p.x, p.y);
        }
        ctx.lineTo(baseX + span, H);
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.fill();
      }
    }

    _drawDistantLavaFalls(ctx, midOffset, time) {
      // Subtle glowing volcanic vents & molten cracks nestled organically along the mid-mountain ridges
      const span = this.midPeaks.span;
      for (let tile = -1; tile <= 1; tile++) {
        const baseX = tile * span - midOffset;
        for (let i = 0; i < this.lavaFalls.length; i++) {
          const lf = this.lavaFalls[i];
          const x0 = baseX + lf.x;
          if (x0 < -100 || x0 > UOL.WORLD.WIDTH + 100) continue;

          const topY = lf.topY + 34;
          const botY = UOL.WORLD.LAVA_BASE_Y + 4;
          const pulse = 0.72 + Math.sin(time * 2.6 + lf.phase) * 0.22;

          ctx.save();
          // Soft magma glow pooled along the cliff base
          const glow = ctx.createRadialGradient(x0, botY - 14, 6, x0, botY - 14, 78);
          glow.addColorStop(0, `rgba(255, 132, 34, ${0.34 * pulse})`);
          glow.addColorStop(0.6, `rgba(255, 76, 18, ${0.14 * pulse})`);
          glow.addColorStop(1, 'rgba(255, 60, 12, 0)');
          ctx.fillStyle = glow;
          ctx.beginPath();
          ctx.arc(x0, botY - 14, 78, 0, Math.PI * 2);
          ctx.fill();

          // Winding jagged volcanic fissure vein spilling down the dark basalt slope
          ctx.strokeStyle = `rgba(255, 118, 28, ${0.42 * pulse})`;
          ctx.lineWidth = 4;
          ctx.lineCap = 'round';
          ctx.lineJoin = 'round';
          ctx.beginPath();
          ctx.moveTo(x0, topY);
          ctx.lineTo(x0 + lf.drift * 0.38, UOL.lerp(topY, botY, 0.32));
          ctx.lineTo(x0 - lf.drift * 0.25, UOL.lerp(topY, botY, 0.64));
          ctx.lineTo(x0 + lf.drift * 0.55, botY);
          ctx.stroke();

          ctx.strokeStyle = `rgba(255, 224, 118, ${0.38 * pulse})`;
          ctx.lineWidth = 1.4;
          ctx.stroke();
          ctx.restore();
        }
      }
    }

    _drawWindStreaks(ctx, state) {
      const windAbs = Math.abs(state.windForce);
      const intensity = UOL.clamp((windAbs - 12) / 95, 0.08, 0.9);
      const dir = state.windForce >= 0 ? 1 : -1;

      ctx.save();
      ctx.lineCap = 'round';
      for (let i = 0; i < this.windStreaks.length; i++) {
        const s = this.windStreaks[i];
        const moveSpd = (dir * (110 + windAbs * 4.5) - state.scrollSpeed * 0.45) * s.speed;
        const x = ((s.x + state.time * moveSpd) % (UOL.WORLD.WIDTH + 240) + (UOL.WORLD.WIDTH + 240)) % (UOL.WORLD.WIDTH + 240) - 120;
        const y = s.y + Math.sin(state.time * 3 + i) * 7;

        ctx.strokeStyle = `rgba(255, 224, 194, ${s.alpha * intensity})`;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.quadraticCurveTo(x + s.len * 0.5, y - 6, x + s.len, y);
        ctx.stroke();
      }
      ctx.restore();
    }

    _drawUpdrafts(ctx, state) {
      for (let i = 0; i < state.updrafts.length; i++) {
        const u = state.updrafts[i];
        const alpha = u.getAlpha();
        if (alpha <= 0.01) continue;

        const left = u.x - u.width * 0.5;
        const topY = UOL.WORLD.CEILING_Y + 25;
        const botY = UOL.WORLD.LAVA_BASE_Y + 10;

        // Luminous warm-cyan rising column
        const colGrad = ctx.createLinearGradient(left, 0, left + u.width, 0);
        colGrad.addColorStop(0, 'rgba(130, 245, 255, 0)');
        colGrad.addColorStop(0.5, `rgba(155, 248, 255, ${0.18 * alpha})`);
        colGrad.addColorStop(1, 'rgba(130, 245, 255, 0)');
        ctx.fillStyle = colGrad;
        ctx.fillRect(left, topY, u.width, botY - topY);

        // Swirling upward air ribbons
        ctx.save();
        ctx.lineCap = 'round';
        for (let r = 0; r < 3; r++) {
          ctx.beginPath();
          const ribbonX = u.x + (r - 1) * (u.width * 0.24);
          for (let y = botY; y >= topY; y -= 22) {
            const wave = Math.sin(y * 0.025 + u.phase + r * 2.1) * 14;
            if (y === botY) ctx.moveTo(ribbonX + wave, y);
            else ctx.lineTo(ribbonX + wave, y);
          }
          ctx.strokeStyle =
            r === 1
              ? `rgba(255, 245, 175, ${0.42 * alpha})`
              : `rgba(128, 242, 255, ${0.34 * alpha})`;
          ctx.lineWidth = r === 1 ? 2.8 : 1.8;
          ctx.stroke();
        }

        // Floating upward chevron hints
        for (let c = 0; c < 4; c++) {
          const prog = ((state.time * 0.65 + c * 0.25) % 1);
          const cy = UOL.lerp(botY - 30, topY + 40, prog);
          const cAlpha = Math.sin(prog * Math.PI) * 0.5 * alpha;
          ctx.strokeStyle = `rgba(215, 255, 255, ${cAlpha})`;
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          ctx.moveTo(u.x - 14, cy + 7);
          ctx.lineTo(u.x, cy - 5);
          ctx.lineTo(u.x + 14, cy + 7);
          ctx.stroke();
        }
        ctx.restore();
      }
    }

    _drawAmbientEmbers(ctx, particles) {
      for (let i = 0; i < particles.ambientEmbers.length; i++) {
        const e = particles.ambientEmbers[i];
        const a = e.alpha * (0.65 + Math.sin(e.flicker) * 0.35);
        ctx.globalAlpha = a;
        ctx.fillStyle = e.hue;
        ctx.beginPath();
        ctx.arc(e.x, e.y, e.r, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    }

    // -------------------------------------------------------------------------
    // COLLECTIBLES
    // -------------------------------------------------------------------------
    _drawPickups(ctx, pickups, time) {
      for (let i = 0; i < pickups.length; i++) {
        const p = pickups[i];
        ctx.save();
        ctx.translate(p.x, p.y);

        if (p.kind === 'balloon' || p.kind === 'gold' || p.kind === 'frost') {
          // Soft pickup halo so stray balloons pop visually against volcano!
          const halo = ctx.createRadialGradient(0, 0, 8, 0, 0, 36);
          const haloColor =
            p.kind === 'gold'
              ? 'rgba(255, 224, 90, 0.52)'
              : p.kind === 'frost'
              ? 'rgba(130, 245, 255, 0.52)'
              : 'rgba(255, 255, 255, 0.24)';
          halo.addColorStop(0, haloColor);
          halo.addColorStop(1, 'rgba(255, 255, 255, 0)');
          ctx.fillStyle = halo;
          ctx.beginPath();
          ctx.arc(0, 0, 36, 0, Math.PI * 2);
          ctx.fill();

          // Curled loose string dangling below
          ctx.strokeStyle = 'rgba(255, 250, 235, 0.85)';
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(0, 20);
          ctx.bezierCurveTo(
            Math.sin(time * 6 + p.phase) * 11,
            34,
            -Math.sin(time * 5 + p.phase) * 10,
            46,
            Math.cos(time * 4 + p.phase) * 7,
            58
          );
          ctx.stroke();

          this._drawSingleBalloonShape(ctx, 0, 0, p.radius, p.color, p.kind, 0.15, time + p.phase);
        } else if (p.kind === 'helium') {
          // Pressurized Sky-Cyan Helium Tank on a tiny mini-balloon!
          const glow = ctx.createRadialGradient(0, 0, 8, 0, 0, 38);
          glow.addColorStop(0, 'rgba(92, 236, 255, 0.45)');
          glow.addColorStop(1, 'rgba(92, 236, 255, 0)');
          ctx.fillStyle = glow;
          ctx.beginPath();
          ctx.arc(0, 0, 38, 0, Math.PI * 2);
          ctx.fill();

          ctx.rotate(Math.sin(p.phase * 0.9) * 0.14);
          // Tank cylinder
          ctx.fillStyle = '#18b8d9';
          this._roundRect(ctx, -12, -16, 24, 34, 8);
          ctx.fill();
          ctx.strokeStyle = '#d9fcff';
          ctx.lineWidth = 2;
          ctx.stroke();

          // Shine stripe
          ctx.fillStyle = 'rgba(255,255,255,0.45)';
          ctx.fillRect(-7, -11, 4, 24);

          // Brass valve nozzle on top
          ctx.fillStyle = '#ffd159';
          ctx.fillRect(-4, -22, 8, 6);
          ctx.fillRect(-7, -24, 14, 3);

          // "He" label
          ctx.fillStyle = '#ffffff';
          ctx.font = '900 13px system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText('He', 1, 2);
        } else if (p.kind === 'crate') {
          // Attic Furniture Crate floating beneath two tiny red balloons!
          const glow = ctx.createRadialGradient(0, 0, 8, 0, 0, 40);
          glow.addColorStop(0, 'rgba(255, 214, 102, 0.46)');
          glow.addColorStop(1, 'rgba(255, 214, 102, 0)');
          ctx.fillStyle = glow;
          ctx.beginPath();
          ctx.arc(0, 0, 40, 0, Math.PI * 2);
          ctx.fill();

          // Tiny parachute/balloon strings
          ctx.strokeStyle = 'rgba(255,245,220,0.85)';
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.moveTo(-12, -14);
          ctx.lineTo(-7, -30);
          ctx.moveTo(12, -14);
          ctx.lineTo(7, -30);
          ctx.stroke();

          // Mini lift balloon
          ctx.fillStyle = '#ff5757';
          ctx.beginPath();
          ctx.ellipse(0, -34, 13, 10, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = 'rgba(255,255,255,0.45)';
          ctx.beginPath();
          ctx.ellipse(-4, -37, 4, 2.5, -0.4, 0, Math.PI * 2);
          ctx.fill();

          // Wooden attic crate
          ctx.rotate(Math.sin(p.phase) * 0.1);
          ctx.fillStyle = '#c47b39';
          this._roundRect(ctx, -16, -15, 32, 30, 4);
          ctx.fill();
          ctx.strokeStyle = '#6e3d14';
          ctx.lineWidth = 2.4;
          ctx.stroke();

          // Cross braces + piano icon accent
          ctx.beginPath();
          ctx.moveTo(-14, -13);
          ctx.lineTo(14, 13);
          ctx.moveTo(14, -13);
          ctx.lineTo(-14, 13);
          ctx.strokeStyle = '#91521e';
          ctx.lineWidth = 2.2;
          ctx.stroke();

          ctx.fillStyle = '#fff4c2';
          ctx.font = '900 13px system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText('★', 0, 1);
        }

        ctx.restore();
      }
    }

    // -------------------------------------------------------------------------
    // THE UP-INSPIRED VICTORIAN BALLOON HOUSE
    // -------------------------------------------------------------------------
    _drawBalloonStrings(ctx, house) {
      if (house.balloons.length === 0) return;
      const anchor = house.getChimneyAnchor();

      ctx.save();
      ctx.lineWidth = 1.35;
      for (let i = 0; i < house.balloons.length; i++) {
        const b = house.balloons[i];
        const knotX = b.x - Math.sin(b.tilt) * b.radius * 0.4;
        const knotY = b.y + b.radius * 1.06;
        const midX = (anchor.x + knotX) * 0.5 + (b.vx * -0.025);
        const midY = (anchor.y + knotY) * 0.5 + 8;

        ctx.strokeStyle =
          b.type === 'gold'
            ? 'rgba(255, 232, 130, 0.85)'
            : b.type === 'frost'
            ? 'rgba(180, 250, 255, 0.85)'
            : 'rgba(255, 248, 230, 0.62)';
        ctx.beginPath();
        ctx.moveTo(anchor.x, anchor.y);
        ctx.quadraticCurveTo(midX, midY, knotX, knotY);
        ctx.stroke();
      }
      ctx.restore();
    }

    _drawHouse(ctx, house, time) {
      ctx.save();
      ctx.translate(house.x, house.y);
      ctx.rotate(house.angle);

      // Brief white/red flicker on hit invulnerability
      if (house.invulnTimer > 0 && Math.floor(time * 20) % 2 === 0) {
        ctx.globalAlpha = 0.72;
      }

      // 1. Brick Chimney (behind main gable peak, where balloons attach!)
      ctx.save();
      ctx.fillStyle = '#a83b32';
      ctx.fillRect(8, -45, 16, 32);
      // Brick mortar detail
      ctx.strokeStyle = '#6b201b';
      ctx.lineWidth = 1.2;
      ctx.strokeRect(8, -45, 16, 32);
      ctx.fillStyle = '#c94c40';
      ctx.fillRect(9, -40, 6, 4);
      ctx.fillRect(16, -34, 7, 4);
      ctx.fillRect(10, -28, 6, 4);
      // Chimney stone cap
      ctx.fillStyle = '#d9cab8';
      ctx.fillRect(6, -48, 20, 5);
      // Helium pump glow ring on chimney!
      if (house.pumpFlash > 0.05) {
        ctx.fillStyle = `rgba(145, 247, 255, ${house.pumpFlash * 0.75})`;
        ctx.beginPath();
        ctx.arc(16, -47, 13 * house.pumpFlash + 4, 0, Math.PI * 2);
        ctx.fill();
      }
      // Twine knot collar tied around chimney
      ctx.fillStyle = '#fff2d6';
      ctx.fillRect(7, -44, 18, 3);
      ctx.restore();

      // 2. Main Victorian House Body (Painted-Lady Warm Cream-Yellow Clapboard)
      const bodyGrad = ctx.createLinearGradient(0, -16, 0, 34);
      bodyGrad.addColorStop(0, '#fff1b8');
      bodyGrad.addColorStop(0.7, '#f7d87c');
      bodyGrad.addColorStop(1, '#d9ab50');
      ctx.fillStyle = bodyGrad;
      ctx.fillRect(-36, -12, 54, 44);

      // Right-hand sunroom / side porch wing (mint-pastel siding!)
      ctx.fillStyle = '#9cd9c4';
      ctx.fillRect(16, -4, 22, 36);

      // Clapboard wood seams
      ctx.strokeStyle = 'rgba(138, 92, 32, 0.25)';
      ctx.lineWidth = 1;
      for (let ly = -6; ly <= 28; ly += 6) {
        ctx.beginPath();
        ctx.moveTo(-36, ly);
        ctx.lineTo(18, ly);
        ctx.stroke();
      }

      // Coral-pink Victorian corner trim & baseboard
      ctx.fillStyle = '#e86875';
      ctx.fillRect(-37, -12, 4, 45);
      ctx.fillRect(14, -12, 4, 45);
      ctx.fillRect(35, -4, 4, 37);

      // Wooden Front Porch Deck + Railings + Hanging Porch Lantern
      ctx.fillStyle = '#8c532b';
      ctx.fillRect(-40, 29, 82, 6);
      // Porch foundation beams dangling underneath (just like it ripped out of the ground!)
      ctx.fillStyle = '#5c3318';
      ctx.fillRect(-33, 35, 7, 6);
      ctx.fillRect(-10, 35, 6, 8);
      ctx.fillRect(12, 35, 7, 5);
      ctx.fillRect(28, 35, 6, 7);

      // White porch picket railing
      ctx.strokeStyle = '#fff5e4';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(-39, 21);
      ctx.lineTo(40, 21);
      for (let rx = -36; rx <= 38; rx += 8) {
        ctx.moveTo(rx, 21);
        ctx.lineTo(rx, 29);
      }
      ctx.stroke();

      // Porch Door (flashes wide open when tossing furniture!)
      if (house.doorOpenTimer > 0) {
        ctx.fillStyle = '#ffe580';
        ctx.fillRect(20, 6, 12, 23);
        ctx.fillStyle = '#8f3728';
        ctx.fillRect(30, 6, 4, 23);
      } else {
        ctx.fillStyle = '#b84239';
        ctx.fillRect(20, 6, 12, 23);
        ctx.fillStyle = '#ffdf78';
        ctx.beginPath();
        ctx.arc(29, 18, 1.5, 0, Math.PI * 2);
        ctx.fill();
      }

      // Cozy Glowing Victorian Bay Windows with Mullions!
      this._drawWindow(ctx, -28, 0, 15, 16, time);
      this._drawWindow(ctx, -7, 0, 15, 16, time + 1.2);

      // Right wing awning roof (slate blue-teal)
      ctx.fillStyle = '#3d697a';
      ctx.beginPath();
      ctx.moveTo(14, -14);
      ctx.lineTo(43, -2);
      ctx.lineTo(43, 3);
      ctx.lineTo(14, -4);
      ctx.closePath();
      ctx.fill();
      ctx.strokeStyle = '#25434f';
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Main Steeply Pitched Victorian Gable Roof!
      ctx.beginPath();
      ctx.moveTo(-43, -10);
      ctx.lineTo(-9, -44);
      ctx.lineTo(25, -10);
      ctx.closePath();
      const roofGrad = ctx.createLinearGradient(-40, -44, 25, -10);
      roofGrad.addColorStop(0, '#5a8ea3');
      roofGrad.addColorStop(0.55, '#3b6678');
      roofGrad.addColorStop(1, '#294857');
      ctx.fillStyle = roofGrad;
      ctx.fill();

      // Roof shingle stripes
      ctx.strokeStyle = 'rgba(21, 41, 51, 0.45)';
      ctx.lineWidth = 1.2;
      for (let sy = -34; sy <= -14; sy += 6) {
        const halfW = (sy + 44) * 0.95;
        ctx.beginPath();
        ctx.moveTo(-9 - halfW, sy);
        ctx.lineTo(-9 + halfW, sy);
        ctx.stroke();
      }

      // Crisp Victorian coral-cream gingerbread eaves trim
      ctx.strokeStyle = '#fff2d9';
      ctx.lineWidth = 3.2;
      ctx.lineJoin = 'round';
      ctx.beginPath();
      ctx.moveTo(-43, -10);
      ctx.lineTo(-9, -44);
      ctx.lineTo(25, -10);
      ctx.stroke();

      ctx.strokeStyle = '#e86875';
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(-39, -11);
      ctx.lineTo(-9, -40);
      ctx.lineTo(21, -11);
      ctx.stroke();

      // Cute Round Attic Window inside the Gable
      ctx.fillStyle = '#ffe585';
      ctx.beginPath();
      ctx.arc(-9, -21, 6.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#fff4db';
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.strokeStyle = '#8c532b';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(-15, -21);
      ctx.lineTo(-3, -21);
      ctx.moveTo(-9, -27);
      ctx.lineTo(-9, -15);
      ctx.stroke();

      // Spinning Brass Weathervane on Roof Peak!
      ctx.save();
      ctx.translate(-9, -44);
      ctx.strokeStyle = '#ffd566';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(0, -13);
      ctx.stroke();
      const vaneW = Math.cos(house.weathervaneAngle) * 10;
      ctx.beginPath();
      ctx.moveTo(-vaneW, -10);
      ctx.lineTo(vaneW, -10);
      ctx.stroke();
      ctx.fillStyle = '#ff6b57';
      ctx.beginPath();
      ctx.arc(0, -13, 2.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Dynamic Molten Lava Under-Glow Illumination on House Underside!
      if (house.heatGlow > 0.08) {
        const ug = ctx.createLinearGradient(0, 38, 0, -6);
        ug.addColorStop(0, `rgba(255, 118, 28, ${house.heatGlow * 0.62})`);
        ug.addColorStop(1, 'rgba(255, 118, 28, 0)');
        ctx.fillStyle = ug;
        ctx.fillRect(-42, -6, 86, 44);
      }

      // Hurt flash overlay
      if (house.hurtFlash > 0.05) {
        ctx.fillStyle = `rgba(255, 70, 50, ${house.hurtFlash * 0.45})`;
        ctx.fillRect(-42, -44, 86, 82);
      }

      ctx.restore();
    }

    _drawWindow(ctx, x, y, w, h, time) {
      const flicker = 0.88 + Math.sin(time * 7) * 0.1;
      ctx.fillStyle = `rgba(255, 224, 118, ${flicker})`;
      ctx.fillRect(x, y, w, h);

      // Cute coral mini-curtain swags
      ctx.fillStyle = '#e86875';
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + 5, y);
      ctx.quadraticCurveTo(x + 4, y + 7, x, y + 10);
      ctx.closePath();
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(x + w, y);
      ctx.lineTo(x + w - 5, y);
      ctx.quadraticCurveTo(x + w - 4, y + 7, x + w, y + 10);
      ctx.closePath();
      ctx.fill();

      // White window frame + cross mullions
      ctx.strokeStyle = '#fff5e4';
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, w, h);
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(x + w * 0.5, y);
      ctx.lineTo(x + w * 0.5, y + h);
      ctx.moveTo(x, y + h * 0.52);
      ctx.lineTo(x + w, y + h * 0.52);
      ctx.stroke();
    }

    _drawBalloonBouquet(ctx, house, time) {
      for (let i = 0; i < house.balloons.length; i++) {
        const b = house.balloons[i];
        ctx.save();
        ctx.translate(b.x, b.y);
        ctx.rotate(b.tilt);
        ctx.scale(1 / Math.sqrt(b.squash), Math.sqrt(b.squash));
        this._drawSingleBalloonShape(ctx, 0, 0, b.radius, b.color, b.type, b.heat, time + b.wobblePhase);
        ctx.restore();
      }
    }

    _drawLooseBalloons(ctx, looseList) {
      for (let i = 0; i < looseList.length; i++) {
        const lb = looseList[i];
        ctx.save();
        ctx.translate(lb.x, lb.y);
        // Fluttering snapped twine
        ctx.strokeStyle = 'rgba(255,248,230,0.65)';
        ctx.lineWidth = 1.3;
        ctx.beginPath();
        ctx.moveTo(0, lb.radius * 1.05);
        ctx.quadraticCurveTo(Math.sin(lb.wobble * 2) * 9, lb.radius + 16, Math.cos(lb.wobble) * 6, lb.radius + 32);
        ctx.stroke();

        this._drawSingleBalloonShape(ctx, 0, 0, lb.radius, lb.color, lb.type, 0, lb.wobble);
        ctx.restore();
      }
    }

    _drawSingleBalloonShape(ctx, x, y, r, color, type, heat, phase) {
      // Plump teardrop balloon path
      ctx.beginPath();
      ctx.moveTo(x, y + r * 1.08);
      ctx.bezierCurveTo(x - r * 1.15, y + r * 0.55, x - r * 1.18, y - r * 0.98, x, y - r * 1.04);
      ctx.bezierCurveTo(x + r * 1.18, y - r * 0.98, x + r * 1.15, y + r * 0.55, x, y + r * 1.08);
      ctx.closePath();

      // 3D Glossy Latex Radial Gradient
      const grad = ctx.createRadialGradient(x - r * 0.34, y - r * 0.38, r * 0.12, x, y, r * 1.15);
      grad.addColorStop(0, color.hi);
      grad.addColorStop(0.38, color.base);
      grad.addColorStop(1, color.shade);
      ctx.fillStyle = grad;
      ctx.fill();

      // Subtle dark outline so overlapping balloons read sharply at high speed
      ctx.strokeStyle = 'rgba(30, 10, 28, 0.28)';
      ctx.lineWidth = 1.25;
      ctx.stroke();

      // Warm lava under-bounce rim glow on bottom of balloon
      if (heat > 0.12) {
        ctx.save();
        ctx.clip();
        const hg = ctx.createRadialGradient(x, y + r * 1.0, r * 0.1, x, y + r * 0.9, r * 0.95);
        hg.addColorStop(0, `rgba(255, 195, 70, ${heat * 0.65})`);
        hg.addColorStop(1, 'rgba(255, 90, 20, 0)');
        ctx.fillStyle = hg;
        ctx.fillRect(x - r * 1.2, y - r * 1.2, r * 2.4, r * 2.4);
        ctx.restore();
      }

      // Crisp Curved White Specular Reflection
      ctx.fillStyle = 'rgba(255, 255, 255, 0.66)';
      ctx.beginPath();
      ctx.ellipse(x - r * 0.34, y - r * 0.36, r * 0.24, r * 0.13, -0.58, 0, Math.PI * 2);
      ctx.fill();

      // Tiny rubber tied knot at bottom
      ctx.fillStyle = color.shade;
      ctx.beginPath();
      ctx.moveTo(x - 2.6, y + r * 1.14);
      ctx.lineTo(x + 2.6, y + r * 1.14);
      ctx.lineTo(x, y + r * 0.98);
      ctx.closePath();
      ctx.fill();

      // Special Gold / Frost sparkle accents
      if (type === 'gold') {
        const sx = x + Math.cos(phase * 1.8) * r * 0.55;
        const sy = y + Math.sin(phase * 1.8) * r * 0.45;
        ctx.fillStyle = '#ffffff';
        this._drawStar(ctx, sx, sy, 4, 5.5, 2.0);
      } else if (type === 'frost') {
        ctx.strokeStyle = 'rgba(235, 255, 255, 0.85)';
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(x - 4, y);
        ctx.lineTo(x + 4, y);
        ctx.moveTo(x, y - 4);
        ctx.lineTo(x, y + 4);
        ctx.stroke();
      }
    }

    _drawFrostShield(ctx, house, time) {
      if (house.frostShield <= 0) return;
      const c = house.getClusterCenter();
      const radius = Math.max(58, c.r + 14);
      const pulse = 1 + Math.sin(time * 5.5) * 0.03;

      ctx.save();
      const grad = ctx.createRadialGradient(c.x, c.y, radius * 0.55, c.x, c.y, radius * pulse);
      grad.addColorStop(0, 'rgba(130, 245, 255, 0.03)');
      grad.addColorStop(0.8, 'rgba(130, 245, 255, 0.16)');
      grad.addColorStop(1, 'rgba(215, 255, 255, 0.48)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(c.x, c.y, radius * pulse, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = house.frostShield >= 2 ? 'rgba(195, 252, 255, 0.78)' : 'rgba(195, 252, 255, 0.42)';
      ctx.lineWidth = house.frostShield >= 2 ? 2.6 : 1.8;
      ctx.setLineDash(house.frostShield >= 2 ? [] : [8, 6]);
      ctx.beginPath();
      ctx.arc(c.x, c.y, radius * pulse, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // -------------------------------------------------------------------------
    // DROPPED HOUSEHOLD FURNITURE SPRITES
    // -------------------------------------------------------------------------
    _drawFurniture(ctx, list) {
      for (let i = 0; i < list.length; i++) {
        const f = list[i];
        ctx.save();
        ctx.translate(f.x, f.y);
        ctx.rotate(f.angle);

        // Motion trail ring
        ctx.strokeStyle = 'rgba(255, 240, 190, 0.35)';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(0, 0, f.radius * 0.95, 0, Math.PI * 2);
        ctx.stroke();

        const id = f.spec.id;
        if (id === 'armchair') {
          // Carl's Iconic Red Tufted Armchair!
          ctx.fillStyle = '#5c3118';
          ctx.fillRect(-15, 11, 5, 8);
          ctx.fillRect(10, 11, 5, 8);
          ctx.fillStyle = '#c93438';
          this._roundRect(ctx, -17, -18, 34, 24, 9);
          ctx.fill();
          ctx.fillStyle = '#e0484c';
          this._roundRect(ctx, -20, -2, 10, 16, 4);
          ctx.fill();
          this._roundRect(ctx, 10, -2, 10, 16, 4);
          ctx.fill();
          ctx.fillStyle = '#ab2428';
          this._roundRect(ctx, -14, 3, 28, 10, 4);
          ctx.fill();
          ctx.fillStyle = '#f0b865';
          ctx.beginPath();
          ctx.arc(-6, -8, 2, 0, Math.PI * 2);
          ctx.arc(6, -8, 2, 0, Math.PI * 2);
          ctx.fill();
        } else if (id === 'clock') {
          // Tall Mahogany Grandfather Clock
          ctx.fillStyle = '#754120';
          this._roundRect(ctx, -12, -24, 24, 46, 4);
          ctx.fill();
          ctx.strokeStyle = '#47250f';
          ctx.lineWidth = 2;
          ctx.stroke();
          // Clock dial
          ctx.fillStyle = '#fff6dc';
          ctx.beginPath();
          ctx.arc(0, -11, 8, 0, Math.PI * 2);
          ctx.fill();
          ctx.strokeStyle = '#2e1a0d';
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(0, -11);
          ctx.lineTo(0, -16);
          ctx.moveTo(0, -11);
          ctx.lineTo(4, -9);
          ctx.stroke();
          // Brass pendulum
          ctx.strokeStyle = '#ffd559';
          ctx.beginPath();
          ctx.moveTo(0, 0);
          ctx.lineTo(2, 13);
          ctx.stroke();
          ctx.fillStyle = '#ffd559';
          ctx.beginPath();
          ctx.arc(2, 14, 4, 0, Math.PI * 2);
          ctx.fill();
        } else if (id === 'stove') {
          // Cast-Iron Potbelly Stove
          ctx.fillStyle = '#333b42';
          this._roundRect(ctx, -16, -15, 32, 30, 5);
          ctx.fill();
          ctx.fillStyle = '#53606b';
          ctx.fillRect(-18, -17, 36, 4);
          ctx.fillRect(6, -24, 6, 8);
          // Glowing ember firebox
          ctx.fillStyle = '#ff8b30';
          ctx.fillRect(-10, -6, 20, 11);
          ctx.strokeStyle = '#1e2429';
          ctx.lineWidth = 2;
          ctx.strokeRect(-10, -6, 20, 11);
        } else if (id === 'tv') {
          // Retro Wood CRT TV with rabbit ears
          ctx.strokeStyle = '#dce6eb';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(-2, -14);
          ctx.lineTo(-12, -26);
          ctx.moveTo(2, -14);
          ctx.lineTo(12, -26);
          ctx.stroke();
          ctx.fillStyle = '#734b30';
          this._roundRect(ctx, -19, -14, 38, 28, 5);
          ctx.fill();
          ctx.fillStyle = '#7de8dc';
          this._roundRect(ctx, -14, -10, 22, 19, 4);
          ctx.fill();
          ctx.fillStyle = '#ffd566';
          ctx.beginPath();
          ctx.arc(13, -5, 2.5, 0, Math.PI * 2);
          ctx.arc(13, 3, 2.5, 0, Math.PI * 2);
          ctx.fill();
        } else if (id === 'gramo') {
          // Antique Gramophone with Golden Horn!
          ctx.fillStyle = '#854b21';
          ctx.fillRect(-14, 2, 28, 14);
          ctx.fillStyle = '#222';
          ctx.fillRect(-12, -1, 24, 4);
          ctx.fillStyle = '#ffcf48';
          ctx.beginPath();
          ctx.moveTo(-4, 0);
          ctx.quadraticCurveTo(-14, -14, 14, -22);
          ctx.lineTo(18, -5);
          ctx.quadraticCurveTo(-4, -5, 2, 1);
          ctx.closePath();
          ctx.fill();
          ctx.strokeStyle = '#b57b0e';
          ctx.lineWidth = 1.6;
          ctx.stroke();
        } else {
          // MIGHTY UPRIGHT PIANO!
          ctx.fillStyle = '#241c21';
          this._roundRect(ctx, -24, -22, 48, 42, 4);
          ctx.fill();
          ctx.strokeStyle = '#ffdf78';
          ctx.lineWidth = 2;
          ctx.stroke();
          // White & Black Piano Keys!
          ctx.fillStyle = '#fff9eb';
          ctx.fillRect(-20, -2, 40, 11);
          ctx.fillStyle = '#181216';
          for (let kx = -17; kx <= 14; kx += 7) {
            ctx.fillRect(kx, -2, 4, 6);
          }
          // Brass pedals
          ctx.fillStyle = '#ffd452';
          ctx.fillRect(-5, 14, 3, 5);
          ctx.fillRect(2, 14, 3, 5);
        }

        ctx.restore();
      }
    }

    // -------------------------------------------------------------------------
    // VOLCANIC HAZARDS
    // -------------------------------------------------------------------------
    _drawHazardsBack(ctx, state) {
      // Draw Lava Geysers behind front lava lip so they erupt cleanly out of the magma!
      for (let i = 0; i < state.hazards.length; i++) {
        const h = state.hazards[i];
        if (h.kind !== 'geyser') continue;
        const lavaY = state.lavaOcean.getHeightAt(h.x);

        if (h.phase === 'telegraph') {
          const prog = 1 - h.timer / h.maxTimer;
          const pulse = 0.55 + Math.sin(state.time * 22) * 0.45;
          // Vertical danger shimmer column
          const wg = ctx.createLinearGradient(0, lavaY - h.maxHeight, 0, lavaY);
          wg.addColorStop(0, 'rgba(255, 95, 30, 0)');
          wg.addColorStop(1, `rgba(255, 195, 65, ${0.28 * pulse})`);
          ctx.fillStyle = wg;
          ctx.fillRect(h.x - h.width * 0.45, lavaY - h.maxHeight, h.width * 0.9, h.maxHeight);

          // Dashed outline rails
          ctx.save();
          ctx.strokeStyle = `rgba(255, 224, 110, ${0.45 + prog * 0.45})`;
          ctx.lineWidth = 2;
          ctx.setLineDash([8, 8]);
          ctx.beginPath();
          ctx.moveTo(h.x - h.width * 0.42, lavaY);
          ctx.lineTo(h.x - h.width * 0.42, lavaY - h.maxHeight * (0.45 + prog * 0.55));
          ctx.moveTo(h.x + h.width * 0.42, lavaY);
          ctx.lineTo(h.x + h.width * 0.42, lavaY - h.maxHeight * (0.45 + prog * 0.55));
          ctx.stroke();
          ctx.restore();

          // Pulsing caution diamond above magma hotspot
          const badgeY = lavaY - 46 - Math.sin(state.time * 14) * 6;
          ctx.fillStyle = '#ffdf4d';
          ctx.beginPath();
          ctx.moveTo(h.x, badgeY - 16);
          ctx.lineTo(h.x + 14, badgeY + 10);
          ctx.lineTo(h.x - 14, badgeY + 10);
          ctx.closePath();
          ctx.fill();
          ctx.fillStyle = '#380d00';
          ctx.font = '900 16px system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText('!', h.x, badgeY + 1);
        } else if (h.currentHeight > 4) {
          const topY = lavaY - h.currentHeight;
          const halfW = h.width * 0.5;
          const wobble = Math.sin(state.time * 24 + h.id) * 5;

          // Fiery outer halo around erupting column
          const haloGrad = ctx.createLinearGradient(h.x - halfW * 1.7, 0, h.x + halfW * 1.7, 0);
          haloGrad.addColorStop(0, 'rgba(255, 70, 15, 0)');
          haloGrad.addColorStop(0.5, 'rgba(255, 110, 20, 0.32)');
          haloGrad.addColorStop(1, 'rgba(255, 70, 15, 0)');
          ctx.fillStyle = haloGrad;
          ctx.fillRect(h.x - halfW * 1.7, topY - 12, halfW * 3.4, h.currentHeight + 24);

          // Outer molten red-orange turbulent jet
          const jetGrad = ctx.createLinearGradient(h.x - halfW, 0, h.x + halfW, 0);
          jetGrad.addColorStop(0, '#b81a06');
          jetGrad.addColorStop(0.28, '#ff6512');
          jetGrad.addColorStop(0.5, '#fff6a6');
          jetGrad.addColorStop(0.72, '#ff6512');
          jetGrad.addColorStop(1, '#b81a06');
          ctx.fillStyle = jetGrad;

          ctx.beginPath();
          ctx.moveTo(h.x - halfW * 1.25, lavaY + 18);
          ctx.bezierCurveTo(
            h.x - halfW * 0.92 + wobble,
            lavaY - h.currentHeight * 0.34,
            h.x - halfW * 0.65 - wobble,
            lavaY - h.currentHeight * 0.72,
            h.x - halfW * 0.76,
            topY + 14
          );
          ctx.arc(h.x, topY + 14, halfW * 0.76, Math.PI, 0, false);
          ctx.bezierCurveTo(
            h.x + halfW * 0.65 - wobble,
            lavaY - h.currentHeight * 0.72,
            h.x + halfW * 0.92 + wobble,
            lavaY - h.currentHeight * 0.34,
            h.x + halfW * 1.25,
            lavaY + 18
          );
          ctx.closePath();
          ctx.fill();

          // Roaring magma spray crown lobes at geyser tip
          for (let k = -1; k <= 1; k++) {
            const lobeX = h.x + k * (halfW * 0.56) + Math.sin(state.time * 19 + k * 2) * 4;
            const lobeY = topY + 8 + Math.abs(k) * 8 + Math.cos(state.time * 22 + k) * 4;
            ctx.fillStyle = k === 0 ? '#fff59c' : '#ff8c24';
            ctx.beginPath();
            ctx.arc(lobeX, lobeY, halfW * (k === 0 ? 0.52 : 0.36), 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
    }

    _drawHazardsFront(ctx, state) {
      for (let i = 0; i < state.hazards.length; i++) {
        const h = state.hazards[i];
        if (h.kind === 'blob') {
          if (h.phase === 'telegraph') {
            const ly = state.lavaOcean.getHeightAt(h.x);
            const r = 14 + Math.sin(h.pulse * 2) * 5;
            ctx.fillStyle = 'rgba(255, 240, 120, 0.88)';
            ctx.beginPath();
            ctx.arc(h.x, ly, r, Math.PI, 0);
            ctx.fill();
          } else {
            ctx.save();
            ctx.translate(h.x, h.y);
            const angle = Math.atan2(h.vy, h.vx);
            ctx.rotate(angle - Math.PI * 0.5);

            // Fiery outer teardrop
            const g = ctx.createRadialGradient(0, -4, 3, 0, 0, h.radius * 1.3);
            g.addColorStop(0, '#fff7a8');
            g.addColorStop(0.45, '#ff7714');
            g.addColorStop(1, '#b81a06');
            ctx.fillStyle = g;
            ctx.beginPath();
            ctx.moveTo(0, h.radius * 1.45);
            ctx.bezierCurveTo(-h.radius * 1.15, h.radius * 0.2, -h.radius, -h.radius, 0, -h.radius);
            ctx.bezierCurveTo(h.radius, -h.radius, h.radius * 1.15, h.radius * 0.2, 0, h.radius * 1.45);
            ctx.fill();

            // Incandescent hot core
            ctx.fillStyle = '#fff9c4';
            ctx.beginPath();
            ctx.arc(0, -h.radius * 0.18, h.radius * 0.42, 0, Math.PI * 2);
            ctx.fill();
            ctx.restore();
          }
        } else if (h.kind === 'hawk') {
          if (h.phase === 'warn') {
            // Crisp edge arrow telegraph
            const ex = h.fromRight ? UOL.WORLD.WIDTH - 34 : 34;
            const pulse = 0.55 + Math.sin(state.time * 24) * 0.45;
            ctx.save();
            ctx.translate(ex, h.baseY);
            ctx.fillStyle = `rgba(255, 86, 36, ${pulse})`;
            ctx.beginPath();
            ctx.arc(0, 0, 18, 0, Math.PI * 2);
            ctx.fill();
            ctx.fillStyle = '#fff5c2';
            ctx.font = '900 18px system-ui, sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(h.fromRight ? '◄' : '►', 0, 1);
            ctx.restore();
          } else {
            // Fiery Ember Hawk!
            ctx.save();
            ctx.translate(h.x, h.y);
            const dir = h.vx >= 0 ? 1 : -1;
            ctx.scale(dir, 1);

            const wingY = Math.sin(h.flap) * 19;
            // Blazing wing aura
            ctx.fillStyle = 'rgba(255, 92, 20, 0.32)';
            ctx.beginPath();
            ctx.arc(-4, 0, 25, 0, Math.PI * 2);
            ctx.fill();

            // Flapping fiery ember wings
            ctx.fillStyle = '#ff5c1a';
            ctx.beginPath();
            ctx.moveTo(-4, -3);
            ctx.lineTo(-22, -16 + wingY);
            ctx.lineTo(-10, 4);
            ctx.closePath();
            ctx.fill();

            ctx.fillStyle = '#33121c';
            ctx.beginPath();
            ctx.moveTo(20, 0);
            ctx.lineTo(4, -9);
            ctx.lineTo(-18, -3);
            ctx.lineTo(-24, 5);
            ctx.lineTo(-6, 9);
            ctx.lineTo(11, 6);
            ctx.closePath();
            ctx.fill();

            // Sharp glowing yellow beak & fierce eye
            ctx.fillStyle = '#ffd84d';
            ctx.beginPath();
            ctx.moveTo(15, -3);
            ctx.lineTo(25, 1);
            ctx.lineTo(14, 4);
            ctx.closePath();
            ctx.fill();

            ctx.fillStyle = '#fff599';
            ctx.beginPath();
            ctx.arc(9, -2, 3, 0, Math.PI * 2);
            ctx.fill();
            ctx.restore();
          }
        } else if (h.kind === 'meteor') {
          if (h.phase === 'warn') {
            const wx = UOL.clamp(h.x, 45, UOL.WORLD.WIDTH - 45);
            const pulse = 0.55 + Math.sin(state.time * 24) * 0.45;
            ctx.save();
            ctx.translate(wx, 34);
            ctx.fillStyle = `rgba(255, 128, 30, ${pulse})`;
            ctx.beginPath();
            ctx.moveTo(0, 16);
            ctx.lineTo(-15, -10);
            ctx.lineTo(15, -10);
            ctx.closePath();
            ctx.fill();
            ctx.fillStyle = '#fff8cf';
            ctx.font = '900 14px system-ui, sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText('!', 0, -1);
            ctx.restore();
          } else {
            ctx.save();
            ctx.translate(h.x, h.y);
            // Blazing tail opposite velocity
            const tailAng = Math.atan2(-h.vy, -h.vx);
            ctx.save();
            ctx.rotate(tailAng);
            const tg = ctx.createLinearGradient(0, 0, 68, 0);
            tg.addColorStop(0, 'rgba(255, 224, 100, 0.85)');
            tg.addColorStop(0.5, 'rgba(255, 92, 20, 0.5)');
            tg.addColorStop(1, 'rgba(255, 50, 10, 0)');
            ctx.fillStyle = tg;
            ctx.beginPath();
            ctx.moveTo(0, -h.radius * 0.85);
            ctx.lineTo(68, 0);
            ctx.lineTo(0, h.radius * 0.85);
            ctx.closePath();
            ctx.fill();
            ctx.restore();

            // Craggy volcanic obsidian boulder with glowing magma cracks
            ctx.rotate(h.angle);
            ctx.fillStyle = '#361b22';
            ctx.beginPath();
            const pts = 7;
            for (let k = 0; k < pts; k++) {
              const a = (k / pts) * Math.PI * 2;
              const rr = h.radius * (k % 2 === 0 ? 1.05 : 0.84);
              const px = Math.cos(a) * rr;
              const py = Math.sin(a) * rr;
              if (k === 0) ctx.moveTo(px, py);
              else ctx.lineTo(px, py);
            }
            ctx.closePath();
            ctx.fill();
            ctx.strokeStyle = '#ff7b24';
            ctx.lineWidth = 2.4;
            ctx.stroke();

            // Glowing magma vein cracks
            ctx.strokeStyle = '#ffe570';
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.moveTo(-h.radius * 0.45, -h.radius * 0.2);
            ctx.lineTo(2, 3);
            ctx.lineTo(h.radius * 0.4, -h.radius * 0.35);
            ctx.moveTo(2, 3);
            ctx.lineTo(-4, h.radius * 0.45);
            ctx.stroke();
            ctx.restore();
          }
        }
      }
    }

    // -------------------------------------------------------------------------
    // DYNAMIC CHURNING MOLTEN LAVA OCEAN
    // -------------------------------------------------------------------------
    _drawLavaOcean(ctx, lavaOcean, time) {
      const W = UOL.WORLD.WIDTH;
      const H = UOL.WORLD.HEIGHT;
      const step = 18;

      // Back molten swell wave (adds rich depth)
      ctx.beginPath();
      ctx.moveTo(0, H);
      for (let x = 0; x <= W + step; x += step) {
        const y = lavaOcean.getHeightAt(x + 90) - 7 + Math.sin(x * 0.02 - time * 2) * 4;
        ctx.lineTo(x, y);
      }
      ctx.lineTo(W, H);
      ctx.closePath();
      ctx.fillStyle = '#bf2308';
      ctx.fill();

      // Main foreground lava body
      ctx.beginPath();
      ctx.moveTo(0, H);
      const crestPts = [];
      for (let x = 0; x <= W + step; x += step) {
        const y = lavaOcean.getHeightAt(x);
        crestPts.push({ x, y });
        ctx.lineTo(x, y);
      }
      ctx.lineTo(W, H);
      ctx.closePath();

      const lavaGrad = ctx.createLinearGradient(0, UOL.WORLD.LAVA_BASE_Y - 30, 0, H);
      lavaGrad.addColorStop(0, '#ff8e1c');
      lavaGrad.addColorStop(0.24, '#f03e0c');
      lavaGrad.addColorStop(0.68, '#a61408');
      lavaGrad.addColorStop(1, '#5e0604');
      ctx.fillStyle = lavaGrad;
      ctx.fill();

      // Glowing yellow-white molten crust ribbon along the crest
      ctx.save();
      ctx.beginPath();
      for (let i = 0; i < crestPts.length; i++) {
        const p = crestPts[i];
        if (i === 0) ctx.moveTo(p.x, p.y);
        else ctx.lineTo(p.x, p.y);
      }
      ctx.strokeStyle = '#ffea70';
      ctx.lineWidth = 5;
      ctx.lineCap = 'round';
      ctx.stroke();

      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.6;
      ctx.stroke();
      ctx.restore();

      // Swelling lava surface bubbles
      for (let i = 0; i < lavaOcean.bubbles.length; i++) {
        const b = lavaOcean.bubbles[i];
        if (b.r < 1.5) continue;
        const y = lavaOcean.getHeightAt(b.x);
        const bg = ctx.createRadialGradient(b.x - b.r * 0.25, y - b.r * 0.35, 1, b.x, y, b.r);
        bg.addColorStop(0, '#fff7a8');
        bg.addColorStop(0.55, '#ff7314');
        bg.addColorStop(1, '#c92408');
        ctx.fillStyle = bg;
        ctx.beginPath();
        ctx.arc(b.x, y + 2, b.r, Math.PI, 0);
        ctx.fill();
      }
    }

    // -------------------------------------------------------------------------
    // PARTICLES, CALLOUTS & DANGER VIGNETTE
    // -------------------------------------------------------------------------
    _drawParticles(ctx, particles) {
      for (let i = 0; i < particles.particles.length; i++) {
        const p = particles.particles[i];
        const alpha = UOL.clamp(1 - p.age / p.life, 0, 1);

        if (p.kind === 'ring') {
          ctx.save();
          ctx.strokeStyle = p.color;
          ctx.globalAlpha = alpha * 0.85;
          ctx.lineWidth = 3.2 * alpha;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.stroke();
          ctx.restore();
        } else if (p.kind === 'shred') {
          ctx.save();
          ctx.translate(p.x, p.y);
          ctx.rotate(p.rot);
          ctx.globalAlpha = alpha;
          ctx.fillStyle = p.color;
          ctx.fillRect(-p.w * 0.5, -p.h * 0.5, p.w, p.h);
          ctx.restore();
        } else if (p.kind === 'puff') {
          ctx.save();
          ctx.globalAlpha = alpha * 0.52;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        } else {
          ctx.save();
          ctx.globalAlpha = alpha;
          ctx.fillStyle = p.color;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r * (0.4 + alpha * 0.6), 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
      }
    }

    _drawCallouts(ctx, particles) {
      ctx.save();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (let i = 0; i < particles.callouts.length; i++) {
        const c = particles.callouts[i];
        const t = c.age / c.life;
        const alpha = t < 0.7 ? 1 : 1 - (t - 0.7) / 0.3;
        const pop = t < 0.14 ? UOL.lerp(0.5, 1.18, t / 0.14) : 1.0;

        ctx.save();
        ctx.translate(c.x, c.y);
        ctx.scale(pop * c.scale, pop * c.scale);
        ctx.globalAlpha = UOL.clamp(alpha, 0, 1);
        ctx.font = '900 22px system-ui, -apple-system, sans-serif';
        ctx.lineWidth = 5;
        ctx.strokeStyle = 'rgba(26, 8, 22, 0.85)';
        ctx.strokeText(c.text, 0, 0);
        ctx.fillStyle = c.color;
        ctx.fillText(c.text, 0, 0);
        ctx.restore();
      }
      ctx.restore();
    }

    _drawDangerVignette(ctx, state) {
      if (state.mode !== 'playing') return;
      const lowBalloons = state.house.balloons.length <= 3;
      const heat = state.house.heatGlow;
      const danger = Math.max(lowBalloons ? 0.55 : 0, heat > 0.65 ? (heat - 0.65) * 1.5 : 0);
      if (danger <= 0.04) return;

      const pulse = 0.7 + Math.sin(state.time * 10) * 0.3;
      const W = UOL.WORLD.WIDTH;
      const H = UOL.WORLD.HEIGHT;
      const vg = ctx.createRadialGradient(W * 0.5, H * 0.5, H * 0.34, W * 0.5, H * 0.5, W * 0.62);
      vg.addColorStop(0, 'rgba(255, 40, 10, 0)');
      vg.addColorStop(1, `rgba(255, 38, 12, ${danger * 0.42 * pulse})`);
      ctx.fillStyle = vg;
      ctx.fillRect(0, 0, W, H);
    }

    _roundRect(ctx, x, y, w, h, r) {
      ctx.beginPath();
      ctx.moveTo(x + r, y);
      ctx.lineTo(x + w - r, y);
      ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h - r);
      ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
      ctx.lineTo(x + r, y + h);
      ctx.quadraticCurveTo(x, y + h, x, y + h - r);
      ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y);
      ctx.closePath();
    }

    _drawStar(ctx, cx, cy, spikes, outerR, innerR) {
      let rot = (Math.PI / 2) * 3;
      const step = Math.PI / spikes;
      ctx.beginPath();
      ctx.moveTo(cx, cy - outerR);
      for (let i = 0; i < spikes; i++) {
        ctx.lineTo(cx + Math.cos(rot) * outerR, cy + Math.sin(rot) * outerR);
        rot += step;
        ctx.lineTo(cx + Math.cos(rot) * innerR, cy + Math.sin(rot) * innerR);
        rot += step;
      }
      ctx.closePath();
      ctx.fill();
    }
  }

  UOL.Renderer = Renderer;
})();
