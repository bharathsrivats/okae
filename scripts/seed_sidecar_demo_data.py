#!/usr/bin/env python3
"""Seed plausible sidecar demo data for STRESS-* students.

OKAE's stress-test scripts only emulate chat turns; they never touch the
quiz, vocab, insights, or mastery flows. So the v4 features that READ
those tables ("What the tutor knows about you", weekly report, mastery
heatmap) have nothing to display unless this script has been run.

This script fills in realistic-looking signals for each STRESS-* user so
the dashboard has visible data to demo. Idempotent — running it twice
won't duplicate rows. Safe to re-run after every demo refresh.

Usage:
    python -m scripts.seed_sidecar_demo_data
"""
from __future__ import annotations

import datetime as _dt
import random
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB   = REPO / "data" / "tutor.db"


# Per-student plausible content. Topics + concepts skew to each student's
# grade so the data reads as authentic rather than generic.
PROFILES = {
    "STRESS-Aanya Mehta": {  # Grade 6, India
        "insights": [
            "Aanya is strongest on multi-step word problems and weakest on long-division "
            "fractions. She prefers real-life examples (cooking, money) — abstract notation "
            "loses her quickly. Two-thirds of her sessions involve math; she rarely opens "
            "humanities or science.",
        ],
        "mastery": [
            ("decimals",          "mastered",   5),
            ("long division",     "struggling", 0),
            ("equivalent fractions", "learning", 2),
            ("perimeter",         "mastered",   4),
            ("area",              "learning",   3),
        ],
        "quizzes": [   # (concept, question, student_ans, correct, error_type, difficulty, confidence)
            ("decimals",          "What is 0.5 + 0.25?", "0.75",  1, None,           "easy",   4),
            ("decimals",          "What is 1.2 × 3?",    "3.6",   1, None,           "medium", 4),
            ("long division",     "Divide 144 by 12",    "11",    0, "off-by-one",   "medium", 3),
            ("long division",     "Divide 96 by 8",      "12",    1, None,           "easy",   2),
            ("equivalent fractions", "Is 2/4 the same as 1/2?", "yes", 1, None,     "easy",   4),
            ("perimeter",         "Perimeter of a 5×3 rectangle?", "16", 1, None,    "easy",   5),
        ],
        "vocab": [
            ("denominator", "the bottom number of a fraction"),
            ("equilateral", "having all sides of equal length"),
            ("perimeter",   "the distance around a shape"),
            ("quotient",    "the result of a division"),
        ],
    },
    "STRESS-Marcus Johnson": {  # Grade 9, US
        "insights": [
            "Marcus does very well on physics word problems and on concept questions in biology "
            "but consistently drops marks in algebra when he tries to skip showing his work. "
            "He's been working on Newton's laws for two weeks and is nearing mastery on F=ma.",
        ],
        "mastery": [
            ("Newton's laws",     "mastered",   6),
            ("F = ma",            "mastered",   5),
            ("solving for x",     "learning",   3),
            ("photosynthesis",    "mastered",   4),
            ("cellular respiration", "learning", 2),
        ],
        "quizzes": [
            ("Newton's laws",     "First law in your own words?", "Object stays at rest unless forced", 1, None, "medium", 5),
            ("F = ma",            "If F=20N, m=4kg, a=?", "5 m/s²", 1, None, "medium", 4),
            ("solving for x",     "Solve 3x + 6 = 18",  "x = 4", 1, None, "easy", 3),
            ("solving for x",     "Solve 2x − 5 = 11",  "x = 6", 0, "skipped a step", "medium", 4),
            ("photosynthesis",    "Inputs to photosynthesis?", "CO2, water, sunlight", 1, None, "easy", 5),
        ],
        "vocab": [
            ("acceleration", "the rate at which velocity changes"),
            ("photosynthesis", "the process plants use to make food from sunlight"),
            ("velocity",     "speed in a specific direction"),
            ("chlorophyll",  "the green pigment in plants that captures light"),
        ],
    },
    "STRESS-Wanjiru Kamau": {  # Grade 7, Kenya
        "insights": [
            "Wanjiru is curious — she asks 'why?' more than most students and pushes past "
            "every first answer. She's stronger in life sciences than physical sciences. Reads "
            "in Swahili and English; switches mid-sentence comfortably.",
        ],
        "mastery": [
            ("ecosystems",    "mastered",   5),
            ("food chains",   "mastered",   4),
            ("water cycle",   "learning",   3),
            ("rock cycle",    "struggling", 0),
            ("Kiswahili idioms", "learning", 2),
        ],
        "quizzes": [
            ("ecosystems",   "Producer in a savanna ecosystem?", "grass", 1, None, "easy", 5),
            ("food chains",  "What eats a zebra?", "lion", 1, None, "easy", 5),
            ("water cycle",  "What is condensation?", "water turning to vapor", 0, "reversed direction", "medium", 3),
            ("rock cycle",   "How does sediment become sedimentary rock?", "it gets squished", 0, "missing 'compaction + cementation'", "hard", 2),
        ],
        "vocab": [
            ("ecosystem",   "a community of living and non-living things in an environment"),
            ("producer",    "an organism that makes its own food (like a plant)"),
            ("herbivore",   "an animal that eats only plants"),
            ("sediment",    "small bits of rock or soil carried by water or wind"),
        ],
    },
    "STRESS-Sanjay Iyer": {  # Grade 8
        "insights": [
            "Sanjay learns fast but second-guesses correct answers. He'd benefit from "
            "confidence-building work — he often answers right and then changes to wrong.",
        ],
        "mastery": [
            ("ratios",       "mastered",  4),
            ("proportions",  "learning",  2),
            ("history of India 1857", "mastered", 3),
            ("history of India 1947", "mastered", 3),
        ],
        "quizzes": [
            ("ratios",       "Ratio of 6 : 9 in simplest form?", "2 : 3", 1, None, "easy", 5),
            ("proportions",  "If 4/6 = x/9, what is x?", "6", 1, None, "medium", 2),
            ("history of India 1947", "Year of Indian independence?", "1947", 1, None, "easy", 5),
        ],
        "vocab": [
            ("proportion", "a statement that two ratios are equal"),
            ("partition",  "the division of British India into India and Pakistan in 1947"),
        ],
    },
    "STRESS-Emma Williams": {  # Grade 11, UK
        "insights": [
            "Emma is targeting A-level maths and physics. She's at university-prep depth on "
            "calculus fundamentals (derivatives are solid; integration by parts is shaky) and "
            "comfortable reading dense textbook prose. She prefers being shown the reasoning "
            "first, then practicing — Socratic mode works well for her.",
        ],
        "mastery": [
            ("derivatives",          "mastered",   7),
            ("chain rule",           "mastered",   5),
            ("integration by parts", "struggling", 0),
            ("kinematics",           "mastered",   6),
            ("electric fields",      "learning",   3),
        ],
        "quizzes": [
            ("derivatives",          "d/dx of x³ + 2x?",          "3x² + 2",  1, None,            "easy",   5),
            ("derivatives",          "d/dx of sin(x)?",           "cos(x)",   1, None,            "easy",   5),
            ("chain rule",           "d/dx of (3x+2)⁴?",          "12(3x+2)³", 1, None,           "medium", 4),
            ("integration by parts", "∫ x·e^x dx?",               "x·e^x − e^x + C", 0, "missed the +C", "hard",  2),
            ("integration by parts", "∫ x·cos(x) dx?",            "x·sin(x) + cos(x) + C", 0, "sign error", "hard", 2),
            ("kinematics",           "v² = u² + 2as. Solve for s.", "s = (v²−u²)/(2a)", 1, None, "medium", 4),
            ("electric fields",      "Field around a point charge?", "E = kQ/r²", 1, None, "medium", 3),
        ],
        "vocab": [
            ("derivative",   "the rate of change of a function"),
            ("integration",  "the reverse of differentiation; finding the area under a curve"),
            ("kinematics",   "the branch of physics describing motion (without forces)"),
            ("kinetic",      "relating to motion; a moving object has kinetic energy"),
            ("Newtonian",    "based on Newton's laws of motion"),
        ],
    },
}


def _today_minus(days: int) -> str:
    return (_dt.datetime.now() - _dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _seed_for_user(con: sqlite3.Connection, uid: int, profile: dict) -> tuple[int, int, int, int]:
    n_ins = n_quiz = n_vocab = n_mast = 0

    # ---- insights -----------------------------------------------------------
    existing_ins = con.execute(
        "SELECT COUNT(*) FROM student_insights WHERE user_id = ?", (uid,)
    ).fetchone()[0]
    if existing_ins == 0:
        for i, txt in enumerate(profile["insights"]):
            con.execute(
                "INSERT INTO student_insights (user_id, insight_text, extracted_at) "
                "VALUES (?, ?, ?)",
                (uid, txt, _today_minus(2 + i)),
            )
            n_ins += 1

    # ---- mastery_map ---------------------------------------------------------
    existing_mast = con.execute(
        "SELECT COUNT(*) FROM mastery_map WHERE user_id = ?", (uid,)
    ).fetchone()[0]
    if existing_mast == 0:
        for concept, status, streak in profile["mastery"]:
            con.execute(
                "INSERT INTO mastery_map "
                "(user_id, concept, status, streak, last_attempt) "
                "VALUES (?, ?, ?, ?, ?)",
                (uid, concept, status, streak,
                 _today_minus(random.randint(0, 5))),
            )
            n_mast += 1

    # ---- quiz_results --------------------------------------------------------
    existing_q = con.execute(
        "SELECT COUNT(*) FROM quiz_results WHERE user_id = ?", (uid,)
    ).fetchone()[0]
    if existing_q == 0:
        for j, (concept, q, ans, correct, etype, diff, conf) in enumerate(profile["quizzes"]):
            con.execute(
                "INSERT INTO quiz_results "
                "(user_id, session_id, concept, question, student_answer, "
                " correct, error_type, difficulty, created_at, self_confidence) "
                "VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, concept, q, ans, correct, etype, diff,
                 _today_minus(j), conf),
            )
            n_quiz += 1

    # ---- vocab --------------------------------------------------------------
    existing_v = con.execute(
        "SELECT COUNT(*) FROM vocab WHERE user_id = ?", (uid,)
    ).fetchone()[0]
    if existing_v == 0:
        cols = [r[1] for r in con.execute("PRAGMA table_info(vocab)").fetchall()]
        for j, (word, definition) in enumerate(profile["vocab"]):
            # Build INSERT defensively so it works against either schema.
            base = {
                "user_id":     uid,
                "word":        word,
                "definition":  definition,
                "language":    "en",
                "added_at":    _today_minus(j + 1),
            }
            if "next_review_at" in cols:
                base["next_review_at"] = _today_minus(-(j + 1))  # ~due in N days
            if "interval_days" in cols:
                base["interval_days"] = 1
            if "ease" in cols:
                base["ease"] = 2.5
            if "reviews" in cols:
                base["reviews"] = 0
            usable = {k: v for k, v in base.items() if k in cols}
            placeholders = ",".join("?" * len(usable))
            colnames = ",".join(usable.keys())
            con.execute(
                f"INSERT INTO vocab ({colnames}) VALUES ({placeholders})",  # column names come from PRAGMA table_info and a fixed dict; values are bound  # nosec B608
                tuple(usable.values()),
            )
            n_vocab += 1

    return n_ins, n_quiz, n_vocab, n_mast


def main() -> int:
    if not DB.exists():
        print(f"DB not found at {DB}", file=sys.stderr)
        return 1
    # v4.2.5 round-5 audit DM#7 — use standalone_db() so PRAGMA
    # foreign_keys=ON applies + WAL housekeeping is consistent with
    # the runtime app. Pre-fix raw `sqlite3.connect(...)` accepted
    # orphan rows (rows pointing at nonexistent user_ids) that the
    # foreground app would have rejected.
    from app.models.database import standalone_db
    con = standalone_db().__enter__()
    name_to_uid = {r["name"]: r["id"] for r in
                   con.execute("SELECT id, name FROM users").fetchall()}

    print(f"Seeding sidecar demo data into {DB}")
    print(f"{'Student':<28}  insights  quizzes  vocab  mastery")
    print("-" * 70)
    for name, profile in PROFILES.items():
        uid = name_to_uid.get(name)
        if not uid:
            print(f"{name:<28}  (not found in users — skipped)")
            continue
        n_i, n_q, n_v, n_m = _seed_for_user(con, uid, profile)
        print(f"{name:<28}  {n_i:>8}  {n_q:>7}  {n_v:>5}  {n_m:>7}")
    con.commit()
    con.close()
    print()
    print("Done. Refresh a student's chat and click 'About me' / sidecar")
    print("to see populated insights, mastery, quiz history, and vocabulary.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
