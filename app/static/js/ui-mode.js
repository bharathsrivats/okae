/* Simple by default. Anything marked data-advanced is hidden until someone turns on
   "Advanced" on this device (kept in localStorage, so each screen remembers its own choice).
   Runs in <head> so the simple screen is what appears first, with no flash of extra controls. */
(function () {
  "use strict";
  var KEY = "okae_advanced";
  function get() { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; } }
  function apply(on) {
    var r = document.documentElement;
    r.classList.toggle("simple-ui", !on);
    r.classList.toggle("advanced-ui", on);
    var labels = document.querySelectorAll("[data-advanced-toggle]");
    for (var i = 0; i < labels.length; i++) {
      var b = labels[i];
      b.setAttribute("aria-pressed", on ? "true" : "false");
      var t = b.querySelector("[data-advanced-label]") || b;
      if (t.hasAttribute("data-advanced-label") || t === b) {
        var onTxt = b.getAttribute("data-on-text"), offTxt = b.getAttribute("data-off-text");
        if (onTxt && offTxt) t.textContent = on ? onTxt : offTxt;
      }
      var st = b.querySelector("[data-advanced-state]");
      if (st) st.textContent = on ? "On" : "Off";
    }
  }
  apply(get());
  window.okaeSetAdvanced = function (on) {
    try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) { /* private window: per page */ }
    apply(on);
  };
  document.addEventListener("DOMContentLoaded", function () {
    apply(get());
    document.addEventListener("click", function (ev) {
      var b = ev.target.closest && ev.target.closest("[data-advanced-toggle]");
      if (!b) return;
      ev.preventDefault();
      window.okaeSetAdvanced(!document.documentElement.classList.contains("advanced-ui"));
    });
  });
})();
