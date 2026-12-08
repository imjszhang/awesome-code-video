// ESCAPE 2 — LEVEL 2: THE CRYO-OPTICS LABORATORY — Diegetic Close-Up Puzzles
(function (global) {
  'use strict';

  const Level2Puzzles = {};

  // Pure circuit solver helper (also tested in automated verification!)
  Level2Puzzles.evaluateCircuit = (switches, hasFuse6, hasFuse8) => {
    // switches: 3x4 boolean matrix [railIdx][busIdx], buses = [2, 4, 6, 8]
    const buses = [2, 4, 6, 8];
    const busAvail = [true, true, !!hasFuse6, !!hasFuse8];
    const targets = [12, 18, 10]; // Terminal, Laser, Cryo
    const railVolts = [0, 0, 0];
    const busLoad = [0, 0, 0, 0];

    for (let r = 0; r < 3; r++) {
      for (let b = 0; b < 4; b++) {
        if (switches[r][b] && busAvail[b]) {
          railVolts[r] += buses[b];
          busLoad[b]++;
        }
      }
    }
    const overloaded = busLoad.some((c) => c > 2);
    const exactMatch = railVolts.every((v, i) => v === targets[i]);
    return {
      railVolts,
      targets,
      busLoad,
      overloaded,
      solved: exactMatch && !overloaded,
    };
  };

  // 1. HIGH-VOLTAGE CIRCUIT JUNCTION BOX
  Level2Puzzles.openJunctionBox = (app, level2) => {
    const f = app.state.flags;
    let hasF6 = !!f.l2_fuse6_installed;
    let hasF8 = !!f.l2_fuse8_installed;
    const solvedAlready = !!f.l2_power_solved;

    const switches = solvedAlready
      ? [[true, true, true, false], [false, true, true, true], [true, false, false, true]]
      : (f.l2_switches ? f.l2_switches.map((r) => r.slice()) : [
          [false, true, false, false],
          [false, false, false, false],
          [true, false, false, false],
        ]);

    const railNames = ['CRT TERMINAL (12V)', 'RUBY LASER (18V)', 'CRYO THERMAL (10V)'];
    const busVolts = [2, 4, 6, 8];

    PuzzleUI.open({
      title: 'High-Voltage Power Distribution Junction',
      subtitle: 'Socket missing fuses & balance all 3 rails (Max 2 rails per voltage bus!)',
      wide: true,
      bodyHTML: `
        <div class="circuit-stage">
          <div class="fuse-bar">
            <div class="fuse-slot installed"><span>2V BUS</span><strong>OK</strong></div>
            <div class="fuse-slot installed"><span>4V BUS</span><strong>OK</strong></div>
            <button class="fuse-slot ${hasF6 ? 'installed' : 'missing'}" id="slot-fuse6">
              <span>6V BUS</span><strong>${hasF6 ? 'INSTALLED' : '+ INSERT 6V FUSE'}</strong>
            </button>
            <button class="fuse-slot ${hasF8 ? 'installed' : 'missing'}" id="slot-fuse8">
              <span>8V BUS</span><strong>${hasF8 ? 'INSTALLED' : '+ INSERT 8V FUSE'}</strong>
            </button>
          </div>
          <div class="bus-loads-row" id="bus-loads"></div>
          <div class="rails-grid" id="rails-grid"></div>
          <p class="puzzle-flavor" id="circuit-msg"></p>
        </div>
      `,
      onMount: (el) => {
        const loadsEl = el.querySelector('#bus-loads');
        const railsEl = el.querySelector('#rails-grid');
        const msgEl = el.querySelector('#circuit-msg');

        const render = () => {
          const res = Level2Puzzles.evaluateCircuit(switches, hasF6, hasF8);

          loadsEl.innerHTML = busVolts.map((v, b) => {
            const avail = b < 2 || (b === 2 ? hasF6 : hasF8);
            const over = res.busLoad[b] > 2;
            return `<div class="bus-pill ${over ? 'over' : (!avail ? 'off' : '')}">
              ${v}V Bus Load: <strong>${avail ? `${res.busLoad[b]}/2` : 'NO FUSE'}</strong> ${over ? '⚠ OVERLOAD' : ''}
            </div>`;
          }).join('');

          railsEl.innerHTML = railNames.map((name, r) => {
            const v = res.railVolts[r];
            const tgt = res.targets[r];
            const ok = v === tgt && !res.overloaded;
            const angle = Math.min(75, Math.max(-75, ((v / 20) * 150) - 75));
            return `
              <div class="rail-card ${ok ? 'ok' : ''}">
                <div class="rail-head">
                  <span>${name}</span>
                  <strong class="volt-num ${ok ? 'ok' : (v > tgt ? 'high' : '')}">${v}V / ${tgt}V</strong>
                </div>
                <svg viewBox="0 0 180 76" class="meter-svg">
                  <path d="M 20 68 A 70 70 0 0 1 160 68" fill="none" stroke="#2c3a44" stroke-width="10"/>
                  <path d="M 75 8 A 70 70 0 0 1 115 12" fill="none" stroke="#2ee87c" stroke-width="6" opacity="0.5"/>
                  <line x1="90" y1="68" x2="90" y2="16" stroke="${ok ? '#38ff8c' : '#ffaa3a'}" stroke-width="3.5"
                    stroke-linecap="round" style="transform-origin:90px 68px; transform:rotate(${angle}deg); transition:transform 0.25s;"/>
                  <circle cx="90" cy="68" r="6" fill="#9fb2be"/>
                </svg>
                <div class="rail-toggles">
                  ${busVolts.map((bv, b) => {
                    const avail = b < 2 || (b === 2 ? hasF6 : hasF8);
                    const on = switches[r][b] && avail;
                    return `<button class="toggle-chip ${on ? 'on' : ''}" data-r="${r}" data-b="${b}" ${!avail || app.state.hasFlag('l2_power_solved') ? 'disabled' : ''}>+${bv}V</button>`;
                  }).join('')}
                </div>
              </div>
            `;
          }).join('');

          railsEl.querySelectorAll('.toggle-chip').forEach((btn) => {
            btn.onclick = () => {
              const r = Number(btn.dataset.r), b = Number(btn.dataset.b);
              switches[r][b] = !switches[r][b];
              app.state.flags.l2_switches = switches.map((row) => row.slice());
              app.sound.playClick(switches[r][b] ? 1.25 : 0.85);
              render();
              const check = Level2Puzzles.evaluateCircuit(switches, hasF6, hasF8);
              if (check.solved && !app.state.hasFlag('l2_power_solved')) {
                app.state.setFlag('l2_power_solved', true);
                app.sound.playLaserPulse();
                app.sound.playUnlock();
                if (level2 && level2.syncVisuals) level2.syncVisuals();
                app.updateHUD();
                PuzzleUI.toast('ALL 3 POWER RAILS BALANCED! CRT Terminal & Ruby Laser Emitter ONLINE!', 'success', 4800);
                setTimeout(() => PuzzleUI.close(), 900);
              }
            };
          });

          if (res.solved) {
            msgEl.innerHTML = '<strong style="color:#45ff98">✓ POWER DISTRIBUTION STABILIZED — LASER & CRT ONLINE</strong>';
          } else if (res.overloaded) {
            msgEl.innerHTML = '<strong style="color:#ff6b6b">⚠ BUS AMPERAGE OVERLOAD! Each voltage bus can feed at most 2 rails simultaneously.</strong>';
          } else if (!hasF6 || !hasF8) {
            msgEl.textContent = 'Missing fuse cartridges! Check the lab bench drawer and inside the chemical fume hood.';
          } else {
            msgEl.textContent = 'Toggle voltage taps so Terminal=12V, Laser=18V, Cryo=10V with no bus exceeding 2/2 load.';
          }
        };

        el.querySelector('#slot-fuse6').onclick = (e) => {
          if (hasF6) return;
          if (app.state.hasItem('fuse_drawer')) {
            hasF6 = true;
            app.state.setFlag('l2_fuse6_installed', true);
            app.state.removeItem('fuse_drawer');
            app.sound.playClick(1.3);
            e.currentTarget.className = 'fuse-slot installed';
            e.currentTarget.innerHTML = '<span>6V BUS</span><strong>INSTALLED</strong>';
            app.updateHUD();
            render();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the 6V Ceramic Fuse (inspect the stainless steel lab bench drawer).', 'warn');
          }
        };

        el.querySelector('#slot-fuse8').onclick = (e) => {
          if (hasF8) return;
          if (app.state.hasItem('fuse_hood')) {
            hasF8 = true;
            app.state.setFlag('l2_fuse8_installed', true);
            app.state.removeItem('fuse_hood');
            app.sound.playClick(1.35);
            e.currentTarget.className = 'fuse-slot installed';
            e.currentTarget.innerHTML = '<span>8V BUS</span><strong>INSTALLED</strong>';
            app.updateHUD();
            render();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the 8V High-Load Fuse (slide open the glass Fume Hood sash).', 'warn');
          }
        };

        render();
      },
    });
  };

  // 2. SAMPLE VIALS & WHITEBOARD CLOSE-UP INSPECTION
  Level2Puzzles.openVials = (app) => {
    app.state.addClue('l2_vials', 'Spectral Sample Vials', 'Vials on bench: Yellow(590nm)=#4, Blue(450nm)=#2, Red(650nm)=#9, Green(530nm)=#7. Shortest → Longest wavelength: B-G-Y-R = 2749.');
    app.updateHUD();
    PuzzleUI.open({
      title: 'Optical Calibration Rack — Fluorescent Sample Vials',
      subtitle: 'Examine the etched specimen digits & compare with the Wavelength Chart',
      allowUV: true,
      bodyHTML: `
        <div class="vials-stage">
          <div class="vial-card"><div class="vial-glass yellow"><span>#4</span></div><div class="vial-meta">Sodium Vapor<br><strong>590 nm (Yellow)</strong></div></div>
          <div class="vial-card"><div class="vial-glass blue"><span>#2</span></div><div class="vial-meta">Cobalt Argon<br><strong>450 nm (Blue)</strong></div></div>
          <div class="vial-card"><div class="vial-glass red"><span>#9</span></div><div class="vial-meta">Ruby Helium<br><strong>650 nm (Red)</strong></div></div>
          <div class="vial-card"><div class="vial-glass green"><span>#7</span></div><div class="vial-meta">Emerald Mercury<br><strong>530 nm (Green)</strong></div></div>
        </div>
        <div class="uv-hidden-box compact" style="margin-top:16px">
          <div class="uv-visible-note">Whiteboard Protocol: "Order vials from shortest to longest wavelength (nm)"</div>
          <div class="uv-secret-reveal">UV LAB NOTE: 450nm (#2) → 530nm (#7) → 590nm (#4) → 650nm (#9)</div>
        </div>
      `,
    });
  };

  // 3. VANCE-OS 1968 CRT MAINFRAME TERMINAL
  Level2Puzzles.openTerminal = (app, level2) => {
    const powered = app.state.hasFlag('l2_power_solved');
    const cryoOpen = app.state.hasFlag('l2_cryo_solved');

    if (!powered) {
      app.sound.playError();
      PuzzleUI.toast('CRT Mainframe has NO POWER! Balance the High-Voltage Junction Box first.', 'warn');
      return;
    }

    let codeInput = cryoOpen ? '2749' : '';
    const logLines = [
      'VANCE-OS v2.4 (MERIDIAN CRYO-OPTICS LAB // 1968)',
      '--------------------------------------------------',
      'OPTICAL BUS:   ONLINE (18.0V)',
      'CRYO THERMAL:  STANDBY (10.0V)',
      `CRYO CHAMBER:  ${cryoOpen ? 'THAWED & OPEN' : 'LOCKED [-196°C] — CONTAINS DICHROIC MIRROR'}`,
      '',
      'LOG_04.TXT: "Cryo override passkey = 4-digit spectral',
      '  code from bench vials (shortest -> longest wavelength)."',
    ];

    PuzzleUI.open({
      title: 'VANCE-OS 1968 — Cryo Mainframe Terminal',
      subtitle: 'Enter the 4-digit spectral override code to thaw the Cryogenic Chamber',
      bodyHTML: `
        <div class="crt-shell">
          <div class="crt-screen-box" id="crt-log">${logLines.join('\n')}</div>
          <div class="crt-input-row">
            <span class="crt-prompt">OVERRIDE &gt;</span>
            <div class="crt-code-display" id="crt-code">${codeInput || '____'}</div>
            <button class="btn-crt" id="crt-clear">CLR</button>
            <button class="btn-crt exec" id="crt-exec">EXECUTE</button>
          </div>
          <div class="crt-keypad" id="crt-keypad">
            ${[1,2,3,4,5,6,7,8,9,0].map((n) => `<button class="crt-key" data-n="${n}">${n}</button>`).join('')}
          </div>
        </div>
      `,
      onMount: (el) => {
        const logEl = el.querySelector('#crt-log');
        const codeEl = el.querySelector('#crt-code');

        const updateDisplay = () => {
          codeEl.textContent = codeInput.padEnd(4, '_');
        };

        const submit = () => {
          if (app.state.hasFlag('l2_cryo_solved')) return;
          if (codeInput === '2749') {
            app.state.setFlag('l2_cryo_solved', true);
            app.sound.playSteamHiss();
            app.sound.playUnlock();
            logEl.textContent += '\n\n> OVERRIDE 2749 ACCEPTED!\n> VENTING LIQUID NITROGEN...\n> CRYO CHAMBER UNSEALED. COLLECT DICHROIC MIRROR.';
            logEl.scrollTop = logEl.scrollHeight;
            if (level2 && level2.syncVisuals) level2.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Cryo Chamber thawed & opened! Collect the Dichroic Mirror from inside the pod!', 'success', 4800);
            setTimeout(() => PuzzleUI.close(), 1100);
          } else {
            app.sound.playError();
            logEl.textContent += `\n> OVERRIDE ${codeInput || '----'} : ACCESS DENIED (INVALID SPECTRUM)`;
            logEl.scrollTop = logEl.scrollHeight;
            codeInput = '';
            updateDisplay();
          }
        };

        el.querySelectorAll('.crt-key').forEach((btn) => {
          btn.onclick = () => {
            if (app.state.hasFlag('l2_cryo_solved')) return;
            if (codeInput.length < 4) {
              codeInput += btn.dataset.n;
              app.sound.playClick(1.25);
              updateDisplay();
            }
          };
        });
        el.querySelector('#crt-clear').onclick = () => {
          if (app.state.hasFlag('l2_cryo_solved')) return;
          codeInput = '';
          app.sound.playClick(0.8);
          updateDisplay();
        };
        el.querySelector('#crt-exec').onclick = submit;

        const keyHandler = (e) => {
          if (!PuzzleUI.isOpen) return;
          if (e.key >= '0' && e.key <= '9' && codeInput.length < 4) {
            codeInput += e.key;
            app.sound.playClick(1.25);
            updateDisplay();
          } else if (e.key === 'Backspace') {
            codeInput = codeInput.slice(0, -1);
            updateDisplay();
          } else if (e.key === 'Enter') {
            submit();
          }
        };
        window.addEventListener('keydown', keyHandler);
        return () => window.removeEventListener('keydown', keyHandler);
      },
    });
  };

  global.Level2Puzzles = Level2Puzzles;
})(typeof window !== 'undefined' ? window : globalThis);
