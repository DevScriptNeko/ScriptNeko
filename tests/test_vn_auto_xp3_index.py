"""XP3 directory variants, tested with local synthetic data only."""
from hashlib import sha256
from io import BytesIO
import struct
import zlib

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, NUL_VARIANT, NUL_PLAIN_VARIANT, PLAIN_VARIANT, XP3ArchiveCodec
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3, VARIANT as LEGACY
from plugins.vn_kirikiri.wee3_legacy_scenario import LegacyWee3Scenario, CONFIG, CONTINUATIONS
from scriptneko.sdk import GameAssetError
from scriptneko.vn_auto import kirikiri
from scriptneko.vn_auto.scan import scan
from test_rewrite_xp3 import fixture, chunk
from test_rewrite_xp3_metadata import NoPayload
from test_vn_auto_scan import providers
from test_vn_auto_xp3_plain import FILES, FLAG, EDIT, NEW_PNG, SCRIPT


def terminated(*, tails=(bytes(2), bytes(2)), flags=(0, 0), chain=False, zipped=False,
               files=FILES, bad=0, unknown=False, checksum=False):
    """Emit the fixtures without using the reader to construct the index."""
    raw = fixture(files, bad_checksum=checksum)
    base, = struct.unpack_from('<Q', raw, 11)
    payload = bytearray(raw[:base])
    pos = base + 9
    records = []
    for mark, tail in zip(flags, tails, strict=True):
        assert raw[pos:pos + 4] == b'File' and raw[pos + 12:pos + 16] == b'info'
        stop = pos + 12 + struct.unpack_from('<Q', raw, pos + 4)[0]
        end = pos + 24 + struct.unpack_from('<Q', raw, pos + 16)[0]
        info = bytearray(raw[pos + 24:end]) + tail
        struct.pack_into('<I', info, 0, mark)
        if bad and not records:
            struct.pack_into('<Q', info, 4, bad)
        entry = chunk(b'info', info) + raw[end:stop]
        if unknown:
            entry += chunk(b'abcd', b'other')
        records.append(chunk(b'File', entry))
        pos = stop
    if chain:
        payload += b'\x80' + bytes(8) + struct.pack('<Q', base + 17)
    body = b''.join(records)
    encoded = zlib.compress(body) if zipped else body
    payload += bytes([int(zipped)]) + struct.pack('<Q', len(encoded))
    if zipped:
        payload += struct.pack('<Q', len(body))
    return bytes(payload) + encoded


@pytest.mark.parametrize('flags', [(0, 0), (0, FLAG), (FLAG, 0), (FLAG, FLAG)])
@pytest.mark.parametrize('chain,zipped', [(False, False), (False, True), (True, False), (True, True)])
def test_exact_name_tail_roundtrips_with_flags_and_compression(tmp_path, flags, chain, zipped):
    raw = terminated(chain=chain, zipped=zipped, flags=flags)
    path = tmp_path / 'data.xp3'
    path.write_bytes(raw)
    report = scan(tmp_path, providers, target_locale='pl')
    assert report.profile and (report.lines, report.images) == (1, 1)
    assert report.evidence[0]['noop_sha256'] == sha256(raw).hexdigest()
    config = {'variant': NUL_PLAIN_VARIANT if any(flags) else NUL_VARIANT}
    assert dict(report.profile.sources[0].archive.config) == config
    assert path.read_bytes() == raw
    codec = XP3ArchiveCodec()
    source = BytesIO(raw)
    old = codec.inspect(source, config)
    output = BytesIO()
    codec.rebuild(source, old, {old.members[0].key: BytesIO(EDIT), old.members[1].key: BytesIO(NEW_PNG)},
                  output, config)
    fresh = XP3ArchiveCodec()
    new = fresh.inspect(output, config)
    assert fresh.metadata_summary(output)['terminal_nul_name_members'] == 2
    assert kirikiri.info_identity(new) == kirikiri.info_identity(old)
    assert [m.state.flags for m in new.members] == list(flags)
    for member, expected in zip(new.members, [EDIT, NEW_PNG], strict=True):
        body = BytesIO()
        fresh.read_member(output, new, member.key, body, config)
        assert body.getvalue() == expected


@pytest.mark.parametrize('tails', [(b'', bytes(2)), (b'\0', bytes(2)), (bytes(4), bytes(2)),
                                    (b'!\0', bytes(2)), (bytes(2), b''), (bytes(2), b'\0\0A\0')])
def test_mixed_or_unknown_names_never_read_member_bodies(tmp_path, tails):
    raw = terminated(tails=tails, flags=(FLAG, 0))
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(NoPayload(raw), {'variant': NUL_PLAIN_VARIANT})
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers)
    assert not result.profile and result.issues['xp3_protected'] == 1


@pytest.mark.parametrize('cfg,raw', [
    (NUL_VARIANT, fixture(FILES)), (NUL_PLAIN_VARIANT, fixture(FILES, flags=FLAG)),
    (NUL_VARIANT, terminated(flags=(0, FLAG))), (NUL_PLAIN_VARIANT, terminated()),
    (PLAIN_VARIANT, terminated(flags=(FLAG, FLAG))), (CHAIN_VARIANT, terminated()),
    (NUL_VARIANT, terminated(unknown=True)), (NUL_PLAIN_VARIANT, terminated(flags=(FLAG | 1, FLAG))),
    (NUL_VARIANT, terminated(files=[('bad\x00.ks', [(0, SCRIPT)]), FILES[1]])),
    (NUL_VARIANT, terminated(files=[('bad.ks', [(0, SCRIPT)]), ('BAD.KS', [(1, SCRIPT)])])),
])
def test_no_cross_variant_or_unknown_directory_admission(cfg, raw):
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(NoPayload(raw), {'variant': cfg})


def test_totals_mismatch_cannot_be_ignored_even_for_a_first_record(tmp_path):
    raw = terminated(flags=(0, FLAG), bad=910)
    with pytest.raises(GameAssetError) as fault:
        XP3ArchiveCodec().inspect(NoPayload(raw), {'variant': NUL_PLAIN_VARIANT})
    assert fault.value.code == 'index' and fault.value.location == 'xp3_segment_totals'
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers)
    assert not result.profile and not result.evidence
    assert result.public()['xp3_notes'] == ['sizes']
    assert result.issues['xp3_protected'] == 1


def test_overlong_component_is_diagnosed_without_name_disclosure(tmp_path):
    name = 'private' * 40 + '.ks'
    raw = terminated(files=[(name, [(1, SCRIPT)]), FILES[1]], flags=(0, FLAG))
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers)
    assert not result.profile and result.public()['xp3_notes'] == ['names']
    assert 'private' not in str(result.public())


def test_changed_name_tail_invalidates_cached_index_without_output():
    raw = terminated()
    cfg = {'variant': NUL_VARIANT}
    codec = XP3ArchiveCodec()
    index = codec.inspect(BytesIO(raw), cfg)
    changed = NoPayload(terminated(tails=(b'a\0', bytes(2))))
    output = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild(changed, index, {}, output, cfg)
    assert output.getvalue() == b''


@pytest.mark.parametrize('flags', [(0, 0), (FLAG, FLAG)])
def test_bad_checksum_still_rejects_plan(tmp_path, flags):
    (tmp_path / 'data.xp3').write_bytes(terminated(flags=flags, checksum=True))
    result = scan(tmp_path, providers)
    assert not result.evidence and not result.profile


def test_large_movie_handler_is_separate_and_requires_exact_directory():
    assets, _ = providers(('vn_kirikiri',))
    path, size = 'data.xp3', 1_805_628_836
    stream = NoPayload(fixture(FILES))
    for name, paths, length in [('other.xp3', [path], size), (path, [path, 'extra.xp3'], size),
                                (path, [path], size + 1)]:
        assert not kirikiri.legacy_media(name, paths, length, assets, stream, lambda: None)
    assert not stream.reads
    with pytest.raises(GameAssetError):
        kirikiri.legacy_media(path, [path], size, assets, stream, lambda: None)
    assert kirikiri.WEE3_CODEC == LegacyWee3IendXp3.codec_id
    LegacyWee3IendXp3.validate_config({'variant': LEGACY})


def test_legacy_dialogue_has_source_speaker_and_no_generic_tjs_reader():
    raw = '【Aster】Hello[p]\r\n'.encode('utf-16')
    b = kirikiri.binding('data.xp3', 'scene.ks', raw, frozenset(), legacy=True)
    assert b.config == CONTINUATIONS == {'variant': 'wee3-kag-visible-names-v2', 'encoding': 'utf-16-le'}
    assert CONFIG == {'variant': 'wee3-kag-visible-names-v1', 'encoding': 'utf-16-le'}
    previous, = LegacyWee3Scenario().parse(raw, CONFIG).units
    assert (previous.source, previous.speaker) == ('Hello', 'Aster')
    unit, = LegacyWee3Scenario().parse(raw, b.config).units
    assert (unit.source, unit.speaker) == ('Hello', 'Aster')
    assert not kirikiri.member_candidate('data.xp3', 'main/tipsdata.tjs')
    assert not kirikiri.binding('data.xp3', 'other.tjs', b'@p', frozenset(), legacy=True)
    tips = kirikiri.binding('data.xp3', 'main/tipsdata.tjs', b'', frozenset(), legacy=True)
    assert tips.codec_id == 'vn_kirikiri:wee3-legacy-tips'
