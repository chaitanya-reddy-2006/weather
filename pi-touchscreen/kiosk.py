"""Find and close WeatherCast kiosk (dedicated or exact legacy startup URL)."""
import os
import signal
from pathlib import Path

BROWSERS={"chromium","chromium-browser","chrome","google-chrome"}
def arguments(process):
    """Read only the browser main process owned by the service user."""
    try:
        status=(process/"status").read_text()
        uid=next(line for line in status.splitlines() if line.startswith("Uid:")).split()
        if int(uid[1])!=os.getuid() or int(uid[2])!=os.getuid():return []
        args=[os.fsdecode(a) for a in (process/"cmdline").read_bytes().split(b"\x00") if a]
        if not args or any(a.startswith("--type=") or a=="--type" for a in args):return []
        try:
            exe=Path(os.readlink(process/"exe")).name.removesuffix(" (deleted)")
        except OSError:
            exe=Path(args[0]).name
        if exe not in BROWSERS:return []
        return args
    except (OSError,ValueError,StopIteration,IndexError):return []

def matches(process,home,port):
    args=arguments(process)
    if not args:return 0
    profile=str(home/".local/share/weathercast-kiosk-chromium")
    if "--user-data-dir="+profile in args or any(x=="--user-data-dir" and i+1<len(args) and args[i+1]==profile for i,x in enumerate(args)):
        return 2
    # Older installer did not create a dedicated profile. Match only the kiosk
    # launched for this exact local WeatherCast URL, never every Chromium process.
    urls={f"http://127.0.0.1:{port}",f"http://127.0.0.1:{port}/",f"http://localhost:{port}",f"http://localhost:{port}/"}
    if "--kiosk" in args and urls.intersection(args):return 1
    return 0

def kiosk_pid(home=None,proc=Path("/proc"),port=5000):
    home=Path.home() if home is None else Path(home);proc=Path(proc)
    try:
        pid=int((home/".local/state/weathercast/kiosk.pid").read_text().strip())
        if pid>1 and matches(proc/str(pid),home,port)==2:return pid
    except (OSError,ValueError):pass
    candidates=[]
    for entry in proc.iterdir():
        if entry.name.isdigit() and int(entry.name)>1:
            score=matches(entry,home,port)
            if score:candidates.append((score,int(entry.name)))
    if candidates:
        best=max(score for score,_ in candidates);pids=[pid for score,pid in candidates if score==best]
        if len(pids)==1:return pids[0]
        raise ValueError("Multiple matching WeatherCast browser processes. Close extra kiosk sessions before retrying.")
    raise ValueError("No WeatherCast kiosk browser was found. Check that you are using the WeatherCast desktop shortcut or automatic startup.")

def close_kiosk(port=5000):
    pid=kiosk_pid(port=port);home=Path.home();process=Path("/proc")/str(pid)
    if hasattr(os,"pidfd_open") and hasattr(signal,"pidfd_send_signal"):
        fd=os.pidfd_open(pid)
        try:
            if not matches(process,home,port):raise ValueError("Kiosk changed; try again.")
            signal.pidfd_send_signal(fd,signal.SIGTERM)
        finally:os.close(fd)
    else:
        if not matches(process,home,port):raise ValueError("Kiosk changed; try again.")
        os.kill(pid,signal.SIGTERM)
