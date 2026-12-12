"""v4.3 rev3 — brand-override system.

The OKAE codebase is the reference architecture; a deployer such as
a partner runs the SAME code with the SAME safety semantics,
swapping only the visible mark, the page titles, and a small set of
CSS color tokens. We refuse to fork the codebase for cosmetic
divergence — the brand override system is the single supported way
to re-skin OKAE.

Activation: set `OKAE_BRAND=<id>` in the deploy environment, where
`<id>` is the name of a subdirectory under `app/branding/` containing
a `brand.json` manifest. Unset (or set to `okae`) → the default OKAE
evergreen mark and OKAE wordmark. Set to `example` → the skin under
`app/branding/example/`. Adding a new partner brand is a directory copy
plus a JSON edit — no code change.

The active brand is loaded once at import (cached on the module
object) so per-request lookups are O(1). The Jinja templates pull
the brand dict via a context processor wired in `app/main.py`.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BRAND_DIR = _REPO_ROOT / "app" / "branding"


def _safe_brand_id(value: str | None) -> str:
    """Reject path-traversal and weird casings. Brand IDs are lowercase
    alphanumerics + dashes, matching the directory naming convention.
    Falls back to `okae` (the default) on any anomaly."""
    if not value:
        return "okae"
    v = value.strip().lower()
    if not v.replace("-", "").replace("_", "").isalnum():
        return "okae"
    if len(v) > 32:
        return "okae"
    return v


@lru_cache(maxsize=8)
def load_brand(brand_id: str) -> dict:
    """Read and validate a brand manifest. Cached for the life of the
    worker; deploy-time env settings don't change at runtime, so the
    cache invalidation story is "restart the worker."
    """
    brand_id = _safe_brand_id(brand_id)
    manifest = _BRAND_DIR / brand_id / "brand.json"
    if not manifest.is_file():
        if brand_id != "okae":
            # Asked-for brand doesn't exist on disk — fall back to OKAE
            # rather than crash the worker. Log the fallback so the
            # operator notices the typo.
            try:
                from app.services.logger import log
                log.warn("brand_missing_falling_back_to_okae",
                         requested=brand_id, missing_path=str(manifest))
            except Exception:
                pass
            return load_brand("okae")
        # Even okae missing — return a minimal hard-coded default so
        # the app at least starts; this should never happen in a
        # well-formed checkout.
        return {
            "id":           "okae",
            "name":         "OKAE",
            "tagline":      "Open Kit for AI in Education",
            "title_suffix": "OKAE",
            "mark_kind":    "svg-inline",
            "mark_path":    None,
            "favicon":      "/static/favicon.ico",
            "footer_html":  None,
            "css_overrides": None,
        }

    try:
        with manifest.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        try:
            from app.services.logger import log
            log.error("brand_manifest_invalid", brand=brand_id, exc=str(exc))
        except Exception:
            pass
        return load_brand("okae")

    # Inline the SVG mark contents so templates don't need filesystem
    # access at render time and the static cache headers cover the
    # SVG via the surrounding HTML response.
    mark_path = data.get("mark_path")
    if mark_path:
        mark_full = _REPO_ROOT / mark_path
        if mark_full.is_file():
            try:
                data["mark_svg"] = mark_full.read_text(encoding="utf-8")
            except Exception:
                data["mark_svg"] = None
        else:
            data["mark_svg"] = None
    else:
        data["mark_svg"] = None

    return data


def active_brand() -> dict:
    """The brand selected by `OKAE_BRAND` for this worker process."""
    return load_brand(os.environ.get("OKAE_BRAND", "okae"))


# Convenience for templates / non-Flask callers
def name() -> str:    return active_brand().get("name", "OKAE")
def tagline() -> str: return active_brand().get("tagline", "Open Kit for AI in Education")
def title_suffix() -> str: return active_brand().get("title_suffix", "OKAE")
