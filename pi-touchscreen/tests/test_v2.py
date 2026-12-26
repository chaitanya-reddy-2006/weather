import csv,json,tempfile,unittest,time
from datetime import date,datetime,timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo
import numpy as np
from data import rows
from daily_model import daily_records,windows,recent_input,DAYS,FEATURES,MODEL_KIND,MODEL_FILE,weather_status,physical_predictions
from train_daily import fit
from logger import Parser,append_row,SCHEMA
from app import Station,weather_for
from lstm import predict

class V2Tests(unittest.TestCase):
    def test_sheet_timestamp_and_tsv(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"readings.csv";p.write_text("\t".join(SCHEMA)+"\n3/29/2026 20:07\t30.8\t86.5\t1007.2\t7.6\t0\t92.48\t1.23\tHumid\n")
            r=list(rows(p))[0];self.assertEqual(r["rainfall"],0);self.assertEqual(r["humidity"],86.5);self.assertEqual(r["weather_status"],"Humid")
            self.assertEqual(datetime.fromtimestamp(r["t"],ZoneInfo("Asia/Kolkata")).day,29)
    def test_serial_parsers_and_append(self):
        parser=Parser();self.assertFalse(parser.feed(",".join(SCHEMA)))
        r=parser.feed("########,30.8,86.5,1007.2,7.6,0,92.48,1.23,Humid")[0]
        self.assertEqual(r["temperature"],30.8);self.assertEqual(r["weather_status"],"Humid")
        parser=Parser()
        for line in ("Temperature: 30.8 C","Humidity: 86.5 %","Pressure: 1007.2 hPa","Wind Speed: 7.6 km/h","Rain Raw: 850","UV Index: 1.23"):
            self.assertFalse(parser.feed(line))
        block=parser.feed("-----")[0];self.assertEqual(block["rain_raw"],850);self.assertNotIn("rainfall",block)
        self.assertEqual(parser.feed('{"temperature":30,"humidity":70,"pressure":1000}')[0]["temperature"],30)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"local.csv";append_row(p,r);append_row(p,block)
            with p.open() as f:lines=list(csv.DictReader(f))
            self.assertEqual(tuple(lines[0]),SCHEMA);self.assertEqual(lines[0]["air_quality"],"92.48");self.assertEqual(lines[1]["rainfall_mm"],"")
            self.assertEqual(len(lines),2)
    def test_daily_completeness_and_model(self):
        tz="Asia/Kolkata";zone=ZoneInfo(tz);today=datetime.now(zone).date()
        raw=[]
        for j in range(100):
            d=today-timedelta(days=100-j)
            for h in range(24):
                t=datetime(d.year,d.month,d.day,h,tzinfo=zone).timestamp()
                raw.append({"t":t,"temperature":29+np.sin(j/5),"humidity":78+np.cos(j/9),"pressure":1009+np.sin(j/11),"wind_speed":4+np.sin(j/3),"rainfall":max(0,np.sin(j/8)),"air_quality":85+np.cos(j/8),"uv_index":max(0,5*np.sin(h*np.pi/24))})
        hist=daily_records(raw,tz)
        self.assertEqual(len(hist),100)
        self.assertEqual(len(daily_records(raw[:17],tz)),0)
        x,y,t,end=windows(hist);self.assertEqual(y.shape[1:],(10,7));self.assertTrue(np.all(end-t==10))
        p,mu,sd,meta=fit(hist,2);input,base=recent_input(hist,tz)
        out=predict(p,input,mu,sd);self.assertEqual(out.shape,(1,10,7));self.assertTrue(np.isfinite(out).all());self.assertEqual(len(meta["metrics"]),10)
        self.assertEqual(base,today.toordinal()-1)
        self.assertEqual(meta["kind"],MODEL_KIND);self.assertEqual(meta["features"],list(FEATURES))
        self.assertEqual(set(meta["metrics"]["10"]),set(FEATURES))
        self.assertEqual(hist[0]["uv_index"],5)
        self.assertEqual(len(daily_records([{**r,"air_quality":None} for r in raw],tz)),0)
        self.assertEqual(len(daily_records([{**r,"rainfall":None} for r in raw],tz)),0)
        self.assertEqual(weather_status({"temperature":30,"humidity":85,"rainfall":0}),"Humid")
        self.assertEqual(weather_status({"temperature":30,"humidity":85,"rainfall":.2}),"Rain indicated")
        clamped=physical_predictions(np.array([[[30,120,1012,-3,-2,-1,-1]]]))
        self.assertEqual(clamped.tolist(),[[[30,100,1012,0,0,0,0]]])
        # The actual offline forecast route loads the new weights from disk.
        with tempfile.TemporaryDirectory() as d,patch("app.ROOT",Path(d)):
            csv_path=Path(d)/"local.csv"
            with csv_path.open("w",newline="") as f:
                writer=csv.writer(f);writer.writerow(SCHEMA)
                for r in raw:
                    writer.writerow([datetime.fromtimestamp(r["t"],zone).isoformat(),*[r[k] for k in FEATURES],"Humid"])
            meta["timezone"]=tz
            np.savez(Path(d)/MODEL_FILE,**p,mean=mu,scale=sd,metadata=json.dumps(meta))
            station=Station({"csv_path":str(csv_path),"timezone":tz})
            result=station.forecast_daily()
            self.assertEqual(len(result["predictions"]),10)
            self.assertEqual(set(result["predictions"][0]["values"]),set(FEATURES)|{"weather_status"})
            self.assertTrue(station.dashboard()["model_ready"])
            (Path(d)/MODEL_FILE).rename(Path(d)/"model_daily.npz")
            self.assertFalse(station.dashboard()["model_ready"])
            with self.assertRaisesRegex(ValueError,"seven-parameter"):station.forecast_daily()
        with self.assertRaises(ValueError):recent_input(hist[:-2],tz)
    def test_api_daily_and_location(self):
        days=[(date.today()+timedelta(days=i)).isoformat() for i in range(10)]
        raw={"timezone":"Asia/Kolkata","current":{"time":days[0]+"T12:00","temperature_2m":29,"relative_humidity_2m":80,"surface_pressure":1000},
             "hourly":{"time":[d+"T00:00" for d in days],"relative_humidity_2m":[80]*10,"surface_pressure":[1000]*10,"wind_speed_10m":[5]*10},
             "daily":{"time":days,"temperature_2m_mean":[30]*10,"temperature_2m_min":[26]*10,"temperature_2m_max":[34]*10,"precipitation_sum":[0]*10,"weather_code":[1]*10,"wind_speed_10m_max":[6]*10,"uv_index_max":[4]*10}}
        with patch("app.fetch",return_value=raw) as call:
            result=weather_for({"latitude":17,"longitude":81,"timezone":"Asia/Kolkata"})
            self.assertEqual(len(result["daily"]),10);self.assertEqual(result["daily"][0]["humidity"],80)
            self.assertEqual(call.call_args.args[1]["forecast_days"],10)
            self.assertEqual(result["daily"][0]["wind_speed"],5);self.assertEqual(result["daily"][0]["uv_index"],4)
            self.assertNotIn("air_quality",result["daily"][0])
        with tempfile.TemporaryDirectory() as d,patch("app.ROOT",Path(d)),patch("app.fetch",return_value={"results":[{"id":1,"name":"Example","latitude":17,"longitude":81,"timezone":"Asia/Kolkata"}]}):
            s=Station({"csv_path":"/tmp/none","timezone":"Asia/Kolkata"})
            self.assertEqual(s.search("Example")[0]["id"],1);s.select(1);self.assertEqual(json.loads((Path(d)/"location.json").read_text())["name"],"Example")
if __name__=="__main__":unittest.main()
