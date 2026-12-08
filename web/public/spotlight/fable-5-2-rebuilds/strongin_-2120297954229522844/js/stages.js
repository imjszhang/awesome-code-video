/* ==========================================================================
   Progressive Build Stages, Live Telemetry Explanations & Hands-On Experiments
   ========================================================================== */

window.ManualCar = window.ManualCar || {};

(function (NS) {
  'use strict';

  const STAGES = [
    {
      id: 'engine',
      index: 0,
      shortName: 'Engine',
      badge: 'STAGE 01 / 07',
      title: 'The Engine & Flywheel',
      subtitle: 'Power comes in violent pulses — and refuses to spin slowly.',
      partKey: 'engine',
      partName: '2.0L Inline-4 Engine',
      partSpec: '4-Stroke · 196 Nm @ 4,500 RPM · Idle 850 RPM',
      boltLabel: 'Drop In Engine',
      subPartKey: 'flywheel',
      subPartName: 'Steel Flywheel (11 kg)',
      subPartSpec: 'Rotational inertia: 0.055 → 0.23 kg·m²',
      subBoltLabel: 'Bolt On Flywheel',
      defaultView: 'closeup',
      closeupLabel: 'Engine Close-Up',
      problem:
        'An internal combustion engine can only stay alive between roughly 600 and 6,800 RPM. Drop below ~420 RPM and it stalls dead. That means you can never bolt an engine straight to the wheels — the moment you stopped at a red light, the engine would die.',
      mechanism:
        '<p>Four pistons fire in <strong>1–3–4–2</strong> order across two full crankshaft revolutions (720&deg;): <em>Intake</em> draws air-fuel in, <em>Compression</em> squeezes it, <em>Power</em> ignites it to push the piston down, and <em>Exhaust</em> clears the cylinder.</p>' +
        '<p>Notice the jerky RPM ripple before you bolt on the <strong>Flywheel</strong>. That heavy steel disc stores kinetic energy between combustion strokes so crankshaft rotation becomes buttery smooth — and also forms the friction face the clutch will press against next.</p>',
      takeaway:
        'Because an engine stalls at zero speed and peaks in a narrow RPM band, the rest of a manual car exists for two jobs: smoothly disconnecting the engine (the clutch) and multiplying its torque (the gearbox).',
      liveProse(sim) {
        if (!sim.installed.engine) {
          return 'Chassis bay is empty. Click <strong>Drop In Engine</strong> above (or click the dashed engine bay on the blueprint) to install the 4-cylinder block.';
        }
        const rpm = Math.round(sim.engineRpm);
        const tq = Math.round(sim.engineTorqueNm);
        const hp = sim.getHorsepower().toFixed(0);
        const state = sim.engineRunning
          ? '<span class="val-green">RUNNING</span>'
          : sim.stalled
            ? '<span class="val-red">STALLED</span>'
            : '<span class="val-cyan">STOPPED</span>';
        const fwNote = sim.installed.flywheel
          ? 'Flywheel bolted on: combustion pulses are damped by <strong>4.2&times;</strong> higher inertia.'
          : 'No flywheel yet — watch the <strong>sawtooth RPM pulse</strong> on every cylinder firing stroke!';
        return `Engine ${state} at <strong>${rpm} RPM</strong> &middot; Torque <strong>${tq} Nm</strong> (${hp} hp). ${fwNote}`;
      },
      experiments: [
        {
          id: 'exp_engine_rev',
          title: 'Rev the bare crankshaft',
          desc: 'Install the engine and press Gas (W) past 3,000 RPM. Watch the rough RPM oscillation without a flywheel.',
          check: (sim) => sim.installed.engine && sim.stats.peakRpmWithoutFlywheel > 2600
        },
        {
          id: 'exp_flywheel_bolt',
          title: 'Bolt on the Flywheel & compare smoothness',
          desc: 'Install the steel flywheel and rev again — notice the RPM trace smooth out and hold momentum longer.',
          check: (sim) => sim.installed.flywheel && sim.stats.peakRpmWithFlywheel > 2200
        }
      ]
    },

    {
      id: 'clutch',
      index: 1,
      shortName: 'Clutch',
      badge: 'STAGE 02 / 07',
      title: 'The Clutch & Bite Point',
      subtitle: 'Controlled friction lets a spinning engine gently pick up a stopped shaft.',
      partKey: 'clutch',
      partName: 'Dry Single-Plate Clutch',
      partSpec: 'Organic Disc · Diaphragm Spring · 330 Nm Clamp',
      boltLabel: 'Bolt On Clutch',
      defaultView: 'closeup',
      closeupLabel: 'Clutch Close-Up',
      problem:
        'The flywheel is spinning at 850+ RPM, while the gearbox input shaft starts at 0 RPM. Slamming them together rigidly snaps the engine below stall speed instantly. We need a mechanical dimmer switch for torque.',
      mechanism:
        '<p>A steel <strong>pressure plate</strong> clamped by a radial <strong>diaphragm spring</strong> squeezes a copper-organic <strong>friction disc</strong> flat against the spinning flywheel. The disc is splined to the transmission input shaft.</p>' +
        '<p>Pressing the <strong>Clutch Pedal</strong> pushes the throw-out bearing inward, flexing the spring fingers like a Belleville washer to lift the pressure plate away — disconnecting power. Between roughly <strong>25% and 78% pedal travel</strong> lies the <strong>Bite Zone</strong>: the disc slides with controlled kinetic friction, heating up slightly while smoothly accelerating the input shaft until both speeds lock 1:1.</p>',
      takeaway:
        'A clutch is NOT an on/off switch. Smooth manual driving happens in the middle half of the pedal — the bite zone — where controlled slip bridges the speed gap.',
      liveProse(sim) {
        if (!sim.installed.clutch) {
          return 'Engine flywheel is spinning openly. Click <strong>Bolt On Clutch</strong> to mate the friction disc, pressure plate, and pedal linkage.';
        }
        const eng = Math.round(sim.engineRpm);
        const inp = Math.round(sim.inputRpm);
        const clampPct = Math.round(sim.clutchEngagement * 100);
        const heatKw = (sim.clutchHeatWatts / 1000).toFixed(2);
        const mode = clampPct === 0
          ? '<span class="val-cyan">DISCONNECTED</span>'
          : sim.clutchLocked
            ? '<span class="val-green">LOCKED 1:1</span>'
            : '<span class="val-red">SLIPPING (BITE ZONE)</span>';
        return `${mode} &middot; Clamp <strong>${clampPct}%</strong> &middot; Flywheel <strong>${eng} RPM</strong> vs Input Shaft <span class="val-cyan">${inp} RPM</span> &middot; Friction heat <strong>${heatKw} kW</strong> (${Math.round(sim.clutchTempC)}&deg;C).`;
      },
      experiments: [
        {
          id: 'exp_clutch_disconnect',
          title: 'Disconnect engine from shaft',
          desc: 'Press the Clutch pedal all the way down (Floor / hold C) and rev Gas (W) — watch the flywheel race while the input shaft coasts down.',
          check: (sim) => sim.installed.clutch && sim.clutchEngagement < 0.05 && sim.engineRpm > 2200 && sim.inputRpm < 700
        },
        {
          id: 'exp_clutch_bite',
          title: 'Hold the Bite Point smoothly',
          desc: 'Drag Clutch into the amber BITE ZONE (or click Bite / hold F) with light gas and watch the friction disc glow as input RPM rises to match.',
          check: (sim) => sim.installed.clutch && sim.stats.biteSlipSeconds > 0.75
        }
      ]
    },

    {
      id: 'gearbox',
      index: 2,
      shortName: 'Gearbox',
      badge: 'STAGE 03 / 07',
      title: 'The 5-Speed + Reverse Gearbox',
      subtitle: 'Trading speed for torque — one gear ratio cannot do both.',
      partKey: 'gearbox',
      partName: '5-Speed Constant-Mesh Gearbox',
      partSpec: '1st 3.55 · 2nd 2.05 · 3rd 1.38 · 4th 1.00 · 5th 0.78 · R -3.30',
      boltLabel: 'Install Gearbox',
      defaultView: 'closeup',
      closeupLabel: 'Gearbox Close-Up',
      problem:
        'Accelerating a 1,250 kg car from rest takes massive wheel force, yet cruising at 110 km/h needs high wheel speed at low engine RPM so the engine stays quiet and efficient. No single fixed gear ratio can cover 0 to 200 km/h inside a 6,000 RPM engine window.',
      mechanism:
        '<p>Power enters on the top-left <strong>Input Shaft</strong> and drops down through a constant-mesh head gear pair to the lower <strong>Countershaft (Layshaft)</strong>, which spins in the <em>opposite direction</em>.</p>' +
        '<p>Along the top-right <strong>Output Shaft</strong> sit five speed gears of decreasing diameter — all permanently meshed with the countershaft! <strong>1st gear (3.55:1)</strong> uses a small countershaft gear driving a huge output gear: torque multiplies by 3.55&times; while speed divides by 3.55. <strong>4th gear (1.00:1)</strong> locks Input straight to Output (direct drive!). <strong>5th gear (0.78:1)</strong> is <em>overdrive</em>: the output shaft spins faster than the engine! And <strong>Reverse (-3.30:1)</strong> inserts a third <strong>Idler Gear</strong> to flip rotation backwards.</p>',
      takeaway:
        'Low gears = high mechanical leverage (torque multiplier) for launching & hills. High gears = low leverage for fast, relaxed highway cruising. Open the "Torque & Gear Curves" tab to see all 5 gears side by side!',
      liveProse(sim) {
        if (!sim.installed.gearbox) {
          return 'Input shaft has nowhere to send torque yet. Click <strong>Install Gearbox</strong> to bolt on the countershaft, 5 forward gear pairs, reverse idler, and H-pattern shifter.';
        }
        const g = sim.gear;
        const r = sim.activeGearRatio;
        const inp = Math.round(sim.inputRpm);
        const cnt = Math.round(sim.counterRpm);
        const out = Math.round(sim.outputRpm);
        if (g === 'N') {
          return `In <strong>NEUTRAL</strong>: Input <strong>${inp} RPM</strong> spins Countershaft <span class="val-cyan">${cnt} RPM</span> and all speed gears freely, but Output Shaft is uncoupled (<strong>${out} RPM</strong>). Press Clutch + pick a gear!`;
        }
        const mult = Math.abs(r).toFixed(2);
        const note = g === '4'
          ? 'Direct drive — skips the countershaft!'
          : g === '5'
            ? 'Overdrive — output spins FASTER than the engine!'
            : g === 'R'
              ? 'Reverse idler engaged — output spins BACKWARDS!'
              : `Torque multiplied by ${mult}×.`;
        return `Gear <strong>${g} (${r.toFixed(2)}:1)</strong> &middot; Input <strong>${inp} RPM</strong> &rarr; Output <span class="val-green">${out} RPM</span>. ${note}`;
      },
      experiments: [
        {
          id: 'exp_gear_1_vs_5',
          title: 'Compare 1st gear vs 5th (Overdrive)',
          desc: 'Clutch in, select 1st, release clutch and compare Input vs Output RPM. Then clutch in and try 5th — watch Output spin faster than Input!',
          check: (sim) => sim.stats.gearsVisited.has('1') && sim.stats.gearsVisited.has('5')
        },
        {
          id: 'exp_gear_reverse',
          title: 'Engage Reverse & spot the Idler Gear',
          desc: 'Clutch in and select R. Watch the extra idler gear reverse the Output Shaft direction (negative RPM).',
          check: (sim) => sim.stats.gearsVisited.has('R')
        }
      ]
    },

    {
      id: 'synchros',
      index: 3,
      shortName: 'Synchros',
      badge: 'STAGE 04 / 07',
      title: 'Synchronizers & Dog Clutches',
      subtitle: 'How gears engage silently without teeth ever grinding together.',
      partKey: 'synchros',
      partName: 'Brass Cone Synchronizers & Shift Forks',
      partSpec: '3 Sliding Selector Hubs (1–2, 3–4, 5–R) · Blocker Rings',
      boltLabel: 'Install Synchros',
      defaultView: 'closeup',
      closeupLabel: 'Synchro Close-Up',
      problem:
        'Every gear pair on the output shaft is ALWAYS meshed and spinning at a different speed on needle bearings. To lock a gear to the output shaft, sliding steel "dog teeth" must mate cleanly. If their speeds do not match, the teeth bounce off each other with a horrific metallic grind!',
      mechanism:
        '<p>Between each pair of gears sits a <strong>Selector Hub &amp; Sliding Sleeve</strong> splined directly to the output shaft, moved left or right by a brass-tipped <strong>Shift Fork</strong> connected to your H-pattern shifter.</p>' +
        '<p>When you push the shifter into gear, the sleeve first presses a conical <strong>Brass Blocker Ring (Synchronizer)</strong> against a matching cone on the target gear. Friction gently matches the lightweight input shaft speed to the output shaft in ~0.1 seconds — <em>as long as the clutch is pressed</em>! Once speeds match, the blocker teeth align and the sleeve slides smoothly over the dog teeth to lock the gear solid.</p>',
      takeaway:
        'You press the clutch to shift so the tiny brass synchronizer cone only has to speed up or slow down the lightweight input shaft — instead of fighting the entire heavy engine!',
      liveProse(sim) {
        if (!sim.installed.synchros) {
          return 'Click <strong>Install Synchros</strong> to see the brass blocker cones, sliding selector sleeves, and shift forks in action — plus unlock the "Synchros OFF" crash-box test!';
        }
        const synStatus = sim.inputs.synchrosEnabled
          ? '<span class="val-green">SYNCHROS ON</span>'
          : '<span class="val-red">SYNCHROS OFF (CRASH-BOX)</span>';
        if (sim.grindTimer > 0) {
          return `${synStatus} &middot; <span class="val-red">DOG TEETH CLASHING!</span> Speed mismatch too high to lock sleeve — press clutch or match RPM.`;
        }
        const g = sim.gear;
        const fork = (g === '1' || g === '2') ? '1–2 Fork'
          : (g === '3' || g === '4') ? '3–4 Fork'
          : (g === '5' || g === 'R') ? '5–R Fork'
          : 'All Forks Centered (Neutral)';
        return `${synStatus} &middot; Active: <strong>${fork}</strong> &middot; Input <strong>${Math.round(sim.inputRpm)} RPM</strong> &middot; Output <span class="val-cyan">${Math.round(sim.outputRpm)} RPM</span>.`;
      },
      experiments: [
        {
          id: 'exp_synchro_clean',
          title: 'Watch a synchronized shift lock in',
          desc: 'In Synchro Close-Up, press Clutch (C) and shift between 1st and 2nd. Watch the shift fork slide the brass cone against the gear before the dog teeth lock.',
          check: (sim) => sim.installed.synchros && sim.stats.shiftedCleanWithSynchros >= 2
        },
        {
          id: 'exp_synchro_grind',
          title: 'Trigger a gear grind (safely!)',
          desc: 'Release the clutch (Up), rev the engine slightly, and try shifting gears WITHOUT pressing the clutch — or toggle "Synchros" OFF in the top bar!',
          check: (sim) => sim.installed.synchros && sim.stats.shiftedWithGrind,
          actionLabel: 'Demo Grind (Clutch Up)',
          actionId: 'demo_grind'
        }
      ]
    },

    {
      id: 'drivetrain',
      index: 4,
      shortName: 'Drivetrain',
      badge: 'STAGE 05 / 07',
      title: 'Driveshaft, Differential & Wheels',
      subtitle: 'Final torque multiplication, cornering physics, and rubber on asphalt.',
      partKey: 'drivetrain',
      partName: '3.90 Final Drive, Open Differential & Brakes',
      partSpec: '1,250 kg RWD Chassis · 0.31 m Tires · 13.85:1 Total 1st Gear',
      boltLabel: 'Bolt On Drivetrain',
      defaultView: 'closeup',
      closeupLabel: 'Differential Close-Up',
      problem:
        'Even after the gearbox, the output shaft still spins ~4× too fast for the tires and turns along the length of the car instead of across the axles. Worse: in a corner, the outer wheel must travel a longer arc than the inner wheel. Lock them to one solid axle and the tires scrub and hop!',
      mechanism:
        '<p>The <strong>Driveshaft</strong> sends rotation to a 90&deg; <strong>Pinion &amp; Ring Gear</strong> with a fixed <strong>3.90:1 Final Drive</strong> — multiplying torque one last time (so 1st gear totals <code>3.55 &times; 3.90 = 13.85:1</code>!).</p>' +
        '<p>Inside the ring gear sits an <strong>Open Differential</strong>: planetary bevel gears called <strong>Spider Gears</strong> bridge the left and right axle side gears. Driving straight, the whole carrier turns as one piece and spider gears stay still. Turn the steering wheel, and the spider gears begin spinning inside the carrier so the outer wheel speeds up by the exact amount the inner wheel slows down!</p>',
      takeaway:
        'Now the physics loop closes: engine torque pushes the car forward, AND road speed, aerodynamic drag, brakes, and hill gravity push straight back through the wheels into the engine!',
      liveProse(sim) {
        if (!sim.installed.drivetrain) {
          return 'Gearbox output shaft is still spinning on a test stand. Click <strong>Bolt On Drivetrain</strong> to connect the driveshaft, differential, brakes, and tires onto the road!';
        }
        const spd = sim.speedKmh.toFixed(1);
        const lRpm = Math.round(sim.wheelLeftRpm);
        const rRpm = Math.round(sim.wheelRightRpm);
        const spRpm = Math.round(Math.abs(sim.spiderRpm));
        const tot = sim.totalRatio ? `${sim.totalRatio.toFixed(2)}:1` : 'Uncoupled (N)';
        return `Road Speed <strong>${spd} km/h</strong> &middot; Total Ratio <strong>${tot}</strong> &middot; Wheels L/R: <span class="val-cyan">${lRpm}</span> / <span class="val-cyan">${rRpm} RPM</span> (Spider gears: <strong>${spRpm} RPM</strong>).`;
      },
      experiments: [
        {
          id: 'exp_diff_roll',
          title: 'Put power to the asphalt',
          desc: 'Clutch in, put it in 1st gear, add a little Gas (~1,800 RPM) and slowly release the Clutch through the Bite Zone to start rolling!',
          check: (sim) => sim.installed.drivetrain && Math.abs(sim.speedKmh) > 10
        },
        {
          id: 'exp_diff_corner',
          title: 'Watch the differential split a corner',
          desc: 'While rolling in Differential Close-Up, drag the Steer slider left or right — watch the central spider gears start spinning as outer wheel RPM rises!',
          check: (sim) => sim.installed.drivetrain && sim.stats.diffSteeredMoved
        }
      ]
    },

    {
      id: 'controls',
      index: 5,
      shortName: 'Driving',
      badge: 'STAGE 06 / 07',
      title: 'Mastering the Human Loop',
      subtitle: 'Your left foot, right foot, and right hand are the automatic transmission computer.',
      partKey: 'controls',
      partName: 'Full Telemetry & Driving Coach',
      partSpec: 'Launch · Upshift · Rev-Match Downshift · Hill Start',
      boltLabel: 'Complete Cockpit',
      defaultView: 'full',
      closeupLabel: 'Gearbox Close-Up',
      problem:
        'Every piece of hardware is now bolted onto your car. Why does driving a stick shift feel tricky at first? Because your limbs must coordinate two invisible physical matching laws: slipping the clutch gently from a standstill, and matching engine RPM to the next gear.',
      mechanism:
        '<p><strong>1. Launching from 0:</strong> Clutch down &rarr; 1st gear &rarr; hold ~1,800 RPM gas &rarr; ease Clutch up into the <strong>Bite Zone</strong> until the car starts moving, hold steady 1 second, then release completely.</p>' +
        '<p><strong>2. Upshifting (1 &rarr; 2 &rarr; 3):</strong> Lift off Gas &rarr; Clutch down &rarr; next gear &rarr; let RPM drop briefly to match the taller ratio &rarr; release Clutch smoothly &rarr; back on Gas.</p>' +
        '<p><strong>3. Rev-Matched Downshift (3 &rarr; 2):</strong> Lower gears spin the engine <em>faster</em> at the same road speed. While Clutch is down, tap <strong>Blip (B)</strong> to bump engine RPM up before releasing the clutch for a glass-smooth downshift with zero lurch!</p>',
      takeaway:
        'Once you picture the spinning flywheel meeting the clutch disc and the brass synchro matching shaft speeds, every manual driving rule stops being memorization and becomes pure physical intuition.',
      liveProse(sim) {
        if (!sim.installed.drivetrain) {
          return 'Complete the drivetrain installation (or click <strong>Complete Cockpit</strong>) to unlock the full road driving course.';
        }
        const spd = sim.speedKmh.toFixed(0);
        const rpm = Math.round(sim.engineRpm);
        const gear = sim.gear;
        if (sim.stalled) {
          return '<span class="val-red">ENGINE STALLED!</span> Press Clutch down (C) and click <strong>Start Engine (K)</strong>. Next launch, add ~1,800 RPM gas and ease through the amber Bite Zone.';
        }
        if (gear === 'N' && Math.abs(sim.speedKmh) < 1) {
          return `Idling at <strong>${rpm} RPM</strong> in Neutral. Floor Clutch (<kbd>C</kbd>), shift to <strong>1st</strong>, add slight Gas (<kbd>W</kbd>), and slowly lift Clutch!`;
        }
        // Compute helpful next-gear RPM advice
        const nextUp = { '1': '2', '2': '3', '3': '4', '4': '5' }[gear];
        let hint = '';
        if (nextUp && rpm > 3600) {
          hint = ` Good shift point — lift gas, press clutch, and upshift to <strong>${nextUp}</strong>!`;
        } else if (gear !== 'N' && gear !== '1' && gear !== 'R' && rpm < 1400 && sim.speedKmh > 10) {
          hint = ' Engine is lugging — press clutch, blip gas (B), and downshift!';
        }
        return `Driving in <strong>Gear ${gear}</strong> at <strong>${spd} km/h</strong> (${rpm} RPM) &middot; Hill Grade <strong>${sim.inputs.roadGradePct}%</strong>.${hint}`;
      },
      experiments: [
        {
          id: 'exp_drive_launch',
          title: 'Clean Launch in 1st Gear',
          desc: 'Start from 0 km/h, reach 16+ km/h in 1st gear with clutch fully released and engine running (no stall!).',
          check: (sim) => sim.stats.cleanLaunchDone
        },
        {
          id: 'exp_drive_upshift',
          title: 'Smooth Upshift 1st → 2nd',
          desc: 'Accelerate past 15 km/h in 1st, press Clutch, shift to 2nd, and accelerate smoothly.',
          check: (sim) => sim.stats.upshift12Done
        },
        {
          id: 'exp_drive_revmatch',
          title: 'Rev-Matched Downshift',
          desc: 'Above 20 km/h in 2nd or 3rd, press Clutch, shift down a gear, tap Blip (B) to raise RPM, and release Clutch cleanly!',
          check: (sim) => sim.stats.revMatchDownshiftDone
        },
        {
          id: 'exp_drive_hill',
          title: 'Conquer a Hill Start (+8% grade)',
          desc: 'Set Hill to +8%, hold Brake or P-Brake at a stop, find the Clutch bite point with ~2,200 RPM gas, release brake, and climb past 12 km/h!',
          check: (sim) => sim.stats.hillStartDone,
          actionLabel: 'Set +8% Hill',
          actionId: 'setup_hill'
        }
      ]
    },

    {
      id: 'sandbox',
      index: 6,
      shortName: 'Free Drive',
      badge: 'STAGE 07 / 07',
      title: 'Your Complete Manual Car',
      subtitle: 'Every gear, shaft, piston, and pedal working in real time. Drive and inspect anything!',
      partKey: 'controls',
      partName: 'Complete 5-Speed RWD Sports Coupe',
      partSpec: 'Click any component on the cutaway to inspect live torque & RPM',
      boltLabel: 'Car Assembled',
      defaultView: 'full',
      closeupLabel: 'Gearbox Close-Up',
      problem:
        'Nothing left to bolt on — you built a complete manual-transmission car from an empty blueprint! Now switch between Full Car Cutaway, Component Close-Ups, and the Torque & Gear Curves tab while you drive.',
      mechanism:
        '<p><strong>Watch Torque Flow Colors:</strong> <strong style="color:#d97706">Amber arrows</strong> show positive driving torque flowing from pistons to tires. Lift off the gas while moving in gear and watch them flip to <strong style="color:#0284c7">Cyan arrows</strong> — <strong>Engine Braking</strong>! The road is now driving the wheels backward through the differential and gearbox to spin the engine against compression.</p>' +
        '<p><strong>Click any component</strong> directly on the cutaway (Engine, Flywheel, Clutch, Gearbox, Differential, or Wheels) to open its live engineering telemetry card.</p>',
      takeaway:
        'A manual car is a direct mechanical conversation between combustion and pavement — just gears, friction, inertia, and your hands and feet.',
      liveProse(sim) {
        const rpm = Math.round(sim.engineRpm);
        const spd = sim.speedKmh.toFixed(1);
        const hp = sim.getHorsepower().toFixed(0);
        const flow = !sim.installed.drivetrain
          ? 'Assemble remaining parts to drive.'
          : sim.gear === 'N' || sim.clutchEngagement < 0.05
            ? '<span class="val-cyan">COASTING (DECOUPLED)</span>'
            : sim.clutchTorqueNm >= -4
              ? '<strong>ENGINE DRIVING WHEELS</strong>'
              : '<span class="val-cyan">ENGINE BRAKING (WHEELS DRIVING ENGINE)</span>';
        return `${flow} &middot; <strong>${spd} km/h</strong> in <strong>${sim.gear}</strong> &middot; <strong>${rpm} RPM</strong> (${hp} hp) &middot; Clutch temp <strong>${Math.round(sim.clutchTempC)}&deg;C</strong>.`;
      },
      experiments: [
        {
          id: 'exp_free_topgear',
          title: 'Cruise in 5th Gear (Overdrive)',
          desc: 'Row all the way up through the gears into 5th above 70 km/h and watch the output shaft spin faster than the crankshaft.',
          check: (sim) => sim.gear === '5' && sim.speedKmh > 65 && sim.clutchEngagement > 0.9
        },
        {
          id: 'exp_free_engbrake',
          title: 'Feel Engine Braking on a Downhill (-6%)',
          desc: 'Set Hill to -6% while rolling in 2nd or 3rd with zero gas — watch torque flow turn cyan as engine compression holds the car back.',
          check: (sim) => sim.installed.drivetrain && sim.inputs.roadGradePct <= -4 && sim.gear !== 'N' && sim.inputs.throttle < 0.05 && sim.speedKmh > 18 && sim.clutchTorqueNm < -10,
          actionLabel: 'Set -6% Downhill',
          actionId: 'setup_downhill'
        }
      ]
    }
  ];

  // Clickable Component Inspector Metadata (for Full Car Cutaway click hits)
  const INSPECTORS = {
    engine: {
      title: '2.0L Inline-4 Engine',
      desc: 'Converts fuel explosions into rotating crankshaft torque across a 720° four-stroke cycle (1–3–4–2 firing order). Stalls below ~420 RPM.',
      metrics: (sim) => [
        ['Crank Speed', `${Math.round(sim.engineRpm)} RPM`],
        ['Net Torque', `${Math.round(sim.engineTorqueNm)} Nm`],
        ['Power Output', `${sim.getHorsepower().toFixed(1)} hp`],
        ['Flywheel', sim.installed.flywheel ? 'Bolted (0.23 kg·m²)' : 'Missing (Jerky!)']
      ]
    },
    clutch: {
      title: 'Single-Plate Friction Clutch',
      desc: 'Squeezes an organic friction disc between the spinning flywheel and a spring-loaded pressure plate. Controlled slip in the Bite Zone launches the car smoothly.',
      metrics: (sim) => [
        ['Clamp Force', `${Math.round(sim.clutchEngagement * 100)}%`],
        ['Slip Speed', `${Math.round(sim.clutchSlipRpm)} RPM`],
        ['Heat Power', `${(sim.clutchHeatWatts / 1000).toFixed(2)} kW`],
        ['Disc Temp', `${Math.round(sim.clutchTempC)} °C`]
      ]
    },
    gearbox: {
      title: '5-Speed + Reverse Gearbox',
      desc: 'Constant-mesh gears always spin on the output shaft. Brass synchronizer cones match shaft speeds before sliding dog sleeves lock your chosen gear ratio.',
      metrics: (sim) => [
        ['Selected Gear', sim.gear === 'N' ? 'Neutral' : `Gear ${sim.gear} (${sim.activeGearRatio.toFixed(2)}:1)`],
        ['Input Shaft', `${Math.round(sim.inputRpm)} RPM`],
        ['Countershaft', `${Math.round(sim.counterRpm)} RPM`],
        ['Output Shaft', `${Math.round(sim.outputRpm)} RPM`]
      ]
    },
    differential: {
      title: '3.90:1 Final Drive & Open Diff',
      desc: 'Turns power 90° to the rear axles, multiplies torque 3.90×, and uses internal spider gears so outer wheels spin faster around turns.',
      metrics: (sim) => [
        ['Final Drive', '3.90 : 1'],
        ['Total Ratio', sim.totalRatio ? `${sim.totalRatio.toFixed(2)} : 1` : 'Neutral'],
        ['Left / Right', `${Math.round(sim.wheelLeftRpm)} / ${Math.round(sim.wheelRightRpm)} RPM`],
        ['Spider Gears', `${Math.round(Math.abs(sim.spiderRpm))} RPM`]
      ]
    },
    wheels: {
      title: 'Rear Drive Tires & Brakes',
      desc: 'Converts axle torque into forward traction force (capped at ~6,400 N tire grip). Road drag, braking, and hill gravity push straight back into the engine.',
      metrics: (sim) => [
        ['Road Speed', `${sim.speedKmh.toFixed(1)} km/h`],
        ['Wheel Torque', `${Math.round(sim.wheelTorqueNm)} Nm`],
        ['Road Grade', `${sim.inputs.roadGradePct}%`],
        ['Tire Grip', sim.tireSlip > 0.15 ? 'SPINNING!' : 'Hooked Up']
      ]
    }
  };

  NS.STAGES = STAGES;
  NS.INSPECTORS = INSPECTORS;
})(window.ManualCar);
