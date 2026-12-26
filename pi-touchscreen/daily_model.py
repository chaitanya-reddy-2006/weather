"""Seven-variable direct 10-day LSTM, using measured local daily summaries."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np

FEATURES = ("temperature", "humidity", "pressure", "wind_speed",
            "rainfall", "air_quality", "uv_index")
DAYS = tuple(range(1, 11))
LOOKBACK = 7
MIN_HOURS = 18
MODEL_KIND = "daily_lstm_all_v2"
MODEL_FILE = "model_daily_all.npz"
AGGREGATIONS = {k: "mean_hourly_readings" for k in FEATURES}
AGGREGATIONS["uv_index"] = "max_hourly_mean"
# Rain gauge interval/counter semantics are unknown. Never claim daily totals
# or sum arbitrary samples. Raw air-quality readings are not necessarily AQI.

def valid_reading(key, value):
    if value is None or not np.isfinite(value):
        return False
    if key == "humidity":
        return 0 <= value <= 100
    if key == "pressure":
        return value > 0
    return key == "temperature" or value >= 0

def daily_records(records, tz, now=None, coverage=None):
    """Require 18 distinct local hours for each of the seven variables."""
    zone = ZoneInfo(tz)
    today = datetime.now(zone).date() if now is None else datetime.fromtimestamp(now, zone).date()
    buckets = {}
    for r in records:
        t = datetime.fromtimestamp(r["t"], zone)
        if t.date() >= today:
            continue
        groups = buckets.setdefault(t.date(), {})
        for key in FEATURES:
            v = r.get(key)
            if valid_reading(key, v):
                hours = groups.setdefault(key, {})
                total, count = hours.get(t.hour, (0., 0))
                hours[t.hour] = (total + v, count + 1)
    if coverage is not None:
        coverage.update({k: sum(len(g.get(k, {})) >= MIN_HOURS for g in buckets.values()) for k in FEATURES})
    result = []
    for d, groups in sorted(buckets.items()):
        if not all(len(groups.get(k, {})) >= MIN_HOURS for k in FEATURES):
            continue
        values = {}
        for k in FEATURES:
            hourly = [total / count for total, count in groups[k].values()]
            values[k] = float(max(hourly) if k == "uv_index" else np.mean(hourly))
        result.append({"day": d.toordinal(), **values})
    return result

def daily(history, tz, now=None):
    """Compatibility helper for UTC-hour buckets; use raw daily_records for training."""
    return daily_records(({**r, "t": r["t"] + 1800} for r in history), tz, now)

def windows(history):
    x, y, t, end = [], [], [], []
    for i in range(LOOKBACK - 1, len(history) - len(DAYS)):
        seq = history[i-LOOKBACK+1:i+len(DAYS)+1]
        if any(b["day"] - a["day"] != 1 for a, b in zip(seq, seq[1:])):
            continue
        if not all(valid_reading(k, r.get(k)) for r in seq for k in FEATURES):
            continue
        x.append([[r[k] for k in FEATURES] for r in seq[:LOOKBACK]])
        y.append([[r[k] for k in FEATURES] for r in seq[LOOKBACK:]])
        t.append(seq[LOOKBACK-1]["day"])
        end.append(seq[-1]["day"])
    return (np.array(x).reshape(-1, LOOKBACK, len(FEATURES)),
            np.array(y).reshape(-1, len(DAYS), len(FEATURES)), np.array(t), np.array(end))

def recent_input(history, tz, now=None):
    zone = ZoneInfo(tz)
    today = datetime.now(zone).date() if now is None else datetime.fromtimestamp(now, zone).date()
    history = history[-LOOKBACK:]
    if len(history) != LOOKBACK or any(b["day"] - a["day"] != 1 for a, b in zip(history, history[1:])):
        raise ValueError("Need seven consecutive complete days: at least 18 valid hours for ALL seven sensor parameters each day.")
    if history[-1]["day"] != (today - timedelta(days=1)).toordinal():
        raise ValueError("Yesterday's complete sensor history is missing or stale. Check all seven logger fields.")
    if not all(valid_reading(k, r.get(k)) for r in history for k in FEATURES):
        raise ValueError("Daily history has invalid or missing readings.")
    return np.array([[r[k] for k in FEATURES] for r in history], dtype=float)[None, :, :], history[-1]["day"]

def physical_predictions(values):
    """Keep regression results in physically meaningful ranges, not fill missing input."""
    result = np.asarray(values, dtype=float).copy()
    if not np.isfinite(result).all():
        raise ValueError("Invalid predictions. Retrain using valid sensor data.")
    result[..., FEATURES.index("humidity")] = np.clip(result[..., FEATURES.index("humidity")], 0, 100)
    for k in ("wind_speed", "rainfall", "air_quality", "uv_index"):
        result[..., FEATURES.index(k)] = np.maximum(result[..., FEATURES.index(k)], 0)
    if np.any(result[..., FEATURES.index("pressure")] <= 0):
        raise ValueError("Model predicted invalid pressure. Retrain using valid readings.")
    return result

def weather_status(values):
    """Illustrative condition derived from regression outputs, not learned WMO class."""
    if values["rainfall"] >= 0.05:
        return "Rain indicated"
    if values["temperature"] >= 35:
        return "Hot"
    if values["humidity"] >= 80:
        return "Humid"
    if values["humidity"] <= 35:
        return "Dry"
    return "Moderate"
