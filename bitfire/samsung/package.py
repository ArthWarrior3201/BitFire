"""Samsung firmware packages.

The official download is one ``.zip`` holding ``BL / AP / CP / CSC_OXM / HOME_CSC_OXM`` ``.tar.md5``
files. BitFire flashes **straight from that zip**: nothing has to be extracted by hand (or at all,
for Samsung's normal uncompressed zips).

* ``CSC_*``      - normal CSC: flashing it **factory-resets** the phone.
* ``HOME_CSC_*`` - "home" CSC: updates the OS and **keeps apps and data**.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import struct
import tarfile
import threading
import zipfile
from dataclasses import dataclass, field
from typing import BinaryIO, Callable

ProgressFn = Callable[[int, int], None]

_MD5_TRAILER = re.compile(rb"([0-9a-fA-F]{32})  ([^\r\n]+)\r?\n?$")
_BUILD_IN_NAME = re.compile(r"_([A-Z0-9]{4,}[A-Z][0-9A-Z][A-Z][A-Z][A-L][0-9A-Z])_")


class PackageError(RuntimeError):
    pass


def component_of(filename: str) -> str | None:
    name = os.path.basename(filename).upper()
    if not (name.endswith(".TAR.MD5") or name.endswith(".TAR")):
        return None
    if name.startswith("HOME_CSC_"):
        return "HOME_CSC"
    for prefix in ("BL", "AP", "CP", "CSC"):
        if name.startswith(prefix + "_"):
            return prefix
    return None


def build_in_filename(filename: str) -> str | None:
    m = _BUILD_IN_NAME.search(os.path.basename(filename).upper())
    return m.group(1) if m else None


# --------------------------------------------------------------------------- sources

class _Slice(io.RawIOBase):
    """Read-only, seekable window onto part of a file (a stored zip member)."""

    def __init__(self, f: BinaryIO, start: int, length: int):
        self.f, self.start, self.length, self.pos = f, start, length, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        base = {0: 0, 1: self.pos, 2: self.length}[whence]
        self.pos = max(0, min(self.length, base + off))
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.length - self.pos
        n = min(n, self.length - self.pos)
        if n <= 0:
            return b""
        self.f.seek(self.start + self.pos)
        data = self.f.read(n)
        self.pos += len(data)
        return data

    def readinto(self, b):
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)

    def close(self):
        try:
            self.f.close()
        finally:
            super().close()


class Source:
    """One BL/AP/CP/CSC file, either on disk or inside the firmware zip."""

    name: str
    size: int

    def open(self) -> BinaryIO:  # pragma: no cover - interface
        raise NotImplementedError


class FileSource(Source):
    def __init__(self, path: str):
        self.path = path
        self.name = os.path.basename(path)
        self.size = os.path.getsize(path)

    def open(self):
        return open(self.path, "rb")


class ZipMemberSource(Source):
    def __init__(self, zip_path: str, info: zipfile.ZipInfo):
        self.zip_path, self.info = zip_path, info
        self.name = os.path.basename(info.filename)
        self.size = info.file_size

    def open(self):
        if self.info.compress_type == zipfile.ZIP_STORED:
            f = open(self.zip_path, "rb")
            f.seek(self.info.header_offset)
            hdr = f.read(30)
            if hdr[:4] != b"PK\x03\x04":
                f.close()
                raise PackageError("The firmware .zip is damaged. Delete it and download it again.")
            name_len, extra_len = struct.unpack("<HH", hdr[26:30])
            return io.BufferedReader(_Slice(f, self.info.header_offset + 30 + name_len + extra_len,
                                            self.info.file_size), 1 << 20)
        # Compressed zip (unusual for Samsung): still works, just slower.
        z = zipfile.ZipFile(self.zip_path)
        return z.open(self.info)


# --------------------------------------------------------------------------- package

@dataclass
class FirmwarePackage:
    files: dict[str, Source] = field(default_factory=dict)  # component -> source
    origin: str = ""

    @classmethod
    def from_zip(cls, zip_path: str) -> "FirmwarePackage":
        if zip_path.lower().endswith((".enc4", ".enc2")):
            raise PackageError("This file is still encrypted. Download it with BitFire's Updates tab, "
                               "which turns it into a ready-to-flash .zip automatically.")
        try:
            z = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as e:
            raise PackageError(f"{os.path.basename(zip_path)} isn't a Samsung firmware package, or it is damaged. Download it again from the Updates page.") from e
        pkg = cls(origin=zip_path)
        with z:
            for info in z.infolist():
                comp = component_of(info.filename)
                if comp and not info.is_dir():
                    pkg.files[comp] = ZipMemberSource(zip_path, info)
        if "AP" not in pkg.files:
            raise PackageError("No AP file inside this zip - it is not a Samsung firmware package.")
        return pkg

    @classmethod
    def from_folder(cls, folder: str) -> "FirmwarePackage":
        pkg = cls(origin=folder)
        for name in sorted(os.listdir(folder)):
            comp = component_of(name)
            if comp:
                pkg.files[comp] = FileSource(os.path.join(folder, name))
        return pkg

    @classmethod
    def from_files(cls, paths: list[str]) -> "FirmwarePackage":
        pkg = cls(origin=os.path.dirname(paths[0]) if paths else "")
        for p in paths:
            comp = component_of(p)
            if not comp:
                raise PackageError(f"{os.path.basename(p)} isn't a Samsung firmware file. Choose the firmware .zip instead.")
            pkg.files[comp] = FileSource(p)
        return pkg

    @classmethod
    def load(cls, path: str) -> "FirmwarePackage":
        if os.path.isdir(path):
            return cls.from_folder(path)
        if path.lower().endswith((".zip", ".enc4", ".enc2")):
            return cls.from_zip(path)
        return cls.from_files([path])

    @property
    def ap_build(self) -> str | None:
        ap = self.files.get("AP")
        return build_in_filename(ap.name) if ap else None

    @property
    def total_size(self) -> int:
        return sum(s.size for s in self.files.values())

    def model_problem(self, model: str | None) -> str | None:
        """Safety check: every file must be built for the same phone (and for ``model``, if known)."""
        code = None
        if model:
            m = model.strip().upper()
            code = m[3:] if m.startswith("SM-") else m
        builds = {c: build_in_filename(s.name) for c, s in self.files.items()}
        builds = {c: b for c, b in builds.items() if b}
        ap = builds.get("AP")
        if code and ap and not ap.startswith(code):
            return (f"This firmware is for a different phone ({ap}), not your {model}. "
                    "Flashing it could brick the phone, so BitFire refuses.")
        ref = code or (ap[:5] if ap else None)
        if ref:
            for c, b in builds.items():
                if not b.startswith(ref):
                    return f"The {c} file ({b}) is not from the same firmware as the AP file. Use one official package."
        return None

    def plan(self, keep_data: bool) -> list[tuple[str, Source]]:
        """Ordered (component, source) list to flash, picked automatically from the package:

        BL + AP + CP + HOME_CSC  when keeping data   (never the normal CSC)
        BL + AP + CP + CSC       for a factory reset (never HOME_CSC)
        """
        if "AP" not in self.files:
            raise PackageError("This package has no AP file, so it can't be flashed. Use the complete firmware .zip.")
        csc_key = "HOME_CSC" if keep_data else "CSC"
        if csc_key not in self.files:
            raise PackageError(
                "This package has no HOME_CSC file, so it can only be flashed with a factory reset."
                if keep_data else "This package has no CSC file, so a factory-reset flash is not possible.")
        out = [(c, self.files[c]) for c in ("BL", "AP", "CP") if c in self.files]
        out.append((csc_key, self.files[csc_key]))
        return out


def _as_source(src: Source | str) -> Source:
    return FileSource(src) if isinstance(src, str) else src


def split_md5_trailer(src: Source | str) -> tuple[int, str | None]:
    """Return (length of the tar payload, expected md5 or None) for a .tar.md5 file."""
    src = _as_source(src)
    if not src.name.lower().endswith(".md5"):
        return src.size, None
    with src.open() as f:
        f.seek(max(0, src.size - 1024))
        tail = f.read()
    m = _MD5_TRAILER.search(tail)
    if not m:
        raise PackageError(f"{src.name} isn't an official Samsung firmware file (it has no checksum). Use the .zip from the Updates page.")
    return src.size - (len(tail) - m.start()), m.group(1).decode().lower()


def verify_md5(src: Source | str, progress: ProgressFn | None = None,
               cancel: threading.Event | None = None) -> bool:
    src = _as_source(src)
    payload, expected = split_md5_trailer(src)
    if expected is None:
        return True
    h = hashlib.md5()
    done = 0
    with src.open() as f:
        while done < payload:
            if cancel is not None and cancel.is_set():
                raise PackageError("Cancelled")
            chunk = f.read(min(8 << 20, payload - done))
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, payload)
    return h.hexdigest() == expected


def tar_members(src: Source | str) -> list[tarfile.TarInfo]:
    with _as_source(src).open() as f, tarfile.open(fileobj=f, mode="r:") as t:
        return [m for m in t.getmembers() if m.isfile() and "/" not in m.name]
