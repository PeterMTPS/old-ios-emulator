#!/usr/bin/env bash
# Clones samhenrigold/qemu-ios into ~/qemu-ios and builds qemu-system-arm for Linux.
#
# Differences from upstream's macOS recipe (scripts/configure-patched-ffmpeg):
# - PIE stays on: Ubuntu's toolchain links PIE by default, and --disable-pie fails at link time
#   ("relocation R_X86_64_32 ... can not be used when making a PIE object").
# - libcrypto is linked explicitly (hw/arm/ipod_touch_pke.c uses OpenSSL's BN_* API).
# - SDL is on, so the emulator can open a window through WSLg.
# - nettle is required: the CDMA AES model goes through QEMU's crypto API, and without a crypto library
#   AES-256 fails ("no crypto library enabled in build") and iOS panics with "CDMA M2M error interrupt".
# - Stock FFmpeg from apt: only H.264 video playback in the guest needs upstream's patch.
# - No ANGLE: the guest GL bridge builds as a stub, so GL apps will not draw.
set -euo pipefail

SRC=${QEMU_IOS_DIR:-$HOME/qemu-ios}
REV=${QEMU_IOS_REV:-}

if [ ! -d "$SRC" ]; then
  git clone https://github.com/samhenrigold/qemu-ios.git "$SRC"
fi
if [ -n "$REV" ]; then
  git -C "$SRC" fetch --depth 1 origin "$REV"
  git -C "$SRC" checkout --detach FETCH_HEAD
fi

# This repo's changes to qemu-ios (patches/qemu-ios), applied once:
# 0001 maps keys to the iPhone 3GS's buttons in the window (H Home, P Power, = and - volume).
HERE=$(cd "$(dirname "$0")/.." && pwd)
for p in "$HERE"/patches/qemu-ios/*.patch; do
  [ -e "$p" ] || continue
  if git -C "$SRC" apply --check "$p" 2>/dev/null; then
    git -C "$SRC" apply "$p"
    echo "applied $(basename "$p")"
  elif git -C "$SRC" apply --check --reverse "$p" 2>/dev/null; then
    echo "already applied $(basename "$p")"
  else
    echo "cannot apply $(basename "$p") to this qemu-ios checkout" >&2
    exit 1
  fi
done

mkdir -p "$SRC/build"
cd "$SRC/build"
../configure \
  --target-list=arm-softmmu \
  --enable-sdl --enable-slirp \
  --disable-capstone --disable-fuse --disable-werror \
  --enable-nettle \
  --extra-ldflags=-lcrypto
ninja -j"$(nproc)" qemu-system-arm

./qemu-system-arm -machine help | grep -E "iPhone|iPod|n88|n18|ipad"
echo "Built: $SRC/build/qemu-system-arm"
