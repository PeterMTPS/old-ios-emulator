#!/usr/bin/env bash
# Instala as dependências para compilar o qemu-ios no Ubuntu (WSL).
set -euo pipefail

sudo apt-get update
sudo apt-get install -y \
  build-essential git ninja-build meson pkg-config ccache \
  python3-venv python3-pip \
  libglib2.0-dev libpixman-1-dev libsdl2-dev libssl-dev libslirp-dev \
  flex bison nasm \
  libavcodec-dev libavformat-dev libavutil-dev libswscale-dev \
  curl unzip p7zip-full
