# SPDX-License-Identifier: GPL-3.0-only
"""Literal-only name context; names and their native operands remain unedited."""
from dataclasses import replace
import struct
import unittest

from plugins.vn_bgi import scenario
from scriptneko.sdk import FormatError
from tests.test_rewrite_bgi_grammar import compiled
from tests.test_rewrite_bgi_scenario import PLAIN


class BgiLiteralSpeakerTests(unittest.TestCase):
    def setUp(self):
        self.adapter = scenario.BgiScenario()

    def test_adjacent_plain_name_is_context_and_keeps_original_native_bytes(self):
        raw, base = compiled([(3, ('Owned speaker',)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        document = self.adapter.parse(raw, PLAIN)
        self.assertEqual(document.units[0].speaker, 'Owned speaker')
        self.assertEqual(self.adapter.render(document, {}, PLAIN), raw)
        output = self.adapter.render(document, {document.units[0].key: 'Changed.'}, PLAIN)
        self.assertEqual(output[:base + 12], raw[:base + 12])
        self.assertEqual(output[base + 16:len(raw)], raw[base + 16:])
        self.assertEqual(self.adapter.parse(output, PLAIN).units[0].speaker, 'Owned speaker')
        self.assertIn(b'Owned speaker\0', output)

    def test_missing_nonadjacent_blank_or_control_names_are_not_inferred(self):
        cases = [
            [(3, ('Owned message.',)), (0x140, ()), (0x1b, ())],
            [(3, ('Owned name',)), (0, (0,)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())],
            [(3, ('\u3000 ',)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())],
            [(3, ('[name]control',)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())],
        ]
        for instructions in cases:
            raw, _ = compiled(instructions)
            with self.subTest(instructions=instructions):
                self.assertIsNone(self.adapter.parse(raw, PLAIN).units[0].speaker)

    def test_branch_entry_at_second_push_cannot_inherit_literal_name(self):
        raw, base = compiled([(1, (16,)), (3, ('Owned name',)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        self.assertIsNone(self.adapter.parse(raw, PLAIN).units[0].speaker)
        full_pair_entry = bytearray(raw)
        struct.pack_into('<i', full_pair_entry, base + 4, 8)
        self.assertEqual(self.adapter.parse(bytes(full_pair_entry), PLAIN).units[0].speaker, 'Owned name')

    def test_opaque_pool_strings_keep_raw_bytes_and_do_not_hide_plain_dialogue(self):
        raw, base = compiled([
            (3, ('Owned name',)), (3, ('Owned message.',)), (0x140, ()),
            (3, ('Other name',)), (3, ('Opaque message.',)), (0x140, ()),
            (3, ('Opaque speaker',)), (3, ('Plain narration.',)), (0x140, ()),
            (0x1b, ())])
        raw = raw.replace(b'Opaque message.', b'\xf5 Opaque messag').replace(
            b'Opaque speaker', b'\xf5 Opaque speak')
        with self.assertRaises(FormatError):
            self.adapter.parse(raw, PLAIN)
        config = dict(PLAIN, variant=scenario.OPAQUE_VARIANT)
        document = self.adapter.parse(raw, config)
        self.assertEqual([(u.source, u.speaker) for u in document.units], [
            ('Owned message.', 'Owned name'), ('Plain narration.', None)])
        self.assertEqual(self.adapter.render(document, {}, config), raw)
        output = self.adapter.render(document, {document.units[0].key: 'Changed.'}, config)
        self.assertEqual(output[:base + 12], raw[:base + 12])
        self.assertEqual(output[base + 16:len(raw)], raw[base + 16:])
        self.assertEqual(self.adapter.parse(output, config).units[0].speaker, 'Owned name')

    def test_speaker_metadata_forgery_is_refused(self):
        raw, _ = compiled([(3, ('Owned name',)), (3, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        document = self.adapter.parse(raw, PLAIN)
        forged = replace(document, units=(replace(document.units[0], speaker='Forged'),))
        with self.assertRaises(FormatError):
            self.adapter.render(forged, {}, PLAIN)


if __name__ == '__main__':
    unittest.main()
