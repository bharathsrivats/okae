"""Migration into the volume: verified copy first, originals set aside, undo restores them byte for byte."""
import os

import pytest

from okae_vault import commands as C
from okae_vault import migrate as M
from okae_vault import ops
from okae_vault.config import VaultConfig
from tests.vault_fakes import FakeSystem


@pytest.fixture
def env(tmp_path):
    cfg = VaultConfig(container=str(tmp_path / "v.img"), mountpoint=str(tmp_path / "vol"), state_dir=str(tmp_path / "state"),
                      book_path=str(tmp_path / "etc" / "vault.json"), run_dir=str(tmp_path / "run"),
                      repo_dir=str(tmp_path / "repo"), etc_dir=str(tmp_path / "etc"), env_file=str(tmp_path / "etc" / "vault.env"))
    fs = FakeSystem(tmp_path)
    run = C.Runner(exec_fn=fs)
    run.assume_mounted = True       # the fake does not make a real mount point
    for d in ("data", "data/backups", "data/telemetry", "data/chroma", "logs", "curriculum/uploads"):
        os.makedirs(os.path.join(cfg.repo_dir, d))
    open(os.path.join(cfg.repo_dir, "data", "tutor.db"), "wb").write(b"SQLCIPHER" * 1000)
    open(os.path.join(cfg.repo_dir, "data", "tutor.db-wal"), "wb").write(b"WAL" * 100)
    open(os.path.join(cfg.repo_dir, "data", "chroma", "index.bin"), "wb").write(b"public curriculum")
    open(os.path.join(cfg.repo_dir, "data", "backups", "old.okae"), "wb").write(b"backup")
    open(os.path.join(cfg.repo_dir, "data", "session.secret"), "wb").write(b"s" * 32)
    open(os.path.join(cfg.repo_dir, "logs", "app.log"), "w").write("a line\n")
    open(os.path.join(cfg.repo_dir, "curriculum", "uploads", "worksheet.pdf"), "wb").write(b"%PDF" * 50)
    os.makedirs(cfg.etc_dir, exist_ok=True)
    open(os.path.join(cfg.etc_dir, "db.key"), "w").write("x'abc'")
    open(os.path.join(cfg.etc_dir, "backup.passphrase"), "w").write("pass phrase words")
    os.makedirs(cfg.mountpoint)
    yield cfg, fs, run
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)   # sealed mount points are mode 000; let pytest clean up
            except OSError:
                pass


def test_migrate_copies_verifies_sets_aside_and_binds(env):
    cfg, fs, run = env
    db_before = open(os.path.join(cfg.repo_dir, "data", "tutor.db"), "rb").read()
    rec = M.migrate(cfg, run)
    assert {h["name"] for h in rec["holds"]} >= {"db/tutor.db", "db/tutor.db-wal", "backups", "logs", "uploads", "secrets/session.secret", "secrets/db.key"}
    assert open(os.path.join(cfg.mountpoint, "db", "tutor.db"), "rb").read() == db_before
    assert os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db.pre-vault"))
    assert not os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db"))
    assert fs.mounts[os.path.join(cfg.repo_dir, "data", "backups")] == os.path.join(cfg.mountpoint, "backups")
    assert open(cfg.env_file).read() == f"OKAE_DB_PATH={cfg.mountpoint}/db/tutor.db\n"
    # the public curriculum index is NOT moved, copied or bound
    assert open(os.path.join(cfg.repo_dir, "data", "chroma", "index.bin"), "rb").read() == b"public curriculum"
    assert not os.path.exists(os.path.join(cfg.mountpoint, "chroma")) and not any("chroma" in k for k in fs.mounts)
    assert open(os.path.join(cfg.mountpoint, "secrets", "db.key")).read() == "x'abc'"
    assert oct(os.stat(os.path.join(cfg.mountpoint, "secrets", "db.key")).st_mode & 0o777) == "0o600"


def test_a_tutor_still_running_blocks_the_migration_and_changes_nothing(env):
    cfg, fs, run = env
    with pytest.raises(M.MigrationError, match="stop the tutor"):
        M.migrate(cfg, run, service_active=lambda: True)
    assert not os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db.pre-vault"))


def test_a_copy_that_does_not_match_aborts_before_any_original_is_touched(env, monkeypatch):
    cfg, fs, run = env
    real = M.shutil.copytree

    def corrupting(src, dst, **kw):
        real(src, dst, **kw)
        victim = os.path.join(dst, "old.okae") if os.path.exists(os.path.join(dst, "old.okae")) else None
        if victim:
            with open(victim, "r+b") as fh:
                fh.write(b"X")
    monkeypatch.setattr(M.shutil, "copytree", corrupting)
    with pytest.raises(M.MigrationError, match="does not match"):
        M.migrate(cfg, run)
    assert os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db"))
    assert not os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db.pre-vault"))
    assert not os.path.exists(os.path.join(cfg.state_dir, "migration.json"))


def test_undo_restores_every_original_byte_for_byte(env):
    cfg, fs, run = env
    want = {d: M.manifest(os.path.join(cfg.repo_dir, d)) for d in ("data", "logs", "curriculum/uploads")}
    key_before = open(os.path.join(cfg.etc_dir, "db.key")).read()
    M.migrate(cfg, run)
    open(os.path.join(cfg.mountpoint, "logs", "new-after-migration.txt"), "w").write("written inside the volume (through the bind)")
    M.undo(cfg, run)
    assert {d: M.manifest(os.path.join(cfg.repo_dir, d)) for d in want} == want
    assert open(os.path.join(cfg.etc_dir, "db.key")).read() == key_before
    assert not any(n.endswith(".pre-vault") for n in os.listdir(cfg.repo_dir))
    assert os.path.exists(os.path.join(cfg.mountpoint, "logs", "new-after-migration.txt")), "undo must not destroy what was written to the volume"
    assert not os.path.exists(cfg.env_file), "after an undo the application reads its own database path again"


def test_finalize_overwrites_and_removes_the_plaintext_holds(env):
    cfg, fs, run = env
    M.migrate(cfg, run)
    hold = os.path.join(cfg.repo_dir, "data", "tutor.db.pre-vault")
    assert os.path.exists(hold)
    n = M.finalize(cfg)
    assert n >= 5 and not os.path.exists(hold) and not os.path.exists(os.path.join(cfg.repo_dir, "logs.pre-vault"))
    assert not os.path.exists(os.path.join(cfg.etc_dir, "db.key.pre-vault"))
    with pytest.raises(M.MigrationError):
        M.finalize(cfg)


def test_a_second_migration_is_refused_until_the_first_is_resolved(env):
    cfg, fs, run = env
    M.migrate(cfg, run)
    with pytest.raises(M.MigrationError, match="already recorded"):
        M.migrate(cfg, run)


def test_undo_refuses_when_the_unmount_fails_and_removes_nothing(env):
    cfg, fs, run = env
    M.migrate(cfg, run)
    fs.fail_next["umount"] = 32
    with pytest.raises(M.MigrationError, match="could not unmount"):
        M.undo(cfg, run)
    assert os.path.exists(os.path.join(cfg.mountpoint, "db", "tutor.db"))
    assert os.path.exists(os.path.join(cfg.repo_dir, "data", "tutor.db.pre-vault"))


def test_undo_never_deletes_files_found_where_an_empty_mount_point_should_be(env):
    cfg, fs, run = env
    M.migrate(cfg, run)
    stray = os.path.join(cfg.repo_dir, "logs", "unexpected.txt")
    os.chmod(os.path.dirname(stray), 0o700)          # as root could, despite the seal
    open(stray, "w").write("someone's file")
    with pytest.raises(M.MigrationError, match="empty mount point"):
        M.undo(cfg, run)
    assert os.path.exists(stray)


def test_migration_hands_every_copied_file_and_folder_to_the_tutor(env, monkeypatch):
    """Root makes the copies; the tutor (its own user) must own its database, secrets and folders in the volume, or it
    cannot open them (image rehearsal 2026-12-11). Unprivileged test: ownership changes are recorded, not executed."""
    import dataclasses
    import shutil
    cfg, fs, run = env
    cfg = dataclasses.replace(cfg, owner="okae")
    uid, gid = 4242, 4243
    owned = set()
    real_chown = os.chown

    def rec_chown(p, u, g, *, dir_fd=None, follow_symlinks=True):
        if (u, g) == (uid, gid):
            owned.add(os.lstat(p).st_ino)
        else:
            real_chown(p, u, g, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(os, "chown", rec_chown)
    monkeypatch.setattr(os, "fchown", lambda fd, u, g: owned.add(os.fstat(fd).st_ino) if (u, g) == (uid, gid) else None)
    monkeypatch.setattr(shutil, "chown", lambda p, user=None, group=None: owned.add(os.lstat(p).st_ino))
    monkeypatch.setattr(ops, "_owner_ids", lambda owner: (uid, gid))
    M.migrate(cfg, run)
    missed = []
    for root, dirs, files in os.walk(cfg.mountpoint):
        for n in dirs + files:
            p = os.path.join(root, n)
            if os.lstat(p).st_ino not in owned:
                missed.append(os.path.relpath(p, cfg.mountpoint))
    assert missed == [], f"left root-owned in the volume: {missed}"
