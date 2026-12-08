/* ==========================================================================
   Manual Car Powertrain Physics Engine (600 Hz Sub-Stepped Rigid-Body Solver)
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  const TWO_PI = Math.PI * 2;
  const RAD_TO_RPM = 60 / TWO_PI;
  const RPM_TO_RAD = TWO_PI / 60;

  // Authentic 5-speed + Reverse sports coupe ratios
  const GEAR_RATIOS = {
    N: 0,
    '1': 3.55,
    '2': 2.05,
    '3': 1.38,
    '4': 1.00, // Direct drive (bypasses countershaft)
    '5': 0.78, // Overdrive (output spins faster than engine!)
    R: -3.30   // Includes reverse idler gear (reverses direction)
  };

  const HEAD_GEAR_RATIO = 1.45; // Input shaft -> Countershaft constant-mesh ratio
  const FINAL_DRIVE_RATIO = 3.90; // Ring & Pinion differential ratio

  const SPEC = {
    massKg: 1250,
    wheelRadius: 0.31,          // meters
    wheelInertia4: 3.6,         // 4 wheels rotational inertia (kg*m^2)
    aeroCdA: 0.66,              // drag area (m^2)
    airDensity: 1.225,
    rollingCoeff: 0.014,
    gravity: 9.81,
    maxBrakeForce: 11800,       // Newtons
    handbrakeForce: 5400,       // Newtons
    rearTireTractionMax: 6400,  // Newtons (RWD grip limit)

    // Engine & Flywheel
    inertiaCrankOnly: 0.042,    // Very low inertia before flywheel is installed!
    inertiaWithFlywheel: 0.23,  // Smooth steel flywheel added
    inertiaInputShaft: 0.032,   // Lightweight transmission input shaft
    inertiaBenchLoad: 0.24,     // Stage 2 bench load drum inertia
    inertiaBenchOut: 0.055,     // Stage 3 bare output shaft inertia
    idleRpm: 850,
    stallRpm: 420,
    redlineRpm: 6500,
    revLimitRpm: 6800,

    // Clutch
    clutchMaxTorque: 330,       // Nm static clamping capacity
    clutchDeadTop: 0.22,        // Pedal 0..0.22 -> 100% clamped
    clutchDeadBottom: 0.78,     // Pedal 0.78..1.0 -> 0% clamped
    ambientTempC: 42
  };

  // Interpolated 2.0L inline-4 naturally aspirated torque curve (Nm vs RPM)
  const TORQUE_CURVE = [
    [0, 60],
    [400, 92],
    [850, 124],
    [1500, 146],
    [2200, 164],
    [3000, 179],
    [3800, 190],
    [4500, 196],
    [5400, 192],
    [6200, 180],
    [6800, 158],
    [7400, 110]
  ];

  function maxEngineTorqueAtRpm(rpm) {
    const r = Math.max(0, rpm);
    for (let i = 0; i < TORQUE_CURVE.length - 1; i++) {
      const [r0, t0] = TORQUE_CURVE[i];
      const [r1, t1] = TORQUE_CURVE[i + 1];
      if (r <= r1) {
        const u = (r - r0) / (r1 - r0);
        return t0 + u * (t1 - t0);
      }
    }
    return 90;
  }

  function clamp(v, lo, hi) {
    return v < lo ? lo : v > hi ? hi : v;
  }

  function smoothstep(u) {
    const c = clamp(u, 0, 1);
    return c * c * (3 - 2 * c);
  }

  // Clutch engagement fraction [0 = disconnected, 1 = fully locked] from pedal depth [0 = up, 1 = floored]
  // Progressive convex feather curve (u^2.6) gives forgiving real-world modulation in the Bite Zone!
  function clutchEngagementFromPedal(pedal) {
    if (pedal >= SPEC.clutchDeadBottom) return 0;
    if (pedal <= SPEC.clutchDeadTop) return 1;
    const u = (SPEC.clutchDeadBottom - pedal) / (SPEC.clutchDeadBottom - SPEC.clutchDeadTop);
    return Math.pow(clamp(u, 0, 1), 2.6);
  }

  class ManualCarPhysics {
    constructor() {
      this.resetAll();
    }

    resetAll() {
      // Progressive installed build flags
      this.installed = {
        engine: false,
        flywheel: false,
        clutch: false,
        gearbox: false,
        synchros: false,
        drivetrain: false,
        controls: false
      };

      // Driver inputs
      this.inputs = {
        throttle: 0,       // 0..1
        brake: 0,          // 0..1
        clutchPedal: 0,    // 0 (up/engaged) .. 1 (floored/disengaged)
        handbrake: false,
        roadGradePct: 0,   // -8 .. +12 (% slope)
        steerDeg: 0,       // -35 .. +35 (deg)
        synchrosEnabled: true,
        cranking: false
      };

      // Rotational states (rad/s and radians)
      this.omegaEngine = 0;
      this.omegaInput = 0;
      this.omegaCounter = 0;
      this.omegaOutput = 0;
      this.omegaWheel = 0;

      // Angles for crisp animation of every shaft & gear
      this.crankAngle = 0;      // 0 .. 4*PI (720 deg 4-stroke cycle!)
      this.flywheelAngle = 0;
      this.inputAngle = 0;
      this.counterAngle = 0;
      this.outputAngle = 0;
      this.wheelAngle = 0;
      this.wheelLeftAngle = 0;
      this.wheelRightAngle = 0;
      this.spiderAngle = 0;
      this.gearAngles = { '1': 0, '2': 0, '3': 0, '4': 0, '5': 0, R: 0, idler: 0 };

      // Vehicle kinematics
      this.velocityMs = 0;      // m/s (positive forward, negative reverse)
      this.distanceM = 0;       // road scroll position (m)
      this.accelMs2 = 0;        // longitudinal acceleration (m/s^2)
      this.chassisPitch = 0;    // visual squat/dive radians

      // Engine state
      this.engineRunning = false;
      this.stalled = false;
      this.stallTimer = 0;
      this.revLimiterActive = false;
      this.revLimitCutTimer = 0;
      this.crankTimer = 0;
      this.iacIntegral = 0;
      this.engineTorqueNm = 0;
      this.engineShudder = 0;

      // Clutch telemetry
      this.clutchEngagement = 1;
      this.clutchLocked = true;
      this.clutchTorqueNm = 0;
      this.clutchSlipRpm = 0;
      this.clutchSlipPct = 0;
      this.clutchHeatWatts = 0;
      this.clutchTempC = SPEC.ambientTempC;

      // Gearbox & Synchronizer state
      this.gear = 'N';
      this.targetGear = 'N';
      this.shiftState = 'idle'; // 'idle' | 'syncing' | 'grinding'
      this.syncProgress = 0;    // 0..1 visual sleeve slide
      this.syncDeltaRpm = 0;
      this.grindTimer = 0;
      this.grindIntensity = 0;
      this.sleevePos = { '12': 0, '34': 0, '5R': 0 }; // -1, 0, +1 for 3 shift forks

      // Tire / drivetrain telemetry
      this.wheelTorqueNm = 0;
      this.tireSlip = 0;
      this.wheelLeftRpm = 0;
      this.wheelRightRpm = 0;
      this.spiderRpm = 0;

      // Event queue for audio / UI toasts / experiment milestones
      this.events = [];

      // Stats for interactive experiments & achievements
      this.stats = {
        peakRpmWithoutFlywheel: 0,
        peakRpmWithFlywheel: 0,
        biteSlipSeconds: 0,
        stalledOnce: false,
        gearsVisited: new Set(),
        shiftedWithGrind: false,
        shiftedCleanWithSynchros: 0,
        cleanLaunchDone: false,
        upshift12Done: false,
        revMatchDownshiftDone: false,
        hillStartDone: false,
        hillStartArmed: false,
        diffSteeredMoved: false,
        lastCleanShiftFrom: 'N',
        lastCleanShiftTo: 'N',
        lastShiftShock: 0
      };

      // Recent torque ripple trace for Stage 1 flywheel oscilloscope
      this.rpmHistory = new Float32Array(120);
      this.rpmHistoryIdx = 0;
    }

    pushEvent(type, payload) {
      this.events.push({ type, ...payload });
    }

    drainEvents() {
      if (this.events.length === 0) return [];
      const out = this.events.slice();
      this.events.length = 0;
      return out;
    }

    get engineRpm() {
      return this.omegaEngine * RAD_TO_RPM;
    }

    get inputRpm() {
      return this.omegaInput * RAD_TO_RPM;
    }

    get counterRpm() {
      return this.omegaCounter * RAD_TO_RPM;
    }

    get outputRpm() {
      return this.omegaOutput * RAD_TO_RPM;
    }

    get speedKmh() {
      return this.velocityMs * 3.6;
    }

    get activeGearRatio() {
      return GEAR_RATIOS[this.gear] || 0;
    }

    get totalRatio() {
      if (!this.installed.gearbox || this.gear === 'N') return 0;
      const g = GEAR_RATIOS[this.gear];
      return this.installed.drivetrain ? g * FINAL_DRIVE_RATIO : g;
    }

    getHorsepower() {
      const watts = Math.max(0, this.engineTorqueNm * this.omegaEngine);
      return watts / 745.7;
    }

    // Start / crank the engine
    startEngine(instant) {
      if (!this.installed.engine) return;
      this.stalled = false;
      this.stallTimer = 0;
      if (instant) {
        this.engineRunning = true;
        this.omegaEngine = SPEC.idleRpm * RPM_TO_RAD;
        this.inputs.cranking = false;
        this.crankTimer = 0;
        this.pushEvent('engine_started', { instant: true });
      } else {
        this.inputs.cranking = true;
        this.crankTimer = 0.55;
        this.pushEvent('starter_crank', {});
      }
    }

    stopEngine() {
      this.engineRunning = false;
      this.inputs.cranking = false;
      this.crankTimer = 0;
      this.stalled = false;
      this.pushEvent('engine_stopped', {});
    }

    // Request a gear change through the H-pattern shifter
    requestGear(nextGear) {
      if (!this.installed.gearbox) return false;
      if (!(nextGear in GEAR_RATIOS)) return false;

      // Shifting to Neutral always succeeds smoothly (unless heavy torque lock, which eases right out)
      if (nextGear === 'N') {
        if (this.gear !== 'N') {
          this.gear = 'N';
          this.targetGear = 'N';
          this.shiftState = 'idle';
          this.pushEvent('shift_neutral', {});
        }
        return true;
      }

      if (nextGear === this.gear && this.shiftState === 'idle') return true;

      // Reverse lockout while moving forward (> 5 km/h)
      if (nextGear === 'R' && this.installed.drivetrain && this.velocityMs > 1.4) {
        this.triggerGrind(nextGear, 'Reverse has straight-cut teeth and no synchronizer — stop the car before shifting to R!');
        return false;
      }

      const ratio = GEAR_RATIOS[nextGear];
      const engagement = this.installed.clutch ? clutchEngagementFromPedal(this.inputs.clutchPedal) : 0;
      const synchrosOn = this.installed.synchros ? this.inputs.synchrosEnabled : true;

      // Calculate target input shaft angular velocity required to match output shaft
      const requiredInputOmega = this.omegaOutput * ratio;
      const deltaOmega = this.omegaInput - requiredInputOmega;
      const deltaRpm = Math.abs(deltaOmega * RAD_TO_RPM);

      // Case 1: Clutch is engaged (foot off clutch!) while engine is spinning fast and mismatch is large
      if (this.installed.clutch && engagement > 0.25 && deltaRpm > 380) {
        this.triggerGrind(
          nextGear,
          'Gear grind! Press the clutch pedal first so the synchronizer only has to match the lightweight input shaft — not the spinning engine.'
        );
        return false;
      }

      // Case 2: Synchros are intentionally turned OFF (crash-box mode) and speed mismatch is too large
      if (this.installed.synchros && !synchrosOn && deltaRpm > 460) {
        this.triggerGrind(
          nextGear,
          'No synchronizers! Without brass blocker rings, dog teeth clash unless shaft speeds are within ~450 RPM (try rev-matching or slowing down).'
        );
        return false;
      }

      // Clean synchronization!
      const prevGear = this.gear;
      this.targetGear = nextGear;
      this.syncDeltaRpm = deltaRpm;

      if (this.installed.synchros && synchrosOn && deltaRpm > 120) {
        // Brief realistic brass blocker-ring synchronization animation (110ms)
        this.shiftState = 'syncing';
        this.syncProgress = 0;
        this.gear = 'N'; // momentarily in transit while synchro ring matches shaft speed
        this._pendingShiftFrom = prevGear;
      } else {
        this._completeShift(prevGear, nextGear, deltaRpm);
      }
      return true;
    }

    _completeShift(prevGear, nextGear, deltaRpm) {
      const ratio = GEAR_RATIOS[nextGear];
      const requiredInputOmega = this.omegaOutput * ratio;

      // Snap input shaft to match gear (when clutch disengaged, input shaft is tiny inertia)
      if (!this.installed.clutch || this.clutchEngagement < 0.25) {
        this.omegaInput = requiredInputOmega;
      }

      this.gear = nextGear;
      this.targetGear = nextGear;
      this.shiftState = 'idle';
      this.syncProgress = 1;
      this.stats.gearsVisited.add(nextGear);

      if (this.installed.synchros && this.inputs.synchrosEnabled) {
        this.stats.shiftedCleanWithSynchros++;
      }

      // Detect upshift 1 -> 2 while moving
      if (prevGear === '1' && nextGear === '2' && this.speedKmh > 12) {
        this.stats.upshift12Done = true;
      }

      // Track potential rev-matched downshift (will evaluate when clutch releases!)
      this._recentDownshift = null;
      const gOrder = { '1': 1, '2': 2, '3': 3, '4': 4, '5': 5 };
      if (gOrder[prevGear] && gOrder[nextGear] && gOrder[nextGear] < gOrder[prevGear] && this.speedKmh > 18) {
        this._recentDownshift = {
          from: prevGear,
          to: nextGear,
          timeLeft: 2.8,
          requiredRpmAtEngage: Math.abs(requiredInputOmega * RAD_TO_RPM)
        };
      }

      this.stats.lastCleanShiftFrom = prevGear;
      this.stats.lastCleanShiftTo = nextGear;
      this.pushEvent('shift_complete', { from: prevGear, to: nextGear, deltaRpm });
    }

    triggerGrind(attemptedGear, reason) {
      this.gear = 'N';
      this.targetGear = 'N';
      this.shiftState = 'grinding';
      this.grindTimer = 0.45;
      this.grindIntensity = 1.0;
      this.stats.shiftedWithGrind = true;
      this.pushEvent('gear_grind', { gear: attemptedGear, reason });
    }

    // Main step called once per animation frame (dt clamped to 0.05s)
    step(dtFrame) {
      const dtTotal = clamp(dtFrame, 0.001, 0.05);

      // Update grind / shudder timers
      if (this.grindTimer > 0) {
        this.grindTimer = Math.max(0, this.grindTimer - dtTotal);
        this.grindIntensity = this.grindTimer / 0.45;
        if (this.grindTimer === 0 && this.shiftState === 'grinding') {
          this.shiftState = 'idle';
        }
      }
      if (this.engineShudder > 0) {
        this.engineShudder = Math.max(0, this.engineShudder - dtTotal * 2.4);
      }

      // Update synchronizer engagement animation if in transit
      if (this.shiftState === 'syncing' && this.targetGear !== 'N') {
        this.syncProgress += dtTotal / 0.11;
        const targetOmega = this.omegaOutput * GEAR_RATIOS[this.targetGear];
        // Brass cone friction pulls input shaft smoothly to match target gear
        this.omegaInput += (targetOmega - this.omegaInput) * clamp(dtTotal * 26, 0, 1);
        if (this.syncProgress >= 1) {
          this._completeShift(this._pendingShiftFrom || 'N', this.targetGear, this.syncDeltaRpm);
        }
      }

      // Animate visual shift fork sleeve positions toward current gear
      const targetSleeves = { '12': 0, '34': 0, '5R': 0 };
      const activeVisualGear = this.shiftState === 'syncing' ? this.targetGear : this.gear;
      if (activeVisualGear === '1') targetSleeves['12'] = -1;
      else if (activeVisualGear === '2') targetSleeves['12'] = 1;
      else if (activeVisualGear === '3') targetSleeves['34'] = -1;
      else if (activeVisualGear === '4') targetSleeves['34'] = 1;
      else if (activeVisualGear === '5') targetSleeves['5R'] = -1;
      else if (activeVisualGear === 'R') targetSleeves['5R'] = 1;

      const sleeveRate = clamp(dtTotal * 18, 0, 1);
      this.sleevePos['12'] += (targetSleeves['12'] - this.sleevePos['12']) * sleeveRate;
      this.sleevePos['34'] += (targetSleeves['34'] - this.sleevePos['34']) * sleeveRate;
      this.sleevePos['5R'] += (targetSleeves['5R'] - this.sleevePos['5R']) * sleeveRate;

      // Starter cranking countdown
      if (this.inputs.cranking) {
        this.crankTimer -= dtTotal;
        if (this.engineRpm > 280 && this.crankTimer < 0.28) {
          this.engineRunning = true;
          this.stalled = false;
          this.inputs.cranking = false;
          this.pushEvent('engine_started', { instant: false });
        } else if (this.crankTimer <= 0) {
          this.inputs.cranking = false;
          if (this.engineRpm > 200) {
            this.engineRunning = true;
            this.stalled = false;
            this.pushEvent('engine_started', { instant: false });
          }
        }
      }

      // Sub-step physics at 600 Hz (10 substeps per 60Hz frame)
      const SUBSTEPS = 10;
      const dt = dtTotal / SUBSTEPS;

      let accumHeatWatts = 0;
      let accumClutchTq = 0;
      let accumWheelTq = 0;
      let prevVel = this.velocityMs;

      for (let s = 0; s < SUBSTEPS; s++) {
        const res = this._substep(dt);
        accumHeatWatts += res.heatWatts;
        accumClutchTq += res.clutchTorque;
        accumWheelTq += res.wheelTorque;
      }

      this.clutchHeatWatts = accumHeatWatts / SUBSTEPS;
      this.clutchTorqueNm = accumClutchTq / SUBSTEPS;
      this.wheelTorqueNm = accumWheelTq / SUBSTEPS;

      // Clutch thermal model (heats up noticeably under heavy slip, cools naturally)
      const heatRise = (this.clutchHeatWatts / 4200) * dtTotal * 12;
      const cooling = (this.clutchTempC - SPEC.ambientTempC) * 0.14 * dtTotal;
      this.clutchTempC = clamp(this.clutchTempC + heatRise - cooling, SPEC.ambientTempC, 360);

      // Longitudinal acceleration & visual chassis squat/dive
      this.accelMs2 = (this.velocityMs - prevVel) / dtTotal;
      const targetPitch = clamp(-this.accelMs2 * 0.0052, -0.04, 0.038);
      this.chassisPitch += (targetPitch - this.chassisPitch) * clamp(dtTotal * 8, 0, 1);

      // Differential left/right wheel speed split (Stage 5 & 7)
      const steerRad = (this.inputs.steerDeg * Math.PI) / 180;
      const diffSplit = Math.tan(steerRad) * 0.36; // Realistic track/wheelbase ratio
      const omegaLeft = this.omegaWheel * (1 - diffSplit);
      const omegaRight = this.omegaWheel * (1 + diffSplit);
      const omegaSpider = (omegaRight - omegaLeft) * 0.5;

      this.wheelLeftRpm = omegaLeft * RAD_TO_RPM;
      this.wheelRightRpm = omegaRight * RAD_TO_RPM;
      this.spiderRpm = omegaSpider * RAD_TO_RPM;

      this.wheelLeftAngle = (this.wheelLeftAngle + omegaLeft * dtTotal) % TWO_PI;
      this.wheelRightAngle = (this.wheelRightAngle + omegaRight * dtTotal) % TWO_PI;
      this.spiderAngle = (this.spiderAngle + omegaSpider * dtTotal) % TWO_PI;

      // Record RPM history for Stage 1 flywheel ripple graph
      this.rpmHistory[this.rpmHistoryIdx] = this.engineRpm;
      this.rpmHistoryIdx = (this.rpmHistoryIdx + 1) % this.rpmHistory.length;

      // Evaluate hands-on experiment trackers
      this._updateExperimentStats(dtTotal);
    }

    _substep(dt) {
      // 1. ENGINE TORQUE & COMBUSTION PULSES
      const I_e = this.installed.flywheel ? SPEC.inertiaWithFlywheel : SPEC.inertiaCrankOnly;
      const rpm = this.omegaEngine * RAD_TO_RPM;
      let T_e = 0;

      if (!this.installed.engine) {
        this.omegaEngine = 0;
        this.engineTorqueNm = 0;
      } else {
        // Compute effective throttle (driver + ECU Idle Air Control)
        let effThrottle = clamp(this.inputs.throttle, 0, 1);

        if (this.engineRunning) {
          // Soft rev limiter bounce around 6,800 RPM
          if (rpm >= SPEC.revLimitRpm) {
            this.revLimiterActive = true;
            this.revLimitCutTimer = 0.065;
          }
          if (this.revLimitCutTimer > 0) {
            this.revLimitCutTimer -= dt;
            if (this.revLimitCutTimer <= 0 && rpm < SPEC.revLimitRpm - 180) {
              this.revLimiterActive = false;
            }
          }

          if (this.revLimiterActive) {
            effThrottle = 0;
          } else {
            // ECU Idle Air Control holds crisp 850 RPM idle (gentle enough to still stall on clutch dump!)
            const idleErr = SPEC.idleRpm - rpm;
            if (idleErr > -60) {
              this.iacIntegral = clamp(this.iacIntegral + idleErr * dt * 0.00055, 0, 0.18);
            } else {
              this.iacIntegral *= (1 - dt * 5);
            }
            const iacThrottle = clamp(idleErr * 0.00085 + this.iacIntegral, 0, 0.28);
            effThrottle = Math.max(effThrottle, iacThrottle);
          }

          // 4-cylinder firing torque pulsation (2 power strokes per crank revolution -> sin(2 * crankAngle))
          // Dramatic visible pulsation before flywheel is installed, silky smooth after flywheel is bolted on!
          const pulseAmp = this.installed.flywheel ? 0.035 : 0.72;
          const pulseFactor = 1 + pulseAmp * Math.sin(this.crankAngle * 2);

          // Nonlinear butterfly throttle air-flow response (responsive low-end pedal modulation!)
          const airflow = effThrottle > 0 ? Math.pow(effThrottle, 0.72) : 0;
          const tMax = maxEngineTorqueAtRpm(rpm);
          const tFriction = -(8.0 + 0.028 * Math.abs(this.omegaEngine));
          T_e = airflow * tMax * pulseFactor + (1 - airflow) * tFriction;

          // Stall detection: RPM drops below stall threshold while running
          if (rpm < SPEC.stallRpm) {
            this.stallTimer += dt;
            if (this.stallTimer > 0.18) {
              this.engineRunning = false;
              this.stalled = true;
              this.engineShudder = 1.0;
              this.stats.stalledOnce = true;
              this.pushEvent('engine_stall', {
                reason: 'Engine stalled! RPM dropped below 420 RPM under load. Press Clutch + Ignition (K) to restart.'
              });
            }
          } else {
            this.stallTimer = Math.max(0, this.stallTimer - dt * 2);
          }
        } else {
          // Engine off: pure compression & friction drag + starter motor if cranking
          const dragSign = this.omegaEngine >= 0 ? 1 : -1;
          const tFriction = Math.abs(this.omegaEngine) > 0.2
            ? -dragSign * (13 + 0.055 * Math.abs(this.omegaEngine))
            : -this.omegaEngine * 45;
          const tStarter = this.inputs.cranking && rpm < 340 ? 48 : 0;
          T_e = tFriction + tStarter;
        }
        this.engineTorqueNm = T_e;
      }

      // 2. CLUTCH & DOWNSTREAM DRIVETRAIN SOLVER
      const clutchInstalled = this.installed.clutch;
      const gearboxInstalled = this.installed.gearbox;
      const drivetrainInstalled = this.installed.drivetrain;

      this.clutchEngagement = clutchInstalled ? clutchEngagementFromPedal(this.inputs.clutchPedal) : 0;
      const T_cap = this.clutchEngagement * SPEC.clutchMaxTorque;

      let clutchTorque = 0;
      let heatWatts = 0;
      let wheelTorque = 0;

      // Helper: solve coupled 2-inertia clutch between Engine (I_e, T_e) and Side B (I_b, T_b)
      const solveClutchCouple = (I_b, T_b) => {
        const alphaE_free = T_e / I_e;
        const alphaB_free = T_b / I_b;
        const dOmega = this.omegaEngine - this.omegaInput;
        const dAlpha = alphaE_free - alphaB_free;
        const invI = 1 / I_e + 1 / I_b;

        const T_lock = (dOmega / dt + dAlpha) / invI;
        if (Math.abs(T_lock) <= T_cap && T_cap > 0.01) {
          // Static lock!
          clutchTorque = T_lock;
          this.clutchLocked = true;
          this.omegaEngine += ((T_e - clutchTorque) / I_e) * dt;
          this.omegaInput = this.omegaEngine;
          heatWatts = 0;
        } else {
          // Kinetic slip (or fully disconnected when T_cap == 0)
          clutchTorque = T_cap > 0.01 ? (T_lock >= 0 ? T_cap : -T_cap) : 0;
          this.clutchLocked = false;
          this.omegaEngine += ((T_e - clutchTorque) / I_e) * dt;
          this.omegaInput += ((T_b + clutchTorque) / I_b) * dt;
          heatWatts = Math.abs(clutchTorque * (this.omegaEngine - this.omegaInput));
        }
      };

      // Case A: Only Engine (no clutch installed yet)
      if (!clutchInstalled) {
        if (this.installed.engine) {
          this.omegaEngine = Math.max(0, this.omegaEngine + (T_e / I_e) * dt);
        }
        this.omegaInput = 0;
        this.omegaCounter = 0;
        this.omegaOutput = 0;
        this.omegaWheel = 0;
        this.velocityMs = 0;
        this.clutchLocked = false;
      }
      // Case B: Engine + Clutch, NO Gearbox yet (Bench Dyno Test Mode for Stage 2!)
      else if (!gearboxInstalled) {
        const I_b = SPEC.inertiaBenchLoad;
        const T_b = -(2.4 + 0.045 * Math.abs(this.omegaInput)) * Math.sign(this.omegaInput);
        solveClutchCouple(I_b, T_b);
        this.omegaEngine = Math.max(0, this.omegaEngine);
        this.omegaInput = Math.max(0, this.omegaInput);
        this.omegaCounter = 0;
        this.omegaOutput = 0;
        this.omegaWheel = 0;
        this.velocityMs = 0;
      }
      // Case C: Engine + Clutch + Gearbox, NO Drivetrain/Wheels yet (Stage 3 & 4 Bench Gearbox Mode!)
      else if (!drivetrainInstalled) {
        const gRatio = GEAR_RATIOS[this.gear] || 0;
        if (gRatio === 0) {
          // Neutral
          const I_b = SPEC.inertiaInputShaft;
          const T_b = -0.025 * this.omegaInput - 0.15 * Math.sign(this.omegaInput);
          solveClutchCouple(I_b, T_b);
          // Output shaft coasts down freely
          this.omegaOutput *= (1 - dt * 1.1);
          if (Math.abs(this.omegaOutput) < 0.05) this.omegaOutput = 0;
        } else {
          // Coupled to bench output drum through selected gear ratio
          const I_b = SPEC.inertiaInputShaft + SPEC.inertiaBenchOut / (gRatio * gRatio);
          const T_outDrag = -(1.5 + 0.03 * Math.abs(this.omegaOutput)) * Math.sign(this.omegaOutput);
          const T_b = T_outDrag / gRatio - 0.02 * this.omegaInput;
          solveClutchCouple(I_b, T_b);
          this.omegaOutput = this.omegaInput / gRatio;
          wheelTorque = clutchTorque * gRatio;
        }
        this.omegaEngine = Math.max(0, this.omegaEngine);
        this.omegaCounter = -this.omegaInput / HEAD_GEAR_RATIO;
        this.omegaWheel = 0;
        this.velocityMs = 0;
      }
      // Case D: COMPLETE DRIVETRAIN & ROLLING VEHICLE (Stage 5, 6, 7!)
      else {
        const gRatio = GEAR_RATIOS[this.gear] || 0;
        const R = gRatio * FINAL_DRIVE_RATIO; // Total gear ratio (signed for Reverse!)

        // Compute external longitudinal road forces (N, positive = pushing forward)
        const gradeAngle = Math.atan(this.inputs.roadGradePct / 100);
        const F_grade = -SPEC.massKg * SPEC.gravity * Math.sin(gradeAngle); // Uphill (+grade) pulls car backward (-)
        const F_aero = -0.5 * SPEC.airDensity * SPEC.aeroCdA * this.velocityMs * Math.abs(this.velocityMs);

        // Smooth static/kinetic rolling + braking resistance
        const brakeCap =
          this.inputs.brake * SPEC.maxBrakeForce +
          (this.inputs.handbrake ? SPEC.handbrakeForce : 0);
        const rollCap = SPEC.rollingCoeff * SPEC.massKg * SPEC.gravity * Math.cos(gradeAngle);
        const totalResistCap = brakeCap + rollCap;

        const I_wheel_eq = SPEC.massKg * SPEC.wheelRadius * SPEC.wheelRadius + SPEC.wheelInertia4;

        if (R === 0) {
          // NEUTRAL: Engine + Input shaft decoupled from vehicle!
          const I_b = SPEC.inertiaInputShaft;
          const T_b = -0.028 * this.omegaInput - 0.12 * Math.sign(this.omegaInput);
          solveClutchCouple(I_b, T_b);

          // Free vehicle rolling / braking on road & hills
          const F_nonResist = F_grade + F_aero;
          let F_net;
          if (Math.abs(this.velocityMs) < 0.03 && Math.abs(F_nonResist) <= totalResistCap) {
            this.velocityMs = 0;
            F_net = 0;
          } else {
            const vSign = Math.abs(this.velocityMs) > 0.02
              ? Math.sign(this.velocityMs)
              : Math.sign(F_nonResist);
            const F_resist = -vSign * totalResistCap;
            F_net = F_nonResist + F_resist;
            const nextV = this.velocityMs + (F_net / SPEC.massKg) * dt;
            // Prevent brake/rolling from reversing velocity across zero
            if (this.velocityMs !== 0 && Math.sign(nextV) !== Math.sign(this.velocityMs) && Math.abs(F_nonResist) <= totalResistCap) {
              this.velocityMs = 0;
            } else {
              this.velocityMs = nextV;
            }
          }

          this.omegaWheel = this.velocityMs / SPEC.wheelRadius;
          this.omegaOutput = this.omegaWheel * FINAL_DRIVE_RATIO;
          wheelTorque = 0;
          this.tireSlip = 0;
        } else {
          // IN GEAR: Full coupled Engine <-> Clutch <-> Gearbox <-> Differential <-> Road!
          const I_b = SPEC.inertiaInputShaft + I_wheel_eq / (R * R);

          // Determine braking & rolling opposition direction
          // At standstill, rolling/brakes oppose whatever direction net drive + gravity wants to push
          const driveGuessForce = (T_cap > 0.01 ? Math.sign(this.omegaEngine - this.omegaInput + 0.001) * Math.min(T_cap, Math.max(25, Math.abs(T_e))) * R : 0) / SPEC.wheelRadius;
          const F_nonResist = F_grade + F_aero;
          const motionDir = Math.abs(this.velocityMs) > 0.04
            ? Math.sign(this.velocityMs)
            : Math.sign(F_nonResist + driveGuessForce);

          // Static hold at zero speed when brake/rolling exceeds grade + clutch drive
          const brakeHold = Math.abs(this.velocityMs) < 0.08 && (brakeCap > 400 || Math.abs(F_nonResist + driveGuessForce) <= totalResistCap);
          const F_resist = brakeHold
            ? -clamp(F_nonResist + driveGuessForce + this.velocityMs * 18000, -totalResistCap, totalResistCap)
            : -motionDir * totalResistCap;

          const T_ext_wheel = (F_nonResist + F_resist) * SPEC.wheelRadius;
          const T_b = T_ext_wheel / R - 0.02 * this.omegaInput;

          solveClutchCouple(I_b, T_b);

          // Enforce tire traction ceiling visually & physically on violent clutch dumps
          const rawWheelTorque = clutchTorque * R;
          const maxWheelTorque = SPEC.rearTireTractionMax * SPEC.wheelRadius;
          if (Math.abs(rawWheelTorque) > maxWheelTorque) {
            this.tireSlip = clamp((Math.abs(rawWheelTorque) - maxWheelTorque) / maxWheelTorque, 0, 1);
            wheelTorque = Math.sign(rawWheelTorque) * maxWheelTorque;
          } else {
            this.tireSlip = Math.max(0, this.tireSlip - dt * 5);
            wheelTorque = rawWheelTorque;
          }

          // Prevent slight negative creep when holding brakes firmly at a stop
          if (brakeHold && Math.abs(this.omegaInput) < 0.8 && Math.abs(F_nonResist + wheelTorque / SPEC.wheelRadius) < totalResistCap) {
            this.omegaInput = 0;
          }

          this.omegaOutput = this.omegaInput / gRatio;
          this.omegaWheel = this.omegaOutput / FINAL_DRIVE_RATIO;
          this.velocityMs = this.omegaWheel * SPEC.wheelRadius;
        }

        // Prevent engine from spinning backwards (starter one-way sprag / compression stop)
        if (this.omegaEngine < 0) {
          this.omegaEngine = 0;
        }

        this.omegaCounter = -this.omegaInput / HEAD_GEAR_RATIO;
        this.distanceM += this.velocityMs * dt;
      }

      // 3. ADVANCE ALL COMPONENT ANGLES (Exact Kinematic Gear Meshing!)
      this.crankAngle = (this.crankAngle + this.omegaEngine * dt) % (TWO_PI * 2); // 720-deg 4-stroke cycle
      this.flywheelAngle = (this.flywheelAngle + this.omegaEngine * dt) % TWO_PI;
      this.inputAngle = (this.inputAngle + this.omegaInput * dt) % TWO_PI;
      this.counterAngle = (this.counterAngle + this.omegaCounter * dt) % TWO_PI;
      this.outputAngle = (this.outputAngle + this.omegaOutput * dt) % TWO_PI;
      this.wheelAngle = (this.wheelAngle + this.omegaWheel * dt) % TWO_PI;

      // Every constant-mesh speed gear on the output shaft ALWAYS spins with the countershaft!
      this.gearAngles['1'] = (this.gearAngles['1'] + (this.omegaInput / GEAR_RATIOS['1']) * dt) % TWO_PI;
      this.gearAngles['2'] = (this.gearAngles['2'] + (this.omegaInput / GEAR_RATIOS['2']) * dt) % TWO_PI;
      this.gearAngles['3'] = (this.gearAngles['3'] + (this.omegaInput / GEAR_RATIOS['3']) * dt) % TWO_PI;
      this.gearAngles['4'] = this.inputAngle; // Direct coupling to input shaft
      this.gearAngles['5'] = (this.gearAngles['5'] + (this.omegaInput / GEAR_RATIOS['5']) * dt) % TWO_PI;
      this.gearAngles.idler = (this.gearAngles.idler - this.omegaCounter * 1.15 * dt) % TWO_PI;
      this.gearAngles.R = (this.gearAngles.R + (this.omegaInput / GEAR_RATIOS.R) * dt) % TWO_PI;

      // Clutch slip telemetry
      this.clutchSlipRpm = Math.abs(this.omegaEngine - this.omegaInput) * RAD_TO_RPM;
      const denom = Math.max(200, Math.abs(this.omegaEngine * RAD_TO_RPM));
      this.clutchSlipPct = clutchInstalled ? clamp((this.clutchSlipRpm / denom) * 100, 0, 100) : 0;

      return { heatWatts, clutchTorque, wheelTorque };
    }

    _updateExperimentStats(dt) {
      const rpm = this.engineRpm;
      if (this.installed.engine && !this.installed.flywheel && rpm > this.stats.peakRpmWithoutFlywheel) {
        this.stats.peakRpmWithoutFlywheel = rpm;
      }
      if (this.installed.flywheel && rpm > this.stats.peakRpmWithFlywheel) {
        this.stats.peakRpmWithFlywheel = rpm;
      }

      // Stage 2: Holding clutch in the bite zone while slipping smoothly
      if (this.installed.clutch && this.engineRunning && this.clutchEngagement > 0.12 && this.clutchEngagement < 0.88 && this.clutchSlipRpm > 80) {
        this.stats.biteSlipSeconds += dt;
      }

      // Stage 5: Steering while rolling to see differential spider gears spin
      if (this.installed.drivetrain && Math.abs(this.speedKmh) > 5 && Math.abs(this.inputs.steerDeg) >= 12) {
        this.stats.diffSteeredMoved = true;
      }

      // Stage 6/7: Smooth launch in 1st gear
      if (this.installed.drivetrain && this.gear === '1' && this.clutchEngagement > 0.92 && this.speedKmh > 16 && this.engineRunning) {
        this.stats.cleanLaunchDone = true;
      }

      // Stage 6/7: Rev-matched downshift check
      if (this._recentDownshift) {
        this._recentDownshift.timeLeft -= dt;
        if (this.clutchEngagement > 0.85 && this.gear === this._recentDownshift.to) {
          const mismatch = Math.abs(this.engineRpm - this._recentDownshift.requiredRpmAtEngage);
          if (mismatch < 650 && this.engineRunning) {
            this.stats.revMatchDownshiftDone = true;
            this.pushEvent('rev_match_success', { gear: this.gear });
          }
          this._recentDownshift = null;
        } else if (this._recentDownshift.timeLeft <= 0) {
          this._recentDownshift = null;
        }
      }

      // Stage 6/7: Hill start check (stopped on >= 6% incline, then launch cleanly past 12 km/h)
      if (this.installed.drivetrain && this.inputs.roadGradePct >= 6) {
        if (Math.abs(this.speedKmh) < 2) {
          this.stats.hillStartArmed = true;
        }
        if (this.stats.hillStartArmed && this.speedKmh > 12 && this.clutchEngagement > 0.9 && this.engineRunning) {
          this.stats.hillStartDone = true;
          this.stats.hillStartArmed = false;
          this.pushEvent('hill_start_success', { grade: this.inputs.roadGradePct });
        }
      } else {
        this.stats.hillStartArmed = false;
      }
    }
  }

  NS.GEAR_RATIOS = GEAR_RATIOS;
  NS.HEAD_GEAR_RATIO = HEAD_GEAR_RATIO;
  NS.FINAL_DRIVE_RATIO = FINAL_DRIVE_RATIO;
  NS.SPEC = SPEC;
  NS.maxEngineTorqueAtRpm = maxEngineTorqueAtRpm;
  NS.clutchEngagementFromPedal = clutchEngagementFromPedal;
  NS.ManualCarPhysics = ManualCarPhysics;
})(window.ManualCar);
