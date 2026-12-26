# SPDX-License-Identifier: GPL-3.0-only
"""Window titles and separate history rows in the 11 reviewed language slots."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import FormatError, GameAssetError
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_locale_xp3 import native

NEW = dict(CFG, dialect=morgana.DISPLAY)
PAGE = ('\t[title name="　Winter "]\r\n[2actor]Hello[p][cm]\r\n;[hisout txt="Comment"]\r\n'
        '[red][hc][hisout txt="　Echo"][i][hisout txt="B"][/i][hisout txt="C "][hr]\r\n'
        '[hisout txt="Again"][/hc][/red][hr]\r\n'
        '[hr][hisout txt="Word"]\t\t   \r\n[c text="Old"]\r\n')


def test_mixed_formatting_and_indentation():
    raw = _raw(PAGE)
    doc = morgana.parse(raw, NEW)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('title-1-1', 'Winter', None), ('line-2-span-1', 'Hello', '2actor'),
        ('history-4-3', 'Echo', None), ('history-4-5', 'B', None), ('history-4-7', 'C', None),
        ('history-5-1', 'Again', None), ('history-6-2', 'Word', None), ('caption-7-1', 'Old', None)]
    for dialect in (morgana.CAPTIONS, morgana.ZH_DISPLAY):
        assert [u.source for u in morgana.parse(raw, dict(CFG, dialect=dialect)).units] == ['Hello', 'Old']
    assert [u.source for u in morgana.parse(raw, CFG).units] == ['Hello']
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, NEW) == raw
    edits = {'title-1-1': 'Zima', 'history-4-5': 'Tło', 'history-6-2': '単語'}
    edited = morgana.render(doc, edits, NEW)
    assert edited == _raw(PAGE.replace('Winter', 'Zima').replace('B', 'Tło').replace('Word', '単語'))
    assert morgana.render(morgana.parse(edited, NEW), {u.key: u.source for u in doc.units}, NEW) == raw


def test_long_repeated_history_line_is_bounded():
    block = '[hisout txt="Echo"][hr]'
    page = block * 14 + '\r\n' + block * 25 + '\r\n[2actor]Hi[p][cm]'
    doc = morgana.parse(_raw(page), NEW)
    keys = [f'history-1-{i}' for i in range(1, 28, 2)]
    assert [u.key for u in doc.units] == [*keys, 'line-3-span-1']
    changed = morgana.render(doc, dict.fromkeys(keys, 'Lis'), NEW)
    assert changed == _raw(page.replace('Echo', 'Lis', 14))


def test_french_spacing_between_italic_spans_is_fixed():
    row = '[hisout txt="One"] [i][hisout txt="Two"][/i] [hisout txt="Three"][hr]\r\n'
    page = row + '[2actor]Hello[p][cm]'
    doc = morgana.parse(_raw(page), NEW)
    assert [u.source for u in doc.units] == ['One', 'Two', 'Three', 'Hello']
    assert morgana.render(doc, {'history-1-3': 'Deux'}, NEW) == _raw(page.replace('Two', 'Deux'))
    for changed in (page.replace(' [i]', '  [i]'), page.replace('[/i] ', '[/i]')):
        assert [u.source for u in morgana.parse(_raw(changed), NEW).units] == ['Hello']


@pytest.mark.parametrize('bad', [
    '[hisout text="wrong"]', '[hisout txt="&var"]', '[hisout txt="%arg"]',
    '[title name="variable" cond="1"]', '[hisout txt="a"][eval exp="x"]',
    '[hisout txt="a"][hisout text="b"]', '[unknown][hisout txt="a"]',
    '[i cond="f.flag"][hisout txt="a"]', '[hr] [hisout txt="a"]', '[hr][title name="x"]',
    '[hisout txt="a"][hisout txt="%arg"]', '[hisout txt="a"] Literal',
])
def test_dynamic_and_unreviewed_layouts_are_excluded(bad):
    page = bad + '\r\n[2actor]Hi[p][cm]'
    assert not any(u.key.startswith(('history-', 'title-')) for u in morgana.parse(_raw(page), NEW).units)


@pytest.mark.parametrize('bad', ['x[hr]', '', ' x', 'x ', 'x\x00', 'x\r\n', r'\n', '&v', 'x"', 'x' * 513])
def test_nonliteral_translations_rejected(bad):
    doc = morgana.parse(_raw(PAGE), NEW)
    with pytest.raises(FormatError):
        morgana.render(doc, {'history-4-5': bad}, NEW)


@pytest.mark.parametrize('title,locale', [
    ('morgana', 'en'), ('morgana', 'fr'), ('morgana', 'it'), ('morgana', 'ja'),
    ('morgana', 'ko'), ('morgana', 'pt-BR'), ('morgana', 'ru'),
    ('requiem', 'en'), ('requiem', 'fr'), ('requiem', 'ja'), ('requiem', 'ko'),
])
def test_locale_specific_pins_and_fixed_layout(monkeypatch, title, locale):
    key = (title, locale + '-window')
    stock, = [s for s in loc._MORGANA_WINDOW if (s.title, s.locale) == key]
    assert loc._DISPLAY[key] == stock.digest
    assert (title, 'zh-CN-window') not in loc._DISPLAY
    macro = _raw(_marker() + '\r\n[macro name=c][emb exp=mp.text][endmacro]')
    slot, raw, notice = native(locale, [('scenario/macro.ks', macro), ('scenario/sample.ks', _raw(PAGE))])
    window = replace(slot, title=title, path=stock.path, locale=key[1])
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {window.variant: window})
    stream, codec = BytesIO(raw), XP3ArchiveCodec()
    cfg = {'variant': window.variant}
    index = codec.inspect(stream, cfg)
    assert codec.locale_context(stream, index, cfg) == CFG
    monkeypatch.setitem(loc._CENTERED_MACROS, key, sha256(macro).hexdigest())
    assert codec.locale_context(stream, index, cfg) == dict(CFG, dialect=morgana.CAPTIONS)
    monkeypatch.setitem(loc._DISPLAY, key, slot.digest)
    assert codec.locale_context(stream, index, cfg) == NEW
    member, = [item for item in index.members if item.name == 'scenario/sample.ks']
    for changed in (PAGE.replace('[/i]', '[/red]'), PAGE.replace('\t[title', '[title'),
                    PAGE.replace('[hr]', '[p]'), PAGE.replace('Echo', '%arg')):
        with pytest.raises(GameAssetError):
            codec.rebuild(stream, index, {member.key: BytesIO(_raw(changed))}, BytesIO(), cfg)
    edited = _raw(PAGE.replace('Winter', 'Zima').replace('Echo', 'Głos'))
    out = BytesIO()
    codec.rebuild(stream, index, {member.key: BytesIO(edited)}, out, cfg)
    fresh = XP3ArchiveCodec()
    reopened = fresh.inspect(out, cfg)
    assert fresh.locale_context(out, reopened, cfg) == NEW
    result = BytesIO()
    fresh.read_member(out, reopened, member.key, result, cfg)
    assert result.getvalue() == edited
    assert stream.getvalue() == raw
