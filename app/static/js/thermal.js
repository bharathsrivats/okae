/* Thermal health meter — polls /api/thermal and paints the topbar pill.
 *
 * The Pi runs CPU-only inference; in a warm room it can approach the 85 C
 * soft-throttle ceiling. This little meter makes the device's temperature
 * visible so a teacher can see at a glance whether it's comfortable (green),
 * warming (amber), or hot (red) — and understand WHY the tutor occasionally
 * pauses to cool. Off-device (no sensor) the endpoint reports unavailable and
 * the pill stays hidden, so this is a no-op in local development.
 */
(function () {
  "use strict";
  var meter = document.getElementById("thermal-meter");
  var dot = document.getElementById("thermal-dot");
  var label = document.getElementById("thermal-temp");
  if (!meter || !dot || !label) return;

  var ZONE_TITLES = {
    green: "Device temperature is comfortable",
    amber: "Device is warming up",
    red: "Device is hot — the tutor may pause to cool between answers",
    critical: "Device is very hot — cooling is being enforced",
    unknown: "Device temperature unavailable",
  };

  function paint(s) {
    if (!s || !s.available) {
      meter.hidden = true;
      return;
    }
    meter.hidden = false;
    var zone = s.zone || "unknown";
    meter.dataset.zone = zone;
    label.textContent = (s.temp_c != null ? Math.round(s.temp_c) : "—") + "°C";
    var title = ZONE_TITLES[zone] || ZONE_TITLES.unknown;
    if (s.fan_state != null) title += " · fan " + s.fan_state + "/4";
    meter.title = title;
    meter.setAttribute("aria-label", title + " (" + label.textContent + ")");
  }

  var timer = null;
  function poll() {
    fetch("/api/thermal", { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(paint)
      .catch(function () { /* network blip — keep last paint, try again next tick */ });
  }

  // Poll a little faster while the page is visible; pause when hidden to save
  // the kiosk's cycles (and stop heating it with our own polling traffic).
  function schedule() {
    if (timer) clearInterval(timer);
    if (document.hidden) return;
    poll();
    timer = setInterval(poll, 5000);
  }
  document.addEventListener("visibilitychange", schedule);
  schedule();
})();
