# SPDX-License-Identifier: GPL-3.0-only
"""Bounded field locations in installed plaintext PACT 6/7 activities.

The reader only locates serialized fields. It creates no engine parts and does
not run motions, function bindings, rendering, or other game behavior.
"""
from collections import Counter
from dataclasses import dataclass
from struct import unpack_from


RENDERED = {'sprite-text', 'paint-text', 'copy-text'}
CONSTRUCTION = {0:8, 1:8, 3:28, 4:32, 5:20, 6:32, 9:40, 10:28, 15:17, 16:29, 17:29, 18:32}
STATIC_COMPONENTS = {0:(61, 3, 12), 1:(61, 3, 13), 2:(36, 2, 0), 3:(36, 2, 0)}


class LayoutError(ValueError):
    pass


@dataclass(frozen=True)
class Span:
    role: str
    start: int
    end: int
    part: int
    slot: int
    subrecord: int
    highlights: int


class Cursor:
    def __init__(self, raw):
        self.raw = raw
        self.offset = 0
        self.spans = []
        self.part = self.slot = self.subrecord = -1
        self.components = Counter()
        self.sprites = Counter()
        self.construction = Counter()
        self.named_links = []

    def fail(self, message):
        raise LayoutError(f'{message} at {self.offset:#06x}, part {self.part}, slot {self.slot}')

    def advance(self, size):
        if not 0 <= size <= len(self.raw)-self.offset:
            self.fail('Unexpected fixed extent')
        previous = self.offset
        self.offset += size
        return previous

    def integer(self):
        return unpack_from('<I', self.raw, self.advance(4))[0]

    def count(self, limit, minimum_bytes=0):
        count = self.integer()
        if count > limit or count * minimum_bytes > len(self.raw)-self.offset:
            self.fail(f'Invalid repetition count {count} (limit {limit})')
        return range(count)

    def string(self, role, highlights=0):
        start = self.offset
        finish = self.raw.find(b'\x00', start, start+4097)
        if finish < 0:
            self.fail('Missing string terminator')
        self.offset = finish+1
        span = Span(role, start, finish, self.part, self.slot, self.subrecord, highlights)
        self.spans.append(span)
        return self.raw[start:finish]

    def strings(self, role, count):
        return tuple(self.string(role) for _ in count)

    def vector(self, limit=1024):
        self.advance(len(self.count(limit, 4))*4)


def common_fields(cursor):
    # Geometry, color, scale, links and parent slots are fixed-width here.
    cursor.advance(129)
    cursor.vector()
    # Two motion banks of eleven channels. Motion payloads are read for
    # extent only and their resource identifiers remain immutable.
    for _ in range(2):
        cursor.advance(8)
        for _ in range(22):
            for _ in cursor.count(1024, 18):
                cursor.strings('motion-identifier', range(2))
                cursor.advance(16)
    cursor.vector()
    cursor.vector()
    cursor.advance(5)
    cursor.strings('sound-identifier', range(4))
    cursor.advance(16)


def construction_field(cursor):
    command = cursor.integer()
    cursor.construction[command] += 1
    if command in CONSTRUCTION:
        cursor.advance(CONSTRUCTION[command])
    elif command == 2 or 11 <= command <= 14:
        cursor.string('construction-cg')
        if command != 2:
            cursor.advance(36)
    elif command in (7, 8):
        cursor.advance(8)
        cursor.string('paint-text' if command == 7 else 'copy-text')
        cursor.advance(48)
    else:
        cursor.fail(f'Unknown construction operation {command}')


def visual_slot(cursor):
    sprite = cursor.integer()
    cursor.sprites[sprite] += 1
    if sprite == 11:
        cursor.string('sprite-cg')
        cursor.advance(20)
    elif sprite == 13:
        cursor.advance(125)
        highlights = len(cursor.count(1024, 20))
        cursor.advance(highlights*20)
        cursor.string('sprite-text', highlights)
        cursor.advance(2)
    elif sprite == 17:
        cursor.advance(49)
    elif sprite == 18:
        for cursor.subrecord in cursor.count(1024, 4):
            construction_field(cursor)
        cursor.subrecord = -1
        cursor.advance(16)
    elif sprite == 20:
        cursor.string('flat-reference')
        cursor.advance(16)
        for _ in range(2):
            for _ in cursor.count(1024, 2):
                cursor.strings('flat-substitution', range(2))
        cursor.advance(4)
    else:
        cursor.fail(f'Unknown visual slot {sprite}')


def element(cursor):
    name = cursor.string('part-identifier')
    cursor.named_links.extend(cursor.strings('child-identifier', cursor.count(256, 1)))
    for _ in range(6):
        flag = cursor.raw[cursor.advance(1)]
        if flag not in (0, 1):
            cursor.fail(f'Unknown named-link flag {flag}')
        if flag:
            cursor.named_links.append(cursor.string('linked-part-identifier'))
    common_fields(cursor)
    kind = cursor.integer()
    cursor.components[kind] += 1
    if kind in STATIC_COMPONENTS:
        before, strings, after = STATIC_COMPONENTS[kind]
        cursor.advance(before)
        cursor.strings('unresolved-control-field', range(strings))
        cursor.advance(after)
    elif kind == 7:
        cursor.advance(49)
        cursor.string('unresolved-multiline-field-1')
        cursor.advance(60)
        cursor.string('unresolved-multiline-field-2')
        cursor.advance(8)
    elif kind == 8:
        cursor.advance(30)
    elif kind == 9:
        cursor.vector()
        cursor.strings('radio-member-identifier', cursor.count(256, 1))
    elif kind == 10:
        cursor.advance(1)
        for cursor.slot in cursor.count(16, 4):
            visual_slot(cursor)
        cursor.slot = -1
    else:
        cursor.fail(f'Unknown component {kind}')
    return name


def footer(cursor):
    cursor.strings('closing-part-identifier', cursor.count(256, 1))
    for _ in cursor.count(256, 9):
        cursor.string('intent-identifier')
        cursor.strings('intent-destination', cursor.count(256, 1))
        cursor.advance(4)
    for _ in cursor.count(256, 5):
        cursor.string('binding-identifier')
        for _ in cursor.count(1024, 8):
            cursor.advance(4)
            for _ in cursor.count(1024, 2):
                cursor.string('binding-map-identifier')
                cursor.string('binding-function-identifier')
    cursor.vector()


def parse(raw):
    if type(raw) is not bytes or not 12 <= len(raw) <= 128*1024:
        raise LayoutError('Unsupported PACT size')
    cursor = Cursor(raw)
    version = cursor.integer()
    if version not in (6, 7) or cursor.integer() != 1:
        cursor.fail('Unknown plaintext activity header')
    names = []
    for cursor.part in cursor.count(256, 24):
        names.append(element(cursor))
    cursor.part = -1
    if cursor.named_links and set(cursor.named_links)-set(names):
        cursor.fail('Named layout link has no local part')
    footer(cursor)
    if cursor.offset != len(raw):
        cursor.fail(f'Unconsumed activity bytes {len(raw)-cursor.offset}')
    return version, cursor
