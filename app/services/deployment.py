"""Deployment-evidence helpers — surfaces a 'share your deployment' card in
the teacher dashboard once the Pi has accumulated enough real classroom use
to make the report meaningful.

Three-path submission so the offline guarantee never breaks:
  - Pi displays a QR code; teacher scans on their phone, GitHub Issue opens
    on the phone with all auto-detectable fields pre-filled.
  - Pi exports a markdown draft the teacher can move via USB / AirDrop /
    email, then submit later from any device with internet.
  - Pi opens the URL directly in a new tab (only works if the Pi happens to
    be online at that moment).

The Pi NEVER auto-submits anything. The teacher reviews and submits manually.

Threshold reasoning:
  50 student-messages × 5 students ≈ "one teacher, one class, one week of
  real use." Below that, the report would be misleadingly thin. Above it,
  the deployment is meaningful enough that a community story exists.

Dismiss-then-rearm: once a teacher dismisses the card, we set a SQLite
timestamp and don't re-show for 60 days. After that the data has grown
enough to be a substantively different story; re-arm and offer again.
"""
from __future__ import annotations

import os
import time
import urllib.parse
from datetime import UTC, datetime

from app.models.database import get_db

# ---------- thresholds + repo coords ----------

MIN_STUDENT_MSGS = 50
MIN_STUDENTS = 5
DISMISS_REARM_SECONDS = 60 * 24 * 60 * 60   # 60 days

# Local-dev override: drops thresholds to 1×1 so the deployment card can be
# previewed without faking 50 chats. Flip via:
#   OKAE_DEPLOY_PREVIEW=1 python -m app.main
# Production (the SD card image) leaves it unset.
if os.environ.get("OKAE_DEPLOY_PREVIEW", "").lower() in ("1", "true", "yes"):
    MIN_STUDENT_MSGS = 1
    MIN_STUDENTS = 1

# Forks override these via env so each fork's button points at the right repo.
REPO_OWNER = os.environ.get("OKAE_REPO_OWNER", "bharathsrivats")
REPO_NAME  = os.environ.get("OKAE_REPO_NAME",  "okae")

DISMISS_KEY = "deployment_card_dismissed_at"   # epoch seconds, stored as text


# ---------- snapshot ----------

def snapshot() -> dict:
    """Compute everything a deployment report needs from the local SQLite.

    Returns a dict with the raw stats AND the pre-filled GitHub URL. Safe to
    return to the teacher's browser — contains no PII (no student names, no
    chat content), only aggregate counts and curriculum metadata.
    """
    db = get_db()

    # v4.2.5 round-22 audit R22#3 LOW — exclude soft-deleted students
    # from the deployment snapshot. Pre-fix the count inflated the
    # "students enrolled" number for up to 7 days (the soft-delete
    # grace window) — minor on its own, but the snapshot is shared
    # outside the school in deployment reports, and a student in
    # grace was being represented to outside readers as still
    # enrolled. Symmetric with admin.py overview (R21#3) and
    # interventions.py (R22#2).
    students = db.execute(
        "SELECT COUNT(*) AS c FROM users WHERE role = 'student' "
        "AND COALESCE(delete_after_ms, 0) = 0"
    ).fetchone()["c"]

    student_msgs = db.execute(
        "SELECT COUNT(*) AS c FROM messages WHERE role = 'user'"
    ).fetchone()["c"]

    tutor_msgs = db.execute(
        "SELECT COUNT(*) AS c FROM messages WHERE role = 'assistant'"
    ).fetchone()["c"]

    exams_created = db.execute(
        "SELECT COUNT(*) AS c FROM mock_exams"
    ).fetchone()["c"] if _table_exists(db, "mock_exams") else 0

    exams_taken = db.execute(
        "SELECT COUNT(*) AS c FROM mock_exam_attempts WHERE submitted_at IS NOT NULL"
    ).fetchone()["c"] if _table_exists(db, "mock_exam_attempts") else 0

    # Curriculum providers — pulled from the Library/sources index. Cheap.
    providers = _detect_providers()

    # Pi unit count is unobservable from the app — we can't tell if this Pi
    # is one of N. Default to 1 with the teacher able to override in the
    # GitHub form. (Don't lie about this; it's exactly the kind of metric
    # the teacher should fill in.)
    pi_units = 1

    pre_filled = {
        "scale":      f"{students} students, {pi_units} Pi"
                     if students > 0 else "",
        "curriculum": providers or "",
    }

    return {
        "ready":           is_ready(students, student_msgs),
        "dismissed_until": _dismissed_until_iso(),
        "students":        students,
        "student_msgs":    student_msgs,
        "tutor_msgs":      tutor_msgs,
        "exams_created":   exams_created,
        "exams_taken":     exams_taken,
        "providers":       providers,
        "pre_filled":      pre_filled,
        "issue_url":       build_issue_url(pre_filled),
        "repo": {"owner": REPO_OWNER, "name": REPO_NAME},
        "thresholds": {
            "min_student_msgs": MIN_STUDENT_MSGS,
            "min_students":     MIN_STUDENTS,
        },
    }


def is_ready(students: int, student_msgs: int) -> bool:
    """Should the share-your-deployment card be visible right now?"""
    if students < MIN_STUDENTS or student_msgs < MIN_STUDENT_MSGS:
        return False
    return not _is_dismissed_and_within_rearm()


def build_issue_url(pre_filled: dict) -> str:
    """Pre-filled GitHub Issue URL for the deployment template."""
    base = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/issues/new"
    params = {"template": "deployment.yml"}
    for k, v in pre_filled.items():
        if v:
            params[k] = v
    return f"{base}?{urllib.parse.urlencode(params)}"


def build_markdown_draft(snap: dict) -> str:
    """Markdown draft of the deployment report — what the teacher downloads
    when they pick the 'Save report' path. Mirrors the GitHub template's
    field set so they can copy-paste into the issue later from any device."""
    ts = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# OKAE Deployment Report (draft)",
        "",
        f"_Drafted on this Pi at {ts}. Submit at:_",
        f"_{snap['issue_url']}_",
        "",
        "## Where",
        "(Country, region, school — fill in)",
        "",
        "## Scale",
        snap["pre_filled"].get("scale") or "(students + Pi units — fill in)",
        "",
        "## Curriculum",
        snap["pre_filled"].get("curriculum") or "(which curriculum pack(s) — fill in)",
        "",
        "## Story",
        "(How is it going? What's working, what surprised you, how students "
        "are responding, any challenges — fill in)",
        "",
        "## Aggregate stats from this Pi",
        f"- Students registered: {snap['students']}",
        f"- Student questions asked: {snap['student_msgs']}",
        f"- Tutor replies: {snap['tutor_msgs']}",
        f"- Mock exams created: {snap['exams_created']}",
        f"- Mock exams taken: {snap['exams_taken']}",
        f"- Curriculum providers loaded: {snap['providers'] or '(none detected)'}",
        "",
        "## Photos",
        "(Drag and drop in the GitHub form — please ensure consent for any "
        "photos of minors)",
        "",
        "---",
        "Generated by OKAE locally. No data left this Pi.",
    ]
    return "\n".join(lines) + "\n"


# ---------- dismiss state ----------

def dismiss() -> None:
    """Teacher clicked 'dismiss' — hide the card for DISMISS_REARM_SECONDS."""
    db = get_db()
    db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (DISMISS_KEY, str(int(time.time()))),
    )
    db.commit()


def _is_dismissed_and_within_rearm() -> bool:
    db = get_db()
    row = db.execute(
        "SELECT value FROM app_settings WHERE key = ?", (DISMISS_KEY,)
    ).fetchone()
    if not row:
        return False
    try:
        ts = int(str(row["value"]).strip())
    except (TypeError, ValueError):
        return False
    return (time.time() - ts) < DISMISS_REARM_SECONDS


def _dismissed_until_iso() -> str | None:
    """ISO timestamp when the dismiss expires, or None if not dismissed."""
    db = get_db()
    row = db.execute(
        "SELECT value FROM app_settings WHERE key = ?", (DISMISS_KEY,)
    ).fetchone()
    if not row:
        return None
    try:
        ts = int(str(row["value"]).strip())
    except (TypeError, ValueError):
        return None
    until = ts + DISMISS_REARM_SECONDS
    if until <= time.time():
        return None
    return datetime.fromtimestamp(until, tz=UTC).isoformat()


# ---------- helpers ----------

def _table_exists(db, name: str) -> bool:
    row = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _detect_providers() -> str:
    """Comma-list of curriculum providers loaded into the Library, e.g.
    'NCERT, OpenStax, Custom'. Reads from the same source index used by
    /api/library so the values stay consistent with what the teacher sees."""
    try:
        from app.services.library import list_sources  # cheap (lru_cached)
        sources = list_sources() or []
        providers = sorted({(s.get("provider") or "").strip()
                            for s in sources if s.get("provider")})
        return ", ".join(p for p in providers if p)
    except Exception:
        return ""
