# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import seven_days_ui_literals as ui
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kirikiri, scan


def _cfg(which):
    return {'variant': ui.VARIANT, 'dialect': which}


def _sample(monkeypatch, which):
    lines = ['; filler\r\n'] * 2820
    slots = ui._SLOTS[which]
    for index, (row, _, _) in enumerate(slots):
        lines[row - 1] = 'menu = "X", "Y", "Z", "Q";\r\n'
    masked = lines.copy()
    for row, index, tail in reversed(slots):
        start, end = list(ui._QUOTED.finditer(lines[row - 1]))[index].span(1)
        name = ' [name]' if row in ui._NAMED else '@line' if row == 426 else ''
        for target, label in ((lines, f'Visible {row}{name}'), (masked, '\0')):
            line = target[row - 1]
            target[row - 1] = line[:start] + label + ' ' * tail + line[end:]
    monkeypatch.setitem(ui._SHAPE, which, sha256(ui.encoding(masked)).hexdigest())
    return ui.encoding(lines)


@pytest.mark.parametrize(('dialect', 'count'), [
    ('ja-config', 51), ('ja-history', 1), ('ja-page', 3), ('en-page', 3),
])
def test_seven_ui_retains_unselected_fields_and_reverses_all_edits(monkeypatch, dialect, count):
    raw = _sample(monkeypatch, dialect)
    cfg = _cfg(dialect)
    scanner = KagScenario()
    scanner.validate_config(cfg)
    d = scanner.parse(raw, cfg)
    assert len(d.units) == count
    original = {u.key: u.source for u in d.units}
    assert scanner.render(d, original, cfg) == raw
    changes = {u.key: f'Żółw {i} ' + u.source for i, u in enumerate(d.units)}
    changed = scanner.render(d, changes, cfg)
    fresh = KagScenario().parse(changed, cfg)
    assert [(u.key, u.source) for u in fresh.units] == list(changes.items())
    assert scanner.render(fresh, original, cfg) == raw
    with pytest.raises(FormatError):
        scanner.parse(raw.replace('filler'.encode('utf-16-le'), 'broken'.encode('utf-16-le'), 1), cfg)
    with pytest.raises(FormatError):
        scanner.render(replace(d, state=None), changes, cfg)


@pytest.mark.parametrize('bad', [
    'a\nb', 'X\\', 'x" + f()', "'", '%x', '&x', '[call]', '{x}', 'a@b', '$', chr(96),
])
def test_seven_ui_rejects_tjs_and_markup(monkeypatch, bad):
    cfg = _cfg('en-page')
    d = ui.parse(_sample(monkeypatch, 'en-page'), cfg)
    with pytest.raises(FormatError):
        ui.render(d, {d.units[0].key: bad}, cfg)


@pytest.mark.parametrize('row', [135, 140, 193, 234, 242, 246, 250, 426])
def test_seven_ui_preserves_required_placeholders(monkeypatch, row):
    cfg = _cfg('ja-config')
    d = ui.parse(_sample(monkeypatch, 'ja-config'), cfg)
    u = next(unit for unit in d.units if f'-{row}-' in unit.key)
    with pytest.raises(FormatError):
        ui.render(d, {u.key: 'Missing marker'}, cfg)


@pytest.mark.parametrize('lang', ['ja', 'en'])
def test_seven_ui_requires_verified_bytes_and_matching_language(monkeypatch, lang):
    path = 'gsys/scn/bookmark.ks'
    name = 'seven-' + lang
    raw = _sample(monkeypatch, lang + '-page')
    assert stock.binding(name, 'data.xp3', path, raw) is None
    monkeypatch.setitem(stock._SEVEN_FIELDS, path, (sha256(raw).hexdigest(), stock._SEVEN_FIELDS[path][1]))
    binding = stock.binding(name, 'data.xp3', path, raw)
    assert binding.config == _cfg(lang + '-page')
    assert binding.codec_id in stock.DIALOGUE_IDS
    label = GameAssetRule(path, 'dialogue', CodecRef(binding.codec_id, '1.0.0', binding.config))
    story = stock.binding(name, 'data.xp3', next(iter(stock._CONTEXT)), b'')
    game = GameAssetRule('scenario/*.ks', 'dialogue', CodecRef(story.codec_id, '1.0.0', story.config))
    src = GameSource('data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), (game, label),
                     stock._SEVEN['data.xp3'][2])
    plan = scan._plan(kirikiri, [src], 'Reviewed')
    assert plan.source_locales == (lang,) and scan.validate_plan(plan) == ('vn_kirikiri',)
    wrong = 'ja' if lang == 'en' else 'en'
    wrong_label = replace(label, codec=replace(label.codec, config=_cfg(wrong + '-page')))
    for rules in ((label,), (game, wrong_label), (game, replace(label, pattern='other.ks'))):
        with pytest.raises(GameAssetError):
            scan._plan(kirikiri, [replace(src, rules=rules)], 'Reviewed')
