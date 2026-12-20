# SPDX-License-Identifier: GPL-3.0-only
"""Bottom-up uncompressed TGA 2.0 with no external metadata offsets."""
from collections.abc import Mapping
import struct

from PIL import Image
from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .graphics import fail, geometry

CODEC = 'vn_softpal:tga'
VARIANT = 'softpal-tga-raw-footer-v1'
FOOTER = b'\0' * 8 + b'TRUEVISION-XFILE.\0'
HEADER = struct.Struct('<BBBHHBHHHHBB')


def details(raw):
    if type(raw) is not bytes or len(raw) < HEADER.size + len(FOOTER) or not raw.endswith(FOOTER):
        fail('signature', 'Expected an uncompressed Softpal TGA with a closed TGA 2.0 footer')
    ident, palette, kind, origin, colors, depth, x, y, width, height, bits, descriptor = HEADER.unpack_from(raw)
    geometry(width, height)
    if (any((ident, palette, origin, colors, depth, x, y)) or descriptor != 8
            or (kind, bits) not in ((2, 32), (3, 8))
            or len(raw) != HEADER.size + width * height * (bits // 8) + len(FOOTER)):
        fail('variant', 'TGA is outside the qualified bottom-up BGRA or grayscale variant')
    return width, height, kind


class SoftpalTga:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Softpal uncompressed TGA 2.0 variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, kind = details(raw)
        mode, order = ('RGBA', 'BGRA') if kind == 2 else ('L', 'L')
        data = raw[HEADER.size:-len(FOOTER)]
        with Image.frombytes(mode, (width, height), data, 'raw', order, 0, -1) as image:
            with image.convert('RGBA') as rgba:
                png = encode_rgba_png(width, height, rgba.tobytes())
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', png, width, height),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected a native TGA image and a frame mapping')
        if not replacements:
            return document.raw
        if set(replacements) != {'image'}:
            fail('unknown_frame', 'TGA has exactly one editable frame')
        width, height, kind = details(document.raw)
        pw, ph, pixels = decode_png_rgba(replacements['image'])
        if (pw, ph) != (width, height):
            fail('dimensions', 'TGA replacement dimensions are fixed')
        with Image.frombytes('RGBA', (width, height), pixels) as image:
            with image.transpose(Image.Transpose.FLIP_TOP_BOTTOM) as flipped:
                if kind == 2:
                    body = flipped.tobytes('raw', 'BGRA')
                else:
                    channels = [flipped.getchannel(i).tobytes() for i in range(4)]
                    if not channels[0] == channels[1] == channels[2] or min(channels[3]) != 255:
                        fail('representation', 'This native TGA requires opaque grayscale pixels')
                    body = channels[0]
        return document.raw[:HEADER.size] + body + FOOTER
