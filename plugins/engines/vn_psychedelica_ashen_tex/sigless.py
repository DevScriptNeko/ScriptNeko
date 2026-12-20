# SPDX-License-Identifier: GPL-3.0-only
"""Exact uncompressed 128x128 sigless BGRA NowLoading TEX members."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

CONFIG = {'variant': 'ashen-nowloading-sigless-bgra128-v1'}
CODEC_ID = 'vn_psychedelica_ashen_tex:sigless-loading'


def fail(code, message):
    raise GameAssetError(code, message)


def parse(raw):
    if type(raw) is not bytes or len(raw) != 16 + 128 * 128 * 4:
        fail('variant', 'Expected exact 128x128 sigless BGRA extent')
    format, flags, amount, width, height = unpack_from('<IIIHH', raw)
    if (format, flags, amount, width, height) != (0x4000, 0x08100000, 65536, 128, 128):
        fail('variant', 'Sigless NowLoading header differs from four installed members')
    bgra = raw[16:]
    rgba = bytearray(len(bgra))
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
    return bytes(rgba)


class SiglessLoadingTexture:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select exact Black Butterfly NowLoading variant')

    def decode(self, raw, config):
        self.validate_config(config)
        rgba = parse(raw)
        return ImageDocument(self.codec_id, raw,
                             (ImageFrame('sheet', encode_rgba_png(128, 128, rgba), 128, 128),),
                             state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or len(document.frames) != 1
                or not isinstance(replacements, Mapping) or set(replacements) - {'sheet'}):
            fail('snapshot', 'NowLoading document differs from source contract')
        original = self.decode(document.raw, config)
        if document != original or document.frames != original.frames:
            fail('snapshot', 'NowLoading source snapshot changed')
        if not replacements:
            return document.raw
        target = replacements['sheet']
        if type(target) is not bytes:
            fail('image', 'Replacement must be immutable PNG bytes')
        width, height, rgba = decode_png_rgba(target)
        if (width, height) != (128, 128):
            fail('dimensions', 'NowLoading canvas must remain 128x128')
        if rgba == parse(document.raw):
            return document.raw
        bgra = bytearray(len(rgba))
        bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
        output = document.raw[:16] + bytes(bgra)
        if parse(output) != rgba:
            fail('contract', 'Native BGRA readback differs')
        return output
