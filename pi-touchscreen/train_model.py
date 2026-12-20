"""Train on existing local measurements; never fabricates samples or uses API data as labels."""
import argparse
import json
import time
from pathlib import Path
import numpy as np
from data import rows, hourly, iso
from lstm import windows, train, predict, HORIZONS, FEATURES, LOOKBACK

ROOT = Path(__file__).resolve().parent
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--timezone", default="Asia/Kolkata")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--output", default=str(ROOT/"model.npz"))
    args=ap.parse_args()
    if not 1 <= args.epochs <= 1000: ap.error("epochs must be 1–1000")
    history=[r for r in hourly(rows(args.csv,args.timezone)) if r["t"]+3600<=time.time()]
    if len(history)<100: ap.error("Need more hourly observations; collect several days of complete readings.")
    x,y,t,end=windows(history)
    if len(x)<40: ap.error("Need more complete, consecutive hourly temperature/humidity/pressure measurements.")
    cut=t[int(len(t)*.8)]
    # Purge training targets that overlap the holdout time range.
    tr=end<cut; te=t>=cut
    if tr.sum()<32 or te.sum()<8: ap.error("Insufficient chronological train/holdout windows. Collect more continuous history.")
    mean=x[tr].reshape(-1,len(FEATURES)).mean(0)
    scale=x[tr].reshape(-1,len(FEATURES)).std(0)
    scale=np.where(scale<1e-6,1,scale)
    print(f"Training windows: {tr.sum()} | Holdout windows: {te.sum()}")
    p=train((x[tr]-mean)/scale,(y[tr]-mean)/scale,args.epochs)
    pred=predict(p,x[te],mean,scale)
    actual=y[te]; error=pred-actual
    base=x[te][:,-1,None,:]-actual
    metrics={}
    for i,h in enumerate(HORIZONS):
        metrics[str(h)]={}
        for j,k in enumerate(FEATURES):
            e=error[:,i,j]; b=base[:,i,j]
            metrics[str(h)][k]={"mae":float(np.mean(abs(e))),"rmse":float(np.sqrt(np.mean(e**2))),
                               "baseline_mae":float(np.mean(abs(b)))}
    meta={"lookback":LOOKBACK,"features":list(FEATURES),"horizons":list(HORIZONS),
          "training_windows":int(tr.sum()),"test_windows":int(te.sum()),
          "trained_through":iso(int(end[tr].max())),"metrics":metrics}
    dest=Path(args.output).expanduser()
    if dest.suffix != ".npz": ap.error("Output must end in .npz")
    # Atomic replacement avoids partial model reads while dashboard is running.
    temp=dest.with_name(dest.stem+".tmp.npz")
    np.savez_compressed(temp,**p,mean=mean,scale=scale,metadata=json.dumps(meta))
    temp.replace(dest)
    print(json.dumps(meta,indent=2))
    print(f"Saved {dest}")

if __name__=="__main__": main()
