# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic stock prefixes, prompts and second-generation edits."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri import chrono_revision as revision
from plugins.vn_kirikiri.archive import VARIANT, XP3ArchiveCodec
from scriptneko.game_assets.contracts import CodecRef, GameAssetRule, GameSource
from scriptneko.sdk import GameAssetError, RasterImageCodec
from scriptneko.vn_auto import kiri_chrono as route, kiri_stock, kiri_reopen
from scriptneko.vn_auto.model import Container
from scriptneko.vn_auto.scan import Result
from test_chrono_system_en import _raw, _rows
from test_rewrite_xp3 import fixture
from test_vn_auto_xp3_plain import PNG, NEW_PNG


LOCAL = 'chrono-local-data-en-v1'


def _write(data, edits, variant=LOCAL):
    codec = XP3ArchiveCodec()
    source = BytesIO(data)
    settings = {'variant': variant}
    index = codec.inspect(source, settings)
    output = BytesIO()
    codec.rebuild(source, index, {f'member-{n:06d}': BytesIO(v) for n, v in edits.items()}, output, settings)
    return output.getvalue()


def _read(data, n):
    codec = XP3ArchiveCodec()
    source = BytesIO(data)
    config = {'variant': LOCAL}
    index = codec.inspect(source, config)
    output = BytesIO()
    codec.read_member(source, index, f'member-{n:06d}', output, config)
    return output.getvalue()


@pytest.fixture
def sample(monkeypatch):
    intro = _raw(_rows())
    new = intro.replace('Cmd1 @1'.encode('utf-16-le'), 'Test @1'.encode('utf-16-le'))
    image = RasterImageCodec('vn_kirikiri:png')
    config = {'format': 'png'}
    doc = image.decode(PNG, config)
    updated = image.encode(doc, {doc.frames[0].frame_id: NEW_PNG}, config)
    data = fixture([('message.tjs', [(1, intro)]), ('art.png', [(0, PNG)]),
                    ('opaque.bin', [(0, b'keep')]), ('technical.ks', [(1, intro)])], zipped_index=True)
    state = XP3ArchiveCodec().inspect(BytesIO(data), {'variant': VARIANT}).state
    ed = revision.Edition(len(data), state.index_offset, state.signature.hex(), sha256(data).hexdigest(), 'en')
    monkeypatch.setitem(revision.VARIANTS, LOCAL, ed)
    parser = revision._parser
    monkeypatch.setattr(revision, '_parser', lambda lang, n: parser(lang, 1649 if n == 0 else n))
    return data, intro, new, updated


def test_second_edit_flattens_over_stock_and_retains_previous_change(sample):
    data, intro, new, image = sample
    first = _write(data, {0: new}, VARIANT)
    assert _write(first, {}) == _write(first, {0: new}) == first
    second = _write(first, {1: image})
    assert _read(second, 0) == new and _read(second, 1) == image
    assert second == _write(data, {0: new, 1: image}, VARIANT)
    assert _write(second, {0: intro, 1: PNG}) == data
    assert _write(second, {0: intro}) == _write(data, {1: image}, VARIANT)


def test_wrong_language_wrong_field_and_opaque_rejected(sample, monkeypatch):
    data, intro, new, image = sample
    first = _write(data, {0: new}, VARIANT)
    for n, edit in ((0, new + b'\x00\x00'), (1, image + b'x'), (2, b'x'), (3, new)):
        with pytest.raises(GameAssetError):
            _write(first, {n: edit})
        other = _write(data, {n: edit}, VARIANT)
        with pytest.raises(GameAssetError):
            _read(other, 0)
    monkeypatch.setitem(revision.VARIANTS, LOCAL, replace(revision.VARIANTS[LOCAL], language='zh-CN'))
    with pytest.raises(GameAssetError):
        _read(first, 0)


def test_reject_bad_prefix_gaps_extra_directory_and_unbounded_growth(sample, monkeypatch):
    data, _, new, image = sample
    first = _write(data, {0: new}, VARIANT)
    forged = bytearray(first)
    forged[21] ^= 1
    stacked = _write(first, {1: image}, VARIANT)
    for invalid in (bytes(forged), first + b'x', stacked):
        with pytest.raises(GameAssetError):
            _read(invalid, 0)
    monkeypatch.setattr(revision, 'GROWTH', len(first) - len(data) - 1)
    with pytest.raises(GameAssetError):
        _read(first, 0)


def test_verified_language_ordinals_match_scope():
    en, zh = ({n for n in range(2282) if revision._parser(lang, n)} for lang in ('en', 'zh-CN'))
    assert len(en) == 49 and len(zh) == 6 and en & zh == {1649}
    assert revision._parser('en', 1649)[1]['mode'] == 'system-string-en'
    assert revision._parser('zh-CN', 1649)[1]['mode'] == 'system-string-zh-cn'


def _rows_for_scan(changed):
    spec = Container('vn_kirikiri:xp3', {'variant': route._CHAIN})
    return [(p, {'size': s + int(p in changed)}, spec, p == 'Data.xp3')
            for p, (s, _, _) in kiri_stock._CHRONO.items()]


def test_close_four_file_set_and_route_exact_language():
    paths = {p.lower(): p for p in kiri_stock._CHRONO}
    stock = {p: m[1] for p, m in kiri_stock._CHRONO.items()}
    for changed in (set(stock), {'Data.xp3'}, {'rule.xp3'}):
        for lang, name in (('en', 'chrono'), ('zh-CN', 'chrono-zh')):
            signatures = {p: 'b' * 64 if p in changed else s for p, s in stock.items()}
            out = Result(xp3_signatures=signatures)
            rows = _rows_for_scan(changed)
            assert route.route(rows, paths, lang, out) == name
            assert all(c.config['variant'] == (route._variant(p, lang) if p in changed else route._CHAIN)
                       for p, _, c, _ in rows)
            for path, _, spec, _ in rows:
                if path in changed:
                    assert spec.config['variant'] in revision.VARIANTS
            assert route.route(_rows_for_scan(changed), paths, 'ja', Result()) == 'refused'
            assert route.route(_rows_for_scan(changed), dict(paths, extra='extra.ks'), lang, out) == 'refused'
    assert route.route(_rows_for_scan(set()), paths, 'en', Result()) is None


def test_layout_scope_rejects_broader_rules_and_swapped_archives(monkeypatch):
    rule = GameAssetRule('*.png', 'image', CodecRef('vn_kirikiri:png', '1.0.0', {'format': 'png'}))
    p = 'face.xp3'
    variant = route._variant(p, 'en')
    digest = '2' * 64
    monkeypatch.setitem(route._PICTURES, p, kiri_reopen.layout(p, (rule,)))
    route.check_source('chrono', p, digest, variant, (rule,))
    for name, signature, rules in ((p, digest, (replace(rule, pattern='*'),)),
                                    ('rule.xp3', digest, (rule,)),
                                    (p, kiri_stock._CHRONO[p][2], (rule,))):
        with pytest.raises(GameAssetError):
            route.check_source('chrono', name, signature, variant, rules)
    source = GameSource(p, CodecRef('vn_kirikiri:xp3', '1.0.0', {'variant': variant}), (rule,), digest)
    with pytest.raises(GameAssetError):
        route.language([source] * 4)


def test_partial_revised_folder_does_not_fall_through(sample, monkeypatch):
    data, _, new, _ = sample
    revised = _write(data, {0: new}, VARIANT)
    index = XP3ArchiveCodec().inspect(BytesIO(revised), {'variant': LOCAL})
    digest = sha256(b'\x00'.join(m.name.encode() for m in index.members)).hexdigest()
    monkeypatch.setitem(route._ANCHORS, 'Data.xp3', digest)
    result = Result(xp3_layouts={'Data.xp3': route.directory('Data.xp3', index)})
    assert route.route([], {'data.xp3': 'Data.xp3'}, 'en', result) == 'refused'
    assert result.issues['ambiguous'] == 1
    assert route.route([], {'data.xp3': 'Data.xp3'}, 'en', Result()) is None


def test_output_rechecks_stock_while_copying(sample):
    data, _, new, image = sample
    reader = XP3ArchiveCodec()
    revised = BytesIO(_write(data, {0: new}, VARIANT))
    settings = {'variant': LOCAL}
    index = reader.inspect(revised, settings)

    class MutatesStock(BytesIO):
        def write(self, block):
            if self.tell() == 0 and len(block) == 19:
                with revised.getbuffer() as buf:
                    buf[21] ^= 1
            return super().write(block)

    with pytest.raises(GameAssetError):
        reader.rebuild(revised, index, {'member-000001': BytesIO(image)}, MutatesStock(), settings)


def test_all_language_variants_preserve_the_fixed_host_pins():
    for path, (size, signature, digest) in kiri_stock._CHRONO.items():
        for language in ('en', 'zh-CN'):
            edition = revision.VARIANTS[route._variant(path, language)]
            assert (edition.size, edition.signature, edition.digest) == (size, signature, digest)
            assert edition.language == (language if path == 'Data.xp3' else '')
