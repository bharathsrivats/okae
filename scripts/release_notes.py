#!/usr/bin/env python3
"""Print or write the CHANGELOG.md section for a release tag. Standard library only.

    python scripts/release_notes.py --tag v4.4.0 --out dist/notes.md

Picks the section headed `## 4.4.0` (any text after the number is fine); if there is none, the top
`## Unreleased` section. Exit 2 when the section is missing or empty, so a release cannot publish blank notes.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class NoNotes(ValueError):
    pass


def _sections(text: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?m)^## ", text)[1:]
    return [(p.split("\n", 1)[0].strip(), p.split("\n", 1)[1] if "\n" in p else "") for p in parts]


def extract(text: str, tag: str) -> str:
    version = tag.lstrip("v")
    secs = _sections(text)
    pick = next((b for h, b in secs if re.match(rf"v?{re.escape(version)}(?:\b|\s|$)", h)), None)
    if pick is None:
        pick = next((b for h, b in secs if h.lower().startswith("unreleased")), None)
    if pick is None or not pick.strip():
        raise NoNotes(f"CHANGELOG.md has no notes for {tag} and no Unreleased section")
    return pick.strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--changelog", type=Path, default=REPO_ROOT / "CHANGELOG.md")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    try:
        notes = extract(a.changelog.read_text(encoding="utf-8"), a.tag)
    except (OSError, NoNotes) as exc:
        print(f"release_notes: {exc}", file=sys.stderr)
        return 2
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(notes, encoding="utf-8")
    else:
        sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
