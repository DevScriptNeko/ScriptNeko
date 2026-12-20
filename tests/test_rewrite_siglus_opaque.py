"""Owned header92 fixtures and adversarial streams; no game bytes or masks."""
from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
import struct
import unittest

from plugins.vn_siglus_container.archive import (
    CHUNK, CODEC_ID, HEADER, MAX_MEMBER, MAX_METADATA, MAX_NAME_UNITS,
    MAX_RECORDS, MAX_SOURCE, SceneOpaqueCodec, VARIANT,
)
from plugins.vn_siglus_container.plugin import setup
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, PluginContext
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT}
OWN_BODIES = (bytes(range(256)) + b'OWN-NO-XOR', b'', b'OWN-TAIL\x00\xff')


def fixture(*, flag=0, names=('own-alpha', 'empty-middle', 'Żółw'), bodies=OWN_BODIES):
    """Independent explicit layout with all directory groups and opaque gaps."""
    words, raw = [0] * 23, bytearray(HEADER)
    words[0], words[21], words[22] = HEADER, flag, 870
    layout = {}

    def names_group(table_word, count_word, base_word, base_count_word, values):
        words[table_word], words[count_word] = len(raw), len(values)
        encoded = [value.encode('utf-16-le', errors='surrogatepass') for value in values]
        units_at = 0
        for value in encoded:
            raw.extend(struct.pack('<II', units_at, len(value) // 2))
            units_at += len(value) // 2
        raw.extend(b'\xa1\xa2')
        words[base_word], words[base_count_word] = len(raw), len(values)
        for value in encoded:
            raw.extend(value)
        raw.extend(b'\xb1\xb2\xb3\xb4')

    words[1], words[2] = len(raw), 1
    raw.extend(struct.pack('<II', 0xffffffff, 0xffffffff))
    names_group(3, 4, 5, 6, ('own-property',))
    words[7], words[8] = len(raw), 1
    raw.extend(struct.pack('<II', 0xffffffff, 0xffffffff))
    names_group(9, 10, 11, 12, ('own-command',))
    names_group(13, 14, 15, 16, names)
    words[17], words[18] = len(raw), len(names)
    index_at = len(raw)
    raw.extend(bytes(8 * len(names)))
    raw.extend(b'\xc1\xc2\xc3\xc4\xc5')
    words[19], words[20] = len(raw), len(names)
    body_offsets = []
    for ordinal, body in enumerate(bodies):
        raw.extend(b'OWN-GAP-' + bytes([ordinal]))
        body_offsets.append(len(raw))
        struct.pack_into('<II', raw, index_at + ordinal * 8, len(raw) - words[19], len(body))
        raw.extend(body)
    raw.extend(b'OWN-UNREFERENCED-SUFFIX')
    struct.pack_into('<23I', raw, 0, *words)
    layout.update(words=words, bodies=tuple(bodies), offsets=tuple(body_offsets), index=index_at)
    return bytes(raw), layout


def word_patch(raw, index, value):
    changed = bytearray(raw)
    struct.pack_into('<I', changed, index * 4, value)
    return bytes(changed)


class Bounded(BytesIO):
    def __init__(self, raw=b'', *, step=CHUNK, regions=None):
        super().__init__(raw)
        self.step, self.regions = step, regions
        self.reads, self.writes = [], []

    def read(self, count=-1):
        if type(count) is not int or not 0 <= count <= CHUNK:
            raise AssertionError('Unbounded raw read')
        if self.regions is not None:
            assert any(begin <= self.tell() and self.tell() + count <= end for begin, end in self.regions)
        self.reads.append((self.tell(), count))
        return super().read(min(self.step, count))

    def write(self, raw):
        if len(raw) > CHUNK:
            raise AssertionError('Unbounded raw write')
        self.writes.append(bytes(raw))
        return super().write(raw)


class SparseExtent(BytesIO):
    """A virtual extent tests admission budgets without allocating payloads."""
    def __init__(self, prefix, extent):
        super().__init__(prefix)
        self.extent = extent
        self.at_end = False
        self.reads = []

    def seek(self, offset, whence=0):
        if whence == 2 and offset == 0:
            self.at_end = True
            return self.extent
        self.at_end = False
        return super().seek(offset, whence)

    def tell(self):
        return self.extent if self.at_end else super().tell()

    def read(self, count=-1):
        self.reads.append((self.tell(), count))
        return super().read(count)


class SceneOpaqueTests(unittest.TestCase):
    def setUp(self):
        self.codec = SceneOpaqueCodec()

    def rebuild(self, raw, values):
        source, output = Bounded(raw), Bounded()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {key: Bounded(value) for key, value in values.items()}, output, CONFIG)
        return output.getvalue()

    def assert_refuses_without_output(self, callback):
        output = Bounded()
        with self.assertRaises(GameAssetError):
            callback(output)
        self.assertEqual(output.getvalue(), b'')
        self.assertEqual(output.writes, [])

    def test_public_registration_and_exercise_exact_noop_and_equal_members(self):
        context = PluginContext('vn_siglus_container')
        setup(context)
        self.assertEqual(set(context.archive_codecs), {CODEC_ID})
        self.assertFalse(context.formats)
        self.assertFalse(context.game_profiles)
        for flag in (0, 1):
            raw, _ = fixture(flag=flag)
            for replacements in ({}, {f'scene-{i:06d}': body for i, body in enumerate(OWN_BODIES)}):
                self.assertEqual(exercise(context, archives=[(CODEC_ID, raw, CONFIG, replacements)]), [raw])

    def test_inspection_reads_only_prefix_and_raw_reads_have_no_transform(self):
        for flag in (0, 1):
            raw, layout = fixture(flag=flag)
            source = Bounded(raw, regions=[(0, layout['words'][19])], step=7)
            index = self.codec.inspect(source, CONFIG)
            self.assertEqual([m.name for m in index.members], ['own-alpha.scene-raw', 'empty-middle.scene-raw', 'Żółw.scene-raw'])
            self.assertEqual(index.state.secondary_flag, flag)
            self.assertEqual([m.size for m in index.members], list(map(len, OWN_BODIES)))
            for member, expected in zip(index.members, OWN_BODIES):
                output = Bounded()
                self.codec.read_member(Bounded(raw, step=3), index, member.key, output, CONFIG)
                self.assertEqual(output.getvalue(), expected)
            self.assertEqual(self.rebuild(raw, {}), raw)

    def test_any_changed_member_refuses_before_first_write_even_late_change(self):
        raw, _ = fixture()
        source = Bounded(raw)
        index = self.codec.inspect(source, CONFIG)
        for value in (b'', OWN_BODIES[0] + b'growth', b'X' + OWN_BODIES[0][1:]):
            self.assert_refuses_without_output(lambda output: self.codec.rebuild(
                source, index, {'scene-000000': BytesIO(value)}, output, CONFIG))
        for last in (b'', OWN_BODIES[2] + b'growth', b'X' + OWN_BODIES[2][1:]):
            self.assert_refuses_without_output(lambda output: self.codec.rebuild(
                source, index, {'scene-000000': BytesIO(OWN_BODIES[0]),
                                'scene-000001': BytesIO(), 'scene-000002': BytesIO(last)}, output, CONFIG))

    def test_strict_config_required_before_callbacks(self):
        raw, _ = fixture()
        for config in ({}, None, [], {'variant': 'other'}, {'variant': VARIANT, 'key': 'excluded'}, {'variant': 1}):
            with self.subTest(config=config), self.assertRaises(GameAssetError) as error:
                self.codec.inspect(BytesIO(raw), config)
            self.assertEqual(error.exception.code, 'config')

    def test_header_size_signed_words_flags_and_count_consistency(self):
        raw, _ = fixture()
        for field, value in ((0, 91), (0, 96), (21, 2), (21, 0xffffffff), (22, 0xffffffff),
                             (2, 2), (4, 2), (6, 2), (8, 2), (10, 2), (12, 2),
                             (14, 0), (14, 4), (16, 4), (18, 4), (20, 4),
                             (1, 0x80000000), (14, MAX_RECORDS + 1)):
            with self.subTest(field=field, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(word_patch(raw, field, value)), CONFIG)

    def test_ordered_group_table_bounds_and_fixed_record_overlap(self):
        raw, layout = fixture()
        words = layout['words']
        for field, value in ((1, HEADER - 1), (3, words[1] + 7), (5, words[3] + 7),
                             (7, words[5] - 1), (9, words[7] + 7), (11, words[9] + 7),
                             (13, words[11] - 1), (15, words[13] + 23),
                             (17, words[15] - 1), (19, words[17] + 23), (19, len(raw) + 1)):
            with self.subTest(field=field, value=value), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(word_patch(raw, field, value)), CONFIG)

    def test_metadata_name_spans_utf16_and_implicit_nul_are_strict(self):
        raw, layout = fixture()
        for table_word in (3, 9, 13):
            table = layout['words'][table_word]
            for field, value in ((0, 0x80000000), (0, 0x7fffffff), (1, MAX_NAME_UNITS + 1), (1, 4096)):
                damaged = bytearray(raw)
                struct.pack_into('<I', damaged, table + 4 * field, value)
                with self.subTest(table=table_word, field=field, value=value), self.assertRaises(GameAssetError):
                    self.codec.inspect(BytesIO(damaged), CONFIG)
        for body in (b'\x00\xd8', b'\x00\xdc', b'\x00\x00'):
            damaged = bytearray(raw)
            damaged[layout['words'][15]:layout['words'][15] + 2] = body
            with self.subTest(body=body), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(damaged), CONFIG)

    def test_portable_flat_names_normalization_and_case_collisions(self):
        for bad in ('', 'CON', 'NUL', 'com1', '../own', '..', '.', '/own', 'own/path', 'own\\path',
                    'C:own', 'own.', 'own ', 'own\x00x', 'own\n', 'e\u0301', 'own?'):
            raw, _ = fixture(names=(bad, 'empty-middle', 'own-tail'))
            with self.subTest(name=bad), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), CONFIG)
        raw, _ = fixture(names=('own', 'OWN', 'own-tail'))
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(raw), CONFIG)

    def test_stored_spans_bounds_negative_values_and_positive_overlaps(self):
        raw, layout = fixture()
        first = layout['offsets'][0] - layout['words'][19]
        mutations = ((0, 0x80000000, len(OWN_BODIES[0])), (0, first, 0x80000000),
                     (0, first, MAX_MEMBER + 1), (0, len(raw), 0), (0, first, len(raw)),
                     (2, first + 1, len(OWN_BODIES[2])))
        for ordinal, offset, count in mutations:
            damaged = bytearray(raw)
            struct.pack_into('<II', damaged, layout['index'] + ordinal * 8, offset, count)
            with self.subTest(ordinal=ordinal, offset=offset, count=count), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(damaged), CONFIG)

    def test_zero_length_spans_preserve_bounds_without_claiming_storage_overlap(self):
        raw, layout = fixture()
        for relative in (0, layout['offsets'][0] - layout['words'][19] + 1,
                         len(raw) - layout['words'][19]):
            changed = bytearray(raw)
            struct.pack_into('<II', changed, layout['index'] + 8, relative, 0)
            self.assertEqual(self.rebuild(bytes(changed), {'scene-000001': b''}), bytes(changed))
        changed = bytearray(raw)
        struct.pack_into('<II', changed, layout['index'] + 8, len(raw) - layout['words'][19] + 1, 0)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(BytesIO(changed), CONFIG)

    def test_public_and_private_snapshot_tampering_fails_before_read_or_write(self):
        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        original = index.members[0]
        private_forged = replace(original, state=replace(original.state, offset=original.state.offset + 1))
        self.assertEqual(private_forged, original)  # SDK equality omits private state.
        changed_members = (private_forged, *index.members[1:])
        forged = [replace(index, codec_id='own:other'), replace(index, state=None),
                  replace(index, members=changed_members, state=replace(index.state, members=changed_members)),
                  replace(index, state=replace(index.state, size=float(index.state.size))),
                  replace(index, state=replace(index.state, prefix=bytearray(index.state.prefix))),
                  replace(index, state=replace(index.state, secondary_flag=False)),
                  replace(index, state=replace(index.state, prefix=index.state.prefix[:-1] + b'!'))]
        for changes in ({'ordinal': 1}, {'ordinal': False}, {'ordinal': 0.0},
                        {'offset': float(original.state.offset)}, {'offset': True}):
            member = replace(original, state=replace(original.state, **changes))
            members = (member, *index.members[1:])
            forged.append(replace(index, members=members, state=replace(index.state, members=members)))
        for invalid in forged:
            with self.subTest(index=invalid):
                self.assert_refuses_without_output(lambda output: self.codec.read_member(source, invalid, original.key, output, CONFIG))
                self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, invalid, {}, output, CONFIG))
        supplied = replace(index)
        object.__setattr__(supplied, 'api_version', True)
        self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, supplied, {}, output, CONFIG))

    def test_poisoned_sdk_member_cache_is_never_used(self):
        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        object.__setattr__(index, '_members_by_key', {index.members[0].key: index.members[2]})
        output = BytesIO()
        self.codec.read_member(source, index, 'scene-000000', output, CONFIG)
        self.assertEqual(output.getvalue(), OWN_BODIES[0])
        self.assertEqual(self.rebuild(raw, {'scene-000000': OWN_BODIES[0]}), raw)

    def test_callbacks_cannot_retarget_captured_index_config_or_replacement_mapping(self):
        raw, _ = fixture()
        for action in ('read', 'rebuild'):
            for when in range(1, 80):
                source = BytesIO(raw)
                index = self.codec.inspect(source, CONFIG)
                config = dict(CONFIG)
                replacements = {'scene-000000': BytesIO(OWN_BODIES[0])}

                class Mutator:
                    calls = 0

                    def check(self):
                        self.calls += 1
                        if self.calls == when:
                            object.__setattr__(index.members[0].state, 'offset', 0)
                            object.__setattr__(index, '_members_by_key', {'scene-000000': index.members[2]})
                            config.clear()
                            config['variant'] = 'not-admitted'
                            replacements.clear()
                            replacements['scene-000002'] = BytesIO(b'EVIL')

                codec, output = SceneOpaqueCodec(Mutator()), BytesIO()
                if action == 'read':
                    codec.read_member(source, index, 'scene-000000', output, config)
                    self.assertEqual(output.getvalue(), OWN_BODIES[0])
                else:
                    codec.rebuild(source, index, replacements, output, config)
                    self.assertEqual(output.getvalue(), raw)

    def test_callback_and_reentrant_reads_cannot_move_source_replacement_or_output_cursors(self):
        bodies = (bytes(range(256)) * (CHUNK // 64), b'', b'OWN-LAST')
        raw, _ = fixture(bodies=bodies)

        class CursorJumpRead(Bounded):
            def read(self, count=-1):
                result = super().read(count)
                self.seek(0)
                output.seek(0)  # Reentrant cursor move after read, before write.
                return result

        source = CursorJumpRead(raw, step=127)
        output = Bounded()
        index = self.codec.inspect(source, CONFIG)
        replacement = CursorJumpRead(bodies[0], step=113)

        class CursorJumpHook:
            def check(self):
                source.seek(31)
                replacement.seek(17)
                # Empty-output admission still requires position zero. Once
                # copying starts, every next write must be addressed afresh.
                output.seek(3 if output.writes else 0)

        codec = SceneOpaqueCodec(CursorJumpHook())
        codec.rebuild(source, index, {'scene-000000': replacement}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        self.assertEqual(output.tell(), len(raw))
        output = Bounded()
        codec.read_member(source, index, 'scene-000000', output, CONFIG)
        self.assertEqual(output.getvalue(), bodies[0])
        self.assertEqual(output.tell(), len(bodies[0]))

    def test_cyclic_and_deep_forged_private_graphs_fail_without_recursing(self):
        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        variants = []
        cyclic = replace(index)
        object.__setattr__(cyclic, 'state', cyclic)
        variants.append(cyclic)
        cyclic = replace(index)
        object.__setattr__(cyclic, 'members', (cyclic,))
        variants.append(cyclic)
        cyclic = replace(index, state=replace(index.state))
        object.__setattr__(cyclic.state, 'members', (cyclic.state,))
        variants.append(cyclic)
        deep = None
        for _ in range(2000):
            deep = (deep,)
        variants.append(replace(index, state=deep))
        variants.append(replace(index, state=replace(index.state, prefix=deep)))
        for ordinal, forged in enumerate(variants):
            with self.subTest(ordinal=ordinal):
                self.assert_refuses_without_output(lambda output: self.codec.read_member(source, forged, 'scene-000000', output, CONFIG))
                self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, forged, {}, output, CONFIG))

    def test_mapping_items_pairs_are_captured_before_cancellation_mutates_lists(self):
        raw, _ = fixture()
        source, output = BytesIO(raw), BytesIO()
        index = self.codec.inspect(source, CONFIG)
        pair = ['scene-000000', BytesIO(OWN_BODIES[0])]

        class MutablePairs(Mapping):
            def __iter__(self):
                return iter(('scene-000000',))

            def __len__(self):
                return 1

            def __getitem__(self, key):
                return pair[1]

            def items(self):
                yield pair

        class MutatePair:
            def check(self):
                pair[:] = ['scene-000002', BytesIO(b'EVIL')]

        SceneOpaqueCodec(MutatePair()).rebuild(source, index, MutablePairs(), output, CONFIG)
        self.assertEqual(output.getvalue(), raw)

    def test_malformed_replacement_items_and_excessive_selection_are_controlled(self):
        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)

        class Items(Mapping):
            def __init__(self, items, size=0):
                self.selected, self.size = items, size

            def __iter__(self):
                return iter(())

            def __len__(self):
                return self.size

            def __getitem__(self, key):
                raise KeyError(key)

            def items(self):
                return iter(self.selected)

        for items in ([None], [[]], [['scene-000000']], [['scene-000000', BytesIO(), 'extra']],
                      [[[], BytesIO()]], [[True, BytesIO()]]):
            self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, index, Items(items), output, CONFIG))
        self.assert_refuses_without_output(lambda output: self.codec.rebuild(
            source, index, Items([], MAX_RECORDS + 1), output, CONFIG))
        # The iterator itself is independently bounded even if __len__ lies.
        self.assert_refuses_without_output(lambda output: self.codec.rebuild(
            source, index, Items((('scene-000000', None) for _ in range(MAX_RECORDS + 1))), output, CONFIG))

    def test_metadata_mutation_during_inspection_is_detected(self):
        raw, layout = fixture()

        class ChangingMetadata(BytesIO):
            starts = 0

            def read(self, count=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        position = self.tell()
                        self.seek(layout['words'][1])
                        self.write(b'!')
                        self.seek(position)
                return super().read(count)

        with self.assertRaises(GameAssetError) as caught:
            self.codec.inspect(ChangingMetadata(raw), CONFIG)
        self.assertEqual(caught.exception.code, 'conflict')

    def test_duplicate_or_unknown_requested_keys_fail_before_first_write(self):
        class Duplicates(Mapping):
            def __iter__(self):
                return iter(('scene-000000',))

            def __len__(self):
                return 1

            def __getitem__(self, key):
                return BytesIO(OWN_BODIES[0])

            def items(self):
                return [('scene-000000', BytesIO(OWN_BODIES[0])), ('scene-000000', BytesIO(OWN_BODIES[0]))]

        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for replacements in ({'missing': BytesIO()}, Duplicates(), [], {True: BytesIO()}):
            self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, index, replacements, output, CONFIG))
        for key in ('missing', True, 0, None):
            self.assert_refuses_without_output(lambda output: self.codec.read_member(source, index, key, output, CONFIG))

    def test_invalid_output_streams_aliases_nonempty_and_short_writes(self):
        class ShortWrite(Bounded):
            def write(self, raw):
                return super().write(raw[:-1])

        class BoolWrite(Bounded):
            def write(self, raw):
                return True

        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for output in (source, BytesIO(b'occupied'), object(), ShortWrite(), BoolWrite()):
            for action in ('read', 'rebuild'):
                with self.subTest(output=type(output).__name__, action=action), self.assertRaises(GameAssetError):
                    if action == 'read':
                        self.codec.read_member(source, index, 'scene-000000', output, CONFIG)
                    else:
                        self.codec.rebuild(source, index, {}, output, CONFIG)
        output = BytesIO()
        for replacement in (source, output, object()):
            with self.subTest(replacement=type(replacement).__name__), self.assertRaises(GameAssetError):
                self.codec.rebuild(source, index, {'scene-000000': replacement}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_same_file_descriptor_stream_alias_is_rejected(self):
        class SharedFD(BytesIO):
            def fileno(self):
                return 41

        raw, _ = fixture()
        source = SharedFD(raw)
        index = self.codec.inspect(source, CONFIG)
        for action in ('read', 'rebuild'):
            with self.subTest(action=action), self.assertRaises(GameAssetError):
                if action == 'read':
                    self.codec.read_member(source, index, 'scene-000000', SharedFD(), CONFIG)
                else:
                    self.codec.rebuild(source, index, {}, SharedFD(), CONFIG)

    def test_truncation_invalid_binary_read_and_unseekable_streams(self):
        raw, layout = fixture()
        for cut in (0, HEADER - 1, HEADER, layout['words'][19] - 1, layout['offsets'][-1]):
            with self.subTest(cut=cut), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw[:cut]), CONFIG)

        class InvalidRead(BytesIO):
            def __init__(self, value):
                super().__init__(raw)
                self.value = value

            def read(self, count=-1):
                return self.value(count)

        for value in (lambda count: '', lambda count: b'', lambda count: bytearray(count),
                      lambda count: b'X' * (count + 1), lambda count: None):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(InvalidRead(value), CONFIG)
        for invalid in (object(), None):
            with self.assertRaises(GameAssetError):
                self.codec.inspect(invalid, CONFIG)

    def test_large_raw_member_uses_bounded_reads_and_writes(self):
        bodies = (b'OWN' * (CHUNK + 5), b'', b'OWN-LAST')
        raw, _ = fixture(bodies=bodies)
        source, output = Bounded(raw, step=333), Bounded()
        index = self.codec.inspect(source, CONFIG)
        self.codec.rebuild(source, index, {'scene-000000': Bounded(bodies[0], step=101)}, output, CONFIG)
        self.assertEqual(output.getvalue(), raw)
        self.assertGreater(len(output.writes), 3)
        self.assertLessEqual(max(map(len, output.writes)), CHUNK)

    def test_cancellation_before_any_output_and_during_bounded_streaming(self):
        raw, _ = fixture(bodies=(b'X' * (CHUNK * 3), b'', b'OWN-END'))
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)

        class Cancel:
            def __init__(self, when):
                self.when, self.calls = when, 0

            def check(self):
                self.calls += 1
                if self.calls == self.when:
                    raise GameAssetError('cancelled', 'Owned cancellation')

        self.assert_refuses_without_output(lambda output: SceneOpaqueCodec(Cancel(1)).rebuild(source, index, {}, output, CONFIG))
        self.assert_refuses_without_output(lambda output: SceneOpaqueCodec(Cancel(1)).read_member(source, index, 'scene-000000', output, CONFIG))

        class CancelAfterOutput:
            def check(self):
                if output.writes:
                    raise GameAssetError('cancelled', 'Owned streaming cancellation')

        output = Bounded()
        with self.assertRaises(GameAssetError) as error:
            SceneOpaqueCodec(CancelAfterOutput()).rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(error.exception.code, 'cancelled')
        self.assertEqual(len(output.getvalue()), CHUNK)

    def test_metadata_changes_conflict_and_payload_immutability_is_host_precondition(self):
        raw, layout = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        source.seek(layout['words'][1])
        source.write(b'!')  # Opaque metadata bytes still belong to the exact snapshot.
        self.assert_refuses_without_output(lambda output: self.codec.rebuild(source, index, {}, output, CONFIG))
        # No assertion of payload freshness is made: this transport's contract
        # explicitly requires host-owned immutable sources, without body hashes.

    def test_source_metadata_record_and_name_budget_caps_without_large_allocation(self):
        raw, layout = fixture()
        for extent in (HEADER - 1, MAX_SOURCE + 1):
            source = SparseExtent(raw[:HEADER], extent)
            with self.subTest(extent=extent), self.assertRaises(GameAssetError):
                self.codec.inspect(source, CONFIG)
            self.assertEqual(source.reads, [])
        source = SparseExtent(word_patch(raw, 19, MAX_METADATA + 1), MAX_METADATA + 2)
        with self.assertRaises(GameAssetError):
            self.codec.inspect(source, CONFIG)
        self.assertEqual(source.reads, [(0, HEADER)])
        for group in ((2, 4, 6), (8, 10, 12), (14, 16, 18, 20)):
            changed = raw
            for field in group:
                changed = word_patch(changed, field, MAX_RECORDS + 1)
            with self.subTest(group=group), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(changed), CONFIG)
        self.assertEqual(layout['words'][0], HEADER)

    def test_archive_index_constructor_and_members_remain_public_sdk_types(self):
        raw, _ = fixture()
        index = self.codec.inspect(BytesIO(raw), CONFIG)
        self.assertIs(type(index), ArchiveIndex)
        self.assertTrue(all(type(member) is ArchiveMember for member in index.members))

    def test_output_tell_error_in_empty_validation_is_a_controlled_stream_error(self):
        class TellError(Bounded):
            calls = 0

            def tell(self):
                self.calls += 1
                # length() has already completed two tells. This is the
                # separate empty-output cursor check, outside that helper.
                if self.calls == 3:
                    raise OSError('Owned unavailable output position')
                return super().tell()

        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        for action in ('read', 'rebuild'):
            output = TellError()
            with self.subTest(action=action), self.assertRaises(GameAssetError) as caught:
                if action == 'read':
                    self.codec.read_member(source, index, 'scene-000000', output, CONFIG)
                else:
                    self.codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual(caught.exception.code, 'stream')
            self.assertEqual(output.writes, [])

    def test_final_seek_error_after_copy_and_canonical_check_is_controlled(self):
        class FinalSeekError(Bounded):
            armed = False
            in_length = False
            final_seek_refused = False

            def seek(self, offset, whence=0):
                if whence == 2:
                    self.in_length = True
                elif self.in_length:
                    self.in_length = False
                elif self.armed:
                    self.final_seek_refused = True
                    raise OSError('Owned final position failure')
                return super().seek(offset, whence)

        raw, _ = fixture()
        for action, expected in (('read', OWN_BODIES[0]), ('rebuild', raw)):
            source, output = BytesIO(raw), FinalSeekError()
            index = self.codec.inspect(source, CONFIG)

            class ArmAfterCopy:
                def check(self):
                    if output.getvalue() == expected:
                        output.armed = True

            codec = SceneOpaqueCodec(ArmAfterCopy())
            with self.subTest(action=action), self.assertRaises(GameAssetError) as caught:
                if action == 'read':
                    codec.read_member(source, index, 'scene-000000', output, CONFIG)
                else:
                    codec.rebuild(source, index, {}, output, CONFIG)
            self.assertEqual(caught.exception.code, 'stream')
            self.assertTrue(output.final_seek_refused)
            self.assertEqual(output.getvalue(), expected)

    def test_incomplete_forged_sdk_and_private_instances_are_controlled(self):
        raw, _ = fixture()
        source = BytesIO(raw)
        index = self.codec.inspect(source, CONFIG)
        forged_index = object.__new__(ArchiveIndex)
        forged_snapshot = replace(index, state=object.__new__(type(index.state)))
        member = replace(index.members[0], state=object.__new__(type(index.members[0].state)))
        members = (member, *index.members[1:])
        forged_entry = replace(index, members=members, state=replace(index.state, members=members))
        for ordinal, invalid in enumerate((forged_index, forged_snapshot, forged_entry)):
            for action in ('read', 'rebuild'):
                output = Bounded()
                with self.subTest(ordinal=ordinal, action=action), self.assertRaises(GameAssetError) as caught:
                    if action == 'read':
                        self.codec.read_member(source, invalid, 'scene-000000', output, CONFIG)
                    else:
                        self.codec.rebuild(source, invalid, {}, output, CONFIG)
                self.assertEqual(caught.exception.code, 'index')
                self.assertEqual(output.writes, [])


if __name__ == '__main__':
    unittest.main()
