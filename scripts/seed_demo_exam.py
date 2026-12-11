#!/usr/bin/env python3
"""Add one mock exam, with graded attempts, so the teacher console's Exams card has something to show.

    PYTHONPATH=. .venv/bin/python -m scripts.seed_demo_exam            add it (does nothing if it exists)
    PYTHONPATH=. .venv/bin/python -m scripts.seed_demo_exam --undo     remove the exam and its attempts

Writes straight to the database through standalone_db (no application import, so the retrieval index
is never loaded in a second process on the device). Scores and feedback are simulated for the demo
class; the questions and expected answers are ordinary curriculum content.
"""
from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.database import init_db, standalone_db  # noqa: E402

TITLE = "Science and Maths Check: Week 6 (demo class)"
QUESTIONS = [
    ("What do plants need to make their own food, and what do they give out?",
     "Sunlight, water and carbon dioxide; they give out oxygen.", "photosynthesis", 20),
    ("Put these in order, smallest to largest: 3/4, 1/2, 5/8.",
     "1/2, 5/8, 3/4", "fractions", 20),
    ("Name the three main steps of the water cycle.",
     "Evaporation, condensation and precipitation.", "the water cycle", 20),
    ("A rectangle is 8 cm long and 5 cm wide. What is its area?",
     "40 square centimetres.", "area", 20),
    ("Why do the days get longer in summer?",
     "Earth's axis is tilted, so in summer our half of Earth leans toward the Sun for more hours.", "seasons", 20),
]
FEEDBACK = {
    "high": "Correct and clearly explained. Well done.",
    "mid": "Mostly right. One part is missing; check the expected answer and try again.",
    "low": "Not quite. Re-read the section on this topic, then ask the tutor to explain it another way.",
}


def seed() -> None:
    rnd = random.Random(20261112)
    with standalone_db() as c:
        if c.execute("SELECT 1 FROM mock_exams WHERE title = ?", (TITLE,)).fetchone():
            print("Exam already present; nothing to do.")
            return
        teacher = c.execute("SELECT id FROM users WHERE role = 'admin' ORDER BY id LIMIT 1").fetchone()
        students = [r["id"] for r in c.execute("SELECT id FROM users WHERE role = 'student' ORDER BY id")]
        if not students:
            raise SystemExit("No students on this device.")
        now = datetime.now()
        cur = c.execute(
            "INSERT INTO mock_exams (title, subject, grade, duration_min, total_points, instructions, created_by, "
            "due_at, is_active, created_at) VALUES (?,?,?,?,?,?,?,?,1,?)",
            (TITLE, "Science and Maths", "Grade 6", 30, 100,
             "Answer each question in one or two sentences. You may ask the tutor for help before you begin.",
             teacher["id"] if teacher else None, (now + timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S"),
             (now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S")))
        exam_id = cur.lastrowid
        qids = []
        for i, (text, expected, concept, pts) in enumerate(QUESTIONS, 1):
            qcur = c.execute(
                "INSERT INTO mock_exam_questions (exam_id, ordering, question_text, expected_answer, rubric, points, concept) "
                "VALUES (?,?,?,?,?,?,?)", (exam_id, i, text, expected, f"Full marks for: {expected}", pts, concept))
            qids.append((qcur.lastrowid, pts))
        taking = students[: max(6, int(len(students) * 0.75))]
        for n, uid in enumerate(taking):
            ability = rnd.choice([0.45, 0.6, 0.7, 0.8, 0.9])
            started = now - timedelta(days=rnd.randint(1, 3), hours=rnd.randint(0, 5))
            submitted = started + timedelta(minutes=rnd.randint(12, 28))
            total = 0.0
            acur = c.execute(
                "INSERT INTO mock_exam_attempts (exam_id, user_id, started_at, status) VALUES (?,?,?, 'in_progress')",
                (exam_id, uid, started.strftime("%Y-%m-%d %H:%M:%S")))
            aid = acur.lastrowid
            for qid, pts in qids:
                r = rnd.random()
                score = float(pts) if r < ability else (pts / 2 if r < ability + 0.2 else 0.0)
                total += score
                tier = "high" if score == pts else ("mid" if score else "low")
                c.execute(
                    "INSERT INTO mock_exam_answers (attempt_id, question_id, student_answer, score, feedback, answered_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (aid, qid, "(answer recorded)", score, FEEDBACK[tier], submitted.strftime("%Y-%m-%d %H:%M:%S")))
            c.execute(
                "UPDATE mock_exam_attempts SET submitted_at = ?, auto_graded_at = ?, total_score = ?, max_score = ?, "
                "status = 'graded' WHERE id = ?",
                (submitted.strftime("%Y-%m-%d %H:%M:%S"), submitted.strftime("%Y-%m-%d %H:%M:%S"),
                 total, float(sum(p for _q, p in qids)), aid))
        c.commit()
        print(f"Added exam {exam_id} with {len(QUESTIONS)} questions and {len(taking)} graded attempts.")


def undo() -> None:
    with standalone_db() as c:
        c.execute("DELETE FROM mock_exams WHERE title = ?", (TITLE,))   # questions, attempts, answers cascade
        c.commit()
        print("Demo exam removed.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args()
    init_db()
    undo() if a.undo else seed()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
