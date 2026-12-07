#!/usr/bin/env python3
"""Saves the running device's screen as a PNG, over QMP (screendump writes PPM; this converts it).

  python3 tools/screenshot.py shot.png [--device n88ap-7E18]
"""

import argparse
import json
import os
import socket
import struct
import tempfile
import zlib


def qmp(path, cmd):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(path)
        f = s.makefile("rwb")
        f.readline()
        for c in ({"execute": "qmp_capabilities"}, cmd):
            f.write(json.dumps(c).encode() + b"\n")
            f.flush()
            while True:
                r = json.loads(f.readline())
                if "event" not in r:
                    break
            if "error" in r:
                raise SystemExit(f"QMP: {r['error'].get('desc')}")


def ppm_to_png(ppm, png):
    data = open(ppm, "rb").read()
    parts = data.split(maxsplit=4)
    assert parts[0] == b"P6", "not a binary PPM"
    w, h = int(parts[1]), int(parts[2])
    pixels = parts[4]
    rows = b"".join(b"\x00" + pixels[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    with open(png, "wb") as out:
        out.write(b"\x89PNG\r\n\x1a\n")
        out.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
        out.write(chunk(b"IDAT", zlib.compress(rows, 6)))
        out.write(chunk(b"IEND", b""))
    return w, h


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--device", default="n88ap-7E18")
    p.add_argument("--socket")
    a = p.parse_args()
    ppm = os.path.join(tempfile.gettempdir(), "qemu-ios-shot.ppm")
    qmp(a.socket or f"/tmp/qemu-ios-{a.device}.qmp", {"execute": "screendump", "arguments": {"filename": ppm}})
    w, h = ppm_to_png(ppm, a.out)
    print(f"{a.out}: {w}x{h}")


if __name__ == "__main__":
    main()
