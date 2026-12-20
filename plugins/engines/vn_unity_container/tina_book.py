"""Christmas Tina AdvImportBook literal text and explicit voice roles.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import re
import struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import configuration, mapping
from .snapshot import same

FORMAT = 'vn_unity_container:tina-adv-book'
VARIANT = 'tina-adv-import-book-en-v1'
BOOK_SCRIPT = -2195584510539435343
MAX_BYTES = 1024 * 1024
MAX_ROWS = 20000
VOICE = re.compile(r'(kanna|jin|emi|sakura|kou)/[A-Za-z0-9_]{1,96}\.(?:ogg|wav)')


def fail(code, message):
    raise FormatError(code, message)


def plain(value):
    return (type(value) is str and 0 < len(value) <= 65536 and bool(value.strip())
            and not any(char in '[]<>\\{}%#@|^~' or unicodedata.category(char) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp')
                        for char in value))


def utf16_length(value):
    return len(value.encode('utf-16-le')) // 2


@dataclass(frozen=True)
class Cell:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Span:
    key: str
    cell: Cell
    length_offset: int
    old_total: int


class BookReader:
    def __init__(self, raw):
        self.raw = raw
        self.position = 28

    def take(self, size):
        start, end = self.position, self.position + size
        if not 0 <= size <= len(self.raw) - start:
            fail('bounds', 'Native book field exceeds its object extent')
        self.position = end
        return self.raw[start:end]

    def number(self):
        return struct.unpack('<i', self.take(4))[0]

    def count(self, maximum):
        count = self.number()
        if not 0 <= count <= maximum:
            fail('limit', 'Native book array exceeds its item budget')
        return count

    def flag(self):
        value = self.number()
        if value not in (0, 1):
            fail('metadata', 'Native book flag or alignment is invalid')
        return bool(value)

    def string(self):
        start = self.position
        length = self.count(MAX_BYTES)
        body = self.take(length)
        if any(self.take((-self.position) % 4)):
            fail('metadata', 'Native book string padding is invalid')
        try:
            value = body.decode('utf8')
        except UnicodeError as error:
            raise FormatError('encoding', 'Native book strings must be UTF-8') from error
        return Cell(value, start, self.position)

    def cells(self):
        return tuple(self.string() for _ in range(self.count(128)))


class TinaAdvBook:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid book configuration') from error
        if dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact English native book variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return self._parse(raw)

    @staticmethod
    def _parse(raw, *, predicate=plain, voice_pattern=VOICE, format_id=FORMAT):
        if (type(raw) is not bytes or not 40 <= len(raw) <= MAX_BYTES
                or struct.unpack_from('<iq', raw, 16) != (0, BOOK_SCRIPT)):
            fail('variant', 'Expected the exact native AdvImportBook object')
        reader = BookReader(raw)
        name = reader.string().text
        if not name.endswith('.book') or reader.number() != 0:
            fail('variant', 'Unsupported native book name or import version')
        units, spans, row_count = [], [], 0
        for grid in range(reader.count(512)):
            rows = []
            for _ in range(reader.count(MAX_ROWS)):
                row_count += 1
                if row_count > MAX_ROWS:
                    fail('limit', 'Native book exceeds its row budget')
                row = reader.number()
                cells = reader.cells()
                empty = reader.flag()
                comment = reader.flag()
                rows.append((row, cells, empty or comment))
            reader.string()  # Grid name.
            kind = reader.number()
            length_offset = reader.position
            total, header = reader.number(), reader.number()
            entity_indexes = reader.count(MAX_ROWS)
            reader.take(4 * entity_indexes)
            entities = reader.count(MAX_ROWS)
            for _ in range(entities):
                reader.cells()
            if kind != 1 or entity_indexes or entities:
                continue
            headers = [[cell.text for cell in cells] for index, cells, _ in rows if index == header]
            if len(headers) != 1 or not {'Command', 'Text', 'Voice'} <= set(headers[0]):
                continue
            columns = headers[0]
            if len(columns) != len(set(columns)) or total != sum(utf16_length(c.text) for _, cells, _ in rows for c in cells):
                fail('metadata', 'Native scenario column identity or text length differs')
            command_col, text_col, voice_col = (columns.index(c) for c in ('Command', 'Text', 'Voice'))
            seen = set()
            for row, cells, ignored in rows:
                if row <= header or ignored or len(cells) <= max(command_col, text_col):
                    continue
                if row in seen:
                    fail('metadata', 'Native scenario row identity is duplicated')
                seen.add(row)
                cell = cells[text_col]
                if cells[command_col].text or not predicate(cell.text):
                    continue
                voice = voice_pattern.fullmatch(cells[voice_col].text) if len(cells) > voice_col else None
                key = f'grid-{grid:04d}-row-{row:06d}'
                spans.append(Span(key, cell, length_offset, total))
                units.append(Unit(key, cell.text, speaker=voice[1] if voice else None, order=len(units)))
        if reader.position != len(raw):
            fail('metadata', 'Unknown bytes remain in the native book')
        return Document(format_id, raw, tuple(units), tuple(spans))

    @staticmethod
    def valid_target(value, source):
        return plain(value)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid native book replacement mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original native book')
        baseline = self._parse(document.raw)
        if not same(document, baseline):
            fail('snapshot', 'Native book snapshot changed')
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or not self.valid_target(value, known[key]) for key, value in changes.items()):
            fail('literal', 'Only admitted plain book dialogue can be changed')
        edits, totals = [], {}
        size = len(baseline.raw)
        for span in baseline.state:
            value = changes.get(span.key, span.cell.text)
            if value == span.cell.text:
                continue
            body = value.encode('utf8')
            native = struct.pack('<I', len(body)) + body + bytes((-len(body)) % 4)
            size += len(native) - (span.cell.end - span.cell.start)
            if size > MAX_BYTES:
                fail('limit', 'Edited native book exceeds its object budget')
            edits.append((span.cell.start, span.cell.end, native))
            prior = totals.get(span.length_offset, span.old_total)
            totals[span.length_offset] = prior + utf16_length(value) - utf16_length(span.cell.text)
        if not edits:
            return baseline.raw
        edits.extend((offset, offset + 4, struct.pack('<i', length)) for offset, length in totals.items())
        parts, offset = [], 0
        for start, end, data in sorted(edits):
            parts.extend((baseline.raw[offset:start], data))
            offset = end
        parts.append(baseline.raw[offset:])
        result = b''.join(parts)
        fresh = self._parse(result)
        expected = [(u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            fail('metadata', 'Edited native book changed its dialogue or voice mapping')
        return result
