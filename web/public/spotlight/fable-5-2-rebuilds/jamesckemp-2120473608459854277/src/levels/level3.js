// ESCAPE 2 — LEVEL 3: THE CELESTIAL OBSERVATORY VAULT (3D Star Dome, Spinning Brass Orrery & Vault)
(function (global) {
  'use strict';

  function buildLevel3(app) {
    const M = MeshBuilder;
    const objects = [];
    const colliders = [];

    const addObj = (cfg) => {
      const obj = Object.assign({
        pos: [0, 0, 0],
        rot: [0, 0, 0],
        scale: [1, 1, 1],
        material: 'stoneWall',
        castShadow: true,
        receiveShadow: true,
      }, cfg);
      objects.push(obj);
      return obj;
    };
    const addBoxCollider = (cx, cz, w, d) => {
      colliders.push({ minX: cx - w / 2, maxX: cx + w / 2, minZ: cz - d / 2, maxZ: cz + d / 2 });
    };

    // --- GRAND OBSERVATORY HALL (9.4m x 4.4m x 9.4m + Starry Dome Overhead) ---
    const W = 9.4, H = 4.2, D = 9.4;
    addObj({ mesh: M.createBox(W, 0.2, D, 0.45), pos: [0, -0.1, 0], material: 'marbleFloor', castShadow: false });
    // Overhead Midnight Celestial Star Dome (inverted upper hemisphere!)
    addObj({
      mesh: M.createSphere(6.8, 28, 16, true, Math.PI * 0.56),
      pos: [0, 2.35, 0],
      material: 'starDome',
      castShadow: false,
      receiveShadow: false,
    });
    // Brass Dome Equatorial Rim
    addObj({ mesh: M.createTorus(4.65, 0.12, 36, 10), pos: [0, 3.85, 0], material: 'brass', castShadow: false });

    // Stone Walls with Classical Marble Pillars
    addObj({ mesh: M.createBox(W, H, 0.24, 0.4), pos: [0, H / 2, D / 2], material: 'stoneWall', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.24, 0.4), pos: [-W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'stoneWall', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.24, 0.4), pos: [W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'stoneWall', castShadow: false });
    // North Wall around Gilded Vault Archway
    addObj({ mesh: M.createBox(3.8, H, 0.26, 0.4), pos: [-2.8, H / 2, -D / 2], material: 'stoneWall', castShadow: false });
    addObj({ mesh: M.createBox(3.8, H, 0.26, 0.4), pos: [2.8, H / 2, -D / 2], material: 'stoneWall', castShadow: false });
    addObj({ mesh: M.createBox(1.9, H - 2.6, 0.26, 0.4), pos: [0, 2.6 + (H - 2.6) / 2, -D / 2], material: 'stoneWall', castShadow: false });

    // 4 Corner Fluted Marble Pillars + Brass Candle Sconces
    for (const px of [-3.9, 3.9]) {
      for (const pz of [-3.9, 3.9]) {
        addObj({ mesh: M.createCylinder(0.28, 0.32, H, 18), pos: [px, H / 2, pz], material: 'whiteMarble' });
        addObj({ mesh: M.createBox(0.76, 0.22, 0.76), pos: [px, 0.11, pz], material: 'brass' });
        addObj({ mesh: M.createSphere(0.09, 10, 8), pos: [px * 0.88, 2.3, pz * 0.88], material: 'warmGlow', castShadow: false });
        addBoxCollider(px, pz, 0.75, 0.75);
      }
    }

    // --- GRAND CENTRAL 3D BRASS ORRERY / ASTROLABE ---
    addObj({
      mesh: M.createCylinder(0.85, 1.05, 0.72, 24),
      pos: [0, 0.36, 0],
      material: 'whiteMarble',
      interactId: 'central_orrery',
      label: 'Grand Meridian Celestial Orrery',
      actionHint: 'Align Celestial Rings',
    });
    addObj({ mesh: M.createCylinder(0.14, 0.22, 0.85, 16), pos: [0, 1.08, 0], material: 'antiqueBronze' });
    const orreryCore = addObj({
      mesh: M.createSphere(0.20, 18, 14),
      pos: [0, 1.62, 0],
      material: 'antiqueBronze',
      interactId: 'central_orrery',
      label: 'Grand Meridian Celestial Orrery',
      actionHint: 'Align Celestial Rings',
      glint: true,
    });
    const orrRingInner = addObj({
      mesh: M.createTorus(0.46, 0.032, 32, 10),
      pos: [0, 1.62, 0],
      rot: [0.18, 0, 0],
      material: 'brass',
      interactId: 'central_orrery',
      label: 'Grand Meridian Celestial Orrery',
      actionHint: 'Align Celestial Rings',
    });
    addObj({ mesh: M.createSphere(0.065, 12, 10), pos: [0, 0, -0.46], parent: orrRingInner, material: 'goldGlow', castShadow: false });

    const orrRingMid = addObj({
      mesh: M.createTorus(0.74, 0.036, 36, 10),
      pos: [0, 1.62, 0],
      rot: [-0.14, 0, 0.1],
      material: 'brushedSteel',
      interactId: 'central_orrery',
      label: 'Grand Meridian Celestial Orrery',
      actionHint: 'Align Celestial Rings',
    });
    addObj({ mesh: M.createSphere(0.075, 12, 10), pos: [0, 0, -0.74], parent: orrRingMid, material: 'coolGlow', castShadow: false });

    const orrRingOuter = addObj({
      mesh: M.createTorus(1.04, 0.04, 40, 10),
      pos: [0, 1.62, 0],
      rot: [0.12, 0, -0.1],
      material: 'brass',
      interactId: 'central_orrery',
      label: 'Grand Meridian Celestial Orrery',
      actionHint: 'Align Celestial Rings',
    });
    addObj({ mesh: M.createSphere(0.085, 12, 10), pos: [0, 0, -1.04], parent: orrRingOuter, material: 'cyanFilter', castShadow: false });
    addBoxCollider(0, 0, 1.85, 1.85);

    // --- SOUTH-WEST: BRASS REFRACTOR TELESCOPE ON TRIPOD ---
    const telX = -2.6, telZ = 2.55;
    addObj({ mesh: M.createCylinder(0.08, 0.34, 1.22, 14), pos: [telX, 0.61, telZ], material: 'antiqueBronze' });
    const telBarrel = M.createLathe([[0.055, 0], [0.065, 0.4], [0.09, 1.15], [0.115, 1.55], [0.10, 1.60]], 18);
    addObj({
      mesh: telBarrel,
      pos: [telX, 1.28, telZ],
      rot: [-0.72, 0.65, 0],
      material: 'brass',
      interactId: 'brass_telescope',
      label: 'Meridian Brass Refractor Telescope',
      actionHint: 'Peer Through Eyepiece',
      glint: true,
    });
    addBoxCollider(telX, telZ, 0.95, 0.95);

    // --- EAST ALCOVE: FIVE CELESTIAL ORGAN PIPES & UV HARMONIC ARCH ---
    const pipeX = W / 2 - 0.55;
    addObj({ mesh: M.createBox(0.76, 0.72, 2.85), pos: [pipeX, 0.36, 0], material: 'whiteMarble' });
    const pipeHeights = [2.25, 1.98, 1.72, 1.48, 1.24];
    pipeHeights.forEach((ph, idx) => {
      addObj({
        mesh: M.createCylinder(0.09, 0.09, ph, 16),
        pos: [pipeX, 0.72 + ph / 2, -1.0 + idx * 0.50],
        material: 'brass',
        interactId: 'organ_pipes',
        label: 'Celestial Acoustic Resonance Pipes',
        actionHint: 'Play Resonance Chord',
        glint: idx === 2,
      });
    });
    // UV-reactive Carved Stone Harmonic Frieze directly above pipes
    addObj({
      mesh: M.createPlane(2.35, 0.72),
      pos: [W / 2 - 0.14, 3.25, 0],
      rot: [0, -Math.PI / 2, 0],
      material: 'obsFriezeUV',
      interactId: 'organ_pipes',
      label: 'Harmonic Stone Frieze (Sweep UV Light!)',
      actionHint: 'Examine & Play Pipes',
      castShadow: false,
    });
    addBoxCollider(pipeX, 0, 0.9, 2.95);

    // --- WEST ALCOVE: ALCHEMICAL WEIGHTED BALANCE SCALE ON MARBLE PEDESTAL ---
    const scX = -W / 2 + 0.75, scZ = -0.35;
    addObj({ mesh: M.createBox(0.95, 0.92, 1.65), pos: [scX, 0.46, scZ], material: 'whiteMarble' });
    addObj({
      mesh: M.createCylinder(0.05, 0.14, 0.55, 14),
      pos: [scX, 1.20, scZ],
      material: 'brass',
      interactId: 'balance_scale',
      label: 'Alchemical Two-Pan Balance Scale',
      actionHint: 'Weigh Metallic Spheres',
      glint: true,
    });
    addObj({
      mesh: M.createBox(0.06, 0.04, 0.92),
      pos: [scX, 1.44, scZ],
      material: 'brass',
      interactId: 'balance_scale',
      label: 'Alchemical Two-Pan Balance Scale',
      actionHint: 'Weigh Metallic Spheres',
    });
    // 4 ornate metallic spheres sitting on marble plinth
    const spMats = ['brushedSteel', 'antiqueBronze', 'darkIron', 'rivetedSteel'];
    spMats.forEach((sm, i) => {
      addObj({
        mesh: M.createSphere(0.075, 14, 12),
        pos: [scX + 0.25, 0.99, scZ - 0.45 + i * 0.30],
        material: sm,
        interactId: 'balance_scale',
        label: 'Alchemical Balance Scale & Spheres',
        actionHint: 'Weigh Spheres',
      });
    });
    addBoxCollider(scX, scZ, 1.05, 1.75);

    // --- NORTH WALL: GILDED OBSERVATORY VAULT DOOR ---
    addObj({ mesh: M.createFrame(1.78, 2.58, 0.15, 0.26), pos: [0, 1.30, -D / 2 + 0.05], material: 'brass', castShadow: false });
    addObj({
      mesh: M.createPlane(1.74, 2.54),
      pos: [0, 1.28, -D / 2 - 0.16],
      material: 'coreGlow',
      emissiveStrength: 1.7,
      interactId: 'level3_exit_portal',
      label: 'Elevator Shaft to Level 4 — The Sub-Level Core',
      actionHint: 'Enter Final Chamber',
      castShadow: false,
    });
    const vaultL = addObj({
      mesh: M.createBox(0.88, 2.54, 0.16, 0.6),
      pos: [-0.44, 1.28, -D / 2 + 0.04],
      material: 'antiqueBronze',
      interactId: 'vault_door',
      label: 'Gilded Observatory Vault Door',
      actionHint: 'Inspect Vault Seals',
    });
    const vaultR = addObj({
      mesh: M.createBox(0.88, 2.54, 0.16, 0.6),
      pos: [0.44, 1.28, -D / 2 + 0.04],
      material: 'antiqueBronze',
      interactId: 'vault_door',
      label: 'Gilded Observatory Vault Door',
      actionHint: 'Inspect Vault Seals',
    });
    addObj({ mesh: M.createTorus(0.32, 0.04, 24, 10), pos: [0.44, 0.05, 0.10], rot: [Math.PI / 2, 0, 0], parent: vaultL, material: 'brass' });

    // --- CELESTIAL LIGHTING & STARLIGHT DUST ---
    const lights = [
      // 0: Primary shadow-casting golden celestial core light
      { pos: [0, 3.6, 0.2], color: [0.95, 0.82, 0.56], intensity: 4.5, radius: 14.0 },
      // 1: Deep midnight sapphire starlight pouring from dome overhead
      { pos: [0, 4.1, -1.2], color: [0.35, 0.55, 1.0], intensity: 3.4, radius: 13.0 },
      // 2: East organ alcove warm candlelight
      { pos: [3.2, 2.2, 0], color: [1.0, 0.68, 0.34], intensity: 2.6, radius: 6.5 },
      // 3: West balance scale alcove warm light
      { pos: [-3.2, 2.2, -0.3], color: [1.0, 0.72, 0.38], intensity: 2.6, radius: 6.5 },
      // 4: Central Solar Orb aura (brightens dramatically when Solar Orb socketed!)
      { pos: [0, 1.8, 0], color: [1.0, 0.76, 0.28], intensity: 1.2, radius: 7.0 },
    ];

    const particles = [];
    for (let i = 0; i < 75; i++) {
      particles.push({
        base: [(Math.random() - 0.5) * 8.2, 0.4 + Math.random() * 3.5, (Math.random() - 0.5) * 8.2],
        pos: [0, 0, 0],
        phase: Math.random() * Math.PI * 2,
        speed: 0.25 + Math.random() * 0.45,
        size: 0.025 + Math.random() * 0.035,
        color: i % 2 === 0 ? [1.0, 0.86, 0.52, 0.24] : [0.55, 0.78, 1.0, 0.26],
      });
    }

    const anim = { vaultOpen: 0, ringTargetY: [0, 0, 0] };

    const scene = {
      levelNum: 3,
      title: 'Chapter III — The Celestial Observatory Vault',
      subtitle: 'Chart the heavens, resonate the golden pipes, balance the spheres, and align the Grand Orrery.',
      objects,
      lights,
      particles,
      beams: [],
      shadowLight: { pos: [0, 3.8, 0.3], target: [0, 0, -0.3], fov: 122 },
      ambientSky: [0.12, 0.14, 0.24],
      ambientGround: [0.06, 0.05, 0.07],
      fogColor: [0.022, 0.026, 0.048],
      fogDensity: 0.034,
      exposure: 1.22,
      bloomStrength: 0.55,
      spawn: {
        pos: [0.0, 1.62, 3.55],
        yaw: 0.0,
        pitch: -0.02,
        colliders,
        roomBounds: { minX: -W / 2 + 0.28, maxX: W / 2 - 0.28, minZ: -D / 2 + 0.28, maxZ: D / 2 - 0.28 },
      },

      syncOrreryRings(rings) {
        anim.ringTargetY = [rings[0] * (Math.PI / 3), rings[1] * (Math.PI / 3), rings[2] * (Math.PI / 3)];
      },

      syncVisuals() {
        const f = app.state.flags;
        const rings = f.l3_orrery_rings || [3, 1, 5];
        this.syncOrreryRings(f.l3_orrery_solved ? [0, 4, 2] : rings);
        orreryCore.material = f.l3_orrery_solar ? 'goldGlow' : 'antiqueBronze';
        lights[4].intensity = f.l3_orrery_solved ? 5.0 : (f.l3_orrery_solar ? 3.2 : 1.0);
        if (f.l3_orrery_solved) {
          this.beams = [
            { start: [0, 1.62, 0], end: [0, 1.4, -D / 2 + 0.1], color: [1.0, 0.84, 0.35, 0.95], radius: 0.09, spark: true, sparkSize: 0.38 },
            { start: [0, 1.62, 0], end: [0, 4.2, 0], color: [0.55, 0.82, 1.0, 0.72], radius: 0.07, spark: false },
          ];
        } else {
          this.beams = [];
        }
      },

      update(dt, time) {
        const f = app.state.flags;
        // Smooth orrery ring rotations (or joyful harmonic spin once solved)
        if (f.l3_orrery_solved) {
          orrRingInner.rot[1] += 0.55 * dt;
          orrRingMid.rot[1] -= 0.35 * dt;
          orrRingOuter.rot[1] += 0.22 * dt;
        } else {
          orrRingInner.rot[1] = Math3D.damp(orrRingInner.rot[1], anim.ringTargetY[0], 6.0, dt);
          orrRingMid.rot[1]   = Math3D.damp(orrRingMid.rot[1], anim.ringTargetY[1], 6.0, dt);
          orrRingOuter.rot[1] = Math3D.damp(orrRingOuter.rot[1], anim.ringTargetY[2], 6.0, dt);
        }

        // Candle flicker on East & West alcoves
        lights[2].intensity = 2.4 + Math.sin(time * 7.2) * 0.22;
        lights[3].intensity = 2.4 + Math.cos(time * 6.4) * 0.22;

        // Gilded Vault Doors part smoothly
        anim.vaultOpen = Math3D.damp(anim.vaultOpen, f.l3_orrery_solved ? 0.92 : 0, 3.0, dt);
        vaultL.pos[0] = -0.44 - anim.vaultOpen;
        vaultR.pos[0] = 0.44 + anim.vaultOpen;

        for (const p of particles) {
          p.pos[0] = p.base[0] + Math.sin(time * p.speed + p.phase) * 0.22;
          p.pos[1] = p.base[1] + Math.cos(time * p.speed * 0.7 + p.phase) * 0.16;
          p.pos[2] = p.base[2] + Math.sin(time * p.speed * 0.5 + p.phase) * 0.22;
        }
      },

      interact(obj) {
        const id = obj.interactId;
        const f = app.state.flags;
        if (id === 'brass_telescope') {
          app.sound.playClick(1.0);
          Level3Puzzles.openTelescope(app);
        } else if (id === 'organ_pipes') {
          app.sound.playClick(1.05);
          Level3Puzzles.openOrganPipes(app, this);
        } else if (id === 'balance_scale') {
          app.sound.playClick(0.95);
          Level3Puzzles.openBalanceScale(app, this);
        } else if (id === 'central_orrery') {
          app.sound.playClick(1.0);
          Level3Puzzles.openOrrery(app, this);
        } else if (id === 'vault_door' || id === 'level3_exit_portal') {
          if (f.l3_orrery_solved) {
            app.transitionToLevel(4);
          } else {
            app.sound.playError();
            PuzzleUI.toast('Gilded Vault sealed! Align the Central Celestial Orrery using the Solar Core & Lunar Ring.', 'warn');
          }
        }
      },
    };

    scene.syncVisuals();
    return scene;
  }

  global.buildLevel3 = buildLevel3;
})(typeof window !== 'undefined' ? window : globalThis);
