#!/usr/bin/env python3
"""Seed the clean PILOT ship-state into tutor.db.

Produces exactly what a pilot unit should boot with:
  * ONE default teacher account — name "teacher", password "okae-teacher",
    flagged `must_change_password=1` so the dashboard stays locked behind a
    "set your own password" screen until the teacher rotates the documented
    default (see Tech Spec "Setup / Initial Login").
  * TEN curated demo students (PIN 1234) with diverse, realistic profiles, so a deployer can see
    personalization, geo-localization, and translation working immediately.
  * Student self-signup LOCKED, so no stray accounts appear until the teacher
    runs "Reset registration" (which purges the demo students and unlocks
    signup for the real class).

Idempotent: safe to re-run; it purges every existing student first, then
recreates the ten demos and re-asserts the default teacher.

The demo students and the signup lock come ONLY with OKAE_SEED_DEMO=1. Without it (the classroom
default, and what okae-firstboot.sh runs on a classroom box) the seed is the teacher account alone,
no students, and the signup setting is left to the app and the teacher.

Usage:  OKAE_SEED_DEMO=1 .venv/bin/python -m scripts.seed_pilot     (demonstration box)
        .venv/bin/python -m scripts.seed_pilot                      (classroom: teacher only)
The purge_students() helper is imported by the app's /api/admin/reset-registration
endpoint so the in-app reset and this seed share one code path.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from werkzeug.security import generate_password_hash

from app.models.database import get_db, init_db
from app.services import settings as settings_svc

DEFAULT_TEACHER_NAME = "teacher"
# Round-4 security audit P0 — a password published in the repo is not a
# secret on a shared classroom Wi-Fi. okae-firstboot.sh generates a random
# per-device password and passes it here; the literal below is only the
# developer-workstation fallback for `python -m scripts.seed_pilot` on a
# machine that isn't a shipping device.
import os as _os

DEFAULT_TEACHER_PASSWORD = _os.environ.get(
    "OKAE_SEED_TEACHER_PASSWORD", "okae-teacher")

# Ten curated demo students. learning_style uses only the three retained modes
# (balanced / step-by-step / real-life-examples). geo drives local-example
# personalization; language 'es' on Diego exercises the translation path.
DEMO_STUDENTS = [
    # name, grade, country, region, language, style, about_me
    ("Aanya Mehta",      "Grade 6",  "India",   "Maharashtra", "en", "balanced",
     "Loves drawing. Mom is a doctor. Curious about how things work. Finds maths a bit scary but tries hard."),
    ("Nakato Achieng",   "Grade 5",  "Uganda",  "Kampala",     "en", "real-life-examples",
     "Loves singing and playing football. Wants to be a nurse like the one at her clinic. Learns best from real examples."),
    ("Okello Ssemwanga", "Grade 8",  "Uganda",  "Gulu",        "en", "step-by-step",
     "Enjoys fixing radios and building things from scrap. Dreams of becoming an engineer. Likes clear steps."),
    ("Wanjiru Kamau",    "Grade 7",  "Kenya",   "Nairobi",     "en", "balanced",
     "Helps her younger sister with homework every evening. Loves science and telling stories."),
    ("Diego Ramirez",    "Grade 8",  "Mexico",  "Oaxaca",      "es", "real-life-examples",
     "Quiere ser ingeniero aeroespacial. Loves aeroplanes and the night sky. Prefers Spanish."),
    ("Marcus Johnson",   "Grade 9",  "United States", "Georgia", "en", "step-by-step",
     "Plays basketball. Wants to be an electrical engineer. Strong in maths, likes worked steps."),
    ("Priya Sharma",     "Grade 4",  "India",   "Tamil Nadu",  "en", "real-life-examples",
     "Loves animals and colouring. New to English and very curious about everything."),
    ("Emma Williams",    "Grade 11", "United Kingdom", "Manchester", "en", "balanced",
     "Studying for her exams. Strong in maths and chemistry, wants to study medicine."),
    ("Amara Okafor",     "Grade 6",  "Nigeria", "Lagos",       "en", "step-by-step",
     "Loves reading and school debate club. Wants to be a lawyer. Likes things explained in order."),
    ("Lin Mei",          "Grade 10", "Singapore", "",          "en", "balanced",
     "Enjoys chemistry, puzzles, and badminton. Aims for a scholarship."),
]


def purge_students(conn) -> int:
    """Delete every student and all their owned rows. Returns count removed.
    Shared by the seed and the in-app 'Reset registration' action."""
    ids = [r["id"] for r in conn.execute("SELECT id FROM users WHERE role='student'")]
    if not ids:
        return 0
    qmarks = ",".join("?" * len(ids))
    for tbl, col in [
        ("messages", "user_id"), ("sessions", "user_id"), ("student_insights", "user_id"),
        ("mastery_map", "user_id"), ("quiz_results", "user_id"), ("vocab", "user_id"),
        ("scheduled_reviews", "user_id"), ("teacher_notes", "user_id"),
        ("safety_log", "user_id"), ("projects", "user_id"),
    ]:
        try:
            conn.execute(f"DELETE FROM {tbl} WHERE {col} IN ({qmarks})", ids)  # table and column names are fixed literals; ids are bound  # nosec B608
        except Exception:
            pass  # table may not exist on older schemas; best-effort
    conn.execute(f"DELETE FROM users WHERE id IN ({qmarks})", ids)  # table and column names are fixed literals; ids are bound  # nosec B608
    return len(ids)


def upsert_default_teacher(conn) -> None:
    row = conn.execute("SELECT id FROM users WHERE role='admin' AND lower(name)=?",
                       (DEFAULT_TEACHER_NAME,)).fetchone()
    pwhash = generate_password_hash(DEFAULT_TEACHER_PASSWORD)
    if row:
        conn.execute("UPDATE users SET name=?, pin_hash=?, must_change_password=1, is_locked=0, "
                     "failed_login_count=0, lockout_until_ms=0 WHERE id=?",
                     (DEFAULT_TEACHER_NAME, pwhash, row["id"]))
    else:
        conn.execute(
            "INSERT INTO users (name, pin_hash, role, must_change_password, created_at) "
            "VALUES (?, ?, 'admin', 1, CURRENT_TIMESTAMP)",
            (DEFAULT_TEACHER_NAME, pwhash))
    # Remove any OTHER admin accounts so the pilot ships with exactly one teacher.
    conn.execute("DELETE FROM users WHERE role='admin' AND lower(name)!=?", (DEFAULT_TEACHER_NAME,))


def seed_demo_students(conn) -> None:
    pin = generate_password_hash("1234")
    for name, grade, country, region, lang, style, about in DEMO_STUDENTS:
        conn.execute(
            "INSERT INTO users (name, pin_hash, role, grade, geo_country, geo_region, "
            "language, learning_style, about_me, translation_mode, created_at) "
            "VALUES (?, ?, 'student', ?, ?, ?, ?, ?, ?, 'auto', CURRENT_TIMESTAMP)",
            (name, pin, grade, country, region, lang, style, about))


def main() -> int:
    init_db()
    from app.main import app
    with app.app_context():
        conn = get_db()
        demo = _os.environ.get("OKAE_SEED_DEMO", "0").strip() == "1"
        removed = purge_students(conn)
        upsert_default_teacher(conn)
        if demo:
            seed_demo_students(conn)
        conn.commit()
        if demo:
            settings_svc.set_signups_locked(True)
        n_students = conn.execute("SELECT COUNT(*) c FROM users WHERE role='student'").fetchone()["c"]
        n_admins = conn.execute("SELECT COUNT(*) c FROM users WHERE role='admin'").fetchone()["c"]
    print(f"{'Demo' if demo else 'Classroom'} seed complete: purged {removed} old students; "
          f"{n_students} demo students, {n_admins} teacher"
          f"{', signups LOCKED' if demo else ''}.")
    print(f"Default teacher login: '{DEFAULT_TEACHER_NAME}' / '{DEFAULT_TEACHER_PASSWORD}' "
          f"(must change on first login).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
