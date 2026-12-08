// ESCAPE 2: THE MERIDIAN SANCTUM — Main Application Orchestrator, Game Loop & HUD Wiring
(function (global) {
  'use strict';

  const CHAPTER_META = [
    { num: 1, roman: 'CHAPTER I',   name: 'The Horologist\'s Study',      desc: 'Warm candlelit study, UV blacklight oil paintings, Grandfather Clock & Escapement lock.' },
    { num: 2, roman: 'CHAPTER II',  name: 'The Cryo-Optics Laboratory',   desc: 'Load-balanced power junction, VANCE-OS CRT mainframe, Cryo Pod & live 3D raytraced lasers.' },
    { num: 3, roman: 'CHAPTER III', name: 'The Celestial Observatory',    desc: 'Midnight star dome, brass telescope star-charting, organ pipes, balance scale & 3D Orrery.' },
    { num: 4, roman: 'CHAPTER IV',  name: 'The Sub-Level Core',           desc: 'Quantum reactor core, coolant manifold, UV-fault plasma conduit matrix & master deduction.' },
  ];

  class EscapeApp {
    constructor() {
      this.canvas = document.getElementById('game-canvas');
      this.state = new GameState();
      this.sound = new SoundEngine();
      this.renderer = null;
      this.controller = null;
      this.scene = null;

      this.menuOpen = true;
      this.inGame = false;
      this.transitioning = false;
      this.lastTime = 0;
      this.menuOrbitAngle = 0;

      this._initEngine();
      this._bindUI();
      this._startLoop();
    }

    _initEngine() {
      try {
        this.renderer = new Renderer(this.canvas);
      } catch (err) {
        const box = document.getElementById('webgl-error');
        document.getElementById('webgl-error-msg').textContent = err.message || 'WebGL2 initialization failed.';
        box.classList.remove('hidden');
        throw err;
      }

      this.state.load();
      this._applySettings();

      this.controller = new PlayerController(this.canvas, this.renderer, this.sound, this.state);
      this.controller.onInteract = (obj) => {
        if (this.scene && this.scene.interact) this.scene.interact(obj);
      };
      this.controller.onHoverChange = (obj) => this._updateReticle(obj);
      this.controller.onToggleFlashlight = () => this.updateHUD();
      this.controller.onToggleUV = (err) => {
        if (err === 'missing') {
          PuzzleUI.toast('You don\'t have the 365nm UV Lens yet — unlock the Side Cabinet in the Study!', 'warn');
        }
        this.updateHUD();
      };

      // Load live 3D Study backdrop right behind Title Screen!
      this.loadLevel(this.state.level || 1, false);
      this._refreshMenuButtons();

      window.addEventListener('resize', () => this.renderer.resize());
    }

    _applySettings() {
      const s = this.state.settings;
      this.renderer.setQuality(s.quality || 'high');
      this.sound.setVolume(s.volume !== undefined ? s.volume : 0.65);
      this.sound.setMuted(!!s.muted);

      const qSel = document.getElementById('set-quality');
      const fovIn = document.getElementById('set-fov');
      const sensIn = document.getElementById('set-sens');
      const volIn = document.getElementById('set-vol');
      const muteIn = document.getElementById('set-mute');
      const invIn = document.getElementById('set-invert');
      if (qSel) qSel.value = s.quality || 'high';
      if (fovIn) { fovIn.value = s.fov || 66; document.getElementById('lbl-fov').textContent = `${fovIn.value}°`; }
      if (sensIn) { sensIn.value = s.sensitivity || 1.0; document.getElementById('lbl-sens').textContent = `${Number(sensIn.value).toFixed(1)}×`; }
      if (volIn) { volIn.value = s.volume !== undefined ? s.volume : 0.65; document.getElementById('lbl-vol').textContent = `${Math.round(volIn.value * 100)}%`; }
      if (muteIn) muteIn.checked = !!s.muted;
      if (invIn) invIn.checked = !!s.invertY;
    }

    loadLevel(levelNum, announce = true) {
      const builders = { 1: buildLevel1, 2: buildLevel2, 3: buildLevel3, 4: buildLevel4 };
      const build = builders[levelNum] || buildLevel1;
      this.scene = build(this);
      this.renderer.setScene(this.scene);
      this.controller.spawn(this.scene.spawn);
      this.updateHUD();

      if (announce) {
        this.sound.startRoomAmbient(levelNum);
        this._showChapterBanner(CHAPTER_META[levelNum - 1].roman, this.scene.title.replace(/^Chapter [IV]+ — /, ''), this.scene.subtitle);
      }
    }

    transitionToLevel(nextLevel) {
      if (this.transitioning) return;
      this.transitioning = true;
      this.controller.setEnabled(false);
      this.sound.playDoorOpen();

      // Smooth fade to black, load next chapter, fade in
      let t = 0;
      const fadeOut = setInterval(() => {
        t += 0.06;
        this.renderer.fade = Math.min(1, t);
        if (t >= 1) {
          clearInterval(fadeOut);
          this.state.initLevel(nextLevel, true);
          this.loadLevel(nextLevel, true);
          let t2 = 1;
          const fadeIn = setInterval(() => {
            t2 -= 0.05;
            this.renderer.fade = Math.max(0, t2);
            if (t2 <= 0) {
              clearInterval(fadeIn);
              this.transitioning = false;
              if (!this.menuOpen && !PuzzleUI.isOpen) {
                this.controller.setEnabled(true);
              }
            }
          }, 22);
        }
      }, 22);
    }

    triggerVictory() {
      this.controller.setEnabled(false);
      this.sound.stopAmbient();
      this.sound.playVictoryChord();
      this.inGame = false;
      this._setHUDVisible(false);

      const mins = Math.floor(this.state.elapsedSeconds / 60);
      const secs = Math.floor(this.state.elapsedSeconds % 60);
      const timeStr = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
      const statsEl = document.getElementById('victory-stats');
      statsEl.innerHTML = `
        <div class="vstat"><small>Total Escape Time</small><strong>${timeStr}</strong></div>
        <div class="vstat"><small>Puzzles Solved</small><strong>${Math.max(this.state.puzzlesSolved, 12)}</strong></div>
        <div class="vstat"><small>Hints Requested</small><strong>${this.state.hintsUsed}</strong></div>
        <div class="vstat"><small>Architect Rank</small><strong>${this.state.getRank()}</strong></div>
      `;
      document.getElementById('victory-overlay').classList.remove('hidden');
    }

    _showChapterBanner(eyebrow, title, sub) {
      const b = document.getElementById('chapter-banner');
      document.getElementById('banner-eyebrow').textContent = eyebrow;
      document.getElementById('banner-title').textContent = title;
      document.getElementById('banner-sub').textContent = sub;
      b.classList.remove('hidden');
      // Restart animation cleanly
      b.style.animation = 'none';
      void b.offsetWidth;
      b.style.animation = '';
      clearTimeout(this._bannerTimer);
      this._bannerTimer = setTimeout(() => b.classList.add('hidden'), 2850);
    }

    _setHUDVisible(vis) {
      document.getElementById('hud-top').classList.toggle('hidden', !vis);
      document.getElementById('hud-bottom').classList.toggle('hidden', !vis);
      document.getElementById('reticle-wrap').classList.toggle('hidden', !vis);
    }

    openMenu() {
      this.menuOpen = true;
      PuzzleUI.close(true);
      document.getElementById('journal-modal').classList.add('hidden');
      this.controller.setEnabled(false);
      this._setHUDVisible(false);
      this._showMenuSubview('main');
      this._refreshMenuButtons();
      document.getElementById('menu-overlay').classList.remove('hidden');
    }

    closeMenu() {
      this.menuOpen = false;
      this.inGame = true;
      document.getElementById('menu-overlay').classList.add('hidden');
      this._setHUDVisible(true);
      this.sound.startRoomAmbient(this.state.level);
      this.controller.setEnabled(true);
      this.updateHUD();
    }

    _showMenuSubview(view) {
      document.getElementById('menu-main-view').classList.toggle('hidden', view !== 'main');
      document.getElementById('menu-chapters-view').classList.toggle('hidden', view !== 'chapters');
      document.getElementById('menu-settings-view').classList.toggle('hidden', view !== 'settings');
      if (view === 'chapters') this._renderChaptersGrid();
    }

    _refreshMenuButtons() {
      const resumeBtn = document.getElementById('btn-resume-play');
      const canResume = this.inGame || this.state.hasSave();
      resumeBtn.classList.toggle('hidden', !canResume);
      if (canResume) {
        const meta = CHAPTER_META[(this.state.level || 1) - 1];
        resumeBtn.textContent = `Resume — ${meta.roman}: ${meta.name}`;
      }
    }

    _renderChaptersGrid() {
      const grid = document.getElementById('chapters-grid');
      const expToggle = document.getElementById('toggle-explorer-mode');
      expToggle.checked = !!this.state.explorerMode;

      grid.innerHTML = CHAPTER_META.map((ch) => {
        const unlocked = this.state.explorerMode || ch.num <= (this.state.unlockedLevel || 1);
        return `
          <div class="chapter-card ${unlocked ? '' : 'locked'}" data-lvl="${ch.num}">
            <small>${ch.roman} ${unlocked ? '· UNLOCKED' : '· LOCKED'}</small>
            <strong>${ch.name}</strong>
            <p>${ch.desc}</p>
          </div>
        `;
      }).join('');

      grid.querySelectorAll('.chapter-card:not(.locked)').forEach((card) => {
        card.onclick = () => {
          const lvl = Number(card.dataset.lvl);
          this.sound.init();
          this.sound.playClick(1.1);
          // Start clean instance of chosen chapter (preserving unlockedLevel & explorerMode)
          const savedUnlocked = Math.max(this.state.unlockedLevel, lvl);
          const savedExp = this.state.explorerMode;
          const savedSettings = { ...this.state.settings };
          this.state.resetAll(false);
          this.state.unlockedLevel = savedUnlocked;
          this.state.explorerMode = savedExp;
          this.state.settings = savedSettings;
          this.state.initLevel(lvl, false);
          this.loadLevel(lvl, true);
          this.closeMenu();
        };
      });
    }

    _updateReticle(obj) {
      const ret = document.getElementById('reticle');
      const prompt = document.getElementById('interact-prompt');
      if (!obj) {
        ret.classList.remove('active');
        prompt.classList.add('hidden');
        return;
      }
      ret.classList.add('active');
      document.getElementById('interact-label').textContent = obj.label || 'Mechanism';
      document.getElementById('interact-action').textContent = `[CLICK] ${obj.actionHint || 'Inspect'}`;
      prompt.classList.remove('hidden');
    }

    updateHUD() {
      const meta = CHAPTER_META[(this.state.level || 1) - 1];
      document.getElementById('hud-chapter').textContent = meta.roman;
      document.getElementById('hud-title').textContent = meta.name;

      // Flashlight & UV buttons
      const fBtn = document.getElementById('btn-flashlight');
      const uvBtn = document.getElementById('btn-uv');
      fBtn.classList.toggle('active', this.state.flashlightOn && !this.state.uvMode);
      uvBtn.classList.toggle('locked', !this.state.hasUV);
      uvBtn.classList.toggle('uv-on', this.state.uvMode);
      uvBtn.textContent = this.state.hasUV ? (this.state.uvMode ? '🟣 UV: ON [U]' : '🟣 UV [U]') : '🔒 UV [Locked]';
      document.getElementById('uv-vignette').classList.toggle('hidden', !this.state.uvMode || !this.inGame);

      // Inventory hotbar
      const bar = document.getElementById('inventory-bar');
      if (this.state.inventory.length === 0) {
        bar.innerHTML = `<div class="inv-empty">Inventory Empty — Inspect objects in the room to gather tools &amp; artifacts</div>`;
      } else {
        bar.innerHTML = this.state.inventory.map((id) => {
          const item = this.state.getItemDef(id);
          return `
            <button class="inv-slot" data-item="${id}" title="Click to inspect closely (including under UV light)">
              <span class="inv-icon">${item.icon}</span>
              <div class="inv-info">
                <div class="inv-name">${item.name}</div>
                <div class="inv-tip">Inspect${item.uvSecret ? ' · UV?' : ''}</div>
              </div>
            </button>
          `;
        }).join('');

        bar.querySelectorAll('.inv-slot').forEach((btn) => {
          btn.onclick = () => this.inspectInventoryItem(btn.dataset.item);
        });
      }
    }

    inspectInventoryItem(itemId) {
      const item = this.state.getItemDef(itemId);
      if (!item) return;
      this.sound.playClick(1.1);
      PuzzleUI.open({
        title: `${item.icon} ${item.name}`,
        subtitle: 'Artifact Close-Up Inspection',
        allowUV: !!item.uvSecret,
        bodyHTML: `
          <div class="plaque-view">
            <div style="font-size:64px; margin:6px 0 12px;">${item.icon}</div>
            <p class="engraved-quote">${item.desc}</p>
            ${item.uvSecret ? `
              <div class="uv-hidden-box">
                <div class="uv-visible-note">Surface looks weathered — try toggling 365nm UV Blacklight above!</div>
                <div class="uv-secret-reveal">
                  <div class="uv-label">365nm UV PHOSPHOR REVEAL</div>
                  <div style="font-size:20px; font-family:monospace; margin-top:4px;">${item.uvSecret}</div>
                </div>
              </div>
            ` : ''}
          </div>
        `,
      });
    }

    openJournal() {
      this.sound.playClick(1.0);
      this.controller.setEnabled(false);
      const body = document.getElementById('journal-body');
      const entries = this.state.journal;
      if (entries.length === 0) {
        body.innerHTML = '<p class="puzzle-flavor">No clues recorded yet. Read journals, inspect plaques, and sweep UV light across rooms to auto-log clues here.</p>';
      } else {
        body.innerHTML = `<div class="journal-list">${entries.slice().reverse().map((c) => `
          <div class="journal-entry">
            <small>CHAPTER ${c.level}</small>
            <h5>${c.title}</h5>
            <p>${c.body}</p>
          </div>
        `).join('')}</div>`;
      }
      document.getElementById('journal-modal').classList.remove('hidden');
    }

    closeJournal() {
      document.getElementById('journal-modal').classList.add('hidden');
      if (!this.menuOpen && !PuzzleUI.isOpen) this.controller.setEnabled(true);
    }

    requestHint() {
      this.sound.playClick(1.3);
      const hint = this.state.getNextHint();
      PuzzleUI.toast(`HINT (${hint.tier}/${hint.maxTier}): ${hint.text}`, 'hint', 6500);
    }

    _bindUI() {
      document.getElementById('btn-resume-play').onclick = () => {
        this.sound.init();
        this.sound.playClick(1.1);
        this.closeMenu();
      };

      document.getElementById('btn-start-new').onclick = () => {
        this.sound.init();
        this.sound.playClick(1.1);
        const savedUnlocked = this.state.unlockedLevel;
        const savedExp = this.state.explorerMode;
        const savedSettings = { ...this.state.settings };
        this.state.resetAll(true);
        this.state.unlockedLevel = savedUnlocked;
        this.state.explorerMode = savedExp;
        this.state.settings = savedSettings;
        this.state.initLevel(1, false);
        this.loadLevel(1, true);
        this.closeMenu();
      };

      document.getElementById('btn-open-chapters').onclick = () => { this.sound.playClick(); this._showMenuSubview('chapters'); };
      document.getElementById('btn-open-settings').onclick = () => { this.sound.playClick(); this._showMenuSubview('settings'); };
      document.getElementById('btn-back-from-chapters').onclick = () => { this.sound.playClick(); this._showMenuSubview('main'); };
      document.getElementById('btn-back-from-settings').onclick = () => { this.sound.playClick(); this._showMenuSubview('main'); };

      document.getElementById('toggle-explorer-mode').onchange = (e) => {
        this.state.explorerMode = e.target.checked;
        this.state.save();
        this._renderChaptersGrid();
      };

      // Settings listeners
      document.getElementById('set-quality').onchange = (e) => {
        this.state.settings.quality = e.target.value;
        this.renderer.setQuality(e.target.value);
        this.state.save();
      };
      document.getElementById('set-fov').oninput = (e) => {
        this.state.settings.fov = Number(e.target.value);
        document.getElementById('lbl-fov').textContent = `${e.target.value}°`;
        this.state.save();
      };
      document.getElementById('set-sens').oninput = (e) => {
        this.state.settings.sensitivity = Number(e.target.value);
        document.getElementById('lbl-sens').textContent = `${Number(e.target.value).toFixed(1)}×`;
        this.state.save();
      };
      document.getElementById('set-vol').oninput = (e) => {
        this.state.settings.volume = Number(e.target.value);
        document.getElementById('lbl-vol').textContent = `${Math.round(e.target.value * 100)}%`;
        this.sound.setVolume(this.state.settings.volume);
        this.state.save();
      };
      document.getElementById('set-mute').onchange = (e) => {
        this.state.settings.muted = e.target.checked;
        this.sound.setMuted(e.target.checked);
        this.state.save();
      };
      document.getElementById('set-invert').onchange = (e) => {
        this.state.settings.invertY = e.target.checked;
        this.state.save();
      };

      // HUD buttons
      document.getElementById('btn-flashlight').onclick = () => {
        this.state.flashlightOn = !this.state.flashlightOn;
        if (this.state.flashlightOn) this.state.uvMode = false;
        this.sound.playClick(1.15);
        this.updateHUD();
      };
      document.getElementById('btn-uv').onclick = () => {
        if (!this.state.hasUV) {
          this.sound.playError();
          PuzzleUI.toast('Unlock the Side Cabinet in Chapter I to obtain the 365nm UV Blacklight Lens!', 'warn');
          return;
        }
        this.state.uvMode = !this.state.uvMode;
        if (this.state.uvMode) this.state.flashlightOn = true;
        this.sound.playClick(1.5);
        this.updateHUD();
      };
      document.getElementById('btn-journal').onclick = () => this.openJournal();
      document.getElementById('btn-hint').onclick = () => this.requestHint();
      document.getElementById('btn-menu').onclick = () => this.openMenu();
      document.getElementById('puzzle-close-btn').onclick = () => PuzzleUI.close();
      document.getElementById('journal-close-btn').onclick = () => this.closeJournal();

      document.getElementById('btn-victory-replay').onclick = () => {
        document.getElementById('victory-overlay').classList.add('hidden');
        document.getElementById('btn-start-new').click();
      };
      document.getElementById('btn-victory-chapters').onclick = () => {
        document.getElementById('victory-overlay').classList.add('hidden');
        this.state.explorerMode = true;
        this.openMenu();
        this._showMenuSubview('chapters');
      };

      // Global Shortcuts (ESC, J, H)
      window.addEventListener('keydown', (e) => {
        if (e.code === 'Escape') {
          if (PuzzleUI.isOpen) {
            PuzzleUI.close();
          } else if (!document.getElementById('journal-modal').classList.contains('hidden')) {
            this.closeJournal();
          } else if (!this.menuOpen && this.inGame) {
            this.openMenu();
          } else if (this.menuOpen && this.inGame) {
            this.closeMenu();
          }
        } else if (e.code === 'KeyJ' && this.inGame && !this.menuOpen && !PuzzleUI.isOpen) {
          const jm = document.getElementById('journal-modal');
          if (jm.classList.contains('hidden')) this.openJournal();
          else this.closeJournal();
        } else if (e.code === 'KeyH' && this.inGame && !this.menuOpen && !PuzzleUI.isOpen) {
          this.requestHint();
        }
      });
    }

    _startLoop() {
      const tick = (now) => {
        requestAnimationFrame(tick);
        const dt = Math.min(0.05, (now - (this.lastTime || now)) / 1000);
        this.lastTime = now;

        if (this.inGame && !this.menuOpen && !this.transitioning) {
          this.state.elapsedSeconds += dt;
          const m = Math.floor(this.state.elapsedSeconds / 60);
          const s = Math.floor(this.state.elapsedSeconds % 60);
          document.getElementById('hud-timer').textContent = `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
          this.controller.update(dt);
        }

        if (this.scene && this.scene.update) {
          this.scene.update(dt, now * 0.001);
        }

        // Gentle cinematic slow orbit camera behind Title Menu
        let cam;
        if (this.menuOpen && !this.inGame) {
          this.menuOrbitAngle += dt * 0.14;
          cam = {
            pos: [Math.sin(this.menuOrbitAngle) * 2.4, 1.75, Math.cos(this.menuOrbitAngle) * 2.4],
            yaw: this.menuOrbitAngle,
            pitch: -0.06,
            fov: 62,
          };
        } else {
          cam = this.controller.getCamera();
        }

        this.renderer.render(cam, this.state, dt);
      };
      requestAnimationFrame(tick);
    }
  }

  window.addEventListener('DOMContentLoaded', () => {
    global.EscapeApp = new EscapeApp();
  });
})(typeof window !== 'undefined' ? window : globalThis);
