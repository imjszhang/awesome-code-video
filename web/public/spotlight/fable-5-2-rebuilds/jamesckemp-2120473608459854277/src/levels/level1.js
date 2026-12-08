// ESCAPE 2 — LEVEL 1: THE HOROLOGIST'S STUDY (3D Architecture, Dynamic Lighting & Interactions)
(function (global) {
  'use strict';

  function buildLevel1(app) {
    const M = MeshBuilder;
    const objects = [];
    const colliders = [];

    const addObj = (cfg) => {
      const obj = Object.assign({
        pos: [0, 0, 0],
        rot: [0, 0, 0],
        scale: [1, 1, 1],
        material: 'mahogany',
        castShadow: true,
        receiveShadow: true,
      }, cfg);
      objects.push(obj);
      return obj;
    };

    const addBoxCollider = (cx, cz, w, d) => {
      colliders.push({ minX: cx - w / 2, maxX: cx + w / 2, minZ: cz - d / 2, maxZ: cz + d / 2 });
    };

    // --- ROOM SHELL (8.4m x 3.8m x 8.4m) ---
    const W = 8.4, H = 3.8, D = 8.4;
    // Oak Parquet Floor
    addObj({ mesh: M.createBox(W, 0.2, D, 0.45), pos: [0, -0.1, 0], material: 'oakFloor', castShadow: false });
    // Oriental Rug
    addObj({ mesh: M.createBox(4.2, 0.02, 3.2, [1, 1]), pos: [0, 0.01, 0.2], material: 'orientalRug', castShadow: false });
    // Plaster Ceiling + Mahogany Coffered Beams
    addObj({ mesh: M.createBox(W, 0.2, D, 0.35), pos: [0, H + 0.1, 0], material: 'plasterCeiling', castShadow: false });
    for (const bx of [-2.4, 0, 2.4]) {
      addObj({ mesh: M.createBox(0.24, 0.22, D, 0.5), pos: [bx, H - 0.11, 0], material: 'mahogany', castShadow: false });
    }

    // Walls (Upper Damask Wallpaper + Lower Mahogany Wainscoting)
    const addWall = (w, h, pos, ry, hasDoorGap = false) => {
      if (!hasDoorGap) {
        addObj({ mesh: M.createBox(w, 1.15, 0.22, 0.5), pos: [pos[0], 0.575, pos[2]], rot: [0, ry, 0], material: 'mahogany', castShadow: false });
        addObj({ mesh: M.createBox(w, h - 1.15, 0.2, 0.4), pos: [pos[0], 1.15 + (h - 1.15) / 2, pos[2]], rot: [0, ry, 0], material: 'wallpaper', castShadow: false });
        // Chair rail molding
        addObj({ mesh: M.createBox(w, 0.09, 0.28, 0.5), pos: [pos[0], 1.16, pos[2]], rot: [0, ry, 0], material: 'mahogany', castShadow: false });
      } else {
        // Split North wall for centered Exit Door (door width = 1.35m, height = 2.45m)
        const sideW = (w - 1.45) / 2;
        for (const s of [-1, 1]) {
          const sx = s * (1.45 / 2 + sideW / 2);
          addObj({ mesh: M.createBox(sideW, 1.15, 0.22, 0.5), pos: [sx, 0.575, pos[2]], material: 'mahogany', castShadow: false });
          addObj({ mesh: M.createBox(sideW, h - 1.15, 0.2, 0.4), pos: [sx, 1.15 + (h - 1.15) / 2, pos[2]], material: 'wallpaper', castShadow: false });
        }
        addObj({ mesh: M.createBox(1.5, h - 2.45, 0.22, 0.4), pos: [0, 2.45 + (h - 2.45) / 2, pos[2]], material: 'wallpaper', castShadow: false });
      }
    };
    addWall(W, H, [0, 0, -D / 2], 0, true);      // North (Exit Door)
    addWall(W, H, [0, 0, D / 2], 0, false);       // South (High Gothic Window)
    addWall(D, H, [-W / 2, 0, 0], Math.PI / 2);   // West (Oil Paintings & Hidden Wall Safe)
    addWall(D, H, [W / 2, 0, 0], Math.PI / 2);    // East (Fireplace & Side Cabinet)

    // --- GRAND CENTRAL BRASS CHANDELIER (Swings gently!) ---
    const chandelierPivot = addObj({
      mesh: M.createCylinder(0.03, 0.03, 0.85, 10),
      pos: [0, H - 0.42, 0],
      material: 'brass',
      castShadow: false,
    });
    addObj({
      mesh: M.createTorus(0.52, 0.035, 28, 10),
      pos: [0, -0.45, 0],
      parent: chandelierPivot,
      material: 'brass',
    });
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      addObj({
        mesh: M.createCylinder(0.03, 0.035, 0.16, 10),
        pos: [Math.cos(a) * 0.52, -0.36, Math.sin(a) * 0.52],
        parent: chandelierPivot,
        material: 'parchment',
      });
      addObj({
        mesh: M.createSphere(0.055, 10, 8),
        pos: [Math.cos(a) * 0.52, -0.24, Math.sin(a) * 0.52],
        parent: chandelierPivot,
        material: 'warmGlow',
        castShadow: false,
      });
    }

    // --- OAK WRITING DESK (Center-South-West) ---
    const deskX = -0.9, deskZ = 1.4;
    addObj({ mesh: M.createBox(1.9, 0.09, 0.95, 0.8), pos: [deskX, 0.78, deskZ], material: 'walnutDesk' });
    // Left & right pedestals with knee-well in center (where Brass Key is taped!)
    addObj({ mesh: M.createBox(0.45, 0.74, 0.86, 0.8), pos: [deskX - 0.68, 0.37, deskZ], material: 'walnutDesk' });
    addObj({ mesh: M.createBox(0.45, 0.74, 0.86, 0.8), pos: [deskX + 0.68, 0.37, deskZ], material: 'walnutDesk' });
    addObj({ mesh: M.createBox(0.95, 0.42, 0.05, 0.8), pos: [deskX, 0.52, deskZ - 0.40], material: 'mahogany' });
    // Desk Blotter (with UV secret!)
    addObj({
      mesh: M.createPlane(0.75, 0.44),
      pos: [deskX, 0.832, deskZ + 0.05],
      rot: [-Math.PI / 2, 0, 0],
      material: 'blotterUV',
      interactId: 'desk_ledger',
      label: 'Vance\'s Ledger & UV Blotter',
      actionHint: 'Read Ledger',
      castShadow: false,
    });
    // Open Book on Desk
    addObj({
      mesh: M.createBox(0.38, 0.04, 0.28),
      pos: [deskX - 0.45, 0.845, deskZ + 0.02],
      rot: [0, 0.22, 0],
      material: 'bookCrimson',
      interactId: 'desk_ledger',
      label: 'Vance\'s Horology Ledger',
      actionHint: 'Read Notes',
    });
    // Emerald Banker's Lamp
    const lampLathe = M.createLathe([[0.12, 0], [0.11, 0.04], [0.03, 0.08], [0.025, 0.36], [0.05, 0.38]], 16);
    addObj({
      mesh: lampLathe,
      pos: [deskX + 0.55, 0.825, deskZ - 0.14],
      material: 'brass',
      interactId: 'desk_sundial',
      label: 'Emerald Banker\'s Lamp & Sundial',
      actionHint: 'Inspect Sundial',
    });
    const lampShade = addObj({
      mesh: M.createCylinder(0.11, 0.14, 0.22, 14),
      pos: [deskX + 0.46, 1.20, deskZ - 0.10],
      rot: [0, 0.35, Math.PI / 2],
      material: 'emeraldGlass',
      interactId: 'desk_sundial',
      label: 'Emerald Banker\'s Lamp & Sundial',
      actionHint: 'Inspect Sundial',
    });
    // Brass Desk Sundial beside lamp
    addObj({
      mesh: M.createCylinder(0.14, 0.16, 0.04, 22),
      pos: [deskX + 0.32, 0.845, deskZ + 0.18],
      material: 'brass',
      interactId: 'desk_sundial',
      label: 'Meridian Brass Sundial',
      actionHint: 'Inspect Sundial',
      glint: true,
    });
    // Taped Brass Key underneath desk knee-well!
    const hiddenKeyObj = addObj({
      mesh: M.createBox(0.16, 0.04, 0.07),
      pos: [deskX, 0.71, deskZ + 0.28],
      rot: [0, 0.3, 0],
      material: 'goldGlow',
      interactId: 'hidden_desk_key',
      label: 'Taped Small Brass Key (Under Desk)',
      actionHint: 'Collect Brass Key',
      hitPad: 0.16,
      glint: true,
    });
    addBoxCollider(deskX, deskZ, 1.95, 1.0);

    // --- EAST WALL: STONE FIREPLACE HEARTH & SIDE CABINET ---
    const fpX = W / 2 - 0.45, fpZ = -0.35;
    addObj({ mesh: M.createBox(0.75, 1.55, 2.05, 0.5), pos: [fpX + 0.06, 0.78, fpZ], material: 'stoneWall' });
    addObj({ mesh: M.createBox(0.92, 0.14, 2.25, 0.5), pos: [fpX, 1.60, fpZ], material: 'mahogany' });
    // Dark hearth recess & glowing embers
    addObj({ mesh: M.createBox(0.35, 0.92, 1.25), pos: [fpX - 0.20, 0.46, fpZ], material: 'darkIron' });
    addObj({ mesh: M.createBox(0.32, 0.18, 0.96), pos: [fpX - 0.22, 0.12, fpZ], material: 'fireGlow', castShadow: false });
    // Mantle Engraved Plaque (Hour X = 10 + UV ⌛ = 6!)
    addObj({
      mesh: M.createPlane(1.15, 0.56),
      pos: [fpX - 0.02, 2.08, fpZ],
      rot: [0, -Math.PI / 2, 0],
      material: 'mantlePlaque',
      interactId: 'mantle_plaque',
      label: 'Hearth Mantle Plaque',
      actionHint: 'Examine Inscription',
      castShadow: false,
    });
    addBoxCollider(fpX, fpZ, 0.95, 2.15);

    // Side Cabinet (Next to Fireplace — holds UV Lens & Winding Key!)
    const cabX = W / 2 - 0.52, cabZ = 2.05;
    addObj({ mesh: M.createBox(0.72, 1.05, 1.0, 0.7), pos: [cabX, 0.525, cabZ], material: 'walnutDesk' });
    const cabDoorPivot = addObj({
      mesh: M.createBox(0.06, 0.88, 0.88, 0.7),
      pos: [cabX - 0.36, 0.52, cabZ],
      material: 'mahogany',
      interactId: 'side_cabinet',
      label: 'Locked Roll-Top Side Cabinet',
      actionHint: 'Open Cabinet',
      glint: true,
    });
    addObj({ mesh: M.createSphere(0.04, 10, 8), pos: [-0.05, 0, -0.32], parent: cabDoorPivot, material: 'brass' });
    addBoxCollider(cabX, cabZ, 0.85, 1.05);

    // --- GRANDFATHER CLOCK (North-East Corner) ---
    const clkX = 2.75, clkZ = -3.45;
    addObj({
      mesh: M.createBox(0.76, 2.65, 0.56, 0.6),
      pos: [clkX, 1.325, clkZ],
      material: 'mahogany',
      interactId: 'grandfather_clock',
      label: 'Meridian Grandfather Clock',
      actionHint: 'Inspect Clock Mechanism',
    });
    // Crown pediment
    addObj({ mesh: M.createBox(0.88, 0.16, 0.64, 0.6), pos: [clkX, 2.70, clkZ], material: 'brass' });
    // Clock Face Dial
    addObj({
      mesh: M.createPlane(0.54, 0.54),
      pos: [clkX, 2.22, clkZ + 0.295],
      material: 'clockFace',
      interactId: 'grandfather_clock',
      label: 'Meridian Grandfather Clock',
      actionHint: 'Set Time & Wind',
      castShadow: false,
    });
    // Swinging 3D Brass Pendulum inside glass alcove
    const pendulumPivot = addObj({
      mesh: M.createBox(0.03, 0.85, 0.02),
      pos: [clkX, 1.55, clkZ + 0.30],
      material: 'brass',
      castShadow: false,
    });
    addObj({
      mesh: M.createCylinder(0.11, 0.11, 0.03, 18),
      pos: [0, -0.44, 0],
      rot: [Math.PI / 2, 0, 0],
      parent: pendulumPivot,
      material: 'brass',
      castShadow: false,
    });
    // Lower Secret Compartment Door (opens when solved!)
    const clkHatch = addObj({
      mesh: M.createBox(0.56, 0.44, 0.05),
      pos: [clkX, 0.42, clkZ + 0.29],
      material: 'antiqueBronze',
      interactId: 'grandfather_clock',
      label: 'Clock Lower Compartment',
      actionHint: 'Inspect Clock',
    });
    addBoxCollider(clkX, clkZ, 0.85, 0.68);

    // --- WEST WALL: THREE FRAMED OIL PAINTINGS & HIDDEN STEEL WALL SAFE ---
    const wallWX = -W / 2 + 0.15;
    // Hidden Steel Wall Safe (recessed behind center Eclipse painting!)
    addObj({
      mesh: M.createBox(0.14, 0.72, 0.72),
      pos: [wallWX + 0.01, 1.75, 0.0],
      material: 'darkIron',
      interactId: 'wall_safe',
      label: 'Hidden Meridian Wall Safe',
      actionHint: 'Examine Vault Dial',
    });
    const safeDoor = addObj({
      mesh: M.createBox(0.07, 0.62, 0.62),
      pos: [wallWX + 0.08, 1.75, 0.0],
      material: 'brushedSteel',
      interactId: 'wall_safe',
      label: 'Hidden Meridian Wall Safe',
      actionHint: 'Enter Combination',
      glint: true,
    });
    addObj({ mesh: M.createTorus(0.11, 0.02, 16, 8), pos: [0.05, 0, 0], rot: [0, 0, Math.PI / 2], parent: safeDoor, material: 'brass' });

    const paintingSpecs = [
      { z: -2.0, mat: 'paintingDawn', id: 'painting_dawn', title: 'Painting: "Dawn over Greenwich (1884)"' },
      { z: 0.0,  mat: 'paintingEclipse', id: 'painting_eclipse', title: 'Painting: "Solar Eclipse (1919)" [Hinged Frame]' },
      { z: 2.0,  mat: 'paintingNocturne', id: 'painting_nocturne', title: 'Painting: "Nocturne at Meridian (1968)"' },
    ];
    let eclipseHinge = null;
    for (const ps of paintingSpecs) {
      const pivot = addObj({
        mesh: M.createBox(0.02, 0.02, 0.02),
        pos: [wallWX + 0.13, 1.75, ps.z - 0.62],
        material: 'brass',
        castShadow: false,
      });
      addObj({
        mesh: M.createFrame(1.12, 0.84, 0.07, 0.06),
        pos: [0, 0, 0.62],
        rot: [0, Math.PI / 2, 0],
        parent: pivot,
        material: 'brass',
        interactId: ps.id,
        label: ps.title,
        actionHint: ps.id === 'painting_eclipse' ? 'Swing Painting Open / Close' : 'Inspect Canvas (Try UV Light!)',
      });
      addObj({
        mesh: M.createPlane(1.12, 0.84),
        pos: [0.035, 0, 0.62],
        rot: [0, Math.PI / 2, 0],
        parent: pivot,
        material: ps.mat,
        interactId: ps.id,
        label: ps.title,
        actionHint: ps.id === 'painting_eclipse' ? 'Swing Frame Aside' : 'Inspect Canvas',
        castShadow: false,
      });
      if (ps.id === 'painting_eclipse') eclipseHinge = pivot;
    }

    // --- GRAND BOOKSHELF (North-West Corner) ---
    const bsX = -2.85, bsZ = -3.65;
    addObj({ mesh: M.createBox(1.85, 2.6, 0.48, 0.6), pos: [bsX, 1.3, bsZ], material: 'mahogany' });
    const bookMats = ['bookCrimson', 'bookNavy', 'bookOlive', 'walnutDesk'];
    for (let shelf = 0; shelf < 4; shelf++) {
      const sy = 0.45 + shelf * 0.56;
      for (let b = 0; b < 9; b++) {
        const bh = 0.28 + ((b * 17 + shelf * 7) % 10) * 0.014;
        addObj({
          mesh: M.createBox(0.14, bh, 0.28),
          pos: [bsX - 0.72 + b * 0.175, sy + bh / 2, bsZ + 0.12],
          rot: [0, 0, b === 8 && shelf === 2 ? -0.18 : 0],
          material: bookMats[(b + shelf) % bookMats.length],
        });
      }
    }
    addBoxCollider(bsX, bsZ, 1.9, 0.58);

    // --- SOUTH WALL: BARRED GOTHIC MOONLIGHT WINDOW ---
    addObj({ mesh: M.createPlane(1.8, 1.4), pos: [0, 2.35, D / 2 - 0.13], rot: [0, Math.PI, 0], material: 'coolGlow', emissiveStrength: 0.9, castShadow: false });
    addObj({ mesh: M.createFrame(1.8, 1.4, 0.12, 0.12), pos: [0, 2.35, D / 2 - 0.14], material: 'darkIron', castShadow: false });
    for (const bx of [-0.45, 0, 0.45]) {
      addObj({ mesh: M.createCylinder(0.025, 0.025, 1.45, 8), pos: [bx, 2.35, D / 2 - 0.18], material: 'darkIron', castShadow: false });
    }

    // --- NORTH WALL: STUDY EXIT DOOR (Clockwork Escapement Door) ---
    addObj({ mesh: M.createFrame(1.38, 2.42, 0.12, 0.22), pos: [0, 1.22, -D / 2 + 0.06], material: 'mahogany', castShadow: false });
    // Glowing threshold behind door (visible once open!)
    addObj({
      mesh: M.createPlane(1.35, 2.40),
      pos: [0, 1.20, -D / 2 - 0.15],
      material: 'coolGlow',
      emissiveStrength: 1.5,
      interactId: 'level1_exit_portal',
      label: 'Corridor to Level 2 — Cryo-Optics Lab',
      actionHint: 'Descend to Level 2',
      castShadow: false,
    });
    const doorPivot = addObj({
      mesh: M.createBox(0.05, 0.05, 0.05),
      pos: [-0.69, 1.22, -D / 2 + 0.05],
      material: 'brass',
      castShadow: false,
    });
    addObj({
      mesh: M.createBox(1.36, 2.40, 0.10, 0.7),
      pos: [0.68, 0, 0],
      parent: doorPivot,
      material: 'mahogany',
      interactId: 'exit_door',
      label: 'Study Exit Door (Escapement Lock)',
      actionHint: 'Inspect Escapement Lock',
    });
    // Brass gear emblem plate on door
    addObj({
      mesh: M.createGear(0.22, 0.04, 12),
      pos: [0.68, 0.05, 0.07],
      rot: [Math.PI / 2, 0, 0],
      parent: doorPivot,
      material: 'brass',
      interactId: 'exit_door',
      label: 'Study Exit Door (Escapement Lock)',
      actionHint: 'Inspect Escapement Lock',
    });

    // --- LIGHTING & FLOATING DUST MOTES ---
    const lights = [
      // 0: Primary shadow-casting chandelier warm amber
      { pos: [0, 3.05, -0.2], color: [1.0, 0.80, 0.52], intensity: 4.8, radius: 11.5 },
      // 1: Fireplace warm flickering orange glow
      { pos: [3.2, 0.65, -0.35], color: [1.0, 0.45, 0.14], intensity: 3.6, radius: 7.5 },
      // 2: Emerald Banker's Lamp warm pool on desk
      { pos: [deskX + 0.45, 1.12, deskZ - 0.05], color: [0.75, 1.0, 0.72], intensity: 2.0, radius: 4.8 },
      // 3: Cool silver moonlight from high gothic window
      { pos: [0, 2.3, 3.5], color: [0.46, 0.66, 1.0], intensity: 2.8, radius: 9.0 },
      // 4: Subtle warm fill near West paintings
      { pos: [-3.1, 2.1, 0], color: [1.0, 0.82, 0.58], intensity: 1.4, radius: 6.0 },
    ];

    const particles = [];
    // Floating golden dust motes
    for (let i = 0; i < 65; i++) {
      particles.push({
        base: [(Math.random() - 0.5) * 6.8, 0.4 + Math.random() * 2.8, (Math.random() - 0.5) * 6.8],
        pos: [0, 0, 0],
        phase: Math.random() * Math.PI * 2,
        speed: 0.35 + Math.random() * 0.45,
        size: 0.025 + Math.random() * 0.028,
        color: i < 18 ? [0.65, 0.82, 1.0, 0.22] : [1.0, 0.85, 0.55, 0.20],
      });
    }
    // Fireplace embers
    const embers = [];
    for (let i = 0; i < 16; i++) {
      const e = {
        pos: [fpX - 0.25, 0.18 + Math.random() * 0.55, fpZ + (Math.random() - 0.5) * 0.8],
        vy: 0.35 + Math.random() * 0.45,
        size: 0.03 + Math.random() * 0.035,
        color: [1.0, 0.52, 0.15, 0.75],
      };
      embers.push(e);
      particles.push(e);
    }

    const animState = {
      paintingAngle: 0,
      safeAngle: 0,
      cabinetSlide: 0,
      doorAngle: 0,
      clockHatchOpen: 0,
    };

    const scene = {
      levelNum: 1,
      title: 'Chapter I — The Horologist\'s Study',
      subtitle: 'Recover the UV lens, awaken the Regulator, and unseal the Escapement Door.',
      objects,
      lights,
      particles,
      beams: [],
      shadowLight: { pos: [0.0, 3.45, 0.1], target: [0.0, 0.0, -0.4], fov: 118 },
      ambientSky: [0.18, 0.15, 0.13],
      ambientGround: [0.07, 0.05, 0.04],
      fogColor: [0.035, 0.028, 0.024],
      fogDensity: 0.042,
      exposure: 1.24,
      bloomStrength: 0.44,
      spawn: {
        pos: [0.2, 1.62, 2.75],
        yaw: 0.15,
        pitch: -0.05,
        colliders,
        roomBounds: { minX: -W / 2 + 0.25, maxX: W / 2 - 0.25, minZ: -D / 2 + 0.25, maxZ: D / 2 - 0.25 },
      },

      syncVisuals() {
        const f = app.state.flags;
        hiddenKeyObj.hidden = !!f.l1_key_taken;
        lampShade.emissiveStrength = f.l1_lamp_focused ? 2.6 : 1.1;
        lights[2].intensity = f.l1_lamp_focused ? 3.8 : 1.6;
        if (f.l1_cabinet_open) {
          cabDoorPivot.label = 'Side Cabinet (Opened)';
          cabDoorPivot.glint = false;
        }
        if (f.l1_safe_solved) {
          safeDoor.label = 'Wall Safe (Unlocked)';
          safeDoor.glint = false;
        }
      },

      update(dt, time) {
        const f = app.state.flags;
        // Chandelier subtle pendulum sway
        chandelierPivot.rot[2] = Math.sin(time * 0.72) * 0.028;
        chandelierPivot.rot[0] = Math.cos(time * 0.51) * 0.018;

        // Fireplace dynamic warm flicker
        lights[1].intensity = 3.2 + Math.sin(time * 9.5) * 0.45 + Math.sin(time * 17.3) * 0.25;

        // Clock pendulum swings smoothly once wound or solved!
        const pendAmp = f.l1_clock_solved ? 0.22 : (f.l1_clock_wound ? 0.14 : 0.02);
        pendulumPivot.rot[2] = Math.sin(time * 3.14) * pendAmp;

        // Smooth mechanical animations
        const targetPaint = f.l1_painting_swung ? -1.42 : 0;
        animState.paintingAngle = Math3D.damp(animState.paintingAngle, targetPaint, 6.5, dt);
        eclipseHinge.rot[1] = animState.paintingAngle;

        const targetSafe = f.l1_safe_solved ? -1.35 : 0;
        animState.safeAngle = Math3D.damp(animState.safeAngle, targetSafe, 5.0, dt);
        safeDoor.rot[1] = animState.safeAngle;

        const targetCab = f.l1_cabinet_open ? 1.25 : 0;
        animState.cabinetSlide = Math3D.damp(animState.cabinetSlide, targetCab, 6.0, dt);
        cabDoorPivot.rot[1] = animState.cabinetSlide;

        const targetHatch = f.l1_clock_solved ? 1.15 : 0;
        animState.clockHatchOpen = Math3D.damp(animState.clockHatchOpen, targetHatch, 6.0, dt);
        clkHatch.rot[0] = animState.clockHatchOpen;

        const targetDoor = f.l1_door_solved ? 1.52 : 0;
        animState.doorAngle = Math3D.damp(animState.doorAngle, targetDoor, 3.6, dt);
        doorPivot.rot[1] = animState.doorAngle;

        // Animate dust motes & fireplace embers
        for (const p of particles) {
          if (p.base) {
            p.pos[0] = p.base[0] + Math.sin(time * p.speed + p.phase) * 0.18;
            p.pos[1] = p.base[1] + Math.cos(time * p.speed * 0.7 + p.phase) * 0.12;
            p.pos[2] = p.base[2] + Math.sin(time * p.speed * 0.5 + p.phase * 1.4) * 0.18;
          } else {
            p.pos[1] += p.vy * dt;
            p.pos[2] += Math.sin(time * 5 + p.pos[1] * 8) * 0.08 * dt;
            if (p.pos[1] > 0.88) {
              p.pos[1] = 0.15;
              p.pos[2] = fpZ + (Math.random() - 0.5) * 0.75;
            }
          }
        }
      },

      interact(obj) {
        const id = obj.interactId;
        const f = app.state.flags;

        if (id === 'hidden_desk_key') {
          if (!f.l1_key_taken) {
            app.state.setFlag('l1_key_taken', true);
            app.state.addItem('desk_key');
            app.sound.playPickup();
            this.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Found Small Brass Key taped beneath the oak desk!', 'success');
          }
        } else if (id === 'side_cabinet') {
          if (f.l1_cabinet_open) {
            PuzzleUI.toast('The Side Cabinet is already empty.', 'info');
            return;
          }
          if (app.state.hasItem('desk_key')) {
            app.state.removeItem('desk_key');
            app.state.setFlag('l1_cabinet_open', true);
            app.state.addItem('uv_lens');
            app.state.addItem('winding_key');
            app.state.addClue('l1_uv_tip', '365nm UV Blacklight Acquired', 'Press [U] anytime to toggle UV Blacklight mode! Sweep UV over paintings, plaques, desk blotter, and inventory items.');
            app.sound.playUnlock();
            this.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Cabinet unlocked! Acquired 365nm UV Lens (Press [U]) & Clock Winding Key!', 'success', 5000);
          } else {
            app.sound.playError();
            PuzzleUI.toast('Locked with a tiny brass keyhole. Check underneath the oak desk (Crouch [C])!', 'warn');
          }
        } else if (id === 'desk_ledger') {
          app.sound.playClick(0.95);
          Level1Puzzles.openLedger(app);
        } else if (id === 'desk_sundial') {
          app.sound.playClick(1.05);
          Level1Puzzles.openSundial(app, this);
        } else if (id === 'mantle_plaque') {
          app.sound.playClick(0.9);
          app.state.addClue('l1_hearth', 'Hearth Mantle Plaque', '"At the Tenth Hour (X = 10), the Pendulum holds the Sanctum\'s breath." Under UV light: ⌛ = 6 (Safe Digit IV).');
          app.updateHUD();
          PuzzleUI.open({
            title: 'Hearth Mantle Brass Plaque',
            subtitle: 'Mounted above the Study fireplace',
            allowUV: true,
            bodyHTML: `
              <div class="plaque-view">
                <p class="engraved-quote">"At the <strong>Tenth Hour (X)</strong>, the Meridian Pendulum holds the Sanctum's breath."</p>
                <div class="uv-hidden-box">
                  <div class="uv-visible-note">Burnished antique brass — subtle residue along lower rim</div>
                  <div class="uv-secret-reveal">
                    <div class="uv-label">365nm PHOSPHOR MARKING</div>
                    <div class="uv-big-symbols">⌛ = 6</div>
                    <div class="uv-sub">SAFE DIGIT IV</div>
                  </div>
                </div>
              </div>
            `,
          });
        } else if (id === 'grandfather_clock') {
          app.sound.playClick(0.95);
          Level1Puzzles.openGrandfatherClock(app, this);
        } else if (id === 'painting_eclipse') {
          const next = !f.l1_painting_swung;
          app.state.setFlag('l1_painting_swung', next);
          app.sound.playGearTurn();
          PuzzleUI.toast(next ? 'The Eclipse painting swings aside on hidden brass hinges, exposing a Wall Safe!' : 'You swing the Eclipse painting closed.', 'info');
        } else if (id === 'painting_dawn' || id === 'painting_nocturne') {
          app.sound.playClick(0.9);
          const isDawn = id === 'painting_dawn';
          if (app.state.uvMode) {
            app.state.addClue(
              isDawn ? 'l1_uv_dawn' : 'l1_uv_nocturne',
              isDawn ? 'UV Clue — Dawn Painting' : 'UV Clue — Nocturne Painting',
              isDawn ? 'UV Phosphor reveals: ☀ = 3 (Safe Digit I)' : 'UV Phosphor reveals: ☾ = 8 (Safe Digit II)'
            );
            app.updateHUD();
          }
          PuzzleUI.open({
            title: isDawn ? 'Oil Painting: "Dawn over Greenwich — 1884"' : 'Oil Painting: "Nocturne at Meridian — 1968"',
            subtitle: 'Gilded canvas on the West gallery wall',
            allowUV: true,
            bodyHTML: `
              <div class="plaque-view">
                <p class="engraved-quote">${isDawn
                  ? 'Three golden sunbeams rise over the Royal Observatory at Greenwich.'
                  : 'A silver crescent moon hangs above the Meridian spires amidst quiet stars.'}</p>
                <div class="uv-hidden-box">
                  <div class="uv-visible-note">Varnished oil pigment — try toggling UV 365nm light above</div>
                  <div class="uv-secret-reveal">
                    <div class="uv-label">365nm PHOSPHOR REVEAL</div>
                    <div class="uv-big-symbols">${isDawn ? '☀ = 3' : '☾ = 8'}</div>
                    <div class="uv-sub">${isDawn ? 'SAFE DIGIT I' : 'SAFE DIGIT II'}</div>
                  </div>
                </div>
              </div>
            `,
          });
        } else if (id === 'wall_safe') {
          if (!f.l1_painting_swung) {
            PuzzleUI.toast('Swing the Eclipse painting aside first to reach the Wall Safe!', 'info');
            return;
          }
          app.sound.playClick(1.0);
          Level1Puzzles.openWallSafe(app, this);
        } else if (id === 'exit_door') {
          if (f.l1_door_solved) {
            app.transitionToLevel(2);
          } else {
            app.sound.playClick(0.95);
            Level1Puzzles.openEscapementDoor(app, this);
          }
        } else if (id === 'level1_exit_portal') {
          if (f.l1_door_solved) {
            app.transitionToLevel(2);
          }
        }
      },
    };

    scene.syncVisuals();
    return scene;
  }

  global.buildLevel1 = buildLevel1;
})(typeof window !== 'undefined' ? window : globalThis);
