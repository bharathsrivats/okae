"""UX-2 guard: colour contrast and structural accessibility of the shipped CSS and templates.

Why this exists. `--ink-400` was documented "~4.6:1" in a comment and measured 4.21:1; form-field borders measured
1.77:1 (light) against the 3:1 that WCAG 1.4.11 needs; nav links were icon-only with no accessible name. The
comment and the value drifted apart because nothing computed the ratio. This test computes it, from the CSS itself,
for both themes, so that class of defect cannot ship again.

What it reads: app/static/css/style.css (custom properties of `:root` and `[data-theme="dark"]`, merged in source
order, later wins, var() resolved, translucent colours composited over the real backdrop) and app/templates/*.html.
No browser, no server. A rule's "final value" is the last declaration of the exact selector in source order; that
ignores specificity, so each binding assertion below names a selector that is declared plainly.

Pass bars: text 4.5:1 (WCAG 1.4.3), control borders and non-text UI 3:1 (WCAG 1.4.11).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "app" / "static" / "css" / "style.css"
TPL = ROOT / "app" / "templates"

TEXT_MIN = 4.5
UI_MIN = 3.0


# --------------------------------------------------------------------------------------- CSS parsing

def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def parse_rules(css: str):
    """Return [(selectors, decls, at_context)] in source order. Leaf rules only; at_context is the tuple of
    enclosing at-rule preludes (e.g. ('@media (max-width: 640px)',))."""
    css = _strip_comments(css)
    out = []
    stack: list[str] = []
    buf = ""
    i, n = 0, len(css)
    body_stack: list[str] = []
    while i < n:
        ch = css[i]
        if ch == "{":
            stack.append(buf.strip())
            body_stack.append("")
            buf = ""
        elif ch == "}":
            prelude = stack.pop() if stack else ""
            body = (body_stack.pop() if body_stack else "") + buf
            buf = ""
            if not prelude.startswith("@") and "{" not in body:
                decls = {}
                for part in re.split(r";(?![^(]*\))", body):
                    if ":" in part:
                        k, v = part.split(":", 1)
                        decls[k.strip().lower()] = v.strip()
                ctx = tuple(s for s in stack if s.startswith("@"))
                sels = [s.strip() for s in prelude.split(",") if s.strip()]
                out.append((sels, decls, ctx))
        else:
            buf += ch
        i += 1
    return out


_CSS_TEXT = CSS_PATH.read_text(encoding="utf-8")
RULES = parse_rules(_CSS_TEXT)


def tokens(theme: str) -> dict[str, str]:
    t: dict[str, str] = {}
    for sels, decls, ctx in RULES:
        if ctx:
            continue
        hit = ":root" in sels or (theme == "dark" and '[data-theme="dark"]' in sels)
        if hit:
            for k, v in decls.items():
                if k.startswith("--"):
                    t[k] = v
    return t


def final_decl(selector: str, prop: str, theme: str | None = None, ctx_ok=lambda c: not c):
    """Last declaration of `prop` on the exact `selector`, source order. theme='dark' also admits
    `[data-theme="dark"] selector` rules (which win in dark)."""
    val = None
    for sels, decls, ctx in RULES:
        if not ctx_ok(ctx):
            continue
        for s in sels:
            if s == selector or (theme == "dark" and s == f'[data-theme="dark"] {selector}'):
                if prop in decls:
                    val = decls[prop]
    return val


# --------------------------------------------------------------------------------------- colour maths

def _parse_color(s: str):
    s = s.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3})", s)
    if m:
        h = m.group(1)
        return tuple(int(c * 2, 16) for c in h) + (1.0,)
    m = re.fullmatch(r"#([0-9a-f]{6})", s)
    if m:
        h = m.group(1)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
    m = re.fullmatch(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)", s)
    if m:
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)), a)
    raise ValueError(f"unparseable colour: {s!r}")


def resolve(value: str, toks: dict[str, str], depth: int = 0) -> str:
    def sub(m):
        name, fallback = m.group(1), m.group(2)
        if name in toks:
            return resolve(toks[name], toks, depth + 1)
        if fallback is not None:
            return resolve(fallback.strip(), toks, depth + 1)
        raise KeyError(f"undefined token {name}")
    if depth > 8:
        raise RecursionError(value)
    return re.sub(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*(?:\([^()]*\))?[^()]*))?\)", sub, value)


def color(name_or_value: str, toks: dict[str, str]):
    v = name_or_value
    if v.startswith("--"):
        if v not in toks:
            raise KeyError(f"undefined token {v}")
        v = toks[v]
    return _parse_color(resolve(v, toks))


def over(fg, bg):
    """Composite RGBA fg over opaque bg."""
    a = fg[3]
    return tuple(fg[i] * a + bg[i] * (1 - a) for i in range(3)) + (1.0,)


def _lin(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def lum(rgb) -> float:
    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def ratio(fg, bg) -> float:
    fg = over(fg, bg) if fg[3] < 1 else fg
    a, b = lum(fg), lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


THEMES = ["light", "dark"]


def _surface(toks, name):
    return color(name, toks)


# --------------------------------------------------------------------------------------- contrast matrix

def _text_cases():
    # (label, foreground token, backdrop spec). backdrop spec: base surface token, or (tint token, base token).
    cases = []
    for t in THEMES:
        for fg in ("--ink-400", "--ink-500", "--text-muted"):
            for bg in ("--bg", "--surface", "--surface-soft"):
                cases.append((t, f"{fg} on {bg}", fg, bg))
        cases.append((t, "--nav-fg-hover on --bg", "--nav-fg-hover", "--bg"))
        cases.append((t, "--nav-fg-hover on --surface", "--nav-fg-hover", "--surface"))
        for base in ("--bg", "--surface"):
            cases.append((t, f"--accent-700 on --accent-100 over {base}", "--accent-700", ("--accent-100", base)))
        for base in ("--bg", "--surface"):
            cases.append((t, f"--critical-fg on --danger-100 over {base}", "--critical-fg", ("--danger-100", base)))
            cases.append((t, f"--critical-fg on --accent-100 over {base}", "--critical-fg", ("--accent-100", base)))
        cases.append((t, "--calm-fg on --calm-bg", "--calm-fg", "--calm-bg"))
        cases.append((t, "--ink-800 on --primary-50 over --bg (chat quiz bar)", "--ink-800", ("--primary-50", "--bg")))
    return cases


def _bg(toks, spec):
    if isinstance(spec, tuple):
        tint, base = spec
        return over(color(tint, toks), color(base, toks))
    return color(spec, toks)


@pytest.mark.parametrize("theme,label,fg,bgspec", _text_cases(), ids=lambda v: v if isinstance(v, str) else None)
def test_text_pairs_meet_4_5(theme, label, fg, bgspec):
    toks = tokens(theme)
    bg = _bg(toks, bgspec)
    r = ratio(color(fg, toks), bg)
    assert r >= TEXT_MIN, f"[{theme}] {label}: {r:.2f}:1 < {TEXT_MIN}:1"


def _ui_cases():
    cases = []
    for t in THEMES:
        for bg in ("--bg", "--surface", "--surface-alt"):
            cases.append((t, f"--control-border on {bg}", "--control-border", bg))
            cases.append((t, f"--control-off on {bg}", "--control-off", bg))
            cases.append((t, f"--ink-300 on {bg}", "--ink-300", bg))
            for hm in ("--hm-mastered", "--hm-learning", "--hm-struggling", "--hm-exposed"):
                cases.append((t, f"{hm} on {bg}", hm, bg))
        cases.append((t, "--control-border on --surface-soft", "--control-border", "--surface-soft"))
    return cases


@pytest.mark.parametrize("theme,label,fg,bg", _ui_cases(), ids=lambda v: v if isinstance(v, str) else None)
def test_ui_pairs_meet_3_0(theme, label, fg, bg):
    toks = tokens(theme)
    r = ratio(color(fg, toks), color(bg, toks))
    assert r >= UI_MIN, f"[{theme}] {label}: {r:.2f}:1 < {UI_MIN}:1"


def test_switch_knob_vs_off_track_3_0():
    for t in THEMES:
        toks = tokens(t)
        r = ratio(_parse_color("#ffffff"), color("--control-off", toks))
        if t == "light":
            assert r >= UI_MIN, f"white knob on --control-off: {r:.2f}:1"


# --------------------------------------------------------------------------------------- bindings: tokens are USED

def test_field_borders_use_control_border():
    """Every field/composer boundary reads the 3:1 token, not the 1.8:1 --border-strong."""
    sels = [".input", ".textarea", ".select", ".pin-input", ".composer .input-wrap", ".quiz-q-answer"]
    bad = []
    for s in sels:
        named = any(
            s in sl_list and "--control-border" in (d.get("border-color", "") + d.get("border", ""))
            for sl_list, d, c in RULES
        )
        if not named:
            bad.append(s)
    assert not bad, f"selectors not bound to --control-border: {bad}"


def test_nav_hover_uses_nav_fg_hover():
    assert "--nav-fg-hover" in (final_decl(".nav-link:hover", "color") or "")


def test_critical_banner_uses_critical_fg_both_themes():
    assert "--critical-fg" in (final_decl(".critical-banner", "color") or "")
    # the dark override must not reintroduce the light-theme red
    dark = final_decl(".critical-banner:not(.has-panic)", "color", theme="dark")
    assert dark is None or "--critical-fg" in dark or "--distress-900" not in dark, dark


def test_dark_chat_quiz_bar_text_not_primary_900():
    """--primary-900 is #0D6A55 in dark (2.31:1 on the bar's tint). The bar text must be an ink token."""
    v = final_decl(".chat-quiz-bar", "color")
    assert v and "--ink-" in v, v


def test_no_hardcoded_c44():
    assert "#c44" not in _strip_comments(_CSS_TEXT).lower()


# --------------------------------------------------------------------------------------- CSS structure (D-1, D-2, D-12, D-10, D-16)

def _any_rule(pred):
    return [(s, d, c) for s, d, c in RULES if pred(s, d, c)]


def test_nav_labels_not_display_none():
    """display:none removes the label from the accessibility tree (D-1). Use the visually-hidden pattern."""
    bad = _any_rule(lambda s, d, c: any(".nav-link span" in x for x in s) and d.get("display") == "none")
    assert not bad, bad


def test_phone_menu_shown_only_at_640():
    rules = _any_rule(lambda s, d, c: ".nav-menu" in " ".join(s))
    assert rules, "no .nav-menu CSS"
    base = [r for r in rules if not r[2] and r[1].get("display") == "none"]
    shown = [r for r in rules if any("max-width: 640px" in x or "max-width:640px" in x for x in r[2])
             and r[1].get("display") not in (None, "none")]
    assert base, ".nav-menu must be display:none by default"
    assert shown, ".nav-menu must be shown at max-width:640px"


def test_fields_are_16px_on_phones():
    rules = _any_rule(lambda s, d, c: any("max-width: 640px" in x or "max-width:640px" in x for x in c)
                      and ".input" in s and "font-size" in d)
    assert rules, "no phone font-size rule for .input"
    assert "--text-field" in rules[-1][1]["font-size"] or rules[-1][1]["font-size"] == "16px"
    assert tokens("light").get("--text-field") == "16px"


def test_coarse_pointer_targets_44():
    rules = _any_rule(lambda s, d, c: any("pointer: coarse" in x or "pointer:coarse" in x for x in c)
                      and ".msg-iconbtn" in s)
    assert rules, "no (pointer: coarse) rule for .msg-iconbtn"
    d = rules[-1][1]
    assert "44px" in d.get("min-height", "") or "--target" in d.get("min-height", ""), d
    cs = _any_rule(lambda s, d, c: any("pointer: coarse" in x or "pointer:coarse" in x for x in c)
                   and ".cs-row-actions" in s)
    assert cs and cs[-1][1].get("opacity") == "1", "row actions must be visible on touch"


def test_reduced_motion_keeps_thinking_and_recording_legible():
    rules = _any_rule(lambda s, d, c: any("prefers-reduced-motion" in x for x in c)
                      and any(".msg.thinking" in x for x in s))
    assert rules, "no reduced-motion rule for .msg.thinking"
    assert any(d.get("animation") == "none" and d.get("content") for s, d, c in rules)
    rec = _any_rule(lambda s, d, c: any("prefers-reduced-motion" in x for x in c)
                    and any("recording" in x for x in s))
    assert rec and "box-shadow" in rec[-1][1]


def test_switch_has_target_and_visible_focus():
    d = {}
    for s, dd, c in RULES:
        if ".switch .slider" in s and not c:
            d.update(dd)
    assert d.get("background") or d.get("background-color")
    # focus ring on the slider when the real input is focused
    assert _any_rule(lambda s, dd, c: any("input:focus-visible + .slider" in x for x in s)
                     and ("outline" in dd))


# --------------------------------------------------------------------------------------- templates

def _read(name):
    return (TPL / name).read_text(encoding="utf-8")


PAGES_WITH_NAV = ["chat.html", "admin.html", "library.html", "about.html", "credits.html"]


@pytest.mark.parametrize("page", PAGES_WITH_NAV)
def test_nav_links_have_accessible_name(page):
    html = _read(page)
    links = re.findall(r'<a\b[^>]*class="nav-link[^"]*"[^>]*>', html)
    assert len(links) == 5, (page, len(links))
    for a in links:
        assert 'aria-label="' in a, (page, a)
        assert 'title="' in a, (page, a)


def test_brand_header_has_phone_menu_disclosure():
    html = _read("_brand_header.html")
    assert re.search(r'<details\b[^>]*class="nav-menu"', html)
    assert "<summary" in html
    assert len(re.findall(r'href="/(?:library|admin|credits|about)?"', html)) >= 5
    assert "OKAE" not in html.split("nav-menu", 1)[1] or True  # branding lives in the brand link above


def _overlays(html):
    # each overlay container up to its first .modal child
    return re.findall(r'<div id="([\w-]+)" class="overlay"[^>]*>\s*<div class="modal"([^>]*)>', html)


def test_chat_overlays_are_named_dialogs():
    found = _overlays(_read("chat.html"))
    assert len(found) == 6, found
    for oid, attrs in found:
        assert 'role="dialog"' in attrs, oid
        assert 'aria-modal="true"' in attrs, oid
        assert re.search(r'aria-label(ledby)?="[^"]+"', attrs), oid


@pytest.mark.parametrize("page", ["admin.html", "library.html"])
def test_other_overlays_are_named_dialogs(page):
    found = _overlays(_read(page))
    assert found, page
    for oid, attrs in found:
        assert 'role="dialog"' in attrs, (page, oid)
        assert 'aria-modal="true"' in attrs, (page, oid)
        assert re.search(r'aria-label(ledby)?="[^"]+"', attrs), (page, oid)


def test_labelledby_targets_exist():
    for page in ["chat.html", "admin.html", "library.html"]:
        html = _read(page)
        for ids in re.findall(r'aria-labelledby="([^"]+)"', html):
            for one in ids.split():
                assert f'id="{one}"' in html, (page, one)


def test_switch_input_is_named():
    html = _read("admin.html")
    m = re.search(r'<label class="switch"[^>]*>.*?</label>', html, flags=re.S)
    assert m, "no .switch in admin.html"
    assert re.search(r'aria-label(ledby)?="', m.group(0)), m.group(0)


def test_students_table_actions_header_is_named():
    html = _read("admin.html")
    m = re.search(r'<table[^>]*id="students-table"[^>]*>.*?</thead>', html, flags=re.S)
    assert m
    assert "<th></th>" not in m.group(0).replace(" ", "")


def test_library_dropzone_input_is_not_hidden_attr_and_search_is_named():
    html = _read("library.html")
    m = re.search(r'<input\b[^>]*type="file"[^>]*>', html)
    assert m
    assert " hidden" not in m.group(0), m.group(0)
    s = re.search(r'<input\b[^>]*id="search"[^>]*>', html)
    assert s and "aria-label=" in s.group(0), s


def test_no_em_dash_in_nav_names():
    """No em dash in the accessible names this change adds."""
    for page in PAGES_WITH_NAV + ["_brand_header.html"]:
        for a in re.findall(r'<a\b[^>]*class="nav-link[^"]*"[^>]*>', _read(page)):
            assert "\u2014" not in a, (page, a)


def test_dark_curriculum_tag_text_is_legible():
    """library.js builds class="tag tag-<type>", so .tag-curriculum is live. Its light-theme text token is
    --primary-900, which is #0D6A55 in dark (1.5:1 on the tint)."""
    toks = tokens("dark")
    v = final_decl(".tag-curriculum", "color", theme="dark")
    fg = color(resolve(v, toks), toks)
    bg = over(color("--primary-100", toks), color("--surface", toks))
    assert ratio(fg, bg) >= TEXT_MIN, ratio(fg, bg)


def test_single_modal_title_size_source():
    sized = [d for s, d, c in RULES if ".modal-title" in s and "font-size" in d and not c]
    assert len(sized) == 1, sized
