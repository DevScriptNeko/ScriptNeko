"""Independent synthetic fixtures for plain timestamped XP3 records.

Public framing observations pinned in the accompanying format notes.
Mixed segments exercise the original engine model independently of the writer.
"""
from hashlib import sha256
from io import BytesIO
from struct import pack
import zlib

import pytest

from plugins.vn_kirikiri.archive import MAGIC, NUL_VARIANT, VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto.scan import scan
from test_rewrite_xp3 import chunk
from test_rewrite_xp3_metadata import NoPayload
from test_vn_auto_scan import providers
from test_vn_auto_xp3_plain import EDIT, NEW_PNG, PNG, SCRIPT

CONFIG = {'variant': NUL_VARIANT}
TIMES = (bytes(8), pack('<Q', 1735488000000))


def synthetic(*, compressed=True, mixed=False, mutate='', timestamped=True, terminated=True):
    data = bytearray(MAGIC + bytes(8))
    records = []
    for i, (name, contents) in enumerate((('story.ks', SCRIPT), ('art.png', PNG))):
        name_bytes = name.encode('utf-16-le')
        parts = [(0 if i else 1, contents)]
        if mixed:
            parts = [(0, contents[:7]), (1, contents[7:])]
        start = len(data)
        segments = bytearray()
        for method, plain in parts:
            encoded = zlib.compress(plain, 9) if method else plain
            segments += pack('<IQQQ', method, len(data), len(plain), len(encoded))
            data += encoded
        info = pack('<IQQH', 0, len(contents), len(data) - start, len(name_bytes) // 2)
        time = chunk(b'time', TIMES[i]) if timestamped else b''
        rest = (chunk(b'adlr', pack('<I', zlib.adler32(contents))) +
                chunk(b'segm', bytes(segments)) + chunk(b'info', info + name_bytes + (bytes(2) if terminated else b'')))
        if i:
            if mutate == 'duplicate':
                time *= 2
            elif mutate == 'short':
                time = chunk(b'time', bytes(7))
            elif mutate == 'long':
                time = chunk(b'time', bytes(9))
            elif mutate == 'foreign':
                time += chunk(b'EXTR', bytes(8))
            elif mutate == 'reordered':
                time, rest = b'', rest + time
            elif mutate == 'partial':
                time = b''
        records.append(chunk(b'File', time + rest))
    directory = b''.join(records)
    data[11:19] = pack('<Q', len(data))
    if compressed:
        payload = zlib.compress(directory, 9)
        return bytes(data) + pack('<BQQ', 1, len(payload), len(directory)) + payload
    return bytes(data) + pack('<BQ', 0, len(directory)) + directory


@pytest.mark.parametrize('compressed', [False, True])
@pytest.mark.parametrize('timestamped,mixed', [(True, False), (False, True)])
def test_timed_or_mixed_plain_entries(tmp_path, compressed, timestamped, mixed):
    raw = synthetic(compressed=compressed, mixed=mixed, timestamped=timestamped)
    path = tmp_path / 'data.xp3'
    path.write_bytes(raw)
    report = scan(tmp_path, providers, target_locale='pl')
    assert report.profile and (report.lines, report.images) == (1, 1)
    assert report.evidence[0]['noop_sha256'] == sha256(raw).hexdigest()
    assert dict(report.profile.sources[0].archive.config) == CONFIG
    codec, source = XP3ArchiveCodec(), BytesIO(raw)
    assert not codec.metadata_summary(NoPayload(raw))['unknown_chunks']
    index = codec.inspect(source, CONFIG)
    out = BytesIO()
    codec.rebuild(source, index, {}, out, CONFIG)
    assert out.getvalue() == raw
    for new_data in ((EDIT, PNG), (EDIT, NEW_PNG)):
        out = BytesIO()
        edits = {m.key: BytesIO(b) for m, b in zip(index.members, new_data, strict=True)}
        codec.rebuild(source, index, edits, out, CONFIG)
        fresh = XP3ArchiveCodec()
        reloaded = fresh.inspect(out, CONFIG)
        assert len(reloaded.members) == 2
        for i, m in enumerate(reloaded.members):
            body = BytesIO()
            fresh.read_member(out, reloaded, m.key, body, CONFIG)
            assert body.getvalue() == new_data[i]
            times = [value for tag, value, _ in m.state.chunks if tag == b'time']
            assert times == ([TIMES[i]] if timestamped else [])
            if mixed and new_data[i] == PNG:
                assert [s.method for s in m.state.segments] == [0, 1]
    assert path.read_bytes() == raw


@pytest.mark.parametrize('bad', ['short', 'long', 'duplicate', 'foreign', 'reordered', 'partial'])
def test_timed_entries_reject_noncanonical_layout_before_payload(bad):
    raw = synthetic(mutate=bad)
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(NoPayload(raw), CONFIG)


@pytest.mark.parametrize('compressed', [False, True])
@pytest.mark.parametrize('mixed', [False, True])
def test_plain_time_without_extra_name_terminator(tmp_path, compressed, mixed):
    raw = synthetic(terminated=False, compressed=compressed, mixed=mixed)
    path = tmp_path / 'data.xp3'
    path.write_bytes(raw)
    report = scan(tmp_path, providers, target_locale='pl')
    assert report.profile and (report.lines, report.images) == (1, 1)
    assert report.evidence[0]['noop_sha256'] == sha256(raw).hexdigest()
    config = {'variant': VARIANT}
    codec, src, out = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
    assert not codec.metadata_summary(NoPayload(raw))['unknown_chunks']
    index = codec.inspect(src, config)
    updated = (EDIT, NEW_PNG)
    edits = {m.key: BytesIO(data) for m, data in zip(index.members, updated, strict=True)}
    codec.rebuild(src, index, edits, out, config)
    fresh = XP3ArchiveCodec()
    result = fresh.inspect(out, config)
    for i, member in enumerate(result.members):
        body = BytesIO()
        fresh.read_member(out, result, member.key, body, config)
        assert body.getvalue() == updated[i]
        assert member.state.chunks[0][:2] == (b'time', TIMES[i])
        assert member.state.chunks[-1][1][20:] == index.members[i].state.chunks[-1][1][20:]
    assert len(result.members) == 2 and path.read_bytes() == raw


@pytest.mark.parametrize('bad', ['short', 'long', 'duplicate', 'foreign', 'reordered', 'partial'])
def test_noncanonical_time_without_terminator_cannot_be_edited(bad):
    raw = synthetic(terminated=False, mutate=bad)
    codec, src, out = XP3ArchiveCodec(), BytesIO(raw), BytesIO()
    config = {'variant': VARIANT}
    index = codec.inspect(src, config)
    assert index.state.unknown
    with pytest.raises(GameAssetError):
        codec.rebuild(src, index, {index.members[0].key: BytesIO(EDIT)}, out, config)
    assert out.getvalue() == b''
