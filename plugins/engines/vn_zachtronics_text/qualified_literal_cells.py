# SPDX-License-Identifier: GPL-3.0-only
"""Edit ordinary text within three exact Eliza UI fields with frozen operands."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from .csv_wire import rows
from .role_csv import binary_controls
from .snapshot import same


FORMAT = 'vn_zachtronics_text:eliza-scoped-ui-literal-cells'
VARIANT = 'eliza-strings-fr-ja-three-scoped-native-cells-v1'
NORMALIZED = 'b09bd26e7d0db7d24fc5b7c1f9d3aa4360d02421f98958a052140652d65b1f67'
TARGET_CELLS = {(1, 5), (7, 5), (7, 6)}
WARNING = re.compile(r'\[([^\[\]<>]+)\]( -> [A-Za-z0-9._]+)')
SALE = re.compile(r'(.*?)(25[ \u00a0\u202f]*%)(.*)')
FORBIDDEN = frozenset('[]{}<>_%\\\r\n\t')


@dataclass(frozen=True)
class Fragment:
    key: str
    source: str


@dataclass(frozen=True)
class CapturedCell:
    start: int
    end: int
    quoted: bool
    pieces: tuple


def fail(code, message):
    raise FormatError(code, message)


def valid(value):
    return (type(value) is str and 0 < len(value) <= 1024 and bool(value.strip())
            and not binary_controls(value) and not any(ch in FORBIDDEN for ch in value))


def scoped_cell(row, column, value):
    if row == 1:
        split = WARNING.fullmatch(value)
        if split and valid(split[1]):
            return ('[', Fragment('warning-caption', split[1]), ']' + split[2])
    else:
        split = SALE.fullmatch(value)
        if split and valid(split[3]) and (valid(split[1]) if column == 5 else not split[1]):
            leading = (Fragment('sale-before-percentage', split[1]),) if column == 5 else ()
            return (*leading, split[2], Fragment('sale-after-percentage', split[3]))
    fail('edition', 'A reviewed warning or percentage cell changed shape')


def csv_field(value, keep_quote):
    return '"' + value.replace('"', '""') + '"' if keep_quote or ',' in value or '"' in value else value


def substitute(text, changes):
    output, cursor = [], 0
    for cell, value in changes:
        output.extend((text[cursor:cell.start], value))
        cursor = cell.end
    return ''.join(output) + text[cursor:]


class ExactElizaUiLiterals:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or config.keys() != {'variant', 'column'}
                or config['variant'] != VARIANT or type(config['column']) is not int or config['column'] not in (5, 6)):
            fail('config', 'Choose the exact French or Japanese Eliza UI column')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= 2 * 1024**2:
            fail('limit', 'Expected a bounded Eliza UI CSV')
        try:
            text = raw.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('encoding', 'Expected UTF-8 Eliza UI data') from error
        normalized, records, units = [], [], []
        for number, cells in rows(text):
            if number > 7:
                break
            if len(cells) != 11:
                fail('schema', 'Eliza UI column count differs')
            for column, span in enumerate(cells):
                if (number, column) not in TARGET_CELLS:
                    continue
                pieces = scoped_cell(number, column, span.value)
                record = CapturedCell(span.start, span.end, span.quoted, pieces)
                normalized.append((record, ''.join('Q' if isinstance(part, Fragment) else part for part in pieces)))
                if column == config['column']:
                    records.append(record)
                    for part in pieces:
                        if isinstance(part, Fragment):
                            units.append(Unit(part.key, part.source, order=len(units)))
        if len(normalized) != 3 or sha256(substitute(text, normalized).encode('utf-8')).hexdigest() != NORMALIZED:
            fail('edition', 'Eliza UI bytes outside the qualified fragments differ')
        return Document(self.format_id, raw, tuple(units), tuple(records))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'The Eliza editor requires a captured UI document and replacements')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail('snapshot', 'Eliza UI source metadata was changed')
        known = {unit.key:unit.source for unit in baseline.units}
        if replacements.keys() - known.keys() or any(not valid(value) for value in replacements.values()):
            fail('literal', 'Only ordinary text within the selected UI fragments can be changed')
        if not any(value != known[key] for key, value in replacements.items()):
            return baseline.raw
        changes = []
        for cell in baseline.state:
            if not any(isinstance(part, Fragment) and part.key in replacements for part in cell.pieces):
                continue
            value = ''.join(replacements.get(part.key, part.source) if isinstance(part, Fragment) else part for part in cell.pieces)
            changes.append((cell, csv_field(value, cell.quoted)))
        try:
            raw = substitute(baseline.raw.decode('utf-8'), changes).encode('utf-8')
        except UnicodeError as error:
            raise FormatError('literal', 'Expected valid UTF-8 replacement text') from error
        if {unit.key:unit.source for unit in self.parse(raw, config).units} != known | dict(replacements):
            fail('verify', 'Edited Eliza UI fragments differ on reopening')
        return raw
