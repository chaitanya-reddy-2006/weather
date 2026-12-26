#!/usr/bin/env bash
# Launch only the weather dashboard profile; leave other browser windows alone.
# Local dashboard has no login or saved browser credentials; avoid desktop keyring prompts.
set -euo pipefail
# Labwc starts this directly. XDG autostart is a fallback for X11 sessions.
if [[ ${1:-} == --x11-autostart ]]; then
    [[ -n ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} && ${XDG_SESSION_TYPE:-} != wayland ]] || exit 0
fi
cd -- "$(dirname -- "$0")"
PORT=$(python3 -c 'import json; print(int(json.load(open("config.json")).get("port",5000)))')
STATE="$HOME/.local/state/weathercast"
PROFILE="$HOME/.local/share/weathercast-kiosk-chromium"
mkdir -p "$STATE" "$PROFILE"
chmod 700 "$STATE" "$PROFILE"
exec 9>"$STATE/kiosk.lock"
flock -n 9 || exit 0
until curl --max-time 3 -fsS "http://127.0.0.1:$PORT/api/snapshot" >/dev/null; do sleep 2; done
trap 'rm -f "$STATE/kiosk.pid"' EXIT
# Prefer the desktop's native input path; XWayland can be tried explicitly
# if Linux detects touch but Chromium/Wayland does not receive it.
CONFIG_BACKEND=$(python3 -c 'import json; print(json.load(open("config.json")).get("kiosk_backend","auto"))')
BACKEND=${WEATHERCAST_KIOSK_BACKEND:-$CONFIG_BACKEND}
if [[ $BACKEND == auto ]]; then
    if [[ -n ${WAYLAND_DISPLAY:-} ]]; then BACKEND=wayland
    elif [[ -n ${DISPLAY:-} ]]; then BACKEND=x11
    else echo "No graphical desktop session found." >&2; exit 1; fi
fi
case "$BACKEND" in
    wayland) [[ -n ${WAYLAND_DISPLAY:-} ]] || { echo "Wayland session unavailable" >&2; exit 1; };;
    x11) [[ -n ${DISPLAY:-} ]] || { echo "X11/XWayland DISPLAY unavailable" >&2; exit 1; };;
    *) echo "kiosk_backend must be auto, wayland or x11" >&2; exit 1;;
esac
printf 'Backend: %s | session: %s\n' "$BACKEND" "${XDG_SESSION_TYPE:-unknown}" > "$STATE/kiosk-launch.log"
CHROMIUM=$(command -v chromium || command -v chromium-browser) || { echo "Chromium not installed" >&2; exit 1; }
"$CHROMIUM" --ozone-platform="$BACKEND" --user-data-dir="$PROFILE" --password-store=basic --kiosk --no-first-run --noerrdialogs --disable-session-crashed-bubble --disable-background-mode "http://127.0.0.1:$PORT" 9>&- >> "$STATE/kiosk-launch.log" 2>&1 &
PID=$!
printf '%s\n' "$PID" > "$STATE/kiosk.pid"
wait "$PID" || true
