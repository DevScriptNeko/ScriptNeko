# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_ioce, kag_menus, kag_unicode
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag


CONFIG = {'variant': 'kag-unicode-v1', 'dialect': 'ui-haze-en-menus'}


@pytest.fixture
def menu(monkeypatch):
    header = 'title = "'
    suffix = '"; // literal\r\n'
    mask = sha256((header + '\0' + suffix).encode()).hexdigest()
    monkeypatch.setitem(kag_ioce._LAYOUTS, 'haze-en-menus', (mask, ((1, len(header), 0),)))
    monkeypatch.setitem(kag_menus.ACCELERATORS, 'haze-en-menus', (1,))
    return (header + '&Menu' + suffix).encode()


def test_preserve_one_accelerator_and_reparse_promoted_text(menu):
    doc = kag_unicode.parse(menu, CONFIG)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [('ui-1', '&Menu', None)]
    assert kag_unicode.render(doc, {}, CONFIG) == menu
    edit = {'ui-1': 'Dź&więk'}
    raw = kag_unicode.render(doc, edit, CONFIG)
    assert raw == b'\xff\xfe' + menu.decode().replace('&Menu', edit['ui-1']).encode('utf-16-le')
    assert kag_unicode.parse(raw, CONFIG).units[0].source == edit['ui-1']
    with pytest.raises(FormatError):
        kag_unicode.parse(menu.replace(b'title', b'other'), CONFIG)


@pytest.mark.parametrize('bad', [
    'No marker', '&Two&', 'Test&', '&&Menu', '& X', 'x&[go]', '&M\\n', '&M\n',
    '&M" cmd', '&M;', '&M%', ' &M', '&M ', '&M{a}', '&' + 'a' * 128,
])
def test_bad_shortcut_cannot_be_edited_or_reimported(menu, bad):
    with pytest.raises(FormatError):
        kag_unicode.render(kag_unicode.parse(menu, CONFIG), {'ui-1': bad}, CONFIG)
    with pytest.raises(FormatError):
        kag_unicode.parse(menu.replace(b'&Menu', bad.encode()), CONFIG)


def test_all_pinned_menu_files_have_a_unique_layout_and_approved_shortcuts():
    dialects = set()
    for edition in kiri_kag._ARCHIVES:
        fields = kiri_kag.menu_fields(edition)
        assert not kiri_kag.menu_fields(replace(edition, scripts=0))
        for name, (dialect, digest) in fields.items():
            assert len(bytes.fromhex(digest)) == 32
            assert kiri_kag.candidate(edition, name)
            assert kiri_kag.binding(edition, name, b'wrong') is None
            assert dialect not in dialects and dialect in kag_unicode._DIALECTS
            dialects.add(dialect)
            mask, pos = kag_menus.LAYOUTS[dialect[3:]]
            assert len(bytes.fromhex(mask)) == 32
            assert len({line for line, _, _ in pos}) == len(pos)
            assert set(kag_menus.ACCELERATORS.get(dialect[3:], ())) <= {line for line, _, _ in pos}
    assert dialects == {'ui-' + name for name in kag_menus.LAYOUTS}
    assert sum(len(row[1]) for row in kag_menus.LAYOUTS.values()) == 201


def test_remembrance_conditional_is_one_literal_in_both_branches(monkeypatch):
    header = '\n' * 19 + 'condition?'
    masked = header + '"\0 (&U)":"\0 (&U)", 0,\n'
    key = 'remembrance-en-menus'
    monkeypatch.setitem(kag_ioce._LAYOUTS, key,
                        (sha256(masked.encode()).hexdigest(), ((20, len('condition?"'), 5),)))
    cfg = dict(CONFIG, dialect='ui-' + key)
    source = masked.replace('\0', 'Skip').encode()
    doc = kag_unicode.parse(source, cfg)
    assert len(doc.units) == 1 and doc.units[0].source == 'Skip'
    translated = kag_unicode.render(doc, {'ui-20': 'Next'}, cfg)
    assert translated == source.replace(b'Skip', b'Next')
    for bad in (source.replace(b'Skip', b'Skip B', 1), source.replace(b'&U', b'&A', 1),
                source.replace(b'condition', b'predicate')):
        with pytest.raises(FormatError):
            kag_unicode.parse(bad, cfg)
