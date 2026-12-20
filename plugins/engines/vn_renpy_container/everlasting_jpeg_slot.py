# SPDX-License-Identifier: GPL-3.0-only
"""Preserve lossless pixels in qualified Ren'Py image slots with JPEG names."""

from collections.abc import Mapping
from io import BytesIO
from struct import Struct, pack, unpack_from
from zlib import crc32

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba, encode_rgba_png


PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
METADATA = b'snJp'
PADDING = b'snPd'
SEGMENT = Struct('>BH')
LIMIT = 1024 * 1024
MIN_OUTPUT = 64 * 1024


def segment_id(name):
    if name == 'COM':
        return 0xfe
    if name.startswith('APP') and name[3:].isdecimal():
        offset = int(name[3:])
        if 0 <= offset <= 15:
            return 0xe0 + offset
    raise GameAssetError('metadata', 'Unrecognised JPEG application segment')


def png_chunks(raw):
    position = len(PNG_SIGNATURE)
    while position + 12 <= len(raw):
        length, kind = unpack_from('>I4s', raw, position)
        end = position + length + 12
        if end > len(raw):
            raise GameAssetError('metadata', 'Invalid PNG chunk size')
        yield kind, raw[position + 8:end - 4]
        position = end
        if kind == b'IEND':
            return
    raise GameAssetError('metadata', 'PNG metadata scan ended before IEND')


def segments(raw):
    if raw.startswith(PNG_SIGNATURE):
        existing = [payload for kind, payload in png_chunks(raw) if kind == METADATA]
        if len(existing) > 1:
            raise GameAssetError('metadata', 'Duplicate source image metadata')
        payload = existing[0] if existing else b''
    else:
        with Image.open(BytesIO(raw)) as jpeg:
            payload = b''.join(SEGMENT.pack(segment_id(name), len(data)) + data for name, data in jpeg.applist)
    if len(payload) > LIMIT:
        raise GameAssetError('limit', 'Source JPEG metadata exceeds the image slot budget')
    position = 0
    while position < len(payload):
        if position + SEGMENT.size > len(payload):
            raise GameAssetError('metadata', 'Truncated source image metadata')
        marker, length = SEGMENT.unpack_from(payload, position)
        position += SEGMENT.size + length
        if marker not in range(0xe0, 0xf0) and marker != 0xfe or position > len(payload):
            raise GameAssetError('metadata', 'Invalid source image metadata segment')
    return payload


def chunk(kind, payload):
    return pack('>I', len(payload)) + kind + payload + pack('>I', crc32(kind + payload) & 0xffffffff)


class EverlastingJpegSlotCodec:
    api_version = 1
    codec_id = 'vn_renpy_container:everlasting-jpeg-slot'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self.raster = RasterImageCodec(self.codec_id)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or config != {'variant': 'steam-331470-jpeg-content-loader-v1'}:
            raise GameAssetError('config', 'Select the supported Everlasting Summer raster loader')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes:
            raise GameAssetError('image', 'Expected a bounded JPEG or PNG image')
        native = 'png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'jpeg'
        result = self.raster.decode(raw, {'format': native})
        if len(result.frames) != 1:
            raise GameAssetError('geometry', 'Only single-canvas Everlasting Summer JPEG slots are supported')
        return result

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or type(document.raw) is not bytes or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Expected a JPEG slot snapshot and PNG replacements')
        original = self.decode(document.raw, config)
        old, = original.frames
        presented, = document.frames
        if original != document or old.state != presented.state:
            raise GameAssetError('contract', 'The original JPEG slot snapshot changed')
        if replacements.keys() - {old.frame_id}:
            raise GameAssetError('frame', 'Unknown Everlasting Summer frame')
        if not replacements:
            return document.raw
        width, height, rgba = decode_png_rgba(replacements[old.frame_id])
        if (width, height) != (old.width, old.height) or rgba[3::4].count(255) != width * height:
            raise GameAssetError('geometry', 'JPEG slot edits must remain opaque and retain their dimensions')
        if rgba == decode_png_rgba(old.png)[2]:
            return document.raw
        rebuilt = encode_rgba_png(width, height, rgba)
        if decode_png_rgba(rebuilt) != (width, height, rgba):
            raise GameAssetError('image', 'The PNG replacement did not reopen exactly')
        metadata = segments(document.raw)
        appendix = chunk(METADATA, metadata) if metadata else b''
        shortage = MIN_OUTPUT - len(rebuilt) - len(appendix)
        if shortage > 0:
            appendix += chunk(PADDING, bytes(max(0, shortage - 12)))
        result = rebuilt[:-12] + appendix + rebuilt[-12:]
        if segments(result) != metadata or decode_png_rgba(result) != (width, height, rgba):
            raise GameAssetError('metadata', 'Source metadata or edited pixels did not survive image encoding')
        return result
