# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import pack
from types import SimpleNamespace

import pytest
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import marco_shared, nora, nora_ui
from plugins.vn_kirikiri.seven_days_layer_codec import SevenDaysLayers
from scriptneko.game_assets.contracts import (
    CodecRef,
    GameAssetError,
    GameAssetRule,
    GameSource,
)
from scriptneko.sdk import decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto import kiri_locales, kirikiri
from test_marco_pimg import _sample


def _cursor(x=5, y=0):
    fields = pack('<HHHBBBBHHII', 0, 2, 1, 32, 32, 0, 0, x, y, 4264, 22)
    header = pack('<IiiHHIIiiII', 40, 32, 64, 1, 32, 0, 4224, 0, 0, 0, 0)
    return fields + header + bytes(4096) + b'\xff' * 128


@pytest.mark.parametrize('hotspot', [(5, 0), (15, 3)])
def test_nora_cursor_preserves_hotspot_and_mask(hotspot):
    raw = _cursor(*hotspot)
    cfg = nora_ui.CURSOR
    codec = SevenDaysLayers()
    original = codec.decode(raw, cfg)
    assert codec.encode(original, {}, cfg) == raw
    assert codec.encode(original, {'cursor': original.frames[0].png}, cfg) == raw
    pixels = bytes([123, 34, 56, 120]) + bytes(4092)
    edited = codec.encode(original, {'cursor': encode_rgba_png(32, 32, pixels)}, cfg)
    assert edited[:62] == raw[:62]
    assert edited[62 + 31 * 128:62 + 31 * 128 + 4] == bytes([56, 34, 123, 120])
    assert edited[-4:] == b'\x7f\xff\xff\xff'
    nora_ui.verify_cursor(raw, edited)
    assert decode_png_rgba(codec.decode(edited, cfg).frames[0].png) == (32, 32, pixels)
    with pytest.raises(GameAssetError):
        codec.encode(original, {'cursor': encode_rgba_png(16, 64, pixels)}, cfg)
    with pytest.raises(GameAssetError):
        nora_ui.verify_cursor(raw, _cursor(5, 0) if hotspot != (5, 0) else _cursor(15, 3))


@pytest.mark.parametrize('raw', [_cursor(5, 3), _cursor(15, 0), _cursor() + b'0', _cursor()[:-1],
                                 _cursor()[:-1] + b'\0', _cursor()[:42] + bytes(4) + _cursor()[46:]])
def test_refuse_non_nora_or_inconsistent_cursor(raw):
    with pytest.raises(GameAssetError):
        nora_ui.cursor(raw)


def test_separated_variants_and_groups():
    stock = loc.VARIANTS['plain-nora-data-v1']
    ui = loc.VARIANTS['plain-nora-data-ui-v1']
    shared = loc.VARIANTS['plain-nora-data-shared-v1']
    assert ui == replace(stock, locale='data-ui')
    assert shared == replace(stock, locale='data-shared', stories=0)
    assert ui not in loc.SLOTS and shared not in loc.SLOTS
    assert loc.projected('ui.cur', ui) and loc.projected('a.scn', ui)
    for name in ('ui.cur', 'a.scn', 'x.jpg', 'x.png'):
        assert not loc.projected(name, shared)
    assert loc.projected('a.pimg', shared)
    assert not loc.projected('ui.cur', stock)
    assert kirikiri.member_candidate('data.xp3', 'ui.cur', slot=ui)
    assert not kirikiri.member_candidate('data.xp3', 'ui.cur', slot=stock)
    assert not kirikiri.member_candidate('fgimage.xp3', 'ui.cur', slot=ui)
    bound = kirikiri.binding('data.xp3', 'ui.cur', _cursor(), frozenset(), slot=ui)
    assert bound.config == nora_ui.CURSOR
    old = _sample()
    group, = marco_shared.groups(old)
    changed = marco_shared.rewrite(old, {group: b'\x15' * 512})
    codec = SimpleNamespace(_decoded_blocks=lambda *a: (old,))
    rec = SimpleNamespace(name='a.pimg')
    loc.verify_edit(codec, None, None, rec, changed, shared)
    for slot in (stock, ui, replace(shared, digest='0' * 64)):
        with pytest.raises(GameAssetError):
            loc.verify_edit(codec, None, None, rec, changed, slot)


@pytest.mark.parametrize('lang', ['ja', 'en', 'zh-CN', 'zh-TW'])
def test_localized_nora_legacy_and_ui_sources(lang):
    slot = loc.VARIANTS['plain-nora-data-ui-v1']
    archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': slot.variant})
    lines = GameAssetRule('*.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', nora.config(lang)))
    cursor = GameAssetRule('*.cur', 'image', CodecRef('vn_kirikiri:seven-days-psd-layer-rgba',
                                                     '1.0.0', nora_ui.CURSOR))
    ui = GameSource(slot.path, archive, (lines, cursor), slot.digest)
    assert kiri_locales.localized_language([ui]) == lang
    legacy = replace(ui, archive=replace(archive, config={'variant': 'plain-nora-data-v1'}))
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([legacy])
    assert kiri_locales.localized_language([replace(legacy, rules=(lines,))]) == lang
    bad = replace(cursor, codec=replace(cursor.codec, config={'variant': 'marco-ui-cursor-v1'}))
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([replace(ui, rules=(lines, bad))])
