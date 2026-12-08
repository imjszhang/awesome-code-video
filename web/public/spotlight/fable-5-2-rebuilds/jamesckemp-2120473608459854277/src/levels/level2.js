// ESCAPE 2 — LEVEL 2: THE CRYO-OPTICS LABORATORY (3D Real-Time Raytraced Laser Optics & Cryo Pod)
(function (global) {
  'use strict';

  // Pure 2D XZ Laser Optics Ray-Tracer (used both in real-time 3D rendering and unit tests!)
  const Level2Laser = {
    EMITTER: { x: -3.2, z: 2.6, dx: 0, dz: -1 },
    FILTER:  { x: 1.2, z: 1.8, radius: 0.28 },
    RECEPTOR:{ x: -1.15, z: -4.32, radius: 0.34 },
    BOUNDS:  { minX: -4.35, maxX: 4.35, minZ: -4.35, maxZ: 4.35 },
    MIRROR_POSITIONS: [
      { x: -3.2,  z: -2.2 },  // Pedestal 1
      { x: 3.0,   z: -2.2 },  // Pedestal 2
      { x: 3.0,   z: 1.8  },  // Pedestal 3
      { x: -1.15, z: 1.8  },  // Pedestal 4 (needs Dichroic Mirror mounted!)
    ],

    traceBeam(mirrorSteps, mirror4Mounted, beamY = 1.25) {
      const segments = [];
      let ox = this.EMITTER.x, oz = this.EMITTER.z;
      let dx = this.EMITTER.dx, dz = this.EMITTER.dz;
      let resonant = false;
      let receptorHit = false;
      let receptorResonantHit = false;
      let lastMirrorIdx = -1;

      for (let bounce = 0; bounce < 8; bounce++) {
        // 1. Find wall hit distance
        let bestT = 100;
        if (dx > 1e-5)  bestT = Math.min(bestT, (this.BOUNDS.maxX - ox) / dx);
        if (dx < -1e-5) bestT = Math.min(bestT, (this.BOUNDS.minX - ox) / dx);
        if (dz > 1e-5)  bestT = Math.min(bestT, (this.BOUNDS.maxZ - oz) / dz);
        if (dz < -1e-5) bestT = Math.min(bestT, (this.BOUNDS.minZ - oz) / dz);

        let hitType = 'wall';
        let hitIdx = -1;

        // 2. Test intersection with mirrors (circle radius 0.24)
        for (let i = 0; i < 4; i++) {
          if (i === lastMirrorIdx) continue;
          if (i === 3 && !mirror4Mounted) continue;
          const mp = this.MIRROR_POSITIONS[i];
          const rx = mp.x - ox, rz = mp.z - oz;
          const proj = rx * dx + rz * dz;
          if (proj <= 0.1 || proj >= bestT) continue;
          const perpSq = (rx * rx + rz * rz) - proj * proj;
          if (perpSq < 0.24 * 0.24) {
            bestT = proj;
            hitType = 'mirror';
            hitIdx = i;
          }
        }

        // 3. Test intersection with Photovoltaic Receptor
        {
          const rp = this.RECEPTOR;
          const rx = rp.x - ox, rz = rp.z - oz;
          const proj = rx * dx + rz * dz;
          if (proj > 0.1 && proj <= bestT + 0.05) {
            const perpSq = (rx * rx + rz * rz) - proj * proj;
            if (perpSq < rp.radius * rp.radius) {
              bestT = proj;
              hitType = 'receptor';
            }
          }
        }

        // 4. Check if segment passes through Cyan Optical Filter Lens!
        let filterT = -1;
        if (!resonant) {
          const fp = this.FILTER;
          const rx = fp.x - ox, rz = fp.z - oz;
          const proj = rx * dx + rz * dz;
          if (proj > 0.05 && proj < bestT - 0.05) {
            const perpSq = (rx * rx + rz * rz) - proj * proj;
            if (perpSq < fp.radius * fp.radius) {
              filterT = proj;
            }
          }
        }

        const endX = ox + dx * bestT;
        const endZ = oz + dz * bestT;
        const colRuby = [1.0, 0.14, 0.12, 0.96];
        const colRes  = [0.96, 0.26, 1.0, 0.98];

        if (filterT > 0) {
          const fx = ox + dx * filterT;
          const fz = oz + dz * filterT;
          segments.push({
            start: [ox, beamY, oz],
            end: [fx, beamY, fz],
            color: colRuby,
            radius: 0.042,
            spark: true,
            sparkSize: 0.18,
          });
          resonant = true;
          segments.push({
            start: [fx, beamY, fz],
            end: [endX, beamY, endZ],
            color: colRes,
            radius: 0.052,
            spark: true,
            sparkSize: 0.16,
          });
        } else {
          segments.push({
            start: [ox, beamY, oz],
            end: [endX, beamY, endZ],
            color: resonant ? colRes : colRuby,
            radius: resonant ? 0.052 : 0.042,
            spark: true,
            sparkSize: hitType === 'receptor' ? 0.28 : 0.15,
          });
        }

        if (hitType === 'receptor') {
          receptorHit = true;
          receptorResonantHit = resonant;
          break;
        }
        if (hitType !== 'mirror') break;

        // Reflect ray off double-sided mirror normal
        const theta = (mirrorSteps[hitIdx] % 8) * (Math.PI / 4);
        const nx = Math.sin(theta);
        const nz = Math.cos(theta);
        const dot = dx * nx + dz * nz;
        if (Math.abs(dot) < 0.08) {
          // Grazing edge — beam absorbed
          break;
        }
        const rdx = dx - 2 * dot * nx;
        const rdz = dz - 2 * dot * nz;
        const rLen = Math.hypot(rdx, rdz) || 1;
        dx = rdx / rLen;
        dz = rdz / rLen;
        ox = this.MIRROR_POSITIONS[hitIdx].x;
        oz = this.MIRROR_POSITIONS[hitIdx].z;
        lastMirrorIdx = hitIdx;
      }

      return { segments, resonant, receptorHit, receptorResonantHit };
    },
  };

  function buildLevel2(app) {
    const M = MeshBuilder;
    const objects = [];
    const colliders = [];

    const addObj = (cfg) => {
      const obj = Object.assign({
        pos: [0, 0, 0],
        rot: [0, 0, 0],
        scale: [1, 1, 1],
        material: 'brushedSteel',
        castShadow: true,
        receiveShadow: true,
      }, cfg);
      objects.push(obj);
      return obj;
    };
    const addBoxCollider = (cx, cz, w, d) => {
      colliders.push({ minX: cx - w / 2, maxX: cx + w / 2, minZ: cz - d / 2, maxZ: cz + d / 2 });
    };

    // --- LABORATORY SHELL (9.0m x 3.8m x 9.0m) ---
    const W = 9.0, H = 3.8, D = 9.0;
    addObj({ mesh: M.createBox(W, 0.2, D, 0.65), pos: [0, -0.1, 0], material: 'labTileFloor', castShadow: false });
    addObj({ mesh: M.createBox(W, 0.2, D, 0.4), pos: [0, H + 0.1, 0], material: 'labWallPanel', castShadow: false });

    // Walls
    addObj({ mesh: M.createBox(W, H, 0.2, 0.45), pos: [0, H / 2, D / 2], material: 'labWallPanel', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.2, 0.45), pos: [-W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'labWallPanel', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.2, 0.45), pos: [W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'labWallPanel', castShadow: false });
    // North Wall split around Hydraulic Blast Door (center X=0.35, width=1.6m)
    const doorCX = 0.55;
    addObj({ mesh: M.createBox(4.5 + doorCX - 0.85, H, 0.24, 0.45), pos: [(-4.5 + (doorCX - 0.85)) / 2, H / 2, -D / 2], material: 'labWallPanel', castShadow: false });
    addObj({ mesh: M.createBox(4.5 - (doorCX + 0.85), H, 0.24, 0.45), pos: [(4.5 + (doorCX + 0.85)) / 2, H / 2, -D / 2], material: 'labWallPanel', castShadow: false });
    addObj({ mesh: M.createBox(1.8, H - 2.45, 0.24, 0.45), pos: [doorCX, 2.45 + (H - 2.45) / 2, -D / 2], material: 'labWallPanel', castShadow: false });
    // Hazard stripe trim along lower wall
    addObj({ mesh: M.createBox(W - 0.2, 0.16, 0.04, 1.5), pos: [0, 0.1, D / 2 - 0.11], material: 'hazardStripe', castShadow: false });

    // Overhead Fluorescent Light Fixtures
    const fluoBars = [];
    for (const fz of [-2.0, 1.6]) {
      addObj({ mesh: M.createBox(3.4, 0.08, 0.24), pos: [0, H - 0.06, fz], material: 'brushedSteel', castShadow: false });
      fluoBars.push(addObj({ mesh: M.createBox(3.2, 0.04, 0.14), pos: [0, H - 0.11, fz], material: 'coolGlow', castShadow: false }));
    }

    // --- WEST STAINLESS LAB BENCH (CRT Terminal, Sample Vials, 6V Fuse Drawer) ---
    const bX = -3.95, bZ = -0.1;
    addObj({ mesh: M.createBox(0.92, 0.08, 3.3, 0.7), pos: [bX, 0.86, bZ], material: 'labBenchTop' });
    addObj({ mesh: M.createBox(0.86, 0.82, 3.15, 0.7), pos: [bX, 0.41, bZ], material: 'brushedSteel' });
    addBoxCollider(bX, bZ, 0.96, 3.35);

    // Pull-Out Bench Drawer containing 6V Ceramic Fuse!
    const drawerObj = addObj({
      mesh: M.createBox(0.10, 0.24, 0.72),
      pos: [bX + 0.44, 0.62, bZ + 0.95],
      material: 'rivetedSteel',
      interactId: 'bench_drawer',
      label: 'Stainless Lab Bench Drawer',
      actionHint: 'Open Drawer',
      glint: true,
    });
    addObj({ mesh: M.createBox(0.05, 0.04, 0.26), pos: [0.06, 0, 0], parent: drawerObj, material: 'brass' });

    // VANCE-OS 1968 CRT Terminal on Bench
    addObj({
      mesh: M.createBox(0.48, 0.46, 0.52),
      pos: [bX - 0.05, 1.13, bZ - 0.85],
      material: 'darkIron',
      interactId: 'crt_terminal',
      label: 'VANCE-OS 1968 Mainframe CRT',
      actionHint: 'Access Terminal',
    });
    const crtFace = addObj({
      mesh: M.createPlane(0.42, 0.34),
      pos: [bX + 0.20, 1.15, bZ - 0.85],
      rot: [0, Math.PI / 2, 0],
      material: 'crtScreen',
      interactId: 'crt_terminal',
      label: 'VANCE-OS 1968 Mainframe CRT',
      actionHint: 'Access Terminal',
      castShadow: false,
    });

    // Glowing Sample Vial Rack on Bench (Yellow #4, Blue #2, Red #9, Green #7)
    addObj({
      mesh: M.createBox(0.24, 0.06, 0.82),
      pos: [bX + 0.08, 0.93, bZ + 0.22],
      material: 'darkIron',
      interactId: 'sample_vials',
      label: 'Fluorescent Sample Vial Rack',
      actionHint: 'Inspect Vials & Wavelengths',
    });
    const vialMats = ['yellowVial', 'blueVial', 'redVial', 'greenVial'];
    vialMats.forEach((vm, idx) => {
      addObj({
        mesh: M.createCylinder(0.042, 0.042, 0.22, 14),
        pos: [bX + 0.08, 1.05, bZ - 0.08 + idx * 0.20],
        material: vm,
        interactId: 'sample_vials',
        label: 'Fluorescent Sample Vial Rack',
        actionHint: 'Inspect Vials',
        castShadow: false,
      });
    });

    // --- SOUTH WALL: OPTICAL PROTOCOL WHITEBOARD (With Live UV Clue!) ---
    addObj({
      mesh: M.createFrame(2.2, 1.35, 0.06, 0.05),
      pos: [0.4, 1.75, D / 2 - 0.14],
      rot: [0, Math.PI, 0],
      material: 'brushedSteel',
      castShadow: false,
    });
    addObj({
      mesh: M.createPlane(2.2, 1.35),
      pos: [0.4, 1.75, D / 2 - 0.16],
      rot: [0, Math.PI, 0],
      material: 'labWhiteboard',
      interactId: 'lab_whiteboard',
      label: 'Cryo-Optics Protocol Whiteboard',
      actionHint: 'Read Whiteboard (Try UV Light!)',
      castShadow: false,
    });

    // --- EAST WALL: HIGH-VOLTAGE JUNCTION BOX, CRYO POD & FUME HOOD ---
    // High-Voltage Junction Box
    addObj({
      mesh: M.createBox(0.22, 0.95, 0.85),
      pos: [W / 2 - 0.18, 1.55, -2.95],
      material: 'rivetedSteel',
      interactId: 'junction_box',
      label: 'High-Voltage Circuit Junction Box',
      actionHint: 'Balance Power Rails',
      glint: true,
    });
    const jLed = addObj({
      mesh: M.createSphere(0.06, 10, 8),
      pos: [W / 2 - 0.30, 1.92, -2.95],
      material: 'redGlow',
      castShadow: false,
    });

    // Cryogenic Containment Pod (holds Dichroic Mirror Assembly!)
    const cryoX = W / 2 - 0.62, cryoZ = -0.35;
    addObj({ mesh: M.createCylinder(0.56, 0.62, 0.32, 22), pos: [cryoX, 0.16, cryoZ], material: 'rivetedSteel' });
    addObj({ mesh: M.createCylinder(0.56, 0.56, 0.28, 22), pos: [cryoX, 2.38, cryoZ], material: 'rivetedSteel' });
    const cryoShield = addObj({
      mesh: M.createCylinder(0.46, 0.46, 1.92, 22),
      pos: [cryoX, 1.28, cryoZ],
      material: 'cryoFrost',
      interactId: 'cryo_pod',
      label: 'Cryogenic Containment Pod (-196°C)',
      actionHint: 'Inspect Cryo Pod',
      castShadow: false,
    });
    const cryoMirrorObj = addObj({
      mesh: M.createBox(0.32, 0.36, 0.08),
      pos: [cryoX, 1.25, cryoZ],
      rot: [0, -0.5, 0],
      material: 'mirrorGlass',
      interactId: 'cryo_pod',
      label: 'Dichroic Mirror Assembly (Inside Pod)',
      actionHint: 'Collect Dichroic Mirror',
      glint: true,
    });
    addBoxCollider(cryoX, cryoZ, 1.25, 1.25);

    // Chemical Fume Hood (South-East — sliding glass sash hides 8V High-Load Fuse!)
    const hoodX = W / 2 - 0.62, hoodZ = 3.15;
    addObj({ mesh: M.createBox(1.05, 0.92, 1.55), pos: [hoodX, 0.46, hoodZ], material: 'brushedSteel' });
    addObj({ mesh: M.createBox(1.05, 0.45, 1.55), pos: [hoodX, 2.35, hoodZ], material: 'brushedSteel' });
    addObj({ mesh: M.createBox(0.14, 1.35, 1.55), pos: [hoodX + 0.45, 1.55, hoodZ], material: 'labBenchTop' });
    const hoodSash = addObj({
      mesh: M.createBox(0.05, 1.15, 1.42),
      pos: [hoodX - 0.46, 1.48, hoodZ],
      material: 'cryoFrost',
      interactId: 'fume_hood',
      label: 'Chemical Fume Hood Sash',
      actionHint: 'Slide Glass Sash Up',
      castShadow: false,
      glint: true,
    });
    const fuse8Obj = addObj({
      mesh: M.createCylinder(0.06, 0.06, 0.24, 14),
      pos: [hoodX, 1.06, hoodZ],
      rot: [0, 0, Math.PI / 2],
      material: 'goldGlow',
      interactId: 'fume_hood_fuse',
      label: '8V High-Load Fuse Cartridge',
      actionHint: 'Collect 8V Fuse',
      hitPad: 0.14,
      glint: true,
    });
    addBoxCollider(hoodX, hoodZ, 1.15, 1.62);

    // --- REAL-TIME 3D LASER OPTICS SYSTEM ---
    const beamY = 1.25;
    // Ruby Laser Emitter Pedestal
    const em = Level2Laser.EMITTER;
    addObj({ mesh: M.createCylinder(0.20, 0.26, 1.15, 16), pos: [em.x, 0.575, em.z], material: 'rivetedSteel' });
    addObj({ mesh: M.createCylinder(0.12, 0.14, 0.44, 14), pos: [em.x, beamY, em.z], rot: [Math.PI / 2, 0, 0], material: 'darkIron' });
    const emitterLens = addObj({ mesh: M.createSphere(0.08, 12, 10), pos: [em.x, beamY, em.z - 0.22], material: 'redGlow', castShadow: false });
    addBoxCollider(em.x, em.z, 0.56, 0.56);

    // Fixed Cyan Optical Resonance Filter Frame at (+1.2, 1.25, +1.8)
    const flt = Level2Laser.FILTER;
    addObj({ mesh: M.createCylinder(0.14, 0.18, 0.96, 14), pos: [flt.x, 0.48, flt.z], material: 'brushedSteel' });
    addObj({ mesh: M.createFrame(0.46, 0.46, 0.06, 0.06), pos: [flt.x, beamY, flt.z], rot: [0, Math.PI / 2, 0], material: 'brass' });
    addObj({
      mesh: M.createBox(0.04, 0.42, 0.42),
      pos: [flt.x, beamY, flt.z],
      material: 'cyanFilter',
      interactId: 'cyan_filter',
      label: 'Cyan Optical Resonance Filter Lens',
      actionHint: 'Inspect Filter',
      castShadow: false,
    });
    addBoxCollider(flt.x, flt.z, 0.42, 0.52);

    // 4 Rotatable Brass Mirror Pedestals
    const mirrorHeads = [];
    const mirrorSteps = app.state.flags.l2_mirrors ? app.state.flags.l2_mirrors.slice() : [0, 1, 2, 0];
    Level2Laser.MIRROR_POSITIONS.forEach((mp, idx) => {
      addObj({
        mesh: M.createCylinder(0.16, 0.22, 1.02, 16),
        pos: [mp.x, 0.51, mp.z],
        material: 'antiqueBronze',
        interactId: `mirror_${idx}`,
        label: idx === 3 ? 'Mirror Pedestal #4 (Mount / Rotate)' : `Optical Mirror Pedestal #${idx + 1}`,
        actionHint: 'Rotate Mirror 45°',
      });
      const head = addObj({
        mesh: M.createBox(0.56, 0.46, 0.055),
        pos: [mp.x, beamY, mp.z],
        rot: [0, mirrorSteps[idx] * (Math.PI / 4), 0],
        material: 'mirrorGlass',
        interactId: `mirror_${idx}`,
        label: `Optical Mirror Pedestal #${idx + 1}`,
        actionHint: 'Rotate Mirror 45°',
        hitPad: 0.08,
      });
      // Brass frame around mirror
      addObj({
        mesh: M.createFrame(0.56, 0.46, 0.045, 0.07),
        pos: [0, 0, 0],
        parent: head,
        material: 'brass',
        interactId: `mirror_${idx}`,
        label: `Optical Mirror Pedestal #${idx + 1}`,
        actionHint: 'Rotate Mirror 45°',
      });
      mirrorHeads.push(head);
      addBoxCollider(mp.x, mp.z, 0.50, 0.50);
    });

    // Photovoltaic Receptor beside Blast Door
    const rec = Level2Laser.RECEPTOR;
    addObj({
      mesh: M.createCylinder(0.24, 0.24, 0.14, 20),
      pos: [rec.x, beamY, rec.z],
      rot: [Math.PI / 2, 0, 0],
      material: 'darkIron',
      interactId: 'receptor_node',
      label: 'Photovoltaic Resonance Receptor',
      actionHint: 'Inspect Receptor',
    });
    const receptorCore = addObj({
      mesh: M.createSphere(0.14, 14, 12),
      pos: [rec.x, beamY, rec.z + 0.07],
      material: 'redGlow',
      castShadow: false,
    });

    // --- NORTH HYDRAULIC BLAST DOOR (Two Heavy Sliding Steel Leaves) ---
    addObj({ mesh: M.createFrame(1.66, 2.46, 0.12, 0.24), pos: [doorCX, 1.24, -D / 2 + 0.05], material: 'rivetedSteel', castShadow: false });
    addObj({
      mesh: M.createPlane(1.62, 2.42),
      pos: [doorCX, 1.22, -D / 2 - 0.16],
      material: 'goldGlow',
      emissiveStrength: 1.4,
      interactId: 'level2_exit_portal',
      label: 'Ascend to Level 3 — Celestial Observatory Vault',
      actionHint: 'Enter Observatory Vault',
      castShadow: false,
    });
    const doorLeft = addObj({
      mesh: M.createBox(0.82, 2.42, 0.14, 0.8),
      pos: [doorCX - 0.41, 1.22, -D / 2 + 0.04],
      material: 'rivetedSteel',
      interactId: 'blast_door',
      label: 'Hydraulic Blast Door',
      actionHint: 'Check Door Status',
    });
    const doorRight = addObj({
      mesh: M.createBox(0.82, 2.42, 0.14, 0.8),
      pos: [doorCX + 0.41, 1.22, -D / 2 + 0.04],
      material: 'rivetedSteel',
      interactId: 'blast_door',
      label: 'Hydraulic Blast Door',
      actionHint: 'Check Door Status',
    });

    // --- LIGHTING & DUST PARTICLES ---
    const lights = [
      // 0: Primary shadow-casting cold ceiling fluorescent
      { pos: [0, 3.45, 0], color: [0.76, 0.92, 1.0], intensity: 3.4, radius: 13.0 },
      // 1: Cryo Pod icy cyan rim light
      { pos: [cryoX - 0.7, 1.35, cryoZ], color: [0.18, 0.85, 1.0], intensity: 3.0, radius: 7.0 },
      // 2: CRT Terminal phosphor green glow
      { pos: [bX + 0.65, 1.3, bZ - 0.85], color: [0.22, 1.0, 0.48], intensity: 0.4, radius: 4.5 },
      // 3: Cyan Filter optical glow
      { pos: [flt.x, 1.5, flt.z], color: [0.2, 0.92, 1.0], intensity: 1.6, radius: 4.0 },
      // 4: Laser impact / Receptor status glow
      { pos: [rec.x, 1.45, rec.z + 0.4], color: [1.0, 0.25, 0.25], intensity: 1.2, radius: 5.0 },
    ];

    const particles = [];
    for (let i = 0; i < 45; i++) {
      particles.push({
        base: [(Math.random() - 0.5) * 7.6, 0.35 + Math.random() * 2.9, (Math.random() - 0.5) * 7.6],
        pos: [0, 0, 0],
        phase: Math.random() * Math.PI * 2,
        speed: 0.3 + Math.random() * 0.4,
        size: 0.02 + Math.random() * 0.02,
        color: [0.65, 0.92, 1.0, 0.18],
      });
    }

    const anim = {
      mirrorAngles: mirrorSteps.map((s) => s * (Math.PI / 4)),
      cryoY: 1.28,
      sashY: 1.48,
      drawerX: bX + 0.44,
      doorOpen: 0,
    };

    const scene = {
      levelNum: 2,
      title: 'Chapter II — The Cryo-Optics Laboratory',
      subtitle: 'Restore bus power, thaw the Cryo Pod, and route the resonant laser into the Blast Receptor.',
      objects,
      lights,
      particles,
      beams: [],
      shadowLight: { pos: [0, 3.6, 0.2], target: [0, 0, -0.3], fov: 122 },
      ambientSky: [0.11, 0.16, 0.20],
      ambientGround: [0.05, 0.07, 0.09],
      fogColor: [0.024, 0.036, 0.048],
      fogDensity: 0.036,
      exposure: 1.18,
      bloomStrength: 0.52,
      spawn: {
        pos: [-1.7, 1.62, 3.35],
        yaw: -0.1,
        pitch: -0.04,
        colliders,
        roomBounds: { minX: -W / 2 + 0.25, maxX: W / 2 - 0.25, minZ: -D / 2 + 0.25, maxZ: D / 2 - 0.25 },
      },

      recomputeLaser() {
        const f = app.state.flags;
        if (!f.l2_power_solved) {
          this.beams = [];
          return;
        }
        const res = Level2Laser.traceBeam(mirrorSteps, !!f.l2_mirror4_mounted, beamY);
        this.beams = res.segments;

        if (res.receptorResonantHit) {
          receptorCore.material = 'greenGlow';
          lights[4].color = [0.25, 1.0, 0.55];
          lights[4].intensity = 3.2;
          if (!f.l2_laser_solved) {
            app.state.setFlag('l2_laser_solved', true);
            app.sound.playDoorOpen();
            app.updateHUD();
            PuzzleUI.toast('RESONANT BEAM LOCKED! Hydraulic Blast Door unsealing!', 'success', 5000);
          }
        } else if (res.receptorHit) {
          receptorCore.material = 'redGlow';
          lights[4].color = [1.0, 0.35, 0.2];
          lights[4].intensity = 2.4;
          PuzzleUI.toast('Ruby beam hit the Receptor, but it needs the CYAN FILTER conversion first!', 'warn', 4200);
        } else {
          receptorCore.material = 'redGlow';
          lights[4].color = [1.0, 0.25, 0.25];
          lights[4].intensity = 1.0;
        }
      },

      syncVisuals() {
        const f = app.state.flags;
        const powered = !!f.l2_power_solved;
        jLed.material = powered ? 'greenGlow' : 'redGlow';
        lights[0].intensity = powered ? 5.2 : 2.3;
        lights[2].intensity = powered ? 2.4 : 0.25;
        crtFace.emissiveStrength = powered ? 1.85 : 0.08;
        emitterLens.emissiveStrength = powered ? 3.5 : 0.4;
        mirrorHeads[3].hidden = !f.l2_mirror4_mounted;
        cryoMirrorObj.hidden = !!f.l2_mirror4_taken;
        fuse8Obj.hidden = !!f.l2_fuse8_taken;
        this.recomputeLaser();
      },

      update(dt, time) {
        const f = app.state.flags;
        // Subtle fluorescent hum flicker before power stabilized
        if (!f.l2_power_solved) {
          const flk = Math.sin(time * 28) > 0.92 ? 0.55 : 1.0;
          fluoBars[1].emissiveStrength = 1.6 * flk;
        } else {
          fluoBars[1].emissiveStrength = 2.8;
        }

        // Smooth mirror head rotations
        for (let i = 0; i < 4; i++) {
          const targetA = mirrorSteps[i] * (Math.PI / 4);
          anim.mirrorAngles[i] = Math3D.damp(anim.mirrorAngles[i], targetA, 9.0, dt);
          mirrorHeads[i].rot[1] = anim.mirrorAngles[i];
        }

        // Cryo shield drops down once thawed!
        anim.cryoY = Math3D.damp(anim.cryoY, f.l2_cryo_solved ? 0.25 : 1.28, 4.5, dt);
        cryoShield.pos[1] = anim.cryoY;
        cryoShield.scale[1] = f.l2_cryo_solved ? 0.15 : 1.0;

        // Fume hood sash slides up
        anim.sashY = Math3D.damp(anim.sashY, f.l2_hood_open ? 2.12 : 1.48, 6.5, dt);
        hoodSash.pos[1] = anim.sashY;

        // Drawer slides out
        anim.drawerX = Math3D.damp(anim.drawerX, f.l2_drawer_open ? bX + 0.72 : bX + 0.44, 7.0, dt);
        drawerObj.pos[0] = anim.drawerX;

        // Blast door heavy hydraulic split
        anim.doorOpen = Math3D.damp(anim.doorOpen, f.l2_laser_solved ? 0.86 : 0.0, 3.2, dt);
        doorLeft.pos[0] = doorCX - 0.41 - anim.doorOpen;
        doorRight.pos[0] = doorCX + 0.41 + anim.doorOpen;

        for (const p of particles) {
          p.pos[0] = p.base[0] + Math.sin(time * p.speed + p.phase) * 0.15;
          p.pos[1] = p.base[1] + Math.cos(time * p.speed * 0.8 + p.phase) * 0.10;
          p.pos[2] = p.base[2] + Math.sin(time * p.speed * 0.6 + p.phase) * 0.15;
        }
      },

      interact(obj) {
        const id = obj.interactId;
        const f = app.state.flags;

        if (id === 'bench_drawer') {
          if (!f.l2_drawer_open) {
            app.state.setFlag('l2_drawer_open', true);
            app.state.addItem('fuse_drawer');
            app.sound.playPickup();
            app.updateHUD();
            PuzzleUI.toast('Opened bench drawer — Obtained 6V Ceramic Fuse!', 'success');
          } else {
            PuzzleUI.toast('The stainless bench drawer is empty.', 'info');
          }
        } else if (id === 'fume_hood') {
          const next = !f.l2_hood_open;
          app.state.setFlag('l2_hood_open', next);
          app.sound.playSteamHiss();
          if (next && !f.l2_fuse8_taken) {
            PuzzleUI.toast('Fume hood glass sash slides up! Look inside for an 8V High-Load Fuse!', 'info');
          }
        } else if (id === 'fume_hood_fuse') {
          if (!f.l2_hood_open) {
            app.sound.playError();
            PuzzleUI.toast('Slide the glass Fume Hood sash up first!', 'warn');
            return;
          }
          if (!f.l2_fuse8_taken) {
            app.state.setFlag('l2_fuse8_taken', true);
            app.state.addItem('fuse_hood');
            app.sound.playPickup();
            this.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Collected 8V High-Load Fuse Cartridge!', 'success');
          }
        } else if (id === 'junction_box') {
          app.sound.playClick(1.0);
          Level2Puzzles.openJunctionBox(app, this);
        } else if (id === 'sample_vials') {
          app.sound.playClick(1.1);
          Level2Puzzles.openVials(app);
        } else if (id === 'lab_whiteboard') {
          app.sound.playClick(0.95);
          app.state.addClue('l2_whiteboard', 'Cryo-Optics Protocol', 'Power: TERM=12V, LASER=18V, CRYO=10V (Max 2 rails per bus). Cryo Override: order vials shortest → longest wavelength. Route Ruby laser through Cyan Filter into Receptor.');
          app.updateHUD();
          PuzzleUI.open({
            title: 'Cryo-Optics Lab Whiteboard',
            subtitle: 'Dr. Vance\'s technical specifications',
            allowUV: true,
            bodyHTML: `
              <div class="plaque-view">
                <p class="engraved-quote">1. Junction Rails: <strong>TERM 12V</strong> | <strong>LASER 18V</strong> | <strong>CRYO 10V</strong><br>
                2. Cryo Passkey: Order sample vials by wavelength (450nm Blue → 530nm Green → 590nm Yellow → 650nm Red).<br>
                3. Route Ruby Laser through the <strong>Cyan Optical Filter</strong> into the Blast Door Receptor.</p>
                <div class="uv-hidden-box">
                  <div class="uv-visible-note">Dry-erase board — toggle UV 365nm to inspect invisible lab margin notes</div>
                  <div class="uv-secret-reveal">
                    <div class="uv-label">365nm UV LAB MARGIN NOTE</div>
                    <div class="uv-big-symbols">2 — 7 — 4 — 9</div>
                    <div class="uv-sub">B (450nm) → G (530nm) → Y (590nm) → R (650nm)</div>
                  </div>
                </div>
              </div>
            `,
          });
        } else if (id === 'crt_terminal') {
          app.sound.playClick(1.15);
          Level2Puzzles.openTerminal(app, this);
        } else if (id === 'cryo_pod') {
          if (!f.l2_cryo_solved) {
            app.sound.playError();
            PuzzleUI.toast('Frozen solid at −196°C! Use the VANCE-OS CRT Terminal to run thermal override.', 'warn');
          } else if (!f.l2_mirror4_taken) {
            app.state.setFlag('l2_mirror4_taken', true);
            app.state.addItem('mirror_prism');
            app.sound.playPickup();
            this.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Retrieved Dichroic Mirror Assembly! Mount it onto empty Pedestal #4!', 'success', 4500);
          } else {
            PuzzleUI.toast('The thawed Cryo Pod is empty.', 'info');
          }
        } else if (id.startsWith('mirror_')) {
          const idx = Number(id.split('_')[1]);
          if (idx === 3 && !f.l2_mirror4_mounted) {
            if (app.state.hasItem('mirror_prism')) {
              app.state.removeItem('mirror_prism');
              app.state.setFlag('l2_mirror4_mounted', true);
              app.sound.playGearTurn();
              this.syncVisuals();
              app.updateHUD();
              PuzzleUI.toast('Mounted Dichroic Mirror onto Pedestal #4! Click pedestals to rotate 45°.', 'success');
            } else {
              app.sound.playError();
              PuzzleUI.toast('Pedestal #4 is missing its Dichroic Mirror (thaw the Cryo Containment Pod).', 'warn');
            }
            return;
          }
          mirrorSteps[idx] = (mirrorSteps[idx] + 1) % 8;
          app.state.flags.l2_mirrors = mirrorSteps.slice();
          app.sound.playGearTurn();
          this.recomputeLaser();
        } else if (id === 'cyan_filter') {
          PuzzleUI.toast('Cyan Optical Filter: Shifts a Ruby Laser beam into a Violet-Magenta Resonance Beam!', 'info');
        } else if (id === 'receptor_node') {
          PuzzleUI.toast(f.l2_laser_solved ? 'Photovoltaic Receptor charged & locked!' : 'Strike this receptor with a Violet-Magenta Resonance Beam (after passing through the Cyan Filter).', 'info');
        } else if (id === 'blast_door' || id === 'level2_exit_portal') {
          if (f.l2_laser_solved) {
            app.transitionToLevel(3);
          } else {
            app.sound.playError();
            PuzzleUI.toast('Hydraulic Blast Door sealed. Align the Resonant Laser Beam into the Receptor beside the door!', 'warn');
          }
        }
      },
    };

    scene.syncVisuals();
    return scene;
  }

  global.Level2Laser = Level2Laser;
  global.buildLevel2 = buildLevel2;
})(typeof window !== 'undefined' ? window : globalThis);
