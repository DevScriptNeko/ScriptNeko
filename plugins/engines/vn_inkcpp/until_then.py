# SPDX-License-Identifier: GPL-3.0-only
"""Explicit InkCPP 2021 version-zero text operands with native speaker tags."""
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import takewhile
import json
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_inkcpp:until-then'
CONFIG = {'variant': 'inkcpp-2021-v0-until-then-text-v1'}
TIMED_ID = 'vn_inkcpp:until-then-timed'
TIMED_CONFIG = {'variant': 'inkcpp-2021-v0-until-then-timed-v1'}
MAGIC = b'\x01\x00\x14\0\0\0\0\0\0\0'
LIMIT = 4 * 1024**2
MAX_VALUE = 16384
MAX_STRINGS = 32768
U32 = Struct('<I')
END = 0xffffffff
STR = 0
TAG = 10
DIVERT = 11
START_EVAL = 21
END_EVAL = 22
START_STR = 31
END_STR = 32
CHOICE = 33
WITH_VALUE = frozenset((0, 1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 19, 20, 26, 28, 33, 71, 72, 73))
BRANCHES = frozenset((5, DIVERT, CHOICE))
ROLE = re.compile(r'^([^:\r\n]{1,48}):[ \t]*')
TIMED_ROLE = re.compile(r'^([A-Za-z0-9:_-]{1,48})[ \t]*\([0-9]+(?:\.[0-9]+)?\)[ \t]*:[ \t]*')
CONTROLS = re.compile(r'\[[^\[\]\r\n]{0,128}\]|[\[\]{}]|\\[^\r\n]?')


def fail(code, message):
    raise FormatError(code, message)


def literal(raw, start):
    end = raw.find(b'\0', start, min(len(raw), start + MAX_VALUE + 1))
    if end < start:
        fail('layout', 'InkCPP native string exceeds its bound or lacks a terminator')
    try:
        text = raw[start:end].decode('utf-8', errors='strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'InkCPP native strings require strict UTF-8') from error
    return text, end + 1


def number(raw, start):
    if start + 4 > len(raw):
        fail('truncated', 'InkCPP native table ended early')
    return U32.unpack_from(raw, start)[0]


def pairs(raw, start):
    entries = []
    while (key := number(raw, start)) != END:
        entries.append((key, number(raw, start + 4)))
        if len(entries) > MAX_STRINGS:
            fail('limit', 'InkCPP native directory exceeds its entry bound')
        start += 8
    return tuple(entries), start + 4


@dataclass(frozen=True)
class Command:
    offset: int
    opcode: int
    flags: int
    value: int | None


@dataclass(frozen=True)
class Layout:
    pool_end: int
    code: int
    commands: tuple[Command, ...]


def parse_layout(raw):
    if type(raw) is not bytes or not 23 <= len(raw) <= LIMIT or not raw.startswith(MAGIC):
        fail('variant', 'Select a bounded little-endian InkCPP 2021 version-zero story')
    p = len(MAGIC)
    strings = {}
    while p < len(raw) and raw[p] != 0:
        key = p - len(MAGIC)
        value, p = literal(raw, p)
        strings[key] = value
        if len(strings) > MAX_STRINGS:
            fail('limit', 'InkCPP string table exceeds its entry bound')
    pool_end = p
    if p >= len(raw):
        fail('truncated', 'InkCPP string table lacks its native terminator')
    p += 1

    flag = number(raw, p)
    p += 4
    if flag != END:
        list_id = flag & 0xffff
        _, p = literal(raw, p)
        while True:
            _, p = literal(raw, p)
            flag = number(raw, p)
            p += 4
            if flag == END:
                break
            if flag & 0xffff != list_id:
                list_id = flag & 0xffff
                _, p = literal(raw, p)
        while number(raw, p) != END:
            while number(raw, p) != END:
                p += 4
            p += 4
        p += 4

    declared = number(raw, p)
    containers, p = pairs(raw, p + 4)
    hashes, code = pairs(raw, p)
    if declared > MAX_STRINGS or code >= len(raw):
        fail('layout', 'InkCPP native container table is outside its bounds')
    commands, jumps = [], set()
    p = code
    while p < len(raw):
        if p + 2 > len(raw):
            fail('truncated', 'InkCPP instruction header is incomplete')
        opcode, flags = raw[p:p + 2]
        if opcode > 73:
            fail('opcode', 'InkCPP instruction is outside the qualified opcode map')
        value = number(raw, p + 2) if opcode in WITH_VALUE else None
        if opcode in (STR, TAG) and value not in strings:
            fail('layout', 'InkCPP instruction references a non-literal string position')
        if opcode in BRANCHES or (opcode in (13, 14) and not flags & 1):
            if not (opcode == DIVERT and value == len(raw) - code):
                jumps.add(value)
        commands.append(Command(p - code, opcode, flags, value))
        p += 6 if value is not None else 2
    boundaries = {c.offset for c in commands}
    if (jumps - boundaries or any(a not in boundaries for a, _ in containers)
            or any(b not in boundaries for _, b in hashes)):
        fail('layout', 'InkCPP control-flow target is not a native command boundary')
    return Layout(pool_end, code, tuple(commands)), strings


def characters(layout, strings):
    return character_aliases(layout.commands, strings)


def character_aliases(commands, strings):
    aliases = {}
    ambiguous = set()
    for command in commands:
        if command.opcode != TAG:
            continue
        tag = strings[command.value]
        if not tag.startswith('characters:'):
            continue
        try:
            value = json.loads(tag[len('characters:'):])
        except (ValueError, RecursionError):
            continue
        if not isinstance(value, dict) or len(value) > 128:
            continue
        for alias, identity in value.items():
            if not isinstance(identity, str) or not identity or len(alias) > 48:
                continue
            if alias in aliases and aliases[alias] != identity:
                ambiguous.add(alias)
            aliases[alias] = identity
    return aliases.keys() - ambiguous


def timed_dialogue_aliases(layout, strings):
    header = tuple(takewhile(lambda command: command.opcode == TAG and command.flags == 0, layout.commands))
    if not header or strings[header[0].value] != 'type: "dialogue"':
        return set()
    if sum(strings[command.value].partition(':')[0].rstrip() == 'type' for command in header) != 1:
        return set()
    return character_aliases(header, strings)


def plain(value):
    return (bool(value.strip()) and len(value) <= MAX_VALUE
            and not any(ord(ch) < 32 or ch in '\x7f\x85\u2028\u2029' for ch in value))


@dataclass(frozen=True)
class TextSpan:
    command: int
    prefix: str
    suffix: str


class UntilThenInk:
    api_version = 1
    format_id = ID
    version = '1.0.0'
    timed_roles = False

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) != CONFIG:
            fail('config', 'Select the explicit Until Then compiled InkCPP variant')

    def parse(self, raw, value):
        self.validate_config(value)
        layout, strings = parse_layout(raw)
        aliases = characters(layout, strings)
        timed_aliases = timed_dialogue_aliases(layout, strings) & aliases if self.timed_roles else set()
        units, spans = [], []
        evaluation = False
        for i, command in enumerate(layout.commands):
            opcode = command.opcode
            if opcode in (START_EVAL, END_EVAL):
                evaluation = opcode == START_EVAL
            elif opcode == STR:
                if evaluation and not (
                        i and layout.commands[i - 1].opcode == START_STR
                        and tuple(x.opcode for x in layout.commands[i + 1:i + 4]) == (END_STR, END_EVAL, CHOICE)):
                    continue
                text = strings[command.value]
                match = ROLE.match(text) if not evaluation else None
                speaker = match[1] if match and match[1] in aliases else None
                if not speaker and not evaluation and timed_aliases:
                    timed = TIMED_ROLE.match(text)
                    if timed and timed[1] in timed_aliases and plain(text[timed.end():].strip(' \t')):
                        match, speaker = timed, timed[1]
                if speaker:
                    prefix, body = match[0], text[match.end():]
                else:
                    prefix, body = '', text
                trimmed = body.strip(' \t')
                if not plain(trimmed):
                    continue
                leading = len(body) - len(body.lstrip(' \t'))
                trailing = len(body.rstrip(' \t'))
                units.append(Unit(f'ink-{command.offset:06x}', trimmed, speaker=speaker, order=len(units)))
                spans.append(TextSpan(command.offset, prefix + body[:leading], body[trailing:]))
        return Document(self.format_id, raw, tuple(units), (layout, tuple(spans)))

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'InkCPP rebuild requires a source snapshot and replacement mapping')
        baseline = self.parse(document.raw, value)
        if document != baseline or document.state != baseline.state:
            fail('snapshot', 'InkCPP source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'InkCPP replacement references an unknown text operand')
        layout, spans = baseline.state
        raw = baseline.raw
        code = bytearray(raw[layout.code:])
        appended = bytearray()
        for unit, span in zip(baseline.units, spans, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if (type(target) is not str or not plain(target) or target != target.strip(' \t')
                    or CONTROLS.findall(target) != CONTROLS.findall(unit.source)):
                fail('literal', 'InkCPP targets must preserve inline controls and literal boundaries')
            try:
                encoded = (span.prefix + target + span.suffix).encode('utf-8', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'InkCPP target cannot be encoded as UTF-8') from error
            if len(encoded) > MAX_VALUE or len(raw) + len(appended) + len(encoded) + 1 > LIMIT:
                fail('limit', 'InkCPP replacement exceeds its native byte bound')
            U32.pack_into(code, span.command + 2, layout.pool_end - len(MAGIC) + len(appended))
            appended.extend(encoded + b'\0')
        if not appended:
            return raw
        result = b''.join((raw[:layout.pool_end], appended, raw[layout.pool_end:layout.code], code))
        fresh = self.parse(result, value)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('verify', 'InkCPP native readback differs in text or speaker mapping')
        return result


class UntilThenTimedInk(UntilThenInk):
    format_id = TIMED_ID
    timed_roles = True

    @staticmethod
    def validate_config(value):
        if not isinstance(value, Mapping) or dict(value) != TIMED_CONFIG:
            fail('config', 'Select the explicit Until Then timed dialogue variant')
