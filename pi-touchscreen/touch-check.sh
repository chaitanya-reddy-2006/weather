#!/usr/bin/env bash
# Read-only diagnostic: run on Pi 4/5 via terminal or SSH. No driver changes.
set -u
echo "=== Raspberry Pi model / OS ==="
if [[ -r /proc/device-tree/model ]]; then tr -d '\000' < /proc/device-tree/model; echo; fi
uname -r
grep -E '^(PRETTY_NAME=)' /etc/os-release || true
echo "=== Session ==="
printf 'Session=%s  WAYLAND_DISPLAY=%s  DISPLAY=%s\n' "${XDG_SESSION_TYPE:-unset (SSH may not have desktop environment)}" "${WAYLAND_DISPLAY:-unset}" "${DISPLAY:-unset}"
echo "=== USB devices: look for your touchscreen controller ==="
lsusb || true
echo "=== Kernel touch-capable event devices ==="
for dev in /dev/input/event*; do
    [[ -e $dev ]] || continue
    if udevadm info --query=property --name="$dev" 2>/dev/null | grep -q '^ID_INPUT_TOUCHSCREEN=1$'; then
        printf '%s: ' "$dev"
        cat "/sys/class/input/${dev##*/}/device/name" 2>/dev/null || true
    fi
done
echo "=== libinput devices (sudo may ask for your password) ==="
if command -v libinput >/dev/null; then sudo libinput list-devices; else echo "Install libinput-tools first."; fi
echo "=== Kiosk backend ==="
if [[ -r $HOME/.local/state/weathercast/kiosk-launch.log ]]; then head -n 1 "$HOME/.local/state/weathercast/kiosk-launch.log"; fi
echo "Next: run sudo libinput debug-events --device /dev/input/eventN (replace N with the touch event device above), tap the screen, then Ctrl+C."
echo "If touch is not detected here, check USB data cable/port/power before changing Chromium. If touch events work on desktop but not kiosk, try kiosk_backend x11 or wayland in config.json."
