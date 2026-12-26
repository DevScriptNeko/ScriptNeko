# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic author metadata followed by independently readable KAG and PNG."""
from hashlib import sha256
from io import BytesIO
from struct import pack
from types import SimpleNamespace
import zlib

import pytest

from plugins.vn_kirikiri import locale_xp3
from plugins.vn_kirikiri.archive import MAGIC, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto.scan import scan, validate_plan
from test_rewrite_xp3 import chunk
from test_vn_auto_scan import providers
from test_vn_auto_xp3_plain import EDIT, FLAG, NEW_PNG, PNG, SCRIPT

CONFIG = {'variant': 'standard-notice-plain-v1'}


def test_notice_diagnostics_do_not_read_an_oversized_directory(monkeypatch):
    codec = XP3ArchiveCodec()
    state = SimpleNamespace(variant=CONFIG['variant'], unknown=False)
    index = SimpleNamespace(state=state, members=[None] * 4097)
    monkeypatch.setattr(codec, '_check_notice_scripts', lambda *_: pytest.fail('unexpected body read'))
    with pytest.raises(GameAssetError) as error:
        codec._verify_plain(BytesIO(), index, {})
    assert error.value.code == 'limit'


def sample(monkeypatch, *, timed=True, zipped=False, invalid='', tag=b'', flags=FLAG):
    marker = b'n' * 910
    payload, entries = bytearray(marker), []
    for i, (name, data) in enumerate((('notice' * 55, marker), ('story.ks', SCRIPT), ('art.png', PNG))):
        if i == 2 and invalid == 'name':
            name = '../art.png'
        if i == 2 and invalid == 'duplicate':
            name = 'STORY.KS'
        if i == 2 and invalid == 'shape':
            data = b'not an image'
        if i == 2 and invalid == 'type':
            name = 'unknown.bin'
        original = len(data)
        method = int(i == 1)
        packed = zlib.compress(data) if method else data
        info = pack('<IQQH', flags if i else 0, original, len(packed), len(name))
        info += name.encode('utf-16-le') + bytes(2)
        if i:
            offset = 40 + len(payload)
            if i == 2 and invalid == 'overlap':
                offset = 40
            seg = pack('<IQQQ', method, offset, original - int(i == 2 and invalid == 'length'), len(packed))
            payload.extend(packed)
        else:
            seg = pack('<IQQQ', 0, 88, 157, 157)
        checksum = zlib.adler32(data) ^ int(i == 1 and invalid == 'checksum')
        time = chunk(b'time', bytes(8)) if i and timed and not (i == 2 and invalid == 'mixed') else b''
        fields = time + chunk(b'adlr', pack('<I', checksum)) + chunk(b'segm', seg) + chunk(b'info', info)
        entries.append(chunk(b'File', fields))
    monkeypatch.setattr(locale_xp3, 'MARKER', sha256(marker).hexdigest())
    monkeypatch.setattr(locale_xp3, 'AUTHOR_NOTICES', frozenset((sha256(entries[0]).hexdigest(),)))
    if invalid == 'repeat':
        entries.insert(1, entries[0])
    if invalid == 'first':
        entries[0] = entries[0][:-4] + b'x\0\0\0'
    if invalid == 'literal':
        payload[0] = 0
    directory = b''.join(entries) + (chunk(tag, bytes(14)) if tag else b'')
    header = MAGIC + pack('<QI', 23, 0) + pack('<BQQ', 128, 0, 40 + len(payload))
    if zipped:
        encoded = zlib.compress(directory)
        return header + bytes(payload) + pack('<BQQ', 1, len(encoded), len(directory)) + encoded
    return header + bytes(payload) + pack('<BQ', 0, len(directory)) + directory


@pytest.mark.parametrize('timed', [False, True])
@pytest.mark.parametrize('zipped', [False, True])
@pytest.mark.parametrize('flags', [0, FLAG])
def test_notice_is_not_a_file_or_an_import_veto(monkeypatch, tmp_path, timed, zipped, flags):
    data = sample(monkeypatch, timed=timed, zipped=zipped, flags=flags)
    source = tmp_path / 'data.xp3'
    source.write_bytes(data)
    outcome = scan(tmp_path, providers, target_locale='pl')
    assert outcome.profile and validate_plan(outcome.profile) == ('vn_kirikiri',)
    assert (outcome.lines, outcome.images) == (1, 1)
    assert not outcome.public()['issues'] and not outcome.xp3_notes
    assert dict(outcome.profile.sources[0].archive.config) == CONFIG
    proof, = outcome.evidence
    assert proof['trials'] == 2 and proof['noop_sha256'] == sha256(data).hexdigest()
    assert proof['edited_sha256'] != proof['noop_sha256']
    codec, src, out = XP3ArchiveCodec(), BytesIO(data), BytesIO()
    index = codec.inspect(src, CONFIG)
    assert [m.name for m in index.members] == ['story.ks', 'art.png']
    edits = {m.key: BytesIO(raw) for m, raw in zip(index.members, (EDIT, NEW_PNG), strict=True)}
    codec.rebuild(src, index, edits, out, CONFIG)
    assert out.getvalue()[19:len(data)] == data[19:] and source.read_bytes() == data
    fresh = XP3ArchiveCodec()
    after = fresh.inspect(out, CONFIG)
    assert after.state.top_chunks[0] == index.state.top_chunks[0]
    assert after.state.top_chunks[0][2] is None
    for m, expected in zip(after.members, (EDIT, NEW_PNG), strict=True):
        assert m.state.flags == flags
        body = BytesIO()
        fresh.read_member(out, after, m.key, body, CONFIG)
        assert body.getvalue() == expected
    source.write_bytes(out.getvalue())
    assert scan(tmp_path, providers, target_locale='en').profile


@pytest.mark.parametrize('invalid', ['first', 'repeat', 'literal', 'length', 'overlap', 'checksum',
                                     'name', 'duplicate', 'shape', 'type', 'mixed'])
@pytest.mark.parametrize('flags', [0, FLAG])
def test_unverified_notice_or_member_is_rejected(monkeypatch, tmp_path, invalid, flags):
    data = sample(monkeypatch, invalid=invalid, flags=flags)
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(data), CONFIG)
    (tmp_path / 'data.xp3').write_bytes(data)
    result = scan(tmp_path, providers)
    assert not result.profile and not result.evidence and not result.witnesses
    if invalid == 'checksum':
        assert 'integrity' in result.xp3_notes
    assert 'story.ks' not in str(result.public())


def test_verify_notice_on_cache_hit_and_before_output(monkeypatch):
    data = sample(monkeypatch)
    codec = XP3ArchiveCodec()
    index = codec.inspect(BytesIO(data), CONFIG)
    altered = BytesIO(data[:41] + b'x' + data[42:])
    with pytest.raises(GameAssetError):
        codec.inspect(altered, CONFIG)
    output = BytesIO()
    with pytest.raises(GameAssetError):
        codec.read_member(altered, index, index.members[0].key, output, CONFIG)
    with pytest.raises(GameAssetError):
        codec.rebuild(altered, index, {}, output, CONFIG)
    assert not output.getvalue()


def test_unmapped_index_extension_is_separate_from_notice(monkeypatch, tmp_path):
    data = sample(monkeypatch, tag=b'Hxv4')
    (tmp_path / 'data.xp3').write_bytes(data)
    result = scan(tmp_path, providers)
    assert not result.profile and 'Hxv4' in result.xp3_indexes
    assert result.issues['unsupported'] and not result.issues['xp3_protected']
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(data), CONFIG)


def test_unknown_patch_still_prevents_import(monkeypatch, tmp_path):
    (tmp_path / 'data.xp3').write_bytes(sample(monkeypatch))
    (tmp_path / 'patch.xp3').write_bytes(b'unknown')
    outcome = scan(tmp_path, providers)
    assert not outcome.profile and 'patch_unknown' in outcome.xp3_notes
