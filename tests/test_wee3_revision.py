# SPDX-License-Identifier: GPL-3.0-only
"""WEE3 revision witnesses with a small synthetic XP3 instead of the game."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import struct
import zlib

import pytest

from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri import wee3_revision as rev, wee3_music
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import GameAssetError, RasterImageCodec, encode_rgba_png
from scriptneko.vn_auto import kirikiri as k, kiri_reopen
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_rewrite_xp3 import chain_fixture


class _Small(LegacyWee3IendXp3):
    """Only replace the original 2208-record projection with a fixture one."""
    def _parse(self, source, **kwargs):
        return XP3ArchiveCodec._parse(self, source, **kwargs)


CFG = {'variant': rev.MENU}
FULL = {'variant': rev.MUSIC}
OLD = '【Aster】Hello[p]\r\n'.encode('utf-16')
EDIT = '【Aster】Witaj[p]\r\n'.encode('utf-16')
NEW = '【Aster】Ça va[p]\r\n'.encode('utf-16')
PNG = encode_rgba_png(1, 1, bytes([10, 20, 30, 255]))
IMG = RasterImageCodec('vn_kirikiri:png')
FR = {'format': 'png'}
PIXEL = IMG.encode(IMG.decode(PNG, FR), {'0': encode_rgba_png(1, 1, bytes([3, 6, 9, 255]))}, FR)
STORY, ART, FIXED, MUSIC = [f'member-{n:06d}' for n in range(4)]


def _write(raw, edits, config):
    codec = _Small()
    src, dst = BytesIO(raw), BytesIO()
    index = codec.inspect(src, config)
    codec.rebuild(src, index, {k: BytesIO(v) for k, v in edits.items()}, dst, config)
    return dst.getvalue()


@pytest.fixture
def stock(monkeypatch):
    header = '# Fixture\r\n'
    music = (header + ''.join(f'file-{i},作品 {i}\r\n' for i in range(35))).encode()
    mask = (header + ''.join(f'file-{i},\0\r\n' for i in range(35))).encode()
    monkeypatch.setattr(wee3_music, '_TEMPLATE', sha256(mask).hexdigest())
    files = [('story.ks', [(1, OLD)]), ('art.png', [(0, PNG)]),
             ('opaque.ogg', [(0, b'opaque')]), (wee3_music.MEMBER, [(1, music)])]
    data = chain_fixture([[], files], [False, True])
    codec = _Small()
    idx = codec.inspect(BytesIO(data), rev.STOCK_CONFIG)
    monkeypatch.setattr(rev, 'SIZE', len(data))
    monkeypatch.setattr(rev, 'POINTER', idx.state.index_offset)
    monkeypatch.setattr(rev, 'SIGNATURE', idx.state.signature.hex())
    monkeypatch.setattr(rev, 'SHA256', sha256(data).hexdigest())
    return data, music.replace('作品'.encode(), b'Altered')


def test_roundtrip_hidden_csv_and_no_growth(stock):
    data, music = stock
    first = _write(data, {STORY: EDIT, ART: PIXEL, MUSIC: music}, rev.STOCK_CONFIG)
    codec = _Small()
    assert [m.key for m in codec.inspect(BytesIO(first), CFG).members] == [STORY, ART]
    assert [m.key for m in codec.inspect(BytesIO(first), FULL).members] == [STORY, ART, MUSIC]
    assert _write(first, {}, CFG) == _write(first, {STORY: EDIT}, CFG) == first
    with pytest.raises(GameAssetError):
        _write(first, {MUSIC: music}, CFG)
    second = _write(first, {STORY: NEW}, CFG)
    assert second == _write(data, {ART: PIXEL, STORY: NEW, MUSIC: music}, rev.STOCK_CONFIG)
    assert _write(second, {STORY: EDIT}, FULL) == first
    assert _write(second, {}, FULL) == second


def test_restore_stock(stock):
    data, _ = stock
    changed = _write(data, {STORY: EDIT}, rev.STOCK_CONFIG)
    assert _write(changed, {STORY: OLD}, CFG) == data
    assert _write(changed, {STORY: OLD}, FULL) == data


@pytest.mark.parametrize('bad', [
    '【Different】Witaj[p]\r\n'.encode('utf-16'),
    '【Aster】Witaj[r]\r\n'.encode('utf-16'),
    '【Aster】Witaj[p]\n'.encode('utf-16'),
    b'bad',
])
def test_changed_script_outside_text_fails_replay(stock, bad):
    data, _ = stock
    changed = _write(data, {STORY: EDIT}, rev.STOCK_CONFIG)
    with pytest.raises(GameAssetError):
        _write(changed, {STORY: bad}, CFG)
    # Construct a file with valid native checksums, bypassing only our own
    # fixture's text renderer to test rejection at the next inspection.
    src, dst = BytesIO(data), BytesIO()
    codec = _Small()
    idx = codec.inspect(src, rev.STOCK_CONFIG)
    XP3ArchiveCodec.rebuild(codec, src, idx, {STORY: BytesIO(bad)}, dst, rev.STOCK_CONFIG)
    with pytest.raises(GameAssetError):
        codec.inspect(dst, FULL)


@pytest.mark.parametrize('bad', [b'not an image', encode_rgba_png(2, 1, bytes(8)), PIXEL + b'new trailer'])
def test_unqualified_png_never_imports(stock, bad):
    data, _ = stock
    changed = _write(data, {ART: bad}, rev.STOCK_CONFIG)
    with pytest.raises(GameAssetError):
        _Small().inspect(BytesIO(changed), FULL)


def test_repeated_png_edit_can_restore_stock_pixels():
    # Different compression for exactly the same displayed synthetic PNG.
    offset = PNG.index(b'IDAT')
    size = int.from_bytes(PNG[offset-4:offset], 'big')
    body = zlib.compress(zlib.decompress(PNG[offset+4:offset+4+size]), 9)
    stock = (PNG[:offset-4] + struct.pack('>I', len(body)) + b'IDAT' + body
             + struct.pack('>I', zlib.crc32(b'IDAT' + body)) + PNG[offset+8+size:])
    assert stock != PNG
    old, changed = IMG.decode(stock, FR), IMG.decode(PIXEL, FR)
    restored = IMG.encode(changed, {'0': old.frames[0].png}, FR)
    assert restored != stock
    rev.verified_png(IMG, FR, old, IMG.decode(restored, FR))
    with pytest.raises(GameAssetError):
        rev.verified_png(IMG, FR, old, IMG.decode(restored + b'x', FR))


def test_integrity_on_cached_index(stock):
    data, _ = stock
    changed = _write(data, {STORY: EDIT}, rev.STOCK_CONFIG)
    codec = _Small()
    idx = codec.inspect(BytesIO(changed), FULL)
    for position in (data.index(b'opaque'), rev.SIZE, idx.state.index_offset + 9):
        invalid = bytearray(changed)
        invalid[position] ^= 1
        with pytest.raises(GameAssetError):
            codec.inspect(BytesIO(invalid), FULL)
        with pytest.raises(GameAssetError):
            codec.rebuild(BytesIO(invalid), idx, {}, BytesIO(), FULL)
    appended_twice = _write(changed, {STORY: NEW}, rev.STOCK_CONFIG)
    for invalid in [appended_twice, changed + b'x', changed[:-1]]:
        with pytest.raises(GameAssetError):
            codec.inspect(BytesIO(invalid), CFG)


def test_opaque_member_changes_while_writing(stock):
    data, _ = stock
    changed = _write(data, {STORY: EDIT}, rev.STOCK_CONFIG)
    codec, src = _Small(), BytesIO(changed)
    index = codec.inspect(src, CFG)

    class Mutator(BytesIO):
        def write(self, block):
            if not block:
                src.seek(data.index(b'opaque'))
                src.write(b'X')
            return super().write(block)

    with pytest.raises(GameAssetError):
        codec.rebuild(src, index, {STORY: BytesIO(NEW)}, Mutator(), CFG)


def test_span_does_not_trust_a_later_read():
    src = BytesIO(b'0abc1')
    view = rev._Span(src, 1, 3, sha256(b'abc').digest())
    assert view.read(1) + view.read(2) == b'abc'
    src.seek(1)
    src.write(b'q')
    view.seek(0)
    with pytest.raises(GameAssetError):
        view.read(3)


def test_wrong_shape_cannot_open_an_edited_plan(monkeypatch):
    assert (k.WEE3_LOCAL_MENU, k.WEE3_LOCAL_MUSIC) == rev.VARIANTS
    assert rev.SHA256 == k.WEE3_SHA256 and rev.SIGNATURE == k.WEE3_INDEX
    assert rev.SIZE == 1_805_628_836 and rev.POINTER == 23
    assert rev.MAX_SIZE == 2 * 1024**3
    rule = GameAssetRule('*.ks', 'dialogue', CodecRef('vn_kirikiri:wee3-legacy-authored-names', '1.0.0', {}))
    ref = CodecRef(k.WEE3_CODEC, '1.0.0', CFG)
    source = GameSource('data.xp3', ref, (rule,), 'a'*64)
    with pytest.raises(GameAssetError):
        _plan(k, (source,), 'Owned sample')
    monkeypatch.setitem(k.WEE3_LOCAL_LAYOUTS, rev.MENU, kiri_reopen.layout(source.name, source.rules))
    plan = _plan(k, (source,), 'Owned sample')
    assert validate_plan(plan) == k.PLUGIN_IDS and plan.source_locales == ('en',)
    assert 'Edited KAG archive' in plan.description
    for bad in (replace(source, sha256=rev.SHA256), replace(source, name='extra.xp3'),
                replace(source, archive=replace(ref, version='1.0.1')),
                replace(source, archive=replace(ref, config=FULL)),
                replace(source, archive=replace(ref, config=rev.STOCK_CONFIG)),
                replace(source, rules=(replace(rule, pattern='other.ks'),))):
        with pytest.raises(GameAssetError):
            _plan(k, (bad,), 'Owned sample')


def test_route_rejects_competing_paths_before_opening():
    for path in ('data.ks', 'file.tjs', 'other.xp3', 'main/musiclist.csv'):
        assert k.legacy_media('data.xp3', ['data.xp3', path], rev.SIZE+1000, None, None, None) is None
    for size in (rev.SIZE+1, rev.MAX_SIZE+1):
        assert k.legacy_media('data.xp3', ['data.xp3'], size, None, None, None) is None
