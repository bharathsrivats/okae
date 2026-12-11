# OKAE: First-time Pi 5 setup walkthrough

You just assembled a Pi 5 and want to flash OKAE on it. Never done this before? Follow these steps in order. Each one is exactly one thing, no skipping ahead.

**You'll need**:
- Your Pi 5 (assembled, with PSU and SD card slot accessible)
- A 128 GB+ microSD card
- An SD card reader (USB) for your laptop
- Your laptop on the same Wi-Fi as the Pi (or an ethernet cable between them)
- About 90 minutes total (most of it waiting for downloads)

---

## STEP 1: Flash the base Pi OS to the SD card (on your laptop, 10 min)

1. Download **Raspberry Pi Imager** from <https://www.raspberrypi.com/software/> and install it.
2. Open Imager. Plug the SD card into your laptop's reader.
3. Click **CHOOSE DEVICE** → **Raspberry Pi 5**.
4. Click **CHOOSE OS** → **Raspberry Pi OS (other)** → **Raspberry Pi OS Lite (64-bit)**.
5. Click **CHOOSE STORAGE** → pick your SD card. (Warning: anything on it will be erased.)
6. Click **NEXT** → it will ask "Would you like to apply OS customisation settings?" → click **EDIT SETTINGS**.
7. In the customisation dialog:
   - **General** tab → set hostname to `okae` (or whatever you like)
   - Set username to anything that's **not** `pi` (Bookworm requires this: try your first name)
   - Set a password (you'll need this to SSH in)
   - Configure your Wi-Fi (SSID + password) so the Pi joins your network on first boot
   - Set the locale (timezone, keyboard layout)
   - **Services** tab → ✅ Enable SSH → "Use password authentication"
8. Click **SAVE** → **YES** → **YES** to start writing. Takes 5–10 min. Don't unplug the card.

When it finishes: eject the card, **slide it into the Pi 5**, and plug the Pi's USB-C power.

---

## STEP 2: Find the Pi's IP address on your network (5 min)

The Pi boots in ~60 seconds. Then it joins your Wi-Fi. To find its IP:

**Easiest**: open Imager again → there's a "**Use a hostname**" hint. Try `ssh YOUR_USERNAME@okae.local` from your laptop's terminal.

**If that doesn't work** (some routers don't do mDNS):
- Mac: open Terminal and run `arp -a | grep -i raspberry`: gives you the Pi's IP.
- Or: open your router's admin page → DHCP leases: the Pi shows up as "okae" or "raspberry".

Once you have the IP (e.g. `192.168.1.42`):

```bash
ssh YOUR_USERNAME@192.168.1.42
# (enter your password)
```

You should see a Linux shell prompt: `YOUR_USERNAME@okae:~ $`. Stay logged in for the next steps.

---

## STEP 3: Get the OKAE deploy artifact onto the Pi (15 min)

You have two paths. Pick **Path A** (the fast one).

### Path A: Copy the pre-built artifact from your laptop (RECOMMENDED: 10 min)

**On your laptop**, in the OKAE source directory:

```bash
cd open-edtech-ai-kit
bash scripts/prepare_deploy_artifact.sh
# Outputs: dist/okae-deploy-clean-<sha>.tar.zst (.tar.xz or .tar.gz when zstd is not installed), ≈5–15 GB
```

Wait for it to finish (3–5 min, most time is compressing the curriculum index). Then push it to the Pi:

```bash
scp dist/okae-deploy-clean-*.tar.* YOUR_USERNAME@192.168.1.42:/home/YOUR_USERNAME/
```

That `scp` takes 5–15 min depending on your network. **This is the only step bottlenecked by your laptop↔Pi bandwidth.**

### Path B: Pull from GitHub release (only if you don't have the source locally)

The artifact is published as several `*.part-*` files. Download, verify and reassemble them as described under "Path B" in [`DEPLOY.md`](DEPLOY.md), then continue below. It is the same artifact as Path A: same code, same indexed curriculum.

### Then on the Pi (both paths): extract

```bash
mkdir -p ~/open-edtech-ai-kit
cd ~
tar --use-compress-program=unzstd -xf okae-deploy-clean*.tar.zst -C ~/open-edtech-ai-kit/   # or: tar -xJf <name>.tar.xz / tar -xzf <name>.tar.gz
# Wait ~2 min for ~15 GB to extract.
cd ~/open-edtech-ai-kit
ls   # you should see app/, deploy/, scripts/, requirements.txt, etc.
```

---

## STEP 4: Run the OKAE installer (30 min, mostly waiting)

```bash
sudo -E bash deploy/pi/setup.sh
```

It will:
- `apt install` system packages (~3 min)
- Install Ollama (~2 min)
- Pull the `granite3.3:2b` model weights (~7 min, 1.5 GB); the vision model is pulled only with `OKAE_VISION=1`
- Create the Python venv + install Python deps (~5 min)
- Set up the Wi-Fi hotspot (`hostapd` + `dnsmasq`): will ask you for the AP password
- Install the systemd units

**When it finishes**, it prints final instructions. Read them.

---

## STEP 5: Create the first admin (teacher) account (30 seconds)

```bash
cd ~/open-edtech-ai-kit
printf 'YOUR-STRONG-ADMIN-PASSWORD' | PYTHONPATH=. .venv/bin/python -m scripts.create_admin "Teacher"
```

Pick a strong password, 12+ characters, mix of letters and digits, not in any common dictionary. You'll use this when YOU sign in as the teacher.

Replace `Teacher` with your real teacher name if you want, that's what students will see in the dashboard.

---

## STEP 6: Start the tutor service

```bash
sudo systemctl restart edtech-tutor
sleep 5
curl http://localhost:3000/livez
# should print: ok
```

If you see `ok`, the tutor is running.

---

## STEP 7: Visit it from your laptop browser

If you're on the same Wi-Fi as the Pi: open <http://192.168.1.42:3000> (use the actual Pi IP).

If you're using the Pi's own hotspot (it serves "AI-Tutor"):
1. Join the `AI-Tutor` Wi-Fi network from your laptop (password was set during step 4).
2. Open <http://192.168.4.1:3000> or <http://tutor.local:3000>.

You should see the OKAE chat screen with a login overlay. Sign in as **Teacher** (the name from step 5) with the password you set. Now you can:

- Click **Library** → see your curriculum chunks across NCERT / OpenStax / Kiwix
- Click **Teacher** → see the (empty) dashboard
- Add student accounts (Teacher dashboard → Add student)
- Test the chat as Teacher
- Students join via the same captive portal and pick their name from the picker

---

## STEP 8: Make a backup image (optional, 10 min)

Once everything works, you can create an SD card image that holds the fully-set-up state, flash THIS to additional Pis to skip steps 1-6.

```bash
# On the Pi
sudo bash deploy/pi/build_image.sh
# Outputs an image you can `dd` to other SD cards.
```

`build_image.sh` will:
- Wipe your test data + admin account so the image is shippable
- Wipe per-Pi secrets (session key, hostapd password)
- Compress and tar

The resulting image is ready to flash to other Pi 5s.

---

## Common problems

| Symptom | Fix |
|---------|-----|
| `ssh: Connection refused` | Pi didn't enable SSH. Reflash with SSH ticked in Imager customisation. |
| `Permission denied (publickey)` | You picked "key-only" SSH in Imager. Reflash with "password auth" instead, OR ssh-copy-id your laptop's key to the Pi. |
| `curl: (7) Failed to connect to localhost port 3000` | The service didn't start. Check `sudo journalctl -u edtech-tutor -n 50`. |
| Wi-Fi hotspot `AI-Tutor` doesn't appear | `sudo systemctl status hostapd`: verify it's running. Some Pis need a reboot after hostapd config. |
| Browser shows "Could not load library" | You're not logged in. Sign in as Teacher first. |
| Chat says "tutor warming up" forever | Ollama is still pulling models. Run `ollama list` to see progress; first chat after a fresh model pull is slow. |

---

## Quick health check (run anytime on the Pi)

```bash
curl http://localhost:3000/livez                    # → ok
curl -s http://localhost:3000/healthz/ollama | jq . # → ok=true if model is loaded
curl -s http://localhost:3000/healthz/curriculum | jq . # → chunk count
curl -s http://localhost:3000/healthz/disk | jq .   # → free disk MB
systemctl status edtech-tutor                       # → active (running)
ollama list                                          # → the model is present
```

If any of these fail, see `deploy/DEPLOY.md` § Recovery.
