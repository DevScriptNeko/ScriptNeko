# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary synthetic PSB + XP3. No resources from a game."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, marco, marco_fr, marco_revision, marco_ruby, psb_plain
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales as lc, kiri_reopen
from scriptneko.vn_auto.scan import scan, validate_plan
from test_marco_fr import _stock
from test_marco_plain import _psb, _ruby, _scenario
from test_marco_xp3 import archive
from test_vn_auto_catalogue import providers
from test_vn_auto_xp3_plain import NEW_PNG


def _edit(raw, n, value, lang='en'):
    cfg = marco.config(lang)
    doc = marco.parse(raw, cfg)
    return marco.render(doc, {doc.units[n].key: value}, cfg)


@pytest.mark.parametrize('lang', marco._LOCALES)
def test_one_language_checks_commands_speakers_and_aliases(lang):
    original = _psb(_scenario())
    revised = _edit(original, 0, 'First', lang)
    revised = _edit(revised, -1, 'Second', lang)
    marco_revision.verify(original, revised, lang)
    other = 'en' if lang == 'ja' else 'ja'
    for changed in (
        _edit(revised, 0, 'Other', other),
        psb_plain.rewrite_paths(revised, {('scenes', 0, 'lines', 0, 1): 'Command'}),
        psb_plain.rewrite_paths(revised, {('scenes', 0, 'texts', 0, 2, 0, 0): 'Alias'}),
        psb_plain.rewrite_paths(revised, {('scenes', 0, 'texts', 0, 3, 0, 'voice'): 'Voice'}),
        psb_plain._assemble(revised, (*psb_plain.parse(revised).strings, 'orphan')),
        revised + b'tail',
    ):
        with pytest.raises(FormatError):
            marco_revision.verify(original, changed, lang)


def test_separate_edits_to_initially_shared_slot_and_reversion():
    raw = _psb(_scenario())
    first = _edit(raw, 0, 'Alpha')
    second = _edit(first, -1, 'Beta')
    alternative = _edit(_edit(raw, -1, 'Beta'), 0, 'Alpha')
    assert second != alternative
    for candidate in (second, alternative, _edit(second, -1, 'Go'), _edit(first, 0, 'Go')):
        marco_revision.verify(raw, candidate, 'en')
    with pytest.raises(FormatError):
        marco_revision.verify(raw, second, 'fr')


def test_french_supplements_do_not_change_any_other_track(monkeypatch):
    raw = _stock(monkeypatch)
    review = marco_fr.review(raw, 'ja')
    revised = marco_fr.supplement(review, {u.key: 'Bonjour' for u in review.units})
    marco_revision.verify(raw, revised, 'fr')
    with pytest.raises(FormatError):
        marco_revision.verify(raw, revised, 'ja')


def test_ruby_replays_from_the_original_source(monkeypatch):
    raw = _psb(_ruby())
    monkeypatch.setattr(marco_ruby, '_STOCK_PATCH_SCN', sha256(raw).hexdigest())
    cfg = marco_ruby.config()
    doc = marco_ruby.parse(raw, cfg)
    changed = marco_ruby.render(doc, {doc.units[-1].key: 'ア ア ア ア'}, cfg)
    assert changed != raw
    marco_revision.verify(raw, changed, 'ja')
    with pytest.raises(FormatError):
        marco_revision.verify(raw, changed, 'en')


def _build(data, variant, replacements):
    codec = XP3ArchiveCodec()
    cfg = {'variant': variant}
    source, output = BytesIO(data), BytesIO()
    index = codec.inspect(source, cfg)
    codec.rebuild(source, index, {key: BytesIO(raw) for key, raw in replacements.items()}, output, cfg)
    return output.getvalue()


def _prepare(monkeypatch):
    data, stock, scn = archive(monkeypatch)
    local = replace(stock, locale='patch-local-en')
    monkeypatch.setattr(loc, '_MARCO_LOCAL', (local,))
    monkeypatch.setattr(loc, 'SLOTS', (stock,))
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot for slot in (stock, local)})
    monkeypatch.setattr(lc, '_MARCO', {stock.path: stock.digest})
    return data, stock, local, scn


def test_reopen_flatten_and_fresh_native_read(monkeypatch):
    data, stock, local, scn = _prepare(monkeypatch)
    key = 'member-000001'
    first = _edit(scn, 0, 'First')
    second = _edit(first, 1, 'Second')
    one = _build(data, stock.variant, {key: first})
    assert _build(one, local.variant, {}) == _build(one, local.variant, {key: first}) == one
    two = _build(one, local.variant, {key: second})
    assert two == _build(data, local.variant, {key: second})
    assert _build(two, local.variant, {}) == two
    with pytest.raises(GameAssetError):
        _build(one, local.variant, {'member-000002': NEW_PNG})
    with pytest.raises(GameAssetError):
        _build(_build(data, stock.variant, {'member-000002': NEW_PNG}), local.variant, {})
    with pytest.raises(GameAssetError):
        _build(one, local.variant, {key: _edit(second, 0, 'Else', 'fr')})
    for bad in (two + b'!', two[:41] + b'x' + two[42:], two[:len(data)]):
        with pytest.raises(GameAssetError):
            _build(bad, local.variant, {})


def test_source_and_plan_are_both_checked_on_rescan(monkeypatch, tmp_path):
    data, stock, local, scn = _prepare(monkeypatch)
    path = tmp_path / stock.path
    raw = _build(data, stock.variant, {'member-000001': _edit(scn, 0, 'Test')})
    path.write_bytes(raw)
    assert lc._revision(tmp_path, stock, 'en', lambda: None).digest == sha256(raw).hexdigest()
    assert not scan(tmp_path, providers, target_locale='pl').profile
    assert not scan(tmp_path, providers, source_locale='fr', target_locale='pl').profile
    from scriptneko.game_assets.contracts import CodecRef, GameAssetRule
    config = CodecRef('vn_kirikiri:kag', '1.0.0', marco.config('en'))
    rules = (GameAssetRule('demo.scn', 'dialogue', config),)
    monkeypatch.setitem(lc._PATCH_LAYOUTS, 'en', kiri_reopen.layout(stock.path, rules))
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    src, = result.profile.sources
    assert src.rules == rules and src.archive.config['variant'] == local.variant
    assert src.sha256 == result.evidence[0]['noop_sha256'] == sha256(raw).hexdigest()
    for changed in (replace(src, rules=(replace(rules[0], pattern='*.scn'),)),
                    replace(src, archive=replace(src.archive, version='1.0.1')),
                    replace(src, sha256=stock.digest), replace(src, name='data.xp3')):
        with pytest.raises(GameAssetError):
            validate_plan(replace(result.profile, sources=(changed,)))
    with pytest.raises(GameAssetError):
        lc.localized_language([replace(src, rules=(*rules, GameAssetRule('*.png', 'passthrough')))])
    path.write_bytes(raw[:41] + b'x' + raw[42:])
    assert lc._revision(tmp_path, stock, 'en', lambda: None) is None
    assert not scan(tmp_path, providers, source_locale='en', target_locale='pl').profile


@pytest.mark.parametrize('choice', ['A', 'B', 'Z'])
def test_french_supplement_second_shared_pool_edit(monkeypatch, choice):
    raw = _stock(monkeypatch)
    review = marco_fr.review(raw, 'ja')
    settings = marco.config('fr')
    before = marco.parse(raw, settings)
    initial = marco_fr.combine(review, {review.units[0].key: 'First'}, {before.units[0].key: 'B'})
    marco_revision.verify(raw, initial, 'fr')

    first = marco.parse(initial, settings)
    key = before.units[-1].key
    written = marco.render(first, {key: choice}, settings)
    fresh = marco.parse(written, settings)
    assert fresh.units[-1].source == choice
    assert {u.key: u.source for u in fresh.units}['fr-scene-0-texts-1'] == 'First'
    assert all(marco.parse(raw, marco.config(lang)).units == marco.parse(written, marco.config(lang)).units
               for lang in ('ja', 'en', 'zh-CN', 'zh-TW'))
    marco_revision.verify(raw, written, 'fr')
    with pytest.raises(FormatError):
        marco_revision.verify(raw, written, 'en')
    for path in (('hash',), ('scenes', 0, 'texts', 1, 2, 4, 0), ('scenes', 0, 'texts', 1, 2, 4, 2),
                 ('scenes', 0, 'texts', 1, 2, 1, 1), ('scenes', 0, 'lines', 0, 0)):
        forged = psb_plain.rewrite_paths(written, {path: 'Forged'})
        with pytest.raises(FormatError):
            marco_revision.verify(raw, forged, 'fr')
