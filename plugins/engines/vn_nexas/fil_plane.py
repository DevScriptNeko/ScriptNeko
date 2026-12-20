# SPDX-License-Identifier: GPL-3.0-only
"""Native NeXAS width/height and pixel intensity byte planes."""
from collections.abc import Mapping
from struct import Struct

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CODEC_ID = 'vn_nexas:fil-byte-plane'
VARIANT = 'nexas-fil-u32le-wh-u8-plane-v1'
HEADER = Struct('<II')
FRAME = 'plane'


def shape(raw):
    if type(raw) is not bytes or len(raw) < HEADER.size:
        raise GameAssetError('variant', 'Expected a bounded FIL byte plane')
    width, height = HEADER.unpack_from(raw)
    if not (0 < width <= 800 and 0 < height <= 600 and len(raw) == HEADER.size + width * height):
        raise GameAssetError('variant', 'FIL dimensions must close exactly at the plane extent')
    return width, height


class FilPlane:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC_ID
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the exact FIL byte-plane variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height = shape(raw)
        with Image.frombytes('L', (width, height), raw[HEADER.size:]) as plane, plane.convert('RGBA') as rgba:
            png = encode_rgba_png(width, height, rgba.tobytes())
        return ImageDocument(self.codec_id, raw, (ImageFrame(FRAME, png, width, height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or not isinstance(replacements, Mapping) or set(replacements) - {FRAME}):
            raise GameAssetError('contract', 'Expected a native FIL snapshot and its single plane')
        width, height = shape(document.raw)
        if not replacements:
            return document.raw
        png_width, png_height, rgba = decode_png_rgba(replacements[FRAME])
        intensity = rgba[::4]
        if ((png_width, png_height) != (width, height) or intensity != rgba[1::4]
                or intensity != rgba[2::4] or rgba[3::4] != b'\xff' * (width * height)):
            raise GameAssetError('nonrepresentable', 'FIL only represents opaque greyscale at the original size')
        return document.raw[:HEADER.size] + intensity

