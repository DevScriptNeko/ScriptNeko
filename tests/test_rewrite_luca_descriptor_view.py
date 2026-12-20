"""Owned read-only descriptor PAK fixtures; no game files or upstream code."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import random
import struct
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import patch

from plugins.vn_luca.archive import CHUNK
from plugins.vn_luca.checksum import xxh64
from plugins.vn_luca.descriptor_view import DescriptorViewCodec, VARIANT
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import Cancellation, GameAssetError, PluginError

CONFIG = {'variant': VARIANT, 'name_encoding': 'utf-8'}


def fixture(files=None, *, descriptors=((11, 8),), flags=6, block_size=4, subdir=False):
    files = files if files is not None else [('owned/a.bin', b'First owned member'), ('owned/b.bin', b'Second')]
    count, n = len(files), len(descriptors)
    names_word_at = (34 + n * 6 + 3) // 4 * 4
    table_at = names_word_at + 4
    directory_end = table_at + count * 8
    optional = b''.join(struct.pack('<III', i + 5, i ^ 17, 0) for i in range(count)) if flags == 7 else b''
    names_at = directory_end + len(optional) + (7 if subdir else 0)
    names = b''.join(name.encode('utf-8') + b'\0' for name, _ in files)
    array_at = names_at + len(names)
    array_size = sum(width * count for _, width in descriptors)
    data_at = (array_at + array_size + block_size - 1) // block_size * block_size
    metadata = bytearray(data_at)
    struct.pack_into('<8I', metadata, 0, data_at, count, 99, block_size,
                     directory_end + len(optional) if subdir else 0, 0, 0, 0)
    metadata[32:34] = bytes((n, flags))
    cursor = array_at
    for ordinal, (kind, width) in enumerate(descriptors):
        struct.pack_into('<BBI', metadata, 34 + ordinal * 6, kind, width, cursor)
        for member, (_, raw) in enumerate(files):
            if (kind, width) == (11, 8):
                metadata[cursor + member * 8:cursor + (member + 1) * 8] = struct.pack('<Q', xxh64(raw) if raw else 0)
            else:
                metadata[cursor + member * width:cursor + (member + 1) * width] = bytes([(kind + member + 3) % 256]) * width
        cursor += count * width
    struct.pack_into('<I', metadata, names_word_at, names_at)
    metadata[directory_end:directory_end + len(optional)] = optional
    if subdir:
        metadata[names_at - 7:names_at] = b'OWNEDX\0'
    metadata[names_at:array_at] = names
    body = bytearray()
    for ordinal, (_, raw) in enumerate(files):
        start = data_at + len(body) if raw else 0
        struct.pack_into('<II', metadata, table_at + ordinal * 8, start // block_size, len(raw))
        body += raw
        body += b'\xa5' * ((-len(body)) % block_size)
    return bytes(metadata + body) + b'OWNED-TAIL'


class DescriptorViewTests(unittest.TestCase):
    def setUp(self):
        self.codec = DescriptorViewCodec()

    def read(self, source, index, key):
        output = BytesIO()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def assert_error(self, code, call):
        with self.assertRaises((PluginError, GameAssetError) if code == 'cancelled' else GameAssetError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)

    def test_known_one_through_four_descriptor_layouts_and_both_flags(self):
        sequences = [((11, 8),), ((11, 8), (1, 2)), ((3, 1), (11, 8)),
                     ((3, 1), (11, 8), (1, 2)), ((1, 2), (4, 2), (11, 8)),
                     ((0, 4), (1, 2), (2, 1), (11, 8)), ((3, 1), (4, 2), (11, 8), (1, 2))]
        for descriptors in sequences:
            for flags in (6, 7):
                for block_size in (4, 2048):
                    for subdir in (False, True):
                        with self.subTest(descriptors=descriptors, flags=flags, block_size=block_size, subdir=subdir):
                            raw = fixture(descriptors=descriptors, flags=flags, block_size=block_size, subdir=subdir)
                            source = BytesIO(raw)
                            index = self.codec.inspect(source, CONFIG)
                            self.assertEqual([m.name for m in index.members], ['owned/a.bin', 'owned/b.bin'])
                            self.assertEqual(self.read(source, index, index.members[0].key), b'First owned member')
                            self.assertEqual(self.read(source, index, index.members[1].key), b'Second')
                            self.assertEqual(source.getvalue(), raw)

    def test_inspect_summary_and_canonical_check_are_metadata_only(self):
        raw = fixture(descriptors=((3, 1), (11, 8), (1, 2)), flags=7, subdir=True)
        data_at, = struct.unpack_from('<I', raw)

        class MetadataOnly(BytesIO):
            def read(self, amount=-1):
                if not 0 <= amount <= CHUNK or self.tell() + amount > data_at:
                    raise AssertionError('Metadata reader entered payload or used an unbounded read')
                return super().read(amount)

        source = MetadataOnly(raw)
        index = self.codec.inspect(source, CONFIG)
        self.codec._checked(source, index, CONFIG)
        summary = self.codec.metadata_summary(source, CONFIG)
        self.assertFalse(summary['payload_read'])
        self.assertFalse(summary['native_export'])
        self.assertTrue(summary['optional_twelve_byte_records'])
        self.assertTrue(summary['subdirectory_label_present'])
        self.assertEqual(summary['descriptor_types'], [[3, 1], [11, 8], [1, 2]])

    def test_public_registry_reads_and_refuses_all_native_export_before_output(self):
        registry = GameAssetRegistry()
        registry.register_archive_codec(self.codec)
        raw = fixture()
        source = BytesIO(raw)
        index = registry.inspect(self.codec.codec_id, source, CONFIG)
        output = BytesIO()
        registry.read_member(self.codec.codec_id, source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'First owned member')
        for replacements in ({}, {index.members[0].key: BytesIO(b'Owned replacement')}):
            output = BytesIO()
            self.assert_error('read_only', lambda: registry.rebuild(self.codec.codec_id, source, index, replacements, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')
            self.assert_error('read_only', lambda: self.codec.rebuild(source, index, replacements, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')
        self.assertFalse(self.codec.can_write)
        self.assertEqual(source.getvalue(), raw)

    def test_empty_placeholder_requires_exact_zero_offset_and_checksum(self):
        raw = fixture([('empty.bin', b''), ('owned.bin', b'Owned')], descriptors=((3, 1), (11, 8)))
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(self.read(BytesIO(raw), index, index.members[0].key), b'')
        for position, kind, value in ((index.state.table_at, '<I', len(index.state.metadata) // index.state.block_size),
                                       (index.members[0].state.checksum_at, '<Q', xxh64(b''))):
            changed = bytearray(raw)
            struct.pack_into(kind, changed, position, value)
            self.assert_error('variant', lambda: self.codec.inspect(BytesIO(changed), CONFIG))

    def test_raw_corruption_and_bad_checksum_are_not_accepted_as_images(self):
        raw = fixture()
        original = self.codec.inspect(BytesIO(raw), CONFIG)
        for position in (original.members[1].state.offset, original.members[1].state.checksum_at):
            changed = bytearray(raw)
            changed[position] ^= 1
            source = BytesIO(changed)
            index = self.codec.inspect(source, CONFIG)
            self.assert_error('integrity', lambda: self.read(source, index, index.members[1].key))

    def test_truncation_short_reads_and_bounded_read_requests(self):
        body = bytes(range(251)) * 1100
        raw = fixture([('large.bin', body)])

        class ShortReads(BytesIO):
            def read(self, amount=-1):
                if not 0 <= amount <= CHUNK:
                    raise AssertionError('Unbounded read')
                return super().read(min(127, amount))

        source = ShortReads(raw)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual(self.read(source, index, index.members[0].key), body)
        for end in (0, 39, len(index.state.metadata) - 1, index.members[0].state.offset + 1):
            with self.subTest(end=end), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw[:end]), CONFIG)

        class TruncatedRead(BytesIO):
            def read(self, amount=-1):
                if self.tell() >= index.members[0].state.offset + 100:
                    return b''
                return super().read(min(amount, 100))

        self.assert_error('truncated', lambda: self.read(TruncatedRead(raw), index, index.members[0].key))

    def test_unknown_counts_flags_pairs_duplicates_and_reserved_are_refused(self):
        raw = fixture(descriptors=((3, 1), (11, 8)))
        mutations = [(32, '<B', 0), (32, '<B', 5), (33, '<B', 2), (33, '<B', 14),
                     (34, '<B', 99), (35, '<B', 2), (34, '<B', 11),
                     (12, '<I', 8), (20, '<I', 1), (24, '<I', 1), (28, '<I', 1)]
        for position, kind, value in mutations:
            changed = bytearray(raw)
            struct.pack_into(kind, changed, position, value)
            with self.subTest(position=position, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(changed), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture(descriptors=((3, 1),))), CONFIG)

    def test_additional_array_bounds_overlap_gaps_and_final_alignment_are_strict(self):
        raw = fixture(descriptors=((3, 1), (11, 8)), block_size=2048)
        original = self.codec.inspect(BytesIO(raw), CONFIG)
        for position, value in ((36, original.state.names_at - 1), (42, original.state.descriptors[0].offset),
                                (42, original.state.descriptors[1].offset + 1), (42, 0xffffffff),
                                (0, len(original.state.metadata) + 2048)):
            changed = bytearray(raw)
            struct.pack_into('<I', changed, position, value)
            with self.subTest(position=position, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(changed), CONFIG)

    def test_optional12_and_subdirectory_have_only_the_qualified_shapes(self):
        raw = fixture(descriptors=((11, 8), (1, 2)), flags=7, subdir=True)
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        tests = [(index.state.optional_at + 8, '<I', 1), (16, '<I', index.state.subdir_at + 1),
                 (48, '<I', index.state.names_at + 1), (index.state.subdir_at, '<B', 0),
                 (index.state.subdir_at + 6, '<B', 65)]
        for position, kind, value in tests:
            changed = bytearray(raw)
            struct.pack_into(kind, changed, position, value)
            with self.subTest(position=position), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(changed), CONFIG)
        # Opaque first/second optional words and descriptor values are admitted
        # as metadata, not asserted to be semantically independent of payload.
        self.assertEqual(self.read(BytesIO(raw), index, index.members[0].key), b'First owned member')

    def test_names_are_exact_bounded_utf8_and_public_sdk_safe(self):
        for names in (('../escape', 'safe'), ('same', 'SAME'), ('CON.txt', 'safe'), ('a\\b', 'safe'), ('', 'safe')):
            with self.subTest(names=names), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture([(name, b'Owned') for name in names])), CONFIG)
        raw = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        for position, value in ((index.state.names_at, 0xff), (index.state.descriptors[0].offset - 1, 65)):
            changed = bytearray(raw)
            changed[position] = value
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(changed), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture([('a' * 1025, b'Owned')])), CONFIG)

    def test_source_metadata_mutation_and_size_changes_remain_conflicts(self):
        raw = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        altered = bytearray(raw)
        altered[index.state.names_at] ^= 1
        for source in (BytesIO(altered), BytesIO(raw + b'X')):
            output = BytesIO()
            self.assert_error('conflict', lambda: self.codec.read_member(source, index, index.members[0].key, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')

    def test_canonical_snapshot_includes_private_fields_and_hidden_lookup(self):
        raw = fixture(descriptors=((3, 1), (11, 8)), flags=7, subdir=True)
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        first, second = index.members
        forgeries = []
        for field, value in (('flags', 6), ('names_at', float(index.state.names_at)), ('optional_size', 0),
                             ('table_at', index.state.table_at + 4), ('subdir_at', 0),
                             ('metadata', bytearray(index.state.metadata))):
            forgeries.append(replace(index, state=replace(index.state, **{field: value})))
        descriptors = (replace(index.state.descriptors[0], width=1.0), index.state.descriptors[1])
        forgeries.append(replace(index, state=replace(index.state, descriptors=descriptors)))
        for field, value in (('offset', second.state.offset), ('length', float(first.size)), ('ordinal', 1),
                             ('checksum_at', second.state.checksum_at), ('checksum', second.state.checksum)):
            members = (replace(first, state=replace(first.state, **{field: value})), second)
            forgeries.append(replace(index, members=members, state=replace(index.state, members=members)))
        forged = replace(index)
        object.__setattr__(forged, '_members_by_key', MappingProxyType({first.key: second, second.key: second}))
        forgeries.append(forged)
        for forged in forgeries:
            output = BytesIO()
            self.assert_error('index', lambda: self.codec.read_member(BytesIO(raw), forged, first.key, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')

    def test_separate_empty_outputs_and_native_aliases_preserve_source(self):
        raw = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for output in (source, BytesIO(b'Existing')):
            before = output.getvalue()
            self.assert_error('stream', lambda: self.codec.read_member(source, index, index.members[0].key, output, CONFIG))
            self.assertEqual(output.getvalue(), before)
        output = BytesIO()
        output.seek(1)
        self.assert_error('stream', lambda: self.codec.read_member(source, index, index.members[0].key, output, CONFIG))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'owned.pak'
            path.write_bytes(raw)
            with path.open('rb', buffering=0) as original, path.open('r+b', buffering=0) as alias:
                index = self.codec.inspect(original, CONFIG)
                self.assert_error('stream', lambda: self.codec.read_member(original, index, index.members[0].key, alias, CONFIG))
            self.assertEqual(path.read_bytes(), raw)

    def test_cancellation_and_output_stream_errors_are_not_swallowed(self):
        raw = fixture([('large.bin', b'X' * (CHUNK * 3))])
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        cancelled = [False]
        self.codec.cancellation = Cancellation(lambda: cancelled[0])

        class StopAtPayload(BytesIO):
            def read(self, amount=-1):
                value = super().read(amount)
                if self.tell() > len(index.state.metadata):
                    cancelled[0] = True
                return value

        self.assert_error('cancelled', lambda: self.read(StopAtPayload(raw), index, index.members[0].key))
        cancelled[0] = False

        class CancelRead(BytesIO):
            def read(self, amount=-1):
                raise GameAssetError('cancelled', 'Owned cancellation')

        self.assert_error('cancelled', lambda: self.read(CancelRead(raw), index, index.members[0].key))

        class WrongCount(BytesIO):
            def write(self, data):
                return float(len(data))

        self.assert_error('stream', lambda: self.codec.read_member(BytesIO(raw), index, index.members[0].key, WrongCount(), CONFIG))

    def test_limits_and_exact_config_are_admitted_before_large_metadata_reads(self):
        raw = fixture()
        for config in ({}, {**CONFIG, 'ignore': True}, {**CONFIG, 'variant': 'auto'},
                       {**CONFIG, 'name_encoding': 'shift-jis'}, {**CONFIG, 'variant': True}):
            self.assert_error('config', lambda: self.codec.inspect(BytesIO(raw), config))
        for field, value in (('MAX_MEMBERS', 1), ('MAX_INDEX', 40), ('MAX_MEMBER', 1)):
            with patch(f'plugins.vn_luca.descriptor_view.{field}', value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture([])), CONFIG)

    def test_mutation_corpus_fails_with_typed_errors_or_checksum_verified_bytes(self):
        raw = fixture(descriptors=((3, 1), (11, 8), (1, 2)), flags=7, subdir=True)
        rng = random.Random(0xDEC5)
        corpus = [raw[:end] for end in range(0, len(raw), 3)]
        for _ in range(120):
            changed = bytearray(raw)
            for _ in range(rng.randrange(1, 4)):
                changed[rng.randrange(len(raw))] ^= rng.randrange(1, 256)
            corpus.append(bytes(changed))
        for changed in corpus:
            try:
                source = BytesIO(changed)
                index = self.codec.inspect(source, CONFIG)
                for member in index.members:
                    result = self.read(source, index, member.key)
                    self.assertEqual(result, changed[member.state.offset:member.state.offset + member.size])
            except GameAssetError:
                pass

    def test_cache_uses_fresh_metadata_and_never_a_stale_longer_extent(self):
        original = fixture([(f'owned-long-{n}', b'X') for n in range(20)])
        old_index = self.codec.inspect(BytesIO(original), CONFIG)
        shorter = fixture([('owned-short', b'Y')])
        shorter += b'\0' * (len(original) - len(shorter))
        boundary, = struct.unpack_from('<I', shorter)
        self.assertLess(boundary, len(old_index.state.metadata))
        self.assertEqual(len(shorter), len(original))

        class FreshMetadataOnly(BytesIO):
            def read(self, amount=-1):
                if not 0 <= amount <= CHUNK or self.tell() + amount > boundary:
                    raise AssertionError('A stale cache extent entered the new payload')
                return super().read(amount)

        output = BytesIO()
        source = FreshMetadataOnly(shorter)
        self.assert_error('conflict', lambda: self.codec.read_member(source, old_index, old_index.members[0].key, output, CONFIG))
        self.assertEqual(output.getvalue(), b'')
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parse:
            current = self.codec.inspect(FreshMetadataOnly(shorter), CONFIG)
            self.codec._checked(FreshMetadataOnly(shorter), current, CONFIG)
            self.assertEqual(parse.call_count, 0)

    def test_cache_has_two_entry_lru_and_shared_literal_byte_budget(self):
        raws = [fixture([(f'owned-{n}', bytes([n + 1]))]) for n in range(3)]
        with patch.object(self.codec, '_parse_metadata', wraps=self.codec._parse_metadata) as parse:
            first = self.codec.inspect(BytesIO(raws[0]), CONFIG)
            self.codec.inspect(BytesIO(raws[1]), CONFIG)
            self.codec._checked(BytesIO(raws[0]), first, CONFIG)
            self.assertEqual(parse.call_count, 2)
            self.codec.inspect(BytesIO(raws[2]), CONFIG)
            self.assertEqual(len(self.codec._canonical_cache), 2)
            self.codec.inspect(BytesIO(raws[1]), CONFIG)
            self.assertEqual(parse.call_count, 4)
        budget = len(first.state.metadata) + 1
        with patch('plugins.vn_luca.descriptor_view.CACHE_METADATA_BUDGET', budget):
            self.codec.inspect(BytesIO(raws[0]), CONFIG)
            self.assertLessEqual(sum(len(c.metadata) for c in self.codec._canonical_cache), budget)
            self.assertEqual(len(self.codec._canonical_cache), 1)
        with patch('plugins.vn_luca.descriptor_view.CACHE_METADATA_BUDGET', 1):
            self.codec.inspect(BytesIO(raws[0]), CONFIG)
            self.assertEqual(self.codec._canonical_cache, ())

    def test_cached_primitives_do_not_alias_public_members_states_or_descriptors(self):
        raw = fixture(descriptors=((3, 1), (11, 8)))
        public = self.codec.inspect(BytesIO(raw), CONFIG)
        private = self.codec._canonical_cache[-1]

        def primitive(value):
            if type(value) is tuple:
                return all(primitive(item) for item in value)
            return type(value) in (str, int, bytes)

        self.assertTrue(primitive(private.records))
        self.assertTrue(primitive(private.descriptors))
        expected = private.records
        object.__setattr__(public.members[0].state, 'offset', public.members[1].state.offset)
        object.__setattr__(public.state.descriptors[0], 'offset', 0)
        fresh = self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertIs(self.codec._canonical_cache[-1], private)
        self.assertIs(private.records, expected)
        self.assertEqual(self.read(BytesIO(raw), fresh, fresh.members[0].key), b'First owned member')
        self.assert_error('index', lambda: self.read(BytesIO(raw), public, public.members[0].key))

    def test_manual_comparison_keeps_exact_types_and_hidden_lookup_binding(self):
        raw = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        forgeries = []
        for field in ('size', 'block_size', 'flags', 'table_at', 'names_at', 'optional_at', 'optional_size', 'subdir_at'):
            forgeries.append(replace(index, state=replace(index.state, **{field: float(getattr(index.state, field))})))
        for field in ('offset', 'length', 'ordinal', 'native_id', 'checksum_at', 'checksum'):
            member = replace(index.members[0], state=replace(index.members[0].state, **{field: float(getattr(index.members[0].state, field))}))
            members = (member, index.members[1])
            forgeries.append(replace(index, members=members, state=replace(index.state, members=members)))
        forged = replace(index)
        object.__setattr__(forged, 'api_version', 1.0)
        forgeries.append(forged)

        class StrSubclass(str):
            pass

        mappings = [dict(index._members_by_key),
                    MappingProxyType(dict(reversed(tuple(index._members_by_key.items())))),
                    MappingProxyType({StrSubclass(m.key): m for m in index.members})]
        for mapping in mappings:
            forged = replace(index)
            object.__setattr__(forged, '_members_by_key', mapping)
            forgeries.append(forged)
        for forged in forgeries:
            output = BytesIO()
            self.assert_error('index', lambda: self.codec.read_member(BytesIO(raw), forged, index.members[0].key, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')

    def test_output_callback_cannot_change_private_checksum_or_copy_extent(self):
        body = b'X' * (CHUNK * 2 + 17)
        raw = fixture([('owned', body)])
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        original_private = self.codec._canonical_cache[-1]
        damaged = bytearray(raw)
        damaged[index.members[0].state.offset] ^= 1
        forged_checksum = xxh64(damaged[index.members[0].state.offset:index.members[0].state.offset + len(body)])

        class MutatingOutput(BytesIO):
            def write(self, data):
                if data:
                    object.__setattr__(index.members[0].state, 'checksum', forged_checksum)
                    object.__setattr__(index.members[0].state, 'offset', 0)
                    object.__setattr__(index.members[0], 'size', 0)
                return super().write(data)

        output = MutatingOutput()
        self.assert_error('integrity', lambda: self.codec.read_member(BytesIO(damaged), index, index.members[0].key, output, CONFIG))
        self.assertEqual(len(output.getvalue()), len(body))
        self.assertEqual(original_private.records[0][2], len(body))
        self.assertEqual(original_private.records[0][3], len(index.state.metadata))
        self.assertEqual(original_private.records[0][7], xxh64(body))

    def test_source_callback_cannot_replace_original_binding_with_a_new_valid_snapshot(self):
        raw = fixture(descriptors=((3, 1), (11, 8)))
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        changed = bytearray(raw)
        changed[index.state.descriptors[0].offset] ^= 1  # Opaque, structurally valid table value.
        new_index = DescriptorViewCodec().inspect(BytesIO(changed), CONFIG)

        class MutatingOutput(BytesIO):
            def write(self, data):
                if data:
                    source.seek(0)
                    source.write(changed)
                    # Replace even all public fields with a valid new snapshot:
                    # the operation still remains bound to its original bytes.
                    object.__setattr__(index, 'members', new_index.members)
                    object.__setattr__(index, 'state', new_index.state)
                    object.__setattr__(index, '_members_by_key', new_index._members_by_key)
                return super().write(data)

        self.assert_error('conflict', lambda: self.codec.read_member(source, index, index.members[0].key, MutatingOutput(), CONFIG))

    def test_cache_promotion_clamps_limits_after_interleaved_replacement(self):
        raws = [fixture([(f'owned-{n}', bytes([n + 1]))]) for n in range(4)]
        publics = [self.codec.inspect(BytesIO(raw), CONFIG) for raw in raws[:2]]
        retained = self.codec._canonical_cache[0]
        other = DescriptorViewCodec()
        extras = [other._canonical(BytesIO(raw), CONFIG) for raw in raws[2:]]

        class InterleavedRead(BytesIO):
            changed = False

            def read(stream, amount=-1):
                if stream.tell() == 40 and not stream.changed:
                    stream.changed = True
                    self.codec._canonical_cache = tuple(extras) + (retained,)
                return super().read(amount)

        self.codec._checked(InterleavedRead(raws[0]), publics[0], CONFIG)
        self.assertLessEqual(len(self.codec._canonical_cache), 2)
        self.assertLessEqual(sum(len(c.metadata) for c in self.codec._canonical_cache), 32 * 1024**2)

    def test_large_owned_directory_hits_parser_cache_without_recreating_sdk_records(self):
        raw = fixture([(f'owned/{n:05d}.bin', b'X') for n in range(6045)], descriptors=((3, 1), (11, 8), (1, 2)), flags=7)
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        with patch.object(self.codec, '_parse_metadata', side_effect=AssertionError('Cache hit reparsed names/SDK records')):
            for _ in range(3):
                self.codec._checked(BytesIO(raw), index, CONFIG)


if __name__ == '__main__':
    unittest.main()
