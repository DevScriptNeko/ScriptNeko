"""Bounded Exi_KP native transport; native root-slash names remain byte exact."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import struct


@dataclass(frozen=True)
class Entry:
    ordinal: int
    native_name: str
    projected_name: str
    offset: int
    size: int


def inspect(path: Path) -> list[Entry]:
    size = path.stat().st_size
    with path.open("rb") as f:
        header = f.read(24)
        if header[:20] != b"Filename" + b" " * 12:
            raise ValueError("not a Filename archive")
        name_end = struct.unpack_from("<I", header, 20)[0]
        pack = (name_end + 7) & ~7
        f.seek(pack)
        ph = f.read(28)
        if ph[:20] != b"Pack" + b" " * 16:
            raise ValueError("not a Pack directory")
        pack_size, count = struct.unpack_from("<II", ph, 20)
        base = (pack + pack_size + 7) & ~7
        if pack_size != 28 + 8 * count or not (24 + 4 * count <= name_end <= pack < base <= size):
            raise ValueError("bad native directory bounds")
        out = []
        spans = []
        for i in range(count):
            f.seek(24 + i * 4)
            pointer = 24 + struct.unpack("<I", f.read(4))[0]
            if not 24 + 4 * count <= pointer < name_end:
                raise ValueError("bad name pointer")
            f.seek(pointer)
            raw = f.read(name_end - pointer).split(b"\0", 1)[0]
            name = raw.decode("utf-8")
            if name.startswith("\\") and name.count("\\") == 1 and "/" not in name and ".." not in name:
                projected = f"__native_root__/member-{i:06d}/{name[1:]}"
            elif not name.startswith(("/", "\\")) and "/" not in name and "\\" not in name and ".." not in name:
                projected = name
            else:
                raise ValueError("unprojectable native name")
            f.seek(pack + 28 + i * 8)
            offset, length = struct.unpack("<II", f.read(8))
            if offset < base or length > 256 * 1024 * 1024 or offset + length > size:
                raise ValueError("bad member extent")
            out.append(Entry(i, name, projected, offset, length))
            spans.append((offset, offset + length))
        if len({x.projected_name.casefold() for x in out}) != len(out):
            raise ValueError("host path collision")
        if any(a[1] > b[0] for a, b in zip(sorted(spans), sorted(spans)[1:])):
            raise ValueError("overlapping members")
        return out


def read(path: Path, entry: Entry) -> bytes:
    with path.open("rb") as f:
        f.seek(entry.offset)
        data = f.read(entry.size)
    if len(data) != entry.size:
        raise ValueError("short member")
    return data


def tex_header(data: bytes) -> tuple[int, int]:
    if len(data) < 16:
        raise ValueError("short TEX")
    flag, kind, byte_count, width, height = struct.unpack_from("<IIIHH", data)
    if flag != 0x4000 or kind != 0x08100000 or not width or not height:
        raise ValueError("unsupported TEX variant")
    if byte_count != width * height * 4 or len(data) != 16 + byte_count:
        raise ValueError("bad BGRA geometry")
    return width, height


def rebuild(source: Path, dest: Path, replacements: dict[int, bytes]) -> None:
    entries = inspect(source)
    if source.resolve() == dest.resolve() or dest.exists():
        raise ValueError("destination must be a new, separate file")
    if not set(replacements) <= {x.ordinal for x in entries}:
        raise ValueError("unknown ordinal")
    for ordinal, data in replacements.items():
        if ordinal != 21:
            tex_header(data)
        if len(data) > 256 * 1024 * 1024:
            raise ValueError("replacement too large")
    with source.open("rb") as src, dest.open("xb") as dst:
        pack = (struct.unpack_from("<I", src.read(24), 20)[0] + 7) & ~7
        src.seek(0)
        metadata = bytearray(src.read(entries[0].offset))
        for i, entry in enumerate(entries):
            if i in replacements:
                continue
            if entry.offset != entries[0].offset + sum(x.size for x in entries[:i]):
                raise ValueError("noncontiguous source needs streaming copier")
        dst.write(metadata)
        src.seek(len(metadata))
        while block := src.read(1 << 20):
            dst.write(block)
        for i, data in sorted(replacements.items()):
            while dst.tell() & 7:
                dst.write(b"\0")
            offset = dst.tell()
            dst.write(data)
            struct.pack_into("<II", metadata, pack + 28 + 8 * i, offset, len(data))
        dst.seek(0)
        dst.write(metadata)
    fresh = inspect(dest)
    if len(fresh) != len(entries) or [x.native_name for x in fresh] != [x.native_name for x in entries]:
        raise ValueError("rebuilt native directory differs")
