# SPDX-License-Identifier: GPL-3.0-only
"""Immutable proof cache with fresh ordinary metadata; invented XP3 bytes only."""
from io import BytesIO
import struct
import sys
from types import MappingProxyType
import unittest
from unittest.mock import patch

from plugins.vn_kirikiri.archive import CHUNK, XP3ArchiveCodec
from scriptneko.sdk import Cancellation, GameAssetError, PluginError
from test_rewrite_xp3 import fixture, chain_fixture


CONFIG = {'variant': 'standard-unprotected-v1'}
CHAIN_CONFIG = {'variant': 'standard-unprotected-chain-v1'}


class MetadataOnly(BytesIO):
    def __init__(self, raw, spans):
        super().__init__(raw)
        self.spans, self.reads = [(0, 19), *spans], []

    def read(self, count=-1):
        start = self.tell()
        if not 0 <= count <= CHUNK or not any(a <= start and start + count <= b for a, b in self.spans):
            raise AssertionError('Proof validation read outside bounded literal metadata')
        self.reads.append((start, count))
        return super().read(min(count, 997))


def retained_bytes(value):
    """Independent full retained-heap tally, including tuple containers/keys."""
    pending, seen, total = [value], set(), 0
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if type(item) not in (tuple, bytes, str, int, bool, type(None)):
            raise AssertionError('Mutable/foreign object retained as proof authority')
        total += sys.getsizeof(item)
        if type(item) is tuple:
            pending.extend(item)
    return total


class XP3MetadataProofCache(unittest.TestCase):
    def test_warm_raw_zlib_chain_proofs_reread_all_literal_metadata_without_payload_or_reparse(self):
        seeds = [
            (fixture(zipped_index=False), CONFIG),
            (fixture(zipped_index=True), CONFIG),
            (chain_fixture([[], [('owned/a.bin', [(0, b'Owned A')])], [('owned/b.bin', [(1, b'Owned B')])]],
                           [False, True, False]), CHAIN_CONFIG),
        ]
        for raw, config in seeds:
            codec = XP3ArchiveCodec()
            index = codec.inspect(BytesIO(raw), config)
            spans = [(b.offset, b.end) for b in index.state.blocks]
            source = MetadataOnly(raw, spans)
            with self.subTest(config=config, blocks=len(spans)), patch.object(codec, '_parse', side_effect=AssertionError('Warm proof reparsed metadata')):
                codec._checked(source, index, config)
            self.assertTrue(source.reads)
            self.assertEqual(source.reads[0], (0, 19))
            for start, end in spans:
                covered = set()
                for position, requested in source.reads:
                    covered.update(range(position, position + min(requested, 997)))
                self.assertTrue(all(position in covered for position in range(start, end)))
            self.assertLessEqual(max(count for _, count in source.reads), CHUNK)

    def test_key_changes_in_header_encoded_index_length_or_variant_require_cold_proof(self):
        base = fixture([('owned/a.bin', [(0, b'Owned')])])
        directory = struct.unpack_from('<Q', base, 11)[0]
        encoded = base[directory:]
        padded = base + bytes(len(encoded))
        relocated = base[:11] + struct.pack('<Q', len(base)) + base[19:] + encoded
        variants = [
            ('header', padded, CONFIG, relocated, CONFIG),
            ('encoded_index', base, CONFIG, fixture([('owned/b.bin', [(0, b'Owned')])]), CONFIG),
            ('length', base, CONFIG, base + b'\0', CONFIG),
            ('variant', base, CONFIG, base, CHAIN_CONFIG),
        ]
        for label, first, config, second, other_config in variants:
            codec = XP3ArchiveCodec()
            original = codec.inspect(BytesIO(first), config)
            with self.subTest(label=label), patch.object(codec, '_parse', wraps=codec._parse) as parser:
                codec.inspect(BytesIO(second), other_config)
                self.assertEqual(parser.call_count, 1)
            if label != 'variant':
                output = BytesIO()
                with self.assertRaises(GameAssetError):
                    codec.read_member(BytesIO(second), original, original.members[0].key, output, config)
                self.assertEqual(output.getvalue(), b'')
        codec = XP3ArchiveCodec()
        codec.inspect(BytesIO(base), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.inspect(BytesIO(fixture(flags=0x80000000)), CONFIG)

    def test_warm_cache_rejects_forged_records_lookup_blocks_and_bool_integer_substitution(self):
        raw = fixture([('owned/a.bin', [(0, b'A')]), ('owned/b.bin', [(0, b'B')])])
        codec = XP3ArchiveCodec()
        mutations = (
            lambda index: object.__setattr__(index, '_members_by_key', MappingProxyType({m.key: index.members[1] for m in index.members})),
            lambda index: object.__setattr__(index.state.records[0], 'flags', False),
            lambda index: object.__setattr__(index.state.records[0].segments[0], 'method', False),
            lambda index: object.__setattr__(index.state.blocks[0], 'flag', False),
            lambda index: object.__setattr__(index.members[0], 'size', True),
            lambda index: object.__setattr__(index.state, 'top_chunks', ((b'File', index.state.top_chunks[0][1], False), *index.state.top_chunks[1:])),
        )
        for number, mutate in enumerate(mutations):
            index = codec.inspect(BytesIO(raw), CONFIG)
            original_weight = retained_bytes(codec._proof_cache)
            mutate(index)
            output = BytesIO()
            with self.subTest(mutation=number), self.assertRaises(GameAssetError):
                codec.read_member(BytesIO(raw), index, index.members[0].key, output, CONFIG)
            self.assertEqual(output.getvalue(), b'')
            self.assertEqual(retained_bytes(codec._proof_cache), original_weight)
            # A forged public object cannot poison fresh expected facts.
            fresh = codec.inspect(BytesIO(raw), CONFIG)
            codec.read_member(BytesIO(raw), fresh, fresh.members[0].key, BytesIO(), CONFIG)

    def test_retained_cache_contains_only_immutable_primitives_and_accounts_for_keys_and_overhead(self):
        codec = XP3ArchiveCodec()
        raw = fixture()
        index = codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(codec._proof_cache_bytes, retained_bytes(codec._proof_cache))
        object.__setattr__(index.state.records[0], 'name', 'forged-owned-name.bin')
        again = codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(again.members[0].name, 'scenario/intro.ks')
        self.assertIsNot(index.state, again.state)
        self.assertIsNot(index.state.records[0], again.state.records[0])
        self.assertEqual(codec._proof_cache_bytes, retained_bytes(codec._proof_cache))

    def test_lru_entry_limit_heap_budget_and_overbudget_fallback_keep_all_checks(self):
        codec = XP3ArchiveCodec()
        raws = [fixture([(f'owned/{n}.bin', [(0, b'Owned')])]) for n in range(6)]
        for raw in raws[:4]:
            codec.inspect(BytesIO(raw), CONFIG)
        first_key = codec._proof_cache[0][0]
        codec.inspect(BytesIO(raws[0]), CONFIG)  # Make the first entry most recent.
        codec.inspect(BytesIO(raws[4]), CONFIG)
        self.assertEqual(len(codec._proof_cache), 4)
        self.assertIn(first_key, [entry[0] for entry in codec._proof_cache])
        self.assertEqual(codec._proof_cache_bytes, retained_bytes(codec._proof_cache))
        existing = codec.inspect(BytesIO(raws[0]), CONFIG)
        with patch('plugins.vn_kirikiri.archive.MAX_CACHE_BYTES', 8):
            codec._checked(BytesIO(raws[0]), existing, CONFIG)
            self.assertEqual(codec._proof_cache, ())
            self.assertEqual(codec._proof_cache_bytes, 0)
        budget_codec = XP3ArchiveCodec()
        budget_codec.inspect(BytesIO(raws[0]), CONFIG)
        one_entry = budget_codec._proof_cache_bytes
        with patch('plugins.vn_kirikiri.archive.MAX_CACHE_BYTES', one_entry + 128):
            budget_codec.inspect(BytesIO(raws[1]), CONFIG)
            self.assertEqual(len(budget_codec._proof_cache), 1)
            self.assertLessEqual(retained_bytes(budget_codec._proof_cache), one_entry + 128)
        cold = XP3ArchiveCodec()
        with patch('plugins.vn_kirikiri.archive.MAX_CACHE_BYTES', 8), patch.object(cold, '_parse', wraps=cold._parse) as parser:
            index = cold.inspect(BytesIO(raws[0]), CONFIG)
            cold.read_member(BytesIO(raws[0]), index, index.members[0].key, BytesIO(), CONFIG)
            self.assertEqual(cold._proof_cache, ())
            self.assertGreaterEqual(parser.call_count, 4)

    def test_warm_proofs_still_enforce_native_member_and_segment_limits(self):
        raw = fixture()
        codec = XP3ArchiveCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        for name, value in (('MAX_MEMBERS', 0), ('MAX_MEMBER', 1), ('MAX_SEGMENTS', 0)):
            with self.subTest(limit=name), patch('plugins.vn_kirikiri.archive.' + name, value), self.assertRaises(GameAssetError):
                codec._checked(BytesIO(raw), index, CONFIG)

    def test_cancellation_before_during_metadata_and_during_full_warm_validation_propagates(self):
        raw = fixture([(f'owned/{n:03d}.bin', [(0, b'Owned')]) for n in range(20)], zipped_index=True)
        codec = XP3ArchiveCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        spans = [(b.offset, b.end) for b in index.state.blocks]
        for phase in ('before', 'metadata', 'fields'):
            source, visits = MetadataOnly(raw, spans), []
            codec.cancellation = Cancellation(lambda: phase == 'before' or
                (phase == 'metadata' and bool(source.reads)) or (phase == 'fields' and len(visits) >= 2))
            original = codec._record_matches
            def record_matches(record, facts):
                visits.append(None)
                return original(record, facts)
            with self.subTest(phase=phase), patch.object(codec, '_record_matches', side_effect=record_matches), self.assertRaises(PluginError) as raised:
                codec._checked(source, index, CONFIG)
            self.assertEqual(raised.exception.code, 'cancelled')
            if phase == 'before':
                self.assertEqual(source.reads, [])
            if phase == 'fields':
                self.assertEqual(len(visits), 2)
        codec.cancellation = None
        codec._checked(BytesIO(raw), index, CONFIG)

    def test_metadata_only_protected_inspection_never_creates_editable_cache_authority(self):
        raw = fixture(flags=0x80000000)
        codec = XP3ArchiveCodec()
        summary = codec.metadata_summary(BytesIO(raw))
        self.assertEqual(summary['protected_members'], 1)
        self.assertEqual(codec._proof_cache, ())
        with self.assertRaises(GameAssetError) as raised:
            codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(raised.exception.code, 'protected')
        self.assertEqual(codec._proof_cache, ())


if __name__ == '__main__':
    unittest.main()
