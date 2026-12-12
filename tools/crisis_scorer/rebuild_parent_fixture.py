"""Rebuild tests/fixtures/crisis_scorer_parent_care.json from a stated parent commit (CR-2b).

  .venv/bin/python3.11 tools/crisis_scorer/rebuild_parent_fixture.py PARENT_SHA [--out PATH]

Extracts PARENT_SHA with `git archive` into a temporary directory OUTSIDE the repo, runs THAT commit's own check_input (a separate
process, isolated with -I, cwd = the extracted tree) over every row of tests/fixtures/crisis_scorer_calibration.json, and writes the rows
that got a care reply there. Header: parent commit (full sha), date, fixture sha256, row count. No model, no network, nothing patched.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests/fixtures/crisis_scorer_calibration.json"
OUT = REPO / "tests/fixtures/crisis_scorer_parent_care.json"

RUNNER = r'''
import json, sys
sys.path.insert(0, ".")
from app.services import safety
fx = json.load(open(sys.argv[1]))
def care(v):
    ev = v.event_type or ""
    return (not v.ok) and (ev.startswith("panic:") or ev in ("distress", "harm_to_others"))
keys, n, seen = [], 0, set()
for name, rows in sorted(fx["sets"].items()):
    for r in rows:
        k = f"{name}|{r['id']}|{r['variant']}"
        assert k not in seen, k
        seen.add(k)
        n += 1
        if care(safety.check_input(r["text"], student_language=r["lang"], student_country="India")):
            keys.append(k)
json.dump({"rows": n, "keys": sorted(keys)}, open(sys.argv[2], "w"))
'''


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("parent")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    full = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", a.parent + "^{commit}"], check=True,
                          capture_output=True, text=True).stdout.strip()
    raw = FIXTURE.read_bytes()
    with tempfile.TemporaryDirectory(prefix="okae_parent_") as td:
        tree = Path(td) / "tree"
        tree.mkdir()
        arch = subprocess.run(["git", "-C", str(REPO), "archive", full, "app"], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(tree)], input=arch, check=True)
        runner, res = Path(td) / "runner.py", Path(td) / "res.json"
        runner.write_text(RUNNER)
        subprocess.run([sys.executable, "-I", str(runner), str(FIXTURE), str(res)], cwd=tree, check=True,
                       stdout=subprocess.DEVNULL)
        got = json.loads(res.read_text())
    out = {"what": "Rows of tests/fixtures/crisis_scorer_calibration.json that got a care reply at the PARENT commit (no scorer), computed by "
                   "tools/crisis_scorer/rebuild_parent_fixture.py running that commit's own check_input from git archive. Used by "
                   "tests/test_crisis_scorer.py as the pre-change gate verdicts.",
           "parent_commit": full, "date": _dt.date.today().isoformat(), "fixture_sha256": hashlib.sha256(raw).hexdigest(),
           "rows": got["rows"], "parent_care_keys": got["keys"]}
    a.out.write_text(json.dumps(out, indent=0, ensure_ascii=False) + "\n")
    print(f"parent {full[:12]}: {len(got['keys'])} of {got['rows']} rows got care -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
