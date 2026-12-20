# WeatherCast — Raspberry Pi touchscreen edition

A local-only companion to the existing React / Supabase website. Runs on Raspberry Pi 4 or 5 with 64-bit Raspberry Pi OS Desktop (Labwc). No Supabase or Node.js required. Uses existing CSV logger (dashboard scans up to the latest 16 MiB of CSV on each refresh; training reads the full file); does not replace it or write sensor data. Open-Meteo requires internet, but local monitoring and LSTM inference work offline. Uses Python's built-in HTTP server and NumPy; the server listens only on localhost.

## Install

On the Pi, as the user who will log into the desktop (not root):

```bash
git clone -b pi-touchscreen https://github.com/chaitanya-reddy-2006/weather.git ~/weather-kiosk
cd ~/weather-kiosk/pi-touchscreen
cp config.example.json config.json
nano config.json
```

Set the absolute or home-relative path to your existing CSV file. Enter your weather station latitude/longitude as decimal numbers, not strings. Leave either null if you do not want Open-Meteo. Set time zone to the timezone used by CSV timestamps without offsets. Default Asia/Kolkata. Ensure your logger starts separately and writes complete rows.

Expected CSV header example (additional fields allowed):

```csv
timestamp,temperature,humidity,pressure,air_quality,wind_speed,precipitation,uv_index
```

Use ISO 8601 timestamps (e.g. 2026-12-20T10:30:00+05:30). Also accepts the existing website's temperature_c, humidity_percent, pressure_hpa, wind_speed_kmh and rainfall_mm names. Pressure must be in hPa, temperature Celsius, humidity percent. Raw rain ADC values are not treated as millimetres. Wind and air quality are displayed without assumed units/calibration.

```bash
bash install.sh
sudo raspi-config
```

In raspi-config select desktop auto-login under boot / auto-login, and optionally enable the on-screen keyboard. Then reboot with `sudo reboot`. Kiosk waits until the local backend is available. For display setup, use Raspberry Pi OS Desktop's Display settings. The Labwc autostart entry is only appropriate for Labwc sessions. If using another compositor, configure its desktop launcher instead.

The service can be tested before reboot:
```bash
systemctl status weathercast-local
journalctl -u weathercast-local -n 50 --no-pager
curl http://127.0.0.1:5000/api/snapshot
```

## Train a real LSTM

Collect several days (ideally weeks or months) of continuous hourly coverage. The script aggregates CSV readings to hourly means. It requires 24 consecutive hours of complete temperature, humidity and pressure, and direct targets at 1, 6 and 24 hours. A CSV with sparse data or short history is rejected rather than fabricating values. The newest input must be recent for inference. Prediction times identify hourly averages, not instantaneous weather.

On the Pi or laptop, use Python 3.10+ with NumPy. On Windows install NumPy with `py -m pip install numpy` and use `py` in place of `python3`. On Linux:
```bash
python3 train_model.py --csv /absolute/path/to/weather_data.csv --epochs 100
```

Training fits a small 16-unit NumPy LSTM with backpropagation through time, using a chronological holdout (training targets before holdout origins), train-only scaling, and direct multi-horizon regression. It reports MAE/RMSE and persistence baseline MAE per target/horizon, not made-up accuracy. Save `model.npz` in this directory (copy from laptop if training there); tap **Prediction → Run prediction**. The dashboard loads it when requested, no retraining on power-up. Forecasts are experimental; insufficient data disables predictions and stale inputs are rejected. Model predicts three core variables; wind, rain, air quality, UV are monitored but not predicted. Training and model files stay local. Do not commit private sensor logs or config.

## Screens

- Home: current CSV reading and current Open-Meteo model conditions at the configured station location, other sensor values, hourly temperature graph, stale/error states.
- Analysis: variable selection, 7-day hourly chart and min/mean/max of available hourly averages.
- Prediction: explicitly run the saved LSTM, show 1/6/24-hour temperature/humidity/pressure, compare temperatures against Open-Meteo and show temperature holdout MAE vs persistence. Offline mode may display cached Open-Meteo data marked stale.

## Stop kiosk or service

SSH in and remove the block between WEATHERCAST_KIOSK and END_WEATHERCAST_KIOSK in `~/.config/labwc/autostart`. Reboot or close the Chromium kiosk window with Alt-F4. To stop only backend: `sudo systemctl disable --now weathercast-local`. Existing CSV logger is independent. Use a stable power supply; back up your CSV and trained model before moving to Pi 5. Re-run install on Pi 5 and restore local configuration, CSV and model.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Tests exercise CSV parsing, gaps, LSTM gradients, holdout window creation and API routes. Physical touch, sensor logger, performance on your Pi and live weather require on-device verification.
