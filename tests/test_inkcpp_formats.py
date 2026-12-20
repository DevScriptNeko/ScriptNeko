# SPDX-License-Identifier: GPL-3.0-only

import struct

import pytest

from plugins.vn_inkcpp.until_then import CONFIG, MAGIC, UntilThenInk, parse_layout
from scriptneko.sdk import FormatError


def story():
    tag = b'characters: {"Mira":"mira_id"}\0'
    pool = tag + b'Mira: Hi [pause].\0'
    directory = struct.pack('<III', 0xffffffff, 0, 0xffffffff)
    directory += struct.pack('<I', 0xffffffff)
    code = struct.pack('<BBI', 10, 0, 0) + struct.pack('<BBI', 0, 0, len(tag))
    code += struct.pack('<BBI', 11, 0, len(code) + 6)
    return MAGIC + pool + b'\0' + directory + code


def test_actor_linked_edit_preserves_code_and_reopens():
    codec = UntilThenInk()
    original = story()
    before = codec.parse(original, CONFIG)
    unit, = before.units
    assert unit.speaker == 'Mira'
    assert unit.source == 'Hi [pause].'
    assert codec.render(before, {}, CONFIG) == original
    modified = codec.render(before, {unit.key: 'Cześć [pause].'}, CONFIG)
    fresh = codec.parse(modified, CONFIG)
    assert fresh.units[0].source == 'Cześć [pause].'
    assert fresh.units[0].speaker == unit.speaker
    first, _ = parse_layout(original)
    second, _ = parse_layout(modified)
    assert original[first.code + 12:] == modified[second.code + 12:]
    assert original[:first.pool_end] == modified[:first.pool_end]
    with pytest.raises(FormatError):
        codec.render(before, {unit.key: 'Cześć.'}, CONFIG)


def test_rejects_nonboundary_branch():
    corrupted = story()[:-4] + struct.pack('<I', 5)
    with pytest.raises(FormatError):
        UntilThenInk().parse(corrupted, CONFIG)
