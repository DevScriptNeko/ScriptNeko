"""Synthetic safety checks only; no copyrighted game text or files."""
from dataclasses import replace
from io import StringIO
import csv
import struct
import unittest
from plugins.vn_unity_container.yarn_textasset import YarnTextAsset, VARIANT
from plugins.vn_unity_container.simple_textasset import decode
from scriptneko.sdk import FormatError
from scriptneko.game_assets.registry import validate_configuration

CONFIG = {'variant': VARIANT, 'unity_version': '2020.3.49f1'}


def native(table, bom=False):
    def field(value):
        raw = struct.pack('<i', len(value)) + value
        return raw + bytes((-len(raw)) % 4)
    return field(b'owned') + field((b'\xef\xbb\xbf' if bom else b'') + table.encode('utf8'))


def csv_doc(items):
    output = StringIO(newline='')
    writer = csv.writer(output, lineterminator='\r\n')
    writer.writerow(['id', 'text', 'file', 'node', 'lineNumber'])
    writer.writerows(items)
    return output.getvalue()


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.codec = YarnTextAsset()
        self.rows = [['line:a', 'Hello, world!', 'owned.yarn', 'Start', '3'],
                     ['line:b', 'Use {name}', 'owned.yarn', 'Start', '4'],
                     ['special-id', 'Protected', 'owned.yarn', 'Start', '5']]
        self.raw = native(csv_doc(self.rows), bom=True)

    def test_only_plain_lines_and_exact_noop(self):
        doc = self.codec.parse(self.raw, CONFIG)
        self.assertEqual([u.source for u in doc.units], ['Hello, world!'])
        self.assertEqual(doc.state.excluded, 2)
        self.assertEqual(self.codec.render(doc, {}, CONFIG), self.raw)

    def test_edit_preserves_all_other_columns_and_values(self):
        doc = self.codec.parse(self.raw, CONFIG)
        result = self.codec.render(doc, {doc.units[0].key: 'A different line, safely.'}, CONFIG)
        table = list(csv.reader(StringIO(decode(result).text)))
        self.assertEqual(table[1], ['line:a', 'A different line, safely.', 'owned.yarn', 'Start', '3'])
        self.assertEqual(table[2:], self.rows[1:])
        self.assertEqual(decode(result).bom, b'\xef\xbb\xbf')

    def test_rejects_controls_and_unknown_key(self):
        doc = self.codec.parse(self.raw, CONFIG)
        for changes in ({doc.units[0].key: 'Use {other}'}, {'row-000003': 'intrusion'},
                        {doc.units[0].key: 'Hello\ncommand'}):
            with self.subTest(changes=changes), self.assertRaises(FormatError):
                self.codec.render(doc, changes, CONFIG)

    def test_duplicate_id_including_excluded_row_is_rejected(self):
        table = csv_doc([self.rows[0], ['line:a', 'Use {name}', 'owned.yarn', 'Start', '9']])
        with self.assertRaises(FormatError): self.codec.parse(native(table), CONFIG)

    def test_tampering_and_wrong_variant_are_rejected(self):
        validate_configuration(self.codec, CONFIG)
        doc = self.codec.parse(self.raw, CONFIG)
        with self.assertRaises(FormatError): self.codec.render(replace(doc, units=()), {}, CONFIG)
        with self.assertRaises(FormatError): self.codec.parse(self.raw, {'variant': VARIANT, 'unity_version': 'wrong'})

    def test_corrupt_native_length_is_rejected(self):
        with self.assertRaises(FormatError): self.codec.parse(b'\xff\xff\xff\x7f' + bytes(20), CONFIG)

    def test_unknown_schema_or_native_tail_is_rejected(self):
        with self.assertRaises(FormatError): self.codec.parse(native('id,text\r\nline:a,Hello\r\n'), CONFIG)
        with self.assertRaises(FormatError): self.codec.parse(self.raw + b'unknown', CONFIG)

    def test_unqualified_ids_and_source_commands_are_never_exposed(self):
        table = csv_doc([['line:../bad', 'Hello', 'owned.yarn', 'Start', '3'],
                         ['line:b', '-> jump', 'owned.yarn', 'Start', '4'],
                         ['line:c', 'Okay', 'owned.yarn', 'Start', '5']])
        doc = self.codec.parse(native(table), CONFIG)
        self.assertEqual([unit.source for unit in doc.units], ['Okay'])
        self.assertEqual(doc.state.excluded, 2)

    def test_rejects_empty_and_non_string_targets(self):
        doc = self.codec.parse(self.raw, CONFIG)
        for value in ('', None, b'bytes'):
            with self.subTest(value=value), self.assertRaises(FormatError):
                self.codec.render(doc, {doc.units[0].key: value}, CONFIG)


if __name__ == '__main__': unittest.main()
