// v4.2.5 audit ENT-9 + EUX#5 — universal toast + confirm helper.
//
// Replaces 22 native `alert()` and 11 native `confirm()` calls scattered
// across chat.js + admin.js. The browser modals are:
//   (a) inconsistent across iOS Safari / Android Chrome / desktop
//   (b) blocked by the "block this site from showing dialogs" checkbox
//   (c) lose focus from the chat composer
//   (d) unstyled — they look like a security warning, not a tutor message
//
// The shim lives at `window.Toast` so call sites can use it before the
// DOM is ready. CSS is injected once on first call so this file has zero
// dependencies and can be loaded from <head>.

(function () {
  if (typeof window === "undefined") return;
  if (window.Toast) return;

  // ---- one-time CSS injection ----
  function injectCss() {
    if (document.getElementById("okae-toast-css")) return;
    const style = document.createElement("style");
    style.id = "okae-toast-css";
    style.textContent = `
      .okae-toast-host { position: fixed; right: 16px; bottom: 16px; z-index: 9999;
        display: flex; flex-direction: column; gap: 8px; pointer-events: none; max-width: 360px; }
      .okae-toast { pointer-events: auto; padding: 12px 14px; border-radius: 10px;
        font: 13px/1.45 var(--font-sans, -apple-system, system-ui, sans-serif);
        color: #fff; background: #1f2937; box-shadow: 0 6px 24px rgba(0,0,0,0.25);
        animation: okae-toast-in 200ms ease-out; }
      .okae-toast.error { background: #b1261c; }
      .okae-toast.warn  { background: #b46517; }
      .okae-toast.info  { background: #1c5fb4; }
      .okae-toast.ok    { background: #1f6f49; }
      @keyframes okae-toast-in { from { transform: translateY(8px); opacity: 0; }
                                 to   { transform: translateY(0);  opacity: 1; } }
      .okae-confirm-back { position: fixed; inset: 0; z-index: 9998;
        background: rgba(0,0,0,0.5); display: flex; align-items: center; justify-content: center; }
      .okae-confirm { background: var(--surface, #fff); color: var(--ink-900, #000);
        padding: 20px 22px; border-radius: 12px; max-width: 420px;
        box-shadow: 0 12px 40px rgba(0,0,0,0.4);
        font: 14px/1.5 var(--font-sans, -apple-system, system-ui, sans-serif); }
      .okae-confirm h3 { margin: 0 0 8px; font: 600 16px/1.3 var(--font-serif, serif); }
      .okae-confirm p  { margin: 0 0 16px; }
      .okae-confirm .row { display: flex; gap: 8px; justify-content: flex-end; }
      .okae-confirm button { padding: 8px 16px; border-radius: 8px; border: 0;
        font: 600 13px/1 var(--font-sans, sans-serif); cursor: pointer; }
      .okae-confirm .ok-btn { background: var(--primary-500, #1f6f49); color: #fff; }
      .okae-confirm .ok-btn.danger { background: #b1261c; }
      .okae-confirm .cancel-btn { background: transparent; color: var(--ink-700, #444);
        border: 1px solid var(--border, #ddd); }
    `;
    document.head.appendChild(style);
  }

  function ensureHost() {
    let host = document.getElementById("okae-toast-host");
    if (!host) {
      host = document.createElement("div");
      host.id = "okae-toast-host";
      host.className = "okae-toast-host";
      host.setAttribute("role", "status");
      host.setAttribute("aria-live", "polite");
      document.body.appendChild(host);
    }
    return host;
  }

  function show(msg, level, ttlMs) {
    injectCss();
    const host = ensureHost();
    const el = document.createElement("div");
    el.className = "okae-toast " + (level || "info");
    el.textContent = String(msg);
    host.appendChild(el);
    const t = setTimeout(() => {
      el.style.opacity = "0";
      el.style.transition = "opacity 180ms";
      setTimeout(() => el.remove(), 200);
    }, ttlMs || 4500);
    el.addEventListener("click", () => { clearTimeout(t); el.remove(); });
    return el;
  }

  // Promise-returning replacement for window.confirm().
  function confirmModal(title, body, opts) {
    injectCss();
    return new Promise((resolve) => {
      const back = document.createElement("div");
      back.className = "okae-confirm-back";
      const card = document.createElement("div");
      card.className = "okae-confirm";
      card.setAttribute("role", "alertdialog");
      card.setAttribute("aria-modal", "true");
      // v4.2.5 round-17 audit R17#7 LOW — build the modal via DOM
      // primitives, not template-string interpolation. Pre-fix the
      // okText / cancelText were inserted as raw HTML, which is fine
      // for today's static-string callers but leaves XSS surface
      // for a future feature that forwards user-controlled text into
      // a button label (e.g. translated language name from the LLM).
      card.innerHTML = `
        <h3></h3>
        <p></p>
        <div class="row">
          <button class="cancel-btn"></button>
          <button class="ok-btn"></button>
        </div>`;
      card.querySelector("h3").textContent = title || "";
      card.querySelector("p").textContent = body || "";
      const _okBtn = card.querySelector(".ok-btn");
      const _cancelBtn = card.querySelector(".cancel-btn");
      _cancelBtn.textContent = (opts && opts.cancelText) || "Cancel";
      _okBtn.textContent = (opts && opts.okText) || "OK";
      if (opts && opts.danger) _okBtn.classList.add("danger");
      back.appendChild(card);
      // v4.2.5 round-5 audit Code#5 — keydown listener leak. Pre-fix,
      // only the Esc/Enter branches called removeEventListener; click-OK
      // / click-Cancel / backdrop-click never did. After N admin
      // confirms, N ghost handlers fired on the next keystroke, double-
      // resolving prior promises and pinning DOM nodes via closure.
      function onKey(e) {
        if (e.key === "Escape") close(false);
        else if (e.key === "Enter") close(true);
      }
      const close = (v) => {
        document.removeEventListener("keydown", onKey);
        back.remove();
        resolve(v);
      };
      back.addEventListener("click", (e) => {
        if (e.target === back) close(false);
      });
      card.querySelector(".cancel-btn").addEventListener("click", () => close(false));
      card.querySelector(".ok-btn").addEventListener("click", () => close(true));
      document.addEventListener("keydown", onKey);
      document.body.appendChild(back);
      // v4.2.5 round-6 audit Gen#15 — initial focus on the next animation
      // frame, not setTimeout(0). Pre-fix the keystroke that triggered
      // the open could reach the now-focused OK button before the modal
      // even rendered (Enter → instant confirm with no chance to cancel).
      // requestAnimationFrame waits for the layout pass.
      requestAnimationFrame(() => card.querySelector(".ok-btn").focus());
    });
  }

  // v4.2.5 round-16 audit R16#8 (deferred → round-17 follow-up) — styled
  // text-input modal so the chat-rename / language-picker / exam-topic
  // flows don't fall back to native browser `prompt()`. Returns the
  // entered string on OK, or null on Cancel / Esc / backdrop click.
  // Shape mirrors `confirmModal`.
  function promptModal(title, body, opts) {
    injectCss();
    return new Promise((resolve) => {
      const back = document.createElement("div");
      back.className = "okae-confirm-back";
      const card = document.createElement("div");
      card.className = "okae-confirm";
      card.setAttribute("role", "dialog");
      card.setAttribute("aria-modal", "true");
      const initial = (opts && opts.initial) || "";
      const placeholder = (opts && opts.placeholder) || "";
      const inputTypeRaw = (opts && opts.type) || "text";
      // v4.2.5 round-17 audit R17#7 LOW — allowlist `type` so a future
      // caller can't slip an HTML attribute fragment through. Today
      // every site passes `text` or `number` but DOM-property setting
      // would still echo arbitrary string into the attribute name.
      const inputType = ({text: 1, number: 1, password: 1, email: 1,
                          search: 1, tel: 1, url: 1}[inputTypeRaw]
                         ? inputTypeRaw : "text");
      const maxLen = (opts && opts.maxLength) || 200;
      // R17#7 — DOM-build buttons + input so labels and the type
      // attribute can never carry HTML.
      card.innerHTML = `
        <h3></h3>
        <p></p>
        <input class="prompt-input"
               style="width:100%;box-sizing:border-box;padding:8px 10px;
                      font:inherit;border:1px solid #888;border-radius:6px;
                      margin-bottom:10px;" />
        <div class="row">
          <button class="cancel-btn"></button>
          <button class="ok-btn"></button>
        </div>`;
      card.querySelector("h3").textContent = title || "";
      card.querySelector("p").textContent = body || "";
      const input = card.querySelector(".prompt-input");
      input.type = inputType;
      input.value = initial;
      input.placeholder = placeholder;
      input.maxLength = maxLen;
      const _pCancel = card.querySelector(".cancel-btn");
      const _pOk = card.querySelector(".ok-btn");
      _pCancel.textContent = (opts && opts.cancelText) || "Cancel";
      _pOk.textContent = (opts && opts.okText) || "OK";
      back.appendChild(card);
      function onKey(e) {
        if (e.key === "Escape") close(null);
        else if (e.key === "Enter" && document.activeElement === input) close(input.value);
      }
      const close = (v) => {
        document.removeEventListener("keydown", onKey);
        back.remove();
        resolve(v);
      };
      back.addEventListener("click", (e) => {
        if (e.target === back) close(null);
      });
      card.querySelector(".cancel-btn").addEventListener("click", () => close(null));
      card.querySelector(".ok-btn").addEventListener("click", () => close(input.value));
      document.addEventListener("keydown", onKey);
      document.body.appendChild(back);
      // Focus the input on the next layout pass so Enter doesn't
      // double-submit if the trigger key was Enter.
      requestAnimationFrame(() => { input.focus(); input.select(); });
    });
  }

  window.Toast = {
    show,
    info:  (m, ttl) => show(m, "info",  ttl),
    ok:    (m, ttl) => show(m, "ok",    ttl),
    warn:  (m, ttl) => show(m, "warn",  ttl),
    error: (m, ttl) => show(m, "error", ttl || 7000),
    confirm: confirmModal,
    prompt:  promptModal,
  };
})();
