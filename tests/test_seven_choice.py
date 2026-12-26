# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import seven_days_ui_literals as ui
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_stock


def _example(monkeypatch, locale):
    row = 169 if locale == 'en' else 174
    dialect = locale + '-choice'
    lines = ['; spacer\r\n'] * 174
    lines[168] = 'var histText = "(Choice:　%s)".sprintf(text);\r\n'
    lines[173] = 'var histText = "《選択　◆　%s》".sprintf(text);\r\n'
    raw = ui.encoding(lines)
    old = 'Choice' if locale == 'en' else '選択'
    lines[row - 1] = lines[row - 1].replace(old, '\0')
    monkeypatch.setitem(ui._SHAPE, dialect, sha256(ui.encoding(lines)).hexdigest())
    return {'variant': ui.VARIANT, 'dialect': dialect}, raw, old


@pytest.mark.parametrize('locale', ('ja', 'en'))
def test_choice_history_never_replaces_prompt_or_other_language(monkeypatch, locale):
    cfg, raw, old = _example(monkeypatch, locale)
    doc = KagScenario().parse(raw, cfg)
    assert len(doc.units) == 1
    field, = doc.units
    assert field.source == old and field.speaker is None
    assert KagScenario().render(doc, {field.key: old}, cfg) == raw
    new = KagScenario().render(doc, {field.key: 'Wybór'}, cfg)
    assert new == raw.replace(old.encode('utf-16-le'), 'Wybór'.encode('utf-16-le'))
    edited = KagScenario().parse(new, cfg)
    assert KagScenario().render(edited, {field.key: old}, cfg) == raw
    with pytest.raises(FormatError):
        KagScenario().parse(raw.replace(b'%\0s\0', b'%\0d\0'), cfg)
    with pytest.raises(FormatError):
        KagScenario().parse(raw.replace(b'(\0', b'+\0'), cfg)


@pytest.mark.parametrize('bad', ('', '%s', 'X\\', 'x"', "'", '&a', '[r]', 'x@', '$a', '{x}', 'a;\n'))
def test_choice_history_keeps_format_immutable(monkeypatch, bad):
    cfg, raw, _ = _example(monkeypatch, 'en')
    doc = ui.parse(raw, cfg)
    with pytest.raises(FormatError):
        ui.render(doc, {doc.units[0].key: bad}, cfg)


@pytest.mark.parametrize('locale', ('ja', 'en'))
def test_no_unreviewed_custom_ks(locale):
    assert not kiri_stock.binding('seven-' + locale, 'data.xp3', 'gsys/custom.ks', b'other')
