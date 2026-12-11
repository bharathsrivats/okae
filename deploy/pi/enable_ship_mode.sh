#!/usr/bin/env bash
# Switch the Pi from "dev" (joined to a home Wi-Fi) to "ship" mode: the device
# broadcasts its OWN secured Wi-Fi so a classroom with no internet can use it.
#
#   sudo bash deploy/pi/enable_ship_mode.sh
#
# After this the Pi is NO LONGER on your LAN — you reach it only by joining its
# own network. Run this LAST, when you're done working on the device.
#
# Recovery if something goes wrong: attach an HDMI monitor + USB keyboard and
# run  sudo bash deploy/pi/enable_dev_mode.sh  (or re-enable the saved home
# connection with:  nmcli con modify <name> connection.autoconnect yes).
set -euo pipefail

AP_CON="okae-ap"
AP_SSID="${OKAE_AP_SSID:-AI-Tutor}"
# 8-63 chars. Never a password published in the repo: use the one the env gives, else
# the unit's own saved one (okae-firstboot writes it), else generate a fresh random one
# and write it to the credentials card so the operator can read it.
AP_PASS_GENERATED=0
if [ -n "${OKAE_AP_PASS:-}" ]; then
  AP_PASS="$OKAE_AP_PASS"
else
  AP_PASS="$(grep '^OKAE_AP_PASS=' /etc/okae/tutor.env 2>/dev/null | head -1 | cut -d= -f2-)"
  if [ -z "$AP_PASS" ]; then
    AP_PASS="$(openssl rand -base64 48 | LC_ALL=C tr -dc 'A-HJ-NP-Za-km-z2-9' | cut -c1-10)"
    AP_PASS_GENERATED=1
  fi
fi
AP_IP="192.168.4.1"
IFACE="${OKAE_AP_IFACE:-wlan0}"

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo."; exit 1; }
if [ "$AP_PASS_GENERATED" = "1" ]; then
  mkdir -p /etc/okae
  printf 'Wi-Fi network: %s\nWi-Fi password: %s\n' "$AP_SSID" "$AP_PASS" > /etc/okae/wifi-credentials.txt
  chmod 600 /etc/okae/wifi-credentials.txt
  echo "No Wi-Fi password was set, so a random one was generated: $AP_PASS"
  echo "(saved to /etc/okae/wifi-credentials.txt; write it down)"
fi
case ${#AP_PASS} in ([1-7]|6[4-9]|[7-9][0-9]|[0-9][0-9][0-9]) echo "Wi-Fi password must be 8-63 chars."; exit 1;; esac

# v4.3 audit — ORDER MATTERS. The old script disabled client Wi-Fi autoconnect
# and stopped services FIRST, then tried to bring the AP up LAST under
# `set -euo pipefail`. If the AP failed to come up, connectivity was already
# torn down and the box was stranded with no SSH. Now: make wlan0 managed,
# build the AP, bring it UP and VERIFY it got the AP IP — and only AFTER that
# succeeds do we disable the client Wi-Fi. A failure before that point leaves
# the home connection intact so you can still reach the device.

echo "==> 1/6  Ensure wlan0 is NetworkManager-managed (some builds mark it unmanaged)"
if [ -f /etc/NetworkManager/conf.d/99-edtech-tutor.conf ] \
   && grep -q 'unmanaged-devices' /etc/NetworkManager/conf.d/99-edtech-tutor.conf 2>/dev/null; then
  rm -f /etc/NetworkManager/conf.d/99-edtech-tutor.conf
  echo "    removed unmanaged-devices override"
fi
systemctl unmask hostapd 2>/dev/null || true
systemctl disable --now hostapd dnsmasq edtech-hotspot 2>/dev/null || true  # NM runs its own DHCP for a shared AP
systemctl reload NetworkManager 2>/dev/null || systemctl restart NetworkManager 2>/dev/null || true
sleep 2

echo "==> 2/6  Create/refresh the access point ($AP_SSID)"
nmcli con delete "$AP_CON" 2>/dev/null || true
nmcli con add type wifi ifname "$IFACE" con-name "$AP_CON" autoconnect yes ssid "$AP_SSID"
nmcli con modify "$AP_CON" \
  802-11-wireless.mode ap \
  802-11-wireless.band bg \
  802-11-wireless.channel 7 \
  ipv4.method shared \
  ipv4.addresses "$AP_IP/24" \
  ipv6.method disabled \
  wifi-sec.key-mgmt wpa-psk \
  wifi-sec.proto rsn \
  wifi-sec.pairwise ccmp \
  wifi-sec.psk "$AP_PASS" \
  connection.autoconnect-priority 100
# ipv4.method=shared makes NetworkManager run DHCP for connecting students.

echo "==> 3/6  Bring the access point up AND VERIFY before burning any bridges"
if ! nmcli con up "$AP_CON"; then
  echo "!! AP failed to come up. Leaving your current Wi-Fi intact so you can"
  echo "!! still reach the device. Nothing was torn down. Check 'nmcli dev status'."
  exit 1
fi
sleep 3
if ! ip -4 addr show "$IFACE" | grep -q "$AP_IP"; then
  echo "!! AP is up but did not get $AP_IP. Aborting before disabling home Wi-Fi."
  echo "!! You can still reach the device. Check 'nmcli con show $AP_CON'."
  exit 1
fi
echo "    AP is up on $AP_IP"

echo "==> 4/6  NOW it's safe: stop auto-joining any client Wi-Fi"
rm -f /etc/okae/dev-box   # shipped now: first boot and setup.sh must treat it as an AP unit
while read -r name type _; do
  [ "$type" = "wifi" ] || continue
  [ "$name" = "$AP_CON" ] && continue
  nmcli con modify "$name" connection.autoconnect no 2>/dev/null \
    && echo "    disabled autoconnect: $name"
done < <(nmcli -t -f NAME,TYPE con show | awk -F: '{print $1, $2}')

echo "==> 5/6  Point the app at the AP address (keep localhost for the HDMI kiosk!)"
# The kiosk browses to http://localhost:3000; dropping it here 403s every
# kiosk action. Keep localhost alongside the AP IP and the mDNS name.
NEW_ORIGINS="http://$AP_IP:3000,http://tutor.local:3000,http://tutor:3000,http://localhost:3000"
if grep -q '^OKAE_ALLOWED_ORIGINS=' /etc/okae/tutor.env 2>/dev/null; then
  sed -i "s#^OKAE_ALLOWED_ORIGINS=.*#OKAE_ALLOWED_ORIGINS=$NEW_ORIGINS#" /etc/okae/tutor.env
else
  echo "OKAE_ALLOWED_ORIGINS=$NEW_ORIGINS" >> /etc/okae/tutor.env
fi

echo "==> 6/6  Restart the tutor app"
systemctl restart edtech-tutor || true

cat <<EOF

============================================================
 SHIP MODE ENABLED
   Wi-Fi network : $AP_SSID
   Wi-Fi password: $AP_PASS
   Open in browser: http://tutor.local:3000 (or http://$AP_IP:3000)
                    (or http://$AP_IP:3000)
 This Pi is no longer on your home network.
============================================================
EOF
