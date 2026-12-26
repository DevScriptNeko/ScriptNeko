# SPDX-License-Identifier: GPL-3.0-only
"""Self-contained synthetic PNG tests for the pinned duplicate-image tool."""
import struct
import zlib

import pytest

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png, parse_png_chunks
from tools.xp3_morgana_png import preserve_png


def _chunk(tag, body):
    return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))


def _canvas(w, h, color, interlaced):
    header = struct.pack('>IIBBBBB', w, h, 8, color, 0, 0, interlaced)
    stride = 3 if color == 2 else 4
    rows = bytearray()
    for part in range(7 if interlaced else 1):
        for y in range(h):
            count = 0
            for x in range(w):
                if not interlaced:
                    phase = 0
                elif y % 2:
                    phase = 6
                elif x % 2:
                    phase = 5
                elif y % 4:
                    phase = 4
                elif x % 4:
                    phase = 3
                elif y % 8:
                    phase = 2
                else:
                    phase = 1 if x % 8 else 0
                count += int(phase == part)
            if count:
                rows.extend(bytes(1 + count * stride))
    compressed = zlib.compress(bytes(rows))
    return (b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', header) + _chunk(b'bKGD', bytes(6))
            + _chunk(b'IDAT', compressed[:2]) + _chunk(b'IDAT', compressed[2:])
            + _chunk(b'tEXt', b'Tag\0Text') + _chunk(b'IEND', b''))


@pytest.mark.parametrize('size', [(1, 1), (2, 1), (1, 2), (3, 5), (11, 6), (27, 31)])
@pytest.mark.parametrize('color', [2, 6])
@pytest.mark.parametrize('interlaced', [0, 1])
def test_native_geometry_and_extra_chunks(size, color, interlaced):
    w, h = size
    original = _canvas(w, h, color, interlaced)
    assert preserve_png(original, original) == original
    pixels = bytes(v for y in range(h) for x in range(w)
                   for v in (x + 1, y + 1, 123, 255 if color == 2 else (x * y) % 256))
    result = preserve_png(original, encode_rgba_png(w, h, pixels))
    assert decode_png_rgba(result) == (w, h, pixels)
    before, after = ([encoded for kind, _, encoded in parse_png_chunks(data)[3] if kind != b'IDAT']
                     for data in (original, result))
    assert before == after
    assert preserve_png(result, encode_rgba_png(w, h, pixels)) == result


@pytest.mark.parametrize('other', [
    _canvas(1, 1, 6, 0), _canvas(2, 1, 2, 0), b'', b'not png',
])
def test_refuse_alpha_for_rgb_wrong_shape_and_invalid_png(other):
    with pytest.raises(GameAssetError):
        preserve_png(_canvas(1, 1, 2, 1), other)
