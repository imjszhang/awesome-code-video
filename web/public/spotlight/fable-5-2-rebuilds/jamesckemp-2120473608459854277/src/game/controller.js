// ESCAPE 2: THE MERIDIAN SANCTUM — First-Person Camera, Movement, Collision & Hybrid Input
(function (global) {
  'use strict';

  class PlayerController {
    constructor(canvas, renderer, sound, state) {
      this.canvas = canvas;
      this.renderer = renderer;
      this.sound = sound;
      this.state = state;

      this.pos = [0, 1.62, 2.8];
      this.yaw = 0;
      this.pitch = 0;
      this.fov = 66;
      this.eyeHeight = 1.62;
      this.crouching = false;
      this.vel = [0, 0, 0];
      this.bobPhase = 0;
      this.stepAccum = 0;

      this.keys = {};
      this.pointerLocked = false;
      this.dragging = false;
      this.dragMoved = false;
      this.lastMouseX = 0;
      this.lastMouseY = 0;
      this.enabled = false; // Disabled while menus/puzzles open

      this.hovered = null;
      this.colliders = [];
      this.roomBounds = { minX: -4.2, maxX: 4.2, minZ: -4.2, maxZ: 4.2 };

      this.onInteract = null;
      this.onHoverChange = null;
      this.onToggleFlashlight = null;
      this.onToggleUV = null;

      this._bindEvents();
    }

    spawn(spawnCfg) {
      this.pos = [...spawnCfg.pos];
      this.yaw = spawnCfg.yaw || 0;
      this.pitch = spawnCfg.pitch || 0;
      this.crouching = false;
      this.eyeHeight = 1.62;
      this.vel = [0, 0, 0];
      this.colliders = spawnCfg.colliders || [];
      this.roomBounds = spawnCfg.roomBounds || { minX: -4.2, maxX: 4.2, minZ: -4.2, maxZ: 4.2 };
    }

    setEnabled(flag) {
      this.enabled = flag;
      if (!flag) {
        this.keys = {};
        this.dragging = false;
        if (document.pointerLockElement === this.canvas) {
          try { document.exitPointerLock(); } catch (_) {}
        }
      }
    }

    _bindEvents() {
      window.addEventListener('keydown', (e) => {
        if (!this.enabled) return;
        const k = e.code;
        this.keys[k] = true;

        if (k === 'KeyF') {
          this.state.flashlightOn = !this.state.flashlightOn;
          if (this.state.flashlightOn) this.state.uvMode = false;
          this.sound.playClick(1.15);
          if (this.onToggleFlashlight) this.onToggleFlashlight();
        } else if (k === 'KeyU') {
          if (this.state.hasUV) {
            this.state.uvMode = !this.state.uvMode;
            if (this.state.uvMode) this.state.flashlightOn = true;
            this.sound.playClick(1.55);
            if (this.onToggleUV) this.onToggleUV();
          } else {
            this.sound.playError();
            if (this.onToggleUV) this.onToggleUV('missing');
          }
        } else if (k === 'KeyC' || k === 'ShiftLeft' || k === 'ShiftRight') {
          if (k === 'KeyC') this.crouching = !this.crouching;
        } else if (k === 'Space' || k === 'Enter') {
          if (this.hovered && this.onInteract) {
            e.preventDefault();
            this.onInteract(this.hovered.obj);
          }
        }
      });

      window.addEventListener('keyup', (e) => {
        this.keys[e.code] = false;
      });

      document.addEventListener('pointerlockchange', () => {
        this.pointerLocked = (document.pointerLockElement === this.canvas);
        document.body.classList.toggle('pointer-locked', this.pointerLocked);
      });

      this.canvas.addEventListener('mousedown', (e) => {
        if (!this.enabled || e.button !== 0) return;
        this.sound.init();
        if (this.pointerLocked) {
          if (this.hovered && this.onInteract) {
            this.onInteract(this.hovered.obj);
          }
          return;
        }
        this.dragging = true;
        this.dragMoved = false;
        this.lastMouseX = e.clientX;
        this.lastMouseY = e.clientY;
      });

      window.addEventListener('mousemove', (e) => {
        if (!this.enabled) return;
        const sens = 0.0023 * (this.state.settings.sensitivity || 1.0);
        const ySign = this.state.settings.invertY ? -1 : 1;

        if (this.pointerLocked) {
          this.yaw -= e.movementX * sens;
          this.pitch = Math3D.clamp(this.pitch - e.movementY * sens * ySign, -1.32, 1.32);
        } else if (this.dragging) {
          const dx = e.clientX - this.lastMouseX;
          const dy = e.clientY - this.lastMouseY;
          if (Math.hypot(dx, dy) > 4) this.dragMoved = true;
          this.yaw -= dx * sens * 1.45;
          this.pitch = Math3D.clamp(this.pitch - dy * sens * 1.45 * ySign, -1.32, 1.32);
          this.lastMouseX = e.clientX;
          this.lastMouseY = e.clientY;
        }
      });

      window.addEventListener('mouseup', (e) => {
        if (!this.enabled || e.button !== 0) return;
        if (this.dragging) {
          const wasClick = !this.dragMoved;
          this.dragging = false;
          if (wasClick) {
            if (this.hovered && this.onInteract) {
              this.onInteract(this.hovered.obj);
            } else {
              // Clicking empty space gracefully requests Pointer Lock for full FPS immersion
              try {
                if (this.canvas.requestPointerLock) {
                  this.canvas.requestPointerLock();
                }
              } catch (_) {}
            }
          }
        }
      });
    }

    update(dt) {
      if (!this.enabled) return;

      // Keyboard yaw turn (Q / E)
      const turnSpeed = 1.9;
      if (this.keys['KeyQ']) this.yaw += turnSpeed * dt;
      if (this.keys['KeyE']) this.yaw -= turnSpeed * dt;

      // Hold Shift also crouches while held
      const wantCrouch = this.crouching || this.keys['ShiftLeft'] || this.keys['ShiftRight'];
      const targetEye = wantCrouch ? 0.94 : 1.62;
      this.eyeHeight = Math3D.damp(this.eyeHeight, targetEye, 11.0, dt);

      // Movement on XZ plane
      let moveF = 0, moveR = 0;
      if (this.keys['KeyW'] || this.keys['ArrowUp']) moveF += 1;
      if (this.keys['KeyS'] || this.keys['ArrowDown']) moveF -= 1;
      if (this.keys['KeyD'] || this.keys['ArrowRight']) moveR += 1;
      if (this.keys['KeyA'] || this.keys['ArrowLeft']) moveR -= 1;

      const sinY = Math.sin(this.yaw), cosY = Math.cos(this.yaw);
      let dx = -sinY * moveF + cosY * moveR;
      let dz = -cosY * moveF - sinY * moveR;
      const len = Math.hypot(dx, dz);
      const speed = wantCrouch ? 1.55 : 2.75;
      if (len > 0.01) {
        dx = (dx / len) * speed;
        dz = (dz / len) * speed;
      }

      this.vel[0] = Math3D.damp(this.vel[0], dx, 14.0, dt);
      this.vel[2] = Math3D.damp(this.vel[2], dz, 14.0, dt);

      let nx = this.pos[0] + this.vel[0] * dt;
      let nz = this.pos[2] + this.vel[2] * dt;

      // Room boundary clamp + obstacle collisions
      const r = 0.36;
      const b = this.roomBounds;
      nx = Math3D.clamp(nx, b.minX + r, b.maxX - r);
      nz = Math3D.clamp(nz, b.minZ + r, b.maxZ - r);
      for (const box of this.colliders) {
        if (box.disabled) continue;
        [nx, nz] = Math3D.resolveCircleAABB(nx, nz, r, box);
      }

      const movedDist = Math.hypot(nx - this.pos[0], nz - this.pos[2]);
      this.pos[0] = nx;
      this.pos[2] = nz;

      // Subtle natural walking head-bob & material-aware footsteps
      if (movedDist > 0.002) {
        this.bobPhase += movedDist * 3.8;
        this.stepAccum += movedDist;
        if (this.stepAccum > 1.38) {
          this.stepAccum = 0;
          this.sound.playFootstep(this.state.level);
        }
      } else {
        this.bobPhase = Math3D.damp(this.bobPhase, 0, 6, dt);
      }
      const bobY = Math.sin(this.bobPhase * 2.0) * 0.024 * Math.min(1, movedDist * 30);
      this.pos[1] = this.eyeHeight + bobY;

      // Center-screen interactable raycast
      const fwd = Math3D.cameraForward(this.yaw, this.pitch);
      const hit = this.renderer.raycastInteractables(this.pos, fwd, 4.6);
      const prevId = this.hovered ? this.hovered.obj.interactId : null;
      const nextId = hit ? hit.obj.interactId : null;
      this.hovered = hit;
      this.state.hoveredInteractId = nextId;
      if (prevId !== nextId && this.onHoverChange) {
        this.onHoverChange(hit ? hit.obj : null);
      }
    }

    getCamera() {
      return {
        pos: this.pos,
        yaw: this.yaw,
        pitch: this.pitch,
        fov: this.state.settings.fov || 66,
      };
    }
  }

  global.PlayerController = PlayerController;
})(typeof window !== 'undefined' ? window : globalThis);
