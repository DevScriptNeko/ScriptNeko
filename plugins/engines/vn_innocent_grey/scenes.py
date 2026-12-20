# SPDX-License-Identifier: GPL-3.0-only
"""Local FLOWERS bytecode text spans with checked relocation and actor labels."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_innocent_grey:flowers-script'
CONFIG = {'variant': 'flowers-cp932-relative-scene-v1'}
LIMIT = 8 * 1024**2
U32 = Struct('<I')
DIALOGUE = 0
CHOICE = 29
BACKLOG = 63
TABLE = 96
DISPLAY_NAME = '＃'
SEQUENCE = (12, 39)
ESCAPE = re.compile(r'\\[^\r\n]?')
GROUPS = {
    4: (0, 1, 2, 15, 16, 18, 27, 28, 30, 33, 35, 41, 42, 53, 54, 58, 63, 64,
        76, 84, 87, 93, 94, 97, 116, 117, 139, 156, 179, 180, 182, 184, 186),
    5: (81,),
    8: (4, 5, 12, 13, 14, 17, 19, 20, 22, 29, 34, 36, 39, 40, 44, 59, 77, 95, 131,
        178, 187, 188, 189, 190),
    12: (37, 45, 80),
    16: (6, 8, 9, 191, 192),
    20: (114, 115),
    84: (TABLE,),
}
WIDTHS = {op: size for size, ops in GROUPS.items() for op in ops}
LITERALS = {
    0: (3, 1), 2: (3, 1), 15: (3, 1), 16: (3, 1), 18: (3, 1), 29: (2, 2),
    34: (7, 1), 37: (8, 1), 39: (7, 1), 40: (7, 1), 45: (8, 1),
    63: (3, 1), 156: (3, 1), 180: (3, 1),
}
BRANCH = {6: 12, 8: 12, 9: 12, 13: 4, CHOICE: 4, 59: 4, 95: 4}
TABLE_FIELDS = tuple(range(4, 84, 4))


def fail(code, message):
    raise FormatError(code, message)


def valid(text):
    return (bool(text.strip()) and len(text) <= 8192 and not text.startswith(DISPLAY_NAME)
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in text))


@dataclass(frozen=True)
class Command:
    start: int
    literal: int
    end: int
    opcode: int
    jumps: tuple[tuple[int, int], ...]


def inspect(raw):
    if type(raw) is not bytes or not 4 <= len(raw) <= LIMIT:
        fail('limit', 'FLOWERS scene exceeds its native byte bounds')
    pos, commands, targets = 0, [], set()
    while pos < len(raw):
        if pos + 2 > len(raw):
            fail('truncated', 'FLOWERS instruction header is truncated')
        opcode, width = raw[pos:pos + 2]
        if width != WIDTHS.get(opcode) or pos + width > len(raw):
            fail('layout', 'FLOWERS opcode or width is outside its witnessed layout')
        literal = pos + width
        field = LITERALS.get(opcode)
        end = literal
        if field is not None:
            offset, length = field
            end += int.from_bytes(raw[pos + offset:pos + offset + length], 'little')
        if end > len(raw):
            fail('truncated', 'FLOWERS literal exceeds its scene member')
        if opcode == TABLE:
            if pos != 0 or raw[2:4] != b'\0\0':
                fail('layout', 'FLOWERS jump table must be in the qualified entry form')
            jumps = tuple((offset, U32.unpack_from(raw, offset)[0]) for offset in TABLE_FIELDS)
            jumps = tuple((offset, destination) for offset, destination in jumps if destination)
        elif opcode in BRANCH:
            offset = BRANCH[opcode]
            jumps = ((offset, U32.unpack_from(raw, pos + offset)[0]),)
        else:
            jumps = ()
        targets.update(destination for _, destination in jumps)
        commands.append(Command(pos, literal, end, opcode, jumps))
        pos = end
    if targets - {c.start for c in commands}:
        fail('layout', 'FLOWERS jump target is not a native instruction boundary')
    return tuple(commands), targets


def visible(raw, command):
    block = raw[command.literal:command.end]
    text, terminator, tail = block.partition(b'\0')
    if command.opcode == CHOICE:
        if terminator:
            fail('layout', 'FLOWERS choice literal has an unexpected NUL')
    elif not terminator or len(block) % 4 or len(tail) > 6:
        fail('layout', 'FLOWERS dialogue literal has an unsupported native tail')
    try:
        value = text.decode('cp932', errors='strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'FLOWERS literal is not valid CP932') from error
    return value, terminator + tail


def body_bytes(text, old, tail, width):
    if type(text) is not str or not valid(text) or ESCAPE.findall(text) != ESCAPE.findall(old):
        fail('literal', 'FLOWERS target must keep native controls and remain a literal line')
    try:
        result = text.encode('cp932', errors='strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'FLOWERS target is not representable in CP932') from error
    if tail:
        if any(tail):
            # Keep the opaque suffix and regenerate only NUL alignment.
            opaque = tail.lstrip(b'\0')
            result += bytes(4 - (len(result) + len(opaque)) % 4) + opaque
        else:
            result += bytes(4 - len(result) % 4)
    if len(result) >= 1 << (width * 8):
        fail('limit', 'FLOWERS target exceeds its native literal field')
    return result


class FlowersScript:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) != CONFIG:
            fail('config', 'Select the exact FLOWERS CP932 scene dialect')

    def parse(self, raw, value):
        self.validate_config(value)
        commands, branches = inspect(raw)
        units, selected = [], []
        active = None
        steps = ()
        for ordinal, command in enumerate(commands):
            if command.start in branches:
                active, steps = None, ()
            opcode = command.opcode
            if opcode in (DIALOGUE, CHOICE, BACKLOG):
                text, tail = visible(raw, command)
                if opcode == DIALOGUE and text.startswith(DISPLAY_NAME):
                    label = text[1:].replace('\x0b', '').strip()
                    active = label if valid(label) and any(c.isalnum() for c in label) else None
                    steps = ()
                    continue
                if valid(text):
                    actor = active if opcode == DIALOGUE and steps == SEQUENCE else None
                    units.append(Unit(f'cmd-{ordinal:06d}', text, speaker=actor, order=len(units)))
                    selected.append((ordinal, tail))
                active, steps = None, ()
            elif active is not None:
                if len(steps) >= len(SEQUENCE) or opcode != SEQUENCE[len(steps)]:
                    active, steps = None, ()
                else:
                    steps += (opcode,)
        return Document(ID, raw, tuple(units), (commands, tuple(selected)))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'FLOWERS rebuild requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'FLOWERS source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'FLOWERS replacement references an unknown text unit')

        commands, selected = baseline.state
        updates = {}
        for unit, (ordinal, tail) in zip(baseline.units, selected, strict=True):
            target = changes.get(unit.key, unit.source)
            if target != unit.source:
                width = LITERALS[commands[ordinal].opcode][1]
                updates[ordinal] = body_bytes(target, unit.source, tail, width)
        if not updates:
            return baseline.raw

        raw = baseline.raw
        relocated, output = {}, bytearray()
        for ordinal, command in enumerate(commands):
            relocated[command.start] = len(output)
            if ordinal not in updates:
                output.extend(raw[command.start:command.end])
                continue
            literal = updates[ordinal]
            offset, width = LITERALS[command.opcode]
            output.extend(raw[command.start:command.start + offset])
            output.extend(len(literal).to_bytes(width, 'little'))
            output.extend(raw[command.start + offset + width:command.literal])
            output.extend(literal)
            if len(output) > LIMIT:
                fail('limit', 'FLOWERS rebuilt scene exceeds its native byte bound')
        if len(output) > LIMIT:
            fail('limit', 'FLOWERS rebuilt scene exceeds its native byte bound')
        for command in commands:
            for field, destination in command.jumps:
                U32.pack_into(output, relocated[command.start] + field, relocated[destination])

        result = bytes(output)
        fresh = self.parse(result, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'FLOWERS readback differs in text or native speaker labels')
        return result

