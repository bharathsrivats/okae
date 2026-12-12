"""Key slot bookkeeping and the rules that keep a device openable.

The slot book is a small JSON file kept OUTSIDE the volume (it holds no secret: slot numbers, kinds, stick ids).
The LUKS header is the truth about which keys open the volume; the book is checked against it and any
mismatch is reported as drift, never silently repaired.

Every change that replaces a key is ADD, then TEST the new key opens the volume, then KILL the old slot.
A step that fails part way therefore leaves the old key working. `plan_*` functions are pure: they return the
new book and the ordered steps; commands.py runs the steps.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field

from . import MAX_SLOTS, MAX_STICKS

KINDS = ("stick", "passphrase", "recovery")


class SlotError(ValueError):
    """A change was refused. The message is safe to show to a teacher."""


@dataclass
class Slot:
    index: int
    kind: str
    ref: str = ""          # stick_id for a stick, empty otherwise
    label: str = ""        # a name the teacher gave the stick, never a secret
    created: str = ""
    acked: bool = False    # recovery slot only: a person confirmed they wrote this key down (audit D-1). A new
                           # recovery slot is born False in the same book write that drops the old one.


@dataclass
class Revoked:
    kind: str
    ref: str
    revoked: str


@dataclass
class SlotBook:
    volume_uuid: str = ""
    slots: list[Slot] = field(default_factory=list)
    history: list[Revoked] = field(default_factory=list)
    version: int = 1

    # ---- queries ----
    def of_kind(self, kind: str) -> list[Slot]:
        return [s for s in self.slots if s.kind == kind]

    def stick_by_id(self, stick_id: str) -> Slot | None:
        for s in self.of_kind("stick"):
            if s.ref == stick_id:
                return s
        return None

    def indices(self) -> set[int]:
        return {s.index for s in self.slots}

    def free_index(self, also_used=()) -> int:
        """The lowest index neither the book nor `also_used` (the LUKS header's slots) holds. A slot added before a
        power cut is in the header but not the book; it must never be chosen again (audit D-1, probes B, E, F)."""
        used = self.indices() | set(also_used)
        for i in range(MAX_SLOTS):
            if i not in used:
                return i
        raise SlotError("the volume has no free key slot")

    def daily(self) -> list[Slot]:
        return [s for s in self.slots if s.kind in ("stick", "passphrase")]

    def needs_passphrase(self) -> bool:
        return not self.of_kind("passphrase")

    # ---- persistence ----
    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1, sort_keys=True) + "\n"

    @classmethod
    def from_json(cls, text: str) -> SlotBook:
        """Any structurally wrong input, at any depth, is a SlotError (a ValueError), never another exception: the
        boot resolver reads planned books out of an intent record that may be forged or corrupt (audit D-V2)."""
        d = loads_strict(text)
        if not isinstance(d, dict):
            raise SlotError("the slot book is not an object")
        vu, ver = d.get("volume_uuid", ""), d.get("version", 1)
        slots, hist = d.get("slots", []), d.get("history", [])
        if not isinstance(vu, str) or type(ver) is not int or not isinstance(slots, list) or not isinstance(hist, list):
            raise SlotError("the slot book has a field of the wrong type")
        book = cls(volume_uuid=vu, version=ver)
        book.slots = [_slot_of(s) for s in slots]
        book.history = [_revoked_of(h) for h in hist]
        problems = validate(book)
        if problems:
            raise SlotError("slot book is inconsistent: " + "; ".join(problems))
        return book


def _no_duplicate_keys(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise SlotError("a key appears twice")
        d[k] = v
    return d


def loads_strict(text) -> object:
    """json.loads that refuses a key given twice at any depth and turns deep nesting into a SlotError."""
    if not isinstance(text, str):
        raise SlotError("not text")
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except RecursionError:
        raise SlotError("nested too deeply")


_SLOT_FIELDS = frozenset({"index", "kind", "ref", "label", "created", "acked"})
_REVOKED_FIELDS = frozenset({"kind", "ref", "revoked"})


def _slot_of(s) -> Slot:
    if (not isinstance(s, dict) or not {"index", "kind"} <= set(s) <= _SLOT_FIELDS or type(s["index"]) is not int
            or type(s.get("acked", False)) is not bool
            or not all(isinstance(s[k], str) for k in s if k not in ("index", "acked"))):
        raise SlotError("a slot entry has the wrong shape")
    return Slot(**s)


def _revoked_of(h) -> Revoked:
    if not isinstance(h, dict) or set(h) != _REVOKED_FIELDS or not all(isinstance(v, str) for v in h.values()):
        raise SlotError("a history entry has the wrong shape")
    return Revoked(**h)


def validate(book: SlotBook) -> list[str]:
    """Invariants. An empty list means the book is sound."""
    out = []
    idx = [s.index for s in book.slots]
    if len(idx) != len(set(idx)):
        out.append("two slots share an index")
    if any((not isinstance(i, int)) or i < 0 or i >= MAX_SLOTS for i in idx):
        out.append("a slot index is out of range")
    if any(s.kind not in KINDS for s in book.slots):
        out.append("unknown slot kind")
    if len(book.of_kind("recovery")) != 1:
        out.append("there must be exactly one recovery slot")
    if len(book.of_kind("passphrase")) > 1:
        out.append("there can be only one passphrase slot")
    sticks = book.of_kind("stick")
    if len(sticks) > MAX_STICKS:
        out.append("too many sticks")
    refs = [s.ref for s in sticks]
    if len(refs) != len(set(refs)) or any(not r for r in refs):
        out.append("stick ids must be present and unique")
    if any(s.kind != "stick" and s.ref for s in book.slots):
        out.append("only sticks carry an id")
    if any(s.kind != "recovery" and s.acked for s in book.slots):
        out.append("only the recovery slot is acknowledged")
    if not book.daily():
        out.append("there must be at least one stick or passphrase")
    return out


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---- steps ----------------------------------------------------------------------------------------
# A Step is data. `argv` may contain {fd:NAME} placeholders; commands.py replaces each with /dev/fd/N of a pipe
# carrying the named secret. Nothing secret ever appears in argv.

@dataclass(frozen=True)
class Step:
    purpose: str
    argv: tuple
    secrets: tuple = ()          # names of secrets this step needs, in placeholder order
    destructive: bool = False


def _open_test(container: str, slot: int, secret: str) -> Step:
    return Step(f"check that the key in slot {slot} opens the volume",
                ("cryptsetup", "open", "--test-passphrase", "--type", "luks2", "--key-slot", str(slot),
                 "--key-file", f"{{fd:{secret}}}", container), (secret,))


def _add(container: str, slot: int, authority: str, new: str, kdf: str) -> Step:
    argv = ["cryptsetup", "luksAddKey", "--batch-mode", "--key-slot", str(slot), "--key-file", f"{{fd:{authority}}}"]
    if kdf == "fast":     # keys that are 256 or more random bits need no slow key derivation
        argv += ["--pbkdf", "pbkdf2", "--pbkdf-force-iterations", "1000", "--hash", "sha256"]
    else:                 # a human-chosen passphrase gets a memory-hard derivation
        argv += ["--pbkdf", "argon2id", "--pbkdf-memory", "262144"]
    argv += [container, f"{{fd:{new}}}"]
    return Step(f"add the key for slot {slot}", tuple(argv), (authority, new))


def _kill(container: str, slot: int, authority: str) -> Step:
    return Step(f"remove the key in slot {slot}",
                ("cryptsetup", "luksKillSlot", "--batch-mode", "--key-file", f"{{fd:{authority}}}", container, str(slot)),
                (authority,), destructive=True)


def _copy(book: SlotBook) -> SlotBook:
    return SlotBook.from_json(book.to_json()) if book.slots else SlotBook(volume_uuid=book.volume_uuid)


def plan_add_stick(book: SlotBook, container: str, stick_id: str, label: str, authority: str,
                   new_secret: str, authority_slot: int | None = None, header_slots=()) -> tuple[SlotBook, list[Step]]:
    if book.stick_by_id(stick_id):
        raise SlotError("that stick is already in use")
    if len(book.of_kind("stick")) >= MAX_STICKS:
        raise SlotError(f"at most {MAX_STICKS} sticks can be kept; remove one first")
    new = _copy(book)
    slot = new.free_index(header_slots)
    new.slots.append(Slot(slot, "stick", stick_id, label[:40], _now()))
    _must_be_sound(new)
    return new, [_add(container, slot, authority, new_secret, "fast"), _open_test(container, slot, new_secret)]


def plan_revoke_stick(book: SlotBook, container: str, stick_id: str, authority: str,
                      authority_is_that_stick: bool = False) -> tuple[SlotBook, list[Step]]:
    target = book.stick_by_id(stick_id)
    if not target:
        raise SlotError("that stick is not one of this device's sticks")
    if authority_is_that_stick:
        raise SlotError("a stick cannot remove itself; use the passphrase or another stick")
    new = _copy(book)
    new.slots = [s for s in new.slots if s.index != target.index]
    new.history.append(Revoked("stick", stick_id, _now()))
    problems = validate(new)
    if problems:
        raise SlotError("this would leave the device with no daily way in (a stick or a passphrase)")
    return new, [_kill(container, target.index, authority)]


def plan_set_passphrase(book: SlotBook, container: str, authority: str, new_secret: str, header_slots=()
                        ) -> tuple[SlotBook, list[Step]]:
    """Set the first passphrase, or change it. Change = add new, test, kill old."""
    new = _copy(book)
    old = new.of_kind("passphrase")
    slot = new.free_index(header_slots)
    steps = [_add(container, slot, authority, new_secret, "slow"), _open_test(container, slot, new_secret)]
    if old:
        steps.append(_kill(container, old[0].index, new_secret))
        new.slots = [s for s in new.slots if s.index != old[0].index]
        new.history.append(Revoked("passphrase", "", _now()))
    new.slots.append(Slot(slot, "passphrase", "", "", _now()))
    _must_be_sound(new)
    return new, steps


def plan_rotate_recovery(book: SlotBook, container: str, authority: str, new_secret: str, header_slots=()
                         ) -> tuple[SlotBook, list[Step]]:
    """New recovery key; the old one stops working only after the new one is proven."""
    new = _copy(book)
    old = new.of_kind("recovery")[0]
    slot = new.free_index(header_slots)
    steps = [_add(container, slot, authority, new_secret, "fast"), _open_test(container, slot, new_secret),
             _kill(container, old.index, new_secret)]
    new.slots = [s for s in new.slots if s.index != old.index]
    new.slots.append(Slot(slot, "recovery", "", "", _now()))
    new.history.append(Revoked("recovery", "", _now()))
    _must_be_sound(new)
    return new, steps


def _must_be_sound(book: SlotBook) -> None:
    problems = validate(book)
    if problems:
        raise SlotError("; ".join(problems))


def initial_book(volume_uuid: str, stick_id: str, label: str = "School stick 1") -> SlotBook:
    """The book at provisioning: slot 0 = first stick, slot 1 = recovery. The passphrase is added later."""
    book = SlotBook(volume_uuid=volume_uuid)
    book.slots = [Slot(0, "stick", stick_id, label, _now()), Slot(1, "recovery", "", "", _now())]
    _must_be_sound(book)
    return book


# ---- drift ----------------------------------------------------------------------------------------

def drift(book: SlotBook, header_slot_ids: set[int], header_uuid: str | None = None) -> list[str]:
    """Compare the book with the LUKS header. Returns human-readable differences; empty means in step."""
    out = []
    mine = book.indices()
    if mine - header_slot_ids:
        out.append("the book lists a key the volume does not have")
    if header_slot_ids - mine:
        out.append("the volume has a key the book does not list")
    if header_uuid and book.volume_uuid and header_uuid != book.volume_uuid:
        out.append("the book belongs to a different volume")
    return out


# ---- atomic file write -----------------------------------------------------------------------------

def save_book(book: SlotBook, path: str) -> None:
    _must_be_sound(book)
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".book-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(book.to_json())
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    fsync_dir(d)


def fsync_dir(d: str) -> None:
    """A rename is durable only once its directory is synced: without this a power cut can bring back the old file."""
    dfd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def load_book(path: str) -> SlotBook:
    with open(path, encoding="utf-8") as fh:
        return SlotBook.from_json(fh.read())
