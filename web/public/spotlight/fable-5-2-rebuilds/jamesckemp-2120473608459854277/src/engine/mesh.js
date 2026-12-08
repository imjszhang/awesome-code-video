// ESCAPE 2: THE MERIDIAN SANCTUM — Procedural 3D Mesh Builder (with Tangents & Bounds)
(function (global) {
  'use strict';

  const MeshBuilder = {};

  function computeTangentsAndBounds(positions, normals, uvs, indices) {
    const vCount = positions.length / 3;
    const tangents = new Float32Array(vCount * 3);

    for (let i = 0; i < indices.length; i += 3) {
      const i0 = indices[i], i1 = indices[i + 1], i2 = indices[i + 2];
      const p0x = positions[i0 * 3], p0y = positions[i0 * 3 + 1], p0z = positions[i0 * 3 + 2];
      const p1x = positions[i1 * 3], p1y = positions[i1 * 3 + 1], p1z = positions[i1 * 3 + 2];
      const p2x = positions[i2 * 3], p2y = positions[i2 * 3 + 1], p2z = positions[i2 * 3 + 2];

      const u0 = uvs[i0 * 2], v0 = uvs[i0 * 2 + 1];
      const u1 = uvs[i1 * 2], v1 = uvs[i1 * 2 + 1];
      const u2 = uvs[i2 * 2], v2 = uvs[i2 * 2 + 1];

      const e1x = p1x - p0x, e1y = p1y - p0y, e1z = p1z - p0z;
      const e2x = p2x - p0x, e2y = p2y - p0y, e2z = p2z - p0z;
      const du1 = u1 - u0, dv1 = v1 - v0;
      const du2 = u2 - u0, dv2 = v2 - v0;

      const det = du1 * dv2 - du2 * dv1;
      const f = Math.abs(det) > 1e-6 ? 1.0 / det : 0.0;
      const tx = f * (dv2 * e1x - dv1 * e2x);
      const ty = f * (dv2 * e1y - dv1 * e2y);
      const tz = f * (dv2 * e1z - dv1 * e2z);

      tangents[i0 * 3] += tx; tangents[i0 * 3 + 1] += ty; tangents[i0 * 3 + 2] += tz;
      tangents[i1 * 3] += tx; tangents[i1 * 3 + 1] += ty; tangents[i1 * 3 + 2] += tz;
      tangents[i2 * 3] += tx; tangents[i2 * 3 + 1] += ty; tangents[i2 * 3 + 2] += tz;
    }

    const minB = [Infinity, Infinity, Infinity];
    const maxB = [-Infinity, -Infinity, -Infinity];

    for (let i = 0; i < vCount; i++) {
      const x = positions[i * 3], y = positions[i * 3 + 1], z = positions[i * 3 + 2];
      if (x < minB[0]) minB[0] = x; if (x > maxB[0]) maxB[0] = x;
      if (y < minB[1]) minB[1] = y; if (y > maxB[1]) maxB[1] = y;
      if (z < minB[2]) minB[2] = z; if (z > maxB[2]) maxB[2] = z;

      const nx = normals[i * 3], ny = normals[i * 3 + 1], nz = normals[i * 3 + 2];
      let tx = tangents[i * 3], ty = tangents[i * 3 + 1], tz = tangents[i * 3 + 2];
      // Gram-Schmidt orthogonalize
      const dot = nx * tx + ny * ty + nz * tz;
      tx -= nx * dot; ty -= ny * dot; tz -= nz * dot;
      const len = Math.hypot(tx, ty, tz);
      if (len > 1e-5) {
        tangents[i * 3] = tx / len;
        tangents[i * 3 + 1] = ty / len;
        tangents[i * 3 + 2] = tz / len;
      } else {
        // Fallback perpendicular vector
        const upX = Math.abs(ny) < 0.9 ? 0 : 1;
        const upY = Math.abs(ny) < 0.9 ? 1 : 0;
        const fx = upY * nz, fy = -upX * nz, fz = upX * ny - upY * nx;
        const fl = Math.hypot(fx, fy, fz) || 1;
        tangents[i * 3] = fx / fl;
        tangents[i * 3 + 1] = fy / fl;
        tangents[i * 3 + 2] = fz / fl;
      }
    }

    return {
      positions: new Float32Array(positions),
      normals: new Float32Array(normals),
      tangents,
      uvs: new Float32Array(uvs),
      indices: vCount > 65535 ? new Uint32Array(indices) : new Uint16Array(indices),
      bounds: { min: minB, max: maxB },
    };
  }

  // Merge multiple mesh descriptors into one GPU draw call (with optional local offset/scale)
  MeshBuilder.merge = (parts) => {
    const pos = [], norm = [], uv = [], idx = [];
    let vOff = 0;
    for (const part of parts) {
      const m = part.mesh || part;
      const ox = part.offset ? part.offset[0] : 0;
      const oy = part.offset ? part.offset[1] : 0;
      const oz = part.offset ? part.offset[2] : 0;
      const sx = part.scale ? part.scale[0] : 1;
      const sy = part.scale ? part.scale[1] : 1;
      const sz = part.scale ? part.scale[2] : 1;
      const rx = part.rot ? part.rot[0] : 0;
      const ry = part.rot ? part.rot[1] : 0;
      const rz = part.rot ? part.rot[2] : 0;
      const hasRot = rx !== 0 || ry !== 0 || rz !== 0;
      const trs = hasRot ? Math3D.m4TRS([ox, oy, oz], [rx, ry, rz], [sx, sy, sz]) : null;
      const nMat = hasRot ? Math3D.m3NormalFromM4(trs) : null;

      const count = m.positions.length / 3;
      for (let i = 0; i < count; i++) {
        const px = m.positions[i * 3], py = m.positions[i * 3 + 1], pz = m.positions[i * 3 + 2];
        const nx = m.normals[i * 3], ny = m.normals[i * 3 + 1], nz = m.normals[i * 3 + 2];
        if (trs) {
          pos.push(
            trs[0] * px + trs[4] * py + trs[8] * pz + trs[12],
            trs[1] * px + trs[5] * py + trs[9] * pz + trs[13],
            trs[2] * px + trs[6] * py + trs[10] * pz + trs[14]
          );
          const rnx = nMat[0] * nx + nMat[3] * ny + nMat[6] * nz;
          const rny = nMat[1] * nx + nMat[4] * ny + nMat[7] * nz;
          const rnz = nMat[2] * nx + nMat[5] * ny + nMat[8] * nz;
          const nl = Math.hypot(rnx, rny, rnz) || 1;
          norm.push(rnx / nl, rny / nl, rnz / nl);
        } else {
          pos.push(px * sx + ox, py * sy + oy, pz * sz + oz);
          norm.push(nx, ny, nz);
        }
        uv.push(m.uvs[i * 2], m.uvs[i * 2 + 1]);
      }
      for (let i = 0; i < m.indices.length; i++) {
        idx.push(m.indices[i] + vOff);
      }
      vOff += count;
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Box centered at origin, optional world-proportional UV tiling (uvTile = [uScale, vScale] or number)
  MeshBuilder.createBox = (w = 1, h = 1, d = 1, uvTile = null) => {
    const hw = w * 0.5, hh = h * 0.5, hd = d * 0.5;
    const pos = [], norm = [], uv = [], idx = [];

    const faces = [
      // +Z Front
      { n: [0, 0, 1],  verts: [[-hw, -hh, hd], [hw, -hh, hd], [hw, hh, hd], [-hw, hh, hd]], fw: w, fh: h },
      // -Z Back
      { n: [0, 0, -1], verts: [[hw, -hh, -hd], [-hw, -hh, -hd], [-hw, hh, -hd], [hw, hh, -hd]], fw: w, fh: h },
      // +X Right
      { n: [1, 0, 0],  verts: [[hw, -hh, hd], [hw, -hh, -hd], [hw, hh, -hd], [hw, hh, hd]], fw: d, fh: h },
      // -X Left
      { n: [-1, 0, 0], verts: [[-hw, -hh, -hd], [-hw, -hh, hd], [-hw, hh, hd], [-hw, hh, -hd]], fw: d, fh: h },
      // +Y Top
      { n: [0, 1, 0],  verts: [[-hw, hh, hd], [hw, hh, hd], [hw, hh, -hd], [-hw, hh, -hd]], fw: w, fh: d },
      // -Y Bottom
      { n: [0, -1, 0], verts: [[-hw, -hh, -hd], [hw, -hh, -hd], [hw, -hh, hd], [-hw, -hh, hd]], fw: w, fh: d },
    ];

    let v = 0;
    for (const f of faces) {
      let uMax = 1, vMax = 1;
      if (typeof uvTile === 'number') {
        uMax = Math.max(0.25, f.fw * uvTile);
        vMax = Math.max(0.25, f.fh * uvTile);
      } else if (Array.isArray(uvTile)) {
        uMax = uvTile[0]; vMax = uvTile[1];
      }
      const fuvs = [[0, vMax], [uMax, vMax], [uMax, 0], [0, 0]];
      for (let i = 0; i < 4; i++) {
        pos.push(f.verts[i][0], f.verts[i][1], f.verts[i][2]);
        norm.push(f.n[0], f.n[1], f.n[2]);
        uv.push(fuvs[i][0], fuvs[i][1]);
      }
      idx.push(v, v + 1, v + 2, v, v + 2, v + 3);
      v += 4;
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Single-sided plane facing +Z (useful for paintings, screens, plaques, UV wall clues)
  MeshBuilder.createPlane = (w = 1, h = 1, uTile = 1, vTile = 1) => {
    const hw = w * 0.5, hh = h * 0.5;
    const pos = [-hw, -hh, 0, hw, -hh, 0, hw, hh, 0, -hw, hh, 0];
    const norm = [0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1];
    const uv = [0, vTile, uTile, vTile, uTile, 0, 0, 0];
    const idx = [0, 1, 2, 0, 2, 3];
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Cylinder or truncated cone along Y axis
  MeshBuilder.createCylinder = (rTop = 0.5, rBot = 0.5, height = 1, segs = 20, capped = true) => {
    const pos = [], norm = [], uv = [], idx = [];
    const hh = height * 0.5;
    const slope = (rBot - rTop) / height;

    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      const a = t * Math.PI * 2;
      const ca = Math.cos(a), sa = Math.sin(a);
      const nx = ca, ny = slope, nz = sa;
      const nl = Math.hypot(nx, ny, nz) || 1;

      pos.push(ca * rTop, hh, sa * rTop);
      norm.push(nx / nl, ny / nl, nz / nl);
      uv.push(t * 2, 0);

      pos.push(ca * rBot, -hh, sa * rBot);
      norm.push(nx / nl, ny / nl, nz / nl);
      uv.push(t * 2, 1);
    }
    for (let i = 0; i < segs; i++) {
      const k = i * 2;
      idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3);
    }

    if (capped && rTop > 0.001) {
      const center = pos.length / 3;
      pos.push(0, hh, 0); norm.push(0, 1, 0); uv.push(0.5, 0.5);
      for (let i = 0; i <= segs; i++) {
        const a = (i / segs) * Math.PI * 2;
        pos.push(Math.cos(a) * rTop, hh, Math.sin(a) * rTop);
        norm.push(0, 1, 0);
        uv.push(0.5 + Math.cos(a) * 0.5, 0.5 + Math.sin(a) * 0.5);
      }
      for (let i = 0; i < segs; i++) {
        idx.push(center, center + 1 + i + 1, center + 1 + i);
      }
    }
    if (capped && rBot > 0.001) {
      const center = pos.length / 3;
      pos.push(0, -hh, 0); norm.push(0, -1, 0); uv.push(0.5, 0.5);
      for (let i = 0; i <= segs; i++) {
        const a = (i / segs) * Math.PI * 2;
        pos.push(Math.cos(a) * rBot, -hh, Math.sin(a) * rBot);
        norm.push(0, -1, 0);
        uv.push(0.5 + Math.cos(a) * 0.5, 0.5 + Math.sin(a) * 0.5);
      }
      for (let i = 0; i < segs; i++) {
        idx.push(center, center + 1 + i, center + 1 + i + 1);
      }
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // UV Sphere (or hemisphere when phiMax < PI)
  MeshBuilder.createSphere = (radius = 0.5, segsW = 20, segsH = 14, invert = false, phiMax = Math.PI) => {
    const pos = [], norm = [], uv = [], idx = [];
    for (let iy = 0; iy <= segsH; iy++) {
      const v = iy / segsH;
      const phi = v * phiMax;
      const sp = Math.sin(phi), cp = Math.cos(phi);
      for (let ix = 0; ix <= segsW; ix++) {
        const u = ix / segsW;
        const theta = u * Math.PI * 2;
        const nx = sp * Math.cos(theta);
        const ny = cp;
        const nz = sp * Math.sin(theta);
        pos.push(nx * radius, ny * radius, nz * radius);
        const s = invert ? -1 : 1;
        norm.push(nx * s, ny * s, nz * s);
        uv.push(u, v);
      }
    }
    const stride = segsW + 1;
    for (let iy = 0; iy < segsH; iy++) {
      for (let ix = 0; ix < segsW; ix++) {
        const a = iy * stride + ix;
        const b = a + 1;
        const c = a + stride;
        const d = c + 1;
        if (invert) {
          idx.push(a, b, c, b, d, c);
        } else {
          idx.push(a, c, b, b, c, d);
        }
      }
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Torus ring (astrolabe rings, gears, valve wheels, lamp halos, reactor coils)
  MeshBuilder.createTorus = (majorR = 0.5, minorR = 0.06, segsU = 32, segsV = 12) => {
    const pos = [], norm = [], uv = [], idx = [];
    for (let iu = 0; iu <= segsU; iu++) {
      const u = (iu / segsU) * Math.PI * 2;
      const cu = Math.cos(u), su = Math.sin(u);
      for (let iv = 0; iv <= segsV; iv++) {
        const v = (iv / segsV) * Math.PI * 2;
        const cv = Math.cos(v), sv = Math.sin(v);
        const r = majorR + minorR * cv;
        pos.push(r * cu, minorR * sv, r * su);
        norm.push(cv * cu, sv, cv * su);
        uv.push((iu / segsU) * 4, iv / segsV);
      }
    }
    const stride = segsV + 1;
    for (let iu = 0; iu < segsU; iu++) {
      for (let iv = 0; iv < segsV; iv++) {
        const a = iu * stride + iv;
        const b = a + stride;
        const c = a + 1;
        const d = b + 1;
        idx.push(a, c, b, c, d, b);
      }
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Turned lathe mesh from 2D profile points [[radius, y], ...] (bottom to top)
  MeshBuilder.createLathe = (profile, segs = 20) => {
    const pos = [], norm = [], uv = [], idx = [];
    const nPts = profile.length;
    // Compute 2D profile normals
    const pNorms = [];
    for (let i = 0; i < nPts; i++) {
      const prev = profile[Math.max(0, i - 1)];
      const next = profile[Math.min(nPts - 1, i + 1)];
      const dr = next[0] - prev[0];
      const dy = next[1] - prev[1];
      let nr = dy, ny = -dr;
      const nl = Math.hypot(nr, ny) || 1;
      pNorms.push([nr / nl, ny / nl]);
    }

    for (let i = 0; i <= segs; i++) {
      const u = i / segs;
      const a = u * Math.PI * 2;
      const ca = Math.cos(a), sa = Math.sin(a);
      for (let j = 0; j < nPts; j++) {
        const r = profile[j][0], y = profile[j][1];
        const nr = pNorms[j][0], ny = pNorms[j][1];
        pos.push(ca * r, y, sa * r);
        norm.push(ca * nr, ny, sa * nr);
        uv.push(u * 2, j / (nPts - 1));
      }
    }
    for (let i = 0; i < segs; i++) {
      for (let j = 0; j < nPts - 1; j++) {
        const a = i * nPts + j;
        const b = (i + 1) * nPts + j;
        const c = a + 1;
        const d = b + 1;
        idx.push(a, c, b, c, d, b);
      }
    }
    return computeTangentsAndBounds(pos, norm, uv, idx);
  };

  // Ornate molded 3D Picture Frame around an inner rect
  MeshBuilder.createFrame = (innerW, innerH, border = 0.08, depth = 0.06) => {
    const topBar = MeshBuilder.createBox(innerW + border * 2, border, depth, 1);
    const sideBar = MeshBuilder.createBox(border, innerH, depth, 1);
    return MeshBuilder.merge([
      { mesh: topBar, offset: [0, (innerH + border) * 0.5, 0] },
      { mesh: topBar, offset: [0, -(innerH + border) * 0.5, 0] },
      { mesh: sideBar, offset: [-(innerW + border) * 0.5, 0, 0] },
      { mesh: sideBar, offset: [(innerW + border) * 0.5, 0, 0] },
    ]);
  };

  // Cogwheel / Brass Gear mesh (for escapement & machinery)
  MeshBuilder.createGear = (radius = 0.25, thickness = 0.04, teeth = 12) => {
    const parts = [
      { mesh: MeshBuilder.createCylinder(radius * 0.85, radius * 0.85, thickness, 24) },
      { mesh: MeshBuilder.createCylinder(radius * 0.22, radius * 0.22, thickness * 1.5, 14) },
    ];
    const toothW = (Math.PI * 2 * radius) / (teeth * 2.3);
    const toothMesh = MeshBuilder.createBox(toothW, thickness * 0.92, radius * 0.28);
    for (let i = 0; i < teeth; i++) {
      const a = (i / teeth) * Math.PI * 2;
      parts.push({
        mesh: toothMesh,
        offset: [Math.sin(a) * radius * 0.9, 0, Math.cos(a) * radius * 0.9],
        rot: [0, a, 0],
      });
    }
    return MeshBuilder.merge(parts);
  };

  global.MeshBuilder = MeshBuilder;
})(typeof window !== 'undefined' ? window : globalThis);
