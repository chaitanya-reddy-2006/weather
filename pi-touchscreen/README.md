# Weather Forecasting — Raspberry Pi touchscreen edition

Standalone local dashboard for Raspberry Pi 4/5 with Raspberry Pi OS Desktop (Labwc). No Supabase, no Node.js and no cloud storage. Local CSV data continues to be the source of truth.

## Upgrade an existing installation

```bash
cd ~/weather-kiosk
git pull origin pi-touchscreen
cd pi-touchscreen
bash install.sh
sudo reboot
```

The installer retains config.json, CSV readings, hourly model.npz, daily model_daily.npz, and settings. It installs python3-serial and adds your desktop user to dialout for access to serial devices. The app's service starts on boot, and the desktop kiosk opens after auto-login. It binds only to localhost.

## First installation

```bash
git clone -b pi-touchscreen https://github.com/chaitanya-reddy-2006/weather.git ~/weather-kiosk
cd ~/weather-kiosk/pi-touchscreen
cp config.example.json config.json
nano config.json
bash install.sh
sudo raspi-config
```

Set csv_path to your existing CSV, station_name, and the timezone used for historical timestamps without offsets (default Asia/Kolkata). Do not overwrite your existing readings. Latitude/longitude in config are optional; you can select an Open-Meteo location from the touchscreen. Enable Desktop Auto-login and, optionally, the on-screen keyboard in raspi-config, then reboot.

## Four touchscreen pages

- **Home:** local live sensor readings, selected Open-Meteo conditions, air quality/wind/rainfall/UV, hourly trend, data freshness.
- **Analysis:** 7-day hourly averages, selectable metrics, min/mean/max and sample count.
- **Forecast:** select a city with the top bar's location search. Open-Meteo displays 10 days independently of the local AI model; the location selection persists through reboot. Select Local LSTM or tap Run LSTM to see the station's 10-day daily temperature/humidity/pressure means. A remote city is not a substitute for local sensor data; comparisons are explicitly labelled. The API uses model-based weather conditions and internet, not local sensor observations.
- **Logger:** connect Mega USB, choose the detected serial port, choose baud, tap Start logging. View incoming raw lines and number of complete rows saved. Stop before changing baud/port. If no data is readable, try 9600 and 115200 or check the Arduino sketch's Serial.begin(...) value. The logger resumes on reboot when enabled.

**Important:** stop any external Mega serial logger before using the built-in one; only one process should own the port/CSV. No Arduino firmware is modified. The exact serial format is not yet verified: the parser accepts JSON lines using known keys, CSV/TSV matching the header below or its headerless eight/nine-column order, and common labelled key:value blocks. Complete temperature/humidity/pressure are required; other fields are stored when present, never invented. On malformed or unsupported output examine the monitor and share a complete raw reading block to customise the parser. For common labelled blocks, a separator, next temperature line or idle boundary closes the block. The app timestamps received readings with the Pi clock.

Existing CSV headers are preserved, including aliases. New CSVs use:
```csv
timestamp,temperature_c,humidity_percent,pressure_hpa,wind_speed_kmh,rainfall_mm,air_quality,uv_index,weather_status
```
Existing ISO timestamps and US-style spreadsheet timestamps such as 3/29/2026 20:07 work, comma or tab-delimited. In spreadsheets ######## may simply be a narrow date column; actual literal ######## is invalid. Raw rain ADC is not converted to measured rainfall. Units must match your schema and sensor firmware. Incompatible headers cause a logger error rather than replacing the file. The CSV is append-only.

## 10-day LSTM

The old hourly model is retained separately; a new model must be trained. On Forecast tap Train LSTM, or train through SSH (Pi or laptop with Python 3.10+ and NumPy):
```bash
python3 train_daily.py --csv /absolute/path/to/weather_data.csv --timezone Asia/Kolkata --epochs 100
```
Training aggregates local readings to hourly means and then daily means, requiring at least 18 distinct valid hours per core variable per day. Uses seven consecutive completed days of temperature, humidity and pressure to predict the next ten calendar-day means directly. Only consecutive complete histories are used; several months or more of continuous readings are recommended. A chronological holdout is purged so no training target overlaps holdout origins; scaling is fitted on training inputs only. Metrics are real holdout MAE/RMSE and persistence baseline MAE. A limited dataset may be rejected; Open-Meteo remains available without training.

Training writes model_daily.npz atomically. Train on a laptop if desired and copy the privately stored weights into this directory. Run LSTM uses the most recent seven complete days ending yesterday. The model does not predict rain, UV, wind or AQI. Forecasts are experimental and selected API place may be different from the real station.

## Diagnose startup / data

```bash
systemctl status weathercast-local
journalctl -u weathercast-local -n 50 --no-pager
curl http://127.0.0.1:5000/api/snapshot
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```

The setup targets Raspberry Pi OS Labwc: to stop kiosk startup remove WEATHERCAST_KIOSK block from ~/.config/labwc/autostart. To stop service run sudo systemctl disable --now weathercast-local. Stop logger before migration to Pi 5; copy CSV, local config, location/serial settings and model separately, then reinstall. Do not commit private readings/model files.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Synthetic local tests cover CSV/TSV, historical timestamps, parser/append behaviour, daily model and location search with mocked network, legacy hourly model and API routes. Hardware serial traffic, live network, fullscreen behavior and actual touchscreen interactions must be verified on the device.

### Exit from touchscreen

Tap **Exit** in the top bar, then **Exit to desktop**. The dedicated kiosk browser closes; the backend and enabled data logger continue to run. Reopen using the Weather Forecasting icon on the desktop or the Applications menu. The next reboot still opens WeatherCast automatically. Upgrading from the original kiosk launcher requires one reboot to enable this dedicated browser profile.

### Location touch keyboard

Tap the location selector. The Weather Forecasting dialog opens its own touchscreen QWERTY keyboard automatically, independent of Raspberry Pi OS/Squeekboard. Use Shift, 123, Space, Backspace, Clear or Search; the keyboard collapses to make room for the matching places. Tap the search field or Keyboard to reopen it. Physical keyboards continue to work too.

### Display design
The landscape interface uses a left touch navigation rail, distinct local and online reading cards, compact sensor tiles and a forecast metric selector. The public display name and desktop launcher are Weather Forecasting; repository folders, local CSV and systemd service names are unchanged.

### Automatic startup without keyring unlock
Enable desktop auto-login in Raspberry Pi OS. The dedicated local-only kiosk uses Chromium’s basic password store to avoid a desktop keyring unlock prompt; the dashboard itself does not store browser login credentials. Do not save website passwords in this kiosk profile. Other Chromium profiles and system/SSH authentication are not modified.
