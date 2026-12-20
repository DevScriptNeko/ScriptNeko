"""Selective OOXML/ODF cell patches; unrelated ZIP members are not rewritten.

DOM preserves namespace declarations used inside ODF formula attribute values,
comments, styles, drawings and extension elements. No formulas are evaluated.
"""

from copy import deepcopy
import io
import posixpath
import re
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError
import zipfile

from .contracts import FormatError
from .xml_security import validate_xml
from .spreadsheet import (Cell, Sheet, Workbook, MAX_CELLS, MAX_COLUMNS, MAX_ROWS,
                          MAX_CELL_TEXT_UNITS, column_letter)

SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
STRICT_SS = "http://purl.oclc.org/ooxml/spreadsheetml/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STRICT_REL = "http://purl.oclc.org/ooxml/officeDocument/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
ODS_MIME = b"application/vnd.oasis.opendocument.spreadsheet"
MAX_EXPANDED = 128 * 1024 * 1024
MAX_MEMBER = 32 * 1024 * 1024


def _archive(raw):
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        info = archive.infolist()
        if len(info) > 4096 or len({item.filename for item in info}) != len(info):
            raise FormatError("limit", "Workbook contains too many or duplicate ZIP members")
        total = 0
        for item in info:
            total += item.file_size
            if (item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or item.file_size > MAX_MEMBER or total > MAX_EXPANDED
                    or (item.file_size > 1024 * 1024 and item.file_size > max(1, item.compress_size) * 1000)):
                raise FormatError("limit", "Workbook ZIP expansion or compression is outside the supported limits")
        return archive
    except FormatError:
        raise
    except (zipfile.BadZipFile, ValueError) as exc:
        raise FormatError("workbook", "Invalid spreadsheet ZIP container") from exc


def _member(archive, name):
    try:
        return archive.read(name)
    except (KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise FormatError("workbook", "Missing or damaged workbook member", name) from exc


def _xml(raw):
    validate_xml(raw, malformed_code='workbook')
    try:
        return minidom.parseString(raw)
    except FormatError:
        raise
    except (ExpatError, ValueError) as exc:
        raise FormatError("workbook", "Malformed workbook XML") from exc


def _children(node, namespace, local):
    return [child for child in node.childNodes if child.nodeType == Node.ELEMENT_NODE
            and child.namespaceURI == namespace and child.localName == local]


def _desc(node, namespace, local):
    return list(node.getElementsByTagNameNS(namespace, local))


def _text(node):
    if node.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
        return node.data
    return "".join(_text(child) for child in node.childNodes)


def _value(nodes):
    return _text(nodes[0]) if nodes else None


def _address(value):
    match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", value or "")
    if not match:
        raise FormatError("workbook", "Invalid workbook cell address", str(value))
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - 64
    return int(match[2]), column - 1


def _bounds(row, column):
    if not 1 <= row <= MAX_ROWS or not 0 <= column < MAX_COLUMNS:
        raise FormatError("limit", "Workbook data exceeds 100000 rows or 16384 columns")


class _CellText:
    """One budget for all rich-text fragments and virtual ODF whitespace.

    Check virtual runs before allocating them. ZIP/XML byte limits alone cannot
    bound ODF's text:s expansion, and a budget per node would be bypassable.
    """
    def __init__(self):
        self.parts, self.units = [], 0

    def reserve(self, units):
        self.units += units
        if self.units > MAX_CELL_TEXT_UNITS:
            raise FormatError("limit", "Spreadsheet cell text exceeds 32767 UTF-16 code units")

    def append(self, value):
        self.reserve(len(value) + sum(ord(char) > 0xffff for char in value))
        self.parts.append(value)

    def spaces(self, count):
        self.reserve(count)
        self.parts.append(" " * count)

    def value(self):
        return "".join(self.parts)


def _cell_text(value):
    if value is None:
        return None
    result = _CellText()
    result.append(value)
    return result.value()


def _xlsx_text(node, namespace, result):
    # Phonetic guides (rPh/t) annotate Japanese text; they are not the cell value.
    for child in node.childNodes:
        if child.nodeType != Node.ELEMENT_NODE or child.namespaceURI != namespace:
            continue
        if child.localName == "t":
            result.append(_text(child))
        elif child.localName == "r":
            for part in _children(child, namespace, "t"):
                result.append(_text(part))


def _xlsx_string(node, namespace):
    result = _CellText()
    _xlsx_text(node, namespace, result)
    return result.value()


def _xlsx(raw, archive):
    book = _xml(_member(archive, "xl/workbook.xml"))
    namespace = book.documentElement.namespaceURI
    if namespace not in (SS, STRICT_SS):
        raise FormatError("workbook", "Workbook must use a supported SpreadsheetML namespace")
    relation_namespace = STRICT_REL if namespace == STRICT_SS else REL
    rels = _xml(_member(archive, "xl/_rels/workbook.xml.rels"))
    targets, shared_path = {}, None
    for relation in _desc(rels, PKG, "Relationship"):
        if relation.getAttribute("TargetMode") == "External":
            continue
        target = relation.getAttribute("Target")
        path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
        if path.startswith("../"):
            raise FormatError("workbook", "Workbook relationship escapes its ZIP package")
        targets[relation.getAttribute("Id")] = path
        if relation.getAttribute("Type").endswith("/sharedStrings"):
            shared_path = path
    strings = []
    if shared_path is not None or "xl/sharedStrings.xml" in archive.namelist():
        shared = _xml(_member(archive, shared_path or "xl/sharedStrings.xml"))
        for item in _desc(shared, namespace, "si"):
            strings.append(_xlsx_string(item, namespace))
            if len(strings) > MAX_CELLS:
                raise FormatError("limit", "Workbook shared string count exceeds 1000000")
    sheets, paths = [], {}
    cell_count = 0
    for node in _desc(book, namespace, "sheet"):
        name = node.getAttribute("name")
        if not name or name in paths:
            raise FormatError("workbook", "Workbook sheet names must be nonempty and unique")
        path = targets.get(node.getAttributeNS(relation_namespace, "id"))
        if not path:
            raise FormatError("workbook", "Sheet has no internal workbook relationship", name)
        dom = _xml(_member(archive, path))
        sheet = Sheet(name, 0, 0)
        for cell in _desc(dom, namespace, "c"):
            row, column = _address(cell.getAttribute("r"))
            kind = cell.getAttribute("t")
            formula = bool(_children(cell, namespace, "f"))
            if kind == "s":
                try:
                    index = int(_value(_children(cell, namespace, "v")))
                    if index < 0:
                        raise IndexError(index)
                    value = strings[index]
                except (ValueError, TypeError, IndexError) as exc:
                    raise FormatError("workbook", "Invalid shared string index", cell.getAttribute("r")) from exc
            elif kind == "inlineStr":
                text = _CellText()
                for inline in _children(cell, namespace, "is"):
                    _xlsx_text(inline, namespace, text)
                value = text.value()
            else:
                value = _cell_text(_value(_children(cell, namespace, "v")))
                if kind == "b" and value is not None:
                    value = "true" if value == "1" else "false"
            if value is None and not formula:
                continue
            _bounds(row, column)
            cell_count += 1
            if cell_count > MAX_CELLS:
                raise FormatError("limit", "Workbook data exceeds 1000000 cells")
            if (row, column) in sheet.cells:
                raise FormatError("workbook", "Duplicate workbook cell address", cell.getAttribute("r"))
            sheet.cells[(row, column)] = Cell(value, formula)
            sheet.row_count = max(sheet.row_count, row)
            sheet.column_count = max(sheet.column_count, column + 1)
        for merged in _desc(dom, namespace, "mergeCell"):
            try:
                start, end = merged.getAttribute("ref").split(":")
                top, left = _address(start)
                bottom, right = _address(end)
            except ValueError as exc:
                raise FormatError("workbook", "Invalid merged cell range") from exc
            sheet.merged_ranges.append((top, left, bottom, right))
            if len(sheet.merged_ranges) > 4096:
                raise FormatError("limit", "Worksheet exceeds 4096 merged ranges")
        for formula in _desc(dom, namespace, "f"):
            reference = formula.getAttribute("ref")
            if reference:
                limits = reference.split(":")
                top, left = _address(limits[0])
                bottom, right = _address(limits[-1])
                sheet.formula_ranges.append((top, left, bottom, right))
                if len(sheet.formula_ranges) > 4096:
                    raise FormatError("limit", "Worksheet exceeds 4096 formula ranges")
        sheets.append(sheet)
        paths[name] = path
    if not sheets:
        raise FormatError("workbook", "Workbook has no worksheets")
    return Workbook(sheets, {"format_id": "xlsx", "paths": paths})


def _repeat(node, local):
    value = node.getAttributeNS(TABLE, local)
    try:
        result = int(value) if value else 1
    except ValueError as exc:
        raise FormatError("workbook", "Invalid ODF repetition count") from exc
    if not 1 <= result <= 1048576:
        raise FormatError("limit", "ODF repetition count exceeds spreadsheet bounds")
    return result


def _odf_rows(table):
    for child in table.childNodes:
        if child.nodeType != Node.ELEMENT_NODE or child.namespaceURI != TABLE:
            continue
        if child.localName == "table-row":
            yield child
        elif child.localName in {"table-header-rows", "table-rows", "table-row-group"}:
            yield from _odf_rows(child)


def _odf_cells(row):
    return [child for child in row.childNodes if child.nodeType == Node.ELEMENT_NODE
            and child.namespaceURI == TABLE and child.localName in {"table-cell", "covered-table-cell"}]


def _odf_text(node, result):
    if node.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
        result.append(node.data)
        return
    if node.nodeType == Node.ELEMENT_NODE and node.namespaceURI == TEXT:
        if node.localName == "s":
            try:
                count = int(node.getAttributeNS(TEXT, "c") or 1)
            except ValueError as exc:
                raise FormatError("workbook", "Invalid ODF whitespace count") from exc
            if not 1 <= count <= 1000000:
                raise FormatError("limit", "ODF whitespace count exceeds 1000000")
            result.spaces(count)
            return
        if node.localName == "tab":
            result.append("\t")
            return
        if node.localName == "line-break":
            result.append("\n")
            return
    for child in node.childNodes:
        _odf_text(child, result)


def _odf_value(cell):
    kind = cell.getAttributeNS(OFFICE, "value-type")
    paragraphs = _children(cell, TEXT, "p")
    if paragraphs:
        result = _CellText()
        for index, part in enumerate(paragraphs):
            if index:
                result.append("\n")
            _odf_text(part, result)
        return result.value()
    if kind == "string":
        return _cell_text(cell.getAttributeNS(OFFICE, "string-value"))
    attr = {"float": "value", "percentage": "value", "currency": "value", "boolean": "boolean-value",
            "date": "date-value", "time": "time-value"}.get(kind)
    return _cell_text(cell.getAttributeNS(OFFICE, attr)) if attr and cell.hasAttributeNS(OFFICE, attr) else None


def _ods(raw, archive):
    if _member(archive, "mimetype") != ODS_MIME:
        raise FormatError("workbook", "ZIP package is not an OpenDocument spreadsheet")
    dom = _xml(_member(archive, "content.xml"))
    bodies = _desc(dom, OFFICE, "spreadsheet")
    if len(bodies) != 1:
        raise FormatError("workbook", "ODF package must contain one spreadsheet")
    sheets = []
    count = 0
    for table in _children(bodies[0], TABLE, "table"):
        name = table.getAttributeNS(TABLE, "name")
        if not name or any(item.name == name for item in sheets):
            raise FormatError("workbook", "Workbook sheet names must be nonempty and unique")
        sheet = Sheet(name, 0, 0)
        row_number = 1
        for row in _odf_rows(table):
            row_repeat = _repeat(row, "number-rows-repeated")
            column = 0
            populated = []
            for node in _odf_cells(row):
                repeat = _repeat(node, "number-columns-repeated")
                text = _odf_value(node)
                formula = node.hasAttributeNS(TABLE, "formula")
                covered = node.localName == "covered-table-cell"
                column_span = _repeat(node, "number-columns-spanned")
                row_span = _repeat(node, "number-rows-spanned")
                if column_span > 1 or row_span > 1:
                    if len(sheet.merged_ranges) + row_repeat > 4096:
                        raise FormatError("limit", "Worksheet exceeds 4096 merged ranges")
                    for repeated_row in range(row_number, min(row_number + row_repeat, MAX_ROWS + 1)):
                        sheet.merged_ranges.append((repeated_row, column, repeated_row + row_span - 1, column + column_span - 1))
                matrix_columns = _repeat(node, "number-matrix-columns-spanned")
                matrix_rows = _repeat(node, "number-matrix-rows-spanned")
                if formula and (matrix_columns > 1 or matrix_rows > 1):
                    sheet.formula_ranges.append((row_number, column, row_number + matrix_rows - 1, column + matrix_columns - 1))
                    if len(sheet.formula_ranges) > 4096:
                        raise FormatError("limit", "Worksheet exceeds 4096 formula ranges")
                if text not in (None, "") or formula:
                    _bounds(row_number + row_repeat - 1, column + repeat - 1)
                    if count + row_repeat * repeat > MAX_CELLS:
                        raise FormatError("limit", "Workbook data exceeds 1000000 cells")
                    populated.append((column, repeat, Cell(text, formula, covered)))
                    sheet.column_count = max(sheet.column_count, column + repeat)
                elif (text == "" or covered) and column < MAX_COLUMNS and repeat < MAX_COLUMNS:
                    # Explicit empty target cells are retained for rows with data.
                    populated.append((column, repeat, Cell(text, formula, covered)))
                column += repeat
            nonempty = any(item.text not in (None, "") or item.formula for _, _, item in populated)
            if nonempty:
                for repeated_row in range(row_number, row_number + row_repeat):
                    for first, repeat, value in populated:
                        for index in range(first, min(first + repeat, MAX_COLUMNS)):
                            sheet.cells[(repeated_row, index)] = value
                            count += 1
                            if count > MAX_CELLS:
                                raise FormatError("limit", "Workbook data exceeds 1000000 cells")
                sheet.row_count = row_number + row_repeat - 1
            row_number += row_repeat
        sheets.append(sheet)
    if not sheets:
        raise FormatError("workbook", "Workbook has no worksheets")
    return Workbook(sheets, {"format_id": "ods"})


def load_zip_workbook(raw, format_id):
    with _archive(raw) as archive:
        return _xlsx(raw, archive) if format_id == "xlsx" else _ods(raw, archive)


def _qualified(dom, namespace, name, parent, *, attribute=False):
    node, seen = parent, set()
    while node and node.nodeType == Node.ELEMENT_NODE:
        for index in range(node.attributes.length):
            attr = node.attributes.item(index)
            if attr.name == "xmlns" or attr.name.startswith("xmlns:"):
                prefix = attr.name[6:] if attr.name.startswith("xmlns:") else ""
                if prefix not in seen and attr.value == namespace and (prefix or not attribute):
                    return f"{prefix}:{name}" if prefix else name
                seen.add(prefix)
        node = node.parentNode
    # A newly added namespace receives a noncolliding prefix.
    root, number = dom.documentElement, 1
    while root.hasAttribute("xmlns:sn" + str(number)) or "sn" + str(number) in seen:
        number += 1
    prefix = "sn" + str(number)
    root.setAttribute("xmlns:" + prefix, namespace)
    return prefix + ":" + name


def _new(dom, namespace, name, parent):
    return dom.createElementNS(namespace, _qualified(dom, namespace, name, parent))


def _attr(node, namespace, name, value):
    node.setAttributeNS(namespace, _qualified(node.ownerDocument, namespace, name, node, attribute=True), value)


def _write_xlsx(dom, changes):
    namespace = dom.documentElement.namespaceURI
    data = _desc(dom, namespace, "sheetData")
    if len(data) != 1:
        raise FormatError("workbook", "Worksheet must contain one sheetData element")
    data = data[0]
    rows = {int(row.getAttribute("r")): row for row in _children(data, namespace, "row")}
    for (number, column), value in sorted(changes.items()):
        row = rows.get(number)
        if row is None:
            row = _new(dom, namespace, "row", data)
            row.setAttribute("r", str(number))
            following = next((item for item in _children(data, namespace, "row") if int(item.getAttribute("r")) > number), None)
            data.insertBefore(row, following)
            rows[number] = row
        address = column_letter(column) + str(number)
        cells = _children(row, namespace, "c")
        cell = next((item for item in cells if item.getAttribute("r") == address), None)
        if cell is None:
            cell = _new(dom, namespace, "c", row)
            cell.setAttribute("r", address)
            following = next((item for item in cells if _address(item.getAttribute("r"))[1] > column), None)
            row.insertBefore(cell, following)
        for child in list(cell.childNodes):
            if child.nodeType == Node.ELEMENT_NODE and child.namespaceURI == namespace and child.localName in {"f", "v", "is"}:
                cell.removeChild(child)
        cell.setAttribute("t", "inlineStr")
        inline = _new(dom, namespace, "is", cell)
        text = _new(dom, namespace, "t", cell)
        text.setAttributeNS("http://www.w3.org/XML/1998/namespace", "xml:space", "preserve")
        text.appendChild(dom.createTextNode(value))
        inline.appendChild(text)
        # Cell extension list, if present, must remain after the cell value.
        extension = next((item for item in cell.childNodes if item.nodeType == Node.ELEMENT_NODE
                          and item.namespaceURI == namespace and item.localName == "extLst"), None)
        cell.insertBefore(inline, extension)
    dimension = _desc(dom, namespace, "dimension")
    if dimension:
        addresses = [_address(cell.getAttribute("r")) for cell in _desc(dom, namespace, "c")]
        if addresses:
            top, left = min(row for row, _ in addresses), min(column for _, column in addresses)
            bottom, right = max(row for row, _ in addresses), max(column for _, column in addresses)
            dimension[0].setAttribute("ref", f"{column_letter(left)}{top}:{column_letter(right)}{bottom}")


def _split_repeat(node, local, first, position):
    """Isolate one logical repeated row/cell while keeping its original styles."""
    count = _repeat(node, local)
    before, after = position - first, first + count - position - 1
    parent = node.parentNode
    if before:
        preceding = deepcopy(node)
        parent.insertBefore(preceding, node)
        _attr(preceding, TABLE, local, str(before))
    if after:
        following = deepcopy(node)
        parent.insertBefore(following, node.nextSibling)
        _attr(following, TABLE, local, str(after))
    node.removeAttributeNS(TABLE, local) if node.hasAttributeNS(TABLE, local) else None
    return node


def _write_odf(dom, name, changes):
    bodies = _desc(dom, OFFICE, "spreadsheet")
    table = next(item for item in _children(bodies[0], TABLE, "table") if item.getAttributeNS(TABLE, "name") == name)
    row_spans, first = [], 1
    for row in _odf_rows(table):
        count = _repeat(row, "number-rows-repeated")
        row_spans.append((first, count, row))
        first += count
    span_index, previous_row, selected = 0, None, None
    for (row_number, column), value in sorted(changes.items()):
        if row_number != previous_row:
            selected = None
            while span_index < len(row_spans):
                first, count, row = row_spans[span_index]
                if first <= row_number < first + count:
                    selected = _split_repeat(row, "number-rows-repeated", first, row_number)
                    after = first + count - row_number - 1
                    if after:
                        row_spans[span_index] = (row_number + 1, after, selected.nextSibling)
                    else:
                        span_index += 1
                    break
                span_index += 1
            previous_row = row_number
        if selected is None:
            raise FormatError("workbook", "Source row disappeared from ODF snapshot")
        first_column = 0
        cell = None
        for node in _odf_cells(selected):
            repeat = _repeat(node, "number-columns-repeated")
            if first_column <= column < first_column + repeat:
                cell = _split_repeat(node, "number-columns-repeated", first_column, column)
                break
            first_column += repeat
        if cell is None:
            if column > first_column:
                blank = _new(dom, TABLE, "table-cell", selected)
                _attr(blank, TABLE, "number-columns-repeated", str(column - first_column))
                selected.appendChild(blank)
            cell = _new(dom, TABLE, "table-cell", selected)
            selected.appendChild(cell)
        if cell.localName == "covered-table-cell":
            raise FormatError("merged_target", "A translation cannot replace a covered merged cell")
        for local in ("value", "date-value", "time-value", "boolean-value", "string-value", "currency"):
            if cell.hasAttributeNS(OFFICE, local):
                cell.removeAttributeNS(OFFICE, local)
        _attr(cell, OFFICE, "value-type", "string")
        for paragraph in _children(cell, TEXT, "p"):
            cell.removeChild(paragraph)
        # Preserve drawings, annotations and other nontext children on this cell.
        for line in value.split("\n"):
            paragraph = _new(dom, TEXT, "p", cell)
            for index, part in enumerate(re.split(r"( +|\t)", line)):
                if part == "\t":
                    paragraph.appendChild(_new(dom, TEXT, "tab", paragraph))
                elif part.startswith(" "):
                    space = _new(dom, TEXT, "s", paragraph)
                    if len(part) > 1:
                        _attr(space, TEXT, "c", str(len(part)))
                    paragraph.appendChild(space)
                elif part:
                    paragraph.appendChild(dom.createTextNode(part))
            cell.appendChild(paragraph)


def write_zip_workbook(raw, workbook, sheet_name, changes):
    format_id = workbook.state["format_id"]
    path = workbook.state["paths"][sheet_name] if format_id == "xlsx" else "content.xml"
    with _archive(raw) as archive:
        dom = _xml(_member(archive, path))
        _write_xlsx(dom, changes) if format_id == "xlsx" else _write_odf(dom, sheet_name, changes)
        patched = dom.toxml(encoding="utf-8")
        if len(patched) > MAX_MEMBER:
            raise FormatError("limit", "Rendered worksheet exceeds 32 MiB")
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as result:
            result.comment = archive.comment
            for info in archive.infolist():
                result.writestr(info, patched if info.filename == path else _member(archive, info.filename))
        return output.getvalue()
