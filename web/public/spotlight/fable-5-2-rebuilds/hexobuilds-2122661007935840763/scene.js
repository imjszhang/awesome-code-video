(function (global) {
  'use strict';

  const Cozy = (global.CozyCorner = global.CozyCorner || {});

  const STAGE_W = 1600;
  const STAGE_H = 900;

  // Perspective vanishing point for left window wall
  const CORNER_X = 485;
  const VP_X = 1680;
  const VP_Y = 390;

  function leftWallY(x, yAtCorner) {
    return VP_Y + (yAtCorner - VP_Y) * ((VP_X - x) / (VP_X - CORNER_X));
  }

  // Evening lighting palettes sampled smoothly along t in [0, 1]
  // 0.0 = Golden Hour, 0.32 = Amber Dusk (default), 0.70 = Blue Hour, 1.0 = Candlelit Night
  const PALETTE_STOPS = [
    {
      t: 0.0,
      skyTop: [108, 126, 158],
      skyMid: [224, 148, 118],
      skyLow: [255, 198, 116],
      skyHorizon: [255, 226, 162],
      cloudLit: [255, 224, 168],
      cloudShade: [184, 122, 116],
      sunColor: [255, 244, 206],
      sunAlpha: 0.95,
      sunY: 432,
      beamColor: [255, 205, 125],
      beamAlpha: 0.42,
      ambientLight: [188, 158, 134],
      windowLight: [255, 212, 142],
      windowStrength: 0.78,
      distantTint: [104, 72, 74],
      houseGlow: 0.12,
      starAlpha: 0.0,
      moonAlpha: 0.0,
    },
    {
      t: 0.34,
      skyTop: [54, 58, 92],
      skyMid: [176, 94, 96],
      skyLow: [242, 144, 86],
      skyHorizon: [255, 189, 112],
      cloudLit: [255, 186, 122],
      cloudShade: [110, 68, 86],
      sunColor: [255, 212, 144],
      sunAlpha: 0.8,
      sunY: 468,
      beamColor: [255, 174, 96],
      beamAlpha: 0.34,
      ambientLight: [132, 102, 92],
      windowLight: [255, 176, 102],
      windowStrength: 0.66,
      distantTint: [64, 44, 58],
      houseGlow: 0.52,
      starAlpha: 0.12,
      moonAlpha: 0.15,
    },
    {
      t: 0.72,
      skyTop: [22, 30, 60],
      skyMid: [58, 52, 92],
      skyLow: [122, 74, 88],
      skyHorizon: [168, 102, 92],
      cloudLit: [152, 104, 114],
      cloudShade: [38, 36, 64],
      sunColor: [228, 142, 108],
      sunAlpha: 0.18,
      sunY: 515,
      beamColor: [148, 154, 206],
      beamAlpha: 0.14,
      ambientLight: [72, 66, 84],
      windowLight: [138, 146, 198],
      windowStrength: 0.38,
      distantTint: [26, 26, 46],
      houseGlow: 0.9,
      starAlpha: 0.72,
      moonAlpha: 0.72,
    },
    {
      t: 1.0,
      skyTop: [10, 15, 34],
      skyMid: [18, 26, 52],
      skyLow: [28, 38, 68],
      skyHorizon: [44, 54, 86],
      cloudLit: [74, 88, 124],
      cloudShade: [18, 24, 46],
      sunColor: [180, 196, 232],
      sunAlpha: 0.0,
      sunY: 550,
      beamColor: [126, 148, 204],
      beamAlpha: 0.12,
      ambientLight: [46, 44, 62],
      windowLight: [110, 132, 184],
      windowStrength: 0.32,
      distantTint: [14, 17, 32],
      houseGlow: 0.95,
      starAlpha: 1.0,
      moonAlpha: 0.96,
    },
  ];

  function samplePalette(t) {
    const clamped = Cozy.clamp(t, 0, 1);
    let a = PALETTE_STOPS[0];
    let b = PALETTE_STOPS[PALETTE_STOPS.length - 1];
    for (let i = 0; i < PALETTE_STOPS.length - 1; i++) {
      if (clamped >= PALETTE_STOPS[i].t && clamped <= PALETTE_STOPS[i + 1].t) {
        a = PALETTE_STOPS[i];
        b = PALETTE_STOPS[i + 1];
        break;
      }
    }
    const localT = a.t === b.t ? 0 : Cozy.smoothstep(a.t, b.t, clamped);
    const out = {};
    for (const key of Object.keys(a)) {
      if (key === 't') continue;
      if (Array.isArray(a[key])) {
        out[key] = Cozy.mixColor(a[key], b[key], localT);
      } else {
        out[key] = Cozy.lerp(a[key], b[key], localT);
      }
    }
    return out;
  }

  class ReadingCornerScene {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');

      // Offscreen interior buffer so exterior evening sky stays 100% pristine while
      // curtains, window mullions, and monstera leaves overlapping the window receive seamless evening lighting
      this.roomCanvas = document.createElement('canvas');
      this.roomCanvas.width = STAGE_W;
      this.roomCanvas.height = STAGE_H;
      this.rctx = this.roomCanvas.getContext('2d');

      // Offscreen soft lightmap for rich evening shadow & warm light compositing
      this.lightCanvas = document.createElement('canvas');
      this.lightCanvas.width = 800;
      this.lightCanvas.height = 450;
      this.lctx = this.lightCanvas.getContext('2d');

      this.textures = Cozy.createTextures(this.ctx);
      this.bookshelf = Cozy.generateBookshelfLayout();
      this.stars = Cozy.generateStars(46);
      this.motes = Cozy.generateDustMotes(78);

      // Rain particles & glass droplets
      const rng = Cozy.createRng(5521);
      this.rainStreaks = Array.from({ length: 72 }, () => ({
        x: 30 + rng() * 390,
        y: 40 + rng() * 520,
        len: 18 + rng() * 26,
        speed: 440 + rng() * 240,
        alpha: 0.16 + rng() * 0.25,
      }));
      this.glassDrops = Array.from({ length: 34 }, () => ({
        x: 56 + rng() * 326,
        y: 112 + rng() * 392,
        r: 1.5 + rng() * 2.7,
        speed: 4 + rng() * 14,
        wobble: rng() * Math.PI * 2,
      }));

      // Distant cozy village windows outside
      this.distantWindows = [
        { x: 96, y: 458, w: 6, h: 8, phase: 0.2 },
        { x: 110, y: 460, w: 5, h: 7, phase: 1.1 },
        { x: 158, y: 446, w: 6, h: 9, phase: 2.4 },
        { x: 170, y: 448, w: 5, h: 7, phase: 0.8 },
        { x: 224, y: 454, w: 5, h: 8, phase: 3.0 },
        { x: 288, y: 442, w: 6, h: 8, phase: 1.7 },
        { x: 300, y: 444, w: 5, h: 7, phase: 2.1 },
        { x: 356, y: 452, w: 5, h: 7, phase: 0.5 },
      ];

      // Interactive state
      this.state = {
        evening: 0.32,
        targetEvening: 0.32,
        lampOn: true,
        lampLevel: 1.0,
        candleOn: true,
        candleLevel: 1.0,
        rainOn: false,
        rainLevel: 0.0,
        pageFlipProgress: 0, // >0 while animating page turn
        steamBoost: 0,
        candleSmoke: 0,
        catPurr: 0,
        catEarTwitch: 0,
        nextEarTwitch: 3.5,
        pullChainSwing: 0,
      };

      // Subtle mouse parallax
      this.pointer = { x: 0, y: 0, smoothX: 0, smoothY: 0 };

      // Viewport transform (cover/contain balanced framing)
      this.view = { scale: 1, offsetX: 0, offsetY: 0, width: STAGE_W, height: STAGE_H };

      // Interactive hotspots in virtual 1600x900 coordinates
      this.hotspots = [
        {
          id: 'lamp',
          label: 'Reading lamp — click to switch',
          x: 618,
          y: 252,
          w: 178,
          h: 162,
        },
        {
          id: 'candle',
          label: 'Beeswax candle — click to light or snuff',
          x: 1044,
          y: 500,
          w: 44,
          h: 82,
        },
        {
          id: 'book',
          label: 'Open book — click to turn a page',
          x: 944,
          y: 544,
          w: 98,
          h: 60,
        },
        {
          id: 'mug',
          label: 'Hot tea — click to warm the cup',
          x: 1088,
          y: 530,
          w: 58,
          h: 68,
        },
        {
          id: 'cat',
          label: 'Sleeping ginger cat — click to pet',
          x: 492,
          y: 644,
          w: 158,
          h: 112,
        },
        {
          id: 'window',
          label: 'Evening window — click to toggle rain',
          x: 46,
          y: 95,
          w: 356,
          h: 430,
        },
      ];

      this.hoveredHotspot = null;
      this.time = 0;
      this.lastFrame = performance.now();
      this.resize();
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = this.canvas.parentElement.getBoundingClientRect();
      const vw = Math.max(320, rect.width);
      const vh = Math.max(240, rect.height);

      this.canvas.width = Math.round(vw * dpr);
      this.canvas.height = Math.round(vh * dpr);
      this.dpr = dpr;

      // Smart framing: cover on near-16:9 screens so no black bars, gentle clamp on extreme aspect ratios
      const scaleX = vw / STAGE_W;
      const scaleY = vh / STAGE_H;
      const aspect = vw / vh;
      let scale;
      if (aspect >= 1.28 && aspect <= 2.2) {
        scale = Math.max(scaleX, scaleY);
      } else if (aspect < 1.28) {
        // Portrait / square: keep hero reading ensemble centered and comfortably visible
        scale = Math.max(scaleY * 0.92, scaleX * 1.18);
      } else {
        scale = Math.max(scaleX, scaleY);
      }

      const drawW = STAGE_W * scale;
      const drawH = STAGE_H * scale;
      // Bias slightly toward center-left hero composition when cropping horizontally
      const offsetX = (vw - drawW) * 0.48;
      const offsetY = (vh - drawH) * 0.56;

      this.view = { scale, offsetX, offsetY, width: vw, height: vh };
    }

    clientToStage(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const sx = (clientX - rect.left - this.view.offsetX) / this.view.scale;
      const sy = (clientY - rect.top - this.view.offsetY) / this.view.scale;
      return { x: sx, y: sy };
    }

    hitTest(clientX, clientY) {
      const pt = this.clientToStage(clientX, clientY);
      for (let i = 0; i < this.hotspots.length; i++) {
        const h = this.hotspots[i];
        if (pt.x >= h.x && pt.x <= h.x + h.w && pt.y >= h.y && pt.y <= h.y + h.h) {
          return h;
        }
      }
      return null;
    }

    setPointerNormalized(nx, ny) {
      this.pointer.x = Cozy.clamp(nx, -1, 1);
      this.pointer.y = Cozy.clamp(ny, -1, 1);
    }

    triggerPageTurn() {
      this.state.pageFlipProgress = 0.001;
    }

    triggerSteamBoost() {
      this.state.steamBoost = 1.0;
    }

    triggerCatPet() {
      this.state.catPurr = 1.0;
      this.state.catEarTwitch = 1.0;
    }

    toggleLamp() {
      this.state.lampOn = !this.state.lampOn;
      this.state.pullChainSwing = 1.0;
      return this.state.lampOn;
    }

    toggleCandle() {
      this.state.candleOn = !this.state.candleOn;
      if (!this.state.candleOn) {
        this.state.candleSmoke = 1.0;
      }
      return this.state.candleOn;
    }

    toggleRain() {
      this.state.rainOn = !this.state.rainOn;
      return this.state.rainOn;
    }

    setTargetEvening(val) {
      this.state.targetEvening = Cozy.clamp(val, 0, 1);
    }

    update(dt) {
      const clampedDt = Math.min(dt, 0.06);
      this.time += clampedDt;
      const s = this.state;

      // Smooth state transitions
      s.evening += (s.targetEvening - s.evening) * Math.min(1, clampedDt * 5.2);
      s.lampLevel += ((s.lampOn ? 1 : 0) - s.lampLevel) * Math.min(1, clampedDt * 6.5);
      s.candleLevel += ((s.candleOn ? 1 : 0) - s.candleLevel) * Math.min(1, clampedDt * 7.5);
      s.rainLevel += ((s.rainOn ? 1 : 0) - s.rainLevel) * Math.min(1, clampedDt * 3.0);

      // Pointer parallax smoothing
      this.pointer.smoothX += (this.pointer.x - this.pointer.smoothX) * Math.min(1, clampedDt * 3.8);
      this.pointer.smoothY += (this.pointer.y - this.pointer.smoothY) * Math.min(1, clampedDt * 3.8);

      // Page flip animation
      if (s.pageFlipProgress > 0) {
        s.pageFlipProgress += clampedDt * 1.45;
        if (s.pageFlipProgress >= 1) s.pageFlipProgress = 0;
      }

      // Decays
      if (s.steamBoost > 0) s.steamBoost = Math.max(0, s.steamBoost - clampedDt * 0.25);
      if (s.candleSmoke > 0) s.candleSmoke = Math.max(0, s.candleSmoke - clampedDt * 0.32);
      if (s.catPurr > 0) s.catPurr = Math.max(0, s.catPurr - clampedDt * 0.28);
      if (s.catEarTwitch > 0) s.catEarTwitch = Math.max(0, s.catEarTwitch - clampedDt * 2.4);
      if (s.pullChainSwing > 0) s.pullChainSwing = Math.max(0, s.pullChainSwing - clampedDt * 0.7);

      // Occasional organic ear twitch for the sleeping cat
      if (this.time > s.nextEarTwitch) {
        s.catEarTwitch = 0.85;
        s.nextEarTwitch = this.time + 4.8 + Math.sin(this.time * 1.7) * 2.1 + 2.0;
      }

      // Update floating dust motes
      for (let i = 0; i < this.motes.length; i++) {
        const m = this.motes[i];
        m.x += m.vx * clampedDt;
        m.y += (m.vy + Math.sin(this.time * 0.7 + m.phase) * 3.5) * clampedDt;
        if (m.x > 1360) {
          m.x = 90;
          m.y = 140 + ((m.phase * 137) % 620);
        }
        if (m.y < 100) m.y = 760;
        if (m.y > 820) m.y = 140;
      }

      // Update rain streaks & glass droplets
      if (s.rainLevel > 0.01) {
        for (let i = 0; i < this.rainStreaks.length; i++) {
          const r = this.rainStreaks[i];
          r.y += r.speed * clampedDt;
          r.x -= r.speed * 0.14 * clampedDt;
          if (r.y > 570 || r.x < 10) {
            r.y = 20 + ((i * 37) % 90);
            r.x = 55 + ((i * 73 + this.time * 41) % 375);
          }
        }
        for (let i = 0; i < this.glassDrops.length; i++) {
          const d = this.glassDrops[i];
          d.y += d.speed * clampedDt * (0.5 + 0.5 * Math.sin(this.time * 1.5 + d.wobble));
          d.x += Math.sin(this.time * 2.2 + d.wobble) * 1.2 * clampedDt;
          if (d.y > 515) {
            d.y = 95 + (i * 19) % 80;
            d.x = 56 + ((i * 53) % 326);
          }
        }
      }
    }

    // Organic gentle flicker factor for candlelight
    getCandleFlicker() {
      const t = this.time;
      return (
        1.0 +
        Math.sin(t * 7.3) * 0.045 +
        Math.sin(t * 13.7 + 1.2) * 0.03 +
        Math.sin(t * 23.1 + 2.6) * 0.018
      );
    }

    render() {
      const ctx = this.ctx;
      const pal = samplePalette(this.state.evening);
      const flicker = this.getCandleFlicker();
      const px = this.pointer.smoothX;
      const py = this.pointer.smoothY;

      ctx.save();
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);

      // Base espresso frame backdrop
      ctx.fillStyle = '#150e0c';
      ctx.fillRect(0, 0, this.view.width, this.view.height);

      // Enter virtual 1600x900 stage with subtle camera breathing
      ctx.translate(this.view.offsetX, this.view.offsetY);
      ctx.scale(this.view.scale, this.view.scale);

      // 1. Exterior Evening World (deepest parallax layer — untouched by interior room shadow multiply)
      ctx.save();
      ctx.translate(-px * 5, -py * 3);
      this.drawExteriorWorld(ctx, pal);
      ctx.restore();

      // 2. Render Interior Room + Furniture into transparent offscreen roomCanvas
      // (bare window glass stays transparent so exterior sky shines cleanly through,
      // while curtains, mullions & Monstera leaves get seamless evening lighting!)
      const rctx = this.rctx;
      rctx.clearRect(0, 0, STAGE_W, STAGE_H);

      rctx.save();
      rctx.translate(-px * 1.8, -py * 1.0);
      this.drawRoomArchitecture(rctx, pal);
      this.drawWindowFrameAndSill(rctx, pal);
      this.drawWallDecorAndClock(rctx, pal);
      this.drawBuiltInBookshelf(rctx, pal);
      this.drawFloorAndRug(rctx, pal);
      this.drawCurtains(rctx, pal);
      rctx.restore();

      rctx.save();
      rctx.translate(px * 2.2, py * 1.2);
      this.drawMonsteraPlant(rctx, pal);
      this.drawFloorLamp(rctx, pal);
      this.drawArmchairEnsemble(rctx, pal);
      this.drawSideTableAndProps(rctx, pal, flicker);
      this.drawOttomanAndCat(rctx, pal);
      this.drawForegroundAccents(rctx, pal);
      rctx.restore();

      // Composite interior room over the pristine exterior world
      ctx.drawImage(this.roomCanvas, 0, 0, STAGE_W, STAGE_H);

      // 3. Dynamic Evening Shadow & Warm Lightmap Compositing (masked strictly to interior pixels!)
      ctx.save();
      ctx.translate(px * 1.5, py * 0.9);
      this.drawWindowLightPatches(ctx, pal);
      ctx.restore();

      this.applyEveningLightmap(ctx, pal, flicker);

      ctx.save();
      ctx.translate(px * 1.5, py * 0.9);
      this.drawVolumetricSunbeams(ctx, pal);
      this.drawAdditiveWarmGlows(ctx, pal, flicker);
      this.drawDustMotes(ctx, pal);
      ctx.restore();

      // 4. Subtle Analog Paper Grain & Warm Cozy Vignette
      this.drawFilmFinish(ctx, pal);

      ctx.restore();
    }

    // ------------------------------------------------------------------
    // LAYER 1: EXTERIOR EVENING SKY, CLOUDS, HILLS, TREES & RAIN
    // ------------------------------------------------------------------
    drawExteriorWorld(ctx, pal) {
      const wx1 = 36;
      const wx2 = 412;
      const top1 = leftWallY(wx1, 128);
      const top2 = leftWallY(wx2, 128);
      const bot1 = leftWallY(wx1, 514);
      const bot2 = leftWallY(wx2, 514);

      ctx.save();
      ctx.beginPath();
      ctx.moveTo(wx1, top1);
      ctx.lineTo(wx2, top2);
      ctx.lineTo(wx2, bot2);
      ctx.lineTo(wx1, bot1);
      ctx.closePath();
      ctx.clip();

      // Rich 4-stop evening sky gradient
      const skyGrad = ctx.createLinearGradient(210, 40, 210, 545);
      skyGrad.addColorStop(0.0, Cozy.rgb(pal.skyTop));
      skyGrad.addColorStop(0.45, Cozy.rgb(pal.skyMid));
      skyGrad.addColorStop(0.76, Cozy.rgb(pal.skyLow));
      skyGrad.addColorStop(1.0, Cozy.rgb(pal.skyHorizon));
      ctx.fillStyle = skyGrad;
      ctx.fillRect(0, 0, 460, 600);

      // Twinkling stars (emerge in twilight/night)
      if (pal.starAlpha > 0.02) {
        for (let i = 0; i < this.stars.length; i++) {
          const st = this.stars[i];
          const twinkle = 0.55 + 0.45 * Math.sin(this.time * st.speed + st.phase);
          ctx.globalAlpha = pal.starAlpha * twinkle * 0.9;
          ctx.fillStyle = st.tint;
          ctx.beginPath();
          ctx.arc(st.x, st.y, st.r, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }

      // Delicate true-geometry crescent moon (transparent dark side, zero eclipse circle artifact!)
      if (pal.moonAlpha > 0.02) {
        const mx = 312;
        const my = 178;
        ctx.save();
        ctx.globalAlpha = pal.moonAlpha;
        const mGlow = ctx.createRadialGradient(mx, my, 4, mx, my, 58);
        mGlow.addColorStop(0, 'rgba(255, 240, 206, 0.44)');
        mGlow.addColorStop(0.5, 'rgba(220, 224, 255, 0.14)');
        mGlow.addColorStop(1, 'rgba(255, 240, 206, 0)');
        ctx.fillStyle = mGlow;
        ctx.beginPath();
        ctx.arc(mx, my, 58, 0, Math.PI * 2);
        ctx.fill();

        // Crisp geometric crescent via bezier curve so twilight sky shines cleanly through the shadow side
        ctx.translate(mx, my);
        ctx.rotate(-0.32);
        ctx.fillStyle = '#fff3d4';
        ctx.beginPath();
        ctx.arc(0, 0, 14.5, Math.PI * 0.52, Math.PI * 1.48, false);
        ctx.bezierCurveTo(-5.5, -10.5, -5.5, 10.5, -0.9, 14.4);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }

      // Low evening sun / radiant horizon afterglow
      if (pal.sunAlpha > 0.01) {
        const sx = 166;
        const sy = pal.sunY;
        const halo = ctx.createRadialGradient(sx, sy, 8, sx, sy, 195);
        halo.addColorStop(0, Cozy.rgb(pal.sunColor, pal.sunAlpha * 0.95));
        halo.addColorStop(0.22, Cozy.rgb(pal.skyHorizon, pal.sunAlpha * 0.58));
        halo.addColorStop(0.6, Cozy.rgb(pal.skyLow, pal.sunAlpha * 0.22));
        halo.addColorStop(1, 'rgba(255,180,100,0)');
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(sx, sy, 195, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = Cozy.rgb(pal.sunColor, pal.sunAlpha * 0.92);
        ctx.beginPath();
        ctx.arc(sx, sy, 26, 0, Math.PI * 2);
        ctx.fill();
      }

      // Soft painterly layered evening clouds with feathered sunset undersides
      const drift = (this.time * 3.4) % 480;
      const drawCloudCluster = (baseX, baseY, scale, opacity) => {
        const x = ((baseX + drift) % 510) - 70;
        const puffs = [
          [-38, 4, 32, 13], [-12, -5, 38, 17], [22, -2, 34, 15], [48, 5, 26, 11], [4, 7, 46, 12],
        ];
        ctx.save();
        ctx.globalAlpha = opacity;
        for (let p = 0; p < puffs.length; p++) {
          const [dx, dy, rx, ry] = puffs[p];
          const px = x + dx * scale;
          const py = baseY + dy * scale;
          const rad = Math.max(rx, ry) * scale * 1.25;
          const cg = ctx.createRadialGradient(px, py + ry * scale * 0.45, rad * 0.1, px, py, rad);
          cg.addColorStop(0, Cozy.rgb(pal.cloudLit, 0.78));
          cg.addColorStop(0.55, Cozy.rgb(pal.cloudShade, 0.52));
          cg.addColorStop(1, Cozy.rgb(pal.cloudShade, 0));
          ctx.fillStyle = cg;
          ctx.beginPath();
          ctx.ellipse(px, py, rx * scale * 1.35, ry * scale * 1.35, -0.05, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      };
      drawCloudCluster(115, 224, 1.05, 0.72);
      drawCloudCluster(295, 286, 1.18, 0.76);
      drawCloudCluster(175, 352, 1.24, 0.68);
      drawCloudCluster(42, 306, 0.85, 0.52);

      // Distant soft rolling hills & neighborhood silhouettes
      ctx.fillStyle = Cozy.rgb(Cozy.mixColor(pal.distantTint, pal.skyLow, 0.25), 0.75);
      ctx.beginPath();
      ctx.moveTo(20, 560);
      ctx.lineTo(20, 456);
      ctx.quadraticCurveTo(115, 422, 215, 444);
      ctx.quadraticCurveTo(320, 466, 430, 434);
      ctx.lineTo(430, 560);
      ctx.closePath();
      ctx.fill();

      // Closer village gables & chimneys silhouette
      ctx.fillStyle = Cozy.rgb(pal.distantTint, 0.94);
      ctx.beginPath();
      ctx.moveTo(25, 560);
      ctx.lineTo(25, 476);
      ctx.lineTo(78, 476);
      ctx.lineTo(106, 444);
      ctx.lineTo(136, 474);
      ctx.lineTo(148, 474);
      ctx.lineTo(148, 434);
      ctx.lineTo(168, 418);
      ctx.lineTo(188, 434);
      ctx.lineTo(188, 470);
      ctx.lineTo(212, 470);
      ctx.lineTo(230, 446);
      ctx.lineTo(254, 468);
      ctx.lineTo(276, 468);
      ctx.lineTo(276, 432);
      ctx.lineTo(298, 416);
      ctx.lineTo(322, 432);
      ctx.lineTo(322, 462);
      ctx.lineTo(352, 442);
      ctx.lineTo(384, 460);
      ctx.lineTo(430, 458);
      ctx.lineTo(430, 560);
      ctx.closePath();
      ctx.fill();

      // Tiny chimney & faint curling evening hearth smoke from distant cottage
      ctx.fillStyle = Cozy.rgb(pal.distantTint, 0.95);
      ctx.fillRect(178, 412, 8, 16);
      ctx.save();
      ctx.strokeStyle = Cozy.rgb(pal.cloudLit, 0.24);
      ctx.lineWidth = 3;
      ctx.lineCap = 'round';
      const smk = Math.sin(this.time * 0.9) * 5;
      ctx.beginPath();
      ctx.moveTo(182, 410);
      ctx.bezierCurveTo(184 + smk, 396, 192 - smk * 0.5, 384, 200 + smk * 0.8, 368);
      ctx.stroke();
      ctx.restore();

      // Tiny warm glowing cottage windows outside as evening deepens
      if (pal.houseGlow > 0.05) {
        for (let i = 0; i < this.distantWindows.length; i++) {
          const dw = this.distantWindows[i];
          const pulse = 0.85 + 0.15 * Math.sin(this.time * 1.4 + dw.phase);
          ctx.fillStyle = `rgba(255, 206, 128, ${pal.houseGlow * pulse})`;
          ctx.fillRect(dw.x, dw.y, dw.w, dw.h);
          const wg = ctx.createRadialGradient(dw.x + 2, dw.y + 3, 1, dw.x + 2, dw.y + 3, 12);
          wg.addColorStop(0, `rgba(255, 192, 108, ${pal.houseGlow * 0.35})`);
          wg.addColorStop(1, 'rgba(255, 192, 108, 0)');
          ctx.fillStyle = wg;
          ctx.beginPath();
          ctx.arc(dw.x + 2, dw.y + 3, 12, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // Organic painterly garden tree bough & delicate clustered autumn-evening foliage outside upper-left window
      const sway = Math.sin(this.time * 0.85) * 5.2 + Math.sin(this.time * 1.9) * 1.8;
      ctx.save();
      const barkColor = Cozy.rgb(Cozy.mixColor(pal.distantTint, [24, 15, 12], 0.5));
      ctx.strokeStyle = barkColor;
      ctx.lineCap = 'round';
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(26, 158);
      ctx.bezierCurveTo(85, 178, 148 + sway * 0.5, 198 + sway * 0.25, 224 + sway, 184 + sway * 0.4);
      ctx.stroke();

      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(92 + sway * 0.25, 182);
      ctx.quadraticCurveTo(140 + sway * 0.6, 218, 178 + sway * 0.95, 240 + sway * 0.35);
      ctx.moveTo(148 + sway * 0.5, 188);
      ctx.quadraticCurveTo(174 + sway * 0.75, 158, 204 + sway, 148);
      ctx.stroke();

      // Delicate irregular foliage tufts (multiple small overlapping organic leaves per cluster)
      const foliageDark = Cozy.mixColor([42, 32, 34], pal.distantTint, 0.35);
      const foliageMid = Cozy.mixColor([74, 52, 46], pal.skyLow, 0.25 * (1 - this.state.evening * 0.7));
      const foliageRim = Cozy.mixColor(pal.skyHorizon, [255, 192, 114], 0.5);
      const boughNodes = [
        [62, 152, 1.0], [96, 168, 1.1], [134, 174, 1.15], [176, 176, 1.0], [216, 180, 0.85],
        [188, 148, 0.82], [126, 208, 0.95], [162, 228, 0.9], [186, 242, 0.7], [56, 196, 0.9], [108, 140, 0.85],
      ];
      for (let i = 0; i < boughNodes.length; i++) {
        const [nx, ny, sc] = boughNodes[i];
        const sw = sway * (0.35 + (i % 4) * 0.2);
        const cx = nx + sw;
        const cy = ny + sw * 0.24;
        // 5 irregular small leaves per tuft
        for (let k = 0; k < 5; k++) {
          const ang = i * 1.3 + k * 1.25;
          const ox = Math.cos(ang) * 11 * sc;
          const oy = Math.sin(ang) * 7.5 * sc;
          ctx.fillStyle = Cozy.rgb(k % 2 === 0 ? foliageDark : foliageMid, 0.86);
          ctx.beginPath();
          ctx.ellipse(cx + ox, cy + oy, 11 * sc, 5.5 * sc, ang * 0.5, 0, Math.PI * 2);
          ctx.fill();
        }
        if (pal.sunAlpha > 0.12) {
          ctx.fillStyle = Cozy.rgb(foliageRim, 0.28 * pal.sunAlpha);
          ctx.beginPath();
          ctx.ellipse(cx + 3, cy + 5 * sc, 12 * sc, 5 * sc, 0.25, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      ctx.restore();

      // Soft exterior evening rain streaks when Rain is enabled
      if (this.state.rainLevel > 0.01) {
        ctx.save();
        ctx.strokeStyle = Cozy.rgb(Cozy.mixColor([225, 226, 245], pal.skyHorizon, 0.45), 0.34 * this.state.rainLevel);
        ctx.lineWidth = 1.2;
        ctx.lineCap = 'round';
        for (let i = 0; i < this.rainStreaks.length; i++) {
          const r = this.rainStreaks[i];
          ctx.globalAlpha = r.alpha * this.state.rainLevel;
          ctx.beginPath();
          ctx.moveTo(r.x, r.y);
          ctx.lineTo(r.x - r.len * 0.14, r.y + r.len);
          ctx.stroke();
        }
        ctx.restore();
      }

      ctx.restore();
    }

  }

  // ------------------------------------------------------------------
  // LAYER 2: ROOM WALLS, MOLDING & WAINSCOTING
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawRoomArchitecture = function (ctx, pal) {
    // 1. Back Wall upper plaster
    const backGrad = ctx.createLinearGradient(CORNER_X, 70, 1560, 580);
    backGrad.addColorStop(0, '#c89e7a');
    backGrad.addColorStop(0.38, '#b28564');
    backGrad.addColorStop(0.75, '#91684e');
    backGrad.addColorStop(1, '#74523f');
    ctx.fillStyle = backGrad;
    ctx.fillRect(CORNER_X, 0, STAGE_W - CORNER_X, 628);
    ctx.fillStyle = this.textures.plaster;
    ctx.fillRect(CORNER_X, 0, STAGE_W - CORNER_X, 628);

    // Subtle soft corner vertical ambient occlusion shadow
    const cornerAO = ctx.createLinearGradient(CORNER_X, 0, CORNER_X + 58, 0);
    cornerAO.addColorStop(0, 'rgba(34, 18, 12, 0.34)');
    cornerAO.addColorStop(1, 'rgba(34, 18, 12, 0)');
    ctx.fillStyle = cornerAO;
    ctx.fillRect(CORNER_X, 0, 58, 628);

    // 2. Ceiling plane above crown molding
    const ceilGrad = ctx.createLinearGradient(485, 0, 1400, 82);
    ceilGrad.addColorStop(0, '#9b7b64');
    ceilGrad.addColorStop(1, '#684c3c');
    ctx.fillStyle = ceilGrad;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(STAGE_W, 0);
    ctx.lineTo(STAGE_W, 74);
    ctx.lineTo(CORNER_X, 74);
    ctx.lineTo(240, 0);
    ctx.closePath();
    ctx.fill();

    // Crown molding on back wall
    ctx.fillStyle = '#5e4030';
    ctx.fillRect(CORNER_X, 72, STAGE_W - CORNER_X, 12);
    ctx.fillStyle = '#8b654c';
    ctx.fillRect(CORNER_X, 72, STAGE_W - CORNER_X, 4);

    // Back wall warm walnut wainscoting (y = 516..626)
    const wainGrad = ctx.createLinearGradient(CORNER_X, 516, CORNER_X, 626);
    wainGrad.addColorStop(0, '#5a3c2c');
    wainGrad.addColorStop(0.5, '#4b3123');
    wainGrad.addColorStop(1, '#3a2419');
    ctx.fillStyle = wainGrad;
    ctx.fillRect(CORNER_X, 516, STAGE_W - CORNER_X, 112);
    ctx.fillStyle = this.textures.wood;
    ctx.fillRect(CORNER_X, 516, STAGE_W - CORNER_X, 112);

    // Chair rail & recessed wainscot panels
    ctx.fillStyle = '#7c563f';
    ctx.fillRect(CORNER_X, 512, STAGE_W - CORNER_X, 8);
    ctx.fillStyle = 'rgba(255, 212, 160, 0.14)';
    ctx.fillRect(CORNER_X, 512, STAGE_W - CORNER_X, 2);

    for (let px = CORNER_X + 18; px < 830; px += 112) {
      const pw = Math.min(92, 830 - px);
      if (pw < 36) break;
      ctx.strokeStyle = 'rgba(26, 14, 9, 0.5)';
      ctx.lineWidth = 2;
      ctx.strokeRect(px, 532, pw, 72);
      ctx.strokeStyle = 'rgba(210, 155, 108, 0.15)';
      ctx.lineWidth = 1;
      ctx.strokeRect(px + 2, 534, pw - 4, 68);
    }

    // Back wall baseboard
    ctx.fillStyle = '#362117';
    ctx.fillRect(CORNER_X, 614, STAGE_W - CORNER_X, 14);
    ctx.fillStyle = '#5e3f2d';
    ctx.fillRect(CORNER_X, 614, STAGE_W - CORNER_X, 3);

    // 3. Left Wall (with exact window opening punched out using evenodd!)
    const wx1 = 44;
    const wx2 = 402;
    const wt1 = leftWallY(wx1, 134);
    const wt2 = leftWallY(wx2, 134);
    const wb1 = leftWallY(wx1, 506);
    const wb2 = leftWallY(wx2, 506);

    const leftGrad = ctx.createLinearGradient(0, 120, CORNER_X, 600);
    leftGrad.addColorStop(0, '#725241');
    leftGrad.addColorStop(0.65, '#86624d');
    leftGrad.addColorStop(1, '#986f56');

    ctx.save();
    ctx.beginPath();
    // Outer left wall polygon
    ctx.moveTo(0, 0);
    ctx.lineTo(CORNER_X, 0);
    ctx.lineTo(CORNER_X, 628);
    ctx.lineTo(0, leftWallY(0, 628));
    ctx.closePath();
    // Inner window cutout
    ctx.moveTo(wx1, wt1);
    ctx.lineTo(wx2, wt2);
    ctx.lineTo(wx2, wb2);
    ctx.lineTo(wx1, wb1);
    ctx.closePath();
    ctx.fillStyle = leftGrad;
    ctx.fill('evenodd');
    ctx.fillStyle = this.textures.plaster;
    ctx.fill('evenodd');

    // Left wall wainscoting below chair rail (clipped cleanly below window)
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 516));
    ctx.lineTo(CORNER_X, 516);
    ctx.lineTo(CORNER_X, 628);
    ctx.lineTo(0, leftWallY(0, 628));
    ctx.closePath();
    ctx.fillStyle = '#472e21';
    ctx.fill();
    ctx.fillStyle = this.textures.wood;
    ctx.fill();

    // Left wall chair rail
    ctx.strokeStyle = '#6c4935';
    ctx.lineWidth = 7;
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 516));
    ctx.lineTo(CORNER_X, 516);
    ctx.stroke();

    // Left wall baseboard
    ctx.fillStyle = '#2e1b12';
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 613));
    ctx.lineTo(CORNER_X, 613);
    ctx.lineTo(CORNER_X, 628);
    ctx.lineTo(0, leftWallY(0, 628));
    ctx.closePath();
    ctx.fill();

    // Left wall crown molding
    ctx.strokeStyle = '#56392a';
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.moveTo(225, 0);
    ctx.lineTo(CORNER_X, 74);
    ctx.stroke();

    // Soft shadow right next to corner on left wall
    const leftCornerAO = ctx.createLinearGradient(CORNER_X - 42, 0, CORNER_X, 0);
    leftCornerAO.addColorStop(0, 'rgba(28, 15, 10, 0)');
    leftCornerAO.addColorStop(1, 'rgba(28, 15, 10, 0.36)');
    ctx.fillStyle = leftCornerAO;
    ctx.fillRect(CORNER_X - 42, 68, 42, 560);
    ctx.restore();
  };

  // ------------------------------------------------------------------
  // WINDOW REVEAL, MULLIONS, GLASS RAINDROPS & COZY SILL PROPS
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawWindowFrameAndSill = function (ctx, pal) {
    const wx1 = 44;
    const wx2 = 402;
    const wt1 = leftWallY(wx1, 134);
    const wt2 = leftWallY(wx2, 134);
    const wb1 = leftWallY(wx1, 506);
    const wb2 = leftWallY(wx2, 506);

    // Subtle glass evening reflection tint + raindrops on the glass
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(wx1, wt1);
    ctx.lineTo(wx2, wt2);
    ctx.lineTo(wx2, wb2);
    ctx.lineTo(wx1, wb1);
    ctx.closePath();
    ctx.clip();

    // Delicate diagonal window glass sheen
    const sheen = ctx.createLinearGradient(wx1, wt1, wx2, wb2);
    sheen.addColorStop(0, 'rgba(255, 232, 196, 0.06)');
    sheen.addColorStop(0.5, 'rgba(255, 224, 180, 0.02)');
    sheen.addColorStop(1, 'rgba(255, 235, 200, 0.08)');
    ctx.fillStyle = sheen;
    ctx.fillRect(wx1, 0, wx2 - wx1, 600);

    // Glistening raindrops on glass panes when rain is active
    if (this.state.rainLevel > 0.01) {
      for (let i = 0; i < this.glassDrops.length; i++) {
        const d = this.glassDrops[i];
        ctx.fillStyle = Cozy.rgb(Cozy.mixColor([220, 230, 255], pal.skyHorizon, 0.6), 0.42 * this.state.rainLevel);
        ctx.beginPath();
        ctx.ellipse(d.x, d.y, d.r * 0.85, d.r * 1.35, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = `rgba(255, 245, 225, ${0.62 * this.state.rainLevel})`;
        ctx.beginPath();
        ctx.arc(d.x - d.r * 0.25, d.y - d.r * 0.35, d.r * 0.35, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.restore();

    // Deep interior wood reveal on the right & bottom inside edges of window recess
    const revealDepth = 20;
    // Right jamb interior reveal (catches direct warm sunset light!)
    const jambGrad = ctx.createLinearGradient(wx2 - revealDepth, wt2, wx2, wb2);
    jambGrad.addColorStop(0, Cozy.rgb(Cozy.mixColor([98, 66, 48], pal.windowLight, 0.35 * pal.windowStrength)));
    jambGrad.addColorStop(1, '#583929');
    ctx.fillStyle = jambGrad;
    ctx.beginPath();
    ctx.moveTo(wx2 - revealDepth, leftWallY(wx2 - revealDepth, 140));
    ctx.lineTo(wx2, wt2);
    ctx.lineTo(wx2, wb2);
    ctx.lineTo(wx2 - revealDepth, leftWallY(wx2 - revealDepth, 500));
    ctx.closePath();
    ctx.fill();

    // Wooden window mullions (2 vertical bars, 2 horizontal bars = 3x3 cottage panes)
    const drawMullionLine = (x1, y1, x2, y2, w) => {
      ctx.strokeStyle = '#3d261a';
      ctx.lineWidth = w + 2;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();

      // Warm sunlit edge highlight along right/bottom bevel of mullion
      ctx.strokeStyle = Cozy.rgb(Cozy.mixColor([134, 92, 62], pal.windowLight, 0.48 * pal.windowStrength), 0.78);
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(x1 + 1.5, y1 + 1.5);
      ctx.lineTo(x2 + 1.5, y2 + 1.5);
      ctx.stroke();
    };

    const vx1 = 166;
    const vx2 = 286;
    drawMullionLine(vx1, leftWallY(vx1, 134), vx1, leftWallY(vx1, 506), 6);
    drawMullionLine(vx2, leftWallY(vx2, 134), vx2, leftWallY(vx2, 506), 6);

    drawMullionLine(wx1, leftWallY(wx1, 258), wx2 - 6, leftWallY(wx2 - 6, 258), 6);
    drawMullionLine(wx1, leftWallY(wx1, 382), wx2 - 6, leftWallY(wx2 - 6, 382), 8);

    // Outer wooden casing molding around window
    ctx.strokeStyle = '#4c3122';
    ctx.lineWidth = 14;
    ctx.lineJoin = 'miter';
    ctx.beginPath();
    ctx.moveTo(wx1, wt1);
    ctx.lineTo(wx2, wt2);
    ctx.lineTo(wx2, wb2);
    ctx.lineTo(wx1, wb1);
    ctx.closePath();
    ctx.stroke();

    ctx.strokeStyle = '#6f4c36';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(wx1 - 6, wt1 - 4);
    ctx.lineTo(wx2 + 6, wt2 - 2);
    ctx.lineTo(wx2 + 6, wb2 + 6);
    ctx.stroke();

    // Wide cozy sunlit wooden window sill
    ctx.save();
    const sillTop = ctx.createLinearGradient(wx1, wb1, wx2, wb2);
    sillTop.addColorStop(0, Cozy.rgb(Cozy.mixColor([118, 78, 52], pal.windowLight, 0.45 * pal.windowStrength)));
    sillTop.addColorStop(1, Cozy.rgb(Cozy.mixColor([136, 92, 60], pal.windowLight, 0.35 * pal.windowStrength)));

    // Sill top shelf face protruding slightly into room
    ctx.fillStyle = sillTop;
    ctx.beginPath();
    ctx.moveTo(wx1 - 14, wb1 - 2);
    ctx.lineTo(wx2 + 16, wb2 - 2);
    ctx.lineTo(wx2 + 34, wb2 + 12);
    ctx.lineTo(wx1 - 6, wb1 + 14);
    ctx.closePath();
    ctx.fill();

    // Sill front lip edge
    ctx.fillStyle = '#472d1f';
    ctx.beginPath();
    ctx.moveTo(wx1 - 6, wb1 + 14);
    ctx.lineTo(wx2 + 34, wb2 + 12);
    ctx.lineTo(wx2 + 34, wb2 + 24);
    ctx.lineTo(wx1 - 6, wb1 + 28);
    ctx.closePath();
    ctx.fill();

    // Small decorative bud vase & stacked pocket books on the window sill
    const bx = 250;
    const by = leftWallY(bx, 508) + 4;
    // Two stacked pocket books
    ctx.fillStyle = '#6c342b';
    ctx.beginPath();
    ctx.roundRect(bx - 30, by - 12, 54, 11, 2);
    ctx.fill();
    ctx.fillStyle = '#dfd0b4';
    ctx.fillRect(bx - 27, by - 10, 48, 7);
    ctx.fillStyle = '#385245';
    ctx.beginPath();
    ctx.roundRect(bx - 24, by - 22, 46, 10, 2);
    ctx.fill();

    // Amber glass bud vase with tiny sprig of golden dried grass
    const vx = 328;
    const vy = leftWallY(vx, 508) + 3;
    ctx.strokeStyle = 'rgba(212, 166, 96, 0.85)';
    ctx.lineWidth = 1.4;
    const twigSway = Math.sin(this.time * 1.1) * 1.8;
    ctx.beginPath();
    ctx.moveTo(vx, vy - 28);
    ctx.quadraticCurveTo(vx - 6, vy - 50, vx - 10 + twigSway, vy - 66);
    ctx.moveTo(vx + 2, vy - 28);
    ctx.quadraticCurveTo(vx + 8, vy - 46, vx + 13 + twigSway, vy - 58);
    ctx.stroke();

    const vaseGrad = ctx.createRadialGradient(vx - 4, vy - 14, 2, vx, vy - 12, 16);
    vaseGrad.addColorStop(0, '#ffd48f');
    vaseGrad.addColorStop(0.5, '#c47435');
    vaseGrad.addColorStop(1, '#5c2d14');
    ctx.fillStyle = vaseGrad;
    ctx.beginPath();
    ctx.ellipse(vx, vy - 12, 11, 14, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillRect(vx - 4, vy - 31, 8, 9);
    ctx.restore();
  };

  // ------------------------------------------------------------------
  // SHEER WARM LINEN CURTAINS GENTLY BILLOWING
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawCurtains = function (ctx, pal) {
    const rodY1 = leftWallY(16, 108);
    const rodY2 = leftWallY(442, 108);

    // Antique bronze curtain rod
    ctx.strokeStyle = '#352218';
    ctx.lineWidth = 5.5;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(14, rodY1);
    ctx.lineTo(444, rodY2);
    ctx.stroke();

    // Brass rod finial at right end
    ctx.fillStyle = '#a87d43';
    ctx.beginPath();
    ctx.arc(446, rodY2, 7.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#efd29b';
    ctx.beginPath();
    ctx.arc(444, rodY2 - 2, 2.5, 0, Math.PI * 2);
    ctx.fill();

    const breeze = Math.sin(this.time * 0.95) * 6.5 + Math.sin(this.time * 1.85 + 0.8) * 2.5;
    const warmEdge = Cozy.mixColor([245, 224, 192], pal.windowLight, 0.55 * pal.windowStrength);

    // Right sheer linen curtain panel (richly backlit along left inner edge)
    const drawCurtainPanel = (topX1, topX2, botX1, botX2, topY1, topY2, botY, dir) => {
      ctx.save();
      const grad = ctx.createLinearGradient(topX1, topY1, topX2, topY2);
      if (dir > 0) {
        grad.addColorStop(0, Cozy.rgb(warmEdge, 0.86));
        grad.addColorStop(0.32, 'rgba(214, 184, 152, 0.88)');
        grad.addColorStop(0.75, 'rgba(176, 144, 118, 0.94)');
        grad.addColorStop(1, 'rgba(130, 102, 82, 0.96)');
      } else {
        grad.addColorStop(0, 'rgba(128, 100, 82, 0.95)');
        grad.addColorStop(0.65, 'rgba(192, 162, 134, 0.9)');
        grad.addColorStop(1, Cozy.rgb(warmEdge, 0.82));
      }
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(topX1, topY1);
      ctx.lineTo(topX2, topY2);
      ctx.bezierCurveTo(
        topX2 + breeze * 0.45,
        (topY2 + botY) * 0.45,
        botX2 + breeze * 0.85,
        (topY2 + botY) * 0.78,
        botX2 + breeze * 0.6,
        botY
      );
      ctx.lineTo(botX1 + breeze * 0.95, botY + 10);
      ctx.bezierCurveTo(
        botX1 + breeze * 1.1,
        (topY1 + botY) * 0.72,
        topX1 + breeze * 0.4,
        (topY1 + botY) * 0.38,
        topX1,
        topY1
      );
      ctx.closePath();
      ctx.fill();

      // Soft vertical linen drapery folds
      const folds = 4;
      for (let f = 1; f < folds; f++) {
        const u = f / folds;
        const fxTop = Cozy.lerp(topX1, topX2, u);
        const fyTop = Cozy.lerp(topY1, topY2, u);
        const fxBot = Cozy.lerp(botX1, botX2, u) + breeze * (0.65 + (1 - u) * 0.3);
        ctx.strokeStyle = f % 2 === 0 ? 'rgba(72, 46, 34, 0.22)' : 'rgba(255, 236, 206, 0.22)';
        ctx.lineWidth = 3.5;
        ctx.beginPath();
        ctx.moveTo(fxTop, fyTop + 6);
        ctx.quadraticCurveTo(fxTop + breeze * 0.55, (fyTop + botY) * 0.55, fxBot, botY + 4);
        ctx.stroke();
      }
      ctx.restore();
    };

    // Left narrow curtain framing far left edge
    drawCurtainPanel(0, 82, 0, 58, leftWallY(0, 112), leftWallY(82, 112), 684, -1);

    // Right graceful draped curtain between window & corner
    drawCurtainPanel(346, 434, 370, 444, leftWallY(346, 112), leftWallY(434, 112), 638, 1);

    // Curtain rings on rod
    const ringXs = [24, 48, 72, 354, 374, 394, 414, 430];
    ctx.strokeStyle = '#9b7440';
    ctx.lineWidth = 2;
    for (let i = 0; i < ringXs.length; i++) {
      const rx = ringXs[i];
      const ry = leftWallY(rx, 108);
      ctx.beginPath();
      ctx.ellipse(rx, ry + 3, 3.2, 5.2, 0, 0, Math.PI * 2);
      ctx.stroke();
    }
  };

  // ------------------------------------------------------------------
  // FRAMED ART PRINTS & REAL-TIME BRASS PENDULUM WALL CLOCK
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawWallDecorAndClock = function (ctx, pal) {
    // 1. Botanical Fern Print Frame (upper left of back wall alcove)
    const drawFrame = (x, y, w, h, drawArt) => {
      // Soft directional shadow cast down-right from window light
      ctx.fillStyle = 'rgba(26, 14, 10, 0.28)';
      ctx.beginPath();
      ctx.roundRect(x + 7, y + 7, w, h, 3);
      ctx.fill();

      // Slim walnut wooden frame
      ctx.fillStyle = '#472c1e';
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, 2);
      ctx.fill();
      ctx.strokeStyle = '#79523a';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(x + 1, y + 1, w - 2, h - 2);

      // Warm cream archival mat
      ctx.fillStyle = '#eadbc3';
      ctx.fillRect(x + 7, y + 7, w - 14, h - 14);

      ctx.save();
      ctx.beginPath();
      ctx.rect(x + 14, y + 14, w - 28, h - 28);
      ctx.clip();
      drawArt(x + 14, y + 14, w - 28, h - 28);
      ctx.restore();
    };

    // Vertical framed gallery diptych cleanly to the left of the floor lamp shade
    // Frame 1: Pressed Botanical Herb Leaf
    drawFrame(512, 176, 88, 116, (ax, ay, aw, ah) => {
      ctx.fillStyle = '#dfd0b6';
      ctx.fillRect(ax, ay, aw, ah);
      ctx.strokeStyle = '#4c624d';
      ctx.lineWidth = 1.9;
      ctx.beginPath();
      ctx.moveTo(ax + aw * 0.48, ay + ah - 7);
      ctx.quadraticCurveTo(ax + aw * 0.44, ay + ah * 0.5, ax + aw * 0.56, ay + 10);
      ctx.stroke();
      ctx.fillStyle = '#536b52';
      for (let i = 0; i < 6; i++) {
        const ly = ay + ah - 18 - i * 11.5;
        const side = i % 2 === 0 ? -1 : 1;
        ctx.beginPath();
        ctx.ellipse(ax + aw * 0.5 + side * 10.5, ly, 10.5, 4, side * -0.42, 0, Math.PI * 2);
        ctx.fill();
      }
    });

    // Frame 2: Golden Moon Phases on Deep Indigo (cleanly beneath Frame 1, never obscured by lamp!)
    drawFrame(512, 308, 88, 116, (ax, ay, aw, ah) => {
      ctx.fillStyle = '#242a40';
      ctx.fillRect(ax, ay, aw, ah);
      const cx = ax + aw / 2;
      ctx.fillStyle = '#e5b86d';
      ctx.beginPath();
      ctx.arc(cx, ay + 20, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#242a40';
      ctx.beginPath();
      ctx.arc(cx + 3.6, ay + 20, 7.2, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#f2ca82';
      ctx.beginPath();
      ctx.arc(cx, ay + 44, 9.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#e5b86d';
      ctx.beginPath();
      ctx.arc(cx, ay + 68, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#242a40';
      ctx.beginPath();
      ctx.arc(cx - 3.6, ay + 68, 7.2, 0, Math.PI * 2);
      ctx.fill();
    });

    // Vintage Brass Wall Clock cleanly centered in the open wall space above the lamp arch
    const cx = 708;
    const cy = 166;
    const swing = Math.sin(this.time * 2.1) * 0.24;

    // Swinging brass pendulum below clock
    ctx.save();
    ctx.translate(cx, cy + 26);
    ctx.rotate(swing);
    ctx.strokeStyle = '#9c733d';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(0, 32);
    ctx.stroke();
    ctx.fillStyle = '#cfa05a';
    ctx.beginPath();
    ctx.arc(0, 35, 6.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // Clock drop shadow
    ctx.fillStyle = 'rgba(24, 13, 9, 0.28)';
    ctx.beginPath();
    ctx.arc(cx + 5, cy + 5, 31, 0, Math.PI * 2);
    ctx.fill();

    // Aged brass bezel
    const bezel = ctx.createLinearGradient(cx - 30, cy - 30, cx + 30, cy + 30);
    bezel.addColorStop(0, '#dfb672');
    bezel.addColorStop(0.5, '#9d7238');
    bezel.addColorStop(1, '#583d1c');
    ctx.fillStyle = bezel;
    ctx.beginPath();
    ctx.arc(cx, cy, 30, 0, Math.PI * 2);
    ctx.fill();

    // Cream enamel dial
    ctx.fillStyle = '#f3e5cb';
    ctx.beginPath();
    ctx.arc(cx, cy, 24.5, 0, Math.PI * 2);
    ctx.fill();

    // Hour ticks
    ctx.strokeStyle = '#3e291d';
    for (let h = 0; h < 12; h++) {
      const a = (h / 12) * Math.PI * 2;
      ctx.lineWidth = h % 3 === 0 ? 1.8 : 1;
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(a) * 18.5, cy + Math.sin(a) * 18.5);
      ctx.lineTo(cx + Math.cos(a) * 22, cy + Math.sin(a) * 22);
      ctx.stroke();
    }

    // Hands synced gently to evening / real clock
    const now = new Date();
    const mins = now.getMinutes() + now.getSeconds() / 60;
    const hrs = (now.getHours() % 12) + mins / 60;
    const minAng = (mins / 60) * Math.PI * 2 - Math.PI / 2;
    const hrAng = (hrs / 12) * Math.PI * 2 - Math.PI / 2;

    ctx.strokeStyle = '#2d1c13';
    ctx.lineCap = 'round';
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + Math.cos(hrAng) * 12, cy + Math.sin(hrAng) * 12);
    ctx.stroke();

    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + Math.cos(minAng) * 17, cy + Math.sin(minAng) * 17);
    ctx.stroke();

    ctx.fillStyle = '#8b5e2b';
    ctx.beginPath();
    ctx.arc(cx, cy, 2.4, 0, Math.PI * 2);
    ctx.fill();
  };

  // ------------------------------------------------------------------
  // BUILT-IN FLOOR-TO-CEILING WALNUT BOOKCASE (90+ BOOKS + CURIOS + POTHOS)
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawBuiltInBookshelf = function (ctx, pal) {
    const bx = 838;
    const by = 104;
    const bw = 620;
    const bh = 524;

    // Soft cast shadow behind left edge of bookcase
    const leftShadow = ctx.createLinearGradient(bx - 18, 0, bx, 0);
    leftShadow.addColorStop(0, 'rgba(20, 10, 6, 0)');
    leftShadow.addColorStop(1, 'rgba(20, 10, 6, 0.34)');
    ctx.fillStyle = leftShadow;
    ctx.fillRect(bx - 18, by, 18, bh);

    // Outer dark walnut carcass
    const woodGrad = ctx.createLinearGradient(bx, by, bx + bw, by + bh);
    woodGrad.addColorStop(0, '#5a3b29');
    woodGrad.addColorStop(0.5, '#462c1e');
    woodGrad.addColorStop(1, '#331f15');
    ctx.fillStyle = woodGrad;
    ctx.fillRect(bx, by, bw, bh);
    ctx.fillStyle = this.textures.wood;
    ctx.fillRect(bx, by, bw, bh);

    // Decorative top cornice molding
    ctx.fillStyle = '#684430';
    ctx.fillRect(bx - 10, by - 12, bw + 20, 14);
    ctx.fillStyle = '#8a5d42';
    ctx.fillRect(bx - 10, by - 12, bw + 20, 3);
    ctx.fillStyle = '#2d1a11';
    ctx.fillRect(bx - 4, by + 2, bw + 8, 5);

    // Draw each cubby recess, shelf shadow, books & curios
    const { compartments } = this.bookshelf;
    for (let c = 0; c < compartments.length; c++) {
      const comp = compartments[c];
      const topY = comp.bottomY - 82;

      // Deep warm shadowed interior backing of cubby
      const backGrad = ctx.createLinearGradient(comp.x, topY, comp.x, comp.bottomY);
      backGrad.addColorStop(0, '#22140e');
      backGrad.addColorStop(0.28, '#321e15');
      backGrad.addColorStop(1, '#3c251a');
      ctx.fillStyle = backGrad;
      ctx.fillRect(comp.x, topY, comp.w, 82);

      // Draw all items in compartment
      for (let i = 0; i < comp.items.length; i++) {
        const item = comp.items[i];
        if (item.kind === 'book') {
          this.drawShelfBook(ctx, item);
        } else if (item.kind === 'stack') {
          for (let s = 0; s < item.books.length; s++) {
            const sb = item.books[s];
            ctx.fillStyle = sb.color;
            ctx.beginPath();
            ctx.roundRect(sb.x, sb.y, sb.w, sb.h, 1.5);
            ctx.fill();
            // Spine sheen
            ctx.fillStyle = 'rgba(255, 232, 195, 0.14)';
            ctx.fillRect(sb.x, sb.y, sb.w, 2.5);
            ctx.fillStyle = 'rgba(18, 9, 5, 0.28)';
            ctx.fillRect(sb.x, sb.y + sb.h - 2, sb.w, 2);
            if (sb.accent) {
              ctx.fillStyle = 'rgba(232, 192, 118, 0.65)';
              ctx.fillRect(sb.x + 8, sb.y + 1, 3, sb.h - 2);
              ctx.fillRect(sb.x + sb.w - 11, sb.y + 1, 3, sb.h - 2);
            }
          }
        } else if (item.kind === 'curio') {
          this.drawShelfCurio(ctx, item);
        }
      }

      // Soft ambient occlusion directly under the upper shelf overhang
      const overhang = ctx.createLinearGradient(comp.x, topY, comp.x, topY + 18);
      overhang.addColorStop(0, 'rgba(16, 8, 5, 0.52)');
      overhang.addColorStop(1, 'rgba(16, 8, 5, 0)');
      ctx.fillStyle = overhang;
      ctx.fillRect(comp.x, topY, comp.w, 18);

      // Shelf plank front edge
      ctx.fillStyle = '#5e3d2b';
      ctx.fillRect(comp.x - 4, comp.bottomY, comp.w + 8, 12);
      ctx.fillStyle = 'rgba(255, 214, 165, 0.16)';
      ctx.fillRect(comp.x - 4, comp.bottomY, comp.w + 8, 2);
      ctx.fillStyle = 'rgba(20, 10, 6, 0.45)';
      ctx.fillRect(comp.x - 4, comp.bottomY + 10, comp.w + 8, 2);
    }

    // Center & outer vertical stiles highlights
    ctx.fillStyle = 'rgba(255, 212, 164, 0.12)';
    ctx.fillRect(bx, by + 6, 3, bh - 6);
    ctx.fillRect(1140, by + 6, 3, bh - 36);

    // Solid bottom plinth grounding bookcase
    ctx.fillStyle = '#382217';
    ctx.fillRect(bx - 4, 600, bw + 8, 28);
    ctx.fillStyle = '#563726';
    ctx.fillRect(bx - 4, 600, bw + 8, 3);

    // Trailing Pothos ivy vines cascading gracefully down from top-left shelf!
    this.drawTrailingPothos(ctx, 908, 212);

    // Antique Brass Library Picture Light mounted above the right bookcase bay
    const sx = 1298;
    const sy = by - 8;
    ctx.strokeStyle = '#9a7138';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(sx - 28, sy - 2);
    ctx.quadraticCurveTo(sx - 28, sy - 20, sx - 16, sy - 20);
    ctx.moveTo(sx + 28, sy - 2);
    ctx.quadraticCurveTo(sx + 28, sy - 20, sx + 16, sy - 20);
    ctx.stroke();

    const barGrad = ctx.createLinearGradient(sx - 64, sy - 26, sx + 64, sy - 14);
    barGrad.addColorStop(0, '#8d642e');
    barGrad.addColorStop(0.5, '#e2b96f');
    barGrad.addColorStop(1, '#7c5525');
    ctx.fillStyle = barGrad;
    ctx.beginPath();
    ctx.roundRect(sx - 64, sy - 25, 128, 11, 5);
    ctx.fill();
    // Warm inner bulb slit along underside of brass library light
    if (this.state.lampLevel > 0.05) {
      ctx.fillStyle = `rgba(255, 232, 168, ${0.85 * this.state.lampLevel})`;
      ctx.fillRect(sx - 54, sy - 15, 108, 2.5);
    }
  };

  ReadingCornerScene.prototype.drawShelfBook = function (ctx, b) {
    ctx.save();
    if (b.tilt !== 0) {
      ctx.translate(b.x + b.w * 0.5, b.y + b.h);
      ctx.rotate(b.tilt);
      ctx.translate(-(b.x + b.w * 0.5), -(b.y + b.h));
    }

    // Book spine body
    ctx.fillStyle = b.color;
    ctx.beginPath();
    ctx.roundRect(b.x, b.y, b.w, b.h, [2, 2, 0, 0]);
    ctx.fill();

    // Rounded spine cylindrical shading (left highlight, right crevice shadow)
    const sg = ctx.createLinearGradient(b.x, b.y, b.x + b.w, b.y);
    sg.addColorStop(0, 'rgba(255, 232, 198, 0.22)');
    sg.addColorStop(0.25, 'rgba(255, 232, 198, 0.05)');
    sg.addColorStop(0.8, 'rgba(18, 9, 5, 0.14)');
    sg.addColorStop(1, 'rgba(14, 7, 4, 0.42)');
    ctx.fillStyle = sg;
    ctx.fillRect(b.x, b.y, b.w, b.h);

    // Gold leaf bands / spine labels
    if (b.hasGoldBands) {
      ctx.fillStyle = 'rgba(236, 198, 128, 0.56)';
      ctx.fillRect(b.x + 1.5, b.y + 8, b.w - 3, 2);
      if (b.bandStyle !== 0) {
        ctx.fillRect(b.x + 1.5, b.y + 12, b.w - 3, 1.3);
      }
      ctx.fillRect(b.x + 1.5, b.y + b.h - 10, b.w - 3, 2);
    }
    if (b.hasLabel && b.w > 11) {
      ctx.fillStyle = 'rgba(244, 230, 202, 0.78)';
      ctx.fillRect(b.x + 2.5, b.y + 18, b.w - 5, 13);
    }

    ctx.restore();
  };

  ReadingCornerScene.prototype.drawShelfCurio = function (ctx, item) {
    const cx = item.x + item.w * 0.5;
    const by = item.y;

    if (item.type === 'pothos') {
      // Ceramic pot on top-left shelf
      const pg = ctx.createLinearGradient(cx - 18, by - 30, cx + 18, by);
      pg.addColorStop(0, '#d7c3a6');
      pg.addColorStop(1, '#9a8165');
      ctx.fillStyle = pg;
      ctx.beginPath();
      ctx.moveTo(cx - 18, by - 32);
      ctx.lineTo(cx + 18, by - 32);
      ctx.lineTo(cx + 13, by);
      ctx.lineTo(cx - 13, by);
      ctx.closePath();
      ctx.fill();
      // Upper crown leaves
      const leaves = [
        [-14, -36, -0.4], [-4, -44, -0.1], [8, -42, 0.3], [16, -34, 0.6], [-20, -28, -0.8],
      ];
      for (let i = 0; i < leaves.length; i++) {
        const [dx, dy, rot] = leaves[i];
        ctx.fillStyle = i % 2 === 0 ? '#3e6243' : '#587f55';
        ctx.beginPath();
        ctx.ellipse(cx + dx, by + dy, 10, 6, rot, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (item.type === 'globe') {
      // Vintage brass & parchment globe
      ctx.fillStyle = '#8b6334';
      ctx.fillRect(cx - 13, by - 6, 26, 6);
      ctx.fillRect(cx - 3, by - 16, 6, 10);
      // Brass meridian arc
      ctx.strokeStyle = '#c49650';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(cx, by - 37, 23, -Math.PI * 0.35, Math.PI * 0.65);
      ctx.stroke();
      // Parchment globe sphere
      const gg = ctx.createRadialGradient(cx - 6, by - 44, 3, cx, by - 37, 20);
      gg.addColorStop(0, '#f0d9ad');
      gg.addColorStop(0.65, '#ba9563');
      gg.addColorStop(1, '#5d4428');
      ctx.fillStyle = gg;
      ctx.beginPath();
      ctx.arc(cx, by - 37, 19.5, 0, Math.PI * 2);
      ctx.fill();
      // Faint continents
      ctx.fillStyle = 'rgba(94, 114, 82, 0.45)';
      ctx.beginPath();
      ctx.ellipse(cx - 6, by - 40, 7, 5, 0.3, 0, Math.PI * 2);
      ctx.ellipse(cx + 6, by - 32, 6, 8, -0.2, 0, Math.PI * 2);
      ctx.fill();
    } else if (item.type === 'vase') {
      // Stoneware pitcher & eucalyptus stems
      ctx.strokeStyle = '#5e765c';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx, by - 42);
      ctx.quadraticCurveTo(cx - 10, by - 62, cx - 14, by - 76);
      ctx.moveTo(cx + 2, by - 42);
      ctx.quadraticCurveTo(cx + 8, by - 60, cx + 13, by - 72);
      ctx.stroke();
      ctx.fillStyle = '#759173';
      const buds = [[-8, -58], [-13, -68], [-6, -72], [8, -56], [12, -66]];
      for (let i = 0; i < buds.length; i++) {
        ctx.beginPath();
        ctx.arc(cx + buds[i][0], by + buds[i][1], 4, 0, Math.PI * 2);
        ctx.fill();
      }
      const vg = ctx.createLinearGradient(cx - 14, by - 42, cx + 14, by);
      vg.addColorStop(0, '#d89b6d');
      vg.addColorStop(0.55, '#b66944');
      vg.addColorStop(1, '#733b25');
      ctx.fillStyle = vg;
      ctx.beginPath();
      ctx.ellipse(cx, by - 19, 14, 19, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillRect(cx - 6, by - 44, 12, 12);
    } else if (item.type === 'hourglass') {
      // Antique brass hourglass
      ctx.fillStyle = '#b98d4b';
      ctx.fillRect(cx - 14, by - 5, 28, 5);
      ctx.fillRect(cx - 14, by - 50, 28, 5);
      ctx.strokeStyle = '#9a7138';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(cx - 11, by - 45);
      ctx.lineTo(cx - 11, by - 5);
      ctx.moveTo(cx + 11, by - 45);
      ctx.lineTo(cx + 11, by - 5);
      ctx.stroke();
      // Glass bulbs & warm golden sand
      ctx.fillStyle = 'rgba(255, 240, 215, 0.25)';
      ctx.beginPath();
      ctx.moveTo(cx - 9, by - 45);
      ctx.lineTo(cx + 9, by - 45);
      ctx.lineTo(cx + 1.5, by - 25);
      ctx.lineTo(cx + 9, by - 5);
      ctx.lineTo(cx - 9, by - 5);
      ctx.lineTo(cx - 1.5, by - 25);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = '#e5be7c';
      ctx.beginPath();
      ctx.moveTo(cx - 7, by - 5);
      ctx.lineTo(cx + 7, by - 5);
      ctx.lineTo(cx, by - 16);
      ctx.closePath();
      ctx.fill();
    } else if (item.type === 'basket') {
      // Woven shelf storage basket
      const bg = ctx.createLinearGradient(item.x, by - 54, item.x + item.w, by);
      bg.addColorStop(0, '#b58d5b');
      bg.addColorStop(0.6, '#8f693e');
      bg.addColorStop(1, '#684a2a');
      ctx.fillStyle = bg;
      ctx.beginPath();
      ctx.roundRect(item.x + 4, by - 54, item.w - 8, 54, [4, 4, 2, 2]);
      ctx.fill();
      // Woven basket horizontal weave lines
      ctx.strokeStyle = 'rgba(54, 34, 18, 0.45)';
      ctx.lineWidth = 1.4;
      for (let wy = by - 46; wy < by - 4; wy += 8) {
        ctx.beginPath();
        ctx.moveTo(item.x + 6, wy);
        ctx.lineTo(item.x + item.w - 6, wy);
        ctx.stroke();
      }
      // Handle cutout
      ctx.fillStyle = '#2d1a10';
      ctx.beginPath();
      ctx.roundRect(cx - 15, by - 42, 30, 8, 4);
      ctx.fill();
    }
  };

  ReadingCornerScene.prototype.drawTrailingPothos = function (ctx, startX, startY) {
    const sway = Math.sin(this.time * 0.75) * 3.2;
    const vines = [
      { dx: -16, len: 118, curve: -18, leaves: 7 },
      { dx: -4, len: 162, curve: -8, leaves: 9 },
      { dx: 10, len: 96, curve: 14, leaves: 6 },
    ];

    for (let v = 0; v < vines.length; v++) {
      const vine = vines[v];
      ctx.strokeStyle = '#365439';
      ctx.lineWidth = 1.7;
      ctx.beginPath();
      ctx.moveTo(startX + vine.dx, startY - 22);
      ctx.quadraticCurveTo(
        startX + vine.dx + vine.curve + sway * 0.5,
        startY + vine.len * 0.45,
        startX + vine.dx + vine.curve * 0.5 + sway,
        startY + vine.len
      );
      ctx.stroke();

      for (let i = 1; i <= vine.leaves; i++) {
        const u = i / vine.leaves;
        const lx =
          startX +
          vine.dx +
          vine.curve * (1.2 * u * (1 - u) + 0.5 * u) +
          sway * u;
        const ly = startY - 12 + (vine.len + 12) * u;
        const side = i % 2 === 0 ? 1 : -1;
        ctx.fillStyle = i % 3 === 0 ? '#6b9460' : '#456b48';
        ctx.beginPath();
        ctx.ellipse(lx + side * 6, ly, 8.5 - u * 2.2, 5.2 - u * 1.2, side * 0.55, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  };

  // ------------------------------------------------------------------
  // WALNUT HARDWOOD FLOOR & HAND-WOVEN KILIM AREA RUG
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawFloorAndRug = function (ctx, pal) {
    // 1. Floor base polygon
    const floorGrad = ctx.createLinearGradient(200, 624, 1400, 900);
    floorGrad.addColorStop(0, '#6a452e');
    floorGrad.addColorStop(0.42, '#5a3925');
    floorGrad.addColorStop(0.82, '#442a1b');
    floorGrad.addColorStop(1, '#311d13');

    ctx.fillStyle = floorGrad;
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 626));
    ctx.lineTo(CORNER_X, 626);
    ctx.lineTo(STAGE_W, 626);
    ctx.lineTo(STAGE_W, STAGE_H);
    ctx.lineTo(0, STAGE_H);
    ctx.closePath();
    ctx.fill();

    // Clip to floor for wood planks & rug
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 626));
    ctx.lineTo(CORNER_X, 626);
    ctx.lineTo(STAGE_W, 626);
    ctx.lineTo(STAGE_W, STAGE_H);
    ctx.lineTo(0, STAGE_H);
    ctx.closePath();
    ctx.clip();

    ctx.fillStyle = this.textures.wood;
    ctx.fillRect(0, 620, STAGE_W, 290);

    // Perspective horizontal floorboard seams (growing wider toward foreground)
    let py = 628;
    let step = 12;
    let rowIdx = 0;
    while (py < STAGE_H) {
      // Subtle warm tonal shift per plank row
      ctx.fillStyle = rowIdx % 2 === 0 ? 'rgba(255, 205, 148, 0.03)' : 'rgba(22, 10, 5, 0.05)';
      ctx.fillRect(0, py, STAGE_W, step);

      ctx.strokeStyle = 'rgba(28, 14, 8, 0.42)';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(0, py);
      ctx.lineTo(STAGE_W, py);
      ctx.stroke();

      // Staggered plank end joints
      const offset = (rowIdx * 237) % 340;
      for (let jx = offset; jx < STAGE_W; jx += 340) {
        const tilt = (jx - 800) * 0.04;
        ctx.beginPath();
        ctx.moveTo(jx, py);
        ctx.lineTo(jx + tilt, py + step);
        ctx.stroke();
      }
      py += step;
      step *= 1.15;
      rowIdx++;
    }

    // Wall-to-floor ambient occlusion along back baseboard
    const floorAO = ctx.createLinearGradient(0, 626, 0, 668);
    floorAO.addColorStop(0, 'rgba(18, 9, 5, 0.48)');
    floorAO.addColorStop(1, 'rgba(18, 9, 5, 0)');
    ctx.fillStyle = floorAO;
    ctx.fillRect(0, 626, STAGE_W, 42);

    // 2. Hand-Woven Terracotta, Ochre & Cream Kilim Area Rug (in perspective)
    const rugTL = { x: 422, y: 654 };
    const rugTR = { x: 1214, y: 654 };
    const rugBR = { x: 1368, y: 882 };
    const rugBL = { x: 256, y: 882 };

    // Rug shadow edge on wood floor
    ctx.fillStyle = 'rgba(16, 8, 5, 0.36)';
    ctx.beginPath();
    ctx.moveTo(rugTL.x - 4, rugTL.y + 4);
    ctx.lineTo(rugTR.x + 6, rugTR.y + 4);
    ctx.lineTo(rugBR.x + 8, rugBR.y + 7);
    ctx.lineTo(rugBL.x - 6, rugBL.y + 7);
    ctx.closePath();
    ctx.fill();

    // Base woven cream-sand rug body
    const rugGrad = ctx.createLinearGradient(300, 654, 1300, 882);
    rugGrad.addColorStop(0, '#d8bf9b');
    rugGrad.addColorStop(0.5, '#c8a67e');
    rugGrad.addColorStop(1, '#a98560');
    ctx.fillStyle = rugGrad;
    ctx.beginPath();
    ctx.moveTo(rugTL.x, rugTL.y);
    ctx.lineTo(rugTR.x, rugTR.y);
    ctx.lineTo(rugBR.x, rugBR.y);
    ctx.lineTo(rugBL.x, rugBL.y);
    ctx.closePath();
    ctx.fill();

    // Clip decorative geometric kilim motifs inside rug
    ctx.save();
    ctx.clip();

    // Outer terracotta border
    ctx.strokeStyle = '#924231';
    ctx.lineWidth = 22;
    ctx.beginPath();
    ctx.moveTo(rugTL.x + 22, rugTL.y + 12);
    ctx.lineTo(rugTR.x - 22, rugTR.y + 12);
    ctx.lineTo(rugBR.x - 30, rugBR.y - 16);
    ctx.lineTo(rugBL.x + 30, rugBL.y - 16);
    ctx.closePath();
    ctx.stroke();

    // Inner muted indigo & ochre geometric trim
    ctx.strokeStyle = '#364152';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(rugTL.x + 48, rugTL.y + 26);
    ctx.lineTo(rugTR.x - 48, rugTR.y + 26);
    ctx.lineTo(rugBR.x - 62, rugBR.y - 34);
    ctx.lineTo(rugBL.x + 62, rugBL.y - 34);
    ctx.closePath();
    ctx.stroke();

    // Center warm terracotta kilim field
    ctx.fillStyle = '#9f4a36';
    ctx.beginPath();
    ctx.moveTo(rugTL.x + 68, rugTL.y + 36);
    ctx.lineTo(rugTR.x - 68, rugTR.y + 36);
    ctx.lineTo(rugBR.x - 86, rugBR.y - 46);
    ctx.lineTo(rugBL.x + 86, rugBL.y - 46);
    ctx.closePath();
    ctx.fill();

    // Woven diamond medallions along center of rug
    const diamonds = [580, 740, 900, 1060];
    for (let i = 0; i < diamonds.length; i++) {
      const dx = diamonds[i];
      const dy = 762;
      ctx.fillStyle = '#d9b584';
      ctx.beginPath();
      ctx.moveTo(dx, dy - 38);
      ctx.lineTo(dx + 56, dy);
      ctx.lineTo(dx, dy + 42);
      ctx.lineTo(dx - 56, dy);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = '#3d4c49';
      ctx.beginPath();
      ctx.moveTo(dx, dy - 20);
      ctx.lineTo(dx + 28, dy);
      ctx.lineTo(dx, dy + 22);
      ctx.lineTo(dx - 28, dy);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = '#d2934b';
      ctx.beginPath();
      ctx.moveTo(dx, dy - 8);
      ctx.lineTo(dx + 12, dy);
      ctx.lineTo(dx, dy + 9);
      ctx.lineTo(dx - 12, dy);
      ctx.closePath();
      ctx.fill();
    }

    // Subtle woven textile cross-hatch over rug
    ctx.fillStyle = this.textures.knit;
    ctx.globalAlpha = 0.35;
    ctx.fillRect(240, 650, 1140, 240);
    ctx.restore();

    // Cream woven rug fringe along left & right edges
    ctx.strokeStyle = 'rgba(226, 206, 174, 0.72)';
    ctx.lineWidth = 2;
    for (let u = 0.04; u <= 0.96; u += 0.045) {
      const lx = Cozy.lerp(rugTL.x, rugBL.x, u);
      const ly = Cozy.lerp(rugTL.y, rugBL.y, u);
      ctx.beginPath();
      ctx.moveTo(lx, ly);
      ctx.lineTo(lx - 14, ly + 1);
      ctx.stroke();

      const rx = Cozy.lerp(rugTR.x, rugBR.x, u);
      const ry = Cozy.lerp(rugTR.y, rugBR.y, u);
      ctx.beginPath();
      ctx.moveTo(rx, ry);
      ctx.lineTo(rx + 14, ry + 1);
      ctx.stroke();
    }

    ctx.restore();
  };

  // ------------------------------------------------------------------
  // POTTED MONSTERA DELICIOSA NEAR THE WINDOW
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawMonsteraPlant = function (ctx, pal) {
    const px = 274;
    const py = 720;
    const sway = Math.sin(this.time * 0.9 + 0.5) * 4.2;

    // Grounded floor shadow
    ctx.fillStyle = 'rgba(18, 9, 5, 0.42)';
    ctx.beginPath();
    ctx.ellipse(px + 22, py + 12, 64, 17, 0.05, 0, Math.PI * 2);
    ctx.fill();

    // Mid-century wooden plant stand legs
    ctx.strokeStyle = '#5a3a26';
    ctx.lineWidth = 7;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(px - 36, py - 42);
    ctx.lineTo(px - 44, py + 14);
    ctx.moveTo(px + 36, py - 42);
    ctx.lineTo(px + 44, py + 14);
    ctx.moveTo(px, py - 38);
    ctx.lineTo(px, py + 18);
    ctx.stroke();

    // Terracotta ceramic planter pot
    const potGrad = ctx.createLinearGradient(px - 44, py - 95, px + 44, py - 18);
    potGrad.addColorStop(0, '#d88255');
    potGrad.addColorStop(0.45, '#b65f3b');
    potGrad.addColorStop(1, '#6f3620');
    ctx.fillStyle = potGrad;
    ctx.beginPath();
    ctx.moveTo(px - 42, py - 94);
    ctx.lineTo(px + 42, py - 94);
    ctx.lineTo(px + 32, py - 18);
    ctx.lineTo(px - 32, py - 18);
    ctx.closePath();
    ctx.fill();

    // Pot rim & soil
    ctx.fillStyle = '#c46c44';
    ctx.beginPath();
    ctx.roundRect(px - 46, py - 104, 92, 14, 5);
    ctx.fill();
    ctx.fillStyle = '#332016';
    ctx.beginPath();
    ctx.ellipse(px, py - 102, 38, 7, 0, 0, Math.PI * 2);
    ctx.fill();

    // Lush organic heart-shaped lobed Monstera deliciosa leaves with TRUE carved V-fenestrations!
    const leaves = [
      { tx: -76, ty: -206, sc: 0.94, rot: -0.78, tone: '#2d5338', backlit: 0.95 },
      { tx: -26, ty: -264, sc: 1.04, rot: -0.22, tone: '#386643', backlit: 1.0 },
      { tx: 46, ty: -244, sc: 0.98, rot: 0.44, tone: '#2b4d34', backlit: 0.55 },
      { tx: 76, ty: -178, sc: 0.84, rot: 0.88, tone: '#24412c', backlit: 0.38 },
      { tx: -54, ty: -136, sc: 0.82, rot: -1.04, tone: '#335a3c', backlit: 0.82 },
      { tx: 10, ty: -176, sc: 0.94, rot: 0.08, tone: '#3e6e48', backlit: 0.72 },
    ];

    const sunRim = Cozy.mixColor([148, 192, 96], pal.windowLight, 0.56 * pal.windowStrength);

    const drawFenestratedLeaf = (sc, tone, backlit) => {
      // Draw authentic heart-shaped Monstera silhouette with real recessed split notches!
      ctx.beginPath();
      ctx.moveTo(0, 34 * sc); // leaf stem base
      // Left lower lobe -> deep fenestration notch -> mid lobe -> notch -> apex tip
      ctx.bezierCurveTo(-24 * sc, 36 * sc, -42 * sc, 20 * sc, -44 * sc, 4 * sc);
      ctx.lineTo(-20 * sc, 2 * sc); // notch 1 in
      ctx.lineTo(-44 * sc, -4 * sc); // notch 1 out
      ctx.bezierCurveTo(-46 * sc, -20 * sc, -36 * sc, -32 * sc, -28 * sc, -38 * sc);
      ctx.lineTo(-12 * sc, -24 * sc); // notch 2 in
      ctx.lineTo(-22 * sc, -44 * sc); // notch 2 out
      ctx.bezierCurveTo(-12 * sc, -52 * sc, -4 * sc, -56 * sc, 0, -58 * sc); // pointed leaf tip
      // Right mirror side
      ctx.bezierCurveTo(4 * sc, -56 * sc, 12 * sc, -52 * sc, 22 * sc, -44 * sc);
      ctx.lineTo(12 * sc, -24 * sc);
      ctx.lineTo(28 * sc, -38 * sc);
      ctx.bezierCurveTo(36 * sc, -32 * sc, 46 * sc, -20 * sc, 44 * sc, -4 * sc);
      ctx.lineTo(20 * sc, 2 * sc);
      ctx.lineTo(44 * sc, 4 * sc);
      ctx.bezierCurveTo(42 * sc, 20 * sc, 24 * sc, 36 * sc, 0, 34 * sc);
      ctx.closePath();

      const leafGrad = ctx.createLinearGradient(-40 * sc, -45 * sc, 38 * sc, 34 * sc);
      leafGrad.addColorStop(0, tone);
      leafGrad.addColorStop(1, '#1b3321');
      ctx.fillStyle = leafGrad;
      ctx.fill();

      // Warm translucent golden sunlight glow on window-facing upper-left half
      if (pal.windowStrength > 0.22) {
        const lg = ctx.createLinearGradient(-44 * sc, -48 * sc, 22 * sc, 24 * sc);
        lg.addColorStop(0, Cozy.rgb(sunRim, 0.45 * backlit * pal.windowStrength));
        lg.addColorStop(0.55, Cozy.rgb(sunRim, 0));
        ctx.fillStyle = lg;
        ctx.fill();
      }

      // Delicate central midrib & lateral veins
      ctx.strokeStyle = 'rgba(196, 228, 152, 0.34)';
      ctx.lineWidth = 1.6;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(0, 30 * sc);
      ctx.lineTo(0, -50 * sc);
      ctx.moveTo(0, 14 * sc);
      ctx.lineTo(-28 * sc, 12 * sc);
      ctx.moveTo(0, 14 * sc);
      ctx.lineTo(28 * sc, 12 * sc);
      ctx.moveTo(0, -14 * sc);
      ctx.lineTo(-26 * sc, -20 * sc);
      ctx.moveTo(0, -14 * sc);
      ctx.lineTo(26 * sc, -20 * sc);
      ctx.stroke();
    };

    for (let i = 0; i < leaves.length; i++) {
      const lf = leaves[i];
      const lx = px + lf.tx + sway * (0.45 + (i % 3) * 0.22);
      const ly = py + lf.ty + sway * 0.14;

      // Graceful curved stem
      ctx.strokeStyle = '#29482e';
      ctx.lineWidth = 3.8;
      ctx.beginPath();
      ctx.moveTo(px + lf.tx * 0.12, py - 100);
      ctx.quadraticCurveTo(px + lf.tx * 0.56, py + lf.ty * 0.62, lx, ly + 18 * lf.sc);
      ctx.stroke();

      ctx.save();
      ctx.translate(lx, ly);
      ctx.rotate(lf.rot);
      drawFenestratedLeaf(lf.sc, lf.tone, lf.backlit);
      ctx.restore();
    }
  };

  // ------------------------------------------------------------------
  // ARCHED AGED-BRASS FLOOR READING LAMP WITH PLEATED LINEN SHADE
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawFloorLamp = function (ctx, pal) {
    const baseX = 528;
    const baseY = 678;
    const shadeX = 708;
    const shadeY = 326;
    const lampLvl = this.state.lampLevel;

    // Grounded shadow beneath lamp base
    ctx.fillStyle = 'rgba(18, 9, 6, 0.44)';
    ctx.beginPath();
    ctx.ellipse(baseX + 8, baseY + 6, 46, 13, 0, 0, Math.PI * 2);
    ctx.fill();

    // Weighted brushed-brass floor base
    const baseGrad = ctx.createLinearGradient(baseX - 38, baseY - 12, baseX + 38, baseY + 10);
    baseGrad.addColorStop(0, '#c89b54');
    baseGrad.addColorStop(0.5, '#8c6532');
    baseGrad.addColorStop(1, '#4c3419');
    ctx.fillStyle = baseGrad;
    ctx.beginPath();
    ctx.ellipse(baseX, baseY, 40, 12, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#e5be79';
    ctx.beginPath();
    ctx.ellipse(baseX - 8, baseY - 3, 18, 4.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Tall gracefully arched brass stem rising behind armchair
    ctx.strokeStyle = '#3d2814';
    ctx.lineWidth = 10;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(baseX, baseY - 4);
    ctx.lineTo(baseX, 344);
    ctx.bezierCurveTo(baseX, 232, 646, 212, shadeX, 274);
    ctx.stroke();

    const stemGrad = ctx.createLinearGradient(baseX - 6, 240, shadeX, 320);
    stemGrad.addColorStop(0, '#e0b56d');
    stemGrad.addColorStop(0.5, '#a87d40');
    stemGrad.addColorStop(1, '#d9ac64');
    ctx.strokeStyle = stemGrad;
    ctx.lineWidth = 6.5;
    ctx.beginPath();
    ctx.moveTo(baseX, baseY - 5);
    ctx.lineTo(baseX, 344);
    ctx.bezierCurveTo(baseX, 232, 646, 212, shadeX, 274);
    ctx.stroke();

    // Brass socket & swinging delicate pull-chain
    const chainSwing = Math.sin(this.time * 9.5) * this.state.pullChainSwing * 14;
    ctx.strokeStyle = '#c89d54';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(shadeX + 18, shadeY + 34);
    ctx.quadraticCurveTo(shadeX + 18 + chainSwing * 0.5, shadeY + 58, shadeX + 18 + chainSwing, shadeY + 76);
    ctx.stroke();
    ctx.fillStyle = '#e8c17a';
    ctx.beginPath();
    ctx.ellipse(shadeX + 18 + chainSwing, shadeY + 79, 3.2, 5.2, 0, 0, Math.PI * 2);
    ctx.fill();

    // Glowing inner underside of empire shade
    ctx.fillStyle = lampLvl > 0.05
      ? Cozy.rgb(Cozy.mixColor([118, 92, 66], [255, 224, 154], lampLvl))
      : '#6e5642';
    ctx.beginPath();
    ctx.ellipse(shadeX, shadeY + 36, 72, 16, 0, 0, Math.PI * 2);
    ctx.fill();

    // Warm lightbulb heart peeking inside shade
    if (lampLvl > 0.05) {
      const bulbGlow = ctx.createRadialGradient(shadeX, shadeY + 30, 3, shadeX, shadeY + 30, 42);
      bulbGlow.addColorStop(0, `rgba(255, 250, 226, ${0.95 * lampLvl})`);
      bulbGlow.addColorStop(0.5, `rgba(255, 206, 122, ${0.55 * lampLvl})`);
      bulbGlow.addColorStop(1, 'rgba(255, 178, 86, 0)');
      ctx.fillStyle = bulbGlow;
      ctx.beginPath();
      ctx.arc(shadeX, shadeY + 30, 42, 0, Math.PI * 2);
      ctx.fill();
    }

    // Pleated Cream-Linen Empire Lampshade
    const topW = 36;
    const botW = 74;
    const topY = shadeY - 46;
    const botY = shadeY + 36;

    const shadeGrad = ctx.createRadialGradient(shadeX, shadeY + 8, 8, shadeX, shadeY - 4, 86);
    if (lampLvl > 0.01) {
      shadeGrad.addColorStop(0, Cozy.rgb(Cozy.mixColor([212, 190, 160], [255, 232, 172], lampLvl)));
      shadeGrad.addColorStop(0.55, Cozy.rgb(Cozy.mixColor([182, 158, 130], [244, 184, 108], lampLvl)));
      shadeGrad.addColorStop(1, Cozy.rgb(Cozy.mixColor([138, 114, 92], [202, 134, 72], lampLvl)));
    } else {
      shadeGrad.addColorStop(0, '#cbb79c');
      shadeGrad.addColorStop(0.6, '#aa9278');
      shadeGrad.addColorStop(1, '#7e6854');
    }

    ctx.fillStyle = shadeGrad;
    ctx.beginPath();
    ctx.moveTo(shadeX - topW, topY);
    ctx.lineTo(shadeX + topW, topY);
    ctx.lineTo(shadeX + botW, botY);
    ctx.quadraticCurveTo(shadeX, botY + 12, shadeX - botW, botY);
    ctx.closePath();
    ctx.fill();

    // Subtle linen pleats radiating from top ring to bottom edge
    ctx.save();
    ctx.clip();
    const pleats = 14;
    for (let p = 1; p < pleats; p++) {
      const u = p / pleats;
      const tx = Cozy.lerp(shadeX - topW, shadeX + topW, u);
      const bx = Cozy.lerp(shadeX - botW, shadeX + botW, u);
      ctx.strokeStyle = p % 2 === 0 ? 'rgba(110, 62, 26, 0.2)' : 'rgba(255, 246, 222, 0.24)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(tx, topY);
      ctx.lineTo(bx, botY + 12);
      ctx.stroke();
    }
    ctx.restore();

    // Warm fabric trim bands at top & bottom of lampshade
    ctx.strokeStyle = lampLvl > 0.2 ? '#9c6334' : '#6e533e';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(shadeX - topW, topY);
    ctx.lineTo(shadeX + topW, topY);
    ctx.moveTo(shadeX - botW, botY);
    ctx.quadraticCurveTo(shadeX, botY + 12, shadeX + botW, botY);
    ctx.stroke();

    // Brass top finial
    ctx.fillStyle = '#c89b52';
    ctx.beginPath();
    ctx.arc(shadeX, topY - 6, 5.5, 0, Math.PI * 2);
    ctx.fill();
  };

  // ------------------------------------------------------------------
  // HERO PLUSH TUFTED READING ARMCHAIR + THROW PILLOW + KNIT BLANKET
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawArmchairEnsemble = function (ctx, pal) {
    const cx = 776;
    const cy = 594;

    // Rich grounded cast shadow on the kilim rug
    const chairShadow = ctx.createRadialGradient(cx + 16, cy + 126, 20, cx + 16, cy + 126, 178);
    chairShadow.addColorStop(0, 'rgba(18, 8, 5, 0.56)');
    chairShadow.addColorStop(0.7, 'rgba(24, 11, 7, 0.3)');
    chairShadow.addColorStop(1, 'rgba(24, 11, 7, 0)');
    ctx.fillStyle = chairShadow;
    ctx.beginPath();
    ctx.ellipse(cx + 16, cy + 126, 178, 42, 0, 0, Math.PI * 2);
    ctx.fill();

    // Tapered walnut legs with aged brass ferrules
    const drawLeg = (x1, y1, x2, y2) => {
      ctx.strokeStyle = '#3a2216';
      ctx.lineWidth = 11;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
      // Brass foot tip
      ctx.strokeStyle = '#b68944';
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(Cozy.lerp(x1, x2, 0.8), Cozy.lerp(y1, y2, 0.8));
      ctx.lineTo(x2, y2);
      ctx.stroke();
    };
    drawLeg(cx - 104, cy + 68, cx - 118, cy + 128);
    drawLeg(cx + 104, cy + 68, cx + 118, cy + 128);
    drawLeg(cx - 72, cy + 60, cx - 80, cy + 106);
    drawLeg(cx + 72, cy + 60, cx + 80, cy + 106);

    // 1. Wingback High Cushioned Backrest (rich terracotta/cognac velvet)
    ctx.save();
    const backGrad = ctx.createLinearGradient(cx - 120, cy - 170, cx + 130, cy + 25);
    backGrad.addColorStop(0, '#c2633e');
    backGrad.addColorStop(0.35, '#a84d30');
    backGrad.addColorStop(0.75, '#863822');
    backGrad.addColorStop(1, '#5e2416');

    ctx.fillStyle = backGrad;
    ctx.beginPath();
    ctx.moveTo(cx - 118, cy - 12);
    ctx.bezierCurveTo(cx - 144, cy - 84, cx - 134, cy - 156, cx - 84, cy - 170);
    ctx.quadraticCurveTo(cx, cy - 186, cx + 86, cy - 170);
    ctx.bezierCurveTo(cx + 136, cy - 156, cx + 144, cy - 84, cx + 118, cy - 12);
    ctx.closePath();
    ctx.fill();

    // Velvet nap weave texture over backrest
    ctx.save();
    ctx.clip();
    ctx.fillStyle = this.textures.velvet;
    ctx.fillRect(cx - 160, cy - 200, 320, 220);

    // Warm golden rim highlight along left wing & top crest
    ctx.strokeStyle = 'rgba(255, 206, 146, 0.34)';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(cx - 126, cy - 44);
    ctx.bezierCurveTo(cx - 136, cy - 112, cx - 120, cy - 154, cx - 78, cy - 166);
    ctx.quadraticCurveTo(cx - 10, cy - 180, cx + 56, cy - 168);
    ctx.stroke();

    // Inner wing contour shadow for plush depth
    ctx.strokeStyle = 'rgba(54, 18, 10, 0.36)';
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.moveTo(cx - 88, cy - 148);
    ctx.quadraticCurveTo(cx - 98, cy - 75, cx - 84, cy - 14);
    ctx.moveTo(cx + 88, cy - 148);
    ctx.quadraticCurveTo(cx + 98, cy - 75, cx + 84, cy - 14);
    ctx.stroke();

    // Diamond tufting dimples & covered velvet buttons
    const tufts = [
      [-46, -118], [0, -124], [46, -118],
      [-52, -70], [0, -74], [52, -70],
    ];
    for (let i = 0; i < tufts.length; i++) {
      const [tx, ty] = tufts[i];
      // Soft radiating crease lines
      ctx.strokeStyle = 'rgba(66, 22, 12, 0.25)';
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx + tx - 14, cy + ty - 14);
      ctx.lineTo(cx + tx + 14, cy + ty + 14);
      ctx.moveTo(cx + tx + 14, cy + ty - 14);
      ctx.lineTo(cx + tx - 14, cy + ty + 14);
      ctx.stroke();

      // Dimple shade + button
      const dg = ctx.createRadialGradient(cx + tx, cy + ty, 1, cx + tx, cy + ty, 12);
      dg.addColorStop(0, 'rgba(42, 13, 8, 0.65)');
      dg.addColorStop(1, 'rgba(42, 13, 8, 0)');
      ctx.fillStyle = dg;
      ctx.beginPath();
      ctx.arc(cx + tx, cy + ty, 12, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#8d3c24';
      ctx.beginPath();
      ctx.arc(cx + tx, cy + ty, 4.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(255, 206, 152, 0.35)';
      ctx.beginPath();
      ctx.arc(cx + tx - 1.2, cy + ty - 1.2, 1.5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
    ctx.restore();

    // 2. Embroidered Mustard-Ochre Linen Throw Pillow nestled in left corner of seat
    ctx.save();
    ctx.translate(cx - 56, cy - 30);
    ctx.rotate(-0.18);
    const pilGrad = ctx.createLinearGradient(-44, -42, 46, 42);
    pilGrad.addColorStop(0, '#e3b366');
    pilGrad.addColorStop(0.55, '#c58f44');
    pilGrad.addColorStop(1, '#8c5e27');
    ctx.fillStyle = pilGrad;
    ctx.beginPath();
    ctx.moveTo(-36, -34);
    ctx.quadraticCurveTo(0, -40, 38, -32);
    ctx.quadraticCurveTo(44, 0, 36, 36);
    ctx.quadraticCurveTo(0, 42, -38, 34);
    ctx.quadraticCurveTo(-44, 0, -36, -34);
    ctx.closePath();
    ctx.fill();

    // Subtle woven botanical stitch stripe across pillow
    ctx.strokeStyle = 'rgba(255, 240, 212, 0.45)';
    ctx.lineWidth = 2;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(-34, -8);
    ctx.quadraticCurveTo(0, -13, 35, -7);
    ctx.moveTo(-35, 10);
    ctx.quadraticCurveTo(0, 5, 34, 11);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();

    // 3. Plump Seat Cushion
    const seatGrad = ctx.createLinearGradient(cx - 110, cy - 14, cx + 110, cy + 68);
    seatGrad.addColorStop(0, '#c86a42');
    seatGrad.addColorStop(0.5, '#a44b2e');
    seatGrad.addColorStop(1, '#712d1b');
    ctx.fillStyle = seatGrad;
    ctx.beginPath();
    ctx.roundRect(cx - 108, cy - 6, 216, 62, [24, 24, 16, 16]);
    ctx.fill();

    // Cushion seam welt & top sunlit highlight
    ctx.strokeStyle = 'rgba(255, 212, 164, 0.24)';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(cx - 96, cy + 4);
    ctx.quadraticCurveTo(cx, cy - 4, cx + 96, cy + 4);
    ctx.stroke();

    // Front lower apron of armchair
    const apronGrad = ctx.createLinearGradient(cx, cy + 44, cx, cy + 84);
    apronGrad.addColorStop(0, '#7d3420');
    apronGrad.addColorStop(1, '#501e13');
    ctx.fillStyle = apronGrad;
    ctx.beginPath();
    ctx.roundRect(cx - 118, cy + 42, 236, 40, [8, 8, 12, 12]);
    ctx.fill();

    // 4. Plush Rolled Left & Right Armrests
    const drawArmrest = (side) => {
      const ax = cx + side * 124;
      const armGrad = ctx.createLinearGradient(ax - 34, cy - 42, ax + 34, cy + 68);
      armGrad.addColorStop(0, side < 0 ? '#cc6f47' : '#b25435');
      armGrad.addColorStop(0.55, '#964228');
      armGrad.addColorStop(1, '#5c2315');
      ctx.fillStyle = armGrad;
      ctx.beginPath();
      ctx.roundRect(ax - 30, cy - 34, 60, 114, [28, 28, 14, 14]);
      ctx.fill();

      // Velvet texture on arm
      ctx.save();
      ctx.clip();
      ctx.fillStyle = this.textures.velvet;
      ctx.fillRect(ax - 34, cy - 38, 68, 122);
      ctx.restore();

      // Rolled scroll front face highlight
      ctx.fillStyle = side < 0 ? 'rgba(255, 212, 160, 0.16)' : 'rgba(42, 14, 8, 0.22)';
      ctx.beginPath();
      ctx.arc(ax, cy - 6, 22, 0, Math.PI * 2);
      ctx.fill();
    };
    drawArmrest(-1);
    drawArmrest(1);

    // 5. Chunky Cream Cable-Knit Throw Blanket draped softly over right arm & seat edge!
    ctx.save();
    // Soft blanket cast shadow onto armchair
    ctx.fillStyle = 'rgba(46, 18, 10, 0.34)';
    ctx.beginPath();
    ctx.moveTo(cx + 38, cy - 2);
    ctx.quadraticCurveTo(cx + 114, cy - 42, cx + 158, cy - 16);
    ctx.quadraticCurveTo(cx + 168, cy + 46, cx + 152, cy + 106);
    ctx.lineTo(cx + 76, cy + 94);
    ctx.quadraticCurveTo(cx + 74, cy + 36, cx + 38, cy - 2);
    ctx.closePath();
    ctx.fill();

    const knitGrad = ctx.createLinearGradient(cx + 36, cy - 40, cx + 162, cy + 96);
    knitGrad.addColorStop(0, '#f4e6ce');
    knitGrad.addColorStop(0.45, '#e3cfa9');
    knitGrad.addColorStop(0.85, '#c4aa84');
    knitGrad.addColorStop(1, '#9e8462');
    ctx.fillStyle = knitGrad;
    ctx.beginPath();
    ctx.moveTo(cx + 32, cy - 6);
    ctx.bezierCurveTo(cx + 76, cy - 26, cx + 116, cy - 48, cx + 148, cy - 30);
    ctx.bezierCurveTo(cx + 168, cy - 16, cx + 166, cy + 46, cx + 148, cy + 98);
    ctx.quadraticCurveTo(cx + 112, cy + 104, cx + 78, cy + 88);
    ctx.bezierCurveTo(cx + 86, cy + 44, cx + 62, cy + 20, cx + 32, cy - 6);
    ctx.closePath();
    ctx.fill();

    // Clip knit pattern & cozy folded crease shading inside blanket
    ctx.save();
    ctx.clip();
    ctx.fillStyle = this.textures.knit;
    ctx.fillRect(cx + 28, cy - 50, 148, 160);

    // Organic soft draped fabric folds
    ctx.strokeStyle = 'rgba(116, 86, 58, 0.28)';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(cx + 96, cy - 30);
    ctx.quadraticCurveTo(cx + 114, cy + 28, cx + 102, cy + 96);
    ctx.moveTo(cx + 128, cy - 24);
    ctx.quadraticCurveTo(cx + 144, cy + 32, cx + 132, cy + 98);
    ctx.stroke();
    ctx.restore();

    // Soft blanket tassels dangling along bottom edge
    ctx.strokeStyle = '#dac39e';
    ctx.lineWidth = 2.4;
    ctx.lineCap = 'round';
    for (let t = 0; t < 7; t++) {
      const tx = cx + 84 + t * 10;
      const ty = cy + 91 + Math.sin(t * 0.7) * 5;
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(tx + (t - 3) * 0.8, ty + 14);
      ctx.stroke();
    }
    ctx.restore();
  };

  // ------------------------------------------------------------------
  // ROUND WALNUT SIDE TABLE + OPEN BOOK + STEAMING MUG + CANDLE + GLASSES
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawSideTableAndProps = function (ctx, pal, flicker) {
    const tx = 1042;
    const topY = 582;

    // Grounded shadow on rug
    ctx.fillStyle = 'rgba(18, 8, 5, 0.44)';
    ctx.beginPath();
    ctx.ellipse(tx + 10, 728, 92, 22, 0, 0, Math.PI * 2);
    ctx.fill();

    // Mid-century splayed walnut table legs & lower stretcher shelf
    ctx.strokeStyle = '#3b2316';
    ctx.lineWidth = 9;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(tx - 64, topY + 12);
    ctx.lineTo(tx - 78, 728);
    ctx.moveTo(tx + 64, topY + 12);
    ctx.lineTo(tx + 78, 728);
    ctx.moveTo(tx - 10, topY + 14);
    ctx.lineTo(tx - 16, 712);
    ctx.stroke();

    // Subtle brass highlights on legs
    ctx.strokeStyle = '#6c442c';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(tx - 66, topY + 14);
    ctx.lineTo(tx - 78, 716);
    ctx.moveTo(tx + 62, topY + 14);
    ctx.lineTo(tx + 74, 716);
    ctx.stroke();

    // Lower circular shelf holding a vintage notebook
    ctx.fillStyle = '#472b1c';
    ctx.beginPath();
    ctx.ellipse(tx, 668, 64, 15, 0, 0, Math.PI * 2);
    ctx.fill();

    // Tabletop thick beveled rim
    ctx.fillStyle = '#3e2518';
    ctx.beginPath();
    ctx.ellipse(tx, topY + 9, 108, 31, 0, 0, Math.PI * 2);
    ctx.fill();

    // Warm polished walnut tabletop surface
    const topGrad = ctx.createRadialGradient(tx - 24, topY - 6, 12, tx, topY, 114);
    topGrad.addColorStop(0, '#8d5b3b');
    topGrad.addColorStop(0.6, '#694028');
    topGrad.addColorStop(1, '#46291a');
    ctx.fillStyle = topGrad;
    ctx.beginPath();
    ctx.ellipse(tx, topY, 108, 30, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.beginPath();
    ctx.ellipse(tx, topY, 106, 28, 0, 0, Math.PI * 2);
    ctx.clip();
    ctx.fillStyle = this.textures.wood;
    ctx.fillRect(tx - 110, topY - 32, 220, 64);
    // Warm reflected candle & lamp sheen on tabletop
    if (this.state.candleLevel > 0.05) {
      const refl = ctx.createRadialGradient(tx + 18, topY - 4, 2, tx + 18, topY - 4, 62);
      refl.addColorStop(0, `rgba(255, 204, 118, ${0.32 * this.state.candleLevel * flicker})`);
      refl.addColorStop(1, 'rgba(255, 178, 86, 0)');
      ctx.fillStyle = refl;
      ctx.fillRect(tx - 80, topY - 32, 180, 64);
    }
    ctx.restore();

    // ---------------------------------------------------------
    // PROP 1: OPEN HARDCOVER BOOK WITH INTERACTIVE PAGE FLIP
    // ---------------------------------------------------------
    const bx = tx - 44;
    const by = topY - 2;
    ctx.save();
    ctx.translate(bx, by);
    ctx.rotate(-0.08);

    // Book shadow
    ctx.fillStyle = 'rgba(22, 10, 6, 0.42)';
    ctx.beginPath();
    ctx.ellipse(3, 12, 48, 16, 0, 0, Math.PI * 2);
    ctx.fill();

    // Burgundy leather hardcover peeking beneath pages
    ctx.fillStyle = '#6c2924';
    ctx.beginPath();
    ctx.moveTo(-48, 4);
    ctx.lineTo(-42, -16);
    ctx.lineTo(44, -14);
    ctx.lineTo(48, 8);
    ctx.lineTo(0, 14);
    ctx.closePath();
    ctx.fill();

    // Left curved cream page block
    ctx.fillStyle = '#f5e8ce';
    ctx.beginPath();
    ctx.moveTo(-44, 2);
    ctx.quadraticCurveTo(-24, -4, -1, 5);
    ctx.lineTo(0, -14);
    ctx.quadraticCurveTo(-22, -23, -39, -15);
    ctx.closePath();
    ctx.fill();

    // Right curved cream page block
    ctx.fillStyle = '#ecdabc';
    ctx.beginPath();
    ctx.moveTo(1, 5);
    ctx.quadraticCurveTo(24, -4, 44, 3);
    ctx.lineTo(39, -14);
    ctx.quadraticCurveTo(22, -22, 0, -14);
    ctx.closePath();
    ctx.fill();

    // Center gutter shadow
    ctx.strokeStyle = 'rgba(92, 62, 42, 0.42)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, -14);
    ctx.lineTo(0, 6);
    ctx.stroke();

    // Delicate serif text lines on open pages
    ctx.strokeStyle = 'rgba(84, 62, 48, 0.36)';
    ctx.lineWidth = 1;
    for (let row = 0; row < 4; row++) {
      const ly = -11 + row * 3.8;
      ctx.beginPath();
      ctx.moveTo(-34, ly + 1);
      ctx.lineTo(-7, ly);
      ctx.moveTo(7, ly);
      ctx.lineTo(34, ly + 1);
      ctx.stroke();
    }

    // Burgundy silk ribbon bookmark hanging softly off front edge
    ctx.strokeStyle = '#992d2c';
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.moveTo(-1, 4);
    ctx.quadraticCurveTo(2, 16, -3, 24);
    ctx.stroke();

    // Animated Turning Page when clicked!
    if (this.state.pageFlipProgress > 0) {
      const p = this.state.pageFlipProgress;
      const ease = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      const angle = ease * Math.PI;
      const tipX = Math.cos(angle) * 41;
      const liftY = -Math.sin(angle) * 26;

      ctx.fillStyle = `rgba(252, 242, 218, ${0.95 - Math.abs(ease - 0.5) * 0.15})`;
      ctx.strokeStyle = 'rgba(130, 96, 66, 0.35)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, 5);
      ctx.quadraticCurveTo(tipX * 0.5, liftY * 0.65, tipX, liftY + 2);
      ctx.lineTo(tipX * 0.9, liftY - 15);
      ctx.quadraticCurveTo(tipX * 0.45, liftY * 0.65 - 15, 0, -14);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();

    // ---------------------------------------------------------
    // PROP 2: FOLDED BRASS READING GLASSES NEAR BOOK
    // ---------------------------------------------------------
    ctx.save();
    ctx.translate(tx - 78, topY + 12);
    ctx.rotate(0.24);
    ctx.strokeStyle = '#c99c55';
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.arc(-9, 0, 7.5, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(9, 0, 7.5, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-1.5, -1);
    ctx.quadraticCurveTo(0, -3.5, 1.5, -1);
    ctx.moveTo(-16.5, -2);
    ctx.lineTo(-26, -7);
    ctx.moveTo(16.5, -2);
    ctx.lineTo(26, -6);
    ctx.stroke();
    // Subtle warm lens glint
    ctx.fillStyle = 'rgba(255, 236, 198, 0.24)';
    ctx.beginPath();
    ctx.arc(-9, 0, 6.2, 0, Math.PI * 2);
    ctx.arc(9, 0, 6.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // ---------------------------------------------------------
    // PROP 3: GLOWING BEESWAX PILLAR CANDLE IN BRASS SAUCER
    // ---------------------------------------------------------
    const cx = tx + 22;
    const cy = topY - 14;
    const cLvl = this.state.candleLevel;

    // Brass saucer
    ctx.fillStyle = '#331d12';
    ctx.beginPath();
    ctx.ellipse(cx + 2, cy + 5, 22, 7.5, 0, 0, Math.PI * 2);
    ctx.fill();
    const saucerGrad = ctx.createLinearGradient(cx - 20, cy, cx + 20, cy + 4);
    saucerGrad.addColorStop(0, '#deb46e');
    saucerGrad.addColorStop(0.5, '#9d7138');
    saucerGrad.addColorStop(1, '#593c1c');
    ctx.fillStyle = saucerGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy + 2, 20, 6.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Beeswax pillar candle with warm subsurface top glow
    const waxGrad = ctx.createLinearGradient(cx - 12, cy - 36, cx + 12, cy + 2);
    waxGrad.addColorStop(0, cLvl > 0.1 ? '#ffdfa0' : '#eadbc2');
    waxGrad.addColorStop(0.32, cLvl > 0.1 ? '#f2c179' : '#d6c2a3');
    waxGrad.addColorStop(1, '#a98d6c');
    ctx.fillStyle = waxGrad;
    ctx.beginPath();
    ctx.roundRect(cx - 11, cy - 36, 22, 38, [4, 4, 3, 3]);
    ctx.fill();

    // Slightly melted wax top dish & tiny drip
    ctx.fillStyle = cLvl > 0.1 ? '#ffefc4' : '#ded0b6';
    ctx.beginPath();
    ctx.ellipse(cx, cy - 35, 11, 3.6, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#ead8b8';
    ctx.beginPath();
    ctx.ellipse(cx + 7, cy - 26, 2.2, 6, 0, 0, Math.PI * 2);
    ctx.fill();

    // Wick
    ctx.strokeStyle = '#2d1c14';
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(cx, cy - 35);
    ctx.lineTo(cx, cy - 42);
    ctx.stroke();

    // Breathing Teardrop Candle Flame
    if (cLvl > 0.02) {
      const swayX = Math.sin(this.time * 6.2) * 1.4 + Math.sin(this.time * 11.4) * 0.6;
      const fh = (17 + (flicker - 1) * 28) * cLvl;
      const fw = 6.5 * cLvl;

      // Soft immediate flame halo
      const halo = ctx.createRadialGradient(cx + swayX * 0.5, cy - 48, 2, cx, cy - 48, 38 * cLvl);
      halo.addColorStop(0, `rgba(255, 222, 134, ${0.72 * cLvl})`);
      halo.addColorStop(0.5, `rgba(255, 152, 58, ${0.26 * cLvl})`);
      halo.addColorStop(1, 'rgba(255, 130, 40, 0)');
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(cx, cy - 48, 38 * cLvl, 0, Math.PI * 2);
      ctx.fill();

      // Outer amber teardrop
      ctx.fillStyle = '#ff9d3b';
      ctx.beginPath();
      ctx.moveTo(cx, cy - 41);
      ctx.quadraticCurveTo(cx - fw, cy - 46, cx + swayX, cy - 41 - fh);
      ctx.quadraticCurveTo(cx + fw, cy - 46, cx, cy - 41);
      ctx.fill();

      // Bright cream-gold heart
      ctx.fillStyle = '#fff5cf';
      ctx.beginPath();
      ctx.moveTo(cx, cy - 42);
      ctx.quadraticCurveTo(cx - fw * 0.48, cy - 46, cx + swayX * 0.6, cy - 42 - fh * 0.64);
      ctx.quadraticCurveTo(cx + fw * 0.48, cy - 46, cx, cy - 42);
      ctx.fill();
    }

    // Delicate curling smoke ribbon right after snuffing out candle
    if (this.state.candleSmoke > 0.01) {
      ctx.save();
      ctx.strokeStyle = `rgba(218, 212, 206, ${this.state.candleSmoke * 0.45})`;
      ctx.lineWidth = 2.4;
      ctx.lineCap = 'round';
      ctx.beginPath();
      const rise = (1 - this.state.candleSmoke) * 48;
      ctx.moveTo(cx, cy - 42);
      ctx.bezierCurveTo(
        cx - 8,
        cy - 54 - rise * 0.4,
        cx + 10,
        cy - 68 - rise * 0.7,
        cx + 3 + Math.sin(this.time * 3) * 6,
        cy - 84 - rise
      );
      ctx.stroke();
      ctx.restore();
    }

    // ---------------------------------------------------------
    // PROP 4: SPECKLED CERAMIC MUG OF HOT TEA + CURLING STEAM
    // ---------------------------------------------------------
    const mx = tx + 68;
    const my = topY + 2;

    // Small wooden coaster
    ctx.fillStyle = '#3f2416';
    ctx.beginPath();
    ctx.ellipse(mx, my + 4, 24, 7.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Ceramic handle
    ctx.strokeStyle = '#d7be9c';
    ctx.lineWidth = 4.5;
    ctx.beginPath();
    ctx.arc(mx + 16, my - 14, 9.5, -Math.PI * 0.45, Math.PI * 0.45);
    ctx.stroke();

    // Handmade two-tone stoneware mug body
    const mugGrad = ctx.createLinearGradient(mx - 17, my - 30, mx + 17, my + 2);
    mugGrad.addColorStop(0, '#f3e5cc');
    mugGrad.addColorStop(0.55, '#d9bfa0');
    mugGrad.addColorStop(1, '#9c7d60');
    ctx.fillStyle = mugGrad;
    ctx.beginPath();
    ctx.roundRect(mx - 17, my - 30, 34, 33, [3, 3, 9, 9]);
    ctx.fill();

    // Raw terracotta bottom clay band
    ctx.fillStyle = '#a86342';
    ctx.beginPath();
    ctx.roundRect(mx - 17, my - 7, 34, 10, [0, 0, 9, 9]);
    ctx.fill();

    // Mug top rim & dark amber tea
    ctx.fillStyle = '#f2e4cc';
    ctx.beginPath();
    ctx.ellipse(mx, my - 29, 17, 5.2, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#6c3419';
    ctx.beginPath();
    ctx.ellipse(mx, my - 29, 13.5, 3.6, 0, 0, Math.PI * 2);
    ctx.fill();
    // Warm tea surface glint
    ctx.fillStyle = 'rgba(255, 214, 144, 0.42)';
    ctx.beginPath();
    ctx.ellipse(mx - 4, my - 29.5, 5, 1.3, 0, 0, Math.PI * 2);
    ctx.fill();

    // Multi-layered delicate curling steam wisps rising into lamplight
    const boost = 1 + this.state.steamBoost * 0.85;
    ctx.save();
    ctx.lineCap = 'round';
    for (let s = 0; s < 3; s++) {
      const phase = (this.time * (0.38 + s * 0.08) + s * 0.34) % 1;
      const alpha = Math.sin(phase * Math.PI) * 0.44 * boost;
      const sy0 = my - 34 - phase * 16;
      const sy1 = sy0 - (54 + s * 16) * boost;
      const sxBase = mx + (s - 1) * 5;
      const w1 = Math.sin(this.time * 1.7 + s * 2.1) * 10;
      const w2 = Math.cos(this.time * 1.35 + s * 1.7) * 13;

      ctx.strokeStyle = `rgba(255, 242, 220, ${alpha})`;
      ctx.lineWidth = (4.2 - phase * 1.6) * (0.9 + s * 0.1);
      ctx.beginPath();
      ctx.moveTo(sxBase, sy0);
      ctx.bezierCurveTo(
        sxBase + w1,
        Cozy.lerp(sy0, sy1, 0.38),
        sxBase - w2,
        Cozy.lerp(sy0, sy1, 0.72),
        sxBase + w1 * 0.6,
        sy1
      );
      ctx.stroke();
    }
    ctx.restore();
  };

  // ------------------------------------------------------------------
  // TUFTED LINEN OTTOMAN & SLEEPING GINGER TABBY CAT
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawOttomanAndCat = function (ctx, pal) {
    const ox = 568;
    const oy = 746;

    // Grounded shadow on kilim rug
    ctx.fillStyle = 'rgba(16, 8, 5, 0.46)';
    ctx.beginPath();
    ctx.ellipse(ox + 10, oy + 46, 114, 26, 0, 0, Math.PI * 2);
    ctx.fill();

    // Short tapered walnut ottoman legs
    ctx.strokeStyle = '#3b2316';
    ctx.lineWidth = 9;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(ox - 76, oy + 8);
    ctx.lineTo(ox - 84, oy + 44);
    ctx.moveTo(ox + 76, oy + 8);
    ctx.lineTo(ox + 84, oy + 44);
    ctx.moveTo(ox - 46, oy + 12);
    ctx.lineTo(ox - 50, oy + 36);
    ctx.moveTo(ox + 46, oy + 12);
    ctx.lineTo(ox + 50, oy + 36);
    ctx.stroke();

    // Plush olive-sage woven ottoman cushion with tufted buttons
    const ottoGrad = ctx.createLinearGradient(ox - 102, oy - 36, ox + 102, oy + 24);
    ottoGrad.addColorStop(0, '#8d8c68');
    ottoGrad.addColorStop(0.5, '#6d6d4e');
    ottoGrad.addColorStop(1, '#484833');
    ctx.fillStyle = ottoGrad;
    ctx.beginPath();
    ctx.roundRect(ox - 98, oy - 34, 196, 54, [24, 24, 14, 14]);
    ctx.fill();

    // Subtle fabric texture & welt seam on ottoman
    ctx.save();
    ctx.clip();
    ctx.fillStyle = this.textures.velvet;
    ctx.fillRect(ox - 100, oy - 36, 200, 58);
    ctx.restore();

    ctx.strokeStyle = 'rgba(38, 36, 22, 0.45)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(ox - 96, oy - 2);
    ctx.quadraticCurveTo(ox, oy + 4, ox + 96, oy - 2);
    ctx.stroke();

    // Ottoman front buttons
    for (let bi = -1; bi <= 1; bi++) {
      ctx.fillStyle = '#4e4e36';
      ctx.beginPath();
      ctx.arc(ox + bi * 52, oy - 12, 3.2, 0, Math.PI * 2);
      ctx.fill();
    }

    // Sunlit top edge highlight on ottoman
    ctx.strokeStyle = 'rgba(255, 224, 174, 0.28)';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(ox - 80, oy - 28);
    ctx.quadraticCurveTo(ox, oy - 34, ox + 80, oy - 28);
    ctx.stroke();

    // ---------------------------------------------------------
    // CURLED-UP SLEEPING GINGER / MARMALADE CAT (BREATHING!)
    // ---------------------------------------------------------
    const cx = ox + 4;
    const cy = oy - 34;
    const breath = Math.sin(this.time * 1.65) * 2.2;
    const purrVib = this.state.catPurr > 0 ? Math.sin(this.time * 32) * this.state.catPurr * 1.1 : 0;

    ctx.save();
    ctx.translate(cx + purrVib, cy);

    // Cat shadow on ottoman
    ctx.fillStyle = 'rgba(24, 16, 10, 0.36)';
    ctx.beginPath();
    ctx.ellipse(2, 6, 62, 16, 0, 0, Math.PI * 2);
    ctx.fill();

    // Curled sleeping body (expands gently with breath)
    const furGrad = ctx.createLinearGradient(-56, -42, 54, 12);
    furGrad.addColorStop(0, '#e89b54');
    furGrad.addColorStop(0.5, '#cf7938');
    furGrad.addColorStop(1, '#984e22');
    ctx.fillStyle = furGrad;
    ctx.beginPath();
    ctx.ellipse(4, -13 - breath * 0.45, 56, 26 + breath * 0.7, -0.05, 0, Math.PI * 2);
    ctx.fill();

    // Soft cinnamon tabby stripes across sleeping back
    ctx.strokeStyle = 'rgba(116, 48, 18, 0.45)';
    ctx.lineWidth = 4.2;
    ctx.lineCap = 'round';
    for (let s = -1; s <= 2; s++) {
      ctx.beginPath();
      ctx.moveTo(-6 + s * 16, -34 - breath * 0.8);
      ctx.quadraticCurveTo(-2 + s * 16, -18, 4 + s * 15, -4);
      ctx.stroke();
    }

    // Fluffy curled tail wrapped gently around front
    const tailWag = Math.sin(this.time * 1.2) * 2.5 + this.state.catPurr * Math.sin(this.time * 6) * 5;
    ctx.strokeStyle = '#cf7838';
    ctx.lineWidth = 11.5;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(52, -4);
    ctx.bezierCurveTo(64, 12, 22, 16, -12, 10 + tailWag * 0.25);
    ctx.stroke();
    // Cream tail tip
    ctx.strokeStyle = '#f2d9b6';
    ctx.lineWidth = 8.5;
    ctx.beginPath();
    ctx.moveTo(-6, 11 + tailWag * 0.2);
    ctx.lineTo(-16, 9 + tailWag * 0.35);
    ctx.stroke();

    // Tucked cream front paw under chin
    ctx.fillStyle = '#f3dcc0';
    ctx.beginPath();
    ctx.ellipse(-36, 4, 12, 6.5, 0.15, 0, Math.PI * 2);
    ctx.fill();

    // Resting round head (left side)
    const headGrad = ctx.createRadialGradient(-38, -22, 3, -34, -14, 26);
    headGrad.addColorStop(0, '#f0a65f');
    headGrad.addColorStop(0.65, '#d47d3b');
    headGrad.addColorStop(1, '#9d5124');
    ctx.fillStyle = headGrad;
    ctx.beginPath();
    ctx.ellipse(-34, -12, 23, 19, -0.1, 0, Math.PI * 2);
    ctx.fill();

    // Triangular ears (with occasional cute twitch!)
    const twitch = Math.sin(this.state.catEarTwitch * Math.PI * 2) * 0.26;
    const drawEar = (ex, ey, rot, extraRot) => {
      ctx.save();
      ctx.translate(ex, ey);
      ctx.rotate(rot + extraRot);
      ctx.fillStyle = '#cf7838';
      ctx.beginPath();
      ctx.moveTo(-8, 4);
      ctx.lineTo(0, -14);
      ctx.lineTo(8, 4);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = '#e7a994';
      ctx.beginPath();
      ctx.moveTo(-4, 2);
      ctx.lineTo(0, -8);
      ctx.lineTo(4, 2);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    };
    drawEar(-46, -27, -0.35, twitch);
    drawEar(-24, -29, 0.28, 0);

    // Cream cheek muzzle & peaceful closed sleeping crescent eyes
    ctx.fillStyle = '#f3ddc2';
    ctx.beginPath();
    ctx.ellipse(-40, -6, 11, 7.5, 0, 0, Math.PI * 2);
    ctx.fill();

    // Tiny pink nose
    ctx.fillStyle = '#d48278';
    ctx.beginPath();
    ctx.arc(-43, -7.5, 2.3, 0, Math.PI * 2);
    ctx.fill();

    // Peaceful curved closed eyes
    ctx.strokeStyle = '#532713';
    ctx.lineWidth = 1.6;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.arc(-46, -12, 3.6, 0.2, Math.PI - 0.2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(-33, -12, 3.6, 0.2, Math.PI - 0.2);
    ctx.stroke();

    // Delicate whiskers
    ctx.strokeStyle = 'rgba(255, 242, 224, 0.62)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(-50, -7);
    ctx.lineTo(-64, -9);
    ctx.moveTo(-50, -5);
    ctx.lineTo(-63, -4);
    ctx.stroke();

    // Warm golden rim catchlight on cat's fur facing window
    if (pal.windowStrength > 0.2) {
      ctx.strokeStyle = Cozy.rgb(pal.windowLight, 0.34 * pal.windowStrength);
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(-34, -13, 21, Math.PI * 0.9, Math.PI * 1.48);
      ctx.stroke();
    }

    // Gentle floating warm purr indicator when petted!
    if (this.state.catPurr > 0.05) {
      const p = 1 - this.state.catPurr;
      ctx.save();
      ctx.globalAlpha = Math.sin(p * Math.PI) * 0.85;
      ctx.fillStyle = '#ffd699';
      ctx.font = 'italic 16px "Iowan Old Style", Georgia, serif';
      ctx.fillText('purr…', -56 - p * 8, -44 - p * 26);
      ctx.restore();
    }

    ctx.restore();
  };

  // ------------------------------------------------------------------
  // COZY FOREGROUND ACCENTS (TBR BOOK STACK & BLANKET BASKET)
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawForegroundAccents = function (ctx, pal) {
    // 1. Charming TBR floor stack of 3 hardcover books beside the side table
    const sx = 1172;
    const sy = 724;
    ctx.fillStyle = 'rgba(18, 9, 5, 0.38)';
    ctx.beginPath();
    ctx.ellipse(sx + 4, sy + 7, 56, 14, 0, 0, Math.PI * 2);
    ctx.fill();

    const floorBooks = [
      { w: 88, h: 17, dx: 0, dy: -14, color: '#3b4e5a', pages: '#e7d7ba' },
      { w: 78, h: 15, dx: 4, dy: -29, color: '#8f4432', pages: '#efe1c6' },
      { w: 70, h: 13, dx: -3, dy: -42, color: '#4d654f', pages: '#e4d4b7' },
    ];
    for (let i = 0; i < floorBooks.length; i++) {
      const fb = floorBooks[i];
      ctx.fillStyle = fb.color;
      ctx.beginPath();
      ctx.roundRect(sx - fb.w / 2 + fb.dx, sy + fb.dy, fb.w, fb.h, 3);
      ctx.fill();
      ctx.fillStyle = fb.pages;
      ctx.fillRect(sx - fb.w / 2 + fb.dx + 4, sy + fb.dy + 3, fb.w - 8, fb.h - 6);
      ctx.fillStyle = 'rgba(255, 224, 178, 0.16)';
      ctx.fillRect(sx - fb.w / 2 + fb.dx, sy + fb.dy, fb.w, 3);
    }

    // 2. Woven seagrass floor basket with rolled sage & cream throw blankets near bookcase
    const bx = 1344;
    const by = 682;
    ctx.fillStyle = 'rgba(16, 8, 5, 0.42)';
    ctx.beginPath();
    ctx.ellipse(bx + 8, by + 44, 66, 17, 0, 0, Math.PI * 2);
    ctx.fill();

    // Folded cozy blankets peeking organically out of seagrass basket
    ctx.fillStyle = '#536857';
    ctx.beginPath();
    ctx.moveTo(bx - 42, by - 26);
    ctx.bezierCurveTo(bx - 46, by - 54, bx - 10, by - 64, bx + 6, by - 46);
    ctx.lineTo(bx + 12, by - 24);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = 'rgba(220, 232, 214, 0.2)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(bx - 30, by - 44);
    ctx.quadraticCurveTo(bx - 16, by - 52, bx - 2, by - 42);
    ctx.stroke();

    // Draped cream knit throw lip hanging gently over basket rim
    ctx.fillStyle = '#e5d4b6';
    ctx.beginPath();
    ctx.moveTo(bx - 4, by - 46);
    ctx.bezierCurveTo(bx + 14, by - 62, bx + 48, by - 52, bx + 50, by - 26);
    ctx.bezierCurveTo(bx + 54, by - 12, bx + 44, by + 8, bx + 26, by + 6);
    ctx.bezierCurveTo(bx + 16, by + 4, bx + 12, by - 16, bx - 4, by - 26);
    ctx.closePath();
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.fillStyle = this.textures.knit;
    ctx.fillRect(bx - 10, by - 64, 68, 76);
    ctx.restore();

    // Woven seagrass basket body
    const baskGrad = ctx.createLinearGradient(bx - 54, by - 32, bx + 54, by + 40);
    baskGrad.addColorStop(0, '#c69e6a');
    baskGrad.addColorStop(0.55, '#9d7546');
    baskGrad.addColorStop(1, '#684a2b');
    ctx.fillStyle = baskGrad;
    ctx.beginPath();
    ctx.moveTo(bx - 56, by - 28);
    ctx.lineTo(bx + 56, by - 28);
    ctx.lineTo(bx + 44, by + 40);
    ctx.quadraticCurveTo(bx, by + 48, bx - 44, by + 40);
    ctx.closePath();
    ctx.fill();

    // Horizontal braided seagrass ribs
    ctx.strokeStyle = 'rgba(54, 34, 18, 0.38)';
    ctx.lineWidth = 2;
    for (let r = -18; r <= 32; r += 10) {
      ctx.beginPath();
      ctx.moveTo(bx - 50 + r * 0.14, by + r);
      ctx.quadraticCurveTo(bx, by + r + 5, bx + 50 - r * 0.14, by + r);
      ctx.stroke();
    }
  };

  // ------------------------------------------------------------------
  // LAYER 4: DIAGONAL WINDOW LIGHT PATCHES, OFFSCREEN LIGHTMAP,
  // VOLUMETRIC SUNBEAMS, ADDITIVE WARM BLOOMS & SUNLIT DUST MOTES
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawWindowLightPatches = function (ctx, pal) {
    if (pal.beamAlpha < 0.02) return;

    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    // 1. Softly feathered warm sunset light falling obliquely onto the back wall & left bookcase stiles
    const wallWash = ctx.createRadialGradient(640, 320, 40, 685, 345, 290);
    wallWash.addColorStop(0, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.56));
    wallWash.addColorStop(0.55, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.24));
    wallWash.addColorStop(1, Cozy.rgb(pal.beamColor, 0));
    ctx.fillStyle = wallWash;
    ctx.fillRect(485, 110, 440, 490);

    // Subtle soft windowpane mullion rhythm inside wall light (feathered, never harsh boxes!)
    const drawSoftPane = (px, py, rx, ry) => {
      const g = ctx.createRadialGradient(px, py, 6, px, py, Math.max(rx, ry));
      g.addColorStop(0, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.34));
      g.addColorStop(0.65, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.14));
      g.addColorStop(1, Cozy.rgb(pal.beamColor, 0));
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.ellipse(px, py, rx, ry, 0.22, 0, Math.PI * 2);
      ctx.fill();
    };
    drawSoftPane(602, 246, 86, 62);
    drawSoftPane(762, 286, 84, 60);
    drawSoftPane(604, 396, 88, 64);
    drawSoftPane(766, 434, 86, 60);

    // 2. Silky feathered evening sunlight pouring across the floor, monstera shadow, rug & cat!
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(0, leftWallY(0, 626));
    ctx.lineTo(CORNER_X, 626);
    ctx.lineTo(STAGE_W, 626);
    ctx.lineTo(STAGE_W, STAGE_H);
    ctx.lineTo(0, STAGE_H);
    ctx.closePath();
    ctx.clip();

    const floorBeam = ctx.createRadialGradient(340, 745, 45, 515, 768, 490);
    floorBeam.addColorStop(0, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.64));
    floorBeam.addColorStop(0.42, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.34));
    floorBeam.addColorStop(0.78, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.1));
    floorBeam.addColorStop(1, Cozy.rgb(pal.beamColor, 0));
    ctx.fillStyle = floorBeam;
    ctx.beginPath();
    ctx.ellipse(495, 762, 480, 148, 0.16, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    ctx.restore();
  };

  ReadingCornerScene.prototype.applyEveningLightmap = function (ctx, pal, flicker) {
    const lctx = this.lctx;
    const lw = this.lightCanvas.width;
    const lh = this.lightCanvas.height;
    const sx = lw / STAGE_W;
    const sy = lh / STAGE_H;

    // 1. Fill offscreen lightmap with room ambient evening shadow tint
    lctx.globalCompositeOperation = 'source-over';
    lctx.fillStyle = Cozy.rgb(pal.ambientLight);
    lctx.fillRect(0, 0, lw, lh);

    // Switch to additive light accumulation on the lightmap
    lctx.globalCompositeOperation = 'lighter';

    // 2. Window evening light spill across left side & center of room
    const winGrad = lctx.createRadialGradient(
      260 * sx, 340 * sy, 30 * sx,
      480 * sx, 460 * sy, 760 * sx
    );
    winGrad.addColorStop(0, Cozy.rgb(pal.windowLight, pal.windowStrength * 0.92));
    winGrad.addColorStop(0.45, Cozy.rgb(pal.windowLight, pal.windowStrength * 0.42));
    winGrad.addColorStop(1, 'rgba(0,0,0,0)');
    lctx.fillStyle = winGrad;
    lctx.fillRect(0, 0, lw, lh);

    // 3. Arched Brass Floor Reading Lamp — lush warm honey light cone & upward bounce!
    const lampLvl = this.state.lampLevel;
    if (lampLvl > 0.01) {
      // Downward warm reading cone illuminating chair, blanket, side table & rug
      const coneGrad = lctx.createRadialGradient(
        720 * sx, 420 * sy, 24 * sx,
        785 * sx, 600 * sy, 460 * sx
      );
      coneGrad.addColorStop(0, `rgba(255, 224, 152, ${0.98 * lampLvl})`);
      coneGrad.addColorStop(0.38, `rgba(255, 186, 102, ${0.72 * lampLvl})`);
      coneGrad.addColorStop(0.75, `rgba(218, 128, 64, ${0.28 * lampLvl})`);
      coneGrad.addColorStop(1, 'rgba(0,0,0,0)');
      lctx.fillStyle = coneGrad;
      lctx.fillRect(0, 0, lw, lh);

      // Soft warm upward spill from open top of pleated shade onto wall & bookshelf
      const upGrad = lctx.createRadialGradient(
        708 * sx, 265 * sy, 12 * sx,
        735 * sx, 265 * sy, 290 * sx
      );
      upGrad.addColorStop(0, `rgba(255, 206, 132, ${0.55 * lampLvl})`);
      upGrad.addColorStop(1, 'rgba(0,0,0,0)');
      lctx.fillStyle = upGrad;
      lctx.fillRect(0, 0, lw, lh);

      // Gentle warm downward glow from the brass bookcase picture light over the right shelf bay
      const shelfLampGrad = lctx.createRadialGradient(
        1298 * sx, 165 * sy, 18 * sx,
        1298 * sx, 340 * sy, 310 * sx
      );
      shelfLampGrad.addColorStop(0, `rgba(255, 212, 136, ${0.72 * lampLvl})`);
      shelfLampGrad.addColorStop(0.48, `rgba(232, 158, 84, ${0.38 * lampLvl})`);
      shelfLampGrad.addColorStop(1, 'rgba(0,0,0,0)');
      lctx.fillStyle = shelfLampGrad;
      lctx.fillRect(0, 0, lw, lh);
    }

    // 4. Flickering Beeswax Candle warm amber sanctuary on side table & nearby books
    const cLvl = this.state.candleLevel;
    if (cLvl > 0.01) {
      const candleGrad = lctx.createRadialGradient(
        1064 * sx, 526 * sy, 8 * sx,
        1064 * sx, 546 * sy, 265 * sx * (0.94 + flicker * 0.06)
      );
      candleGrad.addColorStop(0, `rgba(255, 214, 126, ${0.92 * cLvl * flicker})`);
      candleGrad.addColorStop(0.4, `rgba(248, 154, 68, ${0.52 * cLvl * flicker})`);
      candleGrad.addColorStop(1, 'rgba(0,0,0,0)');
      lctx.fillStyle = candleGrad;
      lctx.fillRect(0, 0, lw, lh);
    }

    // 4b. Mask lightmap strictly to interior room/furniture alpha (so bare window sky stays 100% luminous
    // while Monstera leaves, curtains & mullions crossing the window receive seamless evening shading!)
    lctx.globalCompositeOperation = 'destination-in';
    lctx.drawImage(this.roomCanvas, 0, 0, lw, lh);

    // 5. Multiply lightmap onto the main interior scene — authentic chiaroscuro evening warmth!
    ctx.save();
    ctx.globalCompositeOperation = 'multiply';
    ctx.drawImage(this.lightCanvas, 0, 0, STAGE_W, STAGE_H);
    ctx.restore();
  };

  ReadingCornerScene.prototype.drawVolumetricSunbeams = function (ctx, pal) {
    if (pal.beamAlpha < 0.02) return;

    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    // Three gentle volumetric shafts angling from the window panes across the reading corner
    const shafts = [
      { x0: 100, y0: 150, x1: 350, y1: 170, dx: 640, dy: 280, a: 0.72 },
      { x0: 90, y0: 278, x1: 375, y1: 292, dx: 760, dy: 350, a: 0.95 },
      { x0: 105, y0: 398, x1: 385, y1: 408, dx: 720, dy: 340, a: 0.68 },
    ];

    for (let i = 0; i < shafts.length; i++) {
      const sh = shafts[i];
      const shimmer = 0.92 + 0.08 * Math.sin(this.time * 0.55 + i * 1.6);
      const sg = ctx.createLinearGradient(sh.x0, sh.y0, sh.x1 + sh.dx, sh.y1 + sh.dy);
      sg.addColorStop(0, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.44 * sh.a * shimmer));
      sg.addColorStop(0.48, Cozy.rgb(pal.beamColor, pal.beamAlpha * 0.2 * sh.a * shimmer));
      sg.addColorStop(1, Cozy.rgb(pal.beamColor, 0));

      ctx.fillStyle = sg;
      ctx.beginPath();
      ctx.moveTo(sh.x0, sh.y0);
      ctx.lineTo(sh.x1, sh.y1);
      ctx.lineTo(sh.x1 + sh.dx, sh.y1 + sh.dy);
      ctx.lineTo(sh.x0 + sh.dx * 0.86, sh.y0 + sh.dy * 1.06);
      ctx.closePath();
      ctx.fill();
    }

    ctx.restore();
  };

  ReadingCornerScene.prototype.drawAdditiveWarmGlows = function (ctx, pal, flicker) {
    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    // 1. Soft atmospheric bloom around the glowing reading lamp shade
    const lampLvl = this.state.lampLevel;
    if (lampLvl > 0.01) {
      const lampBloom = ctx.createRadialGradient(708, 344, 14, 708, 368, 225);
      lampBloom.addColorStop(0, `rgba(255, 222, 148, ${0.44 * lampLvl})`);
      lampBloom.addColorStop(0.42, `rgba(255, 174, 88, ${0.18 * lampLvl})`);
      lampBloom.addColorStop(1, 'rgba(255, 160, 72, 0)');
      ctx.fillStyle = lampBloom;
      ctx.beginPath();
      ctx.arc(708, 368, 225, 0, Math.PI * 2);
      ctx.fill();

      // Subtle warm reading cone haze spilling down over the armchair
      const coneHaze = ctx.createLinearGradient(708, 354, 780, 710);
      coneHaze.addColorStop(0, `rgba(255, 214, 134, ${0.22 * lampLvl})`);
      coneHaze.addColorStop(0.6, `rgba(255, 182, 98, ${0.07 * lampLvl})`);
      coneHaze.addColorStop(1, 'rgba(255, 160, 72, 0)');
      ctx.fillStyle = coneHaze;
      ctx.beginPath();
      ctx.moveTo(638, 360);
      ctx.lineTo(778, 360);
      ctx.lineTo(960, 720);
      ctx.lineTo(540, 720);
      ctx.closePath();
      ctx.fill();

      // Gentle warm amber bloom directly beneath the antique brass bookcase picture light
      const shelfBloom = ctx.createRadialGradient(1298, 118, 12, 1298, 225, 220);
      shelfBloom.addColorStop(0, `rgba(255, 216, 140, ${0.26 * lampLvl})`);
      shelfBloom.addColorStop(0.5, `rgba(255, 174, 88, ${0.09 * lampLvl})`);
      shelfBloom.addColorStop(1, 'rgba(255, 160, 72, 0)');
      ctx.fillStyle = shelfBloom;
      ctx.beginPath();
      ctx.arc(1298, 225, 220, 0, Math.PI * 2);
      ctx.fill();
    }

    // 2. Soft candle halo bloom over open book & tea mug
    const cLvl = this.state.candleLevel;
    if (cLvl > 0.01) {
      const cBloom = ctx.createRadialGradient(1064, 520, 4, 1064, 524, 135 * flicker);
      cBloom.addColorStop(0, `rgba(255, 218, 128, ${0.46 * cLvl * flicker})`);
      cBloom.addColorStop(0.45, `rgba(255, 152, 62, ${0.16 * cLvl * flicker})`);
      cBloom.addColorStop(1, 'rgba(255, 140, 48, 0)');
      ctx.fillStyle = cBloom;
      ctx.beginPath();
      ctx.arc(1064, 524, 135 * flicker, 0, Math.PI * 2);
      ctx.fill();
    }

    // 3. Soft backlit window air bloom along sheer curtains
    if (pal.windowStrength > 0.25) {
      const wBloom = ctx.createRadialGradient(225, 330, 30, 235, 340, 270);
      wBloom.addColorStop(0, Cozy.rgb(pal.windowLight, 0.2 * pal.windowStrength));
      wBloom.addColorStop(1, 'rgba(255, 190, 110, 0)');
      ctx.fillStyle = wBloom;
      ctx.beginPath();
      ctx.arc(235, 340, 270, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.restore();
  };

  ReadingCornerScene.prototype.drawDustMotes = function (ctx, pal) {
    ctx.save();
    ctx.globalCompositeOperation = 'screen';
    const lampLvl = this.state.lampLevel;
    const beamFactor = pal.beamAlpha * 2.2;

    for (let i = 0; i < this.motes.length; i++) {
      const m = this.motes[i];
      // Check illumination: bright inside diagonal window sunbeams OR inside lamp cone
      const diagDist = Math.abs((m.y - 260) - (m.x - 160) * 0.44);
      const inBeam = m.x > 80 && m.x < 1020 && diagDist < 195 ? (1 - diagDist / 195) * beamFactor : 0;

      const dLamp = Math.hypot((m.x - 735) * 0.85, m.y - 500);
      const inLamp = dLamp < 260 ? (1 - dLamp / 260) * lampLvl * 0.92 : 0;

      const dCandle = Math.hypot(m.x - 1064, m.y - 520);
      const inCandle = dCandle < 130 ? (1 - dCandle / 130) * this.state.candleLevel * 0.8 : 0;

      const lit = Math.min(1, inBeam + inLamp + inCandle);
      if (lit < 0.04) continue;

      const twinkle = 0.5 + 0.5 * Math.sin(this.time * 1.8 + m.phase);
      const alpha = lit * m.alpha * twinkle * 0.72;
      ctx.fillStyle = `rgba(255, 230, 174, ${alpha})`;
      ctx.beginPath();
      ctx.arc(m.x, m.y, m.r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  };

  // ------------------------------------------------------------------
  // LAYER 5: ANALOG WATERCOLOR PAPER GRAIN & COZY WARM VIGNETTE
  // ------------------------------------------------------------------
  ReadingCornerScene.prototype.drawFilmFinish = function (ctx) {
    // Subtle paper/film tooth
    ctx.save();
    ctx.globalAlpha = 0.42;
    ctx.fillStyle = this.textures.grain;
    ctx.fillRect(0, 0, STAGE_W, STAGE_H);
    ctx.restore();

    // Soft warm espresso framing vignette drawing eye into the reading corner
    const vig = ctx.createRadialGradient(780, 480, 340, 800, 460, 1020);
    vig.addColorStop(0, 'rgba(20, 11, 8, 0)');
    vig.addColorStop(0.72, 'rgba(20, 11, 8, 0.16)');
    vig.addColorStop(1, 'rgba(14, 8, 6, 0.56)');
    ctx.fillStyle = vig;
    ctx.fillRect(0, 0, STAGE_W, STAGE_H);
  };

  Cozy.ReadingCornerScene = ReadingCornerScene;
})(window);
