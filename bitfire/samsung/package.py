"""Samsung firmware packages: BL / AP / CP / CSC / HOME_CSC ``.tar.md5`` files.

* ``CSC_*``      - normal CSC: flashing it **wipes the phone** (factory reset).
* ``HOME_CSC_*`` - "home" CSC: updates the OS and **keeps apps and data**.
"""

from __future__ import annotations

import hashlib
import os
import re
import tarfile
import threading
import zipfile
from dataclasses import dataclass, field
from typing import Callable

ProgressFn = Callable[[int, int], None]

COMPONENT_ORDER = ("BL", "AP", "CP", "CSC")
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


@dataclass
class FirmwarePackage:
    files: dict[str, str] = field(default_factory=dict)  # component -> path

    @classmethod
    def from_folder(cls, folder: str) -> "FirmwarePackage":
        pkg = cls()
        for name in sorted(os.listdir(folder)):
            comp = component_of(name)
            if comp:
                pkg.files[comp] = os.path.join(folder, name)
        return pkg

    @classmethod
    def from_files(cls, paths: list[str]) -> "FirmwarePackage":
        pkg = cls()
        for p in paths:
            comp = component_of(p)
            if not comp:
                raise PackageError(f"{os.path.basename(p)} is not a BL/AP/CP/CSC/HOME_CSC firmware file")
            pkg.files[comp] = p
        return pkg

    @property
    def ap_build(self) -> str | None:
        ap = self.files.get("AP")
        return build_in_filename(ap) if ap else None

    def plan(self, keep_data: bool) -> list[tuple[str, str]]:
        """Ordered (component, path) list to flash. Uses HOME_CSC when keeping data."""
        missing = [c for c in ("BL", "AP", "CP") if c not in self.files]
        if "AP" in missing:
            raise PackageError("An AP file is required.")
        csc_key = "HOME_CSC" if keep_data else "CSC"
        if csc_key not in self.files:
            raise PackageError(
                "Keep-data mode needs the HOME_CSC file." if keep_data
                else "Erase-data mode needs the CSC file (not HOME_CSC).")
        out = [(c, self.files[c]) for c in ("BL", "AP", "CP") if c in self.files]
        out.append((csc_key, self.files[csc_key]))
        return out


def split_md5_trailer(path: str) -> tuple[int, str | None]:
    """Return (length of the tar payload, expected md5 or None) for a .tar.md5 file."""
    size = os.path.getsize(path)
    if not path.lower().endswith(".md5"):
        return size, None
    with open(path, "rb") as f:
        f.seek(max(0, size - 1024))
        tail = f.read()
    m = _MD5_TRAILER.search(tail)
    if not m:
        raise PackageError(f"{os.path.basename(path)} has no MD5 trailer - it is not an official package")
    return size - (len(tail) - m.start()), m.group(1).decode().lower()


def verify_md5(path: str, progress: ProgressFn | None = None,
               cancel: threading.Event | None = None) -> bool:
    payload, expected = split_md5_trailer(path)
    if expected is None:
        return True
    h = hashlib.md5()
    done = 0
    with open(path, "rb") as f:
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


def tar_members(path: str) -> list[tarfile.TarInfo]:
    with tarfile.open(path, "r:") as t:
        return [m for m in t.getmembers() if m.isfile() and "/" not in m.name]


def extract_firmware_zip(zip_path: str, out_dir: str, progress: ProgressFn | None = None,
                         cancel: threading.Event | None = None) -> str:
    """Extract the decrypted firmware zip (flat list of *.tar.md5) into ``out_dir``."""
    os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        total = sum(m.file_size for m in members)
        done = 0
        for m in members:
            name = os.path.basename(m.filename)
            if not name or name.startswith("."):
                continue
            target = os.path.join(out_dir, name)
            with z.open(m) as src, open(target, "wb") as dst:
                while chunk := src.read(8 << 20):
                    if cancel is not None and cancel.is_set():
                        raise PackageError("Cancelled")
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
    return out_dir
