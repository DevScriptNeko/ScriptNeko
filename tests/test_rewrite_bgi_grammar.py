# SPDX-License-Identifier: GPL-3.0-only
"""Owned bytecode framing regressions for the observed primary-arity expansion."""
import struct
import unittest

from plugins.vn_bgi import scenario
from scriptneko.sdk import FormatError
from tests.test_rewrite_bgi_scenario import PLAIN, fixture


def compiled(instructions, strings=()):
    original, metadata = fixture([])
    header = original[:metadata['base']]
    code = bytearray()
    references = []
    for opcode, operands in instructions:
        code.extend(struct.pack('<I', opcode))
        for value in operands:
            if isinstance(value, str):
                references.append((len(code), value))
                value = 0
            code.extend(struct.pack('<i', value))
    pool = bytearray()
    for offset, text in references:
        struct.pack_into('<i', code, offset, len(code) + len(pool))
        pool.extend(text.encode('cp932') + b'\0')
    for text in strings:
        pool.extend(text.encode('cp932') + b'\0')
    return header + code + pool, len(header)


class BgiObservedGrammarTests(unittest.TestCase):
    def setUp(self):
        self.adapter = scenario.BgiScenario()

    def test_new_scalar_operands_are_data_and_append_patches_only_message_pointer(self):
        raw, base = compiled([
            (0x08, (-1,)), (0x0a, (0x7fffffff,)), (0x1a, ()),
            (0x03, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        document = self.adapter.parse(raw, PLAIN)
        self.assertEqual([unit.source for unit in document.units], ['Owned message.'])
        changed = self.adapter.render(document, {document.units[0].key: 'Changed.'}, PLAIN)
        pointer = base + 24
        self.assertEqual(changed[:pointer], raw[:pointer])
        self.assertEqual(changed[pointer + 4:len(raw)], raw[pointer + 4:])
        self.assertEqual(struct.unpack_from('<i', changed, base + 4)[0], -1)
        self.assertEqual(struct.unpack_from('<i', changed, base + 12)[0], 0x7fffffff)
        self.assertEqual(self.adapter.parse(changed, PLAIN).units[0].source, 'Changed.')
        self.assertEqual(self.adapter.render(document, {}, PLAIN), raw)

    def test_new_scalar_missing_operand_is_truncated_not_an_implicit_noop(self):
        original, metadata = fixture([])
        for opcode in (0x08, 0x0a):
            raw = original[:metadata['base']] + struct.pack('<I', opcode)
            with self.subTest(opcode=opcode), self.assertRaises(FormatError) as caught:
                self.adapter.parse(raw, PLAIN)
            self.assertEqual(caught.exception.diagnostic.code, 'truncated')

    def test_sparse_gaps_and_unobserved_primary_arities_still_refuse(self):
        # 0x27 lies between admitted arithmetic IDs; 0x7b has three words in
        # the primary declaration but was not observed in this admitted corpus.
        for opcode in (0x27, 0x7b, 0x441, 0xffffffff):
            raw, _ = compiled([(opcode, ()), (0x1b, ())])
            with self.subTest(opcode=opcode), self.assertRaises(FormatError) as caught:
                self.adapter.parse(raw, PLAIN)
            self.assertEqual(caught.exception.diagnostic.code, 'opcode')

    def test_choice_and_other_calls_are_framed_without_becoming_text_units(self):
        raw, _ = compiled([
            (0x03, ('Owned choice.',)), (0x160, ()),
            (0x03, ('Owned other argument.',)), (0x149, ()),
            (0x03, ('[control]opaque',)), (0x140, ()),
            (0x03, ('Owned message.',)), (0x140, ()), (0x1b, ())])
        document = self.adapter.parse(raw, PLAIN)
        self.assertEqual([unit.source for unit in document.units], ['Owned message.'])
        self.assertEqual(document.state.opaque_messages, 1)
        changed = self.adapter.render(document, {document.units[0].key: 'Changed.'}, PLAIN)
        for opaque in (b'Owned choice.\0', b'Owned other argument.\0', b'[control]opaque\0'):
            self.assertIn(opaque, changed)

    def test_branch_targets_cannot_land_in_new_scalar_operands(self):
        raw, base = compiled([
            (0x01, (12,)), (0x08, (7,)), (0x1a, ()), (0x1b, ())])
        with self.assertRaises(FormatError) as caught:
            self.adapter.parse(raw, PLAIN)
        self.assertEqual(caught.exception.diagnostic.code, 'address')
        corrected = bytearray(raw)
        struct.pack_into('<i', corrected, base + 4, 16)
        self.assertEqual(self.adapter.parse(bytes(corrected), PLAIN).units, ())


if __name__ == '__main__':
    unittest.main()
