# SPDX-License-Identifier: GPL-3.0-only
"""WEE3 opt-in metadata. Use an owned table with a synthetic template pin."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri import wee3_menu, wee3_music as music
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3, VARIANT as OLD
from plugins.vn_kirikiri.wee3_legacy_tips import LegacyWee3Tips, CONFIG as TIPS
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.probes import probe
from scriptneko.vn_auto.scan import Result
from test_vn_auto_catalogue import providers
from test_rewrite_xp3 import fixture
from tools import xp3_trial


@pytest.fixture
def sample(monkeypatch):
    header = '# Fixture\r\n'
    raw = (header + ''.join(f'file-{i},作品 {i}\r\n' for i in range(35))).encode()
    mask = (header + ''.join(f'file-{i},\0\r\n' for i in range(35))).encode()
    codec = LegacyWee3Tips()
    with pytest.raises(FormatError):
        codec.parse(raw, music.CONFIG)
    monkeypatch.setattr(music, '_TEMPLATE', sha256(mask).hexdigest())
    return raw


def test_only_opt_in_music_projection(sample):
    assets, formats = providers(('vn_kirikiri',))
    path = 'data.xp3'
    assert kirikiri.WEE3_MUSIC == music.MEMBER
    assert kirikiri.WEE3_MUSIC_ARCHIVE == music.ARCHIVE
    assert 'wee3_music_metadata' not in Result().public()
    for setting in (False, None, 1, 'true', [], {}):
        options = dict(legacy=True, wee3_music_metadata=setting)
        assert not kirikiri.member_candidate(path, music.MEMBER, **options)
        assert not kirikiri.binding(path, music.MEMBER, sample, frozenset(), **options)
    for name in ('musiclist.csv', 'main/MusicList.csv', 'main/replaylist.csv'):
        assert not kirikiri.member_candidate(path, name, legacy=True, wee3_music_metadata=True)
    assert not kirikiri.member_candidate(path, music.MEMBER, wee3_music_metadata=True)
    assert not kirikiri.member_candidate('other.xp3', music.MEMBER, legacy=True, wee3_music_metadata=True)
    opts = dict(legacy=True, wee3_music_metadata=True)
    assert kirikiri.member_candidate(path, music.MEMBER, **opts)
    b = kirikiri.binding(path, music.MEMBER, sample, frozenset(), **opts)
    assert b.config == music.CONFIG and b.codec_id == LegacyWee3Tips.format_id
    doc = formats.parse(b.codec_id, sample, b.config)
    assert [u.source for u in doc.units] == [f'作品 {i}' for i in range(35)]
    assert [u.key for u in doc.units] == [f'music.title.{i:02d}' for i in range(1, 36)]
    assert all(not u.speaker for u in doc.units)
    original = {u.key: u.source for u in doc.units}
    assert formats.render(doc, original, b.config) == sample
    changes = {u.key: f'Piosenka żółta {i}' for i, u in enumerate(doc.units)}
    raw = formats.render(doc, changes, b.config)
    assert raw == sample.replace('作品'.encode(), 'Piosenka żółta'.encode())
    fresh = formats.parse(b.codec_id, raw, b.config)
    assert formats.render(fresh, original, b.config) == sample
    p = probe(b, sample, assets, formats, 'Güneş ışığı')
    assert (p.lines, p.speaker_lines, p.images) == (35, 0, 0)
    p.verify(p.modified)
    for other in (TIPS, wee3_menu.CONFIG):
        with pytest.raises(FormatError):
            LegacyWee3Tips().parse(sample, other)


@pytest.mark.parametrize('bad', [
    None, '', ' A', 'A ', 'A\nB', 'X\u2028', 'A\x00', 'A\t', 'A\\', 'A"', 'X@Y',
    '&S', '[r]', '%1', 'A;', 'A' * 121, 'X\u202eY', 'X\udc01', '\x60code', '$' + '{x}',
    '=A', '-1', '+A', 'comma,field', 'two\r\nrows',
])
def test_track_titles_reject_nonliteral_edits(sample, bad):
    codec = LegacyWee3Tips()
    doc = codec.parse(sample, music.CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: bad}, music.CONFIG)


def test_archive_replay_keeps_filenames_header_and_row_order(sample, monkeypatch):
    codec = LegacyWee3Tips()
    doc = codec.parse(sample, music.CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {'music.title.36': 'Tytuł'}, music.CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=doc.state[::-1]), {}, music.CONFIG)
    with pytest.raises(FormatError):
        codec.parse(sample + b'\xff', music.CONFIG)
    archive = LegacyWee3IendXp3()
    for v in (OLD, wee3_menu.ARCHIVE, music.ARCHIVE):
        archive.validate_config({'variant': v})
        assert archive._visible(music.MEMBER, v) == (v == music.ARCHIVE)
        assert archive._visible(wee3_menu.MEMBER, v) == (v != OLD)
    member = SimpleNamespace(name=music.MEMBER)
    monkeypatch.setattr(archive, '_member_blocks', lambda source, record: iter((sample,)))
    changed = codec.render(doc, {doc.units[-1].key: 'Nowa'}, music.CONFIG)
    assert archive._guard_other_replacement(None, member, BytesIO(changed)).getvalue() == changed
    for needle in (b'# Fixture', b'file-1', b',', b'\r\n'):
        invalid = changed.replace(needle, b'X', 1)
        assert invalid != changed
        with pytest.raises(GameAssetError):
            archive._guard_other_replacement(None, member, BytesIO(invalid))
    with pytest.raises(GameAssetError):
        archive._guard_other_replacement(None, member, BytesIO(bytes(music.LIMIT+1)))


def test_ordinary_archive_never_gets_music_option(sample, tmp_path):
    game = tmp_path / 'game'
    game.mkdir()
    raw = fixture([(music.MEMBER, [(0, sample)]), ('story.ks', [(1, 'こんにちは[p]\n'.encode('utf-8-sig'))])])
    (game / 'data.xp3').write_bytes(raw)
    result = xp3_trial.run(game, tmp_path, 'ja', 'pl', wee3_music_metadata=True)
    assert result['plan'] and result['summary']['lines'] == 1
    assert 'wee3_music_metadata' not in result['summary']
    assert (game / 'data.xp3').read_bytes() == raw
