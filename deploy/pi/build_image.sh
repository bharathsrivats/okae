#!/usr/bin/env bash
# OKAE — SD card image builder
#
# Run this on a fully-set-up Pi (after `setup.sh` completed and you've
# ingested the curriculum you want to ship). Produces a compressed .img.xz
# that any deployer can flash with Raspberry Pi Imager onto a fresh card.
#
# Output location: /home/pi/okae-images/okae-<flavor>-<date>.img.xz
#
# Usage:
#   sudo bash deploy/pi/build_image.sh [--no-encrypt] [flavor]
#   bash deploy/pi/build_image.sh --help | --plan [args]
#
# Shipping images are encrypted by default (LUKS2 student-data volume, docs/KEY_MANAGEMENT.md):
# the first boot of every card creates the volume and needs one FAT32 USB stick plugged in.
# --no-encrypt builds an UNENCRYPTED image for development and testing only; its flavor is
# marked "-UNENCRYPTED-dev" so it cannot be mistaken for a shipping image.
#
# Flavor controls the README + SHA256 manifest, NOT the contents (the
# contents are whatever's currently on the card). Examples:
#   sudo bash deploy/pi/build_image.sh pi-lite-india
#   sudo bash deploy/pi/build_image.sh pi-full-kenya
#   sudo bash deploy/pi/build_image.sh                (defaults to "pi-lite")

set -euo pipefail

usage() {
  cat <<'USAGE'
OKAE SD card image builder

  sudo bash deploy/pi/build_image.sh [--no-encrypt] [flavor]

Images are encrypted by default: student data lives in a LUKS2 volume that each
card creates on its first boot (one FAT32 USB stick must be plugged in then).
See docs/KEY_MANAGEMENT.md.

  --no-encrypt   build an UNENCRYPTED image, for development and testing only
                 (never ship it; the flavor is marked -UNENCRYPTED-dev)
  --encrypt      accepted for older instructions; same as the default
  --starter-key-file PATH
                 install a factory starter key (the file's first line) so each card
                 provisions its own volume at first boot with no USB stick and unlocks
                 unattended until the activator replaces it. The value is never printed.
                 Keep PATH outside the repository. Refused with --no-encrypt.
  --plan         print what would be built and exit (no root, no disk access)
  -h, --help     show this help
USAGE
}

# Encrypted by default. Arguments are parsed before the root check so --help and --plan work for anyone.
ENCRYPT=1; SAW_ENCRYPT=0; SAW_NO_ENCRYPT=0; PLAN=0; ARGS=(); STARTER_KEY_FILE=""; WANT_STARTER=0
while [ "$#" -gt 0 ]; do
  a="$1"; shift
  case "$a" in
    --starter-key-file) [ "$#" -gt 0 ] || { echo "ERROR: --starter-key-file needs a path" >&2; exit 2; }
                        STARTER_KEY_FILE="$1"; WANT_STARTER=1; shift ;;
    --encrypt) SAW_ENCRYPT=1 ;;
    --no-encrypt) SAW_NO_ENCRYPT=1; ENCRYPT=0 ;;
    --plan) PLAN=1 ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "ERROR: unknown option: $a (see --help)" >&2; exit 2 ;;
    *) ARGS+=("$a") ;;
  esac
done
if [ "$SAW_ENCRYPT" = "1" ] && [ "$SAW_NO_ENCRYPT" = "1" ]; then
  echo "ERROR: --encrypt and --no-encrypt together; choose one" >&2; exit 2
fi
if [ "$WANT_STARTER" = "1" ] && [ "$ENCRYPT" = "0" ]; then
  echo "ERROR: --starter-key-file needs an encrypted image; drop --no-encrypt" >&2; exit 2
fi
[ "${#ARGS[@]}" -le 1 ] || { echo "ERROR: at most one flavor name (got: ${ARGS[*]})" >&2; exit 2; }
set -- ${ARGS[@]+"${ARGS[@]}"}
FLAVOR="${1:-pi-lite}"
if [ "$ENCRYPT" = "1" ]; then FLAVOR="${FLAVOR}-box3"; else FLAVOR="${FLAVOR}-UNENCRYPTED-dev"; fi
if [ "$PLAN" = "1" ]; then
  echo "encrypt=${ENCRYPT}"
  echo "flavor=${FLAVOR}"
  echo "starter=${WANT_STARTER}"
  exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
  echo "This script must run as root (sudo bash $0)"
  exit 1
fi

# v4.3 fleet-imaging — derive the owning user like setup.sh does. Pi OS Bookworm
# no longer auto-creates a "pi" user (the Imager wizard makes the operator pick
# a name), so hardcoding "pi" made this script abort on the modern default via
# `chown pi:pi` under set -euo pipefail. Detect the real user + home instead.
OKAE_USER="${OKAE_USER:-${SUDO_USER:-$(getent passwd 1000 | cut -d: -f1)}}"
OKAE_HOME="$(getent passwd "$OKAE_USER" | cut -d: -f6)"
OKAE_GROUP="$(id -gn "$OKAE_USER" 2>/dev/null || echo "$OKAE_USER")"
[ -n "$OKAE_USER" ] && [ -n "$OKAE_HOME" ] || { echo "ERROR: cannot determine the OKAE user/home (set OKAE_USER=...)"; exit 1; }

STAMP="$(date +%Y%m%d)"
OUT_DIR="${OKAE_HOME}/okae-images"
IMG_NAME="okae-${FLAVOR}-${STAMP}"
RAW_IMG="${OUT_DIR}/${IMG_NAME}.img"
XZ_IMG="${RAW_IMG}.xz"

mkdir -p "${OUT_DIR}"
chown "$OKAE_USER":"$OKAE_GROUP" "${OUT_DIR}"

echo "════════════════════════════════════════════════════════════════"
echo "  OKAE SD card image builder"
echo "════════════════════════════════════════════════════════════════"
echo "  Flavor:        ${FLAVOR}"
if [ "$ENCRYPT" = "1" ]; then
  echo "  Encryption:    ON (default; LUKS2 student data, USB stick needed at first boot)"
else
  echo "  Encryption:    OFF (--no-encrypt): development/test image, NOT for shipping"
fi
echo "  Output:        ${XZ_IMG}"
echo "  Source device: /dev/mmcblk0"
echo "════════════════════════════════════════════════════════════════"
echo ""

# ---------- pre-flight checks ----------
echo "[1/6] Pre-flight checks..."

# Verify we're actually on a Pi reading its boot disk
if [ ! -b /dev/mmcblk0 ]; then
  echo "  ERROR: /dev/mmcblk0 not present. Are you running on a Pi 5?"
  exit 1
fi

# Confirm OKAE is installed
if [ ! -d "${OKAE_HOME}/okae" ] && [ ! -d "${OKAE_HOME}/open-edtech-ai-kit" ] && [ ! -d /home/pi/okae ] && [ ! -d /home/pi/open-edtech-ai-kit ]; then
  echo "  WARNING: didn't find ~/okae or ~/open-edtech-ai-kit."
  echo "  This image will not be useful unless OKAE is already installed."
  read -p "  Continue anyway? (y/N) " yn
  [ "$yn" = "y" ] || exit 1
fi

# Encrypted (default): install the encrypted-volume support on this golden master (refuses if this device already
# has a volume). It leaves /etc/okae/encrypt.flag, which makes okae-firstboot create the volume on each card.
if [ "$ENCRYPT" = "1" ]; then
  echo "  Box 3 (encrypted build): installing vault support..."
  OKAE_ENCRYPT=1 bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/vault/install_vault.sh" || { echo "  ERROR: vault install failed"; exit 1; }
  if [ "$WANT_STARTER" = "1" ]; then
    # factory starter key: first line of the file, installed root-only; its value is never echoed or logged
    [ -f "$STARTER_KEY_FILE" ] && [ -s "$STARTER_KEY_FILE" ] || { echo "  ERROR: starter key file missing or empty"; exit 1; }
    tmp_starter="$(mktemp)"; chmod 0600 "$tmp_starter"
    head -n 1 "$STARTER_KEY_FILE" > "$tmp_starter"
    install -m 0600 -o root -g root "$tmp_starter" /etc/okae/starter.key; rm -f "$tmp_starter"
    echo "  factory starter key installed (/etc/okae/starter.key, root only)"
  else
    rm -f /etc/okae/starter.key
  fi
fi

# Confirm Ollama models are pulled
if ! command -v ollama &>/dev/null; then
  echo "  WARNING: ollama not found in PATH."
fi

# ---------- shrink filesystem so image is portable ----------
echo "[2/6] Shrinking root partition (so image fits any SD ≥ used size)..."
# This is the standard Pi image-shrink dance. We want the image to be
# the size of USED space, not full SD card capacity.
# Skip if pishrink is not installed; the raw dd will still work but
# images will be SD-card-sized (~32 GB or whatever).
HAVE_PISHRINK=0
if command -v pishrink.sh &>/dev/null; then
  HAVE_PISHRINK=1
fi
if [ $HAVE_PISHRINK -eq 0 ]; then
  echo "  pishrink not found — image will be full-SD-card-size."
  echo "  Install it with:"
  echo "    wget https://raw.githubusercontent.com/Drewsif/PiShrink/master/pishrink.sh"
  echo "    chmod +x pishrink.sh && sudo mv pishrink.sh /usr/local/bin/"
  echo "  Continuing without shrink..."
fi

# ---------- sync & flush ----------
# NOTE: this builder sanitizes the LIVE card in place — it removes this master's
# tutor.db, db.key, per-device Wi-Fi identity and secrets before `dd`. They are
# regenerated on the master's OWN next boot (okae-firstboot), and the curriculum
# index is kept + compacted (not deleted), so the master stays re-buildable —
# but run this from a master you can re-provision, not a precious one, and don't
# interrupt it mid-run. (A future revision should snapshot the card and sanitize
# the copy via loopback so the master is never touched.)
echo "[3/6] Flushing filesystems and stopping non-essential services..."
echo "  NOTE: this modifies the live card in place (secrets regenerate on next boot)."
systemctl stop edtech-tutor || true
systemctl stop ollama || true
sync
sleep 2

# ---------- v4.2.5 audit Deploy#9 BLOCKER — wipe student data + secrets ----------
# Pre-fix: `dd if=/dev/mmcblk0` cloned the entire root FS including
# /home/pi/okae/data/tutor.db (real student records, real safety_log
# entries, real teacher password hashes) and data/session.secret
# (signing key for the source Pi's cookies). Anyone who flashed the
# resulting okae-pi-lite-india-<date>.img.xz got a turnkey privacy
# incident: full PII for the source school + the ability to forge any
# session cookie on the source deployment. Now wipe before imaging.
# v4.2.5 round-14 audit N3 HIGH — auto-detect repo dir + HARD ERROR if
# tutor.db is missing instead of silently skipping the wipe. Pre-fix
# REPO_DIR defaulted to /home/pi/okae but the README clones to
# /home/pi/open-edtech-ai-kit, so a deployer who followed the README
# and ran build_image.sh without exporting REPO_DIR got a clean SKIP
# of the PII wipe — and the resulting .img.xz silently shipped every
# student's data. Now: detect both, fail loudly if neither exists.
if [ -z "${REPO_DIR:-}" ]; then
  if [ -d "${OKAE_HOME}/open-edtech-ai-kit" ]; then
    REPO_DIR="${OKAE_HOME}/open-edtech-ai-kit"
  elif [ -d "${OKAE_HOME}/okae" ]; then
    REPO_DIR="${OKAE_HOME}/okae"
  elif [ -d /home/pi/open-edtech-ai-kit ]; then
    REPO_DIR=/home/pi/open-edtech-ai-kit
  elif [ -d /home/pi/okae ]; then
    REPO_DIR=/home/pi/okae
  else
    echo "  ERROR: Cannot find OKAE install directory (looked in"
    echo "         /home/pi/open-edtech-ai-kit and /home/pi/okae)."
    echo "         Set REPO_DIR=/path/to/okae explicitly and re-run."
    exit 1
  fi
fi
# v4.3 fleet-imaging — the golden master is cloned to hundreds of devices, so
# the image must contain NOTHING device-unique: no student data, no per-device
# encryption key, no per-device secret. Rather than scrub an encrypted DB in
# place (stock sqlite3 cannot even open a SQLCipher file — the old wipe here
# silently aborted on an encrypted master), we ship the image with NO database
# and NO key at all. okae-firstboot.service regenerates a UNIQUE key and a
# fresh seed state (the teacher only; demo students only with OKAE_SEED_DEMO=1) on the
# first boot of each clone. No DB in the image == no student PII can leak, and
# no two devices ever share an encryption key.
if [ ! -d "${REPO_DIR}/data" ]; then
  echo "  ERROR: ${REPO_DIR}/data not found — is REPO_DIR correct?"
  exit 1
fi
# One list for what an image must not carry (the weekly backups and their passphrase, the credentials card,
# AP secrets, telemetry, logs, uploads...), shared with scrub_clone.sh.
. "$(dirname "${BASH_SOURCE[0]}")/scrub_lib.sh"
echo "[3.1/6] Removing tutor.db + per-device key + backups + secrets (first boot regenerates)..."
rm -f "${REPO_DIR}/data/tutor.db" "${REPO_DIR}/data/tutor.db-wal" "${REPO_DIR}/data/tutor.db-shm"
rm -f "${REPO_DIR}/data/"tutor.db.*bak* "${REPO_DIR}/data/"tutor.db.plaintext* 2>/dev/null || true
rm -f /etc/okae/db.key                    # unique per device; regenerated on first boot
rm -f /etc/okae/.firstboot-done           # so the clone's first boot re-provisions
rm -f /etc/okae/dev-box                   # a clone always boots with its own AP
echo "[3.2/6] Removing per-Pi secrets (session.secret, library cache)..."
rm -f "${REPO_DIR}/data/session.secret"   # app rotates a fresh one on boot
rm -f "${REPO_DIR}/data/library_cache.json"
rm -rf "${REPO_DIR}/logs/"*

# v4.2.5 round-18 audit R18#7 HIGH — wipe teacher-uploaded PDFs and the
# ChromaDB embedding store BEFORE imaging. Pre-fix the SQL DELETE
# block above scrubbed every PII-bearing row in tutor.db, but
# `curriculum/uploads/` (where `api_library_upload` writes via
# `os.replace(tmp, dest)`) and `data/chroma/` (which embeds chunks of
# those uploads) were left intact. A teacher who uploaded a graded
# worksheet with a real student name embedded in the PDF text would
# ship those bytes — and the Chroma metadata that names them — in
# the redistributable .img.xz. Free-space zero-fill (later in the
# script) doesn't help: these files are still referenced.
#
# Operator decision: if `curriculum/uploads/` contains files at image-
# build time, the operator has explicitly chosen to ship them; refuse
# to silently drop their work without confirmation. `OKAE_ALLOW_UPLOAD_WIPE=1`
# is the documented bypass.
echo "[3.2.1/6] Checking teacher-uploaded PDFs for redistribution risk..."
UPLOAD_DIR="${REPO_DIR}/curriculum/uploads"
if [ -d "$UPLOAD_DIR" ] && [ -n "$(ls -A "$UPLOAD_DIR" 2>/dev/null)" ]; then
  # v4.2.5 round-19 audit R19#7 MED — env-var bypass alone is too easy
  # to set permanently in `~/.bashrc` and forget. A deployer who
  # exports it once then re-runs build_image months later would lose
  # all teacher uploads silently with no recovery. We now require
  # BOTH the env var AND an interactive WIPE confirmation typed at
  # the prompt — neither alone is sufficient.
  echo "  WARNING: ${UPLOAD_DIR} contains teacher-uploaded PDFs."
  echo "           Shipping them in the redistributable image would"
  echo "           distribute worksheets that often embed real student"
  echo "           names. Options:"
  echo "             - quit, move PDFs elsewhere, re-run (recommended), OR"
  echo "             - permanently delete them from this Pi by typing"
  echo "               the word WIPE at the prompt below AND having"
  echo "               OKAE_ALLOW_UPLOAD_WIPE=1 set."
  if [ "${OKAE_ALLOW_UPLOAD_WIPE:-0}" != "1" ]; then
    echo "  Refusing — set OKAE_ALLOW_UPLOAD_WIPE=1 first."
    exit 1
  fi
  printf "  Type WIPE to confirm permanent deletion of %s/*: " "$UPLOAD_DIR"
  read -r _CONFIRM
  if [ "$_CONFIRM" != "WIPE" ]; then
    echo "  Confirmation not given — aborting (your uploads are safe)."
    exit 1
  fi
  echo "  Confirmed — wiping ${UPLOAD_DIR}/*"
  rm -rf "$UPLOAD_DIR"/*
fi

# Wipe the ChromaDB embedding store as well — it references the PDFs
# via the `source` metadata field and contains chunked excerpts of
# v4.3 fleet-imaging P0 FIX — do NOT delete data/chroma. It is the shipped
# CURRICULUM INDEX (NCERT/OpenStax/CK-12/Wikipedia embeddings) — the core
# payload the whole product retrieves from, and the thing README + setup.sh
# promise is "already embedded, no ingest step required." Deleting it made
# every flashed clone boot with an EMPTY RAG store: the app doesn't crash
# (rag.py get_or_create_collection just makes an empty one), so the device
# looks operational while every answer is silently ungrounded — unrepairable
# on-site (no internet, no source PDFs). Built from the clean published pack
# it carries no student PII, so it is safe to ship.
#
# What we DO here instead: (1) drop only teacher-uploaded PDFs (handled by the
# curriculum/uploads prompt above) and (2) COMPACT the store — VACUUM the
# sqlite freelist into a fresh file so the image doesn't clone dead pages to
# every card (on a device where the curriculum was re-versioned in place this
# reclaims ~20 GB). VACUUM INTO needs only the compacted size free, unlike an
# in-place VACUUM which doubles the file on disk.
CHROMA_DB="${REPO_DIR}/data/chroma/chroma.sqlite3"
if [ -f "$CHROMA_DB" ]; then
  echo "[3.2.2/6] Compacting data/chroma (keep curriculum, drop freelist bloat)..."
  if sqlite3 "$CHROMA_DB" "VACUUM INTO '${CHROMA_DB}.compact'" 2>/dev/null \
     && [ -s "${CHROMA_DB}.compact" ]; then
    mv -f "${CHROMA_DB}.compact" "$CHROMA_DB"
    rm -f "${CHROMA_DB}-wal" "${CHROMA_DB}-shm"
    echo "  → compacted; curriculum index retained in the image"
  else
    rm -f "${CHROMA_DB}.compact"
    echo "  → VACUUM skipped (low disk / locked); shipping store as-is (curriculum retained)"
  fi
else
  echo "  WARNING: ${CHROMA_DB} missing — image would ship with NO curriculum."
  echo "           A clone flashed from this image will have a dead RAG store."
  echo "           Restore the published curriculum pack before building (see"
  echo "           deploy/pi/README.md § The Published Curriculum Pack)."
fi
# library_cache.json was already removed above; stale-mtime detection
# in services/library.py will rebuild it on first boot.
# Strip SSH host keys so each flashed Pi regenerates its own on first
# boot. Without this, every kit shares the same host key → MITM-trivial.
echo "[3.3/6] Removing SSH host keys (each flashed Pi regenerates on first boot)..."
rm -f /etc/ssh/ssh_host_*_key /etc/ssh/ssh_host_*_key.pub

# v4.3 fleet-imaging — strip ALL per-device network identity so okae-firstboot
# regenerates it uniquely on each clone. Without this the whole fleet shares a
# Wi-Fi name + password (the master's, published in the image), a machine-id,
# and a hostname → collisions and one-password-unlocks-all.
echo "[3.3.1/6] Removing per-device network identity (Wi-Fi creds, machine-id, hostname)..."
# saved Wi-Fi connections (client networks AND any okae-ap AP profile) — these
# hold setup-time PSKs in plaintext under system-connections/
rm -f /etc/NetworkManager/system-connections/*.nmconnection 2>/dev/null || true
# hostapd live passphrase, if the hostapd path was used
rm -f /etc/hostapd/hostapd.conf 2>/dev/null || true
# the per-device AP SSID/PASS + credentials card + allow-list (first boot + the
# ship-mode flip rewrite these) — leave the rest of tutor.env intact
if [ -f /etc/okae/tutor.env ]; then
  okae_scrub_env /etc/okae/tutor.env   # drops the AP secrets, bootstrap password and token; RESTORES the classroom origins
fi
rm -f /etc/okae/wifi-credentials.txt
# Everything else the shared list names (backups + their passphrase, credentials card on the boot partition,
# telemetry, session secret, old env copies...). Teacher uploads were handled by the confirmation above.
okae_scrub_apply "" "${REPO_DIR}" 0 1
# machine-id: empty it so systemd generates a fresh unique one on first boot
: > /etc/machine-id 2>/dev/null || true
rm -f /var/lib/dbus/machine-id 2>/dev/null || true
# generic hostname; okae-firstboot sets okae-<serial> per device
hostnamectl set-hostname okae 2>/dev/null || echo okae > /etc/hostname
# Truncate bash + journal history so the deployer's terminal commands
# (which may have included a teacher password before L4 stdin fix landed)
# don't ride along on the image.
truncate -s 0 "${OKAE_HOME}/.bash_history" /root/.bash_history 2>/dev/null || true
okae_scrub_history ""
okae_scrub_journal ""
sync

# v4.2.5 round-8 audit R8#10 MED — zero free space on the rootfs
# BEFORE `dd`. SQLite's VACUUM rewrites the .db file but does NOT zero
# the SD-card blocks where the prior PII (student names, before/after
# audit blobs, IPs) lived. Without this step, `dd` then `xz`-compresses
# those still-recoverable bytes into the redistributable image and any
# downstream school's image-restore could carve out the old data with
# `photorec` or grep. Two passes:
#  (a) `fstrim -v /` — instant on filesystems with discard support
#      (ext4 + SD/eMMC), the kernel asks the controller to drop
#      unused blocks. Fast: 1-2 seconds.
#  (b) zero-fill the remaining free bytes on disk and unlink. This is
#      the catch-all for non-trim filesystems (FAT32 boot partition,
#      legacy SD without TRIM). The xz compressor then collapses the
#      zero-blocks back into a tiny run, so image size barely grows.
echo "[3.4/6] Zeroing free space (so dd doesn't carry recoverable PII)..."
fstrim -v / 2>/dev/null || true
fstrim -v /boot 2>/dev/null || true
ZERO_FILL="${REPO_DIR}/.okae_zero_fill_$$"
# Fill until "no space left on device". `dd` returns exit 1 in that
# case; that's the success path here, so silence it.
dd if=/dev/zero of="${ZERO_FILL}" bs=4M status=progress 2>/dev/null || true
sync
rm -f "${ZERO_FILL}"
sync

# ---------- dd the boot device ----------
echo "[4/6] Reading boot device → ${RAW_IMG} (this takes 5-30 minutes)..."
SD_SIZE=$(blockdev --getsize64 /dev/mmcblk0)
echo "  SD card size: $((SD_SIZE / 1024 / 1024 / 1024)) GB"

dd if=/dev/mmcblk0 of="${RAW_IMG}" bs=4M status=progress conv=fsync

# ---------- shrink ----------
if [ $HAVE_PISHRINK -eq 1 ]; then
  echo "[5/6] Shrinking image..."
  pishrink.sh -s "${RAW_IMG}" || echo "  pishrink reported issues; image still usable."
else
  echo "[5/6] (skipping shrink — pishrink not installed)"
fi

# ---------- compress ----------
echo "[6/6] Compressing with xz (this takes 20-60 minutes)..."
# -9 for max compression. -T 4 uses 4 threads (Pi 5 has 4 cores).
xz -9 -T 4 -v "${RAW_IMG}"

# ---------- write manifest ----------
SHA256=$(sha256sum "${XZ_IMG}" | awk '{print $1}')
SIZE_BYTES=$(stat -c%s "${XZ_IMG}")
SIZE_GB=$(awk "BEGIN {printf \"%.1f\", ${SIZE_BYTES} / 1024 / 1024 / 1024}")

if [ "$ENCRYPT" = "1" ]; then
  AFTER_FLASH='  Plug ONE empty FAT32 USB stick into the Pi, then boot it. The first boot
  creates the encrypted student-data volume and writes the school key to the
  stick, and shows the recovery key once (see docs/KEY_MANAGEMENT.md).
  The Pi then comes up as Wi-Fi AP "AI-Tutor": connect any device to it and
  visit http://tutor.local:3000. Keep the stick plugged in for daily use.'
else
  AFTER_FLASH='  UNENCRYPTED development/test image: do not ship to a school.
  Boot the Pi. It comes up as Wi-Fi AP "AI-Tutor". Connect any device
  to that AP and visit http://tutor.local:3000 to use the tutor.'
fi
cat > "${OUT_DIR}/${IMG_NAME}.manifest.txt" <<EOF
OKAE SD card image
====================
Flavor:        ${FLAVOR}
Build:         $([ "$ENCRYPT" = "1" ] && echo "encrypted (LUKS2 student data; needs a FAT32 USB stick at first boot)" || echo "UNENCRYPTED development/test image (--no-encrypt); do not ship")
Built:         $(date -u +"%Y-%m-%d %H:%M UTC") on $(hostname)
Source device: /dev/mmcblk0  ($((SD_SIZE / 1024 / 1024 / 1024)) GB)
Image file:    $(basename ${XZ_IMG})
Compressed size: ${SIZE_GB} GB
SHA-256:       ${SHA256}

Models bundled (pulled by setup.sh):
$(ollama list 2>/dev/null | tail -n +2 | awk '{print "  - " $1}' || echo "  (ollama not queryable)")

OKAE version (git):
$(cd "${REPO_DIR}" 2>/dev/null && git rev-parse --short HEAD 2>/dev/null || echo "  (git rev not available)")

To flash this image:
  Use Raspberry Pi Imager → "Use custom" → select the .img.xz file →
  flash to a fresh microSD card (32 GB+ recommended).

After flashing:
${AFTER_FLASH}

License: Apache 2.0 / MIT (deployer's choice)
Repo:    github.com/bharathsrivats/open-edtech-ai-kit
EOF

chown -R "$OKAE_USER":"$OKAE_GROUP" "${OUT_DIR}"

echo ""
echo "════════════════════════════════════════════════════════════════"
echo "  ✓ DONE"
echo "════════════════════════════════════════════════════════════════"
echo "  Image:    ${XZ_IMG}"
echo "  Size:     ${SIZE_GB} GB"
echo "  SHA-256:  ${SHA256}"
echo "  Manifest: ${OUT_DIR}/${IMG_NAME}.manifest.txt"
echo ""
echo "  Distribute by:"
echo "    1. Upload .img.xz + .manifest.txt to a release / S3 / etc."
echo "    2. Tell deployers: download both, verify SHA-256, flash with"
echo "       Raspberry Pi Imager (use 'custom image' option)."
echo ""
echo "  Restart services with:"
echo "    sudo systemctl start ollama edtech-tutor"
echo ""
