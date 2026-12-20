"""Column mapping shared by workbook formats, without format conversion.

Rows are physical, one-based spreadsheet rows; columns are zero-based. Reading
and writing stay adapter-owned so unrelated workbook parts remain intact.
"""

from dataclasses import dataclass, field
from typing import Any

from .contracts import Diagnostic, Document, FormatError, Unit

WORKBOOK_FORMATS = frozenset({"xlsx", "xls", "ods"})
MAX_ROWS = 100000
MAX_COLUMNS = 16384
MAX_CELLS = 1000000
MAX_CELL_TEXT_UNITS = 32767


@dataclass(frozen=True)
class Cell:
    text: str | None = None
    formula: bool = False
    covered: bool = False


@dataclass
class Sheet:
    name: str
    row_count: int
    column_count: int
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)
    merged_ranges: list[tuple[int, int, int, int]] = field(default_factory=list)
    formula_ranges: list[tuple[int, int, int, int]] = field(default_factory=list)

    def cell(self, row, column):
        for top, left, bottom, right in self.merged_ranges:
            if top <= row <= bottom and left <= column <= right and (row, column) != (top, left):
                return Cell(covered=True)
        value = self.cells.get((row, column), Cell())
        for top, left, bottom, right in self.formula_ranges:
            if top <= row <= bottom and left <= column <= right:
                return Cell(value.text, formula=True, covered=value.covered)
        return value


@dataclass
class Workbook:
    sheets: list[Sheet]
    state: Any = field(repr=False)


@dataclass(frozen=True)
class WorkbookState:
    workbook: Workbook
    sheet_name: str
    references: dict[str, int]
    config: dict


def column_letter(index):
    result = ""
    while index >= 0:
        index, digit = divmod(index, 26)
        result = chr(65 + digit) + result
        index -= 1
    return result


def validate_spreadsheet_config(config, *, require_sheet=True, format_id=None):
    if not isinstance(config, dict):
        raise FormatError("recipe", "Workbook configuration must be an object")
    known = {
        "sheet_name", "has_header", "header_row", "start_row", "id_mode",
        "id_column", "text_column", "speaker_column", "gender_column",
        "target_column", "gender_map", "skip_existing_targets",
    }
    unknown = set(config) - known
    if unknown:
        raise FormatError("recipe", "Unknown workbook option", "config." + sorted(unknown)[0])
    name = config.get("sheet_name")
    if (require_sheet or name is not None) and (not isinstance(name, str) or not name):
        raise FormatError("recipe", "Select a workbook sheet explicitly", "config.sheet_name")
    if require_sheet:
        required = ["text_column", "gender_column"]
        if config.get("id_mode", "column") == "column":
            required.append("id_column")
        for key in required:
            if key not in config:
                raise FormatError("recipe", "Workbook mapping option is required", "config." + key)
    for key in ("has_header", "skip_existing_targets"):
        if key in config and type(config[key]) is not bool:
            raise FormatError("recipe", "Option must be boolean", "config." + key)
    header = config.get("header_row", 1)
    start = config.get("start_row", header + 1 if config.get("has_header", False) else 1)
    max_row = 65536 if format_id == "xls" else MAX_ROWS
    for key, value in (("header_row", header), ("start_row", start)):
        if type(value) is not int or not 1 <= value <= max_row:
            raise FormatError("recipe", "Row must be a one-based integer within the format limits", "config." + key)
    if config.get("has_header", False) and start <= header:
        raise FormatError("recipe", "Data must start after the header row", "config.start_row")
    if config.get("id_mode", "column") not in ("column", "row"):
        raise FormatError("recipe", "ID mode must be column or row", "config.id_mode")
    max_column = 256 if format_id == "xls" else MAX_COLUMNS
    for key in ("id_column", "text_column", "speaker_column", "gender_column", "target_column"):
        value = config.get(key)
        if key in ("speaker_column", "gender_column") and value is None:
            continue
        if key not in config:
            continue
        if type(value) is not int or not 0 <= value < max_column:
            raise FormatError("recipe", "Column must be a zero-based integer within the format limits", "config." + key)
    mapping = config.get("gender_map", {})
    if not isinstance(mapping, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in mapping.items()):
        raise FormatError("recipe", "Gender mapping must map text to text", "config.gender_map")
    return {**config, "has_header": config.get("has_header", False), "header_row": header,
            "start_row": start, "id_mode": config.get("id_mode", "column"),
            "id_column": config.get("id_column", 0), "text_column": config.get("text_column", 0)}


def _driver(format_id):
    if format_id == "xls":
        from .xls_workbook import load_xls, write_xls
        return load_xls, write_xls
    if format_id in {"xlsx", "ods"}:
        from .zip_workbook import load_zip_workbook, write_zip_workbook
        return lambda raw: load_zip_workbook(raw, format_id), write_zip_workbook
    raise FormatError("unknown_format", "Unknown workbook format", str(format_id))


def _selected(workbook, name):
    if name is None and workbook.sheets:
        return workbook.sheets[0]
    sheet = next((sheet for sheet in workbook.sheets if sheet.name == name), None)
    if sheet is None:
        raise FormatError("sheet", "Selected sheet is not present in the workbook", str(name or ""))
    return sheet


def inspect_spreadsheet(raw, format_id, config, offset=0, limit=10):
    """Return bounded, detached raw grid data; never evaluates workbook formulas."""
    if not isinstance(raw, bytes) or len(raw) > 64 * 1024 * 1024:
        raise FormatError("limit", "Workbook must be bytes up to 64 MiB")
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise FormatError("recipe", "Grid offset must be nonnegative and limit must be between 1 and 100")
    normalized = validate_spreadsheet_config(config, require_sheet=False, format_id=format_id)
    read, _ = _driver(format_id)
    workbook = read(raw)
    sheet = _selected(workbook, normalized.get("sheet_name"))
    if sheet.column_count > 256:
        raise FormatError("limit", "Workbook grid preview supports up to 256 columns; use a narrower source worksheet")
    first = normalized["start_row"]
    total = max(0, sheet.row_count - first + 1)
    columns = []
    for index in range(sheet.column_count):
        letter = column_letter(index)
        label = sheet.cell(normalized["header_row"], index).text if normalized["has_header"] else None
        columns.append({"index": index, "letter": letter, "label": label or letter})
    rows = [{"row_number": row, "cells": [sheet.cell(row, column).text or "" for column in range(sheet.column_count)]}
            for row in range(first + offset, min(sheet.row_count + 1, first + offset + limit))]
    return {"sheets": [{"name": item.name, "row_count": item.row_count, "column_count": item.column_count}
                       for item in workbook.sheets], "selected_sheet": sheet.name,
            "columns": columns, "rows": rows, "total_rows": total, "offset": offset, "limit": limit,
            "truncated": offset + len(rows) < total}


class SpreadsheetFormat:
    api_version = 1

    def __init__(self, format_id):
        if format_id not in WORKBOOK_FORMATS:
            raise ValueError("Unsupported workbook format")
        self.format_id = format_id

    def parse(self, raw, config):
        normalized = validate_spreadsheet_config(config, format_id=self.format_id)
        read, _ = _driver(self.format_id)
        workbook = read(raw)
        sheet = _selected(workbook, normalized["sheet_name"])
        units, references = [], {}
        for row in range(normalized["start_row"], sheet.row_count + 1):
            source = sheet.cell(row, normalized["text_column"])
            if source.text in (None, "") or source.covered:
                continue
            key = f"row:{row}" if normalized["id_mode"] == "row" else (sheet.cell(row, normalized["id_column"]).text or "").strip()
            if not key:
                raise FormatError("key", "Workbook ID is empty", f"{sheet.name}!{row}")
            if key in references:
                raise FormatError("duplicate_key", "Duplicate workbook ID", key)
            gender_col, speaker_col = normalized.get("gender_column"), normalized.get("speaker_column")
            gender = (sheet.cell(row, gender_col).text or "unknown").strip().lower() if gender_col is not None else "unknown"
            gender = normalized.get("gender_map", {}).get(gender, {"m": "male", "f": "female"}.get(gender, gender))
            target_col = normalized.get("target_column")
            target = sheet.cell(row, target_col).text if target_col is not None else None
            units.append(Unit(key, source.text, target, speaker=(sheet.cell(row, speaker_col).text or None)
                              if speaker_col is not None else None, gender=gender, order=len(units)))
            references[key] = row
        warning = (Diagnostic("mutable_id", "ID and text share a column; repeated export must use the source snapshot", severity="warning"),) if (
            normalized["id_mode"] == "column" and normalized["id_column"] == normalized["text_column"]
            and "target_column" not in normalized) else ()
        return Document(self.format_id, raw, tuple(units), WorkbookState(workbook, sheet.name, references, normalized), warning)

    @staticmethod
    def preview_rows(document, limit=5):
        state = document.state
        sheet = _selected(state.workbook, state.sheet_name)
        return [[sheet.cell(state.references[unit.key], column).text or "" for column in range(sheet.column_count)]
                for unit in document.units[:limit]]

    def render(self, document, translations, config):
        normalized = validate_spreadsheet_config(config, format_id=self.format_id)
        state = document.state
        if normalized != state.config:
            raise FormatError("recipe", "Export mapping must match the parsed source snapshot")
        sheet = _selected(state.workbook, state.sheet_name)
        column = normalized.get("target_column", normalized["text_column"])
        changes = {}
        for key, value in translations.items():
            row = state.references[key]
            target = sheet.cell(row, column)
            if target.formula:
                raise FormatError("formula_target", "A translation cannot replace a formula cell", f"{sheet.name}!{column_letter(column)}{row}")
            if target.covered:
                raise FormatError("merged_target", "A translation cannot replace a covered merged cell", f"{sheet.name}!{column_letter(column)}{row}")
            try:
                encoded = value.encode("utf-16-le")
            except UnicodeError as exc:
                raise FormatError("text", "Spreadsheet translation contains an invalid Unicode surrogate", key) from exc
            if self.format_id in {"xlsx", "ods"} and any(ord(character) < 32 and character not in "\t\n\r"
                                                        or ord(character) in {0xFFFE, 0xFFFF} for character in value):
                raise FormatError("text", "Spreadsheet translation contains invalid XML text characters", key)
            if len(encoded) // 2 > MAX_CELL_TEXT_UNITS:
                raise FormatError("limit", "Spreadsheet text exceeds 32767 UTF-16 code units", key)
            changes[(row, column)] = value
        _, write = _driver(self.format_id)
        return write(document.raw, state.workbook, sheet.name, changes)
