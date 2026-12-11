#!/usr/bin/env bash
# Download the Spanish Piper read-aloud voice (es_MX-ald-medium, Latin American es-419
# pronunciation, about 63 MB) for Spanish-speaking classrooms (Guatemala units).
#
# Pinned to one rhasspy/piper-voices commit, with SHA256 checks on both files: a voice is an
# ONNX model the tutor loads, so a swapped file must never land. Atomic: a partial download
# never reaches the final path. Safe to re-run; a complete, matching file is kept.
set -euo pipefail
cd "$(dirname "$0")/.."
VOICE_DIR="data/voices"
VOICE="es_MX-ald-medium"
COMMIT="e7229f7d33a10e145e109b886d661984201ac3c4"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/${COMMIT}/es/es_MX/ald/medium"
ONNX_SHA256="019b3803293c93e34a206dd2e53a3889209a514e786fd7144f7b70196c579b63"
JSON_SHA256="5a71498158e04afc8099bfd019c7e87c68eb9d042505a2b1a87e5c1ac2b1a61d"
mkdir -p "$VOICE_DIR"

fetch() {
  local name="$1" sha="$2" dest="$VOICE_DIR/$1" tmp="$VOICE_DIR/$1.part"
  if [ -f "$dest" ] && [ "$(sha256sum "$dest" | awk '{print $1}')" = "$sha" ]; then
    echo "  → $name already present and verified"
    return 0
  fi
  echo "  → $BASE/$name"
  if ! curl -sSL --fail --connect-timeout 15 --retry 3 --retry-delay 2 -o "$tmp" "$BASE/$name"; then
    rm -f "$tmp"; echo "  ERROR: download failed: $name"; exit 1
  fi
  if [ "$(sha256sum "$tmp" | awk '{print $1}')" != "$sha" ]; then
    rm -f "$tmp"; echo "  ERROR: SHA256 mismatch for $name (upstream changed or the download was tampered with)"; exit 1
  fi
  mv "$tmp" "$dest"
}

fetch "$VOICE.onnx" "$ONNX_SHA256"
fetch "$VOICE.onnx.json" "$JSON_SHA256"
echo "  → Spanish voice ready: $VOICE_DIR/$VOICE.onnx"
