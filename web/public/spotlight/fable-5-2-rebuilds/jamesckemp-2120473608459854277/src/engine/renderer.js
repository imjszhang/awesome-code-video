// ESCAPE 2: THE MERIDIAN SANCTUM — WebGL2 PBR Renderer (Shadows, Bloom, Volumetrics, UV Blacklight)
(function (global) {
  'use strict';

  class Renderer {
    constructor(canvas) {
      this.canvas = canvas;
      const gl = canvas.getContext('webgl2', {
        antialias: false,
        alpha: false,
        powerPreference: 'high-performance',
      });
      if (!gl) {
        throw new Error('WebGL2 is required to run Escape 2.');
      }
      this.gl = gl;
      this.hasHalfFloat = !!(gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float'));
      this.quality = 'high'; // 'performance' | 'high' | 'ultra'
      this.pixelRatio = Math.min(window.devicePixelRatio || 1, 1.5);
      this.width = 1;
      this.height = 1;

      this.programs = {};
      this.materials = {};
      this.meshes = new Map();
      this.emptyVAO = gl.createVertexArray();

      this.scene = null;
      this.fade = 0.0; // 0 visible, 1 black
      this.time = 0.0;

      // Dynamic FX batch (dust motes, embers, lasers, sparks)
      this.fxVAO = null;
      this.fxVBO = null;
      this.fxData = new Float32Array(2048 * 6 * 9); // up to 2048 quads * 6 verts * 9 floats (pos3, uv2, col4)

      this._initShaders();
      this._initShadowMap();
      this._initFXBuffer();
      this._initMaterials();
      this.resize();
    }

    _compile(type, src) {
      const gl = this.gl;
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
        const err = gl.getShaderInfoLog(s);
        console.error('Shader compile error:', err, src);
        throw new Error('Shader compile failed: ' + err);
      }
      return s;
    }

    _link(vsSrc, fsSrc) {
      const gl = this.gl;
      const p = gl.createProgram();
      const vs = this._compile(gl.VERTEX_SHADER, vsSrc);
      const fs = this._compile(gl.FRAGMENT_SHADER, fsSrc);
      gl.attachShader(p, vs);
      gl.attachShader(p, fs);
      gl.linkProgram(p);
      if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
        const err = gl.getProgramInfoLog(p);
        console.error('Program link error:', err);
        throw new Error('Program link failed: ' + err);
      }
      gl.deleteShader(vs);
      gl.deleteShader(fs);

      // Cache all active uniform locations
      const uniforms = {};
      const count = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < count; i++) {
        const info = gl.getActiveUniform(p, i);
        if (!info) continue;
        const cleanName = info.name.replace(/\[0\]$/, '');
        uniforms[cleanName] = gl.getUniformLocation(p, info.name);
      }
      return { program: p, u: uniforms };
    }

    _initShaders() {
      this.programs.shadow = this._link(Shaders.SHADOW_VS, Shaders.SHADOW_FS);
      this.programs.pbr = this._link(Shaders.PBR_VS, Shaders.PBR_FS);
      this.programs.fx = this._link(Shaders.FX_VS, Shaders.FX_FS);
      this.programs.bright = this._link(Shaders.QUAD_VS, Shaders.BRIGHT_FS);
      this.programs.blur = this._link(Shaders.QUAD_VS, Shaders.BLUR_FS);
      this.programs.composite = this._link(Shaders.QUAD_VS, Shaders.COMPOSITE_FS);
    }

    _initShadowMap() {
      const gl = this.gl;
      const size = 1024;
      this.shadowSize = size;
      this.shadowTex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, this.shadowTex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.DEPTH_COMPONENT24, size, size, 0, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL);

      this.shadowFBO = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowFBO);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, this.shadowTex, 0);
      gl.drawBuffers([gl.NONE]);
      gl.readBuffer(gl.NONE);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }

    _createColorFBO(w, h, useDepth = false) {
      const gl = this.gl;
      const fbo = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);

      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      const internalFmt = this.hasHalfFloat ? gl.RGBA16F : gl.RGBA8;
      const type = this.hasHalfFloat ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE;
      gl.texImage2D(gl.TEXTURE_2D, 0, internalFmt, w, h, 0, gl.RGBA, type, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);

      let depthRB = null;
      if (useDepth) {
        depthRB = gl.createRenderbuffer();
        gl.bindRenderbuffer(gl.RENDERBUFFER, depthRB);
        gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
        gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depthRB);
      }

      const status = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
      if (status !== gl.FRAMEBUFFER_COMPLETE && this.hasHalfFloat) {
        // Fallback seamlessly to RGBA8 if float FBO unsupported on driver
        this.hasHalfFloat = false;
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      return { fbo, tex, depthRB, w, h };
    }

    _disposeFBO(obj) {
      if (!obj) return;
      const gl = this.gl;
      if (obj.tex) gl.deleteTexture(obj.tex);
      if (obj.depthRB) gl.deleteRenderbuffer(obj.depthRB);
      if (obj.fbo) gl.deleteFramebuffer(obj.fbo);
    }

    _initPostFBOs() {
      this._disposeFBO(this.sceneFBO);
      this._disposeFBO(this.bloomA);
      this._disposeFBO(this.bloomB);
      const w = Math.max(2, this.width);
      const h = Math.max(2, this.height);
      const bw = Math.max(2, Math.floor(w * 0.5));
      const bh = Math.max(2, Math.floor(h * 0.5));
      this.sceneFBO = this._createColorFBO(w, h, true);
      this.bloomA = this._createColorFBO(bw, bh, false);
      this.bloomB = this._createColorFBO(bw, bh, false);
    }

    _initFXBuffer() {
      const gl = this.gl;
      this.fxVAO = gl.createVertexArray();
      this.fxVBO = gl.createBuffer();
      gl.bindVertexArray(this.fxVAO);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.fxVBO);
      gl.bufferData(gl.ARRAY_BUFFER, this.fxData.byteLength, gl.DYNAMIC_DRAW);
      const stride = 9 * 4;
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, stride, 0);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(1, 2, gl.FLOAT, false, stride, 3 * 4);
      gl.enableVertexAttribArray(2);
      gl.vertexAttribPointer(2, 4, gl.FLOAT, false, stride, 5 * 4);
      gl.bindVertexArray(null);
    }

    _uploadTexture(canvas, clamp = false) {
      const gl = this.gl;
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, canvas);
      const isPow2 = (v) => (v & (v - 1)) === 0;
      const canMip = isPow2(canvas.width) && isPow2(canvas.height);
      if (canMip) {
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      } else {
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      }
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      const wrap = clamp || !canMip ? gl.CLAMP_TO_EDGE : gl.REPEAT;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
      return tex;
    }

    _initMaterials() {
      const lib = TextureStudio.createMaterialLibrary();
      const cache = new Map();
      const getTex = (canvas, clamp) => {
        if (!cache.has(canvas)) cache.set(canvas, this._uploadTexture(canvas, clamp));
        return cache.get(canvas);
      };

      for (const [name, def] of Object.entries(lib)) {
        const isArt = name.startsWith('painting') || name.endsWith('Plaque') ||
                      name === 'clockFace' || name === 'labWhiteboard' ||
                      name === 'crtScreen' || name === 'blotterUV' || name === 'obsFriezeUV';
        this.materials[name] = {
          albedoTex: getTex(def.albedo, isArt),
          normalTex: getTex(def.normal, isArt),
          ormTex: getTex(def.orm, isArt),
          emissiveTex: getTex(def.emissive, isArt),
          uvTex: getTex(def.uv, isArt),
          roughnessMul: def.roughnessMul,
          metallicMul: def.metallicMul,
          emissiveTint: def.emissiveTint,
          emissiveStrength: def.emissiveStrength,
          normalStrength: def.normalStrength,
          tint: def.tint,
        };
      }
    }

    // Upload a procedural mesh geometry once and return GPU handle
    uploadMesh(meshData) {
      if (this.meshes.has(meshData)) return this.meshes.get(meshData);
      const gl = this.gl;
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);

      const bindAttr = (loc, data, size) => {
        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
        return buf;
      };

      const bPos = bindAttr(0, meshData.positions, 3);
      const bNorm = bindAttr(1, meshData.normals, 3);
      const bTan = bindAttr(2, meshData.tangents, 3);
      const bUV = bindAttr(3, meshData.uvs, 2);

      const ibo = gl.createBuffer();
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, meshData.indices, gl.STATIC_DRAW);
      gl.bindVertexArray(null);

      const gpuMesh = {
        vao,
        count: meshData.indices.length,
        indexType: meshData.indices instanceof Uint32Array ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
        bounds: meshData.bounds,
        buffers: [bPos, bNorm, bTan, bUV, ibo],
      };
      this.meshes.set(meshData, gpuMesh);
      return gpuMesh;
    }

    setQuality(mode) {
      this.quality = mode;
      const dpr = window.devicePixelRatio || 1;
      if (mode === 'performance') this.pixelRatio = Math.min(dpr, 1.0);
      else if (mode === 'ultra') this.pixelRatio = Math.min(dpr, 2.0);
      else this.pixelRatio = Math.min(dpr, 1.5);
      this.resize();
    }

    resize() {
      const rect = this.canvas.getBoundingClientRect();
      const w = Math.max(2, Math.floor((rect.width || window.innerWidth) * this.pixelRatio));
      const h = Math.max(2, Math.floor((rect.height || window.innerHeight) * this.pixelRatio));
      if (w === this.width && h === this.height && this.sceneFBO) return;
      this.width = w;
      this.height = h;
      this.canvas.width = w;
      this.canvas.height = h;
      this._initPostFBOs();
    }

    setScene(scene) {
      this.scene = scene;
      // Ensure every object's mesh is uploaded
      for (const obj of scene.objects) {
        obj.gpuMesh = this.uploadMesh(obj.mesh);
      }
      this._updateSceneMatrices(scene);
    }

    _updateSceneMatrices(scene) {
      // Compute world matrices respecting optional parent pointers
      const computed = new Set();
      const computeObj = (obj) => {
        if (computed.has(obj)) return;
        const local = Math3D.m4TRS(obj.pos, obj.rot, obj.scale);
        if (obj.parent) {
          computeObj(obj.parent);
          obj.worldMat = Math3D.m4Mul(obj.parent.worldMat, local);
        } else {
          obj.worldMat = local;
        }
        obj.normalMat = Math3D.m3NormalFromM4(obj.worldMat);
        computed.add(obj);
      };
      for (const obj of scene.objects) {
        computeObj(obj);
      }
    }

    // Raycast against all visible interactable objects using accurate OBB local space
    raycastInteractables(orig, dir, maxDist = 5.5) {
      if (!this.scene) return null;
      let best = null;
      let bestDist = maxDist;

      for (const obj of this.scene.objects) {
        if (obj.hidden || !obj.interactId) continue;
        const inv = Math3D.m4Invert(obj.worldMat);
        if (!inv) continue;

        // Transform ray origin & direction into object local space
        const lo = Math3D.m4TransformPoint(inv, orig);
        const ld = [
          inv[0] * dir[0] + inv[4] * dir[1] + inv[8] * dir[2],
          inv[1] * dir[0] + inv[5] * dir[1] + inv[9] * dir[2],
          inv[2] * dir[0] + inv[6] * dir[1] + inv[10] * dir[2],
        ];
        const pad = obj.hitPad || 0.04;
        const b = obj.mesh.bounds;
        const minB = [b.min[0] - pad, b.min[1] - pad, b.min[2] - pad];
        const maxB = [b.max[0] + pad, b.max[1] + pad, b.max[2] + pad];
        const t = Math3D.rayAABB(lo, ld, minB, maxB);
        if (t >= 0) {
          // Convert hit point back to world to measure true world distance
          const localHit = [lo[0] + ld[0] * t, lo[1] + ld[1] * t, lo[2] + ld[2] * t];
          const worldHit = Math3D.m4TransformPoint(obj.worldMat, localHit);
          const worldDist = Math3D.v3Dist(orig, worldHit);
          if (worldDist < bestDist) {
            bestDist = worldDist;
            best = { obj, dist: worldDist, point: worldHit };
          }
        }
      }
      return best;
    }

    render(camera, state, dt) {
      const gl = this.gl;
      const scene = this.scene;
      if (!scene) return;

      this.time += dt;
      this._updateSceneMatrices(scene);

      // Compute camera matrices
      const aspect = this.width / this.height;
      const proj = Math3D.m4Perspective((camera.fov || 66) * Math3D.DEG2RAD, aspect, 0.08, 45.0);
      const fwd = Math3D.cameraForward(camera.yaw, camera.pitch);
      const target = Math3D.v3Add(camera.pos, fwd);
      const view = Math3D.m4LookAt(camera.pos, target, [0, 1, 0]);
      const viewProj = Math3D.m4Mul(proj, view);

      // Shadow caster light matrix (perspective downward/angled from primary room light)
      const shadowCfg = scene.shadowLight || { pos: [0, 3.6, 0], target: [0, 0, -0.5], fov: 112 };
      const lightProj = Math3D.m4Perspective((shadowCfg.fov || 110) * Math3D.DEG2RAD, 1.0, 0.35, 16.0);
      const lightView = Math3D.m4LookAt(shadowCfg.pos, shadowCfg.target, shadowCfg.up || [0, 0, -1]);
      const lightVP = Math3D.m4Mul(lightProj, lightView);

      // -----------------------------------------------------------------------
      // PASS 1: SHADOW MAP DEPTH PASS
      // -----------------------------------------------------------------------
      if (this.quality !== 'performance') {
        gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowFBO);
        gl.viewport(0, 0, this.shadowSize, this.shadowSize);
        gl.enable(gl.DEPTH_TEST);
        gl.depthMask(true);
        gl.enable(gl.CULL_FACE);
        gl.cullFace(gl.FRONT); // Front-face culling reduces shadow acne cleanly
        gl.clear(gl.DEPTH_BUFFER_BIT);

        const sp = this.programs.shadow;
        gl.useProgram(sp.program);
        gl.uniformMatrix4fv(sp.u.uLightVP, false, lightVP);

        for (const obj of scene.objects) {
          if (obj.hidden || obj.castShadow === false) continue;
          gl.uniformMatrix4fv(sp.u.uModel, false, obj.worldMat);
          gl.bindVertexArray(obj.gpuMesh.vao);
          gl.drawElements(gl.TRIANGLES, obj.gpuMesh.count, obj.gpuMesh.indexType, 0);
        }
        gl.cullFace(gl.BACK);
      }

      // -----------------------------------------------------------------------
      // PASS 2: MAIN PBR SCENE PASS -> HDR/RGBA FBO
      // -----------------------------------------------------------------------
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.sceneFBO.fbo);
      gl.viewport(0, 0, this.width, this.height);
      const bg = scene.fogColor || [0.03, 0.03, 0.04];
      gl.clearColor(bg[0], bg[1], bg[2], 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.depthMask(true);
      gl.enable(gl.CULL_FACE);
      gl.cullFace(gl.BACK);
      gl.disable(gl.BLEND);

      const pp = this.programs.pbr;
      gl.useProgram(pp.program);
      gl.uniformMatrix4fv(pp.u.uViewProj, false, viewProj);
      gl.uniformMatrix4fv(pp.u.uLightVP, false, lightVP);
      gl.uniform3fv(pp.u.uCamPos, camera.pos);
      gl.uniform3fv(pp.u.uAmbientSky, scene.ambientSky || [0.16, 0.17, 0.22]);
      gl.uniform3fv(pp.u.uAmbientGround, scene.ambientGround || [0.06, 0.05, 0.05]);
      gl.uniform3fv(pp.u.uFogColor, bg);
      gl.uniform1f(pp.u.uFogDensity, scene.fogDensity !== undefined ? scene.fogDensity : 0.048);
      gl.uniform1f(pp.u.uTime, this.time);
      gl.uniform3fv(pp.u.uShadowLightPos, shadowCfg.pos);

      // Upload dynamic point lights
      const lights = scene.lights || [];
      const lCount = Math.min(lights.length, 8);
      const posRad = new Float32Array(8 * 4);
      const colInt = new Float32Array(8 * 4);
      for (let i = 0; i < lCount; i++) {
        const L = lights[i];
        posRad[i * 4]     = L.pos[0];
        posRad[i * 4 + 1] = L.pos[1];
        posRad[i * 4 + 2] = L.pos[2];
        posRad[i * 4 + 3] = L.radius || 8.0;
        colInt[i * 4]     = L.color[0];
        colInt[i * 4 + 1] = L.color[1];
        colInt[i * 4 + 2] = L.color[2];
        colInt[i * 4 + 3] = L.intensity !== undefined ? L.intensity : 2.0;
      }
      gl.uniform1i(pp.u.uLightCount, lCount);
      gl.uniform4fv(pp.u.uLightPosRadius, posRad);
      gl.uniform4fv(pp.u.uLightColorInt, colInt);

      // Player Flashlight / UV Blacklight
      const spotOn = state.flashlightOn || state.uvMode;
      const uvFactor = state.uvMode ? 1.0 : 0.0;
      // Offset slightly to player's right hand for natural 3D light grazing shadows
      const right = Math3D.v3Norm(Math3D.v3Cross(fwd, [0, 1, 0]));
      const handPos = [
        camera.pos[0] + right[0] * 0.14,
        camera.pos[1] - 0.10,
        camera.pos[2] + right[2] * 0.14,
      ];
      gl.uniform3fv(pp.u.uSpotPos, handPos);
      gl.uniform3fv(pp.u.uSpotDir, fwd);
      gl.uniform3fv(pp.u.uSpotColor, [1.0, 0.92, 0.78]);
      gl.uniform1f(pp.u.uSpotIntensity, spotOn ? (state.uvMode ? 4.4 : 3.8) : 0.0);
      gl.uniform1f(pp.u.uSpotInnerCos, Math.cos((state.uvMode ? 17 : 14) * Math3D.DEG2RAD));
      gl.uniform1f(pp.u.uSpotOuterCos, Math.cos((state.uvMode ? 33 : 29) * Math3D.DEG2RAD));
      gl.uniform1f(pp.u.uUVMode, uvFactor);

      // Bind Shadow Map on unit 5
      gl.activeTexture(gl.TEXTURE5);
      gl.bindTexture(gl.TEXTURE_2D, this.shadowTex);
      gl.uniform1i(pp.u.uShadowMap, 5);
      gl.uniform1i(pp.u.uAlbedoMap, 0);
      gl.uniform1i(pp.u.uNormalMap, 1);
      gl.uniform1i(pp.u.uORMMap, 2);
      gl.uniform1i(pp.u.uEmissiveMap, 3);
      gl.uniform1i(pp.u.uUVMap, 4);

      const hoveredId = state.hoveredInteractId || null;

      for (const obj of scene.objects) {
        if (obj.hidden) continue;
        const mat = this.materials[obj.material] || this.materials.darkIron;
        if (obj.doubleSided) gl.disable(gl.CULL_FACE); else gl.enable(gl.CULL_FACE);

        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, mat.albedoTex);
        gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mat.normalTex);
        gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, mat.ormTex);
        gl.activeTexture(gl.TEXTURE3); gl.bindTexture(gl.TEXTURE_2D, mat.emissiveTex);
        gl.activeTexture(gl.TEXTURE4); gl.bindTexture(gl.TEXTURE_2D, mat.uvTex);

        gl.uniformMatrix4fv(pp.u.uModel, false, obj.worldMat);
        gl.uniformMatrix3fv(pp.u.uNormalMat, false, obj.normalMat);
        gl.uniform2fv(pp.u.uUVScale, obj.uvScale || [1, 1]);
        gl.uniform4fv(pp.u.uColorTint, obj.tint || mat.tint);
        gl.uniform1f(pp.u.uRoughnessMul, obj.roughnessMul !== undefined ? obj.roughnessMul : mat.roughnessMul);
        gl.uniform1f(pp.u.uMetallicMul, obj.metallicMul !== undefined ? obj.metallicMul : mat.metallicMul);
        gl.uniform3fv(pp.u.uEmissiveTint, obj.emissiveTint || mat.emissiveTint);
        gl.uniform1f(pp.u.uEmissiveStrength, obj.emissiveStrength !== undefined ? obj.emissiveStrength : mat.emissiveStrength);
        gl.uniform1f(pp.u.uNormalStrength, obj.normalStrength !== undefined ? obj.normalStrength : mat.normalStrength);
        gl.uniform1f(pp.u.uReceiveShadow, (this.quality !== 'performance' && obj.receiveShadow !== false) ? 1.0 : 0.0);

        const isHovered = hoveredId && obj.interactId === hoveredId;
        gl.uniform1f(pp.u.uHighlight, isHovered ? 1.0 : (obj.glint ? 0.25 : 0.0));

        gl.bindVertexArray(obj.gpuMesh.vao);
        gl.drawElements(gl.TRIANGLES, obj.gpuMesh.count, obj.gpuMesh.indexType, 0);
      }

      // -----------------------------------------------------------------------
      // PASS 3: VOLUMETRIC DUST MOTES, GLOWS & REAL-TIME 3D LASER BEAMS
      // -----------------------------------------------------------------------
      this._renderVolumetrics(scene, camera, viewProj, fwd, right);

      // -----------------------------------------------------------------------
      // PASS 4: BLOOM + ACES FILMIC POST-PROCESSING COMPOSITE
      // -----------------------------------------------------------------------
      gl.disable(gl.DEPTH_TEST);
      gl.disable(gl.CULL_FACE);
      gl.disable(gl.BLEND);
      gl.bindVertexArray(this.emptyVAO);

      // 4a. Bright pass extract -> bloomA
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.bloomA.fbo);
      gl.viewport(0, 0, this.bloomA.w, this.bloomA.h);
      const bp = this.programs.bright;
      gl.useProgram(bp.program);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.sceneFBO.tex);
      gl.uniform1i(bp.u.uScene, 0);
      gl.uniform1f(bp.u.uThreshold, scene.bloomThreshold !== undefined ? scene.bloomThreshold : 0.88);
      gl.drawArrays(gl.TRIANGLES, 0, 3);

      // 4b. Separable Gaussian Blur (2 iterations for silky glow)
      const blurP = this.programs.blur;
      gl.useProgram(blurP.program);
      gl.uniform1i(blurP.u.uTex, 0);
      const blurPasses = this.quality === 'performance' ? 1 : 2;
      for (let i = 0; i < blurPasses; i++) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, this.bloomB.fbo);
        gl.bindTexture(gl.TEXTURE_2D, this.bloomA.tex);
        gl.uniform2f(blurP.u.uDir, 1.0, 0.0);
        gl.drawArrays(gl.TRIANGLES, 0, 3);

        gl.bindFramebuffer(gl.FRAMEBUFFER, this.bloomA.fbo);
        gl.bindTexture(gl.TEXTURE_2D, this.bloomB.tex);
        gl.uniform2f(blurP.u.uDir, 0.0, 1.0);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }

      // 4c. Final Composite to Default Backbuffer
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, this.width, this.height);
      const cp = this.programs.composite;
      gl.useProgram(cp.program);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.sceneFBO.tex);
      gl.uniform1i(cp.u.uScene, 0);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, this.bloomA.tex);
      gl.uniform1i(cp.u.uBloom, 1);
      gl.uniform1f(cp.u.uBloomStrength, scene.bloomStrength !== undefined ? scene.bloomStrength : 0.42);
      gl.uniform1f(cp.u.uExposure, scene.exposure !== undefined ? scene.exposure : 1.18);
      gl.uniform1f(cp.u.uTime, this.time);
      gl.uniform1f(cp.u.uUVMode, uvFactor);
      gl.uniform1f(cp.u.uFade, this.fade);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.bindVertexArray(null);
    }

    _renderVolumetrics(scene, camera, viewProj, fwd, right) {
      const gl = this.gl;
      const up = Math3D.v3Norm(Math3D.v3Cross(right, fwd));
      const fxP = this.programs.fx;

      gl.enable(gl.DEPTH_TEST);
      gl.depthMask(false);
      gl.disable(gl.CULL_FACE);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE); // Additive volumetric glow
      gl.useProgram(fxP.program);
      gl.uniformMatrix4fv(fxP.u.uViewProj, false, viewProj);
      gl.bindVertexArray(this.fxVAO);

      const pushQuad = (arr, cursor, p0, p1, p2, p3, col) => {
        const verts = [
          [p0, 0, 0], [p1, 1, 0], [p2, 1, 1],
          [p0, 0, 0], [p2, 1, 1], [p3, 0, 1],
        ];
        for (const [p, u, v] of verts) {
          arr[cursor++] = p[0]; arr[cursor++] = p[1]; arr[cursor++] = p[2];
          arr[cursor++] = u;    arr[cursor++] = v;
          arr[cursor++] = col[0]; arr[cursor++] = col[1]; arr[cursor++] = col[2]; arr[cursor++] = col[3];
        }
        return cursor;
      };

      // Mode 0: Floating Dust Motes, Light Halos, Fireplace Embers
      if (scene.particles && scene.particles.length > 0) {
        let cursor = 0;
        const maxFloats = this.fxData.length - 60;
        for (const pt of scene.particles) {
          if (cursor >= maxFloats) break;
          const r = pt.size;
          const rx = right[0] * r, ry = right[1] * r, rz = right[2] * r;
          const ux = up[0] * r,    uy = up[1] * r,    uz = up[2] * r;
          const c = pt.pos;
          const p0 = [c[0] - rx - ux, c[1] - ry - uy, c[2] - rz - uz];
          const p1 = [c[0] + rx - ux, c[1] + ry - uy, c[2] + rz - uz];
          const p2 = [c[0] + rx + ux, c[1] + ry + uy, c[2] + rz + uz];
          const p3 = [c[0] - rx + ux, c[1] - ry + uy, c[2] - rz + uz];
          cursor = pushQuad(this.fxData, cursor, p0, p1, p2, p3, pt.color);
        }
        if (cursor > 0) {
          gl.uniform1i(fxP.u.uMode, 0);
          gl.bindBuffer(gl.ARRAY_BUFFER, this.fxVBO);
          gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.fxData.subarray(0, cursor));
          gl.drawArrays(gl.TRIANGLES, 0, cursor / 9);
        }
      }

      // Mode 1: Real-Time 3D Volumetric Laser Beams & Celestial Light Shafts
      if (scene.beams && scene.beams.length > 0) {
        let cursor = 0;
        const maxFloats = this.fxData.length - 120;
        for (const b of scene.beams) {
          if (cursor >= maxFloats) break;
          const dir = Math3D.v3Sub(b.end, b.start);
          const mid = Math3D.v3Scale(Math3D.v3Add(b.start, b.end), 0.5);
          const toCam = Math3D.v3Sub(camera.pos, mid);
          let side = Math3D.v3Cross(dir, toCam);
          side = Math3D.v3Scale(Math3D.v3Norm(side), b.radius || 0.045);

          const p0 = Math3D.v3Sub(b.start, side);
          const p1 = Math3D.v3Sub(b.end, side);
          const p2 = Math3D.v3Add(b.end, side);
          const p3 = Math3D.v3Add(b.start, side);
          cursor = pushQuad(this.fxData, cursor, p0, p1, p2, p3, b.color);
        }
        if (cursor > 0) {
          gl.uniform1i(fxP.u.uMode, 1);
          gl.bindBuffer(gl.ARRAY_BUFFER, this.fxVBO);
          gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.fxData.subarray(0, cursor));
          gl.drawArrays(gl.TRIANGLES, 0, cursor / 9);
        }

        // Mode 2: Bright impact sparks at beam joints
        let sCursor = 0;
        for (const b of scene.beams) {
          if (!b.spark) continue;
          const r = b.sparkSize || 0.14;
          const rx = right[0] * r, ry = right[1] * r, rz = right[2] * r;
          const ux = up[0] * r,    uy = up[1] * r,    uz = up[2] * r;
          const c = b.end;
          const p0 = [c[0] - rx - ux, c[1] - ry - uy, c[2] - rz - uz];
          const p1 = [c[0] + rx - ux, c[1] + ry - uy, c[2] + rz - uz];
          const p2 = [c[0] + rx + ux, c[1] + ry + uy, c[2] + rz + uz];
          const p3 = [c[0] - rx + ux, c[1] - ry + uy, c[2] - rz + uz];
          sCursor = pushQuad(this.fxData, sCursor, p0, p1, p2, p3, b.color);
        }
        if (sCursor > 0) {
          gl.uniform1i(fxP.u.uMode, 2);
          gl.bindBuffer(gl.ARRAY_BUFFER, this.fxVBO);
          gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.fxData.subarray(0, sCursor));
          gl.drawArrays(gl.TRIANGLES, 0, sCursor / 9);
        }
      }

      gl.depthMask(true);
      gl.disable(gl.BLEND);
    }
  }

  global.Renderer = Renderer;
})(typeof window !== 'undefined' ? window : globalThis);
