"""BitFire's flashing engine: Samsung's Odin protocol, spoken directly over USB.

This is not Heimdall. It is a modern Odin-protocol engine for current bootloaders:

* protocol v2+ bootloaders get 1 MiB packets in 30 MiB sequences, like Odin 3.14+
* ``.lz4`` images (``super.img.lz4``, ``boot.img.lz4``...) are decompressed on the fly while
  streaming, so the multi-gigabyte ``super.img`` is written in sequences without temp files
* sparse images (``super.img``) are sent as-is; the bootloader unpacks them
* every file's MD5 is verified before the first byte is sent

  ODIN -> LOKE handshake
  0x64 session  (0 begin, 1 reset flash count, 2 total bytes, 5 file-part size)
  0x65 PIT      (1 dump, 2 part, 3 end)
  0x66 file     (0 request flash, 2 begin sequence, 3 end sequence)
  0x67 end      (0 end session, 1 reboot)

Knox: BitFire only sends official Samsung images from MD5-verified ``.tar.md5`` packages. It
never re-partitions, never flashes a PIT and never flashes anything unsigned, so the bootloader's
own signature check passes and the Knox warranty bit is not touched. (A bit that is already 0x1
can never be reset by any tool.)
"""

from __future__ import annotations

import io
import struct
import tarfile
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from .device import DOWNLOAD_MODE_PIDS, SAMSUNG_VID
from .package import PackageError, Source, _as_source, verify_md5
from .pit import PitEntry, find_entry, parse_pit

LogFn = Callable[[str], None]
ProgressFn = Callable[[int, int, str], None]

CONTROL_SIZE = 1024


class OdinError(RuntimeError):
    pass


class Transport(Protocol):
    def write(self, data: bytes, timeout_ms: int = 5000) -> None: ...
    def read(self, size: int, timeout_ms: int = 5000) -> bytes: ...
    def write_zlp(self) -> None: ...
    def read_zlp(self) -> None: ...
    def close(self) -> None: ...


_END_ERRORS = {-7: "ext4", -6: "size", -5: "auth / signature", -4: "write", -3: "erase", -2: "write-protect"}


def _packet(kind: int, request: int, *ints: int, long_at_8: int | None = None) -> bytes:
    buf = bytearray(CONTROL_SIZE)
    struct.pack_into("<ii", buf, 0, kind, request)
    if long_at_8 is not None:
        struct.pack_into("<q", buf, 8, long_at_8)
    else:
        for i, v in enumerate(ints):
            struct.pack_into("<i", buf, 8 + 4 * i, v)
    return bytes(buf)


class UsbTransport:
    """pyusb/libusb transport to a phone in Download mode."""

    def __init__(self, dev=None):
        import libusb_package
        import usb.core
        import usb.util

        self._usb = usb
        if dev is None:
            backend = libusb_package.get_libusb1_backend()
            for pid in DOWNLOAD_MODE_PIDS:
                dev = usb.core.find(idVendor=SAMSUNG_VID, idProduct=pid, backend=backend)
                if dev is not None:
                    break
        if dev is None:
            raise OdinError("No phone in Download mode found.")
        self.dev = dev
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass  # already configured
        cfg = dev.get_active_configuration()
        chosen = None
        for intf in cfg:
            eps = list(intf)
            ep_in = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(
                e.bEndpointAddress) == usb.util.ENDPOINT_IN and usb.util.endpoint_type(
                e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK)
            ep_out = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(
                e.bEndpointAddress) == usb.util.ENDPOINT_OUT and usb.util.endpoint_type(
                e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK)
            if eps and ep_in is not None and ep_out is not None:
                chosen = (intf, ep_in, ep_out)
                if intf.bInterfaceClass == 0x0A:  # CDC data - the one Odin uses
                    break
        if chosen is None:
            raise OdinError("Download-mode device has no bulk interface.")
        self.intf, self.ep_in, self.ep_out = chosen
        n = self.intf.bInterfaceNumber
        try:
            if dev.is_kernel_driver_active(n):
                dev.detach_kernel_driver(n)
        except (NotImplementedError, usb.core.USBError):
            pass
        try:
            usb.util.claim_interface(dev, n)
        except usb.core.USBError as e:
            raise OdinError(
                f"Could not open the phone's USB interface ({e}).\n"
                "Windows: the download-mode device needs the WinUSB driver - see README (Zadig). "
                "Close Samsung Smart Switch / Odin if they are running.") from e
        self._zlp = True

    def write(self, data: bytes, timeout_ms: int = 5000) -> None:
        self.dev.write(self.ep_out, data, timeout_ms)
        if self._zlp:
            try:
                self.dev.write(self.ep_out, b"", 100)
            except Exception:
                self._zlp = False

    def read(self, size: int, timeout_ms: int = 5000) -> bytes:
        return bytes(self.dev.read(self.ep_in, size, timeout_ms))

    def write_zlp(self) -> None:
        try:
            self.dev.write(self.ep_out, b"", 100)
        except Exception:
            pass

    def read_zlp(self) -> None:
        try:
            self.dev.read(self.ep_in, 1, 100)
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._usb.util.release_interface(self.dev, self.intf.bInterfaceNumber)
            self._usb.util.dispose_resources(self.dev)
        except Exception:
            pass


class Odin:
    def __init__(self, transport: Transport, log: LogFn | None = None):
        self.t = transport
        self.log = log or (lambda s: None)
        self.packet_size = 131072
        self.sequence_packets = 240
        self.flash_timeout_ms = 30000
        self.proto_version = 0

    # ---- low level
    def _response(self, what: str, timeout_ms: int = 30000, end: bool = False) -> bytes:
        buf = self.t.read(8, timeout_ms)
        if len(buf) != 8:
            raise OdinError(f"{what}: phone sent {len(buf)} bytes instead of 8")
        if buf[0] == 0xFF:
            code = struct.unpack_from("<i", buf, 4)[0]
            reason = _END_ERRORS.get(code, "") if end else ""
            raise OdinError(f"{what} failed (phone error {code}{', ' + reason if reason else ''})")
        return buf

    def _control(self, what: str, pkt: bytes, timeout_ms: int = 30000, end: bool = False) -> bytes:
        self.t.write(pkt)
        return self._response(what, timeout_ms, end)

    # ---- session
    def handshake(self) -> None:
        self.t.write(b"ODIN")
        reply = self.t.read(64, 5000)
        if reply[:4] != b"LOKE":
            raise OdinError(f"Unexpected handshake reply {reply[:4]!r} - is the phone in Download mode?")

    def begin_session(self) -> None:
        r = self._control("Begin session", _packet(0x64, 0x00, 0x7FFFFFFF))
        self.proto_version = struct.unpack_from("<h", r, 6)[0]
        self.log(f"Bootloader protocol version {self.proto_version}")
        if self.proto_version >= 2:
            self.packet_size, self.sequence_packets, self.flash_timeout_ms = 1048576, 30, 120000
            self._control("Set packet size", _packet(0x64, 0x05, self.packet_size))

    def set_total_bytes(self, total: int) -> None:
        self._control("Set total size", _packet(0x64, 0x02, long_at_8=total))

    def reset_flash_count(self) -> None:
        self._control("Reset flash count", _packet(0x64, 0x01))

    def end_session(self) -> None:
        self._control("End session", _packet(0x67, 0x00))

    def reboot(self) -> None:
        self._control("Reboot", _packet(0x67, 0x01))

    # ---- PIT
    def dump_pit(self) -> bytes:
        r = self._control("Request PIT", _packet(0x65, 0x01))
        size = struct.unpack_from("<i", r, 4)[0]
        if size <= 0 or size > 16 << 20:
            raise OdinError(f"Phone reported an invalid PIT size ({size})")
        data = bytearray()
        for i in range((size + 499) // 500):
            self.t.write(_packet(0x65, 0x02, i))
            data += self.t.read(500, 5000)
        self.t.read_zlp()
        self._control("End PIT", _packet(0x65, 0x03))
        return bytes(data[:size])

    # ---- file
    def flash_stream(self, stream: io.RawIOBase, length: int, entry: PitEntry,
                     progress: Callable[[int], None] | None = None,
                     cancel: threading.Event | None = None) -> None:
        self._control("Request file flash", _packet(0x66, 0x00))
        seq_bytes = self.packet_size * self.sequence_packets
        sequences = max(1, (length + seq_bytes - 1) // seq_bytes)
        sent = 0
        for i in range(sequences):
            last = i == sequences - 1
            real = (length - seq_bytes * i) if last else seq_bytes
            aligned = real + (-real % self.packet_size)
            self._control(f"Begin sequence {i}", _packet(0x66, 0x02, aligned))
            for j in range(aligned // self.packet_size):
                if cancel is not None and cancel.is_set():
                    raise OdinError("Cancelled - the phone is still in Download mode; flash again before rebooting")
                chunk = _read_exact(stream, self.packet_size)
                self.t.write(chunk, 30000)
                r = self._response(f"Send part {i}/{j}")
                idx = struct.unpack_from("<i", r, 4)[0]
                if idx != j:
                    raise OdinError(f"Phone acknowledged part {idx}, expected {j}")
                sent = min(length, sent + self.packet_size)
                if progress:
                    progress(sent)
            if entry.binary_type == 1:  # modem
                pkt = _packet(0x66, 0x03, 1, real, entry.binary_type, entry.device_type, 1 if last else 0)
            else:
                pkt = _packet(0x66, 0x03, 0, real, entry.binary_type, entry.device_type,
                              entry.partition_id, 1 if last else 0, 0, 0)
            self._control(f"Write {entry.partition} ({i + 1}/{sequences})", pkt,
                          timeout_ms=self.flash_timeout_ms, end=True)
        self.reset_flash_count()


def _read_exact(stream, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            break
        buf += chunk
    if len(buf) < n:
        buf += bytes(n - len(buf))  # pad the final packet with zeros
    return bytes(buf)


# --------------------------------------------------------------------------- planning

@dataclass
class FlashItem:
    component: str
    source: Source
    member: str
    entry: PitEntry
    size: int            # bytes that will be sent (decompressed for .lz4)
    lz4: bool


def _open_member(tar: tarfile.TarFile, member: tarfile.TarInfo, lz4: bool):
    raw = tar.extractfile(member)
    if raw is None:
        raise PackageError("The firmware file is damaged. Delete it and download it again.")
    if lz4:
        import lz4.frame

        return lz4.frame.LZ4FrameFile(raw, mode="rb")
    return raw


def _lz4_size(tar: tarfile.TarFile, member: tarfile.TarInfo) -> int:
    import lz4.frame

    raw = tar.extractfile(member)
    head = raw.read(32)
    try:
        size = lz4.frame.get_frame_info(head).get("content_size", 0)
    except Exception:
        size = 0
    if size:
        return size
    # No size in the header: decompress once to measure.
    total = 0
    with _open_member(tar, member, True) as f:
        while chunk := f.read(8 << 20):
            total += len(chunk)
    return total


def plan_flash(plan: list[tuple[str, Source | str]], pit: list[PitEntry], log: LogFn) -> list[FlashItem]:
    items: list[FlashItem] = []
    for comp, src in plan:
        src = _as_source(src)
        with src.open() as fobj, tarfile.open(fileobj=fobj, mode="r:") as tar:
            for m in tar.getmembers():
                if not m.isfile() or "/" in m.name:
                    continue
                if m.name.lower().endswith(".pit"):
                    log(f"  skipping {m.name} (BitFire never re-partitions)")
                    continue
                entry = find_entry(pit, m.name)
                if entry is None:
                    log(f"  skipping {m.name} (no matching partition on this phone)")
                    continue
                lz4 = m.name.endswith(".lz4")
                size = _lz4_size(tar, m) if lz4 else m.size
                items.append(FlashItem(comp, src, m.name, entry, size, lz4))
    if not items:
        raise OdinError("This firmware doesn't match this phone - it is probably for a different model. Nothing was flashed.")
    return items


def verify_packages(plan: list[tuple[str, Source | str]], log: LogFn, progress: ProgressFn | None = None,
                    cancel: threading.Event | None = None) -> None:
    for comp, src in plan:
        log(f"Verifying {comp} checksum…")
        ok = verify_md5(src, (lambda d, t, c=comp: progress(d, t, f"Verifying {c}")) if progress else None, cancel)
        if not ok:
            raise PackageError(f"The firmware failed its safety check ({comp} is damaged or was changed). Nothing was "
                               "flashed. Delete the .zip and download it again.")


def wait_for_download_mode(cancel: threading.Event, timeout_s: float = 600) -> None:
    from .device import find_download_mode_device

    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if cancel.is_set():
            raise OdinError("Cancelled")
        if find_download_mode_device() is not None:
            return
        time.sleep(1)
    raise OdinError("Timed out waiting for the phone in Download mode")


def flash(plan: list[tuple[str, Source | str]], transport: Transport, log: LogFn,
          progress: ProgressFn | None = None, cancel: threading.Event | None = None,
          reboot: bool = True) -> None:
    """Flash an ordered BL/AP/CP/CSC plan to a phone already in Download mode."""
    cancel = cancel or threading.Event()
    odin = Odin(transport, log)
    log("Connecting to the phone…")
    odin.handshake()
    odin.begin_session()
    log("Reading the phone's partition table…")
    pit = parse_pit(odin.dump_pit())
    log(f"  {len(pit)} partitions")
    log("Preparing files…")
    items = plan_flash(plan, pit, log)
    total = sum(i.size for i in items)
    odin.set_total_bytes(total)
    done_before = 0
    for item in items:
        log(f"Flashing {item.member} → {item.entry.partition}")
        with item.source.open() as fobj, tarfile.open(fileobj=fobj, mode="r:") as tar:
            member = tar.getmember(item.member)
            stream = _open_member(tar, member, item.lz4)
            try:
                odin.flash_stream(
                    stream, item.size, item.entry,
                    progress=(lambda s, b=done_before, it=item: progress(b + s, total, it.entry.partition))
                    if progress else None,
                    cancel=cancel)
            finally:
                stream.close()
        done_before += item.size
    log("Finishing…")
    odin.end_session()
    if reboot:
        odin.reboot()
        log("Done - the phone is rebooting. The first boot after an update can take several minutes.")
    else:
        log("Done.")
