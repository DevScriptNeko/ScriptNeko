# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock v15 5.4.1f1 stored and streamed raw/BC textures."""

from hashlib import sha256
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from plugins.vn_unity_container import v15_wire
from plugins.vn_unity_container.archive import _size
from plugins.vn_unity_container.exact_textures import (
    MAX_BYTES,
    MAX_PIXELS,
    ExactTextureCodec,
    family_of,
    level_size,
)
from plugins.vn_unity_container.mixed_package import MixedSerializedTexturePackageCodec
from plugins.vn_unity_container.serialized import (
    ObjectRecord,
    Reader,
    SerializedArchiveCodec,
)
from plugins.vn_unity_container.serialized_v15 import Snapshot as SerializedSnapshot
from plugins.vn_unity_container.texture import Layout, string
from plugins.vn_unity_container.texture_package import Snapshot, TextureRecord

VERSION = "5.4.1f1"
VARIANT = "stock-541f1-v15-textures-v1"
ROOT = "HigurashiEp04_Data"
ASSETS = {
    f"{ROOT}/resources.assets": (),
    f"{ROOT}/sharedassets0.assets": (f"{ROOT}/sharedassets0.assets.resS",),
}
SCFG = {"variant": VARIANT, "unity_version": VERSION}
IMAGE = {
    "raw": "vn_higurashi4_unity:raw",
    "bc1": "vn_higurashi4_unity:bc1",
    "bc3": "vn_higurashi4_unity:bc3",
}


def fail(code, msg):
    raise GameAssetError(code, msg)


def describe(prefix, version, size):
    if (
        version != VERSION
        or not 1 <= len(prefix) <= min(73728, size)
        or size > MAX_BYTES
    ):
        fail("variant", "Expected bounded 5.4.1f1 pixels")
    reader = Reader(prefix, 0)
    name = string(reader)
    width, height, total, fmt, mips = (reader.number("i") for _ in range(5))
    reader.boolean()
    reader.boolean()  # 5.4 has m_ReadAllowed before the existing alignment.
    reader.align()
    images, dimension = (reader.number("i") for _ in range(2))
    reader.take(24)
    inline = reader.count(MAX_BYTES)
    offset = reader.pos
    family_of(fmt)
    if (
        not 1 <= width <= 8192
        or not 1 <= height <= 8192
        or images != 1
        or dimension != 2
        or not 1 <= mips <= max(width, height).bit_length()
    ):
        fail("geometry", "Unqualified 5.4.1f1 texture geometry")
    levels = [(max(1, width >> i), max(1, height >> i)) for i in range(mips)]
    if (
        sum(w * h for w, h in levels) > MAX_PIXELS
        or sum(level_size(w, h, fmt) for w, h in levels) != total
    ):
        fail("geometry", "Texture extent differs from its native mip layout")
    stream_offset, stream_path = 0, ""
    if inline:
        if inline != total or offset + inline + 12 != size:
            fail("bounds", "Unqualified inline 5.4.1f1 pixel extent")
    else:
        stream_offset, count = reader.number("I"), reader.number("I")
        stream_path = string(reader, 4096)
        if count != total or not stream_path:
            fail("bounds", "Unqualified streamed 5.4.1f1 pixel extent")
    return Layout(
        version,
        name,
        width,
        height,
        fmt,
        mips,
        total,
        offset,
        stream_offset,
        stream_path,
        reader.pos,
        prefix[:offset],
    )


class V15StockArchive(SerializedArchiveCodec):
    codec_id = "vn_higurashi4_unity:stock-v15"

    @staticmethod
    def validate_config(config):
        if dict(config) != SCFG:
            fail("config", "Select the exact stock 5.4.1f1 asset layout")

    def inspect(self, source, config):
        self.validate_config(config)
        size = _size(source)
        if not 20 <= size <= 64 * 1024**2:
            fail("bounds", "5.4.1f1 serialized object file exceeds its budget")
        initial = self.read(source, 0, 20)
        metadata, declared, version, offset = struct.unpack_from(">4I", initial)
        if (
            version != 15
            or declared != size
            or initial[16:] != bytes(4)
            or not 0
            < metadata
            <= offset - 20
            <= min(v15_wire.MAX_PREFIX - 20, size - 20)
        ):
            fail("metadata", "5.4.1f1 serialized file header differs")
        prefix = self.read(source, 0, offset)
        try:
            facts = v15_wire.parse(
                prefix,
                {
                    "metadata_size": metadata,
                    "physical_bytes": size,
                    "data_offset": offset,
                },
            )
        except v15_wire.Refusal as error:
            raise GameAssetError(
                "metadata", "Unqualified stock v15 directory"
            ) from error
        if (
            facts["exact_unity_label"] != VERSION
            or facts["target"] != 5
            or facts["type_trees_enabled"]
        ):
            fail("metadata", "Unqualified stock v15 platform or label")
        native = tuple(
            ObjectRecord(r[0], r[1], r[2], r[3], r[4], r[5], r[8], r[9])
            for r in facts["all_numeric_object_rows"]
        )
        seal = sha256()
        for block in self.blocks(source, 0, size):
            seal.update(block)
        if _size(source) != size or self.read(source, 0, offset) != prefix:
            fail("conflict", "Native 5.4.1f1 file changed during inspection")
        state = SerializedSnapshot(
            size,
            15,
            VERSION,
            5,
            offset,
            20,
            prefix[20 : 20 + metadata],
            prefix,
            native,
            seal.hexdigest(),
        )
        members = tuple(
            ArchiveMember(f"object-{r.ordinal:06d}", self.name(r), r.size, r)
            for r in native
        )
        return ArchiveIndex(self.codec_id, members, state)


class StockTextures(MixedSerializedTexturePackageCodec):
    codec_id = "vn_higurashi4_unity:stock-textures"
    version = "1.0.0"

    def __init__(self, cancellation=None):
        self.serialized = V15StockArchive(cancellation)

    @staticmethod
    def validate_config(config):
        captured = dict(config)
        if (
            set(captured) != {"variant", "asset_file", "resource_files"}
            or captured["variant"] != VARIANT
        ):
            fail("config", "Select exact Ch.4 Unity texture files")
        selected = captured["asset_file"]
        if (
            type(selected) is not str
            or selected not in ASSETS
            or tuple(captured["resource_files"]) != ASSETS[selected]
        ):
            fail("config", "Select exact Ch.4 Unity texture sidecars")

    @staticmethod
    def serialized_config(config):
        return SCFG

    def inspect(self, sources, config, *, context):
        self.inputs(sources, config, context)
        asset = config["asset_file"]
        stream = sources[asset]
        archive = self.serialized.inspect(stream, SCFG)
        snapshots = tuple((n, *self.witness(sources[n])) for n in sorted(sources))
        exact = {PurePosixPath(n).name: n for n in ASSETS[asset]}
        sizes = {n: size for n, size, _ in snapshots}
        members = []
        for record in archive.members:
            if record.state.class_id != 28:
                continue
            start = archive.state.data_offset + record.state.relative_offset
            raw = self.serialized.read(stream, start, min(73728, record.size))
            layout = describe(raw, VERSION, record.size)
            payload, offset = asset, start + layout.pixel_offset
            prefix = layout.prefix
            if layout.stream_path:
                payload = exact.get(layout.stream_path)
                offset = layout.stream_offset
                if payload is None or offset + layout.byte_count > sizes[payload]:
                    fail("bounds", "5.4.1f1 streamed pixel range exceeds its sidecar")
                remain = record.size - layout.metadata_end
                if not 0 <= remain <= 7 or any(
                    self.serialized.read(stream, start + layout.metadata_end, remain)
                ):
                    fail(
                        "metadata",
                        "5.4.1f1 streamed pixel descriptor has opaque trailing bytes",
                    )
                prefix = prefix[:-4] + struct.pack("<I", layout.byte_count)
            elif any(self.serialized.read(stream, offset + layout.byte_count, 12)):
                fail(
                    "metadata",
                    "5.4.1f1 embedded pixel descriptor has opaque trailing bytes",
                )
            tail = bytes(12)
            family = family_of(layout.native_format)
            state = TextureRecord(record.key, layout, payload, offset, prefix, tail)
            members.append(
                ArchiveMember(
                    f"{family}/{record.key}",
                    f"{family}/{record.name}",
                    len(prefix) + layout.byte_count + len(tail),
                    state,
                )
            )
        if snapshots != tuple((n, *self.witness(sources[n])) for n in sorted(sources)):
            fail("conflict", "Native 5.4.1f1 texture bytes changed during inspection")
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(archive, snapshots))


class StockImage(ExactTextureCodec):
    version = "1.0.0"

    def __init__(self, family, cancellation=None):
        super().__init__(cancellation)
        self.family = family
        self.codec_id = IMAGE[family]

    def validated_config(self, config):
        if dict(config) != SCFG:
            fail("config", "Select the exact stock 5.4.1f1 image layout")
        return config

    describe_texture = staticmethod(describe)
