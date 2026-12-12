// ---------- elements ----------

const statusEl = document.getElementById("status");
const statSourcesEl = document.getElementById("stat-sources");
const statChunksEl = document.getElementById("stat-chunks");
const statProvidersEl = document.getElementById("stat-providers");

const searchInput = document.getElementById("search");
const searchClear = document.getElementById("search-clear");
const providerTabs = document.getElementById("provider-tabs");
const resultsEl = document.getElementById("results");

const addToggle = document.getElementById("add-toggle");
const addOverlay = document.getElementById("add-overlay");
const addCancel = document.getElementById("add-cancel");
const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");
const dropzoneLabel = document.getElementById("dropzone-label");
const uploadBtn = document.getElementById("upload-btn");
const uploadForm = document.getElementById("upload-form");
const uploadResults = document.getElementById("upload-results");

let allSources = [];
let activeProvider = "all";
let queryText = "";
let _lastRefreshSig = null;
let queue = [];

// ---------- helpers ----------

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function pluralize(n, singular, plural) {
  return `${n.toLocaleString()} ${n === 1 ? singular : (plural || singular + "s")}`;
}

function providerOf(s)  { return s.provider && s.provider !== "Local" ? s.provider : "Uploaded"; }
function subjectOf(s)   { return (s.subjects && s.subjects.split(",")[0].trim()) || "Other"; }

// ---------- data load ----------

async function refresh() {
  try {
    const [libRes, packsRes] = await Promise.all([
      fetch("/api/library"),
      fetch("/api/library/packs"),
    ]);
    // v4.2.5 user-feedback fix — don't crash on non-200 responses.
    // Pre-fix the JS assumed `j.total_chunks` always existed; for any
    // error response (401, 500) `j` was `{ok:false, error:"..."}` and
    // `.toLocaleString()` blew up with `undefined is not an object`.
    if (!libRes.ok) {
      throw new Error(`Library API returned ${libRes.status}`);
    }
    const j = await libRes.json();
    const p = packsRes.ok ? await packsRes.json() : { packs: [] };
    // Cheap change detection: source count + chunk total + pack states.
    const sig = JSON.stringify([j.total_chunks, (j.sources || []).length,
                                (p.packs || []).map(x => [x.name, x.enabled])]);
    if (sig === _lastRefreshSig && document.querySelector(".lib-accordion")) {
      return;   // nothing changed — leave the teacher's open sections alone
    }
    _lastRefreshSig = sig;
    const openKeys = [...document.querySelectorAll(".acc-item.open")].map(e => e.dataset.accProvider);
    const openSubs = [...document.querySelectorAll(".acc-sub.open")].map(e => e.dataset.accGroup);
    allSources = j.sources || [];
    // Defensive number coercion — handles any shape of partial response.
    const totalChunks = Number(j.total_chunks) || 0;
    statusEl.textContent = `${totalChunks.toLocaleString()} chunks indexed`;
    renderStats(j);
    renderPackToggles(p.packs || []);
    renderProviderTabs();
    renderResults();
    _reapplyOpenState(openKeys, openSubs);
  } catch (err) {
    statusEl.textContent = "offline";
    resultsEl.innerHTML = `<div class="empty"><span data-icon="alert"></span><div class="empty-title">Could not load library</div><div>${escapeHtml(err.message || err)}</div></div>`;
    injectIcons(resultsEl);
  }
}

function renderPackToggles(packs) {
  const list = document.getElementById("pack-toggle-list");
  if (!packs.length) { list.innerHTML = `<div class="hint">No packs yet.</div>`; return; }
  list.innerHTML = packs.map((p) => `
    <div class="pack-card${p.enabled ? "" : " off"}" data-provider="${escapeHtml(p.provider)}">
      <div class="pack-card-head">
        <div class="pack-card-name">${escapeHtml(p.provider)}</div>
        <label class="switch" title="${p.enabled ? "Enabled — RAG uses this pack" : "Disabled — RAG skips this pack"}">
          <input type="checkbox" ${p.enabled ? "checked" : ""} data-pack="${escapeHtml(p.provider)}" />
          <span class="slider"></span>
        </label>
      </div>
      <div class="pack-card-stats">
        <span><b>${p.sources.toLocaleString()}</b> source${p.sources === 1 ? "" : "s"}</span>
        <span><b>${p.chunks.toLocaleString()}</b> chunks</span>
      </div>
    </div>
  `).join("");
  list.querySelectorAll('input[type="checkbox"][data-pack]').forEach((cb) => {
    cb.addEventListener("change", async (e) => {
      const provider = cb.dataset.pack;
      const enabled = cb.checked;
      cb.disabled = true;
      try {
        const r = await fetch(`/api/library/packs/${encodeURIComponent(provider)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled }),
        });
        const j = await r.json();
        // v4.2.5 round-13 R13#8 — migrated from native alert() to styled
        // toast so the demo doesn't show an unstyled browser dialog.
        if (!j.ok) {
          if (window.Toast) Toast.error(j.error || "Toggle failed.");
          cb.checked = !enabled;
        } else { cb.closest(".pack-card").classList.toggle("off", !enabled); }
      } catch {
        if (window.Toast) Toast.error("Network error.");
        cb.checked = !enabled;
      }
      finally { cb.disabled = false; }
    });
  });
}

function renderStats(j) {
  // Defensive coercion — handles partial responses without crashing.
  const providers = new Set(allSources.map(providerOf));
  const totalSources = Number(j.total_sources) || 0;
  const totalChunks  = Number(j.total_chunks)  || 0;
  statSourcesEl.textContent = totalSources.toLocaleString();
  statChunksEl.textContent  = totalChunks.toLocaleString();
  statProvidersEl.textContent = providers.size;
}

// ---------- provider tabs ----------

function renderProviderTabs() {
  const counts = allSources.reduce((acc, s) => {
    const p = providerOf(s);
    acc[p] = (acc[p] || 0) + 1;
    return acc;
  }, {});
  const providers = Object.keys(counts).sort();

  // Always show "All" first.
  const tabs = [{ key: "all", label: "All", count: allSources.length }]
    .concat(providers.map((p) => ({ key: p, label: p, count: counts[p] })));

  providerTabs.innerHTML = tabs.map((t) => `
    <button type="button" class="ptab${t.key === activeProvider ? " active" : ""}" data-provider="${escapeHtml(t.key)}">
      ${escapeHtml(t.label)}
      <span class="ptab-count">${t.count}</span>
    </button>
  `).join("");

  providerTabs.querySelectorAll(".ptab").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeProvider = btn.dataset.provider;
      providerTabs.querySelectorAll(".ptab").forEach((b) => b.classList.toggle("active", b.dataset.provider === activeProvider));
      renderResults();
    });
  });
}

// ---------- results (provider × subject grouping) ----------

function classOrSubjectKey(s) {
  // For NCERT, group by class level (Class 1, ..., Class 12). For everything
  // else, group by subject. Falls back to "Other".
  if (providerOf(s) === "NCERT") {
    return (s.class_level || "Unknown class").trim();
  }
  return subjectOf(s);
}

function classSortKey(label) {
  // "Class 1" → 1, "Class 12" → 12, anything else → 99
  const m = String(label).match(/Class\s+(\d+)/);
  return m ? parseInt(m[1], 10) : 99;
}


function _reapplyOpenState(openKeys, openSubs) {
  if (!openKeys || !openKeys.length) return;
  openKeys.forEach((k) => {
    const el = document.querySelector(`.acc-item[data-acc-provider="${CSS.escape(k)}"]`);
    if (el) el.classList.add("open");
  });
  (openSubs || []).forEach((g) => {
    document.querySelectorAll(`.acc-sub[data-acc-group="${CSS.escape(g)}"]`).forEach((el) => el.classList.add("open"));
  });
}

function renderResults() {
  const filtered = filtered_sources();
  if (!filtered.length) {
    resultsEl.innerHTML = `
      <div class="empty">
        <span data-icon="empty"></span>
        <div class="empty-title">${queryText ? "No results" : "Nothing in this section yet"}</div>
        <div>${queryText
          ? `Nothing matches "${escapeHtml(queryText)}". Try a different word, or pick a different tab.`
          : `Add PDFs with the button above, or run <code>scripts/fetch_textbooks.py</code> to pull a full OER catalog.`}</div>
      </div>`;
    injectIcons(resultsEl);
    return;
  }

  // Group by provider → class/subject → sources.
  const byProvider = filtered.reduce((acc, s) => {
    const p = providerOf(s);
    (acc[p] = acc[p] || []).push(s);
    return acc;
  }, {});

  // If a search query is active, we auto-expand all sections so results are
  // visible. Otherwise everything is collapsed by default.
  const autoOpen = queryText.length > 0;

  const html = `<div class="lib-accordion">${
    Object.keys(byProvider).sort().map((prov) => {
      const items = byProvider[prov];
      const buckets = items.reduce((acc, s) => {
        const k = classOrSubjectKey(s);
        (acc[k] = acc[k] || []).push(s);
        return acc;
      }, {});
      const sortKey = prov === "NCERT" ? classSortKey : (k => k.toLowerCase());
      const groupKeys = Object.keys(buckets).sort((a, b) => {
        const av = sortKey(a), bv = sortKey(b);
        return av < bv ? -1 : av > bv ? 1 : 0;
      });
      const totalChunks = items.reduce((n, s) => n + s.chunks, 0);
      const license = items.find(i => i.license_short)?.license_short || "";
      const groupNoun = prov === "NCERT" ? "class" : "subject";
      const groupNounPlural = prov === "NCERT" ? "classes" : "subjects";

      return `
        <section class="acc-item${autoOpen ? " open" : ""}" data-acc-provider="${escapeHtml(prov)}">
          <header class="acc-head" role="button" tabindex="0" aria-expanded="${autoOpen ? "true" : "false"}">
            <div class="acc-head-left">
              <svg class="acc-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="9,6 15,12 9,18"/></svg>
              <div>
                <div class="acc-title">${escapeHtml(prov)}</div>
                <div class="acc-subtitle">${groupKeys.length === 1 ? "1 " + groupNoun : groupKeys.length + " " + groupNounPlural}${license ? ` · ${escapeHtml(license)}` : ""}</div>
              </div>
            </div>
            <div class="acc-stats">
              <span><b>${items.length.toLocaleString()}</b> sources</span>
              <span><b>${totalChunks.toLocaleString()}</b> chunks</span>
            </div>
          </header>

          <div class="acc-body">
            <div class="acc-nested">
              ${groupKeys.map((g) => {
                // localeCompare with {numeric:true} so "Chapter 2" sorts
                // before "Chapter 10" — the plain string sort here was the
                // "chapters randomly ordered" a teacher actually sees.
                const groupItems = buckets[g].sort((a, b) =>
                  a.source.localeCompare(b.source, undefined, { numeric: true }));
                // Second nesting for chapter-level corpora (NCERT): a class
                // bucket held 200-339 flat chapter rows. Group by the book
                // (subjects field) so a class reads as its handful of
                // textbooks, each opening into its chapters in order.
                const byBook = groupItems.reduce((acc, it) => {
                  const bk = (it.subjects || "").split(",")[0].trim() || "Other";
                  (acc[bk] = acc[bk] || []).push(it);
                  return acc;
                }, {});
                const bookKeys = Object.keys(byBook).sort((a, b) => a.localeCompare(b));
                const useBooks = prov === "NCERT" && bookKeys.length > 1;
                const chunkTotal = groupItems.reduce((n, i) => n + i.chunks, 0).toLocaleString();
                const bodyHtml = useBooks
                  ? bookKeys.map((bk) => `
                      <div class="acc-book">
                        <div class="acc-book-head">
                          <span class="acc-book-title">${escapeHtml(bk)}</span>
                          <span class="acc-sub-count">${byBook[bk].length} ${byBook[bk].length === 1 ? "chapter" : "chapters"} · ${byBook[bk].reduce((n, i) => n + i.chunks, 0).toLocaleString()} chunks</span>
                        </div>
                        <ul class="acc-src-list">
                          ${byBook[bk].map((it) => renderSourceRow(it, { compactWithin: g + " · " + bk })).join("")}
                        </ul>
                      </div>`).join("")
                  : `<ul class="acc-src-list">${groupItems.map((it) => renderSourceRow(it)).join("")}</ul>`;
                return `
                  <div class="acc-sub${autoOpen ? " open" : ""}" data-acc-group="${escapeHtml(g)}">
                    <div class="acc-sub-head" role="button" tabindex="0" aria-expanded="${autoOpen ? "true" : "false"}">
                      <span class="acc-sub-title">${escapeHtml(g)}</span>
                      <span class="acc-sub-count">${useBooks ? bookKeys.length + " books" : groupItems.length.toLocaleString() + (groupItems.length === 1 ? " book" : " books")} · ${chunkTotal} chunks</span>
                    </div>
                    <div class="acc-sub-body">${bodyHtml}</div>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </section>
      `;
    }).join("")
  }</div>`;

  resultsEl.innerHTML = html;
  attachAccordionHandlers();
  attachRowHandlers();
  injectIcons(resultsEl);
}

function attachAccordionHandlers() {
  // Audit fix — headers were click-only divs: unreachable by keyboard, so
  // the entire catalog was mouse-only. role=button + tabindex render-side;
  // here: toggle on click OR Enter/Space, and keep aria-expanded truthful.
  const toggle = (h) => {
    const nowOpen = h.parentElement.classList.toggle("open");
    h.setAttribute("aria-expanded", nowOpen ? "true" : "false");
  };
  resultsEl.querySelectorAll(".acc-head, .acc-sub-head").forEach((h) => {
    h.addEventListener("click", () => toggle(h));
    h.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(h); }
    });
  });
}

function renderSourceRow(s, opts) {
  const localHref = `/api/pdf/${encodeURIComponent(s.source)}#page=1`;
  // Reference collections (Wikipedia, Wiktionary from Kiwix) are searched as
  // text; there is no PDF behind them, so the row must not offer one (the
  // link used to open a "no local PDF" page).
  const noPdf = s.type === "reference";
  const tooltip = noPdf
    ? "Searched by the tutor; there is no PDF to open"
    : (s.source_url
      ? `Open the local PDF · publisher: ${s.source_url}`
      : "Open the local PDF");
  // Inside a Class → Book grouping the row only needs its chapter part:
  // headers already carry the class and the book. Full name stays in the
  // tooltip and in data-source for removal.
  let displayName = s.source;
  if (opts && opts.compactWithin) {
    const parts = s.source.split("·");
    if (parts.length >= 3) displayName = parts.slice(2).join("·").replace(/\([a-z0-9]+\)\s*$/i, "").trim();
  }
  const titleHtml = noPdf
    ? `<span class="acc-src-title" title="${escapeHtml(s.source)} — ${escapeHtml(tooltip)}">${escapeHtml(displayName)}</span>`
    : `<a href="${localHref}" target="_blank" rel="noopener noreferrer" class="acc-src-title" title="${escapeHtml(s.source)} — ${escapeHtml(tooltip)}">${escapeHtml(displayName)}</a>`;
  // Inside a Class → Book grouping the per-row tags are pure repetition —
  // thirty identical "CURRICULUM · NCERT (GOVT. OF INDIA)" pills per book.
  // The provider header already states the publisher and licence once.
  const compact = !!(opts && opts.compactWithin);
  const license = (!compact && s.license_short)
    ? `<span class="tag tag-license" title="${escapeHtml(s.license || s.license_short)}">${escapeHtml(s.license_short)}</span>`
    : "";
  const typeTag = (!compact && s.type)
    ? `<span class="tag tag-${escapeHtml(s.type)}">${escapeHtml(s.type)}</span>`
    : "";
  return `
    <li class="acc-src-row" data-source="${escapeHtml(s.source)}">
      <div>
        ${titleHtml}
        ${typeTag || license ? `<div class="acc-src-meta">${typeTag}${license}</div>` : ""}
      </div>
      <div class="acc-src-stats">
        <span title="Pages"><b>${s.pages}</b> p</span>
        <span title="Chunks"><b>${s.chunks.toLocaleString()}</b> chunks</span>
      </div>
      <button class="btn btn-danger src-remove" data-source="${escapeHtml(s.source)}" title="Remove from index">
        ${iconHtml("trash")}
      </button>
    </li>
  `;
}

function attachRowHandlers() {
  resultsEl.querySelectorAll(".src-remove").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const src = btn.dataset.source;
      // v4.2.5 round-13 R13#8 — migrated from native confirm() to the
      // styled Toast.confirm modal so the demo doesn't show an
      // unstyled browser dialog at the most-visible moment.
      const ok = window.Toast
        ? await Toast.confirm(`Remove "${src}" from the index?`,
            "The PDF stays on disk; only its embeddings are dropped.",
            { okText: "Remove", danger: true })
        : confirm(`Remove "${src}" from the index?\n\nThe PDF stays on disk; only its embeddings are dropped.`);
      if (!ok) return;
      btn.disabled = true;
      const r = await fetch("/api/library/delete", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: src }),
      });
      const j = await r.json();
      if (j.ok) await refresh();
      else {
        if (window.Toast) Toast.error(j.error || "Delete failed.");
        btn.disabled = false;
      }
    });
  });
}

function filtered_sources() {
  const q = queryText.trim().toLowerCase();
  return allSources.filter((s) => {
    if (activeProvider !== "all" && providerOf(s) !== activeProvider) return false;
    if (!q) return true;
    return [s.source, s.subjects, s.publisher, s.class_level]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(q));
  });
}

// ---------- search ----------

// Deep-linkable search: /library?q=rimjhim opens with the query applied and
// matching sections expanded. Lets a teacher share "here are your Class 1
// Hindi chapters" as a URL, and keeps the state on reload.
(function initQueryFromURL() {
  try {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) {
      queryText = q;
      if (searchInput) { searchInput.value = q; }
      if (searchClear) { searchClear.hidden = false; }
    }
  } catch (_) {}
})();

let searchTimer = null;
searchInput.addEventListener("input", () => {
  queryText = searchInput.value;
  searchClear.hidden = !queryText;
  try {
    const u = new URL(window.location);
    if (queryText) u.searchParams.set("q", queryText); else u.searchParams.delete("q");
    history.replaceState(null, "", u);
  } catch (_) {}
  clearTimeout(searchTimer);
  searchTimer = setTimeout(renderResults, 80);
});
searchClear.addEventListener("click", () => {
  searchInput.value = "";
  queryText = "";
  searchClear.hidden = true;
  searchInput.focus();
  renderResults();
});

// ---------- upload drawer ----------

addToggle.addEventListener("click", () => {
  addOverlay.hidden = false;
  injectIcons(addOverlay);
});
addCancel.addEventListener("click", () => {
  addOverlay.hidden = true;
  setQueue([]);
  uploadResults.innerHTML = "";
});
addOverlay.addEventListener("click", (e) => {
  if (e.target === addOverlay) {
    addOverlay.hidden = true;
    setQueue([]);
    uploadResults.innerHTML = "";
  }
});

function setQueue(files) {
  queue = Array.from(files).filter((f) =>
    f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf")
  );
  uploadBtn.disabled = queue.length === 0;
  if (queue.length === 0)      dropzoneLabel.textContent = "Drop PDFs here, or click to choose";
  else if (queue.length === 1) dropzoneLabel.textContent = `Ready: ${queue[0].name}`;
  else                          dropzoneLabel.textContent = `Ready: ${queue.length} PDFs`;
}

dropzone.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => setQueue(e.target.files));
["dragenter", "dragover"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("dragging"); }));
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("dragging"); }));
dropzone.addEventListener("drop", (e) => {
  if (e.dataTransfer && e.dataTransfer.files.length) setQueue(e.dataTransfer.files);
});

uploadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (queue.length === 0) return;
  uploadBtn.disabled = true;
  uploadResults.innerHTML = "";
  const pending = document.createElement("li");
  pending.textContent = `Uploading ${queue.length} file${queue.length === 1 ? "" : "s"} and ingesting…`;
  pending.className = "pending";
  uploadResults.appendChild(pending);

  const fd = new FormData();
  for (const f of queue) fd.append("pdf", f);

  try {
    const r = await fetch("/api/library/upload", { method: "POST", body: fd });
    const j = await r.json();
    pending.remove();
    if (!j.ok) addResult(j.error || "Upload failed.", false);
    else for (const item of j.results) {
      if (item.ok) addResult(`${item.name} — ${item.chunks.toLocaleString()} chunks in ${item.elapsed}s`, true);
      else        addResult(`${item.name}: ${item.error}`, false);
    }
    setQueue([]);
    fileInput.value = "";
    await refresh();
  } catch (err) {
    pending.remove();
    addResult(`Network error: ${err}`, false);
  } finally {
    uploadBtn.disabled = queue.length === 0;
  }
});

function addResult(text, ok) {
  const li = document.createElement("li");
  li.textContent = text;
  li.className = ok ? "ok" : "fail";
  uploadResults.appendChild(li);
}

// keyboard: "/" focuses search, Esc closes overlay
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
    e.preventDefault();
    searchInput.focus();
  }
  if (e.key === "Escape") {
    if (!addOverlay.hidden) { addOverlay.hidden = true; setQueue([]); uploadResults.innerHTML = ""; }
  }
});

refresh();
// Audit fix — the unconditional 15 s refresh re-rendered the accordion and
// collapsed every section the teacher had opened (and yanked their scroll)
// four times a minute. The stats poll is still wanted (uploads from another
// tab / ingest progress), so refresh() now (a) skips the DOM rebuild when
// the library payload hasn't changed, and (b) preserves open sections when
// it has.
setInterval(refresh, 15000);
