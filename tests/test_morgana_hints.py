# SPDX-License-Identifier: GPL-3.0-only
"""Static main-menu descriptions. Synthetic controls, no game assets."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import morgana
from scriptneko.sdk import FormatError

CFG = {'encoding': 'utf-16-le', 'variant': morgana.VARIANT, 'speakers': ['speaker']}
TITLE = 'scenario/title.ks'


def _raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture
def template(monkeypatch):
    lines = (';[button graphic="X" hint="Ignore"]\r\n[cm]\r\n'
             '[button graphic="A" hint="{}" target="*new"]\r\n'
             '\t[button graphic="B" hint="{}" target="*load"]\r\n')
    key = sha256(lines.format('\x00', '\x00').encode()).hexdigest()
    monkeypatch.setattr(morgana, '_HINT_PATHS', {key: TITLE})
    return lines


def test_menu_button_titles_are_pinned_to_the_entire_script(template):
    source = template.format('New game', 'Load')
    raw = _raw(source)
    assert morgana.candidate(TITLE, raw)
    assert not morgana.candidate('scenario/titletadahoro.ks', raw)
    doc = morgana.parse(raw, CFG)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('button-hint-1', 'New game', None), ('button-hint-2', 'Load', None)]
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    edited = morgana.render(doc, {'button-hint-1': "Żółć 日本語 dziś"}, CFG)
    assert edited == _raw(template.format("Żółć 日本語 dziś", 'Load'))
    assert morgana.candidate(TITLE, edited)
    assert morgana.parse(edited, CFG).units == (replace(doc.units[0], source="Żółć 日本語 dziś"), doc.units[1])
    for old, new in (('*new', '*alt'), ('Ignore', 'Other'), ('A', 'Z'), ('\r\n', '\n')):
        altered = _raw(source.replace(old, new))
        assert not morgana.candidate(TITLE, altered)
        with pytest.raises(FormatError):
            morgana.parse(altered, CFG)
    with pytest.raises(FormatError):
        morgana.render(replace(doc, state=None), {}, CFG)


@pytest.mark.parametrize('bad', [
    '', ' x', 'x ', 'x\t', 'a\nb', 'a\rb', '\0', 'x" target="*x', '%macro', '&expr', 'a\\b',
    'x\x60y', '[jump]', 'x]', 'x' * 257, '\ufeff', 'a\u2028b',
])
def test_menu_rejects_empty_or_nonliteral_hint(template, bad):
    doc = morgana.parse(_raw(template.format('Start', 'Load')), CFG)
    with pytest.raises(FormatError):
        morgana.render(doc, {'button-hint-1': bad}, CFG)
    assert not morgana.candidate(TITLE, _raw(template.format(bad, 'Load')))
