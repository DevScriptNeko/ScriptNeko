# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import seven_days_native_story as native
from plugins.vn_kirikiri.seven_days import CONDITION
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_stock, kirikiri


def encoded(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture
def scenario(monkeypatch):
    ps = '[ps n=Alice v=""]'
    lines = [ps, CONDITION, 'Morning[c]', '[else]', '朝[c]', '[endif]',
             CONDITION, 'Next[call storage=a.ks target=*more]', '[else]',
             '次[call storage=a.ks target=*more]', '[endif]',
             CONDITION, 'Night[c]', '[else]', '夜[bg st=still][c]', '[endif]']
    text = ''.join(line + '\r\n' for line in lines)
    physical = text.splitlines(keepends=True)
    story = 'synthetic'
    role = (1, 'line-3-span-0', 0, sha256(ps.encode()).hexdigest(), ['line-5-ja-0'])
    monkeypatch.setitem(native.links.QUALIFIED, story, (None, None, [role]))
    _, tag = native.static.cells(physical, 11, 13, 15)
    monkeypatch.setitem(native._STATIC, story, [(11, 13, 15, tag)])
    guards = {1, 6, 11}
    raw = encoded(text)
    digests = [native._read(raw, text, physical, guards, story, 'display', lang)[1]
               for lang in ('en', 'ja')]
    monkeypatch.setitem(native._LAYOUTS, native._layout(physical, guards), (story, 'display', *digests))
    return raw


@pytest.mark.parametrize('lang,codec,values,opposite', [
    ('ja', native.SevenDaysJapaneseRubyContextExactAnchors, ('朝', '次', '夜'), 'Morning'),
    ('en', native.SevenDaysVoicedGameplayLines, ('Morning', 'Next', 'Night'), '朝'),
])
def test_stock_roles_controls_and_mirrored_text(scenario, lang, codec, values, opposite):
    path = next(iter(kiri_stock._STORIES))
    binding = kirikiri.binding('data.xp3', path, scenario, frozenset(), stock='seven-' + lang)
    obj = codec()
    assert binding.codec_id == obj.format_id
    config = binding.config
    doc = obj.parse(scenario, config)
    assert tuple(u.source for u in doc.units) == values
    assert tuple(u.speaker for u in doc.units) == ('Alice', None, None)
    assert obj.render(doc, {u.key: u.source for u in doc.units}, config) == scenario
    edited = {unit.key: 'Znak ' + str(i) for i, unit in enumerate(doc.units)}
    output = obj.render(doc, edited, config)
    expected = scenario
    for u in doc.units:
        expected = expected.replace(u.source.encode('utf-16-le'), edited[u.key].encode('utf-16-le'))
    assert expected == output
    fresh = codec().parse(output, config)
    assert fresh.units == tuple(replace(u, source=edited[u.key]) for u in doc.units)
    assert obj.render(fresh, {u.key: u.source for u in doc.units}, config) == scenario
    for old in (opposite, 'Alice', 'target=*more', 'bg st=still', 'v=""'):
        with pytest.raises(FormatError):
            obj.parse(scenario.replace(old.encode('utf-16-le'), 'tampered'.encode('utf-16-le')), config)
    for value in ('*route', '[jump target=*more]', 'new\nline', '@iscript', ';comment', ''):
        with pytest.raises(FormatError):
            obj.render(doc, {doc.units[0].key: value}, config)
    with pytest.raises(FormatError):
        obj.parse(scenario, {'variant': 'seven-days-stock-other-stories-v1'})


def test_stock_native_pins_are_required(scenario, monkeypatch):
    doc = native.SevenDaysJapaneseRubyContextExactAnchors()
    monkeypatch.setattr(native, '_LAYOUTS', {})
    with pytest.raises(FormatError):
        doc.parse(scenario, doc.native_config)
    legacy = doc.parse(scenario, native.ANCHOR_CONFIG)
    assert [(u.source, u.speaker) for u in legacy.units] == [('朝', None)]
    assert doc.render(legacy, {}, native.ANCHOR_CONFIG) == scenario
    assert native.SevenDaysVoicedGameplayLines().parse(scenario, native.ENGLISH).units[0].speaker is None


def test_stock_speaker_witness_cannot_bind_across_a_branch(scenario, monkeypatch):
    old = native.links.QUALIFIED['synthetic'][2][0]
    monkeypatch.setitem(native.links.QUALIFIED, 'synthetic', (None, None, [(*old[:-1], ['line-10-ja-0'])]))
    with pytest.raises(FormatError):
        native.parse(scenario, 'ja', native.SevenDaysJapaneseRubyContextExactAnchors.format_id)


@pytest.mark.parametrize('bad', ['\n' * 100_001, '\v' * 10_000, '\u2029' * 50])
def test_stock_rejects_unexpected_line_boundaries(bad):
    with pytest.raises(FormatError) as error:
        native.parse(encoded(bad), 'ja', native.SevenDaysJapaneseRubyContextExactAnchors.format_id)
    assert error.value.diagnostic.code == 'limit'
