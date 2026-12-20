# SPDX-License-Identifier: GPL-3.0-only
"""Explicit Unity2019.3.6 native LDR layout; uint32 StreamingInfo extents.

BC1/BC3 edits promote to exact RGBA32 while preserving mip geometry and flags.
Public use requires the separate exact reviewed local loader package.
"""
import struct
from scriptneko.sdk import GameAssetError
from .serialized import Reader
from .texture import describe, string
from .naninovel_texture import NaninovelBlockTexture
from .somnium2_rgba_image import Somnium2LosslessRgbaImage, Fields
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_bundle import RgbaTextureBundle
from .rgba_promotion_storage import AppendUnityFSStorage

UNITY = '2019.3.6f1'


def fail(code, message):
    raise GameAssetError(code, message)


class LetterTextureLayout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            fail('variant', 'Select the qualified Letter Unity2019.3.6 texture layout')
        layout = describe(prefix, unity_version, size, allow_blocks=True, allow_streaming_mipmaps=True)
        if layout.native_format not in (3, 4, 10, 12):
            fail('variant', 'Only the reviewed Letter RGB24/RGBA32/BC1/BC3 families are qualified')
        return layout


def field_positions(prefix, layout):
    reader = Reader(prefix, 0)
    name = string(reader)
    reader.take(4)
    reader.boolean()
    reader.align()
    width, height = reader.number('i'), reader.number('i')
    complete = reader.pos
    count = reader.number('i')
    native_format = reader.pos
    fmt, mips = reader.number('i'), reader.number('i')
    if (name, width, height, count, fmt, mips) != (layout.name, layout.width, layout.height, layout.byte_count, layout.native_format, layout.mip_count):
        fail('metadata', 'Unity2019 named fields differ from the verified native layout')
    return Fields(complete, native_format, layout.pixel_offset - 4)


class LetterRawTexture(LetterTextureLayout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:private-letter-raw'
    variant = 'letter-unity2019-raw-inline-private-v1'
    family = 'raw'

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 1, 2, 3, 12, 13, 14, 15) or any(tail):
            fail('variant', 'Preserve the qualified zero-padding/empty uint32 StreamingInfo tail')


class LetterRgbaImage(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:letter-lossless-rgba32'
    variant = 'letter-unity2019-lossless-bc-rgba32-v1'
    unity_version = UNITY
    layout_type = LetterTextureLayout
    raw_type = LetterRawTexture
    field_positions = staticmethod(field_positions)


class LetterPhysicalTextures(LetterTextureLayout, RgbaPhysicalPackage):
    codec_id = 'vn_unity_container:private-letter-rgba-physical'
    unity_versions = (UNITY,)
    field_positions = staticmethod(field_positions)
    stream_fields = struct.Struct('<II')
    max_source = 0xffffffff

    def inline_tail(self, source, offset, count):
        if count not in (0, 1, 2, 3, 12, 13, 14, 15):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class LetterAppendStorage(AppendUnityFSStorage):
    qualified_unity_version = UNITY
    scope_formats = (6,)
    scope_flags = (0x43,)
    max_node = 512 * 1024**2


class LetterTextureBundle(RgbaTextureBundle):
    codec_id = 'vn_unity_container:private-letter-rgba-bundle'
    variant = 'letter-unity2019-rgba-append-private-v1'
    storage_type = LetterAppendStorage
    writer_type = LetterPhysicalTextures
