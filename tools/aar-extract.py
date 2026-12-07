#!/usr/bin/env python3
"""Extracts an Apple Archive (.aar) on Linux.

Light Touch ships its guest binaries as Resources/Guest/guest.aar, which FirmwareKit can only unpack
through Apple's AppleArchive framework. This reads the same format:

  - the compressed byte stream: a "pbz?" header ("pbze" = LZFSE, "pbz-" = stored) with a block size,
    then chunks of (uncompressed size, compressed size, data), sizes as 64-bit big-endian; a chunk
    whose two sizes match is stored as is
  - the decoded stream: "AA01" records, each a little-endian header of typed fields (3-letter key and
    a type letter) followed by the payloads of its blob fields, in order

Usage: aar-extract.py ARCHIVE OUTDIR

LZFSE comes from liblzfse (https://github.com/lzfse/lzfse); set LIBLZFSE to its shared library
(default ~/.local/lib/liblzfse.so, then the system's liblzfse.so.1).
"""

import ctypes
import io
import os
import struct
import sys


def load_lzfse():
    candidates = [os.environ.get("LIBLZFSE"), os.path.expanduser("~/.local/lib/liblzfse.so"),
                  "liblzfse.so.1", "liblzfse.so"]
    for c in candidates:
        if not c:
            continue
        try:
            lib = ctypes.CDLL(c)
            lib.lzfse_decode_buffer.restype = ctypes.c_size_t
            lib.lzfse_decode_buffer.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                                ctypes.c_size_t, ctypes.c_void_p]
            return lib
        except OSError:
            pass
    sys.exit("liblzfse not found (set LIBLZFSE)")


def decompress(f):
    """Yields the decoded bytes of a pbz? stream, chunk by chunk."""
    magic = f.read(4)
    if magic[:3] != b"pbz":
        sys.exit(f"not a compressed Apple Archive stream (magic {magic!r})")
    algo = magic[3:4]
    f.read(8)  # block size
    lzfse = load_lzfse() if algo == b"e" else None
    while True:
        head = f.read(16)
        if not head:
            return
        if len(head) < 16:
            sys.exit("truncated chunk header")
        usize, csize = struct.unpack(">QQ", head)
        data = f.read(csize)
        if len(data) != csize:
            sys.exit("truncated chunk")
        if csize == usize or algo == b"-":
            yield data
        elif algo == b"e":
            out = ctypes.create_string_buffer(usize)
            n = lzfse.lzfse_decode_buffer(out, usize, data, csize, None)
            if n != usize:
                sys.exit(f"LZFSE chunk decoded to {n} bytes, expected {usize}")
            yield out.raw
        else:
            sys.exit(f"unsupported compression pbz{algo.decode()}")


class Stream:
    def __init__(self, chunks):
        self.chunks = chunks
        self.buf = bytearray()

    def read(self, n):
        while len(self.buf) < n:
            try:
                self.buf += next(self.chunks)
            except StopIteration:
                break
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


FIXED = {"*": 0, "1": 1, "2": 2, "4": 4, "8": 8, "S": 8, "T": 12,
         "F": 4, "G": 20, "H": 32, "I": 48, "J": 64}
BLOB = {"A": 2, "B": 4, "C": 8}


def parse_header(h):
    """Fields of one AA01 header: {key: value}, and the blobs as [(key, size)] in order."""
    fields, blobs = {}, []
    i = 6
    while i < len(h):
        key = h[i:i + 3].decode()
        typ = chr(h[i + 3])
        i += 4
        if typ in FIXED:
            n = FIXED[typ]
            raw = h[i:i + n]
            fields[key] = int.from_bytes(raw, "little") if typ in "1248" else raw
            i += n
        elif typ in BLOB:
            n = BLOB[typ]
            size = int.from_bytes(h[i:i + n], "little")
            blobs.append((key, size))
            i += n
        elif typ == "P":
            n = int.from_bytes(h[i:i + 2], "little")
            fields[key] = h[i + 2:i + 2 + n].decode("utf-8", "surrogateescape")
            i += 2 + n
        else:
            sys.exit(f"unknown field type {key}{typ}")
    return fields, blobs


def extract(archive, outdir):
    os.makedirs(outdir, exist_ok=True)
    root = os.path.realpath(outdir)
    counts = {"F": 0, "D": 0, "L": 0}
    dir_modes = []
    with open(archive, "rb") as f:
        s = Stream(decompress(f))
        while True:
            head = s.read(6)
            if not head:
                break
            if head[:4] != b"AA01":
                sys.exit(f"bad record magic {head[:4]!r}")
            size = struct.unpack("<H", head[4:6])[0]
            fields, blobs = parse_header(head + s.read(size - 6))
            payload = {key: s.read(n) for key, n in blobs}
            path = fields.get("PAT", "")
            dest = os.path.realpath(os.path.join(root, path))
            if dest != root and not dest.startswith(root + os.sep):
                sys.exit(f"refusing path outside the output folder: {path}")
            typ = chr(fields.get("TYP", ord("F")))
            mode = fields.get("MOD")
            if typ == "D":
                os.makedirs(dest, exist_ok=True)
            elif typ == "F":
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as out:
                    out.write(payload.get("DAT", b""))
            elif typ == "L":
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                if os.path.lexists(dest):
                    os.remove(dest)
                os.symlink(fields["LNK"], dest)
            else:
                print(f"skipping {path} (type {typ})", file=sys.stderr)
                continue
            counts[typ] = counts.get(typ, 0) + 1
            if mode is not None and typ == "F":
                os.chmod(dest, mode & 0o7777)
            elif mode is not None and typ == "D":
                dir_modes.append((dest, mode & 0o7777))
    # Folders last, deepest first, so a read-only folder does not block its own contents.
    for dest, mode in sorted(dir_modes, key=lambda d: d[0].count(os.sep), reverse=True):
        os.chmod(dest, mode | 0o200)
    print(f"extracted {counts['F']} files, {counts['D']} folders, {counts['L']} links into {outdir}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: aar-extract.py ARCHIVE OUTDIR")
    extract(sys.argv[1], sys.argv[2])
