"""CSV resource budgets reject synthetic expansion before retaining output."""

import codecs
import csv
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator

from scriptneko.formats import csv_format
from scriptneko.formats.contracts import Document, FormatError, Unit
from scriptneko.formats.csv_format import CsvFormat
from scriptneko.formats.recipes import validate_csv_config, validate_recipe
from scriptneko.formats.registry import FormatRegistry


ROOT = Path(__file__).resolve().parents[1]
CONFIG = {"id_column": 0, "text_column": 1, "gender_column": None}


class CsvResourceLimitTests(unittest.TestCase):
    def setUp(self):
        self.adapter = CsvFormat()

    def assert_limit(self, operation):
        with self.assertRaises(FormatError) as error:
            operation()
        self.assertEqual(error.exception.diagnostic.code, "limit")

    def test_input_is_bounded_before_decode(self):
        with patch.object(csv_format, "MAX_DOCUMENT_BYTES", 8), patch.object(csv_format.Text, "decode") as decode:
            self.assert_limit(lambda: self.adapter.parse(b"one;Hello", CONFIG))
            decode.assert_not_called()

    def test_label_codecs_and_aliases_fail_before_decoding_rows_or_writing(self):
        def codec_alias(name):
            if name == 'csv_label_alias':
                return codecs.lookup('idna')

        codecs.register(codec_alias)
        self.addCleanup(codecs.unregister, codec_alias)
        for encoding in ('idna', 'IDNA', '-idna-', 'punycode', ' PUNYCODE ', 'csv-label-alias'):
            config = CONFIG | {'encoding': encoding}
            with self.subTest(encoding=encoding), patch.object(csv_format.Text, 'decode') as decode, patch.object(csv_format.csv, 'reader') as reader:
                with self.assertRaises(FormatError) as error:
                    self.adapter.parse(b'one;Hi\ntwo;Bye', config)
                self.assertEqual(error.exception.diagnostic.code, 'encoding')
                decode.assert_not_called()
                reader.assert_not_called()

            document = self.adapter.parse(b'one;Hi\ntwo;Bye', CONFIG)
            text, rows, references = document.state
            document = Document(document.format_id, document.raw, document.units,
                                (csv_format.Text(text.content, encoding), rows, references))
            with patch.object(csv_format, '_render_budget') as budget, patch.object(csv_format.csv, 'writer') as writer:
                with self.assertRaises(FormatError) as error:
                    self.adapter.render(document, {'one': 'New'}, config)
                self.assertEqual(error.exception.diagnostic.code, 'encoding')
                budget.assert_not_called()
                writer.assert_not_called()

    def test_record_cell_column_and_line_limits_precede_reader_row_allocation(self):
        real_reader = csv.reader
        cases = (
            ("MAX_CSV_RECORDS", 2, b"one;Hi\ntwo;Bye\nthree;End", 2),
            ("MAX_CSV_CELLS", 3, b"one;Hi\ntwo;Bye", 1),
            ("MAX_CSV_COLUMNS", 2, b"one;Hi;extra", 0),
            ("MAX_CSV_RECORD_CHARACTERS", 10, b'one;"Hello\nworld"', 0),
            ("MAX_CSV_PHYSICAL_LINES", 2, b'one;"a\nb\nc"', 0),
        )
        for name, limit, raw, allocated in cases:
            observed = []

            def reader(*args, **kwargs):
                underlying = real_reader(*args, **kwargs)

                class ObservedReader:
                    def __next__(self):
                        row = next(underlying)
                        observed.append(row)
                        return row

                return ObservedReader()

            with self.subTest(name=name), patch.object(csv_format, name, limit), patch.object(csv_format.csv, "reader", reader):
                self.assert_limit(lambda: self.adapter.parse(raw, CONFIG))
            self.assertEqual(len(observed), allocated)

    def test_empty_records_and_header_consume_record_and_cell_budgets(self):
        with patch.object(csv_format, "MAX_CSV_RECORDS", 2):
            self.assertEqual(self.adapter.parse(b"\r\n\r\n", CONFIG).units, ())
            self.assert_limit(lambda: self.adapter.parse(b"\r\n\r\n\r\n", CONFIG))
        with patch.object(csv_format, "MAX_CSV_CELLS", 3):
            self.assert_limit(lambda: self.adapter.parse(b"id;text\r\none;Hi", CONFIG | {"has_header": True}))

    def test_unit_count_and_text_limits_precede_unit_construction(self):
        with patch.object(csv_format, "MAX_DOCUMENT_UNITS", 2), patch.object(csv_format, "Unit", wraps=Unit) as unit:
            self.assert_limit(lambda: self.adapter.parse(b"one;Hi\ntwo;Bye\nthree;End", CONFIG))
            self.assertEqual(unit.call_count, 2)
        for raw, config in ((b"one;Hello", CONFIG), (b"one;Hi;Hello", CONFIG | {"target_column": 2})):
            with self.subTest(raw=raw), patch.object(csv_format, "MAX_UNIT_CHARACTERS", 3), patch.object(csv_format, "Unit", wraps=Unit) as unit:
                self.assert_limit(lambda: self.adapter.parse(raw, config))
                unit.assert_not_called()

    def test_quoted_delimiters_doubled_quotes_and_crlf_share_one_record_budget(self):
        raw = b'one;"a;""b;""\r\nc";m\r\n'
        with patch.object(csv_format, "MAX_CSV_CELLS", 3), patch.object(csv_format, "MAX_CSV_COLUMNS", 3), patch.object(csv_format, "MAX_CSV_PHYSICAL_LINES", 2):
            document = self.adapter.parse(raw, CONFIG | {"gender_column": 2})
        self.assertEqual(document.units[0].source, 'a;"b;"\r\nc')
        self.assertEqual(len(document.state[1]), 1)

    def test_translation_roundtrip_is_bounded_by_current_reader_limit(self):
        limit = csv.field_size_limit()
        document = self.adapter.parse(b'one;Hi\ntwo;Bye', CONFIG)
        for length in (limit - 1, limit, limit + 1):
            text = '";\n猫' + 'ą' * (length - 4)
            if length <= limit:
                output = self.adapter.render(document, {'two': text}, CONFIG)
                self.assertEqual(self.adapter.parse(output, CONFIG).units[1].source, text)
            else:
                with self.assertRaises(FormatError) as error:
                    self.adapter.render(document, {'two': text}, CONFIG)
                self.assertEqual(error.exception.diagnostic.location, 'row 2')
                self.assertIn(str(limit), str(error.exception))
        self.assertEqual(csv.field_size_limit(), limit)

    def test_explicit_target_protects_identity_and_metadata(self):
        raw = b'a;Hello\nb;Bye\n'
        for column in ('id_column', 'speaker_column', 'gender_column'):
            with self.assertRaises(FormatError):
                self.adapter.parse(raw, CONFIG | {column: 0, 'target_column': 0})
        for mode, target in (('row', 0), ('column', 2)):
            config = CONFIG | {'target_column': target, 'id_mode': mode}
            doc = self.adapter.parse(raw, config)
            output = self.adapter.render(doc, {u.key: 'Hej' for u in doc.units}, config)
            result = self.adapter.parse(output, config)
            self.assertEqual([u.key for u in result.units], [u.key for u in doc.units])

    def test_malformed_quotes_do_not_change_the_process_field_limit(self):
        original = csv.field_size_limit()
        with self.assertRaises(FormatError) as error:
            self.adapter.parse(b'one;"Hello"invalid', CONFIG)
        self.assertEqual(error.exception.diagnostic.code, "csv")
        self.assertEqual(csv.field_size_limit(), original)

    def test_target_cell_budget_precedes_row_copy_extension_and_writer(self):
        config = CONFIG | {"target_column": 16383}
        document = self.adapter.parse(b"one;Hi\ntwo;Bye", config)

        class UncopyableRow(list):
            def __iter__(self):
                raise AssertionError("Row copied before the resource check")

        text, rows, references = document.state
        document = Document(document.format_id, document.raw, document.units,
                            (text, [UncopyableRow(row) for row in rows], references))
        with patch.object(csv_format, "MAX_CSV_CELLS", 20000), patch.object(csv_format.csv, "writer") as writer:
            self.assert_limit(lambda: self.adapter.render(document, {"one": "A", "two": "B"}, config))
            writer.assert_not_called()

    def test_render_record_and_physical_line_budgets_precede_writer(self):
        document = self.adapter.parse(b"one;Hi", CONFIG)
        for name, limit, value in (("MAX_CSV_RECORD_CHARACTERS", 8, "abcdef"),
                                   ("MAX_CSV_PHYSICAL_LINES", 2, "a\nb\nc")):
            with self.subTest(name=name), patch.object(csv_format, name, limit), patch.object(csv_format.csv, "writer") as writer:
                self.assert_limit(lambda: self.adapter.render(document, {"one": value}, CONFIG))
                writer.assert_not_called()

    def test_utf16_encoded_byte_budget_includes_bom_before_writer(self):
        value = '😀;"quoted"\nline'
        encoded_csv = 'one;"😀;""quoted""\nline"'
        for marker, encoding in ((codecs.BOM_UTF16_LE, "utf-16-le"),
                                 (codecs.BOM_UTF16_BE, "utf-16-be")):
            raw = marker + "one;Hi".encode(encoding)
            document = self.adapter.parse(raw, CONFIG)
            expected = marker + encoded_csv.encode(encoding)
            with self.subTest(encoding=encoding), patch.object(csv_format, "MAX_DOCUMENT_BYTES", len(expected)):
                self.assertEqual(self.adapter.render(document, {"one": value}, CONFIG), expected)
            with patch.object(csv_format, "MAX_DOCUMENT_BYTES", len(expected) - 1), patch.object(csv_format.csv, "writer") as writer:
                self.assert_limit(lambda: self.adapter.render(document, {"one": value}, CONFIG))
                writer.assert_not_called()

    def test_encoded_budget_matches_chunk_boundaries_for_stateful_codec(self):
        config = CONFIG | {"encoding": "utf-7"}
        document = self.adapter.parse(b"one;Hi", config)
        value = "ż" * 9000 + ';"end"'
        expected = self.adapter.render(document, {"one": value}, config)
        with patch.object(csv_format, "MAX_DOCUMENT_BYTES", len(expected)):
            self.assertEqual(self.adapter.render(document, {"one": value}, config), expected)
        with patch.object(csv_format, "MAX_DOCUMENT_BYTES", len(expected) - 1), patch.object(csv_format.csv, "writer") as writer:
            self.assert_limit(lambda: self.adapter.render(document, {"one": value}, config))
            writer.assert_not_called()

    def test_lone_cr_and_lf_are_quoted_for_every_record_separator(self):
        for newline, value in ((b"\n", "new\rline"), (b"\r", "new\nline"),
                               (b"\r\n", "new\r\nline")):
            with self.subTest(newline=newline):
                document = self.adapter.parse(b"one;Hi" + newline, CONFIG)
                output = self.adapter.render(document, {"one": value}, CONFIG)
                self.assertEqual(output, b'one;"' + value.encode("utf-8") + b'"' + newline)
                self.assertEqual(self.adapter.parse(output, CONFIG).units[0].source, value)

    def test_unicode_delimiter_utf16_roundtrip_keeps_snapshot_and_trailing_crlf(self):
        config = CONFIG | {"delimiter": "§"}
        raw = codecs.BOM_UTF16_LE + "one§Hi\r\ntwo§Bye\r\n".encode("utf-16-le")
        document = self.adapter.parse(raw, config)
        before = [row[:] for row in document.state[1]]
        value = 'Now§"😀"\r\nline'
        output = self.adapter.render(document, {"one": value}, config)
        self.assertTrue(output.startswith(codecs.BOM_UTF16_LE))
        self.assertTrue(output.endswith("\r\n".encode("utf-16-le")))
        self.assertEqual(self.adapter.parse(output, config).units[0].source, value)
        self.assertEqual(document.state[1], before)
        self.assertEqual(self.adapter.render(document, {"one": value}, config), output)

    def test_schema_and_runtime_reject_column_expansion_above_16383(self):
        schema = json.loads((ROOT / "schemas/format-recipe.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        recipe = {"schema_version": 2, "name": "Bounded CSV", "template_type": "csv",
                  "file_extension": ".csv", "config": CONFIG}
        for column in ("id_column", "text_column", "gender_column", "speaker_column", "target_column"):
            accepted = recipe | {"config": CONFIG | {column: 16383}}
            validator.validate(accepted)
            validate_recipe(accepted)
            for value in (16384, 2 ** 60):
                config = CONFIG | {column: value}
                with self.subTest(column=column, value=value):
                    self.assertTrue(list(validator.iter_errors(recipe | {"config": config})))
                    with self.assertRaises(FormatError):
                        validate_csv_config(config)
                    with self.assertRaises(FormatError):
                        validate_recipe(recipe | {"config": config})
        for value in (255, 256):
            workbook = recipe | {"template_type": "xls", "file_extension": ".xls",
                                  "config": CONFIG | {"sheet_name": "Dialogues", "target_column": value}}
            if value == 255:
                validator.validate(workbook)
                validate_recipe(workbook)
            else:
                self.assertTrue(list(validator.iter_errors(workbook)))
                with self.assertRaises(FormatError):
                    validate_recipe(workbook)

    def test_registry_total_translation_budget_and_unicode_precede_adapter_render(self):
        registry = FormatRegistry()
        adapter = Mock(api_version=1, format_id="fixture", parse=Mock(), render=Mock(return_value=b"ok"))
        registry.register(adapter)
        document = Document("fixture", b"source", tuple(Unit(str(index), "Hi") for index in range(3)), None)
        with patch("scriptneko.formats.registry.MAX_DOCUMENT_BYTES", 5):
            self.assert_limit(lambda: registry.render(document, {"0": "é", "1": "é", "2": "é"}, {}))
        with self.assertRaises(FormatError) as error:
            registry.render(document, {"0": "\ud800"}, {})
        self.assertEqual(error.exception.diagnostic.code, "text")
        adapter.render.assert_not_called()


if __name__ == "__main__":
    unittest.main()
