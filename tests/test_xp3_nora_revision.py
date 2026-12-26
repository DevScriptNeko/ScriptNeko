# SPDX-License-Identifier: GPL-3.0-only
"""Handwritten controls for re-importing a reviewed Nora archive."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import nora, nora_atlas, nora_matched, nora_revision, nora_single
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales as host, kiri_reopen, kirikiri
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_marco_plain import _psb
from test_nora_atlas import _solid, sample as atlas_sample
from test_nora_plain import _scenario
from test_nora_single import _tree

# Reuse the synthetic small atlas with a private fixture name.
scroll = atlas_sample


@pytest.mark.parametrize('language', ['ja', 'en', 'zh-CN', 'zh-TW'])
def test_scope_and_repeat(language):
    original = _psb(_scenario())
    cfg = nora.config(language)
    doc = nora.parse(original, cfg)
    first = nora.render(doc, {doc.units[-1].key: 'A new choice'}, cfg)
    reread = nora.parse(first, cfg)
    second = nora.render(reread, {doc.units[-2].key: 'Another line', doc.units[0].key: 'Changed'}, cfg)
    assert first != original != second != first
    for value in (first, second):
        nora_revision.verify('a.scn', original, value, language)
        with pytest.raises(FormatError):
            nora_revision.verify('a.scn', original, value, 'ja' if language != 'ja' else 'en')
    for target in ('speaker', 'command'):
        tree = _scenario()
        if target == 'speaker':
            tree['scenes'][0]['texts'][0][2][1][0] = 'Unauthorized'
        else:
            tree['scenes'][0]['lines'][0][1] = 'Unauthorized'
        with pytest.raises(FormatError):
            nora_revision.verify('a.scn', original, _psb(tree), language)


def test_allow_only_confirmed_ja_subset(monkeypatch):
    raw = _psb(_tree())
    monkeypatch.setattr(nora_single, '_STOCK', sha256(raw).hexdigest())
    monkeypatch.setattr(nora_matched, '_LAYOUT', nora_matched._shape(raw))
    monkeypatch.setattr(nora_revision, '_MATCHED', sha256(b's.scn').hexdigest())
    cfg = nora_matched.config()
    doc = nora_matched.parse(raw, cfg)
    first = nora_matched.render(doc, {doc.units[1].key: 'A'}, cfg)
    second = nora_matched.render(nora_matched.parse(first, cfg), {doc.units[-1].key: 'B'}, cfg)
    nora_revision.verify('s.scn', raw, second, 'ja')
    all_rows = nora_single.parse(raw, nora_single.config())
    bad = nora_single.render(all_rows, {all_rows.units[0].key: 'C'}, nora_single.config())
    for name, value, language in [('s.scn', bad, 'ja'), ('b.scn', first, 'ja'), ('s.scn', second, 'en')]:
        with pytest.raises(FormatError):
            nora_revision.verify(name, raw, value, language)


def test_new_atlas_writer_leaves_stock_policy_unchanged(scroll):
    codec, stock, doc = scroll
    first = doc.frames[0]
    edited = codec.encode(doc, {first.frame_id: _solid(first, b'\xff' * 4)}, stock)
    before = codec.decode(edited, stock)
    last = before.frames[-1]
    edits = {last.frame_id: _solid(last, b'\0\0\0\xff')}
    with pytest.raises(GameAssetError):
        codec.encode(before, edits, stock)
    local = nora_atlas.LOCAL_CONFIG
    second = codec.encode(codec.decode(edited, local), edits, local)
    nora_atlas.verify_edit(doc.raw, second)
    fresh = codec.decode(second, local)
    assert before.frames[0].png == fresh.frames[0].png != first.png
    assert fresh.frames[-1].png != last.png


def test_replay_limits_and_opt_in():
    assert not loc.reeditable(loc._NORA_UI, loc._NORA_UI.variant)
    assert not loc.reeditable(loc._NORA_GROUPS, loc._NORA_GROUPS.variant)
    assert not loc.reeditable(loc._NORA_SPEAKERS, loc._NORA_SPEAKERS.variant)
    for slot in loc.NORA_REVISIONS:
        assert loc.reeditable(slot, slot.variant)
        assert not loc.reeditable(slot, loc._NORA_UI.variant)
        assert loc.nora_limit(slot) <= 2 * 1024**3 - 96 * 1024**2
        assert loc.nora_limit(slot) - slot.size <= 1024**3


def test_plan_requires_all_pins_and_every_source(monkeypatch):
    rows = []
    for path, digest in host._NORA.items():
        data = path == 'data.xp3'
        variant = 'data-ui-local-en' if data else path[:-4]
        archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': f'plain-nora-{variant}-v1'})
        rule = (GameAssetRule('*.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', nora.config('en')))
                if data else GameAssetRule('*.png', 'image', CodecRef('vn_kirikiri:png', '1.0.0', {'format': 'png'})))
        source = GameSource(path, archive, (rule,), 'a'*64 if data else digest)
        pin = kiri_reopen.layout(path, source.rules)
        if data:
            monkeypatch.setitem(host._NORA_STORY_RULES, 'en', ('', pin))
            main = source
        else:
            monkeypatch.setitem(host._NORA_RULES, path, pin)
            rows.append(source)
    profile = _plan(kirikiri, [main, *rows], 'Example')
    assert profile.source_locales == ('en',)
    assert validate_plan(profile) == kirikiri.PLUGIN_IDS
    def narrow(source):
        return replace(source, rules=(replace(source.rules[0], pattern='specific.scn'),))

    for forged in ([main, *rows[:-1]], [main, *rows, rows[0]], [narrow(main), *rows],
                   [replace(main, sha256=host._NORA['data.xp3']), *rows], [main, *rows[:2], narrow(rows[2])],
                   [replace(main, archive=replace(main.archive, config={'variant': 'plain-nora-data-ui-local-ja-v1'})),
                    *rows]):
        with pytest.raises(GameAssetError):
            _plan(kirikiri, forged, 'Example')
