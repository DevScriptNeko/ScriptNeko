# SPDX-License-Identifier: GPL-3.0-only
"""Explicit display-label and short-effect routes. Synthetic KAG only."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import chrono_nameplates as names
from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface
from plugins.vn_kirikiri.chrono_conditional_speakers import ChronoInterfaceRoles
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kiri_locales, kirikiri

FG = '@fg layer="1" storage="scene" time="1000"'
SE = '@se storage="B(10).wav"'
SHAKE = '@quake time="300" vmax="50" hmax="50"'


def _bytes(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


def _captions(monkeypatch):
    lines = ['; unchanged\r\n'] * 80
    for (row, key), letter in zip(names._ROWS, 'ABCDEFGH', strict=True):
        lines[row - 1:row + 2] = [f'[macro name={key}]\r\n', f'[npc * id="Person {letter}"]\r\n', '[endmacro]\r\n']
    text = ''.join(lines)
    masked = text
    for letter in 'ABCDEFGH':
        masked = masked.replace('Person ' + letter, '\0')
    monkeypatch.setattr(names, '_LAYOUT', sha256(masked.encode()).hexdigest())
    raw = _bytes(text)
    monkeypatch.setattr(stock, '_NAME_SHA', sha256(raw).hexdigest())
    assert stock.binding('chrono', 'Data.xp3', stock.CHRONO_NAMES, raw) is None
    assert not kirikiri.binding('Data.xp3', stock.CHRONO_NAMES, raw + b'X', frozenset(), stock='chrono')
    assert not kirikiri.binding('Data.xp3', stock.CHRONO_NAMES, raw, frozenset(), stock='chrono-zh')
    selected = kirikiri.binding('Data.xp3', stock.CHRONO_NAMES, raw, frozenset(), stock='chrono')
    assert selected.codec_id == ChronoInterface.format_id
    return raw, selected.config


def test_caption_literals_only(monkeypatch):
    raw, config = _captions(monkeypatch)
    c = ChronoInterface()
    original = c.parse(raw, config)
    assert c.render(original, {}, config) == raw
    assert [u.key for u in original.units] == ['ui-npc-' + name for _, name in names._ROWS]
    assert all(not u.speaker for u in original.units)
    edits = {'ui-npc-ibuki': 'Işık Öztürk', 'ui-npc-sakura': 'Łucja'}
    after = c.render(original, edits, config)
    fresh = ChronoInterface().parse(after, config)
    assert [u.source for u in fresh.units] == [edits.get(u.key, u.source) for u in original.units]
    assert c.render(fresh, {u.key: u.source for u in original.units}, config) == raw
    for changed in (raw[2:], raw.replace(b'u\x00n\x00c\x00', b'x\x00x\x00x\x00'), raw[:-2],
                    raw.replace('name=ibuki'.encode('utf-16-le'), 'name=sakura'.encode('utf-16-le'))):
        with pytest.raises(FormatError):
            c.parse(changed, config)
    with pytest.raises(FormatError):
        c.render(original, {'ui-npc-other': 'Test'}, config)


@pytest.mark.parametrize('bad', [
    '', ' ', 'a' * 65, 'Foo "hi"', 'A]B', 'A[', 'A\nB', '@eval', 'x&name', 'a%b', 'a$' + '{b}',
    'A\\B', 'a\tb', 'X\0Y', ' A', 'A  B', '主角', 'female STUDENT', 'Person B', 'PERSON B', 'A\u2028B',
])
def test_caption_guardrails(monkeypatch, bad):
    raw, config = _captions(monkeypatch)
    c = ChronoInterface()
    with pytest.raises(FormatError):
        c.render(c.parse(raw, config), {'ui-npc-ibuki': bad}, config)


@pytest.mark.parametrize('route', [[FG, FG], [FG, SE], [SE], [SHAKE], [FG, SHAKE]])
@pytest.mark.parametrize('actor', ['ibuki', '？'])
def test_exact_visual_effect_chains_keep_the_actor_and_old_projects(route, actor):
    config = stock.chrono_display('scenario/③.ks').config
    old = dict(config, mode='script')
    raw = _bytes('\r\n'.join(['@' + actor, *route, 'Ready.[r]Yes.']) + '\r\n')
    codec = ChronoInterfaceRoles()
    before = codec.parse(raw, old)
    assert before.units and all(not u.speaker for u in before.units)
    assert codec.render(before, {}, old) == raw
    doc = codec.parse(raw, config)
    assert doc.units and all(u.speaker == actor for u in doc.units)
    assert codec.render(doc, {}, config) == raw
    out = codec.render(doc, {doc.units[0].key: 'Gdzie?'}, config)
    new = ChronoInterfaceRoles().parse(out, config)
    assert new.units[0].source == 'Gdzie?' and all(u.speaker == actor for u in new.units)
    assert codec.render(new, {doc.units[0].key: doc.units[0].source}, config) == raw


@pytest.mark.parametrize('route', [
    [FG, FG, FG], [SE, FG], [FG, ''], [FG, '; break'], [FG, '@action'], [FG, '@se storage="&expr"'],
    [FG, '@se storage="B(10).wav" jump="target"'], [FG, SHAKE + ' cond="&true"'],
    [FG, '@fg time="1001" storage="board"'], [FG, '@fg storage="one" storage="two"'],
    ['@if exp="x"', SE], ['@dia', SHAKE], ['@eval exp="x"', FG],
])
def test_effect_boundaries_do_not_carry_a_speaker(route):
    raw = _bytes('\n'.join(['@ibuki', *route, 'Hello.']) + '\n')
    doc = ChronoInterfaceRoles().parse(raw, stock.chrono_display('scenario/1-1.ks').config)
    assert doc.units and all(not u.speaker for u in doc.units)


def test_restored_display_rules_are_scoped_to_native_en_members():
    rules = []
    for path in sorted(stock.CHRONO_NEW):
        binding = stock.chrono_display(path)
        rules.append(GameAssetRule(path, binding.kind, CodecRef(binding.codec_id, '1.0.0', binding.config)))
    source = GameSource('Data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), tuple(rules), stock._CHRONO['Data.xp3'][2])
    ids = {rule.codec.codec_id for rule in rules}
    assert kiri_locales.stock_language([source], ids) == 'en'
    for broken in (rules[1:], rules[:-1], [replace(rules[0], pattern='*.ks'), *rules[1:]],
                   [replace(rules[0], codec=rules[-1].codec), *rules[1:]]):
        with pytest.raises(GameAssetError, match='caption'):
            kiri_locales.stock_language([replace(source, rules=tuple(broken))], ids)
    with pytest.raises(FormatError):
        ChronoInterface().validate_config(stock.chrono_display('scenario/⑧.ks').config)
    with pytest.raises(FormatError):
        ChronoInterfaceRoles().validate_config(stock.chrono_display(stock.CHRONO_NAMES).config)
