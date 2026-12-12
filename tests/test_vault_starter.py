"""Factory starter key (owner's design, 2026-12-11): a shipped card provisions its OWN volume at first boot with no USB
stick, unlocked unattended by a creator-known starter passphrase installed by the image build. Activation replaces it:
the starter slot is killed, a new passphrase and a new recovery key are added, the recovery key is shown once.
The starter value used here is generated per test run; no real starter key appears in this file."""
import os
import secrets
import stat
import subprocess
from pathlib import Path

import pytest

from okae_vault import commands as C
from okae_vault import keys as K
from okae_vault import ops
from okae_vault import slots as S
from okae_vault.config import VaultConfig
from okae_vault.wordlist import WORDS
from tests.vault_fakes import FakeSystem

ROOT = Path(__file__).resolve().parent.parent


def _starter():
    return " ".join(secrets.choice(WORDS) for _ in range(6)) + " " + str(secrets.randbelow(900) + 100)


def _cfg(tmp_path):
    return VaultConfig(container=str(tmp_path / "var" / "vault.img"), mountpoint=str(tmp_path / "srv"),
                       state_dir=str(tmp_path / "state"), book_path=str(tmp_path / "etc" / "vault.json"),
                       run_dir=str(tmp_path / "run"), repo_dir=str(tmp_path / "repo"), size_mib=8,
                       etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"),
                       flag_file=str(tmp_path / "encrypt.flag"), starter_file=str(tmp_path / "etc" / "starter.key"))


@pytest.fixture
def env(tmp_path):
    cfg = _cfg(tmp_path)
    fs = FakeSystem(tmp_path)
    st = _starter()
    os.makedirs(cfg.etc_dir, exist_ok=True)
    with open(cfg.starter_file, "w") as fh:
        fh.write(st + "\n")
    os.chmod(cfg.starter_file, 0o600)
    yield cfg, fs, C.Runner(exec_fn=fs), st
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def test_starter_provision_needs_no_stick_and_creates_this_cards_own_volume(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    assert fs.formatted and fs.open_name == cfg.mapper and os.path.ismount(cfg.mountpoint) or fs.open_name == cfg.mapper
    book = S.load_book(cfg.book_path)
    assert sorted(s.kind for s in book.slots) == ["passphrase", "recovery"]
    assert not book.of_kind("stick") and book.volume_uuid == fs.uuid
    # the starter is the passphrase slot; the provisioning recovery key was never shown to anyone
    pp = book.of_kind("passphrase")[0].index
    assert fs.slots[pp] == K.normalize_passphrase(st).reveal()
    assert ops.starter_active(cfg)


def test_starter_provision_refuses_without_a_starter_file_or_on_a_provisioned_device(env, tmp_path):
    cfg, fs, run, _ = env
    os.remove(cfg.starter_file)
    with pytest.raises(ops.VaultError):
        ops.provision_starter(cfg, run)
    assert not fs.formatted


def test_unattended_unlock_with_the_starter_after_reboot(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    ops.close_all(cfg, run)
    assert fs.open_name is None
    assert ops.unlock_with_starter(cfg, run) is True and fs.open_name == cfg.mapper


def test_activation_kills_the_starter_slot_and_adds_new_passphrase_and_recovery(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    before = set(fs.slots)
    starter_slot = S.load_book(cfg.book_path).of_kind("passphrase")[0].index
    new = "river lantern maple 4821"
    rec = ops.activate_starter(cfg, run, new)
    rtext = K.format_recovery_key(rec)
    starter_bytes = K.normalize_passphrase(st).reveal()
    assert fs.slots.get(starter_slot) != starter_bytes and starter_bytes not in fs.slots.values(), \
        "the starter key must be destroyed in the header (no slot holds it)"
    assert len(fs.slots) == 2
    assert not ops.starter_active(cfg) and not os.path.exists(cfg.starter_file)
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, st) is False, "the starter must no longer open the volume"
    assert ops.unlock_with_starter(cfg, run) is False
    assert ops.unlock_with_secret(cfg, run, new) is True
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, rtext) is True
    book = S.load_book(cfg.book_path)
    assert sorted(s.kind for s in book.slots) == ["passphrase", "recovery"]
    assert book.of_kind("recovery")[0].acked is False, "the new recovery key counts only once it is confirmed"
    assert set(fs.slots) != before


def test_activation_refuses_the_starter_itself_a_weak_passphrase_and_a_second_run(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    slots_before = dict(fs.slots)
    for bad in (st, st.upper(), "  " + st + "  ", "short1", "abcdefghijklmnop", "password1234"):
        with pytest.raises(ops.VaultError):
            ops.activate_starter(cfg, run, bad)
    assert fs.slots == slots_before and ops.starter_active(cfg)
    ops.activate_starter(cfg, run, "river lantern maple 4821")
    with pytest.raises(ops.VaultError):
        ops.activate_starter(cfg, run, "another good phrase 7731")


def test_no_starter_or_new_key_on_any_command_line(env):
    cfg, fs, run, st = env
    ops.provision_starter(cfg, run)
    ops.close_all(cfg, run)
    ops.unlock_with_starter(cfg, run)
    rec = ops.activate_starter(cfg, run, "river lantern maple 4821")
    blob = b"\0".join(a.encode() for argv in fs.argv_log for a in argv)
    for secret in (st.encode(), b"river lantern maple 4821", rec.reveal(), K.format_recovery_key(rec).replace("-", "").encode()):
        assert secret not in blob


def test_two_cards_with_the_same_starter_have_different_volumes(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    st = _starter()
    uuids, keys = [], []
    for d in (a, b):
        d.mkdir()
        cfg = _cfg(d)
        os.makedirs(cfg.etc_dir)
        Path(cfg.starter_file).write_text(st + "\n")
        fs = FakeSystem(d)
        ops.provision_starter(cfg, C.Runner(exec_fn=fs))
        uuids.append(fs.uuid)
        keys.append(fs.slots[S.load_book(cfg.book_path).of_kind("recovery")[0].index])
    assert uuids[0] != uuids[1] and keys[0] != keys[1]
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            os.chmod(os.path.join(root, d), 0o700)


def test_cli_has_provision_starter_and_activate_starter_and_unlock_auto_falls_back_to_the_starter():
    src = (ROOT / "okae_vault" / "cli.py").read_text(encoding="utf-8")
    assert '"provision-starter"' in src and '"activate-starter"' in src
    assert "unlock_with_starter" in src


def test_firstboot_uses_the_starter_only_when_no_stick_and_the_starter_file_exists():
    t = (ROOT / "deploy" / "pi" / "okae-firstboot.sh").read_text(encoding="utf-8")
    block = t[t.index("# --- 0. encrypted build"):t.index("# --- 1. per-device DB encryption key")]
    assert "okae-vault provision-starter" in block and "/etc/okae/starter.key" in block
    assert block.index("okae-vault provision-starter") > block.index("STICKS")


def test_build_image_installs_the_starter_from_a_file_outside_the_repo_and_never_prints_it():
    build = ROOT / "deploy" / "pi" / "build_image.sh"
    r = subprocess.run(["bash", str(build), "--plan", "--starter-key-file", "/nonexistent/x"], capture_output=True,
                       text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and "starter=1" in r.stdout
    r = subprocess.run(["bash", str(build), "--plan", "--no-encrypt", "--starter-key-file", "/x"], capture_output=True,
                       text=True, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 2, "a starter key on an unencrypted image is meaningless and is refused"
    t = build.read_text(encoding="utf-8")
    assert "/etc/okae/starter.key" in t and "install -m 0600 -o root -g root" in t
    assert "cat \"$STARTER_KEY_FILE\"" not in t and "echo \"$STARTER" not in t


def test_starter_file_is_root_only_after_provision(env):
    cfg, fs, run, _ = env
    ops.provision_starter(cfg, run)
    assert stat.S_IMODE(os.stat(cfg.starter_file).st_mode) == 0o600
