"""Key material, slot rules and the state machine: pure logic, no devices."""
import json

import pytest

from okae_vault import keys as K
from okae_vault import slots as S
from okae_vault import state as ST

# ---- keys ----

def test_stick_file_round_trip_and_strictness():
    sk = K.new_stick_key()
    data = K.encode_stick_file(sk)
    back = K.parse_stick_file(data)
    assert back.stick_id == sk.stick_id and back.key.reveal() == sk.key.reveal()
    for bad in (b"", b"x" * 600, data + b"extra\n", data.replace(b"v1", b"v2"), data[:-3], b"\xff\xfe",
                data.replace(b"id=", b"ID=")):
        with pytest.raises(K.KeyError_):
            K.parse_stick_file(bad)


def test_secret_never_prints():
    s = K.Secret(b"topsecretbytes")
    assert "topsecret" not in repr(s) and "topsecret" not in str(s) and "topsecret" not in f"{s}"
    assert "topsecret" not in repr(K.new_stick_key())
    import pickle
    with pytest.raises(TypeError):
        pickle.dumps(s)
    s.zero()
    assert s.reveal() == b"\0" * len(s)


def test_recovery_key_round_trip_and_typo_detection():
    rec = K.new_recovery_key()
    text = K.format_recovery_key(rec)
    assert K.parse_recovery_key(text).reveal() == rec.reveal()
    assert K.parse_recovery_key(text.lower().replace("-", " ")).reveal() == rec.reveal()
    assert K.looks_like_recovery_key(text) and not K.looks_like_recovery_key("correct horse battery staple")
    flipped = text[:3] + ("A" if text[3] != "A" else "B") + text[4:]
    with pytest.raises(K.KeyError_):
        K.parse_recovery_key(flipped)
    with pytest.raises(K.KeyError_):
        K.parse_recovery_key(text[:-5])


def test_passphrase_normalisation_and_policy():
    assert K.normalize_passphrase("éclair longue").reveal() == K.normalize_passphrase("éclair longue").reveal()
    assert K.passphrase_problems("a longer passphrase here") == []
    assert K.passphrase_problems("short")
    assert K.passphrase_problems("aaaaaaaaaaaaaa")
    assert K.passphrase_problems(" leading space ok?")
    assert K.passphrase_problems(K.format_recovery_key(K.new_recovery_key()))
    with pytest.raises(K.KeyError_):
        K.normalize_passphrase("")


# ---- slots ----

def _book():
    return S.initial_book("uuid-1", "a" * 16)


def test_initial_book_is_sound_and_needs_a_passphrase():
    b = _book()
    assert S.validate(b) == [] and b.needs_passphrase()
    assert [s.kind for s in b.slots] == ["stick", "recovery"]


@pytest.mark.parametrize("mutate,expect", [
    (lambda b: b.slots.append(S.Slot(0, "stick", "b" * 16)), "share an index"),
    (lambda b: b.slots.remove(b.of_kind("recovery")[0]), "exactly one recovery"),
    (lambda b: b.slots.append(S.Slot(5, "recovery")), "exactly one recovery"),
    (lambda b: b.slots.append(S.Slot(99, "stick", "c" * 16)), "out of range"),
    (lambda b: b.slots.append(S.Slot(7, "weird")), "unknown slot kind"),
    (lambda b: b.slots.append(S.Slot(7, "stick", "a" * 16)), "unique"),
    (lambda b: b.slots.append(S.Slot(7, "passphrase", "x")), "only sticks carry an id"),
])
def test_validate_catches_each_broken_invariant(mutate, expect):
    b = _book()
    mutate(b)
    assert any(expect in p for p in S.validate(b)), S.validate(b)


def test_cannot_revoke_the_last_daily_key():
    b = _book()
    with pytest.raises(S.SlotError, match="no daily way in"):
        S.plan_revoke_stick(b, "/c", "a" * 16, "auth")


def test_revoke_with_a_passphrase_present_is_allowed_and_kills_the_right_slot():
    b = _book()
    b, _ = S.plan_set_passphrase(b, "/c", "auth", "new")
    nb, steps = S.plan_revoke_stick(b, "/c", "a" * 16, "auth")
    assert nb.stick_by_id("a" * 16) is None and nb.history[-1].ref == "a" * 16
    assert steps[-1].argv[-1] == "0" and steps[-1].argv[1] == "luksKillSlot"


def test_a_stick_cannot_remove_itself():
    b = _book()
    b, _ = S.plan_set_passphrase(b, "/c", "auth", "new")
    with pytest.raises(S.SlotError, match="cannot remove itself"):
        S.plan_revoke_stick(b, "/c", "a" * 16, "auth", authority_is_that_stick=True)


def test_every_replacement_adds_and_proves_before_it_kills():
    b = _book()
    b, steps = S.plan_set_passphrase(b, "/c", "auth", "p1")
    b2, steps2 = S.plan_set_passphrase(b, "/c", "auth", "p2")
    kinds = [s.argv[1] if s.argv[1] != "open" else "test" for s in steps2]
    assert kinds == ["luksAddKey", "test", "luksKillSlot"]
    b3, steps3 = S.plan_rotate_recovery(b2, "/c", "auth", "r2")
    assert [s.argv[1] if s.argv[1] != "open" else "test" for s in steps3] == ["luksAddKey", "test", "luksKillSlot"]
    # the old key is killed with the NEW key as authority: proof the new one works came first
    assert steps3[-1].secrets == ("r2",)


def test_stick_limit_and_duplicates():
    b = _book()
    for i in range(3):
        b, _ = S.plan_add_stick(b, "/c", f"{i:016x}", "s", "auth", "new")
    assert len(b.of_kind("stick")) == 4
    with pytest.raises(S.SlotError, match="at most"):
        S.plan_add_stick(b, "/c", "f" * 16, "s", "auth", "new")
    with pytest.raises(S.SlotError, match="already in use"):
        S.plan_add_stick(_book(), "/c", "a" * 16, "s", "auth", "new")


def test_fast_kdf_only_for_random_keys_slow_for_a_passphrase():
    b = _book()
    _, st = S.plan_set_passphrase(b, "/c", "auth", "new")
    assert "argon2id" in st[0].argv and "pbkdf2" not in st[0].argv
    _, st = S.plan_add_stick(b, "/c", "b" * 16, "s", "auth", "new")
    assert "pbkdf2" in st[0].argv


def test_drift_is_reported_never_repaired():
    b = _book()
    assert S.drift(b, {0, 1}) == []
    assert S.drift(b, {0}) == ["the book lists a key the volume does not have"]
    assert S.drift(b, {0, 1}, "other") == ["the book belongs to a different volume"]
    assert "does not list" in " ".join(S.drift(b, {0, 1, 2}))


def test_book_file_is_atomic_and_rejects_a_tampered_book(tmp_path):
    p = tmp_path / "vault.json"
    S.save_book(_book(), str(p))
    assert S.load_book(str(p)).volume_uuid == "uuid-1"
    assert not [f for f in tmp_path.iterdir() if f.name.startswith(".book-")]
    d = json.loads(p.read_text())
    d["slots"] = [s for s in d["slots"] if s["kind"] != "recovery"]
    p.write_text(json.dumps(d))
    with pytest.raises(S.SlotError):
        S.load_book(str(p))


# ---- state machine ----

def test_only_declared_transitions_exist():
    assert ST.next_state(ST.UNPROVISIONED, "provisioned") == ST.REVEAL
    assert ST.next_state(ST.LOCKED, "unlock_ok") == ST.UNLOCKED
    for st, ev in [(ST.UNLOCKED, "unlock_ok"), (ST.FAILED, "unlock_ok"), (ST.UNPROVISIONED, "unlock_ok"), (ST.REVEAL, "unlock_ok")]:
        with pytest.raises(ST.IllegalTransition):
            ST.next_state(st, ev)


def test_tutor_starts_only_on_a_standard_build_or_an_open_vault():
    assert [s for s in ST.STATES if ST.tutor_may_start(s)] == [ST.UNPROVISIONED, ST.UNLOCKED]
    assert not ST.tutor_may_start("anything else")


def test_a_failed_vault_cannot_be_unlocked_by_a_guess():
    for ev in ("unlock_ok", "recovery_acked", "provisioned"):
        with pytest.raises(ST.IllegalTransition):
            ST.next_state(ST.FAILED, ev)


# ---- rate limiter ----

def _rl(now):
    return ST.RateLimiter(ST.MemoryStore(), lambda: now[0])


def test_delays_start_after_four_free_tries_and_double():
    now = [1000.0]
    rl = _rl(now)
    ds = [rl.record_failure() for _ in range(8)]
    assert ds == [0, 0, 0, 0, 30, 60, 120, 240]
    assert ST.delay_for(40) == ST.MAX_DELAY


def test_lockout_is_independent_of_the_guess_and_expires():
    now = [1000.0]
    rl = _rl(now)
    for _ in range(5):
        rl.record_failure()
    ok, wait = rl.check()
    assert not ok and 29 <= wait <= 30
    now[0] += 31
    assert rl.check() == (True, 0)
    rl.record_success()
    assert rl.record_failure() == 0


def test_corrupt_counter_fails_closed_and_clock_rewind_is_bounded(tmp_path):
    p = tmp_path / "attempts.json"
    p.write_text("{not json")
    rl = ST.RateLimiter(ST.FileStore(str(p)), lambda: 5000.0)
    ok, wait = rl.check()
    assert not ok and 1 <= wait <= ST.BASE_DELAY   # a damaged counter must not reset the limit
    now = [10_000.0]
    rl2 = ST.RateLimiter(ST.MemoryStore(), lambda: now[0])
    for _ in range(12):
        rl2.record_failure()
    now[0] -= 10_000_000   # clock set far back
    ok, wait = rl2.check()
    assert not ok and wait <= ST.MAX_DELAY


def test_file_store_is_0600_and_persists(tmp_path):
    st = ST.FileStore(str(tmp_path / "d" / "a.json"))
    st.save({"failures": 3, "until": 0.0})
    assert oct((tmp_path / "d" / "a.json").stat().st_mode & 0o777) == "0o600"
    assert st.load() == {"failures": 3, "until": 0.0}


@pytest.mark.parametrize("weak", ["1234567890", "password12", "qwertyuiop", "0123456789", "iloveyou12",
                                  "abcdefghij", "schoolschool", "Password1234", "asdfghjkl123"])
def test_passphrase_policy_rejects_common_and_patterned(weak):
    assert K.passphrase_problems(weak), weak


@pytest.mark.parametrize("ok", ["a longer passphrase here", "copper lantern river stone", "Maple-harbor-9-violin"])
def test_passphrase_policy_accepts_real_passphrases(ok):
    assert K.passphrase_problems(ok) == [], ok
