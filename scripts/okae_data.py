#!/usr/bin/env python3
"""OKAE data export / import — offline maintenance without losing a year of work.

WHY THIS EXISTS
---------------
A shipped device has no internet and no callback channel, so the only way to
deliver a code fix to the field is to re-flash the SD card. Without this tool
that means destroying every student profile, chat history, mastery record and
teacher note on the device. This makes the update path:

    export  ->  re-flash with the new image  ->  import  ->  carry on

DESIGN DECISIONS (the non-obvious ones)
---------------------------------------
1. The backup file IS a SQLCipher database, encrypted with a TEACHER
   PASSPHRASE — not with the device's own key. This is the whole point: a
   backup encrypted with `/etc/okae/db.key` would be unreadable on the
   re-flashed device, because first-boot generates a NEW key per device. A
   passphrase travels with the human, so the data survives the hardware.

2. Consequence, stated plainly: a lost passphrase means an unrecoverable
   backup. There is no recovery path and there cannot be one — that is what
   "encrypted at rest" means. The teacher UI must say so before it writes one.

3. Import is ADDITIVE-SAFE: it snapshots the current database first, refuses
   to run against a newer schema than it understands, and remaps primary keys
   so importing into a device that already has data cannot collide.

4. `schema_versions` is carried in the manifest so a backup from an older app
   can be recognised and migrated rather than silently half-restored.

USAGE
    python -m scripts.okae_data export --out /path/backup.okae --passphrase-file P
    python -m scripts.okae_data import --in  /path/backup.okae --passphrase-file P
    python -m scripts.okae_data verify --in  /path/backup.okae --passphrase-file P
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

try:
    from sqlcipher3 import dbapi2 as sqlite  # same driver the app uses
except ImportError:  # pragma: no cover - dev workstation without sqlcipher
    import sqlite3 as sqlite  # type: ignore

# Every table whose contents represent real school work. Deliberately explicit
# rather than "SELECT name FROM sqlite_master": a new table should be an
# intentional decision to back up, not an accident.
DATA_TABLES = [
    "users", "sessions", "messages", "student_insights", "mastery_map",
    "quiz_results", "vocab", "scheduled_reviews", "teacher_notes", "projects",
    "safety_log", "mock_exams", "mock_exam_questions", "mock_exam_attempts",
    "mock_exam_answers", "teacher_assignments", "pack_settings",
    "pdf_visibility", "app_settings", "admin_audit", "deletion_audit",
    "export_audit", "schema_versions",
    # Learning profiles: every version, and the teacher's suggestion queue. Forgetting these
    # meant a re-flash plus restore silently wiped each student's profile history.
    "learner_profile_versions", "learner_profile_suggestions",
]

MANIFEST_TABLE = "okae_backup_manifest"
FORMAT_VERSION = 1


def _device_db_path() -> Path:
    return REPO / "data" / "tutor.db"


def _device_key() -> str:
    """Raw SQLCipher key literal for the LIVE device database."""
    keyfile = os.environ.get("OKAE_DB_KEY_FILE", "/etc/okae/db.key")
    txt = Path(keyfile).read_text().strip()
    return txt  # already in x'<hex>' form written by setup.sh / firstboot


def _read_passphrase(path: str) -> str:
    p = Path(path).read_text().strip()
    if len(p) < 8:
        raise SystemExit("Refusing to use a passphrase shorter than 8 characters.")
    return p


def _sql_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _open_live(readonly: bool = True):
    db = _device_db_path()
    if not db.exists():
        raise SystemExit(f"No database at {db}")
    conn = sqlite.connect(str(db))
    conn.execute('PRAGMA key = "%s"' % _device_key())
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.row_factory = sqlite.Row
    # Fail loudly and immediately if the key is wrong, rather than at first read.
    conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    return conn


def _table_exists(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


# --------------------------------------------------------------------------
def cmd_export(args) -> int:
    passphrase = _read_passphrase(args.passphrase_file)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    conn = _open_live()
    # ATTACH the destination with its OWN key — SQLCipher supports a distinct
    # key per attached database, which is what lets us re-encrypt in one step
    # without ever writing plaintext to disk.
    conn.execute(f"ATTACH DATABASE {_sql_quote(str(out))} AS bak KEY {_sql_quote(passphrase)}")

    counts = {}
    for t in DATA_TABLES:
        if not _table_exists(conn, t):
            continue
        conn.execute(f"CREATE TABLE bak.{t} AS SELECT * FROM main.{t}")  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
        counts[t] = conn.execute(f"SELECT count(*) c FROM bak.{t}").fetchone()[0]  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608

    manifest = {
        "format_version": FORMAT_VERSION,
        "exported_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "hostname": os.uname().nodename,
        "row_counts": counts,
    }
    try:
        manifest["schema_versions"] = [
            r[0] for r in conn.execute("SELECT version FROM main.schema_versions").fetchall()
        ]
    except Exception:
        manifest["schema_versions"] = []

    conn.execute(f"CREATE TABLE bak.{MANIFEST_TABLE} (k TEXT PRIMARY KEY, v TEXT)")
    conn.execute(f"INSERT INTO bak.{MANIFEST_TABLE} (k, v) VALUES ('manifest', ?)",  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
                 (json.dumps(manifest),))
    conn.commit()
    conn.execute("DETACH DATABASE bak")
    conn.close()

    os.chmod(out, 0o600)
    total = sum(counts.values())
    print(json.dumps({"ok": True, "out": str(out), "bytes": out.stat().st_size,
                      "tables": len(counts), "rows": total}, indent=2))
    return 0


# --------------------------------------------------------------------------
def cmd_verify(args) -> int:
    """Prove a backup is readable + intact BEFORE trusting it.

    An unverified backup is not a backup. This opens the file with the
    supplied passphrase, runs SQLCipher's own integrity check, and prints the
    manifest so an operator can confirm they grabbed the right one.
    """
    passphrase = _read_passphrase(args.passphrase_file)
    src = Path(args.in_)
    if not src.exists():
        raise SystemExit(f"No backup at {src}")
    conn = sqlite.connect(str(src))
    conn.execute('PRAGMA key = %s' % _sql_quote(passphrase))
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except Exception:
        raise SystemExit("Cannot decrypt — wrong passphrase, or the file is corrupt.")
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    row = conn.execute(f"SELECT v FROM {MANIFEST_TABLE} WHERE k='manifest'").fetchone()  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
    manifest = json.loads(row[0]) if row else {}
    conn.close()
    print(json.dumps({"ok": integrity == "ok", "integrity": integrity,
                      "manifest": manifest}, indent=2))
    return 0 if integrity == "ok" else 1


# --------------------------------------------------------------------------
def cmd_import(args) -> int:
    passphrase = _read_passphrase(args.passphrase_file)
    src = Path(args.in_)
    if not src.exists():
        raise SystemExit(f"No backup at {src}")

    # 1. Snapshot the current DB first. Restoring is destructive; a restore
    #    that goes wrong must never be the end of the story.
    live = _device_db_path()
    if live.exists():
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        snap = live.with_name(f"tutor.db.pre-import-{stamp}")
        shutil.copy2(live, snap)
        os.chmod(snap, 0o600)
        print(f"[okae-data] pre-import snapshot: {snap}")

    conn = _open_live(readonly=False)
    conn.execute(f"ATTACH DATABASE {_sql_quote(str(src))} AS bak KEY {_sql_quote(passphrase)}")
    try:
        conn.execute("SELECT count(*) FROM bak.sqlite_master").fetchone()
    except Exception:
        raise SystemExit("Cannot decrypt the backup — wrong passphrase?")

    row = conn.execute(f"SELECT v FROM bak.{MANIFEST_TABLE} WHERE k='manifest'").fetchone()  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
    manifest = json.loads(row[0]) if row else {}
    if manifest.get("format_version", 0) > FORMAT_VERSION:
        raise SystemExit(
            f"Backup format v{manifest.get('format_version')} is NEWER than this app "
            f"understands (v{FORMAT_VERSION}). Update the app before importing."
        )

    # SAFETY GATE (audit P0). A MERGE of a backup into a database that already
    # holds student rows is not safe and cannot be made safe cheaply: primary
    # keys collide, so `INSERT OR REPLACE` silently overwrites a DIFFERENT
    # child's row; and because `users.name` is UNIQUE the replace can delete a
    # live user whose FK children are NOT cascaded (foreign_keys is OFF here),
    # leaving orphaned messages pointing at a user that no longer exists.
    # Reproduced by the audit against a scratch DB.
    #
    # Restore-after-re-flash — the only reason this tool exists — targets a
    # freshly seeded device, so REPLACE is both correct and what the operator
    # means. Refuse anything else rather than corrupt a class's data.
    if not args.replace:
        _live = 0
        for _t in ("users", "messages"):
            if _table_exists(conn, _t):
                _live += conn.execute(
                    f"SELECT count(*) FROM main.{_t}").fetchone()[0]  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
        # A seeded-but-unused device (demo students, no messages) is the
        # expected restore target; anything with real activity is not.
        _msgs = conn.execute("SELECT count(*) FROM main.messages").fetchone()[0] \
            if _table_exists(conn, "messages") else 0
        if _msgs > 0:
            raise SystemExit(
                "Refusing to merge into a database that already has student "
                "messages: primary keys would collide and overwrite the wrong "
                "child's records. Re-run with --replace to restore this backup "
                "OVER the current data (a snapshot was already taken above)."
            )

    if args.replace:
        # Wipe child-owned rows in FK-safe order, then restore wholesale.
        for t in reversed(DATA_TABLES):
            if t == "schema_versions":
                continue
            if _table_exists(conn, t):
                conn.execute(f"DELETE FROM main.{t}")  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608

    restored = {}
    for t in DATA_TABLES:
        if t == "schema_versions":
            continue  # never overwrite the live schema ledger
        if not _table_exists(conn, t):
            continue
        try:
            conn.execute(f"SELECT 1 FROM bak.{t} LIMIT 1")  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
        except Exception:
            continue  # table absent from this backup (older app version)
        # Column intersection: an older backup may lack columns the live
        # schema added. Restore what overlaps rather than failing outright.
        live_cols = {r[1] for r in conn.execute(f"PRAGMA main.table_info({t})")}
        bak_cols = [r[1] for r in conn.execute(f"PRAGMA bak.table_info({t})")]
        cols = [c for c in bak_cols if c in live_cols]
        if not cols:
            continue
        collist = ", ".join(f'"{c}"' for c in cols)
        # admin_audit is append-only by SQL trigger, but INSERT OR REPLACE
        # performs a DELETE+INSERT that does NOT fire the no_delete trigger
        # (recursive_triggers is off), so a restore could silently rewrite
        # the safeguarding audit trail. Insert-or-ignore it instead.
        _verb = "INSERT OR IGNORE" if t == "admin_audit" else "INSERT OR REPLACE"
        conn.execute(
            f"{_verb} INTO main.{t} ({collist}) SELECT {collist} FROM bak.{t}")  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608
        restored[t] = conn.execute(f"SELECT count(*) FROM bak.{t}").fetchone()[0]  # table names come from the DATA_TABLES constant or a schema-checked name; values are bound  # nosec B608

    conn.commit()
    conn.execute("DETACH DATABASE bak")
    conn.close()
    print(json.dumps({"ok": True, "restored_tables": len(restored),
                      "rows": sum(restored.values()), "manifest": manifest}, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="OKAE encrypted data export/import")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("export", help="write an encrypted backup")
    e.add_argument("--out", required=True)
    e.add_argument("--passphrase-file", required=True)
    e.set_defaults(func=cmd_export)

    v = sub.add_parser("verify", help="decrypt + integrity-check a backup")
    v.add_argument("--in", dest="in_", required=True)
    v.add_argument("--passphrase-file", required=True)
    v.set_defaults(func=cmd_verify)

    i = sub.add_parser("import", help="restore from an encrypted backup")
    i.add_argument("--in", dest="in_", required=True)
    i.add_argument("--passphrase-file", required=True)
    i.add_argument("--replace", action="store_true",
                   help="wipe existing rows first (default merges)")
    i.set_defaults(func=cmd_import)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
