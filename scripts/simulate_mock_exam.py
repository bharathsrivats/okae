#!/usr/bin/env python3
"""Seed simulated mock-exam attempts for the teacher dashboard demo.

Picks the most recent active exam with at least one question, creates a set
of simulated student attempts with varied answer quality (perfect, strong,
medium, weak), inserts the answers, marks the attempts as `submitted`, then
runs the LLM auto-grader on each so the dashboard's Results modal lights up
with realistic per-student scores + per-question feedback.

Idempotent — re-running re-uses the same student accounts (the
`mock_exam_attempts` table has a UNIQUE(exam_id, user_id) constraint, so
existing attempts are upserted in place rather than duplicated).

Usage:
    .venv/bin/python scripts/simulate_mock_exam.py [--exam-id N]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from app.main import app  # noqa: E402  (creates Flask app + initializes DB)
from app.models.database import get_db  # noqa: E402
from app.services import exams  # noqa: E402

# Per-question answer flavors — cycled through for each simulated student so
# the dashboard shows a realistic spread (perfect, strong, partial, wrong,
# blank) rather than identical responses.
ANSWER_QUALITIES = ["perfect", "strong", "medium", "weak", "wrong", "blank"]


# Each simulated student gets a quality profile (one quality per question).
# Designed to produce a believable score distribution without being uniform.
SIM_PROFILES: list[dict] = [
    {"name": "DEMO-Aarav Sharma",   "grade": "Grade 9",
     "qualities": ["perfect", "perfect", "strong",  "perfect", "strong"]},
    {"name": "DEMO-Maya Okafor",    "grade": "Grade 9",
     "qualities": ["perfect", "strong",  "perfect", "strong",  "medium"]},
    {"name": "DEMO-Jin Park",       "grade": "Grade 9",
     "qualities": ["strong",  "medium",  "strong",  "medium",  "strong"]},
    {"name": "DEMO-Sofia Reyes",    "grade": "Grade 9",
     "qualities": ["medium",  "wrong",   "medium",  "perfect", "medium"]},
    {"name": "DEMO-Noah Müller",    "grade": "Grade 9",
     "qualities": ["medium",  "medium",  "wrong",   "weak",    "weak"]},
    {"name": "DEMO-Priya Krishnan", "grade": "Grade 9",
     "qualities": ["weak",    "wrong",   "weak",    "blank",   "wrong"]},
]


def synth_answer(question: str, expected: str | None, quality: str) -> str:
    """Return a student-style answer of the requested quality.

    No LLM call here — we rely on hand-crafted patterns of distortion that
    map cleanly to what a teacher's grading rubric would catch. Keeps the
    seeder offline + deterministic + fast.
    """
    expected = (expected or "").strip()
    if quality == "blank":
        return ""
    if quality == "perfect":
        return expected if expected else "(thoughtful, fully-worked answer)"
    if quality == "strong":
        # Right answer + mild work shown
        return f"I solved it step by step. Answer: {expected}"
    if quality == "medium":
        # Right method but a slip — chop off the final value if expected is
        # of the form "x = N" or "The numbers are A and B".
        if "=" in expected:
            partial = expected.rsplit("=", 1)[0].strip() + " = ?"
            return f"Set up the equation: {partial}. I got stuck on the last step."
        if expected:
            words = expected.split()
            if len(words) > 3:
                return " ".join(words[: max(2, len(words) // 2)]) + " ..."
            return f"{expected} (not sure if this is right)"
        return "Working shown but unsure of final answer."
    if quality == "weak":
        return "I tried but didn't really get it. Maybe x = 3?"
    if quality == "wrong":
        # Plausibly wrong — wrong arithmetic on the right structure
        if "=" in expected:
            return expected.split("=", 1)[0].strip() + " = 100"
        return "The answer is 42."
    return ""


def get_or_create_user(db, name: str, grade: str) -> int:
    row = db.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
    if row:
        return row["id"]
    cur = db.execute(
        """INSERT INTO users (name, pin_hash, grade, role, created_at, last_login)
           VALUES (?, '$nopin$', ?, 'student', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
        (name, grade),
    )
    return cur.lastrowid


def upsert_attempt(db, exam_id: int, user_id: int) -> int:
    """Create or fetch an attempt row; reset its state if previously graded."""
    db.execute(
        """INSERT INTO mock_exam_attempts (exam_id, user_id, status)
           VALUES (?, ?, 'in_progress')
           ON CONFLICT(exam_id, user_id) DO UPDATE SET
             status        = 'in_progress',
             started_at    = CURRENT_TIMESTAMP,
             submitted_at  = NULL,
             auto_graded_at= NULL,
             total_score   = NULL,
             max_score     = NULL""",
        (exam_id, user_id),
    )
    return db.execute(
        "SELECT id FROM mock_exam_attempts WHERE exam_id=? AND user_id=?",
        (exam_id, user_id),
    ).fetchone()["id"]


def write_answers(db, attempt_id: int, questions, qualities: list[str]) -> None:
    for i, q in enumerate(questions):
        quality = qualities[i] if i < len(qualities) else "medium"
        ans = synth_answer(q["question_text"], q["expected_answer"], quality)
        db.execute(
            """INSERT INTO mock_exam_answers
                 (attempt_id, question_id, student_answer)
               VALUES (?, ?, ?)
               ON CONFLICT(attempt_id, question_id) DO UPDATE SET
                 student_answer = excluded.student_answer,
                 score = NULL, feedback = NULL""",
            (attempt_id, q["id"], ans),
        )


def mark_submitted(db, attempt_id: int) -> None:
    db.execute(
        "UPDATE mock_exam_attempts SET status='submitted', "
        "submitted_at=CURRENT_TIMESTAMP WHERE id=?",
        (attempt_id,),
    )


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--exam-id", type=int,
                   help="Exam to seed against; default = most recent active.")
    args = p.parse_args()

    # Mock-exam grading uses the LLM via Flask's app-context (db handle is
    # request-scoped). Wrap the seeder in app_context so the same code path
    # the dashboard uses can call evaluate_attempt() unchanged.
    ctx = app.app_context()
    ctx.push()
    db = get_db()

    if args.exam_id:
        exam = db.execute(
            "SELECT * FROM mock_exams WHERE id=?",
            (args.exam_id,),
        ).fetchone()
    else:
        exam = db.execute(
            "SELECT * FROM mock_exams WHERE is_active=1 "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not exam:
        print("No exam found. Create one in the admin dashboard first.",
              file=sys.stderr)
        return 1

    questions = db.execute(
        "SELECT id, question_text, expected_answer, points FROM mock_exam_questions "
        "WHERE exam_id=? ORDER BY ordering",
        (exam["id"],),
    ).fetchall()
    if not questions:
        print(f"Exam {exam['id']} has no questions.", file=sys.stderr)
        return 1

    print(f"Seeding attempts on exam #{exam['id']} — {exam['title']}")
    print(f"  {len(questions)} questions, {sum(q['points'] for q in questions)} pts max")
    print(f"  {len(SIM_PROFILES)} simulated students")
    print()

    attempts_to_grade: list[int] = []
    for prof in SIM_PROFILES:
        uid = get_or_create_user(db, prof["name"], prof["grade"])
        attempt_id = upsert_attempt(db, exam["id"], uid)
        write_answers(db, attempt_id, questions, prof["qualities"])
        mark_submitted(db, attempt_id)
        attempts_to_grade.append(attempt_id)
        print(f"  ✓ {prof['name']:<28} attempt={attempt_id}")
    db.commit()

    print(f"\nLLM-grading {len(attempts_to_grade)} attempts (one Q at a time)…")
    for attempt_id in attempts_to_grade:
        ok = exams.evaluate_attempt(attempt_id)
        row = db.execute(
            "SELECT a.user_id, u.name, a.total_score, a.max_score "
            "FROM mock_exam_attempts a JOIN users u ON u.id = a.user_id "
            "WHERE a.id = ?",
            (attempt_id,),
        ).fetchone()
        # v4.2.5 round-6 audit Gen#7 — NULL-guard. Pre-fix
        # `100 * None / 5.0` raised TypeError mid-loop on a failed
        # grading attempt, crashing the seeder before later attempts
        # ran their print line.
        pct = (100 * row["total_score"] / row["max_score"]) \
            if (row["max_score"] and row["total_score"] is not None) else 0
        mark = "✓" if ok else "✗"
        print(f"  {mark} {row['name']:<28} "
              f"{row['total_score']:>5.1f} / {row['max_score']:<5.1f} = {pct:>5.1f}%")

    print(f"\nDashboard: open /admin → Mock exams → 'Results' on '{exam['title']}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
