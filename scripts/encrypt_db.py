#!/usr/bin/env python3
"""Encrypt tutor.db in place with SQLCipher, using the key at OKAE_DB_KEY_FILE.

Idempotent + safe:
  * Stops if the key file is missing/empty (nothing to key with).
  * If the DB is ALREADY encrypted (opens with the key, not as plain sqlite),
    it's a no-op — safe to re-run on an image that shipped encrypted.
  * Keeps a plaintext backup at <db>.plaintext.bak the first time it converts.

Run with the app STOPPED (no concurrent writers). Exit non-zero on any failure
so the caller never proceeds to point the app at a half-migrated DB.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.models.database import DB_PATH  # noqa: E402

KEY_FILE = os.environ.get("OKAE_DB_KEY_FILE", "").strip()


def _read_key() -> str:
    if not KEY_FILE or not os.path.exists(KEY_FILE):
        sys.exit("ERROR: OKAE_DB_KEY_FILE not set or missing — nothing to encrypt with.")
    key = Path(KEY_FILE).read_text().strip()
    if not key:
        sys.exit("ERROR: key file is empty.")
    return key


def _is_plain_sqlite(path: str) -> bool:
    """True if the file opens as an unencrypted SQLite DB."""
    try:
        c = sqlite3.connect(path)
        c.execute("SELECT count(*) FROM sqlite_master").fetchone()
        c.close()
        return True
    except Exception:
        return False


def main() -> int:
    db = str(DB_PATH)
    key = _read_key()
    from sqlcipher3 import dbapi2 as sqlcipher

    if not os.path.exists(db):
        sys.exit(f"ERROR: {db} does not exist.")

    if not _is_plain_sqlite(db):
        # Already encrypted? Verify the key opens it, then no-op.
        try:
            c = sqlcipher.connect(db)
            c.execute('PRAGMA key = "%s"' % key)
            n = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            c.close()
            print(f"Already encrypted; key opens it ({n} users). No-op.")
            return 0
        except Exception as e:
            sys.exit(f"ERROR: {db} is not plain sqlite AND the key does not open it "
                     f"({str(e)[:60]}). Refusing to touch it.")

    # Plaintext -> encrypted.
    bak = db + ".plaintext.bak"
    if not os.path.exists(bak):
        shutil.copy2(db, bak)
        print(f"Backed up plaintext -> {bak}")
    tmp = db + ".enc.tmp"
    if os.path.exists(tmp):
        os.remove(tmp)

    con = sqlcipher.connect(db)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")           # flush WAL into main db
    con.execute('ATTACH DATABASE ? AS enc KEY "%s"' % key, (tmp,))
    con.execute("SELECT sqlcipher_export('enc')")
    con.execute("DETACH DATABASE enc")
    con.close()

    # Verify the encrypted copy before swapping it in.
    v = sqlcipher.connect(tmp)
    v.execute('PRAGMA key = "%s"' % key)
    n_enc = v.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    v.close()
    n_plain = None
    p = sqlite3.connect(bak)
    n_plain = p.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    p.close()
    if n_enc != n_plain:
        os.remove(tmp)
        sys.exit(f"ERROR: row-count mismatch (plain={n_plain} enc={n_enc}); left DB untouched.")

    os.replace(tmp, db)
    for stale in (db + "-wal", db + "-shm"):                 # belong to the old plaintext db
        if os.path.exists(stale):
            os.remove(stale)
    print(f"Encrypted {db} ({n_enc} users). Plaintext backup at {bak} — "
          f"delete it once you've confirmed the app runs on the encrypted DB.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
