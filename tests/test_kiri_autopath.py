# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri.locale_xp3 import Slot
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_autopath as route, kiri_kag


def test_only_selected_language_keeps_the_literal_image(monkeypatch):
    base = Slot('morgana', 'base', 'data.xp3', 9, 2, 0, 'a', 'base')
    local = Slot('morgana', 'fr', 'data_fr.xp3', 7, 2, 1, 'b', 'fr')
    a = 'image/title.png'
    names = {a, 'image/anime.png', 'image/another.png'}
    monkeypatch.setattr(route, '_IMAGES', {('base', 'fr'): {sha256(a.encode()).hexdigest()}})
    slots = {base.path: base, local.path: local}
    paths = [*slots, 'Wallpapers/winter.jpg']
    assert route.localized_images(slots, paths, names) == (local.path, {a})
    assert not route.localized_images(slots, paths, names - {a})
    for key in slots:
        changed = {**slots, key: replace(slots[key], digest='other')}
        assert not route.localized_images(changed, paths, names)
    for extra in ('common/image.abc', 'patch/override.bin', 'data_fr/a.file', 'image/title.png',
                  'data/other', 'title.png', 'title.asd', 'boot.tjs', 'Wallpapers/sub/title.jpg'):
        assert not route.localized_images(slots, [*paths, extra], names)
    assert not route.localized_images({local.path: local}, paths, names)
    assert not route.localized_images(None, paths, names)


def test_reviewed_marked_kag_cannot_fall_back_to_another_writer():
    archive = SimpleNamespace(config={'variant': 'plain-natsusemi-ja-v1'})
    rule = SimpleNamespace(codec=SimpleNamespace(config={}))
    with pytest.raises(GameAssetError) as error:
        kiri_kag.language([SimpleNamespace(archive=archive, rules=[rule])])
    assert error.value.code == 'lineage'
