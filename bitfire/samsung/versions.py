"""Samsung firmware version strings: parsing, ordering and the public update index.

A Samsung build number such as ``S928BXXU3AXK1`` ends in six meaningful characters:

    U   update type (U = feature update, S = security update, ...)
    3   bootloader / binary revision ("bit") - the phone refuses anything lower
    A   major-release counter
    X   year  (A = 2001 ... R = 2018, X = 2024, Y = 2025, Z = 2026)
    K   month (A = January ... L = December)
    1   build number within the month (1-9, then A-Z)

BitFire only offers firmware that is strictly newer than what is on the phone and whose
bootloader revision is not lower, so a downgrade is never offered.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import requests

BASE36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
VERSION_XML_URL = "https://fota-cloud-dn.ospserver.net/firmware/{csc}/{model}/version.xml"
USER_AGENT = "Kies2.0_FUS"

# Rough Android -> One UI mapping, for display only.
ONE_UI = {"9": "1.x", "10": "2.x", "11": "3.x", "12": "4.x", "13": "5.x", "14": "6.x",
          "15": "7", "16": "8.x", "17": "9.x"}

_BUILD_RE = re.compile(r"^[A-Z0-9]{4,}[A-Z]([0-9A-Z])([A-Z])([A-Z])([A-L])([0-9A-Z])$")


class VersionError(ValueError):
    pass


def normalize_model(model: str) -> str:
    """``sm s928b`` / ``s928b`` / ``SM_S928B`` / ``SM-S928B/DS`` -> ``SM-S928B``."""
    # About phone shows e.g. "SM-S928B/DS" (dual SIM): Samsung's servers only know "SM-S928B".
    m = model.strip().upper().split("/")[0].split("(")[0].strip()
    m = re.sub(r"[\s_]+", "-", m)
    m = re.sub(r"-+", "-", m)
    if not m:
        raise VersionError("Enter a model number, e.g. SM-S928B")
    if not m.startswith("SM-") and re.match(r"^SM[A-Z]", m):
        m = "SM-" + m[2:]
    elif not m.startswith(("SM-", "GT-", "SCH-", "SGH-", "SHV-", "SC-", "SCV")):
        m = "SM-" + m
    return m


@dataclass(frozen=True, order=False)
class BuildVersion:
    """One build string, e.g. the PDA/AP part ``S928BXXU3AXK1``."""

    raw: str
    update_type: str
    bootloader: int
    major: int
    year: int
    month: int
    build: int

    @classmethod
    def parse(cls, text: str) -> "BuildVersion":
        raw = text.strip().upper()
        m = _BUILD_RE.match(raw)
        if not m:
            raise VersionError(f"'{text}' doesn't look like a Samsung build number. Find it under Settings › About phone › Software information › Build number (e.g. S928BXXU3AXK1), or click Detect phone.")
        bl, major, year, month, build = m.groups()
        return cls(
            raw=raw,
            update_type=raw[-6],
            bootloader=BASE36.index(bl),
            major=ord(major) - ord("A"),
            year=2001 + ord(year) - ord("A"),
            month=ord(month) - ord("A") + 1,
            build=BASE36.index(build),
        )

    @property
    def sort_key(self) -> tuple[int, int, int, int, int]:
        return (self.bootloader, self.year, self.month, self.build, self.major)

    def is_newer_than(self, other: "BuildVersion") -> bool:
        if self.bootloader < other.bootloader:
            return False  # would be a downgrade; the bootloader would reject it anyway
        return self.sort_key > other.sort_key

    @property
    def date_label(self) -> str:
        return f"{self.year}-{self.month:02d}"


@dataclass(frozen=True)
class FirmwareVersion:
    """Full four-part version as used by FUS: ``PDA/CSC/MODEM/BOOTLOADER``."""

    pda: str
    csc: str
    modem: str
    bootloader: str

    @classmethod
    def parse(cls, text: str) -> "FirmwareVersion":
        parts = [p.strip().upper() for p in text.strip().split("/")]
        if len(parts) == 1:
            # Only a build number was entered: assume all components share it.
            parts = [parts[0], "", "", ""]
        while len(parts) < 4:
            parts.append("")
        pda = parts[0]
        if not pda:
            raise VersionError("Enter the installed firmware build number, or click Detect phone.")
        modem = parts[2] or pda
        bl = parts[3] or pda
        return cls(pda=pda, csc=parts[1], modem=modem, bootloader=bl)

    def __str__(self) -> str:
        return f"{self.pda}/{self.csc}/{self.modem}/{self.bootloader}"

    @property
    def build(self) -> BuildVersion:
        return BuildVersion.parse(self.pda)


@dataclass
class UpdateCandidate:
    version: FirmwareVersion
    is_latest: bool = False
    android: str | None = None
    size_bytes: int | None = None
    available: bool | None = None  # None = not checked yet
    note: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def os_label(self) -> str:
        if not self.android:
            return ""
        ui = ONE_UI.get(self.android)
        return f"Android {self.android}" + (f" (One UI {ui})" if ui else "")


def parse_version_xml(xml_text: str) -> tuple[FirmwareVersion | None, str | None, list[FirmwareVersion]]:
    """Return (latest, latest android version, every known version) from a version.xml."""
    root = ET.fromstring(xml_text)
    latest_el = root.find("./firmware/version/latest")
    latest = None
    android = None
    if latest_el is not None and latest_el.text:
        latest = FirmwareVersion.parse(latest_el.text)
        android = latest_el.get("o") or None
    history: list[FirmwareVersion] = []
    for v in root.findall("./firmware/version/upgrade/value"):
        if v.text:
            try:
                history.append(FirmwareVersion.parse(v.text))
            except VersionError:
                continue
    return latest, android, history


def fetch_version_xml(model: str, csc: str, timeout: float = 15) -> str:
    url = VERSION_XML_URL.format(csc=csc.upper(), model=normalize_model(model))
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    if r.status_code in (403, 404):
        raise VersionError(f"Samsung has no firmware for {normalize_model(model)} in region {csc.upper()}. Check the model "
                           "number and CSC region (click Detect phone to fill them in automatically).")
    r.raise_for_status()
    return r.text


def list_upgrades(current: FirmwareVersion | str, xml_text: str) -> list[UpdateCandidate]:
    """All versions newer than ``current`` (never older, never a lower bootloader), newest first."""
    if isinstance(current, str):
        current = FirmwareVersion.parse(current)
    cur = current.build
    latest, android, history = parse_version_xml(xml_text)
    seen: dict[str, UpdateCandidate] = {}
    for v in ([latest] if latest else []) + history:
        try:
            b = v.build
        except VersionError:
            continue
        if not b.is_newer_than(cur) or b.raw in seen:
            continue
        is_latest = latest is not None and v.pda == latest.pda
        seen[b.raw] = UpdateCandidate(version=v, is_latest=is_latest,
                                      android=android if is_latest else None)
    return sorted(seen.values(), key=lambda c: c.version.build.sort_key, reverse=True)
