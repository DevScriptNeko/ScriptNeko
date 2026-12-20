# SPDX-License-Identifier: GPL-3.0-only
"""Narrow ZLIB/packed-BGRA TEX dialect proven by thirteen local PBB members."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from
import zlib

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

CODEC_ID = 'vn_psychedelica_packed_tex:bgra'
CONFIG = {'variant': 'pbb-zlib-packed-bgra32-v1'}
LONG = b'Texture' + b' ' * 13
SHORT = b'Texture '
PARTS = b'Parts' + b' ' * 15
ANIME = b'Anime' + b' ' * 15
MAX_BODY = 32 * 1024 * 1024
MAX_PIXELS = 8 * 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def align(value, amount):
    return (value + amount - 1) // amount * amount


def parse(raw):
    if type(raw) is not bytes or not 40 <= len(raw) <= MAX_BODY:
        fail('limit', 'TEX source exceeds this narrow variant')
    if raw[:4] != b'ZLIB' or len(raw) < 12:
        fail('variant', 'Expected the witnessed ZLIB wrapper')
    expected, stored = unpack_from('<II', raw, 4)
    if not 28 <= expected <= MAX_BODY or stored != len(raw) - 12:
        fail('compression', 'ZLIB lengths disagree with native source')
    decoder = zlib.decompressobj()
    body = decoder.decompress(raw[12:], expected + 1)
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(body) != expected):
        fail('compression', 'ZLIB stream is not exact and bounded')
    if body.startswith(LONG):
        signature, start = 'long', 40
        section, packed, amount, width, height = unpack_from('<IIIII', body, 20)
    elif body.startswith(SHORT):
        signature, start = 'short', 28
        section, packed, amount, width, height = unpack_from('<IIIII', body, 8)
    else:
        fail('variant', 'Expected witnessed Texture signature')
    if packed != 0x81004000 or not (1 <= width <= 8192 and 1 <= height <= 8192):
        fail('variant', 'Packed BGRA mode or canvas differs')
    if width * height > MAX_PIXELS or amount != width * height * 4:
        fail('dimensions', 'BGRA bytes differ from 32-bit canvas')
    if section != start + amount or section > len(body):
        fail('bounds', 'Image section extent differs from native header')
    if signature == 'short':
        if len(body) != align(section, 8) or any(body[section:]):
            fail('trailing', 'Small Texture has unexpected tail')
    else:
        parts = align(section, 8)
        if any(body[section:parts]) or body[parts:parts + 20] != PARTS:
            fail('variant', 'Long Texture lacks witnessed Parts section')
        part_size, count = unpack_from('<II', body, parts + 20)
        if count > 4096 or part_size != 28 + 32 * count:
            fail('bounds', 'Parts size or count differs')
        anime = align(parts + part_size, 8)
        if any(body[parts + part_size:anime]) or body[anime:anime + 20] != ANIME:
            fail('variant', 'Long Texture lacks witnessed Anime section')
        if unpack_from('<I', body, anime + 20)[0] != 28 or body[anime + 24:anime + 28] != bytes(4):
            fail('variant', 'Nonempty animation is outside this codec')
        if len(body) - (anime + 28) > 15 or any(body[anime + 28:]):
            fail('trailing', 'Long Texture has unknown trailing data')
    bgra = body[start:section]
    rgba = bytearray(len(bgra))
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
    return body, signature, start, section, width, height, bytes(rgba)


class PackedBgraTexture:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select exact PBB packed BGRA variant')

    def decode(self, raw, config):
        self.validate_config(config)
        _, signature, _, _, width, height, rgba = parse(raw)
        frame = ImageFrame('sheet', encode_rgba_png(width, height, rgba), width, height)
        return ImageDocument(self.codec_id, raw, (frame,), state=(signature, sha256(raw).hexdigest()))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or not isinstance(replacements, Mapping)
                or len(document.frames) != 1 or set(replacements) - {'sheet'}):
            fail('snapshot', 'TEX document or replacement differs from source contract')
        original = self.decode(document.raw, config)
        if document != original or document.frames != original.frames:
            fail('snapshot', 'TEX document changed outside image replacement')
        if not replacements:
            return document.raw
        replacement = replacements['sheet']
        if type(replacement) is not bytes:
            fail('image', 'Replacement must be immutable PNG bytes')
        width, height, rgba = decode_png_rgba(replacement)
        body, signature, start, section, swidth, sheight, source_rgba = parse(document.raw)
        if (width, height) != (swidth, sheight):
            fail('dimensions', 'Replacement must retain native canvas')
        if rgba == source_rgba:
            return document.raw
        bgra = bytearray(len(rgba))
        bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
        altered = body[:start] + bytes(bgra) + body[section:]
        packed = zlib.compress(altered, 9)
        output = b'ZLIB' + len(altered).to_bytes(4, 'little') + len(packed).to_bytes(4, 'little') + packed
        again, new_signature, new_start, new_section, _, _, recovered = parse(output)
        if (recovered != rgba or new_signature != signature or again[:start] != body[:start]
                or again[new_section:] != body[section:] or new_start != start):
            fail('contract', 'Native readback does not preserve pixels and metadata')
        return output
