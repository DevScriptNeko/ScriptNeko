# SPDX-License-Identifier: GPL-3.0-only
"""WEE3 visible labels. Use an owned miniature of the reviewed layout."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri import wee3_menu as menu
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3, VARIANT as OLD
from plugins.vn_kirikiri.wee3_legacy_tips import LegacyWee3Tips, CONFIG as TIPS
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.probes import probe
from test_vn_auto_catalogue import providers


@pytest.fixture
def sample(monkeypatch):
    def fixture(values):
        rows = ['// fixture\r\n'] * 309
        rows[263 - 1] = 'this.hidden = new KAGMenuItem(this, "Hidden (&H)");\r\n'
        rows[308 - 1] = 'this.other = new KAGMenuItem(this, "他の言語 (&Y)");\r\n'
        for i, (n, label) in enumerate(zip(menu._LINES, values, strict=True)):
            shortcut = '(F1) ' if i % 2 else ' (&B)'
            rows[n - 1] = f'this.entry{i} = new KAGMenuItem(this, "{label}{shortcut}", next);\r\n'
        return ''.join(rows).encode('utf-16-le')

    original = b'\xff\xfe' + fixture([f'Item {i}' for i in range(14)])
    with pytest.raises(FormatError):
        LegacyWee3Tips().parse(original, menu.CONFIG)
    monkeypatch.setattr(menu, '_TEMPLATE', sha256(fixture(['\0'] * 14)).hexdigest())
    return original


def test_visible_labels_match_only_confirmed_branch(sample):
    assets, formats = providers(('vn_kirikiri',))
    binding = kirikiri.binding('data.xp3', menu.MEMBER, sample, frozenset(), legacy=True)
    assert binding.codec_id == LegacyWee3Tips.format_id and binding.config == menu.CONFIG
    assert not kirikiri.member_candidate('data.xp3', menu.MEMBER)
    for path in ('main/musiclist.csv', 'other/Override.tjs', 'main/override.tjs'):
        assert not kirikiri.member_candidate('data.xp3', path, legacy=True)
    doc = formats.parse(binding.codec_id, sample, binding.config)
    assert [u.source for u in doc.units] == [f'Item {i}' for i in range(14)]
    assert not any(u.speaker for u in doc.units)
    assert formats.render(doc, {u.key: u.source for u in doc.units}, menu.CONFIG) == sample
    changes = {u.key: f'Główna opcja {i}' for i, u in enumerate(doc.units)}
    translated = formats.render(doc, changes, menu.CONFIG)
    assert translated == sample.replace('Item '.encode('utf-16-le'), 'Główna opcja '.encode('utf-16-le'))
    edited = formats.parse(binding.codec_id, translated, binding.config)
    assert [u.source for u in edited.units] == list(changes.values())
    assert formats.render(edited, {u.key: u.source for u in doc.units}, menu.CONFIG) == sample
    result = probe(binding, sample, assets, formats, 'Łódź')
    assert result.lines == 14 and result.speaker_lines == 0
    result.verify(result.modified)
    with pytest.raises(FormatError):
        LegacyWee3Tips().parse(sample, TIPS)


@pytest.mark.parametrize('bad', [
    None, '', ' A', 'A ', 'A\nB', 'X\u2028', 'A\x00', 'A\t', 'A\\', 'A"', 'X@Y',
    'A (F1)', '&S', '[r]', '%1', 'A;', 'A' * 121, 'X\u202eY', 'X\udc01', '\x60code', '$' + '{x}',
])
def test_menu_rejects_nonliteral_changes(sample, bad):
    codec = LegacyWee3Tips()
    doc = codec.parse(sample, menu.CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: bad}, menu.CONFIG)


def test_archive_replay_keeps_keys_shortcuts_and_japanese_branch(sample, monkeypatch):
    codec = LegacyWee3Tips()
    doc = codec.parse(sample, menu.CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {'menu.en.hidden': 'Tytuł'}, menu.CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=doc.state[::-1]), {}, menu.CONFIG)
    archive = LegacyWee3IendXp3()
    assert archive._visible(menu.MEMBER, menu.ARCHIVE)
    assert not archive._visible(menu.MEMBER, OLD)
    assert not archive._visible('main/musiclist.csv', menu.ARCHIVE)
    member = SimpleNamespace(name=menu.MEMBER)
    monkeypatch.setattr(archive, '_member_blocks', lambda source, record: iter((sample,)))
    changed = codec.render(doc, {doc.units[-1].key: 'Nowa'}, menu.CONFIG)
    assert archive._guard_other_replacement(None, member, BytesIO(changed)).getvalue() == changed
    for needle in ('entry1', '(&B)', '(F1)', 'Hidden', '他の言語', 'next', 'KAGMenuItem'):
        invalid = changed.replace(needle.encode('utf-16-le'), b'X\0', 1)
        assert invalid != changed
        with pytest.raises(GameAssetError):
            archive._guard_other_replacement(None, member, BytesIO(invalid))


def test_distinct_legacy_and_menu_cache_keys():
    codec = LegacyWee3IendXp3()
    stream = BytesIO(b'XP3\r\n \n\x1a\x8bg\x01' + (19).to_bytes(8, 'little') + bytes(9))
    codec.validate_config({'variant': OLD})
    codec.validate_config({'variant': menu.ARCHIVE})
    first = codec._native_metadata(stream, variant=OLD)
    second = codec._native_metadata(stream, variant=menu.ARCHIVE)
    assert first[:-1] == second[:-1] and first[-1] != second[-1]
    with pytest.raises(GameAssetError):
        codec.validate_config({'variant': menu.ARCHIVE, 'key': 1})
    with pytest.raises(FormatError):
        LegacyWee3Tips.validate_config({'variant': menu.ARCHIVE})
