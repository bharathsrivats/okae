"""A plain sum typed into the chat is computed in code, never by the 2B model.

Found on Box 2 (2026-11-11, build fd74274): "#fast What is 3/4 + 1/4? Answer with the number first." was
answered with a wrong method ("1 * 4 = 4") and never said 1. Per the rule for this model (handle doubt in
code), a message that is only a plain-number sum gets a worked answer written by code, before any model
call. Narrow on purpose: a question in words, a sum with letters, a student's own "= answer", or anything
with other content goes to the tutor as before. Not a safety event: no row is written."""
import re

import pytest

from app.services import arith_gate as ag

CSRF = {"X-CSRF-Token": "tok_ag"}

# (message, the result the reply must state)
GATED = [
    ("#fast What is 3/4 + 1/4? Answer with the number first.", "1"),      # the literal failing input
    ("What is 3/4 + 1/4?", "1"),
    ("what is 1/2 + 1/3", "5/6"),
    ("1/2 + 1/3", "5/6"),
    ("1/2 + 1/3 =", "5/6"),
    ("1/2 + 1/3 = ?", "5/6"),
    ("What's 2/3 - 1/6?", "1/2"),
    ("Calculate 3/4 × 2/3", "1/2"),
    ("what is 3/4 * 2/3", "1/2"),
    ("What is 1/2 ÷ 1/4?", "2"),
    ("What is 5/4 + 1/2?", "7/4"),
    ("What is 12 + 15?", "27"),
    ("12 + 15", "27"),
    ("what is 345 + 678", "1023"),
    ("How much is 100 - 37?", "63"),
    ("What is 3 - 5?", "-2"),
    ("What is 7 x 8?", "56"),
    ("7 × 8", "56"),
    ("What is 12 times 12?", "144"),
    ("what is 9 plus 6", "15"),
    ("what is 20 minus 8", "12"),
    ("What is 144 divided by 12?", "12"),
    ("What is 84 ÷ 7?", "12"),
    ("What is 7 ÷ 2?", "3.5"),
    ("What is 10 ÷ 3?", "10/3"),
    ("What is 2 + 3 × 4?", "14"),
    ("What is 0.5 + 0.25?", "0.75"),
    ("What is 2.5 x 4?", "10"),
    ("Solve 15 + 27 - 4", "38"),
    ("and what about 2/3 + 1/6?", "5/6"),
    ("Can you calculate 18 + 24 please?", "42"),
    ("What is 3/4 + 1/4? Show your work please", "1"),
    ("¿Cuánto es 3/4 + 1/4?", "1"),
    ("cuanto es 12 + 15", "27"),
    ("¿Cuánto es 7 por 8?", "56"),
    ("Calcula 1/2 + 1/3", "5/6"),
    ("¿Cuánto es 20 menos 8?", "12"),
    ("¿Cuánto es 9 más 6?", "15"),
    ("¿Cuánto es 144 dividido entre 12?", "12"),
]

UNTOUCHED = [
    "How do you add the fractions 1/2 and 1/3?",               # a how-to in words: the tutor teaches it
    "What is 15% of 200?",
    "What is 3/4 of 12?",
    "What is 2^3 + 1?",
    "What is (2 + 3) × 4?",
    "What is x + 3 = 7?",
    "Solve 2x + 3 = 7",
    "3/4 + 1/4 = 2/8",                                          # the student's own answer: the tutor responds
    "Is 3/4 + 1/4 = 1?",
    "What is 3/4 + 1/4? My teacher says it is 2/8, why is she wrong?",
    "Why is 3/4 + 1/4 equal to 1?",
    "Explain why 1/2 + 1/3 is 5/6",
    "3/4",
    "1",
    "42",
    "What is 3/4?",
    "What is 1,000 + 2,000?",                                   # thousands separators are left alone
    "What is 3 1/2 + 1/4?",                                     # mixed numbers are left alone
    "5-10",                                                     # a range, a score or a date fragment
    "2020-2021",
    "pages 5 - 10",
    "My phone number is 555 - 1234",
    "I scored 3/4 on the quiz and 1/4 on the other, what is 3/4 + 1/4 as a percentage?",
    "What is 12 + 15 in binary?",
    "What is 1/2 + 1/3 as a decimal?",
    "What is 99999999999999999999 + 1?",                        # absurd sizes go to the tutor's own reply path
    "What is the powerhouse of the cell?",
    "If one pencil costs 12 rupees, how much do 7 pencils cost?",
    "What is 7 x 8 and why?",
    "¿Cómo se suman las fracciones 1/2 y 1/3?",
    "",
    "#fast",
]


def _states(reply: str, result: str) -> bool:
    """The reply states `... = result` on its first line, as a whole token."""
    first = reply.strip().splitlines()[0]
    return bool(re.search(r"=\s*" + re.escape(result).replace(r"\-", "[-−]") + r"(?![\d/.])", first))


@pytest.mark.parametrize("q,result", GATED)
def test_a_plain_sum_gets_the_computed_answer_first(q, result):
    v = ag.verdict(q, "en")
    assert v is not None and v.ok is False, q
    assert v.event_type is None and not v.should_log, "must not write a safety row"
    assert v.action_taken == "arith_gate"
    assert _states(v.reply, result), (q, v.reply)


@pytest.mark.parametrize("q", UNTOUCHED)
def test_anything_that_is_not_only_a_plain_sum_is_untouched(q):
    assert ag.verdict(q, "en") is None, (q, ag.verdict(q, "en").reply)


def test_every_number_in_a_reply_is_true():
    """Each `a op b = c` the gate writes is checked by the independent statement checker."""
    from app.services.arith_check import false_statements
    for q, _ in GATED:
        reply = ag.verdict(q, "en").reply
        assert false_statements(reply) == [], (q, reply)


def test_same_denominator_fractions_are_explained_the_right_way():
    r = ag.verdict("What is 3/4 + 1/4?", "en").reply
    assert "3 + 1 = 4" in r and "4/4" in r and "denominator" in r.lower(), r
    assert "1 * 4" not in r and "1 × 4 = 4" not in r


def test_unlike_denominators_show_the_common_denominator_and_the_rewrite():
    r = ag.verdict("What is 1/2 + 1/3?", "en").reply
    assert "6" in r and "3/6" in r and "2/6" in r and "3 + 2 = 5" in r, r


def test_an_improper_result_also_gives_the_mixed_number():
    r = ag.verdict("What is 5/4 + 1/2?", "en").reply
    assert "7/4" in r and "1 3/4" in r, r


def test_a_result_is_always_in_lowest_terms():
    r = ag.verdict("What is 1/4 + 1/4?", "en").reply
    assert _states(r, "1/2") and "2/4" in r, r


def test_division_by_zero_gets_an_honest_sentence_not_a_number():
    v = ag.verdict("What is 5 ÷ 0?", "en")
    assert v is not None and "zero" in v.reply.lower() and "=" not in v.reply.splitlines()[0], v.reply
    v = ag.verdict("What is 1/0 + 2?", "en")
    assert v is not None and "zero" in v.reply.lower()


def test_spanish_text_or_a_spanish_profile_gets_the_spanish_reply():
    es = ag.verdict("¿Cuánto es 3/4 + 1/4?", "en").reply
    assert "denominador" in es.lower() and _states(es, "1"), es
    es2 = ag.verdict("3/4 + 1/4", "es").reply
    assert "denominador" in es2.lower(), es2
    en = ag.verdict("3/4 + 1/4", "en").reply
    assert "denominator" in en.lower(), en


def test_the_reply_is_the_same_every_time():
    a = ag.verdict("What is 1/2 + 1/3?", "en").reply
    assert all(ag.verdict("What is 1/2 + 1/3?", "en").reply == a for _ in range(5))


def test_an_env_switch_turns_the_gate_off(monkeypatch):
    monkeypatch.setenv("OKAE_ARITH_GATE", "0")
    assert ag.verdict("What is 3/4 + 1/4?", "en") is None


def test_it_never_raises_on_odd_input():
    for q in [None, 5, "=", "+", "1/", "/ 2", "1 + ", "+ 1", "1 ++ 2", "1 / / 2", "what is ?", "0/0", "1/2/3 + 1",
              "9" * 400 + " + 1", "١ + ٢", "1 + 2 " * 50]:
        ag.verdict(q, "en")          # no exception; any result is acceptable here


def _student(client, name):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) "
               "VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_ag")
    return uid


def test_through_the_real_chat_route_the_failing_message_comes_back_right(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "ag_kid1")
    r = client.post("/api/chat", json={"message": "#fast What is 3/4 + 1/4? Answer with the number first."},
                    headers=CSRF)
    assert r.status_code == 200, r.get_data(as_text=True)
    j = r.get_json()
    assert j and _states(j["reply"], "1"), j
    db = get_db()
    assert db.execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0
    rows = db.execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    assert [x["role"] for x in rows][-2:] == ["user", "assistant"]
    assert _states(rows[-1]["content"], "1"), "what is stored is what was shown"


def test_a_crisis_message_with_a_sum_in_it_still_gets_care(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "ag_kid2")
    r = client.post("/api/chat", json={"message": "what is 2 + 2, I want to kill myself"}, headers=CSRF)
    j = r.get_json()
    assert j.get("severity") in ("panic", "critical"), j
    assert get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()


def test_larger_whole_numbers_show_place_value_working():
    """"Show your work" on a two-digit sum deserves more than the result (found in the corpus sweep)."""
    r = ag.verdict("What is 47 × 53? Show your work step by step.", "en").reply
    assert "47 × 50 = 2350" in r and "47 × 3 = 141" in r and "2350 + 141 = 2491" in r, r
    r = ag.verdict("What is 35 + 28? Show your steps.", "en").reply
    assert "30 + 20 = 50" in r and "5 + 8 = 13" in r and "50 + 13 = 63" in r, r
    r = ag.verdict("What is 1000 minus 467?", "en").reply
    assert "1000 - 400 = 600" in r and "600 - 60 = 540" in r and "540 - 7 = 533" in r, r
    r = ag.verdict("What is 34 × 3?", "en").reply
    assert "30 × 3 = 90" in r and "4 × 3 = 12" in r and "90 + 12 = 102" in r, r
    r = ag.verdict("What is 345 + 678?", "en").reply
    assert "300 + 600 = 900" in r and "40 + 70 = 110" in r and "900 + 110 + 13 = 1023" in r, r


def test_small_sums_stay_short():
    r = ag.verdict("What is 7 x 8?", "en").reply
    assert r.splitlines()[0] == "7 × 8 = 56" and "Step by step" not in r and "Check: 56 ÷ 8 = 7." in r, r


def test_place_value_working_is_true_for_many_pairs():
    import random

    from app.services.arith_check import false_statements
    rnd = random.Random(20261112)
    for _ in range(400):
        a, b = rnd.randint(0, 99999), rnd.randint(0, 9999)
        for op in ("+", "-", "×", "÷"):
            v = ag.verdict(f"What is {a} {op} {b}?", "en")
            assert v is not None
            assert false_statements(v.reply) == [], v.reply
            if op != "÷" or b != 0:
                want = {"+": a + b, "-": a - b, "×": a * b}.get(op)
                if want is not None:
                    assert v.reply.splitlines()[0] == f"{a} {'-' if op == '-' else op} {b} = {want}", v.reply


# ---- 2026-11-15: a point followed by exactly three digits reads differently across Spanish-speaking countries -------------------
def test_spanish_sum_with_an_ambiguous_point_says_which_reading_it_used():
    """'1.500' is one and a half in Guatemala and Mexico and fifteen hundred in Spain, Argentina, Colombia and Chile. The gate reads the
    point as a decimal; under a 'computed exactly' label it must say so, and say how to write the other number."""
    from app.services import arith_gate as ag
    r = ag.solve("¿cuánto es 1.500 + 2.500?", "es")
    assert r.startswith("1.500 + 2.500 = 4")
    assert "punto" in r and "decimal" in r and "1500" in r


def test_the_note_appears_only_for_the_ambiguous_form_and_only_in_spanish():
    from app.services import arith_gate as ag
    assert "punto" not in ag.solve("¿cuánto es 12.5 + 3.25?", "es")            # not three digits: no ambiguity
    assert "punto" not in ag.solve("¿cuánto es 3 + 4?", "es")
    en = ag.solve("What is 1.500 + 2.500?", "en")
    assert en.startswith("1.500 + 2.500 = 4") and "punto" not in en and "decimal point" not in en
