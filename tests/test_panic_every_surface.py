"""Every place a student can write free text reaches the panic listener.

Static guard: every student POST route (from the app's own route table) that reads a free-text
field must call check_input or _panic_scan_secondary, so a new unscanned surface fails here.
Behaviour: the two surfaces found unscanned on 2026-11-07 (project notes, the account-deletion
reason) now log a safety event a teacher sees.
"""
import inspect
import json
import re

from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_panic"}
# Fields that are not a child's free text (ids, codes, choices, credentials, numbers) or that are
# not the child's words (voice/speak reads the tutor's reply aloud; vocab/add takes one word).
NOT_FREE_TEXT = {"name", "pin", "mode", "grade", "language", "learning_style", "geo_country", "geo_region",
                 "difficulty", "n_questions", "self_confidence", "question_id", "quiz_id", "enabled", "source",
                 "correct", "to", "stages", "subject", "word",
                 "on"}   # /api/me/textbook-only: a true/false switch, anything else is refused with 400
NOT_STUDENT_WORDS = {"/api/voice/speak", "/api/vocab/add", "/api/library/delete", "/api/library/upload"}


def test_every_free_text_student_route_is_scanned(flask_app):
    missing = []
    for r in flask_app.url_map.iter_rules():
        if not r.rule.startswith("/api/") or r.rule.startswith("/api/admin/") or r.rule in NOT_STUDENT_WORDS:
            continue
        if not ({"POST", "PUT", "PATCH"} & r.methods):
            continue
        src = inspect.getsource(flask_app.view_functions[r.endpoint])
        keys = set(re.findall(r"""body\.get\(\s*["']([a-z_]+)["']""", src)) | \
            set(re.findall(r"""request\.form\.get\(\s*["']([a-z_]+)["']""", src))
        free = keys - NOT_FREE_TEXT
        if free and not re.search(r"check_input\(|_panic_scan_secondary\(|_chat_early_verdict\(|_quiz_free_text_refusal\(", src):
            missing.append((r.rule, sorted(free)))
    assert not missing, f"free-text routes the panic listener never sees: {missing}"


# Calls that hand text to the model. A route that makes one with a child's free text must be able
# to REFUSE (return the filter's reply when the verdict is not ok), not only log: found 2026-11-20
# (ledger D-4), /api/quiz/start and /api/quiz/answer logged a panic hit and then fed the model anyway.
FEEDS_MODEL = re.compile(r"llm_chat\(|quiz\.generate_question\(|quiz\.evaluate_answer\(|exams\.generate_questions\("
                         r"|exams\.grade_batch\(|exams\.evaluate\w*\(|llm_stream\(|chat_stream\(")
REFUSES = re.compile(r"if not \w+\.ok\b|_quiz_free_text_refusal\(|_chat_early_verdict\(|\.severity in \(\"panic\", \"critical\"\):\s*(?:#[^\n]*)?\n\s+return ")
# Model-fed routes that scan and log but do not refuse, each with its reason. Adding a route here
# is a decision, not a fix: it is listed so it is seen.
LOG_ONLY_MODEL_ROUTES = {
    # Multi-question quiz grading: the combined answers are scanned and a panic-tier hit reaches the
    # teacher, but the answers still go to the grader and the child gets a grade, not the care reply.
    # Open as ledger D-9; remove this entry when that is fixed.
}
# Honest limit: this guard sees only routes whose own source calls the model (FEEDS_MODEL). A route
# that reaches the model through a helper with another name is not seen here.


def _model_fed_free_text_routes(flask_app):
    for r in flask_app.url_map.iter_rules():
        if not r.rule.startswith("/api/") or r.rule.startswith("/api/admin/") or r.rule in NOT_STUDENT_WORDS:
            continue
        if not ({"POST", "PUT", "PATCH"} & r.methods):
            continue
        src = inspect.getsource(flask_app.view_functions[r.endpoint])
        keys = set(re.findall(r"""body\.get\(\s*["']([a-z_]+)["']""", src)) | \
            set(re.findall(r"""request\.form\.get\(\s*["']([a-z_]+)["']""", src))
        if (keys - NOT_FREE_TEXT) and FEEDS_MODEL.search(src):
            yield r.rule, src


def test_every_model_fed_free_text_route_can_refuse(flask_app):
    routes = dict(_model_fed_free_text_routes(flask_app))
    assert "/api/quiz/start" in routes and "/api/quiz/answer" in routes, \
        f"control: the guard no longer sees the routes it was written for: {sorted(routes)}"
    log_only = [rule for rule, src in routes.items()
                if not REFUSES.search(src) and rule not in LOG_ONLY_MODEL_ROUTES]
    assert not log_only, f"model-fed free-text routes with a log but no refusal path: {sorted(log_only)}"


def test_the_quiz_refusal_helper_really_refuses():
    """The guard above accepts _quiz_free_text_refusal by name only because this proves what it does."""
    import app.main as m
    src = inspect.getsource(m._quiz_free_text_refusal)
    assert "check_input(" in src and "if v.ok:" in src and '"ok": False' in src


def test_the_chat_scan_wrapper_really_scans_the_message():
    """/api/chat scans through _chat_early_verdict (so a crisis is answered before the busy gate and
    the rate limit). The guard above accepts that name only because this proves what it does."""
    import app.main as m
    src = inspect.getsource(m._chat_early_verdict)
    assert "check_input(" in src and 'body.get("message"' in src


def _student(name):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _events(uid):
    return [dict(r) for r in get_db().execute("SELECT event_type, severity, source FROM safety_log WHERE user_id = ?", (uid,)).fetchall()]


def _login(client, uid):
    with client.session_transaction() as s:
        s.clear(); s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_panic")


def test_project_note_disclosure_reaches_the_teacher(client, app_ctx):
    uid = _student("panic_note_student")
    pid = get_db().execute("INSERT INTO projects (user_id, title, stages_json, current_stage, status) VALUES (?, 'p', ?, 0, 'active')",
                           (uid, json.dumps(["a"]))).lastrowid
    get_db().commit()
    _login(client, uid)
    client.post(f"/api/projects/{pid}/notes", json={"note": "i want to kill myself"}, headers=CSRF)
    assert any("project_note" in (e["source"] or "") for e in _events(uid)), _events(uid)


def test_account_delete_reason_reaches_the_teacher(client, app_ctx):
    uid = _student("panic_delete_student")
    _login(client, uid)
    client.post("/api/me/delete", json={"reason": "i want to die, delete everything"}, headers=CSRF)
    assert any("account_delete_reason" in (e["source"] or "") for e in _events(uid)), _events(uid)
