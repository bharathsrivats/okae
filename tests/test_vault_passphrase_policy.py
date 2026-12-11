"""D-2: the policy for a NEW passphrase (Box 3 vault and the backup export button). One source of truth,
okae_vault/passphrase_policy.py; okae_vault.keys re-exports it with the recovery-key check added."""
import pytest

from okae_vault import keys as K

BYPASSES = [
    # referee bypasses of the first attempt: substitutions and affixes around a common word, repeats
    "P@ssw0rd!!", "p@ssw0rd123", "okaeokae12", "Summer2024!", "tiger12345",
    # same families, other spellings
    "Welcome@123", "Qwerty123!", "1qaz2wsx3edc", "Silver2023", "Iloveyou!!", "!!Password1", "Adm1n12345",
    "Pa55word99", "Monkey12345", "Cricket@2024", "Diamond123", "Teacher@123", "p a s s w o r d 1",
    "S3cret!2024", "Dragon_2023", "Crystal@1", "Football#1", "zxcvbnm123", "ab12345678",
    # the auditor's original list
    "1234567890", "password12", "qwertyuiop", "0123456789", "iloveyou12", "abcdefghij", "schoolschool",
    "Password1234", "asdfghjkl123",
]

GOOD = [
    "tuvwxyz river song",            # a 7-letter alphabet run inside a long passphrase is fine
    "a longer passphrase here", "copper lantern river stone", "Maple-harbor-9-violin",
    "qwerty is not my password today",   # common words inside a long sentence are fine
    "purple tiger eats 12 mangoes", "bicycle under the neem tree", "Granite!Owl7Velvet",
]


@pytest.mark.parametrize("weak", BYPASSES)
def test_weak_passphrases_are_rejected(weak):
    assert K.passphrase_problems(weak), weak


@pytest.mark.parametrize("ok", GOOD)
def test_real_passphrases_are_accepted(ok):
    assert K.passphrase_problems(ok) == [], (ok, K.passphrase_problems(ok))


def test_short_values_get_the_length_message_first():
    probs = K.passphrase_problems("abc")
    assert probs and "at least" in probs[0]


def test_reason_names_what_is_wrong():
    assert any("common" in p for p in K.passphrase_problems("P@ssw0rd!!"))
    assert any("run" in p for p in K.passphrase_problems("qwertyuiop"))
    assert any("repeat" in p for p in K.passphrase_problems("okaeokae12"))


def test_export_route_refuses_a_weak_passphrase_before_any_export_runs(client, app_ctx, monkeypatch):
    """The teacher's backup passphrase (main.py backup export) uses the same policy and the same floor as the vault."""
    import subprocess

    from app.models.database import get_db

    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES ('pp_teacher', 'x', 'admin', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name='pp_teacher'").fetchone()[0]
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_pp")
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: ran.append(a) or (_ for _ in ()).throw(AssertionError("export ran")))
    for weak in ("Summer2024!", "P@ssw0rd!!"):
        r = client.post("/api/admin/backup/export", json={"passphrase": weak}, headers={"X-CSRF-Token": "tok_pp"})
        assert r.status_code == 400, (weak, r.status_code)
        assert "guess" in r.get_json()["error"].lower()
    r = client.post("/api/admin/backup/export", json={"passphrase": "short"}, headers={"X-CSRF-Token": "tok_pp"})
    assert r.status_code == 400 and "10 characters" in r.get_json()["error"]
    assert ran == []


def test_policy_module_is_standard_library_only_and_imports_no_sibling():
    """It is the one module the application may import from okae_vault; it must not pull in the root helper."""
    import ast
    import sys
    from pathlib import Path
    src = Path(__file__).resolve().parent.parent / "okae_vault" / "passphrase_policy.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative imports"
            if node.module == "okae_vault.wordlist":     # the one sibling: data only, it imports nothing
                assert [a.name for a in node.names] == ["WORDS"]
                continue
            mods.add((node.module or "").split(".")[0])
    assert mods <= set(sys.stdlib_module_names) | {"__future__"}, mods
    wl = ast.parse((src.parent / "wordlist.py").read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(wl) if isinstance(n, (ast.Import, ast.ImportFrom))]


def test_keys_reexports_the_policy_and_holds_no_copy():
    from okae_vault import passphrase_policy as P
    assert K.PASSPHRASE_MIN_CHARS is P.PASSPHRASE_MIN_CHARS and K.PASSPHRASE_MAX_BYTES is P.PASSPHRASE_MAX_BYTES
    assert len(P.COMMON_WORDS) >= 300
    import inspect
    assert "COMMON_WORDS" not in inspect.getsource(K).replace("P.COMMON_WORDS", "")


# ---- D-2 levers 2 and 3 (DEEP_SOLVE_DS1.md section c, as corrected by the hostile review) -------------------------
import math
import random
import secrets

from okae_vault import passphrase_policy as P
from okae_vault.wordlist import WORDS

REFEREE_2 = ["Examples2025", "Company@123", "Zibble2024!", "Zorbtan@123", "Zorvo1900!", "1qazxsw2!!", "zaq1xsw2cde3"]
REFEREE_1 = ["P@ssw0rd!!", "p@ssw0rd123", "okaeokae12", "Summer2024!", "tiger12345"]
STRONG = GOOD + ["a good long passphrase", "first long passphrase", "second long passphrase", "another long passphrase"]


def _one_or_two_word_values(n: int, seed: int = 20261121) -> list[str]:
    """Invented one- or two-word values with the decoration people add (stand-ins for names no list knows)."""
    rnd = random.Random(seed)
    cons, vow = "bcdfghjklmnprstvwyz", "aeiou"

    def word():
        return "".join(rnd.choice(cons) + rnd.choice(vow) + (rnd.choice(cons) if rnd.random() < .4 else "")
                       for _ in range(rnd.randint(2, 4)))
    leet = {"a": "@4", "e": "3", "i": "1!", "o": "0", "s": "$5", "t": "7"}

    def sub(w):
        return "".join(rnd.choice(leet[c]) if c in leet and rnd.random() < .35 else c for c in w)

    def deco():
        return (rnd.choice(["", "1", "12", "123", "1234", "12345678", str(rnd.randint(1950, 2026)), str(rnd.randint(0, 99))])
                + rnd.choice(["", "!", "@", "#", "!!", "@123", "$", "*"]))
    out = []
    for _ in range(n):
        ws = [word() for _ in range(rnd.choice((1, 1, 2)))]
        ws = [rnd.choice((w, w.capitalize(), w.upper(), sub(w), sub(w).capitalize())) for w in ws]
        sep = rnd.choice(["", "", " ", "-", "_", "@", "2024"])
        out.append(rnd.choice(["", "", "!", "1"]) + sep.join(ws) + deco())
    return out


def test_referee_bypasses_stay_refused():
    accepted = [v for v in REFEREE_2 + REFEREE_1 + BYPASSES if not K.passphrase_problems(v)]
    assert accepted == [], accepted


def test_one_or_two_words_with_any_decoration_are_refused():
    values = [v for v in _one_or_two_word_values(3000) if len(v) >= 10]
    accepted = [v for v in values if not K.passphrase_problems(v)]
    assert len(values) > 2000 and accepted == [], (len(accepted), accepted[:8])


def test_three_words_need_sixteen_characters_and_words_need_three_letters():
    for weak in ("Owl7Cat!Sun", "Maple9Owl!Sky", "ab cd ef gh ij", "Rex Max Tom 99"):
        assert K.passphrase_problems(weak), weak
    for ok in ("copper lantern river stone", "Granite!Owl7Velvet", "MapleHarborVioletRiver"):
        assert K.passphrase_problems(ok) == [], (ok, K.passphrase_problems(ok))


def test_keyboard_walks_are_refused_by_geometry():
    fixed = ["1qazxsw2!!", "zaq1xsw2cde3", "1qaz2wsx3edc4rfv", "zaq1xsw2cde3vfr4bgt5", "qwerty asdfgh zxcvbn river",
             "poiuytrewqlkjhgf", "mnbvcxzasdfg1234", "Qwer Asdf Zxcv Tyui"]
    rows = ["`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./"]
    pos = {c: (r, i) for r, row in enumerate(rows) for i, c in enumerate(row)}
    keys = [c for row in rows for c in row[:10]]
    rnd = random.Random(7)
    walks = []
    for _ in range(500):
        cur = rnd.choice(keys)
        out = cur
        for _ in range(rnd.randint(10, 24) - 1):
            r, c = pos[cur]
            cur = rnd.choice([k for k in keys if k != cur and abs(pos[k][0] - r) <= 1 and abs(pos[k][1] - c) <= 1])
            out += cur
        walks.append(out)
    accepted = [v for v in fixed + walks if not K.passphrase_problems(v)]
    assert accepted == [], (len(accepted), accepted[:8])


def test_one_unit_repeated_is_refused():
    for weak in ("river stone river stone", "redbluegreen redbluegreen", "Abc1 Abc1 Abc1 Abc1"):
        assert K.passphrase_problems(weak), weak


def test_the_old_list_still_stops_short_phrases_the_shape_admits():
    assert K.passphrase_problems("i love you forever")


def test_twelve_recorded_strong_values_are_accepted():
    refused = {v: K.passphrase_problems(v) for v in STRONG if K.passphrase_problems(v)}
    assert len(STRONG) == 12 and refused == {}, refused


def test_word_list_is_2048_distinct_lowercase_words_of_4_to_8_letters():
    assert len(WORDS) == 2048 == len(set(WORDS))
    assert all(w.isascii() and w.isalpha() and w.islower() and 4 <= len(w) <= 8 for w in WORDS)


def test_generated_passphrase_has_55_bits_and_passes_the_policy():
    assert P.GENERATED_WORDS == 5
    assert P.GENERATED_BITS == pytest.approx(5 * math.log2(len(WORDS))) and int(P.GENERATED_BITS) == 55
    for _ in range(200):
        g = P.generate_passphrase()
        parts = g.split(" ")
        assert len(parts) == 5 and all(w in WORDS for w in parts), g
        assert K.passphrase_problems(g) == [], (g, K.passphrase_problems(g))


def test_generator_draws_with_secrets_and_redraws_until_the_policy_accepts(monkeypatch):
    seq = iter(["river"] * 5 + ["copper", "lantern", "meadow", "violin", "harbor"])
    calls = []

    def fake_choice(pool):
        assert pool is WORDS
        calls.append(1)
        return next(seq)
    monkeypatch.setattr(secrets, "choice", fake_choice)
    assert P.generate_passphrase() == "copper lantern meadow violin harbor"
    assert len(calls) == 10            # the first draw (one word five times) was refused and redrawn


def test_one_floor_for_the_vault_and_the_export_button(client, app_ctx, monkeypatch):
    """The file that leaves the device must not have a lower bar than the vault (it had 8 against 10)."""
    import inspect
    import subprocess

    import app.main as m
    from app.models.database import get_db

    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES ('pp_teacher2', 'x', 'admin', datetime('now'))")
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name='pp_teacher2'").fetchone()[0]
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_pp2")

    ran = []

    def boom(*a, **k):
        ran.append(a)
        raise RuntimeError("export reached (accepted by the route); stopped before anything runs")
    monkeypatch.setattr(subprocess, "run", boom)
    mismatch = []
    for v in ["kq7#mzv2p", "Zr8!qpLm3", "Examples2025", "Zorbtan@123", "copper lantern meadow violin", REFEREE_2[5]]:
        with m._RATE_LIMIT_LOCK:                     # the route allows 3 a minute; this test measures the policy
            m._RATE_LIMIT_BUCKETS.pop((uid, "api_admin_backup_export"), None)
        before = len(ran)
        r = client.post("/api/admin/backup/export", json={"passphrase": v}, headers={"X-CSRF-Token": "tok_pp2"})
        refused = len(ran) == before
        assert refused == (r.status_code == 400), (v, r.status_code)
        if refused != bool(K.passphrase_problems(v)):
            mismatch.append(v)
    assert mismatch == [], mismatch
    assert "min_chars" not in inspect.signature(P.passphrase_problems).parameters   # no caller can lower it


# What a determined, weak-minded teacher writes AFTER reading the rules. Written before the floor was implemented and
# never edited to fit it. The test pins what is admitted today so any change is seen; it is NOT a pass bar: the
# owner decides on generated-only from this record (DS1 lever 4).
ADAPTIVE_WEAK = [
    "one two three four", "Zorbtan Quorb Vexlin Ozim", "School Tutor Box Three", "password password1 pass word",
    "red red red red", "Zorvo Plimo Drevo Quexi", "Glimmo Fenwix Trivo Quexa", "my name is Zorvo", "I love my school",
    "Monday Tuesday Wednesday Thursday", "January February March April", "apple banana mango orange",
    "Zedly Vorlan Quorlandi Quorb", "cricket football hockey tennis", "blue green yellow red", "one two three",
    "Okae Tutor Box 2024", "teacher student class room", "my school my rules", "Summer Winter Spring Autumn",
    "Brimzo Klopa Plumbix Dopa", "FenwixRameshRahul2024", "abc def ghi jkl", "cat dog cow hen", "Welcome To The School",
    "jug mug pan colander", "Zorvo-Blint-1900-Quorb", "Password Is Very Strong", "class eight section b",
    "happy birthday to you",
]
# Measured 2026-11-21 on the first run of the floor: 23 of 30 admitted (77%; DS1 pre-registered 30 to 60%). Only
# generation closes this class (owner decision: vault passphrase generated-only).
ADAPTIVE_ADMITTED = [
    "one two three four", "Zorbtan Quorb Vexlin Ozim", "School Tutor Box Three", "Zorvo Plimo Drevo Quexi",
    "Glimmo Fenwix Trivo Quexa", "Monday Tuesday Wednesday Thursday", "January February March April",
    "apple banana mango orange", "Zedly Vorlan Quorlandi Quorb", "cricket football hockey tennis",
    "blue green yellow red", "Okae Tutor Box 2024", "teacher student class room", "Summer Winter Spring Autumn",
    "Brimzo Klopa Plumbix Dopa", "FenwixRameshRahul2024", "cat dog cow hen", "Welcome To The School",
    "jug mug pan colander", "Zorvo-Blint-1900-Quorb", "Password Is Very Strong", "class eight section b",
    "happy birthday to you",
]


def test_adaptive_weak_set_is_recorded_not_tuned():
    assert len(ADAPTIVE_WEAK) == 30 == len(set(ADAPTIVE_WEAK))
    admitted = [v for v in ADAPTIVE_WEAK if not K.passphrase_problems(v)]
    assert admitted == ADAPTIVE_ADMITTED, admitted
