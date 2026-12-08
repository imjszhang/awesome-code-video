/* ==========================================================================
   AETHER — WebGL2 GLSL ES 3.00 Shader Library
   ========================================================================== */

window.AetherShaders = (function () {
  'use strict';

  // Common GLSL 3D procedural noise, FBM & blackbody helpers
  const NOISE_GLSL = /* glsl */ `
float hash11(float p) {
  p = fract(p * 0.1031);
  p *= p + 33.33;
  p *= p + p;
  return fract(p);
}

float hash12(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

float hash13(vec3 p3) {
  p3 = fract(p3 * 0.1031);
  p3 += dot(p3, p3.zyx + 31.32);
  return fract((p3.x + p3.y) * p3.z);
}

vec3 hash33(vec3 p3) {
  p3 = fract(p3 * vec3(0.1031, 0.1030, 0.0973));
  p3 += dot(p3, p3.yxz + 33.33);
  return fract((p3.xxy + p3.yxx) * p3.zyx);
}

float noise3D(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);

  float n000 = hash13(i + vec3(0.0, 0.0, 0.0));
  float n100 = hash13(i + vec3(1.0, 0.0, 0.0));
  float n010 = hash13(i + vec3(0.0, 1.0, 0.0));
  float n110 = hash13(i + vec3(1.0, 1.0, 0.0));
  float n001 = hash13(i + vec3(0.0, 0.0, 1.0));
  float n101 = hash13(i + vec3(1.0, 0.0, 1.0));
  float n011 = hash13(i + vec3(0.0, 1.0, 1.0));
  float n111 = hash13(i + vec3(1.0, 1.0, 1.0));

  float nx00 = mix(n000, n100, f.x);
  float nx10 = mix(n010, n110, f.x);
  float nx01 = mix(n001, n101, f.x);
  float nx11 = mix(n011, n111, f.x);

  float nxy0 = mix(nx00, nx10, f.y);
  float nxy1 = mix(nx01, nx11, f.y);
  return mix(nxy0, nxy1, f.z);
}

float fbm3(vec3 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 4; i++) {
    v += a * noise3D(p);
    p = p * 2.04 + vec3(13.7, 7.1, 19.3);
    a *= 0.5;
  }
  return v;
}

float fbm5(vec3 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 5; i++) {
    v += a * noise3D(p);
    p = p * 2.03 + vec3(17.1, 31.7, 11.3);
    a *= 0.5;
  }
  return v;
}

float gyroid(vec3 p) {
  return dot(sin(p), cos(p.yzx));
}

// Smooth astrophysical blackbody curve (t in 0..1: deep crimson -> amber -> gold -> white -> electric blue)
vec3 blackbodyRamp(float t) {
  t = clamp(t, 0.0, 1.0);
  vec3 c0 = vec3(0.18, 0.02, 0.01);
  vec3 c1 = vec3(0.95, 0.24, 0.04);
  vec3 c2 = vec3(1.15, 0.62, 0.18);
  vec3 c3 = vec3(1.25, 1.06, 0.85);
  vec3 c4 = vec3(0.82, 0.96, 1.45);
  if (t < 0.25) return mix(c0, c1, t / 0.25);
  if (t < 0.52) return mix(c1, c2, (t - 0.25) / 0.27);
  if (t < 0.80) return mix(c2, c3, (t - 0.52) / 0.28);
  return mix(c3, c4, (t - 0.80) / 0.20);
}

// Procedural deep-space background sampled by ray direction (reused by Sky, Black Hole Lensing, and Nebula)
vec3 sampleDeepSpace(vec3 dir, float starIntensity) {
  vec3 d = normalize(dir);

  // Subtle deep cosmic midnight gradient
  vec3 bg = vec3(0.004, 0.006, 0.014);

  // Tilted galactic Milky Way plane
  vec3 galN = normalize(vec3(0.28, 0.86, 0.42));
  float plane = abs(dot(d, galN));
  float band = exp(-plane * 6.8);
  float wideBand = exp(-plane * 2.2);

  // Galactic longitude structure & dark dust rift
  float n1 = fbm3(d * 4.2 + vec3(2.1, 0.4, 1.7));
  float n2 = fbm3(d * 10.5 - vec3(1.3, 4.2, 2.9));
  float dustRift = smoothstep(0.36, 0.68, n2) * exp(-plane * 14.0);

  vec3 mwWarm = vec3(0.24, 0.17, 0.12) * pow(max(n1, 0.0), 1.4);
  vec3 mwCool = vec3(0.06, 0.10, 0.22) * wideBand;
  vec3 mwMagenta = vec3(0.18, 0.05, 0.14) * smoothstep(0.55, 0.88, n1) * band;
  bg += (mwWarm * band * 1.4 + mwCool * 0.7 + mwMagenta * 0.7) * (1.0 - dustRift * 0.78);

  // Multi-scale crisp procedural starfield (spherical cell hashing)
  float stars = 0.0;
  vec3 starTint = vec3(0.0);

  // Layer 1: Bright hero stars
  {
    vec3 p = d * 115.0;
    vec3 id = floor(p);
    vec3 f = fract(p) - 0.5;
    vec3 rnd = hash33(id);
    if (rnd.x > 0.962) {
      vec3 offset = (rnd - 0.5) * 0.65;
      float dist = length(f - offset);
      float core = exp(-dist * dist * 160.0);
      float halo = exp(-dist * 14.0) * 0.18;
      float bright = pow((rnd.x - 0.962) / 0.038, 1.8) * 2.6;
      vec3 col = mix(vec3(1.0, 0.74, 0.52), vec3(0.70, 0.86, 1.0), rnd.y);
      starTint += col * (core + halo) * bright;
    }
  }

  // Layer 2: Dense medium starfield (boosted near galactic plane)
  {
    vec3 p = d * 240.0;
    vec3 id = floor(p);
    vec3 f = fract(p) - 0.5;
    vec3 rnd = hash33(id + 17.3);
    float thresh = mix(0.955, 0.905, band);
    if (rnd.x > thresh) {
      vec3 offset = (rnd - 0.5) * 0.65;
      float dist = length(f - offset);
      float core = exp(-dist * dist * 190.0);
      float bright = pow((rnd.x - thresh) / (1.0 - thresh), 2.0) * 1.45;
      vec3 col = mix(vec3(1.0, 0.82, 0.68), vec3(0.75, 0.88, 1.0), rnd.z);
      starTint += col * core * bright;
    }
  }

  // Layer 3: Fine faint Milky Way dust-of-stars
  {
    vec3 p = d * 430.0;
    vec3 id = floor(p);
    vec3 f = fract(p) - 0.5;
    vec3 rnd = hash33(id + 53.9);
    float thresh = mix(0.96, 0.89, band);
    if (rnd.x > thresh) {
      float dist = length(f - (rnd - 0.5) * 0.5);
      float core = exp(-dist * dist * 210.0);
      starTint += vec3(0.84, 0.90, 1.0) * core * 0.55 * rnd.y;
    }
  }

  return bg + starTint * starIntensity;
}
`;

  // --------------------------------------------------------------------------
  // 1. Fullscreen Triangle Vertex Shader (shared by sky, raymarchers, post-FX)
  // --------------------------------------------------------------------------
  const FULLSCREEN_VS = /* glsl */ `#version 300 es
precision highp float;
out vec2 vUv;
void main() {
  vec2 pos = vec2((gl_VertexID == 1) ? 3.0 : -1.0, (gl_VertexID == 2) ? 3.0 : -1.0);
  vUv = pos * 0.5 + 0.5;
  gl_Position = vec4(pos, 0.9999, 1.0);
}
`;

  // --------------------------------------------------------------------------
  // 2. Deep Space Skybox & Warp Streaks Fragment Shader
  // --------------------------------------------------------------------------
  const SKY_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform vec3 uCamForward;
uniform float uTanHalfFov;
uniform float uAspect;
uniform float uTime;
uniform float uWarpAmount;
uniform float uSkyDim;

${NOISE_GLSL}

void main() {
  vec2 ndc = vUv * 2.0 - 1.0;
  vec3 rayDir = normalize(
    uCamForward +
    uCamRight * (ndc.x * uAspect * uTanHalfFov) +
    uCamUp * (ndc.y * uTanHalfFov)
  );

  vec3 col = sampleDeepSpace(rayDir, 1.0) * uSkyDim;

  // Subtle radial relativistic warp streaks when flying between cosmic scales
  if (uWarpAmount > 0.005) {
    float r = length(ndc * vec2(uAspect, 1.0));
    float angle = atan(ndc.y, ndc.x);
    float streakSeed = hash11(floor(angle * 48.0));
    float radialWave = fract(r * 1.6 - uTime * (4.0 + streakSeed * 5.0) + streakSeed * 10.0);
    float streak = smoothstep(0.0, 0.15, radialWave) * smoothstep(0.65, 0.15, radialWave);
    float radialMask = smoothstep(0.12, 0.85, r);
    float thin = pow(max(0.0, cos(fract(angle * 48.0) * 6.28318 - 3.14159)), 8.0);
    vec3 warpCol = mix(vec3(0.45, 0.82, 1.4), vec3(0.95, 0.85, 1.3), streakSeed);
    col += warpCol * streak * radialMask * thin * uWarpAmount * 1.4;
  }

  fragColor = vec4(col, 1.0);
}
`;

  // --------------------------------------------------------------------------
  // 3. Relativistic Kerr/Schwarzschild Black Hole Raymarching Shader
  // --------------------------------------------------------------------------
  const BLACKHOLE_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform vec3 uCamForward;
uniform float uTanHalfFov;
uniform float uAspect;
uniform float uTime;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  vec2 ndc = vUv * 2.0 - 1.0;
  vec3 ro = uCamPos;
  vec3 rd = normalize(
    uCamForward +
    uCamRight * (ndc.x * uAspect * uTanHalfFov) +
    uCamUp * (ndc.y * uTanHalfFov)
  );

  // Schwarzschild radius & accretion disk parameters
  const float RS = 1.0;
  const float ISCO = 2.35;
  const float DISK_OUTER = 11.2;

  // Tilt the black hole spin axis slightly for dramatic cinematic framing
  float tilt = 0.12;
  float ct = cos(tilt), st = sin(tilt);
  mat3 tiltMat = mat3(
    1.0, 0.0, 0.0,
    0.0,  ct, -st,
    0.0,  st,  ct
  );
  vec3 pos = tiltMat * ro;
  vec3 dir = normalize(tiltMat * rd);

  // Conserved specific angular momentum h = |r x v| for null geodesic bending
  vec3 L = cross(pos, dir);
  float h2 = dot(L, L);

  vec3 accumLight = vec3(0.0);
  float transmittance = 1.0;
  bool absorbed = false;
  float minR = 1e6;

  // Dither first step slightly to eliminate any visible volumetric stepping rings
  float dither = hash12(gl_FragCoord.xy + fract(uTime) * 37.0);
  float stepBias = 0.85 + 0.3 * dither;

  for (int i = 0; i < 128; i++) {
    float r = length(pos);
    minR = min(minR, r);

    // Event horizon capture
    if (r < RS * 1.02) {
      absorbed = true;
      break;
    }

    // Escaped to infinity
    if (r > 48.0 && dot(pos, dir) > 0.0) {
      break;
    }

    // Adaptive geodesic step size (fine near photon sphere & disk plane)
    float distPlane = abs(pos.y);
    float dt = clamp(r * 0.075, 0.045, 0.85);
    if (r < DISK_OUTER * 1.2 && distPlane < 1.8) {
      dt = min(dt, max(0.055, distPlane * 0.32 + 0.035));
    }
    if (i == 0) dt *= stepBias;

    // Exact Schwarzschild null geodesic deflection: d^2 r / d lambda^2 = -1.5 * rs * h^2 * r / r^5
    float r2 = r * r;
    float invR5 = 1.0 / (r2 * r2 * r + 1e-4);
    vec3 accel = -1.5 * RS * h2 * pos * invR5;

    vec3 prevPos = pos;
    dir = normalize(dir + accel * dt);
    pos += dir * dt;

    // Relativistic Photon Ring glow near r = 1.5 * RS
    float photonProx = exp(-pow((r - 1.52 * RS) / 0.16, 2.0));
    accumLight += vec3(1.15, 0.88, 0.62) * photonProx * 0.022 * dt * transmittance;

    // Volumetric Magnetohydrodynamic Accretion Disk
    float cylR = length(pos.xz);
    if (cylR > ISCO * 0.88 && cylR < DISK_OUTER && abs(pos.y) < 1.35) {
      float radialNorm = clamp((cylR - ISCO) / (DISK_OUTER - ISCO), 0.0, 1.0);
      // Flared thin disk thickness
      float halfThick = mix(0.075, 0.42, pow(radialNorm, 1.25));
      float vertProfile = exp(-pow(pos.y / halfThick, 2.0));

      if (vertProfile > 0.01) {
        // Inner soft edge + outer gradual fade
        float innerEdge = smoothstep(ISCO * 0.88, ISCO * 1.22, cylR);
        float outerEdge = 1.0 - smoothstep(DISK_OUTER * 0.55, DISK_OUTER, cylR);

        // Differential Keplerian orbital shear
        float angle = atan(pos.z, pos.x);
        float omega = 1.65 / pow(max(cylR, 1.2), 1.25);
        float shearAngle = angle + uTime * omega + 3.8 * log(max(cylR, 1.0));

        // Spiral plasma filaments in polar-warped 3D noise
        vec3 nCoord = vec3(
          cos(shearAngle) * 2.2 + cylR * 0.45,
          pos.y * 3.8,
          sin(shearAngle) * 2.2 + cylR * 0.45
        );
        float swirl1 = fbm3(nCoord * 1.25);
        float swirl2 = noise3D(vec3(cylR * 2.6 - uTime * 0.35, shearAngle * 3.0, pos.y * 4.0));
        float rings = 0.62 + 0.38 * sin(cylR * 4.8 + swirl1 * 4.5);
        float filament = smoothstep(0.22, 0.82, swirl1 * 0.72 + swirl2 * 0.28) * rings;

        float density = vertProfile * innerEdge * outerEdge * (0.32 + 1.15 * filament);

        // Relativistic Doppler beaming: tangential velocity v = sqrt(0.5 * RS / r)
        vec3 tangent = normalize(vec3(-pos.z, 0.0, pos.x));
        float beta = clamp(sqrt(0.65 * RS / max(cylR, 1.2)), 0.0, 0.62);
        // Rays going toward camera vs disk velocity: positive dot(tangent, -dir) means plasma approaches observer
        float vDot = dot(tangent, -dir);
        float gamma = inversesqrt(max(0.15, 1.0 - beta * beta));
        float doppler = 1.0 / (gamma * (1.0 - beta * vDot));
        float beaming = clamp(pow(doppler, 2.85), 0.22, 3.6);

        // Temperature profile T(r) ~ r^(-0.75) shifted by Doppler factor
        float temp = pow(1.0 - radialNorm, 0.82);
        float shiftedTemp = clamp(temp * mix(0.68, 1.38, clamp((doppler - 0.55) / 1.1, 0.0, 1.0)), 0.04, 1.0);
        vec3 plasmaCol = blackbodyRamp(shiftedTemp);

        // Extra incandescent inner rim brilliance
        float innerGlow = exp(-radialNorm * 5.2) * 1.65;
        vec3 emission = plasmaCol * (1.15 + innerGlow) * beaming * density;

        accumLight += emission * dt * 1.35 * transmittance;
        transmittance *= exp(-density * dt * 0.55);
        if (transmittance < 0.015) break;
      }
    }

    // Subtle Relativistic Astrophysical Polar Jets
    if (abs(pos.y) > 1.4 && cylR < 2.2) {
      float jetR = 0.16 + abs(pos.y) * 0.11;
      float jetCore = exp(-pow(cylR / jetR, 2.0));
      float jetFade = smoothstep(1.4, 3.2, abs(pos.y)) * exp(-abs(pos.y) * 0.14);
      float helix = 0.6 + 0.4 * sin(pos.y * 2.4 - uTime * 3.2 + atan(pos.z, pos.x) * 2.0);
      vec3 jetCol = vec3(0.32, 0.58, 1.35) * jetCore * jetFade * helix;
      accumLight += jetCol * dt * 0.09 * transmittance;
    }

    // Check thin-plane crossing sharpen for crisp gravitational lensed secondary arcs
    if (prevPos.y * pos.y < 0.0) {
      float tCross = abs(prevPos.y) / (abs(prevPos.y) + abs(pos.y) + 1e-6);
      vec3 crossP = mix(prevPos, pos, tCross);
      float cr = length(crossP.xz);
      if (cr > ISCO * 0.92 && cr < DISK_OUTER * 0.96) {
        float rn = clamp((cr - ISCO) / (DISK_OUTER - ISCO), 0.0, 1.0);
        float cAng = atan(crossP.z, crossP.x) + uTime * (1.65 / pow(cr, 1.25)) + 3.5 * log(cr);
        float cTex = 0.55 + 0.45 * sin(cr * 6.5 + noise3D(vec3(cos(cAng) * 3.0, cr, sin(cAng) * 3.0)) * 5.0);
        vec3 tang = normalize(vec3(-crossP.z, 0.0, crossP.x));
        float beta = clamp(sqrt(0.65 / cr), 0.0, 0.62);
        float dop = 1.0 / (inversesqrt(max(0.15, 1.0 - beta * beta)) * (1.0 - beta * dot(tang, -dir)));
        vec3 arcCol = blackbodyRamp(clamp(pow(1.0 - rn, 0.78) * dop * 0.85, 0.05, 1.0));
        float arcStrength = smoothstep(ISCO * 0.92, ISCO * 1.15, cr) * (1.0 - smoothstep(DISK_OUTER * 0.65, DISK_OUTER, cr));
        accumLight += arcCol * arcStrength * cTex * pow(clamp(dop, 0.4, 2.0), 2.0) * 0.24 * transmittance;
      }
    }
  }

  // Gravitationally lensed deep-space background for escaping photons
  vec3 finalCol = accumLight;
  if (!absorbed) {
    // Undo tilt so background stars stay consistent with camera orientation
    vec3 bentWorldDir = transpose(tiltMat) * normalize(dir);
    vec3 lensedSky = sampleDeepSpace(bentWorldDir, 1.15);
    // Subtle Einstein-ring magnification sheen near critical impact parameter
    float einsteinBoost = 1.0 + 0.55 * exp(-pow((minR - 1.65) / 0.55, 2.0));
    finalCol += lensedSky * transmittance * einsteinBoost;
  } else {
    // Crisp dark event horizon silhouette with razor-thin fiery photon ring rim
    float rim = exp(-pow((minR - 1.02) / 0.07, 2.0));
    finalCol += vec3(1.4, 0.95, 0.55) * rim * 0.14 * transmittance;
  }

  fragColor = vec4(finalCol, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 4. Volumetric 3D Stellar Nursery / Emission Nebula Raymarcher
  // --------------------------------------------------------------------------
  const NEBULA_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform vec3 uCamForward;
uniform float uTanHalfFov;
uniform float uAspect;
uniform float uTime;
uniform float uAlpha;

${NOISE_GLSL}

// Sample sculpted cosmic cloud density + ionization region
vec2 nebulaField(vec3 p) {
  float rad = length(p * vec3(0.75, 1.05, 0.78));
  float envelope = smoothstep(13.5, 2.2, rad);
  if (envelope < 0.005) return vec2(0.0);

  // Slow galactic drift & domain warp
  vec3 q = p * 0.21 + vec3(0.0, -uTime * 0.008, uTime * 0.005);
  float g1 = gyroid(q * 2.1 + vec3(1.2, 0.4, 2.3));
  float g2 = gyroid(q * 4.4 - vec3(g1 * 0.65));
  vec3 warp = vec3(g1, g2, g1 - g2) * 0.55;

  float baseNoise = fbm3(q * 1.85 + warp);
  float fineFilaments = fbm3(q * 4.2 - warp * 0.7);

  // Carved ionized central cavity around newborn OB protostar cluster
  float cavity = smoothstep(1.2, 4.6, length(p - vec3(0.4, 0.2, 0.0)));
  // Pillar-like vertical dust fingers rising into the ionized cavity
  float pillar = smoothstep(0.42, 0.80, baseNoise * 0.72 + fineFilaments * 0.28 + 0.18 * g2);
  float density = pillar * envelope * mix(0.28, 1.0, cavity);

  // Dust lane darkness factor (dense cool cores)
  float ionization = smoothstep(0.35, 0.78, fineFilaments) * (1.2 - cavity * 0.6);
  return vec2(max(0.0, density - 0.12), clamp(ionization, 0.0, 1.0));
}

void main() {
  vec2 ndc = vUv * 2.0 - 1.0;
  vec3 ro = uCamPos;
  vec3 rd = normalize(
    uCamForward +
    uCamRight * (ndc.x * uAspect * uTanHalfFov) +
    uCamUp * (ndc.y * uTanHalfFov)
  );

  // Ray-sphere intersection against bounding sphere R = 16.0
  float R = 16.5;
  float b = dot(ro, rd);
  float c = dot(ro, ro) - R * R;
  float disc = b * b - c;

  vec3 bgSky = sampleDeepSpace(rd, 1.1);
  if (disc < 0.0) {
    fragColor = vec4(bgSky, uAlpha);
    return;
  }

  float sq = sqrt(disc);
  float tMin = max(0.2, -b - sq);
  float tMax = max(tMin, -b + sq);

  // Embedded blazing protostars illuminating the nebula from within
  vec3 starPos0 = vec3(0.35, 0.25, 0.1);
  vec3 starCol0 = vec3(0.68, 0.92, 1.55) * 2.2;
  vec3 starPos1 = vec3(-3.8, -1.2, 2.2);
  vec3 starCol1 = vec3(1.55, 0.52, 0.78) * 1.5;
  vec3 starPos2 = vec3(4.1, 1.8, -2.5);
  vec3 starCol2 = vec3(1.45, 0.95, 0.48) * 1.4;
  vec3 starPos3 = vec3(-1.4, 3.2, -3.4);
  vec3 starCol3 = vec3(0.55, 0.85, 1.4) * 1.1;

  const int STEPS = 54;
  float dt = (tMax - tMin) / float(STEPS);
  float dither = hash12(gl_FragCoord.xy + fract(uTime * 0.5) * 19.0);
  float t = tMin + dt * dither;

  vec3 accum = vec3(0.0);
  float trans = 1.0;

  for (int i = 0; i < STEPS; i++) {
    vec3 p = ro + rd * t;
    vec2 nf = nebulaField(p);
    float dens = nf.x;

    if (dens > 0.004) {
      float ion = nf.y;

      // Distance lighting from embedded protostars + directional rim contrast
      float d0 = length(p - starPos0);
      float d1 = length(p - starPos1);
      float d2 = length(p - starPos2);
      float d3 = length(p - starPos3);

      // Anisotropic forward scatter boost toward central star
      float cosT = dot(rd, normalize(starPos0 - p));
      float phase = 0.65 + 0.65 * pow(max(0.0, cosT), 3.0);

      vec3 light =
        starCol0 * phase / (1.0 + d0 * d0 * 0.16) +
        starCol1 / (1.0 + d1 * d1 * 0.14) +
        starCol2 / (1.0 + d2 * d2 * 0.14) +
        starCol3 / (1.0 + d3 * d3 * 0.18);

      // Carina / Hubble-palette astrophysical emission colors (O-III teal, H-alpha crimson, S-II gold)
      vec3 colTeal = vec3(0.14, 0.62, 0.82);
      vec3 colCrimson = vec3(0.95, 0.22, 0.44);
      vec3 colGold = vec3(1.05, 0.64, 0.22);
      vec3 colDarkDust = vec3(0.06, 0.03, 0.05);

      float edgeIon = smoothstep(0.18, 0.62, dens) * (1.0 - smoothstep(0.55, 0.92, dens));
      vec3 gasCol = mix(colCrimson, colTeal, smoothstep(0.25, 0.78, ion));
      gasCol = mix(gasCol, colGold, edgeIon * 0.72);
      // Dense pillar cores absorb light and glow softly dark amber-violet
      float coreShadow = smoothstep(0.45, 0.90, dens);
      vec3 finalEmit = mix(gasCol * (0.28 + light * 0.95), colDarkDust + light * 0.12, coreShadow * 0.72);

      float stepAlpha = 1.0 - exp(-dens * dt * 0.42);
      accum += finalEmit * stepAlpha * trans * 1.45;
      trans *= (1.0 - stepAlpha * 0.88);
      if (trans < 0.02) break;
    }

    t += dt;
  }

  // Render crisp glowing protostars directly along view ray (with optical corona & cross flare)
  vec3 protostarGlow = vec3(0.0);
  vec3 sPos[4] = vec3[4](starPos0, starPos1, starPos2, starPos3);
  vec3 sCol[4] = vec3[4](starCol0, starCol1, starCol2, starCol3);
  for (int k = 0; k < 4; k++) {
    vec3 toStar = sPos[k] - ro;
    float proj = dot(toStar, rd);
    if (proj > 0.0) {
      float perp = length(toStar - rd * proj);
      float angular = perp / max(proj, 0.5);
      float core = exp(-angular * angular * 11000.0) * 3.8;
      float halo = exp(-angular * 28.0) * 0.42;
      protostarGlow += sCol[k] * (core + halo) * (0.35 + 0.65 * trans);
    }
  }

  vec3 col = accum + protostarGlow + bgSky * trans;
  fragColor = vec4(col, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 5. Big Bang & Cosmic Evolution Volumetric Timeline Shader (0 -> 13.8 Gyr)
  // --------------------------------------------------------------------------
  const BIGBANG_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform vec3 uCamForward;
uniform float uTanHalfFov;
uniform float uAspect;
uniform float uTime;
uniform float uEpoch; // 0.0 (Planck Singularity) -> 1.0 (13.8 Gyr Present)

${NOISE_GLSL}

void main() {
  vec2 ndc = vUv * 2.0 - 1.0;
  vec3 ro = uCamPos;
  vec3 rd = normalize(
    uCamForward +
    uCamRight * (ndc.x * uAspect * uTanHalfFov) +
    uCamUp * (ndc.y * uTanHalfFov)
  );

  // Expanding universe scale factor a(t)
  float inflation = smoothstep(0.0, 0.16, uEpoch);
  float expansion = 0.6 + pow(uEpoch, 0.72) * 14.5 + inflation * 2.4;

  // Bounding radius of observable horizon sphere
  float horizonR = max(1.8, expansion);
  float b = dot(ro, rd);
  float c = dot(ro, ro) - horizonR * horizonR;
  float disc = b * b - c;

  vec3 col = vec3(0.003, 0.004, 0.01);

  // Phase weights across cosmic history
  float wSingularity = 1.0 - smoothstep(0.0, 0.14, uEpoch);
  float wCMB = smoothstep(0.04, 0.16, uEpoch) * (1.0 - smoothstep(0.28, 0.52, uEpoch));
  float wDawn = smoothstep(0.26, 0.50, uEpoch) * (1.0 - smoothstep(0.75, 0.96, uEpoch));
  float wModern = smoothstep(0.45, 0.85, uEpoch);

  // 1. Planck Singularity & Inflationary Shockwave Flash
  if (wSingularity > 0.005) {
    float closest = length(cross(ro, rd));
    float singCore = exp(-closest * closest * (5.5 - uEpoch * 26.0));
    float ringR = 0.5 + uEpoch * 36.0;
    float shockRing = exp(-pow((closest - ringR) / (0.35 + uEpoch * 4.0), 2.0));
    float qRipple = fbm3(rd * 8.0 + vec3(uTime * 1.4));
    vec3 singCol = mix(vec3(0.85, 0.92, 1.8), vec3(1.8, 1.35, 0.95), qRipple);
    col += singCol * (singCore * 3.8 + shockRing * 1.65) * wSingularity;
  }

  // 2. Volumetric Raymarch inside Expanding Spacetime Horizon
  if (disc > 0.0) {
    float sq = sqrt(disc);
    float tMin = max(0.2, -b - sq);
    float tMax = max(tMin, -b + sq);
    const int STEPS = 44;
    float dt = (tMax - tMin) / float(STEPS);
    float dither = hash12(gl_FragCoord.xy + fract(uTime) * 13.0);
    float t = tMin + dt * dither;

    vec3 accum = vec3(0.0);
    float trans = 1.0;

    for (int i = 0; i < STEPS; i++) {
      vec3 p = ro + rd * t;
      float r = length(p);
      float rn = r / horizonR;
      // Comoving coordinates stretch outward with cosmic expansion
      vec3 comoving = p / max(0.85, expansion * 0.22);

      // Baryon Acoustic Oscillations & Recombination CMB plasma
      if (wCMB > 0.01) {
        float acoustic = fbm3(comoving * 1.65 + vec3(0.0, uTime * 0.06, 0.0));
        float shell = exp(-pow((rn - 0.78) / 0.26, 2.0)) * 0.8 + (1.0 - rn) * 0.45;
        // Cooling from 10,000K white-gold -> 3,000K warm orange -> deep crimson infrared
        float coolT = clamp(1.0 - (uEpoch - 0.06) * 2.4, 0.08, 0.95);
        vec3 cmbCol = blackbodyRamp(clamp(coolT + (acoustic - 0.5) * 0.42, 0.05, 1.0));
        float dCMB = shell * (0.25 + 0.85 * acoustic) * wCMB;
        accum += cmbCol * dCMB * dt * 0.34 * trans;
        trans *= exp(-dCMB * dt * 0.14);
      }

      // Cosmic Dawn & Modern Cosmic Web Filament Condensation
      float webWeight = max(wDawn, wModern);
      if (webWeight > 0.01) {
        // Ridged cellular filaments (1 - |gyroid|) create genuine cosmic web strands!
        float gA = abs(gyroid(comoving * 1.15 + vec3(0.6, 1.1, 0.3)));
        float gB = abs(gyroid(comoving * 2.25 - vec3(gA * 0.55)));
        float ridge = pow(max(0.0, 1.0 - gA * 0.72), 4.2) * pow(max(0.0, 1.0 - gB * 0.55), 2.0);
        float node = smoothstep(0.45, 0.95, ridge);
        float radialFade = smoothstep(1.0, 0.35, rn);

        vec3 dawnCol = mix(vec3(0.18, 0.22, 0.72), vec3(0.75, 0.92, 1.65), node);
        vec3 modCol = mix(vec3(0.28, 0.14, 0.62), vec3(1.25, 0.86, 0.52), node);
        vec3 filCol = mix(dawnCol, modCol, smoothstep(0.45, 0.85, uEpoch));

        float dWeb = ridge * radialFade * webWeight;
        accum += filCol * dWeb * dt * 0.62 * trans;
      }

      if (trans < 0.05) break;
      t += dt;
    }

    // Glowing horizon shell edge (surface of last scattering / cosmological horizon)
    float edgeGlow = pow(max(0.0, 1.0 - abs(dot(normalize(ro + rd * tMin), rd))), 2.8);
    vec3 horCol = mix(vec3(1.2, 0.52, 0.18), vec3(0.22, 0.36, 0.85), smoothstep(0.22, 0.65, uEpoch));
    col += accum + horCol * edgeGlow * 0.28 * smoothstep(0.02, 0.18, uEpoch);
  }

  // Background stars emerge after Recombination clears the cosmic fog
  col += sampleDeepSpace(rd, smoothstep(0.28, 0.68, uEpoch) * 0.75);

  fragColor = vec4(col, 1.0);
}
`;

  // --------------------------------------------------------------------------
  // 6. Volumetric Cosmic Web Background Filaments Shader (Scale 4)
  // --------------------------------------------------------------------------
  const COSMIC_WEB_BG_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform vec3 uCamForward;
uniform float uTanHalfFov;
uniform float uAspect;
uniform float uTime;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  vec2 ndc = vUv * 2.0 - 1.0;
  vec3 ro = uCamPos * 0.085;
  vec3 rd = normalize(
    uCamForward +
    uCamRight * (ndc.x * uAspect * uTanHalfFov) +
    uCamUp * (ndc.y * uTanHalfFov)
  );

  float R = 16.0;
  float b = dot(ro, rd);
  float c = dot(ro, ro) - R * R;
  float disc = b * b - c;

  vec3 col = vec3(0.004, 0.005, 0.014) + sampleDeepSpace(rd, 0.45) * 0.4;

  if (disc > 0.0) {
    float sq = sqrt(disc);
    float tMin = max(0.15, -b - sq);
    float tMax = max(tMin, -b + sq);
    const int STEPS = 38;
    float dt = (tMax - tMin) / float(STEPS);
    float dither = hash12(gl_FragCoord.xy);
    float t = tMin + dt * dither;

    vec3 accum = vec3(0.0);
    for (int i = 0; i < STEPS; i++) {
      vec3 p = ro + rd * t;
      float rad = length(p);
      float env = smoothstep(R, 3.0, rad);

      vec3 q = p * 0.46;
      float g1 = abs(gyroid(q + vec3(0.4, 0.8, 1.2)));
      float g2 = abs(gyroid(q * 1.95 - vec3(g1 * 0.55) + vec3(0.0, uTime * 0.015, 0.0)));
      float filament = pow(max(0.0, 1.0 - g1 * 0.72), 4.6) * pow(max(0.0, 1.0 - g2 * 0.52), 1.8);
      float superNode = smoothstep(0.42, 0.92, filament);

      // Cosmological distance redshift tinting + dark-matter indigo filaments + luminous gold/cyan nodes
      float distRedshift = smoothstep(5.0, 15.0, rad);
      vec3 filCol = mix(vec3(0.14, 0.30, 0.82), vec3(0.46, 0.16, 0.68), distRedshift);
      vec3 nodeCol = mix(vec3(0.85, 0.92, 1.35), vec3(1.35, 0.82, 0.42), superNode);
      vec3 emit = mix(filCol, nodeCol, superNode);

      accum += emit * filament * env * dt * 0.42;
      t += dt;
    }
    col += accum;
  }

  fragColor = vec4(col, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 7. Procedural Coronal Star Surface Shader (Solar System Sun)
  // --------------------------------------------------------------------------
  const STAR_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;

uniform mat4 uModel;
uniform mat4 uViewProj;

out vec3 vLocalPos;
out vec3 vWorldPos;
out vec3 vWorldNormal;

void main() {
  vLocalPos = aPos;
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = normalize(mat3(uModel) * aNormal);
  gl_Position = uViewProj * wp;
}
`;

  const STAR_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vLocalPos;
in vec3 vWorldPos;
in vec3 vWorldNormal;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform float uTime;
uniform float uStarTemp; // 0 = red dwarf, 1 = G-type yellow-white Sun, 2 = blue supergiant
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos - vWorldPos);
  float ndv = clamp(dot(N, V), 0.0, 1.0);

  vec3 p = normalize(vLocalPos);
  // Animated 3D boiling convective granulation
  float flow = uTime * 0.14;
  vec3 warp = vec3(
    fbm3(p * 3.5 + vec3(flow, 0.0, -flow * 0.6)),
    fbm3(p * 3.5 + vec3(-flow * 0.7, flow, 1.7)),
    fbm3(p * 3.5 + vec3(2.3, -flow * 0.5, flow))
  );
  float gran = fbm5(p * 7.5 + warp * 1.45);
  float fine = fbm3(p * 18.0 - warp * 1.2 + vec3(0.0, flow * 1.6, 0.0));
  float plasma = gran * 0.68 + fine * 0.32;

  // Magnetic sunspot active regions + bright white-hot faculae
  float spotNoise = fbm3(p * 2.8 + vec3(flow * 0.25, 0.0, 0.0));
  float sunspot = smoothstep(0.24, 0.14, spotNoise);
  float faculae = smoothstep(0.68, 0.88, plasma);

  // Eddington solar limb darkening + fiery chromosphere rim
  float limb = pow(ndv, 0.52);
  float rimFire = pow(1.0 - ndv, 3.2);

  float tempMix = clamp(0.32 + plasma * 0.58 + faculae * 0.28 - sunspot * 0.42, 0.08, 1.0);
  if (uStarTemp < 0.5) {
    tempMix *= 0.62;
  } else if (uStarTemp > 1.5) {
    tempMix = mix(0.75, 1.0, tempMix);
  }

  vec3 col = blackbodyRamp(tempMix) * (1.2 + limb * 1.15);
  vec3 rimCol = (uStarTemp < 0.5) ? vec3(1.3, 0.28, 0.08) : vec3(1.65, 0.72, 0.18);
  col += rimCol * rimFire * 1.15;

  fragColor = vec4(col, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 8. Volumetric Solar Corona Billboard Shader
  // --------------------------------------------------------------------------
  const CORONA_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec2 aQuad;

uniform vec3 uCenter;
uniform float uRadius;
uniform vec3 uCamRight;
uniform vec3 uCamUp;
uniform mat4 uViewProj;

out vec2 vUv;

void main() {
  vUv = aQuad;
  vec3 wp = uCenter + (uCamRight * aQuad.x + uCamUp * aQuad.y) * uRadius;
  gl_Position = uViewProj * vec4(wp, 1.0);
}
`;

  const CORONA_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform float uTime;
uniform vec3 uColor;
uniform float uIntensity;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  float r = length(vUv);
  if (r > 1.0) discard;

  float ang = atan(vUv.y, vUv.x);
  // Dynamic radial coronal streamers & helmet plumes
  float s1 = noise3D(vec3(cos(ang) * 3.0, sin(ang) * 3.0, uTime * 0.22 - r * 1.4));
  float s2 = noise3D(vec3(cos(ang * 2.0) * 4.5, sin(ang * 2.0) * 4.5, uTime * 0.35 + r * 2.0));
  float rays = 0.68 + 0.58 * s1 + 0.34 * s2;

  // Soft exponential coronal falloff + subtle diffraction spikes
  float coreGlow = exp(-r * 4.6) * 2.2;
  float midCorona = exp(-r * 2.4) * rays * 0.62;
  float edgeFade = smoothstep(1.0, 0.22, r);

  // Subtle 6-point JWST-inspired optical diffraction flares
  float spikeA = exp(-abs(vUv.y) * 52.0) * exp(-abs(vUv.x) * 2.8);
  vec2 rot60 = vec2(vUv.x * 0.5 - vUv.y * 0.866, vUv.x * 0.866 + vUv.y * 0.5);
  vec2 rot120 = vec2(vUv.x * 0.5 + vUv.y * 0.866, -vUv.x * 0.866 + vUv.y * 0.5);
  float spikeB = exp(-abs(rot60.y) * 62.0) * exp(-abs(rot60.x) * 3.2);
  float spikeC = exp(-abs(rot120.y) * 62.0) * exp(-abs(rot120.x) * 3.2);
  float spikes = (spikeA + spikeB + spikeC) * 0.26;

  vec3 col = uColor * (coreGlow + midCorona + spikes) * edgeFade * uIntensity;
  fragColor = vec4(col, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 9. Procedural Multi-Archetype Planet Surface Shader
  // --------------------------------------------------------------------------
  const PLANET_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;

uniform mat4 uModel;
uniform mat4 uViewProj;

out vec3 vLocalPos;
out vec3 vWorldPos;
out vec3 vWorldNormal;

void main() {
  vLocalPos = aPos;
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = normalize(mat3(uModel) * aNormal);
  gl_Position = uViewProj * wp;
}
`;

  const PLANET_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vLocalPos;
in vec3 vWorldPos;
in vec3 vWorldNormal;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uStarPos;
uniform float uTime;
uniform int uPlanetType; // 0=Volcanic, 1=Terran, 2=GasGiant, 3=CryoIce, 4=Desert, 5=Moon, 6=MiniBlackHole
uniform float uHasRings;
uniform vec3 uRingNormal;
uniform vec2 uRingRadii; // inner, outer in world units
uniform vec3 uPlanetPos;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos - vWorldPos);
  vec3 L = normalize(uStarPos - vWorldPos);
  vec3 p = normalize(vLocalPos);

  // Special case: Rogue Miniature Black Hole / Singularity
  if (uPlanetType == 6) {
    float rim = pow(1.0 - clamp(dot(N, V), 0.0, 1.0), 3.6);
    float swirl = fbm3(p * 6.0 + vec3(uTime * 1.4, -uTime, uTime * 0.7));
    vec3 col = vec3(0.01, 0.01, 0.02) + mix(vec3(0.4, 0.75, 1.6), vec3(1.5, 0.75, 0.25), swirl) * rim * 2.8;
    fragColor = vec4(col, uAlpha);
    return;
  }

  float ndl = dot(N, L);
  float ndv = clamp(dot(N, V), 0.0, 1.0);
  float day = smoothstep(-0.14, 0.24, ndl);
  float diffuse = max(ndl, 0.0);

  // Analytical Ring Shadow onto Gas Giant surface
  float ringShadow = 1.0;
  if (uHasRings > 0.5 && ndl > -0.05) {
    float denom = dot(L, uRingNormal);
    if (abs(denom) > 0.001) {
      float tHit = dot(uPlanetPos - vWorldPos, uRingNormal) / denom;
      if (tHit > 0.0) {
        vec3 hitP = vWorldPos + L * tHit - uPlanetPos;
        float rHit = length(hitP);
        if (rHit > uRingRadii.x && rHit < uRingRadii.y) {
          float rn = (rHit - uRingRadii.x) / (uRingRadii.y - uRingRadii.x);
          float cassini = smoothstep(0.02, 0.06, abs(rn - 0.56));
          float bandDensity = (0.55 + 0.35 * sin(rn * 48.0)) * cassini;
          ringShadow = mix(1.0, 0.24, clamp(bandDensity, 0.0, 0.85));
        }
      }
    }
  }

  vec3 surfaceCol = vec3(0.5);
  vec3 emissive = vec3(0.0);
  float specMask = 0.0;
  float specPower = 36.0;
  vec3 atmoColor = vec3(0.35, 0.65, 1.0);
  float atmoStrength = 0.35;

  if (uPlanetType == 0) {
    // 0: MOLTEN VOLCANIC WORLD ("Pyros")
    float h = fbm5(p * 3.8);
    float cracks = abs(fbm3(p * 6.5 + vec3(h * 1.4)) - 0.5);
    float lava = smoothstep(0.095, 0.015, cracks) * smoothstep(0.32, 0.68, fbm3(p * 2.4 + vec3(uTime * 0.04)));
    float crust = smoothstep(0.25, 0.78, h);
    vec3 basalt = mix(vec3(0.07, 0.06, 0.07), vec3(0.22, 0.14, 0.11), crust);
    surfaceCol = basalt;
    vec3 magma = blackbodyRamp(clamp(0.38 + lava * 0.52 + 0.12 * sin(uTime * 1.6 + h * 12.0), 0.15, 0.96));
    emissive = magma * lava * 2.6;
    atmoColor = vec3(1.15, 0.42, 0.14);
    atmoStrength = 0.42;
  } else if (uPlanetType == 1) {
    // 1: TERRAN OCEAN BIOSPHERE ("Gaia Prime")
    vec3 warp = vec3(fbm3(p * 2.1), fbm3(p * 2.1 + 4.3), fbm3(p * 2.1 - 3.1));
    float elev = fbm5(p * 2.75 + warp * 0.45);
    float lat = abs(p.y);
    float seaLevel = 0.51;
    float isLand = smoothstep(seaLevel - 0.012, seaLevel + 0.018, elev);
    float polarIce = smoothstep(0.76, 0.90, lat + (elev - 0.5) * 0.25);

    // Rich ocean depth gradient
    float shallow = smoothstep(seaLevel - 0.11, seaLevel, elev);
    vec3 ocean = mix(vec3(0.015, 0.065, 0.19), vec3(0.04, 0.22, 0.36), shallow);

    // Land biomes (forest, savanna/desert, alpine rock, snow)
    float moisture = fbm3(p * 4.5 + vec3(9.2, 1.4, 3.7));
    vec3 forest = vec3(0.06, 0.19, 0.08);
    vec3 desert = vec3(0.46, 0.38, 0.24);
    vec3 mountain = vec3(0.32, 0.30, 0.28);
    vec3 land = mix(desert, forest, smoothstep(0.38, 0.65, moisture));
    land = mix(land, mountain, smoothstep(0.66, 0.80, elev));
    land = mix(land, vec3(0.88, 0.92, 0.96), smoothstep(0.79, 0.86, elev));

    surfaceCol = mix(ocean, land, isLand);
    surfaceCol = mix(surfaceCol, vec3(0.85, 0.91, 0.96), polarIce);
    specMask = (1.0 - isLand) * (1.0 - polarIce) * 0.85;
    specPower = 64.0;

    // Animated swirling planetary cloud layer
    float cloudRot = uTime * 0.025;
    float cc = cos(cloudRot), sc = sin(cloudRot);
    vec3 cp = vec3(p.x * cc - p.z * sc, p.y, p.x * sc + p.z * cc);
    float cWarp = fbm3(cp * 2.6 + vec3(1.5, 0.0, 2.2));
    float clouds = smoothstep(0.47, 0.74, fbm5(cp * 4.1 + vec3(cWarp * 0.85)));
    surfaceCol = mix(surfaceCol, vec3(0.95, 0.97, 1.0), clouds * 0.82);
    specMask *= (1.0 - clouds * 0.85);

    // Glowing golden nocturnal city-light networks strictly on temperate nightside land!
    float nightMask = smoothstep(0.08, -0.18, ndl);
    float cityNoise = fbm3(p * 19.0) * fbm3(p * 7.5 + 3.1);
    float cities = smoothstep(0.34, 0.49, cityNoise) * isLand * (1.0 - polarIce) * (1.0 - clouds * 0.65);
    emissive = vec3(1.35, 0.88, 0.38) * cities * nightMask * 1.45;

    atmoColor = vec3(0.24, 0.62, 1.25);
    atmoStrength = 0.68;
  } else if (uPlanetType == 2) {
    // 2: RINGED GAS GIANT ("Aurelia Major")
    float lat = p.y;
    float eddy = fbm3(vec3(p.x * 3.5 + uTime * 0.03, p.y * 7.5, p.z * 3.5));
    float turb = fbm5(vec3(p.x * 5.2 - uTime * 0.04, p.y * 13.0 + eddy * 1.6, p.z * 5.2));
    float band = sin((lat * 14.5 + eddy * 1.35 + turb * 0.55));
    float band2 = cos((lat * 26.0 - turb * 1.1));

    vec3 cream = vec3(0.84, 0.74, 0.58);
    vec3 ochre = vec3(0.68, 0.44, 0.25);
    vec3 sienna = vec3(0.44, 0.24, 0.16);
    vec3 slate = vec3(0.36, 0.40, 0.48);

    surfaceCol = mix(ochre, cream, smoothstep(-0.6, 0.6, band));
    surfaceCol = mix(surfaceCol, sienna, smoothstep(0.25, 0.85, band2) * 0.55);
    surfaceCol = mix(surfaceCol, slate, smoothstep(0.68, 0.94, abs(lat)) * 0.72);

    // Great Anticyclonic Vortex Storm
    vec3 stormCenter = normalize(vec3(0.75, -0.26, 0.6));
    float sDist = length((p - stormCenter) * vec3(1.0, 2.2, 1.0));
    float storm = smoothstep(0.24, 0.05, sDist);
    float swirlEye = 0.5 + 0.5 * sin(sDist * 42.0 - uTime * 0.6);
    surfaceCol = mix(surfaceCol, mix(vec3(0.82, 0.30, 0.14), vec3(0.96, 0.62, 0.36), swirlEye), storm * 0.85);

    atmoColor = vec3(0.85, 0.72, 0.52);
    atmoStrength = 0.36;
  } else if (uPlanetType == 3) {
    // 3: CRYO-ICE EXOPLANET ("Glacies")
    float ice = fbm5(p * 3.6);
    float lineae = smoothstep(0.055, 0.008, abs(fbm3(p * 7.8) - 0.5));
    vec3 frost = mix(vec3(0.48, 0.72, 0.88), vec3(0.88, 0.95, 1.0), ice);
    surfaceCol = mix(frost, vec3(0.18, 0.38, 0.56), lineae * 0.75);
    specMask = 0.45 * (1.0 - lineae);
    specPower = 48.0;
    atmoColor = vec3(0.36, 0.84, 1.15);
    atmoStrength = 0.48;
  } else if (uPlanetType == 4) {
    // 4: DESERT CANYON WORLD ("Ares")
    float h = fbm5(p * 3.4);
    float ridge = fbm3(p * 9.0 + vec3(h * 1.2));
    vec3 rust = mix(vec3(0.42, 0.17, 0.09), vec3(0.74, 0.40, 0.21), h);
    rust = mix(rust, vec3(0.24, 0.11, 0.08), smoothstep(0.62, 0.84, ridge));
    float cap = smoothstep(0.83, 0.94, abs(p.y) + (h - 0.5) * 0.15);
    surfaceCol = mix(rust, vec3(0.86, 0.84, 0.82), cap);
    atmoColor = vec3(0.95, 0.52, 0.28);
    atmoStrength = 0.34;
  } else {
    // 5: CRATERED ROCKY MOON ("Luna")
    float h = fbm5(p * 4.5);
    float maria = smoothstep(0.36, 0.62, fbm3(p * 2.1));
    surfaceCol = mix(vec3(0.24, 0.25, 0.28), vec3(0.64, 0.63, 0.61), maria * 0.6 + h * 0.4);
    atmoColor = vec3(0.4, 0.45, 0.55);
    atmoStrength = 0.06;
  }

  // Physically inspired Blinn-Phong specular + ambient starlight + sunset terminator scattering
  vec3 H = normalize(L + V);
  float spec = pow(max(dot(N, H), 0.0), specPower) * specMask * diffuse * ringShadow;
  float fresnel = pow(1.0 - ndv, 3.4);
  float terminator = exp(-pow((ndl - 0.02) / 0.18, 2.0));
  vec3 sunsetTint = vec3(1.1, 0.44, 0.16) * terminator * atmoStrength * 0.35;

  vec3 lit = surfaceCol * (diffuse * ringShadow * 1.22 + 0.032) + vec3(1.15, 1.06, 0.92) * spec;
  lit += (atmoColor * fresnel * (day * 0.9 + 0.12) * atmoStrength + sunsetTint) * ringShadow;
  lit += emissive;

  fragColor = vec4(lit, uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 10. Outer Planetary Atmosphere Scattering Halo Shader
  // --------------------------------------------------------------------------
  const ATMO_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;

uniform mat4 uModel;
uniform mat4 uViewProj;

out vec3 vWorldPos;
out vec3 vWorldNormal;

void main() {
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = normalize(mat3(uModel) * aNormal);
  gl_Position = uViewProj * wp;
}
`;

  const ATMO_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec3 vWorldNormal;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform vec3 uStarPos;
uniform vec3 uAtmoColor;
uniform float uIntensity;
uniform float uAlpha;

void main() {
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos - vWorldPos);
  vec3 L = normalize(uStarPos - vWorldPos);

  // Back-face rendered outer shell (1.18R): abs(dot(N, V)) is 0 at outer edge and peaks at planet limb,
  // giving a silky zero-hard-edge atmospheric halo fading cleanly into space!
  float nv = clamp(abs(dot(N, V)), 0.0, 1.0);
  float halo = pow(nv, 2.35) * smoothstep(0.0, 0.14, nv);
  float sunAlign = smoothstep(-0.35, 0.55, dot(N, L));
  float forwardScatter = pow(max(0.0, dot(-V, L)), 4.0) * 0.4;

  vec3 col = uAtmoColor * halo * (sunAlign * 1.15 + 0.12 + forwardScatter) * uIntensity * 2.2;
  fragColor = vec4(col, halo * uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 11. Planetary Ring System Shader (with Real-Time Planet Shadow Umbra)
  // --------------------------------------------------------------------------
  const RING_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec2 aUv;

uniform mat4 uModel;
uniform mat4 uViewProj;

out vec3 vWorldPos;
out vec2 vUv;

void main() {
  vUv = aUv;
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  gl_Position = uViewProj * wp;
}
`;

  const RING_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vWorldPos;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uPlanetPos;
uniform float uPlanetRadius;
uniform vec3 uStarPos;
uniform vec3 uCamPos;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  // vUv.x is normalized radial coordinate 0 (inner edge) -> 1 (outer edge)
  float r = vUv.x;
  float edgeFade = smoothstep(0.0, 0.07, r) * smoothstep(1.0, 0.91, r);

  // Multi-frequency Saturnian ringlet density + Cassini & Encke divisions
  float fine = 0.5 + 0.5 * sin(r * 135.0 + noise3D(vec3(r * 12.0, 1.0, 2.0)) * 2.5);
  float med = 0.5 + 0.5 * sin(r * 42.0 - 1.2);
  float cassini = smoothstep(0.018, 0.052, abs(r - 0.56));
  float encke = smoothstep(0.008, 0.022, abs(r - 0.83));
  float innerCrepe = smoothstep(0.04, 0.18, r);

  float density = edgeFade * cassini * encke * (0.28 + 0.45 * med + 0.27 * fine) * (0.45 + 0.55 * innerCrepe);

  // Warm ice, silicate, and dusty golden ring bands
  vec3 cIce = vec3(0.86, 0.82, 0.74);
  vec3 cDust = vec3(0.68, 0.54, 0.39);
  vec3 cBlue = vec3(0.66, 0.74, 0.84);
  vec3 col = mix(cDust, cIce, med);
  col = mix(col, cBlue, smoothstep(0.68, 0.92, r) * 0.35);

  // Analytical shadow of planet sphere onto ring plane
  vec3 toStar = normalize(uStarPos - vWorldPos);
  vec3 rel = vWorldPos - uPlanetPos;
  float proj = dot(rel, toStar);
  float shadow = 1.0;
  if (proj < 0.0) {
    float perp = length(rel - toStar * proj);
    shadow = smoothstep(uPlanetRadius * 0.96, uPlanetRadius * 1.06, perp);
  }

  // Forward ice-crystal scattering when backlit by star
  vec3 V = normalize(uCamPos - vWorldPos);
  float backLight = 0.72 + 0.48 * pow(max(0.0, dot(-V, toStar)), 3.0);

  vec3 lit = col * (shadow * 1.15 * backLight + 0.045);
  fragColor = vec4(lit, clamp(density * 0.92, 0.0, 0.95) * uAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 12. 120,000-Star GPU Spiral Galaxy Shader (with Live Galaxy Merger Physics)
  // --------------------------------------------------------------------------
  const GALAXY_STAR_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec4 aOrbital;  // x=radius, y=baseAngle, z=height, w=galaxyId (0 or 1)
layout(location = 1) in vec4 aStyle;    // x=r, y=g, z=b, w=size

uniform mat4 uViewProj;
uniform float uTime;
uniform float uPixelRatio;
uniform float uScaleFactor;
uniform float uMergerProgress; // 0.0 = single galaxy, 0..1 = Andromeda tidal encounter
uniform float uAlpha;

out vec3 vColor;
out float vTwinkle;
out float vAlpha;

void main() {
  float rad = aOrbital.x;
  float baseAngle = aOrbital.y;
  float h = aOrbital.z;
  float gid = aOrbital.w;

  // Flat galactic rotation curve: omega ~ v / (r + r0)
  float omega = 1.55 / (pow(rad + 1.8, 0.78));
  float spinDir = (gid < 0.5) ? 1.0 : -0.88;
  float theta = baseAngle + uTime * omega * 0.34 * spinDir;

  vec3 pos = vec3(cos(theta) * rad, h, sin(theta) * rad);

  // Live Andromeda-class Companion Galaxy & Tidal Tail Physics
  if (gid > 0.5) {
    if (uMergerProgress < 0.005) {
      // Hide companion galaxy completely when merger mode is off
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      gl_PointSize = 0.0;
      vAlpha = 0.0;
      return;
    }
    // Companion tilts 34 deg and orbits in on a parabolic inspiral trajectory
    float m = uMergerProgress;
    float orbitAng = m * 3.85 - 0.6;
    float sep = mix(54.0, 6.5, smoothstep(0.0, 0.92, m));
    float elev = sin(m * 3.14159) * 9.5;
    vec3 center2 = vec3(cos(orbitAng) * sep, elev, sin(orbitAng) * sep);

    // Tilt companion disk
    float ct = 0.82, st = 0.57;
    vec3 tilted = vec3(pos.x, pos.y * ct - pos.z * st, pos.y * st + pos.z * ct);

    // Tidal bridge & sweeping tidal tail stretching outer stars as galaxies approach
    float tidalFactor = smoothstep(0.22, 0.95, m) * smoothstep(6.0, 22.0, rad);
    vec3 toPrimary = normalize(-center2);
    float side = dot(normalize(tilted + vec3(1e-4)), toPrimary);
    vec3 tidalPull = toPrimary * side * tidalFactor * 12.5;
    vec3 tailCurl = vec3(-toPrimary.z, 0.25, toPrimary.x) * tidalFactor * 8.0 * sin(theta + m * 2.0);

    pos = center2 + tilted * 0.78 + tidalPull + tailCurl;
    vAlpha = smoothstep(0.0, 0.14, m) * uAlpha;
  } else {
    // Primary galaxy also feels tidal stretching during close encounter!
    if (uMergerProgress > 0.2) {
      float m = uMergerProgress;
      float orbitAng = m * 3.85 - 0.6;
      vec3 dir2 = normalize(vec3(cos(orbitAng), 0.15, sin(orbitAng)));
      float tidal = smoothstep(0.25, 0.95, m) * smoothstep(10.0, 30.0, rad);
      float align = dot(normalize(pos + vec3(1e-4)), dir2);
      pos += dir2 * align * tidal * 11.0;
      pos.y += sin(theta * 2.0) * tidal * 3.2;
    }
    vAlpha = uAlpha;
  }

  vec4 clip = uViewProj * vec4(pos * uScaleFactor, 1.0);
  gl_Position = clip;

  float dist = max(clip.w, 1.0);
  float ptSize = aStyle.w * (165.0 / dist) * uPixelRatio;
  gl_PointSize = clamp(ptSize, 1.05, 22.0);

  vColor = aStyle.rgb;
  vTwinkle = 0.88 + 0.12 * sin(uTime * 2.4 + baseAngle * 13.0 + rad * 4.0);
}
`;

  const GALAXY_STAR_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vColor;
in float vTwinkle;
in float vAlpha;
out vec4 fragColor;

void main() {
  vec2 uv = gl_PointCoord * 2.0 - 1.0;
  float r2 = dot(uv, uv);
  if (r2 > 1.0) discard;

  float core = exp(-r2 * 13.0);
  float halo = exp(-r2 * 3.0) * 0.24;
  float intensity = (core + halo) * vTwinkle;

  fragColor = vec4(vColor * intensity * 0.55, intensity * vAlpha * 0.55);
}
`;

  // --------------------------------------------------------------------------
  // 13. Volumetric Galactic Nebula & Dust Cloud Sprites Shader
  // --------------------------------------------------------------------------
  const GALAXY_CLOUD_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec4 aOrbital; // rad, angle, height, galaxyId
layout(location = 1) in vec4 aColor;   // rgb, size

uniform mat4 uViewProj;
uniform float uTime;
uniform float uPixelRatio;
uniform float uScaleFactor;
uniform float uMergerProgress;
uniform float uAlpha;

out vec3 vColor;
out float vSeed;
out float vAlpha;

void main() {
  float rad = aOrbital.x;
  float baseAngle = aOrbital.y;
  float h = aOrbital.z;
  float gid = aOrbital.w;

  float omega = 1.55 / (pow(rad + 1.8, 0.78));
  float spinDir = (gid < 0.5) ? 1.0 : -0.88;
  float theta = baseAngle + uTime * omega * 0.34 * spinDir;
  vec3 pos = vec3(cos(theta) * rad, h, sin(theta) * rad);

  if (gid > 0.5) {
    if (uMergerProgress < 0.005) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      gl_PointSize = 0.0;
      vAlpha = 0.0;
      return;
    }
    float m = uMergerProgress;
    float orbitAng = m * 3.85 - 0.6;
    float sep = mix(54.0, 6.5, smoothstep(0.0, 0.92, m));
    float elev = sin(m * 3.14159) * 9.5;
    vec3 center2 = vec3(cos(orbitAng) * sep, elev, sin(orbitAng) * sep);
    float ct = 0.82, st = 0.57;
    vec3 tilted = vec3(pos.x, pos.y * ct - pos.z * st, pos.y * st + pos.z * ct);
    pos = center2 + tilted * 0.78;
    vAlpha = smoothstep(0.0, 0.14, m) * uAlpha;
  } else {
    vAlpha = uAlpha;
  }

  vec4 clip = uViewProj * vec4(pos * uScaleFactor, 1.0);
  gl_Position = clip;
  float dist = max(clip.w, 2.0);
  gl_PointSize = clamp(aColor.w * (320.0 / dist) * uPixelRatio, 4.0, 165.0);

  vColor = aColor.rgb;
  vSeed = fract(baseAngle * 3.71 + rad * 0.43);
}
`;

  const GALAXY_CLOUD_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vColor;
in float vSeed;
in float vAlpha;
out vec4 fragColor;

${NOISE_GLSL}

void main() {
  vec2 uv = gl_PointCoord * 2.0 - 1.0;
  float r = length(uv);
  if (r > 1.0) discard;

  float n = fbm3(vec3(uv * 2.4 + vec2(vSeed * 11.0, vSeed * 5.0), vSeed * 7.0));
  float cloud = smoothstep(1.0, 0.05, r) * (0.45 + 0.75 * n);
  cloud *= cloud;

  fragColor = vec4(vColor * cloud, cloud * 0.22 * vAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 14. Cosmic Web Filament Galaxies (45,000 Galaxy Sprites on 3D Web Ridges)
  // --------------------------------------------------------------------------
  const WEB_GALAXY_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec4 aColorSize; // rgb, size

uniform mat4 uViewProj;
uniform float uTime;
uniform float uPixelRatio;
uniform float uAlpha;

out vec3 vColor;
out float vAlpha;
out float vTilt;

void main() {
  // Very subtle cosmological Hubble flow breathing
  vec3 pos = aPos * (1.0 + 0.015 * sin(uTime * 0.15));
  vec4 clip = uViewProj * vec4(pos, 1.0);
  gl_Position = clip;

  float dist = max(clip.w, 2.0);
  gl_PointSize = clamp(aColorSize.w * (210.0 / dist) * uPixelRatio, 1.3, 18.0);
  vColor = aColorSize.rgb;
  vAlpha = uAlpha;
  vTilt = fract(aPos.x * 0.31 + aPos.y * 0.73 + aPos.z * 0.19) * 6.28318;
}
`;

  const WEB_GALAXY_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vColor;
in float vAlpha;
in float vTilt;
out vec4 fragColor;

void main() {
  vec2 uv = gl_PointCoord * 2.0 - 1.0;
  float c = cos(vTilt), s = sin(vTilt);
  vec2 rot = vec2(uv.x * c - uv.y * s, (uv.x * s + uv.y * c) * 1.9);
  float r2 = dot(rot, rot);
  if (dot(uv, uv) > 1.0) discard;

  float core = exp(-dot(uv, uv) * 14.0);
  float disk = exp(-r2 * 4.5) * 0.55;
  float lum = core + disk;
  fragColor = vec4(vColor * lum, lum * vAlpha);
}
`;

  // --------------------------------------------------------------------------
  // 15. Spacetime Curvature Gravity-Well Mesh Shader
  // --------------------------------------------------------------------------
  const GRID_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec2 aGridPos; // xz in [-gridHalf, gridHalf]

uniform mat4 uViewProj;
uniform vec4 uMasses[12]; // xyz = world pos, w = gravity strength
uniform int uMassCount;
uniform float uBaseY;

out vec2 vWorldXZ;
out float vWellDepth;

void main() {
  vec3 pos = vec3(aGridPos.x, uBaseY, aGridPos.y);
  float phi = 0.0;

  for (int i = 0; i < 12; i++) {
    if (i >= uMassCount) break;
    vec2 d = pos.xz - uMasses[i].xz;
    float dist = sqrt(dot(d, d) + 3.2);
    phi += uMasses[i].w / dist;
  }

  float dip = min(phi, 13.5);
  pos.y -= dip;

  vWorldXZ = aGridPos;
  vWellDepth = dip;
  gl_Position = uViewProj * vec4(pos, 1.0);
}
`;

  const GRID_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vWorldXZ;
in float vWellDepth;
out vec4 fragColor;

uniform float uGridSpacing;
uniform float uMaxRadius;
uniform float uAlpha;

void main() {
  float r = length(vWorldXZ);
  float radialFade = smoothstep(uMaxRadius, uMaxRadius * 0.25, r);
  if (radialFade < 0.005) discard;

  // Crisp derivative-based anti-aliased grid lines
  vec2 coord = vWorldXZ / uGridSpacing;
  vec2 grid = abs(fract(coord - 0.5) - 0.5) / max(fwidth(coord), vec2(0.0005));
  float line = 1.0 - min(min(grid.x, grid.y), 1.0);

  // Subtle major grid every 5 cells
  vec2 majorCoord = vWorldXZ / (uGridSpacing * 5.0);
  vec2 mGrid = abs(fract(majorCoord - 0.5) - 0.5) / max(fwidth(majorCoord), vec2(0.0005));
  float majorLine = 1.0 - min(min(mGrid.x, mGrid.y), 1.0);

  // Concentric equipotential contour rings glowing inside deep gravity wells
  float contourCoord = vWellDepth * 1.45;
  float contour = 1.0 - clamp(abs(fract(contourCoord - 0.5) - 0.5) / max(fwidth(contourCoord), 0.02), 0.0, 1.0);
  contour *= smoothstep(0.4, 2.2, vWellDepth) * 0.55;

  float wellGlow = clamp(vWellDepth / 7.5, 0.0, 1.0);
  vec3 flatCol = vec3(0.14, 0.42, 0.72);
  vec3 deepCol = vec3(0.68, 0.36, 1.25);
  vec3 coreCol = vec3(1.25, 0.78, 0.35);
  vec3 col = mix(flatCol, deepCol, wellGlow);
  col = mix(col, coreCol, smoothstep(0.62, 1.0, wellGlow));

  float pattern = max(line * 0.42, majorLine * 0.78) + contour;
  float alpha = pattern * radialFade * (0.28 + wellGlow * 0.55) * uAlpha;
  if (alpha < 0.004) discard;

  fragColor = vec4(col * (0.85 + wellGlow * 0.9), alpha);
}
`;

  // --------------------------------------------------------------------------
  // 16. Orbital Trail, Asteroid Belt & Comet Tail Shaders
  // --------------------------------------------------------------------------
  const TRAIL_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in float aProgress;

uniform mat4 uViewProj;
out float vProgress;

void main() {
  vProgress = aProgress;
  gl_Position = uViewProj * vec4(aPos, 1.0);
}
`;

  const TRAIL_FS = /* glsl */ `#version 300 es
precision highp float;
in float vProgress;
out vec4 fragColor;

uniform vec3 uColor;
uniform float uAlpha;

void main() {
  float fade = pow(clamp(vProgress, 0.0, 1.0), 1.6);
  fragColor = vec4(uColor * (0.7 + 0.6 * fade), fade * uAlpha);
}
`;

  const ASTEROID_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec4 aOrbit; // x=radius, y=angle, z=yOffset, w=size
layout(location = 1) in vec3 aColor;

uniform mat4 uViewProj;
uniform float uSimTime;
uniform float uPixelRatio;
uniform float uAlpha;

out vec3 vColor;
out float vAlpha;

void main() {
  float r = aOrbit.x;
  float speed = 2.8 / pow(max(r, 4.0), 1.5);
  float ang = aOrbit.y + uSimTime * speed;
  vec3 pos = vec3(cos(ang) * r, aOrbit.z, sin(ang) * r);

  vec4 clip = uViewProj * vec4(pos, 1.0);
  gl_Position = clip;
  float dist = max(clip.w, 1.0);
  gl_PointSize = clamp(aOrbit.w * (65.0 / dist) * uPixelRatio, 1.2, 6.5);
  vColor = aColor;
  vAlpha = uAlpha;
}
`;

  const ASTEROID_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vColor;
in float vAlpha;
out vec4 fragColor;

void main() {
  vec2 uv = gl_PointCoord * 2.0 - 1.0;
  float r2 = dot(uv, uv);
  if (r2 > 1.0) discard;
  float shade = 0.65 + 0.35 * (1.0 - r2);
  fragColor = vec4(vColor * shade, smoothstep(1.0, 0.35, r2) * vAlpha);
}
`;

  const COMET_TAIL_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec2 aTailUv; // x=along tail (0..1), y=across (-1..1)

uniform mat4 uViewProj;
uniform vec3 uHeadPos;
uniform vec3 uTailDir;   // unit anti-solar or dust-curved direction
uniform vec3 uSideDir;   // perpendicular to tail and camera
uniform float uLength;
uniform float uWidth;
uniform float uCurve;

out vec2 vUv;

void main() {
  vUv = aTailUv;
  float t = aTailUv.x;
  float spread = mix(0.28, 1.0, pow(t, 0.72)) * uWidth;
  vec3 spine = uHeadPos + uTailDir * (t * uLength) + vec3(-uTailDir.z, 0.0, uTailDir.x) * (t * t * uCurve);
  vec3 wp = spine + uSideDir * (aTailUv.y * spread);
  gl_Position = uViewProj * vec4(wp, 1.0);
}
`;

  const COMET_TAIL_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform vec3 uColor;
uniform float uTime;
uniform float uAlpha;

${NOISE_GLSL}

void main() {
  float along = 1.0 - vUv.x;
  float across = exp(-vUv.y * vUv.y * 5.2);
  float wisp = 0.72 + 0.28 * noise3D(vec3(vUv.x * 7.0 - uTime * 1.4, vUv.y * 3.0, 1.2));
  float alpha = pow(along, 1.45) * across * wisp * uAlpha;
  fragColor = vec4(uColor * (0.9 + 0.9 * along), alpha);
}
`;

  // --------------------------------------------------------------------------
  // 17. Supernova Remnant Shockwave Shell Shader
  // --------------------------------------------------------------------------
  const SUPERNOVA_VS = /* glsl */ `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;

uniform mat4 uModel;
uniform mat4 uViewProj;

out vec3 vLocalPos;
out vec3 vWorldPos;
out vec3 vWorldNormal;

void main() {
  vLocalPos = aPos;
  vec4 wp = uModel * vec4(aPos, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = normalize(mat3(uModel) * aNormal);
  gl_Position = uViewProj * wp;
}
`;

  const SUPERNOVA_FS = /* glsl */ `#version 300 es
precision highp float;
in vec3 vLocalPos;
in vec3 vWorldPos;
in vec3 vWorldNormal;
out vec4 fragColor;

uniform vec3 uCamPos;
uniform float uAge; // 0.0 -> 1.0
uniform float uTime;

${NOISE_GLSL}

void main() {
  vec3 N = normalize(vWorldNormal);
  vec3 V = normalize(uCamPos - vWorldPos);
  vec3 p = normalize(vLocalPos);

  float fresnel = pow(1.0 - abs(dot(N, V)), 2.2);
  float fil = fbm5(p * 5.2 + vec3(uTime * 0.35, -uTime * 0.25, uAge * 3.0));
  float shock = smoothstep(0.28, 0.78, fil);

  // Hot blinding blue-white flash early -> electric cyan & fiery crimson nebula filaments as it expands
  vec3 flashCol = vec3(1.6, 1.7, 2.2);
  vec3 nebulaCol = mix(vec3(1.35, 0.34, 0.18), vec3(0.35, 0.88, 1.55), smoothstep(0.32, 0.72, fil));
  vec3 col = mix(flashCol, nebulaCol, smoothstep(0.03, 0.34, uAge));

  float fadeOut = (1.0 - smoothstep(0.68, 1.0, uAge));
  float alpha = (fresnel * 0.85 + 0.22) * (0.45 + 0.85 * shock) * fadeOut;

  fragColor = vec4(col * (1.2 + (1.0 - uAge) * 2.2), alpha);
}
`;

  // --------------------------------------------------------------------------
  // 18. HDR Multi-Pass Post-Processing Pipeline (Bright Pass, Separable Blur, ACES Composite)
  // --------------------------------------------------------------------------
  const BRIGHT_PASS_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uSceneTex;
uniform float uThreshold;

void main() {
  vec3 col = texture(uSceneTex, vUv).rgb;
  float lum = dot(col, vec3(0.2126, 0.7152, 0.0722));
  // Smooth soft-knee HDR bloom extraction
  float knee = uThreshold * 0.45;
  float soft = clamp(lum - uThreshold + knee, 0.0, 2.0 * knee);
  soft = (soft * soft) / (4.0 * knee + 1e-5);
  float contrib = max(soft, lum - uThreshold) / max(lum, 1e-4);
  fragColor = vec4(col * max(contrib, 0.0), 1.0);
}
`;

  const BLUR_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uTex;
uniform vec2 uTexelDir;

void main() {
  // 9-tap separable Gaussian kernel
  vec3 sum = texture(uTex, vUv).rgb * 0.227027;
  sum += texture(uTex, vUv + uTexelDir * 1.384615).rgb * 0.316216;
  sum += texture(uTex, vUv - uTexelDir * 1.384615).rgb * 0.316216;
  sum += texture(uTex, vUv + uTexelDir * 3.230769).rgb * 0.070270;
  sum += texture(uTex, vUv - uTexelDir * 3.230769).rgb * 0.070270;
  fragColor = vec4(sum, 1.0);
}
`;

  const COMPOSITE_FS = /* glsl */ `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 fragColor;

uniform sampler2D uSceneTex;
uniform sampler2D uBloom0;
uniform sampler2D uBloom1;
uniform sampler2D uBloom2;
uniform float uExposure;
uniform float uBloomStrength;
uniform float uFlash;
uniform float uTime;

// Narkowicz ACES Filmic Tone Mapping Curve
vec3 acesToneMap(vec3 x) {
  const float a = 2.51;
  const float b = 0.03;
  const float c = 2.43;
  const float d = 0.59;
  const float e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

void main() {
  vec3 scene = texture(uSceneTex, vUv).rgb;

  // Multi-scale silky optical bloom cascade
  vec3 b0 = texture(uBloom0, vUv).rgb;
  vec3 b1 = texture(uBloom1, vUv).rgb;
  vec3 b2 = texture(uBloom2, vUv).rgb;
  vec3 bloom = (b0 * 0.55 + b1 * 0.85 + b2 * 1.15) * uBloomStrength;

  vec3 hdr = scene + bloom;

  // Supernova / Big Bang momentary exposure flash
  hdr += vec3(0.85, 0.92, 1.15) * uFlash;

  // Subtle cinematic edge vignette
  vec2 centered = vUv * 2.0 - 1.0;
  float vig = 1.0 - dot(centered, centered) * 0.14;
  hdr *= clamp(vig, 0.65, 1.0) * uExposure;

  // ACES Filmic tone mapping + sRGB gamma encoding
  vec3 mapped = acesToneMap(hdr);
  mapped = pow(mapped, vec3(1.0 / 2.2));

  // Subtle temporal micro-dither to completely eliminate dark-space color banding
  float dither = (fract(sin(dot(gl_FragCoord.xy + fract(uTime) * 7.0, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
  mapped = clamp(mapped + dither, 0.0, 1.0);

  fragColor = vec4(mapped, 1.0);
}
`;

  return {
    FULLSCREEN_VS,
    SKY_FS,
    BLACKHOLE_FS,
    NEBULA_FS,
    BIGBANG_FS,
    COSMIC_WEB_BG_FS,
    STAR_VS,
    STAR_FS,
    CORONA_VS,
    CORONA_FS,
    PLANET_VS,
    PLANET_FS,
    ATMO_VS,
    ATMO_FS,
    RING_VS,
    RING_FS,
    GALAXY_STAR_VS,
    GALAXY_STAR_FS,
    GALAXY_CLOUD_VS,
    GALAXY_CLOUD_FS,
    WEB_GALAXY_VS,
    WEB_GALAXY_FS,
    GRID_VS,
    GRID_FS,
    TRAIL_VS,
    TRAIL_FS,
    ASTEROID_VS,
    ASTEROID_FS,
    COMET_TAIL_VS,
    COMET_TAIL_FS,
    SUPERNOVA_VS,
    SUPERNOVA_FS,
    BRIGHT_PASS_FS,
    BLUR_FS,
    COMPOSITE_FS,
  };
})();
