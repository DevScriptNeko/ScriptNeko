"""Synthetic Success HD planes, stream preservation and exact picker precedence."""
from io import BytesIO

import pytest

from plugins.resource_akai_stream.loose import Streams
from plugins.resource_akai_stream.planes import TexturePlanes
from plugins.vn_unity_container.extended_bundle import LargeSpriteBundle, PlainUnityFSArchiveCodec
from scriptneko.adapters.game_library_profile_selection import superseded_selections
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


@pytest.mark.parametrize('kind,size,color', [
    (1, 16, b'\xff\xff\xff\x41'),
    (3, 48, b'\x11\x33\x55\xff'),
    (4, 64, b'\x11\x33\x55\x7f'),
    (10, 8, b'\xff'*4),
    (10, 8, b'\x00'*4),
    (12, 16, b'\xff\xff\xff\x41'),
])
def test_exact_pixels_and_unedited_plane(kind, size, color):
    codec = TexturePlanes()
    cfg = {'layout': f'0,4,4,{kind}|{size+1},1,1,1'}
    body = bytes(size) + b'\x7e\x55'
    doc = codec.decode(body, cfg)
    assert codec.encode(doc, {}, cfg) == body
    frame = doc.frames[0]
    edited = codec.encode(doc, {frame.frame_id: encode_rgba_png(4, 4, color*16)}, cfg)
    assert edited != body and edited[size:] == body[size:]
    first, second = codec.decode(edited, cfg).frames
    assert decode_png_rgba(first.png) == (4, 4, color*16)
    assert second == doc.frames[1]


def test_bc1_no_silent_quantization_or_reversal():
    codec = TexturePlanes()
    cfg = {'layout': '0,4,8,10'}
    doc = codec.decode(bytes(16), cfg)
    key = doc.frames[0].frame_id
    target = b'\xff'*64 + b'\x00\x00\x00\xff'*16
    result = codec.encode(doc, {key: encode_rgba_png(4, 8, target)}, cfg)
    assert result[:8] == bytes(8) and result[8:] != bytes(8)
    assert decode_png_rgba(codec.decode(result, cfg).frames[0].png)[2] == target
    with pytest.raises(GameAssetError):
        codec.encode(doc, {key: encode_rgba_png(4, 8, b'\x01\x34\x56\xff'*32)}, cfg)


@pytest.mark.parametrize('layout', ['0,1,1,1|0,1,1,1', '16,1,1,1', '0,0,1,4', '0,1,1,20', '0,9217,1,4'])
def test_bad_layout(layout):
    with pytest.raises(GameAssetError):
        TexturePlanes().validate_config({'layout': layout})


def test_stream_exact_ranges_only():
    source = BytesIO(b'abxcd')
    codec = Streams()
    cfg = {'groups': ['0,1,1,1|2,1,1,1', '0,2,1,1']}
    index = codec.inspect(source, cfg)
    out = BytesIO()
    codec.rebuild(source, index, {'0': BytesIO(b'zbq')}, out, cfg)
    assert out.getvalue() == b'zbqcd'
    for change in (b'aac', b'ab', b'abcd'):
        with pytest.raises(GameAssetError):
            codec.rebuild(source, index, {'0': BytesIO(change)}, BytesIO(), cfg)
    with pytest.raises(GameAssetError):
        codec.rebuild(BytesIO(b'abcde'), index, {}, BytesIO(), cfg)
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {}, source, cfg)


def test_ratio_exception_does_not_apply_to_other_data():
    for provider in (PlainUnityFSArchiveCodec(), LargeSpriteBundle()):
        assert not provider._ratio_allowed(BytesIO(bytes(28266)), 0, 28266, 32616444, 65)


@pytest.mark.parametrize('slug,app,count,total', [
    ('akaiito', '2097740', 608, 3150), ('aoishiro', '2097750', 903, 6841),
])
def test_picker_requires_identical_install_and_all_pins(slug, app, count, total):
    legacy = (f'profile_{slug}_en:steam-{app}-english', '1.0.0', 'dir', set(range(count)))
    ident = f'profile_{slug}_combined:steam-{app}-combined'
    new = (ident, '1.0.0', 'dir', set(range(total)))
    assert superseded_selections({'old': legacy, 'new': new}, {}) == {'old'}
    assert not superseded_selections({'old': legacy}, {})
    for mismatch in [
        (ident, '1.0.0', 'other', new[3]), (ident, '1.0.1', 'dir', new[3]),
        (*new[:3], set(range(total-1))), (*new[:3], set(range(1, total+1))),
    ]:
        assert not superseded_selections({'old': legacy, 'new': mismatch}, {})
