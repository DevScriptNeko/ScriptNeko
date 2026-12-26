# SPDX-License-Identifier: GPL-3.0-only
"""Standalone XP3 additions. Synthetic data only."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface, SYSTEM_KEYS
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kiri_locales
from tools import xp3_marco_pair as pair, xp3_wee_ui as wee


def _chrono_path(path, payload, monkeypatch):
    assert not stock.binding('chrono-zh', 'Data.xp3', path, payload)
    monkeypatch.setitem(stock.CHRONO_ZH, path, sha256(payload).hexdigest())
    binding = stock.binding('chrono-zh', 'Data.xp3', path, payload)
    assert binding
    assert not stock.binding('chrono-zh', 'face.xp3', path, payload)
    assert not stock.binding('chrono-zh', 'Data.xp3', path, payload + b'!')
    assert not stock.binding('chrono', 'Data.xp3', path, payload)
    return binding.config


def _utf16(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


def test_chrono_chinese_slots_do_not_include_other_languages(monkeypatch):
    rows = [f'"{key}" => %[ english: "Keep", schinese: "Original @1", japanese: "Keep", tchinese: "Keep" ],'
            for key in sorted(SYSTEM_KEYS)]
    raw = _utf16('\r\n'.join(rows))
    cfg = _chrono_path('macro/systemstring.tjs', raw, monkeypatch)
    c = ChronoInterface()
    d = c.parse(raw, cfg)
    assert [u.source for u in d.units] == ['Original @1'] * 4
    edits = {u.key: 'Zapis @1' for u in d.units}
    assert c.render(d, edits, cfg) == _utf16('\r\n'.join(rows).replace('Original', 'Zapis'))
    with pytest.raises(FormatError):
        c.render(d, {d.units[0].key: 'No slot'}, cfg)
    with pytest.raises(FormatError):
        c.parse(_utf16('\n'.join(rows).replace('english:', 'schinese:')), cfg)


@pytest.mark.parametrize('bad', ['Label(&S)\tCtrl+F1', 'Label\tShift+F1', 'Label(&A)\tShift+F1', 'Label(&S)'])
def test_menu_requires_original_keyboard_controls(monkeypatch, bad):
    raw = _utf16('new KAGMenuItem(this, "Open(&S)\\tShift+F1", 0);')
    cfg = _chrono_path('system/Menus.tjs', raw, monkeypatch)
    c = ChronoInterface()
    d = c.parse(raw, cfg)
    assert c.render(d, {}, cfg) == raw
    updated = c.render(d, {d.units[0].key: 'Otwórz(&S)\tShift+F1'}, cfg)
    assert c.parse(updated, cfg).units[0].source == 'Otwórz(&S)\tShift+F1'
    with pytest.raises(FormatError):
        c.render(d, {d.units[0].key: bad}, cfg)


def test_restored_chrono_extras_are_exact_and_cannot_mix():
    rules = []
    for path in stock.CHRONO_ZH:
        b = stock.chrono_zh_binding(path)
        rules.append(GameAssetRule(path, b.kind, CodecRef(b.codec_id, '1.0.0', b.config)))
    source = GameSource('Data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), tuple(rules),
                        stock._CHRONO['Data.xp3'][2])
    ids = {r.codec.codec_id for r in rules}
    assert kiri_locales.stock_language([source], ids) == 'zh-CN'
    with pytest.raises(GameAssetError, match='Duplicate native container rule'):
        replace(source, rules=tuple([*rules, rules[0]]))
    for broken in (rules[1:], rules[:-1], [*rules, replace(rules[0], pattern='scenario/1-1.ks')],
                   [replace(rules[0], pattern='*.tjs'), *rules[1:]],
                   [replace(rules[0], codec=rules[1].codec), *rules[1:]]):
        with pytest.raises(GameAssetError, match='Chinese'):
            kiri_locales.stock_language([replace(source, rules=tuple(broken))], ids)


def test_marco_pair_preserves_distinct_pixels_and_changes_only_shared_pixels():
    def two(x, y):
        return {'evimage': x, 'patch': y}
    original = two(b'AAAABBBB', b'AAAACCCC')
    assert pair._pair(original, original) == 1
    assert pair._pair(original, two(b'XXXXBBBB', b'XXXXCCCC')) == 1
    for bad in [two(b'AAAACCCC', b'AAAABBBB'), two(b'XXXXBBBB', b'AAAACCCC'),
                two(b'AAAABBBB', b'AAAABBBB'), two(b'AAAA', b'AAAACCCC')]:
        with pytest.raises(ValueError):
            pair._pair(original, bad)


@pytest.mark.parametrize('lang', ['en', 'zh-CN', 'zh-TW'])
def test_hashihime_expanded_slot_has_exact_provenance(lang):
    from plugins.vn_kirikiri import locale_xp3

    slot = next(s for s in locale_xp3._HASHIHIME_UI if s.locale == lang + '-ui')
    ref = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': slot.variant})
    rule = GameAssetRule('*.ks', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0'))
    source = GameSource(slot.path, ref, (rule,), slot.digest)
    assert kiri_locales.localized_language([source]) == lang
    for bad in (replace(source, sha256='1' * 64), replace(source, name='data.xp3')):
        with pytest.raises(GameAssetError, match='Hashihime'):
            kiri_locales.localized_language([bad])


def test_wee3_titles_never_change_audio_column(monkeypatch):
    raw = ('# File,Title\r\n' + ''.join(f'file{i},Track{i}\r\n' for i in range(35))).encode()
    mask = ('# File,Title\r\n' + ''.join(f'file{i},\0\r\n' for i in range(35))).encode()
    monkeypatch.setitem(wee.FILES, wee.MUSIC, (sha256(raw).hexdigest(), sha256(mask).hexdigest()))
    assert len(wee.parse(wee.MUSIC, raw)) == 35
    assert wee.render(wee.MUSIC, raw, {}) == raw
    edited = wee.render(wee.MUSIC, raw, {'music.title.01': 'Świt'})
    assert edited == raw.replace(b'Track0', 'Świt'.encode())
    for bad in ('A,B', 'A\nB', '', '\0', 'Other()'):
        with pytest.raises(FormatError):
            wee.render(wee.MUSIC, raw, {'music.title.01': bad})
    with pytest.raises(FormatError):
        wee.parse(wee.MUSIC, raw.replace(b'file0', b'fileX'))
