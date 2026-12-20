"""Owned RPA metadata cache integrity and bounded reuse, no game resources.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import replace
from io import BytesIO
import unittest
from unittest.mock import patch

from plugins.vn_renpy_container import archive
from plugins.vn_renpy_container.data_vm import DataVM
from scriptneko.sdk import Cancellation, GameAssetError, PluginError
from test_rewrite_renpy_container import fixture

CONFIG = {'variant': archive.VARIANT}


class TrackingSource(BytesIO):
    def __init__(self, raw):
        super().__init__(raw)
        self.reads = []

    def read(self, count=-1):
        self.reads.append((self.tell(), count))
        return super().read(count)


class RenpyIndexCacheTests(unittest.TestCase):
    def counted_vm(self):
        calls = []
        original = DataVM.run
        def run(vm):
            calls.append(True)
            return original(vm)
        self.enterContext(patch.object(DataVM, 'run', run))
        return calls

    def test_reuses_only_exact_metadata_and_returns_independent_snapshots(self):
        calls = self.counted_vm()
        raw = fixture()
        codec = archive.RPA3ArchiveCodec()
        first = codec.inspect(BytesIO(raw), CONFIG)
        source = TrackingSource(raw)
        second = codec.inspect(source, CONFIG)
        self.assertEqual(len(calls), 1)
        self.assertIsNot(first, second)
        self.assertIsNot(first.members[0], second.members[0])
        self.assertIsNot(first.members[0].state, second.members[0].state)
        # A different stream identity hits only after fresh header and every
        # literal compressed index byte have been read, without payload reads.
        self.assertEqual(source.reads, [(0, archive.HEADER_SIZE),
                         (first.state.index_offset, len(raw) - first.state.index_offset)])
        object.__setattr__(first.members[0].state, 'offset', 0)
        with self.assertRaises(GameAssetError) as failed:
            codec.read_member(BytesIO(raw), first, first.members[0].key, BytesIO(), CONFIG)
        self.assertEqual(failed.exception.code, 'snapshot')
        fresh = codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(fresh.members[0].state.offset, second.members[0].state.offset)
        self.assertEqual(len(calls), 1)

    def test_warm_cache_never_hides_equal_size_index_mutation_or_corruption(self):
        calls = self.counted_vm()
        first = fixture([('old.bin', b'Owned')])
        second = fixture([('new.bin', b'Owned')])
        self.assertEqual(len(first), len(second))
        self.assertEqual(first[:archive.HEADER_SIZE], second[:archive.HEADER_SIZE])
        codec = archive.RPA3ArchiveCodec()
        old = codec.inspect(BytesIO(first), CONFIG)
        current = codec.inspect(BytesIO(second), CONFIG)
        self.assertEqual(len(calls), 2)
        self.assertEqual(current.members[0].name, 'new.bin')
        with self.assertRaises(GameAssetError) as failed:
            codec.read_member(BytesIO(second), old, old.members[0].key, BytesIO(), CONFIG)
        self.assertEqual(failed.exception.code, 'conflict')
        corrupt = bytearray(first)
        corrupt[-1] ^= 1
        with self.assertRaises(GameAssetError):
            codec.inspect(BytesIO(corrupt), CONFIG)

    def test_header_conflict_is_rejected_before_dependent_directory_or_payload_read(self):
        raw = fixture()
        codec = archive.RPA3ArchiveCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        changed = bytearray(raw)
        changed[archive.HEADER_SIZE - 2] = ord('1')
        source = TrackingSource(changed)
        with self.assertRaises(GameAssetError) as failed:
            codec.read_member(source, index, index.members[0].key, BytesIO(), CONFIG)
        self.assertEqual(failed.exception.code, 'conflict')
        self.assertEqual(source.reads, [(0, archive.HEADER_SIZE)])

    def test_lru_eviction_and_byte_ceiling_do_not_change_admission(self):
        calls = self.counted_vm()
        codec = archive.RPA3ArchiveCodec()
        raw = [fixture([(f'{name}.bin', b'Own')]) for name in ('a', 'b', 'c')]
        for value in raw:
            codec.inspect(BytesIO(value), CONFIG)
        self.assertEqual(len(codec._metadata_cache), 2)
        self.assertLessEqual(codec._metadata_cache_bytes, archive.MAX_CACHE_BYTES)
        codec.inspect(BytesIO(raw[0]), CONFIG)
        self.assertEqual(len(calls), 4)
        with patch.object(archive, 'MAX_CACHE_BYTES', 1):
            uncached = archive.RPA3ArchiveCodec()
            uncached.inspect(BytesIO(raw[0]), CONFIG)
            uncached.inspect(BytesIO(raw[0]), CONFIG)
            self.assertFalse(uncached._metadata_cache)
        self.assertEqual(len(calls), 6)

    def test_source_and_snapshot_changes_during_output_are_rechecked(self):
        raw = fixture()
        codec = archive.RPA3ArchiveCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        class MutatingOutput(BytesIO):
            def write(self, value):
                object.__setattr__(index.members[1], 'name', 'forged.bin')
                return super().write(value)
        with self.assertRaises(GameAssetError) as failed:
            codec.read_member(BytesIO(raw), index, index.members[0].key, MutatingOutput(), CONFIG)
        self.assertEqual(failed.exception.code, 'snapshot')
        fresh = codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(fresh.members[1].name, 'images/own.png')

    def test_every_private_proof_field_and_disabled_configuration_is_checked_on_hit(self):
        raw = fixture()
        codec = archive.RPA3ArchiveCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        for key in ('index_offset', 'public_key', 'expanded_index', 'protocol'):
            with self.subTest(field=key):
                state = replace(index.state, **{key: getattr(index.state, key) + 1})
                forged = replace(index, state=state)
                with self.assertRaises(GameAssetError) as failed:
                    codec.read_member(BytesIO(raw), forged, index.members[0].key, BytesIO(), CONFIG)
                self.assertEqual(failed.exception.code, 'snapshot')
        with self.assertRaises(GameAssetError) as failed:
            codec.inspect(BytesIO(raw), {'variant': archive.PY2_VARIANT})
        self.assertEqual(failed.exception.code, 'config')

    def test_cancellation_is_observed_on_warm_metadata(self):
        stop = [False]
        codec = archive.RPA3ArchiveCodec(Cancellation(lambda: stop[0]))
        raw = fixture()
        codec.inspect(BytesIO(raw), CONFIG)
        stop[0] = True
        with self.assertRaises(PluginError) as failed:
            codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(failed.exception.code, 'cancelled')


if __name__ == '__main__':
    unittest.main()
