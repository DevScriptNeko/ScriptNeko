# SPDX-License-Identifier: GPL-3.0-only
"""Closed V6 instruction framing for literal speaker calls, never execution."""
from collections import deque
import re
import struct

from scriptneko.sdk import FormatError

ZERO_ARGS = frozenset((
    *range(0x01, 0x10), *range(0x11, 0x21), *range(0x24, 0x2b), 0x2f,
    *range(0x31, 0x40), 0x42, 0x43, 0x44, 0x46, 0x48, 0x49, 0x4d, 0x4e,
    *range(0x51, 0x59), 0x5b, 0x64, 0x65, 0x66, 0x68, 0x69, 0x6a, 0x6d,
    *range(0x70, 0x75), *range(0x76, 0x7d), 0x80, *range(0x83, 0x8a),
    0x8d, 0x8e, 0x8f, 0x90, 0x93, 0x94, 0x95, 0x96, 0x99, 0x9b, 0xaf,
    0xf1, 0xf2, 0xf3, *range(0xf5, 0xff), 0x100, 0x101,
))
ONE_ARG = frozenset((
    0x00, 0x2c, 0x2d, 0x2e, 0x30, 0x40, 0x41, 0x4f, 0x59, 0x5c,
    0x5f, 0x60, 0x61, 0x62, 0x63, 0x7e, 0x82, 0x98, 0xff,
))
TWO_ARGS = frozenset((0x5a, 0x81, 0xf4))
WIDTH = {op: 2 for op in ZERO_ARGS} | {op: 6 for op in ONE_ARG} | {op: 10 for op in TWO_ARGS}
SPEAKER_SHAPE = (0x41, 0x41, 0x00, 0x00, 0x30)
VOICE_SHAPE = (0x41, 0x30)
PLAIN_NAME = re.compile(r'[^\x00-\x1f\x7f<>\[\]{}\\/／]{1,128}\Z')


def strings_at(tail, offset):
    if not 0 <= offset <= len(tail) - 8 or tail[offset:offset + 4] != b'STR0':
        raise FormatError('layout', 'Missing pinned AIN6 string table')
    count, = struct.unpack_from('<I', tail, offset + 4)
    if not 1 <= count <= 100_000:
        raise FormatError('limit', 'AIN6 string table count exceeds its bound')
    values = []
    offset += 8
    for _ in range(count):
        end = tail.find(b'\0', offset, min(len(tail), offset + 65537))
        if end < 0:
            raise FormatError('layout', 'Truncated AIN6 string record')
        values.append(tail[offset:end])
        offset = end + 1
    if tail[offset:offset + 4] != b'FNAM':
        raise FormatError('layout', 'AIN6 string table has no expected successor')
    return values


def switch_targets(tail, offset):
    if not 0 <= offset <= len(tail) - 8 or tail[offset:offset + 4] != b'SWI0':
        raise FormatError('layout', 'Missing pinned AIN6 switch table')
    count, = struct.unpack_from('<I', tail, offset + 4)
    if count > 32768:
        raise FormatError('limit', 'AIN6 switch count exceeds its bound')
    targets = set()
    offset += 8
    for _ in range(count):
        if offset + 12 > len(tail):
            raise FormatError('layout', 'Truncated AIN6 switch')
        _, default, cases = struct.unpack_from('<3I', tail, offset)
        offset += 12
        if cases > 65536 or offset + cases * 8 > len(tail):
            raise FormatError('layout', 'Truncated or oversized AIN6 case table')
        if default != 0xFFFFFFFF:
            targets.add(default)
        for _ in range(cases):
            targets.add(struct.unpack_from('<I', tail, offset + 4)[0])
            offset += 8
    if tail[offset:offset + 4] != b'GVER':
        raise FormatError('layout', 'AIN6 switch table has no expected successor')
    return targets


def name_from_literals(values, face, display):
    if not 0 <= face < len(values) or not 0 <= display < len(values):
        raise FormatError('layout', 'AIN6 speaker references an invalid string index')
    try:
        name = values[display].decode('cp932').strip()
        if not name:
            portrait = values[face].decode('cp932').split('／')
            if len(portrait) >= 3 and portrait[0] == '顔':
                name = portrait[1].strip()
    except UnicodeError:
        return None
    return name if PLAIN_NAME.fullmatch(name) else None


def actors(prefix, tail, config, count):
    if prefix[16:20] != b'CODE' or len(prefix) < 24:
        raise FormatError('layout', 'Missing AIN6 bytecode section')
    code_size, = struct.unpack_from('<I', prefix, 20)
    if not 2 <= code_size <= len(prefix) - 28 or prefix[24 + code_size:28 + code_size] != b'FUNC':
        raise FormatError('layout', 'Invalid AIN6 bytecode bounds')
    code = memoryview(prefix)[24:24 + code_size]
    values = strings_at(tail, config['string_offset'])
    jumps = switch_targets(tail, config['switch_offset'])
    selected = frozenset(config['speaker_functions'])
    voice = config['voice_function']
    index, recent, witnesses = 0, deque(maxlen=7), []
    while index < len(code):
        if index + 2 > len(code):
            raise FormatError('layout', 'Truncated AIN6 opcode')
        opcode, = struct.unpack_from('<H', code, index)
        size = WIDTH.get(opcode)
        if size is None or index + size > len(code):
            raise FormatError('opcode', 'Unknown or truncated AIN6 instruction')
        arg = struct.unpack_from('<I', code, index + 2)[0] if size >= 6 else 0
        if opcode in (0x2c, 0x2d, 0x2e):
            jumps.add(arg)
        if opcode == 0x59:
            if arg >= count:
                raise FormatError('layout', 'AIN6 message instruction uses an invalid index')
            run = list(recent)
            if (len(run) >= 2 and tuple(row[1] for row in run[-2:]) == VOICE_SHAPE
                    and run[-1][2] == voice):
                setup = run[:-2][-5:]
            else:
                setup = run[-5:]
            candidate = None
            points = ()
            if tuple(row[1] for row in setup) == SPEAKER_SHAPE and setup[-1][2] in selected:
                candidate = (setup[0][2], setup[1][2])
                points = tuple(row[0] for row in run if row[0] > setup[0][0]) + (index,)
            witnesses.append((arg, candidate, points))
        recent.append((index, opcode, arg))
        index += size

    resolved = {}
    for number, candidate, points in witnesses:
        name = None
        if candidate and not any(position in jumps for position in points):
            name = name_from_literals(values, *candidate)
        if number in resolved and resolved[number] != name:
            resolved[number] = None
        else:
            resolved[number] = name
    return resolved
