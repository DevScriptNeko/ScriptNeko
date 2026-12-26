# SPDX-License-Identifier: GPL-3.0-only
"""Artificial explicit multi-voice labels. No release data."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import nora, nora_labels, nora_revision, psb_plain
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales as host, kiri_reopen, kirikiri
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_marco_plain import _psb
from test_nora_plain import _scenario


@pytest.fixture
def labelled(monkeypatch):
    example = _scenario()
    row = example['scenes'][0]['texts'][0]
    row[1] = '空＆風'
    row[3].append({'name': '風', 'voice': 'resource02'})
    for cell, label in zip(row[2], [row[1], 'Sky & Wind', '天&风', '天&風'], strict=True):
        cell[0] = label
    name = example['name']
    fingerprint = nora_labels._identity(name, 0, 0, row)
    monkeypatch.setattr(nora_labels, '_PINS',
                        {sha256(name.encode()).hexdigest(): ((0, 0, fingerprint, (0, 1, 2, 3)),)})
    return example


@pytest.mark.parametrize('language', nora._LOCALES)
def test_display_label_is_single_readonly_field(labelled, language):
    original = _psb(labelled)
    expected = labelled['scenes'][0]['texts'][0][2][nora._LOCALES.index(language)][0]
    cfg, old = nora_labels.config(language), nora.config(language)
    codec = KagScenario()
    doc = codec.parse(original, cfg)
    ordinary = codec.parse(original, old)
    assert ordinary.units[0].speaker is None and doc.units[0].speaker == expected
    assert [replace(u, speaker=None) for u in doc.units] == [replace(u, speaker=None) for u in ordinary.units]
    assert doc.units[-1].speaker is None
    assert codec.render(doc, {u.key: u.source for u in doc.units}, cfg) == original
    first = codec.render(doc, {doc.units[0].key: 'Initial'}, cfg)
    second = codec.render(codec.parse(first, cfg), {doc.units[0].key: 'Next'}, cfg)
    assert codec.parse(second, cfg).units[0] == replace(doc.units[0], source='Next')
    original_row = labelled['scenes'][0]['texts'][0]
    changed_row = psb_plain.parse(second).root['scenes'][0]['texts'][0]
    assert changed_row[:2] == original_row[:2] and changed_row[3:] == original_row[3:]
    assert [v[0] for v in changed_row[2]] == [v[0] for v in original_row[2]]
    nora_revision.verify('demo.scn', original, second, language)
    with pytest.raises(FormatError):
        codec.render(ordinary, {}, cfg)
    with pytest.raises(FormatError):
        codec.render(doc, {'actor': 'Wrong'}, cfg)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: 'Wrong & command'}, cfg)
    with pytest.raises(FormatError):
        codec.render(replace(doc, units=(replace(doc.units[0], speaker='Wrong'), *doc.units[1:])), {}, cfg)


@pytest.mark.parametrize('change', ['actor', 'mirror', 'label', 'voice', 'lane', 'name', 'position', 'other'])
def test_all_immutable_fields_are_checked(labelled, change):
    raw = _psb(labelled)
    row = labelled['scenes'][0]['texts'][0]
    if change == 'actor':
        row[0] = '風'
    if change == 'mirror':
        row[1] = None
    if change == 'label':
        row[2][1][0] = 'A & B'
    if change == 'voice':
        row[3].reverse()
    if change == 'lane':
        row[4] = 3
    if change == 'name':
        labelled['name'] += '2'
    if change == 'position':
        labelled['scenes'][0]['texts'].reverse()
    if change == 'other':
        row[2][3][0] = 'Different'
    forged = _psb(labelled)
    with pytest.raises(FormatError):
        nora_labels.parse(forged, nora_labels.config('en'))
    with pytest.raises(FormatError):
        nora_revision.verify('demo.scn', raw, forged, 'en')


@pytest.mark.parametrize('config', [None, {}, {'locale': 'ja'}, {'variant': 'nora-labels-v1'},
                                    {'variant': 'nora-labels-v1', 'locale': 'fr'}, nora.config('en'),
                                    dict(nora_labels.config('en'), allow_names=True)])
def test_config_refuses_other_branches(config):
    with pytest.raises(FormatError):
        nora_labels.validate_config(config)


def test_scanner_binding_requires_exact_name_and_origin(monkeypatch):
    name = 'x.scn'
    key = sha256(name.encode()).hexdigest()
    monkeypatch.setattr(kirikiri, '_NORA_LABELS', {key: ('en',)})
    base = loc._NORA_UI
    local = replace(base, locale='data-ui-local-en', digest='e' * 64, revision_of=base.digest)

    def bind(slot, language='en', path=name):
        return kirikiri.binding(base.path, path, b'irrelevant', frozenset(),
                                slot=slot, settings=nora.config(language)).config

    assert bind(base) == bind(local) == nora_labels.config('en')
    assert bind(base, 'ja') == nora.config('ja')
    assert bind(local, path='other.scn') == nora.config('en')
    assert bind(replace(local, revision_of='a' * 64)) == nora.config('en')
    assert bind(replace(base, digest='b' * 64)) == nora.config('en')


@pytest.mark.parametrize('edited', [False, True])
def test_new_plans_require_all_exact_rules_without_replacing_legacy(monkeypatch, edited):
    lang = 'en'
    others = []
    for path, digest in host._NORA.items():
        data = path == 'data.xp3'
        variant = ('data-ui-local-en' if edited else 'data-ui') if data else path[:-4]
        archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': f'plain-nora-{variant}-v1'})
        rule = (GameAssetRule('example.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', nora_labels.config(lang)))
                if data else GameAssetRule('*.png', 'image', CodecRef('vn_kirikiri:png', '1.0.0', {'format': 'png'})))
        source = GameSource(path, archive, (rule,), 'a'*64 if data and edited else digest)
        layout = kiri_reopen.layout(path, source.rules)
        if data:
            story = source
            pins = ('', layout) if edited else (layout, '')
            monkeypatch.setitem(host._NORA_LABEL_RULES, lang, pins)
        else:
            monkeypatch.setitem(host._NORA_RULES, path, layout)
            others.append(source)
    profile = _plan(kirikiri, [story, *others], 'Example')
    assert profile.source_locales == ('en',)
    assert validate_plan(profile) == kirikiri.PLUGIN_IDS
    for wrong in ([story, *others[:-1]], [story, *others, others[0]],
                  [replace(story, rules=(replace(story.rules[0], pattern='*.scn'),)), *others],
                  [replace(story, sha256='e'*64 if not edited else host._NORA[story.name]), *others]):
        with pytest.raises(GameAssetError):
            _plan(kirikiri, wrong, 'Example')
