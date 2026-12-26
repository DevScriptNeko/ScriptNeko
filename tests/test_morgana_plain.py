# SPDX-License-Identifier: GPL-3.0-only
"""Standalone KAG tests. All fixtures below are synthetic."""
from dataclasses import replace

import pytest

from plugins.vn_kirikiri import morgana
from scriptneko.sdk import FormatError


def _raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


def _marker(name='2actor'):
    return (f'[macro name={name}][ctrlSpeakingPerson speaker="actor"]'
            '[draw_name name="Mia"][endmacro]')


CFG = {'encoding': 'utf-16-le', 'variant': 'morgana-plain-v1', 'speakers': ['2actor']}


def test_literal_macros_must_be_named_visible_and_unique():
    history = ('[macro name=actor_b][delay speed=2][ctrlSpeakingPerson speaker="actor_b"]'
               '[ctrlHistorySpeakingPersonStart][hr][hisout txt="リナ"]'
               '[ctrlHistorySpeakingPersonEnd][endmacro]')
    source = '\r\n'.join([
        history, _marker(), _marker('dup'), _marker('dup'), _marker('empty').replace('Mia', ''),
        _marker('variable').replace('Mia', '&variable'), _marker('unknown').replace('Mia', '？？？'),
        _marker('dyn').replace('"actor"', '"%variable"'), ';' + _marker('comment'),
        '[iscript]', _marker('code'), '[endscript]', '[ignore]', _marker('unused'), '[endignore]',
        '[if exp="f.cond"]', _marker('branch'), '[endif]',
    ])
    assert morgana.speaker_ids(_raw(source)) == ['2actor', 'actor_b']


def test_visible_text_only_and_stable_native_roundtrip():
    source = ('*page|Hidden\r\n[2actor]\r\n; original\r\n[人物 storage="pose"]\r\n'
              'Hello[w][i]there![/i][p]\r\n[cm]\r\n[unknown storage="actor"]'
              '[link target="*back"]Back[endlink][p][cm]\r\n'
              '[iscript]\r\nfake();\r\n[endscript]\r\n'
              '[macro name=unused]Hidden[endmacro]\r\n[ignore]Hidden[endignore]\r\n'
              '[c text="Do not edit tags"][emb exp="f.var"]@visible[p][cm]\r\n')
    raw = _raw(source)
    assert morgana.candidate('scenario/page.KS', raw)
    assert not morgana.candidate('others/page.ks', raw)
    doc = morgana.parse(raw, CFG)
    assert doc.format_id == 'vn_kirikiri:kag'
    assert [(u.speaker, u.source) for u in doc.units] == [
        ('2actor', 'Hello'), ('2actor', 'there!'), (None, 'Back'), (None, '@visible')]
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    edits = {doc.units[0].key: 'Cześć [p]', doc.units[2].key: 'Wróć'}
    out = morgana.render(doc, edits, CFG)
    assert out == _raw(source.replace('Hello', 'Cześć [[p]').replace('Back', 'Wróć'))
    expected = tuple(replace(u, source=edits.get(u.key, u.source)) for u in doc.units)
    assert morgana.parse(out, CFG).units == expected


@pytest.mark.parametrize('boundary', [
    '[cm]', '[p]', '[jump target="*a"]', '[iscript]\ntext\n[endscript]\n',
    '[actor storage="sprite"]', '[if exp="f.ready"]', '[font cond="flag"]',
    '[2actor cond="flag"]', '[jinobun]', '\n*page\n', '\n@eval exp="f.v"\n',
])
def test_speaker_does_not_leak(boundary):
    doc = morgana.parse(_raw('[2actor]A' + boundary + 'B[p][cm]'), CFG)
    assert [(u.speaker, u.source) for u in doc.units] == [('2actor', 'A'), (None, 'B')]


@pytest.mark.parametrize('line', [
    '[broken', '[image storage="file]', '[iscript]code[endscript]',
    '[ignore]', '[macro name=fake]', '[endmacro]', 'unexpected\u2028break',
])
def test_invalid_scenario_does_not_leak_code(line):
    with pytest.raises(FormatError):
        morgana.parse(_raw('A[p][cm]\n' + line), CFG)


@pytest.mark.parametrize('target', ['@eval exp=x', '*label', ';hide', 'new\nline', 'initial ', 'a\x00b'])
def test_translation_cannot_inject_commands(target):
    doc = morgana.parse(_raw('[2actor]\nHello[p][cm]'), CFG)
    with pytest.raises(FormatError):
        morgana.render(doc, {doc.units[0].key: target}, CFG)


@pytest.mark.parametrize('ids', [['b', 'a'], ['a', 'a'], ['A'], [''], ['abc.'], ['x' * 49],
                                 ['s'] * 257, None, 'a'])
def test_bad_speaker_lists(ids):
    with pytest.raises(FormatError):
        morgana.validate_config(dict(CFG, speakers=ids))


def test_config_document_and_bom_are_pinned():
    raw = _raw('[2actor]Hello[p][cm]\n')
    doc = morgana.parse(raw, CFG)
    assert morgana.render(doc, {}, dict(CFG, speakers=('2actor',))) == raw
    with pytest.raises(FormatError):
        morgana.parse(raw[2:], CFG)
    with pytest.raises(FormatError):
        morgana.render(doc, {}, dict(CFG, speakers=[]))
    with pytest.raises(FormatError):
        morgana.render(doc, {'fake': 'T'}, CFG)
    with pytest.raises(FormatError):
        morgana.render(replace(doc, state=None), {}, CFG)
    with pytest.raises(FormatError):
        morgana.parse(raw, dict(CFG, encoding='utf-8'))
    with pytest.raises(FormatError):
        morgana.parse(raw, dict(CFG, extra=5))
    assert not morgana.candidate('scenario/title.ks', b'bad')
