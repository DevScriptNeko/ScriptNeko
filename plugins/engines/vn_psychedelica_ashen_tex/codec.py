# SPDX-License-Identifier: GPL-3.0-only
"""Three installed Ashen Hawk extra TEX layouts; no game code or assets."""
from collections.abc import Mapping
from hashlib import sha256
from struct import pack, unpack_from

from ._native_filename.texture import TextureImageCodec
from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

CODEC_ID = 'vn_psychedelica_ashen_tex:extra'
CONFIG = {'variant': 'ashen-small-lz77-or-sigless-raw-v1'}
SHORT = b'Texture '
PARTS = b'Parts   '
ANIME = b'Anime   '
MAX_PIXELS = 4_000_000


def fail(code, message):
    raise GameAssetError(code, message)


def align(value, amount):
    return (value + amount - 1) // amount * amount


def parse(raw):
    if type(raw) is not bytes or not 16 <= len(raw) <= 8 * 1024 * 1024:
        fail('limit', 'Ashen extra TEX exceeds witnessed bounds')
    if raw.startswith(SHORT):
        kind, start = 'short', 28
        if len(raw) < start:
            fail('truncated', 'Small signature TEX header truncated')
        section, packed, amount, width, height = unpack_from('<IIIII', raw, 8)
        if packed != 0x81044000 or section != start + amount:
            fail('variant', 'Small signature packed mode/extent differs')
    else:
        kind, start = 'sigless', 16
        packed, amount, width, height = unpack_from('<IIII', raw)
        section = start + amount
        if packed != 0x81004000 or section != len(raw):
            fail('variant', 'Sigless packed raw mode/extent differs')
    if not (1 <= width <= 8192 and 1 <= height <= 8192) or width * height > MAX_PIXELS:
        fail('dimensions', 'Canvas exceeds this source family')
    if section > len(raw):
        fail('bounds', 'Image data overruns TEX source')
    data = raw[start:section]
    if kind == 'short':
        if not data.startswith(b'LZ77'):
            fail('variant', 'Small signature family requires source LZ77')
        bgra = TextureImageCodec().lz77(data, width * height * 4)
        metadata_start = align(section, 4)
        if any(raw[section:metadata_start]):
            fail('trailing', 'Nonzero alignment after compressed data')
        if raw[metadata_start:metadata_start + 8] == PARTS:
            if metadata_start + 16 > len(raw):
                fail('truncated', 'Parts section truncated')
            size, count = unpack_from('<II', raw, metadata_start + 8)
            if count > 4096 or size != 16 + 32 * count:
                fail('bounds', 'Parts records differ from witnessed layout')
            anime = align(metadata_start + size, 4)
            if any(raw[metadata_start + size:anime]) or raw[anime:anime + 8] != ANIME:
                fail('variant', 'Expected short Anime section')
            if (unpack_from('<II', raw, anime + 8) != (16, 0)
                    or len(raw) - (anime + 16) > 15 or any(raw[anime + 16:])):
                fail('variant', 'Only empty short Anime tail is supported')
        elif any(raw[section:]) or len(raw) != align(section, 16):
            fail('trailing', 'Unknown short TEX tail')
    else:
        if amount != width * height * 4:
            fail('dimensions', 'Sigless raw extent differs from BGRA canvas')
        bgra = data
        metadata_start = section
    rgba = bytearray(len(bgra))
    rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
    return kind, start, section, metadata_start, width, height, bytes(rgba)


def literal_lz77(data):
    # Valid separate flags/tokens layout: every token is a literal; opaque count
    # is set to the number of literal operations observed by the source decoder.
    count = len(data)
    flags = bytes((count + 7) // 8)
    return b'LZ77' + pack('<III', count, count, 16 + len(flags)) + flags + data


class AshenTexture:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.0.0'
    can_write = True
    parallel_decode = False

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select exact Ashen extra TEX variant')

    def decode(self, raw, config):
        self.validate_config(config)
        _, _, _, _, width, height, rgba = parse(raw)
        return ImageDocument(self.codec_id, raw,
                             (ImageFrame('sheet', encode_rgba_png(width, height, rgba), width, height),),
                             state=sha256(raw).hexdigest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or len(document.frames) != 1
                or not isinstance(replacements, Mapping) or set(replacements) - {'sheet'}):
            fail('snapshot', 'Ashen TEX document differs from native source')
        original = self.decode(document.raw, config)
        if document != original or document.frames != original.frames:
            fail('snapshot', 'Ashen TEX snapshot changed outside replacement')
        if not replacements:
            return document.raw
        target = replacements['sheet']
        if type(target) is not bytes:
            fail('image', 'Replacement must be immutable PNG bytes')
        width, height, rgba = decode_png_rgba(target)
        kind, start, section, metadata_start, sw, sh, before = parse(document.raw)
        if (width, height) != (sw, sh):
            fail('dimensions', 'Replacement must retain native canvas')
        if rgba == before:
            return document.raw
        bgra = bytearray(len(rgba))
        bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
        if kind == 'sigless':
            output = document.raw[:start] + bytes(bgra)
        else:
            data = literal_lz77(bytes(bgra))
            new_section = start + len(data)
            header = bytearray(document.raw[:start])
            header[8:12] = pack('<I', new_section)
            header[16:20] = pack('<I', len(data))
            if document.raw[metadata_start:metadata_start + 8] == PARTS:
                output = bytes(header) + data + bytes(align(new_section, 4) - new_section) + document.raw[metadata_start:]
            else:
                output = bytes(header) + data + bytes(align(new_section, 16) - new_section)
        new_kind, new_start, _, new_metadata, _, _, fresh = parse(output)
        if (fresh != rgba or new_kind != kind or new_start != start
                or (kind == 'short' and document.raw[metadata_start:metadata_start+8] == PARTS
                    and output[new_metadata:] != document.raw[metadata_start:])):
            fail('contract', 'Native TEX readback or metadata differs')
        return output
