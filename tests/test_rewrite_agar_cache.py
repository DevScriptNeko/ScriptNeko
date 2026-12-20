"""Canonical parse reuse never trusts caller records or stale source bytes."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from types import MappingProxyType
import unittest
from unittest.mock import patch

from plugins.vn_agar.archive import AgarWadCodec, CHUNK
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_agar import CONFIG, fixture


class AgarCanonicalCacheTests(unittest.TestCase):
    def setUp(self):
        self.codec = AgarWadCodec()
        self.raw = fixture()
        self.source = BytesIO(self.raw)
        self.index = self.codec.inspect(self.source, CONFIG)

    def read(self, index=None, source=None, config=CONFIG):
        output = BytesIO()
        self.codec.read_member(self.source if source is None else source,
                               self.index if index is None else index, 'member-000000', output, config)
        return output.getvalue()

    def rejected_before_output(self, index, code='index', source=None):
        for operation in ('read', 'rebuild'):
            output = BytesIO()
            with self.subTest(operation=operation), self.assertRaises(GameAssetError) as failure:
                if operation == 'read':
                    self.codec.read_member(self.source if source is None else source, index, 'member-000000', output, CONFIG)
                else:
                    self.codec.rebuild(self.source if source is None else source, index,
                                       {'member-000000': BytesIO(b'Owned target')}, output, CONFIG)
            self.assertEqual(failure.exception.code, code)
            self.assertEqual(output.getvalue(), b'')

    def test_cache_hit_uses_fresh_literal_metadata_without_reparse(self):
        metadata = self.index.state.metadata

        class Observe(BytesIO):
            def __init__(self, raw):
                super().__init__(raw)
                self.meta_reads = 0
            def read(self, size=-1):
                self.asserted = 0 <= size <= CHUNK
                if self.tell() < len(metadata):
                    self.meta_reads += 1
                return super().read(size)

        source = Observe(self.raw)
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parser:
            self.assertEqual(self.read(source=source), b'Owned AGAR fixture')
            self.assertEqual(parser.call_count, 0)
        self.assertGreaterEqual(source.meta_reads, 2)
        self.assertTrue(source.asserted)

    def test_cache_is_not_keyed_by_stream_identity_size_or_hash_alone(self):
        other = fixture([('assets/x.bin', b'Owned AGAR fixture'), ('assets/a.bin', b'Last')])
        self.assertEqual(len(other), len(self.raw))
        original_cache = self.codec._canonical_cache
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parser:
            changed_index = self.codec.inspect(BytesIO(other), CONFIG)
            self.assertEqual(parser.call_count, 1)
            self.assertNotEqual(self.codec._canonical_cache, original_cache)
            self.assertEqual(changed_index.members[0].name, 'assets/x.bin')
            self.assertEqual(self.read(source=BytesIO(self.raw)), b'Owned AGAR fixture')
            self.assertEqual(parser.call_count, 1)
        self.assertNotIsInstance(self.codec._canonical_cache[-1].records[0], type(self.index.members[0]))

    def test_two_entry_lru_eviction_and_shared_metadata_byte_budget(self):
        second = fixture([('assets/x.bin', b'Owned AGAR fixture'), ('assets/a.bin', b'Last')])
        third = fixture([('assets/q.bin', b'Owned AGAR fixture'), ('assets/a.bin', b'Last')])
        self.codec.inspect(BytesIO(second), CONFIG)
        self.read(source=BytesIO(self.raw))  # Promote original above second.
        self.codec.inspect(BytesIO(third), CONFIG)
        self.assertEqual(len(self.codec._canonical_cache), 2)
        self.assertEqual([row.metadata for row in self.codec._canonical_cache][0], self.index.state.metadata)
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parser:
            self.codec.inspect(BytesIO(second), CONFIG)
            self.assertEqual(parser.call_count, 1)  # Second was the LRU victim.
        metadata_size = len(self.index.state.metadata)
        with patch('plugins.vn_agar.archive.CACHE_METADATA_BUDGET', 2 * metadata_size - 1):
            codec = AgarWadCodec()
            codec.inspect(BytesIO(self.raw), CONFIG)
            codec.inspect(BytesIO(second), CONFIG)
            self.assertEqual(len(codec._canonical_cache), 1)
            self.assertLessEqual(sum(len(row.metadata) for row in codec._canonical_cache), 2 * metadata_size - 1)
        with patch('plugins.vn_agar.archive.CACHE_METADATA_BUDGET', metadata_size - 1):
            codec = AgarWadCodec()
            codec.inspect(BytesIO(self.raw), CONFIG)
            self.assertEqual(codec._canonical_cache, ())

    def test_promotion_after_interleaved_cache_replacement_keeps_both_limits(self):
        second = fixture([('assets/x.bin', b'Owned AGAR fixture'), ('assets/a.bin', b'Last')])
        third = fixture([('assets/q.bin', b'Owned AGAR fixture'), ('assets/a.bin', b'Last')])
        original_probe = self.codec._same_metadata
        pending = [True]

        def interleaved(source, cached):
            matched = original_probe(source, cached)
            # Deterministic interleaving: two other sources replace the entry
            # while the first source's literal comparison is in flight.
            if pending[0]:
                pending[0] = False
                self.codec.inspect(BytesIO(second), CONFIG)
                self.codec.inspect(BytesIO(third), CONFIG)
            return matched

        with patch.object(self.codec, '_same_metadata', side_effect=interleaved):
            self.assertEqual(self.read(), b'Owned AGAR fixture')
        self.assertLessEqual(len(self.codec._canonical_cache), 2)
        self.assertEqual(self.codec._canonical_cache[-1].metadata, self.index.state.metadata)

    def test_same_size_current_metadata_change_reports_source_conflict_on_hit(self):
        changed = bytearray(self.raw)
        changed[24] = ord('X')
        self.rejected_before_output(self.index, 'conflict', BytesIO(changed))
        self.assertEqual(self.read(source=BytesIO(self.raw)), b'Owned AGAR fixture')

    def test_invalid_changed_header_cannot_reuse_old_cache(self):
        changed = b'FAIL' + self.raw[4:]
        self.rejected_before_output(self.index, 'conflict', BytesIO(changed))

    def test_shorter_equal_size_directory_never_probes_current_payload(self):
        for shorter in (fixture([('x', b'owned')]), fixture([('x', b'owned'), ('y', b'end')])):
            self.codec.inspect(BytesIO(self.raw), CONFIG)
            baseline = AgarWadCodec().inspect(BytesIO(shorter), CONFIG)
            end = len(baseline.state.metadata)
            self.assertLess(end, len(self.index.state.metadata))
            padded = shorter + b'P' * (len(self.raw) - len(shorter))
            self.assertEqual(len(padded), len(self.raw))

            class MetadataOnly(BytesIO):
                def read(self, size=-1):
                    if not 0 <= size <= CHUNK or self.tell() + size > end:
                        raise AssertionError('Cache crossed the current metadata-only boundary')
                    return super().read(size)

            actual = self.codec.inspect(MetadataOnly(padded), CONFIG)
            self.assertEqual(len(actual.state.metadata), end)
            self.assertEqual([m.name for m in actual.members], [m.name for m in baseline.members])

    def test_forgeries_include_compare_false_state_and_strict_scalar_types(self):
        first, second = self.index.members
        for field, value in (('offset', second.state.offset), ('size', first.size + 1),
                             ('field_position', first.state.field_position + 1), ('offset', float(first.state.offset))):
            forged_member = replace(first, state=replace(first.state, **{field: value}))
            members = (forged_member, second)
            forged = replace(self.index, members=members, state=replace(self.index.state, members=members))
            self.rejected_before_output(forged)
        for field, value in (('directory_count', 0), ('child_count', float(self.index.state.child_count))):
            self.rejected_before_output(replace(self.index, state=replace(self.index.state, **{field: value})))
        forged = replace(self.index)
        object.__setattr__(forged, 'api_version', True)
        self.rejected_before_output(forged)

    def test_mutated_caller_api_records_cannot_poison_private_canonical_facts(self):
        old_offset = self.index.members[0].state.offset
        object.__setattr__(self.index.members[0].state, 'offset', self.index.members[1].state.offset)
        self.rejected_before_output(self.index)
        fresh = self.codec.inspect(BytesIO(self.raw), CONFIG)
        self.assertEqual(fresh.members[0].state.offset, old_offset)
        self.assertEqual(self.read(index=fresh), b'Owned AGAR fixture')

    def test_mutated_sdk_lookup_map_never_selects_native_offsets(self):
        object.__setattr__(self.index, '_members_by_key', MappingProxyType({'member-000000': self.index.members[1]}))
        self.assertEqual(self.read(), b'Owned AGAR fixture')

    def test_metadata_self_hash_size_and_encoding_forgeries_are_rejected(self):
        forged = replace(self.index, state=replace(self.index.state, signature=b'X' * 32))
        self.rejected_before_output(forged)
        forged = replace(self.index, state=replace(self.index.state, metadata=self.index.state.metadata[:24],
                                                  signature=sha256(self.index.state.metadata[:24]).digest()))
        self.rejected_before_output(forged, 'conflict')
        for source, config in ((BytesIO(self.raw + b'X'), CONFIG), (BytesIO(self.raw), dict(CONFIG, name_encoding='cp932'))):
            with self.assertRaises(GameAssetError) as failure:
                self.read(source=source, config=config)
            self.assertEqual(failure.exception.code, 'conflict')
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parser:
            self.codec.inspect(BytesIO(self.raw), dict(CONFIG, name_encoding='cp932'))
            self.assertEqual(parser.call_count, 1)

    def test_cancelled_fresh_read_tell_and_output_keep_sdk_error_code(self):
        class CancelRead(BytesIO):
            def read(self, size=-1):
                raise GameAssetError('cancelled', 'Owned cancellation')
        class CancelTell(BytesIO):
            def tell(self):
                raise GameAssetError('cancelled', 'Owned cancellation')
        class CancelWrite(BytesIO):
            def write(self, value):
                raise GameAssetError('cancelled', 'Owned cancellation')
        for source in (CancelRead(self.raw), CancelTell(self.raw)):
            self.rejected_before_output(self.index, 'cancelled', source)
        with self.assertRaises(GameAssetError) as failure:
            self.codec.read_member(self.source, self.index, 'member-000000', CancelWrite(), CONFIG)
        self.assertEqual(failure.exception.code, 'cancelled')


if __name__ == '__main__':
    unittest.main()
