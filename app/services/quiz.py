"""Tutor intelligence #3 + #4 + #5 + #7: quiz engine, mastery map, error pattern.

Quiz mode flow:
  1. Student picks a concept (or the tutor suggests one based on weakness).
  2. Server asks the LLM to write ONE question on that concept, grounded in
     RAG, with a hidden expected answer / scoring rubric.
  3. Student answers (text or voice).
  4. Server asks the LLM to evaluate the answer: correct? error type?
  5. Update mastery_map: streak +1 if correct, reset + status='struggling' if not.
  6. Persist a quiz_results row for the teacher dashboard.

Difficulty is a 0-1 scalar derived from recent streak. Adaptive: the prompt
asks for harder questions as streak grows.
"""
from __future__ import annotations

import re

from app.models.database import get_db
from app.services.llm import chat as llm_chat
from app.services.llm_json import loads_lenient
from app.services.rag import retrieve

QUESTION_PROMPT = """\
You are a K-12 tutor writing ONE quiz question for a student.

Write a question on the concept "{concept}" appropriate for the student
described below. Use the curriculum context if any is provided.

DIFFICULTY: {difficulty:.2f} on a 0-1 scale (0 = easiest, 1 = hardest).
Pick wording, depth, and required steps to match.

OUTPUT FORMAT — return ONLY a single JSON object on one line:
{{"question": "<the question to ask the student>",
  "expected": "<the correct answer or short rubric, never shown to the student>"}}

Do not output anything else. No markdown, no preamble.

STUDENT:
{student_block}

CURRICULUM CONTEXT:
{rag_context}
"""

EVAL_PROMPT = """\
You are evaluating a student's answer to a tutor quiz.

Concept: {concept}
Question: {question}
Expected answer / rubric (private, never shown to the student): {expected}
Student's answer: {answer}

Decide if the student is correct. Be generous with phrasing differences if
the underlying reasoning is right; be strict on numerical or factual answers.

Categorize any error into one of:
  - "wrong_method"    (used the wrong approach)
  - "computation"     (right method, arithmetic mistake)
  - "incomplete"      (got partway, didn't finish)
  - "misread"         (misunderstood the question)
  - "guess"           (no reasoning, random answer)
  - null              (if correct)

OUTPUT FORMAT — return ONLY a single JSON object on one line:
{{"correct": true|false,
  "error_type": "wrong_method"|"computation"|"incomplete"|"misread"|"guess"|null,
  "feedback": "<encouraging next-step feedback for the student, 1-3 sentences>"}}

Do not include anything else.
"""


def _student_block(student: dict | None) -> str:
    if not student:
        return "(no profile)"
    bits = [f"Name: {student.get('name')}"]
    if student.get("grade"):
        bits.append(f"Grade: {student['grade']}")
    if student.get("learning_style"):
        bits.append(f"Style: {student['learning_style']}")
    if student.get("about_me"):
        bits.append(f"About: {student['about_me']}")
    return "\n".join(bits)


_JSON_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


def _parse_json(raw: str) -> dict | None:
    """Parse the grader's JSON reply.

    Audit fix — a correct answer graded on a question like "what is 1/8 as
    a fraction" produced feedback containing \frac{1}{8}; \f is a legal
    JSON escape (form-feed), so it parsed WITHOUT error into a form-feed
    control char + "rac{1}{8}" — the feedback shown to the student was
    silently corrupted, not just truncated. loads_lenient (app/services/
    llm_json.py) walks the string treating only unambiguous escapes as
    real, so \frac, \times, \theta and friends survive intact.
    """
    if not raw:
        return None
    raw = raw.strip()
    parsed = loads_lenient(raw)
    if parsed is not None:
        return parsed
    # Fallback: pull out the first {...} block (handles prose wrapped
    # around the JSON) and retry through the same lenient path.
    m = _JSON_RE.search(raw)
    if not m:
        return None
    return loads_lenient(m.group(0))


def _difficulty_for(user_id: int, concept: str) -> float:
    row = get_db().execute(
        "SELECT streak FROM mastery_map WHERE user_id = ? AND concept = ?",
        (user_id, concept),
    ).fetchone()
    streak = row["streak"] if row else 0
    # 0 streak -> 0.3, +0.1 per correct, capped at 0.95
    return min(0.3 + 0.1 * max(0, streak), 0.95)


def _fold_words(text: str) -> set[str]:
    """Lower-cased, accent-folded words of 4+ letters, cut to a 5-letter stem, so 'fracciones',
    'fraccion', 'fractions' and 'fraction' meet."""
    import re as _re
    import unicodedata as _ud
    t = _ud.normalize("NFKD", (text or "").lower())
    t = "".join(ch for ch in t if not _ud.combining(ch))
    return {w[:5] for w in _re.findall(r"[a-z]{4,}", t)}


def mastery_summary(user_id: int, limit: int = 3, question: str | None = None) -> str | None:
    """Compact mastery snapshot for the per-turn prompt — drives real-time
    adaptive difficulty in regular chat (not just quizzes).

    LATENCY NOTE (measured 2026-07-26). This text is injected on EVERY
    grounded turn and it CHANGES as the student quizzes, so it is fresh,
    uncached prompt every time — and on this hardware fresh tokens are the
    whole of TTFT (~8 tok/s). MEASURED on the device with 8 concepts of real
    history: the old block was 109 tokens, the new one 34 — ~75 tokens saved
    per turn, about 9 SECONDS off every grounded answer, to carry more
    concepts than a 2B model acts on in one reply. (An earlier estimate of
    15-30s in this comment was not measured; 9s is.)

    So: keep the personalization, spend fewer tokens on it. Three concepts,
    ordered so the ones worth adapting to come first — STRUGGLING before
    learning before mastered, then most-recent — and drop `streak=`, which
    the prompt never instructs the model to use. Error patterns survive
    (trimmed) because they are the single most actionable signal: they tell
    the tutor what this child specifically gets wrong.
    """
    rows = get_db().execute(
        """SELECT concept, status, error_pattern
           FROM mastery_map WHERE user_id = ?
           ORDER BY CASE status
                      WHEN 'struggling' THEN 0
                      WHEN 'learning'   THEN 1
                      WHEN 'mastered'   THEN 2
                      ELSE 3 END,
                    -- v4.2.5 audit Code#12 — portable null-handling for SQLite < 3.30
                    last_attempt IS NULL, last_attempt DESC
           LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    if not rows:
        return None
    if question is not None:
        # A struggling concept reaches the model only when the question is about it. The 2B model
        # treats the line as the topic: on the development box a Spanish test student with two "fracciones" rows was
        # answered about fractions whatever she asked (red team, 2026-11-09), and a fresh student
        # was answered correctly on the same questions.
        q_words = _fold_words(question)
        rows = [r for r in rows if _fold_words(r["concept"]) & q_words]
        if not rows:
            return None
    lines = []
    for r in rows:
        bits = [r["concept"], r["status"]]
        if r["error_pattern"]:
            bits.append("gets wrong: " + str(r["error_pattern"])[:80])
        lines.append("- " + " · ".join(bits))
    return "\n".join(lines)


def latest_mastery_for_summary(user_id: int) -> dict:
    """Compact dict for the chat sidebar UI."""
    rows = get_db().execute(
        """SELECT concept, status, streak FROM mastery_map
           WHERE user_id = ? ORDER BY last_attempt DESC LIMIT 5""",
        (user_id,),
    ).fetchall()
    return [{"concept": r["concept"], "status": r["status"], "streak": r["streak"]}
            for r in rows]


def _normalize_concept(concept: str) -> str:
    """v4.2.5 round-5 audit Prompt#10 — canonicalise concept names so
    'Adding Fractions', 'adding fractions', 'add fractions' don't
    create three rows in mastery_map. Strip + casefold + NFKC + collapse
    whitespace + cap at 80 chars.

    v4.2.5 round-7 audit F5 MED — `.lower()` collapses Turkish dotted-i
    incorrectly (`İ`.lower() → `i̇` with a combining dot, NOT `i`),
    creating distinct mastery_map rows for the same concept depending
    on whether the student typed it with `İ` or `I`. `.casefold()` is
    the Unicode-correct primitive (it specifically handles Turkish I,
    German `ß`→`ss`, Greek final-sigma); NFKC then normalizes
    compatibility duplicates like the Arabic-presentation forms a
    Hindi/Urdu student might paste in (ﻱ vs ي). Both are cheap and
    side-effect-free for ASCII concept names."""
    if not concept:
        return ""
    import re as _re
    import unicodedata as _ud
    s = _ud.normalize("NFKC", concept).strip().casefold()
    return _re.sub(r"\s+", " ", s)[:80]


def mark_concept_exposed(user_id: int, concept: str) -> None:
    """Update mastery_map when a concept is DISCUSSED in chat (not quizzed).
    Status 'exposed' means: the student has seen it but not been assessed.
    Promotes to 'learning' on first quiz attempt, etc."""
    concept = _normalize_concept(concept)
    if not concept:
        return
    db = get_db()
    db.execute(
        """INSERT INTO mastery_map (user_id, concept, status, streak, last_attempt)
           VALUES (?, ?, 'exposed', 0, CURRENT_TIMESTAMP)
           ON CONFLICT(user_id, concept) DO UPDATE SET
             last_attempt = CURRENT_TIMESTAMP""",
        (user_id, concept),
    )
    db.commit()


def generate_question(user_id: int, concept: str, *, student: dict | None) -> dict:
    """Returns {'question', 'expected', 'difficulty', 'rag_sources'}."""
    # v4.2.5 round-6 audit Gen#6 — pair with mark_concept_exposed so
    # `mastery_map` doesn't accumulate "Adding Fractions" /
    # "adding fractions" / "ADD FRACTIONS" as three rows.
    # v4.2.5 round-8 audit R8#8 LOW — preserve the original casing of
    # the concept for any user-facing string. Pre-fix the fallback
    # path showed "Tell me what you know about adding fractions." (the
    # post-NFKC+casefold form) to a student who tapped the title-cased
    # tile, an obvious UX regression.
    display_concept = (concept or "").strip()
    concept = _normalize_concept(concept)
    rag = retrieve(concept)
    rag_context = rag.get("context") or "(no curriculum context)"
    diff = _difficulty_for(user_id, concept)
    prompt_body = QUESTION_PROMPT.format(
        concept=display_concept or concept,
        difficulty=diff,
        student_block=_student_block(student),
        rag_context=rag_context,
    )
    raw = llm_chat([
        {"role": "system", "content": prompt_body},
        {"role": "user", "content": "Write the quiz question now."},
    ], num_predict=260)  # audit P0: was inheriting the chat knob (120) — one question JSON
    parsed = _parse_json(raw)
    if not parsed or "question" not in parsed:
        return {
            "question": f"Tell me what you know about {display_concept or concept}.",
            "expected": "(open-ended; evaluate based on accuracy and completeness)",
            "difficulty": diff,
            "rag_sources": rag.get("sources", []),
        }
    return {
        "question": parsed["question"],
        "expected": parsed.get("expected", ""),
        "difficulty": diff,
        "rag_sources": rag.get("sources", []),
    }


def evaluate_answer(*, concept: str, question: str, expected: str,
                    student_answer: str) -> dict:
    """Returns {'correct': bool, 'error_type': str|None, 'feedback': str}."""
    prompt_body = EVAL_PROMPT.format(
        concept=concept, question=question,
        expected=expected or "(no rubric provided)",
        answer=student_answer or "(no answer)",
    )
    raw = llm_chat([
        {"role": "system", "content": prompt_body},
        {"role": "user", "content": "Evaluate now."},
    ], num_predict=200)  # audit P0: was inheriting the chat knob (120) — evaluation verdict
    parsed = _parse_json(raw) or {}
    correct = bool(parsed.get("correct"))
    return {
        "correct": correct,
        "error_type": (parsed.get("error_type") or None) if not correct else None,
        "feedback": parsed.get("feedback") or (
            "Nice work!" if correct else
            "Not quite — let's break it down together."
        ),
    }


def record_result(*, user_id: int, session_id: int | None, concept: str,
                  question: str, student_answer: str, correct: bool,
                  error_type: str | None, difficulty: float,
                  self_confidence: int | None = None) -> dict:
    """Persist the quiz attempt, update mastery, schedule the next review.

    Returns {'just_mastered': bool, 'next_review_days': int} so the caller
    can append a celebration message and tell the student when to come back.

    v4.2.5 round-6 audit Gen#6 — normalize the concept name BEFORE
    persistence so quiz/chat/mastery_map all key on the same shape.

    `self_confidence` is the student's 1-5 self-rating BEFORE seeing the
    correct/incorrect verdict. Powers the v4 confidence calibration loop —
    stored alongside the result, surfaced in the calibration analysis.
    """
    concept = _normalize_concept(concept)
    db = get_db()
    cur = db.execute(
        "INSERT INTO quiz_results "
        "(user_id, session_id, concept, question, student_answer, correct, "
        " error_type, difficulty, self_confidence) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, session_id, concept, question, student_answer,
         1 if correct else 0, error_type, difficulty, self_confidence),
    )
    quiz_id = cur.lastrowid

    prior = db.execute(
        "SELECT status, streak, last_attempt FROM mastery_map "
        "WHERE user_id = ? AND concept = ?",
        (user_id, concept),
    ).fetchone()
    prior_status = prior["status"] if prior else "not_started"
    new_streak = (prior["streak"] if prior else 0) + 1 if correct else 0
    # Pedagogy audit — massed-practice guard. Three correct answers minutes
    # apart used to mark a concept "mastered", but a streak inside one
    # sitting measures short-term memory, not learning; the entire value of
    # spaced repetition is the gap. Promotion to mastered now additionally
    # requires that today is a DIFFERENT DAY from the previous attempt —
    # i.e. the streak's final step spans a sleep. Until then the student
    # caps at "learning", and the next-review scheduling below brings the
    # concept back tomorrow, which is exactly the retrieval event that
    # earns the promotion.
    _spaced_enough = True
    if correct and new_streak >= 3 and prior and prior["last_attempt"]:
        _today = db.execute("SELECT date('now') AS d").fetchone()["d"]
        _prev_day = str(prior["last_attempt"])[:10]
        _spaced_enough = _prev_day != _today
    new_status = (
        "mastered"   if correct and new_streak >= 3 and _spaced_enough else
        "learning"   if correct else
        "struggling"
    )
    just_mastered = correct and prior_status != "mastered" and new_status == "mastered"

    if correct:
        db.execute(
            """
            INSERT INTO mastery_map (user_id, concept, status, streak, error_pattern, last_attempt)
            VALUES (?, ?, ?, ?, NULL, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, concept) DO UPDATE SET
                streak = ?,
                status = ?,
                error_pattern = NULL,
                last_attempt = CURRENT_TIMESTAMP
            """,
            (user_id, concept, new_status, new_streak, new_streak, new_status),
        )
    else:
        db.execute(
            """
            INSERT INTO mastery_map (user_id, concept, status, streak, error_pattern, last_attempt)
            VALUES (?, ?, 'struggling', 0, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id, concept) DO UPDATE SET
                streak = 0,
                status = 'struggling',
                error_pattern = excluded.error_pattern,
                last_attempt = CURRENT_TIMESTAMP
            """,
            (user_id, concept, error_type),
        )

    # Spaced repetition: doubling interval on success, reset on failure.
    if correct:
        prior_review = db.execute(
            "SELECT interval_days FROM scheduled_reviews "
            "WHERE user_id = ? AND concept = ?",
            (user_id, concept),
        ).fetchone()
        prev = prior_review["interval_days"] if prior_review else 1
        next_days = min(prev * 2, 21) if prev > 1 else 3
    else:
        next_days = 1

    db.execute(
        """
        INSERT INTO scheduled_reviews
            (user_id, concept, due_at, interval_days, last_quiz_id)
        VALUES (?, ?, datetime('now', '+' || ? || ' days'), ?, ?)
        ON CONFLICT(user_id, concept) DO UPDATE SET
            due_at = datetime('now', '+' || ? || ' days'),
            interval_days = ?,
            last_quiz_id = ?
        """,
        (user_id, concept, next_days, next_days, quiz_id,
         next_days, next_days, quiz_id),
    )
    db.commit()
    return {
        "just_mastered": just_mastered,
        "new_status": new_status,
        "new_streak": new_streak,
        "next_review_days": next_days,
    }


def mastery_for_user(user_id: int) -> list[dict]:
    rows = get_db().execute(
        "SELECT concept, status, streak, error_pattern, last_attempt "
        "FROM mastery_map WHERE user_id = ? "
        # v4.2.5 audit Code#12 — portable null-handling for SQLite < 3.30
        "ORDER BY last_attempt IS NULL, last_attempt DESC",
        (user_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def recent_quiz_results(user_id: int, limit: int = 50) -> list[dict]:
    rows = get_db().execute(
        "SELECT id, session_id, concept, question, student_answer, correct, "
        "       error_type, difficulty, created_at "
        "FROM quiz_results WHERE user_id = ? "
        "ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["correct"] = bool(d["correct"])
        out.append(d)
    return out


def due_reviews(user_id: int, limit: int = 5) -> list[dict]:
    """Concepts whose due_at has passed — surfaced in the quiz picker."""
    rows = get_db().execute(
        """
        SELECT concept, due_at, interval_days
        FROM scheduled_reviews
        WHERE user_id = ? AND due_at <= CURRENT_TIMESTAMP
        ORDER BY due_at ASC LIMIT ?
        """,
        (user_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def calibration_summary(user_id: int) -> dict:
    """Compute a calibration profile for the student. The 1-5 self-confidence
    rating they gave BEFORE seeing the verdict, vs the actual correct/wrong
    outcome. Returns:

      {
        "n_rated": int,           # number of attempts with a self-rating
        "mean_confidence": float, # average 1-5 rating
        "accuracy_pct": int,
        "calibration": str,       # 'underconfident' | 'overconfident' | 'well_calibrated'
        "by_concept": [
          {"concept": str, "n": int, "avg_confidence": float, "accuracy_pct": int,
           "verdict": "underconfident" | "overconfident" | "well_calibrated"},
          ...
        ]
      }

    Surfaced in the personalization sidecar + flagged in the weekly report.
    """
    db = get_db()
    overall = db.execute(
        "SELECT COUNT(*) AS n, AVG(self_confidence) AS m, "
        "       AVG(CASE WHEN correct = 1 THEN 1.0 ELSE 0.0 END) AS acc "
        "FROM quiz_results "
        "WHERE user_id = ? AND self_confidence IS NOT NULL",
        (user_id,),
    ).fetchone()
    n = overall["n"] or 0
    if n < 3:
        return {"n_rated": n, "mean_confidence": None, "accuracy_pct": None,
                "calibration": "insufficient_data", "by_concept": []}

    mean_conf = float(overall["m"] or 0.0)         # 1.0 - 5.0
    acc = float(overall["acc"] or 0.0)             # 0.0 - 1.0
    # Compare confidence-on-5 to accuracy-on-5. Diff > 1.0 = miscalibrated.
    diff = (mean_conf / 5.0) - acc
    if diff > 0.20:
        verdict = "overconfident"
    elif diff < -0.20:
        verdict = "underconfident"
    else:
        verdict = "well_calibrated"

    # Per-concept breakdown
    rows = db.execute(
        "SELECT concept, COUNT(*) AS n, AVG(self_confidence) AS m, "
        "       AVG(CASE WHEN correct = 1 THEN 1.0 ELSE 0.0 END) AS acc "
        "FROM quiz_results "
        "WHERE user_id = ? AND self_confidence IS NOT NULL "
        "GROUP BY concept HAVING n >= 3 "
        "ORDER BY n DESC LIMIT 12",
        (user_id,),
    ).fetchall()
    by_concept = []
    for r in rows:
        cm = float(r["m"] or 0)
        ca = float(r["acc"] or 0)
        cd = (cm / 5.0) - ca
        cv = ("overconfident"  if cd > 0.20 else
              "underconfident" if cd < -0.20 else
              "well_calibrated")
        by_concept.append({
            "concept": r["concept"],
            "n": r["n"],
            "avg_confidence": round(cm, 1),
            "accuracy_pct": int(ca * 100),
            "verdict": cv,
        })

    return {
        "n_rated": n,
        "mean_confidence": round(mean_conf, 1),
        "accuracy_pct": int(acc * 100),
        "calibration": verdict,
        "by_concept": by_concept,
    }
