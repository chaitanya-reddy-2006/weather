"""Read existing WeatherCast CSVs. Missing data stays missing, never zero-filled."""
import csv
import io
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CORE = ("temperature", "humidity", "pressure")
ALIASES = {
    "temperature": ("temperature", "temperature_c", "temp", "temp_c"),
    "humidity": ("humidity", "humidity_percent", "relative_humidity"),
    "pressure": ("pressure", "pressure_hpa"),
    "air_quality": ("air_quality", "air_quality_raw", "aqi"),
    "wind_speed": ("wind_speed", "wind_speed_kmh"),
    "rainfall": ("precipitation", "rainfall_mm", "rainfall"),
    "rain_raw": ("rain_raw",),
    "uv_index": ("uv_index",),
}
def number(value):
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None

def stamp(value, zone):
    try:
        t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        return int((t if t.tzinfo else t.replace(tzinfo=zone)).timestamp())
    except (ValueError, AttributeError, TypeError):
        for fmt in ("%m/%d/%Y %H:%M:%S","%m/%d/%Y %H:%M","%Y/%m/%d %H:%M:%S"):
            try: return int(datetime.strptime(value.strip(),fmt).replace(tzinfo=zone).timestamp())
            except (ValueError, AttributeError, TypeError): pass
        return None

def rows(path, tz="Asia/Kolkata", tail_bytes=None):
    zone = ZoneInfo(tz)
    with Path(path).expanduser().open("rb") as f:
        head=f.readline(); delimiter="\t" if b"\t" in head else ","; f.seek(0)
        if tail_bytes:
            header = f.readline()
            start = f.tell()
            f.seek(0, 2)
            if f.tell()-start > tail_bytes:
                f.seek(-tail_bytes, 2)
                f.readline() # discard partial beginning row
            else:
                f.seek(start)
            body = f.read()
            source = io.StringIO((header+body).decode("utf-8-sig",errors="replace"))
        else:
            source = io.TextIOWrapper(f,encoding="utf-8-sig",newline="")
        for raw in csv.DictReader(source,delimiter=delimiter):
            row = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}
            t = stamp(row.get("timestamp") or row.get("recorded_at") or row.get("time"), zone)
            if t is None:
                continue
            data = {"t": t}
            for key, variants in ALIASES.items():
                data[key] = next((v for name in variants if (v := number(row.get(name))) is not None), None)
            data["weather_status"] = row.get("weather_status") or row.get("rain_state")
            if any(data[k] is not None for k in ALIASES):
                yield data

def hourly(records):
    buckets = {}
    for r in records:
        t = r["t"] // 3600 * 3600
        b = buckets.setdefault(t, {})
        for k in ALIASES:
            v = r.get(k)
            if v is not None:
                total, count = b.get(k, (0.0, 0))
                b[k] = (total + v, count + 1)
    return [{"t": t, **{k: b[k][0] / b[k][1] if k in b else None for k in ALIASES}}
            for t, b in sorted(buckets.items())]

def snapshot(path, tz):
    latest = None
    def scan():
        nonlocal latest
        for r in rows(path, tz, tail_bytes=16*1024*1024):
            if latest is None or r["t"] >= latest["t"]:
                latest = r
            yield r
    history = hourly(scan())
    return latest, history

def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()
