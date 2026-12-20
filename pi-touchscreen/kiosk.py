"""Close the dedicated WeatherCast browser without affecting other Chromium windows."""
import os
import signal
from pathlib import Path

def kiosk_pid(home=None, proc=Path("/proc")):
    home=Path.home() if home is None else Path(home)
    try:
        pid=int((home/".local/state/weathercast/kiosk.pid").read_text().strip())
        if pid<=1:raise ValueError("Invalid kiosk PID")
        process=Path(proc)/str(pid)
        args=(process/"cmdline").read_bytes().split(b"\x00")
        profile=os.fsencode("--user-data-dir="+str(home/".local/share/weathercast-kiosk-chromium"))
        if process.stat().st_uid!=os.getuid() or profile not in args or b"--kiosk" not in args:
            raise ValueError("The running browser is not the dedicated WeatherCast kiosk.")
        return pid
    except (OSError,ValueError) as exc:
        raise ValueError("WeatherCast kiosk is not running through its dedicated launcher. Update and reboot once.") from exc

def close_kiosk():
    pid=kiosk_pid()
    # Pi OS uses a recent Linux kernel. A pidfd prevents PID reuse from targeting another process.
    if hasattr(os,"pidfd_open") and hasattr(signal,"pidfd_send_signal"):
        fd=os.pidfd_open(pid)
        try:
            if kiosk_pid()!=pid:raise ValueError("Kiosk changed; try again.")
            signal.pidfd_send_signal(fd,signal.SIGTERM)
        finally:os.close(fd)
    else:
        if kiosk_pid()!=pid:raise ValueError("Kiosk changed; try again.")
        os.kill(pid,signal.SIGTERM)
