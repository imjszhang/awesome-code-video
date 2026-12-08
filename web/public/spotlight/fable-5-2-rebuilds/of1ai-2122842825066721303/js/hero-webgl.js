/* ==========================================================================
   PRISMA — Hero Real-Time Raymarched Dispersive Crystal Engine (WebGL / GLSL)
   Features:
   - 4 morphable 3D faceted crystal SDF geometries (Brilliant Diamond, Prism,
     Torus Optical Lens, Stellated Star Crystal)
   - True 2-bounce internal raymarch with 6-band spectral chromatic dispersion
   - Beer-Lambert mineral absorption + thin-film opal iridescence
   - Live flowing chromatic caustic studio backdrop & anamorphic specular fire
   - Interactive 3D inertia orbit + automatic Canvas2D fallback
   ========================================================================== */

(function () {
  'use strict';

  window.PRISMA = window.PRISMA || {};

  const CUT_META = [
    { id: 0, name: 'BRILLIANT CUT' },
    { id: 1, name: 'HEXAGONAL PRISM' },
    { id: 2, name: 'TORUS LENS' },
    { id: 3, name: 'STELLATED STAR' }
  ];

  const MEDIUM_META = {
    diamond: {
      label: 'DIAMOND · n = 2.417',
      dispLabel: '0.044 Δn',
      ior: 2.417,
      baseDisp: 1.0,
      absorb: [0.04, 0.03, 0.02],
      tint: [1.0, 0.99, 1.0],
      iridescence: 0.14
    },
    sapphire: {
      label: 'SAPPHIRE · n = 1.770',
      dispLabel: '0.018 Δn',
      ior: 1.77,
      baseDisp: 0.78,
      absorb: [1.45, 0.42, 0.05],
      tint: [0.58, 0.8, 1.0],
      iridescence: 0.22
    },
    emerald: {
      label: 'EMERALD · n = 1.580',
      dispLabel: '0.014 Δn',
      ior: 1.58,
      baseDisp: 0.72,
      absorb: [1.32, 0.12, 0.56],
      tint: [0.52, 1.0, 0.78],
      iridescence: 0.18
    },
    opal: {
      label: 'OPAL AURA · n = 1.450',
      dispLabel: '0.068 Δn',
      ior: 1.48,
      baseDisp: 1.45,
      absorb: [0.16, 0.12, 0.1],
      tint: [1.0, 0.95, 0.98],
      iridescence: 1.0
    }
  };

  const VERT_SRC = `
    attribute vec2 aPos;
    varying vec2 vUv;
    void main() {
      vUv = aPos * 0.5 + 0.5;
      gl_Position = vec4(aPos, 0.0, 1.0);
    }
  `;

  const FRAG_SRC = `
    precision highp float;

    varying vec2 vUv;

    uniform vec2 uRes;
    uniform float uTime;
    uniform vec2 uMouse;
    uniform vec2 uRot;
    uniform vec2 uCenter;
    uniform float uScale;
    uniform float uCutFrom;
    uniform float uCutTo;
    uniform float uCutBlend;
    uniform float uIOR;
    uniform float uDispersion;
    uniform vec3 uAbsorb;
    uniform vec3 uTint;
    uniform float uIridescence;
    uniform float uAudio;
    uniform float uQuality;

    const float PI = 3.14159265359;
    const float TAU = 6.28318530718;

    mat2 rot2(float a) {
      float s = sin(a), c = cos(a);
      return mat2(c, -s, s, c);
    }

    // Rich saturated jewel spectral curve (w in 0..1 from ruby -> gold -> emerald -> cyan -> violet)
    vec3 spectralColor(float w) {
      vec3 c = 0.5 + 0.5 * cos(TAU * (w * 0.84 + vec3(0.0, 0.33, 0.67)));
      return pow(clamp(c, 0.0, 1.0), vec3(1.18)) * 1.55;
    }

    // Fold XZ into N symmetric angular sectors for razor-flat gemstone facets
    vec3 foldRadial(vec3 p, float n) {
      float a = atan(p.z, p.x);
      float sector = TAU / n;
      a = mod(a + sector * 0.5, sector) - sector * 0.5;
      float r = length(p.xz);
      return vec3(cos(a) * r, p.y, sin(a) * r);
    }

    // Cut 0: Brilliant-Cut Diamond (sharp planar crown, table, star facets, girdle, pavilion)
    float sdDiamond(vec3 p) {
      p.y += 0.08;
      vec3 q = foldRadial(p, 8.0);
      vec3 q2 = foldRadial(vec3(p.x * 0.9239 - p.z * 0.3827, p.y, p.x * 0.3827 + p.z * 0.9239), 8.0);

      float tableTop = q.y - 0.38;
      float crownMain = dot(q.xy, normalize(vec2(0.68, 0.73))) - 0.72;
      float crownStar = dot(q2.xy, normalize(vec2(0.54, 0.84))) - 0.66;
      float upperGirdle = dot(q2.xy, normalize(vec2(0.86, 0.51))) - 0.85;
      float girdle = q.x - 0.94;
      float pavilionMain = dot(q.xy, normalize(vec2(0.75, -0.66))) - 0.68;
      float pavilionLower = dot(q2.xy, normalize(vec2(0.72, -0.69))) - 0.66;

      float d = max(tableTop, crownMain);
      d = max(d, crownStar);
      d = max(d, upperGirdle);
      d = max(d, girdle);
      d = max(d, pavilionMain);
      d = max(d, pavilionLower);
      return d;
    }

    // Cut 1: Hexagonal Optical Prism Crystal (terminated quartz obelisk)
    float sdPrism(vec3 p) {
      vec3 q = foldRadial(p, 6.0);
      vec3 q2 = foldRadial(vec3(p.x * 0.866 - p.z * 0.5, p.y, p.x * 0.5 + p.z * 0.866), 6.0);
      float sides = q.x - 0.62;
      float bevel = q2.x - 0.66;
      float topCap = dot(vec2(q.x, abs(q.y)), normalize(vec2(0.76, 0.65))) - 0.98;
      float tip = abs(q.y) - 1.18;
      return max(max(sides, bevel), max(topCap, tip));
    }

    // Cut 2: Sculpted Optical Torus Lens
    float sdTorusLens(vec3 p) {
      vec3 q = p;
      q.yz *= rot2(0.32);
      float angle = atan(q.z, q.x);
      float wave = sin(angle * 6.0) * 0.025;
      vec2 t = vec2(length(q.xz) - 0.68, q.y);
      return length(t) - (0.31 + wave);
    }

    // Cut 3: Stellated Star Octahedron Crystal (Merkaba / Stella Octangula)
    float sdOct(vec3 p, float s) {
      p = abs(p);
      return (p.x + p.y + p.z - s) * 0.57735027;
    }
    float sdStarCrystal(vec3 p) {
      float d1 = sdOct(p, 1.16);
      vec3 p2 = p;
      p2.xz *= rot2(PI * 0.25);
      p2.xy *= rot2(PI * 0.25);
      float d2 = sdOct(p2, 1.12);
      // Crisp geometric union of dual octahedra
      return min(d1, d2);
    }

    float evalCut(vec3 p, float cutId) {
      if (cutId < 0.5) return sdDiamond(p);
      if (cutId < 1.5) return sdPrism(p);
      if (cutId < 2.5) return sdTorusLens(p);
      return sdStarCrystal(p);
    }

    vec3 toLocal(vec3 p) {
      p.yz *= rot2(uRot.y);
      p.xz *= rot2(uRot.x);
      return p / uScale;
    }

    float mapCrystal(vec3 p) {
      vec3 q = toLocal(p);
      float dA = evalCut(q, uCutFrom);
      float dB = evalCut(q, uCutTo);
      float k = smoothstep(0.0, 1.0, uCutBlend);
      return mix(dA, dB, k) * uScale;
    }

    vec3 calcNormal(vec3 p) {
      vec2 e = vec2(0.0014, -0.0014);
      return normalize(
        e.xyy * mapCrystal(p + e.xyy) +
        e.yyx * mapCrystal(p + e.yyx) +
        e.yxy * mapCrystal(p + e.yxy) +
        e.xxx * mapCrystal(p + e.xxx)
      );
    }

    // Bounded, crisp optical caustic lace (strictly in 0..1, never washes out dark void)
    float causticField(vec2 p, float t) {
      vec2 q = p;
      float acc = 0.0;
      for (int n = 0; n < 3; n++) {
        float fn = float(n) + 1.0;
        q *= rot2(0.78 + fn * 0.35);
        float w1 = sin(q.x * (1.8 + fn * 0.7) + t * (0.45 + fn * 0.14) + cos(q.y * 1.6 - t * 0.32));
        float w2 = cos(q.y * (1.9 + fn * 0.6) - t * (0.38 + fn * 0.11) + sin(q.x * 1.5 + t * 0.29));
        // Sharp thin caustic ridge where wave interference approaches zero
        float ridge = exp(-abs(w1 + w2) * 5.2);
        acc += ridge;
      }
      return clamp(acc * 0.42, 0.0, 1.0);
    }

    // High-contrast luxury jeweler HDR studio lighting environment
    vec3 sampleStudioEnv(vec3 dir, float t) {
      vec3 d = normalize(dir);
      // Deep velvety obsidian contrast traps (essential for blazing diamond contrast!)
      vec3 col = mix(vec3(0.005, 0.009, 0.024), vec3(0.022, 0.036, 0.088), clamp(d.y * 0.5 + 0.5, 0.0, 1.0));

      // Warm champagne overhead architectural softbox
      vec3 keyDir = normalize(vec3(0.55 + uMouse.x * 0.35, 0.72 + uMouse.y * 0.25, 0.42));
      float keyDot = max(dot(d, keyDir), 0.0);
      col += vec3(1.25, 1.08, 0.82) * pow(keyDot, 28.0) * 1.6;
      col += vec3(3.1, 2.85, 2.45) * pow(keyDot, 160.0) * 3.8;

      // Cool arctic cyan side strip light
      vec3 rimDir = normalize(vec3(-0.84, 0.25, -0.32));
      float rimDot = max(dot(d, rimDir), 0.0);
      col += vec3(0.22, 0.98, 1.38) * pow(rimDot, 18.0) * 1.55;
      col += vec3(0.85, 1.95, 2.35) * pow(rimDot, 110.0) * 2.2;

      // Deep magenta-violet studio accent bar
      vec3 accentDir = normalize(vec3(0.34, -0.72, -0.6));
      float accDot = max(dot(d, accentDir), 0.0);
      col += vec3(1.15, 0.28, 0.88) * pow(accDot, 18.0) * 1.45;

      // Razor-sharp studio reflection strips (distinct dark/bright facet transitions)
      float stripA = smoothstep(0.955, 0.996, abs(sin(d.x * 4.2 + d.y * 2.8 + t * 0.22)));
      float stripB = smoothstep(0.965, 0.998, abs(cos(d.z * 4.8 - d.y * 3.5 - t * 0.16)));
      col += vec3(1.25, 1.38, 1.65) * stripA * 1.05;
      col += vec3(1.45, 1.18, 0.82) * stripB * 1.15;

      // Delicate spectral caustic highlight inside studio dome
      float envCaustic = causticField(d.xz * 2.2 + vec2(d.y * 0.8), t * 0.55);
      col += spectralColor(fract(d.x * 0.55 + d.y * 0.45 + t * 0.05)) * envCaustic * 0.35;

      return col;
    }

    // Background obsidian stage with crisp dispersed caustic filaments & diamond beams
    vec3 renderBackdrop(vec2 p, float t) {
      vec2 rel = p - uCenter;
      float dist = length(rel);

      // Deep midnight sapphire-obsidian void
      vec3 bg = mix(vec3(0.022, 0.032, 0.072), vec3(0.007, 0.009, 0.019), smoothstep(0.0, 1.2, dist));

      // Delicate chromatic dispersed caustic lace shimmering behind the crystal
      vec2 cUv = (rel * 2.35) + uMouse * 0.12;
      float shift = 0.06 * uDispersion;
      float cR = causticField(cUv + vec2(shift, -shift * 0.45), t * 0.55);
      float cG = causticField(cUv, t * 0.55 + 0.04);
      float cB = causticField(cUv - vec2(shift, -shift * 0.45), t * 0.55 + 0.08);
      vec3 caustics = vec3(cR * 1.05, cG * 0.98, cB * 1.22);

      float causticMask = exp(-dist * 1.95) * (0.26 + 0.2 * uAudio);
      bg += caustics * causticMask * mix(vec3(0.62, 0.82, 1.0), uTint, 0.45);

      // Projected prismatic light fans radiating cleanly from the crystal into dark space
      float ang = atan(rel.y, rel.x);
      float ray1 = pow(max(0.0, cos(ang * 3.0 - uRot.x * 1.8)), 16.0);
      float ray2 = pow(max(0.0, cos(ang * 5.0 + uRot.y * 2.2 + 0.9)), 24.0);
      float rayFalloff = smoothstep(0.10, 0.40, dist) * exp(-dist * 1.95);
      vec3 raySpec = spectralColor(fract(ang * 0.32 + uRot.x * 0.14 + t * 0.03));
      bg += raySpec * (ray1 * 0.28 + ray2 * 0.22) * rayFalloff * (0.65 + uDispersion * 0.45);

      // Soft sapphire-gold halo directly behind the gem
      float aura = exp(-dist * dist * 4.6);
      bg += mix(vec3(0.14, 0.26, 0.54), uTint * 0.36, 0.5) * aura * (0.34 + uAudio * 0.26);

      // Crisp micro-starlight diamond dust glints
      vec2 grid = floor(p * 28.0);
      vec2 f = fract(p * 28.0) - 0.5;
      float rnd = fract(sin(dot(grid, vec2(127.1, 311.7))) * 43758.5453);
      if (rnd > 0.945) {
        float twinkle = 0.42 + 0.58 * sin(t * (1.8 + rnd * 4.0) + rnd * 40.0);
        float star = smoothstep(0.09, 0.0, length(f)) * twinkle * 0.42;
        bg += vec3(0.95, 0.92, 1.0) * star;
      }

      return bg;
    }

    // ACES Filmic Tone Mapping for luminous diamond highlights without harsh clipping
    vec3 acesToneMap(vec3 x) {
      float a = 2.51;
      float b = 0.03;
      float c = 2.43;
      float d = 0.59;
      float e = 0.14;
      return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
    }

    void main() {
      vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / min(uRes.x, uRes.y);
      float t = uTime;

      // Backdrop
      vec3 col = renderBackdrop(uv, t);

      // Camera positioned relative to responsive focal offset uCenter
      vec2 camUv = uv - uCenter;
      vec3 ro = vec3(0.0, 0.0, 3.35);
      vec3 rd = normalize(vec3(camUv, -1.62));

      // Bounding sphere early exit for high performance
      float bHit = dot(-ro, rd);
      vec3 closest = ro + rd * bHit;
      float boundR = 1.48 * uScale;

      if (length(closest) < boundR) {
        float dist = max(0.0, bHit - boundR);
        bool hit = false;
        float d = 0.0;
        vec3 p = ro;

        int maxSteps = uQuality > 0.5 ? 88 : 54;
        for (int i = 0; i < 88; i++) {
          if (i >= maxSteps) break;
          p = ro + rd * dist;
          d = mapCrystal(p);
          if (d < 0.0005) {
            hit = true;
            break;
          }
          dist += d * 0.74;
          if (dist > 6.5) break;
        }

        if (hit) {
          vec3 n = calcNormal(p);
          vec3 viewDir = -rd;
          float ndotv = clamp(dot(n, viewDir), 0.0, 1.0);

          // Fresnel reflectance (Schlick) from refractive index
          float f0 = pow((uIOR - 1.0) / (uIOR + 1.0), 2.0);
          float fresnel = f0 + (1.0 - f0) * pow(1.0 - ndotv, 4.4);

          // Crisp exterior reflection
          vec3 reflDir = reflect(rd, n);
          vec3 reflCol = sampleStudioEnv(reflDir, t);

          // 6-band spectral chromatic dispersion + internal raymarch to exit facet
          vec3 refrAccum = vec3(0.0);
          vec3 normSum = vec3(0.0);
          float avgInsideDist = 0.0;

          int bands = uQuality > 0.5 ? 6 : 3;
          for (int b = 0; b < 6; b++) {
            if (b >= bands) break;
            float w = (float(b) + 0.5) / float(bands);
            float iorW = max(1.12, uIOR + (w - 0.5) * 0.26 * uDispersion);

            vec3 rdIn = refract(rd, n, 1.0 / iorW);
            if (length(rdIn) < 0.001) {
              rdIn = reflDir;
            }

            // March inside the crystal to find true exit facet
            vec3 pIn = p - n * 0.015;
            float tIn = 0.02;
            for (int j = 0; j < 14; j++) {
              vec3 qIn = pIn + rdIn * tIn;
              float dIn = -mapCrystal(qIn);
              if (dIn < 0.003) break;
              tIn += max(dIn * 0.85, 0.025);
              if (tIn > 2.6) break;
            }
            avgInsideDist += tIn;

            vec3 pExit = pIn + rdIn * tIn;
            vec3 nExit = -calcNormal(pExit);
            vec3 rdOut = refract(rdIn, nExit, iorW);

            // Total Internal Reflection (TIR) creates authentic blazing diamond internal fire
            vec3 sampleDir;
            float fireBoost = 1.0;
            if (length(rdOut) < 0.001) {
              sampleDir = reflect(rdIn, nExit);
              fireBoost = 1.95;
            } else {
              sampleDir = rdOut;
            }

            vec3 envSample = sampleStudioEnv(sampleDir, t);
            vec3 bandTint = spectralColor(w);
            // Beer-Lambert mineral absorption inside crystal thickness
            vec3 transmit = exp(-tIn * uAbsorb * 1.15);

            refrAccum += envSample * bandTint * transmit * fireBoost;
            normSum += bandTint;
          }

          vec3 refrCol = (refrAccum / max(normSum, vec3(0.001))) * 1.38;

          // Thin-film opalescent interference layer (pronounced in Opal Aura mode)
          vec3 opalWave = 0.55 + 0.45 * cos(TAU * (ndotv * 1.65 + uRot.x * 0.2 + vec3(0.0, 0.33, 0.67)));
          refrCol = mix(refrCol, refrCol * (0.75 + opalWave * 0.95) + opalWave * 0.28, uIridescence);

          // Combine refraction + reflection + subtle internal mineral luminance
          vec3 gemCol = mix(refrCol, reflCol * (0.95 + uTint * 0.25), clamp(fresnel * 1.05, 0.08, 0.94));

          // Razor facet edge highlight (curvatures catch studio light)
          vec3 nOff = calcNormal(p + vec3(0.014, -0.011, 0.012));
          float edgeSharp = clamp(length(n - nOff) * 2.4, 0.0, 1.0);
          gemCol += mix(vec3(1.0, 0.95, 0.86), spectralColor(fract(p.x * 0.7 + p.y * 0.5 + t * 0.06)), 0.45)
                  * edgeSharp * (0.68 + uAudio * 0.45);

          // Blazing diamond specular flash from key light
          vec3 lightDir = normalize(vec3(0.55 + uMouse.x * 0.35, 0.72 + uMouse.y * 0.25, 0.48));
          vec3 halfVec = normalize(lightDir + viewDir);
          float spec = pow(max(dot(n, halfVec), 0.0), 180.0);
          gemCol += vec3(2.8, 2.65, 2.45) * spec;

          // Smooth anti-aliased edge blend against backdrop
          float rimAlpha = smoothstep(0.0, 0.14, ndotv);
          col = mix(col + reflCol * 0.5, gemCol, clamp(rimAlpha * 0.35 + 0.65, 0.0, 1.0));
        }
      }

      // Subtle 6-point optical diffraction glint centered near top crown highlight
      vec2 glintPos = uCenter + vec2(0.08 + uMouse.x * 0.06, 0.14 + uMouse.y * 0.05) * uScale;
      vec2 gRel = uv - glintPos;
      float gDist = length(gRel);
      float gAng = atan(gRel.y, gRel.x) + uRot.x * 0.35;
      float spikes = pow(abs(cos(gAng * 3.0)), 42.0) * exp(-gDist * 9.5);
      float coreSpark = exp(-gDist * 28.0) * 0.55;
      float sparkPulse = 0.55 + 0.45 * sin(t * 2.3 + uRot.x * 3.0) + uAudio * 0.5;
      col += vec3(1.0, 0.94, 0.84) * (spikes * 0.75 + coreSpark) * sparkPulse;

      // Tone map, gamma, and subtle dither against dark gradient banding
      col = acesToneMap(col);
      col = pow(col, vec3(1.0 / 2.2));
      float dither = (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
      col += dither;

      gl_FragColor = vec4(col, 1.0);
    }
  `;

  class HeroCrystalStage {
    constructor(canvas) {
      this.canvas = canvas;
      this.gl = null;
      this.ctx2d = null;
      this.program = null;
      this.uniforms = {};
      this.isVisible = true;
      this.rafId = null;

      this.state = {
        time: 0,
        lastTs: 0,
        fps: 60,
        fpsAccum: 0,
        fpsFrames: 0,
        cutFrom: 0,
        cutTo: 0,
        cutBlend: 1,
        mediumKey: 'diamond',
        dispersionMult: 1.25,
        quality: 1.0,
        // Interactive rotation & inertia
        rotX: 0.42,
        rotY: -0.28,
        velX: 0.0038,
        velY: 0.0,
        targetMouseX: 0.1,
        targetMouseY: 0.1,
        mouseX: 0.1,
        mouseY: 0.1,
        dragging: false,
        lastPointerX: 0,
        lastPointerY: 0
      };

      this._initRenderer();
      this._bindEvents();
      this._bindUI();
      this.resize();
      this._startLoop();
    }

    _initRenderer() {
      const attrs = {
        alpha: false,
        antialias: false,
        depth: false,
        stencil: false,
        powerPreference: 'high-performance'
      };
      const gl = this.canvas.getContext('webgl', attrs) || this.canvas.getContext('experimental-webgl', attrs);
      if (gl && this._compileProgram(gl)) {
        this.gl = gl;
        this.rendererMode = 'GLSL';
        this.canvas.addEventListener('webglcontextlost', (e) => {
          e.preventDefault();
          this.gl = null;
          this.ctx2d = this.canvas.getContext('2d');
          this.rendererMode = '2D';
        });
      } else {
        this.ctx2d = this.canvas.getContext('2d');
        this.rendererMode = '2D';
      }
      const el = document.getElementById('tele-fps');
      if (el) el.textContent = `60 FPS · ${this.rendererMode}`;
    }

    _compileProgram(gl) {
      const compile = (type, src) => {
        const shader = gl.createShader(type);
        gl.shaderSource(shader, src);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
          console.warn('PRISMA Shader compile warning:', gl.getShaderInfoLog(shader));
          gl.deleteShader(shader);
          return null;
        }
        return shader;
      };

      const vs = compile(gl.VERTEX_SHADER, VERT_SRC);
      const fs = compile(gl.FRAGMENT_SHADER, FRAG_SRC);
      if (!vs || !fs) return false;

      const prog = gl.createProgram();
      gl.attachShader(prog, vs);
      gl.attachShader(prog, fs);
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        console.warn('PRISMA Program link warning:', gl.getProgramInfoLog(prog));
        return false;
      }

      gl.useProgram(prog);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, 'aPos');
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

      const names = [
        'uRes', 'uTime', 'uMouse', 'uRot', 'uCenter', 'uScale',
        'uCutFrom', 'uCutTo', 'uCutBlend', 'uIOR', 'uDispersion',
        'uAbsorb', 'uTint', 'uIridescence', 'uAudio', 'uQuality'
      ];
      names.forEach((n) => {
        this.uniforms[n] = gl.getUniformLocation(prog, n);
      });

      this.program = prog;
      return true;
    }

    _bindEvents() {
      const c = this.canvas;

      window.addEventListener('resize', () => this.resize());

      c.addEventListener('pointerdown', (e) => {
        this.state.dragging = true;
        this.state.lastPointerX = e.clientX;
        this.state.lastPointerY = e.clientY;
        try { c.setPointerCapture(e.pointerId); } catch (err) { /* noop */ }
      });

      window.addEventListener('pointermove', (e) => {
        const rect = c.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
          this.state.targetMouseX = ((e.clientX - rect.left) / rect.width) * 2 - 1;
          this.state.targetMouseY = -(((e.clientY - rect.top) / rect.height) * 2 - 1);
        }

        if (this.state.dragging) {
          const dx = e.clientX - this.state.lastPointerX;
          const dy = e.clientY - this.state.lastPointerY;
          this.state.lastPointerX = e.clientX;
          this.state.lastPointerY = e.clientY;
          this.state.velX = dx * 0.0082;
          this.state.velY = dy * 0.0068;
          this.state.rotX += this.state.velX;
          this.state.rotY = Math.max(-1.15, Math.min(1.15, this.state.rotY + this.state.velY));
        }
      });

      const endDrag = () => {
        this.state.dragging = false;
      };
      window.addEventListener('pointerup', endDrag);
      window.addEventListener('pointercancel', endDrag);

      // Pause shader when scrolled off-screen to preserve GPU headroom
      if ('IntersectionObserver' in window) {
        const obs = new IntersectionObserver(
          (entries) => {
            this.isVisible = entries[0].isIntersecting;
          },
          { threshold: 0.01 }
        );
        obs.observe(this.canvas);
      }
    }

    _bindUI() {
      const cutWrap = document.getElementById('cut-controls');
      if (cutWrap) {
        cutWrap.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-cut]');
          if (!btn) return;
          this.setCut(Number(btn.dataset.cut));
        });
      }

      const medWrap = document.getElementById('medium-controls');
      if (medWrap) {
        medWrap.addEventListener('click', (e) => {
          const btn = e.target.closest('[data-medium]');
          if (!btn) return;
          this.setMedium(btn.dataset.medium);
        });
      }

      const dispSlider = document.getElementById('dispersion-slider');
      const dispReadout = document.getElementById('dispersion-readout');
      if (dispSlider) {
        dispSlider.addEventListener('input', () => {
          this.state.dispersionMult = parseFloat(dispSlider.value);
          if (dispReadout) {
            dispReadout.textContent = `${this.state.dispersionMult.toFixed(2)}×`;
          }
        });
      }
    }

    setCut(cutIndex) {
      const idx = Math.max(0, Math.min(3, cutIndex));
      if (idx === this.state.cutTo) return;
      this.state.cutFrom = this.state.cutTo;
      this.state.cutTo = idx;
      this.state.cutBlend = 0;

      document.querySelectorAll('#cut-controls .seg-btn').forEach((b) => {
        b.classList.toggle('is-active', Number(b.dataset.cut) === idx);
      });
      const teleCut = document.getElementById('tele-cut');
      if (teleCut) teleCut.textContent = CUT_META[idx].name;

      if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(idx + 2);
    }

    setMedium(key) {
      if (!MEDIUM_META[key]) return;
      this.state.mediumKey = key;
      const m = MEDIUM_META[key];

      document.querySelectorAll('#medium-controls .seg-btn').forEach((b) => {
        b.classList.toggle('is-active', b.dataset.medium === key);
      });
      const teleMed = document.getElementById('tele-medium');
      const teleDisp = document.getElementById('tele-disp');
      if (teleMed) teleMed.textContent = m.label;
      if (teleDisp) teleDisp.textContent = m.dispLabel;

      if (window.PRISMA.audio) window.PRISMA.audio.playFacetGlint(Object.keys(MEDIUM_META).indexOf(key));
    }

    setQuality(mode) {
      this.state.quality = mode === 'ultra' ? 1.0 : 0.4;
      this.resize();
    }

    resize() {
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const maxDpr = this.state.quality > 0.5 ? 1.5 : 1.0;
      const dpr = Math.min(window.devicePixelRatio || 1, maxDpr);
      this.canvas.width = Math.max(1, Math.floor(rect.width * dpr));
      this.canvas.height = Math.max(1, Math.floor(rect.height * dpr));
      if (this.gl) {
        this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      }
    }

    _startLoop() {
      const step = (ts) => {
        this.rafId = requestAnimationFrame(step);
        if (!this.isVisible) {
          this.state.lastTs = ts;
          return;
        }
        const dt = this.state.lastTs ? Math.min(0.05, (ts - this.state.lastTs) / 1000) : 0.016;
        this.state.lastTs = ts;

        this._update(dt);
        if (this.gl) {
          this._renderWebGL();
        } else if (this.ctx2d) {
          this._renderFallback2D();
        }
      };
      this.rafId = requestAnimationFrame(step);
    }

    _update(dt) {
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const speed = reduced ? 0.15 : 1.0;

      this.state.time += dt * speed;
      if (this.state.cutBlend < 1) {
        this.state.cutBlend = Math.min(1, this.state.cutBlend + dt * 2.4);
      }

      // Smooth pointer tracking
      this.state.mouseX += (this.state.targetMouseX - this.state.mouseX) * 0.06;
      this.state.mouseY += (this.state.targetMouseY - this.state.mouseY) * 0.06;

      if (!this.state.dragging) {
        // Return gently to serene sculptural rotation velocity
        this.state.velX += (0.0046 * speed - this.state.velX) * 0.035;
        this.state.velY *= 0.93;
        this.state.rotX += this.state.velX;
        const idlePitch = -0.24 + Math.sin(this.state.time * 0.42) * 0.09 + this.state.mouseY * 0.18;
        this.state.rotY += (idlePitch - this.state.rotY) * 0.035 + this.state.velY;
      }

      // Telemetry FPS readout (updates every ~0.6s)
      this.state.fpsAccum += dt;
      this.state.fpsFrames += 1;
      if (this.state.fpsAccum >= 0.65) {
        this.state.fps = Math.round(this.state.fpsFrames / this.state.fpsAccum);
        this.state.fpsAccum = 0;
        this.state.fpsFrames = 0;
        const el = document.getElementById('tele-fps');
        if (el) el.textContent = `${Math.min(120, this.state.fps)} FPS · ${this.rendererMode}`;
      }
    }

    _renderWebGL() {
      const gl = this.gl;
      const u = this.uniforms;
      const s = this.state;
      const m = MEDIUM_META[s.mediumKey];
      const w = this.canvas.width;
      const h = this.canvas.height;
      const wide = window.innerWidth >= 1060;

      // Position crystal gracefully in unobstructed focal pocket
      const cx = wide ? 0.22 : 0.0;
      const cy = wide ? 0.04 : 0.27;
      const scale = wide ? 0.78 : 0.52;
      const audioEnergy = window.PRISMA.audio ? window.PRISMA.audio.getEnergy() : 0;

      gl.uniform2f(u.uRes, w, h);
      gl.uniform1f(u.uTime, s.time);
      gl.uniform2f(u.uMouse, s.mouseX, s.mouseY);
      gl.uniform2f(u.uRot, s.rotX + s.mouseX * 0.25, s.rotY);
      gl.uniform2f(u.uCenter, cx, cy);
      gl.uniform1f(u.uScale, scale);
      gl.uniform1f(u.uCutFrom, s.cutFrom);
      gl.uniform1f(u.uCutTo, s.cutTo);
      gl.uniform1f(u.uCutBlend, s.cutBlend);
      gl.uniform1f(u.uIOR, m.ior);
      gl.uniform1f(u.uDispersion, m.baseDisp * s.dispersionMult);
      gl.uniform3f(u.uAbsorb, m.absorb[0], m.absorb[1], m.absorb[2]);
      gl.uniform3f(u.uTint, m.tint[0], m.tint[1], m.tint[2]);
      gl.uniform1f(u.uIridescence, m.iridescence);
      gl.uniform1f(u.uAudio, audioEnergy);
      gl.uniform1f(u.uQuality, s.quality);

      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }

    _renderFallback2D() {
      const ctx = this.ctx2d;
      const w = this.canvas.width;
      const h = this.canvas.height;
      const s = this.state;
      const wide = window.innerWidth >= 1060;
      const cx = wide ? w * 0.61 : w * 0.5;
      const cy = wide ? h * 0.46 : h * 0.23;
      const r = Math.min(w, h) * (wide ? 0.20 : 0.16);

      ctx.fillStyle = '#04060d';
      ctx.fillRect(0, 0, w, h);

      // Luminous spectral radial backdrop + projected caustic rays
      const grad = ctx.createRadialGradient(cx, cy, r * 0.08, cx, cy, r * 2.5);
      grad.addColorStop(0, 'rgba(130, 224, 255, 0.26)');
      grad.addColorStop(0.45, 'rgba(156, 120, 255, 0.11)');
      grad.addColorStop(1, 'rgba(4, 5, 10, 0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, w, h);

      ctx.save();
      ctx.translate(cx, cy);
      ctx.globalCompositeOperation = 'lighter';
      for (let k = 0; k < 6; k++) {
        const a = (k / 6) * Math.PI * 2 + s.rotX * 0.5;
        const rayG = ctx.createRadialGradient(0, 0, r * 0.2, 0, 0, r * 2.4);
        rayG.addColorStop(0, `hsla(${(k * 58 + s.time * 20) % 360}, 90%, 72%, 0.14)`);
        rayG.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.arc(0, 0, r * 2.4, a - 0.14, a + 0.14);
        ctx.closePath();
        ctx.fillStyle = rayG;
        ctx.fill();
      }

      // Projected rotating 3D faceted crystal wireframe + translucent facets
      const sides = 8;
      const topY = -r * 0.65;
      const midY = -r * 0.12;
      const botY = r * 0.92;
      const ringTop = [];
      const ringMid = [];

      for (let i = 0; i < sides; i++) {
        const a = (i / sides) * Math.PI * 2 + s.rotX;
        ringTop.push({ x: Math.cos(a) * r * 0.52, y: topY + Math.sin(a) * r * 0.14 });
        ringMid.push({ x: Math.cos(a) * r * 0.92, y: midY + Math.sin(a) * r * 0.22 });
      }

      ctx.globalCompositeOperation = 'lighter';
      for (let i = 0; i < sides; i++) {
        const j = (i + 1) % sides;
        const hue = ((i * 42 + s.time * 24) % 360);

        // Crown facet
        ctx.beginPath();
        ctx.moveTo(ringTop[i].x, ringTop[i].y);
        ctx.lineTo(ringTop[j].x, ringTop[j].y);
        ctx.lineTo(ringMid[j].x, ringMid[j].y);
        ctx.lineTo(ringMid[i].x, ringMid[i].y);
        ctx.closePath();
        ctx.fillStyle = `hsla(${hue}, 82%, 72%, 0.16)`;
        ctx.strokeStyle = `hsla(${hue}, 90%, 84%, 0.55)`;
        ctx.lineWidth = 1.2;
        ctx.fill();
        ctx.stroke();

        // Pavilion facet
        ctx.beginPath();
        ctx.moveTo(ringMid[i].x, ringMid[i].y);
        ctx.lineTo(ringMid[j].x, ringMid[j].y);
        ctx.lineTo(0, botY);
        ctx.closePath();
        ctx.fillStyle = `hsla(${(hue + 40) % 360}, 85%, 64%, 0.12)`;
        ctx.fill();
        ctx.stroke();
      }
      ctx.restore();
    }
  }

  window.PRISMA.initHero = function () {
    const canvas = document.getElementById('hero-canvas');
    if (!canvas) return null;
    const stage = new HeroCrystalStage(canvas);
    window.PRISMA.hero = stage;
    return stage;
  };
})();
