/* ==========================================================================
   Main Application Controller — State, Build Flow, Controls & 60fps Loop
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  class ManualCarApp {
    constructor() {
      this.sim = new NS.ManualCarPhysics();
      this.audio = new NS.PowertrainAudio();

      // UI State
      this.ui = {
        stageIndex: 0,
        viewMode: 'full', // 'full' | 'closeup' | 'charts'
        showPowerFlow: true,
        inspectedPart: null,
        gasHold: false,
        blipTimer: 0,
        completedExperiments: new Set()
      };

      // Keyboard held states
      this.keys = {
        gas: false,
        brake: false,
        clutchDown: false,
        clutchBite: false
      };

      // Target clutch position for smooth keyboard/button transitions
      this.clutchTarget = null;
      this.draggingPedal = null;
      this.toastTimer = 0;
      this.uiRefreshAccum = 0;

      this._cacheDom();
      this.renderer = new NS.CutawayRenderer(this.dom.mainCanvas);
      this.shifter = new NS.HPatternShifter(this.dom.shifterCanvas, (g) => this.selectGear(g));

      this._buildStepper();
      this._bindEvents();
      this._applyInitialHash();
      this._syncLocksAndControls();
      this._startLoop();
    }

    _applyInitialHash() {
      const raw = (window.location.hash || '').replace(/^#/, '');
      if (!raw) {
        this.goToStage(0, { preserveView: true });
        return;
      }
      const params = new URLSearchParams(raw);
      const assemble = params.get('assemble') === '1';
      const stageParam = params.get('stage');
      const viewParam = params.get('view');
      const gearParam = params.get('gear');
      const clutchParam = params.get('clutch');
      const steerParam = params.get('steer');

      if (assemble) {
        ['engine', 'flywheel', 'clutch', 'gearbox', 'synchros', 'drivetrain', 'controls'].forEach((k) => {
          this.sim.installed[k] = true;
        });
        this.sim.startEngine(true);
      }

      const stageIdx = stageParam !== null ? clamp(Number(stageParam) - 1, 0, NS.STAGES.length - 1) : 0;
      this.goToStage(Number.isFinite(stageIdx) ? stageIdx : 0, {
        forceView: ['full', 'closeup', 'charts'].includes(viewParam) ? viewParam : undefined
      });

      if (gearParam && this.sim.installed.gearbox) {
        this.sim.inputs.clutchPedal = 1;
        this.sim.requestGear(gearParam.toUpperCase());
        for (let i = 0; i < 15; i++) this.sim.step(1 / 60);
        this.sim.inputs.clutchPedal = clutchParam !== null ? clamp(Number(clutchParam), 0, 1) : 0;
        this.sim.inputs.throttle = 0.35;
        for (let i = 0; i < 65; i++) this.sim.step(1 / 60);
      }
      if (steerParam !== null) {
        const deg = clamp(Number(steerParam), -35, 35);
        if (Number.isFinite(deg)) {
          this.sim.inputs.steerDeg = deg;
          this.dom.rngSteer.value = String(deg);
          this.dom.steerVal.innerHTML = `${deg}&deg;`;
        }
      }
    }

    _cacheDom() {
      const $ = (id) => document.getElementById(id);
      this.dom = {
        stageStepper: $('stageStepper'),
        btnAudio: $('btnAudio'),
        audioLabel: $('audioLabel'),
        btnBuildAll: $('btnBuildAll'),
        btnResetBuild: $('btnResetBuild'),

        viewTabs: Array.from(document.querySelectorAll('.view-tab')),
        closeupTabLabel: $('closeupTabLabel'),
        chkPowerFlow: $('chkPowerFlow'),
        chkSynchros: $('chkSynchros'),
        synchroToggleWrap: $('synchroToggleWrap'),
        gradeControlWrap: $('gradeControlWrap'),
        rngGrade: $('rngGrade'),
        gradeVal: $('gradeVal'),
        steerControlWrap: $('steerControlWrap'),
        rngSteer: $('rngSteer'),
        steerVal: $('steerVal'),

        mainCanvas: $('mainCanvas'),
        statusToast: $('statusToast'),
        inspectCard: $('inspectCard'),
        inspectTitle: $('inspectTitle'),
        inspectDesc: $('inspectDesc'),
        inspectMetrics: $('inspectMetrics'),
        inspectClose: $('inspectClose'),

        hudEngRpm: $('hudEngRpm'),
        hudSlip: $('hudSlip'),
        hudRatio: $('hudRatio'),
        hudWheelTq: $('hudWheelTq'),
        hudSpeed: $('hudSpeed'),

        btnIgnition: $('btnIgnition'),
        ignText: $('ignText'),
        tachCanvas: $('tachCanvas'),
        speedCanvas: $('speedCanvas'),
        gearDisplay: $('gearDisplay'),
        gearSubLabel: $('gearSubLabel'),
        speedNum: $('speedNum'),
        clutchMiniFill: $('clutchMiniFill'),

        trackClutch: $('trackClutch'),
        fillClutch: $('fillClutch'),
        padClutch: $('padClutch'),
        clutchPct: $('clutchPct'),
        maskClutch: $('maskClutch'),
        btnClutchFloor: $('btnClutchFloor'),
        btnClutchBite: $('btnClutchBite'),
        btnClutchUp: $('btnClutchUp'),

        trackBrake: $('trackBrake'),
        fillBrake: $('fillBrake'),
        padBrake: $('padBrake'),
        brakePct: $('brakePct'),
        maskBrake: $('maskBrake'),
        btnHandbrake: $('btnHandbrake'),

        trackGas: $('trackGas'),
        fillGas: $('fillGas'),
        padGas: $('padGas'),
        gasPct: $('gasPct'),
        maskGas: $('maskGas'),
        btnGasHold: $('btnGasHold'),
        btnBlip: $('btnBlip'),

        shifterCanvas: $('shifterCanvas'),
        maskShifter: $('maskShifter'),
        gearBtns: Array.from(document.querySelectorAll('.gear-btn')),

        stageBadge: $('stageBadge'),
        stageStatusPill: $('stageStatusPill'),
        stageTitle: $('stageTitle'),
        stageSubtitle: $('stageSubtitle'),
        buildActionCard: $('buildActionCard'),
        buildPartName: $('buildPartName'),
        buildPartSpec: $('buildPartSpec'),
        btnBoltPart: $('btnBoltPart'),
        btnBoltText: $('btnBoltText'),

        subBuildCard: $('subBuildCard'),
        subPartName: $('subPartName'),
        subPartSpec: $('subPartSpec'),
        btnBoltSubPart: $('btnBoltSubPart'),
        btnBoltSubText: $('btnBoltSubText'),

        stageProblem: $('stageProblem'),
        liveProseBox: $('liveProseBox'),
        stageMechanism: $('stageMechanism'),
        expCounter: $('expCounter'),
        experimentList: $('experimentList'),
        stageTakeaway: $('stageTakeaway'),

        btnPrevStage: $('btnPrevStage'),
        btnNextStage: $('btnNextStage'),
        progressDots: $('progressDots')
      };
    }

    _buildStepper() {
      this.dom.stageStepper.innerHTML = '';
      this.dom.progressDots.innerHTML = '';

      NS.STAGES.forEach((st, idx) => {
        const pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'step-pill';
        pill.dataset.index = String(idx);
        pill.innerHTML = `<span class="step-num">${idx + 1}</span><span>${st.shortName}</span>`;
        pill.addEventListener('click', () => this.goToStage(idx));
        this.dom.stageStepper.appendChild(pill);

        const dot = document.createElement('span');
        dot.className = 'progress-dot';
        this.dom.progressDots.appendChild(dot);
      });
    }

    _bindEvents() {
      // Topbar buttons
      this.dom.btnAudio.addEventListener('click', () => this.toggleAudio());
      this.dom.btnBuildAll.addEventListener('click', () => this.assembleAll());
      this.dom.btnResetBuild.addEventListener('click', () => this.resetBuild());

      // View mode tabs
      this.dom.viewTabs.forEach((tab) => {
        tab.addEventListener('click', () => this.setViewMode(tab.dataset.view));
      });

      // Viewport controls
      this.dom.chkPowerFlow.addEventListener('change', (e) => {
        this.ui.showPowerFlow = e.target.checked;
      });
      this.dom.chkSynchros.addEventListener('change', (e) => {
        this.sim.inputs.synchrosEnabled = e.target.checked;
        this.showToast(
          e.target.checked
            ? 'Brass Synchronizers ON — smooth shaft speed matching enabled.'
            : 'Synchronizers OFF (Crash-Box) — shift speeds must match within 450 RPM or teeth will grind!',
          e.target.checked ? 'info' : 'warn',
          3200
        );
      });
      this.dom.rngGrade.addEventListener('input', (e) => {
        this.sim.inputs.roadGradePct = Number(e.target.value);
        this.dom.gradeVal.textContent = `${this.sim.inputs.roadGradePct > 0 ? '+' : ''}${this.sim.inputs.roadGradePct}%`;
      });
      this.dom.rngSteer.addEventListener('input', (e) => {
        this.sim.inputs.steerDeg = Number(e.target.value);
        this.dom.steerVal.innerHTML = `${this.sim.inputs.steerDeg}&deg;`;
      });

      // Inspector close
      this.dom.inspectClose.addEventListener('click', () => {
        this.ui.inspectedPart = null;
        this.dom.inspectCard.classList.add('hidden');
      });

      // Canvas hover & click (inspect installed part or bolt on empty bay!)
      this.dom.mainCanvas.addEventListener('pointermove', (e) => {
        const rect = this.dom.mainCanvas.getBoundingClientRect();
        const hit = this.renderer.hitTest(e.clientX - rect.left, e.clientY - rect.top);
        this.renderer.hoverId = hit ? hit.id : null;
        this.dom.mainCanvas.style.cursor = hit ? 'pointer' : 'default';
      });
      this.dom.mainCanvas.addEventListener('pointerleave', () => {
        this.renderer.hoverId = null;
      });
      this.dom.mainCanvas.addEventListener('click', (e) => {
        const rect = this.dom.mainCanvas.getBoundingClientRect();
        const hit = this.renderer.hitTest(e.clientX - rect.left, e.clientY - rect.top);
        if (!hit) return;

        if (hit.action === 'inspect') {
          this.ui.inspectedPart = hit.id;
          this._renderInspector();
        } else if (hit.action.startsWith('install_')) {
          const partKey = hit.action.replace('install_', '');
          this.installPart(partKey);
        }
      });

      // Build stage install buttons
      this.dom.btnBoltPart.addEventListener('click', () => {
        const st = NS.STAGES[this.ui.stageIndex];
        this.installPart(st.partKey);
      });
      this.dom.btnBoltSubPart.addEventListener('click', () => {
        const st = NS.STAGES[this.ui.stageIndex];
        if (st.subPartKey) this.installPart(st.subPartKey);
      });

      // Stage Prev / Next navigation
      this.dom.btnPrevStage.addEventListener('click', () => {
        if (this.ui.stageIndex > 0) this.goToStage(this.ui.stageIndex - 1);
      });
      this.dom.btnNextStage.addEventListener('click', () => {
        if (this.ui.stageIndex < NS.STAGES.length - 1) this.goToStage(this.ui.stageIndex + 1);
      });

      // Ignition button
      this.dom.btnIgnition.addEventListener('click', () => this.toggleIgnition());

      // Shifter quick gear buttons
      this.dom.gearBtns.forEach((btn) => {
        btn.addEventListener('click', () => this.selectGear(btn.dataset.gear));
      });

      // Pedal quick buttons
      this.dom.btnClutchFloor.addEventListener('click', () => {
        if (!this.sim.installed.clutch) return;
        this.clutchTarget = 1.0;
      });
      this.dom.btnClutchBite.addEventListener('click', () => {
        if (!this.sim.installed.clutch) return;
        this.clutchTarget = 0.52;
      });
      this.dom.btnClutchUp.addEventListener('click', () => {
        if (!this.sim.installed.clutch) return;
        this.clutchTarget = 0.0;
      });

      this.dom.btnHandbrake.addEventListener('click', () => {
        if (!this.sim.installed.drivetrain) return;
        this.sim.inputs.handbrake = !this.sim.inputs.handbrake;
        this._updateHandbrakeUi();
      });

      this.dom.btnGasHold.addEventListener('click', () => {
        if (!this.sim.installed.engine) return;
        this.ui.gasHold = !this.ui.gasHold;
        this.dom.btnGasHold.classList.toggle('active', this.ui.gasHold);
        if (this.ui.gasHold && this.sim.inputs.throttle < 0.15) {
          this.sim.inputs.throttle = 0.28;
        } else if (!this.ui.gasHold) {
          this.sim.inputs.throttle = 0;
        }
      });

      this.dom.btnBlip.addEventListener('click', () => this.triggerThrottleBlip());

      // Pointer drag handlers for all 3 pedals
      this._bindPedalDrag(this.dom.trackClutch, 'clutch');
      this._bindPedalDrag(this.dom.trackBrake, 'brake');
      this._bindPedalDrag(this.dom.trackGas, 'gas');

      // Keyboard controls
      window.addEventListener('keydown', (e) => this._onKeyDown(e));
      window.addEventListener('keyup', (e) => this._onKeyUp(e));
    }

    _bindPedalDrag(trackEl, type) {
      let activePointer = null;

      const updateFromEvent = (e) => {
        const rect = trackEl.getBoundingClientRect();
        const norm = clamp((e.clientY - rect.top) / rect.height, 0, 1);
        if (type === 'clutch') {
          if (!this.sim.installed.clutch) return;
          this.clutchTarget = null;
          this.sim.inputs.clutchPedal = norm;
        } else if (type === 'brake') {
          if (!this.sim.installed.drivetrain) return;
          this.sim.inputs.brake = norm;
        } else if (type === 'gas') {
          if (!this.sim.installed.engine) return;
          this.sim.inputs.throttle = norm;
        }
      };

      trackEl.addEventListener('pointerdown', (e) => {
        activePointer = e.pointerId;
        this.draggingPedal = type;
        trackEl.setPointerCapture(e.pointerId);
        updateFromEvent(e);
      });

      trackEl.addEventListener('pointermove', (e) => {
        if (activePointer !== e.pointerId) return;
        updateFromEvent(e);
      });

      const release = (e) => {
        if (activePointer !== e.pointerId) return;
        activePointer = null;
        if (this.draggingPedal === type) this.draggingPedal = null;
        // Brake springs back; Gas springs back unless Hold Gas is enabled; Clutch holds position for single-mouse usability!
        if (type === 'brake') {
          this.sim.inputs.brake = 0;
        } else if (type === 'gas' && !this.ui.gasHold) {
          this.sim.inputs.throttle = 0;
        }
      };
      trackEl.addEventListener('pointerup', release);
      trackEl.addEventListener('pointercancel', release);
    }

    _onKeyDown(e) {
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
      const k = e.key.toLowerCase();

      if (k === 'w' || e.key === 'ArrowUp') {
        e.preventDefault();
        this.keys.gas = true;
      } else if (k === 's' || e.key === 'ArrowDown') {
        e.preventDefault();
        this.keys.brake = true;
      } else if (k === 'c' || e.key === 'Shift') {
        this.keys.clutchDown = true;
        this.clutchTarget = null;
      } else if (k === 'f') {
        this.keys.clutchBite = true;
        this.clutchTarget = null;
      } else if (['1', '2', '3', '4', '5', 'r', 'n'].includes(k)) {
        this.selectGear(k.toUpperCase());
      } else if (k === 'e') {
        this._stepGear(1);
      } else if (k === 'q') {
        this._stepGear(-1);
      } else if (k === 'b') {
        this.triggerThrottleBlip();
      } else if (k === 'k') {
        this.toggleIgnition();
      } else if (k === 'h') {
        if (this.sim.installed.drivetrain) {
          this.sim.inputs.handbrake = !this.sim.inputs.handbrake;
          this._updateHandbrakeUi();
        }
      } else if (k === 'm') {
        this.toggleAudio();
      }
    }

    _onKeyUp(e) {
      const k = e.key.toLowerCase();
      if (k === 'w' || e.key === 'ArrowUp') this.keys.gas = false;
      else if (k === 's' || e.key === 'ArrowDown') this.keys.brake = false;
      else if (k === 'c' || e.key === 'Shift') this.keys.clutchDown = false;
      else if (k === 'f') this.keys.clutchBite = false;
    }

    _stepGear(delta) {
      if (!this.sim.installed.gearbox) return;
      const order = ['R', 'N', '1', '2', '3', '4', '5'];
      const curIdx = order.indexOf(this.sim.gear);
      const nextIdx = clamp(curIdx + delta, 0, order.length - 1);
      if (nextIdx !== curIdx) this.selectGear(order[nextIdx]);
    }

    toggleAudio() {
      const on = this.audio.setEnabled(!this.audio.enabled);
      this.dom.btnAudio.classList.toggle('sound-on', on);
      this.dom.audioLabel.textContent = on ? 'Sound On' : 'Sound Off';
    }

    toggleIgnition() {
      if (!this.sim.installed.engine) {
        this.showToast('Install the Engine first (Stage 1)!', 'warn', 2400);
        return;
      }
      if (this.sim.engineRunning) {
        this.sim.stopEngine();
        this.showToast('Engine switched off.', 'info', 1800);
      } else {
        // Safety tip if trying to start in gear with clutch up
        if (this.sim.installed.drivetrain && this.sim.gear !== 'N' && this.sim.clutchEngagement > 0.3) {
          this.sim.requestGear('N');
          this.showToast('Shifted to Neutral and cranking starter...', 'info', 2200);
        }
        this.sim.startEngine(false);
      }
    }

    triggerThrottleBlip() {
      if (!this.sim.installed.engine || !this.sim.engineRunning) return;
      this.ui.blipTimer = 0.24;
    }

    selectGear(gear) {
      if (!this.sim.installed.gearbox) {
        this.showToast('Install the 5-Speed Gearbox first (Stage 3)!', 'warn', 2400);
        return;
      }
      this.sim.requestGear(gear);
    }

    // ------------------------------------------------------------------------
    // Progressive Part Installation Logic
    // ------------------------------------------------------------------------
    installPart(partKey) {
      const order = ['engine', 'flywheel', 'clutch', 'gearbox', 'synchros', 'drivetrain', 'controls'];
      const targetIdx = order.indexOf(partKey);
      if (targetIdx < 0) return;

      // Auto-install prerequisites so the mechanical chain is always coherent
      let newlyInstalled = [];
      for (let i = 0; i <= targetIdx; i++) {
        const k = order[i];
        // Note: installing 'engine' alone should NOT auto-install 'flywheel' so user experiences bare crank first!
        if (partKey === 'engine' && k === 'flywheel') continue;
        if (!this.sim.installed[k]) {
          this.sim.installed[k] = true;
          this.renderer.triggerInstallAnim(k);
          newlyInstalled.push(k);
        }
      }

      if (newlyInstalled.length === 0) return;
      this.audio.playBoltInstall();

      // Contextual helpful state transitions on install
      if (newlyInstalled.includes('engine') && !this.sim.engineRunning) {
        this.sim.startEngine(true);
      }
      if (newlyInstalled.includes('clutch') && !this.sim.installed.gearbox) {
        // Start clutch slightly disengaged so user sees engine & input separate immediately
        this.sim.inputs.clutchPedal = 0.0;
      }
      if (newlyInstalled.includes('drivetrain')) {
        // Bring car cleanly to rest on asphalt in Neutral ready to launch
        this.sim.gear = 'N';
        this.sim.velocityMs = 0;
        this.sim.omegaOutput = 0;
        this.sim.omegaWheel = 0;
        this.sim.inputs.handbrake = false;
        this._updateHandbrakeUi();
      }

      const labelMap = {
        engine: '2.0L Inline-4 Engine bolted in & idling at 850 RPM!',
        flywheel: '11 kg Steel Flywheel bolted on — combustion pulses smoothed!',
        clutch: 'Single-Plate Clutch installed! Try the Clutch pedal & Bite Zone.',
        gearbox: '5-Speed + Reverse Gearbox installed! Press Clutch (C) to shift gears.',
        synchros: 'Brass Synchronizer Rings & Shift Forks installed!',
        drivetrain: '3.90 Final Drive, Open Diff & Wheels bolted on — ready to roll!',
        controls: 'Complete manual car assembled! Hit the road and test every skill.'
      };
      this.showToast(labelMap[partKey] || 'Component installed!', 'success', 3200);

      // Jump view nicely if installing from an empty stage
      this._syncLocksAndControls();
      this._renderStagePanel();
      this._updateStepperStyles();
    }

    assembleAll() {
      const order = ['engine', 'flywheel', 'clutch', 'gearbox', 'synchros', 'drivetrain', 'controls'];
      order.forEach((k) => {
        if (!this.sim.installed[k]) {
          this.sim.installed[k] = true;
          this.renderer.triggerInstallAnim(k);
        }
      });
      this.audio.playBoltInstall();
      if (!this.sim.engineRunning) this.sim.startEngine(true);
      this.sim.gear = 'N';
      this.sim.velocityMs = 0;
      this.sim.inputs.clutchPedal = 0;
      this.clutchTarget = null;
      this.goToStage(6, { forceView: 'full' });
      this.showToast('All parts assembled! Press Clutch (C), select 1st, add Gas (W), and ease out Clutch to drive!', 'success', 4600);
    }

    resetBuild() {
      this.sim.resetAll();
      this.ui.completedExperiments.clear();
      this.ui.inspectedPart = null;
      this.ui.gasHold = false;
      this.clutchTarget = null;
      this.dom.btnGasHold.classList.remove('active');
      this.dom.inspectCard.classList.add('hidden');
      this.dom.rngGrade.value = '0';
      this.dom.gradeVal.textContent = '0%';
      this.dom.rngSteer.value = '0';
      this.dom.steerVal.innerHTML = '0&deg;';
      this.dom.chkSynchros.checked = true;
      this._updateHandbrakeUi();
      this.goToStage(0, { forceView: 'full' });
      this.showToast('Stripped back to bare chassis blueprint. Start with Stage 1!', 'info', 2600);
    }

    goToStage(index, opts = {}) {
      this.ui.stageIndex = clamp(index, 0, NS.STAGES.length - 1);
      const st = NS.STAGES[this.ui.stageIndex];

      // Update close-up tab label to match active mechanical focus
      this.dom.closeupTabLabel.textContent = st.closeupLabel;

      if (opts.forceView) {
        this.setViewMode(opts.forceView);
      } else if (!opts.preserveView) {
        // Keep full view if user is on Stage 1 before installing engine, otherwise show stage's optimal default view!
        if (this.ui.stageIndex === 0 && !this.sim.installed.engine) {
          this.setViewMode('full');
        } else {
          this.setViewMode(st.defaultView);
        }
      }

      // Show Steering slider prominently on Stage 5 (Differential) & Stage 7 (Free Drive)
      const showSteer = st.id === 'drivetrain' || st.id === 'sandbox';
      this.dom.steerControlWrap.classList.toggle('hidden', !showSteer);
      const showGrade = st.id === 'drivetrain' || st.id === 'controls' || st.id === 'sandbox';
      this.dom.gradeControlWrap.classList.toggle('hidden', !showGrade);
      this.dom.synchroToggleWrap.classList.toggle('hidden', !this.sim.installed.synchros && st.id !== 'synchros');

      this._syncLocksAndControls();
      this._renderStagePanel();
      this._updateStepperStyles();
    }

    setViewMode(mode) {
      this.ui.viewMode = mode;
      this.dom.viewTabs.forEach((tab) => {
        const active = tab.dataset.view === mode;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-selected', String(active));
      });
      if (mode !== 'full') {
        this.ui.inspectedPart = null;
        this.dom.inspectCard.classList.add('hidden');
      }
    }

    _syncLocksAndControls() {
      const ins = this.sim.installed;
      this.dom.maskGas.classList.toggle('unlocked', ins.engine);
      this.dom.maskClutch.classList.toggle('unlocked', ins.clutch);
      this.dom.maskShifter.classList.toggle('unlocked', ins.gearbox);
      this.dom.maskBrake.classList.toggle('unlocked', ins.drivetrain);

      const st = NS.STAGES[this.ui.stageIndex];
      this.dom.synchroToggleWrap.classList.toggle('hidden', !ins.synchros && st.id !== 'synchros');
    }

    _updateStepperStyles() {
      const pills = this.dom.stageStepper.querySelectorAll('.step-pill');
      const dots = this.dom.progressDots.querySelectorAll('.progress-dot');

      NS.STAGES.forEach((st, idx) => {
        const isInstalled = st.id === 'engine'
          ? (this.sim.installed.engine && this.sim.installed.flywheel)
          : Boolean(this.sim.installed[st.partKey]);
        const isActive = idx === this.ui.stageIndex;

        if (pills[idx]) {
          pills[idx].classList.toggle('active', isActive);
          pills[idx].classList.toggle('installed', isInstalled);
        }
        if (dots[idx]) {
          dots[idx].classList.toggle('active', isActive);
          dots[idx].classList.toggle('installed', isInstalled);
        }
      });

      this.dom.btnPrevStage.disabled = this.ui.stageIndex === 0;
      this.dom.btnNextStage.disabled = this.ui.stageIndex === NS.STAGES.length - 1;
      this.dom.btnNextStage.textContent =
        this.ui.stageIndex === NS.STAGES.length - 1 ? 'Complete ✓' : 'Next Stage →';
    }

    _renderStagePanel() {
      const st = NS.STAGES[this.ui.stageIndex];
      const primaryInstalled = Boolean(this.sim.installed[st.partKey]);

      this.dom.stageBadge.textContent = st.badge;
      this.dom.stageTitle.textContent = st.title;
      this.dom.stageSubtitle.textContent = st.subtitle;

      this.dom.stageStatusPill.textContent = primaryInstalled ? 'Installed ✓' : 'Ready to Bolt On';
      this.dom.stageStatusPill.classList.toggle('installed', primaryInstalled);

      this.dom.buildPartName.textContent = st.partName;
      this.dom.buildPartSpec.textContent = st.partSpec;
      this.dom.buildActionCard.classList.toggle('installed', primaryInstalled);
      this.dom.btnBoltPart.classList.toggle('installed', primaryInstalled);
      this.dom.btnBoltText.textContent = primaryInstalled ? 'Installed ✓' : st.boltLabel;

      // Optional secondary bolt-on (Flywheel in Stage 1)
      if (st.subPartKey) {
        const subInstalled = Boolean(this.sim.installed[st.subPartKey]);
        this.dom.subBuildCard.classList.remove('hidden');
        this.dom.subBuildCard.classList.toggle('installed', subInstalled);
        this.dom.subPartName.textContent = st.subPartName;
        this.dom.subPartSpec.textContent = st.subPartSpec;
        this.dom.btnBoltSubPart.classList.toggle('installed', subInstalled);
        this.dom.btnBoltSubText.textContent = subInstalled ? 'Bolted On ✓' : st.subBoltLabel;
      } else {
        this.dom.subBuildCard.classList.add('hidden');
      }

      this.dom.stageProblem.textContent = st.problem;
      this.dom.stageMechanism.innerHTML = st.mechanism;
      this.dom.stageTakeaway.textContent = st.takeaway;

      // Render experiments checklist
      this.dom.experimentList.innerHTML = '';
      st.experiments.forEach((exp) => {
        const done = this.ui.completedExperiments.has(exp.id) || exp.check(this.sim);
        if (done) this.ui.completedExperiments.add(exp.id);

        const li = document.createElement('li');
        li.className = `experiment-item${done ? ' done' : ''}`;
        li.dataset.expId = exp.id;
        li.innerHTML = `
          <div class="exp-check">${done ? '✓' : ''}</div>
          <div class="exp-text">
            <strong>${exp.title}</strong>
            <span>${exp.desc}</span>
          </div>
        `;
        if (exp.actionId) {
          const actBtn = document.createElement('button');
          actBtn.type = 'button';
          actBtn.className = 'exp-action-btn';
          actBtn.textContent = exp.actionLabel;
          actBtn.addEventListener('click', () => this._runExperimentAction(exp.actionId));
          li.querySelector('.exp-text').appendChild(actBtn);
        }
        this.dom.experimentList.appendChild(li);
      });

      this._updateLiveGuideReadout();
    }

    _runExperimentAction(actionId) {
      if (actionId === 'demo_grind') {
        this.installPart('synchros');
        this.setViewMode('closeup');
        this.sim.inputs.clutchPedal = 0; // Clutch UP (engaged!)
        this.clutchTarget = 0;
        this.sim.gear = 'N';
        this.sim.omegaEngine = 2400 * (Math.PI * 2 / 60);
        this.sim.omegaInput = this.sim.omegaEngine;
        this.sim.omegaOutput = 0;
        this.sim.requestGear('2');
      } else if (actionId === 'setup_hill') {
        this.installPart('controls');
        this.setViewMode('full');
        this.sim.inputs.roadGradePct = 8;
        this.dom.rngGrade.value = '8';
        this.dom.gradeVal.textContent = '+8%';
        this.sim.velocityMs = 0;
        this.sim.omegaOutput = 0;
        this.sim.omegaWheel = 0;
        this.sim.gear = 'N';
        this.sim.inputs.handbrake = true;
        this._updateHandbrakeUi();
        if (!this.sim.engineRunning) this.sim.startEngine(true);
        this.showToast('+8% Hill & P-Brake set! Floor Clutch (C), select 1st, bring Clutch to Bite + Gas (~2,200 RPM), then release P-Brake (H)!', 'info', 5200);
      } else if (actionId === 'setup_downhill') {
        this.installPart('controls');
        this.setViewMode('full');
        this.sim.inputs.roadGradePct = -6;
        this.dom.rngGrade.value = '-6';
        this.dom.gradeVal.textContent = '-6%';
        this.showToast('-6% Downhill set! Roll past 20 km/h in 2nd or 3rd with zero Gas to see Cyan Engine Braking.', 'info', 4200);
      }
    }

    _updateLiveGuideReadout() {
      const st = NS.STAGES[this.ui.stageIndex];
      this.dom.liveProseBox.innerHTML = st.liveProse(this.sim);

      // Live evaluate experiments for current stage
      let doneCount = 0;
      st.experiments.forEach((exp) => {
        const already = this.ui.completedExperiments.has(exp.id);
        const nowDone = already || exp.check(this.sim);
        if (nowDone) {
          doneCount++;
          if (!already) {
            this.ui.completedExperiments.add(exp.id);
            const li = this.dom.experimentList.querySelector(`[data-exp-id="${exp.id}"]`);
            if (li) {
              li.classList.add('done');
              const chk = li.querySelector('.exp-check');
              if (chk) chk.textContent = '✓';
            }
            this.showToast(`✓ Experiment complete: ${exp.title}`, 'success', 3200);
          }
        }
      });
      this.dom.expCounter.textContent = `${doneCount} / ${st.experiments.length}`;
    }

    _renderInspector() {
      if (!this.ui.inspectedPart) return;
      const spec = NS.INSPECTORS[this.ui.inspectedPart];
      if (!spec) return;
      this.dom.inspectCard.classList.remove('hidden');
      this.dom.inspectTitle.textContent = spec.title;
      this.dom.inspectDesc.textContent = spec.desc;
      const metrics = spec.metrics(this.sim);
      this.dom.inspectMetrics.innerHTML = metrics
        .map(([k, v]) => `<div class="inspect-kv"><span>${k}</span><strong>${v}</strong></div>`)
        .join('');
    }

    _updateHandbrakeUi() {
      const on = this.sim.inputs.handbrake;
      this.dom.btnHandbrake.textContent = on ? 'P-Brake: ON' : 'P-Brake: Off';
      this.dom.btnHandbrake.classList.toggle('active', on);
    }

    showToast(msg, variant = 'info', durationMs = 2800) {
      const el = this.dom.statusToast;
      el.textContent = msg;
      el.className = `status-toast toast-${variant}`;
      el.classList.remove('hidden');
      this.toastTimer = durationMs / 1000;
    }

    // ------------------------------------------------------------------------
    // Main 60 FPS Simulation & Render Loop
    // ------------------------------------------------------------------------
    _startLoop() {
      let lastTs = performance.now();
      const tick = (ts) => {
        const dt = clamp((ts - lastTs) / 1000, 0.001, 0.05);
        lastTs = ts;

        this._applyKeyboardAndSmoothInputs(dt);
        this.sim.step(dt);
        this._handleSimEvents();
        this.audio.update(this.sim);

        // Render main cutaway viewport + cockpit widgets at 60fps
        this.renderer.render(dt, this.sim, this.ui);
        NS.drawTachometer(this.dom.tachCanvas, this.sim);
        NS.drawSpeedometer(this.dom.speedCanvas, this.sim);
        this.shifter.render(this.sim);
        this._updateFastCockpitDom();

        // Update prose/inspector DOM at ~12 Hz (no layout thrashing)
        this.uiRefreshAccum += dt;
        if (this.uiRefreshAccum >= 0.085) {
          this.uiRefreshAccum = 0;
          this._updateLiveGuideReadout();
          if (this.ui.inspectedPart) this._renderInspector();
        }

        // Toast auto-dismiss
        if (this.toastTimer > 0) {
          this.toastTimer -= dt;
          if (this.toastTimer <= 0) {
            this.dom.statusToast.classList.add('hidden');
          }
        }

        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }

    _applyKeyboardAndSmoothInputs(dt) {
      // Gas pedal keyboard / blip
      if (this.sim.installed.engine) {
        if (this.ui.blipTimer > 0) {
          this.ui.blipTimer = Math.max(0, this.ui.blipTimer - dt);
          this.sim.inputs.throttle = this.ui.blipTimer > 0 ? 0.68 : (this.ui.gasHold ? 0.28 : 0);
        } else if (this.keys.gas) {
          this.sim.inputs.throttle = clamp(this.sim.inputs.throttle + dt * 3.8, 0, 1);
        } else if (!this.ui.gasHold && this.draggingPedal !== 'gas') {
          this.sim.inputs.throttle = Math.max(0, this.sim.inputs.throttle - dt * 5.2);
        }
      }

      // Brake pedal keyboard
      if (this.sim.installed.drivetrain) {
        if (this.keys.brake) {
          this.sim.inputs.brake = clamp(this.sim.inputs.brake + dt * 4.5, 0, 1);
        } else if (this.draggingPedal !== 'brake') {
          this.sim.inputs.brake = Math.max(0, this.sim.inputs.brake - dt * 6.0);
        }
      }

      // Clutch pedal keyboard (realistic foot travel speed!) & quick button transitions
      if (this.sim.installed.clutch) {
        if (this.keys.clutchDown) {
          this.sim.inputs.clutchPedal = clamp(this.sim.inputs.clutchPedal + dt * 5.5, 0, 1);
          this._clutchWasKeyPressed = true;
        } else if (this.keys.clutchBite) {
          const target = 0.52;
          const diff = target - this.sim.inputs.clutchPedal;
          this.sim.inputs.clutchPedal += clamp(diff, -dt * 3.2, dt * 3.2);
          this._clutchWasKeyPressed = true;
        } else if (this._clutchWasKeyPressed) {
          // Smooth realistic foot lift off clutch pedal (~0.55s full travel)
          this.sim.inputs.clutchPedal = Math.max(0, this.sim.inputs.clutchPedal - dt * 1.75);
          if (this.sim.inputs.clutchPedal <= 0.001) {
            this._clutchWasKeyPressed = false;
          }
        } else if (this.clutchTarget !== null) {
          const diff = this.clutchTarget - this.sim.inputs.clutchPedal;
          const speed = this.clutchTarget > this.sim.inputs.clutchPedal ? 4.8 : 2.2;
          if (Math.abs(diff) < 0.015) {
            this.sim.inputs.clutchPedal = this.clutchTarget;
            this.clutchTarget = null;
          } else {
            this.sim.inputs.clutchPedal += Math.sign(diff) * speed * dt;
          }
        }
      }
    }

    _handleSimEvents() {
      const evs = this.sim.drainEvents();
      for (const ev of evs) {
        if (ev.type === 'gear_grind') {
          this.audio.playGearGrind();
          this.showToast(ev.reason, 'danger', 4000);
        } else if (ev.type === 'shift_complete' || ev.type === 'shift_neutral') {
          this.audio.playShiftClunk();
        } else if (ev.type === 'engine_stall') {
          this.showToast(ev.reason, 'danger', 4500);
        } else if (ev.type === 'starter_crank') {
          this.audio.playStarterCrank();
        } else if (ev.type === 'rev_match_success') {
          this.showToast(`Silky rev-matched downshift into Gear ${ev.gear}! Zero lurch!`, 'success', 3200);
        } else if (ev.type === 'hill_start_success') {
          this.showToast(`Nailed the +${ev.grade}% Hill Start without stalling!`, 'success', 3600);
        }
      }
    }

    _updateFastCockpitDom() {
      const sim = this.sim;

      // HUD Strip
      this.dom.hudEngRpm.textContent = sim.installed.engine ? `${Math.round(sim.engineRpm)} RPM` : '—';
      this.dom.hudSlip.textContent = !sim.installed.clutch
        ? '—'
        : sim.clutchEngagement < 0.02
          ? 'OPEN'
          : sim.clutchLocked
            ? 'LOCKED'
            : `${Math.round(sim.clutchSlipPct)}% SLIP`;
      this.dom.hudRatio.textContent = sim.totalRatio ? `${sim.totalRatio.toFixed(2)}:1` : '—';
      this.dom.hudWheelTq.textContent = `${Math.round(sim.wheelTorqueNm)} Nm`;
      this.dom.hudSpeed.textContent = `${sim.speedKmh.toFixed(1)} km/h`;

      // Center Gear & Speed cluster
      const g = sim.gear;
      this.dom.gearDisplay.textContent = sim.installed.gearbox ? g : '—';
      this.dom.gearDisplay.className = `gear-display${g === 'R' ? ' gear-r' : g === 'N' ? ' gear-n' : ''}`;
      const subNames = { N: 'NEUTRAL', '1': '1ST · 3.55', '2': '2ND · 2.05', '3': '3RD · 1.38', '4': '4TH DIRECT', '5': '5TH OVERDRIVE', R: 'REVERSE' };
      this.dom.gearSubLabel.textContent = sim.installed.gearbox ? (subNames[g] || g) : 'NO GEARBOX';
      this.dom.speedNum.textContent = String(Math.round(Math.abs(sim.speedKmh)));
      this.dom.clutchMiniFill.style.width = `${Math.round(sim.clutchEngagement * 100)}%`;

      // Ignition button state
      this.dom.btnIgnition.classList.toggle('running', sim.engineRunning);
      this.dom.btnIgnition.classList.toggle('stalled', sim.stalled);
      this.dom.ignText.textContent = sim.inputs.cranking
        ? 'Cranking...'
        : sim.engineRunning
          ? 'Engine On'
          : sim.stalled
            ? 'Stalled — Restart'
            : 'Start Engine';

      // Shifter quick buttons active state
      this.dom.gearBtns.forEach((btn) => {
        btn.classList.toggle('active', sim.installed.gearbox && btn.dataset.gear === g);
      });

      // Pedal visual sliders (top 4px..80px)
      this._renderPedalPos(this.dom.fillClutch, this.dom.padClutch, this.dom.clutchPct, sim.inputs.clutchPedal);
      this._renderPedalPos(this.dom.fillBrake, this.dom.padBrake, this.dom.brakePct, sim.inputs.brake);
      this._renderPedalPos(this.dom.fillGas, this.dom.padGas, this.dom.gasPct, sim.inputs.throttle);
    }

    _renderPedalPos(fillEl, padEl, pctEl, val) {
      const pct = Math.round(val * 100);
      pctEl.textContent = `${pct}%`;
      fillEl.style.height = `${pct}%`;
      // Pad slides from 4px (0%) to 80px (100%) inside 108px track
      padEl.style.top = `${4 + val * 76}px`;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    NS.app = new ManualCarApp();
  });
})(window.ManualCar);
