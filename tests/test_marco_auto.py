# SPDX-License-Identifier: GPL-3.0-only
"""Automatic Japanese selection uses the reviewed source only."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import pytest

from plugins.vn_kirikiri import marco, marco_ruby
from scriptneko.game_assets.contracts import CodecRef, GameAssetError, GameAssetRule, GameSource
from scriptneko.vn_auto import kiri_locales, kirikiri, probes
from test_marco_plain import _psb, _ruby


def test_specialization_requires_exact_edition_and_ja(monkeypatch):
    raw = _psb(_ruby())
    slot = SimpleNamespace(stories=1, title='marco', path='patch.xp3')

    def variant(locale='ja', data=raw):
        return kirikiri.binding(slot.path, 'synthetic.scn', data, frozenset(),
                                slot=slot, settings=marco.config(locale)).config

    assert variant() == marco.config('ja')
    previous = sha256(raw).digest()

    def digest(data):
        if sha256(data).digest() == previous:
            return SimpleNamespace(hexdigest=lambda: marco_ruby._STOCK_PATCH_SCN)
        return sha256(data)

    monkeypatch.setattr(kirikiri, 'sha256', digest)
    assert variant() == marco_ruby.config('ja')
    assert variant(data=raw + b'\0') == marco.config('ja')
    assert variant('en') == marco.config('en')
    slot.path = 'data.xp3'
    assert variant() == marco.config('ja')
    assert probes._counts(marco.parse(raw, marco.config('ja'))) == probes._counts(
        marco_ruby.parse(raw, marco_ruby.config()))


def test_old_and_new_plans_and_rejected_ruby_placements(monkeypatch):
    digest = '3cf50ece573b5d81b8c2ed06afb5c63b1aa4a1877de8f19e291ec42447bb89e4'

    def stub(data):
        if data == b'test.scn':
            return SimpleNamespace(hexdigest=lambda: digest)
        return sha256(data)

    monkeypatch.setattr(kiri_locales, 'sha256', stub)
    archive = CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': 'plain-marco-patch-v1'})
    old = GameAssetRule('*.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', marco.config('ja')))
    ruby = GameAssetRule('test.scn', 'dialogue', CodecRef('vn_kirikiri:kag', '1.0.0', marco_ruby.config()))
    source = GameSource('patch.xp3', archive, (old,), kiri_locales._MARCO['patch.xp3'])
    assert kiri_locales.localized_language([source]) == 'ja'
    normal = replace(old, excludes=('test.scn',))
    assert kiri_locales.localized_language([replace(source, rules=(normal, ruby))]) == 'ja'
    for invalid in (
        replace(ruby, pattern='*.scn'),
        replace(ruby, pattern='different.scn'),
        replace(ruby, excludes=('different.scn',)),
        replace(ruby, codec=replace(ruby.codec, config=dict(marco_ruby.config(), locale='en'))),
    ):
        with pytest.raises(GameAssetError):
            kiri_locales.localized_language([replace(source, rules=(normal, invalid))])
