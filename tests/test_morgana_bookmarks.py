# SPDX-License-Identifier: GPL-3.0-only
"""Save menu page names in pinned Morgana windows. Synthetic fixtures only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.model import Binding
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native

PAGE = ('*first|  Spring \r\n[2actor]Hello[p][cm]\r\n*next|\r\n*stage-2|夏\r\n'
        'Quiet[p][cm]\r\n[title name="Title"]\r\n[hisout txt="Echo"]\r\n'
        '[c text="Hello"]\r\n\t[title name="Indented"]\r\n')


@pytest.mark.parametrize('old,new', [(morgana.DISPLAY, morgana.BOOKMARKS), (morgana.ZH_DISPLAY, morgana.ZH_BOOKMARKS)])
def test_save_fields_have_no_speaker_and_keep_boundaries(old, new):
    cfg = dict(CFG, dialect=new)
    raw = _raw(PAGE)
    doc = morgana.parse(raw, cfg)
    assert [(u.key, u.source, u.speaker) for u in doc.units[:4]] == [
        ('bookmark-1', 'Spring', None), ('line-2-span-1', 'Hello', '2actor'),
        ('bookmark-4', '夏', None), ('line-5-span-0', 'Quiet', None)]
    previous = morgana.parse(raw, dict(CFG, dialect=old))
    kept = [u for u in doc.units if not u.key.startswith('bookmark-')]
    assert tuple(replace(u, order=i) for i, u in enumerate(kept)) == previous.units
    for dialect in (morgana.CAPTIONS, morgana.DISPLAY, morgana.ZH_DISPLAY):
        assert not any(u.key.startswith('bookmark-') for u in morgana.parse(raw, dict(CFG, dialect=dialect)).units)
    assert not any(u.key.startswith('bookmark-') for u in morgana.parse(raw, CFG).units)
    with pytest.raises(FormatError):
        morgana.render(doc, {}, dict(CFG, dialect=old))
    assert morgana.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw
    edits = {'bookmark-1': 'Wiosna', 'bookmark-4': 'Lato', 'line-2-span-1': 'Cześć'}
    edited = morgana.render(doc, edits, cfg)
    assert edited == _raw(PAGE.replace('Spring', 'Wiosna').replace('夏', 'Lato').replace('Hello', 'Cześć', 1))
    assert morgana.render(morgana.parse(edited, cfg), {u.key: u.source for u in doc.units}, cfg) == raw


@pytest.mark.parametrize('bad', [
    '', ' ', ' x', 'x ', 'a*', 'a|b', 'x&f', '&f.lang', '[jump]', '%msg', 'a"b', '@link', 'x\\y',
    'x\nY', 'a\r', 'x\tY', 'x\x00', 'x\u202e', 'x\ufeff', 'x' * 129, '123',
])
def test_plain_save_names_only(bad):
    cfg = dict(CFG, dialect=morgana.BOOKMARKS)
    with pytest.raises(FormatError):
        morgana.render(morgana.parse(_raw(PAGE), cfg), {'bookmark-1': bad}, cfg)


def test_empty_dynamic_and_inactive_labels_remain_immutable():
    lines = ['*id|', '*n|  ', '*s| &variable', '*s|a|b', '**|Chapter', '*|Title', ';*id|Text',
             '*id|[macro]', '*id|123', '*id|%key', ' *id|Indented', '*id|a*', '*id|&expr',
             '[macro name=test]', '*id|Macro', '[endmacro]', '[ignore]', '*id|Off', '[endignore]',
             '[iscript]', '*id|Script', '[endscript]', '[2actor]', '*next|', 'Hello[p][cm]']
    cfg = dict(CFG, dialect=morgana.BOOKMARKS)
    raw = _raw('\r\n'.join(lines))
    doc = morgana.parse(raw, cfg)
    assert [(u.source, u.speaker) for u in doc.units] == [('Hello', None)]
    assert morgana.render(doc, {doc.units[0].key: 'Hi'}, cfg) == raw.replace(_raw('Hello')[2:], _raw('Hi')[2:])


@pytest.mark.parametrize('title,locale', [('morgana', 'en'), ('requiem', 'zh-CN')])
def test_scanner_selects_only_reviewed_conductors_and_writer_rejects_retargeting(monkeypatch, title, locale):
    key = (title, locale + '-window')
    stock, = [s for s in loc._MORGANA_WINDOW if (s.title, s.locale) == key]
    macro = _raw(_marker() + '\r\n[macro name=c][emb exp=mp.text][endmacro]')
    conductor = _raw('synthetic')
    slot, raw, notice = native(locale, [
        ('scenario/macro.ks', macro), ('scenario/sample.ks', _raw(PAGE)), ('system/Conductor.tjs', conductor)])
    window = replace(slot, title=title, path=stock.path, locale=key[1])
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {window.variant: window})
    monkeypatch.setitem(loc._CENTERED_MACROS, key, sha256(macro).hexdigest())
    zh = locale == 'zh-CN'
    monkeypatch.setitem(loc._ZH_DISPLAY if zh else loc._DISPLAY, title if zh else key, slot.digest)
    stream, codec = BytesIO(raw), XP3ArchiveCodec()
    cfg = {'variant': window.variant}
    index = codec.inspect(stream, cfg)
    assert codec.locale_context(stream, index, cfg) == dict(CFG, dialect=morgana.ZH_DISPLAY if zh else morgana.DISPLAY)
    monkeypatch.setattr(loc, '_BOOKMARK_CONDUCTORS', frozenset((sha256(conductor).hexdigest(),)))
    assets, formats = providers(kirikiri.PLUGIN_IDS)
    options = kirikiri.options_for_index(window.path, index, Binding('archive', 'vn_kirikiri:xp3', cfg),
                                         assets, stream, dict(slot=window))
    member, = [item for item in index.members if item.name == 'scenario/sample.ks']
    binding = kirikiri.binding(window.path, member.name, _raw(PAGE), frozenset(), **options)
    assert binding.config == dict(CFG, dialect=morgana.ZH_BOOKMARKS if zh else morgana.BOOKMARKS)
    doc = formats.parse(binding.codec_id, _raw(PAGE), binding.config)
    edited = formats.render(doc, {'bookmark-1': 'Wiosna'}, binding.config)
    for change in ('*new|  Spring ', '*first|  &expr ', '*first|', '*first| Spring ', '*first|  A|B '):
        bad = _raw(PAGE.replace('*first|  Spring ', change))
        with pytest.raises(GameAssetError):
            codec.rebuild(stream, index, {member.key: BytesIO(bad)}, BytesIO(), cfg)
    out = BytesIO()
    codec.rebuild(stream, index, {member.key: BytesIO(edited)}, out, cfg)
    fresh = XP3ArchiveCodec()
    reopened = fresh.inspect(out, cfg)
    assert fresh.locale_context(out, reopened, cfg) == binding.config
    result = BytesIO()
    fresh.read_member(out, reopened, member.key, result, cfg)
    assert result.getvalue() == _raw(PAGE.replace('Spring', 'Wiosna'))
    assert stream.getvalue() == raw
