# Copying one device's card into another device

Use this to give a second device of your own the software, model and textbook index of a working one without reinstalling. The copy must carry none of the first device's students, keys or passwords. A copied card starts as an exact duplicate, so this procedure is a copy followed by a scrub, and the scrub is the part that matters. It takes about an hour, mostly copying.

To hand devices or an image to anyone else, do not use this procedure. Build an image with `deploy/pi/build_image.sh` ([`deploy/pi/README.md`](../deploy/pi/README.md), "Many devices from one").

## What the scripts remove

Both scripts read one shared list, `deploy/pi/scrub_lib.sh`, so an image and a copied card cannot disagree about what must go. Applied to a card, the list removes:

| Category | What goes |
|---|---|
| Student records | `data/tutor.db` with its `-wal` and `-shm` files, old database copies (`*.bak*`, `*.plaintext*`) and every weekly backup `data/backups/*` |
| Keys | The database key `/etc/okae/db.key`, the backup passphrase `/etc/okae/backup.passphrase`, `data/session.secret`, SSH host keys and the machine id |
| Encrypted volume (the encrypted build only) | `/var/okae/vault.img`, `/etc/okae/vault.json`, `/etc/okae/vault.env`, `/var/lib/okae-vault/attempts.json` and `/var/lib/okae-vault/recovery-shown` |
| Network identity | `OKAE_AP_SSID`, `OKAE_AP_PASS` and `OKAE_TEACHER_BOOTSTRAP_PASSWORD` in `/etc/okae/tutor.env`, `/etc/okae/wifi-credentials.txt`, the boot-partition copy `OKAE-CREDENTIALS.txt`, `/etc/hostapd/hostapd.conf`, saved Wi-Fi networks |
| Traces | `logs/`, `data/telemetry/`, `data/library_cache.json`, the system journal, shell history, old `tutor.env.bak*` copies |
| Teacher uploads | `curriculum/uploads/*`, unless `--keep-uploads` is given. `build_image.sh` also stops and asks for the word `WIPE`, with `OKAE_ALLOW_UPLOAD_WIPE=1` set, before it deletes uploads |
| First-boot marker | `/etc/okae/.firstboot-done`, so first boot gives the new device its own identity |

It also resets `OKAE_ALLOWED_ORIGINS` to the four classroom addresses, which first boot then keeps. `build_image.sh` additionally zero-fills free space so that deleted records cannot be read back from the image.

`--keep-students` (on `scrub_clone.sh`) keeps **one bundle**: the database, its key, its backups and the backups' passphrase (and, on the encrypted build, the volume files listed above). Use it only to move the same school's data to a new card. Never use it for a device that will serve a different class.

The first boot after a scrub generates a new database key, a new backup passphrase and a fresh classroom Wi-Fi.

`build_image.sh` changes the source card in place: it stops the tutor, deletes the items above from the running device, then reads the card. Run it on a device you can provision again, never on one holding a class's only records.

## What you need

- A new microSD card **the same size or larger** than the working device's card, of a good brand. A copy onto a slightly smaller card fails.
- A USB card reader.
- An HDMI screen and a USB keyboard for the second device. After the scrub it has no saved network, so the keyboard is the only way in until it restarts.

## Steps

Run every command from the repository folder (`cd ~/open-edtech-ai-kit`).

1. **Keep the second device's own data.** If it has been used with real students, sign in to its teacher console, press **Show advanced settings**, and under **Backup & restore** press **Download backup**. Take its old card out and keep it: it is the way back.

2. **On the working device, record which board is the original** (once):

   ```bash
   sudo bash deploy/pi/scrub_clone.sh remember-serial
   ```

   You should see `Recorded this board (<serial>) as the original.` The serial is written to `/etc/okae/master-serial`, which the copy will carry.

3. **Copy the card.** Put the new card in the USB reader on the working device and copy the internal card to it with a whole-card copier (on a Raspberry Pi OS desktop, *SD Card Copier* in the Accessories menu). From this moment until step 5 is finished, the new card holds every student's records. Do not let it leave your hands.

4. **Move the new card to the second device** and start it with the screen and keyboard attached. Keep the working device switched off or off the network while you do this: until the scrub, both answer to the same name and the same SSH identity.

5. **Scrub the copy, on the second device.** First the dry run:

   ```bash
   sudo bash deploy/pi/scrub_clone.sh
   ```

   You should see a list of lines beginning `would:` and, last, `Dry run only. Add --apply to do it.` Nothing has changed. Then:

   ```bash
   sudo bash deploy/pi/scrub_clone.sh --apply
   ```

   You should see the same list with each line beginning `done:` and, last, `Done. Reboot this box; it starts as a new device.` Do not reboot yet.

   | If you see | It means |
   |---|---|
   | `REFUSED: this is the original board` | The card is in the working device. Nothing changed. Move it to the second device. |
   | `No record of the original board. Type the last 4 characters of THIS board's serial` | Step 2 was skipped. Type the four characters shown to continue, after checking you are on the second device. |
   | `Not confirmed. Nothing changed.` | The characters did not match. Run the command again. |

   Never add `--keep-students` for a device that will serve a different class. It keeps the working device's database and its key, with every student and chat in them.

6. **Check that nothing of the working device is left.** The scrub removes everything in the list above; this confirms it on the card. Each command should print nothing, or `No such file`:

   ```bash
   ls data/tutor.db data/session.secret data/backups/* /etc/okae/db.key /etc/okae/backup.passphrase /etc/okae/dev-box /etc/okae/.firstboot-done /boot/firmware/OKAE-CREDENTIALS.txt 2>&1 | grep -v "No such file"
   sudo grep -E '^OKAE_(AP_SSID|AP_PASS|TEACHER_BOOTSTRAP_PASSWORD)=' /etc/okae/tutor.env
   ```

   If anything prints, stop and do not restart. The copy still holds the working device's data.

   The scripts and a test that plants a secret in every sensitive file (`tests/test_scrub_completeness.py`, `tests/test_scrub_clone.py`) were written and run on a development machine. **They have not been run on a real card or image on the reference device.** Treat the first real use as a rehearsal on a card you can discard.

7. **Restart.**

   ```bash
   sudo reboot
   ```

   On this start `okae-firstboot` gives the device its own identity: a new database key, a fresh encrypted database with the account `teacher` and the ten seeded students, new SSH host keys, a hostname `okae-XXXX`, and a classroom Wi-Fi named `AI-Tutor-XXXX` with its own 10-character password. `XXXX` is the last four characters of this board's serial number.

8. **Read the new credentials** on the attached keyboard:

   ```bash
   sudo cat /etc/okae/wifi-credentials.txt
   ```

   You should see this device's Wi-Fi name and password, the address `http://192.168.4.1:3000`, and the teacher name `teacher` with a 12-character password. None of the three values should match the working device's. The same text is written to `OKAE-CREDENTIALS.txt` on the card's boot partition; delete that copy once the values are recorded somewhere safe.

9. **Sign in and check.** Join the new Wi-Fi from a phone or laptop, open `http://192.168.4.1:3000/admin`, and sign in as `teacher`. The console asks you to set your own password before anything else. Then press **Check the system** on the card **Is everything working?**. The **Backups** line reports `No automatic backup has been made yet.` because this device has not made one; download a backup from the console to start. Any other line that fails needs attention before the device is used. For a fuller check from a laptop on the device's Wi-Fi:

   ```bash
   OKAE_PREFLIGHT_TEACHER_PW_FILE=/path/to/password-file python3 scripts/preflight.py --base http://192.168.4.1:3000
   ```

## Stolen cards and the encrypted build

In the standard build the database key sits on the same card, so a copied card is a readable card until it is scrubbed. The encrypted build: student data in a LUKS2 volume whose key is kept off the memory card (a school USB stick every day, a teacher passphrase when the stick is absent, a recovery key held by the deploying team; the project holds no key). The default for shipping images (`deploy/pi/build_image.sh`), tested on a Linux virtual machine with the real encryption tools and, on 2026-12-11, through a full first boot, activation, power cycle and passphrase unlock on a real Raspberry Pi 5. Design: [`KEY_MANAGEMENT.md`](KEY_MANAGEMENT.md).

## Why the scrub matters

A copied card is the working device in every file. Unscrubbed, it joins your home Wi-Fi with your password, answers to the same SSH identity, signs sessions with the same secret, and shows the working device's students to whoever uses the copy. The board's serial number is the one thing a card cannot carry, which is how `scrub_clone.sh` tells the copy from the original and why it refuses to run on the original board.
