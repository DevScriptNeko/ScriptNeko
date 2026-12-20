# SPDX-License-Identifier: GPL-3.0-only
"""Explicit headerless role/column literals; no script execution or inference."""
from dataclasses import dataclass, fields
from collections.abc import Mapping
import re

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit
from .csv_wire import Cell, rows
from .freeze import configuration, mapping
from .snapshot import same

VARIANT = 'utf8-comma-role-column-underscore-v1'
ADJACENT_VARIANT = 'utf8-comma-role-adjacent-continuation-v1'
MAX_BYTES = 8 * 1024**2
MAX_ROWS = 100000
MAX_LITERAL = 65536
TOKENS = re.compile(r"\r\n|[\r\n\t\v]|\\[nrtv\\]|\{\{|\}\}|\{[^{}\r\n]*\}|</?[A-Za-z][^<>\r\n]*>|\[[^\[\]\r\n]*\]|%[-+#0 ']*[A-Za-z0-9_$.*+#'-]+|%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diouxXeEfFgGcs%]|[{}\[\]<>%\\_]")


def fail(code, message):
    raise FormatError(code, message)


def unqualified(value):
    if value.count('_') % 2:
        return True
    return any(token.group().startswith('%') and token.end() < len(value)
               and (token.group() == '%' or value[token.end()] in '([{<')
               for token in TOKENS.finditer(value))


def binary_controls(value):
    return '\ufeff' in value or any(ord(char) < 32 and char not in '\r\n\t' or ord(char) == 127 for char in value)


@dataclass(frozen=True)
class Span:
    key: str
    cell: object


@dataclass(frozen=True)
class Snapshot:
    text: str
    bom: bytes
    spans: tuple
    configuration: object


CONFIG_FIELDS = ('variant', 'field_count', 'role_column', 'text_column', 'roles', 'neutral_roles')


def signature_config(value):
    # Internal state has a callback-free primitive tuple, never a caller map.
    if (type(value) is not tuple or len(value) != len(CONFIG_FIELDS)
            or type(value[0]) is not str
            or any(type(item) is not int for item in value[1:4])
            or any(type(group) is not tuple or any(type(item) is not str for item in group)
                   for group in value[4:])):
        fail('snapshot', 'CSV internal configuration requires its typed primitive signature')
    config = dict(zip(CONFIG_FIELDS, value))
    RoleColumnLiterals._validate_captured_config(config)
    return config


def capture_document(document):
    remaining = [2000000]
    allowed = (Document, Unit, Diagnostic, Snapshot, Span, Cell)
    def clone(value, depth=0):
        remaining[0] -= 1
        if depth > 64 or remaining[0] < 0:
            fail('snapshot', 'CSV snapshot exceeds its capture bound')
        kind = type(value)
        if any(kind is known for known in (str, bytes, int, bool, type(None))):
            return value
        if kind is tuple:
            return tuple(clone(item, depth + 1) for item in value)
        if any(kind is known for known in allowed):
            return kind(*(clone(getattr(value, field.name), depth + 1) for field in fields(kind)))
        fail('snapshot', 'CSV snapshot contains an unsupported field type')
    captured = clone(document)
    signature_config(captured.state.configuration)
    return captured


class RoleColumnLiterals:
    api_version = 1
    format_id = 'vn_zachtronics_text:role-column-literals'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        # The public registry supplies ordinary JSON lists; internal snapshots
        # use primitive tuples. Normalize public inputs before typed checks.
        try:
            captured = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'CSV configuration cannot be captured') from error
        RoleColumnLiterals._validate_captured_config(captured)

    @staticmethod
    def _validate_captured_config(config):
        if (not isinstance(config, Mapping)
                or set(config) != {'variant', 'field_count', 'role_column', 'text_column', 'roles', 'neutral_roles'}
                or config['variant'] not in (VARIANT, ADJACENT_VARIANT)
                or type(config['field_count']) is not int or not 2 <= config['field_count'] <= 64
                or type(config['role_column']) is not int or type(config['text_column']) is not int
                or not 0 <= config['role_column'] < config['field_count']
                or not 0 <= config['text_column'] < config['field_count']
                or config['role_column'] == config['text_column']):
            fail('config', 'Pin the exact headerless CSV role/column schema')
        for name in ('roles', 'neutral_roles'):
            values = config[name]
            if (type(values) is not tuple or len(values) > 128
                    or any(type(value) is not str or len(value) > 96 or binary_controls(value)
                           or any(char in value for char in '\r\n\t') for value in values)
                    or len(set(values)) != len(values)):
                fail('config', 'CSV role labels require unique bounded literal strings')
        if not config['roles'] or not set(config['neutral_roles']) <= set(config['roles']):
            fail('config', 'Neutral roles must belong to the admitted literal roles')

    def parse(self, raw, config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'CSV configuration cannot be captured') from error
        self._validate_captured_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
            fail('limit', 'Role CSV requires immutable native bytes up to 8 MiB')
        bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(bom):].decode('utf8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Role CSV requires strict UTF-8') from error
        if binary_controls(text):
            fail('encoding', 'CSV contains unqualified control bytes or an embedded BOM')
        admitted, neutral = frozenset(config['roles']), frozenset(config['neutral_roles'])
        units, spans, diagnostics = [], [], []
        adjacent = config['variant'] == ADJACENT_VARIANT and '' in neutral
        previous_speaker = None
        for number, cells in rows(text):
            if number > MAX_ROWS:
                fail('limit', 'Role CSV exceeds 100000 logical records')
            if len(cells) == 1 and cells[0].value == '':
                previous_speaker = None
                continue
            if len(cells) != config['field_count']:
                fail('schema', 'CSV record differs from its explicit column count')
            role, cell = cells[config['role_column']].value, cells[config['text_column']]
            if role not in admitted or not cell.value.strip():
                previous_speaker = None
                continue
            key = f'row-{number:06d}'
            if len(cell.value) > MAX_LITERAL:
                fail('limit', 'CSV literal exceeds 65536 characters')
            if unqualified(cell.value):
                previous_speaker = None
                diagnostics.append(Diagnostic('opaque_markup', 'Unqualified markup retained without an editable literal', key, 'info'))
                continue
            speaker = None if role in neutral else role
            if adjacent and role == '':
                speaker = previous_speaker
            previous_speaker = speaker
            units.append(Unit(key, cell.value, speaker=speaker, order=len(units)))
            spans.append(Span(key, cell))
        signature = tuple(config[name] for name in CONFIG_FIELDS)
        return Document(self.format_id, raw, tuple(units), Snapshot(text, bom, tuple(spans), signature), tuple(diagnostics))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.state) is not Snapshot:
            fail('snapshot', 'Role CSV requires its original document snapshot')
        # Capture every supported field before normalizing any caller input.
        # A public opaque field may have been replaced with a foreign mapping.
        # Reject it without iteration or callbacks, then reparse captured data.
        captured = capture_document(document)
        baseline = self.parse(captured.raw, signature_config(captured.state.configuration))
        if not same(captured, baseline):
            fail('snapshot', 'CSV public or opaque fields changed')
        try:
            config = configuration(config)
            translations = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'CSV render inputs cannot be captured') from error
        self._validate_captured_config(config)
        if (not same(tuple(config[name] for name in CONFIG_FIELDS), baseline.state.configuration)
                or not same(capture_document(document), captured)):
            fail('snapshot', 'CSV configuration or document changed during callbacks')
        known = {unit.key: unit.source for unit in baseline.units}
        encoded_targets = {}
        target_bytes = 0
        for key, value in translations.items():
            if len(key) > 32 or key not in known:
                fail('unknown_key', 'Unknown admitted CSV literal')
            if type(value) is not str or not value.strip() or len(value) > MAX_LITERAL or binary_controls(value):
                fail('literal', 'CSV targets require bounded nonempty Unicode literals')
            if unqualified(value) or TOKENS.findall(value) != TOKENS.findall(known[key]):
                fail('controls', 'CSV target must retain ordered markup/control tokens')
            try:
                encoded = value.encode('utf8', 'strict')
            except UnicodeError as error:
                raise FormatError('literal', 'CSV target contains invalid Unicode') from error
            target_bytes += len(encoded)
            if target_bytes > MAX_BYTES:
                fail('limit', 'Aggregate CSV target bytes exceed 8 MiB')
            encoded_targets[key] = value
        pieces, cursor, total = [], 0, len(baseline.state.bom)
        def add(value):
            nonlocal total
            encoded = value.encode('utf8', 'strict')
            total += len(encoded)
            if total > MAX_BYTES:
                fail('limit', 'Rendered role CSV exceeds 8 MiB')
            pieces.append(encoded)
        for span in baseline.state.spans:
            cell = span.cell
            add(baseline.state.text[cursor:cell.start])
            value = encoded_targets.get(span.key, cell.value)
            if value == cell.value:
                add(baseline.state.text[cell.start:cell.end])
            elif cell.quoted or any(char in value for char in ',"\r\n'):
                add('"' + value.replace('"', '""') + '"')
            else:
                add(value)
            cursor = cell.end
        add(baseline.state.text[cursor:])
        result = baseline.state.bom + b''.join(pieces)
        fresh = self.parse(result, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in baseline.units]
        if [(unit.key, unit.source, unit.speaker) for unit in fresh.units] != expected:
            fail('projection', 'CSV export changed the admitted literal projection')
        return result
