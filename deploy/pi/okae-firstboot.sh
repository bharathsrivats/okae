#!/usr/bin/env bash
# ============================================================================
# OKAE first-boot per-device provisioning.
#
# Runs ONCE, before edtech-tutor, on a freshly-flashed clone of the golden
# master image. It exists because the golden master is cloned to hundreds of
# devices: anything device-unique baked into the master would be identical on
# every clone. So build_image.sh ships the image with NO db.key and NO
# tutor.db, and this script regenerates them per-device on first boot:
#
#   * a UNIQUE SQLCipher key  (else one leaked SD card decrypts the whole fleet)
#   * a fresh SEED state via scripts.seed_pilot, encrypted with that unique key: the teacher
#     account only. Demo students (PIN 1234) and the signup lock come ONLY with OKAE_SEED_DEMO=1
#     (in the environment or in /etc/okae/tutor.env), for a demonstration box, never a classroom.
#   * SSH host keys (belt-and-suspenders; build_image.sh strips them and sshd
#     regenerates on boot, but re-assert here in case that path is disabled)
#
# Idempotent: every step is guarded, so a re-run (or a boot where the master
# DID ship a DB) is a safe no-op. The systemd unit also gates on a sentinel.
# ============================================================================
set -euo pipefail

log() { echo "[okae-firstboot] $*"; }

# --- locate the install + owning user (master may be /home/pi/... or a dev box)
REPO_DIR="${OKAE_REPO_DIR:-}"
if [ -z "$REPO_DIR" ]; then
  for cand in /home/pi/open-edtech-ai-kit /home/pi/okae \
              /home/okae/open-edtech-ai-kit /opt/okae; do
    [ -d "$cand" ] && { REPO_DIR="$cand"; break; }
  done
fi
[ -n "$REPO_DIR" ] && [ -d "$REPO_DIR" ] || { log "ERROR: OKAE install dir not found"; exit 1; }
OWNER="$(stat -c '%U' "$REPO_DIR")"
VENV="$REPO_DIR/.venv/bin/python"
KEY=/etc/okae/db.key
ENVF=/etc/okae/tutor.env
DB="$REPO_DIR/data/tutor.db"
log "install=$REPO_DIR owner=$OWNER"

# --- 0. encrypted build (Box 3): create or open this device's encrypted volume FIRST ---------
# Only when the image was built encrypted, the default of `build_image.sh` (which leaves /etc/okae/encrypt.flag). On an
# image built with --no-encrypt the flag is absent and this whole block is skipped: nothing below changes.
# With the flag, the database, session secret, db.key, backup passphrase, uploads, logs and backups all land inside the
# encrypted volume, because the volume is mounted and bound over their usual paths before anything is written.
VAULT_FLAG=/etc/okae/encrypt.flag
if [ -e "$VAULT_FLAG" ]; then
  export OKAE_VAULT_REPO_DIR="$REPO_DIR" OKAE_VAULT_OWNER="$OWNER"
  if [ ! -e /etc/okae/vault.json ]; then
    # A FAT32 USB stick (not the boot card) carries the school key. Exactly one must be plugged in.
    mapfile -t STICKS < <(lsblk -rpno PATH,TYPE,FSTYPE | awk '$2=="part" && $3=="vfat" && $1 !~ /mmcblk/ {print $1}')
    if [ "${#STICKS[@]}" -eq 0 ] && [ -s /etc/okae/starter.key ]; then
      # Shipped starter image: no stick yet. This card makes ITS OWN volume (fresh master key, never in the image),
      # unlocked by the factory starter key until the activator replaces it (the app shows a red banner until then).
      log "encrypted build: creating this card's encrypted volume with the factory starter key"
      /usr/local/sbin/okae-vault provision-starter || { log "ERROR: encrypted volume was not created"; exit 1; }
    elif [ "${#STICKS[@]}" -ne 1 ]; then
      log "ERROR: encrypted build needs exactly one FAT32 USB stick plugged in (found ${#STICKS[@]}). Plug it in and reboot."
      exit 1
    else
      log "encrypted build: creating the encrypted volume on ${STICKS[0]}'s key"
      /usr/local/sbin/okae-vault provision --stick "${STICKS[0]}" || { log "ERROR: encrypted volume was not created"; exit 1; }
    fi
  elif ! mountpoint -q /srv/okae-vault; then
    /usr/local/sbin/okae-vault unlock-auto --wait 20 || { log "ERROR: encrypted volume is locked (plug in the school stick, or use the passphrase page)"; exit 1; }
  fi
  # shellcheck disable=SC1091
  [ -s /etc/okae/vault.env ] && . /etc/okae/vault.env
  [ -n "${OKAE_DB_PATH:-}" ] && DB="$OKAE_DB_PATH"
  log "encrypted volume ready; database at $DB"
fi

# --- 1. per-device DB encryption key ---------------------------------------
mkdir -p /etc/okae
if [ ! -s "$KEY" ]; then
  # Same on-disk format setup.sh uses:  x'<64 hex>'  (SQLCipher raw key)
  printf "x'%s'" "$(openssl rand -hex 32)" > "$KEY"
  chown "$OWNER":"$OWNER" "$KEY" 2>/dev/null || true
  chmod 600 "$KEY"
  log "generated unique per-device DB key"
else
  log "db.key already present — leaving it"
fi
if ! grep -q '^OKAE_DB_KEY_FILE=' "$ENVF" 2>/dev/null; then
  echo "OKAE_DB_KEY_FILE=$KEY" >> "$ENVF"
  log "pointed tutor.env at the key"
fi

# --- 1b. per-device backup passphrase and web-address allowlist ---------------
# The image ships with neither: build_image.sh and scrub_clone.sh remove the old school's backups AND the
# passphrase that opens them, and drop the allowlist so no dev address rides along. Without a new passphrase
# okae-backup.service (ConditionPathExists) silently never runs; without the allowlist the box would run
# with no origin pinning. (Kept in /etc/okae only: never on the boot partition's credentials card.)
BP=/etc/okae/backup.passphrase
if [ ! -s "$BP" ]; then
  openssl rand -base64 48 | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9' | cut -c1-20 > "$BP"
  chown "$OWNER":"$OWNER" "$BP" 2>/dev/null || true
  chmod 600 "$BP"
  log "generated a new per-device backup passphrase"
fi
if ! grep -q '^OKAE_ALLOWED_ORIGINS=' "$ENVF" 2>/dev/null; then
  echo "OKAE_ALLOWED_ORIGINS=http://192.168.4.1:3000,http://tutor.local:3000,http://tutor:3000,http://localhost:3000" >> "$ENVF"
  log "restored the classroom web-address allowlist"
fi

# --- 2. seed a fresh encrypted DB if the image shipped without one ----------
if [ ! -f "$DB" ]; then
  # Classroom by default: no demo students, signup left at the app's own setting. Demo only on request.
  SEED_DEMO="${OKAE_SEED_DEMO:-}"
  [ -n "$SEED_DEMO" ] || SEED_DEMO="$(grep '^OKAE_SEED_DEMO=' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- | tr -d '[:space:]' || true)"
  [ "$SEED_DEMO" = "1" ] || SEED_DEMO=0
  if [ "$SEED_DEMO" = "1" ]; then
    log "no tutor.db — seeding teacher + demo students (OKAE_SEED_DEMO=1, encrypted)"
  else
    log "no tutor.db — seeding the teacher account only (encrypted)"
  fi
  cd "$REPO_DIR"
  # --- PER-DEVICE teacher password (round-4 security audit P0) -------------
  # The repo-documented default ("okae-teacher") is published in the quick
  # start, so on a shared classroom Wi-Fi ANY student could sign in as the
  # teacher. `must_change_password` did not help: the change-password route
  # only needs the CURRENT password, so the student could rotate it first and
  # lock the real teacher out — with every child's transcripts and safety
  # disclosures behind that door. Each device now gets its own random
  # password, printed on the same credentials card as the Wi-Fi key.
  # A partner kit image may preset the edition's teacher password (printed on its
  # one-page sheet); the console still forces a change at first sign-in.
  TEACHER_PASS="$(grep '^OKAE_TEACHER_BOOTSTRAP_PASSWORD=' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- || true)"
  PRESET_TEACHER=1
  if [ -z "$TEACHER_PASS" ]; then
    PRESET_TEACHER=0
    TEACHER_PASS="$(openssl rand -base64 48 | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9')"
    TEACHER_PASS="${TEACHER_PASS:0:12}"
  fi
  sudo -u "$OWNER" env OKAE_DB_KEY_FILE="$KEY" PYTHONPATH="$REPO_DIR" ${OKAE_DB_PATH:+OKAE_DB_PATH="$OKAE_DB_PATH"} \
    OKAE_SEED_TEACHER_PASSWORD="$TEACHER_PASS" OKAE_SEED_DEMO="$SEED_DEMO" \
    "$VENV" -m scripts.seed_pilot
  if [ "$PRESET_TEACHER" = 0 ]; then
    printf 'OKAE_TEACHER_BOOTSTRAP_PASSWORD=%s\n' "$TEACHER_PASS" >> "$ENVF"
    log "seed complete (unique per-device teacher password generated)"
  else
    log "seed complete (teacher password preset by the kit image)"
  fi
else
  log "tutor.db already present — not re-seeding"
fi

# --- 3. SSH host keys (unique per device) ----------------------------------
if ! ls /etc/ssh/ssh_host_*_key >/dev/null 2>&1; then
  ssh-keygen -A >/dev/null 2>&1 || true
  log "regenerated SSH host keys"
fi

# --- dev box: keep the hostname and home network -----------------------------
# Marker written by setup.sh on OKAE_DEV_BOX=1, stripped by build_image.sh and
# enable_ship_mode.sh. Steps 1-3 still ran. Steps 4-5 rename the host and take
# wlan0 for the AP, which would cut SSH on a box meant to stay reachable.
if [ -f /etc/okae/dev-box ]; then
  log "dev box: keeping hostname and home network, no AP"
  log "done"
  exit 0
fi

# --- 4. per-device network identity ----------------------------------------
# Every clone must NOT share a Wi-Fi name, Wi-Fi password, machine-id, or
# hostname, or two devices in one place collide and one published password
# unlocks the whole fleet. Derive a stable suffix from the Pi's CPU serial and
# generate a UNIQUE AP SSID + a UNIQUE random WPA2 password. The operator reads
# them off the HDMI screen / teacher dashboard (both surface the file below).
if ! grep -q '^OKAE_AP_SSID=' "$ENVF" 2>/dev/null; then
  # stable per-device suffix (CPU serial → machine-id → random, in that order)
  SERIAL="$(tr -d '\0' < /sys/firmware/devicetree/base/serial-number 2>/dev/null || true)"
  [ -n "$SERIAL" ] || SERIAL="$(cat /etc/machine-id 2>/dev/null || true)"
  SUFFIX="$(printf '%s' "$SERIAL" | tr 'a-z' 'A-Z' | tr -cd 'A-Z0-9' | tail -c 4)"
  [ -n "$SUFFIX" ] || SUFFIX="$(openssl rand -hex 2 | tr 'a-z' 'A-Z')"
  AP_SSID="AI-Tutor-$SUFFIX"
  # 10-char password from an UNAMBIGUOUS alphabet (no 0/O/1/l/I) so it's
  # typable on a phone. Generate from a FINITE source (openssl) and take the
  # first 10 chars with bash slicing — NOT `... </dev/urandom | head -c 10`,
  # which SIGPIPEs `tr` and fails the whole script under `set -o pipefail`.
  AP_PASS="$(openssl rand -base64 48 | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9')"
  AP_PASS="${AP_PASS:0:10}"
  printf 'OKAE_AP_SSID=%s\nOKAE_AP_PASS=%s\n' "$AP_SSID" "$AP_PASS" >> "$ENVF"
  # human-readable card the HDMI kiosk + teacher dashboard display
  TEACHER_PASS_CARD="$(grep '^OKAE_TEACHER_BOOTSTRAP_PASSWORD=' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- || true)"
  cat > /etc/okae/wifi-credentials.txt <<WIFI
This device's own Wi-Fi (for phones, tablets, laptops):
  Network name:  $AP_SSID
  Password:      $AP_PASS
Then open a browser to:  http://192.168.4.1:3000

Teacher sign-in (this device only — change it after first sign-in):
  Name:      teacher
  Password:  ${TEACHER_PASS_CARD:-<see /etc/okae/tutor.env>}
WIFI
  # Round-4 security audit P3 — 600, not 644: this file now carries both the
  # Wi-Fi PSK and the teacher bootstrap password, matching db.key's posture.
  chown "$OWNER":"$OWNER" /etc/okae/wifi-credentials.txt 2>/dev/null || true
  chmod 600 /etc/okae/wifi-credentials.txt

  # AUDIT P0 — the credentials had to be READABLE BY A HUMAN.
  # Both the AP passphrase and the teacher password were generated per device
  # and written ONLY here, at 0600, and nothing in app/, deploy/ or scripts/
  # ever read this file. Net effect on a freshly flashed clone: nobody could
  # join the Wi-Fi (so no phone or laptop could reach the tutor at all) and
  # nobody could sign in as the teacher. The device was unusable out of the
  # box, and the HDMI kiosk shows only the app.
  #
  # /boot/firmware is the FAT partition — it mounts on any Windows/Mac/Linux
  # machine when the card is inserted, which is exactly how an operator who
  # cannot reach the device recovers the credentials.
  for _bootdir in /boot/firmware /boot; do
    if [ -d "$_bootdir" ]; then
      cp /etc/okae/wifi-credentials.txt "$_bootdir/OKAE-CREDENTIALS.txt" 2>/dev/null || true
      chmod 644 "$_bootdir/OKAE-CREDENTIALS.txt" 2>/dev/null || true
      log "credentials card also written to $_bootdir/OKAE-CREDENTIALS.txt"
      break
    fi
  done
  NEWHOST="okae-$SUFFIX"
  hostnamectl set-hostname "$NEWHOST" 2>/dev/null || true
  # Keep /etc/hosts in sync or every `sudo` warns "unable to resolve host".
  if grep -q '^127\.0\.1\.1' /etc/hosts 2>/dev/null; then
    sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$NEWHOST/" /etc/hosts
  else
    printf '127.0.1.1\t%s\n' "$NEWHOST" >> /etc/hosts
  fi
  log "generated per-device Wi-Fi identity: $AP_SSID (hostname $NEWHOST)"
fi

# --- 5. render the AP itself from the identity above ------------------------
# build_image.sh strips every NetworkManager connection and hostapd.conf from
# the master (they carry the dev network / a shared identity), so a clone
# boots with NO Wi-Fi config at all — the SSID/password generated in step 4
# were only ever written to env + credentials card, and nothing broadcast
# them (fleet audit P0: every clone's primary access path was dead).
# Render a NetworkManager AP profile here, the same mechanism
# enable_ship_mode.sh uses (validated on this hardware: NM 'shared' mode
# runs its own DHCP on 192.168.4.1, no hostapd needed).
# AUDIT P0 — setup.sh writes an NM drop-in marking wlan0 UNMANAGED (for the
# old hostapd stack), and build_image.sh strips the hostapd config but NOT
# that drop-in. So on a clone NetworkManager refuses to manage wlan0 and the
# okae-ap profile added below can never activate: the device broadcasts
# nothing at all. Remove the stale drop-in before provisioning the AP.
if [ -f /etc/NetworkManager/conf.d/99-edtech-tutor.conf ]; then
  rm -f /etc/NetworkManager/conf.d/99-edtech-tutor.conf
  systemctl reload NetworkManager 2>/dev/null || systemctl restart NetworkManager 2>/dev/null || true
  log "removed stale NM unmanaged-wlan0 drop-in (was blocking the AP)"
fi

AP_SSID_LIVE="$(grep '^OKAE_AP_SSID=' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- || true)"
AP_PASS_LIVE="$(grep '^OKAE_AP_PASS=' "$ENVF" 2>/dev/null | head -1 | cut -d= -f2- || true)"
if [ -n "$AP_SSID_LIVE" ] && [ -n "$AP_PASS_LIVE" ] && command -v nmcli >/dev/null 2>&1; then
  if ! nmcli -t -f NAME connection show 2>/dev/null | grep -qx "okae-ap"; then
    # Round-4 security audit P0 — ap-isolation stops one student's device from
    # reaching another's on the shared PSK. build_image.sh strips the hostapd
    # config that used to carry `ap_isolate=1`, so this profile is now the ONLY
    # place the control exists; SECURITY_BEFORE_PILOT.md claims it is on.
    if nmcli connection add type wifi ifname wlan0 con-name okae-ap autoconnect yes \
         ssid "$AP_SSID_LIVE" \
         802-11-wireless.mode ap 802-11-wireless.band bg \
         802-11-wireless.ap-isolation 1 \
         802-11-wireless-security.key-mgmt wpa-psk \
         802-11-wireless-security.pmf 1 \
         802-11-wireless-security.psk "$AP_PASS_LIVE" \
         ipv4.method shared ipv4.addresses 192.168.4.1/24 \
         ipv6.method disabled >/dev/null 2>&1; then
      # Defining the profile is not the same as activating it — nothing
      # called `con up`, so even a correctly-defined AP stayed dark until a
      # reboot happened to autoconnect it.
      nmcli connection up okae-ap >/dev/null 2>&1 || true
      log "provisioned AND activated AP profile okae-ap ($AP_SSID_LIVE @ 192.168.4.1)"
    else
      log "WARN: nmcli AP provisioning failed — enable manually via enable_ship_mode.sh"
    fi
  else
    log "AP profile okae-ap already present — leaving it"
  fi
fi

log "done"
