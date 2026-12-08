/* ==========================================================================
   AETHER — WebGL2 HDR Multi-Scale Universe Rendering Engine
   ========================================================================== */

window.AetherRenderer = (function () {
  'use strict';

  const { Vec3, Mat4, createRNG, gaussian, kelvinToRGB, clamp } = window.AetherMath;
  const S = window.AetherShaders;

  function compileShader(gl, type, src, label) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const log = gl.getShaderInfoLog(sh);
      console.error(`[AETHER Shader Error] ${label}:`, log);
      throw new Error(`Shader compile failed (${label}): ${log}`);
    }
    return sh;
  }

  function createProgram(gl, vsSrc, fsSrc, label) {
    const vs = compileShader(gl, gl.VERTEX_SHADER, vsSrc, `${label} VS`);
    const fs = compileShader(gl, gl.FRAGMENT_SHADER, fsSrc, `${label} FS`);
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      const log = gl.getProgramInfoLog(prog);
      console.error(`[AETHER Program Link Error] ${label}:`, log);
      throw new Error(`Program link failed (${label}): ${log}`);
    }
    gl.deleteShader(vs);
    gl.deleteShader(fs);

    // Cache uniform locations lazily
    const uCache = Object.create(null);
    return {
      prog,
      use() {
        gl.useProgram(prog);
      },
      u(name) {
        if (!(name in uCache)) {
          uCache[name] = gl.getUniformLocation(prog, name);
        }
        return uCache[name];
      },
    };
  }

  // Procedural UV Sphere Mesh (smooth poles, unit radius)
  function createSphereMesh(gl, stacks, slices) {
    const verts = [];
    const indices = [];
    for (let i = 0; i <= stacks; i++) {
      const v = i / stacks;
      const phi = v * Math.PI;
      const sinP = Math.sin(phi);
      const cosP = Math.cos(phi);
      for (let j = 0; j <= slices; j++) {
        const u = j / slices;
        const theta = u * Math.PI * 2;
        const x = sinP * Math.cos(theta);
        const y = cosP;
        const z = sinP * Math.sin(theta);
        // pos (3) + normal (3)
        verts.push(x, y, z, x, y, z);
      }
    }
    for (let i = 0; i < stacks; i++) {
      for (let j = 0; j < slices; j++) {
        const a = i * (slices + 1) + j;
        const b = a + slices + 1;
        indices.push(a, b, a + 1, b, b + 1, a + 1);
      }
    }

    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 24, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 24, 12);

    const ibo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    return { vao, count: indices.length };
  }

  // Planetary Ring Annulus Mesh (unit outer radius, innerRatio = inner/outer)
  function createRingMesh(gl, segments, innerRatio) {
    const verts = [];
    const indices = [];
    for (let i = 0; i <= segments; i++) {
      const t = (i / segments) * Math.PI * 2;
      const c = Math.cos(t);
      const s = Math.sin(t);
      // Inner vertex (uv.x = 0)
      verts.push(c * innerRatio, 0, s * innerRatio, 0, i / segments);
      // Outer vertex (uv.x = 1)
      verts.push(c, 0, s, 1, i / segments);
    }
    for (let i = 0; i < segments; i++) {
      const a = i * 2;
      indices.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
    }
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 20, 12);

    const ibo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    return { vao, count: indices.length };
  }

  // Subdivided Spacetime Curvature Grid Mesh
  function createGridMesh(gl, divs, halfSize) {
    const verts = new Float32Array((divs + 1) * (divs + 1) * 2);
    let ptr = 0;
    for (let iz = 0; iz <= divs; iz++) {
      const z = (iz / divs) * 2 * halfSize - halfSize;
      for (let ix = 0; ix <= divs; ix++) {
        const x = (ix / divs) * 2 * halfSize - halfSize;
        verts[ptr++] = x;
        verts[ptr++] = z;
      }
    }
    const indices = new Uint32Array(divs * divs * 6);
    let idx = 0;
    const stride = divs + 1;
    for (let iz = 0; iz < divs; iz++) {
      for (let ix = 0; ix < divs; ix++) {
        const a = iz * stride + ix;
        const b = a + stride;
        indices[idx++] = a;
        indices[idx++] = b;
        indices[idx++] = a + 1;
        indices[idx++] = b;
        indices[idx++] = b + 1;
        indices[idx++] = a + 1;
      }
    }
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0);

    const ibo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    gl.bindVertexArray(null);
    return { vao, count: indices.length };
  }

  // Billboard Quad (-1..1)
  function createQuadMesh(gl) {
    const verts = new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]);
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, verts, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0);
    gl.bindVertexArray(null);
    return { vao };
  }

  // Comet Tail Strip Mesh (20 segments along tail)
  function createCometTailMesh(gl, segs) {
    const verts = [];
    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      verts.push(t, -1, t, 1);
    }
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0);
    gl.bindVertexArray(null);
    return { vao, count: (segs + 1) * 2 };
  }

  // 120,000-Star Barred Spiral Galaxy + Andromeda Companion GPU Dataset
  function createGalaxyDataset(gl) {
    const rng = createRNG(20261205);
    const PRIMARY_STARS = 85000;
    const COMPANION_STARS = 35000;
    const TOTAL_STARS = PRIMARY_STARS + COMPANION_STARS;
    const starData = new Float32Array(TOTAL_STARS * 8); // 4 orbital + 4 style

    function populateGalaxyStars(offset, count, galaxyId, armCount, maxR) {
      for (let i = 0; i < count; i++) {
        const p = (offset + i) * 8;
        const u = rng();
        let r, angle, h, kelvin, size, brightness;

        if (u < 0.24) {
          // Luminous central barred bulge (warm population-II giants)
          r = Math.abs(gaussian(rng)) * (maxR * 0.13);
          const barAngle = rng() * Math.PI * 2;
          // Elongate slightly along galactic bar axis
          const bx = Math.cos(barAngle) * r * 1.48;
          const bz = Math.sin(barAngle) * r * 0.72;
          r = Math.hypot(bx, bz);
          angle = Math.atan2(bz, bx);
          h = gaussian(rng) * (0.45 + 1.35 * Math.exp(-r * 0.28));
          kelvin = 3900 + rng() * 2600;
          size = 0.75 + Math.pow(rng(), 2.8) * 1.9;
          brightness = 0.75 + Math.exp(-r * 0.35) * 1.45;
        } else if (u < 0.89) {
          // Logarithmic Density-Wave Spiral Arms (young sapphire OB + golden disk stars)
          const arm = Math.floor(rng() * armCount);
          const t = Math.pow(rng(), 0.72);
          r = 2.0 + t * (maxR - 2.0);
          const wind = 2.75 * Math.log(1.0 + r * 0.36);
          const armSpread = (0.14 + 0.32 * t) * gaussian(rng);
          angle = (arm / armCount) * Math.PI * 2 + wind + armSpread;
          const diskThick = 0.22 + 0.55 * Math.exp(-r * 0.12);
          h = gaussian(rng) * diskThick;

          // Stars closer to arm spine are hotter, younger blue-white O/B giants!
          const spineProx = Math.exp(-armSpread * armSpread * 9.0);
          const isOB = rng() < 0.32 * spineProx;
          kelvin = isOB ? 11500 + rng() * 14000 : 4200 + rng() * 4400;
          size = isOB ? 1.1 + Math.pow(rng(), 2.0) * 2.4 : 0.65 + Math.pow(rng(), 3.0) * 1.4;
          brightness = isOB ? 1.35 + rng() * 0.9 : 0.52 + rng() * 0.65;
        } else {
          // Outer Galactic Halo & Globular Clusters
          const isGlobular = rng() < 0.35;
          if (isGlobular) {
            const cIdx = Math.floor(rng() * 10);
            const cAng = cIdx * 2.39996;
            const cR = 7.0 + (cIdx % 5) * 4.5;
            const cx = Math.cos(cAng) * cR + gaussian(rng) * 0.45;
            const cz = Math.sin(cAng) * cR + gaussian(rng) * 0.45;
            r = Math.hypot(cx, cz);
            angle = Math.atan2(cz, cx);
            h = ((cIdx % 2 === 0 ? 1 : -1) * (3.2 + (cIdx % 3) * 1.8)) + gaussian(rng) * 0.45;
            kelvin = 4500 + rng() * 1800;
            size = 0.8 + rng() * 0.9;
            brightness = 0.9;
          } else {
            r = 4.0 + Math.pow(rng(), 0.6) * (maxR * 1.15);
            angle = rng() * Math.PI * 2;
            h = gaussian(rng) * (2.6 + r * 0.12);
            kelvin = 4600 + rng() * 3400;
            size = 0.55 + rng() * 0.95;
            brightness = 0.32 + rng() * 0.45;
          }
        }

        const rgb = kelvinToRGB(kelvin);
        starData[p + 0] = r;
        starData[p + 1] = angle;
        starData[p + 2] = h;
        starData[p + 3] = galaxyId;
        starData[p + 4] = rgb[0] * brightness;
        starData[p + 5] = rgb[1] * brightness;
        starData[p + 6] = rgb[2] * brightness;
        starData[p + 7] = size;
      }
    }

    populateGalaxyStars(0, PRIMARY_STARS, 0.0, 4, 34.0);
    populateGalaxyStars(PRIMARY_STARS, COMPANION_STARS, 1.0, 2, 26.0);

    const starVao = gl.createVertexArray();
    gl.bindVertexArray(starVao);
    const starVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, starVbo);
    gl.bufferData(gl.ARRAY_BUFFER, starData, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    // 1,600 Volumetric Galactic Nebula & H-II Emission Cloud Sprites along the arms
    const TOTAL_CLOUDS = 1600;
    const cloudData = new Float32Array(TOTAL_CLOUDS * 8);
    for (let i = 0; i < TOTAL_CLOUDS; i++) {
      const p = i * 8;
      const isComp = i >= 1150;
      const armCount = isComp ? 2 : 4;
      const maxR = isComp ? 24.0 : 32.0;
      const u = rng();

      let r, angle, h, col, size;
      if (u < 0.22) {
        // Warm luminous golden-peach core haze
        r = Math.abs(gaussian(rng)) * (maxR * 0.14);
        angle = rng() * Math.PI * 2;
        h = gaussian(rng) * 0.7;
        col = [1.05, 0.74, 0.42];
        size = 3.2 + rng() * 3.8;
      } else {
        const arm = Math.floor(rng() * armCount);
        const t = Math.pow(rng(), 0.78);
        r = 3.0 + t * (maxR - 3.5);
        const wind = 2.75 * Math.log(1.0 + r * 0.36);
        angle = (arm / armCount) * Math.PI * 2 + wind + gaussian(rng) * (0.16 + 0.18 * t);
        h = gaussian(rng) * 0.38;
        const pick = rng();
        if (pick < 0.44) {
          // H-alpha magenta/rose star-forming nebula knots
          col = [0.95, 0.22, 0.56];
        } else if (pick < 0.80) {
          // Ionized sapphire-cyan spiral arm glow
          col = [0.20, 0.56, 1.05];
        } else {
          // Violet-amber dust rim scatter
          col = [0.58, 0.30, 0.92];
        }
        size = 1.6 + rng() * 3.1;
      }

      cloudData[p + 0] = r;
      cloudData[p + 1] = angle;
      cloudData[p + 2] = h;
      cloudData[p + 3] = isComp ? 1.0 : 0.0;
      cloudData[p + 4] = col[0];
      cloudData[p + 5] = col[1];
      cloudData[p + 6] = col[2];
      cloudData[p + 7] = size;
    }

    const cloudVao = gl.createVertexArray();
    gl.bindVertexArray(cloudVao);
    const cloudVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, cloudVbo);
    gl.bufferData(gl.ARRAY_BUFFER, cloudData, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    // 900 Dark Interstellar Dust Lane Clouds hugging the concave inner shock edges of spiral arms
    const TOTAL_DUST = 900;
    const dustData = new Float32Array(TOTAL_DUST * 8);
    for (let i = 0; i < TOTAL_DUST; i++) {
      const p = i * 8;
      const isComp = i >= 680;
      const armCount = isComp ? 2 : 4;
      const maxR = isComp ? 22.0 : 30.0;
      const arm = Math.floor(rng() * armCount);
      const t = Math.pow(rng(), 0.85);
      const r = 2.6 + t * (maxR - 3.0);
      const wind = 2.75 * Math.log(1.0 + r * 0.36);
      const angle = (arm / armCount) * Math.PI * 2 + wind - 0.16 + gaussian(rng) * 0.11;
      const h = gaussian(rng) * 0.22;
      dustData[p + 0] = r;
      dustData[p + 1] = angle;
      dustData[p + 2] = h;
      dustData[p + 3] = isComp ? 1.0 : 0.0;
      dustData[p + 4] = 0.015;
      dustData[p + 5] = 0.008;
      dustData[p + 6] = 0.016;
      dustData[p + 7] = 1.9 + rng() * 2.6;
    }

    const dustVao = gl.createVertexArray();
    gl.bindVertexArray(dustVao);
    const dustVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, dustVbo);
    gl.bufferData(gl.ARRAY_BUFFER, dustData, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 32, 16);
    gl.bindVertexArray(null);

    return {
      starVao,
      starCount: TOTAL_STARS,
      cloudVao,
      cloudCount: TOTAL_CLOUDS,
      dustVao,
      dustCount: TOTAL_DUST,
    };
  }

  // 45,000 Cosmic Web Filament Galaxies sampled strictly on 3D gyroid filament ridges
  function createCosmicWebDataset(gl) {
    const rng = createRNG(993711);
    const COUNT = 45000;
    const data = new Float32Array(COUNT * 7); // pos(3) + rgb(3) + size(1)

    function gyroidJS(x, y, z) {
      return Math.sin(x) * Math.cos(y) + Math.sin(y) * Math.cos(z) + Math.sin(z) * Math.cos(x);
    }

    let generated = 0;
    let guard = 0;
    const MAX_R = 138.0;

    while (generated < COUNT && guard < COUNT * 18) {
      guard++;
      // Random point inside cosmic sphere
      const x = (rng() * 2 - 1) * MAX_R;
      const y = (rng() * 2 - 1) * MAX_R;
      const z = (rng() * 2 - 1) * MAX_R;
      const rad = Math.hypot(x, y, z);
      if (rad > MAX_R) continue;

      // Exact same coordinate scale as COSMIC_WEB_BG_FS (uCamPos * 0.085, q = p * 0.46)
      const qx = x * 0.085 * 0.46;
      const qy = y * 0.085 * 0.46;
      const qz = z * 0.085 * 0.46;

      const g1 = Math.abs(gyroidJS(qx + 0.4, qy + 0.8, qz + 1.2));
      const g2 = Math.abs(gyroidJS(qx * 1.95 - g1 * 0.55, qy * 1.95 - g1 * 0.55, qz * 1.95 - g1 * 0.55));
      const ridge = Math.pow(Math.max(0, 1.0 - g1 * 0.72), 3.6) * Math.pow(Math.max(0, 1.0 - g2 * 0.52), 1.6);

      // Keep galaxies concentrated tightly on filaments & dense supercluster nodes, leaving authentic voids!
      if (rng() > ridge * 3.8 + 0.008) continue;

      const p = generated * 7;
      const isNode = ridge > 0.36;
      const redshift = clamp(rad / MAX_R, 0, 1);

      let rCol, gCol, bCol, sz;
      if (isNode) {
        // Luminous golden-white & peach elliptical superclusters at filament intersections
        rCol = 1.25 + rng() * 0.35;
        gCol = 0.92 + rng() * 0.25;
        bCol = 0.62 + rng() * 0.35;
        sz = 1.5 + Math.pow(rng(), 2.0) * 3.2;
      } else {
        // Blue-violet spiral galaxies streaming along filament strands, slightly redshifted at distance
        rCol = 0.38 + redshift * 0.58 + rng() * 0.18;
        gCol = 0.55 + (1.0 - redshift) * 0.25 + rng() * 0.15;
        bCol = 1.15 - redshift * 0.28 + rng() * 0.25;
        sz = 0.75 + Math.pow(rng(), 2.4) * 1.8;
      }

      data[p + 0] = x;
      data[p + 1] = y;
      data[p + 2] = z;
      data[p + 3] = rCol;
      data[p + 4] = gCol;
      data[p + 5] = bCol;
      data[p + 6] = sz;
      generated++;
    }

    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, data.subarray(0, generated * 7), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 28, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 28, 12);
    gl.bindVertexArray(null);

    return { vao, count: generated };
  }

  // 2,400 Asteroid Belt Bodies orbiting between Ares (22) and Aurelia Major (36.2)
  function createAsteroidBeltDataset(gl) {
    const rng = createRNG(44201);
    const COUNT = 2400;
    const data = new Float32Array(COUNT * 7);
    for (let i = 0; i < COUNT; i++) {
      const p = i * 7;
      const r = 25.2 + rng() * 5.8 + gaussian(rng) * 0.65;
      const ang = rng() * Math.PI * 2;
      const y = gaussian(rng) * 0.72;
      const sz = 0.8 + Math.pow(rng(), 2.6) * 2.2;
      const shade = 0.45 + rng() * 0.42;
      data[p + 0] = r;
      data[p + 1] = ang;
      data[p + 2] = y;
      data[p + 3] = sz;
      data[p + 4] = shade * 1.05;
      data[p + 5] = shade * 0.96;
      data[p + 6] = shade * 0.86;
    }
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 28, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 28, 16);
    gl.bindVertexArray(null);
    return { vao, count: COUNT };
  }

  function createRenderer(canvas) {
    const gl = canvas.getContext('webgl2', {
      antialias: false, // HDR post-pass handles tone-mapped output cleanly
      alpha: false,
      depth: true,
      powerPreference: 'high-performance',
    });

    if (!gl) return null;

    // Detect HDR floating-point render-target support (graceful fallback to RGBA8)
    const extColorFloat = gl.getExtension('EXT_color_buffer_float');
    const extColorHalf = gl.getExtension('EXT_color_buffer_half_float');
    const extHalfLinear = gl.getExtension('OES_texture_half_float_linear');
    let useHDR = !!(extColorFloat || extColorHalf);

    // Compile all shader programs
    const programs = {
      sky: createProgram(gl, S.FULLSCREEN_VS, S.SKY_FS, 'Sky'),
      blackhole: createProgram(gl, S.FULLSCREEN_VS, S.BLACKHOLE_FS, 'BlackHole'),
      nebula: createProgram(gl, S.FULLSCREEN_VS, S.NEBULA_FS, 'Nebula'),
      bigbang: createProgram(gl, S.FULLSCREEN_VS, S.BIGBANG_FS, 'BigBang'),
      cosmicWebBg: createProgram(gl, S.FULLSCREEN_VS, S.COSMIC_WEB_BG_FS, 'CosmicWebBg'),
      star: createProgram(gl, S.STAR_VS, S.STAR_FS, 'Star'),
      corona: createProgram(gl, S.CORONA_VS, S.CORONA_FS, 'Corona'),
      planet: createProgram(gl, S.PLANET_VS, S.PLANET_FS, 'Planet'),
      atmo: createProgram(gl, S.ATMO_VS, S.ATMO_FS, 'Atmo'),
      ring: createProgram(gl, S.RING_VS, S.RING_FS, 'Ring'),
      galaxyStar: createProgram(gl, S.GALAXY_STAR_VS, S.GALAXY_STAR_FS, 'GalaxyStar'),
      galaxyCloud: createProgram(gl, S.GALAXY_CLOUD_VS, S.GALAXY_CLOUD_FS, 'GalaxyCloud'),
      webGalaxy: createProgram(gl, S.WEB_GALAXY_VS, S.WEB_GALAXY_FS, 'WebGalaxy'),
      grid: createProgram(gl, S.GRID_VS, S.GRID_FS, 'SpacetimeGrid'),
      trail: createProgram(gl, S.TRAIL_VS, S.TRAIL_FS, 'Trail'),
      asteroid: createProgram(gl, S.ASTEROID_VS, S.ASTEROID_FS, 'Asteroid'),
      cometTail: createProgram(gl, S.COMET_TAIL_VS, S.COMET_TAIL_FS, 'CometTail'),
      supernova: createProgram(gl, S.SUPERNOVA_VS, S.SUPERNOVA_FS, 'Supernova'),
      brightPass: createProgram(gl, S.FULLSCREEN_VS, S.BRIGHT_PASS_FS, 'BrightPass'),
      blur: createProgram(gl, S.FULLSCREEN_VS, S.BLUR_FS, 'Blur'),
      composite: createProgram(gl, S.FULLSCREEN_VS, S.COMPOSITE_FS, 'Composite'),
    };

    // Build GPU Meshes & Cosmic Datasets
    const emptyVao = gl.createVertexArray();
    const sphereMesh = createSphereMesh(gl, 44, 64);
    const ringMesh = createRingMesh(gl, 128, 3.15 / 5.95);
    const gridMesh = createGridMesh(gl, 110, 68.0);
    const quadMesh = createQuadMesh(gl);
    const cometTailMesh = createCometTailMesh(gl, 24);
    const galaxyData = createGalaxyDataset(gl);
    const cosmicWebData = createCosmicWebDataset(gl);
    const asteroidData = createAsteroidBeltDataset(gl);

    // Dynamic orbital trail VBO/VAO
    const MAX_TRAIL_PTS = 200;
    const trailScratch = new Float32Array(MAX_TRAIL_PTS * 4);
    const trailVao = gl.createVertexArray();
    gl.bindVertexArray(trailVao);
    const trailVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, trailVbo);
    gl.bufferData(gl.ARRAY_BUFFER, trailScratch.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 1, gl.FLOAT, false, 16, 12);
    gl.bindVertexArray(null);

    // Reusable matrices & mass uniform array
    const projMat = Mat4.create();
    const viewMat = Mat4.create();
    const viewProjMat = Mat4.create();
    const modelMat = Mat4.create();
    const massArray = new Float32Array(12 * 4);

    // Framebuffer & Bloom Cascade Management
    let fbWidth = 1;
    let fbHeight = 1;
    let pixelRatio = 1;
    let sceneFbo = null;
    let bloomLevels = [];

    function createRenderTarget(w, h, withDepth, allowHDR) {
      const fbo = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);

      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      const internalFmt = allowHDR ? gl.RGBA16F : gl.RGBA8;
      const type = allowHDR ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE;
      gl.texImage2D(gl.TEXTURE_2D, 0, internalFmt, w, h, 0, gl.RGBA, type, null);
      // RGBA16F is guaranteed linearly filterable in WebGL2 core spec
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);

      let rbo = null;
      if (withDepth) {
        rbo = gl.createRenderbuffer();
        gl.bindRenderbuffer(gl.RENDERBUFFER, rbo);
        gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
        gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, rbo);
      }

      const status = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);

      if (status !== gl.FRAMEBUFFER_COMPLETE) {
        gl.deleteTexture(tex);
        if (rbo) gl.deleteRenderbuffer(rbo);
        gl.deleteFramebuffer(fbo);
        return null;
      }
      return { fbo, tex, rbo, w, h };
    }

    function destroyTarget(t) {
      if (!t) return;
      gl.deleteTexture(t.tex);
      if (t.rbo) gl.deleteRenderbuffer(t.rbo);
      gl.deleteFramebuffer(t.fbo);
    }

    function rebuildFramebuffers(w, h) {
      destroyTarget(sceneFbo);
      for (const lv of bloomLevels) {
        destroyTarget(lv.a);
        destroyTarget(lv.b);
      }
      bloomLevels = [];

      sceneFbo = createRenderTarget(w, h, true, useHDR);
      if (!sceneFbo && useHDR) {
        // Automatic graceful fallback to RGBA8 if driver rejects RGBA16F FBO
        useHDR = false;
        sceneFbo = createRenderTarget(w, h, true, false);
      }

      const divs = [2, 4, 8];
      for (let i = 0; i < divs.length; i++) {
        const bw = Math.max(2, Math.floor(w / divs[i]));
        const bh = Math.max(2, Math.floor(h / divs[i]));
        const a = createRenderTarget(bw, bh, false, useHDR);
        const b = createRenderTarget(bw, bh, false, useHDR);
        bloomLevels.push({ a, b, w: bw, h: bh });
      }
    }

    function resize() {
      pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      const cssW = Math.max(1, canvas.clientWidth || window.innerWidth);
      const cssH = Math.max(1, canvas.clientHeight || window.innerHeight);
      const w = Math.floor(cssW * pixelRatio);
      const h = Math.floor(cssH * pixelRatio);
      if (w !== fbWidth || h !== fbHeight || !sceneFbo) {
        fbWidth = w;
        fbHeight = h;
        canvas.width = w;
        canvas.height = h;
        rebuildFramebuffers(w, h);
      }
    }

    function drawFullscreen(program) {
      gl.bindVertexArray(emptyVao);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.bindVertexArray(null);
    }

    // Main Render Pass
    function render(ctx) {
      const {
        cam,
        sim,
        sceneId,
        realTime,
        warpAmount,
        options,
      } = ctx;

      if (!sceneFbo) resize();
      const aspect = fbWidth / Math.max(1, fbHeight);
      const fovRad = (48 * Math.PI) / 180;
      const tanHalfFov = Math.tan(fovRad * 0.5);

      Mat4.perspective(projMat, fovRad, aspect, 0.15, 2400.0);
      Mat4.lookAt(viewMat, cam.pos, cam.target, [0, 1, 0]);
      Mat4.multiply(viewProjMat, projMat, viewMat);

      // Extract orthonormal camera basis vectors for raymarchers & billboards
      const camForward = Vec3.normalize(Vec3.sub(cam.target, cam.pos));
      let camRight = Vec3.cross(camForward, [0, 1, 0]);
      if (Vec3.length(camRight) < 1e-5) camRight = [1, 0, 0];
      else camRight = Vec3.normalize(camRight);
      const camUp = Vec3.normalize(Vec3.cross(camRight, camForward));

      // Store basis on cam for UI raypicking and label projection
      cam.forward = camForward;
      cam.right = camRight;
      cam.up = camUp;
      cam.tanHalfFov = tanHalfFov;
      cam.aspect = aspect;
      cam.viewProj = viewProjMat;

      // ------------------------------------------------------------------
      // PASS 1: Render 3D Universe into HDR Scene Framebuffer
      // ------------------------------------------------------------------
      gl.bindFramebuffer(gl.FRAMEBUFFER, sceneFbo.fbo);
      gl.viewport(0, 0, fbWidth, fbHeight);
      gl.clearColor(0.002, 0.003, 0.008, 1.0);
      gl.depthMask(true);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

      gl.disable(gl.DEPTH_TEST);
      gl.depthMask(false);
      gl.disable(gl.BLEND);

      // 1A. Background / Full-Screen Raymarched Cosmic Scale Layers
      if (sceneId === 'blackhole') {
        const p = programs.blackhole;
        p.use();
        gl.uniform3fv(p.u('uCamPos'), cam.pos);
        gl.uniform3fv(p.u('uCamRight'), camRight);
        gl.uniform3fv(p.u('uCamUp'), camUp);
        gl.uniform3fv(p.u('uCamForward'), camForward);
        gl.uniform1f(p.u('uTanHalfFov'), tanHalfFov);
        gl.uniform1f(p.u('uAspect'), aspect);
        gl.uniform1f(p.u('uTime'), sim.state.simTime * 0.9 + realTime * 0.25);
        gl.uniform1f(p.u('uAlpha'), 1.0);
        drawFullscreen(p);

        // Optional Einsteinian Spacetime Funnel beneath the Black Hole!
        if (options.showGrid) {
          gl.enable(gl.BLEND);
          gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
          const pg = programs.grid;
          pg.use();
          massArray.fill(0);
          massArray[0] = 0; massArray[1] = 0; massArray[2] = 0; massArray[3] = 28.0;
          gl.uniformMatrix4fv(pg.u('uViewProj'), false, viewProjMat);
          gl.uniform4fv(pg.u('uMasses'), massArray);
          gl.uniform1i(pg.u('uMassCount'), 1);
          gl.uniform1f(pg.u('uBaseY'), -3.6);
          gl.uniform1f(pg.u('uGridSpacing'), 2.2);
          gl.uniform1f(pg.u('uMaxRadius'), 52.0);
          gl.uniform1f(pg.u('uAlpha'), 0.62);
          gl.bindVertexArray(gridMesh.vao);
          gl.drawElements(gl.TRIANGLES, gridMesh.count, gl.UNSIGNED_INT, 0);
          gl.bindVertexArray(null);
        }
      } else if (sceneId === 'nebula') {
        const p = programs.nebula;
        p.use();
        gl.uniform3fv(p.u('uCamPos'), cam.pos);
        gl.uniform3fv(p.u('uCamRight'), camRight);
        gl.uniform3fv(p.u('uCamUp'), camUp);
        gl.uniform3fv(p.u('uCamForward'), camForward);
        gl.uniform1f(p.u('uTanHalfFov'), tanHalfFov);
        gl.uniform1f(p.u('uAspect'), aspect);
        gl.uniform1f(p.u('uTime'), sim.state.simTime * 0.7 + realTime * 0.2);
        gl.uniform1f(p.u('uAlpha'), 1.0);
        drawFullscreen(p);
      } else if (sceneId === 'bigbang') {
        const p = programs.bigbang;
        p.use();
        gl.uniform3fv(p.u('uCamPos'), cam.pos);
        gl.uniform3fv(p.u('uCamRight'), camRight);
        gl.uniform3fv(p.u('uCamUp'), camUp);
        gl.uniform3fv(p.u('uCamForward'), camForward);
        gl.uniform1f(p.u('uTanHalfFov'), tanHalfFov);
        gl.uniform1f(p.u('uAspect'), aspect);
        gl.uniform1f(p.u('uTime'), realTime);
        gl.uniform1f(p.u('uEpoch'), sim.state.bigBang.epoch);
        drawFullscreen(p);
      } else if (sceneId === 'cosmicweb') {
        // Volumetric dark-matter filament glow field
        const pb = programs.cosmicWebBg;
        pb.use();
        gl.uniform3fv(pb.u('uCamPos'), cam.pos);
        gl.uniform3fv(pb.u('uCamRight'), camRight);
        gl.uniform3fv(pb.u('uCamUp'), camUp);
        gl.uniform3fv(pb.u('uCamForward'), camForward);
        gl.uniform1f(pb.u('uTanHalfFov'), tanHalfFov);
        gl.uniform1f(pb.u('uAspect'), aspect);
        gl.uniform1f(pb.u('uTime'), sim.state.simTime * 0.5 + realTime * 0.15);
        gl.uniform1f(pb.u('uAlpha'), 1.0);
        drawFullscreen(pb);

        // 45,000 Luminous Galaxies aligned strictly on the 3D Cosmic Web filaments
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
        const pw = programs.webGalaxy;
        pw.use();
        gl.uniformMatrix4fv(pw.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pw.u('uTime'), sim.state.simTime * 0.4 + realTime * 0.2);
        gl.uniform1f(pw.u('uPixelRatio'), pixelRatio);
        gl.uniform1f(pw.u('uAlpha'), 0.92);
        gl.bindVertexArray(cosmicWebData.vao);
        gl.drawArrays(gl.POINTS, 0, cosmicWebData.count);
        gl.bindVertexArray(null);
      } else {
        // Procedural Deep Space Skybox (for Star System & Spiral Galaxy)
        const ps = programs.sky;
        ps.use();
        gl.uniform3fv(ps.u('uCamRight'), camRight);
        gl.uniform3fv(ps.u('uCamUp'), camUp);
        gl.uniform3fv(ps.u('uCamForward'), camForward);
        gl.uniform1f(ps.u('uTanHalfFov'), tanHalfFov);
        gl.uniform1f(ps.u('uAspect'), aspect);
        gl.uniform1f(ps.u('uTime'), realTime);
        gl.uniform1f(ps.u('uWarpAmount'), warpAmount);
        gl.uniform1f(ps.u('uSkyDim'), sceneId === 'galaxy' ? 0.55 : 1.0);
        drawFullscreen(ps);
      }

      // 1B. Spiral Galaxy Scene (120,000 GPU Stars + 1,600 Volumetric H-II Nebulae)
      if (sceneId === 'galaxy') {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
        gl.disable(gl.DEPTH_TEST);
        gl.depthMask(false);

        const gTime = sim.state.simTime * 0.85 + realTime * 0.08;
        const mProg = sim.state.merger.progress;

        // Volumetric emission nebulae & luminous core cloud sprites
        const pc = programs.galaxyCloud;
        pc.use();
        gl.uniformMatrix4fv(pc.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pc.u('uTime'), gTime);
        gl.uniform1f(pc.u('uPixelRatio'), pixelRatio);
        gl.uniform1f(pc.u('uScaleFactor'), 1.0);
        gl.uniform1f(pc.u('uMergerProgress'), mProg);
        gl.uniform1f(pc.u('uAlpha'), 0.88);
        gl.bindVertexArray(galaxyData.cloudVao);
        gl.drawArrays(gl.POINTS, 0, galaxyData.cloudCount);

        // Dark interstellar dust lanes silhouetted along inner spiral arm edges
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.uniform1f(pc.u('uAlpha'), 2.1);
        gl.bindVertexArray(galaxyData.dustVao);
        gl.drawArrays(gl.POINTS, 0, galaxyData.dustCount);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);

        // 120,000 Rotating Spectral Stars
        const pStar = programs.galaxyStar;
        pStar.use();
        gl.uniformMatrix4fv(pStar.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pStar.u('uTime'), gTime);
        gl.uniform1f(pStar.u('uPixelRatio'), pixelRatio);
        gl.uniform1f(pStar.u('uScaleFactor'), 1.0);
        gl.uniform1f(pStar.u('uMergerProgress'), mProg);
        gl.uniform1f(pStar.u('uAlpha'), 1.0);
        gl.bindVertexArray(galaxyData.starVao);
        gl.drawArrays(gl.POINTS, 0, galaxyData.starCount);
        gl.bindVertexArray(null);

        // Luminous galactic core radial glow corona
        const pCor = programs.corona;
        pCor.use();
        gl.uniform3fv(pCor.u('uCenter'), [0, 0, 0]);
        gl.uniform1f(pCor.u('uRadius'), 10.5);
        gl.uniform3fv(pCor.u('uCamRight'), camRight);
        gl.uniform3fv(pCor.u('uCamUp'), camUp);
        gl.uniformMatrix4fv(pCor.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pCor.u('uTime'), realTime * 0.3);
        gl.uniform3fv(pCor.u('uColor'), [1.25, 0.92, 0.56]);
        gl.uniform1f(pCor.u('uIntensity'), 0.55);
        gl.uniform1f(pCor.u('uAlpha'), 0.85);
        gl.bindVertexArray(quadMesh.vao);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        gl.bindVertexArray(null);
      }

      // 1C. Living N-Body Star System Scene
      if (sceneId === 'system') {
        const bodies = sim.state.bodies;
        const primaryStar = bodies[0];
        const starPos = primaryStar ? primaryStar.pos : [0, 0, 0];

        // Optional Einsteinian Spacetime Curvature Gravity-Well Grid (drawn beneath orbits)
        if (options.showGrid) {
          gl.enable(gl.DEPTH_TEST);
          gl.depthMask(false);
          gl.enable(gl.BLEND);
          gl.blendFunc(gl.SRC_ALPHA, gl.ONE);

          const pg = programs.grid;
          pg.use();
          massArray.fill(0);
          let mCount = 0;
          for (let i = 0; i < bodies.length && mCount < 12; i++) {
            const b = bodies[i];
            if (b.mass < 0.3) continue;
            // Perceptual well scale so both star and planets produce readable gravity wells!
            const wellW = b.isStar
              ? Math.sqrt(b.mass) * 0.52
              : b.planetType === 6
              ? Math.sqrt(b.mass) * 0.65
              : Math.pow(b.mass, 0.42) * 1.45;
            massArray[mCount * 4 + 0] = b.pos[0];
            massArray[mCount * 4 + 1] = b.pos[1];
            massArray[mCount * 4 + 2] = b.pos[2];
            massArray[mCount * 4 + 3] = wellW;
            mCount++;
          }
          gl.uniformMatrix4fv(pg.u('uViewProj'), false, viewProjMat);
          gl.uniform4fv(pg.u('uMasses'), massArray);
          gl.uniform1i(pg.u('uMassCount'), mCount);
          gl.uniform1f(pg.u('uBaseY'), -3.2);
          gl.uniform1f(pg.u('uGridSpacing'), 2.8);
          gl.uniform1f(pg.u('uMaxRadius'), 65.0);
          gl.uniform1f(pg.u('uAlpha'), 0.72);
          gl.bindVertexArray(gridMesh.vao);
          gl.drawElements(gl.TRIANGLES, gridMesh.count, gl.UNSIGNED_INT, 0);
          gl.bindVertexArray(null);
        }

        // Asteroid Belt (2,400 GPU orbital rocks)
        gl.enable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        const pa = programs.asteroid;
        pa.use();
        gl.uniformMatrix4fv(pa.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pa.u('uSimTime'), sim.state.simTime);
        gl.uniform1f(pa.u('uPixelRatio'), pixelRatio);
        gl.uniform1f(pa.u('uAlpha'), 0.78);
        gl.bindVertexArray(asteroidData.vao);
        gl.drawArrays(gl.POINTS, 0, asteroidData.count);
        gl.bindVertexArray(null);

        // Orbital Trails
        if (options.showTrails) {
          gl.enable(gl.DEPTH_TEST);
          gl.depthMask(false);
          gl.enable(gl.BLEND);
          gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
          const pt = programs.trail;
          pt.use();
          gl.uniformMatrix4fv(pt.u('uViewProj'), false, viewProjMat);
          gl.bindVertexArray(trailVao);

          const TL = sim.TRAIL_LENGTH;
          for (let i = 0; i < bodies.length; i++) {
            const b = bodies[i];
            if (b.isStar && !b.isRogue) continue;
            if (b.trailCount < 2) continue;

            const count = b.trailCount;
            const start = (b.trailHead - count + 1 + TL) % TL;
            for (let k = 0; k < count; k++) {
              const idx = ((start + k) % TL) * 3;
              trailScratch[k * 4 + 0] = b.trail[idx];
              trailScratch[k * 4 + 1] = b.trail[idx + 1];
              trailScratch[k * 4 + 2] = b.trail[idx + 2];
              trailScratch[k * 4 + 3] = k / (count - 1);
            }
            gl.bindBuffer(gl.ARRAY_BUFFER, trailVbo);
            gl.bufferSubData(gl.ARRAY_BUFFER, 0, trailScratch.subarray(0, count * 4));
            gl.uniform3fv(pt.u('uColor'), b.trailColor);
            gl.uniform1f(pt.u('uAlpha'), b.isMoon ? 0.35 : 0.62);
            gl.drawArrays(gl.LINE_STRIP, 0, count);
          }
          gl.bindVertexArray(null);
        }

        // Opaque Pass: Stars & Planets
        gl.enable(gl.DEPTH_TEST);
        gl.depthMask(true);
        gl.disable(gl.BLEND);
        gl.enable(gl.CULL_FACE);
        gl.cullFace(gl.BACK);

        gl.bindVertexArray(sphereMesh.vao);
        for (let i = 0; i < bodies.length; i++) {
          const b = bodies[i];
          Mat4.fromTranslationRotationScale(modelMat, b.pos, b.rotY, b.tiltZ, b.radius);

          if (b.isStar) {
            const pStar = programs.star;
            pStar.use();
            gl.uniformMatrix4fv(pStar.u('uModel'), false, modelMat);
            gl.uniformMatrix4fv(pStar.u('uViewProj'), false, viewProjMat);
            gl.uniform3fv(pStar.u('uCamPos'), cam.pos);
            gl.uniform1f(pStar.u('uTime'), sim.state.simTime * 0.6 + realTime * 0.45);
            gl.uniform1f(pStar.u('uStarTemp'), b.starTemp ?? 1.0);
            gl.uniform1f(pStar.u('uAlpha'), 1.0);
            gl.drawElements(gl.TRIANGLES, sphereMesh.count, gl.UNSIGNED_SHORT, 0);
          } else {
            const pp = programs.planet;
            pp.use();
            gl.uniformMatrix4fv(pp.u('uModel'), false, modelMat);
            gl.uniformMatrix4fv(pp.u('uViewProj'), false, viewProjMat);
            gl.uniform3fv(pp.u('uCamPos'), cam.pos);
            gl.uniform3fv(pp.u('uStarPos'), starPos);
            gl.uniform1f(pp.u('uTime'), sim.state.simTime * 0.7 + realTime * 0.3);
            gl.uniform1i(pp.u('uPlanetType'), b.planetType);
            gl.uniform1f(pp.u('uHasRings'), b.hasRings ? 1.0 : 0.0);
            // Ring normal tilted by tiltZ around Z axis: (-sin(tiltZ), cos(tiltZ), 0)
            gl.uniform3fv(pp.u('uRingNormal'), [-Math.sin(b.tiltZ), Math.cos(b.tiltZ), 0]);
            gl.uniform2f(pp.u('uRingRadii'), b.ringInner || 0, b.ringOuter || 0);
            gl.uniform3fv(pp.u('uPlanetPos'), b.pos);
            gl.uniform1f(pp.u('uAlpha'), 1.0);
            gl.drawElements(gl.TRIANGLES, sphereMesh.count, gl.UNSIGNED_SHORT, 0);
          }
        }
        gl.bindVertexArray(null);
        gl.disable(gl.CULL_FACE);

        // Transparent Pass 1: Planetary Outer Atmosphere Scattering Shells
        gl.enable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
        gl.enable(gl.CULL_FACE);
        gl.cullFace(gl.FRONT); // Back-face rendered outer shell for smooth outer glow halo

        const pAtmo = programs.atmo;
        pAtmo.use();
        gl.bindVertexArray(sphereMesh.vao);
        for (let i = 0; i < bodies.length; i++) {
          const b = bodies[i];
          if (b.isStar || !b.atmoColor || (b.atmoIntensity || 0) <= 0.02) continue;
          const shellScale = b.isComet ? b.radius * 2.4 : b.radius * 1.18;
          Mat4.fromTranslationRotationScale(modelMat, b.pos, 0, b.tiltZ, shellScale);
          gl.uniformMatrix4fv(pAtmo.u('uModel'), false, modelMat);
          gl.uniformMatrix4fv(pAtmo.u('uViewProj'), false, viewProjMat);
          gl.uniform3fv(pAtmo.u('uCamPos'), cam.pos);
          gl.uniform3fv(pAtmo.u('uStarPos'), starPos);
          gl.uniform3fv(pAtmo.u('uAtmoColor'), b.atmoColor);
          gl.uniform1f(pAtmo.u('uIntensity'), b.atmoIntensity);
          gl.uniform1f(pAtmo.u('uAlpha'), 0.88);
          gl.drawElements(gl.TRIANGLES, sphereMesh.count, gl.UNSIGNED_SHORT, 0);
        }
        gl.bindVertexArray(null);
        gl.disable(gl.CULL_FACE);

        // Transparent Pass 2: Saturnian Planetary Rings (alpha-blended with real planet umbra shadow)
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        const pRing = programs.ring;
        pRing.use();
        gl.bindVertexArray(ringMesh.vao);
        for (let i = 0; i < bodies.length; i++) {
          const b = bodies[i];
          if (!b.hasRings) continue;
          Mat4.fromTranslationRotationScale(modelMat, b.pos, 0, b.tiltZ, b.ringOuter);
          gl.uniformMatrix4fv(pRing.u('uModel'), false, modelMat);
          gl.uniformMatrix4fv(pRing.u('uViewProj'), false, viewProjMat);
          gl.uniform3fv(pRing.u('uPlanetPos'), b.pos);
          gl.uniform1f(pRing.u('uPlanetRadius'), b.radius);
          gl.uniform3fv(pRing.u('uStarPos'), starPos);
          gl.uniform3fv(pRing.u('uCamPos'), cam.pos);
          gl.uniform1f(pRing.u('uAlpha'), 1.0);
          gl.drawElements(gl.TRIANGLES, ringMesh.count, gl.UNSIGNED_SHORT, 0);
        }
        gl.bindVertexArray(null);

        // Transparent Pass 3: Volumetric Solar Coronas & Comet Dual Ion/Dust Tails (additive)
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
        const pCor = programs.corona;
        pCor.use();
        gl.bindVertexArray(quadMesh.vao);
        for (let i = 0; i < bodies.length; i++) {
          const b = bodies[i];
          if (!b.isStar && !b.isComet) continue;
          const corR = b.isStar ? b.radius * 4.9 : b.radius * 5.0;
          const corCol = b.isStar
            ? (b.starTemp < 0.5 ? [1.5, 0.36, 0.14] : [1.45, 0.96, 0.48])
            : [0.48, 0.92, 1.45];
          gl.uniform3fv(pCor.u('uCenter'), b.pos);
          gl.uniform1f(pCor.u('uRadius'), corR);
          gl.uniform3fv(pCor.u('uCamRight'), camRight);
          gl.uniform3fv(pCor.u('uCamUp'), camUp);
          gl.uniformMatrix4fv(pCor.u('uViewProj'), false, viewProjMat);
          gl.uniform1f(pCor.u('uTime'), realTime);
          gl.uniform3fv(pCor.u('uColor'), corCol);
          gl.uniform1f(pCor.u('uIntensity'), b.isStar ? 0.95 : 0.65);
          gl.uniform1f(pCor.u('uAlpha'), 1.0);
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
        gl.bindVertexArray(null);

        // Dual Volumetric Comet Tails (Straight Anti-Solar Ion Tail + Curved Golden Dust Tail)
        const pTail = programs.cometTail;
        pTail.use();
        gl.bindVertexArray(cometTailMesh.vao);
        for (let i = 0; i < bodies.length; i++) {
          const b = bodies[i];
          if (!b.isComet) continue;
          const antiSolar = Vec3.normalize(Vec3.sub(b.pos, starPos));
          const toCam = Vec3.normalize(Vec3.sub(cam.pos, b.pos));
          const sideDir = Vec3.normalize(Vec3.cross(antiSolar, toCam));
          const distSun = Vec3.length(Vec3.sub(b.pos, starPos));
          const tailScale = clamp(32.0 / Math.max(distSun, 8.0), 0.55, 2.2);

          // 1. Straight Electric-Blue Ion Plasma Tail
          gl.uniformMatrix4fv(pTail.u('uViewProj'), false, viewProjMat);
          gl.uniform3fv(pTail.u('uHeadPos'), b.pos);
          gl.uniform3fv(pTail.u('uTailDir'), antiSolar);
          gl.uniform3fv(pTail.u('uSideDir'), sideDir);
          gl.uniform1f(pTail.u('uLength'), 11.5 * tailScale);
          gl.uniform1f(pTail.u('uWidth'), 0.85 * tailScale);
          gl.uniform1f(pTail.u('uCurve'), 0.15);
          gl.uniform3fv(pTail.u('uColor'), [0.35, 0.85, 1.55]);
          gl.uniform1f(pTail.u('uTime'), realTime);
          gl.uniform1f(pTail.u('uAlpha'), 0.78);
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, cometTailMesh.count);

          // 2. Broader Curved Warm Golden Dust Tail
          const dustDir = Vec3.normalize(Vec3.add(antiSolar, Vec3.scale(Vec3.normalize(b.vel), -0.35)));
          const dustSide = Vec3.normalize(Vec3.cross(dustDir, toCam));
          gl.uniform3fv(pTail.u('uTailDir'), dustDir);
          gl.uniform3fv(pTail.u('uSideDir'), dustSide);
          gl.uniform1f(pTail.u('uLength'), 8.8 * tailScale);
          gl.uniform1f(pTail.u('uWidth'), 1.55 * tailScale);
          gl.uniform1f(pTail.u('uCurve'), 1.65);
          gl.uniform3fv(pTail.u('uColor'), [1.25, 0.92, 0.56]);
          gl.uniform1f(pTail.u('uAlpha'), 0.48);
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, cometTailMesh.count);
        }
        gl.bindVertexArray(null);
      }

      // 1D. Active Supernova Shockwave Shell (renderable in any 3D scale!)
      if (sim.state.supernova.active) {
        const sn = sim.state.supernova;
        const rad = 0.6 + Math.pow(sn.age, 0.55) * sn.maxRadius;

        gl.enable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE);

        // Expanding turbulent plasma shockwave shell
        const pSn = programs.supernova;
        pSn.use();
        Mat4.fromTranslationRotationScale(modelMat, sn.pos, realTime * 0.25, 0.2, rad);
        gl.uniformMatrix4fv(pSn.u('uModel'), false, modelMat);
        gl.uniformMatrix4fv(pSn.u('uViewProj'), false, viewProjMat);
        gl.uniform3fv(pSn.u('uCamPos'), cam.pos);
        gl.uniform1f(pSn.u('uAge'), sn.age);
        gl.uniform1f(pSn.u('uTime'), realTime);
        gl.bindVertexArray(sphereMesh.vao);
        gl.drawElements(gl.TRIANGLES, sphereMesh.count, gl.UNSIGNED_SHORT, 0);
        gl.bindVertexArray(null);

        // Central blinding neutron pulsar core glow
        const pCor = programs.corona;
        pCor.use();
        gl.uniform3fv(pCor.u('uCenter'), sn.pos);
        gl.uniform1f(pCor.u('uRadius'), Math.max(2.5, rad * 0.72));
        gl.uniform3fv(pCor.u('uCamRight'), camRight);
        gl.uniform3fv(pCor.u('uCamUp'), camUp);
        gl.uniformMatrix4fv(pCor.u('uViewProj'), false, viewProjMat);
        gl.uniform1f(pCor.u('uTime'), realTime * 2.0);
        gl.uniform3fv(pCor.u('uColor'), [0.95, 1.15, 1.85]);
        gl.uniform1f(pCor.u('uIntensity'), (1.0 - sn.age * 0.75) * 1.8);
        gl.uniform1f(pCor.u('uAlpha'), 1.0);
        gl.bindVertexArray(quadMesh.vao);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        gl.bindVertexArray(null);
      }

      // ------------------------------------------------------------------
      // PASS 2: Multi-Level HDR Bloom Cascade
      // ------------------------------------------------------------------
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.BLEND);
      gl.depthMask(false);

      if (options.enableBloom && bloomLevels.length === 3) {
        // Level 0 Bright Pass from HDR Scene
        const lv0 = bloomLevels[0];
        gl.bindFramebuffer(gl.FRAMEBUFFER, lv0.a.fbo);
        gl.viewport(0, 0, lv0.w, lv0.h);
        const pBright = programs.brightPass;
        pBright.use();
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, sceneFbo.tex);
        gl.uniform1i(pBright.u('uSceneTex'), 0);
        gl.uniform1f(pBright.u('uThreshold'), useHDR ? 0.68 : 0.56);
        drawFullscreen(pBright);

        // Separable Gaussian Blur across 3 progressively wider mip levels
        const pBlur = programs.blur;
        pBlur.use();
        let srcTex = lv0.a.tex;

        for (let i = 0; i < bloomLevels.length; i++) {
          const lv = bloomLevels[i];
          // Horizontal pass into lv.b
          gl.bindFramebuffer(gl.FRAMEBUFFER, lv.b.fbo);
          gl.viewport(0, 0, lv.w, lv.h);
          gl.activeTexture(gl.TEXTURE0);
          gl.bindTexture(gl.TEXTURE_2D, srcTex);
          gl.uniform1i(pBlur.u('uTex'), 0);
          gl.uniform2f(pBlur.u('uTexelDir'), 1.45 / lv.w, 0.0);
          drawFullscreen(pBlur);

          // Vertical pass into lv.a
          gl.bindFramebuffer(gl.FRAMEBUFFER, lv.a.fbo);
          gl.viewport(0, 0, lv.w, lv.h);
          gl.activeTexture(gl.TEXTURE0);
          gl.bindTexture(gl.TEXTURE_2D, lv.b.tex);
          gl.uniform2f(pBlur.u('uTexelDir'), 0.0, 1.45 / lv.h);
          drawFullscreen(pBlur);

          srcTex = lv.a.tex;
        }
      }

      // ------------------------------------------------------------------
      // PASS 3: ACES Filmic Tone Mapping & Final Screen Composite
      // ------------------------------------------------------------------
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, fbWidth, fbHeight);
      const pComp = programs.composite;
      pComp.use();

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, sceneFbo.tex);
      gl.uniform1i(pComp.u('uSceneTex'), 0);

      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, bloomLevels[0] ? bloomLevels[0].a.tex : sceneFbo.tex);
      gl.uniform1i(pComp.u('uBloom0'), 1);

      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, bloomLevels[1] ? bloomLevels[1].a.tex : sceneFbo.tex);
      gl.uniform1i(pComp.u('uBloom1'), 2);

      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, bloomLevels[2] ? bloomLevels[2].a.tex : sceneFbo.tex);
      gl.uniform1i(pComp.u('uBloom2'), 3);

      gl.uniform1f(pComp.u('uExposure'), options.exposure);
      gl.uniform1f(pComp.u('uBloomStrength'), options.enableBloom ? 0.44 : 0.0);
      gl.uniform1f(pComp.u('uFlash'), sim.state.screenFlash);
      gl.uniform1f(pComp.u('uTime'), realTime);
      drawFullscreen(pComp);
    }

    resize();

    return {
      gl,
      resize,
      render,
      getStats() {
        return {
          width: fbWidth,
          height: fbHeight,
          hdr: useHDR,
          galaxyStars: galaxyData.starCount,
          cosmicWebGalaxies: cosmicWebData.count,
          asteroids: asteroidData.count,
        };
      },
    };
  }

  return { createRenderer };
})();
