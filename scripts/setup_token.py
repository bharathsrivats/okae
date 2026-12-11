#!/usr/bin/env python3
"""Print the one-time setup code for the first-boot wizard, creating it if needed.

    python -m scripts.setup_token

Prints `XXXXX-XXXXX` while the kit has no teacher account, and nothing once one exists (the wizard is
closed then). Used by deploy/pi/setup.sh for its closing banner; a teacher at the device can run it too.
"""
from __future__ import annotations

import sys

from app.models.database import init_db, standalone_db
from app.services import setup_token


def main() -> int:
    try:
        init_db()
        with standalone_db() as conn:
            admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - an installer helper: say why and fail
        print(f"setup_token: cannot read the database: {exc}", file=sys.stderr)
        return 2
    if admins:
        return 0
    tok = setup_token.ensure()
    if not tok:
        print("setup_token: could not create or read the setup code file", file=sys.stderr)
        return 2
    print(setup_token.display(tok))
    return 0


if __name__ == "__main__":
    sys.exit(main())
