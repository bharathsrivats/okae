#!/usr/bin/env bash
# v4.2.5 audit Deploy#12 — backup procedure for the OKAE database +
# session secret. Designed to be safe to run while edtech-tutor.service
# is still serving traffic (uses SQLite's atomic .backup, which is
# WAL-aware, instead of plain `cp` which could capture a half-written page).
#
# Usage:
#   bash scripts/backup.sh /media/usb            # one-shot, prefixed with date
#   bash scripts/backup.sh /media/usb --quiet    # silent (cron / systemd timer)
#
# What gets backed up:
#   - data/tutor.db        (the entire learning record — ~10-50 MB typically)
#   - data/session.secret  (cookie signing key — restoring keeps cookies valid)
# What does NOT (rebuildable from source PDFs):
#   - data/chroma/         (1.5M-chunk embedding index, ~3 GB; re-ingest restores)
#
# Cron: 30 02 * * * /home/pi/open-edtech-ai-kit/scripts/backup.sh /media/usb --quiet

set -euo pipefail

# ============================================================================
# DEPRECATED — privacy audit. This script copies tutor.db to external media
# UNENCRYPTED: the entire learning record (children's chat transcripts and
# safety disclosures) readable by anyone who picks up the USB stick. The
# supported path is the encrypted export (SQLCipher keyed to a teacher
# passphrase): the teacher dashboard's Backup button, or
#     python -m scripts.okae_data export --out <file> --passphrase-file <f>
# Set OKAE_ALLOW_PLAINTEXT_BACKUP=1 to run anyway (e.g. into an encrypted
# destination volume you manage yourself).
# ============================================================================
if [ "${OKAE_ALLOW_PLAINTEXT_BACKUP:-0}" != "1" ]; then
  echo "backup.sh is deprecated: it writes the learning record UNENCRYPTED." >&2
  echo "Use the teacher dashboard's Backup button, or scripts.okae_data export." >&2
  echo "Set OKAE_ALLOW_PLAINTEXT_BACKUP=1 to override deliberately." >&2
  exit 2
fi

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DEST_DIR="${1:-}"
QUIET="${2:-}"

if [ -z "$DEST_DIR" ]; then
  echo "usage: $0 <destination-dir> [--quiet]" >&2
  exit 2
fi
if [ ! -d "$DEST_DIR" ]; then
  echo "destination directory does not exist: $DEST_DIR" >&2
  exit 2
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
DB_OUT="${DEST_DIR}/okae-tutor-${STAMP}.db"
SECRET_OUT="${DEST_DIR}/okae-session-${STAMP}.secret"

[ "$QUIET" = "--quiet" ] || echo "[backup] writing $DB_OUT"
sqlite3 "${REPO_DIR}/data/tutor.db" ".backup '${DB_OUT}'"
chmod 600 "$DB_OUT"

if [ -f "${REPO_DIR}/data/session.secret" ]; then
  [ "$QUIET" = "--quiet" ] || echo "[backup] writing $SECRET_OUT"
  cp "${REPO_DIR}/data/session.secret" "$SECRET_OUT"
  chmod 600 "$SECRET_OUT"
fi

# Rotation: keep last 14 backups; older ones are removed.
# v4.2.5 round-16 audit R16#2 HIGH — paired-secret pruning was broken.
# Pre-fix `${old%.db}.secret` produced `okae-tutor-<stamp>.secret`,
# but the secret files were written as `okae-session-<stamp>.secret`.
# `rm -f` then matched nothing and EVERY rotated session-signing key
# accumulated forever on the backup volume. A single USB-stick leak
# = every cookie OKAE has ever signed becomes forgeable.
# Compute the matching secret filename by string substitution on
# the actual basename, not by suffix-strip-and-re-glue.
KEEP=14
COUNT=$(ls -1 "${DEST_DIR}"/okae-tutor-*.db 2>/dev/null | wc -l | tr -d ' ')
if [ "$COUNT" -gt "$KEEP" ]; then
  PRUNE=$((COUNT - KEEP))
  ls -1tr "${DEST_DIR}"/okae-tutor-*.db | head -n "$PRUNE" | while read -r old; do
    [ "$QUIET" = "--quiet" ] || echo "[backup] pruning $old"
    rm -f "$old"
    # Translate `okae-tutor-<stamp>.db` → `okae-session-<stamp>.secret`.
    paired_secret="$(echo "$old" \
        | sed -e 's|okae-tutor-|okae-session-|' \
              -e 's|\.db$|.secret|')"
    rm -f "$paired_secret"
  done
fi

# v4.2.5 round-16 audit R16#2 HIGH — also sweep ORPHAN session-secret
# files that were never paired with a still-present .db. These
# accumulated under the pre-fix bug and a one-time clean-up keeps
# the backup volume from carrying years of dead signing keys.
ORPHAN_COUNT=0
for sec in "${DEST_DIR}"/okae-session-*.secret; do
  [ -e "$sec" ] || continue
  paired_db="$(echo "$sec" \
      | sed -e 's|okae-session-|okae-tutor-|' \
            -e 's|\.secret$|.db|')"
  if [ ! -f "$paired_db" ]; then
    [ "$QUIET" = "--quiet" ] || echo "[backup] orphan secret pruned: $sec"
    rm -f "$sec"
    ORPHAN_COUNT=$((ORPHAN_COUNT + 1))
  fi
done
if [ "$ORPHAN_COUNT" -gt 0 ] && [ "$QUIET" != "--quiet" ]; then
  echo "[backup] cleaned up ${ORPHAN_COUNT} orphan session-secret file(s)"
fi

[ "$QUIET" = "--quiet" ] || echo "[backup] done."
