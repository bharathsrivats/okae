/* OKAE polish layer, behaviour half (see css/polish.css).
 *  1. A greeting on an empty chat, with starter questions for the student's age band.
 *  2. A soft light that follows the pointer across tiles and cards.
 * Nothing here talks to the server or stores anything. */
(function () {
  "use strict";
  var T = function (s) { return typeof window.t === "function" ? window.t(s) : s; };

  /* ---------- 1. empty-chat greeting ---------- */
  var STARTERS = {
    early:  ["Why is the sky blue?", "What do plants need to grow?", "What is 7 plus 5?", "Why do we have day and night?"],
    mid:    ["How does the water cycle work?", "What is an equivalent fraction?", "What are the three types of rocks?", "How does the heart work?"],
    upper:  ["Explain photosynthesis step by step", "How do I solve 3x + 4 = 19?", "What is Newton's second law?", "What caused the American Revolution?"],
    senior: ["How do I solve a quadratic equation?", "What is the difference between mitosis and meiosis?", "What caused World War I?", "What is a derivative?"]
  };
  // The grade mark grows with the student: seedling, sapling, tree, tall pine.
  var MARKS = {
    early:  '<path d="M24 40V26"/><path d="M24 28c0-7-5-11-12-11 0 7 5 11 12 11Z"/><path d="M24 24c0-6 4-10 11-10 0 6-4 10-11 10Z"/>',
    mid:    '<path d="M24 42V18"/><path d="M24 30c-1-6-6-9-12-9 1 6 6 9 12 9Z"/><path d="M24 24c1-6 6-9 12-9-1 6-6 9-12 9Z"/><path d="M24 18c0-5 0-8 0-11 4 3 4 8 0 11Z"/>',
    upper:  '<path d="M24 43V30"/><circle cx="24" cy="19" r="12"/><path d="M24 30v-9m0 4 5-5m-5 1-4-4"/>',
    senior: '<path d="M24 44v-8"/><path d="M24 5 14 19h6l-8 10h7l-7 8h24l-7-8h7l-8-10h6Z"/>'
  };

  function firstName(raw) {
    var name = String(raw || "").split("·")[0].trim().replace(/^[A-Z]{2,}-/, "");
    return name.split(/\s+/)[0] || "";
  }

  function setUpGreeting() {
    var messages = document.getElementById("messages");
    var who = document.getElementById("who");
    var input = document.getElementById("input");
    var main = messages && messages.closest(".chat-main");
    if (!messages || !who || !input || !main) return;

    var hero = document.createElement("section");
    hero.className = "empty-hero";
    hero.hidden = true;
    hero.setAttribute("aria-label", "Start a conversation");
    main.insertBefore(hero, messages);

    function render() {
      var tier = document.documentElement.getAttribute("data-grade-tier") || "mid";
      var hour = new Date().getHours();
      var hello = hour < 12 ? "Good morning," : hour < 18 ? "Good afternoon," : "Good evening,";
      hero.textContent = "";
      var mark = document.createElement("div");
      mark.className = "empty-hero-mark";
      mark.innerHTML = '<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (MARKS[tier] || MARKS.mid) + "</svg>";
      var h = document.createElement("h2");
      h.className = "empty-hero-title";
      var a = document.createElement("span"); a.textContent = T(hello);
      var b = document.createElement("span"); b.className = "empty-hero-name"; b.setAttribute("data-no-i18n", "");
      b.textContent = " " + firstName(who.textContent) + ".";
      h.appendChild(a); h.appendChild(b);
      var p = document.createElement("p");
      p.className = "empty-hero-sub";
      p.textContent = T("What would you like to learn today?");
      var chips = document.createElement("div");
      chips.className = "empty-hero-chips";
      (STARTERS[tier] || STARTERS.mid).forEach(function (q, i) {
        var c = document.createElement("button");
        c.type = "button"; c.className = "empty-hero-chip"; c.style.setProperty("--i", String(i));
        c.textContent = T(q);
        c.addEventListener("click", function () {
          input.value = c.textContent;
          input.dispatchEvent(new Event("input", { bubbles: true }));
          input.focus();
        });
        chips.appendChild(c);
      });
      var note = document.createElement("p");
      note.className = "empty-hero-note";
      note.textContent = T("Works without the internet. Your chats stay on this device.");
      hero.appendChild(mark); hero.appendChild(h); hero.appendChild(p); hero.appendChild(chips); hero.appendChild(note);
    }

    var shownFor = "";
    function sync() {
      var signedIn = !!who.textContent.trim();
      var empty = !Array.prototype.some.call(messages.children, function (el) { return !el.hidden; });
      var show = signedIn && empty;
      var key = who.textContent + "|" + (document.documentElement.getAttribute("data-grade-tier") || "");
      if (show && key !== shownFor) { render(); shownFor = key; }
      hero.hidden = !show;
      main.classList.toggle("is-empty", show);
    }
    new MutationObserver(sync).observe(messages, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
    new MutationObserver(sync).observe(who, { childList: true, characterData: true, subtree: true });
    new MutationObserver(sync).observe(document.documentElement, { attributes: true, attributeFilter: ["data-grade-tier"] });
    sync();
  }

  /* ---------- 2. pointer light ---------- */
  function setUpPointerLight() {
    if (window.matchMedia && window.matchMedia("(hover: none)").matches) return;
    var last = null;
    document.addEventListener("pointermove", function (e) {
      var el = e.target && e.target.closest ? e.target.closest(".picker-tile, .card, .stat-card, .empty-hero-chip") : null;
      if (last && last !== el) last.classList.remove("has-light");
      last = el;
      if (!el) return;
      var r = el.getBoundingClientRect();
      el.style.setProperty("--mx", (e.clientX - r.left) + "px");
      el.style.setProperty("--my", (e.clientY - r.top) + "px");
      el.classList.add("has-light");
    }, { passive: true });
  }

  // The teacher console is not a student's page: it keeps the neutral OKAE colours.
  function neutralOnTeacherPages() {
    if (!/^\/(admin|setup|activity)\b/.test(location.pathname)) return;
    document.documentElement.removeAttribute("data-grade");
    document.documentElement.removeAttribute("data-grade-tier");
  }

  // Library: a publisher heading showed the licence of whichever title came first. OpenStax
  // books do not all carry the same licence, so the heading says so; each title keeps its own tag.
  function honestShelfLicence() {
    if (!/^\/library\b/.test(location.pathname)) return;
    var fix = function () {
      var subs = document.querySelectorAll('[data-acc-provider="OpenStax"] > .acc-head .acc-subtitle');
      for (var i = 0; i < subs.length; i++) {
        var parts = subs[i].textContent.split(" · ");
        var want = T("Creative Commons, per title");
        if (parts.length > 1 && parts[parts.length - 1] !== want) {
          parts[parts.length - 1] = want;
          subs[i].setAttribute("data-no-i18n", "");
          subs[i].textContent = parts.join(" · ");
        }
      }
    };
    fix();
    var host = document.querySelector("main") || document.body;
    new MutationObserver(fix).observe(host, { childList: true, subtree: true });
  }

  /* Teacher's view of a student's conversation shows the stored text as written, so "**word**" appeared with its
     asterisks. Turn each pair into real bold by splitting text nodes; no HTML is parsed, so nothing typed by a
     student can become markup. */
  function boldInTeacherTranscript() {
    var pane = document.getElementById("chat-pane");
    if (!pane || !window.MutationObserver) return;
    var busy = false;
    function pass() {
      if (busy) return; busy = true;
      try {
        var walker = document.createTreeWalker(pane, NodeFilter.SHOW_TEXT, null), nodes = [], n;
        while ((n = walker.nextNode())) { if (n.nodeValue.indexOf("**") !== -1 && !(n.parentNode && n.parentNode.nodeName === "STRONG")) nodes.push(n); }
        nodes.forEach(function (node) {
          var parts = node.nodeValue.split(/\*\*([^*\n]{1,200}?)\*\*/);
          if (parts.length < 3) return;
          var frag = document.createDocumentFragment();
          parts.forEach(function (part, i) {
            if (!part) return;
            if (i % 2) { var st = document.createElement("strong"); st.textContent = part; frag.appendChild(st); }
            else frag.appendChild(document.createTextNode(part));
          });
          node.parentNode.replaceChild(frag, node);
        });
      } finally { busy = false; }
    }
    new MutationObserver(pass).observe(pane, { childList: true, subtree: true });
    pass();
  }

  /* The teacher's "Crisis detector: on" line carried the model's id in the open. Keep the id, as a tooltip. */
  function tidyCrisisLine() {
    var line = document.getElementById("crisis-status");
    if (!line || line.classList.contains("crisis-off")) return;
    var id = line.querySelector("code");
    if (id && id.textContent.trim()) line.title = "model " + id.textContent.trim();
  }

  function start() { neutralOnTeacherPages(); setUpGreeting(); setUpPointerLight(); honestShelfLicence(); boldInTeacherTranscript(); tidyCrisisLine(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
