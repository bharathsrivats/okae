# ruff: noqa: F811
# `box` is a pytest fixture imported from another test module and used as an argument by name; ruff reads that as a redefinition.
"""Audit D-V2 (referee F on D-V1, finding F1): a structurally wrong intent record, at any depth, and an intent file
the vault did not write itself, both give the fault state on every path that reads the record, never an uncaught
exception and never a slot change.

What the vault expects of the intent file it writes itself (ops._write_intent via ops._atomic_write):
  a regular file (not a symlink, FIFO, device or directory), owned by the user the vault runs as (root on the box),
  mode exactly 0600, at most 64 KiB, UTF-8 JSON with no duplicate keys at any depth.
Anything else is reported as a fault and left in place for a person.

The paths that read the record: ensure-ready (cli), unlock_with_secret, unlock_with_sticks, reconcile (and every
slot change, which starts with the same reconcile)."""
import json
import os
import signal
import stat

import pytest

from okae_vault import cli, ops
from okae_vault import slots as S
from tests.test_vault_intent_validation import (
    _book_text,
    _plant,
    _record,
    _sha,
    _stick_key_opens_slot_0,
    _with_extra_stick,  # noqa: F401  (box is a fixture)
    box,
)
from tests.test_vault_power_cut import P1


class _Hang(Exception):
    pass


@pytest.fixture
def alarm():
    """A read that blocks (a FIFO planted as the record) must fail the cell, not hang the run. Re-arms itself so
    every blocking path is interrupted, not only the first."""
    def on_alarm(*_a):
        signal.alarm(5)
        raise _Hang("a path blocked reading the intent record")
    old = signal.signal(signal.SIGALRM, on_alarm)
    signal.alarm(10)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, old)


def _faults_everywhere(cfg, fs, run, capsys, book_intact=True):
    """Every reading path reports the fault (IntentFault, or ensure-ready exit 1 with a message), no other exception
    escapes, no key slot changes, the book is not rewritten and the record stays."""
    slots_before = dict(fs.slots)
    book_before = _book_text(cfg)
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    msg = capsys.readouterr().err
    assert code == 1 and msg.strip(), "ensure-ready must refuse and say why: " + msg
    for attempt in (lambda: ops.unlock_with_secret(cfg, run, P1), lambda: ops.unlock_with_sticks(cfg, run),
                    lambda: ops.reconcile(cfg, run)):
        ops.close_all(cfg, run)
        with pytest.raises(ops.IntentFault):
            attempt()
        ops.close_all(cfg, run)
        assert fs.slots == slots_before, "a key slot changed"
        assert _book_text(cfg) == book_before, "the key book was rewritten"
        assert os.path.lexists(ops.intent_path(cfg)), "the record is evidence; it stays for a person"
    assert _stick_key_opens_slot_0(fs, run, cfg, fs.slots[0])
    if book_intact:
        os.unlink(ops.intent_path(cfg))
        ops.close_all(cfg, run)
        assert ops.unlock_with_sticks(cfg, run) is not None
        ops.close_all(cfg, run)
        assert fs.slots == slots_before


# ---- the planned book: valid JSON, wrong structure ----------------------------------------------------------

NON_BOOKS = ["[]", '"a string"', "5", "null", "true", "1e999", '{"slots": 5}', '{"slots": "ab"}', '{"slots": [5]}',
             '{"slots": [[]]}', '{"slots": [null]}', '{"slots": {"0": {}}}', '{"history": 5}', '{"history": [1]}',
             '{"version": [1]}', '{"version": "x"}', '{"version": {}}', '{"volume_uuid": {}, "slots": []}',
             "[" * 20000 + "]" * 20000]


@pytest.mark.parametrize("new_book", NON_BOOKS, ids=lambda b: b[:24])
def test_planned_book_that_is_not_a_book_object_is_a_fault(box, capsys, new_book):
    cfg, fs, run = box
    _plant(cfg, _record(cfg, new_slot=3, new_book=new_book))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_an_unhashable_stick_id_is_a_fault(box, capsys):
    cfg, fs, run = box
    book = json.loads(_with_extra_stick(cfg))
    book["slots"][-1]["ref"] = ["not", "a", "string"]
    _plant(cfg, _record(cfg, new_slot=3, new_book=json.dumps(book)))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_a_slot_field_of_the_wrong_type_is_a_fault(box, capsys):
    cfg, fs, run = box
    book = json.loads(_with_extra_stick(cfg))
    book["slots"][-1]["label"] = {"x": 1}
    _plant(cfg, _record(cfg, new_slot=3, new_book=json.dumps(book)))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_a_boolean_slot_index_is_a_fault(box, capsys):
    cfg, fs, run = box
    book = json.loads(_with_extra_stick(cfg))
    book["slots"][0]["index"] = False                              # False == 0 in Python; never a slot number
    _plant(cfg, _record(cfg, new_slot=3, new_book=json.dumps(book)))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_an_unknown_slot_field_is_a_fault(box, capsys):
    cfg, fs, run = box
    book = json.loads(_with_extra_stick(cfg))
    book["slots"][-1]["kill"] = 0
    _plant(cfg, _record(cfg, new_slot=3, new_book=json.dumps(book)))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_a_huge_slot_index_is_a_fault(box, capsys):
    cfg, fs, run = box
    book = json.loads(_with_extra_stick(cfg))
    book["slots"][-1]["index"] = 2 ** 80
    _plant(cfg, _record(cfg, new_slot=3, new_book=json.dumps(book)))
    _faults_everywhere(cfg, fs, run, capsys)


def test_planned_book_with_a_duplicate_key_is_a_fault(box, capsys):
    """Inside new_book: volume_uuid appears twice; json.loads would silently keep the last one."""
    cfg, fs, run = box
    good = json.loads(_with_extra_stick(cfg))
    body = json.dumps(good)
    dup = body[:-1] + ', "volume_uuid": ' + json.dumps(good["volume_uuid"]) + "}"
    _plant(cfg, _record(cfg, new_slot=3, new_book=dup))
    fs.slots[3] = b"z" * 32                                       # the honest 'added, never finished' header state
    _faults_everywhere(cfg, fs, run, capsys)


# ---- the record itself ----------------------------------------------------------------------------------------

def test_record_with_a_duplicate_key_is_a_fault(box, capsys):
    """Both values of 'kind' are legitimate; a record the vault wrote never has a key twice."""
    cfg, fs, run = box
    body = json.dumps(_record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)), sort_keys=True)
    _plant(cfg, body[:-1] + ', "kind": "add-stick"}')
    fs.slots[3] = b"z" * 32
    _faults_everywhere(cfg, fs, run, capsys)


@pytest.mark.parametrize("raw", ["[]", '"x"', "5", "null", "1e999", '{"op": ["slot-change"]}', '{"op": {}}',
                                 "﻿{}", '{"op": "slot-change", "new_slot": ' + "9" * 5000 + "}",
                                 "[" * 30000 + "]" * 30000, '{"a":' * 10000 + "1" + "}" * 10000],
                         ids=lambda r: r[:20])
def test_record_of_the_wrong_shape_is_a_fault(box, capsys, raw):
    cfg, fs, run = box
    _plant(cfg, raw)
    _faults_everywhere(cfg, fs, run, capsys)


@pytest.mark.parametrize("field,value", [("new_slot", 2 ** 64), ("new_slot", -(2 ** 64)), ("old_slot", 2 ** 1000),
                                         ("new_slot", float("nan")), ("base_sha", ["x"]), ("new_book", 5)])
def test_record_with_huge_or_wrong_typed_values_is_a_fault(box, capsys, field, value):
    cfg, fs, run = box
    rec = _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg))
    rec[field] = value
    _plant(cfg, json.dumps(rec, sort_keys=True))
    _faults_everywhere(cfg, fs, run, capsys)


# ---- the live (base) book: wrong structure, matching base_sha -------------------------------------------------

@pytest.mark.parametrize("live", ["[]", '"x"', '{"slots": 5}', '{"slots": [[]]}'])
def test_live_book_that_is_not_a_book_is_a_fault_not_a_crash(box, capsys, live):
    cfg, fs, run = box
    new_book = _with_extra_stick(cfg)
    with open(cfg.book_path, "w", encoding="utf-8") as fh:
        fh.write(live)
    _plant(cfg, _record(cfg, new_slot=3, new_book=new_book, base_sha=_sha(live)))
    _faults_everywhere(cfg, fs, run, capsys, book_intact=False)


# ---- the file: not one the vault wrote --------------------------------------------------------------------------

def _honest(cfg, fs):
    """An honest 'stick added, never finished' record: on its own it resolves by removing slot 3."""
    fs.slots[3] = b"z" * 32
    return json.dumps(_record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)), sort_keys=True)


def test_intent_that_is_a_symlink_is_a_fault(box, capsys, tmp_path):
    cfg, fs, run = box
    target = tmp_path / "elsewhere.json"
    target.write_text(_honest(cfg, fs))
    os.chmod(target, 0o600)
    os.makedirs(cfg.state_dir, exist_ok=True)
    os.symlink(str(target), ops.intent_path(cfg))
    _faults_everywhere(cfg, fs, run, capsys)
    assert 3 in fs.slots


@pytest.mark.parametrize("mode", [0o644, 0o666, 0o400, 0o000, 0o4600, 0o700])
def test_intent_with_an_unexpected_mode_is_a_fault(box, capsys, mode):
    cfg, fs, run = box
    path = _plant(cfg, _honest(cfg, fs))
    os.chmod(path, mode)
    try:
        _faults_everywhere(cfg, fs, run, capsys)
    finally:
        if os.path.exists(path):
            os.chmod(path, 0o600)
    assert 3 in fs.slots


def test_intent_owned_by_another_user_is_a_fault(box, capsys, monkeypatch):
    """No root in a unit test, so the vault is told it runs as a different user than the file's owner."""
    cfg, fs, run = box
    path = _plant(cfg, _honest(cfg, fs))
    owner = os.stat(path).st_uid
    monkeypatch.setattr(os, "geteuid", lambda: owner + 1)
    slots_before = dict(fs.slots)
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    assert code == 1 and capsys.readouterr().err.strip()
    for attempt in (lambda: ops.unlock_with_secret(cfg, run, P1), lambda: ops.unlock_with_sticks(cfg, run)):
        ops.close_all(cfg, run)
        with pytest.raises(ops.IntentFault):
            attempt()
        ops.close_all(cfg, run)
        assert fs.slots == slots_before
    assert 3 in fs.slots


def test_intent_that_is_a_fifo_is_a_fault_and_does_not_hang(box, capsys, alarm):
    cfg, fs, run = box
    os.makedirs(cfg.state_dir, exist_ok=True)
    os.mkfifo(ops.intent_path(cfg), 0o600)
    _faults_everywhere(cfg, fs, run, capsys)


def test_intent_that_is_a_directory_is_a_fault(box, capsys):
    cfg, fs, run = box
    os.makedirs(ops.intent_path(cfg), mode=0o700)
    slots_before = dict(fs.slots)
    code = cli.main(["ensure-ready"], cfg=cfg, runner=run)
    assert code == 1 and capsys.readouterr().err.strip()
    with pytest.raises(ops.IntentFault):
        ops.unlock_with_secret(cfg, run, P1)
    assert fs.slots == slots_before


def test_intent_larger_than_any_record_the_vault_writes_is_a_fault(box, capsys):
    cfg, fs, run = box
    body = json.dumps(_record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)), sort_keys=True)
    _plant(cfg, body + " " * 70000)                             # valid JSON past the 64 KiB read cap
    fs.slots[3] = b"z" * 32
    _faults_everywhere(cfg, fs, run, capsys)


# ---- guards: what the vault writes itself still resolves -------------------------------------------------------

def test_the_record_the_vault_writes_has_the_expected_mode_and_owner(box):
    cfg, fs, run = box
    ops._write_intent(cfg, _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)))
    st = os.lstat(ops.intent_path(cfg))
    assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == os.geteuid()


def test_a_stale_tmp_with_a_wide_mode_does_not_widen_the_record(box):
    """_atomic_write reuses intent.json.tmp; a leftover with mode 0666 must not give the record that mode."""
    cfg, fs, run = box
    tmp = ops.intent_path(cfg) + ".tmp"
    os.makedirs(cfg.state_dir, exist_ok=True)
    with open(tmp, "w") as fh:
        fh.write("x")
    os.chmod(tmp, 0o666)
    ops._write_intent(cfg, _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)))
    assert stat.S_IMODE(os.lstat(ops.intent_path(cfg)).st_mode) == 0o600


def test_an_honest_record_written_by_the_vault_still_resolves(box):
    cfg, fs, run = box
    fs.slots[3] = b"z" * 32
    ops._write_intent(cfg, _record(cfg, new_slot=3, new_book=_with_extra_stick(cfg)))
    ops.close_all(cfg, run)
    assert ops.unlock_with_secret(cfg, run, P1)
    ops.close_all(cfg, run)
    assert sorted(fs.slots) == [0, 1, 2] and not os.path.lexists(ops.intent_path(cfg))


def test_a_book_the_vault_wrote_still_loads(box):
    cfg, fs, run = box
    assert S.load_book(cfg.book_path).indices() == {0, 1, 2}
