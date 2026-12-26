# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic single-track JA witness tests. No game resources."""
from dataclasses import replace
from hashlib import sha256

import pytest
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import nora, nora_single, psb_plain
from plugins.vn_kirikiri import nora_matched as matched
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales, kirikiri
from test_marco_plain import _psb
from test_nora_single import _tree


@pytest.fixture()
def sample(monkeypatch):
    raw = _psb(_tree())
    assert not nora_single.is_stock(raw)
    monkeypatch.setattr(matched, '_LAYOUT', matched._shape(raw))
    return raw


def test_eight_only_roundtrip_with_aliases_and_aux(sample):
    adapter = KagScenario()
    cfg = matched.config()
    doc = adapter.parse(sample, cfg)
    assert len(doc.units) == 8
    assert [u.order for u in doc.units] == list(range(8))
    assert [u.speaker for u in doc.units] == ['Red', 'Gold'] + ['Blue'] * 6
    assert adapter.render(doc, {}, cfg) == adapter.render(doc, {u.key: u.source for u in doc.units}, cfg) == sample
    replacements = {u.key: f'Kwestią nr {u.order}' for u in doc.units}
    changed = adapter.render(doc, replacements, cfg)
    assert changed != sample
    fresh = adapter.parse(changed, cfg)
    assert [u.source for u in fresh.units] == list(replacements.values())
    assert [u.speaker for u in fresh.units] == [u.speaker for u in doc.units]
    full = nora_single.parse(sample, nora_single.config()).units
    result = nora_single.parse(changed, nora_single.config()).units
    assert len(result) == len(full) == 22
    assert tuple(replace(u, source=replacements.get(u.key, u.source)) for u in full) == result
    tree = psb_plain.parse(changed).root
    for pos, index in ((1, 2), (3, 5)):
        row = tree['scenes'][1]['texts'][pos]
        parts = [u.source for u in fresh.units[index:index + 3]]
        assert row[2] == '%w$wcwait;'.join(parts)
        assert row[7] == row[8] == ''.join(parts)
    assert matched.render(fresh, {}, cfg) == changed


@pytest.mark.parametrize('cfg', [None, {}, {'locale': 'ja'}, {'variant': matched.VARIANT},
                                {**matched.config(), 'locale': 'en'}, {**matched.config(), 'x': 'ja'},
                                {**matched.config(), 'locale': 'zh-CN'}, {**matched.config(), 'locale': 'zh-TW'}])
def test_explicit_ja_only(sample, cfg):
    with pytest.raises(FormatError):
        matched.parse(sample, cfg)


@pytest.mark.parametrize('item', ['wrong_text', 'other_command', 'speaker', 'aux', 'unknown_key'])
def test_reject_modified_unconfirmed_fields(sample, item):
    tree = _tree()
    if item == 'wrong_text':
        tree['scenes'][0]['texts'][0][2] = 'Other'
    elif item == 'other_command':
        tree['scenes'][0]['lines'][0][1] = 'Other'
    elif item == 'speaker':
        row = tree['scenes'][0]['texts'][1]
        row[0] = row[3][0]['name'] = 'Other'
    elif item == 'aux':
        tree['scenes'][1]['texts'][1][7] = 'Out of sync'
    else:
        doc = matched.parse(sample, matched.config())
        with pytest.raises(FormatError):
            matched.render(doc, {'single-scene-0-texts-0-part-0': 'Forbidden'}, matched.config())
        return
    with pytest.raises(FormatError):
        matched.parse(_psb(tree), matched.config())


@pytest.mark.parametrize('text', ['', ' ', '[command]', '%w$wcwait;', 'x\n', 4])
def test_deny_controls_and_modified_snapshots(sample, text):
    cfg = matched.config()
    doc = matched.parse(sample, cfg)
    with pytest.raises(FormatError):
        matched.render(doc, {doc.units[0].key: text}, cfg)
    for changed in (replace(doc, state=None), replace(doc, state=replace(doc.state, digest='0'*64)),
                    replace(doc, units=doc.units[1:]), replace(doc, api_version=True)):
        with pytest.raises(FormatError):
            matched.render(changed, {}, cfg)


def test_disjoint_explicit_legacy_and_auto(sample):
    assert not nora.candidate('single.scn', sample)
    with pytest.raises(FormatError):
        matched.parse(_psb(_tree() | {'name': 'Different'}), matched.config())
    assert len(nora_single.parse(sample, nora_single.config()).units) == 22
    for lang in nora._LOCALES:
        cfg = nora.config(lang)
        # A structurally similar file from another source cannot gain this binding.
        binding = kirikiri.binding('data.xp3', 'single.scn', sample, frozenset(),
                                   slot=loc._NORA_UI, settings=cfg)
        assert binding.config == cfg


@pytest.mark.parametrize('bad', ['name', 'glob', 'excludes', 'base', 'locale', 'digest', 'codec'])
def test_untrusted_plan_rejected_before_use(bad):
    slot = loc._NORA_UI
    archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': slot.variant})
    cfg = matched.config()
    codec = CodecRef('vn_kirikiri:kag', '1.0.0', cfg)
    rule = GameAssetRule('other.scn', 'dialogue', codec)
    src = GameSource(slot.path, archive, (rule,), slot.digest)
    if bad == 'glob':
        rule = replace(rule, pattern='*.scn')
    elif bad == 'excludes':
        rule = replace(rule, excludes=('a.scn',))
    elif bad == 'base':
        src = replace(src, archive=replace(archive, config={'variant': loc._NORA_DATA.variant}))
    elif bad == 'locale':
        rule = replace(rule, codec=replace(codec, config=dict(cfg, locale='en')))
    elif bad == 'digest':
        src = replace(src, sha256=sha256(b'other').hexdigest())
    elif bad == 'codec':
        rule = replace(rule, codec=replace(codec, codec_id='vn_kirikiri:other'))
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([replace(src, rules=(rule,))])
