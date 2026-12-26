"""Synthetic unpacked, single-plane Amaterasu GRP members only."""

from dataclasses import replace
import struct
from zlib import crc32

import pytest

from plugins.vn_rugp.grp import GrpImage
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import GameAssetError, PluginContext, decode_png_rgba, encode_rgba_png, parse_png_chunks
from scriptneko.sdk.testing import exercise


_CONFIG = {"variant": "amaterasu-grp-bgra32-v1"}
_CODEC = GrpImage()
_NATIVE = bytes.fromhex("0b 0a 09 00  0f 0e 0d ff  03 02 01 04  07 06 05 80")
_RGBA = bytes.fromhex("01 02 03 04  05 06 07 80  09 0a 0b 00  0d 0e 0f ff")


def _raw(x=-7, y=8, width=2, height=2):
    return struct.pack("<4shhhh", b"GRP\0", x, y, width, height) + _NATIVE


def _with_offset(png, x, y, unit=0):
    data = struct.pack(">4siiB", b"oFFs", x, y, unit)
    return png[:33] + struct.pack(">I", 9) + data + struct.pack(">I", crc32(data)) + png[33:]


@pytest.mark.parametrize(("x", "y"), [(0, 0), (0, -13), (11, 0), (-32768, 32767)])
def test_grp_offsets_vertical_origin_transparent_rgb_and_noop(x, y):
    raw = _raw(x, y)
    doc = _CODEC.decode(raw, _CONFIG)
    frame, = doc.frames
    assert _CODEC.codec_id == "vn_rugp:grp"
    assert decode_png_rgba(frame.png) == (2, 2, _RGBA)
    offsets = [data for kind, data, _ in parse_png_chunks(frame.png)[3] if kind == b"oFFs"]
    assert offsets == ([struct.pack(">iiB", x, y, 0)] if x or y else [])
    assert _CODEC.encode(doc, {}, _CONFIG) == raw
    assert _CODEC.encode(doc, {frame.frame_id: frame.png}, _CONFIG) == raw


def test_grp_fresh_registry_and_sdk_roundtrip_without_png_offset():
    assets = GameAssetRegistry()
    assets.register_image_codec(_CODEC)
    doc = assets.decode(_CODEC.codec_id, _raw(), _CONFIG)
    edited = bytes.fromhex("ca fe ba 00") + _RGBA[4:]
    replacements = {doc.frames[0].frame_id: encode_rgba_png(2, 2, edited)}
    changed = assets.encode(doc, replacements, _CONFIG)
    assert changed == _raw()[:20] + bytes.fromhex("ba fe ca 00") + _raw()[24:]
    reread = GrpImage().decode(changed, _CONFIG)
    assert reread.frames[0].png == _with_offset(encode_rgba_png(2, 2, edited), -7, 8)
    ctx = PluginContext("vn_rugp")
    ctx.register_image_codec(_CODEC)
    assert exercise(ctx, images=[(_CODEC.codec_id, _raw(), _CONFIG, replacements)]) == [changed]


@pytest.mark.parametrize("raw", [
    b"", _raw()[:11], b"ZGRP" + _raw()[4:], b"GRP1" + _raw()[4:],
    _raw()[:-1], _raw() + b"\0", _raw(width=0), _raw(height=-1),
    _raw(width=8193), _raw(height=8193), _raw(width=4096, height=4096),
])
def test_only_exact_bounded_plane_is_accepted(raw):
    with pytest.raises(GameAssetError):
        _CODEC.decode(raw, _CONFIG)


def test_foreign_offsets_units_and_frames_are_rejected():
    doc = _CODEC.decode(_raw(), _CONFIG)
    png = encode_rgba_png(2, 2, _RGBA)
    for edit in (_with_offset(png, 8, -7), _with_offset(png, -7, 8, 1),
                 _with_offset(doc.frames[0].png, -7, 8), png + b"\0",
                 encode_rgba_png(4, 1, _RGBA), b"bad"):
        with pytest.raises(GameAssetError):
            _CODEC.encode(doc, {doc.frames[0].frame_id: edit}, _CONFIG)
    with pytest.raises(GameAssetError):
        _CODEC.encode(doc, {"missing": png}, _CONFIG)
    with pytest.raises(GameAssetError):
        _CODEC.decode(_raw(), {"variant": "zgrp"})
    for foreign in (replace(doc, raw=_raw(3, 5)), replace(doc, state="changed"),
                    replace(doc, frames=(replace(doc.frames[0], png=png),))):
        with pytest.raises(GameAssetError):
            _CODEC.encode(foreign, {}, _CONFIG)
