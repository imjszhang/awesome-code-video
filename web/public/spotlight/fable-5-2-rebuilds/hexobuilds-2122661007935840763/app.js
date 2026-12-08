(function (global) {
  'use strict';

  const Cozy = (global.CozyCorner = global.CozyCorner || {});

  function eveningLabel(val) {
    if (val < 18) return 'Golden Hour';
    if (val < 52) return 'Amber Dusk';
    if (val < 86) return 'Blue Hour';
    return 'Candlelit Night';
  }

  function initApp() {
    const stage = document.getElementById('stage');
    const canvas = document.getElementById('scene-canvas');
    const tooltip = document.getElementById('scene-tooltip');
    const whisper = document.getElementById('reading-whisper');
    const whisperQuote = document.getElementById('whisper-quote');
    const whisperAuthor = document.getElementById('whisper-author');

    const slider = document.getElementById('evening-slider');
    const timeLabel = document.getElementById('time-label');
    const presetButtons = Array.from(document.querySelectorAll('.preset-btn'));

    const btnLamp = document.getElementById('btn-lamp');
    const btnCandle = document.getElementById('btn-candle');
    const btnRain = document.getElementById('btn-rain');
    const btnSound = document.getElementById('btn-sound');
    const btnZen = document.getElementById('btn-zen');
    const btnZenRestore = document.getElementById('zen-restore');

    const scene = new Cozy.ReadingCornerScene(canvas);
    const audio = new Cozy.CozyAudioEngine();

    // Optional query string support for preset testing (e.g. ?evening=70&rain=1&zen=1)
    const params = new URLSearchParams(window.location.search);
    if (params.has('evening')) {
      const v = Cozy.clamp(Number(params.get('evening')), 0, 100);
      if (!Number.isNaN(v)) {
        slider.value = String(v);
        scene.state.evening = v / 100;
        scene.setTargetEvening(v / 100);
      }
    }
    if (params.get('rain') === '1') {
      scene.state.rainOn = true;
      scene.state.rainLevel = 1;
    }
    if (params.get('lamp') === '0') {
      scene.state.lampOn = false;
      scene.state.lampLevel = 0;
    }
    if (params.get('candle') === '0') {
      scene.state.candleOn = false;
      scene.state.candleLevel = 0;
    }
    if (params.get('zen') === '1') {
      stage.classList.add('zen-mode');
    }

    let quoteIndex = 0;
    let quoteTimer = null;
    let idleTimer = null;

    function syncUI() {
      const val = Number(slider.value);
      timeLabel.textContent = eveningLabel(val);

      presetButtons.forEach((btn) => {
        const pv = Number(btn.dataset.preset);
        btn.classList.toggle('active', Math.abs(pv - val) <= 14);
      });

      btnLamp.classList.toggle('active', scene.state.lampOn);
      btnLamp.setAttribute('aria-pressed', String(scene.state.lampOn));

      btnCandle.classList.toggle('active', scene.state.candleOn);
      btnCandle.setAttribute('aria-pressed', String(scene.state.candleOn));

      btnRain.classList.toggle('active', scene.state.rainOn);
      btnRain.setAttribute('aria-pressed', String(scene.state.rainOn));

      btnSound.classList.toggle('active', audio.enabled);
      btnSound.setAttribute('aria-pressed', String(audio.enabled));
    }

    function showReadingWhisper() {
      const entry = Cozy.READING_QUOTES[quoteIndex % Cozy.READING_QUOTES.length];
      quoteIndex++;
      whisperQuote.textContent = entry.quote;
      whisperAuthor.textContent = entry.author;
      whisper.classList.add('visible');
      if (quoteTimer) clearTimeout(quoteTimer);
      quoteTimer = setTimeout(() => {
        whisper.classList.remove('visible');
      }, 6500);
    }

    function resetIdleTimer() {
      stage.classList.remove('ui-idle');
      if (idleTimer) clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        stage.classList.add('ui-idle');
      }, 6500);
    }

    function toggleZen() {
      stage.classList.toggle('zen-mode');
      const isZen = stage.classList.contains('zen-mode');
      btnZen.setAttribute('aria-pressed', String(isZen));
    }

    // Slider & Preset Controls
    slider.addEventListener('input', () => {
      const val = Number(slider.value);
      scene.setTargetEvening(val / 100);
      syncUI();
      resetIdleTimer();
    });

    presetButtons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const val = Number(btn.dataset.preset);
        slider.value = String(val);
        scene.setTargetEvening(val / 100);
        syncUI();
        resetIdleTimer();
      });
    });

    // Toggle Buttons
    btnLamp.addEventListener('click', () => {
      scene.toggleLamp();
      audio.playLampClick();
      syncUI();
      resetIdleTimer();
    });

    btnCandle.addEventListener('click', () => {
      scene.toggleCandle();
      audio.playCandlePuff();
      syncUI();
      resetIdleTimer();
    });

    btnRain.addEventListener('click', () => {
      const on = scene.toggleRain();
      audio.setRain(on);
      syncUI();
      resetIdleTimer();
    });

    btnSound.addEventListener('click', () => {
      audio.toggle();
      audio.setRain(scene.state.rainOn);
      syncUI();
      resetIdleTimer();
    });

    btnZen.addEventListener('click', toggleZen);
    btnZenRestore.addEventListener('click', toggleZen);

    // Direct Diegetic Scene Pointer Hover & Click Interactions
    canvas.addEventListener('pointermove', (e) => {
      const nx = (e.clientX / window.innerWidth) * 2 - 1;
      const ny = (e.clientY / window.innerHeight) * 2 - 1;
      scene.setPointerNormalized(nx, ny);
      resetIdleTimer();

      const hit = scene.hitTest(e.clientX, e.clientY);
      scene.hoveredHotspot = hit;
      if (hit && !stage.classList.contains('zen-mode')) {
        canvas.classList.add('interactive-hover');
        tooltip.textContent = hit.label;
        tooltip.style.left = `${e.clientX}px`;
        tooltip.style.top = `${e.clientY}px`;
        tooltip.classList.add('visible');
      } else {
        canvas.classList.toggle('interactive-hover', Boolean(hit));
        tooltip.classList.remove('visible');
      }
    });

    canvas.addEventListener('pointerleave', () => {
      scene.setPointerNormalized(0, 0);
      tooltip.classList.remove('visible');
      canvas.classList.remove('interactive-hover');
    });

    canvas.addEventListener('click', (e) => {
      const hit = scene.hitTest(e.clientX, e.clientY);
      if (!hit) return;
      resetIdleTimer();

      switch (hit.id) {
        case 'lamp':
          scene.toggleLamp();
          audio.playLampClick();
          syncUI();
          break;
        case 'candle':
          scene.toggleCandle();
          audio.playCandlePuff();
          syncUI();
          break;
        case 'book':
          scene.triggerPageTurn();
          audio.playPageTurn();
          showReadingWhisper();
          break;
        case 'mug':
          scene.triggerSteamBoost();
          audio.playCandlePuff();
          break;
        case 'cat':
          scene.triggerCatPet();
          audio.playCatPurr();
          break;
        case 'window': {
          const on = scene.toggleRain();
          audio.setRain(on);
          syncUI();
          break;
        }
      }
    });

    // Keyboard Shortcuts
    window.addEventListener('keydown', (e) => {
      if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) return;
      const key = e.key.toLowerCase();
      if (key === 'l') {
        scene.toggleLamp();
        audio.playLampClick();
        syncUI();
      } else if (key === 'c') {
        scene.toggleCandle();
        audio.playCandlePuff();
        syncUI();
      } else if (key === 'r') {
        const on = scene.toggleRain();
        audio.setRain(on);
        syncUI();
      } else if (key === 'm') {
        audio.toggle();
        audio.setRain(scene.state.rainOn);
        syncUI();
      } else if (key === 'h') {
        toggleZen();
      } else if (key === ' ') {
        e.preventDefault();
        scene.triggerPageTurn();
        audio.playPageTurn();
        showReadingWhisper();
      }
    });

    window.addEventListener('resize', () => scene.resize());

    // Expose clean API for inspection / scripting
    Cozy.instance = { scene, audio, showReadingWhisper, syncUI };

    syncUI();
    resetIdleTimer();

    // Render initial frame synchronously so first paint is immediate
    scene.update(0.016);
    scene.render();

    // Animation loop
    let last = performance.now();
    function frame(now) {
      const dt = (now - last) / 1000;
      last = now;
      scene.update(dt);
      scene.render();
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
  } else {
    initApp();
  }
})(window);
