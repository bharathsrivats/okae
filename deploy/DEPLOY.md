# OKAE Deploy: Pi 5 + GitHub release

**Both paths ship the same tarball. Both go through the same setup.sh on the Pi. The only difference is where the bits come from.**

| Path | Source of artifact | Time after artifact lands on Pi |
|------|-------------------|---------------------------------|
| **A. Local build** | from your dev machine via `scp` | ~10 min (apt + ollama pull) |
| **B. GitHub release** | from GitHub via `wget` (multi-part) + `cat` | ~10 min (apt + ollama pull) |

The two paths converge after the tarball is on the Pi. **There is no re-ingest step on the recipient side**, the curriculum index ships fully built inside the tarball.

The only difference is download time:
- **Path A** (local build → scp over LAN): ~5–15 min depending on tarball size and Wi-Fi
- **Path B** (GitHub → wget over WAN): bottlenecked by your internet only; on a 50 Mb/s connection a 5 GB artifact takes ~15 min; on 1 Gb/s it's ~1 min

---

## Path A: Local build → Pi flash (when you have the artifact on a dev machine)

### 1. Build the deploy artifact (one-shot, on your dev machine)

```bash
cd open-edtech-ai-kit
bash scripts/prepare_deploy_artifact.sh
```

Produces:
- `dist/okae-deploy-clean-<git-sha>.tar.zst`: the single-file artifact (zstd if available, else xz, else gz)
- `dist/release-<git-sha>/*.part-*`: same artifact split into ≤1.9 GB chunks for GitHub
- `dist/release-<git-sha>/MANIFEST.txt` + `SHA256SUMS`

The build script:
- VACUUM's chromadb before tarring (reclaims deletion freelist): **skipped automatically if free disk < chroma size**
- Bundles `data/chroma/` + `data/voices/` + bge-small embedding model
- Provably blanks `data/tutor.db` (asserts users=0, sessions=0, messages=0)
- Strips any leaked `data/session.secret`, `.env`, `logs/`

### 1b. Streaming mode (when your dev machine is tight on disk)

If `data/chroma/` is large and you can't fit `chroma × 2` on local disk, stream the tarball directly to the Pi over ssh:

```bash
bash scripts/prepare_deploy_artifact.sh \
   --stream-to USER@<pi-ip>:/home/USER/okae-deploy.tar.zst
```

No intermediate file lands on your dev machine. Then on the Pi: skip step 3 below, jump to step 4.

### 2. Flash a base Pi OS image to the SD card (one-time)

Raspberry Pi Imager → Raspberry Pi OS Lite (64-bit, Bookworm). Set a non-`pi` username, enable SSH.

### 3. Copy + extract on the Pi

```bash
scp dist/okae-deploy-clean-<sha>.tar.zst USER@<pi-ip>:/home/USER/
ssh USER@<pi-ip>
mkdir -p ~/open-edtech-ai-kit && cd ~/open-edtech-ai-kit
tar --use-compress-program=unzstd -xf ~/okae-deploy-clean-<sha>.tar.zst   # or: tar -xJf <name>.tar.xz / tar -xzf <name>.tar.gz
```

### 4. Run setup.sh + create first admin

```bash
sudo -E bash deploy/pi/setup.sh
printf 'YOUR-STRONG-PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Teacher"
sudo systemctl restart edtech-tutor edtech-hotspot
```

Students join the `AI-Tutor` Wi-Fi → captive portal → tutor at `http://tutor.local:3000`.

---

## Path B: GitHub release (when the artifact is in a GitHub release)

The artifact is too big for a single GitHub release file (limit: 2 GB) so it's released as multiple `*.part-*` chunks. Recipient reassembles before extracting. **No re-ingest. Same artifact as Path A.**

### Publishing the release (you, once per version)

```bash
cd open-edtech-ai-kit
bash scripts/prepare_deploy_artifact.sh
# → dist/release-<git-sha>/  containing the parts + MANIFEST + SHA256SUMS

cd dist/release-<git-sha>
gh release create v1.0 *.part-* MANIFEST.txt SHA256SUMS \
   --notes "OKAE deploy artifact"
```

### Downloading + deploying (recipients, per Pi)

On the Pi (or on a laptop to `scp` over):

```bash
# 1. Download all parts (~1 line per part; gh CLI handles them all):
gh release download v1.0 --repo <owner>/open-edtech-ai-kit

# 2. Verify part checksums:
shasum -a 256 -c SHA256SUMS

# 3. Reassemble:
cat *.part-* > combined.tar.zst

# 4. Verify the full-artifact SHA (from MANIFEST.txt) matches:
shasum -a 256 combined.tar.zst   # compare against `Whole SHA` in MANIFEST.txt

# 5. Extract + run setup.sh: IDENTICAL to Path A from step 4 onward:
mkdir -p ~/open-edtech-ai-kit && cd ~/open-edtech-ai-kit
tar --use-compress-program=unzstd -xf ../combined.tar.zst
sudo -E bash deploy/pi/setup.sh
printf 'YOUR-STRONG-PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Teacher"
sudo systemctl restart edtech-tutor edtech-hotspot
```

That's it. The Pi is ready as soon as `setup.sh` finishes pulling Ollama models + installing apt deps.

---

## Why this is fast on both paths

There is no re-ingest. The chromadb index is shipped fully built inside the tarball. Both paths run the same `setup.sh`. Both produce identical Pis.

The only variable is how fast the tarball can land on the Pi:
- **Local build**: usually 1–5 minutes via LAN scp
- **GitHub**: download from GitHub (1 Mb/s slow ADSL → hours; 1 Gb/s symmetric → minutes). **Internet speed is the only bottleneck.**

Setup time on the Pi is the same either way:
- `apt install` of system deps: ~3 min
- `ollama pull granite3.3:2b`: ~5 min (depends on internet, again)
- Wiring systemd, hostapd, dnsmasq, avahi: ~30 sec
- First admin create: ~1 sec

Total Pi setup: **~10 minutes after the tarball lands**.

---

## What's in the artifact

| Inside | NOT inside |
|--------|------------|
| All git-tracked source (no `.venv`, no `__pycache__`, no `.git`) | `data/tutor.db` with any users |
| `data/chroma/`: fully indexed curriculum (~30 GB after VACUUM) | `data/session.secret` (regenerated on boot) |
| `data/voices/en_US-amy-low.onnx` (Piper TTS) | `.env`, `logs/`, any per-machine state |
| Bundled `bge-small-en-v1.5` for offline first-boot | git history |
| Provably blank `data/tutor.db` (users=0, sessions=0, messages=0) | seed accounts |

The operator creates the first admin via `scripts.create_admin`, that's the bootstrap entrypoint.

---

## Health check after deploy

```bash
ssh USER@<pi-ip>
systemctl status edtech-tutor
curl -s localhost:11434/api/tags | jq '.models[].name'        # Ollama has the model?
curl -s http://localhost:3000/livez                            # → "ok"
curl -s http://localhost:3000/healthz/ollama | jq .            # {"ok": true, ...}
curl -s http://localhost:3000/healthz/curriculum | jq .        # {"ok": true, "chunks": <count>}
curl -s http://localhost:3000/healthz/disk | jq .
```

Every check returns `ok: true` → the Pi is classroom-ready.

---

## Recovery / re-flash without losing curriculum

The systemd unit runs as the login user (e.g. `pi`). If files end up owned
by a different user (e.g. you ran an earlier command via `sudo`), the
plain `rm` here will fail silently because of `-f`. Use the `sudo -u <user>`
form when in doubt, the user that owns `~/open-edtech-ai-kit/data/` is
the right shell for these commands.

```bash
sudo systemctl stop edtech-tutor

cd ~/open-edtech-ai-kit
# Verify ownership of data/ before destroying: same user that owns
# the unit (`User=` in the systemd file) MUST own the files. Mismatch
# is the most common cause of silent recovery failure.
ls -ld data/
# If those files are owned by root from a prior `sudo` mishap:
#   sudo chown -R $(id -un):$(id -gn) data/

rm -f data/tutor.db data/tutor.db-wal data/tutor.db-shm data/session.secret
# (if rm reports "Permission denied", prefix `sudo` and re-run)

PYTHONPATH=. .venv/bin/python -c \
  "from app.models.database import init_db; from app.main import app; \
   app.app_context().push(); init_db()"
printf 'NEW-PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Teacher"

sudo systemctl restart edtech-tutor
```
