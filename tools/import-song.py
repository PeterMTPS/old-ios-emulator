#!/usr/bin/env python3
"""Adds an MP3 to the Music (iPod) app of a running device.

  python3 tools/import-song.py song.mp3 [--title T] [--artist A] [--album B] [--genre G] [--year Y]
                                        [--artwork cover.jpg | --no-artwork]

It does what Light Touch's Import Media does, over the guest agent (tools/agent.py) instead of AFC:
the song, its metadata plist and its cover are staged under /var/mobile/Media/LightTouch/<id>/, then
qemu-ios's itmedia (contrib/it-media; the prebuilt copy from Light Touch's guest.aar, ~/guest-unpacked/tools)
adds it through iOS's own MusicLibrary, as a purchase would be added. Supported on iOS 3.1 to 7.1.2.

Tags (title, artist, album, track, year, genre...) and the duration come from the file's ID3 tag and MPEG
frames. The embedded cover is used when it is a baseline JPEG of at most 1024 px and 2 MiB, which old iOS
decodes; otherwise pass a smaller one with --artwork.

Stock iOS has no mkdir for the staging folder: the device needs the command-line tools Cydia's bootstrap
brings (JAILBREAK=1 bash scripts/05-prepare-device.sh). Importing the same file again answers "already imported".
"""
import argparse
import hashlib
import os
import plistlib
import struct
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import Agent, AgentError, default_socket  # noqa: E402

MEDIA = "/var/mobile/Media/"

# ID3v1 genres 0-79, for "(17)"-style TCON values
GENRES = (
    "Blues,Classic Rock,Country,Dance,Disco,Funk,Grunge,Hip-Hop,Jazz,Metal,New Age,Oldies,Other,Pop,R&B,Rap,"
    "Reggae,Rock,Techno,Industrial,Alternative,Ska,Death Metal,Pranks,Soundtrack,Euro-Techno,Ambient,Trip-Hop,"
    "Vocal,Jazz+Funk,Fusion,Trance,Classical,Instrumental,Acid,House,Game,Sound Clip,Gospel,Noise,AlternRock,"
    "Bass,Soul,Punk,Space,Meditative,Instrumental Pop,Instrumental Rock,Ethnic,Gothic,Darkwave,"
    "Techno-Industrial,Electronic,Pop-Folk,Eurodance,Dream,Southern Rock,Comedy,Cult,Gangsta,Top 40,"
    "Christian Rap,Pop/Funk,Jungle,Native American,Cabaret,New Wave,Psychadelic,Rave,Showtunes,Trailer,Lo-Fi,"
    "Tribal,Acid Punk,Acid Jazz,Polka,Retro,Musical,Rock & Roll,Hard Rock"
).split(",")


# --- ID3v2 -------------------------------------------------------------------------------------------------

def synchsafe(b):
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def text(data):
    """An ID3 text field: its encoding byte, then the text (the first of several values)."""
    if not data:
        return ""
    enc, raw = data[0], data[1:]
    if enc == 0:
        s = raw.decode("latin-1")
    elif enc == 1:
        s = raw.decode("utf-16", "replace")
    elif enc == 2:
        s = raw.decode("utf-16-be", "replace")
    else:
        s = raw.decode("utf-8", "replace")
    return s.split("\0")[0].strip()


def split_terminated(raw, enc):
    """Splits a NUL-terminated string in `enc` off the front of raw."""
    if enc in (1, 2):
        for i in range(0, len(raw) - 1, 2):
            if raw[i:i + 2] == b"\0\0":
                return raw[:i], raw[i + 2:]
        return raw, b""
    i = raw.find(b"\0")
    return (raw, b"") if i < 0 else (raw[:i], raw[i + 1:])


def read_id3(blob):
    """(frames {id: [data...]}, bytes the tag takes at the start of the file)."""
    if blob[:3] != b"ID3" or len(blob) < 10:
        return {}, 0
    major, flags = blob[3], blob[5]
    size = synchsafe(blob[6:10])
    end = 10 + size + (10 if flags & 0x10 else 0)
    body = blob[10:10 + size]
    if major < 4 and flags & 0x80:          # whole-tag unsynchronisation (2.2, 2.3)
        body = body.replace(b"\xff\x00", b"\xff")
    pos = 0
    if flags & 0x40 and major >= 3:         # extended header
        ext = struct.unpack(">I", body[:4])[0]
        pos = synchsafe(body[:4]) if major == 4 else ext + 4
    frames = {}
    idlen, hlen = (3, 6) if major == 2 else (4, 10)
    while pos + hlen <= len(body):
        fid = body[pos:pos + idlen]
        if not fid.strip(b"\0") or not fid.isalnum():
            break
        if major == 2:
            fsize = int.from_bytes(body[pos + 3:pos + 6], "big")
            fflags = 0
        elif major == 3:
            fsize = struct.unpack(">I", body[pos + 4:pos + 8])[0]
            fflags = 0
        else:
            fsize = synchsafe(body[pos + 4:pos + 8])
            fflags = body[pos + 9]
        data = body[pos + hlen:pos + hlen + fsize]
        if major == 4 and fflags & 0x02:     # per-frame unsynchronisation (2.4)
            data = data.replace(b"\xff\x00", b"\xff")
        if major == 4 and fflags & 0x01:     # data length indicator
            data = data[4:]
        frames.setdefault(fid.decode(), []).append(data)
        pos += hlen + fsize
    return frames, end


def pair(value):
    a, _, b = value.partition("/")
    out = []
    for v in (a, b):
        try:
            n = int(v.strip())
            out.append(n if 1 <= n <= 65535 else None)
        except ValueError:
            out.append(None)
    return out


def genre(value):
    v = value.strip()
    if v.startswith("(") and ")" in v:
        number, rest = v[1:v.index(")")], v[v.index(")") + 1:].strip()
        if rest:
            return rest
        v = number
    if v.isdigit() and int(v) < len(GENRES):
        return GENRES[int(v)]
    return v


def cover(frames):
    """The front cover's bytes (APIC/PIC), else any picture's."""
    best = None
    for data in frames.get("APIC", []):
        enc = data[0]
        mime, rest = split_terminated(data[1:], 0)
        kind, rest = rest[0], rest[1:]
        _, image = split_terminated(rest, enc)
        if best is None or kind == 3:
            best = image
    for data in frames.get("PIC", []):
        enc, kind = data[0], data[4]
        _, image = split_terminated(data[5:], enc)
        if best is None or kind == 3:
            best = image
    return best


def jpeg_info(data):
    """(baseline, width, height) of a JPEG, or None if it isn't one."""
    if data[:2] != b"\xff\xd8":
        return None
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
            return marker in (0xC0, 0xC1), width, height
        pos += 2 + length
    return None


# --- MPEG audio --------------------------------------------------------------------------------------------

BITRATES = {  # (MPEG-1?, layer) -> kbit/s by index
    (True, 3): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    (True, 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
    (True, 1): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
    (False, 3): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    (False, 2): [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
    (False, 1): [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
}
RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def frame_header(b, pos):
    """(length, samples, sample rate, channels, MPEG-1?) of the frame at pos, or None."""
    if pos + 4 > len(b) or b[pos] != 0xFF or b[pos + 1] & 0xE0 != 0xE0:
        return None
    version = (b[pos + 1] >> 3) & 3          # 3 = MPEG-1, 2 = MPEG-2, 0 = MPEG-2.5
    layer = 4 - ((b[pos + 1] >> 1) & 3)
    bi, ri = b[pos + 2] >> 4, (b[pos + 2] >> 2) & 3
    if version == 1 or layer == 4 or bi in (0, 15) or ri == 3:
        return None
    mpeg1 = version == 3
    bitrate = BITRATES[(mpeg1, layer)][bi] * 1000
    rate = RATES[version][ri]
    padding = (b[pos + 2] >> 1) & 1
    channels = 1 if (b[pos + 3] >> 6) == 3 else 2
    if layer == 1:
        return (12 * bitrate // rate + padding) * 4, 384, rate, channels, mpeg1
    samples = 1152 if (layer == 2 or mpeg1) else 576
    return samples // 8 * bitrate // rate + padding, samples, rate, channels, mpeg1


def mp3_duration_ms(b, start):
    """Duration from the Xing/Info frame count, else by walking every frame."""
    pos = start
    while pos < min(len(b), start + 65536) and not frame_header(b, pos):
        pos += 1
    first = frame_header(b, pos)
    if not first:
        raise SystemExit("no MPEG audio frames found: is this an MP3?")
    length, samples, rate, channels, mpeg1 = first
    side = (32 if channels == 2 else 17) if mpeg1 else (17 if channels == 2 else 9)
    xing = pos + 4 + side
    if b[xing:xing + 4] in (b"Xing", b"Info") and struct.unpack(">I", b[xing + 4:xing + 8])[0] & 1:
        frames = struct.unpack(">I", b[xing + 8:xing + 12])[0]
        return frames * samples * 1000 // rate, rate, channels
    total = 0
    while True:
        h = frame_header(b, pos)
        if not h:
            break
        total += h[1]
        pos += h[0]
    return total * 1000 // rate, rate, channels


# --- import ------------------------------------------------------------------------------------------------

def metadata(path, args):
    blob = open(path, "rb").read()
    frames, tag_end = read_id3(blob)
    duration, rate, channels = mp3_duration_ms(blob, tag_end)
    if not 8000 <= rate <= 48000:
        raise SystemExit(f"unsupported sample rate {rate} Hz")

    def first(*ids):
        for fid in ids:
            for data in frames.get(fid, []):
                value = text(data)
                if value:
                    return value
        return None

    props = {"filename": "audio.mp3", "duration_ms": duration}
    for key, ids in (("title", ("TIT2", "TT2")), ("artist", ("TPE1", "TP1")), ("album", ("TALB", "TAL")),
                     ("album_artist", ("TPE2", "TP2")), ("composer", ("TCOM", "TCM"))):
        value = first(*ids)
        if value:
            props[key] = value[:4096]
    g = first("TCON", "TCO")
    if g:
        props["genre"] = genre(g)
    for keys, ids in ((("track_number", "track_count"), ("TRCK", "TRK")),
                      (("disc_number", "disc_count"), ("TPOS", "TPA"))):
        value = first(*ids)
        if value:
            for key, n in zip(keys, pair(value)):
                if n:
                    props[key] = n
    y = first("TDRC", "TYER", "TYE", "TORY", "TDOR")
    if y and y[:4].isdigit() and 1 <= int(y[:4]) <= 9999:
        props["year"] = int(y[:4])
    for key in ("title", "artist", "album", "genre"):
        if getattr(args, key):
            props[key] = getattr(args, key)
    if args.year:
        props["year"] = args.year
    props.setdefault("title", os.path.splitext(os.path.basename(path))[0])

    art = None
    if args.artwork:
        art = open(args.artwork, "rb").read()
        info = jpeg_info(art)
        if not info or not info[0] or len(art) > 2 << 20:
            raise SystemExit("--artwork must be a baseline JPEG of at most 2 MiB")
    elif not args.no_artwork:
        embedded = cover(frames)
        info = jpeg_info(embedded) if embedded else None
        if embedded and info and info[0] and max(info[1:]) <= 1024 and len(embedded) <= 2 << 20:
            art = embedded
        elif embedded:
            why = "not a JPEG" if not info else ("progressive" if not info[0] else f"{info[1]}x{info[2]}")
            print(f"Cover skipped ({why}); pass a baseline JPEG of at most 1024 px with --artwork", file=sys.stderr)
    if art:
        props["artwork"] = "artwork.jpg"
    return blob, props, art


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("song")
    p.add_argument("--title")
    p.add_argument("--artist")
    p.add_argument("--album")
    p.add_argument("--genre")
    p.add_argument("--year", type=int)
    p.add_argument("--artwork", help="a baseline JPEG to use as the cover")
    p.add_argument("--no-artwork", action="store_true")
    p.add_argument("--device", default="n88ap-7E18")
    p.add_argument("--socket")
    p.add_argument("--itmedia", default=os.path.join(os.environ.get("GUEST_DIR", os.path.expanduser("~/guest-unpacked")),
                                                     "tools/itmedia"))
    p.add_argument("--dry-run", action="store_true", help="print the metadata and stop")
    a = p.parse_args()
    if not a.song.lower().endswith(".mp3"):
        raise SystemExit("only MP3 files are handled here")

    audio, props, art = metadata(a.song, a)
    # The staging ID is the file's (and cover's) digest, so the same song is recognised if imported again.
    digest = hashlib.sha256(audio + (art or b"")).digest()
    sid = str(uuid.UUID(bytes=digest[:16]))
    shown = {k: v for k, v in props.items() if k not in ("filename", "artwork")}
    print(f"{props['title']}: {props['duration_ms'] // 60000}:{props['duration_ms'] // 1000 % 60:02d}, {shown}"
          + (", with cover" if art else ""))
    if a.dry_run:
        return
    helper = open(a.itmedia, "rb").read()

    agent = Agent(a.socket or default_socket(a.device), timeout=180)
    agent.wait_alive()
    folder = MEDIA + "LightTouch/" + sid
    status, out = agent.spawn(["/bin/mkdir", "-p", folder], check=False)
    if status == -2:
        raise SystemExit("this device has no /bin/mkdir: prepare it with JAILBREAK=1 (see this script's help)")
    if status:
        raise SystemExit(f"mkdir {folder}: {status} {out.decode(errors='replace')}")
    agent.chown(501, 501, MEDIA + "LightTouch")
    agent.chown(501, 501, folder)

    def put(remote, data, mode, owner=True):
        agent.put(remote, data, mode,
                  progress=lambda done, total: print(f"\r  {os.path.basename(remote)}: {done * 100 // total}%",
                                                     end="", file=sys.stderr))
        if len(data) > 192 * 1024:
            print(file=sys.stderr)
        if owner:
            agent.chown(501, 501, remote)

    put(folder + "/audio.mp3", audio, 0o644)
    if art:
        put(folder + "/artwork.jpg", art, 0o644)
    plist = f"/tmp/ltm-media-{sid}.plist"
    tool = f"/tmp/ltm-itmedia-{sid}"
    put(plist, plistlib.dumps(props, fmt=plistlib.FMT_XML), 0o644, owner=False)
    put(tool, helper, 0o755, owner=False)
    try:
        status, out = agent.spawn([tool, plist, sid], check=False)
    finally:
        for path in (plist, tool):
            agent.unlink(path, missing_ok=True)
    result = out.decode(errors="replace")
    if status != 0 or not result.endswith("imported\n"):
        raise SystemExit(f"itmedia failed ({status}):\n{result}")
    print("Already in the library" if result.endswith("already-imported\n") else "Added to Music")


if __name__ == "__main__":
    try:
        main()
    except AgentError as e:
        raise SystemExit(str(e))
