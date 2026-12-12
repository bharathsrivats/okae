"""Move an existing device's data into the encrypted volume, with a verified copy and an undo.

Order: the tutor must be stopped; every file is copied into the volume and compared by SHA-256 against the
original; only then is the original directory set aside (renamed, not deleted) and the volume bound in its place.
Undo puts the originals back. `finalize` overwrites and removes the set-aside plaintext.

What this does NOT do, and the runbook says so: on flash media an overwrite does not reach every physical block
(wear levelling), so plaintext traces of data that existed BEFORE migration can survive on the card. For a device
that already holds student data, the safe path is the documented re-flash: export, flash an encrypted-build image, import.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil

from . import commands as C
from . import ops
from .config import VaultConfig

HOLD_SUFFIX = ".pre-vault"


class MigrationError(RuntimeError):
    pass


def manifest(root: str) -> dict[str, tuple[int, str]]:
    out = {}
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            if os.path.islink(p):
                out[os.path.relpath(p, root)] = (-1, "link:" + os.readlink(p))
                continue
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            out[os.path.relpath(p, root)] = (os.path.getsize(p), h.hexdigest())
    return out


def _record_path(cfg: VaultConfig) -> str:
    return os.path.join(cfg.state_dir, "migration.json")


def _sources(cfg: VaultConfig):
    """(name in volume, path on the device now). Directories first, then the two secret files."""
    return [(os.path.relpath(src, cfg.mountpoint), dst, kind) for src, dst, kind in ops.bind_pairs(cfg)]


def _db_files(cfg: VaultConfig):
    """The database and its write-ahead log files, if present on the card."""
    d = os.path.join(cfg.repo_dir, "data")
    return [os.path.join(d, n) for n in ("tutor.db", "tutor.db-wal", "tutor.db-shm") if os.path.exists(os.path.join(d, n))]


def migrate(cfg: VaultConfig, runner: C.Runner, service_active=lambda: False) -> dict:
    """Preconditions: volume open and mounted at cfg.mountpoint, binds NOT yet applied, tutor stopped."""
    if service_active():
        raise MigrationError("stop the tutor first: copying a live database is not safe")
    if not os.path.ismount(cfg.mountpoint) and not runner.dry_run and not getattr(runner, "assume_mounted", False):
        raise MigrationError("the encrypted volume is not mounted")
    if os.path.exists(_record_path(cfg)):
        raise MigrationError("a migration is already recorded; undo or finalize it first")
    plan = _sources(cfg)
    dbs = _db_files(cfg)
    for d in ops.VOLUME_DIRS:
        os.makedirs(os.path.join(cfg.mountpoint, d), exist_ok=True)
    os.chmod(os.path.join(cfg.mountpoint, "secrets"), 0o700)
    ops._chown_tree_top(cfg)              # the folders, as mount_and_bind does; no-op without cfg.owner
    copied = []
    # 1. copy and verify everything BEFORE touching the originals
    for f in dbs:
        dst = os.path.join(cfg.mountpoint, "db", os.path.basename(f))
        shutil.copy2(f, dst)
        os.chmod(dst, 0o600)
        if manifest_one(f) != manifest_one(dst):
            raise MigrationError(f"{os.path.basename(f)}: the copy does not match the original; nothing was changed")
    for name, dst, kind in plan:
        src_in_vol = os.path.join(cfg.mountpoint, name)
        if not os.path.exists(dst):
            continue
        if kind == "dir":
            os.makedirs(src_in_vol, exist_ok=True)
            shutil.copytree(dst, src_in_vol, symlinks=True, dirs_exist_ok=True)
            if manifest(dst) != manifest(src_in_vol):
                raise MigrationError(f"{name}: the copy does not match the original; nothing was changed")
        else:
            os.makedirs(os.path.dirname(src_in_vol), exist_ok=True)
            shutil.copy2(dst, src_in_vol)
            os.chmod(src_in_vol, 0o600)
            if manifest_one(dst) != manifest_one(src_in_vol):
                raise MigrationError(f"{name}: the copy does not match the original; nothing was changed")
        copied.append((name, dst, kind))
    # 1b. root made every copy; the tutor runs as its own user and must own its database, secrets and folders
    # (image rehearsal 2026-12-11: a root-owned file in the volume is unreadable by the app). No-op without cfg.owner.
    if cfg.owner:
        for f in dbs:
            ops._own_tree(cfg, os.path.join(cfg.mountpoint, "db", os.path.basename(f)))
        for name, _dst, kind in copied:
            src_in_vol = os.path.join(cfg.mountpoint, name)
            if kind == "dir":
                ops._own_tree(cfg, src_in_vol)
            else:
                ops._own_volume_file(cfg, src_in_vol)
    # 2. set the originals aside and bind the volume in their place
    record = {"holds": [], "env_file": cfg.env_file}
    for f in dbs:
        hold = f + HOLD_SUFFIX
        if os.path.exists(hold):
            raise MigrationError(f"{hold} already exists; remove it or finalize the earlier migration")
        os.rename(f, hold)
        record["holds"].append({"path": f, "hold": hold, "kind": "db", "name": "db/" + os.path.basename(f)})
    for name, dst, kind in copied:
        hold = dst + HOLD_SUFFIX
        if os.path.exists(hold):
            raise MigrationError(f"{hold} already exists; remove it or finalize the earlier migration")
        os.rename(dst, hold)
        record["holds"].append({"path": dst, "hold": hold, "kind": kind, "name": name})
    ops.seal_targets(cfg, runner)          # the empty mount points refuse writes whenever the volume is not mounted
    for h in record["holds"]:
        if h["kind"] in ("dir", "file"):
            runner.run(C.step_bind(os.path.join(cfg.mountpoint, h["name"]), h["path"]))
    ops.write_env_file(cfg)           # from now on the application reads its database from the volume
    os.makedirs(cfg.state_dir, exist_ok=True)
    with open(_record_path(cfg), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1)
    return record


def manifest_one(path: str):
    return manifest(os.path.dirname(path)).get(os.path.basename(path))


def undo(cfg: VaultConfig, runner: C.Runner, service_active=lambda: False) -> None:
    if service_active():
        raise MigrationError("stop the tutor first")
    try:
        with open(_record_path(cfg), encoding="utf-8") as fh:
            record = json.load(fh)
    except OSError:
        raise MigrationError("no migration is recorded")
    for h in reversed(record["holds"]):
        if h["kind"] == "db":
            os.rename(h["hold"], h["path"])          # nothing was bound over a database file
            continue
        # Never remove anything that is still a live mount: if the unbind fails, stop. Deleting through a bind that
        # is still in place would delete the volume's own files.
        try:
            runner.run(C.step_umount(h["path"]))
        except C.StepFailed:
            raise MigrationError(f"could not unmount {h['path']}; nothing was removed")
        ops.unseal_target(runner, h["path"])
        try:
            if h["kind"] == "dir":
                os.rmdir(h["path"])          # an unmounted mount point is an empty directory; anything else is a surprise
            else:
                os.unlink(h["path"])
        except OSError:
            raise MigrationError(f"{h['path']} is not the empty mount point it should be; nothing was removed")
        os.rename(h["hold"], h["path"])
    try:
        os.unlink(record.get("env_file") or cfg.env_file)    # the application reads its own database path again
    except OSError:
        pass
    os.unlink(_record_path(cfg))


def _overwrite(path: str) -> None:
    try:
        n = os.path.getsize(path)
        with open(path, "r+b") as fh:
            fh.write(b"\0" * n)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        pass


def finalize(cfg: VaultConfig) -> int:
    """Overwrite and remove the set-aside plaintext. Returns the number of files removed."""
    try:
        with open(_record_path(cfg), encoding="utf-8") as fh:
            record = json.load(fh)
    except OSError:
        raise MigrationError("no migration is recorded")
    n = 0
    for h in record["holds"]:
        hold = h["hold"]
        if h["kind"] == "dir":
            for dirpath, _d, files in os.walk(hold):
                for f in files:
                    p = os.path.join(dirpath, f)
                    if not os.path.islink(p):
                        _overwrite(p)
                    n += 1
            shutil.rmtree(hold, ignore_errors=True)
        elif os.path.exists(hold):
            _overwrite(hold)
            os.unlink(hold)
            n += 1
    os.unlink(_record_path(cfg))
    return n
