/* OKAE screen language. Translates the interface by its own words: one dictionary of
   English phrase -> local phrase, applied to every page and to every phrase the page creates
   later (waiting messages, errors, quiz text). A text node or attribute is translated only
   when its WHOLE text matches a dictionary phrase or pattern, so a tutor answer or a child's
   name is never touched. Adding a language is adding a dictionary; no page code changes. */
(function () {
  "use strict";
  var LANGS = [["en", "English"], ["es", "Español"]];
  var pack = null;
  try {
    var el = document.getElementById("okae-i18n");
    if (el) pack = JSON.parse(el.textContent);
  } catch (e) { pack = null; }
  var cur = (pack && pack.lang) || "en";
  var S = (pack && pack.strings) || {};
  var P = ((pack && pack.patterns) || []).map(function (p) {
    try { return [new RegExp("^" + p[0] + "$"), p[1]]; } catch (e) { return null; }
  }).filter(Boolean);
  var ATTRS = ["placeholder", "title", "aria-label", "alt"];
  // Text inside these is never translated (a child's own words, names, code). Attributes
  // (a text box's hint, a button's tooltip) are, except where data-no-i18n says not to.
  var SKIP = "script,style,code,pre,textarea,[data-no-i18n],.msg.user,.picker-name";
  var SKIP_ATTR = "[data-no-i18n]";

  function lookup(text) {
    var k = (text || "").replace(/\s+/g, " ").trim();
    if (!k || k.length > 400) return null;
    if (Object.prototype.hasOwnProperty.call(S, k)) return S[k];
    for (var i = 0; i < P.length; i++) {
      if (P[i][0].test(k)) return k.replace(P[i][0], P[i][1]);
    }
    return null;
  }
  function tr(text) { var v = lookup(text); return v == null ? text : v; }
  window.t = function (key, fallback) { var v = lookup(key); if (v == null && fallback) v = lookup(fallback); return v == null ? (fallback || key) : v; };
  window.okaeLang = cur;

  function skipped(node) {
    var e = node.nodeType === 1 ? node : node.parentElement;
    return !e || (e.closest && e.closest(SKIP));
  }
  function doText(n) {
    if (skipped(n)) return;
    var v = lookup(n.nodeValue);
    if (v != null && v !== n.nodeValue.trim()) {
      var lead = n.nodeValue.match(/^\s*/)[0], tail = n.nodeValue.match(/\s*$/)[0];
      n.nodeValue = lead + v + tail;
    }
  }
  function doAttrs(e) {
    if (!e || (e.closest && e.closest(SKIP_ATTR))) return;
    for (var i = 0; i < ATTRS.length; i++) {
      var a = e.getAttribute && e.getAttribute(ATTRS[i]);
      if (a) { var v = lookup(a); if (v != null && v !== a) e.setAttribute(ATTRS[i], v); }
    }
  }
  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1) return;
    doAttrs(root);
    var w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    var n;
    while ((n = w.nextNode())) { if (n.nodeType === 3) doText(n); else doAttrs(n); }
  }

  if (cur !== "en" && (Object.keys(S).length || P.length)) {
    document.documentElement.lang = cur;
    new MutationObserver(function (muts) {
      for (var i = 0; i < muts.length; i++) {
        var m = muts[i];
        if (m.type === "characterData") doText(m.target);
        else if (m.type === "attributes") doAttrs(m.target);
        else for (var j = 0; j < m.addedNodes.length; j++) walk(m.addedNodes[j]);
      }
    }).observe(document.documentElement, { childList: true, subtree: true, characterData: true,
                                            attributes: true, attributeFilter: ATTRS });
    // Titles read "Page — Brand · OKAE" and the brand differs per box, so translate the page part.
    if (document.title) {
      var whole = lookup(document.title), parts = document.title.split(" — ");
      if (whole != null) document.title = whole;
      else if (parts.length > 1) { parts[0] = tr(parts[0]); document.title = parts.join(" — "); }
    }
    document.addEventListener("DOMContentLoaded", function () { walk(document.body); });
  }

  // One-tap language switch, shown on every page. A cookie keeps the choice for this device.
  function addSwitch() {
    if (document.getElementById("okae-lang-switch")) return;
    var other = LANGS.filter(function (l) { return l[0] !== cur; });
    var box = document.createElement("div");
    box.id = "okae-lang-switch";
    box.setAttribute("data-no-i18n", "");
    // In the top bar when the page has one, so it never sits on top of a button or the
    // message box; pages without a top bar (first-boot setup, password change) get the
    // top-right corner, which those centred forms leave empty.
    var spacer = document.querySelector(".topbar .topbar-spacer");
    box.setAttribute("style", spacer
      ? "display:flex;gap:6px;align-items:center;margin:0 8px;flex:0 0 auto"
      : "position:fixed;right:12px;top:12px;z-index:9999;display:flex;gap:6px");
    other.forEach(function (l) {
      var b = document.createElement("button");
      b.type = "button"; b.lang = l[0];
      // Full name on wide screens, the two-letter code on phones (CSS: .lang-long / .lang-short).
      var lg = document.createElement("span"); lg.className = "lang-long"; lg.textContent = l[1];
      var sh = document.createElement("span"); sh.className = "lang-short"; sh.textContent = l[0].toUpperCase();
      b.appendChild(lg); b.appendChild(sh);
      b.setAttribute("aria-label", l[1]);
      b.setAttribute("style", "font:600 14px/1 system-ui,sans-serif;padding:7px 12px;border-radius:999px;border:2px solid #0D6A55;background:#fff;color:#0D6A55;cursor:pointer;white-space:nowrap");
      b.addEventListener("click", function () {
        document.cookie = "okae_lang=" + l[0] + "; path=/; max-age=31536000; SameSite=Lax";
        location.reload();
      });
      box.appendChild(b);
    });
    if (spacer) spacer.parentNode.insertBefore(box, spacer.nextSibling);
    else document.body.appendChild(box);
  }
  if (document.body) addSwitch(); else document.addEventListener("DOMContentLoaded", addSwitch);
})();
