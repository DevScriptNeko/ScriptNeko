# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten synthetic data only. Reuse the repository's tiny PSB builder."""
from dataclasses import replace

import pytest

from plugins.vn_kirikiri import nora, psb_plain
from scriptneko.sdk import FormatError
from test_marco_plain import _psb


def _choice(text):
    return {'text': text, 'searchtext': text, 'speechtext': text}


def _scenario():
    localized = [[None, '行く%w$wcwait;ぞ', '行くぞ', '行くぞ'],
                 ['Sky', 'Go%w$wcwait;now', 'Gonow', 'Gonow'],
                 ['云', '云'], ['雲', '雲']]
    other = [['先生', '声'], ['Teacher', 'Voice'], ['老师', '发言'], ['老師', '發言']]
    choice = {'storage': 'Go', 'target': '*next', 'text': '選択',
              'language': [None, _choice('Go'), _choice('云'), _choice('雲')]}
    scene = {'lines': [['command', 'Go']], 'texts': [
        ['空', None, localized, [{'name': '空', 'voice': 'resource01'}], 0, {}],
        ['先生', '先生', other, [{'name': '先生'}, {'name': '空'}], 0, {}],
        [None, None, [[None, '雲'], [None, 'Go'], [None, '云'], [None, '雲']], None, 0, {}],
    ], 'selects': [choice]}
    return {'scenes': [scene], 'hash': 'unchanged', 'outlines': [], 'llmap': [], 'name': 'demo'}


def test_language_order_scope_and_speaker_sources():
    raw = _psb(_scenario())
    assert nora.languages(raw) == ('ja', 'en', 'zh-CN', 'zh-TW')
    assert nora.candidate('test.SCN', raw)
    assert not nora.candidate('test.ks', raw)
    assert not nora.candidate('test.scn', b'bad')
    assert [u.source for u in nora.parse(raw, nora.config('zh-TW')).units] == ['雲', '發言', '雲', '雲']
    doc = nora.parse(raw, nora.config('en'))
    assert [(u.source, u.speaker) for u in doc.units] == [
        ('Go', 'Sky'), ('now', 'Sky'), ('Voice', None), ('Go', None), ('Go', None)]
    assert [u.speaker for u in nora.parse(raw, nora.config('ja')).units] == ['空', '空', None, None, None]
    assert nora.render(doc, {}, nora.config('en')) == raw
    assert nora.render(doc, {u.key: u.source for u in doc.units}, nora.config('en')) == raw


def test_keep_native_pause_update_both_derivatives_and_separate_choice_alias():
    obj = _scenario()
    raw = _psb(obj)
    cfg = nora.config('en')
    doc = nora.parse(raw, cfg)
    edits = {doc.units[0].key: 'Chodź', doc.units[1].key: ' już', doc.units[4].key: 'Idź'}
    changed = nora.render(doc, edits, cfg)
    obj['scenes'][0]['texts'][0][2][1] = ['Sky', 'Chodź%w$wcwait; już', 'Chodź już', 'Chodź już']
    obj['scenes'][0]['selects'][0]['language'][1] = _choice('Idź')
    assert psb_plain.parse(changed).root == obj
    assert nora.parse(changed, nora.config('ja')).units == nora.parse(raw, nora.config('ja')).units
    assert nora.parse(changed, cfg).units == tuple(
        replace(u, source=edits.get(u.key, u.source)) for u in doc.units)


def test_literal_and_newline_boundaries():
    obj = _scenario()
    obj['scenes'][0]['texts'][0][2][1] = ['Sky', r'Hi\nA\%B\#C', 'HiA%B#C', 'HiA%B#C']
    cfg = nora.config('en')
    doc = nora.parse(_psb(obj), cfg)
    assert [u.source for u in doc.units[:4]] == ['Hi', 'A', 'B', 'C']
    changed = nora.render(doc, {doc.units[1].key: 'XX'}, cfg)
    assert psb_plain.parse(changed).root['scenes'][0]['texts'][0][2][1] == [
        'Sky', r'Hi\nXX\%B\#C', 'HiXX%B#C', 'HiXX%B#C']


def test_mismatched_voice_does_not_supply_a_speaker():
    obj = _scenario()
    obj['scenes'][0]['texts'][0][3][0]['name'] = 'another'
    for locale in ('ja', 'en'):
        assert all(u.speaker is None for u in nora.parse(_psb(obj), nora.config(locale)).units)


@pytest.mark.parametrize('bad', [' ', '', 'invalid%w$wcwait;', r'\n', '#', '[command]', '\0', 'x' * 16385])
def test_bad_translation(bad):
    cfg = nora.config('en')
    doc = nora.parse(_psb(_scenario()), cfg)
    with pytest.raises(FormatError):
        nora.render(doc, {doc.units[0].key: bad}, cfg)


def test_unqualified_controls_and_nonlocalized_script_are_excluded():
    obj = _scenario()
    obj['scenes'][0]['texts'][0][2][1][2] = 'unrelated'
    obj['scenes'][0]['selects'][0]['language'][1]['searchtext'] = 'different'
    doc = nora.parse(_psb(obj), nora.config('en'))
    assert [u.source for u in doc.units] == ['Voice', 'Go']
    del obj['llmap']
    assert not nora.candidate('other.scn', _psb(obj))
    with pytest.raises(FormatError):
        nora.parse(_psb(obj), nora.config('en'))


def test_snapshot_language_and_key():
    cfg = nora.config('en')
    doc = nora.parse(_psb(_scenario()), cfg)
    with pytest.raises(FormatError):
        nora.render(doc, {'unknown': 'Good'}, cfg)
    with pytest.raises(FormatError):
        nora.render(doc, {}, nora.config('zh-TW'))
    with pytest.raises(FormatError):
        nora.render(replace(doc, units=doc.units[1:]), {}, cfg)
    with pytest.raises(FormatError):
        nora.validate_config({'variant': nora.VARIANT, 'locale': 'fr'})
    with pytest.raises(FormatError):
        nora.validate_config({**cfg, 'extra': True})


@pytest.mark.parametrize(('locale', 'index', 'before', 'after'), [
    ('ja', 0,
     ['先%w$wcwait;[あ]青[そら]空の日', '先あそらの日', '先青空の日'],
     ['A%w$wcwait;[あ]青[そら]空B', 'AあそらB', 'A青空B']),
    ('ja', 0,
     ['朝[・]来[・]るよ', '朝来るよ', '朝来るよ'],
     ['A[・]来[・]るB', 'A来るB', 'A来るB']),
    ('en', 1,
     [r'Books\&Pens', 'Books${$38}Pens', 'Books${$38}Pens'],
     [r'A\&B', 'A${$38}B', 'A${$38}B']),
    ('zh-CN', 2, ['云\x08雾'], ['A\x08B']),
    ('zh-TW', 3, ['雲\x08霧'], ['A\x08B']),
])
def test_native_boundaries_and_parallel_text(locale, index, before, after):
    scenario = _scenario()
    cell = scenario['scenes'][0]['texts'][0][2][index]
    cell[1:] = before
    raw = _psb(scenario)
    cfg = nora.config(locale)
    doc = nora.parse(raw, cfg)
    assert nora.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    keys = [u.key for u in doc.units if '-texts-0-' in u.key]
    assert len(keys) == 2
    changed = nora.render(doc, dict(zip(keys, 'AB', strict=True)), cfg)
    cell[1:] = after
    assert psb_plain.parse(changed).root == scenario
    fresh = nora.parse(changed, cfg)
    assert [u.source for u in fresh.units if u.key in keys] == ['A', 'B']
    assert [u.speaker for u in fresh.units] == [u.speaker for u in doc.units]


def test_choice_mark_keeps_glyph_target_storage_and_localized_choices():
    scenario = _scenario()
    choice = scenario['scenes'][0]['selects'][0]
    choice['text'] = '今[、]雨なら'
    cfg = nora.config('ja')
    doc = nora.parse(_psb(scenario), cfg)
    assert [u.source for u in doc.units[-2:]] == ['今', 'なら']
    changed = nora.render(doc, {doc.units[-2].key: 'A', doc.units[-1].key: 'B'}, cfg)
    choice['text'] = 'A[、]雨B'
    assert psb_plain.parse(changed).root == scenario


@pytest.mark.parametrize(('index', 'cell'), [
    (0, ['朝[そら]空へ', '朝空へ', '朝そらへ']),
    (0, ['朝[そら]空へ', '朝そらへ', '朝雲へ']),
    (0, ['朝[そら]空へ']),
    (0, ['朝[call]空へ', '朝callへ', '朝空へ']),
    (0, ['朝[そら]空へ%exit', '朝そらへ', '朝空へ']),
    (0, [r'A\&B', 'A${$38}B', 'A${$38}B']),
    (1, [r'A\&B', 'A${$38}B', 'A${$39}B']),
    (1, ['A\x08B']),
    (2, ['A\x08B\x08C']),
    (3, ['\x08B']),
    (2, ['A\x08B@call']),
    (0, ['朝[、]雨へ']),
])
def test_reject_ambiguous_projections_and_foreign_control_syntax(index, cell):
    scenario = _scenario()
    scenario['scenes'][0]['texts'][0][2][index][1:] = cell
    scenario['scenes'][0]['selects'][0]['text'] = '今[そら]空なら'
    doc = nora.parse(_psb(scenario), nora.config(nora._LOCALES[index]))
    assert not any('-texts-0-' in u.key for u in doc.units)
    if index == 0:
        assert not any('-selects-' in u.key for u in doc.units)
