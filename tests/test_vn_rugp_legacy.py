# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic 8x8 grayscale CRip007 records, independent of the encoder."""

from dataclasses import replace
import struct

import pytest

from plugins.vn_rugp.legacy import LegacyImage
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


_CONFIG = {"variant": "crip007-gray-v1"}


def _record(row="001000011110", depth=6):
    # One literal with delta +1, repeat the pixel seven times, for eight rows.
    payload = int(row * 8, 2).to_bytes(len(row), "big")
    header = bytearray(40)
    header[:3] = b"\0\4E"
    struct.pack_into("<6H", header, 6, 8, 8, 0, 0, 8, 8)
    header[18:30] = bytes([2, 6, 129, 0, 3, 0, 0, 1, depth, depth, depth, 4])
    struct.pack_into("<I", header, 32, len(payload))
    return bytes(header) + payload


@pytest.mark.parametrize(("depth", "shade"), [(6, 7), (8, 1)])
def test_native_noop_gray_precision_and_opaque_alpha(depth, shade):
    raw = _record(depth=depth)
    codec = LegacyImage()
    doc = codec.decode(raw, _CONFIG)
    png = doc.frames[0].png
    assert decode_png_rgba(png) == (8, 8, bytes([shade] * 3 + [255]) * 64)
    assert codec.encode(doc, {}, _CONFIG) == raw
    assert codec.encode(doc, {"image": png}, _CONFIG) == raw


def test_fresh_read_changed_grayscale_and_alignment():
    raw = _record("101010011111111")
    doc = LegacyImage().decode(raw, _CONFIG)
    assert decode_png_rgba(doc.frames[0].png)[2] == b"\0\0\0\xff" * 64
    rgba = b"".join(bytes([n, n, n, 255]) for n in (0, 1, 255, 38, 38, 38, 38, 38) * 8)
    rebuilt = LegacyImage().encode(doc, {"image": encode_rgba_png(8, 8, rgba)}, _CONFIG)
    assert rebuilt[:26] == raw[:26] and rebuilt[26:29] == b"\x08" * 3
    assert len(rebuilt) == 40 + struct.unpack_from("<I", rebuilt, 32)[0]
    fresh = LegacyImage().decode(rebuilt, _CONFIG)
    assert decode_png_rgba(fresh.frames[0].png) == (8, 8, rgba)
    assert LegacyImage().encode(fresh, {}, _CONFIG) == rebuilt


@pytest.mark.parametrize("bad", [
    b"bad", _record()[:-1], _record() + b"\0", _record(depth=7), _record("1"),
    _record("0010000111100"), _record("0001"), _record("001100011110"),
    _record("10101010"), b"bad" + _record()[3:],
])
def test_invalid_unsupported_and_overlong_payloads(bad):
    with pytest.raises(GameAssetError):
        LegacyImage().decode(bad, _CONFIG)


def test_reject_color_alpha_dimensions_snapshot_and_wrong_variant():
    codec = LegacyImage()
    doc = codec.decode(_record(), _CONFIG)
    for bad in (encode_rgba_png(8, 8, b"\x01\0\0\xff" * 64),
                encode_rgba_png(8, 8, bytes(256)), encode_rgba_png(1, 1, bytes(4))):
        with pytest.raises(GameAssetError):
            codec.encode(doc, {"image": bad}, _CONFIG)
    with pytest.raises(GameAssetError):
        codec.decode(_record(), {})
    with pytest.raises(GameAssetError):
        codec.encode(replace(doc, state=1), {}, _CONFIG)
