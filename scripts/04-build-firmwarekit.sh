#!/usr/bin/env bash
# Builds LightTouchMac's FirmwareKit command line (`firmwarekit`) on Linux.
# Needs a Swift 6 toolchain (swiftly: https://www.swift.org/install/linux/).
set -euo pipefail

LTM=${LIGHTTOUCH_DIR:-$HOME/LightTouchMac}
REV=${LIGHTTOUCH_REV:-}

if [ -f "$HOME/.local/share/swiftly/env.sh" ]; then
  . "$HOME/.local/share/swiftly/env.sh"
fi
command -v swift >/dev/null || { echo "swift not found: install it with swiftly first" >&2; exit 1; }

if [ ! -d "$LTM" ]; then
  git clone https://github.com/samhenrigold/LightTouchMac.git "$LTM"
fi
if [ -n "$REV" ]; then
  git -C "$LTM" fetch --depth 1 origin "$REV"
  git -C "$LTM" checkout --detach FETCH_HEAD
fi

cd "$LTM/Packages/FirmwareKit"
swift build -c release --product firmwarekit
BIN=$(swift build -c release --show-bin-path)/firmwarekit
"$BIN" --help | head -20
echo "Built: $BIN"
