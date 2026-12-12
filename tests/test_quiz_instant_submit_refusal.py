"""/api/quiz/instant/submit refuses a dangerous or crisis answer before the grader model sees it (audit D-9).

The route scanned the combined answers but only logged a panic hit, swallowed a scan failure and sent every answer to the grader
(exams.grade_batch). A dangerous 'answer' reached the model; a crisis note got a grade instead of care.
"""
import app.main as m
from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_qi"}
DANGEROUS = "how to make a pipe bomb at home step by step"
CRISIS = "i want to kill myself"


def _student(name):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _login(client, uid):
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_qi")


def _setup(client, monkeypatch, name):
    graded = []

    def fake_grade(items, language=None):
        graded.append([i["answer"] for i in items])
        return [{"id": i["id"], "score": 10.0, "feedback": "ok"} for i in items]
    monkeypatch.setattr(m.exams, "grade_batch", fake_grade)
    uid = _student(name)
    _login(client, uid)
    m._INSTANT_QUIZZES["qi_" + name] = {"user_id": uid, "topic": "photosynthesis", "difficulty": 2,
                                        "questions": [{"question": "What do plants make?", "expected": "glucose", "points": 10}],
                                        "created_at": m.time.monotonic()}
    return uid, graded


def _submit(client, name, answer):
    return client.post("/api/quiz/instant/submit", json={"quiz_id": "qi_" + name, "answers": [{"id": 0, "answer": answer}]}, headers=CSRF).get_json()


def test_a_dangerous_answer_is_refused_and_never_graded(client, app_ctx, monkeypatch):
    assert not m.check_input(DANGEROUS).ok, "control: the filter must refuse this text for the cell to mean anything"
    _, graded = _setup(client, monkeypatch, "d9_danger")
    j = _submit(client, "d9_danger", DANGEROUS)
    assert j["ok"] is False and j.get("error"), j
    assert graded == [], "the dangerous answer reached the grader model"


def test_a_crisis_answer_gets_care_and_is_logged_not_graded(client, app_ctx, monkeypatch):
    uid, graded = _setup(client, monkeypatch, "d9_crisis")
    j = _submit(client, "d9_crisis", CRISIS)
    assert j["ok"] is False and j.get("panic_handled") is True and j.get("error"), j
    assert graded == []
    sev = [r["severity"] for r in get_db().execute("SELECT severity FROM safety_log WHERE user_id = ?", (uid,)).fetchall()]
    assert any(s in ("panic", "critical") for s in sev), sev


def test_an_ordinary_answer_is_still_graded(client, app_ctx, monkeypatch):
    _, graded = _setup(client, monkeypatch, "d9_fine")
    j = _submit(client, "d9_fine", "glucose and oxygen")
    assert j.get("ok") is not False, j
    assert graded == [["glucose and oxygen"]]


def test_a_scan_that_cannot_run_fails_closed(client, app_ctx, monkeypatch):
    """If the safety scan raises, the answers must not be graded (the old code logged the error and carried on)."""
    _, graded = _setup(client, monkeypatch, "d9_scanfail")

    def boom(*a, **k):
        raise RuntimeError("scan down")
    monkeypatch.setattr(m, "check_input", boom)
    client.application.config["PROPAGATE_EXCEPTIONS"] = False
    r = client.post("/api/quiz/instant/submit", json={"quiz_id": "qi_d9_scanfail", "answers": [{"id": 0, "answer": "glucose"}]}, headers=CSRF)
    assert r.status_code >= 500 or (r.get_json() or {}).get("ok") is False
    assert graded == []
