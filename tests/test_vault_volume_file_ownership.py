"""Secret files inside the volume belong to the tutor's user (image rehearsal, 2026-12-11).

Found on a throwaway card: mount_and_bind created secrets/session.secret as root:root 0600 and only the folders were
handed to the tutor, so the app (user okae) hit PermissionError reading its own session secret through the bind mount.
Unit tests run unprivileged, so the ownership change is asserted as the call list: every chown is recorded by inode,
never executed. Both provisioning paths (school stick, factory starter) and the later unlock path share mount_and_bind,
and each is driven here through its real entry point."""
import dataclasses
import os
import secrets
import shutil
import stat

import pytest

from okae_vault import commands as C
from okae_vault import keys as K
from okae_vault import ops
from okae_vault.config import VaultConfig
from okae_vault.ops import VaultError
from okae_vault.wordlist import WORDS
from tests.vault_fakes import FakeSystem

STICK = "/dev/sda1"
UID, GID = 4242, 4243          # the fake tutor user; never the test runner's own ids


def _cfg(tmp_path, owner):
    return VaultConfig(container=str(tmp_path / "var" / "vault.img"), mountpoint=str(tmp_path / "srv"),
                       state_dir=str(tmp_path / "state"), book_path=str(tmp_path / "etc" / "vault.json"),
                       run_dir=str(tmp_path / "run"), repo_dir=str(tmp_path / "repo"), size_mib=8,
                       etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"),
                       flag_file=str(tmp_path / "encrypt.flag"), starter_file=str(tmp_path / "etc" / "starter.key"),
                       owner=owner)


@pytest.fixture
def chowns(monkeypatch):
    """Record every ownership change: file chowns by inode, folder chowns by path. Nothing is executed."""
    rec = {"files": [], "dirs": []}

    def fake_fchown(fd, uid, gid):
        rec["files"].append((os.fstat(fd).st_ino, uid, gid))

    monkeypatch.setattr(os, "fchown", fake_fchown)
    monkeypatch.setattr(shutil, "chown", lambda p, user=None, group=None: rec["dirs"].append((str(p), user, group)))
    monkeypatch.setattr(ops, "_owner_ids", lambda owner: (UID, GID))
    return rec


@pytest.fixture
def box(tmp_path):
    fs = FakeSystem(tmp_path)
    fs.sticks[STICK] = {}
    yield tmp_path, fs, C.Runner(exec_fn=fs)
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def _secrets(cfg):
    return [os.path.join(cfg.mountpoint, "secrets", f) for f in ops.VOLUME_FILES]


def _owned_inodes(rec):
    return {ino for ino, uid, gid in rec["files"] if (uid, gid) == (UID, GID)}


def _assert_all_owned(cfg, rec):
    owned = _owned_inodes(rec)
    for p in _secrets(cfg):
        st = os.lstat(p)
        assert stat.S_ISREG(st.st_mode), p
        assert st.st_mode & 0o777 == 0o600, f"{p} must stay 0600, is {oct(st.st_mode & 0o777)}"
        assert st.st_ino in owned, f"{os.path.basename(p)} was never handed to the tutor's user"


def test_stick_provisioning_hands_every_secret_file_to_the_tutor(box, chowns):
    tmp, fs, run = box
    cfg = _cfg(tmp, "okae")
    ops.provision(cfg, run, STICK)
    _assert_all_owned(cfg, chowns)


def test_starter_provisioning_hands_every_secret_file_to_the_tutor(box, chowns):
    tmp, fs, run = box
    cfg = _cfg(tmp, "okae")
    os.makedirs(cfg.etc_dir, exist_ok=True)
    with open(cfg.starter_file, "w") as fh:
        fh.write(" ".join(secrets.choice(WORDS) for _ in range(6)) + " " + str(secrets.randbelow(900) + 100) + "\n")
    os.chmod(cfg.starter_file, 0o600)
    ops.provision_starter(cfg, run)
    _assert_all_owned(cfg, chowns)


def test_a_card_already_mounted_with_root_owned_files_is_repaired_at_the_next_unlock(box, chowns):
    """Provisioned by the old code (files left as they were born, no owner handed over), then rebooted and unlocked by
    the stick: the next mount must hand the existing files over, keep their contents, and tighten a loose mode."""
    tmp, fs, run = box
    old = _cfg(tmp, "")
    ops.provision(old, run, STICK)
    assert chowns["files"] == [], "no owner configured: nothing may be chowned"
    sess = os.path.join(old.mountpoint, "secrets", "session.secret")
    with open(sess, "wb") as fh:
        fh.write(b"k" * 32)
    os.chmod(sess, 0o644)
    ops.close_all(old, run)
    cfg = dataclasses.replace(old, owner="okae")
    assert ops.unlock_with_sticks(cfg, run) is not None
    ops.mount_and_bind(cfg, run)        # exactly what `okae-vault unlock-auto` does after a stick opens the volume
    _assert_all_owned(cfg, chowns)
    with open(sess, "rb") as fh:
        assert fh.read() == b"k" * 32, "repair must not touch the contents"


def test_no_chown_at_all_when_no_owner_is_set(box, chowns):
    tmp, fs, run = box
    cfg = _cfg(tmp, "")
    ops.provision(cfg, run, STICK)
    assert chowns["files"] == [] and chowns["dirs"] == []
    for p in _secrets(cfg):
        assert os.lstat(p).st_mode & 0o777 == 0o600


def test_repair_is_idempotent_and_skips_files_already_owned(box, monkeypatch):
    tmp, fs, run = box
    calls = []
    monkeypatch.setattr(os, "fchown", lambda fd, u, g: calls.append((u, g)))
    monkeypatch.setattr(shutil, "chown", lambda *a, **k: None)
    me = os.stat(str(tmp))
    monkeypatch.setattr(ops, "_owner_ids", lambda owner: (me.st_uid, me.st_gid))
    cfg = _cfg(tmp, "okae")
    ops.provision(cfg, run, STICK)
    assert calls == [], "files already owned by the tutor's ids are not chowned again"


def test_a_symlink_planted_in_the_secrets_folder_is_refused_and_its_target_never_chowned(box, chowns):
    """The secrets folder belongs to the tutor's user; a link there must not steer root's chown onto a system file."""
    tmp, fs, run = box
    cfg = _cfg(tmp, "okae")
    ops.provision(cfg, run, STICK)
    ops.close_all(cfg, run)
    victim = tmp / "victim"
    victim.write_text("system file")
    os.chmod(victim, 0o644)
    sess = os.path.join(cfg.mountpoint, "secrets", "session.secret")
    os.remove(sess)
    os.symlink(str(victim), sess)
    chowns["files"].clear()
    with pytest.raises(VaultError):
        ops.mount_and_bind(cfg, run)
    assert os.stat(victim).st_ino not in {ino for ino, _u, _g in chowns["files"]}, "the planted file was chowned"
    assert os.stat(victim).st_mode & 0o777 == 0o644, "the link target's mode must not be changed"
    assert victim.read_text() == "system file"


def test_a_hard_link_planted_in_the_secrets_folder_is_refused(box, chowns):
    tmp, fs, run = box
    cfg = _cfg(tmp, "okae")
    ops.provision(cfg, run, STICK)
    ops.close_all(cfg, run)
    victim = tmp / "victim"
    victim.write_text("system file")
    os.chmod(victim, 0o644)
    key = os.path.join(cfg.mountpoint, "secrets", "db.key")
    os.remove(key)
    os.link(str(victim), key)
    chowns["files"].clear()
    with pytest.raises(VaultError):
        ops.mount_and_bind(cfg, run)
    assert os.stat(victim).st_ino not in {ino for ino, _u, _g in chowns["files"]}, "the planted file was chowned"
    assert os.stat(victim).st_mode & 0o777 == 0o644, "the linked file's mode must not be changed"
