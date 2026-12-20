"""Scoped Unity2017 native BC-to-RGBA32 promotion; no palette restriction.

The standard fixed native-format adapter remains separate. Streaming offsets
retain their original uint32 contract, with explicit overflow rejection.
SPDX-License-Identifier: GPL-3.0-only
"""

import re
import struct

from scriptneko.sdk import GameAssetError
from .serialized import Reader
from .texture import string
from .tina_native import UNITY, TinaLayout, TinaNativeRaw, TinaNativePhysical
from .somnium2_rgba_image import Somnium2LosslessRgbaImage, Fields
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_bundle import RgbaTextureBundle
from .rgba_promotion_storage import AppendUnityFSStorage


def fields(prefix, layout):
    reader = Reader(prefix, 0)
    name = string(reader)
    reader.take(4)
    reader.boolean()
    reader.align()
    width, height = reader.number("i"), reader.number("i")
    complete = reader.pos
    count = reader.number("i")
    native_format = reader.pos
    fmt, mips = reader.number("i"), reader.number("i")
    if (name, width, height, count, fmt, mips) != (
        layout.name,
        layout.width,
        layout.height,
        layout.byte_count,
        layout.native_format,
        layout.mip_count,
    ):
        raise GameAssetError("metadata", "Unity2017 Tina descriptor fields differ")
    return Fields(complete, native_format, layout.pixel_offset - 4)


class TinaRgbaImage(Somnium2LosslessRgbaImage):
    codec_id = "vn_unity_container:tina-lossless-rgba32"
    variant = "tina-unity2017-lossless-bc-rgba32-v1"
    unity_version = UNITY
    layout_type = TinaLayout
    raw_type = TinaNativeRaw
    field_positions = staticmethod(fields)


class TinaRgbaPhysical(TinaLayout, RgbaPhysicalPackage):
    codec_id = "vn_unity_container:tina-rgba-physical"
    unity_versions = (UNITY,)
    field_positions = staticmethod(fields)
    stream_fields = struct.Struct("<II")
    offset_format = "I"
    max_source = 0xFFFFFFFF
    max_group = 8 * 1024**3
    inline_tail = TinaNativePhysical.inline_tail

    @staticmethod
    def member_name(name, layout):
        # Native logical identities cannot depend on a format that promotion
        # intentionally changes; the standard palette route keeps its suffixes.
        return name


class TinaAppendStorage(AppendUnityFSStorage):
    qualified_unity_version = UNITY
    scope_formats = (6,)
    scope_flags = (0x43,)
    max_node = 0xFFFFFFFF
    max_total = 8 * 1024**3

    def inspect(self, source, config=None):
        index = super().inspect(source, config)
        nodes = self.nodes(index)
        if len(nodes) != 2:
            raise GameAssetError(
                "variant", "Tina requires its exact CAB/resS node pair"
            )
        cab, resource = nodes
        if (
            cab.state.flags != 4
            or resource.state.flags
            or not re.fullmatch(r"CAB-[0-9a-f]{32}", cab.name)
            or resource.name != cab.name + ".resS"
        ):
            raise GameAssetError(
                "variant", "Tina native resource node identity differs"
            )
        return index


class TinaRgbaBundle(RgbaTextureBundle):
    codec_id = "vn_unity_container:tina-rgba-raster-bundle"
    variant = "tina-unity2017-lossless-rgba-append-v1"
    storage_type = TinaAppendStorage
    writer_type = TinaRgbaPhysical
