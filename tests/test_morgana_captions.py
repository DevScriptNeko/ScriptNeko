# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic centered captions. No original scenarios are used."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana, morgana_hint, morgana_window
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales
from scriptneko.vn_auto.scan import scan, validate_plan
from test_morgana_plain import CFG, _marker, _raw
from test_morgana_window import template  # noqa: F401
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native
from test_vn_auto_xp3_plain import PNG

NEW = dict(CFG, dialect=morgana.CAPTIONS)


def test_native_caption_projection_and_legacy_config():
    text = ('[2actor]Hello[c text="  Winter　"][c text="夜"][r]Again[p][cm]\r\n'
            ';[c text="No"]\r\n*[c text="No"]\r\n'
            '[ignore][c text="Ignored"][endignore]\r\n'
            '[macro name=test][c text="Ignored"][endmacro]\r\n'
            '[iscript]\r\n[c text="Ignored"]\r\n[endscript]\r\n'
            '[2actor]After[p][cm]\r\n')
    codec = KagScenario()
    raw = _raw(text)
    old = codec.parse(raw, CFG)
    doc = codec.parse(raw, dict(reversed(list(NEW.items()))))
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [
        ('line-1-span-1', 'Hello', '2actor'), ('caption-1-2', 'Winter', None),
        ('caption-1-3', '夜', None), ('line-1-span-4', 'Again', None),
        ('line-9-span-1', 'After', '2actor')]
    assert old.units == tuple(replace(u, order=i) for i, u in enumerate((doc.units[0], *doc.units[3:])))
    assert codec.render(doc, {u.key: u.source for u in doc.units}, NEW) == raw
    edited = codec.render(doc, {'line-1-span-1': 'Witaj', 'caption-1-2': 'Zimowy dzień',
                                'caption-1-3': 'Vào đêm'}, NEW)
    assert edited == _raw(text.replace('Hello', 'Witaj').replace('Winter', 'Zimowy dzień').replace('夜', 'Vào đêm'))
    assert codec.render(codec.parse(edited, NEW), {u.key: u.source for u in doc.units}, NEW) == raw
    with pytest.raises(FormatError):
        codec.render(doc, {}, CFG)
    with pytest.raises(FormatError):
        codec.render(old, {'caption-1-2': 'New'}, NEW)
    with pytest.raises(FormatError):
        codec.render(old, {'caption-1-2': 'New'}, CFG)


@pytest.mark.parametrize('bad', [
    '', ' ', ' text', 'text ', 'x\x00', 'x\n', r'\n', 'x\t', 'x"y', 'x[1]', 'x&v', 'x%y',
    '[emb exp=x]', 'x]', 'x" cond="ok', 'x\u2028', 'x' * 513, '\x60', '\u202e', '@run', '\x24{expr}',
])
def test_control_injection_and_unbounded_values_rejected(bad):
    doc = morgana.parse(_raw('[c text="Test"]A[p][cm]'), NEW)
    with pytest.raises(FormatError):
        morgana.render(doc, {'caption-1-1': bad}, NEW)


def test_never_select_unverified_syntax_or_branch():
    raw = _raw('A[c text="&f.value"][c text="%x"][c text=" "]'
               '[c text="Val" cond="true"][c text="X" style="bold"]'
               '[center_pos text="Width"][C text="Wrong"][c text=Value][p][cm]')
    assert [u.source for u in morgana.parse(raw, NEW).units] == ['A']
    for settings in (dict(NEW, dialect=None), dict(NEW, dialect='other'), dict(NEW, locale='ja'),
                     dict(NEW, variant='kag-text-v1'), dict(NEW, speakers=['x', 'x'])):
        with pytest.raises(FormatError):
            KagScenario().parse(raw, settings)


@pytest.mark.parametrize('title', ['morgana', 'requiem'])
def test_scanner_pins_caption_declaration_and_export(monkeypatch, tmp_path, template, title):
    history = ';closeButtonHint = "Close";\r\n'
    digest = sha256(history.replace('Close', '\0').encode()).hexdigest()
    monkeypatch.setattr(morgana_hint, '_TEMPLATES', frozenset({digest}))
    macro = _raw(_marker() + '\r\n[macro name=c][emb exp=mp.text][endmacro]')
    page = '[2actor]\r\nHello[c text="One"][c text="Two"][p][cm]\r\n'
    base, common, notice = native('base', [('shared.png', PNG)])
    slot, raw, same = native('en', [('scenario/macro.ks', macro),
                                    ('scenario/sample.ks', _raw(page)),
                                    (morgana_hint.PATH, _raw(history)), (morgana_window.PATH, _raw(template)),
                                    ('title.png', PNG)])
    assert notice == same
    base, slot = (replace(s, title=title) for s in (base, slot))
    ui = replace(slot, locale='en-ui', stories=slot.stories + 1)
    window = replace(slot, locale='en-window', stories=slot.stories + 2)
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'SLOTS', (base, slot))
    monkeypatch.setattr(loc, '_MORGANA_UI', (ui,))
    monkeypatch.setattr(loc, '_MORGANA_WINDOW', (window,))
    monkeypatch.setattr(loc, 'VARIANTS', {s.variant: s for s in (base, slot, ui, window)})
    for pins in (kiri_locales._MORGANA_UI, kiri_locales._MORGANA_WINDOW):
        monkeypatch.setitem(pins, title, {s.locale: (s.path, s.digest) for s in (base, slot)})
    (tmp_path / slot.path).write_bytes(raw)
    (tmp_path / base.path).write_bytes(common)
    cfg = {'variant': window.variant}
    source = BytesIO(raw)
    codec = XP3ArchiveCodec()
    index = codec.inspect(source, cfg)
    assert codec.locale_context(source, index, cfg) == CFG
    monkeypatch.setitem(loc._CENTERED_MACROS, (title, window.locale), sha256(macro).hexdigest())
    assert codec.locale_context(source, index, cfg) == NEW
    result = scan(tmp_path, providers, target_locale='pl', source_locale='en')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert (result.lines, result.speaker_lines, result.images) == (11, 1, 2)
    member, = [a for a in index.members if a.name == 'scenario/sample.ks']
    for change in (page.replace('text=', 'name='), page.replace('Two', '&var'), page.replace('One', 'x" cond="1')):
        with pytest.raises(GameAssetError):
            codec.rebuild(source, index, {member.key: BytesIO(_raw(change))}, BytesIO(), cfg)
    out = BytesIO()
    edited = _raw(page.replace('One', 'Pierwszy'))
    codec.rebuild(source, index, {member.key: BytesIO(edited)}, out, cfg)
    fresh = XP3ArchiveCodec()
    reread = fresh.inspect(out, cfg)
    assert fresh.locale_context(out, reread, cfg) == NEW
    buf = BytesIO()
    fresh.read_member(out, reread, member.key, buf, cfg)
    assert buf.getvalue() == edited
    assert (tmp_path / slot.path).read_bytes() == raw
