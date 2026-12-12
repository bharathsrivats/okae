// Minimal SVG icon set, inlined as strings so the kit ships fully offline.
// All icons use stroke="currentColor" so they inherit text color cleanly.
// Drop them into HTML with `iconHtml('mic')` or insert via DOM helpers.

const ICONS = {
  chat:
    '<path d="M5 4h14a2 2 0 012 2v9a2 2 0 01-2 2H9l-4 4V6a2 2 0 012-2z"/>',
  library:
    '<path d="M4 5a2 2 0 012-2h3v18H6a2 2 0 01-2-2V5z"/>' +
    '<path d="M11 3h3a2 2 0 012 2v14a2 2 0 01-2 2h-3V3z"/>' +
    '<path d="M18.5 4.2l1.6.4a2 2 0 011.4 2.4l-3 11.6a2 2 0 01-2.4 1.4l-1.6-.4"/>',
  shield:
    '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z"/>' +
    '<path d="M9.5 12.5l1.8 1.8 3.7-3.7"/>',
  user:
    '<circle cx="12" cy="8" r="4"/>' +
    '<path d="M4 21a8 8 0 0116 0"/>',
  mic:
    '<rect x="9" y="3" width="6" height="12" rx="3"/>' +
    '<path d="M5 11a7 7 0 0014 0"/>' +
    '<line x1="12" y1="18" x2="12" y2="22"/>' +
    '<line x1="8" y1="22" x2="16" y2="22"/>',
  micStop:
    '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  send:
    '<path d="M5 12l14-7-7 14-2-5-5-2z"/>',
  camera:
    '<path d="M4 7h3l2-2h6l2 2h3a2 2 0 012 2v9a2 2 0 01-2 2H4a2 2 0 01-2-2V9a2 2 0 012-2z"/>' +
    '<circle cx="12" cy="13" r="3.5"/>',
  sparkle:
    '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z"/>' +
    '<path d="M19 17l.7 1.8L21.5 19.5 19.7 20.2 19 22l-.7-1.8L16.5 19.5 18.3 18.8 19 17z"/>',
  play:
    '<polygon points="6,4 20,12 6,20"/>',
  stop:
    '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  close:
    '<line x1="6" y1="6" x2="18" y2="18"/>' +
    '<line x1="18" y1="6" x2="6" y2="18"/>',
  plus:
    '<line x1="12" y1="5" x2="12" y2="19"/>' +
    '<line x1="5" y1="12" x2="19" y2="12"/>',
  check:
    '<polyline points="5,12 10,17 19,7"/>',
  alert:
    '<path d="M12 3l11 19H1L12 3z"/>' +
    '<line x1="12" y1="10" x2="12" y2="14"/>' +
    '<circle cx="12" cy="17.5" r="0.6" fill="currentColor"/>',
  upload:
    '<path d="M12 16V4"/>' +
    '<polyline points="7,9 12,4 17,9"/>' +
    '<path d="M4 16v3a2 2 0 002 2h12a2 2 0 002-2v-3"/>',
  trash:
    '<path d="M4 7h16"/>' +
    '<path d="M9 7V5a2 2 0 012-2h2a2 2 0 012 2v2"/>' +
    '<path d="M6 7l1 13a2 2 0 002 2h6a2 2 0 002-2l1-13"/>',
  pencil:
    '<path d="M4 20h4l11-11-4-4L4 16v4z"/>' +
    '<line x1="14" y1="6" x2="18" y2="10"/>',
  signOut:
    '<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4"/>' +
    '<polyline points="16,17 21,12 16,7"/>' +
    '<line x1="21" y1="12" x2="9" y2="12"/>',
  signIn:
    '<path d="M15 3h4a2 2 0 012 2v14a2 2 0 01-2 2h-4"/>' +
    '<polyline points="10,17 15,12 10,7"/>' +
    '<line x1="15" y1="12" x2="3" y2="12"/>',
  bookOpen:
    '<path d="M3 5h7a3 3 0 013 3v13a2 2 0 00-2-2H3V5z"/>' +
    '<path d="M21 5h-7a3 3 0 00-3 3v13a2 2 0 012-2h8V5z"/>',
  empty:
    '<rect x="3" y="6" width="18" height="14" rx="2"/>' +
    '<path d="M3 10h18"/>',
  clock:
    '<circle cx="12" cy="12" r="9"/>' +
    '<polyline points="12,7 12,12 15.5,14"/>',
  flame:
    '<path d="M12 3s5 5 5 9a5 5 0 11-10 0c0-2 1-3.5 2.5-4.5C9 9 12 9 12 3z"/>',
  download:
    '<path d="M12 4v12"/>' +
    '<polyline points="7,11 12,16 17,11"/>' +
    '<path d="M4 16v3a2 2 0 002 2h12a2 2 0 002-2v-3"/>',
  external:
    '<path d="M14 4h6v6"/>' +
    '<line x1="20" y1="4" x2="11" y2="13"/>' +
    '<path d="M19 14v5a2 2 0 01-2 2H5a2 2 0 01-2-2V7a2 2 0 012-2h5"/>',
  qr:
    '<rect x="3" y="3" width="7" height="7"/>' +
    '<rect x="14" y="3" width="7" height="7"/>' +
    '<rect x="3" y="14" width="7" height="7"/>' +
    '<line x1="14" y1="14" x2="14" y2="17"/>' +
    '<line x1="17" y1="14" x2="17" y2="14"/>' +
    '<line x1="20" y1="14" x2="20" y2="20"/>' +
    '<line x1="14" y1="20" x2="20" y2="20"/>',
};

function iconHtml(name, attrs = "") {
  const body = ICONS[name];
  if (!body) return "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" ${attrs}>${body}</svg>`;
}

function injectIcons(scope = document) {
  scope.querySelectorAll("[data-icon]").forEach((el) => {
    const name = el.dataset.icon;
    if (!ICONS[name]) return;
    el.insertAdjacentHTML("afterbegin", iconHtml(name));
    el.removeAttribute("data-icon");
  });
}

window.iconHtml = iconHtml;
window.injectIcons = injectIcons;

// Run once on initial load.
document.addEventListener("DOMContentLoaded", () => injectIcons(document));
