#!/usr/bin/env bash
# Prepares an emulated device from a stock IPSW with firmwarekit, on Linux.
#
#   bash scripts/05-prepare-device.sh n88ap-7E18          # iPhone 3GS, iOS 3.1.3
#   JAILBREAK=1 bash scripts/05-prepare-device.sh n88ap-7E18   # the same, with Cydia
#
# JAILBREAK=1 adds Cydia as the jailbreaks of the time left it (firmwarekit create --jailbreak): saurik's
# bootstrap (Cydia, apt, bash and the base command-line tools), Substrate, and Cydia HTTPatch so 3.x's Cydia
# reaches its repositories over http. FirmwareKit downloads those three files once (about 8 MB, from
# github.com/LukeZGD/Legacy-iOS-Kit at a pinned commit, each checked by SHA-1) into ~/firmware-cache/Jailbreak.
#
# A device that is already there is moved, with its overlay (what the device saved), to ~/devices/backups.
#
# What it needs and sets up:
#   - firmwarekit (scripts/04-build-firmwarekit.sh) and qemu-system-arm (scripts/02-build-qemu.sh)
#   - the IPSW in ~/firmware (scripts/03-download-ipsw.sh)
#   - tools/LightTouchDevice, installed as ~/bin/LightTouchDevice (firmwarekit's one-shot boots)
#   - the guest tools: Light Touch's release ships them prebuilt inside Resources/Guest/guest.aar
#     (Apple Archive); this downloads that release once, checks it against its SHA256SUMS, and unpacks
#     only guest.aar with tools/aar-extract.py (LZFSE from github.com/lzfse/lzfse, built locally)
# The device lands in ~/devices/<id>.
set -euo pipefail

ID=${1:?usage: $0 <catalog id, e.g. n88ap-7E18>}
HERE=$(cd "$(dirname "$0")/.." && pwd)
LTM=${LIGHTTOUCH_DIR:-$HOME/LightTouchMac}
CATALOG=$LTM/LightTouchMac/Resources/firmware-catalog.json
FK=$LTM/Packages/FirmwareKit/.build/out/Products/Release-linux-x86_64/firmwarekit
RELEASE=${LIGHTTOUCH_RELEASE:-v1.0-2026.11.30}
GUEST=${GUEST_DIR:-$HOME/guest-unpacked}
OUT=${DEVICE_DIR:-$HOME/devices}/$ID
LANG_TAG=${DEVICE_LANGUAGE:-en-US}
# The decrypted IPSW is kept here between preparations; Cydia's bootstrap goes beside it (Jailbreak/).
CACHE=${FIRMWARE_CACHE:-$HOME/firmware-cache}/Decrypted
EXTRA=()
[ "${JAILBREAK:-0}" = 1 ] && EXTRA+=(--jailbreak)

[ -x "$FK" ] || { echo "firmwarekit not built: run scripts/04-build-firmwarekit.sh" >&2; exit 1; }

# The IPSW, by the catalog's URL.
IPSW=$(python3 - "$CATALOG" "$ID" <<'EOF'
import json, os, sys
d = json.load(open(sys.argv[1]))
entries = d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))
e = next(e for e in entries if e["id"] == sys.argv[2])
print(os.path.expanduser("~/firmware/") + os.path.basename(e["source"]["url"]))
EOF
)
[ -f "$IPSW" ] || { echo "missing $IPSW: run scripts/03-download-ipsw.sh $ID" >&2; exit 1; }

# The helper stand-in.
mkdir -p "$HOME/bin"
tr -d '\r' < "$HERE/tools/LightTouchDevice" > "$HOME/bin/LightTouchDevice"
chmod +x "$HOME/bin/LightTouchDevice"

# The guest tools.
if [ ! -f "$GUEST/guest-tools/it_pbd" ]; then
  if [ ! -f "$HOME/.local/lib/liblzfse.so" ]; then
    [ -d "$HOME/lzfse" ] || git clone --depth 1 https://github.com/lzfse/lzfse.git "$HOME/lzfse"
    mkdir -p "$HOME/.local/lib"
    (cd "$HOME/lzfse" && gcc -shared -fPIC -O2 -o "$HOME/.local/lib/liblzfse.so" \
      src/lzfse_decode.c src/lzfse_decode_base.c src/lzfse_encode.c src/lzfse_encode_base.c \
      src/lzfse_fse.c src/lzvn_decode_base.c src/lzvn_encode_base.c)
  fi
  DL=$HOME/downloads/ltm-$RELEASE
  mkdir -p "$DL"
  BASE=https://github.com/samhenrigold/LightTouchMac/releases/download/$RELEASE
  if ! (cd "$DL" && [ -f SHA256SUMS ] && sha256sum -c --quiet SHA256SUMS 2>/dev/null); then
    curl -fsSL -o "$DL/SHA256SUMS" "$BASE/SHA256SUMS"
    curl -fL --retry 3 -o "$DL/LightTouchMac-universal.zip" "$BASE/LightTouchMac-universal.zip"
    (cd "$DL" && sha256sum -c SHA256SUMS)
  fi
  unzip -o -q -j "$DL/LightTouchMac-universal.zip" 'Light Touch.app/Contents/Resources/Guest/guest.aar' -d "$DL"
  rm -rf "$GUEST"
  python3 "$HERE/tools/aar-extract.py" "$DL/guest.aar" "$GUEST"
fi

# Never reuse an old overlay over a new base: keep both aside.
if [ -e "$OUT" ] || [ -e "$OUT.overlay" ]; then
  KEEP=$(dirname "$OUT")/backups/$ID-$(date +%Y%m%d-%H%M%S)
  mkdir -p "$KEEP"
  for d in "$OUT" "$OUT.overlay"; do
    if [ -e "$d" ]; then mv "$d" "$KEEP/"; fi
  done
  echo "Previous device moved to $KEEP"
fi
mkdir -p "$(dirname "$OUT")" "$CACHE"
"$FK" create --catalog "$CATALOG" --id "$ID" --ipsw "$IPSW" --out "$OUT" \
  --hfs writer --language "$LANG_TAG" --cache "$CACHE" "${EXTRA[@]}" \
  --helper "$HOME/bin/LightTouchDevice" --guest-tools "$GUEST/guest-tools" \
  2> >(grep -v '"event":"progress"' >&2)
echo "Device ready: $OUT"
