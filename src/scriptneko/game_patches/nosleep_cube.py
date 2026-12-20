# SPDX-License-Identifier: GPL-3.0-only
"""Isolated exact Unity 6000.0.31f1 class-89 projection with canonical DDS transport."""

from plugins.vn_unity_container.nosleep_hdr import (
    Carrier,
    NodeStream,
    RangeReader,
    Patch,
    samples,
    accept_samples,
    require,
    BC6H_UF16,
    UNITY,
)
from plugins.vn_unity_container.serialized import (
    Reader,
    SerializedArchiveCodec,
    VARIANT,
)
from plugins.vn_unity_container.texture import string
from scriptneko.sdk import GameAssetError
from dataclasses import dataclass
from hashlib import sha256
from struct import pack
from io import BytesIO

GEOMETRY = {(24, 128, 8), (10, 256, 9), (24, 32, 6), (12, 1024, 1), (10, 2048, 1)}
DXGI = {24: BC6H_UF16, 10: 71, 12: 77}


@dataclass(frozen=True)
class Surface:
    offset: int
    fmt: int
    edge: int
    levels: int
    meta: str
    space: int

    @property
    def block(self):
        return 8 if self.fmt == 10 else 16

    @property
    def spans(self):
        return tuple(
            ((max(1, self.edge >> i) + 3) // 4) ** 2 * self.block
            for i in range(self.levels)
        )

    @property
    def size(self):
        return 6 * sum(self.spans)

    def header(self):
        flags = 0x81007 | (0x20000 if self.levels > 1 else 0)
        caps = 0x1008 | (0x400000 if self.levels > 1 else 0)
        return b"DDS " + pack(
            "<36I",
            124,
            flags,
            self.edge,
            self.edge,
            self.spans[0],
            0,
            self.levels,
            *([0] * 11),
            32,
            4,
            int.from_bytes(b"DX10", "little"),
            0,
            0,
            0,
            0,
            0,
            caps,
            0xFE00,
            0,
            0,
            0,
            DXGI[self.fmt],
            3,
            4,
            1,
            0,
        )

    def export(self, reader, check):
        return self.header() + samples(reader, self.offset, self.size, check)

    def import_payload(self, original, dds, check):
        require(
            type(dds) is bytes
            and len(dds) == 148 + self.size
            and dds[:148] == self.header(),
            "Cube dimensions, faces, mip chain or format changed",
        )
        pixels = dds[148:]
        if self.fmt == 24:
            accept_samples(original, pixels, BC6H_UF16, check)
        return pixels


def describe(raw, owner, nodes):
    r = Reader(raw, 0)
    string(r)
    r.boolean()
    r.align()
    width, height, size, stripped, fmt, levels = (r.number("i") for _ in range(6))
    require(
        (fmt, width, levels) in GEOMETRY and width == height and stripped == 0,
        "Unsupported cube geometry",
    )
    r.boolean()
    require(not r.boolean(), "Preprocessed platform cube")
    r.boolean()
    r.align()
    require(not string(r), "Mipmap group")
    r.boolean()
    r.align()
    r.take(4)
    require(r.number("i") == 6 and r.number("i") == 2, "Expected six faces")
    r.take(28)
    space = r.number("i")
    require(space in (0, 1) and not r.count(65536), "Unsupported platform data")
    r.align()
    require(not r.count(128 * 1024**2), "Expected a streamed cube")
    offset = r.number("Q")
    length = r.number("I")
    path = string(r, 4096)
    count = r.count(6)
    require(
        count == 6 and r.take(count * 12) == bytes(72) and r.pos == len(raw),
        "External face dependencies",
    )
    prefix = owner.split(".", 1)[0]
    require(
        path == "archive:/" + prefix + "/" + owner + ".resS", "Unexpected stream alias"
    )
    slots = [
        n for n in nodes if n.name == (owner + ".resS").encode("ascii") and n.flags == 0
    ]
    require(len(slots) == 1 and offset + length <= slots[0].size, "Unbounded stream")
    surface = Surface(
        slots[0].offset + offset, fmt, width, levels, sha256(raw).hexdigest(), space
    )
    require(length == surface.size and size * 6 == length, "Inconsistent mip extent")
    return surface


def slots(stream, carrier, check):
    idx = carrier.inspect(stream)
    reader = RangeReader(stream, carrier, idx)
    parser = SerializedArchiveCodec()
    result = {}
    for node in idx.state.nodes:
        check()
        if node.flags != 4:
            continue
        name = node.name.decode("ascii")
        native = NodeStream(reader, node)
        archive = parser.inspect(native, {"variant": VARIANT, "unity_version": UNITY})
        for item in archive.members:
            if item.state.class_id != 89:
                continue
            require(0 < item.size <= 8192, "Unexpected class-89 metadata size")
            at = archive.state.data_offset + item.state.relative_offset
            raw = parser.read(native, at, item.size)
            key = name, item.state.path_id
            require(key not in result, "Ambiguous cube")
            result[key] = describe(raw, name, idx.state.nodes)
    order = sorted(result.values(), key=lambda x: x.offset)
    require(
        0 < len(order) <= 64
        and all(a.offset + a.size <= b.offset for a, b in zip(order, order[1:])),
        "Missing or overlapping cubes",
    )
    return idx, reader, result


def merge(stream, out, edits, check):
    require(
        stream is not out and out.seek(0, 2) == 0,
        "Expected empty independent destination",
    )
    carrier = Carrier()
    idx, reader, found = slots(stream, carrier, check)
    require(edits.keys() <= found.keys(), "Unknown cube object")
    patches = []
    for key, dds in edits.items():
        check()
        slot = found[key]
        original = samples(reader, slot.offset, slot.size, check)
        modified = slot.import_payload(original, dds, check)
        if original != modified:
            patches.append(
                Patch(slot.offset, slot.offset + slot.size, BytesIO(modified), 0)
            )
    carrier.rebuild_blocks(
        stream, idx.state, tuple(sorted(patches, key=lambda t: t.start)), out
    )
    out.seek(0)
    fresh, reader, after = slots(out, carrier, check)
    require(idx.state.nodes == fresh.state.nodes and after == found, "Metadata changed")
    for key, dds in edits.items():
        require(
            after[key].export(reader, check) == dds, "Native cube verification failed"
        )
    return len(patches)
