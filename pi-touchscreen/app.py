"""Local WeatherCast API and UI, bound only to localhost; no database/cloud credentials."""
import json
import logging
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen
import numpy as np
from data import snapshot, iso, CORE
from lstm import predict, HORIZONS, FEATURES, LOOKBACK

ROOT=Path(__file__).resolve().parent
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
def config():
    c=json.loads((ROOT/"config.json").read_text())
    c["csv_path"]=str(Path(c["csv_path"]).expanduser().resolve())
    return c

class Station:
    def __init__(self,c):
        self.c=c
        self.lock=threading.Lock()
        self.local={"latest":None,"history":[],"error":"Waiting for CSV","checked_at":None}
        self.weather={"current":None,"hourly":{},"error":"Waiting for Open-Meteo","fetched_at":None}
    def local_once(self):
        try:
            latest, hist=snapshot(self.c["csv_path"],self.c["timezone"])
            result={"latest":latest,"history":hist[-168:],"checked_at":time.time(),
                    "error":None if latest else "CSV has no valid readings."}
        except (OSError,ValueError,KeyError) as exc:
            result={"latest":None,"history":[],"checked_at":time.time(),"error":f"CSV unavailable: {exc}"}
        with self.lock: self.local=result
    def weather_once(self):
        c=self.c
        try:
            lat,lon=c.get("latitude"),c.get("longitude")
            if lat is None or lon is None: raise ValueError("Set station latitude and longitude in config.json.")
            if not (-90<=float(lat)<=90 and -180<=float(lon)<=180): raise ValueError("Invalid station coordinates.")
            params={"latitude":lat,"longitude":lon,"timezone":"UTC","timeformat":"unixtime",
                    "current":"temperature_2m,relative_humidity_2m,surface_pressure,wind_speed_10m,precipitation,weather_code",
                    "hourly":"temperature_2m,relative_humidity_2m,surface_pressure","forecast_days":3,
                    "wind_speed_unit":"kmh"}
            with urlopen("https://api.open-meteo.com/v1/forecast?"+urlencode(params),timeout=12) as response:
                raw=json.load(response)
            current=raw["current"]
            result={"current":{"t":current["time"],"temperature":current.get("temperature_2m"),
                       "humidity":current.get("relative_humidity_2m"),"pressure":current.get("surface_pressure"),
                       "wind_speed":current.get("wind_speed_10m"),"rainfall":current.get("precipitation"),
                       "weather_code":current.get("weather_code")},
                    "hourly":{str(t):{k:raw["hourly"][v][i] for k,v in
                        zip(CORE,("temperature_2m","relative_humidity_2m","surface_pressure"))}
                        for i,t in enumerate(raw["hourly"]["time"])},
                    "error":None,"fetched_at":time.time()}
            with self.lock: self.weather=result
        except Exception as exc:
            with self.lock: self.weather={**self.weather,"error":str(exc)}
    def start(self):
        def loop(fn,interval):
            while True:
                try: fn()
                except Exception: logging.exception("Background update failed")
                time.sleep(interval)
        for fn, interval in ((self.local_once,max(5,int(self.c.get("sensor_poll_seconds",10)))),
                             (self.weather_once,max(60,int(self.c.get("api_poll_seconds",300))))):
            threading.Thread(target=loop,args=(fn,interval),daemon=True).start()
    def dashboard(self):
        with self.lock:
            local=self.local.copy(); weather=self.weather.copy()
        latest=local["latest"]; age=time.time()-latest["t"] if latest else None
        return {"station":self.c.get("station_name","WeatherCast"),"local":local,
                "weather":{k:v for k,v in weather.items() if k!="hourly"},
                "sensor_stale":age is None or age>self.c.get("stale_after_seconds",120) or age < -300,
                "weather_stale":bool(weather["error"]) or not weather["fetched_at"] or
                    time.time()-weather["fetched_at"]>2*self.c.get("api_poll_seconds",300),
                "model_ready":(ROOT/"model.npz").is_file()}
    def forecast(self):
        if not (ROOT/"model.npz").is_file():
            raise ValueError("No trained model. Run train_model.py using your local CSV first.")
        with self.lock: hist=self.local["history"][:]; weather=self.weather.copy()
        # Ignore the unfinished current hourly bucket.
        now=int(time.time()); recent=[r for r in hist if r["t"]+3600<=now][-LOOKBACK:]
        if len(recent)!=LOOKBACK or any(b["t"]-a["t"]!=3600 for a,b in zip(recent,recent[1:])):
            raise ValueError("Need 24 consecutive completed hourly measurements.")
        if now-(recent[-1]["t"]+3600)>7200:
            raise ValueError("Latest complete sensor history is stale. Resume collection before forecasting.")
        x=np.array([[r.get(k) for k in FEATURES] for r in recent],dtype=float)[None,:,:]
        if not np.isfinite(x).all(): raise ValueError("Recent readings have missing temperature, humidity or pressure.")
        with np.load(ROOT/"model.npz",allow_pickle=False) as model:
            meta=json.loads(str(model["metadata"]))
            if meta["features"]!=list(FEATURES) or meta["lookback"]!=LOOKBACK or meta["horizons"]!=list(HORIZONS):
                raise ValueError("Model metadata does not match this dashboard.")
            p={k:model[k] for k in ("W","b","V","a")}
            pred=predict(p,x,model["mean"],model["scale"])[0]
        if not np.isfinite(pred).all(): raise ValueError("Model produced invalid numbers. Retrain using valid measurements.")
        base=recent[-1]["t"]
        result=[]
        for i,h in enumerate(HORIZONS):
            t=base+h*3600; values=dict(zip(FEATURES,map(float,pred[i])))
            result.append({"hours":h,"t":t,"values":values,"open_meteo":weather["hourly"].get(str(t)),
                           "in_past":t<now})
        return {"predictions":result,"metadata":meta,"based_on":base,"api_error":weather["error"]}

def handler(station):
    class Handler(BaseHTTPRequestHandler):
        def json(self,data,status=200):
            body=json.dumps(data,allow_nan=False).encode()
            self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            path=urlsplit(self.path).path
            if path=="/api/snapshot": return self.json(station.dashboard())
            files={"/":("index.html","text/html"),"/app.css":("app.css","text/css"),
                   "/app.js":("app.js","text/javascript")}
            if path not in files: return self.json({"error":"Not found"},404)
            name,mime=files[path]; body=(ROOT/"static"/name).read_bytes()
            self.send_response(200); self.send_header("Content-Type",mime+"; charset=utf-8")
            self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            if urlsplit(self.path).path!="/api/predict": return self.json({"error":"Not found"},404)
            if self.headers.get("Origin") not in (None,f"http://127.0.0.1:{station.c.get('port',5000)}"):
                return self.json({"error":"Invalid origin"},403)
            try: return self.json(station.forecast())
            except (ValueError,KeyError,OSError,TypeError) as exc: return self.json({"error":str(exc)},409)
        def log_message(self,*args): pass
    return Handler

if __name__=="__main__":
    c=config(); s=Station(c); s.start()
    address=("127.0.0.1",int(c.get("port",5000)))
    logging.info("WeatherCast available at http://%s:%s",*address)
    ThreadingHTTPServer(address,handler(s)).serve_forever()
