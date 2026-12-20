# SPDX-License-Identifier: GPL-3.0-only
"""Conservative links from adjacent CHN and LOC commands in the PC edition."""
from collections import defaultdict
from struct import unpack_from

DISPLAY = 0x46
CHARACTER = 0x1D
HEADER_SIZE = 32


def direct_speaker_links(raw, fields, parameters):
    """Return tokens only for IDs whose every display independently sets one."""
    strings, labels, _, branches, _, end, label_offsets, _, _, text_at = fields
    if not text_at:
        return {}
    positions = [i for i in range(HEADER_SIZE, end, 2) if raw[i] == 0x70]
    if not positions or positions[0] != HEADER_SIZE:
        return {}
    entry_points = set()
    starts = set(positions)
    for i in range(labels):
        offset, = unpack_from('<H', raw, label_offsets + i * 2)
        entry_points.add(HEADER_SIZE + offset)
    for i in range(branches):
        _, offset = unpack_from('<HH', raw, end + i * 4)
        entry_points.add(HEADER_SIZE + offset)
    if entry_points - starts:
        return {}
    speakers = defaultdict(set)
    previous = None
    for start, stop in zip(positions, positions[1:] + [end], strict=True):
        opcode = raw[start + 1]
        if opcode in (CHARACTER, DISPLAY) and stop != start + 4:
            return {}
        if opcode == DISPLAY:
            identifier, = unpack_from('>H', raw, start + 2)
            if identifier >= strings:
                return {}
            speakers[identifier].add(previous if start not in entry_points else None)
        previous = None
        if opcode == CHARACTER:
            index, = unpack_from('>H', raw, start + 2)
            if index >= len(parameters):
                return {}
            token = parameters[index]
            if len(token) > 5 and token[0] == 'C' and token[1:4].isascii() and token[1:4].isdigit() and token[4] == '_':
                previous = token
    return {identifier: next(iter(tokens)) for identifier, tokens in speakers.items()
            if None not in tokens and len(tokens) == 1}
