# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic XP3 edits and mixed artwork plans."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc, marco
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_locales as host, kiri_reopen, kirikiri
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_marco_revision import _build, _edit, _prepare
from test_marco_xp3 import archive
from test_vn_auto_xp3_plain import NEW_PNG, PNG
from tools import xp3_marco_pair as pair


def test_pair_review_preserves_export_and_checks_source_track(monkeypatch, tmp_path):
    raw, stock, local, scn = _prepare(monkeypatch)
    key = 'member-000002'
    script = 'member-000001'
    story = _edit(scn, 0, 'First')
    earlier = _build(raw, stock.variant, {script: story})
    original = BytesIO(raw)
    codec = XP3ArchiveCodec()
    cfg = {'variant': stock.variant}
    idx = codec.inspect(original, cfg)
    prior = pair._previous(BytesIO(earlier), stock, idx, key, 'en')
    assert prior[1] == {script: sha256(story).hexdigest()}
    monkeypatch.setattr(pair, '_png', lambda b: b)
    result = pair._build(original, idx, stock, key, NEW_PNG, tmp_path, NEW_PNG, prior)
    assert result['previous_edits'] == 1
    expected = _build(raw, stock.variant, {key: NEW_PNG, script: story})
    assert (tmp_path / stock.path).read_bytes() == expected
    assert result['sha256'] == sha256(expected).hexdigest()
    for bad in (expected, earlier + b'!', earlier[:-1]):
        with pytest.raises(GameAssetError):
            pair._previous(BytesIO(bad), stock, idx, key, 'en')
    french = replace(local, locale='patch-local-fr')
    monkeypatch.setitem(loc.VARIANTS, french.variant, french)
    monkeypatch.setattr(loc, '_MARCO_LOCAL', (local, french))
    with pytest.raises(GameAssetError):
        pair._previous(BytesIO(earlier), stock, idx, key, 'fr')
    with pytest.raises(ValueError):
        pair._previous(BytesIO(earlier), stock, idx, script, 'en')


@pytest.mark.parametrize('first,last', [(0, -1), (-1, 0)])
def test_pair_after_two_separate_pool_splits(monkeypatch, tmp_path, first, last):
    raw, stock, local, scn = _prepare(monkeypatch)
    key, script = 'member-000002', 'member-000001'
    a = _edit(scn, first, 'Alpha' if first == 0 else 'Beta')
    b = _edit(a, last, 'Alpha' if last == 0 else 'Beta')
    one = _build(raw, stock.variant, {script: a})
    two = _build(one, local.variant, {script: b})
    codec = XP3ArchiveCodec()
    cfg = {'variant': stock.variant}
    original = BytesIO(raw)
    index = codec.inspect(original, cfg)
    prior = pair._previous(BytesIO(two), stock, index, key, 'en')
    monkeypatch.setattr(pair, '_png', lambda data: data)
    pair._build(original, index, stock, key, NEW_PNG, tmp_path, NEW_PNG, prior)
    with (tmp_path / stock.path).open('rb') as f:
        fresh = XP3ArchiveCodec()
        readback = fresh.inspect(f, cfg)
        assert pair._member(fresh, f, readback, cfg, script) == b
        assert pair._member(fresh, f, readback, cfg, key) == NEW_PNG
    with pytest.raises(GameAssetError):
        _build(raw, stock.variant, {script: _edit(b, 0, 'Foreign', 'ja')})


def test_pair_export_requires_both_flags_and_separate_folder(tmp_path):
    game, out = tmp_path / 'game', tmp_path / 'output'
    game.mkdir()
    out.mkdir()
    for options in ({'language': 'en'}, {'exported': game}, {'exported': game, 'language': 'en'}):
        with pytest.raises(ValueError):
            pair.run(game, out, **options)
    assert not list(out.iterdir())


def test_artwork_reopens_and_reverts(monkeypatch):
    raw, old, _ = archive(monkeypatch)
    stock = replace(old, path='bgimage.xp3', locale='bgimage', stories=0)
    local = replace(stock, locale='bgimage-local')
    monkeypatch.setattr(loc, 'MARCO_ART', (local,))
    monkeypatch.setattr(loc, 'SLOTS', (stock,))
    monkeypatch.setattr(loc, 'VARIANTS', {s.variant: s for s in (stock, local)})
    key = 'member-000002'
    one = _build(raw, stock.variant, {key: NEW_PNG})
    assert one != raw
    assert _build(one, local.variant, {}) == _build(one, local.variant, {key: NEW_PNG}) == one
    assert _build(one, local.variant, {key: PNG}) == raw
    for damaged in (one + b'tail', one[:-1], one.replace(NEW_PNG, PNG)):
        with pytest.raises(GameAssetError):
            _build(damaged, local.variant, {})


@pytest.mark.parametrize('slot', loc.MARCO_ART, ids=lambda s: s.path)
def test_artwork_limits(slot):
    assert loc.reeditable(slot, slot.variant)
    assert not loc.reeditable(slot, loc._MARCO_UI.variant)
    assert slot.size < loc.large_revision_limit(slot) <= 2 * 1024**3 - 96 * 1024**2
    assert loc.large_revision_limit(slot) - slot.size <= 1024**3


@pytest.mark.parametrize('language', marco._LOCALES)
@pytest.mark.parametrize('edited_story', [False, True])
def test_one_complete_projection(monkeypatch, language, edited_story):
    rows = []
    for path, digest in host._MARCO.items():
        local = path != 'patch.xp3' or edited_story
        if path == 'patch.xp3':
            variant = 'patch-local-' + language if local else 'patch'
            rule = GameAssetRule('*.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', marco.config(language)))
        else:
            variant = 'data-ui-local' if path == 'data.xp3' else path[:-4] + '-local'
            rule = GameAssetRule('*.png', 'image', CodecRef('vn_kirikiri:png', '1.0.0', {'format': 'png'}))
        ref = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': f'plain-marco-{variant}-v1'})
        source = GameSource(path, ref, (rule,), sha256(path.encode()).hexdigest() if local else digest)
        pin = kiri_reopen.layout(path, source.rules)
        if path == 'patch.xp3':
            monkeypatch.setitem(host._PATCH_LAYOUTS, language, pin)
            main = source
        elif path == 'data.xp3':
            monkeypatch.setattr(host, '_MARCO_DATA_LAYOUT', pin)
            data = source
        else:
            monkeypatch.setitem(host._MARCO_ART_LAYOUTS, path, pin)
            rows.append(source)
    profile = _plan(kirikiri, [main, data, *rows], 'Example')
    assert profile.source_locales == (language,)
    assert validate_plan(profile) == kirikiri.PLUGIN_IDS

    def narrow(source):
        return replace(source, rules=(replace(source.rules[0], excludes=('skipped.png',)),))

    for forged in ([main, *rows], [main, data, *rows, data], [narrow(main), data, *rows],
                   [main, narrow(data), *rows], [main, data, *rows[:-1], narrow(rows[-1])],
                   [main, replace(data, sha256=host._MARCO[data.name]), *rows],
                   [main, replace(data, sha256=rows[0].sha256), *rows],
                   [main, replace(data, archive=replace(data.archive, version='2.0.0')), *rows]):
        with pytest.raises(GameAssetError):
            _plan(kirikiri, forged, 'Example')
