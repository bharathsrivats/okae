#!/usr/bin/env python3
"""Write a CycloneDX 1.5 JSON software bill of materials from requirements.lock.

Standard library only, so it runs on a bare CI runner or on the Pi.

    python scripts/make_sbom.py --out dist/okae-sbom.cdx.json

The output is deterministic: the same lock, version and commit always give
byte-identical JSON (sorted components, a serial number derived from the
inputs, and a timestamp taken from SOURCE_DATE_EPOCH or the commit date, never
from the wall clock). Nothing generated is committed; the release workflow runs
this script and attaches the file.

Fails closed: a lock line that is not an exact `name==version` pin, or a name
listed twice, stops the run instead of producing a partial SBOM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCK = REPO_ROOT / "requirements.lock"
APP_NAME = "open-edtech-ai-kit"
_PIN = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<ver>[A-Za-z0-9][A-Za-z0-9._+!-]*)$"
)
_HASH = re.compile(r"--hash=sha256:(?P<h>[0-9a-fA-F]{64})")
_NS_UUID = uuid.UUID("6f1d3a52-0c1e-5b7e-9a41-2d6f0b9c8e11")  # fixed namespace for serials


class LockError(ValueError):
    pass


def canonical_name(name: str) -> str:
    """PEP 503 normalised name, which is also the purl form for PyPI."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_lock(text: str) -> list[dict]:
    """Return [{name, version, hashes}] sorted by name. Raises LockError."""
    entries: dict[str, dict] = {}
    logical: list[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0] if " #" in raw else raw
        if line.lstrip().startswith("#"):
            continue
        line = line.rstrip()
        if line.endswith("\\"):
            buf += line[:-1] + " "
            continue
        buf += line
        if buf.strip():
            logical.append(buf.strip())
        buf = ""
    if buf.strip():
        logical.append(buf.strip())
    for item in logical:
        hashes = [m.group("h").lower() for m in _HASH.finditer(item)]
        req = _HASH.sub("", item).strip()
        m = _PIN.match(req)
        if not m:
            raise LockError(f"not an exact pin: {item!r}")
        key = canonical_name(m.group("name"))
        if key in entries:
            raise LockError(f"duplicate entry: {key}")
        entries[key] = {"name": key, "version": m.group("ver"), "hashes": sorted(hashes)}
    if not entries:
        raise LockError("lock file has no entries")
    return [entries[k] for k in sorted(entries)]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=15
        )  # fixed argv built in this file and a read-only git query; no shell  # nosec B603,B607
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None


def repo_version() -> str:
    cff = REPO_ROOT / "CITATION.cff"
    if cff.exists():
        m = re.search(r'^version:\s*"?([^"\s#]+)"?', cff.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return "0.0.0"


def _timestamp(commit_time: str | None) -> str | None:
    sde = os.environ.get("SOURCE_DATE_EPOCH")
    if sde and sde.isdigit():
        return datetime.fromtimestamp(int(sde), tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if commit_time:
        try:
            dt = datetime.fromisoformat(commit_time)
            return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return None
    return None


def build_sbom(entries: list[dict], *, version: str, commit: str | None,
               lock_sha256: str, commit_time: str | None = None) -> dict:
    components = []
    for e in entries:
        purl = f"pkg:pypi/{e['name']}@{e['version']}"
        comp = {
            "type": "library",
            "bom-ref": purl,
            "name": e["name"],
            "version": e["version"],
            "scope": "required",
            "purl": purl,
        }
        if e["hashes"]:
            comp["hashes"] = [{"alg": "SHA-256", "content": h} for h in e["hashes"]]
        components.append(comp)
    root_ref = f"pkg:generic/{APP_NAME}@{version}"
    serial = uuid.uuid5(_NS_UUID, f"{APP_NAME}|{version}|{commit or ''}|{lock_sha256}")
    metadata: dict = {
        "component": {
            "type": "application",
            "bom-ref": root_ref,
            "name": APP_NAME,
            "version": version,
            "description": "Offline AI tutor for classrooms (reference architecture)",
            "licenses": [{"license": {"id": "Apache-2.0"}}] if _is_apache() else [],
            "properties": [{"name": "okae:git-commit", "value": commit or "unknown"}],
        },
        "properties": [
            {"name": "okae:lock-sha256", "value": lock_sha256},
            {"name": "okae:source", "value": "requirements.lock"},
        ],
        "tools": {"components": [{"type": "application", "name": "scripts/make_sbom.py"}]},
    }
    if not metadata["component"]["licenses"]:
        del metadata["component"]["licenses"]
    ts = _timestamp(commit_time)
    if ts:
        metadata["timestamp"] = ts
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": metadata,
        "components": components,
        "dependencies": [
            {"ref": root_ref, "dependsOn": [c["bom-ref"] for c in components]},
            *({"ref": c["bom-ref"], "dependsOn": []} for c in components),
        ],
    }


def _is_apache() -> bool:
    lic = REPO_ROOT / "LICENSE"
    try:
        return "Apache License" in lic.read_text(encoding="utf-8")[:400]
    except OSError:
        return False


def render(sbom: dict) -> str:
    return json.dumps(sbom, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    ap.add_argument("--out", type=Path, help="output file (default: stdout)")
    ap.add_argument("--version", help="release version (default: CITATION.cff)")
    ap.add_argument("--commit", help="git commit (default: git rev-parse HEAD)")
    args = ap.parse_args(argv)
    try:
        raw = args.lock.read_bytes()
        entries = parse_lock(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, LockError) as exc:
        print(f"make_sbom: {exc}", file=sys.stderr)
        return 2
    commit = args.commit or _git("rev-parse", "HEAD")
    commit_time = _git("show", "-s", "--format=%cI", commit) if commit else None
    sbom = build_sbom(
        entries,
        version=args.version or repo_version(),
        commit=commit,
        lock_sha256=hashlib.sha256(raw).hexdigest(),
        commit_time=commit_time,
    )
    text = render(sbom)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"make_sbom: wrote {args.out} ({len(entries)} components)", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
