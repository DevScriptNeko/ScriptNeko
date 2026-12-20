# SPDX-License-Identifier: GPL-3.0-only
"""Independent plain HCB paired-speech projection and append-only edit route."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import struct

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_fvp_plain:hcb-paired'
VARIANT = 'hcb-cp932-paired-speech-trampoline-v1'
LIMIT = 64 * 1024**2
MAX_UNITS = 100_000
WIDTH = [1] * 0x28
for _opcode in (0x01, 0x03, 0x0b, 0x0f, 0x11, 0x15, 0x17):
    WIDTH[_opcode] = 3
for _opcode in (0x02, 0x06, 0x07, 0x0a, 0x0d):
    WIDTH[_opcode] = 5
for _opcode in (0x0c, 0x10, 0x12, 0x16, 0x18):
    WIDTH[_opcode] = 2
WIDTH[0x0e] = 0
U32 = struct.Struct('<I')
HASH = re.compile(r'[0-9a-f]{64}\Z')
NAME = re.compile(r'[A-Za-z .-]{2,35}\Z')
UNSAFE = re.compile(r'[\x00-\x1f\x7f<>\[\]{}\\%$@^|]')
MARKER = re.compile(r'\[\[~(?:1|2)?\]\]')
FIRST = '[[~1]]'
SECOND = '[[~2]]'
BOTH = '[[~]]'
MARKERS = {('~', '~'): BOTH, ('~', ' '): FIRST, (' ', '~'): SECOND}
KEYS = {'variant', 'original_code_end', 'tail_sha256', 'first_call', 'second_call',
        'name_call', 'speaker_sites'}
EXACT_FLAGS = b'\x08\x08\x08\x02'


def fail(code, message):
    raise FormatError(code, message)


def integer(raw, at):
    return U32.unpack_from(raw, at)[0]


def config(value):
    if not isinstance(value, Mapping):
        fail('config', 'Expected explicit HCB paired-speech configuration')
    cfg = dict(value)
    if (set(cfg) != KEYS or cfg['variant'] != VARIANT or type(cfg['tail_sha256']) is not str
            or HASH.fullmatch(cfg['tail_sha256']) is None):
        fail('config', 'Expected explicit HCB paired-speech configuration')
    if any(type(cfg[key]) is not int or not 8 <= cfg[key] <= LIMIT
           for key in ('original_code_end', 'first_call', 'second_call', 'name_call')):
        fail('config', 'HCB requires bounded native offsets')
    actors = cfg['speaker_sites']
    if (type(actors) not in (tuple, list) or len(actors) > 256
            or any(type(row) not in (tuple, list) or len(row) != 2
                   or any(type(n) is not int or not 4 <= n < cfg['original_code_end'] for n in row)
                   for row in actors)
            or len({row[0] for row in actors}) != len(actors)):
        fail('config', 'HCB actor witness offsets must be unique and bounded')
    cfg['speaker_sites'] = tuple(tuple(row) for row in actors)
    return cfg


@dataclass(frozen=True)
class Line:
    first: int
    first_end: int
    second: int
    second_end: int
    source: str
    speaker: str | None


@dataclass(frozen=True)
class State:
    code_end: int
    digest: bytes
    lines: tuple


def instruction(raw, at, end):
    if not 4 <= at < end:
        fail('layout', 'HCB instruction lies outside the bytecode')
    op = raw[at]
    if op >= len(WIDTH):
        fail('opcode', 'Unknown HCB instruction')
    if op != 0x0e:
        stop = at + WIDTH[op]
        if stop > end:
            fail('layout', 'Truncated HCB instruction')
        return op, stop
    if at + 2 >= end:
        fail('layout', 'Truncated HCB string instruction')
    length = raw[at + 1]
    stop = at + 2 + length
    if not length or stop > end or raw[stop - 1] != 0 or b'\0' in raw[at + 2:stop - 1]:
        fail('layout', 'Invalid HCB string length or terminator')
    return op, stop


def string_instruction(raw, at, initial_end, code_end):
    op, stop = instruction(raw, at, initial_end)
    if op == 0x0e:
        return stop, raw[at + 2:stop - 1]
    if op != 6:
        return None
    dst = integer(raw, at + 1)
    if not initial_end <= dst < code_end:
        return None
    inner, back = instruction(raw, dst, code_end)
    if inner != 0x0e or back + 5 > code_end or raw[back] != 6:
        fail('layout', 'HCB edit trampoline lacks a native push and return')
    resume = integer(raw, back + 1)
    if not at + 5 <= resume <= initial_end or resume - at > 257 or any(raw[at + 5:resume]):
        fail('layout', 'Invalid HCB edit trampoline return')
    return resume, raw[dst + 2:back - 1]


def plain(value):
    return bool(value.strip()) and UNSAFE.search(value) is None


def paired(first, second):
    try:
        a, b = first.decode('cp932'), second.decode('cp932')
    except UnicodeError:
        return None
    if not plain(a) or not plain(b) or a.replace('~', ' ') != b.replace('~', ' '):
        return None
    return ''.join(MARKERS.get((x, y), x) for x, y in zip(a, b, strict=True))


def string_at(raw, at, code_end):
    op, end = instruction(raw, at, code_end)
    if op != 0x0e:
        fail('layout', 'HCB actor label is not a literal string')
    try:
        return raw[at + 2:end - 1].decode('cp932'), end
    except UnicodeError as error:
        raise FormatError('encoding', 'HCB actor label is not CP932') from error


def speaker_map(raw, cfg, initial_end):
    names = {}
    for func, label in cfg['speaker_sites']:
        if not func < label or raw[func:func + 3] not in (b'\x01\x03\0', b'\x01\x05\0'):
            fail('layout', 'HCB actor witness has no explicit function entry')
        current = func
        while current < label:
            opcode, next_instruction = instruction(raw, current, initial_end)
            if current != func and opcode == 1:
                fail('layout', 'HCB actor witness leaves its own function')
            current = next_instruction
        if current != label:
            fail('layout', 'HCB actor witness is not at an instruction boundary')
        name, end = string_at(raw, label, initial_end)
        flag, call = instruction(raw, end, initial_end)
        op, stop = instruction(raw, call, initial_end)
        if (NAME.fullmatch(name) is None or flag not in (8, 9, 12) or op != 2
                or integer(raw, call + 1) != cfg['name_call']):
            fail('layout', 'HCB actor witness is not passed to its pinned name handler')
        names[func] = name
    return names


def parse_lines(raw, cfg):
    if type(raw) is not bytes or not 16 <= len(raw) <= LIMIT:
        fail('limit', 'HCB exceeds its bounded native input size')
    initial_end = cfg['original_code_end']
    code_end = integer(raw, 0)
    if not 8 <= initial_end <= code_end <= len(raw) - 4 or sha256(raw[code_end:]).hexdigest() != cfg['tail_sha256']:
        fail('layout', 'HCB bytecode or opaque trailer does not match its configuration')
    for offset in (cfg['first_call'], cfg['second_call'], cfg['name_call']):
        if offset + 3 > initial_end or raw[offset] != 1:
            fail('layout', 'HCB pinned handler must be a function boundary')
    names = speaker_map(raw, cfg, initial_end)
    jumps = {integer(raw, code_end)}
    original_targets = set(jumps)
    boundary = bytearray(code_end)
    current = 4
    while current < code_end:
        boundary[current] = 1
        op, stop = instruction(raw, current, code_end)
        if op in (2, 6, 7):
            target = integer(raw, current + 1)
            jumps.add(target)
            if current < initial_end:
                original_targets.add(target)
        current = stop
    if current != code_end or any(not 4 <= position < code_end or not boundary[position] for position in jumps):
        fail('layout', 'HCB control target is not an instruction boundary')

    first_flags = EXACT_FLAGS + U32.pack(cfg['first_call'])
    second_flags = EXACT_FLAGS + U32.pack(cfg['second_call'])
    previous, current, lines = 0, 4, []
    while current < initial_end:
        first = string_instruction(raw, current, initial_end, code_end)
        if first is not None:
            first_end, text = first
            following = first_end + len(first_flags)
            if following < initial_end and raw[first_end:following] == first_flags:
                second = string_instruction(raw, following, initial_end, code_end)
                if second is not None:
                    second_end, copy = second
                    after = second_end + len(second_flags)
                    if (after <= initial_end and raw[second_end:after] == second_flags
                            and first_end >= current + 5 and second_end >= following + 5
                            and not any(position in original_targets for position in range(first_end, after))):
                        source = paired(text, copy)
                        if source is not None:
                            actor = None
                            if previous and raw[previous] == 2 and previous + 5 == current and current not in original_targets:
                                actor = names.get(integer(raw, previous + 1))
                            lines.append(Line(current, first_end, following, second_end, source, actor))
                            if len(lines) > MAX_UNITS:
                                fail('limit', 'HCB exceeds its editable dialogue bound')
                            previous, current = after - 5, after
                            continue
        previous = current
        if first is not None:
            current = first[0]
        else:
            _, current = instruction(raw, current, initial_end)
    return State(code_end, sha256(raw).digest(), tuple(lines))


def replacement(target, source):
    if type(target) is not str or len(target) > 8192 or MARKER.findall(target) != MARKER.findall(source):
        fail('control', 'HCB target must retain its original native layout markers')
    if not plain(MARKER.sub(' ', target)) or '~' in MARKER.sub('', target):
        fail('literal', 'HCB target contains unsupported control syntax')
    variants = []
    for marker, other in ((FIRST, SECOND), (SECOND, FIRST)):
        translated = target.replace(marker, '~').replace(other, ' ').replace(BOTH, '~')
        try:
            data = translated.encode('cp932', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'HCB target is not representable in CP932') from error
        if not 1 <= len(data) <= 254:
            fail('limit', 'HCB target must fit the original one-byte string length')
        variants.append(data)
    return variants


class HcbPaired:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        config(value)

    def parse(self, raw, value):
        state = parse_lines(raw, config(value))
        units = tuple(Unit(f'pair-{line.first:08x}', line.source, speaker=line.speaker, order=i)
                      for i, line in enumerate(state.lines))
        return Document(FORMAT, raw, units, state)

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('snapshot', 'Expected an HCB dialogue snapshot and replacement mapping')
        raw = document.raw
        changes = {}
        for key, text in replacements.items():
            if type(key) is not str or key in changes or len(changes) >= MAX_UNITS:
                fail('mapping', 'HCB replacement keys must be bounded and unique')
            changes[key] = text
        baseline = self.parse(raw, value)
        if document.raw is not raw or document != baseline or type(document.state) is not State or document.state != baseline.state:
            fail('snapshot', 'HCB dialogue snapshot changed')
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('literal', 'HCB replacement references an unknown line')
        body = bytearray(raw[:baseline.state.code_end])
        for line, unit in zip(baseline.state.lines, baseline.units, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            a, b = replacement(target, unit.source)
            for start, stop, data in ((line.first, line.first_end, a), (line.second, line.second_end, b)):
                if len(body) + len(data) + 8 > LIMIT:
                    fail('limit', 'HCB output exceeds its bound')
                body[start:stop] = b'\x06' + U32.pack(len(body)) + bytes(stop - start - 5)
                body.extend(bytes((0x0e, len(data) + 1)) + data + b'\0\x06' + U32.pack(stop))
        if len(body) == baseline.state.code_end:
            return raw
        U32.pack_into(body, 0, len(body))
        candidate = bytes(body) + raw[baseline.state.code_end:]
        fresh = self.parse(candidate, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('integrity', 'HCB edits changed logical pair or speaker mapping')
        return candidate
