# SPDX-License-Identifier: GPL-3.0-only
"""Separate, reviewed single-line visual transitions in True Remembrance."""
from codecs import BOM_UTF16_LE
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_wrap as wrap
from scriptneko.sdk import FormatError


CFG = wrap.config('utf-16-le')
CHANGE = '[l][backlay][pimage storage="Ab-1" layer=0 page=back][trans method="crossfade" time=200][wt]  '


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _pair(word):
    return f'[wrap text="{word}"]{word}'


def _fixture(monkeypatch, gap=CHANGE, tail='[p]', width=1, indent=False):
    label = _pair('＜Alice＞')
    shape = '[nowait]\\\r\n{}\r\n[endnowait]\\\r\n{}' + gap + '{}' + tail + '\r\n{}[p]'
    name = _digest(label)
    monkeypatch.setattr(wrap, '_REMEMBRANCE', {_digest(shape.format(*['\0'] * 4)): name})
    monkeypatch.setattr(wrap, '_CONTINUATIONS', {name: '0'})
    monkeypatch.setattr(wrap, '_VISUAL_CONTINUATIONS', {name: {0: width}})
    body = shape.format(label, _pair('“Welcome'), _pair(('　' if indent else '') + 'home”'), _pair('Later'))
    return BOM_UTF16_LE + body.encode('utf-16-le')


@pytest.mark.parametrize('gap, indent', [
    (CHANGE, False),
    ('[l]', True),
    (CHANGE.replace('[backlay]', '[wrap text="　"]　[backlay]'), False),
    (CHANGE.rstrip() + ' ...[l] ', False),
    ('[l][pimage storage="A-1" layer=1 page=fore] ', False),
])
def test_reviewed_visual_continuation_does_not_change_legacy_bindings(monkeypatch, gap, indent):
    raw = _fixture(monkeypatch, gap, indent=indent)
    legacy = wrap.parse_labeled(raw, CFG)
    assert [u.speaker for u in legacy.units] == ['Alice', None, None]
    d = wrap.parse_extended(raw, CFG)
    assert [u.speaker for u in d.units] == ['Alice', 'Alice', None]
    assert [u.key for u in legacy.units] == [u.key for u in d.units]
    assert wrap.render_extended(d, {}, CFG) == raw
    with pytest.raises(FormatError):
        wrap.render_extended(legacy, {}, CFG)
    with pytest.raises(FormatError):
        wrap.render_extended(d, {d.units[1].key: '[name]'}, CFG)
    edits = {u.key: 'Dzień dobry' for u in d.units}
    changed = wrap.render_extended(d, edits, CFG)
    assert gap.encode('utf-16-le') in changed
    fresh = wrap.parse_extended(changed, CFG)
    assert [(u.key, u.speaker, u.source) for u in fresh.units] == [
        (u.key, u.speaker, edits[u.key]) for u in d.units]
    assert wrap.render_extended(fresh, {u.key: u.source for u in d.units}, CFG) == raw


@pytest.mark.parametrize('gap', [
    '[l]\r\n', '[l][p]', '[l][cm]', '[l][jump target=*else]', '[l][name]',
    CHANGE.replace('Ab-1', '&dyn'), CHANGE.replace('[wt]', '[wt][r]'),
])
def test_even_reviewed_extents_reject_unexpected_controls(monkeypatch, gap):
    raw = _fixture(monkeypatch, gap)
    with pytest.raises(FormatError):
        wrap.parse_extended(raw, CFG)


def test_missing_page_or_changed_name_rejected(monkeypatch):
    raw = _fixture(monkeypatch, tail='[l]')
    with pytest.raises(FormatError):
        wrap.parse_extended(raw, CFG)
    valid = _fixture(monkeypatch)
    with pytest.raises(FormatError):
        wrap.parse_extended(valid.replace('Alice'.encode('utf-16-le'), 'Clara'.encode('utf-16-le')), CFG)
    with pytest.raises(FormatError):
        wrap.parse_extended(valid.replace('Ab-1'.encode('utf-16-le'), 'Aa-2'.encode('utf-16-le')), CFG)
