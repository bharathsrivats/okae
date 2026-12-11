"""The hotspot follows the country it is in (base file says US). Runs the real setup.sh block."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = (ROOT / "deploy" / "pi" / "setup.sh").read_text()
BLOCK = re.search(r"# >>> wifi-country.*?# <<< wifi-country", SETUP, re.S).group(0)


def _run(tmp_path, **env):
    conf = tmp_path / "hostapd.conf"
    shutil.copy(ROOT / "deploy" / "pi" / "network" / "hostapd.conf", conf)
    e = {"PATH": os.environ["PATH"], "HOSTAPD_CONF": str(conf), **env}
    subprocess.run(["bash", "-c", BLOCK], env=e, check=True, capture_output=True)
    return re.search(r"^country_code=(.*)$", conf.read_text(), re.M).group(1)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_country_follows_region_or_override(tmp_path):
    assert _run(tmp_path) == "US"
    assert _run(tmp_path, OKAE_REGION="Guatemala") == "GT"
    assert _run(tmp_path, OKAE_REGION="guatemala", OKAE_WIFI_COUNTRY="mx") == "MX"
    assert _run(tmp_path, OKAE_WIFI_COUNTRY="not-a-code") == "US"
