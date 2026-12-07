#!/usr/bin/env bash
# Installs the packages needed on Ubuntu (WSL) to build qemu-ios and FirmwareKit.
set -euo pipefail

sudo apt-get update
sudo apt-get install -y \
  build-essential git ninja-build meson pkg-config ccache \
  python3-venv python3-pip \
  libglib2.0-dev libpixman-1-dev libsdl2-dev libssl-dev libslirp-dev \
  flex bison nasm nettle-dev \
  libavcodec-dev libavformat-dev libavutil-dev libswscale-dev \
  curl unzip p7zip-full

# The Swift toolchain's own dependencies (what swiftly lists after installing it), plus sqlite and zlib
# for FirmwareKit.
sudo apt-get install -y \
  binutils-gold zip gnupg2 libcurl4-openssl-dev libpython3-dev libxml2-dev libncurses-dev \
  libz3-dev libsqlite3-dev zlib1g-dev libstdc++-14-dev
