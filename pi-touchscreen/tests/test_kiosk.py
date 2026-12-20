import os,tempfile,unittest
from pathlib import Path
from kiosk import kiosk_pid

class KioskTests(unittest.TestCase):
    def test_find_dedicated_legacy_and_exclude_unrelated(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp);proc=home/"proc";proc.mkdir()
            state=home/".local/state/weathercast";state.mkdir(parents=True);(state/"kiosk.pid").write_text("999999")
            uid=os.getuid()
            def fake(pid,args,owner=uid):
                p=proc/str(pid);p.mkdir(exist_ok=True)
                (p/"cmdline").write_bytes(b"\x00".join(a.encode() for a in args)+b"\x00")
                (p/"status").write_text(f"Uid:\t{owner}\t{owner}\t{owner}\t{owner}\n")
                return p
            fake(101,["/usr/lib/chromium/chromium","--kiosk","https://example.com"])
            fake(102,["/usr/lib/chromium/chromium","http://127.0.0.1:5000"])
            fake(103,["/usr/lib/chromium/chromium","--kiosk","http://127.0.0.1:5001"])
            fake(104,["/usr/lib/chromium/chromium","--kiosk","http://127.0.0.1:5000","--type=renderer"])
            fake(105,["/usr/lib/chromium/chromium","--kiosk","http://127.0.0.1:5000"],owner=uid+1)
            with self.assertRaisesRegex(ValueError,"No WeatherCast"):kiosk_pid(home,proc)
            legacy=fake(106,["/usr/lib/chromium/chromium","--kiosk","http://127.0.0.1:5000"])
            self.assertEqual(kiosk_pid(home,proc),106)
            profile=str(home/".local/share/weathercast-kiosk-chromium")
            dedicated=fake(107,["/usr/lib/chromium/chromium","--user-data-dir="+profile])
            self.assertEqual(kiosk_pid(home,proc),107)
            fake(108,["/usr/lib/chromium/chromium","--user-data-dir="+profile])
            with self.assertRaisesRegex(ValueError,"Multiple"):kiosk_pid(home,proc)
            (state/"kiosk.pid").write_text("107")
            self.assertEqual(kiosk_pid(home,proc),107)

if __name__=="__main__":unittest.main()
