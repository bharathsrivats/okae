"""Each student's learning profile: kept up to date from evidence, changed only by a teacher.

THE LOOP
  1. The tutor works with a student. Their questions, quiz answers and mastery are recorded as
     they always were (messages, quiz_results, mastery_map).
  2. At the end of every session, and every PROFILE_EVERY questions, `refresh_suggestion()`
     reads those records and proposes changes to the profile: pace, strengths, what the student
     is working on, language support, what helps them. Plain SQL and rules: no model call, so
     it never makes a child wait and never uses the single answer slot.
  3. The teacher sees the proposal in the student's page, next to the evidence behind it
     (counts, accuracy, concepts; never the child's words), and approves it, edits it, or
     rejects it.
  4. Only an approved profile reaches the tutor (`prompt_block()`). A suggestion never does.

MEMORY THAT IS NEVER OVERWRITTEN
  Every save is a new row in learner_profile_versions: teacher edit, approved suggestion,
  restore. Nothing is updated in place, so every earlier profile can be read and restored.
  The rows live in the encrypted database, so the weekly encrypted backup carries the whole
  history. No plaintext copy is written to disk: a profile describes a child.

WHAT IT WILL NOT DO
  - change the teacher's own fields (accommodations, private notes, objectives);
  - propose anything from a single answer or a single bad day (minimum evidence below);
  - infer anything about health, family, mood or home life (it only reads learning records);
  - apply anything without a teacher.
"""
from __future__ import annotations

import json
import os
import re

from app.models.database import get_db

PROFILE_EVERY = int(os.environ.get("OKAE_PROFILE_EVERY", "10") or 10)
WINDOW_DAYS = 30
MIN_QUESTIONS = 8          # or MIN_QUIZ answers: below both, there is nothing fair to say yet
MIN_QUIZ = 4
MIN_ACTIVE_DAYS = 3        # evidence from fewer separate days is one afternoon, not a profile
MIN_QUIZ_FOR_PACE = 8      # 2 of 4 right is a coin toss: pace from quiz accuracy needs more answers
MIN_QUESTIONS_FOR_HELP_RATE = 12
MIN_CONCEPT_ATTEMPTS = 3   # a strength or a weak spot needs three tries at a concept, not two
DECLINED_QUIET_DAYS = 14   # a rejected or revised proposal is not shown again for this long
PACE_COOLDOWN_DAYS = 10
REVERSAL_LOCK_DAYS = 21     # after a pace change, going straight back is held for this long    # after any saved version, leave the pace alone (noise made it flap)
MEANINGFUL = ("pace", "language_support", "works_best_with", "working_on")   # strengths alone never queue

FIELDS = ("pace", "works_best_with", "strengths", "working_on", "language_support", "interests")
PACE = ("", "needs more time", "steady", "ready for more challenge")
LANG_SUPPORT = ("", "English", "English with home-language words", "whole answers in home language")
_LANG_TO_MODE = {"English": "off", "English with home-language words": "enhanced",
                 "whole answers in home language": "full"}
# Asking for an explanation again, in the ways children actually say it: "explain fractions again
# please", "one more time", "say that again", "no entiendo", "explícame X otra vez". Found by a
# simulated month: the first pattern only matched "explain again" and "explain it again".
_HELP_AGAIN = re.compile(
    r"\b(i don'?t (understand|get it)|i'?m (confused|lost)|confused|what do you mean|"
    r"explain\b.{0,40}\bagain|(once|one more time)\b|say (that|it) again|repeat (that|it)|"
    r"no entiendo|no comprendo|no s[eé] qu[eé]|expl[ií]ca(me)?\b.{0,40}\botra vez|otra vez|de nuevo)", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS learner_profile_versions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    version     INTEGER NOT NULL,
    profile     TEXT NOT NULL,                 -- JSON, the fields above
    source      TEXT NOT NULL,                 -- teacher | suggestion | restore
    note        TEXT,
    created_by  INTEGER,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, version),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS learner_profile_suggestions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    base_version  INTEGER NOT NULL DEFAULT 0,
    proposed      TEXT NOT NULL,               -- JSON: only the fields that would change
    evidence      TEXT NOT NULL,               -- JSON: counts and concepts, never message text
    status        TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | revised | rejected | superseded
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    decided_at    TIMESTAMP,
    decided_by    INTEGER,
    decision_note TEXT,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_lps_pending ON learner_profile_suggestions(status, user_id);
"""


def ensure_schema(conn=None) -> None:
    (conn or get_db()).executescript(SCHEMA)


# ---------------------------------------------------------------- the profile itself

def _clean(profile: dict) -> dict:
    out = {}
    p = profile or {}
    pace = str(p.get("pace") or "").strip()
    out["pace"] = pace if pace in PACE else ""
    ls = str(p.get("language_support") or "").strip()
    out["language_support"] = ls if ls in LANG_SUPPORT else ""
    for k in ("works_best_with", "interests"):
        out[k] = re.sub(r"\s+", " ", str(p.get(k) or "")).strip()[:200]
    for k in ("strengths", "working_on"):
        v = p.get(k) or []
        if isinstance(v, str):
            v = [x for x in re.split(r"[;,\n]", v)]
        seen, items = set(), []
        for x in v:
            x = re.sub(r"\s+", " ", str(x)).strip()[:60]
            if x and x.lower() not in seen:
                seen.add(x.lower()); items.append(x)
        out[k] = items[:6]
    return out


def current(user_id: int) -> dict:
    row = get_db().execute(
        "SELECT version, profile, source, created_at FROM learner_profile_versions "
        "WHERE user_id = ? ORDER BY version DESC LIMIT 1", (user_id,)).fetchone()
    if not row:
        return {"version": 0, "profile": _clean({}), "source": None, "created_at": None}
    return {"version": row["version"], "profile": _clean(json.loads(row["profile"])),
            "source": row["source"], "created_at": row["created_at"]}


def history(user_id: int, limit: int = 20) -> list[dict]:
    rows = get_db().execute(
        "SELECT version, profile, source, note, created_by, created_at FROM learner_profile_versions "
        "WHERE user_id = ? ORDER BY version DESC LIMIT ?", (user_id, limit)).fetchall()
    return [{"version": r["version"], "profile": _clean(json.loads(r["profile"])), "source": r["source"],
             "note": r["note"], "created_by": r["created_by"], "created_at": r["created_at"]} for r in rows]


def save(user_id: int, profile: dict, source: str, by: int | None = None, note: str | None = None) -> dict:
    """A new version; the old ones stay. Language support also sets how the tutor writes to a
    student whose language is not English (translation mode)."""
    db = get_db()
    clean = _clean(profile)
    ver = (db.execute("SELECT COALESCE(MAX(version), 0) AS v FROM learner_profile_versions WHERE user_id = ?",
                      (user_id,)).fetchone()["v"] or 0) + 1
    db.execute("INSERT INTO learner_profile_versions (user_id, version, profile, source, note, created_by, created_at) "
               "VALUES (?, ?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))",
               (user_id, ver, json.dumps(clean, ensure_ascii=False), source, (note or "")[:300] or None, by, ASOF))
    mode = _LANG_TO_MODE.get(clean["language_support"])
    if mode:
        lang = db.execute("SELECT language FROM users WHERE id = ?", (user_id,)).fetchone()
        if lang and str(lang["language"] or "en").lower() not in ("en", "english", ""):
            db.execute("UPDATE users SET translation_mode = ? WHERE id = ?", (mode, user_id))
    db.commit()
    return current(user_id)


def restore(user_id: int, version: int, by: int | None = None) -> dict | None:
    row = get_db().execute("SELECT profile FROM learner_profile_versions WHERE user_id = ? AND version = ?",
                           (user_id, version)).fetchone()
    if not row:
        return None
    return save(user_id, json.loads(row["profile"]), "restore", by, note=f"restored version {version}")


# ---------------------------------------------------------------- evidence and suggestions

def _looks_home_language(text: str) -> bool:
    """A question written in a Romance home language: an accent mark, a non-Latin script, or one
    of its function words with no English function word beside it. The retrieval detector answers
    a different question ("should this be translated for search?") and is deliberately eager: its
    word list holds "a", "o", "i", so "show me a fractions problem" reads as foreign. A simulated
    month showed an all-English student with 19% 'home-language' questions."""
    from app.services.rag import _ROMANCE_HINTS, _is_clearly_english, _is_likely_non_english
    t = text or ""
    if any(c in t for c in "áéíóúñüçàèìòùâêîôûãõ¿¡"):
        return True
    if _is_likely_non_english(t) and not re.search(r"[A-Za-z]{3,}", t):
        return True                                           # a non-Latin script (Hindi, Arabic, ...)
    if _is_clearly_english(t):
        return False
    toks = {x.strip(".,;:!?¿¡\"'()") for x in t.lower().split()}
    hints = {h for h in _ROMANCE_HINTS if len(h) > 1 and " " not in h}      # not the single letters a, o, i
    return bool(toks & hints)


ASOF: str | None = None     # "YYYY-MM-DD HH:MM:SS": evaluate the window as of this moment (simulations, tests)


def _window(days: int) -> tuple[str, tuple]:
    """SQL for "since N days ago" and its arguments: real time, or ASOF when a simulation sets it."""
    if ASOF:
        return "datetime(?, ?)", (ASOF, f"-{int(days)} days")
    return "datetime('now', ?)", (f"-{int(days)} days",)


def signals(user_id: int, days: int = WINDOW_DAYS) -> dict:
    """Counts from the student's own learning records. Never returns message text."""
    db = get_db()
    wsql, wargs = _window(days)
    msgs = [r["content"] for r in db.execute(
        f"SELECT content FROM messages WHERE user_id = ? AND role = 'user' AND created_at >= {wsql} "  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
        + ("AND created_at <= ?" if ASOF else ""),
        (user_id, *wargs, *((ASOF,) if ASOF else ()))).fetchall()]
    n_q = len(msgs)
    n_fast = sum(1 for m in msgs if m.strip().lower().startswith("#fast"))
    n_help = sum(1 for m in msgs if _HELP_AGAIN.search(m))
    n_l1 = sum(1 for m in msgs if _looks_home_language(m))
    quiz = db.execute(
        f"SELECT concept, COUNT(*) AS n, SUM(correct) AS ok FROM quiz_results "
        f"WHERE user_id = ? AND created_at >= {wsql} " + ("AND created_at <= ? " if ASOF else "") +  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
        "GROUP BY concept", (user_id, *wargs, *((ASOF,) if ASOF else ()))).fetchall()
    n_quiz = sum(r["n"] for r in quiz)
    days_sql = ("SELECT COUNT(DISTINCT d) FROM (SELECT date(created_at) AS d FROM messages "
                f"WHERE user_id = ? AND role = 'user' AND created_at >= {wsql} " + ("AND created_at <= ? " if ASOF else "") +  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
                f"UNION SELECT date(created_at) FROM quiz_results WHERE user_id = ? AND created_at >= {wsql} " +  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
                ("AND created_at <= ?" if ASOF else "") + ")")
    dargs = (user_id, *wargs, *((ASOF,) if ASOF else ()), user_id, *wargs, *((ASOF,) if ASOF else ()))
    active_days = db.execute(days_sql, dargs).fetchone()[0]
    n_quiz_ok = sum(r["ok"] or 0 for r in quiz)
    by_concept = {r["concept"]: (r["n"], r["ok"] or 0) for r in quiz}
    mastery = db.execute("SELECT concept, status FROM mastery_map WHERE user_id = ? ORDER BY last_attempt DESC",
                         (user_id,)).fetchall()
    strong = [r["concept"] for r in mastery if r["status"] == "mastered"]
    strong += [c for c, (n, ok) in by_concept.items() if n >= MIN_CONCEPT_ATTEMPTS and ok / n >= 0.8 and c not in strong]
    weak = [r["concept"] for r in mastery if r["status"] == "struggling"]
    weak += [c for c, (n, ok) in by_concept.items() if n >= MIN_CONCEPT_ATTEMPTS and ok / n <= 0.5 and c not in weak]
    return {"days": days, "active_days": active_days, "questions": n_q, "quick_questions": n_fast, "asked_to_explain_again": n_help,
            "home_language_questions": n_l1, "quiz_answers": n_quiz,
            "quiz_correct": n_quiz_ok, "quiz_accuracy_pct": round(100 * n_quiz_ok / n_quiz) if n_quiz else None,
            "strong_concepts": strong[:6], "struggling_concepts": [c for c in weak if c not in strong][:6]}


def propose(user_id: int) -> tuple[dict, dict]:
    """(changes, evidence). Empty changes when the evidence is too thin or nothing changed."""
    s = signals(user_id)
    if s["questions"] < MIN_QUESTIONS and s["quiz_answers"] < MIN_QUIZ:
        return {}, s
    if s["active_days"] < MIN_ACTIVE_DAYS:
        return {}, s                  # all of it from one or two sittings: not yet a pattern
    cur = current(user_id)["profile"]
    want = dict(cur)
    # Pace. Responsive to improvement without trusting a small sample: the month's evidence with
    # the last 14 days counted twice (so a student who has turned a corner is noticed within
    # about two weeks), and an 80% confidence interval on the accuracy before any label moves.
    recent = signals(user_id, 14)
    n_quiz = s["quiz_answers"] + recent["quiz_answers"]
    k_quiz = s["quiz_correct"] + recent["quiz_correct"]
    quiz_ok = s["quiz_answers"] >= MIN_QUIZ_FOR_PACE
    lo, hi = wilson(k_quiz, n_quiz) if quiz_ok else (0.0, 1.0)
    n_q = s["questions"] + recent["questions"]
    n_help = s["asked_to_explain_again"] + recent["asked_to_explain_again"]
    help_rate = n_help / n_q if s["questions"] >= MIN_QUESTIONS_FOR_HELP_RATE else 0
    full_picture = quiz_ok and s["questions"] >= MIN_QUESTIONS_FOR_HELP_RATE
    if (quiz_ok and hi <= 0.60) or help_rate >= 0.20:
        want["pace"] = "needs more time"
    elif full_picture and lo >= 0.70 and help_rate < 0.10:
        want["pace"] = "ready for more challenge"
    elif full_picture:
        want["pace"] = "steady"                 # "steady" needs BOTH signals: a label that sticks for ten days
    if s["strong_concepts"]:
        want["strengths"] = s["strong_concepts"]
    if s["struggling_concepts"]:
        want["working_on"] = s["struggling_concepts"]
    row = get_db().execute("SELECT language FROM users WHERE id = ?", (user_id,)).fetchone()
    if row and str(row["language"] or "en").lower() not in ("en", "english", "") and s["questions"]:
        share = s["home_language_questions"] / s["questions"]
        want["language_support"] = ("whole answers in home language" if share >= 0.6
                                    else "English with home-language words" if share >= 0.2 else "English")
    if s["questions"] and s["quick_questions"] / s["questions"] >= 0.5 and not cur.get("works_best_with"):
        want["works_best_with"] = "short, direct answers first"
    want = _clean(want)
    if "pace" in want and want["pace"] != cur.get("pace"):
        if _recently_saved(user_id):
            want["pace"] = cur.get("pace", "")          # a pace flip within days of the last save is noise
        elif _would_reverse(user_id, want["pace"]):
            want["pace"] = cur.get("pace", "")          # A, B, A inside three weeks is flapping
    changes = {k: want[k] for k in FIELDS if want.get(k) != cur.get(k)}
    if not any(k in changes for k in MEANINGFUL):
        return {}, s                                    # only a longer strengths list: not worth a teacher's review
    return changes, s


def wilson(k: int, n: int, z: float = 1.28) -> tuple[float, float]:
    """80% Wilson interval for k right out of n: how far a small sample can be trusted."""
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return max(0.0, (c - r) / d), min(1.0, (c + r) / d)


def _would_reverse(user_id: int, new_pace: str) -> bool:
    """True when new_pace is what the profile said before its current pace, and that change is
    less than REVERSAL_LOCK_DAYS old."""
    wsql, wargs = _window(REVERSAL_LOCK_DAYS)
    rows = get_db().execute(
        f"SELECT profile, created_at >= {wsql} AS recent FROM learner_profile_versions "
        "WHERE user_id = ? ORDER BY version DESC LIMIT 6", (*wargs, user_id)).fetchall()  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
    if len(rows) < 2:
        return False
    paces = [json.loads(r["profile"]).get("pace", "") for r in rows]
    cur_pace = paces[0]
    changed_at = None
    for i, pc in enumerate(paces):
        if pc != cur_pace:
            changed_at = i - 1                     # the version that introduced the current pace
            prev = pc
            break
    else:
        return False
    return prev == new_pace and bool(rows[changed_at]["recent"])


def _recently_saved(user_id: int) -> bool:
    wsql, wargs = _window(PACE_COOLDOWN_DAYS)
    row = get_db().execute(
        f"SELECT 1 FROM learner_profile_versions WHERE user_id = ? AND created_at >= {wsql} LIMIT 1",  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
        (user_id, *wargs)).fetchone()
    return bool(row)


def refresh_suggestion(user_id: int) -> int | None:
    """Write a pending suggestion when the evidence says the profile should change.
    Returns its id, or None. A newer suggestion supersedes an older pending one."""
    if os.environ.get("OKAE_LEARNER_PROFILE", "1") == "0":
        return None
    changes, ev = propose(user_id)
    if not changes:
        return None
    db = get_db()
    # The teacher already answered this exact proposal (rejected it, or revised it into something
    # else) within the last fortnight: do not put it in front of them again.
    wsql, wargs = _window(DECLINED_QUIET_DAYS)
    for d in db.execute("SELECT proposed FROM learner_profile_suggestions WHERE user_id = ? AND status IN ('rejected','revised') "
                        f"AND decided_at >= {wsql}", (user_id, *wargs)).fetchall():  # window fragment is built by _window() from a fixed template plus int(days); values are bound  # nosec B608
        if json.loads(d["proposed"]) == changes:
            return None
    last = db.execute("SELECT id, proposed FROM learner_profile_suggestions WHERE user_id = ? AND status = 'pending' "
                      "ORDER BY id DESC LIMIT 1", (user_id,)).fetchone()
    if last and json.loads(last["proposed"]) == changes:
        return last["id"]                               # same proposal is already waiting
    db.execute("UPDATE learner_profile_suggestions SET status = 'superseded', decided_at = CURRENT_TIMESTAMP "
               "WHERE user_id = ? AND status = 'pending'", (user_id,))
    cur = db.execute("INSERT INTO learner_profile_suggestions (user_id, base_version, proposed, evidence) "
                     "VALUES (?, ?, ?, ?)",
                     (user_id, current(user_id)["version"], json.dumps(changes, ensure_ascii=False),
                      json.dumps(ev, ensure_ascii=False)))
    db.commit()
    return cur.lastrowid


def maybe_refresh_after_question(user_id: int) -> None:
    """Called after each student question: every PROFILE_EVERY questions, look again."""
    try:
        n = get_db().execute("SELECT COUNT(*) AS n FROM messages WHERE user_id = ? AND role = 'user'",
                             (user_id,)).fetchone()["n"]
        if n and n % PROFILE_EVERY == 0:
            refresh_suggestion(user_id)
    except Exception:  # noqa: BLE001 - never in the way of a child's answer
        pass


def pending(user_id: int | None = None) -> list[dict]:
    q = ("SELECT s.id, s.user_id, u.name, s.base_version, s.proposed, s.evidence, s.created_at "
         "FROM learner_profile_suggestions s JOIN users u ON u.id = s.user_id WHERE s.status = 'pending'")
    args: tuple = ()
    if user_id is not None:
        q += " AND s.user_id = ?"; args = (user_id,)
    rows = get_db().execute(q + " ORDER BY s.created_at DESC", args).fetchall()
    out = []
    for r in rows:
        cur = current(r["user_id"])["profile"]
        prop = json.loads(r["proposed"])
        out.append({"id": r["id"], "user_id": r["user_id"], "name": r["name"], "base_version": r["base_version"],
                    "changes": [{"field": k, "current": cur.get(k), "proposed": v} for k, v in prop.items()],
                    "evidence": json.loads(r["evidence"]), "created_at": r["created_at"]})
    return out


def decide(suggestion_id: int, action: str, by: int | None, edited: dict | None = None,
           note: str | None = None) -> dict | None:
    """approve: apply as proposed; revise: apply the teacher's edited fields; reject: nothing."""
    db = get_db()
    row = db.execute("SELECT * FROM learner_profile_suggestions WHERE id = ?", (suggestion_id,)).fetchone()
    if not row or row["status"] != "pending" or action not in ("approve", "revise", "reject"):
        return None
    uid = row["user_id"]
    result = current(uid)
    if action in ("approve", "revise"):
        merged = dict(result["profile"])
        merged.update(json.loads(row["proposed"]) if action == "approve" else (edited or {}))
        result = save(uid, merged, "suggestion", by, note=f"suggestion {suggestion_id} {action}d" + (f": {note}" if note else ""))
    db.execute("UPDATE learner_profile_suggestions SET status = ?, decided_at = COALESCE(?, CURRENT_TIMESTAMP), decided_by = ?, "
               "decision_note = ? WHERE id = ?",
               ({"approve": "approved", "revise": "revised", "reject": "rejected"}[action], ASOF, by, (note or "")[:300] or None,
                suggestion_id))
    db.commit()
    return result


# ---------------------------------------------------------------- what the tutor sees

def prompt_block(user_id: int | None) -> str:
    """The approved profile, as instructions. Empty when there is none (benchmark unchanged)."""
    if not user_id or os.environ.get("OKAE_LEARNER_PROFILE", "1") == "0":
        return ""
    try:
        p = current(user_id)["profile"]
    except Exception:  # noqa: BLE001
        return ""
    bits = []
    if p["pace"] == "needs more time":
        bits.append("Pace: needs more time. Go in small steps and check understanding after each one.")
    elif p["pace"] == "ready for more challenge":
        bits.append("Pace: ready for more challenge. After the answer, offer one harder follow-up.")
    elif p["pace"] == "steady":
        bits.append("Pace: steady.")
    if p["works_best_with"]:
        bits.append(f"Works best with: {p['works_best_with']}.")
    if p["working_on"]:
        bits.append("Working on: " + "; ".join(p["working_on"]) + ".")
    if p["strengths"]:
        bits.append("Strong in: " + "; ".join(p["strengths"]) + ".")
    if p["interests"]:
        bits.append(f"Interests (use for examples when natural): {p['interests']}.")
    if not bits:
        return ""
    return "LEARNING PROFILE (approved by the teacher):\n" + "\n".join(bits)
