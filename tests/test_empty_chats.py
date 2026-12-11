"""'New chat' on an empty chat keeps it, and closed empty chats do not clutter the list.
Seen on Box 2 (2026-11-07): one student's sidebar was a column of "(empty chat)"."""
from app.models.database import get_db
from app.services import history

CSRF = {"X-CSRF-Token": "tok_ec"}


def _student(name):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', 'student', datetime('now'))", (name,))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _login(client, uid):
    with client.session_transaction() as s:
        s["user_id"] = uid
    client.set_cookie("okae_csrf", "tok_ec")


def _say(sid, text):
    db = get_db()
    uid = db.execute("SELECT user_id FROM sessions WHERE id = ?", (sid,)).fetchone()["user_id"]
    db.execute("INSERT INTO messages (session_id, user_id, role, content) VALUES (?, ?, 'user', ?)", (sid, uid, text))
    db.commit()


def test_new_chat_on_an_empty_chat_keeps_it(client, app_ctx):
    uid = _student("ec_one")
    _login(client, uid)
    first = client.post("/api/chats/new", json={}, headers=CSRF).get_json()["session_id"]
    for _ in range(3):
        again = client.post("/api/chats/new", json={}, headers=CSRF).get_json()["session_id"]
        assert again == first
    n = get_db().execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id = ?", (uid,)).fetchone()["n"]
    assert n == 1


def test_new_chat_after_a_real_one_starts_a_fresh_chat(client, app_ctx):
    uid = _student("ec_two")
    _login(client, uid)
    first = client.post("/api/chats/new", json={}, headers=CSRF).get_json()["session_id"]
    _say(first, "What is a noun?")
    second = client.post("/api/chats/new", json={}, headers=CSRF).get_json()["session_id"]
    assert second != first
    listed = history.list_sessions(uid)
    assert sorted(s["id"] for s in listed) == sorted([second, first])   # open empty chat + the real one


def test_closed_empty_chats_are_not_listed(client, app_ctx):
    uid = _student("ec_three")
    old_empty = history.open_session(uid)
    history.close_session(old_empty)
    real = history.open_session(uid)
    _say(real, "hello there")
    ids = [s["id"] for s in history.list_sessions(uid)]
    assert old_empty not in ids and real in ids
