"""Runs the console's alert watch logic under Node (tests/js/alert_watch.test.js)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_alert_watch_behaviour_under_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed; CI runs this")
    r = subprocess.run([node, str(ROOT / "tests" / "js" / "alert_watch.test.js")], capture_output=True, text=True,
                       timeout=60, cwd=ROOT)
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-1500:]
    assert "all checks passed" in r.stdout
