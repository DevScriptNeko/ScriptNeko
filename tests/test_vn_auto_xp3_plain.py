"""Only synthetic, already plain data. No game code or assets."""
from hashlib import sha256
from io import BytesIO
import struct

import pytest

from plugins.vn_kirikiri.archive import CHAIN_VARIANT, VARIANT, XP3ArchiveCodec
from plugins.vn_kirikiri import tlg5
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto.scan import scan, validate_plan
from test_rewrite_xp3 import fixture, chain_fixture
from test_vn_auto_scan import providers

FLAG = 0x80000000
CONFIG = {'variant': 'standard-flagged-plain-v1'}
SCRIPT = '*start\r\nこんにちは[p]\r\n'.encode('utf-8-sig')
EDIT = '*start\r\nCześć[p]\r\n'.encode('utf-8-sig')
PNG = encode_rgba_png(1, 1, bytes([10, 20, 30, 255]))
NEW_PNG = encode_rgba_png(1, 1, bytes([30, 20, 10, 255]))
FILES = [('story.ks', [(1, SCRIPT)]), ('art.png', [(0, PNG)])]


def mixed():
    raw = bytearray(chain_fixture([FILES, [('keep.bin', [(1, b'keep')])]], [False, True]))
    pos = struct.unpack_from('<Q', raw, 11)[0] + 9
    for _ in FILES:
        assert raw[pos:pos + 4] == b'File' and raw[pos + 12:pos + 16] == b'info'
        struct.pack_into('<I', raw, pos + 24, FLAG)
        pos += 12 + struct.unpack_from('<Q', raw, pos + 4)[0]
    return bytes(raw)


@pytest.mark.parametrize('variant', [VARIANT, CHAIN_VARIANT])
def test_existing_profiles_keep_original_flag_rule(variant):
    with pytest.raises(GameAssetError) as error:
        XP3ArchiveCodec().inspect(BytesIO(fixture(FILES, flags=FLAG)), {'variant': variant})
    assert error.value.code == 'protected'


def test_mixed_chain_reopens_in_fresh_codec_and_preserves_every_flag():
    raw = mixed()
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    assert [m.state.flags for m in index.members] == [FLAG, FLAG, 0]
    unchanged = BytesIO()
    codec.rebuild(source, index, {}, unchanged, CONFIG)
    assert raw == unchanged.getvalue()
    changed = BytesIO()
    codec.rebuild(source, index, {index.members[0].key: BytesIO(EDIT),
                                  index.members[1].key: BytesIO(NEW_PNG)}, changed, CONFIG)
    assert source.getvalue() == raw
    fresh = XP3ArchiveCodec()
    rebuilt = fresh.inspect(changed, CONFIG)
    assert [m.state.flags for m in rebuilt.members] == [FLAG, FLAG, 0]
    assert [b.flag for b in rebuilt.state.blocks] == [0x80, 1]
    result = []
    for member in rebuilt.members:
        body = BytesIO()
        fresh.read_member(changed, rebuilt, member.key, body, CONFIG)
        result.append(body.getvalue())
    assert result == [EDIT, NEW_PNG, b'keep']
    assert decode_png_rgba(result[1]) == (1, 1, bytes([30, 20, 10, 255]))


@pytest.mark.parametrize('zipped', [True, False])
def test_flagged_plain_kag_and_png_use_real_scanner(tmp_path, zipped):
    path = tmp_path / 'data.xp3'
    raw = fixture(FILES, flags=FLAG, zipped_index=zipped)
    path.write_bytes(raw)
    result = scan(tmp_path, providers, target_locale='pl')
    assert result.profile and validate_plan(result.profile) == ('vn_kirikiri',)
    assert dict(result.profile.sources[0].archive.config) == CONFIG
    assert (result.lines, result.images, result.speaker_lines) == (1, 1, 0)
    assert not result.public()['issues']
    proof, = result.evidence
    assert proof['trials'] == 2 and proof['noop_sha256'] == sha256(raw).hexdigest()
    assert proof['edited_sha256'] != proof['noop_sha256']
    assert path.read_bytes() == raw


@pytest.mark.parametrize('encoding', ['utf-16', 'cp932', 'utf-8-sig'])
def test_plain_japanese_encodings_and_tlg5(tmp_path, encoding):
    text = '*intro\r\n@image storage=art.tlg\r\n短い台詞です[p]\r\n'.encode(encoding)
    pixels = bytes([5, 6, 7, 255])
    art = tlg5.encode(tlg5.Native(1, 1, 1, False, pixels), pixels)
    raw = fixture([('scene.ks', [(1, text)]), ('art.tlg', [(1, art)])], flags=FLAG)
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers, target_locale='ja')
    assert result.profile and (result.lines, result.images) == (1, 1)
    if encoding == 'cp932':
        other = scan(tmp_path, providers, target_locale='pl')
        assert not other.profile and other.issues['encoding']


@pytest.mark.parametrize('name,payload', [
    ('extra.ks', b'\x00[p]\xff'), ('extra.ks', b'No script syntax here'),
    ('extra.ks', b'not valid[syntax'), ('art2.png', PNG[:24]), ('art2.png', PNG + b'junk'),
    ('art2.tlg', b'TLG5.0\x00raw\x1a\x04'), ('extra.bin', SCRIPT), ('../bad.ks', SCRIPT),
    ('STORY.KS', SCRIPT), ('extra.ks', b'@p\n'), ('extra.png', SCRIPT),
    ('extra.ks', b'; [p]\nordinary text'), ('extra.ks', b'*intro|[p]\nordinary text'),
    ('extra.ks', b'@iscript\n[p]\n@endscript\nordinary text'),
    ('extra.ks', b'[macro][p][endmacro]\nordinary text'),
    ('extra.ks', b'[custom value="[p]"]\nordinary text'),
    ('extra.ks', b'[[p]\nordinary text'), ('extra.ks', b'[p?]\nordinary text'),
])
def test_even_one_unverified_marker_rejects_archive(tmp_path, name, payload):
    raw = fixture([*FILES, (name, [(1, payload)])], flags=FLAG)
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(raw), CONFIG)
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers)
    assert not result.profile and result.issues['xp3_protected'] == 1
    assert not result.witnesses and not result.evidence


@pytest.mark.parametrize('options', [
    {'flags': 0}, {'flags': FLAG | 1}, {'flags': FLAG, 'unknown': True},
    {'flags': FLAG, 'bad_checksum': True}, {'flags': FLAG, 'index_flag': 3},
])
def test_flag_only_mode_rejects_unexpected_layout(options):
    raw = fixture(FILES, **options)
    with pytest.raises(GameAssetError):
        XP3ArchiveCodec().inspect(BytesIO(raw), CONFIG)


def test_same_metadata_never_licenses_different_payload_or_a_bad_edit():
    raw = fixture([('story.ks', [(0, SCRIPT)])], flags=FLAG)
    source, codec = BytesIO(raw), XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    key = index.members[0].key
    output = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {key: BytesIO(b'\x00unknown')}, output, CONFIG)
    assert not output.getvalue()
    changed = BytesIO(raw[:19] + bytes(len(SCRIPT)) + raw[19 + len(SCRIPT):])
    with pytest.raises(GameAssetError):
        codec.inspect(changed, CONFIG)
    with pytest.raises(GameAssetError):
        codec.read_member(changed, index, key, output, CONFIG)
    assert not output.getvalue()
    with pytest.raises(GameAssetError):
        codec.rebuild(changed, index, {}, output, CONFIG)
    assert not output.getvalue()


@pytest.mark.parametrize('rival', [fixture([FILES[0]]), fixture(flags=FLAG), b'not an XP3'])
def test_competing_or_unreadable_directory_does_not_authorize_new_plan(tmp_path, rival):
    (tmp_path / 'data.xp3').write_bytes(fixture(FILES, flags=FLAG))
    (tmp_path / 'patch.xp3').write_bytes(rival)
    result = scan(tmp_path, providers, target_locale='pl')
    assert not result.profile
    assert result.issues['ambiguous'] or result.issues['xp3_protected'] or result.issues['unsupported']


@pytest.mark.parametrize('script', [b'Hello[p]', 'あい[p]'.encode('utf-8')])
def test_readable_but_ambiguous_source_cannot_establish_encoding(tmp_path, script):
    script.decode('cp932')
    (tmp_path / 'data.xp3').write_bytes(fixture([('scene.ks', [(1, script)])], flags=FLAG))
    result = scan(tmp_path, providers, target_locale='pl')
    assert not result.profile and result.issues['unsupported']


def test_workspace_budget_rejects_replacement_before_consuming_it():
    class Oversized(BytesIO):
        def tell(self):
            return 128 * 1024**2 if super().tell() else 0

        def read(self, size=-1):
            pytest.fail('replacement read before checking aggregate size')

    source, codec = BytesIO(mixed()), XP3ArchiveCodec()
    index = codec.inspect(source, CONFIG)
    with pytest.raises(GameAssetError) as error:
        codec.rebuild(source, index, {index.members[-1].key: Oversized(b'a')}, BytesIO(), CONFIG)
    assert error.value.code == 'limit'


def test_no_partial_profile_when_a_second_marked_script_has_no_binding(tmp_path):
    raw = fixture([*FILES, ('system/config.ks', [(0, SCRIPT)])], flags=FLAG)
    (tmp_path / 'data.xp3').write_bytes(raw)
    result = scan(tmp_path, providers, target_locale='pl')
    assert not result.profile and result.issues['unsupported']
    assert not result.evidence


def test_scanner_detects_lost_marker_even_if_both_payloads_roundtrip(tmp_path):
    assets, formats = providers(('vn_kirikiri',))
    rebuild = assets.rebuild

    def loses_one_flag(codec, source, index, replacements, output, config):
        rebuild(codec, source, index, replacements, output, config)
        if replacements:
            output.seek(11)
            directory, = struct.unpack('<Q', output.read(8))
            output.seek(directory + 9 + 24)
            output.write(bytes(4))

    assets.rebuild = loses_one_flag
    (tmp_path / 'data.xp3').write_bytes(fixture(FILES, flags=FLAG))
    result = scan(tmp_path, lambda _: (assets, formats), target_locale='pl')
    assert not result.profile and result.issues['roundtrip']
    assert not result.evidence
