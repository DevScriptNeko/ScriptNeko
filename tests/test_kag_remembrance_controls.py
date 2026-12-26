# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten controls with synthetic text only."""
from codecs import BOM_UTF16_LE
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_remembrance as tr, kag_wrap as wrap, kag_unicode as kag
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag


CFG = {'variant': kag.VARIANT, 'dialect': tr.STORY}
UI = dict(CFG, dialect=tr.MENU)
LEGACY = dict(CFG, dialect='remembrance-plus')


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _example(monkeypatch, across, wrong=None):
    gap = '[l]\r\n' if across else '[l] '
    close = '[p]' if across else '[l]'
    start = '[nowait]\\\r\n{}\r\n[endnowait]\\\r\n{}'
    shape = start + (wrong if wrong is not None else gap) + '{}[l]  {}' + close + '\r\n*part1|\r\n[er]\\\r\n' + start + '[p]'
    name = wrap._wrap('＜Alice＞')
    other = wrap._wrap('＜Bob＞')
    digest = _digest(name + '\n' + other)
    monkeypatch.setattr(wrap, '_REMEMBRANCE', {_digest(shape.format(*['\0'] * 6)): digest})
    monkeypatch.setattr(wrap, '_CONTINUATIONS', {digest: '00'})
    body = shape.format(name, wrap._wrap('“Ready'), wrap._wrap('in', across), wrap._wrap('time”'),
                        other, wrap._wrap('After'))
    raw = BOM_UTF16_LE + body.encode('utf-16-le')
    first, a, b, _ = kag.parse(raw, LEGACY).units
    monkeypatch.setattr(tr, '_QUOTES', {first.key: ((a.key, b.key), (gap, '[l]  '), (across, False), close)})
    return raw


@pytest.mark.parametrize('across', [True, False])
def test_reviewed_continuations_remain_bound_without_translated_quotes(monkeypatch, across):
    raw = _example(monkeypatch, across)
    old = kag.parse(raw, LEGACY)
    assert [u.speaker for u in old.units] == ['Alice', None, None, 'Bob']
    document = kag.parse(raw, CFG)
    assert [u.key for u in document.units] == [u.key for u in old.units]
    assert [u.speaker for u in document.units] == ['Alice', 'Alice', 'Alice', 'Bob']
    assert kag.render(document, {}, CFG) == raw
    edits = {u.key: 'Dzień ' + str(u.order) for u in document.units}
    changed = kag.render(document, edits, CFG)
    again = kag.parse(changed, dict(CFG, variant=kag.LOCAL))
    assert again.units == tuple(replace(u, source=edits[u.key]) for u in document.units)
    assert kag.render(again, {u.key: u.source for u in document.units}, dict(CFG, variant=kag.LOCAL)) == raw
    with pytest.raises(FormatError):
        kag.render(old, edits, CFG)
    with pytest.raises(FormatError):
        kag.parse(changed.replace('Alice'.encode('utf-16-le'), 'Clara'.encode('utf-16-le')), CFG)


@pytest.mark.parametrize('gap', ['[l][jump target=*else]', '[l][er]', '[p]', '[l][call storage=demo.ks]', '[l][cm]'])
def test_unexpected_command_breaks_the_quote_even_on_pinned_base(monkeypatch, gap):
    raw = _example(monkeypatch, False, gap)
    with pytest.raises(FormatError):
        kag.parse(raw, CFG)


def test_a_name_command_is_already_refused_before_extra_bindings(monkeypatch):
    with pytest.raises(FormatError):
        _example(monkeypatch, False, '[l][name]')


@pytest.fixture
def menu(monkeypatch):
    header = '[button graphic="same" hint="'
    tail = '"]\\\r'
    mask = _digest(header + '\0' + tail)
    monkeypatch.setattr(tr, '_CONTROLS', {1: (mask, ((1, len(header), len(tail)),))})
    return BOM_UTF16_LE + (header + 'Open' + tail).encode('utf-16-le')


def test_only_the_literal_changes(menu):
    doc = kag.parse(menu, UI)
    assert doc.units[0].source == 'Open' and not doc.units[0].speaker
    assert kag.render(doc, {}, UI) == menu
    out = kag.render(doc, {'ui-1': 'Przejdź'}, UI)
    assert out == menu.replace('Open'.encode('utf-16-le'), 'Przejdź'.encode('utf-16-le'))
    with pytest.raises(FormatError):
        kag.parse(out.replace('same'.encode('utf-16-le'), 'diff'.encode('utf-16-le')), UI)
    with pytest.raises(FormatError):
        kag.parse(out[2:], UI)


@pytest.mark.parametrize('bad', ["'", '"', '\\', 'a;b', 'text[run]', ' y', 'x\nz', 'a' * 129])
def test_reject_markup_and_escaping(menu, bad):
    with pytest.raises(FormatError):
        kag.render(kag.parse(menu, UI), {'ui-1': bad}, UI)


def test_true_remembrance_controls_are_not_generic_scripts():
    edition, = [e for e in kiri_kag._ARCHIVES if e.wide_wrap]
    assert len(kiri_kag._TRUE_CONTROLS) == len(tr._CONTROLS) == 8
    assert sum(len(slots) for _, slots in tr._CONTROLS.values()) == 48
    for name, (dialect, sha) in kiri_kag._TRUE_CONTROLS.items():
        assert dialect == tr.MENU and len(bytes.fromhex(sha)) == 32
        assert kiri_kag.candidate(edition, name)
        assert not kiri_kag.candidate(replace(edition, scripts=0), name)
        assert kiri_kag.binding(edition, name, b'wrong') is None



def test_new_story_cannot_be_added_to_a_partial_or_unrelated_plan():
    story = GameAssetRule('*.ks', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', CFG))
    assert all(not kiri_kag._io_rules(e, (story,)) for e in kiri_kag._ARCHIVES)
