# SPDX-License-Identifier: GPL-3.0-only

import pytest

from plugins.vn_nosleep_msgpack.binary import pack_literal, string
from plugins.vn_nosleep_msgpack.linked_text import CONFIG, LinkedText, projection
from plugins.vn_nosleep_msgpack.psync_code import HEADER, speaker_links
from scriptneko.sdk import FormatError


def packed(value):
    if value is None:
        return b'\xc0'
    if type(value) is int:
        if -32 <= value <= 127:
            return bytes((value & 255,))
        return b'\xce' + value.to_bytes(4, 'big')
    if type(value) is str:
        return string(value)
    if type(value) is dict:
        return bytes((0x80 + len(value),)) + b''.join(string(k) + packed(v) for k, v in value.items())
    return bytes((0x90 + len(value),)) + b''.join(packed(v) for v in value)


def synthetic_talk():
    role = b'\xe0\x17' + packed({'type': 'CharaId', 'value': 4})
    label = b'\xe0\x0c' + packed({'text': None, 'label': 'Scene:001_001'})
    constants = b'\xa6values\x93' + string('Talk') + role + label
    rows = [(9, 0, -1), (9, 1, -1), (9, 2, -1), (29, 0, 2), (47, -1, -1)]
    bytecode = b'\xa5codes\x95' + b''.join(packed(v) for row in rows for v in row)
    body = b'\x81\xa9typeInfos\x81\xa5Scene\x82\xa7methods\x81\xa5Start\x81'
    return packed({'timeStamp': None, **HEADER}) + pack_literal(body + bytecode + constants)


def test_native_actor_and_text_literal_link():
    assert speaker_links(synthetic_talk()) == {('Scene', '001_001'): {4}}


def test_projection_preserves_character_and_other_native_text():
    codec = LinkedText()
    native = packed({'001_001': 'Hello', '001_002': 'Goodbye'})
    raw = projection(native, {'001_001': 'Ari'})
    old = codec.parse(raw, CONFIG)
    first, second = old.units
    assert first.speaker == 'Ari' and second.speaker is None
    assert codec.render(old, {}, CONFIG) == raw
    modified = codec.render(old, {first.key: 'Cześć'}, CONFIG)
    new, unchanged = codec.parse(modified, CONFIG).units
    assert new.source == 'Cześć' and new.speaker == 'Ari'
    assert unchanged == second
    with pytest.raises(FormatError):
        codec.parse(projection(native, {'001_009': 'Ari'}), CONFIG)

def test_native_export_rejects_duplicate_output_before_any_write(monkeypatch):
    from io import BytesIO
    from plugins.vn_nosleep_msgpack.linked_package import LinkedPackage
    from scriptneko.sdk import ArchiveIndex, GameAssetError

    codec = LinkedPackage()
    index = ArchiveIndex(codec.codec_id, (), None)
    originals = {'a': b'first', 'b': b'second'}
    monkeypatch.setattr(codec, 'current', lambda *args: (index, originals, {}))
    sources = {name: BytesIO(data) for name, data in originals.items()}
    destination = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild(sources, index, {}, {'a': destination, 'b': destination}, {}, context=None)
    assert destination.getvalue() == b''


def test_native_export_detects_other_handle_to_original(tmp_path, monkeypatch):
    from plugins.vn_nosleep_msgpack.linked_package import LinkedPackage
    from scriptneko.sdk import ArchiveIndex, GameAssetError

    codec = LinkedPackage()
    index = ArchiveIndex(codec.codec_id, (), None)
    path = tmp_path / 'native.bin'
    path.write_bytes(b'original')
    monkeypatch.setattr(codec, 'current', lambda *args: (index, {'a': b'original'}, {}))
    with path.open('rb') as original, path.open('r+b') as destination:
        with pytest.raises(GameAssetError):
            codec.rebuild({'a': original}, index, {}, {'a': destination}, {}, context=None)
    assert path.read_bytes() == b'original'
