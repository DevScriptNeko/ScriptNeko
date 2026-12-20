# SPDX-License-Identifier: GPL-3.0-only

from io import BytesIO
from struct import pack
import zlib

import pytest

from plugins.vn_yox_plain.archive import ALIGN, HEADER, RECORD, SIGNATURE, VARIANT, ZLIB, YoxArchive
from plugins.vn_yox_plain.sce import CONFIG, MAGIC, MusicusSce
from scriptneko.sdk import FormatError, GameAssetError


def script():
    setup = b'\x05' + b''.join(pack('<BI', 1, n) for n in (4, 20, 0xffffffff))
    voice = b'\x01' + pack('<BI', 1, 147)
    message = b'\x3f' + pack('<BI', 64, 0)
    code = setup + voice + message * 2 + b'\x0d'
    pool = b'Hello@P\0'
    return MAGIC + pack('<III', len(code), len(pool), 4) + b'\0' * 28 + code + pool + b'\0' * 4


def test_sce_literal_edit_keeps_shared_original_and_direct_voice_link():
    codec = MusicusSce()
    before = codec.parse(script(), CONFIG)
    first, second = before.units
    assert first.speaker == 'Voice group 04'
    assert second.speaker is None
    assert codec.render(before, {}, CONFIG) == script()
    edited = codec.render(before, {first.key: 'Expanded text@P'}, CONFIG)
    result = codec.parse(edited, CONFIG)
    assert [(u.source, u.speaker) for u in result.units] == [('Expanded text@P', first.speaker), ('Hello@P', None)]
    with pytest.raises(FormatError):
        codec.render(before, {first.key: 'Removed control'}, CONFIG)


def test_yox_opaque_wire_passes_through_without_edit_permission():
    codec = YoxArchive()
    config = {'variant': VARIANT, 'kind': 'script'}
    original = script()
    body = HEADER.pack(ZLIB, len(original), 0) + zlib.compress(original)
    opaque = b'opaque test data'
    pos, directory = ALIGN * 2, ALIGN * 3
    raw = HEADER.pack(SIGNATURE, directory, 2).ljust(ALIGN, b'\0')
    raw += body.ljust(ALIGN, b'\0') + opaque.ljust(ALIGN, b'\0')
    raw += RECORD.pack(ALIGN, len(body), 9, 0) + RECORD.pack(pos, len(opaque), 9, 0) + b'\x55' * 24
    source = BytesIO(raw)
    index = codec.inspect(source, config)
    output = BytesIO()
    codec.read_member(source, index, index.members[1].key, output, config)
    assert output.getvalue() == opaque
    rebuilt = BytesIO()
    codec.rebuild(source, index, {}, rebuilt, config)
    assert rebuilt.getvalue() == raw
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {index.members[1].key: BytesIO(original)}, BytesIO(), config)
