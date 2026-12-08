/* ==========================================================================
   PRISMA — Main Application Orchestrator
   Wires together all interactive ateliers, scroll telemetry, custom optical
   reticle, soundscape controls, quality toggles, and keyboard shortcuts.
   ========================================================================== */

(function () {
  'use strict';

  function initOpticalCursor() {
    const cursor = document.getElementById('optical-cursor');
    if (!cursor) return;
    if (window.matchMedia && window.matchMedia('(hover: none), (pointer: coarse)').matches) return;

    let tx = -100, ty = -100;
    let cx = -100, cy = -100;
    let visible = false;

    window.addEventListener('pointermove', (e) => {
      tx = e.clientX;
      ty = e.clientY;
      if (!visible) {
        visible = true;
        cx = tx;
        cy = ty;
        cursor.classList.add('is-visible');
      }
      const interactive = e.target && e.target.closest('a, button, input, .facet-card, canvas');
      cursor.classList.toggle('is-active', Boolean(interactive));
    }, { passive: true });

    document.addEventListener('mouseleave', () => {
      visible = false;
      cursor.classList.remove('is-visible');
    });

    const animate = () => {
      requestAnimationFrame(animate);
      if (!visible) return;
      cx += (tx - cx) * 0.22;
      cy += (ty - cy) * 0.22;
      cursor.style.transform = `translate3d(${cx.toFixed(1)}px, ${cy.toFixed(1)}px, 0)`;
    };
    requestAnimationFrame(animate);
  }

  function initScrollChoreography() {
    const topbar = document.getElementById('topbar');
    const beamFill = document.getElementById('scroll-beam-fill');
    const navLinks = Array.from(document.querySelectorAll('.nav__link[data-section]'));
    const sections = navLinks
      .map((link) => document.getElementById(link.dataset.section))
      .filter(Boolean);

    const revealEls = Array.from(document.querySelectorAll('.reveal'));
    const checkReveals = () => {
      const vh = window.innerHeight || 900;
      for (let i = 0; i < revealEls.length; i++) {
        const el = revealEls[i];
        if (el.classList.contains('is-revealed')) continue;
        const rect = el.getBoundingClientRect();
        if (rect.top < vh + 120 && rect.bottom > -120) {
          el.classList.add('is-revealed');
        }
      }
    };

    const onScroll = () => {
      const scrollY = window.scrollY || window.pageYOffset;
      const docH = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const pct = Math.max(0, Math.min(100, (scrollY / docH) * 100));

      if (topbar) topbar.classList.toggle('is-scrolled', scrollY > 24);
      if (beamFill) beamFill.style.width = `${pct.toFixed(2)}%`;

      // Highlight active navigation section
      let currentId = sections[0] ? sections[0].id : 'hero';
      const probe = scrollY + window.innerHeight * 0.34;
      for (let i = 0; i < sections.length; i++) {
        if (sections[i].offsetTop <= probe) {
          currentId = sections[i].id;
        }
      }
      navLinks.forEach((link) => {
        link.classList.toggle('is-active', link.dataset.section === currentId);
      });
      checkReveals();
    };

    // Smooth scroll on intentional in-page anchor clicks
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
      anchor.addEventListener('click', (e) => {
        const id = anchor.getAttribute('href').slice(1);
        if (!id) return;
        const target = document.getElementById(id);
        if (!target) return;
        e.preventDefault();
        target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
        if (history.replaceState) history.replaceState(null, '', `#${id}`);
      });
    });

    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('hashchange', onScroll);

    // Smooth staggered section reveals with guaranteed visibility safety
    if ('IntersectionObserver' in window && !reduced) {
      document.documentElement.classList.add('js-reveal-ready');
      const obs = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add('is-revealed');
              obs.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.02, rootMargin: '120px 0px -10px 0px' }
      );
      revealEls.forEach((el) => obs.observe(el));
    }

    onScroll();
    // Re-check after initial hash jump layout settles
    setTimeout(onScroll, 120);
  }

  function initGlobalControls() {
    const topAudioBtn = document.getElementById('btn-audio-toggle');
    const topAudioLbl = document.getElementById('audio-toggle-label');
    const heroAudioBtn = document.getElementById('btn-hero-audio');
    const heroAudioLbl = document.getElementById('hero-audio-label');

    const syncAudioUI = (active) => {
      if (topAudioBtn) topAudioBtn.setAttribute('aria-pressed', String(active));
      if (topAudioLbl) topAudioLbl.textContent = active ? 'Sound On' : 'Sound Off';
      if (heroAudioLbl) heroAudioLbl.textContent = active ? 'Resonance Active' : 'Awaken Resonance';
    };

    if (window.PRISMA.audio) {
      window.PRISMA.audio.onChange(syncAudioUI);
    }

    const toggleSound = () => {
      if (window.PRISMA.audio) {
        window.PRISMA.audio.toggleAmbient();
      }
    };

    if (topAudioBtn) topAudioBtn.addEventListener('click', toggleSound);
    if (heroAudioBtn) heroAudioBtn.addEventListener('click', toggleSound);

    // Visual Fidelity Toggle (Ultra / Balanced)
    const qualityBtn = document.getElementById('btn-quality-toggle');
    const qualityLbl = document.getElementById('quality-label');
    let quality = 'ultra';
    if (qualityBtn) {
      qualityBtn.addEventListener('click', () => {
        quality = quality === 'ultra' ? 'balanced' : 'ultra';
        document.body.dataset.quality = quality;
        if (qualityLbl) qualityLbl.textContent = quality === 'ultra' ? 'Ultra' : 'Balanced';
        if (window.PRISMA.hero) window.PRISMA.hero.setQuality(quality);
      });
    }

    // Global Keyboard Shortcuts
    window.addEventListener('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = document.activeElement ? document.activeElement.tagName : '';
      if (tag === 'INPUT' || tag === 'TEXTAREA') return;

      if (e.key === 'Escape' && window.PRISMA.vault) {
        window.PRISMA.vault.closeModal();
        return;
      }

      const modal = document.getElementById('specimen-modal');
      if (modal && !modal.hidden) return;

      if (e.key === 'm' || e.key === 'M') {
        toggleSound();
      } else if (e.key >= '1' && e.key <= '4' && window.PRISMA.hero) {
        window.PRISMA.hero.setCut(parseInt(e.key, 10) - 1);
      }
    });
  }

  function boot() {
    if (window.PRISMA.initHero) window.PRISMA.initHero();
    if (window.PRISMA.initOptics) window.PRISMA.initOptics();
    if (window.PRISMA.initVault) window.PRISMA.initVault();
    if (window.PRISMA.initLoom) window.PRISMA.initLoom();
    if (window.PRISMA.initHarp) window.PRISMA.initHarp();

    initOpticalCursor();
    initScrollChoreography();
    initGlobalControls();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
