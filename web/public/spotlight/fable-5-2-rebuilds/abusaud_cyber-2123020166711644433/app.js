(function () {
  "use strict";

  const root = (window.JellyOrange = window.JellyOrange || {});

  // ---------- Small 3D vector helpers for camera & ray picking ----------
  function vec3Sub(a, b) {
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  }
  function vec3Add(a, b) {
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  }
  function vec3Scale(a, s) {
    return [a[0] * s, a[1] * s, a[2] * s];
  }
  function vec3Dot(a, b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  }
  function vec3Cross(a, b) {
    return [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0]
    ];
  }
  function vec3Norm(a) {
    const l = Math.hypot(a[0], a[1], a[2]) || 1.0;
    return [a[0] / l, a[1] / l, a[2] / l];
  }

  // ---------- Main Interactive Application ----------
  class JellyOrangeApp {
    constructor() {
      this.canvas = document.getElementById("gl-canvas");
      this.fallbackCanvas = document.getElementById("fallback-canvas");
      this.audio = new root.JellyAudio();
      this.physics = new root.JellyPhysics();

      this.physics.onImpact = (intensity) => {
        if (this.hasUserGesture) {
          this.audio.playWobble(intensity, "drop");
        }
      };

      // State
      this.shape = "crescent"; // "crescent" | "round"
      this.finish = "fresh";   // "fresh" | "crystal" | "sugared"
      this.hasUserGesture = false;
      this.hintHidden = false;

      // Studio camera orbit parameters (smoothly damped)
      this.camYaw = 0.34;
      this.camPitch = 0.34;
      this.camDist = 3.95;
      this.targetYaw = this.camYaw;
      this.targetPitch = this.camPitch;
      this.targetDist = this.camDist;
      this.camTarget = [0.0, 0.50, 0.0];
      this.targetCamY = 0.50;
      this.fovDeg = 35.0;

      // Sun light azimuth (degrees) — warm backlit angle by default!
      this.sunAzimuthDeg = -38;
      this.sunElevationDeg = 36;

      // Pointer interaction state
      this.pointerMode = "none"; // "none" | "orbit" | "jelly"
      this.activePointerId = null;
      this.pointerStartX = 0;
      this.pointerStartY = 0;
      this.pointerLastX = 0;
      this.pointerLastY = 0;
      this.pointerMoved = 0;
      this.dragHitPoint = [0, 0.5, 0];
      this.dragPlaneNormal = [0, 0, 1];
      this.isHoveringJelly = false;

      // WebGL resources
      this.gl = null;
      this.program = null;
      this.uniforms = {};
      this.vao = null;
      this.useFallback = false;

      this.startTime = performance.now();
      this.lastFrameTime = this.startTime;
      this.rafId = 0;

      this.initUI();
      this.initRenderer();
      this.initPointerEvents();

      // Expose clean control hook for debugging & inspection
      window.jellyApp = this;

      // Playful gentle opening landing drop!
      this.physics.triggerDrop(0.46);
      this.loop(performance.now());
    }

    initRenderer() {
      const gl = this.canvas.getContext("webgl2", {
        alpha: false,
        antialias: false,
        depth: false,
        stencil: false,
        powerPreference: "high-performance",
        preserveDrawingBuffer: false
      });

      if (!gl) {
        this.enableFallback2D();
        return;
      }

      const vs = this.compileShader(gl, gl.VERTEX_SHADER, root.VERTEX_SHADER);
      const fs = this.compileShader(gl, gl.FRAGMENT_SHADER, root.FRAGMENT_SHADER);
      if (!vs || !fs) {
        this.enableFallback2D();
        return;
      }

      const prog = gl.createProgram();
      gl.attachShader(prog, vs);
      gl.attachShader(prog, fs);
      gl.linkProgram(prog);

      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
        console.error("WebGL2 program link error:", gl.getProgramInfoLog(prog));
        this.enableFallback2D();
        return;
      }

      this.gl = gl;
      this.program = prog;
      this.vao = gl.createVertexArray();

      const names = [
        "uResolution",
        "uTime",
        "uCamPos",
        "uCamTarget",
        "uFov",
        "uSunDir",
        "uDeform0",
        "uDeform1",
        "uPlateX",
        "uRipples",
        "uShape",
        "uFinish"
      ];
      for (const n of names) {
        this.uniforms[n] = gl.getUniformLocation(prog, n);
      }

      this.resize();
      window.addEventListener("resize", () => this.resize());
    }

    compileShader(gl, type, src) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        console.error(
          "WebGL2 shader compile error:",
          type === gl.VERTEX_SHADER ? "VERTEX" : "FRAGMENT",
          gl.getShaderInfoLog(sh)
        );
        gl.deleteShader(sh);
        return null;
      }
      return sh;
    }

    enableFallback2D() {
      this.useFallback = true;
      this.canvas.hidden = true;
      this.fallbackCanvas.hidden = false;
      this.ctx2d = this.fallbackCanvas.getContext("2d");
      this.resize();
      window.addEventListener("resize", () => this.resize());
    }

    resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      const w = Math.max(1, Math.floor(window.innerWidth * dpr));
      const h = Math.max(1, Math.floor(window.innerHeight * dpr));

      if (this.useFallback) {
        this.fallbackCanvas.width = w;
        this.fallbackCanvas.height = h;
      } else if (this.gl) {
        if (this.canvas.width !== w || this.canvas.height !== h) {
          this.canvas.width = w;
          this.canvas.height = h;
          this.gl.viewport(0, 0, w, h);
        }
      }
    }

    // ---------- Camera & 3D Ray Picking ----------
    getCameraBasis() {
      const target = [0.0, this.camTarget[1], 0.0];
      const cosP = Math.cos(this.camPitch);
      const pos = [
        target[0] + this.camDist * cosP * Math.sin(this.camYaw),
        target[1] + this.camDist * Math.sin(this.camPitch),
        target[2] + this.camDist * cosP * Math.cos(this.camYaw)
      ];
      const cw = vec3Norm(vec3Sub(target, pos));
      const cu = vec3Norm(vec3Cross(cw, [0, 1, 0]));
      const cv = vec3Cross(cu, cw);
      return { pos, target, cw, cu, cv };
    }

    screenToRay(clientX, clientY) {
      const rect = (this.useFallback ? this.fallbackCanvas : this.canvas).getBoundingClientRect();
      const nx = (clientX - rect.left - 0.5 * rect.width) / rect.height;
      const ny = (0.5 * rect.height - (clientY - rect.top)) / rect.height;
      const cam = this.getCameraBasis();
      const focal = 0.5 / Math.tan((this.fovDeg * Math.PI) / 360.0);
      const dir = vec3Norm(
        vec3Add(
          vec3Add(vec3Scale(cam.cu, nx), vec3Scale(cam.cv, ny)),
          vec3Scale(cam.cw, focal)
        )
      );
      return { origin: cam.pos, dir, cam };
    }

    /**
     * Approximate ray hit test against the jelly slice bounding ellipsoid in world space.
     */
    pickJelly(clientX, clientY) {
      const ray = this.screenToRay(clientX, clientY);
      const center =
        this.shape === "crescent"
          ? [this.physics.plateOffsetX, 0.54 + this.physics.dropY, 0.0]
          : [this.physics.plateOffsetX, 0.21 + this.physics.dropY, 0.0];

      const radii =
        this.shape === "crescent"
          ? [1.14, 0.62, 0.38]
          : [1.14, 0.28, 1.14];

      // Transform ray into unit sphere space of ellipsoid
      const ro = [
        (ray.origin[0] - center[0]) / radii[0],
        (ray.origin[1] - center[1]) / radii[1],
        (ray.origin[2] - center[2]) / radii[2]
      ];
      const rd = [
        ray.dir[0] / radii[0],
        ray.dir[1] / radii[1],
        ray.dir[2] / radii[2]
      ];

      const a = vec3Dot(rd, rd);
      const b = vec3Dot(ro, rd);
      const c = vec3Dot(ro, ro) - 1.0;
      const disc = b * b - a * c;
      if (disc < 0.0) return null;

      const t = (-b - Math.sqrt(disc)) / a;
      if (t <= 0.0) return null;

      const hit = vec3Add(ray.origin, vec3Scale(ray.dir, t));
      return { hit, ray };
    }

    intersectPlane(rayOrigin, rayDir, planePoint, planeNormal) {
      const denom = vec3Dot(rayDir, planeNormal);
      if (Math.abs(denom) < 1e-4) return null;
      const t = vec3Dot(vec3Sub(planePoint, rayOrigin), planeNormal) / denom;
      if (t <= 0.0) return null;
      return vec3Add(rayOrigin, vec3Scale(rayDir, t));
    }

    markInteracted() {
      this.hasUserGesture = true;
      if (!this.hintHidden) {
        this.hintHidden = true;
        const hint = document.getElementById("hint-pill");
        if (hint) hint.classList.add("faded");
      }
    }

    initPointerEvents() {
      const el = this.useFallback ? this.fallbackCanvas : this.canvas;

      el.addEventListener("pointerdown", (e) => {
        if (this.activePointerId !== null) return;
        this.markInteracted();
        this.activePointerId = e.pointerId;
        el.setPointerCapture(e.pointerId);

        this.pointerStartX = e.clientX;
        this.pointerStartY = e.clientY;
        this.pointerLastX = e.clientX;
        this.pointerLastY = e.clientY;
        this.pointerMoved = 0;

        // Right click always orbits; primary click checks jelly hit first
        const pick = e.button === 2 ? null : this.pickJelly(e.clientX, e.clientY);
        if (pick) {
          this.pointerMode = "jelly";
          this.dragHitPoint = pick.hit;
          this.dragPlaneNormal = vec3Scale(pick.ray.cam.cw, -1);
          this.physics.beginDrag(pick.hit);
          el.classList.add("dragging");
        } else {
          this.pointerMode = "orbit";
          el.classList.add("dragging");
        }
      });

      el.addEventListener("pointermove", (e) => {
        if (this.activePointerId === null) {
          // Hover cursor feedback
          const over = this.pickJelly(e.clientX, e.clientY) !== null;
          if (over !== this.isHoveringJelly) {
            this.isHoveringJelly = over;
            el.classList.toggle("hover-jelly", over);
          }
          return;
        }

        if (e.pointerId !== this.activePointerId) return;

        const dx = e.clientX - this.pointerLastX;
        const dy = e.clientY - this.pointerLastY;
        this.pointerLastX = e.clientX;
        this.pointerLastY = e.clientY;
        this.pointerMoved += Math.hypot(dx, dy);

        if (this.pointerMode === "orbit") {
          this.targetYaw -= dx * 0.0075;
          this.targetPitch = Math.max(0.11, Math.min(1.22, this.targetPitch + dy * 0.0065));
        } else if (this.pointerMode === "jelly") {
          const ray = this.screenToRay(e.clientX, e.clientY);
          const worldPt = this.intersectPlane(
            ray.origin,
            ray.dir,
            this.dragHitPoint,
            this.dragPlaneNormal
          );
          if (worldPt) {
            const delta = vec3Sub(worldPt, this.dragHitPoint);
            this.physics.updateDrag(delta[0] * 0.9, delta[1] * 0.9, delta[2] * 0.9);
          }
        }
      });

      const endPointer = (e) => {
        if (e.pointerId !== this.activePointerId) return;
        this.activePointerId = null;
        el.classList.remove("dragging");

        if (this.pointerMode === "jelly") {
          if (this.pointerMoved < 9) {
            // Crisp tap/click poke impulse!
            this.physics.endDrag();
            const ray = this.screenToRay(e.clientX, e.clientY);
            const pushDir = vec3Norm([
              ray.dir[0] * 0.95 + (Math.random() - 0.5) * 0.2,
              -0.38,
              ray.dir[2] * 0.95 + (Math.random() - 0.5) * 0.2
            ]);
            this.physics.pokeAt(this.dragHitPoint, pushDir, 1.08);
            this.audio.playWobble(0.85, "poke");
          } else {
            const stretch = this.physics.endDrag();
            this.audio.playWobble(Math.min(1.2, 0.35 + stretch * 2.2), "release");
          }
        }
        this.pointerMode = "none";
      };

      el.addEventListener("pointerup", endPointer);
      el.addEventListener("pointercancel", endPointer);

      // Smooth macro zoom with wheel
      el.addEventListener(
        "wheel",
        (e) => {
          e.preventDefault();
          this.targetDist = Math.max(2.35, Math.min(6.2, this.targetDist + e.deltaY * 0.0024));
        },
        { passive: false }
      );

      el.addEventListener("contextmenu", (e) => e.preventDefault());
    }

    // ---------- UI Controls ----------
    setShape(newShape) {
      if (this.shape === newShape) return;
      this.shape = newShape;
      this.physics.setShape(newShape);

      // Smoothly adjust framing angle so each cut looks its sculptural best!
      if (newShape === "round") {
        this.targetPitch = 0.72;
        this.targetCamY = 0.22;
        this.targetDist = 3.85;
      } else {
        this.targetPitch = 0.34;
        this.targetCamY = 0.50;
        this.targetDist = 3.95;
      }

      document.querySelectorAll("[data-shape]").forEach((btn) => {
        const active = btn.dataset.shape === newShape;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-pressed", String(active));
      });

      const quickLabel = document.getElementById("shape-quick-text");
      if (quickLabel) {
        quickLabel.textContent = newShape === "crescent" ? "شريحة دائرية" : "شريحة هلالية";
      }
    }

    setFinish(newFinish) {
      this.finish = newFinish;
      document.querySelectorAll("[data-finish]").forEach((btn) => {
        const active = btn.dataset.finish === newFinish;
        btn.classList.toggle("active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
    }

    initUI() {
      const btnSound = document.getElementById("btn-sound");
      const btnPanel = document.getElementById("btn-panel");
      const drawer = document.getElementById("tune-drawer");
      const btnPoke = document.getElementById("btn-poke");
      const btnDrop = document.getElementById("btn-drop");
      const btnShake = document.getElementById("btn-shake");
      const btnShapeQuick = document.getElementById("btn-shape-quick");
      const sliderSoft = document.getElementById("slider-softness");
      const labelSoft = document.getElementById("label-softness");
      const sliderLight = document.getElementById("slider-light");
      const labelLight = document.getElementById("label-light");

      btnSound.addEventListener("click", () => {
        this.markInteracted();
        const next = btnSound.getAttribute("aria-pressed") !== "true";
        btnSound.setAttribute("aria-pressed", String(next));
        this.audio.setEnabled(next);
        if (next) this.audio.playWobble(0.45, "poke");
      });

      btnPanel.addEventListener("click", () => {
        const open = drawer.hidden;
        drawer.hidden = !open;
        btnPanel.setAttribute("aria-expanded", String(open));
      });

      document.querySelectorAll("[data-shape]").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.markInteracted();
          this.setShape(btn.dataset.shape);
          this.audio.playWobble(0.65, "drop");
        });
      });

      document.querySelectorAll("[data-finish]").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.markInteracted();
          this.setFinish(btn.dataset.finish);
          // Subtle delighted wiggle on material swap
          this.physics.pokeAt([0.1, 0.7, 0.1], [0.25, -0.3, -0.45], 0.55);
          this.audio.playWobble(0.45, "poke");
        });
      });

      btnPoke.addEventListener("click", () => {
        this.markInteracted();
        const side = Math.random() < 0.5 ? -1 : 1;
        const hit =
          this.shape === "crescent"
            ? [side * (0.2 + Math.random() * 0.45), 0.72 + Math.random() * 0.25, 0.16]
            : [side * (0.2 + Math.random() * 0.45), 0.34, (Math.random() - 0.5) * 0.4];
        const dir = vec3Norm([-side * 0.55, -0.42, -0.75 + (Math.random() - 0.5) * 0.4]);
        this.physics.pokeAt(hit, dir, 1.12);
        this.audio.playWobble(0.9, "poke");
      });

      btnDrop.addEventListener("click", () => {
        this.markInteracted();
        this.physics.triggerDrop(0.86);
      });

      btnShake.addEventListener("click", () => {
        this.markInteracted();
        this.physics.triggerShake();
        this.audio.playWobble(0.82, "shake");
      });

      btnShapeQuick.addEventListener("click", () => {
        this.markInteracted();
        this.setShape(this.shape === "crescent" ? "round" : "crescent");
        this.audio.playWobble(0.65, "drop");
      });

      sliderSoft.addEventListener("input", () => {
        const v = Number(sliderSoft.value);
        this.physics.setSoftness(v / 100);
        if (v < 30) labelSoft.textContent = "متماسكة";
        else if (v < 72) labelSoft.textContent = "متوسطة";
        else labelSoft.textContent = "طرية جداً";
      });

      sliderLight.addEventListener("input", () => {
        const deg = Number(sliderLight.value);
        this.sunAzimuthDeg = deg;
        if (Math.abs(deg) < 55) labelLight.textContent = "خلفي دافئ";
        else if (deg > 0) labelLight.textContent = "جانبي أيمن";
        else labelLight.textContent = "جانبي أيسر";
      });

      // Keyboard shortcut: Space pokes the jelly!
      window.addEventListener("keydown", (e) => {
        if (e.code === "Space" && e.target === document.body) {
          e.preventDefault();
          btnPoke.click();
        }
      });
    }

    // ---------- Rendering Loop ----------
    loop(now) {
      const dt = Math.min((now - this.lastFrameTime) * 0.001, 0.05);
      this.lastFrameTime = now;

      // Smooth damped camera orbit & zoom
      const camLerp = 1.0 - Math.exp(-dt * 9.5);
      this.camYaw += (this.targetYaw - this.camYaw) * camLerp;
      this.camPitch += (this.targetPitch - this.camPitch) * camLerp;
      this.camDist += (this.targetDist - this.camDist) * camLerp;
      this.camTarget[1] += (this.targetCamY - this.camTarget[1]) * camLerp;

      // Step soft-body jelly physics
      this.physics.step(dt);

      if (this.useFallback) {
        this.renderFallback2D();
      } else {
        this.renderWebGL2((now - this.startTime) * 0.001);
      }

      this.rafId = requestAnimationFrame((t) => this.loop(t));
    }

    renderWebGL2(timeSec) {
      const gl = this.gl;
      if (!gl || !this.program) return;

      const cam = this.getCameraBasis();
      const phys = this.physics.getUniformData();

      // Sun direction vector: azimuth 0 is directly behind slice (-Z) for rich backlit translucency
      const az = (this.sunAzimuthDeg * Math.PI) / 180.0;
      const el = (this.sunElevationDeg * Math.PI) / 180.0;
      const sunDir = vec3Norm([
        Math.cos(el) * Math.sin(az),
        Math.sin(el),
        -Math.cos(el) * Math.cos(az)
      ]);

      const shapeInt = this.shape === "crescent" ? 0 : 1;
      const finishInt = this.finish === "fresh" ? 0 : this.finish === "crystal" ? 1 : 2;

      gl.useProgram(this.program);
      gl.bindVertexArray(this.vao);

      gl.uniform2f(this.uniforms.uResolution, this.canvas.width, this.canvas.height);
      gl.uniform1f(this.uniforms.uTime, timeSec);
      gl.uniform3f(this.uniforms.uCamPos, cam.pos[0], cam.pos[1], cam.pos[2]);
      gl.uniform3f(this.uniforms.uCamTarget, cam.target[0], cam.target[1], cam.target[2]);
      gl.uniform1f(this.uniforms.uFov, this.fovDeg);
      gl.uniform3f(this.uniforms.uSunDir, sunDir[0], sunDir[1], sunDir[2]);

      gl.uniform4f(
        this.uniforms.uDeform0,
        phys.deform0[0],
        phys.deform0[1],
        phys.deform0[2],
        phys.deform0[3]
      );
      gl.uniform4f(
        this.uniforms.uDeform1,
        phys.deform1[0],
        phys.deform1[1],
        phys.deform1[2],
        phys.deform1[3]
      );
      gl.uniform1f(this.uniforms.uPlateX, phys.plateX);
      gl.uniform4fv(this.uniforms.uRipples, phys.ripples);
      gl.uniform1i(this.uniforms.uShape, shapeInt);
      gl.uniform1i(this.uniforms.uFinish, finishInt);

      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }

    /**
     * Graceful Canvas 2D stylized translucent fallback if WebGL2 is unavailable.
     */
    renderFallback2D() {
      const ctx = this.ctx2d;
      const w = this.fallbackCanvas.width;
      const h = this.fallbackCanvas.height;
      const cx = w * 0.5;
      const cy = h * 0.56;
      const r = Math.min(w, h) * 0.26;
      const p = this.physics;

      // Studio backdrop
      const bg = ctx.createRadialGradient(cx, cy * 0.8, r * 0.1, cx, cy, Math.max(w, h) * 0.75);
      bg.addColorStop(0, "#fdf8f0");
      bg.addColorStop(1, "#ecdcc6");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);

      // Porcelain plate
      ctx.save();
      ctx.translate(cx + p.plateOffsetX * r * 0.45, cy + r * 0.42);
      ctx.scale(1, 0.36);
      ctx.beginPath();
      ctx.arc(0, 0, r * 1.55, 0, Math.PI * 2);
      ctx.fillStyle = "#f9f5ee";
      ctx.shadowColor = "rgba(92,52,20,0.16)";
      ctx.shadowBlur = r * 0.25;
      ctx.shadowOffsetY = r * 0.14;
      ctx.fill();

      // Glowing orange caustic puddle
      const caust = ctx.createRadialGradient(r * 0.12, r * 0.15, r * 0.05, r * 0.12, r * 0.15, r * 0.95);
      caust.addColorStop(0, "rgba(255, 138, 22, 0.46)");
      caust.addColorStop(0.6, "rgba(255, 178, 56, 0.20)");
      caust.addColorStop(1, "rgba(255, 178, 56, 0)");
      ctx.fillStyle = caust;
      ctx.shadowColor = "transparent";
      ctx.beginPath();
      ctx.arc(r * 0.12, r * 0.15, r * 0.95, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Deformed translucent jelly slice
      const sy = Math.exp(p.squash);
      const sx = Math.exp(-0.5 * p.squash);
      ctx.save();
      ctx.translate(cx + p.plateOffsetX * r * 0.45, cy + r * 0.36 - p.dropY * r * 0.6);
      ctx.transform(sx, 0, p.shearX * 0.45, sy, 0, 0);
      ctx.rotate(p.rock * 0.65);

      const startAng = this.shape === "crescent" ? 0 : 0;
      const endAng = this.shape === "crescent" ? Math.PI : Math.PI * 2;
      const yOff = this.shape === "crescent" ? -r : -r * 0.55;

      // Outer orange peel
      ctx.beginPath();
      ctx.arc(0, yOff, r, startAng, endAng);
      ctx.closePath();
      ctx.fillStyle = "#ee5808";
      ctx.fill();

      // Creamy pith
      ctx.beginPath();
      ctx.arc(0, yOff, r * 0.92, startAng, endAng);
      ctx.closePath();
      ctx.fillStyle = "#f9edd7";
      ctx.fill();

      // Luminous jelly interior
      const jGrad = ctx.createRadialGradient(0, yOff + r * 0.15, r * 0.05, 0, yOff + r * 0.2, r * 0.9);
      jGrad.addColorStop(0, "#ffd45c");
      jGrad.addColorStop(0.55, "#ff7b12");
      jGrad.addColorStop(1, "#cc3e02");
      ctx.beginPath();
      ctx.arc(0, yOff, r * 0.86, startAng, endAng);
      ctx.closePath();
      ctx.fillStyle = jGrad;
      ctx.fill();

      // Segment lines
      ctx.strokeStyle = "rgba(255, 240, 210, 0.55)";
      ctx.lineWidth = r * 0.025;
      const segs = this.shape === "crescent" ? 5 : 10;
      for (let i = 1; i < segs; i++) {
        const a = (i / segs) * (this.shape === "crescent" ? Math.PI : Math.PI * 2);
        ctx.beginPath();
        ctx.moveTo(0, yOff);
        ctx.lineTo(Math.cos(a) * r * 0.86, yOff + Math.sin(a) * r * 0.86);
        ctx.stroke();
      }

      // Glossy specular sheen
      ctx.beginPath();
      ctx.ellipse(-r * 0.25, yOff + r * 0.25, r * 0.34, r * 0.09, -0.25, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255, 255, 255, 0.42)";
      ctx.fill();
      ctx.restore();
    }
  }

  window.addEventListener("DOMContentLoaded", () => {
    new JellyOrangeApp();
  });
})();
