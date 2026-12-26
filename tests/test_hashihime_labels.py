# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic data. Existing Hashihime plans must preserve their old behavior."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import hashihime as h, hashihime_labels as lab, hashihime_ui, locale_xp3 as loc
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales, kirikiri
from test_hashihime_plain import CFG, PAGE, story


LABELS = dict(CFG, dialect=h.LABELS)


def _template(monkeypatch, kind):
    if kind == 'close':
        lines = [''] * 127
        lines[91] = ';closeButtonHint = "Close";'
        name = lab.HISTORY
    else:
        lines = [''] * 213
        labels = ('&System', 'E&xit') if kind == 'inline' else ('設定(&S)', '結束(&X)')
        lines[8] = f'menu("{labels[0]}");'
        lines[57] = f'exit("{labels[1]}");'
        name = lab.MENUS
    text = '\r\n'.join(lines) + '\r\n'
    shape = lab.shape(text)
    assert shape[0] == name
    monkeypatch.setattr(lab, '_TEMPLATES', {shape[2]: name})
    return name, text


def _case(monkeypatch, speaker='Sample Name'):
    control = f'[名前 n = "{speaker}"]\r\n[ボイス fn="different_name_1"]\r\n\r\n'
    suffix = '[endhact][mt]' + PAGE + '\r\n'
    digest = sha256(('4\0' + control + '\0' + suffix).encode()).hexdigest()
    monkeypatch.setattr(lab, '_BRIDGES', frozenset([digest]))
    monkeypatch.setattr(lab, '_DISTANCE', {4: 3})
    return control, suffix


def test_explicit_anchor_and_unchanged_legacy_plan(monkeypatch):
    header, suffix = _case(monkeypatch)
    raw = story(header + 'Text' + suffix + 'Narration' + PAGE)
    old = h.parse(raw, CFG)
    assert [u.speaker for u in old.units] == [None, None]
    doc = h.parse(raw, LABELS)
    assert [u.speaker for u in doc.units] == ['Sample Name', None]
    assert h.render(doc, {}, LABELS) == raw
    changed = h.render(doc, {doc.units[0].key: 'Nowa kwestia'}, LABELS)
    assert changed == story(header + 'Nowa kwestia' + suffix + 'Narration' + PAGE)
    assert h.parse(changed, LABELS).units[0].speaker == 'Sample Name'
    with pytest.raises(FormatError):
        h.render(doc, {}, CFG)


@pytest.mark.parametrize('bad', ['?', '？', '', 'art_1', '%current', '&x', '"Me"'])
def test_untrusted_anchor_label_is_not_a_name(monkeypatch, bad):
    header, suffix = _case(monkeypatch, bad)
    assert h.parse(story(header + 'Line' + suffix), LABELS).units[0].speaker is None


@pytest.mark.parametrize('changed', ['[名前なし]', '[stopse]', '*label', ';skip', '[jump target="*exit"]'])
def test_no_crossing_an_unknown_gap(monkeypatch, changed):
    header, suffix = _case(monkeypatch)
    header = header.replace('\r\n\r\n', '\r\n' + changed + '\r\n')
    assert h.parse(story(header + 'Line' + suffix), LABELS).units[0].speaker is None


@pytest.mark.parametrize('kind', ['close', 'inline', 'suffix'])
def test_fixed_ui_templates(monkeypatch, kind):
    name, body = _template(monkeypatch, kind)
    raw = story(body)
    assert h.candidate(name, raw)
    assert not h.candidate(name.lower(), raw)
    assert not h.candidate(name, story(body + 'extra'))
    with pytest.raises(FormatError):
        h.parse(raw, CFG)
    doc = h.parse(raw, LABELS)
    assert len(doc.units) == (1 if kind == 'close' else 2)
    assert not any(u.speaker for u in doc.units)
    assert h.render(doc, {}, LABELS) == raw
    targets = {u.key: 'Wyj&ście' if u.key == 'ui-label-exit-inline' else 'Nowa etykieta' for u in doc.units}
    changed = h.render(doc, targets, LABELS)
    if kind == 'inline':
        assert '"&Nowa etykieta"' in changed[2:].decode('utf-16-le')
    if kind == 'suffix':
        assert '"Nowa etykieta(&X)"' in changed[2:].decode('utf-16-le')
    new = h.parse(changed, LABELS)
    assert h.render(new, {u.key: u.source for u in doc.units}, LABELS) == raw


@pytest.mark.parametrize('value', ['Exit', 'E&', 'E& xit', 'E&x&it', '\n&Quit', 'x&x"', 'x&x[cmd]', 'x&x\x00'])
def test_exit_must_keep_one_inline_shortcut(monkeypatch, value):
    _, body = _template(monkeypatch, 'inline')
    doc = h.parse(story(body), LABELS)
    with pytest.raises(FormatError):
        h.render(doc, {'ui-label-exit-inline': value}, LABELS)


@pytest.mark.parametrize('language', ['en', 'zh-CN', 'zh-TW'])
def test_expanded_plan_preserves_stock_variants(language):
    slot, = [s for s in loc._HASHIHIME_LABELS if s.locale == language + '-labels']
    original, = [s for s in loc.SLOTS if s.title == slot.title and s.path == slot.path]
    history, = [s for s in loc._HASHIHIME_UI if s.path == slot.path]
    assert (original.stories, history.stories, slot.stories) == (36, 41, 43)
    for branch in (slot, original, history):
        assert loc.VARIANTS[branch.variant] == branch
        for path in lab.TJS:
            assert loc.projected(path, branch) == (branch == slot)
            assert kirikiri.member_candidate(branch.path, path, slot=branch) == (branch == slot)
    ref = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': slot.variant})
    story_ref = CodecRef('vn_kirikiri:kag', '1.0.0', LABELS)
    rules = tuple(GameAssetRule(name, 'dialogue', story_ref)
                  for name in ('*.ks', *sorted(hashihime_ui.TJS | lab.TJS)))
    source = GameSource(slot.path, ref, rules, slot.digest)
    assert kiri_locales.localized_language([source]) == language
    for invalid in (replace(source, rules=rules[:-1]), replace(source, sha256='0' * 64),
                    replace(source, rules=(replace(rules[0], codec=replace(story_ref, config=CFG)), *rules[1:]))):
        with pytest.raises(GameAssetError):
            kiri_locales.localized_language([invalid])
