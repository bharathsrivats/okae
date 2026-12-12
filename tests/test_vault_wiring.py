"""The encrypted build is wired in behind one flag (on by default since 2026-12-11), and the unencrypted build does not change."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "deploy" / "pi"
V = PI / "vault"


def _t(p):
    return Path(p).read_text(encoding="utf-8")


def test_shell_scripts_parse():
    for f in (PI / "okae-firstboot.sh", PI / "build_image.sh", V / "install_vault.sh", V / "okae-vault-start-tutor"):
        r = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{f}: {r.stderr}"


def test_firstboot_vault_block_is_guarded_by_the_flag_and_runs_before_any_secret_is_written():
    t = _t(PI / "okae-firstboot.sh")
    start = t.index('# --- 0. encrypted build')
    guard = t.index('if [ -e "$VAULT_FLAG" ]; then', start)
    step1 = t.index("# --- 1. per-device DB encryption key")
    assert start < guard < step1, "the vault must be mounted before db.key and the database are created"
    block = t[guard:step1]
    assert "okae-vault provision" in block and "exactly one FAT32 USB stick" in block
    # nothing vault-related outside that block except the env passthrough to the seed step
    outside = t[:start] + t[step1:]
    assert "/usr/local/sbin/okae-vault" not in outside and "encrypt.flag" not in outside


def test_firstboot_seeds_into_the_volume_only_when_a_vault_path_is_set():
    t = _t(PI / "okae-firstboot.sh")
    assert '${OKAE_DB_PATH:+OKAE_DB_PATH="$OKAE_DB_PATH"}' in t


def test_build_image_encrypts_by_default_and_marks_the_flavor():
    t = _t(PI / "build_image.sh")
    assert "ENCRYPT=1;" in t and "--no-encrypt) SAW_NO_ENCRYPT=1; ENCRYPT=0" in t
    assert '${FLAVOR}-box3' in t
    assert t.count("install_vault.sh") == 1 and t.index("install_vault.sh") > t.index('if [ "$ENCRYPT" = "1" ]')


def test_installer_refuses_without_the_flag_and_without_root():
    r = subprocess.run(["bash", str(V / "install_vault.sh")], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "OKAE_ENCRYPT": "0"})
    assert r.returncode == 1 and ("run as root" in r.stdout or "OKAE_ENCRYPT=1" in r.stdout)
    t = _t(V / "install_vault.sh")
    assert 'OKAE_ENCRYPT:-0}" = "1"' in t and "refusing:" in t and "/var/okae/vault.img" in t


def test_tutor_cannot_start_without_the_volume_and_the_door_page_excludes_it():
    drop = _t(V / "dropins" / "edtech-tutor-10-vault.conf")
    assert re.search(r"^Requires=okae-vault-ready\.service", drop, re.M) and re.search(r"^After=.*okae-vault-ready\.service", drop, re.M)
    assert "EnvironmentFile=/etc/okae/vault.env" in drop
    door = _t(V / "systemd" / "okae-vault-door.service")
    assert re.search(r"^Conflicts=edtech-tutor\.service", door, re.M) and "User=okae-vault" in door
    ready = _t(V / "systemd" / "okae-vault-ready.service")
    assert "OnFailure=okae-vault-door.service" in ready and "ensure-ready" in ready
    assert not (V / "systemd" / "okae-vault-locked.service").exists() and not (V / "systemd" / "okae-vault-reveal.service").exists()


def test_sudo_rule_allows_exactly_two_commands_without_wildcards():
    rule = [ln for ln in _t(V / "sudoers-okae-vault").splitlines() if ln.startswith("okae-vault ")]
    assert len(rule) == 1 and "*" not in rule[0]
    cmds = [c.strip() for c in rule[0].split("NOPASSWD:")[1].split(",")]
    assert cmds == ["/usr/local/sbin/okae-vault helper-unlock", "/usr/local/sbin/okae-vault-start-tutor"]


def test_journal_is_volatile_and_disk_swap_is_switched_off_by_the_installer():
    assert "Storage=volatile" in _t(V / "journald-volatile.conf") and "ForwardToSyslog=no" in _t(V / "journald-volatile.conf")
    assert "mask rsyslog.service" in _t(V / "install_vault.sh"), "an on-disk syslog would copy journal lines to the card"
    inst = _t(V / "install_vault.sh")
    assert "dphys-swapfile" in inst and "swapoff -a" in inst and "zram" in inst


def test_scrub_removes_every_vault_artifact_so_a_master_never_ships_a_volume():
    lib = _t(PI / "scrub_lib.sh")
    for p in ("etc/okae/vault.json", "etc/okae/vault.env", "var/okae/vault.img", "var/lib/okae-vault/attempts.json"):
        assert p in lib
    assert "encrypt.flag" not in lib, "the flag must survive: it is what makes the clone provision"


def test_the_door_closes_an_open_volume_before_it_serves_instead_of_skipping(tmp_path, monkeypatch):
    """D-1 slice 2 (supersedes the locked unit's mount condition, which turned "wrong page over an open volume" into
    "no page"): the door has no condition, and its root step closes a mounted volume before choosing a page."""
    import os

    from okae_vault import commands as C
    from okae_vault import ops
    from tests.test_vault_power_cut import P1, STICK, _cfg
    from tests.vault_fakes import FakeSystem
    door = _t(V / "systemd" / "okae-vault-door.service")
    assert not re.search(r"^(Condition|Assert)", door, re.M)
    assert re.search(r"^ExecStartPre=\+/usr/local/sbin/okae-vault door-prepare$", door, re.M)
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    run = C.Runner(exec_fn=fs)
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) in fs.mounts)
    ops.provision(cfg, run, STICK)
    ops.set_passphrase(cfg, run, None, P1)
    ops.mark_recovery_shown(cfg)
    assert fs.open_name and cfg.mountpoint in fs.mounts
    fs.sticks.pop(STICK)
    d = ops.door_prepare(cfg, run)
    assert d["mode"] == "locked" and fs.open_name is None and cfg.mountpoint not in fs.mounts
    for root, dirs, _f in os.walk(tmp_path):
        for x in dirs:
            os.chmod(os.path.join(root, x), 0o700)
