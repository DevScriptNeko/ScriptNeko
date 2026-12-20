# SPDX-License-Identifier: GPL-3.0-only
"""Scoped Naninovel registry1 PrintText/choice literal runs.

Native StringParameter value/hasValue/DynamicValue and Command playback fields
are read as inert serialized data. Rich-text tokens, expression strings, actor
IDs and every other native field remain unchanged. No command is executed.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import pack, unpack_from
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError
from .corpse_factory import PREFIX, packed, string, MAX_SIZE, MAX_LINES
from .opus_localization import pieces, RESERVED
from .freeze import configuration, mapping
from .snapshot import same

FORMAT = 'vn_unity_container:corpse-factory-literal-runs'
VARIANT = 'corpse-factory-naninovel-registry1-literal-runs-v1'
NAMES = frozenset(('MainScript', 'Credits', 'ShowPauseUI_2', 'Platform_Buttons',
                   'Script_Start', 'TitleScript', 'HidePauseMenu',
                   'Script_Act_00', 'Script_Act_00a', 'Script_Act_00b',
                   'Script_Act_01', 'Script_Act_01a', 'Script_Act_01b',
                   'Script_Act_01c', 'Script_Act_01d', 'Script_Act_01e',
                   'Script_Act_02', 'Script_Act_02a', 'Script_Act_02b',
                   'Script_Act_03', 'Script_Act_03a', 'Script_Act_Endings',
                   'Script_Act_Special'))
AUTHOR = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,39}')
MARKERS = {kind: re.compile(re.escape(b''.join(map(packed, (
    kind, 'Naninovel.Commands', 'Elringus.Naninovel.Runtime')))))
           for kind in ('PrintText', 'AddChoice')}


def fail(code, message):
    raise FormatError(code, message)


def word(raw, at):
    if not 0 <= at <= len(raw) - 4:
        fail('bounds', 'Native command integer exceeds its object')
    return unpack_from('<I', raw, at)[0], at + 4


def spot(raw, at):
    name, at = string(raw, at, 64)
    line, at = word(raw, at)
    inline, at = word(raw, at)
    if line > MAX_LINES or inline > 128:
        fail('bounds', 'Native command playback position exceeds its bounds')
    return (name, line, inline), at


@dataclass(frozen=True)
class Cell:
    start: int
    end: int
    value: str


def parameter(raw, at, *, boolean=False):
    start = at
    if boolean:
        value, at = word(raw, at)
        if value not in (0, 1):
            fail('metadata', 'Expected a canonical native BooleanParameter')
    else:
        value, at = string(raw, at, 262144)
    cell = Cell(start, at, value)
    has, at = word(raw, at)
    if has not in (0, 1):
        fail('metadata', 'Expected a canonical native nullable parameter')
    _, at = spot(raw, at)
    start = at
    dynamic, at = string(raw, at, 262144)
    dynamic_cell = Cell(start, at, dynamic)
    count, at = word(raw, at)
    if count > 128:
        fail('limit', 'Native command expressions exceed their separate bound')
    expressions = []
    for _ in range(count):
        item, at = string(raw, at, 262144)
        expressions.append(item)
    return (cell, has, dynamic_cell, tuple(expressions)), at


def header(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= MAX_SIZE or not raw.startswith(PREFIX):
        fail('variant', 'Expected the reviewed Corpse Factory Script object')
    name, at = string(raw, len(PREFIX), 64)
    if name not in NAMES:
        fail('variant', 'Unknown native script identity')
    count, at = word(raw, at)
    end = at + count * 4
    if not 0 < count <= MAX_LINES or end + 4 > len(raw):
        fail('bounds', 'Native script reference list exceeds its object')
    if unpack_from(f'<{count}I', raw, at) != tuple(range(count)):
        fail('metadata', 'Native script reference list changed')
    version, end = word(raw, end)
    if version != 1:
        fail('variant', 'Only the reviewed managed registry1 is admitted')
    return name, end


@dataclass(frozen=True)
class Field:
    cell: Cell
    parts: tuple
    keys: tuple


def literal(value):
    return (type(value) is str and 0 < len(value) <= 262144 and bool(value.strip())
            and not any(c in RESERVED or unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in value))


def parse(raw):
    name, begin = header(raw)
    commands = sorted((m.start(), kind, ordinal, m)
                      for kind, regex in MARKERS.items()
                      for ordinal, m in enumerate(regex.finditer(raw, begin)))
    if len(commands) > 40000:
        fail('limit', 'Native dialogue command count exceeds its bound')
    units, fields, previous = [], [], begin
    for _, kind, ordinal, marker in commands:
        if marker.start() % 4 or marker.start() < previous:
            fail('metadata', 'Native command markers overlap or lose alignment')
        _, at = parameter(raw, marker.end(), boolean=True)
        _, at = parameter(raw, at)
        playback, at = spot(raw, at)
        if playback[0] != name:
            fail('metadata', 'Native command playback names differ from their script')
        text, at = parameter(raw, at)
        actor = None
        if kind == 'PrintText':
            _, at = parameter(raw, at)  # PrinterId remains opaque.
            author, at = parameter(raw, at)
            if author[1] and not author[2].value and not author[3] and author[0].value:
                if not AUTHOR.fullmatch(author[0].value):
                    fail('metadata', 'Unknown authored native speaker ID')
                actor = author[0].value
        previous = at
        cell, has, dynamic, expressions = text
        if not has:
            continue
        if dynamic.value or expressions:
            # The native expression array is immutable. Only explicit prose
            # outside its exact brace tokens is projected, never evaluated.
            if cell.value or not dynamic.value or any(not re.fullmatch(r'\{[A-Za-z][A-Za-z0-9_]*\}', e) for e in expressions):
                fail('variant', 'Unknown dynamic text parameter shape')
            if tuple(re.findall(r'\{[^{}]*\}', dynamic.value)) != expressions:
                fail('metadata', 'Native dynamic text differs from its expression array')
            cell = dynamic
        runs = pieces(cell.value)
        keys = []
        for part, (a, b) in enumerate(runs):
            value = cell.value[a:b]
            if not literal(value):
                fail('literal', 'Unknown control scalar in native dialogue literal')
            key = f'{kind.lower()}-{ordinal:05d}-run-{part:03d}'
            keys.append(key)
            units.append(Unit(key, value, speaker=actor, order=len(units)))
        if keys:
            fields.append(Field(cell, runs, tuple(keys)))
    return Document(FORMAT, raw, tuple(units), tuple(fields))


def template(document):
    digest = sha256()
    cursor = 0
    controls = []
    for field in document.state:
        cell = field.cell
        gap = document.raw[cursor:cell.start]
        digest.update(pack('<I', len(gap)))
        digest.update(gap)
        controls.append(tuple(cell.value[a:b] for a, b in gaps(cell.value, field.parts)))
        cursor = cell.end
    digest.update(document.raw[cursor:])
    return digest.digest(), tuple(controls), tuple((u.key, u.speaker) for u in document.units)


def gaps(value, runs):
    at = 0
    for a, b in runs:
        yield at, a
        at = b
    yield at, len(value)


class CorpseFactoryLiterals:
    api_version, version, format_id = 1, '1.0.0', FORMAT
    variant = VARIANT
    _parse = staticmethod(parse)

    @classmethod
    def validate_config(cls, config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable native dialogue configuration') from error
        if dict(safe) != {'variant': cls.variant}:
            fail('config', 'Select the reviewed registry1 native literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail('snapshot', 'Expected an original native dialogue document')
        original = self._parse(document.raw)
        if not same(document, original):
            fail('snapshot', 'Native dialogue snapshot changed')
        try:
            targets = mapping(translations, 100000)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable native dialogue targets') from error
        known = {u.key: u.source for u in original.units}
        if any(k not in known or not literal(v) for k, v in targets.items()):
            fail('literal', 'Only known native literal runs may be changed')
        parts, cursor, size = [], 0, len(original.raw)
        for field in original.state:
            cell = field.cell
            output, at = [], 0
            for key, (a, b) in zip(field.keys, field.parts, strict=True):
                output.extend((cell.value[at:a], targets.get(key, cell.value[a:b])))
                at = b
            output.append(cell.value[at:])
            value = ''.join(output)
            replacement = packed(value)
            size += len(replacement) - (cell.end - cell.start)
            if size > MAX_SIZE:
                fail('limit', 'Edited script exceeds its native byte budget')
            parts.extend((original.raw[cursor:cell.start], replacement))
            cursor = cell.end
        result = b''.join((*parts, original.raw[cursor:]))
        fresh = self._parse(result)
        if template(fresh) != template(original) or [(u.key, u.source, u.speaker) for u in fresh.units] != [(u.key, targets.get(u.key, u.source), u.speaker) for u in original.units]:
            fail('metadata', 'Native write changed controls, actors or literal identities')
        return result
