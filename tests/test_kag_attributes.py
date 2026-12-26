# SPDX-License-Identifier: GPL-3.0-only
"""Separate literal KAG attributes on a synthetic, pinned command layout."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from unittest.mock import patch

import pytest

from plugins.vn_kirikiri import kag_attributes as attrs
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError


_SAMPLE = (
    ';[exruby ruby=comment text=test]\r\n'
    '[ps s=image n=晴子]Initial[exruby ruby=ha,ru text=晴,子]More[pe]\r\n'
    '[ps s=image m=true][exruby ruby=sky text=空][pe]\r\n'
    '[ps storage=image name=少年][exruby ruby=sea text=海][pe]\r\n'
    '[ps]Before[exruby ruby=a text=A][exruby ruby=b text=B]After[pe]\r\n'
    '[endtitle text="Original end"]\r\n'
)


def _raw(source, wide):
    return BOM_UTF16_LE + source.encode('utf-16-le') if wide else source.encode('cp932')


@pytest.fixture
def pinned(monkeypatch):
    cfg = attrs.config()
    with patch.object(attrs, '_LAYOUTS') as layouts:
        layouts.__contains__.return_value = True
        fingerprint = attrs.parse(_raw(_SAMPLE, False), cfg).state.layout
    monkeypatch.setattr(attrs, '_LAYOUTS', frozenset((fingerprint,)))
    return cfg


@pytest.mark.parametrize('wide', [False, True])
def test_distinct_attributes_keep_direct_links_and_exclude_dialogue(pinned, wide):
    raw = _raw(_SAMPLE, wide)
    doc = attrs.parse(raw, pinned)
    assert doc.format_id == attrs.FORMAT_ID
    assert [f.speaker for f in doc.state.fields] == ['晴子', None, '少年', None, None, None]
    assert [u.source for u in doc.units] == ['晴,子', 'ha,ru', '空', 'sky', '海', 'sea',
                                              'A', 'a', 'B', 'b', 'Original end']
    assert [u.order for u in doc.units] == list(range(11))
    assert doc.state.fields[-1].kind == 'endtitle'
    assert doc.state.fields[-1].reading_key is None
    assert doc.state.fields[3].ordinal == 0
    assert doc.state.fields[4].ordinal == 1
    assert attrs.render(doc, {u.key: u.source for u in doc.units}, pinned) == raw
    assert attrs.render(doc, {}, pinned) == raw


@pytest.mark.parametrize('wide', [False, True])
def test_segment_count_may_change_when_both_fields_agree(pinned, wide):
    doc = attrs.parse(_raw(_SAMPLE, wide), pinned)
    pair, *_, end = doc.state.fields
    edits = {pair.key: 'New', pair.reading_key: 'Nyu', end.key: 'Next end!'}
    result = attrs.render(doc, edits, pinned)
    expected = _SAMPLE.replace('ha,ru text=晴,子', 'Nyu text=New').replace('Original end', 'Next end!')
    assert result == _raw(expected, wide)
    fresh = attrs.parse(result, pinned)
    assert fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in doc.units)
    assert fresh.state.fields == doc.state.fields
    second = attrs.render(fresh, {pair.key: 'Łódź'}, pinned)
    assert second == _raw(expected.replace('text=New', 'text=Łódź'), True)
    assert attrs.parse(second, pinned).state.fields == doc.state.fields
    assert attrs.render(attrs.parse(second, pinned), {}, pinned) == second


@pytest.mark.parametrize('value', [
    '', 'One', 'A,', ',B', 'A,,B', 'A, B', 'A,%name', '&call,B', 'A,\\', 'A,[r]',
    'A,\t', 'A,\n', 'A,\u202e', 'A,=B', 'A,B"', 'A,\0', 'A,' + 'b' * 127, 123,
])
def test_bad_or_unpaired_segments_are_rejected(pinned, value):
    doc = attrs.parse(_raw(_SAMPLE, False), pinned)
    with pytest.raises(FormatError):
        attrs.render(doc, {doc.units[0].key: value}, pinned)


@pytest.mark.parametrize('value', ['x"]', '[jump]', '%a', '&call', 'a\\b', ' \t', 'end\n', '\ufeff'])
def test_endtitle_cannot_become_a_command(pinned, value):
    doc = attrs.parse(_raw(_SAMPLE, False), pinned)
    with pytest.raises(FormatError):
        attrs.render(doc, {doc.units[-1].key: value}, pinned)


def test_dialogue_edits_are_independent_but_commands_and_speakers_are_pinned(pinned):
    src = _raw(_SAMPLE, False)
    doc = attrs.parse(src, pinned)
    plain = {'variant': 'kag-text-v1', 'encoding': 'cp932'}
    codec = KagScenario()
    base = codec.parse(src, plain)
    key = base.units[0].key
    altered = codec.render(base, {key: 'Now [exruby ruby=example text=literal]'}, plain)
    assert attrs.parse(altered, pinned).units == doc.units
    for changed in (_SAMPLE.replace('晴子', '空'), _SAMPLE.replace('m=true', 'm=false'),
                    _SAMPLE.replace('ruby=ha,ru', 'ruby=abc'), _SAMPLE.replace('pe]', 'pe][r]')):
        with pytest.raises(FormatError):
            attrs.parse(_raw(changed, False), pinned)
    with pytest.raises(FormatError):
        attrs.render(doc, {key: 'ordinary'}, pinned)
    with pytest.raises(FormatError):
        attrs.render(replace(doc, state=None), {}, pinned)
    with pytest.raises(FormatError):
        attrs.render(replace(doc, raw=altered), {}, pinned)


@pytest.mark.parametrize('cfg', [None, {}, {'variant': 'other'}, {'variant': attrs.VARIANT, 'extra': True}])
def test_unknown_config_is_rejected(cfg):
    with pytest.raises(FormatError):
        attrs.parse(_raw(_SAMPLE, False), cfg)


def test_unregistered_layout_is_rejected():
    with pytest.raises(FormatError):
        attrs.parse(_raw(_SAMPLE, False), attrs.config())
