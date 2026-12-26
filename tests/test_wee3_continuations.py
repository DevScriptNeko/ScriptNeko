# SPDX-License-Identifier: GPL-3.0-only
"""WEE3 authored names across exact line-internal controls. Synthetic text only."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import wee3_legacy_scenario as wee
from scriptneko.sdk import FormatError
from test_vn_auto_catalogue import providers
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.model import Binding
from scriptneko.vn_auto.probes import probe


def raw(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


SAMPLE = ('*first|\r\n【Mia/ミア】 "Go [tips id=5]either[endtips] way."\r\n'
          'A[se buf=2]B\r\n【Ann】"Only[wait time=5] this."\r\n【May】"Left[se buf=7] now."\r\nEnd')
SKELETON = ('*first|\r\n【Mia/ミア】 \0 [tips id=5]\0[endtips] \0\r\n'
            '\0[se buf=2]\0\r\n【Ann】\0[wait time=5] \0\r\n【May】\0[se buf=7] \0\r\n\0')
LEGACY = ('Mia', None, None, None, None, 'Ann', None, 'May', None, None)
EXPECTED = ('Mia', 'Mia', 'Mia', None, None, 'Ann', 'Ann', 'May', None, None)


@pytest.fixture
def pinned(monkeypatch):
    codec = wee.LegacyWee3Scenario()
    mask = sha256(SKELETON.encode('utf-16-le')).hexdigest()
    monkeypatch.setattr(wee, '_TURNS', {mask: (2, 4)})
    return codec


def roles(doc):
    return tuple(u.speaker for u in doc.units)


def test_pinned_turns_share_initial_speaker_and_keep_legacy_projection(pinned):
    old = pinned.parse(raw(SAMPLE), wee.CONFIG)
    new = pinned.parse(raw(SAMPLE), wee.CONTINUATIONS)
    assert roles(old) == LEGACY
    assert roles(new) == EXPECTED
    assert pinned.headers(old) == pinned.headers(new)
    assert tuple(replace(u, speaker=role) for u, role in zip(new.units, LEGACY, strict=True)) == old.units
    for doc, cfg in ((new, wee.CONTINUATIONS), (old, wee.CONFIG)):
        assert pinned.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw(SAMPLE)
    changes = {u.key: f'część {i}' for i, u in enumerate(new.units)}
    translated = pinned.render(new, changes, wee.CONTINUATIONS)
    assert translated == pinned.render(old, changes, wee.CONFIG)
    reread = wee.LegacyWee3Scenario().parse(translated, wee.CONTINUATIONS)
    assert roles(reread) == EXPECTED
    assert [u.source for u in reread.units] == list(changes.values())
    assert pinned.render(reread, {u.key: u.source for u in new.units}, wee.CONTINUATIONS) == raw(SAMPLE)
    assert pinned.headers(new) == pinned.headers(reread)
    assert roles(wee.LegacyWee3Scenario().parse(translated, wee.CONFIG)) == LEGACY


@pytest.mark.parametrize('before,after', [
    ('tips id=5', 'tips id=6'), ('*first|', '*next|'), ('【Mia/ミア】', '【Mia/別】'),
    ('wait time=5', 'wait time=4'), ('【May】', '【Ann】'), ('[se buf=2]', '[se buf=1]'),
    ('\r\n', '\n'), ('[endtips] ', '[endtips]  '), ('【Mia/ミア】 ', '【Mia/ミア】  '),
])
def test_changed_layout_cannot_inherit_speakers(pinned, before, after):
    raw_bytes = raw(SAMPLE.replace(before, after))
    assert roles(pinned.parse(raw_bytes, wee.CONTINUATIONS)) == roles(pinned.parse(raw_bytes, wee.CONFIG))


def test_unqualified_and_tampered_sources(pinned):
    assert roles(pinned.parse(raw(SAMPLE)[2:], wee.CONTINUATIONS)) == LEGACY
    new = pinned.parse(raw(SAMPLE), wee.CONTINUATIONS)
    old = pinned.parse(raw(SAMPLE), wee.CONFIG)
    for invalid in (old, replace(new, units=new.units[::-1]), replace(new, state=None)):
        with pytest.raises(FormatError):
            pinned.render(invalid, {}, wee.CONTINUATIONS)
    for target in ('【Other】word', 'leading ', 'x\r\nnew', '', 'word】'):
        with pytest.raises(FormatError):
            pinned.render(new, {new.units[1].key: target}, wee.CONTINUATIONS)


def test_registered_writer_and_probe_keep_continuations(pinned):
    assets, formats = providers(kirikiri.PLUGIN_IDS)
    binding = Binding('dialogue', wee.ID, wee.CONTINUATIONS)
    check = probe(binding, raw(SAMPLE), assets, formats, 'Nowy tekst')
    assert check.speaker_lines == 6 and check.lines == 10
    check.verify(check.modified)
    assert roles(pinned.parse(check.modified, wee.CONTINUATIONS)) == EXPECTED


def test_stock_only_footprint():
    assert len(wee._TURNS) == 22
    assert sum(len(lines) for lines in wee._TURNS.values()) == 46
    assert all(tuple(sorted(set(lines))) == lines for lines in wee._TURNS.values())
