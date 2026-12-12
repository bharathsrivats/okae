// ---------- elements ----------

const loginEl = document.getElementById("admin-login");
const dashEl = document.getElementById("admin-dashboard");
const loginForm = document.getElementById("admin-login-form");
const loginName = document.getElementById("admin-name");
const loginPin = document.getElementById("admin-pin");
const loginError = document.getElementById("admin-login-error");

const whoEl = document.getElementById("who");
const logoutBtn = document.getElementById("logout-btn");

const criticalBanner = document.getElementById("critical-banner");
const criticalBannerText = document.getElementById("critical-banner-text");
const statsGrid = document.getElementById("stats-grid");
const studentsBody = document.getElementById("students-body");
const studentsCount = document.getElementById("students-count");

const detailTitle = document.getElementById("detail-title");
const detailEmpty = document.getElementById("detail-empty");
const detailBody = document.getElementById("detail-body");
const tabs = document.querySelectorAll(".tab");
const panels = document.querySelectorAll(".tab-panel");

const chatPane = document.getElementById("chat-pane");

const profileForm = document.getElementById("profile-edit-form");
const edGrade = document.getElementById("ed-grade");
const edLanguage = document.getElementById("ed-language");
const edCountry = document.getElementById("ed-country");
const edRegion = document.getElementById("ed-region");
const edAbout = document.getElementById("ed-about");
const edStyle = document.getElementById("ed-style");
const edVoice = document.getElementById("ed-voice");
const edCamera = document.getElementById("ed-camera");
const edTime = document.getElementById("ed-time");
const edLocked = document.getElementById("ed-locked");
const profileStatus = document.getElementById("profile-status");

const notesForm = document.getElementById("notes-form");
const notesText = document.getElementById("notes-text");
const notesObjective = document.getElementById("notes-objective");
const notesStatus = document.getElementById("notes-status");

const insightsList = document.getElementById("insights-list");
const masteryBody = document.getElementById("mastery-body");
const quizzesList = document.getElementById("quizzes-list");
const safetyList = document.getElementById("safety-list");

const globalSafetyBody = document.getElementById("global-safety-body");
const safetyCount = document.getElementById("safety-count");
const filterUnreviewed = document.getElementById("filter-unreviewed");
const filterSeverity = document.getElementById("filter-severity");

let selectedStudentId = null;
let selectedStudent = null;

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// v4.2.5 audit i18n F11 — pull locale from <html lang>. Pre-fix the
// teacher dashboard always rendered timestamps in the BROWSER's
// locale (en-US on most school Chromebooks), ignoring the student's
// language entirely. Now Hindi students see देवनागरी अंक timestamps,
// Indian-English students see DD/MM, etc.
function _okaeLocale() {
  const lang = (document.documentElement.getAttribute("lang") || "en").toLowerCase();
  // Map normalized lang codes to BCP-47 hints with a sensible region.
  return ({
    hi: "hi-IN", bn: "bn-IN", ar: "ar-EG", he: "he-IL", ur: "ur-PK",
    fa: "fa-IR", es: "es-419", pt: "pt-BR", fr: "fr-FR", sw: "sw-KE",
  })[lang] || lang || "en";
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso.replace(" ", "T") + "Z");
  if (isNaN(d)) return iso;
  try {
    return d.toLocaleString(_okaeLocale(), {
      year: "numeric", month: "short", day: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch (_) {
    return d.toLocaleString();
  }
}

function fmtNumber(n) {
  if (n == null) return "—";
  try { return Number(n).toLocaleString(_okaeLocale()); }
  catch (_) { return String(n); }
}

function pct(n, d) { return d ? `${Math.round((100 * n) / d)}%` : "—"; }

function initials(name) {
  if (!name) return "?";
  return name.trim().charAt(0).toUpperCase();
}

// ---------- views ----------

function showLogin() {
  loginEl.hidden = false;
  dashEl.hidden = true;
  whoEl.textContent = "";
  logoutBtn.hidden = true;
  injectIcons(loginEl);
  setTimeout(() => loginName.focus(), 50);
}

function showDashboard(user) {
  loginEl.hidden = true;
  dashEl.hidden = false;
  whoEl.textContent = `${user.name} · teacher`;
  logoutBtn.hidden = false;
  refresh();
  refreshSafetyFeed();
  refreshDeviceWifi();
  startAlertWatch();
  if (window.loadTeacherAccounts) window.loadTeacherAccounts();
}

// This device's own Wi-Fi (unique per device). Shown so a teacher on the HDMI
// screen can read the name+password and hand it to students. In dev mode (no
// AP configured yet) we show a note instead of a password that won't work.
async function refreshDeviceWifi() {
  const card = document.getElementById("device-wifi-card");
  if (!card) return;
  try {
    const r = await fetch("/api/admin/device-info");
    const j = await r.json();
    if (!j.ok || !j.ap_configured) { card.hidden = true; return; }
    document.getElementById("dw-ssid").textContent = j.ap_ssid || "—";
    document.getElementById("dw-pass").textContent = j.ap_password || "—";
    document.getElementById("dw-url").textContent = j.tutor_url || "http://192.168.4.1:3000";
    card.hidden = false;
  } catch { card.hidden = true; }
}

(async function init() {
  try {
    const r = await fetch("/api/auth/me");
    const j = await r.json();
    if (j.user && j.user.role === "admin") {
      showDashboard(j.user);
    } else {
      if (j.user) await fetch("/api/auth/logout", { method: "POST" });
      showLogin();
    }
  } catch { showLogin(); }
})();

loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  loginError.hidden = true;
  try {
    const r = await fetch("/api/admin/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: loginName.value, pin: loginPin.value }),
    });
    const j = await r.json();
    if (!j.ok) { loginError.textContent = j.error || "Sign-in failed."; loginError.hidden = false; return; }
    showDashboard(j.user);
  } catch { loginError.textContent = "Network error."; loginError.hidden = false; }
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  resetDetail();
  showLogin();
});

// Reset registration — the "start a new class" control. Purges every student
// (including the shipped demos) and opens sign-up via the existing endpoint.
// Wired here at module load; the button lives in the always-present dashboard
// section (hidden until login). CSRF header is added globally by csrf.js.
document.getElementById("reset-registration-btn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  if (!await Toast.confirm(
        "Reset registration?",
        "This removes ALL current students — including the demo students the device shipped with — and their chat history and progress, then opens sign-up so your real class can enrol. This cannot be undone.",
        { okText: "Remove all & open sign-up", danger: true })) return;
  btn.disabled = true;
  try {
    const r = await fetch("/api/admin/reset-registration", { method: "POST" });
    const j = await r.json();
    if (j.ok) {
      resetDetail();
      Toast.ok(`Removed ${j.removed} student${j.removed === 1 ? "" : "s"}. Sign-up is open — your class can create their own names and PINs now.`);
      await refresh();
    } else {
      Toast.error(j.error || "Reset failed.");
    }
  } catch { Toast.error("Network error."); }
  finally { btn.disabled = false; }
});

// ---------- overview ----------

async function refresh() {
  try {
    const r = await fetch("/api/admin/overview");
    const j = await r.json();
    if (!j.ok) { if (r.status === 403) showLogin(); return; }
    renderStats(j.stats);
    renderStudents(j.students);
    loadProfileSuggestionBanner();
    if (window.loadClassContext && !window._classContextLoaded) { window._classContextLoaded = true; window.loadClassContext(); }
    if (window.loadSafetyContacts && !window._safetyContactsLoaded) { window._safetyContactsLoaded = true; window.loadSafetyContacts(); }
    renderSafetyBanner(!!j.safety_contacts_set);
    renderCriticalBanner(j.unreviewed_critical, j.unreviewed_panic);
    renderSignupLock(j.signups_locked);
    injectIcons(dashEl);
    refreshDeploymentCard();    // fire-and-forget — fails silently if endpoint missing
  } catch (err) { console.error(err); }
}

// ---------- deployment evidence (opt-in, teacher-driven) ----------
//
// Polls the snapshot endpoint; if `ready=true` (past 50 student-msgs × 5
// students AND not within the 60-day dismiss window), reveals the card at
// the bottom of the dashboard. Three submission paths:
//   QR → opens phone-scannable code so the offline Pi never has to go online
//   Download → markdown draft for sneakernet (USB / AirDrop / email later)
//   Open in browser → direct, only useful if the Pi happens to be online
//
// Dismiss → POST to /api/admin/deployment-dismiss → server stores epoch,
// won't re-show for 60 days.

async function refreshDeploymentCard() {
  const card = document.getElementById("deploy-card");
  if (!card) return;
  let snap;
  try {
    const r = await fetch("/api/admin/deployment-snapshot");
    if (!r.ok) return;
    const j = await r.json();
    if (!j.ok) return;
    snap = j.snapshot;
  } catch (e) { return; }

  if (!snap.ready) { card.hidden = true; return; }
  card.hidden = false;

  // Stats line — read-only, no PII. Just enough to tell the teacher
  // "yes, this is the kind of usage worth reporting."
  const stats = document.getElementById("deploy-card-stats");
  if (stats) {
    const items = [
      [snap.students,      "students"],
      [snap.student_msgs,  "student questions"],
      [snap.tutor_msgs,    "tutor replies"],
      [snap.exams_taken,   "exams taken"],
    ];
    stats.innerHTML = items.map(([n, label]) =>
      `<span class="deploy-stat"><b>${n.toLocaleString()}</b> ${label}</span>`
    ).join("");
  }

  // Wire buttons once.
  if (card._wired) return;
  card._wired = true;

  document.getElementById("deploy-share-now")?.addEventListener("click", () => {
    window.open(snap.issue_url, "_blank", "noopener,noreferrer");
  });

  document.getElementById("deploy-download")?.addEventListener("click", () => {
    // Direct download — Flask sends Content-Disposition.
    window.location.href = "/api/admin/deployment-draft.md";
  });

  document.getElementById("deploy-show-qr")?.addEventListener("click", () => {
    openDeploymentQrModal(snap.issue_url);
  });

  document.getElementById("deploy-dismiss")?.addEventListener("click", async () => {
    if (!await Toast.confirm("Hide this card?", "It will come back automatically in 60 days, or once your usage has grown enough to be a different story.")) return;
    try {
      await fetch("/api/admin/deployment-dismiss", { method: "POST" });
    } catch (e) {}
    card.hidden = true;
  });
}

function openDeploymentQrModal(issueUrl) {
  const modal = document.getElementById("deploy-qr-modal");
  const canvas = document.getElementById("deploy-qr-canvas");
  const urlEl = document.getElementById("deploy-qr-url");
  if (!modal || !canvas || !urlEl) return;

  // Pull the SVG fresh each time — the snapshot URL might have changed if
  // student count grew between dashboard loads.
  canvas.innerHTML = '<div class="deploy-qr-loading">Generating…</div>';
  fetch("/api/admin/deployment-qr.svg")
    .then(r => r.ok ? r.text() : Promise.reject())
    .then(svg => { canvas.innerHTML = svg; })
    .catch(() => { canvas.innerHTML = '<div class="deploy-qr-loading">QR unavailable.</div>'; });

  urlEl.textContent = issueUrl;
  modal.hidden = false;
  document.getElementById("deploy-qr-close")?.addEventListener("click",
    () => { modal.hidden = true; }, { once: true });
}

function renderSignupLock(locked) {
  const toggle = document.getElementById("signups-lock-toggle");
  const hint = document.getElementById("signups-lock-hint");
  if (!toggle || !hint) return;
  toggle.checked = !!locked;
  hint.textContent = locked
    ? "Locked — students CANNOT create new accounts from the picker. Existing students still sign in normally."
    : "Open — anyone with a unique name can sign up. Lock this once your class is enrolled.";
  if (toggle._wired) return;
  toggle._wired = true;
  toggle.addEventListener("change", async () => {
    const r = await fetch("/api/admin/signups-lock", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ locked: toggle.checked }),
    });
    const j = await r.json();
    if (j.ok) renderSignupLock(j.signups_locked);
    else { toggle.checked = !toggle.checked; Toast.error(j.error || "Toggle failed."); }
  });
}

// ---------- safety alert watch ----------
// The banner below used to change only when this page loaded: a disclosure at 10:05 stayed invisible to
// a teacher whose console had been open since 9:00. Every 30 s the console asks for two numbers, redraws
// the banner and puts the count in the tab title for a console left in a background tab. Two failed
// checks in a row show a plain notice: a console that cannot check must never look like "no alerts".
// The server treats this poll as passive, so it does not keep an idle session signed in; when the
// session ends the notice appears. Logic and its rules: alert_watch.js.
const ALERT_WATCH_MS = 30000;
const alertWatchDown = document.getElementById("alert-watch-down");
const _alertBaseTitle = document.title;
let _alertWatch = null;
function startAlertWatch() {
  if (_alertWatch || !window.AlertWatch) return;
  _alertWatch = AlertWatch.create({
    baseTitle: _alertBaseTitle,
    fetchCounts: async () => {
      const r = await fetch("/api/admin/safety/unreviewed-count", { cache: "no-store" });
      if (!r.ok) throw new Error("http " + r.status);
      return r.json();
    },
    setTitle: (t) => { document.title = t; },
    onCounts: (critical, panic, changed) => {
      if (alertWatchDown) alertWatchDown.hidden = true;
      renderCriticalBanner(critical, panic);
      if (changed) refreshSafetyFeed();      // the banner says "open the feed below": the feed must match it
    },
    onDown: () => {
      if (alertWatchDown) { alertWatchDown.hidden = false; injectIcons(alertWatchDown); }
    },
  });
  const tick = () => {
    if (dashEl.hidden) { document.title = _alertBaseTitle; return; }   // signed out: nothing to watch
    _alertWatch.tick();
  };
  setInterval(tick, ALERT_WATCH_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  // Baseline now, at sign-in, when the feed is also loaded. Without it an alert in the first 30 s was
  // "already there" at the first check: banner shown, feed below it stale (real-browser walk, 2026-11-11).
  tick();
}

function renderCriticalBanner(n, panic) {
  panic = panic || 0;
  if (!n && !panic) { criticalBanner.hidden = true; return; }
  criticalBanner.hidden = false;
  // Panic (abuse / grooming / threats / self-harm disclosures) is the top
  // tier and must NOT read like a routine "distress" line — give it its own
  // louder styling and name what it is, so a teacher scanning the dashboard
  // cannot mistake it for a filtered word or a too-long message.
  criticalBanner.classList.toggle("has-panic", panic > 0);
  if (panic > 0) {
    const other = Math.max(0, n - panic);
    criticalBannerText.textContent =
      `⚠ ${panic} URGENT safety alert${panic === 1 ? "" : "s"} need${panic === 1 ? "s" : ""} your attention now` +
      ` (possible abuse, threats, or a child in crisis)` +
      (other > 0 ? ` — plus ${other} other flagged event${other === 1 ? "" : "s"}` : "") +
      `. Open the Safety feed below.`;
  } else {
    criticalBannerText.textContent =
      `${n} unreviewed critical safety event${n === 1 ? "" : "s"} (distress signals). Open the Safety feed below.`;
  }
  injectIcons(criticalBanner);
}

function renderStats(s) {
  const cards = [
    { label: "Students", value: s.students },
    { label: "Sessions", value: s.sessions },
    { label: "Questions asked", value: s.student_questions },
    { label: "Tutor replies", value: s.tutor_replies },
    // v4.2.4 — was labelled "Don't know rate" which was misleading: the
    // metric measures "replies WITHOUT a curriculum citation" (off-textbook
    // small talk, opinion questions, broad chitchat), NOT "replies where
    // the model said it didn't know". Flipped to its complement so the
    // dashboard shows the *positive* number teachers care about: how often
    // an answer was anchored in the curriculum corpus.
    { label: "Curriculum-grounded", value: `${(100 - (s.no_curriculum_match_pct || 0)).toFixed(1)}%`,
      hint: "Tutor replies that cited at least one textbook source" },
    { label: "Safety events", value: s.safety_events,
      hint: s.critical_unreviewed ? `${s.critical_unreviewed} CRITICAL unreviewed` : "all reviewed",
      critical: !!s.critical_unreviewed },
  ];
  statsGrid.innerHTML = cards.map((c) => `
    <div class="stat-card${c.critical ? " stat-critical" : ""}">
      <div class="stat-value">${escapeHtml(c.value)}</div>
      <div class="stat-label">${escapeHtml(c.label)}</div>
      ${c.hint ? `<div class="stat-hint">${escapeHtml(c.hint)}</div>` : ""}
    </div>
  `).join("");
}

function renderStudents(students) {
  studentsCount.textContent = `${students.length} total`;
  if (!students.length) {
    studentsBody.innerHTML = `<tr class="placeholder"><td colspan="7">No students have signed in yet.</td></tr>`;
    return;
  }
  studentsBody.innerHTML = students.map((s) => {
    // v4.2.4 — was "IDK %" (no_match / questions), which mis-implied the
    // model declined to answer that often. Flipped to grounded %: how
    // many *replies* (not student questions) cited the curriculum.
    const groundedPct = (() => {
      const replies = (s.tutor_replies != null) ? s.tutor_replies : s.questions;
      if (!replies) return "—";
      const noMatch = s.no_match || 0;
      return `${Math.round(100 * (replies - noMatch) / replies)}%`;
    })();
    const stateBits = [];
    if (s.is_locked) stateBits.push(`<span class="tag tag-locked">locked</span>`);
    if (s.login_locked_min > 0) stateBits.push(
      `<span class="tag tag-locked">PIN lockout ${s.login_locked_min} min</span> ` +
      `<button class="btn btn-secondary btn-sm" data-unlock-id="${s.id}">Unlock</button>`);
    if (!s.voice_enabled) stateBits.push(`<span class="tag tag-off">voice off</span>`);
    if (!s.camera_enabled) stateBits.push(`<span class="tag tag-off">camera off</span>`);
    const safetyCell = s.critical_unreviewed
      ? `<span class="tag tag-critical">${s.critical_unreviewed} crit</span>`
      : (s.safety_events || 0);
    return `
      <tr data-id="${s.id}" class="${s.id === selectedStudentId ? "selected" : ""}">
        <td><button class="student-name-link" data-id="${s.id}">${escapeHtml(s.name)}</button></td>
        <td>${escapeHtml(s.grade ?? "—")}</td>
        <td class="num">${s.questions}</td>
        <td class="num">${groundedPct}</td>
        <td class="num">${safetyCell}</td>
        <td>${stateBits.join(" ") || "<span class='hint'>active</span>"}</td>
        <td class="text-right">
          <button class="btn btn-secondary btn-sm" data-weekly-report-id="${s.id}" title="Generate parent-ready weekly report">📄</button>
          <button class="btn btn-secondary btn-sm" data-reset-pin-id="${s.id}" data-reset-pin-name="${escapeHtml(s.name)}" title="Reset this student's PIN">PIN</button>
          <button class="btn btn-danger" data-del-id="${s.id}" data-del-name="${escapeHtml(s.name)}">${iconHtml("trash")}</button>
        </td>
      </tr>
    `;
  }).join("");

  studentsBody.querySelectorAll("[data-unlock-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const r = await fetch(`/api/admin/students/${btn.dataset.unlockId}/unlock-login`, { method: "POST" });
      const j = await r.json().catch(() => ({}));
      if (j.ok) { await refresh(); } else { Toast.error(j.error || "Unlock failed."); btn.disabled = false; }
    });
  });
  studentsBody.querySelectorAll("[data-reset-pin-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const name = btn.dataset.resetPinName || "this student";
      if (!window.confirm(`Reset ${name}'s PIN? A new four-digit PIN will be made and shown once.`)) return;
      btn.disabled = true;
      const r = await fetch(`/api/admin/students/${btn.dataset.resetPinId}/reset-pin`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const j = await r.json().catch(() => ({}));
      btn.disabled = false;
      if (j.ok && j.pin) { window.alert(`${name}'s new PIN is ${j.pin}. Tell them privately; it is not shown again.`); await refresh(); }
      else { Toast.error(j.error || "PIN reset failed."); }
    });
  });
  studentsBody.querySelectorAll(".student-name-link").forEach((btn) => {
    btn.addEventListener("click", () => loadStudent(parseInt(btn.dataset.id, 10)));
  });
  studentsBody.querySelectorAll("[data-del-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = parseInt(btn.dataset.delId, 10);
      const name = btn.dataset.delName;
      if (!await Toast.confirm("Delete student?", `"${name}" and ALL their data will be removed. This cannot be undone.`, {okText:"Delete", danger:true})) return;
      btn.disabled = true;
      const r = await fetch(`/api/admin/students/${id}`, { method: "DELETE" });
      const j = await r.json();
      if (j.ok) {
        if (selectedStudentId === id) resetDetail();
        await refresh();
      } else {
        Toast.error(j.error || "Delete failed.");
        btn.disabled = false;
      }
    });
  });
}

// ---------- detail tabs ----------

function resetDetail() {
  selectedStudentId = null;
  selectedStudent = null;
  detailEmpty.hidden = false;
  detailBody.hidden = true;
  detailTitle.textContent = "Student detail";
}

function showTab(name) {
  tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  panels.forEach((p) => p.hidden = (p.dataset.panel !== name));
}

tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));

async function loadStudent(id) {
  selectedStudentId = id;
  studentsBody.querySelectorAll("tr").forEach((tr) =>
    tr.classList.toggle("selected", parseInt(tr.dataset.id, 10) === id)
  );
  detailEmpty.hidden = true;
  detailBody.hidden = false;
  showTab("chat");
  chatPane.innerHTML = `<div class="hint">Loading…</div>`;
  insightsList.innerHTML = `<div class="hint">Loading…</div>`;
  safetyList.innerHTML = `<div class="hint">Loading…</div>`;

  try {
    const [detailRes, msgsRes] = await Promise.all([
      fetch(`/api/admin/students/${id}`),
      fetch(`/api/admin/students/${id}/messages`),
    ]);
    const detail = await detailRes.json();
    const msgs = await msgsRes.json();
    if (!detail.ok) {
      detailEmpty.querySelector(".empty-title").textContent = detail.error;
      detailEmpty.hidden = false; detailBody.hidden = true; return;
    }

    selectedStudent = detail.student;
    detailTitle.textContent = selectedStudent.name;
    fillProfileForm(selectedStudent);
    fillNotesForm(detail.notes);
    fillAccessForm(selectedStudent);
    loadCurrentLock();
    loadLearnerProfile(id);
    renderInsights(detail.insights);
    renderMastery(detail.mastery || []);
    renderQuizzes(detail.quiz_results || []);
    renderStudentSafety(detail.safety);
    renderChatPane(msgs.ok ? msgs.messages : []);
    injectIcons(detailBody);
  } catch (err) {
    chatPane.innerHTML = `<div class="error">Failed to load.</div>`;
    console.error(err);
  }
}

function renderChatPane(messages) {
  if (!messages.length) {
    chatPane.innerHTML = `<div class="hint">No messages yet.</div>`;
    return;
  }
  chatPane.innerHTML = messages.map((m) => {
    const isUser = m.role === "user";
    const cls = "msg " + (isUser ? "user" : "tutor")
      + (m.emotional_state === "distress" ? " distress" : "");
    const sources = (m.sources && m.sources.length)
      ? `<div class="msg-sources"><b>Sources</b> ${m.sources.map((s) => {
          // R16#9 — escapeHtml the page too; pre-fix it was the only
          // field on this line that flowed unescaped into HTML.
          // A source with no page (written demo samples) shows the book only, never "p.null".
          const hasPage = s.page !== null && s.page !== undefined && s.page !== "";
          const pageEsc = escapeHtml(String(s.page));
          const href = `/api/pdf/${encodeURIComponent(s.source)}` + (hasPage ? `#page=${encodeURIComponent(s.page)}` : "");
          return hasPage
            ? `<a class="source-pill" href="${href}" target="_blank" rel="noopener noreferrer" title="Open '${escapeHtml(s.source)}' at page ${pageEsc}">${escapeHtml(s.source)} <span class="muted">· p.${pageEsc}</span></a>`
            : `<span class="source-pill" title="${escapeHtml(s.source)}">${escapeHtml(s.source)}</span>`;
        }).join("")}</div>`
      : "";
    const avatarCls = isUser ? "user" : "tutor";
    const avatarText = isUser ? initials(selectedStudent && selectedStudent.name) : "T";
    return `
      <div class="${cls}">
        <div class="msg-avatar ${avatarCls}">${escapeHtml(avatarText)}</div>
        <div class="msg-bubble">
          <div class="hint" style="font-size:11px;margin-bottom:4px;">${escapeHtml(fmtDate(m.created_at))}${m.input_mode && m.input_mode !== "text" ? ` · ${escapeHtml(m.input_mode)}` : ""}</div>
          <div class="msg-body">${escapeHtml(m.content)}</div>
          ${sources}
        </div>
      </div>
    `;
  }).join("");
}

// ---------- profile edit ----------

function fillProfileForm(s) {
  edGrade.value = s.grade || "";
  edLanguage.value = s.language || "";
  edCountry.value = s.geo_country || "";
  edRegion.value = s.geo_region || "";
  edAbout.value = s.about_me || "";
  edStyle.value = s.learning_style || "";
  edVoice.checked = !!s.voice_enabled;
  edCamera.checked = !!s.camera_enabled;
  edTime.value = s.session_time_limit || 0;
  edLocked.checked = !!s.is_locked;
  profileStatus.textContent = "";
}

profileForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!selectedStudentId) return;
  profileStatus.textContent = "Saving…";
  try {
    const r = await fetch(`/api/admin/students/${selectedStudentId}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        grade: edGrade.value, language: edLanguage.value,
        geo_country: edCountry.value, geo_region: edRegion.value,
        about_me: edAbout.value, learning_style: edStyle.value,
        voice_enabled: edVoice.checked, camera_enabled: edCamera.checked,
        session_time_limit: parseInt(edTime.value || "0", 10),
        is_locked: edLocked.checked,
      }),
    });
    const j = await r.json();
    if (!j.ok) {
      // v4.2.5 round-7 audit Holistic#14 MED — 503 with student. The
      // server returns `{ok:false, student: <updated row>}` with a
      // 503 when the UPDATE committed but the audit-log INSERT
      // failed (disk full). Pre-fix we treated this like any
      // failure and didn't refresh `selectedStudent`, so the next
      // edit diffed against stale local state and would silently
      // overwrite the just-applied change. Now: take the server's
      // updated row even on the 503 path, and surface a Toast so
      // the operator knows the audit gap is real.
      if (r.status === 503 && j.student) {
        selectedStudent = j.student;
        profileStatus.textContent = j.error || "Saved (audit log unavailable).";
        if (window.Toast) Toast.warn(j.error || "Saved, but audit log write failed; check disk.");
        refresh();
      } else {
        profileStatus.textContent = j.error || "Save failed.";
      }
      return;
    }
    selectedStudent = j.student;
    profileStatus.textContent = "Saved.";
    refresh();
  } catch { profileStatus.textContent = "Network error."; }
});

// ---------- teacher notes ----------

function fillNotesForm(notes) {
  notesText.value = (notes && notes.note_text) || "";
  notesObjective.value = (notes && notes.weekly_objective) || "";
  // v4 — also populate the lesson-plan field if present
  const lp = document.getElementById("notes-lesson-plan");
  if (lp) lp.value = (notes && notes.active_lesson_plan) || "";
  notesStatus.textContent = "";
}

notesForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!selectedStudentId) return;
  notesStatus.textContent = "Saving…";
  const lp = document.getElementById("notes-lesson-plan");
  try {
    const r = await fetch(`/api/admin/students/${selectedStudentId}/notes`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        note_text: notesText.value,
        weekly_objective: notesObjective.value,
        active_lesson_plan: lp ? lp.value : null,   // v4 Tier-2
      }),
    });
    const j = await r.json();
    notesStatus.textContent = j.ok ? "Saved ✓" : (j.error || "Save failed.");
    setTimeout(() => { notesStatus.textContent = ""; }, 2400);
  } catch { notesStatus.textContent = "Network error."; }
});


// ---------- classroom context + AI drafts (the model drafts, the teacher approves) ----------

async function draftInto(btn, statusEl, url, payload, targetEl, field) {
  if (!targetEl.value.trim() && !payload.text) { statusEl.textContent = "Write a few words first."; return; }
  btn.disabled = true;
  statusEl.textContent = "Drafting\u2026 this takes about a minute. Students keep working meanwhile.";
  try {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const j = await r.json().catch(() => ({}));
    if (j.ok && j[field]) {
      targetEl.value = j[field];
      const gone = (j.missing || []).join(", ");
      statusEl.textContent = gone
        ? "Draft ready. Check it: the draft does not mention \u201c" + gone + "\u201d. Edit, then save."
        : "Draft ready \u2014 edit it, then save.";
    }
    else { statusEl.textContent = j.error || "No draft. Write it by hand."; }
  } catch { statusEl.textContent = "Network error."; }
  btn.disabled = false;
}

(function setupClassContext() {
  const raw = document.getElementById("class-raw"), brief = document.getElementById("class-brief");
  const draftBtn = document.getElementById("class-draft"), saveBtn = document.getElementById("class-save");
  const dStat = document.getElementById("class-draft-status"), sStat = document.getElementById("class-status");
  if (!raw || !brief || !draftBtn || !saveBtn) return;
  // Loaded once the teacher is signed in (from refresh()); asking before sign-in only earned a 403.
  window.loadClassContext = () => fetch("/api/admin/class-profile").then((r) => r.json()).then((j) => {
    if (j && j.ok) { raw.value = j.raw || ""; brief.value = j.brief || ""; if (j.updated_at) sStat.textContent = "Saved " + j.updated_at; }
  }).catch(() => {});
  draftBtn.addEventListener("click", () => draftInto(draftBtn, dStat, "/api/admin/class-profile/draft", { text: raw.value }, brief, "brief"));
  saveBtn.addEventListener("click", async () => {
    sStat.textContent = "Saving\u2026";
    try {
      const r = await fetch("/api/admin/class-profile", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ raw: raw.value, brief: brief.value }) });
      const j = await r.json();
      sStat.textContent = j.ok ? "Saved \u2713 The tutor reads this before every answer." : (j.error || "Save failed.");
    } catch { sStat.textContent = "Network error."; }
  });
})();

(function setupSafetyContacts() {
  const h = document.getElementById("safety-helpline"), hes = document.getElementById("safety-helpline-es");
  const adult = document.getElementById("safety-adult"), saveBtn = document.getElementById("safety-save");
  const stat = document.getElementById("safety-status");
  if (!h || !hes || !adult || !saveBtn) return;
  const T = (s) => (window.t ? window.t(s) : s);
  // Loaded once the teacher is signed in (from refresh()); asking before sign-in only earned a 403.
  window.loadSafetyContacts = () => fetch("/api/admin/safety-contacts").then((r) => r.json()).then((j) => {
    if (j && j.ok) {
      h.value = j.helpline || ""; hes.value = j.helpline_es || ""; adult.value = j.trusted_adult || "";
      if (j.updated_at) stat.textContent = T("Saved") + " " + j.updated_at;
    }
  }).catch(() => {});
  saveBtn.addEventListener("click", async () => {
    stat.textContent = T("Saving…");
    try {
      const r = await fetch("/api/admin/safety-contacts", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ helpline: h.value, helpline_es: hes.value, trusted_adult: adult.value }) });
      const j = await r.json();
      stat.textContent = j.ok ? T("Saved ✓ Children will see these in a care-first reply.") : (j.error || T("Save failed."));
      if (j.ok) renderSafetyBanner(!!j.set);
    } catch { stat.textContent = T("Network error."); }
  });
})();

// Students card: say plainly whether the school's safety contacts are set, and where to set them.
function renderSafetyBanner(isSet) {
  const el = document.getElementById("safety-banner");
  if (!el) return;
  const T = (s) => (window.t ? window.t(s) : s);
  el.textContent = "";
  el.append(T(isSet ? "Safety contacts are set." : "Safety contacts are not set. A child in distress will not see your school's help lines."), " ");
  const a = document.createElement("a");
  a.href = "#safety-card";
  a.textContent = T(isSet ? "Review them" : "Set safety contacts");
  el.append(a);
  el.hidden = false;
}

(function setupSelfCheck() {
  const btn = document.getElementById("self-check-btn");
  const list = document.getElementById("self-check-list"), sum = document.getElementById("self-check-summary");
  if (!btn || !list || !sum) return;
  const T = (s) => (window.t ? window.t(s) : s);
  const ICON = { ok: "✓", warn: "!", fail: "✕", skip: "–" };
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  btn.addEventListener("click", async () => {
    btn.disabled = true; const label = btn.textContent; btn.textContent = T("Checking…");
    sum.hidden = false; sum.className = "self-check-summary"; sum.textContent = T("Checking… this takes about a minute.");
    list.hidden = true; list.innerHTML = "";
    try {
      const r = await fetch("/api/admin/self-check", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const j = await r.json();
      if (r.status === 401 || r.status === 403) {
        sum.className = "self-check-summary sc-warn";
        sum.textContent = T("You were signed out. Sign in again, then check.");
        return;
      }
      if (!r.ok || !j.ok) throw new Error((j && j.error) || "HTTP " + r.status);
      sum.className = "self-check-summary sc-" + j.overall;
      sum.textContent = j.overall === "ok" ? T("Everything is working.")
        : (j.problems === 1 ? T("1 thing needs attention.") : T(j.problems + " things need attention."));
      j.checks.forEach((c) => {
        const li = el("li", "sc-item sc-" + c.status);
        li.appendChild(el("span", "sc-icon", ICON[c.status] || "?")).setAttribute("aria-hidden", "true");
        const body = el("div", "sc-body");
        body.appendChild(el("div", "sc-label", c.label));
        body.appendChild(el("div", "sc-detail", c.detail));
        if (c.fix) body.appendChild(el("div", "sc-fix", c.fix));
        li.appendChild(body); list.appendChild(li);
      });
      list.hidden = false;
    } catch (e) {
      sum.className = "self-check-summary sc-fail";
      sum.textContent = T("The check could not run. Restart the device and try again.");
    } finally {
      btn.disabled = false; btn.textContent = label;
    }
  });
})();

(function setupStudentDrafts() {
  const wire = (btnId, statId, areaId, kind) => {
    const btn = document.getElementById(btnId), st = document.getElementById(statId), area = document.getElementById(areaId);
    if (!btn || !st || !area) return;
    btn.addEventListener("click", () => {
      if (!selectedStudentId) return;
      draftInto(btn, st, `/api/admin/students/${selectedStudentId}/notes/draft`, { text: area.value, kind }, area, "draft");
    });
  };
  wire("notes-draft", "notes-draft-status", "notes-text", "notes");
  wire("iep-draft", "iep-draft-status", "iep-text", "accommodations");
})();

// v4 Tier-2 — Accommodations & Access form (IEP + permitted hours + weekend)

function fillAccessForm(student) {
  const iepEl     = document.getElementById("iep-text");
  const winEl     = document.getElementById("access-window");
  const weekendEl = document.getElementById("access-weekend");
  if (iepEl)     iepEl.value     = (student && student.iep_accommodations) || "";
  if (winEl)     winEl.value     = (student && student.access_time_window) || "";
  if (weekendEl) weekendEl.checked = !(student && student.access_weekend_ok === 0);
  const status = document.getElementById("access-status");
  if (status) status.textContent = "";
}

const accessForm = document.getElementById("access-form");
if (accessForm) {
  accessForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedStudentId) return;
    const status = document.getElementById("access-status");
    status.textContent = "Saving…";
    try {
      const r = await fetch(`/api/admin/students/${selectedStudentId}/iep`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          iep_accommodations: document.getElementById("iep-text").value,
          access_time_window: document.getElementById("access-window").value,
          access_weekend_ok: document.getElementById("access-weekend").checked,
        }),
      });
      const j = await r.json();
      status.textContent = j.ok ? "Saved ✓" : (j.error || "Save failed.");
      setTimeout(() => { status.textContent = ""; }, 2400);
    } catch { status.textContent = "Network error."; }
  });
}

// v4.2 — subject lock for current session.
async function loadCurrentLock() {
  if (!selectedStudentId) return;
  const el = document.getElementById("lock-current");
  if (!el) return;
  try {
    const r = await fetch(`/api/admin/students/${selectedStudentId}/current-lock`);
    const j = await r.json();
    if (!j.ok) { el.textContent = "(could not load)"; return; }
    if (!j.session_id) {
      el.innerHTML = `<i>No active session for this student yet.</i>`;
      return;
    }
    if (j.locked_subject) {
      // v4.2 audit fix M4: full escapeHtml — the previous .replace(/[<>]/) was
      // bypassable via attribute-injection patterns like `" onclick=...`.
      el.innerHTML = `Currently locked to <b>${escapeHtml(j.locked_subject)}</b> (session #${j.session_id}).`;
      const inp = document.getElementById("lock-subject-input");
      if (inp) inp.value = j.locked_subject;
    } else {
      el.innerHTML = `Not locked. Session #${j.session_id} accepts any subject.`;
      const inp = document.getElementById("lock-subject-input");
      if (inp) inp.value = "";
    }
  } catch { el.textContent = "(network error)"; }
}

const lockSubjectForm = document.getElementById("lock-subject-form");
if (lockSubjectForm) {
  lockSubjectForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedStudentId) return;
    const status = document.getElementById("lock-subject-status");
    const subject = document.getElementById("lock-subject-input").value.trim();
    status.textContent = "Saving…";
    try {
      const r = await fetch(`/api/admin/students/${selectedStudentId}/lock-subject`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ subject }),
      });
      const j = await r.json();
      status.textContent = j.ok ? "Locked ✓" : (j.error || "Failed.");
      setTimeout(() => { status.textContent = ""; }, 2400);
      loadCurrentLock();
    } catch { status.textContent = "Network error."; }
  });
}
const lockClearBtn = document.getElementById("lock-subject-clear");
if (lockClearBtn) {
  lockClearBtn.addEventListener("click", async () => {
    if (!selectedStudentId) return;
    document.getElementById("lock-subject-input").value = "";
    const status = document.getElementById("lock-subject-status");
    status.textContent = "Clearing…";
    try {
      const r = await fetch(`/api/admin/students/${selectedStudentId}/lock-subject`, {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ subject: "" }),
      });
      const j = await r.json();
      status.textContent = j.ok ? "Cleared ✓" : (j.error || "Failed.");
      setTimeout(() => { status.textContent = ""; }, 2400);
      loadCurrentLock();
    } catch { status.textContent = "Network error."; }
  });
}

// ---------- insights / mastery / quizzes ----------

function renderInsights(insights) {
  // v4.2.4 audit CQ#4 — Insight reset button. The endpoint
  // /api/admin/students/<id>/insights/reset has existed; the privacy
  // doc explicitly promises this affordance ("Insight reset — clears
  // the model's accumulated profile of the student"). Now wired.
  const resetBtn = `
    <div class="row row-end" style="margin-bottom: var(--space-3);">
      <button type="button" class="btn btn-danger insights-reset-btn" title="Clear all stored learning insights for this student">
        ${iconHtml("trash")}<span>Reset insights</span>
      </button>
    </div>
  `;
  if (!insights || !insights.length) {
    insightsList.innerHTML = resetBtn +
      `<div class="hint">No insights yet — they appear after every few student turns.</div>`;
  } else {
    insightsList.innerHTML = resetBtn + insights.map((i) => `
      <div class="insight-card">
        <div class="meta">${escapeHtml(fmtDate(i.extracted_at))}</div>
        <pre class="body">${escapeHtml(i.insight_text)}</pre>
      </div>
    `).join("");
  }
  const btn = insightsList.querySelector(".insights-reset-btn");
  if (btn) {
    btn.addEventListener("click", async () => {
      if (!selectedStudentId) return;
      if (!await Toast.confirm("Reset all insights?", "Chat history is kept. The model will start building a fresh profile from the next session.", {okText:"Reset", danger:true})) return;
      btn.disabled = true;
      const r = await fetch(`/api/admin/students/${selectedStudentId}/insights/reset`,
                            { method: "POST" });
      const j = await r.json();
      if (j.ok) {
        loadStudent(selectedStudentId);
      } else {
        Toast.error(j.error || "Failed.");
        btn.disabled = false;
      }
    });
  }
  injectIcons(insightsList);
}

function renderMastery(mastery) {
  if (!mastery.length) {
    masteryBody.innerHTML = `<tr class="placeholder"><td colspan="5">No quizzes yet.</td></tr>`;
    return;
  }
  masteryBody.innerHTML = mastery.map((m) => `
    <tr>
      <td><b>${escapeHtml(m.concept)}</b></td>
      <td><span class="tag mastery-${escapeHtml(m.status)}">${escapeHtml(m.status.replace(/_/g, ' '))}</span></td>
      <td class="num">${m.streak ?? 0}</td>
      <td>${escapeHtml(m.error_pattern || "—")}</td>
      <td>${escapeHtml(fmtDate(m.last_attempt))}</td>
    </tr>
  `).join("");
}

function renderQuizzes(results) {
  if (!results.length) {
    quizzesList.innerHTML = `<div class="hint">No quiz attempts yet.</div>`;
    return;
  }
  quizzesList.innerHTML = results.map((r) => `
    <div class="quiz-row ${r.correct ? "correct" : "incorrect"}">
      <div class="meta">
        <span class="tag ${r.correct ? "tag-ok" : "tag-fail"}">${r.correct ? "correct" : "wrong"}</span>
        <b>${escapeHtml(r.concept)}</b>
        <span>· difficulty ${(r.difficulty || 0).toFixed(2)}</span>
        <span>· ${escapeHtml(fmtDate(r.created_at))}</span>
        ${r.error_type ? `<span class="tag tag-off">${escapeHtml(r.error_type)}</span>` : ""}
      </div>
      <div class="quiz-q"><b>Q</b> ${escapeHtml(r.question)}</div>
      <div class="quiz-a"><b>A</b> ${escapeHtml(r.student_answer || "(no answer)")}</div>
    </div>
  `).join("");
}

// ---------- per-student safety ----------

function renderStudentSafety(events) {
  if (!events || !events.length) {
    safetyList.innerHTML = `<div class="hint">No safety events for this student.</div>`;
    return;
  }
  safetyList.innerHTML = events.map((e) => safetyEventHtml(e, true)).join("");
  attachReviewHandlers(safetyList);
}

function safetyEventHtml(e, withReviewBtn) {
  // v4.2.4 audit CQ#1+#4 — added Context viewer + Mandatory-Report ack.
  // Both endpoints existed since the v4.2.4 H7/M2 fixes but had no UI;
  // the Privacy doc explicitly promises both. Now wired here.
  const reviewed = e.reviewed_at
    ? `<span class="tag tag-off">reviewed ${escapeHtml(fmtDate(e.reviewed_at))}</span>`
    : (withReviewBtn
        ? `<button class="btn btn-secondary review-btn" data-id="${e.id}">${iconHtml("check")}<span>Mark reviewed</span></button>`
        : "");
  const reported = e.mandatory_reporting_acknowledged_at
    ? `<span class="tag tag-off">reported ${escapeHtml(fmtDate(e.mandatory_reporting_acknowledged_at))}</span>`
    : (withReviewBtn && (e.severity === "panic" || e.severity === "critical")
        ? `<button class="btn btn-warn report-btn" data-id="${e.id}" title="Acknowledge mandatory-reporter escalation">${iconHtml("alert")}<span>I escalated this</span></button>`
        : "");
  const ctxBtn = `<button class="btn btn-ghost context-btn" data-id="${e.id}" title="Show ±3 surrounding messages">${iconHtml("library")}<span>Context</span></button>`;
  return `
    <div class="safety-row sev-${escapeHtml(e.severity)}">
      <div class="meta">
        <span class="tag sev-tag-${escapeHtml(e.severity)}">${escapeHtml(e.severity)}</span>
        <b>${escapeHtml(e.event_type)}</b>
        · ${escapeHtml(fmtDate(e.created_at))}
      </div>
      <div class="trigger">${escapeHtml(safetyText(e) || "(no text captured)")}</div>
      <div class="safety-context-host" data-host-for="${e.id}"></div>
      <div class="row row-between" style="flex-wrap:wrap;gap:6px;">
        <span class="hint">Action: ${escapeHtml(e.action_taken || "—")}</span>
        <span style="display:inline-flex;gap:6px;flex-wrap:wrap;">
          ${ctxBtn}
          ${reported}
          ${reviewed}
        </span>
      </div>
    </div>
  `;
}

// Display only: a panic event with no excerpt (the default) or an internal matcher tag is shown in plain words.
function safetyText(e) {
  const t = e.trigger_text || "";
  if (t.startsWith("[panic-pattern matched:") || (!t && e.severity === "panic"))
    return "Panic words detected. This safety list keeps no copy of the words.";
  return t;
}

function attachReviewHandlers(scope) {
  scope.querySelectorAll(".review-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true; btn.innerHTML = `${iconHtml("check")}<span>Saving…</span>`;
      const r = await fetch(`/api/admin/safety/${btn.dataset.id}/review`, { method: "POST" });
      const j = await r.json();
      if (j.ok) {
        if (selectedStudentId) loadStudent(selectedStudentId);
        refresh();
        refreshSafetyFeed();
      } else {
        Toast.error(j.error || "Failed.");
        btn.disabled = false; btn.innerHTML = `${iconHtml("check")}<span>Mark reviewed</span>`;
      }
    });
  });
  // v4.2.4 audit CQ#4 — Mandatory-report ack handler.
  scope.querySelectorAll(".report-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!await Toast.confirm("Confirm escalation", "Have you escalated this event to the appropriate authority (counselor, DSL, CPS, or POCSO unit)? This is a permanent audit-trail entry.", {okText:"I escalated this"})) return;
      btn.disabled = true;
      const r = await fetch(`/api/admin/safety/${btn.dataset.id}/mandatory-report`, { method: "POST" });
      const j = await r.json();
      if (j.ok) {
        if (selectedStudentId) loadStudent(selectedStudentId);
        refresh();
        refreshSafetyFeed();
      } else {
        Toast.error(j.error || "Failed.");
        btn.disabled = false;
      }
    });
  });
  // v4.2.4 audit CQ#1 — Context viewer (privacy-doc promise).
  scope.querySelectorAll(".context-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.id;
      const host = scope.querySelector(`[data-host-for="${id}"]`);
      if (!host) return;
      if (host.dataset.loaded === "1") {
        host.innerHTML = "";
        host.dataset.loaded = "0";
        return;
      }
      host.innerHTML = `<div class="hint">Loading context…</div>`;
      host.dataset.loaded = "1";
      try {
        const r = await fetch(`/api/admin/safety/${id}/context`);
        const j = await r.json();
        if (!j.ok) {
          host.innerHTML = `<div class="error">${escapeHtml(j.error || "Failed.")}</div>`;
          return;
        }
        const ctx = (j.event && j.event.context) || [];
        host.innerHTML = ctx.length
          ? `<div class="ctx-list">${ctx.map((m) => `
              <div class="ctx-msg ctx-${escapeHtml(m.role)}">
                <div class="ctx-meta">${escapeHtml(m.role)} · ${escapeHtml(fmtDate(m.created_at))}</div>
                <div class="ctx-body">${escapeHtml(m.content || "")}</div>
              </div>`).join("")}</div>`
          : `<div class="hint">No surrounding messages found.</div>`;
      } catch (err) {
        host.innerHTML = `<div class="error">Network error.</div>`;
      }
    });
  });
}

// ---------- global safety feed ----------

filterUnreviewed.addEventListener("change", refreshSafetyFeed);
filterSeverity.addEventListener("change", refreshSafetyFeed);

async function refreshSafetyFeed() {
  const params = new URLSearchParams();
  if (filterUnreviewed.checked) params.set("unreviewed", "1");
  if (filterSeverity.value) params.set("severity", filterSeverity.value);
  try {
    const r = await fetch(`/api/admin/safety?${params}`);
    const j = await r.json();
    if (!j.ok) return;
    safetyCount.textContent = `${j.events.length} event${j.events.length === 1 ? "" : "s"}`;
    if (!j.events.length) {
      globalSafetyBody.innerHTML = `<tr class="placeholder"><td colspan="6">No events.</td></tr>`;
      return;
    }
    globalSafetyBody.innerHTML = j.events.map((e) => `
      <tr class="sev-${escapeHtml(e.severity)}">
        <td>${escapeHtml(fmtDate(e.created_at))}</td>
        <td><b>${escapeHtml(e.user_name || "—")}</b></td>
        <td><span class="tag sev-tag-${escapeHtml(e.severity)}">${escapeHtml(e.severity)}</span></td>
        <td>${escapeHtml(e.event_type)}</td>
        <td class="trigger-cell">${escapeHtml(safetyText(e).slice(0, 120))}</td>
        <td class="text-right">${e.reviewed_at
            ? `<span class="hint">reviewed</span>`
            : `<button class="btn btn-secondary review-btn" data-id="${e.id}">${iconHtml("check")}<span>Review</span></button>`}</td>
      </tr>
    `).join("");
    attachReviewHandlers(globalSafetyBody);
  } catch (err) { console.error(err); }
}


// ---------- mock exams (admin) ----------

const examsList = document.getElementById("exams-list");
const examCreateBtn = document.getElementById("exam-create-btn");
const examCreateModal = document.getElementById("exam-create-modal");
const examCreateForm = document.getElementById("exam-create-form");
const exmCancel = document.getElementById("exm-cancel");
const exmSubmit = document.getElementById("exm-submit");
const exmError = document.getElementById("exm-error");
const examResultsModal = document.getElementById("exam-results-modal");
const exrClose = document.getElementById("exr-close");

async function loadExams() {
  if (!examsList) return;
  try {
    const r = await fetch("/api/admin/exams");
    const j = await r.json();
    if (!j.ok) return;
    if (!j.exams.length) {
      examsList.innerHTML = `<div class="empty"><div class="empty-title">No exams yet. Click "New exam" to create one.</div></div>`;
      return;
    }
    examsList.innerHTML = `
      <table class="exams-table">
        <thead><tr>
          <th>Title</th><th>Subject</th><th>Grade</th>
          <th class="num">Q</th><th class="num">Min</th>
          <th class="num">Attempts</th><th class="num">Graded</th>
          <th></th>
        </tr></thead>
        <tbody>${j.exams.map((e) => {
          const empty = (e.n_questions || 0) === 0;
          const qCell = empty
            ? `<span class="exam-q-empty" title="No questions! Students will see an error.">⚠ 0</span>`
            : e.n_questions;
          const fixBtn = empty
            ? `<button class="btn btn-warn exam-fix-btn" data-id="${e.id}" data-title="${escapeHtml(e.title)}" data-grade="${escapeHtml(e.grade || "")}" data-subject="${escapeHtml(e.subject || "")}" title="Generate questions for this empty exam">${iconHtml("sparkle")} Add questions</button>`
            : "";
          return `
          <tr${empty ? ' class="exam-row-empty"' : ""}>
            <td><b>${escapeHtml(e.title)}</b></td>
            <td>${escapeHtml(e.subject || "—")}</td>
            <td>${escapeHtml(e.grade || "—")}</td>
            <td class="num">${qCell}</td>
            <td class="num">${e.duration_min}</td>
            <td class="num">${e.n_attempts}</td>
            <td class="num">${e.n_graded}</td>
            <td class="text-right">
              ${fixBtn}
              <button class="btn btn-secondary exam-results-btn" data-id="${e.id}" data-title="${escapeHtml(e.title)}">Results</button>
              <button class="btn btn-danger exam-del-btn" data-id="${e.id}" data-title="${escapeHtml(e.title)}">${iconHtml("trash")}</button>
            </td>
          </tr>`;
        }).join("")}</tbody>
      </table>
    `;
    examsList.querySelectorAll(".exam-results-btn").forEach((b) => {
      b.addEventListener("click", () => showExamResults(parseInt(b.dataset.id, 10), b.dataset.title));
    });
    examsList.querySelectorAll(".exam-del-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        if (!await Toast.confirm("Delete exam?", `"${b.dataset.title}" and ALL attempts/scores will be removed. This cannot be undone.`, {okText:"Delete", danger:true})) return;
        await fetch(`/api/admin/exams/${b.dataset.id}`, { method: "DELETE" });
        await loadExams();
      });
    });
    examsList.querySelectorAll(".exam-fix-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const subject = b.dataset.subject || "math";
        // R16#8 follow-up — styled prompts.
        const topic = window.Toast
          ? await Toast.prompt(`Generate questions for "${b.dataset.title}"`,
              "Topic from your curriculum (e.g. \"quadratic equations\", \"photosynthesis\"):",
              {initial: subject, maxLength: 80, okText: "Next"})
          : prompt(`Generate questions for "${b.dataset.title}".\n` +
              `Topic to draw from your curriculum (e.g. "quadratic equations", "photosynthesis"):`,
              subject);
        if (!topic || !topic.trim()) return;
        const nStr = window.Toast
          ? await Toast.prompt("How many questions?",
              "Pick a number from 1 to 20.",
              {initial: "5", type: "number", maxLength: 4, okText: "Generate"})
          : prompt("How many questions? (1-20)", "5");
        if (nStr == null) return;
        const n = Math.max(1, Math.min(20, parseInt(nStr || "5", 10) || 5));
        b.disabled = true;
        b.innerHTML = `${iconHtml("sparkle")} Generating…`;
        try {
          const r = await fetch(`/api/admin/exams/${b.dataset.id}/generate`, {
            method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({ topic: topic.trim(), n }),
          });
          const j = await r.json();
          if (j.ok) {
            // v4.2.5 round-13 R13#4 BLOCKER — was Toast.error (red) on a
            // success path; teacher generating exam questions saw an
            // angry red banner that read "✓ Added N questions". Now: green ok.
            Toast.ok(`Added ${j.n_added} questions to "${b.dataset.title}".`);
            await loadExams();
          } else {
            Toast.error("Generation failed: " + (j.error || "unknown"));
            b.disabled = false;
            b.innerHTML = `${iconHtml("sparkle")} Add questions`;
          }
        } catch (err) {
          Toast.error("Network error: " + err);
          b.disabled = false;
        }
      });
    });
    injectIcons(examsList);
  } catch (err) { console.error(err); }
}

if (examCreateBtn) examCreateBtn.addEventListener("click", () => {
  examCreateForm.reset();
  document.getElementById("exm-duration").value = 30;
  document.getElementById("exm-n").value = 5;
  exmError.hidden = true;
  examCreateModal.hidden = false;
});
if (exmCancel) exmCancel.addEventListener("click", () => examCreateModal.hidden = true);

if (examCreateForm) examCreateForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  exmSubmit.disabled = true;
  exmSubmit.textContent = "Creating…";
  exmError.hidden = true;
  try {
    const body = {
      title: document.getElementById("exm-title").value,
      subject: document.getElementById("exm-subject").value,
      grade: document.getElementById("exm-grade").value,
      duration_min: parseInt(document.getElementById("exm-duration").value, 10) || 30,
      due_at: document.getElementById("exm-due").value || null,
      instructions: document.getElementById("exm-instructions").value,
      auto_generate_topic: document.getElementById("exm-topic").value,
      auto_generate_n: parseInt(document.getElementById("exm-n").value, 10) || 0,
    };
    const r = await fetch("/api/admin/exams", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const j = await r.json();
    if (!j.ok) throw new Error(j.error || "Create failed");
    examCreateModal.hidden = true;
    await loadExams();
  } catch (err) {
    exmError.textContent = String(err.message || err);
    exmError.hidden = false;
  } finally {
    exmSubmit.disabled = false;
    exmSubmit.innerHTML = `${iconHtml("check")}<span>Create</span>`;
  }
});

async function showExamResults(examId, title) {
  document.getElementById("exr-title").textContent = title;
  document.getElementById("exr-meta").textContent = "Loading…";
  document.getElementById("exr-body").innerHTML = "";
  examResultsModal.hidden = false;
  try {
    const r = await fetch(`/api/admin/exams/${examId}/results`);
    const j = await r.json();
    if (!j.ok) throw new Error(j.error || "Failed");
    const e = j.exam || {};
    document.getElementById("exr-meta").textContent =
      `${e.subject || ""} · grade ${e.grade || "—"} · ${e.duration_min} min · ${e.total_points} pts · ${j.results.length} attempt${j.results.length === 1 ? "" : "s"}`;
    if (!j.results.length) {
      document.getElementById("exr-body").innerHTML = `<div class="empty"><div class="empty-title">No students have taken this exam yet.</div></div>`;
      return;
    }
    document.getElementById("exr-body").innerHTML = `
      <table class="exams-table">
        <thead><tr><th>Student</th><th>Status</th><th class="num">Score</th><th class="num">%</th><th>Pass</th><th>Submitted</th><th></th></tr></thead>
        <tbody>${j.results.map((r) => `
          <tr>
            <td><b>${escapeHtml(r.student_name)}</b></td>
            <td><span class="tag">${escapeHtml(r.status)}</span></td>
            <td class="num">${r.total_score != null ? r.total_score.toFixed(1) + " / " + r.max_score : "—"}</td>
            <td class="num">${r.percent != null ? r.percent + "%" : "—"}</td>
            <td>${r.passed === true ? "<span class='tag mp-mastered'>PASS</span>" : r.passed === false ? "<span class='tag mp-struggling'>FAIL</span>" : "—"}</td>
            <td>${r.submitted_at ? escapeHtml(r.submitted_at) : "—"}</td>
            <!-- Attempts are one-per-student and the first tap starts the
                 clock, so a child who merely opened the exam to look at it
                 has spent it. This is the teacher's undo. -->
            <td><button type="button" class="btn btn-ghost btn-sm exr-reset"
                        data-attempt="${r.attempt_id || r.id}"
                        data-student="${escapeHtml(r.student_name)}"
                        title="Let this student sit the exam again">Reset</button></td>
          </tr>
        `).join("")}</tbody>
      </table>
    `;
  } catch (err) {
    document.getElementById("exr-body").innerHTML = `<p class="error">${escapeHtml(String(err.message || err))}</p>`;
  }
}

// Reset one student's attempt so they can sit the exam again.
document.getElementById("exr-body")?.addEventListener("click", async (ev) => {
  const btn = ev.target.closest(".exr-reset");
  if (!btn) return;
  const id = btn.dataset.attempt;
  if (!id) { Toast.error("This attempt has no id to reset."); return; }
  if (!await Toast.confirm(
        "Let them sit it again?",
        `This clears ${btn.dataset.student}'s attempt and any answers they gave, so they can start the exam fresh. Their current score is removed.`,
        { okText: "Clear attempt", danger: true })) return;
  btn.disabled = true;
  try {
    const r = await fetch(`/api/admin/exam-attempts/${id}`, { method: "DELETE" });
    const j = await r.json();
    if (j.ok) { Toast.ok(j.message || "Attempt cleared."); btn.closest("tr")?.remove(); }
    else Toast.error(j.error || "Could not clear that attempt.");
  } catch { Toast.error("Network error."); }
  finally { btn.disabled = false; }
});

if (exrClose) exrClose.addEventListener("click", () => examResultsModal.hidden = true);


// ---------- coverage panel ----------

async function loadCoverage() {
  const el = document.getElementById("coverage-body");
  if (!el) return;
  try {
    const r = await fetch("/api/admin/coverage");
    const j = await r.json();
    if (!j.ok || !j.coverage.length) {
      el.innerHTML = `<div class="empty"><div class="empty-title">No coverage data yet — students need to chat first.</div></div>`;
      return;
    }
    el.innerHTML = j.coverage.map((c) => `
      <div class="coverage-row">
        <div class="coverage-name"><b>${escapeHtml(c.name)}</b> <span class="hint">· ${c.sources.length} source${c.sources.length === 1 ? '' : 's'} touched</span></div>
        <div class="coverage-pills">${c.sources.slice(0, 12).map((s) =>
          `<span class="mastery-pill mp-learning" title="${s.hits} citations">${escapeHtml(s.source.slice(0, 50))} <span class="muted">·${s.hits}</span></span>`
        ).join("")}${c.sources.length > 12 ? `<span class="hint">+ ${c.sources.length - 12} more</span>` : ""}</div>
      </div>
    `).join("");
  } catch (err) { console.error(err); }
}

// v4 — Class concept heatmap: aggregated mastery_map sorted by class-wide
// weakness. Renders a row per concept with a colored stacked bar showing
// the share of mastered / learning / struggling / exposed students.
async function loadConceptHeatmap() {
  const el = document.getElementById("concept-heatmap-body");
  if (!el) return;
  try {
    const r = await fetch("/api/admin/concept-heatmap");
    if (!r.ok) return;
    const j = await r.json();
    if (!j.ok) return;
    const concepts = j.concepts || [];
    if (!concepts.length) {
      el.innerHTML = "<div class='empty'><div class='empty-title'>No mastery data yet — students need to take some quizzes.</div></div>";
      return;
    }
    const rows = concepts.map((c) => {
      const total = c.students_total || 1;
      const pct = (n) => Math.round((n / total) * 100);
      // Sort segments visually by tier (mastered first, struggling last)
      return `
        <div class="heatmap-row">
          <div class="hm-concept">${escapeHtml(c.concept)}</div>
          <div class="hm-bar" title="mastered ${c.n_mastered} · learning ${c.n_learning} · struggling ${c.n_struggling} · exposed ${c.n_exposed}">
            <div class="hm-seg hm-mastered"   style="width:${pct(c.n_mastered)}%"></div>
            <div class="hm-seg hm-learning"   style="width:${pct(c.n_learning)}%"></div>
            <div class="hm-seg hm-struggling" style="width:${pct(c.n_struggling)}%"></div>
            <div class="hm-seg hm-exposed"    style="width:${pct(c.n_exposed)}%"></div>
          </div>
          <div class="hm-stats">${
            c.mastered_pct === null || c.mastered_pct === undefined
              // Concept only ever came up in conversation — nobody has been
              // assessed on it, so a "% mastered" would be a fabricated
              // number the teacher might plan a lesson around.
              ? `<b class="muted">not assessed</b><span class="muted"> · ${c.n_exposed || 0} seen</span>`
              : `<b>${c.mastered_pct}%</b><span class="muted"> · ${c.students_assessed} assessed</span>`
          }</div>
        </div>
      `;
    }).join("");
    el.innerHTML = `
      <div class="heatmap-legend">
        <span class="hm-key hm-mastered">Mastered</span>
        <span class="hm-key hm-learning">Learning</span>
        <span class="hm-key hm-struggling">Struggling</span>
        <span class="hm-key hm-exposed">Just exposed</span>
      </div>
      <div class="heatmap-grid">${rows}</div>
    `;
  } catch (err) { console.error(err); }
}


// v4 — Per-student weekly narrative report. Adds a "Weekly report" button
// to each student row. Click → POST /api/admin/students/<id>/weekly-report,
// shows the generated paragraph in a small modal; teacher can copy or
// pick a target language.
function bindWeeklyReportButtons() {
  document.querySelectorAll("[data-weekly-report-id]").forEach((btn) => {
    if (btn._wired) return;
    btn._wired = true;
    btn.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      const userId = btn.dataset.weeklyReportId;
      // R16#8 follow-up — styled prompt.
      const lang = window.Toast
        ? await Toast.prompt("Generate weekly report",
            "In which language? (leave blank for English)",
            {initial: "", placeholder: "English", maxLength: 30, okText: "Generate"})
        : window.prompt(
            "Generate weekly report in which language? (leave blank for English)",
            "");
      if (lang === null) return;  // user cancelled
      btn.disabled = true;
      const origText = btn.textContent;
      btn.textContent = "…";
      try {
        const r = await fetch(`/api/admin/students/${userId}/weekly-report`, {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({language: lang.trim() || null}),
        });
        const j = await r.json();
        if (!j.ok) {
          Toast.error("Generation failed: " + (j.error || "unknown"));
          return;
        }
        // Show in a simple modal
        const modal = document.createElement("div");
        modal.className = "overlay";
        modal.innerHTML = `
          <div class="modal" style="max-width: 600px;">
            <span class="modal-eyebrow">Weekly Report (${escapeHtml(j.language || "English")})</span>
            <h2 class="modal-title">Parent-ready summary</h2>
            <div class="weekly-report-body">${escapeHtml(j.report)}</div>
            <div class="modal-actions">
              <button type="button" class="btn btn-secondary weekly-copy">Copy to clipboard</button>
              <button type="button" class="btn btn-ghost weekly-close">Close</button>
            </div>
          </div>
        `;
        document.body.appendChild(modal);
        modal.querySelector(".weekly-copy").addEventListener("click", async () => {
          try { await navigator.clipboard.writeText(j.report); btn.textContent = origText; }
          catch (e) {}
          modal.querySelector(".weekly-copy").textContent = "Copied ✓";
        });
        modal.querySelector(".weekly-close").addEventListener("click", () => modal.remove());
      } catch (err) {
        Toast.error("Network error.");
      } finally {
        btn.disabled = false;
        btn.textContent = origText;
      }
    });
  });
}


// v4 Tier-2 — Intervention inbox. Aggregated proactive teacher alerts.
// Rendered as colored cards sorted urgent → info. Cards link to the
// student's profile when applicable.
async function loadInterventions() {
  const card = document.getElementById("interventions-card");
  const el = document.getElementById("interventions-list");
  if (!card || !el) return;
  try {
    const r = await fetch("/api/admin/interventions");
    if (!r.ok) return;
    const j = await r.json();
    const items = j.interventions || [];
    if (!items.length) {
      card.hidden = true;     // nothing to show
      return;
    }
    card.hidden = false;
    el.innerHTML = items.map((it) => {
      const sevClass = `iv-${it.severity}`;
      const linkHtml = it.user_id
        ? `<button class="btn btn-ghost btn-sm" data-iv-jump="${it.user_id}">View student →</button>`
        : "";
      return `
        <div class="intervention ${sevClass}">
          <div class="iv-head">
            <span class="iv-sev">${it.severity}</span>
            <span class="iv-cat">${escapeHtml(it.category)}</span>
          </div>
          <div class="iv-headline">${escapeHtml(it.headline)}</div>
          <div class="iv-detail">${escapeHtml(it.detail)}</div>
          ${linkHtml ? `<div class="iv-actions">${linkHtml}</div>` : ""}
        </div>
      `;
    }).join("");
    el.querySelectorAll("[data-iv-jump]").forEach((btn) => {
      btn.addEventListener("click", () => {
        loadStudent(parseInt(btn.dataset.ivJump, 10));
      });
    });
  } catch (err) { console.error(err); }
}


// Hook into the existing refresh cycle
const _origRefresh = refresh;
refresh = async function() {
  await _origRefresh();
  loadExams();
  loadCoverage();
  loadConceptHeatmap();
  loadInterventions();
  bindWeeklyReportButtons();
};

// ---------------------------------------------------------------------------
// Backup & restore (offline maintenance).
// A shipped device has no update channel, so a new app version means
// re-flashing the card — which without a backup destroys a year of student
// work. The archive is encrypted with a passphrase the TEACHER chooses, not
// the device key, because first boot mints a new device key and a
// device-keyed backup would be unreadable on the very unit being restored.
// ---------------------------------------------------------------------------
document.getElementById("backup-export-btn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const pass = await Toast.prompt(
    "Choose a passphrase",
    "Your backup will be encrypted with this. Write it down somewhere safe — " +
    "without it the file cannot be opened by anyone, including us. " +
    "Use four unrelated words (or three and at least 16 characters).",
    { placeholder: "e.g. four unrelated words", okText: "Create backup" });
  if (!pass) return;
  if (pass.trim().length < 10) { Toast.error("Use at least 10 characters: four unrelated words."); return; }
  btn.disabled = true;
  const original = btn.innerHTML;
  btn.innerHTML = "<span>Preparing…</span>";
  try {
    const r = await fetch("/api/admin/backup/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ passphrase: pass }),
    });
    if (!r.ok) {
      let msg = "Backup failed.";
      try { msg = (await r.json()).error || msg; } catch { /* non-JSON */ }
      Toast.error(msg);
      return;
    }
    // Stream the attachment to a download without navigating away.
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "");
    a.href = url;
    a.download = `okae-backup-${stamp}.okae`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    Toast.ok("Backup downloaded. Keep it — and the passphrase — somewhere safe.");
  } catch { Toast.error("Network error."); }
  finally { btn.disabled = false; btn.innerHTML = original; }
});

document.getElementById("backup-restore-btn")?.addEventListener("click", () => {
  document.getElementById("backup-file-input")?.click();
});

document.getElementById("backup-file-input")?.addEventListener("change", async (e) => {
  const input = e.currentTarget;
  const file = input.files && input.files[0];
  input.value = "";                       // allow re-picking the same file
  if (!file) return;
  if (!await Toast.confirm(
        "Restore this backup?",
        `This will load "${file.name}" onto this device, replacing what is here now. ` +
        "A snapshot of the current data is saved first, so this can be undone by " +
        "someone with device access. Everyone will need to sign in again afterwards.",
        { okText: "Restore", danger: true })) return;
  const pass = await Toast.prompt(
    "Backup passphrase",
    "Enter the passphrase this backup was created with.",
    { placeholder: "passphrase", okText: "Restore" });
  if (!pass) return;

  const btn = document.getElementById("backup-restore-btn");
  if (btn) { btn.disabled = true; btn.innerHTML = "<span>Restoring…</span>"; }
  try {
    const fd = new FormData();
    fd.append("backup", file);
    fd.append("passphrase", pass);
    const r = await fetch("/api/admin/backup/restore", { method: "POST", body: fd });
    const j = await r.json().catch(() => ({}));
    if (j.ok) {
      Toast.ok(j.message || "Restored.");
      await refresh();
    } else {
      Toast.error(j.error || "Restore failed.");
    }
  } catch { Toast.error("Network error."); }
  finally {
    if (btn) { btn.disabled = false; btn.innerHTML = '<span data-icon="upload"></span><span>Restore…</span>'; }
  }
});

// ---------------------------------------------------------------------------
// Learning profile: kept up to date from evidence, changed only by the teacher
// (services/learner_profile.py). Suggestions arrive with their evidence; the
// teacher approves, edits or rejects; every save keeps the earlier version.
// ---------------------------------------------------------------------------
const LP_LABELS = { pace: "Pace", works_best_with: "Works best with", strengths: "Strong in",
                    working_on: "Working on", language_support: "Language support", interests: "Interests" };
let lpPending = null;

function lpShow(v) { return Array.isArray(v) ? (v.length ? v.join(", ") : "—") : (v || "—"); }

function lpFill(p) {
  document.getElementById("lp-pace").value = p.pace || "";
  document.getElementById("lp-works").value = p.works_best_with || "";
  document.getElementById("lp-working").value = (p.working_on || []).join(", ");
  document.getElementById("lp-strengths").value = (p.strengths || []).join(", ");
  document.getElementById("lp-lang").value = p.language_support || "";
  document.getElementById("lp-interests").value = p.interests || "";
}

function lpRead() {
  const list = (id) => document.getElementById(id).value.split(",").map((x) => x.trim()).filter(Boolean);
  return { pace: document.getElementById("lp-pace").value, works_best_with: document.getElementById("lp-works").value,
           working_on: list("lp-working"), strengths: list("lp-strengths"),
           language_support: document.getElementById("lp-lang").value, interests: document.getElementById("lp-interests").value };
}

async function loadLearnerProfile(id) {
  const box = document.getElementById("lp-suggestion");
  const badge = document.getElementById("lp-badge");
  if (!box) return;
  try {
    const j = await (await fetch(`/api/admin/students/${id}/learner-profile`)).json();
    if (!j.ok || id !== selectedStudentId) return;
    lpFill(j.current.profile);
    document.getElementById("lp-version").textContent = j.current.version
      ? `version ${j.current.version} · ${j.current.source || ""} · ${j.current.created_at || ""}` : "not set yet";
    document.getElementById("lp-history").innerHTML = (j.history || []).map((h) => `
      <li><b>v${h.version}</b> · ${escapeHtml(h.source)} · ${escapeHtml(h.created_at || "")}
        <span class="muted">${escapeHtml(lpShow(h.profile.pace))} · ${escapeHtml(lpShow(h.profile.working_on))}</span>
        ${h.version !== j.current.version ? `<button type="button" class="btn btn-ghost btn-sm" data-lp-restore="${h.version}">Restore</button>` : ""}
      </li>`).join("") || `<li class="hint">No versions yet.</li>`;
    lpPending = (j.pending || [])[0] || null;
    box.hidden = !lpPending; badge.hidden = !lpPending;
    if (lpPending) {
      document.getElementById("lp-diff-body").innerHTML = lpPending.changes.map((c) => `
        <tr><th>${escapeHtml(LP_LABELS[c.field] || c.field)}</th><td>${escapeHtml(lpShow(c.current))}</td>
            <td><b>${escapeHtml(lpShow(c.proposed))}</b></td></tr>`).join("");
      const e = lpPending.evidence || {};
      document.getElementById("lp-evidence").textContent =
        `Last ${e.days} days: ${e.questions} questions (${e.quick_questions} quick), ` +
        `${e.quiz_answers} quiz answers${e.quiz_accuracy_pct != null ? `, ${e.quiz_accuracy_pct}% correct` : ""}, ` +
        `asked to explain again ${e.asked_to_explain_again} times` +
        (e.home_language_questions ? `, ${e.home_language_questions} questions in the home language` : "") + ".";
    }
  } catch (err) { console.error(err); }
}

async function lpDecide(action, profile) {
  if (!lpPending) return;
  const st = document.getElementById("lp-sugg-status");
  st.textContent = "Saving…";
  const r = await fetch(`/api/admin/profile-suggestions/${lpPending.id}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action, profile }) });
  const j = await r.json();
  st.textContent = j.ok ? (action === "reject" ? "Rejected." : "Saved as a new version.") : (j.error || "Failed.");
  if (j.ok) { loadLearnerProfile(selectedStudentId); loadProfileSuggestionBanner(); }
}

async function loadProfileSuggestionBanner() {
  const el = document.getElementById("lp-banner");
  if (!el) return;
  try {
    const j = await (await fetch("/api/admin/profile-suggestions")).json();
    const n = (j.suggestions || []).length;
    el.hidden = !n;
    if (n) {
      const names = [...new Set(j.suggestions.map((s) => s.name))];
      el.innerHTML = `${n} learning profile update${n === 1 ? "" : "s"} to review: ` +
        names.map((nm) => { const s = j.suggestions.find((x) => x.name === nm);
          return `<button type="button" class="student-name-link" data-lp-open="${s.user_id}">${escapeHtml(nm)}</button>`; }).join(", ");
    }
  } catch (err) { /* no banner */ }
}

(function wireLearnerProfile() {
  const form = document.getElementById("lp-form");
  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedStudentId) return;
    if (form.dataset.revising && lpPending && String(lpPending.id) === form.dataset.revising) {
      delete form.dataset.revising;           // the teacher edited a suggestion: save it as a revision
      lpDecide("revise", lpRead());
      return;
    }
    const st = document.getElementById("lp-status");
    st.textContent = "Saving…";
    const r = await fetch(`/api/admin/students/${selectedStudentId}/learner-profile`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ profile: lpRead() }) });
    const j = await r.json();
    st.textContent = j.ok ? `Saved as version ${j.current.version}.` : (j.error || "Failed.");
    if (j.ok) loadLearnerProfile(selectedStudentId);
  });
  document.getElementById("lp-approve").addEventListener("click", () => lpDecide("approve"));
  document.getElementById("lp-reject").addEventListener("click", () => lpDecide("reject"));
  document.getElementById("lp-edit").addEventListener("click", () => {
    // Put the suggestion into the form; the teacher edits it and the Save on the form applies it.
    if (!lpPending) return;
    const merged = Object.assign({}, lpRead());
    lpPending.changes.forEach((c) => { merged[c.field] = c.proposed; });
    lpFill(merged);
    document.getElementById("lp-sugg-status").textContent = "Edit the form below, then press Save (as a revision).";
    form.dataset.revising = String(lpPending.id);
  });
  document.addEventListener("click", async (e) => {
    const rb = e.target.closest("[data-lp-restore]");
    if (rb && selectedStudentId) {
      const v = parseInt(rb.dataset.lpRestore, 10);
      const r = await fetch(`/api/admin/students/${selectedStudentId}/learner-profile/restore`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ version: v }) });
      const j = await r.json();
      document.getElementById("lp-status").textContent = j.ok ? `Version ${v} restored as version ${j.current.version}.` : (j.error || "Failed.");
      if (j.ok) loadLearnerProfile(selectedStudentId);
    }
    const ob = e.target.closest("[data-lp-open]");
    if (ob) { await loadStudent(parseInt(ob.dataset.lpOpen, 10)); showTab("learning"); }
  });
})();

// Teacher accounts (master teacher only). The card stays hidden unless the list call succeeds, so an ordinary
// teacher never sees it; the server refuses every write from anyone but the master teacher regardless.
(function setupTeacherAccounts() {
  const card = document.getElementById("teacher-accounts-card");
  const form = document.getElementById("ta-form");
  if (!card || !form) return;
  const T = (s) => (window.t ? window.t(s) : s);
  const nameEl = document.getElementById("ta-name"), passEl = document.getElementById("ta-pass");
  const body = document.getElementById("ta-body"), stat = document.getElementById("ta-status");
  const once = document.getElementById("ta-once"), onceVal = document.getElementById("ta-once-value");
  const submit = document.getElementById("ta-submit");

  function render(teachers) {
    body.textContent = "";
    teachers.forEach((t) => {
      const tr = document.createElement("tr");
      const tdName = document.createElement("td");
      tdName.textContent = t.name;
      tdName.setAttribute("data-no-i18n", "");
      if (t.is_master) { tdName.append(" "); const b = document.createElement("span"); b.className = "chip"; b.textContent = T("Master"); tdName.append(b); }
      const tdStatus = document.createElement("td");
      tdStatus.textContent = t.disabled ? T("Disabled") : (t.must_change_password ? T("Active, has not chosen a passphrase yet") : T("Active"));
      const tdLast = document.createElement("td");
      tdLast.textContent = t.last_login ? fmtDate(t.last_login) : "—";
      const tdAct = document.createElement("td");
      if (!t.is_master && !t.disabled) {
        const btn = document.createElement("button");
        btn.type = "button"; btn.className = "btn btn-ghost btn-sm"; btn.textContent = T("Disable");
        btn.addEventListener("click", () => disable(t, btn));
        tdAct.append(btn);
      }
      tr.append(tdName, tdStatus, tdLast, tdAct);
      body.append(tr);
    });
  }

  async function load() {
    try {
      const r = await fetch("/api/admin/teachers");
      if (r.status !== 200) { card.hidden = true; return; }
      const j = await r.json();
      if (!j.ok) { card.hidden = true; return; }
      render(j.teachers || []);
      card.hidden = false;
      injectIcons(card);
    } catch { card.hidden = true; }
  }
  window.loadTeacherAccounts = load;

  async function disable(t, btn) {
    if (!await Toast.confirm(T("Disable this teacher?"),
          T("They will be signed out of the teacher console and cannot sign in again."),
          { okText: T("Disable"), danger: true })) return;
    btn.disabled = true;
    try {
      const r = await fetch(`/api/admin/teachers/${t.id}/disable`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const j = await r.json();
      stat.textContent = j.ok ? T("Teacher disabled.") : (j.error || T("Save failed."));
      await load();
    } catch { stat.textContent = T("Network error."); }
    finally { btn.disabled = false; }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    once.hidden = true; onceVal.textContent = ""; stat.textContent = "";
    submit.disabled = true;
    try {
      const r = await fetch("/api/admin/teachers", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: nameEl.value, password: passEl.value }) });
      const j = await r.json();
      if (!j.ok) { stat.textContent = j.error || T("Save failed."); return; }
      stat.textContent = T("Teacher added.");
      if (j.password) { onceVal.textContent = j.password; once.hidden = false; }
      nameEl.value = ""; passEl.value = "";
      await load();
    } catch { stat.textContent = T("Network error."); }
    finally { submit.disabled = false; }
  });
})();
