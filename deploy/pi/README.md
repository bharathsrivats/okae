# Raspberry Pi deployment

One command turns a fresh Raspberry Pi 5 into a self-contained classroom tutor. After the first install it never needs the internet again.

## Hardware

**Required**

| Part | Why |
|---|---|
| Raspberry Pi 5, **8 GB** | The 4 GB board cannot hold the model |
| Official USB-C 27 W power supply | A weaker supply causes under-voltage throttling that looks like a heat problem and is not |
| **Active Cooler** | **Required.** Sustained four-core inference reaches the 82 °C throttle point within ninety seconds without it; with it the board holds 60 to 72 °C for hours (Technical Specification §8.9) |

**Storage: choose one**

| Option | Choose it when |
|---|---|
| microSD, A2 rated, 128 GB | The default. Leaves room for the model and a library you add. Allow about 5 minutes from power-on until the tutor is ready |
| NVMe SSD on an M.2 HAT | You want near-instant boot and the fastest retrieval, or more than one corpus |

**Optional:** an HDMI screen and USB keyboard for the on-device kiosk, a camera module for worksheet reading, a USB microphone and speaker for voice without a phone.

## Install

```bash
# 1. Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. Set your own
#    username, add your SSH public key, and sign in.
# 2. Clone and run the installer as your normal user:
git clone https://github.com/bharathsrivats/okae.git open-edtech-ai-kit
cd open-edtech-ai-kit
sudo bash deploy/pi/setup.sh
```

The installer is idempotent: run it again at any time. It needs the internet once, for about 25 minutes.

For a unit that stays on your own network for remote diagnosis, with no access point: `sudo OKAE_DEV_BOX=1 bash deploy/pi/setup.sh`. `enable_ship_mode.sh` turns it into a classroom unit later.

### What the installer does

- **Application.** Creates the Python environment and installs the dependencies.
- **Model runtime.** Installs Ollama and pins the edition's settings in a systemd drop-in: the edition's models resident and never unloaded (one on C1, two on C2), one request at a time, a 4,096-token context, flash attention and a quantised cache. It pulls the edition's models (`OKAE_EDITION=C1|C2`, default C1; see [`editions/`](../../editions/README.md)): `granite4.2:3b` on C1, `gemma4:e4b-it-q4_K_M` plus `granite3.3:2b` on C2. C2 refuses a board with less than 16 GB. The vision model is pulled only when asked for with `OKAE_VISION=1`.
- **Speech.** Fetches the voice and the speech-recognition models (`base` as the default, `tiny` as the low-memory fallback) into the repository's own cache, so voice works offline on every copy.
- **Memory and processor.** Keeps the model in physical memory (`vm.swappiness=1`, a memory floor for the runtime) and holds the processor at full clock.
- **Profile.** Writes `/etc/okae/tutor.env` with the published Pi 5 profile. Every value is explained in `tutor.env.example`; the derivation is in Technical Specification §8.6. Change one only with a measured comparison.
- **Data protection.** Creates the device's database key at `/etc/okae/db.key`; the student database is encrypted from the first write. In the standard build the key stays on the card. The encrypted build: student data in a LUKS2 volume whose key is kept off the memory card (a school USB stick every day, a teacher passphrase when the stick is absent, a recovery key held by the deploying team; the project holds no key). Since 2026-12-11 the encrypted build is the default for shipping images (`deploy/pi/build_image.sh`; `--no-encrypt` builds an unencrypted image for development and testing only). Tested on a Linux virtual machine with the real encryption tools, on the reference device's hardware (encryption operations, 17 of 17), and end to end on a real Raspberry Pi 5 on 2026-12-11: a card flashed from the encrypted C1 image booted, made its own keys and passwords, showed the red starter-key banner and kept the console locked until activation (passphrase twice, acknowledgement, the 69-character recovery key, its last four), forced the teacher password change, answered test questions, and after a power cycle showed the locked page and unlocked with the passphrase in about 19 seconds with student data intact. Unlocking with the recovery key was proven on rehearsal cards, not yet on the Pi. Design: [`docs/KEY_MANAGEMENT.md`](../../docs/KEY_MANAGEMENT.md).
- **Network.** Starts the classroom Wi-Fi network `AI-Tutor` with WPA2 and client isolation. The installer asks for a password or generates one, and prints it at the end.
- **Services.** Enables the tutor (port 3000) and the network so the device is ready on every boot.
- **First teacher.** Prepares a one-time setup code for the wizard, and installs the first-boot service that can seed a teacher account instead (see First boot).

All inference runs on the four processor cores. The graphics processor was evaluated as an accelerator and rejected (Technical Specification §8.8).

## First boot

1. Join the **AI-Tutor** network from a phone or laptop, with the Wi-Fi password the installer printed.
2. Open **`http://192.168.4.1:3000`**.
3. Follow what the page shows. If it is the setup wizard, enter the setup code and create the teacher account: the password needs at least 12 characters with a letter and a digit, and the wizard then closes for good and deletes the code. If it is a sign-in page, the device was seeded at first boot: sign in as `teacher` with the password on the credentials card.
4. In the console, enter the school's safety contacts, then let students sign up with a name and a four-digit PIN.

On the device's own screen no setup code is asked for. To read the code again, see the [runbook](../../docs/RUNBOOK.md), section 2. A device flashed from an image is always seeded and never shows the wizard. Which path a device installed with `setup.sh` alone follows has not been confirmed on a fresh install: the first-boot service creates a seeded teacher whenever no database exists. Go by what the browser shows.

Without a browser:

```bash
# The password is piped in so that it never appears in the process list or shell history.
printf 'ChooseAStrongPass1' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Mrs. Patel"
```

## Curriculum

Every install starts with an empty library. Add content you have the rights to ([`docs/BYO_CURRICULUM.md`](../../docs/BYO_CURRICULUM.md)). When you have built a pack, re-run the installer with it: `sudo OKAE_DATA_PACK_DIR=/path/to/pack bash deploy/pi/setup.sh`. Until then the tutor answers from general knowledge, labelled as such.

To add your own material, a regional textbook or a school syllabus:

```bash
PYTHONPATH=. .venv/bin/python scripts/ingest_curriculum.py curriculum/incoming/
PYTHONPATH=. .venv/bin/python -m scripts.ingest_zim data/zim/<file>.zim --label "<name>"
```

A teacher can also upload a PDF from the Library page.

## Many devices from one

Set up one device with the right curriculum, then build an image from it:

```bash
sudo bash deploy/pi/build_image.sh <label>      # for example pi-lite-india
```

The script produces a compressed image that is safe to hand on. It removes student records, the session secret, the audit log, SSH host keys, shell history and logs, and zero-fills free space before copying. Each device flashed from it generates its own keys and passwords on first boot.

**Never copy a working card byte for byte.** That copy carries every student's data and the session secret, and a stolen copy becomes a stolen session on every device made from it. To give a second device of your own the same software and index, follow [`docs/BOX_CLONE.md`](../../docs/BOX_CLONE.md).

Two image sizes are supported by the same code: a lighter index for smaller cards, and the full corpus (916,000 passages, 32 GB of index on the reference device). The student experience differs only in how much curriculum is on the shelf.

## Operating

| To | Run |
|---|---|
| Follow the tutor's log | `journalctl -u edtech-tutor -f` |
| Follow the model runtime's log | `journalctl -u ollama -f` |
| Restart after an update | `sudo systemctl restart edtech-tutor` |

Upgrade, rollback, backup and restore are in the [runbook](../../docs/RUNBOOK.md). Read [`SECURITY_BEFORE_PILOT.md`](SECURITY_BEFORE_PILOT.md) before children's data is on the device.

**Known limit.** A phone browser allows the microphone only on a secure (HTTPS) page. Over the classroom network's plain HTTP, voice input works on the device's own screen and not on phones.

## Files in this directory

| File | Purpose |
|---|---|
| `setup.sh` | The installer |
| `tutor.env.example` | The published profile, every value explained |
| `build_image.sh`, `scrub_clone.sh` | Build a clean image for other devices |
| `okae-firstboot.sh` | First boot of an imaged device: its own keys, passwords and credentials card |
| `enable_ship_mode.sh`, `enable_dev_mode.sh` | Switch between a classroom unit and a unit on your own network |
| `okae-kiosk-start`, `okae-kiosk-mode` | The on-device screen. `okae_kiosk_dual.py` and `okae-kiosk-sway.conf` add an optional two-station mode that has not yet been run on real screens |
| `systemd/`, `network/` | Service units and the classroom network configuration |
| `SECURITY_BEFORE_PILOT.md`, `POST_INSTALL_CHECKLIST.md` | Checklists |
