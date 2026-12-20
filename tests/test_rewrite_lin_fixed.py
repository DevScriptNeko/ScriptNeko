"""Original synthetic LIN2 tables; bytecode is opaque owned fixture data."""
from dataclasses import replace
import random
import struct
import unittest

from plugins.vn_agar.lin_text import Lin2FixedText, VARIANT
from scriptneko.sdk import Cancellation, FormatError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}


def fixture(texts=None, prefix=b'opaque!!', records=None):
    texts = ['Owned text.', 'Other row!', '<CLT 3>opaque<CLT>', 'Line\nbreak', ''] if texts is None else texts
    if records is None:
        records = [b'\xff\xfe' + text.encode('utf-16-le') + b'\0\0\0\0' for text in texts]
    cursor = 8 + len(records) * 4
    offsets = []
    for record in records:
        offsets.append(cursor)
        cursor += len(record)
    text_at = 16 + len(prefix)
    body = struct.pack('<I', len(records)) + b''.join(struct.pack('<I', n) for n in offsets) + b'\0' * 4 + b''.join(records)
    return struct.pack('<4I', 2, 16, text_at, text_at + len(body)) + prefix + body


class LinFixedTests(unittest.TestCase):
    def setUp(self):
        self.codec = Lin2FixedText()
        self.raw = fixture()

    def test_plain_rows_are_unclassified_and_controls_stay_opaque(self):
        doc = self.codec.parse(self.raw, CONFIG)
        self.assertEqual([(u.key, u.source, u.speaker, u.gender) for u in doc.units],
                         [('row-000000', 'Owned text.', None, 'unknown'), ('row-000001', 'Other row!', None, 'unknown')])
        self.assertEqual(doc.state.row_count, 5)
        self.assertEqual(doc.state.opaque_rows, 3)

    def test_public_harness_equal_byte_edit_and_noop(self):
        context = PluginContext('vn_agar')
        context.register_format(self.codec)
        output = exercise(context, formats=[(self.codec.format_id, self.raw, CONFIG, {'row-000000': 'Fresh text.'})])[0]
        self.assertEqual(len(output), len(self.raw))
        doc = self.codec.parse(output, CONFIG)
        self.assertEqual(doc.units[0].source, 'Fresh text.')
        original = self.codec.parse(self.raw, CONFIG)
        self.assertEqual(self.codec.render(original, {}, CONFIG), self.raw)
        self.assertEqual(self.codec.render(original, {'row-000000': 'Owned text.'}, CONFIG), self.raw)

    def test_every_byte_outside_selected_literal_span_remains_fixed(self):
        doc = self.codec.parse(self.raw, CONFIG)
        output = self.codec.render(doc, {'row-000001': 'Newer row!'}, CONFIG)
        key, at, length = doc.state.spans[1]
        self.assertEqual(key, 'row-000001')
        self.assertEqual(output[:at], self.raw[:at])
        self.assertEqual(output[at + length:], self.raw[at + length:])
        self.assertEqual(output[:24], self.raw[:24])

    def test_boundary_newlines_are_outside_editable_spans_and_never_move(self):
        raw = fixture(['\r\nOwned text.\n', '\nPlain line\r\n', 'Line\nbreak', '<CLT>Owned<CLT>\n'])
        doc = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.source for u in doc.units], ['Owned text.', 'Plain line'])
        output = self.codec.render(doc, {'row-000000': 'Fresh text.', 'row-000001': 'Clean line'}, CONFIG)
        editable = set()
        for _, start, size in doc.state.spans:
            editable.update(range(start, start + size))
        self.assertEqual(len(output), len(raw))
        self.assertTrue(all(before == after for at, (before, after) in enumerate(zip(raw, output)) if at not in editable))
        self.assertEqual([u.source for u in self.codec.parse(output, CONFIG).units], ['Fresh text.', 'Clean line'])

    def test_utf16_code_unit_budget_not_python_character_count(self):
        raw = fixture(['AB'])
        doc = self.codec.parse(raw, CONFIG)
        output = self.codec.render(doc, {'row-000000': '\U00020000'}, CONFIG)
        self.assertEqual(len(output), len(raw))
        self.assertEqual(self.codec.parse(output, CONFIG).units[0].source, '\U00020000')
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'row-000000': 'A'}, CONFIG)

    def test_refuses_relocation_deletion_markup_and_control_injection(self):
        doc = self.codec.parse(self.raw, CONFIG)
        for target in ('', 'Longer replacement.', '<CLT 3>xxx', 'new\nlines.', 'back\\slash', 'bad\0string', 'value%word', '\ud800'):
            with self.subTest(target=repr(target)):
                with self.assertRaises(FormatError):
                    self.codec.render(doc, {'row-000000': target}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'row-000002': 'not editable'}, CONFIG)

    def test_snapshot_and_explicit_configuration(self):
        doc = self.codec.parse(self.raw, CONFIG)
        for config in ({}, {'variant': 'guess'}, CONFIG | {'encoding': 'utf-8'}):
            with self.assertRaises(FormatError):
                self.codec.parse(self.raw, config)
        for invalid in (replace(doc, format_id='other:id'), replace(doc, raw=doc.raw[:-1] + b'X'),
                        replace(doc, units=tuple(reversed(doc.units))), replace(doc, state=None)):
            with self.assertRaises(FormatError):
                self.codec.render(invalid, {}, CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(doc, {'missing': 'x'}, CONFIG)

    def test_forged_spans_cannot_edit_bytecode_or_grow_beyond_eof(self):
        raw = fixture(['AB'])
        doc = self.codec.parse(raw, CONFIG)
        for offset in (16, len(raw) + 50, float(doc.state.spans[0][1])):
            forged = replace(doc, state=replace(doc.state, spans=(('row-000000', offset, 4),)))
            with self.assertRaises(FormatError) as error:
                self.codec.render(forged, {'row-000000': 'CD'}, CONFIG)
            self.assertEqual(error.exception.diagnostic.code, 'snapshot')
        with self.assertRaises(FormatError) as error:
            self.codec.render(replace(doc, raw=raw[:-1] + b'X'), {}, CONFIG)
        self.assertEqual(error.exception.diagnostic.code, 'conflict')

    def test_type_header_length_terminal_slot_and_offset_bounds(self):
        base = bytearray(self.raw)
        cases = [b'', self.raw[:23], self.raw[:-1]]
        for position, value in ((0, 1), (4, 20), (8, len(base) + 4), (8, 17), (12, 0), (24, 65536),
                                (28, 4), (32, 5), (48, 1)):
            raw = bytearray(base)
            struct.pack_into('<I', raw, position, value)
            cases.append(bytes(raw))
        for raw in cases:
            with self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)

    def test_bom_nul_padding_utf16_and_empty_count_are_strict(self):
        cases = [fixture(records=[b'AA\0\0']), fixture(records=[b'\xff\xfeA']),
                 fixture(records=[b'\xff\xfeA\0']), fixture(records=[b'\xff\xfe\0\0XX']),
                 fixture(records=[b'\xff\xfe\0\xd8\0\0']), fixture(records=[b'\xff\xfe\0\0' + b'\0' * 4098]),
                 fixture(records=[])]
        for raw in cases:
            with self.assertRaises(FormatError):
                self.codec.parse(raw, CONFIG)

    def test_unknown_literal_syntax_is_opaque_and_never_interpreted(self):
        raw = fixture(['path/file', 'option=value', '[unknown]', 'name@host', '100%', 'Own words', 'Łódź', '日本語'])
        doc = self.codec.parse(raw, CONFIG)
        self.assertEqual([u.source for u in doc.units], ['Own words', 'Łódź', '日本語'])
        self.assertEqual(self.codec.render(doc, {}, CONFIG), raw)

    def test_cancellation_and_small_mutation_fuzz_are_bounded(self):
        codec = Lin2FixedText(Cancellation(lambda: True))
        with self.assertRaises(PluginError) as error:
            codec.parse(self.raw, CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')
        randomizer = random.Random(317)
        for _ in range(200):
            raw = bytearray(self.raw)
            for _ in range(randomizer.randrange(1, 4)):
                raw[randomizer.randrange(len(raw))] ^= randomizer.randrange(1, 256)
            try:
                doc = self.codec.parse(bytes(raw), CONFIG)
            except FormatError:
                continue
            self.assertEqual(self.codec.render(doc, {}, CONFIG), bytes(raw))


if __name__ == '__main__':
    unittest.main()
