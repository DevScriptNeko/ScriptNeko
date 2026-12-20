# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock v17 5.5.3p3 stored and streamed raw/BC textures."""

from dataclasses import replace
from pathlib import PurePosixPath
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from plugins.vn_unity_container.archive import _size
from plugins.vn_unity_container.exact_textures import (
    MAX_BYTES,
    describe as describe_55,
    ExactTextureCodec,
    family_of,
)
from plugins.vn_unity_container.mixed_package import MixedSerializedTexturePackageCodec
from plugins.vn_unity_container.serialized import (
    SerializedArchiveCodec,
    VARIANT as SERIALIZED_VARIANT,
)
from plugins.vn_unity_container.texture_package import Snapshot, TextureRecord

VERSION = "5.5.3p3"
VARIANT = "stock-553p3-v17-textures-v1"
ASSETS = {
    f"HigurashiEp0{chapter}_Data/{file}": (f"HigurashiEp0{chapter}_Data/{file}.resS",)
    if file.startswith("shared")
    else ()
    for chapter in (5, 6)
    for file in ("resources.assets", "sharedassets0.assets")
}
SCFG = {"variant": VARIANT, "unity_version": VERSION}
IMAGE = {
    "raw": "vn_higurashi56_unity:raw",
    "bc1": "vn_higurashi56_unity:bc1",
    "bc3": "vn_higurashi56_unity:bc3",
}


def fail(code, msg):
    raise GameAssetError(code, msg)


def describe(prefix, version, size):
    if version != VERSION:
        fail("variant", "Expected the exact stock 5.5.3p3 player label")
    return replace(describe_55(prefix, "5.5.0f3", size), unity_version=VERSION)


class StockTextures(MixedSerializedTexturePackageCodec):
    codec_id = "vn_higurashi56_unity:stock-textures"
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
        return {"variant": SERIALIZED_VARIANT, "unity_version": VERSION}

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
            layout = describe(raw, VERSION, record.size)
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
        if dict(config) != SCFG:
            fail("config", "Select the exact stock 5.5.3p3 image layout")
        return config

    describe_texture = staticmethod(describe)
