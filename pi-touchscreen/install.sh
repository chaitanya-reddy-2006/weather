#!/usr/bin/env bash
# Run as the desktop user (not root), via SSH or local terminal.
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [ "$(id -u)" = 0 ]; then echo "Run as your regular Raspberry Pi desktop user, not root."; exit 1; fi
ROOT=$(pwd -P)
sudo apt update
sudo apt install -y python3-numpy python3-serial chromium curl
sudo usermod -aG dialout "$(id -un)"
if [ ! -f config.json ]; then cp config.example.json config.json; echo "Edit config.json with CSV path and station coordinates, then run this script again."; exit 0; fi
PORT=$(python3 -c 'import json; print(int(json.load(open("config.json")).get("port",5000)))')
# Validate the application before enabling the service.
python3 -m py_compile app.py data.py lstm.py train_model.py logger.py daily_model.py train_daily.py
sudo tee /etc/systemd/system/weathercast-local.service >/dev/null <<EOF
[Unit]
Description=WeatherCast local dashboard
After=network.target
[Service]
Type=simple
User=$(id -un)
WorkingDirectory=$ROOT
ExecStart=/usr/bin/python3 "$ROOT/app.py"
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now weathercast-local.service
sudo systemctl restart weathercast-local.service
mkdir -p "$HOME/.config/labwc"
AUTOSTART="$HOME/.config/labwc/autostart"
touch "$AUTOSTART"
if ! grep -q '# WEATHERCAST_KIOSK' "$AUTOSTART"; then
  cat >> "$AUTOSTART" <<EOF

# WEATHERCAST_KIOSK
( until curl --max-time 3 -fsS http://127.0.0.1:$PORT/api/snapshot >/dev/null; do sleep 2; done; chromium --kiosk --no-first-run --noerrdialogs http://127.0.0.1:$PORT ) &
# END_WEATHERCAST_KIOSK
EOF
else
  echo "Existing WeatherCast kiosk launch kept. If the port changed, update the URL in $AUTOSTART."
fi
echo "Dashboard service installed. Enable desktop auto-login in sudo raspi-config, then reboot."
echo "Dashboard: http://127.0.0.1:$PORT"
