# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic glossary and confirmation literals. No game files."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import hashihime as codec, hashihime_ui as ui, locale_xp3 as locales
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kirikiri

CFG = {'encoding': 'utf-16-le', 'variant': codec.VARIANT}
TERMS = ('// Auto-generated file.\n\nvar term_dict = %[\n'
         '  "first" => %["type" => "{}", "def" => "{} [i]{}[/i] tail \\"{}\\". End"],\n'
         '  "second" => %["type" => "Ignored", "def" => "Unlinked."],\n'
         '  "last" => %["type" => "", "def" => "{}"],\n];\n')
SAVE = '\n' * 239 + '[if exp="test || askYesNo(\'{}\')"]\n' + '\n' * 376
LABELS = ('Culture', 'A', 'sample', 'literal', 'Final.')


def _raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture(autouse=True)
def pin(monkeypatch):
    labels = sha256(b'first\0second\0last').hexdigest()
    monkeypatch.setattr(ui, '_UNLINKED', {labels: (2,)})
    glossary = TERMS.format(*(['\0'] * 5)).replace(' tail ', ' \0 ').replace('\\". End"', '\\"\0"')
    monkeypatch.setattr(ui, '_TEMPLATES', {
        sha256(glossary.encode()).hexdigest(): ui.GLOSSARY,
        sha256(SAVE.format('\0').encode()).hexdigest(): ui.SAVE,
    })


def test_glossary_fields_preserve_escaped_and_italic_boundaries():
    raw = _raw(TERMS.format(*LABELS))
    assert codec.candidate(ui.GLOSSARY, raw)
    assert not codec.candidate(ui.SAVE, raw)
    assert not codec.candidate('system/Other.tjs', raw)
    doc = codec.parse(raw, CFG)
    assert all(not u.speaker for u in doc.units)
    assert [u.source for u in doc.units] == ['Culture', 'A', 'sample', 'tail', 'literal', '. End', 'Final.']
    assert codec.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    changes = {doc.units[0].key: 'Arts & Folk', doc.units[2].key: 'Próba', doc.units[-1].key: '日本語'}
    edited = codec.render(doc, changes, CFG)
    assert edited == _raw(TERMS.format('Arts & Folk', 'A', 'Próba', 'literal', '日本語'))
    assert codec.parse(edited, CFG).units == tuple(
        replace(u, source=changes.get(u.key, u.source)) for u in doc.units)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=None), {}, CFG)


@pytest.mark.parametrize('before,after', [
    ('first', 'other'), ('[i]', '[b]'), ('Unlinked.', 'Different.'), ('Ignored', 'Other'),
    ('"type"', '"name"'), ('\n', '\r\n'), ('\\"', ''), ('[i]', ''), ('""', '"Added"'),
])
def test_uneditable_glossary_data_is_bound_to_the_template(before, after):
    raw = _raw(TERMS.format(*LABELS).replace(before, after))
    assert not codec.candidate(ui.GLOSSARY, raw)
    with pytest.raises(FormatError):
        codec.parse(raw, CFG)


def test_save_is_a_single_quoted_literal():
    raw = _raw(SAVE.format('Replace file?'))
    assert codec.candidate(ui.SAVE, raw)
    doc = codec.parse(raw, CFG)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [('ui-save-overwrite', 'Replace file?', None)]
    assert codec.render(doc, {'ui-save-overwrite': 'Zapisać?'}, CFG) == _raw(SAVE.format('Zapisać?'))
    for text in ("x' + other", '&expr', 'a"', 'x\\n', 'a\nb', '[jump]', 'x' * 257):
        with pytest.raises(FormatError):
            codec.render(doc, {'ui-save-overwrite': text}, CFG)


@pytest.mark.parametrize('value', [
    '', ' x', 'x ', 'x\t', 'x\na', 'x\ra', 'x\x00a', 'a"', 'x\x60a', 'a\\n', '&', 'x[i]',
    'x]', 'x%new', 'x\x24{a}', 'x@call', 'a' * 513, '\ud800',
])
def test_refuse_unsafe_ui_edits(value):
    doc = codec.parse(_raw(TERMS.format(*LABELS)), CFG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[2].key: value}, CFG)


def test_only_project_four_verified_language_files():
    raw = _raw(TERMS.format(*LABELS))
    slot = next(s for s in locales.SLOTS if s.title == 'hashihime' and s.locale == 'en')
    assert not any(locales.projected(name, slot) for name in ui.TJS)
    assert not any(kirikiri.member_candidate(slot.path, name, slot=slot) for name in ui.TJS)
    slot = next(s for s in locales._HASHIHIME_UI if s.locale == 'en-ui')
    assert all(locales.projected(name, slot) for name in ui.TJS)
    assert all(kirikiri.member_candidate(slot.path, name, slot=slot) for name in ui.TJS)
    for name in ('system/Other.tjs', 'system/terms.tjs', 'system/Menus.tjs', 'Terms.tjs'):
        assert not locales.projected(name, slot)
        assert not kirikiri.member_candidate(slot.path, name, slot=slot)
    for altered in (replace(slot, title='morgana'), replace(slot, locale='base')):
        assert not locales.projected(ui.GLOSSARY, altered)
        assert not kirikiri.member_candidate(slot.path, ui.GLOSSARY, slot=altered)
    assert not kirikiri.member_candidate('other.xp3', ui.GLOSSARY, slot=slot)
    assert kirikiri.binding(slot.path, ui.GLOSSARY, raw, frozenset(), slot=slot, settings=CFG,
                            is_story=lambda name, data, cfg: codec.candidate(name, data)).kind == 'dialogue'
    assert kirikiri.binding(slot.path, ui.GLOSSARY, raw + b'xx', frozenset(), slot=slot, settings=CFG,
                            is_story=lambda name, data, cfg: codec.candidate(name, data)) is None
