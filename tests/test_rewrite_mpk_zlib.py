"""Owned MPK2/zlib fixtures; no native asset, key, charset or script bytes."""
from dataclasses import replace
from io import BytesIO
import random
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_mages_container.archive import (MpkArchiveCodec, VARIANT, HEADER_SIZE, ENTRY_SIZE,
                                                ALIGNMENT, CHUNK)
from plugins.vn_mages_container.zlib_archive import MpkZlibArchiveCodec, ZLIB_VARIANT, MAX_RATIO
from scriptneko.sdk import Cancellation, GameAssetError, PluginError

CONFIG = {'variant': ZLIB_VARIANT}


def fixture(files=None):
    # identity, owned ASCII name, plaintext, marker, optional stored-byte override
    files = files or [(9, 'raw.bin', b'Own raw payload', 0, None),
                      (4, 'zlib.bin', b'Own compressed payload ' * 50, 1, None)]
    raw = bytearray(HEADER_SIZE + len(files) * ENTRY_SIZE)
    struct.pack_into('<4sHHI', raw, 0, b'MPK\0', 0, 2, len(files))
    raw[12:HEADER_SIZE] = b'O' * (HEADER_SIZE - 12)
    for slot, (identity, name, plain, flag, stored) in enumerate(files):
        if stored is None:
            stored = zlib.compress(plain, level=9) if flag else plain
        raw += b'P' * ((-len(raw)) % ALIGNMENT)
        offset = len(raw)
        raw += stored
        record = HEADER_SIZE + slot * ENTRY_SIZE
        struct.pack_into('<IIQQQ', raw, record, flag, identity, offset, len(stored), len(plain))
        field = name.encode('ascii') + b'\0'
        raw[record + 32:record + ENTRY_SIZE] = field + b'N' * (224 - len(field))
    return bytes(raw) + b'Own opaque trailer'


class BoundedInput(BytesIO):
    def __init__(self, raw, metadata_end=None):
        super().__init__(raw)
        self.metadata_end = metadata_end

    def read(self, size=-1):
        if not 0 <= size <= CHUNK:
            raise AssertionError('Unbounded input read')
        if self.metadata_end is not None and self.tell() + size > self.metadata_end:
            raise AssertionError('Inspection read payload bytes')
        return super().read(size)


class BoundedOutput(BytesIO):
    def write(self, value):
        if len(value) > CHUNK:
            raise AssertionError('Unbounded output write')
        return super().write(value)


class MpkZlibTests(unittest.TestCase):
    def setUp(self):
        self.codec = MpkZlibArchiveCodec()

    def inspect(self, raw):
        source = BoundedInput(raw)
        return source, self.codec.inspect(source, CONFIG)

    def read(self, source, index, key):
        output = BoundedOutput()
        self.codec.read_member(source, index, key, output, CONFIG)
        return output.getvalue()

    def rebuild(self, source, index, replacements):
        output = BoundedOutput()
        self.codec.rebuild(source, index, {key: BoundedInput(value) for key, value in replacements.items()}, output, CONFIG)
        return output.getvalue()

    def test_derived_compression_and_slots_cannot_override_source_metadata(self):
        source, index = self.inspect(fixture([(9, 'bad-zlib.bin', b'ABCDEFGH', 1, b'ABCDEFGH')]))
        original = index.state.entries[0]
        # The source's flag1 stream fails zlib validation. Overriding the
        # derived flag with zero formerly exposed the same bytes as plain.
        with self.assertRaises(GameAssetError):
            self.read(source, index, original.key)
        by_key = {original.key: replace(original, compression=0)}
        forged = replace(index, state=replace(index.state, by_key=by_key))
        output = BoundedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.read_member(source, forged, original.key, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        source, index = self.inspect(fixture())
        first, second = index.state.entries
        forged = replace(index, state=replace(index.state,
            entries=(replace(first, slot=second.slot), second)))
        output = BoundedOutput()
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, forged, {first.key: BytesIO(b'changed')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_separate_explicit_codec_keeps_raw_semantics_and_metadata_only_inspection(self):
        raw = fixture()
        source = BoundedInput(raw, HEADER_SIZE + 2 * ENTRY_SIZE)
        index = self.codec.inspect(source, CONFIG)
        self.assertEqual([(member.key, member.name) for member in index.members], [('9', 'raw.bin'), ('4', 'zlib.bin')])
        self.codec._snapshot(source, index, CONFIG)
        with self.assertRaises(GameAssetError):
            MpkArchiveCodec().inspect(BytesIO(raw), {'variant': VARIANT})
        for config in ({}, {'variant': VARIANT}, {'variant': ZLIB_VARIANT, 'key': 'excluded'}):
            with self.subTest(config=config), self.assertRaises(GameAssetError):
                self.codec.inspect(BytesIO(raw), config)
        source = BoundedInput(raw)
        self.assertEqual(self.read(source, index, '4'), b'Own compressed payload ' * 50)
        with self.assertRaises(GameAssetError):
            MpkArchiveCodec().read_member(source, index, '9', BytesIO(), {'variant': VARIANT})

    def test_valid_wrapped_zlib_and_empty_stream_read_exactly(self):
        for value in (b'', b'own', b'Own generated bytes ' * 1000):
            source, index = self.inspect(fixture([(2, 'own.bin', value, 1, None)]))
            self.assertEqual(self.read(source, index, '2'), value)

    def test_noop_and_same_plaintext_keep_original_compressed_bytes(self):
        raw = fixture()
        source, index = self.inspect(raw)
        for replacements in ({}, {'4': b'Own compressed payload ' * 50}, {'9': b'Own raw payload'}):
            self.assertEqual(self.rebuild(source, index, replacements), raw)

    def test_changed_zlib_is_appended_without_touching_names_flags_or_other_bytes(self):
        raw = fixture()
        source, index = self.inspect(raw)
        value = b'Own changed compressed member with different bytes and length' * 25
        result = self.rebuild(source, index, {'4': value})
        fields_at = HEADER_SIZE + ENTRY_SIZE + 8
        self.assertEqual(result[:fields_at], raw[:fields_at])
        self.assertEqual(result[fields_at + 24:len(raw)], raw[fields_at + 24:])
        again, updated = self.inspect(result)
        entry = updated.state.by_key['4']
        self.assertEqual(entry.compression, 1)
        self.assertEqual(entry.offset % ALIGNMENT, 0)
        self.assertEqual(self.read(again, updated, '4'), value)
        self.assertEqual(self.read(again, updated, '9'), b'Own raw payload')
        self.assertEqual(self.rebuild(again, updated, {}), result)

    def test_changed_raw_member_preserves_unselected_zlib_stream_verbatim(self):
        raw = fixture()
        source, index = self.inspect(raw)
        old = index.state.by_key['4']
        result = self.rebuild(source, index, {'9': b'Own changed raw member'})
        self.assertEqual(result[old.offset:old.offset + old.stored], raw[old.offset:old.offset + old.stored])
        again, updated = self.inspect(result)
        self.assertEqual(updated.state.by_key['4'], old)
        self.assertEqual(self.read(again, updated, '9'), b'Own changed raw member')

    def test_empty_and_very_compressible_edits_reopen_within_ratio_budget(self):
        source, index = self.inspect(fixture())
        for value in (b'', b'Z' * (2 * 1024**2)):
            result = self.rebuild(source, index, {'4': value})
            again, updated = self.inspect(result)
            entry = updated.state.by_key['4']
            self.assertLessEqual(entry.size, entry.stored * MAX_RATIO)
            self.assertEqual(self.read(again, updated, '4'), value)
            if value:
                self.assertGreaterEqual(entry.stored, len(value))  # Stored DEFLATE fallback, still zlib framing.

    def test_checksum_truncation_and_trailing_or_concatenated_streams_fail(self):
        plain = b'Own checksum and stream boundary fixture' * 100
        correct = zlib.compress(plain)
        damaged = bytearray(correct)
        damaged[-1] ^= 1
        for stored in (bytes(damaged), correct[:-1], correct + b'owned trailing bytes', correct + correct):
            with self.subTest(stored_bytes=len(stored)):
                source, index = self.inspect(fixture([(1, 'own.bin', plain, 1, stored)]))
                with self.assertRaises(GameAssetError):
                    self.read(source, index, '1')

    def test_raw_deflate_gzip_dictionary_and_non_zlib_data_are_rejected(self):
        plain = b'Own framing fixture ' * 100
        raw = zlib.compressobj(wbits=-15)
        gzip = zlib.compressobj(wbits=31)
        dictionary = zlib.compressobj(zdict=b'Own dictionary fixture')
        streams = [raw.compress(plain) + raw.flush(), gzip.compress(plain) + gzip.flush(),
                   dictionary.compress(plain) + dictionary.flush(), b'Own non-zlib stream']
        for stored in streams:
            with self.subTest(header=stored[:2]):
                source, index = self.inspect(fixture([(1, 'own.bin', plain, 1, stored)]))
                with self.assertRaises(GameAssetError):
                    self.read(source, index, '1')

    def test_declared_output_underflow_overflow_ratio_and_unknown_marker_fail(self):
        raw = fixture([(1, 'own.bin', b'Own decoded size fixture' * 100, 1, None)])
        for delta in (-1, 1):
            altered = bytearray(raw)
            expected = struct.unpack_from('<Q', altered, HEADER_SIZE + 24)[0]
            struct.pack_into('<Q', altered, HEADER_SIZE + 24, expected + delta)
            source, index = self.inspect(altered)
            output = BoundedOutput()
            with self.assertRaises(GameAssetError):
                self.codec.read_member(source, index, '1', output, CONFIG)
            self.assertLessEqual(len(output.getvalue()), expected + delta)
        altered = bytearray(raw)
        stored = struct.unpack_from('<Q', altered, HEADER_SIZE + 16)[0]
        struct.pack_into('<Q', altered, HEADER_SIZE + 24, stored * MAX_RATIO + 1)
        with self.assertRaises(GameAssetError):
            self.inspect(altered)
        struct.pack_into('<I', altered, HEADER_SIZE, 2)
        with self.assertRaises(GameAssetError):
            self.inspect(altered)

    def test_large_inputs_stream_in_bounded_blocks_and_cancel_before_output(self):
        plain = random.Random(51092).randbytes(CHUNK * 4 + 17)
        raw = fixture([(1, 'own.bin', plain, 1, None)])
        source, index = self.inspect(raw)
        self.assertEqual(self.read(source, index, '1'), plain)
        result = self.rebuild(source, index, {'1': plain + b'Own suffix'})
        again, updated = self.inspect(result)
        self.assertEqual(self.read(again, updated, '1'), plain + b'Own suffix')
        cancelled = [False]
        self.codec.cancellation = Cancellation(lambda: cancelled[0])
        class CancelAtPayload(BoundedInput):
            def read(self, size=-1):
                value = super().read(size)
                if self.tell() > ALIGNMENT:
                    cancelled[0] = True
                return value
        output = BoundedOutput()
        with self.assertRaises(PluginError):
            self.codec.read_member(CancelAtPayload(raw), index, '1', output, CONFIG)
        self.assertEqual(output.getvalue(), b'')

    def test_planning_limits_and_mutated_replacement_are_detected(self):
        source, index = self.inspect(fixture())
        output = BoundedOutput()
        with patch('plugins.vn_mages_container.zlib_archive.MAX_MEMBER', 8), self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'4': BytesIO(b'Own long replacement')}, output, CONFIG)
        self.assertEqual(output.getvalue(), b'')
        class ChangeOnSecondPass(BytesIO):
            starts = 0
            def read(self, size=-1):
                if self.tell() == 0:
                    self.starts += 1
                    if self.starts == 2:
                        self.write(b'Other edited payload')
                        self.seek(0)
                return super().read(size)
        replacement = ChangeOnSecondPass(b'First edited payload')
        with self.assertRaises(GameAssetError):
            self.codec.rebuild(source, index, {'4': replacement}, output, CONFIG)


if __name__ == '__main__':
    unittest.main()
