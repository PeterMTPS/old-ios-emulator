# Old iOS on Windows (iPhone 3GS / iPhone 4 era)

Scripts and notes for building and running the
[samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) emulator on Windows through WSL (Ubuntu).

Upstream's front end, [Light Touch](https://github.com/samhenrigold/LightTouchMac), is a Mac app.
This repo builds the same pieces on Linux under Windows instead.

**Status:** an iPhone 3GS on iOS 3.1.3 (`n88ap-7E18`) prepares from the stock IPSW and boots to the
lock screen and the Home screen in a window, with touch (the mouse), the hardware buttons, sound,
songs added to the iPod app, and (optionally) Cydia with its old repositories.
An iPhone 4 on iOS 4.2.1 (`n90ap-8C148`) prepares and boots to its Retina lock and Home screens, with
touch, the buttons and Wi-Fi.

## What the emulator can run

| Machine (`-M`) | Device | iOS builds marked working upstream |
|---|---|---|
| `n88` | iPhone 3GS | 3.0 to 6.1.6 |
| `iPhone-4` | iPhone 4 (GSM) | 4.0 to 7.1.2 |
| `iPod-Touch` | iPod touch 2G | 2.1.1 to 4.2.1 |

The iPhone 3GS and iPhone 4 boards boot through *kboot*: a device is prepared straight from Apple's
stock IPSW by FirmwareKit (`firmwarekit create`, in LightTouchMac's `Packages/FirmwareKit`).
No boot ROM dump is needed for them. Tried on Linux so far: `n88ap-7E18` (iPhone 3GS, iOS 3.1.3) and
`n90ap-8C148` (iPhone 4, iOS 4.2.1, the build qemu-ios tests the iPhone 4 on most).

## Requirements

- Windows 10/11 with WSL 2 and Ubuntu (`wsl --install`); WSLg shows the emulator's window
- About 15 GB of free disk space

## Steps

Run each from this folder (`wsl -d Ubuntu -- bash scripts/...`).

1. Dependencies (asks for your Linux password): `scripts/01-deps.sh`
2. Build the emulator: `scripts/02-build-qemu.sh`
   (tested with qemu-ios `5cf9781`; pin it with `QEMU_IOS_REV=<commit>`)
3. Download an IPSW, checked against the catalog's SHA-1:
   `scripts/03-download-ipsw.sh n88ap-7E18` (iPhone 3GS, iOS 3.1.3, 305 MB) or
   `scripts/03-download-ipsw.sh n90ap-8C148` (iPhone 4, iOS 4.2.1, 655 MB)
4. Install Swift 6 with [swiftly](https://www.swift.org/install/linux/), then build FirmwareKit:
   `scripts/04-build-firmwarekit.sh` (tested with Swift 6.4.3, LightTouchMac `b735960`; ~9 min)
5. Prepare the device: `scripts/05-prepare-device.sh n88ap-7E18` (~4 min; the first run also downloads
   Light Touch's release, 395 MB, for its prebuilt guest tools).
   With `JAILBREAK=1` in front, the device also gets Cydia, as the jailbreaks of the time left it
   (saurik's bootstrap, Substrate and Cydia HTTPatch from Legacy-iOS-Kit, about 8 MB, downloaded once).
   An existing device is moved to `~/devices/backups` first.
6. Run it: `scripts/06-run.sh n88ap-7E18` (or `n90ap-8C148`, and so on for steps 5 and 6)
7. Optional, Desktop shortcuts: with the repo cloned in WSL at `~/old-ios-emulator`, run
   `scripts/make-shortcuts.ps1` in Windows PowerShell
   (`powershell -ExecutionPolicy Bypass -File make-shortcuts.ps1` from the folder it is in). It adds
   "iPhone 3GS (iOS 3.1.3)" and "iPhone 4 (iOS 4.2.1)", which boot the device with step 6 in a minimized
   console. A device already running is not started again.

### Using the device

- The mouse is the touchscreen: drag "slide to unlock", click to tap.
- Hardware buttons, with the emulator window focused:

  | Key | Button |
  |---|---|
  | `H` or `Home` | Home |
  | `P` or `End` | Power (hold it for "slide to power off") |
  | `=` / `-` | Volume up / down |

  (`patches/qemu-ios/0001` for the iPhone 3GS and iPod touch 3G machines, `0002` for the iPhone 4 and the
  other A4 boards, whose own keys were Mac chords with Cmd: the Windows key on a PC.) From another terminal,
  `python3 tools/press-button.py home` does the same.
- The `tools/*.py` helpers talk to the iPhone 3GS (`n88ap-7E18`) unless given `--device`, e.g.
  `python3 tools/press-button.py home --device n90ap-8C148`.
  The lock screen turns the digitizer off after a few idle seconds: press Home before dragging.
- `python3 tools/screenshot.py shot.png` saves the screen; `python3 tools/swipe.py X1 Y1 X2 Y2` drags.
- Sound plays on Windows through WSLg's PulseAudio server (`AUDIO=none` mutes).
- `python3 tools/agent.py ...` talks to the guest agent that the device build installs (qemu-ios's
  `it_agent`, over QMP): `ping`, `spawn /path/to/program args`, `put`, `get`, `launch <bundle id>`,
  `halt --quit` (a clean shutdown; prefer it to closing the window).
- **Music**: `python3 tools/import-song.py song.mp3 --title ... --artist ... --album ...` adds an MP3 to the
  iPod app, through iOS's own MusicLibrary (qemu-ios's `itmedia`, as Light Touch's Import Media does).
  It needs the command-line tools Cydia's bootstrap brings (prepare with `JAILBREAK=1`).
- **Web**: the image's proxy settings send Safari and Cydia through `10.0.2.100:3128`; `scripts/06-run.sh` serves
  that address with `tools/web-proxy.py`, which fetches sites that now require https on the guest's behalf
  (iOS 3 only speaks TLS 1.0). Local addresses (the PC, your network) stay unreachable from the device.
- **Cydia** (with `JAILBREAK=1`): BigBoss, ModMyi and ZodTTD (SaurikIT's archives of the last two) still serve
  the free homebrew of the time. Games drawn with OpenGL ES need the ANGLE renderer, which is not built here.
- The device's changes live in `~/devices/<id>.overlay`; delete that folder to erase it.
  The serial console is `~/devices/<id>.overlay/serial.log`.

## Notes on the Linux port

- **`tools/LightTouchDevice`**: `firmwarekit create` boots the device a few times while preparing it,
  through the LightTouchDevice helper. Only the macOS helper implements those `oneshot` boots, so this
  Python stand-in runs them with the `qemu-system-arm` built in step 2, and answers the `machines`
  query from qemu-ios's own device table.
- **Guest tools**: the device build installs small helpers inside iOS (`it_pbd`, AppSync, the GL front end...).
  Building them needs the iPhone OS 3.1.3 SDK's libSystem stub and Apple's `ld`, which Linux does not have.
  Light Touch's release ships them prebuilt in `Resources/Guest/guest.aar`, an Apple Archive;
  `tools/aar-extract.py` unpacks it (LZFSE from [lzfse/lzfse](https://github.com/lzfse/lzfse)).
- **FirmwareKit patch** (`patches/LightTouchMac/0001-…`): on Linux, `MountedVolume.item` followed symlinks,
  so the dangling `/private/var/db/timezone/localtime` link looked missing ("copy: no db/timezone/localtime")
  and every mode in the `/private/var` seed was flattened. It now uses `lstat`, as macOS does.
- **FirmwareKit patch** (`patches/LightTouchMac/0002-…`): the jailbreak reads the bootstrap's set-user-ID files from
  `tar -tv`, whose GNU layout it did not parse, so `cydo` lost its setuid bit and Cydia could neither import its
  sources nor install anything. And the HFS+ writer gave a new volume's root folder the host user's IDs
  (uid 1000 on `/private/var`); on Linux it is now root:wheel, as on iOS.
- **FirmwareKit patch** (`patches/LightTouchMac/0003-…`): iOS 4 and later get a data-protection keybag from one
  boot of a restore ramdisk whose `restored_external` is FirmwareKit's `it_keybag`. On macOS the ramdisk is
  grown and the helper added through a mount (`diskutil`); Linux has no `diskutil`, WSL's kernel no HFS+, and
  the ramdisk is case-insensitive HFS+, which FirmwareKit's HFS+ writer does not write. On Linux the helper now
  takes the blocks of the Restore ramdisk's own (compressed) `restored_external` in place: those blocks become
  its data fork and the compression flag clears, so the catalog keeps every key.
- **qemu-ios patch** (`patches/qemu-ios/0003-…`): from iOS 4 on, an app that goes to the background leaves a JPEG
  snapshot of its screen, which SpringBoard shows when the app reopens. The picture goes through the M2 scaler from
  RGB to packed 4:2:2 ('yuvs') for the JPEG block. The scaler model had no such path ("scaler: unsupported or invalid
  transfer 00000006 -> 00000001"), so the picture kept its zeros, which decode as solid green: every reopened app
  zoomed in through a green screen. It now converts with the matrix the guest programs.
- **qemu-ios patch** (`patches/qemu-ios/0004-…`): without a GL renderer (ANGLE is not built here), iOS 4's
  CoreAnimation draws in software, in place, into the one buffer it swaps, and starts the next frame before the
  panel's next VBL. The display model latched each frame at that VBL, so most frames of an animation were caught
  half drawn, for example a Home screen page turn with the wallpaper whole and the icons in a band or missing. The
  swap header carries its word count, so with no host GL context the model now latches when the swap's last word
  arrives, while the frame is whole. With a GL context (macOS), it latches at the VBL as before. The model also
  re-read the live buffer every VBL once no swap had come for a quarter second (for Accessibility Zoom, whose scaler
  writes the screen without a swap), so a drag that paused and went on showed its next frame half drawn. With no GL
  context, that re-read now waits for a scaler transfer.
- **QEMU needs a crypto library** (`--enable-nettle`): the CDMA AES model uses QEMU's crypto API. Without one,
  AES-256 fails and iOS panics at root mount with "CDMA M2M error interrupt".
- **Volumes**: off macOS, `--hfs writer` (FirmwareKit's own HFS+ writer instead of `hdiutil`/`diskutil`).
- **Not built**: ANGLE (the host side of the guest GL bridge). iOS 3.1.3's Lock and Home screens draw
  without it; OpenGL ES apps and games likely will not.

## Firmware

This repository **contains no Apple files** (IPSW, bootrom, NOR, NAND, guest images). They stay in WSL
(`~/firmware`, `~/devices`), and `.gitignore` excludes the usual names.

## Credits

- [devos50/qemu-ios](https://github.com/devos50/qemu-ios): the original project
- [samhenrigold/qemu-ios](https://github.com/samhenrigold/qemu-ios) and
  [LightTouchMac](https://github.com/samhenrigold/LightTouchMac): the emulator and device tooling used here
