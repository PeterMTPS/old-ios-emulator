# Old iOS on Windows (iPod touch 2G / iOS 3.1.3)

Scripts and notes for building and running the
[samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) emulator on Windows through WSL (Ubuntu).
The fork emulates a 2nd-generation iPod touch running iOS 3.1.3, the same era and UI as the iPhone 3G/3GS.

Upstream only ships a prebuilt macOS app. This repo builds it on Linux under Windows instead.

## Requirements

- Windows 10/11 with WSL 2 and Ubuntu (`wsl --install`)
- About 10 GB of free disk space

## Steps

1. Dependencies: `wsl -d Ubuntu -- bash scripts/01-deps.sh`
2. Build the emulator: *(work in progress)*
3. Firmware: *(work in progress)*
4. Run: *(work in progress)*

## Firmware

This repository **contains no Apple files** (IPSW, bootrom, NOR, NAND).
They live in `firmware/`, which `.gitignore` excludes.

## Credits

- [devos50/qemu-ios](https://github.com/devos50/qemu-ios): the original project
- [samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios): the iOS 3.1.3 fork
