"""High-level flows: provision, unlock, slot changes. Every command goes through a Runner, so each flow runs in
a unit test with a fake executor and in a VM with the real one."""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import time
import unicodedata
import uuid as _uuid

from . import STICK_LABEL
from . import commands as C
from . import slots as S
from .config import VaultConfig
from .keys import (
    Secret,
    StickKey,
    encode_stick_file,
    format_recovery_key,
    looks_like_recovery_key,
    new_recovery_key,
    new_stick_key,
    normalize_passphrase,
    parse_recovery_key,
    parse_stick_file,
)

BAD_KEY_EXIT = 2          # cryptsetup: "no key available with this passphrase"


class VaultError(RuntimeError):
    """Refused or failed, with a message that is safe to show."""


class IntentFault(VaultError):
    """The device is in a state no rule resolves safely. Nothing is rolled back or deleted; a person decides."""


FAULT_HELP = "do not erase this device; ask the person who set it up"
CLEAN, NEEDS_KEY = "clean", "needs-key"


# ---- durable records: the intent, the served record, the lock ------------------------------------------
# The intent record is written (atomically) before the first irreversible step of provisioning and of every key slot
# change, and removed after the key book is committed. A power cut between the two leaves the record, and the next
# provision, unlock, slot change or ensure-ready resolves it from the LUKS header (audit D-1, slice 1).

def intent_path(cfg: VaultConfig) -> str:
    return os.path.join(cfg.state_dir, "intent.json")


def served_path(cfg: VaultConfig) -> str:
    """Holds the id of the volume ensure-ready last let the tutor use. A provisioning rollback never deletes it."""
    return os.path.join(cfg.state_dir, "tutor-served")


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    try:
        os.unlink(tmp)                   # a leftover (any mode, or a symlink) is never reused (audit D-V2)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)             # exactly what _read_intent expects, whatever the umask
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    S.fsync_dir(d)


def _write_intent(cfg: VaultConfig, record: dict) -> None:
    _atomic_write(intent_path(cfg), json.dumps(record, sort_keys=True).encode("utf-8"))


def _clear_intent(cfg: VaultConfig) -> None:
    try:
        os.unlink(intent_path(cfg))
    except FileNotFoundError:
        return
    S.fsync_dir(cfg.state_dir)


_DAMAGED = "the record of an interrupted key change is damaged; " + FAULT_HELP


def _slot_or_none(v) -> bool:
    return v is None or (type(v) is int and 0 <= v < S.MAX_SLOTS)


INTENT_MODE, INTENT_MAX = 0o600, 65536
_NOT_OURS = "the record of an interrupted key change is not a file this device wrote; " + FAULT_HELP


def _read_intent_file(path: str) -> bytes | None:
    """What the vault expects of the record it writes itself (_atomic_write): a regular file, not a symlink, owned
    by the user the vault runs as (root on the box), mode exactly 0600, at most 64 KiB. None when there is none;
    anything else is a fault (audit D-V2). Opened without following a symlink and without blocking on a FIFO, and
    checked on the open descriptor, so the file checked is the file read."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        raise IntentFault(_NOT_OURS)           # a symlink (ELOOP), no permission, or unreadable
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or stat.S_IMODE(st.st_mode) != INTENT_MODE or st.st_uid != os.geteuid()
                or st.st_size > INTENT_MAX):
            raise IntentFault(_NOT_OURS)
        chunks, total = [], 0
        while True:
            b = os.read(fd, INTENT_MAX + 1 - total)
            if not b:
                break
            chunks.append(b)
            total += len(b)
            if total > INTENT_MAX:
                raise IntentFault(_NOT_OURS)
        return b"".join(chunks)
    except OSError:
        raise IntentFault(_DAMAGED)
    finally:
        os.close(fd)


def _read_intent(cfg: VaultConfig) -> dict | None:
    """None when there is no record. A record that cannot be read or does not make sense is a fault, never a reason
    to roll back or delete anything."""
    raw = _read_intent_file(intent_path(cfg))
    if raw is None:
        return None
    try:
        d = S.loads_strict(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise IntentFault(_DAMAGED)
    if not isinstance(d, dict):
        raise IntentFault(_DAMAGED)
    op = d.get("op")
    if op == "fault":
        raise IntentFault(str(d.get("message") or _DAMAGED))
    if op == "provision":
        if (set(d) == _PROVISION_FIELDS and isinstance(d["uuid"], str) and d["uuid"]
                and d["container"] == cfg.container and isinstance(d["started"], str)):
            return d
    elif op == "slot-change":
        if (set(d) == _SLOT_CHANGE_FIELDS and d["kind"] in _SLOT_CHANGE_KINDS
                and _slot_or_none(d["new_slot"]) and _slot_or_none(d["old_slot"])
                and (d["new_slot"] is not None or d["old_slot"] is not None)
                and isinstance(d["new_book"], str) and isinstance(d["base_sha"], str)
                and isinstance(d["shown_before"], bool) and isinstance(d["started"], str)):
            return d
    raise IntentFault(_DAMAGED)


# Exactly the fields provision and apply_plan write, and the kinds of change apply_plan is called with (audit D-V1).
_PROVISION_FIELDS = frozenset({"op", "uuid", "container", "started"})
_SLOT_CHANGE_FIELDS = frozenset({"op", "kind", "new_slot", "old_slot", "new_book", "base_sha", "shown_before",
                                 "started"})
_SLOT_CHANGE_KINDS = frozenset({"set-passphrase", "rotate-recovery", "add-stick", "revoke-stick"})
_FORGED = "the record of an interrupted key change does not match this device's keys; " + FAULT_HELP


def _check_slot_change(intent: dict, base: S.SlotBook, planned: S.SlotBook, header: set[int]) -> None:
    """Audit D-V1: the record is trusted only when it describes one legitimate change from the live (base) book to
    its planned book, and the header is in a state that change can leave. A record that fails any check is a fault;
    nothing is removed and the book is not rewritten. The resolver only ever removes new_slot, so the checks that
    keep a live key safe are: new_slot is absent from the base book, and every base slot except old_slot is still
    in the header after the removal."""
    def fault():
        raise IntentFault(_FORGED)

    new, old, kind = intent["new_slot"], intent["old_slot"], intent["kind"]
    if planned.volume_uuid != base.volume_uuid:
        fault()
    added = sorted(planned.indices() - base.indices())
    removed = sorted(base.indices() - planned.indices())
    if added != ([] if new is None else [new]) or removed != ([] if old is None else [old]):
        fault()
    by_base = {s.index: s for s in base.slots}
    by_plan = {s.index: s for s in planned.slots}
    if any(by_base[i] != by_plan[i] for i in base.indices() & planned.indices()):
        fault()                                   # a change touches one added and one removed slot, nothing else
    new_kind = by_plan[new].kind if new is not None else None
    old_kind = by_base[old].kind if old is not None else None
    base_pp = base.of_kind("passphrase")
    legit = {
        "set-passphrase": new_kind == "passphrase"
                          and ((old is None and not base_pp) or (bool(base_pp) and old == base_pp[0].index)),
        "rotate-recovery": new_kind == "recovery" and old_kind == "recovery",
        "add-stick": new_kind == "stick" and old is None and not base.stick_by_id(by_plan[new].ref),
        "revoke-stick": new is None and old_kind == "stick",
    }
    if not legit[kind]:
        fault()
    keep = base.indices() - ({old} if old is not None else set())
    allowed = base.indices() | ({new} if new is not None else set())
    if not keep <= header or not header <= allowed:
        fault()
    if new is not None and not (header - {new}) >= keep:
        fault()


def _served_uuid(cfg: VaultConfig) -> str:
    try:
        with open(served_path(cfg), encoding="ascii") as fh:
            return fh.read(200).strip()
    except (OSError, ValueError):
        return ""


def _record_served(cfg: VaultConfig, volume_uuid: str) -> None:
    if volume_uuid and _served_uuid(cfg) != volume_uuid:
        _atomic_write(served_path(cfg), (volume_uuid + "\n").encode("ascii"))


_HELD: set[str] = set()


@contextlib.contextmanager
def _lock(cfg: VaultConfig, runner: C.Runner, blocking: bool = True):
    """One vault change at a time across processes (first boot, the unlock unit, ensure-ready, the helper).
    Re-entrant within a process. Yields False only when blocking=False and another process holds it."""
    p = os.path.join(cfg.state_dir, "lock")
    if runner.dry_run or p in _HELD:
        yield True
        return
    import fcntl
    os.makedirs(cfg.state_dir, exist_ok=True)
    fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
            got = True
        except BlockingIOError:
            got = False
        if got:
            _HELD.add(p)
        try:
            yield got
        finally:
            _HELD.discard(p)
    finally:
        os.close(fd)


# ---- sticks -----------------------------------------------------------------------------------------

def discover_sticks(lsblk_json: str, label: str = STICK_LABEL) -> list[str]:
    """Device paths of file systems labelled for OKAE. Pure over the output of `lsblk -J -o PATH,LABEL,FSTYPE,TYPE`."""
    try:
        data = json.loads(lsblk_json)
    except ValueError:
        return []
    out = []

    def walk(nodes):
        for n in nodes or []:
            if n.get("label") == label and n.get("fstype") in ("vfat", "exfat", "ext4", "ext3") and n.get("path", "").startswith("/dev/"):
                out.append(n["path"])
            walk(n.get("children"))
    walk(data.get("blockdevices"))
    return sorted(set(out))[:4]


def list_stick_devices(runner: C.Runner) -> list[str]:
    res = runner.run(S.Step("list attached USB sticks", ("lsblk", "-J", "-o", "PATH,LABEL,FSTYPE,TYPE")))
    return discover_sticks(res.stdout)


def read_stick(cfg: VaultConfig, runner: C.Runner, device: str) -> StickKey | None:
    """Mount read-only, read the key file, unmount. None when it is not a valid stick key (never raises on content)."""
    os.makedirs(cfg.stick_mount, exist_ok=True)
    runner.run(S.Step("mount the stick read-only", ("mount", "-o", "ro,nosuid,nodev,noexec", device, cfg.stick_mount)))
    try:
        p = os.path.join(cfg.stick_mount, cfg.stick_file)
        try:
            if os.path.getsize(p) > 512:
                return None
            with open(p, "rb") as fh:
                return parse_stick_file(fh.read())
        except (OSError, ValueError):
            return None
    finally:
        try:
            runner.run(C.step_umount(cfg.stick_mount))
        except C.StepFailed:
            pass


def write_stick(cfg: VaultConfig, runner: C.Runner, device: str, sk: StickKey) -> None:
    """Non-destructive: the stick must already hold a FAT file system. Writes the key file, syncs, then reads it back."""
    if runner.dry_run:
        runner.run(S.Step("label the stick for OKAE", ("fatlabel", device, cfg.stick_label)))
        runner.run(S.Step("write the key file to the stick and read it back", ("sh", "-c", "write okae.key; sync; verify")))
        return
    os.makedirs(cfg.stick_mount, exist_ok=True)
    runner.run(S.Step("label the stick for OKAE", ("fatlabel", device, cfg.stick_label)))
    runner.run(S.Step("mount the stick for writing", ("mount", "-o", "rw,nosuid,nodev,noexec,sync", device, cfg.stick_mount)))
    try:
        p = os.path.join(cfg.stick_mount, cfg.stick_file)
        data = encode_stick_file(sk)
        with open(p, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    finally:
        runner.run(C.step_umount(cfg.stick_mount))
    back = read_stick(cfg, runner, device)
    if back is None or back.stick_id != sk.stick_id or back.key.reveal() != sk.key.reveal():
        raise VaultError("the stick did not keep the key; use another stick")


# ---- opening ----------------------------------------------------------------------------------------

def is_open(cfg: VaultConfig, runner: C.Runner) -> bool:
    try:
        runner.run(S.Step("check whether the volume is open", ("cryptsetup", "status", cfg.mapper)))
        return True
    except C.StepFailed:
        return False


def _open(runner: C.Runner, cfg: VaultConfig, secret: Secret, slot: int | None) -> bool:
    """True opened, False wrong key. Any other failure is infrastructure and raises."""
    try:
        runner.run(C.step_open(cfg.container, "k", slot, cfg.mapper), {"k": secret})
        return True
    except C.StepFailed as e:
        if e.returncode == BAD_KEY_EXIT:
            return False
        raise


def unlock_with_secret(cfg: VaultConfig, runner: C.Runner, text: str) -> bool:
    """A passphrase or a recovery key typed by a person. Tries only the slot that kind of key belongs to.
    An interrupted key change is resolved first (so a passphrase changed just before a power cut opens), and what
    needs a key is finished with the one that just opened the volume."""
    with _lock(cfg, runner):
        if not runner.dry_run:
            _reconcile(cfg, runner, None)
        return _unlock_with_secret(cfg, runner, text)


def _unlock_with_secret(cfg: VaultConfig, runner: C.Runner, text: str) -> bool:
    try:
        book = S.load_book(cfg.book_path)
    except (OSError, ValueError):
        raise VaultError("the key slot book is missing or damaged")
    if looks_like_recovery_key(text):
        try:
            key = parse_recovery_key(text)
        except ValueError:
            return False
        slot = book.of_kind("recovery")[0].index
    else:
        pp = book.of_kind("passphrase")
        if not pp:
            return False
        try:
            key = normalize_passphrase(text)
        except ValueError:
            return False
        slot = pp[0].index
    try:
        ok = _open(runner, cfg, key, slot)
        if ok and not runner.dry_run:
            _reconcile(cfg, runner, key)
        return ok
    finally:
        key.zero()


def unlock_with_sticks(cfg: VaultConfig, runner: C.Runner, wait_s: int = 0, sleep=None) -> str | None:
    """Try every attached OKAE stick, waiting up to wait_s for a slow USB stick to appear.
    Returns the stick id that opened the volume, or None."""
    with _lock(cfg, runner):
        if not runner.dry_run:
            _reconcile(cfg, runner, None)
        return _unlock_with_sticks(cfg, runner, wait_s, sleep)


def _unlock_with_sticks(cfg: VaultConfig, runner: C.Runner, wait_s: int, sleep) -> str | None:
    sleep = sleep or time.sleep
    try:
        book = S.load_book(cfg.book_path)
    except (OSError, ValueError):
        return None
    devices = list_stick_devices(runner)
    waited = 0
    while not devices and waited < wait_s:
        sleep(1)
        waited += 1
        devices = list_stick_devices(runner)
    for dev in devices:
        sk = read_stick(cfg, runner, dev)
        if sk is None:
            continue
        slot = book.stick_by_id(sk.stick_id)
        if slot is None:             # a stick that was revoked, or belongs to another device
            sk.key.zero()
            continue
        try:
            if _open(runner, cfg, sk.key, slot.index):
                if not runner.dry_run:
                    _reconcile(cfg, runner, sk.key)
                return sk.stick_id
        finally:
            sk.key.zero()
    return None


def header_slot_ids(cfg: VaultConfig, runner: C.Runner) -> set[int]:
    res = runner.run(C.step_dump_json(cfg.container))
    try:
        return {int(k) for k in json.loads(res.stdout).get("keyslots", {})}
    except ValueError:
        raise VaultError("could not read the key slot list")


def check_drift(cfg: VaultConfig, runner: C.Runner) -> list[str]:
    book = S.load_book(cfg.book_path)
    return S.drift(book, header_slot_ids(cfg, runner))


# ---- layout -----------------------------------------------------------------------------------------

VOLUME_DIRS = ("db", "backups", "telemetry", "logs", "uploads", "secrets")
VOLUME_FILES = ("db.key", "backup.passphrase", "session.secret")


def db_path(cfg: VaultConfig) -> str:
    """Where the database lives while the vault is in use. The application is pointed here with OKAE_DB_PATH, so the
    write-ahead log sits in the volume next to it (a bind-mounted single file would leave the WAL on the card)."""
    return os.path.join(cfg.mountpoint, "db", "tutor.db")


def bind_pairs(cfg: VaultConfig) -> list[tuple[str, str, str]]:
    """(source inside the volume, target path the application already uses, 'dir' or 'file').
    The curriculum index, models and voices under data/ are public content and stay on the card."""
    repo, mp = cfg.repo_dir, cfg.mountpoint
    pairs = []
    if repo:
        pairs += [(os.path.join(mp, "backups"), os.path.join(repo, "data", "backups"), "dir"),
                  (os.path.join(mp, "telemetry"), os.path.join(repo, "data", "telemetry"), "dir"),
                  (os.path.join(mp, "logs"), os.path.join(repo, "logs"), "dir"),
                  (os.path.join(mp, "uploads"), os.path.join(repo, "curriculum", "uploads"), "dir"),
                  (os.path.join(mp, "secrets", "session.secret"), os.path.join(repo, "data", "session.secret"), "file")]
    pairs += [(os.path.join(mp, "secrets", f), os.path.join(cfg.etc_dir, f), "file") for f in ("db.key", "backup.passphrase")]
    return pairs


def _chown_tree_top(cfg: VaultConfig) -> None:
    """The tutor runs as a normal user: the folders inside the volume (not their contents) belong to it."""
    if not cfg.owner:
        return
    import shutil
    for d in VOLUME_DIRS:
        shutil.chown(os.path.join(cfg.mountpoint, d), user=cfg.owner, group=cfg.owner)
    shutil.chown(cfg.mountpoint, user=cfg.owner, group=cfg.owner)


def _owner_ids(owner: str) -> tuple[int, int]:
    """uid and gid of the tutor's user; the group of the same name, else the user's primary group."""
    import grp
    import pwd
    pw = pwd.getpwnam(owner)
    try:
        gid = grp.getgrnam(owner).gr_gid
    except KeyError:
        gid = pw.pw_gid
    return pw.pw_uid, gid


def _own_volume_file(cfg: VaultConfig, path: str) -> None:
    """Create (if missing) or repair one secret file inside the volume: a regular file, mode 0600, owned by the tutor's
    user when cfg.owner is set. Found in the image rehearsal (2026-12-11): the file was born root:root 0600 and only the
    folders were handed to the tutor, so the app could not read its own session secret. Idempotent, so a card already
    mounted with root-owned files is repaired at the next mount. The secrets folder belongs to the tutor's user, so a
    symlink or hard link planted there must never steer root's chown onto another file: refused, fail closed."""
    import stat as _stat
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    except OSError as e:
        raise VaultError(f"{path} is not a plain file inside the volume ({e.strerror}); refusing to use it") from e
    try:
        st = os.fstat(fd)
        if not _stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise VaultError(f"{path} is not a plain file inside the volume; refusing to use it")
        os.fchmod(fd, 0o600)
        if cfg.owner:
            uid, gid = _owner_ids(cfg.owner)
            if (st.st_uid, st.st_gid) != (uid, gid):
                os.fchown(fd, uid, gid)
    finally:
        os.close(fd)


def _own_tree(cfg: VaultConfig, top: str) -> None:
    """Hand a folder copied into the volume by root (a migration) and everything under it to the tutor's user. Links
    are changed themselves, never followed. No-op when cfg.owner is unset."""
    if not cfg.owner or not os.path.lexists(top):
        return
    uid, gid = _owner_ids(cfg.owner)
    os.chown(top, uid, gid, follow_symlinks=False)
    for root, dirs, files in os.walk(top):
        for n in dirs + files:
            os.chown(os.path.join(root, n), uid, gid, follow_symlinks=False)


def write_env_file(cfg: VaultConfig) -> None:
    os.makedirs(os.path.dirname(cfg.env_file), exist_ok=True)
    with open(cfg.env_file, "w", encoding="ascii") as fh:
        fh.write(f"OKAE_DB_PATH={db_path(cfg)}\n")
    os.chmod(cfg.env_file, 0o644)


def seal_targets(cfg: VaultConfig, runner: C.Runner) -> None:
    """Make every path the volume is bound onto unwritable while the volume is NOT mounted: empty, root-owned, mode 000,
    immutable. Found in the VM test: with the volume locked, a write to the logs folder landed on the card in plaintext.
    A bind mount still mounts over an immutable path; only writes to the bare path are refused. Run while unmounted."""
    for _src, dst, kind in bind_pairs(cfg):
        if os.path.ismount(dst):
            continue
        if not runner.dry_run:
            if kind == "dir":
                os.makedirs(dst, exist_ok=True)
                if os.listdir(dst):
                    raise VaultError(f"{dst} is not empty; move its contents into the volume first")
            else:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.close(os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
            os.chmod(dst, 0)
            try:
                os.chown(dst, 0, 0)
            except PermissionError:
                pass                     # unit tests run unprivileged; on a device this runs as root
        runner.run(S.Step(f"seal {dst} while the volume is not mounted", ("chattr", "+i", dst)))


def unseal_target(runner: C.Runner, path: str) -> None:
    try:
        runner.run(S.Step(f"unseal {path}", ("chattr", "-i", path)))
    except C.StepFailed:
        pass


def mount_and_bind(cfg: VaultConfig, runner: C.Runner) -> None:
    if not runner.dry_run:
        os.makedirs(cfg.mountpoint, exist_ok=True)
    runner.run(C.step_mount(cfg.mountpoint, cfg.mapper))
    if not runner.dry_run:
        for d in VOLUME_DIRS:
            os.makedirs(os.path.join(cfg.mountpoint, d), exist_ok=True)
        os.chmod(os.path.join(cfg.mountpoint, "secrets"), 0o700)
        write_env_file(cfg)
        _chown_tree_top(cfg)
        # Every secret file in the volume, bound or not, is the tutor's: created if missing, repaired if root-owned.
        secret_files = {os.path.join(cfg.mountpoint, "secrets", f) for f in VOLUME_FILES}
        secret_files |= {src for src, _dst, kind in bind_pairs(cfg) if kind == "file"}
        bound = {src for src, _dst, kind in bind_pairs(cfg) if kind == "file"}
        for src in sorted(secret_files):
            if src in bound or os.path.lexists(src):
                os.makedirs(os.path.dirname(src), exist_ok=True)
                _own_volume_file(cfg, src)
    for src, dst, kind in bind_pairs(cfg):
        if not runner.dry_run:
            if not os.path.exists(dst):
                raise VaultError(f"{dst} is missing; it should be a sealed mount point")
        runner.run(C.step_bind(src, dst))


def close_all(cfg: VaultConfig, runner: C.Runner) -> None:
    for _src, dst, _kind in reversed(bind_pairs(cfg)):
        try:
            runner.run(C.step_umount(dst))
        except C.StepFailed:
            pass
    try:
        runner.run(C.step_umount(cfg.mountpoint))
    except C.StepFailed:
        pass
    if runner.dry_run or is_open(cfg, runner):    # closing a volume that is already closed is not an error (a locked boot shutting down)
        runner.run(C.step_close(cfg.mapper))


# ---- provisioning -----------------------------------------------------------------------------------

def provision(cfg: VaultConfig, runner: C.Runner, stick_device: str, rng=os.urandom) -> Secret:
    """Create the volume with a first stick and a recovery key. Returns the recovery key, to be shown once.

    Order matters: the stick is written and read back BEFORE the volume is formatted, so a bad stick fails before
    anything is created. Nothing is formatted if a book already exists. An intent record carrying the volume's id
    (chosen here, given to luksFormat) is written first; the key book is the commit point; the record is removed
    after it. A provisioning cut by a power failure is rolled back by the next attempt (or ensure-ready, or unlock)."""
    with _lock(cfg, runner):
        if not runner.dry_run:
            _reconcile(cfg, runner, None)          # an interrupted provisioning is rolled back, or this raises a fault
        if os.path.exists(cfg.book_path) or os.path.exists(cfg.container):
            raise VaultError("this device already has an encrypted volume")
        sk = new_stick_key(rng)
        vol_uuid = str(_uuid.UUID(bytes=rng(16), version=4))
        intent = {"op": "provision", "uuid": vol_uuid, "container": cfg.container, "started": S._now()}
        try:
            if not runner.dry_run:
                _write_intent(cfg, intent)
            write_stick(cfg, runner, stick_device, sk)
            rec = new_recovery_key(rng)
            secrets = {"stick": sk.key, "recovery": rec}
            if not runner.dry_run:
                os.makedirs(os.path.dirname(cfg.container), exist_ok=True)
            runner.run(C.step_allocate(cfg.container, cfg.size_mib))
            runner.run(_format_step(cfg, vol_uuid), secrets)
            uuid = _luks_uuid(cfg, runner)
            if not runner.dry_run and uuid != vol_uuid:
                raise VaultError("the new volume did not take the id it was given")
            book = S.initial_book(uuid, sk.stick_id)
            recovery_slot = book.of_kind("recovery")[0].index
            runner.run(S._add(cfg.container, recovery_slot, "stick", "recovery", "fast"), secrets)
            runner.run(S._open_test(cfg.container, recovery_slot, "recovery"), secrets)
            runner.run(C.step_open(cfg.container, "stick", 0, cfg.mapper), secrets)
            runner.run(C.step_mkfs(cfg.mapper))
            seal_targets(cfg, runner)
            mount_and_bind(cfg, runner)
            if not runner.dry_run:
                from . import config as _conf
                # the settings first: they are paths only and harmless alone; the book is the commit point
                _conf.save_conf(cfg, os.environ.get("OKAE_VAULT_CONF", os.path.join(cfg.etc_dir, "vault.conf")))
                S.save_book(book, cfg.book_path)
                _clear_intent(cfg)
        except BaseException:
            if not runner.dry_run and not os.path.exists(cfg.book_path):
                # nothing usable was created: roll back by the same rule a later boot would use
                try:
                    _rollback_provision(cfg, runner, intent)
                except Exception:  # noqa: BLE001  (the record stays; the next attempt resolves it or shows the fault)
                    pass
            raise
        finally:
            sk.key.zero()
        return rec


def _format_step(cfg: VaultConfig, vol_uuid: str) -> S.Step:
    """luksFormat with the volume id chosen in advance, so the intent record names the container before it exists."""
    st = C.step_format(cfg.container, "stick")
    return dataclasses.replace(st, argv=st.argv[:-1] + ("--uuid", vol_uuid, st.argv[-1]))


# LUKS2 keeps a second copy of its header at one of these offsets; a file with neither magic anywhere holds no volume.
_LUKS_MAGIC = (b"LUKS\xba\xbe", b"SKUL\xba\xbe")
_LUKS_HEADER_OFFSETS = (0, 16384, 32768, 65536, 131072, 262144, 524288, 1048576, 2097152, 4194304)


def _has_luks_header(path: str) -> bool:
    with open(path, "rb") as fh:
        for off in _LUKS_HEADER_OFFSETS:
            fh.seek(off)
            if fh.read(6) in _LUKS_MAGIC:
                return True
    return False


def _header_uuid(cfg: VaultConfig, runner: C.Runner) -> str | None:
    try:
        return runner.run(S.Step("read the volume id", ("cryptsetup", "luksUUID", cfg.container))).stdout.strip()
    except C.StepFailed:
        return None


def _restore_bind_targets(cfg: VaultConfig, runner: C.Runner) -> None:
    """Undo seal_targets after a provisioning rollback, so the next attempt can seal them again."""
    for _src, dst, kind in bind_pairs(cfg):
        if os.path.ismount(dst) or not os.path.lexists(dst):
            continue
        unseal_target(runner, dst)
        try:
            if kind == "dir":
                os.chmod(dst, 0o755)
            elif os.path.getsize(dst) == 0:
                os.unlink(dst)
        except OSError:
            pass


def _rollback_provision(cfg: VaultConfig, runner: C.Runner, intent: dict) -> None:
    """Undo a provisioning that never reached its key book. The container is deleted ONLY when the intent names it
    (its LUKS id matches, or it never got a header, so nothing on it can ever be read) and the tutor never used it;
    otherwise it is renamed aside, the record becomes a fault, and this raises. Never deletes a book."""
    try:
        close_all(cfg, runner)
    except C.StepFailed:
        pass
    if os.path.exists(cfg.container):
        reason = ""
        if _served_uuid(cfg) == intent["uuid"]:
            reason = "the tutor has used it"
        elif _has_luks_header(cfg.container):
            hu = _header_uuid(cfg, runner)
            if hu is None:
                reason = "its header cannot be read"
            elif hu != intent["uuid"]:
                reason = "it is not the volume this device was creating"
        d = os.path.dirname(cfg.container) or "."
        if reason:
            aside = cfg.container + ".quarantine-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            os.replace(cfg.container, aside)
            S.fsync_dir(d)
            msg = f"an interrupted setup left a volume, now set aside as {aside} ({reason}); " + FAULT_HELP
            _write_intent(cfg, {"op": "fault", "message": msg})
            raise IntentFault(msg)
        os.unlink(cfg.container)
        S.fsync_dir(d)
    _restore_bind_targets(cfg, runner)
    _clear_intent(cfg)


def _reconcile(cfg: VaultConfig, runner: C.Runner, key: Secret | None) -> str:
    """Resolve an interrupted provisioning or key slot change from the LUKS header. Returns CLEAN, or NEEDS_KEY when
    the only safe resolution removes a key slot and no key was given. Raises IntentFault when no rule applies."""
    intent = _read_intent(cfg)
    if intent is None:
        return CLEAN
    if intent["op"] == "provision":
        if os.path.exists(cfg.book_path):
            _clear_intent(cfg)                   # the book was committed; only the removal of the record was cut
            return CLEAN
        _rollback_provision(cfg, runner, intent)
        return CLEAN
    return _resolve_slot_change(cfg, runner, intent, key)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _resolve_slot_change(cfg: VaultConfig, runner: C.Runner, intent: dict, key: Secret | None) -> str:
    """The table of the deep solve, for every slot change (a change ADDS new_slot and/or KILLS old_slot):
    book already the planned book: committed, clear the record. Book neither the base nor the planned one: fault.
    Otherwise, from the header: nothing happened (new absent, old present or none): clear. Only the new slot (old
    killed): the book takes the planned book. Both: remove the new slot (needs a key), clear. Old killed but new never
    added: fault."""
    try:
        with open(cfg.book_path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        raise IntentFault("the key book is missing during an interrupted key change; " + FAULT_HELP)
    if text == intent["new_book"]:
        _clear_intent(cfg)
        return CLEAN
    if _sha(text) != intent["base_sha"]:
        raise IntentFault("the key book changed during an interrupted key change; " + FAULT_HELP)
    try:
        planned = S.SlotBook.from_json(intent["new_book"])
        base = S.SlotBook.from_json(text)
    except Exception:  # noqa: BLE001 - any malformed book is the fault state, never a crash (audit D-V2)
        raise IntentFault(_DAMAGED)
    header = header_slot_ids(cfg, runner)
    try:
        _check_slot_change(intent, base, planned, header)   # before any slot removal or book write (audit D-V1)
    except IntentFault:
        raise
    except Exception:  # noqa: BLE001
        raise IntentFault(_DAMAGED)
    new, old = intent["new_slot"], intent["old_slot"]
    new_in = new is not None and new in header
    old_gone = old is not None and old not in header
    if new is not None and not new_in and old_gone:
        raise IntentFault("an interrupted key change removed a key before adding its replacement; " + FAULT_HELP)
    if old_gone:                                  # the change took effect in the header: the book catches up
        S.save_book(planned, cfg.book_path)       # a new recovery slot in it is born unacknowledged (audit D-1)
        _clear_intent(cfg)
        return CLEAN
    if new_in:                                    # added, never finished: remove it
        if key is None:
            return NEEDS_KEY
        runner.run(S._kill(cfg.container, new, "authority"), {"authority": key})
    _clear_intent(cfg)                            # the base book, and its acknowledgement, are untouched
    return CLEAN


def reconcile(cfg: VaultConfig, runner: C.Runner, key: Secret | None = None) -> str:
    with _lock(cfg, runner):
        return _reconcile(cfg, runner, key)


def ensure_ready(cfg: VaultConfig, runner: C.Runner) -> tuple[int, str]:
    """(0, "") only when the tutor may start: no interrupted change, header equal to the book, the recovery key
    acknowledged, the volume mounted. Otherwise (1, a message that names the next action, or "" when the volume is
    simply not open yet)."""
    with _lock(cfg, runner, blocking=False) as got:
        if not got:
            return 1, "a key change or setup is in progress; the tutor waits for it"
        try:
            if _reconcile(cfg, runner, None) == NEEDS_KEY:
                return 1, ("an interrupted key change must be finished: unlock the device with the school stick or "
                           "the passphrase, then start again")
        except IntentFault as e:
            return 1, str(e)
        except C.StepFailed as e:
            return 1, f"could not finish an interrupted key change ({e}); " + FAULT_HELP
        if not os.path.exists(cfg.book_path):
            if os.path.exists(cfg.container):
                return 1, "the encrypted volume has no key book; " + FAULT_HELP
            return (0 if os.path.ismount(cfg.mountpoint) else 1), ""
        try:
            book = S.load_book(cfg.book_path)
        except (OSError, ValueError):
            return 1, "the key book is damaged; " + FAULT_HELP
        try:
            differ = S.drift(book, header_slot_ids(cfg, runner), _header_uuid(cfg, runner))
        except (C.StepFailed, VaultError):
            return 1, "could not read the volume's key slots; " + FAULT_HELP
        if differ:
            return 1, ("the key slots on the volume and the key book differ (" + "; ".join(differ)
                       + ") and no interrupted change is on record; " + FAULT_HELP)
        if not book.of_kind("recovery")[0].acked:
            return 1, ("the recovery key has not been acknowledged; the device screen shows a new one when the school "
                       "stick is plugged in, or after the passphrase is typed on the locked page")
        if not os.path.ismount(cfg.mountpoint):
            return 1, ""
        _record_served(cfg, book.volume_uuid)
        _remove(tutor_tries_path(cfg))
        return 0, ""


def _luks_uuid(cfg: VaultConfig, runner: C.Runner) -> str:
    if runner.dry_run:
        return "dry-run-uuid"
    res = runner.run(S.Step("read the volume id", ("cryptsetup", "luksUUID", cfg.container)))
    return res.stdout.strip()


# ---- the recovery key: RAM copies, the acknowledgement on the slot ------------------------------------------
# The key is shown once. Its only copies live on tmpfs: the root copy (the helper proves the acknowledgement with it)
# and the page's copy (owned by the unprivileged page user, which displays it on the device screen). Whether a person
# has written the current key down is the `acked` field of the recovery slot in the key book, never a separate file
# (audit D-1, slice 2: a marker could disagree with the slot it described, and could be forged).

def page_key_path(cfg: VaultConfig) -> str:
    return os.path.join(cfg.run_dir, "recovery-key.page")


def door_path(cfg: VaultConfig) -> str:
    return os.path.join(cfg.run_dir, "door.json")


def tutor_tries_path(cfg: VaultConfig) -> str:
    return os.path.join(cfg.run_dir, "door-tutor-tries")


def _remove(path: str) -> None:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def _write_run_file(path: str, data: bytes, mode: int = 0o600, owner: str = "") -> None:
    """tmpfs only. A fresh file (a leftover temporary, or a symlink, is never reused), its mode set on the descriptor
    whatever the umask, then renamed into place."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    _remove(tmp)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, mode)
        os.write(fd, data)
    finally:
        os.close(fd)
    if owner:
        try:
            shutil.chown(tmp, user=owner, group=owner)
        except (PermissionError, LookupError, OSError):
            pass                         # unit tests run unprivileged; on a device this runs as root
    os.replace(tmp, path)


def _wipe(path: str) -> None:
    try:
        n = os.path.getsize(path)
        os.chmod(path, 0o600)
        with open(path, "r+b") as fh:
            fh.write(b"\0" * n)
            fh.flush()
            os.fsync(fh.fileno())
        os.unlink(path)
    except OSError:
        pass


def reveal_write(cfg: VaultConfig, key: Secret) -> None:
    """Put the recovery key where the one-time page shows it: tmpfs only, gone at a reboot or at the acknowledgement."""
    text = format_recovery_key(key).encode("ascii")
    _write_run_file(cfg.reveal_file, text)
    _write_run_file(page_key_path(cfg), text, mode=0o400, owner=cfg.page_user)


def reveal_clear(cfg: VaultConfig) -> None:
    _wipe(cfg.reveal_file)
    _wipe(page_key_path(cfg))


def read_page_key(cfg: VaultConfig) -> str:
    with open(page_key_path(cfg), encoding="ascii") as fh:
        return fh.read(200).strip()


def _ram_key(cfg: VaultConfig) -> Secret | None:
    try:
        with open(cfg.reveal_file, encoding="ascii") as fh:
            return parse_recovery_key(fh.read(200))
    except (OSError, ValueError):
        return None


def recovery_unshown(cfg: VaultConfig) -> bool:
    """True while a provisioned vault's recovery slot is not acknowledged in the key book. A book that cannot be read
    counts as unacknowledged: fail closed."""
    if not os.path.exists(cfg.book_path):
        return False
    try:
        return not S.load_book(cfg.book_path).of_kind("recovery")[0].acked
    except (OSError, ValueError, IndexError):
        return True


def _set_acked(cfg: VaultConfig) -> None:
    book = S.load_book(cfg.book_path)
    rec = book.of_kind("recovery")[0]
    if not rec.acked:
        rec.acked = True
        S.save_book(book, cfg.book_path)


def mark_recovery_shown(cfg: VaultConfig) -> None:
    """Record on the recovery slot that a person holds the current key: one atomic book write, so a power cut leaves
    the slot acknowledged or not. Used where the key was proven by other means (tests, provisioning tools); the
    device's own paths use acknowledge_recovery, which proves the key first."""
    with _lock(cfg, C.Runner()):
        _set_acked(cfg)


def acknowledge_recovery(cfg: VaultConfig, runner: C.Runner, key: Secret) -> bool:
    """The person confirmed the key. It is acknowledged only if it opens the recovery slot the key book lists now;
    otherwise nothing is written and the answer is False."""
    with _lock(cfg, runner):
        if not runner.dry_run and _reconcile(cfg, runner, None) != CLEAN:
            return False
        book = S.load_book(cfg.book_path)
        slot = book.of_kind("recovery")[0].index
        if not runner.dry_run:
            try:
                runner.run(S._open_test(cfg.container, slot, "k"), {"k": key})
            except C.StepFailed:
                return False
            _set_acked(cfg)
        return True


def _confirms(key: Secret, typed: str) -> bool:
    want = format_recovery_key(key).replace("-", "")[-4:]
    got = re.sub(r"[\s\-]", "", typed or "").upper()
    return len(got) == 4 and hmac.compare_digest(got, want)


def helper_ack(cfg: VaultConfig, runner: C.Runner, typed: str) -> bool:
    """The one-time page's confirmation, as root (the page's one helper command). The typed characters must be the
    last four of the key in RAM, and that key must open the recovery slot; then the slot is acknowledged in the key
    book, the volume is opened with that same key and mounted for the tutor, and the RAM copies are wiped. False
    changes nothing the page cannot show again."""
    with _lock(cfg, runner):
        key = _ram_key(cfg)
        if key is None:
            return False
        try:
            if not _confirms(key, typed) or not acknowledge_recovery(cfg, runner, key):
                return False
            if not is_open(cfg, runner):
                slot = S.load_book(cfg.book_path).of_kind("recovery")[0].index
                if not _open(runner, cfg, key, slot):
                    return False
            if not os.path.ismount(cfg.mountpoint):
                mount_and_bind(cfg, runner)
        finally:
            key.zero()
        reveal_clear(cfg)
        return True


OPENED, KEY_ISSUED = "opened", "key-issued"


def helper_unlock(cfg: VaultConfig, runner: C.Runner, text: str) -> str | None:
    """A passphrase or recovery key typed at the locked page, as root. None: it does not open. OPENED: the volume is
    open and mounted. KEY_ISSUED: it opened, but the recovery slot is not acknowledged, so the volume is closed again
    and a new recovery key is issued under the typed key (intent, add, prove, remove the old one) and put in RAM for
    the one-time page; the old, never acknowledged key no longer opens (audit D-1, transition 2)."""
    with _lock(cfg, runner):
        if not unlock_with_secret(cfg, runner, text):
            return None
        if recovery_unshown(cfg):
            close_all(cfg, runner)
            rec = rotate_recovery(cfg, runner, text)
            try:
                reveal_write(cfg, rec)
            finally:
                rec.zero()
            return KEY_ISSUED
        mount_and_bind(cfg, runner)
        return OPENED


# ---- the door: the one page on port 3000 while the tutor cannot run -------------------------------------------

SETUP_TEXT = ("This device has not been set up yet. Plug in exactly one FAT32 USB stick, which will become the school "
              "stick, and restart the device.")
STICK_TEXT = "Student data stays locked. Plug in the school's USB stick and restart the device."
TUTOR_TRIES = 3
DOOR_MODES = ("setup", "locked", "stick", "key", "fault", "tutor")


def _door(mode: str, message: str = "") -> dict:
    title = {"setup": "Set up this device", "stick": "Plug in the school stick", "fault": "This device needs help",
             "locked": "This device is locked", "key": "Write down the recovery key", "tutor": "Starting the tutor"}
    return {"mode": mode, "title": title[mode], "message": message}


def _fault(message: str) -> dict:
    return _door("fault", message if FAULT_HELP in message else message + "; " + FAULT_HELP)


def _stick_authority(cfg: VaultConfig, runner: C.Runner) -> Secret | None:
    try:
        key, _slot, kind = authority_secret(cfg, runner, None)
    except (VaultError, C.StepFailed, ValueError, OSError):
        return None
    if not kind.startswith("stick:"):
        key.zero()
        return None
    return key


def _locked_or_stick(cfg: VaultConfig) -> dict:
    try:
        has_pp = bool(S.load_book(cfg.book_path).of_kind("passphrase"))
    except (OSError, ValueError):
        return _fault("the key book is damaged")
    return _door("locked") if has_pp else _door("stick", STICK_TEXT)


def door_prepare(cfg: VaultConfig, runner: C.Runner) -> dict:
    """The door's root step, before its page is served (audit D-1, DS-1 (b)). The volume is closed first; then an
    interrupted change is resolved, a recovery key nobody acknowledged is re-issued under a plugged-in school stick,
    and exactly one page is chosen: setup, locked, stick, key, fault, or tutor (a stick opened an acknowledged volume).
    Total: anything unexpected is the fault page, never an exception and never nothing on port 3000."""
    try:
        with _lock(cfg, runner):
            close_all(cfg, runner)
            return _door_decide(cfg, runner)
    except IntentFault as e:
        return _fault(str(e))
    except Exception as e:  # noqa: BLE001  (the door must always serve a page)
        return _fault(f"the device could not prepare its start page ({type(e).__name__})")


def _door_decide(cfg: VaultConfig, runner: C.Runner) -> dict:
    if _reconcile(cfg, runner, None) == NEEDS_KEY:
        sk = _stick_authority(cfg, runner)
        if sk is None:
            return _locked_or_stick(cfg)          # the passphrase finishes it through the helper
        try:
            if _reconcile(cfg, runner, sk) != CLEAN:
                return _fault("an interrupted key change could not be finished")
        finally:
            sk.zero()
    if not os.path.exists(cfg.book_path):
        if os.path.exists(cfg.container):
            return _fault("the encrypted volume has no key book")
        return _door("setup", SETUP_TEXT)
    try:
        book = S.load_book(cfg.book_path)
    except (OSError, ValueError):
        return _fault("the key book is damaged")
    differ = S.drift(book, header_slot_ids(cfg, runner), _header_uuid(cfg, runner))
    if differ:
        return _fault("the key slots on the volume and the key book differ (" + "; ".join(differ) + ")")
    rec_slot = book.of_kind("recovery")[0]
    if not rec_slot.acked:
        key = _ram_key(cfg)
        if key is not None:
            try:
                runner.run(S._open_test(cfg.container, rec_slot.index, "k"), {"k": key})
                current = True
            except C.StepFailed:
                current = False
            finally:
                key.zero()
            if current and os.path.exists(page_key_path(cfg)):
                return _door("key")
            reveal_clear(cfg)
        sk = _stick_authority(cfg, runner)
        if sk is None:
            return _locked_or_stick(cfg)
        sk.zero()
        new = rotate_recovery(cfg, runner, None)  # authority: the plugged-in stick; the old key dies
        try:
            reveal_write(cfg, new)
        finally:
            new.zero()
        return _door("key")
    if _unlock_with_sticks(cfg, runner, 0, None):
        tries = _bump(tutor_tries_path(cfg))
        if tries > TUTOR_TRIES:
            close_all(cfg, runner)
            return _fault("the tutor did not start after the device unlocked")
        mount_and_bind(cfg, runner)
        return _door("tutor")
    return _locked_or_stick(cfg)


def _bump(path: str) -> int:
    try:
        with open(path, encoding="ascii") as fh:
            n = int(fh.read(20).strip() or 0)
    except (OSError, ValueError):
        n = 0
    _write_run_file(path, f"{n + 1}\n".encode("ascii"), mode=0o600)
    return n + 1


def write_door(cfg: VaultConfig, door: dict) -> None:
    """What the page (an unprivileged process) serves. Holds no secret: the key itself is in the page's key file."""
    _write_run_file(door_path(cfg), json.dumps(door).encode("utf-8"), mode=0o644)


def read_door(cfg: VaultConfig) -> dict:
    try:
        with open(door_path(cfg), encoding="utf-8") as fh:
            d = json.loads(fh.read(8192))
        if isinstance(d, dict) and d.get("mode") in DOOR_MODES and isinstance(d.get("message", ""), str):
            return d
    except (OSError, ValueError):
        pass
    return _fault("the device's start page was not prepared")


# ---- slot changes -----------------------------------------------------------------------------------

def apply_plan(cfg: VaultConfig, runner: C.Runner, new_book: S.SlotBook, steps, secrets: dict[str, Secret],
               kind: str = "change") -> None:
    """Write the intent record, run the steps, commit the new book, remove the record. If a step fails, the change
    is resolved at once by the same rule a later boot uses (an added slot is removed again); if even that fails,
    the record stays for the next boot."""
    if runner.dry_run:
        for st in steps:
            runner.run(st, secrets)
        return
    with open(cfg.book_path, encoding="utf-8") as fh:
        base_text = fh.read()
    base = S.SlotBook.from_json(base_text)
    added = sorted(new_book.indices() - base.indices())
    removed = sorted(base.indices() - new_book.indices())
    if len(added) > 1 or len(removed) > 1:
        raise VaultError("a key change may add one slot and remove one slot")
    intent = {"op": "slot-change", "kind": kind, "new_slot": added[0] if added else None,
              "old_slot": removed[0] if removed else None, "new_book": new_book.to_json(),
              "base_sha": _sha(base_text), "shown_before": base.of_kind("recovery")[0].acked, "started": S._now()}
    _write_intent(cfg, intent)
    try:
        for st in steps:
            runner.run(st, secrets)
    except BaseException:
        try:
            _resolve_slot_change(cfg, runner, intent, secrets.get("authority"))
        except Exception:  # noqa: BLE001
            pass
        raise
    S.save_book(new_book, cfg.book_path)
    _clear_intent(cfg)


def _header_slots(cfg: VaultConfig, runner: C.Runner) -> set[int]:
    return set() if runner.dry_run else header_slot_ids(cfg, runner)


def _begin_change(cfg: VaultConfig, runner: C.Runner, authority_text: str | None) -> tuple[Secret, int, str]:
    """Caller holds the lock. Resolve an interrupted change, prove the caller's key, and finish with that key what
    needed one."""
    if not runner.dry_run:
        _reconcile(cfg, runner, None)
    auth, slot, kind = authority_secret(cfg, runner, authority_text)
    try:
        if not runner.dry_run and _reconcile(cfg, runner, auth) != CLEAN:
            raise VaultError("an interrupted key change could not be finished")
    except BaseException:
        auth.zero()
        raise
    return auth, slot, kind


def authority_secret(cfg: VaultConfig, runner: C.Runner, text: str | None) -> tuple[Secret, int, str]:
    """Prove the caller holds a working key: a passphrase or recovery key typed in, or an attached stick.
    Returns (secret, slot, kind). Raises VaultError if nothing opens the volume."""
    book = S.load_book(cfg.book_path)
    if text:
        if looks_like_recovery_key(text):
            key, slot, kind = parse_recovery_key(text), book.of_kind("recovery")[0].index, "recovery"
        else:
            pp = book.of_kind("passphrase")
            if not pp:
                raise VaultError("no passphrase has been set yet")
            key, slot, kind = normalize_passphrase(text), pp[0].index, "passphrase"
        runner.run(S._open_test(cfg.container, slot, "k"), {"k": key}) if not runner.dry_run else None
        return key, slot, kind
    for dev in list_stick_devices(runner):
        sk = read_stick(cfg, runner, dev)
        if sk and book.stick_by_id(sk.stick_id):
            slot = book.stick_by_id(sk.stick_id).index
            if not runner.dry_run:
                runner.run(S._open_test(cfg.container, slot, "k"), {"k": sk.key})
            return sk.key, slot, "stick:" + sk.stick_id
    raise VaultError("plug in a school stick or type the passphrase")


def add_stick(cfg: VaultConfig, runner: C.Runner, authority_text: str | None, new_device: str, label: str,
              rng=os.urandom) -> str:
    with _lock(cfg, runner):
        auth, _slot, _kind = _begin_change(cfg, runner, authority_text)
        try:
            sk = new_stick_key(rng)
            book = S.load_book(cfg.book_path)
            new_book, steps = S.plan_add_stick(book, cfg.container, sk.stick_id, label, "authority", "new",
                                               header_slots=_header_slots(cfg, runner))
            write_stick(cfg, runner, new_device, sk)
            apply_plan(cfg, runner, new_book, steps, {"authority": auth, "new": sk.key}, kind="add-stick")
            sk.key.zero()
            return sk.stick_id
        finally:
            auth.zero()


def revoke_stick(cfg: VaultConfig, runner: C.Runner, authority_text: str | None, stick_id: str) -> None:
    with _lock(cfg, runner):
        auth, _slot, kind = _begin_change(cfg, runner, authority_text)
        try:
            book = S.load_book(cfg.book_path)
            new_book, steps = S.plan_revoke_stick(book, cfg.container, stick_id, "authority", kind == "stick:" + stick_id)
            apply_plan(cfg, runner, new_book, steps, {"authority": auth}, kind="revoke-stick")
        finally:
            auth.zero()


def set_passphrase(cfg: VaultConfig, runner: C.Runner, authority_text: str | None, new_text: str) -> None:
    from .keys import passphrase_problems
    problems = passphrase_problems(new_text)
    if problems:
        raise VaultError("choose a different passphrase: " + "; ".join(problems))
    with _lock(cfg, runner):
        auth, _slot, _kind = _begin_change(cfg, runner, authority_text)
        new = normalize_passphrase(new_text)
        try:
            book = S.load_book(cfg.book_path)
            new_book, steps = S.plan_set_passphrase(book, cfg.container, "authority", "new",
                                                    header_slots=_header_slots(cfg, runner))
            # the old passphrase slot is killed with the NEW key as authority (see plan), so supply both names
            apply_plan(cfg, runner, new_book, steps, {"authority": auth, "new": new}, kind="set-passphrase")
        finally:
            new.zero()
            auth.zero()


def rotate_recovery(cfg: VaultConfig, runner: C.Runner, authority_text: str | None) -> Secret:
    """Add the new key, prove it, remove the old one, intent first. The new recovery slot enters the key book
    unacknowledged in the same write that drops the old slot, so a cut anywhere leaves either the old slot with its
    acknowledgement or the new one without (audit D-1)."""
    with _lock(cfg, runner):
        auth, _slot, _kind = _begin_change(cfg, runner, authority_text)
        try:
            book = S.load_book(cfg.book_path)
            rec = new_recovery_key()
            new_book, steps = S.plan_rotate_recovery(book, cfg.container, "authority", "new",
                                                     header_slots=_header_slots(cfg, runner))
            try:
                apply_plan(cfg, runner, new_book, steps, {"authority": auth, "new": rec}, kind="rotate-recovery")
            except BaseException:
                rec.zero()
                raise
            return rec
        finally:
            auth.zero()


def retire(cfg: VaultConfig, runner: C.Runner, confirm_phrase: str) -> None:
    """Destroy every key slot: the data cannot be read again by anyone. Typed confirmation, then the header is erased."""
    if confirm_phrase.strip() != "ERASE THIS DEVICE":
        raise VaultError("type ERASE THIS DEVICE to confirm")
    try:
        close_all(cfg, runner)
    except C.StepFailed:
        pass
    runner.run(C.step_erase(cfg.container))
    for p in (cfg.book_path,):
        try:
            os.unlink(p)
        except OSError:
            pass


def status(cfg: VaultConfig, runner: C.Runner) -> dict:
    out = {"enabled": os.path.exists(cfg.flag_file), "provisioned": os.path.exists(cfg.book_path)}
    if not out["provisioned"]:
        return out
    book = S.load_book(cfg.book_path)
    out.update({"open": is_open(cfg, runner), "sticks": len(book.of_kind("stick")),
                "has_passphrase": bool(book.of_kind("passphrase")), "needs_passphrase": book.needs_passphrase(),
                "recovery_shown": bool(book.of_kind("recovery")[0].acked)})
    return out


# ---- factory starter key (owner's design, 2026-12-11) ---------------------------------------------------------------
# A shipped card has no USB stick at first boot. It provisions ITS OWN volume (fresh master key, made on the device,
# never in the image) whose passphrase slot holds the factory starter key, a creator-known value the image build put
# in cfg.starter_file (root, 0600). The card unlocks unattended with it, so until activation the encryption does not
# protect the card: the file holding the key sits on the same card. Activation adds the activator's passphrase, kills
# the starter slot (plan_set_passphrase: add new, prove, kill old), deletes the file, then issues a new recovery key
# that is shown once. After that the creator holds no key. The starter value is never logged or put on a command line.

def _read_starter(cfg: VaultConfig) -> str | None:
    try:
        with open(cfg.starter_file, encoding="utf-8") as fh:
            text = fh.read(512).strip()
    except OSError:
        return None
    return text or None


def starter_active(cfg: VaultConfig) -> bool:
    """True while the factory starter key file exists. A file that cannot be checked counts as active (fail closed:
    the warning banner shows rather than hides)."""
    try:
        os.stat(cfg.starter_file)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return True


def provision_starter(cfg: VaultConfig, runner: C.Runner, rng=os.urandom) -> None:
    """First boot of a shipped card with no stick: create this card's volume with the starter key in the passphrase
    slot. The provisioning recovery key is never shown; activation replaces it."""
    with _lock(cfg, runner):
        if not runner.dry_run:
            _reconcile(cfg, runner, None)
        if os.path.exists(cfg.book_path) or os.path.exists(cfg.container):
            raise VaultError("this device already has an encrypted volume")
        text = _read_starter(cfg)
        if not text:
            raise VaultError("no factory starter key on this card")
        starter = normalize_passphrase(text)
        if not runner.dry_run:
            # fail closed: the app is locked (red banner, console and chat shut) before any volume or data exists
            write_starter_state(cfg)
        vol_uuid = str(_uuid.UUID(bytes=rng(16), version=4))
        intent = {"op": "provision", "uuid": vol_uuid, "container": cfg.container, "started": S._now()}
        rec = new_recovery_key(rng)
        secrets_ = {"recovery": rec, "starter": starter}
        try:
            if not runner.dry_run:
                _write_intent(cfg, intent)
                os.makedirs(os.path.dirname(cfg.container), exist_ok=True)
            runner.run(C.step_allocate(cfg.container, cfg.size_mib))
            st = C.step_format(cfg.container, "recovery")
            runner.run(dataclasses.replace(st, argv=st.argv[:-1] + ("--uuid", vol_uuid, st.argv[-1])), secrets_)
            uuid = _luks_uuid(cfg, runner)
            if not runner.dry_run and uuid != vol_uuid:
                raise VaultError("the new volume did not take the id it was given")
            book = S.SlotBook(volume_uuid=uuid)
            # recovery slot 0: generated here and discarded, never displayed, so no unrecorded copy exists anywhere;
            # it is marked acknowledged so the unattended start is not held for a key nobody can write down.
            book.slots = [S.Slot(0, "recovery", "", "", S._now(), True), S.Slot(1, "passphrase", "", "", S._now())]
            S._must_be_sound(book)
            runner.run(S._add(cfg.container, 1, "recovery", "starter", "slow"), secrets_)
            runner.run(S._open_test(cfg.container, 1, "starter"), secrets_)
            runner.run(C.step_open(cfg.container, "starter", 1, cfg.mapper), secrets_)
            runner.run(C.step_mkfs(cfg.mapper))
            seal_targets(cfg, runner)
            mount_and_bind(cfg, runner)
            if not runner.dry_run:
                from . import config as _conf
                _conf.save_conf(cfg, os.environ.get("OKAE_VAULT_CONF", os.path.join(cfg.etc_dir, "vault.conf")))
                S.save_book(book, cfg.book_path)
                _clear_intent(cfg)
                os.chmod(cfg.starter_file, 0o600)
        except BaseException:
            if not runner.dry_run and not os.path.exists(cfg.book_path):
                try:
                    _rollback_provision(cfg, runner, intent)
                except Exception:  # noqa: BLE001
                    pass
            raise
        finally:
            rec.zero()
            starter.zero()


STARTER_STATE_TEXT = "factory starter key in use; replace it from the teacher console (okae-vault activate-starter)\n"


def write_starter_state(cfg: VaultConfig) -> None:
    """The flag the unprivileged app reads (no key in it): 0644 so the tutor can see it without root."""
    os.makedirs(os.path.dirname(cfg.starter_state_path) or ".", exist_ok=True)
    tmp = cfg.starter_state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(STARTER_STATE_TEXT)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, cfg.starter_state_path)


def stash_for_ack(cfg: VaultConfig, key: Secret) -> None:
    """Keep the new recovery key in RAM (tmpfs, root 0600) so helper_ack can prove the typed last four against it."""
    _write_run_file(cfg.reveal_file, format_recovery_key(key).encode("ascii"))


def unlock_with_starter(cfg: VaultConfig, runner: C.Runner) -> bool:
    """Unattended unlock with the factory starter key, while it exists. False once activation has removed it."""
    text = _read_starter(cfg)
    if not text:
        return False
    return unlock_with_secret(cfg, runner, text)


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").casefold().split())


def activate_starter(cfg: VaultConfig, runner: C.Runner, new_text: str) -> Secret:
    """Replace the factory starter key: the activator's passphrase in, the starter slot killed, the starter file
    deleted, then a new recovery key (returned, to be shown once; unacknowledged until confirmed)."""
    from .keys import passphrase_problems
    text = _read_starter(cfg)
    if not text:
        raise VaultError("this device is not using the factory starter key")
    if _fold(new_text) == _fold(text) or _fold(text) in _fold(new_text):
        raise VaultError("choose a passphrase that is not the factory starter key")
    problems = passphrase_problems(new_text)
    if problems:
        raise VaultError("choose a different passphrase: " + "; ".join(problems))
    set_passphrase(cfg, runner, text, new_text)     # add new, prove, kill the starter slot (one intent-logged change)
    if not runner.dry_run:
        try:
            with open(cfg.starter_file, "r+b") as fh:   # overwrite before unlinking (flash may keep old blocks)
                n = os.fstat(fh.fileno()).st_size
                fh.write(b"\0" * n)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError:
            pass
        os.remove(cfg.starter_file)
        try:
            os.remove(cfg.starter_state_path)        # the starter opens nothing now: the app may open
        except FileNotFoundError:
            pass
    return rotate_recovery(cfg, runner, new_text)
