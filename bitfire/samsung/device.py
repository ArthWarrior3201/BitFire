"""Read a connected Samsung phone's identity over USB.

With the phone switched on, unlocked and plugged in, Samsung phones expose a USB modem
interface that answers ``AT+DEVCONINFO`` with the model, CSC, firmware, serial number and
(on most models) IMEI. This is what Samsung's own PC tools use.

Auto Blocker (Settings > Security and privacy > Auto Blocker) blocks USB commands like
this one, so it has to be off.

Windows: needs the Samsung USB driver so that a "SAMSUNG Mobile USB Modem" COM port appears.
macOS: works without drivers (the phone shows up as /dev/cu.usbmodem*).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

SAMSUNG_VID = 0x04E8
DOWNLOAD_MODE_PIDS = (0x6601, 0x685D, 0x68C3)

_FIELD_RE = re.compile(r"([A-Z]+)\(([^)]*)\)")


class DeviceError(RuntimeError):
    pass


@dataclass
class PhoneInfo:
    model: str = ""
    csc: str = ""
    firmware: str = ""      # PDA/CSC/MODEM/BL
    imei: str = ""
    serial: str = ""
    port: str = ""
    raw: str = ""

    @property
    def device_id(self) -> str:
        return self.imei or self.serial


def parse_devconinfo(text: str) -> PhoneInfo:
    """Parse ``+DEVCONINFO: MN(SM-S928B);BASE(...);VER(a/b/c/d);...;PRD(EUX);SN(R5C...);IMEI(35...)``."""
    if "DEVCONINFO" not in text:
        raise DeviceError("The phone did not answer the info request.")
    fields = dict(_FIELD_RE.findall(text))
    info = PhoneInfo(raw=text.strip())
    info.model = fields.get("MN", "").strip()
    info.firmware = fields.get("VER", "").strip()
    info.csc = (fields.get("PRD") or fields.get("OMCCODE") or "").strip()
    info.serial = fields.get("SN", "").strip()
    imei = fields.get("IMEI", "").strip()
    info.imei = imei if imei.isdigit() and len(imei) == 15 else ""
    if not info.model:
        raise DeviceError("The phone answered but did not report its model.")
    return info


def _candidate_ports():
    from serial.tools import list_ports

    ports = [p for p in list_ports.comports() if p.vid == SAMSUNG_VID]
    # Prefer the modem interface.
    ports.sort(key=lambda p: 0 if "modem" in f"{p.description} {p.interface or ''}".lower() else 1)
    return ports


def read_phone_info(timeout: float = 4.0) -> PhoneInfo:
    """Find a Samsung phone on USB and ask it for model/CSC/IMEI/firmware."""
    import serial

    ports = _candidate_ports()
    if not ports:
        if find_download_mode_device() is not None:
            raise DeviceError("The phone is in Download mode. Reboot it normally to read its details, "
                              "or enter them by hand.")
        raise DeviceError(
            "No Samsung phone found on USB.\n\n"
            "• Unlock the phone and connect it with a data cable\n"
            "• Turn OFF Auto Blocker (Settings > Security and privacy > Auto Blocker) - it blocks USB commands\n"
            "• Windows: install the Samsung USB driver\n\n"
            "Or type the details in by hand (dial *#06# for the IMEI).")
    errors = []
    for p in ports:
        try:
            with serial.Serial(p.device, 115200, timeout=0.5, write_timeout=2) as s:
                s.reset_input_buffer()
                s.write(b"AT\r\n")
                time.sleep(0.2)
                s.reset_input_buffer()
                s.write(b"AT+DEVCONINFO\r\n")
                buf = b""
                end = time.monotonic() + timeout
                while time.monotonic() < end:
                    buf += s.read(4096)
                    if b"\r\nOK" in buf or b"ERROR" in buf:
                        break
            text = buf.decode("ascii", "replace")
            info = parse_devconinfo(text)
            info.port = p.device
            return info
        except Exception as e:  # try the next port
            errors.append(f"{p.device}: {e}")
    raise DeviceError("A Samsung phone is connected but did not answer. Make sure it is unlocked and "
                      "Auto Blocker is off.\n\n" + "\n".join(errors))


def find_download_mode_device():
    """Return the pyusb device of a phone in Download (Odin) mode, or None."""
    try:
        import libusb_package
        import usb.core
    except ImportError:  # pragma: no cover
        return None
    try:
        backend = libusb_package.get_libusb1_backend()
        for pid in DOWNLOAD_MODE_PIDS:
            dev = usb.core.find(idVendor=SAMSUNG_VID, idProduct=pid, backend=backend)
            if dev is not None:
                return dev
    except Exception:
        return None
    return None
