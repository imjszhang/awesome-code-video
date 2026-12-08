(function () {
  'use strict';

  const UOL = (window.UpOverLava = window.UpOverLava || {});

  const STORAGE_KEY = 'up_over_lava_best_v1';

  class Game {
    constructor() {
      this.canvas = document.getElementById('game-canvas');
      this.renderer = new UOL.Renderer(this.canvas);
      this.sound = new UOL.SoundEngine();

      this.lavaOcean = new UOL.LavaOcean();
      this.house = new UOL.House();
      // Frame the hero balloon house immediately on the left showcase side for the title poster!
      this.house.x = 315;
      this.house.y = 368;
      const anchor = this.house.getChimneyAnchor();
      for (let i = 0; i < this.house.balloons.length; i++) {
        this.house.balloons[i].x = anchor.x + this.house.balloons[i].targetRelX;
        this.house.balloons[i].y = anchor.y + this.house.balloons[i].targetRelY;
      }
      this.particles = new UOL.ParticleSystem();

      this.hazards = [];
      this.updrafts = [];
      this.pickups = [];
      this.furniture = [];

      // Core state
      this.mode = 'title'; // 'title' | 'playing' | 'paused' | 'dying' | 'gameover'
      this.time = 0;
      this.runTime = 0;
      this.distance = 0;
      this.scrollDist = 0;
      this.score = 0;
      this.combo = 1;
      this.comboTimer = 0;
      this.multiplier = 1;

      this.zoneIndex = 0;
      this.zone = UOL.ZONES[0];
      this.zonePrev = UOL.ZONES[0];
      this.zoneBlend = 1;
      this.zoneBannerTimer = 0;

      // Dynamic environment & juice
      this.scrollSpeed = UOL.ZONES[0].scrollSpeed;
      this.windForce = 0;
      this.windTarget = 0;
      this.windTimer = 3.5;
      this.hitstop = 0;
      this.shakeMag = 0;
      this.shakeX = 0;
      this.shakeY = 0;
      this.dyingTimer = 0;

      // Spawner timers
      this.blobTimer = 1.6;
      this.geyserTimer = 4.2;
      this.hawkTimer = 6.0;
      this.meteorTimer = 8.5;
      this.updraftTimer = 1.4;
      this.pickupTimer = 1.1;
      this.convoyTimer = 17.0;
      this.skimScoreAccum = 0;

      // Run statistics
      this.stats = {
        balloonsCaught: 0,
        balloonsPopped: 0,
        smashes: 0,
        geysersCapped: 0,
        maxCombo: 1,
        maxBalloons: UOL.PHYSICS.START_BALLOONS,
      };

      // Persistent high scores
      this.best = this._loadBest();
      this.isNewBest = false;

      // Input state
      this.keys = Object.create(null);
      this.pumpHoldTimer = 0;
      this.pointerActive = false;
      this.pointerTargetX = UOL.WORLD.START_X;

      this._cacheDom();
      this._bindEvents();
      this.renderer.resize();
      this._syncHud(true);

      this._lastTs = 0;
      this._rafId = requestAnimationFrame((ts) => this._frame(ts));
    }

    _cacheDom() {
      this.ui = {
        hud: document.getElementById('hud'),
        balloonBadge: document.getElementById('balloon-badge'),
        balloonCount: document.getElementById('balloon-count'),
        shieldPill: document.getElementById('shield-pill'),
        shieldCount: document.getElementById('shield-count'),
        scoreVal: document.getElementById('score-val'),
        distVal: document.getElementById('dist-val'),
        bestVal: document.getElementById('best-val'),
        multBadge: document.getElementById('mult-badge'),
        multVal: document.getElementById('mult-val'),
        multLabel: document.getElementById('mult-label'),
        heliumFill: document.getElementById('helium-fill'),
        heliumText: document.getElementById('helium-text'),
        furnitureSlots: document.getElementById('furniture-slots'),
        furnitureReloadFill: document.getElementById('furniture-reload-fill'),
        windPill: document.getElementById('wind-pill'),
        windArrow: document.getElementById('wind-arrow'),
        windText: document.getElementById('wind-text'),
        zoneBanner: document.getElementById('zone-banner'),
        zoneTitle: document.getElementById('zone-title'),
        zoneSub: document.getElementById('zone-sub'),
        btnPause: document.getElementById('btn-pause'),
        btnMute: document.getElementById('btn-mute'),
        btnPumpAction: document.getElementById('btn-pump-action'),
        btnDropAction: document.getElementById('btn-drop-action'),

        overlayTitle: document.getElementById('overlay-title'),
        overlayPause: document.getElementById('overlay-pause'),
        overlayGameOver: document.getElementById('overlay-gameover'),
        titleBest: document.getElementById('title-best'),

        btnPlay: document.getElementById('btn-play'),
        btnResume: document.getElementById('btn-resume'),
        btnRestartPause: document.getElementById('btn-restart-pause'),
        btnRetry: document.getElementById('btn-retry'),

        goScore: document.getElementById('go-score'),
        goDist: document.getElementById('go-dist'),
        goBestBadge: document.getElementById('go-new-best'),
        goSmashes: document.getElementById('go-smashes'),
        goCaught: document.getElementById('go-caught'),
        goPopped: document.getElementById('go-popped'),
        goZone: document.getElementById('go-zone'),
      };
    }

    _loadBest() {
      try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          return {
            score: Number(parsed.score) || 0,
            distance: Number(parsed.distance) || 0,
          };
        }
      } catch (e) {
        // Ignore storage errors
      }
      return { score: 0, distance: 0 };
    }

    _saveBest() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(this.best));
      } catch (e) {
        // Ignore storage errors
      }
    }

    _bindEvents() {
      window.addEventListener('resize', () => this.renderer.resize());

      window.addEventListener('keydown', (e) => {
        const code = e.code;
        if (
          code === 'Space' ||
          code === 'ArrowUp' ||
          code === 'ArrowDown' ||
          code === 'ArrowLeft' ||
          code === 'ArrowRight'
        ) {
          e.preventDefault();
        }

        const firstPress = !this.keys[code];
        this.keys[code] = true;

        if (code === 'KeyM' && firstPress) {
          this.sound.init();
          this._toggleMute();
          return;
        }

        if (this.mode === 'title') {
          if ((code === 'Space' || code === 'Enter') && firstPress) {
            this.startGame();
          }
          return;
        }

        if (this.mode === 'gameover') {
          if ((code === 'Space' || code === 'Enter' || code === 'KeyR') && firstPress) {
            this.startGame();
          }
          return;
        }

        if ((code === 'KeyP' || code === 'Escape') && firstPress) {
          this.togglePause();
          return;
        }

        if (code === 'KeyR' && firstPress && (this.mode === 'playing' || this.mode === 'paused')) {
          this.startGame();
          return;
        }

        if (this.mode !== 'playing') return;

        // Instant keyboard steering disables pointer steering smoothly
        if (code === 'ArrowLeft' || code === 'ArrowRight' || code === 'KeyA' || code === 'KeyD') {
          this.pointerActive = false;
        }

        if ((code === 'Space' || code === 'ArrowUp' || code === 'KeyW') && firstPress) {
          this.triggerPump();
          this.pumpHoldTimer = 0.25;
        }

        if (
          (code === 'ArrowDown' || code === 'KeyS' || code === 'ShiftLeft' || code === 'ShiftRight' || code === 'KeyX') &&
          firstPress
        ) {
          this.triggerDropFurniture();
        }
      });

      window.addEventListener('keyup', (e) => {
        this.keys[e.code] = false;
      });

      // Mouse & Touch interactions directly on canvas
      this.canvas.addEventListener('contextmenu', (e) => e.preventDefault());

      this.canvas.addEventListener('pointerdown', (e) => {
        this.sound.init();
        if (this.mode !== 'playing') return;

        const pt = this.renderer.screenToWorld(e.clientX, e.clientY);
        this.pointerActive = true;
        this.pointerTargetX = UOL.clamp(pt.x, UOL.WORLD.HOUSE_MIN_X, UOL.WORLD.HOUSE_MAX_X);

        if (e.button === 2) {
          this.triggerDropFurniture();
        } else {
          this.triggerPump();
        }
      });

      window.addEventListener('pointermove', (e) => {
        if (!this.pointerActive || this.mode !== 'playing') return;
        const pt = this.renderer.screenToWorld(e.clientX, e.clientY);
        this.pointerTargetX = UOL.clamp(pt.x, UOL.WORLD.HOUSE_MIN_X, UOL.WORLD.HOUSE_MAX_X);
      });

      window.addEventListener('pointerup', () => {
        this.pointerActive = false;
      });

      // UI buttons
      this.ui.btnPlay.addEventListener('click', () => this.startGame());
      this.ui.btnRetry.addEventListener('click', () => this.startGame());
      this.ui.btnResume.addEventListener('click', () => this.togglePause());
      this.ui.btnRestartPause.addEventListener('click', () => this.startGame());
      this.ui.btnPause.addEventListener('click', () => this.togglePause());
      this.ui.btnMute.addEventListener('click', () => {
        this.sound.init();
        this._toggleMute();
      });

      // Action buttons in bottom HUD (clickable for mouse/touch players!)
      this.ui.btnPumpAction.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
        this.sound.init();
        if (this.mode === 'playing') this.triggerPump();
      });
      this.ui.btnDropAction.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
        this.sound.init();
        if (this.mode === 'playing') this.triggerDropFurniture();
      });
    }

    _toggleMute() {
      const muted = this.sound.toggleMute();
      this.ui.btnMute.textContent = muted ? '🔇' : '🔊';
      this.ui.btnMute.setAttribute('aria-label', muted ? 'Unmute audio' : 'Mute audio');
    }

    startGame() {
      this.sound.init();
      this.sound.setMusicActive(true);

      this.mode = 'playing';
      this.runTime = 0;
      this.distance = 0;
      this.score = 0;
      this.combo = 1;
      this.comboTimer = 0;
      this.multiplier = 1;
      this.isNewBest = false;

      this.zoneIndex = 0;
      this.zone = UOL.ZONES[0];
      this.zonePrev = UOL.ZONES[0];
      this.zoneBlend = 1;
      this.scrollSpeed = this.zone.scrollSpeed;

      this.windForce = 0;
      this.windTarget = 0;
      this.windTimer = 4.0;
      this.hitstop = 0;
      this.shakeMag = 0;
      this.dyingTimer = 0;
      this.skimScoreAccum = 0;

      this.house.reset();
      this.particles.reset();
      this.hazards.length = 0;
      this.updrafts.length = 0;
      this.pickups.length = 0;
      this.furniture.length = 0;

      this.stats = {
        balloonsCaught: 0,
        balloonsPopped: 0,
        smashes: 0,
        geysersCapped: 0,
        maxCombo: 1,
        maxBalloons: this.house.balloons.length,
      };

      // Friendly opening layout so second 1 feels alive & exhilarating!
      this.updrafts.push(new UOL.Updraft(760, 128, 250));
      this.pickups.push(new UOL.Pickup('balloon', 840, 290, -135));
      this.pickups.push(new UOL.Pickup('balloon', 990, 240, -140));

      this.blobTimer = 1.6;
      this.geyserTimer = 5.4;
      this.hawkTimer = 7.5;
      this.meteorTimer = 10.0;
      this.updraftTimer = 4.6;
      this.pickupTimer = 2.0;
      this.convoyTimer = 16.0;

      this._showZoneBanner(this.zone);
      this._updateOverlays();
      this._syncHud(true);
    }

    togglePause() {
      if (this.mode === 'playing') {
        this.mode = 'paused';
        this.sound.setMusicActive(false);
        this._updateOverlays();
      } else if (this.mode === 'paused') {
        this.mode = 'playing';
        this.sound.setMusicActive(true);
        this._updateOverlays();
      }
    }

    triggerPump() {
      const res = this.house.tryPump(this.particles, this.sound);
      if (res.inflated) {
        if (this.house.balloons.length > this.stats.maxBalloons) {
          this.stats.maxBalloons = this.house.balloons.length;
        }
        if (res.luckyGold) {
          this.particles.addCallout(this.house.x + 18, this.house.y - 178, 'LUCKY GOLD BALLOON!', '#ffe45e', 1.12);
          this._addScore(180);
        }
      }
      return res;
    }

    triggerDropFurniture() {
      const drop = this.house.tryDropFurniture(this.furniture, this.particles, this.sound);
      if (drop) {
        this._addShake(4.5);
        this.particles.addCallout(
          this.house.x,
          this.house.y + 42,
          drop.spec.heavy ? 'PIANO DROP!' : drop.spec.name.toUpperCase() + '!',
          drop.spec.heavy ? '#ffe066' : '#fff2d6',
          drop.spec.heavy ? 1.1 : 0.88
        );
      }
      return drop;
    }

    _addShake(amount) {
      this.shakeMag = Math.min(20, Math.max(this.shakeMag, amount));
    }

    _addScore(basePts) {
      this.score += Math.round(basePts * this.multiplier);
    }

    _showZoneBanner(zone) {
      this.zoneBannerTimer = 2.8;
      this.ui.zoneTitle.textContent = `ZONE ${zone.index + 1} — ${zone.name}`;
      this.ui.zoneSub.textContent = zone.subtitle;
      this.ui.zoneBanner.classList.add('visible');
    }

    _updateOverlays() {
      this.ui.overlayTitle.classList.toggle('hidden', this.mode !== 'title');
      this.ui.overlayPause.classList.toggle('hidden', this.mode !== 'paused');
      this.ui.overlayGameOver.classList.toggle('hidden', this.mode !== 'gameover');
      this.ui.hud.classList.toggle('hidden', this.mode === 'title' || this.mode === 'gameover');
    }

    _frame(ts) {
      const rawDt = this._lastTs ? (ts - this._lastTs) / 1000 : 1 / 60;
      this._lastTs = ts;
      const dt = Math.min(0.05, Math.max(0.001, rawDt));

      this.update(dt);
      this.renderer.render(this);

      this._rafId = requestAnimationFrame((next) => this._frame(next));
    }

    update(dt) {
      if (this.mode === 'paused') return;

      // Micro hitstop for juicy furniture smashes!
      if (this.hitstop > 0) {
        this.hitstop -= dt;
        this._updateShake(dt);
        return;
      }

      this.time += dt;
      this._updateShake(dt);

      if (this.mode === 'title') {
        this.scrollDist += 90 * dt;
        this.lavaOcean.update(dt, UOL.ZONES[0], 90, this.particles);
        this.house.update(dt, 0, Math.sin(this.time * 0.7) * 18, 0, this.lavaOcean, this.particles, null, true);
        this.particles.update(dt, 0, 90);
        return;
      }

      if (this.mode === 'dying') {
        this.dyingTimer -= dt;
        this.scrollDist += this.scrollSpeed * 0.25 * dt;
        this.lavaOcean.update(dt, this.zone, this.scrollSpeed * 0.25, this.particles);
        this.house.update(dt, 0, this.windForce, 0, this.lavaOcean, this.particles, null, false);
        this.particles.update(dt, this.windForce, this.scrollSpeed * 0.3);
        if (this.dyingTimer <= 0) {
          this._finishGameOver();
        }
        return;
      }

      if (this.mode === 'gameover') {
        this.scrollDist += 60 * dt;
        this.lavaOcean.update(dt, this.zone, 60, this.particles);
        this.house.update(dt, 0, 0, 0, this.lavaOcean, this.particles, null, false);
        this.particles.update(dt, 0, 60);
        return;
      }

      // ---- ACTIVE GAMEPLAY UPDATE ----
      this.runTime += dt;
      this._updateZoneAndEnvironment(dt);

      // Hold-to-pump rhythmic auto-inflate convenience
      if (this.keys.Space || this.keys.ArrowUp || this.keys.KeyW) {
        this.pumpHoldTimer -= dt;
        if (this.pumpHoldTimer <= 0) {
          this.triggerPump();
          this.pumpHoldTimer = 0.28;
        }
      }

      // Compute horizontal steering input
      let inputX = 0;
      if (this.keys.ArrowLeft || this.keys.KeyA) inputX -= 1;
      if (this.keys.ArrowRight || this.keys.KeyD) inputX += 1;
      if (inputX === 0 && this.pointerActive) {
        const diff = this.pointerTargetX - this.house.x;
        if (Math.abs(diff) > 10) {
          inputX = UOL.clamp(diff / 95, -1, 1);
        }
      }

      // Check active updraft force on house
      let updraftForce = 0;
      for (let i = 0; i < this.updrafts.length; i++) {
        const u = this.updrafts[i];
        if (Math.abs(this.house.x - u.x) < u.width * 0.56) {
          updraftForce = Math.max(updraftForce, u.speed * u.getAlpha());
        }
      }

      // Update world entities
      this.lavaOcean.update(dt, this.zone, this.scrollSpeed, this.particles);
      this.house.update(
        dt,
        inputX,
        this.windForce,
        updraftForce,
        this.lavaOcean,
        this.particles,
        this.sound,
        false
      );

      this._updateSpawners(dt);
      this._updateEntities(dt);
      this._resolveCollisions();

      // Distance, multiplier & Lava Skim scoring
      const metersDelta = (this.scrollSpeed * 0.145) * dt;
      this.distance += metersDelta;
      this.scrollDist += this.scrollSpeed * dt;

      if (this.comboTimer > 0) {
        this.comboTimer -= dt;
        if (this.comboTimer <= 0) this.combo = 1;
      }

      let skimBonusMult = 1;
      if (this.house.skimTimer > 4.6) skimBonusMult = 5;
      else if (this.house.skimTimer > 2.8) skimBonusMult = 4;
      else if (this.house.skimTimer > 1.5) skimBonusMult = 3;
      else if (this.house.skimTimer > 0.55) skimBonusMult = 2;

      this.multiplier = Math.max(skimBonusMult, Math.min(5, 1 + Math.floor((this.combo - 1) / 2)));

      // Steady flight points + exciting Lava Skim bonus ticks!
      this.score += metersDelta * 2.2 * this.multiplier;
      if (this.house.isSkimming) {
        this.skimScoreAccum += dt;
        if (this.skimScoreAccum >= 0.65) {
          this.skimScoreAccum = 0;
          this._addScore(35);
          if (skimBonusMult >= 2) {
            this.particles.addCallout(
              this.house.x,
              this.house.y + 46,
              `LAVA SKIM x${skimBonusMult}!`,
              '#ffb84d',
              0.86
            );
          }
        }
      }

      // Check lava crash (Game Over!)
      const lavaY = this.lavaOcean.getHeightAt(this.house.x);
      if (this.house.y + 30 >= lavaY) {
        this._triggerLavaCrash(lavaY);
      }

      // Procedural adventure music tempo scales up with zone & tension!
      const tempo = 1.0 + this.zoneIndex * 0.1 + (this.house.balloons.length <= 4 ? 0.12 : 0);
      const danger = this.house.balloons.length <= 3 ? 1 : this.house.heatGlow;
      this.sound.updateMusic(dt, tempo, danger);

      this.particles.update(dt, this.windForce, this.scrollSpeed);
      this._syncHud(false);
    }

    _updateShake(dt) {
      if (this.shakeMag > 0.1) {
        this.shakeX = UOL.rand(-this.shakeMag, this.shakeMag);
        this.shakeY = UOL.rand(-this.shakeMag, this.shakeMag);
        this.shakeMag *= Math.exp(-12 * dt);
      } else {
        this.shakeMag = 0;
        this.shakeX = 0;
        this.shakeY = 0;
      }
    }

    _updateZoneAndEnvironment(dt) {
      // Check zone progression by distance flown
      let targetZoneIdx = 0;
      for (let i = UOL.ZONES.length - 1; i >= 0; i--) {
        if (this.distance >= UOL.ZONES[i].minDist) {
          targetZoneIdx = i;
          break;
        }
      }
      if (targetZoneIdx !== this.zoneIndex) {
        this.zonePrev = this.zone;
        this.zoneIndex = targetZoneIdx;
        this.zone = UOL.ZONES[targetZoneIdx];
        this.zoneBlend = 0;
        this._showZoneBanner(this.zone);
        this.sound.playZoneUp();
        this._addScore(350);
      }
      if (this.zoneBlend < 1) {
        this.zoneBlend = Math.min(1, this.zoneBlend + dt * 0.45);
      }
      if (this.zoneBannerTimer > 0) {
        this.zoneBannerTimer -= dt;
        if (this.zoneBannerTimer <= 0) {
          this.ui.zoneBanner.classList.remove('visible');
        }
      }

      // Continuous subtle speed escalation inside and beyond Zone 4
      const overtimeBoost = Math.max(0, (this.distance - 1500) * 0.045);
      const desiredSpeed = this.zone.scrollSpeed + Math.min(110, overtimeBoost);
      this.scrollSpeed = UOL.lerp(this.scrollSpeed, desiredSpeed, dt * 1.2);

      // Volcanic Crosswind Squalls
      this.windTimer -= dt;
      if (this.windTimer <= 0) {
        this.windTimer = UOL.rand(4.2, 7.5);
        const maxW = this.zone.windMax;
        if (Math.random() < 0.3) {
          this.windTarget = 0;
        } else {
          this.windTarget = (Math.random() < 0.5 ? -1 : 1) * UOL.rand(maxW * 0.45, maxW);
        }
      }
      this.windForce = UOL.lerp(this.windForce, this.windTarget, dt * 1.35);
    }

    _updateSpawners(dt) {
      const rate = this.zone.spawnRate + Math.min(0.65, Math.max(0, (this.distance - 1500) / 2200));

      // 1. Bubbling Magma Blobs arcing out of the lava
      this.blobTimer -= dt * rate;
      if (this.blobTimer <= 0) {
        this.blobTimer = UOL.rand(1.35, 2.35);
        // Bias slightly toward player's neighborhood so you stay moving, while remaining fair
        const x =
          Math.random() < 0.48
            ? UOL.clamp(this.house.x + UOL.rand(-240, 260), 90, UOL.WORLD.WIDTH - 90)
            : UOL.rand(110, UOL.WORLD.WIDTH - 110);
        const peakY = UOL.rand(135, 430);
        const vx = UOL.rand(-95, 55);
        this.hazards.push(new UOL.MagmaBlob(x, peakY, vx));
      }

      // 2. Towering Lava Geysers (start in late Zone 1 / full force Zone 2+)
      if (this.distance > 140) {
        this.geyserTimer -= dt * rate;
        if (this.geyserTimer <= 0) {
          this.geyserTimer = this.zoneIndex === 0 ? UOL.rand(6.2, 8.2) : UOL.rand(4.0, 6.2);
          const candidateX = UOL.clamp(
            this.house.x + UOL.rand(-280, 320),
            120,
            UOL.WORLD.WIDTH - 120
          );
          const tooClose = this.hazards.some(
            (h) => h.kind === 'geyser' && Math.abs(h.x - candidateX) < 165
          );
          if (!tooClose) {
            const maxH = UOL.rand(275, 415);
            this.hazards.push(new UOL.LavaGeyser(candidateX, maxH));
          }
        }
      }

      // 3. Swooping Ember Hawks (Zone 2+)
      if (this.zoneIndex >= 1 || this.distance > 310) {
        this.hawkTimer -= dt * rate;
        if (this.hawkTimer <= 0) {
          this.hawkTimer = UOL.rand(3.4, 5.4);
          const fromRight = Math.random() < 0.72;
          const y = UOL.clamp(this.house.y - 60 + UOL.rand(-110, 120), 110, 470);
          const spd = UOL.rand(255, 345) + this.zoneIndex * 24;
          this.hazards.push(new UOL.EmberHawk(y, fromRight, spd));
        }
      }

      // 4. Falling Volcanic Meteors (Zone 3+, rare preview in Zone 2)
      if (this.zoneIndex >= 2 || this.distance > 680) {
        this.meteorTimer -= dt * rate;
        if (this.meteorTimer <= 0) {
          this.meteorTimer = this.zoneIndex >= 2 ? UOL.rand(2.7, 4.4) : UOL.rand(5.2, 7.2);
          const sx = UOL.rand(180, UOL.WORLD.WIDTH - 80);
          const vx = UOL.rand(-185, -45);
          const vy = UOL.rand(215, 315) + this.zoneIndex * 25;
          this.hazards.push(new UOL.VolcanicMeteor(sx, vx, vy));
        }
      }

      // 5. Thermal Updrafts
      this.updraftTimer -= dt;
      if (this.updraftTimer <= 0) {
        this.updraftTimer = UOL.rand(5.2, 7.8);
        const ux = UOL.rand(UOL.WORLD.WIDTH * 0.62, UOL.WORLD.WIDTH + 40);
        this.updrafts.push(new UOL.Updraft(ux, UOL.rand(110, 150), UOL.rand(245, 310)));
      }

      // 6. Pickups: Stray Balloons, Specials, Helium Tanks, Attic Crates!
      const lowBalloons = this.house.balloons.length <= 7;
      this.pickupTimer -= dt * (lowBalloons ? 1.45 : 1.0);
      if (this.pickupTimer <= 0) {
        this.pickupTimer = UOL.rand(1.85, 3.0);
        this._spawnSmartPickup(lowBalloons);
      }

      // 7. Exciting Golden Balloon Convoys (periodic reward wave!)
      this.convoyTimer -= dt;
      if (this.convoyTimer <= 0) {
        this.convoyTimer = UOL.rand(16, 23);
        const baseY = UOL.rand(210, 420);
        for (let k = 0; k < 4; k++) {
          const kind = k === 3 ? (Math.random() < 0.55 ? 'gold' : 'frost') : 'balloon';
          this.pickups.push(
            new UOL.Pickup(kind, UOL.WORLD.WIDTH + 40 + k * 66, baseY - k * 24, -175)
          );
        }
      }
    }

    _spawnSmartPickup(lowBalloons) {
      const roll = Math.random();
      let kind = 'balloon';
      if (lowBalloons && roll < 0.24) {
        kind = 'helium';
      } else if (roll < 0.12) {
        kind = 'gold';
      } else if (roll < 0.22 && this.house.frostShield < 2) {
        kind = 'frost';
      } else if (roll < 0.34) {
        kind = 'helium';
      } else if (roll < 0.45 && this.house.furnitureQueue.length < UOL.PHYSICS.MAX_FURNITURE) {
        kind = 'crate';
      } else {
        kind = 'balloon';
      }

      const x = UOL.WORLD.WIDTH + 34;
      const y = UOL.rand(145, 505);
      const vx = -UOL.rand(130, 195);
      this.pickups.push(new UOL.Pickup(kind, x, y, vx));
    }

    _updateEntities(dt) {
      for (let i = this.updrafts.length - 1; i >= 0; i--) {
        this.updrafts[i].update(dt, this.scrollSpeed);
        if (this.updrafts[i].dead) this.updrafts.splice(i, 1);
      }

      for (let i = this.pickups.length - 1; i >= 0; i--) {
        this.pickups[i].update(dt);
        if (this.pickups[i].dead) this.pickups.splice(i, 1);
      }

      for (let i = this.furniture.length - 1; i >= 0; i--) {
        this.furniture[i].update(dt, this.lavaOcean, this.particles, this.sound);
        if (this.furniture[i].dead) this.furniture.splice(i, 1);
      }

      for (let i = this.hazards.length - 1; i >= 0; i--) {
        const h = this.hazards[i];
        if (h.kind === 'blob') {
          h.update(dt, this.lavaOcean, this.scrollSpeed, this.particles, this.sound);
        } else if (h.kind === 'geyser') {
          h.update(dt, this.lavaOcean, this.scrollSpeed, this.particles, this.sound);
        } else if (h.kind === 'hawk') {
          h.update(dt, this.particles);
        } else if (h.kind === 'meteor') {
          h.update(dt, this.lavaOcean, this.particles, this.sound);
        }
        if (h.dead) this.hazards.splice(i, 1);
      }
    }

    _resolveCollisions() {
      const house = this.house;
      const cluster = house.getClusterCenter();

      // 1. FURNITURE vs. HAZARDS (SMASH & GEYSER CAPPING!)
      for (let fi = this.furniture.length - 1; fi >= 0; fi--) {
        const f = this.furniture[fi];
        if (f.dead) continue;

        for (let hi = this.hazards.length - 1; hi >= 0; hi--) {
          const h = this.hazards[hi];
          if (h.dead) continue;

          if (h.kind === 'geyser') {
            const lavaY = this.lavaOcean.getHeightAt(h.x);
            const gTop = h.phase === 'erupt' ? lavaY - h.currentHeight : lavaY - 68;
            if (
              Math.abs(f.x - h.x) < h.width * 0.72 + f.radius &&
              f.y + f.radius >= gTop &&
              f.y - f.radius <= lavaY + 12
            ) {
              // CAP THE GEYSER!!
              h.dead = true;
              h.capped = true;
              f.dead = true;
              this.stats.smashes++;
              this.stats.geysersCapped++;
              this._incrementCombo();
              this._addScore(350);
              house.helium = Math.min(UOL.PHYSICS.HELIUM_MAX, house.helium + 42);
              this.hitstop = 0.038;
              this._addShake(9);
              this.particles.spawnSmashExplosion(h.x, Math.min(f.y, lavaY - 24), '#ffe259');
              this.particles.spawnLavaSplash(h.x, lavaY, 22);
              this.particles.addCallout(h.x, Math.min(f.y - 22, lavaY - 75), 'GEYSER CAPPED! +350', '#ffe45e', 1.2);
              this.sound.playSmash(true);
              break;
            }
          } else {
            if (h.phase === 'telegraph' || h.phase === 'warn') continue;
            const d = Math.hypot(f.x - h.x, f.y - h.y);
            if (d < f.radius + h.radius + 8) {
              h.dead = true;
              f.smashes++;
              // Heavy Upright Piano pierces right through enemies!
              if (!f.spec.heavy) {
                f.vy = Math.max(f.vy * 0.55, 220);
                f.vx += UOL.rand(-90, 90);
              }
              this.stats.smashes++;
              this._incrementCombo();
              const pts = f.spec.score + (f.smashes > 1 ? 150 : 0);
              this._addScore(pts);
              house.helium = Math.min(UOL.PHYSICS.HELIUM_MAX, house.helium + 28);
              this.hitstop = 0.032;
              this._addShake(7.5);
              this.particles.spawnSmashExplosion(h.x, h.y, '#ffd84d');
              const label = f.smashes > 1 ? `DOUBLE BONK! +${pts}` : `SMASH! +${pts}`;
              this.particles.addCallout(h.x, h.y - 18, label, '#ffe66d', 1.12);
              this.sound.playSmash(f.spec.heavy || f.smashes > 1);
            }
          }
        }
      }

      // 2. PICKUPS vs. HOUSE & BALLOON BOUQUET
      for (let pi = this.pickups.length - 1; pi >= 0; pi--) {
        const p = this.pickups[pi];
        let caught = false;

        // Generous check vs house body or bouquet center
        if (Math.hypot(p.x - house.x, p.y - house.y) < 58 + p.radius) {
          caught = true;
        } else if (Math.hypot(p.x - cluster.x, p.y - cluster.y) < cluster.r + p.radius + 10) {
          caught = true;
        }

        if (caught) {
          p.dead = true;
          this._collectPickup(p);
        }
      }

      // 3. HAZARDS vs. INDIVIDUAL BALLOONS & HOUSE BODY
      for (let hi = this.hazards.length - 1; hi >= 0; hi--) {
        const h = this.hazards[hi];
        if (h.dead || h.phase === 'telegraph' || h.phase === 'warn') continue;

        if (h.kind === 'geyser') {
          if (h.phase !== 'erupt' || h.hitCooldown > 0) continue;
          const lavaY = this.lavaOcean.getHeightAt(h.x);
          const gTop = lavaY - h.currentHeight;
          const halfW = h.width * 0.44;

          // Check individual balloons inside erupting lava pillar
          let hitBalloonIdx = -1;
          for (let bi = 0; bi < house.balloons.length; bi++) {
            const b = house.balloons[bi];
            if (Math.abs(b.x - h.x) < halfW + b.radius * 0.7 && b.y + b.radius > gTop && b.y < lavaY) {
              hitBalloonIdx = bi;
              break;
            }
          }
          if (hitBalloonIdx >= 0) {
            h.hitCooldown = 0.24;
            this._hitBalloon(hitBalloonIdx, h.x, gTop);
            continue;
          }

          // Check house body inside lava pillar
          if (
            house.invulnTimer <= 0 &&
            Math.abs(house.x - h.x) < halfW + 30 &&
            house.y + 26 > gTop &&
            house.y - 26 < lavaY
          ) {
            h.hitCooldown = 0.55;
            this._hitHouseBody(h.x, house.y);
          }
          continue;
        }

        // Projectile hazard (Blob, Hawk, Meteor) vs. individual balloons!
        let closestDist = Infinity;
        let hitBalloonIdx = -1;
        for (let bi = 0; bi < house.balloons.length; bi++) {
          const b = house.balloons[bi];
          const d = Math.hypot(h.x - b.x, h.y - b.y);
          const hitD = b.radius + h.radius * 0.82;
          if (d < hitD) {
            hitBalloonIdx = bi;
            break;
          }
          const gap = d - hitD;
          if (gap < closestDist) closestDist = gap;
        }

        if (hitBalloonIdx >= 0) {
          h.dead = true;
          this._hitBalloon(hitBalloonIdx, h.x, h.y);
          continue;
        }

        // Projectile hazard vs. House body
        const dHouse = Math.hypot(h.x - house.x, h.y - house.y);
        const houseHitR = 35 + h.radius * 0.8;
        if (dHouse < houseHitR) {
          h.dead = true;
          this._hitHouseBody(h.x, h.y);
          continue;
        }

        // Exciting Close Call bonus!
        const minGap = Math.min(closestDist, dHouse - houseHitR);
        if (!h.closeCalled && minGap < UOL.PHYSICS.CLOSE_CALL_PAD) {
          h.closeCalled = true;
          this._addScore(110);
          this.particles.spawnCatchSparkle(h.x, h.y, '#ffe680');
          this.particles.addCallout(house.x, house.y - 125, 'CLOSE CALL! +110', '#fff099', 0.9);
        }
      }
    }

    _incrementCombo() {
      this.combo++;
      this.comboTimer = 4.2;
      if (this.combo > this.stats.maxCombo) this.stats.maxCombo = this.combo;
    }

    _collectPickup(p) {
      const house = this.house;
      this._incrementCombo();

      if (p.kind === 'balloon') {
        house.addBalloon('normal', p.color, { x: p.x, y: p.y });
        this.stats.balloonsCaught++;
        this._addScore(100);
        house.helium = Math.min(UOL.PHYSICS.HELIUM_MAX, house.helium + 16);
        this.particles.spawnCatchSparkle(p.x, p.y, p.color.base);
        this.particles.addCallout(p.x, p.y - 14, `+1 BALLOON!`, p.color.hi, 0.92);
        this.sound.playCatch(this.combo, false);
      } else if (p.kind === 'gold') {
        house.addBalloon('gold', null, { x: p.x, y: p.y });
        this.stats.balloonsCaught++;
        this._addScore(280);
        house.helium = Math.min(UOL.PHYSICS.HELIUM_MAX, house.helium + 35);
        this.particles.spawnCatchSparkle(p.x, p.y, '#ffe14d');
        this.particles.addCallout(p.x, p.y - 16, 'GOLDEN LIFT! +280', '#ffe45e', 1.15);
        this.sound.playCatch(this.combo, true);
      } else if (p.kind === 'frost') {
        house.addBalloon('frost', null, { x: p.x, y: p.y });
        this.stats.balloonsCaught++;
        this._addScore(200);
        this.particles.spawnShieldBurst(p.x, p.y);
        this.particles.addCallout(p.x, p.y - 16, 'FROST SHIELD!', '#9cf6ff', 1.12);
        this.sound.playCatch(this.combo, true);
      } else if (p.kind === 'helium') {
        house.helium = UOL.PHYSICS.HELIUM_MAX;
        house.addBalloon('normal');
        house.addBalloon('normal');
        this.stats.balloonsCaught += 2;
        this._addScore(180);
        house.vy = Math.max(UOL.PHYSICS.MAX_VY_UP, house.vy - 120);
        this.particles.spawnCatchSparkle(p.x, p.y, '#63efff');
        this.particles.addCallout(p.x, p.y - 16, 'HELIUM SURGE! +2', '#7ef6ff', 1.1);
        this.sound.playCatch(this.combo, true);
      } else if (p.kind === 'crate') {
        house.refillFurnitureCrate();
        this._addScore(180);
        this.particles.spawnCatchSparkle(p.x, p.y, '#ffcf56');
        this.particles.addCallout(p.x, p.y - 16, 'PIANO READY!', '#ffe378', 1.12);
        this.sound.playCatch(this.combo, true);
      }

      if (house.balloons.length > this.stats.maxBalloons) {
        this.stats.maxBalloons = house.balloons.length;
      }
    }

    _hitBalloon(balloonIdx, hitX, hitY) {
      const house = this.house;
      if (house.frostShield > 0) {
        house.frostShield--;
        this.particles.spawnShieldBurst(hitX, hitY);
        this.particles.addCallout(hitX, hitY - 16, 'FROST BLOCK!', '#a8f8ff', 1.0);
        this.sound.playShieldBlock();
        this._addShake(4);
        return;
      }
      house.popBalloon(balloonIdx, this.particles, this.sound, hitX, hitY);
      this.stats.balloonsPopped++;
      this.combo = 1;
      this.comboTimer = 0;
      this._addShake(6.5);
      if (house.balloons.length === 3) {
        this.particles.addCallout(house.x, house.y - 100, 'LOW BALLOONS! PUMP!', '#ff6e54', 1.15);
      }
    }

    _hitHouseBody(hitX, hitY) {
      const house = this.house;
      if (house.invulnTimer > 0) return;

      if (house.frostShield > 0) {
        house.frostShield--;
        house.invulnTimer = 0.45;
        this.particles.spawnShieldBurst(house.x, house.y);
        this.particles.addCallout(house.x, house.y - 54, 'FROST BLOCK!', '#a8f8ff', 1.0);
        this.sound.playShieldBlock();
        this._addShake(5);
        return;
      }

      house.invulnTimer = UOL.PHYSICS.HOUSE_HIT_INVULN;
      house.hurtFlash = 1.0;
      house.vy = Math.min(UOL.PHYSICS.MAX_VY_DOWN, house.vy + 115);
      house.angVel += (hitX >= house.x ? -1 : 1) * 3.8;

      const snapped = house.releaseLooseBalloons(2);
      this.stats.balloonsPopped += snapped.length;
      this.combo = 1;
      this.comboTimer = 0;
      this._addShake(11);
      this.particles.spawnWoodSplinters(house.x, house.y, '#f2c96b', 9);
      this.particles.addCallout(
        house.x,
        house.y - 52,
        snapped.length > 0 ? `-${snapped.length} STRINGS SNAPPED!` : 'DIRECT HIT!',
        '#ff6b4a',
        1.08
      );
      this.sound.playHouseHit();
    }

    _triggerLavaCrash(lavaY) {
      this.mode = 'dying';
      this.dyingTimer = 0.95;
      this.house.sinking = true;
      this.sound.setMusicActive(false);

      // Dramatic final strings snap — surviving balloons float away into the volcanic sky!
      this.house.releaseLooseBalloons(this.house.balloons.length);
      this._addShake(16);
      this.particles.spawnLavaSplash(this.house.x, lavaY, 38);
      this.particles.spawnWoodSplinters(this.house.x, lavaY - 8, '#f5d278', 14);
      this.particles.addCallout(this.house.x, lavaY - 68, 'INTO THE MAGMA!', '#ff7038', 1.3);
      this.sound.playGameOver();
    }

    _finishGameOver() {
      this.mode = 'gameover';
      this.zoneBannerTimer = 0;
      this.ui.zoneBanner.classList.remove('visible');
      const finalScore = Math.floor(this.score);
      const finalDist = Math.floor(this.distance);

      if (finalScore > this.best.score) {
        this.best.score = finalScore;
        this.isNewBest = true;
      }
      if (finalDist > this.best.distance) {
        this.best.distance = finalDist;
      }
      this._saveBest();

      this.ui.goScore.textContent = finalScore.toLocaleString();
      this.ui.goDist.textContent = finalDist.toLocaleString() + 'm';
      this.ui.goSmashes.textContent = String(this.stats.smashes);
      this.ui.goCaught.textContent = String(this.stats.balloonsCaught);
      this.ui.goPopped.textContent = String(this.stats.balloonsPopped);
      this.ui.goZone.textContent = `Zone ${this.zoneIndex + 1}: ${this.zone.name}`;
      this.ui.goBestBadge.classList.toggle('hidden', !this.isNewBest);

      this._syncHud(true);
      this._updateOverlays();
    }

    _syncHud(forceFull) {
      if (forceFull) {
        this.ui.titleBest.textContent =
          this.best.score > 0
            ? `BEST: ${this.best.score.toLocaleString()} pts • ${this.best.distance.toLocaleString()}m`
            : 'HOLD ONTO YOUR ROOF!';
      }

      const bCount = this.house.balloons.length;
      this.ui.balloonCount.textContent = String(bCount);
      this.ui.balloonBadge.classList.toggle('danger', bCount <= 3 && this.mode === 'playing');

      if (this.house.frostShield > 0) {
        this.ui.shieldPill.classList.remove('hidden');
        this.ui.shieldCount.textContent = String(this.house.frostShield);
      } else {
        this.ui.shieldPill.classList.add('hidden');
      }

      this.ui.scoreVal.textContent = Math.floor(this.score).toLocaleString();
      this.ui.distVal.textContent = Math.floor(this.distance).toLocaleString() + 'm';
      this.ui.bestVal.textContent = Math.max(this.best.score, Math.floor(this.score)).toLocaleString();

      // Multiplier / Lava Skim pill
      if (this.multiplier > 1 || this.house.isSkimming) {
        this.ui.multBadge.classList.remove('hidden');
        this.ui.multVal.textContent = `x${this.multiplier}`;
        this.ui.multLabel.textContent = this.house.isSkimming ? 'LAVA SKIM' : 'COMBO';
        this.ui.multBadge.classList.toggle('skim', this.house.isSkimming);
      } else {
        this.ui.multBadge.classList.add('hidden');
      }

      // Helium bar
      const hePct = Math.round((this.house.helium / UOL.PHYSICS.HELIUM_MAX) * 100);
      this.ui.heliumFill.style.width = hePct + '%';
      this.ui.heliumFill.classList.toggle('ready', this.house.helium >= UOL.PHYSICS.HELIUM_COST);
      this.ui.heliumText.textContent = this.house.inUpdraft
        ? 'UPDRAFT!'
        : this.house.isSkimming
        ? 'THERMAL!'
        : hePct + '%';

      // Wind indicator pill
      if (Math.abs(this.windForce) > 20) {
        this.ui.windPill.classList.remove('hidden');
        this.ui.windArrow.textContent = this.windForce > 0 ? '➜' : '⬅';
        this.ui.windText.textContent = Math.abs(this.windForce) > 75 ? 'GALE' : 'WIND';
      } else {
        this.ui.windPill.classList.add('hidden');
      }

      // Furniture ballast slots + attic rummage progress
      const icons = {
        armchair: '🪑',
        clock: '🕰️',
        stove: '🔥',
        tv: '📺',
        gramo: '🎺',
        piano: '🎹',
      };
      const queue = this.house.furnitureQueue;
      let html = '';
      for (let i = 0; i < UOL.PHYSICS.MAX_FURNITURE; i++) {
        if (i < queue.length) {
          const f = queue[i];
          const cls = i === 0 ? (f.heavy ? 'slot next heavy' : 'slot next') : 'slot';
          html += `<span class="${cls}" title="${f.name}">${icons[f.id] || '📦'}</span>`;
        } else {
          html += `<span class="slot empty">·</span>`;
        }
      }
      if (this._lastFurnitureHtml !== html) {
        this._lastFurnitureHtml = html;
        this.ui.furnitureSlots.innerHTML = html;
      }

      const reloadPct =
        queue.length < UOL.PHYSICS.MAX_FURNITURE
          ? Math.round((this.house.furnitureReloadTimer / UOL.PHYSICS.FURNITURE_RELOAD_TIME) * 100)
          : 100;
      this.ui.furnitureReloadFill.style.width = reloadPct + '%';
    }
  }

  window.addEventListener('DOMContentLoaded', () => {
    window.__upOverLava = new Game();
  });
})();
