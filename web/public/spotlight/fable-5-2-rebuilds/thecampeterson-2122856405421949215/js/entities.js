(function () {
  'use strict';

  const UOL = (window.UpOverLava = window.UpOverLava || {});

  let nextId = 1;

  // ---------------------------------------------------------------------------
  // LAVA OCEAN: dynamic multi-wave molten surface + bubbling hotspots
  // ---------------------------------------------------------------------------
  class LavaOcean {
    constructor() {
      this.time = 0;
      this.amp = 10;
      this.rise = 0;
      this.surgePhase = 0;
      this.bubbles = [];
      for (let i = 0; i < 18; i++) {
        this.bubbles.push(this._makeBubble(true));
      }
    }

    _makeBubble(randomProgress) {
      return {
        x: UOL.rand(30, UOL.WORLD.WIDTH - 30),
        r: 0,
        maxR: UOL.rand(7, 19),
        age: randomProgress ? UOL.rand(0, 1.4) : 0,
        life: UOL.rand(0.9, 1.9),
      };
    }

    getHeightAt(x) {
      const surge = Math.sin(this.surgePhase) * (this.rise * 0.45);
      const base = UOL.WORLD.LAVA_BASE_Y - this.rise * 0.55 + surge;
      const w1 = Math.sin(x * 0.011 + this.time * 2.5) * this.amp;
      const w2 = Math.sin(x * 0.025 - this.time * 3.8) * (this.amp * 0.42);
      const w3 = Math.cos(x * 0.048 + this.time * 5.2) * (this.amp * 0.18);
      return base + w1 + w2 + w3;
    }

    update(dt, zone, scrollSpeed, particles) {
      this.time += dt;
      this.surgePhase += dt * (0.65 + zone.index * 0.22);
      this.amp = UOL.lerp(this.amp, zone.lavaAmp, dt * 1.5);
      this.rise = UOL.lerp(this.rise, zone.lavaRise, dt * 0.9);

      for (let i = 0; i < this.bubbles.length; i++) {
        const b = this.bubbles[i];
        b.x -= scrollSpeed * 0.35 * dt;
        b.age += dt;
        const p = b.age / b.life;
        b.r = Math.sin(Math.min(1, p) * Math.PI * 0.72) * b.maxR;
        if (b.age >= b.life || b.x < -30) {
          if (b.age >= b.life && particles && b.x > 0 && b.x < UOL.WORLD.WIDTH) {
            const ly = this.getHeightAt(b.x);
            particles.spawnLavaDroplets(b.x, ly, 3, 0.55);
          }
          this.bubbles[i] = this._makeBubble(false);
          if (b.x < -30) this.bubbles[i].x = UOL.WORLD.WIDTH + UOL.rand(10, 80);
        }
      }
    }
  }

  // ---------------------------------------------------------------------------
  // INDIVIDUAL TETHERED BALLOON IN THE BOUQUET
  // ---------------------------------------------------------------------------
  class Balloon {
    constructor(anchorX, anchorY, type = 'normal', paletteEntry = null, instant = false) {
      this.id = nextId++;
      this.type = type; // 'normal' | 'gold' | 'frost'
      if (type === 'gold') {
        this.color = UOL.SPECIAL_BALLOONS.gold;
      } else if (type === 'frost') {
        this.color = UOL.SPECIAL_BALLOONS.frost;
      } else {
        this.color = paletteEntry || UOL.pick(UOL.BALLOON_PALETTE);
      }

      // Bouquet arrangement coordinates (updated dynamically when bouquet rebalances)
      this.targetRelX = UOL.rand(-48, 48);
      this.targetRelY = UOL.rand(-135, -72);
      this.layer = Math.random(); // depth sorting inside bouquet

      this.baseRadius = type === 'gold' ? 21 : type === 'frost' ? 20 : UOL.rand(16.5, 19.5);
      this.scale = instant ? 1.0 : 0.22;
      this.scaleVel = instant ? 0 : 7.2;

      this.x = instant ? anchorX + this.targetRelX : anchorX + UOL.rand(-8, 8);
      this.y = instant ? anchorY + this.targetRelY : anchorY - 12;
      this.vx = UOL.rand(-30, 30);
      this.vy = instant ? 0 : -140;

      this.wobblePhase = UOL.rand(0, Math.PI * 2);
      this.wobbleSpeed = UOL.rand(3.0, 4.8);
      this.heat = 0; // 0..1 proximity heat glow
      this.squash = 1.0;
      this.tilt = 0;
    }

    get radius() {
      return this.baseRadius * Math.max(0.25, this.scale);
    }
  }

  // ---------------------------------------------------------------------------
  // THE UP-INSPIRED VICTORIAN BALLOON HOUSE
  // ---------------------------------------------------------------------------
  class House {
    constructor() {
      this.reset();
    }

    reset() {
      this.x = UOL.WORLD.START_X;
      this.y = UOL.WORLD.START_Y;
      this.vx = 0;
      this.vy = 0;
      this.angle = 0;
      this.angVel = 0;
      this.width = 78;
      this.height = 66;

      this.helium = UOL.PHYSICS.HELIUM_MAX;
      this.pumpCooldown = 0;
      this.pumpFlash = 0;
      this.doorOpenTimer = 0;
      this.doorSide = 1;

      this.furnitureQueue = [];
      for (let i = 0; i < UOL.PHYSICS.MAX_FURNITURE; i++) {
        this.furnitureQueue.push(this._rollFurniture(false));
      }
      this.furnitureReloadTimer = 0;
      this.furnitureCooldown = 0;

      this.frostShield = 0;
      this.invulnTimer = 0;
      this.hurtFlash = 0;
      this.skimTimer = 0;
      this.isSkimming = false;
      this.inUpdraft = false;
      this.weathervaneAngle = 0;
      this.heatGlow = 0; // 0..1 magma underlight intensity

      this.balloons = [];
      this.looseBalloons = [];
      this.sinking = false;
      this.sinkProgress = 0;

      const anchor = this.getChimneyAnchor();
      for (let i = 0; i < UOL.PHYSICS.START_BALLOONS; i++) {
        const pal = UOL.BALLOON_PALETTE[i % UOL.BALLOON_PALETTE.length];
        this.balloons.push(new Balloon(anchor.x, anchor.y, 'normal', pal, true));
      }
      this.rebalanceBouquet();
    }

    _rollFurniture(preferHeavy) {
      if (preferHeavy) {
        return UOL.FURNITURE_TYPES.find((f) => f.id === 'piano') || UOL.FURNITURE_TYPES[0];
      }
      // Slight bias away from piano unless crate grants it, though piano can still appear
      const pool = UOL.FURNITURE_TYPES;
      return Math.random() < 0.14 ? pool[pool.length - 1] : pool[UOL.randInt(0, pool.length - 2)];
    }

    // World coordinates of the brick chimney top where balloon strings tie in
    getChimneyAnchor() {
      const localX = 16;
      const localY = -44;
      const cos = Math.cos(this.angle);
      const sin = Math.sin(this.angle);
      return {
        x: this.x + localX * cos - localY * sin,
        y: this.y + localX * sin + localY * cos,
      };
    }

    // Approximate center of the balloon cluster (for camera/magnet/shield visuals)
    getClusterCenter() {
      const anchor = this.getChimneyAnchor();
      if (this.balloons.length === 0) return { x: anchor.x, y: anchor.y - 40, r: 24 };
      let sx = 0;
      let sy = 0;
      for (let i = 0; i < this.balloons.length; i++) {
        sx += this.balloons[i].x;
        sy += this.balloons[i].y;
      }
      const cx = sx / this.balloons.length;
      const cy = sy / this.balloons.length;
      let maxD = 28;
      for (let i = 0; i < this.balloons.length; i++) {
        const d = Math.hypot(this.balloons[i].x - cx, this.balloons[i].y - cy) + this.balloons[i].radius;
        if (d > maxD) maxD = d;
      }
      return { x: cx, y: cy, r: maxD };
    }

    // Arrange balloons into that iconic lush Up-style teardrop bouquet!
    rebalanceBouquet() {
      const n = this.balloons.length;
      if (n === 0) return;

      // Golden angle phyllotaxis inside a teardrop silhouette above the chimney!
      const goldenAngle = 2.3999632297;
      for (let i = 0; i < n; i++) {
        const b = this.balloons[i];
        const frac = n === 1 ? 0 : i / (n - 1);
        // Teardrop profile: narrow near strings, wide full upper dome
        const radial = Math.sqrt(frac) * (34 + Math.min(n, 26) * 1.45);
        const theta = i * goldenAngle;
        const spreadX = Math.cos(theta) * radial * 1.18;
        const spreadY = Math.sin(theta) * radial * 0.84;

        // Center of bouquet floats ~106px above chimney (rises slightly with bigger clusters)
        const bouquetCenterY = -92 - Math.min(n, 24) * 1.15;
        b.targetRelX = spreadX;
        b.targetRelY = Math.min(-56, bouquetCenterY + spreadY);
        b.layer = (Math.sin(theta) + 1) * 0.5;
      }
      // Painter's order inside cluster
      this.balloons.sort((a, b) => a.layer - b.layer);
    }

    addBalloon(type = 'normal', paletteEntry = null, fromWorldPos = null) {
      if (this.balloons.length >= UOL.PHYSICS.MAX_BALLOONS) {
        // Still grant frost shield or upgrade an existing regular balloon to special!
        if (type === 'frost') {
          this.frostShield = Math.min(3, this.frostShield + 2);
          return true;
        }
        if (type === 'gold') {
          const regular = this.balloons.find((b) => b.type === 'normal');
          if (regular) {
            regular.type = 'gold';
            regular.color = UOL.SPECIAL_BALLOONS.gold;
            regular.baseRadius = 21;
            regular.scaleVel = 4.5;
            return true;
          }
        }
        return false;
      }
      const anchor = this.getChimneyAnchor();
      const b = new Balloon(anchor.x, anchor.y, type, paletteEntry, false);
      if (fromWorldPos) {
        b.x = fromWorldPos.x;
        b.y = fromWorldPos.y;
        b.scale = 0.85;
        b.scaleVel = 3.2;
      }
      this.balloons.push(b);
      if (type === 'frost') {
        this.frostShield = Math.min(3, this.frostShield + 2);
      }
      this.rebalanceBouquet();
      return true;
    }

    popBalloon(index, particles, sound, shockOriginX, shockOriginY) {
      if (index < 0 || index >= this.balloons.length) return null;
      const popped = this.balloons.splice(index, 1)[0];
      if (particles) {
        particles.spawnBalloonPop(popped.x, popped.y, popped.color.base, popped.color.hi, popped.type === 'gold');
      }
      if (sound) {
        sound.playPop(UOL.rand(0.92, 1.14));
      }
      // Recoil impulse on neighbors + sudden slight house drop feel!
      const ox = shockOriginX !== undefined ? shockOriginX : popped.x;
      const oy = shockOriginY !== undefined ? shockOriginY : popped.y;
      for (let i = 0; i < this.balloons.length; i++) {
        const nb = this.balloons[i];
        const dx = nb.x - ox;
        const dy = nb.y - oy;
        const d = Math.max(12, Math.hypot(dx, dy));
        if (d < 110) {
          const push = (1 - d / 110) * 190;
          nb.vx += (dx / d) * push;
          nb.vy += (dy / d) * push;
        }
      }
      this.vy = Math.min(UOL.PHYSICS.MAX_VY_DOWN, this.vy + 26);
      this.angVel += UOL.rand(-1.2, 1.2);
      this.rebalanceBouquet();
      return popped;
    }

    // Snap strings so balloons float wildly away into the sky!
    releaseLooseBalloons(count) {
      const released = [];
      for (let c = 0; c < count && this.balloons.length > 0; c++) {
        // Release from outer edges first
        const idx = this.balloons.length - 1;
        const b = this.balloons.splice(idx, 1)[0];
        this.looseBalloons.push({
          x: b.x,
          y: b.y,
          vx: b.vx * 0.4 + UOL.rand(-70, 70),
          vy: UOL.rand(-210, -135),
          radius: b.radius,
          color: b.color,
          type: b.type,
          wobble: UOL.rand(0, Math.PI * 2),
          life: 4.5,
        });
        released.push(b);
      }
      this.rebalanceBouquet();
      return released;
    }

    tryPump(particles, sound) {
      if (this.pumpCooldown > 0 || this.sinking) return { pumped: false };
      this.pumpCooldown = UOL.PHYSICS.PUMP_COOLDOWN;
      this.pumpFlash = 1.0;

      const anchor = this.getChimneyAnchor();
      const canInflate =
        this.helium >= UOL.PHYSICS.HELIUM_COST && this.balloons.length < UOL.PHYSICS.MAX_BALLOONS;

      if (canInflate) {
        this.helium = Math.max(0, this.helium - UOL.PHYSICS.HELIUM_COST);
        // Tiny exciting chance of inflating a lucky Golden Balloon!
        const isLuckyGold = Math.random() < 0.06;
        this.addBalloon(isLuckyGold ? 'gold' : 'normal');
        this.vy = Math.max(UOL.PHYSICS.MAX_VY_UP, Math.min(this.vy, 60) + UOL.PHYSICS.PUMP_IMPULSE);
        if (particles) particles.spawnChimneyPuff(anchor.x, anchor.y, true);
        if (sound) sound.playInflate(true);
        return { pumped: true, inflated: true, luckyGold: isLuckyGold };
      }

      // Even at max balloons or low helium, pressing pump fires a snappy helium lift puff!
      if (this.helium >= UOL.PHYSICS.HELIUM_COST * 0.65 && this.balloons.length >= UOL.PHYSICS.MAX_BALLOONS) {
        this.helium = Math.max(0, this.helium - UOL.PHYSICS.HELIUM_COST * 0.55);
        this.vy = Math.max(UOL.PHYSICS.MAX_VY_UP, Math.min(this.vy, 80) + UOL.PHYSICS.PUMP_IMPULSE * 0.9);
        if (particles) particles.spawnChimneyPuff(anchor.x, anchor.y, true);
        if (sound) sound.playInflate(false);
        return { pumped: true, inflated: false, fullBoost: true };
      }

      // Dry emergency flutter so input always feels responsive
      this.vy = Math.max(UOL.PHYSICS.MAX_VY_UP, this.vy + UOL.PHYSICS.DRY_PUFF_IMPULSE);
      if (particles) particles.spawnChimneyPuff(anchor.x, anchor.y, false);
      if (sound) sound.playInflate(false);
      return { pumped: true, inflated: false };
    }

    tryDropFurniture(furnitureList, particles, sound) {
      if (this.furnitureCooldown > 0 || this.furnitureQueue.length === 0 || this.sinking) {
        return null;
      }
      this.furnitureCooldown = UOL.PHYSICS.FURNITURE_COOLDOWN;
      const spec = this.furnitureQueue.shift();
      this.doorOpenTimer = 0.42;
      this.doorSide = this.vx >= 0 ? -1 : 1;

      // Instant upward ballast recoil!
      this.vy = Math.max(UOL.PHYSICS.MAX_VY_UP, Math.min(this.vy, 90) + UOL.PHYSICS.FURNITURE_BOOST_VY);
      this.angVel += this.doorSide * 2.2;

      const proj = new FurnitureDrop(
        this.x + this.doorSide * 10,
        this.y + 24,
        this.vx * 0.35 + this.doorSide * 38,
        UOL.PHYSICS.FURNITURE_DROP_VY,
        spec
      );
      furnitureList.push(proj);

      if (particles) particles.spawnBallastBurst(this.x, this.y + 24);
      if (sound) sound.playFurnitureDrop();
      return proj;
    }

    refillFurnitureCrate() {
      while (this.furnitureQueue.length < UOL.PHYSICS.MAX_FURNITURE) {
        this.furnitureQueue.push(this._rollFurniture(false));
      }
      // Put a mighty Upright Piano right at the front of the queue!
      this.furnitureQueue[0] = this._rollFurniture(true);
      this.furnitureReloadTimer = 0;
    }

    update(dt, inputX, windForce, updraftForce, lavaOcean, particles, sound, isTitleDemo) {
      if (this.pumpCooldown > 0) this.pumpCooldown -= dt;
      if (this.pumpFlash > 0) this.pumpFlash = Math.max(0, this.pumpFlash - dt * 3.8);
      if (this.doorOpenTimer > 0) this.doorOpenTimer = Math.max(0, this.doorOpenTimer - dt);
      if (this.furnitureCooldown > 0) this.furnitureCooldown -= dt;
      if (this.invulnTimer > 0) this.invulnTimer = Math.max(0, this.invulnTimer - dt);
      if (this.hurtFlash > 0) this.hurtFlash = Math.max(0, this.hurtFlash - dt * 3.5);

      // Update floating loose escaped balloons
      for (let i = this.looseBalloons.length - 1; i >= 0; i--) {
        const lb = this.looseBalloons[i];
        lb.wobble += dt * 4.2;
        lb.x += (lb.vx + Math.sin(lb.wobble) * 32 + windForce * 0.6) * dt;
        lb.y += lb.vy * dt;
        lb.vy -= 45 * dt;
        lb.life -= dt;
        if (lb.life <= 0 || lb.y < -80) {
          this.looseBalloons.splice(i, 1);
        }
      }

      if (this.sinking) {
        this.sinkProgress += dt;
        this.vy = UOL.lerp(this.vy, 65, dt * 3);
        this.y += this.vy * dt;
        this.angle += dt * 0.55;
        this._updateBalloons(dt, windForce, lavaOcean);
        return;
      }

      // Auto-rummage attic for furniture reloads
      if (!isTitleDemo && this.furnitureQueue.length < UOL.PHYSICS.MAX_FURNITURE) {
        this.furnitureReloadTimer += dt;
        if (this.furnitureReloadTimer >= UOL.PHYSICS.FURNITURE_RELOAD_TIME) {
          this.furnitureReloadTimer = 0;
          this.furnitureQueue.push(this._rollFurniture(false));
        }
      } else {
        this.furnitureReloadTimer = 0;
      }

      // Compute buoyant lift with atmospheric altitude density curve
      let totalBalloonUnits = 0;
      for (let i = 0; i < this.balloons.length; i++) {
        totalBalloonUnits += this.balloons[i].type === 'gold' ? UOL.PHYSICS.GOLD_LIFT_MULT : 1.0;
      }

      const lavaY = lavaOcean.getHeightAt(this.x);
      const heightRatio = UOL.clamp((lavaY - this.y) / (UOL.WORLD.LAVA_BASE_Y - UOL.WORLD.CEILING_Y), 0, 1);
      // Warm denser thermal air near lava (+18% lift), thinner air near smoky ceiling (-30% lift)
      const altitudeFactor = UOL.lerp(1.18, 0.70, heightRatio);
      const liftAccel = totalBalloonUnits * UOL.PHYSICS.LIFT_PER_BALLOON * altitudeFactor;

      if (isTitleDemo) {
        // Showcase the painted-lady balloon house prominently on the left side over the glowing lava!
        const t = lavaOcean.time;
        const targetX = 315 + Math.sin(t * 0.72) * 58;
        const targetY = 368 + Math.sin(t * 1.45) * 24;
        this.vx = (targetX - this.x) * 2.4;
        this.vy = (targetY - this.y) * 2.6;
        this.x += this.vx * dt;
        this.y += this.vy * dt;
      } else {
        // Horizontal steering + volcanic crosswind
        const accelX = inputX * UOL.PHYSICS.MOVE_ACCEL + windForce * 3.1;
        this.vx += accelX * dt;
        this.vx *= Math.exp(-UOL.PHYSICS.AIR_DRAG_X * dt);
        this.vx = UOL.clamp(this.vx, -UOL.PHYSICS.MAX_VX, UOL.PHYSICS.MAX_VX);

        // Vertical buoyancy + updrafts
        const accelY = UOL.PHYSICS.GRAVITY - liftAccel - updraftForce;
        this.vy += accelY * dt;
        this.vy *= Math.exp(-UOL.PHYSICS.AIR_DRAG_Y * dt);
        this.vy = UOL.clamp(this.vy, UOL.PHYSICS.MAX_VY_UP, UOL.PHYSICS.MAX_VY_DOWN);

        this.x += this.vx * dt;
        this.y += this.vy * dt;

        // Soft arena side bounds with gentle bounce
        if (this.x < UOL.WORLD.HOUSE_MIN_X) {
          this.x = UOL.WORLD.HOUSE_MIN_X;
          this.vx = Math.max(0, this.vx * -0.25);
        } else if (this.x > UOL.WORLD.HOUSE_MAX_X) {
          this.x = UOL.WORLD.HOUSE_MAX_X;
          this.vx = Math.min(0, this.vx * -0.25);
        }

        // Soft upper ash-storm ceiling cushion (keeps balloon cluster mostly visible)
        const minHouseY = UOL.WORLD.CEILING_Y + 115;
        if (this.y < minHouseY) {
          const pen = minHouseY - this.y;
          this.vy += pen * 16 * dt;
          if (this.y < UOL.WORLD.CEILING_Y + 88) {
            this.y = UOL.WORLD.CEILING_Y + 88;
            this.vy = Math.max(0, this.vy);
          }
        }
      }

      // Pendulum sway angle: trails behind horizontal acceleration like a suspended house!
      const dangerTilt = this.balloons.length <= 3 ? Math.sin(lavaOcean.time * 8) * 0.14 : 0;
      const targetAngle = UOL.clamp(-this.vx * 0.00058 + windForce * 0.0008 + dangerTilt, -0.34, 0.34);
      const angSpring = (targetAngle - this.angle) * 28;
      this.angVel += angSpring * dt;
      this.angVel *= Math.exp(-6.5 * dt);
      this.angle += this.angVel * dt;

      // Spinning roof weathervane
      this.weathervaneAngle += (2.5 + Math.abs(this.vx) * 0.025 + Math.abs(windForce) * 0.05) * dt;

      // Lava proximity: heat under-lighting + Lava Skim risk/reward!
      const houseBottomY = this.y + 34;
      const distToLava = lavaY - houseBottomY;
      this.heatGlow = UOL.clamp(1 - distToLava / 280, 0, 1);
      this.inUpdraft = updraftForce > 10;
      this.isSkimming = !isTitleDemo && distToLava < UOL.PHYSICS.LAVA_SKIM_DIST && distToLava > 8;

      if (this.isSkimming) {
        this.skimTimer += dt;
        if (Math.random() < dt * 16 && particles) {
          particles.spawnHeatSpark(this.x + UOL.rand(-36, 36), houseBottomY + 4);
        }
      } else {
        this.skimTimer = Math.max(0, this.skimTimer - dt * 1.4);
      }

      // Helium regeneration (faster in updrafts & while lava skimming!)
      let regen = UOL.PHYSICS.HELIUM_REGEN_BASE;
      if (this.isSkimming) regen += UOL.PHYSICS.HELIUM_REGEN_SKIM;
      if (this.inUpdraft) regen += UOL.PHYSICS.HELIUM_REGEN_UPDRAFT;
      this.helium = Math.min(UOL.PHYSICS.HELIUM_MAX, this.helium + regen * dt);

      // Creaking warning sound when perilously low on balloons
      if (!isTitleDemo && this.balloons.length <= 3 && sound) {
        sound.playCreakWarning();
      }

      // Update every individual tethered balloon
      this._updateBalloons(dt, windForce, lavaOcean);
    }

    _updateBalloons(dt, windForce, lavaOcean) {
      const anchor = this.getChimneyAnchor();
      const t = lavaOcean.time;

      for (let i = 0; i < this.balloons.length; i++) {
        const b = this.balloons[i];
        b.wobblePhase += b.wobbleSpeed * dt;

        // Inflation pop-in spring
        const scaleForce = (1.0 - b.scale) * 165;
        b.scaleVel += scaleForce * dt;
        b.scaleVel *= Math.exp(-11 * dt);
        b.scale = Math.max(0.2, b.scale + b.scaleVel * dt);

        // Spring toward bouquet slot above the chimney, lagging slightly behind house velocity
        const swayX = Math.sin(b.wobblePhase) * 7 + windForce * 0.24 - this.vx * 0.085;
        const swayY = Math.cos(b.wobblePhase * 0.85) * 4.5;
        const tx = anchor.x + b.targetRelX + swayX;
        const ty = anchor.y + b.targetRelY + swayY;

        const k = 32;
        b.vx += (tx - b.x) * k * dt;
        b.vy += (ty - b.y) * k * dt;
        b.vx *= Math.exp(-7.2 * dt);
        b.vy *= Math.exp(-7.2 * dt);
        b.x += b.vx * dt;
        b.y += b.vy * dt;

        // Keep string taut max length
        const dx = b.x - anchor.x;
        const dy = b.y - anchor.y;
        const dist = Math.hypot(dx, dy);
        const maxLen = Math.hypot(b.targetRelX, b.targetRelY) + 18;
        if (dist > maxLen && dist > 1) {
          b.x = anchor.x + (dx / dist) * maxLen;
          b.y = anchor.y + (dy / dist) * maxLen;
        }

        // Squash & stretch based on speed + heat proximity
        const speed = Math.hypot(b.vx, b.vy);
        b.squash = UOL.lerp(b.squash, UOL.clamp(1 + speed * 0.00055, 0.92, 1.18), dt * 12);
        b.tilt = UOL.clamp((b.x - anchor.x) * 0.005 + (b.vx + windForce) * 0.0012, -0.45, 0.45);

        const lavaY = lavaOcean.getHeightAt(b.x);
        b.heat = UOL.clamp(1 - (lavaY - b.y) / 260, 0, 1);
      }

      // Soft pairwise separation so balloons pack like plump glossy rubber orbs
      const n = this.balloons.length;
      for (let i = 0; i < n; i++) {
        const a = this.balloons[i];
        for (let j = i + 1; j < n; j++) {
          const b = this.balloons[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const minD = (a.radius + b.radius) * 0.82;
          const distSq = dx * dx + dy * dy;
          if (distSq < minD * minD && distSq > 0.01) {
            const dist = Math.sqrt(distSq);
            const overlap = (minD - dist) * 0.35;
            const nx = dx / dist;
            const ny = dy / dist;
            a.x -= nx * overlap;
            a.y -= ny * overlap;
            b.x += nx * overlap;
            b.y += ny * overlap;
          }
        }
      }
    }
  }

  // ---------------------------------------------------------------------------
  // FURNITURE BALLAST PROJECTILE (Armchair, Grandfather Clock, Piano, etc.)
  // ---------------------------------------------------------------------------
  class FurnitureDrop {
    constructor(x, y, vx, vy, spec) {
      this.id = nextId++;
      this.x = x;
      this.y = y;
      this.vx = vx;
      this.vy = vy;
      this.spec = spec;
      this.radius = spec.radius;
      this.angle = UOL.rand(-0.3, 0.3);
      this.spin = (Math.random() < 0.5 ? -1 : 1) * UOL.rand(4.5, 7.5);
      this.smashes = 0;
      this.dead = false;
    }

    update(dt, lavaOcean, particles, sound) {
      this.vy += 680 * dt;
      this.x += this.vx * dt;
      this.y += this.vy * dt;
      this.angle += this.spin * dt;

      const lavaY = lavaOcean.getHeightAt(this.x);
      if (this.y + this.radius * 0.6 >= lavaY) {
        this.dead = true;
        if (particles) {
          particles.spawnLavaSplash(this.x, lavaY, this.spec.heavy ? 24 : 15);
          particles.spawnWoodSplinters(this.x, lavaY - 6, this.spec.color, 7);
        }
        if (sound) sound.playLavaSplash(this.spec.heavy ? 0.95 : 0.65);
      }
    }
  }

  // ---------------------------------------------------------------------------
  // HAZARDS: Magma Blobs, Lava Geysers, Ember Hawks, Volcanic Meteors
  // ---------------------------------------------------------------------------
  class MagmaBlob {
    constructor(x, targetPeakY, vx) {
      this.id = nextId++;
      this.kind = 'blob';
      this.x = x;
      this.y = UOL.WORLD.LAVA_BASE_Y;
      this.vx = vx;
      this.vy = 0;
      this.targetPeakY = targetPeakY;
      this.radius = UOL.rand(17, 23);
      this.phase = 'telegraph'; // 'telegraph' -> 'air'
      this.timer = 0.68;
      this.dead = false;
      this.closeCalled = false;
      this.pulse = 0;
    }

    update(dt, lavaOcean, scrollSpeed, particles, sound) {
      this.pulse += dt * 9;
      if (this.phase === 'telegraph') {
        this.x -= scrollSpeed * 0.25 * dt;
        this.y = lavaOcean.getHeightAt(this.x);
        this.timer -= dt;
        if (Math.random() < dt * 18 && particles) {
          particles.spawnLavaDroplets(this.x + UOL.rand(-14, 14), this.y, 1, 0.5);
        }
        if (this.timer <= 0) {
          this.phase = 'air';
          const riseHeight = Math.max(150, this.y - this.targetPeakY);
          // Physics: v0 = sqrt(2 * g * h)
          this.vy = -Math.sqrt(2 * 640 * riseHeight);
          if (particles) particles.spawnLavaSplash(this.x, this.y, 10);
          if (sound) sound.playLavaSplash(0.45);
        }
      } else {
        this.vy += 640 * dt;
        this.x += this.vx * dt;
        this.y += this.vy * dt;
        if (Math.random() < dt * 28 && particles) {
          particles.spawnEmberTrail(this.x, this.y, '#ff8e2b');
        }
        if (this.vy > 0 && this.y > lavaOcean.getHeightAt(this.x) + 12) {
          this.dead = true;
          if (particles) particles.spawnLavaSplash(this.x, lavaOcean.getHeightAt(this.x), 8);
        }
      }
    }
  }

  class LavaGeyser {
    constructor(x, maxHeight) {
      this.id = nextId++;
      this.kind = 'geyser';
      this.x = x;
      this.width = 58;
      this.maxHeight = maxHeight;
      this.currentHeight = 0;
      this.phase = 'telegraph'; // 'telegraph' -> 'erupt' -> 'recede'
      this.timer = 1.25;
      this.maxTimer = 1.25;
      this.dead = false;
      this.capped = false;
      this.hitCooldown = 0;
    }

    update(dt, lavaOcean, scrollSpeed, particles, sound) {
      this.x -= scrollSpeed * 0.28 * dt;
      if (this.hitCooldown > 0) this.hitCooldown -= dt;
      const lavaY = lavaOcean.getHeightAt(this.x);

      if (this.phase === 'telegraph') {
        this.timer -= dt;
        if (Math.random() < dt * 26 && particles) {
          particles.spawnLavaDroplets(this.x + UOL.rand(-24, 24), lavaY, 1, 0.8);
        }
        if (this.timer <= 0) {
          this.phase = 'erupt';
          this.timer = 1.25;
          this.maxTimer = 1.25;
          if (particles) particles.spawnLavaSplash(this.x, lavaY, 18);
          if (sound) sound.playGeyserRoar();
        }
      } else if (this.phase === 'erupt') {
        this.currentHeight = UOL.lerp(this.currentHeight, this.maxHeight, Math.min(1, dt * 11));
        this.timer -= dt;
        if (Math.random() < dt * 36 && particles) {
          particles.spawnLavaDroplets(
            this.x + UOL.rand(-this.width * 0.45, this.width * 0.45),
            lavaY - this.currentHeight + UOL.rand(-10, 40),
            1,
            0.7
          );
        }
        if (this.timer <= 0) {
          this.phase = 'recede';
          this.timer = 0.45;
        }
      } else {
        this.currentHeight = UOL.lerp(this.currentHeight, 0, Math.min(1, dt * 8));
        this.timer -= dt;
        if (this.timer <= 0) this.dead = true;
      }

      if (this.x < -80) this.dead = true;
    }
  }

  class EmberHawk {
    constructor(y, fromRight, speed) {
      this.id = nextId++;
      this.kind = 'hawk';
      this.fromRight = fromRight;
      this.x = fromRight ? UOL.WORLD.WIDTH + 40 : -40;
      this.baseY = y;
      this.y = y;
      this.vx = fromRight ? -speed : speed;
      this.radius = 20;
      this.phase = 'warn'; // brief edge warning before swooping in
      this.timer = 0.55;
      this.flap = UOL.rand(0, Math.PI * 2);
      this.waveAmp = UOL.rand(18, 36);
      this.dead = false;
      this.closeCalled = false;
    }

    update(dt, particles) {
      this.flap += dt * 14;
      if (this.phase === 'warn') {
        this.timer -= dt;
        if (this.timer <= 0) this.phase = 'fly';
        return;
      }
      this.x += this.vx * dt;
      this.y = this.baseY + Math.sin(this.flap * 0.35) * this.waveAmp;
      if (Math.random() < dt * 22 && particles) {
        particles.spawnEmberTrail(this.x - Math.sign(this.vx) * 16, this.y, '#ff5924');
      }
      if (this.x < -90 || this.x > UOL.WORLD.WIDTH + 90) {
        this.dead = true;
      }
    }
  }

  class VolcanicMeteor {
    constructor(startX, vx, vy) {
      this.id = nextId++;
      this.kind = 'meteor';
      this.x = startX;
      this.y = -36;
      this.vx = vx;
      this.vy = vy;
      this.radius = UOL.rand(20, 26);
      this.angle = 0;
      this.spin = UOL.rand(-5, 5);
      this.phase = 'warn';
      this.timer = 0.52;
      this.dead = false;
      this.closeCalled = false;
    }

    update(dt, lavaOcean, particles, sound) {
      if (this.phase === 'warn') {
        this.timer -= dt;
        if (this.timer <= 0) this.phase = 'fall';
        return;
      }
      this.x += this.vx * dt;
      this.y += this.vy * dt;
      this.vy += 120 * dt;
      this.angle += this.spin * dt;

      if (Math.random() < dt * 38 && particles) {
        particles.spawnEmberTrail(this.x, this.y, '#ffae2b');
      }

      const lavaY = lavaOcean.getHeightAt(this.x);
      if (this.y + this.radius * 0.5 >= lavaY) {
        this.dead = true;
        if (particles) particles.spawnLavaSplash(this.x, lavaY, 16);
        if (sound) sound.playLavaSplash(0.6);
      } else if (this.x < -100 || this.x > UOL.WORLD.WIDTH + 100) {
        this.dead = true;
      }
    }
  }

  // ---------------------------------------------------------------------------
  // THERMAL UPDRAFTS (rising warm glowing currents that lift & recharge helium)
  // ---------------------------------------------------------------------------
  class Updraft {
    constructor(x, width, speed) {
      this.id = nextId++;
      this.x = x;
      this.width = width;
      this.speed = speed;
      this.phase = UOL.rand(0, Math.PI * 2);
      this.life = 8.5;
      this.age = 0;
      this.dead = false;
    }

    update(dt, scrollSpeed) {
      this.x -= scrollSpeed * 0.42 * dt;
      this.phase += dt * 4.5;
      this.age += dt;
      if (this.age >= this.life || this.x < -this.width) {
        this.dead = true;
      }
    }

    getAlpha() {
      const fadeIn = UOL.clamp(this.age / 0.6, 0, 1);
      const fadeOut = UOL.clamp((this.life - this.age) / 0.8, 0, 1);
      return fadeIn * fadeOut;
    }
  }

  // ---------------------------------------------------------------------------
  // COLLECTIBLES: Stray Balloons, Golden/Frost Balloons, Helium Tanks, Attic Crates
  // ---------------------------------------------------------------------------
  class Pickup {
    constructor(kind, x, y, vx) {
      this.id = nextId++;
      this.kind = kind; // 'balloon' | 'gold' | 'frost' | 'helium' | 'crate'
      this.x = x;
      this.y = y;
      this.baseY = y;
      this.vx = vx;
      this.vy = kind === 'balloon' || kind === 'gold' || kind === 'frost' ? UOL.rand(-24, -8) : 0;
      this.phase = UOL.rand(0, Math.PI * 2);
      this.radius = kind === 'crate' || kind === 'helium' ? 23 : 20;
      this.color =
        kind === 'gold'
          ? UOL.SPECIAL_BALLOONS.gold
          : kind === 'frost'
          ? UOL.SPECIAL_BALLOONS.frost
          : UOL.pick(UOL.BALLOON_PALETTE);
      this.dead = false;
    }

    update(dt) {
      this.phase += dt * 3.6;
      this.x += this.vx * dt;
      this.baseY += this.vy * dt;
      this.y = this.baseY + Math.sin(this.phase) * 16;

      if (this.x < -70 || this.x > UOL.WORLD.WIDTH + 70 || this.y < -60) {
        this.dead = true;
      }
    }
  }

  // ---------------------------------------------------------------------------
  // PARTICLES & FLOATING COMBAT/SCORE CALLOUTS
  // ---------------------------------------------------------------------------
  class ParticleSystem {
    constructor() {
      this.particles = [];
      this.callouts = [];
      this.ambientEmbers = [];
      for (let i = 0; i < 42; i++) {
        this.ambientEmbers.push(this._makeAmbientEmber(true));
      }
    }

    reset() {
      this.particles.length = 0;
      this.callouts.length = 0;
    }

    _makeAmbientEmber(randomY) {
      return {
        x: UOL.rand(0, UOL.WORLD.WIDTH),
        y: randomY ? UOL.rand(0, UOL.WORLD.LAVA_BASE_Y) : UOL.WORLD.LAVA_BASE_Y + UOL.rand(0, 30),
        r: UOL.rand(1.2, 3.6),
        vx: UOL.rand(-65, -20),
        vy: UOL.rand(-75, -26),
        alpha: UOL.rand(0.35, 0.85),
        hue: Math.random() < 0.65 ? '#ff9d3b' : '#ffe16b',
        flicker: UOL.rand(0, Math.PI * 2),
      };
    }

    addCallout(x, y, text, color = '#fff7d6', scale = 1.0) {
      // Gently separate callouts from any nearby active callout so text never overlaps
      let adjY = y;
      for (let attempt = 0; attempt < 5; attempt++) {
        let collided = false;
        for (let i = 0; i < this.callouts.length; i++) {
          const c = this.callouts[i];
          if (c.age < 0.85 && Math.abs(c.x - x) < 175 && Math.abs(c.y - adjY) < 32) {
            adjY -= 34;
            collided = true;
            break;
          }
        }
        if (!collided) break;
      }
      this.callouts.push({
        x: UOL.clamp(x, 120, UOL.WORLD.WIDTH - 120),
        y: UOL.clamp(adjY, 90, UOL.WORLD.LAVA_BASE_Y - 36),
        vy: -64,
        text,
        color,
        scale,
        age: 0,
        life: 1.05,
      });
    }

    spawnBalloonPop(x, y, color, hiColor, isGold) {
      // Expanding pop ring
      this.particles.push({
        kind: 'ring',
        x,
        y,
        r: 10,
        maxR: isGold ? 64 : 46,
        color: hiColor,
        age: 0,
        life: 0.24,
      });
      // Rubber confetti shreds
      const count = isGold ? 18 : 12;
      for (let i = 0; i < count; i++) {
        const a = (i / count) * Math.PI * 2 + UOL.rand(-0.25, 0.25);
        const spd = UOL.rand(110, 290);
        this.particles.push({
          kind: 'shred',
          x,
          y,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd - 35,
          gravity: 340,
          w: UOL.rand(5, 10),
          h: UOL.rand(3, 6),
          rot: UOL.rand(0, Math.PI * 2),
          spin: UOL.rand(-12, 12),
          color: i % 3 === 0 ? hiColor : color,
          age: 0,
          life: UOL.rand(0.35, 0.65),
        });
      }
    }

    spawnChimneyPuff(x, y, powered) {
      const count = powered ? 8 : 5;
      for (let i = 0; i < count; i++) {
        this.particles.push({
          kind: 'puff',
          x: x + UOL.rand(-6, 6),
          y: y + UOL.rand(-4, 4),
          vx: UOL.rand(-55, 55),
          vy: UOL.rand(-95, -25),
          r: UOL.rand(5, powered ? 12 : 8),
          color: powered ? '#aef7ff' : '#e6e2dc',
          age: 0,
          life: UOL.rand(0.28, 0.52),
        });
      }
    }

    spawnBallastBurst(x, y) {
      for (let i = 0; i < 10; i++) {
        this.particles.push({
          kind: 'puff',
          x: x + UOL.rand(-16, 16),
          y,
          vx: UOL.rand(-90, 90),
          vy: UOL.rand(-40, 70),
          r: UOL.rand(6, 13),
          color: '#fff3d4',
          age: 0,
          life: UOL.rand(0.25, 0.48),
        });
      }
    }

    spawnSmashExplosion(x, y, color = '#ffd34d') {
      this.particles.push({
        kind: 'ring',
        x,
        y,
        r: 14,
        maxR: 82,
        color: '#fff6cc',
        age: 0,
        life: 0.28,
      });
      for (let i = 0; i < 20; i++) {
        const a = UOL.rand(0, Math.PI * 2);
        const spd = UOL.rand(130, 360);
        this.particles.push({
          kind: 'spark',
          x,
          y,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd - 40,
          gravity: 420,
          r: UOL.rand(2.5, 6),
          color: i % 2 === 0 ? color : '#ff6c24',
          age: 0,
          life: UOL.rand(0.3, 0.65),
        });
      }
    }

    spawnShieldBurst(x, y) {
      this.particles.push({
        kind: 'ring',
        x,
        y,
        r: 22,
        maxR: 98,
        color: '#99f6ff',
        age: 0,
        life: 0.34,
      });
      for (let i = 0; i < 16; i++) {
        const a = UOL.rand(0, Math.PI * 2);
        const spd = UOL.rand(110, 260);
        this.particles.push({
          kind: 'spark',
          x,
          y,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd,
          gravity: 120,
          r: UOL.rand(3, 6),
          color: i % 2 === 0 ? '#e3ffff' : '#58e2ff',
          age: 0,
          life: UOL.rand(0.3, 0.55),
        });
      }
    }

    spawnLavaSplash(x, y, count = 14) {
      for (let i = 0; i < count; i++) {
        const angle = UOL.rand(-Math.PI * 0.88, -Math.PI * 0.12);
        const spd = UOL.rand(140, 360);
        this.particles.push({
          kind: 'spark',
          x: x + UOL.rand(-14, 14),
          y,
          vx: Math.cos(angle) * spd,
          vy: Math.sin(angle) * spd,
          gravity: 640,
          r: UOL.rand(3, 7.5),
          color: Math.random() < 0.45 ? '#fff275' : '#ff6b1a',
          age: 0,
          life: UOL.rand(0.35, 0.8),
        });
      }
    }

    spawnLavaDroplets(x, y, count = 3, scale = 1) {
      for (let i = 0; i < count; i++) {
        this.particles.push({
          kind: 'spark',
          x,
          y,
          vx: UOL.rand(-65, 65) * scale,
          vy: UOL.rand(-190, -80) * scale,
          gravity: 480,
          r: UOL.rand(2.2, 5) * scale,
          color: Math.random() < 0.5 ? '#ffe66d' : '#ff6d1f',
          age: 0,
          life: UOL.rand(0.3, 0.65),
        });
      }
    }

    spawnWoodSplinters(x, y, color, count = 8) {
      for (let i = 0; i < count; i++) {
        this.particles.push({
          kind: 'shred',
          x,
          y,
          vx: UOL.rand(-160, 160),
          vy: UOL.rand(-240, -90),
          gravity: 540,
          w: UOL.rand(6, 12),
          h: UOL.rand(3, 5),
          rot: UOL.rand(0, Math.PI * 2),
          spin: UOL.rand(-10, 10),
          color,
          age: 0,
          life: UOL.rand(0.4, 0.78),
        });
      }
    }

    spawnEmberTrail(x, y, color) {
      this.particles.push({
        kind: 'spark',
        x: x + UOL.rand(-7, 7),
        y: y + UOL.rand(-7, 7),
        vx: UOL.rand(-35, 35),
        vy: UOL.rand(-45, 25),
        gravity: -40,
        r: UOL.rand(2.2, 4.8),
        color,
        age: 0,
        life: UOL.rand(0.2, 0.42),
      });
    }

    spawnHeatSpark(x, y) {
      this.particles.push({
        kind: 'spark',
        x,
        y,
        vx: UOL.rand(-35, 35),
        vy: UOL.rand(-130, -55),
        gravity: -30,
        r: UOL.rand(2, 4.2),
        color: Math.random() < 0.5 ? '#fff282' : '#ff8c2e',
        age: 0,
        life: UOL.rand(0.24, 0.48),
      });
    }

    spawnCatchSparkle(x, y, color) {
      for (let i = 0; i < 10; i++) {
        const a = (i / 10) * Math.PI * 2;
        const spd = UOL.rand(70, 180);
        this.particles.push({
          kind: 'spark',
          x,
          y,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd,
          gravity: 50,
          r: UOL.rand(2.5, 4.8),
          color: i % 2 === 0 ? '#ffffff' : color,
          age: 0,
          life: UOL.rand(0.28, 0.5),
        });
      }
    }

    update(dt, windForce, scrollSpeed) {
      // Ambient volcanic ash & rising sparks
      for (let i = 0; i < this.ambientEmbers.length; i++) {
        const e = this.ambientEmbers[i];
        e.flicker += dt * 7;
        e.x += (e.vx - scrollSpeed * 0.25 + windForce * 0.9) * dt;
        e.y += e.vy * dt;
        if (e.y < -10 || e.x < -20 || e.x > UOL.WORLD.WIDTH + 20) {
          this.ambientEmbers[i] = this._makeAmbientEmber(false);
          if (e.x < -20) {
            this.ambientEmbers[i].x = UOL.WORLD.WIDTH + 10;
            this.ambientEmbers[i].y = UOL.rand(80, UOL.WORLD.LAVA_BASE_Y);
          }
        }
      }

      // Active particles
      for (let i = this.particles.length - 1; i >= 0; i--) {
        const p = this.particles[i];
        p.age += dt;
        if (p.age >= p.life) {
          this.particles.splice(i, 1);
          continue;
        }
        if (p.kind === 'ring') {
          p.r = UOL.lerp(p.r, p.maxR, Math.min(1, dt * 14));
        } else {
          if (p.gravity) p.vy += p.gravity * dt;
          p.x += p.vx * dt;
          p.y += p.vy * dt;
          if (p.rot !== undefined) p.rot += p.spin * dt;
          if (p.kind === 'puff') p.r += dt * 14;
        }
      }

      // Floating score callouts
      for (let i = this.callouts.length - 1; i >= 0; i--) {
        const c = this.callouts[i];
        c.age += dt;
        c.y += c.vy * dt;
        c.vy *= Math.exp(-2.8 * dt);
        if (c.age >= c.life) {
          this.callouts.splice(i, 1);
        }
      }
    }
  }

  UOL.LavaOcean = LavaOcean;
  UOL.Balloon = Balloon;
  UOL.House = House;
  UOL.FurnitureDrop = FurnitureDrop;
  UOL.MagmaBlob = MagmaBlob;
  UOL.LavaGeyser = LavaGeyser;
  UOL.EmberHawk = EmberHawk;
  UOL.VolcanicMeteor = VolcanicMeteor;
  UOL.Updraft = Updraft;
  UOL.Pickup = Pickup;
  UOL.ParticleSystem = ParticleSystem;
})();
