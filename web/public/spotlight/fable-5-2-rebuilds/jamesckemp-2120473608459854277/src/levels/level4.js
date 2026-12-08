// ESCAPE 2 — LEVEL 4: THE SUB-LEVEL CORE (Quantum Pendulum Reactor, Rotating Beacon & Surface Escape)
(function (global) {
  'use strict';

  function buildLevel4(app) {
    const M = MeshBuilder;
    const objects = [];
    const colliders = [];

    const addObj = (cfg) => {
      const obj = Object.assign({
        pos: [0, 0, 0],
        rot: [0, 0, 0],
        scale: [1, 1, 1],
        material: 'rivetedSteel',
        castShadow: true,
        receiveShadow: true,
      }, cfg);
      objects.push(obj);
      return obj;
    };
    const addBoxCollider = (cx, cz, w, d) => {
      colliders.push({ minX: cx - w / 2, maxX: cx + w / 2, minZ: cz - d / 2, maxZ: cz + d / 2 });
    };

    // --- INDUSTRIAL SUB-LEVEL CORE BUNKER (9.6m x 4.2m x 9.6m) ---
    const W = 9.6, H = 4.2, D = 9.6;
    addObj({ mesh: M.createBox(W, 0.2, D, 0.6), pos: [0, -0.1, 0], material: 'bunkerFloor', castShadow: false });
    addObj({ mesh: M.createBox(W, 0.2, D, 0.5), pos: [0, H + 0.1, 0], material: 'darkIron', castShadow: false });
    // Industrial ceiling I-beams
    for (const bx of [-3.2, 0, 3.2]) {
      addObj({ mesh: M.createBox(0.32, 0.28, D, 0.5), pos: [bx, H - 0.14, 0], material: 'rivetedSteel', castShadow: false });
    }

    // Walls
    addObj({ mesh: M.createBox(W, H, 0.26, 0.5), pos: [0, H / 2, D / 2], material: 'rivetedSteel', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.26, 0.5), pos: [-W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'rivetedSteel', castShadow: false });
    addObj({ mesh: M.createBox(D, H, 0.26, 0.5), pos: [W / 2, H / 2, 0], rot: [0, Math.PI / 2, 0], material: 'rivetedSteel', castShadow: false });
    // North wall with Heavy Surface Blast Hatch opening
    addObj({ mesh: M.createBox(3.7, H, 0.28, 0.5), pos: [-2.95, H / 2, -D / 2], material: 'rivetedSteel', castShadow: false });
    addObj({ mesh: M.createBox(3.7, H, 0.28, 0.5), pos: [2.95, H / 2, -D / 2], material: 'rivetedSteel', castShadow: false });
    addObj({ mesh: M.createBox(2.3, H - 2.65, 0.28, 0.5), pos: [0, 2.65 + (H - 2.65) / 2, -D / 2], material: 'rivetedSteel', castShadow: false });
    // Hazard stripes around reactor perimeter
    addObj({ mesh: M.createBox(3.1, 0.02, 3.1, 1.8), pos: [0, 0.01, 0], material: 'hazardStripe', castShadow: false });

    // --- CENTRAL QUANTUM PENDULUM REACTOR CORE ---
    addObj({ mesh: M.createCylinder(1.08, 1.24, 0.62, 24), pos: [0, 0.31, 0], material: 'darkIron' });
    addObj({ mesh: M.createCylinder(1.08, 1.08, 0.45, 24), pos: [0, H - 0.22, 0], material: 'darkIron' });
    // Glowing turquoise quantum core plasma column
    const coreColumn = addObj({
      mesh: M.createCylinder(0.32, 0.32, 3.2, 20),
      pos: [0, 2.05, 0],
      material: 'coreGlow',
      castShadow: false,
    });
    // Counter-rotating electromagnetic containment rings
    const ringA = addObj({ mesh: M.createTorus(0.76, 0.06, 30, 10), pos: [0, 1.55, 0], rot: [0.35, 0, 0], material: 'brass' });
    const ringB = addObj({ mesh: M.createTorus(0.92, 0.055, 30, 10), pos: [0, 2.35, 0], rot: [-0.35, 0, 0.2], material: 'brushedSteel' });
    addBoxCollider(0, 0, 2.35, 2.35);

    // Master Equation Clue Plate mounted on South face of Reactor Base
    addObj({
      mesh: M.createPlane(1.22, 0.62),
      pos: [0, 1.25, 1.26],
      material: 'coreCluePlaque',
      interactId: 'master_console',
      label: 'Chronometer Master Override Console (Lock #3)',
      actionHint: 'Access Master Console',
      castShadow: false,
    });
    // Pedestal terminal facing South (+Z) in front of Core
    addObj({
      mesh: M.createBox(0.95, 1.05, 0.62),
      pos: [0, 0.525, 1.75],
      material: 'darkIron',
      interactId: 'master_console',
      label: 'Chronometer Master Override Console (Lock #3)',
      actionHint: 'Enter Master Sequence',
      glint: true,
    });
    const masterScreen = addObj({
      mesh: M.createPlane(0.74, 0.40),
      pos: [0, 1.06, 1.75],
      rot: [-0.92, 0, 0],
      material: 'crtScreen',
      interactId: 'master_console',
      label: 'Chronometer Master Override Console (Lock #3)',
      actionHint: 'Enter Master Sequence',
      castShadow: false,
    });
    addBoxCollider(0, 1.75, 1.05, 0.72);

    // --- WEST BULKHEAD: COOLANT PRESSURE MANIFOLD (Lock #1) & TOOL LOCKER ---
    const wX = -W / 2 + 0.36;
    addObj({
      mesh: M.createBox(0.42, 1.85, 2.45),
      pos: [wX, 1.35, -0.4],
      material: 'darkIron',
      interactId: 'coolant_manifold',
      label: 'Coolant Pressure Valve Manifold (Lock #1)',
      actionHint: 'Stabilize Pressure Gauges',
      glint: true,
    });
    // 4 visible 3D Cast-Iron Red Valve Handwheels
    const valveWheels = [];
    for (let i = 0; i < 4; i++) {
      const vw = addObj({
        mesh: M.createTorus(0.18, 0.032, 18, 8),
        pos: [wX + 0.25, 1.22, -1.2 + i * 0.55],
        rot: [0, 0, Math.PI / 2],
        material: 'redGlow',
        emissiveStrength: 0.35,
        interactId: 'coolant_manifold',
        label: 'Coolant Pressure Valve Manifold (Lock #1)',
        actionHint: 'Adjust Valves',
      });
      valveWheels.push(vw);
    }
    // Emergency Tool Locker (adjacent to manifold)
    addObj({
      mesh: M.createBox(0.55, 1.55, 0.92),
      pos: [wX + 0.06, 0.78, 2.15],
      material: 'rivetedSteel',
      interactId: 'tool_locker',
      label: 'Emergency Containment Tool Locker',
      actionHint: 'Inspect Locker',
    });
    addBoxCollider(wX, 0.5, 0.65, 4.4);

    // --- EAST BULKHEAD: SERVER RACK BANK & PLASMA CONDUIT MATRIX (Lock #2) ---
    const eX = W / 2 - 0.42;
    for (const sz of [-2.2, 2.2]) {
      addObj({ mesh: M.createBox(0.65, 2.75, 1.35), pos: [eX, 1.375, sz], material: 'serverRack' });
      addBoxCollider(eX, sz, 0.78, 1.42);
    }
    // Center Conduit Matrix Panel
    addObj({
      mesh: M.createBox(0.32, 1.65, 1.85),
      pos: [eX + 0.14, 1.48, 0],
      material: 'darkIron',
      interactId: 'conduit_matrix',
      label: 'Plasma Conduit Routing Matrix (Lock #2)',
      actionHint: 'Route Power Conduits',
      glint: true,
    });
    const conduitFace = addObj({
      mesh: M.createPlane(1.45, 1.25),
      pos: [eX - 0.03, 1.48, 0],
      rot: [0, -Math.PI / 2, 0],
      material: 'coreGlow',
      emissiveStrength: 0.45,
      interactId: 'conduit_matrix',
      label: 'Plasma Conduit Routing Matrix (Lock #2)',
      actionHint: 'Route Power Conduits',
      castShadow: false,
    });
    addBoxCollider(eX, 0, 0.55, 1.92);

    // --- NORTH WALL: MASSIVE SURFACE ESCAPE BLAST HATCH & 3 HYDRAULIC LOCK LEDS ---
    addObj({ mesh: M.createFrame(2.15, 2.65, 0.16, 0.30), pos: [0, 1.34, -D / 2 + 0.06], material: 'hazardStripe', castShadow: false });
    // Blazing Daylight Escape Portal behind Hatch!
    addObj({
      mesh: M.createPlane(2.1, 2.62),
      pos: [0, 1.32, -D / 2 - 0.20],
      material: 'warmGlow',
      emissiveStrength: 4.5,
      interactId: 'surface_escape_portal',
      label: 'SURFACE DAYLIGHT — ESCAPE THE SANCTUM!',
      actionHint: 'Step Into Daylight!',
      castShadow: false,
    });
    const hatchL = addObj({
      mesh: M.createBox(1.06, 2.62, 0.20, 0.7),
      pos: [-0.53, 1.32, -D / 2 + 0.04],
      material: 'rivetedSteel',
      interactId: 'surface_hatch',
      label: 'Surface Escape Blast Hatch (3 Hydraulic Locks)',
      actionHint: 'Inspect Blast Hatch',
    });
    const hatchR = addObj({
      mesh: M.createBox(1.06, 2.62, 0.20, 0.7),
      pos: [0.53, 1.32, -D / 2 + 0.04],
      material: 'rivetedSteel',
      interactId: 'surface_hatch',
      label: 'Surface Escape Blast Hatch (3 Hydraulic Locks)',
      actionHint: 'Inspect Blast Hatch',
    });
    // 3 Hydraulic Lock Status Beacons directly above Blast Hatch!
    const lockLEDs = [-0.72, 0, 0.72].map((lx) =>
      addObj({
        mesh: M.createSphere(0.11, 14, 10),
        pos: [lx, 2.95, -D / 2 + 0.22],
        material: 'redGlow',
        castShadow: false,
      })
    );

    // Rotating Emergency Warning Beacon mounted high on South ceiling
    const beaconHousing = addObj({
      mesh: M.createCylinder(0.14, 0.16, 0.22, 14),
      pos: [0, H - 0.25, 3.2],
      material: 'redGlow',
      castShadow: false,
    });

    // --- LIGHTING & REACTOR ENERGY PARTICLES ---
    const lights = [
      // 0: Primary shadow-casting quantum core cyan glow
      { pos: [0, 3.1, 0], color: [0.35, 0.88, 1.0], intensity: 4.8, radius: 14.0 },
      // 1: Rotating crimson/amber emergency warning sweep light
      { pos: [2.2, 3.2, 2.2], color: [1.0, 0.26, 0.14], intensity: 3.2, radius: 11.0 },
      // 2: West manifold tungsten work light
      { pos: [-3.4, 2.2, -0.4], color: [1.0, 0.74, 0.42], intensity: 2.4, radius: 6.5 },
      // 3: East conduit server rack cyan glow
      { pos: [3.4, 2.2, 0], color: [0.28, 0.92, 1.0], intensity: 2.4, radius: 6.5 },
      // 4: Surface Daylight flood (explodes with warm golden sunshine once all 3 locks open!)
      { pos: [0, 1.8, -4.1], color: [1.0, 0.92, 0.74], intensity: 0.6, radius: 12.0 },
    ];

    const particles = [];
    for (let i = 0; i < 64; i++) {
      const ang = Math.random() * Math.PI * 2;
      const rad = 0.55 + Math.random() * 0.55;
      particles.push({
        orbit: i < 28,
        ang,
        rad,
        base: [(Math.random() - 0.5) * 8.0, 0.35 + Math.random() * 3.2, (Math.random() - 0.5) * 8.0],
        pos: [0, 0.5 + Math.random() * 2.8, 0],
        phase: Math.random() * Math.PI * 2,
        speed: 0.6 + Math.random() * 0.9,
        size: i < 28 ? 0.042 : 0.025,
        color: i < 28 ? [0.32, 0.94, 1.0, 0.68] : [1.0, 0.82, 0.55, 0.22],
      });
    }

    const anim = { hatchOpen: 0 };

    const scene = {
      levelNum: 4,
      title: 'Chapter IV — The Sub-Level Core',
      subtitle: 'Disengage all three Hydraulic Locks — Coolant, Conduit, and Chronometer — to open the Surface Hatch.',
      objects,
      lights,
      particles,
      beams: [],
      shadowLight: { pos: [0, 3.6, 0.6], target: [0, 0, -0.4], fov: 124 },
      ambientSky: [0.10, 0.14, 0.18],
      ambientGround: [0.05, 0.06, 0.07],
      fogColor: [0.02, 0.028, 0.038],
      fogDensity: 0.036,
      exposure: 1.20,
      bloomStrength: 0.56,
      spawn: {
        pos: [0.0, 1.62, 3.65],
        yaw: 0.0,
        pitch: -0.02,
        colliders,
        roomBounds: { minX: -W / 2 + 0.28, maxX: W / 2 - 0.28, minZ: -D / 2 + 0.28, maxZ: D / 2 - 0.28 },
      },

      allLocksReleased() {
        const f = app.state.flags;
        return !!(f.l4_valves_solved && f.l4_conduit_solved && f.l4_master_solved);
      },

      syncVisuals() {
        const f = app.state.flags;
        lockLEDs[0].material = f.l4_valves_solved ? 'greenGlow' : 'redGlow';
        lockLEDs[1].material = f.l4_conduit_solved ? 'greenGlow' : 'redGlow';
        lockLEDs[2].material = f.l4_master_solved ? 'greenGlow' : 'redGlow';
        conduitFace.emissiveStrength = f.l4_conduit_solved ? 2.4 : 0.45;
        masterScreen.emissiveStrength = f.l4_master_solved ? 2.6 : 1.1;

        const done = this.allLocksReleased();
        beaconHousing.material = done ? 'greenGlow' : 'redGlow';
        lights[4].intensity = done ? 7.5 : 0.6;
        lights[1].color = done ? [0.35, 1.0, 0.62] : [1.0, 0.24, 0.14];

        this.beams = [];
        if (f.l4_conduit_solved) {
          this.beams.push({
            start: [eX - 0.2, 1.48, 0],
            end: [0, 1.8, 0],
            color: [0.25, 0.94, 1.0, 0.85],
            radius: 0.055,
            spark: true,
            sparkSize: 0.22,
          });
        }
        if (done) {
          // Blazing golden daylight god-rays pouring through open Surface Blast Hatch!
          this.beams.push(
            { start: [-0.45, 2.5, -D / 2 - 0.1], end: [-0.7, 0.1, -1.8], color: [1.0, 0.92, 0.65, 0.55], radius: 0.34, spark: false },
            { start: [0.45, 2.5, -D / 2 - 0.1], end: [0.7, 0.1, -1.8], color: [1.0, 0.92, 0.65, 0.55], radius: 0.34, spark: false },
            { start: [0, 2.6, -D / 2 - 0.1], end: [0, 0.15, -1.4], color: [1.0, 0.96, 0.78, 0.62], radius: 0.42, spark: false }
          );
        }
      },

      update(dt, time) {
        const done = this.allLocksReleased();
        // Quantum core rings counter-rotate
        ringA.rot[1] += (done ? 1.8 : 0.85) * dt;
        ringB.rot[1] -= (done ? 1.4 : 0.62) * dt;
        coreColumn.emissiveStrength = 2.8 + Math.sin(time * 4.2) * 0.55;

        // Rotating emergency sweep light
        const sweepA = time * 1.9;
        lights[1].pos[0] = Math.cos(sweepA) * 3.1;
        lights[1].pos[2] = 1.6 + Math.sin(sweepA) * 2.2;
        lights[1].intensity = done ? 1.5 : (2.8 + Math.sin(time * 5.0) * 0.8);

        // Blast Hatch parts open when ALL 3 hydraulic locks are green!
        anim.hatchOpen = Math3D.damp(anim.hatchOpen, done ? 1.08 : 0.0, 2.4, dt);
        hatchL.pos[0] = -0.53 - anim.hatchOpen;
        hatchR.pos[0] = 0.53 + anim.hatchOpen;

        for (const p of particles) {
          if (p.orbit) {
            p.ang += p.speed * dt;
            p.pos[0] = Math.cos(p.ang) * p.rad;
            p.pos[2] = Math.sin(p.ang) * p.rad;
            p.pos[1] = 0.7 + ((p.pos[1] + 0.35 * dt - 0.7) % 2.8);
          } else {
            p.pos[0] = p.base[0] + Math.sin(time * 0.4 + p.phase) * 0.18;
            p.pos[1] = p.base[1] + Math.cos(time * 0.35 + p.phase) * 0.12;
            p.pos[2] = p.base[2] + Math.sin(time * 0.3 + p.phase) * 0.18;
          }
        }
      },

      interact(obj) {
        const id = obj.interactId;
        const f = app.state.flags;

        if (id === 'coolant_manifold') {
          app.sound.playClick(0.95);
          Level4Puzzles.openCoolantManifold(app, this);
        } else if (id === 'tool_locker') {
          if (f.l4_valves_solved) {
            PuzzleUI.toast('Emergency Tool Locker already opened — you retrieved the Magnetic Key & Logic Patch!', 'info');
          } else {
            app.sound.playError();
            PuzzleUI.toast('Sealed by thermal interlock! Stabilize the Coolant Pressure Manifold to 5.0 BAR first.', 'warn');
          }
        } else if (id === 'conduit_matrix') {
          app.sound.playClick(1.1);
          Level4Puzzles.openConduitMatrix(app, this);
        } else if (id === 'master_console') {
          app.sound.playClick(1.05);
          app.state.addClue('l4_eq', 'Meridian Master Sequence', '4 distinct digits (1–8): D1 = 2×D4, D2 + D3 = 8, D3 − D1 = 3, Sum = 14. UV confirms D2 = 1.');
          app.updateHUD();
          Level4Puzzles.openMasterConsole(app, this);
        } else if (id === 'surface_hatch' || id === 'surface_escape_portal') {
          if (this.allLocksReleased()) {
            app.triggerVictory();
          } else {
            const rem = [
              !f.l4_valves_solved && 'Lock #1 (Coolant Manifold)',
              !f.l4_conduit_solved && 'Lock #2 (Plasma Conduit)',
              !f.l4_master_solved && 'Lock #3 (Master Override)',
            ].filter(Boolean);
            app.sound.playError();
            PuzzleUI.toast(`Blast Hatch sealed! Remaining: ${rem.join(', ')}`, 'warn', 4500);
          }
        }
      },
    };

    scene.syncVisuals();
    return scene;
  }

  global.buildLevel4 = buildLevel4;
})(typeof window !== 'undefined' ? window : globalThis);
