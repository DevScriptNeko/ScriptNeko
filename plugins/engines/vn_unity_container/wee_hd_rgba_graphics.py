# SPDX-License-Identifier: GPL-3.0-only
"""Exact WEE HD 2018 fields for private RGBA32 promotion on Windows."""
from struct import Struct

from scriptneko.sdk import GameAssetError

from . import native_crunch
from .coffee2_rgba import Coffee2Physical
from .letter_texture import field_positions
from .naninovel_texture import NaninovelBlockTexture
from .serialized import Reader
from .somnium2_rgba_image import Somnium2LosslessRgbaImage, promoted_header
from .texture import Layout, describe, string
from .texture_bc3 import decode_bc3_rgba


UNITY = '2018.4.36f1'


def reject(message):
    raise GameAssetError('variant', message)


class WeeRgbaLayout:
    unity_version = UNITY

    @staticmethod
    def describe_texture(prefix, unity, size):
        if unity != UNITY:
            reject('The WEE HD writer requires exactly Unity 2018.4.36f1')
        reader = Reader(prefix, 0)
        name = string(reader)
        reader.take(4)
        reader.boolean()
        reader.align()
        width, height, count, form, mips = (reader.number('i') for _ in range(5))
        if form != 29:
            return describe(prefix, unity, size, allow_blocks=True, allow_bc7=True)
        reader.boolean()
        if reader.boolean():
            reject('The WEE HD Crunch layout has no streaming mipmaps')
        reader.align()
        reader.take(4)
        images, dimension = reader.number('i'), reader.number('i')
        reader.take(32)
        inline = reader.number('i')
        pixels = reader.pos
        if (width, height, mips, images, dimension) != (2560, 1440, 1, 1, 2) or not 64 <= count < 1024**2:
            reject('Select one of the three known WEE HD Crunch geometries')
        offset, path = 0, ''
        if inline:
            if inline != count or size != pixels + count:
                reject('Unexpected inline Crunch geometry')
        else:
            offset, extent = reader.number('I'), reader.number('I')
            path = string(reader, 4096)
            if extent != count or path != 'resources.assets.resS' or not 0 <= size - reader.pos <= 7:
                reject('Unexpected WEE HD Crunch stream path or extent')
        return Layout(UNITY, name, width, height, form, mips, count, pixels, offset, path, reader.pos, prefix[:pixels])


class WeeRgbaRaw(WeeRgbaLayout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:private-wee-hd-raw-view'
    variant = 'wee-hd-rgba32-native-view-v1'
    family = 'raw'

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 12) or any(tail):
            reject('Unknown WEE HD native RGBA32 tail')


class WeeRgbaImage(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:wee-hd-lossless-rgba32'
    variant = 'wee-hd-unity2018-native-rgba32-optin-v1'
    unity_version = UNITY
    layout_type = WeeRgbaLayout
    raw_type = WeeRgbaRaw
    field_positions = staticmethod(field_positions)

    def carrier(self, original):
        if type(original) is not bytes or not 1 <= len(original) <= 128 * 1024**2:
            reject('Expected a bounded WEE HD native texture')
        layout = self.layout_type.describe_texture(original[:73728], UNITY, len(original))
        if layout.native_format != 29:
            return super().carrier(original)
        if layout.stream_path:
            reject('WEE HD Crunch edits require the package projection')
        tail = original[layout.pixel_offset + layout.byte_count:]
        self.raw.validate_tail(tail)
        info, levels = native_crunch.unpack(original[layout.pixel_offset:layout.pixel_offset + layout.byte_count])
        if (info.width, info.height, info.levels, info.native_format) != (layout.width, layout.height, 1, 29):
            reject('Unexpected WEE HD Crunch metadata')
        header, count, _ = promoted_header(layout.prefix, layout, field_positions=self.field_positions)
        pixels = decode_bc3_rgba(levels[0], layout.width, layout.height, cancellation=self.cancellation)
        if len(pixels) != count:
            reject('Unexpected WEE HD opaque Crunch mip extent')
        return header + pixels + tail, 29


class WeeRgbaPhysical(WeeRgbaLayout, Coffee2Physical):
    codec_id = 'vn_unity_container:private-wee-hd-rgba32-physical'
    unity_versions = (UNITY,)
    field_positions = staticmethod(field_positions)
    stream_fields = Struct('<II')

    @staticmethod
    def member_name(name, layout):
        return name

    def inline_tail(self, source, start, extent):
        if extent not in (0, 12):
            return None
        data = self.serialized.read(source, start, extent)
        return data if not any(data) else None
