"""Bounded adapter for an explicit Unity 2020 Yarn string-table TextAsset.

Never runs the game or Yarn. Only plain text and explicit line: keys are
projected; unqualified controls remain outside the editable document.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import re
from scriptneko.sdk import Diagnostic, Document, FormatError, Unit
from .csv_literals import CSVColumnLiterals, VARIANT as CSV_VARIANT, rows
from .freeze import configuration as capture_config, mapping as capture_map
from .snapshot import same
from .simple_textasset import decode, encode

FORMAT = 'vn_unity_container:yarn-textasset'
VARIANT = 'unity2020-yarn-csv-plain-lines-v1'
CSV_CONFIG = {'variant': CSV_VARIANT, 'headers': ['id', 'text', 'file', 'node', 'lineNumber'],
              'column': 'text', 'key_column': 'id'}
MARKERS = frozenset('\\[]{}<>%$#@\r\n\t')
LINE_ID = re.compile(r'line:[A-Za-z0-9_-]{1,120}\Z')


def plain(value):
    return (type(value) is str and 0 < len(value) <= 65536
            and not any(c in MARKERS or ord(c) < 32 or ord(c) == 127 for c in value)
            and not value.lstrip().startswith(('->', '//')))


@dataclass(frozen=True)
class Snapshot:
    inner: Document
    excluded: int


class YarnTextAsset:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def validate_config(self, config):
        try: cfg = capture_config(config)
        except ValueError as error: raise FormatError('config', 'Invalid config') from error
        if dict(cfg) != {'variant': VARIANT, 'unity_version': '2020.3.49f1'}:
            raise FormatError('config', 'Pin the explicit Unity 2020 Yarn TextAsset variant')

    def parse(self, raw, config):
        self.validate_config(config)
        native = decode(raw)
        inner = CSVColumnLiterals().parse(native.bom + native.text.encode('utf8'), CSV_CONFIG)
        lines, ids = {}, set()
        for number, cells in rows(inner.state.text):
            if number == 1: continue
            if len(cells) == 1 and not cells[0].value: continue
            if len(cells) != 5 or not cells[0].value or cells[0].value in ids:
                raise FormatError('csv', 'Missing or duplicate native ID')
            ids.add(cells[0].value)
            lines[f'row-{number:06d}'] = cells
        selected, excluded = [], 0
        for unit in inner.units:
            cells = lines.get(unit.key)
            if cells is None or len(cells) != 5:
                raise FormatError('csv', 'Missing native line')
            ident = cells[0].value
            if LINE_ID.fullmatch(ident) and plain(unit.source):
                selected.append(Unit(unit.key, unit.source, order=len(selected)))
            else:
                excluded += 1
        excluded += len(inner.diagnostics)
        diagnostics = (Diagnostic('opaque_lines', 'Rows with unqualified identifiers or controls are preserved but not editable', severity='info'),) if excluded else ()
        return Document(FORMAT, raw, tuple(selected), Snapshot(inner, excluded), diagnostics)

    def render(self, document, translations, config):
        self.validate_config(config)
        try: changes = capture_map(translations)
        except ValueError as error: raise FormatError('mapping', 'Invalid translation mapping') from error
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot', 'Invalid document')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Document changed')
        keys = {unit.key for unit in baseline.units}
        if any(type(key) is not str or key not in keys or not plain(value) for key, value in changes.items()):
            raise FormatError('controls', 'Only admitted plain lines may be changed')
        native = decode(document.raw)
        edited = CSVColumnLiterals().render(baseline.state.inner, changes, CSV_CONFIG)
        out = encode(native, edited.decode('utf-8-sig'))
        fresh = self.parse(out, config)
        expected = [(u.key, changes.get(u.key, u.source)) for u in baseline.units]
        if [(u.key, u.source) for u in fresh.units] != expected or not same(document, baseline):
            raise FormatError('snapshot', 'Edited native result differs from admitted projection')
        return out
