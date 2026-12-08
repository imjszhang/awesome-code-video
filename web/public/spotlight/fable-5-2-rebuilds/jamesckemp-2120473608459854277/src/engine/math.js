// ESCAPE 2: THE MERIDIAN SANCTUM — 3D Math, Raycasting & Collision Utilities
(function (global) {
  'use strict';

  const Math3D = {};

  Math3D.DEG2RAD = Math.PI / 180;
  Math3D.RAD2DEG = 180 / Math.PI;

  Math3D.clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  Math3D.lerp = (a, b, t) => a + (b - a) * t;
  Math3D.smoothstep = (t) => t * t * (3 - 2 * t);
  Math3D.damp = (a, b, lambda, dt) => a + (b - a) * (1 - Math.exp(-lambda * dt));

  // Vec3 helpers (plain arrays [x, y, z] for zero-boilerplate interop)
  Math3D.v3 = (x = 0, y = 0, z = 0) => [x, y, z];
  Math3D.v3Add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  Math3D.v3Sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  Math3D.v3Scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
  Math3D.v3Dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  Math3D.v3Cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
  Math3D.v3Len = (a) => Math.hypot(a[0], a[1], a[2]);
  Math3D.v3Dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  Math3D.v3Norm = (a) => {
    const l = Math.hypot(a[0], a[1], a[2]);
    return l > 1e-6 ? [a[0] / l, a[1] / l, a[2] / l] : [0, 0, 1];
  };

  // Column-major 4x4 Float32Array matrices (WebGL convention)
  Math3D.m4Identity = () => {
    const m = new Float32Array(16);
    m[0] = m[5] = m[10] = m[15] = 1;
    return m;
  };

  Math3D.m4Mul = (a, b, out = new Float32Array(16)) => {
    const a00 = a[0], a01 = a[1], a02 = a[2], a03 = a[3];
    const a10 = a[4], a11 = a[5], a12 = a[6], a13 = a[7];
    const a20 = a[8], a21 = a[9], a22 = a[10], a23 = a[11];
    const a30 = a[12], a31 = a[13], a32 = a[14], a33 = a[15];

    for (let i = 0; i < 4; i++) {
      const b0 = b[i * 4], b1 = b[i * 4 + 1], b2 = b[i * 4 + 2], b3 = b[i * 4 + 3];
      out[i * 4]     = b0 * a00 + b1 * a10 + b2 * a20 + b3 * a30;
      out[i * 4 + 1] = b0 * a01 + b1 * a11 + b2 * a21 + b3 * a31;
      out[i * 4 + 2] = b0 * a02 + b1 * a12 + b2 * a22 + b3 * a32;
      out[i * 4 + 3] = b0 * a03 + b1 * a13 + b2 * a23 + b3 * a33;
    }
    return out;
  };

  Math3D.m4Perspective = (fovyRad, aspect, near, far) => {
    const f = 1.0 / Math.tan(fovyRad * 0.5);
    const nf = 1 / (near - far);
    const out = new Float32Array(16);
    out[0] = f / aspect;
    out[5] = f;
    out[10] = (far + near) * nf;
    out[11] = -1;
    out[14] = 2 * far * near * nf;
    return out;
  };

  Math3D.m4Ortho = (left, right, bottom, top, near, far) => {
    const lr = 1 / (left - right);
    const bt = 1 / (bottom - top);
    const nf = 1 / (near - far);
    const out = new Float32Array(16);
    out[0] = -2 * lr;
    out[5] = -2 * bt;
    out[10] = 2 * nf;
    out[12] = (left + right) * lr;
    out[13] = (top + bottom) * bt;
    out[14] = (far + near) * nf;
    out[15] = 1;
    return out;
  };

  Math3D.m4LookAt = (eye, target, up = [0, 1, 0]) => {
    let zx = eye[0] - target[0];
    let zy = eye[1] - target[1];
    let zz = eye[2] - target[2];
    let len = Math.hypot(zx, zy, zz);
    if (len < 1e-6) { zz = 1; } else { zx /= len; zy /= len; zz /= len; }

    let xx = up[1] * zz - up[2] * zy;
    let xy = up[2] * zx - up[0] * zz;
    let xz = up[0] * zy - up[1] * zx;
    len = Math.hypot(xx, xy, xz);
    if (len < 1e-6) { xx = 1; xy = 0; xz = 0; } else { xx /= len; xy /= len; xz /= len; }

    const yx = zy * xz - zz * xy;
    const yy = zz * xx - zx * xz;
    const yz = zx * xy - zy * xx;

    const out = new Float32Array(16);
    out[0] = xx; out[1] = yx; out[2] = zx; out[3] = 0;
    out[4] = xy; out[5] = yy; out[6] = zy; out[7] = 0;
    out[8] = xz; out[9] = yz; out[10] = zz; out[11] = 0;
    out[12] = -(xx * eye[0] + xy * eye[1] + xz * eye[2]);
    out[13] = -(yx * eye[0] + yy * eye[1] + yz * eye[2]);
    out[14] = -(zx * eye[0] + zy * eye[1] + zz * eye[2]);
    out[15] = 1;
    return out;
  };

  // TRS matrix: Translate * RotY * RotX * RotZ * Scale
  Math3D.m4TRS = (pos, rot, scale, out = new Float32Array(16)) => {
    const cx = Math.cos(rot[0]), sx = Math.sin(rot[0]);
    const cy = Math.cos(rot[1]), sy = Math.sin(rot[1]);
    const cz = Math.cos(rot[2]), sz = Math.sin(rot[2]);

    // R = Ry * Rx * Rz
    const r00 = cy * cz + sy * sx * sz;
    const r01 = cx * sz;
    const r02 = -sy * cz + cy * sx * sz;

    const r10 = -cy * sz + sy * sx * cz;
    const r11 = cx * cz;
    const r12 = sy * sz + cy * sx * cz;

    const r20 = sy * cx;
    const r21 = -sx;
    const r22 = cy * cx;

    const sxv = scale[0], syv = scale[1], szv = scale[2];
    out[0] = r00 * sxv; out[1] = r01 * sxv; out[2] = r02 * sxv; out[3] = 0;
    out[4] = r10 * syv; out[5] = r11 * syv; out[6] = r12 * syv; out[7] = 0;
    out[8] = r20 * szv; out[9] = r21 * szv; out[10] = r22 * szv; out[11] = 0;
    out[12] = pos[0];   out[13] = pos[1];   out[14] = pos[2];   out[15] = 1;
    return out;
  };

  // Normal matrix (inverse transpose of upper 3x3)
  Math3D.m3NormalFromM4 = (m, out = new Float32Array(9)) => {
    const a00 = m[0], a01 = m[1], a02 = m[2];
    const a10 = m[4], a11 = m[5], a12 = m[6];
    const a20 = m[8], a21 = m[9], a22 = m[10];

    const b01 = a22 * a11 - a12 * a21;
    const b11 = -a22 * a10 + a12 * a20;
    const b21 = a21 * a10 - a11 * a20;

    let det = a00 * b01 + a01 * b11 + a02 * b21;
    if (Math.abs(det) < 1e-8) {
      out[0] = 1; out[1] = 0; out[2] = 0;
      out[3] = 0; out[4] = 1; out[5] = 0;
      out[6] = 0; out[7] = 0; out[8] = 1;
      return out;
    }
    det = 1.0 / det;
    out[0] = b01 * det;
    out[1] = (-a22 * a01 + a02 * a21) * det;
    out[2] = (a12 * a01 - a02 * a11) * det;
    out[3] = b11 * det;
    out[4] = (a22 * a00 - a02 * a20) * det;
    out[5] = (-a12 * a00 + a02 * a10) * det;
    out[6] = b21 * det;
    out[7] = (-a21 * a00 + a01 * a20) * det;
    out[8] = (a11 * a00 - a01 * a10) * det;
    return out;
  };

  Math3D.m4TransformPoint = (m, p) => [
    m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12],
    m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13],
    m[2] * p[0] + m[6] * p[1] + m[10] * p[2] + m[14],
  ];

  // Invert affine or general 4x4 matrix (used for screen-to-ray & OBB raycasts)
  Math3D.m4Invert = (a, out = new Float32Array(16)) => {
    const a00 = a[0], a01 = a[1], a02 = a[2], a03 = a[3];
    const a10 = a[4], a11 = a[5], a12 = a[6], a13 = a[7];
    const a20 = a[8], a21 = a[9], a22 = a[10], a23 = a[11];
    const a30 = a[12], a31 = a[13], a32 = a[14], a33 = a[15];

    const b00 = a00 * a11 - a01 * a10;
    const b01 = a00 * a12 - a02 * a10;
    const b02 = a00 * a13 - a03 * a10;
    const b03 = a01 * a12 - a02 * a11;
    const b04 = a01 * a13 - a03 * a11;
    const b05 = a02 * a13 - a03 * a12;
    const b06 = a20 * a31 - a21 * a30;
    const b07 = a20 * a32 - a22 * a30;
    const b08 = a20 * a33 - a23 * a30;
    const b09 = a21 * a32 - a22 * a31;
    const b10 = a21 * a33 - a23 * a31;
    const b11 = a22 * a33 - a23 * a32;

    let det = b00 * b11 - b01 * b10 + b02 * b09 + b03 * b08 - b04 * b07 + b05 * b06;
    if (Math.abs(det) < 1e-8) return null;
    det = 1.0 / det;

    out[0] = (a11 * b11 - a12 * b10 + a13 * b09) * det;
    out[1] = (a02 * b10 - a01 * b11 - a03 * b09) * det;
    out[2] = (a31 * b05 - a32 * b04 + a33 * b03) * det;
    out[3] = (a22 * b04 - a21 * b05 - a23 * b03) * det;
    out[4] = (a12 * b08 - a10 * b11 - a13 * b07) * det;
    out[5] = (a00 * b11 - a02 * b08 + a03 * b07) * det;
    out[6] = (a32 * b02 - a30 * b05 - a33 * b01) * det;
    out[7] = (a20 * b05 - a22 * b02 + a23 * b01) * det;
    out[8] = (a10 * b10 - a11 * b08 + a13 * b06) * det;
    out[9] = (a01 * b08 - a00 * b10 - a03 * b06) * det;
    out[10] = (a30 * b04 - a31 * b02 + a33 * b00) * det;
    out[11] = (a21 * b02 - a20 * b04 - a23 * b00) * det;
    out[12] = (a11 * b07 - a10 * b09 - a12 * b06) * det;
    out[13] = (a00 * b09 - a01 * b07 + a02 * b06) * det;
    out[14] = (a31 * b01 - a30 * b03 - a32 * b00) * det;
    out[15] = (a20 * b03 - a21 * b01 + a22 * b00) * det;
    return out;
  };

  // Ray-AABB slab intersection: returns distance t >= 0 or -1
  Math3D.rayAABB = (orig, dir, minB, maxB) => {
    let tmin = -Infinity;
    let tmax = Infinity;
    for (let i = 0; i < 3; i++) {
      const d = dir[i];
      if (Math.abs(d) < 1e-8) {
        if (orig[i] < minB[i] || orig[i] > maxB[i]) return -1;
      } else {
        let t1 = (minB[i] - orig[i]) / d;
        let t2 = (maxB[i] - orig[i]) / d;
        if (t1 > t2) { const tmp = t1; t1 = t2; t2 = tmp; }
        if (t1 > tmin) tmin = t1;
        if (t2 < tmax) tmax = t2;
        if (tmin > tmax) return -1;
      }
    }
    return tmax < 0 ? -1 : (tmin >= 0 ? tmin : tmax);
  };

  // Resolve 2D circle vs AABB collision on XZ plane
  Math3D.resolveCircleAABB = (px, pz, radius, box) => {
    const cx = Math3D.clamp(px, box.minX, box.maxX);
    const cz = Math3D.clamp(pz, box.minZ, box.maxZ);
    const dx = px - cx;
    const dz = pz - cz;
    const distSq = dx * dx + dz * dz;
    if (distSq >= radius * radius) return [px, pz];
    if (distSq < 1e-8) {
      // Inside box: push out along shortest axis
      const dl = Math.abs(px - box.minX);
      const dr = Math.abs(box.maxX - px);
      const db = Math.abs(pz - box.minZ);
      const df = Math.abs(box.maxZ - pz);
      const m = Math.min(dl, dr, db, df);
      if (m === dl) return [box.minX - radius, pz];
      if (m === dr) return [box.maxX + radius, pz];
      if (m === db) return [px, box.minZ - radius];
      return [px, box.maxZ + radius];
    }
    const dist = Math.sqrt(distSq);
    const push = radius - dist;
    return [px + (dx / dist) * push, pz + (dz / dist) * push];
  };

  // Camera forward vector from yaw (Y) & pitch (X)
  Math3D.cameraForward = (yaw, pitch) => {
    const cp = Math.cos(pitch);
    return [
      -Math.sin(yaw) * cp,
      Math.sin(pitch),
      -Math.cos(yaw) * cp,
    ];
  };

  global.Math3D = Math3D;
})(typeof window !== 'undefined' ? window : globalThis);
