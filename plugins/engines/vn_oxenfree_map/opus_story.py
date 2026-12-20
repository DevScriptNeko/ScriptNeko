"""Exact English StoryLocalization TextAsset projection for OPUS.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from json import dumps, loads
from json.decoder import scanstring
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .simple_textasset import MAX_SCRIPT, decode, encode
from .snapshot import same

FORMAT = 'vn_unity_container:opus-story-english'
VARIANT = 'opus-story-localization-json-en-v1'
LINES_VARIANT = 'opus-story-localization-json-en-lines-v1'
MAX_BODY = 4 * MAX_SCRIPT
MAX_ROWS = 20000
FIELDS = frozenset(f'{field}_{locale}' for field in ('Text', 'Speech') for locale in ('CHS', 'CHT', 'EN', 'JP'))
UID = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
PROJECTION = b'SN-OPUS-SPEAKERS-1\0'
MAX_PROJECTION = 1024 * 1024
LABEL = re.compile(r'[A-Za-z][A-Za-z0-9_ -]{0,79}')
LINE_BREAK = re.compile(r'\r\n|\n|\r')
SPACE = re.compile(r'[ \t\r\n]*')


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    end: int


def fail(code, message):
    raise FormatError(code, message)


class Cursor:
    def __init__(self, text):
        self.text = text
        self.offset = 0

    def next(self):
        self.offset = SPACE.match(self.text, self.offset).end()
        return self.text[self.offset:self.offset + 1]

    def accept(self, token):
        if self.next() != token:
            return False
        self.offset += 1
        return True

    def expect(self, token):
        if not self.accept(token):
            fail('json', 'Unexpected OPUS localization JSON structure')

    def string(self):
        self.expect('"')
        start = self.offset - 1
        try:
            value, self.offset = scanstring(self.text, self.offset)
        except ValueError as error:
            raise FormatError('json', 'Invalid OPUS localization string') from error
        return value, start, self.offset

    def items(self):
        self.expect('{')
        if self.accept('}'):
            return
        names = set()
        while True:
            name, _, _ = self.string()
            if name in names or len(names) >= len(FIELDS):
                fail('json', 'Duplicate or excessive OPUS localization fields')
            names.add(name)
            self.expect(':')
            yield name
            if self.accept('}'):
                return
            self.expect(',')


def split_projection(raw):
    if type(raw) is not bytes:
        fail('snapshot', 'OPUS projection requires immutable bytes')
    if not raw.startswith(PROJECTION):
        return b'', raw, {}
    start = len(PROJECTION) + 4
    size = int.from_bytes(raw[len(PROJECTION):start], 'little')
    if not 2 <= size <= MAX_PROJECTION or start + size >= len(raw):
        fail('metadata', 'Invalid OPUS speaker projection extent')
    try:
        speakers = loads(raw[start:start + size])
    except (ValueError, RecursionError) as error:
        raise FormatError('metadata', 'Invalid OPUS speaker projection') from error
    if (type(speakers) is not dict or len(speakers) > MAX_ROWS
            or any(not UID.fullmatch(key) or type(label) is not str or not LABEL.fullmatch(label)
                   for key, label in speakers.items())):
        fail('metadata', 'Invalid OPUS speaker identities')
    return raw[:start + size], raw[start + size:], speakers


def plain(text, allow_lines=False):
    if type(text) is not str or not 0 < len(text) <= 65536:
        return False
    if allow_lines:
        breaks = LINE_BREAK.findall(text)
        if len(breaks) > 64 or '\r' in breaks:
            return False
        text = LINE_BREAK.sub('', text)
    return (bool(text.strip())
            and not any(c in '[]<>\\{}%#@|^~' or unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp')
                        for c in text))


class OpusStoryEnglish:
    format_id = FORMAT
    version = '1.0.0'
    api_version = 1

    @staticmethod
    def _mode(config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid OPUS story configuration') from error
        if set(safe) != {'variant'} or safe['variant'] not in (VARIANT, LINES_VARIANT):
            fail('config', 'Select the exact English story JSON variant')
        return safe['variant'] == LINES_VARIANT

    def validate_config(self, config):
        self._mode(config)

    def parse(self, raw, config):
        return self._parse(raw, self._mode(config))

    @staticmethod
    def _parse(raw, allow_lines):
        _, body, speakers = split_projection(raw)
        native = decode(body, max_script=MAX_BODY)
        expected = b'StoryLocalization'
        if native.prefix[4:4 + len(expected)] != expected or int.from_bytes(native.prefix[:4], 'little') != len(expected):
            fail('native_fields', 'Select the exact OPUS story TextAsset')
        cursor = Cursor(native.text)
        cursor.expect('[')
        units, spans, identifiers = [], [], set()
        while True:
            uid, fields = None, {}
            for key in cursor.items():
                if key == 'uid':
                    uid, _, _ = cursor.string()
                elif key == 'fields':
                    for field in cursor.items():
                        if field not in FIELDS:
                            fail('json', 'Unexpected OPUS story field')
                        fields[field] = cursor.string()
                else:
                    fail('json', 'Unexpected OPUS story row key')
            if (uid is None or not UID.fullmatch(uid) or uid.lower() in identifiers
                    or len(identifiers) >= MAX_ROWS or set(fields) != FIELDS):
                fail('json', 'Invalid or duplicate OPUS story row')
            identifiers.add(uid.lower())
            source, start, end = fields['Text_EN']
            if plain(source, allow_lines):
                units.append(Unit(uid, source, speaker=speakers.get(uid), order=len(units)))
                spans.append(Span(uid, start, end))
            if cursor.accept(']'):
                break
            cursor.expect(',')
        if cursor.next():
            fail('json', 'Unexpected content after OPUS story rows')
        return Document(FORMAT, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        allow_lines = self._mode(config)
        try:
            replacements = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid OPUS story replacement mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original OPUS story document')
        baseline = self._parse(document.raw, allow_lines)
        if not same(document, baseline):
            fail('snapshot', 'OPUS story document changed')
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or not plain(value, allow_lines)
               or LINE_BREAK.findall(value) != LINE_BREAK.findall(known[key])
               for key, value in replacements.items()):
            fail('literal', 'Only qualified plain OPUS story fields accept edits')
        changes = {key: value for key, value in replacements.items() if value != known[key]}
        if not changes:
            return baseline.raw
        envelope, body, _ = split_projection(baseline.raw)
        native = decode(body, max_script=MAX_BODY)
        parts, cursor = [], 0
        size = len(native.bom) + len(native.text.encode('utf8'))
        for span in baseline.state:
            if span.key in changes:
                replacement = dumps(changes[span.key], ensure_ascii=False)
                size += len(replacement.encode('utf8')) - len(native.text[span.start:span.end].encode('utf8'))
                if size > MAX_BODY:
                    fail('limit', 'Edited OPUS story exceeds its byte budget')
                parts.extend((native.text[cursor:span.start], replacement))
                cursor = span.end
        parts.append(native.text[cursor:])
        output = envelope + encode(native, ''.join(parts), max_script=MAX_BODY)
        after = self._parse(output, allow_lines)
        if [(u.key, u.source, u.speaker) for u in after.units] != [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]:
            fail('json', 'Edited OPUS story rows failed to round trip')
        return output
