# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic source nameplates, independent of distributed assets."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import hashihime as h, hashihime_names as names, locale_xp3 as loc
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import FormatError, GameAssetError
from scriptneko.vn_auto import kiri_locales, kirikiri
from scriptneko.vn_auto.scan import _plan, validate_plan
from test_hashihime_plain import CFG, PAGE, story


@pytest.fixture
def sample(monkeypatch):
    header = '[名前 n = "Alice"]'
    source = (f'{header}\r\nHello{PAGE}\r\n{header}{header}\r\nHi{PAGE}\r\n'
              f'[名前 n="Bob"]\r\nHello{PAGE}\r\n[名前 n="？"]\r\nHi{PAGE}\r\n'
              f';{header}\r\n[名前 n="sprite_12"]\r\nHi{PAGE}\r\n')
    raw = story(source)
    _, labels, spans = names._collect(raw)
    assert labels == ('Alice', 'Bob') and len(spans) == 4
    pin = names._pin(labels, spans)
    monkeypatch.setattr(names, '_PINS', frozenset((pin,)))
    return raw, names.source_config(raw)


def test_pinned_names_keep_source_identity(sample):
    raw, settings = sample
    codec = KagScenario()
    initial = codec.parse(raw, settings)
    legacy = codec.parse(raw, CFG)
    assert initial.units[:-2] == legacy.units
    assert [u.speaker for u in initial.units] == ['Alice', 'Alice', 'Bob', None, None, None, None]
    assert codec.render(initial, {u.key: u.source for u in initial.units}, settings) == raw
    changes = {initial.units[0].key: 'Nowa kwestia', 'nameplate-1': 'Karolina', 'nameplate-2': 'Żółć'}
    output = codec.render(initial, changes, settings)
    expected = raw.decode('utf-16-le').replace('Alice', 'Karolina', 3).replace('Bob', 'Żółć')
    assert output == expected.replace('Hello', 'Nowa kwestia', 1).encode('utf-16-le')
    fresh = KagScenario().parse(output, settings)
    assert fresh.units == tuple(replace(u, source=changes.get(u.key, u.source)) for u in initial.units)
    assert codec.render(fresh, {u.key: u.source for u in initial.units}, settings) == raw
    with pytest.raises(FormatError):
        names.source_config(output)
    with pytest.raises(FormatError):
        codec.render(legacy, changes, settings)
    with pytest.raises(FormatError):
        codec.render(initial, changes, CFG)


@pytest.mark.parametrize('bad', [
    'Bob', '？', '', 'A"b', '@name', ';comment', 'A\nB', '[jump]', '&a', '%n', 'x-y ',
    'T' * 97, 'a_b', 'a\\b', 'X$' + '{n}', '\u202eName', 'a\u0000b',
])
def test_nameplate_rejects_reserved_or_ambiguous_values(sample, bad):
    raw, settings = sample
    doc = h.parse(raw, settings)
    with pytest.raises(FormatError):
        h.render(doc, {'nameplate-1': bad}, settings)
    with pytest.raises(FormatError):
        h.render(doc, {'nameplate-1': 'Shared', 'nameplate-2': 'Shared'}, settings)


def test_original_speaker_cannot_be_substituted(sample):
    raw, settings = sample
    pin, *labels = settings['speakers']
    for config in (dict(settings, speakers=(pin, *reversed(labels))), dict(settings, speakers=()),
                   dict(settings, speakers=('0' * 64, *labels)), dict(settings, dialect=h.LABELS)):
        with pytest.raises(FormatError):
            h.parse(raw, config)
    for altered in (raw.decode('utf-16-le').replace('Alice', 'New', 1),
                    raw.decode('utf-16-le').replace('Alice', 'Bob'),
                    raw.decode('utf-16-le').replace('Alice', 'Tmp').replace('Bob', 'Alice').replace('Tmp', 'Bob'),
                    raw.decode('utf-16-le').replace('Hi', '\nHi', 1)):
        with pytest.raises(FormatError):
            h.parse(altered.encode('utf-16-le'), settings)


@pytest.mark.parametrize('locale', ['en', 'zh-CN', 'zh-TW'])
def test_project_pins_locale_paths_and_source_tables(monkeypatch, sample, locale):
    _, settings = sample
    slot, = [s for s in loc._HASHIHIME_NAMES if s.locale == locale + '-names']
    archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': slot.variant})
    fields = CodecRef('vn_kirikiri:kag', '1.0.0', settings)
    labels = CodecRef('vn_kirikiri:kag', '1.0.0', h._CONFIG_LABELS)
    paths = [f'scenario/{i}.ks' for i in range(36)]
    refs = ['\0'.join((name, *settings['speakers'])) for name in paths]
    digest = sha256('\0'.join(sorted(refs)).encode()).hexdigest()
    monkeypatch.setitem(kiri_locales._HASHIHIME_NAMES, locale, digest)
    rules = tuple(GameAssetRule(name, 'dialogue', fields) for name in paths)
    menu = ('scenario/save.ks', *sorted(h.hashihime_labels.TJS | h.hashihime_ui.TJS))
    rules += tuple(GameAssetRule(name, 'dialogue', labels) for name in menu)
    source = GameSource(slot.path, archive, rules, slot.digest)
    assert all(loc.projected(name, slot) and kirikiri.member_candidate(slot.path, name, slot=slot) for name in menu)
    assert kiri_locales.localized_language([source]) == locale
    plan = _plan(kirikiri, [source], slot.title)
    assert validate_plan(plan) == ('vn_kirikiri',)
    for suffix in ('-labels', '-ui', ''):
        old = slot.variant.replace('-names-v1', suffix + '-v1')
        with pytest.raises(GameAssetError):
            _plan(kirikiri, [replace(source, archive=replace(archive, config={'variant': old}))], slot.title)
    bad = replace(fields, config=dict(settings, speakers=(settings['speakers'][0], 'Other', 'Bob')))
    for rule in (replace(rules[0], codec=bad), replace(rules[0], pattern='scenario/special.ks')):
        with pytest.raises(GameAssetError):
            _plan(kirikiri, [replace(source, rules=(rule, *rules[1:]))], slot.title)
