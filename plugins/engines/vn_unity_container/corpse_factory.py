"""Pinned Corpse Factory Naninovel v1 literal projection.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from hashlib import sha256
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .naninovel_script import plain
from .snapshot import same

FORMAT = 'vn_unity_container:corpse-factory-print'
VARIANT = 'corpse-factory-naninovel-v1-plain-print'
MAX_SIZE = 20 * 1024**2
MAX_LINES = 100000
MAX_PRINTS = 40000
PREFIX = pack('<12xiiq', 1, 1, 700)
AUTHOR = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,39}')
SCRIPT = re.compile(r'(?:MainScript|Credits|Script_Act_[A-Za-z0-9_]{1,32})')


def fail(code, message):
    raise FormatError(code, message)


def packed(value):
    raw = value.encode('utf8')
    return pack('<I', len(raw)) + raw + bytes((-len(raw)) % 4)


COMMAND = re.compile(re.escape(b''.join(map(packed, (
    'PrintText', 'Naninovel.Commands', 'Elringus.Naninovel.Runtime',
)))))
FLAGS = pack('<II48x', 1, 1)
VALUE_TAIL = pack('<I48x', 1)


def string(raw, offset, maximum):
    if not 0 <= offset <= len(raw) - 4:
        fail('bounds', 'Native print parameter is truncated')
    size, = unpack_from('<I', raw, offset)
    last = offset + 4 + size
    end = (last + 3) & ~3
    if size > maximum or end > len(raw) or any(raw[last:end]):
        fail('bounds', 'Native print string exceeds its aligned extent')
    try:
        return raw[offset + 4:last].decode('utf8'), end
    except UnicodeError as error:
        raise FormatError('encoding', 'Native print strings must be UTF-8') from error


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def header(raw):
    if type(raw) is not bytes or not 64 <= len(raw) <= MAX_SIZE or not raw.startswith(PREFIX):
        fail('variant', 'Expected the exact native Corpse Factory Script object')
    name, end = string(raw, len(PREFIX), 64)
    if not SCRIPT.fullmatch(name) or end + 4 > len(raw):
        fail('variant', 'Unsupported Corpse Factory script identity')
    count, = unpack_from('<I', raw, end)
    registry = end + 4 * (count + 1)
    if not 0 < count <= MAX_LINES or registry + 4 > len(raw):
        fail('bounds', 'Corpse Factory script reference list exceeds its byte budget')
    if unpack_from(f'<{count}I', raw, end + 4) != tuple(range(count)):
        fail('metadata', 'Corpse Factory script line references are inconsistent')
    if unpack_from('<I', raw, registry)[0] != 1:
        fail('variant', 'Expected the version 1 managed reference registry')
    return name, registry + 4


def parse(raw):
    name, start = header(raw)
    units, spans, seen = [], [], 0
    for ordinal, marker in enumerate(COMMAND.finditer(raw, start)):
        if ordinal >= MAX_PRINTS:
            fail('limit', 'Corpse Factory print command count exceeds its limit')
        if marker.start() % 4 or marker.start() < seen or not raw.startswith(FLAGS, marker.end()):
            continue
        path, offset = string(raw, marker.end() + len(FLAGS), 64)
        if path != name or offset + 8 > len(raw):
            continue
        line, inline = unpack_from('<II', raw, offset)
        if line > MAX_LINES or inline > 128:
            continue
        value, end = string(raw, offset + 8, 262144)
        if not raw.startswith(VALUE_TAIL, end):
            continue
        actor, seen = string(raw, end + len(VALUE_TAIL), 128)
        if actor and not AUTHOR.fullmatch(actor):
            continue
        if not plain(value) or '\n' in value:
            continue
        spans.append(Span(offset + 8, end))
        units.append(Unit(f'print-{ordinal:05d}', value, speaker=actor or None, order=len(units)))
    return Document(FORMAT, raw, tuple(units), tuple(spans))


def opaque_shape(document):
    digest = sha256()
    cursor = 0
    for span in document.state:
        segment = document.raw[cursor:span.start]
        digest.update(pack('<I', len(segment)))
        digest.update(segment)
        cursor = span.end
    digest.update(document.raw[cursor:])
    return digest.digest()


class CorpseFactoryPrint:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Corpse Factory print configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact Corpse Factory plain print variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_PRINTS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Corpse Factory translation mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original Corpse Factory document')
        original = parse(document.raw)
        if not same(original, document):
            fail('snapshot', 'Native Corpse Factory document changed')
        known = {unit.key for unit in original.units}
        if any(key not in known or not plain(value) or '\n' in value
               for key, value in changes.items()):
            fail('literal', 'Only known plain single-line Corpse Factory literals can be edited')
        parts, cursor, size = [], 0, len(original.raw)
        for unit, span in zip(original.units, original.state, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            replacement = packed(target)
            size += len(replacement) - (span.end - span.start)
            if size > MAX_SIZE:
                fail('limit', 'Edited Corpse Factory script exceeds its byte budget')
            parts.extend((original.raw[cursor:span.start], replacement))
            cursor = span.end
        if not parts:
            return original.raw
        result = b''.join((*parts, original.raw[cursor:]))
        fresh = parse(result)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in original.units
        ] or opaque_shape(fresh) != opaque_shape(original):
            fail('metadata', 'Corpse Factory write changed native structure')
        return result
