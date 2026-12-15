# 🔥 BitFire

**Official Samsung firmware, straight from Samsung, for Windows and macOS.**

Enter your Samsung model number and BitFire identifies your phone, lists every newer official firmware, downloads it
directly from Samsung and flashes it over USB.

**[⬇ Download BitFire](https://github.com/ArthWarrior3201/BitFire/releases/latest)**: Windows `.exe` and macOS `BitFire.app`.
There's nothing to install and no Python needed. Older versions are on the [releases page](https://github.com/ArthWarrior3201/BitFire/releases).

| Step | What happens |
|---|---|
| **1 · Device** | Type your model (e.g. `sm s928b` → `SM-S928B`), or click **Detect phone** to read the model, CSC region, IMEI and installed firmware over USB. Any CSC works, and 175 are built in and searchable by country or carrier. |
| **2 · Updates** | BitFire asks Samsung for the firmware list and shows **only builds newer than yours**, never a downgrade and never a lower bootloader revision. **Download** fetches the encrypted `.enc4` straight from Samsung (resumable, MD5-checked), turns it into a ready-to-flash `.zip`, and deletes the `.enc4`. |
| **3 · Flash** | Drop the `.zip` on the Flash screen. Nothing to unzip or decrypt. BitFire asks **"Do you want a factory reset?"** and picks the right files from the zip automatically. Confirm Auto Blocker is off, press **Flash**, put the phone in Download mode, and BitFire flashes it and reboots it. |

## Factory reset or not: which files are flashed

BitFire picks the files from the official `.zip` for you:

| You choose | BitFire flashes | Result |
|---|---|---|
| **No reset** | `BL` + `AP` + `CP` + **`HOME_CSC_OXM…tar.md5`** | Android/One UI updated, apps, photos and accounts kept |
| **Factory reset** | `BL` + `AP` + `CP` + **`CSC_OXM…tar.md5`** | Clean phone, everything erased |

* It never mixes the two: a no-reset flash never touches the normal `CSC`, and a reset never uses `HOME_CSC`.
* `USERDATA` files, if a package has one, are never flashed.
* Every file is MD5-verified before the first byte is sent.
* Every file must belong to the same firmware, built for your model. A mismatched set, or firmware for another model, is refused.
* A factory reset asks you to type `ERASE` to confirm.

## The flashing engine

BitFire doesn't use Heimdall. It has its own engine that talks Samsung's **Odin protocol** directly over USB, built for current bootloaders:

* **Modern bootloaders:** protocol v2+ phones get 1 MiB packets in 30 MiB sequences, the same transfer mode Odin 3.14+ uses.
* **`.lz4` images:** files like `super.img.lz4`, `boot.img.lz4` and `vendor_boot.img.lz4` are decompressed on the fly while they stream to the phone. Nothing is unpacked to disk, and the multi-gigabyte `super.img` is written in sequences.
* **Sparse images** such as `super.img` are sent as-is, and the phone's bootloader unpacks them.
* **No re-partitioning:** BitFire reads the phone's own partition table (PIT), matches each image to its partition, and never flashes a PIT.

## Important things to know

### The IMEI comes from your phone, not from Samsung
Samsung's update server only serves firmware to a real phone, identified by **model + CSC region + IMEI**. Samsung
does **not** give out a phone's IMEI from its model number. BitFire reads it over USB (phone on, unlocked, Auto Blocker
off), or you dial `*#06#` and type it in. Wi-Fi-only models use the serial number instead. The IMEI is sent only to Samsung.

### Turn off Samsung Auto Blocker before flashing
*Settings › Security and privacy › Auto Blocker › Off.* Auto Blocker protects against "juice jacking" by blocking
commands and software updates over a USB cable. That includes official, Samsung-signed firmware sent by BitFire.
Turn it back on after the update. The Flash button stays disabled until you confirm it is off.

### Knox stays 0x0
BitFire flashes only official, Samsung-signed firmware from MD5-verified packages. It never re-partitions and never
flashes custom or unsigned images, so the bootloader accepts the update and the Knox warranty bit is not touched.
No tool can reset a Knox bit that is **already** 0x1.

### No downgrades
Only builds newer than the installed one are listed, and a lower bootloader revision ("bit") is never offered. The Flash
screen also refuses an AP file older than the phone's firmware. Re-installing the same build is allowed. Samsung
usually keeps only the newest build downloadable, so older builds show as *No longer served*.

## Install

| Computer | File in the release |
|---|---|
| Windows 10/11 | `BitFire-Windows.exe`: just run it |
| Mac, Apple Silicon (M1–M4) | `BitFire-macOS-AppleSilicon.zip`: double-click to get `BitFire.app` |
| Intel Mac | `BitFire-macOS-Intel.zip`: double-click to get `BitFire.app` |

**Windows**
1. If SmartScreen appears, click *More info › Run anyway* (BitFire isn't code-signed yet).
2. Install the **Samsung USB Driver for Mobile Phones** so BitFire can read the phone over USB.
3. For flashing, the phone **in Download mode** needs the WinUSB driver: put the phone in Download mode, run
   [Zadig](https://zadig.akeo.ie/), choose *Options › List all devices*, select the Samsung device (`04E8:685D`),
   pick **WinUSB** and click *Replace driver*. You only do this once. Close Odin and Smart Switch while flashing.

**macOS**
1. Double-click the `.zip` to get `BitFire.app`, and move it to Applications.
2. Open it once. macOS warns that it can't verify the developer, because BitFire isn't notarized by Apple yet.
   Go to *System Settings › Privacy & Security* and click **Open Anyway**.
3. Macs need no drivers.

### Putting the phone in Download mode
1. Turn the phone off and unplug it.
2. Hold **Volume Up + Volume Down** and plug in the USB cable.
3. On the blue warning screen, press **Volume Up**.

## Making a release

Change `__version__` in `bitfire/__init__.py` (e.g. to `1.2`) and push to `main`. GitHub Actions runs the tests,
builds `BitFire-Windows.exe`, `BitFire-macOS-AppleSilicon.zip` and `BitFire-macOS-Intel.zip`, and publishes them as
release `v1.2`. A version that already has a release is left alone, so you can still make releases by hand: download
the builds from the run's **Artifacts** section and attach them yourself.

The website (`index.html` in the repository root, served by GitHub Pages) reads the latest release from GitHub. It shows
the version, offers the right download for each visitor's computer, and lists every older version. Files are recognised
by name: `.exe` is Windows, and a `.zip` or `.dmg` with "mac" in the name is macOS ("intel" or "silicon"/"arm" picks the chip).

## Build from source

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e ".[dev]"
```

```bash
python -m bitfire
```

```bash
pytest -q
```

```bash
pyinstaller packaging/bitfire.spec
```

The last command builds `dist/BitFire.exe` on Windows, or `dist/BitFire.app` on macOS. On Windows, activate the
environment with `.venv\Scripts\activate` instead.

### Command line
```bash
python -m bitfire cli detect
```

```bash
python -m bitfire cli check -m SM-S928B -r EUX -c S928BXXU3AXK1
```

```bash
python -m bitfire cli download -m SM-S928B -r EUX -c S928BXXU3AXK1 -i <your IMEI> -o ~/Downloads/BitFire
```

```bash
python -m bitfire cli flash ~/Downloads/BitFire/SM-S928B_2_20250301_S928BXXU4BYC1.zip
```

Add `--erase` to `flash` for a factory reset, which uses CSC instead of HOME_CSC.

## How it works

| Module | What it does |
|---|---|
| `bitfire/samsung/versions.py` | Parses build numbers (`S928BXXU3AXK1` → bootloader 3, Nov 2024, build 1), reads Samsung's public `version.xml` and keeps only upgrades. |
| `bitfire/samsung/fus.py` | Samsung FUS client: request signing, `BinaryInform` / `BinaryInit`, resumable download, MD5 check, decryption `.enc4` → `.zip`. |
| `bitfire/samsung/device.py` | Reads the phone's identity over USB (`AT+DEVCONINFO`) and detects Download mode. |
| `bitfire/samsung/package.py` | Reads BL/AP/CP/CSC/HOME_CSC straight out of the official `.zip`, verifies MD5s, checks the set matches your model, and picks HOME_CSC or CSC. |
| `bitfire/samsung/odin.py` | The flashing engine (Odin protocol over libusb). |
| `bitfire/samsung/pit.py` | Parses the phone's partition table. |
| `bitfire/samsung/csc.py` | Searchable list of CSC codes. |
| `bitfire/gui/` | The desktop app (PySide6). |

## Status and testing

* 27 automated tests cover version filtering, Samsung server crypto, IMEI validation, MD5 checks, HOME_CSC/CSC
  selection, wrong-model protection, plain-English error messages, and **complete flash sessions against a simulated Samsung bootloader**. Those
  include flashing straight from a `.zip`, `.lz4` images spanning several sequences, and PIT skipping.
* So far it has **not** been tested on a real phone or against Samsung's live servers. Back up before the first real flash.

*Use at your own risk. BitFire is not affiliated with or endorsed by Samsung. Samsung, Galaxy, Knox and Odin are trademarks of their owners.*
