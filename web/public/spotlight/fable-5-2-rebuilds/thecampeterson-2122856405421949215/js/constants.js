(function () {
  'use strict';

  const UOL = (window.UpOverLava = window.UpOverLava || {});

  // Virtual logical playfield dimensions (scaled smoothly to any viewport)
  UOL.WORLD = {
    WIDTH: 1200,
    HEIGHT: 750,
    CEILING_Y: 54,
    LAVA_BASE_Y: 642,
    HOUSE_MIN_X: 95,
    HOUSE_MAX_X: 1105,
    START_X: 430,
    START_Y: 350,
  };

  // Physics tuning — tuned for snappy, buoyant, fast-paced arcade feel
  UOL.PHYSICS = {
    GRAVITY: 610,              // Base downward pull on the house (px/s^2)
    LIFT_PER_BALLOON: 41,      // Upward force per regular balloon (modulated by altitude)
    GOLD_LIFT_MULT: 1.75,      // Golden balloon extra lift
    MAX_BALLOONS: 26,
    START_BALLOONS: 15,
    MIN_SAFE_BALLOONS: 4,

    // Vertical velocity bounds & damping
    MAX_VY_UP: -380,
    MAX_VY_DOWN: 440,
    AIR_DRAG_Y: 2.15,

    // Horizontal steering
    MOVE_ACCEL: 2150,
    MAX_VX: 455,
    AIR_DRAG_X: 4.8,

    // Helium pump / inflate
    HELIUM_MAX: 100,
    HELIUM_COST: 26,
    HELIUM_REGEN_BASE: 17,     // Per second
    HELIUM_REGEN_SKIM: 32,     // Bonus regen while lava skimming
    HELIUM_REGEN_UPDRAFT: 55,  // Bonus regen inside updraft
    PUMP_IMPULSE: -175,        // Instant lift pop on inflate
    DRY_PUFF_IMPULSE: -72,     // Small flutter when out of helium
    PUMP_COOLDOWN: 0.16,

    // Furniture ballast drop
    MAX_FURNITURE: 3,
    FURNITURE_RELOAD_TIME: 4.2,
    FURNITURE_BOOST_VY: -235,  // Upward recoil when tossing heavy furniture!
    FURNITURE_DROP_VY: 640,    // Downward plummet velocity
    FURNITURE_COOLDOWN: 0.25,

    // Risk/reward thresholds
    LAVA_SKIM_DIST: 132,       // House bottom within this many px of lava
    CLOSE_CALL_PAD: 44,
    HOUSE_HIT_INVULN: 0.85,
  };

  // Curated Pixar-inspired balloon palette (vibrant, joyful contrast against volcanic sky)
  UOL.BALLOON_PALETTE = [
    { name: 'vermilion', base: '#ff4d5a', hi: '#ff9ca3', shade: '#b81d31' },
    { name: 'marigold',  base: '#ffc526', hi: '#fff099', shade: '#c77e00' },
    { name: 'cerulean',  base: '#2db7ff', hi: '#a3e4ff', shade: '#006eb3' },
    { name: 'mint',      base: '#2ee6a6', hi: '#b5ffdf', shade: '#0d9468' },
    { name: 'tangerine', base: '#ff7b29', hi: '#ffc699', shade: '#bd4200' },
    { name: 'lavender',  base: '#b66bff', hi: '#e5c4ff', shade: '#6f2dbd' },
    { name: 'rose',      base: '#ff5eb8', hi: '#ffb8e0', shade: '#b81d77' },
    { name: 'lime',      base: '#a6eb2f', hi: '#e3ffa6', shade: '#5c9400' },
  ];

  UOL.SPECIAL_BALLOONS = {
    gold:  { name: 'gold',  base: '#ffd84d', hi: '#fff9cc', shade: '#b87a00', glow: '#ffe066' },
    frost: { name: 'frost', base: '#7ef3ff', hi: '#ebffff', shade: '#1788a8', glow: '#8cf5ff' },
  };

  // Iconic Up-inspired household furniture pieces to jettison into the lava!
  UOL.FURNITURE_TYPES = [
    { id: 'armchair', name: 'Red Armchair',      radius: 26, color: '#c93438', accent: '#f0b865', score: 200 },
    { id: 'clock',    name: 'Grandfather Clock', radius: 27, color: '#7d4a27', accent: '#f7e5b7', score: 220 },
    { id: 'stove',    name: 'Cast-Iron Stove',   radius: 26, color: '#38414a', accent: '#ff8a3d', score: 230 },
    { id: 'tv',       name: 'Retro TV',          radius: 25, color: '#6b4e3d', accent: '#80e8dc', score: 210 },
    { id: 'gramo',    name: 'Gramophone',        radius: 25, color: '#8f5528', accent: '#ffd34f', score: 240 },
    { id: 'piano',    name: 'Upright Piano',     radius: 31, color: '#2e2226', accent: '#fff7e6', score: 300, heavy: true },
  ];

  // Escalating Volcanic Caldera Zones
  UOL.ZONES = [
    {
      index: 0,
      minDist: 0,
      name: 'CALDERA DAWN',
      subtitle: 'Ride the updrafts • Stay aloft!',
      skyTop: '#1c1538',
      skyMid: '#4c234d',
      skyLow: '#b53f34',
      mountainFar: '#2c1736',
      mountainMid: '#211026',
      lavaGlow: 'rgba(255, 110, 35, 0.42)',
      scrollSpeed: 155,
      lavaAmp: 9,
      lavaRise: 0,
      windMax: 22,
      spawnRate: 1.0,
    },
    {
      index: 1,
      minDist: 380,
      name: 'PYROCLASTIC GUSTS',
      subtitle: 'Watch for Lava Geysers & Ember Hawks!',
      skyTop: '#160d2b',
      skyMid: '#591b3a',
      skyLow: '#cf4121',
      mountainFar: '#271029',
      mountainMid: '#1a0a1d',
      lavaGlow: 'rgba(255, 92, 24, 0.5)',
      scrollSpeed: 195,
      lavaAmp: 13,
      lavaRise: 8,
      windMax: 65,
      spawnRate: 1.28,
    },
    {
      index: 2,
      minDist: 880,
      name: 'BRIMSTONE BARRAGE',
      subtitle: 'Meteors incoming • Drop furniture to smash!',
      skyTop: '#12081f',
      skyMid: '#4d1438',
      skyLow: '#d93518',
      mountainFar: '#210c21',
      mountainMid: '#160717',
      lavaGlow: 'rgba(255, 76, 18, 0.58)',
      scrollSpeed: 235,
      lavaAmp: 16,
      lavaRise: 16,
      windMax: 105,
      spawnRate: 1.56,
    },
    {
      index: 3,
      minDist: 1480,
      name: 'MAGMA MAELSTROM',
      subtitle: 'Maximum volcanic fury!',
      skyTop: '#0b0514',
      skyMid: '#3d0e28',
      skyLow: '#e82e0e',
      mountainFar: '#1a0814',
      mountainMid: '#11040c',
      lavaGlow: 'rgba(255, 62, 10, 0.68)',
      scrollSpeed: 278,
      lavaAmp: 21,
      lavaRise: 24,
      windMax: 140,
      spawnRate: 1.9,
    },
  ];

  // Utility math helpers
  UOL.clamp = function (v, min, max) {
    return v < min ? min : v > max ? max : v;
  };

  UOL.lerp = function (a, b, t) {
    return a + (b - a) * t;
  };

  UOL.rand = function (min, max) {
    return min + Math.random() * (max - min);
  };

  UOL.randInt = function (min, max) {
    return Math.floor(min + Math.random() * (max - min + 1));
  };

  UOL.pick = function (arr) {
    return arr[Math.floor(Math.random() * arr.length)];
  };

  UOL.hexToRgb = function (hex) {
    const clean = hex.replace('#', '');
    const n = parseInt(clean, 16);
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
  };

  UOL.lerpColor = function (hexA, hexB, t) {
    const a = UOL.hexToRgb(hexA);
    const b = UOL.hexToRgb(hexB);
    const r = Math.round(UOL.lerp(a.r, b.r, t));
    const g = Math.round(UOL.lerp(a.g, b.g, t));
    const bl = Math.round(UOL.lerp(a.b, b.b, t));
    return `rgb(${r}, ${g}, ${bl})`;
  };
})();
