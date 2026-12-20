"""Own synthetic ordinal SDAT fixtures; no resources or external code."""

from dataclasses import replace
from collections.abc import Mapping
from io import BytesIO
import struct
from types import MappingProxyType
import unittest

from plugins.vn_aquaplus_container.archive import CHUNK, MAX_ARCHIVE, MAX_MEMBER, SteamSDATCodec
from plugins.vn_aquaplus_container.archive_ordinal import OrdinalSteamSDATCodec, VARIANT
from scriptneko.sdk import GameAssetError

CONFIG = {'variant': VARIANT}


def fixture(files=None, trailer=b'own opaque trailer'):
    if files is None:
        files = [('same.tex', b'own first'), ('same.tex', b'own second'), ('SAME.TEX', b'own third')]
    names, offsets = bytearray(), []
    for name, _ in files:
        offsets.append(4 * len(files) + len(names))
        names += name.encode('utf-8') + b'\0'
    metadata = bytearray(b'Filename    ' + struct.pack('<I', 16 + 4 * len(files) + len(names)))
    metadata += struct.pack('<' + 'I' * len(offsets), *offsets) + names
    while len(metadata) % 8:
        metadata += b'\xd1'
    pack_at = len(metadata)
    metadata += b'Pack        ' + struct.pack('<II', 20 + 8 * len(files), len(files))
    payload_at = (pack_at + 20 + 8 * len(files) + 7) & ~7
    payload = bytearray()
    for _, block in files:
        payload += b'\xe1\xe2'
        metadata += struct.pack('<II', payload_at + len(payload), len(block))
        payload += block
    while len(metadata) < payload_at:
        metadata += b'\xd2'
    return bytes(metadata + payload) + trailer


class BoundedIO(BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.reads = []

    def read(self, size=-1):
        if type(size) is not int or not 0 <= size <= CHUNK:
            raise AssertionError('Own test rejects an unbounded source read')
        self.reads.append((self.tell(), size))
        return super().read(size)


class OrdinalSDATTests(unittest.TestCase):
    def setUp(self):
        self.codec = OrdinalSteamSDATCodec()

    def contents(self, source, index, key):
        output = BytesIO()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuild(self, raw, selected):
        source, output = BytesIO(raw), BytesIO()
        self.codec.rebuild(source, self.codec.inspect(source, CONFIG), selected, output, CONFIG)
        return output.getvalue()

    def test_metadata_only_unique_ordinals_preserve_colliding_names(self):
        source = BoundedIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([m.key for m in index.members], ['member-000000', 'member-000001', 'member-000002'])
        self.assertEqual([m.name for m in index.members],
                         ['records/000000/same.tex', 'records/000001/same.tex', 'records/000002/SAME.TEX'])
        self.assertEqual([m.state.native_name for m in index.members], [b'same.tex', b'same.tex', b'SAME.TEX'])
        self.assertTrue(all(at + size <= len(index.state.metadata) for at, size in source.reads))
        summary = self.codec.metadata_summary(source, CONFIG)
        self.assertEqual(summary['colliding_name_groups'], 1)
        self.assertEqual(summary['extension_counts'], {'tex': 3})
        self.assertFalse(summary['payload_read'])
        self.assertEqual(summary['inner_formats_decoded'], 0)
        with self.assertRaises(GameAssetError):
            SteamSDATCodec().inspect(BytesIO(fixture()), {'variant': 'steam-filename-pack-v1'})

    def test_native_name_validation_precedes_prefix_and_nfc(self):
        names = ['\\作品\\cafe\u0301.tex', '作品/café.tex', '作品/CAFÉ.TEX']
        source = BytesIO(fixture([(name, b'own') for name in names]))
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual(index.members[0].name, 'records/000000/作品/café.tex')
        self.assertEqual(index.members[0].state.native_name, names[0].encode())
        self.assertEqual(self.rebuild(source.getvalue(), {}), source.getvalue())

    def test_each_duplicate_is_independently_readable(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([self.contents(source, index, m.key) for m in index.members],
                         [b'own first', b'own second', b'own third'])

    def test_noop_equal_and_zero_size_are_byte_exact(self):
        for raw, replacements in (
            (fixture(), {}),
            (fixture(), {'member-000001': BytesIO(b'own second')}),
            (fixture([('empty', b''), ('empty', b'')]), {'member-000001': BytesIO()}),
        ):
            with self.subTest(raw_size=len(raw), keys=tuple(replacements)):
                self.assertEqual(self.rebuild(raw, replacements), raw)

    def test_append_changes_one_selected_ordinal_and_nothing_else(self):
        raw = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        replacement = 'Own longer żółw'.encode()
        rebuilt = self.rebuild(raw, {'member-000001': BytesIO(replacement)})
        field = index.members[1].state.fields_at
        self.assertEqual(rebuilt[:field], raw[:field])
        self.assertEqual(rebuilt[field + 8:len(raw)], raw[field + 8:])
        self.assertEqual(rebuilt[len(raw):], replacement)
        again = self.codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual([m.name for m in again.members], [m.name for m in index.members])
        self.assertEqual([self.contents(BytesIO(rebuilt), again, m.key) for m in again.members],
                         [b'own first', replacement, b'own third'])

    def test_multiple_replacements_are_serialized_in_native_record_order(self):
        raw = fixture()
        rebuilt = self.rebuild(raw, {'member-000002': BytesIO(b'own Z'),
                                     'member-000000': BytesIO(b'own A'), 'member-000001': BytesIO()})
        self.assertEqual(rebuilt[len(raw):], b'own Aown Z')
        index = self.codec.inspect(BytesIO(rebuilt), CONFIG)
        self.assertEqual([self.contents(BytesIO(rebuilt), index, m.key) for m in index.members],
                         [b'own A', b'', b'own Z'])

    def test_unsorted_safe_payloads_preserve_record_identity(self):
        raw = bytearray(fixture([('name', b'AAAA'), ('name', b'BBBB')]))
        original = self.codec.inspect(BytesIO(raw), CONFIG)
        a, b = [m.state.fields_at for m in original.members]
        raw[a:a + 8], raw[b:b + 8] = raw[b:b + 8], raw[a:a + 8]
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(self.contents(BytesIO(raw), index, 'member-000000'), b'BBBB')
        self.assertEqual(self.contents(BytesIO(raw), index, 'member-000001'), b'AAAA')
        self.assertEqual(self.rebuild(bytes(raw), {}), bytes(raw))

    def test_unsafe_native_paths_remain_refused_even_when_prefixed(self):
        for name in ('../own', '/own', '\\\\server\\own', 'C:/own', './own', 'own/../file',
                     'own/CON.txt', 'own//file', 'own/aux', 'own/trail.', 'own/trail ',
                     'own/a:b', 'own/line\nfeed', 'own/*', 'own/\x7f', 'own/..'):
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(fixture([(name, b'x')])), CONFIG)

    def test_invalid_utf8_and_unterminated_name_are_refused(self):
        raw = bytearray(fixture([('own', b'x')]))
        raw[20] = 0xff
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(error.exception.code, 'name')
        raw = bytearray(fixture([('own', b'x')]))
        raw[23] = 1
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)

    def test_original_and_virtual_name_length_budgets_are_both_enforced(self):
        names = [('a' * 256, 'member_name'),
                 ('/'.join(['a' * 200] * 5) + '/' + 'b' * 10, 'member_name')]
        for name, code in names:
            with self.subTest(length=len(name)), self.assertRaises(GameAssetError) as error:
                self.codec.inspect(BytesIO(fixture([(name, b'x')])), CONFIG)
            self.assertEqual(error.exception.code, code)
        # Native1020B is portable; ordinal prefix would exceed the SDK1024B limit.
        name = '/'.join(['a' * 200] * 5) + '/' + 'b' * 15
        self.assertEqual(len(name.encode()), 1020)
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(BytesIO(fixture([(name, b'x')])), CONFIG)
        self.assertEqual(error.exception.code, 'member_name')

    def test_exact_explicit_variant_is_required(self):
        for config in ({}, {'variant': 'steam-filename-pack-v1'}, {'variant': VARIANT, 'dedup': True},
                       {'variant': 1}, None):
            with self.subTest(config=config), self.assertRaises(GameAssetError) as error:
                self.codec.inspect(BytesIO(fixture()), config)
            self.assertEqual(error.exception.code, 'config')

    def test_corrupt_metadata_magic_tables_counts_and_extents_are_refused(self):
        raw = fixture()
        pack = raw.index(b'Pack        ')
        edits = [(0, b'X'), (pack, b'X'), (12, struct.pack('<I', 0xffffffff)),
                 (16, struct.pack('<I', 0)), (16, struct.pack('<I', 5)),
                 (16, struct.pack('<I', 0xffffffff)), (pack + 16, struct.pack('<I', 4)),
                 (pack + 12, struct.pack('<I', 20)), (pack + 12, struct.pack('<I', 0xffffffff))]
        for at, block in edits:
            damaged = bytearray(raw)
            damaged[at:at + len(block)] = block
            with self.subTest(at=at, block=block), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(damaged), CONFIG)

    def test_payload_metadata_overlap_aliases_and_limits_are_refused(self):
        raw = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        first, second = [m.state for m in index.members[:2]]
        for at, value in ((first.fields_at, 0), (first.fields_at, len(raw) + 1),
                          (second.fields_at, first.offset), (first.fields_at + 4, MAX_MEMBER + 1)):
            damaged = bytearray(raw)
            struct.pack_into('<I', damaged, at, value)
            with self.subTest(at=at, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(damaged), CONFIG)

    def test_truncated_metadata_or_payload_is_refused(self):
        raw = fixture(trailer=b'')
        for cut in (0, 16, 24, len(raw) - 1):
            with self.subTest(cut=cut), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw[:cut]), CONFIG)

    def test_forged_public_and_private_snapshots_fail_before_writes(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        first = index.members[0]
        variants = [replace(index, codec_id='other:codec'), replace(index, state=None),
                    replace(index, members=index.members[::-1]),
                    replace(index, state=replace(index.state, size=float(index.state.size))),
                    replace(index, state=replace(index.state, metadata=bytearray(index.state.metadata))),
                    replace(index, state=replace(index.state, entries=index.state.entries[::-1]))]
        for changes in ({'offset': 0}, {'size': 1}, {'fields_at': 12}, {'offset': True},
                        {'native_name': b'forged'}, {'portable_name': 'forged'},
                        {'fields_at': float(first.state.fields_at)}):
            member = replace(first, state=replace(first.state, **changes))
            members = (member, *index.members[1:])
            variants.append(replace(index, members=members,
                                    state=replace(index.state, entries=(member.state, *index.state.entries[1:]))))
        for forged in variants:
            for mode in ('read', 'rebuild'):
                output = BytesIO()
                with self.subTest(mode=mode, forged=forged), self.assertRaises(GameAssetError):
                    if mode == 'read':
                        self.codec.read_member(source, forged, first.key, output, CONFIG)
                    else:
                        self.codec.rebuild(source, forged, {}, output, CONFIG)
                self.assertEqual(output.getvalue(), b'')

    def test_bool_public_fields_are_not_accepted_as_ints(self):
        source = BytesIO(fixture())
        for field in ('api_version', 'member_size'):
            index = self.codec.inspect(source, CONFIG)
            if field == 'api_version':
                object.__setattr__(index, 'api_version', True)
            else:
                object.__setattr__(index.members[0], 'size', True)
            with self.subTest(field=field), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {}, BytesIO(), CONFIG)

    def test_forged_supplied_lookup_is_never_used_for_ordinal_selection(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        # Fault injection only: product code never reads SDK private fields.
        object.__setattr__(index, '_members_by_key', MappingProxyType({'member-000000': index.members[2]}))
        self.assertEqual(self.contents(source, index, 'member-000000'), b'own first')

    def test_source_metadata_change_is_detected_before_output(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        source.seek(0)
        source.write(b'X')
        output = BytesIO()
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_selection_snapshot_survives_callback_index_and_mapping_changes(self):
        class Mutator:
            def __init__(self):
                self.step, self.at, self.action = 0, 0, None

            def check(self):
                self.step += 1
                if self.step == self.at and self.action:
                    self.action()

        raw = fixture()
        for timing in range(1, 70):
            cancel = Mutator()
            codec = OrdinalSteamSDATCodec(cancel)
            source, output = BytesIO(raw), BytesIO()
            index = codec.inspect(source, CONFIG)
            config = {'variant': VARIANT}
            replacements = {'member-000001': BytesIO(b'own selected')}

            def mutate():
                config.clear()
                replacements.clear()
                replacements['member-000002'] = BytesIO(b'wrong selected')
                object.__setattr__(index, 'members', index.members[::-1])
                object.__setattr__(index, 'state', None)

            cancel.step, cancel.at, cancel.action = 0, timing, mutate
            codec.rebuild(source, index, replacements, output, config)
            again = self.codec.inspect(BytesIO(output.getvalue()), CONFIG)
            with self.subTest(timing=timing):
                self.assertEqual(self.contents(BytesIO(output.getvalue()), again, 'member-000001'), b'own selected')
                self.assertEqual(self.contents(BytesIO(output.getvalue()), again, 'member-000002'), b'own third')

    def test_unknown_key_invalid_outputs_and_aliases_are_refused(self):
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        for replacements, output in (({'missing': BytesIO(b'x')}, BytesIO()),
                                     ({'member-000000': source}, BytesIO()),
                                     ({}, source), ({}, BytesIO(b'occupied'))):
            with self.subTest(keys=tuple(replacements)), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, replacements, output, CONFIG)
        output = BytesIO()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'member-000000': output}, output, CONFIG)
        for key in (None, 0, 'missing'):
            with self.subTest(key=key), self.assertRaises(GameAssetError):
                self.codec.read_member(source, index, key, BytesIO(), CONFIG)

    def test_replacement_change_after_validation_is_detected(self):
        class ChangingIO(BytesIO):
            starts = 0

            def read(self, size=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        self.write(b'other')
                        self.seek(0)
                return super().read(size)

        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'member-000000': ChangingIO(b'first')}, BytesIO(), CONFIG)
        self.assertEqual(error.exception.code, 'conflict')

    def test_large_opaque_payload_is_bounded_and_cancellation_propagates(self):
        raw = fixture([('same', b'x' * (CHUNK * 3 + 7)), ('same', b'other')])
        source, output = BoundedIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

        class Cancel:
            def check(self):
                raise GameAssetError('cancelled', 'Own synthetic cancellation')

        with self.assertRaises(GameAssetError) as error:
            OrdinalSteamSDATCodec(Cancel()).inspect(BytesIO(raw), CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')

    def test_archive_length_limit_is_checked_without_payload_read(self):
        class LargeIO(BytesIO):
            def seek(self, offset, whence=0):
                if whence == 2:
                    return super().seek(MAX_ARCHIVE + 1, 0)
                return super().seek(offset, whence)

        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(LargeIO(fixture()), CONFIG)
        self.assertEqual(error.exception.code, 'limit')

    def test_file_count_and_metadata_budgets_precede_member_iteration(self):
        many = fixture([('same', b'')] * 100001)
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(BytesIO(many), CONFIG)
        self.assertEqual(error.exception.code, 'limit')
        raw = bytearray(fixture())
        pack = raw.index(b'Pack        ')
        struct.pack_into('<I', raw, pack + 12, 32 * 1024**2 + 1)
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertEqual(error.exception.code, 'limit')

    def test_replacement_budget_is_checked_before_copy(self):
        class LargeIO(BytesIO):
            def seek(self, offset, whence=0):
                if whence == 2:
                    return super().seek(MAX_MEMBER + 1, 0)
                return super().seek(offset, whence)

        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'member-000000': LargeIO()}, output, CONFIG)
        self.assertEqual(error.exception.code, 'limit')
        self.assertEqual(output.getvalue(), b'')

    def test_inspect_captures_valid_config_before_cancellation_callback(self):
        config = dict(CONFIG)

        class Mutator:
            def check(self):
                config.clear()

        index = OrdinalSteamSDATCodec(Mutator()).inspect(BytesIO(fixture()), config)
        self.assertEqual(len(index.members), 3)
        self.assertEqual(config, {})

    def test_read_uses_canonical_state_after_callback_index_mutation(self):
        class Mutator:
            action = None

            def check(self):
                if self.action:
                    action, self.action = self.action, None
                    action()

        cancel = Mutator()
        codec = OrdinalSteamSDATCodec(cancel)
        source, output = BytesIO(fixture()), BytesIO()
        index = codec.inspect(source, CONFIG)
        cancel.action = lambda: object.__setattr__(index, 'members', index.members[::-1])
        codec.read_member(source, index, 'member-000001', output, CONFIG)
        self.assertEqual(output.getvalue(), b'own second')

    def test_binary_read_and_write_failures_use_safe_diagnostics(self):
        class BadRead(BytesIO):
            def read(self, size=-1):
                return 'not binary'

        class BadWrite(BytesIO):
            def write(self, block):
                return len(block) - 1

        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(BadRead(fixture()), CONFIG)
        self.assertEqual(error.exception.code, 'truncated')
        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, BadWrite(), CONFIG)
        self.assertEqual(error.exception.code, 'stream')
        source.close()
        with self.assertRaises(GameAssetError) as error:
            self.codec.inspect(source, CONFIG)
        self.assertEqual(error.exception.code, 'stream')

    def test_every_source_replacement_and_output_cursor_is_owned_after_callback(self):
        class Mutator:
            action = None
            count = 0

            def check(self):
                self.count += 1
                if self.action:
                    self.action()

        raw = fixture([('same', b'A' * (CHUNK * 2 + 3)), ('same', b'BBBB')])
        for mode in ('read', 'noop', 'changed'):
            cancel = Mutator()
            codec = OrdinalSteamSDATCodec(cancel)
            source, output, replacement = BoundedIO(raw), BytesIO(), BoundedIO(b'Z' * (CHUNK + 7))
            index = codec.inspect(source, CONFIG)

            def disturb():
                source.seek(index.members[1].state.offset)
                replacement.seek(2)
                output.seek(1)

            cancel.action = disturb
            if mode == 'read':
                codec.read_member(source, index, 'member-000000', output, CONFIG)
                expected = b'A' * (CHUNK * 2 + 3)
            else:
                selected = {} if mode == 'noop' else {'member-000000': replacement}
                codec.rebuild(source, index, selected, output, CONFIG)
                expected = raw if mode == 'noop' else self.rebuild(raw, {'member-000000': BytesIO(replacement.getvalue())})
            with self.subTest(mode=mode):
                self.assertEqual(output.getvalue(), expected)
                self.assertEqual(output.tell(), len(expected))

    def test_mutable_mapping_item_lists_are_frozen_before_callbacks(self):
        pair = ['member-000001', BytesIO(b'own selected')]

        class MutableItems(Mapping):
            def __iter__(self):
                return iter((pair[0],))

            def __len__(self):
                return 1

            def __getitem__(self, key):
                return pair[1]

            def items(self):
                return iter((pair,))

        class Mutator:
            action = None

            def check(self):
                if self.action:
                    action, self.action = self.action, None
                    action()

        cancel = Mutator()
        codec = OrdinalSteamSDATCodec(cancel)
        source, output = BytesIO(fixture()), BytesIO()
        index = codec.inspect(source, CONFIG)

        def mutate():
            pair[:] = ['member-000002', BytesIO(b'wrong selected')]

        cancel.action = mutate
        codec.rebuild(source, index, MutableItems(), output, CONFIG)
        result = self.codec.inspect(BytesIO(output.getvalue()), CONFIG)
        self.assertEqual(self.contents(BytesIO(output.getvalue()), result, 'member-000001'), b'own selected')
        self.assertEqual(self.contents(BytesIO(output.getvalue()), result, 'member-000002'), b'own third')

    def test_malformed_mapping_items_fail_with_controlled_diagnostic(self):
        class BrokenItems(Mapping):
            def __iter__(self):
                return iter(('own',))

            def __len__(self):
                return 1

            def __getitem__(self, key):
                return None

            def items(self):
                return iter(([1],))

        source, output = BytesIO(fixture()), BytesIO()
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, self.codec.inspect(source, CONFIG), BrokenItems(), output, CONFIG)
        self.assertEqual(error.exception.code, 'stream')
        self.assertEqual(output.getvalue(), b'')

    def test_equal_replacement_growth_is_detected_before_first_output(self):
        class GrowingIO(BytesIO):
            def read(self, size=-1):
                block = super().read(size)
                if block:
                    position = self.tell()
                    self.seek(0, 2)
                    self.write(b'grew')
                    self.seek(position)
                return block

        source, output = BytesIO(fixture()), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'member-000000': GrowingIO(b'own first')}, output, CONFIG)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_inspection_rejects_header_or_length_mutation(self):
        class MutatingIO(BytesIO):
            mutation = None
            reads = 0

            def read(self, size=-1):
                block = super().read(size)
                self.reads += 1
                if self.mutation and self.reads == 3:
                    position = self.tell()
                    self.mutation(self)
                    self.seek(position)
                return block

        def grow(source):
            source.seek(0, 2)
            source.write(b'grew')

        def alter(source):
            source.seek(28)
            source.write(b'X')

        for mutation in (grow, alter):
            source = MutatingIO(fixture())
            source.mutation = mutation
            with self.subTest(mutation=mutation.__name__), self.assertRaises(GameAssetError) as error:
                self.codec.inspect(source, CONFIG)
            self.assertEqual(error.exception.code, 'conflict')

    def test_source_planning_mutation_is_rejected_before_output(self):
        source = BytesIO(fixture())

        class MutatingReplacement(BytesIO):
            def read(self, size=-1):
                block = super().read(size)
                source.seek(0, 2)
                source.write(b'grew')
                return block

        index = self.codec.inspect(source, CONFIG)
        output = BytesIO()
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {'member-000000': MutatingReplacement(b'new')}, output, CONFIG)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_output_extent_mutation_during_final_callbacks_never_reports_success(self):
        class Mutator:
            action = None

            def check(self):
                if self.action:
                    self.action()

        raw = fixture()
        for mode in ('read', 'rebuild'):
            cancel = Mutator()
            codec = OrdinalSteamSDATCodec(cancel)
            source, output = BytesIO(raw), BytesIO()
            index = codec.inspect(source, CONFIG)
            expected = index.members[0].size if mode == 'read' else len(raw)

            def change_length():
                if len(output.getbuffer()) == expected:
                    output.seek(0, 2)
                    output.write(b'outside modification')

            cancel.action = change_length
            with self.subTest(mode=mode), self.assertRaises(GameAssetError) as error:
                if mode == 'read':
                    codec.read_member(source, index, 'member-000000', output, CONFIG)
                else:
                    codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual(error.exception.code, 'conflict')

    def test_output_io_callbacks_cannot_retarget_original_mapping_or_index(self):
        class MutatingOutput(BytesIO):
            method = None
            action = None

            def act(self, method):
                if self.method == method and self.action:
                    action, self.action = self.action, None
                    action()

            def tell(self):
                self.act('tell')
                return super().tell()

            def seek(self, offset, whence=0):
                self.act('seek')
                return super().seek(offset, whence)

            def write(self, block):
                self.act('write')
                return super().write(block)

        raw = fixture()
        for mode in ('read', 'rebuild'):
            for method in ('tell', 'seek', 'write'):
                source, output = BytesIO(raw), MutatingOutput()
                index = self.codec.inspect(source, CONFIG)
                selected = {'member-000001': BytesIO(b'own selected')}

                def mutate():
                    selected.clear()
                    selected['member-000002'] = BytesIO(b'wrong selected')
                    object.__setattr__(index, 'members', index.members[::-1])
                    object.__setattr__(index, 'state', None)

                output.method, output.action = method, mutate
                if mode == 'read':
                    self.codec.read_member(source, index, 'member-000001', output, CONFIG)
                    expected = b'own second'
                else:
                    self.codec.rebuild(source, index, selected, output, CONFIG)
                    expected = self.rebuild(raw, {'member-000001': BytesIO(b'own selected')})
                with self.subTest(mode=mode, method=method):
                    self.assertIsNone(output.action)
                    self.assertEqual(output.getvalue(), expected)

    def test_output_seek_exception_is_a_controlled_stream_error(self):
        class BadSeek(BytesIO):
            def seek(self, offset, whence=0):
                raise OSError('Own output seek failure')

        source = BytesIO(fixture())
        index = self.codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError) as error:
            self.codec.read_member(source, index, 'member-000000', BadSeek(), CONFIG)
        self.assertEqual(error.exception.code, 'stream')


if __name__ == '__main__':
    unittest.main()
