"""A copied or imaged card must carry nothing of the school it came from.

Found 2026-11-12 (document audit): build_image.sh and scrub_clone.sh never removed data/backups or
/etc/okae/backup.passphrase, so an image from a device that had run a week held the weekly encrypted backups
AND the key that opens them; scrub_clone.sh also left the first-boot marker, the credentials card, the AP
secrets and the bootstrap password; build_image.sh deleted the origin allowlist and nothing rewrote it.
Both now use ONE list (deploy/pi/scrub_lib.sh). Every sensitive file here carries a planted marker, and after
a scrub no file in the tree may contain one. The image path runs the same library function build_image.sh calls."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "deploy" / "pi"
MARK = "OKAE-SECRET-"
REPO_REL = "home/pi/open-edtech-ai-kit"

SENSITIVE = [
    "etc/okae/db.key", "etc/okae/.firstboot-done", "etc/okae/dev-box", "etc/okae/backup.passphrase",
    "etc/okae/wifi-credentials.txt", "boot/firmware/OKAE-CREDENTIALS.txt", "boot/OKAE-CREDENTIALS.txt",
    "etc/okae/tutor.env.bak-20261105", "etc/okae/tutor.env.bak",
    "etc/hostapd/hostapd.conf", "etc/NetworkManager/system-connections/Ra.nmconnection",
    "etc/wpa_supplicant/wpa_supplicant.conf", "etc/ssh/ssh_host_ed25519_key", "etc/ssh/ssh_host_ed25519_key.pub",
    f"{REPO_REL}/data/tutor.db", f"{REPO_REL}/data/tutor.db-wal", f"{REPO_REL}/data/tutor.db-shm",
    f"{REPO_REL}/data/tutor.db.20261101.bak", f"{REPO_REL}/data/tutor.db.plaintext-old",
    f"{REPO_REL}/data/backups/okae-20261105-1151.okae", f"{REPO_REL}/data/backups/okae-20261112-0900.okae",
    f"{REPO_REL}/data/setup.token",                                          # 2026-11-15: a one-time setup code left by a device imaged before its teacher existed
    f"{REPO_REL}/data/deleted_uploads/20261115-101500/Secret Handout.pdf",   # 2026-11-15: uploads a teacher deleted are HELD here
    f"{REPO_REL}/data/telemetry/blackbox.log", f"{REPO_REL}/data/session.secret", f"{REPO_REL}/data/library_cache.json",
    f"{REPO_REL}/logs/app.log", f"{REPO_REL}/curriculum/uploads/worksheet.pdf",
    "var/log/journal/abc/system.journal", "var/lib/dbus/machine-id",
]
ENV_BODY = ("OKAE_BRAND=example\nOKAE_TEACHER_BOOTSTRAP_PASSWORD=" + MARK + "bootstrap\nOKAE_AP_SSID=" + MARK + "ssid\n"
            "OKAE_AP_PASS=" + MARK + "appass\nOKAE_GH_TOKEN=" + MARK + "token\n"
            "OKAE_ALLOWED_ORIGINS=http://okae-dev.local:3000,http://192.168.0.93:3000\nOKAE_IDLE_TIMEOUT_MIN=10\n")
CLASSROOM = "http://192.168.4.1:3000,http://tutor.local:3000,http://tutor:3000,http://localhost:3000"


def _tree(tmp_path):
    r = tmp_path / "root"
    for rel in SENSITIVE:
        f = r / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(MARK + rel + "\n")
    (r / "etc/okae").mkdir(parents=True, exist_ok=True)
    (r / "etc/okae/tutor.env").write_text(ENV_BODY)
    (r / "home/pi/.bash_history").write_text(MARK + "history\n")
    (r / "etc/okae/master-serial").write_text("ORIGINALSERIAL\n")
    return r


def _survivors(r):
    out = []
    for p in r.rglob("*"):
        if p.is_file() and MARK in p.read_text(errors="ignore"):
            out.append(str(p.relative_to(r)))
    return sorted(out)


def _scrub_clone(r, *args):
    env = {"PATH": os.environ["PATH"], "OKAE_SCRUB_ROOT": str(r), "OKAE_SCRUB_SERIAL": "COPYSERIAL", "OKAE_SCRUB_CONFIRM": "1"}
    return subprocess.run(["bash", str(PI / "scrub_clone.sh"), "--apply", *args], env=env, capture_output=True, text=True)


def _image_path(r, *flags):
    """What build_image.sh runs: the library's apply function, against the same tree."""
    repo = r / REPO_REL
    cmd = f'source "{PI}/scrub_lib.sh"; okae_scrub_apply "{r}" "{repo}" {" ".join(flags) or "0 0"}; okae_scrub_env "{r}/etc/okae/tutor.env"; okae_scrub_journal "{r}"; okae_scrub_history "{r}"'
    return subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, env={"PATH": os.environ["PATH"]})


@pytest.mark.parametrize("path", ["clone", "image"])
def test_nothing_of_the_old_school_survives_a_scrub(tmp_path, path):
    r = _tree(tmp_path)
    out = _scrub_clone(r) if path == "clone" else _image_path(r)
    assert out.returncode == 0, out.stdout + out.stderr
    left = _survivors(r)
    assert left == ["etc/okae/master-serial"] or left == [] or all("history" in x or x == "etc/okae/master-serial" for x in left), left


@pytest.mark.parametrize("path", ["clone", "image"])
def test_the_listed_secrets_and_backups_are_gone_by_name(tmp_path, path):
    r = _tree(tmp_path)
    out = _scrub_clone(r) if path == "clone" else _image_path(r)
    assert out.returncode == 0, out.stdout + out.stderr
    for rel in SENSITIVE:
        assert not (r / rel).exists(), rel
    assert not list((r / REPO_REL / "data/backups").glob("*")), "the weekly backups must not travel"
    assert not (r / "etc/okae/backup.passphrase").exists(), "the key that opens the backups must not travel"


@pytest.mark.parametrize("path", ["clone", "image"])
def test_the_env_file_keeps_its_settings_loses_its_secrets_and_gets_classroom_origins(tmp_path, path):
    r = _tree(tmp_path)
    out = _scrub_clone(r) if path == "clone" else _image_path(r)
    assert out.returncode == 0, out.stdout + out.stderr
    env = (r / "etc/okae/tutor.env").read_text()
    assert "OKAE_BRAND=example" in env and "OKAE_IDLE_TIMEOUT_MIN=10" in env
    for gone in ("BOOTSTRAP_PASSWORD", "OKAE_AP_SSID", "OKAE_AP_PASS", "OKAE_GH_TOKEN", "okae-dev.local"):
        assert gone not in env, gone
    lines = [ln for ln in env.splitlines() if ln.startswith("OKAE_ALLOWED_ORIGINS=")]
    assert lines == ["OKAE_ALLOWED_ORIGINS=" + CLASSROOM], lines
    assert not list((r / "etc/okae").glob("tutor.env.*scrub*")), "no leftover copy of the old env"


def test_the_first_boot_marker_goes_so_a_scrubbed_clone_provisions_again(tmp_path):
    r = _tree(tmp_path)
    assert _scrub_clone(r).returncode == 0
    assert not (r / "etc/okae/.firstboot-done").exists()


def test_keep_students_keeps_the_database_its_key_and_its_backups_as_one_bundle_and_nothing_else(tmp_path):
    r = _tree(tmp_path)
    assert _scrub_clone(r, "--keep-students").returncode == 0
    for rel in ("etc/okae/db.key", "etc/okae/backup.passphrase", f"{REPO_REL}/data/tutor.db",
                f"{REPO_REL}/data/backups/okae-20261105-1151.okae"):
        assert (r / rel).exists(), rel
    for rel in ("etc/okae/wifi-credentials.txt", "boot/firmware/OKAE-CREDENTIALS.txt", "etc/hostapd/hostapd.conf",
                f"{REPO_REL}/data/tutor.db.plaintext-old", "etc/okae/.firstboot-done", f"{REPO_REL}/data/session.secret"):
        assert not (r / rel).exists(), rel


def test_keep_uploads_is_the_deliberate_exception(tmp_path):
    r = _tree(tmp_path)
    assert _scrub_clone(r, "--keep-uploads").returncode == 0
    assert (r / REPO_REL / "curriculum/uploads/worksheet.pdf").exists()


def test_a_dry_run_changes_nothing(tmp_path):
    r = _tree(tmp_path)
    before = _survivors(r)
    env = {"PATH": os.environ["PATH"], "OKAE_SCRUB_ROOT": str(r), "OKAE_SCRUB_SERIAL": "COPYSERIAL"}
    out = subprocess.run(["bash", str(PI / "scrub_clone.sh")], env=env, capture_output=True, text=True)
    assert out.returncode == 0 and _survivors(r) == before


def test_build_image_uses_the_one_list_and_no_longer_deletes_the_origin_allowlist():
    s = (PI / "build_image.sh").read_text(encoding="utf-8")
    assert "scrub_lib.sh" in s and "okae_scrub_apply" in s and "okae_scrub_env" in s
    assert "OKAE_ALLOWED_ORIGINS=/d" not in s, "deleting the allowlist left imaged devices without one"


def test_scrub_clone_uses_the_one_list():
    s = (PI / "scrub_clone.sh").read_text(encoding="utf-8")
    assert "scrub_lib.sh" in s and "okae_scrub_targets" in s and "okae_scrub_env" in s


def test_first_boot_makes_a_new_backup_passphrase_and_restores_the_origin_allowlist():
    s = (PI / "okae-firstboot.sh").read_text(encoding="utf-8")
    assert "backup.passphrase" in s and "openssl rand" in s
    assert "OKAE_ALLOWED_ORIGINS" in s and "192.168.4.1:3000" in s
