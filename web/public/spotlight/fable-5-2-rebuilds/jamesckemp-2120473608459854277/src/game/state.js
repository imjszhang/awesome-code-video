// ESCAPE 2: THE MERIDIAN SANCTUM — Game State, Inventory, Journal & Progressive Hint Engine
(function (global) {
  'use strict';

  const SAVE_KEY = 'escape2_meridian_save_v1';

  const ITEM_CATALOG = {
    // Level 1: The Horologist's Study
    desk_key: {
      id: 'desk_key',
      name: 'Small Brass Key',
      icon: '🗝️',
      desc: 'Taped beneath Dr. Vance\'s oak writing desk. Fits a small cabinet lock.',
      uvSecret: null,
    },
    winding_key: {
      id: 'winding_key',
      name: 'Clock Winding Key',
      icon: '🔑',
      desc: 'Heavy double-wing brass key stamped "MERIDIAN REGULATOR". Winds the Grandfather Clock.',
      uvSecret: 'Engraved inside the bow under UV: "SET X : XXV"',
    },
    uv_lens: {
      id: 'uv_lens',
      name: '365nm UV Blacklight Lens',
      icon: '🔦',
      desc: 'Precision optical filter attached to your torch. Press [U] anytime to reveal hidden UV phosphor ink!',
      uvSecret: 'Emits 365nm ultraviolet excitation beam.',
    },
    gear_brass: {
      id: 'gear_brass',
      name: 'Clockwork Brass Gear',
      icon: '⚙️',
      desc: 'A precision 12-tooth escapement cog retrieved from the Grandfather Clock compartment.',
      uvSecret: 'UV PHOSPHOR STAMP ON HUB:  ⚙ = 4   (SAFE DIGIT III)',
    },
    escapement_crest: {
      id: 'escapement_crest',
      name: 'Escapement Medallion',
      icon: '🏅',
      desc: 'Heavy gilded Meridian crest retrieved from the hidden wall safe. Fits the Study exit door.',
      uvSecret: 'Inscribed: "ALIGN ALL THREE ARROWS NORTH"',
    },

    // Level 2: The Cryo-Optics Laboratory
    fuse_drawer: {
      id: 'fuse_drawer',
      name: '6V Ceramic Fuse',
      icon: '⚡',
      desc: 'Precision laboratory voltage cartridge (+6V). Found inside the stainless steel bench drawer.',
      uvSecret: null,
    },
    fuse_hood: {
      id: 'fuse_hood',
      name: '8V High-Load Fuse',
      icon: '🔋',
      desc: 'Heavy-duty bus cartridge (+8V). Recovered from inside the chemical fume hood.',
      uvSecret: null,
    },
    mirror_prism: {
      id: 'mirror_prism',
      name: 'Dichroic Mirror Assembly',
      icon: '🪞',
      desc: 'Optical-grade broadband reflector recovered from the thawed Cryo Pod. Mounts onto Pedestal #4.',
      uvSecret: 'Reflects Ruby & Cyan-Resonance beams at 99.8% efficiency.',
    },

    // Level 3: The Celestial Observatory Vault
    solar_orb: {
      id: 'solar_orb',
      name: 'Solar Core Sphere',
      icon: '☀️',
      desc: 'Gilded brass sphere humming with harmonic warmth. Released by the Celestial Organ Pipes.',
      uvSecret: 'Inscribed: "PLACE AT THE HEART OF THE ORRERY"',
    },
    lunar_ring: {
      id: 'lunar_ring',
      name: 'Lunar Astrolabe Ring',
      icon: '🌙',
      desc: 'Engraved silvered orbital ring unlocked by balancing the Alchemical Weight Scale.',
      uvSecret: 'Outer ring moves Inner ring by +60° per step.',
    },

    // Level 4: The Sub-Level Core
    mag_key: {
      id: 'mag_key',
      name: 'Magnetic Override Key',
      icon: '🧲',
      desc: 'Heavy cobalt-steel master key released from the Emergency Tool Locker after stabilizing coolant pressure.',
      uvSecret: 'Inserts into the Central Override Console.',
    },
    logic_chip: {
      id: 'logic_chip',
      name: 'Logic Patch Module',
      icon: '💾',
      desc: 'Vance 1968 solid-state relay module required to unlock the Chronometer Master Sequence console.',
      uvSecret: 'UV Etching: "D1=2×D4, D2+D3=8, D3-D1=3, SUM=14"',
    },
  };

  class GameState {
    constructor() {
      this.resetAll(false);
    }

    resetAll(clearStorage = true) {
      this.level = 1;
      this.unlockedLevel = 1;
      this.explorerMode = false;
      this.flags = {};
      this.inventory = [];
      this.selectedItem = null;
      this.journal = [];
      this.flashlightOn = true;
      this.uvMode = false;
      this.hasUV = false;

      // Stats
      this.elapsedSeconds = 0;
      this.hintsUsed = 0;
      this.puzzlesSolved = 0;
      this.hintTiers = {}; // puzzleKey -> 0..3

      // Settings
      this.settings = {
        sensitivity: 1.0,
        volume: 0.65,
        muted: false,
        quality: 'high',
        fov: 66,
        invertY: false,
      };

      if (clearStorage) {
        try { localStorage.removeItem(SAVE_KEY); } catch (_) {}
      }
    }

    initLevel(levelNum, keepStats = true) {
      this.level = levelNum;
      if (levelNum > this.unlockedLevel) this.unlockedLevel = levelNum;
      this.inventory = [];
      this.selectedItem = null;
      // UV lens is kept as permanent equipment from Level 2 onwards
      if (levelNum >= 2) {
        this.hasUV = true;
      } else {
        this.hasUV = !!this.flags.l1_hasUV;
      }
      this.uvMode = false;
      this.flashlightOn = true;
      if (!keepStats) {
        this.elapsedSeconds = 0;
        this.hintsUsed = 0;
        this.puzzlesSolved = 0;
      }
      this.save();
    }

    setFlag(key, value = true) {
      const was = this.flags[key];
      this.flags[key] = value;
      if (key === 'l1_hasUV' && value) this.hasUV = true;
      if (!was && value && key.endsWith('_solved')) {
        this.puzzlesSolved++;
      }
      this.save();
    }

    hasFlag(key) {
      return !!this.flags[key];
    }

    addItem(itemId) {
      if (!ITEM_CATALOG[itemId]) return false;
      if (itemId === 'uv_lens') {
        this.hasUV = true;
        this.setFlag('l1_hasUV', true);
      }
      if (!this.inventory.includes(itemId)) {
        this.inventory.push(itemId);
        if (!this.selectedItem) this.selectedItem = itemId;
        this.save();
        return true;
      }
      return false;
    }

    hasItem(itemId) {
      return this.inventory.includes(itemId);
    }

    removeItem(itemId) {
      const idx = this.inventory.indexOf(itemId);
      if (idx >= 0) {
        this.inventory.splice(idx, 1);
        if (this.selectedItem === itemId) {
          this.selectedItem = this.inventory[0] || null;
        }
        this.save();
      }
    }

    getItemDef(itemId) {
      return ITEM_CATALOG[itemId] || null;
    }

    addClue(id, title, body) {
      if (this.journal.some((c) => c.id === id)) return false;
      this.journal.push({ id, level: this.level, title, body });
      this.save();
      return true;
    }

    save() {
      try {
        const payload = {
          level: this.level,
          unlockedLevel: this.unlockedLevel,
          explorerMode: this.explorerMode,
          flags: this.flags,
          inventory: this.inventory,
          journal: this.journal,
          hasUV: this.hasUV,
          elapsedSeconds: this.elapsedSeconds,
          hintsUsed: this.hintsUsed,
          puzzlesSolved: this.puzzlesSolved,
          settings: this.settings,
        };
        localStorage.setItem(SAVE_KEY, JSON.stringify(payload));
      } catch (_) {}
    }

    load() {
      try {
        const raw = localStorage.getItem(SAVE_KEY);
        if (!raw) return false;
        const d = JSON.parse(raw);
        if (!d || typeof d.level !== 'number') return false;
        this.level = d.level;
        this.unlockedLevel = d.unlockedLevel || d.level;
        this.explorerMode = !!d.explorerMode;
        this.flags = d.flags || {};
        this.inventory = d.inventory || [];
        this.selectedItem = this.inventory[0] || null;
        this.journal = d.journal || [];
        this.hasUV = !!d.hasUV || this.level >= 2;
        this.elapsedSeconds = d.elapsedSeconds || 0;
        this.hintsUsed = d.hintsUsed || 0;
        this.puzzlesSolved = d.puzzlesSolved || 0;
        if (d.settings) Object.assign(this.settings, d.settings);
        return true;
      } catch (_) {
        return false;
      }
    }

    hasSave() {
      try { return !!localStorage.getItem(SAVE_KEY); } catch (_) { return false; }
    }

    // Dynamic, progressive 3-tier hint engine tailored to exact current state
    getNextHint() {
      const f = this.flags;
      let key = 'generic';
      let tiers = [
        'Explore the chamber carefully and inspect highlighted mechanisms.',
        'Try sweeping your 365nm UV Blacklight [U] across walls, plaques, and notes.',
        'Check your Journal [J] for all clues discovered so far.',
      ];

      if (this.level === 1) {
        if (!f.l1_cabinet_open) {
          key = 'l1_cabinet';
          tiers = [
            'Something small and metallic may be hidden out of normal eye-level near the oak writing desk.',
            'Crouch [C] or inspect the underside of the oak desk to find a taped Brass Key, then use it on the Side Cabinet.',
            'Click the Brass Key under the writing desk, then click the Side Cabinet next to the fireplace to retrieve the UV Lens and Winding Key.',
          ];
        } else if (!f.l1_clock_solved) {
          key = 'l1_clock';
          tiers = [
            'The Grandfather Clock needs both its Winding Key and the exact "Moment of Silence" time.',
            'Read the Hearth Mantle Plaque for the Hour (X = 10) and click the Banker\'s Lamp on the desk to illuminate the Sundial shadow (25 minutes).',
            'Open the Grandfather Clock, wind it with the Winding Key, set the time to 10:25, and pull the chime cord.',
          ];
        } else if (!f.l1_safe_solved) {
          key = 'l1_safe';
          tiers = [
            'Activate your 365nm UV Blacklight [U] and inspect the paintings, fireplace plaque, desk blotter, and the Brass Gear in your inventory!',
            'Swing open the center Eclipse painting to access the hidden Wall Safe. The UV blotter gives the symbol order: ☀ ☾ ⚙ ⌛.',
            'The four UV clues yield ☀=3 (Dawn painting), ☾=8 (Nocturne painting), ⚙=4 (inspect Brass Gear under UV), ⌛=6 (Fireplace plaque). Enter 3-8-4-6 on the Wall Safe!',
          ];
        } else if (!f.l1_door_solved) {
          key = 'l1_door';
          tiers = [
            'Take the Brass Gear and Escapement Medallion to the heavy oak Exit Door.',
            'Insert both pieces into the Escapement Lock, then rotate the 3 coupled gears until all golden pointers face straight up (12 o\'clock).',
            'Click Gear C to adjust it independently, or turn Gears A and B until all three pointers point straight UP (0°).',
          ];
        } else {
          key = 'l1_exit';
          tiers = ['The Study Exit Door is open! Walk through or click the illuminated doorway to descend to the Cryo-Optics Lab.'];
        }
      } else if (this.level === 2) {
        if (!f.l2_power_solved) {
          key = 'l2_power';
          tiers = [
            'Power is offline. Search the lab bench drawer and the sliding fume hood for missing voltage fuses, then inspect the High-Voltage Junction Box.',
            'Check the whiteboard for exact rail targets: Terminal = 12V, Laser = 18V, Cryo = 10V. Socket the +6V and +8V fuses and flip the rail switches.',
            'In the Junction Box: Socket both 6V & 8V fuses, then set Terminal = 2V+4V+6V (12V), Laser = 4V+6V+8V (18V), and Cryo = 2V+8V (10V) — no bus exceeds 2/2 load!',
          ];
        } else if (!f.l2_cryo_solved) {
          key = 'l2_cryo';
          tiers = [
            'The Cryo Pod holds a missing optical mirror. Use the powered VANCE-OS CRT Terminal and look at the glowing sample vials and whiteboard.',
            'Shine your UV Light [U] on the Whiteboard and order the 4 colored vials on the lab bench from shortest to longest wavelength (Blue 450nm → Green 530nm → Yellow 590nm → Red 650nm).',
            'On the CRT Terminal, enter the Cryo Override code 2749 to thaw the Cryo Pod and collect the Dichroic Mirror Assembly.',
          ];
        } else if (!f.l2_laser_solved) {
          key = 'l2_laser';
          tiers = [
            'Mount the Dichroic Mirror onto the empty Pedestal #4, then rotate the mirror pedestals in 3D to steer the laser beam.',
            'The Ruby Laser must bounce across the room and pass THROUGH the glowing Cyan Filter Lens so it converts into a Magenta Resonance Beam before hitting the Blast Door Receptor!',
            'Rotate Pedestal #1 to bounce East toward #2, #2 South toward #3, #3 West through the Cyan Filter toward #4, and #4 North straight into the Receptor!',
          ];
        } else {
          key = 'l2_exit';
          tiers = ['The Hydraulic Blast Door is unsealed! Step through into the Celestial Observatory Vault.'];
        }
      } else if (this.level === 3) {
        if (!f.l3_pipes_solved) {
          key = 'l3_pipes';
          tiers = [
            'Examine the five tall brass Organ Pipes along the East wall and shine your UV Light [U] on the carved marble frieze above them.',
            'The UV frieze reveals the Celestial Chord: I – V – III – IV (pipes C, A, E, G).',
            'Open the Organ Pipes console and press pipes 1 (C), 5 (A), 3 (E), 4 (G) in order to release the Solar Core Sphere.',
          ];
        } else if (!f.l3_scale_solved) {
          key = 'l3_scale';
          tiers = [
            'On the West plinth sits an Alchemical Balance Scale with 4 metallic spheres.',
            'Weigh pairs of spheres on the Left and Right pans to deduce their exact weight order from Lightest to Heaviest.',
            'Place the spheres into the plinth sockets from Lightest to Heaviest: Silver → Bronze → Iron → Lead to unlock the Lunar Astrolabe Ring.',
          ];
        } else if (!f.l3_orrery_solved) {
          key = 'l3_orrery';
          tiers = [
            'Look through the Brass Refractor Telescope to observe the Azimuth bearings of Draco, Lyra, and Cygnus, then take the Solar Orb and Lunar Ring to the Central Orrery.',
            'Telescope bearings: Inner Ring (Draco) = 0° N, Middle Ring (Lyra) = 240° SW, Outer Ring (Cygnus) = 120° SE. Remember: turning Outer also shifts Inner by +60°!',
            'Align Outer to 120° FIRST, then Middle to 240°, then adjust Inner independently to 0°!',
          ];
        } else {
          key = 'l3_exit';
          tiers = ['The Gilded Observatory Vault is open! Proceed through the grand archway to the Sub-Level Core.'];
        }
      } else if (this.level === 4) {
        if (!f.l4_valves_solved) {
          key = 'l4_valves';
          tiers = [
            'The Coolant Pressure Manifold on the West bulkhead must be stabilized to release Hydraulic Lock #1 and open the Tool Locker.',
            'Each cast-iron valve adjusts multiple gauges at once. Target exact equilibrium: Gauge A = 5, Gauge B = 5, Gauge C = 5 BAR.',
            'Set Valve 1 = 2, Valve 2 = 1, Valve 3 = 2, Valve 4 = 1 (each valve ranges 0–3) to lock all three gauges at 5.0 BAR!',
          ];
        } else if (!f.l4_conduit_solved) {
          key = 'l4_conduit';
          tiers = [
            'Inspect the East Server Conduit Matrix to route power to Hydraulic Lock #2.',
            'Turn on UV Light inside the panel to spot the two RED FAULT tiles you must route AROUND while connecting Input (left) to BOTH Core (top) and Lock #2 (right)!',
            'Rotate the corner and T-junction fiber conduits so bright cyan energy flows unbroken from the left Source to both outputs without touching the shorted fault nodes.',
          ];
        } else if (!f.l4_master_solved) {
          key = 'l4_master';
          tiers = [
            'Insert the Magnetic Key and Logic Patch Chip into the Central Override Console and read the engraved equation plate beside the Core.',
            'Solve the 4 distinct digits (1–8): D1 = 2×D4, D2 + D3 = 8, D3 − D1 = 3, and D1 + D2 + D3 + D4 = 14 (UV confirms D2 = 1).',
            'The unique solution is 4 - 1 - 7 - 2. Enter 4-1-7-2 on the Master Override Console to release Lock #3!',
          ];
        } else {
          key = 'l4_exit';
          tiers = ['All three Hydraulic Locks are disengaged! Approach the blazing daylight at the Surface Blast Hatch to escape!'];
        }
      }

      const tierIdx = Math.min((this.hintTiers[key] || 0), tiers.length - 1);
      this.hintTiers[key] = Math.min(tierIdx + 1, tiers.length - 1);
      this.hintsUsed++;
      this.save();
      return {
        tier: tierIdx + 1,
        maxTier: tiers.length,
        text: tiers[tierIdx],
      };
    }

    getRank() {
      const score = 100 - this.hintsUsed * 6 - Math.max(0, Math.floor((this.elapsedSeconds - 600) / 60)) * 2;
      if (score >= 90) return 'S — MASTER ARCHITECT';
      if (score >= 76) return 'A — MERIDIAN SAVANT';
      if (score >= 60) return 'B — KEEN INVESTIGATOR';
      return 'C — SURVIVOR';
    }
  }

  global.ITEM_CATALOG = ITEM_CATALOG;
  global.GameState = GameState;
})(typeof window !== 'undefined' ? window : globalThis);
