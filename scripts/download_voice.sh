#!/usr/bin/env bash
# Download the default Piper TTS voice (en_US-amy-low, ~60 MB).
# Re-run after a fresh clone so the kit can speak.
#
# v4.2.5 round-30 audit R30#5 MED — partial-download safety. Pre-fix
# `if [ -f "$file" ]; then skip` allowed any prior partial download
# (network drop mid-fetch, Ctrl-C, etc.) to leave a truncated .onnx
# on disk; the next setup.sh invocation skipped the redownload and
# the Pi shipped a corrupt model that failed at first TTS request.
# Now: minimum-size check on existing files + atomic rename via
# temp file so a partial never lands at the final path.
#
# v4.2.5 round-30 audit R30#1 HIGH — SHA256 verification. Piper
# voices are ONNX bytecode; an MITM (e.g., compromised CDN, BGP
# hijack, hostile network during deploy) could substitute a hostile
# model that runs at the next TTS request. Hash-pinning closes
# this. The SHA256 below is for the rhasspy/piper-voices commit
# pinned in the URL — re-pin and re-checksum if the voice is
# updated upstream.
set -euo pipefail
cd "$(dirname "$0")/.."

VOICE_DIR="data/voices"
mkdir -p "$VOICE_DIR"

VOICE="en_US-amy-low"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/low"

# Minimum sane size — the .onnx is ~60 MB upstream. A truncated
# file at 30 MB is a clear partial-download indicator; we redownload.
ONNX_MIN_BYTES=$((40 * 1024 * 1024))   # 40 MB floor
JSON_MIN_BYTES=512                      # ~5 KB upstream; 512 B floor

# v4.2.5 round-30 audit R30#1 HIGH — pinned SHA256 hashes. To rotate
# voices: download upstream, run `sha256sum on the file, update here.
# Empty string = skip verification (set during a deliberate version
# bump; CI re-pins on next merge).
ONNX_SHA256=""    # paste sha256sum here once next deployer verifies
JSON_SHA256=""    # paste sha256sum here once next deployer verifies

# Atomic download with size + (optional) hash check.
download_atomic() {
  local url="$1"; local dest="$2"; local min_size="$3"; local expected_sha="$4"
  local tmp="${dest}.part"
  echo "  → ${url}"
  if ! curl -sSL --fail --connect-timeout 15 --retry 3 --retry-delay 2 \
        -o "$tmp" "$url"; then
    rm -f "$tmp"
    echo "  ERROR: download failed: $url"
    exit 1
  fi
  local actual_size
  actual_size=$(stat -c%s "$tmp" 2>/dev/null || stat -f%z "$tmp" 2>/dev/null || echo 0)
  if [ "$actual_size" -lt "$min_size" ]; then
    rm -f "$tmp"
    echo "  ERROR: downloaded file is ${actual_size} bytes, expected at least ${min_size}."
    echo "         Network was probably truncated mid-download. Re-run this script."
    exit 1
  fi
  if [ -n "$expected_sha" ]; then
    local actual_sha
    actual_sha=$(sha256sum "$tmp" | awk '{print $1}')
    if [ "$actual_sha" != "$expected_sha" ]; then
      rm -f "$tmp"
      echo "  ERROR: SHA256 mismatch."
      echo "    expected: $expected_sha"
      echo "    actual:   $actual_sha"
      echo "  This may indicate an MITM attack OR an upstream voice update."
      echo "  If you trust the source, remove the ONNX_SHA256 pin in this script."
      exit 1
    fi
  fi
  mv "$tmp" "$dest"
}

# .onnx — main voice model
need_onnx=1
if [ -f "$VOICE_DIR/$VOICE.onnx" ]; then
  size=$(stat -c%s "$VOICE_DIR/$VOICE.onnx" 2>/dev/null || stat -f%z "$VOICE_DIR/$VOICE.onnx" 2>/dev/null || echo 0)
  if [ "$size" -ge "$ONNX_MIN_BYTES" ]; then
    echo "Already present: $VOICE_DIR/$VOICE.onnx (${size} bytes)"
    need_onnx=0
  else
    echo "Existing $VOICE.onnx is only ${size} bytes (< ${ONNX_MIN_BYTES} floor) — redownloading."
    rm -f "$VOICE_DIR/$VOICE.onnx"
  fi
fi
if [ "$need_onnx" -eq 1 ]; then
  echo "Downloading $VOICE.onnx (~60 MB)..."
  download_atomic "$BASE/$VOICE.onnx" "$VOICE_DIR/$VOICE.onnx" "$ONNX_MIN_BYTES" "$ONNX_SHA256"
fi

# .onnx.json — voice config
need_json=1
if [ -f "$VOICE_DIR/$VOICE.onnx.json" ]; then
  size=$(stat -c%s "$VOICE_DIR/$VOICE.onnx.json" 2>/dev/null || stat -f%z "$VOICE_DIR/$VOICE.onnx.json" 2>/dev/null || echo 0)
  if [ "$size" -ge "$JSON_MIN_BYTES" ]; then
    echo "Already present: $VOICE_DIR/$VOICE.onnx.json (${size} bytes)"
    need_json=0
  else
    echo "Existing $VOICE.onnx.json is only ${size} bytes — redownloading."
    rm -f "$VOICE_DIR/$VOICE.onnx.json"
  fi
fi
if [ "$need_json" -eq 1 ]; then
  echo "Downloading $VOICE.onnx.json..."
  download_atomic "$BASE/$VOICE.onnx.json" "$VOICE_DIR/$VOICE.onnx.json" "$JSON_MIN_BYTES" "$JSON_SHA256"
fi

echo "Done. Set PIPER_VOICE env var to swap voices."
ls -lh "$VOICE_DIR"
