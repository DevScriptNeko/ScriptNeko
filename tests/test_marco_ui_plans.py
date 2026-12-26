# SPDX-License-Identifier: GPL-3.0-only
"""Separate legacy and UI projections, including valid Japanese dialogue."""
from dataclasses import replace

import pytest

from plugins.vn_kirikiri import locale_xp3, marco, marco_ui
from scriptneko.game_assets.contracts import CodecRef, GameAssetError, GameAssetRule, GameSource
from scriptneko.vn_auto import kiri_locales


def _source(variant, rule):
    slot = locale_xp3.VARIANTS[variant]
    return GameSource(slot.path, CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': variant}), (rule,), slot.digest)


def test_cursor_projection_cannot_leak_into_legacy_plans():
    text = CodecRef('vn_kirikiri:kag', '1.0.0', marco.config('ja'))
    cursor = CodecRef('vn_kirikiri:seven-days-psd-layer-rgba', '1.0.0', marco_ui.CURSOR)
    raster = CodecRef('vn_kirikiri:png', '1.0.0', {'format': 'png'})
    story = _source('plain-marco-patch-v1', GameAssetRule('*.scn', 'dialogue', text))
    legacy = _source('plain-marco-data-v1', GameAssetRule('*.png', 'image', raster))
    updated = _source('plain-marco-data-ui-v1', GameAssetRule('*.cur', 'image', cursor))
    assert kiri_locales.localized_language([story, legacy]) == 'ja'
    assert kiri_locales.localized_language([story, updated]) == 'ja'
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([story, replace(legacy, rules=updated.rules)])
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([story, replace(updated, sha256='0' * 64)])
    with pytest.raises(GameAssetError):
        kiri_locales.localized_language([story, replace(updated, name='fgimage.xp3')])
