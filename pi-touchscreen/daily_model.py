"""10-day direct LSTM. Daily means require 18 valid, distinct local hours per variable."""
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import numpy as np
from lstm import FEATURES
DAYS=tuple(range(1,11))
LOOKBACK=7
MIN_HOURS=18

def daily(history,tz,now=None):
    zone=ZoneInfo(tz); today=datetime.now(zone).date() if now is None else datetime.fromtimestamp(now,zone).date()
    buckets={}
    for item in history:
        t=datetime.fromtimestamp(item["t"]+1800,zone)
        if t.date()>=today: continue
        bucket=buckets.setdefault(t.date(),{})
        for key in FEATURES:
            val=item.get(key)
            if val is not None and np.isfinite(val):
                bucket.setdefault(key,{})[t.hour]=float(val)
    result=[]
    for day,bucket in sorted(buckets.items()):
        if all(len(bucket.get(k,{}))>=MIN_HOURS for k in FEATURES):
            result.append({"day":day.toordinal(),**{k:float(np.mean(list(bucket[k].values()))) for k in FEATURES}})
    return result

def windows(history):
    x,y,t,end=[],[],[],[]
    for i in range(LOOKBACK-1,len(history)-len(DAYS)):
        seq=history[i-LOOKBACK+1:i+len(DAYS)+1]
        if any(b["day"]-a["day"]!=1 for a,b in zip(seq,seq[1:])): continue
        inp=np.array([[r[k] for k in FEATURES] for r in seq[:LOOKBACK]],dtype=float)
        out=np.array([[r[k] for k in FEATURES] for r in seq[LOOKBACK:]],dtype=float)
        if np.isfinite(inp).all() and np.isfinite(out).all():
            x.append(inp); y.append(out); t.append(seq[LOOKBACK-1]["day"]);end.append(seq[-1]["day"])
    return np.array(x),np.array(y),np.array(t),np.array(end)

def recent_input(history,tz,now=None):
    zone=ZoneInfo(tz); today=datetime.now(zone).date() if now is None else datetime.fromtimestamp(now,zone).date()
    history=history[-LOOKBACK:]
    if len(history)!=LOOKBACK or any(b["day"]-a["day"]!=1 for a,b in zip(history,history[1:])):
        raise ValueError("Need seven consecutive complete local days (at least 18 hourly values per variable each day).")
    if history[-1]["day"]!=(today-timedelta(days=1)).toordinal():
        raise ValueError("Yesterday's sensor history is incomplete or stale. Keep the logger running.")
    x=np.array([[r[k] for k in FEATURES] for r in history],dtype=float)[None,:,:]
    if not np.isfinite(x).all(): raise ValueError("Daily history has invalid data.")
    return x,history[-1]["day"]

def daily_records(records,tz,now=None):
    """Aggregate timestamps in the station timezone, including half-hour offsets."""
    zone=ZoneInfo(tz);today=datetime.now(zone).date() if now is None else datetime.fromtimestamp(now,zone).date()
    buckets={}
    for r in records:
        t=datetime.fromtimestamp(r["t"],zone)
        if t.date()>=today:continue
        groups=buckets.setdefault(t.date(),{})
        for key in FEATURES:
            v=r.get(key)
            if v is not None and np.isfinite(v):
                hours=groups.setdefault(key,{})
                total,count=hours.get(t.hour,(0.,0))
                hours[t.hour]=(total+v,count+1)
    result=[]
    for d,groups in sorted(buckets.items()):
        if all(len(groups.get(k,{}))>=MIN_HOURS for k in FEATURES):
            result.append({"day":d.toordinal(),**{k:float(np.mean([total/count for total,count in groups[k].values()])) for k in FEATURES}})
    return result
