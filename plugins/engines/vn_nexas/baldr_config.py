# SPDX-License-Identifier: GPL-3.0-only
"""Bounded NeXAS typed literals for one source-pinned Baldr Sky edition.

Format reference: Karaik/NeXAS_DX d2b5a9f53c86cc36ec17c27baf8f187454b409b9 (MIT).
No upstream implementation code or assets included.
"""
from collections.abc import Mapping
import re
from struct import Struct

from scriptneko.sdk import Document, FormatError, Unit


CODEC_ID = 'vn_nexas:baldr-config-literal-tables'
INTEGER = Struct('<I')
RESERVED = re.compile(r'[\x00-\x1f\x7f<>\[\]{}%#\\|~^]')
MAX_NATIVE_BYTES = 1024 * 1024
MAX_NATIVE_FIELDS = 32_000
MAX_BYTES_PER_FIELD = 4096
# Expose selected human-readable columns. Leave resource IDs, lookup keys and
# control-marked entries untouched. Mascot text has no explicit actor column.
TABLES = {
    'personaldata.dat': (0, 2),
    'chapter.dat': (7,),
    'button.dat': (6,),
    'bgm.dat': (1,),
    'helpmenu.dat': (0,),
    'tutorial.dat': (1, 2),
    'mascotmessage.dat': (0,),
    'scenariochart.dat': (5,),
    'plugin.dat': (4, 5),
    'reminiscence.dat': (5,),
    'fontcolor.dat': (0,),
}


def parse_rows(raw):
    if type(raw) is not bytes or not 8 <= len(raw) <= MAX_NATIVE_BYTES:
        raise FormatError('limit', 'Expected a bounded native table')
    columns, = INTEGER.unpack_from(raw)
    end = INTEGER.size * (1 + columns)
    if not 1 <= columns <= 512 or end > len(raw):
        raise FormatError('structure', 'Invalid native column table width')
    types = tuple(value for value, in INTEGER.iter_unpack(raw[INTEGER.size:end]))
    if set(types) - {0, 1, 2}:
        raise FormatError('structure', 'Unknown native column type')
    bounds = []
    position = end
    while position < len(raw):
        if len(bounds) * columns >= MAX_NATIVE_FIELDS:
            raise FormatError('limit', 'Native table exceeds its field budget')
        cells = []
        for kind in types:
            if kind == 1:
                terminator = raw.find(b'\0', position, position + MAX_BYTES_PER_FIELD + 1)
                if terminator < 0:
                    raise FormatError('structure', 'Native text field has no bounded terminator')
                try:
                    text = raw[position:terminator].decode('cp932', 'strict')
                except UnicodeError as error:
                    raise FormatError('encoding', 'Native text is not CP932') from error
                cells.append((position, terminator + 1, text))
                position = terminator + 1
            else:
                if position + INTEGER.size > len(raw):
                    raise FormatError('structure', 'Incomplete native numeric field')
                cells.append((position, position + INTEGER.size, None))
                position += INTEGER.size
        bounds.append(tuple(cells))
    return raw[:end], types, tuple(bounds)


def key(row, column):
    return f'row-{row:05d}-col-{column:02d}'


class BaldrConfigTables:
    api_version = 1
    format_id = CODEC_ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'table'}
                or type(config['table']) is not str or config['table'] not in TABLES):
            raise FormatError('config', 'Select a qualified Baldr Sky literal table')

    def parse(self, raw, config):
        self.validate_config(config)
        _, types, rows = parse_rows(raw)
        columns = TABLES[config['table']]
        if any(c >= len(types) or types[c] != 1 for c in columns):
            raise FormatError('variant', 'Display columns differ from their native recipe')
        units, spans = [], {}
        for row, cells in enumerate(rows):
            for column in columns:
                start, end, text = cells[column]
                if not text.strip() or RESERVED.search(text):
                    continue
                native_key = key(row, column)
                units.append(Unit(native_key, text, order=len(units)))
                spans[native_key] = (start, end)
        return Document(self.format_id, raw, tuple(units), spans)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected a native table and translation map')
        fresh = self.parse(document.raw, config)
        if fresh != document or set(translations) - fresh.state.keys():
            raise FormatError('contract', 'Invalid native table snapshot or translation key')
        if not translations:
            return fresh.raw
        blocks, cursor = [], 0
        for unit in fresh.units:
            target = translations.get(unit.key, unit.source)
            if target == unit.source:
                continue
            if type(target) is not str or not target.strip() or RESERVED.search(target):
                raise FormatError('syntax', 'Literal table edits must be nonempty and contain no control markers')
            try:
                encoded = target.encode('cp932', 'strict')
                if encoded.decode('cp932') != target:
                    raise UnicodeError('Non-round-trip CP932 text')
            except UnicodeError as error:
                raise FormatError('encoding', 'Target does not round-trip through CP932') from error
            if len(encoded) > MAX_BYTES_PER_FIELD:
                raise FormatError('limit', 'Target exceeds its native string limit')
            start, end = fresh.state[unit.key]
            blocks.extend((fresh.raw[cursor:start], encoded, b'\0'))
            cursor = end
        blocks.append(fresh.raw[cursor:])
        if sum(map(len, blocks)) > MAX_NATIVE_BYTES:
            raise FormatError('limit', 'Rebuilt table exceeds its native byte budget')
        return b''.join(blocks)

