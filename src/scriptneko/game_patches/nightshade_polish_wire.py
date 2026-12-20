# SPDX-License-Identifier: GPL-3.0-only
"""Private proof mapping for exact Nightshade shifted story operands."""

POLISH = '\u0104\u0105\u0106\u0107\u0118\u0119\u0141\u0142\u0143\u0144\u00d3\u00f3\u015a\u015b\u0179\u017a\u017b\u017c'
SLOTS = bytes.fromhex('85a3 85dc 85dd 85e5 85ea 85ed 85ef 869c 86a4 86a5 86a8 86ab 86bc 86cc 86ce 86de 86ed 86ee')
TO_WIRE = dict(zip(POLISH, (SLOTS[i:i + 2] for i in range(0, len(SLOTS), 2)), strict=True))
FROM_WIRE = {code: char for char, code in TO_WIRE.items()}


def decode_shifted(raw):
    """Process assigned codes only at complete CP932 character boundaries."""
    parts = []
    normal = 0
    position = 0
    while position < len(raw):
        lead = raw[position]
        size = 2 if 0x81 <= lead <= 0x9f or 0xe0 <= lead <= 0xfc else 1
        piece = raw[position:position + size]
        if piece in FROM_WIRE:
            parts.extend((raw[normal:position].decode('cp932', 'strict'), FROM_WIRE[piece]))
            normal = position + size
        position += size
    parts.append(raw[normal:].decode('cp932', 'strict'))
    return ''.join(parts)


def encode_shifted(value):
    parts = []
    normal = 0
    for index, char in enumerate(value):
        if char in TO_WIRE:
            parts.extend((value[normal:index].encode('cp932', 'strict'), TO_WIRE[char]))
            normal = index + 1
    parts.append(value[normal:].encode('cp932', 'strict'))
    return b''.join(parts)
