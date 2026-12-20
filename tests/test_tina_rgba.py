"""Owned Unity2017 32-bit StreamingInfo and lossless BC promotion fixtures."""

from io import BytesIO
from dataclasses import replace
import pytest

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.tina_rgba import TinaRgbaImage, TinaRgbaBundle, UNITY
from plugins.vn_unity_container.bundle_textures import RangeReader
from tests.test_tina_native_rasters import owned_source


@pytest.mark.parametrize("fmt", [10, 12, 4])
def test_arbitrary_colors_exact_streamed_native_growth(fmt):
    codec, image = TinaRgbaBundle(), TinaRgbaImage()
    cfg, icfg = {"variant": codec.variant}, image.image_config()
    source = BytesIO(owned_source(fmt))
    index = codec.inspect(source, cfg)
    assert len(index.members) == 1
    member = index.members[0]
    projected = BytesIO()
    codec.read_member(source, index, member.key, projected, cfg)
    doc = image.decode(projected.getvalue(), icfg)
    assert image.encode(doc, {}, icfg) == projected.getvalue()
    target = bytes((23, 61, 117, 39)) * 4
    raw = image.encode(
        doc, {doc.frames[0].frame_id: encode_rgba_png(2, 2, target)}, icfg
    )
    output = BytesIO()
    codec.rebuild(source, index, {member.key: BytesIO(raw)}, output, cfg)
    fresh = codec.inspect(output, cfg)
    assert [(m.key, m.name) for m in fresh.members] == [
        (m.key, m.name) for m in index.members
    ]
    result = BytesIO()
    codec.read_member(output, fresh, member.key, result, cfg)
    after = image.decode(result.getvalue(), icfg)
    assert after.state.original_format == 4
    assert decode_png_rgba(after.frames[0].png)[2] == target
    # Original compressed data is retained, with changed native nodes appended.
    oldnodes = codec.streams(
        RangeReader(source, codec.bundle, index.state.bundle_index),
        index.state.bundle_index,
    )
    newnodes = codec.streams(
        RangeReader(output, codec.bundle, fresh.state.bundle_index),
        fresh.state.bundle_index,
    )
    resource = next(n for n in oldnodes if n.endswith(".resS"))
    before = oldnodes[resource].read(65536)
    assert newnodes[resource].read(len(before)) == before


def test_forged_snapshot_and_wrong_label_rejected():
    image = TinaRgbaImage()
    with pytest.raises(GameAssetError):
        image.validate_config({"variant": image.variant, "unity_version": "2019.3.6f1"})
