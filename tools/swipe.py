#!/usr/bin/env python3
"""Drags (or taps) on a running device's touchscreen over QMP, in screen pixels.

  python3 tools/swipe.py 50 430 300 430          # slide to unlock on a 320x480 screen
  python3 tools/swipe.py 160 240                 # a tap
  options: --device n88ap-7E18, --width 320 --height 480, --steps 12, --seconds 0.5

The touchscreen is an absolute pointer (QEMU input-send-event: abs x/y in 0..32767 and the left button).
"""

import argparse
import json
import socket
import time


def main():
    p = argparse.ArgumentParser()
    p.add_argument("coords", type=float, nargs="+", help="x y [x2 y2]")
    p.add_argument("--device", default="n88ap-7E18")
    p.add_argument("--socket")
    p.add_argument("--width", type=float, default=320)
    p.add_argument("--height", type=float, default=480)
    p.add_argument("--steps", type=int, default=12)
    p.add_argument("--seconds", type=float, default=0.5)
    a = p.parse_args()
    if len(a.coords) not in (2, 4):
        raise SystemExit("give x y (tap) or x1 y1 x2 y2 (drag)")
    x1, y1 = a.coords[:2]
    x2, y2 = a.coords[2:] if len(a.coords) == 4 else (x1, y1)

    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(a.socket or f"/tmp/qemu-ios-{a.device}.qmp")
    f = s.makefile("rwb")
    f.readline()

    def send(cmd):
        f.write(json.dumps(cmd).encode() + b"\n")
        f.flush()
        while True:
            r = json.loads(f.readline())
            if "event" not in r:
                if "error" in r:
                    raise SystemExit(f"QMP: {r['error'].get('desc')}")
                return r

    def move(x, y):
        return [{"type": "abs", "data": {"axis": "x", "value": int(x / a.width * 32767)}},
                {"type": "abs", "data": {"axis": "y", "value": int(y / a.height * 32767)}}]

    def events(evs):
        send({"execute": "input-send-event", "arguments": {"events": evs}})

    send({"execute": "qmp_capabilities"})
    events(move(x1, y1))
    events([{"type": "btn", "data": {"down": True, "button": "left"}}])
    steps = max(1, a.steps if len(a.coords) == 4 else 1)
    for i in range(1, steps + 1):
        time.sleep(a.seconds / steps)
        events(move(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps))
    events([{"type": "btn", "data": {"down": False, "button": "left"}}])
    s.close()


if __name__ == "__main__":
    main()
