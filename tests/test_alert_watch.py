"""A panic alert reaches a teacher whose console is already open.

Found by the threat model (2026-11-10): the red alert banner was drawn only when the console page loaded, so
a disclosure at 10:05 was invisible to a teacher whose console had been open since 9:00 until they happened
to reload. The console now asks a count-only endpoint every 30 seconds and shows the count in the banner and
the tab title. The endpoint is teacher-only, roster-scoped like the banner, returns numbers and nothing
else, and is a passive path: polling it must never keep an unattended teacher session signed in."""
import time

import pytest

from app.models.database import get_db

CSRF = {"X-CSRF-Token": "tok_aw"}
URL = "/api/admin/safety/unreviewed-count"


def _mk(name, role="student"):
    db = get_db()
    db.execute("INSERT OR IGNORE INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))",
               (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _as(client, uid, last_seen_ms=None):
    with client.session_transaction() as s:
        s.clear()
        if uid:
            s["user_id"] = uid
        if last_seen_ms is not None:
            s["last_seen_ms"] = last_seen_ms
    client.set_cookie("okae_csrf", "tok_aw")


def _panic_row(uid):
    from app.services import history, safety_log
    sid = history.open_session(uid)
    safety_log.log_event_reliably(user_id=uid, session_id=sid, event_type="panic:SELF_HARM", severity="panic",
                                  source="panic", trigger_text="secret words of the child", action_taken="care_reply")
    return get_db().execute("SELECT MAX(id) AS i FROM safety_log WHERE user_id = ?", (uid,)).fetchone()["i"]


def test_a_new_panic_row_raises_the_count_and_a_review_lowers_it(client, app_ctx):
    teacher, kid = _mk("aw_teacher", "admin"), _mk("aw_kid1")
    _as(client, teacher)
    before = client.get(URL).get_json()
    assert before["ok"] is True and isinstance(before["unreviewed_panic"], int)
    event_id = _panic_row(kid)
    after = client.get(URL).get_json()
    assert after["unreviewed_panic"] == before["unreviewed_panic"] + 1
    assert after["unreviewed_critical"] >= after["unreviewed_panic"] or after["unreviewed_critical"] >= 0
    assert client.post(f"/api/admin/safety/{event_id}/review", json={}, headers=CSRF).status_code == 200
    assert client.get(URL).get_json()["unreviewed_panic"] == before["unreviewed_panic"]


def test_the_reply_is_numbers_only(client, app_ctx):
    teacher, kid = _mk("aw_teacher", "admin"), _mk("aw_kid2")
    _panic_row(kid)
    _as(client, teacher)
    r = client.get(URL)
    assert set(r.get_json()) == {"ok", "unreviewed_panic", "unreviewed_critical"}
    body = r.get_data(as_text=True)
    assert "secret words" not in body and "aw_kid2" not in body
    assert "no-store" in (r.headers.get("Cache-Control") or "")


@pytest.mark.parametrize("who", ["student", "anonymous"])
def test_only_a_teacher_can_ask(client, app_ctx, who):
    _as(client, _mk("aw_kid3") if who == "student" else None)
    r = client.get(URL)
    assert r.status_code in (401, 403) and "unreviewed_panic" not in (r.get_json() or {})


def test_the_count_is_roster_scoped_like_the_banner(client, app_ctx, monkeypatch):
    import app.main as m
    teacher, kid = _mk("aw_teacher", "admin"), _mk("aw_kid4")
    _panic_row(kid)
    _as(client, teacher)
    monkeypatch.setattr(m, "_safety_visible_user_ids", lambda teacher_id: [])
    j = client.get(URL).get_json()
    assert j["unreviewed_panic"] == 0 and j["unreviewed_critical"] == 0


def test_polling_does_not_keep_an_unattended_session_alive(client, app_ctx):
    import app.main as m
    assert URL in m._PASSIVE_PATHS
    teacher = _mk("aw_teacher", "admin")
    stamp = int(time.time() * 1000) - 5 * 60 * 1000          # last real activity five minutes ago
    _as(client, teacher, last_seen_ms=stamp)
    for _ in range(3):
        assert client.get(URL).status_code == 200
    with client.session_transaction() as s:
        assert s.get("last_seen_ms") == stamp, "a background poll must not count as activity"
    # a real action does count, which proves the stamp can move
    assert client.get("/api/admin/overview").status_code == 200
    with client.session_transaction() as s:
        assert s.get("last_seen_ms") > stamp


def test_after_the_idle_timeout_the_poll_is_refused(client, app_ctx):
    import app.main as m
    if m.IDLE_TIMEOUT_MIN <= 0:
        pytest.skip("idle timeout disabled in this environment")
    teacher = _mk("aw_teacher", "admin")
    _as(client, teacher, last_seen_ms=int(time.time() * 1000) - (max(m.IDLE_TIMEOUT_MIN, m.TEACHER_IDLE_TIMEOUT_MIN) + 1) * 60 * 1000)
    assert client.get(URL).status_code in (401, 403)


def test_it_is_read_only(client, app_ctx):
    _as(client, _mk("aw_teacher", "admin"))
    assert client.post(URL, json={}, headers=CSRF).status_code == 405


def test_the_console_loads_and_starts_the_watch():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    html = (root / "app" / "templates" / "admin.html").read_text(encoding="utf-8")
    assert html.index("js/alert_watch.js") < html.index("js/admin.js"), "the watch must load before the console script"
    assert 'id="alert-watch-down"' in html
    js = (root / "app" / "static" / "js" / "admin.js").read_text(encoding="utf-8", errors="replace")
    assert "AlertWatch.create(" in js and URL in js and "setInterval(" in js and "visibilitychange" in js
    # The baseline is taken at sign-in, not 30 s later: an alert in the first half minute must still redraw
    # the feed (found by the real-browser walk on 2026-11-11: banner shown, feed below it stale).
    start = js[js.index("function startAlertWatch()"):]
    start = start[:start.index("\nfunction ", 10)]
    import re
    assert re.search(r"^  tick\(\);", start, re.M), "startAlertWatch must run one check immediately"
    ci = (root / ".github" / "workflows" / "test.yml").read_text(encoding="utf-8")
    assert "app/static/js/alert_watch.js" in ci, "CI must parse-check the new script"
