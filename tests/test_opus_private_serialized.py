# SPDX-License-Identifier: GPL-3.0-only
"""Large private physical records must not become oversized public indices."""
from io import BytesIO
from struct import pack_into
import pytest

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT
from plugins.vn_unity_container.opus_private_serialized import OpusPrivateSerialized, UNITY
from tests.test_rewrite_unity_serialized import fixture, texture

CONFIG = {'variant': VARIANT, 'unity_version': UNITY}


def test_over_100k_physical_records_noop_edit_and_opaque_preservation():
    pixels = texture(unity_version=UNITY)
    objects = [(1, 28, pixels)] + [(i, 49, b'owned opaque') for i in range(2, 100004)]
    raw, _, _ = fixture(objects, version=22, unity_version=UNITY)
    codec = OpusPrivateSerialized()
    with pytest.raises(GameAssetError):
        SerializedArchiveCodec().inspect(BytesIO(raw), CONFIG)
    source = BytesIO(raw)
    index = codec.inspect(source, CONFIG)
    assert len(index.state.records) == 100003
    assert len(index.members) == 1
    noop = BytesIO()
    codec.rebuild(source, index, {}, noop, CONFIG)
    assert noop.getvalue() == raw
    changed = pixels[:-4] + bytes((73, 89, 113, 191))
    output = BytesIO()
    codec.rebuild(source, index, {index.members[0].key: BytesIO(changed)}, output, CONFIG)
    rebuilt = output.getvalue()
    fresh = codec.inspect(BytesIO(rebuilt), CONFIG)
    assert len(fresh.state.records) == len(index.state.records)
    assert [(m.key, m.name) for m in fresh.members] == [(m.key, m.name) for m in index.members]
    member = fresh.members[0]
    at = fresh.state.data_offset + member.state.relative_offset
    assert rebuilt[at:at + member.size] == changed
    assert rebuilt[index.state.data_offset:len(raw)] == raw[index.state.data_offset:]
    assert fresh.state.records[1:] == index.state.records[1:]
    source.seek(index.state.data_offset + index.state.records[-1].relative_offset)
    source.write(b'X')
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {}, BytesIO(), CONFIG)


def test_exact_variant_duplicate_ids_and_200k_physical_cap():
    raw, _, _ = fixture([(1, 28, texture(unity_version=UNITY)), (2, 49, b'owned')],
                        version=22, unity_version=UNITY)
    codec = OpusPrivateSerialized()
    index = codec.inspect(BytesIO(raw), CONFIG)
    changed = bytearray(raw)
    pack_into('<q', changed, index.state.records[1].offset_field - 8, 1)
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(changed), CONFIG)
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(raw), dict(CONFIG, unity_version='2020.3.40f1'))
    records = [(i, 49, b'') for i in range(200001)]
    over, _, _ = fixture(records, version=22, unity_version=UNITY)
    with pytest.raises(GameAssetError):
        codec.inspect(BytesIO(over), CONFIG)
