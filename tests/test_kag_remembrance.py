# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten controls with synthetic speaker labels only."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_wrap as wrap
from scriptneko.sdk import FormatError


CFG = wrap.config('utf-16-le')
BODY = '[nowait]\\\r\n{}\r\n[endnowait]\\\r\n{}[l]{}[p]'


def _pair(value):
    return ' '.join(f'[wrap text="{part}"]{part}' for part in value.split(' '))


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _raw(name='Aly Jade', template=BODY):
    return BOM_UTF16_LE + template.format(_pair(f'＜{name}＞'), _pair('Hey'), _pair('After')).encode('utf-16-le')


@pytest.fixture
def reviewed(monkeypatch):
    layouts = {_digest(BODY.format('\0', '\0', '\0')): _digest(_pair('＜Aly Jade＞'))}
    monkeypatch.setattr(wrap, '_REMEMBRANCE', layouts)
    monkeypatch.setattr(wrap, '_CONTINUATIONS', {_digest(_pair('＜Aly Jade＞')): '0'})
    return _raw()


def test_preserve_labels_and_keys_and_do_not_infer_speakers_from_quotes(reviewed):
    old = wrap.parse(reviewed, CFG)
    assert [u.source for u in old.units] == ['＜Aly Jade＞', 'Hey', 'After']
    assert [u.speaker for u in old.units] == [None] * 3
    d = wrap.parse_labeled(reviewed, CFG)
    assert [(u.order, u.speaker) for u in d.units] == [(0, 'Aly Jade'), (1, None)]
    assert [u.key for u in d.units] == [u.key for u in old.units[1:]]
    assert wrap.render_labeled(d, {u.key: u.source for u in d.units}, CFG) == reviewed
    changed = wrap.render_labeled(d, {d.units[0].key: 'Bądź zdrów', d.units[1].key: '“Again”'}, CFG)
    assert _pair('＜Aly Jade＞').encode('utf-16-le') in changed
    after = wrap.parse_labeled(changed, CFG)
    assert [(u.speaker, u.source) for u in after.units] == [('Aly Jade', 'Bądź zdrów'), (None, '“Again”')]
    assert wrap.render_labeled(after, {u.key: u.source for u in d.units}, CFG) == reviewed
    with pytest.raises(FormatError):
        wrap.render_labeled(d, {old.units[0].key: 'New'}, CFG)
    with pytest.raises(FormatError):
        wrap.render_labeled(d, {d.units[0].key: '[l]'}, CFG)
    fake = replace(d, units=(replace(d.units[0], speaker='Someone'), *d.units[1:]))
    with pytest.raises(FormatError):
        wrap.render_labeled(fake, {}, CFG)


@pytest.mark.parametrize('bad', [
    _raw('Aly Jane'), _raw('??'), _raw(template=BODY.replace('[l]', '[r]')),
    _raw(template=BODY.replace('[endnowait]', '[endnowait][wait time=15]')),
    _raw(template=BODY.replace('[nowait]', '[nowait][nowait]')),
])
def test_unqualified_layout_or_modified_name_is_rejected(reviewed, bad):
    with pytest.raises(FormatError):
        wrap.parse_labeled(bad, CFG)


def test_remembrance_requires_qualified_wide_archive_dialect():
    with pytest.raises(FormatError):
        wrap.parse_labeled(_raw(), CFG)
    with pytest.raises(FormatError):
        wrap.parse_labeled(_raw(), wrap.config())


def _review(monkeypatch, template, widths):
    name = _pair('＜Aly Jade＞')
    shape = template.format(*(['\0'] * template.count('{}')))
    labels = _digest('\n'.join([name] * template.count('[nowait]')))
    monkeypatch.setattr(wrap, '_REMEMBRANCE', {_digest(shape): labels})
    monkeypatch.setattr(wrap, '_CONTINUATIONS', {labels: widths})


def test_pinned_quote_extents_survive_removing_all_quotes(monkeypatch):
    template = BODY.replace('[l]', '[l]  {} [l] ') + '\r\n{}[p]\r\n' + BODY
    _review(monkeypatch, template, '20')
    words = ['＜Aly Jade＞', '“Hello', 'my', 'friend”', 'Later', '＜Aly Jade＞', '“Yes”', 'Again']
    raw = BOM_UTF16_LE + template.format(*map(_pair, words)).encode('utf-16-le')
    d = wrap.parse_labeled(raw, CFG)
    assert [u.speaker for u in d.units] == ['Aly Jade'] * 3 + [None, 'Aly Jade', None]
    changed = wrap.render_labeled(d, {u.key: 'Unquoted sentence' for u in d.units}, CFG)
    after = wrap.parse_labeled(changed, CFG)
    assert [(u.key, u.speaker) for u in after.units] == [(u.key, u.speaker) for u in d.units]
    assert all(u.source == 'Unquoted sentence' for u in after.units)
    assert wrap.render_labeled(after, {u.key: u.source for u in d.units}, CFG) == raw


@pytest.mark.parametrize(('separator', 'end', 'widths'), [
    ('[l]\r\n', '[p]', '1'), ('[l][r]', '[p]', '1'), ('[l]', '[l]', '1'),
    ('[l]', '[p]', '2'), ('[l]', '[p]', ''), ('[l]', '[p]', '10'),
])
def test_pinned_coverage_cannot_cross_boundaries(monkeypatch, separator, end, widths):
    template = BODY.replace('[l]', separator).replace('[p]', end)
    _review(monkeypatch, template, widths)
    with pytest.raises(FormatError):
        wrap.parse_labeled(_raw(template=template), CFG)
