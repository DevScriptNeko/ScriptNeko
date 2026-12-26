"""Tiny hand-packed Cr6Ti regression vectors. No game files."""
from dataclasses import replace
import struct
import pytest

from plugins.vn_rugp.cr6ti import CONFIG, Cr6TiImage, LsbBitWriter
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def registry():
    result = GameAssetRegistry()
    result.register_image_codec(Cr6TiImage())
    return result


def plain(kind=3, width=1, height=1, payload=b'\0\0', flags=7):
    header = bytearray(44)
    header[:3] = bytes((0, 4, 69))
    struct.pack_into('<HHhhHH', header, 6, width, height, 0, 0, width, height)
    header[18:30] = bytes((kind, 3 if kind == 3 else 6, 129, 0, flags, 7, 7, 7, 0, 8, 0, 5))
    struct.pack_into('<I', header, 32, len(payload))
    return bytes(header) + payload + bytes(2)


def decode(raw):
    return registry().decode(Cr6TiImage.codec_id, raw, CONFIG)


def rgba(d):
    return decode_png_rgba(d.frames[0].png)[2]


def edit(d, value):
    w, h = d.frames[0].width, d.frames[0].height
    return registry().encode(d, {'image': encode_rgba_png(w, h, bytes(value))}, CONFIG)


@pytest.mark.parametrize('kind,flags', [(2, 7), (2, 15), (3, 7)])
def test_exact_color_change_and_fresh_roundtrip(kind, flags):
    raw = plain(kind, flags=flags)
    d = decode(raw)
    assert rgba(d) == bytes([0, 0, 0, 0 if kind == 3 else 255])
    assert registry().encode(d, {}, CONFIG) == raw == edit(d, rgba(d))
    pixels = bytes([40, 50, 60, 128 if kind == 3 else 255])
    result = edit(d, pixels)
    assert result[:32] == raw[:32] and result[36:44] == raw[36:44]
    assert rgba(decode(result)) == pixels


def test_copy_from_previous_row_does_not_spread_the_edit():
    # 00 0 0 0 = one opaque black literal, 01 = a copy from above.
    raw = plain(2, 1, 2, b'\x40\0')
    before = decode(raw)
    assert rgba(before) == b'\0\0\0\xff' * 2
    new = bytes((24, 16, 8, 255, 0, 0, 0, 255))
    assert rgba(decode(edit(before, new))) == new


def test_alpha_runs_offsets_and_outside_rectangle():
    bw = LsbBitWriter()
    bw.signed(0)
    bw.unsigned(2)
    raw = bytearray(plain(3, 3, 1, bw.finish()))
    struct.pack_into('<HHhh', raw, 6, 5, 2, 1, 1)
    d = decode(bytes(raw))
    pixel = bytes((14, 26, 6, 255))
    new = bytes(24) + pixel + bytes(4) + pixel + bytes(4)
    assert rgba(decode(edit(d, new))) == new
    with pytest.raises(GameAssetError):
        edit(d, pixel + new[4:])


@pytest.mark.parametrize('bad', [
    plain()[:-1], plain() + b'\0', plain(flags=4), plain(width=0),
    plain(height=8193), plain(width=8192, height=8192), plain(payload=b'\0'),
    plain(payload=b'\0\x80'), plain(payload=b'\xff\xff'), plain(payload=bytes(4)),
    plain()[:-1] + b'\1', b'\0\4E', bytes(46),
])
def test_bad_streams(bad):
    with pytest.raises(GameAssetError):
        decode(bad)


def test_refuse_loss_or_snapshot_change():
    d = decode(plain())
    for bad in ((1, 2, 3, 255), (0, 0, 0, 7), (12, 0, 0, 0)):
        with pytest.raises(GameAssetError):
            edit(d, bad)
    with pytest.raises(GameAssetError):
        registry().encode(replace(d, state='stale'), {}, CONFIG)
    with pytest.raises(GameAssetError):
        registry().encode(replace(d, frames=decode(plain(2)).frames), {}, CONFIG)
    with pytest.raises(GameAssetError):
        registry().encode(d, {'image': encode_rgba_png(2, 1, bytes(8))}, CONFIG)
    with pytest.raises(GameAssetError):
        registry().decode(d.codec_id, d.raw, {})
