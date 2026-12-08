(function () {
  "use strict";

  const root = (window.JellyOrange = window.JellyOrange || {});

  /**
   * Multi-mode viscoelastic soft-body jelly physics engine.
   * Couples:
   * - Vertical drop/bounce with plate impact
   * - Volume-preserving squash & stretch
   * - Crescent rocking roll on curved rind
   * - Primary shear wobble (X, Z)
   * - Secondary higher-harmonic bend wave (X, Z)
   * - Torsional twist wobble
   * - Up to 3 localized surface poke dimples with radial ripples
   * - Interactive elastic grab-and-stretch
   */
  class JellyPhysics {
    constructor() {
      this.shape = "crescent"; // "crescent" | "round"
      this.softness = 0.58; // 0 = firm, 1 = extra wobbly

      // Rigid vertical drop state
      this.dropY = 0.0;
      this.velY = 0.0;

      // Elastic modal coordinates & velocities
      this.squash = 0.0;
      this.vSquash = 0.0;

      this.shearX = 0.0;
      this.vShearX = 0.0;
      this.shearZ = 0.0;
      this.vShearZ = 0.0;

      this.bendX = 0.0;
      this.vBendX = 0.0;
      this.bendZ = 0.0;
      this.vBendZ = 0.0;

      this.twist = 0.0;
      this.vTwist = 0.0;

      this.rock = 0.0;
      this.vRock = 0.0;

      // Active drag spring target in slice local-ish offsets
      this.dragging = false;
      this.dragTargetX = 0.0;
      this.dragTargetY = 0.0;
      this.dragTargetZ = 0.0;
      this.dragAnchor = [0, 0.5, 0];

      // Localized poke ripples (3 slots)
      this.ripples = [
        { x: 0, y: 0.5, z: 0, amp: 0, phase: 0, freq: 24, decay: 3.4 },
        { x: 0, y: 0.5, z: 0, amp: 0, phase: 0, freq: 26, decay: 3.6 },
        { x: 0, y: 0.5, z: 0, amp: 0, phase: 0, freq: 22, decay: 3.2 }
      ];
      this.rippleCursor = 0;

      // Plate shake visual offset
      this.plateOffsetX = 0.0;
      this.vPlateX = 0.0;

      // Impact callback for audio
      this.onImpact = null;
    }

    setShape(shape) {
      if (this.shape === shape) return;
      this.shape = shape;
      this.triggerDrop(0.45);
    }

    setSoftness(val01) {
      this.softness = Math.max(0.0, Math.min(1.0, val01));
    }

    /**
     * Tuned stiffness & damping from softness slider.
     * Real chilled gelatin oscillates noticeably for ~1.5-2.5 seconds with lively harmonics!
     */
    getParams() {
      const s = this.softness;
      // Softer jelly => slightly lower frequency, lower damping, larger deflection amplitude
      const kScale = 1.38 - s * 0.64; // 1.38 (firm) .. 0.74 (super jiggly)
      const dScale = 1.32 - s * 0.62; // 1.32 (damped) .. 0.70 (long wobble)
      const gain = 0.74 + s * 0.56;
      return { kScale, dScale, gain };
    }

    /**
     * Gentle opening drop or explicit Drop button.
     */
    triggerDrop(height = 0.78) {
      this.dropY = height;
      this.velY = -0.35;
      this.squash = 0.08;
      this.vSquash = 0.5;
      this.rock += (Math.random() - 0.5) * 0.14;
      this.vRock += (Math.random() - 0.5) * 0.9;
      this.vShearX += (Math.random() - 0.5) * 1.1;
      this.vShearZ += (Math.random() - 0.5) * 1.1;
      this.vTwist += (Math.random() - 0.5) * 0.9;
    }

    /**
     * Playful horizontal shake of the ceramic plate.
     */
    triggerShake() {
      const dir = Math.random() < 0.5 ? -1 : 1;
      const { gain } = this.getParams();
      this.vPlateX += dir * 3.4;
      this.vShearX -= dir * 4.4 * gain;
      this.vBendX += dir * 3.1 * gain;
      this.vRock -= dir * 2.5 * gain;
      this.vShearZ += (Math.random() - 0.5) * 2.0 * gain;
      this.vTwist += dir * 1.6 * gain;
      this.vSquash -= 0.7 * gain;
      this.addRipple(dir * 0.3, 0.55, 0.12, 0.095 * gain);
    }

    /**
     * Inject a directional poke at a 3D hit point on the jelly.
     */
    pokeAt(hitPos, dir, strength = 1.0) {
      const { gain } = this.getParams();
      const s = strength * gain;

      // Height factor (upper part bends more dramatically!)
      const maxH = this.shape === "crescent" ? 1.08 : 0.42;
      const hFactor = Math.max(0.25, Math.min(1.25, hitPos[1] / maxH));

      this.vShearX += dir[0] * 3.8 * s * hFactor;
      this.vShearZ += dir[2] * 4.2 * s * hFactor;

      // Counter-phase second harmonic creates travelling wave look
      this.vBendX -= dir[0] * 2.4 * s;
      this.vBendZ -= dir[2] * 2.8 * s;

      // Downward or lateral push squashes the jelly
      const downPush = Math.min(0.2, dir[1]);
      this.vSquash += (downPush * 3.2 - 1.35 * strength) * gain;

      // Off-center torque => twist & crescent rock
      const torqueY = hitPos[0] * dir[2] - hitPos[2] * dir[0];
      this.vTwist += torqueY * 3.4 * s;

      if (this.shape === "crescent") {
        this.vRock += (dir[0] * 1.9 - hitPos[0] * 1.25) * s;
      }

      this.addRipple(hitPos[0], hitPos[1], hitPos[2], 0.115 * Math.min(1.3, s));
    }

    addRipple(x, y, z, amp) {
      const slot = this.ripples[this.rippleCursor];
      this.rippleCursor = (this.rippleCursor + 1) % this.ripples.length;
      const { kScale, dScale } = this.getParams();
      slot.x = x;
      slot.y = y;
      slot.z = z;
      slot.amp = Math.min(0.18, amp);
      slot.phase = 0.0;
      slot.freq = (21.0 + Math.random() * 5.0) * Math.sqrt(kScale);
      slot.decay = 2.9 * dScale;
    }

    beginDrag(hitPos) {
      this.dragging = true;
      this.dragAnchor = [hitPos[0], hitPos[1], hitPos[2]];
      this.dragTargetX = 0;
      this.dragTargetY = 0;
      this.dragTargetZ = 0;
      this.addRipple(hitPos[0], hitPos[1], hitPos[2], 0.065);
    }

    updateDrag(dx, dy, dz) {
      if (!this.dragging) return;
      // Soft clamping so jelly stretches realistically without tearing
      this.dragTargetX = Math.tanh(dx * 1.25) * 0.42;
      this.dragTargetY = Math.tanh(dy * 1.25) * 0.28;
      this.dragTargetZ = Math.tanh(dz * 1.25) * 0.42;
    }

    endDrag() {
      if (!this.dragging) return 0;
      this.dragging = false;
      const stretchMag = Math.hypot(this.dragTargetX, this.dragTargetY, this.dragTargetZ);
      const { gain } = this.getParams();

      // Convert release energy into lively counter-harmonics
      this.vBendX -= this.dragTargetX * 7.5 * gain;
      this.vBendZ -= this.dragTargetZ * 7.5 * gain;
      this.vSquash -= this.dragTargetY * 4.5 * gain;
      this.addRipple(
        this.dragAnchor[0],
        this.dragAnchor[1],
        this.dragAnchor[2],
        Math.min(0.16, 0.05 + stretchMag * 0.28)
      );

      this.dragTargetX = 0;
      this.dragTargetY = 0;
      this.dragTargetZ = 0;
      return stretchMag;
    }

    step(dt) {
      const clampedDt = Math.min(dt, 0.04);
      const substeps = 4;
      const h = clampedDt / substeps;
      for (let i = 0; i < substeps; i++) {
        this._substep(h);
      }
    }

    _substep(dt) {
      const { kScale, dScale, gain } = this.getParams();

      // 1. Vertical drop gravity & plate impact
      if (this.dropY > 0.0 || this.velY > 0.0) {
        const gravity = 15.5;
        this.velY -= gravity * dt;
        this.dropY += this.velY * dt;

        // Airborne gentle stretch
        this.vSquash += (0.06 - this.squash) * 20.0 * dt;

        if (this.dropY <= 0.0) {
          const impactSpeed = Math.abs(this.velY);
          this.dropY = 0.0;
          // Small elastic hop only on strong drops
          if (impactSpeed > 1.85) {
            this.velY = impactSpeed * 0.22;
          } else {
            this.velY = 0.0;
          }

          // Convert impact kinetic energy into juicy gelatin squash + shear + ripple!
          const impact = Math.min(2.0, impactSpeed * 0.42);
          this.vSquash -= impact * 4.6 * gain;
          this.vShearX += (Math.random() - 0.5) * impact * 2.4 * gain;
          this.vShearZ += (Math.random() - 0.5) * impact * 2.4 * gain;
          this.vBendX += (Math.random() - 0.5) * impact * 2.2 * gain;
          this.vBendZ += (Math.random() - 0.5) * impact * 2.2 * gain;
          if (this.shape === "crescent") {
            this.vRock += (Math.random() - 0.5) * impact * 2.0 * gain;
          }
          this.addRipple(0.0, 0.22, 0.0, Math.min(0.14, impact * 0.075));

          if (this.onImpact && impactSpeed > 0.6) {
            this.onImpact(Math.min(1.2, impactSpeed * 0.26));
          }
        }
      }

      // 2. Plate spring recovery (when shaken)
      {
        const aPlate = -180.0 * this.plateOffsetX - 16.0 * this.vPlateX;
        this.vPlateX += aPlate * dt;
        this.plateOffsetX += this.vPlateX * dt;
        // Inertial coupling: plate acceleration pushes the jelly base!
        this.vShearX -= aPlate * 0.022 * dt;
      }

      // 3. Elastic drag forces
      let pullX = 0;
      let pullY = 0;
      let pullZ = 0;
      let pullTwist = 0;
      let pullRock = 0;
      if (this.dragging) {
        const pullK = 145.0;
        pullX = (this.dragTargetX - this.shearX) * pullK;
        pullZ = (this.dragTargetZ - this.shearZ) * pullK;
        pullY = (this.dragTargetY * 0.85 - this.squash) * pullK;
        pullTwist = ((this.dragAnchor[0] * this.dragTargetZ - this.dragAnchor[2] * this.dragTargetX) * 1.15 - this.twist) * 110.0;
        if (this.shape === "crescent") {
          pullRock = (this.dragTargetX * 0.52 - this.rock) * 85.0;
        }
      }

      // 4. Volume-preserving squash & stretch
      {
        const kSq = 185.0 * kScale;
        const dSq = 4.6 * dScale;
        const aSq = -kSq * this.squash - dSq * this.vSquash + pullY;
        this.vSquash += aSq * dt;
        this.squash += this.vSquash * dt;
      }

      // 5. Primary shear wobble (X, Z) + coupling with secondary bend
      {
        const kSh = (this.shape === "crescent" ? 132.0 : 172.0) * kScale;
        const dSh = 3.5 * dScale;
        const kBd = 320.0 * kScale;
        const dBd = 5.4 * dScale;

        // Slight cross-coupling between shear and bend gives organic jelly ripples
        const aShX = -kSh * this.shearX - dSh * this.vShearX + 26.0 * this.bendX + pullX;
        const aShZ = -kSh * this.shearZ - dSh * this.vShearZ + 26.0 * this.bendZ + pullZ;

        const aBdX = -kBd * this.bendX - dBd * this.vBendX + 34.0 * this.shearX;
        const aBdZ = -kBd * this.bendZ - dBd * this.vBendZ + 34.0 * this.shearZ;

        this.vShearX += aShX * dt;
        this.shearX += this.vShearX * dt;
        this.vShearZ += aShZ * dt;
        this.shearZ += this.vShearZ * dt;

        this.vBendX += aBdX * dt;
        this.bendX += this.vBendX * dt;
        this.vBendZ += aBdZ * dt;
        this.bendZ += this.vBendZ * dt;
      }

      // 6. Twist wobble
      {
        const kTw = 165.0 * kScale;
        const dTw = 4.0 * dScale;
        const aTw = -kTw * this.twist - dTw * this.vTwist + pullTwist;
        this.vTwist += aTw * dt;
        this.twist += this.vTwist * dt;
      }

      // 7. Crescent rocking mode
      {
        const kRk = (this.shape === "crescent" ? 58.0 : 210.0) * kScale;
        const dRk = (this.shape === "crescent" ? 2.6 : 9.0) * dScale;
        const couple = this.shape === "crescent" ? 16.0 * this.shearX : 0.0;
        const aRk = -kRk * this.rock - dRk * this.vRock + couple + pullRock;
        this.vRock += aRk * dt;
        this.rock += this.vRock * dt;
      }

      // Soft clamps so extreme rapid clicks never invert geometry
      this.squash = Math.max(-0.34, Math.min(0.32, this.squash));
      this.shearX = Math.max(-0.46, Math.min(0.46, this.shearX));
      this.shearZ = Math.max(-0.46, Math.min(0.46, this.shearZ));
      this.bendX = Math.max(-0.34, Math.min(0.34, this.bendX));
      this.bendZ = Math.max(-0.34, Math.min(0.34, this.bendZ));
      this.twist = Math.max(-0.42, Math.min(0.42, this.twist));
      this.rock = Math.max(-0.36, Math.min(0.36, this.rock));

      // 8. Advance localized ripples
      for (let i = 0; i < this.ripples.length; i++) {
        const r = this.ripples[i];
        if (r.amp > 0.0005) {
          r.phase += r.freq * dt;
          r.amp *= Math.exp(-r.decay * dt);
        } else {
          r.amp = 0.0;
        }
      }
    }

    /**
     * Pack physics state into compact Float32Arrays for GPU uniforms.
     */
    getUniformData() {
      // uDeform0 = (shearX, shearZ, bendX, bendZ)
      // uDeform1 = (squash, twist, rock, dropY)
      // uRipplePos[3] = (x, y, z, currentSignedAmp)
      const rData = new Float32Array(12);
      for (let i = 0; i < 3; i++) {
        const r = this.ripples[i];
        rData[i * 4 + 0] = r.x;
        rData[i * 4 + 1] = r.y;
        rData[i * 4 + 2] = r.z;
        rData[i * 4 + 3] = r.amp * Math.cos(r.phase);
      }

      return {
        deform0: [this.shearX, this.shearZ, this.bendX, this.bendZ],
        deform1: [this.squash, this.twist, this.rock, this.dropY],
        plateX: this.plateOffsetX,
        ripples: rData
      };
    }

    getEnergy() {
      return (
        Math.abs(this.vSquash) +
        Math.abs(this.vShearX) +
        Math.abs(this.vShearZ) +
        Math.abs(this.vRock) +
        Math.abs(this.squash) * 2.0 +
        Math.abs(this.shearX) * 2.0 +
        Math.abs(this.shearZ) * 2.0
      );
    }
  }

  root.JellyPhysics = JellyPhysics;
})();
