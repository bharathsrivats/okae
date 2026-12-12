"""Runs the chat page's math rendering under Node (tests/js/chat_math.test.js)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_chat_math_delimiters_under_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed; CI runs this")
    r = subprocess.run([node, str(ROOT / "tests" / "js" / "chat_math.test.js")], capture_output=True, text=True,
                       timeout=60, cwd=ROOT)
    assert r.returncode == 0, r.stdout[-800:] + r.stderr[-1500:]
    assert "all checks passed" in r.stdout
