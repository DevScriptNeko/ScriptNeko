# SPDX-License-Identifier: GPL-3.0-only
"""English Kyoto dictionary projection for one exact GBIN table shape."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_hakuoki_kyoto_dictionary:english-gbin-text'
CONFIG = {'variant': 'kyoto-steam-en-dbdictionary-v1'}
ROWS, ROW_SIZE = 264, 20
FIELDS = ((2, 0), (1, 2), (2, 4), (2, 6), (5, 8), (5, 12), (5, 16))
FOOTER = Struct('<4s15I')
FIELD = Struct('<HH')
POINTER = Struct('<I')
TYPE_AT, STRINGS_AT = 5280, 5312
MAX_BYTES = 1024**2
MAX_STRING = 4096
COLUMNS = ((0, 'title'), (2, 'description'))
TOKEN = re.compile(r'#n|#IT|\[[0-9]{1,6}\]|\n')
CONTROL = re.compile(r'[#%\x00-\x1f\x7f-\x9f\ud800-\udfff\[\]]')
SPACER = '\u3000\u3000\u3000'


def require(condition, code, message):
    if not condition:
        raise FormatError(code, message)


def controls(value):
    require(type(value) is str and 0 < len(value) <= MAX_STRING and value.strip(), 'text',
            'Expected a nonempty bounded dictionary entry')
    require(not CONTROL.search(TOKEN.sub('', value)), 'control', 'Unknown dictionary text control')
    return tuple(match.group() for match in TOKEN.finditer(value))


@dataclass(frozen=True, slots=True)
class Table:
    physical: tuple[bytes, ...]
    fields: tuple[tuple[str, str, str], ...]


def unpack(raw):
    require(type(raw) is bytes and STRINGS_AT + FOOTER.size < len(raw) <= MAX_BYTES and len(raw) % 16 == 0,
            'bounds', 'Expected bounded aligned Kyoto dictionary bytes')
    end = len(raw) - FOOTER.size
    header = FOOTER.unpack_from(raw, end)
    require(header[:10] == (b'GBNL', 1, 16, 4, 1, 0, ROWS, ROW_SIZE, len(FIELDS), TYPE_AT)
            and header[11:] == (STRINGS_AT, 4, 0, 0, 0),
            'format', 'Unknown Kyoto dictionary footer')
    extent = TYPE_AT + len(FIELDS) * FIELD.size
    require(tuple(FIELD.iter_unpack(raw[TYPE_AT:extent])) == FIELDS and not any(raw[extent:STRINGS_AT]),
            'format', 'Unknown Kyoto dictionary field types or padding')
    positions = [tuple(POINTER.unpack_from(raw, row * ROW_SIZE + col)[0] for col in (8, 12, 16))
                 for row in range(ROWS)]
    distinct = sorted({offset for offsets in positions for offset in offsets})
    require(len(distinct) == header[10] and 0 < len(distinct) <= ROWS * 3, 'format',
            'Unexpected number of referenced dictionary strings')
    buffer = raw[STRINGS_AT:end]
    decoded, physical, next_at = {}, [], 0
    for offset in distinct:
        require(offset == next_at, 'bounds', 'Unknown Kyoto dictionary string order or overlap')
        zero = buffer.find(b'\0', offset)
        require(0 < zero - offset <= MAX_STRING * 4, 'bounds', 'Invalid dictionary string extent')
        native = buffer[offset:zero]
        try:
            decoded[offset] = native.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('format', 'Dictionary strings must be UTF-8') from error
        physical.append(native)
        next_at = zero + 1
    require(len(buffer) - next_at < 16 and not any(buffer[next_at:]), 'bounds', 'Unknown dictionary string padding')
    fields = tuple(tuple(decoded[offset] for offset in row) for row in positions)
    require(all(row[1] == SPACER for row in fields), 'format', 'Unexpected protected spacer column')
    return Table(tuple(physical), fields)


def units_for(table):
    return tuple(Unit(f'entry-{i:04d}-{label}', values[col], order=2*i+j)
                 for i, values in enumerate(table.fields) for j, (col, label) in enumerate(COLUMNS))


def repack(original, baseline, desired):
    prefix = bytearray(original[:STRINGS_AT])
    encoded = tuple(tuple(value.encode('utf-8') for value in row) for row in desired)
    retained = {value for row in encoded for value in row}
    ordered = dict.fromkeys(value for value in baseline.physical if value in retained)
    ordered.update(dict.fromkeys(value for row in encoded for value in row))
    payload = bytearray()
    for value in ordered:
        ordered[value] = len(payload)
        payload.extend(value)
        payload.append(0)
    for i, row in enumerate(encoded):
        for column, value in zip((8, 12, 16), row, strict=True):
            POINTER.pack_into(prefix, ROW_SIZE * i + column, ordered[value])
    footer = bytearray(original[-FOOTER.size:])
    POINTER.pack_into(footer, 40, len(ordered))
    padding = bytes((-len(payload)) % 16)
    require(STRINGS_AT + len(payload) + len(padding) + FOOTER.size <= MAX_BYTES, 'bounds',
            'Rendered dictionary exceeds its native byte budget')
    return bytes(prefix + payload + padding + footer)


class KyotoDictionary:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        require(dict(config) == CONFIG, 'config', 'Select the exact Steam English Kyoto dictionary')

    def parse(self, raw, config):
        self.validate_config(config)
        table = unpack(raw)
        units = units_for(table)
        for unit in units:
            controls(unit.source)
        return Document(self.format_id, raw, units, table)

    def render(self, document, translations, config):
        require(isinstance(document, Document) and isinstance(translations, Mapping), 'mapping',
                'Expected a parsed Kyoto dictionary and bounded translation map')
        baseline = self.parse(document.raw, config)
        require(baseline == document and baseline.state == document.state, 'snapshot',
                'Kyoto dictionary snapshot changed')
        allowed = {unit.key: unit.source for unit in baseline.units}
        require(len(translations) <= len(allowed) and set(translations) <= allowed.keys(), 'mapping',
                'Dictionary translation contains unknown rows')
        for key, value in translations.items():
            require(controls(value) == controls(allowed[key]), 'control', 'Preserve every native dictionary control')
        if all(value == allowed[key] for key, value in translations.items()):
            return baseline.raw
        authored = tuple((translations.get(f'entry-{i:04d}-title', title), spacer,
                          translations.get(f'entry-{i:04d}-description', description))
                         for i, (title, spacer, description) in enumerate(baseline.state.fields))
        revised = repack(baseline.raw, baseline.state, authored)
        require(unpack(revised).fields == authored, 'verification', 'Kyoto dictionary did not survive fresh decoding')
        return revised
