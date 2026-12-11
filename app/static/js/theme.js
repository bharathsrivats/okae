/* OKAE theme toggle.
 *
 * Persists user preference in localStorage. Default: dark (forest).
 * Inserts a 32px round toggle button before the userbar in the topbar.
 *
 * Loaded as the FIRST script in <head> with the `theme-init` data attribute
 * so the theme is applied before paint (no light flash on dark theme).
 */
(function () {
  const STORAGE_KEY = "okae:theme";
  const root = document.documentElement;

  // Apply saved theme synchronously, before first paint.
  // Default: LIGHT (cream paper) — best readability for students.
  // Dark forest is opt-in for those who prefer it.
  const saved = (() => {
    try { return localStorage.getItem(STORAGE_KEY); } catch (_) { return null; }
  })();
  // Precedence: the user's own explicit choice ALWAYS wins; otherwise follow
  // the device. Live testing (2026-07-25) found a device set to dark mode
  // still rendering light until the child hunted for the toggle — the dark
  // theme is fully built, it just was never the default for anyone who had
  // already told their device they wanted it. Matters for a shared classroom
  // screen in a dim room and for light-sensitive readers.
  if (saved === "light" || saved === "dark") {
    root.setAttribute("data-theme", saved);
  } else {
    let prefersDark = false;
    try {
      prefersDark = window.matchMedia
        && window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch (_) { prefersDark = false; }
    root.setAttribute("data-theme", prefersDark ? "dark" : "light");
  }

  // v4.2.5 round-16 audit R16#4 MED — sync the <meta name="theme-color">
  // to whatever theme actually applies. Pre-fix every template hardcoded
  // `content="#091411"` (dark forest) but the JS default-theme branch
  // is light cream — on first paint, mobile Safari/Chrome painted the
  // URL bar dark while the page rendered light. Fix the meta now,
  // before paint, so the system chrome matches the chosen theme from
  // frame zero.
  (function syncMetaTheme() {
    const meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) return;
    const t = root.getAttribute("data-theme");
    meta.setAttribute("content", t === "light" ? "#f6f4ee" : "#091411");
  })();

  // Grade colour: chat.js stores the signed-in student's grade; every page applies it before paint.
  (function applyGrade() {
    let g = null;
    try { g = localStorage.getItem("okae:grade"); } catch (_) { g = null; }
    if (!g || !/^(K|[1-9]|1[0-2])$/.test(g)) return;
    const n = g === "K" ? 0 : parseInt(g, 10);
    root.setAttribute("data-grade", g);
    root.setAttribute("data-grade-tier", n <= 3 ? "early" : n <= 6 ? "mid" : n <= 9 ? "upper" : "senior");
  })();

  function currentTheme() {
    return root.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function setTheme(t) {
    root.setAttribute("data-theme", t);
    try { localStorage.setItem(STORAGE_KEY, t); } catch (_) { /* private mode */ }
    updateButton();
    // Also update the meta theme-color for mobile browser UI chrome.
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "light" ? "#f6f4ee" : "#091411");
  }

  function updateButton() {
    const btn = document.getElementById("theme-toggle-btn");
    if (!btn) return;
    const t = currentTheme();
    // Show the icon of what you'll switch TO (sun = switch to light, moon = switch to dark)
    btn.textContent = t === "dark" ? "☀" : "☾";
    btn.title = t === "dark" ? "Switch to light theme" : "Switch to dark theme";
    btn.setAttribute("aria-label", btn.title);
  }

  function inject() {
    const topbar = document.querySelector(".topbar");
    if (!topbar || document.getElementById("theme-toggle-btn")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "theme-toggle-btn";
    btn.className = "theme-toggle";
    btn.addEventListener("click", () => {
      setTheme(currentTheme() === "dark" ? "light" : "dark");
    });
    // Place inside the userbar if present, otherwise just before the spacer's end.
    const userbar = topbar.querySelector(".userbar");
    if (userbar) {
      userbar.insertBefore(btn, userbar.firstChild);
    } else {
      topbar.appendChild(btn);
    }
    updateButton();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", inject);
  } else {
    inject();
  }
})();
