# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic menu controls exercise literal slots without external assets."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import morgana, morgana_questions
from scriptneko.sdk import FormatError

CFG = {'encoding': 'utf-16-le', 'variant': morgana.VARIANT, 'speakers': ['speaker']}
CONFIG = 'scenario/config.ks'
SAVE = 'scenario/saveload.ks'
RETURN = '[if exp="dummy || askYesNo(\x60"{}\\n\\n{}\x60")"]\r\n[endif]\r\n'
DELETE = ('[iscript]\r\n'
          'var prompt = "{} ";\r\nif (enabled) prompt += number;\r\nprompt += "?";\r\naskYesNo(prompt);\r\n'
          'var prompt = "{} ";\r\nif (enabled) prompt += number;\r\nprompt += ": {}";\r\naskYesNo(prompt);\r\n'
          '[endscript]\r\n')


def _raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture(autouse=True)
def pin(monkeypatch):
    known = {sha256(RETURN.format('\0', '\0').encode()).hexdigest(): CONFIG,
             sha256(DELETE.format('\0', '\0', '\0').encode()).hexdigest(): SAVE}
    monkeypatch.setattr(morgana_questions, '_TEMPLATES', known)


def test_return_confirm_preserves_literal_escape_and_control_structure():
    raw = _raw(RETURN.format("Return to title?", "Progress won't be saved."))
    assert morgana.candidate(CONFIG, raw)
    assert not morgana.candidate(SAVE, raw)
    doc = morgana.parse(raw, CFG)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('question-return-title', 'Return to title?', None),
        ('question-unsaved-progress', "Progress won't be saved.", None),
    ]
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    edited = morgana.render(doc, {'question-return-title': 'Wrócić do menu?'}, CFG)
    assert edited == _raw(RETURN.format('Wrócić do menu?', "Progress won't be saved."))
    assert morgana.parse(edited, CFG).units == (replace(doc.units[0], source='Wrócić do menu?'), doc.units[1])
    with pytest.raises(FormatError):
        morgana.render(replace(doc, state=None), {}, CFG)


def test_save_keeps_number_expressions_and_adjacent_separators():
    source = DELETE.format('Delete slot', 'Slot', 'remove?')
    raw = _raw(source)
    assert morgana.candidate(SAVE, raw)
    assert not morgana.candidate(CONFIG, raw)
    doc = morgana.parse(raw, CFG)
    assert [(u.key, u.source) for u in doc.units] == [
        ('question-delete-1-before-slot', 'Delete slot'),
        ('question-delete-2-before-slot', 'Slot'),
        ('question-delete-2-after-slot', 'remove?'),
    ]
    targets = dict(zip((u.key for u in doc.units), ('Usuń zapis', 'Slot', '削除しますか？'), strict=True))
    edited = morgana.render(doc, targets, CFG)
    assert edited == _raw(DELETE.format(*targets.values()))
    assert [u.source for u in morgana.parse(edited, CFG).units] == list(targets.values())
    for old, new in (('number', 'different'), ('enabled', 'false'), ('?', '!'), ('\r\n', '\n'),
                     ('askYesNo', 'other'), ('": ', '" '), ('slot "', 'slot"')):
        altered = _raw(source.replace(old, new))
        assert not morgana.candidate(SAVE, altered)
        with pytest.raises(FormatError):
            morgana.parse(altered, CFG)


def test_status_preserves_numbers_quotes_spaces_and_parentheses(monkeypatch):
    status = ('[iscript]\r\n'
              "if(str == '') str = '{}';\r\n"
              'if (quicksave) str = "({}) "+ str;\r\n'
              'if (autosave) str = "({})"+ str;\r\n'
              'drawText(130, 77, "({})", 0xff0000);\r\n'
              '[endscript]\r\n') + DELETE
    key = sha256(status.format(*(['\0'] * 7)).encode()).hexdigest()
    monkeypatch.setattr(morgana_questions, '_TEMPLATES', {key: SAVE})
    values = ['No data', 'Quick', 'Auto', 'New', 'Delete slot', 'Slot', 'Remove?']
    raw = _raw(status.format(*values))
    assert morgana.candidate(SAVE, raw)
    doc = morgana.parse(raw, CFG)
    assert [u.source for u in doc.units] == values
    assert all(not u.speaker for u in doc.units)
    edited = ['Żółć', 'Quick', '自動', 'New (1)', 'Delete slot', 'Slot', 'Usuń?']
    changes = {u.key: value for u, value in zip(doc.units, edited, strict=True)}
    assert morgana.render(doc, changes, CFG) == _raw(status.format(*edited))
    with pytest.raises(FormatError):
        morgana.render(doc, {'question-slot-empty': "It's empty"}, CFG)
    for old, new in (('130', '111'), ('0xff0000', '0x000000'), (') "+', ')"+'), ('str;', 'name;')):
        assert not morgana.candidate(SAVE, _raw(status.format(*values).replace(old, new)))


@pytest.mark.parametrize('bad', [
    '', 'x ', ' y', '?', 'a"', 'x\x60a', 'a\\n', 'x\nb', 'x\tb', 'x\rb', '\0', 'x\ufeff', 'x\u2028b',
    'x[cm]', 'x]', 'x%new', 'x&exp', 'x\x24{a}', 'x@jump', 'x' * 257,
])
def test_confirmation_rejects_nonliteral_changes(bad):
    for path, template, fields in [(SAVE, DELETE, ('Delete', 'Slot', 'Remove')),
                                   (CONFIG, RETURN, ('Return?', 'Progress lost.'))]:
        raw = _raw(template.format(*fields))
        doc = morgana.parse(raw, CFG)
        with pytest.raises(FormatError):
            morgana.render(doc, {doc.units[0].key: bad}, CFG)
        assert not morgana.candidate(path, _raw(template.format(bad, *fields[1:])))
