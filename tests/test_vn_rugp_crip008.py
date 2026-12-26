"""Synthetic, standalone CRip008 records. No game files or container operations."""

from dataclasses import replace
import struct

import pytest

from plugins.vn_rugp.crip008 import Crip008Image
from scriptneko.sdk import GameAssetError, PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.sdk.testing import exercise


_CONFIG = {"variant": "crip008-kind2-v81-flags7-v1"}
_CODEC = Crip008Image()


def _record(payload=b"\0", width=1, height=1, bits=6):
    header = bytearray(41)
    header[:3] = b"\0\4E"
    struct.pack_into("<HHhhHHBBHBBBB", header, 6, width, height, 0, 0, width, height, 2, 6, 129, 7,
                     bits, bits, bits)
    struct.pack_into("<I", header, 29, len(payload))
    return bytes(header) + payload


@pytest.mark.parametrize(("bits", "rgb"), [(6, (3, 3, 7)), (7, (1, 1, 3)), (8, (0, 0, 1))])
def test_crip008_blue_literal_repeat_and_copy_above(bits, rgb):
    # First row: 1 literal, no copy, G+0 B+1 R+0, 1 repeat.
    # Second row: 1 literal copied from above, 1 repeat.
    raw = _record(bytes((0b00010000, 0b01000000)), 2, 2, bits)
    doc = _CODEC.decode(raw, _CONFIG)
    frame, = doc.frames
    assert decode_png_rgba(frame.png) == (2, 2, bytes((*rgb, 255)) * 4)
    assert _CODEC.encode(doc, {}, _CONFIG) == raw
    assert _CODEC.encode(doc, {"image": frame.png}, _CONFIG) == raw


def test_crip008_full_rgb_literal_write_reopens_preserving_metadata():
    # Opaque black, 4 pixels: one literal then repeat count 3.
    raw = _record(bytes((0b00000110,)), 4, 1)
    doc = _CODEC.decode(raw, _CONFIG)
    rgba = bytes.fromhex("ff00faff 00ff00ff 000001ff a5c399ff")
    edits = {"image": encode_rgba_png(4, 1, rgba)}
    changed = _CODEC.encode(doc, edits, _CONFIG)
    assert changed[:23] == raw[:23]
    assert changed[23:26] == b"\x08\x08\x08"
    assert changed[26:29] == raw[26:29] and changed[33:41] == raw[33:41]
    assert struct.unpack_from("<I", changed, 29)[0] == len(changed) - 41
    assert decode_png_rgba(Crip008Image().decode(changed, _CONFIG).frames[0].png) == (4, 1, rgba)
    context = PluginContext("vn_rugp")
    context.register_image_codec(_CODEC)
    assert exercise(context, images=[(_CODEC.codec_id, raw, _CONFIG, edits)]) == [changed]


@pytest.mark.parametrize("record", [
    b"bad", _record()[:-1], _record() + b"\0", _record(b""), _record(b"\0\0"),
    _record(b"\x01"), _record(b"\xff" * 5), _record(b"\x80"), _record(b"\x04", width=2),
    _record(bits=5), _record(width=0), _record(width=4096, height=4096),
])
def test_crip008_invalid_records_and_unconsumed_bits(record):
    with pytest.raises(GameAssetError):
        _CODEC.decode(record, _CONFIG)


@pytest.mark.parametrize(("offset", "value"), [(0, 1), (10, 1), (14, 0), (18, 3), (19, 3),
                                               (20, 0), (22, 8), (24, 7)])
def test_crip008_excludes_unverified_variants(offset, value):
    raw = bytearray(_record())
    raw[offset] = value
    with pytest.raises(GameAssetError):
        _CODEC.decode(bytes(raw), _CONFIG)


def test_crip008_no_alpha_geometry_snapshot_or_configuration_changes():
    doc = _CODEC.decode(_record(), _CONFIG)
    with pytest.raises(GameAssetError):
        _CODEC.decode(doc.raw, {})
    with pytest.raises(GameAssetError):
        _CODEC.encode(replace(doc, state=True), {}, _CONFIG)
    for edit in ({"other": doc.frames[0].png}, {"image": encode_rgba_png(1, 1, b"\0" * 4)},
                 {"image": encode_rgba_png(2, 1, b"\xff" * 8)}):
        with pytest.raises(GameAssetError):
            _CODEC.encode(doc, edit, _CONFIG)
