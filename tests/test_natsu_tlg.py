# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten straight-alpha and opaque TLG6 streams, without game resources."""
from struct import pack

import pytest

from plugins.vn_kirikiri import natsu_tlg, tlg5, tlg6
from scriptneko.sdk import GameAssetError


def _zero_plane(samples):
    # A single run of zero residuals with gamma-coded length, LSB order.
    depth = samples.bit_length() - 1
    bits = 2 * depth + 2
    word = (1 << (depth + 1)) + ((samples - (1 << depth)) << (depth + 2))
    return pack('<I', bits) + word.to_bytes((bits + 7) // 8, 'little')


def _flat(width=96, height=96, channels=3, wrapped=False):
    selectors = bytes(((width + 7) // 8) * ((height + 7) // 8))
    # Literal flags for a selector table composed entirely of MED predictors.
    stream = b''.join(b'\0' + selectors[i:i + 8] for i in range(0, len(selectors), 8))
    strips = [_zero_plane(width * min(8, height - y)) for y in range(0, height, 8)]
    raw = (b'TLG6.0\0raw\x1a' + bytes([channels, 0, 0, 0])
           + pack('<4I', width, height, max(p[0] for p in strips), len(stream)) + stream
           + b''.join(p * channels for p in strips))
    if wrapped:
        return tlg5.WRAPPED + pack('<I', len(raw)) + raw + tlg5.ALPHA
    return raw


@pytest.mark.parametrize('width,height,channels,wrap', [
    (96, 96, 3, False), (48, 24, 4, False),
    (560, 120, 4, True), (150, 40, 4, True),
])
def test_natsu_literal_planes_and_fresh_roundtrip(width, height, channels, wrap):
    raw = _flat(width, height, channels, wrap)
    assert natsu_tlg.candidate(raw)
    native = natsu_tlg.decode(raw)
    assert (native.width, native.height, native.channels, native.wrapped) == (width, height, channels, wrap)
    expected = (b'\0\0\0\xff' if channels == 3 else bytes(4)) * (width * height)
    assert native.pixels == expected
    assert natsu_tlg.encode(raw, expected) == raw
    edited = bytearray(expected)
    # Opposite corners, the last column of a partial strip, and an 8-row boundary.
    for index in (0, 8 * width - 1, 8 * width, height * width - 1):
        edited[4 * index:4 * index + 4] = bytes([133, 16, 9, 255 if channels == 3 else 37])
    result = natsu_tlg.encode(raw, bytes(edited))
    natsu_tlg.verify_edit(raw, result)
    fresh = natsu_tlg.decode(result)
    assert fresh.pixels == edited
    assert fresh.wrapped == wrap and fresh.channels == channels
    if wrap:
        assert result.endswith(tlg5.ALPHA)
    body = natsu_tlg._parts(result)[0]
    assert tuple(tlg6.decode(body, planes=channels)[0, 0]) == (9, 16, 133, 255 if channels == 3 else 37)


def test_tlg6_rgb_is_explicit_and_never_accepts_transparency():
    raw = _flat()
    with pytest.raises(GameAssetError):
        tlg6.decode(raw)
    with pytest.raises(GameAssetError):
        tlg6.decode(raw, planes=True)
    pixels = natsu_tlg.decode(raw).pixels
    for target in (pixels[:3] + b'\xfe' + pixels[4:], pixels[:-1], bytearray(pixels)):
        with pytest.raises(GameAssetError):
            natsu_tlg.encode(raw, target)
    rgba = _flat(48, 24, 4)
    assert not tlg6.decode(rgba).any()
    with pytest.raises(GameAssetError):
        tlg6.decode(rgba, planes=3)
    with pytest.raises(GameAssetError):
        natsu_tlg.verify_edit(raw, rgba)


def test_tlg6_rejects_foreign_or_invalid_wrappers():
    wrapped = _flat(150, 40, 4, True)
    for bad in (wrapped[:-1], wrapped + b'\0', wrapped[:-len(tlg5.ALPHA)] + tlg5.ADDALPHA,
                wrapped[:11] + pack('<I', 20) + wrapped[15:], _flat(96, 96, 3, True),
                _flat(150, 40, 4, False), _flat(48, 24, 3), _flat(96, 96, 4), b''):
        assert not natsu_tlg.candidate(bad)
        with pytest.raises(GameAssetError):
            natsu_tlg.decode(bad)


def test_tlg6_rejects_truncation_selector_and_extension():
    raw = _flat()
    at = tlg6.split(raw, planes=3)[3]
    for bad in (raw[:-1], raw + b'\0', raw[:12] + b'\1' + raw[13:],
                raw[:23] + bytes(4) + raw[27:], raw[:32] + b'\xff' + raw[33:],
                raw[:at] + pack('<I', 0xffffffff) + raw[at + 4:]):
        with pytest.raises(GameAssetError):
            natsu_tlg.decode(bad)
