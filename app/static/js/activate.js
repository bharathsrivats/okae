/* Replace the factory starter key (master teacher only). csrf.js adds the CSRF header to every POST.
   The recovery key is put on the page once, from the one response that carries it, and never stored. */
(function () {
  "use strict";
  var t = window.t || function (k) { return k; };
  function $(id) { return document.getElementById(id); }
  function show(el, msg) { if (!el) return; el.textContent = t(msg); el.hidden = !msg; }
  async function post(url, body) {
    var r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                               body: JSON.stringify(body || {}), credentials: "same-origin", cache: "no-store" });
    var j = await r.json().catch(function () { return {}; });
    return { r: r, j: j };
  }

  var signin = $("activate-signin");
  if (signin) signin.addEventListener("submit", async function (ev) {
    ev.preventDefault();
    var err = $("act-signin-error"); show(err, "");
    try {
      var res = await post("/api/admin/login", { name: $("act-name").value.trim(), pin: $("act-pin").value });
      if (res.r.ok && res.j.ok) { window.location.reload(); return; }
      show(err, res.j.error || "Could not sign in.");
    } catch (e) { show(err, "Network error. Try again."); }
  });

  var out = $("act-signout");
  if (out) out.addEventListener("click", async function () {
    try { await post("/api/auth/logout"); } finally { window.location.reload(); }
  });

  var form = $("activate-form");
  if (form) form.addEventListener("submit", async function (ev) {
    ev.preventDefault();
    var err = $("act-error"); show(err, "");
    var p1 = $("act-p1").value, p2 = $("act-p2").value, ok = $("activate-confirm").checked;
    if (p1 !== p2) { show(err, "The two passphrases do not match. Type them again."); return; }
    if (!ok) { show(err, "Tick the box to confirm you have changed the starter key and recorded your new passphrase and recovery key."); return; }
    var btn = $("act-submit"); btn.disabled = true; btn.textContent = t("Replacing the key… this takes about a minute");
    try {
      var res = await post("/api/admin/activate", { passphrase: p1, passphrase2: p2, confirmed: true });
      $("act-p1").value = ""; $("act-p2").value = "";
      if (res.r.ok && res.j.ok && res.j.recovery_key) {
        form.hidden = true;
        $("act-key").textContent = res.j.recovery_key;
        $("activate-done").hidden = false;
        $("act-last4").focus();
        return;
      }
      show(err, res.j.error || ("Activation did not finish (HTTP " + res.r.status + ")."));
    } catch (e) {
      show(err, "Network error. Reload this page: if the red banner is still there, the starter key is still active.");
    }
    btn.disabled = false; btn.textContent = t("Replace the starter key");
  });

  var ack = $("activate-ack");
  if (ack) ack.addEventListener("submit", async function (ev) {
    ev.preventDefault();
    var err = $("act-ack-error"); show(err, "");
    var btn = $("act-ack-submit"); btn.disabled = true;
    try {
      var res = await post("/api/admin/activate/ack", { last4: $("act-last4").value });
      if (res.r.ok && res.j.ok) {
        $("act-key").textContent = "";
        window.location.href = res.j.next || "/admin";
        return;
      }
      show(err, res.j.error || "Could not confirm.");
    } catch (e) { show(err, "Network error. Try again."); }
    btn.disabled = false;
  });
})();
