"""Teacher accounts managed from the teacher console by the MASTER teacher.

At school activation the activator sets the master teacher's passphrase in /setup. From then on the master
teacher (and only the master teacher) can add teacher accounts, list them and disable them from /admin; before
this module that was possible only from the command line (scripts/create_admin.py).

Who is the master teacher: the user id stored in app_settings['master_admin_id'] (written by the setup wizard
when it creates the founder account). On a box set up before that key existed, it is the lowest-id teacher
account, which is the founder on every box set up through /setup or setup.sh. Any error, a missing row, a
non-teacher row or a disabled row means "not the master" (fail closed).

Every write is all-or-nothing with its audit row: the change and the admin_audit insert share one transaction,
and if the audit row cannot be written the change is rolled back. A passphrase never reaches the audit log.
"""
from __future__ import annotations

import secrets
import string
import unicodedata
from typing import cast

from werkzeug.security import generate_password_hash

from app.models.database import IntegrityError, get_db
from app.services import auth

MASTER_KEY = "master_admin_id"
# Generated passphrases avoid look-alike characters (0/O, 1/l/I) so a teacher can copy one off the screen.
_ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")


class TeacherAccountError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def master_id() -> int | None:
    """The master teacher's user id, or None if it cannot be decided."""
    try:
        db = get_db()
        row = db.execute("SELECT value FROM app_settings WHERE key = ?", (MASTER_KEY,)).fetchone()
        if row and str(row["value"]).strip().isdigit():
            return int(str(row["value"]).strip())
        row = db.execute("SELECT MIN(id) AS id FROM users WHERE role = 'admin'").fetchone()
        return int(row["id"]) if row and row["id"] is not None else None
    except Exception:  # noqa: BLE001 - undecidable means nobody is the master
        return None


def is_master(user: dict | None) -> bool:
    try:
        if not user or user.get("role") != "admin" or user.get("is_locked"):
            return False
        mid = master_id()
        return mid is not None and int(cast(int, user.get("id"))) == mid
    except Exception:  # noqa: BLE001
        return False


def record_master(conn, user_id: int) -> None:
    """Called by the setup wizard inside its own transaction, so the founder and the key land together."""
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (MASTER_KEY, str(int(user_id))))


def generate_passphrase(length: int = 14) -> str:
    for _ in range(100):
        pw = "".join(secrets.choice(_ALPHABET) for _ in range(length))
        if (auth.TEACHER_PASSWORD_ALPHA_RE.search(pw) and auth.TEACHER_PASSWORD_DIGIT_RE.search(pw)
                and pw.lower() not in auth.TEACHER_PASSWORD_BLACKLIST):
            return pw
    raise TeacherAccountError("Could not generate a passphrase.", 500)


def list_teachers() -> list[dict]:
    mid = master_id()
    rows = get_db().execute(
        "SELECT id, name, is_locked, must_change_password, created_at, last_login "
        "FROM users WHERE role = 'admin' ORDER BY id").fetchall()
    return [{
        "id": r["id"], "name": r["name"], "disabled": bool(r["is_locked"]),
        "must_change_password": bool(r["must_change_password"]), "is_master": r["id"] == mid,
        "created_at": r["created_at"], "last_login": r["last_login"],
    } for r in rows]


def _clean_name(name) -> str:
    if not isinstance(name, str):
        raise TeacherAccountError("Name must be 1-40 letters, digits, spaces, or - ' .")
    name = unicodedata.normalize("NFKC", name.strip())
    if not auth.NAME_RE.match(name):
        raise TeacherAccountError("Name must be 1-40 letters, digits, spaces, or - ' .")
    return name


def create_teacher(name, password, *, audit_record) -> tuple[dict, str | None]:
    """Create a teacher. Returns (teacher, generated_passphrase_or_None). `audit_record` is audit.record,
    passed in so a failure to write the audit row rolls the account back."""
    name = _clean_name(name)
    generated = None
    if password is None or password == "":
        password = generated = generate_passphrase()
    if not isinstance(password, str):
        raise TeacherAccountError("Teacher password must be 12-128 characters.")
    try:
        auth._validate_teacher_password(password)
    except auth.AuthError as exc:
        raise TeacherAccountError(str(exc)) from None
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
        raise TeacherAccountError("That name is already taken. Pick a different sign-in name.", 409)
    try:
        cur = db.execute(
            "INSERT INTO users (name, pin_hash, role, must_change_password) VALUES (?, ?, 'admin', 1)",
            (name, generate_password_hash(password)))
        uid = cur.lastrowid
        # The audit insert joins this open transaction and commits both; None means it failed.
        audit_id = audit_record("teacher.create", target_kind="user", target_id=uid, target_name=name,
                                note="passphrase generated" if generated else "passphrase set by activator")
        if not audit_id:
            raise TeacherAccountError("The audit log could not be written, so nothing was changed.", 503)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise TeacherAccountError("That name is already taken. Pick a different sign-in name.", 409) from None
    except Exception:
        db.rollback()
        raise
    row = db.execute("SELECT id, name, is_locked FROM users WHERE id = ?", (uid,)).fetchone()
    if not row or row["is_locked"]:
        raise TeacherAccountError("Could not create account.", 500)
    return {"id": row["id"], "name": row["name"], "disabled": False, "is_master": False,
            "must_change_password": True}, generated


def disable_teacher(user_id: int, actor: dict, *, audit_record) -> dict:
    db = get_db()
    row = db.execute("SELECT id, name, role, is_locked FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row or row["role"] != "admin":
        raise TeacherAccountError("Teacher not found.", 404)
    if row["id"] == master_id() or row["id"] == actor.get("id"):
        raise TeacherAccountError("The master teacher account cannot be disabled.", 403)
    try:
        # delete_after_ms = 0: a pending soft-delete lets a correct passphrase revive a locked row at login.
        db.execute("UPDATE users SET is_locked = 1, delete_after_ms = 0 WHERE id = ? AND role = 'admin'",
                   (row["id"],))
        audit_id = audit_record("teacher.disable", target_kind="user", target_id=row["id"],
                                target_name=row["name"], before={"disabled": bool(row["is_locked"])},
                                after={"disabled": True})
        if not audit_id:
            raise TeacherAccountError("The audit log could not be written, so nothing was changed.", 503)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"id": row["id"], "name": row["name"], "disabled": True}
