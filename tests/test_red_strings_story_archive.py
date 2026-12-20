# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from io import BytesIO
import pytest
from scriptneko.sdk import GameAssetError, encode_rgba_png, decode_png_rgba
from plugins.vn_gamemaker_red_strings.native_story_archive import NativeStoryAndAtlasArchive, VARIANT
from plugins.vn_gamemaker_red_strings.preformat_literals import PreformatLiterals, VARIANT as TEXT
from test_gamemaker_strg_growth import fixture


def test_story_and_image_combined_growth_order_native_fresh_and_opaque_bytes():
    raw = fixture(2589); source = BytesIO(raw); codec = NativeStoryAndAtlasArchive(); cfg = {'variant': VARIANT}
    index = codec.inspect(source, cfg); assert len(index.members) == 3
    captured = {}; order = []
    @contextmanager
    def opening(key):
        order.append(key); out = BytesIO(); yield out; captured[key] = out.getvalue()
    keys = ('string-2588', 'texture-1', 'texture-0'); codec.read_members(source, index, keys, opening, cfg)
    assert order == list(keys)
    fmt = PreformatLiterals(); doc = fmt.parse(captured['string-2588'], {'variant': TEXT})
    changed = fmt.render(doc, {u.key: u.source + ' longer native edit' for u in doc.units}, {'variant': TEXT})
    from plugins.vn_gamemaker_txtr.growing_image import GrowingPNG, VARIANT as IMAGE
    image = GrowingPNG(); native = image.decode(captured['texture-0'], {'variant': IMAGE}); frame = native.frames[0]
    target = encode_rgba_png(frame.width, frame.height, bytes((17, 93, 71, 123)) * (frame.width * frame.height))
    pixels = image.encode(native, {frame.frame_id: target}, {'variant': IMAGE})
    output = BytesIO(); codec.rebuild(source, index, {'texture-0': BytesIO(pixels), 'string-2588': BytesIO(changed)}, output, cfg)
    fresh = codec.inspect(BytesIO(output.getvalue()), cfg); captured.clear(); codec.read_members(BytesIO(output.getvalue()), fresh, keys, opening, cfg)
    assert captured['string-2588'] == changed and decode_png_rgba(captured['texture-0'])[2] == decode_png_rgba(target)[2]
    assert source.getvalue() == raw
    noop = BytesIO(); codec.rebuild(source, index, {}, noop, cfg); assert noop.getvalue() == raw
    bad = changed.replace(b'NF_Default', b'NF_Other')
    with pytest.raises(GameAssetError): codec.rebuild(source, index, {'string-2588': BytesIO(bad)}, BytesIO(), cfg)
    with pytest.raises(GameAssetError): codec.read_members(source, index, ([],), opening, cfg)
