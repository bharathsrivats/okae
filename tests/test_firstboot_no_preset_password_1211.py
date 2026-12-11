"""A card with no preset teacher password (the public image) must not die in first boot.

okae-firstboot.sh runs under `set -euo pipefail`. Every env-file read written as
VAR="$(grep '^OKAE_...=' "$ENVF" ... | head -1 | cut ...)" fails the whole script when the key is absent
unless the pipeline ends in `|| true`. The rehearsal of the C1 image found this on 11 Dec 2026.
"""
import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "pi" / "okae-firstboot.sh"
READ = re.compile(r"""^\s*([A-Za-z_]+)="\$\(grep '\^OKAE_[A-Z_]+=' "\$ENVF".*\)"\s*$""")


def _reads():
    return [ln for ln in SCRIPT.read_text().splitlines() if READ.match(ln)]


def test_there_are_env_reads_to_check():
    assert len(_reads()) >= 2


def test_every_env_file_read_survives_a_missing_key(tmp_path):
    envf = tmp_path / "okae.env"
    envf.write_text("OKAE_SOMETHING_ELSE=1\n")
    for line in _reads():
        prog = f'set -euo pipefail\nENVF="{envf}"\n{line.strip()}\necho reached\n'
        r = subprocess.run(["bash", "-c", prog], capture_output=True, text=True)
        assert r.returncode == 0 and "reached" in r.stdout, f"dies on a missing key: {line.strip()}"
