# OKAE: Post-install Checklist

For the technician who takes a Raspberry Pi 5 from the box to a working classroom tutor with `setup.sh`. Each step gives the exact command and what you should see. Do the steps in order; do not go on while a check fails. A device flashed from a prepared image skips this checklist.

| Step | What | Time |
|---|---|---|
| 1 | First boot and sign-in | 5 min |
| 2 | Put the curriculum pack on the card | depends on the pack size |
| 3 | Run the installer | about 25 min, with internet |
| 4 | Check the services | 2 min |
| 5 | Join the classroom Wi-Fi | 2 min |
| 6 | Teacher account | 5 min |
| 7 | System check and safety contacts | 5 min |
| 8 | Screen and keyboard (optional) | 5 min |

## Before you start

| You need | Why |
|---|---|
| Raspberry Pi 5, 8 GB, with the **Active Cooler** fitted | Sustained inference throttles without the cooler |
| Official 27 W USB-C power supply | A weaker supply causes under-voltage throttling |
| microSD card, A2 rated, 128 GB, flashed with Raspberry Pi OS Lite (64-bit) | Room for the system, the model and a library you add |
| Optional: a curriculum pack you built ([`docs/BYO_CURRICULUM.md`](../../docs/BYO_CURRICULUM.md)): a folder holding `manifest.json`, `SHA256SUMS` and the `okae-data-pack-*.tar.zst.part*` files | Without it the install starts with an empty library and the tutor answers from general knowledge |
| An Ethernet cable to a network with internet | The installer downloads packages and the model, then takes the Wi-Fi radio for the classroom network |
| HDMI screen and USB keyboard | First boot, and the way back in if the network fails |

When you flash the card with Raspberry Pi Imager, set your own username and password and add your SSH public key. The installer refuses to run as `root` or as a user with an id below 1000.

## Step 1. First boot and sign-in

1. Connect the screen, the keyboard and the Ethernet cable. Connect the power last.
2. Sign in at the screen with the username you set, then find the address:

   ```bash
   hostname -I
   ```

   You should see an address on your network, for example `192.168.1.50`.
3. From your laptop:

   ```bash
   ssh <username>@<address>
   ```

   You should see a shell prompt on the Pi.

Work over Ethernet or at the attached keyboard. An SSH session over Wi-Fi ends when the installer starts the classroom network. To keep a unit on your own network for remote diagnosis with no classroom network, install with `sudo OKAE_DEV_BOX=1 bash deploy/pi/setup.sh`; `enable_ship_mode.sh` turns it into a classroom unit later.

## Step 2. Put the curriculum pack on the card

Copy the pack folder to the Pi before you run the installer. The installer checks for it only after the packages and the model have downloaded, so a missing pack costs you the wait.

```bash
# From the laptop
scp -r /path/to/published-pack <username>@<address>:~/published-pack

# On the Pi
ls ~/published-pack
command -v zstd || sudo apt install -y zstd
```

You should see `manifest.json`, `SHA256SUMS` and one or more `okae-data-pack-*.tar.zst.part*` files, and a path for `zstd`.

The installer also accepts two other sources: an index already at `data/chroma/chroma.sqlite3` in the repository folder, or a private release fetched with `OKAE_GH_TOKEN` and `OKAE_DATA_RELEASE_TAG`.

## Step 3. Run the installer

```bash
cd ~
git clone https://github.com/bharathsrivats/okae.git open-edtech-ai-kit
cd open-edtech-ai-kit
sudo OKAE_DATA_PACK_DIR="$HOME/published-pack" bash deploy/pi/setup.sh
```

Add settings before `bash` when you need them:

| Setting | Effect |
|---|---|
| `OKAE_TZ=Region/City` | Sets the school's time zone. Access windows and daily statistics use local time |
| `OKAE_REGION=guatemala` | Spanish screens, whole answers in Spanish, the Spanish voice, Wi-Fi country code `GT` |
| `OKAE_WIFI_COUNTRY=XX` | Wi-Fi country code for any other country (the base file says `US`) |
| `OKAE_NONINTERACTIVE=1` | No Wi-Fi password prompt; a password is generated |
| `OKAE_VISION=1` | Also pulls the vision model `granite3.2-vision:2b` (about 1.8 GB). The shipped profile keeps the camera off |

The installer is idempotent: run it again at any time. It prints one `==>` line per stage. Check each as it passes:

| You should see | Meaning |
|---|---|
| `Installing as user '<username>'` | It found your normal user |
| `==> Installing system packages` | Packages, including the kiosk browser and the Wi-Fi tools |
| `==> Installing stock CPU Ollama` | The model runtime, pinned at version 0.32.4 |
| `==> Pulling granite4.2:3b for Edition C1 ...` | The edition's model (Edition C1 by default; C2 pulls Gemma 4 E4B) |
| `Skipping vision model (opt in with OKAE_VISION=1).` | Expected on the shipped profile |
| `==> Setting up Python virtualenv` | Dependencies from `requirements.txt` |
| `==> Edition C1: starting with an empty open library` | Expected without a pack. With `OKAE_DATA_PACK_DIR` set you see `==> Extracting curriculum pack from ...` then `Curriculum pack extracted and verified.` instead |
| `==> Prefetching faster-whisper ASR models (base + tiny, ~220 MB)` | Speech recognition, cached for offline use |
| `==> Prefetching the embedding model (BAAI/bge-small-en-v1.5)` | Retrieval, cached for offline use |
| `==> Installing systemd units` | Tutor, first-boot provisioning, fan curve, processor governor, kiosk, weekly backup |
| `Set a Wi-Fi password for the 'AI-Tutor' AP? (auto-generated if you skip) [Y/n]:` | Type a password of 8 to 63 characters and write it down, or skip |
| `==> Configuring Wi-Fi hotspot (SSID: AI-Tutor, IP: 192.168.4.1, WPA2)` | The classroom network. It is always WPA2, with devices isolated from each other |
| `generated per-device DB encryption key at /etc/okae/db.key (mode 600)` | The student database is encrypted from its first write |
| `==> Done. /livez OK; service is serving on http://localhost:3000` | The tutor answered |
| `Setup code: XXXXX-XXXXX` | The one-time code for step 6. Write it down |

An empty library is not a failure: the install continues and the tutor answers from general knowledge until you add a pack. If you gave `OKAE_DATA_PACK_DIR` and the installer stops with a `manifest.json missing` or SHA-256 error, check the path and the pack files and run the command again.

If it prints `edtech-tutor.service did not respond on :3000 after 10s`, it shows the last 30 log lines. Wait one minute and run the first check in step 4 before you act on them.

All inference runs on the four processor cores. A graphics-processor build exists as an opt-in (`NO_VULKAN=0` with `OKAE_OLLAMA_TAG` and `OKAE_WHISPER_CPP_TAG` set to release tags you have verified); it was evaluated and rejected for the published profile (Technical Specification §8.8).

## Step 4. Check the services

Run these on the Pi.

| Command | You should see |
|---|---|
| `curl -s http://localhost:3000/livez` | `ok` |
| `curl -s http://localhost:3000/readyz` | `{"ok":true}` |
| `curl -s http://localhost:3000/api/health \| python3 -m json.tool` | `"curriculum_chunks"`: `0` (or `-1` while no library file exists) on a fresh install with an empty library; the number of passages in your pack once you add one. `-1` after adding a pack means the index did not load |
| `ollama list` | The edition's model, for example `granite4.2:3b` on Edition C1 |
| `systemctl is-active edtech-tutor ollama` | `active` twice |
| `sudo ls -l /etc/okae/db.key` | A file with mode `-rw-------` owned by your user |
| `vcgencmd measure_temp` | A temperature. With the cooler the board holds 60 to 72 °C under load |

The key in `/etc/okae/db.key` sits on the same card as the database, so in the standard build the encryption protects a copied database file, not a copied card. The encrypted build: student data in a LUKS2 volume whose key is kept off the memory card (a school USB stick every day, a teacher passphrase when the stick is absent, a recovery key held by the deploying team; the project holds no key). Since 2026-12-11 the encrypted build is the default for shipping images (`deploy/pi/build_image.sh`; `--no-encrypt` builds an unencrypted image for development and testing only). Tested on a Linux virtual machine with the real encryption tools, on the reference device's hardware (encryption operations, 17 of 17), and end to end on a real Raspberry Pi 5 on 2026-12-11: a card flashed from the encrypted C1 image booted, made its own keys and passwords, showed the red starter-key banner and kept the console locked until activation (passphrase twice, acknowledgement, the 69-character recovery key, its last four), forced the teacher password change, answered test questions, and after a power cycle showed the locked page and unlocked with the passphrase in about 19 seconds with student data intact. Unlocking with the recovery key was proven on rehearsal cards, not yet on the Pi. Design: [`docs/KEY_MANAGEMENT.md`](../../docs/KEY_MANAGEMENT.md).

`/readyz` returns `{"ok":false}` while the database, the index, the model runtime or the disk is not ready. Signed in as a teacher, the same address lists which one.

## Step 5. Join the classroom Wi-Fi

1. Read the credentials card:

   ```bash
   sudo cat /etc/okae/wifi-credentials.txt
   ```

   You should see a network name of the form `AI-Tutor-XXXX`, a 10-character password, the address `http://192.168.4.1:3000`, and a teacher sign-in. The same text is in `OKAE-CREDENTIALS.txt` on the card's boot partition, which any computer can read; delete that copy once the values are recorded somewhere safe.
2. On a phone or laptop, open the Wi-Fi list and join the network named on the card.

   The installer also configures a network named `AI-Tutor`, with the password you typed at the prompt. If your phone lists `AI-Tutor` without the four characters, join it with that password. A generated password is not printed; read it with:

   ```bash
   sudo grep '^wpa_passphrase=' /etc/hostapd/hostapd.conf
   ```

   The phone may warn that the network has no internet. That is expected.
3. Open **`http://192.168.4.1:3000`**. You should see the tutor. `http://tutor.local:3000` also works on the device's own Wi-Fi, except on stock Android phones; use the number there.

On a development device (installed with `OKAE_DEV_BOX=1`) there is no classroom network and no card: open `http://<hostname>.local:3000` from your own network.

## Step 6. Teacher account

What the browser shows decides which of two paths this device follows.

**The page asks you to create a teacher account (setup wizard).**

1. Enter the setup code from step 3. The device's own screen does not ask for it. To read the code again:

   ```bash
   cd ~/open-edtech-ai-kit && sudo -u <username> env PYTHONPATH=. .venv/bin/python -m scripts.setup_token
   ```

   It prints `XXXXX-XXXXX` while no teacher exists and nothing afterwards.
2. Choose a teacher name and a password of at least 12 characters with a letter and a digit.
3. You should land on the teacher console. The wizard is now closed for good and the code is deleted.

**The page shows the student picker with seeded students (seeded device).**

1. Open `http://192.168.4.1:3000/admin` and sign in as `teacher` with the teacher password on the credentials card. On a development device, read it with `sudo grep '^OKAE_TEACHER_BOOTSTRAP_PASSWORD=' /etc/okae/tutor.env`.
2. You should be asked to set your own password before anything else: at least 12 characters with a letter and a digit.
3. You should land on the teacher console.

Without a browser, on either path:

```bash
cd ~/open-edtech-ai-kit
# The password is piped in so that it never appears in the process list or shell history.
printf 'ChooseAStrongPass1' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Mrs. Patel"
```

There is no password recovery by email. Record the teacher password where the school keeps its keys.

## Step 7. System check and safety contacts

1. In the console, on the card **Is everything working?**, press **Check the system**. It takes about a minute and reports ten lines: the AI model, the tutor writes, textbook search, Spanish questions, voice, temperature, storage, backups, student records, clock.

   You should see every line pass except **Backups**, which reads `No automatic backup has been made yet.` on a new device. Press **Show advanced settings**, then under **Backup & restore** press **Download backup**, choose a passphrase you will not lose, and keep the file off the device.
2. Under **Safety contacts**, enter the school's help lines and a trusted adult. Call each number yourself first.
3. Read [`SECURITY_BEFORE_PILOT.md`](SECURITY_BEFORE_PILOT.md) before children's data is on the device.
4. Students: new sign-ups are locked on a new database. For a real class, press **Show advanced settings**. If seeded students are present, use **Start a new class** and **Reset registration**: it deletes every student account and opens sign-up. Otherwise switch **New student signups** on. Each student then signs up with a name and a four-digit PIN. A teacher can reset a student's PIN from the console.
5. Ask one question as a student, for example *What is photosynthesis?* You should see an answer stream in, with source links under it. Expect the first words in tens of seconds.

## Step 8. Screen and keyboard (optional)

The installer has already set up the on-device screen. Connect an HDMI screen and a USB keyboard to the Pi.

You should see the tutor full screen, with no desktop and no browser bar, within five minutes: the device looks for a screen every 300 seconds. Starting the Pi with the screen already connected is faster.

If the installer printed `This image starts a desktop (display manager enabled)`, the desktop takes the screen instead. Give the screen to the tutor with `sudo systemctl disable --now display-manager`.

Screen size for a large room: set `OKAE_KIOSK_SCALE` in `/etc/okae/tutor.env` (default `1.5`; `1.25` for a close monitor), then `sudo systemctl restart okae-kiosk`.

**Known limit.** A phone browser allows the microphone only on a secure (HTTPS) page. Over the classroom network's plain HTTP, voice input works on the device's own screen and not on phones.

## Checking a working device

Once the device is running on a screen:

1. Sign in as one of the seeded students (PIN `1234`), or as a student you created.
2. **Text question.** *Explain the water cycle in simple words.* The answer should carry a source link; select it to open the textbook page.
3. **Voice.** On the device's own screen, tap the microphone and ask *How do I add fractions?* The speech is transcribed and the tutor replies; the speaker icon reads the answer aloud.
4. **Curriculum switch.** In the Library, switch one provider off and ask the fractions question again. The sources should come from the remaining providers. Switch it back on.
5. **Quiz.** Open **Tools**, choose the quiz, pick "fractions", and answer the question.
6. **Teacher console.** Open `/admin` from a phone: the student's profile, the quiz attempt and the safety log.
7. **About page.** The one-page summary, the whitepaper and the technical specification.

Ask these questions once before a class starts, so the model and the index are warm.

## Troubleshooting

| Problem | What to do |
|---|---|
| `tutor.local` does not open on a phone | Use `http://192.168.4.1:3000`. Stock Android does not resolve `.local` names |
| The chat says "Login required" after signing in | The browser is blocking cookies. Try another browser or a private window |
| The first question after a restart is slow | The model and the index are warming up. `curl -s http://localhost:3000/api/warmup` reports the state. Later questions are faster |
| Answers stay slow | Check that the cooler's fan is spinning and the vents are clear, then run `vcgencmd measure_temp`. Check the power supply is the official 27 W unit |
| The installer runs out of space | The full corpus needs a 128 GB card; 64 GB is not enough |
| The service does not answer | `journalctl -u edtech-tutor -n 50 --no-pager`, then `sudo systemctl restart edtech-tutor` |
| The Wi-Fi network does not appear | Wait three minutes after power-on and refresh the list. On the attached keyboard, `nmcli dev status` shows the radio's state |

## What to bring to a school visit

| Item | Why |
|---|---|
| Pi 5 with the Active Cooler and the 27 W power supply | The device |
| 128 GB microSD, already in the Pi | Operating system, model, index and curriculum |
| HDMI cable and a screen (any TV works) | The on-device station |
| USB keyboard and mouse | Students at the screen |
| Phone or tablet | A second device on the classroom Wi-Fi |
| The credentials card, printed | Wi-Fi name and password, teacher sign-in |
| (Optional) camera module and ribbon cable | Worksheet reading; needs `OKAE_VISION=1` or `OKAE_VISION=ocr` |
| (Optional) USB microphone and speaker | Voice at the device's own screen |

The device answers one question at a time. With a class connected, a student whose classmate is ahead sees a queue message and the answer follows.

## Configuration

Settings live in `/etc/okae/tutor.env`, which the service reads through `EnvironmentFile=`. The installer copies `tutor.env.example` there on first install; on a later run it adds new settings and never changes a value you set. Every value is explained in [`tutor.env.example`](tutor.env.example). After an edit:

```bash
sudo systemctl restart edtech-tutor
```

Keep every comment on its own line: systemd reads a trailing `# comment` as part of the value.

| Setting | Shipped value | Change it when |
|---|---|---|
| `OKAE_SAFETY_LOG_RETAIN_EXCERPT` | unset: a safety event stores category, severity and time, and no trigger text | `1` stores a 60-character excerpt, for a jurisdiction whose reporting rules need the words |
| `OKAE_SESSION_KEY_AGE_DAYS` | unset (code default 90) | `0` stops the session secret rotating during a long pilot; a rotation signs everyone out |
| `OKAE_SESSION_COOKIE_SECURE` | unset | `1` only behind a TLS reverse proxy. On plain HTTP it stops sign-in working |
| `OKAE_TRUSTED_PROXY_HOPS` | unset (0, direct) | `1` only behind exactly one trusted reverse proxy |
| `OKAE_ALLOWED_ORIGINS` | `http://192.168.4.1:3000,http://tutor.local:3000,http://tutor:3000,http://localhost:3000` | The device answers at another address. Keep `http://localhost:3000`, or the on-device screen can sign in and then every action is refused |
| `OKAE_IDLE_TIMEOUT_MIN` | `15` | Minutes of no clicking or typing before a student is signed out. `0` disables |
| `OKAE_TEACHER_IDLE_TIMEOUT_MIN` | unset (code default 480, a school day) | Minutes before a quiet teacher console signs out; never shorter than the student time. `0` means the same as students |
| `OKAE_LLM_PARALLELISM` | unset (1) | Leave at 1 on any single Pi |
| `OKAE_MEM_PRESSURE_FREE_MB` | unset (300) | The free-memory level at which the resident model is released |
| `OKAE_LOG_LEVEL` | unset (`INFO`) | `DEBUG` during a diagnosis only. Logs are JSON lines: `journalctl -u edtech-tutor` |
| `OLLAMA_MODEL`, `OLLAMA_NUM_CTX` | the edition's model (`granite4.2:3b` on C1), `4096` | Only with a measured comparison. Keep `OLLAMA_NUM_CTX` equal to `OLLAMA_CONTEXT_LENGTH` in the runtime's systemd drop-in |
| `MAX_RAG_CHUNKS`, `OKAE_RAG_CHUNK_CHARS` | `4`, `350` | Only with a measured comparison (Technical Specification §8.6) |

### Health addresses

| Address | Returns |
|---|---|
| `GET /livez` | `ok` while the application is running |
| `GET /readyz` | `{"ok":true}` when the database, the index, the model runtime and the disk are healthy; status 503 otherwise. A signed-in teacher also sees each check |
| `GET /healthz/<db\|curriculum\|ollama\|disk>` | One subsystem, teacher only |
| `GET /api/me/export.json` | A student's own data |
| `POST /api/me/delete` | A student's own deletion request, with a 7-day grace period |

## Backups

**The supported backup is the encrypted export.** In the teacher console press **Show advanced settings**, then under **Backup & restore** press **Download backup** and choose a passphrase. Keep that file off the device: the card is the part most likely to fail. **Restore…** on the same card reads it back onto a new or re-flashed device.

**The device also backs itself up weekly.** `okae-backup.timer` runs on Sunday at 03:00 local time, or shortly after the next start if the device was off. It writes an encrypted snapshot to `data/backups/`, verifies it, and keeps the newest four. The passphrase is generated by the installer and lives in `/etc/okae/backup.passphrase` (mode 600). It is not on the credentials card: record it somewhere safe, or a copied snapshot cannot be opened elsewhere.

To run one by hand, or to check a file:

```bash
cd ~/open-edtech-ai-kit
sudo -u <username> .venv/bin/python -m scripts.okae_data export \
  --out /media/usb/okae-$(date +%F).okae --passphrase-file /etc/okae/backup.passphrase
```

```bash
sudo -u <username> .venv/bin/python -m scripts.okae_data verify \
  --in /media/usb/okae-<date>.okae --passphrase-file /etc/okae/backup.passphrase
```

`scripts.okae_data import --in <file> --passphrase-file <file>` restores one.

> **Do not use `sqlite3 ... .backup` or `scripts/backup.sh`.** The database is encrypted with a per-device key, so stock `sqlite3` fails with *"file is not a database"*, and a copy taken that way would not carry the key. `scripts/backup.sh` is deprecated: it writes the learning record unencrypted and now refuses to run. `scripts/okae_data.py` re-encrypts the export under a passphrase, which is what makes it readable on a different device.

The textbook index (`data/chroma/`) is not in the backup. It comes back from the curriculum pack, or from source PDFs with `scripts/ingest_curriculum.py`.
