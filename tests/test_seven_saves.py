# SPDX-License-Identifier: GPL-3.0-only
"""Standalone fixtures for Seven Days save-slot and tooltip projections."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import seven_days_saves as saves, seven_days_ui_literals as ui
from plugins.vn_kirikiri.scenario import KagScenario
from plugins.vn_kirikiri.seven_days_config_ui import ROWS
from plugins.vn_kirikiri.seven_days_dynamic_config_ui import AUDIO_ROWS, DIALOG_ROWS
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource, profile_from_dict, profile_to_dict
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kirikiri, scan


def _cfg(dialect):
    return {'variant': ui.VARIANT, 'dialect': dialect}


def _sample(monkeypatch, dialect):
    lines = ['; spacer\r\n'] * 596
    if dialect.endswith('bookmark'):
        for row in range(257, 384, 2):
            origin = saves._DUPLICATES.get(row, row)
            lines[row - 2] = f'  case "Original {origin}":\r\n'
            lines[row - 1] = f'      return "Caption {origin}";\r\n'
        lines[511] = 'page = "slot-a" + "Quick" + "slot-b" + "Auto";\r\n'
        lines[512] = 'x = "slot-c" + "Page ";\r\n'
        lines[516] = 'page = "slot-a" + "Slot A" + "slot-b" + "Slot B";\r\n'
        lines[517] = 'x = "slot-c" + "Number";\r\n'
    else:
        for index, _, _ in ui._SLOTS['ja-config']:
            suffix = ' [name]' if index in ui._NAMED else ''
            lines[index-1] = f'"jp" => "Item {index}{suffix}",\r\n'
        lines[425] = 'testTextStrJp = "Line@Break";\r\n'
        for index, (key, controls) in ROWS.items():
            suffix = ''.join(controls)
            lines[index-1] = f'"{key}" => "Field{suffix} Here",\r\n'
        lines[424] = 'testTextStrEng = "Line@Break";\r\n'
        for index, key in AUDIO_ROWS.items():
            lines[index-1] = f'"{key}" => "Volume",\r\n'
        for index, key in DIALOG_ROWS.items():
            lines[index-1] = f'["{key}", "Dialog"],\r\n'
        for i, key in zip((553, 563, 565, 567, 569, 571),
                          ('back', 'savepage', 'loaddata', 'savedata', 'comment', 'edit'), strict=True):
            for offset, tag in enumerate(('Jp', 'Eng')):
                name = ' [name]' if key != 'back' else ''
                lines[i - 1 + offset] = f'"{key}{tag}" => "Tooltip {i}{name}",\r\n'
        lines[592] = 'saveComment = false;\r\n'
        lines[593] = 'saveEdit = false;\r\n'
    slots = saves._slots(lines, dialect)
    monkeypatch.setitem(saves._SHAPES, dialect, saves._masked(lines, slots))
    return ui.encoding(lines)


@pytest.mark.parametrize('dialect', sorted(saves.DIALECTS))
def test_retains_stable_keys_controls_and_untouched_lines(monkeypatch, dialect):
    raw = _sample(monkeypatch, dialect)
    cfg = _cfg(dialect)
    codec = KagScenario()
    d = codec.parse(raw, cfg)
    assert not any(u.speaker for u in d.units)
    original = {u.key: u.source for u in d.units}
    assert codec.render(d, original, cfg) == raw
    edits = {k: 'Próba ğ ' + v for k, v in original.items()}
    revised = codec.render(d, edits, cfg)
    before, after = [item.decode('utf-16').splitlines() for item in (raw, revised)]
    changed = {i for i, (a, b) in enumerate(zip(before, after, strict=True), 1) if a != b}
    if dialect.endswith('bookmark'):
        assert len(d.units) == 64
        assert changed == set(range(257, 384, 2)) | ({512, 513} if dialect.startswith('en') else {517, 518})
        assert all(after[a-1] == after[b-1] for a, b in saves._DUPLICATES.items())
        assert sum(k.startswith('shared-save-caption-') for k in original) == 61
        with pytest.raises(FormatError):
            codec.render(d, {'shared-save-caption-369': 'Wrong alias'}, cfg)
    else:
        assert len(d.units) == len(changed) == 55
        assert changed & set(range(550, 595)) == (
            {554, 564, 566, 568} if dialect.startswith('en') else {553, 563, 565, 567})
        assert {k for k in original if k.startswith('save-tip-')} == {
            'save-tip-' + name for name in ('back', 'loaddata', 'savedata', 'savepage')}
        with pytest.raises(FormatError):
            codec.render(d, {'save-tip-savepage': 'Missing marker'}, cfg)
    fresh = codec.parse(revised, cfg)
    assert {u.key: u.source for u in fresh.units} == edits
    assert codec.render(fresh, original, cfg) == raw
    with pytest.raises(FormatError):
        codec.render(replace(d, state=None), edits, cfg)
    with pytest.raises(FormatError):
        codec.parse(raw.replace('spacer'.encode('utf-16-le'), 'other'.encode('utf-16-le'), 1), cfg)


@pytest.mark.parametrize('bad', ['', '%s', 'X\\', 'x"', '&a', '[r]', 'x@', '$a', '{x}', 'a;\n', 'x' * 129])
def test_shared_fields_do_not_admit_markup(monkeypatch, bad):
    cfg = _cfg('en-bookmark')
    d = ui.parse(_sample(monkeypatch, 'en-bookmark'), cfg)
    with pytest.raises(FormatError):
        ui.render(d, {'shared-save-caption-301': bad}, cfg)


@pytest.mark.parametrize('field', ['Caption 301', 'Original 301', 'slot-a'])
def test_tampering_with_one_repetition_or_a_control_fails(monkeypatch, field):
    raw = _sample(monkeypatch, 'ja-bookmark')
    with pytest.raises(FormatError):
        ui.parse(raw.replace(field.encode('utf-16-le'), 'Other'.encode('utf-16-le'), 1), _cfg('ja-bookmark'))


@pytest.mark.parametrize('dialect', sorted(saves.DIALECTS))
def test_scanner_selects_only_matching_language_and_preserves_old_plans(monkeypatch, dialect):
    which = 'seven-' + dialect[:2]
    member = 'gsys/scn/bookmark.ks' if dialect.endswith('bookmark') else 'gsys/SystemConfig.tjs'
    raw = _sample(monkeypatch, dialect)
    assert not kirikiri.binding('data.xp3', member, raw, frozenset(), stock=which)
    monkeypatch.setitem(stock._SEVEN_FIELDS, member, (sha256(raw).hexdigest(), stock._SEVEN_FIELDS[member][1]))
    current = kirikiri.binding('data.xp3', member, raw, frozenset(), stock=which)
    assert current.config == _cfg(dialect)
    old = stock.binding(which, 'data.xp3', member, raw)
    assert old != current
    story = stock.binding(which, 'data.xp3', next(iter(stock._CONTEXT)), b'')
    game = GameAssetRule('scenario/*.ks', 'dialogue', CodecRef(story.codec_id, '1.0.0', story.config))
    for b in (old, current):
        label = GameAssetRule(member, 'dialogue', CodecRef(b.codec_id, '1.0.0', b.config))
        src = GameSource('data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), (game, label),
                         stock._SEVEN['data.xp3'][2])
        plan = scan._plan(kirikiri, [src], 'Reviewed')
        assert plan.source_locales == (dialect[:2],)
        assert ('shared' in plan.description) == (b == current and dialect.endswith('bookmark'))
        assert scan.validate_plan(profile_from_dict(profile_to_dict(plan))) == ('vn_kirikiri',)
    for wrong in saves.DIALECTS - {dialect}:
        invalid = replace(label, codec=replace(label.codec, config=_cfg(wrong)))
        with pytest.raises(GameAssetError):
            scan._plan(kirikiri, [replace(src, rules=(game, invalid))], 'Reviewed')
