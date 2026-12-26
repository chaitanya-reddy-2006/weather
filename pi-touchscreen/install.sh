#!/usr/bin/env bash
# Run as the desktop user (not root), via SSH or local terminal.
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [ "$(id -u)" = 0 ]; then echo "Run as your regular Raspberry Pi desktop user, not root."; exit 1; fi
ROOT=$(pwd -P)
sudo apt update
sudo apt install -y python3-numpy python3-serial chromium curl util-linux usbutils libinput-tools
sudo usermod -aG dialout "$(id -un)"
if [ ! -f config.json ]; then cp config.example.json config.json; echo "Edit config.json with CSV path and station coordinates, then run this script again."; exit 0; fi
PORT=$(python3 -c 'import json; print(int(json.load(open("config.json")).get("port",5000)))')
# Validate the application before enabling the service.
python3 -m py_compile app.py data.py lstm.py train_model.py logger.py daily_model.py train_daily.py kiosk.py
sudo tee /etc/systemd/system/weathercast-local.service >/dev/null <<EOF
[Unit]
Description=Weather Forecasting local dashboard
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
# Replace the old launcher block while preserving unrelated desktop startup commands.
python3 - "$AUTOSTART" "$ROOT" <<'PYTHON'
from pathlib import Path
import re,shlex,sys
p=Path(sys.argv[1]);root=Path(sys.argv[2]);old=p.read_text()
start="# WEATHERCAST_KIOSK";end="# END_WEATHERCAST_KIOSK"
block=f"{start}\n/bin/bash {shlex.quote(str(root/'kiosk.sh'))} &\n{end}\n"
if start in old and end not in old:raise SystemExit("Incomplete WeatherCast autostart block; please repair it manually.")
p.write_text(re.sub(r"(?ms)^# WEATHERCAST_KIOSK\n.*?^# END_WEATHERCAST_KIOSK\n?", "",old).rstrip()+"\n\n"+block)
# Add a launcher to the Applications menu and (where present) desktop.
launcher="[Desktop Entry]\nType=Application\nName=Weather Forecasting\nComment=Open Weather Forecasting touchscreen dashboard\nExec=/bin/bash "+'"'+str(root/'kiosk.sh').replace('"','\\"')+'"'+"\nIcon=weather-clear\nTerminal=false\nCategories=Utility;\n"
menu=Path.home()/".local/share/applications";menu.mkdir(parents=True,exist_ok=True)
(app:=menu/"weathercast.desktop").write_text(launcher);app.chmod(0o755)
# X11 fallback for older Pi OS desktops. The kiosk lock prevents duplicate launches.
xdg=Path.home()/".config/autostart";xdg.mkdir(parents=True,exist_ok=True)
auto=launcher.replace('\nIcon=', ' --x11-autostart\nIcon=')
(xdg/"weathercast.desktop").write_text(auto)
desktop=Path.home()/"Desktop"
if desktop.is_dir():
    (copy:=desktop/"weathercast.desktop").write_text(launcher);copy.chmod(0o755)
PYTHON
echo "Dashboard service installed. Enable desktop auto-login in sudo raspi-config, then reboot."
echo "Dashboard: http://127.0.0.1:$PORT"
