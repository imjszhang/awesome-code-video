// ESCAPE 2: THE MERIDIAN SANCTUM — WebGL2 GLSL ES 3.00 Shaders
// Features: Cook-Torrance GGX PBR, Normal Mapping, PCF Soft Shadows, 8 Dynamic Lights,
// Real-time 365nm UV Blacklight Phosphor Excitation, Volumetric Particles/Lasers, Bloom + ACES Post
(function (global) {
  'use strict';

  const Shaders = {};

  // -------------------------------------------------------------------------
  // 1. SHADOW DEPTH PASS
  // -------------------------------------------------------------------------
  Shaders.SHADOW_VS = `#version 300 es
  precision highp float;
  layout(location = 0) in vec3 aPos;
  uniform mat4 uLightVP;
  uniform mat4 uModel;
  void main() {
    gl_Position = uLightVP * uModel * vec4(aPos, 1.0);
  }`;

  Shaders.SHADOW_FS = `#version 300 es
  precision highp float;
  void main() {
    // Depth written automatically to DEPTH_COMPONENT24
  }`;

  // -------------------------------------------------------------------------
  // 2. MAIN PBR + UV BLACKLIGHT + PCF SHADOWS SHADER
  // -------------------------------------------------------------------------
  Shaders.PBR_VS = `#version 300 es
  precision highp float;

  layout(location = 0) in vec3 aPos;
  layout(location = 1) in vec3 aNorm;
  layout(location = 2) in vec3 aTan;
  layout(location = 3) in vec2 aUV;

  uniform mat4 uModel;
  uniform mat4 uViewProj;
  uniform mat3 uNormalMat;
  uniform mat4 uLightVP;
  uniform vec2 uUVScale;

  out vec3 vWorldPos;
  out vec3 vNormal;
  out vec3 vTangent;
  out vec2 vUV;
  out vec4 vShadowCoord;

  void main() {
    vec4 wp = uModel * vec4(aPos, 1.0);
    vWorldPos = wp.xyz;
    vNormal = normalize(uNormalMat * aNorm);
    vTangent = normalize(uNormalMat * aTan);
    vUV = aUV * uUVScale;
    vShadowCoord = uLightVP * vec4(wp.xyz + vNormal * 0.035, 1.0);
    gl_Position = uViewProj * wp;
  }`;

  Shaders.PBR_FS = `#version 300 es
  precision highp float;

  in vec3 vWorldPos;
  in vec3 vNormal;
  in vec3 vTangent;
  in vec2 vUV;
  in vec4 vShadowCoord;

  out vec4 fragColor;

  // Material PBR Maps
  uniform sampler2D uAlbedoMap;
  uniform sampler2D uNormalMap;
  uniform sampler2D uORMMap;       // R: AO, G: Roughness, B: Metallic
  uniform sampler2D uEmissiveMap;
  uniform sampler2D uUVMap;        // RGB: UV Phosphor Color, A: Intensity
  uniform highp sampler2DShadow uShadowMap;

  // Material Factors
  uniform vec4 uColorTint;
  uniform float uRoughnessMul;
  uniform float uMetallicMul;
  uniform vec3 uEmissiveTint;
  uniform float uEmissiveStrength;
  uniform float uHighlight;        // Hover interaction rim pulse
  uniform float uNormalStrength;
  uniform float uReceiveShadow;

  // Camera & Environment
  uniform vec3 uCamPos;
  uniform vec3 uAmbientSky;
  uniform vec3 uAmbientGround;
  uniform vec3 uFogColor;
  uniform float uFogDensity;
  uniform float uTime;

  // Dynamic Room Lights (up to 8)
  uniform int uLightCount;
  uniform vec4 uLightPosRadius[8];   // xyz = pos, w = radius
  uniform vec4 uLightColorInt[8];    // rgb = color, w = intensity

  // Player Flashlight / UV Blacklight
  uniform vec3 uSpotPos;
  uniform vec3 uSpotDir;
  uniform vec3 uSpotColor;
  uniform float uSpotIntensity;
  uniform float uSpotInnerCos;
  uniform float uSpotOuterCos;
  uniform float uUVMode;             // 0.0 = off/warm flashlight, 1.0 = 365nm UV Blacklight

  // Shadow Light Dir (for shadow biasing)
  uniform vec3 uShadowLightPos;

  const float PI = 3.14159265359;

  float DistributionGGX(vec3 N, vec3 H, float roughness) {
    float a = roughness * roughness;
    float a2 = a * a;
    float NdotH = max(dot(N, H), 0.0);
    float denom = (NdotH * NdotH * (a2 - 1.0) + 1.0);
    return a2 / max(PI * denom * denom, 0.0001);
  }

  float GeometrySchlickGGX(float NdotV, float roughness) {
    float r = roughness + 1.0;
    float k = (r * r) / 8.0;
    return NdotV / max(NdotV * (1.0 - k) + k, 0.0001);
  }

  float GeometrySmith(vec3 N, vec3 V, vec3 L, float roughness) {
    return GeometrySchlickGGX(max(dot(N, V), 0.0), roughness) *
           GeometrySchlickGGX(max(dot(N, L), 0.0), roughness);
  }

  vec3 FresnelSchlick(float cosTheta, vec3 F0) {
    return F0 + (1.0 - F0) * pow(clamp(1.0 - cosTheta, 0.0, 1.0), 5.0);
  }

  vec3 evalBRDF(vec3 N, vec3 V, vec3 L, vec3 radiance, vec3 albedo, float roughness, float metallic, vec3 F0) {
    float NdotL = max(dot(N, L), 0.0);
    if (NdotL <= 0.0) return vec3(0.0);
    vec3 H = normalize(V + L);
    float D = DistributionGGX(N, H, roughness);
    float G = GeometrySmith(N, V, L, roughness);
    vec3 F = FresnelSchlick(max(dot(H, V), 0.0), F0);

    vec3 num = D * G * F;
    float denom = max(4.0 * max(dot(N, V), 0.001) * NdotL, 0.001);
    vec3 specular = num / denom;

    vec3 kD = (vec3(1.0) - F) * (1.0 - metallic);
    return (kD * albedo / PI + specular) * radiance * NdotL;
  }

  float computeShadow(vec4 sc, vec3 N, vec3 L) {
    if (uReceiveShadow < 0.5) return 1.0;
    vec3 proj = sc.xyz / max(sc.w, 0.0001);
    proj = proj * 0.5 + 0.5;
    if (proj.z > 0.999 || proj.x < 0.01 || proj.x > 0.99 || proj.y < 0.01 || proj.y > 0.99) {
      return 1.0;
    }
    float bias = max(0.0022 * (1.0 - max(dot(N, L), 0.0)), 0.0007);
    vec2 texel = vec2(1.0 / 1024.0);
    float sum = 0.0;
    for (int x = -1; x <= 1; x++) {
      for (int y = -1; y <= 1; y++) {
        sum += texture(uShadowMap, vec3(proj.xy + vec2(x, y) * texel * 1.35, proj.z - bias));
      }
    }
    return sum / 9.0;
  }

  void main() {
    vec4 albSample = texture(uAlbedoMap, vUV);
    vec3 albedo = pow(albSample.rgb * uColorTint.rgb, vec3(2.2)); // sRGB -> Linear
    float alpha = albSample.a * uColorTint.a;

    vec3 orm = texture(uORMMap, vUV).rgb;
    float ao = orm.r;
    float roughness = clamp(orm.g * uRoughnessMul, 0.06, 0.98);
    float metallic = clamp(orm.b * uMetallicMul, 0.0, 1.0);

    // Tangent-space normal map
    vec3 N0 = normalize(vNormal);
    vec3 T = normalize(vTangent - dot(vTangent, N0) * N0);
    vec3 B = cross(N0, T);
    vec3 nm = texture(uNormalMap, vUV).xyz * 2.0 - 1.0;
    nm.xy *= uNormalStrength;
    vec3 N = normalize(mat3(T, B, N0) * nm);

    vec3 V = normalize(uCamPos - vWorldPos);
    vec3 F0 = mix(vec3(0.04), albedo, metallic);

    // Shadow factor from main light (index 0)
    vec3 L0dir = normalize(uShadowLightPos - vWorldPos);
    float shadow = computeShadow(vShadowCoord, N0, L0dir);

    vec3 Lo = vec3(0.0);
    for (int i = 0; i < 8; i++) {
      if (i >= uLightCount) break;
      vec3 lPos = uLightPosRadius[i].xyz;
      float lRad = uLightPosRadius[i].w;
      vec3 lCol = uLightColorInt[i].rgb;
      float lInt = uLightColorInt[i].w;

      vec3 toL = lPos - vWorldPos;
      float dist = length(toL);
      if (dist >= lRad) continue;
      vec3 L = toL / max(dist, 0.0001);

      float ratio = clamp(1.0 - pow(dist / lRad, 4.0), 0.0, 1.0);
      float atten = (ratio * ratio) / (dist * dist + 0.35);
      vec3 radiance = lCol * lInt * atten;

      // Primary light casts dynamic shadow
      float vis = (i == 0) ? mix(0.22, 1.0, shadow) : 1.0;
      Lo += evalBRDF(N, V, L, radiance, albedo, roughness, metallic, F0) * vis;
    }

    // Player Flashlight / UV Blacklight Spotlight
    float uvExcite = 0.0;
    if (uSpotIntensity > 0.001) {
      vec3 toS = uSpotPos - vWorldPos;
      float dist = length(toS);
      vec3 L = toS / max(dist, 0.0001);
      float theta = dot(-L, normalize(uSpotDir));
      float cone = smoothstep(uSpotOuterCos, uSpotInnerCos, theta);
      // Realistic flashlight double-ring optics pattern
      float ring = 0.88 + 0.12 * smoothstep(0.95, 0.99, theta);
      float atten = cone * ring / (1.0 + 0.14 * dist + 0.055 * dist * dist);

      vec3 spotCol = mix(uSpotColor, vec3(0.32, 0.12, 0.95), uUVMode);
      vec3 radiance = spotCol * uSpotIntensity * atten;
      Lo += evalBRDF(N, V, L, radiance, albedo, roughness, metallic, F0);

      // Compute UV blacklight fluorescence excitation
      float facing = smoothstep(-0.08, 0.35, dot(N0, L));
      uvExcite = uUVMode * cone * facing / (1.0 + 0.08 * dist * dist);
    }

    // Hemisphere Ambient + Cheap Metallic IBL Reflection
    float hemi = N.y * 0.5 + 0.5;
    vec3 ambCol = mix(uAmbientGround, uAmbientSky, hemi);
    vec3 R = reflect(-V, N);
    float envH = R.y * 0.5 + 0.5;
    vec3 envSpec = mix(uAmbientGround * 0.8, uAmbientSky * 1.7, envH) * (1.0 - roughness * 0.72);
    vec3 F_amb = FresnelSchlick(max(dot(N, V), 0.0), F0);
    vec3 kD_amb = (1.0 - F_amb) * (1.0 - metallic);
    vec3 ambient = (kD_amb * albedo * ambCol + F_amb * envSpec * (0.35 + 0.65 * metallic)) * ao;

    // Normal Emissive
    vec3 emissive = pow(texture(uEmissiveMap, vUV).rgb, vec3(2.2)) * uEmissiveTint * uEmissiveStrength;

    // Real-Time UV Blacklight Phosphor Reveal!
    vec4 uvTex = texture(uUVMap, vUV);
    if (uvTex.a > 0.01 && uvExcite > 0.001) {
      float pulse = 0.92 + 0.08 * sin(uTime * 5.0 + vWorldPos.x * 4.0);
      vec3 phosphor = pow(uvTex.rgb, vec3(1.6)) * uvTex.a * uvExcite * 4.2 * pulse;
      emissive += phosphor;
    }

    vec3 color = ambient + Lo + emissive;

    // Interactive Object Hover Rim Highlight (subtle warm gold edge glow)
    if (uHighlight > 0.001) {
      float fres = pow(1.0 - max(dot(N, V), 0.0), 2.6);
      float pulse = 0.75 + 0.25 * sin(uTime * 5.5);
      color += vec3(0.95, 0.76, 0.38) * (fres * 0.85 + 0.08) * uHighlight * pulse;
    }

    // Exponential Atmospheric Fog
    float distCam = length(uCamPos - vWorldPos);
    float fogFactor = 1.0 - exp(-pow(distCam * uFogDensity, 1.5));
    color = mix(color, uFogColor, clamp(fogFactor, 0.0, 0.88));

    fragColor = vec4(color, alpha);
  }`;

  // -------------------------------------------------------------------------
  // 3. VOLUMETRIC / LASER / DUST MOTE / GLOW ADDITIVE SHADER
  // -------------------------------------------------------------------------
  Shaders.FX_VS = `#version 300 es
  precision highp float;
  layout(location = 0) in vec3 aPos;
  layout(location = 1) in vec2 aUV;
  layout(location = 2) in vec4 aColor;

  uniform mat4 uViewProj;
  out vec2 vUV;
  out vec4 vColor;

  void main() {
    vUV = aUV;
    vColor = aColor;
    gl_Position = uViewProj * vec4(aPos, 1.0);
  }`;

  Shaders.FX_FS = `#version 300 es
  precision highp float;
  in vec2 vUV;
  in vec4 vColor;
  out vec4 fragColor;

  uniform int uMode; // 0 = soft radial glow/dust, 1 = laser beam ribbon, 2 = star/spark

  void main() {
    vec2 c = vUV * 2.0 - 1.0;
    float alpha = 1.0;
    vec3 col = vColor.rgb;
    if (uMode == 0) {
      float r2 = dot(c, c);
      alpha = exp(-r2 * 4.2) * smoothstep(1.0, 0.15, sqrt(r2));
    } else if (uMode == 1) {
      // Laser ribbon: intense core along center of vUV.y, soft outer bloom
      float d = abs(c.y);
      float core = exp(-d * d * 24.0);
      float halo = exp(-d * d * 3.8) * 0.55;
      col = mix(vColor.rgb, vec3(1.0), core * 0.75);
      alpha = clamp(core + halo, 0.0, 1.0);
    } else {
      float r = length(c);
      float crossFlare = exp(-abs(c.x) * 9.0) * exp(-abs(c.y) * 2.2) + exp(-abs(c.y) * 9.0) * exp(-abs(c.x) * 2.2);
      alpha = clamp(exp(-r * r * 7.0) + crossFlare * 0.5, 0.0, 1.0);
    }
    fragColor = vec4(col * alpha * vColor.a, alpha * vColor.a);
  }`;

  // -------------------------------------------------------------------------
  // 4. FULLSCREEN POST-PROCESSING (BLOOM EXTRACT, GAUSSIAN BLUR, ACES COMPOSITE)
  // -------------------------------------------------------------------------
  Shaders.QUAD_VS = `#version 300 es
  precision highp float;
  out vec2 vUV;
  void main() {
    // Fullscreen triangle without VBO
    vec2 pos = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    vUV = pos;
    gl_Position = vec4(pos * 2.0 - 1.0, 0.0, 1.0);
  }`;

  Shaders.BRIGHT_FS = `#version 300 es
  precision highp float;
  in vec2 vUV;
  out vec4 fragColor;
  uniform sampler2D uScene;
  uniform float uThreshold;
  void main() {
    vec3 c = texture(uScene, vUV).rgb;
    float luma = dot(c, vec3(0.2126, 0.7152, 0.0722));
    float soft = smoothstep(uThreshold * 0.75, uThreshold * 1.4, luma);
    fragColor = vec4(c * soft, 1.0);
  }`;

  Shaders.BLUR_FS = `#version 300 es
  precision highp float;
  in vec2 vUV;
  out vec4 fragColor;
  uniform sampler2D uTex;
  uniform vec2 uDir;
  void main() {
    vec2 texel = uDir / vec2(textureSize(uTex, 0));
    float w[5] = float[](0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216);
    vec3 sum = texture(uTex, vUV).rgb * w[0];
    for (int i = 1; i < 5; i++) {
      vec2 off = texel * float(i) * 1.4;
      sum += texture(uTex, vUV + off).rgb * w[i];
      sum += texture(uTex, vUV - off).rgb * w[i];
    }
    fragColor = vec4(sum, 1.0);
  }`;

  Shaders.COMPOSITE_FS = `#version 300 es
  precision highp float;
  in vec2 vUV;
  out vec4 fragColor;

  uniform sampler2D uScene;
  uniform sampler2D uBloom;
  uniform float uBloomStrength;
  uniform float uExposure;
  uniform float uTime;
  uniform float uUVMode;
  uniform float uFade;        // 0 = normal, 1 = black screen

  vec3 acesToneMap(vec3 x) {
    const float a = 2.51;
    const float b = 0.03;
    const float c = 2.43;
    const float d = 0.59;
    const float e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
  }

  float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
  }

  void main() {
    vec2 uv = vUV;
    vec3 scene;
    if (uUVMode > 0.05) {
      // Subtle lens chromatic fringe when UV filter active
      vec2 off = (uv - 0.5) * 0.003 * uUVMode;
      scene.r = texture(uScene, uv + off).r;
      scene.g = texture(uScene, uv).g;
      scene.b = texture(uScene, uv - off).b;
    } else {
      scene = texture(uScene, uv).rgb;
    }
    vec3 bloom = texture(uBloom, uv).rgb;
    vec3 col = (scene + bloom * uBloomStrength) * uExposure;

    // ACES Filmic Tone Mapping
    col = acesToneMap(col);

    // Subtle filmic S-curve & gamma
    col = pow(col, vec3(1.0 / 2.2));

    // Cinematic Vignette
    vec2 vig = (uv - 0.5) * vec2(1.15, 1.05);
    float v = 1.0 - dot(vig, vig) * 0.42;
    col *= clamp(v, 0.52, 1.0);

    // Subtle UV violet edge tint
    if (uUVMode > 0.05) {
      float edge = smoothstep(0.25, 0.78, length(uv - 0.5));
      col += vec3(0.08, 0.02, 0.18) * edge * uUVMode;
    }

    // Subtle analog film grain
    float grain = (hash(uv * 913.7 + fract(uTime * 17.3)) - 0.5) * 0.018;
    col += grain;

    // Level transition fade
    col *= (1.0 - clamp(uFade, 0.0, 1.0));

    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
  }`;

  global.Shaders = Shaders;
})(typeof window !== 'undefined' ? window : globalThis);
