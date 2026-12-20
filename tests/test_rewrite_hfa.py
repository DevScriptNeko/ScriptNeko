"""Synthetic HFA records and public host contracts, no game fixtures."""
from io import BytesIO
import struct
import unittest

from plugins.vn_hunex.archive import CHUNK, HunexHfaCodec, MAGIC, VARIANT
from plugins.vn_hunex.plugin import setup
from scriptneko.sdk import Cancellation, GameAssetError, PluginContext, PluginError
from scriptneko.sdk.testing import exercise

CONFIG = {'variant': VARIANT, 'name_encoding': 'utf-8'}


def fixture(entries=None):
    entries = entries if entries is not None else [('own.bin', b'owned bytes'), ('second.bin', b'second')]
    metadata, body = bytearray(), bytearray(b'GAP')
    for number, (name, raw) in enumerate(entries):
        encoded = name.encode()
        metadata += encoded + b'\0' + bytes([number + 2]) * (95 - len(encoded))
        metadata += struct.pack('<II', len(body), len(raw)) + bytes([number + 13]) * 24
        body += raw + b'PAD'
    return MAGIC + struct.pack('<I', len(entries)) + metadata + body + b'TRAIL'


class HfaTests(unittest.TestCase):
    def test_nonempty_or_positioned_outputs_are_refused_without_modifying_bytes(self):
        codec, raw = HunexHfaCodec(), fixture()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        for operation in ('read', 'rebuild'):
            for value, position in ((b'Existing suffix longer than expected', 0), (b'Owned', 3), (b'', 4)):
                output = BytesIO(value)
                output.seek(position)
                with self.subTest(operation=operation, value=value, position=position), self.assertRaises(GameAssetError):
                    if operation == 'read':
                        codec.read_member(source, index, index.members[0].key, output, CONFIG)
                    else:
                        codec.rebuild(source, index, {}, output, CONFIG)
                self.assertEqual(output.getvalue(), value)

    def test_replacement_content_or_size_mutation_is_a_conflict(self):
        codec, raw = HunexHfaCodec(), fixture()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        class ChangedRead(BytesIO):
            reads = 0
            def read(self, count=-1):
                self.reads += 1
                data = super().read(count)
                return b'X' * len(data) if self.reads > 1 else data
        output = BytesIO()
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(source, index, {index.members[0].key: ChangedRead(b'Owned changed payload')}, output, CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        class GrowOnExport(BytesIO):
            reads = 0
            def read(self, count=-1):
                self.reads += 1
                data = super().read(count)
                if self.reads > 1:
                    position = self.tell()
                    self.seek(0, 2)
                    self.write(b'growth')
                    self.seek(position)
                return data
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(source, index, {index.members[0].key: GrowOnExport(b'Owned changed payload')}, BytesIO(), CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        class GrowingRead(BytesIO):
            def read(self, count=-1):
                data = super().read(count)
                position = self.tell()
                self.seek(0, 2)
                self.write(b'growth')
                self.seek(position)
                return data
        output = BytesIO()
        with self.assertRaises(GameAssetError) as raised:
            codec.rebuild(source, index, {index.members[0].key: GrowingRead(b'Owned changed payload')}, output, CONFIG)
        self.assertEqual(raised.exception.code, 'conflict')
        self.assertEqual(output.getvalue(), b'')

    def test_bad_length_and_nonbinary_or_oversized_reads_are_controlled_errors(self):
        codec, raw = HunexHfaCodec(), fixture()
        class BoolLength(BytesIO):
            def tell(self):
                return False
        class NonbinaryRead(BytesIO):
            def read(self, count=-1):
                return bytearray(super().read(count))
        class OversizedRead(BytesIO):
            def read(self, count=-1):
                return b'X' * (count + 1)
        for source in (object(), BoolLength(raw), NonbinaryRead(raw), OversizedRead(raw)):
            with self.subTest(source=type(source).__name__), self.assertRaises(GameAssetError):
                codec.inspect(source, CONFIG)

    def test_registration_and_public_harness_changed_empty_unicode_and_noop(self):
        context = PluginContext('vn_hunex')
        setup(context)
        self.assertEqual(set(context.archive_codecs), {'vn_hunex:hfa'})
        self.assertFalse(context.game_profiles)
        raw = fixture([('場所.bin', b'first'), ('keep.bin', b'second')])
        for replacement in (b'', b'x', b'own longer bytes' * 10000):
            result = exercise(context, archives=[('vn_hunex:hfa', raw, CONFIG,
                {'member-000000': replacement})])[0]
            self.assertEqual(result[16 + 128 * 2:len(raw)], raw[16 + 128 * 2:])
            self.assertEqual(result[16:16 + 96], raw[16:16 + 96])
            self.assertEqual(result[16 + 104:16 + 128 * 2], raw[16 + 104:16 + 128 * 2])

    def test_metadata_inspection_does_not_read_payload_and_reads_are_bounded(self):
        raw = fixture()
        class IndexOnly(BytesIO):
            def read(self, count=-1):
                assert 0 <= count <= CHUNK
                assert self.tell() + count <= 16 + 256
                return super().read(min(count, 33))
        index = HunexHfaCodec().inspect(IndexOnly(raw), CONFIG)
        self.assertEqual([m.name for m in index.members], ['own.bin', 'second.bin'])
        self.assertEqual([m.size for m in index.members], [11, 6])

    def test_opaque_members_are_not_decoded_or_claimed_as_dialogue(self):
        raw = fixture([('test.ctd', b'own opaque transformed input'), ('test.mzp', b'opaque pixels')])
        codec = HunexHfaCodec()
        source = BytesIO(raw)
        index = codec.inspect(source, CONFIG)
        output = BytesIO()
        codec.read_member(source, index, 'member-000000', output, CONFIG)
        self.assertEqual(output.getvalue(), b'own opaque transformed input')

    def test_same_bytes_with_short_reads_are_true_noop_and_order_is_deterministic(self):
        class Short(BytesIO):
            def read(self, count=-1):
                assert 0 <= count <= CHUNK
                return super().read(min(count, 7))
        raw = fixture([('large.bin', b'x' * 3000), ('other.bin', b'keep')])
        codec, source, result = HunexHfaCodec(), Short(raw), BytesIO()
        index = codec.inspect(source, CONFIG)
        codec.rebuild(source, index, {'member-000000': Short(b'x' * 3000)}, result, CONFIG)
        self.assertEqual(result.getvalue(), raw)
        outputs = []
        changes = [('member-000000', b'first change'), ('member-000001', b'second change')]
        for values in (changes, list(reversed(changes))):
            result = BytesIO()
            codec.rebuild(source, index, {k: BytesIO(v) for k, v in values}, result, CONFIG)
            outputs.append(result.getvalue())
        self.assertEqual(outputs[0], outputs[1])

    def test_bad_variant_names_duplicates_overlap_and_bounds_are_refused(self):
        raw = fixture()
        overlap = bytearray(raw)
        overlap[16 + 128 + 96:16 + 128 + 104] = overlap[16 + 96:16 + 104]
        malformed = [b'', b'wrong header' + raw[12:], raw[:40], bytes(overlap),
            fixture([('../escape', b'x')]), fixture([('a', b'x'), ('A', b'y')])]
        oversized = bytearray(raw)
        struct.pack_into('<I', oversized, 16 + 100, 0xFFFFFFFF)
        malformed.append(bytes(oversized))
        for value in malformed:
            with self.subTest(length=len(value)), self.assertRaises(GameAssetError):
                HunexHfaCodec().inspect(BytesIO(value), CONFIG)
        for config in ({}, CONFIG | {'key': 1}, CONFIG | {'name_encoding': 'cp932'}):
            with self.assertRaises(GameAssetError):
                HunexHfaCodec().inspect(BytesIO(raw), config)

    def test_changed_snapshot_unknown_member_and_alias_outputs_are_refused(self):
        codec, source = HunexHfaCodec(), BytesIO(fixture())
        index = codec.inspect(source, CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {'unknown': BytesIO()}, BytesIO(), CONFIG)
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {}, source, CONFIG)
        source.seek(20)
        source.write(b'Z')
        with self.assertRaises(GameAssetError):
            codec.rebuild(source, index, {}, BytesIO(), CONFIG)

    def test_cancellation_and_nonzero_metadata_are_preserved(self):
        codec = HunexHfaCodec(Cancellation(lambda: True))
        with self.assertRaises(PluginError):
            codec.inspect(BytesIO(fixture()), CONFIG)
        codec = HunexHfaCodec()
        summary = codec.metadata_summary(BytesIO(fixture()), CONFIG)
        self.assertEqual(summary['opaque_trailer_records'], 2)
        self.assertFalse(summary['payload_read'])


if __name__ == '__main__':
    unittest.main()
