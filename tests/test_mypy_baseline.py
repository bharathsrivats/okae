"""Type-check ratchet: mypy may report nothing new on the core services, and the baseline may only shrink.

The code base pre-dates type checking, so 46 findings (2026-11-11) are recorded in tests/mypy_baseline.txt,
one per line as `file: message [code]` with line numbers removed so an edit above a finding does not
churn the file. A new finding fails this test; fixing one lets the baseline shrink (regenerate it with
`python tests/test_mypy_baseline.py --update`). Runs where mypy is installed (CI installs a pinned version)."""
import collections
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BASELINE = Path(__file__).with_name("mypy_baseline.txt")
BASELINE_MAX = 46   # may be lowered, never raised
_LINE = re.compile(r"^(?P<file>[^:]+):\d+: error: (?P<msg>.*)$")


def _run_mypy():
    exe = shutil.which("mypy")
    cmd = [exe] if exe else [sys.executable, "-m", "mypy"]
    r = subprocess.run(cmd + ["--ignore-missing-imports", "--no-error-summary", "--no-pretty", "app/services/", "app/models/"],
                       cwd=ROOT, capture_output=True, text=True)
    # `python -m mypy` without mypy installed exits 1, the same code mypy uses for "findings". Read as a
    # run with no findings, that made this test pass on a machine that never type-checked anything
    # (2026-11-12: a new finding reached CI that way). Missing mypy is a skip, never a pass.
    if r.returncode not in (0, 1) or "No module named" in (r.stderr or ""):
        pytest.skip("mypy not available: " + (r.stderr or r.stdout)[-200:])
    found = []
    for ln in r.stdout.splitlines():
        m = _LINE.match(ln.strip())
        if m:
            found.append(f"{m['file']}: {m['msg']}")
    return found


def _read_baseline():
    assert BASELINE.is_file(), "tests/mypy_baseline.txt is missing"
    return [ln for ln in BASELINE.read_text(encoding="utf-8").splitlines() if ln.strip()]


def test_mypy_reports_nothing_new_on_core_services():
    base = collections.Counter(_read_baseline())
    now = collections.Counter(_run_mypy())
    new = now - base
    assert not new, "new type errors (fix them, do not add to the baseline):\n" + "\n".join(sorted(new))


def test_the_baseline_only_shrinks():
    assert len(_read_baseline()) <= BASELINE_MAX


if __name__ == "__main__" and "--update" in sys.argv:
    lines = sorted(_run_mypy())
    BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} lines to {BASELINE}")


def test_a_missing_mypy_is_a_skip_not_a_pass(monkeypatch):
    class _R:
        returncode, stdout, stderr = 1, "", "/usr/bin/python3: No module named mypy\n"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _R())
    with pytest.raises(pytest.skip.Exception):
        _run_mypy()
