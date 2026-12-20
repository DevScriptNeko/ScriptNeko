"""Original terminal-pointer LIN2 fixtures; no DR1 assets or original strings."""
from dataclasses import replace
import random
import struct
import unittest

from plugins.vn_agar.lin_text import Lin2FixedText, TERMINAL_VARIANT, VARIANT
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': TERMINAL_VARIANT}


def fixture(texts=None):
    texts = ['Owned text.\n', '<CLT 3>opaque<CLT>\n', 'Other row!\n'] if texts is None else texts
    records = [b'\xff\xfe' + text.encode('utf-16-le') + b'\0\0' for text in texts]
    cursor = 8 + len(records) * 4
    offsets = []
    for record in records:
        offsets.append(cursor)
        cursor += len(record)
    table = struct.pack('<I', len(records)) + b''.join(struct.pack('<I', n) for n in offsets) + struct.pack('<I', cursor)
    body = table + b''.join(records)
    body += b'\0' * ((-len(body)) % 4)
    prefix = b'\x70\x02\0\0\x70\xff\0\0'  # owned opaque bytes, not executed/interpreted
    return struct.pack('<4I', 2, 16, 24, 24 + len(body)) + prefix + body


class LinTerminalTests(unittest.TestCase):
    def setUp(self):
        self.codec = Lin2FixedText()

    def test_explicit_real_terminal_and_both_alignment_cases(self):
        for text, padding in (('A', 2), ('AB', 0)):
            raw = fixture([text])
            terminal = struct.unpack_from('<I', raw, 32)[0]
            self.assertEqual(len(raw) - 24 - terminal, padding)
            doc = self.codec.parse(raw, CONFIG)
            self.assertEqual([unit.source for unit in doc.units], [text])
            self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)
            self.assertEqual(self.codec.render(doc, {'row-000000': text}, CONFIG), raw)

    def test_public_harness_equal_byte_edit_has_no_metadata_or_padding_changes(self):
        raw = fixture()
        context = PluginContext('vn_agar')
        context.register_format(self.codec)
        output = exercise(context, formats=[(self.codec.format_id, raw, CONFIG, {'row-000000': 'Fresh text.'})])[0]
        doc = self.codec.parse(raw, CONFIG)
        start, size = doc.state.spans[0][1:]
        self.assertEqual(len(output), len(raw))
        self.assertEqual(output[:start], raw[:start])
        self.assertEqual(output[start + size:], raw[start + size:])

    def test_empty_terminal8_table_is_noop_with_no_units(self):
        raw = fixture([])
        self.assertEqual(raw[24:], struct.pack('<II', 0, 8))
        doc = self.codec.parse(raw, CONFIG)
        self.assertEqual(doc.units, ())
        self.assertEqual(doc.state.row_count, 0)
        self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'row-000000': 'A'}, CONFIG)

    def test_zero_slot_and_terminal_pointer_configs_are_not_interchangeable(self):
        raw = fixture(['AB'])
        with self.assertRaises(FormatError):
            self.codec.parse(raw, {'variant': VARIANT})
        zero = bytearray(raw)
        struct.pack_into('<I', zero, 32, 0)
        self.codec.parse(bytes(zero), {'variant': VARIANT})
        with self.assertRaises(FormatError):
            self.codec.parse(bytes(zero), CONFIG)
        doc = self.codec.parse(raw, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {}, {'variant': VARIANT})

    def test_odd_outside_table_or_padded_terminal_offsets_are_rejected(self):
        original = fixture(['A'])
        terminal = struct.unpack_from('<I', original, 32)[0]
        for invalid in (0, 8, 11, terminal - 1, terminal + 1, len(original) + 100):
            raw = bytearray(original)
            struct.pack_into('<I', raw, 32, invalid)
            with self.assertRaises(FormatError):
                self.codec.parse(bytes(raw), CONFIG)
        invalid_tail = bytearray(original)
        invalid_tail[-1] = 1
        with self.assertRaises(FormatError):
            self.codec.parse(bytes(invalid_tail), CONFIG)
        invalid_alignment = bytearray(original[:-2])
        struct.pack_into('<I', invalid_alignment, 12, len(invalid_alignment))
        with self.assertRaises(FormatError):
            self.codec.parse(bytes(invalid_alignment), CONFIG)

    def test_empty_terminal_table_rejects_extra_data_or_wrong_pointer(self):
        raw = fixture([])
        wrong_pointer = bytearray(raw)
        struct.pack_into('<I', wrong_pointer, 28, 0)
        extra = bytearray(raw + b'\0' * 4)
        struct.pack_into('<I', extra, 12, len(extra))
        for invalid in (bytes(wrong_pointer), bytes(extra)):
            with self.assertRaises(FormatError):
                self.codec.parse(invalid, CONFIG)

    def test_fixed_byte_limit_controls_and_snapshot_checks_remain_strict(self):
        raw = fixture(['AB\n'])
        doc = self.codec.parse(raw, CONFIG)
        for target in ('A', 'Longer', '<>', 'A\n'):
            with self.assertRaises(FormatError):
                self.codec.render(doc, {'row-000000': target}, CONFIG)
        for position in (16, len(raw) + 8):
            forged = replace(doc, state=replace(doc.state, spans=(('row-000000', position, 4),)))
            with self.assertRaises(FormatError) as error:
                self.codec.render(forged, {'row-000000': 'CD'}, CONFIG)
            self.assertEqual(error.exception.diagnostic.code, 'snapshot')

    def test_cancellation_and_native_mutation_fuzz_are_bounded(self):
        codec = Lin2FixedText(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            codec.parse(fixture(), CONFIG)
        randomizer = random.Random(4173)
        original = fixture()
        for _ in range(150):
            raw = bytearray(original)
            for _ in range(randomizer.randrange(1, 4)):
                raw[randomizer.randrange(len(raw))] ^= randomizer.randrange(1, 256)
            try:
                doc = self.codec.parse(bytes(raw), CONFIG)
            except FormatError:
                continue
            self.assertEqual(self.codec.render(doc, {}, CONFIG), bytes(raw))


if __name__ == '__main__':
    unittest.main()
