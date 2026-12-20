# SPDX-License-Identifier: GPL-3.0-only
"""System 4 lossless WebP with a bounded advisory RIFF size and private chunks."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec

CONFIG = {'variant': 'system4-webp-over-advisory-v1'}
CORE = {'format': 'webp'}
MAX_BYTES = 128 * 1024**2


@dataclass(frozen=True)
class Framing:
    image_end: int
    advisory_end: int
    opaque: bytes


def framing(raw):
    if (type(raw) is not bytes or not 30 <= len(raw) <= MAX_BYTES
            or raw[:4] != b'RIFF' or raw[8:12] != b'WEBP'):
        raise GameAssetError('variant', 'Expected bounded System 4 RIFF/WEBP')
    chunks = []
    cursor = 12
    while cursor < len(raw):
        if len(chunks) == 3 or cursor + 8 > len(raw):
            raise GameAssetError('layout', 'Invalid System 4 WebP chunk table')
        tag, size = struct.unpack_from('<4sI', raw, cursor)
        last = cursor + 8 + size
        next_chunk = last + (size & 1)
        if next_chunk > len(raw) or (size & 1 and raw[last]):
            raise GameAssetError('layout', 'Invalid System 4 WebP chunk size or padding')
        if tag != b'VP8L' and size > 4096:
            raise GameAssetError('limit', 'System 4 WebP metadata exceeds its bound')
        chunks.append((tag, cursor, next_chunk))
        cursor = next_chunk
    tags = tuple(row[0] for row in chunks)
    image_end = chunks[0][2]
    if tags == (b'VP8L',):
        advisory_end = image_end
    elif tags in ((b'VP8L', b'OVER'), (b'VP8L', b'OVER', b'NULL')):
        advisory_end = image_end + 12 + (chunks[-1][2] - chunks[-1][1] if len(chunks) == 3 else 0)
    else:
        raise GameAssetError('variant', 'Unsupported System 4 WebP chunk sequence')
    if advisory_end > len(raw):
        raise GameAssetError('layout', 'System 4 WebP advisory range exceeds input')
    return Framing(image_end, advisory_end, raw[image_end:])


def with_length(raw, end):
    return raw[:4] + struct.pack('<I', end - 8) + raw[8:]


class System4Webp:
    api_version = 1
    codec_id = 'vn_alicesoft_system4:webp'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self):
        self.core = RasterImageCodec(self.codec_id, version=self.version)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the explicit System 4 advisory WebP variant')

    def _view(self, raw):
        native = framing(raw)
        if struct.unpack_from('<I', raw, 4)[0] + 8 != native.advisory_end:
            raise GameAssetError('layout', 'Unexpected System 4 RIFF advisory boundary')
        return native, self.core.decode(with_length(raw, len(raw)), CORE)

    def decode(self, raw, config):
        self.validate_config(config)
        native, view = self._view(raw)
        return ImageDocument(self.codec_id, raw, view.frames, state=native)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.api_version) is not int or document.api_version != 1
                or type(document.state) is not Framing or type(document.frames) is not tuple
                or not isinstance(replacements, Mapping)):
            raise GameAssetError('snapshot', 'Expected the original System 4 WebP snapshot')
        raw = document.raw
        frames = document.frames
        targets = dict(replacements)
        native, view = self._view(raw)
        if (document.raw is not raw or document.frames is not frames or document.state != native
                or frames != view.frames
                or any(type(frame.state) is not type(expected.state) or frame.state != expected.state
                       for frame, expected in zip(document.frames, view.frames, strict=True))):
            raise GameAssetError('snapshot', 'System 4 WebP framing or original views changed')
        rebuilt = self.core.encode(view, targets, CORE)
        if rebuilt == view.raw:
            return raw
        new = framing(rebuilt)
        if new.opaque != native.opaque:
            raise GameAssetError('integrity', 'System 4 WebP private chunks changed')
        return with_length(rebuilt, new.advisory_end)
