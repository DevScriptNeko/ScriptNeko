# SPDX-License-Identifier: GPL-3.0-only
"""Eliza's localized UI display column with immutable English lookup keys."""
from dataclasses import dataclass

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit

from .csv_wire import rows
from .freeze import configuration, mapping
from .role_csv import TOKENS, binary_controls, unqualified

FORMAT = 'vn_zachtronics_text:eliza-ui-lookup'
VARIANT = 'eliza-utf8-ui-lookup-display-column'
MAX_BYTES = 2 * 1024**2


def selected_column(config):
    try:
        selected = configuration(config)
    except ValueError as error:
        raise FormatError('config', 'Expected an explicit Eliza UI display column') from error
    if (set(selected) != {'variant', 'column'} or selected['variant'] != VARIANT
            or type(selected['column']) is not int or selected['column'] not in range(2, 11)):
        raise FormatError('config', 'Select one of the nine authored auxiliary display columns')
    return selected['column']


@dataclass(frozen=True)
class Table:
    column: int
    text: str
    spans: tuple


class ElizaUiLookup:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        selected_column(config)

    def parse(self, raw, config):
        column = selected_column(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
            raise FormatError('limit', 'Eliza UI table requires up to 2 MiB of UTF-8')
        try:
            text = raw.decode('utf8')
        except UnicodeError as error:
            raise FormatError('encoding', 'Eliza UI table requires strict UTF-8') from error
        if binary_controls(text):
            raise FormatError('encoding', 'Eliza UI table contains unqualified control bytes')
        units, spans, diagnostics, keys = [], [], [], set()
        for number, cells in rows(text):
            if len(cells) != 11 or not cells[0].value.strip() or cells[0].value in keys:
                raise FormatError('schema', 'Eliza UI table requires eleven fields and unique nonempty lookup keys')
            keys.add(cells[0].value)
            value = cells[column].value
            if not value.strip():
                continue
            identity = f'ui-{number:06d}'
            if unqualified(value):
                diagnostics.append(Diagnostic('opaque_markup', 'Unqualified markup retained', identity, 'info'))
                continue
            units.append(Unit(identity, value, order=len(units)))
            spans.append(cells[column])
        if len(keys) != 523:
            raise FormatError('schema', 'Eliza UI lookup table must have 523 original keys')
        return Document(FORMAT, raw, tuple(units), Table(column, text, tuple(spans)), tuple(diagnostics))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.state) is not Table:
            raise FormatError('snapshot', 'Expected an Eliza UI document snapshot')
        baseline = self.parse(document.raw, config)
        try:
            selected = mapping(translations, 523)
        except ValueError as error:
            raise FormatError('mapping', 'Expected at most 523 UI replacements') from error
        if document != baseline or document.state != baseline.state:
            raise FormatError('snapshot', 'Eliza UI snapshot changed')
        if selected.keys() - {unit.key for unit in baseline.units}:
            raise FormatError('key', 'Unknown or unqualified Eliza UI text')
        table = baseline.state
        output, cursor = [], 0
        total = len(baseline.raw)
        for unit, span in zip(baseline.units, table.spans, strict=True):
            value = selected.get(unit.key, unit.source)
            if type(value) is not str or not value.strip() or len(value) > 16384 or binary_controls(value):
                raise FormatError('literal', 'Eliza UI replacement requires bounded text')
            if unqualified(value) or TOKENS.findall(value) != TOKENS.findall(unit.source):
                raise FormatError('controls', 'Eliza UI replacement must retain its ordered markup and control tokens')
            if value == unit.source:
                continue
            quoted = '"' + value.replace('"', '""') + '"' if span.quoted or any(c in value for c in ',"\r\n') else value
            try:
                total += len(quoted.encode('utf8')) - len(table.text[span.start:span.end].encode('utf8'))
            except UnicodeError as error:
                raise FormatError('literal', 'Eliza UI replacement requires valid UTF-8') from error
            if total > MAX_BYTES:
                raise FormatError('limit', 'Rendered Eliza UI table exceeds 2 MiB')
            output.extend((table.text[cursor:span.start], quoted))
            cursor = span.end
        if not output:
            return baseline.raw
        raw = (''.join(output) + table.text[cursor:]).encode('utf8')
        fresh = self.parse(raw, config)
        if [(unit.key, unit.source) for unit in fresh.units] != [(unit.key, selected.get(unit.key, unit.source))
                                                               for unit in baseline.units]:
            raise FormatError('projection', 'Eliza UI replacement changed the native key projection')
        return raw
