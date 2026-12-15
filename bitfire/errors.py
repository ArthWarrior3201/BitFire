"""Turn any error into a plain-English message (plus the technical details for a bug report)."""

from __future__ import annotations

import errno
import traceback
import zipfile

from .samsung import device, fus, odin, package, versions

# Errors BitFire raises itself are already written for people.
FRIENDLY = (fus.FUSError, fus.Cancelled, device.DeviceError, versions.VersionError, package.PackageError)


def _odin(msg: str) -> str:
    low = msg.lower()
    if "cancelled" in low:
        return ("Flashing was cancelled. Your phone is still in Download mode: press Flash again to finish, "
                "or hold Volume Down + Power to leave Download mode.")
    if "auth" in low or "signature" in low or "-5" in low:
        return ("The phone refused this firmware because it isn't signed for this phone. Make sure the firmware "
                "is for your exact model, and that Auto Blocker is turned off.")
    if "different phone" in low or "matches this phone" in low:
        return msg
    if "write-protect" in low or "-2" in low:
        return "The phone refused to write this part (it's protected). Restart Download mode and try again."
    if "no phone in download mode" in low or "timed out waiting" in low:
        return ("BitFire couldn't find the phone in Download mode. Unplug it, enter Download mode again "
                "(Volume Up + Volume Down while plugging in, then Volume Up) and press Flash again.")
    if "usb interface" in low or "winusb" in low:
        return msg
    return ("The phone stopped responding during flashing. Don't unplug or reboot it: put it back into "
            "Download mode (hold Volume Down + Power, then Volume Up + Volume Down when the screen goes black) "
            "and press Flash again with the same firmware.")


def explain(e: BaseException) -> tuple[str, str]:
    """Return (message for people, technical details)."""
    details = "".join(traceback.format_exception(type(e), e, e.__traceback__)).strip()
    msg = str(e)

    if isinstance(e, FRIENDLY) and msg:
        return msg, details
    if isinstance(e, odin.OdinError):
        return _odin(msg), details

    try:
        import requests
    except ImportError:  # pragma: no cover
        requests = None
    if requests is not None:
        if isinstance(e, (requests.ConnectionError, requests.Timeout)):
            return ("Couldn't reach Samsung's servers. Check your internet connection (and any VPN or firewall), "
                    "then try again."), details
        if isinstance(e, requests.HTTPError):
            code = e.response.status_code if e.response is not None else 0
            if code == 404:
                return ("Samsung's server couldn't find that firmware. Check the model number and CSC region "
                        "on the Device page, then press Check again."), details
            if code in (401, 403):
                return ("Samsung's server didn't accept the request. Check that the model, CSC region and IMEI "
                        "all belong to this phone, then try again."), details
            if code >= 500:
                return "Samsung's servers are having trouble right now. Wait a few minutes and try again.", details
            return "Samsung's server answered with an error. Please try again in a moment.", details

    try:
        import usb.core

        if isinstance(e, usb.core.USBError):
            if getattr(e, "errno", None) in (errno.EACCES, errno.EPERM) or "access" in msg.lower():
                return ("BitFire isn't allowed to talk to the phone over USB. On Windows, install the WinUSB driver "
                        "for the phone in Download mode with Zadig (see the website), and close Odin or "
                        "Smart Switch."), details
            if getattr(e, "errno", None) in (errno.ENODEV, errno.ENOENT) or "no such device" in msg.lower():
                return ("The phone was disconnected. Plug it back in, put it in Download mode again and press "
                        "Flash."), details
            if "timeout" in msg.lower() or getattr(e, "errno", None) == errno.ETIMEDOUT:
                return ("The phone stopped answering over USB. Try a different USB cable or port (directly on the "
                        "computer, not a hub), re-enter Download mode and press Flash again."), details
            return ("There was a problem talking to the phone over USB. Try another cable or port, then "
                    "re-enter Download mode and press Flash again."), details
        if type(e).__name__ == "NoBackendError":
            return "BitFire couldn't start its USB component. Please reinstall BitFire.", details
    except ImportError:  # pragma: no cover
        pass

    try:
        import serial

        if isinstance(e, serial.SerialException):
            return ("Couldn't talk to the phone over USB. Unlock it, make sure Auto Blocker is off, and close "
                    "Smart Switch or other phone apps, then try again."), details
    except ImportError:  # pragma: no cover
        pass

    if isinstance(e, PermissionError):
        return ("BitFire isn't allowed to save files in that folder. Choose another download folder "
                "(for example Downloads)."), details
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return ("Your computer is out of disk space. Firmware needs about 3× its size free while downloading - "
                "free up some space and press Download to resume."), details
    if isinstance(e, FileNotFoundError):
        return "A file BitFire needed has been moved or deleted. Choose the firmware again.", details
    if isinstance(e, (zipfile.BadZipFile, EOFError)) or type(e).__name__ in ("ReadError", "LZ4FrameError") \
            or "lz4" in type(e).__module__.lower():
        return ("The firmware file is damaged or incomplete. Delete it and download it again from the "
                "Updates page."), details
    if isinstance(e, MemoryError):
        return "Your computer ran out of memory. Close other apps and try again.", details
    if isinstance(e, OSError):
        return ("Something on this computer got in the way (a file or device couldn't be opened). "
                "Please try again."), details
    return ("Something unexpected went wrong. Please try again - if it keeps happening, press "
            "Show Details and report it on GitHub."), details
