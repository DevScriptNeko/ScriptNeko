# SPDX-License-Identifier: GPL-3.0-only
"""Explicit NeXAS BMP convention with counted, all-zero trailing padding."""
from collections.abc import Mapping
import struct

from scriptneko.sdk import ImageDocument, RasterImageCodec

from .archive import fail, image_kind, MAX_MEMBER

CODEC = 'vn_nexas:bmp-padding'
VARIANT = 'nexas-birgb-zero-counted-padding-v1'


def native_rows(raw):
    if type(raw) is not bytes or not 54 <= len(raw) <= MAX_MEMBER or image_kind(raw[:54], len(raw)) != 'bmp-padded':
        fail('variant', 'Expected a native NeXAS bitmap with bounded counted zero padding')
    width, height, bits = struct.unpack_from('<ii2xH', raw, 18)
    count = ((width * bits + 31) // 32) * 4 * height
    end = 54 + count
    if any(raw[end:]):
        fail('representation', 'NeXAS BMP trailing padding must be all zero')
    normalized = bytearray(raw[:end])
    struct.pack_into('<I', normalized, 2, end)
    struct.pack_into('<I', normalized, 34, count)
    return bytes(normalized), end


class NexasBmpPadding:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit NeXAS BMP counted zero-padding variant')

    def decode(self, raw, config):
        self.validate_config(config)
        normalized, _ = native_rows(raw)
        inner = RasterImageCodec(self.codec_id).decode(normalized, {'format': 'bmp'})
        return ImageDocument(self.codec_id, raw, inner.frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or not isinstance(replacements, Mapping):
            fail('contract', 'Expected an original NeXAS BMP image and a frame mapping')
        normalized, end = native_rows(document.raw)
        if not replacements:
            return document.raw
        raster = RasterImageCodec(self.codec_id)
        inner = raster.decode(normalized, {'format': 'bmp'})
        result = raster.encode(inner, replacements, {'format': 'bmp'})
        if len(result) != end or result[:54] != normalized[:54]:
            fail('contract', 'NeXAS BMP reconstruction changed its normalized header')
        return document.raw[:54] + result[54:] + document.raw[end:]
