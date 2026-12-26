"""Synthetic archives only. No game assets, scripts or executable code."""
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from
import zlib

import pytest

from plugins.vn_kirikiri import hashihime, locale_xp3 as loc, tlg5
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, MAGIC, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto.scan import scan, validate_plan
from test_rewrite_xp3 import chunk
from test_vn_auto_catalogue import providers
from test_vn_auto_xp3_plain import NEW_PNG, PNG


def story(text, name='Aya'):
    body = f'[名前 n = "{name}"]\r\n{text}[np][er][hr]\r\n'
    return b'\xff\xfe' + body.encode('utf-16-le')


def native(locale, files):
    data = bytearray()
    entries = []
    notice = ('x' * 300 + '.txt', b'notice')
    for i, (name, raw) in enumerate([notice] + files):
        n = len(raw)
        info = pack('<IQQH', 0x80000000 if i else 0, n, n, len(name)) + name.encode('utf-16-le')
        segments = pack('<IQQQ', 0, 40 + len(data), n, n)
        record = chunk(b'info', info) + chunk(b'segm', segments) + chunk(b'adlr', pack('<I', zlib.adler32(raw)))
        entries.append(chunk(b'File', record))
        data.extend(raw)
    directory = b''.join(entries)
    header = MAGIC + pack('<QI', 23, 0) + pack('<BQQ', 128, 0, 40 + len(data))
    raw = header + bytes(data) + pack('<BQ', 0, len(directory)) + directory
    signature = XP3ArchiveCodec()._native_metadata(BytesIO(raw), variant=CHAIN_VARIANT)[2].hex()
    path = 'data.xp3' if locale == 'base' else f'data_{locale}.xp3'
    slot = loc.Slot('hashihime', locale, path, len(raw), len(entries), int(locale != 'base'),
                    signature, sha256(raw).hexdigest())
    return slot, raw, sha256(entries[0]).hexdigest()


@pytest.fixture
def pair(monkeypatch, tmp_path):
    base, common, notice = native('base', [('shared.png', PNG)])
    slot, raw, same = native('en', [('scenario/test.ks', story('Hello')), ('title.png', PNG),
                                   ('system/hidden.tjs', b'opaque')])
    assert notice == same
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'SLOTS', (base, slot))
    monkeypatch.setattr(loc, 'VARIANTS', {s.variant: s for s in loc.SLOTS})
    (tmp_path / slot.path).write_bytes(raw)
    (tmp_path / base.path).write_bytes(common)
    return raw, {'variant': slot.variant}


def test_projected_mixed_roundtrip_and_integrity(pair):
    raw, config = pair
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    index = codec.inspect(source, config)
    assert [m.key for m in index.members] == ['member-000001', 'member-000002']
    for key in ('member-000000', 'member-000003'):
        with pytest.raises(GameAssetError):
            codec.read_member(source, index, key, BytesIO(), config)
    unchanged = BytesIO()
    codec.rebuild(source, index, {}, unchanged, config)
    assert unchanged.getvalue() == raw
    edited = BytesIO()
    values = [story('Cześć'), NEW_PNG]
    codec.rebuild(source, index, {m.key: BytesIO(v) for m, v in zip(index.members, values)}, edited, config)
    fresh = XP3ArchiveCodec()
    reopened = fresh.inspect(edited, config)
    for member, value in zip(reopened.members, values, strict=True):
        body = BytesIO()
        fresh.read_member(edited, reopened, member.key, body, config)
        assert body.getvalue() == value
    for pos in (40, len(raw), raw.index(b'opaque')):
        damaged = bytearray(edited.getvalue())
        damaged[pos] ^= 1
        with pytest.raises(GameAssetError):
            fresh.inspect(BytesIO(damaged), config)
    assert source.getvalue() == raw


def test_reject_gap_before_directory(pair):
    raw, config = pair
    source, codec, edited = BytesIO(raw), XP3ArchiveCodec(), BytesIO()
    index = codec.inspect(source, config)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(story('World'))}, edited, config)
    data = bytearray(edited.getvalue())
    pos, = unpack_from('<Q', data, 11)
    data[pos:pos] = b'\x00'
    pack_into('<Q', data, 11, pos + 1)
    pack_into('<Q', data, pos + 10, pos + 18)
    with pytest.raises(GameAssetError, match='verified ordinary'):
        XP3ArchiveCodec().inspect(BytesIO(data), config)


def test_refuse_mutated_stock_even_after_success(pair):
    raw, config = pair
    codec = XP3ArchiveCodec()
    codec.inspect(BytesIO(raw), config)
    for other in (raw.replace(b'opaque', b'edited'), raw.replace(b'notice', b'NOTICE'),
                  raw.replace(('x' * 300).encode('utf-16-le'), ('y' * 300).encode('utf-16-le'))):
        assert other != raw
        with pytest.raises(GameAssetError):
            codec.inspect(BytesIO(other), config)
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(raw), {'variant': CHAIN_VARIANT})


@pytest.mark.parametrize('bad', [story('Hello', 'New'), story('Test[eval]'), b'broken'])
def test_cannot_replace_structure_or_speaker(pair, bad):
    raw, config = pair
    source, codec, output = BytesIO(raw), XP3ArchiveCodec(), BytesIO()
    index = codec.inspect(source, config)
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {index.members[0].key: BytesIO(bad)}, output, config)
    assert not output.getvalue()


def test_folder_language_selection(pair, tmp_path):
    result = scan(tmp_path, providers, target_locale='pl', source_locale='en')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert (result.lines, result.speaker_lines, result.images) == (1, 1, 2)
    assert result.profile.source_locales == ('en',)
    assert len(result.evidence) == 2
    assert all(e['original_sha256'] == e['noop_sha256'] != e['edited_sha256'] for e in result.evidence)
    assert not scan(tmp_path, providers, target_locale='pl', source_locale='ja').profile
    assert not scan(tmp_path, providers, target_locale='pl').profile
    (tmp_path / 'patch.xp3').write_bytes(pair[0])
    assert not scan(tmp_path, providers, target_locale='pl', source_locale='en').profile


def test_empty_span_preserves_original_commands(monkeypatch):
    scenario = story('Hello') + story('Bye')[2:]
    cfg = {'variant': hashihime.VARIANT, 'encoding': 'utf-16-le'}
    document = hashihime.parse(scenario, cfg)
    edited = hashihime.render(document, {document.units[-1].key: ''}, cfg)
    assert edited != scenario
    slot, raw, notice = native('en', [('scenario/test.ks', scenario)])
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    config = {'variant': slot.variant}
    source, codec, output = BytesIO(raw), XP3ArchiveCodec(), BytesIO()
    index = codec.inspect(source, config)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(edited)}, output, config)
    fresh = XP3ArchiveCodec()
    saved = fresh.inspect(output, config)
    body = BytesIO()
    fresh.read_member(output, saved, saved.members[0].key, body, config)
    assert body.getvalue() == edited


def test_pinned_png_keeps_opaque_suffix(monkeypatch):
    tail = b'opaque after IEND'
    slot, raw, notice = native('base', [('test.png', PNG + tail)])
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    config = {'variant': slot.variant}
    source, codec, output = BytesIO(raw), XP3ArchiveCodec(), BytesIO()
    index = codec.inspect(source, config)
    for bad in (NEW_PNG, NEW_PNG + b'other suffix'):
        with pytest.raises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: BytesIO(bad)}, BytesIO(), config)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(NEW_PNG + tail)}, output, config)
    fresh = XP3ArchiveCodec()
    saved = fresh.inspect(output, config)
    body = BytesIO()
    fresh.read_member(output, saved, saved.members[0].key, body, config)
    assert body.getvalue() == NEW_PNG + tail


def test_additive_image_and_wrapper_integrity(monkeypatch):
    def image(red, wrapped, channels):
        pixels = bytes([red, 82, 17, 255])
        return tlg5.encode(tlg5.Native(1, 1, 1, wrapped, pixels, channels), pixels)

    original, edited = image(5, True, 3), image(7, True, 3)
    slot, raw, notice = native('base', [('test.tlg', original)])
    monkeypatch.setattr(loc, 'NOTICE', notice)
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    config = {'variant': slot.variant}
    source, codec, output = BytesIO(raw), XP3ArchiveCodec(), BytesIO()
    index = codec.inspect(source, config)
    for bad in (image(7, False, 4), image(7, True, 4)):
        with pytest.raises(GameAssetError):
            codec.rebuild(source, index, {index.members[0].key: BytesIO(bad)}, BytesIO(), config)
    codec.rebuild(source, index, {index.members[0].key: BytesIO(edited)}, output, config)
    fresh = XP3ArchiveCodec()
    saved = fresh.inspect(output, config)
    body = BytesIO()
    fresh.read_member(output, saved, saved.members[0].key, body, config)
    assert body.getvalue() == edited
