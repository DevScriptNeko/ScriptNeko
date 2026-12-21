"""RFC-style quoting shared by CSV import and export; no line.split mismatch."""

import codecs
import csv
import io
from .contracts import (Diagnostic, Document, FormatError, Unit, MAX_DOCUMENT_BYTES,
                        MAX_DOCUMENT_UNITS, MAX_UNIT_CHARACTERS)
from .text import Text
from .recipes import validate_csv_config

MAX_CSV_RECORDS = 200000  # Includes empty records and the optional header.
MAX_CSV_PHYSICAL_LINES = 1000000
MAX_CSV_CELLS = 1000000
MAX_CSV_COLUMNS = 16384
MAX_CSV_RECORD_CHARACTERS = 4 * 1024 * 1024
_ENCODING_CHUNK_CHARACTERS = 8192


def _limit(message):
    raise FormatError('limit', message)


def _validate_encoding(encoding):
    try:
        name = codecs.lookup(encoding).name
    except (LookupError, TypeError) as exc:
        raise FormatError('encoding', 'Unknown CSV document encoding') from exc
    # Label codecs can buffer the entire input or encode chunks independently.
    # They cannot safely encode a document through this bounded streaming sink.
    if name in ('idna', 'punycode'):
        raise FormatError('encoding', 'IDNA and Punycode are not CSV document encodings')


def _delimiter(config):
    value = config.get('delimiter', ';')
    if not isinstance(value, str) or len(value) != 1 or value in '\r\n':
        raise FormatError('recipe', 'CSV delimiter must be one non-newline character')
    return value


class _CsvLines:
    """Feed bounded physical lines to csv.reader without changing its grammar.

    The caller resets the record budget only between next(reader) calls, so
    quoted multiline fields share one budget. The small lexical guard counts
    cells before the C parser allocates them; csv.reader remains the authority
    for valid quoting. No process-global csv.field_size_limit changes are made.
    """
    def __init__(self, content, delimiter):
        self.source = io.StringIO(content, newline='')
        self.delimiter = delimiter
        self.lines = 0

    def record(self, remaining_cells, remaining_records):
        self.characters = 0
        self.columns = 1
        self.column_limit = min(MAX_CSV_COLUMNS, remaining_cells)
        self.remaining_records = remaining_records
        self.state = 'start'

    def __iter__(self):
        return self

    def __next__(self):
        exhausted = self.remaining_records <= 0 or self.lines >= MAX_CSV_PHYSICAL_LINES
        length = 1 if exhausted else MAX_CSV_RECORD_CHARACTERS - self.characters + 1
        line = self.source.readline(length)
        if not line:
            raise StopIteration
        if self.remaining_records <= 0:
            _limit('CSV exceeds the record limit')
        self.characters += len(line)
        if self.characters > MAX_CSV_RECORD_CHARACTERS:
            _limit('CSV logical record exceeds the character limit')
        self.lines += 1
        if self.lines > MAX_CSV_PHYSICAL_LINES:
            _limit('CSV exceeds the physical line limit')
        for char in line:
            if self.state == 'quoted':
                if char == '"':
                    self.state = 'after_quote'
            elif self.state == 'after_quote':
                if char == '"':
                    self.state = 'quoted'
                elif char == self.delimiter:
                    self.columns += 1
                    self.state = 'start'
                # Other non-newline characters are invalid in strict csv.reader.
            elif self.state == 'start' and char == '"':
                self.state = 'quoted'
            elif char == self.delimiter:
                self.columns += 1
                self.state = 'start'
            elif char not in '\r\n':
                self.state = 'plain'
            if char not in '\r\n' and self.columns > self.column_limit:
                _limit('CSV exceeds the column or total cell limit')
        return line


def _rows(content, delimiter):
    lines = _CsvLines(content, delimiter)
    reader = csv.reader(lines, delimiter=delimiter, strict=True)
    cells = records = 0
    try:
        while True:
            lines.record(MAX_CSV_CELLS - cells, MAX_CSV_RECORDS - records)
            try:
                row = next(reader)
            except StopIteration:
                return
            records += 1
            cells += len(row)
            if records > MAX_CSV_RECORDS or cells > MAX_CSV_CELLS or len(row) > MAX_CSV_COLUMNS:
                _limit('CSV exceeds the record, column or total cell limit')
            yield row
    except csv.Error as exc:
        raise FormatError('csv', 'Malformed CSV quoting or field exceeds the parser limit') from exc
    finally:
        lines.source.close()


def _field_cost(value, delimiter, sole):
    quoted = sole and not value or any(char in value for char in (delimiter, '"', '\r', '\n'))
    characters = len(value) + (value.count('"') + 2 if quoted else 0)
    lines = value.count('\r') + value.count('\n') - value.count('\r\n')
    return characters, lines, quoted


class _EncodedBudget:
    """Count the writer's encoded bytes without retaining expanded CSV rows.

    Flush at the same character boundaries as _EncodedOutput, including each
    record boundary, so stateful codecs also have an accurate byte budget.
    """
    def __init__(self, text):
        self.encoder = codecs.getincrementalencoder(text.encoding)(errors='strict')
        self.size = len(text.bom)
        self.pending = ''

    def _encode(self, value, *, final=False):
        self.size += len(self.encoder.encode(value, final=final))
        if self.size > MAX_DOCUMENT_BYTES:
            _limit('CSV output exceeds the 64 MiB document limit')

    def write(self, value):
        start = 0
        while start < len(value):
            length = min(_ENCODING_CHUNK_CHARACTERS - len(self.pending), len(value) - start)
            self.pending += value[start:start + length]
            start += length
            if len(self.pending) == _ENCODING_CHUNK_CHARACTERS:
                self._encode(self.pending)
                self.pending = ''

    def field(self, value, quoted):
        if quoted:
            self.write('"')
        for start in range(0, len(value), _ENCODING_CHUNK_CHARACTERS):
            chunk = value[start:start + _ENCODING_CHUNK_CHARACTERS]
            self.write(chunk.replace('"', '""') if quoted else chunk)
        if quoted:
            self.write('"')

    def record(self):
        if self.pending:
            self._encode(self.pending)
            self.pending = ''

    def finish(self):
        self._encode('', final=True)


def _render_budget(rows, updates, column, delimiter, text, trailing_newline):
    """Check virtual empty cells and quoting before making any expanded row."""
    if len(rows) > MAX_CSV_RECORDS:
        _limit('CSV exceeds the record limit')
    cells = physical_lines = 0
    encoded = _EncodedBudget(text)
    newline = text.newline
    # csv.field_size_limit is process-wide. Read it without mutating it.
    field_limit = min(csv.field_size_limit(), MAX_UNIT_CHARACTERS)
    for index, row in enumerate(rows):
        changed = index in updates
        if changed and len(updates[index]) > field_limit:
            raise FormatError('limit', f'CSV translation exceeds {field_limit} characters',
                              f'row {index + 1}')
        width = max(len(row), column + 1) if changed else len(row)
        cells += width
        if width > MAX_CSV_COLUMNS or cells > MAX_CSV_CELLS:
            _limit('CSV export exceeds the column or total cell limit')
        record_characters, record_lines = max(0, width - 1), 1
        for position in range(width):
            value = (updates[index] if changed and position == column
                     else row[position] if position < len(row) else '')
            size, lines, quoted = _field_cost(value, delimiter, width == 1)
            record_characters += size
            record_lines += lines
            if record_characters > MAX_CSV_RECORD_CHARACTERS:
                _limit('CSV export logical record exceeds the character limit')
            if physical_lines + record_lines > MAX_CSV_PHYSICAL_LINES:
                _limit('CSV export exceeds the physical line limit')
            if position:
                encoded.write(delimiter)
            encoded.field(value, quoted)
        if index < len(rows) - 1 or trailing_newline:
            record_characters += len(newline)
            encoded.write(newline)
        physical_lines += record_lines
        if record_characters > MAX_CSV_RECORD_CHARACTERS:
            _limit('CSV export logical record exceeds the character limit')
        if physical_lines > MAX_CSV_PHYSICAL_LINES:
            _limit('CSV export exceeds the physical line limit')
        encoded.record()
    encoded.finish()


class _EncodedOutput:
    """csv.writer sink: encode bounded chunks before reserving output bytes."""
    def __init__(self, text):
        self.encoder = codecs.getincrementalencoder(text.encoding)(errors='strict')
        self.data = bytearray(text.bom)
        self.newline = text.newline
        self.trim = False

    def _append(self, chunk):
        if len(self.data) + len(chunk) > MAX_DOCUMENT_BYTES:
            _limit('CSV output exceeds the 64 MiB document limit')
        self.data.extend(chunk)

    def write(self, value):
        count = len(value)
        if self.trim or self.newline != '\r\n':
            value = value.removesuffix('\r\n') + ('' if self.trim else self.newline)
        for start in range(0, len(value), _ENCODING_CHUNK_CHARACTERS):
            self._append(self.encoder.encode(value[start:start + _ENCODING_CHUNK_CHARACTERS]))
        return count

    def finish(self):
        self._append(self.encoder.encode('', final=True))
        return bytes(self.data)


class CsvFormat:
    api_version = 1
    format_id = "csv"

    def parse(self, raw, config):
        validate_csv_config(config)
        if not isinstance(raw, bytes) or len(raw) > MAX_DOCUMENT_BYTES:
            _limit('CSV input must be bytes up to 64 MiB')
        _validate_encoding(config.get('encoding', 'utf-8'))
        text = Text.decode(raw, config)
        delimiter = _delimiter(config)
        id_col, source_col = config.get("id_column", 0), config.get("text_column", 0)
        gender_col, target_col = (
            config['gender_column'],
            config.get("target_column"),
        )
        speaker_col = config.get("speaker_column")
        units, references, rows = [], {}, []
        for index, row in enumerate(_rows(text.content, delimiter)):
            if not row or (config.get("has_header", False) and index == 0):
                rows.append(row)
                continue
            if len(units) >= MAX_DOCUMENT_UNITS:
                _limit('Document exceeds 100000 units')
            if max(id_col, source_col) >= len(row):
                raise FormatError(
                    "structure",
                    "CSV row is missing required columns",
                    f"row {index + 1}",
                )
            key = (
                f"row:{index}"
                if config.get("id_mode") == "row"
                else row[id_col].strip()
            )
            if not key:
                raise FormatError("key", "CSV ID is empty", f"row {index + 1}")
            if key in references:
                raise FormatError("duplicate_key", "Duplicate CSV ID", key)
            gender = (
                row[gender_col].strip().lower()
                if gender_col is not None and gender_col < len(row)
                else "unknown"
            )
            gender = config.get("gender_map", {}).get(
                gender, {"m": "male", "f": "female"}.get(gender, gender)
            )
            target = (
                row[target_col]
                if target_col is not None and target_col < len(row)
                else None
            )
            if max(len(row[source_col]), len(target or '')) > MAX_UNIT_CHARACTERS:
                _limit('Unit exceeds 1000000 characters')
            rows.append(row)
            units.append(
                Unit(
                    key,
                    row[source_col],
                    target,
                    speaker=(row[speaker_col] or None)
                    if speaker_col is not None and speaker_col < len(row)
                    else None,
                    gender=gender,
                    order=len(units),
                )
            )
            references[key] = index
        diagnostics = (
            (
                Diagnostic(
                    "mutable_id",
                    "ID and text share a column; repeated export must use the source snapshot",
                    severity="warning",
                ),
            )
            if id_col == source_col
            and target_col is None
            and config.get("id_mode") != "row"
            else ()
        )
        return Document(
            self.format_id, raw, tuple(units), (text, rows, references), diagnostics
        )

    @staticmethod
    def preview_rows(document, limit=5):
        """Detached CSV rows in parsed-unit order, including original row IDs."""
        _, rows, references = document.state
        return [list(rows[references[unit.key]]) for unit in document.units[:limit]]

    def render(self, document, translations, config):
        validate_csv_config(config)
        text, original, references = document.state
        _validate_encoding(text.encoding)
        delimiter = _delimiter(config)
        column = config.get("target_column", config.get("text_column", 0))
        updates = {references[key]: value for key, value in translations.items()}
        trailing_newline = text.content.endswith(('\r', '\n'))
        try:
            _render_budget(original, updates, column, delimiter, text, trailing_newline)
            output = _EncodedOutput(text)
            # CRLF makes csv.writer quote either newline character in a field.
            # The sink then restores the document's record separator.
            writer = csv.writer(output, delimiter=delimiter, lineterminator='\r\n')
            for index, original_row in enumerate(original):
                row = original_row
                if index in updates:
                    row = list(original_row)
                    row.extend([''] * max(0, column + 1 - len(row)))
                    row[column] = updates[index]
                output.trim = index == len(original) - 1 and not trailing_newline
                writer.writerow(row)
            return output.finish()
        except UnicodeError as exc:
            raise FormatError('encoding', 'Translation is not representable in the document encoding') from exc
