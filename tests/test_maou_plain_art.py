# SPDX-License-Identifier: GPL-3.0-only
"""Only allowlisted ordinary graphics from a recognized stock archive."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import locale_xp3 as loc
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto.scan import scan
from test_vn_auto_catalogue import providers
from test_vn_auto_locale_xp3 import NEW_PNG, PNG, native
from tools.xp3_plain_art import run


@pytest.fixture
def stock(monkeypatch, tmp_path):
    base, raw, notice = native('base', [('name.png', PNG), ('other.png', PNG),
                                        ('test.ks', b'opaque')])
    slot = replace(base, title='maou', locale='data')
    monkeypatch.setattr(loc, '_ART', (slot,))
    monkeypatch.setattr(loc, '_ART_NAMES', {'data': frozenset({sha256(b'name.png').hexdigest()})})
    monkeypatch.setattr(loc, 'VARIANTS', {**loc.VARIANTS, slot.variant: slot})
    monkeypatch.setattr(loc, 'NOTICE', notice)
    source = tmp_path / 'game' / 'data.xp3'
    source.parent.mkdir()
    source.write_bytes(raw)
    return source, raw


def test_graphics_noop_edit_and_no_dialogue_plan(stock, tmp_path):
    source, raw = stock
    views = tmp_path / 'views'
    assert run(source, views)['views'] == 1
    view, = views.iterdir()
    assert view.suffix == '.png' and view.name != 'name.png'
    assert run(source, tmp_path / 'same', views)['changed'] == 0
    assert (tmp_path / 'same' / source.name).read_bytes() == raw
    view.write_bytes(NEW_PNG)
    result = run(source, tmp_path / 'edited', views)
    assert result['changed'] == 1 and result['retained'] == 3 and result['verified']
    assert source.read_bytes() == raw
    assert not scan(source.parent, providers, target_locale='pl').profile


@pytest.mark.parametrize('bad', ['outside', 'unexpected', 'modified', 'invalid', 'existing'])
def test_reject_foreign_edits_and_in_place_writes(bad, stock, tmp_path):
    source, raw = stock
    views = tmp_path / 'views'
    run(source, views)
    view, = views.iterdir()
    output = tmp_path / 'rebuilt'
    if bad == 'outside':
        output = source.parent / 'output'
    elif bad == 'unexpected':
        (views / 'other.png').write_bytes(NEW_PNG)
    elif bad == 'modified':
        source.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    elif bad == 'invalid':
        view.write_bytes(b'not a PNG')
    else:
        output = views
    before = source.read_bytes()
    with pytest.raises((ValueError, GameAssetError)):
        run(source, output, views)
    assert source.read_bytes() == before and not (output / source.name).exists()
