#!/usr/bin/env python3
"""Fail when pip-audit reports an advisory nobody has triaged.

    pip-audit -r requirements.lock --no-deps --disable-pip -f json -o audit.json || true
    python scripts/audit_deps.py --report audit.json

Every advisory in the report must be listed in security/advisories.json under the same package, with a
class that states why it is tolerated and which tests guard that reason. Exit codes: 0 all triaged,
1 an untriaged advisory, 2 the report or the triage file cannot be trusted (missing, not JSON, no packages
audited, unknown class). An audit that audited nothing is a failure, never a pass.

Standard library only.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRIAGE = REPO_ROOT / "security" / "advisories.json"


class AuditError(ValueError):
    pass


def load_report(path: Path) -> dict[tuple[str, str], dict]:
    """{(advisory id, package): {version, fix_versions}} from a pip-audit JSON report."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"cannot read the report {path}: {exc}") from exc
    deps = data.get("dependencies") if isinstance(data, dict) else None
    if not isinstance(deps, list) or not deps:
        raise AuditError("the report lists no audited packages")
    found: dict[tuple[str, str], dict] = {}
    for dep in deps:
        if not isinstance(dep, dict) or "name" not in dep:
            raise AuditError("the report has a package entry without a name")
        for vuln in dep.get("vulns") or []:
            found[(str(vuln["id"]), str(dep["name"]).lower())] = {
                "version": dep.get("version", "?"), "fix_versions": vuln.get("fix_versions") or []}
    found[("", "")] = {"packages": len(deps)}        # carried for the summary line
    return found


def load_triage(path: Path) -> dict[tuple[str, str], str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        classes, advisories = data["classes"], data["advisories"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise AuditError(f"cannot read the triage file {path}: {exc}") from exc
    out: dict[tuple[str, str], str] = {}
    for vid, entry in advisories.items():
        cls = entry.get("class") if isinstance(entry, dict) else None
        if cls not in classes:
            raise AuditError(f"{vid}: class {cls!r} is not defined in the triage file")
        out[(vid, str(entry.get("package", "")).lower())] = cls
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", type=Path, required=True, help="pip-audit JSON report")
    ap.add_argument("--triage", type=Path, default=DEFAULT_TRIAGE)
    args = ap.parse_args(argv)
    try:
        report = load_report(args.report)
        triage = load_triage(args.triage)
    except AuditError as exc:
        print(f"audit_deps: {exc}", file=sys.stderr)
        return 2
    packages = report.pop(("", ""))["packages"]
    untriaged = sorted(k for k in report if k not in triage)
    stale = sorted(k for k in triage if k not in report)
    by_class = collections.Counter(triage[k] for k in report if k in triage)
    affected = len({pkg for _vid, pkg in report})
    print(f"audit_deps: {packages} packages audited, {len(report)} advisories in {affected} packages; "
          f"triaged by class: {dict(sorted(by_class.items())) or 'none'}")
    for vid, pkg in stale:
        print(f"audit_deps: stale triage entry (no longer reported, can be removed): {vid} [{pkg}]")
    if untriaged:
        for vid, pkg in untriaged:
            info = report[(vid, pkg)]
            fix = ", ".join(info["fix_versions"]) or "no fixed release listed"
            print(f"audit_deps: UNTRIAGED {vid} in {pkg} {info['version']} (fix: {fix})", file=sys.stderr)
        print(f"audit_deps: {len(untriaged)} advisory(ies) not in {args.triage.name}. Read each one, then "
              "upgrade or add it with a class and a reason.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
