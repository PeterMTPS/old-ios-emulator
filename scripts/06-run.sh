#!/usr/bin/env bash
# Boots a prepared device in a window (SDL, shown on Windows through WSLg).
#
#   bash scripts/06-run.sh n88ap-7E18
#
# The prepared base (~/devices/<id>) stays read-only: the NAND writes go to an overlay and the NOR
# to a writable copy, both in ~/devices/<id>.overlay. Delete that folder to erase the device.
#
# Input: the mouse is the touchscreen. In the window, H = Home, P = Power (hold for power off),
# = and - = volume (patches/qemu-ios/0001). From a terminal:
#   python3 tools/press-button.py home      (or: power, volup, voldown; --hold 4 for a long press)
# The serial console log is ~/devices/<id>.overlay/serial.log.
# Sound goes to Windows through WSLg's PulseAudio server (AUDIO=none to mute).
# Shut iOS down cleanly from a terminal with: python3 tools/agent.py halt --quit
set -euo pipefail

ID=${1:?usage: $0 <device id, e.g. n88ap-7E18>}
HERE=$(cd "$(dirname "$0")/.." && pwd)
QEMU=${LTM_QEMU_BIN:-$HOME/qemu-ios/build/qemu-system-arm}
BASE=${DEVICE_DIR:-$HOME/devices}/$ID
OV=$BASE.overlay
QMP=${QMP_SOCKET:-/tmp/qemu-ios-$ID.qmp}

[ -f "$BASE/device.lock.json" ] || { echo "no prepared device at $BASE: run scripts/05-prepare-device.sh $ID" >&2; exit 1; }
mkdir -p "$OV/nand-overlay"
# One QEMU per device: a second one would write the same overlay, and its start removes the first one's QMP socket.
# A Desktop shortcut (scripts/make-shortcuts.ps1) double-clicked twice would do that. QEMU inherits the lock and holds
# it until it exits.
exec 9>"$OV/run.lock"
if ! flock -n 9; then
  echo "$ID is already running: its window is open (perhaps behind others)" >&2
  exit 1
fi
[ -f "$OV/nor.bin" ] || { cp "$BASE/nor.bin" "$OV/nor.bin"; chmod u+w "$OV/nor.bin"; }

# The -M machine: the board's QEMU machine plus the lock's identity and options (as Light Touch's
# BootRecipe.iPad builds it for the kboot boards).
MACHINE=$(python3 - "$BASE" "$OV" "$HERE" <<'EOF'
import json, os, re, sys
base, ov, here = sys.argv[1:4]
lock = json.load(open(os.path.join(base, "device.lock.json")))
board = lock["board"]
# board -> machine, from qemu-ios's own device table
src = os.path.join(os.environ.get("QEMU_IOS_DIR", os.path.expanduser("~/qemu-ios")), "contrib/ios-app/qemu-ios-ui.c")
table = dict((b, m) for m, b in re.findall(r'\{\s*"([^"]+)",\s*"([^"]+)",', open(src).read()))
machine = table[board]
cellular = machine in ("n88", "iPhone-4", "iPhone-2G", "iPhone-5")
esc = lambda v: str(v).replace(",", ",,")
m = f"{machine},kboot={esc(os.path.join(base, 'kboot.bin'))},nor-rw={esc(os.path.join(ov, 'nor.bin'))}"
m += f",nand={esc(os.path.join(base, 'nand'))},nand-overlay={esc(os.path.join(ov, 'nand-overlay'))}"
die = (lock.get("identity") or {}).get("die_id")
if die:
    m += f",die-id={esc(die)}"
if cellular:
    m += ",baseband=on"
for k, v in sorted((lock.get("machine") or {}).items()):
    m += f",{k}={esc(v)}"
print(m)
EOF
)

# Sound: the 3GS's I2S port plays through QEMU's default audio backend (-audio, not -audiodev). WSLg runs a
# PulseAudio server for Linux apps, so use it when it is there. AUDIO=none mutes; AUDIO=sdl is the other choice.
if [ -z "${AUDIO:-}" ]; then
  if [ -n "${PULSE_SERVER:-}" ] || [ -S /mnt/wslg/PulseServer ]; then AUDIO=pa; else AUDIO=none; fi
fi
[ "$AUDIO" = pa ] && [ -z "${PULSE_SERVER:-}" ] && export PULSE_SERVER=unix:/mnt/wslg/PulseServer

# The web proxy the image's PAC names (10.0.2.100:3128; tools/web-proxy.py): slirp runs one copy per guest
# connection (guestfwd cmd:). Copied beside the overlay so each start reads it from the Linux disk, not /mnt/c.
tr -d '\r' < "$HERE/tools/web-proxy.py" > "$OV/web-proxy.py"
PROXY="guestfwd=tcp:10.0.2.100:3128-cmd:/usr/bin/python3 -I $OV/web-proxy.py --stdio"
case "$PROXY" in *,*) echo "the overlay path may not contain a comma: $OV" >&2; exit 1;; esac

run() {
  rm -f "$QMP"
  "$QEMU" -M "$MACHINE" \
    -display sdl -no-shutdown -audio driver="$1" \
    -serial "file:$OV/serial.log" \
    -netdev "user,id=wifi0,lan=off,$PROXY" -netdev "user,id=cell0,lan=off,$PROXY" \
    -qmp "unix:$QMP,server=on,wait=off" \
    "${@:2}"
}

echo "Booting $ID (close the window or Ctrl-C here to stop)"
echo "In the window: mouse = touch, H = Home, P = Power (hold to power off), = / - = volume"
echo "Sound: $AUDIO"
START=$SECONDS
STATUS=0
run "$AUDIO" "${@:2}" || STATUS=$?
# QEMU refuses to start when its audio backend fails, as WSLg's PulseAudio server can after WSL ran out of
# memory ("Wrong context state", after a 30 s timeout): start again without sound (wsl --shutdown brings the
# server back). Closing the window exits 0, so only a failed start is retried.
if [ "$STATUS" -ne 0 ] && [ "$AUDIO" != none ] && [ $((SECONDS - START)) -lt 90 ]; then
  echo "The audio server ($AUDIO) did not answer: starting without sound" >&2
  STATUS=0
  run none "${@:2}" || STATUS=$?
fi
exit "$STATUS"
