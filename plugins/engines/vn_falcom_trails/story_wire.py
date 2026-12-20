# SPDX-License-Identifier: GPL-3.0-only
"""Bounded native SCP literal projection for the plain Steam story scripts."""

from dataclasses import dataclass
import re
from struct import Struct, pack_into, unpack_from
from zlib import crc32


SCP_HEADER = Struct('<4s5I')
FUNCTION = Struct('<IBHB6I')
CALL = Struct('<IHHI')
ARG = Struct('<II')
VALUE_MASK = (1 << 30) - 1
LIMIT = 8 * 1024**2
DIALOGUE = {(5, 0), (5, 6)}
SYSTEM = {(5, 8)}
SCOPED = DIALOGUE | SYSTEM
LOCAL_DISPLAY = {
    'menu_additem': ((15, 1), 3, 1),
    'chr_set_display_name': ((1, 120), 2, 1),
    'ui_mapname_effect': ((22, 38), 4, 0),
}
STYLE = re.compile(r'<#[^>]*>')
CONTROL = re.compile(r'<[^>]+>|#[0-9]+[A-Za-z]|#[A-Za-z](?:_[-\w]+|\[[^\]]*\])')


class WireError(ValueError):
    """An unrecognized stock layout or an unrepresentable translation."""


def require(check, message):
    if not check:
        raise WireError(message)


def cstring(raw, offset, limit=64 * 1024):
    require(0 <= offset < len(raw), 'String reference is outside the member')
    stop = raw.find(b'\0', offset, min(len(raw), offset + limit))
    require(offset <= stop, 'String reference is not bounded by NUL')
    return raw[offset:stop].decode('utf-8', errors='strict')


def referenced(raw, word):
    require(word >> 30 == 3, 'Expected a string reference in the native script')
    return cstring(raw, word & VALUE_MASK)


def number(word):
    value = word & VALUE_MASK
    require(word >> 30 == 1, 'Expected an integer call parameter')
    return value - (1 << 30) if value & (1 << 29) else value


@dataclass(frozen=True)
class Function:
    name: str
    start: int
    calls_at: int
    calls: int
    native_index: int


@dataclass(frozen=True)
class Call:
    group: tuple[int, int]
    index: int
    words_at: int
    pairs: tuple[tuple[int, int], ...]
    literal_ordinal: int | None = None


@dataclass(frozen=True)
class Instruction:
    at: int
    op: int
    size: int


@dataclass(frozen=True)
class ArgumentPush:
    kind: int
    word: int
    offset: int | None


@dataclass(frozen=True)
class Text:
    key: str
    function: str
    group: tuple[int, int]
    source: str
    speaker_id: int | None
    code_at: int
    declaration_at: int


def function_index(raw):
    require(SCP_HEADER.size <= len(raw) <= LIMIT, 'Unexpected native script extent')
    magic, start, count, globals_at, globals_count, reserved = SCP_HEADER.unpack_from(raw)
    require(magic == b'#scp' and start == SCP_HEADER.size and reserved == 0 and 1 <= count <= 4096,
            'Unsupported native script header')
    require(start + count * FUNCTION.size <= globals_at <= len(raw) - globals_count * 8,
            'Native script tables exceed their container')
    result = []
    records = FUNCTION.iter_unpack(raw[start:start + count * FUNCTION.size])
    for native_index, (code, args, flags, defaults, defaults_at, args_at, calls, calls_at, check, name_ref) in enumerate(records):
        name = referenced(raw, name_ref)
        require(name and check == (crc32(name.encode()) ^ 0xffffffff) and flags in (0, 1), 'Function identity differs')
        require(globals_at <= code < len(raw) and calls_at + calls * CALL.size <= len(raw)
                and defaults_at + defaults * 4 <= len(raw) and args_at + args * 4 <= len(raw), 'Function slices exceed the member')
        result.append(Function(name, code, calls_at, calls, native_index))
    ordered = sorted(result, key=lambda item: item.start)
    require(len({f.start for f in ordered}) == len(ordered), 'Function entry positions overlap')
    return ordered


def indexed_calls(raw, function, local_display=None):
    for index in range(function.calls):
        owner, kind, args, at = CALL.unpack_from(raw, function.calls_at + index * CALL.size)
        require(kind <= 3 and at + args * ARG.size <= len(raw), 'Call index uses an unqualified layout')
        if kind == 0 and local_display and owner in local_display:
            count, ordinal = local_display[owner]
            require(count == args, 'Display wrapper call uses an unqualified argument count')
            yield Call((-1, owner), index, at, tuple(ARG.iter_unpack(raw[at:at + args * ARG.size])), ordinal)
        if kind != 3:
            continue
        require(owner == 0xffffffff and args >= 2, 'System call has no two-coordinate identity')
        first, first_kind, second, second_kind = unpack_from('<4I', raw, at)
        require(first_kind == second_kind == 0, 'System call coordinates are dynamic')
        group = (number(first), number(second))
        if group in SCOPED:
            beginning = at + 2 * ARG.size
            values = tuple(ARG.iter_unpack(raw[beginning:at + args * ARG.size]))
            yield Call(group, index, beginning, values)


# Instruction widths include the opcode byte. A pop sequence uses multiple two-byte records.
WIDTH = {0: 6, 1: 2, **dict.fromkeys(range(2, 9), 5), 9: 2, 10: 2, 11: 5, 12: 3, 13: 1,
         14: 5, 15: 5, **dict.fromkeys(range(16, 34), 1), 34: 10, 35: 10, 36: 4, 37: 5, 38: 3, 39: 2}


def instructions(raw, start, stop=None):
    at, bound = start, len(raw) if stop is None else stop
    far = start
    previous = None
    while at < bound:
        op = raw[at]
        size = WIDTH.get(op, 0)
        require(size and at + size <= bound, f'Unsupported opcode 0x{op:02x} at {at}')
        if op in (11, 14, 15, 37):
            target, = unpack_from('<I', raw, at + 1)
            require(start <= target <= bound, 'Branch target is outside its containing function')
            far = max(far, target)
        if op == 0:
            require(raw[at + 1] == 4, 'Push uses an unqualified parameter width')
            if previous and previous.op == 0 and previous.at + previous.size == at:
                word, = unpack_from('<I', raw, at + 2)
                if word >> 30 == 0 and start <= word <= bound:
                    far = max(far, word)
        step = Instruction(at, op, size)
        yield step
        previous = step
        if stop is None and op == 13 and at >= far:
            return
        at += size
    require(stop is not None and at == stop, 'Native tail function has no bounded return')


def visible(value):
    return bool(value.strip()) and STYLE.fullmatch(value) is None and bool(CONTROL.sub('', value).strip())


def display_wrappers(raw, functions):
    result = {}
    for function in functions:
        specification = LOCAL_DISPLAY.get(function.name)
        if specification is None:
            continue
        (first, second), count, ordinal = specification
        parameter = b'\x02' + (-4 * count).to_bytes(4, 'little', signed=True)
        expected = parameter * count + bytes((36, first, second, count))
        if raw[function.start:function.start + len(expected)] == expected:
            result[function.native_index] = (count, ordinal)
    return result


def view(raw, *, include_choices=False):
    functions = function_index(raw)
    local_display = display_wrappers(raw, functions) if include_choices else {}
    calls_seen, matched, missed = 0, 0, 0
    rows = []
    for fi, function in enumerate(functions):
        metadata = list(indexed_calls(raw, function, local_display))
        if not metadata:
            continue
        calls_seen += len(metadata)
        stop = functions[fi + 1].start if fi + 1 < len(functions) else None
        try:
            stack = []
            found = []
            for step in instructions(raw, function.start, stop):
                if step.op == 36:
                    group = tuple(raw[step.at + 1:step.at + 3])
                    if group in SCOPED:
                        found.append((group, raw[step.at + 3], tuple(reversed(stack)), step.at))
                if step.op == 12 and local_display:
                    target, = unpack_from('<H', raw, step.at + 1)
                    if target in local_display:
                        count, _ = local_display[target]
                        found.append(((-1, target), count, tuple(reversed(stack)), step.at))
                if step.op == 0:
                    word, = unpack_from('<I', raw, step.at + 2)
                    stack.append(ArgumentPush(0, word, step.at + 2))
                elif step.op in (2, 3, 7, 9):
                    stack.append(ArgumentPush(2, 0, None))
                elif step.op != 38:
                    stack.clear()
        except WireError:
            missed += len(metadata)
            continue
        if [(meta.group, len(meta.pairs)) for meta in metadata] != [(group, count) for group, count, _, _ in found]:
            missed += len(metadata)
            continue
        for declaration, (group, count, offsets, actual) in zip(metadata, found, strict=True):
            contiguous = offsets[:count]
            if (len(contiguous) != count or any((push.word, push.kind) != (word, kind)
                    for push, (word, kind) in zip(contiguous, declaration.pairs, strict=True))):
                missed += 1
                continue
            matched += 1
            first, _ = declaration.pairs[0] if declaration.pairs else (0, 0)
            actor = number(first) if group in DIALOGUE and first >> 30 == 1 else None
            if actor in (65533, 65534, 65535, -1):
                actor = None
            for ordinal, ((word, _), push) in enumerate(zip(declaration.pairs, contiguous, strict=True)):
                if declaration.literal_ordinal is not None and declaration.literal_ordinal != ordinal:
                    continue
                if push.offset is None or word >> 30 != 3:
                    continue
                source = referenced(raw, word)
                if visible(source):
                    rows.append(Text(f'{actual:06x}.{ordinal}', function.name, group, source, actor,
                                     push.offset, declaration.words_at + ordinal * ARG.size))
    require(calls_seen == matched + missed, 'Unaccounted native calls')
    return tuple(rows), (calls_seen, matched, missed)


def replace(raw, translations, *, include_choices=False):
    rows, _ = view(raw, include_choices=include_choices)
    by_key = {row.key: row for row in rows}
    require(len(by_key) == len(rows) and translations.keys() <= by_key.keys(), 'Unknown native SCP line identifier')
    target = bytearray(raw)
    for key, value in translations.items():
        row = by_key[key]
        require(isinstance(value, str) and value.strip() and '\0' not in value and len(value.encode()) <= 64 * 1024
                and CONTROL.findall(row.source) == CONTROL.findall(value), 'Translation changed a native control or exceeds its wire extent')
        if value == row.source:
            continue
        require(len(target) + len(value.encode()) + 1 <= LIMIT, 'Rebuilt script exceeds its edition bound')
        marker = len(target) | (3 << 30)
        target.extend(value.encode() + b'\0')
        for location in (row.code_at, row.declaration_at):
            pack_into('<I', target, location, marker)
    fresh, _ = view(bytes(target), include_choices=include_choices)
    require([(x.key, x.source, x.speaker_id) for x in fresh] ==
            [(x.key, translations.get(x.key, x.source), x.speaker_id) for x in rows], 'Fresh native call index differs')
    return bytes(target)
