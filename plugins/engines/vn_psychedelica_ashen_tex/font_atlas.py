# SPDX-License-Identifier: GPL-3.0-only
"""Two witnessed English/debug sigless BGRA atlases; glyph maps stay native.

Independent implementation. DALTools TEXFile.cs, MIT, commit
4d4766acfe75347fc73be3db9919e060bd9a935e documents sigless BGRA with optional
LZ77. Changed atlases use its ordinary uncompressed BGRA representation, so no
unknown compressed-header field is assigned speculative semantics.
"""
from collections.abc import Mapping
from hashlib import sha256
import struct

from ._native_filename.texture import TextureImageCodec
from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

CONFIG = {'variant': 'ashen-english-debug-font-atlas-bgra-v1'}
GEOMETRIES = {(2048, 504), (1024, 96)}
MAX_BYTES = 5 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def pixels(raw):
    if type(raw) is not bytes or not 16 < len(raw) <= MAX_BYTES:
        fail('limit', 'Font TEX input must be bounded immutable native bytes')
    fmt, flags, amount, width, height = struct.unpack_from('<IIIHH', raw)
    if (fmt, flags) != (0x4000, 0x08100000) or (width, height) not in GEOMETRIES:
        fail('variant', 'Select the witnessed English/debug font atlas geometry')
    if amount != len(raw) - 16:
        fail('bounds', 'Font TEX payload extent differs')
    bgra = raw[16:]
    needed = width * height * 4
    if bgra.startswith(b'LZ77'):
        bgra = TextureImageCodec().lz77(bgra, needed)
    if len(bgra) != needed:
        fail('dimensions', 'Font BGRA pixel extent differs')
    rgba = bytearray(needed)
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
    return width, height, bytes(rgba)


class FontAtlas:
    api_version = 1
    codec_id = 'vn_psychedelica_ashen_tex:font-atlas'
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact English/debug font atlas scope')

    def decode(self, raw, config):
        self.validate_config(config)
        w, h, rgba = pixels(raw)
        return ImageDocument(self.codec_id, raw,
            (ImageFrame('sheet', encode_rgba_png(w, h, rgba), w, h),),
            state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.api_version) is not int or document.api_version != 1
                or type(document.frames) is not tuple or len(document.frames) != 1
                or type(document.state) is not str
                or not isinstance(replacements, Mapping) or set(replacements) - {'sheet'}):
            fail('snapshot', 'Font atlas requires its original native image snapshot')
        canonical = self.decode(document.raw, config)
        if (document != canonical or document.state != canonical.state
                or document.frames != canonical.frames):
            fail('snapshot', 'Font atlas snapshot or geometry changed')
        if not replacements:
            return document.raw
        w, h, original = pixels(document.raw)
        png = replacements['sheet']
        if type(png) is not bytes:
            fail('image', 'Replacement must be immutable PNG bytes')
        tw, th, rgba = decode_png_rgba(png)
        if (tw, th) != (w, h):
            fail('dimensions', 'Font atlas dimensions must stay unchanged')
        if rgba == original:
            return document.raw
        bgra = bytearray(len(rgba))
        bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
        if bgra.startswith(b'LZ77'):
            fail('nonrepresentable', 'Leading BGRA bytes collide with native compression signature')
        header = bytearray(document.raw[:16])
        struct.pack_into('<I', header, 8, len(bgra))
        output = bytes(header) + bytes(bgra)
        if pixels(output) != (w, h, rgba):
            fail('contract', 'Fresh native font atlas pixels differ')
        return output
