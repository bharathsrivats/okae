// v4.2.4 audit fix B1 — CSRF double-submit cookie wiring.
//
// Server (Flask after_request) sets a `okae_csrf` cookie on every response.
// Server (Flask before_request) requires every state-changing call to echo
// the same value back in `X-CSRF-Token`. This file monkey-patches window.fetch
// so every existing fetch() call site picks up the header automatically — no
// edits required across chat.js / admin.js / library.js etc.
//
// Routes that don't run through fetch (e.g. <a href="/api/admin/export.csv">
// downloads opened by the browser directly) carry the cookie naturally and
// rely on SameSite=Lax + the path being a GET to be safe; the export route
// is also rate-limited and audited server-side.

(function () {
  if (typeof window === "undefined" || typeof window.fetch !== "function") return;
  if (window.__okae_csrf_wrapped) return;
  window.__okae_csrf_wrapped = true;

  function readCookie(name) {
    const re = new RegExp("(?:^|; )" + name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "=([^;]*)");
    const m = document.cookie.match(re);
    return m ? decodeURIComponent(m[1]) : null;
  }

  const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);
  const _origFetch = window.fetch.bind(window);
  function _wrappedFetch(input, init) {
    const opts = init ? Object.assign({}, init) : {};
    const method = (opts.method || (typeof input === "object" && input.method) || "GET").toUpperCase();
    if (!SAFE.has(method)) {
      const tok = readCookie("okae_csrf");
      if (tok) {
        const headers = new Headers(opts.headers || (input && input.headers) || {});
        if (!headers.has("X-CSRF-Token")) headers.set("X-CSRF-Token", tok);
        opts.headers = headers;
      }
    }
    return _origFetch(input, opts);
  }
  // v4.2.5 round-6 audit Sec#5 — freeze the fetch wrapper so a later
  // script (browser extension content script, devtools paste-in,
  // future code) can't reassign window.fetch and bypass CSRF on
  // every state-changing request from then on. defineProperty with
  // writable:false turns reassignment into a TypeError in strict mode.
  //
  // v4.2.5 round-7 audit Holistic#7 MED — drop `configurable:false`.
  // Pre-fix `configurable:false` made the property descriptor itself
  // non-modifiable, which broke (a) browser-extension content scripts
  // that legitimately wrap fetch (uBlock, password managers, Grammarly
  // — they hard-throw on parents installing OKAE in K-12 classrooms
  // that already enforce extension policies), (b) hot-reload during
  // development (the second copy of csrf.js threw before it could
  // see `__okae_csrf_wrapped`), (c) Playwright/devtools paste-in
  // diagnostics. Keeping `writable:false` still defeats casual
  // re-assignment; a malicious extension that invokes
  // `Object.defineProperty(window,"fetch",{value:evil})` could now
  // override us, but at that point the page is already compromised
  // and the CSRF cookie's SameSite=Lax + the absence of CORS on
  // the OKAE API are the real backstops. (The cookie is intentionally
  // NOT HttpOnly — see `_set_csrf_cookie` in app/main.py — because
  // this same script reads the cookie back to populate the
  // X-CSRF-Token header on each fetch. v4.2.5 round-8 audit R8#6 LOW
  // comment fix; previous wording incorrectly cited HttpOnly.)
  try {
    Object.defineProperty(window, "fetch", {
      value: _wrappedFetch,
      writable: false,
      configurable: true,
    });
  } catch (_) {
    // Some test envs (jsdom) reject defineProperty on window.fetch;
    // fall back to plain assignment which still wraps for the page.
    window.fetch = _wrappedFetch;
  }
})();
