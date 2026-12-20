# SPDX-License-Identifier: GPL-3.0-only

from struct import pack, unpack_from

import pytest

from plugins.vn_gamemaker_txtr.birth_format import BirthVngen, CONFIG, projection
from scriptneko.sdk import FormatError


def sample():
    base = 1234
    s = b'Hello [b]world[/b].'
    unused = b'Ari'
    first = 12
    second = first + 5 + len(s)
    body = pack('<III', 2, base + first, base + second)
    body += pack('<I', len(s)) + s + b'\0' + pack('<I', len(unused)) + unused + b'\0'
    return projection(base, ((0, len(s), 'Ari'),), body)


def test_fixed_utf8_edit_preserves_native_offsets_and_actor_link():
    codec = BirthVngen()
    raw = sample()
    source = codec.parse(raw, CONFIG)
    unit, = source.units
    assert unit.speaker == 'Ari'
    assert codec.render(source, {}, CONFIG) == raw
    edited = codec.render(source, {unit.key: 'Ż [b]x[/b].'}, CONFIG)
    assert len(edited) == len(raw)
    native = source.state[0]
    assert edited[:native + 12] == raw[:native + 12]
    assert edited[-8:] == raw[-8:]
    assert unpack_from('<I', edited, native + 12)[0] == len('Ż [b]x[/b].'.encode('utf-8'))
    result, = codec.parse(edited, CONFIG).units
    assert result.source == 'Ż [b]x[/b].' and result.speaker == unit.speaker
    with pytest.raises(FormatError):
        codec.render(source, {unit.key: 'Żółty [b]tekst nie zmieści się[/b].'}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(source, {unit.key: 'Missing markup.'}, CONFIG)
