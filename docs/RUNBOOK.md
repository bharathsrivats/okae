# OKAE operator runbook

For the person who looks after a device: a teacher, a school technician or a field engineer. You do not need to write code. Some tasks need commands typed over SSH or on an attached keyboard; each one is written out exactly.

**Status.** First written from the scripts and routes at commit 8df2180, and re-read against the code on 2026-11-12. **Every command carries the mark `UNTESTED ON BOX`.** The mark means the command was read against its script or route and has not been run on a real device by the author of this document. A mark is removed only after the command has been run on a device. Until then, treat each command as a draft and check it against the "What it does" lines under it. Section 20 (the encrypted build) is the exception in kind: its commands were run on 2026-11-16 in a Linux virtual machine (Ubuntu 24.04 arm64, real `cryptsetup` 2.7.0), not on a Raspberry Pi, and carry the mark `TESTED IN VM, UNTESTED ON BOX`.

**Words used.** *The repo* is the folder the device was installed from (`~/open-edtech-ai-kit` on the development boxes; the installer works out its own location, `REPO_DIR` in `deploy/pi/setup.sh`). *The service* is `edtech-tutor`, the web application. *The console* is the teacher page at `/admin`. *The box* is the Raspberry Pi. *The install user* is the normal login user who ran the installer; the service runs as that user.

**Where files live** (from `deploy/pi/setup.sh` and `app/config.py`):

| What | Path |
|---|---|
| Settings read by the service | `/etc/okae/tutor.env` (template: `deploy/pi/tutor.env.example`) |
| Database key (do not copy, do not email) | `/etc/okae/db.key` |
| Weekly backup passphrase | `/etc/okae/backup.passphrase` |
| Credentials card, where first boot wrote one | `/etc/okae/wifi-credentials.txt` |
| Student database | `<repo>/data/tutor.db` |
| Weekly encrypted backups (newest 4) | `<repo>/data/backups/okae-*.okae` |
| Flight recorder | `<repo>/data/telemetry/blackbox.log` |
| Application log | `journalctl -u edtech-tutor` |

---

## 1. Install

The install needs internet (packages, the model, the voices). Run it as your normal user, not as root: the script stops if it is run from a root shell or by a user with an id below 1000 (`deploy/pi/setup.sh`, top).

```bash
git clone https://github.com/bharathsrivats/okae.git open-edtech-ai-kit
cd open-edtech-ai-kit
sudo bash deploy/pi/setup.sh
```
`UNTESTED ON BOX`

**What it does.** Installs system packages; installs Ollama pinned at version 0.32.4 (`OKAE_OLLAMA_VERSION`) with a 4,096-token context; pulls the edition's model (`granite4.2:3b` on C1; C2 also pulls `gemma4:e4b-it-q4_K_M` and `granite3.3:2b` for quick answers), and no other model unless asked; builds the Python environment; fetches the voice, speech-recognition and embedding models into the repo's own cache; writes `/etc/okae/tutor.env`; generates `/etc/okae/db.key` once; sets up the weekly encrypted backup and its passphrase file; configures the Wi-Fi access point (`AI-Tutor`, always WPA2, devices isolated from each other); caps the system journal at 200 MB; installs and starts the services; then checks that `http://localhost:3000/livez` answers. If no teacher account exists it ends by printing a one-time setup code (section 2).

It is safe to run again. A second run does only the missing work and adds new settings to `tutor.env` without changing a value already there.

**What it does not do.**

- It does not create the database. `okae-firstboot` creates it, encrypted, when the service first starts.
- It does not create a teacher account (section 2).
- It does not set up TLS (the box serves plain HTTP) or a firewall.
- It does not verify the Ollama installer with a checksum.
- It does not know your school's help lines. Enter them in the console (section 2).

**Options the script reads:**

| Setting | Effect |
|---|---|
| `OKAE_DEV_BOX=1` | Keep the home network and the hostname; no access point. For a box you diagnose remotely. |
| `OKAE_NONINTERACTIVE=1` | Do not prompt for the Wi-Fi password; one is generated. |
| `OKAE_TZ=Region/City` | Set the time zone. Access windows and daily statistics use local time. |
| `OKAE_REGION=guatemala` | Spanish screens and whole answers in Spanish, the Spanish voice and Spanish OCR data, and Wi-Fi country code GT. |
| `OKAE_WIFI_COUNTRY=XX` | Wi-Fi country code (two letters). |
| `OKAE_VISION=1` | Also pull the camera's vision model. It is skipped by default. |
| `NO_VISION=1` | Skip the vision model whatever else is set. |

Put a setting before the command, for example `sudo OKAE_TZ=<Area/City> bash deploy/pi/setup.sh` (an IANA time-zone name). If `sudo` drops it, use `sudo -E`.

**The Wi-Fi password.** A password typed at the prompt must be 8 to 63 characters. If you skip the prompt, a random one is generated; the installer does not print it. Read it from the `wpa_passphrase=` line of `/etc/hostapd/hostapd.conf` (readable by root only), or from the credentials card where first boot wrote one (section 2).

```bash
sudo grep '^wpa_passphrase=' /etc/hostapd/hostapd.conf
```
`UNTESTED ON BOX`

What it does: prints one line containing the Wi-Fi password. It changes nothing. Do not run it where others can see the screen.

**More devices from a finished box.** Use `sudo bash deploy/pi/build_image.sh <flavor>`, never a raw copy of the card. A raw copy duplicates the database key, the Wi-Fi password and the student data (`deploy/pi/README.md`, "Many devices from one"). `UNTESTED ON BOX`

---

## 2. First boot and the setup wizard

Join the box's Wi-Fi, then open `http://192.168.4.1:3000`. `http://tutor.local:3000` also works, except on stock Android phones, which do not resolve the name; use the number there.

A box follows one of two first-boot paths.

**Path 1: the browser wizard.** While no teacher account exists, every page redirects to `/setup`.

1. From a phone or laptop the wizard asks for the **one-time setup code** the installer printed at the end (ten letters and digits, shown as `XXXXX-XXXXX`). The box's own screen needs no code.
2. Choose a teacher name: letters, digits, space, `-`, `'` and `.`, up to 40 characters.
3. Choose a password: 12 to 128 printable characters with at least one letter and one digit, and not on the short common-password list.
4. Optionally enter the school's help lines and a trusted adult.

The wizard then sends you to `/admin`, deletes the code and never runs again (`app/main.py` `setup_create_founder_teacher`). Wrong codes are limited to 5 a minute per device and 30 a minute across all devices (`app/services/setup_token.py`, `tests/test_setup_code.py`).

To read the code again, on the box:

```bash
cd ~/open-edtech-ai-kit
sudo -u <install user> env PYTHONPATH=. .venv/bin/python -m scripts.setup_token
```

It prints nothing once a teacher exists.

**Run the wizard straight after install.** Until it is done the box has no teacher, and the code is all that stands between a device on the Wi-Fi and the console.

**Path 2: a seeded device.** On a card that has no database, `okae-firstboot` creates the account `teacher` with a per-device password and no students; sign-up stays at the app's default (closed) until the teacher opens it in `/admin`. Ten demo students (PIN 1234) are added only when `OKAE_SEED_DEMO=1` is set, for a demonstration box. It writes the Wi-Fi name, the Wi-Fi password and the teacher password to `/etc/okae/wifi-credentials.txt` (install user only), with a copy at `/boot/firmware/OKAE-CREDENTIALS.txt`, a plain file on the card's boot partition that any computer can read (`deploy/pi/okae-firstboot.sh`). Sign in at `/admin` as `teacher`, change the password, record the values somewhere safe, then delete the boot-partition copy.

A card flashed from an image follows path 2. Which path a box installed with `setup.sh` alone follows is not confirmed on a device: the installer prints the wizard instructions, and it also installs `okae-firstboot`, which the service requires before it starts. Go by what the browser shows: the wizard, or a sign-in page.

**After you are in:**

1. Console, **Safety contacts**: enter the help lines a child in distress should see (English, and Spanish if needed) and the name of a trusted adult at school. Call each number yourself first. The kit ships no help line for a country it could not verify, and the console warns while this is empty (`deploy/pi/SECURITY_BEFORE_PILOT.md`, item 6).
2. If demo students are present, use **Reset registration**. It deletes every student account and their records, including their safety log rows, and opens sign-up (`app/main.py` `api_admin_reset_registration`, `scripts/seed_pilot.py` `purge_students`). It cannot be undone.
3. Students sign up themselves with a name and a four-digit PIN, unless you lock sign-ups in the console.

---

## 3. Daily health

**The one-tap check.** Console, card **"Is everything working?"**, button **Check the system**. It takes about a minute and reports ten lines in plain words, with one fix per problem: the AI model, the tutor writes, textbook search, Spanish questions, voice, temperature, storage, backups, student records, clock (`app/services/self_check.py` `CHECKS`).

- It skips its heavy checks while a student is being answered, so it never makes a child wait.
- A check that cannot run is reported as failed, never as passed.
- It is limited to three presses a minute and runs for a teacher only.

**From a computer, with no sign-in:**

```bash
curl -s http://192.168.4.1:3000/livez
curl -s http://192.168.4.1:3000/readyz
curl -s http://192.168.4.1:3000/api/health
curl -s http://192.168.4.1:3000/api/warmup
```
`UNTESTED ON BOX`

| Address | What it tells you | What it does not tell you |
|---|---|---|
| `/livez` | The web process answers. Plain `ok`. | Anything about the model or the database. |
| `/readyz` | `{"ok": true}` with HTTP 200, or false with 503, from four probes: database, curriculum, model server, disk (more than 100 MB free). Signed in as a teacher you also see each probe's detail. | Whether answers are good or fast. |
| `/api/health` | The web process is up, the number of textbook passages, whether voice is available, and who you are if signed in. It answers `ok: true` even when the model is down. | Model health. Use `/readyz` or the one-tap check. |
| `/api/warmup` | `ready: true` once the library, retrieval and the model's first load are done after a start. Until then the first answers are slow. | Anything after warm-up. |

None of these changes data. The sign-in screen polls them, so they are safe to call often.

**The log:**

```bash
journalctl -u edtech-tutor -n 100 --no-pager
```
`UNTESTED ON BOX`

What it does: prints the last 100 lines of the application log, one JSON object per line. It changes nothing. The logger cuts whatever a request carried out of the lines that request produces and caps every field at 400 characters (`app/services/logger.py`, `tests/test_log_privacy.py`). `docs/THREAT_MODEL.md` (UNVERIFIED item 3) records this as verified in part.

**The readiness certificate.** For the night before a school day, `scripts/preflight.py` signs in as the teacher through the real paths, asks real questions and prints PASS or FAIL lines with numbers. Run it on a box no child is using. It reads the teacher password from a file you name and never prints it:

```bash
OKAE_PREFLIGHT_TEACHER_PW_FILE=/path/to/pwfile python3 scripts/preflight.py --base http://192.168.4.1:3000 --out cert.md
```
`UNTESTED ON BOX`

The flags are those in the script's own usage text: `--base URL` and `--out cert.md`. The students' test PIN comes from `OKAE_BENCH_PIN` (default 1234); that account must exist.

---

## 4. Upgrade

The device has no in-app updater and does not reach the internet by itself (`SECURITY.md`, "Supported versions"). An operator with SSH pulls `main`. Do it when no child is using the box, and take a backup first (section 6).

Write down where you are, so you can go back:

```bash
cd ~/open-edtech-ai-kit
git rev-parse HEAD
```
`UNTESTED ON BOX`

The upgrade, in this exact order:

```bash
git fetch origin
git reset --mixed origin/main
git checkout -- .
sudo systemctl restart edtech-tutor
until curl -fsS http://localhost:3000/livez >/dev/null; do sleep 2; done
curl -s http://localhost:3000/readyz
curl -s http://localhost:3000/api/warmup
```
`UNTESTED ON BOX`

What each line does:

| Line | Effect |
|---|---|
| `git fetch origin` | Downloads the newest commits. Changes no file you run from. The box must be online. |
| `git reset --mixed origin/main` | Points your branch at the newest commit and resets git's index to match. It does not touch the files in the folder. |
| `git checkout -- .` | Makes the files in the folder match the index, so the code becomes the new version. It overwrites any hand edit to a tracked file and restores a deleted one. It does not delete files git does not track: the database, backups, `hub/`, logs, uploads and the Python environment stay. |
| `sudo systemctl restart edtech-tutor` | Stops and starts the web application. In-flight work is lost; the in-memory queues and limits reset. It does not restart the model server. |
| `until ... /livez` | Waits until the web process answers. |
| `/readyz`, `/api/warmup` | `/readyz` should show `{"ok":true}` (HTTP 200). `/api/warmup` shows `ready: true` when the first answers will be fast again; wait for it before a class. |

What the upgrade does not do, and what to do about it:

- **New packages, units and settings.** It does not install new Python packages (`requirements.txt`), update the systemd unit files or add new settings to `/etc/okae/tutor.env`. If `CHANGELOG.md` says a dependency or a setting changed, run `sudo bash deploy/pi/setup.sh` afterwards; it is idempotent and merges new settings.
- **Re-running `setup.sh` re-creates the access-point configuration.** The script installs the hostapd file again and writes a new Wi-Fi password: the one you type, or a random one that is not printed. Every device must rejoin, and the credentials card may no longer match. Read the new password with the `grep` in section 1.
- **Database changes** are applied by the application at start. `app/models/database.py` runs additive column changes and numbered non-additive migrations once each (`schema_versions`). Going back to older code after a non-additive migration is UNVERIFIED; restore a backup if the old version misbehaves.
- **Removed files.** Files that an upgrade removes upstream remain on disk as stray untracked files. They are normally harmless.
- **Hand edits.** Anything you changed by hand in a tracked file is lost. Keep local settings in `/etc/okae/tutor.env`.
- **Do not restart Ollama** (`sudo systemctl restart ollama`) in school hours. A restart empties the model's prompt cache and the next answer is much slower; on the development box it was minutes, not seconds (project notes, not a repo document).

If `/readyz` does not turn healthy within a few minutes, read `journalctl -u edtech-tutor -n 60 --no-pager` and go to section 5.

---

## 5. Rollback

Use the commit you wrote down before the upgrade (`<old>`), or pick one from the list:

```bash
cd ~/open-edtech-ai-kit
git log --oneline -10
git reset --mixed <old>
git checkout -- .
sudo systemctl restart edtech-tutor
until curl -fsS http://localhost:3000/livez >/dev/null; do sleep 2; done
curl -s http://localhost:3000/readyz
```
`UNTESTED ON BOX`

What it does: the same three steps as the upgrade, pointed at an older commit. `git log --oneline -10` only lists. `<old>` is a commit id such as `8df2180`; a branch name such as `origin/main` would take you forward again.

What it does not do: it does not undo database changes the newer version made, does not restore packages or settings the newer version required, and does not restore data. For data, use a backup (section 6).

---

## 6. Backup and restore

Three things are called backup. Know which one you are using.

| Name | What it is | Encrypted | Use |
|---|---|---|---|
| Console, **Backup & restore** | Downloads one `okae-backup-<date>.okae` file | Yes, with a passphrase you choose | The supported backup. Before an upgrade, a re-flash or a move. This file is the durable copy. |
| Weekly automatic backup | `okae-backup.timer` writes `data/backups/okae-<date>.okae` on Sundays at 03:00, or shortly after the next start if the box was off; keeps the newest 4; checks that each one opens | Yes, with `/etc/okae/backup.passphrase` | A safety net only. It sits on the same card as the database and its key, so it does not survive a card failure or a theft. |
| `scripts/backup.sh` | Copies `tutor.db` and the session secret | **No** | Deprecated. It exits with code 2 and does nothing unless `OKAE_ALLOW_PLAINTEXT_BACKUP=1` is set, and then writes the children's records unencrypted. Do not use it. |

### 6.1 Make a backup from the console

Console, **Backup & restore**, **Download backup**. Choose a passphrase of at least 10 characters made of four separate words (or three words of 16 or more characters); one or two words, keyboard runs and repeats are refused (`app/main.py` `api_admin_backup_export` calls `okae_vault/passphrase_policy.py`). Save the file somewhere that is not the box. An older backup still restores with its original passphrase. `UNTESTED ON BOX`

What it does: runs the export on the box, sends you the file, deletes its temporary copy and writes an audit entry. It is limited to 3 a minute.

What it does not do: it does not store your passphrase anywhere. **If you lose the passphrase, nobody can open the backup** (`scripts/okae_data.py`, docstring). Write it on paper and keep it away from the box and apart from the file.

### 6.2 Make or check a backup by command

Put the passphrase in a file only you can read, so it never appears in the command or the shell history:

```bash
cd ~/open-edtech-ai-kit
umask 077
read -rs -p "Backup passphrase: " P; printf '%s' "$P" > /tmp/okae-pp; unset P; echo
PYTHONPATH=. .venv/bin/python -m scripts.okae_data export --out ~/okae-backup.okae --passphrase-file /tmp/okae-pp
PYTHONPATH=. .venv/bin/python -m scripts.okae_data verify --in ~/okae-backup.okae --passphrase-file /tmp/okae-pp
shred -u /tmp/okae-pp
```
`UNTESTED ON BOX`

The tool has three subcommands, and these are their only options (`scripts/okae_data.py` `main`):

| Subcommand | Options | Effect |
|---|---|---|
| `export` | `--out`, `--passphrase-file` | Writes a SQLCipher file keyed to your passphrase, mode 0600, containing every table the tool lists. A guard test fails if a table is missing (`tests/test_backup_covers_every_table.py`). |
| `verify` | `--in`, `--passphrase-file` | Opens the file with the passphrase and checks it. Changes nothing. |
| `import` | `--in`, `--passphrase-file`, `[--replace]` | Restores (section 6.3). |

Neither `export` nor `verify` stops the service. Run them as the install user so the database key is readable.

### 6.3 Restore

After a re-flash, or on a replacement box, first finish the setup path in section 2 so that a teacher exists.

**From the console.** **Backup & restore**, **Restore**, choose the `.okae` file, type the passphrase. The route verifies the file with your passphrase and only then replaces the data (`api_admin_backup_restore`). On success it asks everyone to sign in again. It is limited to 2 a minute.

**By command:**

```bash
cd ~/open-edtech-ai-kit
PYTHONPATH=. .venv/bin/python -m scripts.okae_data verify --in ~/okae-backup.okae --passphrase-file /tmp/okae-pp
PYTHONPATH=. .venv/bin/python -m scripts.okae_data import --replace --in ~/okae-backup.okae --passphrase-file /tmp/okae-pp
```
`UNTESTED ON BOX`

What `import --replace` does: copies the current database to `data/tutor.db.pre-import-<stamp>` (mode 0600), deletes the rows of every backed-up table on the box, then loads the backup's rows. Without `--replace` the tool refuses if the box already holds student messages, so that it cannot overwrite the wrong child's records.

What to expect afterwards:

- **Accounts come from the backup.** The `users` table is one of the restored tables, so the teacher account and its password are the ones in the backup, not the ones you created before the restore. Check that you can sign in.
- **The pre-import snapshot stays on disk** and holds the previous data, children's records included. Delete it once you are sure you do not need it.
- **Deleted students return.** A restore brings back any student deleted after the backup was made. If you deleted a student's data on purpose, delete the student again (section 17).

---

## 7. Lost teacher password

Run on the box, in the repo, as the install user. Not as root and not as another user: the database key `/etc/okae/db.key` is readable only by the install user.

```bash
cd ~/open-edtech-ai-kit
PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Mrs. Patel" --reset-password
```
`UNTESTED ON BOX`

Type the new password at the prompt, twice. In a terminal the script asks with no echo, so the password appears in neither the process list nor the shell history. The name is the only argument; the options are `--grade` (a label) and `--reset-password` (alias `--reset-pin`) (`scripts/create_admin.py`).

**Never put the password on the command line.** If you must script it, pipe it on standard input from a file you created under `umask 077`:

```bash
PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Mrs. Patel" --reset-password < ~/pw
```

Do not use `echo` with the password typed in; that lands in the shell history.

The new password must be 12 to 128 printable characters, include a letter and a digit, and not be on the common-password list.

What it does: finds the account by name (case does not matter), replaces its password hash, sets its role to teacher and prints `OK: updated`. If the name does not exist, it creates a new teacher with that name. Without the flag, an existing name is refused (exit code 2).

What it does not do:

- **It does not unlock the account.** Five wrong guesses lock an account for 15 minutes (`app/services/auth.py` `LOGIN_MAX_FAILS`), and the reset does not clear that counter. Wait 15 minutes.
- It does not clear a "must change password" flag and does not sign out sessions that are already open.
- It writes no audit entry.
- **It does not check who the name belongs to.** Given a student's name, it turns that student into a teacher with full access to every child's records. Type the name exactly and use it only for a teacher. A student's PIN is reset in the console (section 17.1).

---

## 8. A panic alert

**What the child sees.** A calm message written in code, not by the model, in the child's language where a language pack exists, followed by help lines: the ones you entered under Safety contacts, else a deployer setting (`OKAE_HELPLINE_TEXT`), else a short built-in block. No number is invented for a country that could not be verified. The message tells the child to speak to a trusted adult and, for some kinds of disclosure, says the teacher will be told (`app/services/panic.py`, `app/services/safety_round2.py`). The model is not asked. A short follow-up message within ten minutes gets the care reply again.

**What the teacher sees.** A banner on the console: "URGENT safety alert(s) need your attention now", with a separate line for critical distress signals, counted across your students. The Safety feed below it lists events with panic first.

- **An open, signed-in console checks every 30 seconds.** The banner appears without a reload, and the count also shows in the browser tab title, for example "(1)" and a warning sign before "Teacher", so a console left in a background tab still shows it (`app/static/js/alert_watch.js`).
- **There is no sound, email, text message or other push.** Nothing tells you unless a console is open.
- **A quiet console eventually signs out.** A teacher session lasts through `OKAE_TEACHER_IDLE_TIMEOUT_MIN` minutes without a click or a keystroke: 480 by default, and never shorter than the student limit `OKAE_IDLE_TIMEOUT_MIN` (15 on the shipped Pi profile, 60 when unset). The alert check does not count as activity.
- **If the console cannot check, it says so.** After two failed checks it shows "Safety alerts are not being checked right now" and "(!)" in the tab title. Reload the page or sign in again.

Check the console at the start and end of every lesson.

For each event the feed shows the severity, the type, the time, what the system did, and three controls:

| Control | What it does | What it does not do |
|---|---|---|
| **Context** | Shows the three messages before and after the event from the child's chat, so you can read what was said | It reads the chat; it does not copy it anywhere |
| **Mark reviewed** | Records that you reviewed it, with your name and the time; wipes the stored excerpt, if any; replaces the detailed type with "reviewed" | Does not delete the chat. Does not mean the matter is resolved. Does not notify anyone |
| **I escalated this** | After a confirmation ("Have you escalated this event to the appropriate authority?"), records a permanent, separate entry that you reported it | Does not report anything for you. It is a record, not a transmission |

By default the log stores none of the child's text (the excerpt switch `OKAE_SAFETY_LOG_RETAIN_EXCERPT` is off). You read the words in **Context**. If the chat has been deleted, there is nothing to read.

**Who to tell.** The code names nobody. Follow your school's safeguarding policy and the law that applies to you: normally your designated safeguarding lead or school counselor, then the authority your law requires. Do not rely on the device to alert a person. Do not confront the child with the log. Keep the console on a screen others cannot see.

If an event looks like a false alarm (a story, a history lesson), still mark it reviewed so the banner clears.

---

## 9. Corrupt or locked database

**Signs.** The one-tap line "Student records" fails; sign-in fails for everyone; `/readyz` shows the database probe failing; the log has `database is locked`, `file is not a database` or `database disk image is malformed`.

**"database is locked".** The application waits 5 seconds for a write lock before giving up (`app/models/database.py` `busy_timeout`). Short bursts are normal under load. If it persists, something else holds the file: a script you ran by hand, a backup or a stuck process. Restart the service:

```bash
sudo systemctl restart edtech-tutor
```
`UNTESTED ON BOX`

What it does: stops and starts the web application, releasing its connections. It does not touch the data.

**"file is not a database".** Usually not damage: a program is opening the encrypted file without the key, for example a script run as the wrong user that cannot read `/etc/okae/db.key`. Run scripts as the install user. If the key file is missing or empty, nobody can open the database; restore from a backup.

**Suspected corruption.** Stop writing first, keep the damaged file, and check it. This check is not an existing script; it is built from the application's own connection function:

```bash
sudo systemctl stop edtech-tutor
cd ~/open-edtech-ai-kit
PYTHONPATH=. .venv/bin/python -c "from app.models.database import _connect; c=_connect(); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
```
`UNTESTED ON BOX`

What it does: opens `data/tutor.db` with its key and runs SQLite's own integrity check. It prints `ok` or a list of problems and changes nothing.

If it prints anything but `ok`:

1. Do not delete the file. Copy `data/tutor.db*` aside (`tutor.db`, `tutor.db-wal`, `tutor.db-shm`).
2. Confirm the newest backup opens with `verify`, then restore it (section 6.3).
3. Start the service: `sudo systemctl start edtech-tutor`.

Data written since that backup is lost. The weekly backups are at most a week old.

---

## 10. The Pi will not boot

Look at it in this order:

1. **Power.** Use the official 27 W USB-C supply. A weak supply produces under-voltage that looks like heat or random hangs (`deploy/pi/README.md`, "Hardware"). The flight recorder logs the firmware's under-voltage flag (`app/services/blackbox.py`).
2. **Lights and screen.** No red light: power. Red but no green activity: the card is not being read; re-seat it. With a monitor attached, read the last message.
3. **Card in a computer.** The boot partition (`bootfs`, a plain FAT drive) mounts on Windows and macOS. On a seeded device it holds `OKAE-CREDENTIALS.txt` with the Wi-Fi and teacher passwords (section 2). The data partition is Linux-only and the database on it is encrypted; do not copy the database off the card except as part of a backup.
4. **Re-flash.** If the card is damaged, flash a fresh image, follow the setup path in section 2 and restore your latest downloaded backup (section 6.3). The weekly backups were on the damaged card; the file you downloaded is what saves you.
5. **After it boots again.** The next start writes a summary of how the previous run ended, with the worst temperature, memory and under-voltage numbers, into the log (`blackbox_previous_run`, `app/services/blackbox.py`). Read it with `journalctl -u edtech-tutor | grep blackbox_previous_run`. `UNTESTED ON BOX`

---

## 11. Over-temperature

The meter on the chat screen and `/api/thermal` (no sign-in, no student data) report the processor temperature and a zone. Thresholds from `app/services/thermal.py`:

| Temperature | What happens |
|---|---|
| 68 C and above | New answers are gently staggered. |
| 72 C and above | New answers are held until the temperature is back under 63 C. After a pause of at most 45 seconds the answer is let through anyway. |
| 80 C and above | The screen shows a hard warning. |
| About 82 to 85 C | The processor's own limit. |

```bash
curl -s http://192.168.4.1:3000/api/thermal
```
`UNTESTED ON BOX`

What it does: prints the temperature and thresholds as JSON. It changes nothing.

If the temperature is high, check that the active cooler is fitted and spinning (the Pi 5 Active Cooler is required, `deploy/pi/README.md`), that the vents are clear, that the room is not hot, and that the fan service is running: `systemctl status okae-fan-curve` (`deploy/pi/systemd/okae-fan-curve.service`). `UNTESTED ON BOX` The one-tap "Temperature" line gives a plain verdict. A weak power supply imitates heat (section 10).

---

## 12. Wi-Fi and access point problems

Two access-point mechanisms exist. The installer sets up the units `edtech-hotspot`, `hostapd` and `dnsmasq` (`deploy/pi/systemd/edtech-hotspot.service`, `deploy/pi/network/`). A seeded device, and a box switched with `deploy/pi/enable_ship_mode.sh`, use a NetworkManager connection named `okae-ap` instead. Which of the two a given box uses is not confirmed from the scripts; these two commands show it.

```bash
systemctl status edtech-hotspot hostapd dnsmasq --no-pager
nmcli connection show
```
`UNTESTED ON BOX`

What they do: show whether each unit is running and list the NetworkManager connections. They change nothing.

Common causes and fixes:

| Symptom | Cause and fix |
|---|---|
| The network is not visible | Check the name. An installed box broadcasts `AI-Tutor`; a seeded device broadcasts `AI-Tutor-<four characters>`, as written on its credentials card (section 2). |
| Cannot join | Wrong password. It is the same for every device on one box; read it as in section 1 or from the credentials card. |
| Joined, but the page does not open | Use the number, `http://192.168.4.1:3000`. Stock Android phones do not resolve `tutor.local`. |
| The page opens, sign-in says "Cross-origin request rejected" | The browser is using an address the box does not recognize. The box accepts the addresses in `OKAE_ALLOWED_ORIGINS` (shipped: `http://192.168.4.1:3000`, `http://tutor.local:3000`, `http://tutor:3000`, `http://localhost:3000`) and its own private IP address; other names are refused on purpose. Use the number. |
| Two devices cannot see each other | By design. Client isolation is on (`ap_isolate=1`). |

**Restart the access point:**

```bash
sudo systemctl restart edtech-hotspot
```
`UNTESTED ON BOX`

What it does: takes `wlan0` down and up and restarts `hostapd` and `dnsmasq`. Every connected device drops and must rejoin. If you are connected by SSH over that same Wi-Fi, you lose your session. It does not change the password or the name.

**Locked out of SSH on a ship-mode box.** With a keyboard and monitor on the box: `sudo bash deploy/pi/enable_dev_mode.sh "HomeWiFi" "home-wifi-password"` (from the script header). It stops the access point and joins your home Wi-Fi so that SSH works. Caution: the password you type lands in the command history and the process list. `UNTESTED ON BOX`

**The Wi-Fi country code.** The access point follows the country in `/etc/hostapd/hostapd.conf`. To change it, set `OKAE_WIFI_COUNTRY` and re-run `setup.sh` (`tests/test_wifi_country.py` covers that block). Re-running also replaces the Wi-Fi password (section 4).

---

## 13. Disk full

**Signs.** `/readyz` fails the disk probe below 100 MB free. The one-tap "Storage" line warns under 3 GB and fails under 1 GB (`app/services/self_check.py`, `DISK_WARN_GB`, `DISK_FAIL_GB`). Uploads are refused with "Not enough free disk space". The database cannot write, which can lose a safety event (`docs/THREAT_MODEL.md`, R-4).

Find what is big. These commands only read:

```bash
df -h /
du -sh ~/open-edtech-ai-kit/data/* ~/open-edtech-ai-kit/curriculum/uploads 2>/dev/null | sort -h
journalctl --disk-usage
```
`UNTESTED ON BOX`

Then free space in this order, safest first:

1. **Old `data/tutor.db.pre-import-*` snapshots** (left by section 6.3). Each holds an old copy of children's records. Delete them only once you hold a good downloaded backup.
2. **Uploaded textbooks you no longer need.** Console, Library, delete (`/api/library/delete`). This frees the file and its index entries.
3. **`data/backups/`.** The service keeps only the newest 4. Copy the newest off the box before deleting any.
4. **The system journal.** The installer caps it at 200 MB; check `journalctl --disk-usage` first.

Never delete `data/tutor.db`, `data/tutor.db-wal`, `/etc/okae/db.key` or `data/session.secret`. Without the key nobody can open the live database. A full disk is a reason to move to a larger card, not to delete data.

---

## 14. Memory pressure

The application checks free memory every minute. Below 300 MB available (`OKAE_MEM_PRESSURE_FREE_MB`, default 300) it tells the model server to unload the model, at most once every 10 minutes, and logs `memory_pressure_evict` (`app/main.py` `_memory_monitor_loop`). The next answer reloads the model and is slow; answers are fast again after that.

```bash
free -m
journalctl -u edtech-tutor --no-pager | grep memory_pressure
```
`UNTESTED ON BOX`

What they do: show memory and any eviction events. They change nothing.

**Causes named in the settings file.** The full camera model (`OKAE_VISION=1`) loads about 2.4 GB and evicts the text model; voice adds about 350 MB while in use (comments in `deploy/pi/tutor.env.example`).

**Fix.** Keep the camera on `ocr` or `0` (section 16) and keep the shipped settings. If memory will not settle, restart the service (`sudo systemctl restart edtech-tutor`). Do not raise the retrieval or history settings above the shipped profile (4 passages of 350 characters, a 4,096-token context) without a measurement.

---

## 15. Model missing

**Signs.** The one-tap line "The AI model" fails. A child who asks a question sees a fixed sentence asking them to try again in a moment, never the error itself (`tests/test_chat_stream_error.py`). `/readyz` shows the model probe failing, with `model_resident: false` when you are signed in.

```bash
ollama list
ollama pull granite4.2:3b
```
`UNTESTED ON BOX`

What they do: `ollama list` shows what the model server holds. `ollama pull granite4.2:3b` downloads the C1 tutor model (about 2.2 GB; C2 uses `gemma4:e4b-it-q4_K_M`) from the internet. The tag comes from `OLLAMA_MODEL` in `app/config.py` and from the installer. Neither command changes settings or restarts anything.

A box in ship mode has no internet. Connect it first (`deploy/pi/enable_dev_mode.sh`, section 12), or run `sudo bash deploy/pi/setup.sh` on a network that has internet. If `ollama` itself is not running, check it with `systemctl status ollama --no-pager` and start it with `sudo systemctl start ollama` (outside school hours; see section 4). The first answer after the model loads is slow. `UNTESTED ON BOX`

Do not pull a different model to "improve" answers. The settings, the safety behavior and the measurements are for the edition's own model (`granite4.2:3b` on C1); changing the model is a decision for the owner of the deployment.

---

## 16. Camera and voice

**What the shipped file sets** (`deploy/pi/tutor.env.example`): camera `OKAE_VISION=0` (off), voice `OKAE_VOICE=1` (**on**). The camera is off by default; voice is not. The teacher can also switch each one per student in the console.

**Turn the camera on, in the Pi-sized mode.** This mode reads printed text. It reads handwriting poorly and diagrams not at all, and a photo with no readable text gets an honest reply (`tests/test_camera_ocr.py`).

```bash
sudo apt install tesseract-ocr tesseract-ocr-spa
sudoedit /etc/okae/tutor.env
sudo systemctl restart edtech-tutor
```
`UNTESTED ON BOX`

What they do:

1. The first line installs the text reader and its Spanish data (needs internet). `setup.sh` already installs the reader with its English data.
2. In the editor, change the line `OKAE_VISION=0` to `OKAE_VISION=ocr`. Keep comments on their own lines: the service reads this file as is, and a `#` after a value becomes part of the value and breaks it (a warning in the file itself).
3. The restart applies the change.

What they do not do: they do not enable the camera for a student whose camera flag the teacher turned off. `OKAE_VISION=1`, the full vision model, is for hosts with more memory: it needs the vision model, which uses about 2.4 GB and can push the box into memory pressure (section 14).

The phone's own camera button works. A raw iPhone HEIC photo is refused with a message to use the camera button or save as JPEG (`tests/test_camera_real_files.py`).

**Turn voice off** (for example under a school voice-privacy rule): set `OKAE_VOICE=0` in the same file and restart. The microphone button disappears and `/api/voice/*` answers 403.

**Voice on phones.** A phone browser allows the microphone only on a secure (HTTPS) page. Over the classroom network's plain HTTP, voice input works on the device's own screen and not on phones (`deploy/pi/README.md`, "Known limit").

---

## 17. Student PIN reset, and deleting a student's data

### 17.1 A student's PIN

- **The child has forgotten the PIN.** Console, the student's row, **PIN**. Confirm, and the console makes a new four-digit PIN and shows it once; tell the child privately. The reset also clears a wrong-guess lockout, keeps the child's history, and writes an audit entry that never holds the PIN (`/api/admin/students/<id>/reset-pin`, `tests/test_teacher_pin_reset.py`).
- **The child is locked out by wrong guesses.** Five failures lock the account for 15 minutes. The student's row then shows "PIN lockout" and an **Unlock** button (`/api/admin/students/<id>/unlock-login`). Unlock clears the counter and does not change the PIN.
- **Do not** use `scripts.create_admin` on a student's name: it makes that student a teacher (section 7).

### 17.2 Delete a student and their data

Console, the student's row, **Delete**. The prompt reads that the student "and ALL their data will be removed. This cannot be undone." It is limited to 5 a minute. `UNTESTED ON BOX`

**What it removes** (`app/services/admin.py` `delete_student`, foreign keys in `app/models/database.py`): the account and, through cascade, the student's sessions, messages, insights, mastery, quiz and exam results, vocabulary, review schedule, teacher notes, projects, learning-profile versions and suggestions, and teacher assignments, plus the student's document-visibility rows. It writes an audit entry holding the name and grade.

**What it does not remove:**

| Kept | Detail |
|---|---|
| Safety events | The rows stay with the name detached (`user_id` becomes empty). The event type, time and category remain, and any stored excerpt remains until the 30-day purge. Your school decides how long safeguarding records are kept. |
| The audit log, and deletion and export records | They keep the name by design. |
| Backups | The weekly files in `data/backups/` (up to 4 weeks), any backup you downloaded, and any `data/tutor.db.pre-import-*` snapshot still contain the child. Delete those, or let the four-week rotation expire the weekly files. A restore brings the child back. |
| The log | `journalctl` lines written earlier may carry the name. |

No test verifies that no row of any table survives a delete: `tests/test_smoke.py::test_admin_delete_student_purges_pdf_visibility` covers only the visibility rows, and the cascade list above is read from the schema.

**A child's own requests.** A child can ask for deletion from their own account. It is scheduled for 7 days later and is canceled by signing in again before then (`app/main.py` `api_me_delete`); a teacher account cannot be removed this way. A child can also download their own data as a file (`/api/me/export.json`).

---

## 18. Quick reference

| Task | Where | Section |
|---|---|---|
| Is it healthy? | Console, "Is everything working?" | 3 |
| Upgrade | `git fetch origin`, `git reset --mixed origin/main`, `git checkout -- .`, restart, wait | 4 |
| Back out | The same three steps at an older commit | 5 |
| Backup before anything risky | Console, Backup & restore, Download backup | 6.1 |
| Teacher locked out | `scripts.create_admin "<name>" --reset-password` (typed at the prompt) | 7 |
| Panic banner | Console, Safety feed, Context, Mark reviewed, I escalated this | 8 |
| Student locked out | Console, student row, Unlock | 17.1 |
| Student forgot PIN | Console, student row, PIN | 17.1 |
| The encrypted build is locked | Plug in the school stick and restart, or type the passphrase on the locked page | 20.4 |
| The encrypted build, lost stick, passphrase or both | `okae-vault add-stick`, `set-passphrase`, the recovery key | 20.5 to 20.7 |

## 19. Not covered here

Image building beyond a pointer, kiosk (HDMI) setup, the partner browser flow and curriculum ingestion (`deploy/pi/README.md`); TLS and firewall configuration (not shipped; `deploy/pi/SECURITY_BEFORE_PILOT.md`); the standard build's key, which stays on the card (the encrypted build holds it off the card, section 20); and anything about the school's own safeguarding process.

---

## 20. The encrypted build

The encrypted build keeps student data in an encrypted volume whose key is not on the card. The design and the reasoning are in `docs/KEY_MANAGEMENT.md`. Everything here applies only to a device flashed from an image built with `--encrypt` (flavor suffix `-box3`); a standard device has none of these commands.

**What was tested, and on what.** The commands below were run in a 2-CPU, 2 GB Ubuntu 24.04 arm64 virtual machine on 2026-11-16, with loop devices standing in for USB sticks: 24 of 24 volume checks with real `cryptsetup` 2.7.0, and a boot journey with the real units and the real `sudo` rule across three reboots (11 of 11 install and provisioning checks, 13 of 13 locked-boot checks, 5 of 5 stick-present checks). 81 unit tests ran against a model of `cryptsetup` on macOS. Not run: a real Raspberry Pi, a real USB stick, power loss in the middle of a write, the HDMI kiosk showing the locked page, the reveal page on a real screen, Raspberry Pi OS. The prototype ran in that virtual machine instead of the reference device.

**Where things live on the encrypted build.**

| What | Path |
|---|---|
| The encrypted volume (LUKS2 file container, 4 GiB by default) | `/var/okae/vault.img` |
| Where it is mounted | `/srv/okae-vault` |
| Which key slots exist (stick ids and labels, never a key) | `/etc/okae/vault.json` |
| Settings the boot units read, and the database path | `/etc/okae/vault.conf`, `/etc/okae/vault.env` |
| Wrong-guess counter for the locked page (outside the volume, so it works while locked) | `/var/lib/okae-vault/attempts.json` |
| The helper (root-owned copy of the package) | `/usr/local/sbin/okae-vault`, `/usr/local/lib/okae-vault` |

Inside the volume: the database and its write-ahead log, the session secret, `db.key`, the backup passphrase, the weekly backups, telemetry, logs and teacher uploads. The usual paths in the table at the top of this runbook still work; they are bind mounts onto the volume. While the volume is locked, those paths on the card are empty, mode 000 and immutable, so a write to one fails. The curriculum index, models and voices are outside the volume.

Every `okae-vault` command below runs as root through `sudo`. Secrets are read from standard input as one JSON object, never from the command line. Do not type a passphrase or recovery key inside the command itself.

### 20.1 Build the image

On the golden master, as for section 1, add `--encrypt`:

```bash
sudo bash deploy/pi/build_image.sh <flavor> --encrypt
```
`TESTED IN VM, UNTESTED ON BOX` (the install step it runs, `deploy/pi/vault/install_vault.sh`, was run in the VM; `build_image.sh --encrypt` itself was not run end to end)

What it does: runs `install_vault.sh` with `OKAE_ENCRYPT=1`, which installs the root-owned helper, the units, a `sudo` rule that allows the locked page's user exactly two commands, an in-memory journal (`Storage=volatile`, `rsyslog` disabled and masked) and no disk swap (`dphys-swapfile` masked; memory-only zram is left alone), then writes `/etc/okae/encrypt.flag`. The image name ends in `-box3`. It creates no volume: each device makes its own at first boot. The installer refuses on a device that already has a volume, because every clone would share its keys.

### 20.2 First boot, with one stick

Before the first power-on, plug in exactly one USB stick formatted FAT32. The first boot does not format it; it writes one file, `okae.key`, and labels the stick `OKAE-KEY`. With none or more than one FAT32 stick, first boot logs an error, creates nothing and stops; plug in the right number and restart.

What happens: the device writes the key to the stick and reads it back before it formats anything, creates the volume with the stick in slot 0 and a recovery key in slot 1, then shows the recovery key on its own screen.

### 20.3 Write down the recovery key

The recovery key is 52 base32 characters in groups, plus a 4-character check group. It is shown once, on the device's own screen only (the page refuses any other computer), and the tutor does not start until you type its last four characters to confirm. Write it on paper and give it to the person who keeps recovery keys for the school. Do not photograph it and do not save it on a computer. After confirmation it is overwritten and cannot be shown again.

### 20.4 Daily use, and a locked device

Plug the stick in and power on. The device waits up to 20 seconds for the stick, unlocks itself and starts the tutor with no step from you. A clean shutdown closes the volume after the tutor has stopped. Store the stick apart from the device.

Check the state:

```bash
sudo okae-vault status
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: prints JSON with whether the volume is open, how many sticks it knows, whether a passphrase is set and whether the recovery key was shown. It changes nothing.

**No stick at power-on.** The device stays locked. The tutor does not start. A page on port 3000 (on the device's screen and on the Wi-Fi) shows one field, "Passphrase or recovery key", and no student data. Two ways out:

- Plug in the school stick and restart the device.
- A teacher types the passphrase in the field. A right answer starts the tutor within a moment and the data is back.

The page gives the same answer to every wrong guess and takes at least 2 seconds to answer. After 4 free tries the wait is 30 seconds and doubles each time to 15 minutes; a guess made during a wait is not looked at. The counter is kept outside the volume and survives a restart. A device that has no passphrase yet cannot be unlocked this way, only by the stick or the recovery key.

### 20.5 A lost stick

Unlock with the passphrase (section 20.4), then make a new stick and remove the old one. Plug in a FAT32 stick (not the lost one) and find its device name, for example `/dev/sda1`:

```bash
lsblk -o PATH,LABEL,FSTYPE
read -rs -p "Passphrase: " A; echo
printf '{"authority":"%s"}' "$A" | sudo okae-vault add-stick --stick /dev/sda1 --label "Spare stick"
unset A
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: writes a new key file to the stick, reads it back, adds it to the volume and proves it opens the volume. The prompt keeps the passphrase out of the process list and the shell history; avoid double quotes and backslashes in it. If another school stick is plugged in, leave `authority` out and send nothing: `sudo okae-vault add-stick --stick /dev/sda1 < /dev/null`. At most 4 sticks are kept; the aim is two, one kept off site. The command prints the new stick's id.

Then remove the lost stick. Its id is the 16-character `ref` of the stick entry in `/etc/okae/vault.json` (the label tells you which):

```bash
sudo cat /etc/okae/vault.json
read -rs -p "Passphrase: " A; echo
printf '{"authority":"%s"}' "$A" | sudo okae-vault revoke-stick --id <id>
unset A
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: removes that stick's key slot; the stick no longer unlocks anything. A stick cannot remove itself, and the command refuses if the device would be left with no stick and no passphrase.

### 20.6 A lost passphrase, or setting one

With the school stick plugged in, set a new passphrase. It must be at least 10 characters. Avoid double quotes and backslashes in it, because it travels as JSON. A prompt keeps it out of the process list and the history:

```bash
read -rs -p "New passphrase: " N; echo
printf '{"new":"%s"}' "$N" | sudo okae-vault set-passphrase
unset N
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: with no `authority` in the input, the plugged-in stick proves you may do this; the new passphrase is added, proved, and only then does the old one stop working. The passphrase slot uses argon2id at 256 MiB. A device built with a stick and no passphrase has none until you run this: the passphrase is not set by the setup wizard.

### 20.7 Lost stick and lost passphrase

Use the recovery key. Type it in the locked page's field; it opens the volume. Then, with the key as authority, make a new stick and a new passphrase (20.5 and 20.6, with `"authority"` set to the recovery key), and replace the recovery key, because whoever saw the old one still holds it:

```bash
read -rs -p "Recovery key or passphrase: " A; echo
printf '{"authority":"%s"}' "$A" | sudo okae-vault rotate-recovery
unset A
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: adds a new recovery key, proves it, removes the old one, and writes the new key for the one-time page, as at first boot. The command prints that the key will be shown on the device screen. UNVERIFIED: how that page is brought up on a running device after a rotation; the VM check covered the slot change, not the display.

**If the recovery key is also lost,** the data cannot be read by anyone. The way back is a downloaded backup (section 6.1) and a new device or a re-flash.

### 20.8 Moving a device that already has data

**For a device that already holds student data, the recommended path is: export (section 6.1), flash an encrypted-build image, import (section 6.3).** On flash media an overwrite does not reach every physical block, so the old plaintext can survive on the card after an in-place move.

The in-place move exists for a device whose data you can accept that for. Stop the tutor first (`sudo systemctl stop edtech-tutor`; the command refuses while it runs), with the volume open:

```bash
sudo okae-vault migrate
sudo okae-vault migrate-undo
sudo okae-vault migrate-finalize
```
`TESTED IN VM, UNTESTED ON BOX`

What they do: `migrate` copies each folder into the volume and compares every file by SHA-256 with the original before anything moves, then sets the originals aside as `*.pre-vault` and binds the volume in their place. `migrate-undo` puts the originals back byte for byte, and refuses while a volume folder is still mounted over the originals, so that it cannot remove files from the volume. `migrate-finalize` overwrites the set-aside copies and removes them, and cannot be undone. Run it only after the tutor has run on the volume and you have checked the data.

### 20.9 Retiring a device

To wipe a card that is leaving the school:

```bash
printf '{"confirm":"ERASE THIS DEVICE"}' | sudo okae-vault retire
```
`TESTED IN VM, UNTESTED ON BOX`

What it does: closes the volume and erases every key slot. The data becomes unreadable to everyone, the recovery key included, in seconds. It cannot be undone. Download a backup first if anyone still needs the records.
