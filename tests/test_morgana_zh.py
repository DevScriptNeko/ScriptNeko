# SPDX-License-Identifier: GPL-3.0-only
"""Simplified Chinese caption pins and an original synthetic archive."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_locale_xp3 import native


@pytest.mark.parametrize('title,digest', [
    ('morgana', '4382900a69876e9fe1bfc81e7349c8672a05dc5757280942e47ab50923b00251'),
    ('requiem', '39e434c9755ead5b4b57cbc32ed7fa28e187f05039e2ea2b582759b990fe1d89'),
])
def test_zh_centered_fields_pin_ignore_comments_and_preserve_padding(monkeypatch, title, digest):
    assert loc._CENTERED_MACROS[title, 'zh-CN-window'] == digest
    assert (title, 'zh-CN') not in loc._CENTERED_MACROS
    assert (title, 'zh-CN-ui') not in loc._CENTERED_MACROS
    macro = _raw(_marker() + '\r\n[macro name=c][emb exp=mp.text][endmacro]')
    page = '[2actor]\r\n;[c text="夜"]\r\n早安[c text="　夜 "][p][cm]\r\n'
    slot, raw, notice = native('zh-CN', [('scenario/macro.ks', macro),
                                         ('scenario/sample.ks', _raw(page))])
    slot = replace(slot, title=title, path='data_zh.xp3')
    window = replace(slot, locale='zh-CN-window')
    ui = replace(slot, locale='zh-CN-ui')
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'SLOTS', (slot,))
    monkeypatch.setattr(loc, '_MORGANA_UI', (ui,))
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {s.variant: s for s in (slot, ui, window)})
    source = BytesIO(raw)
    codec = XP3ArchiveCodec()
    config = {'variant': window.variant}
    index = codec.inspect(source, config)
    assert codec.locale_context(source, index, config) == CFG
    monkeypatch.setitem(loc._CENTERED_MACROS, (title, window.locale), sha256(macro).hexdigest())
    for legacy in (slot, ui):
        old = {'variant': legacy.variant}
        assert codec.locale_context(source, codec.inspect(source, old), old) == CFG
    current = codec.locale_context(source, index, config)
    assert current == dict(CFG, dialect=morgana.CAPTIONS)
    member, = [e for e in index.members if e.name == 'scenario/sample.ks']
    doc = morgana.parse(_raw(page), current)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('line-3-span-0', '早安', '2actor'), ('caption-3-1', '夜', None)]
    edited = morgana.render(doc, {'caption-3-1': 'Noc'}, current)
    assert edited == _raw(page.replace('　夜 ', '　Noc '))
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {member.key: BytesIO(_raw(page.replace('夜', 'Noc')))}, BytesIO(), config)
    rebuilt = BytesIO()
    codec.rebuild(source, index, {member.key: BytesIO(edited)}, rebuilt, config)
    reader = XP3ArchiveCodec()
    fresh = reader.inspect(rebuilt, config)
    assert reader.locale_context(rebuilt, fresh, config) == current
    readback = BytesIO()
    reader.read_member(rebuilt, fresh, member.key, readback, config)
    assert readback.getvalue() == edited
    assert source.getvalue() == raw
