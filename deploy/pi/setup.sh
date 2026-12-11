#!/usr/bin/env bash
# Open EdTech AI Kit — Raspberry Pi 5 (8 GB or 16 GB) one-shot installer.
#
#   sudo bash deploy/pi/setup.sh                    Edition C1 (8 GB), the default
#   sudo OKAE_EDITION=C2 bash deploy/pi/setup.sh    Edition C2 (16 GB); both hold the open library
#
# Idempotent. Safe to re-run. Tested target: Raspberry Pi OS Lite (64-bit, Bookworm).
#
# What this does, in order:
#   0. read the edition (editions/README.md) and refuse C2 on a board with less than 16 GB
#   1. apt update + install Python 3.11, git, build deps, libzim, ffmpeg
#   2. install Ollama (curl install script) and pull the edition's model(s) (the vision model
#      granite3.2-vision:2b only when OKAE_VISION=1; the Pi reads photos with Tesseract)
#   3. create a Python venv at ./.venv and install requirements.txt
#   4. download the Piper TTS voice (en_US-amy-low)
#   5. initialize the SQLite db (idempotent migrations)
#   6. install systemd units for ollama / tutor / hotspot
#   7. configure hostapd + dnsmasq so the Pi serves "AI-Tutor" Wi-Fi
#   8. configure avahi so phones resolve "tutor.local"
#   9. enable and start everything
#
# Re-run anytime to pick up new code; only does work that's missing.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
DEPLOY_DIR="$REPO_DIR/deploy/pi"

# v4.2.5 round-15 audit R15#3 HIGH — Pi OS Bookworm (Oct 2023+) no
# longer auto-creates the `pi` user. The Imager wizard makes the
# operator pick their own username, so `chown pi:pi` and
# `install -g pi` fail with "invalid group: pi" on every fresh modern
# Pi 5 install — and `set -euo pipefail` then aborts the whole
# installer mid-way, leaving the systemd units uninstalled. Detect
# the actual login user instead.
OKAE_USER="${SUDO_USER:-$(getent passwd 1000 | cut -d: -f1 || echo)}"
if [ -z "$OKAE_USER" ] || ! id -u "$OKAE_USER" >/dev/null 2>&1; then
  echo "ERROR: cannot detect a non-root login user (no SUDO_USER, no UID 1000)."
  echo "       Re-run as: sudo -E bash $0   from a logged-in non-root shell."
  exit 1
fi
# v4.2.5 round-16 audit R16#3 HIGH — refuse to install under root or
# any system UID (<1000). Pre-fix `sudo bash setup.sh` from an actual
# `su -` root shell set SUDO_USER=root, which `id -u root` accepts;
# then OKAE_HOME=/root, the venv lands in /root/.venv, and the kiosk-
# mode display server (running as the actual graphical login UID,
# usually 1000) cannot read it. Silent deploy-blocker. Better to fail
# loudly here so the operator switches to a normal login shell first.
_OKAE_UID="$(id -u "$OKAE_USER")"
if [ "$OKAE_USER" = "root" ] || [ "$_OKAE_UID" -lt 1000 ]; then
  echo "ERROR: refusing to install under '$OKAE_USER' (UID $_OKAE_UID)."
  echo "       OKAE must run as a regular login user (UID >= 1000) so the"
  echo "       graphical kiosk session can read the venv and SQLite DB."
  echo "       SSH in as your normal user (e.g. 'pi'), then run:"
  echo "         sudo -E bash deploy/pi/setup.sh"
  exit 1
fi
OKAE_GROUP="$(id -gn "$OKAE_USER")"
OKAE_HOME="$(getent passwd "$OKAE_USER" | cut -d: -f6)"
echo "Installing as user '$OKAE_USER' (UID $_OKAE_UID, group '$OKAE_GROUP', home '$OKAE_HOME')"

# CPU-only by default: the shipped profile runs stock Ollama on the CPU. The
# Vulkan source build is opt-in: NO_VULKAN=0 bash setup.sh
WANT_VULKAN="${NO_VULKAN:-1}"
if [ "$WANT_VULKAN" = "0" ]; then WANT_VULKAN=1; else WANT_VULKAN=0; fi

# Stock Ollama release this profile was measured on. Unpinned, a re-install
# silently changes the runtime under the published latency figures.
OKAE_OLLAMA_VERSION="${OKAE_OLLAMA_VERSION:-0.32.4}"

# Dev box: stays on its home network so it can be diagnosed remotely. Skips the
# AP stack here and the AP identity in okae-firstboot, either of which would
# take wlan0 away and cut SSH mid-install. Opt-in only (OKAE_DEV_BOX=1), then
# sticky through the marker so a re-run cannot bring the AP up. build_image.sh
# strips the marker, so a clone always boots with its own AP.
OKAE_DEV_BOX="${OKAE_DEV_BOX:-0}"
[ -f /etc/okae/dev-box ] && OKAE_DEV_BOX=1
if [ "$OKAE_DEV_BOX" = "1" ]; then
  mkdir -p /etc/okae
  touch /etc/okae/dev-box
  echo "Dev box: keeping the hostname and home network, no AP."
fi

require_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Re-running with sudo..."
    exec sudo -E bash "$0" "$@"
  fi
}

step() { printf "\n==> %s\n" "$*"; }

# ---- 0. sanity checks ----------------------------------------------------

require_root "$@"

if ! command -v apt >/dev/null; then
  echo "ERROR: this script targets Debian/Raspberry Pi OS (apt-based)."
  exit 1
fi

# ---- 0b. edition ---------------------------------------------------------
# OKAE_EDITION=C1|C2 (editions/README.md). C1 (8 GB) is the default.
#   C1  Pi 5 8 GB:  granite4.2:3b
#   C2  Pi 5 16 GB: gemma4:e4b-it-q4_K_M (quick answers on granite3.3:2b)
#   Both start with the open library (or an empty one).
# The choice is remembered in /etc/okae/edition, so a later re-run without the variable keeps it
# and leaves the settings in /etc/okae/tutor.env alone. Checked here, before anything is installed.
if ! command -v python3 >/dev/null; then
  echo "ERROR: python3 is needed to read the edition settings (sudo apt install python3)."
  exit 1
fi
OKAE_EDITION_GIVEN="${OKAE_EDITION:-}"
if [ -z "$OKAE_EDITION_GIVEN" ] && [ -s /etc/okae/edition ]; then
  OKAE_EDITION="$(cat /etc/okae/edition)"
fi
OKAE_EDITION="${OKAE_EDITION:-C1}"
OKAE_EDITION="$(printf '%s' "$OKAE_EDITION" | tr 'a-z' 'A-Z')"
python3 "$REPO_DIR/scripts/edition.py" --library "$OKAE_EDITION" >/dev/null || exit 1
if ! python3 "$REPO_DIR/scripts/edition.py" --check-memory "$OKAE_EDITION" /proc/meminfo; then
  exit 1
fi
# Write the edition into tutor.env on a first install or when OKAE_EDITION is given; otherwise the
# kept tutor.env is the truth, so the models and context below are read through it.
OKAE_ED_APPLY=0
if [ -n "$OKAE_EDITION_GIVEN" ] || [ ! -f /etc/okae/tutor.env ]; then OKAE_ED_APPLY=1; fi
OKAE_ED_LIVE=""
[ "$OKAE_ED_APPLY" = "1" ] || OKAE_ED_LIVE=/etc/okae/tutor.env
OKAE_ED_LIBRARY="$(python3 "$REPO_DIR/scripts/edition.py" --library "$OKAE_EDITION")"
OKAE_ED_CTX="$(python3 "$REPO_DIR/scripts/edition.py" --get "$OKAE_EDITION" OLLAMA_NUM_CTX $OKAE_ED_LIVE)"
OKAE_ED_MODELS="$(python3 "$REPO_DIR/scripts/edition.py" --models "$OKAE_EDITION" $OKAE_ED_LIVE)"
OKAE_ED_NMODELS="$(printf '%s\n' "$OKAE_ED_MODELS" | grep -c . || true)"
[ "$OKAE_ED_NMODELS" -ge 1 ] || { echo "ERROR: edition $OKAE_EDITION names no model"; exit 1; }
case "$OKAE_ED_CTX" in ''|*[!0-9]*) echo "ERROR: edition $OKAE_EDITION has no numeric OLLAMA_NUM_CTX"; exit 1 ;; esac
echo "Edition $OKAE_EDITION ($OKAE_ED_LIBRARY library, context $OKAE_ED_CTX, $OKAE_ED_NMODELS model(s))"

# ---- 1. system packages --------------------------------------------------

step "Installing system packages"
apt update
# v4.2.5 round-29 audit R29#3 MED — `tesseract-ocr` added. The
# vision pipeline (app/services/vision.py:28) probes for `tesseract`
# via `shutil.which()` and uses it for OCR text extraction when the
# Granite Vision response is sparse. Pre-fix tesseract was NOT
# installed by setup.sh (only the inline comment on line 33 told
# the deployer to install it manually); on every Pi the OCR fallback
# was silently disabled and the tutor had only the vision model's
# raw caption to work with for text-heavy worksheets. The +30 MB
# apt cost is well worth the dramatic boost in worksheet-grading
# accuracy. `tesseract-ocr-eng` ships the English data; multilingual
# support can be added by the deployer per language pack.
apt install -y --no-install-recommends \
  python3 python3-venv python3-pip python3-dev build-essential \
  git curl ca-certificates zstd \
  libzim-dev ffmpeg poppler-utils \
  tesseract-ocr tesseract-ocr-eng \
  hostapd dnsmasq iw \
  avahi-daemon \
  sqlcipher libsqlcipher-dev \
  cage chromium \
  cmake pkg-config

# Vulkan stack — only when opted in with NO_VULKAN=0.
if [ "$WANT_VULKAN" = "1" ]; then
  step "Installing Vulkan stack (mesa-vulkan-drivers + dev headers)"
  apt install -y --no-install-recommends \
    mesa-vulkan-drivers vulkan-tools libvulkan-dev \
    glslang-tools libshaderc-dev golang-go
fi

# ---- 2. Ollama + models --------------------------------------------------

# v4.2.5 round-31 audit R31#1 HIGH — verify a remote git tag actually
# exists BEFORE attempting a `git clone --branch <tag>` against it.
# Pre-fix the deploy script pinned a hardcoded tag; if the tag was
# wrong (typo, never verified, upstream re-tagged) the clone failed
# with "couldn't find remote ref" and the deployer saw an opaque
# build error. Now we ls-remote first; on miss we log the available
# tags hint and fall back to the apt-installed CPU Ollama (which is
# always functional). Net: deployers get a clear "tag X is no longer
# upstream; using CPU build" message instead of a cryptic git failure.
verify_git_tag() {
  local repo="$1"; local tag="$2"
  if git ls-remote --tags --exit-code "$repo" "refs/tags/${tag}" >/dev/null 2>&1; then
    return 0
  fi
  echo "  WARNING: tag '$tag' not found upstream at $repo"
  echo "           (network reachable + tag missing → upstream re-tagged"
  echo "            OR the pin in setup.sh is stale; review and update)."
  return 1
}

build_vulkan_ollama() {
  # One-time compile of Ollama with -DGGML_VULKAN=ON. ~10 min on Pi 5.
  # Idempotent: skips if /usr/local/bin/ollama is already a Vulkan build.
  #
  # v4.2.5 round-30 audit R30#3 MED — pin to a verified release tag
  # rather than tracking `origin/main`. Pre-fix `git fetch + reset
  # --hard origin/main` rolled the Pi forward to whatever was on
  # main at deploy time — including unreviewed commits.
  #
  # v4.2.5 round-31 audit R31#1 HIGH — the deployer MUST set
  # OKAE_OLLAMA_TAG to a tag they have verified upstream. There's
  # no good "default" — Ollama tags are dated and the deployer's
  # job is to pin to a release they've reviewed. If unset, we log a
  # clear note and fall back to the apt CPU Ollama. The previous
  # round-30 hardcoded "v0.5.4" was a placeholder I never verified
  # against upstream; the verify_git_tag helper would have failed
  # the clone — but only AFTER spending 5+ minutes downloading
  # apt deps. Better to require an explicit pin from the deployer.
  local OLLAMA_TAG="${OKAE_OLLAMA_TAG:-}"
  if /usr/local/bin/ollama --version 2>/dev/null | grep -qi vulkan; then
    echo "  Vulkan-built Ollama already installed, skipping rebuild."
    return 0
  fi
  if [ -z "$OLLAMA_TAG" ]; then
    echo "  Skipping Vulkan-Ollama build: OKAE_OLLAMA_TAG env var not set."
    echo "  To enable: pick a tag from https://github.com/ollama/ollama/releases,"
    echo "  verify it, then re-run with:"
    echo "    OKAE_OLLAMA_TAG=v0.5.X NO_VULKAN=0 sudo -E bash deploy/pi/setup.sh"
    echo "  (apt CPU Ollama installed via the curl install earlier still works)"
    return 0
  fi
  if ! verify_git_tag https://github.com/ollama/ollama.git "$OLLAMA_TAG"; then
    echo "  Skipping Vulkan-Ollama build (tag verify failed); apt CPU build will be used."
    return 0
  fi
  step "Building Ollama with Vulkan backend (one-time, ~10 min) [tag $OLLAMA_TAG]"
  local build_dir=/var/cache/okae-build
  mkdir -p "$build_dir"
  # R30#3 — pre-check free disk. Ollama+ggml source build needs ~3 GB
  # peak (object files, link, binary). Whisper.cpp adds another ~1 GB.
  # If the SD card is near-full (Pi w/ pulled models + curriculum
  # already eats most of 128 GB), the build fails mid-way and leaves
  # a dirty `/var/cache/okae-build` that's harder to recover from
  # than a pre-flight bail.
  local free_kb
  free_kb=$(df -k "$build_dir" | awk 'NR==2 {print $4}')
  if [ -z "$free_kb" ] || [ "$free_kb" -lt $((5 * 1024 * 1024)) ]; then
    echo "  ERROR: less than 5 GB free at $build_dir (have ${free_kb} KB)."
    echo "         Vulkan source build needs ~3 GB peak. Free space first,"
    echo "         or set NO_VULKAN=1 to use the apt-installed CPU Ollama."
    return 1
  fi
  cd "$build_dir"
  if [ ! -d ollama ]; then
    git clone --depth=1 --branch "$OLLAMA_TAG" \
      https://github.com/ollama/ollama.git
  else
    (cd ollama && git fetch --depth=1 origin "$OLLAMA_TAG" \
                && git reset --hard "FETCH_HEAD")
  fi
  cd ollama
  CGO_LDFLAGS="-lvulkan" go build -tags vulkan -trimpath -o /usr/local/bin/ollama . \
    || { echo "  Vulkan-Ollama build failed — falling back to CPU build"; return 1; }
  echo "  Vulkan-Ollama installed at /usr/local/bin/ollama"
  cd "$REPO_DIR"
}

build_vulkan_whisper() {
  # whisper.cpp with Vulkan backend. ~5 min on Pi 5.
  # R30#3 — pin to a release tag (see Ollama for rationale).
  # R31#1 — same env-var pin pattern as Ollama; verify upstream first.
  local WHISPER_TAG="${OKAE_WHISPER_CPP_TAG:-}"
  if [ -x /usr/local/bin/whisper-cli ] && \
     /usr/local/bin/whisper-cli --help 2>&1 | grep -qi "vulkan"; then
    echo "  whisper-cli (Vulkan) already installed, skipping."
    return 0
  fi
  if [ -z "$WHISPER_TAG" ]; then
    echo "  Skipping Vulkan-whisper.cpp build: OKAE_WHISPER_CPP_TAG env var not set."
    echo "  To enable: pick a tag from https://github.com/ggerganov/whisper.cpp/releases,"
    echo "  then re-run with OKAE_WHISPER_CPP_TAG=vX.Y.Z. CPU faster-whisper still works."
    return 0
  fi
  if ! verify_git_tag https://github.com/ggerganov/whisper.cpp.git "$WHISPER_TAG"; then
    echo "  Skipping Vulkan-whisper.cpp build (tag verify failed); CPU faster-whisper will be used."
    return 0
  fi
  step "Building whisper.cpp with Vulkan backend (one-time, ~5 min) [tag $WHISPER_TAG]"
  local build_dir=/var/cache/okae-build
  cd "$build_dir"
  if [ ! -d whisper.cpp ]; then
    git clone --depth=1 --branch "$WHISPER_TAG" \
      https://github.com/ggerganov/whisper.cpp.git
  else
    (cd whisper.cpp && git fetch --depth=1 origin "$WHISPER_TAG" \
                    && git reset --hard "FETCH_HEAD")
  fi
  cd whisper.cpp
  cmake -B build -DGGML_VULKAN=ON -DCMAKE_BUILD_TYPE=Release \
    || { echo "  whisper.cpp Vulkan build failed; CPU faster-whisper will be used."; return 1; }
  cmake --build build -j"$(nproc)"
  install -m 0755 build/bin/whisper-cli /usr/local/bin/whisper-cli
  install -m 0755 build/bin/whisper-server /usr/local/bin/whisper-server 2>/dev/null || true
  # Pull the tiny model for offline ASR.
  local models_dir=/var/lib/okae/whisper-models
  mkdir -p "$models_dir"
  if [ ! -f "$models_dir/ggml-tiny.bin" ]; then
    bash models/download-ggml-model.sh tiny
    install -m 0644 models/ggml-tiny.bin "$models_dir/"
  fi
  cd "$REPO_DIR"
}

# Try Vulkan path first. If anything fails, fall through to stock CPU Ollama.
VULKAN_OK=0
if [ "$WANT_VULKAN" = "1" ]; then
  if vulkaninfo --summary 2>/dev/null | grep -q "deviceName"; then
    if build_vulkan_ollama && build_vulkan_whisper; then
      VULKAN_OK=1
      mkdir -p /etc/okae
      cat > /etc/okae/voice.env <<EOF
# Generated by deploy/pi/setup.sh — Vulkan stack detected
OKAE_WHISPER_CLI=/usr/local/bin/whisper-cli
OKAE_WHISPER_MODEL=/var/lib/okae/whisper-models/ggml-tiny.bin
OKAE_WHISPER_VULKAN=1
EOF
      echo "  GPU acceleration enabled (Mesa Vulkan v3dv)."
    fi
  else
    echo "  Vulkan not available on this device. Falling back to CPU."
  fi
fi

# CPU fallback: install stock Ollama if we don't already have one on PATH.
# The stock installer drops its own /etc/systemd/system/ollama.service.
if [ "$VULKAN_OK" = "0" ] && ! command -v ollama >/dev/null; then
  step "Installing stock CPU Ollama"
  curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION="$OKAE_OLLAMA_VERSION" sh
  # Nothing on this CPU-only path can load the GPU runtimes.
  rm -rf /usr/local/lib/ollama/cuda_v12 /usr/local/lib/ollama/cuda_v13 \
         /usr/local/lib/ollama/vulkan /usr/local/lib/ollama/rocm
fi

# v4.2.5 audit Deploy#6 — the from-source Vulkan Ollama build at
# build_vulkan_ollama() drops a binary at /usr/local/bin/ollama but
# does NOT install a systemd unit. Without one, `systemctl enable
# --now ollama` below silently fails (|| true), edtech-tutor.service's
# `After=ollama.service` waits for nothing, then issues HTTP calls
# to localhost:11434 which is also nothing. Drop a unit if missing.
if [ ! -f /etc/systemd/system/ollama.service ] && \
   [ ! -f /usr/lib/systemd/system/ollama.service ]; then
  step "Installing ollama.service systemd unit (Vulkan-built path)"
  if ! id ollama >/dev/null 2>&1; then
    useradd -r -s /usr/sbin/nologin -d /var/lib/ollama -m ollama || true
  fi
  cat > /etc/systemd/system/ollama.service <<'OLLAMA_UNIT'
[Unit]
Description=Ollama LLM runtime (OKAE-managed)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/local/bin/ollama serve
User=ollama
Group=ollama
Restart=on-failure
RestartSec=3
Environment="HOME=/var/lib/ollama"
Environment="OLLAMA_MODELS=/var/lib/ollama/models"

[Install]
WantedBy=multi-user.target
OLLAMA_UNIT
  systemctl daemon-reload
fi

# v4.3 — pin the Ollama runtime via a systemd drop-in (Tech Spec §8.6). Applies
# on TOP of whichever base ollama.service is active — the stock CPU unit dropped
# by the curl installer OR the OKAE Vulkan unit above — so the context window
# and KV-cache settings are deterministic in every deploy path instead of
# inheriting Ollama's build defaults. OLLAMA_CONTEXT_LENGTH here is the SERVER
# default; app/services/llm.py ALSO sends a matching per-request num_ctx
# (app.config.OLLAMA_NUM_CTX). Keep the two equal — the Pi 5 profile is 4096 for
# the edition's OLLAMA_NUM_CTX (4096 on every edition; Tech Spec 8.6) — or Ollama reloads the model
# to a different window and drops the prewarmed prefix cache on the first real
# turn. (OLLAMA_VULKAN is intentionally NOT set here so the Vulkan-build path
# above keeps control of GPU offload.)
install -d -m 0755 /etc/systemd/system/ollama.service.d
# The context window and the number of loaded models come from the edition (both 4096; C2 keeps
# two models loaded: the textbook model and the quick-answer 2B).
cat > /etc/systemd/system/ollama.service.d/override.conf <<OLLAMA_OVERRIDE
# Generated by deploy/pi/setup.sh — Edition ${OKAE_EDITION} (editions/, Tech Spec §8.6).
[Service]
Environment=OLLAMA_CONTEXT_LENGTH=${OKAE_ED_CTX}
# -1 = pin the model resident all school day so the first student back after
# recess/lunch never pays the ~180-390s cold reload (measured). Kept equal to
# the app-side OLLAMA_KEEP_ALIVE in tutor.env; the app's mem-pressure evictor
# is the safety valve. MAX_LOADED_MODELS is the edition's model count.
Environment=OLLAMA_KEEP_ALIVE=-1
Environment=OLLAMA_NUM_PARALLEL=1
Environment=OLLAMA_MAX_LOADED_MODELS=${OKAE_ED_NMODELS}
Environment=OLLAMA_FLASH_ATTENTION=1
Environment=OLLAMA_KV_CACHE_TYPE=q8_0
Environment=OLLAMA_NUM_THREAD=4
OLLAMA_OVERRIDE
if [ "$VULKAN_OK" = "0" ]; then
  echo 'Environment=OLLAMA_VULKAN=0' >> /etc/systemd/system/ollama.service.d/override.conf
fi
# Keep the resident model in physical RAM. OLLAMA_KEEP_ALIVE=-1 stops Ollama
# unloading the model but not the kernel reclaiming its pages: after ~9 h of
# uptime 511 MB of the runner had been pushed to swap. MemoryMin is a hard
# reclaim floor; 2G covers the 1.7 GB runner + KV cache with headroom.
cat > /etc/systemd/system/ollama.service.d/memory.conf <<'OLLAMA_MEMORY'
[Service]
MemoryMin=2G
MemoryLow=2200M
OLLAMA_MEMORY
cat > /etc/sysctl.d/99-okae-low-swap.conf <<'OKAE_SYSCTL'
vm.swappiness=1
vm.vfs_cache_pressure=50
OKAE_SYSCTL
sysctl --system >/dev/null 2>&1 || true
systemctl daemon-reload

systemctl enable --now ollama || true
sleep 3

# The edition decides the model(s): scripts/edition.py --models (C1 granite4.2:3b, about 2.2 GB;
# C2 gemma4:e4b-it-q4_K_M, about 6.6 GB, plus granite3.3:2b for quick answers).
while IFS= read -r _model; do
  [ -n "$_model" ] || continue
  if ! ollama list | awk '{print $1}' | grep -qxF "$_model"; then
    step "Pulling $_model for Edition $OKAE_EDITION (the first download takes several minutes)"
    ollama pull "$_model"
  fi
done <<OKAE_MODELS
$OKAE_ED_MODELS
OKAE_MODELS
# v4.3 vision: granite3.2-vision:2b — IBM Granite Vision, Apache-2.0, US-built.
# Handles homework-photo turns; re-benchmark via scripts/vision_benchmark.py
# before any production deviation from this default.
# Gated: the Pi 5 profile ships OKAE_VISION=0, so skip the ~1.8 GB pull unless
# vision is asked for with OKAE_VISION=1 in the environment. tutor.env is not
# in scope here, so the default must match the profile or every clean install
# pulls a model it never loads.
if [ "${NO_VISION:-0}" = "1" ] || [ "${OKAE_VISION:-0}" != "1" ]; then
  # Only OKAE_VISION=1 loads the vision model. The Pi's mode (OKAE_VISION=ocr) reads photos with Tesseract.
  echo "  Skipping vision model (opt in with OKAE_VISION=1)."
elif ! ollama list | grep -q "^granite3.2-vision:2b"; then
  step "Pulling granite3.2-vision:2b (~1.8 GB) — vision model for homework photo grading"
  ollama pull granite3.2-vision:2b
fi
# Optional higher-quality model for big-RAM classroom hosts (NOT the Pi 5
# profile — the 8B is too slow on Pi per Tech Spec §8.2.2). Uncomment to pull,
# and set OLLAMA_MODEL=granite3.3:8b in /etc/okae/tutor.env:
# if ! ollama list | grep -q "^granite3.3:8b"; then
#   step "Pulling granite3.3:8b (~4.9 GB) — higher-quality reference (big-RAM hosts)"
#   ollama pull granite3.3:8b
# fi

# ---- 3. Python venv + deps ----------------------------------------------

step "Setting up Python virtualenv"
cd "$REPO_DIR"
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
# Read-aloud is an optional GPL add-on. On by default; OKAE_TTS=0 leaves it out.
if [ "${OKAE_TTS:-1}" != "0" ]; then .venv/bin/pip install -r requirements-voice.txt; fi
# libzim has no manylinux wheel for ARM64; build against system lib.
# v4.2.5 round-29 audit R29#2 LOW — `|| true` USED to swallow ALL
# pip errors here, including "missing build deps" failures. The
# deployer never saw the failure; later, if a teacher ingested a
# ZIM file, vision/library code path failed with an obscure
# `ModuleNotFoundError: libzim`. Now we tee the result and log a
# clear WARNING ONLY at the end (still non-fatal — most deployments
# never use ZIM, and the apt-installed `libzim-dev` headers are
# the primary system-side install). If the deployer cares about
# ZIM, they see the warning and re-run with verbose output.
if ! .venv/bin/pip install libzim 2>/tmp/okae-libzim-install.log; then
  echo "  WARNING: libzim Python binding failed to build (pip output in"
  echo "           /tmp/okae-libzim-install.log). The kit will still"
  echo "           install — but ZIM-format curriculum ingest is disabled"
  echo "           until libzim builds. If you don't plan to ingest ZIM"
  echo "           files (PDFs work fine without libzim), ignore this."
  echo "           To retry later:"
  echo "             cd $REPO_DIR && .venv/bin/pip install libzim -v"
fi

# ---- 3.5. Published Curriculum Pack (RAG baked in) ----------------------
#
# OKAE ships with a pre-built ChromaDB embedding store so the tutor is
# ready to teach the moment the Pi finishes installing. NO INGEST STEP
# IS REQUIRED on a default install. The pack is sourced in three ways, in priority
# order:
#
#   a. data/chroma/chroma.sqlite3 already exists with non-zero size
#      (e.g. the Pi was flashed from a pre-loaded SD-card image, or this
#      is a re-run of setup.sh) -> skip bootstrap entirely.
#   b. $OKAE_DATA_PACK_DIR points to a directory containing the chunked
#      pack files + manifest.json -> reassemble + verify + extract.
#   c. $OKAE_GH_TOKEN + $OKAE_DATA_RELEASE_TAG are set -> gh release
#      download from the private repo, reassemble + verify + extract.
#   d. None of the above -> emit a clear error and exit non-zero so the
#      operator knows to re-run with one of the three channels above.
#
# The pack is built once on the creator's machine via
# scripts/build_published_pack.sh; do NOT regenerate it from this script.

if [ -s "data/chroma/chroma.sqlite3" ]; then
  step "Curriculum pack already present (data/chroma populated), skipping bootstrap"
elif [ -n "${OKAE_DATA_PACK_DIR:-}" ] && [ -d "${OKAE_DATA_PACK_DIR}" ]; then
  step "Extracting curriculum pack from ${OKAE_DATA_PACK_DIR}"
  mkdir -p data
  pack_dir="${OKAE_DATA_PACK_DIR%/}"
  if [ ! -f "$pack_dir/manifest.json" ]; then
    echo "ERROR: $pack_dir/manifest.json missing."
    echo "       The pack directory must contain manifest.json + SHA256SUMS"
    echo "       + the okae-data-pack-*.tar.zst.part* chunks."
    exit 1
  fi
  # Verify chunk hashes before reassembly.
  ( cd "$pack_dir" && shasum -a 256 -c SHA256SUMS ) \
    || { echo "ERROR: chunk SHA-256 verification failed."; exit 1; }
  # Reassemble + extract in a single stream (no intermediate 5 GB file).
  expected_whole=$(python3 -c "import json; print(json.load(open('$pack_dir/manifest.json'))['whole_pack_sha256'])")
  cat "$pack_dir"/okae-data-pack-*.tar.zst.part* \
    | tee >(shasum -a 256 > /tmp/.okae-pack-actual-sha) \
    | zstd -d \
    | tar -x
  actual_whole=$(awk '{print $1}' /tmp/.okae-pack-actual-sha)
  if [ "$actual_whole" != "$expected_whole" ]; then
    echo "ERROR: whole-pack SHA-256 mismatch (expected $expected_whole, got $actual_whole)."
    exit 1
  fi
  echo "    Curriculum pack extracted and verified."
elif [ -n "${OKAE_GH_TOKEN:-}" ] && [ -n "${OKAE_DATA_RELEASE_TAG:-}" ]; then
  step "Downloading curriculum pack from private GitHub Release ${OKAE_DATA_RELEASE_TAG}"
  if ! command -v gh >/dev/null 2>&1; then
    echo "ERROR: 'gh' CLI not installed. Install with: sudo apt install gh"
    exit 1
  fi
  tmp_pack="$(mktemp -d -t okae-pack-XXXXXX)"
  ( cd "$tmp_pack" && \
    GH_TOKEN="$OKAE_GH_TOKEN" gh release download "$OKAE_DATA_RELEASE_TAG" \
        --repo "${OKAE_REPO:-bharathsrivats/okae}" \
        --pattern "okae-data-pack-*.tar.zst.part*" \
        --pattern "manifest.json" \
        --pattern "SHA256SUMS" ) \
    || { echo "ERROR: gh release download failed."; rm -rf "$tmp_pack"; exit 1; }
  # Recurse into the local-pack branch with the temp dir as the source.
  OKAE_DATA_PACK_DIR="$tmp_pack" bash "$0" "$@"
  exit $?
else
  # No pack on this machine: install with an empty library, no flag needed. The tutor runs and
  # answers from general knowledge, with no citations, until a library is added. (OKAE_EMPTY_LIBRARY=1, the
  # old way to ask for this, is still accepted and changes nothing.)
  mkdir -p data
  if [ "$OKAE_ED_LIBRARY" = "open" ]; then
    step "Edition $OKAE_EDITION: starting with an empty open library"
    cat <<OKAE_LIBRARY_NOTE
    Edition $OKAE_EDITION is meant for openly licensed content only (Simple English Wikipedia and
    Wiktionary through Kiwix, Project Gutenberg, OpenStax CC BY). This installer downloads no
    ready-made open library. To fill it, follow docs/BYO_CURRICULUM.md on a laptop
    (scripts/ingest_zim.py for Kiwix files, scripts/fetch_extras.py --pack gutenberg), then re-run
    with the pack you built:  sudo OKAE_DATA_PACK_DIR=/path/to/pack bash deploy/pi/setup.sh
OKAE_LIBRARY_NOTE
  else
    step "Edition $OKAE_EDITION: no curriculum pack given, starting with an empty library"
    cat <<OKAE_LIBRARY_NOTE
    This project distributes no textbooks. Edition $OKAE_EDITION is designed around a full
    curriculum library, which you build from content you have the rights to, or license:
    docs/BYO_CURRICULUM.md. When you have a pack, re-run:
      sudo OKAE_DATA_PACK_DIR=/path/to/pack bash deploy/pi/setup.sh
    Until then the tutor answers from general knowledge, with no citations.
OKAE_LIBRARY_NOTE
  fi
fi

# ---- 4. Piper voice ------------------------------------------------------
#
# If the curriculum pack contains the voice (it does in the published
# pack), this is a no-op. Kept as a fallback so a deployer who chose to
# build their own pack without the voice still gets a working tutor.

if [ ! -f "data/voices/en_US-amy-low.onnx" ]; then
  step "Downloading Piper voice"
  bash scripts/download_voice.sh
fi

# Spanish-speaking classrooms (OKAE_REGION=guatemala): the Spanish read-aloud voice.
# The matching tutor.env settings are written further down, after tutor.env exists.
case "$(printf '%s' "${OKAE_REGION:-}" | tr 'A-Z' 'a-z')" in
  guatemala|gt|es|spanish)
    step "Downloading the Spanish read-aloud voice"
    bash scripts/download_voice_es.sh
    # Spanish worksheets in camera mode: read with the Spanish model, not English alone
    # (English-only turned "¿Cuál es mayor, 2/3 o 3/5?" into "gcudl es mayor, 2/30 3/Sf").
    # Without it the camera still works on the English model. ~15 MB.
    step "Installing the Spanish text-recognition data (camera mode)"
    apt install -y --no-install-recommends tesseract-ocr-spa \
      || echo "WARNING: tesseract-ocr-spa could not be installed; camera mode will read Spanish worksheets with the English model" ;;
esac

# faster-whisper ASR models — prefetch into the REPO-LOCAL HF hub, which is
# the cache the systemd unit points at (HF_HUB_CACHE=$REPO/hub) and the one
# build_image.sh ships inside the golden master. Without this, a no-internet
# clone's first mic tap tries an HF download under HF_HUB_OFFLINE=1 and the
# mic button dead-ends with "Transcription failed" (fleet audit P0).
# `base` is the shipped default (accented children's speech); `tiny` rides
# along as the documented low-RAM fallback. ~220 MB total, one-time.
if [ ! -d "hub/models--Systran--faster-whisper-base" ]; then
  step "Prefetching faster-whisper ASR models (base + tiny, ~220 MB)"
  sudo -u "$OKAE_USER" env HF_HUB_CACHE="$REPO_DIR/hub" HF_HUB_OFFLINE=0 \
    "$REPO_DIR/.venv/bin/python" - <<'PYEOF'
from faster_whisper import WhisperModel
for name in ("base", "tiny"):
    WhisperModel(name, device="cpu", compute_type="int8")
    print(f"cached: faster-whisper-{name}")
PYEOF
fi

# Embedding model, same cache and same reason: under HF_HUB_OFFLINE=1 a missing
# copy means every grounded question fails, not just the mic.
if [ ! -d "hub/models--BAAI--bge-small-en-v1.5" ]; then
  step "Prefetching the embedding model (BAAI/bge-small-en-v1.5)"
  sudo -u "$OKAE_USER" env HF_HUB_CACHE="$REPO_DIR/hub" HF_HUB_OFFLINE=0 \
    "$REPO_DIR/.venv/bin/python" - <<'PYEOF'
from sentence_transformers import SentenceTransformer
SentenceTransformer("BAAI/bge-small-en-v1.5", device="cpu")
print("cached: bge-small-en-v1.5")
PYEOF
fi

# New, empty libraries use this one (IBM, Apache 2.0).
if [ ! -d "hub/models--ibm-granite--granite-embedding-30m-english" ]; then
  step "Prefetching the embedding model (ibm-granite/granite-embedding-30m-english)"
  sudo -u "$OKAE_USER" env HF_HUB_CACHE="$REPO_DIR/hub" HF_HUB_OFFLINE=0 \
    "$REPO_DIR/.venv/bin/python" - <<'PYEOF'
from sentence_transformers import SentenceTransformer
SentenceTransformer("ibm-granite/granite-embedding-30m-english", device="cpu")
print("cached: granite-embedding-30m-english")
PYEOF
fi

# ---- 5. database init ----------------------------------------------------

# No database is created here. Run as root, this made a plaintext, root-owned
# tutor.db before the encryption key existed, and the app (running as the install
# user, with the key) could not open it. okae-firstboot now seeds an encrypted
# database as the app user on first start, and the app creates any missing tables.
step "Database"
echo "  Created on first start by okae-firstboot (encrypted, owned by $OKAE_USER)."

# ---- 6. systemd units ---------------------------------------------------

step "Installing systemd units"
install -m 0644 "$DEPLOY_DIR/systemd/edtech-tutor.service" /etc/systemd/system/
install -m 0644 "$DEPLOY_DIR/systemd/edtech-hotspot.service" /etc/systemd/system/

# Cap the journal so a months-long offline pilot can't fill the SD card with
# logs (the security doc claimed this cap but nothing set it — fleet audit P2).
# 200 MB persistent ceiling + per-file limits; also spares SD write wear.
install -d -m 0755 /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/10-okae.conf <<'JOURNALD'
# Generated by deploy/pi/setup.sh — bound journal growth on an offline appliance.
[Journal]
SystemMaxUse=200M
SystemMaxFileSize=50M
MaxRetentionSec=2week
JOURNALD
systemctl restart systemd-journald 2>/dev/null || true

# First-boot per-device provisioning — critical for the golden-master/fleet
# model. build_image.sh ships the redistributable image with NO db.key and NO
# tutor.db; this oneshot regenerates a UNIQUE encryption key + a fresh seed
# state on the first boot of each clone, so no two devices share a key or
# student data. Ordered Before=edtech-tutor so the app never opens the DB
# before it exists. Idempotent + sentinel-gated (no-op on a device that
# already has a key/DB, e.g. this master).
if [ -f "$DEPLOY_DIR/systemd/okae-firstboot.service" ]; then
  install -m 0755 "$DEPLOY_DIR/okae-firstboot.sh" /usr/local/bin/okae-firstboot
  install -m 0644 "$DEPLOY_DIR/systemd/okae-firstboot.service" /etc/systemd/system/
  # The script guesses a few fixed install paths; tell it the real one so any
  # Imager-chosen username works. A wrong guess fails first boot, and the tutor
  # Requires= it, so the app would never start.
  install -d -m 0755 /etc/systemd/system/okae-firstboot.service.d
  printf '[Service]\nEnvironment=OKAE_REPO_DIR=%s\n' "$REPO_DIR" \
    > /etc/systemd/system/okae-firstboot.service.d/repo.conf
  systemctl enable okae-firstboot.service 2>/dev/null || true
  echo "  → first-boot provisioning installed (per-device key + seed on clones)"
fi

# CPU governor pin (fresh-eyes audit P1) — this unit existed ONLY on the dev
# device, hand-installed and never captured here. A fleet clone therefore ran
# the default ondemand governor, which under sustained inference has been
# observed to stall at 1.6 GHz instead of 2.4 — every clone measurably slower
# than the device the benchmarks were taken on, for no reason anyone could
# see. Same class of bug as the fan-curve unit above.
if [ -f "$DEPLOY_DIR/systemd/cpu-performance.service" ]; then
  install -m 0755 "$DEPLOY_DIR/okae-cpu-performance.sh" /usr/local/sbin/okae-cpu-performance.sh
  install -m 0644 "$DEPLOY_DIR/systemd/cpu-performance.service" /etc/systemd/system/
  systemctl enable --now cpu-performance.service 2>/dev/null || true
  echo "  → CPU governor pinned to performance (matches the benchmarked config)"
fi
# Aggressive fan curve (full ramp by ~68C) — the cooling-optimized trip points
# that keep the SoC off the 85C throttle under sustained inference. Previously
# this unit existed in the repo but was never installed/enabled, so every Pi
# silently ran the stock conservative curve.
install -m 0644 "$DEPLOY_DIR/systemd/okae-fan-curve.service" /etc/systemd/system/

# HDMI kiosk — plug a TV/monitor + USB keyboard straight into the Pi and the
# tutor comes up full-screen with no desktop. Pi OS Lite ships no display
# server and no browser, so this installs cage (a tiny Wayland kiosk
# compositor) + chromium and a unit that waits for the app then takes the
# screen. Harmless on a headless unit: no display, no compositor, and the unit
# only rechecks periodically (RestartSec in okae-kiosk.service).
if [ -f "$DEPLOY_DIR/systemd/okae-kiosk.service" ]; then
  install -m 0755 "$DEPLOY_DIR/okae-kiosk-start" /usr/local/bin/okae-kiosk-start
  sed -e "s|^User=.*|User=$OKAE_USER|" "$DEPLOY_DIR/systemd/okae-kiosk.service" \
    > /etc/systemd/system/okae-kiosk.service
  chmod 0644 /etc/systemd/system/okae-kiosk.service
  usermod -aG video,input,render,tty "$OKAE_USER" 2>/dev/null || true
  systemctl enable okae-kiosk.service 2>/dev/null || true
  # Two stations from one box (optional, off by default): the helper, its sway configuration and the
  # one-command mode switch. Nothing changes until `okae-kiosk-mode dual` is run with two screens
  # attached; it also needs the sway package (`apt-get install sway`), which is not installed here.
  if [ -f "$DEPLOY_DIR/okae_kiosk_dual.py" ]; then
    install -m 0755 "$DEPLOY_DIR/okae_kiosk_dual.py" /usr/local/bin/okae-kiosk-dual
    install -m 0755 "$DEPLOY_DIR/okae-kiosk-mode" /usr/local/bin/okae-kiosk-mode
    install -d -m 0755 /etc/okae   # first install: nothing has created it yet
    install -m 0644 "$DEPLOY_DIR/okae-kiosk-sway.conf" /etc/okae/kiosk-sway.conf
    install -m 0755 "$DEPLOY_DIR/okae_demo.py" /usr/local/bin/okae-demo
    install -m 0755 "$DEPLOY_DIR/okae_hotspot_test.py" /usr/local/bin/okae-hotspot-test
  fi
  # A desktop image (not Pi OS Lite) starts its own desktop on the same screen, and the desktop wins.
  if systemctl is-enabled display-manager.service >/dev/null 2>&1; then
    echo "  ! This image starts a desktop (display manager enabled). With a screen attached the desktop"
    echo "    shows instead of the tutor. To give the screen to the tutor: sudo systemctl disable --now display-manager"
  fi
  # Chromium kiosk lockdown (red-team audit P0). The HDMI port implies a USB
  # keyboard, and without a managed-policy file a child presses F12, opens
  # DevTools, and uses Sources → Filesystem to read /etc/okae/db.key as the
  # app user — which defeats the entire at-rest encryption story. --kiosk
  # alone does NOT disable DevTools.
  if [ -d "$DEPLOY_DIR/chromium-policies" ]; then
    for pdir in /etc/chromium/policies/managed /etc/chromium-browser/policies/managed; do
      mkdir -p "$pdir"
      install -m 0644 "$DEPLOY_DIR/chromium-policies/okae-kiosk.json" "$pdir/okae-kiosk.json"
    done
    echo "  → kiosk lockdown policy installed (DevTools + file:// disabled)"
  fi
  echo "  → HDMI kiosk installed (full-screen tutor on an attached display)"
fi

# --- Clock: no RTC on a Pi 5, and no internet to ask NTP ------------------
# Enterprise audit: nothing in the deploy path set a timezone or preserved the
# clock across power cuts. Two real consequences: (1) a teacher's access window
# ("16:00-18:00") is evaluated in LOCAL time, so on a UTC-defaulted image the
# child is locked out during their lesson and allowed at night; (2) after a
# power-yank the Pi boots with a stale clock, so spaced-repetition reviews stop
# coming due and "messages in the last 24h" reads zero for an active class.
#
# fake-hwclock persists the time across reboots (accurate to the last save,
# which is far better than 1970). OKAE_TZ lets the deployer set the school's
# zone; we default to the host's current setting rather than guessing.
if ! dpkg -s fake-hwclock >/dev/null 2>&1; then
  apt install -y --no-install-recommends fake-hwclock || true
fi
systemctl enable fake-hwclock 2>/dev/null || true
# Save the clock hourly so an unclean shutdown loses at most an hour.
mkdir -p /etc/systemd/system/fake-hwclock-save.timer.d
cat > /etc/cron.hourly/okae-hwclock-save <<'HWC'
#!/bin/sh
/sbin/fake-hwclock save 2>/dev/null || true
HWC
chmod 0755 /etc/cron.hourly/okae-hwclock-save
if [ -n "${OKAE_TZ:-}" ]; then
  timedatectl set-timezone "$OKAE_TZ" 2>/dev/null \
    && echo "  → timezone set to $OKAE_TZ"
else
  echo "  → timezone left as $(timedatectl show -p Timezone --value 2>/dev/null || echo unknown)"
  echo "    Set the school's zone with:  OKAE_TZ=Africa/Kampala sudo -E bash deploy/pi/setup.sh"
  echo "    (access windows and daily stats are evaluated in LOCAL time)"
fi

# Weekly encrypted backup. Without this the device has NO recovery path: the
# only way to ship a fix to an offline fleet is a re-flash, which destroys a
# year of student work. The passphrase is generated per-device and printed on
# the same credentials card as the Wi-Fi and teacher passwords, because a
# backup nobody can decrypt is not a backup.
if [ -f "$DEPLOY_DIR/systemd/okae-backup.service" ]; then
  if [ ! -s /etc/okae/backup.passphrase ]; then
    mkdir -p /etc/okae
    openssl rand -base64 48 | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9' | cut -c1-20 \
      > /etc/okae/backup.passphrase
    chmod 600 /etc/okae/backup.passphrase
    chown "$OKAE_USER":"$OKAE_USER" /etc/okae/backup.passphrase 2>/dev/null || true
  fi
  sed -e "s|@@REPO@@|$REPO_DIR|g" -e "s|@@USER@@|$OKAE_USER|g" \
    "$DEPLOY_DIR/systemd/okae-backup.service" > /etc/systemd/system/okae-backup.service
  install -m 0644 "$DEPLOY_DIR/systemd/okae-backup.timer" /etc/systemd/system/okae-backup.timer
  chmod 0644 /etc/systemd/system/okae-backup.service
  systemctl enable okae-backup.timer 2>/dev/null || true
  echo "  → weekly encrypted backup enabled (passphrase in /etc/okae/backup.passphrase)"
fi

# Substitute the repo path AND the owning user into the unit at install time.
# The unit ships with User=/Group= placeholders because Raspberry Pi Imager
# lets the operator pick ANY first-user name (not just 'pi'); a hardcoded
# 'pi' makes the service run as — or fail to find — the wrong account on any
# non-'pi' master (fleet audit P1).
sed -i "s|@@REPO@@|$REPO_DIR|g; s|^User=.*|User=$OKAE_USER|; s|^Group=.*|Group=$OKAE_GROUP|" \
  /etc/systemd/system/edtech-tutor.service

# The unit's ReadWritePaths must exist before it starts, or systemd refuses it (status 226/NAMESPACE).
# logs/ is not in git, so a fresh clone does not have it.
install -d -o "$OKAE_USER" -g "$OKAE_GROUP" \
  "$REPO_DIR/data" "$REPO_DIR/logs" "$REPO_DIR/curriculum" "$REPO_DIR/curriculum/uploads"

# ---- 7. Wi-Fi hotspot (hostapd + dnsmasq) -------------------------------
if [ "$OKAE_DEV_BOX" != "1" ]; then

# v4.2.5 audit Deploy#10 — interactive WPA2 password prompt. Pre-fix the
# Wi-Fi was open by default and the only warning lived in the README.
# A 40-student classroom AP that any phone in the building can join is
# both a privacy issue (anyone can sniff) and a load issue (random
# devices auth onto the LAN). If the deployer skips, we still ship open
# but print a clear "you skipped Wi-Fi auth" warning at the end.
WIFI_PASS=""
if [ -t 0 ] && [ -z "${OKAE_NONINTERACTIVE:-}" ]; then
  echo
  read -r -p "Set a Wi-Fi password for the 'AI-Tutor' AP? (auto-generated if you skip) [Y/n]: " WIFI_REPLY
  WIFI_REPLY="${WIFI_REPLY:-Y}"
  if [[ "$WIFI_REPLY" =~ ^[Yy] ]]; then
    while true; do
      read -r -s -p "  Wi-Fi password (8-63 chars, used by every student device): " WIFI_PASS
      echo
      if [ ${#WIFI_PASS} -ge 8 ] && [ ${#WIFI_PASS} -le 63 ]; then break; fi
      echo "  Must be 8-63 characters. Try again."
    done
  fi
fi
# v4.3 security (audit P0-1): NEVER ship an open AP. If no password was chosen
# (deployer skipped, or a non-interactive install), auto-generate a strong one
# and surface it in the closing banner. A classroom AP that broadcasts student
# PINs + session cookies in the clear is not an acceptable default.
WIFI_PASS_GENERATED=0
if [ -z "$WIFI_PASS" ]; then
  # A bounded source: reading /dev/urandom into `head` ends tr with SIGPIPE, which pipefail turns into an abort.
  WIFI_PASS="$(openssl rand -base64 96 | LC_ALL=C tr -dc 'A-Za-z0-9' | cut -c1-14)"
  WIFI_PASS_GENERATED=1
fi

step "Configuring Wi-Fi hotspot (SSID: AI-Tutor, IP: 192.168.4.1, WPA2)"
install -m 0644 "$DEPLOY_DIR/network/hostapd.conf" /etc/hostapd/hostapd.conf
install -m 0644 "$DEPLOY_DIR/network/dnsmasq.conf" /etc/dnsmasq.d/edtech-tutor.conf
# WPA2-PSK is ALWAYS enabled now (audit P0-1: no open-AP default). ap_isolate
# stops one student's device from reaching another's over the AP.
cat >> /etc/hostapd/hostapd.conf <<HOSTAPD_WPA

# v4.3 — WPA2-PSK (always on; passphrase set or auto-generated by setup.sh).
wpa=2
wpa_passphrase=${WIFI_PASS}
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
ap_isolate=1
HOSTAPD_WPA
chmod 600 /etc/hostapd/hostapd.conf   # contains the passphrase
# >>> wifi-country (tests/test_wifi_country.py runs this block)
# The hotspot must follow the radio rules of the country it is in; the base file says US.
# OKAE_WIFI_COUNTRY=XX overrides; OKAE_REGION=guatemala means GT.
_wifi_cc="${OKAE_WIFI_COUNTRY:-}"
if [ -z "$_wifi_cc" ]; then
  case "$(printf '%s' "${OKAE_REGION:-}" | tr 'A-Z' 'a-z')" in
    guatemala) _wifi_cc=GT ;;
  esac
fi
if printf '%s' "$_wifi_cc" | grep -Eq '^[A-Za-z]{2}$'; then
  _wifi_cc=$(printf '%s' "$_wifi_cc" | tr 'a-z' 'A-Z')
  sed -i.bak "s/^country_code=.*/country_code=${_wifi_cc}/" "${HOSTAPD_CONF:-/etc/hostapd/hostapd.conf}" && rm -f "${HOSTAPD_CONF:-/etc/hostapd/hostapd.conf}.bak"
  echo "  → Wi-Fi country: ${_wifi_cc}"
elif [ -n "$_wifi_cc" ]; then
  echo "  → WARN: OKAE_WIFI_COUNTRY='${_wifi_cc}' is not a two-letter country code; left as US"
fi
# <<< wifi-country
unset WIFI_PASS

# Tell hostapd where its config lives (Debian-ism).
if grep -q '^#DAEMON_CONF' /etc/default/hostapd 2>/dev/null; then
  sed -i 's|^#DAEMON_CONF=.*|DAEMON_CONF="/etc/hostapd/hostapd.conf"|' /etc/default/hostapd
fi
systemctl unmask hostapd || true

# Static IP on wlan0 for the AP.
# v4.2.5 round-15 audit R15#4 HIGH — Pi OS Bookworm uses NetworkManager,
# not ifupdown. The legacy `/etc/network/interfaces.d/` file is silently
# ignored, so wlan0 never gets the 192.168.4.1 address and hostapd
# fails to bind. We now write to BOTH, falling through whichever
# stack is active. We also tell NetworkManager to ignore wlan0 so
# our static IP isn't overwritten by NM's DHCP attempts.
if systemctl is-active --quiet NetworkManager 2>/dev/null; then
  echo "  NetworkManager detected — using nmcli static-IP profile."
  # Tell NM to leave wlan0 alone for non-AP traffic; we own it via hostapd.
  install -d -m 0755 /etc/NetworkManager/conf.d
  cat > /etc/NetworkManager/conf.d/99-edtech-tutor.conf <<'EOF'
[keyfile]
unmanaged-devices=interface-name:wlan0
EOF
  systemctl reload NetworkManager 2>/dev/null || systemctl restart NetworkManager
fi
# v4.2.5 round-16 audit R16#5 MED — only write the dormant-stack
# configs when the corresponding service is actually expected. Pre-fix
# we wrote NM keyfile + systemd-networkd unit + ifupdown file
# unconditionally; if a deployer later enables systemd-networkd OR
# `networking.service` (both possible via standard apt commands), two
# stacks claim wlan0 simultaneously and hostapd races the loser.
# Only drop the systemd-networkd file when systemd-networkd is the
# active stack (rare on Pi OS); only drop ifupdown when neither NM
# nor systemd-networkd is active.
if systemctl is-active --quiet systemd-networkd 2>/dev/null \
        && ! systemctl is-active --quiet NetworkManager 2>/dev/null; then
  install -d -m 0755 /etc/systemd/network
  cat > /etc/systemd/network/10-edtech-tutor.network <<'EOF'
[Match]
Name=wlan0
[Network]
Address=192.168.4.1/24
DHCP=no
EOF
elif ! systemctl is-active --quiet NetworkManager 2>/dev/null \
        && ! systemctl is-active --quiet systemd-networkd 2>/dev/null; then
  # Legacy ifupdown fallback — only when no other stack manages wlan0.
  cat > /etc/network/interfaces.d/edtech-tutor <<'EOF'
allow-hotplug wlan0
iface wlan0 inet static
    address 192.168.4.1
    netmask 255.255.255.0
EOF
fi
# Belt-and-suspenders: a oneshot service that asserts the address on
# every boot, idempotent, after hostapd starts. Survives any of the
# three networking stacks above being broken.
cat > /etc/systemd/system/edtech-tutor-ap-ip.service <<'EOF'
[Unit]
Description=OKAE — assert static IP on wlan0 for the AP
After=hostapd.service
Wants=hostapd.service

[Service]
Type=oneshot
ExecStart=/sbin/ip addr add 192.168.4.1/24 dev wlan0
ExecStartPost=/bin/true
RemainAfterExit=yes
# Re-run on transient failures (e.g. address already assigned) silently.
SuccessExitStatus=0 2

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable edtech-tutor-ap-ip.service 2>/dev/null || true
else
  echo "  Dev box: leaving wlan0 and the home network alone."
  systemctl disable --now hostapd dnsmasq 2>/dev/null || true
fi

# ---- 8. mDNS so phones can browse to tutor.local -------------------------

step "Enabling avahi for tutor.local"
systemctl enable --now avahi-daemon

# ---- 9. enable + start everything ---------------------------------------

# v4.2.5 audit Deploy#5 / ENT-15 — install env-file template at
# /etc/okae/tutor.env. The systemd unit reads this via EnvironmentFile=,
# so every OKAE_* runtime knob can be flipped without touching the unit
# itself. Idempotent: only writes the file the first time so the deployer's
# customisations survive subsequent setup.sh re-runs.
#
# v4.3 — tutor.env.example ships the published Pi 5 lean profile as ACTIVE
# settings (the lean prompt, the passage count and size, the generation caps and the thread caps;
# derivation in the Technical Specification; the values live in tutor.env.example, not here), so the
# verbatim install below is what tunes the Pi out of the box. Without them the
# app runs config.py's big-RAM defaults (NUM_PREDICT=2000, MAX_RAG_CHUNKS=24)
# and blows the §8.6.2 per-turn latency contract on the four-core SoC. If the
# example is ever reverted to all-commented, move those writes here instead.
install -d -m 0755 /etc/okae
if [ ! -f /etc/okae/tutor.env ]; then
  install -m 0640 -o root -g "$OKAE_GROUP" "$DEPLOY_DIR/tutor.env.example" /etc/okae/tutor.env
else
  # UPGRADE PATH. Previously this branch did nothing at all, so re-running
  # setup.sh on an existing device picked up new CODE but never the new
  # CONFIG. Every knob added after first install silently never arrived —
  # and on this project the knobs ARE the profile: retrieval width, the
  # per-turn token budget, and the feature gates that keep housekeeping LLM
  # calls off the single inference slot. A device could therefore run the
  # latest code with a months-old profile and none of the measured latency
  # work would apply to it.
  #
  # Additive merge only: append keys the operator does not have, NEVER
  # touch a value they already set. Their tuning is theirs; our job is to
  # stop new defaults from going missing.
  _added=0
  while IFS= read -r _line; do
    case "$_line" in
      ''|\#*) continue ;;                       # comments / blanks
      *=*) _key="${_line%%=*}" ;;
      *) continue ;;
    esac
    if ! grep -q "^[[:space:]]*${_key}=" /etc/okae/tutor.env; then
      if [ "$_added" -eq 0 ]; then
        printf '\n# --- added by setup.sh on %s (new defaults; edit freely) ---\n' \
          "$(date +%F)" >> /etc/okae/tutor.env
      fi
      printf '%s\n' "$_line" >> /etc/okae/tutor.env
      echo "  + new setting: $_key"
      _added=$((_added + 1))
    fi
  done < "$DEPLOY_DIR/tutor.env.example"
  if [ "$_added" -gt 0 ]; then
    echo "  → merged $_added new setting(s) into /etc/okae/tutor.env (existing values untouched)"
  else
    echo "  → /etc/okae/tutor.env already has every shipped setting"
  fi
fi

# Edition settings (section 0b decided whether to write them). Replaces only the edition's own keys;
# the file keeps its owner and mode. The choice is remembered for later re-runs.
if [ "$OKAE_ED_APPLY" = "1" ]; then
  python3 "$REPO_DIR/scripts/edition.py" --apply "$OKAE_EDITION" /etc/okae/tutor.env
  printf '%s\n' "$OKAE_EDITION" > /etc/okae/edition
  echo "  → Edition $OKAE_EDITION settings written to /etc/okae/tutor.env"
else
  echo "  → kept the settings in /etc/okae/tutor.env (Edition ${OKAE_EDITION}; give OKAE_EDITION to change it)"
fi

# v4.3.1 — at-rest encryption key (SQLCipher). Generate a per-device random
# 256-bit key once, stored OUTSIDE the data dir, owned by the app user, mode
# 600. With OKAE_DB_KEY_FILE set, tutor.db is created/opened encrypted (a fresh
# DB is born encrypted; an existing plaintext DB is converted by
# scripts/encrypt_db.py). Key-on-device / auto-boot model — pair with physical
# security (see Tech Spec "Data Governance"). Idempotent: never regenerates.
if [ ! -f /etc/okae/db.key ]; then
  printf "x'%s'" "$(openssl rand -hex 32)" > /etc/okae/db.key
  chown "$OKAE_USER:$OKAE_GROUP" /etc/okae/db.key
  chmod 600 /etc/okae/db.key
  echo "  → generated per-device DB encryption key at /etc/okae/db.key (mode 600)"
fi
if ! grep -q '^OKAE_DB_KEY_FILE=' /etc/okae/tutor.env; then
  echo 'OKAE_DB_KEY_FILE=/etc/okae/db.key' >> /etc/okae/tutor.env
fi

# v4.3 rev3 — brand override capture. If the deployer ran setup.sh with
# OKAE_BRAND=<id> in the environment (e.g. `sudo OKAE_BRAND=example bash
# deploy/pi/setup.sh`), persist it into /etc/okae/tutor.env so the brand
# survives reboots and worker restarts. Idempotent: replaces any prior
# OKAE_BRAND= line; no-op when the variable isn't set.
if [ -n "${OKAE_BRAND:-}" ]; then
  # Sanitize against shell-metacharacter injection — brand IDs are
  # restricted to lowercase alphanumerics + dash in app/services/branding.py
  SAFE_BRAND=$(printf '%s' "$OKAE_BRAND" | tr -cd 'a-z0-9-' | head -c 32)
  if [ -n "$SAFE_BRAND" ] && [ "$SAFE_BRAND" != "okae" ]; then
    sed -i '/^OKAE_BRAND=/d' /etc/okae/tutor.env
    echo "OKAE_BRAND=$SAFE_BRAND" >> /etc/okae/tutor.env
    echo "  → brand override persisted: OKAE_BRAND=$SAFE_BRAND"

    # v4.3 rev3 — generate brand-substituted copies of the published
    # documentation (Whitepaper, Tech Spec, Executive Brief, Privacy) into the
    # partner's docs_prefix folder. The about.html doc-card hrefs read
    # `brand.docs_prefix` from the context processor and will serve the
    # rendered branded copies. The source OKAE docs at app/static/docs/
    # remain untouched. The renderer uses only stdlib (json, re, shutil)
    # so we can call it with system python3 — no venv activation needed.
    step "Rendering $SAFE_BRAND-branded documentation"
    sudo -u "$OKAE_USER" python3 "$REPO_DIR/scripts/render_brand_docs.py" "$SAFE_BRAND" \
      || echo "  → WARN: brand-doc render failed; partner sees OKAE-branded docs on the about page"
  fi
fi

# Regional profile. OKAE_REGION=guatemala (e.g. `sudo OKAE_REGION=guatemala bash
# deploy/pi/setup.sh`): screens start in Spanish, and Spanish-speaking students get whole
# answers, quizzes and Today's Path in Spanish. Measured on Box 2 (2026-11-05): full-Spanish
# answers 5/5 vs 2/5 with the English-first default. Idempotent; replaces prior values.
case "$(printf '%s' "${OKAE_REGION:-}" | tr 'A-Z' 'a-z')" in
  guatemala|gt|es|spanish)
    _rp=$(grep -v -e '^OKAE_UI_LANG=' -e '^OKAE_AUTO_L1_MODE=' /etc/okae/tutor.env || true)
    printf '%s\n' "$_rp" > /etc/okae/tutor.env   # same file: owner and mode stay
    printf '%s\n' "# Regional profile: ${OKAE_REGION} ($(date +%F))" "OKAE_UI_LANG=es" "OKAE_AUTO_L1_MODE=full" >> /etc/okae/tutor.env
    echo "  → regional profile persisted: OKAE_UI_LANG=es, OKAE_AUTO_L1_MODE=full" ;;
  "") ;;
  *) echo "  → WARN: unknown OKAE_REGION='${OKAE_REGION}', ignored (known: guatemala)" ;;
esac

step "Closing network services the tutor does not use"
# rpcbind listens on every interface (port 111) and nothing here needs it; on a
# classroom Wi-Fi every device could probe it. Found open on a clean install.
systemctl disable --now rpcbind.service rpcbind.socket 2>/dev/null || true

step "Enabling systemd units"
systemctl daemon-reload
# Fan curve first, so the cooling trips are in place before any inference runs.
systemctl enable --now okae-fan-curve.service || true
systemctl enable --now edtech-tutor.service
if [ "$OKAE_DEV_BOX" != "1" ]; then
  systemctl enable --now edtech-hotspot.service
fi

# v4.2.5 audit Deploy#7 — boot smoke check. The pre-fix script printed a
# success banner unconditionally and the deployer had to phone-test to
# discover the service had crashed (e.g. on the v4.2.4 systemd hardening
# regression). Curl the /livez probe with a tight retry loop; surface
# `journalctl -u edtech-tutor -n 30` immediately if it never comes up.
step "Smoke-checking that edtech-tutor responds on :3000"
SMOKE_OK=0
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS --max-time 2 http://localhost:3000/livez >/dev/null 2>&1; then
    SMOKE_OK=1; break
  fi
  sleep 1
done
if [ "$SMOKE_OK" = "0" ]; then
  echo
  echo "============================================================"
  echo "  edtech-tutor.service did not respond on :3000 after 10s."
  echo "  Last 30 log lines:"
  echo "============================================================"
  journalctl -u edtech-tutor.service -n 30 --no-pager 2>&1 | head -40 || true
  echo "============================================================"
  echo "  After fixing the issue, re-run with:"
  echo "    sudo systemctl restart edtech-tutor && sudo journalctl -fu edtech-tutor"
  echo "============================================================"
  # Don't exit non-zero — the deployer can still complete teacher
  # creation below from the same prompt.
else
  step "Done. /livez OK; service is serving on http://localhost:3000"
  systemctl --no-pager status edtech-tutor.service | head -8 || true
fi

# v4.3: NO auto-admin. setup.sh used to prompt for teacher name + password
# inline; that path is removed in favour of the in-browser first-boot wizard.
# Rationale:
#   1. No "leftover demo credentials" risk if setup.sh runs unattended.
#   2. Real deployers (school IT, NGO field engineer) flash the SD image,
#      power on, hit http://tutor.local:3000 from a phone, and complete
#      the wizard in 30 seconds — no terminal required for first-boot.
#   3. The wizard self-locks after the first founder teacher is created,
#      so the GET /setup route 404s for everyone afterwards.
# CLI escape hatch — `scripts/create_admin.py` still works if the deployer
# wants a no-browser install (e.g. headless CI provisioning).
# Opened the app's way (the database is encrypted: plain sqlite3 cannot read it and always said NO), as the
# service user (nothing root-owned may appear in data/), and only if the file already exists (looking must
# never create a database).
HAS_ADMIN=NO
if [ -f "$REPO_DIR/data/tutor.db" ]; then
  HAS_ADMIN="$(cd "$REPO_DIR" && sudo -u "$OKAE_USER" env PYTHONPATH=. .venv/bin/python -c "
from app.models.database import standalone_db
try:
    with standalone_db() as c:
        n = c.execute(\"SELECT COUNT(*) FROM users WHERE role='admin'\").fetchone()[0]
    print('YES' if n > 0 else 'NO')
except Exception:
    print('NO')
" 2>/dev/null || echo NO)"
fi

if [ "$HAS_ADMIN" = "NO" ]; then
  step "First-boot setup will run in the browser"
  echo "============================================================"
  echo "  Open http://tutor.local:3000 (or http://192.168.4.1:3000)"
  echo "  on any phone / laptop on the AI-Tutor Wi-Fi network."
  echo
  echo "  A wizard there creates the founder teacher account and then"
  echo "  locks itself. From a phone or laptop it asks for this one-time"
  echo "  setup code (the kit's own screen does not need it):"
  echo
  # Read as the service user: the code file is private to it (mode 600).
  SETUP_CODE="$(cd "$REPO_DIR" && sudo -u "$OKAE_USER" env PYTHONPATH=. .venv/bin/python -m scripts.setup_token 2>/dev/null || true)"
  if [ -n "$SETUP_CODE" ]; then
    echo "      Setup code: $SETUP_CODE"
  else
    echo "      Setup code: run  cd $REPO_DIR && sudo -u $OKAE_USER env PYTHONPATH=. .venv/bin/python -m scripts.setup_token"
  fi
  echo
  echo "  CLI alternative (headless installs):"
  echo "    cd $REPO_DIR"
  echo "    printf 'YourPassword12' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin \"<name>\""
  echo "============================================================"
fi

# WIFI_PASS is unset once written, and this script runs under `set -u`: printing
# it here aborted the installer on its last line.
if [ "$OKAE_DEV_BOX" = "1" ]; then
  ACCESS_BLOCK="Dev box on the home network, no AP:
  URL:           http://$(hostname).local:3000"
else
  ACCESS_BLOCK="Access it from any device on this unit's own Wi-Fi:
  Wi-Fi name and password: the credentials card, /etc/okae/wifi-credentials.txt
  URL:           http://192.168.4.1:3000
  or:            http://tutor.local:3000   (not on stock Android — use the IP)"
fi

cat <<EOF

The Pi will now serve the AI Tutor on every reboot.

$ACCESS_BLOCK

Create a teacher account (teachers use full passwords ≥12 chars + letter + digit;
students use 4-digit PINs in the in-app picker). Pipe the password via stdin so
it never lands in `ps` or shell history:
  cd $REPO_DIR
  printf 'ChooseAStrongPass1' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Mrs. Patel"

Drop curriculum PDFs into:
  $REPO_DIR/curriculum/incoming/
then ingest:
  # OKAE_ALLOW_HF_DOWNLOAD=1 bypasses the offline-mode env vars set
  # by app/config.py for the duration of THIS one command, so
  # sentence-transformers can fetch the embedding model on first
  # ingest. After this completes, the model is cached at
  # ~/.cache/huggingface/ and the systemd unit (which inherits the
  # OFFLINE-by-default env from config.py) will reload from disk.
  # If you skip this step the kit STILL boots, but RAG/retrieval
  # will fail on the first chat turn until you do an offline-mode
  # pre-warm via `huggingface-cli download BAAI/bge-small-en-v1.5`
  # while disconnected.
  OKAE_ALLOW_HF_DOWNLOAD=1 PYTHONPATH=. .venv/bin/python scripts/ingest_curriculum.py curriculum/incoming/

To clone this fully-loaded Pi onto more SD cards, use the image builder — do
NOT raw-dd the card. A raw dd copies every PER-DEVICE secret (the SQLCipher
db.key, session secret, SSH host keys, Wi-Fi password, machine-id), so every
clone would share one encryption key and one Wi-Fi password. build_image.sh
strips all of that; okae-firstboot then regenerates a UNIQUE key, Wi-Fi
identity, and seed state on each clone's first boot:
  sudo bash deploy/pi/build_image.sh [flavor]
  # produces ~/okae-images/okae-<flavor>-<date>.img.xz — flash it with
  # Raspberry Pi Imager onto as many fresh cards as you need.
EOF
