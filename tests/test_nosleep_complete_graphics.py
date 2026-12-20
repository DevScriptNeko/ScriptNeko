# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack
import pytest
from plugins.vn_unity_container.nosleep_complete import (
    NoSleepAllInline,
    NoSleepAllRaw,
    NoSleepAllLargeStorage,
    UNITY,
)
from plugins.vn_unity_container.nosleep_textures import NoSleepTextureLayout
from plugins.vn_unity_container.circus_storage import CONFIG, Patch
from plugins.vn_unity_container.bundle_textures import RangeReader
from plugins.vn_unity_container.archive import MAX_MEMBER
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from tests.test_rewrite_unity_serialized import fixture, text
from tests.test_mermaid_large import owned_bundle


def texture(fmt):
    pixels = {1: b"\x81", 3: b"\x10\x20\x30", 4: b"\x10\x20\x30\x40"}[fmt]
    header = text("Owned") + bytes(4)
    header += pack("<6i", 1, 1, len(pixels), 0, fmt, 1)
    header += bytes(4) + text("") + b"\1\0\0\0"
    header += pack("<3i", 0, 1, 2) + bytes(32) + pack("<2i", 0, len(pixels))
    return header + pixels + bytes(-len(pixels) % 4) + bytes(16)


@pytest.mark.parametrize("fmt", (1, 3, 4))
def test_streaming_flag_and_native_inline_vector_alignment_roundtrip(fmt):
    raw_texture = texture(fmt)
    with pytest.raises(GameAssetError):
        NoSleepTextureLayout.describe_texture(raw_texture, UNITY, len(raw_texture))
    raw, _, _ = fixture(
        [(1, 28, raw_texture), (2, 49, b"Owned opaque payload")],
        version=22,
        unity_version=UNITY,
    )
    source = BytesIO(raw)
    archive = NoSleepAllInline()
    cfg = {"variant": archive.variant}
    index = archive.inspect(source, cfg)
    assert len(index.members) == 1
    same = BytesIO()
    archive.rebuild(source, index, {}, same, cfg)
    assert same.getvalue() == raw
    body = BytesIO()
    archive.read_member(source, index, index.members[0].key, body, cfg)
    image = NoSleepAllRaw()
    image_cfg = {"variant": image.variant, "unity_version": UNITY}
    before = image.decode(body.getvalue(), image_cfg)
    width, height, pixels = decode_png_rgba(before.frames[0].png)
    changed = bytearray(pixels)
    changed[3 if fmt == 1 else 0] ^= 1
    replacement = image.encode(
        before,
        {before.frames[0].frame_id: encode_rgba_png(width, height, bytes(changed))},
        image_cfg,
    )
    output = BytesIO()
    archive.rebuild(
        source, index, {index.members[0].key: BytesIO(replacement)}, output, cfg
    )
    fresh_source = BytesIO(output.getvalue())
    fresh = archive.inspect(fresh_source, cfg)
    fresh_body = BytesIO()
    archive.read_member(fresh_source, fresh, fresh.members[0].key, fresh_body, cfg)
    actual = image.decode(fresh_body.getvalue(), image_cfg)
    assert decode_png_rgba(actual.frames[0].png)[2] == bytes(changed)
    assert source.getvalue() == raw
    with pytest.raises(GameAssetError):
        image.decode(body.getvalue()[:-1] + b"X", image_cfg)


def test_private_large_gate_and_fixed_block_writer(monkeypatch):
    raw, plain, start = owned_bundle()
    raw = raw.replace(b"6000.0.46f1", UNITY.encode())
    codec = NoSleepAllLargeStorage()
    assert MAX_MEMBER == 256 * 1024**2
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(raw))
    monkeypatch.setattr(codec, "inspect", lambda source: codec._inspect(source, CONFIG))
    source = BytesIO(raw)
    original = codec.inspect(source)
    output = BytesIO()
    codec.rebuild_blocks(
        source,
        original.state,
        (Patch(start + 2, start + 5, BytesIO(b"NEW"), 0),),
        output,
    )
    after = codec.inspect(BytesIO(output.getvalue()))
    expected = plain[: start + 2] + b"NEW" + plain[start + 5 :]
    assert (
        RangeReader(BytesIO(output.getvalue()), codec, after).read(0, len(expected))
        == expected
    )
    assert after.state.nodes == original.state.nodes
    assert after.state.data_start % 16 == 0
