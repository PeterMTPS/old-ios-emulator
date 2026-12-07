# Old iOS on Windows (iPhone 3GS / iPhone 4 era)

Scripts and notes for building and running the
[samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) emulator on Windows through WSL (Ubuntu).

Upstream's front end, [Light Touch](https://github.com/samhenrigold/LightTouchMac), is a Mac app.
This repo builds the same pieces on Linux under Windows instead.

## What the emulator can run

| Machine (`-M`) | Device | iOS builds marked working upstream |
|---|---|---|
| `n88` | iPhone 3GS | 3.0 to 6.1.6 |
| `iPhone-4` | iPhone 4 (GSM) | 4.0 to 7.1.2 |
| `iPod-Touch` | iPod touch 2G | 2.1.1 to 4.2.1 |

The iPhone 3GS and iPhone 4 boards boot through *kboot*: a device is prepared straight from Apple's
stock IPSW by FirmwareKit (`firmwarekit create`, in LightTouchMac's `Packages/FirmwareKit`).
No boot ROM dump is needed for them.

## Requirements

- Windows 10/11 with WSL 2 and Ubuntu (`wsl --install`)
- About 15 GB of free disk space

## Steps

1. Dependencies: `wsl -d Ubuntu -- bash scripts/01-deps.sh`
2. Build the emulator: `wsl -d Ubuntu -- bash scripts/02-build-qemu.sh`
   (tested with qemu-ios `5cf9781`; pin it with `QEMU_IOS_REV=<commit>`)
3. Download an IPSW (checked against the catalog's SHA-1):
   `wsl -d Ubuntu -- bash scripts/03-download-ipsw.sh n88ap-7E18` (iPhone 3GS, iOS 3.1.3, 305 MB)
4. Build FirmwareKit (Swift on Linux, needs a Swift 6 toolchain from swiftly):
   `wsl -d Ubuntu -- bash scripts/04-build-firmwarekit.sh` (tested with Swift 6.4.3, LightTouchMac `b735960`)
5. Prepare a device from the IPSW: *(work in progress)*
6. Run: *(work in progress)*

## Notes on the Linux port

- **`tools/LightTouchDevice`**: `firmwarekit create` boots the device a few times while preparing it,
  through the LightTouchDevice helper. Only the macOS helper implements those `oneshot` boots, so this
  Python stand-in runs them with the `qemu-system-arm` built in step 2 (and answers the `machines`
  query from qemu-ios's own device table). Install it with
  `mkdir -p ~/bin && tr -d '\r' < tools/LightTouchDevice > ~/bin/LightTouchDevice && chmod +x ~/bin/LightTouchDevice`
  and pass `--helper ~/bin/LightTouchDevice`.
- **Guest tools**: the device build installs small helpers inside iOS (`it_pbd`, AppSync, the GL front end...).
  Building them needs the iPhone OS 3.1.3 SDK's libSystem stub and Apple's `ld`, which are not available
  on Linux.
- **Volumes**: off macOS, pass `--hfs writer` (FirmwareKit's own HFS+ writer instead of `hdiutil`/`diskutil`).

## Firmware

This repository **contains no Apple files** (IPSW, bootrom, NOR, NAND).
They live in `firmware/`, which `.gitignore` excludes.

## Credits

- [devos50/qemu-ios](https://github.com/devos50/qemu-ios): the original project
- [samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) and
  [LightTouchMac](https://github.com/samhenrigold/LightTouchMac): the emulator and device tooling used here
