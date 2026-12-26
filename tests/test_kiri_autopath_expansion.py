# SPDX-License-Identifier: GPL-3.0-only
"""Regression checks for the two localized asset tables, without game assets."""
from dataclasses import replace
from hashlib import sha256

import pytest

from plugins.vn_kirikiri.locale_xp3 import SLOTS
from scriptneko.vn_auto import kiri_autopath


@pytest.mark.parametrize('title,locale,total,examples', [
    ('morgana', 'fr', 10, ('bgimage/saveload_back_load.png',)),
    ('morgana', 'it', 10, ('bgimage/saveload_back_save.png',)),
    ('morgana', 'pt-BR', 3, ('bgimage/saveload_back_save.png',)),
    ('morgana', 'ru', 2, ('bgimage/選択肢.png',)),
    ('morgana', 'zh-CN', 2, ('bgimage/produce.png',)),
    ('requiem', 'fr', 14, ('image/qmenu_exec01.png', 'image/nobutton.png')),
    ('requiem', 'zh-CN', 67, ('image/phena_anime.png', 'image/saveload_page11fon.png',
                               'image/rain_0_3.png', 'image/slider_tab01.png', 'image/reclose.png')),
])
def test_reviewed_pairs_and_boundaries(title, locale, total, examples):
    base, = (s for s in SLOTS if s.title == title and s.locale == 'base')
    local, = (s for s in SLOTS if s.title == title and s.locale == locale)
    approved = kiri_autopath._IMAGES[base.digest, local.digest]
    assert len(approved) == total
    assert {sha256(n.encode()).hexdigest() for n in examples} <= approved
    rejected = ('image/saveload_page00f.png', 'image/saveload_page12fon.png', 'image/rain_0_4.png',
                'others/phena_anime.asd', 'image/sakura3.png', 'image/sword_attack02.jpg',
                'bgimage/ending1.png')
    assert all(sha256(n.encode()).hexdigest() not in approved for n in rejected)
    if locale != 'zh-CN' or title != 'requiem':
        assert sha256(b'image/phena_anime.png').hexdigest() not in approved
        assert sha256(b'image/reclose.png').hexdigest() not in approved


def test_requiem_conflicts_keep_language_only_and_fail_closed():
    base, = (s for s in SLOTS if s.title == 'requiem' and s.locale == 'base')
    local, = (s for s in SLOTS if s.title == 'requiem' and s.locale == 'fr')
    reviewed = frozenset({
        'bgimage/saveload_back_load.png', 'bgimage/saveload_back_save.png',
        'image/saveload_lock.png', 'image/saveload_lock2.png', 'image/saveload_menu00f.png',
        'image/nobutton.png', 'image/yesbutton.png',
        *(f'image/qmenu_exec{i:02}.png' for i in range(1, 8)),
    })
    slots = {base.path: base, local.path: local}
    paths = [base.path, local.path, 'fonts/game.ttf']
    conflicts = reviewed | {'image/qmenu_exec09.png', 'image/phena_anime.png'}
    select = kiri_autopath.localized_images
    assert select(slots, paths, conflicts) == (local.path, reviewed)
    for name in reviewed:
        assert select(slots, paths, conflicts - {name}) is None
    for extra in ('patch.xp3', 'patch_fr.xp3', 'common/a', 'data_fr/any', 'qmenu_exec01.png'):
        assert select(slots, paths + [extra], conflicts) is None
    for name, slot in slots.items():
        modified = {**slots, name: replace(slot, digest='changed')}
        assert select(modified, paths, conflicts) is None


def test_requiem_zh_history_close_button_needs_both_verified_archives(monkeypatch):
    base, = (s for s in SLOTS if s.title == 'requiem' and s.locale == 'base')
    local, = (s for s in SLOTS if s.title == 'requiem' and s.locale == 'zh-CN')
    slots = {base.path: base, local.path: local}
    name = 'image/reclose.png'
    lone = frozenset({sha256(name.encode()).hexdigest()})
    assert lone < kiri_autopath._IMAGES[base.digest, local.digest]
    select = kiri_autopath.localized_images
    assert select(slots, list(slots), {name}) is None
    monkeypatch.setattr(kiri_autopath, '_IMAGES', {(base.digest, local.digest): lone})
    other = {'image/reclose.jpg', 'image/sakura3.png', 'image/novelto2.jpg', 'image/mutebutton2.png'}
    conflicts = other | {name}
    assert select(slots, list(slots), conflicts) == (local.path, {name})
    assert select(slots, list(slots), other) is None
    for extra in ('Override2.tjs', 'data_zh/image/reclose.png', 'patch_zh.xp3', 'reclose.png'):
        assert select(slots, [*slots, extra], conflicts) is None
    for path, slot in slots.items():
        modified = {**slots, path: replace(slot, digest='changed')}
        assert select(modified, list(slots), conflicts) is None
