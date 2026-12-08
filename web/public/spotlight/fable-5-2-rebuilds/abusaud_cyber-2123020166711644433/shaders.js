(function () {
  "use strict";

  const root = (window.JellyOrange = window.JellyOrange || {});

  root.VERTEX_SHADER = `#version 300 es
precision highp float;

const vec2 POS[3] = vec2[3](
  vec2(-1.0, -1.0),
  vec2( 3.0, -1.0),
  vec2(-1.0,  3.0)
);

out vec2 vUv;

void main() {
  vec2 p = POS[gl_VertexID];
  vUv = p * 0.5 + 0.5;
  gl_Position = vec4(p, 0.0, 1.0);
}
`;

  root.FRAGMENT_SHADER = `#version 300 es
precision highp float;

in vec2 vUv;
out vec4 fragColor;

uniform vec2 uResolution;
uniform float uTime;
uniform vec3 uCamPos;
uniform vec3 uCamTarget;
uniform float uFov;
uniform vec3 uSunDir;

// uDeform0 = (shearX, shearZ, bendX, bendZ)
// uDeform1 = (squash, twist, rock, dropY)
uniform vec4 uDeform0;
uniform vec4 uDeform1;
uniform float uPlateX;
uniform vec4 uRipples[3];

uniform int uShape;   // 0 = crescent wedge, 1 = full round slice
uniform int uFinish;  // 0 = fresh citrus jelly, 1 = crystal gummy, 2 = sugared jelly

const float PI = 3.14159265359;
const float TWO_PI = 6.28318530718;
const float SLICE_R = 1.06;
const float BEVEL = 0.052;
const float IOR_JELLY = 1.38;

// Beer-Lambert optical absorption of luminous orange gelatin:
// Thin paths glow bright sunlit honey-yellow, medium paths glow vivid tangerine,
// thick paths deepen into rich glossy blood-amber!
const vec3 SIGMA_JELLY = vec3(0.24, 1.42, 5.20);

mat2 rot2(float a) {
  float c = cos(a);
  float s = sin(a);
  return mat2(c, -s, s, c);
}

// Fast 3D hash functions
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

float hash12(vec2 p) {
  vec3 p3 = fract(vec3(p.xyx) * 0.1031);
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.x + p3.y) * p3.z);
}

// Smooth 3D value noise
float noise3(vec3 x) {
  vec3 i = floor(x);
  vec3 f = fract(x);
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

// Fast 3D cellular dimple pattern for orange peel oil glands
float peelDimples(vec3 p) {
  vec3 sp = p * 21.0;
  vec3 ip = floor(sp);
  vec3 fp = fract(sp);
  float md = 1.0;
  for (int z = -1; z <= 1; z++) {
    for (int y = -1; y <= 1; y++) {
      for (int x = -1; x <= 1; x++) {
        vec3 nb = vec3(float(x), float(y), float(z));
        vec3 rnd = hash33(ip + nb);
        vec3 d = nb + 0.18 + 0.64 * rnd - fp;
        md = min(md, dot(d, d));
      }
    }
  }
  return sqrt(md);
}

// Smooth maximum (for rounded CSG intersection)
float smax(float a, float b, float k) {
  float h = max(k - abs(a - b), 0.0) / k;
  return max(a, b) + h * h * k * 0.25;
}

// Inverse soft-body elastic warp: world p -> undeformed slice local q
vec3 invWarpSlice(vec3 p) {
  // Remove plate horizontal shake and vertical drop
  p.x -= uPlateX;
  p.y -= uDeform1.w;

  // Volume-preserving squash & stretch anchored at y = 0
  float squash = uDeform1.x;
  float sy = exp(squash);
  float sxz = exp(-0.5 * squash);
  p.y /= sy;
  p.xz /= sxz;

  // Height-dependent shear, secondary harmonic bend, and torsional twist
  float sliceH = (uShape == 0) ? 1.08 : 0.42;
  float h = clamp(p.y / sliceH, 0.0, 1.35);
  float hShear = h * h * (0.68 + 0.32 * h);
  float hBend = sin(clamp(h, 0.0, 1.0) * PI) * 0.56 - 0.34 * h * h;

  p.xz -= uDeform0.xy * (hShear * 0.68) + uDeform0.zw * (hBend * 0.44);
  p.xz = rot2(-uDeform1.y * h * 0.85) * p.xz;

  if (uShape == 0) {
    // Crescent slice rolling smoothly on its curved peel along y = 0
    float rock = uDeform1.z;
    vec3 q = p - vec3(SLICE_R * rock, SLICE_R, 0.0);
    q.xy = rot2(rock) * q.xy;
    return q;
  } else {
    // Full round slice resting flat on y = 0, centered at y = 0.185
    vec3 q = p - vec3(0.0, 0.185, 0.0);
    return q;
  }
}

// Compute ripple displacement from the 3 active localized poke slots
float evalRipples(vec3 p) {
  float disp = 0.0;
  vec3 d0 = p - uRipples[0].xyz;
  disp += uRipples[0].w * exp(-dot(d0, d0) * 5.2);
  vec3 d1 = p - uRipples[1].xyz;
  disp += uRipples[1].w * exp(-dot(d1, d1) * 5.2);
  vec3 d2 = p - uRipples[2].xyz;
  disp += uRipples[2].w * exp(-dot(d2, d2) * 5.2);
  return disp;
}

// Undeformed SDF of the orange slice in local space q
float sdfSliceLocal(vec3 q) {
  if (uShape == 0) {
    // Crescent half-orange jelly wedge standing upright on its curved peel
    float rXY = length(q.xy);
    float tR = clamp(rXY / SLICE_R, 0.0, 1.0);

    // Gently tapered plump orange wedge: slightly thicker toward curved rind,
    // luminous honey-thin near top crest, plus juicy convex gelatin pillow bulge
    float halfZ = mix(0.145, 0.235, smoothstep(0.05, 0.90, tR));
    float jellyZone = smoothstep(0.92, 0.78, tR) * smoothstep(0.04, -0.14, q.y);
    float dome = 0.024 * sin(clamp(tR * 1.15, 0.0, 1.0) * PI) * jellyZone;

    // Subtle glossy surface-tension meniscus on cut gelatin face
    float dCircle = rXY - (SLICE_R - BEVEL);
    float topCurve = 0.014 * (tR * tR); // gentle concave meniscus lip along top cut
    float dTop = q.y - (0.045 - BEVEL - topCurve);

    // Smoothly rounded crescent corner tips
    float d2D = smax(dCircle, dTop, 0.072);
    float dZ = abs(q.z) - (halfZ + dome - BEVEL);

    vec2 e = vec2(d2D, dZ);
    float d = length(max(e, 0.0)) + min(max(e.x, e.y), 0.0) - BEVEL;
    return d;
  } else {
    // Full round thick jelly orange wheel resting flat on the plate
    float rXZ = length(q.xz);
    float tR = clamp(rXZ / SLICE_R, 0.0, 1.0);

    // Plump rounded meniscus dome on top gelatin face
    float topDome = 0.026 * cos(tR * 1.48) * smoothstep(0.94, 0.76, tR);
    float dRad = rXZ - (SLICE_R - BEVEL);
    // Keep bottom flat at q.y = -0.185 so it sits seamlessly on y = 0
    float topY = 0.185 + topDome - BEVEL;
    float botY = -0.185 + BEVEL;
    float dY = max(q.y - topY, botY - q.y);

    vec2 e = vec2(dRad, dY);
    return length(max(e, 0.0)) + min(max(e.x, e.y), 0.0) - BEVEL;
  }
}

// World-space SDF of the deformed jelly orange slice
float mapJelly(vec3 p) {
  vec3 q = invWarpSlice(p);
  float d = sdfSliceLocal(q);

  // Subtle organic dimple relief on outer orange peel only (for fresh & sugared modes)
  if (uFinish != 1 && d < 0.06) {
    float rOuter = (uShape == 0) ? length(q.xy) : length(q.xz);
    float isPeel = smoothstep(SLICE_R * 0.915, SLICE_R * 0.955, rOuter);
    if (uShape == 0) {
      isPeel *= smoothstep(0.02, -0.08, q.y);
    }
    if (isPeel > 0.01) {
      float dimp = sin(q.x * 42.0) * sin(q.y * 42.0) * sin(q.z * 42.0);
      d += 0.0028 * dimp * isPeel;
    }
  }

  // Localized poke surface ripples (faded near base so bottom stays flush)
  float baseFade = smoothstep(0.02, 0.18, p.y - uDeform1.w);
  d -= evalRipples(p) * 0.55 * baseFade;

  // Conservative scaling factor for Lipschitz safety under elastic warp
  return d * 0.72;
}

// Analytical-style smooth SDF for the shallow sculpted porcelain dessert plate
float plateHeightAt(float r) {
  // Flat interior well (r < 1.38) curving gently up to a rounded lip at r = 2.02
  float rim = smoothstep(1.32, 2.04, r);
  return rim * rim * 0.155;
}

float mapPlate(vec3 p) {
  vec2 d = p.xz - vec2(uPlateX, 0.0);
  float r = length(d);
  float hTop = plateHeightAt(r);

  // Plate disc thickness ~0.075 with softly rounded outer rim
  float dRad = r - 2.08;
  float dVert = max(p.y - hTop, -(p.y - (hTop - 0.072)));
  vec2 e = vec2(dRad, dVert);
  float dPlate = length(max(e, 0.0)) + min(max(e.x, e.y), 0.0) - 0.024;

  // Subtle ceramic foot ring underneath plate resting on table at y = -0.095
  float dFoot = max(abs(r - 1.28) - 0.06, max(p.y + 0.01, -(p.y + 0.096)));
  return min(dPlate, dFoot);
}

// Scene SDF (plate + tabletop + jelly) for normals & shadows
vec2 mapWorld(vec3 p) {
  // Tabletop plane at y = -0.096
  float dTable = p.y + 0.096;
  float dPlate = mapPlate(p);
  float dJelly = mapJelly(p);

  float d = dTable;
  float mat = 0.0; // 0 = table, 1 = porcelain plate, 2 = jelly slice

  if (dPlate < d) {
    d = dPlate;
    mat = 1.0;
  }
  if (dJelly < d) {
    d = dJelly;
    mat = 2.0;
  }
  return vec2(d, mat);
}

vec3 calcJellyNormal(vec3 p) {
  const float e = 0.0022;
  const vec2 k = vec2(1.0, -1.0);
  return normalize(
    k.xyy * mapJelly(p + k.xyy * e) +
    k.yyx * mapJelly(p + k.yyx * e) +
    k.yxy * mapJelly(p + k.yxy * e) +
    k.xxx * mapJelly(p + k.xxx * e)
  );
}

vec3 calcPlateNormal(vec3 p) {
  const float e = 0.003;
  const vec2 k = vec2(1.0, -1.0);
  return normalize(
    k.xyy * mapPlate(p + k.xyy * e) +
    k.yyx * mapPlate(p + k.yyx * e) +
    k.yxy * mapPlate(p + k.yxy * e) +
    k.xxx * mapPlate(p + k.xxx * e)
  );
}

// Classify material zone in slice local space q:
// returns vec3(peelMask, pithMask, jellyMask)
vec3 getSliceZones(vec3 q) {
  vec2 u = (uShape == 0) ? q.xy : q.xz;
  float r = length(u);
  float ang = atan(u.y, u.x);

  // Subtle organic radial scalloping where pith hugs each citrus segment
  const float N_SEG = 10.0;
  float segWave = abs(sin(ang * (N_SEG * 0.5)));
  float pithInner = SLICE_R * (0.865 + 0.015 * segWave);
  float peelInner = SLICE_R * 0.928;

  // In crescent mode, no peel/pith along the flat cut top edge!
  float arcMask = 1.0;
  if (uShape == 0) {
    arcMask = smoothstep(0.015, -0.055, q.y);
  }

  float peelMask = smoothstep(peelInner - 0.012, peelInner + 0.012, r) * arcMask;
  float pithMask = smoothstep(pithInner - 0.016, pithInner + 0.012, r) * (1.0 - peelMask) * arcMask;

  // Crystal jelly finish: ultra-translucent tinted outer jelly edge, very soft translucent pith
  if (uFinish == 1) {
    peelMask = 0.0;
    pithMask *= 0.28;
  }

  float jellyMask = clamp(1.0 - peelMask - pithMask, 0.0, 1.0);
  return vec3(peelMask, pithMask, jellyMask);
}

// Volumetric interior anatomy of the citrus jelly at local 3D point q
// Returns:
//   x = milky membrane/hub scattering density
//   y = juicy citrus vesicle modulation (-1..1)
//   z = micro air bubble sparkle intensity
vec3 evalCitrusInterior(vec3 q, vec3 viewDir, vec3 sunDir) {
  vec2 u = (uShape == 0) ? q.xy : q.xz;
  float w = (uShape == 0) ? q.z : q.y;

  float r = length(u);
  float rn = r / SLICE_R;
  float ang = atan(u.y, u.x);

  const float N_SEG = 10.0;
  const float SEG_ANG = TWO_PI / N_SEG;

  // Slight organic angular wobble along depth w so membranes look naturally 3D
  float angOrganic = ang + 0.016 * sin(r * 7.5 + w * 4.5);
  float sectorPhase = fract(angOrganic / SEG_ANG);
  float aLoc = (sectorPhase - 0.5) * SEG_ANG;

  // Distance in world units to the radial septum wall between orange segments
  float dWall = abs(abs(aLoc) - 0.5 * SEG_ANG) * r;

  // Segment septum wall: delicate milky-translucent veil inside clear gelatin
  // Slightly wider near the central hub and outer pith scallops, crisp thin inside
  float wallHalfWidth = mix(0.019, 0.012, smoothstep(0.08, 0.65, rn));
  float wall = 1.0 - smoothstep(wallHalfWidth * 0.45, wallHalfWidth * 1.65, dWall);

  // Delicate pale-cream center citrus hub star
  float hubStar = 0.082 + 0.022 * pow(max(0.0, 1.0 - abs(aLoc) / (0.5 * SEG_ANG)), 2.0);
  float hub = 1.0 - smoothstep(hubStar * 0.55, hubStar * 1.15, r);

  // Inner soft pith veil right under the peel arc
  float outerVeil = smoothstep(0.825, 0.89, rn);
  if (uShape == 0) {
    outerVeil *= smoothstep(0.02, -0.08, q.y);
  }

  // Keep a crystal-clear glossy gelatin glaze layer right on the front/back cut surface
  float halfThick = (uShape == 0) ? mix(0.145, 0.235, smoothstep(0.05, 0.90, rn)) : 0.185;
  float skinGlaze = smoothstep(halfThick * 0.96, halfThick * 0.68, abs(w));

  float membrane = max(max(wall * 0.82, hub * 0.95), outerVeil * 0.72);
  membrane *= mix(0.32, 1.0, skinGlaze);

  // Crystal mode softens membranes into ghostly translucent citrus lines
  if (uFinish == 1) {
    membrane *= 0.34;
  }

  // Elongated translucent citrus juice vesicles (pulp sacs) packed radially
  float segId = floor(angOrganic / SEG_ANG);
  vec3 vCoord = vec3(
    rn * 11.5 - segId * 1.7,
    aLoc * r * 28.0 + sin(rn * 14.0 + segId) * 0.5,
    w * 16.0
  );
  float nV1 = noise3(vCoord);
  float nV2 = noise3(vCoord * 2.05 + vec3(4.2, -1.7, 2.9));
  float vesicles = (nV1 * 0.65 + nV2 * 0.35) * (1.0 - membrane) * smoothstep(0.08, 0.22, rn) * smoothstep(0.88, 0.74, rn);

  // Suspended micro air bubbles (2 scales, sparse & glossy!)
  float bubbleSparkle = 0.0;
  vec3 halfVec = normalize(sunDir - viewDir);

  // Scale 1: medium-small iconic trapped gelatin bubbles
  {
    vec3 bp = q * 7.8;
    vec3 bi = floor(bp);
    vec3 bf = fract(bp);
    vec3 rnd = hash33(bi + 13.7);
    if (rnd.z > 0.70) {
      vec3 center = 0.24 + 0.52 * rnd;
      float bRad = 0.075 + 0.095 * fract(rnd.x * 19.3);
      vec3 rel = bf - center;
      float dist = length(rel);
      if (dist < bRad * 1.45) {
        vec3 bN = normalize(rel + 1e-4);
        float rim = smoothstep(bRad * 1.45, bRad * 0.75, dist) * smoothstep(bRad * 0.25, bRad * 0.85, dist);
        float glint = pow(max(dot(bN, halfVec), 0.0), 20.0) * smoothstep(bRad * 1.1, bRad * 0.4, dist);
        bubbleSparkle += rim * 0.55 + glint * 2.8;
      }
    }
  }

  // Scale 2: delicate tiny suspended champagne micro-bubbles
  {
    vec3 bp = q * 15.5 + vec3(3.1, 7.4, -2.2);
    vec3 bi = floor(bp);
    vec3 bf = fract(bp);
    vec3 rnd = hash33(bi + 41.2);
    if (rnd.x > 0.76) {
      vec3 center = 0.22 + 0.56 * rnd;
      float bRad = 0.08 + 0.085 * fract(rnd.y * 23.1);
      vec3 rel = bf - center;
      float dist = length(rel);
      if (dist < bRad * 1.4) {
        vec3 bN = normalize(rel + 1e-4);
        float rim = smoothstep(bRad * 1.4, bRad * 0.7, dist);
        float glint = pow(max(dot(bN, halfVec), 0.0), 16.0) * smoothstep(bRad * 1.05, bRad * 0.3, dist);
        bubbleSparkle += rim * 0.35 + glint * 2.1;
      }
    }
  }

  // Keep bubbles strictly inside the translucent jelly body
  bubbleSparkle *= smoothstep(0.86, 0.74, rn) * smoothstep(0.08, 0.16, rn);

  return vec3(membrane, vesicles, bubbleSparkle);
}

// Warm bright sunlit studio environment map (used for reflections, sky & exit refraction)
vec3 evalStudioEnv(vec3 rd) {
  float y = rd.y;

  // Soft sunlit cream studio backdrop gradient
  vec3 zenith = vec3(1.02, 0.97, 0.91);
  vec3 horizon = vec3(0.97, 0.90, 0.81);
  vec3 ground = vec3(0.86, 0.78, 0.69);

  vec3 col = mix(horizon, zenith, smoothstep(0.0, 0.65, max(y, 0.0)));
  col = mix(col, ground, smoothstep(0.0, -0.35, min(y, 0.0)));

  // Key warm sunlit window softbox aligned with uSunDir
  float sunDot = max(dot(rd, uSunDir), 0.0);
  col += vec3(1.55, 1.32, 0.98) * pow(sunDot, 14.0) * 0.65;
  col += vec3(2.8, 2.45, 1.95) * smoothstep(0.965, 0.992, sunDot) * 1.5;

  // Overhead glossy studio strip softbox (creates liquid white ribbon on wet jelly rim!)
  vec3 stripDir = normalize(vec3(-0.18, 0.94, 0.28));
  float stripDot = max(dot(rd, stripDir), 0.0);
  col += vec3(1.45, 1.42, 1.38) * smoothstep(0.84, 0.965, stripDot) * 1.35;

  // Secondary warm right-side bounce card for balanced culinary studio modeling
  vec3 fillDir = normalize(vec3(0.82, 0.34, 0.46));
  float fillDot = max(dot(rd, fillDir), 0.0);
  col += vec3(1.05, 0.92, 0.76) * pow(fillDot, 5.0) * 0.42;

  return col;
}

// Fast ray-sphere intersection returning (tNear, tFar)
vec2 intersectSphere(vec3 ro, vec3 rd, vec3 center, float radius) {
  vec3 oc = ro - center;
  float b = dot(oc, rd);
  float c = dot(oc, oc) - radius * radius;
  float h = b * b - c;
  if (h < 0.0) return vec2(-1.0);
  h = sqrt(h);
  return vec2(-b - h, -b + h);
}

// Compute translucent jelly caustic + soft shadow on the plate/table surface
vec3 evalJellyCausticShadow(vec3 pSurf, vec3 sunDir) {
  vec3 boundCenter = vec3(uPlateX, (uShape == 0 ? 0.62 : 0.24) + uDeform1.w, 0.0);
  float boundR = 1.52;

  vec2 hitB = intersectSphere(pSurf + sunDir * 0.01, sunDir, boundCenter, boundR);
  if (hitB.y < 0.0) {
    return vec3(1.0); // Completely unobstructed direct sunlight
  }

  float tStart = max(0.01, hitB.x);
  float tEnd = hitB.y;
  float totalDist = tEnd - tStart;

  // March along shadow ray through jelly bounding sphere to measure translucent optical depth
  const int STEPS = 18;
  float dt = totalDist / float(STEPS);

  float jellyPath = 0.0;
  float opaquePath = 0.0;
  float minOutsideD = 1.0;
  float segCausticMod = 0.0;
  float sampleCount = 0.0;

  for (int i = 0; i < STEPS; i++) {
    float t = tStart + (float(i) + 0.5) * dt;
    vec3 sp = pSurf + sunDir * t;
    float d = mapJelly(sp);
    minOutsideD = min(minOutsideD, d);

    if (d < 0.025) {
      // Soft edge weighting for silky penumbra & caustic bloom
      float inside = smoothstep(0.025, -0.025, d);
      vec3 q = invWarpSlice(sp);
      vec3 zones = getSliceZones(q);

      float isOpaque = zones.x + zones.y * 0.72;
      opaquePath += inside * isOpaque * dt;
      jellyPath += inside * (1.0 - isOpaque * 0.85) * dt;

      // Subtle internal segment caustic bands projected onto plate!
      vec2 u = (uShape == 0) ? q.xy : q.xz;
      float ang = atan(u.y, u.x);
      float segPulse = 0.5 + 0.5 * cos(ang * 10.0);
      float depthFocus = smoothstep(-0.01, -0.11, d); // thicker curved center focuses more light
      segCausticMod += inside * (0.65 + 0.55 * segPulse) * (0.55 + 0.75 * depthFocus);
      sampleCount += inside;
    }
  }

  if (jellyPath < 0.002 && opaquePath < 0.002) {
    // Gentle soft contact penumbra right around the silhouette
    float softPen = smoothstep(0.0, 0.09, minOutsideD);
    return mix(vec3(0.84, 0.78, 0.73), vec3(1.0), softPen);
  }

  // Opaque peel casts a soft warm shadow
  float opaqueAtten = exp(-opaquePath * 7.8);

  // Translucent orange gelatin transmits & focuses luminous tangerine-gold caustic light!
  vec3 beerTrans = exp(-SIGMA_JELLY * (jellyPath * 0.78));
  float avgFocus = (sampleCount > 0.01) ? (segCausticMod / sampleCount) : 0.0;

  // Refractive lensing brightens the core of the projected orange caustic pool!
  float causticGain = 1.0 + 1.05 * avgFocus * smoothstep(0.02, 0.24, jellyPath);
  vec3 causticLight = beerTrans * causticGain * opaqueAtten;

  // Softly blend slight shadow edge around the bright glowing caustic core
  float edgeShadow = mix(0.68, 1.0, smoothstep(0.0, 0.22, jellyPath));
  vec3 result = causticLight * edgeShadow;

  // Keep shadow floor naturally warm (never pitch black in a bright sunlit studio)
  return max(result, vec3(0.36, 0.27, 0.21) * opaqueAtten + vec3(0.24, 0.19, 0.16) * (1.0 - opaqueAtten));
}

// Shade porcelain plate or studio tabletop at hit point p
vec3 shadeStageSurface(vec3 p, vec3 N, vec3 V, bool isPlate, bool allowCaustics) {
  vec3 baseCol;
  float rough;

  if (isPlate) {
    // Warm artisanal matte-glazed ivory porcelain with subtle stoneware depth
    vec2 pd = p.xz - vec2(uPlateX, 0.0);
    float r = length(pd);
    float fineGrain = (noise3(p * 34.0) - 0.5) * 0.018;
    baseCol = vec3(0.965, 0.942, 0.905) + fineGrain;
    // Delicate warm terracotta-beige subtle rim glaze nuance on outer lip
    float rimAccent = smoothstep(1.86, 2.07, r);
    baseCol = mix(baseCol, vec3(0.91, 0.855, 0.79), rimAccent * 0.42);
    rough = 0.16;
  } else {
    // Warm sunlit linen/travertine studio tabletop
    float linen = (noise3(vec3(p.x * 22.0, 0.0, p.z * 22.0)) - 0.5) * 0.02;
    float radialFade = smoothstep(1.5, 9.5, length(p.xz));
    baseCol = mix(vec3(0.905, 0.848, 0.778), vec3(0.94, 0.885, 0.818), radialFade) + linen;
    rough = 0.68;
  }

  // Contact ambient occlusion right under the jelly slice & plate rim
  float dJelly = mapJelly(p);
  float jellyAO = smoothstep(-0.02, 0.28, dJelly);
  // Warm tangerine bounce light bled onto porcelain right around the jelly base!
  float bounceGlow = exp(-max(dJelly, 0.0) * 3.8) * (isPlate ? 0.34 : 0.10);

  float plateAO = 1.0;
  if (!isPlate) {
    float dP = mapPlate(p);
    plateAO = smoothstep(0.0, 0.34, dP);
  }

  // Direct sunlight + translucent orange caustics!
  float NdotL = max(dot(N, uSunDir), 0.0);
  vec3 lightTrans = allowCaustics ? evalJellyCausticShadow(p, uSunDir) : vec3(1.0);

  // Subtle plate self-shadow on tabletop
  if (!isPlate && allowCaustics) {
    float pSh = mapPlate(p + uSunDir * 0.16);
    lightTrans *= mix(0.62, 1.0, smoothstep(-0.04, 0.16, pSh));
  }

  vec3 direct = baseCol * vec3(1.18, 1.09, 0.96) * NdotL * lightTrans;

  // Soft studio hemispherical ambient fill
  vec3 skyFill = mix(vec3(0.42, 0.36, 0.31), vec3(0.56, 0.52, 0.48), N.y * 0.5 + 0.5);
  vec3 ambient = baseCol * skyFill * mix(0.52, 1.0, jellyAO) * mix(0.45, 1.0, plateAO);

  // Warm glowing orange radiosity bounce from the translucent jelly onto the white plate
  vec3 orangeBounce = vec3(1.0, 0.46, 0.06) * bounceGlow * (0.45 + 0.55 * NdotL);

  // Porcelain clearcoat specular + subtle soft orange wet reflection
  vec3 H = normalize(uSunDir + V);
  float specPow = isPlate ? 64.0 : 12.0;
  float spec = pow(max(dot(N, H), 0.0), specPow) * (isPlate ? 0.32 : 0.05) * lightTrans.r;

  float fres = pow(1.0 - max(dot(N, V), 0.0), 5.0);
  vec3 envRefl = evalStudioEnv(reflect(-V, N));
  vec3 reflTint = mix(envRefl, vec3(1.0, 0.55, 0.14), bounceGlow * 1.45);
  float reflStrength = isPlate ? (0.04 + 0.24 * fres) : (0.015 + 0.05 * fres);

  vec3 col = direct + ambient + orangeBounce + vec3(1.0, 0.95, 0.88) * spec;
  col = mix(col, reflTint, reflStrength * (1.0 - rough * 0.5));
  return col;
}

// Fast background/plate trace used for exit refracted rays through the jelly
vec3 traceRefractedExit(vec3 ro, vec3 rd) {
  // Check intersection with plate/table plane if pointing downward
  if (rd.y < -0.005) {
    float tPlane = (-0.01 - ro.y) / rd.y;
    if (tPlane > 0.0 && tPlane < 18.0) {
      vec3 hitP = ro + rd * tPlane;
      float rPlate = length(hitP.xz - vec2(uPlateX, 0.0));
      if (rPlate < 2.12) {
        // Refine on exact plate height
        float h = plateHeightAt(rPlate);
        float tP2 = (h - ro.y) / rd.y;
        hitP = ro + rd * max(0.0, tP2);
        vec3 nP = calcPlateNormal(hitP);
        return shadeStageSurface(hitP, nP, -rd, true, true);
      } else {
        float tTab = (-0.096 - ro.y) / rd.y;
        hitP = ro + rd * max(0.0, tTab);
        return shadeStageSurface(hitP, vec3(0.0, 1.0, 0.0), -rd, false, false);
      }
    }
  }
  return evalStudioEnv(rd);
}

// High-frequency sparkling sugar crystal micro-facets for "sugared" finish
vec2 evalSugarCrystals(vec3 q, vec3 N, vec3 V, vec3 L) {
  vec3 sp = q * 56.0;
  vec3 ip = floor(sp);
  vec3 fp = fract(sp);
  vec3 rnd = hash33(ip + 7.13);
  vec3 facetN = normalize(N + (rnd - 0.5) * 1.15);
  vec3 H = normalize(L + V);
  float glint = pow(max(dot(facetN, H), 0.0), 42.0);
  // Crisp individual crystal facets
  float crystalMask = smoothstep(0.45, 0.15, length(fp - (0.25 + 0.5 * rnd)));
  float frost = 0.22 + 0.14 * rnd.x;
  return vec2(frost, glint * crystalMask * 3.2);
}

// Full physically-inspired volumetric shading of the Jelly Orange Slice!
vec3 shadeJellySlice(vec3 pHit, vec3 rd, vec3 N) {
  vec3 V = -rd;
  vec3 qHit = invWarpSlice(pHit);
  vec3 zones = getSliceZones(qHit);

  // --- 1. OPAQUE / SEMI-TRANSLUCENT PEEL & PITH SHADING ---
  vec3 rindColor = vec3(0.0);
  float rindMask = clamp(zones.x + zones.y, 0.0, 1.0);

  if (rindMask > 0.005) {
    // Organic dimpled orange zest normal perturbation
    vec3 Npeel = N;
    if (zones.x > 0.02) {
      float eD = 0.006;
      float d0 = peelDimples(qHit);
      vec3 dGrad = vec3(
        peelDimples(qHit + vec3(eD, 0.0, 0.0)) - d0,
        peelDimples(qHit + vec3(0.0, eD, 0.0)) - d0,
        peelDimples(qHit + vec3(0.0, 0.0, eD)) - d0
      ) / eD;
      // Project gradient tangent to surface
      dGrad -= N * dot(dGrad, N);
      Npeel = normalize(N - dGrad * 0.085 * zones.x);
    }

    // Vibrant sunlit Valencia orange peel albedo with subtle natural warmth variation
    float zestVar = noise3(qHit * 7.0);
    vec3 peelAlb = mix(vec3(0.95, 0.32, 0.015), vec3(1.0, 0.48, 0.04), zestVar);
    // Slightly deeper orange inside oil-gland pores
    float poreAO = mix(0.86, 1.04, smoothstep(0.18, 0.62, peelDimples(qHit)));
    peelAlb *= poreAO;

    // Soft creamy-ivory spongy pith albedo with warm tangerine edge bleed
    float pithTex = noise3(qHit * 28.0);
    vec3 pithAlb = mix(vec3(0.97, 0.91, 0.77), vec3(0.99, 0.95, 0.86), pithTex);

    vec3 surfAlb = mix(pithAlb, peelAlb, zones.x / max(rindMask, 1e-4));
    vec3 Nuse = mix(N, Npeel, zones.x / max(rindMask, 1e-4));

    // Subsurface wrapped diffuse lighting so peel & pith feel juicy and organic
    float NdotL = dot(Nuse, uSunDir);
    float wrapDiff = max(0.0, (NdotL + 0.38) / 1.38);
    float backTrans = pow(max(dot(-Nuse, uSunDir), 0.0), 2.5) * 0.35;

    vec3 diff = surfAlb * (vec3(1.25, 1.12, 0.96) * wrapDiff + vec3(1.0, 0.42, 0.05) * backTrans);
    vec3 amb = surfAlb * mix(vec3(0.36, 0.28, 0.22), vec3(0.55, 0.48, 0.42), Nuse.y * 0.5 + 0.5);

    // Waxy citrus oil specular on peel, soft velvet sheen on pith
    vec3 H = normalize(uSunDir + V);
    float specExp = mix(18.0, 58.0, zones.x / max(rindMask, 1e-4));
    float specAmt = mix(0.06, 0.48, zones.x / max(rindMask, 1e-4));
    float spec = pow(max(dot(Nuse, H), 0.0), specExp) * specAmt;

    float fresP = pow(1.0 - max(dot(Nuse, V), 0.0), 4.0);
    vec3 envP = evalStudioEnv(reflect(-V, Nuse));

    rindColor = diff + amb + vec3(1.0, 0.94, 0.85) * spec;
    rindColor = mix(rindColor, envP, fresP * mix(0.08, 0.34, zones.x / max(rindMask, 1e-4)));

    // Sugared finish adds frosted sugar sparkles onto the pith edge too
    if (uFinish == 2) {
      vec2 sug = evalSugarCrystals(qHit, Nuse, V, uSunDir);
      rindColor = mix(rindColor, vec3(1.0, 0.97, 0.92), sug.x * 0.35) + vec3(1.15, 1.02, 0.84) * sug.y * 0.55;
    }
  }

  // --- 2. TRANSLUCENT GELATIN VOLUMETRIC REFRACTION & SUBSURFACE SCATTERING ---
  vec3 jellyColor = vec3(0.0);
  if (zones.z > 0.005) {
    // Subtle organic liquid-gelatin micro-ripple normal on the cut face
    vec3 wGrad = vec3(
      sin(qHit.y * 16.0 + qHit.x * 9.0),
      cos(qHit.x * 15.0 - qHit.z * 11.0),
      sin(qHit.z * 14.0 + qHit.y * 12.0)
    ) * 0.014;
    wGrad -= N * dot(wGrad, N);
    vec3 Nwet = normalize(N + wGrad);

    // Physical Schlick Fresnel for wet gelatin (IOR 1.38 => F0 ≈ 0.026)
    float NdotV = max(dot(Nwet, V), 0.0);
    float F0 = 0.026;
    float fresnel = F0 + (1.0 - F0) * pow(1.0 - NdotV, 5.0);

    // Snell refraction entering the translucent gelatin
    vec3 rdIn = refract(rd, Nwet, 1.0 / IOR_JELLY);
    if (dot(rdIn, rdIn) < 0.001) {
      rdIn = reflect(rd, Nwet);
    } else {
      rdIn = normalize(rdIn);
    }

    // Dither starting offset with interleaved gradient noise to keep volumetric march silky smooth
    float dither = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));

    // March through the 3D interior of the gelatin slice!
    const int INT_STEPS = 20;
    const float STEP_LEN = 0.062;

    vec3 transmittance = vec3(1.0);
    vec3 inScatter = vec3(0.0);
    vec3 pCur = pHit - N * 0.012 + rdIn * (dither * STEP_LEN * 0.65);
    vec3 pExit = pCur;
    bool exited = false;

    // Henyey-Greenstein forward scattering phase (makes backlit orange jelly GLOW like liquid sunlight!)
    float cosTheta = dot(rd, uSunDir);
    float g = 0.52;
    float hgPhase = (1.0 - g * g) / (4.0 * PI * pow(max(0.15, 1.0 + g * g - 2.0 * g * cosTheta), 1.5));
    float backGlowBoost = 0.55 + 1.55 * clamp(hgPhase * 2.2, 0.0, 1.8);

    // Subtle internal chromatic dispersion hint via slightly richer saturation in deep interior
    for (int i = 0; i < INT_STEPS; i++) {
      float dIn = mapJelly(pCur);
      if (dIn > 0.004) {
        // Binary refine exit surface slightly
        pExit = pCur - rdIn * (dIn * 0.75);
        exited = true;
        break;
      }

      vec3 qCur = invWarpSlice(pCur);
      vec3 zCur = getSliceZones(qCur);
      vec3 anat = evalCitrusInterior(qCur, rdIn, uSunDir);

      float membrane = anat.x;
      float vesicles = anat.y;
      float bubbles = anat.z;

      // Optical density modulated gently by juice vesicles & membranes
      vec3 localSigma = SIGMA_JELLY * mix(0.88, 1.24, vesicles);
      // Crystal jelly mode is slightly clearer & brighter golden-tangerine
      if (uFinish == 1) {
        localSigma *= 0.80;
      }

      // If interior ray approaches inner peel/pith wall, absorb more warm orange
      float innerPith = zCur.y;
      float innerPeel = zCur.x;

      // Fast local sunlight optical thickness estimate (2 taps toward uSunDir)
      float dSun1 = mapJelly(pCur + uSunDir * 0.16);
      float dSun2 = mapJelly(pCur + uSunDir * 0.36);
      float sunDepth = max(0.0, -dSun1) * 1.1 + max(0.0, -dSun2) * 0.95;
      vec3 sunLightHere = exp(-SIGMA_JELLY * sunDepth * 0.95) * vec3(1.55, 1.32, 0.95);

      // Volume scattering from juicy orange gelatin + vesicles + delicate pale-cream membranes
      vec3 juiceScatterCol = mix(vec3(1.0, 0.42, 0.03), vec3(1.0, 0.68, 0.12), vesicles);
      float juiceScatterDensity = (uFinish == 1 ? 0.58 : 0.92) + vesicles * 0.65;

      // Milky translucent citrus membranes scatter soft sunlit peach-cream light!
      vec3 membCol = vec3(1.0, 0.90, 0.74);
      float membDensity = membrane * 3.1;

      // Inner pith back-wall bounce (creates that unmistakable luminous orange-rind bowl glow!)
      vec3 pithBounce = vec3(1.0, 0.86, 0.62) * innerPith * 4.5 + vec3(0.95, 0.34, 0.03) * innerPeel * 6.0;

      // Combine local scattering emission
      vec3 scatterHere =
        juiceScatterCol * juiceScatterDensity * sunLightHere * backGlowBoost +
        membCol * membDensity * (sunLightHere * 0.85 + vec3(0.32, 0.24, 0.16)) +
        pithBounce * (sunLightHere * 0.65 + vec3(0.24, 0.18, 0.12));

      // Sparkling trapped micro air bubbles catch bright golden-white total internal reflection!
      if (bubbles > 0.01) {
        scatterHere += vec3(1.45, 1.24, 0.88) * bubbles * 14.0 * (0.45 + 0.55 * sunLightHere.r);
      }

      // Accumulate in-scattering weighted by current transmittance
      vec3 stepExt = localSigma + vec3(membDensity * 0.78 + innerPith * 3.2 + innerPeel * 8.5);
      vec3 stepTrans = exp(-stepExt * STEP_LEN);

      // Analytical integral over step avoids brightening artifacts
      inScatter += transmittance * scatterHere * (1.0 - stepTrans) / max(stepExt, vec3(0.001));
      transmittance *= stepTrans;

      if (max(transmittance.r, max(transmittance.g, transmittance.b)) < 0.025) {
        exited = false;
        break;
      }

      pExit = pCur;
      pCur += rdIn * STEP_LEN;
    }

    // Exit refraction onto studio plate / background!
    vec3 bgCol;
    if (exited) {
      vec3 Nexit = calcJellyNormal(pExit);
      vec3 rdOut = refract(rdIn, -Nexit, IOR_JELLY);
      if (dot(rdOut, rdOut) < 0.001) {
        // Total internal reflection inside gelatin rim: warm glowing amber bounce!
        vec3 reflIn = reflect(rdIn, -Nexit);
        bgCol = evalStudioEnv(reflIn) * vec3(1.0, 0.62, 0.16) * 1.15;
      } else {
        rdOut = normalize(rdOut);
        bgCol = traceRefractedExit(pExit + Nexit * 0.012, rdOut);
      }
    } else {
      // Deep thick interior exit fallback
      bgCol = traceRefractedExit(pExit + rdIn * 0.04, rdIn);
    }

    vec3 refractedTotal = inScatter + transmittance * bgCol;

    // Crisp wet studio environment reflection + dual glossy specular highlights
    vec3 R = reflect(-V, Nwet);
    vec3 envRefl = evalStudioEnv(R);

    // Sharp wet sun specular + wider warm glossy gelatin sheen
    vec3 H = normalize(uSunDir + V);
    float specSharp = pow(max(dot(Nwet, H), 0.0), 210.0) * 2.4;
    float specBroad = pow(max(dot(Nwet, H), 0.0), 36.0) * 0.28;

    // Overhead studio ribbon reflection highlight (classic food-photography gelatin shine!)
    vec3 topLightDir = normalize(vec3(-0.15, 0.92, 0.36));
    vec3 Htop = normalize(topLightDir + V);
    float specRibbon = pow(max(dot(Nwet, Htop), 0.0), 92.0) * 0.72;

    jellyColor = mix(refractedTotal, envRefl, clamp(fresnel * 1.15, 0.0, 0.88));
    jellyColor += vec3(1.0, 0.97, 0.92) * (specSharp + specRibbon) + vec3(1.0, 0.84, 0.55) * specBroad;

    // Subtle warm backlit rim-glow right along grazing translucent gelatin edges
    float rimLight = pow(1.0 - NdotV, 3.2) * (0.35 + 0.65 * max(dot(rd, uSunDir), 0.0));
    jellyColor += vec3(1.0, 0.58, 0.10) * rimLight * 0.42;

    // Sugared Jelly Finish: translucent glistening sugar crystal coating + twinkling sparkles!
    if (uFinish == 2) {
      vec2 sug = evalSugarCrystals(qHit, Nwet, V, uSunDir);
      vec3 sugarTint = mix(vec3(1.0, 0.92, 0.80), vec3(1.0, 0.98, 0.95), fresnel);
      jellyColor = mix(jellyColor, sugarTint * (0.78 + 0.35 * max(dot(Nwet, uSunDir), 0.0)), sug.x * 0.34);
      jellyColor += vec3(1.35, 1.18, 0.92) * sug.y;
    }
  }

  return mix(jellyColor, rindColor, rindMask);
}

// ACES Filmic tone mapping for rich appetizing highlights & saturated orange depths
vec3 acesFilm(vec3 x) {
  const float a = 2.51;
  const float b = 0.03;
  const float c = 2.43;
  const float d = 0.59;
  const float e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uResolution) / uResolution.y;

  // Build studio camera basis
  vec3 cw = normalize(uCamTarget - uCamPos);
  vec3 cu = normalize(cross(cw, vec3(0.0, 1.0, 0.0)));
  vec3 cv = cross(cu, cw);

  float focal = 0.5 / tan(radians(uFov) * 0.5);
  vec3 rd = normalize(cu * uv.x + cv * uv.y + cw * focal);
  vec3 ro = uCamPos;

  // Fast bounding-sphere test for the jelly slice (keeps background pixels super fast!)
  vec3 jellyCenter = vec3(uPlateX, (uShape == 0 ? 0.62 : 0.24) + uDeform1.w, 0.0);
  vec2 hitJellyBound = intersectSphere(ro, rd, jellyCenter, 1.56);

  float tJelly = 1e9;
  bool hitJelly = false;

  if (hitJellyBound.y > 0.0) {
    float t = max(0.05, hitJellyBound.x);
    float tMax = hitJellyBound.y;
    for (int i = 0; i < 58; i++) {
      vec3 p = ro + rd * t;
      float d = mapJelly(p);
      if (d < 0.0014) {
        tJelly = t;
        hitJelly = true;
        break;
      }
      t += max(d, 0.004);
      if (t > tMax) break;
    }
  }

  // Trace shallow porcelain plate & tabletop
  float tStage = 1e9;
  bool hitPlate = false;
  bool hitTable = false;

  // Check plate bounding cylinder/sphere
  vec2 hitPlateBound = intersectSphere(ro, rd, vec3(uPlateX, 0.04, 0.0), 2.25);
  if (hitPlateBound.y > 0.0) {
    float t = max(0.05, hitPlateBound.x);
    float tMax = min(hitPlateBound.y, tJelly);
    for (int i = 0; i < 42; i++) {
      if (t > tMax) break;
      vec3 p = ro + rd * t;
      float d = mapPlate(p);
      if (d < 0.0018) {
        tStage = t;
        hitPlate = true;
        break;
      }
      t += max(d, 0.005);
    }
  }

  // Analytical tabletop plane at y = -0.096
  if (!hitPlate && rd.y < -0.001) {
    float tT = (-0.096 - ro.y) / rd.y;
    if (tT > 0.0 && tT < 28.0 && tT < tJelly) {
      tStage = tT;
      hitTable = true;
    }
  }

  vec3 col;
  if (hitJelly && tJelly <= tStage) {
    vec3 pHit = ro + rd * tJelly;
    vec3 N = calcJellyNormal(pHit);
    col = shadeJellySlice(pHit, rd, N);
  } else if (hitPlate) {
    vec3 pHit = ro + rd * tStage;
    vec3 N = calcPlateNormal(pHit);
    col = shadeStageSurface(pHit, N, -rd, true, true);
  } else if (hitTable) {
    vec3 pHit = ro + rd * tStage;
    col = shadeStageSurface(pHit, vec3(0.0, 1.0, 0.0), -rd, false, true);
    // Soft aerial haze blending tabletop seamlessly into sunlit studio cyclorama
    float fog = smoothstep(5.5, 19.5, tStage);
    col = mix(col, evalStudioEnv(vec3(rd.x, max(rd.y, 0.02), rd.z)), fog);
  } else {
    col = evalStudioEnv(rd);
  }

  // Slight exposure boost for bright editorial sunlit photography look
  col *= 1.06;
  col = acesFilm(col);

  // Very gentle warm studio vignette
  float vig = 1.0 - dot(uv * vec2(0.55, 0.65), uv * vec2(0.55, 0.65)) * 0.22;
  col *= clamp(vig, 0.82, 1.0);

  // sRGB gamma encoding + tiny anti-banding dither
  col = pow(max(col, vec3(0.0)), vec3(1.0 / 2.2));
  col += (hash12(gl_FragCoord.xy) - 0.5) / 255.0;

  fragColor = vec4(col, 1.0);
}
`;
})();
