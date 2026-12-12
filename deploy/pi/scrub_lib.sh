#!/usr/bin/env bash
# One list of what a copied or imaged card must not carry. Sourced by build_image.sh (the image path) and
# scrub_clone.sh (the copied-card path), so the two can never disagree again: they did, and an image from a
# device that had run a week held the weekly backups AND the passphrase that opens them.
#
#   okae_scrub_targets ROOT REPO KEEP_STUDENTS KEEP_UPLOADS   one path or glob per line (ROOT is "" on a live box)
#   okae_scrub_apply   ROOT REPO KEEP_STUDENTS KEEP_UPLOADS   removes them
#   okae_scrub_env     FILE                                    drops secrets from tutor.env, restores the classroom origins
#   okae_scrub_journal ROOT                                    empties the journal
#   okae_scrub_history ROOT                                    empties shell history
#
# --keep-students keeps ONE bundle: the student database, its key, its backups and the passphrase for them
# (the same school moving cards). Everything else in the list always goes. A plaintext database copy never stays.
OKAE_CLASSROOM_ORIGINS="http://192.168.4.1:3000,http://tutor.local:3000,http://tutor:3000,http://localhost:3000"

okae_scrub_targets() {
  local R="$1" REPO="${2:-}" KS="${3:-0}" KU="${4:-0}"
  cat <<EOF
$R/etc/okae/dev-box
$R/etc/okae/.firstboot-done
$R/etc/okae/wifi-credentials.txt
$R/etc/okae/tutor.env.bak*
$R/boot/firmware/OKAE-CREDENTIALS.txt
$R/boot/OKAE-CREDENTIALS.txt
$R/etc/hostapd/hostapd.conf
$R/etc/NetworkManager/system-connections/*.nmconnection
$R/etc/wpa_supplicant/wpa_supplicant.conf
$R/etc/ssh/ssh_host_*_key
$R/etc/ssh/ssh_host_*_key.pub
$R/var/lib/dbus/machine-id
EOF
  if [ -n "$REPO" ]; then
    cat <<EOF
$REPO/data/session.secret
$REPO/data/library_cache.json
$REPO/data/telemetry
$REPO/data/deleted_uploads
$REPO/data/setup.token
$REPO/data/tutor.db.plaintext*
$REPO/logs/*
EOF
    if [ "$KS" = 0 ]; then
      cat <<EOF
$REPO/data/tutor.db
$REPO/data/tutor.db-wal
$REPO/data/tutor.db-shm
$REPO/data/tutor.db.*bak*
$REPO/data/backups/*
$R/etc/okae/db.key
$R/etc/okae/backup.passphrase
$R/etc/okae/vault.json
$R/etc/okae/vault.env
$R/var/okae/vault.img
$R/var/lib/okae-vault/attempts.json
$R/var/lib/okae-vault/recovery-shown
EOF
    fi
    if [ "$KU" = 0 ]; then echo "$REPO/curriculum/uploads/*"; fi
  fi
}

okae_scrub_apply() {
  local t
  while IFS= read -r t; do
    # shellcheck disable=SC2086  (the globs in the list are meant to expand)
    rm -rf $t
  done < <(okae_scrub_targets "$@")
}

okae_scrub_env() {
  local f="$1"
  [ -f "$f" ] || return 0
  sed -i.okae-scrub '/^OKAE_TEACHER_BOOTSTRAP_PASSWORD=/d; /^OKAE_AP_SSID=/d; /^OKAE_AP_PASS=/d; /^OKAE_GH_TOKEN=/d; /^OKAE_ALLOWED_ORIGINS=/d' "$f"
  printf 'OKAE_ALLOWED_ORIGINS=%s\n' "$OKAE_CLASSROOM_ORIGINS" >> "$f"
  rm -f "$f.okae-scrub"
}

okae_scrub_journal() {
  local R="${1:-}"
  if [ -n "$R" ]; then rm -rf "$R"/var/log/journal/* 2>/dev/null || true
  else journalctl --rotate --vacuum-time=1s >/dev/null 2>&1 || true; fi
}

okae_scrub_history() {
  local R="${1:-}"
  truncate -s 0 "$R"/home/*/.bash_history "$R/root/.bash_history" 2>/dev/null || true
}
