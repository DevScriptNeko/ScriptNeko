from io import BytesIO
from struct import pack, pack_into

import pytest

from plugins.vn_luca.checksum import XXH64
from plugins.vn_luca.kanon_cg import CONFIG, KanonCgArchive
from plugins.vn_luca.loopers_pak import (
    DESCRIPTOR,
    HASH_IMAGE_CONFIG,
    HEADER,
    LoopersPak,
)
from scriptneko.sdk import GameAssetError


def fixture(*, cyclic=False, auxiliary=120):
    count = 143
    names = b"".join(f"owned-{i}".encode() + b"\0" for i in range(count))
    names_at = 64 + count * 8
    first = names_at + len(names)
    positions = (first, first + count, first + 3 * count, first + 11 * count)
    meta_size = (positions[-1] + count * 2 + 2047) // 2048 * 2048
    data = bytearray(meta_size + count * 2048)
    data[:34] = HEADER.pack(meta_size, count, 1001, 2048, 0, 0, 0, 0, 4, 6)
    for i, (kind, width) in enumerate(((3, 1), (4, 2), (10, 8), (1, 2))):
        data[34 + 6 * i : 40 + 6 * i] = DESCRIPTOR.pack(kind, width, positions[i])
    pack_into("<I", data, 60, names_at)
    data[names_at : names_at + len(names)] = names
    payload = b"CZ4\0" + pack("<IHHH", 28, 1, 1, 32) + bytes(14) + b"owned-pixels"
    for i in range(count):
        at = meta_size + i * 2048
        pack_into("<II", data, 64 + i * 8, at // 2048, len(payload))
        data[at : at + len(payload)] = payload
        pack_into("<H", data, positions[1] + i * 2, auxiliary)
        pack_into("<Q", data, positions[2] + i * 8, XXH64().update(payload).intdigest())
    pack_into("<H", data, positions[3] + 2, 1001)
    if cyclic:
        pack_into("<H", data, positions[3], 1002)
    return bytes(data), positions


def test_additive_variant_keeps_legacy_opaque_and_native_metadata():
    raw, positions = fixture()
    source, codec = BytesIO(raw), KanonCgArchive()
    legacy = LoopersPak().inspect(BytesIO(raw), HASH_IMAGE_CONFIG)
    assert all(m.name.startswith("opaque/") for m in legacy.members)
    index = codec.inspect(source, CONFIG)
    assert len(index.members) == 143 and all(
        m.name.startswith("cz4/") for m in index.members
    )
    output = BytesIO()
    codec.rebuild(source, index, {}, output, CONFIG)
    assert output.getvalue() == raw
    original = BytesIO()
    codec.read_member(source, index, index.members[0].key, original, CONFIG)
    edited = original.getvalue()[:-1] + b"!"
    changed = BytesIO()
    codec.rebuild(
        source, index, {index.members[0].key: BytesIO(edited)}, changed, CONFIG
    )
    fresh = codec.inspect(changed, CONFIG)
    result = BytesIO()
    codec.read_member(changed, fresh, fresh.members[0].key, result, CONFIG)
    assert result.getvalue() == edited
    for start, width in ((positions[0], 1), (positions[1], 2), (positions[3], 2)):
        assert (
            changed.getvalue()[start : start + 143 * width]
            == raw[start : start + 143 * width]
        )
    assert source.getvalue() == raw


@pytest.mark.parametrize("options", [{"cyclic": True}, {"auxiliary": 241}])
def test_reject_unqualified_links_and_auxiliary(options):
    raw, _ = fixture(**options)
    with pytest.raises(GameAssetError):
        KanonCgArchive().inspect(BytesIO(raw), CONFIG)


def test_exact_config_rejects_non_mapping():
    with pytest.raises(GameAssetError):
        KanonCgArchive().validate_config(None)
