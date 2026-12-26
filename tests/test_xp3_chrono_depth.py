# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic, path-scoped Chrono literal speaker proofs and old plans."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import chrono_literal_flags as literal
from plugins.vn_kirikiri.chrono_jotter_direct_ui import ChronoInterface
from plugins.vn_kirikiri.chrono_conditional_speakers import ChronoInterfaceRoles
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_stock as stock, kiri_locales, kiri_chrono, kirikiri


def _bytes(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.mark.parametrize('foreground', [False, True])
def test_literal_flag_pins_full_block_and_location(monkeypatch, foreground):
    path = 'scenario/1-3-pro1.ks' if foreground else 'scenario/1-3.ks'
    old = stock.chrono_display(path) or stock._chrono(path)
    body = '@ibuki\n@eval exp="f.flag=1"'
    if foreground:
        body += '\n@fg storage="room"'
    count = 4 if foreground else 3
    monkeypatch.setattr(literal, '_BLOCKS', {count: (1, count, sha256(body.encode()).hexdigest())})
    raw = _bytes(body + '\nHello[w]\n')
    new = kirikiri.binding('Data.xp3', path, raw, frozenset(), stock='chrono')
    assert new.config['mode'] == 'script-flags'
    assert not kirikiri.binding('Data.xp3', path, raw, frozenset(), stock='chrono-zh')
    codec = ChronoInterfaceRoles()
    doc = codec.parse(raw, new.config)
    assert len(doc.units) == 1 and doc.units[0].speaker == 'ibuki'
    assert codec.parse(raw, old.config).units[0].speaker is None
    assert codec.render(doc, {}, new.config) == raw
    target = {doc.units[0].key: 'Gdzie jesteś?'}
    edited = codec.render(doc, target, new.config)
    assert edited == _bytes(body + '\nGdzie jesteś?[w]\n')
    assert codec.parse(edited, new.config).units[0].speaker == 'ibuki'
    with pytest.raises(FormatError):
        codec.render(doc, target, old.config)
    for changed in (body + '\n;other', '\n' + body, body.replace('=1', '=2'),
                    body.replace('@ibuki', '@yoruno'), body.replace('@eval', '@if'),
                    body.replace('f.flag=1', 'f.flag=other()'), body + ' cond="&f.active"'):
        fresh = codec.parse(_bytes(changed + '\nHello[w]\n'), new.config)
        assert fresh.units and not any(u.speaker for u in fresh.units)
    for patch in (dict(encoding='utf-8'), dict(body='none'), dict(body='anonymous')):
        with pytest.raises(FormatError):
            codec.validate_config(dict(new.config, **patch))
    with pytest.raises(FormatError):
        ChronoInterface().parse(raw, new.config)


def test_literal_flag_stays_in_complete_english_plan_only():
    def rule(path, flags):
        b = stock.chrono_display(path, chapters=True, flags=flags)
        return GameAssetRule(path, b.kind, CodecRef(b.codec_id, '1.0.0', b.config))

    base = stock.CHRONO_NEW | set(stock.CHRONO_PAGES)
    original = [rule(n, False) for n in sorted(base)]
    updated = [rule(n, True) for n in sorted(base | stock.CHRONO_FLAGS)]
    ids = {r.codec.codec_id for r in updated}
    source = GameSource('Data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0'), tuple(updated), stock._CHRONO['Data.xp3'][2])
    for rows in (original, updated):
        assert kiri_locales.stock_language([replace(source, rules=tuple(rows))], ids) == 'en'
    for bad in ([r for r in updated if r.pattern != 'scenario/1-3-pro1.ks'],
                [rule(r.pattern, False) if r.pattern == 'scenario/1-3.ks' else r for r in updated],
                [r for r in updated if r.pattern not in stock.CHRONO_PAGES],
                [replace(r, excludes=('file',)) if r.pattern in stock.CHRONO_FLAGS else r for r in updated]):
        with pytest.raises(GameAssetError, match='caption'):
            kiri_locales.stock_language([replace(source, rules=tuple(bad))], ids)
    with pytest.raises(GameAssetError, match='rule set'):
        kiri_chrono.check_source('chrono', source.name, source.sha256, kiri_chrono._CHAIN, updated)
