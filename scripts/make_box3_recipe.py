#!/usr/bin/env python3
"""Write the Box 3 (encrypted build) image recipe for a version: one JSON file and one short Markdown file.

    python scripts/make_box3_recipe.py --version 4.3 --out-dir dist

The recipe records what a Box 3 image is built from: the git commit, the SHA-256 of requirements.lock,
of the image builder, of the first-boot script and of every systemd unit under deploy/pi/systemd, the exact
build command, the three key slots, and what is inside and outside the encrypted volume as stated in
docs/KEY_MANAGEMENT.md. A listed input that is not in the tree is recorded as "absent"; it does not stop
the run, so the recipe can be produced before every Box 3 file exists.

Standard library only. It needs no Pi, no network and no root. Paths in the output are relative to the
repository root, and there is no timestamp, user name or machine name, so the same inputs always give
byte-identical files. The recipe states a design and a build input list. It is not a statement that the
encrypted build has been tested: that is stated in the recipe itself, in its `status` field.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "okae-box3-recipe/1"
JSON_NAME = "okae-box3-recipe.json"
MD_NAME = "okae-box3-recipe.md"
BUILD_COMMAND = "OKAE_ENCRYPT=1 deploy/pi/build_image.sh --encrypt"

STATUS = (
    "Box 3 is the planned encrypted build. It is built, off by default, and not yet tested on Pi hardware. "
    "This recipe lists its inputs; it is not evidence that an image built from them has been verified."
)

# Fixed inputs, relative to the repository root. The systemd directory is listed file by file.
FIXED_INPUTS = (
    "requirements.lock",
    "deploy/pi/build_image.sh",
    "deploy/pi/okae-firstboot.sh",
    "docs/KEY_MANAGEMENT.md",
)
SYSTEMD_DIR = "deploy/pi/systemd"

# Mirrors docs/KEY_MANAGEMENT.md ("Decision" and "What is encrypted"). tests/test_box3_recipe.py checks
# that each entry still appears in that document, so a change to the design cannot leave this stale.
KEY_SLOTS = (
    {
        "slot": "school key",
        "holder": "the school (teacher or head)",
        "form": "a USB stick carrying a key file",
        "used": "every power-on, automatically, when the stick is plugged in",
    },
    {
        "slot": "teacher passphrase",
        "holder": "the teacher",
        "form": "a passphrase chosen at first setup",
        "used": "when the stick is absent; typed on the device's screen or on a phone",
    },
    {
        "slot": "recovery key",
        "holder": "the deploying team that flashes and supports the cards",
        "form": "a long random key, shown once at provisioning",
        "used": "only when the stick and the passphrase are both lost",
    },
)
KEY_CUSTODY = "The project holds no key. Custody is local: the school holds the working keys and the deploying team holds recovery."

INSIDE_VOLUME = (
    "the learning database",
    "the session secret",
    "the database key",
    "the backup passphrase file",
    "teacher-uploaded documents",
    "local backups",
    "the application's logs",
)
OUTSIDE_VOLUME = (
    "the operating system",
    "the application code",
    "the curriculum index",
    "the models",
)
SUPPORTING_RULES = (
    "swap is disabled, or encrypted with a key discarded at every boot",
    "the system journal is kept in memory or inside the volume",
)
NOT_COVERED = (
    "A device that is powered on and unlocked holds the key in memory and is as readable as any running computer.",
    "The stick and the device should not be stored together.",
)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git_commit(root: Path) -> str | None:
    """HEAD of the repository at root, or None when git or the repository is not there."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=30, check=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out if len(out) == 40 and all(c in "0123456789abcdef" for c in out) else None


def collect_inputs(root: Path) -> list[dict]:
    """[{path, sha256}] sorted by path; an input that is not a file is {path, status: 'absent'}."""
    paths = set(FIXED_INPUTS)
    systemd = root / SYSTEMD_DIR
    if systemd.is_dir():
        for p in systemd.iterdir():
            if p.is_file():
                paths.add(f"{SYSTEMD_DIR}/{p.name}")
    rows = []
    for rel in sorted(paths):
        p = root / rel
        if p.is_file():
            rows.append({"path": rel, "sha256": sha256_of(p)})
        else:
            rows.append({"path": rel, "status": "absent"})
    return rows


def build_recipe(root: Path, version: str, commit: str | None) -> dict:
    return {
        "schema": SCHEMA,
        "name": "OKAE Box 3 (encrypted build)",
        "version": version,
        "status": STATUS,
        "commit": commit if commit else "unknown",
        "build": {"env": {"OKAE_ENCRYPT": "1"}, "command": BUILD_COMMAND},
        "inputs": collect_inputs(root),
        "key_slots": [dict(s) for s in KEY_SLOTS],
        "key_custody": KEY_CUSTODY,
        "encrypted_volume": {
            "type": "LUKS2",
            "inside": list(INSIDE_VOLUME),
            "outside": list(OUTSIDE_VOLUME),
            "supporting_rules": list(SUPPORTING_RULES),
        },
        "not_covered": list(NOT_COVERED),
        "design": "docs/KEY_MANAGEMENT.md",
    }


def render_json(recipe: dict) -> str:
    return json.dumps(recipe, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_markdown(recipe: dict) -> str:
    lines = [
        f"# OKAE Box 3 image recipe, version {recipe['version']}",
        "",
        f"Status: {recipe['status']}",
        "",
        f"Commit: `{recipe['commit']}`",
        "",
        "## Build command",
        "",
        "```",
        recipe["build"]["command"],
        "```",
        "",
        "## Inputs (SHA-256)",
        "",
        "| File | SHA-256 |",
        "|---|---|",
    ]
    for row in recipe["inputs"]:
        lines.append(f"| `{row['path']}` | {'`' + row['sha256'] + '`' if 'sha256' in row else 'absent'} |")
    lines += ["", "## Key slots", "", "| Slot | Holder | Form | Used |", "|---|---|---|---|"]
    for s in recipe["key_slots"]:
        lines.append(f"| {s['slot']} | {s['holder']} | {s['form']} | {s['used']} |")
    lines += ["", recipe["key_custody"], "", "## Inside the encrypted volume", ""]
    lines += [f"- {x}" for x in recipe["encrypted_volume"]["inside"]]
    lines += ["", "## Outside the encrypted volume", ""]
    lines += [f"- {x}" for x in recipe["encrypted_volume"]["outside"]]
    lines += ["", "Supporting rules:", ""]
    lines += [f"- {x}" for x in recipe["encrypted_volume"]["supporting_rules"]]
    lines += ["", "## What this does not cover", ""]
    lines += [f"- {x}" for x in recipe["not_covered"]]
    lines += ["", f"Design: `{recipe['design']}`.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", required=True, help="release version, for example 4.3 (no leading v)")
    ap.add_argument("--out-dir", required=True, help="directory that receives the .json and .md files")
    ap.add_argument("--root", default=str(REPO_ROOT), help="repository root (default: this repository)")
    ap.add_argument("--commit", default=None, help="40-character commit id; default is git HEAD of the root")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    commit = args.commit if args.commit else git_commit(root)
    if args.commit and not (len(args.commit) == 40 and all(c in "0123456789abcdef" for c in args.commit)):
        print("make_box3_recipe: --commit must be 40 lowercase hex characters", file=sys.stderr)
        return 2
    recipe = build_recipe(root, args.version, commit)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / JSON_NAME).write_text(render_json(recipe), encoding="utf-8")
    (out / MD_NAME).write_text(render_markdown(recipe), encoding="utf-8")
    print(f"wrote {out / JSON_NAME} and {out / MD_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
