# SPDX-License-Identifier: GPL-3.0-only
"""Scan, validate and fail closed on synthetic, unprotected KAG archives."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError, encode_rgba_png
from scriptneko.vn_auto import kiri_kag
from scriptneko.vn_auto.scan import scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers


def sample(tmp_path, monkeypatch):
    script = '*start\r\n;comment\r\n\\\r\n今日は晴れ。[p]\r\n'.encode('cp932')
    raw = fixture([('story.ks', [(1, script)]),
                   ('cover.png', [(0, encode_rgba_png(2, 1, bytes(8)))]),
                   ('unrelated.bin', [(0, b'keep this')])])
    idx = XP3ArchiveCodec().inspect(BytesIO(raw), {'variant': CHAIN_VARIANT})
    archive = kiri_kag.Archive('data.xp3', 'ja', len(raw), idx.state.signature.hex(),
                               sha256(raw).hexdigest(), 1, 1)
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (archive,))
    (tmp_path / archive.path).write_bytes(raw)
    return raw, archive


def test_native_mixed_trial_with_transparent_image(tmp_path, monkeypatch):
    raw, a = sample(tmp_path, monkeypatch)
    result = scan(tmp_path, providers, target_locale='pl', source_locale='ja')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert result.profile.source_locales == ('ja',)
    assert result.public()['lines'] == result.public()['images'] == 1
    entry, = result.evidence
    assert entry['original_sha256'] == entry['noop_sha256'] == a.digest != entry['edited_sha256']
    assert entry['trials'] == 2 and (tmp_path / a.path).read_bytes() == raw
    source, = result.profile.sources
    with pytest.raises(GameAssetError):
        validate_plan(replace(result.profile, sources=(replace(source, sha256='0' * 64),)))
    assert not scan(tmp_path, providers, target_locale='pl', source_locale='en').profile


@pytest.mark.parametrize('bad', [
    {'size': 1}, {'digest': '0' * 64}, {'images': 2}, {'scripts': 2}, {'path': 'patch.xp3'},
])
def test_incomplete_or_unrecognized_archive_fails(tmp_path, monkeypatch, bad):
    _, a = sample(tmp_path, monkeypatch)
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (replace(a, **bad),))
    if 'digest' in bad:
        with pytest.raises(GameAssetError) as error:
            scan(tmp_path, providers, target_locale='tr', source_locale='ja')
        assert error.value.code == 'source_changed'
        return
    assert not scan(tmp_path, providers, target_locale='tr', source_locale='ja').profile


@pytest.mark.parametrize('extra', ['patch.xp3', 'story.KS', 'boot.tjs'])
def test_sibling_scripts_and_archives_are_ambiguous(tmp_path, monkeypatch, extra):
    raw, a = sample(tmp_path, monkeypatch)
    (tmp_path / extra).write_bytes(raw if extra.endswith('.xp3') else b'additional script')
    assert not scan(tmp_path, providers, target_locale='tr', source_locale='ja').profile
    assert (tmp_path / a.path).read_bytes() == raw
