# SPDX-License-Identifier: GPL-3.0-only
"""Bounded plain STSC message and choice operand editor."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_filename_texture:stsc4'
CONFIG = {'variant': 'stsc-v4-pbb-utf8-message-choice-v1'}
SIGNATURE = b'STSC\x0e\x00\x00\x00\x04\x00\x00\x00'
START = 14
LIMIT = 16 * 1024**2
STRING_LIMIT = 16384
U16 = Struct('<H')
U32 = Struct('<I')
MESSAGE = 0x50
NAME = 0x4f
CHOICE = 0x59
VOICE = 0x69
CONDITIONAL = 0x1d
CONTROL = re.compile(r'\\[^\r\n]?')
WIDTH_GROUPS = {
    0: (0, 1, 27, 82, 86, 90, 98, 103, 104),
    1: (38, 39, 58, 76, 81, 83, 85, 93, 107, 114),
    2: (33, 34, 36, 41, 47, 55, 74, 92),
    3: (49, 70, 112),
    4: (5, 6, 14, 15, 26, 37, 63, 66, 79, 84, 87, 88, 91, 94, 95),
    5: (18, 51, 75, 96),
    6: (43, 45, 46, 48, 50, 52, 97),
    7: (64, 67),
    8: (68, 69, 72, 105),
    9: (73,),
    10: (44, 54, 89),
    11: (78, 80),
    15: (40,),
}
WIDTHS = {opcode: size for size, opcodes in WIDTH_GROUPS.items() for opcode in opcodes}
STRING_OPERANDS = {14: (0,), 15: (0,), 48: (0,), NAME: (0,), MESSAGE: (4,),
                   CHOICE: (4,), 96: (1,), VOICE: (0, 4)}
BRANCH_OPERANDS = {6: 0, 26: 0, CHOICE: 0, CONDITIONAL: 2}

V7_ID = 'vn_filename_texture:stsc7'
V7_CONFIG = {'variant': 'stsc-v7-ashen-hawk-utf8-message-choice-v1'}
V7_SIGNATURE = b'STSC\x3c\x00\x00\x00\x07\x00\x00\x00'
V7_START = 60
V7_MESSAGES = frozenset((MESSAGE, 96))
V7_SWITCH = 0x1e
V7_WIDTH_GROUPS = {
    0: (0, 1, 27, 82, 86, 90, 98, 132, 144, 147),
    1: (12, 28, 38, 39, 81, 83, 85, 93, 99, 100, 101, 107, 116, 119),
    2: (36, 47, 55, 65, 74, 92, 95, 125, 133, 141, 142, 143, 146),
    3: (41, 49, 70, 112, 129, 150),
    4: (5, 6, 15, 26, 33, 34, 37, 56, 62, 66, 84, 87, 88, 94, 111, 117, 118, 134, 138, 145),
    5: (11, 18, 51, 75, 79, 114, 130, 139),
    6: (42, 43, 46, 48, 50, 52, 97, 149),
    7: (63, 64, 67),
    8: (14, 21, 23, 68, 69, 71, 72, 105, 128),
    9: (73,),
    10: (44, 54, 89, 124),
    11: (78, 80),
    14: (96,),
    15: (40,),
}
V7_WIDTHS = {opcode: size for size, opcodes in V7_WIDTH_GROUPS.items() for opcode in opcodes}
V7_STRING_OPERANDS = {14: (0,), 15: (0,), 48: (0,), 56: (0,), NAME: (0,), MESSAGE: (4,),
                      CHOICE: (4,), 96: (4,), VOICE: (0, 4)}
V7_BRANCH_OPERANDS = {**BRANCH_OPERANDS, 11: 1}


def fail(code, message):
    raise FormatError(code, message)


def integer(raw, offset):
    return U32.unpack_from(raw, offset)[0]


def plain(value):
    return bool(value.strip()) and len(value) <= STRING_LIMIT and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


@dataclass(frozen=True)
class Instruction:
    position: int
    opcode: int
    strings: tuple[tuple[int, int], ...]


def instruction_table(raw, dialect):
    if type(raw) is not bytes or not dialect.code_start < len(raw) <= LIMIT or raw[:12] != dialect.signature:
        fail('layout', 'STSC requires the selected bounded plain bytecode variant')
    rows, branches, literals = [], set(), {}
    current, boundary, anchor = dialect.code_start, len(raw), len(raw)
    while current < boundary:
        opcode = raw[current]
        start = current + 1
        if opcode == CONDITIONAL:
            if start + 6 > boundary:
                fail('layout', 'STSC conditional header is truncated')
            count = U16.unpack_from(raw, start)[0]
            if count > 128:
                fail('layout', 'STSC conditional exceeds its comparison bound')
            width = 6 + 9 * count
        elif opcode == dialect.switch:
            if start + 6 > boundary:
                fail('layout', 'STSC switch header is truncated')
            count = U16.unpack_from(raw, start + 4)[0]
            if count & 0x8000:
                count &= 0x7ff
            if count > 128:
                fail('layout', 'STSC switch exceeds its case bound')
            width = 6 + 8 * count
            if start + width > boundary:
                fail('layout', 'STSC switch cases exceed their native boundary')
            branches.update(integer(raw, start + 10 + 8 * case) for case in range(count))
        else:
            width = dialect.widths.get(opcode)
            if width is None:
                fail('opcode', 'STSC contains an opcode outside the witnessed variant')
        end = start + width
        if end > boundary:
            fail('layout', 'STSC instruction crosses the string boundary')
        branch = dialect.branch_operands.get(opcode)
        if branch is not None:
            branches.add(integer(raw, start + branch))
        strings = []
        for field in dialect.string_operands.get(opcode, ()):
            offset = start + field
            pointer = integer(raw, offset)
            if pointer:
                if not end <= pointer < len(raw):
                    fail('layout', 'STSC literal points outside its pool')
                boundary = min(boundary, pointer)
                if opcode not in dialect.messages and opcode != CHOICE:
                    anchor = min(anchor, pointer)
                if pointer not in literals:
                    stop = raw.find(b'\0', pointer, min(len(raw), pointer + STRING_LIMIT + 1))
                    if stop < pointer:
                        fail('layout', 'STSC literal is too long or unterminated')
                    try:
                        literals[pointer] = raw[pointer:stop].decode('utf-8', errors='strict')
                    except UnicodeError as error:
                        raise FormatError('encoding', 'STSC literal is not valid UTF-8') from error
            strings.append((offset, pointer))
        rows.append(Instruction(current, opcode, tuple(strings)))
        current = end
    if current != boundary or branches - {row.position for row in rows}:
        fail('layout', 'STSC code or branch boundary is invalid')
    if anchor != boundary:
        fail('layout', 'STSC needs an untouched pointer to mark the native string boundary')
    return rows, branches, literals


class Stsc4:
    api_version = 1
    format_id = ID
    version = '1.0.0'
    config = CONFIG
    signature = SIGNATURE
    code_start = START
    widths = WIDTHS
    string_operands = STRING_OPERANDS
    branch_operands = BRANCH_OPERANDS
    messages = frozenset((MESSAGE,))
    switch = None

    def validate_config(self, value):
        if not isinstance(value, Mapping) or dict(value) != self.config:
            fail('config', 'Select the explicit plain UTF-8 STSC variant')

    def parse(self, raw, value):
        self.validate_config(value)
        rows, branches, literals = instruction_table(raw, self)
        units, locations = [], []
        speaker = None
        for row in rows:
            if row.position in branches:
                speaker = None
            if row.opcode == NAME:
                label = literals.get(row.strings[0][1], '')
                speaker = label if plain(label) else None
            elif row.opcode in self.messages or row.opcode == CHOICE:
                offset, pointer = row.strings[0]
                text = literals.get(pointer, '')
                if plain(text):
                    actor = speaker if row.opcode in self.messages else None
                    units.append(Unit(f'text-{row.position:08x}', text, speaker=actor, order=len(units)))
                    locations.append(offset)
                speaker = None
            elif row.opcode != VOICE:
                speaker = None
        return Document(self.format_id, raw, tuple(units), tuple(locations))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'STSC rebuild requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'STSC source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'STSC replacement references an unknown literal')
        output = bytearray(baseline.raw)
        for unit, offset in zip(baseline.units, baseline.state, strict=True):
            text = changes.get(unit.key, unit.source)
            if text == unit.source:
                continue
            if type(text) is not str or not plain(text) or CONTROL.findall(text) != CONTROL.findall(unit.source):
                fail('literal', 'STSC target must keep its original inline control sequences')
            try:
                encoded = text.encode('utf-8', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'STSC target is not valid UTF-8') from error
            if len(encoded) > STRING_LIMIT or len(output) + len(encoded) + 16 > LIMIT:
                fail('limit', 'STSC target exceeds its native byte limit')
            U32.pack_into(output, offset, len(output))
            output.extend(encoded + b'\0')
        if len(output) == len(baseline.raw):
            return baseline.raw
        output.extend(bytes(-len(output) % 16))
        result = bytes(output)
        fresh = self.parse(result, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'STSC readback differs in text or speaker mapping')
        return result


class Stsc7(Stsc4):
    format_id = V7_ID
    config = V7_CONFIG
    signature = V7_SIGNATURE
    code_start = V7_START
    widths = V7_WIDTHS
    string_operands = V7_STRING_OPERANDS
    branch_operands = V7_BRANCH_OPERANDS
    messages = V7_MESSAGES
    switch = V7_SWITCH
