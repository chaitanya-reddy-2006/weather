"""Local WeatherCast dashboard, logger and forecast APIs."""
import json
import logging
import math
import subprocess
import sys
import threading
import time
from datetime import datetime,date
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode,urlsplit,parse_qs
from urllib.request import urlopen
from zoneinfo import ZoneInfo
import numpy as np
from data import snapshot,CORE,hourly,rows
from lstm import predict,FEATURES,HORIZONS,LOOKBACK
from daily_model import (daily_records,recent_input,DAYS,LOOKBACK as DAILY_LOOKBACK,
    FEATURES as DAILY_FEATURES,MODEL_KIND,MODEL_FILE,AGGREGATIONS,physical_predictions,weather_status)
from logger import Logger
from kiosk import close_kiosk

ROOT=Path(__file__).resolve().parent
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
def config():
    c=json.loads((ROOT/"config.json").read_text())
    c["csv_path"]=str(Path(c["csv_path"]).expanduser().resolve())
    return c
def fetch(url,params):
    with urlopen(url+"?"+urlencode(params),timeout=15) as response:return json.load(response)
def initial_location(c):
    try:return json.loads((ROOT/"location.json").read_text())
    except (OSError,ValueError):
        return {"name":c.get("station_name","Configured location"),"latitude":c.get("latitude"),"longitude":c.get("longitude"),"timezone":c.get("timezone","Asia/Kolkata")}
def blank_weather(error):
    return {"current":None,"daily":[],"error":error,"fetched_at":None}

def weather_for(place):
    lat,lon=place.get("latitude"),place.get("longitude")
    if lat is None or lon is None:raise ValueError("Search and select a weather location.")
    if not (-90<=float(lat)<=90 and -180<=float(lon)<=180):raise ValueError("Invalid station coordinates.")
    raw=fetch("https://api.open-meteo.com/v1/forecast",{"latitude":lat,"longitude":lon,"timezone":place.get("timezone") or "auto",
        "current":"temperature_2m,relative_humidity_2m,surface_pressure,wind_speed_10m,precipitation,weather_code,is_day",
        "hourly":"relative_humidity_2m,surface_pressure,wind_speed_10m","daily":"temperature_2m_mean,temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,wind_speed_10m_max,uv_index_max",
        "forecast_days":10,"wind_speed_unit":"kmh"})
    current=raw["current"]
    zone=ZoneInfo(raw.get("timezone") or place.get("timezone") or "UTC")
    t=datetime.fromisoformat(current["time"])
    now=int((t if t.tzinfo else t.replace(tzinfo=zone)).timestamp())
    hours=raw["hourly"];byday={}
    for i,t in enumerate(hours["time"]):
        b=byday.setdefault(t[:10],{"humidity":[],"pressure":[],"wind_speed":[]})
        for k,v in (("humidity","relative_humidity_2m"),("pressure","surface_pressure"),("wind_speed","wind_speed_10m")):
            x=hours.get(v,[None]*len(hours["time"]))[i]
            if x is not None and math.isfinite(x):b[k].append(x)
    d=raw["daily"];forecast=[]
    mapping={"temperature":"temperature_2m_mean","high":"temperature_2m_max","low":"temperature_2m_min","rainfall":"precipitation_sum","weather_code":"weather_code","wind_speed_max":"wind_speed_10m_max","uv_index":"uv_index_max"}
    for i,day in enumerate(d["time"]):
        item={"date":day,**{k:d.get(v,[None]*len(d["time"]))[i] for k,v in mapping.items()}}
        for k in ("humidity","pressure","wind_speed"):
            a=byday.get(day,{}).get(k,[]);item[k]=sum(a)/len(a) if a else None
        forecast.append(item)
    return {"current":{"t":now,"is_day":current.get("is_day"),"temperature":current.get("temperature_2m"),"humidity":current.get("relative_humidity_2m"),"pressure":current.get("surface_pressure"),"wind_speed":current.get("wind_speed_10m"),"rainfall":current.get("precipitation"),"weather_code":current.get("weather_code")},
        "daily":forecast,"error":None,"fetched_at":time.time()}

class Station:
    def __init__(self,c):
        self.c=c;self.lock=threading.RLock();self.wake=threading.Event();self.location=initial_location(c);self.rev=0;self.search_results={}
        self.local={"latest":None,"history":[],"error":"Waiting for CSV","checked_at":None}
        self.weather=blank_weather("Waiting for Open-Meteo")
        self.logger=Logger(c["csv_path"],ROOT/"logger_state.json")
        self.training={"running":False,"message":"Train the seven-parameter 10-day model from complete local CSV history."}
    def local_once(self):
        try:
            latest,hist=snapshot(self.c["csv_path"],self.c["timezone"])
            result={"latest":latest,"history":hist[-240:],"checked_at":time.time(),"error":None if latest else "CSV has no valid readings."}
        except (OSError,ValueError,KeyError) as exc:
            result={"latest":None,"history":[],"checked_at":time.time(),"error":f"CSV unavailable: {exc}"}
        with self.lock:self.local=result
    def search(self,q):
        q=q.strip()
        if not 2<=len(q)<=100:raise ValueError("Enter a city or place name (2–100 characters).")
        raw=fetch("https://geocoding-api.open-meteo.com/v1/search",{"name":q,"count":8,"language":"en","format":"json"})
        results=[{k:v.get(k) for k in ("id","name","admin1","country","latitude","longitude","timezone")} for v in raw.get("results",[]) if v.get("id") is not None and v.get("timezone")]
        with self.lock:
            self.search_results.update({str(v["id"]):v for v in results})
            if len(self.search_results)>100:self.search_results={str(v["id"]):v for v in results}
        return results
    def select(self,id):
        with self.lock:
            if str(id) not in self.search_results:raise ValueError("Search again and choose a result.")
            place=self.search_results[str(id)]
            tmp=ROOT/"location.tmp";tmp.write_text(json.dumps(place));tmp.replace(ROOT/"location.json")
            self.location=place;self.rev+=1;self.weather=blank_weather("Loading selected location");self.wake.set()
        return place
    def weather_once(self):
        with self.lock:place=self.location.copy();revision=self.rev
        try:result=weather_for(place)
        except Exception as exc:
            with self.lock:
                if revision==self.rev:self.weather={**self.weather,"error":str(exc)}
            return
        with self.lock:
            if revision==self.rev:self.weather=result
    def start(self):
        def local_loop():
            while True:
                try:self.local_once()
                except Exception:logging.exception("Local update failed")
                time.sleep(max(5,int(self.c.get("sensor_poll_seconds",10))))
        def weather_loop():
            while True:
                self.wake.clear();self.weather_once();self.wake.wait(max(60,int(self.c.get("api_poll_seconds",300))))
        threading.Thread(target=local_loop,daemon=True).start();threading.Thread(target=weather_loop,daemon=True).start()
        self.logger.start_if_enabled()
    def dashboard(self):
        with self.lock:
            local=self.local.copy();weather=self.weather.copy();location=self.location.copy();training=self.training.copy()
        local["history"]=local["history"][-168:]
        latest=local["latest"];age=time.time()-latest["t"] if latest else None
        return {"station":self.c.get("station_name","WeatherCast"),"local":local,"weather":weather,"location":location,"training":training,
            "sensor_stale":age is None or age>self.c.get("stale_after_seconds",120) or age < -300,
            "weather_stale":bool(weather["error"]) or not weather["fetched_at"] or time.time()-weather["fetched_at"]>2*self.c.get("api_poll_seconds",300),
            "model_ready":(ROOT/MODEL_FILE).is_file()}
    def train_daily(self):
        with self.lock:
            if self.training["running"]:raise ValueError("Training already running.")
            self.training={"running":True,"message":"Preparing daily sensor history…"}
        def task():
            try:
                args=[sys.executable,str(ROOT/"train_daily.py"),"--csv",self.c["csv_path"],"--timezone",self.c["timezone"]]
                with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) as process:
                    lines=[]
                    for line in process.stdout:
                        lines.append(line.strip());lines=lines[-8:]
                        if line.startswith("Epoch"):
                            with self.lock:self.training={"running":True,"message":line.strip()}
                    ok=process.wait()==0
                message="Training complete. Run your 10-day prediction." if ok else next((line for line in reversed(lines) if "error:" in line),"Training failed: "+" ".join(lines)[-350:])
            except Exception as exc:message=f"Training failed: {exc}"
            with self.lock:self.training={"running":False,"message":message}
        threading.Thread(target=task,daemon=True).start()
    def forecast_daily(self):
        if not (ROOT/MODEL_FILE).is_file():raise ValueError("Train the new seven-parameter 10-day model first. Older three-parameter weights cannot predict the extra fields; Open-Meteo works independently.")
        hist=daily_records(rows(self.c["csv_path"],self.c["timezone"],tail_bytes=32*1024*1024),self.c["timezone"])
        try:x,base=recent_input(hist,self.c["timezone"])
        except ValueError:
            # A high-rate CSV may contain fewer than 7 days in the tail.
            hist=daily_records(rows(self.c["csv_path"],self.c["timezone"]),self.c["timezone"])
            x,base=recent_input(hist,self.c["timezone"])
        with np.load(ROOT/MODEL_FILE,allow_pickle=False) as model:
            meta=json.loads(str(model["metadata"]))
            if meta.get("kind")!=MODEL_KIND or meta.get("aggregations")!=AGGREGATIONS or meta.get("features")!=list(DAILY_FEATURES) or meta["lookback"]!=DAILY_LOOKBACK or meta["horizons"]!=list(DAYS) or meta.get("timezone")!=self.c["timezone"]:raise ValueError("10-day model settings differ from the station; retrain.")
            p={k:model[k] for k in ("W","b","V","a")};pred=physical_predictions(predict(p,x,model["mean"],model["scale"])[0])
        with self.lock:weather=self.weather.copy();location=self.location.copy()
        api={r["date"]:r for r in weather["daily"]}
        # Results refer to the station's local calendar days, not the user's selected remote location.
        predictions=[]
        for i,h in enumerate(DAYS):
            values=dict(zip(DAILY_FEATURES,map(float,pred[i])))
            values["weather_status"]=weather_status(values)
            day=date.fromordinal(base+h).isoformat()
            predictions.append({"day":h,"date":day,"values":values,"open_meteo":api.get(day)})
        return {"predictions":predictions,
            "metadata":meta,"based_on":date.fromordinal(base).isoformat(),"api_location":location.get("name"),"api_error":weather["error"]}
    # Legacy hourly method stays available for existing tests and previous model files.
    def forecast(self):
        if not (ROOT/"model.npz").is_file():raise ValueError("No trained hourly model.")
        with self.lock:hist=self.local["history"][:]
        now=int(time.time());recent=[r for r in hist if r["t"]+3600<=now][-LOOKBACK:]
        if len(recent)!=LOOKBACK or any(b["t"]-a["t"]!=3600 for a,b in zip(recent,recent[1:])):raise ValueError("Need 24 consecutive completed hourly measurements.")
        if now-(recent[-1]["t"]+3600)>7200:raise ValueError("Latest complete sensor history is stale.")
        x=np.array([[r.get(k) for k in FEATURES] for r in recent],dtype=float)[None,:,:]
        if not np.isfinite(x).all():raise ValueError("Recent readings are missing.")
        with np.load(ROOT/"model.npz",allow_pickle=False) as model:
            meta=json.loads(str(model["metadata"]))
            if meta["features"]!=list(FEATURES) or meta["lookback"]!=LOOKBACK or meta["horizons"]!=list(HORIZONS):raise ValueError("Model metadata mismatch.")
            p={k:model[k] for k in ("W","b","V","a")};pred=predict(p,x,model["mean"],model["scale"])[0]
        return {"predictions":[{"hours":h,"t":recent[-1]["t"]+h*3600,"values":dict(zip(FEATURES,map(float,pred[i])))} for i,h in enumerate(HORIZONS)],"metadata":meta}

def handler(station):
    class Handler(BaseHTTPRequestHandler):
        def json(self,data,status=200):
            body=json.dumps(data,allow_nan=False).encode()
            self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            parsed=urlsplit(self.path);path=parsed.path
            if path=="/api/snapshot":return self.json(station.dashboard())
            if path=="/api/logger":return self.json(station.logger.status())
            if path=="/api/places":
                try:return self.json({"results":station.search(parse_qs(parsed.query).get("q",[""])[0])})
                except Exception as exc:return self.json({"error":str(exc)},400)
            files={"/":("index.html","text/html"),"/app.css":("app.css","text/css"),"/app.js":("app.js","text/javascript"),"/touch-keyboard.js":("touch-keyboard.js","text/javascript")}
            if path not in files:return self.json({"error":"Not found"},404)
            name,mime=files[path];body=(ROOT/"static"/name).read_bytes()
            self.send_response(200);self.send_header("Content-Type",mime+"; charset=utf-8");self.send_header("Cache-Control","no-cache");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_POST(self):
            if self.headers.get("Origin") not in (None,f"http://127.0.0.1:{station.c.get('port',5000)}"):return self.json({"error":"Invalid origin"},403)
            try:
                path=urlsplit(self.path).path
                n=int(self.headers.get("Content-Length",0))
                if n>8192:return self.json({"error":"Request too large"},413)
                body=json.loads(self.rfile.read(n)) if n else {}
                if path=="/api/predict":return self.json(station.forecast_daily())
                if path=="/api/predict-hourly":return self.json(station.forecast())
                if path=="/api/location":return self.json(station.select(body["id"]))
                if path=="/api/logger":
                    station.logger.configure(bool(body["enabled"]),str(body.get("device","")),int(body.get("baud",9600)))
                    return self.json(station.logger.status())
                if path=="/api/train":station.train_daily();return self.json({"ok":True},202)
                if path=="/api/exit-kiosk":
                    if self.headers.get("Origin") != f"http://127.0.0.1:{station.c.get('port',5000)}":return self.json({"error":"Invalid origin"},403)
                    close_kiosk(int(station.c.get('port',5000)))
                    return self.json({"ok":True})
                return self.json({"error":"Not found"},404)
            except (ValueError,KeyError,OSError,TypeError) as exc:return self.json({"error":str(exc)},409)
        def log_message(self,*args):pass
    return Handler
if __name__=="__main__":
    c=config();s=Station(c);s.start();address=("127.0.0.1",int(c.get("port",5000)))
    logging.info("WeatherCast available at http://%s:%s",*address);ThreadingHTTPServer(address,handler(s)).serve_forever()
