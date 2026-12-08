// ESCAPE 2: THE MERIDIAN SANCTUM — Procedural PBR Material & Artwork Studio
// Generates Albedo, Sobel Normal Maps, ORM (AO/Roughness/Metallic), Emissive, and UV-Phosphor Maps
(function (global) {
  'use strict';

  const TextureStudio = {};

  // Deterministic PRNG for repeatable photorealistic noise textures
  function makeRng(seed) {
    let s = seed >>> 0;
    return () => {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }

  function makeCanvas(w, h) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    return c;
  }

  // Generate Sobel Normal Map from a grayscale height canvas
  function heightToNormalCanvas(heightCanvas, strength = 2.6) {
    const w = heightCanvas.width, h = heightCanvas.height;
    const hCtx = heightCanvas.getContext('2d');
    const src = hCtx.getImageData(0, 0, w, h).data;

    const nCanvas = makeCanvas(w, h);
    const nCtx = nCanvas.getContext('2d');
    const outImg = nCtx.createImageData(w, h);
    const dst = outImg.data;

    const sample = (x, y) => {
      const wx = ((x % w) + w) % w;
      const wy = ((y % h) + h) % h;
      return src[(wy * w + wx) * 4] / 255.0;
    };

    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const tl = sample(x - 1, y - 1), t = sample(x, y - 1), tr = sample(x + 1, y - 1);
        const l  = sample(x - 1, y),                           r  = sample(x + 1, y);
        const bl = sample(x - 1, y + 1), b = sample(x, y + 1), br = sample(x + 1, y + 1);

        const dX = (tr + 2 * r + br) - (tl + 2 * l + bl);
        const dY = (bl + 2 * b + br) - (tl + 2 * t + tr);

        let nx = -dX * strength;
        let ny = -dY * strength;
        let nz = 1.0;
        const len = Math.hypot(nx, ny, nz);
        nx /= len; ny /= len; nz /= len;

        const idx = (y * w + x) * 4;
        dst[idx]     = Math.round((nx * 0.5 + 0.5) * 255);
        dst[idx + 1] = Math.round((ny * 0.5 + 0.5) * 255);
        dst[idx + 2] = Math.round((nz * 0.5 + 0.5) * 255);
        dst[idx + 3] = 255;
      }
    }
    nCtx.putImageData(outImg, 0, 0);
    return nCanvas;
  }

  function solidCanvas(r, g, b, a = 255, size = 4) {
    const c = makeCanvas(size, size);
    const ctx = c.getContext('2d');
    ctx.fillStyle = `rgba(${r},${g},${b},${a / 255})`;
    ctx.fillRect(0, 0, size, size);
    return c;
  }

  // Helper to paint subtle surface grain
  function addNoise(ctx, w, h, alpha = 12, seed = 42) {
    const rng = makeRng(seed);
    const img = ctx.getImageData(0, 0, w, h);
    const d = img.data;
    for (let i = 0; i < d.length; i += 4) {
      const n = (rng() - 0.5) * alpha * 2;
      d[i] = Math.max(0, Math.min(255, d[i] + n));
      d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + n));
      d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + n));
    }
    ctx.putImageData(img, 0, 0);
  }

  // -------------------------------------------------------------------------
  // PROCEDURAL ARCHITECTURAL PBR MATERIALS
  // -------------------------------------------------------------------------

  function genWoodMaterial(opts = {}) {
    const S = 256;
    const base = opts.base || [82, 48, 28];
    const dark = opts.dark || [46, 24, 13];
    const planks = opts.planks || 6;
    const roughBase = opts.roughness || 140;
    const rng = makeRng(opts.seed || 101);

    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    const pw = S / planks;
    for (let p = 0; p < planks; p++) {
      const x0 = p * pw;
      const shade = 0.88 + rng() * 0.24;
      const r = Math.min(255, Math.round(base[0] * shade));
      const g = Math.min(255, Math.round(base[1] * shade));
      const b = Math.min(255, Math.round(base[2] * shade));

      aCtx.fillStyle = `rgb(${r},${g},${b})`;
      aCtx.fillRect(x0, 0, pw, S);

      hCtx.fillStyle = `rgb(${Math.round(150 + rng() * 40)},${Math.round(150 + rng() * 40)},${Math.round(150 + rng() * 40)})`;
      hCtx.fillRect(x0, 0, pw, S);

      const rg = Math.min(240, Math.max(55, Math.round(roughBase + (rng() - 0.5) * 40)));
      oCtx.fillStyle = `rgb(245,${rg},0)`;
      oCtx.fillRect(x0, 0, pw, S);

      // Wood grain fibers
      for (let i = 0; i < 42; i++) {
        const gx = x0 + rng() * pw;
        const wv = (rng() - 0.5) * 6;
        aCtx.strokeStyle = `rgba(${dark[0]},${dark[1]},${dark[2]},${0.12 + rng() * 0.22})`;
        aCtx.lineWidth = 0.8 + rng() * 1.6;
        aCtx.beginPath();
        aCtx.moveTo(gx, 0);
        aCtx.bezierCurveTo(gx + wv, S * 0.33, gx - wv, S * 0.66, gx, S);
        aCtx.stroke();

        hCtx.strokeStyle = `rgba(90,90,90,${0.14 + rng() * 0.14})`;
        hCtx.lineWidth = 1;
        hCtx.beginPath();
        hCtx.moveTo(gx, 0);
        hCtx.bezierCurveTo(gx + wv, S * 0.33, gx - wv, S * 0.66, gx, S);
        hCtx.stroke();
      }

      // Plank seams (vertical + staggered horizontal joint)
      aCtx.fillStyle = 'rgba(12,6,3,0.75)';
      aCtx.fillRect(x0, 0, 2, S);
      hCtx.fillStyle = '#181818';
      hCtx.fillRect(x0, 0, 2, S);
      oCtx.fillStyle = 'rgb(110,235,0)';
      oCtx.fillRect(x0, 0, 2, S);

      const jy = Math.floor(((p * 73 + 31) % 100) / 100 * S);
      aCtx.fillRect(x0, jy, pw, 2);
      hCtx.fillRect(x0, jy, pw, 2);
      oCtx.fillRect(x0, jy, pw, 2);
    }

    addNoise(aCtx, S, S, 7, opts.seed || 101);
    return {
      albedo: alb,
      normal: heightToNormalCanvas(hgt, 2.2),
      orm,
    };
  }

  function genWallpaperMaterial() {
    const S = 256;
    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    // Deep Victorian emerald-charcoal damask
    aCtx.fillStyle = '#1d2b26';
    aCtx.fillRect(0, 0, S, S);
    hCtx.fillStyle = '#707070';
    hCtx.fillRect(0, 0, S, S);
    oCtx.fillStyle = 'rgb(240,210,0)';
    oCtx.fillRect(0, 0, S, S);

    // Subtle vertical woven stripes
    for (let x = 0; x < S; x += 32) {
      aCtx.fillStyle = 'rgba(14,22,19,0.45)';
      aCtx.fillRect(x, 0, 14, S);
      oCtx.fillStyle = 'rgb(230,175,0)';
      oCtx.fillRect(x, 0, 14, S);
    }

    // Gold-tinted embossed damask diamond motif
    for (let y = 0; y < S; y += 64) {
      for (let x = 0; x < S; x += 64) {
        const cx = x + 32, cy = y + 32;
        aCtx.strokeStyle = 'rgba(138,122,78,0.28)';
        aCtx.lineWidth = 2;
        aCtx.beginPath();
        aCtx.moveTo(cx, cy - 22); aCtx.lineTo(cx + 18, cy);
        aCtx.lineTo(cx, cy + 22); aCtx.lineTo(cx - 18, cy);
        aCtx.closePath();
        aCtx.stroke();

        aCtx.fillStyle = 'rgba(154,132,82,0.16)';
        aCtx.beginPath();
        aCtx.arc(cx, cy, 8, 0, Math.PI * 2);
        aCtx.fill();

        hCtx.strokeStyle = '#c8c8c8';
        hCtx.lineWidth = 2.5;
        hCtx.beginPath();
        hCtx.moveTo(cx, cy - 22); hCtx.lineTo(cx + 18, cy);
        hCtx.lineTo(cx, cy + 22); hCtx.lineTo(cx - 18, cy);
        hCtx.closePath();
        hCtx.stroke();

        oCtx.fillStyle = 'rgb(248,140,35)';
        oCtx.beginPath();
        oCtx.arc(cx, cy, 8, 0, Math.PI * 2);
        oCtx.fill();
      }
    }
    addNoise(aCtx, S, S, 6, 202);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, 1.8), orm };
  }

  function genMetalMaterial(opts = {}) {
    const S = 256;
    const base = opts.base || [188, 150, 78];
    const rough = opts.roughness !== undefined ? opts.roughness : 75;
    const metal = opts.metallic !== undefined ? opts.metallic : 230;
    const rng = makeRng(opts.seed || 303);

    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    aCtx.fillStyle = `rgb(${base[0]},${base[1]},${base[2]})`;
    aCtx.fillRect(0, 0, S, S);
    hCtx.fillStyle = '#808080';
    hCtx.fillRect(0, 0, S, S);
    oCtx.fillStyle = `rgb(248,${rough},${metal})`;
    oCtx.fillRect(0, 0, S, S);

    // Brushed streaks + subtle patina
    for (let i = 0; i < 320; i++) {
      const y = rng() * S;
      const len = 30 + rng() * 140;
      const x = rng() * S;
      const delta = (rng() - 0.5) * 32;
      aCtx.strokeStyle = delta > 0 ? `rgba(255,250,235,${delta / 255})` : `rgba(20,16,12,${-delta / 220})`;
      aCtx.lineWidth = 1;
      aCtx.beginPath(); aCtx.moveTo(x, y); aCtx.lineTo(x + len, y); aCtx.stroke();

      hCtx.strokeStyle = delta > 0 ? 'rgba(180,180,180,0.22)' : 'rgba(90,90,90,0.22)';
      hCtx.beginPath(); hCtx.moveTo(x, y); hCtx.lineTo(x + len, y); hCtx.stroke();
    }

    if (opts.rivets) {
      // Riveted industrial steel plate border
      aCtx.strokeStyle = 'rgba(20,24,28,0.75)';
      aCtx.lineWidth = 4;
      aCtx.strokeRect(2, 2, S - 4, S - 4);
      hCtx.strokeStyle = '#202020';
      hCtx.lineWidth = 4;
      hCtx.strokeRect(2, 2, S - 4, S - 4);

      const positions = [16, S / 2, S - 16];
      for (const rx of positions) {
        for (const ry of positions) {
          if (rx === S / 2 && ry === S / 2) continue;
          aCtx.fillStyle = `rgb(${Math.min(255, base[0] + 22)},${Math.min(255, base[1] + 22)},${Math.min(255, base[2] + 22)})`;
          aCtx.beginPath(); aCtx.arc(rx, ry, 5, 0, Math.PI * 2); aCtx.fill();
          hCtx.fillStyle = '#f0f0f0';
          hCtx.beginPath(); hCtx.arc(rx, ry, 5, 0, Math.PI * 2); hCtx.fill();
        }
      }
    }

    addNoise(aCtx, S, S, 5, opts.seed || 303);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, opts.rivets ? 2.8 : 1.3), orm };
  }

  function genLabTileMaterial(opts = {}) {
    const S = 256;
    const grid = opts.grid || 4;
    const base = opts.base || [198, 212, 218];
    const grout = opts.grout || [72, 86, 94];
    const rough = opts.roughness !== undefined ? opts.roughness : 65;
    const rng = makeRng(opts.seed || 404);

    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    aCtx.fillStyle = `rgb(${grout[0]},${grout[1]},${grout[2]})`;
    aCtx.fillRect(0, 0, S, S);
    hCtx.fillStyle = '#242424';
    hCtx.fillRect(0, 0, S, S);
    oCtx.fillStyle = 'rgb(140,230,0)';
    oCtx.fillRect(0, 0, S, S);

    const cell = S / grid;
    for (let gy = 0; gy < grid; gy++) {
      for (let gx = 0; gx < grid; gx++) {
        const s = 0.94 + rng() * 0.1;
        aCtx.fillStyle = `rgb(${Math.round(base[0] * s)},${Math.round(base[1] * s)},${Math.round(base[2] * s)})`;
        aCtx.fillRect(gx * cell + 2, gy * cell + 2, cell - 4, cell - 4);
        hCtx.fillStyle = '#dcdcdc';
        hCtx.fillRect(gx * cell + 2, gy * cell + 2, cell - 4, cell - 4);
        const rg = Math.round(rough + (rng() - 0.5) * 20);
        oCtx.fillStyle = `rgb(248,${rg},12)`;
        oCtx.fillRect(gx * cell + 2, gy * cell + 2, cell - 4, cell - 4);
      }
    }
    addNoise(aCtx, S, S, 5, opts.seed || 404);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, 2.4), orm };
  }

  function genStoneMarbleMaterial(opts = {}) {
    const S = 256;
    const base = opts.base || [44, 48, 62];
    const vein = opts.vein || [150, 145, 130];
    const rough = opts.roughness !== undefined ? opts.roughness : 85;
    const blocks = opts.blocks || false;
    const rng = makeRng(opts.seed || 505);

    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    aCtx.fillStyle = `rgb(${base[0]},${base[1]},${base[2]})`;
    aCtx.fillRect(0, 0, S, S);
    hCtx.fillStyle = '#969696';
    hCtx.fillRect(0, 0, S, S);
    oCtx.fillStyle = `rgb(242,${rough},15)`;
    oCtx.fillRect(0, 0, S, S);

    // Cloudy stone patches
    for (let i = 0; i < 45; i++) {
      const x = rng() * S, y = rng() * S, r = 18 + rng() * 55;
      const g = aCtx.createRadialGradient(x, y, 2, x, y, r);
      const lighten = rng() > 0.5;
      g.addColorStop(0, lighten ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.09)');
      g.addColorStop(1, 'rgba(0,0,0,0)');
      aCtx.fillStyle = g;
      aCtx.fillRect(0, 0, S, S);
    }

    // Marble veins
    for (let v = 0; v < 14; v++) {
      let x = rng() * S, y = rng() * S;
      aCtx.strokeStyle = `rgba(${vein[0]},${vein[1]},${vein[2]},${0.12 + rng() * 0.22})`;
      aCtx.lineWidth = 0.8 + rng() * 2.2;
      aCtx.beginPath();
      aCtx.moveTo(x, y);
      for (let step = 0; step < 8; step++) {
        x += (rng() - 0.3) * 44;
        y += (rng() - 0.3) * 44;
        aCtx.lineTo(x, y);
      }
      aCtx.stroke();
    }

    if (blocks) {
      const rows = 4;
      const rh = S / rows;
      aCtx.strokeStyle = 'rgba(12,14,20,0.68)';
      aCtx.lineWidth = 3;
      hCtx.strokeStyle = '#202020';
      hCtx.lineWidth = 4;
      for (let r = 0; r < rows; r++) {
        const y = r * rh;
        aCtx.beginPath(); aCtx.moveTo(0, y); aCtx.lineTo(S, y); aCtx.stroke();
        hCtx.beginPath(); hCtx.moveTo(0, y); hCtx.lineTo(S, y); hCtx.stroke();
        const off = (r % 2) * 64;
        for (let c = off; c < S; c += 128) {
          aCtx.beginPath(); aCtx.moveTo(c, y); aCtx.lineTo(c, y + rh); aCtx.stroke();
          hCtx.beginPath(); hCtx.moveTo(c, y); hCtx.lineTo(c, y + rh); hCtx.stroke();
        }
      }
    }

    addNoise(aCtx, S, S, 8, opts.seed || 505);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, blocks ? 2.6 : 1.2), orm };
  }

  function genRugMaterial() {
    const S = 256;
    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    aCtx.fillStyle = '#5c191b';
    aCtx.fillRect(0, 0, S, S);
    aCtx.strokeStyle = '#c89b4b';
    aCtx.lineWidth = 10;
    aCtx.strokeRect(14, 14, S - 28, S - 28);
    aCtx.strokeStyle = '#1f2b3a';
    aCtx.lineWidth = 6;
    aCtx.strokeRect(28, 28, S - 56, S - 56);
    aCtx.strokeStyle = '#d4aa5e';
    aCtx.lineWidth = 2;
    aCtx.strokeRect(36, 36, S - 72, S - 72);

    // Center medallion
    aCtx.fillStyle = '#1e2c3b';
    aCtx.beginPath();
    aCtx.moveTo(S / 2, 52); aCtx.lineTo(S - 52, S / 2);
    aCtx.lineTo(S / 2, S - 52); aCtx.lineTo(52, S / 2);
    aCtx.closePath();
    aCtx.fill();
    aCtx.strokeStyle = '#d9b166';
    aCtx.lineWidth = 3;
    aCtx.stroke();

    aCtx.fillStyle = '#782123';
    aCtx.beginPath(); aCtx.arc(S / 2, S / 2, 28, 0, Math.PI * 2); aCtx.fill();
    aCtx.stroke();

    hCtx.fillStyle = '#808080';
    hCtx.fillRect(0, 0, S, S);
    addNoise(aCtx, S, S, 16, 606);
    addNoise(hCtx, S, S, 24, 607);
    oCtx.fillStyle = 'rgb(232,238,0)';
    oCtx.fillRect(0, 0, S, S);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, 1.4), orm };
  }

  function genHazardMaterial() {
    const S = 256;
    const alb = makeCanvas(S, S), aCtx = alb.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const orm = makeCanvas(S, S), oCtx = orm.getContext('2d');

    aCtx.fillStyle = '#c89116';
    aCtx.fillRect(0, 0, S, S);
    aCtx.fillStyle = '#1b1d20';
    for (let i = -S; i < S * 2; i += 48) {
      aCtx.beginPath();
      aCtx.moveTo(i, 0); aCtx.lineTo(i + 24, 0);
      aCtx.lineTo(i + 24 - S, S); aCtx.lineTo(i - S, S);
      aCtx.closePath();
      aCtx.fill();
    }
    addNoise(aCtx, S, S, 12, 707);
    hCtx.fillStyle = '#808080';
    hCtx.fillRect(0, 0, S, S);
    addNoise(hCtx, S, S, 15, 708);
    oCtx.fillStyle = 'rgb(238,145,60)';
    oCtx.fillRect(0, 0, S, S);
    return { albedo: alb, normal: heightToNormalCanvas(hgt, 1.3), orm };
  }

  // -------------------------------------------------------------------------
  // BESPOKE STORYTELLING & PUZZLE ARTWORK (WITH LIVE 3D UV-PHOSPHOR LAYERS!)
  // -------------------------------------------------------------------------

  // Custom Oil Painting generator with invisible UV Blacklight phosphor layer!
  function genPaintingMaterial(kind) {
    const W = 512, H = 384;
    const alb = makeCanvas(W, H), ctx = alb.getContext('2d');
    const uv = makeCanvas(W, H), uCtx = uv.getContext('2d');
    uCtx.clearRect(0, 0, W, H);

    if (kind === 'dawn') {
      // "Dawn over Greenwich — 1884"
      const sky = ctx.createLinearGradient(0, 0, 0, H * 0.65);
      sky.addColorStop(0, '#1a2744');
      sky.addColorStop(0.55, '#8c4e3c');
      sky.addColorStop(1, '#e8a85a');
      ctx.fillStyle = sky;
      ctx.fillRect(0, 0, W, H);

      // Rising Sun & 3 Golden Rays
      ctx.fillStyle = '#fff0b8';
      ctx.beginPath(); ctx.arc(W * 0.5, H * 0.62, 42, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = 'rgba(255,220,130,0.22)';
      for (const a of [-0.55, 0, 0.55]) {
        ctx.beginPath();
        ctx.moveTo(W * 0.5, H * 0.62);
        ctx.lineTo(W * 0.5 + Math.sin(a - 0.1) * 320, H * 0.62 - Math.cos(a - 0.1) * 320);
        ctx.lineTo(W * 0.5 + Math.sin(a + 0.1) * 320, H * 0.62 - Math.cos(a + 0.1) * 320);
        ctx.closePath();
        ctx.fill();
      }
      // Observatory Silhouette & River
      ctx.fillStyle = '#181a24';
      ctx.fillRect(0, H * 0.62, W, H * 0.38);
      ctx.beginPath(); ctx.arc(W * 0.25, H * 0.62, 46, Math.PI, 0); ctx.fill();
      ctx.fillRect(W * 0.62, H * 0.44, 34, H * 0.2);

      // Subtle painted plaque text
      ctx.fillStyle = '#d4b472';
      ctx.font = 'italic 18px Georgia, serif';
      ctx.textAlign = 'center';
      ctx.fillText('DAWN OVER GREENWICH — 1884', W / 2, H - 16);

      // UV PHOSPHOR LAYER: Sun Symbol = 3
      uCtx.strokeStyle = '#40f0ff';
      uCtx.fillStyle = '#40f0ff';
      uCtx.lineWidth = 6;
      uCtx.beginPath(); uCtx.arc(W * 0.5, H * 0.45, 58, 0, Math.PI * 2); uCtx.stroke();
      uCtx.font = 'bold 74px Georgia, serif';
      uCtx.textAlign = 'center';
      uCtx.fillText('☀ = 3', W * 0.5, H * 0.52);
      uCtx.font = 'bold 26px monospace';
      uCtx.fillText('SAFE DIGIT I', W * 0.5, H * 0.78);
    } else if (kind === 'eclipse') {
      // "Eclipse of 1919" (Center painting covering the hidden Wall Safe!)
      const g = ctx.createRadialGradient(W * 0.5, H * 0.46, 36, W * 0.5, H * 0.46, 220);
      g.addColorStop(0, '#ffdf96');
      g.addColorStop(0.25, '#8a4f28');
      g.addColorStop(0.65, '#191a2e');
      g.addColorStop(1, '#080912');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);

      // Solar Corona streaks
      ctx.strokeStyle = 'rgba(255,214,132,0.5)';
      ctx.lineWidth = 3;
      for (let i = 0; i < 24; i++) {
        const a = (i / 24) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(W * 0.5 + Math.cos(a) * 52, H * 0.46 + Math.sin(a) * 52);
        ctx.lineTo(W * 0.5 + Math.cos(a) * (95 + (i % 3) * 32), H * 0.46 + Math.sin(a) * (95 + (i % 3) * 32));
        ctx.stroke();
      }
      // Dark lunar disk
      ctx.fillStyle = '#07080d';
      ctx.beginPath(); ctx.arc(W * 0.5, H * 0.46, 52, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#ffebad';
      ctx.lineWidth = 3;
      ctx.stroke();

      ctx.fillStyle = '#d4b472';
      ctx.font = 'italic 18px Georgia, serif';
      ctx.textAlign = 'center';
      ctx.fillText('SOLAR ECLIPSE — 1919', W / 2, H - 16);

      // UV PHOSPHOR LAYER: Hint that this painting swings open to reveal Safe + Symbol Order!
      uCtx.strokeStyle = '#b458ff';
      uCtx.fillStyle = '#52f8ff';
      uCtx.lineWidth = 5;
      uCtx.font = 'bold 34px monospace';
      uCtx.textAlign = 'center';
      uCtx.fillText('PULL FRAME → VAULT', W * 0.5, 64);
      uCtx.fillStyle = '#d07aff';
      uCtx.font = 'bold 42px Georgia, serif';
      uCtx.fillText('☀  ☾  ⚙  ⌛', W * 0.5, H * 0.80);
    } else {
      // "Nocturne at Meridian — 1968" (Lunar Phase Painting)
      const sky = ctx.createLinearGradient(0, 0, 0, H);
      sky.addColorStop(0, '#090e1c');
      sky.addColorStop(1, '#1d2d44');
      ctx.fillStyle = sky;
      ctx.fillRect(0, 0, W, H);

      // Crescent Moon & Stars
      ctx.fillStyle = '#e8ecf4';
      ctx.beginPath(); ctx.arc(W * 0.5, H * 0.42, 48, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#101a2e';
      ctx.beginPath(); ctx.arc(W * 0.5 + 18, H * 0.39, 44, 0, Math.PI * 2); ctx.fill();

      const rng = makeRng(999);
      ctx.fillStyle = '#fff9df';
      for (let i = 0; i < 65; i++) {
        ctx.beginPath();
        ctx.arc(rng() * W, rng() * H * 0.8, 0.8 + rng() * 2, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = '#d4b472';
      ctx.font = 'italic 18px Georgia, serif';
      ctx.textAlign = 'center';
      ctx.fillText('NOCTURNE AT MERIDIAN — 1968', W / 2, H - 16);

      // UV PHOSPHOR LAYER: Moon Symbol = 8
      uCtx.fillStyle = '#44f5ff';
      uCtx.strokeStyle = '#44f5ff';
      uCtx.lineWidth = 6;
      uCtx.beginPath(); uCtx.arc(W * 0.5, H * 0.48, 62, 0, Math.PI * 2); uCtx.stroke();
      uCtx.font = 'bold 74px Georgia, serif';
      uCtx.textAlign = 'center';
      uCtx.fillText('☾ = 8', W * 0.5, H * 0.56);
      uCtx.font = 'bold 26px monospace';
      uCtx.fillText('SAFE DIGIT II', W * 0.5, H * 0.80);
    }

    addNoise(alb.getContext('2d'), W, H, 8, kind.length * 91);
    return {
      albedo: alb,
      normal: solidCanvas(128, 128, 255),
      orm: solidCanvas(245, 165, 0),
      uv,
    };
  }

  // UV-inked clue decal plane (transparent background or parchment/wall-matched)
  function genUVCluePlaque(title, mainText, uvText, bgHex = '#2c2218', textHex = '#d5b97d', uvHex = '#4df8ff') {
    const W = 512, H = 256;
    const alb = makeCanvas(W, H), ctx = alb.getContext('2d');
    ctx.fillStyle = bgHex;
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = '#9c7d42';
    ctx.lineWidth = 8;
    ctx.strokeRect(8, 8, W - 16, H - 16);

    ctx.fillStyle = textHex;
    ctx.textAlign = 'center';
    ctx.font = 'bold 26px Georgia, serif';
    ctx.fillText(title, W / 2, 62);
    ctx.font = 'italic 24px Georgia, serif';
    const lines = mainText.split('\n');
    lines.forEach((ln, i) => ctx.fillText(ln, W / 2, 118 + i * 36));

    const uv = makeCanvas(W, H), uCtx = uv.getContext('2d');
    if (uvText) {
      uCtx.fillStyle = uvHex;
      uCtx.textAlign = 'center';
      const uLines = uvText.split('\n');
      uCtx.font = 'bold 54px monospace';
      uLines.forEach((ln, i) => uCtx.fillText(ln, W / 2, 118 + i * 64));
    }

    return {
      albedo: alb,
      normal: solidCanvas(128, 128, 255),
      orm: solidCanvas(242, 140, 80),
      uv,
    };
  }

  // Grandfather Clock Dial texture
  function genClockFaceMaterial() {
    const S = 512;
    const alb = makeCanvas(S, S), ctx = alb.getContext('2d');
    const emi = makeCanvas(S, S), eCtx = emi.getContext('2d');
    eCtx.fillStyle = '#000'; eCtx.fillRect(0, 0, S, S);

    ctx.fillStyle = '#1b140d';
    ctx.fillRect(0, 0, S, S);
    const g = ctx.createRadialGradient(S / 2, S / 2, 30, S / 2, S / 2, 230);
    g.addColorStop(0, '#f4e6c2');
    g.addColorStop(0.85, '#d6bf8d');
    g.addColorStop(1, '#9c7e4a');
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(S / 2, S / 2, 224, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#3d2a12';
    ctx.lineWidth = 8;
    ctx.stroke();

    const romans = ['XII', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI'];
    ctx.fillStyle = '#1b140c';
    ctx.font = 'bold 34px Georgia, serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2 - Math.PI / 2;
      ctx.fillText(romans[i], S / 2 + Math.cos(a) * 168, S / 2 + Math.sin(a) * 168);
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(S / 2 + Math.cos(a) * 202, S / 2 + Math.sin(a) * 202);
      ctx.lineTo(S / 2 + Math.cos(a) * 218, S / 2 + Math.sin(a) * 218);
      ctx.stroke();
    }
    ctx.font = 'italic 18px Georgia, serif';
    ctx.fillText('MERIDIAN REGULATOR', S / 2, S * 0.37);
    ctx.fillText('A. VANCE — LONDON', S / 2, S * 0.66);

    // Subtle glowing gold center
    eCtx.fillStyle = 'rgba(255,210,120,0.22)';
    eCtx.beginPath(); eCtx.arc(S / 2, S / 2, 200, 0, Math.PI * 2); eCtx.fill();

    return { albedo: alb, normal: solidCanvas(128, 128, 255), orm: solidCanvas(245, 95, 20), emissive: emi };
  }

  // Level 2 Lab Whiteboard with visible optical diagram + UV Spectral Clue!
  function genLabWhiteboardMaterial() {
    const W = 512, H = 320;
    const alb = makeCanvas(W, H), ctx = alb.getContext('2d');
    const uv = makeCanvas(W, H), uCtx = uv.getContext('2d');

    ctx.fillStyle = '#dde5e8';
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = '#6c7c86';
    ctx.lineWidth = 8;
    ctx.strokeRect(4, 4, W - 8, H - 8);

    ctx.fillStyle = '#1b2c38';
    ctx.font = 'bold 22px monospace';
    ctx.fillText('CRYO-OPTICS PROTOCOL // REV 4', 24, 40);
    ctx.font = '16px monospace';
    ctx.fillText('1. Balance Power Junction Rails:', 24, 78);
    ctx.fillStyle = '#1a5a7a';
    ctx.fillText('   TERM=12V  LASER=18V  CRYO=10V', 24, 102);
    ctx.fillStyle = '#1b2c38';
    ctx.fillText('2. CRYO OVERRIDE: Order Sample Vials', 24, 142);
    ctx.fillText('   by shortest -> longest wavelength.', 24, 166);
    ctx.fillText('3. Route Ruby Beam via Mirrors +', 24, 206);
    ctx.fillText('   CYAN FILTER -> BLAST RECEPTOR.', 24, 230);

    // Wavelength bar chart
    const cols = ['#2b78ff', '#28c76f', '#f4c531', '#eb4343'];
    const labels = ['450nm B', '530nm G', '590nm Y', '650nm R'];
    cols.forEach((c, i) => {
      ctx.fillStyle = c;
      ctx.fillRect(34 + i * 112, 252, 92, 24);
      ctx.fillStyle = '#141a1e';
      ctx.font = 'bold 14px monospace';
      ctx.fillText(labels[i], 44 + i * 112, 294);
    });

    // UV Phosphor secret handwriting on whiteboard
    uCtx.fillStyle = '#4ff8ff';
    uCtx.font = 'bold 34px monospace';
    uCtx.fillText('UV NOTE: B → G → Y → R', 38, 128);
    uCtx.fillStyle = '#d470ff';
    uCtx.font = 'bold 42px monospace';
    uCtx.fillText('VIALS: 2 - 7 - 4 - 9', 38, 198);

    return { albedo: alb, normal: solidCanvas(128, 128, 255), orm: solidCanvas(245, 58, 0), uv };
  }

  // CRT Screen Material (emissive phosphor green)
  function genCRTScreenMaterial(activeText = 'VANCE-OS 1968') {
    const W = 512, H = 384;
    const alb = makeCanvas(W, H), ctx = alb.getContext('2d');
    const emi = makeCanvas(W, H), eCtx = emi.getContext('2d');

    ctx.fillStyle = '#07160c';
    ctx.fillRect(0, 0, W, H);
    eCtx.fillStyle = '#04140a';
    eCtx.fillRect(0, 0, W, H);

    const drawText = (c, col) => {
      c.fillStyle = col;
      c.font = 'bold 26px monospace';
      c.fillText('> ' + activeText, 30, 68);
      c.font = '20px monospace';
      c.fillText('SYSTEM: MERIDIAN LAB II', 30, 118);
      c.fillText('CRYO POD: LOCKED [-196 C]', 30, 158);
      c.fillText('OPTICS BUS: STANDBY', 30, 198);
      c.fillText('> CLICK TO INTERACT_', 30, 272);
      // Scanlines
      c.fillStyle = 'rgba(0,0,0,0.28)';
      for (let y = 0; y < H; y += 6) c.fillRect(0, y, W, 2);
    };
    drawText(ctx, '#4cff8a');
    drawText(eCtx, '#38ff7a');

    return { albedo: alb, normal: solidCanvas(128, 128, 255), orm: solidCanvas(250, 35, 10), emissive: emi };
  }

  // Observatory Celestial Star Dome Material
  function genStarDomeMaterial() {
    const W = 512, H = 512;
    const alb = makeCanvas(W, H), ctx = alb.getContext('2d');
    const emi = makeCanvas(W, H), eCtx = emi.getContext('2d');
    const rng = makeRng(808);

    const g = ctx.createLinearGradient(0, 0, 0, H);
    g.addColorStop(0, '#040818');
    g.addColorStop(0.6, '#0b142c');
    g.addColorStop(1, '#121c34');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    eCtx.fillStyle = '#030612'; eCtx.fillRect(0, 0, W, H);

    // Subtle brass celestial meridian arcs
    ctx.strokeStyle = 'rgba(190,152,74,0.22)';
    ctx.lineWidth = 2;
    for (let y = 64; y < H; y += 96) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke();
    }
    for (let x = 0; x < W; x += 64) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
    }

    // Crisp glowing stars
    for (let i = 0; i < 240; i++) {
      const x = rng() * W, y = rng() * H * 0.85;
      const r = 0.7 + rng() * 2.2;
      const hue = rng() > 0.7 ? '#b8d8ff' : (rng() > 0.5 ? '#ffe7b8' : '#ffffff');
      ctx.fillStyle = hue;
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
      eCtx.fillStyle = hue;
      eCtx.beginPath(); eCtx.arc(x, y, r * 1.15, 0, Math.PI * 2); eCtx.fill();
    }
    return { albedo: alb, normal: solidCanvas(128, 128, 255), orm: solidCanvas(255, 220, 0), emissive: emi };
  }

  // Server Rack / Core Display LED Wall
  function genServerRackMaterial() {
    const S = 256;
    const alb = makeCanvas(S, S), ctx = alb.getContext('2d');
    const emi = makeCanvas(S, S), eCtx = emi.getContext('2d');
    const hgt = makeCanvas(S, S), hCtx = hgt.getContext('2d');
    const rng = makeRng(909);

    ctx.fillStyle = '#181e26'; ctx.fillRect(0, 0, S, S);
    eCtx.fillStyle = '#000'; eCtx.fillRect(0, 0, S, S);
    hCtx.fillStyle = '#505050'; hCtx.fillRect(0, 0, S, S);

    for (let row = 0; row < 8; row++) {
      const y = row * 32 + 4;
      ctx.fillStyle = '#232c37';
      ctx.fillRect(8, y, S - 16, 24);
      hCtx.fillStyle = '#b0b0b0';
      hCtx.fillRect(8, y, S - 16, 24);

      // Vent slits
      ctx.fillStyle = '#0c1015';
      for (let vx = 18; vx < 140; vx += 10) {
        ctx.fillRect(vx, y + 6, 5, 12);
      }
      // Glowing status LEDs
      for (let lx = 156; lx < 236; lx += 14) {
        const pick = rng();
        const col = pick > 0.72 ? '#34f5ff' : (pick > 0.35 ? '#3cff88' : '#ffaa30');
        if (pick > 0.18) {
          ctx.fillStyle = col;
          ctx.fillRect(lx, y + 9, 6, 6);
          eCtx.fillStyle = col;
          eCtx.fillRect(lx, y + 9, 6, 6);
        }
      }
    }
    return { albedo: alb, normal: heightToNormalCanvas(hgt, 2.0), orm: solidCanvas(240, 110, 185), emissive: emi };
  }

  // Build full shared material dictionary (uploads lazily to WebGL2 in renderer)
  TextureStudio.createMaterialLibrary = () => {
    const flatNormal = solidCanvas(128, 128, 255);
    const black = solidCanvas(0, 0, 0);
    const clearUV = solidCanvas(0, 0, 0, 0);

    const wrap = (def, extra = {}) => ({
      albedo: def.albedo || solidCanvas(200, 200, 200),
      normal: def.normal || flatNormal,
      orm: def.orm || solidCanvas(245, 160, 0),
      emissive: def.emissive || black,
      uv: def.uv || clearUV,
      roughnessMul: extra.roughnessMul !== undefined ? extra.roughnessMul : 1.0,
      metallicMul: extra.metallicMul !== undefined ? extra.metallicMul : 1.0,
      emissiveTint: extra.emissiveTint || [1, 1, 1],
      emissiveStrength: extra.emissiveStrength !== undefined ? extra.emissiveStrength : (def.emissive ? 1.4 : 0.0),
      normalStrength: extra.normalStrength !== undefined ? extra.normalStrength : 1.0,
      tint: extra.tint || [1, 1, 1, 1],
    });

    return {
      // Wood & Study Materials
      oakFloor: wrap(genWoodMaterial({ base: [88, 52, 28], dark: [42, 20, 10], planks: 6, roughness: 118, seed: 11 })),
      mahogany: wrap(genWoodMaterial({ base: [64, 28, 18], dark: [28, 10, 6], planks: 4, roughness: 96, seed: 22 })),
      walnutDesk: wrap(genWoodMaterial({ base: [74, 42, 24], dark: [36, 18, 9], planks: 5, roughness: 88, seed: 33 })),
      wallpaper: wrap(genWallpaperMaterial()),
      plasterCeiling: wrap(genStoneMarbleMaterial({ base: [34, 32, 30], vein: [52, 48, 44], roughness: 215, seed: 44 })),
      orientalRug: wrap(genRugMaterial()),

      // Metals & Hardware
      brass: wrap(genMetalMaterial({ base: [212, 168, 78], roughness: 62, metallic: 242, seed: 55 })),
      antiqueBronze: wrap(genMetalMaterial({ base: [138, 106, 62], roughness: 98, metallic: 225, seed: 56 })),
      darkIron: wrap(genMetalMaterial({ base: [56, 60, 68], roughness: 122, metallic: 215, seed: 57 })),
      brushedSteel: wrap(genMetalMaterial({ base: [182, 194, 204], roughness: 68, metallic: 235, seed: 58 })),
      rivetedSteel: wrap(genMetalMaterial({ base: [74, 84, 96], roughness: 108, metallic: 220, rivets: true, seed: 59 })),
      mirrorGlass: wrap(genMetalMaterial({ base: [220, 242, 255], roughness: 18, metallic: 252, seed: 60 })),

      // Level 2 Lab Materials
      labTileFloor: wrap(genLabTileMaterial({ grid: 4, base: [168, 186, 196], grout: [58, 72, 82], roughness: 58, seed: 61 })),
      labWallPanel: wrap(genLabTileMaterial({ grid: 2, base: [195, 208, 216], grout: [82, 96, 106], roughness: 118, seed: 62 })),
      labBenchTop: wrap(genStoneMarbleMaterial({ base: [34, 42, 48], vein: [58, 72, 80], roughness: 72, seed: 63 })),
      cryoFrost: wrap({
        albedo: solidCanvas(128, 224, 245),
        orm: solidCanvas(250, 42, 25),
        emissive: solidCanvas(40, 175, 220),
      }, { emissiveStrength: 1.15 }),
      cyanFilter: wrap({
        albedo: solidCanvas(60, 240, 255),
        orm: solidCanvas(255, 25, 40),
        emissive: solidCanvas(35, 220, 255),
      }, { emissiveStrength: 1.85 }),

      // Level 3 Observatory Materials
      marbleFloor: wrap(genStoneMarbleMaterial({ base: [28, 34, 52], vein: [175, 152, 104], roughness: 52, seed: 71 })),
      stoneWall: wrap(genStoneMarbleMaterial({ base: [42, 46, 58], vein: [76, 82, 98], roughness: 172, blocks: true, seed: 72 })),
      whiteMarble: wrap(genStoneMarbleMaterial({ base: [204, 198, 186], vein: [132, 128, 122], roughness: 66, seed: 73 })),
      velvetDrape: wrap(genStoneMarbleMaterial({ base: [62, 16, 36], vein: [98, 24, 52], roughness: 235, seed: 74 })),
      starDome: wrap(genStarDomeMaterial(), { emissiveStrength: 1.45 }),

      // Level 4 Bunker Core Materials
      bunkerFloor: wrap(genMetalMaterial({ base: [48, 54, 62], roughness: 108, metallic: 195, rivets: true, seed: 81 })),
      hazardStripe: wrap(genHazardMaterial()),
      serverRack: wrap(genServerRackMaterial(), { emissiveStrength: 1.85 }),

      // Emissives & Indicators
      warmGlow: wrap({ albedo: solidCanvas(255, 232, 175), emissive: solidCanvas(255, 210, 130), orm: solidCanvas(255, 40, 0) }, { emissiveStrength: 2.6 }),
      fireGlow: wrap({ albedo: solidCanvas(255, 132, 44), emissive: solidCanvas(255, 98, 24), orm: solidCanvas(255, 120, 0) }, { emissiveStrength: 3.2 }),
      coolGlow: wrap({ albedo: solidCanvas(210, 246, 255), emissive: solidCanvas(170, 234, 255), orm: solidCanvas(255, 30, 0) }, { emissiveStrength: 2.8 }),
      redGlow: wrap({ albedo: solidCanvas(255, 62, 54), emissive: solidCanvas(255, 42, 34), orm: solidCanvas(255, 40, 0) }, { emissiveStrength: 3.1 }),
      greenGlow: wrap({ albedo: solidCanvas(68, 255, 136), emissive: solidCanvas(42, 245, 118), orm: solidCanvas(255, 40, 0) }, { emissiveStrength: 3.0 }),
      coreGlow: wrap({ albedo: solidCanvas(96, 240, 255), emissive: solidCanvas(54, 224, 255), orm: solidCanvas(255, 25, 40) }, { emissiveStrength: 3.4 }),
      goldGlow: wrap({ albedo: solidCanvas(255, 214, 112), emissive: solidCanvas(255, 184, 68), orm: solidCanvas(255, 35, 180) }, { emissiveStrength: 2.7 }),
      blueVial: wrap({ albedo: solidCanvas(55, 140, 255), emissive: solidCanvas(45, 120, 255), orm: solidCanvas(255, 25, 0) }, { emissiveStrength: 2.2 }),
      greenVial: wrap({ albedo: solidCanvas(52, 225, 122), emissive: solidCanvas(40, 210, 108), orm: solidCanvas(255, 25, 0) }, { emissiveStrength: 2.2 }),
      yellowVial: wrap({ albedo: solidCanvas(255, 212, 58), emissive: solidCanvas(245, 198, 42), orm: solidCanvas(255, 25, 0) }, { emissiveStrength: 2.2 }),
      redVial: wrap({ albedo: solidCanvas(255, 72, 72), emissive: solidCanvas(245, 58, 58), orm: solidCanvas(255, 25, 0) }, { emissiveStrength: 2.2 }),
      emeraldGlass: wrap({ albedo: solidCanvas(26, 118, 68), emissive: solidCanvas(24, 138, 72), orm: solidCanvas(255, 38, 10) }, { emissiveStrength: 1.55 }),

      // Leather Books & Parchment
      bookCrimson: wrap(genWoodMaterial({ base: [112, 24, 28], dark: [52, 10, 12], planks: 2, roughness: 155, seed: 91 })),
      bookNavy: wrap(genWoodMaterial({ base: [24, 42, 78], dark: [12, 20, 40], planks: 2, roughness: 155, seed: 92 })),
      bookOlive: wrap(genWoodMaterial({ base: [44, 68, 42], dark: [22, 34, 20], planks: 2, roughness: 155, seed: 93 })),
      parchment: wrap(genStoneMarbleMaterial({ base: [218, 200, 162], vein: [176, 152, 112], roughness: 210, seed: 94 })),

      // Bespoke Storytelling Paintings & UV Clues
      paintingDawn: wrap(genPaintingMaterial('dawn')),
      paintingEclipse: wrap(genPaintingMaterial('eclipse')),
      paintingNocturne: wrap(genPaintingMaterial('nocturne')),
      clockFace: wrap(genClockFaceMaterial()),
      mantlePlaque: wrap(genUVCluePlaque(
        'THE MERIDIAN HEARTH',
        '"At the Tenth Hour, the Pendulum\nholds the Sanctum\'s breath."',
        '⌛ = 6\nSAFE DIGIT IV',
        '#2a2016', '#e0c280', '#48f8ff'
      )),
      blotterUV: wrap(genUVCluePlaque(
        'VANCE LEDGER BLOTTER',
        'Meridian Calibration — 1968\nInspect with 365nm UV Lens',
        'VAULT ORDER:\n☀  ☾  ⚙  ⌛',
        '#193024', '#b8cbb8', '#52f8ff'
      )),
      labWhiteboard: wrap(genLabWhiteboardMaterial()),
      crtScreen: wrap(genCRTScreenMaterial('VANCE-OS 1968')),
      obsFriezeUV: wrap(genUVCluePlaque(
        'HARMONIC ARCH',
        'Play the Four Celestial Pipes\nin the sequence revealed by UV',
        'CHORD: I - V - III - IV\n(C - A - E - G)',
        '#252a38', '#d9c48c', '#68f6ff'
      )),
      coreCluePlaque: wrap(genUVCluePlaque(
        'MERIDIAN MASTER OVERRIDE',
        'D1 = 2×D4  |  D2+D3 = 8\nD3 - D1 = 3  |  SUM = 14',
        'UV CONFIRM:\nD2 IS SMALLEST (1)',
        '#1a222b', '#98d8f0', '#48ffbe'
      )),
    };
  };

  TextureStudio.genUVCluePlaque = genUVCluePlaque;
  global.TextureStudio = TextureStudio;
})(typeof window !== 'undefined' ? window : globalThis);
