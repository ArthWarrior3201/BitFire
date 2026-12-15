"""Command-line interface: ``python -m bitfire cli <command>``."""

from __future__ import annotations

import argparse
import os
import sys
import threading

from .samsung import device, fus, odin, package, versions


def _bar(done: int, total: int, label: str = "") -> None:
    pct = done * 100 // total if total else 0
    sys.stderr.write(f"\r{label} {pct:3d}%  {done / 1e6:,.0f} / {total / 1e6:,.0f} MB   ")
    if done >= total:
        sys.stderr.write("\n")


def cmd_detect(_a) -> int:
    info = device.read_phone_info()
    print(f"Model:    {info.model}\nCSC:      {info.csc}\nFirmware: {info.firmware}\n"
          f"IMEI:     {info.imei or '-'}\nSerial:   {info.serial or '-'}")
    return 0


def cmd_check(a) -> int:
    xml = versions.fetch_version_xml(a.model, a.csc)
    ups = versions.list_upgrades(a.current, xml)
    if not ups:
        print("You're up to date - no newer firmware for this phone.")
        return 0
    for u in ups:
        print(f"{u.version.pda}  {u.version}  {'(latest) ' if u.is_latest else ''}{u.os_label}")
    return 0


def cmd_download(a) -> int:
    model = versions.normalize_model(a.model)
    current = versions.FirmwareVersion.parse(a.current)
    target = versions.FirmwareVersion.parse(a.version) if a.version else None
    if target is None:
        latest, _, _ = versions.parse_version_xml(versions.fetch_version_xml(model, a.csc))
        target = latest
    if target is None or not target.build.is_newer_than(current.build):
        print("Refusing: that is not newer than the firmware on the phone (BitFire never downgrades).")
        return 2
    client = fus.FUSClient()
    info = client.binary_inform(target, model, a.csc, a.imei)
    print(f"Downloading {info.filename} ({info.size / 1e9:.2f} GB) from Samsung…")
    zip_path = fus.fetch_firmware(client, info, a.out, lambda d, t, l: _bar(d, t, l.ljust(11)))
    print(f"Firmware ready: {zip_path}\nFlash it with:  bitfire cli flash \"{zip_path}\"")
    return 0


def cmd_flash(a) -> int:
    pkg = package.FirmwarePackage.load(a.firmware)
    prob = pkg.model_problem(None)
    if prob:
        print(f"Refusing: {prob}")
        return 2
    plan = pkg.plan(keep_data=not a.erase)
    print("REMINDER: Samsung Auto Blocker must be OFF (Settings > Security and privacy > Auto Blocker).")
    if a.erase and input("Erase ALL data on the phone? Type ERASE: ").strip() != "ERASE":
        return 1
    cancel = threading.Event()
    odin.verify_packages(plan, print, lambda d, t, l: _bar(d, t, l), cancel)
    print("Put the phone in Download mode (power off, hold Vol Up + Vol Down, plug in USB, press Vol Up)…")
    odin.wait_for_download_mode(cancel)
    t = odin.UsbTransport()
    try:
        odin.flash(plan, t, print, lambda d, tot, l: _bar(d, tot, l[:12].ljust(12)), cancel)
    finally:
        t.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bitfire cli", description="BitFire - Samsung firmware tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect", help="read model/CSC/IMEI/firmware from a connected phone")
    c = sub.add_parser("check", help="list newer official firmware")
    for sp in (c, d := sub.add_parser("download", help="download firmware from Samsung into a ready-to-flash .zip")):
        sp.add_argument("-m", "--model", required=True)
        sp.add_argument("-r", "--csc", required=True)
        sp.add_argument("-c", "--current", required=True, help="current build, e.g. S928BXXU1AXB5")
    d.add_argument("-i", "--imei", required=True, help="phone IMEI (dial *#06#) or serial number")
    d.add_argument("-v", "--version", help="version to fetch (default: latest)")
    d.add_argument("-o", "--out", default=".")
    f = sub.add_parser("flash", help="flash the official firmware .zip (or a folder of .tar.md5 files)")
    f.add_argument("firmware")
    f.add_argument("--erase", action="store_true", help="factory reset: use CSC_OXM instead of HOME_CSC")
    a = p.parse_args(argv)
    try:
        return {"detect": cmd_detect, "check": cmd_check, "download": cmd_download, "flash": cmd_flash}[a.cmd](a)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001 - shown in plain English
        from .errors import explain

        message, details = explain(e)
        print(f"Error: {message}", file=sys.stderr)
        if os.environ.get("BITFIRE_DEBUG"):
            print(details, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
