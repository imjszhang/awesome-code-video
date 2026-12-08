// ESCAPE 2 — LEVEL 3: THE CELESTIAL OBSERVATORY VAULT — Diegetic Close-Up Puzzles
(function (global) {
  'use strict';

  const Level3Puzzles = {};

  // Pure Orrery stepping function (exported for verification)
  // state: [innerStep, middleStep, outerStep], each 0..5 (x 60 deg)
  // Targets: inner=0 (0° Draco), middle=4 (240° Lyra), outer=2 (120° Cygnus)
  Level3Puzzles.stepOrrery = (rings, ringIdx) => {
    const next = rings.slice();
    if (ringIdx === 2) {
      // Outer ring couples to Inner ring (+60° each)
      next[2] = (next[2] + 1) % 6;
      next[0] = (next[0] + 1) % 6;
    } else if (ringIdx === 1) {
      next[1] = (next[1] + 1) % 6;
    } else if (ringIdx === 0) {
      next[0] = (next[0] + 1) % 6;
    }
    return next;
  };

  Level3Puzzles.SPHERE_WEIGHTS = {
    silver: 1,
    bronze: 2,
    iron: 3,
    lead: 4,
  };

  // 1. BRASS REFRACTOR TELESCOPE — INTERACTIVE STARFIELD EYEPIECE
  Level3Puzzles.openTelescope = (app) => {
    let az = app.state.flags.l3_tel_az || 40; // 0..360
    let el = app.state.flags.l3_tel_el || 45; // 20..75
    const found = new Set(app.state.flags.l3_constellations || []);

    const constellations = [
      {
        id: 'draco',
        name: 'DRACO (Inner Ring)',
        az: 0,
        el: 52,
        symbol: '⬡',
        ring: 'INNER RING = 0° (NORTH)',
        stars: [[0, 0], [-28, -18], [-52, 6], [-22, 30], [22, 14], [48, -12], [68, 10]],
        edges: [[0,1],[1,2],[2,3],[3,0],[0,4],[4,5],[5,6]],
      },
      {
        id: 'cygnus',
        name: 'CYGNUS (Outer Ring)',
        az: 120,
        el: 38,
        symbol: '✦',
        ring: 'OUTER RING = 120° (SE)',
        stars: [[0, 0], [0, -48], [0, 52], [-48, -8], [50, -8]],
        edges: [[0,1],[0,2],[0,3],[0,4]],
      },
      {
        id: 'lyra',
        name: 'LYRA (Middle Ring)',
        az: 240,
        el: 60,
        symbol: '◈',
        ring: 'MIDDLE RING = 240° (SW)',
        stars: [[-10, -40], [18, -16], [30, 26], [-8, 34], [-22, -4]],
        edges: [[0,1],[1,2],[2,3],[3,4],[4,1]],
      },
    ];

    // Deterministic background stars
    const bgStars = [];
    let s = 1968;
    const rng = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
    for (let i = 0; i < 240; i++) {
      bgStars.push({ az: rng() * 360, el: 10 + rng() * 75, r: 0.8 + rng() * 1.8, b: 0.4 + rng() * 0.6 });
    }

    PuzzleUI.open({
      title: 'Meridian Brass Refractor Telescope',
      subtitle: 'Sweep Azimuth & Elevation to chart Draco (Inner), Lyra (Middle), and Cygnus (Outer)',
      wide: true,
      bodyHTML: `
        <div class="telescope-stage">
          <div class="eyepiece-wrap">
            <canvas id="tel-canvas" width="320" height="320"></canvas>
            <div class="eyepiece-crosshair"></div>
          </div>
          <div class="puzzle-controls-col">
            <div class="digital-readout" id="tel-readout">AZ 040° | EL 45°</div>
            <label class="slider-lbl">Azimuth (0°–360°)
              <input type="range" id="tel-az" min="0" max="359" value="${az}">
            </label>
            <label class="slider-lbl">Elevation (20°–75°)
              <input type="range" id="tel-el" min="20" max="75" value="${el}">
            </label>
            <div class="btn-row">
              <button class="btn-brass" data-jump-az="0" data-jump-el="52">Slew N (0°)</button>
              <button class="btn-brass" data-jump-az="120" data-jump-el="38">Slew SE (120°)</button>
              <button class="btn-brass" data-jump-az="240" data-jump-el="60">Slew SW (240°)</button>
            </div>
            <div class="constellation-log" id="tel-log"></div>
          </div>
        </div>
      `,
      onMount: (elRoot) => {
        const cvs = elRoot.querySelector('#tel-canvas');
        const ctx = cvs.getContext('2d');
        const azIn = elRoot.querySelector('#tel-az');
        const elIn = elRoot.querySelector('#tel-el');
        const readout = elRoot.querySelector('#tel-readout');
        const logBox = elRoot.querySelector('#tel-log');

        const angDiff = (a, b) => {
          let d = ((a - b + 540) % 360) - 180;
          return d;
        };

        const renderLog = () => {
          logBox.innerHTML = constellations.map((c) => {
            const ok = found.has(c.id);
            return `<div class="const-pill ${ok ? 'found' : ''}">
              <span>${c.symbol} ${ok ? c.name : 'Uncharted Constellation'}</span>
              <strong>${ok ? c.ring : 'Scan Sky...'}</strong>
            </div>`;
          }).join('');
        };

        const draw = () => {
          ctx.fillStyle = '#040814';
          ctx.fillRect(0, 0, 320, 320);

          // Radial eyepiece vignette
          const g = ctx.createRadialGradient(160, 160, 40, 160, 160, 160);
          g.addColorStop(0, 'rgba(18,32,68,0.22)');
          g.addColorStop(1, 'rgba(2,4,10,0.92)');
          ctx.fillStyle = g;
          ctx.fillRect(0, 0, 320, 320);

          // Subtle brass degree reticle
          ctx.strokeStyle = 'rgba(210,174,98,0.22)';
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.arc(160, 160, 65, 0, Math.PI * 2); ctx.stroke();
          ctx.beginPath(); ctx.arc(160, 160, 125, 0, Math.PI * 2); ctx.stroke();

          const pxPerDeg = 5.2;
          // Draw background starfield
          for (const st of bgStars) {
            const dx = angDiff(st.az, az) * pxPerDeg;
            const dy = -(st.el - el) * pxPerDeg;
            if (dx * dx + dy * dy > 165 * 165) continue;
            ctx.fillStyle = `rgba(220,235,255,${st.b})`;
            ctx.beginPath();
            ctx.arc(160 + dx, 160 + dy, st.r, 0, Math.PI * 2);
            ctx.fill();
          }

          // Draw Constellations
          for (const c of constellations) {
            const dx = angDiff(c.az, az) * pxPerDeg;
            const dy = -(c.el - el) * pxPerDeg;
            if (Math.hypot(dx, dy) > 220) continue;
            const cx = 160 + dx, cy = 160 + dy;
            const lockDist = Math.hypot(dx, dy);
            const isLocked = lockDist < 42;

            if (isLocked && !found.has(c.id)) {
              found.add(c.id);
              app.state.flags.l3_constellations = Array.from(found);
              app.state.addClue(`l3_const_${c.id}`, `Star Chart: ${c.name}`, `${c.symbol} ${c.ring}`);
              app.sound.playPickup();
              app.updateHUD();
              renderLog();
              PuzzleUI.toast(`Charted ${c.name} → ${c.ring}!`, 'success');
            }

            // Constellation lines
            ctx.strokeStyle = isLocked ? 'rgba(255,214,108,0.88)' : 'rgba(120,175,255,0.35)';
            ctx.lineWidth = isLocked ? 2.2 : 1.2;
            for (const [a, b] of c.edges) {
              ctx.beginPath();
              ctx.moveTo(cx + c.stars[a][0], cy + c.stars[a][1]);
              ctx.lineTo(cx + c.stars[b][0], cy + c.stars[b][1]);
              ctx.stroke();
            }

            // Constellation bright stars
            for (const [sx, sy] of c.stars) {
              ctx.fillStyle = isLocked ? '#fff2be' : '#b8d8ff';
              ctx.beginPath();
              ctx.arc(cx + sx, cy + sy, isLocked ? 4.2 : 3.0, 0, Math.PI * 2);
              ctx.fill();
            }

            if (isLocked) {
              ctx.fillStyle = '#ffd978';
              ctx.font = 'bold 14px Georgia, serif';
              ctx.textAlign = 'center';
              ctx.fillText(`${c.symbol} ${c.name}`, cx, cy - 62);
              ctx.font = 'bold 13px monospace';
              ctx.fillStyle = '#75f7ff';
              ctx.fillText(c.ring, cx, cy + 72);
            }
          }

          readout.textContent = `AZ ${String(az).padStart(3, '0')}°  |  EL ${el}°`;
          app.state.flags.l3_tel_az = az;
          app.state.flags.l3_tel_el = el;
        };

        azIn.oninput = () => { az = Number(azIn.value); draw(); };
        elIn.oninput = () => { el = Number(elIn.value); draw(); };
        elRoot.querySelectorAll('[data-jump-az]').forEach((btn) => {
          btn.onclick = () => {
            az = Number(btn.dataset.jumpAz);
            el = Number(btn.dataset.jumpEl);
            azIn.value = az;
            elIn.value = el;
            app.sound.playGearTurn();
            draw();
          };
        });

        renderLog();
        draw();
      },
    });
  };

  // 2. CELESTIAL ACOUSTIC ORGAN PIPES (Sequence: I - V - III - IV = 1, 5, 3, 4)
  Level3Puzzles.openOrganPipes = (app, level3) => {
    const solved = app.state.hasFlag('l3_pipes_solved');
    const target = [1, 5, 3, 4];
    const entered = solved ? target.slice() : [];
    const pipes = [
      { id: 1, roman: 'I',   note: 'C4', freq: 261.63, h: 168 },
      { id: 2, roman: 'II',  note: 'D4', freq: 293.66, h: 146 },
      { id: 3, roman: 'III', note: 'E4', freq: 329.63, h: 126 },
      { id: 4, roman: 'IV',  note: 'G4', freq: 392.00, h: 106 },
      { id: 5, roman: 'V',   note: 'A4', freq: 440.00, h: 88 },
    ];

    PuzzleUI.open({
      title: 'Celestial Acoustic Resonance Pipes',
      subtitle: 'Strike the 4-note Celestial Chord engraved under UV on the stone arch',
      allowUV: true,
      bodyHTML: `
        <div class="pipes-stage">
          <div class="pipes-row">
            ${pipes.map((p) => `
              <button class="pipe-btn" data-id="${p.id}" data-freq="${p.freq}" style="height:${p.h}px">
                <span class="pipe-roman">${p.roman}</span>
                <span class="pipe-note">${p.note}</span>
              </button>
            `).join('')}
          </div>
          <div class="pipe-seq" id="pipe-seq">Sequence: ${entered.map((i) => pipes[i - 1].roman).join(' — ') || '—'}</div>
          <div class="uv-hidden-box compact">
            <div class="uv-visible-note">Marble Arch Frieze — Toggle UV 365nm Light to reveal harmonic inscription</div>
            <div class="uv-secret-reveal">CELESTIAL CHORD:  I  —  V  —  III  —  IV   (C · A · E · G)</div>
          </div>
        </div>
      `,
      onMount: (el) => {
        const seqEl = el.querySelector('#pipe-seq');
        el.querySelectorAll('.pipe-btn').forEach((btn) => {
          btn.onclick = () => {
            const id = Number(btn.dataset.id);
            const freq = Number(btn.dataset.freq);
            app.sound.playOrganPipe(freq);
            btn.classList.add('ring');
            setTimeout(() => btn.classList.remove('ring'), 320);

            if (app.state.hasFlag('l3_pipes_solved')) return;
            entered.push(id);
            seqEl.textContent = 'Sequence: ' + entered.map((i) => pipes[i - 1].roman).join(' — ');

            if (entered.length === 4) {
              const match = entered.every((v, i) => v === target[i]);
              if (match) {
                app.state.setFlag('l3_pipes_solved', true);
                app.state.addItem('solar_orb');
                app.sound.playUnlock();
                if (level3 && level3.syncVisuals) level3.syncVisuals();
                app.updateHUD();
                PuzzleUI.toast('Harmonic resonance shatters the crystal latch! Obtained Solar Core Sphere!', 'success', 4800);
                setTimeout(() => PuzzleUI.close(), 900);
              } else {
                app.sound.playError();
                PuzzleUI.toast('Dissonant chord — sequence reset. Check the UV Marble Arch Frieze!', 'warn');
                entered.length = 0;
                setTimeout(() => { seqEl.textContent = 'Sequence: —'; }, 500);
              }
            }
          };
        });
      },
    });
  };

  // 3. ALCHEMICAL WEIGHTED BALANCE SCALE (Silver < Bronze < Iron < Lead)
  Level3Puzzles.openBalanceScale = (app, level3) => {
    const solved = app.state.hasFlag('l3_scale_solved');
    const spheres = [
      { id: 'iron',   label: 'Iron',   color: '#5a6370' },
      { id: 'lead',   label: 'Lead',   color: '#343844' },
      { id: 'silver', label: 'Silver', color: '#cfd9e3' },
      { id: 'bronze', label: 'Bronze', color: '#b57c42' },
    ];
    let leftPan = [];
    let rightPan = [];
    let sockets = solved ? ['silver', 'bronze', 'iron', 'lead'] : [null, null, null, null];
    let activeSphere = null;

    PuzzleUI.open({
      title: 'Alchemical Two-Pan Balance Scale',
      subtitle: 'Weigh spheres on the Left/Right pans to deduce Lightest → Heaviest, then place them into the 4 plinth sockets',
      wide: true,
      bodyHTML: `
        <div class="scale-stage">
          <div class="scale-visual">
            <svg viewBox="0 0 360 175" class="scale-svg">
              <rect x="172" y="34" width="16" height="128" fill="#a88038" rx="4"/>
              <rect x="120" y="156" width="120" height="14" fill="#6b4e1e" rx="4"/>
              <g id="scale-beam-grp" style="transform-origin:180px 44px; transition:transform 0.4s cubic-bezier(.25,1.4,.4,1);">
                <rect x="48" y="40" width="264" height="8" fill="#dfb55e" rx="3"/>
                <line x1="68" y1="48" x2="68" y2="112" stroke="#c89e4c" stroke-width="2.5"/>
                <line x1="292" y1="48" x2="292" y2="112" stroke="#c89e4c" stroke-width="2.5"/>
                <path d="M 32 112 Q 68 134 104 112 Z" fill="#b48a3c" stroke="#f0d182" stroke-width="2"/>
                <path d="M 256 112 Q 292 134 328 112 Z" fill="#b48a3c" stroke="#f0d182" stroke-width="2"/>
              </g>
              <circle cx="180" cy="44" r="9" fill="#ffe194" stroke="#4c3510" stroke-width="2"/>
            </svg>
            <div class="pan-controls">
              <div class="pan-box" id="pan-left">Left Pan: <span>Empty</span></div>
              <button class="btn-brass" id="clear-pans">Clear Pans</button>
              <div class="pan-box" id="pan-right">Right Pan: <span>Empty</span></div>
            </div>
          </div>
          <div class="sphere-tray" id="sphere-tray"></div>
          <div class="sockets-title">Plinth Ordering Sockets (Lightest #1 → Heaviest #4)</div>
          <div class="sockets-row" id="sockets-row"></div>
          <div class="btn-row" style="justify-content:center; margin-top:10px;">
            <button class="btn-accent" id="scale-verify-btn">${solved ? '✓ Lunar Ring Claimed' : 'Engage Plinth Weight Lock'}</button>
          </div>
        </div>
      `,
      onMount: (el) => {
        const beam = el.querySelector('#scale-beam-grp');
        const panL = el.querySelector('#pan-left');
        const panR = el.querySelector('#pan-right');
        const trayEl = el.querySelector('#sphere-tray');
        const sockEl = el.querySelector('#sockets-row');

        const render = () => {
          const wL = leftPan.reduce((s, id) => s + Level3Puzzles.SPHERE_WEIGHTS[id], 0);
          const wR = rightPan.reduce((s, id) => s + Level3Puzzles.SPHERE_WEIGHTS[id], 0);
          const diff = wR - wL;
          const tilt = Math.max(-18, Math.min(18, diff * 7.5));
          beam.style.transform = `rotate(${tilt}deg)`;

          panL.innerHTML = `Left Pan: <strong>${leftPan.map((s) => s.toUpperCase()).join(' + ') || 'Empty'}</strong>`;
          panR.innerHTML = `Right Pan: <strong>${rightPan.map((s) => s.toUpperCase()).join(' + ') || 'Empty'}</strong>`;

          trayEl.innerHTML = spheres.map((sp) => `
            <div class="sphere-item ${activeSphere === sp.id ? 'selected' : ''}" data-sp="${sp.id}">
              <div class="sphere-ball" style="background:radial-gradient(circle at 32% 30%, #fff, ${sp.color} 55%, #111)"></div>
              <span>${sp.label}</span>
              <div class="sp-actions">
                <button class="mini-btn" data-pan="L" data-sp="${sp.id}">+L</button>
                <button class="mini-btn" data-pan="R" data-sp="${sp.id}">+R</button>
              </div>
            </div>
          `).join('');

          sockEl.innerHTML = sockets.map((id, i) => {
            const sp = spheres.find((x) => x.id === id);
            return `<button class="socket-slot" data-slot="${i}">
              <small>#${i + 1} ${i === 0 ? '(Lightest)' : (i === 3 ? '(Heaviest)' : '')}</small>
              <strong>${sp ? sp.label : (activeSphere ? 'Place Here' : 'Empty')}</strong>
            </button>`;
          }).join('');

          trayEl.querySelectorAll('.sphere-item').forEach((card) => {
            card.onclick = (e) => {
              if (e.target.classList.contains('mini-btn')) return;
              activeSphere = card.dataset.sp;
              app.sound.playClick(1.1);
              render();
            };
          });

          trayEl.querySelectorAll('.mini-btn').forEach((btn) => {
            btn.onclick = () => {
              const sp = btn.dataset.sp;
              leftPan = leftPan.filter((x) => x !== sp);
              rightPan = rightPan.filter((x) => x !== sp);
              if (btn.dataset.pan === 'L') leftPan.push(sp);
              else rightPan.push(sp);
              app.sound.playClick(0.95);
              render();
            };
          });

          sockEl.querySelectorAll('.socket-slot').forEach((slotBtn) => {
            slotBtn.onclick = () => {
              if (app.state.hasFlag('l3_scale_solved')) return;
              const idx = Number(slotBtn.dataset.slot);
              if (activeSphere) {
                sockets = sockets.map((x) => (x === activeSphere ? null : x));
                sockets[idx] = activeSphere;
                activeSphere = null;
                app.sound.playClick(1.2);
                render();
              } else if (sockets[idx]) {
                sockets[idx] = null;
                app.sound.playClick(0.85);
                render();
              }
            };
          });
        };

        el.querySelector('#clear-pans').onclick = () => {
          leftPan = []; rightPan = [];
          app.sound.playClick(0.9);
          render();
        };

        el.querySelector('#scale-verify-btn').onclick = () => {
          if (app.state.hasFlag('l3_scale_solved')) return;
          if (sockets.some((x) => !x)) {
            app.sound.playError();
            PuzzleUI.toast('Select each sphere and click a Plinth Socket #1–#4 first!', 'warn');
            return;
          }
          if (sockets[0] === 'silver' && sockets[1] === 'bronze' && sockets[2] === 'iron' && sockets[3] === 'lead') {
            app.state.setFlag('l3_scale_solved', true);
            app.state.addItem('lunar_ring');
            app.sound.playUnlock();
            if (level3 && level3.syncVisuals) level3.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('Exact weight order confirmed! Plinth drawer slides open — Obtained Lunar Astrolabe Ring!', 'success', 4800);
            setTimeout(() => PuzzleUI.close(), 850);
          } else {
            app.sound.playError();
            PuzzleUI.toast('Incorrect ordering! Weigh pairs on the Left & Right pans to confirm Lightest → Heaviest.', 'warn');
          }
        };

        render();
      },
    });
  };

  // 4. GRAND CENTRAL 3D CELESTIAL ORRERY ALIGNMENT
  Level3Puzzles.openOrrery = (app, level3) => {
    let hasSolar = app.state.hasFlag('l3_orrery_solar');
    let hasLunar = app.state.hasFlag('l3_orrery_lunar');
    let rings = app.state.hasFlag('l3_orrery_solved')
      ? [0, 4, 2]
      : (app.state.flags.l3_orrery_rings || [3, 1, 5]).slice();

    const targets = [0, 4, 2]; // Inner 0°, Middle 240°, Outer 120°

    PuzzleUI.open({
      title: 'Grand Meridian Celestial Orrery',
      subtitle: 'Socket Solar Orb & Lunar Ring, then align orbital rings to Telescope Azimuth bearings',
      wide: true,
      bodyHTML: `
        <div class="orrery-stage">
          <div class="gear-slots-row">
            <button class="btn-brass ${hasSolar ? 'done' : ''}" id="orr-solar">
              ${hasSolar ? '✓ Solar Core Socketed' : 'Insert Solar Core Sphere'}
            </button>
            <button class="btn-brass ${hasLunar ? 'done' : ''}" id="orr-lunar">
              ${hasLunar ? '✓ Lunar Ring Socketed' : 'Insert Lunar Astrolabe Ring'}
            </button>
          </div>
          <div class="orrery-body">
            <svg viewBox="0 0 300 300" class="orrery-svg">
              <circle cx="150" cy="150" r="136" fill="#090e1d" stroke="#856934" stroke-width="3"/>
              <!-- Compass marks -->
              <text x="150" y="22" text-anchor="middle" fill="#ffd98a" font-size="12" font-family="monospace">0° N</text>
              <text x="276" y="218" text-anchor="middle" fill="#ffd98a" font-size="11" font-family="monospace">120°</text>
              <text x="24" y="218" text-anchor="middle" fill="#ffd98a" font-size="11" font-family="monospace">240°</text>
              <!-- Outer Ring (Cygnus 120°) -->
              <g id="orr-ring-2" style="transform-origin:150px 150px; transition:transform 0.35s;">
                <circle cx="150" cy="150" r="112" fill="none" stroke="#c89e4c" stroke-width="10" stroke-dasharray="18 8"/>
                <circle cx="150" cy="38" r="11" fill="#63e5ff" stroke="#fff" stroke-width="2"/>
                <text x="150" y="42" text-anchor="middle" fill="#081420" font-size="11" font-weight="bold">✦</text>
              </g>
              <!-- Middle Ring (Lyra 240°) -->
              <g id="orr-ring-1" style="transform-origin:150px 150px; transition:transform 0.35s;">
                <circle cx="150" cy="150" r="78" fill="none" stroke="#9fb2c8" stroke-width="9"/>
                <circle cx="150" cy="72" r="10" fill="#d98aff" stroke="#fff" stroke-width="2"/>
                <text x="150" y="76" text-anchor="middle" fill="#180820" font-size="10" font-weight="bold">◈</text>
              </g>
              <!-- Inner Ring (Draco 0°) -->
              <g id="orr-ring-0" style="transform-origin:150px 150px; transition:transform 0.35s;">
                <circle cx="150" cy="150" r="46" fill="none" stroke="#e2b95c" stroke-width="8"/>
                <circle cx="150" cy="104" r="9" fill="#ffe17d" stroke="#fff" stroke-width="2"/>
              </g>
              <!-- Solar Center -->
              <circle cx="150" cy="150" r="20" fill="${hasSolar ? '#ffbe48' : '#2a2218'}" stroke="#ffd988" stroke-width="2"/>
            </svg>
            <div class="puzzle-controls-col">
              <button class="btn-brass" id="turn-outer">Rotate OUTER Ring (+60°)<br><small>Also advances INNER +60°</small></button>
              <button class="btn-brass" id="turn-middle">Rotate MIDDLE Ring (+60°)<br><small>Independent orbital track</small></button>
              <button class="btn-brass" id="turn-inner">Rotate INNER Ring (+60°)<br><small>Independent orbital track</small></button>
              <div class="digital-readout" id="orr-readout"></div>
              <p class="puzzle-flavor">Check the Brass Telescope for exact bearings of <strong>Draco (Inner)</strong>, <strong>Lyra (Middle)</strong>, and <strong>Cygnus (Outer)</strong>.</p>
            </div>
          </div>
        </div>
      `,
      onMount: (el) => {
        const readout = el.querySelector('#orr-readout');
        const render = () => {
          const ready = hasSolar && hasLunar;
          for (let i = 0; i < 3; i++) {
            el.querySelector(`#orr-ring-${i}`).style.transform = `rotate(${rings[i] * 60}deg)`;
          }
          readout.textContent = `IN:${rings[0]*60}° | MID:${rings[1]*60}° | OUT:${rings[2]*60}°`;
          ['#turn-inner', '#turn-middle', '#turn-outer'].forEach((sel) => {
            el.querySelector(sel).disabled = !ready || app.state.hasFlag('l3_orrery_solved');
          });
          if (level3 && level3.syncOrreryRings) level3.syncOrreryRings(rings);
        };

        el.querySelector('#orr-solar').onclick = (e) => {
          if (hasSolar) return;
          if (app.state.hasItem('solar_orb')) {
            hasSolar = true;
            app.state.setFlag('l3_orrery_solar', true);
            app.state.removeItem('solar_orb');
            app.sound.playPickup();
            e.target.textContent = '✓ Solar Core Socketed';
            e.target.classList.add('done');
            if (level3 && level3.syncVisuals) level3.syncVisuals();
            app.updateHUD();
            render();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Solar Core Sphere (play the Celestial Organ Pipes).', 'warn');
          }
        };

        el.querySelector('#orr-lunar').onclick = (e) => {
          if (hasLunar) return;
          if (app.state.hasItem('lunar_ring')) {
            hasLunar = true;
            app.state.setFlag('l3_orrery_lunar', true);
            app.state.removeItem('lunar_ring');
            app.sound.playPickup();
            e.target.textContent = '✓ Lunar Ring Socketed';
            e.target.classList.add('done');
            if (level3 && level3.syncVisuals) level3.syncVisuals();
            app.updateHUD();
            render();
          } else {
            app.sound.playError();
            PuzzleUI.toast('Requires the Lunar Astrolabe Ring (solve the Alchemical Balance Scale).', 'warn');
          }
        };

        const spin = (idx) => {
          if (!hasSolar || !hasLunar || app.state.hasFlag('l3_orrery_solved')) return;
          rings = Level3Puzzles.stepOrrery(rings, idx);
          app.state.flags.l3_orrery_rings = rings.slice();
          app.sound.playGearTurn();
          render();
          if (rings[0] === targets[0] && rings[1] === targets[1] && rings[2] === targets[2]) {
            app.state.setFlag('l3_orrery_solved', true);
            app.sound.playBellChime();
            app.sound.playDoorOpen();
            if (level3 && level3.syncVisuals) level3.syncVisuals();
            app.updateHUD();
            PuzzleUI.toast('CELESTIAL SYZYGY ACHIEVED! The Gilded Observatory Vault parts open!', 'success', 5000);
            setTimeout(() => PuzzleUI.close(), 1000);
          }
        };

        el.querySelector('#turn-inner').onclick = () => spin(0);
        el.querySelector('#turn-middle').onclick = () => spin(1);
        el.querySelector('#turn-outer').onclick = () => spin(2);
        render();
      },
    });
  };

  global.Level3Puzzles = Level3Puzzles;
})(typeof window !== 'undefined' ? window : globalThis);
