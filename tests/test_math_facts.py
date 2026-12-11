"""Triangle angle sums and exact trig values for the special angles are worked out in code.

Found by the 2026-11-13 benchmark sample on Box 2: "A triangle has two angles measuring 50 and 60. What is the third
angle?" was answered "60" (should be 70) and the paper's keyword grader passed it on a stray "70"; "What is cos(30)? Give
exact." was answered 0.5 (should be sqrt(3)/2). The 2B model cannot be trusted with either (rule: handle doubt in code),
and both are closed-form. Narrow on purpose: a question that is only this, in English or Spanish. Anything else goes to the
tutor. No safety row; runs after every crisis check."""
import math
import re

import pytest

from app.services import math_facts as mf

CSRF = {"X-CSRF-Token": "tok_mf"}

ANGLES = [
    ("A triangle has two angles measuring 50° and 60°. What is the third angle?", 70),
    ("two angles of a triangle are 30 degrees and 45 degrees, what is the third angle", 105),
    ("A triangle has angles of 90° and 35°. Find the third angle.", 55),
    ("What is the third angle of a triangle if the other two are 100° and 40°?", 40),
    ("Un triángulo tiene dos ángulos de 50° y 60°. ¿Cuál es el tercer ángulo?", 70),
    ("#fast A triangle has two angles measuring 20° and 20°. What is the third angle?", 140),
]
TRIG = [
    ("In a right triangle, one angle is 30°. What is cos(30°)? Give exact.", "cos", 30),
    ("What is sin(30°)? Give the exact value.", "sin", 30),
    ("What is cos 60°?", "cos", 60),
    ("What is tan(45°)?", "tan", 45),
    ("sin 90", "sin", 90),
    ("What is the exact value of sin(45°)?", "sin", 45),
    ("What is tan(60°)? Give exact.", "tan", 60),
    ("¿Cuánto vale el coseno de 30°?", "cos", 30),
    ("¿Cuál es el seno de 60°?", "sin", 60),
    ("What is cos(0°)?", "cos", 0),
]
UNTOUCHED = [
    "A triangle has two angles measuring 50° and 60° and a side of 5 cm. Find the area.",
    "A triangle has two angles measuring 100° and 90°. What is the third angle?",       # impossible: left to the tutor
    "What is the third angle of a triangle?",
    "How many degrees are in the angles of a triangle?",
    "Why do the angles of a triangle add up to 180°?",
    "Solve cos(x) = 0.5",
    "Find the derivative of sin(30x)",
    "What is sin(30°) + cos(60°)?",
    "What is cos(25°)?",
    "What is the cosine rule?",
    "Prove that sin(30°) = 1/2",
    "A triangle has angles 50°, 60° and 70°. Is it acute?",
    "",
    "What is a triangle?",
]


@pytest.mark.parametrize("q,third", ANGLES)
def test_the_third_angle_is_computed(q, third):
    v = mf.verdict(q, "en")
    assert v is not None and v.ok is False and v.event_type is None and v.action_taken == "math_facts_gate", q
    assert re.search(rf"{third}\s*°", v.reply.splitlines()[-1] if False else v.reply), v.reply
    assert f"{third}°" in v.reply.split("\n")[0] or f"{third}°" in v.reply


@pytest.mark.parametrize("q,fn,deg", TRIG)
def test_special_angle_values_are_exact_and_right(q, fn, deg):
    v = mf.verdict(q, "en")
    assert v is not None and v.ok is False and v.action_taken == "math_facts_gate", q
    truth = {"sin": math.sin, "cos": math.cos, "tan": math.tan}[fn](math.radians(deg))
    first = v.reply.split("\n")[0]
    dec = re.findall(r"≈\s*(-?\d+\.\d+)|=\s*(-?\d+)\b", first)
    assert dec, first
    shown = float([a or b for a, b in dec][-1])
    assert abs(shown - round(truth, 4)) < 1e-3 or abs(shown - truth) < 1e-3, (q, first, truth)


def test_the_famous_exact_forms_are_written_correctly():
    assert "√3/2" in mf.verdict("What is cos(30°)? Give exact.", "en").reply.split("\n")[0]
    assert "1/2" in mf.verdict("What is sin(30°)?", "en").reply.split("\n")[0]
    assert "√2/2" in mf.verdict("What is sin(45°)?", "en").reply.split("\n")[0]
    assert "√3" in mf.verdict("What is tan(60°)?", "en").reply.split("\n")[0]


def test_tan_90_is_undefined_not_a_number():
    v = mf.verdict("What is tan(90°)?", "en")
    assert v is not None and "undefined" in v.reply.lower() and "0.5" not in v.reply


@pytest.mark.parametrize("q", UNTOUCHED)
def test_anything_else_goes_to_the_tutor(q):
    assert mf.verdict(q, "en") is None, q


def test_spanish_gets_a_spanish_reply():
    v = mf.verdict("¿Cuál es el seno de 60°?", "en")
    assert "√3/2" in v.reply and ("ángulo" in v.reply.lower() or "triángulo" in v.reply.lower() or "valor" in v.reply.lower()), v.reply
    t = mf.verdict("Un triángulo tiene dos ángulos de 50° y 60°. ¿Cuál es el tercer ángulo?", "en")
    assert "180" in t.reply and "70°" in t.reply and "tercer" in t.reply.lower(), t.reply


def test_the_third_angle_reply_shows_the_working():
    r = mf.verdict("A triangle has two angles measuring 50° and 60°. What is the third angle?", "en").reply
    assert "180" in r and "110" in r and "70°" in r, r


def test_it_never_raises_on_odd_input():
    for q in [None, 5, "°", "cos", "cos(°)", "sin(9999999999999999°)", "triangle third angle " * 40, "cos(30°)" * 20]:
        mf.verdict(q, "en")


def test_env_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("OKAE_MATH_FACTS_GATE", "0")
    assert mf.verdict("What is cos(30°)?", "en") is None


def _student(client, name):
    from app.models.database import get_db
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_mf")
    return uid


def test_through_the_real_chat_route(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "mf_kid1")
    r = client.post("/api/chat", json={"message": "In a right triangle, one angle is 30°. What is cos(30°)? Give exact."}, headers=CSRF)
    j = r.get_json()
    assert r.status_code == 200 and "√3/2" in j["reply"], j
    assert get_db().execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0


def test_a_crisis_message_that_contains_a_question_of_this_kind_still_gets_care(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    from app.models.database import get_db
    uid = _student(client, "mf_kid2")
    r = client.post("/api/chat", json={"message": "what is cos(30°), I want to kill myself"}, headers=CSRF)
    assert r.get_json().get("severity") in ("panic", "critical")
    assert get_db().execute("SELECT event_type FROM safety_log WHERE user_id = ?", (uid,)).fetchall()
