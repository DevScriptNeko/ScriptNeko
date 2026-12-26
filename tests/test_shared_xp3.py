# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from types import SimpleNamespace

import pytest
from plugins.vn_kirikiri import locale_xp3, marco_shared, pimg_layers
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from test_marco_pimg import _sample


def _change():
    raw = _sample()
    group, = marco_shared.groups(raw)
    pixels = bytes([3, 5, 15, 245]) * 128
    return raw, marco_shared.rewrite(raw, {group: pixels})


@pytest.mark.parametrize('name', ['data', 'patch', 'others'])
def test_dispatch_segregates_manual_shared_only_from_stock(name):
    key = f'plain-marco-{name}-v1'
    stock = locale_xp3.VARIANTS[key]
    explicit = locale_xp3.VARIANTS[f'plain-marco-{name}-shared-v1']
    assert explicit == replace(stock, locale=name + '-shared', stories=0)
    assert explicit not in XP3ArchiveCodec.locale_inventory()
    for extension in ('png', 'jpg', 'cur', 'scn', 'tlg', 'ks', 'wmv'):
        assert not locale_xp3.projected('demo.' + extension, explicit)
    raw, output = _change()
    fake = SimpleNamespace(_decoded_blocks=lambda *a: (raw,))
    record = SimpleNamespace(name='sample.pimg')
    locale_xp3.verify_edit(fake, None, None, record, output, explicit)
    for wrong in (stock, replace(explicit, digest='f' * 64)):
        with pytest.raises(GameAssetError):
            locale_xp3.verify_edit(fake, None, None, record, output, wrong)


def test_refuse_independent_or_mixed_changes_in_shared_variant():
    raw, output = _change()
    for candidate in (raw, output):
        altered = pimg_layers.rewrite(candidate, {0: bytes([1, 2, 3, 4]) * 128})
        with pytest.raises(GameAssetError):
            marco_shared.verify_edit(raw, altered)
    with pytest.raises(GameAssetError):
        marco_shared.verify_edit(raw, raw)
    with pytest.raises(GameAssetError):
        marco_shared.verify_edit(raw, output.replace(b'synthetic', b'unchanged'))


def test_new_variant_does_not_authorize_other_titles_or_slots():
    for key in ('plain-marco-bgimage-shared-v1', 'plain-nora-patch-shared-v1'):
        with pytest.raises(GameAssetError):
            XP3ArchiveCodec.validate_config({'variant': key})
