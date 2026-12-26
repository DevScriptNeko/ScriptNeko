# SPDX-License-Identifier: GPL-3.0-only
"""NFC-equivalent display names may not collapse distinct stock aliases."""
from dataclasses import replace
from unicodedata import normalize

import pytest

from plugins.vn_kirikiri import hashihime_names as names
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from test_hashihime_plain import PAGE, story


@pytest.fixture
def scenario(monkeypatch):
    header = '[名前 n = "Étoile"]'
    source = (f'{header}\r\nHello{PAGE}\r\n{header}\r\nAgain{PAGE}\r\n'
              f'[名前 n="Rain"]\r\nHello{PAGE}\r\n')
    raw = story(source)
    _, labels, spans = names._collect(raw)
    pin = names._pin(labels, spans)
    monkeypatch.setattr(names, '_PINS', frozenset((pin,)))
    return raw, names.source_config(raw)


@pytest.mark.parametrize('first,second', [
    ('Écho', 'E\u0301cho'),
    ('Żaneta', 'Z\u0307aneta'),
    ('Ądam', 'A\u0328dam'),
    ('ピノ', 'ヒ\u309aノ'),
])
def test_normalized_name_collision_on_read_and_write(scenario, first, second):
    raw, settings = scenario
    codec = KagScenario()
    initial = codec.parse(raw, settings)
    assert first != second and normalize('NFC', first) == normalize('NFC', second)
    with pytest.raises(FormatError):
        codec.render(initial, {'nameplate-1': first, 'nameplate-2': second}, settings)
    text = raw[2:].decode('utf-16-le').replace('Étoile', first).replace('Rain', second)
    with pytest.raises(FormatError):
        codec.parse(story(text), settings)


def test_cannot_reuse_different_source_caption_with_decomposed_acute(scenario):
    raw, settings = scenario
    codec = KagScenario()
    initial = codec.parse(raw, settings)
    with pytest.raises(FormatError):
        codec.render(initial, {'nameplate-1': 'Moon', 'nameplate-2': 'E\u0301toile'}, settings)
    text = raw[2:].decode('utf-16-le').replace('Étoile', 'Moon').replace('Rain', 'E\u0301toile')
    with pytest.raises(FormatError):
        codec.parse(story(text), settings)


def test_noncolliding_decomposed_text_keeps_exact_codepoints(scenario):
    raw, settings = scenario
    codec = KagScenario()
    initial = codec.parse(raw, settings)
    edits = {'nameplate-1': 'E\u0301toile', 'nameplate-2': 'A\u0328dam', initial.units[0].key: 'Good day'}
    actual = codec.render(initial, edits, settings)
    text = raw[2:].decode('utf-16-le').replace('Étoile', 'E\u0301toile').replace('Rain', 'A\u0328dam')
    assert actual == story(text.replace('Hello', 'Good day', 1))
    fresh = codec.parse(actual, settings)
    assert fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in initial.units)
    assert codec.render(fresh, {u.key: u.source for u in initial.units}, settings) == raw
