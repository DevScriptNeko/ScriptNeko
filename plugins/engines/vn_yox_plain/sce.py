# SPDX-License-Identifier: GPL-3.0-only
"""Plain ADV+++ MUSICUS! SCE messages with native voice-group linkage."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_yox_plain:sce'
CONFIG = {'variant': 'advppp-musicus-sce-v16-cp932-v1'}
MAGIC = b'YOX\0\0\0\0\x10'
MAX_FILE = 4 * 1024**2
MAX_TEXT = 65536
U32 = Struct('<I')
SIZES = Struct('<III')
OPERAND = Struct('<BI')
HEADER = 48
CALL = 1
ARGS3 = 5
TEXT = 0x3f
VOICE = 147
CONTROL = re.compile(r'@[A-Z]|@')
ARITY = {
    0x01: 1, 0x03: 1, 0x04: 2, 0x05: 3, 0x06: 4, 0x07: 1, 0x08: 0,
    0x0d: 0, 0x0e: 1, 0x0f: 1, 0x11: 1, 0x12: 3, 0x13: 3, 0x15: 3,
    0x16: 3, 0x17: 3, 0x18: 5, 0x19: 1, 0x1d: 5, 0x26: 2, 0x27: 3,
    0x28: 2, 0x29: 2, 0x2a: 2, 0x2b: 2, 0x2c: 2, 0x2d: 2, 0x2e: 3,
    0x30: 3, 0x33: 2, 0x34: 2, 0x35: 2, 0x37: 2, 0x3a: 1, TEXT: 1,
}
BRANCH_FIELDS = {0x11: (0,), 0x12: (2,), 0x13: (2,), 0x15: (2,), 0x16: (2,), 0x17: (2,),
                 0x18: (1, 2, 3, 4), 0x19: (0,), 0x1d: (4,)}
OTHER = frozenset((1, 2, 4))


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Script:
    code: bytes
    pool: bytes
    offsets: tuple[int, ...]
    rows: tuple
    destinations: frozenset[int]


def read_script(raw):
    if type(raw) is not bytes or not HEADER < len(raw) <= MAX_FILE or not raw.startswith(MAGIC):
        fail('variant', 'SCE requires the plain native MUSICUS! v16 script header')
    code_size, pool_size, index_size = SIZES.unpack_from(raw, 8)
    pool_at = HEADER + code_size
    index_at = pool_at + pool_size
    if not code_size or index_size % 4 or index_at + index_size != len(raw):
        fail('layout', 'SCE native section lengths do not match the script')
    code = raw[HEADER:pool_at]
    pool = raw[pool_at:index_at]
    offsets = tuple(n for n in range(len(pool)) if n == 0 or pool[n - 1] == 0)
    index = tuple(item[0] for item in U32.iter_unpack(raw[index_at:]))
    if (pool and pool[-1] != 0) or index != offsets:
        fail('layout', 'SCE string directory does not match its native pool')
    try:
        strings = tuple(s.decode('cp932', errors='strict') for s in pool[:-1].split(b'\0')) if pool else ()
    except UnicodeError as error:
        raise FormatError('encoding', 'SCE native strings must be CP932') from error
    position = 0
    rows, destinations = [], set()
    while position < len(code):
        opcode = code[position]
        count = ARITY.get(opcode)
        if count is None:
            fail('opcode', 'SCE contains a command outside the qualified opcode map')
        end = position + 1 + OPERAND.size * count
        if end > len(code):
            fail('truncated', 'SCE typed operand exceeds the instruction stream')
        values = tuple(OPERAND.iter_unpack(code[position + 1:end]))
        branches = BRANCH_FIELDS.get(opcode, ())
        for i, (kind, value) in enumerate(values):
            allowed = (16,) if i in branches else (64,) if opcode == TEXT else OTHER
            if kind not in allowed or (kind in (4, 64) and value >= len(strings)):
                fail('layout', 'SCE operand type or string index is outside its qualified schema')
            if kind == 16:
                destinations.add(value)
        rows.append((position, opcode, values))
        position = end
    if destinations - {pos for pos, _, _ in rows}:
        fail('layout', 'SCE branch target does not align to a native instruction')
    return Script(code, pool, offsets, tuple(rows), frozenset(destinations)), strings


def voice_group(script, i):
    if i < 2:
        return None
    message, _, _ = script.rows[i]
    call, opcode, values = script.rows[i - 1]
    _, prep, operands = script.rows[i - 2]
    if (opcode != CALL or values != ((1, VOICE),) or prep != ARGS3
            or call in script.destinations or message in script.destinations):
        return None
    (a, group), (b, clip), (c, flag) = operands
    if (a, b, c) != (1, 1, 1) or not 0 <= group <= 30 or not 1 <= clip <= 7508 or flag != 0xffffffff:
        return None
    return f'Voice group {group:02d}'


def allowed_text(text):
    return bool(text.strip()) and not any(ord(c) < 32 or c == '\x7f' for c in text)


class MusicusSce:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact plain MUSICUS! ADV+++ v16 script')

    def parse(self, raw, config):
        self.validate_config(config)
        script, strings = read_script(raw)
        units, spans = [], []
        for i, (at, opcode, operands) in enumerate(script.rows):
            if opcode != TEXT:
                continue
            body = strings[operands[0][1]]
            if allowed_text(body):
                units.append(Unit(f'sce-{at:06x}', body, speaker=voice_group(script, i), order=len(units)))
                spans.append(at)
        return Document(ID, raw, tuple(units), (script, tuple(spans)))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'SCE rebuild requires a native snapshot and replacement mapping')
        baseline = self.parse(document.raw, config)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'SCE script snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {u.key for u in baseline.units}:
            fail('key', 'SCE replacement references an unknown displayed line')
        script, spans = baseline.state
        code = bytearray(script.code)
        pool = bytearray(script.pool)
        offsets = list(script.offsets)
        for unit, at in zip(baseline.units, spans, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if (type(target) is not str or not allowed_text(target)
                    or CONTROL.findall(target) != CONTROL.findall(unit.source)):
                fail('literal', 'SCE target must keep the native message controls')
            try:
                raw = target.encode('cp932', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'SCE target cannot be encoded as CP932') from error
            if len(raw) > MAX_TEXT or HEADER + len(code) + len(pool) + len(raw) + 5 + len(offsets) * 4 > MAX_FILE:
                fail('limit', 'SCE replacement exceeds its native string bound')
            U32.pack_into(code, at + 2, len(offsets))
            offsets.append(len(pool))
            pool.extend(raw + b'\0')
        if len(offsets) == len(script.offsets):
            return baseline.raw
        prefix = bytearray(baseline.raw[:HEADER])
        SIZES.pack_into(prefix, 8, len(code), len(pool), len(offsets) * 4)
        output = b''.join((prefix, code, pool, *(U32.pack(offset) for offset in offsets)))
        fresh = self.parse(output, config)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'SCE edited text or native voice-group link differs')
        return output
