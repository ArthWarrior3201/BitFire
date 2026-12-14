"""Samsung PIT (Partition Information Table) parser."""

from __future__ import annotations

import struct
from dataclasses import dataclass

PIT_MAGIC = 0x12349876
_HEADER = struct.Struct("<ii8s8si")
_ENTRY = struct.Struct("<9i32s32s32s")


@dataclass
class PitEntry:
    binary_type: int      # 0 = AP (phone), 1 = CP (modem)
    device_type: int
    partition_id: int
    attributes: int
    update_attributes: int
    block_size: int
    block_count: int
    file_offset: int
    file_size: int
    partition: str
    filename: str
    delta_name: str


def _s(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("ascii", "replace")


def parse_pit(data: bytes) -> list[PitEntry]:
    if len(data) < _HEADER.size:
        raise ValueError("PIT too short")
    magic, count, _unk, _project, _res = _HEADER.unpack_from(data, 0)
    if magic != PIT_MAGIC:
        raise ValueError("Not a PIT (bad magic)")
    entries = []
    off = _HEADER.size
    for _ in range(count):
        if off + _ENTRY.size > len(data):
            break
        v = _ENTRY.unpack_from(data, off)
        entries.append(PitEntry(*v[:9], _s(v[9]), _s(v[10]), _s(v[11])))
        off += _ENTRY.size
    return entries


def build_pit(entries: list[PitEntry], project: str = "BITFIRE") -> bytes:
    """Build a PIT blob (used by the tests)."""
    out = _HEADER.pack(PIT_MAGIC, len(entries), b"COM_TAR2", project.encode()[:8], 0)
    for e in entries:
        out += _ENTRY.pack(e.binary_type, e.device_type, e.partition_id, e.attributes,
                           e.update_attributes, e.block_size, e.block_count, e.file_offset,
                           e.file_size, e.partition.encode(), e.filename.encode(), e.delta_name.encode())
    return out


def find_entry(entries: list[PitEntry], member_name: str) -> PitEntry | None:
    """Match a tar member (``boot.img.lz4``) to its PIT entry (``boot.img`` or ``boot.img.lz4``)."""
    plain = member_name[:-4] if member_name.endswith(".lz4") else member_name
    for e in entries:
        if e.filename and e.filename in (member_name, plain):
            return e
    return None
