# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock v17 Unity 5.6 / 2017.2 stored and streamed raw/BC textures."""

from dataclasses import replace
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from plugins.vn_unity_container.archive import _size
from plugins.vn_unity_container.exact_textures import (
    MAX_BYTES,
    MAX_PIXELS,
    level_size,
    describe as describe_55,
    ExactTextureCodec,
    family_of,
)
from plugins.vn_unity_container.mixed_package import MixedSerializedTexturePackageCodec
from plugins.vn_unity_container.serialized import (
    Reader,
    SerializedArchiveCodec,
    VARIANT as SERIALIZED_VARIANT,
)
from plugins.vn_unity_container.texture_package import Snapshot, TextureRecord
from plugins.vn_unity_container.texture import Layout, string

VERSIONS = {7: "5.6.7f1", 8: "2017.2.5f1"}
VARIANT = "stock-56-20172-v17-textures-v1"
ASSETS = {
    f"HigurashiEp0{chapter}_Data/{file}": (f"HigurashiEp0{chapter}_Data/{file}.resS",)
    if file.startswith("shared")
    else ()
    for chapter in VERSIONS
    for file in ("resources.assets", "sharedassets0.assets")
}
ASSET_VERSIONS = {name: VERSIONS[int(name[12])] for name in ASSETS}
IMAGE = {
    "raw": "vn_higurashi78_unity:raw",
    "bc1": "vn_higurashi78_unity:bc1",
    "bc3": "vn_higurashi78_unity:bc3",
}


def fail(code, msg):
    raise GameAssetError(code, msg)


def describe(prefix, version, size):
    if version == VERSIONS[7]:
        return replace(describe_55(prefix, "5.5.0f3", size), unity_version=version)
    if (
        version != VERSIONS[8]
        or not 1 <= len(prefix) <= min(73728, size)
        or size > MAX_BYTES
    ):
        fail("variant", "Expected a bounded exact 2017.2.5f1 texture")
    reader = Reader(prefix, 0)
    name = string(reader)
    width, height, total, fmt, mips = (reader.number("i") for _ in range(5))
    reader.boolean()
    reader.align()
    images, dimension = reader.number("i"), reader.number("i")
    reader.take(32)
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
        fail("geometry", "Unsupported stock Unity texture geometry")
    levels = [(max(1, width >> i), max(1, height >> i)) for i in range(mips)]
    if (
        sum(w * h for w, h in levels) > MAX_PIXELS
        or sum(level_size(w, h, fmt) for w, h in levels) != total
    ):
        fail("geometry", "Texture extent differs from its native mip layout")
    stream_offset, stream_path = 0, ""
    if inline:
        if inline != total or offset + inline + 12 != size:
            fail("bounds", "Unqualified inline Unity pixel extent")
    else:
        stream_offset, count = reader.number("I"), reader.number("I")
        stream_path = string(reader, 4096)
        if count != total or not stream_path:
            fail("bounds", "Unqualified streamed Unity pixel extent")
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


class StockTextures(MixedSerializedTexturePackageCodec):
    codec_id = "vn_higurashi78_unity:stock-textures"
    version = "1.0.0"

    def __init__(self, cancellation=None):
        self.serialized = SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        captured = dict(config)
        if (
            set(captured) != {"variant", "asset_file", "resource_files"}
            or captured["variant"] != VARIANT
        ):
            fail("config", "Select exact Ch.7 or 8 Unity texture files")
        selected = captured["asset_file"]
        if (
            type(selected) is not str
            or selected not in ASSETS
            or tuple(captured["resource_files"]) != ASSETS[selected]
        ):
            fail("config", "Select exact Ch.7 or 8 Unity texture sidecars")

    @staticmethod
    def serialized_config(config):
        return {
            "variant": SERIALIZED_VARIANT,
            "unity_version": ASSET_VERSIONS[config["asset_file"]],
        }

    def inspect(self, sources, config, *, context):
        self.inputs(sources, config, context)
        asset = config["asset_file"]
        stream = sources[asset]
        archive = self.serialized.inspect(stream, self.serialized_config(config))
        snapshots = tuple((n, *self.witness(sources[n])) for n in sorted(sources))
        exact = {PurePosixPath(n).name: n for n in ASSETS[asset]}
        sizes = {n: size for n, size, _ in snapshots}
        members = []
        for record in archive.members:
            if record.state.class_id != 28:
                continue
            start = archive.state.data_offset + record.state.relative_offset
            raw = self.serialized.read(stream, start, min(73728, record.size))
            layout = describe(raw, ASSET_VERSIONS[asset], record.size)
            payload, offset = asset, start + layout.pixel_offset
            prefix = layout.prefix
            if layout.stream_path:
                payload = exact.get(layout.stream_path)
                offset = layout.stream_offset
                if payload is None or offset + layout.byte_count > sizes[payload]:
                    fail("bounds", "5.5.3p3 streamed pixel range exceeds its sidecar")
                remain = record.size - layout.metadata_end
                if not 0 <= remain <= 7 or any(
                    self.serialized.read(stream, start + layout.metadata_end, remain)
                ):
                    fail(
                        "metadata",
                        "5.5.3p3 streamed pixel descriptor has opaque trailing bytes",
                    )
                prefix = prefix[:-4] + struct.pack("<I", layout.byte_count)
            elif any(self.serialized.read(stream, offset + layout.byte_count, 12)):
                fail(
                    "metadata",
                    "5.5.3p3 embedded pixel descriptor has opaque trailing bytes",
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
            fail("conflict", "Native 5.5.3p3 texture bytes changed during inspection")
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(archive, snapshots))


class StockImage(ExactTextureCodec):
    version = "1.0.0"

    def __init__(self, family, cancellation=None):
        super().__init__(cancellation)
        self.family = family
        self.codec_id = IMAGE[family]

    def validated_config(self, config):
        if (
            set(config) != {"variant", "unity_version"}
            or config["variant"] != VARIANT
            or config["unity_version"] not in VERSIONS.values()
        ):
            fail("config", "Select the exact stock 5.5.3p3 image layout")
        return config

    describe_texture = staticmethod(describe)
