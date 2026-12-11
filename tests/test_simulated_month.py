"""Thirty simulated days, six students, through the real code paths (scripts/simulate_month.py).

Run as subprocesses on a scratch database, several seeds, so the learning-profile loop is judged
on more than one random month: every check must pass in every seed, the version history must
stay append-only, no message text or other student's name may appear in a profile, and a backup
round trip must restore every version byte for byte."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "simulate_month.py"


@pytest.mark.parametrize("seed", [20261107, 3, 9])
def test_a_simulated_month_holds_its_invariants(seed, tmp_path):
    # a clean environment: the script must make its OWN scratch database, not use the test suite's
    env = {k: v for k, v in os.environ.items() if not k.startswith("OKAE_")}
    out = subprocess.run([sys.executable, str(SCRIPT), "--seed", str(seed), "--report", str(tmp_path / "m.md")],
                         capture_output=True, text=True, timeout=300, env=env)
    text = out.stdout
    res = json.loads(text[text.rindex("{\n \"checks\""):])
    assert res["failed"] == [] and res["violations"] == [], res
    assert res["backup"]["ok"] and res["backup"]["identical"], res["backup"]
    assert out.returncode == 0
