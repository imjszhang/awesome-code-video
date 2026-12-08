/* ==========================================================================
   AETHER — Observatory HUD, Projected Labels & Interactive Camera Controller
   ========================================================================== */

window.AetherUI = (function () {
  'use strict';

  const { Vec3, Mat4, clamp, screenRay, intersectRaySphere } = window.AetherMath;

  const SCALE_ORDER = ['system', 'blackhole', 'nebula', 'galaxy', 'cosmicweb'];

  const SCENE_META = {
    system: {
      title: 'STAR SYSTEM',
      bodiesText: '2,408 N-Body',
      minDist: 4.5,
      maxDist: 125.0,
      defaultCam: { yaw: 0.62, pitch: 0.34, dist: 46.0, target: [2, -0.8, 0] },
      scaleUnit: (d) => `${(d * 0.14).toFixed(2)} AU`,
      meterPct: 12,
    },
    blackhole: {
      title: 'EVENT HORIZON',
      bodiesText: 'Geodesic Raymarch',
      minDist: 5.2,
      maxDist: 34.0,
      defaultCam: { yaw: 0.42, pitch: 0.18, dist: 16.2, target: [0, 0, 0] },
      scaleUnit: (d) => `${(d * 0.92).toFixed(1)} Rₛ`,
      meterPct: 32,
    },
    nebula: {
      title: 'STELLAR NURSERY',
      bodiesText: 'Volumetric 3D Cloud',
      minDist: 4.5,
      maxDist: 28.0,
      defaultCam: { yaw: 0.32, pitch: 0.14, dist: 15.2, target: [0, 0.2, 0] },
      scaleUnit: (d) => `${(d * 1.15).toFixed(1)} ly`,
      meterPct: 54,
    },
    galaxy: {
      title: 'SPIRAL GALAXY',
      bodiesText: '121,600 GPU Stars',
      minDist: 10.0,
      maxDist: 135.0,
      defaultCam: { yaw: 0.55, pitch: 0.56, dist: 56.0, target: [0, 0, 0] },
      scaleUnit: (d) => `${Math.round(d * 1880).toLocaleString()} ly`,
      meterPct: 76,
    },
    cosmicweb: {
      title: 'COSMIC WEB',
      bodiesText: '45,000 Galaxies',
      minDist: 16.0,
      maxDist: 190.0,
      defaultCam: { yaw: 0.48, pitch: 0.24, dist: 92.0, target: [0, 0, 0] },
      scaleUnit: (d) => `${Math.round(d * 3.45)} Mpc`,
      meterPct: 98,
    },
    bigbang: {
      title: 'BIG BANG EVOLUTION',
      bodiesText: 'ΛCDM Spacetime',
      minDist: 7.0,
      maxDist: 42.0,
      defaultCam: { yaw: 0.35, pitch: 0.22, dist: 22.5, target: [0, 0, 0] },
      scaleUnit: () => '46.5 Gly Horizon',
      meterPct: 100,
    },
  };

  function formatEpochGyr(epoch) {
    if (epoch < 0.06) return `${(epoch * 1e-34 * 1e36).toFixed(1)} × 10⁻³⁴ s`;
    if (epoch < 0.22) return `${Math.round(50 + (epoch - 0.06) * 2400)} kyr`;
    if (epoch < 0.48) return `${Math.round(120 + (epoch - 0.22) * 3200)} Myr`;
    const gyr = 0.95 + ((epoch - 0.48) / 0.52) * 12.85;
    return `${gyr.toFixed(2)} Gyr`;
  }

  function bigBangPhaseLabel(epoch) {
    if (epoch < 0.09) return 'INFLATION';
    if (epoch < 0.28) return 'RECOMBINATION (CMB)';
    if (epoch < 0.55) return 'COSMIC DAWN';
    if (epoch < 0.80) return 'GALAXY FORMATION';
    return 'DARK ENERGY ERA';
  }

  function createUI(app) {
    const canvas = document.getElementById('universe-canvas');
    const labelsLayer = document.getElementById('labels-layer');
    const hud = document.getElementById('hud');
    const toastEl = document.getElementById('event-toast');

    const elSceneName = document.getElementById('hud-scene-name');
    const elScale = document.getElementById('hud-scale');
    const elEpoch = document.getElementById('hud-epoch');
    const elRate = document.getElementById('hud-rate');
    const elBodies = document.getElementById('hud-bodies');
    const elFps = document.getElementById('hud-fps');
    const elMeterFill = document.getElementById('scale-meter-fill');

    const btnTour = document.getElementById('btn-tour');
    const btnAudio = document.getElementById('btn-audio');
    const btnControlsToggle = document.getElementById('btn-controls-toggle');
    const btnHudHide = document.getElementById('btn-hud-hide');
    const btnHudRestore = document.getElementById('btn-hud-restore');
    const btnFullscreen = document.getElementById('btn-fullscreen');

    const controlsPanel = document.getElementById('controls-panel');
    const btnPlayPause = document.getElementById('btn-play-pause');
    const sliderTime = document.getElementById('slider-time');
    const lblTimeVal = document.getElementById('lbl-time-val');
    const btnTimeReset = document.getElementById('btn-time-reset');

    const bbControls = document.getElementById('bigbang-controls');
    const sliderEpoch = document.getElementById('slider-epoch');
    const lblBbPhase = document.getElementById('lbl-bb-phase');

    const btnSupernova = document.getElementById('btn-supernova');
    const btnLaunchRogue = document.getElementById('btn-launch-rogue');
    const btnMerger = document.getElementById('btn-merger');
    const btnResetSim = document.getElementById('btn-reset-sim');
    const selectRogueType = document.getElementById('select-rogue-type');

    const chkGrid = document.getElementById('chk-grid');
    const chkTrails = document.getElementById('chk-trails');
    const chkLabels = document.getElementById('chk-labels');
    const chkBloom = document.getElementById('chk-bloom');
    const sliderExposure = document.getElementById('slider-exposure');

    const inspectorCard = document.getElementById('inspector-card');
    const inspType = document.getElementById('insp-type');
    const inspName = document.getElementById('insp-name');
    const inspDesc = document.getElementById('insp-desc');
    const inspStats = document.getElementById('insp-stats');
    const btnInspClose = document.getElementById('btn-insp-close');
    const btnInspTrack = document.getElementById('btn-insp-track');
    const btnInspReset = document.getElementById('btn-insp-reset');

    const dockButtons = Array.from(document.querySelectorAll('.dock-btn'));

    let toastTimer = null;
    function showToast(msg) {
      toastEl.textContent = msg;
      toastEl.classList.remove('hidden');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => {
        toastEl.classList.add('hidden');
      }, 2600);
    }

    // Label DOM pool keyed by object id
    const labelPool = new Map();

    function syncDock(sceneId) {
      dockButtons.forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.scene === sceneId);
      });
      bbControls.classList.toggle('hidden', sceneId !== 'bigbang');
      const meta = SCENE_META[sceneId] || SCENE_META.system;
      elSceneName.textContent = meta.title;
      elBodies.textContent = meta.bodiesText;
      elMeterFill.style.width = `${meta.meterPct}%`;
    }

    function openInspector(obj) {
      app.selectedId = obj ? obj.id : null;
      if (!obj) {
        inspectorCard.classList.add('hidden');
        return;
      }
      inspType.textContent = obj.category || 'CELESTIAL OBJECT';
      inspName.textContent = obj.name;
      inspDesc.textContent = obj.desc || '';
      renderInspectorStats(obj);
      inspectorCard.classList.remove('hidden');
    }

    function renderInspectorStats(obj) {
      const entries = Object.entries(obj.telemetry || {});
      // Add live instantaneous orbital velocity for dynamic N-body bodies
      if (obj.vel && !obj.isStar) {
        const speedKmS = (Vec3.length(obj.vel) * 18.4).toFixed(1);
        entries.push(['Live Velocity', `${speedKmS} km/s`]);
      }
      inspStats.innerHTML = entries
        .map(
          ([k, v]) =>
            `<div class="stat-cell"><span class="stat-k">${k}</span><span class="stat-v">${v}</span></div>`
        )
        .join('');
    }

    // Pointer / Orbit / Pan / Pinch / Click-to-Inspect Interaction
    let dragging = false;
    let panMode = false;
    let downX = 0;
    let downY = 0;
    let lastX = 0;
    let lastY = 0;
    let movedDist = 0;
    let scaleBoundaryAccum = 0;
    const keysDown = new Set();

    canvas.addEventListener('pointerdown', (e) => {
      canvas.setPointerCapture(e.pointerId);
      dragging = true;
      panMode = e.button === 2 || e.shiftKey;
      downX = lastX = e.clientX;
      downY = lastY = e.clientY;
      movedDist = 0;
      if (app.tourActive) {
        app.setTour(false);
      }
    });

    canvas.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      const dx = e.clientX - lastX;
      const dy = e.clientY - lastY;
      lastX = e.clientX;
      lastY = e.clientY;
      movedDist += Math.hypot(dx, dy);

      if (panMode) {
        const panScale = app.cam.dist * 0.0014;
        const r = app.cam.right || [1, 0, 0];
        const u = app.cam.up || [0, 1, 0];
        app.cam.goalTarget[0] -= (r[0] * dx - u[0] * dy) * panScale;
        app.cam.goalTarget[1] -= (r[1] * dx - u[1] * dy) * panScale;
        app.cam.goalTarget[2] -= (r[2] * dx - u[2] * dy) * panScale;
        app.trackingId = null;
      } else {
        app.cam.goalYaw -= dx * 0.0055;
        app.cam.goalPitch = clamp(app.cam.goalPitch + dy * 0.0052, -1.42, 1.42);
      }
    });

    canvas.addEventListener('pointerup', (e) => {
      if (!dragging) return;
      dragging = false;
      if (movedDist < 6) {
        handleClickPick(e.clientX, e.clientY);
      }
    });

    canvas.addEventListener('contextmenu', (e) => e.preventDefault());

    // Seamless Zoom (plus automatic scale crossing at zoom limits!)
    canvas.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        if (app.tourActive) app.setTour(false);

        const meta = SCENE_META[app.sceneId] || SCENE_META.system;
        const factor = Math.exp(e.deltaY * 0.0012);
        const nextDist = app.cam.goalDist * factor;

        if (app.sceneId !== 'bigbang') {
          const idx = SCALE_ORDER.indexOf(app.sceneId);
          if (nextDist > meta.maxDist && idx < SCALE_ORDER.length - 1) {
            scaleBoundaryAccum += e.deltaY;
            if (scaleBoundaryAccum > 180) {
              scaleBoundaryAccum = 0;
              app.goToScene(SCALE_ORDER[idx + 1], true);
              return;
            }
          } else if (nextDist < meta.minDist && idx > 0) {
            scaleBoundaryAccum += e.deltaY;
            if (scaleBoundaryAccum < -180) {
              scaleBoundaryAccum = 0;
              app.goToScene(SCALE_ORDER[idx - 1], true);
              return;
            }
          } else {
            scaleBoundaryAccum *= 0.5;
          }
        }

        app.cam.goalDist = clamp(nextDist, meta.minDist, meta.maxDist);
      },
      { passive: false }
    );

    // Click picking of 3D bodies & cosmic landmarks
    function handleClickPick(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
      const ndcY = 1 - ((clientY - rect.top) / rect.height) * 2;

      const ray = screenRay(
        ndcX,
        ndcY,
        app.cam.pos,
        app.cam.right || [1, 0, 0],
        app.cam.up || [0, 1, 0],
        app.cam.forward || [0, 0, -1],
        app.cam.tanHalfFov || 0.45,
        app.cam.aspect || 1.6
      );

      const candidates = getInspectables();
      let best = null;
      let bestT = Infinity;

      for (const obj of candidates) {
        const hitR = Math.max(obj.radius * 1.45, app.cam.dist * 0.025);
        const t = intersectRaySphere(ray.origin, ray.dir, obj.pos, hitR);
        if (t > 0 && t < bestT) {
          bestT = t;
          best = obj;
        }
      }

      if (best) {
        openInspector(best);
        showToast(`INSPECTING // ${best.name.toUpperCase()}`);
      } else {
        openInspector(null);
      }
    }

    function getInspectables() {
      if (app.sceneId === 'system') {
        return app.sim.state.bodies;
      }
      return app.sim.sceneLandmarks[app.sceneId] || [];
    }

    // Bind HUD Controls
    dockButtons.forEach((btn) => {
      btn.addEventListener('click', () => {
        if (app.tourActive) app.setTour(false);
        app.goToScene(btn.dataset.scene, true);
      });
    });

    btnTour.addEventListener('click', () => {
      app.setTour(!app.tourActive);
    });

    btnAudio.addEventListener('click', () => {
      const on = app.audio.toggle();
      btnAudio.classList.toggle('active', on);
      btnAudio.setAttribute('aria-pressed', String(on));
      showToast(on ? 'COSMIC SOUNDSCAPE // ACTIVE' : 'COSMIC SOUNDSCAPE // MUTED');
    });

    btnControlsToggle.addEventListener('click', () => {
      const collapsed = controlsPanel.classList.toggle('collapsed');
      btnControlsToggle.classList.toggle('active', !collapsed);
      btnControlsToggle.setAttribute('aria-pressed', String(!collapsed));
    });

    function toggleHud(forceHidden) {
      const hidden =
        typeof forceHidden === 'boolean'
          ? forceHidden
          : !hud.classList.contains('hud-hidden');
      hud.classList.toggle('hud-hidden', hidden);
      labelsLayer.style.display = hidden ? 'none' : '';
      btnHudRestore.classList.toggle('hidden', !hidden);
    }

    btnHudHide.addEventListener('click', () => toggleHud(true));
    btnHudRestore.addEventListener('click', () => toggleHud(false));

    btnFullscreen.addEventListener('click', () => {
      if (!document.fullscreenElement) {
        document.documentElement.requestFullscreen?.().catch(() => {});
      } else {
        document.exitFullscreen?.().catch(() => {});
      }
    });

    btnPlayPause.addEventListener('click', () => {
      app.sim.state.paused = !app.sim.state.paused;
      syncTimeUI();
    });

    sliderTime.addEventListener('input', () => {
      app.sim.state.timeScale = parseFloat(sliderTime.value);
      app.sim.state.paused = false;
      syncTimeUI();
    });

    btnTimeReset.addEventListener('click', () => {
      app.sim.state.timeScale = 1.0;
      app.sim.state.paused = false;
      sliderTime.value = '1.0';
      syncTimeUI();
    });

    sliderEpoch.addEventListener('input', () => {
      app.sim.state.bigBang.epoch = parseFloat(sliderEpoch.value);
      app.sim.state.bigBang.autoAdvance = false;
    });

    btnSupernova.addEventListener('click', () => app.triggerSupernovaEvent());
    btnLaunchRogue.addEventListener('click', () => app.launchRogueEvent(selectRogueType.value));
    btnMerger.addEventListener('click', () => app.toggleMergerEvent());
    btnResetSim.addEventListener('click', () => app.resetAll());

    chkGrid.addEventListener('change', () => {
      app.options.showGrid = chkGrid.checked;
    });
    chkTrails.addEventListener('change', () => {
      app.options.showTrails = chkTrails.checked;
    });
    chkLabels.addEventListener('change', () => {
      app.options.showLabels = chkLabels.checked;
    });
    chkBloom.addEventListener('change', () => {
      app.options.enableBloom = chkBloom.checked;
    });
    sliderExposure.addEventListener('input', () => {
      app.options.exposure = parseFloat(sliderExposure.value);
    });

    btnInspClose.addEventListener('click', () => openInspector(null));
    btnInspTrack.addEventListener('click', () => {
      if (!app.selectedId) return;
      app.trackingId = app.selectedId;
      const targetObj = getInspectables().find((o) => o.id === app.selectedId);
      if (targetObj) {
        app.cam.goalDist = clamp(targetObj.radius * 5.8, 4.5, 45.0);
        showToast(`CAMERA LOCKED // ${targetObj.name.toUpperCase()}`);
      }
    });
    btnInspReset.addEventListener('click', () => {
      app.trackingId = null;
      const meta = SCENE_META[app.sceneId] || SCENE_META.system;
      app.cam.goalTarget = [...meta.defaultCam.target];
      app.cam.goalDist = meta.defaultCam.dist;
      showToast('FREE ORBIT RESTORED');
    });

    // Keyboard shortcuts
    window.addEventListener('keydown', (e) => {
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT')) return;
      const k = e.key.toLowerCase();
      keysDown.add(k);

      if (k === '1') app.goToScene('system', true);
      else if (k === '2') app.goToScene('blackhole', true);
      else if (k === '3') app.goToScene('nebula', true);
      else if (k === '4') app.goToScene('galaxy', true);
      else if (k === '5') app.goToScene('cosmicweb', true);
      else if (k === '6') app.goToScene('bigbang', true);
      else if (k === ' ') {
        e.preventDefault();
        app.sim.state.paused = !app.sim.state.paused;
        syncTimeUI();
      } else if (k === 'h') toggleHud();
      else if (k === 'c') btnControlsToggle.click();
      else if (k === 't') app.setTour(!app.tourActive);
      else if (k === 'm') btnAudio.click();
      else if (k === 'x') app.triggerSupernovaEvent();
      else if (k === 'g') app.launchRogueEvent(selectRogueType.value);
      else if (k === 'b') app.toggleMergerEvent();
      else if (k === 'r') app.resetAll();
      else if (k === 'f') btnFullscreen.click();
    });

    window.addEventListener('keyup', (e) => {
      keysDown.delete(e.key.toLowerCase());
    });

    function syncTimeUI() {
      const rateStr = app.sim.state.paused ? 'PAUSED' : `${app.sim.state.timeScale.toFixed(1)}×`;
      elRate.textContent = rateStr;
      lblTimeVal.textContent = rateStr;
      btnPlayPause.textContent = app.sim.state.paused ? '▶' : '❚❚';
    }

    // Per-frame HUD telemetry, keyboard flight, and projected 3D->2D labels
    let lastLabelFrame = 0;
    function update(dt, fps) {
      // Smooth WASD / QE orbital flight
      const orbitSpeed = 1.15 * dt;
      if (keysDown.has('a')) app.cam.goalYaw += orbitSpeed;
      if (keysDown.has('d')) app.cam.goalYaw -= orbitSpeed;
      if (keysDown.has('w')) app.cam.goalDist = clamp(app.cam.goalDist * (1 - 0.9 * dt), 4.2, 190);
      if (keysDown.has('s')) app.cam.goalDist = clamp(app.cam.goalDist * (1 + 0.9 * dt), 4.2, 190);
      if (keysDown.has('q')) app.cam.goalPitch = clamp(app.cam.goalPitch + orbitSpeed * 0.7, -1.42, 1.42);
      if (keysDown.has('e')) app.cam.goalPitch = clamp(app.cam.goalPitch - orbitSpeed * 0.7, -1.42, 1.42);

      // Update Top-Left Telemetry Readouts
      const meta = SCENE_META[app.sceneId] || SCENE_META.system;
      elScale.textContent = meta.scaleUnit(app.cam.dist);
      elFps.textContent = `${Math.round(fps)} FPS`;

      if (app.sceneId === 'bigbang') {
        const ep = app.sim.state.bigBang.epoch;
        elEpoch.textContent = formatEpochGyr(ep);
        lblBbPhase.textContent = bigBangPhaseLabel(ep);
        if (app.sim.state.bigBang.autoAdvance) {
          sliderEpoch.value = ep.toFixed(3);
        }
      } else {
        elEpoch.textContent = '13.800 Gyr';
      }

      btnTour.classList.toggle('active', app.tourActive);
      btnMerger.classList.toggle('active', app.sim.state.merger.active);

      // Live inspector velocity update
      lastLabelFrame++;
      if (app.selectedId && lastLabelFrame % 12 === 0) {
        const sel = getInspectables().find((o) => o.id === app.selectedId);
        if (sel) renderInspectorStats(sel);
      }

      // Projected 2D Celestial Labels
      const showLabels = app.options.showLabels && !hud.classList.contains('hud-hidden');
      const items = showLabels ? getInspectables() : [];
      const activeIds = new Set();
      const vw = canvas.clientWidth || window.innerWidth;
      const vh = canvas.clientHeight || window.innerHeight;

      if (app.cam.viewProj) {
        for (const obj of items) {
          // Hide tiny moons when zoomed very far out to keep UI ultra-clean
          if (obj.isMoon && app.cam.dist > 52) continue;
          const proj = Mat4.project(obj.pos, app.cam.viewProj, vw, vh);
          if (!proj || !proj.visible) continue;

          activeIds.add(obj.id);
          let el = labelPool.get(obj.id);
          if (!el) {
            el = document.createElement('div');
            el.className = 'celestial-label';
            el.innerHTML = `<span class="label-dot" style="background:${obj.colorHex || '#7ad8ff'};color:${obj.colorHex || '#7ad8ff'}"></span><span>${obj.name}</span>`;
            el.addEventListener('click', (ev) => {
              ev.stopPropagation();
              openInspector(obj);
              app.trackingId = obj.id;
              app.cam.goalDist = clamp(obj.radius * 6.5, 5.2, 48.0);
              showToast(`FOCUSED // ${obj.name.toUpperCase()}`);
            });
            labelsLayer.appendChild(el);
            labelPool.set(obj.id, el);
          }

          const yOff = obj.isStar ? -22 : -14;
          el.style.left = `${proj.x.toFixed(1)}px`;
          el.style.top = `${(proj.y + yOff).toFixed(1)}px`;
          el.style.display = 'flex';
        }
      }

      // Hide unused labels cleanly
      for (const [id, el] of labelPool.entries()) {
        if (!activeIds.has(id)) {
          el.style.display = 'none';
        }
      }
    }

    syncTimeUI();
    syncDock(app.sceneId);

    return {
      SCENE_META,
      SCALE_ORDER,
      syncDock,
      syncTimeUI,
      openInspector,
      showToast,
      toggleHud,
      update,
    };
  }

  return { createUI, SCENE_META, SCALE_ORDER };
})();
