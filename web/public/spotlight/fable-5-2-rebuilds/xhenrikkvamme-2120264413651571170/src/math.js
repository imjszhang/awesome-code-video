/* ==========================================================================
   AETHER — Math, Vector/Matrix Linear Algebra, PRNG & Astrophysical Color
   ========================================================================== */

window.AetherMath = (function () {
  'use strict';

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function smoothstep(edge0, edge1, x) {
    const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
    return t * t * (3 - 2 * t);
  }

  function damp(current, target, lambda, dt) {
    return lerp(current, target, 1 - Math.exp(-lambda * dt));
  }

  // Fast deterministic Mulberry32 PRNG for reproducible galaxies & cosmic web
  function createRNG(seed) {
    let a = seed >>> 0;
    return function () {
      a |= 0;
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function gaussian(rng) {
    let u = 0;
    let v = 0;
    while (u === 0) u = rng();
    while (v === 0) v = rng();
    return Math.sqrt(-2.0 * Math.log(u)) * Math.cos(2.0 * Math.PI * v);
  }

  // Physically inspired blackbody Kelvin (1500K - 32000K) to linear RGB
  function kelvinToRGB(kelvin) {
    const temp = clamp(kelvin, 1200, 35000) / 100.0;
    let r, g, b;
    if (temp <= 66) {
      r = 255;
      g = 99.4708025861 * Math.log(temp) - 161.1195681661;
      b = temp <= 19 ? 0 : 138.5177312231 * Math.log(temp - 10) - 305.0447927307;
    } else {
      r = 329.698727446 * Math.pow(temp - 60, -0.1332047592);
      g = 288.1221695283 * Math.pow(temp - 60, -0.0755148492);
      b = 255;
    }
    return [
      clamp(r / 255, 0, 1),
      clamp(g / 255, 0, 1),
      clamp(b / 255, 0, 1),
    ];
  }

  // Vector3 operations (plain 3-element arrays or Float32Array)
  const Vec3 = {
    create(x = 0, y = 0, z = 0) {
      return [x, y, z];
    },
    add(a, b) {
      return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
    },
    sub(a, b) {
      return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
    },
    scale(a, s) {
      return [a[0] * s, a[1] * s, a[2] * s];
    },
    dot(a, b) {
      return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    },
    cross(a, b) {
      return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
      ];
    },
    length(a) {
      return Math.hypot(a[0], a[1], a[2]);
    },
    normalize(a) {
      const l = Math.hypot(a[0], a[1], a[2]) || 1e-8;
      return [a[0] / l, a[1] / l, a[2] / l];
    },
    lerp(a, b, t) {
      return [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
      ];
    },
  };

  // Column-major 4x4 Matrix operations for WebGL2
  const Mat4 = {
    create() {
      const m = new Float32Array(16);
      m[0] = m[5] = m[10] = m[15] = 1;
      return m;
    },

    perspective(out, fovyRad, aspect, near, far) {
      const f = 1.0 / Math.tan(fovyRad * 0.5);
      out.fill(0);
      out[0] = f / aspect;
      out[5] = f;
      out[10] = (far + near) / (near - far);
      out[11] = -1;
      out[14] = (2 * far * near) / (near - far);
      return out;
    },

    lookAt(out, eye, center, up) {
      const z = Vec3.normalize(Vec3.sub(eye, center));
      let x = Vec3.cross(up, z);
      if (Vec3.length(x) < 1e-6) {
        x = Vec3.cross([0, 0, 1], z);
      }
      x = Vec3.normalize(x);
      const y = Vec3.cross(z, x);

      out[0] = x[0]; out[1] = y[0]; out[2] = z[0]; out[3] = 0;
      out[4] = x[1]; out[5] = y[1]; out[6] = z[1]; out[7] = 0;
      out[8] = x[2]; out[9] = y[2]; out[10] = z[2]; out[11] = 0;
      out[12] = -Vec3.dot(x, eye);
      out[13] = -Vec3.dot(y, eye);
      out[14] = -Vec3.dot(z, eye);
      out[15] = 1;
      return out;
    },

    multiply(out, a, b) {
      const r = new Float32Array(16);
      for (let c = 0; c < 4; c++) {
        for (let row = 0; row < 4; row++) {
          r[c * 4 + row] =
            a[0 * 4 + row] * b[c * 4 + 0] +
            a[1 * 4 + row] * b[c * 4 + 1] +
            a[2 * 4 + row] * b[c * 4 + 2] +
            a[3 * 4 + row] * b[c * 4 + 3];
        }
      }
      out.set(r);
      return out;
    },

    fromTranslationRotationScale(out, pos, rotY, tiltZ, scale) {
      const cy = Math.cos(rotY), sy = Math.sin(rotY);
      const cz = Math.cos(tiltZ), sz = Math.sin(tiltZ);
      const sx = Array.isArray(scale) ? scale[0] : scale;
      const syS = Array.isArray(scale) ? scale[1] : scale;
      const szS = Array.isArray(scale) ? scale[2] : scale;

      // R = Rz(tiltZ) * Ry(rotY)
      const r00 = cz * cy;
      const r01 = -sz;
      const r02 = cz * sy;
      const r10 = sz * cy;
      const r11 = cz;
      const r12 = sz * sy;
      const r20 = -sy;
      const r21 = 0;
      const r22 = cy;

      out[0] = r00 * sx;  out[1] = r10 * sx;  out[2] = r20 * sx;  out[3] = 0;
      out[4] = r01 * syS; out[5] = r11 * syS; out[6] = r21 * syS; out[7] = 0;
      out[8] = r02 * szS; out[9] = r12 * szS; out[10] = r22 * szS; out[11] = 0;
      out[12] = pos[0];   out[13] = pos[1];   out[14] = pos[2];   out[15] = 1;
      return out;
    },

    project(worldPos, viewProj, width, height) {
      const x = worldPos[0], y = worldPos[1], z = worldPos[2];
      const cx = viewProj[0] * x + viewProj[4] * y + viewProj[8] * z + viewProj[12];
      const cy = viewProj[1] * x + viewProj[5] * y + viewProj[9] * z + viewProj[13];
      const cz = viewProj[2] * x + viewProj[6] * y + viewProj[10] * z + viewProj[14];
      const cw = viewProj[3] * x + viewProj[7] * y + viewProj[11] * z + viewProj[15];
      if (cw <= 0.001) return null;
      const ndcX = cx / cw;
      const ndcY = cy / cw;
      const ndcZ = cz / cw;
      if (ndcZ < -1 || ndcZ > 1) return null;
      return {
        x: (ndcX * 0.5 + 0.5) * width,
        y: (1.0 - (ndcY * 0.5 + 0.5)) * height,
        depth: cw,
        visible: ndcX >= -1.15 && ndcX <= 1.15 && ndcY >= -1.15 && ndcY <= 1.15,
      };
    },
  };

  // Ray-sphere intersection for interactive picking of celestial objects
  function screenRay(ndcX, ndcY, camPos, camRight, camUp, camForward, tanHalfFov, aspect) {
    const rx = camForward[0] + camRight[0] * ndcX * aspect * tanHalfFov + camUp[0] * ndcY * tanHalfFov;
    const ry = camForward[1] + camRight[1] * ndcX * aspect * tanHalfFov + camUp[1] * ndcY * tanHalfFov;
    const rz = camForward[2] + camRight[2] * ndcX * aspect * tanHalfFov + camUp[2] * ndcY * tanHalfFov;
    return {
      origin: camPos,
      dir: Vec3.normalize([rx, ry, rz]),
    };
  }

  function intersectRaySphere(rayOrigin, rayDir, sphereCenter, radius) {
    const oc = Vec3.sub(rayOrigin, sphereCenter);
    const b = Vec3.dot(oc, rayDir);
    const c = Vec3.dot(oc, oc) - radius * radius;
    const disc = b * b - c;
    if (disc < 0) return -1;
    const t = -b - Math.sqrt(disc);
    return t > 0 ? t : -1;
  }

  return {
    clamp,
    lerp,
    smoothstep,
    damp,
    createRNG,
    gaussian,
    kelvinToRGB,
    Vec3,
    Mat4,
    screenRay,
    intersectRaySphere,
  };
})();
