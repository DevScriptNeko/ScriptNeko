"""Read the literal subtitle call operands of inert RTZ event bytecode.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
import json
import re
import zlib

# Observed opcode widths, checked against enler/RTZParser's RTZ disassembly.
WIDTHS = (
    1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 5, 2, 3, 5, 5, 5,
    3, 2, 3, 2, 3, 2, 3, 2, 3, 3, 1, 2, 3, 2, 3, 2,
    3, 2, 3, 3, 1, 0, 1, 3, 3, 3, 3, 1, 1, 1, 0, 1,
    0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 2,
    2, 4, 4, 4, 1, 1, 1, 3, 3, 3, 4, 1, 2, 1, 3, 3,
    3, 3, 5, 1, 1, 1, 1, 5, 1, 1,
)
SUBTITLE_WRAPPER = 0x96D970A4
ACTOR_TEXTURE = re.compile(r'chr/([0-9]{3})/(?:[0-9]+_)?([a-z]+)_(?:head|body|00)\.dds')
EVENT = re.compile(r'event/(s[0-9]{2}[a-z]{2}[0-9])(?:_[a-z0-9]+)?\.rtz')
MAX_INFLATED = 2 * 1024 * 1024
ENVELOPE = b'SN-ZTD-EN\0'
LOCALE = re.compile(r'locale/(s[0-9]{2}[a-z]{2}[0-9])\.bin')


class Reader:
    def __init__(self, raw):
        self.raw = raw
        self.position = 0

    def take(self, size):
        if size < 0 or self.position + size > len(self.raw):
            raise ValueError('RTZ read exceeds input')
        start = self.position
        self.position += size
        return self.raw[start:self.position]

    def byte(self):
        return self.take(1)[0]

    def number(self):
        value = self.byte()
        return int.from_bytes(self.take(2), 'little') if value == 252 else value

    def function(self):
        ident = int.from_bytes(self.take(4), 'little')
        if self.number():
            raise ValueError('Unexpected RTZ function prefix')
        arity = self.number()
        self.number()
        return ident, arity, self.take(self.number())


def functions(raw):
    if not 16 <= len(raw) <= MAX_INFLATED or raw[4:6] != b'\x1f\x8b':
        raise ValueError('Unexpected RTZ compression')
    expected = int.from_bytes(raw[:4], 'little')
    if not 1 <= expected <= MAX_INFLATED:
        raise ValueError('RTZ exceeds inflation budget')
    inflater = zlib.decompressobj(31)
    data = inflater.decompress(raw[4:], expected + 1)
    if len(data) != expected or not inflater.eof or inflater.unused_data:
        raise ValueError('RTZ compressed data has an invalid length')
    stream = Reader(data)
    if stream.number():
        raise ValueError('Unexpected RTZ header')
    for _ in range(stream.number()):
        stream.take(stream.number())
    stream.take(8 * stream.number())
    for _ in range(stream.number()):
        stream.take(8 * stream.number() + 8)
    rows = []
    for _ in range(stream.number()):
        outer = int.from_bytes(stream.take(4), 'little')
        kind = stream.byte()
        if kind not in (0, 1):
            raise ValueError('Unknown RTZ function type')
        if kind:
            ident, arity, body = stream.function()
            rows.append((outer == ident and ident, arity, body))
        else:
            rows.append((0, 0, b''))
    rows.append(stream.function())
    return rows


def instructions(raw):
    rows, position = [], 0
    while position < len(raw):
        opcode = raw[position]
        size = WIDTHS[opcode] if opcode < len(WIDTHS) else 0
        if not size or position + size > len(raw):
            return ()
        rows.append(raw[position:position + size])
        position += size
    return rows


def literal_int(row):
    if row[0] not in (0x0a, 0x0b, 0x0c):
        return None
    return int.from_bytes(row[1:], 'little', signed=row[0] != 0x0b)


def subtitle_calls(raw):
    rows = functions(raw)
    wrappers = {index for index, (ident, arity, body) in enumerate(rows[:-1])
                if ident == SUBTITLE_WRAPPER and arity in (4, 5)
                and body.startswith(bytes.fromhex('170054170154170254'))
                and body.endswith(b'\x63')}
    for _, _, body in rows:
        code = instructions(body)
        for pos in range(8, len(code)):
            call = code[pos]
            if call[0] != 0x52 or call[3] not in (4, 5):
                continue
            target = int.from_bytes(call[1:3], 'little')
            if target not in wrappers or rows[target][1] != call[3]:
                continue
            start = pos - (8 if call[3] == 4 else 10)
            if start < 0:
                continue
            ident, boxed, voice, boxed_voice, actor, boxed_actor = code[start:start + 6]
            literal, receiver = code[pos - 2:pos]
            if (boxed == boxed_voice == boxed_actor == b'\x54'
                    and literal[0] in (0x0e, 0x0f) and receiver == b'\x17\x00'):
                ident, actor = literal_int(ident), literal_int(actor)
                if ident is not None and ident > 0 and literal_int(voice) is not None and actor is not None:
                    yield ident, abs(actor)


def actor_names(names):
    by_slot = defaultdict(set)
    for path in names:
        match = ACTOR_TEXTURE.fullmatch(path)
        if match:
            model, label = match.groups()
            if int(model) % 10 == 0:
                by_slot[int(model) // 10].add(label.capitalize())
    return {slot: next(iter(labels)) for slot, labels in by_slot.items() if len(labels) == 1}



def subtitle_prefixes(source, entries, base):
    names = actor_names(slot.name for slot in entries)
    by_scene = defaultdict(lambda: defaultdict(set))
    for slot in entries:
        match = EVENT.fullmatch(slot.name)
        if not match:
            continue
        if slot.size > MAX_INFLATED:
            raise ValueError('RTZ source exceeds its byte budget')
        source.seek(base + slot.offset)
        raw = source.read(slot.size)
        if len(raw) != slot.size:
            raise ValueError('Unexpected end of RTZ source')
        for ident, actor in subtitle_calls(raw):
            by_scene[match[1]][ident].add(actor)
    prefixes = {}
    for slot in entries:
        match = LOCALE.fullmatch(slot.name)
        if match:
            names_by_id = {ident: names[next(iter(actors))]
                           for ident, actors in by_scene[match[1]].items()
                           if len(actors) == 1 and next(iter(actors)) in names}
            metadata = json.dumps(names_by_id, separators=(',', ':'), sort_keys=True).encode('ascii')
            prefixes[slot.name] = ENVELOPE + len(metadata).to_bytes(4, 'little') + metadata
    return prefixes
