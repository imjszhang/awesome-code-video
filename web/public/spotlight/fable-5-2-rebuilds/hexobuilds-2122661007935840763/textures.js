(function (global) {
  'use strict';

  const Cozy = (global.CozyCorner = global.CozyCorner || {});

  // Deterministic PRNG (Mulberry32)
  function createRng(seed) {
    let a = seed >>> 0;
    return function next() {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function clamp(v, min, max) {
    return Math.max(min, Math.min(max, v));
  }

  function smoothstep(edge0, edge1, x) {
    const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
    return t * t * (3 - 2 * t);
  }

  function mixColor(c1, c2, t) {
    return [
      Math.round(lerp(c1[0], c2[0], t)),
      Math.round(lerp(c1[1], c2[1], t)),
      Math.round(lerp(c1[2], c2[2], t)),
    ];
  }

  function rgb(c, a) {
    if (a === undefined) return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
    return `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;
  }

  function makeCanvas(w, h) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    return c;
  }

  // Build procedural painterly patterns once on initialization
  function createTextures(ctx) {
    const rng = createRng(42071);

    // 1. Warm Plaster / Wall Tooth
    const plasterCanvas = makeCanvas(160, 160);
    const pctx = plasterCanvas.getContext('2d');
    pctx.clearRect(0, 0, 160, 160);
    for (let i = 0; i < 60; i++) {
      const x = rng() * 160;
      const y = rng() * 160;
      const r = 14 + rng() * 34;
      const bright = rng() > 0.5;
      const g = pctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, bright ? 'rgba(255, 232, 200, 0.035)' : 'rgba(34, 20, 14, 0.04)');
      g.addColorStop(1, 'rgba(0,0,0,0)');
      pctx.fillStyle = g;
      pctx.fillRect(x - r, y - r, r * 2, r * 2);
    }
    for (let i = 0; i < 1600; i++) {
      const x = rng() * 160;
      const y = rng() * 160;
      pctx.fillStyle = rng() > 0.5 ? 'rgba(255, 240, 215, 0.045)' : 'rgba(28, 16, 10, 0.05)';
      pctx.fillRect(x, y, 1.3, 1.3);
    }

    // 2. Walnut Wood Grain (horizontal)
    const woodCanvas = makeCanvas(256, 128);
    const wctx = woodCanvas.getContext('2d');
    wctx.clearRect(0, 0, 256, 128);
    for (let y = 0; y < 128; y += 2) {
      const alpha = 0.03 + rng() * 0.06;
      wctx.strokeStyle = rng() > 0.45 ? `rgba(24, 12, 6, ${alpha})` : `rgba(180, 122, 72, ${alpha * 0.7})`;
      wctx.lineWidth = 0.8 + rng() * 1.4;
      wctx.beginPath();
      wctx.moveTo(0, y);
      const wave = (rng() - 0.5) * 3.5;
      wctx.bezierCurveTo(85, y + wave, 170, y - wave, 256, y);
      wctx.stroke();
    }

    // 3. Soft Velvet / Woven Upholstery Nap
    const velvetCanvas = makeCanvas(64, 64);
    const vctx = velvetCanvas.getContext('2d');
    for (let x = 0; x < 64; x += 3) {
      vctx.fillStyle = x % 6 === 0 ? 'rgba(255, 224, 185, 0.035)' : 'rgba(25, 10, 6, 0.05)';
      vctx.fillRect(x, 0, 1.5, 64);
    }
    for (let i = 0; i < 260; i++) {
      vctx.fillStyle = rng() > 0.5 ? 'rgba(255, 235, 210, 0.03)' : 'rgba(24, 10, 6, 0.04)';
      vctx.fillRect(rng() * 64, rng() * 64, 1.5, 1.5);
    }

    // 4. Chunky Knit Throw Pattern
    const knitCanvas = makeCanvas(28, 28);
    const kctx = knitCanvas.getContext('2d');
    kctx.strokeStyle = 'rgba(130, 96, 68, 0.2)';
    kctx.lineWidth = 1.6;
    kctx.lineCap = 'round';
    for (let row = 0; row < 28; row += 7) {
      for (let col = 0; col < 28; col += 14) {
        kctx.beginPath();
        kctx.moveTo(col + 2, row + 1);
        kctx.lineTo(col + 7, row + 6);
        kctx.lineTo(col + 12, row + 1);
        kctx.stroke();
      }
    }
    kctx.strokeStyle = 'rgba(255, 248, 232, 0.25)';
    kctx.lineWidth = 1.1;
    for (let row = 0; row < 28; row += 7) {
      for (let col = 0; col < 28; col += 14) {
        kctx.beginPath();
        kctx.moveTo(col + 3, row + 1);
        kctx.lineTo(col + 7, row + 5);
        kctx.stroke();
      }
    }

    // 5. Fine Paper / Analog Film Grain Overlay
    const grainCanvas = makeCanvas(180, 180);
    const gctx = grainCanvas.getContext('2d');
    const img = gctx.createImageData(180, 180);
    const data = img.data;
    for (let i = 0; i < data.length; i += 4) {
      const v = rng() > 0.5 ? 255 : 22;
      data[i] = v;
      data[i + 1] = v > 100 ? 242 : 16;
      data[i + 2] = v > 100 ? 220 : 12;
      data[i + 3] = Math.floor(rng() * 14);
    }
    gctx.putImageData(img, 0, 0);

    return {
      plaster: ctx.createPattern(plasterCanvas, 'repeat'),
      wood: ctx.createPattern(woodCanvas, 'repeat'),
      velvet: ctx.createPattern(velvetCanvas, 'repeat'),
      knit: ctx.createPattern(knitCanvas, 'repeat'),
      grain: ctx.createPattern(grainCanvas, 'repeat'),
    };
  }

  // Curated warm literary book spine palette
  const BOOK_PALETTE = [
    '#7c2f29', // oxblood cloth
    '#9d4832', // burnt terracotta
    '#345143', // deep forest moss
    '#4d6352', // muted sage linen
    '#2d4354', // faded slate navy
    '#b8823c', // warm honey ochre
    '#d9c6a3', // cream vellum
    '#633a44', // dusty plum
    '#523526', // chestnut leather
    '#8c5a37', // cognac suede
    '#3f4d5e', // twilight blue cloth
    '#c69a6b', // biscuit buckram
    '#6d5b42', // olive umber
    '#a6634b', // clay rust
    '#3b312d', // espresso linen
  ];

  // Generate richly varied books & shelf curios for the 2-bay, 5-row built-in bookcase
  function generateBookshelfLayout() {
    const rng = createRng(98123);
    const bays = [
      { x: 856, w: 282 },
      { x: 1158, w: 282 },
    ];
    // 5 shelves from top to bottom
    const shelfBottoms = [212, 306, 400, 494, 588];
    const shelfHeights = [82, 82, 82, 82, 82];

    const compartments = [];

    for (let row = 0; row < shelfBottoms.length; row++) {
      for (let bayIdx = 0; bayIdx < bays.length; bayIdx++) {
        const bay = bays[bayIdx];
        const bottomY = shelfBottoms[row];
        const maxH = shelfHeights[row];
        const items = [];
        let cursor = bay.x + 8;
        const endX = bay.x + bay.w - 8;

        // Place curated decorative objects in specific compartments for breathing room & charm
        let curioSlot = null;
        if (row === 0 && bayIdx === 0) curioSlot = { type: 'pothos', x: bay.x + 28, w: 54 };
        if (row === 1 && bayIdx === 1) curioSlot = { type: 'globe', x: bay.x + 188, w: 62 };
        if (row === 2 && bayIdx === 0) curioSlot = { type: 'vase', x: bay.x + 196, w: 50 };
        if (row === 3 && bayIdx === 1) curioSlot = { type: 'hourglass', x: bay.x + 42, w: 46 };
        if (row === 4 && bayIdx === 1) curioSlot = { type: 'basket', x: bay.x + 152, w: 112 };

        while (cursor < endX - 18) {
          // Insert curio if cursor reaches its slot
          if (curioSlot && !curioSlot.placed && cursor >= curioSlot.x - 14) {
            items.push({
              kind: 'curio',
              type: curioSlot.type,
              x: Math.max(cursor + 4, curioSlot.x),
              y: bottomY,
              w: curioSlot.w,
            });
            cursor = Math.max(cursor + 4, curioSlot.x) + curioSlot.w + 8;
            curioSlot.placed = true;
            continue;
          }

          // Small chance of a charming horizontal stack of 3 books
          if (rng() < 0.14 && endX - cursor > 74 && (!curioSlot || curioSlot.placed || curioSlot.x - cursor > 76)) {
            const stackW = 54 + rng() * 18;
            const count = 2 + Math.floor(rng() * 3);
            const stackBooks = [];
            let sy = bottomY;
            for (let s = 0; s < count; s++) {
              const bh = 9 + rng() * 5;
              const bw = stackW - s * (2 + rng() * 3);
              sy -= bh;
              stackBooks.push({
                x: cursor + (stackW - bw) * 0.5 + (rng() - 0.5) * 3,
                y: sy,
                w: bw,
                h: bh,
                color: BOOK_PALETTE[Math.floor(rng() * BOOK_PALETTE.length)],
                accent: rng() > 0.45,
              });
            }
            items.push({ kind: 'stack', books: stackBooks });
            cursor += stackW + 6;
            continue;
          }

          // Occasional subtle gap + leaning book
          const nextCurioDist = curioSlot && !curioSlot.placed ? curioSlot.x - cursor : endX - cursor;
          if (nextCurioDist < 16) {
            cursor += Math.max(4, nextCurioDist);
            continue;
          }

          const w = 10 + rng() * 14;
          if (cursor + w > endX) break;
          const h = Math.min(maxH - 6, 46 + rng() * 31);
          const color = BOOK_PALETTE[Math.floor(rng() * BOOK_PALETTE.length)];
          const hasGoldBands = rng() < 0.55;
          const hasLabel = rng() < 0.28;
          const bandStyle = Math.floor(rng() * 3);

          // Check if book can lean slightly at end of a group
          let tilt = 0;
          if (rng() < 0.08 && nextCurioDist > w + 18 && endX - (cursor + w) > 20) {
            tilt = (rng() > 0.5 ? 1 : -1) * (0.1 + rng() * 0.12);
          }

          items.push({
            kind: 'book',
            x: cursor,
            y: bottomY - h,
            w,
            h,
            color,
            hasGoldBands,
            hasLabel,
            bandStyle,
            tilt,
            shade: 0.85 + rng() * 0.3,
          });

          cursor += w + (tilt !== 0 ? 11 : 1.2 + rng() * 1.6);
        }

        compartments.push({ row, bayIdx, bottomY, x: bay.x, w: bay.w, items });
      }
    }

    return { bays, shelfBottoms, compartments };
  }

  // Generate stars outside the window for twilight / night
  function generateStars(count) {
    const rng = createRng(7719);
    const stars = [];
    for (let i = 0; i < count; i++) {
      stars.push({
        x: 42 + rng() * 380,
        y: 88 + rng() * 270,
        r: 0.7 + rng() * 1.4,
        phase: rng() * Math.PI * 2,
        speed: 0.8 + rng() * 1.8,
        tint: rng() > 0.7 ? '#ffe5be' : '#dce8ff',
      });
    }
    return stars;
  }

  // Generate drifting sunlit dust motes
  function generateDustMotes(count) {
    const rng = createRng(33109);
    const motes = [];
    for (let i = 0; i < count; i++) {
      motes.push({
        x: 110 + rng() * 1240,
        y: 130 + rng() * 680,
        r: 0.9 + rng() * 2.1,
        vx: 4 + rng() * 9,
        vy: -3 + rng() * 6,
        phase: rng() * Math.PI * 2,
        amp: 8 + rng() * 20,
        alpha: 0.35 + rng() * 0.65,
      });
    }
    return motes;
  }

  // Curated warm literary whispers for page turns
  const READING_QUOTES = [
    {
      quote: '“There is no frigate like a book to take us lands away, nor any coursers like a page of prancing poetry.”',
      author: 'Emily Dickinson',
    },
    {
      quote: '“A room without books is like a body without a soul—and a room with lamplight and books is a quiet harbor.”',
      author: 'Evening Marginalia',
    },
    {
      quote: '“Keep a small fire burning; however small, however hidden, the evening grows kinder around warm light.”',
      author: 'Cormac McCarthy · adapted',
    },
    {
      quote: '“Some books leave us free, and some books make us free—especially when the tea is still warm beside the lamp.”',
      author: 'Ralph Waldo Emerson · adapted',
    },
    {
      quote: '“At dusk the walls turn amber, the kettle sighs, and every unread chapter waits with patient gold.”',
      author: 'Notebook of Quiet Hours',
    },
    {
      quote: '“One cannot think well, love well, sleep well, if one has not lingered by a window as evening settles in.”',
      author: 'Virginia Woolf · inspired',
    },
    {
      quote: '“Rain on the panes, wool over the knees, and the soft turn of paper—there is no sweeter luxury on earth.”',
      author: 'Reading Corner Almanac',
    },
  ];

  Cozy.createRng = createRng;
  Cozy.lerp = lerp;
  Cozy.clamp = clamp;
  Cozy.smoothstep = smoothstep;
  Cozy.mixColor = mixColor;
  Cozy.rgb = rgb;
  Cozy.createTextures = createTextures;
  Cozy.generateBookshelfLayout = generateBookshelfLayout;
  Cozy.generateStars = generateStars;
  Cozy.generateDustMotes = generateDustMotes;
  Cozy.READING_QUOTES = READING_QUOTES;
})(window);
