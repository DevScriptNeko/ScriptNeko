# SPDX-License-Identifier: GPL-3.0-only
"""Plain RScript GSC message bodies in the witnessed modern little-endian layout."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit
from . import custom_font_literals as private_font

FORMAT = 'vn_liar_plain:gsc-messages'
CONFIG = {'variant': 'gsc-modern-36-cp932-txt-v1'}
LIMIT = 32 * 1024**2
MAX_STRINGS = 100000
MAX_LITERAL_BYTES = 16384
HEADER = Struct('<9I')
U32 = Struct('<I')
U16 = Struct('<H')
# Operand lengths excluding the opcode. Only the locally witnessed dialect.
WIDTHS = {
    0: {8, 10, 26, 27, 50, 52, 55, 57, 68, 69},
    4: {3, 4, 5, 13, 16, 21, 44, 46, 65, 67, 72, 74, 94, 230},
    8: {12, 18, 20, 24, 35, 36, 37, 40, 41, 42, 43, 45, 47, 49, 61, 62, 64,
        92, 93, 95, 96, 97, 98, 103, 121, 132},
    12: {28, 60, 73, 90, 100, 107, 134},
    16: {23, 38, 63, 66, 70, 71, 77, 104, 108, 130},
    20: {33, 34, 56, 75, 91, 106, 131, 135, 225},
    24: {30, 82},
    28: {81},
    44: {200},
    48: {15},
}
OPERANDS = {opcode: width for width, opcodes in WIDTHS.items() for opcode in opcodes}
# Backslash sequences are checked after decoding so CP932 lead/trail pairs stay intact.
MARKER = '[[GSC:1B1C]]'
NATIVE_MARKER = '\x1b\x1c'
MARKUP = re.compile(re.escape(MARKER) + r'|\\(?:[A-Za-z][0-9]*|.)|[\r\n\t]')


def fail(code, message):
    raise FormatError(code, message)


def scalar(raw, pos):
    return U32.unpack_from(raw, pos)[0]


@dataclass(frozen=True)
class State:
    table: int
    pool: int
    tail: int
    positions: tuple[int, ...]


def text_value(raw, pool, tail, offset):
    if offset >= tail - pool:
        fail('layout', 'GSC string offset is outside its pool')
    start = pool + offset
    if offset and raw[start - 1] != 0:
        fail('layout', 'GSC string reference does not start at a literal boundary')
    end = raw.find(b'\0', start, min(tail, start + MAX_LITERAL_BYTES + 1))
    if end < 0:
        fail('layout', 'GSC string is too long or missing its terminator')
    return raw[start:end]


def line(raw):
    try:
        decoded = raw.decode('cp932', errors='strict')
    except UnicodeError:
        return None
    if MARKER in decoded:
        return None
    decoded = decoded.replace(NATIVE_MARKER, MARKER)
    if not decoded.replace(MARKER, '').strip() or any(ord(ch) < 32 and ch not in '\t\r\n' or ord(ch) == 127 for ch in decoded):
        return None
    return decoded


class LiarGsc:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) not in (CONFIG, {'variant': private_font.VARIANT}):
            fail('config', 'Select the plain modern GSC dialogue variant')

    def parse(self, raw, value):
        self.validate_config(value)
        read_literal = private_font.render_text if value['variant'] == private_font.VARIANT else line
        if type(raw) is not bytes or not HEADER.size <= len(raw) <= LIMIT:
            fail('limit', 'GSC byte size is outside its bounds')
        length, header, code_len, index_len, pool_len, block_len, words, labels, names = HEADER.unpack_from(raw)
        table = HEADER.size + code_len
        pool = table + index_len
        tail = pool + pool_len
        if (length != len(raw) or header != HEADER.size or code_len % 2 or not 4 <= index_len <= MAX_STRINGS * 4
                or index_len % 4 or pool_len < 1 or block_len % 4 or labels % 4
                or tail + block_len + 2 * words + 2 * labels + names != length):
            fail('layout', 'GSC sections do not match the plain modern layout')
        offsets = tuple(scalar(raw, i) for i in range(table, pool, 4))
        pool_strings = {offset: text_value(raw, pool, tail, offset) for offset in set(offsets)}
        strings = tuple(pool_strings[offset] for offset in offsets)
        units, positions, boundaries, jumps = [], [], set(), set()
        pos = HEADER.size
        while pos < table:
            opcode = U16.unpack_from(raw, pos)[0]
            family = opcode & 0xF000
            if family:
                operands = 4 if family == 0xF000 else 6
            else:
                operands = OPERANDS.get(opcode)
                if operands is None:
                    fail('opcode', 'GSC contains an unwitnessed opcode')
            end = pos + U16.size + operands
            if end > table:
                fail('layout', 'GSC instruction exceeds the code section')
            boundaries.add(pos - HEADER.size)
            if opcode in (3, 4, 5, 200):
                target = scalar(raw, pos + 2)
                if target != code_len or opcode == 200:
                    jumps.add(target)
            if opcode in (81, 82):
                body_pos = pos + (22 if opcode == 81 else 18)
                name = scalar(raw, pos + 18) if opcode == 81 else 0
                body = scalar(raw, body_pos)
                if max(name, body) >= len(strings):
                    fail('layout', 'GSC dialogue refers outside its string table')
                source = read_literal(strings[body]) if body else None
                if source is not None:
                    speaker = read_literal(strings[name]) if name else None
                    units.append(Unit(f'txt-{pos - HEADER.size:08x}', source, speaker=speaker, order=len(units)))
                    positions.append(body_pos)
            pos = end
        if jumps - boundaries:
            fail('layout', 'GSC jump target is not an instruction boundary')
        return Document(FORMAT, raw, tuple(units), State(table, pool, tail, tuple(positions)))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'GSC rebuild requires a document and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or type(document.state) is not State or document.state != baseline.state:
            fail('snapshot', 'GSC source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'GSC replacement references an unknown message')
        private = value['variant'] == private_font.VARIANT
        invalid = private_font.invalid_edit if private else line_candidate_invalid
        raw, state = baseline.raw, baseline.state
        prefix, indices, strings = bytearray(raw[:state.table]), bytearray(), bytearray()
        for unit, pos in zip(baseline.units, state.positions, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if type(target) is not str or len(target) > 8192 or invalid(target, unit.source):
                fail('literal', 'GSC target must be nonempty and preserve native control sequences')
            try:
                encoded = (private_font.encode_text(target) if private
                           else target.replace(MARKER, NATIVE_MARKER).encode('cp932', errors='strict'))
            except UnicodeError as error:
                raise FormatError('encoding', 'GSC target is not representable in CP932') from error
            if (state.pool - state.table + len(indices) + 4 > MAX_STRINGS * 4
                    or len(encoded) > MAX_LITERAL_BYTES
                    or len(raw) + len(indices) + len(strings) + len(encoded) + 5 > LIMIT):
                fail('limit', 'GSC rebuilt byte size exceeds its bounds')
            U32.pack_into(prefix, pos, (state.pool - state.table + len(indices)) // 4)
            indices.extend(U32.pack(state.tail - state.pool + len(strings)))
            strings.extend(encoded + b'\0')
        if not indices:
            return raw
        U32.pack_into(prefix, 0, len(raw) + len(indices) + len(strings))
        U32.pack_into(prefix, 12, state.pool - state.table + len(indices))
        U32.pack_into(prefix, 16, state.tail - state.pool + len(strings))
        result = b''.join((prefix, raw[state.table:state.pool], indices, raw[state.pool:state.tail], strings, raw[state.tail:]))
        fresh = self.parse(result, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'GSC readback differs in text or speaker mapping')
        return result


def line_candidate_invalid(text, source):
    return (not text.replace(MARKER, '').strip() or any(ord(ch) < 32 and ch not in '\t\r\n' or ord(ch) == 127 for ch in text)
            or MARKUP.findall(text) != MARKUP.findall(source))





