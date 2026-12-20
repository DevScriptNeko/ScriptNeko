"""Owned descriptor/checksum PAK fixtures; no game files or upstream code."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import MappingProxyType
import unittest

from plugins.vn_luca.archive import CHUNK, HASH_VARIANT, LucaPakCodec, VARIANT
from plugins.vn_luca.checksum import XXH64, xxh64
from plugins.vn_luca.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': HASH_VARIANT, 'name_encoding': 'utf-8'}


def fixture(files=None, *, block_size=4, unknown_padding=False):
    """Create precisely the independently qualified one-descriptor layout."""
    files = files if files is not None else [('first.bin', b'Owned first'), ('second.bin', b'Owned second')]
    count, table_at = len(files), 44
    names_at = table_at + count * 8
    names = b''.join(name.encode('utf-8') + b'\0' for name, _ in files)
    checksum_at = names_at + len(names)
    data_at = (checksum_at + count * 8 + block_size - 1) // block_size * block_size
    header = struct.pack('<8I', data_at, count, 17, block_size, 0, 0, 0, 0)
    metadata = bytearray(header + bytes((1, 6, 11, 8)) + struct.pack('<II', checksum_at, names_at))
    body = bytearray()
    for _, raw in files:
        start = data_at + len(body) if raw else 0
        metadata += struct.pack('<II', start // block_size, len(raw))
        body += raw
        body += b'\xa7' * ((-len(body)) % block_size)
    metadata += names
    metadata += b''.join(struct.pack('<Q', xxh64(raw) if raw else 0) for _, raw in files)
    metadata += bytes(data_at - len(metadata))
    if unknown_padding:
        assert data_at > checksum_at + count * 8
        metadata[-1] = 0x5a
    return bytes(metadata + body) + b'OWNED-TAIL'


class DescriptorPakTests(unittest.TestCase):
    def read(self, codec, source, index, key):
        output = BytesIO()
        codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def assert_error(self, code, call):
        with self.assertRaises(PluginError if code == 'cancelled' else GameAssetError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)

    def test_registered_public_sdk_harness_uses_explicit_checksum_variant(self):
        context = PluginContext('vn_luca')
        setup(context)
        self.assertTrue({'vn_luca:pak', 'vn_luca:pak-descriptor-view', 'vn_luca:loopers-pak',
                         'vn_luca:kanon-cg-immutable-aux', 'vn_luca:kanon-font-pak'} <= set(context.archive_codecs))
        self.assertTrue({'vn_luca:script', 'vn_luca:loopers-dialogue', 'vn_luca:voice-dialogue'} <= set(context.formats))
        self.assertTrue({'vn_luca:cz', 'vn_luca:kanon-cz2-font'} <= set(context.image_codecs))
        self.assertFalse(context.game_profiles)
        raw = fixture([('first.bin', b'Owned first'), ('empty.bin', b''), ('last.bin', b'Owned last')])
        result = exercise(context, archives=[('vn_luca:pak', raw, CONFIG,
                                             {'member-000000': b'Changed owned first', 'member-000001': b'Filled'})])
        self.assertEqual(len(result), 1)

    def test_metadata_only_inspection_and_canonical_recheck_do_not_read_payload(self):
        raw = fixture([('empty.bin', b''), ('owned.bin', b'Owned\x00\xff')], block_size=2048)
        data_at, = struct.unpack_from('<I', raw)

        class MetadataOnly(BytesIO):
            def read(self, amount=-1):
                if not 0 <= amount <= CHUNK or self.tell() + amount > data_at:
                    raise AssertionError('Inspection attempted an unbounded or payload read')
                return super().read(amount)

        source, codec = MetadataOnly(raw), LucaPakCodec()
        index = codec.inspect(source, CONFIG)
        codec._checked(source, index, CONFIG)
        summary = codec.metadata_summary(source, CONFIG)
        self.assertEqual(index.state.table_at, 44)
        self.assertEqual(summary['payload_checksum'], 'xxh64-seed0-le')
        self.assertFalse(summary['payload_read'])
        self.assertEqual([m.name for m in index.members], ['empty.bin', 'owned.bin'])

    def test_explicit_variant_preserves_previous_clear_variant_refusal(self):
        raw = fixture()
        self.assert_error('variant', lambda: LucaPakCodec().inspect(
            BytesIO(raw), {'variant': VARIANT, 'name_encoding': 'utf-8'}))
        self.assert_error('config', lambda: LucaPakCodec().inspect(
            BytesIO(raw), {**CONFIG, 'ignore_checksum': True}))

    def test_exact_noop_equal_replacement_empty_and_zero_member_archive(self):
        for block_size in (4, 2048):
            for files in ([], [('empty.bin', b'')], [('a.bin', b'First'), ('b.bin', b'Next')]):
                raw, codec = fixture(files, block_size=block_size), LucaPakCodec()
                source = BytesIO(raw)
                index = codec.inspect(source, CONFIG)
                for replacements in ({}, {m.key: BytesIO(raw_value) for m, (_, raw_value) in zip(index.members, files)}):
                    output = BytesIO()
                    codec.rebuild(source, index, replacements, output, CONFIG)
                    self.assertEqual(output.getvalue(), raw)
                    for member, (_, expected) in zip(index.members, files):
                        self.assertEqual(self.read(codec, source, index, member.key), expected)

    def test_append_changes_only_directory_and_matching_little_endian_checksum_slots(self):
        files = [('first.bin', b'Original'), ('keep.bin', b'Keep this'), ('empty.bin', b'')]
        for block_size in (4, 2048):
            raw, codec = fixture(files, block_size=block_size), LucaPakCodec()
            source, output = BytesIO(raw), BytesIO()
            index = codec.inspect(source, CONFIG)
            replacements = {index.members[0].key: BytesIO(b'Longer owned replacement' * 9),
                            index.members[1].key: BytesIO(files[1][1]),
                            index.members[2].key: BytesIO(b'Filled')}
            codec.rebuild(source, index, replacements, output, CONFIG)
            rebuilt = output.getvalue()
            again = codec.inspect(BytesIO(rebuilt), CONFIG)
            allowed = set()
            for ordinal in (0, 2):
                allowed.update(range(44 + ordinal * 8, 52 + ordinal * 8))
                allowed.update(range(index.state.checksum_at + ordinal * 8, index.state.checksum_at + ordinal * 8 + 8))
            self.assertTrue(all(rebuilt[i] == value for i, value in enumerate(index.state.metadata) if i not in allowed))
            self.assertEqual(rebuilt[len(index.state.metadata):len(raw)], raw[len(index.state.metadata):])
            self.assertEqual(again.members[1].state, index.members[1].state)
            for ordinal, expected in enumerate((b'Longer owned replacement' * 9, b'Keep this', b'Filled')):
                member = again.members[ordinal]
                self.assertEqual(self.read(codec, BytesIO(rebuilt), again, member.key), expected)
                stored, = struct.unpack_from('<Q', rebuilt, again.state.checksum_at + ordinal * 8)
                self.assertEqual(stored, XXH64().update(expected).intdigest())
                if ordinal in (0, 2):
                    self.assertGreaterEqual(member.state.offset, len(raw))
                    self.assertEqual(member.state.offset % block_size, 0)
            self.assertEqual(len(rebuilt) % block_size, 0)
            self.assertEqual(source.getvalue(), raw)

    def test_clear_member_sets_container_empty_offset_and_checksum_sentinel(self):
        raw, codec = fixture([('first.bin', b'Original'), ('keep.bin', b'Keep')]), LucaPakCodec()
        source, output = BytesIO(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {index.members[0].key: BytesIO()}, output, CONFIG)
        rebuilt = output.getvalue()
        again = codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual((again.members[0].state.offset, again.members[0].size), (0, 0))
        self.assertEqual(self.read(codec, BytesIO(rebuilt), again, again.members[0].key), b'')
        self.assertEqual(struct.unpack_from('<Q', rebuilt, again.state.checksum_at)[0], 0)
        # The container sentinel does not change the public XXH64 algorithm.
        self.assertEqual(xxh64(b''), 0xef46db3751d8e999)

    def test_empty_sentinel_requires_exact_zero_offset_length_and_checksum(self):
        raw, codec = fixture([('empty.bin', b'')]), LucaPakCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual((index.members[0].state.offset, index.members[0].size), (0, 0))
        self.assertEqual(self.read(codec, BytesIO(raw), index, index.members[0].key), b'')
        output = BytesIO()
        codec.rebuild(BytesIO(raw), index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        for position, encoding, value in ((44, '<I', len(index.state.metadata) // index.state.block_size),
                                           (index.state.checksum_at, '<Q', xxh64(b'')),
                                           (index.state.checksum_at, '<Q', 1)):
            mutated = bytearray(raw)
            struct.pack_into(encoding, mutated, position, value)
            with self.subTest(position=position, value=value), self.assertRaises(GameAssetError):
                codec.inspect(BytesIO(mutated), CONFIG)

    def test_payload_and_table_corruption_are_rejected_before_any_rebuild_output(self):
        codec, raw = LucaPakCodec(), fixture([('a.bin', b'First'), ('b.bin', b'Second')])
        original = codec.inspect(BytesIO(raw), CONFIG)
        for position in (original.members[1].state.offset, original.state.checksum_at,
                         original.state.checksum_at + 8):
            corrupt = bytearray(raw)
            corrupt[position] ^= 0x80
            source = BytesIO(corrupt)
            index = codec.inspect(source, CONFIG)  # Metadata inspection intentionally does not hash payload.
            for changes in ({}, {index.members[0].key: BytesIO(b'Changed')}):
                output = BytesIO()
                self.assert_error('integrity', lambda: codec.rebuild(source, index, changes, output, CONFIG))
                self.assertEqual(output.getvalue(), b'')
            affected = 1 if position in (original.members[1].state.offset, original.state.checksum_at + 8) else 0
            self.assert_error('integrity', lambda: self.read(codec, source, index, index.members[affected].key))

    def test_source_metadata_mutation_remains_conflict_instead_of_snapshot_error(self):
        raw, codec = fixture(), LucaPakCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        source.seek(index.state.checksum_at)
        source.write(bytes((raw[index.state.checksum_at] ^ 1,)))
        for call in (lambda out: codec.read_member(source, index, index.members[0].key, out, CONFIG),
                     lambda out: codec.rebuild(source, index, {}, out, CONFIG)):
            output = BytesIO()
            self.assert_error('conflict', lambda: call(output))
            self.assertEqual(output.getvalue(), b'')

    def test_truncated_body_stream_and_physical_archive_are_rejected(self):
        raw, codec = fixture([('first.bin', b'Owned first'), ('last.bin', b'Last')]), LucaPakCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        self.assert_error('bounds', lambda: codec.inspect(BytesIO(raw[:index.members[1].state.offset + 1]), CONFIG))
        cutoff = index.members[1].state.offset + 1

        class TruncatedPayload(BytesIO):
            def read(self, amount=-1):
                if self.tell() >= cutoff:
                    return b''
                return super().read(min(amount, cutoff - self.tell()))

        output = BytesIO()
        self.assert_error('truncated', lambda: codec.rebuild(TruncatedPayload(raw), index, {}, output, CONFIG))
        self.assertEqual(output.getvalue(), b'')

    def test_unknown_descriptor_flags_header_fields_and_noncontiguous_names_refused(self):
        raw = fixture()
        mutations = [(32, '<B', 0), (32, '<B', 2), (33, '<B', 7), (33, '<B', 4),
                     (34, '<B', 3), (35, '<B', 4), (16, '<I', 1), (20, '<I', 1),
                     (24, '<I', 1), (28, '<I', 1), (12, '<I', 8),
                     (40, '<I', 44), (36, '<I', 44), (36, '<I', 0xffffffff)]
        for position, kind, value in mutations:
            mutated = bytearray(raw)
            struct.pack_into(kind, mutated, position, value)
            with self.subTest(position=position, value=value), self.assertRaises(GameAssetError):
                LucaPakCodec().inspect(BytesIO(mutated), CONFIG)
        # Insert a gap into the name/checksum boundary while keeping all later
        # directory geometry internally plausible: names must still be exact.
        gap = bytearray(fixture(block_size=2048))
        checksum_at, = struct.unpack_from('<I', gap, 36)
        struct.pack_into('<I', gap, 36, checksum_at + 1)
        self.assert_error('variant', lambda: LucaPakCodec().inspect(BytesIO(gap), CONFIG))

    def test_unknown_alignment_padding_is_preserved_but_changed_write_refused(self):
        raw, codec = fixture(block_size=2048, unknown_padding=True), LucaPakCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        output = BytesIO()
        codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        output = BytesIO()
        self.assert_error('variant', lambda: codec.rebuild(
            source, index, {index.members[0].key: BytesIO(b'Changed')}, output, CONFIG))
        self.assertEqual(output.getvalue(), b'')

    def test_snapshot_private_checksum_offsets_member_states_and_lookup_cannot_be_forged(self):
        raw, codec = fixture(), LucaPakCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        first, second = index.members
        forged = [replace(index, state=replace(index.state, checksum_at=None)),
                  replace(index, state=replace(index.state, checksum_at=index.state.checksum_at + 8)),
                  replace(index, state=replace(index.state, checksum_at=float(index.state.checksum_at))),
                  replace(index, state=replace(index.state, table_at=40)),
                  replace(index, state=replace(index.state, flags=512)),
                  replace(index, state=replace(index.state, unknown_padding=0))]
        for field, value in (('offset', second.state.offset), ('ordinal', 1), ('length', float(first.size))):
            members = (replace(first, state=replace(first.state, **{field: value})), second)
            forged.append(replace(index, members=members, state=replace(index.state, members=members)))
        lookup = replace(index)
        object.__setattr__(lookup, '_members_by_key', MappingProxyType({first.key: second, second.key: second}))
        forged.append(lookup)
        for snapshot in forged:
            for operation in ('read', 'write'):
                output = BytesIO()
                with self.subTest(operation=operation, snapshot=snapshot.state):
                    if operation == 'read':
                        self.assert_error('index', lambda: codec.read_member(source, snapshot, first.key, output, CONFIG))
                    else:
                        self.assert_error('index', lambda: codec.rebuild(source, snapshot, {}, output, CONFIG))
                    self.assertEqual(output.getvalue(), b'')

    def test_checksum_of_actual_copied_source_detects_change_after_preverification(self):
        for changed in (False, True):
            raw, codec = fixture(), LucaPakCodec()
            source = BytesIO(raw)
            index = codec.inspect(source, CONFIG)

            class MutateSourceOnOutput(BytesIO):
                mutated = False

                def write(self, data):
                    count = super().write(data)
                    if data and not self.mutated:
                        self.mutated = True
                        source.seek(index.members[1].state.offset)
                        source.write(b'X')
                    return count

            changes = {index.members[0].key: BytesIO(b'Changed')} if changed else {}
            self.assert_error('integrity', lambda: codec.rebuild(source, index, changes, MutateSourceOnOutput(), CONFIG))

    def test_changed_and_equal_replacement_mutations_are_detected(self):
        for equal in (False, True):
            raw, codec = fixture(), LucaPakCodec()
            source = BytesIO(raw)
            index = codec.inspect(source, CONFIG)
            replacement = BytesIO(b'Owned first' if equal else b'Changed owned')

            class MutateReplacementOnOutput(BytesIO):
                mutated = False

                def write(self, data):
                    count = super().write(data)
                    if data and not self.mutated:
                        self.mutated = True
                        replacement.seek(0)
                        replacement.write(b'X')
                    return count

            self.assert_error('conflict', lambda: codec.rebuild(
                source, index, {index.members[0].key: replacement}, MutateReplacementOnOutput(), CONFIG))

    def test_output_aliases_positions_and_native_handle_aliases_do_not_mutate_source(self):
        raw, codec = fixture(), LucaPakCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for operation in ('read', 'write'):
            for output in (source, BytesIO(b'Existing')):
                before = output.getvalue()
                with self.subTest(operation=operation):
                    call = (lambda: codec.read_member(source, index, index.members[0].key, output, CONFIG)) if operation == 'read' else (
                        lambda: codec.rebuild(source, index, {}, output, CONFIG))
                    self.assert_error('stream', call)
                    self.assertEqual(output.getvalue(), before)
            output = BytesIO()
            output.seek(3)
            self.assert_error('stream', lambda: codec.rebuild(source, index, {}, output, CONFIG))
            self.assertEqual(output.getvalue(), b'')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'owned.pak'
            path.write_bytes(raw)
            with path.open('rb', buffering=0) as original:
                canonical = codec.inspect(original, CONFIG)
                with path.open('r+b', buffering=0) as alias:
                    self.assert_error('stream', lambda: codec.rebuild(original, canonical, {}, alias, CONFIG))
                    self.assert_error('stream', lambda: codec.rebuild(
                        original, canonical, {canonical.members[0].key: alias}, BytesIO(), CONFIG))
            self.assertEqual(path.read_bytes(), raw)

    def test_short_bounded_reads_stream_large_payload_and_checksum(self):
        payload = bytes(range(256)) * 800 + b'tail'
        raw, codec = fixture([('owned.bin', payload)]), LucaPakCodec()

        class ShortReads(BytesIO):
            def read(self, amount=-1):
                if not 0 <= amount <= CHUNK:
                    raise AssertionError('Unbounded read')
                return super().read(min(amount, 113))

        source = ShortReads(raw)
        index = codec.inspect(source, CONFIG)
        self.assertEqual(self.read(codec, source, index, index.members[0].key), payload)
        output = BytesIO()
        codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

    def test_cancellation_during_preverification_and_copy_survives_wrappers(self):
        payload = b'X' * (CHUNK * 3)
        raw, codec = fixture([('owned.bin', payload)]), LucaPakCodec()
        index = codec.inspect(BytesIO(raw), CONFIG)
        cancelled = [False]

        class StopDuringVerify(BytesIO):
            def read(self, amount=-1):
                data = super().read(amount)
                if self.tell() > len(index.state.metadata):
                    cancelled[0] = True
                return data

        codec.cancellation = Cancellation(lambda: cancelled[0])
        output = BytesIO()
        self.assert_error('cancelled', lambda: codec.rebuild(StopDuringVerify(raw), index, {}, output, CONFIG))
        self.assertEqual(output.getvalue(), b'')
        cancelled[0] = False

        class StopDuringCopy(BytesIO):
            def write(self, data):
                count = super().write(data)
                if data:
                    cancelled[0] = True
                return count

        self.assert_error('cancelled', lambda: codec.rebuild(BytesIO(raw), index, {}, StopDuringCopy(), CONFIG))


if __name__ == '__main__':
    unittest.main()
