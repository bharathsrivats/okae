#!/usr/bin/env bash
# build_published_pack.sh — bundle the embedded curriculum + voice into a
# distributable tarball for the "no-ingest-required" Pi deploy path.
#
# Run this on the creator's Mac once a curriculum ingest run has populated
# data/chroma. The script produces a versioned, chunked, hash-verified
# tarball at dist/published-pack-vX.Y/ that can be:
#   1. uploaded as assets on a GitHub Release (private repo, pulled by
#      setup.sh on the Pi via the deploy token), or
#   2. copied to a USB drive for sneaker-net first install, or
#   3. baked into an SD-card image by build_image.sh.
#
# Usage:
#   bash scripts/build_published_pack.sh v4.3
#   bash scripts/build_published_pack.sh v4.3 --skip-vacuum  # if already vacuumed
#
# Output:
#   dist/published-pack-<version>/
#     okae-data-pack-<version>.tar.zst.partNN   (1.9 GB chunks, max 2.0 GB)
#     manifest.json                              (chunk list + sha256 each)
#     SHA256SUMS                                 (machine-readable)
#
set -euo pipefail

VERSION="${1:-}"
SKIP_VACUUM=0
if [ "${2:-}" = "--skip-vacuum" ]; then SKIP_VACUUM=1; fi

if [ -z "$VERSION" ]; then
  echo "ERROR: pass a version tag, e.g. 'v4.3'"
  echo "usage: $0 <version> [--skip-vacuum]"
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

DATA_DIR="data"
OUT_DIR="dist/published-pack-${VERSION}"
PACK_NAME="okae-data-pack-${VERSION}.tar.zst"
CHUNK_SIZE="1900M"   # GitHub Release per-asset cap is 2 GB; leave headroom

# --- preflight ---------------------------------------------------------
for d in chroma voices; do
  if [ ! -d "$DATA_DIR/$d" ]; then
    echo "ERROR: $DATA_DIR/$d missing. Run an ingest first, then retry."
    exit 1
  fi
done
if [ ! -f "$DATA_DIR/chroma/chroma.sqlite3" ]; then
  echo "ERROR: $DATA_DIR/chroma/chroma.sqlite3 missing."
  exit 1
fi

for cmd in sqlite3 tar zstd split shasum; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: required command '$cmd' not found in PATH."
    echo "       brew install $cmd     # on macOS"
    exit 1
  fi
done

mkdir -p "$OUT_DIR"

# --- size report --------------------------------------------------------
echo "==> Source size (before vacuum):"
du -sh "$DATA_DIR/chroma" "$DATA_DIR/voices" 2>/dev/null

# --- vacuum chroma.sqlite3 to shrink ------------------------------------
if [ "$SKIP_VACUUM" -eq 0 ]; then
  echo "==> VACUUM data/chroma/chroma.sqlite3 (shrinks accumulated churn)..."
  # Vacuum runs in a temp file alongside, then atomically swaps in. This
  # operation is safe to interrupt — the original file is untouched until
  # the vacuum finishes. On a 33 GB dev DB this can take 10-20 minutes
  # and use up to 2x space transiently. Skip with --skip-vacuum if the
  # DB has already been vacuumed.
  before=$(stat -f "%z" "$DATA_DIR/chroma/chroma.sqlite3" 2>/dev/null || stat -c "%s" "$DATA_DIR/chroma/chroma.sqlite3")
  sqlite3 "$DATA_DIR/chroma/chroma.sqlite3" "VACUUM;"
  after=$(stat -f "%z" "$DATA_DIR/chroma/chroma.sqlite3" 2>/dev/null || stat -c "%s" "$DATA_DIR/chroma/chroma.sqlite3")
  echo "    chroma.sqlite3: $((before / 1024 / 1024)) MB -> $((after / 1024 / 1024)) MB"
else
  echo "==> Skipping VACUUM (--skip-vacuum)."
fi

# --- decide what to include --------------------------------------------
# library_cache.json is a generated artefact safe to ship if present.
INCLUDE_LIB=""
if [ -f "$DATA_DIR/library_cache.json" ]; then
  INCLUDE_LIB="$DATA_DIR/library_cache.json"
fi

# Tar + zstd (level 19 — slow on the build side, smaller on the wire,
# fast to decompress on the Pi). --threads=0 uses all cores during compression.
echo "==> Tar + zstd compress (this may take 10-30 minutes for ~5 GB)..."
TAR_OUT="$OUT_DIR/$PACK_NAME"
# Note: --exclude flags scrub things that shouldn't ship.
tar --create \
    --exclude='*.pyc' \
    --exclude='__pycache__' \
    --exclude='*.log' \
    -- "$DATA_DIR/chroma" "$DATA_DIR/voices" $INCLUDE_LIB \
  | zstd --threads=0 -19 -o "$TAR_OUT"

uncompressed_estimate=$(du -k "$DATA_DIR/chroma" "$DATA_DIR/voices" $INCLUDE_LIB | tail -1 | awk '{print $1}')
compressed=$(stat -f "%z" "$TAR_OUT" 2>/dev/null || stat -c "%s" "$TAR_OUT")
echo "    -> $TAR_OUT  ($((compressed / 1024 / 1024)) MB compressed)"

# --- split into chunks if larger than chunk size ------------------------
echo "==> Split into ${CHUNK_SIZE} chunks (for GitHub Release 2 GB cap)..."
cd "$OUT_DIR"
split -b "$CHUNK_SIZE" -a 2 -d "$PACK_NAME" "${PACK_NAME}.part"
rm "$PACK_NAME"   # we keep only the chunks
ls -lh "${PACK_NAME}.part"*

# --- compute SHA-256 for each chunk + the whole-pack hash ---------------
echo "==> SHA-256 each chunk + manifest..."
SHA_FILE="SHA256SUMS"
> "$SHA_FILE"
for chunk in ${PACK_NAME}.part*; do
  shasum -a 256 "$chunk" >> "$SHA_FILE"
done
# whole-pack hash (concat chunks via cat, hash on the fly)
WHOLE_SHA=$(cat ${PACK_NAME}.part* | shasum -a 256 | awk '{print $1}')

# --- machine-readable manifest -----------------------------------------
cat > manifest.json <<EOF
{
  "schema": "okae-published-pack/v1",
  "version": "${VERSION}",
  "pack_name": "${PACK_NAME}",
  "chunks": [
$(for chunk in ${PACK_NAME}.part*; do
    size=$(stat -f "%z" "$chunk" 2>/dev/null || stat -c "%s" "$chunk")
    sha=$(shasum -a 256 "$chunk" | awk '{print $1}')
    echo "    { \"name\": \"$chunk\", \"size\": $size, \"sha256\": \"$sha\" },"
  done | sed '$s/,$//')
  ],
  "whole_pack_sha256": "${WHOLE_SHA}",
  "built_at_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "creator": "Bharath G. Srivats",
  "license": "Apache-2.0",
  "instructions": "On the Pi: set OKAE_DATA_PACK_DIR to this folder and run deploy/pi/setup.sh. Or upload the chunks + manifest + SHA256SUMS as assets on a GitHub Release tagged 'data-pack-${VERSION}', then on the Pi set OKAE_GH_TOKEN and OKAE_DATA_RELEASE_TAG=data-pack-${VERSION} before running setup.sh."
}
EOF

cd "$REPO_ROOT"

echo
echo "================================================================"
echo "Published pack ready: $OUT_DIR/"
echo "================================================================"
ls -lh "$OUT_DIR/"
echo
echo "Next steps:"
echo "  1. Upload the chunk files + manifest.json + SHA256SUMS as assets"
echo "     on a private GitHub Release tagged 'data-pack-${VERSION}', OR"
echo "  2. Copy this directory to a USB drive and hand to the deployer."
echo
echo "On the Pi side, setup.sh will check for the pack in this order:"
echo "  a. data/chroma/chroma.sqlite3 already exists -> skip bootstrap"
echo "  b. OKAE_DATA_PACK_DIR points to this directory -> extract locally"
echo "  c. OKAE_GH_TOKEN + OKAE_DATA_RELEASE_TAG set -> gh release download"
echo "  d. None of the above -> error with instructions"
