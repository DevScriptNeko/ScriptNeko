# SPDX-License-Identifier: GPL-3.0-only
"""Combined edits of the localized story and the matching artwork base."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_locales as lc, kiri_reopen
from scriptneko.vn_auto.scan import scan, validate_plan
from test_vn_auto_catalogue import providers
from test_vn_auto_xp3_plain import NEW_PNG, PNG
from test_xp3_language_revisions import _export, _scene, edition as edition, template as template


@pytest.fixture
def pair(tmp_path, edition, monkeypatch):
    window, raw, _ = edition
    base = loc.SLOTS[0]
    stock = (tmp_path / base.path).read_bytes()
    variant = lc._base_key(base, 'en')
    res = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    source, = (s for s in res.profile.sources if s.name == base.path)
    layout = kiri_reopen.layout(source.name, source.rules)
    monkeypatch.setitem(lc._BASE_LAYOUTS, variant, (window.variant, layout))
    monkeypatch.setitem(loc.VARIANTS, variant, base)
    monkeypatch.setattr(loc, 'BASE_REVISIONS', {variant: base})
    monkeypatch.setitem(loc._BASE_TRACKS, variant, (base.title, ()))
    changed = _export(stock, base.variant, {'member-000001': NEW_PNG})
    (tmp_path / base.path).write_bytes(changed)
    return window, raw, base, stock, variant, changed


@pytest.mark.parametrize('story_changed', (False, True))
def test_scan_pair_and_require_the_full_image_and_story_rules(pair, tmp_path, story_changed):
    window, raw, base, stock, variant, changed = pair
    if story_changed:
        raw = _export(raw, window.variant, {'member-000002': _scene('Another'), 'member-000005': NEW_PNG})
        (tmp_path / window.path).write_bytes(raw)
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert (result.lines, result.speaker_lines, result.images) == (9, 1, 2)
    assert all(e['original_sha256'] == e['noop_sha256'] != e['edited_sha256'] for e in result.evidence)
    data = {s.name: s for s in result.profile.sources}
    image, story = data[base.path], data[window.path]
    assert image.archive.config['variant'] == variant
    assert image.sha256 == sha256(changed).hexdigest()
    assert story.sha256 == sha256(raw).hexdigest()
    assert _export(changed, variant, {}) == changed
    assert _export(changed, variant, {'member-000001': PNG}) == stock
    assert _export(stock, variant, {}) == stock
    for invalid in ((image,), (replace(image, sha256=base.digest), story),
                    (image, replace(story, rules=story.rules[:-1])),
                    (replace(image, rules=(replace(image.rules[0], pattern='other.png'),)), story),
                    (replace(image, name='alt.xp3'), story)):
        with pytest.raises(GameAssetError):
            lc.localized_language(invalid)
    with pytest.raises(GameAssetError):
        replace(image, rules=())
    for code in (None, 'fr'):
        assert not scan(tmp_path, providers, source_locale=code, target_locale='pl').profile
    (tmp_path / 'other.xp3').write_bytes(raw)
    assert not scan(tmp_path, providers, source_locale='en', target_locale='pl').profile


def test_base_rejects_bad_prefix_shared_keys_and_incomplete_layout(pair, tmp_path, monkeypatch):
    window, _, base, stock, variant, changed = pair
    for bad in (changed + b'x', changed[:-1], changed[:41] + b'X' + changed[42:]):
        with pytest.raises(GameAssetError):
            _export(bad, variant, {})
    monkeypatch.setitem(lc._BASE_LAYOUTS, variant, (window.variant, 'a' * 64))
    assert not scan(tmp_path, providers, source_locale='en', target_locale='pl').profile
    monkeypatch.setitem(loc._BASE_TRACKS, variant, (base.title, (1,)))
    with pytest.raises(GameAssetError):
        _export(changed, variant, {})
    with pytest.raises(GameAssetError):
        _export(stock, variant, {'member-000001': NEW_PNG})


def test_each_local_base_uses_one_reviewed_language_and_bounded_growth():
    assert len(loc.BASE_REVISIONS) == 16
    assert set(lc._BASE_LAYOUTS) == set(loc.BASE_REVISIONS)
    assert {story for story, _ in lc._BASE_LAYOUTS.values()} == set(lc._LANGUAGE_LAYOUTS)
    for variant, slot in loc.BASE_REVISIONS.items():
        assert slot.locale == 'base' and slot.path == 'data.xp3'
        assert loc.VARIANTS[variant] == slot and loc.reeditable(slot, variant)
        assert not loc.reeditable(slot, slot.variant)
        assert slot.size < loc.revision_limit(slot, variant) <= min(slot.size + 128 * 1024**2, 2 * 1024**3)
        assert loc.revision_limit(slot, slot.variant) == 256 * 1024**2
        keys = loc.excluded_ordinals(variant)
        assert len(keys) == len(set(keys)) and all(0 < index < slot.count for index in keys)
        story, digest = lc._BASE_LAYOUTS[variant]
        assert story.startswith(f'plain-{slot.title}-') and len(digest) == 64
    assert sum(map(len, map(loc.excluded_ordinals, loc.BASE_REVISIONS))) == 134
