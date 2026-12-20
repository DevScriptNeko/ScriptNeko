"""Original raw offset-list fixtures; no original game or upstream data."""
from dataclasses import replace
from io import BytesIO
import random
import struct
import unittest
from unittest.mock import patch

from plugins.vn_agar.pak import CHUNK, DanganPakCodec, VARIANT
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}


def fixture(blobs=None, padding=None):
    blobs = [b'owned first', b'', b'owned final'] if blobs is None else blobs
    end = 4 + 4 * len(blobs)
    padding = b'\0' * ((-end) % 16) if padding is None else padding
    cursor = end + len(padding)
    offsets = []
    for blob in blobs:
        offsets.append(cursor)
        cursor += len(blob)
    return struct.pack('<I', len(blobs)) + b''.join(struct.pack('<I', n) for n in offsets) + padding + b''.join(blobs)


class ShortReads(BytesIO):
    def __init__(self, raw, step):
        super().__init__(raw)
        self.step = step

    def read(self, count=-1):
        assert 0 <= count <= CHUNK
        return super().read(min(count, self.step))


class DanganPakTests(unittest.TestCase):
    def setUp(self):
        self.codec = DanganPakCodec()
        self.raw = fixture()

    def export(self, raw, replacements):
        source, output = BytesIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {key: BytesIO(value) for key, value in replacements.items()}, output, CONFIG)
        return output.getvalue()

    def test_public_harness_changed_empty_growing_and_repeated_exports(self):
        context = PluginContext('vn_agar')
        context.register_archive_codec(self.codec)
        for target in (b'', b'x', b'owned replacement' * 8000):
            with self.subTest(length=len(target)):
                output = exercise(context, archives=[(self.codec.codec_id, self.raw, CONFIG, {'blob-000000': target})])[0]
                self.assertEqual(self.export(self.raw, {'blob-000000': target}), output)

    def test_noop_equal_short_reads_and_stable_empty_ordinals(self):
        source = ShortReads(self.raw, 7)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([(m.key, m.name, m.size) for m in index.members],
                         [('blob-000000', '000000.bin', 11), ('blob-000001', '000001.bin', 0), ('blob-000002', '000002.bin', 11)])
        output = BytesIO()
        self.codec.rebuild(source, index, {'blob-000000': ShortReads(b'owned first', 3)}, output, CONFIG)
        self.assertEqual(output.getvalue(), self.raw)
        self.assertEqual(self.export(self.raw, {}), self.raw)

    def test_inspect_reads_metadata_only(self):
        raw = fixture([b'opaque' * 100, b'other'])
        first = struct.unpack_from('<I', raw, 4)[0]
        class Metadata(ShortReads):
            def read(self, count=-1):
                assert self.tell() + count <= first
                return super().read(count)
        index = self.codec.inspect(Metadata(raw, 3), CONFIG)
        self.assertEqual(len(index.members), 2)

    def test_changed_keeps_every_unselected_blob_and_original_zero_padding(self):
        raw = fixture([b'aaaPAD', b'bbbPAD', b'cccPAD'], padding=b'\0' * 29)
        output = self.export(raw, {'blob-000001': b'replacement'})
        before = self.codec.inspect(BytesIO(raw), CONFIG)
        after = self.codec.inspect(BytesIO(output), CONFIG)
        self.assertEqual(output[4 + 12:before.state.first_offset], raw[4 + 12:before.state.first_offset])
        self.assertEqual([m.key for m in before.members], [m.key for m in after.members])
        for ordinal, expected in enumerate([b'aaaPAD', b'replacement', b'cccPAD']):
            target = BytesIO()
            self.codec.read_member(BytesIO(output), after, f'blob-{ordinal:06d}', target, CONFIG)
            self.assertEqual(target.getvalue(), expected)

    def test_nonzero_padding_paktext_is_noop_only(self):
        raw = fixture([b'opaque'], padding=b'END!')
        self.assertEqual(self.export(raw, {}), raw)
        self.assertEqual(self.export(raw, {'blob-000000': b'opaque'}), raw)
        with self.assertRaises(GameAssetError) as error:
            self.export(raw, {'blob-000000': b'changed'})
        self.assertEqual(error.exception.code, 'variant')

    def test_forged_snapshot_cannot_admit_padding_or_redirect_member_spans(self):
        for raw in (fixture([b'original'], padding=b'END!'), fixture([b'original'])):
            source = BytesIO(raw)
            index = self.codec.inspect(source, CONFIG)
            bad_member = replace(index.members[0], state=replace(index.members[0].state, offset=0))
            fake_members = (bad_member,)
            cases = [replace(index, state=replace(index.state, first_offset=index.state.first_offset + 1)),
                     replace(index, state=replace(index.state, first_offset=float(index.state.first_offset))),
                     replace(index, members=fake_members, state=replace(index.state, members=fake_members))]
            if not index.state.changed_safe:
                cases.append(replace(index, state=replace(index.state, changed_safe=True)))
            for forged in cases:
                output = BytesIO()
                with self.assertRaises(GameAssetError) as error:
                    self.codec.rebuild(source, forged, {'blob-000000': BytesIO(b'changed')}, output, CONFIG)
                self.assertEqual(error.exception.code, 'snapshot')
                self.assertEqual(output.getvalue(), b'')
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        source.seek(0)
        source.write(b'X')
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_changed_header_writes_are_bounded_to_chunk(self):
        raw = fixture([b'owned original'], padding=b'\0' * 65537)
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        class BoundedOutput(BytesIO):
            largest = 0
            def write(self, data):
                self.largest = max(self.largest, len(data))
                self_test.assertLessEqual(len(data), CHUNK)
                return super().write(data)
        self_test = self
        output = BoundedOutput()
        self.codec.rebuild(source, index, {'blob-000000': BytesIO(b'changed')}, output, CONFIG)
        self.assertEqual(output.largest, CHUNK)

    def test_snapshot_config_unknown_keys_and_source_binding(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        for config in ({}, {'variant': 'guess'}, CONFIG | {'key': 'no'}):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(source, config)
        for bad in (replace(index, codec_id='other:id'), replace(index, members=tuple(reversed(index.members))), replace(index, state=None)):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, bad, {}, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'missing': BytesIO()}, BytesIO(), CONFIG)
        source.seek(0)
        source.write(b'X')
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)

    def test_counts_order_bounds_and_member_budgets(self):
        cases = [b'', b'\0' * 8, struct.pack('<II', 65537, 8), struct.pack('<II', 1, 7),
                 struct.pack('<III', 2, 13, 12) + b'x' * 8, struct.pack('<II', 1, 500)]
        for raw in cases:
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)
        with patch('plugins.vn_agar.pak.MAX_MEMBER', 2):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(self.raw), CONFIG)
        with patch('plugins.vn_agar.pak.MAX_ARCHIVE', len(self.raw)):
            with self.assertRaises(GameAssetError):
                self.export(self.raw, {'blob-000000': b'A' * 100})

    def test_nonempty_positioned_and_aliased_outputs_are_not_written(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        for output in (BytesIO(b'existing'), BytesIO()):
            if not output.getvalue():
                output.seek(1)
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {}, output, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, source, CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'blob-000000': source}, BytesIO(), CONFIG)

    def test_mutation_after_admission_is_detected(self):
        source, replacement = BytesIO(self.raw), BytesIO(b'owned changed')
        index = self.codec.inspect(source, CONFIG)
        class MutatingOutput(BytesIO):
            fired = False
            def write(self, data):
                if data and not self.fired:
                    self.fired = True
                    replacement.seek(0)
                    replacement.write(b'X')
                return super().write(data)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'blob-000000': replacement}, MutatingOutput(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_replacement_length_change_and_short_output_are_controlled(self):
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        class ShortOutput(BytesIO):
            def write(self, data):
                return max(0, len(data) - 1)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {}, ShortOutput(), CONFIG)
        class BadRead(BytesIO):
            def read(self, count=-1):
                return 'not bytes'
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BadRead(self.raw), CONFIG)

    def test_cancellation_and_deterministic_small_fuzz(self):
        codec = DanganPakCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError) as error:
            codec.inspect(BytesIO(self.raw), CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')
        randomizer = random.Random(9184)
        for _ in range(200):
            raw = bytearray(self.raw)
            for _ in range(randomizer.randrange(1, 4)):
                raw[randomizer.randrange(len(raw))] ^= randomizer.randrange(1, 256)
            try:
                index = self.codec.inspect(BytesIO(bytes(raw)), CONFIG)
            except GameAssetError:
                continue
            output = BytesIO()
            self.codec.rebuild(BytesIO(bytes(raw)), index, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), bytes(raw))

    def test_sdk_gameasset_cancellation_is_not_rewrapped_as_stream_failure(self):
        class Checker:
            calls = 0
            def check(self):
                self.calls += 1
                if self.calls == 3:
                    raise GameAssetError('cancelled', 'Synthetic cancellation inside bounded read')
        with self.assertRaises(GameAssetError) as error:
            DanganPakCodec(Checker()).inspect(BytesIO(self.raw), CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')
        class CancelWrite(BytesIO):
            def write(self, data):
                raise GameAssetError('cancelled', 'Synthetic output cancellation')
        source = BytesIO(self.raw)
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, CancelWrite(), CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')
        class CancelTell(BytesIO):
            def tell(self):
                raise GameAssetError('cancelled', 'Synthetic stream cancellation')
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(CancelTell(self.raw), CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')


if __name__ == '__main__':
    unittest.main()
