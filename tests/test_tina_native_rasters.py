"""Owned Unity2017 CAB/resS and exact raster block writer fixtures."""

from io import BytesIO
from struct import pack, pack_into
import pytest

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.circus_storage import pack as compress
from plugins.vn_unity_container.tina_native import (
    TinaNativeArchive,
    TinaNativeRaw,
    UNITY,
)
from tests.test_rewrite_unity_serialized import fixture, text


def bundle(cab, resource, *, engine=UNITY):
    name = b"CAB-" + b"1" * 32
    plain = cab + resource
    packed = compress(plain)
    metadata = bytes(16) + pack(">I", 1) + pack(">IIH", len(plain), len(packed), 3)
    metadata += pack(">I", 2) + pack(">qqI", 0, len(cab), 4) + name + b"\0"
    metadata += pack(">qqI", len(cab), len(resource), 0) + name + b".resS\0"
    directory = compress(metadata)
    prefix = b"UnityFS\0" + pack(">I", 6) + b"5.x.x\0" + engine.encode() + b"\0"
    field = len(prefix)
    raw = bytearray(
        prefix
        + pack(">QIII", 0, len(directory), len(metadata), 0x43)
        + directory
        + packed
    )
    pack_into(">Q", raw, field, len(raw))
    return bytes(raw)


def owned_source(fmt=4):
    pixels = (
        pack("<HHI", 65535, 0, 0x55555555)
        if fmt == 10
        else (
            bytes((255, 0)) + bytes(6) + pack("<HHI", 65535, 0, 0x55555555)
            if fmt == 12
            else bytes((10, 20, 30, 255)) * 4
        )
    )
    raw = text("owned") + pack("<iB", 4, 0)
    raw += bytes(-len(raw) % 4)
    raw += pack("<5i", 2, 2, len(pixels), fmt, 1) + b"\0"
    raw += bytes(-len(raw) % 4)
    raw += pack("<ii", 1, 2) + bytes(32)
    raw += pack("<iII", 0, 3, len(pixels)) + text("CAB-" + "1" * 32 + ".resS")
    cab, _, _ = fixture([(1, 28, raw), (2, 1, b"owned opaque")], unity_version=UNITY)
    return bundle(cab, b"PRE" + pixels + b"OWNED-TAIL")


def test_native_stream_rebuild_keeps_resource_prefix_and_geometry():
    source = BytesIO(owned_source())
    archive, codec = TinaNativeArchive(), TinaNativeRaw()
    cfg = {"variant": archive.variant}
    index = archive.inspect(source, cfg)
    assert len(index.members) == 1
    member = index.members[0]
    out = BytesIO()
    archive.read_member(source, index, member.key, out, cfg)
    icfg = {"variant": codec.variant, "unity_version": UNITY}
    image = codec.decode(out.getvalue(), icfg)
    frame = image.frames[0]
    width, height, pixels = decode_png_rgba(frame.png)
    target = encode_rgba_png(width, height, bytes((90, 80, 70, 255)) * (width * height))
    replacement = codec.encode(image, {frame.frame_id: target}, icfg)
    output = BytesIO()
    archive.rebuild(source, index, {member.key: BytesIO(replacement)}, output, cfg)
    fresh = archive.inspect(output, cfg)
    projected = BytesIO()
    archive.read_member(output, fresh, member.key, projected, cfg)
    assert projected.getvalue() == replacement
    assert fresh.state.outer.state.nodes == index.state.outer.state.nodes
    noop = BytesIO()
    archive.rebuild(source, index, {}, noop, cfg)
    assert noop.getvalue() == source.getvalue()


def test_other_player_label_and_alias_outputs_rejected():
    archive = TinaNativeArchive()
    cfg = {"variant": archive.variant}
    with pytest.raises(GameAssetError):
        archive.inspect(
            BytesIO(bundle(b"opaque", b"resource", engine="2017.4.5f1")), cfg
        )
    source = BytesIO(owned_source())
    index = archive.inspect(source, cfg)
    with pytest.raises(GameAssetError):
        archive.rebuild(source, index, {}, source, cfg)


def test_opaque_resource_change_invalidates_captured_index():
    archive = TinaNativeArchive()
    cfg = {"variant": archive.variant}
    raw = owned_source()
    source = BytesIO(raw)
    index = archive.inspect(source, cfg)
    altered = bytearray(raw)
    altered[-1] ^= 1
    with pytest.raises(GameAssetError):
        archive.read_member(
            BytesIO(bytes(altered)), index, index.members[0].key, BytesIO(), cfg
        )
