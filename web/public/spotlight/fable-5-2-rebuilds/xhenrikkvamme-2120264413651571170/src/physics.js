/* ==========================================================================
   AETHER — Symplectic N-Body Physics & Astrophysical Catalog Engine
   ========================================================================== */

window.AetherPhysics = (function () {
  'use strict';

  const { Vec3, clamp } = window.AetherMath;

  // Gravitational constant in simulation units (tuned for visually majestic orbits)
  const G = 0.042;
  const SOFTENING_SQ = 0.25;
  const TRAIL_LENGTH = 160;

  function makeTrail(pos) {
    const arr = new Float32Array(TRAIL_LENGTH * 3);
    for (let i = 0; i < TRAIL_LENGTH; i++) {
      arr[i * 3] = pos[0];
      arr[i * 3 + 1] = pos[1];
      arr[i * 3 + 2] = pos[2];
    }
    return arr;
  }

  function createSimulation() {
    const state = {
      simTime: 0,
      timeScale: 1.0,
      paused: false,
      bodies: [],
      rogueCounter: 0,

      // Supernova remnant event state
      supernova: {
        active: false,
        age: 0,
        pos: [0, 0, 0],
        maxRadius: 22,
        flash: 0,
      },

      // Galactic Merger (Andromeda encounter) state
      merger: {
        active: false,
        progress: 0,
      },

      // Big Bang cosmic timeline state (0.0 -> 1.0 representing 0 -> 13.8 Gyr)
      bigBang: {
        epoch: 0.0,
        autoAdvance: true,
      },

      // Momentary impact / detonation flash for HDR post-processing
      screenFlash: 0,
    };

    function createInitialBodies() {
      const bodies = [];
      const starMass = 1200.0;

      // Central G2V Star — Helios
      const helios = {
        id: 'helios',
        name: 'Helios',
        category: 'G2V MAIN-SEQUENCE STAR',
        desc: 'Luminous hydrogen-fusing star anchoring the local planetary system. Boiling photospheric convection cells drive coronal streamers and solar wind.',
        isStar: true,
        starTemp: 1.0,
        planetType: -1,
        mass: starMass,
        radius: 3.1,
        pos: [0, 0, 0],
        vel: [0, 0, 0],
        acc: [0, 0, 0],
        rotY: 0,
        rotSpeed: 0.12,
        tiltZ: 0.05,
        colorHex: '#ffcf78',
        trailColor: [1.0, 0.82, 0.45],
        atmoColor: [1.5, 0.86, 0.36],
        hasRings: false,
        isComet: false,
        trail: makeTrail([0, 0, 0]),
        trailHead: 0,
        trailCount: 1,
        trailTimer: 0,
        telemetry: {
          Mass: '1.00 M☉',
          Radius: '696,340 km',
          'Surface Temp': '5,778 K',
          Luminosity: '3.83 × 10²⁶ W',
          'Spectral Class': 'G2V',
          Age: '4.60 Gyr',
        },
      };
      bodies.push(helios);

      // Helper to add a circular/elliptical orbiting planet with exact Keplerian initial speed
      function addOrbitBody(cfg) {
        const ang = cfg.angle;
        const r = cfg.orbitR;
        const ecc = cfg.ecc || 0;
        const inc = cfg.inclination || 0;

        const parent = cfg.parentId ? bodies.find((b) => b.id === cfg.parentId) : helios;
        const mu = G * parent.mass;
        // Vis-viva speed at periapsis or apoapsis: v = sqrt(mu * (1 + ecc) / r)
        const vMag = Math.sqrt((mu * (1.0 - ecc)) / r);

        const localPos = [
          Math.cos(ang) * r,
          Math.sin(ang) * r * Math.sin(inc),
          Math.sin(ang) * r * Math.cos(inc),
        ];
        const localVel = [
          -Math.sin(ang) * vMag,
          Math.cos(ang) * vMag * Math.sin(inc),
          Math.cos(ang) * vMag * Math.cos(inc),
        ];

        const pos = Vec3.add(parent.pos, localPos);
        const vel = Vec3.add(parent.vel, localVel);

        const body = {
          id: cfg.id,
          name: cfg.name,
          category: cfg.category,
          desc: cfg.desc,
          isStar: !!cfg.isStar,
          starTemp: cfg.starTemp ?? 1.0,
          planetType: cfg.planetType,
          mass: cfg.mass,
          radius: cfg.radius,
          pos,
          vel,
          acc: [0, 0, 0],
          rotY: cfg.rotY || 0,
          rotSpeed: cfg.rotSpeed || 0.35,
          tiltZ: cfg.tiltZ || 0.08,
          colorHex: cfg.colorHex,
          trailColor: cfg.trailColor,
          atmoColor: cfg.atmoColor,
          atmoIntensity: cfg.atmoIntensity ?? 0.85,
          hasRings: !!cfg.hasRings,
          ringInner: cfg.ringInner || 0,
          ringOuter: cfg.ringOuter || 0,
          isComet: !!cfg.isComet,
          isMoon: !!cfg.parentId,
          parentId: cfg.parentId || null,
          trail: makeTrail(pos),
          trailHead: 0,
          trailCount: 1,
          trailTimer: 0,
          telemetry: cfg.telemetry,
        };
        bodies.push(body);
        return body;
      }

      // 1. Pyros — Tidally heated Molten Volcanic World
      addOrbitBody({
        id: 'pyros',
        name: 'Pyros',
        category: 'VOLCANIC TERRESTRIAL',
        desc: 'Ultra-short-period rocky world locked in fierce tidal heating. Fractured basaltic plates glow with incandescent silicate magma oceans.',
        planetType: 0,
        mass: 0.45,
        radius: 0.72,
        orbitR: 8.8,
        angle: 0.85,
        inclination: 0.04,
        rotSpeed: 0.28,
        tiltZ: 0.06,
        colorHex: '#ff7340',
        trailColor: [1.0, 0.42, 0.2],
        atmoColor: [1.3, 0.45, 0.16],
        atmoIntensity: 0.65,
        telemetry: {
          Mass: '0.68 M⊕',
          Radius: '5,420 km',
          'Surface Temp': '1,640 K',
          'Semi-Major Axis': '0.34 AU',
          Atmosphere: 'SO₂ / Silicate Vapor',
          Gravity: '8.7 m/s²',
        },
      });

      // 2. Gaia Prime — Habitable Oceanic Biosphere with Nightside City Lights
      addOrbitBody({
        id: 'gaia',
        name: 'Gaia Prime',
        category: 'TERRAN BIOSPHERE',
        desc: 'Temperate oceanic world situated in the circumstellar habitable zone, featuring dynamic cloud circulation, liquid seas, and nocturnal city grids.',
        planetType: 1,
        mass: 1.4,
        radius: 1.12,
        orbitR: 15.6,
        angle: 2.35,
        inclination: 0.015,
        rotSpeed: 0.42,
        tiltZ: 0.34,
        colorHex: '#4bc6ff',
        trailColor: [0.30, 0.76, 1.0],
        atmoColor: [0.28, 0.68, 1.38],
        atmoIntensity: 1.05,
        telemetry: {
          Mass: '1.00 M⊕',
          Radius: '6,371 km',
          'Surface Temp': '288 K',
          'Semi-Major Axis': '1.00 AU',
          Atmosphere: '78% N₂, 21% O₂',
          Hydrosphere: '71% Liquid H₂O',
        },
      });

      // 2b. Selene — Moon orbiting Gaia Prime
      addOrbitBody({
        id: 'selene',
        name: 'Selene',
        category: 'NATURAL SATELLITE',
        desc: 'Synchronous silicate moon stabilizing Gaia Prime’s axial obliquity and driving global oceanic tides.',
        planetType: 5,
        parentId: 'gaia',
        mass: 0.02,
        radius: 0.30,
        orbitR: 2.55,
        angle: 1.1,
        inclination: 0.08,
        rotSpeed: 0.16,
        tiltZ: 0.04,
        colorHex: '#c6cddb',
        trailColor: [0.7, 0.76, 0.86],
        atmoColor: [0.4, 0.45, 0.55],
        atmoIntensity: 0.0,
        telemetry: {
          Mass: '0.012 M⊕',
          Radius: '1,737 km',
          'Surface Temp': '220 K',
          'Orbital Radius': '384,400 km',
          Atmosphere: 'Exosphere Trace',
          Gravity: '1.62 m/s²',
        },
      });

      // 3. Ares — Rusty Canyon Desert World
      addOrbitBody({
        id: 'ares',
        name: 'Ares',
        category: 'ARID TERRESTRIAL',
        desc: 'Iron-oxide desert planet scarred by tectonic rift valleys, ancient dry riverbeds, and seasonal carbon-dioxide polar ice caps.',
        planetType: 4,
        mass: 0.55,
        radius: 0.82,
        orbitR: 22.0,
        angle: 4.55,
        inclination: -0.025,
        rotSpeed: 0.38,
        tiltZ: 0.42,
        colorHex: '#e87e4d',
        trailColor: [0.92, 0.48, 0.28],
        atmoColor: [1.05, 0.54, 0.28],
        atmoIntensity: 0.52,
        telemetry: {
          Mass: '0.11 M⊕',
          Radius: '3,390 km',
          'Surface Temp': '210 K',
          'Semi-Major Axis': '1.52 AU',
          Atmosphere: '95% CO₂ (6 mbar)',
          Gravity: '3.72 m/s²',
        },
      });

      // 4. Aurelia Major — Majestic Ringed Gas Giant
      addOrbitBody({
        id: 'aurelia',
        name: 'Aurelia Major',
        category: 'RINGED GAS GIANT',
        desc: 'Colossal hydrogen-helium giant shepherding an intricate crystalline ice ring system with Cassini divisions and turbulent supersonic jet streams.',
        planetType: 2,
        mass: 18.0,
        radius: 2.35,
        orbitR: 36.2,
        angle: 0.35,
        inclination: 0.02,
        rotSpeed: 0.62,
        tiltZ: 0.41,
        hasRings: true,
        ringInner: 3.15,
        ringOuter: 5.95,
        colorHex: '#f3cb8b',
        trailColor: [0.95, 0.78, 0.50],
        atmoColor: [0.96, 0.78, 0.54],
        atmoIntensity: 0.65,
        telemetry: {
          Mass: '95.2 M⊕',
          Radius: '58,232 km',
          'Cloud-Top Temp': '134 K',
          'Semi-Major Axis': '5.20 AU',
          'Ring Span': '282,000 km',
          Composition: '96% H₂, 3.2% He',
        },
      });

      // 4b. Europa-IX — Icy Ocean Moon orbiting Aurelia Major
      addOrbitBody({
        id: 'europa',
        name: 'Europa-IX',
        category: 'CRYO-OCEAN MOON',
        desc: 'Subsurface-ocean ice moon laced with reddish-cyan tectonic ridges flexed by Aurelia Major’s powerful gravitational tides.',
        planetType: 3,
        parentId: 'aurelia',
        mass: 0.03,
        radius: 0.44,
        orbitR: 7.4,
        angle: 3.2,
        inclination: 0.05,
        rotSpeed: 0.22,
        tiltZ: 0.02,
        colorHex: '#92dcff',
        trailColor: [0.55, 0.85, 1.0],
        atmoColor: [0.42, 0.82, 1.2],
        atmoIntensity: 0.38,
        telemetry: {
          Mass: '0.008 M⊕',
          Radius: '1,560 km',
          'Surface Temp': '102 K',
          'Ocean Depth': '~100 km Subsurface',
          'Surface Crust': 'Water Ice Shell',
          Gravity: '1.31 m/s²',
        },
      });

      // 5. Glacies — Distant Cryo-Ice Exoplanet
      addOrbitBody({
        id: 'glacies',
        name: 'Glacies',
        category: 'ICE GIANT / CRYO WORLD',
        desc: 'Distant azure-frosted outer world encased in nitrogen-methane glaciers with faint cryovolcanic plumes illuminated by distant starlight.',
        planetType: 3,
        mass: 5.2,
        radius: 1.48,
        orbitR: 50.5,
        angle: 3.65,
        inclination: -0.04,
        rotSpeed: 0.48,
        tiltZ: 0.52,
        colorHex: '#63d2ff',
        trailColor: [0.36, 0.80, 1.0],
        atmoColor: [0.34, 0.82, 1.32],
        atmoIntensity: 0.88,
        telemetry: {
          Mass: '14.5 M⊕',
          Radius: '24,622 km',
          'Surface Temp': '72 K',
          'Semi-Major Axis': '19.2 AU',
          Atmosphere: 'H₂ / He / CH₄',
          'Wind Speed': '1,800 km/h',
        },
      });

      // 6. Halley-V — High-Eccentricity Comet with Anti-Solar Ion Tail
      addOrbitBody({
        id: 'halley',
        name: 'C/2026 Halley-V',
        category: 'PERIODIC COMET',
        desc: 'Volatile-rich icy nucleus diving on an eccentric orbit toward Helios, venting a straight sapphire solar-wind plasma tail and curved dust plume.',
        planetType: 5,
        isComet: true,
        mass: 0.002,
        radius: 0.28,
        orbitR: 46.0,
        ecc: 0.58,
        angle: 1.55,
        inclination: 0.22,
        rotSpeed: 0.9,
        tiltZ: 0.1,
        colorHex: '#7ef3ff',
        trailColor: [0.42, 0.92, 1.0],
        atmoColor: [0.45, 0.95, 1.35],
        atmoIntensity: 1.15,
        telemetry: {
          'Nucleus Diameter': '14.2 km',
          Eccentricity: '0.58',
          Perihelion: '0.59 AU',
          Aphelion: '18.4 AU',
          'Ion Tail': 'CO⁺ / H₂O⁺ Plasma',
          Composition: 'Water Ice & Silicates',
        },
      });

      // Zero out net linear momentum of the system so center of mass stays pinned at origin
      let totalPx = 0, totalPy = 0, totalPz = 0;
      for (let i = 1; i < bodies.length; i++) {
        totalPx += bodies[i].vel[0] * bodies[i].mass;
        totalPy += bodies[i].vel[1] * bodies[i].mass;
        totalPz += bodies[i].vel[2] * bodies[i].mass;
      }
      helios.vel[0] = -totalPx / helios.mass;
      helios.vel[1] = -totalPy / helios.mass;
      helios.vel[2] = -totalPz / helios.mass;

      // Compute initial accelerations for Velocity Verlet
      computeAccelerations(bodies);
      return bodies;
    }

    function computeAccelerations(bodies) {
      const n = bodies.length;
      for (let i = 0; i < n; i++) {
        bodies[i].acc[0] = 0;
        bodies[i].acc[1] = 0;
        bodies[i].acc[2] = 0;
      }

      for (let i = 0; i < n; i++) {
        const bi = bodies[i];
        for (let j = i + 1; j < n; j++) {
          const bj = bodies[j];
          const dx = bj.pos[0] - bi.pos[0];
          const dy = bj.pos[1] - bi.pos[1];
          const dz = bj.pos[2] - bi.pos[2];
          const distSq = dx * dx + dy * dy + dz * dz + SOFTENING_SQ;
          const invDist = 1.0 / Math.sqrt(distSq);
          const invDist3 = invDist * invDist * invDist;

          const f = G * invDist3;
          const fi = f * bj.mass;
          const fj = f * bi.mass;

          bi.acc[0] += dx * fi;
          bi.acc[1] += dy * fi;
          bi.acc[2] += dz * fi;

          bj.acc[0] -= dx * fj;
          bj.acc[1] -= dy * fj;
          bj.acc[2] -= dz * fj;
        }
      }
    }

    function reset() {
      state.simTime = 0;
      state.bodies = createInitialBodies();
      state.rogueCounter = 0;
      state.supernova.active = false;
      state.supernova.age = 0;
      state.supernova.flash = 0;
      state.merger.active = false;
      state.merger.progress = 0;
      state.screenFlash = 0;
    }

    function launchRogue(type) {
      state.rogueCounter += 1;
      const idx = state.rogueCounter;
      const entryAngle = (idx * 1.9 + state.simTime * 0.4) % (Math.PI * 2);
      const dist = 54.0;
      const pos = [
        Math.cos(entryAngle) * dist,
        (idx % 2 === 0 ? 1 : -1) * 3.8,
        Math.sin(entryAngle) * dist,
      ];

      // Aim grazing past the inner system so gravitational slingshot & perturbations are dramatic!
      const aimOffset = 10.5;
      const target = [
        -Math.sin(entryAngle) * aimOffset,
        0,
        Math.cos(entryAngle) * aimOffset,
      ];
      const dir = Vec3.normalize(Vec3.sub(target, pos));

      let cfg;
      if (type === 'blackhole') {
        cfg = {
          name: `Rogue Singularity #${idx}`,
          category: 'STELLAR-MASS BLACK HOLE',
          desc: 'Wandering collapsed stellar remnant slicing through the system, deeply warping spacetime curvature and violently slingshotting nearby worlds.',
          isStar: false,
          planetType: 6,
          mass: 950.0,
          radius: 1.15,
          speed: 1.45,
          colorHex: '#c084ff',
          trailColor: [0.76, 0.45, 1.4],
          atmoColor: [0.68, 0.52, 1.5],
          telemetry: {
            Mass: '1.80 M☉',
            'Event Horizon': '5.3 km',
            Category: 'Rogue Black Hole',
            Trajectory: 'Hyperbolic Encounter',
          },
        };
      } else if (type === 'star') {
        cfg = {
          name: `Rogue Red Dwarf #${idx}`,
          category: 'M-CLASS INTRUDER STAR',
          desc: 'Cool crimson M-dwarf star executing a close stellar flyby, perturbing planetary orbits via mutual gravitational exchange.',
          isStar: true,
          starTemp: 0.2,
          planetType: -1,
          mass: 480.0,
          radius: 1.75,
          speed: 1.32,
          colorHex: '#ff6438',
          trailColor: [1.35, 0.36, 0.16],
          atmoColor: [1.5, 0.35, 0.12],
          telemetry: {
            Mass: '0.40 M☉',
            'Surface Temp': '3,100 K',
            'Spectral Class': 'M4V',
            Trajectory: 'Stellar Flyby',
          },
        };
      } else if (type === 'comet') {
        cfg = {
          name: `Interstellar Comet #${idx}`,
          category: 'HYPERBOLIC VISITOR',
          desc: 'Extrasolar icy comet plunging through the planetary plane on an unbound hyperbolic trajectory with a blazing anti-solar plasma tail.',
          isStar: false,
          isComet: true,
          planetType: 5,
          mass: 0.05,
          radius: 0.35,
          speed: 2.05,
          colorHex: '#63f5ff',
          trailColor: [0.35, 0.95, 1.2],
          atmoColor: [0.45, 0.95, 1.4],
          telemetry: {
            Mass: '10¹⁴ kg',
            Eccentricity: '1.34 (Hyperbolic)',
            Origin: 'Interstellar Medium',
            'Ion Tail': 'Active Outgassing',
          },
        };
      } else {
        cfg = {
          name: `Rogue Giant #${idx}`,
          category: 'FREE-FLOATING GAS GIANT',
          desc: 'Orphaned super-Jupiter ejected from a distant stellar nursery, entering Helios’s gravitational well and disturbing inner planetary resonances.',
          isStar: false,
          planetType: 2,
          mass: 42.0,
          radius: 1.85,
          speed: 1.28,
          colorHex: '#ffae64',
          trailColor: [1.1, 0.66, 0.32],
          atmoColor: [1.1, 0.65, 0.38],
          telemetry: {
            Mass: '3.0 M♃',
            Radius: '76,500 km',
            Category: 'Rogue Planet',
            Trajectory: 'Perturbing Flyby',
          },
        };
      }

      const body = {
        id: `rogue-${idx}`,
        name: cfg.name,
        category: cfg.category,
        desc: cfg.desc,
        isStar: cfg.isStar,
        starTemp: cfg.starTemp ?? 1.0,
        planetType: cfg.planetType,
        mass: cfg.mass,
        radius: cfg.radius,
        pos,
        vel: Vec3.scale(dir, cfg.speed),
        acc: [0, 0, 0],
        rotY: 0,
        rotSpeed: 0.55,
        tiltZ: 0.18,
        colorHex: cfg.colorHex,
        trailColor: cfg.trailColor,
        atmoColor: cfg.atmoColor,
        atmoIntensity: 0.95,
        hasRings: false,
        isComet: !!cfg.isComet,
        isRogue: true,
        trail: makeTrail(pos),
        trailHead: 0,
        trailCount: 1,
        trailTimer: 0,
        telemetry: cfg.telemetry,
      };

      state.bodies.push(body);
      computeAccelerations(state.bodies);
      return body;
    }

    function triggerSupernova(pos, maxRadius) {
      state.supernova.active = true;
      state.supernova.age = 0.0;
      state.supernova.pos = pos ? [...pos] : [18, 2.5, -14];
      state.supernova.maxRadius = maxRadius || 24.0;
      state.supernova.flash = 1.0;
      state.screenFlash = Math.max(state.screenFlash, 0.95);
    }

    function toggleMerger() {
      state.merger.active = !state.merger.active;
      if (state.merger.active && state.merger.progress > 0.96) {
        state.merger.progress = 0.0;
      }
      return state.merger.active;
    }

    function step(dtReal, currentScene) {
      // Decay screen flash smoothly regardless of pause
      state.screenFlash = Math.max(0, state.screenFlash - dtReal * 1.45);

      if (state.paused) return;

      const dtScaled = dtReal * state.timeScale;
      state.simTime += dtScaled;

      // 1. Symplectic Velocity Verlet N-Body Step (4 substeps for orbital accuracy)
      const substeps = 4;
      const h = (dtScaled * 1.15) / substeps;
      const bodies = state.bodies;

      if (Math.abs(h) > 1e-6) {
        for (let s = 0; s < substeps; s++) {
          const n = bodies.length;
          // Drift + half kick
          for (let i = 0; i < n; i++) {
            const b = bodies[i];
            b.vel[0] += 0.5 * b.acc[0] * h;
            b.vel[1] += 0.5 * b.acc[1] * h;
            b.vel[2] += 0.5 * b.acc[2] * h;

            b.pos[0] += b.vel[0] * h;
            b.pos[1] += b.vel[1] * h;
            b.pos[2] += b.vel[2] * h;
          }

          // Recompute gravity at new positions
          computeAccelerations(bodies);

          // Second half kick
          for (let i = 0; i < n; i++) {
            const b = bodies[i];
            b.vel[0] += 0.5 * b.acc[0] * h;
            b.vel[1] += 0.5 * b.acc[1] * h;
            b.vel[2] += 0.5 * b.acc[2] * h;
          }
        }

        // Check for dramatic collisions (only involving rogue bodies so default system stays intact)
        for (let i = bodies.length - 1; i >= 0; i--) {
          const bi = bodies[i];
          if (!bi.isRogue) continue;
          // Remove rogue bodies if ejected very far away
          if (Vec3.length(bi.pos) > 220) {
            bodies.splice(i, 1);
            continue;
          }
          for (let j = 0; j < bodies.length; j++) {
            if (i === j) continue;
            const bj = bodies[j];
            const dist = Vec3.length(Vec3.sub(bi.pos, bj.pos));
            if (dist < (bi.radius + bj.radius) * 0.78) {
              // Absorbed collision with bright shockwave flash!
              triggerSupernova(bi.pos, Math.max(8, (bi.radius + bj.radius) * 5.0));
              if (bi.mass <= bj.mass) {
                bj.mass += bi.mass * 0.6;
                bodies.splice(i, 1);
                break;
              }
            }
          }
        }
      }

      // Spin bodies & append orbital trail ring buffers
      for (let i = 0; i < bodies.length; i++) {
        const b = bodies[i];
        b.rotY += b.rotSpeed * dtScaled;
        b.trailTimer += Math.abs(dtScaled);
        if (b.trailTimer >= 0.085) {
          b.trailTimer = 0;
          b.trailHead = (b.trailHead + 1) % TRAIL_LENGTH;
          const idx = b.trailHead * 3;
          b.trail[idx] = b.pos[0];
          b.trail[idx + 1] = b.pos[1];
          b.trail[idx + 2] = b.pos[2];
          if (b.trailCount < TRAIL_LENGTH) b.trailCount += 1;
        }
      }

      // 2. Update Supernova expansion
      if (state.supernova.active) {
        state.supernova.age += Math.abs(dtReal) * (0.095 + 0.04 * Math.abs(state.timeScale));
        state.supernova.flash = Math.max(0, 1.0 - state.supernova.age * 7.5);
        if (state.supernova.age >= 1.0) {
          state.supernova.active = false;
        }
      }

      // 3. Update Galactic Merger progress
      if (state.merger.active) {
        state.merger.progress = clamp(state.merger.progress + dtScaled * 0.042, 0.0, 1.0);
      } else if (state.merger.progress > 0.0) {
        state.merger.progress = clamp(state.merger.progress - dtReal * 0.35, 0.0, 1.0);
      }

      // 4. Update Big Bang epoch timeline when active
      if (currentScene === 'bigbang' && state.bigBang.autoAdvance) {
        state.bigBang.epoch += dtScaled * 0.036;
        if (state.bigBang.epoch > 1.0) state.bigBang.epoch = 0.0;
        if (state.bigBang.epoch < 0.0) state.bigBang.epoch = 1.0;
      }
    }

    // Scene landmarks for non-planetary scales so every scene has inspectable telemetry!
    const sceneLandmarks = {
      blackhole: [
        {
          id: 'gargantua',
          name: 'Sagittarius A* / Gargantua',
          category: 'SUPERMASSIVE KERR BLACK HOLE',
          pos: [0, 0, 0],
          radius: 2.2,
          colorHex: '#ffbe66',
          desc: 'Rapidly spinning supermassive singularity curving spacetime into a luminous photon ring. Relativistic Doppler beaming brightens plasma approaching the observer.',
          telemetry: {
            Mass: '4.3 × 10⁶ M☉',
            'Schwarzschild Rₛ': '12.7 × 10⁶ km',
            'Spin Parameter a*': '0.94 c',
            'Disk Peak Temp': '1.2 × 10⁷ K',
            'Photon Sphere': '1.50 Rₛ',
            ISCO: '2.35 Rₛ',
          },
        },
      ],
      nebula: [
        {
          id: 'carina-core',
          name: 'Trumpler OB Protocluster',
          category: 'IONIZING O-STAR NURSERY',
          pos: [0.35, 0.25, 0.1],
          radius: 1.8,
          colorHex: '#7ad8ff',
          desc: 'Cluster of blazing newborn O-type supergiants sculpting dense molecular hydrogen pillars via intense ultraviolet radiation pressure.',
          telemetry: {
            Span: '18.4 Light-Years',
            'Gas Mass': '~4,200 M☉',
            'Emission Lines': 'H-α / [O III] / [S II]',
            'Core Temp': '38,000 K',
            'Star Formation': 'Active Collapse',
            Distance: '7,500 ly',
          },
        },
      ],
      galaxy: [
        {
          id: 'gal-core',
          name: 'Aurelia Galactic Bulge',
          category: 'BARRED SPIRAL GALAXY (SBbc)',
          pos: [0, 0, 0],
          radius: 4.5,
          colorHex: '#ffd796',
          desc: 'Dense central bar of ancient population-II yellow and red giant stars surrounded by four logarithmic star-forming spiral arms and dark interstellar dust lanes.',
          telemetry: {
            Diameter: '105,700 ly',
            'Stellar Count': '~2.5 × 10¹¹ Stars',
            'Total Mass': '1.5 × 10¹² M☉',
            'Rotation Speed': '230 km/s',
            'Simulated Stars': '120,000 GPU',
            Morphology: 'SBbc Barred Spiral',
          },
        },
      ],
      cosmicweb: [
        {
          id: 'laniakea',
          name: 'Laniakea Supercluster',
          category: 'COSMIC FILAMENT NODE',
          pos: [0, 0, 0],
          radius: 8.0,
          colorHex: '#a3b8ff',
          desc: 'Gravitational watershed spanning 520 million light-years where 100,000 galaxies stream along dark-matter filaments toward the Great Attractor.',
          telemetry: {
            Span: '160 Mpc (520 Mly)',
            'Galaxy Count': '~100,000 Galaxies',
            'Total Mass': '10¹⁷ M☉',
            'Dark Matter': '84.5% Mass Fraction',
            'Hubble Constant': '67.4 km/s/Mpc',
            Structure: 'Voronoi Filament Web',
          },
        },
        {
          id: 'shapley',
          name: 'Shapley Attractor',
          category: 'MASSIVE SUPERCLUSTER',
          pos: [38, 12, -26],
          radius: 7.0,
          colorHex: '#ffba72',
          desc: 'One of the densest concentrations of galaxies in the observable neighborhood, exerting measurable bulk-flow pull across hundreds of megaparsecs.',
          telemetry: {
            Distance: '200 Mpc (650 Mly)',
            Mass: '10¹⁶ M☉',
            Redshift: 'z ≈ 0.048',
            'Richness Class': 'Extreme Supercluster',
          },
        },
        {
          id: 'bootes',
          name: 'Boötes Great Void',
          category: 'COSMIC SUPERVOID',
          pos: [-36, -10, 28],
          radius: 9.0,
          colorHex: '#7d8eff',
          desc: 'Vast spherical under-density nearly devoid of luminous galaxies, expanding slightly faster than surrounding filamentary walls under dark energy.',
          telemetry: {
            Diameter: '101 Mpc (330 Mly)',
            'Known Galaxies': '~60',
            'Density Contrast': 'δ ≈ -0.85',
            'Dominant Force': 'Dark Energy (Λ)',
          },
        },
      ],
      bigbang: [
        {
          id: 'horizon',
          name: 'Observable Cosmological Horizon',
          category: 'ΛCDM COSMIC EVOLUTION',
          pos: [0, 0, 0],
          radius: 4.0,
          colorHex: '#ffbe66',
          desc: 'Spacetime evolution from the incandescent Planck singularity through Inflation, Recombination (CMB), Population III Cosmic Dawn, and modern dark-energy expansion.',
          telemetry: {
            'Present Age': '13.797 Gyr',
            'CMB Temp Today': '2.725 K',
            'Dark Energy (Ω_Λ)': '68.5%',
            'Dark Matter (Ω_c)': '26.5%',
            'Baryonic Matter': '4.9%',
            'Comoving Radius': '46.5 Gly',
          },
        },
      ],
    };

    reset();

    return {
      state,
      TRAIL_LENGTH,
      reset,
      step,
      launchRogue,
      triggerSupernova,
      toggleMerger,
      sceneLandmarks,
    };
  }

  return { createSimulation };
})();
