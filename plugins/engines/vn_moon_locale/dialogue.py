"""Inert Ruby Marshal 4.8 strings in one To the Moon locale event layout.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

FORMAT = 'vn_moon_locale:dialogue'
VARIANT = 'moon-locale-events-v1'
MAX_BYTES = 4 * 1024 * 1024
MAX_NODES = 180000
MAX_TEXT = 8192
CLASS_NAMES = {b'RPG::EventCommand', b'RPG::MoveRoute', b'RPG::MoveCommand', b'RPG::AudioFile', b'RPG::Item'}
SPEAKER = re.compile(r'\\(?:nm|name)\[([\w ?!.,\x27-]{1,80})\]')
CONTROLS = re.compile(
    r'\\(?:(?:nm|name)\[[^\[\]\\\r\n]{1,120}\]|(?:c|w|v)\[[0-9]{1,8}\]'
    r'|ignr|inc|oi|i|b|e|[.!|^<>{}\\])'
)


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True, slots=True)
class Node:
    tag: int
    value: object
    start: int
    end: int
    object_id: int = -1


class Reader:
    def __init__(self, raw):
        if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(b'\x04\x08'):
            fail('variant', 'Expected a bounded Ruby Marshal 4.8 locale')
        self.raw = raw
        self.pos = 2
        self.count = 0
        self.objects = 0
        self.symbols = []
        self.referenced = set()

    def take(self, count):
        if not 0 <= count <= len(self.raw) - self.pos:
            fail('bounds', 'Unexpected end of locale data')
        start = self.pos
        self.pos += count
        return self.raw[start:self.pos]

    def number(self):
        code = int.from_bytes(self.take(1), 'little', signed=True)
        if code == 0:
            return 0
        if code > 4:
            return code - 5
        if code < -4:
            return code + 5
        body = self.take(abs(code))
        return int.from_bytes(body, 'little') - (256 ** len(body) if code < 0 else 0)

    def collection(self):
        count = self.number()
        if not 0 <= count <= MAX_NODES:
            fail('limit', 'Locale collection exceeds its item budget')
        return range(count)

    def node(self, depth=0):
        self.count += 1
        if self.count > MAX_NODES or depth > 64:
            fail('limit', 'Locale exceeds its nesting or item budget')
        start = self.pos
        tag = self.take(1)[0]
        ref = -1
        if tag in b'[{o"':
            ref = self.objects
            self.objects += 1
        if tag in b'0TF':
            value = None
        elif tag == ord('i'):
            value = self.number()
        elif tag == ord('@'):
            value = self.number()
            if not 0 <= value < self.objects:
                fail('reference', 'Locale object reference is invalid')
            self.referenced.add(value)
        elif tag == ord(':'):
            value = self.take(self.number())
            if not 0 < len(value) <= 128 or not value.isascii():
                fail('symbol', 'Unsupported locale symbol')
            self.symbols.append(value)
        elif tag == ord(';'):
            ident = self.number()
            if not 0 <= ident < len(self.symbols):
                fail('reference', 'Locale symbol reference is invalid')
            value = self.symbols[ident]
        elif tag == ord('"'):
            length = self.number()
            if length > MAX_TEXT:
                fail('limit', 'Locale literal exceeds its native byte budget')
            value = self.take(length)
        elif tag == ord('['):
            value = tuple(self.node(depth + 1) for _ in self.collection())
        elif tag in b'{oI':
            head = self.node(depth + 1) if tag != ord('{') else None
            if tag == ord('o') and (head.tag not in b':;' or head.value not in CLASS_NAMES):
                fail('variant', 'Unsupported locale object class')
            if tag == ord('I') and head.tag != ord('"'):
                fail('variant', 'Unsupported instance variables on locale object')
            pairs = {}
            for _ in self.collection():
                key = self.node(depth + 1)
                if key.tag not in b':;' or key.value in pairs:
                    fail('variant', 'Locale keys must be distinct symbols')
                pairs[key.value] = self.node(depth + 1)
            value = head, pairs
        else:
            fail('variant', 'Unrecognized Ruby Marshal data type')
        return Node(tag, value, start, self.pos, ref)


@dataclass(frozen=True, slots=True)
class Literal:
    start: int
    end: int
    body: bytes
    ascii_only: bool
    spans: tuple


def good_text(text):
    return (type(text) is str and 0 < len(text) <= MAX_TEXT and bool(text.strip())
            and text == text.strip() and '\\' not in text
            and not any(unicodedata.category(c)[0] == 'C' or c in '\u2028\u2029' for c in text))


def fragments(text):
    left, ranges = 0, []
    for match in CONTROLS.finditer(text):
        ranges.append((left, match.start()))
        left = match.end()
    ranges.append((left, len(text)))
    if any('\\' in text[first:last] for first, last in ranges):
        return ()
    return ranges


def message(node):
    if node.tag != ord('o') or node.value[0].value != b'RPG::EventCommand':
        return None
    fields = node.value[1]
    if set(fields) != {b'@code', b'@indent', b'@parameters'}:
        return None
    code, indent, params = (fields[k] for k in (b'@code', b'@indent', b'@parameters'))
    if code.tag != ord('i') or indent.tag != ord('i') or params.tag != ord('['):
        return None
    if code.value not in (101, 401) or len(params.value) != 1:
        return None
    literal = params.value[0]
    ascii_only = False
    if literal.tag == ord('I'):
        literal, flags = literal.value
        if set(flags) != {b'E'} or flags[b'E'].tag not in b'TF':
            return None
        ascii_only = flags[b'E'].tag == ord('F')
    if literal.tag != ord('"'):
        return None
    try:
        value = literal.value.decode('ascii' if ascii_only else 'utf8', 'strict')
    except UnicodeError:
        return None
    return code.value, indent.value, literal, value, ascii_only


def number(value):
    if value == 0:
        return b'\x00'
    if value <= 122:
        return bytes([value + 5])
    count = (value.bit_length() + 7) // 8
    return bytes([count]) + value.to_bytes(count, 'little')


class MoonDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit To the Moon locale event variant')

    def parse(self, raw, config):
        self.validate_config(config)
        reader = Reader(raw)
        root = reader.node()
        if (root.tag != ord('{') or reader.pos != len(raw)
                or set(root.value[1]) != {b'map_data_ary', b'ce_data_ary', b'items'}
                or any(value.tag != ord('[') for value in root.value[1].values())):
            fail('variant', 'Unknown root locale data shape')
        units, literals = [], []
        sequence = 0

        def scan(node):
            nonlocal sequence
            if node.tag != ord('['):
                return
            speaker, prior_indent = None, None
            for child in node.value:
                line = message(child)
                if line is None:
                    speaker, prior_indent = None, None
                    scan(child)
                    continue
                code, indent, literal, value, ascii_only = line
                sequence += 1
                labels = list(SPEAKER.finditer(value))
                if code == 101 or prior_indent != indent:
                    speaker = None
                if labels:
                    speaker = labels[0][1] if len(labels) == 1 else None
                prior_indent = indent
                if literal.object_id in reader.referenced:
                    continue
                ranges = []
                for ordinal, (start, end) in enumerate(fragments(value)):
                    fragment = value[start:end]
                    content = fragment.strip()
                    if not good_text(content) or not any(c.isalnum() for c in content):
                        continue
                    first = start + len(fragment) - len(fragment.lstrip())
                    last = first + len(content)
                    key = f'message-{sequence:06d}-{ordinal}'
                    ranges.append((key, len(value[:first].encode('utf8')), len(value[:last].encode('utf8'))))
                    units.append(Unit(key, content, speaker=speaker, order=len(units)))
                if ranges:
                    literals.append(Literal(literal.start, literal.end, literal.value, ascii_only, tuple(ranges)))

        for group in (b'map_data_ary', b'ce_data_ary'):
            scan(root.value[1][group])
        return Document(FORMAT, raw, tuple(units), tuple(sorted(literals, key=lambda row: row.start)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Expected an inspected locale and translation mapping')
        raw = document.raw
        before = self.parse(raw, config)
        if document != before:
            fail('snapshot', 'Locale differs from its inspected projection')
        sources = {u.key: u.source for u in before.units}
        changes = {}
        total = 0
        for key, target in translations.items():
            if type(key) is not str or key not in sources or key in changes or not good_text(target):
                fail('literal', 'Invalid or repeated locale replacement')
            if target != sources[key]:
                total += len(target)
                if total > MAX_BYTES:
                    fail('limit', 'Locale replacements exceed their aggregate limit')
            changes[key] = target
        if document != before:
            fail('snapshot', 'Locale changed while reading replacements')
        if all(value == sources[key] for key, value in changes.items()):
            return raw
        chunks, cursor = [], 0
        try:
            for literal in before.state:
                if not any(key in changes for key, _, _ in literal.spans):
                    continue
                patched, position = [], 0
                for key, start, end in literal.spans:
                    if key not in changes:
                        continue
                    patched.extend((literal.body[position:start], changes[key].encode('ascii' if literal.ascii_only else 'utf8')))
                    position = end
                patched.append(literal.body[position:])
                body = b''.join(patched)
                chunks.extend((raw[cursor:literal.start], b'"', number(len(body)), body))
                cursor = literal.end
        except UnicodeError as error:
            raise FormatError('encoding', 'Replacement is not valid in the native literal encoding') from error
        chunks.append(raw[cursor:])
        result = b''.join(chunks)
        after = self.parse(result, config)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in before.units]
        if [(u.key, u.source, u.speaker) for u in after.units] != expected:
            fail('projection', 'Replacement changed locale text or speaker identities')
        return result
