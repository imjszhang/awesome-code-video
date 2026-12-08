// ESCAPE 2: THE MERIDIAN SANCTUM — Shared Diegetic Close-Up Puzzle Modal System
(function (global) {
  'use strict';

  const PuzzleUI = {
    isOpen: false,
    _cleanup: null,
    _onCloseCb: null,

    open({ title, subtitle = '', allowUV = false, bodyHTML = '', onMount = null, onClose = null, wide = false }) {
      this.close(true);
      const overlay = document.getElementById('puzzle-modal');
      const card = overlay.querySelector('.puzzle-card');
      const titleEl = document.getElementById('puzzle-title');
      const subEl = document.getElementById('puzzle-subtitle');
      const bodyEl = document.getElementById('puzzle-body');
      const uvBtn = document.getElementById('puzzle-uv-toggle');

      card.classList.toggle('wide', !!wide);
      titleEl.textContent = title;
      subEl.textContent = subtitle;
      bodyEl.innerHTML = bodyHTML;
      overlay.classList.remove('hidden', 'uv-active');

      const state = global.EscapeApp ? global.EscapeApp.state : null;
      const canUV = allowUV && state && state.hasUV;
      uvBtn.classList.toggle('hidden', !canUV);
      if (canUV && state.uvMode) {
        overlay.classList.add('uv-active');
        uvBtn.classList.add('active');
        uvBtn.textContent = 'UV 365nm: ON';
      } else {
        uvBtn.classList.remove('active');
        uvBtn.textContent = 'UV 365nm: OFF';
      }

      uvBtn.onclick = () => {
        const active = overlay.classList.toggle('uv-active');
        uvBtn.classList.toggle('active', active);
        uvBtn.textContent = active ? 'UV 365nm: ON' : 'UV 365nm: OFF';
        if (state) state.uvMode = active;
        if (global.EscapeApp) {
          global.EscapeApp.sound.playClick(1.45);
          global.EscapeApp.updateHUD();
        }
      };

      this.isOpen = true;
      this._onCloseCb = onClose;
      if (global.EscapeApp) global.EscapeApp.controller.setEnabled(false);

      if (onMount) {
        const clean = onMount(bodyEl, overlay);
        if (typeof clean === 'function') this._cleanup = clean;
      }
    },

    close(silent = false) {
      if (!this.isOpen) return;
      const overlay = document.getElementById('puzzle-modal');
      overlay.classList.add('hidden');
      overlay.classList.remove('uv-active');
      if (this._cleanup) {
        try { this._cleanup(); } catch (_) {}
        this._cleanup = null;
      }
      this.isOpen = false;
      const cb = this._onCloseCb;
      this._onCloseCb = null;
      if (cb) cb();
      if (!silent && global.EscapeApp && !global.EscapeApp.menuOpen) {
        global.EscapeApp.controller.setEnabled(true);
      }
    },

    toast(msg, tone = 'info', duration = 3600) {
      const box = document.getElementById('toast-container');
      if (!box) return;
      const el = document.createElement('div');
      el.className = `toast toast-${tone}`;
      el.textContent = msg;
      box.appendChild(el);
      requestAnimationFrame(() => el.classList.add('show'));
      setTimeout(() => {
        el.classList.remove('show');
        setTimeout(() => el.remove(), 350);
      }, duration);
    },
  };

  global.PuzzleUI = PuzzleUI;
})(typeof window !== 'undefined' ? window : globalThis);
