# SPDX-License-Identifier: GPL-3.0-only
"""Standalone replay must keep Japanese base and English patch plans separate."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.game_assets.contracts import profile_from_dict, profile_to_dict
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_kag, kiri_reopen as reopen
from scriptneko.vn_auto.scan import _reference, _rules, scan, validate_plan
from tests import test_xp3_reopen_projected_pair as pair
from tests.test_vn_auto_catalogue import providers
from tests.test_xp3_pair import _image

reviewed = pair.reviewed


@pytest.fixture
def standalone(monkeypatch, reviewed):
    path, _, stock, configs = reviewed
    blob, cfg = stock[path], configs[path]
    index = XP3ArchiveCodec().inspect(BytesIO(blob), cfg)
    key = reopen.directory(index)
    edition = reopen._paired_parent(key)
    fields = {m.key: 'plain' for m in index.members if m.name == 'page.ks'}
    monkeypatch.setattr(reopen, '_PROJECTED_SINGLE', {key: ('', '', fields)})
    assets, formats = providers(('vn_kirikiri',))

    def visit(keys, receive):
        assets.read_members(pair._AR, BytesIO(blob), index, keys, receive, cfg)

    proof, bindings = reopen.fingerprint(edition, index, visit, assets, formats, lambda: None)
    refs = {n: _reference(c, assets, formats) for n, c in bindings.items()}
    rules = reopen.layout(path, _rules(index.members, refs))
    reopen._PROJECTED_SINGLE[key] = (proof, rules, fields)
    return edition, blob, cfg


def detect(folder, path, data, locale):
    (folder / path).write_bytes(data)
    result = scan(folder, providers, source_locale=locale, target_locale='pl')
    assert (folder / path).read_bytes() == data
    return result


def checked(folder, edition, data):
    result = detect(folder, edition.path, data, edition.locale)
    assert result.profile and (result.lines, result.images) == (1, 1)
    assert not result.issues
    profile = profile_from_dict(profile_to_dict(result.profile))
    assert validate_plan(profile) == ('vn_kirikiri',)
    assert profile.source_locales == (edition.locale,)
    source, = profile.sources
    proof, = result.evidence
    assert source.sha256 == sha256(data).hexdigest()
    assert source.sha256 == proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
    assert source.archive.config == {'variant': edition.variant}
    dialogue, = [r for r in source.rules if r.kind == 'dialogue']
    expected = kiri_kag._VARIANT if edition.digest == source.sha256 else reopen.VARIANT
    assert dialogue.codec.config == {'variant': expected, 'dialect': 'plain'}
    return profile


@pytest.mark.parametrize('which', ['text', 'image', 'both'])
def test_solo_can_edit_again_without_sibling(tmp_path, standalone, which):
    ed, blob, cfg = standalone
    checked(tmp_path, ed, blob)
    edits = {}
    if which != 'image':
        wide = pair._TEXT.decode().replace('Hello', 'Cześć')
        edits['page.ks'] = b'\xff\xfe' + wide.encode('utf-16-le')
    if which != 'text':
        edits['visible.png'] = _image(88)
    first = pair.rebuild(blob, cfg, edits)
    checked(tmp_path, ed, first)
    edits2 = {'page.ks': pair._TEXT.replace(b'Hello', b'Hi'), 'visible.png': _image(99)}
    second = pair.rebuild(first, cfg, edits2)
    assert second == pair.rebuild(blob, cfg, edits2)
    assert pair.rebuild(second, cfg, {}) == second
    checked(tmp_path, ed, second)


def test_reject_plan_with_wrong_lineage(tmp_path, standalone):
    ed, blob, cfg = standalone
    edited = pair.rebuild(blob, cfg, {'visible.png': _image(99)})
    profile = checked(tmp_path, ed, edited)
    src, = profile.sources
    alt = next(v for v in kiri_kag._STOCK_POINTERS if v != ed.variant)
    for stale in (
        replace(src, name='other.xp3'),
        replace(src, sha256=ed.digest),
        replace(src, archive=replace(src.archive, config={'variant': alt})),
        replace(src, archive=replace(src.archive, config={'variant': CHAIN_VARIANT})),
        replace(src, archive=replace(src.archive, config={'variant': ed.variant, 'extra': True})),
        replace(src, rules=tuple(r for r in src.rules if r.kind == 'dialogue')),
        replace(src, rules=tuple(r for r in src.rules if r.kind == 'image')),
    ):
        with pytest.raises(GameAssetError):
            validate_plan(replace(profile, sources=(stale,)))


@pytest.mark.parametrize('fault', [
    'prefix', 'index', 'directory', 'name', 'locale', 'sibling', 'fingerprint', 'rules', 'pair_only',
])
def test_bad_projection_never_opens_partially(tmp_path, standalone, fault):
    ed, blob, cfg = standalone
    edited = pair.rebuild(blob, cfg, {'visible.png': _image(77)})
    path, locale = ed.path, ed.locale
    if fault == 'prefix':
        edited = edited.replace(b'immutable!', b'changed!!!')
    elif fault == 'index':
        edited += b'extra'
    elif fault == 'directory':
        offset = int.from_bytes(edited[11:19], 'little')
        edited = edited[:offset] + edited[offset:].replace('opaque.bin'.encode('utf-16-le'),
                                                          'opaque.new'.encode('utf-16-le'))
    elif fault == 'name':
        path = 'other.xp3'
    elif fault == 'locale':
        locale = 'en' if locale == 'ja' else 'ja'
    elif fault == 'sibling':
        (tmp_path / 'extra.ks').write_bytes(pair._TEXT)
    elif fault == 'pair_only':
        reopen._PROJECTED_SINGLE.clear()
    else:
        key, = reopen._PROJECTED_SINGLE
        proof, rules, fields = reopen._PROJECTED_SINGLE[key]
        if fault == 'fingerprint':
            proof = '0' * 64
        else:
            rules = '0' * 64
        reopen._PROJECTED_SINGLE[key] = (proof, rules, fields)
    result = detect(tmp_path, path, edited, locale)
    assert not result.profile and not result.evidence


def test_script_command_and_immutable_data_blocked(standalone):
    _, blob, cfg = standalone
    edited = pair.rebuild(blob, cfg, {'visible.png': _image(77)})
    for edits in ({'page.ks': pair._TEXT.replace(b'*intro', b'*other')},
                  {'page.ks': pair._TEXT.replace(b'[p]', b'[x]')}):
        with pytest.raises(GameAssetError):
            pair.rebuild(edited, cfg, edits)
    codec = XP3ArchiveCodec()
    stream = BytesIO(edited)
    index = codec.inspect(stream, cfg)
    hidden = f'member-{len(index.state.records) - 1:06d}'
    assert hidden not in {m.key for m in index.members}
    with pytest.raises(GameAssetError):
        codec.rebuild(stream, index, {hidden: BytesIO(b'changed!!!')}, BytesIO(), cfg)
