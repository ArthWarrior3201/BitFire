# 🔥 BitFire

**Official firmware, straight from the manufacturer, for macOS and Windows.**

You pick your manufacturer and enter your model number, and BitFire identifies your phone, shows every newer
official firmware, downloads it directly from the manufacturer and flashes it over USB.

| Step | What happens |
|---|---|
| **1 · Device** | Pick the manufacturer, type the model (e.g. `sm s928b` → `SM-S928B`). Click **Read from phone over USB** and BitFire fills in the CSC region, IMEI and installed firmware. You can also type them in. |
| **2 · Updates** | BitFire asks Samsung for the firmware list and shows **only builds newer than yours**, never a downgrade and never a lower bootloader revision. Select one and press **Download**. It downloads from Samsung's server (resumable), checks the MD5, decrypts and unpacks into `BL / AP / CP / CSC / HOME_CSC`. |
| **3 · Flash** | Choose the firmware folder or files, then choose **Keep my data** (flashes `HOME_CSC`) or **Erase everything** (flashes `CSC`). Confirm Auto Blocker is off, press **Flash**, put the phone in Download mode, and BitFire flashes it and reboots it. |

## Supported manufacturers

| Manufacturer | Status |
|---|---|
| **Samsung** | ✅ Download (Samsung FUS) + flash (Odin protocol) |
| Google Pixel | ❌ Flashing factory images needs an unlocked bootloader |
| Motorola, OnePlus/OPPO, Xiaomi | ❌ No public firmware server that BitFire can use |

The other manufacturers appear in the list but are greyed out. The code is organised so another maker can be added later as a module next to `bitfire/samsung/`.

## Important things to know

### The IMEI comes from your phone, not from Samsung
Samsung's update server (FUS) only serves firmware to a real phone, identified by **model + CSC region + IMEI**.
Samsung does **not** give out a phone's IMEI from its model number, and no tool can look one up that way.
BitFire gets it in one of two ways:

* **Over USB:** phone switched on, unlocked, plugged in, Auto Blocker off. BitFire sends Samsung's `AT+DEVCONINFO`
  query, which returns the model, CSC, IMEI, serial and installed firmware.
* **By hand:** dial `*#06#` for the IMEI. The installed build is in *Settings › About phone › Software information*.

Wi-Fi-only models have no IMEI. Use the serial number instead. The IMEI is sent only to Samsung.

### Turn off Samsung Auto Blocker before flashing
*Settings › Security and privacy › Auto Blocker › Off.* Auto Blocker protects against "juice jacking" by blocking
commands and software updates over a USB cable. That includes BitFire, even though the firmware is official and
Samsung-signed. Turn Auto Blocker back on after the update. The Flash button stays disabled until you confirm it is off.

### Knox stays 0x0
BitFire flashes **only official, Samsung-signed firmware**:

* every `.tar.md5` is MD5-verified before anything is sent; corrupt or modified packages are refused
* it never flashes a PIT or re-partitions (`.pit` files inside CSC are skipped)
* it never flashes custom or unsigned images

The bootloader checks the signatures itself and accepts the files as an official update, so the Knox warranty bit
is not touched. No tool can reset a Knox bit that is **already** 0x1.

### No downgrades
Only builds strictly newer than the installed one are listed. A build with a lower bootloader revision ("bit") is never
offered, and the Flash tab refuses an AP file that is older than the phone's firmware. Re-installing the same build is
allowed. Samsung usually keeps only the **newest** build downloadable, so older intermediate builds show as
*No longer served*.

### Keep data vs erase data
* **Keep my apps and data:** flashes `BL + AP + CP + HOME_CSC`.
* **Erase everything:** flashes `BL + AP + CP + CSC`. This factory-resets the phone, and BitFire makes you type `ERASE` to confirm.

Back up first either way.

## Install

Download the latest build from the **Actions** tab (artifacts `BitFire-macOS-AppleSilicon`, `BitFire-macOS-Intel`,
`BitFire-Windows`), or build it yourself (below).

**macOS:** unzip and open `BitFire.app`. It is not code-signed yet, so the first time you need to right-click it and choose
**Open**. No drivers are needed.

**Windows:**
1. Install the **Samsung USB Driver for Mobile Phones** (from Samsung's developer site). Reading the phone over USB needs it.
2. For flashing, the phone **in Download mode** needs the WinUSB driver so that libusb can talk to it.
   Put the phone in Download mode, run [Zadig](https://zadig.akeo.ie/), choose *Options › List all devices*, select
   the Samsung device (`04E8:685D`), pick **WinUSB** and click *Replace driver*. You only do this once.
   Close Odin and Smart Switch while BitFire is flashing.

### Putting the phone in Download mode (current Samsung phones)
1. Turn the phone off and unplug it.
2. Hold **Volume Up + Volume Down** and plug in the USB cable.
3. On the blue warning screen, press **Volume Up**.

## Build from source

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

```bash
pip install -e ".[dev]"
```

```bash
python -m bitfire                # run the app
```

```bash
pytest -q                        # run the tests
```

```bash
pyinstaller packaging/bitfire.spec   # build BitFire.app / BitFire.exe into dist/
```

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
python -m bitfire cli flash ~/Downloads/BitFire/SM-S928B_EUX_S928BXXU4BYC1          # keeps data (HOME_CSC)
```

## How it works

| Module | What it does |
|---|---|
| `bitfire/samsung/versions.py` | Parses build numbers (`S928BXXU3AXK1` → bootloader 3, Nov 2024, build 1), reads Samsung's public `version.xml` and keeps only upgrades. |
| `bitfire/samsung/fus.py` | Samsung FUS client: nonce/auth signing, `BinaryInform` / `BinaryInit`, resumable download, MD5 check, ENC4/ENC2 decryption. |
| `bitfire/samsung/device.py` | Reads phone identity over the USB modem port (`AT+DEVCONINFO`) and detects Download mode (`04E8:6601/685D/68C3`). |
| `bitfire/samsung/package.py` | Classifies BL/AP/CP/CSC/HOME_CSC, verifies `.tar.md5`, builds the flash plan. |
| `bitfire/samsung/pit.py` | Parses the phone's partition table. |
| `bitfire/samsung/odin.py` | Odin download-mode protocol over libusb: handshake, session, PIT dump, sequenced file transfer and reboot. `.lz4` images are decompressed on the fly. |
| `bitfire/gui/` | PySide6 desktop app. |

The protocol details follow the public documentation of the open-source projects Heimdall, Thor and samloader.

## Status and testing

* The unit tests cover version filtering, FUS crypto, IMEI validation, package and MD5 handling, PIT parsing, and a
  **full flash session against a simulated Samsung bootloader** (multi-sequence `.lz4` AP images, PIT skipping, reboot).
* So far it has **not** been tested against a real phone or Samsung's live servers. Treat the first real flash with care
  and keep a backup.

*Use at your own risk. BitFire is not affiliated with or endorsed by Samsung. Samsung, Galaxy, Knox and Odin are trademarks of their owners.*
