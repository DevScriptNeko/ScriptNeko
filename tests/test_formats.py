"""Format API round trips use only synthetic bytes and temporary files."""

import codecs
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scriptneko.formats import Document, FormatError, Unit
from scriptneko.formats.builtins import default_registry
from scriptneko.adapters.format_files import GenericFileTemplate


class FormatTests(unittest.TestCase):
    def test_registry_normalizes_gender_once_without_changing_snapshot_or_adapter_state(self):
        from scriptneko.formats.contracts import Diagnostic
        raw, state = b"Opaque source snapshot", object()
        labels = ["M", "F", "unknown", "m", "MALE", " female ", "f", "N", "other"]
        original = Document("gender-contract", raw, tuple(
            Unit(str(index), "Source", speaker="Speaker", gender=gender, order=index)
            for index, gender in enumerate(labels)), state,
            diagnostics=(Diagnostic("fixture", "Original diagnostic"),))

        class GenderFormat:
            api_version = 1
            format_id = "gender-contract"

            def parse(self, raw, config):
                return original

            def render(self, document, translations, config):
                return document.raw

        self.registry.register(GenderFormat())
        normalized = self.registry.parse("gender-contract", raw, {})
        self.assertEqual([unit.gender for unit in normalized.units], ["M", "F", "unknown", "M", "M", "F", "F", "unknown", "unknown"])
        self.assertEqual([unit.gender for unit in original.units], labels)
        self.assertIs(normalized.state, state)
        self.assertEqual(normalized.raw, raw)
        self.assertEqual(normalized.digest, original.digest)
        self.assertEqual(normalized.diagnostics, original.diagnostics)
        self.assertIs(normalized.units[0], original.units[0])
        self.assertEqual(self.registry.render(normalized, {}, {}), raw)
        from scriptneko.formats.contracts import validate_document
        self.assertIs(validate_document(normalized), normalized)

    def test_registry_rejects_non_text_gender_from_a_format_plugin(self):
        class GenderFormat:
            api_version = 1
            format_id = "invalid-gender"

            def parse(self, raw, config):
                return Document(self.format_id, raw, (Unit("one", "Source", gender=config["gender"]),), None)

            def render(self, document, translations, config):
                return document.raw

        self.registry.register(GenderFormat())
        for gender in (None, False, 1, [], {}):
            with self.subTest(gender=gender), self.assertRaises(FormatError) as error:
                self.registry.parse("invalid-gender", b"Source", {"gender": gender})
            self.assertEqual(error.exception.diagnostic.code, "gender")
            self.assertEqual(error.exception.diagnostic.location, "one")

    def test_filesystem_snapshot_reads_whole_file_and_enforces_size_boundary(self):
        recipe = {'schema_version': 2, 'name': 'bounded', 'description': 'Synthetic',
                  'file_extension': '.json', 'template_type': 'json',
                  'config': {'mapping': {'records': ['entries', {'each': True}], 'id': {'mode': 'field', 'value': {'pointer': '/id'}}, 'sources': [{'pointer': '/source'}]}}}
        template = GenericFileTemplate(recipe, registry=self.registry)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.json'
            raw = json.dumps({'entries': [{'id': 'one', 'source': 'ą' * 70000}]}).encode()
            source.write_bytes(raw)
            document = template.read(source)
            self.assertEqual(document.raw, raw)
            self.assertEqual(document.units[0].source, 'ą' * 70000)
            source.write_bytes(b'{"entries":[{"id":"one","source":"Hello"}]}')
            with source.open('ab') as stream:
                while stream.tell() < 64 * 1024 * 1024:
                    stream.write(b' ' * min(64 * 1024, 64 * 1024 * 1024 - stream.tell()))
            self.assertEqual(template.read(source).units[0].source, 'Hello')
            with source.open('ab') as stream:
                stream.write(b' ')
            with self.assertRaises(FormatError) as error:
                template.read(source)
            self.assertEqual(error.exception.diagnostic.code, 'limit')

    def test_import_format_limits_accept_boundaries_and_reject_excess(self):
        config = {"mapping": {"records": ["entries", {"each": True}], "id": {"mode": "field", "value": {"pointer": "/id"}}, "sources": [{"pointer": "/source"}]}}
        raw = b'{"entries":[{"id":"one","source":"Hello"}]}'
        boundary = raw.ljust(64 * 1024 * 1024, b' ')
        self.assertEqual(self.registry.parse('json', boundary, config).units[0].source, 'Hello')
        with self.assertRaises(FormatError) as error:
            self.registry.parse('json', boundary + b' ', config)
        self.assertEqual(error.exception.diagnostic.code, 'limit')
        del boundary
        rows = [{'id': str(index), 'source': 'Hello'} for index in range(100000)]
        self.assertEqual(len(self.registry.parse('json', json.dumps({'entries': rows}).encode(), config).units), 100000)
        rows.append({'id': 'extra', 'source': 'Hello'})
        with self.assertRaises(FormatError) as error:
            self.registry.parse('json', json.dumps({'entries': rows}).encode(), config)
        self.assertEqual(error.exception.diagnostic.code, 'limit')
        for size in (1000000, 1000001):
            raw = json.dumps({'entries': [{'id': 'one', 'source': 'ą' * size}]}).encode()
            if size == 1000000:
                self.assertEqual(len(self.registry.parse('json', raw, config).units[0].source), size)
            else:
                with self.assertRaises(FormatError) as error:
                    self.registry.parse('json', raw, config)
                self.assertEqual(error.exception.diagnostic.code, 'limit')

    def test_msg_snapshot_preserves_commands_and_rejects_partial_blocks(self):
        raw = '// custom preamble\r\n#SPEAKER_ID "1"\r\n@A\r\n{\r\n<NS>Name<NE>\r\nHello\r\n<WAIT>\r\n}\r\n'
        document = self.registry.parse('msg', raw.encode(), {})
        self.assertEqual(document.units[0].speaker, 'Name')
        self.assertEqual(self.registry.render(document, {}, {}), raw.encode())
        self.assertEqual(self.registry.render(document, {'@A': 'New'}, {}), raw.replace('Hello', 'New').encode())
        self.assertEqual(self.registry.render(document, {'@A': ''}, {}), raw.replace('Hello', '').encode())
        with self.assertRaises(FormatError):
            self.registry.parse("msg", (raw + "@BROKEN\n{\nPartial").encode(), {})

    def test_empty_sc_line_does_not_consume_next_command_and_unity_rejects_malformed_text(
        self,
    ):
        raw = b".message 1 \n.command keep\n.message 2 Hello\n"
        parsed, output = self.roundtrip("sc", raw, {}, {"1": "New"})
        self.assertEqual(parsed.units[0].source, "New")
        self.assertIn(b".command keep\n", output)
        with self.assertRaises(FormatError):
            self.registry.parse("unity", b'[1]\n 1 string text = "bad\n', {})

    def test_xml_preview_rows_keep_inherited_and_shadowed_namespaces(self):
        from xml.dom import minidom

        config = {"base_unit_xpath": ".//u:entry", "namespace_map": {"u": "urn:rows", "v": "urn:inner"},
                  "id_source": "@id", "source_path": "v:text"}
        raw = b'<root xmlns="urn:rows" xmlns:v="urn:outer"><entry xmlns:v="urn:inner" id="one"><v:text>Hello <v:b>world</v:b>!</v:text></entry></root>'
        document = self.registry.parse("xml", raw, config)
        before = document.state[1].toxml()
        samples = self.registry.get("xml").preview_rows(document)
        row = minidom.parseString(samples[0]).documentElement
        self.assertEqual(row.namespaceURI, "urn:rows")
        self.assertEqual(row.firstChild.namespaceURI, "urn:inner")
        self.assertEqual(document.units[0].source, 'Hello <v:b>world</v:b>!')
        self.assertEqual(document.state[1].toxml(), before)
        self.assertEqual(self.registry.render(document, {}, config), raw)

    def setUp(self):
        self.registry = default_registry()

    def roundtrip(self, kind, raw, config, changes):
        parsed = self.registry.parse(kind, raw, config)
        self.assertEqual(self.registry.render(parsed, {}, config), raw)
        output = self.registry.render(parsed, changes, config)
        return self.registry.parse(kind, output, config), output

    def test_json_bom_newlines_nested_fields_empty_translation_and_foreign_data(self):
        config = {
            "mapping": {
                "records": ["entries", {"each": True}],
                "id": {"mode": "field", "value": {"pointer": "/id"}},
                "sources": [{"pointer": "/source"}],
                "targets": ["/target"],
            },
        }
        raw = (
            codecs.BOM_UTF8
            + b'{\r\n  "metadata": {"version": 7},\r\n  "entries": [{"id":"54.660","source":"Hello","target":"Old","unknown":[1,2]}]\r\n}\r\n'
        )
        parsed, output = self.roundtrip("json", raw, config, {"54.660": ""})
        self.assertEqual(parsed.units[0].target, "")
        self.assertTrue(output.startswith(codecs.BOM_UTF8))
        self.assertTrue(output.endswith(b"\r\n"))
        self.assertNotIn(b"\n", output.replace(b"\r\n", b""))
        values = json.loads(output)
        self.assertEqual(values["metadata"], {"version": 7})
        self.assertEqual(values["entries"][0]["unknown"], [1, 2])

    def test_json_keyed_and_fallback_recipes_keep_separate_source_and_target(self):
        config = {
            "mapping": {
                "records": [{"each": True}], "id": {"mode": "key"},
                "sources": [{"pointer": "/source"}, {"pointer": "/fallback"}],
                "targets": ["/text", "/raw"],
            },
        }
        raw = b'{"54.660":{"fallback":"Source", "raw":"Previous", "keep":true}}'
        parsed, output = self.roundtrip("json", raw, config, {"54.660": "New"})
        self.assertEqual(
            (parsed.units[0].source, parsed.units[0].target), ("Source", "New")
        )
        self.assertNotIn("text", json.loads(output)["54.660"])

    def test_json_required_rows_target_priority_and_preview_match_roundtrip(self):
        config = {"mapping": {
            "records": ["rows", {"each": True}],
            "id": {"mode": "field", "value": {"pointer": "/id"}},
            "sources": [{"pointer": "/source"}, {"pointer": "/fallback"}],
            "required": [{"pointer": "/ready"}], "targets": ["/target", "/legacy"],
        }}
        rows = [{"id": "skip", "source": "Skipped"},
                {"id": "null", "source": "Skipped null", "ready": None},
                {"id": "empty", "source": "", "fallback": "Fallback", "ready": False, "target": "", "legacy": ""},
                {"id": "value", "source": "Source", "ready": 0, "target": "", "legacy": "Previous"},
                {"id": "absent", "source": "Third", "ready": "", "keep": {"nested": True}}]
        raw = json.dumps({"rows": rows, "metadata": 7}).encode()
        document = self.registry.parse("json", raw, config)
        self.assertEqual([(u.key, u.source, u.target) for u in document.units],
                         [("empty", "Fallback", ""), ("value", "Source", "Previous"), ("absent", "Third", None)])
        adapter = self.registry.get("json")
        samples = adapter.preview_rows(document, config)
        self.assertEqual(samples, rows[2:])
        samples[-1]["keep"]["nested"] = False
        self.assertTrue(adapter.preview_rows(document, config)[-1]["keep"]["nested"])
        parsed, output = self.roundtrip("json", raw, config, {"empty": "New", "value": "", "absent": "Added"})
        values = json.loads(output)
        self.assertEqual(values["rows"][:2], rows[:2])
        self.assertEqual(values["rows"][2]["target"], "New")
        self.assertEqual(values["rows"][3]["legacy"], "")
        self.assertEqual(values["rows"][4]["target"], "Added")
        self.assertTrue(values["rows"][4]["keep"]["nested"])
        self.assertEqual([u.target for u in parsed.units], ["New", "", "Added"])

    def test_json_duplicate_ids_object_keys_and_malformed_are_diagnostic_errors(self):
        for raw in (
            b"{",
            b'{"a":1,"a":2}',
            b'[{"id":"1","text":"A"},{"id":"1","text":"B"}]',
        ):
            with self.subTest(raw=raw), self.assertRaises(FormatError):
                self.registry.parse(
                    "json", raw, {"mapping": {"records": [{"each": True}],
                        "id": {"mode": "field", "value": {"pointer": "/id"}},
                        "sources": [{"pointer": "/text"}]}}
                )

    def test_csv_quoted_delimiters_multiline_and_other_columns(self):
        config = {
            "id_column": 0,
            "text_column": 1,
            "gender_column": 2,
            "delimiter": ";",
        }
        raw = b'54.660;"Hello;\r\nfriend";f;preserve\r\n54.661;Other;m;unchanged\r\n'
        parsed, output = self.roundtrip(
            "csv", raw, config, {"54.660": 'New; "quoted"\nline'}
        )
        self.assertEqual(parsed.units[0].source, 'New; "quoted"\nline')
        self.assertEqual(parsed.units[0].gender, "F")
        self.assertIn(b";f;preserve\r\n", output)
        self.assertEqual(parsed.units[1].source, "Other")

    def test_csv_speaker_and_explicitly_absent_gender_roundtrip(self):
        config = {
            "has_header": True,
            "delimiter": ",",
            "id_column": 0,
            "text_column": 1,
            "speaker_column": 2,
            "gender_column": None,
        }
        raw = b"id,text,speaker\none,Hello,Alice\ntwo,Bye,\n"
        parsed, output = self.roundtrip("csv", raw, config, {"one": "Czesc"})
        self.assertEqual(parsed.units[0].speaker, "Alice")
        self.assertEqual(parsed.units[0].gender, "unknown")
        self.assertIsNone(parsed.units[1].speaker)
        self.assertIn(b"Czesc,Alice", output)
        # Missing gender option remains compatible with historical column 1.
        legacy = self.registry.parse("csv", b"one;f;Hello", {"text_column": 2, "gender_column": 1})
        self.assertEqual(legacy.units[0].gender, "F")
        zero = self.registry.parse(
            "csv",
            b"Alice;one;Hello",
            {
                "id_column": 1,
                "text_column": 2,
                "speaker_column": 0,
                "gender_column": None,
            },
        )
        self.assertEqual(zero.units[0].speaker, "Alice")

    def test_csv_recipe_supplies_speaker_to_translator_and_editor(self):
        recipe = {'schema_version': 2,
            "name": "CSV with speakers",
            "template_type": "csv",
            "file_extension": ".csv",
            "config": {
                "delimiter": ",",
                "has_header": True,
                "id_column": 0,
                "text_column": 1,
                "speaker_column": 2,
                "gender_column": None,
            },
        }
        template = GenericFileTemplate(recipe)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "dialogue.csv"
            path.write_bytes(b"id,text,speaker\none,Hello,Alice\n")
            self.assertEqual(
                template.extract_texts(path), [("one", "unknown", "Hello", "Alice")]
            )
            self.assertEqual(
                template.extract_editor_units(path),
                [("one", "unknown", "Hello", "Alice", None)],
            )
            template.save_translations(path, {"one": "Czesc"})
            self.assertEqual(
                template.extract_texts(path), [("one", "unknown", "Czesc", "Alice")]
            )

    def test_csv_row_identity_target_preview_and_short_rows_roundtrip(self):
        config = {"has_header": True, "delimiter": ";", "id_column": 0, "text_column": 1,
                  "target_column": 2, "id_mode": "row", "gender_column": None}
        raw = b'id;source;target\r\n;"First;\r\nline";\r\n\r\n;Second;Old\r\n;Third'
        document = self.registry.parse("csv", raw, config)
        self.assertEqual([(u.key, u.target) for u in document.units], [("row:1", ""), ("row:3", "Old"), ("row:4", None)])
        self.assertEqual(document.units[0].source, "First;\r\nline")
        samples = self.registry.get("csv").preview_rows(document)
        self.assertEqual(samples[-1], ["", "Third"])
        samples[-1][1] = "Mutated copy"
        self.assertEqual(self.registry.get("csv").preview_rows(document)[-1], ["", "Third"])
        parsed, output = self.roundtrip("csv", raw, config, {"row:1": "New; value", "row:3": "", "row:4": "Added"})
        self.assertEqual([u.target for u in parsed.units], ["New; value", "", "Added"])
        self.assertEqual([u.source for u in parsed.units], [u.source for u in document.units])
        self.assertIn(b'\r\n\r\n', output)
        self.assertTrue(output.startswith(b'id;source;target\r\n'))
        self.assertFalse(output.endswith(b'\n'))
        extended = {**config, "target_column": 5}
        parsed, _ = self.roundtrip("csv", raw, extended, {"row:4": "Extended"})
        self.assertEqual(parsed.units[-1].target, "Extended")
        self.assertEqual(parsed.units[-1].source, "Third")
        source_config = {k: v for k, v in config.items() if k != "target_column"}
        parsed, _ = self.roundtrip("csv", raw, source_config, {"row:4": "Source changed"})
        self.assertEqual(parsed.units[-1].source, "Source changed")

    def test_csv_rejects_invalid_column_types_before_indexing(self):
        for column in (
            "id_column",
            "text_column",
            "gender_column",
            "speaker_column",
            "target_column",
        ):
            for value in (-1, True, "1", 1.5):
                with (
                    self.subTest(column=column, value=value),
                    self.assertRaises(FormatError),
                ):
                    self.registry.parse("csv", b"one;Hello", {'gender_column': None, column: value})
        for column in ("id_column", "text_column", "target_column"):
            with self.subTest(column=column), self.assertRaises(FormatError):
                self.registry.parse("csv", b"one;Hello", {'gender_column': None, column: None})

    def test_sc_preserves_commands_indent_crlf_voice_and_backslashes(self):
        raw = b"// metadata\r\n  .message 17 voice-id Name Hello\r\n.jump 90\r\n.message 18 Bye"
        parsed, output = self.roundtrip("sc", raw, {}, {"17": r"Text \1 {tag}"})
        self.assertEqual(parsed.units[0].speaker, "Name")
        self.assertEqual(
            output,
            b"// metadata\r\n  .message 17 voice-id Name Text \\1 {tag}\r\n.jump 90\r\n.message 18 Bye",
        )
        with self.assertRaises(FormatError):
            self.registry.render(parsed, {"17": "two\nlines"}, {})

    def test_unity_quotes_newlines_and_indices_are_escaped_and_preserved(self):
        raw = b'Header\r\n [0]\r\n  1 string text = "{Person} Hello"\r\n  keep = 42\r\n [1]\r\n  1 string text = "Other"'
        parsed, output = self.roundtrip(
            "unity", raw, {}, {"[0]": '{Person} "Hi"\nNext'}
        )
        self.assertEqual(parsed.units[0].source, '{Person} "Hi"\nNext')
        self.assertIn(b"  keep = 42\r\n", output)
        self.assertEqual(parsed.units[1].source, "Other")

    def test_xml_namespace_comments_prolog_target_and_inline_elements(self):
        config = {
            "base_unit_xpath": ".//x:unit",
            "id_source": "@id",
            "source_path": "x:source",
            "target_path": "x:target",
            "namespace_map": {"x": "urn:test"},
            "write_target": True,
        }
        raw = b'<?xml version="1.0" encoding="UTF-8"?>\r\n<!--keep-->\r\n<x:root xmlns:x="urn:test"><x:unit id="54.660" custom="42"><x:source>Hello <x:b n="1">friend</x:b>!</x:source><x:target/></x:unit></x:root>\r\n'
        parsed, output = self.roundtrip(
            "xml", raw, config, {"54.660": 'Hi <x:b n="1">reader</x:b>!'}
        )
        self.assertIn("Hello", parsed.units[0].source)
        self.assertIn("reader", parsed.units[0].target)
        self.assertIn(b"<!--keep-->", output)
        self.assertIn(b'custom="42"', output)
        self.assertIn(b'xmlns:x="urn:test"', output)
        self.assertTrue(output.endswith(b"\r\n"))
        with self.assertRaises(FormatError):
            self.registry.render(parsed, {"54.660": "No inline tag"}, config)

    def test_xml_missing_target_uses_selector_namespace_and_roundtrips(self):
        raw = b'<root xmlns="urn:source"><entry id="one"><source>Hello</source><keep value="1"/></entry></root>'
        base = {"base_unit_xpath": ".//s:entry", "id_source": "@id", "source_path": "s:source",
                "namespace_map": {"s": "urn:source", "t": "urn:translation"}, "write_target": True}
        for path, namespaces in [("t:target", base["namespace_map"]),
                                 ("target", base["namespace_map"]),
                                 ("target", {**base["namespace_map"], "": "urn:translation"}),
                                 ("{https://example.invalid/translation}target", base["namespace_map"])]:
            with self.subTest(path=path, namespaces=namespaces):
                config = {**base, "target_path": path, "namespace_map": namespaces}
                document = self.registry.parse("xml", raw, config)
                self.assertIsNone(document.units[0].target)
                before = document.state[1].toxml()
                parsed, output = self.roundtrip("xml", raw, config, {"one": ""})
                self.assertEqual(parsed.units[0].target, "")
                self.assertEqual(parsed.units[0].source, "Hello")
                self.assertIn(b'<keep value="1"/>', output)
                self.assertEqual(document.state[1].toxml(), before)
                output = self.registry.render(parsed, {"one": "New < & text"}, config)
                self.assertEqual(self.registry.parse("xml", output, config).units[0].target, "New < & text")

    def test_xml_new_target_preserves_inline_namespace_scope_and_repeat_render(self):
        config = {"base_unit_xpath": ".//s:entry", "id_source": "@id", "source_path": "s:source",
                  "target_path": "{urn:translation}target", "write_target": True,
                  "namespace_map": {"s": "urn:source"}}
        raw = b'<r:root xmlns:r="urn:source"><r:entry id="one"><r:source>Hello <r:b emphasis="yes">world</r:b></r:source></r:entry></r:root>'
        document = self.registry.parse("xml", raw, config)
        output = self.registry.render(document, {"one": 'New <r:b emphasis="yes">text</r:b>'}, config)
        parsed = self.registry.parse("xml", output, config)
        self.assertEqual(parsed.units[0].source, document.units[0].source)
        self.assertIn('New', parsed.units[0].target)
        from xml.etree import ElementTree as ET
        root = ET.fromstring(output)
        self.assertEqual(root.find('.//{urn:translation}target')[0].tag, '{urn:source}b')
        repeated = self.registry.render(parsed, {"one": parsed.units[0].target}, config)
        self.assertEqual(self.registry.parse("xml", repeated, config).units[0].target, parsed.units[0].target)
        with self.assertRaises(FormatError):
            self.registry.render(document, {"one": 'New <r:b emphasis="changed">text</r:b>'}, config)

    def test_xml_inline_without_namespace_stays_unqualified_in_namespaced_target(self):
        config = {"base_unit_xpath": ".//entry", "id_source": "@id", "source_path": "source",
                  "target_path": "{urn:translation}target", "write_target": True}
        raw = b'<root><entry id="one"><source>Hello <b>world</b></source></entry></root>'
        parsed, output = self.roundtrip("xml", raw, config, {"one": "New <b>text</b>"})
        from xml.etree import ElementTree as ET
        self.assertEqual(ET.fromstring(output).find('.//{urn:translation}target')[0].tag, 'b')
        self.assertIn('xmlns=""', parsed.units[0].target)
        self.assertEqual(parsed.units[0].source, 'Hello <b>world</b>')

    def test_xml_nested_target_and_missing_path_do_not_overwrite_source_or_output(self):
        config = {"base_unit_xpath": ".//entry", "id_source": "@id", "source_path": "source",
                  "target_path": "translations/target", "write_target": True}
        raw = b'<root><entry id="one"><source>Hello</source><translations><target>Old</target></translations></entry></root>'
        parsed, _ = self.roundtrip("xml", raw, config, {"one": ""})
        self.assertEqual((parsed.units[0].source, parsed.units[0].target), ("Hello", ""))
        legacy = {**config, "write_target": False}
        parsed, _ = self.roundtrip("xml", raw, legacy, {"one": "New source"})
        self.assertEqual((parsed.units[0].source, parsed.units[0].target), ("New source", "Old"))
        recipe = {'schema_version': 2, "name": "XML target", "template_type": "xml", "file_extension": ".xml", "config": config}
        with tempfile.TemporaryDirectory() as temporary:
            source, output = Path(temporary) / "source.xml", Path(temporary) / "output.xml"
            source.write_bytes(raw.replace(b'<translations><target>Old</target></translations>', b''))
            output.write_bytes(b'previous good output')
            with self.assertRaises(FormatError) as caught:
                GenericFileTemplate(recipe).save_translations(source, {"one": "New"}, output)
            self.assertEqual(caught.exception.diagnostic.code, "target_path")
            self.assertEqual(output.read_bytes(), b'previous good output')

    def test_xml_rejects_dtd_and_preserves_literal_characters(self):
        config = {
            "base_unit_xpath": ".//unit",
            "id_source": "@id",
            "source_path": "source",
        }
        with self.assertRaises(FormatError):
            self.registry.parse(
                "xml", b'<!DOCTYPE root [<!ENTITY x "value">]><root/>', config
            )
        parsed, _ = self.roundtrip(
            "xml",
            b'<root><unit id="1"><source>A &amp; B</source><foreign/></unit></root>',
            config,
            {"1": "C < D & E"},
        )
        self.assertEqual(parsed.units[0].source, "C < D & E")

    def test_msg_keeps_preamble_control_tags_comments_and_other_blocks(self):
        raw = b'// private command\r\n//----------------\r\n@KEY_1\r\n#SPEAKER_ID "2"\r\n{\r\n<NS>Name<NE><VOICE v1>Hello<WAIT>\r\n}\r\n// keep comment\r\n@KEY_2\r\n{\r\nOther\r\n}\r\n'
        parsed, output = self.roundtrip("msg", raw, {}, {"@KEY_1": "Changed"})
        self.assertEqual(parsed.units[0].source, "Changed")
        self.assertEqual(parsed.units[0].speaker, "Name")
        self.assertEqual(output, raw.replace(b"Hello", b"Changed"))

    def test_encoding_errors_do_not_replace_good_file(self):
        recipe = {'schema_version': 2,
            "name": "test",
            "file_extension": ".csv",
            "template_type": "csv",
            "config": {"encoding": "ascii", "delimiter": ",", "id_column": 0, "text_column": 1,
                       "gender_column": None},
        }
        template = GenericFileTemplate(recipe)
        with tempfile.TemporaryDirectory() as root:
            source, output = Path(root) / "source.csv", Path(root) / "out.csv"
            source.write_bytes(b'1,Old')
            output.write_bytes(b"previous output")
            with self.assertRaises(FormatError):
                template.save_translations(source, {"1": "ż"}, output)
            self.assertEqual(output.read_bytes(), b"previous output")
            with patch(
                "scriptneko.adapters.format_files.os.replace",
                side_effect=OSError("disk failure"),
            ):
                with self.assertRaises(OSError):
                    template.save_translations(source, {"1": "New"}, output)
            self.assertEqual(output.read_bytes(), b"previous output")
            self.assertEqual(list(Path(root).glob(".format-*")), [])

    def test_unknown_keys_and_future_recipe_versions_fail_closed(self):
        parsed = self.registry.parse("sc", b".message 1 Hello", {})
        with self.assertRaises(FormatError):
            self.registry.render(parsed, {"2": "Lost"}, {})
        with self.assertRaises(FormatError):
            GenericFileTemplate({"schema_version": 3})

    def test_recipe_schema_matches_runtime_validation_for_known_options(self):
        from jsonschema import Draft202012Validator
        from scriptneko.formats.recipes import validate_recipe

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/format-recipe.schema.json"
            ).read_text()
        )
        validator = Draft202012Validator(schema)
        recipe = {'schema_version': 2,
            "name": "csv",
            "file_extension": ".csv",
            "template_type": "csv",
            "config": {'gender_column': 1, },
        }
        for options in (
            {"delimiter": ";", "text_column": 1, "has_header": True},
            {"extension_option": {"anything": True}},
            {"gender_column": None, "speaker_column": 0},
            {"speaker_column": None},
        ):
            validator.validate(recipe | {"config": {"gender_column": 1} | options})
            validate_recipe(recipe | {"config": {"gender_column": 1} | options})
        for options in (
            {"delimiter": "\n"},
            {"text_column": -1},
            {"speaker_column": -1},
            {"speaker_column": True},
            {"gender_column": "1"},
            {"has_header": "true"},
            {"namespace_map": []},
            {"encoding": 3},
        ):
            bad = recipe | {"config": {'gender_column': 1} | options}
            self.assertTrue(list(validator.iter_errors(bad)))
            with self.assertRaises(FormatError):
                validate_recipe(bad)

    def test_new_adapter_needs_no_dispatcher_changes_and_ambiguity_is_explicit(self):
        class Pipe:
            api_version, format_id = 1, "test.pipe"

            def parse(self, raw, config):
                return Document(self.format_id, raw, (Unit("key", raw.decode()),), None)

            def render(self, document, translations, config):
                return translations["key"].encode()

        self.registry.register(Pipe())
        recipe = {'schema_version': 2,
            "name": "pipe",
            "file_extension": ".pipe",
            "template_type": "test.pipe",
            "config": {},
        }
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "a.pipe"
            path.write_bytes(b"Hello")
            template = GenericFileTemplate(recipe, registry=self.registry)
            self.assertEqual(template.extract_texts(path)[0][2], "Hello")
            template.save_translations(path, {"key": "New"})
            self.assertEqual(path.read_bytes(), b"New")
        matches, _ = self.registry.identify(
            b"Hello", [recipe, recipe | {"name": "another"}]
        )
        self.assertEqual(matches, ["pipe", "another"])


if __name__ == "__main__":
    unittest.main()
