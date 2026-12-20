#!/usr/bin/env bash
# Launch only the weather dashboard profile; leave other browser windows alone.
# Local dashboard has no login or saved browser credentials; avoid desktop keyring prompts.
set -euo pipefail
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
chromium --user-data-dir="$PROFILE" --password-store=basic --kiosk --no-first-run --noerrdialogs --disable-session-crashed-bubble --disable-background-mode "http://127.0.0.1:$PORT" 9>&- &
PID=$!
printf '%s\n' "$PID" > "$STATE/kiosk.pid"
wait "$PID" || true
