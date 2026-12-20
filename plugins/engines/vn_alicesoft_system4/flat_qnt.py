# SPDX-License-Identifier: GPL-3.0-only
"""Expose plain QNT2 library payloads inside a bounded FLAT object."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import qnt2

CONFIG = {'variant': 'flat-64-libl-plain-qnt2-v1'}
MAX_FLAT = 64 * 1024**2
MAX_PIXELS = 16_000_000
MAX_LIBRARIES = 4096


@dataclass(frozen=True)
class Span:
    ordinal: int
    record: int
    payload: int
    end: int
    next_record: int


@dataclass(frozen=True)
class Flat:
    digest: bytes
    library: int
    images: tuple


def sections(raw):
    if type(raw) is not bytes or not 4 * 8 <= len(raw) <= MAX_FLAT:
        raise GameAssetError('limit', 'FLAT object exceeds its native byte bound')
    cursor = 0
    ranges = {}
    for tag in (b'ELNA', b'FLAT', b'MTLC', b'LIBL'):
        if cursor + 8 > len(raw) or raw[cursor:cursor + 4] != tag:
            raise GameAssetError('layout', 'Missing expected FLAT section')
        size, = struct.unpack_from('<I', raw, cursor + 4)
        end = cursor + 8 + size
        if end > len(raw):
            raise GameAssetError('layout', 'FLAT section extends beyond its object')
        ranges[tag] = (cursor, cursor + 8, end)
        cursor = end
    if cursor != len(raw):
        raise GameAssetError('layout', 'Unsupported trailing FLAT sections')
    _, start, end = ranges[b'FLAT']
    if end - start != 64 or struct.unpack_from('<I', raw, start)[0] not in (7, 8, 9, 11):
        raise GameAssetError('variant', 'Unsupported FLAT header version')
    return ranges[b'LIBL']


def inspect(raw):
    library, start, end = sections(raw)
    if start + 4 > end:
        raise GameAssetError('layout', 'Truncated FLAT library count')
    count, = struct.unpack_from('<I', raw, start)
    if not 1 <= count <= MAX_LIBRARIES:
        raise GameAssetError('limit', 'FLAT library count exceeds its bound')
    cursor = start + 4
    images = []
    pixels = 0
    for ordinal in range(count):
        if cursor + 4 > end:
            raise GameAssetError('layout', 'Truncated FLAT library name')
        name_size, = struct.unpack_from('<I', raw, cursor)
        record = start + ((cursor - start + 4 + name_size + 3) & ~3)
        if name_size > 4096 or record + 8 > end:
            raise GameAssetError('layout', 'FLAT library name exceeds its bounds')
        kind, size = struct.unpack_from('<II', raw, record)
        payload = record + 8
        stop = payload + size
        next_record = start + ((stop - start + 3) & ~3)
        if next_record > end:
            raise GameAssetError('layout', 'Truncated FLAT library payload')
        if kind == 2:
            if (size < 4 or struct.unpack_from('<I', raw, payload)[0] not in (0, 1)
                    or any(raw[stop:next_record])):
                raise GameAssetError('variant', 'Unsupported FLAT image wrapper')
            width, height, _, _ = qnt2.dimensions(raw[payload + 4:stop])
            pixels += width * height
            if pixels > MAX_PIXELS:
                raise GameAssetError('limit', 'FLAT images exceed their aggregate pixel bound')
            images.append(Span(ordinal, record, payload + 4, stop, next_record))
        cursor = next_record
    if cursor != end or not images or len(images) > 512:
        raise GameAssetError('layout', 'FLAT library has no bounded complete QNT2 projection')
    return Flat(sha256(raw).digest(), library, tuple(images))


def frame_name(span):
    return f'cg-{span.ordinal:06d}'


class FlatQnt:
    api_version = 1
    codec_id = 'vn_alicesoft_system4:flat-qnt2'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the explicit plain QNT2 FLAT variant')

    def decode(self, raw, config):
        self.validate_config(config)
        native = inspect(raw)
        frames = []
        for span in native.images:
            image = qnt2.decode(raw[span.payload:span.end])
            png = encode_rgba_png(image.width, image.height, image.rgba)
            frames.append(ImageFrame(frame_name(span), png, image.width, image.height))
        return ImageDocument(self.codec_id, raw, tuple(frames), state=native)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or document.api_version != 1 or type(document.state) is not Flat
                or type(document.frames) is not tuple or not isinstance(replacements, Mapping)):
            raise GameAssetError('snapshot', 'Expected original FLAT image snapshot')
        raw = document.raw
        targets = dict(replacements)
        native = inspect(raw)
        if document.raw is not raw or document.state != native or len(document.frames) != len(native.images):
            raise GameAssetError('snapshot', 'Original FLAT image snapshot changed')
        if targets.keys() - {frame_name(span) for span in native.images}:
            raise GameAssetError('unknown_frame', 'Unknown FLAT image frame')
        parts = []
        cursor = native.library + 8
        for frame, span in zip(document.frames, native.images, strict=True):
            original = raw[span.payload:span.end]
            image = qnt2.decode(original)
            key = frame_name(span)
            expected = (image.width, image.height, image.rgba)
            if (type(frame) is not ImageFrame or frame.frame_id != key or frame.state is not None
                    or (frame.width, frame.height) != expected[:2] or decode_png_rgba(frame.png) != expected):
                raise GameAssetError('snapshot', 'Original FLAT image frame changed')
            if key not in targets:
                continue
            width, height, rgba = decode_png_rgba(targets[key])
            if (width, height) != expected[:2]:
                raise GameAssetError('dimensions', 'FLAT replacement cannot resize a QNT2 canvas')
            if rgba == image.rgba:
                continue
            encoded = qnt2.rebuild(original, image, rgba)
            size = len(encoded) + 4
            pad = (-size) % 4
            parts.extend((raw[cursor:span.record + 4], struct.pack('<I', size),
                          raw[span.record + 8:span.payload], encoded, bytes(pad)))
            cursor = span.next_record
        if not parts:
            return raw
        parts.append(raw[cursor:])
        body = b''.join(parts)
        result = raw[:native.library + 4] + struct.pack('<I', len(body)) + body
        fresh = inspect(result)
        if [span.ordinal for span in fresh.images] != [span.ordinal for span in native.images]:
            raise GameAssetError('integrity', 'FLAT rebuild changed image ordinals')
        return result
