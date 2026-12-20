# SPDX-License-Identifier: GPL-3.0-only
"""Exact Unity5.4/5.6 raw and block Texture2D layout for Grasshopper recipes."""
from collections.abc import Mapping
import re

from scriptneko.sdk import GameAssetError
from . import bc7
from .exact_textures import ExactTextureCodec, MAX_BYTES, MAX_PIXELS, family_of, level_size
from .serialized import Reader
from .texture import Layout, string

VERSIONS = ('5.4.1p4', '5.6.4p4')
SUFFIXES = (0, 12, 13, 14, 15)


def fail(code, message):
    raise GameAssetError(code, message)


def describe(prefix, unity_version, object_size, *, streamed_sidecars=False, ward_shadowmasks=False):
    if unity_version not in VERSIONS or not 0 < len(prefix) <= object_size <= MAX_BYTES:
        fail('variant', 'Select a bounded Grasshopper Unity5 Texture2D player layout')
    reader = Reader(prefix, 0)
    name = string(reader)
    width, height, complete, native_format, mips = (reader.number('i') for _ in range(5))
    reader.boolean()  # m_IsReadable
    if unity_version == '5.4.1p4':
        reader.boolean()  # m_ReadAllowed, retained in the native prefix
    reader.align()
    images, dimension = reader.number('i'), reader.number('i')
    reader.take(24)  # Unity5 sampler, wrap, lightmap and color-space fields
    inline = reader.count(MAX_BYTES)
    at = reader.pos
    shadowmask = native_format == 2 and ward_shadowmasks
    if shadowmask:
        if (unity_version != '5.6.4p4' or not re.fullmatch(r'Lightmap-[0-9]+_comp_shadowmask', name)
                or width not in (256, 512, 1024) or width != height or mips != width.bit_length()):
            fail('variant', 'Texture does not have the verified Ward shadow-mask geometry')
    elif native_format != 25:
        family_of(native_format)
    if (images != 1 or dimension != 2 or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or not 1 <= mips <= max(width, height).bit_length()):
        fail('variant', 'Only native single-image Unity5 mip chains are admitted')
    levels = tuple((max(1, width >> m), max(1, height >> m)) for m in range(mips))
    expected = sum(2 * w * h if shadowmask else level_size(w, h, native_format) for w, h in levels)
    if complete != expected or expected > MAX_BYTES or sum(w * h for w, h in levels) > MAX_PIXELS:
        fail('bounds', 'Grasshopper native texture mip extent differs from its dimensions')
    offset, path = 0, ''
    if inline:
        if inline != expected or object_size - at - inline not in SUFFIXES:
            fail('bounds', 'Grasshopper inline Texture2D does not close its mip extent')
    else:
        offset, count = reader.number('I'), reader.number('I')
        path = string(reader, 4096)
        if shadowmask and not re.fullmatch(r'sharedassets[0-9]+\.assets\.resS', path):
            fail('variant', 'Ward shadow masks require their verified shared asset sidecar')
        if (count != expected or reader.pos != object_size
                or not (path.endswith('.resS') if streamed_sidecars else path == 'resources.assets.resS')):
            fail('bounds', 'Grasshopper streamed Texture2D requires its exact resS extent')
    return Layout(unity_version, name, width, height, native_format, mips, expected,
                  at, offset, path, reader.pos, prefix[:at])


class GrasshopperTexture(ExactTextureCodec):
    version = '1.0.0'

    def validated_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'unity_version'}
                or config.get('variant') != self.variant or config.get('unity_version') not in VERSIONS):
            fail('config', 'Select an explicit Grasshopper Unity5 texture variant')
        return dict(config)

    describe_texture = staticmethod(describe)

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in SUFFIXES or any(tail):
            fail('variant', 'Unknown Grasshopper inline Texture2D suffix')


class GrasshopperRaw(GrasshopperTexture):
    codec_id, family = 'vn_unity_container:grasshopper-raw', 'raw'
    variant = 'grasshopper-unity5-raw-v1'


class GrasshopperBc1(GrasshopperTexture):
    codec_id, family = 'vn_unity_container:grasshopper-bc1', 'bc1'
    variant = 'grasshopper-unity5-bc1-exact-palette-v1'


class GrasshopperBc3(GrasshopperTexture):
    codec_id, family = 'vn_unity_container:grasshopper-bc3', 'bc3'
    variant = 'grasshopper-unity5-bc3-exact-palette-v1'


class GrasshopperBc7(GrasshopperTexture):
    codec_id, family = 'vn_unity_container:grasshopper-bc7', 'bc7'
    variant = 'grasshopper-unity5-bc7-exact-v1'

    def accepts_format(self, native_format):
        return native_format == 25

    def pixels(self, raw, width, height, native_format):
        self.check()
        return bc7.decode(raw, width, height)

    def encode_pixels(self, original, width, height, pixels, native_format):
        return bc7.encode(original, width, height, pixels, self.check)


def decode_argb4444(native):
    if type(native) is not bytes or len(native) % 2:
        raise GameAssetError('bounds', 'ARGB4444 requires whole little-endian pixels')
    rgba = bytearray(len(native) * 2)
    for lo, hi, index in zip(native[::2], native[1::2], range(0, len(rgba), 4)):
        rgba[index] = (hi & 15) * 17
        rgba[index + 1] = (lo >> 4) * 17
        rgba[index + 2] = (lo & 15) * 17
        rgba[index + 3] = (hi >> 4) * 17
    return bytes(rgba)


def encode_argb4444(rgba):
    if type(rgba) is not bytes or len(rgba) % 4 or any(channel % 17 for channel in rgba):
        raise GameAssetError('precision', 'ARGB4444 edits require all four channels on their native 16-value grid')
    native = bytearray(len(rgba) // 2)
    for index, (r, g, b, a) in enumerate(zip(rgba[::4], rgba[1::4], rgba[2::4], rgba[3::4])):
        native[2 * index] = ((g // 17) << 4) | (b // 17)
        native[2 * index + 1] = ((a // 17) << 4) | (r // 17)
    return bytes(native)


class GrasshopperWardShadowMask(GrasshopperTexture):
    codec_id = 'vn_unity_container:grasshopper-ward-shadowmask'
    variant = 'grasshopper-unity56-ward-argb4444-v1'

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        return describe(prefix, unity_version, size, ward_shadowmasks=True)

    def accepts_format(self, native_format):
        return native_format == 2

    @staticmethod
    def mip_size(width, height, native_format):
        return 2 * width * height

    def pixels(self, raw, width, height, native_format):
        self.check()
        return decode_argb4444(raw)

    def encode_pixels(self, original, width, height, pixels, native_format):
        self.check()
        return encode_argb4444(pixels)
