# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from struct import pack

import pytest

from plugins.vn_innocent_grey import iga, scenes
from scriptneko.sdk import FormatError


def literal(body, opaque=b''):
    data = body.encode('cp932')
    data += bytes(4 - (len(data) + len(opaque)) % 4) + opaque
    return bytes((0, 4, 0, len(data))) + data


def test_flowers_scene_edit_relocates_normal_and_table_branches_preserving_actor():
    content = literal('＃Alice') + b'\x0c\x08' + bytes(6)
    content += b'\x27\x08' + bytes(5) + b'\x03abc'
    content += literal('Hello', b'\x8e\x01')
    stop = 84 + len(content) + 8
    table = b'\x60\x54\0\0' + pack('<I', stop) + bytes(76)
    raw = table + content + b'\x0d\x08\0\0' + pack('<I', stop) + b'\x01\x04\0\0'
    codec = scenes.FlowersScript()
    doc = codec.parse(raw, scenes.CONFIG)
    unit, = doc.units
    assert unit.speaker == 'Alice'
    assert codec.render(doc, {}, scenes.CONFIG) is raw
    with pytest.raises(FormatError, match='representable in CP932'):
        codec.render(doc, {unit.key: 'Zażółć'}, scenes.CONFIG)

    edited = codec.render(doc, {unit.key: 'Another sentence'}, scenes.CONFIG)
    fresh = codec.parse(edited, scenes.CONFIG)
    assert fresh.units[0].source == 'Another sentence'
    assert fresh.units[0].speaker == 'Alice'
    commands, spans = fresh.state
    assert commands[0].jumps == ((4, commands[-1].start),)
    assert commands[-2].jumps == ((4, commands[-1].start),)
    assert spans[0][1].endswith(b'\x8e\x01')
    twice = codec.render(fresh, {unit.key: 'Later'}, scenes.CONFIG)
    assert codec.parse(twice, scenes.CONFIG).units[0].speaker == 'Alice'


def test_iga_rebuild_keeps_original_payload_and_member_wire_representation():
    a, b = b'abc', b'five!'
    directory = b''.join(iga.packed(x) for x in (0, 0, len(a), 3, len(a), len(b)))
    names = bytes((x << 1) | 1 for x in b'a.sb.x')
    header = b'IGA0abcd\x02\0\0\0\x02\0\0\0'
    body = iga.encoded_block(a, iga.REVERSED, 0) + iga.encoded_block(b, iga.MASK, 0)
    raw = header + iga.packed(len(directory)) + directory + iga.packed(len(names)) + names + body
    codec, source = iga.IgaArchive(), BytesIO(raw)
    idx = codec.inspect(source, iga.CONFIG)
    unchanged = BytesIO()
    codec.rebuild(source, idx, {}, unchanged, iga.CONFIG)
    assert unchanged.getvalue() == raw
    changed = BytesIO()
    codec.rebuild(source, idx, {idx.members[0].key: BytesIO(b'replacement')}, changed, iga.CONFIG)
    fresh = codec.inspect(changed, iga.CONFIG)
    assert changed.getvalue()[fresh.state.body:fresh.state.body + len(body)] == body
    for member, wanted in zip(fresh.members, (b'replacement', b), strict=True):
        out = BytesIO()
        codec.read_member(changed, fresh, member.key, out, iga.CONFIG)
        assert out.getvalue() == wanted
