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
set -euo pipefail

ID=${1:?usage: $0 <device id, e.g. n88ap-7E18>}
HERE=$(cd "$(dirname "$0")/.." && pwd)
QEMU=${LTM_QEMU_BIN:-$HOME/qemu-ios/build/qemu-system-arm}
BASE=${DEVICE_DIR:-$HOME/devices}/$ID
OV=$BASE.overlay
QMP=${QMP_SOCKET:-/tmp/qemu-ios-$ID.qmp}

[ -f "$BASE/device.lock.json" ] || { echo "no prepared device at $BASE: run scripts/05-prepare-device.sh $ID" >&2; exit 1; }
mkdir -p "$OV/nand-overlay"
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

rm -f "$QMP"
echo "Booting $ID (close the window or Ctrl-C here to stop)"
echo "In the window: mouse = touch, H = Home, P = Power (hold to power off), = / - = volume"
exec "$QEMU" -M "$MACHINE" \
  -display sdl -no-shutdown -audio driver=none \
  -serial "file:$OV/serial.log" \
  -netdev user,id=wifi0,lan=off -netdev user,id=cell0,lan=off \
  -qmp "unix:$QMP,server=on,wait=off" \
  "${@:2}"
