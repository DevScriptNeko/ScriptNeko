"""Fixed-table container tests use generated opaque records only."""
from dataclasses import replace
from io import BytesIO
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_reallive.archive import CHUNK, DIRECTORY_BYTES, SeenArchiveCodec, VARIANT
from plugins.vn_reallive.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}


def fixture(records=None):
    rows = records if records is not None else {0: b'owned first', 7: b'owned second', 9999: b'owned last'}
    directory, payload = bytearray(DIRECTORY_BYTES), bytearray(b'PAD')
    for ordinal, raw in rows.items():
        struct.pack_into('<II', directory, ordinal * 8, DIRECTORY_BYTES + len(payload), len(raw))
        payload += raw + b'GAP'
    return bytes(directory + payload + b'TRAILER')


class SeenArchiveTests(unittest.TestCase):
    def setUp(self):
        self.codec = SeenArchiveCodec()
        self.raw = fixture()

    def test_identical_replacement_near_archive_budget_remains_exact_noop(self):
        source, output = BytesIO(self.raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        with patch('plugins.vn_reallive.archive.MAX_SIZE', len(self.raw) + 1):
            self.codec.rebuild(source, index, {'seen-0007': BytesIO(b'owned second')}, output, CONFIG)
        self.assertEqual(output.getvalue(), self.raw)

    def test_nonempty_or_positioned_outputs_are_refused_without_modifying_bytes(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        for operation in ('read', 'rebuild'):
            for value, position in ((b'Existing suffix longer than expected', 0), (b'Owned', 3), (b'', 4)):
                output = BytesIO(value)
                output.seek(position)
                with self.subTest(operation=operation, value=value, position=position), self.assertRaises(GameAssetError):
                    if operation == 'read':
                        self.codec.read_member(source, index, 'seen-0007', output, CONFIG)
                    else:
                        self.codec.rebuild(source, index, {}, output, CONFIG)
                self.assertEqual(output.getvalue(), value)

    def test_replacement_content_and_size_are_bound_to_the_admitted_plan(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        class ChangedRead(BytesIO):
            reads = 0
            def read(self, count=-1):
                self.reads += 1
                data = super().read(count)
                return b'X' * len(data) if self.reads > 1 else data
        with self.assertRaises(GameAssetError) as raised:
            self.codec.rebuild(source, index, {'seen-0007': ChangedRead(b'Owned changed payload')}, BytesIO(), CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        class GrowOnExport(BytesIO):
            reads = 0
            def read(self, count=-1):
                self.reads += 1
                data = super().read(count)
                if self.reads > 1:
                    position = self.tell()
                    self.seek(0, 2)
                    self.write(b'growth')
                    self.seek(position)
                return data
        with self.assertRaises(GameAssetError) as raised:
            self.codec.rebuild(source, index, {'seen-0007': GrowOnExport(b'Owned changed payload')}, BytesIO(), CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        class GrowingRead(BytesIO):
            def read(self, count=-1):
                data = super().read(count)
                position = self.tell()
                self.seek(0, 2)
                self.write(b'growth')
                self.seek(position)
                return data
        output = BytesIO()
        with self.assertRaises(GameAssetError) as raised:
            self.codec.rebuild(source, index, {'seen-0007': GrowingRead(b'Owned changed payload')}, output, CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_bad_length_and_nonbinary_or_oversized_reads_are_controlled_errors(self):
        class BoolLength(BytesIO):
            def tell(self):
                return False
        class NonbinaryRead(BytesIO):
            def read(self, count=-1):
                return bytearray(super().read(count))
        class OversizedRead(BytesIO):
            def read(self, count=-1):
                return b'X' * (count + 1)
        for source in (object(), BoolLength(self.raw), NonbinaryRead(self.raw), OversizedRead(self.raw)):
            with self.subTest(source=type(source).__name__), self.assertRaises(GameAssetError):
                self.codec.inspect(source, CONFIG)

    def test_public_harness_noop_edits_empty_and_repeated_exports(self):
        context = PluginContext('vn_reallive')
        setup(context)
        self.assertFalse(context.formats)
        self.assertFalse(context.game_profiles)
        for value in (b'', b'x', b'owned changed' * 40000):
            output = exercise(context, archives=[('vn_reallive:seen', self.raw, CONFIG, {'seen-0007': value})])[0]
            repeated = exercise(context, archives=[('vn_reallive:seen', self.raw, CONFIG, {'seen-0007': value})])[0]
            self.assertEqual(output, repeated)
            self.assertEqual(output[DIRECTORY_BYTES:len(self.raw)], self.raw[DIRECTORY_BYTES:])
            self.assertEqual(output[:7 * 8], self.raw[:7 * 8])
            self.assertEqual(output[8 * 8:DIRECTORY_BYTES], self.raw[8 * 8:DIRECTORY_BYTES])

    def test_metadata_only_reads_and_stable_sparse_ids(self):
        class Metadata(BytesIO):
            def read(self, count=-1):
                assert 0 <= count <= CHUNK
                assert self.tell() + count <= DIRECTORY_BYTES
                return super().read(min(count, 733))
        index = self.codec.inspect(Metadata(self.raw), CONFIG)
        self.assertEqual([m.key for m in index.members], ['seen-0000', 'seen-0007', 'seen-9999'])
        self.assertEqual([m.name for m in index.members], ['SEEN0000.TXT', 'SEEN0007.TXT', 'SEEN9999.TXT'])

    def test_identity_replacement_preserves_original_bytes(self):
        source, output = BytesIO(self.raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {'seen-0007': BytesIO(b'owned second')}, output, CONFIG)
        self.assertEqual(output.getvalue(), self.raw)

    def test_unknown_key_configuration_snapshot_and_source_changes_are_refused(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        for config in ({}, {'variant': 'guess'}, CONFIG | {'key': 'not accepted'}):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(source, config)
        for invalid in (replace(index, codec_id='other:id'), replace(index, members=tuple(reversed(index.members)))):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, invalid, {}, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'seen-0001': BytesIO()}, BytesIO(), CONFIG)
        source.seek(1)
        source.write(b'X')
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)

    def test_bounds_overlaps_absent_slot_and_truncation(self):
        cases = [self.raw[:20], struct.pack('<II', 0, 1) + self.raw[8:],
            struct.pack('<II', DIRECTORY_BYTES - 1, 2) + self.raw[8:],
            struct.pack('<II', len(self.raw), 1) + self.raw[8:]]
        overlap = bytearray(self.raw)
        overlap[7 * 8:8 * 8] = overlap[:8]
        cases.append(bytes(overlap))
        for raw in cases:
            with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)

    def test_cancellation_and_short_output_fail(self):
        codec = SeenArchiveCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            codec.inspect(BytesIO(self.raw), CONFIG)
        class Refuse(BytesIO):
            def write(self, raw):
                return max(0, len(raw) - 1)
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, index, 'seen-0000', Refuse(), CONFIG)

    def test_bounded_short_input_stream_and_original_aliases(self):
        class Short(BytesIO):
            def read(self, count=-1):
                assert 0 <= count <= CHUNK
                return super().read(min(count, 101))
        source = Short(self.raw)
        index = self.codec.inspect(source, CONFIG)
        output = BytesIO()
        self.codec.read_member(source, index, 'seen-9999', output, CONFIG)
        self.assertEqual(output.getvalue(), b'owned last')
        for changes, output in (({}, source), ({'seen-0000': source}, BytesIO())):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, changes, output, CONFIG)

    def test_random_small_index_inputs_fail_cleanly(self):
        rng = random.Random(2210)
        for _ in range(25):
            raw = rng.randbytes(DIRECTORY_BYTES + rng.randrange(40))
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)


if __name__ == '__main__':
    unittest.main()
