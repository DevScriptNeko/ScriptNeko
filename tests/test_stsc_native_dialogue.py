# SPDX-License-Identifier: GPL-3.0-only
from struct import pack

import pytest

from plugins.vn_filename_texture.stsc import Stsc4, Stsc7
from scriptneko.sdk import FormatError


@pytest.mark.parametrize('codec', (Stsc4(), Stsc7()))
def test_stsc_appends_new_text_pointer_preserving_actor_and_native_branch(codec):
    head = codec.signature + bytes(codec.code_start - 12)
    name_width = codec.widths[0x4f]
    body_width = codec.widths[0x50]
    name_stop = len(head) + 1 + name_width
    body_stop = name_stop + 1 + body_width
    target = body_stop + 5
    code_end = target + 1
    pool = b'Alice\0Hello\\nworld\0'
    raw = (head + b'\x4f' + pack('<I', code_end) + bytes(name_width - 4)
           + b'\x50\0\0\0\0' + pack('<I', code_end + 6) + bytes(body_width - 8)
           + b'\x06' + pack('<I', target) + b'\x01' + pool)
    doc = codec.parse(raw, codec.config)
    unit, = doc.units
    assert unit.speaker == 'Alice'
    assert codec.render(doc, {}, codec.config) is raw
    with pytest.raises(FormatError, match='inline control sequences'):
        codec.render(doc, {unit.key: 'Lost break'}, codec.config)
    edited = codec.render(doc, {unit.key: 'Cześć\\nświecie'}, codec.config)
    fresh, = codec.parse(edited, codec.config).units
    assert (fresh.source, fresh.speaker) == ('Cześć\\nświecie', 'Alice')
    assert edited[body_stop:len(raw)] == raw[body_stop:]
