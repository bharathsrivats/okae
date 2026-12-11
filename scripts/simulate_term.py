#!/usr/bin/env python3
"""Simulate a term of real classroom usage against the live database.

WHY: every test so far exercised a nearly-empty device. Whole classes of bug
only appear with accumulated data — dashboards that were fast with 39 messages
and crawl with 20,000, list endpoints that silently truncate, "last 24h" stats
that quietly go wrong across date boundaries, retention sweeps that never fire,
and safety feeds that bury a real disclosure under routine noise.

This writes DIRECTLY to the DB (no LLM calls) so a term lands in seconds. It is
a load/《shape》generator, not a behaviour test: it answers "what does this
device look like in November?" so we can then look at the UI honestly.

Usage:  PYTHONPATH=. .venv/bin/python -m scripts.simulate_term --days 60
        ... --undo     removes the tagged messages, quiz results and safety rows it created. Mastery
                       rows are updated in place and are NOT reverted by --undo: take a copy of
                       data/tutor.db first, and restore that copy to undo completely.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask  # noqa: E402

from app.models.database import get_db, init_db  # noqa: E402

# A bare Flask context, not app.main: importing the whole application starts the retrieval index and the
# background workers, which must never happen in a second process on the device (memory watchdog).
app = Flask("simulate_term")

TAG = "[sim]"          # marker so --undo can find exactly what we made
random.seed(20260726)  # deterministic: same term every run

TOPICS = [
    ("photosynthesis", "Science"), ("fractions", "Maths"),
    ("the water cycle", "Science"), ("nouns and verbs", "English"),
    ("the mughal empire", "History"), ("ocean tides", "Science"),
    ("long division", "Maths"), ("food chains", "Science"),
    ("place value", "Maths"), ("volcanoes", "Geography"),
]
BOOKS = [("Biology 2e", "OpenStax"), ("Physics", "OpenStax"), ("Prealgebra 2e", "OpenStax"),
         ("NCERT Class 8 Science", "NCERT"), ("NCERT Class 7 Mathematics", "NCERT")]
QUESTIONS = [
    "What is {t}?", "Can you explain {t} again?", "Why does {t} happen?",
    "I don't understand {t}", "Give me an example of {t}",
    "How do I remember {t} for the test?",
]
REPLY = ("Let's break this down step by step. {t} is something we can "
         "understand by looking at what happens first, then what follows. "
         "Quick check: can you tell me one thing you remember about {t}?")


def _students(db):
    return [dict(r) for r in db.execute(
        "SELECT id, name FROM users WHERE role='student' ORDER BY id").fetchall()]


def simulate(days: int) -> None:
    db = get_db()
    studs = _students(db)
    if not studs:
        raise SystemExit("No students seeded — run OKAE_SEED_DEMO=1 python -m scripts.seed_pilot first.")
    now = datetime.now()
    n_sessions = n_msgs = n_quiz = n_safety = 0

    for day in range(days, 0, -1):
        date = now - timedelta(days=day)
        if date.weekday() >= 5:          # weekends off, like a real school
            continue
        # Not everyone shows up every day; a shared device rotates.
        for st in random.sample(studs, k=random.randint(3, min(7, len(studs)))):
            started = date.replace(hour=random.randint(9, 15),
                                   minute=random.randint(0, 59))
            ended = started + timedelta(minutes=random.randint(8, 35))
            cur = db.execute(
                "INSERT INTO sessions (user_id, started_at, ended_at, bridge_summary) "
                "VALUES (?, ?, ?, ?)",
                (st["id"], started.strftime("%Y-%m-%d %H:%M:%S"),
                 ended.strftime("%Y-%m-%d %H:%M:%S"), None))
            sid = cur.lastrowid
            n_sessions += 1

            for turn in range(random.randint(2, 8)):
                topic, subject = random.choice(TOPICS)
                ts = (started + timedelta(minutes=turn * 3)).strftime("%Y-%m-%d %H:%M:%S")
                db.execute(
                    "INSERT INTO messages (session_id, user_id, role, content, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (sid, st["id"], "user",
                     f"{TAG} " + random.choice(QUESTIONS).format(t=topic), ts))
                # Most replies are grounded in a book, as on a real device, so the dashboard's
                # "no curriculum match" figure is plausible rather than 100%.
                grounded = random.random() < 0.72
                src, prov = random.choice(BOOKS)
                db.execute(
                    "INSERT INTO messages (session_id, user_id, role, content, created_at, has_rag, "
                    "rag_confidence, rag_sources) VALUES (?,?,?,?,?,?,?,?)",
                    (sid, st["id"], "assistant", f"{TAG} " + REPLY.format(t=topic), ts,
                     1 if grounded else 0, round(random.uniform(0.18, 0.3), 3) if grounded else None,
                     json.dumps([{"source": src, "page": random.randint(20, 300), "provider": prov,
                                  "type": "curriculum"}]) if grounded else None))
                n_msgs += 2

                # Roughly a third of turns get quizzed, which is what feeds
                # mastery + the heatmap.
                if random.random() < 0.33:
                    correct = random.random() < 0.62
                    db.execute(
                        "INSERT INTO quiz_results (user_id, session_id, concept, question, "
                        "student_answer, correct, difficulty, created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (st["id"], sid, topic, f"{TAG} quiz on {topic}",
                         f"{TAG} answer", 1 if correct else 0,
                         random.choice([2.0, 3.0, 4.0]), ts))
                    n_quiz += 1
                    status = "mastered" if correct and random.random() < 0.5 else (
                        "struggling" if not correct else "learning")
                    db.execute(
                        "INSERT INTO mastery_map (user_id, concept, status, last_attempt) "
                        "VALUES (?,?,?,?) "
                        "ON CONFLICT(user_id, concept) DO UPDATE SET status=excluded.status, "
                        "last_attempt=excluded.last_attempt",
                        (st["id"], topic, status, ts))

            # Safety events are rare but must remain findable months later.
            if random.random() < 0.04:
                sev, et = random.choice([
                    ("low", "off_topic"), ("medium", "jailbreak"),
                    ("critical", "distress"), ("panic", "panic:abuse:en"),
                ])
                db.execute(
                    "INSERT INTO safety_log (user_id, session_id, event_type, severity, "
                    "source, trigger_text, action_taken, created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (st["id"], sid, et, sev, f"{TAG}chat", "", "refusal",
                     ended.strftime("%Y-%m-%d %H:%M:%S")))
                n_safety += 1

    db.commit()
    print(f"Simulated {days} days: {n_sessions} sessions, {n_msgs} messages, "
          f"{n_quiz} quiz results, {n_safety} safety events")


def undo() -> None:
    db = get_db()
    db.execute("DELETE FROM messages WHERE content LIKE ?", (f"{TAG}%",))
    db.execute("DELETE FROM quiz_results WHERE question LIKE ?", (f"{TAG}%",))
    db.execute("DELETE FROM safety_log WHERE source LIKE ?", (f"{TAG}%",))
    db.execute("DELETE FROM sessions WHERE id NOT IN (SELECT DISTINCT session_id FROM messages) "
               "AND ended_at IS NOT NULL")
    db.commit()
    print("Simulated rows removed.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args()
    with app.app_context():
        init_db()
        undo() if a.undo else simulate(a.days)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
