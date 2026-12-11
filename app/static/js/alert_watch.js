/* Safety alert watch for the teacher console.
 *
 * The red banner used to change only when the console page loaded, so a disclosure at 10:05 was invisible
 * to a teacher whose console had been open since 9:00. This asks the server for two numbers on a timer and
 * reports them through callbacks; admin.js draws the banner and sets the tab title.
 *
 * Rules it holds (tests/js/alert_watch.test.js):
 *  - one failed check changes nothing on screen; two in a row say plainly that nobody is watching;
 *  - a reply that is not exactly {ok:true, two numbers} is a failure, never "no alerts";
 *  - the first check is the baseline; after it, any change of either count (up or down) is reported
 *    once so the feed can be redrawn;
 *  - it recovers by itself when the server answers again.
 * No DOM access here, so the logic runs under Node. */
(function (root) {
  "use strict";

  function titleFor(base, panic, critical, down) {
    if (down) return "(!) " + base;
    if (panic > 0) return "(" + panic + ") ⚠ " + base;
    if (critical > 0) return "(" + critical + ") " + base;
    return base;
  }

  function create(opts) {
    var failures = 0, down = false, lastPanic = null, lastCritical = null;
    var failuresBeforeDown = opts.failuresBeforeDown || 2;

    async function tick() {
      var j;
      try {
        j = await opts.fetchCounts();
        if (!j || j.ok !== true || typeof j.unreviewed_panic !== "number" ||
            typeof j.unreviewed_critical !== "number") {
          throw new Error("unexpected reply");
        }
      } catch (e) {
        failures += 1;
        if (failures >= failuresBeforeDown) {
          down = true;
          try { opts.setTitle(titleFor(opts.baseTitle, 0, 0, true)); opts.onDown(); } catch (e2) { /* keep watching */ }
          return "down";
        }
        return "retry";
      }
      failures = 0;
      down = false;
      var changed = lastPanic !== null &&
        (j.unreviewed_panic !== lastPanic || j.unreviewed_critical !== lastCritical);
      lastPanic = j.unreviewed_panic;
      lastCritical = j.unreviewed_critical;
      try {
        opts.setTitle(titleFor(opts.baseTitle, j.unreviewed_panic, j.unreviewed_critical, false));
        opts.onCounts(j.unreviewed_critical, j.unreviewed_panic, changed);
      } catch (e3) { /* a drawing error must not stop the watch */ }
      return "ok";
    }

    return { tick: tick, isDown: function () { return down; } };
  }

  var api = { create: create, titleFor: titleFor };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AlertWatch = api;
})(typeof window !== "undefined" ? window : globalThis);
