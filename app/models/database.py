"""SQLite persistence for users, sessions, messages, insights, safety, notes.

Design notes:
  * One SQLite file (data/tutor.db). WAL mode so the Flask app can read while
    a background insight-extractor writes.
  * Foreign keys enforced (off by default in sqlite3).
  * `g`-scoped connection per request — Flask closes it on teardown.
  * Idempotent migrations: every schema change is expressed as a "ensure
    column / ensure table" check that is safe to run on a brand-new DB or
    an existing one. No version table — schema is small enough to introspect.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import g

# ---- At-rest encryption (SQLCipher), env-gated ----------------------------
# When OKAE_DB_KEY_FILE points to a readable key file, tutor.db is opened with
# the SQLCipher driver and unlocked via `PRAGMA key`, so the file on the SD card
# is AES-256 encrypted at rest (chat transcripts, PII, safeguarding disclosures
# are unreadable if the card is imaged by a casual finder or a non-root
# process). The key lives OUTSIDE the data dir, owned by the app user, mode 600.
# This is the "key-on-device, auto-boot" model — honest about its limit: an
# attacker with the card AND the ability to read that key file can still
# decrypt, so it is paired with physical security, not a substitute for it.
# When the env var is unset (dev / non-Pi hosts) we fall back to stock sqlite3
# and nothing changes. The key-file contents are the SQLCipher raw-key literal
# `x'<64 hex chars>'`.
# Key discovery: the env var wins, but fall back to the conventional install
# path so maintenance scripts run by hand (seed_pilot, encrypt_db, backups)
# work without the operator having to remember to export the variable. Without
# this fallback those scripts open the encrypted file with stock sqlite3 and
# fail with a very alarming "file is not a database" that looks like corruption.
_DEFAULT_KEY_PATH = "/etc/okae/db.key"
_DB_KEY: str | None = None
_key_file = os.environ.get("OKAE_DB_KEY_FILE", "").strip()
if not _key_file and os.path.exists(_DEFAULT_KEY_PATH):
    _key_file = _DEFAULT_KEY_PATH
if _key_file and os.path.exists(_key_file):
    try:
        with open(_key_file) as _kf:
            _DB_KEY = _kf.read().strip() or None
    except OSError:
        _DB_KEY = None
# A device that was TOLD to use a key (OKAE_DB_KEY_FILE set in its settings) but has none (a scrubbed or imaged
# card, a lost file) must never fall back to stock sqlite and quietly create a plaintext database: see
# _connect. Development and test hosts set no key file and are unchanged.
_KEY_REQUIRED = bool(os.environ.get("OKAE_DB_KEY_FILE", "").strip())

if _DB_KEY:
    from sqlcipher3 import dbapi2 as _dbdriver  # type: ignore
else:
    _dbdriver = sqlite3

# The active driver's exception classes. On a shipping device `_dbdriver` is
# sqlcipher3, whose exceptions are NOT subclasses of stdlib sqlite3's — proven
# on the Pi: `issubclass(sqlcipher3.IntegrityError, sqlite3.IntegrityError)`
# is False. Every `except sqlite3.IntegrityError` in the app was therefore
# DEAD CODE on exactly the machines that ship, including the guard protecting
# a student's SSE stream from a mid-turn foreign-key race. Import these
# instead of the stdlib names.
IntegrityError = _dbdriver.IntegrityError
OperationalError = _dbdriver.OperationalError
DatabaseError = _dbdriver.DatabaseError

# v4.2.5 round-9 audit R9#11 MED — make the DB path overridable via env
# so the smoke suite can point at a fresh temp file instead of the
# production `data/tutor.db`. Pre-fix every test ran against the live
# DB; tests like `test_admin_audit_is_append_only` even left rows
# behind because round-7 F8's append-only trigger blocks the cleanup
# DELETE. With `OKAE_DB_PATH` set, conftest can swap a tmp_path
# database for the duration of the test session.
import os as _os

from app.config import DATA_DIR

_db_override = _os.environ.get("OKAE_DB_PATH")
DB_PATH = Path(_db_override) if _db_override else (DATA_DIR / "tutor.db")

# ---------- base schema ----------

BASE_SCHEMA = """
-- v4.2.5 round-5 audit Code#11 — app_settings was created on-demand
-- inside deployment.py and settings.py with inline DDL on every call.
-- Now declared once here so init_db() owns the schema and the runtime
-- code paths don't re-run CREATE on each dismiss/snapshot.
CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pin_hash    TEXT NOT NULL,
    grade       TEXT,
    language    TEXT DEFAULT 'en',
    role        TEXT NOT NULL DEFAULT 'student',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login  TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,
    started_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at    TIMESTAMP,
    bridge_summary TEXT,            -- "Last session bridge" generated at close
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    rag_sources     TEXT,            -- JSON list of {source,page,distance}
    rag_confidence  REAL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id)    REFERENCES users(id)    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS student_insights (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL,
    insight_text       TEXT NOT NULL,
    source_session_id  INTEGER,
    extracted_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- One row per student, upserted by the teacher dashboard.
CREATE TABLE IF NOT EXISTS teacher_notes (
    user_id            INTEGER PRIMARY KEY,
    note_text          TEXT,           -- private annotations the tutor sees
    weekly_objective   TEXT,           -- e.g. "Chapter 4 by Friday"
    updated_by         INTEGER,        -- admin user id
    updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS safety_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER,
    session_id    INTEGER,
    event_type    TEXT NOT NULL,       -- 'jailbreak' | 'output_block' | 'distress' | 'too_long'
    severity      TEXT NOT NULL,       -- 'low' | 'medium' | 'high' | 'critical'
    source        TEXT NOT NULL,       -- 'input' | 'output' | 'distress'
    trigger_text  TEXT,                -- captured for teacher review
    action_taken  TEXT,                -- 'refusal' | 'replaced' | 'logged'
    reviewed_by   INTEGER,
    reviewed_at   TIMESTAMP,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)     REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (session_id)  REFERENCES sessions(id) ON DELETE SET NULL,
    FOREIGN KEY (reviewed_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS mastery_map (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    concept       TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'not_started', -- not_started | exposed | learning | struggling | mastered
    streak        INTEGER NOT NULL DEFAULT 0,
    error_pattern TEXT,
    last_attempt  TIMESTAMP,
    -- prerequisites: JSON array of concept names that should be mastered
    -- before tackling this one. Used by adaptive engine to back up.
    prerequisites TEXT,
    UNIQUE(user_id, concept),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS quiz_results (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    session_id    INTEGER,
    concept       TEXT NOT NULL,
    question      TEXT NOT NULL,
    student_answer TEXT,
    correct       INTEGER NOT NULL,         -- 0 / 1
    error_type    TEXT,
    difficulty    REAL,
    -- v4.2.5 round-9 audit (R9#11 MED side-effect) — also bake
    -- `self_confidence` into BASE_SCHEMA so a FRESH install
    -- (test temp DB; new Pi flash) doesn't fail on the
    -- ix_quiz_calibration index below, which references this
    -- column. Production DBs already have it via the additive
    -- migration at line 281; fresh installs need the column at
    -- BASE_SCHEMA time so the partial index can be created.
    self_confidence INTEGER,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id)    ON DELETE CASCADE,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS scheduled_reviews (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    concept    TEXT NOT NULL,
    due_at     TIMESTAMP NOT NULL,
    interval_days INTEGER NOT NULL DEFAULT 1,
    last_quiz_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, concept),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Per-provider on/off switches (teacher-controllable). Default: enabled.
CREATE TABLE IF NOT EXISTS pack_settings (
    provider    TEXT PRIMARY KEY COLLATE NOCASE,
    enabled     INTEGER NOT NULL DEFAULT 1,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_reviews_due        ON scheduled_reviews(user_id, due_at);
CREATE INDEX IF NOT EXISTS ix_messages_user      ON messages(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_messages_session   ON messages(session_id, created_at);
CREATE INDEX IF NOT EXISTS ix_sessions_user      ON sessions(user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS ix_insights_user      ON student_insights(user_id, extracted_at DESC);
CREATE INDEX IF NOT EXISTS ix_safety_user        ON safety_log(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_safety_unreviewed  ON safety_log(reviewed_at, severity);
CREATE INDEX IF NOT EXISTS ix_mastery_user       ON mastery_map(user_id);
CREATE INDEX IF NOT EXISTS ix_quiz_user          ON quiz_results(user_id, created_at DESC);

-- v4.2 audit fix (perf high): three indexes that hot-path queries needed.
-- mastery_summary() runs every chat turn and orders by last_attempt DESC;
-- _user_turns_since_last_insight() filters by role='user'; calibration
-- summary aggregates self_confidence over WHERE NOT NULL.
CREATE INDEX IF NOT EXISTS ix_mastery_user_last  ON mastery_map(user_id, last_attempt DESC);
CREATE INDEX IF NOT EXISTS ix_messages_user_role ON messages(user_id, role, created_at);
-- v4.2.5 round-10 audit R10#9 LOW + round-11 audit R11#8 MED —
-- `ix_messages_created_at` was originally placed here (BASE_SCHEMA)
-- so it ran on every worker `init_db()`. On a long-tenured Pi with
-- ~270k rows the cold-cache index build held an EXCLUSIVE lock on
-- `messages` for several seconds; concurrent gunicorn workers then
-- hit `database is locked` after the busy_timeout and crash-looped
-- on startup. Moved into NON_ADDITIVE_MIGRATIONS (version 1) so it
-- runs exactly once — the second worker sees `version=1` already
-- applied and skips the lock entirely.
CREATE INDEX IF NOT EXISTS ix_quiz_calibration   ON quiz_results(user_id, self_confidence)
  WHERE self_confidence IS NOT NULL;

-- Mock exams (teacher-assigned, multi-question, timed, auto-graded)
CREATE TABLE IF NOT EXISTS mock_exams (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    subject         TEXT,
    grade           TEXT,
    duration_min    INTEGER NOT NULL DEFAULT 30,
    total_points    INTEGER NOT NULL DEFAULT 100,
    instructions    TEXT,
    created_by      INTEGER,
    due_at          TIMESTAMP,
    is_active       INTEGER NOT NULL DEFAULT 1,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_exams_active ON mock_exams(is_active, due_at DESC);

CREATE TABLE IF NOT EXISTS mock_exam_questions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id         INTEGER NOT NULL,
    ordering        INTEGER NOT NULL DEFAULT 0,
    question_text   TEXT NOT NULL,
    expected_answer TEXT,
    rubric          TEXT,
    points          INTEGER NOT NULL DEFAULT 10,
    concept         TEXT,
    FOREIGN KEY (exam_id) REFERENCES mock_exams(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_eq_exam ON mock_exam_questions(exam_id, ordering);

CREATE TABLE IF NOT EXISTS mock_exam_attempts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    started_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    submitted_at    TIMESTAMP,
    auto_graded_at  TIMESTAMP,
    total_score     REAL,
    max_score       REAL,
    status          TEXT NOT NULL DEFAULT 'in_progress',
    UNIQUE(exam_id, user_id),
    FOREIGN KEY (exam_id) REFERENCES mock_exams(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_attempt_user ON mock_exam_attempts(user_id, exam_id);

CREATE TABLE IF NOT EXISTS mock_exam_answers (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_id      INTEGER NOT NULL,
    question_id     INTEGER NOT NULL,
    student_answer  TEXT,
    score           REAL,
    feedback        TEXT,
    answered_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(attempt_id, question_id),
    FOREIGN KEY (attempt_id) REFERENCES mock_exam_attempts(id) ON DELETE CASCADE,
    FOREIGN KEY (question_id) REFERENCES mock_exam_questions(id) ON DELETE CASCADE
);
"""

# ---------- additive migrations ----------
#
# Format: (table, column_name, column_def). ALTER TABLE ADD COLUMN runs
# only if the column is not already present. SQLite doesn't allow non-constant
# defaults via ALTER, so DEFAULTs here must be literal.
ADDITIVE_COLUMNS = [
    # Tutor intelligence #1 + #9 — student self-description and "teach me like..." mode
    ("users", "about_me",            "TEXT"),
    ("users", "learning_style",      "TEXT"),
    # Tutor intelligence #2 — geo personalization
    ("users", "geo_country",         "TEXT"),
    ("users", "geo_region",          "TEXT"),
    # Teacher Layer-4 controls (per-student kill switches)
    ("users", "voice_enabled",       "INTEGER NOT NULL DEFAULT 1"),
    ("users", "camera_enabled",      "INTEGER NOT NULL DEFAULT 1"),
    ("users", "session_time_limit",  "INTEGER NOT NULL DEFAULT 0"),  # minutes, 0=off
    ("users", "is_locked",           "INTEGER NOT NULL DEFAULT 0"),
    # Per-message provenance for teacher review + insight extraction
    ("messages", "input_mode",        "TEXT NOT NULL DEFAULT 'text'"),  # 'text' | 'voice' | 'image'
    ("messages", "emotional_state",   "TEXT"),                          # 'frustrated' | 'confident' | 'distress' | null
    ("messages", "difficulty_at_time","REAL"),
    # Tutor intelligence #13 — last-session bridge written when a session ends.
    ("sessions", "bridge_summary",    "TEXT"),
    # v4 — translation mode toggle (off | enhanced | full | auto). 'auto'
    # means: enhanced if student.language ≠ English, off if English.
    ("users", "translation_mode",     "TEXT NOT NULL DEFAULT 'auto'"),
    # v4 — confidence calibration: per-quiz self-rating (1-5)
    ("quiz_results", "self_confidence", "INTEGER"),
    # v4 Tier-2 — IEP / accommodations: teacher-set, immutable preferences
    # that ALWAYS apply for a given student. e.g. "extra time, simpler
    # vocabulary, read prompts aloud, no metaphors". Free text up to ~600 chars.
    ("users", "iep_accommodations",   "TEXT"),
    # v4 Tier-2 — time-window restriction: HH:MM-HH:MM string, or NULL/empty
    # for no restriction. e.g. "16:00-18:00" = only 4-6 PM allowed.
    # Daily window. Weekend allow flag stored separately.
    ("users", "access_time_window",   "TEXT"),
    ("users", "access_weekend_ok",    "INTEGER NOT NULL DEFAULT 1"),
    # v4 Tier-2 — substitute-teacher mode: teacher-uploaded lesson plan
    # for the day or week. When set, the tutor weaves it into every reply.
    # ~2000 chars max so it fits the prompt budget.
    ("teacher_notes", "active_lesson_plan", "TEXT"),
    # v4 Tier-2 — subject-locked sessions: a teacher can lock a session
    # to a specific subject for a student. Tutor refuses off-topic detours.
    ("sessions", "locked_subject",    "TEXT"),
    # v4.2.4 audit fixes — B2 + B3 brute-force protection
    ("users", "failed_login_count",   "INTEGER NOT NULL DEFAULT 0"),
    ("users", "lockout_until_ms",     "INTEGER NOT NULL DEFAULT 0"),
    # v4.2.4 audit fix B5 — soft-delete with 7-day grace before purge.
    # When set, the user is treated as logged out + invisible to picker, but
    # the row + cascade-protected children still exist. A nightly sweep
    # deletes when delete_after_ms ≤ now.
    ("users", "delete_after_ms",      "INTEGER NOT NULL DEFAULT 0"),
    # v4.2.4 audit fix H7 — POCSO mandatory-reporting acknowledgement.
    # Set when the teacher (or DSL, when H3 lands) clicks "I have escalated
    # this per local mandatory-reporter law." Separate from `reviewed_at`.
    ("safety_log", "mandatory_reporting_acknowledged_at", "TIMESTAMP"),
    ("safety_log", "mandatory_reporting_acknowledged_by", "INTEGER"),
    # v4.2.4 audit fix M2 — preserve granular category in a separate column
    # so we can coarsen `event_type` to `panic:reviewed` after acknowledgement
    # without losing the granular signal for the audit trail.
    ("safety_log", "category",        "TEXT"),
    # v4.2.4 audit fix H3 — designated safeguarding lead role flag and
    # per-teacher student assignment table (see DSL_SCHEMA below).
    ("users", "is_dsl",               "INTEGER NOT NULL DEFAULT 0"),
    # v4.3.1 pilot — forced first-login password change. Set to 1 on the
    # shipped default teacher account so the dashboard stays locked behind a
    # "set your own password" screen until the teacher rotates the documented
    # default. Cleared to 0 the moment they set a real password.
    ("users", "must_change_password", "INTEGER NOT NULL DEFAULT 0"),
    # v4.2.4 audit fix M8 — per-PDF visibility lives in a fresh table since
    # `library` is a ChromaDB-backed view rather than a SQLite table. See
    # PDF_VISIBILITY_SCHEMA below.
    # v4.2.4 perf-fix #17 — fast indexable signal "did this assistant reply
    # cite at least one curriculum source?". Used by admin.overview and
    # students_with_stats — both used to scan messages.rag_sources TEXT,
    # which can't use an index. history.append() backfills this on insert.
    ("messages", "has_rag", "INTEGER NOT NULL DEFAULT 0"),
    # v4.2.5 round-5 audit i18n F6 — preserve the original Unicode
    # filename for non-Latin uploads. `secure_filename()` strips
    # non-ASCII; pre-fix a teacher uploading "गणित_कक्षा_5.pdf" got
    # "_5.pdf" as the citation label everywhere. The on-disk name stays
    # ASCII for filesystem safety; the display_name is shown in the
    # library + cite-pill UI.
    ("pdf_visibility", "display_name", "TEXT"),
    # v4.2.5 round-6 audit Sec#4 — denormalised target name in the
    # audit log. After a hard-delete via the daemon sweep, the old
    # `target_id` is a dangling integer; UI rendering "user 42" for a
    # row whose user is gone is unhelpful. The name carries forward.
    ("admin_audit", "target_name", "TEXT"),
    # 2026-12-11 — the student's "Textbook only" switch: 1 on, 0 off, NULL = not chosen, so the deployment default
    # (OKAE_TEXTBOOK_ONLY_DEFAULT, read at call time) decides. See app/services/textbook_only.py.
    ("users", "textbook_only", "INTEGER"),
    # 2026-12-11 — what kind of answer an assistant message is, so the page can show its label again when a chat is
    # reloaded: textbook | general | fast | textbook_only | computed | reviewed, or NULL (care, refusals, older rows).
    ("messages", "answer_kind", "TEXT"),
]


# v4 Tier-2: project mode (multi-session scaffolded learning).
# A project is a long-form goal ("Build a 3-page report on the water cycle")
# broken into stages — research, outline, draft, revise, present. State
# persists across sessions; the tutor knows where the student is and what's
# next. Powered by the 8B's larger context — wasn't possible on the 2B.
PROJECTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    title           TEXT NOT NULL,
    subject         TEXT,
    description     TEXT,
    -- JSON array of {title, status, notes} stages
    stages_json     TEXT NOT NULL DEFAULT '[]',
    current_stage   INTEGER NOT NULL DEFAULT 0,
    -- 'active' | 'paused' | 'completed' | 'abandoned'
    status          TEXT NOT NULL DEFAULT 'active',
    -- per-project freeform notes the tutor accumulates across sessions
    notes           TEXT,
    created_by      INTEGER,         -- teacher_id if assigned, else null
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at    TIMESTAMP,
    FOREIGN KEY (user_id)    REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_projects_user_status ON projects(user_id, status);
"""


# v4.2.4 audit fixes — schema additions for safety/auth/privacy hardening
# (B5 grace-period delete audit, H3 DSL student assignments, M8 per-PDF
# visibility, M5 export audit log).
SECURITY_SCHEMA = """
-- B5: per-deletion audit row, written when a student account is queued for
-- delete. Holds the deletion reason + when it was scheduled + any teacher
-- countersignature, so a 7-day-later sweep has full provenance.
CREATE TABLE IF NOT EXISTS deletion_audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER,
    user_name       TEXT NOT NULL,
    requested_by    INTEGER,        -- self-delete: same as user_id; teacher: admin id
    requested_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    scheduled_for   TIMESTAMP NOT NULL,
    cancelled_at    TIMESTAMP,
    completed_at    TIMESTAMP,
    reason          TEXT
);

-- H3: which teacher is responsible for which student. NULL = unassigned.
-- A safety event is visible to the assigned teacher and to any user with
-- is_dsl=1. Empty table = "every teacher sees every student" (back-compat).
CREATE TABLE IF NOT EXISTS teacher_assignments (
    teacher_id      INTEGER NOT NULL,
    student_id      INTEGER NOT NULL,
    assigned_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (teacher_id, student_id),
    FOREIGN KEY (teacher_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE
);

-- M8: per-PDF visibility. NULL/missing = class-wide (the original behaviour).
-- 'admin' = admin-only; 'student:<id>' = single-student.
CREATE TABLE IF NOT EXISTS pdf_visibility (
    source          TEXT PRIMARY KEY,
    visibility      TEXT NOT NULL DEFAULT 'class',
    set_by          INTEGER,
    set_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- M5: who exported the class CSV / per-student bundle, when, what for.
-- Lets a parent's later DSAR show exactly when their child's data left
-- the dashboard.
CREATE TABLE IF NOT EXISTS export_audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id        INTEGER NOT NULL,
    target_user_id  INTEGER,             -- null when bulk
    kind            TEXT NOT NULL,       -- 'csv' | 'student_json' | 'self_export'
    bytes_returned  INTEGER,
    requested_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    note            TEXT
);
CREATE INDEX IF NOT EXISTS ix_export_audit_actor ON export_audit(actor_id, requested_at DESC);

-- v4.2.5 ENT-5 — every state-changing admin action gets a row here.
-- A teacher (or, more importantly, the audit-trail-needs-this regulator)
-- can answer "who toggled is_locked on student X, when, from what IP?"
-- in one query. Free-text `details_json` carries before/after values
-- without us having to schema-design every possible action shape.
CREATE TABLE IF NOT EXISTS admin_audit (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id        INTEGER,             -- the teacher who took the action
    actor_name      TEXT,                -- denormalised so deletes don't break the audit
    action          TEXT NOT NULL,       -- 'student.profile_update' | 'student.delete' | 'safety.review' | 'pdf.delete' | ...
    target_kind     TEXT,                -- 'user' | 'safety_event' | 'pdf' | 'exam'
    target_id       INTEGER,
    details_json    TEXT,                -- JSON blob: before/after, reason, etc.
    request_id      TEXT,                -- correlates to logger.py request_id
    remote_addr     TEXT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_admin_audit_actor  ON admin_audit(actor_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_admin_audit_target ON admin_audit(target_kind, target_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_admin_audit_action ON admin_audit(action, created_at DESC);

-- v4.2.5 round-7 audit F8 MED — append-only enforcement at the SQL
-- layer. Pre-fix any process with the SQLite file (a malicious admin
-- with shell access, an attacker who escalated to read+write the
-- single .db file, even a benign migration script) could simply
-- `UPDATE admin_audit SET ...` or `DELETE FROM admin_audit WHERE ...`
-- and the regulator-visible trail would silently change. The
-- application code only ever inserts; there is no legitimate
-- update/delete path. SQLite triggers cannot prevent DROP TABLE,
-- but `RAISE(ABORT, ...)` does block UPDATE/DELETE from inside
-- the database engine. (Operators who genuinely need to redact
-- e.g. for a GDPR right-to-erasure request can disable the trigger,
-- redact, then re-enable, leaving the trigger-disabled action
-- itself in the systemd journal.)
CREATE TRIGGER IF NOT EXISTS admin_audit_no_update
BEFORE UPDATE ON admin_audit
BEGIN
    SELECT RAISE(ABORT, 'admin_audit is append-only (round-7 F8)');
END;
CREATE TRIGGER IF NOT EXISTS admin_audit_no_delete
BEFORE DELETE ON admin_audit
BEGIN
    SELECT RAISE(ABORT, 'admin_audit is append-only (round-7 F8)');
END;

-- v4.2.5 round-5 audit DM#6 — schema-version tracking. `_run_additive_migrations`
-- handles new columns idempotently, but any future migration that needs
-- UPDATE-style backfill or a non-additive ALTER must record itself here
-- so re-runs become no-ops.
CREATE TABLE IF NOT EXISTS schema_versions (
    version     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    applied_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    note        TEXT
);

-- v4.2.5 audit DM#8 — composite index that the dashboard's default
-- "show me unreviewed events for these students" query actually uses.
CREATE INDEX IF NOT EXISTS ix_safety_user_unrev
    ON safety_log(user_id, reviewed_at, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_deletion_audit_user
    ON deletion_audit(user_id, completed_at);
CREATE INDEX IF NOT EXISTS ix_export_audit_target
    ON export_audit(target_user_id, requested_at DESC);
"""


# v4.2.5 round-5 audit DM#6 — non-additive migrations. Each entry is a
# (version, name, sql_or_callable) tuple. Applied in order; once a
# version is recorded in `schema_versions`, it is never re-applied.
# Pure column-adds still belong in ADDITIVE_COLUMNS for clarity.
NON_ADDITIVE_MIGRATIONS: list[tuple[int, str, str]] = [
    # v4.2.5 round-11 audit R11#8 MED — one-shot creation of the
    # `messages.created_at` index used by R9#2's CSV-export 24h
    # aggregate. Behind a schema_versions guard so multi-worker
    # boot doesn't race two CREATE INDEX statements against the
    # same locked table on a long-tenured Pi.
    (
        1,
        "ix_messages_created_at",
        "CREATE INDEX IF NOT EXISTS ix_messages_created_at "
        "ON messages(created_at);",
    ),
]


# v4 schema additions — vocabulary auto-builder. Per-student vocab list with
# definition + L1 translation + spaced-rep schedule. Words are detected
# either passively (LLM tagged) or actively (student tap-to-add via L3).
VOCAB_SCHEMA = """
CREATE TABLE IF NOT EXISTS vocab (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    word            TEXT NOT NULL,
    language        TEXT,                              -- ISO of the word's source language (usually 'en')
    definition      TEXT,                              -- English definition
    l1_translation  TEXT,                              -- translation in the student's L1
    seen_count      INTEGER NOT NULL DEFAULT 1,
    correct_count   INTEGER NOT NULL DEFAULT 0,
    next_review_at  TIMESTAMP,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, word, language),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_vocab_user_review ON vocab(user_id, next_review_at);
"""


def _connect(path: Path = DB_PATH) -> sqlite3.Connection:
    if _KEY_REQUIRED and not _DB_KEY and not Path(path).exists():
        raise RuntimeError(
            "refusing to create an unencrypted database: this device is configured to use a database key "
            "(OKAE_DB_KEY_FILE) but the key file is missing or empty. A scrubbed or imaged card gets a new "
            "key from okae-firstboot; run it (or restore the key) instead of continuing. No database was created.")
    conn = _dbdriver.connect(path)
    # SQLCipher: the key PRAGMA MUST be the first statement on the connection,
    # before any other pragma or query, or the page-1 header can't be decrypted.
    if _DB_KEY:
        conn.execute('PRAGMA key = "%s"' % _DB_KEY)
    conn.row_factory = _dbdriver.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    # v4.2 audit fix (perf): tune for Pi 5 with up to 5 concurrent students.
    # synchronous=NORMAL is safe under WAL — fsync only at checkpoint, not
    # every commit. cache_size=-20000 is ~20 MB of in-memory page cache.
    # mmap_size=256MB lets SQLite mmap the hot pages on Pi 5 NVMe / SD.
    # temp_store=MEMORY keeps temp tables off the SD card.
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA cache_size = -20000")
    conn.execute("PRAGMA mmap_size = 268435456")
    conn.execute("PRAGMA temp_store = MEMORY")
    # v4.2.5 round-5 audit DM#5 — WAL housekeeping. Pre-fix tutor.db-wal
    # could grow without bound under classroom load. autocheckpoint at
    # 1000 pages keeps WAL ≤ ~4 MB in steady state; size-limit caps it
    # at 64 MB even under stalled-reader pressure.
    conn.execute("PRAGMA wal_autocheckpoint = 1000")
    conn.execute("PRAGMA journal_size_limit = 67108864")
    # v4.2.5 round-7 audit F1 CRIT — busy_timeout. Default is 0; the
    # second concurrent writer's `BEGIN IMMEDIATE` then raises
    # `database is locked` synchronously instead of blocking-and-
    # retrying. Round-6's transactional admin_update_user_with_diff
    # actively DoS'd routine teacher edits. 5 seconds is generous;
    # any wait longer means a real deadlock or a runaway purge.
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _run_non_additive_migrations(conn: sqlite3.Connection) -> None:
    """v4.2.5 audit DM#6 — apply each entry in NON_ADDITIVE_MIGRATIONS
    exactly once. The table is created earlier via SECURITY_SCHEMA."""
    applied = {r["version"] for r in conn.execute(
        "SELECT version FROM schema_versions"
    ).fetchall()}
    for version, name, sql in NON_ADDITIVE_MIGRATIONS:
        if version in applied:
            continue
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_versions (version, name) VALUES (?, ?)",
            (version, name),
        )


def _run_additive_migrations(conn: sqlite3.Connection) -> None:
    seen: dict[str, set[str]] = {}
    for table, col, col_def in ADDITIVE_COLUMNS:
        if table not in seen:
            seen[table] = _table_columns(conn, table)
        if col in seen[table]:
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
        seen[table].add(col)


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.executescript(BASE_SCHEMA)
        # v4 — vocabulary builder + project mode (idempotent CREATE IF NOT EXISTS)
        conn.executescript(VOCAB_SCHEMA)
        conn.executescript(PROJECTS_SCHEMA)
        # v4.2.4 — security/auth/privacy hardening additions.
        conn.executescript(SECURITY_SCHEMA)
        # Learning profiles (versioned) and the teacher's suggestion queue.
        from app.services.learner_profile import SCHEMA as _LEARNER_PROFILE_SCHEMA
        conn.executescript(_LEARNER_PROFILE_SCHEMA)
        _run_additive_migrations(conn)
        # v4.2.5 audit DM#6 — non-additive migrations gated on schema_versions.
        _run_non_additive_migrations(conn)
        # v4.2.4 perf-fix #5 — explicit composite index on the join columns
        # the exam grader and attempt-detail queries hit. Schema declares
        # UNIQUE(attempt_id, question_id) which IS already an index, but
        # the query planner sometimes prefers the question_id-leading
        # access path; this index is its own thing keyed exactly the way
        # those joins read.
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_mea_attempt_q "
            "ON mock_exam_answers(attempt_id, question_id)"
        )
        # v4.2.4 perf-fix #17 — index on the new has_rag column.
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_messages_has_rag "
            "ON messages(role, has_rag)"
        )
        # Backfill has_rag for existing rows (idempotent).
        conn.execute(
            "UPDATE messages SET has_rag = 1 "
            "WHERE has_rag = 0 AND role = 'assistant' "
            "  AND rag_sources IS NOT NULL AND rag_sources != '' "
            "  AND rag_sources != '[]'"
        )
        conn.commit()
    # v4.2.4 audit fix L6 — tighten file mode on the DB itself. Flask app
    # runs as a single user; group/world have no business reading the SQLite
    # file. Idempotent — chmod is a no-op if already 600.
    try:
        for suffix in ("", "-wal", "-shm"):
            p = DB_PATH.with_name(DB_PATH.name + suffix)
            if p.exists():
                p.chmod(0o600)
    except OSError:
        pass


@contextmanager
def standalone_db():
    conn = _connect()
    try:
        yield conn
    finally:
        conn.close()


# ---------- JSON helpers ----------

def dumps_sources(sources: list[dict] | None) -> str | None:
    if not sources:
        return None
    return json.dumps(sources)


def loads_sources(raw: str | None) -> list[dict]:
    if not raw:
        return []
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return []
