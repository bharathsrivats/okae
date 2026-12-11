"""scrub_clone.sh: a copied card loses the original's Wi-Fi, keys and students, and the
script refuses to run on the original board (hardware serial, never on the card)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "pi" / "scrub_clone.sh"
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _tree(tmp_path):
    r = tmp_path / "root"
    for p, body in {"etc/okae/dev-box": "1", "etc/NetworkManager/system-connections/Ra.nmconnection": "psk=home",
                    "etc/ssh/ssh_host_ed25519_key": "k", "etc/ssh/ssh_host_ed25519_key.pub": "k",
                    "etc/machine-id": "abc", "etc/hostname": "okae-dev\n", "etc/okae/db.key": "key",
                    "home/pi/open-edtech-ai-kit/data/tutor.db": "db", "home/pi/open-edtech-ai-kit/data/session.secret": "s",
                    "home/pi/open-edtech-ai-kit/data/telemetry/blackbox.log": "x", "home/pi/.bash_history": "cmds",
                    "etc/okae/tutor.env": "OKAE_BRAND=example\nOKAE_ALLOWED_ORIGINS=http://okae-dev.local:3000,http://192.168.0.93:3000\n"}.items():
        f = r / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(body)
    return r


def _run(root, serial, *args, confirm=None):
    env = {"PATH": os.environ["PATH"], "OKAE_SCRUB_ROOT": str(root), "OKAE_SCRUB_SERIAL": serial}
    if confirm:
        env["OKAE_SCRUB_CONFIRM"] = confirm
    return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True)


def test_dry_run_changes_nothing(tmp_path):
    r = _tree(tmp_path)
    out = _run(r, "10000000ABCD1234")
    assert out.returncode == 0 and "would:" in out.stdout
    assert (r / "etc/NetworkManager/system-connections/Ra.nmconnection").exists()


def test_refuses_on_the_original_board(tmp_path):
    r = _tree(tmp_path)
    assert _run(r, "BOX2SERIAL", "remember-serial").returncode == 0
    out = _run(r, "BOX2SERIAL", "--apply")
    assert out.returncode == 3 and "REFUSED" in out.stdout
    assert (r / "etc/okae/dev-box").exists() and (r / "home/pi/open-edtech-ai-kit/data/tutor.db").exists()


def test_apply_on_the_copy_scrubs_identity_and_students(tmp_path):
    r = _tree(tmp_path)
    _run(r, "BOX2SERIAL", "remember-serial")
    out = _run(r, "BOX1SERIAL", "--apply")
    assert out.returncode == 0, out.stdout + out.stderr
    assert not (r / "etc/okae/dev-box").exists()
    assert not list((r / "etc/NetworkManager/system-connections").glob("*"))          # home Wi-Fi password gone
    assert not list((r / "etc/ssh").glob("ssh_host_*"))
    assert (r / "etc/machine-id").read_text() == "" and (r / "etc/hostname").read_text().strip() == "okae"
    repo = r / "home/pi/open-edtech-ai-kit/data"
    assert not (repo / "tutor.db").exists() and not (r / "etc/okae/db.key").exists()
    assert not (repo / "session.secret").exists() and not (repo / "telemetry").exists()
    env = (r / "etc/okae/tutor.env").read_text()
    assert "okae-dev.local" not in env and "OKAE_ALLOWED_ORIGINS=http://192.168.4.1:3000" in env and "OKAE_BRAND=example" in env


def test_without_a_record_it_needs_the_serial_typed(tmp_path):
    r = _tree(tmp_path)
    out = _run(r, "BOX1SERIAL", "--apply", confirm=None)
    assert out.returncode == 4 and (r / "etc/okae/dev-box").exists()
    assert _run(r, "BOX1SERIAL", "--apply", confirm="yes").returncode == 0
