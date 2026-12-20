"""Synthetic cross-table deduplication and protected-conflict tests."""
from dataclasses import replace
from io import StringIO
from csv import DictReader
import unittest

from plugins.vn_unity_container.simple_textasset import decode
from plugins.vn_unity_container.yarn_bundle import YarnBundleFormat, VARIANT, pack, unpack
from scriptneko.sdk import FormatError
from tests.test_unity_yarn_textasset import csv_doc, native

CFG = {'variant': VARIANT, 'unity_version': '2020.3.49f1'}


def row(key, value): return [key, value, 'owned.yarn', 'Start', '1']


class YarnBundleTests(unittest.TestCase):
    def setUp(self):
        self.raw = pack((('object-000000', native(csv_doc([
                         row('line:shared', 'Hello'), row('line:protected', 'Use {name}'),
                         row('line:conflict', 'First'), row('line:only-a', 'First only')]))),
                         ('object-000001', native(csv_doc([
                         row('line:shared', 'Hello'), row('line:protected', 'Use {name}'),
                         row('line:conflict', 'Second'), row('line:only-b', 'Second only')])))))
        self.codec = YarnBundleFormat()

    def test_deduplicates_and_keeps_conflicts_and_controls_protected(self):
        doc = self.codec.parse(self.raw, CFG)
        self.assertEqual([unit.key for unit in doc.units], ['line:shared', 'line:only-a', 'line:only-b'])
        self.assertEqual(doc.state.protected_groups, 2)
        self.assertEqual(self.codec.render(doc, {}, CFG), self.raw)

    def test_one_edit_is_written_to_each_matching_occurrence(self):
        doc = self.codec.parse(self.raw, CFG)
        result = self.codec.render(doc, {'line:shared': 'Shared translation'}, CFG)
        tables = []
        for _, raw in unpack(result):
            tables.append({row['id']: row['text'] for row in DictReader(StringIO(decode(raw).text))})
        self.assertEqual([table['line:shared'] for table in tables], ['Shared translation'] * 2)
        self.assertEqual([table['line:conflict'] for table in tables], ['First', 'Second'])
        self.assertEqual([table['line:protected'] for table in tables], ['Use {name}'] * 2)

    def test_one_protected_occurrence_protects_the_whole_group(self):
        raw = pack((('object-000000', native(csv_doc([row('line:a', 'Hello')]))),
                    ('object-000001', native(csv_doc([row('line:a', 'Use {x}')])))))
        doc = self.codec.parse(raw, CFG)
        self.assertEqual(doc.units, ())
        self.assertEqual(doc.state.protected_groups, 1)

    def test_same_id_and_text_with_different_context_is_protected(self):
        raw = pack((('object-000000', native(csv_doc([row('line:a', 'Hello')]))),
                    ('object-000001', native(csv_doc([['line:a', 'Hello', 'other.yarn', 'Start', '1']])))))
        doc = self.codec.parse(raw, CFG)
        self.assertEqual(doc.units, ())
        self.assertEqual(doc.state.protected_groups, 1)

    def test_rejects_unknown_controls_and_tampered_document(self):
        doc = self.codec.parse(self.raw, CFG)
        for changes in ({'line:conflict': 'Override'}, {'line:shared': 'Use {bad}'}, {'line:missing': 'X'}):
            with self.subTest(changes=changes), self.assertRaises(FormatError):
                self.codec.render(doc, changes, CFG)
        with self.assertRaises(FormatError): self.codec.render(replace(doc, units=()), {}, CFG)

    def test_rejects_malformed_or_duplicate_envelopes(self):
        with self.assertRaises(FormatError): unpack(self.raw[:-1])
        with self.assertRaises(FormatError): unpack(self.raw + b'extra')
        with self.assertRaises(FormatError): pack((('object-000000', b'a'), ('object-000000', b'b')))
        with self.assertRaises(FormatError): pack((('invalid', b'a'),))


if __name__ == '__main__': unittest.main()
