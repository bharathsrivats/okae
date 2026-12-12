#!/bin/sh
# Kiosk launcher: wait for the tutor to answer, then hand the screen to
# chromium under the cage Wayland compositor and never return.
#
# This lives in a wrapper (rather than systemd ExecStartPre=) because the unit
# sets TTYVHangup=yes to claim /dev/tty1 — that hangup kills any separate
# pre-start process attached to the same TTY (observed: status=1/HUP). One
# process, one exec, no conflict.
set -eu

URL="${OKAE_KIOSK_URL:-http://localhost:3000}"

# --- Display gate -----------------------------------------------------------
# Do not run a compositor + browser for a screen that isn't there. The kiosk
# is OPTIONAL equipment: stations join over the Pi's own Wi-Fi; HDMI is for
# rooms that have a TV. Without this gate, cage+chromium ran headless on
# every device and burned ~100% of a core around the clock — a permanent
# ~25% tax on the four cores inference needs.
#
# Exit 0 when no connector is attached: the unit's Restart=always +
# RestartSec=30 re-runs this check every 30 s, so plugging a TV in later
# brings the kiosk up within half a minute, no reboot needed.
display_connected() {
    for st in /sys/class/drm/card*-*/status; do
        [ -f "$st" ] || continue
        if [ "$(cat "$st" 2>/dev/null)" = "connected" ]; then
            return 0
        fi
    done
    return 1
}

if ! display_connected; then
    echo "okae-kiosk: no display connected — kiosk stays off (rechecks every 30s)"
    exit 0
fi

# Zoom for across-the-room readability. The stylesheet is px-based (102 px
# font-size declarations vs 2 in rem), so bumping the root font-size does
# nothing — but scaling the whole browser surface does, and it scales text,
# spacing and hit targets together without touching a working design system.
# 1.5 suits a 1080p TV a few metres from a desk; drop to 1.25 for a close-up
# monitor, raise for a big room. Override with OKAE_KIOSK_SCALE in tutor.env.
SCALE="${OKAE_KIOSK_SCALE:-1.5}"

# Wait up to ~2 minutes for the app. Start anyway if it never answers, so a
# slow boot still shows the page rather than a black screen.
i=0
while [ "$i" -lt 60 ]; do
    if curl -sf -m 2 "$URL/api/health" >/dev/null 2>&1; then
        break
    fi
    i=$((i + 1))
    sleep 2
done

# --- Unplug watcher ---------------------------------------------------------
# If the TV is unplugged mid-day, stop the compositor so the CPU returns to
# inference. Same cgroup, so systemd cleans this watcher up with the unit;
# killing cage makes the unit restart, land in the display gate above, and
# wait for a reconnect.
(
    while :; do
        sleep 10
        if ! display_connected; then
            echo "okae-kiosk: display disconnected — stopping kiosk"
            pkill -TERM -x cage 2>/dev/null || true
            exit 0
        fi
    done
) &

# --force-prefers-reduced-motion: the kiosk's page honours reduced-motion by
# pausing its decorative infinite animations (see style.css). On this
# software-rendered surface those animations are pure CPU burn on the cores
# inference needs; a student's own phone or laptop keeps the full polish.
exec /usr/bin/cage -- /usr/bin/chromium \
    --force-prefers-reduced-motion \
    --kiosk \
    --force-device-scale-factor="$SCALE" \
    --incognito \
    --noerrdialogs \
    --disable-infobars \
    --disable-session-crashed-bubble \
    --disable-features=TranslateUI \
    --no-first-run \
    --password-store=basic \
    --check-for-update-interval=31536000 \
    "$URL"
