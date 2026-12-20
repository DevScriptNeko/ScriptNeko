"""Owned typed bundle proof-cache checks; no game reads. SPDX-License-Identifier: GPL-3.0-only."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import sys
from types import MappingProxyType
import unittest

import unity_bundle_proof_fixture as owned
from plugins.vn_unity_container import bundle_textures as candidate
from plugins.vn_unity_container.proof_facts import capture
from plugins.vn_unity_container import proof_facts
from scriptneko.sdk import ArchiveIndex
from scriptneko.sdk import GameAssetError, NativePackageContext


class TriggerSource(BytesIO):
    def __init__(self, raw, callback, minimum_count=0):
        super().__init__(raw); self.callback, self.minimum_count = callback, minimum_count
    def read(self, count=-1):
        raw = super().read(count)
        if self.callback is not None and count >= self.minimum_count:
            callback, self.callback = self.callback, None
            callback(self)
        return raw


class Liar(Mapping):
    def __init__(self, backing, reported=None, extra=False):
        self.backing, self.reported, self.extra, self.iterations = backing, reported, extra, 0
    def __len__(self):
        return len(self.backing) if self.reported is None else self.reported
    def __getitem__(self, key):
        return self.backing[key]
    def __iter__(self):
        for key in self.backing:
            self.iterations += 1; yield key
        while self.extra:
            self.iterations += 1; yield 'unexpected-key'


class Critical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = owned.owned_bundle(20)
        needle = b'Owned opaque body'
        positions, start = [], 0
        while True:
            start = cls.raw.find(needle, start)
            if start < 0:
                break
            positions.append(start); start += len(needle)
        cls.opaque_position = positions[10]

    def setUp(self):
        self.codec = candidate.UnityTextureBundleCodec()
        self.config = {'variant': candidate.VARIANT}
        self.index = self.codec.inspect(BytesIO(self.raw), self.config)
        self.codec.checked(BytesIO(self.raw), self.index, self.config)

    def check(self, index=None, raw=None):
        return self.codec.checked(BytesIO(self.raw if raw is None else raw), self.index if index is None else index, self.config)

    def test_independent_recursive_graph_and_original_aliases(self):
        private = self.check()
        self.assertIsNot(private, self.index)
        self.assertIsNot(private.state, self.index.state)
        outer = private.state.bundle_index
        self.assertIs(outer.members, outer.state.members)
        serial = private.state.groups[0].texture_index.state.asset_index
        self.assertIs(serial.members[0].state, serial.state.records[0])
        self.assertIs(serial.member(serial.members[0].key), serial.members[0])
        object.__setattr__(private.members[0].state, 'group', 99)
        self.assertEqual(self.check().members[0].state.group, 0)

    def test_all_native_record_tail_identity_fields(self):
        serial = self.index.state.groups[-1].texture_index.state.asset_index
        record = serial.state.records[-1]
        for field in ('ordinal', 'path_id', 'class_id', 'type_id', 'relative_offset', 'size', 'offset_field', 'size_field'):
            with self.subTest(field=field):
                before = getattr(record, field)
                object.__setattr__(record, field, before + 1)
                with self.assertRaises(GameAssetError): self.check()
                object.__setattr__(record, field, before)

    def test_numeric_type_bool_float_and_unknown_mutable(self):
        for field, bad in (('size', True), ('size', float(self.index.members[0].size)), ('state', bytearray(b'bad'))):
            graph = replace(self.index)
            member = graph.members[0]
            before = getattr(member, field)
            object.__setattr__(member, field, bad)
            with self.assertRaises(GameAssetError): self.check(graph)
            object.__setattr__(member, field, before)

    def test_api_fields(self):
        for target in (self.index, self.index.state.bundle_index, self.index.state.groups[-1].texture_index.state.asset_index):
            object.__setattr__(target, 'api_version', True)
            with self.assertRaises(GameAssetError): self.check()
            object.__setattr__(target, 'api_version', 1)

    def test_record_alias_clone_is_not_canonical(self):
        serial = self.index.state.groups[0].texture_index.state.asset_index
        original = serial.members[0].state
        object.__setattr__(serial.members[0], 'state', replace(original))
        with self.assertRaises(GameAssetError): self.check()

    def test_lookup_complete_identity_and_bounded_liar_iteration(self):
        for mode in ('extra', 'false-length', 'wrong-member', 'plain-dict', 'missing-item'):
            graph = replace(self.index)
            backing = {member.key: member for member in graph.members}
            liar = None
            if mode == 'extra':
                liar = Liar(backing, extra=True); lookup = MappingProxyType(liar)
            elif mode == 'false-length':
                liar = Liar(backing, reported=0); lookup = MappingProxyType(liar)
            elif mode == 'wrong-member':
                backing[graph.members[0].key] = graph.members[1]; lookup = MappingProxyType(backing)
            elif mode == 'missing-item':
                class Missing(Liar):
                    def __getitem__(self, key): raise KeyError(key)
                liar = Missing(backing); lookup = MappingProxyType(liar)
            else:
                lookup = backing
            object.__setattr__(graph, '_members_by_key', lookup)
            with self.subTest(mode=mode), self.assertRaises(GameAssetError): self.check(graph)
            if liar is not None:
                self.assertLessEqual(liar.iterations, len(graph.members) + 1)

    def test_opaque_byte_fields_are_complete(self):
        targets = [self.index.state.bundle_index.state,
                   self.index.state.groups[-1].texture_index.state.asset_index.state]
        for target in targets:
            for field in ('metadata', 'prefix'):
                before = getattr(target, field)
                object.__setattr__(target, field, before[:-1] + bytes((before[-1] ^ 1,)))
                with self.assertRaises(GameAssetError): self.check()
                object.__setattr__(target, field, before)

    def test_source_body_change_causes_fresh_cold_proof_and_matches_original(self):
        changed = bytearray(self.raw); changed[self.opaque_position] ^= 1; changed = bytes(changed)
        self.check(raw=changed)
        self.assertEqual(self.codec._cold_inspections, 2)
        original = owned.OriginalCodec()
        graph = original.inspect(BytesIO(self.raw), self.config)
        original.checked(BytesIO(changed), graph, self.config)
        # Outer container metadata is unchanged: a metadata-only key is unsafe.
        self.assertEqual(self.index.state.bundle_index.state.encoded_metadata,
                         self.codec.inspect(BytesIO(changed), self.config).state.bundle_index.state.encoded_metadata)

    def test_nested_metadata_change_misses_then_refuses_old_public_graph(self):
        changed = bytearray(self.raw); at = changed.find(b'h' * 16)
        self.assertGreater(at, 0); changed[at] ^= 1
        before = self.codec._proof_cache.stats()['entries']
        with self.assertRaises(GameAssetError): self.check(raw=bytes(changed))
        self.assertEqual(self.codec._proof_cache.stats()['entries'], before)
        self.assertEqual(self.codec._cold_inspections, 2)

    def test_source_mutation_during_digest_refuses_no_cache_commit(self):
        codec = candidate.UnityTextureBundleCodec()
        def mutate(stream):
            position = stream.tell(); stream.seek(self.opaque_position); stream.write(b'X'); stream.seek(position)
        with self.assertRaises(GameAssetError):
            codec.checked(TriggerSource(self.raw, mutate, minimum_count=32768), self.index, self.config)
        self.assertEqual(codec._proof_cache.stats()['entries'], 0)

    def test_callback_mutated_caller_graph_cannot_drive_projection(self):
        entry = self.index.members[0].state
        def mutate(_stream): object.__setattr__(entry, 'group', 99)
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.read_member(TriggerSource(self.raw, mutate), self.index, self.index.members[0].key, output, self.config)
        self.assertNotEqual(len(output.getvalue()), 0)  # private group 0, never attacker group99
        object.__setattr__(entry, 'group', 0)
        expected = BytesIO()
        self.codec.read_member(BytesIO(self.raw), self.index, self.index.members[0].key, expected, self.config)
        self.assertEqual(output.getvalue(), expected.getvalue())

    def test_context_callback_mutation_rejected_without_new_commit(self):
        before = candidate.CONTEXT
        codec = candidate.UnityTextureBundleCodec()
        def mutate(_stream): candidate.CONTEXT = NativePackageContext('en', 'pl')
        try:
            with self.assertRaises(GameAssetError):
                codec.checked(TriggerSource(self.raw, mutate), self.index, self.config)
            self.assertEqual(codec._proof_cache.stats()['entries'], 0)
        finally:
            candidate.CONTEXT = before

    def test_context_invalid_type_and_noncanonical_mutation(self):
        original = candidate.CONTEXT
        try:
            candidate.CONTEXT = object()
            with self.assertRaises(GameAssetError): self.check()
            context = NativePackageContext('und', 'und')
            object.__setattr__(context, 'source_locale', 'not canonical !')
            candidate.CONTEXT = context
            with self.assertRaises(GameAssetError): self.check()
            context = NativePackageContext('und', 'und')
            object.__delattr__(context, 'source_locale')
            candidate.CONTEXT = context
            with self.assertRaises(GameAssetError): self.check()
        finally:
            candidate.CONTEXT = original

    def test_three_full_byte_proofs_evict_only_lru(self):
        for value in (88, 89):
            changed = bytearray(self.raw); changed[self.opaque_position] = value
            self.check(raw=bytes(changed))
        stats = self.codec._proof_cache.stats()
        self.assertEqual(stats['entries'], 2); self.assertEqual(stats['evictions'], 1)
        self.assertEqual(self.codec._cold_inspections, 3)
        self.check()
        self.assertEqual(self.codec._cold_inspections, 4)

    def test_cache_only_source_limit_falls_back_unchanged(self):
        before = candidate.MAX_SOURCE
        try:
            candidate.MAX_SOURCE = len(self.raw) - 1
            graph = self.check()
            self.assertIsNot(graph, self.index)
        finally:
            candidate.MAX_SOURCE = before

    def test_malformed_private_cache_has_no_dataclass_authority(self):
        key = next(iter(self.codec._proof_cache._items))
        self.codec._proof_cache._items[key] = self.index
        with self.assertRaises(GameAssetError): self.check()

    def test_cancellation_checks_during_full_source_digest(self):
        class Cancel:
            def check(self): raise GameAssetError('cancelled', 'Owned cancellation')
        codec = candidate.UnityTextureBundleCodec(Cancel())
        with self.assertRaises(GameAssetError) as raised:
            codec.checked(BytesIO(self.raw), self.index, self.config)
        self.assertEqual(raised.exception.code, 'cancelled')
        self.assertEqual(codec._proof_cache.stats()['entries'], 0)

    def test_surrogate_string_and_missing_required_field_are_typed_errors(self):
        layout = self.index.state.groups[0].texture_index.members[0].state.layout
        original = layout.name
        object.__setattr__(layout, 'name', '\ud800')
        with self.assertRaises(GameAssetError): self.check()
        object.__setattr__(layout, 'name', original)
        member = self.index.members[0]
        original = member.size
        object.__delattr__(member, 'size')
        with self.assertRaises(GameAssetError): self.check()
        object.__setattr__(member, 'size', original)

    def test_junk_half_gib_source_refuses_before_byte_or_source_hash(self):
        class Junk:
            position = 0
            bytes_read = 0
            def tell(self): return self.position
            def seek(self, offset, whence=0):
                self.position = offset + (self.position if whence == 1 else 512 * 1024**2 if whence == 2 else 0)
                return self.position
            def read(self, count):
                self.bytes_read += count; self.position += count
                return b'X' * count
        original = proof_facts.sha256
        def forbidden(*_args, **_kwargs):
            raise AssertionError('Opaque-byte SHA started before cheap native header gates')
        proof_facts.sha256 = forbidden
        source = Junk()
        try:
            with self.assertRaises(GameAssetError):
                self.codec.checked(source, self.index, self.config)
            self.assertLessEqual(source.bytes_read, 8)
        finally:
            proof_facts.sha256 = original

    def test_scaled_shared_byte_work_deduplicates_and_bounds_before_hash(self):
        before_field, before_total, before_sha = proof_facts.MAX_BYTE_FIELD, proof_facts.MAX_HASH_BYTES, proof_facts.sha256
        counts = []
        class Measured:
            def __init__(self): self.inner = before_sha()
            def update(self, raw): counts.append(len(raw)); self.inner.update(raw)
            def digest(self): return self.inner.digest()
        try:
            proof_facts.MAX_BYTE_FIELD, proof_facts.MAX_HASH_BYTES = 8192, 4096
            proof_facts.sha256 = Measured
            shared = b'x' * 4096
            graph = ArchiveIndex(self.index.codec_id, (), (shared,) * 1000)
            draft, private = proof_facts.capture_draft(graph, self.codec._proof_schema)
            self.assertEqual(counts, [])
            witness = draft.finish()
            self.assertEqual(sum(counts), 4096)
            self.assertEqual(len(witness), len(capture(private, self.codec._proof_schema)[0]))
            counts.clear()
            over = ArchiveIndex(self.index.codec_id, (), (shared, b'y' * 4096))
            with self.assertRaises(proof_facts.Oversize):
                proof_facts.capture_draft(over, self.codec._proof_schema)
            self.assertEqual(counts, [])
            too_big = ArchiveIndex(self.index.codec_id, (), (b'z' * 8193,))
            with self.assertRaises(proof_facts.Oversize):
                proof_facts.capture_draft(too_big, self.codec._proof_schema)
            self.assertEqual(counts, [])
        finally:
            proof_facts.MAX_BYTE_FIELD, proof_facts.MAX_HASH_BYTES, proof_facts.sha256 = before_field, before_total, before_sha

    def test_deferred_byte_hash_chunks_are_cancellable_after_capture(self):
        original, chunks, callbacks = proof_facts.sha256, [], []
        class Measured:
            def __init__(self): self.inner = original()
            def update(self, raw): chunks.append(len(raw)); self.inner.update(raw)
            def digest(self): return self.inner.digest()
        graph = ArchiveIndex(self.index.codec_id, (), (b'owned' * 50000,))
        proof_facts.sha256 = Measured
        try:
            draft, private = proof_facts.capture_draft(graph, self.codec._proof_schema)
            self.assertEqual(chunks, [])
            def cancel():
                callbacks.append(True)
                if len(callbacks) == 2:
                    raise GameAssetError('cancelled', 'Owned deferred-byte cancellation')
            with self.assertRaises(GameAssetError): draft.finish(cancel)
            self.assertEqual(chunks, [65536])
            self.assertIsNot(private, graph)
        finally:
            proof_facts.sha256 = original

    def test_heap_includes_cache_dict_keys_and_noninterned_counter_int(self):
        cache = self.codec._proof_cache
        before = cache.stats()['retained_heap_bytes']
        cache.hits = 10**12
        after = cache.stats()['retained_heap_bytes']
        self.assertGreaterEqual(after - before, sys.getsizeof(cache.hits) - sys.getsizeof(0))

    def test_near_cap_counter_growth_evicts_and_remains_bounded(self):
        cache = self.codec._proof_cache
        key = next(iter(cache._items))
        cache.misses = 257
        before = cache.stats()['retained_heap_bytes']
        original = proof_facts.MAX_HEAP
        try:
            proof_facts.MAX_HEAP = before + proof_facts.COUNTER_HEADROOM + 1
            value = cache.get(key)
            self.assertIs(type(value), bytes)
            stats = cache.stats()
            self.assertLessEqual(stats['retained_heap_bytes'], proof_facts.MAX_HEAP)
            self.assertEqual(stats['entries'], 0)
            self.assertEqual(stats['evictions'], 1)
        finally:
            proof_facts.MAX_HEAP = original

    def test_oversized_and_explicitly_overflowing_lookup_lengths_are_typed_errors(self):
        class OverflowLength(Liar):
            def __len__(self): raise OverflowError('Owned overflowing lookup length')
        for lookup in (Liar({}, reported=2**100), OverflowLength({})):
            graph = ArchiveIndex(self.index.codec_id, (), None)
            object.__setattr__(graph, '_members_by_key', MappingProxyType(lookup))
            with self.subTest(mapping=type(lookup).__name__), self.assertRaises(GameAssetError) as raised:
                proof_facts.capture_draft(graph, self.codec._proof_schema)
            self.assertEqual(raised.exception.code, 'conflict')



if __name__ == "__main__":
    unittest.main()
