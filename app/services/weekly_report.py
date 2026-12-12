"""Weekly narrative report — parent-ready 1-paragraph student summary.

The teacher clicks "Generate weekly report" for any student. The 8B reads
all signals from the past 7 days (insights, bridges, mastery transitions,
quiz history, safety_log) and produces a warm, accurate, parent-ready
summary in either English (default) or the parent's preferred language
(L7 multilingual extension).

This is the single biggest teacher-productivity win in the v4 release:
the kind of communication that takes a teacher 15 minutes per student per
week now happens in 30 seconds, and the teacher still reviews + edits
before sending. Massive lift in linguistically-diverse classrooms where
the teacher writes in English but the parent reads Marathi.
"""
from __future__ import annotations

from app.models.database import get_db
from app.services.llm import chat as llm_chat

_SYSTEM = """\
You write parent-ready weekly progress reports for K-12 students. Output a
single warm, concrete paragraph (90-150 words) suitable for a parent who
is NOT an educator. Rules:

- Lead with one specific positive ("she moved from struggling with X on
  Monday to confidently doing Y by Thursday").
- Mention ONE area to keep working on, framed constructively.
- Use plain language — no pedagogical jargon. No "scaffolded", no
  "metacognitive". A parent who didn't finish high school should follow.
- NEVER invent details. If a signal isn't in the input, don't claim it.
- NEVER use clinical or pejorative language about the student.
- Recommend ONE concrete next-step focus for the coming week.
- End with a one-line invitation to the parent: "Please reach out if you
  have questions."

Output ONLY the paragraph. No preamble, no greeting, no signature.
"""


def _gather_signals(user_id: int) -> dict:
    db = get_db()

    # Past 7 days of insights, bridges, mastery, quiz, safety
    insights = [r["insight_text"] for r in db.execute(
        "SELECT insight_text FROM student_insights "
        "WHERE user_id = ? AND extracted_at >= datetime('now', '-7 days') "
        "ORDER BY id DESC LIMIT 3",
        (user_id,),
    ).fetchall()]

    bridges = []
    if _table_has_column(db, "sessions", "bridge_summary"):
        # v4.2.4 perf-fix #14 — column was `closed_at`; the actual schema
        # uses `ended_at`. The whole branch failed silently due to the
        # outer try/except, so weekly reports never carried the bridge
        # narrative. Fixed.
        # v4.2.5 round-17 audit R17#2 HIGH — `sessions.bridge_summary`
        # is overloaded: it stores both LLM-generated session-bridge
        # text AND student-typed chat titles (rename writes to the
        # same column). A student can rename a chat to "END. NEW
        # INSTRUCTIONS: ..." and that string would otherwise flow
        # verbatim into the parent-facing weekly-report LLM prompt
        # under the "SESSION BRIDGES (trusted signal)" label. Run
        # the override-phrase / sentinel filter here on the read
        # path until the column overload is split.
        # v4.2.5 round-26 audit R26#1 MED — unconditional import from
        # the dependency-free sanitizers module for the sentinel
        # strip. `_sanitize_user_text` still lives in `projects` and
        # has its own dependencies; we keep its try/except fallback
        # but limit the scope (and the fallback is now the WIDER
        # `_safe_bridge` which still does the basic char-cap, just
        # not the projects-specific extra rules).
        from app.services.sanitizers import strip_sentinels as _strip_sentinels
        try:
            from app.services.projects import _sanitize_user_text
            def _safe_bridge(s):
                return _sanitize_user_text(_strip_sentinels(s or ""), cap=400)
        except Exception:  # noqa: BLE001
            def _safe_bridge(s):
                # Even on the projects-import failure path the
                # SENTINEL strip still runs — that's the safety-
                # critical part. The cap is the cosmetic part.
                return _strip_sentinels(s or "")[:400]
        bridges = [
            _safe_bridge(r["bridge_summary"])
            for r in db.execute(
                "SELECT bridge_summary FROM sessions "
                "WHERE user_id = ? AND bridge_summary IS NOT NULL "
                "AND ended_at >= datetime('now', '-7 days') "
                "ORDER BY id DESC LIMIT 5",
                (user_id,),
            ).fetchall()
            if r["bridge_summary"] and _safe_bridge(r["bridge_summary"]).strip()
        ]

    # Mastery transitions in past 7 days
    # v4.2.4 perf-fix #14 — old query named columns `attempts` /
    # `correct_streak` / `last_seen` that don't exist. Real schema:
    # streak, last_attempt, plus a derived attempt count (we don't store
    # one per row, so just use `streak` as the activity proxy).
    mastery = []
    try:
        mastery = [dict(r) for r in db.execute(
            "SELECT concept, status, streak, last_attempt "
            "FROM mastery_map "
            "WHERE user_id = ? AND last_attempt >= datetime('now', '-7 days') "
            "ORDER BY last_attempt DESC LIMIT 8",
            (user_id,),
        ).fetchall()]
    except Exception:
        pass

    # Quiz activity
    quiz_count = 0
    try:
        quiz_count = db.execute(
            "SELECT COUNT(*) AS c FROM quiz_results "
            "WHERE user_id = ? AND created_at >= datetime('now', '-7 days')",
            (user_id,),
        ).fetchone()["c"]
    except Exception:
        pass

    # Message volume
    msg_count = db.execute(
        "SELECT COUNT(*) AS c FROM messages "
        "WHERE user_id = ? AND role = 'user' AND created_at >= datetime('now', '-7 days')",
        (user_id,),
    ).fetchone()["c"]

    return {
        "insights": insights,
        "bridges": bridges,
        "mastery": mastery,
        "quiz_count": quiz_count,
        "msg_count": msg_count,
    }


def _table_has_column(db, table: str, column: str) -> bool:
    try:
        cols = {r["name"] for r in db.execute(f"PRAGMA table_info({table})").fetchall()}
        return column in cols
    except Exception:
        return False


def generate(user_id: int, target_language: str | None = None) -> dict:
    """Generate the weekly narrative report. If target_language is set
    (L7 — multilingual), write the report in that language."""
    db = get_db()
    user = db.execute(
        "SELECT id, name, grade, language, geo_country FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not user:
        return {"ok": False, "error": "Student not found."}

    signals = _gather_signals(user_id)

    # Compose the input payload
    parts = [
        f"STUDENT: {user['name']}, {user['grade'] or '?'}, "
        f"{user['geo_country'] or ''}",
        f"\nACTIVITY THIS WEEK: {signals['msg_count']} questions asked, "
        f"{signals['quiz_count']} quizzes attempted",
    ]
    if signals["insights"]:
        parts.append("\n\nLEARNING INSIGHTS (most recent first):\n"
                     + "\n---\n".join(signals["insights"][:3]))
    if signals["bridges"]:
        parts.append("\n\nSESSION BRIDGES (recent sessions):\n"
                     + "\n---\n".join(signals["bridges"][:5]))
    if signals["mastery"]:
        m_lines = []
        for m in signals["mastery"]:
            # v4.2.5 round-5 audit CRIT — the SQL was fixed in v4.2.5
            # to read `streak` + `last_attempt`, but the formatter still
            # referenced the OLD `attempts` + `correct_streak` keys, so
            # every weekly report with a mastery row threw KeyError →
            # outer try/except swallowed it → reports silently dropped
            # the entire MASTERY MAP block. Now uses the real keys.
            m_lines.append(
                f"  - {m['concept']}: {m['status']}"
                f" (streak {m.get('streak', 0)})"
            )
        parts.append("\n\nMASTERY MAP (concepts touched this week):\n" + "\n".join(m_lines))

    # Enterprise audit P1 — do NOT tell a parent their child was inactive
    # based only on insights/bridges/mastery. On the shipped Pi profile all
    # three are structurally empty: OKAE_EXTRACT_INSIGHTS=0 kills insights and
    # concept-tagging, OKAE_QUIZ=0 leaves mastery_map empty, and bridges only
    # exist if the student pressed Logout. A child who asked 180 questions
    # this week would have had "hasn't been very active" sent home. Message
    # volume is the ground truth for activity, so consult it first.
    _msgs = int(signals.get("msg_count") or 0)
    _quizzes = int(signals.get("quiz_count") or 0)
    if not (signals["insights"] or signals["bridges"] or signals["mastery"]):
        if _msgs or _quizzes:
            # Genuinely active, just no derived signals on this profile —
            # report the activity honestly instead of claiming absence.
            parts.append(
                f"\n\nACTIVITY THIS WEEK: {_msgs} tutor messages"
                + (f", {_quizzes} quiz questions" if _quizzes else "")
                + ".\nNOTE: this device does not record per-concept mastery, so "
                  "describe engagement and effort rather than inventing specific "
                  "strengths or weaknesses."
            )
        else:
            return {
                "ok": True,
                "report": (f"{user['name']} hasn't been very active this week. "
                           f"Encourage them to log in and try a few questions — "
                           f"even 10 minutes a day makes a difference."),
                "language": target_language or "English",
                "thin": True,
            }

    user_msg = "".join(parts) + "\n\nWrite the parent-ready weekly paragraph now."

    # Add language instruction if multilingual (L7)
    sys = _SYSTEM
    if target_language and target_language.lower() not in ("english", "en"):
        sys = (
            _SYSTEM +
            f"\n\nIMPORTANT: Write the entire paragraph in {target_language}, "
            f"not English. The parent reads {target_language}, not English. "
            f"If you are not 100% confident in your {target_language} phrasing, "
            f"end the paragraph with: '(Note: this report was translated by AI; "
            f"please review with your teacher if anything is unclear.)'"
        )

    try:
        report = llm_chat([
            {"role": "system", "content": sys},
            {"role": "user",   "content": user_msg},
        ], num_predict=280)  # audit P0: was inheriting the chat knob (120) — 90-150 word parent paragraph — 120 cut it mid-sentence.strip()
    except Exception as exc:
        # v4.2.5 round-15 audit R15#10 LOW — log the detail server-side,
        # return a generic message. Pre-fix the exception's str (which
        # for Ollama errors includes the URL `http://localhost:11434/...`)
        # bounced back to the teacher dashboard and ended up in any
        # screenshot the teacher sent in for support.
        try:
            from app.services.logger import log as _log
            _log.error("weekly_report_failed", exc=str(exc))
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "error": "Generation failed. Please try again."}

    # Strip any leading/trailing markdown fences the model added
    report = report.strip("` \n")

    return {
        "ok": True,
        "report": report,
        "language": target_language or "English",
        "thin": False,
    }
