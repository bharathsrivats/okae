#!/usr/bin/env bash
# Undo ship mode: stop broadcasting the AP and re-join a home/office Wi-Fi so
# you can SSH in again. Run from an attached keyboard+monitor if you've lost
# network access:   sudo bash deploy/pi/enable_dev_mode.sh "MyWiFi" "wifi-password"
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo."; exit 1; }
SSID="${1:-}"; PASS="${2:-}"
nmcli con down okae-ap 2>/dev/null || true
nmcli con modify okae-ap connection.autoconnect no 2>/dev/null || true
if [ -n "$SSID" ]; then
  nmcli dev wifi connect "$SSID" password "$PASS" ifname wlan0
else
  # no SSID given: just re-enable every saved client connection
  while read -r name type _; do
    [ "$type" = "wifi" ] && [ "$name" != "okae-ap" ] && nmcli con modify "$name" connection.autoconnect yes
  done < <(nmcli -t -f NAME,TYPE con show | awk -F: '{print $1, $2}')
  nmcli networking off && sleep 2 && nmcli networking on
fi
sleep 5; ip -4 addr show wlan0 | grep inet || true
echo "Dev mode: re-joined client Wi-Fi. SSH should work again."
