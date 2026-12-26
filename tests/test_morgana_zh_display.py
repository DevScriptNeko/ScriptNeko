# SPDX-License-Identifier: GPL-3.0-only
"""Separate Simplified Chinese display fields and the older projections."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import FormatError, GameAssetError
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_locale_xp3 import native

NEW = dict(CFG, dialect=morgana.ZH_DISPLAY)
OLD = dict(CFG, dialect=morgana.CAPTIONS)
TEXT = ('[title name="　夏 "]\r\n[2actor]Hello[p][cm]\r\n;[hisout txt="Comment"]\r\n'
        '[hr][hisout txt="　Echo"]\r\n[hisout txt="Again"][hr]\r\n'
        '[hisout txt="Child"]\r\n[c text="Old"]\r\n')


def test_window_titles_and_history_have_no_speaker_and_keep_layout():
    doc = morgana.parse(_raw(TEXT), NEW)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('title-1-1', '夏', None), ('line-2-span-1', 'Hello', '2actor'),
        ('history-4-2', 'Echo', None), ('history-5-1', 'Again', None),
        ('history-6-1', 'Child', None), ('caption-7-1', 'Old', None)]
    old = morgana.parse(_raw(TEXT), OLD)
    assert old.units == tuple(replace(u, order=i) for i, u in enumerate((doc.units[1], doc.units[5])))
    assert morgana.parse(_raw(TEXT), CFG).units == old.units[:1]
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, NEW) == _raw(TEXT)
    changes = {'title-1-1': 'Lato', 'history-4-2': 'Głos', 'caption-7-1': 'Dawno'}
    edited = morgana.render(doc, changes, NEW)
    assert edited == _raw(TEXT.replace('夏', 'Lato').replace('Echo', 'Głos').replace('Old', 'Dawno'))
    assert morgana.render(morgana.parse(edited, NEW), {u.key: u.source for u in doc.units}, NEW) == doc.raw
    with pytest.raises(FormatError):
        morgana.render(old, changes, NEW)
    with pytest.raises(FormatError):
        morgana.render(doc, changes, OLD)


@pytest.mark.parametrize('bad', [
    '', ' ', ' x', 'x ', 'x\x00', 'x\n', r'\n', 'x\t', 'x"y', 'x[y]', '&expression', '%macro',
    'x" cond="ok', 'x\u2028', 'x' * 513, '\x60', '\u202e', '@run', '\x24{expr}',
])
@pytest.mark.parametrize('key', ['title-1-1', 'history-4-2'])
def test_unbounded_or_nonliteral_fields_rejected(key, bad):
    doc = morgana.parse(_raw(TEXT), NEW)
    with pytest.raises(FormatError):
        morgana.render(doc, {key: bad}, NEW)


def test_wrong_attribute_dynamic_entries_extra_tags_and_ignored_blocks_are_not_history():
    page = ('[hisout text="wrong"]\r\n[title name="&variable"]\r\n[hisout txt="%arg"]\r\n'
            '[hisout txt="message" cond="1"]\r\n[hr][hisout txt="two"][hr]\r\n'
            '[title name="x"][hr]\r\n[ignore]\r\n[title name="z"]\r\n[endignore]\r\n'
            '[macro name=test]\r\n[hisout txt="n"]\r\n[endmacro]\r\n'
            '[iscript]\r\n[title name="k"]\r\n[endscript]\r\n[2actor]Hi[p][cm]')
    assert [u.source for u in morgana.parse(_raw(page), NEW).units] == ['Hi']


@pytest.mark.parametrize('title', ['morgana', 'requiem'])
def test_native_display_pins_are_additional_to_existing_macro_gate(monkeypatch, title):
    stock, = [s for s in loc._MORGANA_WINDOW if s.title == title and s.locale == 'zh-CN-window']
    assert loc._ZH_DISPLAY[title] == stock.digest
    macro = _raw(_marker() + '\r\n[macro name=c][emb exp=mp.text][endmacro]')
    slot, raw, notice = native('zh-CN', [('scenario/macro.ks', macro), ('scenario/sample.ks', _raw(TEXT))])
    window = replace(slot, title=title, path='data_zh.xp3', locale='zh-CN-window')
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {window.variant: window})
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    cfg = {'variant': window.variant}
    index = codec.inspect(source, cfg)
    assert codec.locale_context(source, index, cfg) == CFG
    monkeypatch.setitem(loc._CENTERED_MACROS, (title, window.locale), sha256(macro).hexdigest())
    assert codec.locale_context(source, index, cfg) == OLD
    monkeypatch.setitem(loc._ZH_DISPLAY, title, slot.digest)
    assert codec.locale_context(source, index, cfg) == NEW
    member, = [r for r in index.members if r.name == 'scenario/sample.ks']
    for changed in (TEXT.replace('txt=', 'text='), TEXT.replace('name=', 'txt='),
                    TEXT.replace('Echo', '&expr'), TEXT.replace('Comment', 'tampered')):
        with pytest.raises(GameAssetError):
            codec.rebuild(source, index, {member.key: BytesIO(_raw(changed))}, BytesIO(), cfg)
    edited = _raw(TEXT.replace('Echo', 'Głos').replace('夏', 'Lato'))
    out = BytesIO()
    codec.rebuild(source, index, {member.key: BytesIO(edited)}, out, cfg)
    fresh = XP3ArchiveCodec()
    rebuilt = fresh.inspect(out, cfg)
    assert fresh.locale_context(out, rebuilt, cfg) == NEW
    result = BytesIO()
    fresh.read_member(out, rebuilt, member.key, result, cfg)
    assert result.getvalue() == edited
