// ESCAPE 2 — LEVEL 4: THE SUB-LEVEL CORE — Diegetic Finale Puzzles
(function (global) {
  'use strict';

  const Level4Puzzles = {};

  // -------------------------------------------------------------------------
  // 1. COUPLED COOLANT PRESSURE MANIFOLD (Pure Math Exported for Verification)
  // -------------------------------------------------------------------------
  Level4Puzzles.computePressures = (valves) => {
    const [v0, v1, v2, v3] = valves;
    const A = 1 + 2 * v0 + 1 * v1 - 1 * v2 + 1 * v3;
    const B = 0 + 1 * v0 + 2 * v1 + 1 * v2 - 1 * v3;
    const C = 1 + 0 * v0 - 1 * v1 + 2 * v2 + 1 * v3;
    return {
      gauges: [A, B, C],
      target: 5,
      solved: A === 5 && B === 5 && C === 5,
    };
  };

  Level4Puzzles.openCoolantManifold = (app, level4) => {
    const solved = app.state.hasFlag('l4_valves_solved');
    const valves = solved ? [2, 1, 2, 1] : (app.state.flags.l4_valves || [0, 0, 0, 0]).slice();
    const valveLabels = [
      { name: 'Valve I',   desc: '+2 A  |  +1 B' },
      { name: 'Valve II',  desc: '+1 A  |  +2 B  |  −1 C' },
      { name: 'Valve III', desc: '−1 A  |  +1 B  |  +2 C' },
      { name: 'Valve IV',  desc: '+1 A  |  −1 B  |  +1 C' },
    ];

    PuzzleUI.open({
      title: 'Sub-Level Coolant Pressure Manifold — Lock #1',
      subtitle: 'Turn the four cast-iron handwheels (0–3 turns) to stabilize Gauges A, B, C to exact 5.0 BAR',
      wide: true,
      bodyHTML: `
        <div class="manifold-stage">
          <div class="gauges-row" id="manifold-gauges"></div>
          <div class="valves-row" id="manifold-valves"></div>
          <p class="puzzle-flavor" id="manifold-status"></p>
        </div>
      `,
      onMount: (el) => {
        const gEl = el.querySelector('#manifold-gauges');
        const vEl = el.querySelector('#manifold-valves');
        const sEl = el.querySelector('#manifold-status');

        const render = () => {
          const res = Level4Puzzles.computePressures(valves);
          const names = ['GAUGE A (Core)', 'GAUGE B (Jacket)', 'GAUGE C (Return)'];
          gEl.innerHTML = res.gauges.map((val, i) => {
            const ok = val === 5;
            const pct = Math.max(0, Math.min(100, (val / 10) * 100));
            return `
              <div class="gauge-card ${ok ? 'ok' : (val > 5 ? 'over' : '')}">
                <div class="gauge-name">${names[i]}</div>
                <div class="gauge-val">${val.toFixed(1)} BAR</div>
                <div class="gauge-bar"><div class="gauge-fill" style="width:${pct}%"></div><div class="gauge-target-line"></div></div>
                <div class="gauge-tgt">Target: 5.0 BAR</div>
              </div>
            `;
          }).join('');

          vEl.innerHTML = valveLabels.map((vl, i) => `
            <div class="valve-unit">
              <button class="valve-wheel" data-idx="${i}" ${app.state.hasFlag('l4_valves_solved') ? 'disabled' : ''}>
                <svg viewBox="0 0 100 100" style="transform:rotate(${valves[i] * 90}deg); transition:transform 0.3s;">
                  <circle cx="50" cy="50" r="38" fill="none" stroke="#c85334" stroke-width="10"/>
                  <line x1="50" y1="12" x2="50" y2="88" stroke="#9e3d24" stroke-width="7"/>
                  <line x1="12" y1="50" x2="88" y2="50" stroke="#9e3d24" stroke-width="7"/>
                  <circle cx="50" cy="50" r="11" fill="#d9b468" stroke="#2c1d10" stroke-width="2"/>
                  <circle cx="50" cy="14" r="4.5" fill="#fff0c0"/>
                </svg>
              </button>
              <div class="valve-title">${vl.name} <strong>[${valves[i]}/3]</strong></div>
              <div class="valve-desc">${vl.desc}</div>
            </div>
          `).join('');

          vEl.querySelectorAll('.valve-wheel').forEach((btn) => {
            btn.onclick = () => {
              if (app.state.hasFlag('l4_valves_solved')) return;
              const idx = Number(btn.dataset.idx);
              valves[idx] = (valves[idx] + 1) % 4;
              app.state.flags.l4_valves = valves.slice();
              app.sound.playSteamHiss();
              render();
              const check = Level4Puzzles.computePressures(valves);
              if (check.solved) {
                app.state.setFlag('l4_valves_solved', true);
                app.state.addItem('mag_key');
                app.state.addItem('logic_chip');
                app.sound.playUnlock();
                if (level4 && level4.syncVisuals) level4.syncVisuals();
                app.updateHUD();
                PuzzleUI.toast('COOLANT STABILIZED! Hydraulic Lock #1 Released & Tool Locker Opened (+Magnetic Key & Logic Patch)!', 'success', 5200);
                setTimeout(() => PuzzleUI.close(), 950);
              }
            };
          });

          sEl.innerHTML = res.solved
            ? '<strong style="color:#4cff98">✓ EQUILIBRIUM LOCKED — HYDRAULIC LOCK #1 DISENGAGED</strong>'
            : 'Click any cast-iron valve wheel to advance turns (0 → 1 → 2 → 3 → 0). Match all three gauges to 5.0 BAR.';
        };
        render();
      },
    });
  };

  // -------------------------------------------------------------------------
  // 2. 5x5 PLASMA CONDUIT ROUTING MATRIX (UV-REVEALED FAULTS — Lock #2)
  // -------------------------------------------------------------------------
  // Bitmask ports: N=1, E=2, S=4, W=8
  Level4Puzzles.CONDUIT_TYPES = [
    ['corner',   'corner',   'corner',   'straight', 'corner'],
    ['straight', 'straight', 'corner',   'fault',    'straight'],
    ['straight', 'tee',      'fault',    'corner',   'straight'],
    ['corner',   'corner',   'straight', 'corner',   'corner'],
    ['straight', 'corner',   'straight', 'corner',   'straight'],
  ];

  Level4Puzzles.INITIAL_CONDUIT_ROTS = [
    [0, 3, 1, 0, 2],
    [1, 1, 2, 0, 1],
    [0, 1, 0, 3, 0],
    [2, 2, 0, 1, 0],
    [1, 0, 1, 2, 0],
  ];

  Level4Puzzles.SOLVED_CONDUIT_ROTS = [
    [0, 1, 3, 0, 2],
    [1, 0, 2, 0, 1],
    [1, 3, 0, 1, 1],
    [2, 0, 1, 3, 0],
    [1, 0, 1, 2, 0],
  ];

  Level4Puzzles.tileMask = (type, rot) => {
    const r = ((rot % 4) + 4) % 4;
    if (type === 'straight') return r % 2 === 0 ? 5 : 10; // N|S or E|W
    if (type === 'corner')   return [3, 6, 12, 9][r];     // NE, ES, SW, WN
    if (type === 'tee')      return [11, 7, 14, 13][r];   // NEW, NES, ESW, SWN
    if (type === 'fault')    return 15;                   // Shorted node accepts all sides -> triggers FAULT!
    return 0;
  };

  Level4Puzzles.evaluateConduitGrid = (rots) => {
    const types = Level4Puzzles.CONDUIT_TYPES;
    const powered = Array.from({ length: 5 }, () => Array(5).fill(false));
    const queue = [];
    let faultHit = false;

    // Input enters (2, 0) from West (bit 8)
    const startMask = Level4Puzzles.tileMask(types[2][0], rots[2][0]);
    if (startMask & 8) {
      powered[2][0] = true;
      queue.push([2, 0]);
    }

    const dirs = [
      [-1, 0, 1, 4], // N -> S
      [0,  1, 2, 8], // E -> W
      [1,  0, 4, 1], // S -> N
      [0, -1, 8, 2], // W -> E
    ];

    while (queue.length > 0) {
      const [r, c] = queue.shift();
      if (types[r][c] === 'fault') {
        faultHit = true;
        continue;
      }
      const m = Level4Puzzles.tileMask(types[r][c], rots[r][c]);
      for (const [dr, dc, outBit, inBit] of dirs) {
        if (!(m & outBit)) continue;
        const nr = r + dr, nc = c + dc;
        if (nr < 0 || nr >= 5 || nc < 0 || nc >= 5) continue;
        if (powered[nr][nc]) continue;
        const nm = Level4Puzzles.tileMask(types[nr][nc], rots[nr][nc]);
        if (nm & inBit) {
          powered[nr][nc] = true;
          if (types[nr][nc] === 'fault') {
            faultHit = true;
          } else {
            queue.push([nr, nc]);
          }
        }
      }
    }

    const outCore = powered[0][2] && !!(Level4Puzzles.tileMask(types[0][2], rots[0][2]) & 1);
    const outLock = powered[2][4] && !!(Level4Puzzles.tileMask(types[2][4], rots[2][4]) & 2);
    return {
      powered,
      faultHit,
      outCore,
      outLock,
      solved: outCore && outLock && !faultHit,
    };
  };

  Level4Puzzles.openConduitMatrix = (app, level4) => {
    const solvedAlready = app.state.hasFlag('l4_conduit_solved');
    const rots = solvedAlready
      ? Level4Puzzles.SOLVED_CONDUIT_ROTS.map((r) => r.slice())
      : (app.state.flags.l4_conduit_rots
          ? app.state.flags.l4_conduit_rots.map((r) => r.slice())
          : Level4Puzzles.INITIAL_CONDUIT_ROTS.map((r) => r.slice()));

    const renderTileSVG = (type, rot, isPowered, faultHit) => {
      if (type === 'fault') {
        const col = isPowered ? '#ff3b3b' : '#4a5562';
        return `<svg viewBox="0 0 60 60" class="conduit-svg">
          <rect x="6" y="6" width="48" height="48" rx="6" fill="#181c22" stroke="${col}" stroke-width="2.5"/>
          <path d="M18 18 L42 42 M42 18 L18 42" stroke="${isPowered ? '#ff4444' : '#6c7684'}" stroke-width="4" class="fault-x"/>
          <text x="30" y="52" text-anchor="middle" fill="#ff5e5e" font-size="9" font-family="monospace" class="fault-lbl">FAULT</text>
        </svg>`;
      }
      const stroke = isPowered ? (faultHit ? '#ff6a45' : '#42f6ff') : '#596b7d';
      const glow = isPowered && !faultHit ? 'filter:drop-shadow(0 0 5px #38f4ff)' : '';
      let path = '';
      if (type === 'straight') path = 'M30 0 L30 60';
      else if (type === 'corner') path = 'M30 0 L30 30 L60 30';
      else if (type === 'tee') path = 'M0 30 L60 30 M30 0 L30 30';
      return `<svg viewBox="0 0 60 60" class="conduit-svg" style="transform:rotate(${rot * 90}deg); ${glow}">
        <path d="${path}" fill="none" stroke="${stroke}" stroke-width="10" stroke-linecap="butt" stroke-linejoin="round"/>
        <circle cx="30" cy="30" r="6" fill="${stroke}"/>
      </svg>`;
    };

    PuzzleUI.open({
      title: 'East Server Plasma Conduit Matrix — Lock #2',
      subtitle: 'Route plasma from LEFT Source to BOTH TOP (Core) & RIGHT (Lock #2) — Toggle UV to see shorted Fault nodes!',
      allowUV: true,
      wide: true,
      bodyHTML: `
        <div class="conduit-stage">
          <div class="conduit-top-label" id="out-core-lbl">▲ CORE STABILIZER OUTPUT (Col 3)</div>
          <div class="conduit-mid-row">
            <div class="conduit-side-lbl">GEN<br>IN ▶</div>
            <div class="conduit-grid" id="conduit-grid"></div>
            <div class="conduit-side-lbl" id="out-lock-lbl">▶ LOCK #2<br>RELAY</div>
          </div>
          <p class="puzzle-flavor" id="conduit-status"></p>
        </div>
      `,
      onMount: (el) => {
        const gridEl = el.querySelector('#conduit-grid');
        const statusEl = el.querySelector('#conduit-status');
        const coreLbl = el.querySelector('#out-core-lbl');
        const lockLbl = el.querySelector('#out-lock-lbl');

        const render = () => {
          const res = Level4Puzzles.evaluateConduitGrid(rots);
          coreLbl.classList.toggle('lit', res.outCore && !res.faultHit);
          lockLbl.classList.toggle('lit', res.outLock && !res.faultHit);

          let html = '';
          for (let r = 0; r < 5; r++) {
            for (let c = 0; c < 5; c++) {
              const type = Level4Puzzles.CONDUIT_TYPES[r][c];
              const pwr = res.powered[r][c];
              html += `<button class="conduit-cell ${type === 'fault' ? 'is-fault' : ''} ${pwr ? 'powered' : ''}" data-r="${r}" data-c="${c}">
                ${renderTileSVG(type, rots[r][c], pwr, res.faultHit)}
              </button>`;
            }
          }
          gridEl.innerHTML = html;

          gridEl.querySelectorAll('.conduit-cell').forEach((btn) => {
            btn.onclick = () => {
              if (app.state.hasFlag('l4_conduit_solved')) return;
              const r = Number(btn.dataset.r), c = Number(btn.dataset.c);
              if (Level4Puzzles.CONDUIT_TYPES[r][c] === 'fault') {
                app.sound.playError();
                PuzzleUI.toast('Shorted Fault Node — cannot rotate! Route plasma AROUND it.', 'warn');
                return;
              }
              rots[r][c] = (rots[r][c] + 1) % 4;
              app.state.flags.l4_conduit_rots = rots.map((row) => row.slice());
              app.sound.playClick(1.15);
              render();

              const check = Level4Puzzles.evaluateConduitGrid(rots);
              if (check.solved) {
                app.state.setFlag('l4_conduit_solved', true);
                app.sound.playLaserPulse();
                app.sound.playUnlock();
                if (level4 && level4.syncVisuals) level4.syncVisuals();
                app.updateHUD();
                PuzzleUI.toast('PLASMA CONDUIT LOCKED! Hydraulic Lock #2 Disengaged!', 'success', 4800);
                setTimeout(() => PuzzleUI.close(), 900);
              }
            };
          });

          if (res.solved) {
            statusEl.innerHTML = '<strong style="color:#4cff98">✓ DUAL-BRANCH CIRCUIT ENERGIZED — HYDRAULIC LOCK #2 RELEASED</strong>';
          } else if (res.faultHit) {
            statusEl.innerHTML = '<strong style="color:#ff6060">⚠ SHORT CIRCUIT! Plasma entered a FAULT node. Toggle UV [U] to highlight shorted tiles and route around them!</strong>';
          } else {
            statusEl.textContent = 'Click tiles to rotate 90°. Connect Left Source → BOTH Top Core (Col 3) and Right Lock #2 Relay.';
          }
        };
        render();
      },
    });
  };

  // -------------------------------------------------------------------------
  // 3. CHRONOMETER MASTER LOGIC LOCK (Unique Deduction: 4 - 1 - 7 - 2)
  // -------------------------------------------------------------------------
  Level4Puzzles.validateMasterCode = (digits) => {
    const [d1, d2, d3, d4] = digits;
    const inRange = digits.every((d) => Number.isInteger(d) && d >= 1 && d <= 8);
    const distinct = new Set(digits).size === 4;
    const r1 = d1 === 2 * d4;
    const r2 = d2 + d3 === 8;
    const r3 = d3 - d1 === 3;
    const r4 = d1 + d2 + d3 + d4 === 14;
    return {
      inRange,
      distinct,
      rules: [r1, r2, r3, r4],
      solved: inRange && distinct && r1 && r2 && r3 && r4,
    };
  };

  Level4Puzzles.openMasterConsole = (app, level4) => {
    let hasKey = app.state.hasFlag('l4_master_key');
    let hasChip = app.state.hasFlag('l4_master_chip');
    const solved = app.state.hasFlag('l4_master_solved');
    const digits = solved ? [4, 1, 7, 2] : (app.state.flags.l4_master_digits || [1, 2, 3, 4]).slice();

    PuzzleUI.open({
      title: 'Meridian Chronometer Master Override — Lock #3',
      subtitle: 'Insert Magnetic Key & Logic Patch, then deduce the unique 4-digit override (distinct 1–8)',
      allowUV: true,
      wide: true,
      bodyHTML: `
        <div class="master-stage">
          <div class="gear-slots-row">
            <button class="btn-brass ${hasKey ? 'done' : ''}" id="mst-key">
              ${hasKey ? '✓ Magnetic Key Inserted' : 'Insert Magnetic Override Key'}
            </button>
            <button class="btn-brass ${hasChip ? 'done' : ''}" id="mst-chip">
              ${hasChip ? '✓ Logic Patch Socketed' : 'Insert Logic Patch Module'}
            </button>
          </div>
          <div class="master-rules" id="mst-rules"></div>
          <div class="tumblers-row" id="mst-tumblers">
            ${digits.map((d, i) => `
              <div class="tumbler">
                <small style="color:#8cb8cf">D${i + 1}</small>
                <button class="tumb-btn" data-idx="${i}" data-dir="1">▲</button>
                <div class="tumb-val" id="mst-val-${i}">${d}</div>
                <button class="tumb-btn" data-idx="${i}" data-dir="-1">▼</button>
              </div>
            `).join('')}
          </div>
          <div class="btn-row" style="justify-content:center; margin-top:12px;">
            <button class="btn-accent" id="mst-engage">
              ${solved ? '✓ Lock #3 Disengaged' : 'ENGAGE MASTER OVERRIDE'}
            </button>
          </div>
          <div class="uv-hidden-box compact" style="margin-top:12px;">
            <div class="uv-visible-note">All four digits are distinct integers from 1 to 8</div>
            <div class="uv-secret-reveal">UV VERIFICATION STAMP: D2 IS THE SMALLEST DIGIT (D2 = 1)</div>
          </div>
        </div>
      `,
      onMount: (el) => {
        const rulesEl = el.querySelector('#mst-rules');
        const render = () => {
          const v = Level4Puzzles.validateMasterCode(digits);
          const labels = [
            `Rule I: D1 = 2 × D4`,
            `Rule II: D2 + D3 = 8`,
            `Rule III: D3 − D1 = 3`,
            `Rule IV: D1 + D2 + D3 + D4 = 14`,
            `Distinct Digits (1–8)`,
          ];
          const states = [...v.rules, v.distinct];
          rulesEl.innerHTML = labels.map((lb, i) => `
            <div class="rule-pill ${states[i] ? 'ok' : ''}">${states[i] ? '✓' : '○'} ${lb}</div>
          `).join('');
          digits.forEach((d, i) => {
            el.querySelector(`#mst-val-${i}`).textContent = d;
          });
        };

        el.querySelector('#mst-key').onclick = (e) => {
          if (hasKey) return;
          if (app.state.hasItem('mag_key')) {
            hasKey = true;
            app.state.setFlag('l4_master_key', true);
            app.state.removeItem('mag_key');
            app.sound.playClick(1.25);
            e.target.textContent = '✓ Magnetic Key Inserted';
            e.target.classList.add('done');
            app.updateHUD();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Magnetic Override Key (stabilize the Coolant Pressure Manifold).', 'warn');
          }
        };

        el.querySelector('#mst-chip').onclick = (e) => {
          if (hasChip) return;
          if (app.state.hasItem('logic_chip')) {
            hasChip = true;
            app.state.setFlag('l4_master_chip', true);
            app.state.removeItem('logic_chip');
            app.sound.playClick(1.3);
            e.target.textContent = '✓ Logic Patch Socketed';
            e.target.classList.add('done');
            app.updateHUD();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Logic Patch Module (stabilize the Coolant Pressure Manifold).', 'warn');
          }
        };

        el.querySelectorAll('.tumb-btn').forEach((btn) => {
          btn.onclick = () => {
            if (app.state.hasFlag('l4_master_solved')) return;
            const idx = Number(btn.dataset.idx);
            const dir = Number(btn.dataset.dir);
            digits[idx] = ((digits[idx] - 1 + dir + 8) % 8) + 1;
            app.state.flags.l4_master_digits = digits.slice();
            app.sound.playClick(0.95 + digits[idx] * 0.05);
            render();
          };
        });

        el.querySelector('#mst-engage').onclick = () => {
          if (app.state.hasFlag('l4_master_solved')) return;
          if (!hasKey || !hasChip) {
            app.sound.playError();
            PuzzleUI.toast('Insert both the Magnetic Override Key and Logic Patch Module first!', 'warn');
            return;
          }
          const check = Level4Puzzles.validateMasterCode(digits);
          if (check.solved) {
            app.state.setFlag('l4_master_solved', true);
            app.sound.playUnlock();
            if (level4 && level4.syncVisuals) level4.syncVisuals();
            app.updateHUD();
            const allDone = app.state.hasFlag('l4_valves_solved') && app.state.hasFlag('l4_conduit_solved');
            if (allDone) {
              app.sound.playDoorOpen();
              PuzzleUI.toast('ALL 3 HYDRAULIC LOCKS DISENGAGED! THE SURFACE BLAST HATCH IS OPENING!', 'success', 5500);
            } else {
              PuzzleUI.toast('HYDRAULIC LOCK #3 DISENGAGED! Complete remaining locks to open the Surface Hatch!', 'success', 4500);
            }
            setTimeout(() => PuzzleUI.close(), 950);
          } else {
            app.sound.playError();
            PuzzleUI.toast('Override rejected — satisfy all 4 algebraic rules with distinct digits 1–8!', 'warn');
          }
        };

        render();
      },
    });
  };

  global.Level4Puzzles = Level4Puzzles;
})(typeof window !== 'undefined' ? window : globalThis);
