# SPDX-License-Identifier: GPL-3.0-only
"""Independent, bounded BIFF8 cached-value reader; never executes formulas.

Record layouts come from Microsoft's public [MS-XLS] specification, not another
reader's implementation. The companion writer retains records it does not edit.
This reader exposes worksheet values, merges and formatting defaults only; it is
not an Excel calculation or display-formatting engine.

Primary specification: https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/
Relevant structures: SST/XLUnicodeRichExtendedString, Formula/FormulaValue,
String, RkNumber, Row, ColInfo, XF, Format, Date1904 and MergeCells.
"""

from datetime import datetime, timedelta
import math
import re
import struct

from .contracts import FormatError
from .spreadsheet import Cell, Sheet, MAX_CELLS, MAX_CELL_TEXT_UNITS

BOF, EOF, SST, CONTINUE = 0x0809, 0x000A, 0x00FC, 0x003C
FORMULA, STRING = 0x0006, 0x0207
CELL_KINDS = {0x00FD, FORMULA, 0x0201, 0x0203, 0x0204, 0x0205, 0x027E}
RANGE_FORMULAS = {0x0221, 0x04BC, 0x0236}
ERRORS = {0x00: "#NULL!", 0x07: "#DIV/0!", 0x0F: "#VALUE!", 0x17: "#REF!",
          0x1D: "#NAME?", 0x24: "#NUM!", 0x2A: "#N/A", 0x2B: "#GETTING_DATA"}
# Built-in Excel international date/time slots, also used when no Format record
# is emitted. Explicit Format records take priority over this default table.
DATE_FORMATS = frozenset((*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)))


def _bad(message):
    raise FormatError("workbook", message)


def _u16(value, offset=0):
    return struct.unpack_from("<H", value, offset)[0]


def _u32(value, offset=0):
    return struct.unpack_from("<I", value, offset)[0]


class UnicodeCursor:
    """Read BIFF strings across CONTINUE boundaries without losing metadata."""
    def __init__(self, records, position=0):
        if not records or position > len(records[0].body):
            _bad("Truncated BIFF Unicode header")
        self.records, self.index, self.position = records, 0, position

    def advance(self):
        self.index += 1
        self.position = 0
        if self.index >= len(self.records):
            _bad("Truncated BIFF string continuation")

    def read(self, size):
        value = bytearray()
        while size:
            available = len(self.records[self.index].body) - self.position
            if not available:
                self.advance()
                continue
            take = min(size, available)
            value.extend(self.records[self.index].body[self.position:self.position + take])
            self.position += take
            size -= take
        return bytes(value)

    def string(self, *, extended=False):
        length = _u16(self.read(2))
        flags = self.read(1)[0]
        if length > MAX_CELL_TEXT_UNITS:
            raise FormatError("limit", "BIFF text exceeds 32767 UTF-16 code units")
        if flags & ~(0x0D if extended else 1):
            _bad("Unsupported BIFF Unicode string flags")
        rich = _u16(self.read(2)) if flags & 8 else 0
        phonetic = _u32(self.read(4)) if flags & 4 else 0
        plain = not flags & 12
        encoded = bytearray()
        remaining = length
        while remaining:
            width = 2 if flags & 1 else 1
            available = (len(self.records[self.index].body) - self.position) // width
            take = min(remaining, available)
            chunk = self.read(take * width)
            encoded.extend(chunk if width == 2 else chunk.decode("latin-1").encode("utf-16-le"))
            remaining -= take
            if remaining:
                if self.position != len(self.records[self.index].body):
                    _bad("BIFF continuation splits a UTF-16 code unit")
                self.advance()
                flags = self.read(1)[0]
                if flags & ~1:
                    _bad("Invalid BIFF character continuation flag")
        # Formatting and phonetic guides are annotations, not dialogue text.
        previous = -1
        for _ in range(rich):
            start = _u16(self.read(4))
            if start < previous or start > length:
                _bad("Invalid BIFF rich text run")
            previous = start
        self.read(phonetic)
        try:
            return encoded.decode("utf-16-le"), plain
        except UnicodeError as exc:
            raise FormatError("workbook", "Invalid Unicode in BIFF string") from exc

    def finish(self):
        if self.index != len(self.records) - 1 or self.position != len(self.records[-1].body):
            _bad("Unexpected data after BIFF string")


class SstCursor(UnicodeCursor):
    def __init__(self, records):
        super().__init__(records, 8)

    def entries(self, count):
        for index in range(count):
            if self.position == len(self.records[self.index].body):
                self.advance()
            location = (self.index, self.position + 4)
            value, plain = self.string(extended=True)
            yield index, location, value, plain
        self.finish()

    def strings(self, count):
        """Writer index: rich/phonetic strings cannot replace a plain literal."""
        locations, plain_strings = [], {}
        for index, location, value, plain in self.entries(count):
            locations.append(location)
            if plain:
                plain_strings.setdefault(value, index)
        return locations, plain_strings


def _continued(records, index):
    end = index + 1
    while end < len(records) and records[end].kind == CONTINUE:
        end += 1
    return records[index:end], end


def _one_string(records, index, position=0):
    pieces, end = _continued(records, index)
    cursor = UnicodeCursor(pieces, position)
    value, _ = cursor.string()
    cursor.finish()
    return value, end


def _format_sections(value):
    """Tokenize display formats, excluding quoted/escaped literals and metadata."""
    sections, tokens, condition = [], [], None
    index = 0
    while index < len(value):
        character = value[index]
        if character == '"':
            end = value.find('"', index + 1)
            if end < 0:
                _bad("Unterminated quote in BIFF number format")
            index = end + 1
            continue
        if character in "\\_*":
            if index + 1 >= len(value):
                _bad("Unterminated escape in BIFF number format")
            index += 2
            continue
        if character == "[":
            end = value.find("]", index + 1)
            if end < 0:
                _bad("Unterminated bracket in BIFF number format")
            bracket = value[index + 1:end].lower()
            if re.fullmatch(r"[hms]+", bracket):
                tokens.extend(bracket)
            elif bracket.startswith(("<", ">", "=")):
                parsed = re.fullmatch(r"(<=|>=|<>|<|>|=)([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)", bracket)
                if not parsed or condition is not None:
                    _bad("Unsupported conditional BIFF number format")
                condition = (parsed[1], float(parsed[2]))
                if not math.isfinite(condition[1]):
                    _bad("Invalid BIFF number format condition")
            index = end + 1
            continue
        if character == ";":
            sections.append(("".join(tokens).lower(), condition))
            tokens, condition = [], None
        else:
            tokens.append(character)
        index += 1
    sections.append(("".join(tokens).lower(), condition))
    if len(sections) > 4:
        _bad("BIFF number format has too many sections")
    return sections


def _is_date_format(sections, value):
    numeric = sections[:3]
    if any(condition is not None for _, condition in numeric):
        selected = ""
        for tokens, condition in numeric:
            if condition is None:
                selected = tokens
                break
            operator, bound = condition
            passed = {"<": value < bound, ">": value > bound, "=": value == bound,
                      "<=": value <= bound, ">=": value >= bound, "<>": value != bound}[operator]
            if passed:
                selected = tokens
                break
    else:
        choice = 1 if value < 0 and len(numeric) > 1 else 2 if value == 0 and len(numeric) > 2 else 0
        selected = numeric[choice][0]
    # General contains a literal 'e'; only date/time tokens are relevant here.
    selected = selected.replace("general", "")
    return bool(re.search("[ymdhs]", selected))


def _number(value, format_id, custom_formats, datemode):
    if not math.isfinite(value):
        _bad("BIFF numeric value is not finite")
    date = _is_date_format(custom_formats[format_id], value) if format_id in custom_formats else format_id in DATE_FORMATS
    if not date:
        return str(int(value)) if value.is_integer() else str(value)
    # Excel's 1900 calendar includes a nonexistent 29 February. Keep the prior
    # adapter's normalized ISO policy: serials 59 and 60 both become 28 February.
    epoch = datetime(1904, 1, 1) if datemode else datetime(1899, 12, 31)
    days = math.floor(value)
    milliseconds = round((value - days) * 86400000)
    if not datemode and days >= 60:
        days -= 1
    try:
        return (epoch + timedelta(days=days, milliseconds=milliseconds)).isoformat()
    except (OverflowError, ValueError) as exc:
        raise FormatError("workbook", "BIFF date lies outside the supported calendar") from exc


def _rk(raw):
    bits = _u32(raw)
    if bits & 2:
        value = float(struct.unpack("<i", raw)[0] >> 2)
    else:
        value = struct.unpack("<d", struct.pack("<II", 0, bits & 0xFFFFFFFC))[0]
    return value / 100 if bits & 1 else value


def _globals(records):
    if len(records[0].body) < 4 or _u16(records[0].body, 2) != 5:
        _bad("BIFF workbook must begin with a Globals substream")
    strings, formats, xfs, datemode, found_sst = [], {}, [], 0, False
    index = 1
    while index < len(records) and records[index].kind != EOF:
        item = records[index]
        body = item.body
        if item.kind == BOF:
            _bad("Unexpected nested BIFF Globals substream")
        if item.kind == SST:
            if found_sst or len(body) < 8:
                _bad("Missing or duplicate BIFF shared string header")
            total, unique = struct.unpack_from("<II", body)
            if unique > MAX_CELLS or total > MAX_CELLS:
                raise FormatError("limit", "Workbook shared string count exceeds 1000000")
            if unique > total:
                _bad("BIFF shared string reference count is inconsistent")
            pieces, index = _continued(records, index)
            strings = [value for _, _, value, _ in SstCursor(pieces).entries(unique)]
            found_sst = True
            continue
        if item.kind == 0x00E0:
            if len(body) != 20:
                _bad("Invalid BIFF8 XF record")
            xfs.append(_u16(body, 2))
        elif item.kind == 0x041E:
            if len(body) < 5:
                _bad("Truncated BIFF Format record")
            format_id = _u16(body)
            value, index = _one_string(records, index, 2)
            if not value or len(value) > 255 or format_id in formats:
                _bad("Invalid or duplicate BIFF number format")
            formats[format_id] = _format_sections(value)
            continue
        elif item.kind == 0x0022:
            if len(body) != 2 or _u16(body) not in (0, 1):
                _bad("Invalid BIFF date system")
            datemode = _u16(body)
        index += 1
    if index == len(records):
        _bad("BIFF Globals substream has no EOF")
    return strings, formats, xfs, datemode


def read_worksheets(records, offsets):
    """Return sparse worksheets and XF defaults for the preserving writer."""
    strings, formats, xfs, datemode = _globals(records)
    indexes = {record.origin: index for index, record in enumerate(records)}
    sheets, defaults = [], {}
    for name, origin in offsets.items():
        index = indexes[origin]
        if _u16(records[index].body, 2) != 0x0010:
            continue  # Chart and macro substreams remain opaque and preserved.
        sheet = Sheet(name, 0, 0)
        rows, columns, seen, depth, pending = {}, {}, set(), 1, None

        def xf_format(xf):
            if xf >= len(xfs):
                _bad("BIFF cell refers to a missing XF record")
            return xfs[xf]

        def store(row, column, xf, text, formula=False):
            if row >= 65536 or column >= 256:
                raise FormatError("limit", "BIFF8 worksheet exceeds 65536 rows or 256 columns")
            xf_format(xf)
            address = (row + 1, column)
            if address in seen:
                _bad("Duplicate BIFF worksheet cell")
            seen.add(address)
            sheet.row_count = max(sheet.row_count, row + 1)
            sheet.column_count = max(sheet.column_count, column + 1)
            if text is not None or formula:
                sheet.cells[address] = Cell(text, formula)

        index += 1
        while index < len(records):
            item = records[index]
            body, kind = item.body, item.kind
            if kind == BOF:
                if pending is not None:
                    _bad("BIFF formula string result is missing")
                depth += 1
            elif kind == EOF:
                depth -= 1
                if depth == 0:
                    break
            if depth != 1 or kind in (BOF, EOF):
                index += 1
                continue
            if pending is not None and kind not in RANGE_FORMULAS | {STRING}:
                _bad("BIFF formula string result is missing")
            if kind in CELL_KINDS:
                if len(body) < 6:
                    _bad("Truncated BIFF cell record")
                row, column, xf = struct.unpack_from("<HHH", body)
                format_id = xf_format(xf)
                text, formula = None, kind == FORMULA
                if kind == 0x00FD:
                    if len(body) != 10 or _u32(body, 6) >= len(strings):
                        _bad("BIFF cell refers to a missing shared string")
                    text = strings[_u32(body, 6)]
                elif kind == 0x0204:
                    text, next_index = _one_string(records, index, 6)
                    index = next_index - 1
                elif kind == 0x0203:
                    if len(body) != 14:
                        _bad("Invalid BIFF Number record")
                    text = _number(struct.unpack_from("<d", body, 6)[0], format_id, formats, datemode)
                elif kind == 0x027E:
                    if len(body) != 10:
                        _bad("Invalid BIFF RK record")
                    text = _number(_rk(body[6:10]), format_id, formats, datemode)
                elif kind == 0x0205:
                    if len(body) != 8 or body[7] not in (0, 1) or not body[7] and body[6] not in (0, 1):
                        _bad("Invalid BIFF Boolean/error record")
                    text = ERRORS.get(body[6], "#ERROR") if body[7] else "true" if body[6] else "false"
                elif kind == 0x0201:
                    if len(body) != 6:
                        _bad("Invalid BIFF Blank record")
                elif kind == FORMULA:
                    if len(body) < 22 or 22 + _u16(body, 20) > len(body):
                        _bad("Truncated BIFF Formula record")
                    result = body[6:14]
                    if result[6:8] != b"\xff\xff":
                        text = _number(struct.unpack("<d", result)[0], format_id, formats, datemode)
                    elif result[0] == 0:
                        pending = (row + 1, column)
                    elif result[0] == 1 and result[2] in (0, 1):
                        text = "true" if result[2] else "false"
                    elif result[0] == 2:
                        text = ERRORS.get(result[2], "#ERROR")
                    elif result[0] == 3:
                        text = ""
                    else:
                        _bad("Unsupported BIFF Formula cached value")
                store(row, column, xf, text, formula)
            elif kind == STRING:
                if pending is None:
                    _bad("BIFF String record has no formula")
                text, next_index = _one_string(records, index)
                sheet.cells[pending] = Cell(text, True)
                pending = None
                index = next_index - 1
            elif kind in (0x00BD, 0x00BE):
                width = 6 if kind == 0x00BD else 2
                if len(body) < 6 or (len(body) - 6) % width:
                    _bad("Invalid BIFF multiple-cell record")
                row, first = struct.unpack_from("<HH", body)
                count = (len(body) - 6) // width
                if not count or _u16(body, len(body) - 2) != first + count - 1:
                    _bad("Inconsistent BIFF multiple-cell columns")
                for part in range(count):
                    at = 4 + part * width
                    xf = _u16(body, at)
                    text = _number(_rk(body[at + 2:at + 6]), xf_format(xf), formats, datemode) if width == 6 else None
                    store(row, first + part, xf, text)
            elif kind == 0x0208:
                if len(body) != 16 or _u16(body, 2) > 255 or _u16(body, 4) > 256 or _u16(body, 2) > _u16(body, 4):
                    _bad("Invalid BIFF Row record")
                if body[12] & 0x80:
                    xf = _u16(body, 14) & 0x0FFF
                    xf_format(xf)
                    rows[_u16(body)] = xf
            elif kind == 0x007D:
                if len(body) != 12:
                    _bad("Invalid BIFF ColInfo record")
                first, last, _, xf = struct.unpack_from("<HHHH", body)
                # Col256U permits 256 as the default formatting for columns
                # exposed by deletion; it is metadata, never an actual cell.
                if first > last or last > 256:
                    _bad("Invalid BIFF ColInfo column range")
                xf_format(xf)
                columns.update(dict.fromkeys(range(first, last + 1), xf))
            elif kind in RANGE_FORMULAS:
                if len(body) < 6:
                    _bad("Truncated BIFF formula range")
                top, bottom, left, right = struct.unpack_from("<HHBB", body)
                if top > bottom or left > right:
                    _bad("Invalid BIFF formula range")
                sheet.formula_ranges.append((top + 1, left, bottom + 1, right))
            elif kind == 0x00E5:
                if len(body) < 2 or len(body) != 2 + _u16(body) * 8:
                    _bad("Invalid BIFF merged-cell list")
                for at in range(2, len(body), 8):
                    top, bottom, left, right = struct.unpack_from("<HHHH", body, at)
                    if top > bottom or left > right or right >= 256:
                        _bad("Invalid BIFF merged-cell range")
                    sheet.merged_ranges.append((top + 1, left, bottom + 1, right))
                    sheet.row_count = max(sheet.row_count, bottom + 1)
                    sheet.column_count = max(sheet.column_count, right + 1)
            elif kind == 0x0200:
                if len(body) != 14:
                    _bad("Invalid BIFF worksheet dimensions")
                first, last, left, right = struct.unpack_from("<IIHH", body)
                if first > last or last > 65536 or left > right or right > 256:
                    raise FormatError("limit", "BIFF8 worksheet dimensions exceed format limits")
            elif kind == 0x00D6:
                raise FormatError("unsupported_cell", "Legacy BIFF RString cells are not supported; save as BIFF8 XLS or XLSX")
            index += 1
        if depth or pending is not None:
            _bad("Unterminated BIFF worksheet or formula string")
        sheets.append(sheet)
        defaults[name] = {"rows": rows, "columns": columns,
                          "fallback": columns.get(256, 15 if len(xfs) > 15 else 0)}
    if not sheets:
        _bad("Workbook has no worksheets")
    return sheets, defaults
