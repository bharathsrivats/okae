#!/usr/bin/env bash
# Install the encrypted-volume support (encrypted build). Run as root on the golden master BEFORE build_image.sh images it,
# or call build_image.sh, which calls this by default (since 2026-12-11); only build_image.sh --no-encrypt skips it.
#
#   sudo OKAE_ENCRYPT=1 bash deploy/pi/vault/install_vault.sh
#
# Idempotent. Installs a root-owned copy of the vault package (the application directory is writable by the
# application user, so nothing that runs as root is ever loaded from it), the units, the sudo rule, the journal and
# swap settings, and the flag file. It does NOT create a volume: okae-firstboot does that on each device's first boot.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
[ "${OKAE_ENCRYPT:-0}" = "1" ] || { echo "OKAE_ENCRYPT=1 is required: this installs the encrypted build"; exit 1; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
LIB=/usr/local/lib/okae-vault

for c in cryptsetup mkfs.ext4 lsblk fatlabel sudo visudo python3 systemctl; do
  command -v "$c" >/dev/null 2>&1 || { echo "missing: $c   (apt install cryptsetup e2fsprogs util-linux dosfstools sudo)"; exit 1; }
done

# A golden master must not be a device that already has a volume: every clone would share its keys.
for f in /etc/okae/vault.json /etc/okae/vault.env /var/okae/vault.img; do
  [ ! -e "$f" ] || { echo "refusing: $f exists. This is a provisioned device, not a golden master."; exit 1; }
done

# 1. root-owned copy of the package (stdlib only)
rm -rf "$LIB"; install -d -m 0755 "$LIB"
cp -R "$REPO/okae_vault" "$LIB/okae_vault"
find "$LIB" -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
chown -R root:root "$LIB"; find "$LIB" -type d -exec chmod 0755 {} +; find "$LIB" -type f -exec chmod 0644 {} +
cat > /usr/local/sbin/okae-vault <<'PY'
#!/usr/bin/python3 -I
import sys
sys.path.insert(0, "/usr/local/lib/okae-vault")
from okae_vault.cli import main
sys.exit(main())
PY
install -m 0755 -o root -g root "$HERE/okae-vault-start-tutor" /usr/local/sbin/okae-vault-start-tutor
chmod 0755 /usr/local/sbin/okae-vault; chown root:root /usr/local/sbin/okae-vault

# 2. the unprivileged user for the locked page, and its state directory (the attempt counter lives outside the volume)
id okae-vault >/dev/null 2>&1 || useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin okae-vault
install -d -m 0750 -o okae-vault -g okae-vault /var/lib/okae-vault
printf 'd /run/okae-vault 0755 root root -\n' > /usr/lib/tmpfiles.d/okae-vault.conf
systemd-tmpfiles --create /usr/lib/tmpfiles.d/okae-vault.conf

# 3. sudo rule: validated before it is installed
tmp="$(mktemp)"; cp "$HERE/sudoers-okae-vault" "$tmp"
visudo -cf "$tmp" >/dev/null || { rm -f "$tmp"; echo "sudoers rule did not validate"; exit 1; }
install -m 0440 -o root -g root "$tmp" /etc/sudoers.d/okae-vault; rm -f "$tmp"

# 3b. the teacher console's one root path: a socket only the tutor's group can open, one fixed command per
# connection (okae-vault activate-starter --stdin-json). The tutor's group is the installed repository's group, the
# same rule okae-firstboot uses for the tutor's user. No sudo rule is added for the tutor.
APPGROUP="$(stat -c '%G' "$REPO")"
case "$APPGROUP" in
  ""|root|wheel|sudo|adm|users|nogroup) echo "refusing: the application group '$APPGROUP' (owner of $REPO) is not the tutor's own group"; exit 1 ;;
esac
sed "s|@@APPGROUP@@|$APPGROUP|" "$HERE/systemd/okae-vault-activate.socket" > /etc/systemd/system/okae-vault-activate.socket
chmod 0644 /etc/systemd/system/okae-vault-activate.socket
install -m 0644 "$HERE/systemd/okae-vault-activate@.service" "/etc/systemd/system/okae-vault-activate@.service"

# 4. units and drop-ins
# the locked and reveal pages of earlier builds are replaced by the one door unit (audit D-1)
systemctl disable okae-vault-locked.service okae-vault-reveal.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/okae-vault-locked.service /etc/systemd/system/okae-vault-reveal.service
for u in okae-vault-unlock okae-vault-ready okae-vault-door; do
  install -m 0644 "$HERE/systemd/$u.service" "/etc/systemd/system/$u.service"
done
install -d /etc/systemd/system/edtech-tutor.service.d /etc/systemd/system/okae-backup.service.d \
  /etc/systemd/system/okae-firstboot.service.d
install -m 0644 "$HERE/dropins/edtech-tutor-10-vault.conf" /etc/systemd/system/edtech-tutor.service.d/10-vault.conf
install -m 0644 "$HERE/dropins/okae-backup-10-vault.conf" /etc/systemd/system/okae-backup.service.d/10-vault.conf
install -m 0644 "$HERE/dropins/okae-firstboot-10-vault.conf" /etc/systemd/system/okae-firstboot.service.d/10-vault.conf
systemctl daemon-reload
# the door is not enabled: it starts only through OnFailure= or the start-tutor helper
systemctl enable okae-vault-unlock.service okae-vault-ready.service
systemctl enable okae-vault-activate.socket

# 5. nothing may write student text to the card in the clear: journal in memory, no swap on the card.
install -d /etc/systemd/journald.conf.d
install -m 0644 "$HERE/journald-volatile.conf" /etc/systemd/journald.conf.d/20-okae-vault.conf
# a syslog daemon would copy journal lines (an error that quotes a student, a sudo command line) to /var/log on the
# card; found in the VM test, where rsyslog wrote a command line to /var/log/auth.log. Turn it off on this build.
systemctl disable --now rsyslog.service syslog.socket >/dev/null 2>&1 || true
systemctl mask rsyslog.service >/dev/null 2>&1 || true
systemctl restart systemd-journald.service >/dev/null 2>&1 || true
systemctl disable --now dphys-swapfile.service >/dev/null 2>&1 || true
systemctl mask dphys-swapfile.service >/dev/null 2>&1 || true
swapoff -a 2>/dev/null || true
rm -f /var/swap /var/swapfile
# comment out any disk-backed swap line in fstab (memory-only zram is fine and is left alone)
if [ -f /etc/fstab ]; then
  awk '$3=="swap" && $1 !~ /zram/ && $0 !~ /^#/ {print "#okae-vault# " $0; next} {print}' /etc/fstab > /etc/fstab.okae-new && mv /etc/fstab.okae-new /etc/fstab
fi

# 6. the one flag that turns the encrypted build on
install -d -m 0755 /etc/okae
printf '1\n' > /etc/okae/encrypt.flag
echo "okae-vault installed. First boot of each clone will create its encrypted volume (needs a FAT32 USB stick)."
