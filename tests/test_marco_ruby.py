# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic synchronized Japanese ruby fields. No game files."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import marco, marco_ruby as ruby, psb_plain
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from test_marco_plain import _psb, _ruby, _scenario


CFG = ruby.config('ja')
BASE = 'ja-scene-0-texts-0-ruby-base'
READING = 'ja-scene-0-texts-0-ruby-reading'
TAIL = 'ja-scene-0-texts-0-ruby-tail'
PAIR = {BASE: '猫地空海', READING: 'ネコ イ ウ エ'}


def test_explicit_config_keeps_standard_document_unchanged():
    raw = _psb(_ruby())
    kag = KagScenario()
    assert kag.validate_config(CFG) is None
    plain = kag.parse(raw, marco.config('ja'))
    edited = kag.parse(raw, CFG)
    assert edited.units[:-2] == plain.units
    assert [(u.key, u.source, u.speaker) for u in edited.units[-2:]] == [
        (BASE, '天地空海', '空'), (READING, 'ア イ ウ エ', '空')]
    assert kag.render(edited, {}, CFG) == raw
    assert kag.render(edited, {u.key: u.source for u in edited.units}, CFG) == raw
    assert kag.render(edited, {TAIL: 'Test'}, CFG) == marco.render(plain, {TAIL: 'Test'}, marco.config('ja'))
    with pytest.raises(FormatError):
        kag.render(plain, PAIR, CFG)
    with pytest.raises(FormatError):
        kag.render(edited, PAIR, marco.config('ja'))
    with pytest.raises(FormatError):
        kag.render(plain, PAIR, marco.config('ja'))


@pytest.mark.parametrize('cfg', [None, {}, {'variant': ruby.VARIANT}, dict(CFG, extra=0),
                                 dict(CFG, locale='en'), marco.config('ja')])
def test_config(cfg):
    with pytest.raises(FormatError):
        ruby.parse(_psb(_ruby()), cfg)


def test_combined_edit_rebuilds_every_representation_and_preserves_commands():
    raw = _psb(_ruby())
    doc = ruby.parse(raw, CFG)
    changes = {**PAIR, TAIL: 'Test', doc.units[-3].key: 'Pick this'}
    result = ruby.render(doc, changes, CFG)
    fresh = ruby.parse(result, CFG)
    assert fresh.units == tuple(replace(u, source=changes.get(u.key, u.source)) for u in doc.units)
    assert ruby.render(fresh, {}, CFG) == result
    expected = _ruby('Test')
    scene = expected['scenes'][0]
    scene['selects'][0]['text'] = 'Pick this'
    row = scene['texts'][0][2][0]
    row[1:] = [text.replace('ア', 'ネコ').replace('天', '猫') for text in row[1:]]
    assert psb_plain.parse(result).root == expected


def test_reading_only_leaves_display_unchanged():
    raw = _psb(_ruby())
    result = ruby.render(ruby.parse(raw, CFG), {READING: 'アイ イ ウ エ'}, CFG)
    expected = _ruby()
    row = expected['scenes'][0]['texts'][0][2][0]
    row[1:3] = [text.replace('ア', 'アイ') for text in row[1:3]]
    assert psb_plain.parse(result).root == expected


@pytest.mark.parametrize('bad', [
    {BASE: '猫地空海'}, {BASE: '猫地空海', READING: 'ア イ ウ エ'},
    {BASE: '猫地空海', READING: 'ア イ ウ ネコ'}, {BASE: '猫犬空海', READING: 'ネコ イ ウ エ'},
    {**PAIR, BASE: '猫地空'}, {**PAIR, BASE: 'a地空海'}, {**PAIR, BASE: '猫地空海山'},
    {READING: 'ア イ ウ'}, {READING: 'ネコウ イ ウ エ'}, {READING: 'ア  イ ウ エ'},
    {READING: 'ア イ ウ [x]'}, {READING: 'ア イ ウ あ'}, {READING: 'ア イ ウ エ '},
    {TAIL: '」'}, {TAIL: '[cmd]'}, {TAIL: 'x' * 16383}, {TAIL: 3}, {'bad': 'x'},
])
def test_reject_unmatched_or_injected_edits(bad):
    with pytest.raises(FormatError):
        ruby.render(ruby.parse(_psb(_ruby()), CFG), bad, CFG)


@pytest.mark.parametrize('field', [1, 2, 3])
def test_three_synchronized_fields_required(field):
    source = _ruby()
    row = source['scenes'][0]['texts'][0][2][0]
    row[field] = row[field].replace('残', '別')
    with pytest.raises(FormatError):
        ruby.parse(_psb(source), CFG)


def test_wrong_population_or_tampered_snapshot():
    with pytest.raises(FormatError):
        ruby.parse(_psb(_scenario()), CFG)
    source = _ruby()
    rows = source['scenes'][0]['texts']
    rows[1][2][0] = rows[0][2][0].copy()
    with pytest.raises(FormatError):
        ruby.parse(_psb(source), CFG)
    rows[1][2][0][2] = 'broken'
    with pytest.raises(FormatError):
        ruby.parse(_psb(source), CFG)
    doc = ruby.parse(_psb(_ruby()), CFG)
    with pytest.raises(FormatError):
        ruby.render(replace(doc, state=replace(doc.state, tail=1)), PAIR, CFG)


def test_replay_checks_exact_original_and_every_byte(monkeypatch):
    raw = _psb(_ruby())
    result = ruby.render(ruby.parse(raw, CFG), PAIR, CFG)
    assert not ruby.replay(raw, result)
    monkeypatch.setattr(ruby, '_STOCK_PATCH_SCN', sha256(raw).hexdigest())
    assert ruby.replay(raw, result)
    assert not ruby.replay(raw, raw)
    unrelated = psb_plain.rewrite_paths(result, {('scenes', 0, 'lines', 0, 0): 'different'})
    assert not ruby.replay(raw, unrelated)
    desync = psb_plain.rewrite_paths(result, {('scenes', 0, 'texts', 0, 2, 0, 2): 'bad'})
    with pytest.raises(FormatError):
        ruby.replay(raw, desync)
