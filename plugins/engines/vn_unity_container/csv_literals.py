"""Original token-preserving CSV literals. SPDX-License-Identifier: GPL-3.0-only

Syntax facts: RFC4180 (IETF). No CSV implementation copied. Only an explicitly
named column/header schema is editable; all other cells and raw syntax survive.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit
from .texture import same
from .freeze import mapping as capture_mapping, configuration as capture_configuration

VARIANT = "csv-selected-column-utf8-v1"
MAX_BYTES = 64 * 1024**2
MAX_UNITS, MAX_ROWS = 100000, 100001
# Complete delimiter tokens are bounded by the already enforced one-million
# character cell limit. Excluding both delimiters keeps incomplete/nested scans
# linear instead of falling back to delimiters around an overlong token body.
# Percent-prefixed words/format fragments are opaque whole tokens. This does
# not interpret a new formatting dialect: dropping an unsupported conversion
# suffix such as lld, p or I64d must not look identical to a bare percent sign.
# The scanner deliberately preserves a maximal contiguous format-looking word;
# conservative rejection is preferable to silently losing an unknown control.
TOKENS = re.compile(r"\r\n|[\r\n\t\v]|\\[nrtv\\]|\{\{|\}\}|\{[^{}\r\n]*\}|</?[A-Za-z][^<>\r\n]*>|\[[^\[\]\r\n]*\]|%[-+#0 ']*[A-Za-z0-9_$.*+#'-]+|%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diouxXeEfFgGcs%]|[{}\[\]<>%\\]")


def opaque_percent_suffix(value):
    # A bare percent followed by more text did not form one complete opaque
    # word/format token. Its grouped or unknown suffix cannot be guessed.
    return any(match.group().startswith("%") and match.end() < len(value)
               and (match.group() == "%" or value[match.end()] in "([{<")
               for match in TOKENS.finditer(value))


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Cell:
    start: int
    end: int
    value: str
    quoted: bool


@dataclass(frozen=True)
class Span:
    key: str
    row: int
    cell: Cell


@dataclass(frozen=True)
class Snapshot:
    text: str
    bom: bytes
    spans: tuple


def rows(text):
    position, row_number, fields = 0, 0, []
    while position < len(text):
        start, quoted = position, text[position] == '"'
        if quoted:
            position += 1
            pieces, segment = [], position
            while True:
                end = text.find('"', position)
                if end < 0:
                    fail("csv", "Unterminated quoted CSV field")
                pieces.append(text[segment:end])
                if end + 1 < len(text) and text[end+1] == '"':
                    pieces.append('"')
                    position = segment = end + 2
                    continue
                position = end + 1
                break
            value = "".join(pieces)
            if position < len(text) and text[position] not in ",\r\n":
                fail("csv", "Unknown CSV bytes after quoted field")
        else:
            while position < len(text) and text[position] not in ",\r\n":
                if text[position] == '"':
                    fail("csv", "CSV quotes require a complete quoted field")
                position += 1
            value = text[start:position]
        if len(value) > 1000000:
            fail("limit", "CSV field exceeds the literal size limit")
        fields.append(Cell(start, position, value, quoted))
        if len(fields) > 64:
            fail("limit", "CSV row exceeds64 columns")
        if position == len(text):
            row_number += 1
            yield row_number, tuple(fields)
            return
        delimiter = text[position]
        position += 1
        if delimiter == ",":
            if position == len(text):
                fields.append(Cell(position, position, "", False))
                row_number += 1
                yield row_number, tuple(fields)
            continue
        if delimiter == "\r":
            if position >= len(text) or text[position] != "\n":
                fail("csv", "Unquoted lone-CR CSV line endings are unsupported")
            position += 1
        row_number += 1
        if row_number > 100001:
            fail("limit", "CSV exceeds100000 data rows")
        yield row_number, tuple(fields)
        fields = []


class CSVColumnLiterals:
    api_version = 1
    format_id = "vn_unity_container:csv-column"
    version = "1.1.0"

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "headers", "column", "key_column"}
                or config["variant"] != VARIANT or type(config["headers"]) not in (list, tuple)
                or not 2 <= len(config["headers"]) <= 64
                or any(type(value) is not str or not value or len(value) > 200 for value in config["headers"])
                or len(set(config["headers"])) != len(config["headers"])
                or type(config["column"]) is not str or config["column"] not in config["headers"]
                or type(config["key_column"]) is not str or config["key_column"] not in config["headers"]
                or config["column"] == config["key_column"]):
            fail("config", "Select one explicit CSV column, key column and complete header schema")

    def parse(self, raw, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise FormatError("config", "CSV configuration cannot be captured safely") from error
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            fail("limit", "CSV requires bounded immutable native bytes")
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        try:
            text = raw[len(bom):].decode("utf-8", "strict")
        except UnicodeError as error:
            raise FormatError("encoding", "CSV literals require strict UTF-8") from error
        if "\ufeff" in text or any(ord(char) < 32 and char not in "\r\n\t" for char in text):
            fail("encoding", "CSV contains unknown binary controls or embedded BOM")
        source_rows = iter(rows(text))
        try:
            _, header = next(source_rows)
        except StopIteration:
            fail("csv", "CSV header is absent")
        headers = tuple(cell.value for cell in header)
        if headers != tuple(config["headers"]):
            fail("schema", "CSV header differs from the exact selected schema")
        column, key_column = headers.index(config["column"]), headers.index(config["key_column"])
        units, spans, diagnostics = [], [], []
        for number, cells in source_rows:
            if number > MAX_ROWS:
                fail("limit", "CSV exceeds its explicit row budget")
            if len(cells) == 1 and cells[0].value == "":
                continue
            if len(cells) != len(headers):
                fail("csv", "CSV data row differs from the selected column count")
            if not cells[key_column].value or cells[column].value == "":
                continue
            key = f"row-{number:06d}"
            if opaque_percent_suffix(cells[column].value):
                if len(diagnostics) >= MAX_UNITS:
                    fail("limit", "CSV exceeds its opaque-row diagnostic budget")
                diagnostics.append(Diagnostic("opaque_percent_template",
                    "Unqualified percent suffix retained without an editable unit", key, "info"))
                continue
            if len(units) >= MAX_UNITS:
                fail("limit", "CSV exceeds its editable unit budget")
            units.append(Unit(key, cells[column].value, order=len(units)))
            spans.append(Span(key, number, cells[column]))
        return Document(self.format_id, raw, tuple(units), Snapshot(text, bom, tuple(spans)), tuple(diagnostics))

    def render(self, document, translations, config):
        try:
            config = capture_configuration(config)
            translations = capture_mapping(translations, MAX_UNITS)
        except ValueError as error:
            raise FormatError("mapping", "CSV inputs cannot be captured safely") from error
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("snapshot", "CSV render requires its original document and literal map")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "CSV public or opaque document fields changed")
        known = {unit.key: unit.source for unit in baseline.units}
        if any(type(key) is not str or key not in known for key in translations):
            fail("unknown_key", "Unknown selected CSV row")
        target_bytes = 0
        for key, value in translations.items():
            if type(value) is not str or len(value) > 1000000:
                fail("literal", "CSV replacements must be bounded Unicode strings")
            try:
                target_bytes += len(value.encode("utf-8", "strict"))
            except UnicodeError as error:
                raise FormatError("literal", "Invalid Unicode in CSV replacement") from error
            if target_bytes > MAX_BYTES:
                fail("limit", "CSV aggregate target bytes exceed its explicit budget")
            if opaque_percent_suffix(value):
                fail("controls", "CSV target has an unqualified percent suffix")
            if "\ufeff" in value or any(ord(char) < 32 and char not in "\r\n\t" for char in value):
                fail("literal", "CSV replacement introduced binary controls")
            if TOKENS.findall(value) != TOKENS.findall(known[key]):
                fail("controls", "CSV replacements retain ordered formatting/control tokens exactly")
        pieces, cursor = [], 0
        for span in baseline.state.spans:
            cell = span.cell
            pieces.append(baseline.state.text[cursor:cell.start])
            value = translations.get(span.key, cell.value)
            if value == cell.value:
                pieces.append(baseline.state.text[cell.start:cell.end])
            elif cell.quoted or any(char in value for char in ',"\r\n'):
                pieces.append('"' + value.replace('"', '""') + '"')
            else:
                pieces.append(value)
            cursor = cell.end
        pieces.append(baseline.state.text[cursor:])
        output = baseline.state.bom + "".join(pieces).encode("utf-8")
        if len(output) > MAX_BYTES:
            fail("limit", "Edited CSV exceeds its native byte budget")
        checked = self.parse(output, config)
        expected = [(unit.key, translations.get(unit.key, unit.source)) for unit in baseline.units if translations.get(unit.key, unit.source) != ""]
        if [(unit.key, unit.source) for unit in checked.units] != expected:
            fail("csv", "CSV edit changed the selected row/column projection")
        return output
