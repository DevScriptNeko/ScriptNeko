# SPDX-License-Identifier: GPL-3.0-only
"""Two pinned ordinary KAG projections in opposite patch/base positions."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import locale_xp3 as lc
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, VARIANT, XP3ArchiveCodec
from scriptneko.game_assets.contracts import profile_from_dict, profile_to_dict
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kiri_kag, kiri_reopen as reopen
from scriptneko.vn_auto.scan import _reference, _rules, scan, validate_plan
from tests.test_rewrite_xp3 import fixture
from tests.test_vn_auto_catalogue import providers
from tests.test_xp3_pair import _archive, _image

_AR = 'vn_kirikiri:xp3'
_TEXT = b'*intro\r\nHello[p][cm]\r\n'
_DATA = 'data.xp3'
_PATCH = 'patch.xp3'


def rebuild(blob, cfg, edits):
    codec = XP3ArchiveCodec()
    source = BytesIO(blob)
    index = codec.inspect(source, cfg)
    out = BytesIO()
    replacements = {m.key: BytesIO(edits[m.name]) for m in index.members if m.name in edits}
    assert len(replacements) == len(edits)
    codec.rebuild(source, index, replacements, out, cfg)
    return out.getvalue()


@pytest.fixture(params=['soremata', 'natsusemi'])
def reviewed(monkeypatch, request):
    title = request.param
    selected = next(s for s in lc._KAG if s.title == title)
    slug = 'soremata' if title == 'soremata' else 'cicadas'
    projected = selected.path
    codec = XP3ArchiveCodec()
    fields = [('page.ks', [(1, _TEXT)]), ('visible.png', [(0, _image(33))]),
              ('opaque.bin', [(0, b'immutable!')])]
    if projected == _DATA:
        fields.insert(0, ('notice.txt', [(0, b'notice')]))
    body = fixture(fields, flags=0x80000000)
    if projected == _DATA:
        pos = body.index(b'info') + 12
        body = body[:pos] + bytes(4) + body[pos + 4:]
    raw = codec._parse(BytesIO(body), metadata_only=True, variant=CHAIN_VARIANT)
    selected = replace(selected, signature=raw.signature.hex(), digest=sha256(body).hexdigest(),
                       size=len(body), count=len(fields), stories=1)
    pointer = int.from_bytes(body[11:19], 'little')
    if projected == _DATA:
        monkeypatch.setattr(lc, 'notice_digest', lambda slot: sha256(raw.records[0].raw).hexdigest())
    monkeypatch.setattr(lc, '_KAG', (selected,))
    monkeypatch.setattr(lc, 'VARIANTS', {selected.variant: selected})
    monkeypatch.setitem(lc._POINTER, title, pointer)
    monkeypatch.setitem(lc._TEXT_PATHS, sha256(b'page.ks').hexdigest(), 'plain')
    monkeypatch.setitem(kiri_kag._STOCK_POINTERS, selected.variant, pointer)
    entry = kiri_kag.Archive(projected, selected.locale, len(body), selected.signature, selected.digest,
                             1, 1, variant=selected.variant, pair=slug)
    sibling = _DATA if projected == _PATCH else _PATCH
    loose, ordinary, plain_index = _archive(sibling, 'en' if sibling == _PATCH else 'ja',
                                             [('second.ks', _TEXT), ('other.png', _image(11))], 1, slug)
    monkeypatch.setattr(kiri_kag, '_ARCHIVES', (entry, ordinary))
    monkeypatch.setitem(kiri_kag._OVERLAPS, slug, 0)
    stock = {projected: body, sibling: loose}
    configs = {projected: {'variant': selected.variant}, sibling: {'variant': VARIANT}}
    plain_index = codec.inspect(BytesIO(loose), configs[sibling])
    index = codec.inspect(BytesIO(body), configs[projected])
    pair = kiri_kag._pair([entry, ordinary])
    chosen = pair.select(m.name for m in (index if projected == _PATCH else plain_index).members)
    first, second = reopen.directory(index), reopen.directory(plain_index)
    monkeypatch.setattr(reopen, '_LAYOUTS', {
        second: (ordinary.digest, '', '', {plain_index.members[0].key: 'plain'}, reopen.anchors(plain_index))})
    monkeypatch.setattr(reopen, '_PROJECTED', {first: (entry.digest, {index.members[0].key: 'plain'})})
    assets, formats = providers(('vn_kirikiri',))

    def seal(name, archive):
        def visit(keys, receive):
            assets.read_members(_AR, BytesIO(stock[name]), archive, keys, receive, configs[name])

        proof, bindings = reopen.fingerprint(chosen[name], archive, visit, assets, formats, lambda: None, paired=True)
        refs = {n: _reference(c, assets, formats) for n, c in bindings.items()}
        return reopen.directory(archive), proof, reopen.layout(name, _rules(archive.members, refs))

    rows = {projected: seal(projected, index), sibling: seal(sibling, plain_index)}
    row = reopen._LAYOUTS[second]
    reopen._LAYOUTS[second] = (row[0], rows[sibling][1], *row[2:])
    pk, ph, pr = rows[_PATCH]
    bk, bh, br = rows[_DATA]
    monkeypatch.setattr(reopen, '_PROJECTED_PATCH', {pk: ph} if projected == _PATCH else {})
    monkeypatch.setattr(reopen, '_PAIRS', {(pk, bk): (bh, pr, br)})
    return projected, sibling, stock, configs


def detect(folder, blobs):
    for path, data in blobs.items():
        (folder / path).write_bytes(data)
    result = scan(folder, providers, source_locale='en', target_locale='pl')
    assert all((folder / path).read_bytes() == data for path, data in blobs.items())
    return result


@pytest.mark.parametrize('which', ['ordinary', 'projected', 'both'])
def test_whole_pair_reopens_consistently(tmp_path, reviewed, which):
    p, s, stock, cfg = reviewed
    local = dict(stock)
    if which != 'ordinary':
        local[p] = rebuild(stock[p], cfg[p], {'visible.png': _image(55)})
    if which != 'projected':
        local[s] = rebuild(stock[s], cfg[s], {'other.png': _image(66)})
    result = detect(tmp_path, local)
    assert result.profile and (result.lines, result.images) == (1, 2)
    assert len(result.evidence) == 2 and not result.issues
    profile = profile_from_dict(profile_to_dict(result.profile))
    assert validate_plan(profile) == ('vn_kirikiri',)
    for src, proof in zip(profile.sources, result.evidence, strict=True):
        assert src.sha256 == sha256(local[src.name]).hexdigest()
        assert src.sha256 == proof['original_sha256'] == proof['noop_sha256'] != proof['edited_sha256']
        assert src.archive.config == cfg[src.name]
    switched = tuple(replace(x, archive=replace(x.archive, config=cfg[p])) if x.name == s else x
                     for x in profile.sources)
    with pytest.raises(GameAssetError):
        validate_plan(replace(profile, sources=switched))


def test_editing_twice_flattens_without_losing_prior_fields(reviewed):
    p, _, stock, cfg = reviewed
    raw = stock[p]
    first = rebuild(raw, cfg[p], {'visible.png': _image(55)})
    second = rebuild(first, cfg[p], {'page.ks': _TEXT.replace(b'Hello', b'Hi')})
    assert second == rebuild(raw, cfg[p], {'page.ks': _TEXT.replace(b'Hello', b'Hi'), 'visible.png': _image(55)})
    assert rebuild(second, cfg[p], {}) == second
    assert rebuild(second, cfg[p], {'page.ks': _TEXT}) == first
    assert rebuild(first, cfg[p], {'visible.png': _image(33)}) == raw
    assert second[19:len(raw)] == raw[19:]
    with pytest.raises(GameAssetError):
        rebuild(first, cfg[p], {'page.ks': _TEXT.replace(b'*intro', b'*other')})


@pytest.mark.parametrize('fault', ['prefix', 'index', 'fixed', 'metadata', 'sibling', 'command'])
def test_no_half_plan_after_failure(tmp_path, reviewed, fault):
    p, s, stock, cfg = reviewed
    local = {p: rebuild(stock[p], cfg[p], {'visible.png': _image(44)}),
             s: rebuild(stock[s], cfg[s], {'other.png': _image(77)})}
    if fault == 'prefix':
        local[p] = local[p].replace(b'immutable!', b'changed!!!')
    elif fault == 'index':
        local[p] += b'unlisted'
    elif fault == 'fixed':
        path, entry = (p, 'page.ks') if p == _DATA else (s, 'second.ks')
        local[path] = rebuild(local[path], cfg[path], {entry: _TEXT.replace(b'Hello', b'Hi')})
    elif fault == 'metadata':
        pointer = int.from_bytes(local[p][11:19], 'little')
        local[p] = local[p][:pointer] + local[p][pointer:].replace('opaque.bin'.encode('utf-16-le'),
                                                                  'opaque.new'.encode('utf-16-le'))
    elif fault == 'sibling':
        local[s] = stock[p]
    else:
        if p == _PATCH:
            with pytest.raises(GameAssetError):
                rebuild(local[p], cfg[p], {'page.ks': _TEXT.replace(b'*intro', b'*other')})
            return
        local[s] = rebuild(local[s], cfg[s], {'second.ks': _TEXT.replace(b'*intro', b'*other')})
    result = detect(tmp_path, local)
    assert not result.profile and not result.lines and not result.images and not result.evidence
