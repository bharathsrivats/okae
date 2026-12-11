#!/usr/bin/env bash
# v2 — hardened against SSH drops during long transfers.
# Adds TCP keepalive + lower-compression to keep the pipe flowing.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ "$#" -ne 1 ]; then
  echo "usage: $0 user@host:/abs/dest/path.tar.zst" >&2
  exit 1
fi
STREAM_TO="$1"

if [[ ! "$STREAM_TO" =~ ^[^:]+:/[^/] ]]; then
  echo "ERROR: target must be 'user@host:/absolute/path'" >&2
  exit 1
fi
HOST="${STREAM_TO%%:*}"
RPATH="${STREAM_TO#*:}"

echo "════════════════════════════════════════════════════════════════"
echo "  OKAE — Stream deploy artifact to Pi (v2 — hardened)"
echo "════════════════════════════════════════════════════════════════"
echo "  Source:      $REPO_DIR"
echo "  Destination: ${HOST}:${RPATH}"

TINY_STAGE="$(mktemp -d -t okae-stream-tiny-XXXXXX)"
trap 'rm -rf "$TINY_STAGE"' EXIT
mkdir -p "$TINY_STAGE/data"
echo "[1/3] Generating blank tutor.db..."
OKAE_DB_PATH="$TINY_STAGE/data/tutor.db" \
  PYTHONPATH="$REPO_DIR" \
  "$REPO_DIR/.venv/bin/python" -c "
from app.models.database import init_db
from app.main import app
with app.app_context():
    init_db()
" 2>&1 | grep -v -E 'telemetry|WARN' || true
chmod 600 "$TINY_STAGE/data/tutor.db"

HF_CACHE="$HOME/.cache/huggingface/hub"
HF_C_ARGS=()
if [ -d "$HF_CACHE" ] && find "$HF_CACHE" -name '*bge-small-en-v1.5*' -type d 2>/dev/null | head -1 | grep -q .; then
  HF_C_ARGS=( -C "$(dirname "$HF_CACHE")" "hub" )
  echo "[2/3] HF cache ($(du -sh "$HF_CACHE" 2>/dev/null | awk '{print $1}')) — will include."
else
  echo "[2/3] HF cache not found locally."
fi

echo "[3/3] Streaming to Pi with keepalives + zstd -3..."
echo "      (use third terminal to watch:"
echo "         ssh ${HOST} 'watch -n 5 ls -lh ${RPATH}')"

TAR_ARGS=(
  --no-xattrs --no-mac-metadata
  --exclude='.git' --exclude='.venv' --exclude='__pycache__' --exclude='*.pyc'
  --exclude='*.part' --exclude='.pytest_cache' --exclude='.DS_Store'
  --exclude='dist' --exclude='logs' --exclude='_ncert_non_english_archive'
  --exclude='.claude' --exclude='.vscode' --exclude='.idea'
  --exclude='.env' --exclude='.env.local'
  --exclude='data/tutor.db' --exclude='data/tutor.db-wal' --exclude='data/tutor.db-shm'
  --exclude='data/session.secret' --exclude='data/library_cache.json'
  --exclude='data/zim' --exclude='curriculum/incoming' --exclude='curriculum/uploads'
)

RPATH_Q=$(printf '%q' "$RPATH")

# SSH options — survive Wi-Fi blips:
#   ServerAliveInterval=30 — send keepalive every 30s if no traffic
#   ServerAliveCountMax=20 — only drop after 20 missed (10 min tolerance)
#   TCPKeepAlive=yes       — kernel-level keepalives
SSH_OPTS=( -o ServerAliveInterval=30 -o ServerAliveCountMax=20 -o TCPKeepAlive=yes -o Compression=no )

# zstd -3 (was -10): ~5x faster, slightly bigger output. Avoids being
# the bottleneck so the network side stays drained.
tar -cf - "${TAR_ARGS[@]}" \
    -C "$REPO_DIR" . \
    -C "$TINY_STAGE" . \
    "${HF_C_ARGS[@]}" \
  | zstd -3 -T0 \
  | ssh "${SSH_OPTS[@]}" "$HOST" "cat > $RPATH_Q && ls -lh $RPATH_Q && echo STREAM_END_OK"

echo ""
echo "✓ Stream complete to ${HOST}:${RPATH}"
