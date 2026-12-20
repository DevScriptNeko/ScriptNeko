"""Workbook round trips exercise real containers without network/provider calls."""

import io
import struct
import unittest
from xml.etree import ElementTree as ET
import zipfile

import olefile
import xlrd
import xlwt

from scriptneko.formats import FormatError
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.spreadsheet import inspect_spreadsheet, validate_spreadsheet_config

SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
CONFIG = {"sheet_name": "Dialogues", "has_header": True, "id_column": 0, "text_column": 2,
          "speaker_column": 1, "gender_column": 3, "target_column": 4}


def package(members):
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in members.items():
            archive.writestr(name, value)
    return target.getvalue()


def xlsx(rows=None):
    rows = rows or [["ID", "Speaker", "Source", "Gender", "Target"],
                    ["one", "A", "Hello", "f", "existing"], ["two", "B", "World", "m", ""]]
    sheet = ET.Element("worksheet", xmlns=SS)
    ET.SubElement(sheet, "dimension", ref="A1:F3")
    data = ET.SubElement(sheet, "sheetData")
    for index, values in enumerate(rows, 1):
        row = ET.SubElement(data, "row", r=str(index))
        for column, value in enumerate(values):
            node = ET.SubElement(row, "c", r=chr(65 + column) + str(index), t="inlineStr", s="1")
            ET.SubElement(ET.SubElement(node, "is"), "t").text = value
        formula = ET.SubElement(row, "c", r="F" + str(index), s="1")
        ET.SubElement(formula, "f").text = "SUM(1,2)"
        ET.SubElement(formula, "v").text = "3"
    return package({
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>',
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{SS}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Dialogues" sheetId="1" r:id="rId1"/><sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": ET.tostring(sheet),
        "xl/worksheets/sheet2.xml": f'<worksheet xmlns="{SS}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Keep me</t></is></c><c r="B1"><f>SUM(2,3)</f><v>5</v></c></row></sheetData></worksheet>',
        "xl/styles.xml": b'<styles>untouched custom styles</styles>',
        "xl/media/image1.png": b"untouched image bytes",
    })


def ods(*, repeated=False):
    dom = ET.Element("{" + OFFICE + "}document-content", {"xmlns:of": "urn:oasis:names:tc:opendocument:xmlns:of:1.2"})
    body = ET.SubElement(dom, "{" + OFFICE + "}body")
    book = ET.SubElement(body, "{" + OFFICE + "}spreadsheet")
    table = ET.SubElement(book, "{" + TABLE + "}table", {"{" + TABLE + "}name": "Dialogues"})
    rows = [["ID", "Speaker", "Source", "Gender", "Target"],
            ["one", "A", "Hello", "f", "existing"], ["two", "B", "World", "m", ""]]
    for values in rows:
        row = ET.SubElement(table, "{" + TABLE + "}table-row")
        if repeated and values[0] == "two":
            row.set("{" + TABLE + "}number-rows-repeated", "2")
        for value in values:
            cell = ET.SubElement(row, "{" + TABLE + "}table-cell", {"{" + OFFICE + "}value-type": "string", "{" + TABLE + "}style-name": "Dialogue"})
            ET.SubElement(cell, "{" + TEXT + "}p").text = value
        formula = ET.SubElement(row, "{" + TABLE + "}table-cell", {"{" + TABLE + "}formula": "of:=SUM([.A1:.B1])", "{" + OFFICE + "}value-type": "float", "{" + OFFICE + "}value": "3"})
        ET.SubElement(formula, "{" + TEXT + "}p").text = "3"
    blank = ET.SubElement(table, "{" + TABLE + "}table-row", {"{" + TABLE + "}number-rows-repeated": "1000000"})
    ET.SubElement(blank, "{" + TABLE + "}table-cell", {"{" + TABLE + "}number-columns-repeated": "16384"})
    notes = ET.SubElement(book, "{" + TABLE + "}table", {"{" + TABLE + "}name": "Notes"})
    row = ET.SubElement(notes, "{" + TABLE + "}table-row")
    cell = ET.SubElement(row, "{" + TABLE + "}table-cell", {"{" + OFFICE + "}value-type": "string"})
    ET.SubElement(cell, "{" + TEXT + "}p").text = "Keep me"
    return package({"mimetype": b"application/vnd.oasis.opendocument.spreadsheet", "content.xml": ET.tostring(dom),
                    "styles.xml": b"untouched styles", "Pictures/cover.png": b"untouched picture"})


def xls(*, long=False, rows=2):
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Dialogues")
    style = xlwt.easyxf("font: bold on, colour red; pattern: pattern solid, fore_colour yellow;")
    for column, value in enumerate(["ID", "Speaker", "Source", "Gender", "Target"]):
        sheet.write(0, column, value)
    for row in range(1, rows + 1):
        values = ["one" if row == 1 else "two" if row == 2 else str(row), "A", "Ł" * 10000 if long and row == 1 else "Hello", "f", "existing" if row == 1 else ""]
        for column, value in enumerate(values):
            sheet.write(row, column, value, style)
        sheet.write(row, 5, xlwt.Formula("SUM(1,2)"))
    notes = workbook.add_sheet("Notes")
    notes.write(0, 0, "Keep me")
    notes.write(0, 1, xlwt.Formula("SUM(2,3)"))
    target = io.BytesIO()
    workbook.save(target)
    return target.getvalue()


def biff_records(raw):
    with olefile.OleFileIO(io.BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT) as container:
        stream = container.openstream("Workbook").read()
    result, position = [], 0
    while position + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, position)
        if not kind and not size:
            break
        result.append((position, kind, stream[position + 4:position + 4 + size]))
        position += size + 4
    return result


def indexed_xls():
    """Independent BIFF fixture with real row blocks, INDEX and DBCELL pointers."""
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Dialogues")
    for row in range(70):
        for column, value in enumerate([str(row), "A", "Hello", "f", "", 42, 43]):
            sheet.write(row, column, value)
    target = io.BytesIO()
    workbook.save(target)
    records = biff_records(target.getvalue())
    sheet_start = next(struct.unpack_from("<I", body)[0] for _, kind, body in records if kind == 0x85)
    globals_ = [(kind, body) for position, kind, body in records if position < sheet_start]
    rows = [(position, body) for position, kind, body in records if position >= sheet_start and kind == 0x208]
    cell_kinds = {0xFD, 0x201, 0x203, 0x205, 0x27E, 0xBE, 0xBD}
    cells = [(position, kind, body) for position, kind, body in records if position >= sheet_start and kind in cell_kinds]
    prefix = [(kind, body) for position, kind, body in records if sheet_start <= position < rows[0][0]]
    suffix = [(kind, body) for position, kind, body in records if position > cells[-1][0]]
    pack = lambda kind, body: struct.pack("<HH", kind, len(body)) + body
    globals_size = sum(len(body) + 4 for _, body in globals_)
    for index, (kind, body) in enumerate(globals_):
        if kind == 0x85:
            globals_[index] = (kind, struct.pack("<I", globals_size) + body[4:])
    blocks, pointers = bytearray(), []
    index_size = 4 + 16 + 4 * 3
    prefix_size = sum(len(body) + 4 for _, body in prefix)
    for offset in range(0, len(rows), 32):
        current_rows = rows[offset:offset + 32]
        first_row = struct.unpack_from("<H", current_rows[0][1])[0]
        last_row = struct.unpack_from("<H", current_rows[-1][1])[0]
        row_bytes = b"".join(pack(0x208, body) for _, body in current_rows)
        cell_bytes, starts = bytearray(), {}
        for _, kind, body in cells:
            number = struct.unpack_from("<H", body)[0]
            if first_row <= number <= last_row:
                starts.setdefault(number, len(cell_bytes))
                cell_bytes.extend(pack(kind, body))
        db_position = globals_size + prefix_size + index_size + len(blocks) + len(row_bytes) + len(cell_bytes)
        pointers.append(db_position)
        previous = len(current_rows[0][1]) + 4
        deltas = []
        for _, body in current_rows:
            start = len(row_bytes) + starts[struct.unpack_from("<H", body)[0]]
            deltas.append(start - previous)
            previous = start
        db_body = struct.pack("<I", len(row_bytes) + len(cell_bytes)) + struct.pack("<" + "H" * len(deltas), *deltas)
        blocks.extend(row_bytes + cell_bytes + pack(0xD7, db_body))
    index_body = struct.pack("<IIII", 0, 0, 70, 0) + struct.pack("<3I", *pointers)
    body = b"".join(pack(kind, value) for kind, value in prefix[:1]) + pack(0x20B, index_body) + b"".join(pack(kind, value) for kind, value in prefix[1:]) + blocks + b"".join(pack(kind, value) for kind, value in suffix)
    stream = b"".join(pack(kind, value) for kind, value in globals_) + body
    result = io.BytesIO()
    from xlwt.CompoundDoc import XlsDoc
    XlsDoc().save(result, stream)
    return result.getvalue()


def mini_xls():
    """A valid MiniFAT workbook plus an unrelated small metadata stream."""
    raw = xls()
    with olefile.OleFileIO(io.BytesIO(raw)) as original:
        workbook = original.openstream("Workbook").read().rstrip(b"\0")
    # The final EOF record ends in zero bytes; restore its complete four-byte header.
    end = biff_records(raw)[-1]
    length = end[0] + len(end[2]) + 4
    with olefile.OleFileIO(io.BytesIO(raw)) as original:
        workbook = original.openstream("Workbook").read()[:length]
    metadata = b"independent metadata stream" * 3
    count = (len(workbook) + 63) // 64
    metadata_count = (len(metadata) + 63) // 64
    mini = workbook.ljust(count * 64, b"\0") + metadata.ljust(metadata_count * 64, b"\0")
    sectors = (len(mini) + 511) // 512
    mini_fat_sector, directory_sector, fat_sector = sectors, sectors + 1, sectors + 2
    header = bytearray(512)
    header[:8] = olefile.MAGIC
    struct.pack_into("<HHHHH", header, 24, 62, 3, 0xFFFE, 9, 6)
    struct.pack_into("<I", header, 44, 1)
    struct.pack_into("<I", header, 48, directory_sector)
    struct.pack_into("<I", header, 56, 4096)
    struct.pack_into("<II", header, 60, mini_fat_sector, 1)
    struct.pack_into("<II", header, 68, olefile.ENDOFCHAIN, 0)
    struct.pack_into("<109I", header, 76, fat_sector, *([olefile.FREESECT] * 108))
    fat = [olefile.FREESECT] * 128
    for index in range(sectors):
        fat[index] = index + 1 if index + 1 < sectors else olefile.ENDOFCHAIN
    fat[mini_fat_sector] = fat[directory_sector] = olefile.ENDOFCHAIN
    fat[fat_sector] = olefile.FATSECT
    mini_fat = [olefile.FREESECT] * 128
    for start, size in ((0, count), (count, metadata_count)):
        for index in range(start, start + size):
            mini_fat[index] = index + 1 if index + 1 < start + size else olefile.ENDOFCHAIN
    def directory(name, kind, start, size, *, child=olefile.NOSTREAM, left=olefile.NOSTREAM, color=1):
        entry = bytearray(128)
        encoded = (name + "\0").encode("utf-16-le")
        entry[:len(encoded)] = encoded
        struct.pack_into("<HBBIII", entry, 64, len(encoded), kind, color, left, olefile.NOSTREAM, child)
        struct.pack_into("<IQ", entry, 116, start, size)
        return entry
    entries = directory("Root Entry", 5, 0, len(mini), child=1) + directory("Workbook", 2, 0, len(workbook), left=2) + directory("Metadata", 2, count, len(metadata), color=0) + b"\0" * 128
    return bytes(header) + mini.ljust(sectors * 512, b"\0") + struct.pack("<128I", *mini_fat) + entries + struct.pack("<128I", *fat), metadata


class SpreadsheetFormatTests(unittest.TestCase):
    def setUp(self):
        self.registry = default_registry()

    def test_mapping_all_formats_and_literal_export_keeps_source_and_other_sheets(self):
        for identity, raw in (("xlsx", xlsx()), ("xls", xls()), ("ods", ods())):
            with self.subTest(format=identity):
                document = self.registry.parse(identity, raw, CONFIG)
                self.assertEqual([(unit.key, unit.speaker, unit.gender) for unit in document.units], [("one", "A", "F"), ("two", "A" if identity == "xls" else "B", "F" if identity == "xls" else "M")])
                self.assertEqual(self.registry.render(document, {}, CONFIG), raw)
                output = self.registry.render(document, {"one": "=literal + @ ą 😸", "two": ""}, CONFIG)
                parsed = self.registry.parse(identity, output, CONFIG)
                self.assertEqual([unit.source for unit in parsed.units], [unit.source for unit in document.units])
                self.assertEqual([unit.target for unit in parsed.units], ["=literal + @ ą 😸", ""])
                sheet = parsed.state.workbook.sheets[0]
                self.assertFalse(sheet.cell(2, 4).formula)
                self.assertEqual(parsed.state.workbook.sheets[1].cell(1, 0).text, "Keep me")
                if identity == "xls":
                    before, after = biff_records(raw), biff_records(output)
                    self.assertEqual([body for _, kind, body in before if kind == 0x0006], [body for _, kind, body in after if kind == 0x0006])
                    self.assertEqual([body for _, kind, body in before if kind == 0x00E0], [body for _, kind, body in after if kind == 0x00E0])
                    original_book = xlrd.open_workbook(file_contents=raw, formatting_info=True)
                    exported_book = xlrd.open_workbook(file_contents=output, formatting_info=True)
                    self.assertEqual(exported_book.sheet_by_name("Dialogues").cell_xf_index(1, 4), original_book.sheet_by_name("Dialogues").cell_xf_index(1, 4))
                    self.assertEqual(exported_book.sheet_by_name("Dialogues").cell(1, 4).ctype, xlrd.XL_CELL_TEXT)
                else:
                    with zipfile.ZipFile(io.BytesIO(raw)) as original, zipfile.ZipFile(io.BytesIO(output)) as exported:
                        changed = "content.xml" if identity == "ods" else "xl/worksheets/sheet1.xml"
                        self.assertEqual(original.namelist(), exported.namelist())
                        for name in original.namelist():
                            if name != changed:
                                self.assertEqual(original.read(name), exported.read(name))
                        if identity == "ods":
                            dom = ET.fromstring(exported.read(changed))
                            self.assertEqual([node.get("{" + TABLE + "}formula") for node in dom.iter("{" + TABLE + "}table-cell") if node.get("{" + TABLE + "}formula")], ["of:=SUM([.A1:.B1])"] * 3)
                            self.assertIn(b"xmlns:of", exported.read(changed))
                        else:
                            dom = ET.fromstring(exported.read(changed))
                            self.assertEqual([node.text for node in dom.iter("{" + SS + "}f")], ["SUM(1,2)"] * 3)

    def test_existing_formula_target_refused_in_each_format(self):
        for identity, raw in (("xlsx", xlsx()), ("xls", xls()), ("ods", ods())):
            with self.subTest(format=identity):
                config = {**CONFIG, "target_column": 5}
                document = self.registry.parse(identity, raw, config)
                with self.assertRaises(FormatError) as error:
                    self.registry.render(document, {"one": "replacement"}, config)
                self.assertEqual(error.exception.diagnostic.code, "formula_target")

    def test_inspection_header_offset_physical_rows_and_missing_sheet(self):
        for identity, raw in (("xlsx", xlsx()), ("xls", xls()), ("ods", ods())):
            with self.subTest(format=identity):
                grid = inspect_spreadsheet(raw, identity, {"has_header": True}, offset=1, limit=1)
                self.assertEqual(grid["selected_sheet"], "Dialogues")
                self.assertEqual(grid["total_rows"], 2)
                self.assertEqual(grid["rows"][0]["row_number"], 3)
                self.assertEqual(grid["columns"][2], {"index": 2, "letter": "C", "label": "Source"})
                self.assertFalse(grid["truncated"])
                self.assertEqual(len(grid["sheets"]), 2)
                with self.assertRaises(FormatError) as error:
                    inspect_spreadsheet(raw, identity, {"sheet_name": "Absent"})
                self.assertEqual(error.exception.diagnostic.code, "sheet")

    def test_row_identity_and_nonfirst_header_preserve_physical_order(self):
        raw = xlsx([["preamble"], ["ID", "Speaker", "Source"], ["duplicate", "A", "One"], ["duplicate", "B", "Two"]])
        config = {"sheet_name": "Dialogues", "has_header": True, "header_row": 2, "id_mode": "row", "text_column": 2, "gender_column": None}
        document = self.registry.parse("xlsx", raw, config)
        self.assertEqual([(unit.key, unit.order) for unit in document.units], [("row:3", 0), ("row:4", 1)])
        self.assertEqual(inspect_spreadsheet(raw, "xlsx", config)["rows"][0]["row_number"], 3)
        with self.assertRaises(FormatError) as error:
            self.registry.parse("xlsx", raw, {**config, "id_mode": "column", "id_column": 0})
        self.assertEqual(error.exception.diagnostic.code, "duplicate_key")

    def test_config_no_aliases_binary_encoding_or_implicit_sheet(self):
        for delta in ({"sheet_name": None}, {"encoding": "utf-8"}, {"source_column": 2}, {"start_row": 1}, {"text_column": True}, {"target_column": None}):
            with self.subTest(delta=delta), self.assertRaises(FormatError):
                validate_spreadsheet_config({**CONFIG, **delta}, format_id="xlsx")
        self.assertEqual(validate_spreadsheet_config({"has_header": False}, require_sheet=False)["start_row"], 1)
        self.assertEqual(validate_spreadsheet_config({"has_header": True, "header_row": 3}, require_sheet=False)["start_row"], 4)
        with self.assertRaises(FormatError):
            validate_spreadsheet_config({**CONFIG, "target_column": 256}, format_id="xls")
        for option in ("header_row", "start_row"):
            with self.assertRaises(FormatError):
                validate_spreadsheet_config({**CONFIG, option: 65537}, format_id="xls")

    def test_render_rejects_changed_mapping_and_excel_string_limit(self):
        document = self.registry.parse("xlsx", xlsx(), CONFIG)
        with self.assertRaises(FormatError):
            self.registry.render(document, {"one": "replacement"}, {**CONFIG, "target_column": 3})
        with self.assertRaises(FormatError) as error:
            self.registry.render(document, {"one": "😸" * 16384}, CONFIG)
        self.assertEqual(error.exception.diagnostic.code, "limit")

    def test_xml_entities_zip_bombs_duplicate_members_and_bad_shared_index_fail(self):
        for raw in (package({"xl/workbook.xml": '<!DOCTYPE workbook [<!ENTITY bomb "bad">]><workbook>&bomb;</workbook>'}),
                    package({"bomb": b"0" * (4 * 1024 * 1024)})):
            with self.assertRaises(FormatError) as error:
                inspect_spreadsheet(raw, "xlsx", {})
            self.assertIn(error.exception.diagnostic.code, {"xml_security", "limit"})
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("same", "a")
            with self.assertWarns(UserWarning):
                archive.writestr("same", "b")
        with self.assertRaises(FormatError) as error:
            inspect_spreadsheet(target.getvalue(), "ods", {})
        self.assertEqual(error.exception.diagnostic.code, "limit")

    def test_ods_repeated_rows_split_only_edited_row_and_trailing_blank_stays_compact(self):
        raw = ods(repeated=True)
        config = {**CONFIG, "id_mode": "row"}
        document = self.registry.parse("ods", raw, config)
        self.assertEqual([unit.key for unit in document.units], ["row:2", "row:3", "row:4"])
        output = self.registry.render(document, {"row:3": "  Left\tRight\nNext  "}, config)
        parsed = self.registry.parse("ods", output, config)
        self.assertEqual([unit.target for unit in parsed.units], ["existing", "  Left\tRight\nNext  ", ""])
        self.assertLess(len(output), len(raw) + 1000)
        with zipfile.ZipFile(io.BytesIO(output)) as archive:
            self.assertIn(b'number-rows-repeated="1000000"', archive.read("content.xml"))

    def test_xls_long_existing_and_new_unicode_strings_span_continuations(self):
        raw = xls(long=True, rows=40)
        document = self.registry.parse("xls", raw, CONFIG)
        value = "😸ą日本語" * 2500
        output = self.registry.render(document, {"one": value, "two": ""}, CONFIG)
        book = xlrd.open_workbook(file_contents=output, formatting_info=True)
        sheet = book.sheet_by_name("Dialogues")
        self.assertEqual(sheet.cell_value(1, 2), "Ł" * 10000)
        self.assertEqual(sheet.cell_value(1, 4), value)
        self.assertEqual(sheet.cell_value(2, 4), "")
        self.assertEqual(book.sheet_by_name("Notes").cell_value(0, 0), "Keep me")
        records = biff_records(output)
        positions = {position: kind for position, kind, _ in records}
        for _, kind, body in records:
            if kind == 0x0085:
                self.assertEqual(positions[struct.unpack_from("<I", body)[0]], 0x0809)
            if kind == 0x00FF:
                for offset in range(2, len(body), 8):
                    position, relative, _ = struct.unpack_from("<IHH", body, offset)
                    self.assertIn(positions[position - relative], (0x00FC, 0x003C))
                    self.assertGreaterEqual(relative, 4)

    def test_xls_new_missing_target_column_preserves_formula_records(self):
        raw = xls()
        config = {**CONFIG, "target_column": 6}
        document = self.registry.parse("xls", raw, config)
        output = self.registry.render(document, {"one": "new", "two": ""}, config)
        book = xlrd.open_workbook(file_contents=output, formatting_info=True)
        sheet = book.sheet_by_name("Dialogues")
        self.assertEqual(sheet.cell_value(1, 6), "new")
        self.assertEqual(sheet.cell_value(2, 6), "")
        self.assertEqual([body for _, kind, body in biff_records(raw) if kind == 6], [body for _, kind, body in biff_records(output) if kind == 6])

    def test_xls_sst_reuses_existing_plain_strings_and_counts_references_exactly(self):
        raw = xls()
        document = self.registry.parse("xls", raw, CONFIG)
        output = self.registry.render(document, {"one": "Hello", "two": "Hello"}, CONFIG)
        before = next(body for _, kind, body in biff_records(raw) if kind == 0xFC)
        after = next(body for _, kind, body in biff_records(output) if kind == 0xFC)
        self.assertEqual(struct.unpack_from("<I", before, 4)[0], struct.unpack_from("<I", after, 4)[0])
        self.assertEqual(struct.unpack_from("<I", after)[0], sum(kind == 0xFD for _, kind, _ in biff_records(output)))
        self.assertEqual(xlrd.open_workbook(file_contents=output).sheet_by_name("Dialogues").cell_value(2, 4), "Hello")

    def test_xls_index_and_dbcell_offsets_match_relocated_row_blocks(self):
        raw = indexed_xls()
        # Independent reader accepts the synthetic indexed input before our adapter sees it.
        self.assertEqual(xlrd.open_workbook(file_contents=raw).sheet_by_index(0).nrows, 70)
        config = {**CONFIG, "has_header": False}
        document = self.registry.parse("xls", raw, config)
        output = self.registry.render(document, {"0": "new", "32": "", "69": "last"}, config)
        sheet = xlrd.open_workbook(file_contents=output).sheet_by_index(0)
        self.assertEqual([sheet.cell_value(row, 4) for row in (0, 32, 69)], ["new", "", "last"])
        records = biff_records(output)
        positions = {position: (kind, body) for position, kind, body in records}
        for position, kind, body in records:
            if kind == 0x20B:
                for offset in range(16, len(body), 4):
                    self.assertEqual(positions[struct.unpack_from("<I", body, offset)[0]][0], 0xD7)
            elif kind == 0xD7:
                start = position - struct.unpack_from("<I", body)[0]
                self.assertEqual(positions[start][0], 0x208)
                base = start + len(positions[start][1]) + 4
                for offset in range(4, len(body), 2):
                    base += struct.unpack_from("<H", body, offset)[0]
                    self.assertIn(positions[base][0], {0xFD, 0x201, 0x203, 0x205, 0x27E, 0xBE, 0xBD})
        # A numeric cell in a MULRK record becomes a literal string, retaining its neighbour.
        config = {**config, "target_column": 5}
        document = self.registry.parse("xls", raw, config)
        output = self.registry.render(document, {"0": "@literal"}, config)
        sheet = xlrd.open_workbook(file_contents=output).sheet_by_index(0)
        self.assertEqual(sheet.cell_value(0, 5), "@literal")
        self.assertEqual(sheet.cell_value(0, 6), 43)

    def test_xls_minifat_to_regular_growth_keeps_unrelated_stream_identical(self):
        raw, metadata = mini_xls()
        with olefile.OleFileIO(io.BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT) as original:
            self.assertLess(original.get_size("Workbook"), 4096)
            self.assertEqual(original.openstream("Metadata").read(), metadata)
        document = self.registry.parse("xls", raw, CONFIG)
        output = self.registry.render(document, {"one": "A longer literal translation 😸"}, CONFIG)
        with olefile.OleFileIO(io.BytesIO(output), raise_defects=olefile.DEFECT_INCORRECT) as exported:
            self.assertGreaterEqual(exported.get_size("Workbook"), 4096)
            self.assertEqual(exported.openstream("Metadata").read(), metadata)
        self.assertEqual(xlrd.open_workbook(file_contents=output).sheet_by_name("Dialogues").cell_value(1, 4), "A longer literal translation 😸")

    def test_xls_grows_beyond_header_fat_into_difat_and_reopens(self):
        raw = xls(rows=128)
        document = self.registry.parse("xls", raw, CONFIG)
        changes = {unit.key: str(index) + ":" + "ą" * 31000 for index, unit in enumerate(document.units)}
        output = self.registry.render(document, changes, CONFIG)
        with olefile.OleFileIO(io.BytesIO(output), raise_defects=olefile.DEFECT_INCORRECT) as exported:
            self.assertGreater(exported.num_fat_sectors, 109)
            self.assertGreater(exported.num_difat_sectors, 0)
        sheet = xlrd.open_workbook(file_contents=output).sheet_by_name("Dialogues")
        self.assertEqual(sheet.cell_value(1, 4), changes["one"])
        self.assertEqual(sheet.cell_value(128, 4), changes["128"])

    def test_bounded_xml_depth_and_namespace_shadowing(self):
        raw = package({"xl/workbook.xml": "<a>" * 129 + "</a>" * 129})
        with self.assertRaises(FormatError) as error:
            inspect_spreadsheet(raw, "xlsx", {})
        self.assertEqual(error.exception.diagnostic.code, "limit")
        from xml.dom import minidom
        from scriptneko.formats.zip_workbook import _new
        dom = minidom.parseString('<p:r xmlns:p="' + TABLE + '"><p:c xmlns:p="urn:other" xmlns:sn1="urn:third"/></p:r>')
        child = dom.documentElement.childNodes[0]
        child.appendChild(_new(dom, TABLE, "table-cell", child))
        tree = ET.fromstring(dom.toxml())
        self.assertEqual(list(list(tree)[0])[0].tag, "{" + TABLE + "}table-cell")

    def test_xlsx_phonetic_guides_are_annotations_not_translatable_cell_text(self):
        raw = xlsx()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        dom = ET.fromstring(members["xl/worksheets/sheet1.xml"])
        source = next(node for node in dom.iter("{" + SS + "}c") if node.get("r") == "C2")
        source.clear()
        source.set("r", "C2")
        source.set("t", "inlineStr")
        inline = ET.SubElement(source, "{" + SS + "}is")
        run = ET.SubElement(inline, "{" + SS + "}r")
        ET.SubElement(run, "{" + SS + "}t").text = "漢字"
        guide = ET.SubElement(inline, "{" + SS + "}rPh", sb="0", eb="2")
        ET.SubElement(guide, "{" + SS + "}t").text = "かんじ"
        members["xl/worksheets/sheet1.xml"] = ET.tostring(dom)
        self.assertEqual(self.registry.parse("xlsx", package(members), CONFIG).units[0].source, "漢字")
        shared = ET.Element("{" + SS + "}sst")
        item = ET.SubElement(shared, "{" + SS + "}si")
        item.extend(list(inline))
        for child in list(source):
            source.remove(child)
        source.set("t", "s")
        ET.SubElement(source, "{" + SS + "}v").text = "0"
        members["xl/worksheets/sheet1.xml"] = ET.tostring(dom)
        members["xl/sharedStrings.xml"] = ET.tostring(shared)
        self.assertEqual(self.registry.parse("xlsx", package(members), CONFIG).units[0].source, "漢字")
        next(source.iter("{" + SS + "}v")).text = "-1"
        members["xl/worksheets/sheet1.xml"] = ET.tostring(dom)
        with self.assertRaises(FormatError):
            self.registry.parse("xlsx", package(members), CONFIG)

    def test_xlsx_array_and_merged_target_cells_are_not_overwritten(self):
        with zipfile.ZipFile(io.BytesIO(xlsx())) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        dom = ET.fromstring(members["xl/worksheets/sheet1.xml"])
        formula = next(node for node in dom.iter("{" + SS + "}c") if node.get("r") == "F2")
        next(formula.iter("{" + SS + "}f")).set("ref", "F2:F3")
        last = next(node for node in dom.iter("{" + SS + "}c") if node.get("r") == "F3")
        last.remove(next(last.iter("{" + SS + "}f")))
        merges = ET.SubElement(dom, "{" + SS + "}mergeCells")
        ET.SubElement(merges, "{" + SS + "}mergeCell", ref="G2:H3")
        members["xl/worksheets/sheet1.xml"] = ET.tostring(dom)
        raw = package(members)
        for column, key, code in ((5, "two", "formula_target"), (7, "one", "merged_target")):
            config = {**CONFIG, "target_column": column}
            document = self.registry.parse("xlsx", raw, config)
            with self.assertRaises(FormatError) as error:
                self.registry.render(document, {key: "new"}, config)
            self.assertEqual(error.exception.diagnostic.code, code)

    def test_xls_old_version_encryption_and_nested_chart_changes_are_rejected_or_preserved(self):
        from xlwt.CompoundDoc import XlsDoc
        raw = xls()
        records = biff_records(raw)
        pack = lambda kind, body: struct.pack("<HH", kind, len(body)) + body
        for kind in ("old", "encrypted"):
            pieces = [(record, body) for _, record, body in records]
            if kind == "old":
                pieces[0] = (pieces[0][0], struct.pack("<H", 0x0500) + pieces[0][1][2:])
            else:
                pieces.insert(1, (0x002F, b"\0" * 6))
            result = io.BytesIO()
            XlsDoc().save(result, b"".join(pack(record, body) for record, body in pieces))
            with self.assertRaises(FormatError) as error:
                self.registry.parse("xls", result.getvalue(), CONFIG)
            self.assertIn(error.exception.diagnostic.code, {"workbook_version", "encrypted_workbook"})
        starts = [struct.unpack_from("<I", body)[0] for _, kind, body in records if kind == 0x85]
        insert = next(position for position, kind, _ in records if starts[0] < position < starts[1] and kind == 0x23E)
        bof = next(body for _, kind, body in records if kind == 0x809)
        chart = pack(0x809, bof[:2] + struct.pack("<H", 0x0020) + bof[4:]) + pack(0x200, struct.pack("<IIHHH", 0, 1, 0, 2, 0)) + pack(0x203, struct.pack("<HHHd", 0, 0, 15, 42)) + pack(0xA, b"")
        pieces = []
        for position, kind, body in records:
            if position == insert:
                pieces.append(chart)
            if kind == 0x85 and struct.unpack_from("<I", body)[0] >= insert:
                body = struct.pack("<I", struct.unpack_from("<I", body)[0] + len(chart)) + body[4:]
            pieces.append(pack(kind, body))
        result = io.BytesIO()
        XlsDoc().save(result, b"".join(pieces))
        config = {**CONFIG, "target_column": 6}
        document = self.registry.parse("xls", result.getvalue(), config)
        output = self.registry.render(document, {"one": "new"}, config)
        with olefile.OleFileIO(io.BytesIO(output)) as exported:
            self.assertIn(chart, exported.openstream("Workbook").read())


if __name__ == "__main__":
    unittest.main()
