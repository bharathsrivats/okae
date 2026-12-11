#!/usr/bin/env python3
"""Render brand-specific copies of OKAE documentation.

The OKAE source documentation (Whitepaper, Tech Spec, One-pager, deploy
READMEs) is maintained as a single set of markdown / HTML files under
`app/static/docs/` and `deploy/`. When a partner deployment (such as
Example) ships, it wants those documents branded for the partner — the
Whitepaper title should read "Example · OKAE — Open Kit for AI in Education"
rather than "OKAE — Open Kit for AI in Education", and a deployment-
notice block should appear after the metadata header to make the
distinction between the partner deployment and the upstream architecture
explicit.

This script generates brand-substituted copies of the source docs at
the partner's `docs_prefix` location (per `app/branding/<id>/brand.json`)
without touching the source. The Flask app's about / credits / setup
templates use `{{ brand.docs_prefix }}` to link to the brand-specific
copies, so OKAE users see OKAE docs and Example users see Example · OKAE docs.

The transformation is intentionally minimal:
  1. The very first H1 heading (`# OKAE — ...`) is rewritten to use the
     partner's `deployment_name` (e.g. `# Example · OKAE — ...`).
  2. The HTML `<title>` tag in the One-pager is similarly rewritten.
  3. A `deployment_notice` blockquote is inserted immediately after the
     metadata header (after the first `---` separator).
  4. All other references to "OKAE" — pipeline benchmark, safety
     architecture, technical spec sections, GitHub links — are LEFT
     UNCHANGED, because they refer to the upstream reference
     architecture name (which is, and always will be, "OKAE").

For the default brand (id="okae"), this script is a no-op — the source
docs ARE the OKAE versions.

Usage:
    python3 scripts/render_brand_docs.py <brand_id>

Run idempotently from `deploy/pi/setup.sh` after the brand env var is
captured. Safe to re-run; output directory is clobbered each time.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Source docs to brand. (source_path, output_basename) tuples; output goes
# to the partner's docs_prefix folder.
SOURCE_DOCS = [
    "app/static/docs/OKAE_Whitepaper.html",
    "app/static/docs/OKAE_Technical_Spec.html",
    "app/static/docs/OKAE_Executive_Brief.html",
    "app/static/docs/OKAE_Privacy.md",
]
# PDF files are pre-built from the markdown source; we copy them as-is
# into the brand folder so the doc-card links don't 404. PDF regeneration
# with Example branding requires pandoc + a styling pass; documented as
# partner future-work in the deployer's own notes. The HTML/MD views
# carry the Example branding immediately and are what students/teachers see
# when they click "View Whitepaper" inside the running tutor app.
PASSTHROUGH_DOCS = [
    "app/static/docs/OKAE_Whitepaper.pdf",
    "app/static/docs/OKAE_Technical_Spec.pdf",
    "app/static/docs/OKAE_Executive_Brief.pdf",
    "app/static/docs/OKAE_Executive_Brief_ES.pdf",
    "app/static/docs/OKAE_Setup_Guide.pdf",
]
# Additional repo-level docs that the deployer reads. These ship under
# `deploy/` and don't move with the brand — they ARE the upstream
# deployment instructions and should keep saying "OKAE" since that's
# the codebase the user is installing. Brand-specific deploy notes for
# Example live in `the deployer's own notes` (already brand-aware).
SKIP_FOR_NOW = [
    "README.md",
    "deploy/pi/README.md",  # explicit OKAE upstream install instructions
    "deploy/DEPLOY.md",
]


def load_brand(brand_id: str) -> dict:
    manifest = REPO / "app" / "branding" / brand_id / "brand.json"
    if not manifest.is_file():
        raise SystemExit(f"ERROR: brand manifest not found: {manifest}")
    with manifest.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    # Stamp the brand_id into the dict so transform functions can branch
    # on partner identity without an extra parameter.
    data["_brand_id"] = brand_id
    return data


def transform_markdown(source_text: str, brand: dict) -> str:
    """Apply the brand transformations to a markdown source doc.

    Five transformations (in order):
      1. Rewrite the first H1 heading to the brand's deployment_name
      2. Insert the brand's deployment_notice after the first `---`
         metadata separator
      3. Insert the brand's partnership_block immediately before the
         `## Originator and Terms` heading (so partner-specific creator
         + partner delineation lands right next to the legal section
         that allocates responsibility). Only applied for brands that
         declare a partnership_block in brand.json — default OKAE
         brand has none, so its docs stay open-ended on deployer
         identity.
    """
    out = source_text
    deployment_name = brand["deployment_name"]
    notice = brand.get("deployment_notice") or ""
    partnership = brand.get("partnership_block") or ""

    # 1) Rewrite the FIRST H1 heading. Two source patterns to cover:
    #    (a) `# OKAE — Some Title` (em-dash style, e.g. Whitepaper, Tech Spec)
    #    (b) `# OKAE Some Title`   (plain space style, e.g. Privacy doc)
    #    Both become `# Example · OKAE — Some Title` so the partner deployment
    #    has a consistent header across every shipped doc — without this,
    #    the Privacy PDF kept its plain "OKAE Privacy" header even on the
    #    Example build, which made the Example/OKAE co-brand inconsistent.
    out = re.sub(
        r"^(# )OKAE\s+(?:—\s+)?(.+)$",
        rf"\g<1>{deployment_name} — \g<2>",
        out,
        count=1,
        flags=re.MULTILINE,
    )

    # 2) Insert deployment notice after the first `---` (after metadata).
    if notice:
        parts = out.split("\n---\n", 1)
        if len(parts) == 2:
            out = parts[0] + "\n---\n\n" + notice + "\n" + parts[1]

    # 3) Insert partnership delineation block right before "## Originator and Terms"
    #    (or "## NN. Originator and Terms" for numbered sections like Tech Spec §16).
    #    Only applies for brands with a partnership_block (i.e. partner-branded
    #    deployments like Example; default OKAE stays open-ended).
    if partnership:
        # Match "## Originator and Terms" optionally prefixed by a number ("## 16. Originator...")
        m = re.search(r"^(##\s+(?:\d+\.\s+)?Originator and Terms\b)",
                      out, flags=re.MULTILINE)
        if m:
            insert_pos = m.start()
            out = out[:insert_pos] + partnership + "\n---\n\n" + out[insert_pos:]

    return out


def transform_html(source_text: str, brand: dict) -> str:
    """Brand-substitute a One-pager HTML file.

    Five transformations:
      1. <title> rewrite to brand.deployment_name
      2. <h1> rewrite to brand.deployment_name
      3. Deployment-notice block injected after the first <h1>
      4. CSS color tokens (--primary-*, --accent-*, --ink-*, --paper*)
         in the <style> block rewritten from brand.colors if present
         (partner brands like Example set blue/teal; default OKAE keeps the
         forest-green source colors so this is a no-op for OKAE)
      5. Hero mark SVG block replaced with brand.mark_svg content if
         the brand ships an inline SVG mark (so the Example One-Pager shows
         the Example logo, not the OKAE evergreen tree)
    """
    out = source_text
    deployment_name = brand["deployment_name"]
    notice = brand.get("deployment_notice") or ""

    # 1) Rewrite <title>OKAE — ...</title>  → "Example · OKAE — ..." for the
    #    browser tab. Partner identification IS needed in the tab title
    #    because there's no visual mark there.
    out = re.sub(
        r"(<title>)OKAE( — [^<]*)(</title>)",
        rf"\g<1>{deployment_name}\g<2>\g<3>",
        out,
        count=1,
    )
    # 2) The VISIBLE H1 stays "OKAE". The brand mark (the SVG block above
    #    the H1) identifies the partner — repeating "Example · OKAE" in the
    #    H1 right next to the Example mark is the duplication the user has
    #    already corrected on the live UI templates. Leaving the H1 text
    #    unchanged honors that decision.
    #    (No regex needed — the source <h1>OKAE</h1> already says "OKAE".)

    # 3) Inject a deployment notice paragraph after the first <h1>
    if notice:
        clean = notice.lstrip("> ").replace("\n", " ")
        parts = clean.split("**")
        rendered = "".join(
            (f"<b>{p}</b>" if i % 2 == 1 else p)
            for i, p in enumerate(parts)
        )
        accent = (brand.get("colors") or {}).get("accent_500", "#4FA9D7")
        notice_html = (
            f'<div class="deployment-notice" style="border-left:4px solid {accent}; '
            f'background:rgba(79,169,215,0.08); padding:12px 16px; margin:16px 0; '
            f'font-size:13px; line-height:1.5;">'
            + rendered
            + "</div>"
        )
        out = re.sub(r"(</h1>)", rf"\g<1>\n{notice_html}", out, count=1)

    # 4) CSS color-token substitution. The source One-Pager defines
    #    its palette as CSS custom properties in :root { --primary-700: ... }.
    #    For partner deployments we rewrite each token in place from the
    #    brand.colors object. Order matters — the longest token names
    #    first to avoid partial matches.
    colors = brand.get("colors") or {}
    if colors:
        # Map JSON key → CSS custom-property name + the OKAE source default
        # we're replacing.
        TOKEN_MAP = [
            ("primary_700", "--primary-700", "#0d6a55"),
            ("primary_500", "--primary-500", "#137a62"),
            ("primary_300", "--primary-300", "#1a9e82"),
            ("accent_700",  "--accent-700",  "#7d6427"),
            ("accent_500",  "--accent-500",  "#a98947"),
            ("accent_300",  "--accent-300",  "#c2a36a"),
            ("ink_900",     "--ink-900",     "#0a2a22"),
            ("ink_700",     "--ink-700",     "#1f4f41"),
            ("ink_500",     "--ink-500",     "#4d6b60"),
            ("paper_warm",  "--paper-warm",  "#f4efe1"),
            ("paper",       "--paper",       "#faf8f1"),
        ]
        for json_key, css_var, _default_hex in TOKEN_MAP:
            new_val = colors.get(json_key)
            if not new_val:
                continue
            # Replace inside the :root { ... } declaration.
            out = re.sub(
                rf"({re.escape(css_var)}\s*:\s*)#[0-9a-fA-F]+",
                rf"\g<1>{new_val}",
                out,
            )
        # Also rewrite the inline-rendered radial gradient that uses
        # rgba(168, 137, 71, ...) (the OKAE warm-gold) — replace with
        # the partner's accent color (parsed from hex).
        partner_accent = colors.get("accent_500")
        if partner_accent and partner_accent.startswith("#") and len(partner_accent) == 7:
            r = int(partner_accent[1:3], 16)
            g = int(partner_accent[3:5], 16)
            b = int(partner_accent[5:7], 16)
            out = re.sub(
                r"rgba\(168,\s*137,\s*71,\s*([\d.]+)\)",
                rf"rgba({r}, {g}, {b}, \g<1>)",
                out,
            )

    # 5) Replace the hero mark image. The OKAE source One-Pager embeds
    #    the OKAE wordmark PNG as the hero image. For a partner brand
    #    deployment, we swap in the partner's CO-BRAND PNG (Example·OKAE
    #    lockup with both marks) so the page hero reads as a
    #    co-branded artifact, not just OKAE.
    import base64
    _brand_id = brand.get("_brand_id", "")
    cobrand_png = REPO / "app/static/img/logos/example_okae_cobrand_light.png"
    if _brand_id == "example" and cobrand_png.is_file():
        b64 = base64.b64encode(cobrand_png.read_bytes()).decode()
        new_img = (
            '<img class="hero-mark hero-mark-cobrand" '
            'alt="Example · OKAE — Open Kit for AI in Education" '
            f'src="data:image/png;base64,{b64}" />'
        )
        # Replace the whole <img class="hero-mark ...">  tag (self-closing).
        out = re.sub(
            r'<img class="hero-mark[^"]*"[^>]*/?>',
            lambda m: new_img,
            out,
            count=1,
        )
        # Also bump the visually-hidden H1 / sub to the co-brand wording
        # so accessibility text matches what the image presents.
        out = re.sub(
            r'<h1 class="sr-only">OKAE</h1>',
            '<h1 class="sr-only">Example · OKAE</h1>',
            out,
            count=1,
        )

    return out


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: render_brand_docs.py <brand_id>")
    brand_id = sys.argv[1].strip().lower()

    brand = load_brand(brand_id)
    if brand_id == "okae" or brand["deployment_name"] == brand["architecture_name"]:
        print(f"brand={brand_id}: deployment_name == architecture_name; "
              f"source docs are the brand docs. No-op.")
        return

    # Resolve the output directory from the brand's docs_prefix.
    # docs_prefix is a URL path like "/static/docs/example" — strip the leading
    # "/static" since the templates serve from app/static.
    docs_prefix = brand["docs_prefix"]
    if not docs_prefix.startswith("/static/"):
        sys.exit(f"ERROR: brand.docs_prefix must start with /static/ (got {docs_prefix})")
    rel = docs_prefix[len("/static/"):].lstrip("/")
    out_dir = REPO / "app" / "static" / rel
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    print(f"output dir: {out_dir}")

    for src_rel in SOURCE_DOCS:
        src = REPO / src_rel
        if not src.is_file():
            print(f"  skip (missing): {src_rel}")
            continue
        text = src.read_text(encoding="utf-8")
        if src.suffix == ".md":
            new_text = transform_markdown(text, brand)
        elif src.suffix == ".html":
            new_text = transform_html(text, brand)
        else:
            new_text = text
        dst = out_dir / src.name
        dst.write_text(new_text, encoding="utf-8")
        print(f"  wrote: {dst.relative_to(REPO)}  ({len(new_text)} bytes)")

    # Passthrough PDFs (binary copy; OKAE-branded for now)
    for src_rel in PASSTHROUGH_DOCS:
        src = REPO / src_rel
        if not src.is_file():
            print(f"  skip pdf (missing): {src_rel}")
            continue
        dst = out_dir / src.name
        shutil.copy2(src, dst)
        print(f"  copied (passthrough): {dst.relative_to(REPO)}  ({dst.stat().st_size} bytes)")

    print(f"\ndone. brand={brand_id} ({brand['deployment_name']}) docs rendered to {out_dir.relative_to(REPO)}")
    print("note: PDFs are passthrough copies (still OKAE-branded). Regenerate them")
    print("      with pandoc if Example-branded PDFs are required.")


if __name__ == "__main__":
    main()
