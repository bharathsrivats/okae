"""A GET never changes stored data.

The anti-forgery check (X-CSRF-Token) runs only on POST/PUT/PATCH/DELETE, so any GET that writes
is something a hostile page open on a student's device could trigger in their name. This walks
every GET route in the app's own route table, as a teacher and as a student, and compares a
fingerprint of every table before and after. Append-only audit logs are the one allowed change.
"""
import hashlib
import re

from app.models.database import get_db

AUDIT_TABLES = {"admin_audit", "export_audit", "deletion_audit"}       # reading is audited on purpose


def _user(name, role="student"):
    db = get_db()
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    db.execute("INSERT INTO users (name, pin_hash, role, created_at) VALUES (?, 'x', ?, datetime('now'))", (name, role))
    db.commit()
    return db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()["id"]


def _fingerprint():
    db = get_db()
    out = {}
    for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t in AUDIT_TABLES:
            continue
        rows = db.execute(f"SELECT * FROM {t}").fetchall()
        h = hashlib.sha256(repr(sorted(tuple(r) for r in rows)).encode()).hexdigest()
        out[t] = (len(rows), h)
    return out


def test_no_get_route_writes(client, app_ctx, flask_app):
    teacher = _user("gse_teacher", role="admin")
    student = _user("gse_student")
    db = get_db()
    sid = db.execute("INSERT INTO sessions (user_id) VALUES (?)", (student,)).lastrowid
    db.execute("INSERT INTO messages (session_id, user_id, role, content) VALUES (?, ?, 'user', 'hello')", (sid, student))
    db.commit()
    skip = {"/api/chat/stream"}                       # long-lived streams are not plain reads
    changed = []
    for who in (teacher, student):
        with client.session_transaction() as s:
            s.clear(); s["user_id"] = who
        for r in flask_app.url_map.iter_rules():
            if "GET" not in r.methods or r.rule.startswith("/static") or r.rule in skip:
                continue
            url = re.sub(r"<int:[^>]+>", str(student), r.rule)
            url = re.sub(r"<(?:path:)?[^>]+>", "x", url)
            before = _fingerprint()
            client.get(url)
            after = _fingerprint()
            diff = sorted(t for t in set(before) | set(after) if before.get(t) != after.get(t))
            if diff:
                changed.append((r.rule, "teacher" if who == teacher else "student", diff))
    assert not changed, changed
