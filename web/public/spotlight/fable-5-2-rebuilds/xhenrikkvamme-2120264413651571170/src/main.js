/* ==========================================================================
   AETHER — Main Simulation Director, Camera Dynamics & Public API
   ========================================================================== */

(function () {
  'use strict';

  const { damp, clamp } = window.AetherMath;
  const { createSimulation } = window.AetherPhysics;
  const { createRenderer } = window.AetherRenderer;
  const { createAudioEngine } = window.AetherAudio;
  const { createUI, SCENE_META } = window.AetherUI;

  const canvas = document.getElementById('universe-canvas');
  const fallback = document.getElementById('webgl-fallback');

  const renderer = createRenderer(canvas);
  if (!renderer) {
    fallback.classList.remove('hidden');
    return;
  }

  const sim = createSimulation();
  const audio = createAudioEngine();

  // Application State
  const app = {
    sim,
    audio,
    renderer,
    sceneId: 'system',
    selectedId: null,
    trackingId: null,
    tourActive: false,
    tourIndex: 0,
    tourTimer: 0,
    warpAmount: 0,

    options: {
      showGrid: true,
      showTrails: true,
      showLabels: true,
      enableBloom: true,
      exposure: 1.12,
    },

    // Smooth Inertial Spherical Orbit Camera
    cam: {
      yaw: 0.62,
      pitch: 0.34,
      dist: 46.0,
      target: [2, -0.8, 0],
      goalYaw: 0.62,
      goalPitch: 0.34,
      goalDist: 46.0,
      goalTarget: [2, -0.8, 0],
      pos: [0, 15, 45],
      forward: [0, 0, -1],
      right: [1, 0, 0],
      up: [0, 1, 0],
      tanHalfFov: 0.445,
      aspect: 1.6,
      viewProj: null,
    },

    goToScene(sceneId, animateWarp = true) {
      if (!SCENE_META[sceneId]) return;
      const meta = SCENE_META[sceneId];
      app.sceneId = sceneId;
      app.trackingId = null;
      ui.openInspector(null);
      ui.syncDock(sceneId);

      app.cam.goalYaw = meta.defaultCam.yaw;
      app.cam.goalPitch = meta.defaultCam.pitch;
      app.cam.goalDist = meta.defaultCam.dist;
      app.cam.goalTarget = [...meta.defaultCam.target];

      if (sceneId === 'bigbang') {
        sim.state.bigBang.autoAdvance = true;
      }

      if (animateWarp) {
        app.warpAmount = 1.0;
        audio.playWarpChime();
        ui.showToast(`WARP COMPLETE // ${meta.title}`);
      } else {
        // Snap immediately when requested programmatically
        app.cam.yaw = app.cam.goalYaw;
        app.cam.pitch = app.cam.goalPitch;
        app.cam.dist = app.cam.goalDist;
        app.cam.target = [...app.cam.goalTarget];
        app.warpAmount = 0.0;
      }
    },

    setTour(active) {
      app.tourActive = active;
      if (active) {
        app.tourIndex = 0;
        app.tourTimer = 0;
        ui.showToast('CINEMATIC AUTO-TOUR // ENGAGED');
      } else {
        ui.showToast('AUTO-TOUR // MANUAL CONTROL');
      }
    },

    triggerSupernovaEvent() {
      let pos = [18, 2.2, -13];
      let maxR = 24;
      if (app.sceneId === 'galaxy') {
        pos = [14, 1.0, -8];
        maxR = 16;
      } else if (app.sceneId === 'cosmicweb') {
        pos = [16, 4.0, -12];
        maxR = 32;
      } else if (app.sceneId === 'blackhole' || app.sceneId === 'nebula' || app.sceneId === 'bigbang') {
        app.goToScene('system', false);
      }
      sim.triggerSupernova(pos, maxR);
      audio.playSupernovaBoom();
      ui.showToast('CORE-COLLAPSE SUPERNOVA DETONATED');
    },

    launchRogueEvent(type) {
      if (app.sceneId !== 'system') {
        app.goToScene('system', false);
      }
      const rogue = sim.launchRogue(type);
      ui.openInspector(rogue);
      ui.showToast(`INJECTED // ${rogue.name.toUpperCase()}`);
    },

    toggleMergerEvent() {
      if (app.sceneId !== 'galaxy') {
        app.goToScene('galaxy', false);
        if (!sim.state.merger.active) {
          sim.toggleMerger();
        }
      } else {
        sim.toggleMerger();
      }
      ui.showToast(
        sim.state.merger.active
          ? 'ANDROMEDA GALACTIC MERGER // INITIATED'
          : 'GALACTIC MERGER // SEPARATING'
      );
    },

    resetAll() {
      sim.reset();
      app.trackingId = null;
      app.setTour(false);
      app.goToScene(app.sceneId, false);
      ui.syncTimeUI();
      ui.showToast('SIMULATION STATE RESET');
    },
  };

  const ui = createUI(app);

  // Curated Cinematic Tour sequence across all 6 cosmic realms
  const TOUR_STOPS = [
    { scene: 'system',    duration: 9.5, yawRate: 0.14, pitch: 0.30, dist: 42.0 },
    { scene: 'blackhole', duration: 9.0, yawRate: 0.22, pitch: 0.14, dist: 15.2 },
    { scene: 'nebula',    duration: 8.5, yawRate: 0.18, pitch: 0.12, dist: 14.5 },
    { scene: 'galaxy',    duration: 9.5, yawRate: 0.16, pitch: 0.52, dist: 54.0 },
    { scene: 'cosmicweb', duration: 9.0, yawRate: 0.14, pitch: 0.22, dist: 86.0 },
    { scene: 'bigbang',   duration: 11.0, yawRate: 0.16, pitch: 0.20, dist: 21.5 },
  ];

  // Resize listener
  window.addEventListener('resize', () => renderer.resize());

  // Main Animation Loop
  let lastTs = performance.now();
  let realTime = 0;
  let smoothFps = 60;

  function updateCamera(dt) {
    // Follow tracked object seamlessly if locked
    if (app.trackingId && app.sceneId === 'system') {
      const targetBody = sim.state.bodies.find((b) => b.id === app.trackingId);
      if (targetBody) {
        app.cam.goalTarget[0] = targetBody.pos[0];
        app.cam.goalTarget[1] = targetBody.pos[1];
        app.cam.goalTarget[2] = targetBody.pos[2];
      }
    }

    // Subtle cinematic idle drift even when not dragging (adds living depth!)
    if (!app.tourActive && !sim.state.paused) {
      app.cam.goalYaw += dt * 0.022;
    }

    // Cinematic Auto-Tour Director
    if (app.tourActive) {
      const stop = TOUR_STOPS[app.tourIndex];
      app.tourTimer += dt;
      app.cam.goalYaw += dt * stop.yawRate;
      app.cam.goalPitch = damp(app.cam.goalPitch, stop.pitch, 1.5, dt);
      app.cam.goalDist = damp(app.cam.goalDist, stop.dist, 1.5, dt);

      if (app.tourTimer >= stop.duration) {
        app.tourTimer = 0;
        app.tourIndex = (app.tourIndex + 1) % TOUR_STOPS.length;
        const nextStop = TOUR_STOPS[app.tourIndex];
        app.goToScene(nextStop.scene, true);
        if (nextStop.scene === 'bigbang') {
          sim.state.bigBang.epoch = 0.0;
          sim.state.bigBang.autoAdvance = true;
        }
      }
    }

    // Exponentially damped inertial camera motion
    const lambda = 6.2;
    app.cam.yaw = damp(app.cam.yaw, app.cam.goalYaw, lambda, dt);
    app.cam.pitch = damp(app.cam.pitch, app.cam.goalPitch, lambda, dt);
    app.cam.dist = damp(app.cam.dist, app.cam.goalDist, lambda, dt);
    app.cam.target[0] = damp(app.cam.target[0], app.cam.goalTarget[0], lambda, dt);
    app.cam.target[1] = damp(app.cam.target[1], app.cam.goalTarget[1], lambda, dt);
    app.cam.target[2] = damp(app.cam.target[2], app.cam.goalTarget[2], lambda, dt);

    const cp = Math.cos(app.cam.pitch);
    const sp = Math.sin(app.cam.pitch);
    const cy = Math.cos(app.cam.yaw);
    const sy = Math.sin(app.cam.yaw);

    app.cam.pos[0] = app.cam.target[0] + app.cam.dist * cp * Math.sin(app.cam.yaw);
    app.cam.pos[1] = app.cam.target[1] + app.cam.dist * sp;
    app.cam.pos[2] = app.cam.target[2] + app.cam.dist * cp * Math.cos(app.cam.yaw);
    // Keep unused variables tidy
    void cy;
    void sy;
  }

  function frame(ts) {
    const dtRaw = (ts - lastTs) * 0.001;
    lastTs = ts;
    const dt = clamp(dtRaw, 0.001, 0.05);
    realTime += dt;

    if (dtRaw > 0.001) {
      smoothFps = smoothFps * 0.92 + (1 / dtRaw) * 0.08;
    }

    // Decay warp transition streaks smoothly
    app.warpAmount = Math.max(0, app.warpAmount - dt * 1.65);

    // Step N-body physics & cosmic events
    sim.step(dt, app.sceneId);

    // Update orbital camera
    updateCamera(dt);

    // Render full HDR WebGL2 frame
    renderer.render({
      cam: app.cam,
      sim,
      sceneId: app.sceneId,
      realTime,
      warpAmount: app.warpAmount,
      options: app.options,
    });

    // Update HUD, labels & procedural soundscape
    ui.update(dt, smoothFps);
    audio.update(app.sceneId, app.cam.dist);

    requestAnimationFrame(frame);
  }

  // Warm up initial orbital trails so the Star System opens with graceful glowing arcs right away!
  for (let i = 0; i < 65; i++) {
    sim.step(0.08, 'system');
  }
  // Reset simTime slightly while keeping gorgeous pre-drawn orbital arcs & framed planet positions
  app.goToScene('system', false);

  // Optional URL query deep-linking (e.g. ?scene=blackhole, ?scene=galaxy&merger=0.68, ?focus=gaia, ?hud=0)
  (function applyUrlParams() {
    try {
      const qs = new URLSearchParams(window.location.search);
      const scene = qs.get('scene');
      if (scene && SCENE_META[scene]) {
        app.goToScene(scene, false);
      }
      if (qs.has('epoch')) {
        sim.state.bigBang.epoch = clamp(parseFloat(qs.get('epoch')) || 0, 0, 1);
        sim.state.bigBang.autoAdvance = false;
      }
      if (qs.has('merger')) {
        const m = clamp(parseFloat(qs.get('merger')) || 0, 0, 1);
        sim.state.merger.active = m > 0;
        sim.state.merger.progress = m;
      }
      if (qs.get('supernova') === '1') {
        sim.triggerSupernova([16, 2.5, -12], 24);
        sim.state.supernova.age = 0.24;
        sim.state.screenFlash = 0.14;
      }
      if (qs.has('focus')) {
        const b = sim.state.bodies.find((x) => x.id === qs.get('focus'));
        if (b) {
          app.trackingId = b.id;
          ui.openInspector(b);
          app.cam.target = [...b.pos];
          app.cam.goalTarget = [...b.pos];
          app.cam.dist = app.cam.goalDist = Math.max(b.radius * 4.4, 4.0);
        }
      }
      if (qs.has('yaw')) app.cam.yaw = app.cam.goalYaw = parseFloat(qs.get('yaw'));
      if (qs.has('pitch')) app.cam.pitch = app.cam.goalPitch = parseFloat(qs.get('pitch'));
      if (qs.has('dist')) app.cam.dist = app.cam.goalDist = parseFloat(qs.get('dist'));
      if (qs.get('hud') === '0') ui.toggleHud(true);
      if (qs.get('grid') === '0') {
        app.options.showGrid = false;
        const chk = document.getElementById('chk-grid');
        if (chk) chk.checked = false;
      }
      if (qs.get('pause') === '1') {
        sim.state.paused = true;
        ui.syncTimeUI();
      }
    } catch (_) {
      // Ignore invalid URL query strings
    }
  })();

  // Expose clean programmatic API for power users & automated visual verification
  window.AETHER = {
    goTo(sceneId, camOverride) {
      app.goToScene(sceneId, false);
      if (camOverride) {
        if (typeof camOverride.yaw === 'number') app.cam.yaw = app.cam.goalYaw = camOverride.yaw;
        if (typeof camOverride.pitch === 'number') app.cam.pitch = app.cam.goalPitch = camOverride.pitch;
        if (typeof camOverride.dist === 'number') app.cam.dist = app.cam.goalDist = camOverride.dist;
        if (Array.isArray(camOverride.target)) {
          app.cam.target = [...camOverride.target];
          app.cam.goalTarget = [...camOverride.target];
        }
      }
      updateCamera(0.016);
      renderer.render({
        cam: app.cam,
        sim,
        sceneId: app.sceneId,
        realTime,
        warpAmount: 0,
        options: app.options,
      });
      ui.update(0.016, smoothFps);
    },
    setEpoch(ep) {
      sim.state.bigBang.epoch = clamp(ep, 0, 1);
      sim.state.bigBang.autoAdvance = false;
    },
    setMerger(progress) {
      sim.state.merger.active = progress > 0;
      sim.state.merger.progress = clamp(progress, 0, 1);
    },
    triggerSupernova() {
      app.triggerSupernovaEvent();
    },
    launchRogue(type) {
      app.launchRogueEvent(type || 'blackhole');
    },
    focusBody(id) {
      const b = sim.state.bodies.find((x) => x.id === id);
      if (!b) return false;
      app.trackingId = id;
      ui.openInspector(b);
      app.cam.target = [...b.pos];
      app.cam.goalTarget = [...b.pos];
      app.cam.dist = app.cam.goalDist = Math.max(b.radius * 4.5, 4.2);
      return true;
    },
    setHudVisible(v) {
      ui.toggleHud(!v);
    },
    getStats() {
      return {
        scene: app.sceneId,
        fps: Math.round(smoothFps),
        bodies: sim.state.bodies.length,
        renderer: renderer.getStats(),
      };
    },
  };

  requestAnimationFrame(frame);
})();
