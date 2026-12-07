#!/usr/bin/env bash
# Downloads the stock Apple IPSW for one firmware-catalog entry and checks its SHA-1.
#
#   bash scripts/03-download-ipsw.sh n88ap-7E18      # iPhone 3GS, iOS 3.1.3 (305 MB)
#
# The URL, size and SHA-1 come from LightTouchMac's firmware-catalog.json.
# The file lands in ~/firmware (outside this repo).
set -euo pipefail

ID=${1:?usage: $0 <catalog id, e.g. n88ap-7E18>}
LTM=${LIGHTTOUCH_DIR:-$HOME/LightTouchMac}
CATALOG=$LTM/LightTouchMac/Resources/firmware-catalog.json
OUT=${FIRMWARE_DIR:-$HOME/firmware}

if [ ! -d "$LTM" ]; then
  git clone --depth 1 https://github.com/samhenrigold/LightTouchMac.git "$LTM"
fi

read -r URL SHA1 BYTES < <(python3 - "$CATALOG" "$ID" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
entries = d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))
e = next((e for e in entries if e["id"] == sys.argv[2]), None)
if e is None:
    sys.exit(f"no catalog entry {sys.argv[2]}")
s = e["source"]
if s.get("kind") != "ipsw":
    sys.exit(f"{sys.argv[2]} is not a plain IPSW source ({s.get('kind')})")
print(s["url"], s["sha1"], s["bytes"])
EOF
)

mkdir -p "$OUT"
FILE=$OUT/$(basename "$URL")
if [ -f "$FILE" ] && echo "$SHA1  $FILE" | sha1sum -c --quiet 2>/dev/null; then
  echo "Already have $FILE"
  exit 0
fi

echo "Downloading $URL ($((BYTES / 1024 / 1024)) MB)"
curl -fL --retry 3 -o "$FILE.part" "$URL"
echo "$SHA1  $FILE.part" | sha1sum -c --quiet
mv "$FILE.part" "$FILE"
echo "OK: $FILE"
