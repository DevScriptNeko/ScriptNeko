# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace

import pytest
from plugins.vn_kirikiri import marco_shared, pimg_layers
from scriptneko.sdk import GameAssetError
from test_marco_pimg import _sample


def test_one_confirmed_physical_change_reaches_all_aliases():
    raw = _sample()
    group, = marco_shared.groups(raw)
    assert (group.slot, group.owner, group.aliases) == (1, 1, (4,))
    before = marco_shared.read(raw, group)
    assert marco_shared.rewrite(raw, {}) == raw
    assert marco_shared.rewrite(raw, {group: before.pixels}) == raw
    pixels = bytes([50, 25, 16, 200]) * (before.width * before.height)
    out = marco_shared.rewrite(raw, {group: pixels})
    fresh, = marco_shared.groups(out)
    assert fresh == replace(group, source_sha256=fresh.source_sha256)
    assert fresh.source_sha256 != group.source_sha256
    assert marco_shared.read(out, fresh).pixels == pixels
    with pytest.raises(GameAssetError):
        marco_shared.read(out, group)
    with pytest.raises(GameAssetError):
        pimg_layers.rewrite(raw, {group.slot: pixels})
    with pytest.raises(GameAssetError):
        pimg_layers.verify_edit(raw, out)


@pytest.mark.parametrize('bad', [
    {'aliases': ()}, {'aliases': (4, 5)}, {'aliases': (3,)}, {'aliases': (4, 4)},
    {'owner': 4}, {'slot': 0}, {'slot': True}, {'owner': True}, {'source_sha256': ''},
])
def test_unconfirmed_or_stale_groups_rejected(bad):
    raw = _sample()
    group, = marco_shared.groups(raw)
    with pytest.raises(GameAssetError):
        marco_shared.rewrite(raw, {replace(group, **bad): bytes(512)})


def test_unknown_dimensions_and_zero_bounds_rejected():
    raw = _sample()
    group, = marco_shared.groups(raw)
    with pytest.raises(GameAssetError):
        marco_shared.rewrite(raw, {group: b''})
    with pytest.raises(GameAssetError):
        marco_shared.read(raw, replace(group, slot=3))
    with pytest.raises(GameAssetError):
        marco_shared.groups(_sample(broken_alias=True))
