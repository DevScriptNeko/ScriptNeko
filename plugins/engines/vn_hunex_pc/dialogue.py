"""Native PC HuneX glyph-index messages and code-relative branch relocation.

SPDX-License-Identifier: GPL-3.0-only
"""
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_hunex_pc:hese-dialogue'
VARIANT = 'hese-pc-glyph-branches-v1'
PREFIX = b'SN-HESL\0'
U16 = Struct('<H')
U32 = Struct('<I')
MESSAGE = b'\x1b\0\0\x80\0\0\0\0'
SPEAKER = b'\x1a\0\0\x80\x08\0\0\0'
BASE = 64
MAX_SCRIPT = 1024 * 1024
MAX_GLYPH_TABLE = 64 * 1024
MAX_MESSAGE_WORDS = 4096
BRANCH_OPS = {0x19, 0x1d, 0x1e, 0x1f}
NATIVE_FLAGS = {0, 0x08, 0x10, 0x80, 0x90, 0xa0, 0xc0, 0xc2, 0xd0}


def fail(code, message):
    raise FormatError(code, message)


def glyphs(raw):
    if type(raw) is not bytes or not 32 <= len(raw) <= MAX_GLYPH_TABLE or raw[:8] != b'CSB\0\0\0\x01\0':
        fail('variant', 'Expected a bounded HuneX charset')
    count, = U32.unpack_from(raw, 8)
    if not 1 <= count <= 8192 or 32 + count * 6 > len(raw):
        fail('bounds', 'HuneX charset exceeds its record budget')
    try:
        result = tuple(raw[start:start + 6].split(b'\0', 1)[0].decode('utf-8')
                       for start in range(32, 32 + count * 6, 6))
    except UnicodeDecodeError as error:
        raise FormatError('encoding', 'HuneX charset has invalid UTF-8 records') from error
    if any(len(value) != 1 for value in result) or len(set(result)) != len(result):
        fail('variant', 'HuneX charset must contain distinct single glyphs')
    return result


def envelope(table):
    glyphs(table)
    return PREFIX + U32.pack(len(table)) + table


def split(raw):
    if type(raw) is not bytes or len(raw) > MAX_SCRIPT + MAX_GLYPH_TABLE + 16 or not raw.startswith(PREFIX):
        fail('variant', 'HuneX scene requires its source charset projection')
    start = len(PREFIX) + U32.size
    if len(raw) <= start:
        fail('bounds', 'HuneX scene charset projection is incomplete')
    size, = U32.unpack_from(raw, len(PREFIX))
    if not 32 <= size <= MAX_GLYPH_TABLE or start + size + BASE > len(raw):
        fail('bounds', 'HuneX scene charset projection exceeds its bounds')
    end = start + size
    return raw[:end], raw[end:], glyphs(raw[start:end])


def read_words(raw, position):
    tokens = []
    for cursor in range(position, min(len(raw) - 1, position + 2 * MAX_MESSAGE_WORDS), 2):
        item, = U16.unpack_from(raw, cursor)
        if item == 0:
            end = (cursor + 5) & ~3
            if end > len(raw) or any(raw[cursor + 2:end]):
                fail('bounds', 'HuneX glyph string has invalid native padding')
            return tuple(tokens), end
        tokens.append(item)
    fail('bounds', 'HuneX glyph string is missing a bounded terminator')


def script_header(raw):
    if (not BASE <= len(raw) <= MAX_SCRIPT or len(raw) % 32
            or raw[:16] != b'HESE\0\0\x01\0\x40\0\0\0\0\0\0\0'):
        fail('variant', 'Expected the exact PC HuneX scene layout')
    count, = U32.unpack_from(raw, 16)
    if count > 10000:
        fail('limit', 'HuneX scene exceeds its message budget')
    return count


def opcode_target(raw, offset):
    return (BASE <= offset < len(raw) - 3 and not offset % 4 and raw[offset] <= 0x2e
            and raw[offset + 1:offset + 3] == b'\0\0' and raw[offset + 3] in NATIVE_FLAGS)


@dataclass(frozen=True, slots=True)
class Message:
    start: int
    end: int
    tokens: tuple
    spans: tuple


def literal(value):
    return (type(value) is str and any(c.isalnum() for c in value)
            and all(not unicodedata.category(c).startswith('C') for c in value))


def fragments(tokens, glyph_map):
    bound = len(tokens)
    if bound >= 3 and tokens[-3] in (0x23, 0x1b) and tokens[-2] == 0x8000 and tokens[-1] < 0x8000:
        bound -= 3
    if any(value != 0x2c and not 0x8000 <= value < 0x8000 + len(glyph_map) for value in tokens[:bound]):
        return
    ranges = [i for i in range(bound) if tokens[i] == 0x2c]
    for start, end in zip([-1, *ranges], [*ranges, bound], strict=True):
        start += 1
        text = ''.join(glyph_map[token - 0x8000] for token in tokens[start:end])
        stripped = text.strip()
        if literal(stripped):
            first = start + len(text) - len(text.lstrip())
            yield first, first + len(stripped), stripped


def scene(raw, glyph_map):
    count = script_header(raw)
    branches, speakers, units, spans = [], {}, [], []
    message_ids = set()
    end_of_message = BASE
    for pos in range(BASE, len(raw) - 7, 4):
        if pos < end_of_message:
            continue
        if raw[pos] in BRANCH_OPS and raw[pos + 1:pos + 4] == b'\0\0\x80':
            address, = U32.unpack_from(raw, pos + 4)
            address += BASE
            if not opcode_target(raw, address):
                fail('branch', 'HuneX branch points outside known instruction boundaries')
            branches.append((pos + 4, address))
        if raw[pos:pos + 8] == SPEAKER:
            start = pos + 8
            if start + 2 <= len(raw) and 0x8000 <= U16.unpack_from(raw, start)[0] < 0x8000 + len(glyph_map):
                tokens, end = read_words(raw, start)
                if (raw[end:end + 8] == MESSAGE and len(tokens) <= 120
                        and all(0x8000 <= token < 0x8000 + len(glyph_map) for token in tokens)):
                    label = ''.join(glyph_map[token - 0x8000] for token in tokens).strip()
                    if literal(label):
                        speakers[end] = label
        if raw[pos:pos + 8] != MESSAGE:
            continue
        if pos + 12 >= len(raw):
            fail('bounds', 'HuneX message header is incomplete')
        message, = U32.unpack_from(raw, pos + 8)
        if message in message_ids:
            fail('variant', 'HuneX scene has repeated native message identifiers')
        message_ids.add(message)
        tokens, end = read_words(raw, pos + 12)
        end_of_message = end
        eligible = []
        for ordinal, (start, finish, text) in enumerate(fragments(tokens, glyph_map)):
            key = f'message-{message}-{ordinal}'
            units.append(Unit(key, text, speaker=speakers.get(pos), order=len(units)))
            eligible.append((key, start, finish))
        if eligible:
            spans.append(Message(pos + 12, end, tokens, tuple(eligible)))
    if len(message_ids) != count:
        fail('variant', 'HuneX native message counter differs from parsed records')
    return tuple(units), tuple(spans), tuple(branches)


class HeseDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit PC HuneX glyph dialogue variant')

    def parse(self, raw, config):
        self.validate_config(config)
        _, native, glyph_map = split(raw)
        units, spans, branches = scene(native, glyph_map)
        return Document(ID, raw, units, (spans, branches))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract', 'Expected an inspected HuneX scene and translation mapping')
        before = self.parse(document.raw, config)
        if before != document:
            fail('snapshot', 'HuneX scene differs from its inspected projection')
        prefix, raw, glyph_map = split(before.raw)
        alphabet = {value: index + 0x8000 for index, value in enumerate(glyph_map)}
        expected = {unit.key: unit.source for unit in before.units}
        edits = {}
        for key, target in translations.items():
            if (type(key) is not str or key not in expected or key in edits or not literal(target)
                    or target != target.strip() or len(target) >= MAX_MESSAGE_WORDS):
                fail('literal', 'Invalid or repeated HuneX translation')
            if target == expected[key]:
                continue
            try:
                edits[key] = tuple(alphabet[char] for char in target)
            except KeyError as error:
                raise FormatError('encoding', 'HuneX original font charset lacks a requested glyph') from error
            expected[key] = target
        if not edits:
            return before.raw
        spans, branches = before.state
        data = bytearray()
        ends, deltas, starts = [], [], []
        cursor, delta = 0, 0
        for span in spans:
            if not any(key in edits for key, _, _ in span.spans):
                continue
            tokens = list(span.tokens)
            for key, start, end in reversed(span.spans):
                if key in edits:
                    tokens[start:end] = edits[key]
            if len(tokens) >= MAX_MESSAGE_WORDS:
                fail('limit', 'HuneX rendered message exceeds its native glyph budget')
            payload = b''.join(U16.pack(token) for token in (*tokens, 0))
            payload += bytes(-len(payload) % 4)
            data.extend(raw[cursor:span.start])
            data.extend(payload)
            delta += len(payload) - (span.end - span.start)
            starts.append(span.start)
            ends.append(span.end)
            deltas.append(delta)
            cursor = span.end
        data.extend(raw[cursor:])
        data.extend(bytes(-len(data) % 32))

        def relocated(position):
            i = bisect_right(ends, position)
            if i < len(starts) and starts[i] <= position < ends[i]:
                fail('branch', 'HuneX branch references bytes within translated glyphs')
            return position + (deltas[i - 1] if i else 0)

        for operand, address in branches:
            U32.pack_into(data, relocated(operand), relocated(address) - BASE)
        result = prefix + bytes(data)
        after = self.parse(result, config)
        if [(unit.key, unit.source, unit.speaker) for unit in after.units] != [
                (unit.key, expected[unit.key], unit.speaker) for unit in before.units]:
            fail('projection', 'HuneX translation altered text or source speaker identities')
        return result
