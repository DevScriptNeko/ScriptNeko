# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack
import pytest
from plugins.vn_unity_container.buried_native_graphics import (
    BuriedNativeInlineRoot,
    BuriedNativeRaw,
    UNITY,
)
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_unity_serialized import fixture


def owned():
    name = b"Owned inline"
    prefix = pack("<I", len(name)) + name + bytes(-len(name) % 4)
    prefix += pack("<iB", -1, 0)
    prefix += bytes(-len(prefix) % 4)
    prefix += (
        pack("<iiiii", 2, 2, 16, 4, 1)
        + bytes(4)
        + pack("<ii", 1, 2)
        + bytes(32)
        + pack("<i", 16)
    )
    pixels = bytes((10, 20, 30, 255)) * 4
    texture = prefix + pixels + bytes(12)
    raw, _, _ = fixture(
        [(1, 28, texture), (2, 49, b"Owned opaque text")], unity_version=UNITY
    )
    return raw


def test_single_physical_root_preserves_native_texture_and_opaque_objects():
    raw = owned()
    source = BytesIO(raw)
    c = BuriedNativeInlineRoot()
    cfg = {"variant": c.variant}
    index = c.inspect(source, cfg)
    assert len(index.members) == 1
    out = BytesIO()
    c.rebuild(source, index, {}, out, cfg)
    assert out.getvalue() == raw
    projected = BytesIO()
    c.read_member(source, index, index.members[0].key, projected, cfg)
    image = BuriedNativeRaw().decode(
        projected.getvalue(),
        {"variant": BuriedNativeRaw.variant, "unity_version": UNITY},
    )
    assert len(image.frames) == 1 and (
        image.frames[0].width,
        image.frames[0].height,
    ) == (2, 2)
    assert source.getvalue() == raw


def test_single_root_rejects_source_mutation_and_nonzero_empty_stream():
    raw = owned()
    source = BytesIO(raw)
    c = BuriedNativeInlineRoot()
    cfg = {"variant": c.variant}
    index = c.inspect(source, cfg)
    source.seek(-1, 2)
    source.write(b"X")
    with pytest.raises(GameAssetError):
        c.read_member(source, index, index.members[0].key, BytesIO(), cfg)
    texture = BytesIO()
    fresh = BytesIO(raw)
    idx = c.inspect(fresh, cfg)
    c.read_member(fresh, idx, idx.members[0].key, texture, cfg)
    broken = texture.getvalue()[:-1] + b"X"
    with pytest.raises(GameAssetError):
        BuriedNativeRaw().decode(
            broken, {"variant": BuriedNativeRaw.variant, "unity_version": UNITY}
        )
