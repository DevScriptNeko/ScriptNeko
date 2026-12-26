# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic literal prompts and backwards-compatible XP3 language slots."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, morgana, morgana_hint, morgana_window as prompt
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales
from scriptneko.vn_auto.scan import scan, validate_plan
from test_morgana_plain import CFG, _marker, _raw
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import native
from test_vn_auto_xp3_plain import PNG


@pytest.fixture
def template(monkeypatch):
    lines = [''] * 6200
    lines[580] = r'super.onCloseQuery(askYesNo("Quit?\n\nUnsaved data."));'
    lines[1700] = 'var prompt = "Hidden";'
    lines[2191] = 'function saveBookMarkWithAsk(num, autoon, autostr)'
    lines[2203] = 'prompt = "Replace “" + title[num] + "” in slot ";'
    lines[2205] = 'prompt += autostr;'
    lines[2206] = 'var result = askYesNo(prompt, "Hidden");'
    lines[2229] = 'function loadBookMarkWithAsk(num, autoon, autostr)'
    lines[2240] = 'var prompt = "Overwritten ";'
    lines[2242] = 'prompt = "Load 「" + title[num] + "」?";'
    lines[2243] = '// prompt = "Hidden";'
    lines[2425] = 'var result = askYesNo("Menu?");'
    lines[6091] = 'result = kag.saveBookMarkWithAsk(num,true,"Auto "+autonum);'
    lines[6123] = 'result = kag.loadBookMarkWithAsk(num,true,"Hidden "+autonum);'
    body = '\r\n'.join(lines)
    masked = body
    for word in ('Quit?', 'Unsaved data.', 'Replace', 'in slot', 'Load', 'Menu?', 'Auto'):
        masked = masked.replace(word, '\0')
    monkeypatch.setattr(prompt, '_TEMPLATES', frozenset({sha256(masked.encode()).hexdigest()}))
    return body


def test_prompt_only_and_inverse(template):
    payload = _raw(template)
    assert morgana.candidate(prompt.PATH, payload)
    doc = morgana.parse(payload, CFG)
    assert [u.source for u in doc.units] == ['Quit?', 'Unsaved data.', 'Replace', 'in slot', 'Load', 'Menu?', 'Auto']
    assert all(not u.speaker for u in doc.units)
    assert morgana.render(doc, {}, CFG) == payload
    values = {u.key: f'Próba 端 {u.order}' for u in doc.units}
    rendered = morgana.render(doc, values, CFG)
    expected = template
    for unit in doc.units:
        expected = expected.replace(unit.source, values[unit.key])
    assert rendered == _raw(expected)
    reread = morgana.parse(rendered, CFG)
    assert [u.source for u in reread.units] == list(values.values())
    assert morgana.render(reread, {u.key: u.source for u in doc.units}, CFG) == payload


@pytest.mark.parametrize('bad', [
    '', ' ', ' x', 'x ', 'x\x00', 'x\n', r'\n', 'x\t', 'x"y', 'x[1]', 'x&v', 'x\x24{a}', 'x\u202e', 'x' * 161,
])
def test_untrusted_replacements(template, bad):
    doc = morgana.parse(_raw(template), CFG)
    with pytest.raises(FormatError):
        morgana.render(doc, {doc.units[0].key: bad}, CFG)
    assert not morgana.candidate(prompt.PATH, _raw(template.replace('Quit?', bad)))


def test_wrong_skeleton_or_location(template):
    assert not morgana.candidate(prompt.PATH.lower(), _raw(template))
    assert not morgana.candidate(prompt.PATH, template.encode())
    for name in ('Hidden', 'title[num]', 'Overwritten', 'autonum', r'\n\n', '”', '」', 'askYesNo', '\r\n'):
        assert not morgana.candidate(prompt.PATH, _raw(template.replace(name, 'Different', 1)))


def test_stock_and_old_slots():
    assert len(loc._MORGANA_WINDOW) == 13
    for newer in loc._MORGANA_WINDOW:
        original, = [s for s in loc.SLOTS if s.title == newer.title and s.path == newer.path]
        history, = [s for s in loc._MORGANA_UI if s.title == newer.title and s.path == newer.path]
        assert newer.stories == history.stories + 1 == original.stories + 2
        for slot in (original, history, newer):
            assert loc.VARIANTS[slot.variant] == slot
            assert loc.projected(prompt.PATH, slot) == (slot == newer)
            assert loc.projected(morgana_hint.PATH, slot) == (slot != original)
            assert not loc.projected(prompt.PATH.lower(), slot)


@pytest.mark.parametrize('title', ['morgana', 'requiem'])
def test_window_in_mixed_project(monkeypatch, tmp_path, template, title):
    history = ';closeButtonHint = "Close";\r\n'
    digest = sha256(history.replace('Close', '\0').encode()).hexdigest()
    monkeypatch.setattr(morgana_hint, '_TEMPLATES', frozenset({digest}))
    base, common, notice = native('base', [('shared.png', PNG)])
    slot, raw, same = native('en', [('scenario/macro.ks', _raw(_marker())),
                                    ('scenario/sample.ks', _raw('[2actor]\r\nHello[p][cm]\r\n')),
                                    (morgana_hint.PATH, _raw(history)), (prompt.PATH, _raw(template)),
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
    result = scan(tmp_path, providers, target_locale='pl', source_locale='en')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert (result.lines, result.speaker_lines, result.images) == (9, 1, 2)
    assert result.profile.source_locales == ('en',)
    sources = result.profile.sources
    story, = [s for s in sources if s.name == 'data_en.xp3']
    assert story.archive.config['variant'] == window.variant
    assert {r.pattern for r in story.rules if r.pattern.endswith('.tjs')} == {morgana_hint.PATH, prompt.PATH}
    for path in (prompt.PATH, morgana_hint.PATH):
        unsafe = replace(story, rules=tuple(r for r in story.rules if r.pattern != path))
        with pytest.raises(GameAssetError):
            kiri_locales.localized_language(tuple(unsafe if s == story else s for s in sources))
    assert (tmp_path / slot.path).read_bytes() == raw
