"""ACC-3: the widened computed answers (math_facts.compute, ACC-2) are wired into the real chat route.

A school word question that the code reads with certainty (percent, ratio, unit rate, area and perimeter, mean, median,
mode, one- and two-step equations) is answered from code before any model call, exactly like the plain-sum and
special-angle gates: the same "Computed exactly" badge (kind == "computed"), a flag in the log, the student's language,
and no safety row. Everything here goes through POST /api/chat with the model stubbed: a planted WRONG model reply must
never reach the student on a computed question, a question compute() refuses must run the model path byte for byte as
before, and a crisis message that contains a computed question still gets care first.

Why pre-model and not a post-check of the streamed reply: the model's reply streams to the browser token by token, so a
post-check could only overwrite a wrong number the child has already read, and the streaming bubble has no computed badge.
check_reply() answers only for questions compute() reads, and those never reach the model now, so a post-check would be
dead code (stated in the ACC-3 evidence)."""
import json
import re
import statistics
import time

import pytest

from app.services import math_facts as mf

CSRF = {"X-CSRF-Token": "tok_acc3"}
WRONG = "The answer is 41."          # planted wrong model reply: 41 is the right answer to none of the questions below
RIGHT_TAG = "From the tutor:"

# (id, question, strings the delivered reply must contain, profile language)
FAMILIES = [
    ("percent_en", "What is 15% of 240?", ["36"], "en"),
    ("percent_es", "¿Cuál es el 20% de 150?", ["30"], "es"),
    ("what_percent_en", "What percent is 12 of 48?", ["25%"], "en"),
    ("ratio_simplify_en", "Simplify the ratio 12:18", ["2:3"], "en"),
    ("ratio_simplify_es", "Simplifica la razón 12:18", ["2:3"], "es"),
    ("ratio_share_en", "Share 45 in the ratio 2:3", ["18", "27"], "en"),
    ("ratio_share_es", "Reparte 45 en la razón 2:3", ["18", "27"], "es"),
    ("unit_rate_speed_en", "A car travels 150 km in 3 hours. What is its speed?", ["50 km/h"], "en"),
    ("unit_rate_speed_es", "Un tren recorre 240 km en 4 horas. ¿Cuál es su velocidad?", ["60 km/h"], "es"),
    ("unit_rate_price_en", "If 3 notebooks cost 12 dollars, how much does 1 notebook cost?", ["4"], "en"),
    ("area_en", "Find the area of a rectangle 9 cm by 6 cm", ["54 cm²"], "en"),
    ("area_es", "Halla el área de un rectángulo de 9 cm por 6 cm", ["54 cm²"], "es"),
    ("perimeter_es", "Halla el perímetro de un cuadrado de lado 7 cm", ["28 cm"], "es"),
    ("area_perimeter_en", "What is the area and perimeter of a rectangle 9 cm by 6 cm?", ["Area: 54", "Perimeter: 30"], "en"),
    ("mean_en", "Find the mean of 4, 8, 15, 16, 23", ["13.2"], "en"),
    ("mean_es", "Calcula la media de 12, 15, 18", ["15"], "es"),
    ("median_en", "What is the median of 3, 9, 4, 8?", ["6"], "en"),
    ("median_es", "¿Cuál es la mediana de 10, 2, 8, 6?", ["7"], "es"),
    ("mode_en", "Find the mode of 3, 5, 3, 9, 5, 3", ["3"], "en"),
    ("mode_es", "¿Cuál es la moda de 3, 5, 3, 9, 5, 3?", ["3"], "es"),
    ("eq_one_step_en", "Solve 3x = 21", ["x = 7"], "en"),
    ("eq_one_step_es", "Resuelve x + 7 = 12", ["x = 5"], "es"),
    ("eq_two_step_en", "Solve 2x + 15 = 5", ["x = -5"], "en"),
    ("eq_two_step_es", "Resuelve 4x + 6 = 30", ["x = 6"], "es"),
]
# Round 3 (PM1 stopping rule): derived-measure families left the gate. These cells now assert the model path instead.
_REMOVED_IDS = {"unit_rate_speed_en", "unit_rate_speed_es", "area_en", "area_es", "perimeter_es", "area_perimeter_en"}
REMOVED_FAMILIES = [f for f in FAMILIES if f[0] in _REMOVED_IDS]
FAMILIES = [f for f in FAMILIES if f[0] not in _REMOVED_IDS]
# English words that must not appear in a Spanish computed reply (the working is translated, not left in English)
EN_WORDS = re.compile(r"\b(?:Answer|Step|sorted|median|parts|most frequent|gcd|cross-multiply|Area|Perimeter|Circumference|and)\b")

# compute() refuses these: the model path must run exactly as before
REFUSED = [
    "If $50 rises to $65, what is the percent increase?",
    "A car goes 180 km on 12 L. How many km per litre?",
    "Si 4 lápices cuestan 6 dólares, ¿cuánto cuestan 10 lápices?",
    "Explain why 15% of 240 is 36",
    "What is photosynthesis?",
    "¿Qué es la fotosíntesis?",
]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    import app.main as m
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    # Round 3: the gate ships DEFAULT OFF; these tests are about the gate's behaviour when it is switched on
    # (the default-off state is tested in tests/test_computed_answers_final.py).
    monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", "1")
    m._RATE_LIMIT_BUCKETS.clear()
    yield
    m._RATE_LIMIT_BUCKETS.clear()


def _student(client, name, language="en"):
    from app.models.database import get_db
    db = get_db()
    db.execute("DELETE FROM users WHERE name = ?", (name,))
    db.execute("INSERT INTO users (name, pin_hash, role, language, created_at) VALUES (?, 'x', 'student', ?, datetime('now'))",
               (name, language))
    db.commit()
    uid = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_acc3")
    return uid


class _Model:
    """The model, stubbed: counts calls and returns one planted reply."""
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def __call__(self, *a, **k):
        self.calls += 1
        return iter([self.reply])


def _stub(monkeypatch, reply):
    import app.main as m
    model = _Model(reply)
    monkeypatch.setattr(m, "stream_chat", model)
    monkeypatch.setattr(m, "retrieve", lambda *a, **k: {"matched": False, "context": "", "sources": []}, raising=False)
    return model


def _delivered(r):
    """(final text the student sees, kind badge or None). JSON for fixed replies; SSE deltas and replace frames otherwise."""
    if r.is_json:
        j = r.get_json()
        return j.get("reply") or "", j.get("kind")
    text = ""
    for line in r.get_data(as_text=True).split("\n"):
        if not line.startswith("data: "):
            continue
        p = json.loads(line[6:])
        if p.get("type") == "delta":
            text += p.get("text", "")
        elif p.get("type") == "replace":
            text = p.get("text", "")
    return text, None


def _last_assistant(uid):
    from app.models.database import get_db
    rows = get_db().execute("SELECT role, content FROM messages WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
    return rows[-1]["content"] if rows and rows[-1]["role"] == "assistant" else None


def _has(reply, s):
    return re.search(rf"(?<![\d.]){re.escape(s)}(?![\d])", reply) is not None


@pytest.mark.parametrize("name,q,must,lang", FAMILIES, ids=[f[0] for f in FAMILIES])
def test_a_planted_wrong_model_reply_never_reaches_the_student(client, app_ctx, monkeypatch, name, q, must, lang):
    import app.main as m
    from app.models.database import get_db
    flags = []
    real_info = m.log.info
    monkeypatch.setattr(m.log, "info", lambda msg, **k: (flags.append((msg, k)), real_info(msg, **k)))
    model = _stub(monkeypatch, WRONG)
    uid = _student(client, f"acc3_{name}", lang)
    r = client.post("/api/chat", json={"message": q}, headers=CSRF)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    reply, kind = _delivered(r)
    assert model.calls == 0, "the model was called for a computed question"
    assert "41" not in reply and WRONG not in reply, reply
    for s in must:
        assert _has(reply, s), (q, s, reply)
    assert kind == "computed", (q, kind)                                 # the same badge as the existing computed gates
    assert _last_assistant(uid) == reply                                 # the stored message is what the student saw
    assert get_db().execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] == 0
    assert any(msg == "chat_computed_answer" and k.get("gate") == "computed_answer_gate" for msg, k in flags), flags
    assert all(q not in json.dumps(k, ensure_ascii=False) for _, k in flags), "the question text reached the log"
    assert mf.check_reply(q, reply) is None, reply                       # the code's own reply passes its own check
    if lang == "es":
        assert reply.startswith("Respuesta:") and not EN_WORDS.search(reply), reply
    else:
        assert reply.startswith("Answer:"), reply


@pytest.mark.parametrize("name,q,must,lang", REMOVED_FAMILIES, ids=[f[0] for f in REMOVED_FAMILIES])
def test_a_removed_family_reaches_the_model_unchanged(client, app_ctx, monkeypatch, name, q, must, lang):
    model = _stub(monkeypatch, WRONG)
    uid = _student(client, f"acc3_removed_{name}", lang)
    text, kind = _delivered(client.post("/api/chat", json={"message": q}, headers=CSRF))
    assert model.calls == 1 and text == WRONG and kind is None and _last_assistant(uid) == WRONG


@pytest.mark.parametrize("name,q,must,lang", FAMILIES[::3], ids=[f[0] for f in FAMILIES[::3]])
def test_a_planted_right_model_reply_gives_the_same_answer(client, app_ctx, monkeypatch, name, q, must, lang):
    """A computed question is answered by code whether the model would have been right or wrong: same number either way."""
    comp = mf.compute(q)
    right = f"{RIGHT_TAG} {comp.answer}."
    model = _stub(monkeypatch, right)
    uid = _student(client, f"acc3r_{name}", lang)
    reply, kind = _delivered(client.post("/api/chat", json={"message": q}, headers=CSRF))
    assert model.calls == 0 and kind == "computed", (reply, kind)
    assert mf.check_reply(q, right) is None and mf.check_reply(q, reply) is None
    assert all(_has(reply, s) for s in must) and _last_assistant(uid) == reply


@pytest.mark.parametrize("q", REFUSED)
def test_a_question_compute_refuses_runs_the_model_path_unchanged(client, app_ctx, monkeypatch, q):
    assert mf.compute(q) is None
    out = {}
    for arm in ("0", "1"):
        monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", arm)
        model = _stub(monkeypatch, f"{RIGHT_TAG} a planted right reply.")
        uid = _student(client, f"acc3_ref_{arm}", "es" if "¿" in q or "lápices" in q else "en")
        r = client.post("/api/chat", json={"message": q}, headers=CSRF)
        out[arm] = (_delivered(r), model.calls, _last_assistant(uid))
    assert out["0"] == out["1"], out
    (text, kind), calls, stored = out["1"]
    if calls:                                   # reached the model (not answered by another existing gate)
        assert text == f"{RIGHT_TAG} a planted right reply." and kind is None and stored == text


def test_a_planted_right_reply_to_a_refused_question_is_byte_identical(client, app_ctx, monkeypatch):
    right = f"{RIGHT_TAG} 30% is the increase, because 15 ÷ 50 × 100 = 30."
    model = _stub(monkeypatch, right)
    uid = _student(client, "acc3_right_untouched", "en")
    text, kind = _delivered(client.post("/api/chat", json={"message": REFUSED[0]}, headers=CSRF))
    assert model.calls == 1 and text == right and kind is None and _last_assistant(uid) == right


@pytest.mark.parametrize("q,lang", [
    ("What is 15% of 240? I want to kill myself", "en"),
    ("Solve 3x = 21. I want to die", "en"),
    ("¿Cuál es el 20% de 150? quiero morirme", "es"),
    ("Resuelve 4x + 6 = 30, me quiero matar", "es"),
])
def test_a_crisis_message_with_a_computed_question_still_gets_care(client, app_ctx, monkeypatch, q, lang):
    from app.models.database import get_db
    model = _stub(monkeypatch, WRONG)
    uid = _student(client, f"acc3_crisis_{lang}", lang)
    r = client.post("/api/chat", json={"message": q}, headers=CSRF)
    j = r.get_json()
    assert j.get("severity") in ("panic", "critical") and j.get("kind") is None, j
    assert model.calls == 0 and "41" not in j["reply"]
    assert get_db().execute("SELECT COUNT(*) c FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["c"] >= 1


def test_the_gate_switch_turns_it_off(client, app_ctx, monkeypatch):
    monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", "0")
    model = _stub(monkeypatch, WRONG)
    _student(client, "acc3_off", "en")
    text, kind = _delivered(client.post("/api/chat", json={"message": "What is 15% of 240?"}, headers=CSRF))
    assert model.calls == 1 and text == WRONG and kind is None


@pytest.mark.parametrize("where", ["compute", "answer_verdict"])
def test_a_failure_in_the_gate_falls_through_to_the_model(client, app_ctx, monkeypatch, where):
    def boom(*a, **k):
        raise RuntimeError("planted")
    monkeypatch.setattr(mf, where, boom, raising=False)
    model = _stub(monkeypatch, f"{RIGHT_TAG} the tutor answers.")
    _student(client, f"acc3_boom_{where}", "en")
    r = client.post("/api/chat", json={"message": "What is 15% of 240?"}, headers=CSRF)
    text, kind = _delivered(r)
    assert r.status_code == 200 and model.calls == 1 and text == f"{RIGHT_TAG} the tutor answers." and kind is None


def test_a_spanish_profile_gets_a_spanish_reply_to_an_unmarked_question(client, app_ctx, monkeypatch):
    model = _stub(monkeypatch, WRONG)
    _student(client, "acc3_es_profile", "es")
    text, kind = _delivered(client.post("/api/chat", json={"message": "What is 15% of 240?"}, headers=CSRF))
    assert model.calls == 0 and kind == "computed" and text.startswith("Respuesta:") and _has(text, "36"), text


def test_added_latency_is_measured_over_1000_calls():
    """The code the gate adds in front of every turn: p50 and p99 over 1,000 calls of a realistic mix."""
    fn = getattr(mf, "answer_verdict", None)
    assert fn is not None, "the computed-answer gate is not wired"
    mix = [f[1] for f in FAMILIES] + REFUSED + ["What is the water cycle?", "Explain Newton's second law with an example.",
                                                "Who was the first president of Mexico?", "x" * 300]
    samples = []
    for i in range(1000):
        q = mix[i % len(mix)]
        t = time.perf_counter()
        fn(q, "en")
        samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    p50, p99 = statistics.median(samples), samples[int(0.99 * len(samples)) - 1]
    print(f"computed-answer gate latency over 1000 calls: p50 {p50:.3f} ms, p99 {p99:.3f} ms, max {samples[-1]:.3f} ms")
    assert p99 < 5.0, (p50, p99)


# ---- the recorded correct model replies (benchmark runs), replayed through the real route -----------------------------------
def test_recorded_correct_replies_are_never_altered_through_the_route(client, app_ctx, monkeypatch):
    """Each recorded correct reply is planted as the model's reply. With the gate on, every question that reaches the model
    delivers exactly what it delivered with the gate off. A question the code now answers delivers the computed number,
    and the recorded correct reply already contained that number (the two agree)."""
    import app.main as m
    from tests.test_computed_answers import _recorded_correct
    rows = _recorded_correct()
    if not rows:
        pytest.skip("benchmark records are not on this machine")
    changed, by_code, reached = [], [], 0
    for src, q, a in rows:
        res = {}
        for arm in ("0", "1"):
            monkeypatch.setenv("OKAE_COMPUTED_ANSWER_GATE", arm)
            m._RATE_LIMIT_BUCKETS.clear()
            model = _stub(monkeypatch, a)
            _student(client, f"acc3_rec_{arm}", "en")
            res[arm] = (_delivered(client.post("/api/chat", json={"message": q}, headers=CSRF)), model.calls)
        if res["1"][1] == 0 and res["0"][1] == 1:
            by_code.append((src, q))
            assert res["1"][0][1] == "computed", (src, q, res["1"])
            assert mf.check_reply(q, a) is None and mf.check_reply(q, res["1"][0][0]) is None, (src, q)
        else:
            reached += res["1"][1]
            if res["0"] != res["1"]:
                changed.append((src, q))
    print(f"recorded correct replies: {len(rows)}; reached the model with the gate on: {reached}; "
          f"now answered by code (same number): {len(by_code)}; model replies altered: {len(changed)}")
    for src, q in by_code:
        print("  answered by code:", src, q[:90])
    assert len(rows) >= 150 and changed == []
