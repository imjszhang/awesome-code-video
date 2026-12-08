// ESCAPE 2 — LEVEL 1: THE HOROLOGIST'S STUDY — Diegetic Close-Up Puzzles
(function (global) {
  'use strict';

  const Level1Puzzles = {};

  // 1. VANCE'S DESK LEDGER (Readable Lore + UV Blotter Secret)
  Level1Puzzles.openLedger = (app) => {
    app.state.addClue(
      'l1_ledger',
      'Vance\'s Horology Ledger',
      'Clock "Moment of Silence": Hour = Hearth Mantle Plaque (X = 10), Minute = Banker\'s Lamp Sundial Shadow. Hidden safe lies behind the Eclipse painting.'
    );
    app.updateHUD();
    PuzzleUI.open({
      title: 'Dr. Alistair Vance — Sanctum Ledger (1968)',
      subtitle: 'Handwritten study notes & green leather blotter',
      allowUV: true,
      bodyHTML: `
        <div class="parchment-book">
          <div class="book-page">
            <h4>Entry IV — The Meridian Regulator</h4>
            <p>Should anyone awaken inside my Study after lockdown, know that the Sanctum responds only to precision.</p>
            <p>First, recover my <strong>365nm UV Lens</strong> and <strong>Winding Key</strong> locked in the side cabinet. I taped its brass key beneath this very oak desk—bend low to find it.</p>
            <p>Next, set the <strong>Grandfather Clock</strong> to the <em>Moment of Silence</em>:</p>
            <ul>
              <li><strong>Hour</strong>: Engraved upon the Hearth Mantle Plaque.</li>
              <li><strong>Minute</strong>: Switch on my <em>Banker's Lamp</em> and read the brass sundial's shadow.</li>
            </ul>
          </div>
          <div class="book-page blotter-page">
            <h4>Entry V — Behind the Eclipse</h4>
            <p>My wall vault hides behind the <em>Solar Eclipse of 1919</em>. Pull its gilded frame aside.</p>
            <p>Its four-digit brass combination is invisible to ordinary eyes. Sweep the 365nm UV beam across the Study's paintings, hearth, and clockwork gear.</p>
            <div class="uv-hidden-box">
              <div class="uv-visible-note">Green Desk Blotter — Clean Ink</div>
              <div class="uv-secret-reveal">
                <div class="uv-label">365nm PHOSPHOR INSCRIPTION</div>
                <div class="uv-big-symbols">☀ &nbsp; ☾ &nbsp; ⚙ &nbsp; ⌛</div>
                <div class="uv-sub">Enter digits in this exact sequence on the Wall Safe</div>
              </div>
            </div>
          </div>
        </div>
      `,
    });
  };

  // 2. DESK SUNDIAL + BANKER'S LAMP CLOSE-UP
  Level1Puzzles.openSundial = (app, level1) => {
    const isLit = app.state.hasFlag('l1_lamp_focused');
    if (isLit) {
      app.state.addClue('l1_sundial', 'Brass Desk Sundial', 'Under the Banker\'s Lamp Meridian beam, the brass gnomon casts a razor-sharp shadow onto minute mark 25.');
      app.updateHUD();
    }
    PuzzleUI.open({
      title: 'Meridian Desk Sundial & Banker\'s Lamp',
      subtitle: 'Click the brass pull-chain to focus the lamp onto the gnomon',
      bodyHTML: `
        <div class="sundial-stage">
          <svg viewBox="0 0 320 320" class="sundial-svg" id="sundial-svg">
            <defs>
              <radialGradient id="brassGrad" cx="45%" cy="40%" r="60%">
                <stop offset="0%" stop-color="#f2d58a"/>
                <stop offset="65%" stop-color="#b5893d"/>
                <stop offset="100%" stop-color="#5c4218"/>
              </radialGradient>
            </defs>
            <circle cx="160" cy="160" r="142" fill="url(#brassGrad)" stroke="#3c2a0d" stroke-width="6"/>
            <circle cx="160" cy="160" r="118" fill="none" stroke="#473210" stroke-width="2" stroke-dasharray="4 4"/>
            ${[0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55].map((m) => {
              const a = (m / 60) * Math.PI * 2 - Math.PI / 2;
              const x1 = 160 + Math.cos(a) * 102, y1 = 160 + Math.sin(a) * 102;
              const x2 = 160 + Math.cos(a) * 116, y2 = 160 + Math.sin(a) * 116;
              const tx = 160 + Math.cos(a) * 130, ty = 160 + Math.sin(a) * 130 + 5;
              return `
                <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#2c1d07" stroke-width="${m % 15 === 0 ? 3.5 : 2}"/>
                <text x="${tx}" y="${ty}" text-anchor="middle" fill="#231606" font-family="Georgia,serif" font-weight="bold" font-size="14">${m === 0 ? '60' : m}</text>
              `;
            }).join('')}
            <!-- Dynamic Gnomon Shadow (points to 25 min = 150 deg clockwise from 12 = +60 deg from +X) -->
            <polygon id="sundial-shadow" points="160,152 214,254 202,260 152,164" fill="rgba(18,12,6,0.78)" style="opacity:${isLit ? 1 : 0.08}; transition: opacity 0.45s;"/>
            <!-- Brass Gnomon Fin -->
            <polygon points="156,160 164,160 160,118" fill="#ffe7a8" stroke="#3c2a0d" stroke-width="2"/>
            <circle cx="160" cy="160" r="10" fill="#6b4d1b" stroke="#f7df9d" stroke-width="2"/>
          </svg>
          <div class="puzzle-controls-col">
            <p class="puzzle-flavor" id="sundial-readout">
              ${isLit
                ? 'The emerald banker\'s lamp casts a crisp gnomon shadow directly onto minute mark <strong>25</strong>.'
                : 'The lamp shade is tilted away. Pull the brass chain to focus the warm beam onto the sundial.'}
            </p>
            <button class="btn-brass" id="sundial-lamp-btn">
              ${isLit ? 'Lamp Focused on Meridian (ON)' : 'Pull Brass Lamp Chain'}
            </button>
          </div>
        </div>
      `,
      onMount: (el) => {
        const btn = el.querySelector('#sundial-lamp-btn');
        const shadow = el.querySelector('#sundial-shadow');
        const readout = el.querySelector('#sundial-readout');
        btn.onclick = () => {
          const next = !app.state.hasFlag('l1_lamp_focused');
          app.state.setFlag('l1_lamp_focused', next);
          app.sound.playClick(1.1);
          shadow.style.opacity = next ? '1' : '0.08';
          btn.textContent = next ? 'Lamp Focused on Meridian (ON)' : 'Pull Brass Lamp Chain';
          readout.innerHTML = next
            ? 'The emerald banker\'s lamp casts a crisp gnomon shadow directly onto minute mark <strong>25</strong>.'
            : 'The lamp shade is tilted away. Pull the brass chain to focus the warm beam onto the sundial.';
          if (level1 && level1.syncVisuals) level1.syncVisuals();
          if (next) {
            app.state.addClue('l1_sundial', 'Brass Desk Sundial', 'Under the Banker\'s Lamp beam, the sundial shadow points cleanly to minute 25.');
            app.updateHUD();
            PuzzleUI.toast('Shadow falls cleanly across minute 25!', 'success');
          }
        };
      },
    });
  };

  // 3. GRANDFATHER CLOCK (Winding Key + Set Hands to 10:25)
  Level1Puzzles.openGrandfatherClock = (app, level1) => {
    const solved = app.state.hasFlag('l1_clock_solved');
    let wound = app.state.hasFlag('l1_clock_wound');
    let hour = solved ? 10 : (app.state.flags.l1_clock_h || 3);
    let minute = solved ? 25 : (app.state.flags.l1_clock_m || 0);

    PuzzleUI.open({
      title: 'Meridian Regulator — Grandfather Clock',
      subtitle: 'Wind the brass escapement and set the hands to the Moment of Silence',
      allowUV: true,
      bodyHTML: `
        <div class="clock-stage">
          <svg viewBox="0 0 320 320" class="clock-svg" id="clock-svg">
            <circle cx="160" cy="160" r="146" fill="#2a1d0f" stroke="#c89e4c" stroke-width="7"/>
            <circle cx="160" cy="160" r="134" fill="#efe0ba" stroke="#5a401a" stroke-width="3"/>
            ${['XII','I','II','III','IV','V','VI','VII','VIII','IX','X','XI'].map((r, i) => {
              const a = (i / 12) * Math.PI * 2 - Math.PI / 2;
              const tx = 160 + Math.cos(a) * 106, ty = 160 + Math.sin(a) * 106 + 6;
              return `<text x="${tx}" y="${ty}" text-anchor="middle" fill="#1d140a" font-family="Georgia,serif" font-weight="bold" font-size="18">${r}</text>`;
            }).join('')}
            <!-- Minute ticks -->
            ${Array.from({ length: 60 }, (_, i) => {
              const a = (i / 60) * Math.PI * 2 - Math.PI / 2;
              const r1 = i % 5 === 0 ? 120 : 126;
              return `<line x1="${160 + Math.cos(a) * r1}" y1="${160 + Math.sin(a) * r1}" x2="${160 + Math.cos(a) * 131}" y2="${160 + Math.sin(a) * 131}" stroke="#3b2810" stroke-width="${i % 5 === 0 ? 2.5 : 1}"/>`;
            }).join('')}
            <circle cx="115" cy="160" r="7" fill="${wound ? '#c99c42' : '#18120c'}" stroke="#6b4f20" stroke-width="2" id="clock-keyhole"/>
            <line id="clock-hour-hand" x1="160" y1="160" x2="160" y2="95" stroke="#181108" stroke-width="7" stroke-linecap="round"/>
            <line id="clock-min-hand" x1="160" y1="160" x2="160" y2="62" stroke="#2c1d0d" stroke-width="4.5" stroke-linecap="round"/>
            <circle cx="160" cy="160" r="9" fill="#c89b44" stroke="#2d1d0a" stroke-width="2"/>
          </svg>
          <div class="puzzle-controls-col">
            <div class="digital-readout" id="clock-readout">--:--</div>
            <div class="btn-row">
              <button class="btn-brass" id="clock-h-dec">Hour −</button>
              <button class="btn-brass" id="clock-h-inc">Hour +</button>
            </div>
            <div class="btn-row">
              <button class="btn-brass" id="clock-m-dec">Min −5</button>
              <button class="btn-brass" id="clock-m-inc">Min +5</button>
            </div>
            <button class="btn-brass ${wound ? 'done' : ''}" id="clock-wind-btn">
              ${wound ? '✓ Escapement Wound' : 'Insert Brass Winding Key'}
            </button>
            <button class="btn-accent" id="clock-chime-btn">
              ${solved ? '✓ Lower Compartment Open' : 'Pull Chime Chain'}
            </button>
            <div class="uv-hidden-box compact">
              <div class="uv-visible-note">Pendulum Case Engraving: "X Chimes at Dusk"</div>
              <div class="uv-secret-reveal">UV MARK INSIDE COMPARTMENT: ⚙ = 4</div>
            </div>
          </div>
        </div>
      `,
      onMount: (el) => {
        const hHand = el.querySelector('#clock-hour-hand');
        const mHand = el.querySelector('#clock-min-hand');
        const readout = el.querySelector('#clock-readout');
        const windBtn = el.querySelector('#clock-wind-btn');
        const chimeBtn = el.querySelector('#clock-chime-btn');
        const keyhole = el.querySelector('#clock-keyhole');

        const drawHands = () => {
          const mAng = (minute / 60) * Math.PI * 2 - Math.PI / 2;
          const hAng = (((hour % 12) + minute / 60) / 12) * Math.PI * 2 - Math.PI / 2;
          hHand.setAttribute('x2', (160 + Math.cos(hAng) * 66).toFixed(1));
          hHand.setAttribute('y2', (160 + Math.sin(hAng) * 66).toFixed(1));
          mHand.setAttribute('x2', (160 + Math.cos(mAng) * 98).toFixed(1));
          mHand.setAttribute('y2', (160 + Math.sin(mAng) * 98).toFixed(1));
          readout.textContent = `${String(hour).padStart(2, '0')} : ${String(minute).padStart(2, '0')}`;
          app.state.flags.l1_clock_h = hour;
          app.state.flags.l1_clock_m = minute;
        };
        drawHands();

        el.querySelector('#clock-h-dec').onclick = () => {
          if (solved) return;
          hour = hour === 1 ? 12 : hour - 1;
          app.sound.playClick(0.95);
          drawHands();
        };
        el.querySelector('#clock-h-inc').onclick = () => {
          if (solved) return;
          hour = hour === 12 ? 1 : hour + 1;
          app.sound.playClick(1.05);
          drawHands();
        };
        el.querySelector('#clock-m-dec').onclick = () => {
          if (solved) return;
          minute = (minute + 55) % 60;
          app.sound.playClick(1.2);
          drawHands();
        };
        el.querySelector('#clock-m-inc').onclick = () => {
          if (solved) return;
          minute = (minute + 5) % 60;
          app.sound.playClick(1.3);
          drawHands();
        };

        windBtn.onclick = () => {
          if (wound) return;
          if (app.state.hasItem('winding_key')) {
            wound = true;
            app.state.setFlag('l1_clock_wound', true);
            app.state.removeItem('winding_key');
            app.sound.playGearTurn();
            windBtn.textContent = '✓ Escapement Wound';
            windBtn.classList.add('done');
            keyhole.setAttribute('fill', '#c99c42');
            app.updateHUD();
            PuzzleUI.toast('Main spring wound tight!', 'success');
          } else {
            app.sound.playError();
            PuzzleUI.toast('You need the Brass Winding Key (check the locked Side Cabinet).', 'warn');
          }
        };

        chimeBtn.onclick = () => {
          if (app.state.hasFlag('l1_clock_solved')) return;
          if (!wound) {
            app.sound.playError();
            PuzzleUI.toast('The clock spring is slack — wind it with the Brass Winding Key first!', 'warn');
            return;
          }
          if (hour === 10 && minute === 25) {
            app.state.setFlag('l1_clock_solved', true);
            app.state.addItem('gear_brass');
            app.state.addClue('l1_gear_uv', 'Clockwork Brass Gear', 'Retrieved from the Grandfather Clock. Inspect it in your inventory with UV active to reveal ⚙ = 4!');
            app.sound.playBellChime();
            if (level1 && level1.syncVisuals) level1.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Westminster bells chime! Hidden compartment springs open — Obtained Clockwork Brass Gear!', 'success', 4800);
            setTimeout(() => PuzzleUI.close(), 900);
          } else {
            app.sound.playError();
            PuzzleUI.toast(`Nothing happens at ${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}. Check Hearth Plaque & Sundial!`, 'warn');
          }
        };
      },
    });
  };

  // 4. HIDDEN STEEL WALL SAFE (4-Tumbler Rotary Brass Combination: 3 - 8 - 4 - 6)
  Level1Puzzles.openWallSafe = (app, level1) => {
    const solved = app.state.hasFlag('l1_safe_solved');
    const digits = solved ? [3, 8, 4, 6] : (app.state.flags.l1_safe_digits || [0, 0, 0, 0]).slice();
    const symbols = ['☀', '☾', '⚙', '⌛'];

    PuzzleUI.open({
      title: 'Hidden Meridian Wall Safe',
      subtitle: 'Align the four brass tumblers to the UV symbol sequence',
      allowUV: true,
      bodyHTML: `
        <div class="safe-stage">
          <div class="safe-plate">
            <div class="safe-symbols-row">
              ${symbols.map((s) => `<div class="safe-sym">${s}</div>`).join('')}
            </div>
            <div class="tumblers-row" id="safe-tumblers">
              ${digits.map((d, i) => `
                <div class="tumbler" data-idx="${i}">
                  <button class="tumb-btn up" data-idx="${i}" data-dir="1">▲</button>
                  <div class="tumb-val" id="tumb-val-${i}">${d}</div>
                  <button class="tumb-btn dn" data-idx="${i}" data-dir="-1">▼</button>
                </div>
              `).join('')}
            </div>
            <div class="safe-handle-wrap">
              <button class="btn-accent" id="safe-unlock-btn">
                ${solved ? '✓ Vault Unlocked' : 'Turn Brass Vault Handle'}
              </button>
            </div>
          </div>
          <div class="uv-hidden-box compact">
            <div class="uv-visible-note">Tip: Sweep 365nm UV [U] over the 3 Paintings, Hearth Plaque, and Brass Gear in inventory!</div>
            <div class="uv-secret-reveal">UV SMUDGES ON DIALS: High wear detected on 3, 4, 6, and 8</div>
          </div>
        </div>
      `,
      onMount: (el) => {
        el.querySelectorAll('.tumb-btn').forEach((btn) => {
          btn.onclick = () => {
            if (app.state.hasFlag('l1_safe_solved')) return;
            const idx = Number(btn.dataset.idx);
            const dir = Number(btn.dataset.dir);
            digits[idx] = (digits[idx] + dir + 10) % 10;
            el.querySelector(`#tumb-val-${idx}`).textContent = digits[idx];
            app.state.flags.l1_safe_digits = digits.slice();
            app.sound.playClick(0.9 + digits[idx] * 0.04);
          };
        });

        el.querySelector('#safe-unlock-btn').onclick = () => {
          if (app.state.hasFlag('l1_safe_solved')) return;
          if (digits[0] === 3 && digits[1] === 8 && digits[2] === 4 && digits[3] === 6) {
            app.state.setFlag('l1_safe_solved', true);
            app.state.addItem('escapement_crest');
            app.sound.playUnlock();
            if (level1 && level1.syncVisuals) level1.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Heavy steel bolts retract! Obtained Escapement Medallion!', 'success', 4500);
            setTimeout(() => PuzzleUI.close(), 750);
          } else {
            app.sound.playError();
            PuzzleUI.toast('The brass bolts refuse to budge. Verify ☀ ☾ ⚙ ⌛ under UV light.', 'warn');
          }
        };
      },
    });
  };

  // 5. STUDY EXIT DOOR — COUPLED ESCAPEMENT GEAR LOCK
  // Pure mathematical logic exported for unit verification!
  Level1Puzzles.stepGears = (stateArr, gearIdx) => {
    const next = stateArr.slice();
    if (gearIdx === 0) {
      next[0] = (next[0] + 1) % 6;
      next[1] = (next[1] + 2) % 6;
    } else if (gearIdx === 1) {
      next[1] = (next[1] + 1) % 6;
      next[2] = (next[2] + 1) % 6;
    } else if (gearIdx === 2) {
      next[2] = (next[2] + 1) % 6;
    }
    return next;
  };

  Level1Puzzles.openEscapementDoor = (app, level1) => {
    let hasGear = app.state.hasFlag('l1_door_gear_placed');
    let hasCrest = app.state.hasFlag('l1_door_crest_placed');
    let gears = app.state.hasFlag('l1_door_solved')
      ? [0, 0, 0]
      : (app.state.flags.l1_gears || [4, 1, 3]).slice();

    PuzzleUI.open({
      title: 'Study Exit — Clockwork Escapement Mechanism',
      subtitle: 'Socket the Brass Gear & Medallion, then align all 3 golden arrows to 12 o\'clock (0°)',
      bodyHTML: `
        <div class="gear-stage">
          <div class="gear-slots-row">
            <button class="btn-brass ${hasGear ? 'done' : ''}" id="slot-gear-btn">
              ${hasGear ? '✓ Brass Gear Socketed' : 'Place Clockwork Brass Gear'}
            </button>
            <button class="btn-brass ${hasCrest ? 'done' : ''}" id="slot-crest-btn">
              ${hasCrest ? '✓ Escapement Medallion Socketed' : 'Place Escapement Medallion'}
            </button>
          </div>
          <div class="gears-interactive" id="gears-wrap">
            ${['Gear A (drives B ×2)', 'Gear B (drives C ×1)', 'Gear C (independent)'].map((lbl, i) => `
              <div class="gear-unit">
                <div class="gear-marker">▼ 12:00</div>
                <button class="gear-wheel" id="gear-btn-${i}" data-idx="${i}" title="Click to turn +60°">
                  <svg viewBox="0 0 120 120" class="gear-svg" id="gear-svg-${i}">
                    <circle cx="60" cy="60" r="46" fill="#2c2112" stroke="#d5a84e" stroke-width="8" stroke-dasharray="12 6"/>
                    <circle cx="60" cy="60" r="32" fill="#8f6b29" stroke="#f0d182" stroke-width="3"/>
                    <polygon points="60,14 68,36 52,36" fill="#fff0b5"/>
                    <circle cx="60" cy="60" r="10" fill="#24190c" stroke="#e4bc67" stroke-width="2"/>
                  </svg>
                </button>
                <div class="gear-label">${lbl}</div>
                <div class="gear-deg" id="gear-deg-${i}">0°</div>
              </div>
            `).join('')}
          </div>
          <p class="puzzle-flavor" id="gear-status"></p>
        </div>
      `,
      onMount: (el) => {
        const statusEl = el.querySelector('#gear-status');
        const renderGears = () => {
          const ready = hasGear && hasCrest;
          gears.forEach((step, i) => {
            const deg = step * 60;
            const svg = el.querySelector(`#gear-svg-${i}`);
            svg.style.transform = `rotate(${deg}deg)`;
            el.querySelector(`#gear-deg-${i}`).textContent = `${deg}° ${step === 0 ? '✓' : ''}`;
            el.querySelector(`#gear-btn-${i}`).classList.toggle('aligned', step === 0);
            el.querySelector(`#gear-btn-${i}`).disabled = !ready || app.state.hasFlag('l1_door_solved');
          });
          if (!ready) {
            statusEl.textContent = 'Insert both the Clockwork Brass Gear and Escapement Medallion to engage the gears.';
          } else if (gears[0] === 0 && gears[1] === 0 && gears[2] === 0) {
            statusEl.innerHTML = '<strong style="color:#6bff9e">ALL ESCAPEMENTS ALIGNED — DEADBOLTS RELEASED!</strong>';
          } else {
            statusEl.textContent = 'Click any brass gear to advance it +60° clockwise. Align all three arrows to 0° (straight UP).';
          }
        };

        el.querySelector('#slot-gear-btn').onclick = (e) => {
          if (hasGear) return;
          if (app.state.hasItem('gear_brass')) {
            hasGear = true;
            app.state.setFlag('l1_door_gear_placed', true);
            app.state.removeItem('gear_brass');
            app.sound.playGearTurn();
            e.target.textContent = '✓ Brass Gear Socketed';
            e.target.classList.add('done');
            app.updateHUD();
            renderGears();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Clockwork Brass Gear (solve the Grandfather Clock).', 'warn');
          }
        };

        el.querySelector('#slot-crest-btn').onclick = (e) => {
          if (hasCrest) return;
          if (app.state.hasItem('escapement_crest')) {
            hasCrest = true;
            app.state.setFlag('l1_door_crest_placed', true);
            app.state.removeItem('escapement_crest');
            app.sound.playGearTurn();
            e.target.textContent = '✓ Escapement Medallion Socketed';
            e.target.classList.add('done');
            app.updateHUD();
            renderGears();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Escapement Medallion (unlock the hidden Wall Safe).', 'warn');
          }
        };

        el.querySelectorAll('.gear-wheel').forEach((btn) => {
          btn.onclick = () => {
            if (!hasGear || !hasCrest || app.state.hasFlag('l1_door_solved')) return;
            const idx = Number(btn.dataset.idx);
            gears = Level1Puzzles.stepGears(gears, idx);
            app.state.flags.l1_gears = gears.slice();
            app.sound.playGearTurn();
            renderGears();
            if (gears[0] === 0 && gears[1] === 0 && gears[2] === 0) {
              app.state.setFlag('l1_door_solved', true);
              app.sound.playDoorOpen();
              if (level1 && level1.syncVisuals) level1.syncVisuals();
              app.updateHUD();
              PuzzleUI.toast('The heavy oak Study Door swings open! Proceed through the doorway.', 'success', 4800);
              setTimeout(() => PuzzleUI.close(), 950);
            }
          };
        });

        renderGears();
      },
    });
  };

  global.Level1Puzzles = Level1Puzzles;
})(typeof window !== 'undefined' ? window : globalThis);
