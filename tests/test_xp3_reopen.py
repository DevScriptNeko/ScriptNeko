# SPDX-License-Identifier: GPL-3.0-only
"""Ordinary KAG XP3 edits must keep the original file contract."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError, encode_rgba_png
from scriptneko.vn_auto import kiri_kag, kiri_reopen
from scriptneko.vn_auto.scan import _reference, _rules, scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers

_CODEC = 'vn_kirikiri:xp3'
_CFG = {'variant': CHAIN_VARIANT}
_JA = '*start\r\n;fixed\r\nおはよう。[p]\r\n'.encode('cp932')
_WIDE = b'\xff\xfe' + '*start\r\n;fixed\r\nŻółć ışık[p]\r\n'.encode('utf-16-le')


def _archive(text, *, width=2, fixed=b'fixed', rgb=85):
    png = encode_rgba_png(width, 1, bytes([rgb, 7, 24, 255]) * width)
    return fixture([('story.ks', [(1, text)]), ('cover.png', [(0, png)]),
                    ('unrelated.bin', [(0, fixed)])])


@pytest.fixture
def reviewed(monkeypatch, tmp_path):
    raw = _archive(_JA)
    assets, formats = providers(('vn_kirikiri',))
    stream = BytesIO(raw)
    index = XP3ArchiveCodec().inspect(stream, _CFG)
    edition = kiri_kag.Archive('data.xp3', 'ja', len(raw), index.state.signature.hex(),
                               sha256(raw).hexdigest(), 1, 1)

    def visit(keys, receive):
        assets.read_members(_CODEC, stream, index, keys, receive, _CFG)

    monkeypatch.setattr(kiri_reopen, '_LAYOUTS', {
        kiri_reopen.directory(index): (edition.digest, '', '', {index.members[0].key: 'plain'}, kiri_reopen.anchors(index))
    })
    proof, bindings = kiri_reopen.fingerprint(edition, index, visit, assets, formats, lambda: None)
    rules = _rules(index.members, {n: _reference(b, assets, formats) for n, b in bindings.items()})
    key = kiri_reopen.directory(index)
    row = (edition.digest, proof, kiri_reopen.layout(edition.path, rules),
           {index.members[0].key: 'plain'}, kiri_reopen.anchors(index))
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (edition,))
    monkeypatch.setattr(kiri_reopen, '_LAYOUTS', {key: row})
    return tmp_path / 'data.xp3'


@pytest.mark.parametrize('text', [_JA, _WIDE])
def test_local_source_is_revalidated_and_bound_to_its_own_digest(reviewed, text):
    raw = _archive(text, rgb=142)
    reviewed.write_bytes(raw)
    result = scan(reviewed.parent, providers, target_locale='tr', source_locale='ja')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert result.profile.source_locales == ('ja',)
    assert 'Edited KAG archive' in result.profile.description
    assert (result.lines, result.speaker_lines, result.images) == (1, 0, 1)
    source, = result.profile.sources
    entry, = result.evidence
    assert entry['original_sha256'] == entry['noop_sha256'] == source.sha256 == sha256(raw).hexdigest()
    assert entry['edited_sha256'] != source.sha256 and entry['trials'] == 2
    assert not scan(reviewed.parent, providers, source_locale='en').profile
    assert reviewed.read_bytes() == raw
    for tampered in (replace(source, name='patch.xp3'), replace(source, rules=source.rules[:1]),
                     replace(source, archive=replace(source.archive, version='2.0.0')),
                     replace(source, archive=replace(source.archive, config={**source.archive.config, 'x': 1})),
                     replace(source, sha256=kiri_kag._ARCHIVES[0].digest)):
        with pytest.raises(GameAssetError):
            validate_plan(replace(result.profile, sources=(tampered,)))


@pytest.mark.parametrize('bad', [
    _archive(_WIDE, width=3), _archive(_WIDE, fixed=b'changed'),
    _archive(_JA.replace(b'[p]', b'[r]')), _archive(_JA.replace(b'fixed', b'other')),
    _archive(_JA + b'new[p]\r\n'), _archive(b''),
])
def test_edited_contract_violation_never_falls_back_to_flat_text(reviewed, bad):
    reviewed.write_bytes(bad)
    result = scan(reviewed.parent, providers, target_locale='en')
    assert not result.profile and not result.evidence and result.lines == result.images == 0
    assert reviewed.read_bytes() == bad


@pytest.mark.parametrize('sibling', ('story.ks', 'boot.tjs', 'patch.xp3'))
def test_edited_copy_is_not_a_source_of_patch_precedence(reviewed, sibling):
    reviewed.write_bytes(_archive(_WIDE))
    (reviewed.parent / sibling).write_bytes(b'extra')
    result = scan(reviewed.parent, providers)
    assert not result.profile and result.issues['ambiguous']


def test_reviewed_exact_match_stays_authoritative(reviewed):
    reviewed.write_bytes(_archive(_JA))
    result = scan(reviewed.parent, providers, target_locale='pl')
    assert result.profile and validate_plan(result.profile)
    assert 'Edited KAG archive' not in result.profile.description
    assert result.profile.sources[0].rules[0].codec.config['variant'] == 'kag-unicode-v1'


@pytest.mark.parametrize('change', ['reorder', 'missing', 'renamed', 'extra', 'tail'])
def test_damaged_and_near_matches_are_never_positive_evidence(reviewed, change):
    png = encode_rgba_png(2, 1, bytes([85, 7, 24, 255]) * 2)
    if change == 'tail':
        png += b'not part of the original'
    files = [('story.ks', [(1, _WIDE)]), ('cover.png', [(0, png)]), ('unrelated.bin', [(0, b'fixed')])]
    if change == 'reorder':
        files.reverse()
    if change == 'missing':
        files.pop()
    if change == 'renamed':
        files[-1] = ('new.bin', files[-1][1])
    if change == 'extra':
        files.append(('extra.bin', [(0, b'other')]))
    reviewed.write_bytes(fixture(files))
    result = scan(reviewed.parent, providers)
    assert not result.profile and result.lines == 0


def test_literal_wrap_token_does_not_change_the_dialect(reviewed):
    _, formats = providers(('vn_kirikiri',))
    cfg = {'variant': 'kag-unicode-v1', 'dialect': 'plain'}
    doc = formats.parse('vn_kirikiri:kag', _JA, cfg)
    edited = formats.render(doc, {doc.units[0].key: 'Look [wrap test'}, cfg)
    reviewed.write_bytes(_archive(edited))
    result = scan(reviewed.parent, providers, target_locale='pl')
    assert result.profile and result.lines == 1
    assert result.profile.sources[0].rules[0].codec.config['dialect'] == 'plain'
