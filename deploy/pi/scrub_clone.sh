#!/usr/bin/env bash
# Make a COPY of a box's card safe to run in another box.
#
# A card copied from a working box (Raspberry Pi "SD Card Copier", rpi-clone, dd) carries that
# box's identity: its home Wi-Fi name and password, SSH host keys, machine-id, hostname, the
# session-signing secret, the dev-box marker (which keeps the classroom hotspot OFF), and every
# student record. Run this ONCE on the copy, in the NEW box, before it goes anywhere.
#
#   sudo bash deploy/pi/scrub_clone.sh            # shows what it would do, changes nothing
#   sudo bash deploy/pi/scrub_clone.sh --apply    # does it
#   add --keep-students to keep the student bundle: database, its key, its backups and their passphrase
#       (default: all removed, fresh seed on next boot)
#   add --keep-uploads to keep the teacher-uploaded library files (default: removed, they belong to the old school)
#
# Safety: the copy is byte-identical to its original, so it cannot tell them apart by any file.
# The board's hardware serial is not on the card. `remember-serial` (run on the ORIGINAL box)
# writes its serial into /etc/okae/master-serial; this script refuses to run on a board whose
# serial matches it. Without that file it refuses to run with --apply unless the operator types
# the last 4 characters of this board's serial.
set -euo pipefail
ROOT="${OKAE_SCRUB_ROOT:-}"                 # tests point this at a scratch tree
APPLY=0; KEEP_STUDENTS=0; KEEP_UPLOADS=0
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/pi/scrub_lib.sh
. "$HERE/scrub_lib.sh"
for a in "$@"; do
  case "$a" in
    --apply) APPLY=1 ;;
    --keep-students) KEEP_STUDENTS=1 ;;
    --keep-uploads) KEEP_UPLOADS=1 ;;
    remember-serial) MODE=remember ;;
    *) echo "unknown argument: $a"; exit 2 ;;
  esac
done
serial() {
  if [ -n "${OKAE_SCRUB_SERIAL:-}" ]; then printf '%s' "$OKAE_SCRUB_SERIAL"; return; fi
  tr -d '\0' < /sys/firmware/devicetree/base/serial-number 2>/dev/null || awk '/^Serial/{print $3}' /proc/cpuinfo
}
SER="$(serial)"
MASTER_FILE="$ROOT/etc/okae/master-serial"

if [ "${MODE:-}" = remember ]; then
  mkdir -p "$ROOT/etc/okae"; printf '%s\n' "$SER" > "$MASTER_FILE"
  echo "Recorded this board ($SER) as the original. A copy of this card will refuse to scrub on it."
  exit 0
fi

if [ -f "$MASTER_FILE" ] && [ "$(tr -d '[:space:]' < "$MASTER_FILE")" = "$SER" ]; then
  echo "REFUSED: this is the original board (serial $SER). Put the copied card in the OTHER box."
  exit 3
fi
if [ ! -f "$MASTER_FILE" ] && [ "$APPLY" = 1 ] && [ -z "${OKAE_SCRUB_CONFIRM:-}" ]; then
  printf "No record of the original board. Type the last 4 characters of THIS board's serial (%s) to continue: " "…${SER: -4}"
  read -r ans || ans=""
  [ "$ans" = "${SER: -4}" ] || { echo "Not confirmed. Nothing changed."; exit 4; }
fi

REPO=""
for d in "$ROOT"/home/*/open-edtech-ai-kit "$ROOT"/home/*/okae; do [ -d "$d" ] && REPO="$d" && break; done
run() { if [ "$APPLY" = 1 ]; then eval "$1"; echo "  done: $2"; else echo "  would: $2"; fi; }

echo "Scrubbing the copy on board $SER ($([ "$APPLY" = 1 ] && echo APPLY || echo dry run))"
while IFS= read -r _t; do
  run "rm -rf $_t" "remove ${_t#"$ROOT"}"
done < <(okae_scrub_targets "$ROOT" "$REPO" "$KEEP_STUDENTS" "$KEEP_UPLOADS")
if [ "$KEEP_STUDENTS" = 1 ]; then
  echo "  kept: the student bundle (--keep-students): database, key, backups and their passphrase. It holds the original box's students and chats."
fi
run ": > '$ROOT/etc/machine-id'" "clear machine-id (a fresh one on next boot)"
run "printf 'okae\n' > '$ROOT/etc/hostname'" "set the hostname to okae (first boot names it per device)"
if [ -f "$ROOT/etc/okae/tutor.env" ]; then
  run "okae_scrub_env '$ROOT/etc/okae/tutor.env'" "drop secrets from tutor.env (bootstrap password, AP name and password, token) and reset the allowed web addresses to the classroom defaults"
fi
run "okae_scrub_journal '$ROOT'" "empty the journal"
run "okae_scrub_history '$ROOT'" "clear shell history"
[ "$APPLY" = 1 ] && echo "Done. Reboot this box; it starts as a new device." || echo "Dry run only. Add --apply to do it."
