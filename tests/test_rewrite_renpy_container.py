"""Owned hand-encoded data fixtures; no game bytes or executable deserialization."""
from dataclasses import replace
from io import BytesIO
import random
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container.archive import CHUNK, RPA3ArchiveCodec, VARIANT
from plugins.vn_renpy_container.data_vm import DataVM
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}
PUBLIC_KEY = 0x42424242


def integer(value):
    if 0 <= value < 0x80000000:
        return b'J' + struct.pack('<i', value)
    width = max(1, (value.bit_length() + 8) // 8)
    return b'\x8a' + bytes([width]) + value.to_bytes(width, 'little', signed=True)


def text(value):
    raw = value.encode('utf-8')
    return b'X' + struct.pack('<I', len(raw)) + raw


def index_data(entries, protocol=2):
    # Independent fixture encoding: dict MARK + SETITEMS; list MARK + APPENDS;
    # tuple MARK + TUPLE. Protocol2 has a legacy empty string prefix.
    body = bytearray(b'}(')
    for name, offset, size in entries:
        body += text(name) + b']((' + integer(offset ^ PUBLIC_KEY) + integer(size ^ PUBLIC_KEY)
        body += b'U\0te'
    body += b'u.'
    if protocol >= 4:
        return b'\x80' + bytes([protocol]) + b'\x95' + struct.pack('<Q', len(body)) + body
    return b'\x80' + bytes([protocol]) + body


def fixture(files=None, *, protocol=2, data=None, tail=b''):
    files = [('own/scene.rpy', b'Own opaque fixture'), ('images/own.png', b'Own image placeholder')] if files is None else files
    payload, entries = bytearray(), []
    for name, blob in files:
        payload += b'Owned padding.'
        entries.append((name, 34 + len(payload), len(blob)))
        payload += blob
    at = 34 + len(payload)
    raw_index = index_data(entries, protocol) if data is None else data
    return f'RPA-3.0 {at:016x} {PUBLIC_KEY:08x}\n'.encode() + payload + zlib.compress(raw_index) + tail


class Bounded(BytesIO):
    largest_write = 0

    def __init__(self, raw=b'', regions=None, step=CHUNK):
        super().__init__(raw)
        self.regions, self.step = regions, step

    def read(self, count=-1):
        assert 0 <= count <= CHUNK
        if self.regions is not None:
            assert any(start <= self.tell() and self.tell() + count <= end for start, end in self.regions)
        return super().read(min(count, self.step))

    def write(self, block):
        assert len(block) <= CHUNK
        self.largest_write = max(self.largest_write, len(block))
        return super().write(block)


class RPAContainerTests(unittest.TestCase):
    def setUp(self):
        self.codec = RPA3ArchiveCodec()

    def export(self, raw, values):
        source, output = Bounded(raw), Bounded()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {key: Bounded(blob) for key, blob in values.items()}, output, CONFIG)
        return output.getvalue()

    def test_metadata_only_protocols_names_and_partial_reads(self):
        for protocol in (2, 3, 4, 5):
            raw = fixture([('作品/own.rpyc', b'opaque'), ('empty.txt', b'')], protocol=protocol)
            at = int(raw[8:24], 16)
            source = Bounded(raw, [(0, 34), (at, len(raw))], step=7)
            summary = self.codec.metadata_summary(source, CONFIG)
            self.assertEqual(summary['pickle_protocol'], protocol)
            self.assertEqual(summary['extension_counts'], {'rpyc': 1, 'txt': 1})
            self.assertFalse(summary['payload_read'])
            self.assertEqual(summary['member_bytes'], 6)

    def test_public_sdk_harness_change_and_byte_exact_noop(self):
        context = PluginContext('vn_renpy_container')
        context.register_archive_codec(self.codec)
        raw = fixture()
        for value in (b'', b'Own longer replacement', b'Z' * (CHUNK * 2 + 9)):
            result = exercise(context, archives=[(self.codec.codec_id, raw, CONFIG, {'member-000000': value})])[0]
            self.assertEqual(self.export(raw, {'member-000000': value}), result)
        self.assertEqual(self.export(raw, {}), raw)
        self.assertEqual(self.export(raw, {'member-000000': b'Own opaque fixture'}), raw)

    def test_append_preserves_old_index_and_unchanged_members(self):
        raw = fixture()
        output = self.export(raw, {'member-000000': b'New owned bytes'})
        self.assertEqual(output[34:len(raw)], raw[34:])
        source = BytesIO(output)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual(index.state.protocol, 4)
        for member, expected in zip(index.members, (b'New owned bytes', b'Own image placeholder')):
            target = Bounded()
            self.codec.read_member(source, index, member.key, target, CONFIG)
            self.assertEqual(target.getvalue(), expected)

    def test_multiple_empty_replacements_keep_unique_offsets_and_order(self):
        raw = fixture()
        replacements = {'member-000000': b'', 'member-000001': b''}
        output = self.export(raw, replacements)
        self.assertEqual(output, self.export(raw, dict(reversed(list(replacements.items())))))
        index = self.codec.inspect(BytesIO(output), CONFIG)
        self.assertEqual([m.size for m in index.members], [0, 0])
        self.assertNotEqual(index.members[0].state.offset, index.members[1].state.offset)
        self.assertEqual(self.export(output, {}), output)
        empty = fixture([])
        self.assertEqual(self.codec.inspect(BytesIO(empty), CONFIG).members, ())
        self.assertEqual(self.export(empty, {}), empty)

    def test_writer_validates_its_own_representation_budget_before_output(self):
        body = bytearray(b'\x80\x04}')
        for name, at in (('one', 48), ('two', 63)):
            body += text(name) + b']' + integer(at ^ PUBLIC_KEY) + integer(1 ^ PUBLIC_KEY) + b'\x86as'
        body += b'.'
        raw = fixture([('one', b'a'), ('two', b'b')], data=bytes(body))
        source, output = BytesIO(raw), Bounded()
        with patch('plugins.vn_renpy_container.data_vm.MAX_VALUES', 11):
            index = self.codec.inspect(source, CONFIG)  # Two-field source fits.
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'member-000000': BytesIO(b'new')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_index_checksums_truncation_trailing_and_expansion_limits(self):
        raw = fixture()
        for bad in (raw[:-1], raw + b'x', raw + zlib.compress(b'own concatenation')):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(bad), CONFIG)
        corrupt = bytearray(raw)
        corrupt[-1] ^= 1
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(corrupt), CONFIG)
        with patch('plugins.vn_renpy_container.archive.MAX_RATIO', 1), self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture(data=b'\x80\x04}' + b'(' * 10000)), CONFIG)
        with patch('plugins.vn_renpy_container.archive.MAX_INDEX', 10), self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)

    def test_unknown_prefixes_fields_multiple_segments_bounds_and_paths_fail(self):
        own = 34 + len(b'Owned padding.')
        normal_tuple = integer(own ^ PUBLIC_KEY) + integer(1 ^ PUBLIC_KEY)
        bodies = [b'\x80\x04}' + text('own') + b']' + normal_tuple + b'C\x01x\x87as.',
                  b'\x80\x04}' + text('own') + b'](' + normal_tuple + b'C\0K\0tas.',
                  b'\x80\x04}' + text('own') + b'](' + normal_tuple + b'\x86' + normal_tuple + b'\x86es.',
                  index_data([('own', 0, 1)]), index_data([('../own', own, 1)]),
                  index_data([('own', own, 99999)]),
                  index_data([('one', own, 1), ('two', own, 0)])]
        for body in bodies:
            with self.subTest(body=body[:12]), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture([('own', b'x')], data=body)), CONFIG)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(fixture([('Own', b'a'), ('own', b'b')])), CONFIG)

    def test_snapshot_private_offsets_and_public_derived_fields_are_canonical(self):
        raw = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for changes in ({'offset': 0}, {'offset': float(index.members[0].state.offset)}, {'size': 1}):
            members = (replace(index.members[0], state=replace(index.members[0].state, **changes)), *index.members[1:])
            self.assertEqual(members, index.members)  # Public equality omits native state.
            forged = replace(index, members=members, state=replace(index.state, members=members))
            for action in ('read', 'rebuild'):
                output = Bounded()
                with self.subTest(changes=changes, action=action), self.assertRaises(GameAssetError) as error:
                    if action == 'read':
                        self.codec.read_member(source, forged, members[0].key, output, CONFIG)
                    else:
                        self.codec.rebuild(source, forged, {members[0].key: BytesIO(b'new')}, output, CONFIG)
                self.assertEqual(error.exception.code, 'snapshot')
                self.assertEqual(output.getvalue(), b'')
        for changes in ({'index_offset': 0}, {'public_key': 0}, {'expanded_index': 0}, {'protocol': 5}):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, replace(index, state=replace(index.state, **changes)), {}, Bounded(), CONFIG)

    def test_source_conflicts_aliases_output_and_replacement_mutation(self):
        raw = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for output, replacements in ((source, {}), (BytesIO(b'occupied'), {}),
                                     (BytesIO(), {'member-000000': source})):
            with self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, replacements, output, CONFIG)
        class Changing(BytesIO):
            starts = 0

            def read(self, count=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        self.write(b'other')
                        self.seek(0)
                return super().read(count)
        output = Bounded()
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'member-000000': Changing(b'first')}, output, CONFIG)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')
        source.seek(len(raw) - 1)
        source.write(b'X')
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, Bounded(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_cancellation_config_and_native_mutation_fuzz(self):
        codec = RPA3ArchiveCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            codec.inspect(BytesIO(fixture()), CONFIG)
        for config in ({}, {'variant': 'guess'}, CONFIG | {'key': 1}):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture()), config)
        randomizer = random.Random(309)
        raw = fixture()
        for _ in range(200):
            mutated = bytearray(raw)
            mutated[randomizer.randrange(len(raw))] ^= randomizer.randrange(1, 256)
            try:
                index = self.codec.inspect(BytesIO(mutated), CONFIG)
            except GameAssetError:
                continue
            output = Bounded()
            self.codec.rebuild(BytesIO(mutated), index, {}, output, CONFIG)
            self.assertEqual(output.getvalue(), bytes(mutated))


class DataVMTests(unittest.TestCase):
    def test_primitive_memo_and_frame_boundary_examples(self):
        # Scalar memo reference; mutable objects are never fetched.
        raw = b'\x80\x04}' + text('own') + b']K\x22K\0\x94h\0\x87as.'
        data, protocol = DataVM(raw).run()
        self.assertEqual(data, {'own': [(34, 0, 0)]})
        self.assertEqual(protocol, 4)
        for protocol in (2, 3, 4, 5):
            data, actual = DataVM(index_data([('a', 40, 2), ('b', 50, 3)], protocol)).run()
            self.assertEqual(actual, protocol)
            self.assertEqual(len(data), 2)

    def test_executable_object_buffer_and_unknown_opcodes_are_refused(self):
        # No imports/calls occur: every such opcode is rejected before operands.
        for operation in (b'c', b'\x93', b'R', b'b', b'i', b'o', b'\x81', b'\x92',
                          b'P', b'Q', b'\x82', b'\x83', b'\x84', b'\x96', b'\x97', b'\x98', b'2'):
            with self.subTest(operation=operation), self.assertRaises(GameAssetError):
                DataVM(b'\x80\x05}' + operation + b'.').run()

    def test_alias_cycles_duplicate_keys_and_negative_numbers_are_refused(self):
        bodies = [b'}q\0h\0.', b'}' + text('a') + b']q\0h\0as.',
                  b'}' + text('a') + b'K\1s' + text('a') + b'K\2s.',
                  b'}' + text('a') + b'J\xff\xff\xff\xffs.', b'}h\0.', b'}r\xff\xff\xff\xff.']
        for body in bodies:
            with self.assertRaises(GameAssetError):
                DataVM(b'\x80\x02' + body).run()

    def test_stack_depth_operations_memo_strings_and_frame_budgets(self):
        cases = [b'\x80\x04}\x87.', b'\x80\x04}(', b'\x80\x04}.x',
                 b'\x80\x04\x95' + struct.pack('<Q', 1) + b'X\0\0\0\0}.',
                 b'\x80\x04\x95' + struct.pack('<Q', 999) + b'}.',
                 b'\x80\x04}\x8a\x0a' + b'\0' * 10 + b'.',
                 b'\x80\x04}' + b'(' * 65 + b'.',
                 b'\x80\x04}' + text('a') + b'K\0' + b'\x85' * 65 + b's.',
                 b'\x80\x04}X\xff\xff\xff\x7f.']
        for body in cases:
            with self.assertRaises(GameAssetError):
                DataVM(body).run()
        with patch('plugins.vn_renpy_container.data_vm.MAX_OPERATIONS', 1), self.assertRaises(GameAssetError):
            DataVM(b'\x80\x04}.').run()
        with patch('plugins.vn_renpy_container.data_vm.MAX_STACK', 1), self.assertRaises(GameAssetError):
            DataVM(b'\x80\x04}}.').run()
        with patch('plugins.vn_renpy_container.data_vm.MAX_MEMO', 0), self.assertRaises(GameAssetError):
            DataVM(b'\x80\x04}\x94.').run()

    def test_repeated_marks_do_not_scan_an_existing_large_stack(self):
        class NoFullStackScan(list):
            def __iter__(self):
                raise AssertionError('MARK must use its tracked positions, not scan the full stack')

        vm = DataVM(b'\x80\x04}' + b']' * 7999 + b'(ta' * 1000)
        vm.stack = NoFullStackScan()
        with self.assertRaises(GameAssetError) as error:
            vm.run()  # Deliberately unfinished; every mark cycle stays bounded.
        self.assertEqual(str(error.exception), 'RPA data index is missing STOP')

    def test_owned_vm_mutation_fuzz_has_only_controlled_refusals(self):
        raw = index_data([('one', 40, 1), ('two', 60, 2)], 5)
        randomizer = random.Random(501)
        for _ in range(1000):
            changed = bytearray(raw)
            for _ in range(randomizer.randrange(1, 4)):
                changed[randomizer.randrange(len(changed))] ^= randomizer.randrange(1, 256)
            try:
                value, protocol = DataVM(bytes(changed)).run()
            except GameAssetError:
                continue
            self.assertIs(type(value), dict)
            self.assertIn(protocol, (2, 3, 4, 5))


if __name__ == '__main__':
    unittest.main()
