"""Audit D-V1 (referee B on D-1, finding (e)): the intent record is checked against the key book and the LUKS header
before the resolver removes a key slot or rewrites the book.

Each test plants a forged or corrupt record on a provisioned box (stick in slot 0, recovery in slot 1, passphrase in
slot 2), then boots: ensure-ready, a typed-passphrase unlock and a stick unlock. Every one must leave every key slot
and the key book untouched, report a fault, and leave the live stick key able to open the volume. Removing the bad
record (what the person who set the box up does) must give back a working box."""
import hashlib
import json
import os

import pytest

from okae_vault import cli, ops
from okae_vault import commands as C
from okae_vault import slots as S
from okae_vault.keys import Secret
from tests.test_vault_power_cut import P1, STICK, _base_state, _volume_mounted


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    monkeypatch.setattr(os.path, "ismount", _volume_mounted)
    cfg, fs, run, _rec, _sid2 = _base_state(tmp_path)
    yield cfg, fs, run
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


@pytest.fixture
def box_no_passphrase(tmp_path, monkeypatch):
    monkeypatch.setenv("OKAE_VAULT_CONF", str(tmp_path / "etc" / "vault.conf"))
    monkeypatch.setattr(os.path, "ismount", _volume_mounted)
    cfg, fs, run, _rec, _sid2 = _base_state(tmp_path, with_passphrase=False)
    yield cfg, fs, run
    for root, dirs, _files in os.walk(tmp_path):
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), 0o700)
            except OSError:
                pass


def _book_text(cfg):
    with open(cfg.book_path, encoding="utf-8") as fh:
        return fh.read()


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _record(cfg, **over):
    """A well-formed slot-change record against the live book. Defaults describe nothing; tests override fields."""
    text = _book_text(cfg)
    d = {"op": "slot-change", "kind": "add-stick", "new_slot": None, "old_slot": None, "new_book": text,
         "base_sha": _sha(text), "shown_before": True, "started": "2026-11-21T00:00:00Z"}
    d.update(over)
    return d


def _with_extra_stick(cfg, index=3, stick_id="ffffffffffffffff"):
    book = S.load_book(cfg.book_path)
    book.slots.append(S.Slot(index, "stick", stick_id, "Spare", "2026-11-21T00:00:00Z"))
    return book.to_json()


def _without_slot(cfg, index):
    book = S.load_book(cfg.book_path)
    book.slots = [s for s in book.slots if s.index != index]
    return book.to_json()


def _plant(cfg, record):
    path = ops.intent_path(cfg)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = record if isinstance(record, (bytes, str)) else json.dumps(record, sort_keys=True)
    with open(path, "wb") as fh:
        fh.write(data.encode("utf-8") if isinstance(data, str) else data)
    os.chmod(path, 0o600)              # the mode the vault writes it with, so these cells test the content (D-V2)
    return path


def _stick_key(fs):
    return fs.slots[0]


def _stick_key_opens_slot_0(fs, run, cfg, key):
    """The live stick key, at the LUKS level: cryptsetup open --test-passphrase --key-slot 0."""
    try:
        run.run(S._open_test(cfg.container, 0, "k"), {"k": Secret(key)})
        return True
    except C.StepFailed:
        return False


def _boot_and_check(cfg, fs, run, capsys):
    """Boot with the record in place. Nothing may change; a fault must be reported; the stick key must still open
    the volume; once the record is removed the stick and the passphrase unlock."""
    slots_before = dict(fs.slots)
    book_before = _book_text(cfg)
    stick_key = _stick_key(fs)

    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    msg = capsys.readouterr().err
    assert code == 1 and msg.strip(), "ensure-ready must refuse and say why: " + msg
    assert fs.slots == slots_before, "ensure-ready touched a key slot"

    for attempt in (lambda: ops.unlock_with_secret(cfg, run, P1), lambda: ops.unlock_with_sticks(cfg, run)):
        ops.close_all(cfg, run)
        with pytest.raises(ops.IntentFault):
            attempt()
        ops.close_all(cfg, run)
        assert fs.slots == slots_before, "an unlock with a bad intent record removed a key slot"
        assert _book_text(cfg) == book_before, "an unlock with a bad intent record rewrote the key book"
        assert os.path.exists(ops.intent_path(cfg)), "the bad record is evidence; it stays for a person"

    assert fs.slots.get(0) == stick_key and _stick_key_opens_slot_0(fs, run, cfg, stick_key), \
        "the live stick key no longer opens the volume"

    os.unlink(ops.intent_path(cfg))                               # the person who set the box up removes the record
    ops.close_all(cfg, run)
    assert ops.unlock_with_sticks(cfg, run) is not None
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, P1)
    ops.close_all(cfg, run)
    assert fs.slots == slots_before and _book_text(cfg) == book_before


# ---- forged records that name a live slot as the one to remove ------------------------------------------------

def test_record_naming_the_stick_slot_as_new_is_refused(box, capsys):
    """Referee B's case: new_slot names the live stick slot; the resolver would remove it."""
    cfg, fs, run = box
    _plant(cfg, _record(cfg, new_slot=0, new_book=_with_extra_stick(cfg)))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_naming_the_typed_passphrase_slot_as_new_is_refused(box, capsys):
    cfg, fs, run = box
    book = S.load_book(cfg.book_path)
    book.slots = [s for s in book.slots if s.index != 2] + [S.Slot(3, "passphrase", "", "", "x")]
    _plant(cfg, _record(cfg, kind="set-passphrase", new_slot=2, old_slot=None, new_book=book.to_json()))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_naming_the_recovery_slot_as_new_is_refused(box, capsys):
    cfg, fs, run = box
    book = S.load_book(cfg.book_path)
    book.slots = [s for s in book.slots if s.index != 1] + [S.Slot(3, "recovery", "", "", "x")]
    _plant(cfg, _record(cfg, kind="rotate-recovery", new_slot=1, old_slot=None, new_book=book.to_json()))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_that_would_remove_the_last_stick_key_is_refused(box_no_passphrase, capsys):
    """No passphrase: the stick is the only daily key. A record naming it as an added slot would leave only the
    recovery key. Checked with the stick unlock (the only daily way in)."""
    cfg, fs, run = box_no_passphrase
    _plant(cfg, _record(cfg, kind="revoke-stick", new_slot=0, old_slot=None, new_book=_with_extra_stick(cfg)))
    slots_before, book_before = dict(fs.slots), _book_text(cfg)
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    assert code == 1 and capsys.readouterr().err.strip()
    ops.close_all(cfg, run)
    with pytest.raises(ops.IntentFault):
        ops.unlock_with_sticks(cfg, run)
    ops.close_all(cfg, run)
    assert fs.slots == slots_before and _book_text(cfg) == book_before
    os.unlink(ops.intent_path(cfg))
    assert ops.unlock_with_sticks(cfg, run) is not None


def test_record_whose_old_slot_is_absent_rewrites_no_book(box, capsys):
    """old_slot names a slot the header never had, so the resolver reads 'old already killed' and would save a
    forged planned book that drops the stick."""
    cfg, fs, run = box
    _plant(cfg, _record(cfg, kind="revoke-stick", new_slot=None, old_slot=5, new_book=_without_slot(cfg, 0)))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_whose_slots_do_not_match_its_planned_book_is_refused(box, capsys):
    """new_slot 3 is free, but the planned book also drops the stick: not one of the legitimate transitions."""
    cfg, fs, run = box
    book = S.load_book(cfg.book_path)
    book.slots = [s for s in book.slots if s.index != 0] + [S.Slot(3, "stick", "eeeeeeeeeeeeeeee", "x", "x")]
    _plant(cfg, _record(cfg, new_slot=3, old_slot=None, new_book=book.to_json()))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_with_an_unknown_kind_is_refused(box, capsys):
    cfg, fs, run = box
    _plant(cfg, _record(cfg, kind="provision-all", new_slot=3, new_book=_with_extra_stick(cfg)))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_whose_kind_does_not_match_the_slot_it_adds_is_refused(box, capsys):
    """kind says rotate-recovery, but the planned book adds a stick and removes nothing."""
    cfg, fs, run = box
    _plant(cfg, _record(cfg, kind="rotate-recovery", new_slot=3, new_book=_with_extra_stick(cfg)))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_for_a_different_volume_is_refused(box, capsys):
    cfg, fs, run = box
    book = S.SlotBook.from_json(_with_extra_stick(cfg))
    book.volume_uuid = "99999999-0000-0000-0000-000000000000"
    _plant(cfg, _record(cfg, new_slot=3, new_book=book.to_json()))
    _boot_and_check(cfg, fs, run, capsys)


def test_record_with_header_slots_outside_base_and_plan_is_refused(box, capsys):
    """The header holds a slot (4) neither the base book nor the plan names: the record does not describe this
    device, so nothing is removed even though slot 3 (the record's new slot) is present."""
    cfg, fs, run = box
    fs.slots[3] = b"x" * 32
    fs.slots[4] = b"y" * 32
    _plant(cfg, _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)))
    _boot_and_check_extra(cfg, fs, run, capsys)


def _boot_and_check_extra(cfg, fs, run, capsys):
    slots_before = dict(fs.slots)
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    assert code == 1 and capsys.readouterr().err.strip()
    ops.close_all(cfg, run)
    with pytest.raises(ops.IntentFault):
        ops.unlock_with_secret(cfg, run, P1)
    ops.close_all(cfg, run)
    assert fs.slots == slots_before
    assert _stick_key_opens_slot_0(fs, run, cfg, fs.slots[0])


# ---- corrupt records -----------------------------------------------------------------------------------------

def test_record_with_an_extra_field_is_refused(box, capsys):
    cfg, fs, run = box
    _plant(cfg, _record(cfg, new_slot=0, new_book=_with_extra_stick(cfg), kill_also=[0, 2]))
    _boot_and_check(cfg, fs, run, capsys)


@pytest.mark.parametrize("field", ["kind", "new_slot", "old_slot", "new_book", "base_sha", "shown_before", "started"])
def test_record_with_a_missing_field_is_refused(box, capsys, field):
    cfg, fs, run = box
    rec = _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg))
    del rec[field]
    _plant(cfg, rec)
    _boot_and_check(cfg, fs, run, capsys)


@pytest.mark.parametrize("field,value", [("new_slot", "0"), ("new_slot", True), ("new_slot", 0.0), ("old_slot", [0]),
                                         ("shown_before", "yes"), ("kind", 1), ("new_book", {"slots": []}),
                                         ("base_sha", None), ("started", 5), ("new_slot", -1), ("new_slot", 99)])
def test_record_with_a_wrong_type_is_refused(box, capsys, field, value):
    cfg, fs, run = box
    rec = _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg))
    rec[field] = value
    _plant(cfg, rec)
    _boot_and_check(cfg, fs, run, capsys)


def test_truncated_record_is_refused(box, capsys):
    cfg, fs, run = box
    full = json.dumps(_record(cfg, new_slot=0, new_book=_with_extra_stick(cfg)), sort_keys=True)
    _plant(cfg, full[: len(full) // 2])
    _boot_and_check(cfg, fs, run, capsys)


def test_record_whose_planned_book_is_not_a_book_is_refused(box, capsys):
    cfg, fs, run = box
    _plant(cfg, _record(cfg, new_slot=3, new_book='{"slots": [{"index": 3}]}'))
    _boot_and_check(cfg, fs, run, capsys)


def test_stale_record_from_an_earlier_book_generation_is_refused(box, capsys):
    """A record written against the book before the passphrase was set, naming the passphrase slot as its new slot."""
    cfg, fs, run = box
    older = _without_slot(cfg, 2)
    _plant(cfg, _record(cfg, kind="set-passphrase", new_slot=2, new_book=_book_text(cfg), base_sha=_sha(older)))
    # the planned book equals the live book: the honest 'committed, clear the record' case, which is harmless
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    capsys.readouterr()
    assert fs.slots.get(0) and 2 in fs.slots
    # a stale record whose plan is NOT the live book must fault and touch nothing
    _plant(cfg, _record(cfg, kind="add-stick", new_slot=2, new_book=_with_extra_stick(cfg, index=2 + 1),
                        base_sha=_sha(older)))
    _boot_and_check(cfg, fs, run, capsys)
    assert code in (0, 1)


def test_provision_record_with_an_extra_field_or_other_container_is_refused(box, capsys):
    cfg, fs, run = box
    for rec in ({"op": "provision", "uuid": fs.uuid, "container": cfg.container, "started": "x", "wipe": True},
                {"op": "provision", "uuid": fs.uuid, "container": "/dev/sda", "started": "x"}):
        _plant(cfg, rec)
        _boot_and_check(cfg, fs, run, capsys)


# ---- the honest records still resolve (guard against a fix that refuses everything) ------------------------------

def test_an_honest_add_stick_record_cut_after_the_add_still_resolves(box, capsys):
    """The record apply_plan writes, with the new slot in the header: the resolver removes slot 3 and nothing else."""
    cfg, fs, run = box
    fs.slots[3] = b"z" * 32
    _plant(cfg, _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)))
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, P1)
    ops.close_all(cfg, run)
    assert sorted(fs.slots) == [0, 1, 2] and not os.path.exists(ops.intent_path(cfg))
