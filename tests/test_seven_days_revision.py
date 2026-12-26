# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary chained XP3, native menu parser and a synthetic bilingual fixture."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec, SEVEN_REVISIONS
from plugins.vn_kirikiri import seven_days_revision as rev, seven_days_ui_literals as ui
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import GameAssetError, RasterImageCodec, encode_rgba_png
from scriptneko.vn_auto import kiri_seven_revision as scanner, kiri_stock, kirikiri, kiri_reopen
from scriptneko.vn_auto.model import Container
from scriptneko.vn_auto.scan import Result, _plan, validate_plan
from test_rewrite_xp3 import chain_fixture


MENU, IMAGE, HIDDEN = [f'member-{n:06d}' for n in range(3)]
EN, JA = [{'variant': key} for key in SEVEN_REVISIONS]
PNG = encode_rgba_png(1, 1, bytes([10, 20, 30, 255]))
IMG = RasterImageCodec('vn_kirikiri:png')
FR = {'format': 'png'}
PIXEL = IMG.encode(IMG.decode(PNG, FR), {'0': encode_rgba_png(1, 1, bytes([3, 6, 9, 255]))}, FR)


def _write(raw, edits, config=rev.STOCK_CONFIG):
    codec = XP3ArchiveCodec()
    src, dst = BytesIO(raw), BytesIO()
    index = codec.inspect(src, config)
    codec.rebuild(src, index, {k: BytesIO(v) for k, v in edits.items()}, dst, config)
    return dst.getvalue()


@pytest.fixture
def stock(monkeypatch):
    lines = [';fixture\r\n'] * 175
    lines[168] = 'menu = "(Hello abc)"\r\n'
    lines[173] = 'menu = "(Konnichiwa abcd)"\r\n'
    menu = ui.encoding(lines)
    for lang, word in [('en', 'Hello'), ('ja', 'Konnichiwa')]:
        masked = menu.replace(word.encode('utf-16-le'), bytes(2))
        monkeypatch.setitem(ui._SHAPE, lang + '-choice', sha256(masked).hexdigest())
    # Fixture member 0 plays the role of the stock choice UI at ordinal 2292.
    original = rev._text
    monkeypatch.setattr(rev, '_text', lambda i, lang: original(2292 if i == 0 else i, lang))
    files = [('choice.ks', [(1, menu)]), ('art.png', [(0, PNG)]), ('other.ks', [(0, b'opaque')])]
    data = chain_fixture([[], files], [False, True])
    idx = XP3ArchiveCodec().inspect(BytesIO(data), rev.STOCK_CONFIG)
    monkeypatch.setattr(rev, 'SIZE', len(data))
    monkeypatch.setattr(rev, 'POINTER', idx.state.index_offset)
    monkeypatch.setattr(rev, 'SIGNATURE', idx.state.signature.hex())
    monkeypatch.setattr(rev, 'SHA256', sha256(data).hexdigest())
    return data, menu


@pytest.mark.parametrize('cfg,other,word', [(EN, JA, 'Hello'), (JA, EN, 'Konnichiwa')])
def test_native_replay_requires_matching_branch_and_flattens_history(stock, cfg, other, word):
    data, menu = stock
    first = menu.replace(word.encode('utf-16-le'), 'Cześć'.encode('utf-16-le'))
    second = menu.replace(word.encode('utf-16-le'), 'İkinci'.encode('utf-16-le'))
    changed = _write(data, {MENU: first, IMAGE: PIXEL})
    assert _write(changed, {}, cfg) == _write(changed, {MENU: first}, cfg) == changed
    rewritten = _write(changed, {MENU: second}, cfg)
    assert rewritten == _write(data, {MENU: second, IMAGE: PIXEL})
    assert _write(rewritten, {MENU: menu, IMAGE: PNG}, cfg) == data
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(changed), other)
    with pytest.raises(GameAssetError):
        _write(changed, {HIDDEN: b'changed'}, cfg)


def test_refuse_mutated_prefix_trailer_and_unrelated_surface(stock):
    data, menu = stock
    changed = _write(data, {IMAGE: PIXEL})
    broken = bytearray(changed)
    broken[19] ^= 1
    for bad in (broken, changed + b'x', _write(data, {HIDDEN: b'x'}),
                _write(data, {MENU: menu.replace(b'f\0i\0', b'x\0x\0')}),
                _write(data, {IMAGE: encode_rgba_png(2, 1, bytes(8))})):
        with pytest.raises(GameAssetError):
            XP3ArchiveCodec().inspect(BytesIO(bad), EN)


def test_no_stacked_payload_and_revalidate_before_write(stock):
    data, _ = stock
    changed = _write(data, {IMAGE: PIXEL})
    nested = _write(changed, {IMAGE: PNG})
    codec = XP3ArchiveCodec()
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(nested), EN)
    src = BytesIO(changed)
    idx = codec.inspect(src, EN)
    src.seek(19)
    src.write(bytes([changed[19] ^ 1]))
    with pytest.raises(GameAssetError):
        codec.rebuild(src, idx, {}, BytesIO(), EN)


def test_local_variant_names_and_languages():
    assert tuple(scanner.VARIANTS) == SEVEN_REVISIONS
    assert tuple(scanner.VARIANTS.values()) == ('en', 'ja')
    for lang, variant in [('en', EN), ('ja', JA)]:
        assert scanner.ui(variant['variant'], 'gsys/custom.ks').config['dialect'] == lang + '-choice'
        for i in [2292, 2319, 2321, 2330, 3165, 3203]:
            parser, config = rev._text(i, lang)
            parser.validate_config(config)
        for i in [2296, 3194, 3204]:
            with pytest.raises(GameAssetError):
                rev._text(i, lang)
    with pytest.raises(GameAssetError):
        rev._text(2295, 'ja')


@pytest.mark.parametrize('lang,expected', [('en', 'seven-en'), ('ja', 'seven-ja'), ('es', 'refused'), (None, 'refused')])
def test_strict_edition_and_peer_evidence(lang, expected):
    stock = kiri_stock._SEVEN
    rows = [(p, {'size': x[0] + (p == 'data.xp3')}, Container('vn_kirikiri:xp3', {'variant': CHAIN_VARIANT}),
             p == 'data.xp3') for p, x in stock.items()]
    paths = {p: p for p in stock}
    result = Result(xp3_signatures={p: x[1] for p, x in stock.items()})
    assert scanner.choose(rows, paths, lang, result) is None
    result.xp3_layouts['data.xp3'] = scanner._DIRECTORY
    assert scanner.choose(rows, paths, lang, result) == expected
    if expected != 'refused':
        assert scanner.VARIANTS[rows[0][2].config['variant']] == lang
        assert scanner.choose(rows, dict(paths, x='extra.xp3'), lang, result) == 'refused'
        result.issues.clear()
        result.xp3_signatures['voice.xp3'] = '0' * 64
        assert scanner.choose(rows, paths, lang, result) == 'refused'


def test_plan_requires_exact_single_language_and_layout(monkeypatch):
    rule = GameAssetRule('gsys/custom.ks', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', scanner.ui(
        EN['variant'], 'gsys/custom.ks').config))
    src = GameSource('data.xp3', CodecRef('vn_kirikiri:xp3', '1.0.0', EN), (rule,), '1' * 64)
    monkeypatch.setitem(scanner._LAYOUT, 'en', kiri_reopen.layout(src.name, src.rules))
    plan = _plan(kirikiri, (src,), 'trial')
    assert plan.source_locales == ('en',) and 'Edited KAG archive' in plan.description
    validate_plan(plan)
    for bad in (replace(src, rules=(replace(rule, pattern='*.ks'),)), replace(src, name='extra.xp3'),
                replace(src, sha256=kiri_stock._SEVEN['data.xp3'][2]),
                replace(src, archive=replace(src.archive, config=JA))):
        with pytest.raises(GameAssetError):
            _plan(kirikiri, (bad,), 'trial')
    with pytest.raises(GameAssetError):
        _plan(kirikiri, (src, src), 'trial')


def test_second_edit_can_restore_compressed_plane_without_altering_metadata():
    # A two-pixel raster with four separate PackBits runs.
    header = pack('>4sH6xHIIHHII', b'8BPS', 1, 4, 1, 2, 8, 3, 0, 0)
    record = (pack('>4iH', 0, 0, 1, 2, 4)
              + b''.join(pack('>hI', component, 6) for component in (0, 1, 2, -1))
              + b'8BIMnorm' + bytes([255, 0, 0, 0]) + pack('>I', 12) + bytes(12))
    planes = b''.join(pack('>HHBB', 1, 2, 255, n) for n in (10, 20, 30, 255))
    payload = pack('>h', 1) + record + planes
    raw = header + pack('>II', len(payload)+8, len(payload)) + payload + bytes(14)
    image = rev.SevenDaysLayers()
    original = image.decode(raw, rev.LAYERS)
    png = encode_rgba_png(2, 1, bytes([10, 90, 30, 255, 10, 20, 30, 255]))
    first = image.encode(original, {'layer-0': png}, rev.LAYERS)
    undo = image.encode(image.decode(first, rev.LAYERS), {'layer-0': original.frames[0].png}, rev.LAYERS)
    assert undo != raw and image.decode(undo, rev.LAYERS).frames == original.frames
    rev._restored_planes(image, raw, image.decode(undo, rev.LAYERS))
    with pytest.raises(GameAssetError):
        rev._restored_planes(image, raw, image.decode(undo[:-1] + bytes([99]), rev.LAYERS))
