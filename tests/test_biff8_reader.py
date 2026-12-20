"""Owned BIFF fixtures plus development-only independent xlrd/xlwt oracles."""

import builtins
from datetime import datetime
import io
import math
import struct
import unittest
from unittest.mock import patch

import xlrd  # Independent test oracle; absent from the application dependency set.
import xlwt  # Independent fixture generator; never bundled with the application.

from scriptneko.formats import FormatError
from scriptneko.formats.biff8_reader import read_worksheets, SstCursor
from scriptneko.formats.xls_workbook import Record, _records, _sheet_offsets, load_xls, write_xls


def unicode_string(value, *, wide=True):
    encoded = value.encode("utf-16-le" if wide else "latin-1")
    return struct.pack("<HB", len(value.encode("utf-16-le")) // 2, int(wide)) + encoded


def cell(kind, row=0, column=0, xf=0, tail=b""):
    return kind, struct.pack("<HHH", row, column, xf) + tail


def number(value, row=0, column=0, xf=0):
    return cell(0x0203, row, column, xf, struct.pack("<d", value))


def formula(result, row=0, column=0, xf=0):
    # ptgInt(1); no parser or evaluator needs to execute these preserved tokens.
    return cell(0x0006, row, column, xf, result + b"\0" * 6 + struct.pack("<H", 3) + b"\x1e\x01\0")


def special_result(kind, value=0):
    return bytes([kind, 0, value, 0, 0, 0, 255, 255])


def biff_stream(cells, *, globals_=(), name="Dialogues", xfs=(0,)):
    """Minimal BIFF8 with explicit global/sheet offsets, not reader-generated."""
    bof = lambda kind: (0x0809, struct.pack("<HHIIHH", 0x0600, kind, 0, 0, 0, 0))
    sheet_name = bytes([len(name.encode("utf-16-le")) // 2, 1]) + name.encode("utf-16-le")
    bound = (0x0085, b"\0" * 6 + sheet_name)
    global_records = [bof(5)] + [(0x00E0, struct.pack("<HH", 0, fmt) + b"\0" * 16) for fmt in xfs] + list(globals_) + [bound, (0x000A, b"")]
    offset = sum(4 + len(value) for _, value in global_records)
    global_records[-2] = (0x0085, struct.pack("<I", offset) + global_records[-2][1][4:])
    records = global_records + [bof(0x0010)] + list(cells) + [(0x000A, b"")]
    return b"".join(struct.pack("<HH", kind, len(value)) + value for kind, value in records)


def read(cells, **kwargs):
    records = _records(biff_stream(cells, **kwargs))
    sheets, defaults = read_worksheets(records, _sheet_offsets(records))
    return sheets[0], defaults[sheets[0].name]


def compound(stream):
    # This is only the development writer's container, not application code.
    from xlwt.CompoundDoc import XlsDoc
    output = io.BytesIO()
    XlsDoc().save(output, stream)
    return output.getvalue()


class Biff8ReaderTests(unittest.TestCase):
    def test_application_imports_no_xlrd_even_when_loading_and_writing_xls(self):
        source = xlwt.Workbook()
        worksheet = source.add_sheet("Dialogues")
        worksheet.write(0, 0, "hello")
        raw = io.BytesIO()
        source.save(raw)
        importer = builtins.__import__

        def without_legacy(name, *args, **kwargs):
            if name.split(".")[0] in {"xlrd", "xlwt", "xlutils"}:
                raise AssertionError("Runtime attempted to import an excluded library: " + name)
            return importer(name, *args, **kwargs)

        with patch("builtins.__import__", without_legacy):
            workbook = load_xls(raw.getvalue())
            rendered = write_xls(raw.getvalue(), workbook, "Dialogues", {(1, 1): "=literal"})
            self.assertEqual(load_xls(rendered).sheets[0].cell(1, 1).text, "=literal")

    def test_number_boolean_error_blank_and_unicode_label_values(self):
        sheet, _ = read([number(42), number(-1.25, column=1),
                         cell(0x0205, column=2, tail=b"\x01\0"),
                         cell(0x0205, column=3, tail=b"\0\0"),
                         cell(0x0205, column=4, tail=b"\x07\x01"),
                         cell(0x0201, column=5),
                         cell(0x0204, column=6, tail=unicode_string("Łódź 😸"))])
        self.assertEqual([sheet.cell(1, column).text for column in range(7)],
                         ["42", "-1.25", "true", "false", "#DIV/0!", None, "Łódź 😸"])
        self.assertEqual((sheet.row_count, sheet.column_count), (1, 7))

    def test_rk_signed_scaled_double_and_mulrk(self):
        rk_int = lambda value, scaled=False: struct.pack("<I", ((value << 2) & 0xFFFFFFFF) | 2 | int(scaled))
        high = struct.unpack("<II", struct.pack("<d", 1.5))[1]
        multiple = struct.pack("<HHH", 1, 1, 0) + rk_int(-1234, True) + struct.pack("<H", 0) + struct.pack("<I", high) + struct.pack("<H", 2)
        sheet, _ = read([cell(0x027E, tail=rk_int(-7)), (0x00BD, multiple)])
        self.assertEqual(sheet.cell(1, 0).text, "-7")
        self.assertEqual(sheet.cell(2, 1).text, "-12.34")
        self.assertEqual(sheet.cell(2, 2).text, "1.5")

    def test_cached_formulas_keep_types_and_string_continuations(self):
        cells = [formula(struct.pack("<d", 3.5)),
                 formula(special_result(1, 1), column=1),
                 formula(special_result(2, 0x2A), column=2),
                 formula(special_result(3), column=3),
                 formula(special_result(0), column=4),
                 (0x0207, struct.pack("<HB", 5, 0) + b"ab"),
                 (0x003C, b"\x01" + "Ł😸".encode("utf-16-le"))]
        sheet, _ = read(cells)
        self.assertEqual([sheet.cell(1, column).text for column in range(5)], ["3.5", "true", "#N/A", "", "abŁ😸"])
        self.assertTrue(all(sheet.cell(1, column).formula for column in range(5)))

    def test_rich_and_phonetic_shared_strings_are_text_not_annotations(self):
        # Rich text changes character width across CONTINUE, then run metadata
        # crosses a second boundary without an encoding byte.
        start = struct.pack("<IIHBHI", 1, 1, 4, 0x0C, 1, 3) + b"ab"
        middle = b"\x01" + "Łć".encode("utf-16-le") + b"\0"
        final = b"\0\x01\0" + b"xyz"
        globals_ = [(0x00FC, start), (0x003C, middle), (0x003C, final)]
        sheet, _ = read([cell(0x00FD, tail=struct.pack("<I", 0))], globals_=globals_)
        self.assertEqual(sheet.cell(1, 0).text, "abŁć")
        records = [Record(0, kind, value) for kind, value in globals_]
        locations, plain = SstCursor(records).strings(1)
        self.assertEqual(locations, [(0, 12)])
        self.assertEqual(plain, {})

    def test_surrogate_pair_can_cross_continuation_code_unit_boundary(self):
        encoded = "a😸b".encode("utf-16-le")
        globals_ = [(0x00FC, struct.pack("<IIHB", 1, 1, 4, 1) + encoded[:4]),
                    (0x003C, b"\x01" + encoded[4:])]
        sheet, _ = read([cell(0x00FD, tail=struct.pack("<I", 0))], globals_=globals_)
        self.assertEqual(sheet.cell(1, 0).text, "a😸b")

    def test_dates_and_epochs_match_independent_oracle(self):
        for datemode in (0, 1):
            for serial in (0.0, 0.5, 1.0, 59.0, 60.0, 61.0, 40729.12345678):
                with self.subTest(datemode=datemode, serial=serial):
                    sheet, _ = read([number(serial)], globals_=[(0x0022, struct.pack("<H", datemode))], xfs=(14,))
                    self.assertEqual(sheet.cell(1, 0).text, xlrd.xldate_as_datetime(serial, datemode).isoformat())

    def test_custom_date_format_literals_conditions_and_elapsed_time(self):
        cases = [("yyyy-mm-dd hh:mm:ss", 40729.5, True),
                 ('0.00 "days"', 12.0, False), (r"0\m", 12.0, False),
                 ("[Red]0.00", 12.0, False), ("[h]:mm:ss", 0.5, True),
                 ("[>=40000]yyyy-mm-dd;0.00", 40729.0, True),
                 ("[>=40000]yyyy-mm-dd;0.00", 12.0, False),
                 ('0;0;"day"', 0.0, False)]
        for format_, value, date in cases:
            with self.subTest(format=format_, value=value):
                sheet, _ = read([number(value)], globals_=[(0x041E, struct.pack("<H", 164) + unicode_string(format_))], xfs=(164,))
                expected = xlrd.xldate_as_datetime(value, 0).isoformat() if date else str(int(value))
                self.assertEqual(sheet.cell(1, 0).text, expected)

    def test_row_column_defaults_merges_and_shared_formula_ranges(self):
        row = bytearray(16)
        struct.pack_into("<HHH", row, 0, 1, 0, 3)
        row[12] = 0x80
        struct.pack_into("<H", row, 14, 1)
        column = struct.pack("<HHHHHH", 1, 3, 256, 2, 0, 0)
        merged = struct.pack("<HHHHH", 1, 1, 2, 1, 2)
        cells = [(0x0208, row), (0x007D, column), number(1.0, row=1),
                 (0x00E5, merged), (0x04BC, struct.pack("<HHBB", 0, 2, 4, 5) + b"\0" * 4)]
        sheet, defaults = read(cells, xfs=(0, 0, 0))
        self.assertEqual(defaults, {"rows": {1: 1}, "columns": {1: 2, 2: 2, 3: 2}, "fallback": 0})
        self.assertEqual(sheet.merged_ranges, [(2, 1, 3, 2)])
        self.assertTrue(sheet.cell(3, 2).covered)
        self.assertTrue(sheet.cell(2, 5).formula)
        self.assertFalse(sheet.cell(2, 3).formula)

    def test_original_rich_payload_and_row_default_survive_export(self):
        value = "Original"
        rich = struct.pack("<IIHBH", 1, 1, len(value), 0x09, 1) + value.encode("utf-16-le") + struct.pack("<HH", 0, 0)
        row = bytearray(16)
        struct.pack_into("<HHH", row, 0, 0, 0, 1)
        row[12] = 0x80
        struct.pack_into("<H", row, 14, 1)
        stream = biff_stream([(0x0208, bytes(row)), cell(0x00FD, tail=struct.pack("<I", 0))],
                             globals_=[(0x00FC, rich)], xfs=(0, 0))
        raw = compound(stream)
        workbook = load_xls(raw)
        rendered = write_xls(raw, workbook, "Dialogues", {(1, 1): value})
        parsed = load_xls(rendered)
        oracle = xlrd.open_workbook(file_contents=rendered, formatting_info=True).sheet_by_name("Dialogues")
        self.assertEqual([parsed.sheets[0].cell(1, column).text for column in range(2)], [value, value])
        self.assertEqual(oracle.cell_xf_index(0, 1), 1)
        original_payload = rich[8:]
        self.assertIn(original_payload, next(item.body for item in parsed.state["records"] if item.kind == 0xFC))
        self.assertEqual(struct.unpack_from("<II", next(item.body for item in parsed.state["records"] if item.kind == 0xFC)), (2, 2))

    def test_default_column_256_is_formatting_metadata_not_a_257th_cell(self):
        column = struct.pack("<HHHHHH", 256, 256, 256, 1, 0, 0)
        raw = compound(biff_stream([(0x007D, column), number(42)], xfs=(0, 0)))
        workbook = load_xls(raw)
        self.assertEqual(workbook.sheets[0].column_count, 1)
        self.assertEqual(workbook.state["defaults"]["Dialogues"]["fallback"], 1)
        output = write_xls(raw, workbook, "Dialogues", {(1, 1): "translated"})
        oracle = xlrd.open_workbook(file_contents=output, formatting_info=True).sheet_by_name("Dialogues")
        self.assertEqual(oracle.cell_xf_index(0, 1), 1)

    def test_replacing_continued_inline_label_removes_its_old_continuations(self):
        # Some BIFF8 producers use an inline Label instead of the SST. Replacing
        # its cell must remove that label's continuation, while preserving others.
        prefix = struct.pack("<HHHHB", 0, 0, 0, 5, 0) + b"ab"
        stream = biff_stream([(0x0204, prefix), (0x003C, b"\0cde")])
        raw = compound(stream)
        workbook = load_xls(raw)
        self.assertEqual(workbook.sheets[0].cell(1, 0).text, "abcde")
        output = write_xls(raw, workbook, "Dialogues", {(1, 0): "replacement"})
        self.assertEqual(load_xls(output).sheets[0].cell(1, 0).text, "replacement")
        self.assertEqual(xlrd.open_workbook(file_contents=output).sheet_by_name("Dialogues").cell_value(0, 0), "replacement")

    def test_numeric_only_workbook_receives_its_first_long_shared_string(self):
        raw = compound(biff_stream([number(42)]))
        value = "Ł" * 9000 + "😸"
        rendered = write_xls(raw, load_xls(raw), "Dialogues", {(1, 1): value})
        self.assertEqual(load_xls(rendered).sheets[0].cell(1, 1).text, value)
        self.assertEqual(xlrd.open_workbook(file_contents=rendered).sheet_by_name("Dialogues").cell_value(0, 1), value)

    def test_actual_xlwt_cells_dates_errors_merges_and_rich_text_match_oracle(self):
        for epoch in (False, True):
            book = xlwt.Workbook()
            book.dates_1904 = epoch
            source = book.add_sheet("Dialogues")
            date_style = xlwt.easyxf(num_format_str="yyyy-mm-dd hh:mm:ss")
            values = [0, -42, -12.34, 1.234567891, True, False, datetime(2020, 5, 6, 12, 34, 56)]
            for column, value in enumerate(values):
                source.write(0, column, value, date_style if isinstance(value, datetime) else xlwt.Style.default_style)
            font = xlwt.Font()
            font.bold = True
            source.write_rich_text(1, 0, [("Rich", font), " text"])
            source.write_merge(2, 3, 1, 2, "Merged")
            output = io.BytesIO()
            book.save(output)
            actual = load_xls(output.getvalue()).sheets[0]
            expected_book = xlrd.open_workbook(file_contents=output.getvalue(), formatting_info=True)
            expected = expected_book.sheet_by_name("Dialogues")
            for row in range(expected.nrows):
                for column in range(expected.ncols):
                    original = expected.cell(row, column)
                    if original.ctype == xlrd.XL_CELL_DATE:
                        text = xlrd.xldate_as_datetime(original.value, expected_book.datemode).isoformat()
                    elif original.ctype == xlrd.XL_CELL_BOOLEAN:
                        text = "true" if original.value else "false"
                    elif original.ctype == xlrd.XL_CELL_NUMBER:
                        text = str(int(original.value)) if original.value.is_integer() else str(original.value)
                    else:
                        text = original.value or None
                    self.assertEqual(actual.cell(row + 1, column).text, text)

    def test_malformed_or_unsafe_cells_fail_closed(self):
        cases = [([number(math.nan)], {}), ([number(math.inf)], {}),
                 ([number(1.0, column=256)], {}), ([number(1.0, xf=1)], {}),
                 ([number(1.0), number(2.0)], {}),
                 ([cell(0x00FD, tail=struct.pack("<I", 0))], {}),
                 ([cell(0x0205, tail=b"\x02\0")], {}),
                 ([cell(0x0205, tail=b"\0\x02")], {}),
                 ([formula(special_result(0))], {}),
                 ([formula(special_result(4))], {}),
                 ([(0x0207, unicode_string("orphan"))], {}),
                 ([(0x00D6, b"\0" * 8)], {}),
                 ([(0x00E5, struct.pack("<HHHHH", 1, 0, 1, 0, 256))], {}),
                 ([(0x0200, struct.pack("<IIHHH", 0, 65537, 0, 1, 0))], {}),
                 ([], {"globals_": [(0x0022, b"\x02\0")]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<IIHB", 1, 1, 32768, 0))]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<IIHB", 1, 1, 2, 1) + b"a")]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<IIHB", 1, 1, 1, 0) + b"a"), (0x003C, b"junk")]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<IIHB", 1, 1, 1, 2) + b"a")]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<IIHBH", 1, 1, 1, 8, 1) + b"a")]}),
                 ([], {"globals_": [(0x00FC, struct.pack("<II", 0, 1))]})]
        for cells, options in cases:
            with self.subTest(cells=cells, options=options), self.assertRaises(FormatError):
                read(cells, **options)

    def test_invalid_record_headers_and_sheet_names_fail_closed(self):
        for stream in (biff_stream([]) + b"bad", biff_stream([])[:-4],
                       biff_stream([], name="x" * 32)):
            with self.subTest(size=len(stream)), self.assertRaises(FormatError):
                records = _records(stream)
                _sheet_offsets(records)


if __name__ == "__main__":
    unittest.main()
