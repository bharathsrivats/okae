"""UX-3 guards (referee findings F1 to F3 of UX-2, commit 63bdaf3).

F1  The teacher console's urgent banner sticks to the top of the screen. The top bar must scroll away on that page
    (so the stuck banner can never cover the nav or the phone Menu button) and, while it is on screen, it must sit
    above the banner so the open phone menu is not hidden behind it.
F2  Fold headers are tap targets: at least 44 px.
F3  Every accessible name the templates carry (aria-label, visually hidden text, disclosure summaries) has a
    Spanish entry in es.json, so a Spanish-speaking child or teacher does not hear English on a screen reader.

Pure file reads: no browser, no server.
"""
from __future__ import annotations

import json
import re

import pytest

from tests.test_css_contrast import ROOT, RULES, TPL


def _px(v):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)px", (v or "").strip())
    return float(m.group(1)) if m else None


def _cascade(selectors: set[str], prop: str):
    """Last value of `prop` over top-level rules whose selector is one of `selectors` (source order; the admin
    rule `body.app-admin .topbar` is declared after the base rules, so later wins here as it does in the browser:
    higher specificity as well)."""
    val = None
    for sels, decls, ctx in RULES:
        if ctx:
            continue
        if any(s in selectors for s in sels) and prop in decls:
            val = decls[prop]
    return val


ADMIN_TOPBAR = {".topbar", "body.app-admin .topbar"}


def test_admin_topbar_is_not_sticky_so_the_stuck_banner_cannot_cover_it():
    assert "body.app-admin .topbar" in {s for sels, _, c in RULES if not c for s in sels}, \
        "the teacher console must state its own top bar position, not rely on source order"
    assert _cascade(ADMIN_TOPBAR, "position") in ("static", "relative")


def test_admin_topbar_stacks_above_the_banner_so_the_phone_menu_is_not_hidden():
    banner_z = _cascade({"body.app-admin #critical-banner"}, "z-index")
    top_z = _cascade(ADMIN_TOPBAR, "z-index")
    assert banner_z is not None and top_z is not None
    assert int(top_z) > int(banner_z), (top_z, banner_z)


def test_banner_is_still_sticky_for_the_teacher():
    assert _cascade({"body.app-admin #critical-banner"}, "position") == "sticky"


def test_ed_fold_summary_is_a_44px_target():
    h = _px(_cascade({".ed-fold > summary"}, "min-height"))
    assert h is not None and h >= 44, h


def _names(html: str) -> set[str]:
    html = re.sub(r"\{#.*?#\}", "", html, flags=re.S)
    out = set(re.findall(r'aria-label="([^"{]*)"', html))
    out |= set(re.findall(r'visually-hidden">([^<{]*)<', html))
    out |= set(re.findall(r"<summary[^>]*>([^<{]*)", html))
    return {" ".join(n.split()) for n in out if n.strip()}


PACK = json.loads((ROOT / "app" / "static" / "i18n" / "es.json").read_text(encoding="utf-8"))["strings"]


@pytest.mark.parametrize("page", sorted(p.name for p in TPL.glob("*.html")))
def test_every_accessible_name_has_a_spanish_entry(page):
    missing = sorted(n for n in _names((TPL / page).read_text(encoding="utf-8")) if n not in PACK)
    assert not missing, missing


def test_spanish_entries_for_new_names_are_not_english_copies():
    for k in ("Menu", "Actions"):
        assert PACK[k] and PACK[k] != k
