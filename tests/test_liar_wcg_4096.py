# SPDX-License-Identifier: GPL-3.0-only
"""Boundary fixtures generated independently of the native WCG encoder."""
import struct
import pytest
from plugins.vn_liar_plain import wcg, wcg_4096
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def fixture(count, prefix):
    words = tuple(range(count))
    bits = []
    for index in words:
        width = max(1, index.bit_length())
        escape = (1 << prefix) - 1
        bits.append(format(min(width, escape), f'0{prefix}b'))
        if width >= escape:
            bits.append('1' * (width - escape) + '0')
        bits.append(format(index & ((1 << max(1, width - 1)) - 1), f'0{max(1, width - 1)}b'))
    stream = ''.join(bits)
    stream += '0' * (-len(stream) % 8)
    payload = int(stream, 2).to_bytes(len(stream) // 8, 'big')
    palette = struct.pack(f'<{count}H', *words)
    plane = wcg.PLANE.pack(2 * count, len(payload), count, 162) + palette + payload
    raw = wcg.HEADER.pack(wcg.MAGIC, count, 1) + plane + plane
    rgba = b''.join(bytes((n & 255, n >> 8, n & 255, 255 ^ (n >> 8))) for n in words)
    return raw, rgba


@pytest.mark.parametrize('count,prefix', [(4095, 3), (4096, 4), (4097, 4), (4098, 4)])
def test_boundary_stream_full_pixels_edit_and_noop(count, prefix):
    raw, rgba = fixture(count, prefix)
    codec = wcg_4096.LiarWcg4096()
    doc = codec.decode(raw, wcg_4096.CONFIG)
    assert decode_png_rgba(doc.frames[0].png) == (count, 1, rgba)
    assert codec.encode(doc, {}, wcg_4096.CONFIG) is raw
    assert codec.encode(doc, {'image': doc.frames[0].png}, wcg_4096.CONFIG) is raw
    target = b'\x01\x02\x03\x04' + rgba[4:]
    changed = codec.encode(doc, {'image': encode_rgba_png(count, 1, target)}, wcg_4096.CONFIG)
    fresh = codec.decode(changed, wcg_4096.CONFIG)
    assert decode_png_rgba(fresh.frames[0].png) == (count, 1, target)
    assert fresh.state[2] == (162, 162)
    if count in (4096, 4097):
        with pytest.raises(GameAssetError):
            wcg.LiarWcg().decode(raw, wcg.CONFIG)


def test_explicit_variant_rejects_legacy_config_and_truncation():
    raw, _ = fixture(4097, 4)
    codec = wcg_4096.LiarWcg4096()
    with pytest.raises(GameAssetError):
        codec.decode(raw, wcg.CONFIG)
    with pytest.raises(GameAssetError):
        codec.decode(raw[:-1], wcg_4096.CONFIG)
    legacy, expected = fixture(4097, 3)
    assert decode_png_rgba(wcg.LiarWcg().decode(legacy, wcg.CONFIG).frames[0].png)[2] == expected
    with pytest.raises(GameAssetError):
        codec.decode(legacy, wcg_4096.CONFIG)
