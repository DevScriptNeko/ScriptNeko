# SPDX-License-Identifier: GPL-3.0-only
"""Original synthetic SC3 structures; no native scripts or encoding resources."""
from hashlib import sha256
import struct
import unittest

from plugins.vn_mages_sc3 import core


def fixture(strings, *, entries=None, commands=b'OWNED_OPAQUE_COMMANDS', trailer=b'OWNED_TRAILER'):
    count = len(strings) if entries is None else len(entries)
    start = (12 + len(commands) + 3) & ~3
    end = start + 4 * count
    data = bytearray(b'SC3\0' + struct.pack('<II', start, end) + commands)
    data.extend(b'\xa5' * (end - len(data)))
    points = []
    for value in strings:
        points.append(len(data)); data.extend(value)
    if entries is None: entries = list(range(len(strings)))
    for slot, selected in enumerate(entries):
        struct.pack_into('<I', data, start + 4 * slot, points[selected])
    data.extend(trailer)
    return bytes(data)


class CoreTests(unittest.TestCase):
    def test_eof_alias_equal_empty_replacement_and_positive_refusal(self):
        raw=fixture([b''],trailer=b'');state=core.scan(raw)
        self.assertEqual(core.append_strings(raw,state,{0:b''}),raw)
        with self.assertRaises(core.SC3Error) as caught:core.append_strings(raw,state,{0:b'\xff'})
        self.assertEqual(caught.exception.code,'empty_eof_alias_not_editable')

    def fail(self, raw, code):
        with self.assertRaises(core.SC3Error) as caught: core.scan(raw)
        self.assertEqual(caught.exception.code, code)

    def test_empty_index_is_opaque_noop(self):
        raw = fixture([])
        state = core.scan(raw)
        self.assertEqual(state.index.offsets, ())
        self.assertEqual(core.append_strings(raw, state, {}), raw)

    def test_alias_and_unsorted_index_are_not_duplicate_strings(self):
        raw = fixture([b'\x80\x00\xff', b'\x80\x01\xff'], entries=[1, 0, 1])
        state = core.scan(raw)
        self.assertEqual([p.aliases for p in state.index.strings], [(1,), (0, 2)])
        self.assertEqual([p.owner for p in state.index.strings], [1, 0])

    def test_all_documented_single_and_parameter_controls(self):
        value = b''.join(bytes([op]) for op in sorted(core.SINGLE))
        value += b''.join(bytes([op, 0, 1]) for op in sorted(core.PARAM16)) + b'\xff'
        raw = fixture([value]); state = core.scan(raw)
        self.assertEqual(len(state.regions[0].tokens), len(core.SINGLE) + len(core.PARAM16) + 1)

    def test_character_low_bytes_can_be_control_or_terminator_values(self):
        raw = fixture([b'\x80\x00\x80\xff\xfe\xff\xff'])
        state = core.scan(raw)
        self.assertEqual([t.kind for t in state.regions[0].tokens], ['text', 'terminator'])
        self.assertEqual(state.regions[0].used_bytes, 7)

    def test_expression_tokens_are_opaque_not_evaluated(self):
        # Low tag consumes2 bytes; high80/a0/c0/e0 consume2/3/4/5.
        expression = b'\x01\x00\x80\x00\xa0\x11\x00\xc0\x11\x22\x00\xe0\x11\x22\x33\x00\x00'
        raw = fixture([b'\x04' + expression + b'\x15\x00\x80\x01\xff'])
        state = core.scan(raw)
        self.assertEqual([t.kind for t in state.regions[0].tokens], ['expression', 'expression', 'text', 'terminator'])

    def test_unknown_control_is_not_skipped_or_text(self):
        self.fail(fixture([b'\x07\xff']), 'unsupported_control')

    def test_truncated_character_is_refused(self):
        raw = fixture([b'\x80'], trailer=b'')
        self.fail(raw, 'truncated_character_code')

    def test_truncated_parameter_and_expression_are_refused(self):
        self.fail(fixture([b'\x0c\x00'], trailer=b''), 'truncated_parameter')
        self.fail(fixture([b'\x04\xe0\x01'], trailer=b''), 'truncated_expression_token')

    def test_missing_terminator_is_refused(self):
        self.fail(fixture([b'\x80\x00'], trailer=b''), 'missing_terminator')

    def test_opaque_tail_after_terminator_is_not_interpreted(self):
        raw = fixture([b'\xff\x07\x80\xff'], trailer=b'')
        state = core.scan(raw)
        self.assertEqual(state.regions[0].tail_bytes, 3)
        self.assertEqual(len(state.regions[0].tokens), 1)

    def test_zero_length_EOF_alias_is_explicit_not_a_text_unit(self):
        raw = bytearray(b'SC3\0' + struct.pack('<II', 12, 20) + struct.pack('<II', 20, 20))
        state = core.scan(bytes(raw))
        self.assertTrue(state.regions[0].empty_eof)
        self.assertEqual(state.index.strings[0].aliases, (0, 1))

    def test_bad_magic_and_table_alignment(self):
        self.fail(b'MES\0' + struct.pack('<II', 12, 12), 'not_sc3')
        self.fail(b'SC3\0' + struct.pack('<II', 13, 13) + b'x', 'index_bounds')

    def test_offset_before_table_or_beyond_file_is_refused(self):
        for point in [0, 99999]:
            raw = b'SC3\0' + struct.pack('<II', 12, 16) + struct.pack('<I', point)
            self.fail(raw, 'string_offset_bounds')

    def test_identical_string_target_is_native_exact(self):
        raw = fixture([b'\x80\x00\xff'])
        state = core.scan(raw)
        self.assertEqual(core.append_strings(raw, state, {0: b'\x80\x00\xff'}), raw)

    def test_changed_length_appends_and_updates_all_alias_words_only(self):
        raw = fixture([b'\x01\x80\x00\x02\x80\x01\xff', b'\x80\x02\xff'], entries=[0, 1, 0])
        state = core.scan(raw)
        value = b'\x01\x80\x03\x80\x04\x02\x80\x01\xff'
        changed = core.append_strings(raw, state, {0: value})
        fresh = core.scan(changed)
        self.assertEqual(fresh.index.offsets[0], len(raw))
        self.assertEqual(fresh.index.offsets[2], len(raw))
        self.assertEqual(fresh.index.offsets[1], state.index.offsets[1])
        allowed = set(range(state.index.table_start, state.index.table_start + 4)) | set(range(state.index.table_start + 8, state.index.table_start + 12))
        self.assertTrue(all(a == b or i in allowed for i, (a, b) in enumerate(zip(raw, changed))))
        self.assertEqual(changed[len(raw):], value)
        self.assertEqual(changed[state.index.table_end:len(raw)], raw[state.index.table_end:])

    def test_change_cannot_inject_remove_or_modify_controls(self):
        raw = fixture([b'\x01\x80\x00\x02\xff']); state = core.scan(raw)
        for value in [b'\x80\x00\xff', b'\x01\x80\x00\x00\x02\xff', b'\x01\x80\x00\x03\xff']:
            with self.assertRaises(core.SC3Error): core.append_strings(raw, state, {0: value})

    def test_changed_expression_byte_is_refused(self):
        raw = fixture([b'\x04\x01\x01\x00\x80\x00\xff']); state = core.scan(raw)
        with self.assertRaises(core.SC3Error):
            core.append_strings(raw, state, {0: b'\x04\x01\x02\x00\x80\x00\xff'})

    def test_replacement_trailer_is_not_added(self):
        raw = fixture([b'\x80\x00\xff']); state = core.scan(raw)
        with self.assertRaises(core.SC3Error): core.append_strings(raw, state, {0: b'\x80\x01\xffOPAQUE'})

    def test_source_digest_is_bound(self):
        raw = fixture([b'\xff']); state = core.scan(raw)
        with self.assertRaises(core.SC3Error): core.append_strings(raw + b'changed', state, {})

    def test_region_and_expression_budgets(self):
        with self.assertRaises(core.SC3Error): core.lex_region(b'x' * (core.MAX_REGION + 1))
        with self.assertRaises(core.SC3Error): core.lex_region(b'\x04' + b'\x01\x01' * 3000 + b'\x00\xff')

    def test_cancellation_propagates(self):
        def stop(): raise InterruptedError('owned stop')
        with self.assertRaises(InterruptedError): core.scan(fixture([b'\xff']), check=stop)


if __name__ == '__main__':
    unittest.main()
