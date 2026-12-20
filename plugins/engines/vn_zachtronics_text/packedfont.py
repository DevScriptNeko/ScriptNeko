# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-size grayscale atlas pages in the observed Zachtronics v9 font files."""
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import Struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .freeze import mapping

FORMAT = 'vn_zachtronics_text:packedfont-pages'
CONFIG = {'variant': 'zachtronics-packedfont-v9-gray-pages'}
LIMIT = 128 * 1024**2
PIXEL_LIMIT = 128_000_000
U32 = Struct('<I')
PAIR = Struct('<II')


@dataclass(frozen=True)
class Page:
    width: int
    height: int
    start: int
    end: int


def pages(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= LIMIT:
        raise GameAssetError('limit', 'Packed font exceeds its image byte budget')
    source = BytesIO(raw)
    result = stream_pages(source, len(raw))
    if sum(page.end - page.start for page in result) > PIXEL_LIMIT:
        raise GameAssetError('limit', 'Packed font exceeds its decoded pixel budget')
    return result


def stream_pages(source, length):
    def read(offset, size):
        if not 0 <= offset <= length - size:
            raise GameAssetError('layout', 'Truncated packed font data')
        source.seek(offset)
        value = source.read(size)
        if len(value) != size:
            raise GameAssetError('layout', 'Truncated packed font data')
        return value

    count, = U32.unpack(read(12, U32.size))
    table = 16 + PAIR.size * count
    if not 1 <= count <= 16:
        raise GameAssetError('layout', 'Invalid packed font range table')
    ranges = tuple(PAIR.iter_unpack(read(16, table - 16)))
    glyphs, = U32.unpack(read(table, U32.size))
    if (any(not start <= end <= 0xffff for start, end in ranges)
            or glyphs != sum(end - start + 1 for start, end in ranges)):
        raise GameAssetError('layout', 'Packed font glyph count disagrees with its ranges')
    cursor = table + U32.size + glyphs * 32
    count, = U32.unpack(read(cursor, U32.size))
    cursor += U32.size
    if not 1 <= count <= 768:
        raise GameAssetError('layout', 'Invalid packed font page count')
    result = []
    for _ in range(count):
        width, height = PAIR.unpack(read(cursor, PAIR.size))
        start = cursor + PAIR.size
        cursor = start + width * height
        if not (1 <= width <= 2048 and 1 <= height <= 2048 and cursor <= length):
            raise GameAssetError('layout', 'Packed font page exceeds its source')
        result.append(Page(width, height, start, cursor))
    if cursor != length:
        raise GameAssetError('layout', 'Unexpected tail after packed font pages')
    return tuple(result)


def frame_name(index):
    return f'page-{index + 1:03d}'


class PackedFont:
    codec_id = FORMAT
    version = '1.0.0'
    api_version = 1
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the packed font v9 grayscale page format')

    def decode(self, raw, config):
        self.validate_config(config)
        source_pages = pages(raw)
        frames = []
        for ordinal, page in enumerate(source_pages):
            values = raw[page.start:page.end]
            rgba = bytearray(len(values) * 4)
            rgba[0::4] = rgba[1::4] = rgba[2::4] = values
            rgba[3::4] = b'\xff' * len(values)
            png = encode_rgba_png(page.width, page.height, bytes(rgba))
            frames.append(ImageFrame(frame_name(ordinal), png, page.width, page.height))
        return ImageDocument(self.codec_id, raw, tuple(frames), state=source_pages)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id:
            raise GameAssetError('snapshot', 'Expected a packed font image snapshot')
        try:
            changes = mapping(replacements, maximum=768)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid packed font page replacements') from error
        raw = document.raw
        source_pages = pages(raw)
        if (type(document.state) is not tuple or document.state != source_pages
                or type(document.frames) is not tuple or len(document.frames) != len(source_pages)):
            raise GameAssetError('snapshot', 'Packed font page metadata changed')
        if changes.keys() - {frame_name(index) for index in range(len(source_pages))}:
            raise GameAssetError('unknown_frame', 'Unknown packed font page')
        output = None
        for index, (page, frame) in enumerate(zip(source_pages, document.frames, strict=True)):
            identity = frame_name(index)
            size = page.width, page.height
            if (type(frame) is not ImageFrame or frame.frame_id != identity
                    or (frame.width, frame.height) != size or frame.state is not None):
                raise GameAssetError('snapshot', 'Packed font page identity changed')
            if identity not in changes:
                continue
            w, h, pixels = decode_png_rgba(changes[identity])
            gray = pixels[0::4]
            if (w, h) != size or pixels[1::4] != gray or pixels[2::4] != gray or pixels[3::4].count(255) != w * h:
                raise GameAssetError('representation', 'Packed font pages require original dimensions and opaque grayscale')
            if gray != raw[page.start:page.end]:
                if output is None:
                    output = bytearray(raw)
                output[page.start:page.end] = gray
        return raw if output is None else bytes(output)
