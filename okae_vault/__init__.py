"""okae_vault: encrypted-volume logic for the encrypted build (the default for shipping images since 2026-12-11).

Design: docs/KEY_MANAGEMENT.md. This package is standard library only on purpose. A copy is installed
root-owned under /usr/local/lib/okae-vault and runs with the system Python, so it never imports the
application and a compromised application directory cannot change what runs as root.

Nothing here runs unless the build was provisioned with OKAE_ENCRYPT=1.
"""

VERSION = "1"
VOLUME_NAME = "okae-vault"
STICK_LABEL = "OKAE-KEY"
STICK_FILE = "okae.key"
MAX_SLOTS = 32          # LUKS2 keyslot ids 0..31
MAX_STICKS = 4          # two by default, one kept off site; two spare for replacement
