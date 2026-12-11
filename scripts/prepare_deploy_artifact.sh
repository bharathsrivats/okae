#!/usr/bin/env bash
# OKAE — local-build deploy artifact preparer (Mac / Linux).
#
# Produces a clean tarball that can be:
#   A) flashed to a Pi 5 directly (faster than github clone+setup), OR
#   B) pushed to GitHub release as the canonical v1.0 artifact.
#
# Both targets get the SAME artifact — same code, same curriculum,
# same voices, blank slate (no users / no chats / no exam attempts).
#
# Usage:
#   bash scripts/prepare_deploy_artifact.sh [--output PATH]
#
# Output:  okae-deploy-clean-<git-sha>.tar.zst  (zstd / xz / gz based on tooling)
# Inside: the repo + data/chroma + data/voices but a BLANK data/tutor.db.
#
# STREAMING MODE (for tight-disk dev machines):
#   bash scripts/prepare_deploy_artifact.sh --stream-to user@<pi-ip>:/home/user/okae-deploy.tar.zst
# Pipes the tarball straight over ssh — no intermediate file on the dev
# machine. Useful when chroma is too big to fit twice on local disk.
#
# To flash to Pi:
#   1. Pi has Raspberry Pi OS Lite (64-bit, Bookworm) freshly imaged
#   2. scp okae-deploy-clean-XXX.tar.gz pi@<pi-ip>:/home/pi/
#   3. ssh pi@<pi-ip>
#   4. cd /home/pi && tar xzf okae-deploy-clean-XXX.tar.gz
#   5. sudo -E bash open-edtech-ai-kit/deploy/pi/setup.sh
#   6. cd open-edtech-ai-kit
#   7. printf 'YOUR_STRONG_ADMIN_PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Teacher"
#   8. Done. The Pi is ready for the classroom.
#
# To publish to GitHub:
#   gh release create v1.0 okae-deploy-clean-XXX.tar.gz --notes-file RELEASE_NOTES.md

set -euo pipefail

# --- arg parsing ---
STREAM_TO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --stream-to) STREAM_TO="$2"; shift 2 ;;
    --output)    OUT_OVERRIDE="$2"; shift 2 ;;
    -h|--help) head -30 "$0" | grep -E '^#' | sed 's/^# //'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${REPO_DIR}/dist"
mkdir -p "$OUT_DIR"

GIT_SHA="$(cd "$REPO_DIR" && git rev-parse --short HEAD 2>/dev/null || echo 'nogit')"
STAGE="$(mktemp -d -t okae-deploy-XXXXXX)"
trap 'rm -rf "$STAGE"' EXIT

echo "════════════════════════════════════════════════════════════════"
echo "  OKAE — Build clean deploy artifact"
echo "════════════════════════════════════════════════════════════════"
echo "  Repo:        $REPO_DIR"
echo "  Stage:       $STAGE"
echo "  Output dir:  $OUT_DIR"
echo "  Git SHA:     $GIT_SHA"
echo ""

# ---- 1. Sync code via git archive (only tracked files; no .git, no
#         working-tree cruft, no IDE state, no .venv, no __pycache__) ----
# v4.2.5 user-feedback fix — fall back to rsync-of-working-tree when
# `git archive HEAD` is unavailable (no commits, no `.git/`, or
# `HEAD` is unborn). Pre-fix the script just failed with `fatal: not
# a valid object name: HEAD` and produced no artifact, leaving the
# deployer stuck. The rsync fallback excludes the same noise that
# .gitignore covers (.venv, __pycache__, dist, data/tutor.db,
# data/session.secret, logs, data/zim, data/chroma, data/voices —
# the last three are copied explicitly in later steps).
if (cd "$REPO_DIR" && git rev-parse --verify HEAD >/dev/null 2>&1); then
  echo "[1/6] Staging tracked source via 'git archive HEAD'..."
  (cd "$REPO_DIR" && git archive --format=tar HEAD) | (cd "$STAGE" && tar xf -)
else
  echo "[1/6] No git HEAD found — staging working tree via rsync..."
  # v4.2.5 user-feedback fix — DO include curriculum PDFs in the
  # rsync (they ship with the artifact so the Pi can serve citation
  # pills). The .gitignore excludes them because they're too big
  # for git, but the deploy artifact intentionally carries them.
  # Exclude only:
  #   - dev/IDE cruft
  #   - the per-Pi runtime state (DB, session secret, logs, cache)
  #   - the bundled-separately big trees (chroma, voices, zim — they
  #     get copied explicitly in later steps so they don't get
  #     double-copied here)
  #   - `*.part` files (in-flight fetch_textbooks downloads — they
  #     get renamed mid-copy and crash rsync)
  # `--ignore-errors` lets the run continue even if a small subset
  # of files vanish mid-copy (the NCERT fetcher is rename-atomic; a
  # vanished `.part` is harmless). Exit code 24 = "some files
  # vanished" and is normal here, so we mask it.
  set +e
  rsync -a --ignore-errors \
    --exclude='.git/' \
    --exclude='.venv/' \
    --exclude='__pycache__/' \
    --exclude='*.pyc' \
    --exclude='*.part' \
    --exclude='.pytest_cache/' \
    --exclude='.DS_Store' \
    --exclude='dist/' \
    --exclude='logs/' \
    --exclude='_ncert_non_english_archive/' \
    --exclude='.claude/' \
    --exclude='.vscode/' \
    --exclude='.idea/' \
    --exclude='.env' \
    --exclude='.env.local' \
    --exclude='data/tutor.db' \
    --exclude='data/tutor.db-wal' \
    --exclude='data/tutor.db-shm' \
    --exclude='data/session.secret' \
    --exclude='data/library_cache.json' \
    --exclude='data/chroma/' \
    --exclude='data/voices/' \
    --exclude='data/zim/' \
    --exclude='curriculum/incoming/' \
    --exclude='curriculum/uploads/' \
    "$REPO_DIR"/ "$STAGE"/
  rsync_rc=$?
  set -e
  if [ "$rsync_rc" -ne 0 ] && [ "$rsync_rc" -ne 24 ]; then
    echo "  rsync exited $rsync_rc (non-fatal exit 24 ignored)"; exit "$rsync_rc"
  fi
fi
mkdir -p "$STAGE/data" "$STAGE/curriculum" "$STAGE/logs"

# ---- 2. Curriculum (ChromaDB) — preserve the indexed corpus ----
echo "[2/6] Copying data/chroma/ (curriculum index)..."
if [ -d "$REPO_DIR/data/chroma" ]; then
  SIZE_MB=$(du -sm "$REPO_DIR/data/chroma" | awk '{print $1}')
  echo "  ${SIZE_MB} MB — this dominates the artifact size."
  cp -R "$REPO_DIR/data/chroma" "$STAGE/data/chroma"
else
  echo "  WARNING: data/chroma/ missing on this machine — recipient will need"
  echo "           to re-ingest curriculum from scratch on first boot."
fi

# ---- 3. Piper voice (TTS) — pre-downloaded so the Pi runs offline ----
echo "[3/6] Copying data/voices/ (Piper TTS)..."
if [ -d "$REPO_DIR/data/voices" ]; then
  cp -R "$REPO_DIR/data/voices" "$STAGE/data/voices"
  ls -lh "$STAGE/data/voices/" | awk 'NR>1 {print "    "$NF": "$5}'
else
  echo "  WARNING: data/voices/ missing — Pi setup.sh will fetch the voice."
fi

# ---- 4. Sentence-transformers cache — embedding model for offline boot ----
echo "[4/6] Copying HuggingFace cache (for offline embedding load)..."
HF_HOME_CANDIDATES=(
  "$HOME/.cache/huggingface/hub"
  "/root/.cache/huggingface/hub"
)
HF_CACHED=""
for c in "${HF_HOME_CANDIDATES[@]}"; do
  if [ -d "$c" ] && find "$c" -name "*bge-small-en-v1.5*" -type d 2>/dev/null | head -1 | grep -q .; then
    HF_CACHED="$c"
    break
  fi
done
if [ -n "$HF_CACHED" ]; then
  mkdir -p "$STAGE/hf_cache/hub"
  # Only the bge model — not the whole multi-GB cache
  find "$HF_CACHED" -path "*bge-small-en*" -prune -print | head -10 \
    | xargs -I {} cp -R {} "$STAGE/hf_cache/hub/" 2>/dev/null || true
  SIZE_MB=$(du -sm "$STAGE/hf_cache" 2>/dev/null | awk '{print $1}')
  echo "  Bundled bge-small-en-v1.5 (~${SIZE_MB} MB) for OFFLINE first-boot."
else
  echo "  NOTE: HF cache not found locally. Recipient will need to run ingest"
  echo "        with OKAE_ALLOW_HF_DOWNLOAD=1 the first time."
fi

# ---- 5. Production-clean blank tutor.db ----
#
# The artifact MUST ship a BLANK tutor.db (no users, no chats, no
# exams) so the operator creates the first admin via create_admin.
# Two-step approach for safety:
#   (a) init_db() on the staging path produces a clean schema
#   (b) verify zero users / sessions / messages before tarball
echo "[5/6] Initializing BLANK tutor.db at staging..."
mkdir -p "$STAGE/data"
(cd "$REPO_DIR" && \
   OKAE_DB_PATH="$STAGE/data/tutor.db" \
   PYTHONPATH=. .venv/bin/python -c "
from app.models.database import init_db
from app.main import app
with app.app_context():
    init_db()
    from app.models.database import get_db
    db = get_db()
    n_users    = db.execute('SELECT COUNT(*) AS c FROM users').fetchone()['c']
    n_sessions = db.execute('SELECT COUNT(*) AS c FROM sessions').fetchone()['c']
    n_messages = db.execute('SELECT COUNT(*) AS c FROM messages').fetchone()['c']
    print(f'  Blank DB stats — users={n_users} sessions={n_sessions} messages={n_messages}')
    assert n_users == 0 and n_sessions == 0 and n_messages == 0, 'BLANK CHECK FAILED'
    print('  ✓ DB is provably blank-slate.')
" 2>&1 | grep -v -E 'telemetry|WARN') || { echo "  FAIL: blank-DB init"; exit 1; }
chmod 600 "$STAGE/data/tutor.db"

# Strip any leftover dev files inside the staged repo
rm -rf "$STAGE/dist" "$STAGE/.git" "$STAGE/__pycache__" "$STAGE/.venv" \
       "$STAGE/.pytest_cache" "$STAGE/logs/"* 2>/dev/null || true
find "$STAGE" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$STAGE" -name '*.pyc' -delete 2>/dev/null || true

# Ensure nothing sensitive snuck in — session.secret / .env / per-pi state
for sensitive in data/session.secret data/.env logs/okae.log; do
  if [ -e "$STAGE/$sensitive" ]; then
    echo "  WARNING: removing leaked sensitive file: $sensitive"
    rm -f "$STAGE/$sensitive"
  fi
done

# ---- 6. VACUUM chromadb to reclaim freelist (saves multi-GB) ----
#
# VACUUM rewrites the entire DB into a fresh file → needs ~equal free
# space as scratch. On a near-full dev machine the VACUUM aborts with
# "database or disk is full" and leaves the file untouched. We check
# before attempting + skip cleanly if there isn't headroom.
if [ -f "$STAGE/data/chroma/chroma.sqlite3" ]; then
  CHROMA_MB=$(du -sm "$STAGE/data/chroma/chroma.sqlite3" | awk '{print $1}')
  FREE_MB=$(df -m "$STAGE" | awk 'NR==2 {print $4}')
  if [ -n "$FREE_MB" ] && [ "$FREE_MB" -gt "$(( CHROMA_MB + 1000 ))" ]; then
    echo "[5.5/6] VACUUM chromadb (free=${FREE_MB} MB, chroma=${CHROMA_MB} MB)..."
    BEFORE_MB="$CHROMA_MB"
    if sqlite3 "$STAGE/data/chroma/chroma.sqlite3" \
         'PRAGMA wal_checkpoint(TRUNCATE); VACUUM;' 2>/dev/null; then
      AFTER_MB=$(du -sm "$STAGE/data/chroma/chroma.sqlite3" | awk '{print $1}')
      echo "  chroma.sqlite3: ${BEFORE_MB} MB → ${AFTER_MB} MB (-${BEFORE_MB} ${AFTER_MB} | $((BEFORE_MB-AFTER_MB)) MB reclaimed)"
    else
      echo "  WARN: VACUUM failed (likely disk pressure); shipping un-vacuumed."
    fi
  else
    echo "[5.5/6] Skipping VACUUM — insufficient free space"
    echo "        (chroma=${CHROMA_MB} MB, free=${FREE_MB:-?} MB)."
    echo "        Artifact ships ~$((CHROMA_MB / 10))% bigger than optimal but functions identically."
  fi
fi

# ---- 7. Build the tarball with max compression (zstd -19 if available) ----
OUT_PATH="${OUT_DIR}/okae-deploy-clean-${GIT_SHA}.tar.zst"
COMPRESSOR=""
if command -v zstd >/dev/null 2>&1; then
  COMPRESSOR="zstd"
elif command -v xz >/dev/null 2>&1; then
  OUT_PATH="${OUT_DIR}/okae-deploy-clean-${GIT_SHA}.tar.xz"
  COMPRESSOR="xz"
else
  OUT_PATH="${OUT_DIR}/okae-deploy-clean-${GIT_SHA}.tar.gz"
  COMPRESSOR="gzip"
fi

if [ -n "$STREAM_TO" ]; then
  # --- STREAMING MODE ---
  # Pipe the compressed tarball directly over ssh. No intermediate file
  # on the dev machine — appropriate when chroma+staging already
  # consumes most of the local disk.
  #
  # v4.2.5 R33#1 BLOCKER fix — shell-quote the remote path so a path
  # containing a single quote can't break out of the inner string and
  # inject arbitrary commands on the receiving Pi. `printf %q` in
  # bash 4+ produces a properly escaped form for any input.
  #
  # v4.2.5 R34#2 HIGH fix — strict input validation. Pre-fix the
  # split on `:` silently mangled three real operator inputs:
  #   1. No colon       (--stream-to user@host)         → write to file LITERALLY named "user@host" on remote
  #   2. IPv6 address   (--stream-to [::1]:/path)       → STREAM_HOST="[" — ssh fails cryptically
  #   3. SSH custom port(--stream-to user@host:22:/p)   → path = "22:/p" — wrong directory
  # Now we require `user@host:/absolute/path` strictly and accept
  # the bracketed IPv6 form. Fail-loud on any other shape.
  if [[ "$STREAM_TO" =~ ^\[([^]]+)\]:(/.+)$ ]]; then
    # IPv6: [::1]:/path
    STREAM_HOST="[${BASH_REMATCH[1]}]"
    STREAM_RPATH="${BASH_REMATCH[2]}"
  elif [[ "$STREAM_TO" =~ ^([^:]+):(/.+)$ ]]; then
    # Standard: user@host:/path
    STREAM_HOST="${BASH_REMATCH[1]}"
    STREAM_RPATH="${BASH_REMATCH[2]}"
  else
    echo "ERROR: --stream-to must be 'user@host:/absolute/path' or '[ipv6]:/absolute/path'." >&2
    echo "       Got: $STREAM_TO" >&2
    echo "       SSH custom-port shorthand (host:port:/path) is NOT supported here;" >&2
    echo "       use ~/.ssh/config 'Port' directive for the alias and pass just user@alias:/path." >&2
    exit 1
  fi
  # Reject host strings with shell metachars before they reach ssh.
  if [[ "$STREAM_HOST" =~ [\;\&\|\`\$\(\)\\] ]]; then
    echo "ERROR: --stream-to host contains shell metacharacters." >&2
    exit 1
  fi
  STREAM_RPATH_Q=$(printf '%q' "$STREAM_RPATH")
  echo "[6/6] Streaming $COMPRESSOR-compressed tarball directly to ${STREAM_HOST}:${STREAM_RPATH}"
  case "$COMPRESSOR" in
    zstd)
      (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -cf - . \
         | zstd -19 -T0 | ssh "$STREAM_HOST" "cat > $STREAM_RPATH_Q")
      ;;
    xz)
      (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -cf - . \
         | xz -9 -T0 -c | ssh "$STREAM_HOST" "cat > $STREAM_RPATH_Q")
      ;;
    gzip)
      (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -cf - . \
         | gzip -9 | ssh "$STREAM_HOST" "cat > $STREAM_RPATH_Q")
      ;;
  esac
  echo "  Streamed to ${STREAM_HOST}:${STREAM_RPATH}. Skipping local tarball + split steps."
  exit 0
fi

echo "[6/6] Building tarball ($COMPRESSOR) → $OUT_PATH"
case "$COMPRESSOR" in
  zstd)
    (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -cf - . \
       | zstd -19 -T0 -o "$OUT_PATH")
    ;;
  xz)
    (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -cf - . \
       | xz -9 -T0 -c > "$OUT_PATH")
    ;;
  gzip)
    (cd "$STAGE/.." && tar --exclude='.DS_Store' -C "$STAGE" -czf "$OUT_PATH" .)
    ;;
esac

SIZE_MB=$(du -sm "$OUT_PATH" | awk '{print $1}')
SHA256=$(shasum -a 256 "$OUT_PATH" 2>/dev/null | awk '{print $1}' \
         || sha256sum "$OUT_PATH" | awk '{print $1}')

# ---- 8. Split for GitHub release (2 GB per-file limit) ----
SPLIT_DIR="${OUT_DIR}/release-${GIT_SHA}"
mkdir -p "$SPLIT_DIR"
# 1.9 GB chunks (under GitHub's 2 GB ceiling, with headroom)
echo "[7/6] Splitting into 1.9 GB chunks for GitHub release..."
split -b 1900m "$OUT_PATH" "${SPLIT_DIR}/$(basename "$OUT_PATH").part-"
N_PARTS=$(ls "${SPLIT_DIR}"/*.part-* 2>/dev/null | wc -l | tr -d ' ')
# Write a manifest with reassembly instructions
cat > "${SPLIT_DIR}/MANIFEST.txt" <<EOF
OKAE deploy artifact — multi-part release
==========================================
Git SHA:    ${GIT_SHA}
Built:      $(date -u '+%Y-%m-%dT%H:%M:%SZ')
Whole tar:  $(basename "$OUT_PATH")
Whole SHA:  ${SHA256}
Whole size: ${SIZE_MB} MB
Parts:      ${N_PARTS}

To reassemble:
  cat *.part-* > $(basename "$OUT_PATH")
  shasum -a 256 $(basename "$OUT_PATH")   # must match: ${SHA256}
  # Extract:
  case "$(basename "$OUT_PATH")" in
    *.tar.zst) tar --use-compress-program=unzstd -xf $(basename "$OUT_PATH") ;;
    *.tar.xz)  tar -xJf $(basename "$OUT_PATH") ;;
    *.tar.gz)  tar -xzf $(basename "$OUT_PATH") ;;
  esac
EOF
# Also write SHA256SUMS so the recipient can verify each part
(cd "$SPLIT_DIR" && shasum -a 256 *.part-* > SHA256SUMS 2>/dev/null \
                || sha256sum *.part-* > SHA256SUMS)

echo ""
echo "════════════════════════════════════════════════════════════════"
echo "  Done."
echo "════════════════════════════════════════════════════════════════"
echo "  Single-file artifact: $OUT_PATH"
echo "    Size:               ${SIZE_MB} MB"
echo "    SHA256:             $SHA256"
echo ""
echo "  GitHub-release parts: $SPLIT_DIR"
echo "    Parts:              $N_PARTS × ≤1.9 GB"
echo "    Manifest + SHA256SUMS in same dir."
echo ""
echo "  ─── Pi-flash from local dev machine (fastest) ───"
echo "    scp '$OUT_PATH' user@<pi-ip>:/home/user/"
echo "    ssh user@<pi-ip>"
echo "    tar -xf <(unzstd < $(basename "$OUT_PATH") 2>/dev/null || cat $(basename "$OUT_PATH"))   # or appropriate extractor"
echo "    cd open-edtech-ai-kit && sudo -E bash deploy/pi/setup.sh"
echo "    printf 'STRONG-PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin 'Teacher'"
echo ""
echo "  ─── GitHub release (same artifact, multi-part) ───"
echo "    cd '$SPLIT_DIR'"
echo "    gh release create v1.0 *.part-* MANIFEST.txt SHA256SUMS --notes-file ../../deploy/RELEASE_NOTES.md"
echo "    # End user: 'cat *.part-* > combined && tar xf combined' → same setup.sh path."
