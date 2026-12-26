# SPDX-License-Identifier: GPL-3.0-only
"""Two ordinary, independent XP3s inside a dedicated project input directory."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.game_assets.contracts import profile_from_dict, profile_to_dict
from scriptneko.game_assets.workspace import _binding
from scriptneko.sdk import GameAssetError, encode_rgba_png
from scriptneko.vn_auto import kiri_kag
from scriptneko.vn_auto.scan import scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers
from tools import prepare_kag_archive as prep


def _image(n):
    return encode_rgba_png(2, 1, bytes([n, 2, 3, 255, 4, 5, 6, 255]))


def _archive(name, language, files, count, pair):
    blob = fixture([(n, [(1, raw)]) for n, raw in files])
    index = XP3ArchiveCodec().inspect(BytesIO(blob), {'variant': CHAIN_VARIANT})
    record = kiri_kag.Archive(name, language, len(blob), index.state.signature.hex(),
                              sha256(blob).hexdigest(), 1, count, pair=pair)
    return blob, record, index


@pytest.fixture()
def pair(tmp_path, monkeypatch):
    folder = tmp_path / 'project'
    folder.mkdir()
    raw, a, index = _archive('data.xp3', 'ja', [
        ('scenario/scene.ks', '*label\r\n元の台詞。[p]\r\n'.encode('cp932')),
        ('art/Card.png', _image(21)), ('art/unique.png', _image(22)), ('art/keep.png', _image(32)),
    ], 3, 'test')
    fix, b, _ = _archive('patch.xp3', 'en', [
        ('scene.ks', b'*label\r\nA translated line.[p]\r\n'), ('card.png', _image(45))
    ], 1, 'test')
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (a, b))
    monkeypatch.setattr(kiri_kag, '_OVERLAPS', {'test': 1})
    (folder / a.path).write_bytes(raw)
    (folder / b.path).write_bytes(fix)
    yield folder, a, b, index
    assert (folder / a.path).read_bytes() == raw and (folder / b.path).read_bytes() == fix


@pytest.mark.parametrize('locale', [None, 'en'])
def test_combined_english_plan_keeps_only_unique_base_art(pair, locale):
    folder, base, patch, index = pair
    result = scan(folder, providers, source_locale=locale, target_locale='pl')
    assert result.profile and result.profile.source_locales == ('en',)
    assert (result.lines, result.images) == (1, 3)
    assert len(result.evidence) == 2
    for proof, edition in zip(result.evidence, (patch, base), strict=True):
        assert proof['original_sha256'] == proof['noop_sha256'] == edition.digest != proof['edited_sha256']
    assert [row['lines'] for row in result.evidence] == [1, 0]
    assert [row['images'] for row in result.evidence] == [1, 2]
    restored = profile_from_dict(profile_to_dict(result.profile))
    assert validate_plan(restored) == ('vn_kirikiri',)
    p, b = restored.sources
    assert {m.name for m in index.members if _binding(m, b.rules)} == {'art/unique.png', 'art/keep.png'}
    for sources in ((b, p), (p, replace(b, sha256='d' * 64)), (p, replace(b, rules=p.rules))):
        with pytest.raises(GameAssetError) as error:
            validate_plan(replace(restored, sources=sources))
        assert error.value.code == 'lineage'
    with pytest.raises(GameAssetError) as error:
        replace(restored, sources=(b, b))
    assert error.value.code == 'duplicate'


@pytest.mark.parametrize('sibling', ['other.xp3', 'start.tjs', 'line.KS', 'unique.png', 'patch2.xp3'])
def test_pair_never_assumes_order_for_extra_inputs(pair, sibling):
    folder, *_ = pair
    (folder / sibling).write_bytes(b'unrelated')
    assert not scan(folder, providers, source_locale='en', target_locale='pl').profile


@pytest.mark.parametrize('alter', ['pair', 'locale', 'digest', 'images', 'scripts', 'signature'])
def test_no_half_plan_when_base_or_patch_fails(pair, monkeypatch, alter):
    folder, base, patch, _ = pair
    if alter == 'digest':
        base = replace(base, digest='0' * 64)
    elif alter == 'images':
        base = replace(base, images=4)
    elif alter == 'scripts':
        patch = replace(patch, scripts=9)
    elif alter == 'signature':
        patch = replace(patch, signature='e' * 64)
    else:
        patch = replace(patch, **{alter: 'different'})
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (base, patch))
    if alter == 'digest':
        with pytest.raises(GameAssetError) as error:
            scan(folder, providers, source_locale='en', target_locale='pl')
        assert error.value.code == 'source_changed'
        return
    result = scan(folder, providers, source_locale='en', target_locale='pl')
    assert not result.profile and not result.evidence and not result.witnesses
    assert not (result.images or result.lines or result.speaker_lines)


def test_no_silent_language_change(pair):
    result = scan(pair[0], providers, source_locale='ja', target_locale='tr')
    assert not result.profile and result.issues['language_variant'] == 1
    assert result.languages == {'en'}


def test_preparation_pairs_match_scanner():
    def key(a):
        return a.pair, a.path, a.digest

    assert sorted(map(key, kiri_kag._ARCHIVES)) == sorted(map(key, prep._PARTS))
    assert len(kiri_kag._OVERLAPS) == 5
    for name in kiri_kag._OVERLAPS:
        assert kiri_kag._pair([a for a in kiri_kag._ARCHIVES if a.pair == name])


@pytest.mark.parametrize('two', [False, True])
def test_prepare_validates_both_parts_before_publishing(pair, tmp_path, monkeypatch, two):
    folder, base, patch, _ = pair
    parts = []
    packages = [tmp_path / 'base.zip', tmp_path / ('patch.zip' if two else 'base.zip')]
    for edition, package in zip((base, patch), packages, strict=True):
        with ZipFile(package, 'a') as z:
            z.writestr(edition.path, (folder / edition.path).read_bytes())
    for edition, package in zip((base, patch), packages, strict=True):
        parts.append(prep.Part(sha256(package.read_bytes()).hexdigest(), 'zip', edition.path, 0, edition.path,
                               edition.size, edition.digest, edition.pair))
    out = tmp_path / 'combined'
    args = (packages[0], out, packages[1] if two else None)
    for wrong in (replace(parts[1], pair='different'), replace(parts[1], digest='a' * 64)):
        monkeypatch.setattr(prep, '_PARTS', (parts[0], wrong))
        with pytest.raises(ValueError):
            prep.prepare_pair(*args)
        assert not out.exists()
    monkeypatch.setattr(prep, '_PARTS', parts)
    results = prep.prepare_pair(*args)
    assert set(out.iterdir()) == set(results) == {out / base.path, out / patch.path}
    assert all(p.read_bytes() == (folder / p.name).read_bytes() for p in results)
    with pytest.raises(FileExistsError):
        prep.prepare_pair(*args)


@pytest.mark.parametrize('fault', ['write', 'readback'])
def test_pair_second_archive_failure_leaves_no_output(tmp_path, monkeypatch, fault):
    dest = tmp_path / 'combined'
    prepared = [(part, part.path.encode()) for part in prep._PARTS if part.pair == 'io']
    first, second = [part.path for part, _ in prepared]
    original = Path.open

    def fail_on_second(path, mode='r', *args, **kwargs):
        if path.name == second:
            assert not dest.exists()
            assert (path.parent / first).read_bytes() == prepared[0][1]
            if fault == 'write' and mode == 'xb':
                raise OSError('simulated disk full')
            if fault == 'readback' and mode == 'rb':
                return BytesIO(b'truncated')
        return original(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'open', fail_on_second)
        with pytest.raises(OSError, match='simulated disk full|XP3 readback failed'):
            prep._write(dest, prepared)
    assert not list(tmp_path.iterdir())
    paths = prep._write(dest, prepared)
    assert paths == (dest / first, dest / second)
    assert [path.read_bytes() for path in paths] == [raw for _, raw in prepared]


@pytest.mark.parametrize('empty', [True, False])
def test_pair_refuses_destination_created_after_readback(tmp_path, monkeypatch, empty):
    dest = tmp_path / 'combined'
    prepared = [(part, part.path.encode()) for part in prep._PARTS if part.pair == 'io']
    publish = prep._publish_stage

    def race(stage, destination):
        assert not dest.exists()
        assert all((stage / part.path).read_bytes() == raw for part, raw in prepared)
        dest.mkdir()
        if not empty:
            (dest / 'data.xp3').write_bytes(b'unrelated')
        publish(stage, destination)

    monkeypatch.setattr(prep, '_publish_stage', race)
    with pytest.raises(OSError):
        prep._write(dest, prepared)
    assert list(tmp_path.iterdir()) == [dest]
    assert {p.name: p.read_bytes() for p in dest.iterdir()} == ({} if empty else {'data.xp3': b'unrelated'})
