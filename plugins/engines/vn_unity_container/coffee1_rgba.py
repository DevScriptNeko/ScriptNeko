# SPDX-License-Identifier: GPL-3.0-only
"""Scoped Coffee Talk 2018 native LDR descriptor and exact RGBA32 promotion."""
import struct
from scriptneko.sdk import GameAssetError
from .texture import describe
from .letter_texture import LetterRawTexture, field_positions
from .somnium2_rgba_image import Somnium2LosslessRgbaImage
from .rgba_promotion_package import RgbaPhysicalPackage

UNITY = '2018.4.9f1'


def fail(code, message):
    raise GameAssetError(code, message)


class Coffee1Layout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            fail('variant', 'Select the reviewed Coffee Talk Unity2018.4.9 layout')
        layout = describe(prefix, unity_version, size, allow_blocks=True, allow_streaming_mipmaps=True)
        if layout.native_format not in (1, 3, 4, 10, 12):
            fail('variant', 'Only reviewed Coffee Talk raw and BC1/BC3 families are admitted')
        return layout


class Coffee1Raw(Coffee1Layout, LetterRawTexture):
    codec_id = 'vn_unity_container:private-coffee1-raw'
    variant = 'coffee1-unity2018-native-raw-views-v1'


class Coffee1RgbaImage(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:coffee1-lossless-rgba32'
    variant = 'coffee1-unity2018-lossless-bc-rgba32-v1'
    unity_version = UNITY
    layout_type = Coffee1Layout
    raw_type = Coffee1Raw
    field_positions = staticmethod(field_positions)


class Coffee1Physical(Coffee1Layout, RgbaPhysicalPackage):
    codec_id = 'vn_unity_container:private-coffee1-rgba-physical'
    unity_versions = (UNITY,)
    field_positions = staticmethod(field_positions)
    stream_fields = struct.Struct('<II')
    max_source = 0xffffffff

    def inline_tail(self, source, offset, count):
        if count not in (0, 1, 2, 3, 12, 13, 14, 15):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail
