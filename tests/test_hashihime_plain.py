"""Synthetic fixtures only. No game files or downloaded material."""
from dataclasses import replace
import pytest

from plugins.vn_kirikiri import hashihime as h
from scriptneko.sdk import FormatError

CFG = {'variant': 'hashihime-plain-v1', 'encoding': 'utf-16-le'}
PAGE = '[np][er][hr]'


def story(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


def test_plain_pages_choice_and_speaker():
    raw = story(
        ';[名前 n = "Not shown"]\r\n*start|Do not translate\r\n'
        '[名前 n = "Sample Friend"][ボイス fn="voice42"][ボイス履歴 storage="v42.ogg"]\r\n'
        ' Look [i]up[/i] [r]\r\n[term t = "sky"]there[/term]![endhact] [mt]' + PAGE
        + '[stopse buf="1"]\r\nNarration' + PAGE + '\r\n'
        + '[link target="*label" onenter="a[1] = 2"]Take the boat[endlink]\r\n')
    assert h.candidate('scenario/test.ks', raw)
    doc = h.parse(raw, CFG)
    assert doc.format_id == 'vn_kirikiri:kag'
    assert [u.source for u in doc.units] == ['Look', 'up', 'there', '!', 'Narration', 'Take the boat']
    assert [u.speaker for u in doc.units] == ['Sample Friend'] * 4 + [None, None]
    assert h.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    edits = {doc.units[0].key: 'Spójrz', doc.units[2].key: '空 🐈', doc.units[-1].key: '舟'}
    expected = raw.decode('utf-16-le').replace('Look', 'Spójrz').replace('there', '空 🐈').replace('Take the boat', '舟')
    changed = h.render(doc, edits, CFG)
    assert changed == expected.encode('utf-16-le')
    assert h.parse(changed, CFG).units == tuple(
        replace(u, source=edits.get(u.key, u.source)) for u in doc.units)


@pytest.mark.parametrize('name', ['&f.current', '%alias', '?', '？', 'sprite_12', '"Name"', ''])
def test_nonliteral_unknown_or_asset_identifier_is_never_a_speaker(name):
    doc = h.parse(story(f'[名前 n = "{name}"][ボイス fn="voice"]\nLine' + PAGE), CFG)
    assert [(u.source, u.speaker) for u in doc.units] == [('Line', None)]


@pytest.mark.parametrize('boundary', ['[名前なし]', '[eval exp="v = 1"]', '[jump target="*test"]',
                                     ';comment', '*label', '[stopse]', ''])
def test_do_not_carry_across_boundaries(boundary):
    raw = story('[名前 n="Ada"]\n' + boundary + '\nVisible' + PAGE)
    assert h.parse(raw, CFG).units[0].speaker is None


@pytest.mark.parametrize('hidden', ['[iscript]a[endscript]', '@iscript\nx\n@endscript', '[ignore]x[endignore]',
                                    '[macro name="secret"]x[endmacro]', '[eval exp="x"]x', '[bogus]x',
                                    '[name attr="unterminated]', '[f[x]]', '@eval exp="x"', '\x00'])
def test_refuse_control_blocks_and_ambiguous_line(hidden):
    with pytest.raises(FormatError):
        h.parse(story(hidden + '\nVisible' + PAGE), CFG)


@pytest.mark.parametrize('value', ['[jump]', 'x\ny', 'x\r', '\uffff[', ';comment', '@call', '*target',
                                   'x\u2028y', 'x\u0085y', 'x\0y', '\ud800', ' text', 'x' * 8193, None])
def test_reject_control_injection_and_invalid_targets(value):
    doc = h.parse(story('Line' + PAGE), CFG)
    with pytest.raises(FormatError):
        h.render(doc, {doc.units[0].key: value}, CFG)


def test_refuse_stale_document_and_invalid_configuration():
    raw = story('Line' + PAGE)
    doc = h.parse(raw, CFG)
    for bad in (replace(doc, raw=story('Old' + PAGE)), replace(doc, state=None),
                replace(doc, units=()), replace(doc, format_id='other')):
        with pytest.raises(FormatError):
            h.render(bad, {}, CFG)
    for config in (None, {}, dict(CFG, encoding='utf-8'), dict(CFG, variant='kag-text-v1'), dict(CFG, extra='a')):
        with pytest.raises(FormatError):
            h.parse(raw, config)
    with pytest.raises(FormatError):
        h.render(doc, {'not-a-key': 'text'}, CFG)
    for broken in (raw[2:], raw[:-1], story('[np]'), story(';text' + PAGE), b'\xff\xfe' * 2097153):
        with pytest.raises(FormatError):
            h.parse(broken, CFG)
    assert not h.candidate('scenario/test.tjs', raw)
    assert not h.candidate('test.ks', story('[macro name="test"]'))


def test_stock_bracket_anomalies_are_not_editable():
    raw = story('一[[l]r]\r\n二[l]r]\r\n三][r]\r\n四[[r]\r\n五' + PAGE)
    doc = h.parse(raw, CFG)
    assert [u.source for u in doc.units] == list('一二三四五')
    assert h.render(doc, {doc.units[0].key: 'Zero'}, CFG) == raw.replace(
        '一'.encode('utf-16-le'), 'Zero'.encode('utf-16-le'))
