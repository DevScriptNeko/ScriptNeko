# SPDX-License-Identifier: GPL-3.0-only
"""Reopen two independent edited XP3s without mixing releases or language slots."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT
from scriptneko.game_assets.contracts import profile_from_dict, profile_to_dict
from scriptneko.game_assets.workspace import _binding
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_kag, kiri_reopen
from scriptneko.vn_auto.scan import _reference, _rules, scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers
from tests.test_xp3_pair import _archive, _image

_CFG = {'variant': CHAIN_VARIANT}
_CODEC = 'vn_kirikiri:xp3'
_JA = ('scenario/scene.ks', '*label\r\n元の台詞。[p]\r\n'.encode('cp932'))
_EN = ('scene.ks', b'*label\r\nCome in.[p]\r\n')
_EDIT = ('scene.ks', b'\xff\xfe' + '*label\r\nŁódź ışıltı.[p]\r\n'.encode('utf-16-le'))


def _records(*, base=False, patch=False, outside=None):
    data = [_JA, ('art/Card.png', _image(11)), ('art/only.png', _image(55 if base else 22)),
            ('encoding.bin', b'unchanged')]
    english = [_EDIT if patch else _EN, ('card.png', _image(99 if patch else 33))]
    if outside == 'covered':
        data[1] = ('art/Card.png', _image(90))
    elif outside == 'script':
        data[0] = (_JA[0], _JA[1].replace('元'.encode('cp932'), '次'.encode('cp932')))
    elif outside == 'fixed':
        data[-1] = ('encoding.bin', b'other')
    elif outside == 'order':
        data.reverse()
    elif outside == 'command':
        english[0] = ('scene.ks', _EN[1].replace(b'[p]', b'[r]'))
    elif outside == 'extra':
        english.append(('secret.ks', b'Extra text.[p]\r\n'))
    return data, english


@pytest.fixture
def reviewed(monkeypatch):
    data, english = _records()
    raw, a, base_index = _archive('data.xp3', 'ja', data, 2, 'unit')
    fix, b, patch_index = _archive('patch.xp3', 'en', english, 1, 'unit')
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (a, b))
    monkeypatch.setattr(kiri_kag, '_OVERLAPS', {'unit': 1})
    both = kiri_kag.Pair(b, a).select(m.name for m in patch_index.members)
    monkeypatch.setattr(kiri_reopen, '_LAYOUTS', {})
    assets, formats = providers(('vn_kirikiri',))

    def seal(data, original, index):
        stream = BytesIO(data)
        key = kiri_reopen.directory(index)
        fields = {index.members[0].key: 'plain'}
        kiri_reopen._LAYOUTS[key] = (original.digest, '', '', fields, kiri_reopen.anchors(index))

        def visit(keys, receive):
            assets.read_members(_CODEC, stream, index, keys, receive, _CFG)

        proof, bindings = kiri_reopen.fingerprint(
            both[original.path], index, visit, assets, formats, lambda: None, paired=True)
        refs = {n: _reference(c, assets, formats) for n, c in bindings.items()}
        rules = _rules(index.members, refs)
        kiri_reopen._LAYOUTS[key] = (original.digest, proof, '', fields, kiri_reopen.anchors(index))
        return key, proof, kiri_reopen.layout(original.path, rules)

    bk, bh, br = seal(raw, a, base_index)
    pk, _, pr = seal(fix, b, patch_index)
    monkeypatch.setattr(kiri_reopen, '_PAIRS', {(pk, bk): (bh, pr, br)})
    return a, b, base_index


def _write(root, **changes):
    for name, files in zip(('data.xp3', 'patch.xp3'), _records(**changes), strict=True):
        (root / name).write_bytes(fixture([(n, [(1, raw)]) for n, raw in files]))


@pytest.mark.parametrize('base,patch', [(True, False), (False, True), (True, True)])
def test_two_sources_reopen_as_one_exact_english_plan(tmp_path, reviewed, base, patch):
    a, b, base_index = reviewed
    _write(tmp_path, base=base, patch=patch)
    result = scan(tmp_path, providers, source_locale='en', target_locale='tr')
    assert result.profile and result.profile.source_locales == ('en',)
    assert 'Edited KAG archive' in result.profile.description
    assert (result.lines, result.images) == (1, 2)
    assert set(result.dependencies) == {'data.xp3', 'patch.xp3'}
    restored = profile_from_dict(profile_to_dict(result.profile))
    assert validate_plan(restored) == ('vn_kirikiri',)
    pp, bb = restored.sources
    assert pp.name == 'patch.xp3' and bb.name == 'data.xp3'
    assert (pp.sha256 != b.digest) == patch and (bb.sha256 != a.digest) == base
    assert {m.name for m in base_index.members if _binding(m, bb.rules)} == {'art/only.png'}
    for s, proof in zip(restored.sources, result.evidence, strict=True):
        assert s.sha256 == sha256((tmp_path / s.name).read_bytes()).hexdigest()
        assert s.sha256 == proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
    for changed in (
        (pp,), (bb, pp), (pp, replace(bb, rules=pp.rules)),
        (pp, replace(bb, sha256=pp.sha256)), (replace(pp, sha256=b.digest), replace(bb, sha256=a.digest)),
        (replace(pp, sha256=a.digest), bb), (pp, replace(bb, archive=replace(bb.archive, version='2.0.0'))),
        (pp, replace(bb, archive=replace(bb.archive, config={'variant': 'plain-soremata-en-v1'}))),
    ):
        with pytest.raises(GameAssetError, match='.+'):
            validate_plan(replace(restored, sources=changed))
    assert not scan(tmp_path, providers, source_locale='ja').profile


@pytest.mark.parametrize('outside', ['covered', 'script', 'fixed', 'order', 'command', 'extra'])
def test_no_half_import_or_fallback_for_changes_outside_combined_scope(tmp_path, reviewed, outside):
    _write(tmp_path, base=True, patch=True, outside=outside)
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert not result.profile and not result.witnesses and not result.evidence and not result.dependencies
    assert not (result.lines or result.speaker_lines or result.images)


@pytest.mark.parametrize('extra', ['patch2.xp3', 'start.tjs', 'scene.ks', 'art.png'])
def test_edited_pair_must_have_a_dedicated_folder(tmp_path, reviewed, extra):
    _write(tmp_path, base=True, patch=True)
    (tmp_path / extra).write_bytes(b'unknown')
    assert not scan(tmp_path, providers, source_locale='en').profile


def test_reject_inconsistent_rule_fingerprint_even_after_valid_data_pass(tmp_path, reviewed, monkeypatch):
    _write(tmp_path, base=True, patch=True)
    key, (content, patch, _) = next(iter(kiri_reopen._PAIRS.items()))
    monkeypatch.setattr(kiri_reopen, '_PAIRS', {key: (content, patch, '0' * 64)})
    result = scan(tmp_path, providers)
    assert not result.profile and not result.lines and not result.images and not result.evidence
