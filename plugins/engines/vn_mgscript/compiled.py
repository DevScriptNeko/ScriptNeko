"""Bounded native MGSC1 literal editing, preserving compiled control flow.

SPDX-License-Identifier: GPL-3.0-only
"""
from bisect import bisect_right
from dataclasses import dataclass
import json
from pathlib import Path
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_mgscript:compiled'
VARIANT = 'mgsc1-native-bilingual-v1'
CONTRACTS = json.loads(Path(__file__).with_name('compiled_contracts.json').read_bytes())
MAX_BYTES = 8 * 1024**2
MAX_OPERANDS = 400000
CONTROLS = re.compile(r'<[^<>\r\n]*>|\{[^{}\r\n]*\}|\\.|[<>\x00-\x1f\x7f]')


def fail(code, message):
    raise FormatError(code, message)


def parameters(config):
    try:
        cfg = dict(config)
    except (ValueError, TypeError) as error:
        raise FormatError('config', 'Invalid MGSC configuration') from error
    if (set(cfg) != {'variant', 'language', 'contract'} or cfg['variant'] != VARIANT
            or cfg['language'] not in ('ja', 'en') or cfg['contract'] not in CONTRACTS):
        fail('config', 'Select a qualified MGSC compiler contract and language')
    return CONTRACTS[cfg['contract']], 0 if cfg['language'] == 'ja' else 2


@dataclass(frozen=True)
class String:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class State:
    origin: int
    length: int
    pointers: tuple
    spans: tuple


class Reader:
    def __init__(self, raw, contract):
        self.raw, self.position, self.contract = raw, 0, contract
        self.operands = 0

    def take(self, count):
        end = self.position + count
        if not 0 <= count <= len(self.raw) - self.position:
            fail('bounds', 'MGSC field exceeds its bounded extent')
        data = self.raw[self.position:end]
        self.position = end
        return data

    def number(self, width):
        return int.from_bytes(self.take(width), 'little')

    def text(self):
        start = self.position
        count = 0
        for shift in range(0, 35, 7):
            digit = self.number(1)
            count |= (digit & 127) << shift
            if digit < 128:
                break
        else:
            fail('bounds', 'MGSC string length does not terminate')
        if count > 1024**2 or (shift and digit == 0):
            fail('limit', 'MGSC string length is over budget or noncanonical')
        try:
            text = self.take(count).decode('utf8')
        except UnicodeError as error:
            raise FormatError('encoding', 'MGSC string must be UTF-8') from error
        return String(text, start, self.position)

    def pointer(self):
        return self.position, self.number(4)

    def operation(self, depth):
        code = self.number(2)
        arity = self.contract['operands'].get(str(code))
        if arity is None:
            fail('variant', 'Unknown MGSC operation in the selected compiler contract')
        return code, tuple(self.value(depth + 1) for _ in range(arity))

    def reference(self, depth):
        self.text()
        self.value(depth + 1)
        continuation = self.number(1)
        if continuation not in (0, 1):
            fail('metadata', 'Invalid MGSC reference continuation')
        if continuation:
            if depth >= 24 or self.number(2) != 5:
                fail('metadata', 'Invalid nested MGSC reference')
            self.reference(depth + 1)

    def value(self, depth=0):
        self.operands += 1
        if depth > 24 or self.operands > MAX_OPERANDS:
            fail('limit', 'MGSC operands exceed the nesting or item budget')
        kind = self.number(2)
        if kind == 1:
            return None
        if kind == 2:
            self.take(4)
        elif kind == 3:
            return self.text()
        elif kind == 4:
            if self.number(1) not in (0, 1):
                fail('metadata', 'MGSC boolean is noncanonical')
        elif kind == 5:
            self.reference(depth)
        elif kind == 6:
            self.operation(depth)
        elif kind == 8:
            if self.number(2) >= self.contract.get('math_operations', 11):
                fail('variant', 'Unknown MGSC math operation')
            self.value(depth + 1)
            self.value(depth + 1)
        else:
            fail('variant', 'Unknown MGSC native value type')
        return None


def parse(raw, contract, slot):
    if type(raw) is not bytes or not 20 <= len(raw) <= MAX_BYTES or raw[:8] != b'MGSC\x01\0\0\0':
        fail('variant', 'Expected the exact native MGSC version 1 header')
    reader = Reader(raw, contract)
    reader.take(8)
    labels, lines, length = (reader.number(4) for _ in range(3))
    if not 1 <= labels <= 10000 or not 0 <= lines <= 100000:
        fail('limit', 'MGSC label or line table exceeds its item budget')
    names, pointers = set(), []
    for _ in range(labels):
        label = reader.text().text
        if not label or label in names:
            fail('metadata', 'MGSC native block labels must be unique')
        names.add(label)
        pointers.append(reader.pointer())
    pointers.extend(reader.pointer() for _ in range(lines))
    origin = reader.position
    if origin + length != len(raw):
        fail('metadata', 'MGSC instruction segment length does not close')
    boundaries, units, spans, message = set(), [], [], 0
    while reader.position < len(raw):
        if len(boundaries) >= 200000:
            fail('limit', 'MGSC instruction count exceeds its budget')
        boundaries.add(reader.position - origin)
        command = reader.number(2)
        if command == 0:
            continue
        if command == 1:
            reader.take(4)
        elif command == 2:
            operation, values = reader.operation(0)
            if operation != contract['output_line']:
                continue
            message += 1
            value, name = values[slot + 1], values[slot]
            if type(value) is not String or not value.text.strip() or '\0' in value.text:
                continue
            speaker = name.text.strip() if type(name) is String else None
            units.append(Unit(f'line-{message:06d}', value.text, speaker=speaker or None, order=len(units)))
            spans.append(value)
        elif command == 3:
            reader.value()
            pointers.append(reader.pointer())
        elif command == 4:
            reader.text()
            reader.text()
            reader.value()
        elif command == 5:
            if reader.number(2) != 5:
                fail('metadata', 'MGSC assignment requires a native reference')
            reader.reference(0)
            reader.value()
        elif command == 6:
            pointers.append(reader.pointer())
        else:
            fail('variant', 'Unknown MGSC command')
    boundaries.add(length)
    if any(target not in boundaries for _, target in pointers):
        fail('metadata', 'MGSC line, label or branch points outside native instruction boundaries')
    return Document(FORMAT, raw, tuple(units), State(origin, length, tuple(pointers), tuple(spans)))


def literal(value):
    try:
        body = value.encode('utf8')
    except UnicodeError as error:
        raise FormatError('encoding', 'Edited MGSC text must be UTF-8') from error
    if len(body) > 1024**2:
        fail('limit', 'Edited MGSC literal exceeds its byte budget')
    digits, count = [], len(body)
    while count >= 128:
        digits.append((count & 127) | 128)
        count >>= 7
    return bytes((*digits, count)) + body


class MGScriptCompiled:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        parameters(config)

    def parse(self, raw, config):
        return parse(raw, *parameters(config))

    def render(self, document, translations, config):
        contract, slot = parameters(config)
        if type(document) is not Document or len(translations) > 100000:
            fail('snapshot', 'Expected original native MGSC document')
        baseline = parse(document.raw, contract, slot)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'Native MGSC snapshot changed')
        changes = dict(translations)
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or type(value) is not str or not value.strip() or '\0' in value
               or CONTROLS.findall(known[key]) != CONTROLS.findall(value) for key, value in changes.items()):
            fail('literal', 'MGSC edits must preserve known text controls')
        state = baseline.state
        patches, ends, deltas = [], [], [0]
        for unit, span in zip(baseline.units, state.spans, strict=True):
            value = changes.get(unit.key, unit.source)
            if value == unit.source:
                continue
            replacement = literal(value)
            patches.append((span.start, span.end, replacement))
            ends.append(span.end)
            deltas.append(deltas[-1] + len(replacement) - (span.end - span.start))
        if not patches:
            return baseline.raw
        length = state.length + deltas[-1]
        if not 0 <= length <= MAX_BYTES - state.origin:
            fail('limit', 'Edited MGSC script exceeds its byte budget')
        patches.append((16, 20, pack('<I', length)))
        for offset, target in state.pointers:
            delta = deltas[bisect_right(ends, state.origin + target)]
            if delta:
                patches.append((offset, offset + 4, pack('<I', target + delta)))
        output, cursor = [], 0
        for start, end, value in sorted(patches):
            output.extend((baseline.raw[cursor:start], value))
            cursor = end
        output.append(baseline.raw[cursor:])
        result = b''.join(output)
        fresh = parse(result, contract, slot)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units
        ]:
            fail('metadata', 'Native MGSC write changed a dialogue identity or value')
        return result
