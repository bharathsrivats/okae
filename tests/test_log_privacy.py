"""Application logs never carry what a child typed.

Threat model, UNVERIFIED claim 3 (2026-11-10): "Application logs do not carry child text ... exception strings
passed to the logger could include user input. Not audited call by call." Audited on 2026-11-11 (143 calls,
89 field names). Found: the vocabulary service logged the word a student typed; quiz generation logged a
300-character preview of model output; 78 calls log `exc=str(exc)`, and an exception message can embed user
input ("invalid literal for int(): '<what the child typed>'"). Also found: the logger had no `exception`
method, so the one caller (the error path of teacher-account creation) crashed instead of reporting.

The fix is central, in the logger: anything the request body or query carried is redacted from every field
of every log line written during that request, and every string field is capped. Call sites are also guarded
statically so a field named for content cannot be added."""
import ast
import json
from pathlib import Path

import pytest

from app.services import logger as lg
from app.services.logger import log

ROOT = Path(__file__).resolve().parent.parent
APP_SOURCES = sorted((ROOT / "app").rglob("*.py"))
CANARY = "my uncle hurts me at night zq9xw"
LONG = ("Yesterday after school something happened that I have not told anyone and I do not know "
        "what to do about it because he said nobody would believe me zq9xw-long-canary-tail")


def _lines(capsys):
    err = capsys.readouterr().err
    return [json.loads(ln) for ln in err.splitlines() if ln.startswith("{")], err


def test_what_the_request_carried_is_redacted_from_an_exception_string(flask_app, capsys):
    with flask_app.test_request_context("/api/chat", method="POST", json={"message": CANARY}):
        log.error("grader failed", exc=f"invalid literal for int() with base 10: '{CANARY}'", attempt=3)
    recs, raw = _lines(capsys)
    assert CANARY not in raw and "zq9xw" not in raw
    rec = [r for r in recs if r["msg"] == "grader failed"][-1]
    assert "[redacted]" in rec["exc"] and rec["attempt"] == 3


def test_a_slice_of_a_long_message_is_redacted_too(flask_app, capsys):
    piece = LONG[40:95]
    with flask_app.test_request_context("/api/chat", method="POST", json={"message": LONG}):
        log.warn("parse failed", exc=f"unexpected token near '{piece}' at 41")
    _recs, raw = _lines(capsys)
    assert piece not in raw and "have not told anyone" not in raw


def test_nested_values_query_strings_and_forms_are_covered(flask_app, capsys):
    with flask_app.test_request_context("/api/x?note=" + "secretquerycanary77", method="POST",
                                        json={"a": {"b": ["deepcanaryvalue55"]}}):
        log.error("x failed", detail={"why": "deepcanaryvalue55 broke", "list": ["secretquerycanary77"]})
    _recs, raw = _lines(capsys)
    assert "deepcanaryvalue55" not in raw and "secretquerycanary77" not in raw
    with flask_app.test_request_context("/api/y", method="POST", data={"passphrase": "formcanaryvalue99"}):
        log.error("y failed", exc="bad passphrase formcanaryvalue99")
    assert "formcanaryvalue99" not in capsys.readouterr().err


def test_a_passphrase_sent_with_a_file_upload_is_covered_once_the_route_has_read_it(flask_app, capsys):
    import io
    data = {"passphrase": "uploadpassphrasecanary", "backup": (io.BytesIO(b"x" * 64), "b.okae")}
    with flask_app.test_request_context("/api/admin/backup/restore", method="POST", data=data,
                                        content_type="multipart/form-data"):
        from flask import request
        assert request.form.get("passphrase") == "uploadpassphrasecanary"      # the route reads it first
        log.error("backup_restore_failed", stderr="bad key uploadpassphrasecanary for archive")
    assert "uploadpassphrasecanary" not in capsys.readouterr().err


def test_a_line_logged_before_the_form_is_read_does_not_freeze_the_list(flask_app, capsys):
    import io
    data = {"passphrase": "latepassphrasecanary", "backup": (io.BytesIO(b"x" * 64), "b.okae")}
    with flask_app.test_request_context("/api/admin/backup/restore", method="POST", data=data,
                                        content_type="multipart/form-data"):
        from flask import request
        log.info("request started")                       # before the route touches the form
        assert request.form.get("passphrase") == "latepassphrasecanary"
        log.error("backup_restore_failed", stderr="bad key latepassphrasecanary")
    assert "latepassphrasecanary" not in capsys.readouterr().err


def test_the_logger_does_not_parse_an_upload_the_route_has_not_read(flask_app, capsys):
    import io
    data = {"passphrase": "unreadformvalue", "backup": (io.BytesIO(b"x" * 64), "b.okae")}
    with flask_app.test_request_context("/api/admin/backup/restore", method="POST", data=data,
                                        content_type="multipart/form-data"):
        from flask import request
        log.info("early line", n=1)
        assert "form" not in request._get_current_object().__dict__, "logging must not trigger the upload parse"
    assert capsys.readouterr().err


def test_the_message_route_and_ids_are_left_alone(flask_app, capsys):
    with flask_app.test_request_context("/api/chat", method="POST", json={"mode": "chat", "message": "fail"}):
        log.error("chat_stream_failed", user_ref=17, exc="upstream said fail")
    rec = _lines(capsys)[0][-1]
    assert rec["msg"] == "chat_stream_failed" and rec["route"] == "/api/chat" and rec["user_ref"] == 17
    assert rec["exc"] == "upstream said [redacted]"


def test_every_string_field_is_capped(capsys):
    log.error("big", exc="x" * 5000, items=["y" * 5000])
    rec = _lines(capsys)[0][-1]
    assert len(rec["exc"]) < 500 and "chars]" in rec["exc"]
    assert len(rec["items"][0]) < 500


def test_logging_outside_a_request_still_works(capsys):
    log.info("idle_tick", n=1, exc="plain text")
    rec = _lines(capsys)[0][-1]
    assert rec["exc"] == "plain text" and "route" not in rec


def test_the_logger_never_raises_on_a_broken_request_body(flask_app, capsys):
    with flask_app.test_request_context("/api/chat", method="POST", data="{not json", content_type="application/json"):
        log.error("still logs", exc="boom")
    assert _lines(capsys)[0][-1]["msg"] == "still logs"


def test_log_exception_exists_and_reports_the_error(capsys):
    try:
        raise ValueError("disk is full")
    except ValueError:
        log.exception("could not save")
    rec = _lines(capsys)[0][-1]
    assert rec["level"] == "ERROR" and rec["exc_type"] == "ValueError" and rec["exc"] == "disk is full"
    log.exception("no active exception")          # must not raise
    log.warning("alias works")
    assert [r["msg"] for r in _lines(capsys)[0]] == ["no active exception", "alias works"]


def test_teacher_account_creation_reports_a_database_failure_cleanly(client, app_ctx, monkeypatch, capsys):
    """The one caller of log.exception: before the fix this path raised AttributeError instead of answering."""
    import app.main as m
    import app.models.database as dbm

    def boom(*_a, **_k):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(m, "_admin_count", lambda: 0)
    monkeypatch.setattr(dbm, "standalone_db", boom)
    client.set_cookie("okae_csrf", "tok_lp")
    r = client.post("/api/setup/create-founder-teacher", headers={"X-CSRF-Token": "tok_lp"},
                    json={"name": "Ms Rivera", "password": "CorrectHorse42x"})
    assert r.status_code == 500 and r.get_json() == {"ok": False, "error": "Could not create account."}
    recs, raw = _lines(capsys)
    assert any(x["msg"] == "setup_create_founder_teacher failed" and x.get("exc_type") == "RuntimeError" for x in recs)
    assert "CorrectHorse42x" not in raw, "a password in the request must never reach the log"


def test_a_failed_word_lookup_does_not_log_the_word(flask_app, monkeypatch, capsys):
    from app.services import vocab

    def boom(messages, *a, **k):
        raise RuntimeError(f"model refused: {messages[-1]['content']}")
    monkeypatch.setattr(vocab, "llm_chat", boom)
    with flask_app.test_request_context("/api/vocab", method="POST", json={"word": "quetzalcanary"}):
        out = vocab.define_and_translate("quetzalcanary", "Spanish")
    assert out["definition"] == ""
    recs, raw = _lines(capsys)
    assert "quetzalcanary" not in raw
    assert any(r["msg"].startswith("vocab_") for r in recs), "the failure itself must still be logged"
    # and outside any request the word is still not a field
    vocab.define_and_translate("quetzalcanary", "Spanish")
    recs2, _raw2 = _lines(capsys)
    assert all("word" not in r for r in recs2)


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
    client.set_cookie("okae_csrf", "tok_lp")
    return uid


def test_a_real_chat_turn_whose_model_error_quotes_the_prompt_leaves_no_child_text_in_the_log(
        client, app_ctx, monkeypatch, capsys):
    """The path a child uses, with the worst failure: the model call dies with an error that quotes the
    whole prompt. The answer stream runs after the route returns, so this also proves the rule holds there."""
    import app.main as m
    monkeypatch.setenv("OKAE_EXTRACT_INSIGHTS", "0")
    monkeypatch.setattr(m, "retrieve", lambda q, **k: {"matched": False, "tightly_grounded": False,
                                                     "context": "", "sources": []}, raising=False)

    def boom(messages, *a, **k):
        # A generator, like the real call: the error surfaces when the stream is read, not when it is made.
        raise RuntimeError("upstream 500 while sending: " + json.dumps(messages, ensure_ascii=False)[:6000])
        yield ""  # pragma: no cover
    monkeypatch.setattr(m, "stream_chat", boom)
    _student(client, "lp_kid1")
    question = "Why does my friend Mateo Quiroz zq9xw cry when we study fractions together?"
    capsys.readouterr()
    r = client.post("/api/chat", json={"message": question}, headers={"X-CSRF-Token": "tok_lp"})
    r.get_data(as_text=True)                       # consume the stream: the model call happens here
    recs, raw = _lines(capsys)
    assert "zq9xw" not in raw and "Mateo Quiroz" not in raw and "study fractions together" not in raw
    assert any(rec["level"] == "ERROR" for rec in recs), "the failure itself must still be logged"


# ---- static guards over every log call in app/ -----------------------------------------------------
_LOG_NAMES = {"log", "_log", "logger"}
_CONTENT_FIELDS = {"word", "message", "text", "query", "question", "transcript", "reply", "answer", "prompt",
                   "content", "raw", "raw_preview", "trigger_text", "about_me", "note", "notes", "body_text",
                   "pin", "password", "passphrase", "token", "setup_code"}


def _log_calls():
    for p in APP_SOURCES:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and isinstance(n.func.value, ast.Name) and n.func.value.id in _LOG_NAMES):
                yield p.relative_to(ROOT), n


def test_every_log_method_used_in_the_app_exists():
    missing = sorted({f"{p}:{n.lineno} .{n.func.attr}" for p, n in _log_calls() if not hasattr(log, n.func.attr)})
    assert not missing, missing


def test_no_log_call_passes_a_field_named_for_content_or_a_secret():
    bad = sorted(f"{p}:{n.lineno} {kw.arg}=" for p, n in _log_calls() for kw in n.keywords
                 if kw.arg in _CONTENT_FIELDS)
    assert not bad, bad


def test_every_log_message_is_a_constant():
    bad = sorted(f"{p}:{n.lineno}" for p, n in _log_calls()
                 if n.func.attr in ("debug", "info", "warn", "warning", "error", "exception")
                 and n.args and not (isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)))
    assert not bad, bad


def test_the_cap_is_small_enough_to_matter():
    assert 100 <= lg._MAX_FIELD_CHARS <= 500
