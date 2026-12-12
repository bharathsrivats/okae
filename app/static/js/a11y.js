// v4.2.4 audit UX-CRIT — universal modal a11y wiring.
//
// Every `.overlay` and `.sidecar-modal` in the app is opened/closed by
// flipping its `hidden` attribute. Pre-fix, they had:
//   - No Escape-to-close
//   - No backdrop-click-to-close
//   - No focus trap (Tab escapes the modal)
//   - No return-focus on close
//
// Rather than wiring each overlay individually (and missing whichever one
// gets added next), we observe the DOM:
//   1. Track focus before any overlay opens
//   2. On Escape: close the topmost open overlay
//   3. On backdrop click (target === overlay element): close it
//   4. While open: trap Tab cycling within the overlay
//   5. On close: restore focus to whatever had it before open
//
// "Close" = set `el.hidden = true`. Same convention every existing close
// button uses, so existing code paths just work.

(function () {
  if (typeof document === "undefined") return;
  if (window.__okae_a11y_wired) return;
  window.__okae_a11y_wired = true;

  const FOCUSABLE = [
    'a[href]', 'button:not([disabled])', 'textarea:not([disabled])',
    'input:not([disabled]):not([type="hidden"])', 'select:not([disabled])',
    '[tabindex]:not([tabindex="-1"])',
  ].join(',');

  const isOpenModal = (el) =>
    el && (el.classList.contains("overlay") ||
           el.classList.contains("sidecar-modal")) &&
    !el.hidden;

  function topmostOpenModal() {
    // Iterate in reverse z-stacking; .sidecar-modal layers above .overlay
    // in our CSS, so prefer it first if both are open.
    const all = document.querySelectorAll(".sidecar-modal:not([hidden]), .overlay:not([hidden])");
    return all.length ? all[all.length - 1] : null;
  }

  function focusables(modal) {
    return Array.from(modal.querySelectorAll(FOCUSABLE))
      .filter(el => el.offsetParent !== null);
  }

  // Track the element focused before each overlay opened.
  // Map: overlayEl → previously focused element
  const lastFocus = new WeakMap();

  function onModalOpened(modal) {
    if (lastFocus.has(modal)) return;        // already wired this open
    lastFocus.set(modal, document.activeElement);
    // Move focus to the first focusable, or the modal itself.
    const list = focusables(modal);
    setTimeout(() => {
      if (list.length) list[0].focus();
      else { modal.tabIndex = -1; modal.focus(); }
    }, 0);
  }

  function onModalClosed(modal) {
    const prev = lastFocus.get(modal);
    lastFocus.delete(modal);
    if (prev && typeof prev.focus === "function") {
      try { prev.focus(); } catch (_) { /* element vanished */ }
    }
  }

  // Watch every overlay/sidecar for the `hidden` attribute change.
  function observe(modal) {
    if (modal.__okaeObserved) return;
    modal.__okaeObserved = true;
    const obs = new MutationObserver(() => {
      if (!modal.hidden) onModalOpened(modal);
      else if (lastFocus.has(modal)) onModalClosed(modal);
    });
    obs.observe(modal, { attributes: true, attributeFilter: ["hidden"] });
    // If it's already open at observe time
    if (!modal.hidden) onModalOpened(modal);
  }

  function wireExisting() {
    document.querySelectorAll(".overlay, .sidecar-modal").forEach(observe);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wireExisting);
  } else {
    wireExisting();
  }
  // Pick up future overlays added by template fragments / JS.
  new MutationObserver(records => {
    for (const r of records) {
      r.addedNodes && r.addedNodes.forEach(n => {
        if (n.nodeType !== 1) return;
        if (n.matches && (n.matches(".overlay") || n.matches(".sidecar-modal"))) {
          observe(n);
        }
        n.querySelectorAll && n.querySelectorAll(".overlay, .sidecar-modal").forEach(observe);
      });
    }
  }).observe(document.documentElement, { childList: true, subtree: true });

  // Global Esc → close topmost.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const top = topmostOpenModal();
    if (!top) return;
    // Don't close the very-first login overlay (where there's no underlying
    // app to return to). It sets `data-no-esc` on itself.
    if (top.dataset && top.dataset.noEsc === "1") return;
    e.preventDefault();
    top.hidden = true;
  }, true);

  // Backdrop click → close.
  document.addEventListener("click", (e) => {
    const t = e.target;
    if (!isOpenModal(t)) return;
    if (t.dataset && t.dataset.noBackdrop === "1") return;
    t.hidden = true;
  });

  // Tab focus trap — when a modal is open, keep Tab inside it.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const top = topmostOpenModal();
    if (!top) return;
    const list = focusables(top);
    if (!list.length) { e.preventDefault(); return; }
    const first = list[0], last = list[list.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault(); last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault(); first.focus();
    }
  });
})();
