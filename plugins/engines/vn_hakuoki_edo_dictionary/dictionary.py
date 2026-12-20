# SPDX-License-Identifier: GPL-3.0-only
"""Exact 291-row English Edo SYSTEM_LANG dictionary projection."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_hakuoki_edo_dictionary:english-gbin-text'
CONFIG = {'variant': 'edo-steam-system-lang-english-dbdictionary-v1'}
ROW_COUNT, ROW_BYTES = 291, 20
FIELD_TYPES = ((2, 0), (1, 2), (2, 4), (2, 6), (5, 8), (5, 12), (5, 16))
FIELD_AT, STRINGS_AT = 5824, 5856
FOOTER = Struct('<4s15I')
POINTERS = Struct('<3I')
FIELD = Struct('<HH')
MAX_BYTES = 1024**2
MAX_TEXT = 4096
COLUMNS = ('title', 'description')
TOKEN = re.compile(r'#n|\[[1-4]\]')
FORBIDDEN = re.compile(r'[#%\x00-\x1f\x7f-\x9f\ud800-\udfff\[\]]')


def check(condition, code, message):
    if not condition:
        raise FormatError(code, message)


def controls(value):
    check(type(value) is str and 0 < len(value) <= MAX_TEXT and value.strip(), 'text', 'Expected bounded English dictionary text')
    check(not FORBIDDEN.search(TOKEN.sub('', value)), 'control', 'Unknown native Edo dictionary control')
    return tuple(TOKEN.findall(value))


@dataclass(frozen=True, slots=True)
class Parsed:
    storage_order: tuple
    rows: tuple


def decode(raw):
    check(type(raw) is bytes and STRINGS_AT + FOOTER.size < len(raw) <= MAX_BYTES and len(raw) % 16 == 0,
          'bounds', 'Expected exact aligned Edo dictionary bytes')
    end = len(raw) - FOOTER.size
    head = FOOTER.unpack_from(raw, end)
    check(head[:10] == (b'GBNL', 1, 16, 4, 1, 0, ROW_COUNT, ROW_BYTES, len(FIELD_TYPES), FIELD_AT)
          and head[11:] == (STRINGS_AT, 4, 0, 0, 0), 'format', 'Unsupported Edo dictionary footer')
    layout_end = FIELD_AT + len(FIELD_TYPES) * FIELD.size
    check(tuple(FIELD.iter_unpack(raw[FIELD_AT:layout_end])) == FIELD_TYPES
          and not any(raw[FIELD_AT-4:FIELD_AT]) and not any(raw[layout_end:STRINGS_AT]), 'format', 'Unsupported Edo dictionary fields or padding')
    pointers = tuple(POINTERS.unpack_from(raw, i*ROW_BYTES+8) for i in range(ROW_COUNT))
    route = sorted({pointer for row in pointers for pointer in row})
    check(head[10] == len(route), 'format', 'Edo native dictionary string count differs')
    values, physical = {}, []
    expected = STRINGS_AT
    for address in route:
        current = STRINGS_AT + address
        terminator = raw.find(b'\0', current, end)
        check(current == expected and 0 <= terminator-current <= MAX_TEXT*4, 'bounds', 'Edo native dictionary has invalid string storage')
        value = raw[current:terminator]
        try:
            values[address] = value.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('format', 'Expected UTF-8 Edo dictionary strings') from error
        physical.append(value)
        expected = terminator + 1
    check(0 <= end-expected < 16 and not any(raw[expected:end]), 'bounds', 'Unknown Edo dictionary tail')
    pairs = []
    for a, spacer, b in pointers:
        check(values[spacer] == '', 'format', 'Expected the original empty Edo spacer column')
        pairs.append((values[a], values[b]))
    return Parsed(tuple(physical), tuple(pairs))


def unit_key(row, column):
    return f'row-{row:04d}-{COLUMNS[column]}'


class EdoEnglishDictionary:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        check(isinstance(config, Mapping) and dict(config) == CONFIG, 'config', 'Select the exact Steam English Edo dictionary')

    def parse(self, raw, config):
        self.validate_config(config)
        parsed = decode(raw)
        units = tuple(Unit(unit_key(i, column), text, order=2*i+column) for i, row in enumerate(parsed.rows)
                      for column, text in enumerate(row))
        for unit in units:
            controls(unit.source)
        return Document(FORMAT, raw, units, parsed)

    def render(self, document, translations, config):
        check(type(document) is Document and isinstance(translations, Mapping), 'mapping', 'Expected exact Edo dictionary edits')
        baseline = self.parse(document.raw, config)
        check(document == baseline and document.state == baseline.state, 'snapshot', 'The Edo dictionary source projection changed')
        before = {unit.key: unit.source for unit in baseline.units}
        check(translations.keys() <= before.keys(), 'mapping', 'Unknown Edo dictionary fields')
        for key, value in translations.items():
            check(controls(value) == controls(before[key]), 'control', 'Keep the original Edo dictionary format controls')
        if all(value == before[key] for key, value in translations.items()):
            return baseline.raw
        expected = tuple(tuple(translations.get(unit_key(i, column), value) for column, value in enumerate(row))
                         for i, row in enumerate(baseline.state.rows))
        encoded = [(title.encode('utf-8'), b'', description.encode('utf-8')) for title, description in expected]
        retained = {value for row in encoded for value in row}
        order = dict.fromkeys(value for value in baseline.state.storage_order if value in retained)
        order.update(dict.fromkeys(value for row in encoded for value in row))
        strings = bytearray()
        for value in order:
            order[value] = len(strings)
            strings.extend(value + b'\0')
        prefix = bytearray(baseline.raw[:STRINGS_AT])
        for i, triple in enumerate(encoded):
            POINTERS.pack_into(prefix, ROW_BYTES*i+8, *(order[value] for value in triple))
        footer = list(FOOTER.unpack_from(baseline.raw, len(baseline.raw)-FOOTER.size))
        footer[10] = len(order)
        output = bytes(prefix + strings + bytes(-len(strings) % 16) + FOOTER.pack(*footer))
        check(decode(output).rows == expected, 'verification', 'Edited Edo dictionary failed fresh native read')
        return output
