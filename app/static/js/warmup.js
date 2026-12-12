// Warm-up banner.
//
// After a worker boot the device spends ~6 minutes warming: the library
// cache (~5 min), the RAG stack (~40 s), and the KV prefix prewarm (~37 s).
// A question asked during that window still works — it queues behind the
// warming — so the student watched a spinner for minutes with nothing
// explaining why. The natural response (reload, ask again) made it worse.
//
// /readyz could not report this: it probes db/ollama/disk, all healthy the
// instant the worker boots. /api/warmup is the endpoint that knows.
//
// Polling stops permanently once ready. The kiosk browser is software-
// rendered on the same four cores as inference, so neither the poll nor the
// pulse animation is left running a moment longer than needed.
(function () {
  "use strict";
  if (typeof window === "undefined" || typeof fetch !== "function") return;

  var POLL_MS = 5000;
  var el = null, fill = null, sub = null, timer = null, announced = false;

  function mount() {
    if (el) return el;
    var host = document.querySelector("#chat-log")
            || document.querySelector(".chat-main")
            || document.querySelector("main")
            || document.body;
    el = document.createElement("div");
    el.className = "okae-warmup";
    el.setAttribute("role", "status");
    el.setAttribute("aria-live", "polite");
    el.innerHTML =
      '<span class="okae-warmup-dot" aria-hidden="true"></span>' +
      '<span class="okae-warmup-text">' +
        '<span class="okae-warmup-title">Getting your tutor ready…</span> ' +
        '<span class="okae-warmup-sub"></span>' +
        '<span class="okae-warmup-bar"><span class="okae-warmup-fill"></span></span>' +
      '</span>';
    host.insertBefore(el, host.firstChild);
    fill = el.querySelector(".okae-warmup-fill");
    sub = el.querySelector(".okae-warmup-sub");
    return el;
  }

  function fmt(s) {
    if (!s || s <= 0) return "almost there";
    if (s < 60) return "about " + Math.ceil(s) + " seconds left";
    return "about " + Math.ceil(s / 60) + " minute" + (s >= 120 ? "s" : "") + " left";
  }

  function done() {
    if (timer) { clearTimeout(timer); timer = null; }
    if (el) { el.remove(); el = null; }   // removing kills the CSS animation too
  }

  function tick() {
    fetch("/api/warmup", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j) { timer = setTimeout(tick, POLL_MS * 3); return; }
        if (j.ready) { done(); return; }
        mount();
        if (fill) fill.style.width = Math.round((j.progress || 0) * 100) + "%";
        if (sub) {
          sub.textContent = "This happens once after the device is switched on — "
                          + fmt(j.remaining_s)
                          + ". You can ask a question now; it will be answered as soon as the tutor is ready.";
        }
        if (!announced) {
          announced = true;
          try { if (window.srAnnounce) window.srAnnounce("Your tutor is still getting ready."); } catch (e) {}
        }
        timer = setTimeout(tick, POLL_MS);
      })
      .catch(function () { timer = setTimeout(tick, POLL_MS * 3); });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", tick);
  } else {
    tick();
  }
})();
