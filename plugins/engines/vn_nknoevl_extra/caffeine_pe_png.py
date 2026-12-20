# SPDX-License-Identifier: GPL-3.0-only
"""Bounded lossless PNG icon editing for the exact Caffeine Windows resources."""

from collections.abc import Mapping
from io import BytesIO
from struct import pack, unpack_from
from zlib import crc32

from PIL import Image
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba


VARIANT = 'caffeine-pe-icon-rgba256-fixed-span-v1'
IDENTITY = 'vn_nknoevl_extra:caffeine-pe-icon-png'
SIDE = 256
CAPACITY = 82_128
SIGNATURE = b'\x89PNG\r\n\x1a\n'
PNG_HEADER = pack('>IIBBBBB', SIDE, SIDE, 8, 6, 0, 0, 0)
PADDING_CHUNK = b'snKP'
END = b'\0\0\0\0IEND\xaeB`\x82'


def fail(code, message):
    raise GameAssetError(code, message)


def read_color(raw):
    if (type(raw) is not bytes or len(raw) != CAPACITY or raw[:16] != SIGNATURE + b'\0\0\0\rIHDR'
            or raw[16:29] != PNG_HEADER or not raw.endswith(END)):
        fail('variant', 'Expected an exact fixed-span 256-pixel Caffeine launcher icon')
    cursor = 8
    kinds = []
    while cursor < len(raw):
        size, kind = unpack_from('>I4s', raw, cursor)
        end = cursor + 12 + size
        if end > len(raw) or kind not in (b'IHDR', b'IDAT', PADDING_CHUNK, b'IEND'):
            fail('variant', 'Caffeine icon contains a foreign or truncated PNG segment')
        if kind == PADDING_CHUNK and any(raw[cursor + 8:end - 4]):
            fail('variant', 'Caffeine PNG slot padding contains extra data')
        kinds.append(kind)
        cursor = end
    middle = kinds[1:-1]
    if middle and middle[-1] == PADDING_CHUNK:
        middle.pop()
    if kinds[0] != b'IHDR' or kinds[-1] != b'IEND' or not middle or set(middle) != {b'IDAT'}:
        fail('variant', 'Caffeine launcher icon has an unqualified chunk order')
    width, height, pixels = decode_png_rgba(raw)
    if (width, height) != (SIDE, SIDE):
        fail('geometry', 'Caffeine launcher icon has an unqualified size')
    return pixels


def pad_png(png, gap):
    if not gap:
        return png
    reserved = bytes(gap - 12)
    chunk = pack('>I', len(reserved)) + PADDING_CHUNK + reserved
    chunk += pack('>I', crc32(PADDING_CHUNK + reserved))
    return png[:-len(END)] + chunk + END


class CaffeinePeIconPng:
    api_version = 1
    version = '1.0.0'
    codec_id = IDENTITY
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact Caffeine fixed-span launcher icon')

    def decode(self, raw, config):
        self.validate_config(config)
        read_color(raw)
        return ImageDocument(self.codec_id, raw, (ImageFrame('icon', raw, SIDE, SIDE),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or set(replacements) - {'icon'}:
            fail('contract', 'Expected a Caffeine launcher icon snapshot')
        previous = read_color(document.raw)
        if not replacements:
            return document.raw
        width, height, requested = decode_png_rgba(replacements['icon'])
        if (width, height) != (SIDE, SIDE):
            fail('geometry', 'Caffeine launcher icon must remain 256 by 256 pixels')
        if requested == previous:
            return document.raw
        with Image.frombytes('RGBA', (SIDE, SIDE), requested) as image:
            for options in ({'optimize': True}, {'compress_level': 9}, {'compress_level': 6}):
                target = BytesIO()
                image.save(target, 'PNG', **options)
                packed = target.getvalue()
                gap = CAPACITY - len(packed)
                if gap == 0 or gap >= 12:
                    result = pad_png(packed, gap)
                    if read_color(result) != requested:
                        fail('verify', 'Reopened Caffeine launcher icon pixels differ')
                    return result
        fail('limit', 'The lossless Caffeine launcher icon exceeds its fixed 82,128-byte resource slot')
