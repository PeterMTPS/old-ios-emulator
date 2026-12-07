#!/usr/bin/env python3
"""Presses a hardware button on a running device (scripts/06-run.sh), over QMP.

  python3 tools/press-button.py home              # a short press
  python3 tools/press-button.py power --hold 4    # hold 4 s ("slide to power off")
  python3 tools/press-button.py home --device n88ap-7E18

Buttons are machine properties (qom-set /machine button-home true, then false); the 3GS and the
other S5L8920/A4 boards have button-home, button-hold, button-volup and button-voldown.
"""

import argparse
import json
import socket
import time

PROPS = {"home": "button-home", "power": "button-hold", "hold": "button-hold",
         "volup": "button-volup", "voldown": "button-voldown"}


def qmp_session(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    f = s.makefile("rwb")
    f.readline()
    send(f, {"execute": "qmp_capabilities"})
    return s, f


def send(f, cmd):
    f.write(json.dumps(cmd).encode() + b"\n")
    f.flush()
    while True:
        reply = json.loads(f.readline())
        if "event" not in reply:
            if "error" in reply:
                raise SystemExit(f"QMP: {reply['error'].get('desc')}")
            return reply


def main():
    p = argparse.ArgumentParser()
    p.add_argument("button", choices=sorted(PROPS))
    p.add_argument("--hold", type=float, default=0.15, help="seconds to hold (default 0.15)")
    p.add_argument("--device", default="n88ap-7E18")
    p.add_argument("--socket", help="QMP socket (default /tmp/qemu-ios-<device>.qmp)")
    a = p.parse_args()
    s, f = qmp_session(a.socket or f"/tmp/qemu-ios-{a.device}.qmp")
    prop = PROPS[a.button]
    send(f, {"execute": "qom-set", "arguments": {"path": "/machine", "property": prop, "value": True}})
    time.sleep(a.hold)
    send(f, {"execute": "qom-set", "arguments": {"path": "/machine", "property": prop, "value": False}})
    s.close()


if __name__ == "__main__":
    main()
