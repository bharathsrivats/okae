# Before a classroom pilot

The application is hardened. A device in a school is safe only if the deployment around it is too. This page separates what the kit does for you from what you must decide before children's data is on the device.

Nothing here was verified on your device. Check each item on the unit you will deploy.

## What the kit does without being asked

| Protection | How |
|---|---|
| The classroom Wi-Fi is closed | WPA2 with client isolation, always. The installer asks for a password or generates one and prints it |
| The first teacher account cannot be taken by a stranger | Where the setup wizard runs, it asks any phone or laptop for a one-time code that only the installer has seen; a seeded device gives its teacher a per-device password, never a published default |
| New students cannot add themselves | Sign-ups are closed until the teacher opens them |
| Student data is encrypted on the card | SQLCipher, with a key created at install |
| Nothing is sent anywhere | No telemetry; the model stack is forced offline in code |
| A child in crisis is answered and the teacher is alerted | In code, before any other check, with the school's own help lines |
| Requests from other sites are refused | Origin allow-list, plus the device's own address |
| Logs do not carry a child's words | Removed in the logger for every request |
| The service recovers by itself | Automatic restart, a readiness check on the model runtime, capped logs |

## Decide these before the pilot

**1. A device installed before WPA2 became the default may still broadcast an open network.** Run the installer again on it.

**2. Traffic on the classroom Wi-Fi is not encrypted beyond WPA2.** The application speaks plain HTTP. Anyone who holds the Wi-Fi password and can capture radio traffic could read a teacher's session cookie. Either put TLS in front of the application and set `OKAE_SESSION_COOKIE_SECURE=1`, or accept the risk for a closed classroom and keep the Wi-Fi password among staff.


**3. The encryption key is on the same card as the data.** Encryption defeats someone who copies the database file. It does not defeat someone who takes the whole card and can read its system files. The encrypted build, the encrypted build, closes that: student data sits in an encrypted volume whose keys are a school USB stick, a teacher passphrase and a recovery key, none of them on the card. It is the default for shipping images since 2026-12-11 (`--no-encrypt` builds an unencrypted image for development and testing only) and needs the key-custody decisions in `docs/KEY_MANAGEMENT.md`. On a standard device, the card's physical custody is the control. If you pilot the encrypted build, use the checklist below.


**4. No firewall is shipped.** A device on the classroom Wi-Fi can reach the tutor on port 3000 and can attempt SSH. The model runtime listens on the device only by its own default, which this kit does not set or check. Block SSH and port 11434 on the Wi-Fi interface before a pilot.


**5. The model runtime's installer is fetched without a checksum.** The version is pinned; the download is not verified. Likewise the tutor and speech models are downloaded once, at install, without pinning a revision. Install from a network you trust, or build one device carefully and image the rest.


**6. Enter the school's safety contacts.** In the setup wizard or the console: the help lines a child in distress should see, and the name of a trusted adult at school. Call each number yourself first. The kit ships no help line for a country it could not verify, and the console warns while this is empty.


**7. Keep a console open, and choose the sign-out time.** A safety alert reaches a teacher only through the console: there is no email, text message or sound. An open, signed-in console checks every 30 seconds and shows the count on the page and in the browser tab. The shipped profile signs an idle session out after 15 minutes (`OKAE_IDLE_TIMEOUT_MIN`); a signed-out console stops checking and says so. A short time protects an unattended screen. A long one keeps the alert watch alive through a lesson. Choose deliberately, and open the console at the start and end of every lesson.


## If the pilot uses the encrypted build

The encrypted build was tested on 2026-11-16 in a Linux virtual machine (Ubuntu 24.04 arm64, real `cryptsetup` 2.7.0, loop devices standing in for sticks), plus 81 unit tests against a model of `cryptsetup`. On 2026-12-11 a card flashed from the encrypted C1 image completed first boot, activation, a power cycle and a passphrase unlock on a real Raspberry Pi 5; the recovery-key unlock was proven on rehearsal cards, not yet on the Pi. Each item below names how you verify it on the unit you will deploy; run the commands as root with `sudo`, and see `docs/RUNBOOK.md` section 20 for the exact forms.

**B1. The image is the encrypted build.** Verify: the image name does not contain `UNENCRYPTED`; `/etc/okae/encrypt.flag` exists; `sudo okae-vault status` shows `"enabled": true`.

**B2. First boot ran with exactly one FAT32 stick.** Verify: `sudo okae-vault status` shows `provisioned` true, `open` true and `sticks` 1. With none or more than one stick, first boot stops and creates nothing.

**B3. The recovery key was written on paper and has a named keeper.** The key is shown once, on the device's own screen, and the tutor does not start until its last four characters are typed. Verify: `status` shows `recovery_shown` true; the keeper is named in your records; the key was not photographed or saved on a computer. Then prove the paper is right: restart with no stick plugged in, type the key on the locked page, and confirm the tutor starts.

**B4. A second stick exists and is kept off site.** Verify: `sudo okae-vault add-stick --stick <device>`, then `status` shows `sticks` 2, and a restart with only the second stick plugged in starts the tutor with no step from you.

**B5. A teacher passphrase is set.** It is not set by the setup wizard. Verify: `okae-vault set-passphrase` (at least 10 characters), then `status` shows `has_passphrase` true; restart with no stick, type the passphrase on the locked page, and confirm the tutor starts.

**B6. The stick is stored apart from the device.** Verify: by your own record of where each is kept; no command can check this. A stick stored with the device defeats the encryption.

**B7. A locked start was rehearsed.** Restart with no stick. Verify: the locked page answers on port 3000 (`curl -s http://192.168.4.1:3000/api/health` reports `"locked": true`), `systemctl is-active edtech-tutor` is not `active`, and a wrong passphrase is refused with the same message each time.

**B8. No student text is on the card in the clear.** Verify: type a unique phrase in a test chat, shut down cleanly, image the card on another computer and search the whole image for the phrase. Plant the same phrase in a plaintext file on the card as a control; the control must be found and the chat phrase must not. The virtual machine scan found 0 of the chat phrase and 4 of the control.

**B9. The hardware-only checks were run.** Not covered by the virtual machine: a real Pi, a real USB stick, power loss in the middle of a write, the locked page on the HDMI kiosk, the recovery-key page on a real screen, Raspberry Pi OS. Verify: run each on the unit and record the result before children's data is on it.

**B10. A device that already holds data was moved by export and import.** Verify: export (`docs/RUNBOOK.md` section 6.1), flash an encrypted-build image, import (section 6.3). The in-place `okae-vault migrate` leaves old plaintext on flash media that an overwrite does not reach.

## Accepted by design

- **An imaged device writes its first passwords to its boot partition.** The Wi-Fi password and the teacher's first password are written to `OKAE-CREDENTIALS.txt` so that a teacher can recover them from any computer. That partition has no file permissions: anyone who mounts the card can read the file. The teacher is asked to change the password at first sign-in. Delete the file afterwards, and treat the Wi-Fi password as known to whoever held the card before setup.
- **The first teacher can be created without a code from the device's own screen.** Whoever is at the device has it in their hands. Run the wizard straight after install.

Items 2 and 3 matter most for a deployment that holds children's data, and items 6 and 7 for the children themselves. They are left as decisions because each changes how the device is reached or how its key is kept.

The reasoning behind every line is in [`docs/THREAT_MODEL.md`](../../docs/THREAT_MODEL.md). The readiness check is `scripts/preflight.py`.
