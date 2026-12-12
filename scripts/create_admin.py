#!/usr/bin/env python3
"""Create a teacher (admin) account from the command line.

Teacher accounts use a PASSWORD (≥12 characters with a letter + a digit,
not on the common-passwords blacklist), NOT a 4-digit PIN. Students use
4-digit PINs because they're young learners in a classroom setting and
need to type fast. Teachers control every student's data, exam authoring,
and safety logs — 10,000-combination PINs are too weak for that risk
surface.

v4.2.4 audit fix L4 — the password is read from STDIN (or interactively
via getpass when running from a TTY) instead of argv. This keeps the
password out of root's bash history and the running `ps aux` listing,
both of which previously leaked it.

Usage:
  # Interactive — recommended (uses getpass, no echo):
  python -m scripts.create_admin "Mrs. Patel"

  # From stdin (use this in setup.sh):
  echo "ChooseAStrongPass1" | python -m scripts.create_admin "Mr. Singh"

  # Reset existing teacher's password:
  python -m scripts.create_admin "Mrs. Patel" --reset-password

Admin accounts are intentionally kept out of the public student picker.
Teachers sign in at /admin with the same name + password.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from werkzeug.security import generate_password_hash

from app.models.database import init_db, standalone_db
from app.services.auth import (
    NAME_RE,
    TEACHER_PASSWORD_ALPHA_RE,
    TEACHER_PASSWORD_BLACKLIST,
    TEACHER_PASSWORD_DIGIT_RE,
    TEACHER_PASSWORD_RE,
)


def _read_password() -> str:
    """Read password from stdin if piped, otherwise prompt with getpass."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    while True:
        p1 = getpass.getpass("Teacher password (12+ chars, ≥1 letter + ≥1 digit): ")
        p2 = getpass.getpass("Confirm password: ")
        if p1 == p2:
            return p1
        print("Passwords do not match. Try again.", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or upgrade a teacher account.")
    parser.add_argument("name", help="Display name (1-40 chars)")
    parser.add_argument("--grade", default=None, help="Optional label e.g. 'Lead Teacher'")
    parser.add_argument(
        "--reset-password", "--reset-pin",   # accept both names for back-compat
        action="store_true",
        help="If the user already exists AND is already a teacher, reset their password. A student's name "
             "is refused unless --promote is also given.",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Deliberately make an existing STUDENT a teacher (with --reset-password), or create a new teacher.",
    )
    args = parser.parse_args()

    if not NAME_RE.match(args.name):
        print("ERROR: name must be 1-40 letters/spaces/'-'.", file=sys.stderr)
        return 1

    password = _read_password()
    # v4.2.4 — same validators the API uses for new-teacher signup.
    if not TEACHER_PASSWORD_RE.match(password):
        print("ERROR: teacher password must be 12-128 printable ASCII characters.",
              file=sys.stderr)
        return 1
    if not TEACHER_PASSWORD_ALPHA_RE.search(password):
        print("ERROR: teacher password must include at least one letter.",
              file=sys.stderr)
        return 1
    if not TEACHER_PASSWORD_DIGIT_RE.search(password):
        print("ERROR: teacher password must include at least one digit.",
              file=sys.stderr)
        return 1
    if password.lower() in TEACHER_PASSWORD_BLACKLIST:
        print("ERROR: that password is on the common-passwords blacklist.",
              file=sys.stderr)
        return 1

    init_db()
    pin_hash = generate_password_hash(password)

    with standalone_db() as conn:
        existing = conn.execute(
            "SELECT id, role FROM users WHERE name = ? COLLATE NOCASE",
            (args.name,),
        ).fetchone()
        if existing:
            if not args.reset_password:
                print(
                    f"ERROR: '{args.name}' already exists (role={existing['role']}).\n"
                    f"Re-run with --reset-password to overwrite.",
                    file=sys.stderr,
                )
                return 2
            if existing["role"] != "admin" and not args.promote:
                # The original finding the teacher's PIN-reset route was built to avoid: this used to make
                # any student who was named here a teacher without a word of warning.
                print(
                    f"ERROR: '{args.name}' is a {existing['role']}, not a teacher. Refusing: this would make "
                    f"them a teacher.\n"
                    f"To reset a student's PIN use the teacher console (PIN button on the student's row).\n"
                    f"To promote them on purpose, add --promote.",
                    file=sys.stderr,
                )
                return 2
            conn.execute(
                "UPDATE users SET pin_hash = ?, role = 'admin', grade = COALESCE(?, grade) "
                "WHERE id = ?",
                (pin_hash, args.grade, existing["id"]),
            )
            print(f"OK: updated '{args.name}' (id={existing['id']}) → admin, password reset.")
        else:
            cur = conn.execute(
                "INSERT INTO users (name, pin_hash, grade, role) "
                "VALUES (?, ?, ?, 'admin')",
                (args.name, pin_hash, args.grade),
            )
            print(f"OK: created admin '{args.name}' (id={cur.lastrowid}).")
        conn.commit()

    print("\nLog in at: http://localhost:3000/admin")
    print(f"Name:      {args.name}")
    # v4.2.5 round-15 audit R15#8 LOW — don't print the password length.
    # Pre-fix the line included `({len(password)} chars)`. If setup.sh
    # captures stdout (via tee or systemd-cat), or the install runs on a
    # screen/tmux session another user can attach to, the recoverable
    # length narrows brute-force search ~13× for a 12-char password.
    print("Password:  ********  (set)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
