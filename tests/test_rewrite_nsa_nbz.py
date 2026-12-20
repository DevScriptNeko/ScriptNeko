"""Owned NSA/NBZ fixtures; no game bytes, images, scripts or key table."""
import bz2
from dataclasses import replace
from io import BytesIO
import random
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_ponscripter.archive import NSAArchiveCodec, VARIANT, CHUNK
from plugins.vn_ponscripter.nbz_archive import NSANBZArchiveCodec, NBZ_VARIANT, MAX_RATIO
from scriptneko.sdk import Cancellation, GameAssetError, PluginError

CONFIG = {'variant': NBZ_VARIANT}


def fixture(files=None):
    # Owned name, plaintext, method, optional exact stored-byte override.
    files = files or [('raw.bin', b'Own raw fixture', 0, None),
                      ('nbz.bin', b'Own bzip2 fixture ' * 80, 4, None),
                      ('opaque.bin', b'Own undecoded bytes', 99, None)]
    base = 6 + sum(len(name.encode('cp932')) + 14 for name, *_ in files) + 9
    metadata, payload = bytearray(struct.pack('>HI', len(files), base)), bytearray()
    for name, plain, method, encoded in files:
        if encoded is None:
            encoded = struct.pack('>I', len(plain)) + bz2.compress(plain, compresslevel=1) if method == 4 else plain
        metadata += name.encode('cp932') + b'\0' + bytes([method])
        metadata += struct.pack('>III', len(payload), len(encoded), len(plain))
        payload += encoded
    return bytes(metadata) + b'OwnPad123' + bytes(payload) + b'Own opaque trailer'


class BoundedInput(BytesIO):
    def __init__(self, raw, metadata_end=None):
        super().__init__(raw)
        self.metadata_end = metadata_end

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('Unbounded NSA input read')
        if self.metadata_end is not None and self.tell() + size > self.metadata_end:
            raise AssertionError('Inspection read NBZ payload')
        return super().read(size)


class BoundedOutput(BytesIO):
    def write(self, raw):
        if len(raw) > CHUNK:
            raise AssertionError('Unbounded NSA output write')
        return super().write(raw)


class NSANBZTests(unittest.TestCase):
    def setUp(self):
        self.codec = NSANBZArchiveCodec()

    def inspect(self, raw):
        source = BoundedInput(raw)
        return source, self.codec.inspect(source, CONFIG)

    def read(self, source, index, key):
        output = BoundedOutput()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuild(self, source, index, values):
        output = BoundedOutput()
        self.codec.rebuild(source, index, {key: BoundedInput(raw) for key, raw in values.items()}, output, CONFIG)
        return output.getvalue()

    def test_explicit_distinct_codec_and_metadata_only_keep_old_raw_semantics(self):
        raw = fixture()
        base = struct.unpack_from('>I', raw, 2)[0]
        index = self.codec.inspect(BoundedInput(raw, base), CONFIG)
        self.assertEqual([member.name for member in index.members], ['raw.bin', 'nbz.bin', 'opaque.bin'])
        source = BoundedInput(raw)
        self.assertEqual(self.read(source, index, 'member-000001'), b'Own bzip2 fixture ' * 80)
        old = NSAArchiveCodec()
        old_index = old.inspect(source, {'variant': VARIANT})
        with self.assertRaises(GameAssetError):
            old.read_member(source, old_index, 'member-000001', BytesIO(), {'variant': VARIANT})
        self.assertEqual(self.read(source, index, 'member-000000'), b'Own raw fixture')
        for config in ({}, {'variant': VARIANT}, {'variant': NBZ_VARIANT, 'key_table': []}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), config)

    def test_empty_and_unicode_named_plain_nbz_streams(self):
        for plain in (b'', b'Owned bytes', b'Own regular content ' * 1000):
            source, index = self.inspect(fixture([('作品/own.nbz', plain, 4, None)]))
            self.assertEqual(self.read(source, index, index.members[0].key), plain)

    def test_noop_and_identical_plaintext_preserve_exact_stored_stream(self):
        raw = fixture()
        source, index = self.inspect(raw)
        for values in ({}, {'member-000001': b'Own bzip2 fixture ' * 80}, {'member-000000': b'Own raw fixture'}):
            self.assertEqual(self.rebuild(source, index, values), raw)

    def test_forged_private_methods_and_positions_fail_before_output(self):
        source, index = self.inspect(fixture())
        for ordinal, changes in ((1, {'method': 0, 'raw_supported': True}),
                                 (1, {'offset': 0}), (1, {'fields_at': 2}),
                                 (1, {'method': 4.0}), (1, {'raw_supported': 0}),
                                 (2, {'method': 4}), (2, {'raw_supported': True})):
            original = index.members[ordinal]
            members = list(index.members)
            members[ordinal] = replace(original, state=replace(original.state, **changes))
            members = tuple(members)
            self.assertEqual(members, index.members)
            forged = replace(index, members=members, state=replace(index.state, members=members))
            for action in ('read', 'rebuild'):
                with self.subTest(ordinal=ordinal, changes=changes, action=action):
                    output = BoundedOutput()
                    with self.assertRaises(GameAssetError) as error:
                        if action == 'read':
                            self.codec.read_member(source, forged, original.key, output, CONFIG)
                        else:
                            self.codec.rebuild(source, forged, {original.key: BytesIO(b'Own new')}, output, CONFIG)
                    self.assertEqual(error.exception.code, 'index')
                    self.assertEqual(output.getvalue(), b'')

    def test_canonical_check_reenters_nbz_inspector_and_rejects_base_only_admission(self):
        class Observed(NSANBZArchiveCodec):
            inspections = 0

            def inspect(self, source, config):
                self.inspections += 1
                return super().inspect(source, config)

        codec = Observed()
        raw = fixture([('own.bin', b'Own valid NBZ', 4, None)])
        source = BoundedInput(raw)
        index = codec.inspect(source, CONFIG)
        output = BoundedOutput()
        codec.read_member(source, index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'Own valid NBZ')
        self.assertEqual(codec.inspections, 3)  # Admission and both source checks.
        # Base inspection alone has no NBZ minimum-stored-length rule. Even an
        # otherwise correctly bound base-created index must pass the subclass.
        source = BoundedInput(fixture([('own.bin', b'Own bytes', 4, b'bad')]))
        base_only = NSAArchiveCodec.inspect(codec, source, CONFIG)
        output = BoundedOutput()
        with self.assertRaises(GameAssetError) as error:
            codec.read_member(source, base_only, base_only.members[0].key, output, CONFIG)
        self.assertEqual(error.exception.code, 'compression_limit')
        self.assertEqual(output.getvalue(), b'')

    def test_source_metadata_change_keeps_conflict_diagnostic(self):
        source, index = self.inspect(fixture())
        source.seek(6)
        source.write(b'X')
        output = BoundedOutput()
        with self.assertRaises(GameAssetError) as error:
            self.codec.rebuild(source, index, {}, output, CONFIG)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_changed_nbz_appends_prefix_and_bzip2_only_patching_selected_numeric_fields(self):
        raw = fixture()
        source, index = self.inspect(raw)
        value = b'Own changed NBZ bytes with another length' * 55
        changed = index.members[1]
        result = self.rebuild(source, index, {changed.key: value})
        fields = changed.state.fields_at
        self.assertEqual(result[:fields], raw[:fields])
        self.assertEqual(result[fields + 12:len(raw)], raw[fields + 12:])
        self.assertEqual(result[len(raw):len(raw) + 4], struct.pack('>I', len(value)))
        again, updated = self.inspect(result)
        self.assertEqual(updated.members[1].state.method, 4)
        self.assertEqual(self.read(again, updated, changed.key), value)
        self.assertEqual(updated.members[2].state, index.members[2].state)
        self.assertEqual(self.rebuild(again, updated, {}), result)

    def test_changed_raw_preserves_unselected_nbz_and_unknown_records(self):
        raw = fixture()
        source, index = self.inspect(raw)
        result = self.rebuild(source, index, {index.members[0].key: b'Own changed raw payload'})
        nbz = index.members[1].state
        self.assertEqual(result[nbz.offset:nbz.offset + nbz.stored], raw[nbz.offset:nbz.offset + nbz.stored])
        self.assertEqual(result[index.members[1].state.fields_at:len(raw)], raw[index.members[1].state.fields_at:])
        with self.assertRaises(GameAssetError):
            self.read(source, index, index.members[2].key)
        with self.assertRaises(GameAssetError):
            self.rebuild(source, index, {index.members[2].key: b'Own forbidden edit'})

    def test_empty_and_multiple_replacements_keep_keys_and_mapping_order_independence(self):
        source, index = self.inspect(fixture())
        values = {'member-000001': b'', 'member-000000': b'Own new raw'}
        forward = self.rebuild(source, index, values)
        self.assertEqual(self.rebuild(source, index, dict(reversed(list(values.items())))), forward)
        again, updated = self.inspect(forward)
        self.assertEqual([member.key for member in updated.members], [member.key for member in index.members])
        self.assertEqual(self.read(again, updated, 'member-000001'), b'')
        self.assertEqual(self.read(again, updated, 'member-000000'), b'Own new raw')

    def test_prefix_mismatch_checksum_corruption_truncation_and_trailing_are_rejected(self):
        plain = b'Own CRC and stream boundary fixture' * 100
        correct = bz2.compress(plain)
        corrupt = bytearray(correct)
        corrupt[10] ^= 1  # First block CRC, after BZhN and the six-byte block marker.
        for stream in (bytes(corrupt), correct[:-1], correct + b'Own trailing bytes', correct + correct,
                       zlib.compress(plain)):
            source, index = self.inspect(fixture([('own.bin', plain, 4, struct.pack('>I', len(plain)) + stream)]))
            with self.subTest(stream_bytes=len(stream)), self.assertRaises(GameAssetError):
                self.read(source, index, index.members[0].key)
        source, index = self.inspect(fixture([('own.bin', plain, 4, struct.pack('>I', len(plain) + 1) + correct)]))
        with self.assertRaises(GameAssetError):
            self.read(source, index, index.members[0].key)

    def test_declared_output_shorter_longer_and_expansion_ratio_are_bounded(self):
        plain = b'Own declared-size bytes' * 100
        for delta in (-1, 1):
            raw = bytearray(fixture([('own.bin', plain, 4, None)]))
            source, index = self.inspect(raw)
            record = index.members[0].state
            expected = len(plain) + delta
            struct.pack_into('>I', raw, record.fields_at + 8, expected)
            struct.pack_into('>I', raw, record.offset, expected)
            source, index = self.inspect(raw)
            output = BoundedOutput()
            with self.assertRaises(GameAssetError):
                self.codec.read_member(source, index, index.members[0].key, output, CONFIG)
            self.assertLessEqual(len(output.getvalue()), expected)
        raw = bytearray(fixture([('own.bin', plain, 4, None)]))
        source, index = self.inspect(raw)
        record = index.members[0].state
        struct.pack_into('>I', raw, record.fields_at + 8, (record.stored - 4) * MAX_RATIO + 1)
        with self.assertRaises(GameAssetError):
            self.inspect(raw)
        output = BoundedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {index.members[0].key: BytesIO(b'Z' * 2**21)}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_standard_bzip2_run_length_ratio_has_its_own_finite_budget(self):
        plain = b'Z' * (512 * 1024)  # Owned synthetic run, not an image/asset fixture.
        raw = fixture([('own.bin', plain, 4, None)])
        source, index = self.inspect(raw)
        record = index.members[0].state
        self.assertGreater(len(plain) / (record.stored - 4), 1000)
        self.assertLessEqual(len(plain) / (record.stored - 4), MAX_RATIO)
        self.assertEqual(self.read(source, index, index.members[0].key), plain)

    def test_bounded_streaming_with_partial_reads_and_cancellation(self):
        plain = random.Random(406551).randbytes(CHUNK * 5 + 123)
        raw = fixture([('own.bin', plain, 4, None)])
        source, index = self.inspect(raw)
        class PartialInput(BoundedInput):
            def read(self, size=-1):
                return super().read(min(size, 317))
        self.assertEqual(self.read(PartialInput(raw), index, index.members[0].key), plain)
        result = self.rebuild(source, index, {index.members[0].key: plain + b'Own suffix'})
        again, updated = self.inspect(result)
        self.assertEqual(self.read(again, updated, index.members[0].key), plain + b'Own suffix')
        cancelled = [False]
        base = index.state.base
        self.codec.cancellation = Cancellation(lambda: cancelled[0])
        class StopAtPayload(BoundedInput):
            def read(self, size=-1):
                value = super().read(size)
                if self.tell() > base + 4:
                    cancelled[0] = True
                return value
        output = BoundedOutput()
        with self.assertRaises(PluginError):
            self.codec.read_member(StopAtPayload(raw), index, index.members[0].key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_implicit_codecs_limits_and_replacement_mutation_fail(self):
        for name in ('own.spb', 'own.nbz'):
            source, index = self.inspect(fixture([(name, b'Own opaque implicit bytes', 0, None)]))
            with self.subTest(name=name), self.assertRaises(GameAssetError):
                self.read(source, index, index.members[0].key)
        source, index = self.inspect(fixture())
        output = BoundedOutput()
        with patch('plugins.vn_ponscripter.nbz_archive.MAX_MEMBER', 8), self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'member-000001': BytesIO(b'Own replacement')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        class Mutating(BytesIO):
            starts = 0
            def read(self, size=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        self.write(b'Other synthetic replacement')
                        self.seek(0)
                return super().read(size)
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'member-000001': Mutating(b'First synthetic replacement')}, output, CONFIG)


if __name__ == '__main__':
    unittest.main()
