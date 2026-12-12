"""Tiny key-value settings store backed by SQLite. Used for runtime toggles
the teacher can flip from the admin UI without redeploying.

Currently used for:
  - signups_locked: when True, /api/auth/register refuses new student
    accounts. Existing students sign in normally. Teacher creates accounts
    via the CLI (`scripts/create_admin.py`) or by unlocking briefly.
"""
from __future__ import annotations

from app.models.database import get_db


# v4.2.5 round-5 audit Code#11 — app_settings is now declared in
# BASE_SCHEMA and created at init_db() time. The old per-call
# `_ensure_table()` took the writer lock for a no-op CREATE on every
# get/set; gone.
def get_bool(key: str, default: bool = False) -> bool:
    row = get_db().execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    if not row:
        return default
    return str(row["value"]).strip().lower() in ("1", "true", "yes")


def set_bool(key: str, value: bool) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, "1" if value else "0"),
    )
    db.commit()


# v4.2.5 round-18 audit R18#10 MED — string accessors for
# free-form values (per-day upload-bytes counter etc.).
def get(key: str, default: str | None = None) -> str | None:
    row = get_db().execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    return row["value"] if row else default


def set(key: str, value: str) -> None:  # noqa: A001 — mirrors get()
    db = get_db()
    db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    db.commit()


def signups_locked() -> bool:
    # v4.2.4 audit fix L1 — locked-by-default. The previous default
    # let any kid on the captive-portal LAN create an account from the
    # student picker, which is the COPPA "verifiable parental consent"
    # gap the audit flagged. Schools that want self-signup (after-school
    # clubs, demo lab, etc.) can flip the toggle from /admin once enrolled.
    # Existing deployments aren't surprised because the value is persisted
    # in app_settings — the default only matters on a fresh DB.
    return get_bool("signups_locked", default=True)


def set_signups_locked(locked: bool) -> None:
    set_bool("signups_locked", locked)


# ---------------------------------------------------------------------------
# Cached "Today's Path". The plan is composed by the IDLE worker (never on a
# page load — see app/services/idle_worker.py), so the chat page needs
# somewhere to read a previously-computed plan from. Stored per student as
# JSON in app_settings, with the timestamp it was built, so a stale plan can
# be ignored rather than shown as if it were today's.
# ---------------------------------------------------------------------------

_PLAN_KEY = "lesson_plan:%d"
PLAN_TTL_SEC = 20 * 60 * 60      # a school day; a plan from last week is noise


def set_cached_lesson_plan(user_id: int, plan: dict) -> None:
    import json as _json
    import time as _time
    try:
        set(_PLAN_KEY % int(user_id),
            _json.dumps({"at": _time.time(), "plan": plan}))
    except Exception:  # noqa: BLE001 — a cache write must never break a turn
        pass


def get_cached_lesson_plan(user_id: int) -> dict | None:
    import json as _json
    import time as _time
    try:
        raw = get(_PLAN_KEY % int(user_id))
        if not raw:
            return None
        obj = _json.loads(raw)
        if _time.time() - float(obj.get("at", 0)) > PLAN_TTL_SEC:
            return None
        return obj.get("plan")
    except Exception:  # noqa: BLE001
        return None
