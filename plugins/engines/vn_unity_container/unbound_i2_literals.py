# SPDX-License-Identifier: GPL-3.0-only
"""Independent literal projection over the exact native English I2 object.

Native strings remain data. Markup, substitutions and line layout are retained
as opaque source tokens; this module never interprets or executes them.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import struct

from scriptneko.sdk import Document, Unit, FormatError
from . import unbound_i2_policy as native

ID = 'vn_unity_container:unbound-i2-english-literal-runs'
VARIANT = 'unbound-i2-2020-3-english-opaque-controls-literal-runs-v1'
MAX_UNITS = 100000
SEPARATOR = re.compile(r'\{[^{}\r\n]{0,1024}\}|<[^<>\r\n]{0,1024}>|\r\n|[\r\n{}<>\[\]|\\]')
FORBIDDEN = frozenset('{}<>[]|\\\r\n')


def fail(code, message):
    raise FormatError(code, message)


def literal(value):
    if type(value) is not str or not value or value != value.strip():
        return False
    try:
        size = len(value.encode('utf8'))
    except UnicodeError:
        return False
    return size <= 1000000 and all(c.isprintable() and c not in FORBIDDEN for c in value)


def spans(text):
    previous = 0
    boundaries = [(m.start(), m.end()) for m in SEPARATOR.finditer(text)] + [(len(text), len(text))]
    for start, end in boundaries:
        left, right = previous, start
        while left < right and text[left].isspace():
            left += 1
        while right > left and text[right-1].isspace():
            right -= 1
        if left < right:
            value = text[left:right]
            if not literal(value):
                fail('syntax', 'Unqualified non-printable English literal')
            yield left, right
        previous = end


@dataclass(frozen=True)
class Cell:
    key: str
    term: int
    begin: int
    end: int


@dataclass(frozen=True)
class Snapshot:
    digest: bytes
    source: native.Document
    cells: tuple[Cell, ...]


class UnboundI2Literals:
    api_version, version, format_id = 1, '1.0.0', ID

    @staticmethod
    def validate_config(config):
        if type(config) is not dict or config != {'variant': VARIANT}:
            fail('config', 'Select the exact native English I2 literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            source = native.parse(raw)
        except (ValueError, TypeError, OverflowError) as error:
            raise FormatError('schema', 'Unsupported native English I2 layout') from error
        units, cells = [], []
        for index, term in enumerate(source.terms):
            for ordinal, (begin, end) in enumerate(spans(term.text)):
                if len(units) >= MAX_UNITS:
                    fail('limit', 'English I2 literal count exceeds its bound')
                key = term.key + '/literal-' + str(ordinal)
                cells.append(Cell(key, index, begin, end))
                units.append(Unit(key, term.text[begin:end], speaker=term.speaker, order=len(units)))
        return Document(ID, raw, tuple(units), Snapshot(sha256(raw).digest(), source, tuple(cells)))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Expected an immutable native English I2 document')
        fresh = self.parse(document.raw, config)
        if document != fresh:
            fail('snapshot', 'Native English I2 document changed')
        if not isinstance(translations, Mapping) or not 0 <= len(translations) <= MAX_UNITS:
            fail('mapping', 'Expected bounded literal translations')
        allowed = {unit.key for unit in fresh.units}
        captured = {}
        try:
            count = len(translations)
            for key in translations:
                if type(key) is not str or key not in allowed or key in captured:
                    fail('unknown_key', 'Unknown native English I2 literal')
                value = translations[key]
                if not literal(value):
                    fail('unsafe_text', 'Literal targets cannot introduce control syntax or layout')
                captured[key] = value
            if len(captured) != count or len(translations) != count:
                fail('mapping', 'Native English I2 translations changed during capture')
        except (KeyError, RuntimeError, TypeError) as error:
            raise FormatError('mapping', 'Unstable English I2 translation mapping') from error
        if self.parse(document.raw, config) != fresh or document != fresh:
            fail('snapshot', 'Native English I2 source changed during capture')
        grouped = {}
        for cell in fresh.state.cells:
            if cell.key in captured:
                grouped.setdefault(cell.term, []).append(cell)
        edits = []
        for index, cells in grouped.items():
            term = fresh.state.source.terms[index]
            text, previous = [], 0
            for cell in cells:
                text.extend((term.text[previous:cell.begin], captured[cell.key]))
                previous = cell.end
            text.append(term.text[previous:])
            value = ''.join(text)
            if value == term.text:
                continue
            encoded = value.encode('utf8')
            field = struct.pack('<i', len(encoded)) + encoded + bytes((-len(encoded)) % 4)
            edits.append((*term.span, field))
        output_size = len(document.raw) + sum(len(field)-(end-begin) for begin, end, field in edits)
        if output_size > native.MAX_SIZE:
            fail('limit', 'Native English I2 output exceeds its bound')
        output, previous = bytearray(), 0
        for begin, end, field in sorted(edits):
            if begin < previous:
                fail('snapshot', 'Overlapping native English I2 fields')
            output.extend(document.raw[previous:begin])
            output.extend(field)
            previous = end
        output.extend(document.raw[previous:])
        result = bytes(output)
        verified = self.parse(result, config)
        expected = tuple(captured.get(unit.key, unit.source) for unit in fresh.units)
        if (tuple(unit.source for unit in verified.units) != expected
                or tuple((unit.key, unit.speaker) for unit in verified.units) !=
                   tuple((unit.key, unit.speaker) for unit in fresh.units)):
            fail('output', 'Native English I2 targets or identities changed')
        self.validate_config(config)
        return result
