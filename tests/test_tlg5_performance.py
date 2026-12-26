# SPDX-License-Identifier: GPL-3.0-only
"""Reference checks for TLG5 overlapping copies, ring wrap and colour recovery."""
import random
import struct
from unittest.mock import patch

import pytest

from plugins.vn_kirikiri import tlg5
from scriptneko.sdk import GameAssetError


def _reference_match(buf, offset, index, length):
    token = bytearray([index & 255, (index >> 8) | min(15, length - 3) << 4])
    if length >= 18:
        token.append(length - 18)
    expected = bytearray()
    for _ in range(length):
        value = buf[index]
        index = (index + 1) & 4095
        buf[offset] = value
        offset = (offset + 1) & 4095
        expected.append(value)
    return token, expected, offset


def test_overlapping_so_far_and_ring_wrap_across_channel_boundaries():
    # Keep one dictionary across channels, including after history compaction.
    rand = random.Random(901)
    ring = bytearray(4096)
    offset = 0
    slide = tlg5.Slide()
    for group in range(160):
        raw = bytearray()
        expected = bytearray()
        for block in range(5):
            control = 0 if not block else rand.getrandbits(8)
            raw.append(control)
            for bit in range(8 if block < 4 else 3):
                if control & (1 << bit):
                    distance = rand.choice((0, 1, 2, 3, 5, 31, 4095, rand.randrange(4096)))
                    count = rand.choice((3, 17, 18, 19, 255, 273))
                    token, copied, offset = _reference_match(ring, offset, (offset - distance) & 4095, count)
                    expected.extend(copied)
                    raw.extend(token)
                else:
                    value = rand.randrange(256)
                    raw.append(value)
                    expected.append(value)
                    ring[offset] = value
                    offset = (offset + 1) & 4095
        assert slide.expand(bytes(raw), len(expected)) == expected


@pytest.mark.parametrize('bad,length', [
    (b'\0', 0), (b'\1', 3), (b'\1\x12', 3), (b'\1\0\xf0', 18),
    (b'\1\0\xf0\xff', 272), (b'\0ABCDEFGH', 7), (b'\0AB', 3),
    (b'\0ABCDEFGH\x00', 8), (b'\x02A\x00\x00', 3), (b'\x80AB', 1),
])
def test_bad_streams(bad, length):
    with pytest.raises(GameAssetError):
        tlg5.Slide().expand(bad, length)


def _literal_image(width, height, rows, pixels, additive):
    # Independent reference, uncompressed blocks. R, G, B diffs are relative
    # to the previous pixel and the previous row, with G subtracted for R, B.
    n = 3 if additive else 4
    blocks = []
    for y0 in range(0, height, rows):
        channels = [bytearray() for _ in range(n)]
        for y in range(y0, min(height, y0 + rows)):
            previous = [0] * n
            for x in range(width):
                start = (y * width + x) * 4
                delta = []
                for i in range(n):
                    value = pixels[start + i] - (pixels[start + i - width * 4] if y else 0)
                    delta.append(value - previous[i])
                    previous[i] = value
                channels[0].append((delta[2] - delta[1]) & 255)
                channels[1].append(delta[1] & 255)
                channels[2].append((delta[0] - delta[1]) & 255)
                if n == 4:
                    channels[3].append(delta[3] & 255)
        blocks.append(b''.join(struct.pack('<BI', 1, len(chunk)) + chunk for chunk in channels))
    raw = tlg5.RAW + struct.pack('<BIII', n, width, height, rows)
    raw += b''.join(struct.pack('<I', len(chunk)) for chunk in blocks) + b''.join(blocks)
    tail = tlg5.ADDALPHA if additive else tlg5.ALPHA
    return tlg5.WRAPPED + struct.pack('<I', len(raw)) + raw + tail


@pytest.mark.parametrize('dims', [(1, 1024, 3), (1025, 1, 1), (255, 23, 4), (47, 21, 64)])
@pytest.mark.parametrize('additive', [False, True])
def test_pixels_across_blocks_and_opaque_alpha(dims, additive):
    width, height, rows = dims
    pixels = bytearray(random.Random(73).randbytes(width * height * 4))
    if additive:
        pixels[3::4] = b'\xff' * (width * height)
    pixels = bytes(pixels)
    raw = _literal_image(width, height, rows, pixels, additive)
    expected = tlg5.Native(width, height, rows, True, pixels, 3 if additive else 4)
    assert tlg5.decode(raw, additive=additive) == expected
    with patch.object(tlg5, '_array_backend', return_value=None):
        assert tlg5.decode(raw, additive=additive) == expected
    modified = bytes([pixels[0] ^ 255]) + pixels[1:]
    rebuilt = tlg5.encode(expected, modified)
    assert tlg5.decode(rebuilt, additive=additive).pixels == modified
