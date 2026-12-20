# SPDX-License-Identifier: GPL-3.0-only
"""English display fields of explicitly selected tab-delimited data tables."""
from collections.abc import Mapping
from scriptneko.sdk import Document, Unit
from .story import check, decode, editable, replace, utf8


TABLES = {
    'charas': ('Name', 'Nick', 'Basics', 'More', 'Enhancement', 'Fillbar1', 'Fillbar2', 'Fillbar3'),
    'cheevos': ('Name', 'Description'),
    'endings': ('Name', 'Preamble'),
    'jobs': ('Name',),
    'localization': ('EN',),
    'locations': ('Name',),
    'perks': ('Name', 'Description', 'Snippet1', 'Snippet2', 'Snippet3'),
    'seasons': ('Name', 'Biome Region Name'),
    'skills': ('Name',),
    'statuses': ('Name', 'Description'),
    'abilities': ('Name', 'Text', 'Tooltip', 'Tooltip Singular', 'Tooltip Negative', 'Tooltip Gear Collectible Condition'),
    'bonuses': ('Name', 'Suit Battle Rules Text'),
    'cards': ('Name',),
    'collectibles': ('Name', 'Plural'),
    'printcards': ('Name',),
}


class Table:
    format_id = 'vn_exoscript:data'
    version = '1.0.0'
    api_version = 1

    def validate_config(self, config):
        check(isinstance(config, Mapping) and set(config) == {'table'} and type(config['table']) is str
              and config['table'] in TABLES, 'Unknown data table')

    def parse(self, raw, config):
        self.validate_config(config)
        text = decode(raw)
        rows = text.splitlines(True)
        check(1 <= len(rows) <= 5000, 'Invalid TSV row count')
        headers = [i for i, row in enumerate(rows[:8]) if row.startswith('ID\t')]
        check(len(headers) == 1, 'Expected one ID header')
        head = headers[0]
        columns = rows[head].rstrip('\r\n').split('\t')
        allowed = TABLES[config['table']]
        check(all(columns.count(k) == 1 for k in allowed), 'Expected English labels')
        indices = {columns.index(k) for k in allowed}
        pos = 0
        units = []
        locations = []
        for i, row in enumerate(rows, 1):
            start = pos
            pos += len(row)
            cells = row.rstrip('\r\n').split('\t')
            check(len(cells) == len(columns), 'Unexpected TSV width')
            if i <= head + 1 or not cells[0].strip():
                continue
            for j, cell in enumerate(cells):
                value = cell.strip()
                if j in indices and value:
                    lo = start + cell.index(value)
                    locations.append((lo, lo + len(value)))
                    units.append(Unit(f'cell-{i:04d}-{j:02d}', value, order=len(units)))
                start += len(cell) + 1
        check(units, 'Empty data table')
        return Document(self.format_id, raw, tuple(units), (config['table'], tuple(locations)))

    def render(self, document, translations, config):
        check(type(document) is Document and isinstance(translations, Mapping), 'Expected a translation map')
        old = self.parse(document.raw, config)
        check(old == document and old.state == document.state and set(translations) <= {u.key for u in old.units},
              'Invalid table snapshot')
        changes = []
        for u, (i, j) in zip(old.units, old.state[1]):
            value = translations.get(u.key, u.source)
            if value != u.source:
                changes.append((i, j, editable(u.source, value)))
        if not changes:
            return document.raw
        raw = utf8(document.raw, replace(decode(document.raw), changes))
        new = self.parse(raw, config)
        check([(u.key, translations.get(u.key, u.source)) for u in old.units] ==
              [(u.key, u.source) for u in new.units], 'Table layout changed')
        return raw
