import csv
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import numpy as np
from data import rows,hourly
from lstm import windows,init,forward,grad,train,predict,FEATURES,HORIZONS,LOOKBACK
from app import Station,handler

def series(n=190):
    end=int(time.time())//3600*3600-3600
    return [{"t":end-(n-1-i)*3600,"temperature":28+np.sin(i/5),"humidity":65+np.cos(i/7)*3,
             "pressure":1010+np.sin(i/11)*2} for i in range(n)]

class Tests(unittest.TestCase):
    def test_csv_alias_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"readings.csv"
            p.write_text("timestamp,temperature_c,humidity_percent,pressure_hpa,rain_raw\n2026-12-18T10:30:00+05:30,28,,1012,300\n")
            r=list(rows(p))[0]
            self.assertEqual(r["temperature"],28)
            self.assertIsNone(r["humidity"])
            self.assertIsNone(r["rainfall"])
            self.assertEqual(r["rain_raw"],300)
    def test_windows(self):
        h=series()
        x,y,t,end=windows(h)
        self.assertEqual(x.shape[-2:],(24,3))
        self.assertEqual(y.shape[-2:],(3,3))
        self.assertTrue(np.all(end-t==24*3600))
        self.assertLess(len(windows(h[:75]+h[77:])[0]),len(x))
        self.assertAlmostEqual(y[0,0,0],h[24]["temperature"])
    def test_gradient(self):
        p=init(np.random.default_rng(2),4)
        rng=np.random.default_rng(3); x=rng.normal(0,.2,(2,4,3)); y=rng.normal(0,.2,(2,9))
        g=grad(p,x,y)
        for key,idx in [("W",(1,3)),("b",(5,)),("V",(1,2)),("a",(1,))]:
            orig=p[key][idx]; eps=1e-5
            p[key][idx]=orig+eps; plus=np.mean((forward(p,x)-y)**2)
            p[key][idx]=orig-eps; minus=np.mean((forward(p,x)-y)**2)
            p[key][idx]=orig
            self.assertAlmostEqual(g[key][idx],(plus-minus)/(2*eps),places=5)
    def test_seven_input_gradient(self):
        rng=np.random.default_rng(8)
        p=init(rng,hidden=4,input_count=7,output_count=70)
        x=rng.normal(0,.2,(2,7,7));y=rng.normal(0,.2,(2,70));g=grad(p,x,y)
        key,idx="W",(7,4);orig=p[key][idx];eps=1e-5
        p[key][idx]=orig+eps;plus=np.mean((forward(p,x)-y)**2)
        p[key][idx]=orig-eps;minus=np.mean((forward(p,x)-y)**2)
        p[key][idx]=orig
        self.assertAlmostEqual(g[key][idx],(plus-minus)/(2*eps),places=5)
    def test_train_and_prediction(self):
        x,y,t,end=windows(series())
        mu=x.mean((0,1)); sd=x.std((0,1))
        p=train((x-mu)/sd,(y-mu)/sd,epochs=2)
        ans=predict(p,x[:1],mu,sd)
        self.assertEqual(ans.shape,(1,3,3))
        self.assertTrue(np.isfinite(ans).all())
        s=Station({"csv_path":"/nonexistent","timezone":"Asia/Kolkata"})
        s.local["history"]=series()
        with tempfile.TemporaryDirectory() as tmp,patch("app.ROOT",Path(tmp)):
            meta={"lookback":LOOKBACK,"features":list(FEATURES),"horizons":list(HORIZONS),"metrics":{}}
            np.savez(Path(tmp)/"model.npz",**p,mean=mu,scale=sd,metadata=json.dumps(meta))
            self.assertEqual(len(s.forecast()["predictions"]),3)
            s.local["history"]=series()[:-5]
            with self.assertRaisesRegex(ValueError,"stale"): s.forecast()
    def test_api_missing_model(self):
        s=Station({"csv_path":"/nonexistent","timezone":"Asia/Kolkata"})
        s.local_once()
        http=ThreadingHTTPServer(("127.0.0.1",0),handler(s))
        thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        base="http://127.0.0.1:"+str(http.server_port)
        try:
            with urlopen(base+"/") as r: self.assertIn(b"Weather Forecasting",r.read())
            with urlopen(base+"/api/snapshot") as r:
                data=json.load(r);self.assertTrue(data["sensor_stale"])
            with tempfile.TemporaryDirectory() as tmp,patch("app.ROOT",Path(tmp)):
                with self.assertRaises(HTTPError) as ex: urlopen(Request(base+"/api/predict",method="POST"))
                self.assertEqual(ex.exception.code,409)
        finally:
            http.shutdown();http.server_close();thread.join()

if __name__=="__main__": unittest.main()
