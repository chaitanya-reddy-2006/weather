"""Train a 7-day input / 10-day output LSTM from actual local sensor readings."""
import argparse
import json
from datetime import date
from pathlib import Path
import numpy as np
from data import rows,hourly
from daily_model import daily_records, windows,DAYS,LOOKBACK,MIN_HOURS
from lstm import train,predict,FEATURES

ROOT=Path(__file__).resolve().parent
def fit(history,epochs=100):
    x,y,t,end=windows(history)
    if len(x)<50: raise ValueError("Insufficient consecutive complete days for a 10-day model. Collect more data; several months or longer are recommended.")
    cut=t[int(len(t)*.8)]; tr=end<cut;te=t>=cut
    if tr.sum()<32 or te.sum()<8: raise ValueError("Not enough independent chronological training and holdout windows; collect more continuous days.")
    mu=x[tr].reshape(-1,len(FEATURES)).mean(0);sd=x[tr].reshape(-1,len(FEATURES)).std(0);sd=np.where(sd<1e-6,1,sd)
    p=train((x[tr]-mu)/sd,(y[tr]-mu)/sd,epochs)
    test=predict(p,x[te],mu,sd);err=test-y[te];baseline=x[te][:,-1,None,:]-y[te]
    metrics={str(h):{k:{"mae":float(np.mean(abs(err[:,i,j]))),"rmse":float(np.sqrt(np.mean(err[:,i,j]**2))),"baseline_mae":float(np.mean(abs(baseline[:,i,j])))} for j,k in enumerate(FEATURES)} for i,h in enumerate(DAYS)}
    meta={"kind":"daily_lstm_v1","features":list(FEATURES),"lookback":LOOKBACK,"horizons":list(DAYS),"min_hours":MIN_HOURS,"training_windows":int(tr.sum()),"test_windows":int(te.sum()),"trained_through":date.fromordinal(int(end[tr].max())).isoformat(),"metrics":metrics}
    return p,mu,sd,meta

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--csv",required=True);ap.add_argument("--timezone",default="Asia/Kolkata")
    ap.add_argument("--epochs",type=int,default=100);ap.add_argument("--output",default=str(ROOT/"model_daily.npz"));a=ap.parse_args()
    if not 1<=a.epochs<=1000: ap.error("epochs must be 1–1000")
    try: p,mu,sd,meta=fit(daily_records(rows(a.csv,a.timezone),a.timezone),a.epochs)
    except (OSError,ValueError) as exc: ap.error(str(exc))
    meta["timezone"]=a.timezone
    dest=Path(a.output).expanduser()
    if dest.suffix!=".npz":ap.error("Output must be .npz")
    tmp=dest.with_name(dest.stem+".tmp.npz")
    np.savez_compressed(tmp,**p,mean=mu,scale=sd,metadata=json.dumps(meta));tmp.replace(dest)
    print(json.dumps(meta,indent=2));print("Saved",dest)

if __name__=="__main__":main()
