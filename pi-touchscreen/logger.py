"""Integrated Mega serial monitor and append-only local CSV writer."""
import csv
import json
import re
import threading
import time
from collections import deque
from datetime import datetime,timezone
from pathlib import Path
from data import ALIASES,CORE,number

SCHEMA=("timestamp","temperature_c","humidity_percent","pressure_hpa","wind_speed_kmh","rainfall_mm","air_quality","uv_index","weather_status")
KEYS=("temperature","humidity","pressure","wind_speed","rainfall","air_quality","uv_index","weather_status")
BAUDS=(4800,9600,19200,38400,57600,115200,230400)
EXTRA={"rain_state","rain_raw"}
def clean(s):return re.sub(r"[^a-z0-9]","",s.lower())
NAMES={clean(v):k for k,names in ALIASES.items() for v in names}
NAMES.update({clean(k):k for k in KEYS+tuple(EXTRA)})
NAMES.update({"temp": "temperature","temperaturec":"temperature","humiditypercent":"humidity","pressurehpa":"pressure","windspeedkmh":"wind_speed","rainfallmm":"rainfall","rainstatus":"rain_state","rainstate":"rain_state","rainraw":"rain_raw","rainvalue":"rain_raw","weather":"weather_status","condition":"weather_status","status":"weather_status","airqualityindex":"air_quality","uv":"uv_index","timestamp":"timestamp","recordedat":"timestamp","time":"timestamp"})
def key_of(name):
    k=clean(str(name))
    if k in NAMES:return NAMES[k]
    for suffix in ("degc","celsius","percent","hpa","kmh","mm"):
        if k.endswith(suffix) and k[:-len(suffix)] in NAMES:return NAMES[k[:-len(suffix)]]
    return None
def value_of(k,v):
    if k in ("weather_status","rain_state"):return str(v).strip() or None
    if v is None:return None
    if isinstance(v,(int,float)):return number(v)
    # Accept a number followed by a unit, not arbitrary numbers embedded in an error.
    m=re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)(?:\s*[^0-9].*)?$",str(v))
    return number(m.group(1)) if m else None
def complete(r):return all(r.get(k) is not None for k in CORE)

class Parser:
    def __init__(self):self.block={};self.header=None
    def flush(self):
        r=self.block;self.block={}
        return [r] if complete(r) else []
    def feed(self,line):
        s=line.strip()
        if not s or re.fullmatch(r"[-=_*]{3,}",s):return self.flush()
        if s.startswith("{"):
            try:
                raw=json.loads(s);r={}
                for k,v in raw.items():
                    key=key_of(k)
                    if key and key!="timestamp":r[key]=value_of(key,v)
                return self.flush()+([r] if complete(r) else [])
            except (ValueError,AttributeError):return []
        if "\t" in s or "," in s:
            try:
                parts=next(csv.reader([s],delimiter="\t" if "\t" in s else ","))
                names=[key_of(v) for v in parts]
                if all(k in names for k in CORE):
                    self.header=names;return self.flush()
                header=self.header if self.header and len(self.header)==len(parts) else (("timestamp",)+KEYS if len(parts)==9 else KEYS if len(parts)==8 else None)
                if header:
                    r={k:value_of(k,v) for k,v in zip(header,parts) if k and k!="timestamp"}
                    if complete(r):return self.flush()+[r]
            except csv.Error:pass
        if ":" in s or "=" in s:
            m=re.match(r"^\s*([^:=]+)[:=]\s*(.*)$",s)
            if m:
                k=key_of(m.group(1))
                if k and k!="timestamp":
                    result=self.flush() if k=="temperature" and "temperature" in self.block else []
                    self.block[k]=value_of(k,m.group(2));return result
        return []
def append_row(path,record):
    target=Path(path).expanduser()
    if not complete(record):raise ValueError("Incomplete temperature, humidity or pressure")
    target.parent.mkdir(parents=True,exist_ok=True)
    header=list(SCHEMA);delimiter=","
    if target.exists() and target.stat().st_size:
        with target.open(encoding="utf-8-sig",newline="") as f:
            first=f.readline();delimiter="\t" if "\t" in first else ",";header=next(csv.reader([first],delimiter=delimiter))
        keys=[key_of(k) for k in header]
        if "timestamp" not in keys or not all(k in keys for k in CORE):raise ValueError("Existing CSV header is incompatible; configure a separate CSV file rather than overwriting it.")
        with target.open("rb") as f:
            f.seek(-1,2)
            needs_break=f.read(1) not in (b"\n",b"\r")
    else:needs_break=False
    values={**record,"timestamp":datetime.now(timezone.utc).isoformat()}
    with target.open("a",encoding="utf-8",newline="") as f:
        if needs_break:f.write("\n")
        w=csv.writer(f,delimiter=delimiter)
        if f.tell()==0:w.writerow(header)
        w.writerow([values.get(key_of(k),"") for k in header])
    return [k for k in record if record[k] is not None and k not in [key_of(n) for n in header]]

def ports():
    try:
        from serial.tools import list_ports
        return [{"device":p.device,"description":p.description or p.device} for p in list_ports.comports() if p.device.startswith(("/dev/ttyACM","/dev/ttyUSB","/dev/serial/"))]
    except ImportError:return []

class Logger:
    def __init__(self,path,state_file):
        self.path=path;self.state_file=Path(state_file);self.lock=threading.RLock();self.configure_lock=threading.Lock();self.stop_event=None;self.thread=None
        self.settings={"enabled":False,"device":"","baud":9600}
        try:self.settings.update(json.loads(self.state_file.read_text()))
        except (OSError,ValueError):pass
        self.raw=deque(maxlen=40);self.count=0;self.last=None;self.last_raw=None;self.connection="Stopped";self.error=None;self.warning=None
    def status(self):
        with self.lock:return {**self.settings,"connection":self.connection,"error":self.error,"warning":self.warning,"last_write":self.last,"last_raw":self.last_raw,"rows_written":self.count,"raw":list(self.raw),"csv_path":str(self.path),"ports":ports(),"bauds":list(BAUDS)}
    def persist(self):
        tmp=self.state_file.with_suffix(".tmp");tmp.write_text(json.dumps(self.settings));tmp.replace(self.state_file)
    def configure(self,enabled,device,baud):
        with self.configure_lock:return self._configure(enabled,device,baud)
    def _configure(self,enabled,device,baud):
        if enabled:
            if device not in {p["device"] for p in ports()}:raise ValueError("Select an available Mega USB serial port.")
            if baud not in BAUDS:raise ValueError("Invalid baud rate.")
        # Serialize stopping and restarting; never have two active writers.
        with self.lock:
            if self.stop_event:self.stop_event.set()
            old=self.thread
        if old and old.is_alive():old.join(timeout=4)
        if old and old.is_alive():raise ValueError("Logger is still closing; try again.")
        with self.lock:
            self.settings={"enabled":enabled,"device":device,"baud":baud};self.persist()
            self.start_if_enabled()
    def start_if_enabled(self):
        with self.lock:
            if not self.settings["enabled"]:self.connection="Stopped";return
            self.stop_event=threading.Event();self.thread=threading.Thread(target=self.run,args=(self.stop_event,self.settings.copy()),daemon=True);self.thread.start()
    def run(self,stop,settings):
        try:import serial
        except ImportError:
            with self.lock:self.connection="Unavailable";self.error="Install python3-serial and restart the service."
            return
        while not stop.is_set():
            try:
                with self.lock:self.connection="Connecting";self.error=None
                parser=Parser()
                with serial.Serial(settings["device"],settings["baud"],timeout=.4,exclusive=True) as ser:
                    # Reading may reset the Mega; wait for its regular output.
                    with self.lock:self.connection="Connected"
                    last=time.monotonic();buffer=b""
                    while not stop.is_set():
                        raw=ser.read_until(b"\n",size=4096)
                        if raw:
                            buffer+=raw
                            if not buffer.endswith(b"\n"):
                                if len(buffer)>8192:buffer=b""
                                continue
                            raw=buffer;buffer=b""
                            line=raw.decode("utf-8",errors="replace").rstrip("\r\n")
                            with self.lock:self.raw.append(line[:400]);self.last_raw=time.time()
                            last=time.monotonic();found=parser.feed(line)
                        else:
                            found=parser.flush() if not buffer and time.monotonic()-last>2.5 else []
                        for record in found:
                            if stop.is_set():break
                            missing=append_row(self.path,record)
                            with self.lock:self.count+=1;self.last=time.time();self.error=None;self.warning=("CSV omits fields: "+", ".join(missing)) if missing else None
            except (OSError,ValueError,serial.SerialException) as exc:
                with self.lock:self.connection="Retrying";self.error=str(exc)
                stop.wait(3)
        with self.lock:self.connection="Stopped"
