# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic title links, including a shared menu inside an otherwise opaque macro."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_collage_first as first, kag_unicode, kag_wrap
from scriptneko.sdk import FormatError


_SOURCE = ('[macro name=system]\r\n[link target=*back hint="Back hint"]Back[endlink]\r\n'
           '[endmacro]\r\n[system]\r\n[link target=*next hint="Next hint"]Next[endlink][s]\r\n')
_MASKED = ('[macro name=system]\r\n[link target=*back hint="\0"]\0[endlink]\r\n'
           '[endmacro]\r\n[system]\r\n[link target=*next hint="\0"]\0[endlink][s]\r\n')
_CONFIG = {'variant': 'kag-unicode-v1', 'dialect': 'ui-collage-en-first'}
_LEGACY = dict(_CONFIG, dialect='plain')


@pytest.fixture
def title(monkeypatch):
    monkeypatch.setattr(first, '_MASK', sha256(_MASKED.encode()).hexdigest())
    monkeypatch.setattr(first, '_MACRO', (2,))
    monkeypatch.setattr(first, '_VISIBLE', (5,))
    monkeypatch.setattr(first, '_ORDINARY', 1)
    return _SOURCE.encode('cp932')


def test_collage_first_mixed_edits_legacy_and_unicode(title):
    old = kag_unicode.parse(title, _LEGACY)
    assert len(old.units) == 1
    assert old.units[0].source == 'Next'
    doc = kag_unicode.parse(title, _CONFIG)
    assert [u.source for u in doc.units] == ['Back hint', 'Back', 'Next hint', 'Next']
    assert doc.units[-1].key == old.units[0].key
    assert all(not u.speaker for u in doc.units)
    assert kag_unicode.render(doc, {u.key: u.source for u in doc.units}, _CONFIG) == title
    changes = {u.key: s for u, s in zip(doc.units, ['Wróć do gry', 'Wróć', 'Dalej', 'Naprzód'], strict=True)}
    raw = kag_unicode.render(doc, changes, _CONFIG)
    wanted = (_SOURCE.replace('Back hint', 'Wróć do gry').replace('Back', 'Wróć')
              .replace('Next hint', 'Dalej').replace('Next', 'Naprzód'))
    assert raw == b'\xff\xfe' + wanted.encode('utf-16-le')
    updated = kag_unicode.parse(raw, _CONFIG)
    assert updated.units == tuple(replace(u, source=changes[u.key]) for u in doc.units)
    assert kag_unicode.parse(raw, _LEGACY).units == (replace(old.units[0], source='Naprzód'),)
    assert kag_unicode.render(updated, {u.key: u.source for u in doc.units}, _CONFIG) == (
        b'\xff\xfe' + _SOURCE.encode('utf-16-le'))


def test_collage_first_cp932_offsets_and_snapshot(title):
    config = kag_wrap.config('cp932')
    doc = first.parse(title, config)
    edits = {'collage-hint-2': 'Previous page', 'collage-label-2': 'Previous', 'collage-hint-5': 'More'}
    result = first.render(doc, edits, config)
    assert result == title.replace(b'Back hint', b'Previous page').replace(b'Back', b'Previous').replace(
        b'Next hint', b'More')
    with pytest.raises(FormatError):
        first.render(replace(doc, state=replace(doc.state, extras=())), edits, config)
    with pytest.raises(FormatError):
        first.render(doc, {'collage-label-5': 'Duplicate'}, config)


@pytest.mark.parametrize('bad', ['', ' end', 'x ', '"x"', 'x\nz', 'x\\y', 'x[cm]', '&expr', 'a;b', 'a' * 129])
@pytest.mark.parametrize('key', ['collage-label-2', 'collage-hint-2', 'collage-hint-5'])
def test_collage_first_blocks_command_changes(title, key, bad):
    doc = kag_unicode.parse(title, _CONFIG)
    with pytest.raises(FormatError):
        kag_unicode.render(doc, {key: bad}, _CONFIG)


@pytest.mark.parametrize('bad', [b'new-target', b'next" exp="x', b'next\x00'])
def test_collage_first_rejects_unreviewed_layout(title, bad):
    with pytest.raises(FormatError):
        kag_unicode.parse(title.replace(b'*next', b'*' + bad), _CONFIG)


@pytest.mark.parametrize('variant', ['kag-unicode-local-v1', 'kag-unicode-local-pair-v1'])
@pytest.mark.parametrize('value', ['Next & Go', 'Weź & idź'])
def test_reopen_preserves_literal_ampersand_in_ordinary_text(title, variant, value):
    from scriptneko.vn_auto import kiri_reopen
    from tests.test_vn_auto_catalogue import providers

    _, formats = providers(('vn_kirikiri',))
    cfg = dict(_CONFIG, variant=variant)
    doc = kag_unicode.parse(title, cfg)
    raw = kag_unicode.render(doc, {doc.units[-1].key: value}, cfg)
    assert kag_unicode.parse(raw, cfg).units[-1].source == value
    dialect = cfg['dialect']
    assert kiri_reopen._text(dialect, title, formats) == kiri_reopen._text(dialect, raw, formats)
