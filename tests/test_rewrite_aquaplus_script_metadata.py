"""Owned synthetic metadata probes; no proprietary code or game content."""
from io import BytesIO
import struct
import unittest

from plugins.vn_aquaplus_container.script_metadata import MAX_MEMBER, ScriptEnvelopeProbe
from scriptneko.sdk import GameAssetError


class PrefixOnlyIO(BytesIO):
    def __init__(self, value):
        super().__init__(value)
        self.reads = []

    def read(self, size=-1):
        if not 0 <= size <= 4:
            raise AssertionError('Metadata probe attempted a body read')
        self.reads.append((self.tell(), size))
        return super().read(size)


class ScriptMetadataTests(unittest.TestCase):
    def test_magic_is_only_an_envelope_candidate_for_both_byte_orders(self):
        for magic, order in ((b'STSC', 'little'), (b'CSTS', 'big')):
            source = PrefixOnlyIO(magic + b'OWN invalid body, not bytecode')
            result = ScriptEnvelopeProbe().inspect(source).metadata_summary()
            self.assertEqual(result['signature'], 'STSC-envelope-candidate')
            self.assertEqual(result['byte_order'], order)
            self.assertFalse(result['dialogue_qualified'])
            self.assertFalse(result['write_supported'])
            self.assertEqual(result['strings_decoded'], 0)
            self.assertEqual(source.reads, [(0, 4)])

    def test_dbd_count_lookalike_and_printable_bytes_are_not_classified(self):
        for raw in (struct.pack('<I', 3) + b'Own label\0Own words\0',
                    b'Own all plain text', struct.pack('>I', 3) + bytes(30)):
            summary = ScriptEnvelopeProbe().inspect(PrefixOnlyIO(raw)).metadata_summary()
            self.assertEqual(summary['signature'], 'unqualified')
            self.assertIsNone(summary['byte_order'])
            self.assertNotIn('strings', summary)
            self.assertNotIn('count', summary)

    def test_explicit_archive_span_never_reads_adjacent_members(self):
        source = PrefixOnlyIO(b'OTHER-MEMBER' + b'STSC' + b'OWN-body' + b'AFTER')
        source.seek(2)
        result = ScriptEnvelopeProbe().inspect(source, offset=12, length=12)
        self.assertEqual(result.member_bytes, 12)
        self.assertEqual(source.reads, [(12, 4)])
        self.assertEqual(source.tell(), 2)

    def test_short_and_empty_spans_are_unqualified_and_bounded(self):
        for length in range(4):
            source = PrefixOnlyIO(b'STSC' + b'OWN')
            result = ScriptEnvelopeProbe().inspect(source, offset=0, length=length)
            self.assertEqual(result.signature, 'unqualified')
            self.assertEqual(result.prefix_bytes_read, length)
            self.assertEqual(source.reads, [(0, length)])
        self.assertEqual(ScriptEnvelopeProbe().inspect(BytesIO()).member_bytes, 0)

    def test_invalid_spans_refuse_before_reading_and_restore_cursor(self):
        for offset, length in ((-1, 0), (True, 0), (0, False), (0, -1),
                               (0, 10), (5, 0), (0.0, 1), (0, '4')):
            source = PrefixOnlyIO(b'OWN!')
            source.seek(2)
            with self.subTest(offset=offset, length=length), self.assertRaises(GameAssetError):
                ScriptEnvelopeProbe().inspect(source, offset=offset, length=length)
            self.assertEqual(source.reads, [])
            self.assertEqual(source.tell(), 2)

    def test_large_span_rejected_without_allocating_or_reading(self):
        class LargeSpan(PrefixOnlyIO):
            def tell(self):
                return MAX_MEMBER + 1 if super().tell() == 4 else super().tell()

        source = LargeSpan(b'OWN!')
        with self.assertRaises(GameAssetError) as caught:
            ScriptEnvelopeProbe().inspect(source)
        self.assertEqual(caught.exception.code, 'limit')
        self.assertEqual(source.reads, [])
        self.assertEqual(source.tell(), 0)

    def test_cancellation_before_read_and_after_read_restores_cursor(self):
        class Cancel:
            def __init__(self, when):
                self.calls = 0
                self.when = when

            def check(self):
                self.calls += 1
                if self.calls == self.when:
                    raise GameAssetError('cancelled', 'Owned test cancellation')

        for when, reads in ((1, []), (2, []), (3, [(1, 4)])):
            source = PrefixOnlyIO(b'?STSCOWN')
            source.seek(2)
            with self.assertRaises(GameAssetError) as caught:
                ScriptEnvelopeProbe(Cancel(when)).inspect(source, offset=1, length=7)
            self.assertEqual(caught.exception.code, 'cancelled')
            self.assertEqual(source.reads, reads)
            self.assertEqual(source.tell(), 2)

    def test_nonbinary_short_or_unseekable_sources_fail_without_body_fallback(self):
        class Broken(PrefixOnlyIO):
            def read(self, size=-1):
                return b''

        class Text(PrefixOnlyIO):
            def read(self, size=-1):
                return 'STSC'

        for source in (Broken(b'OWN!'), Text(b'OWN!'), object()):
            with self.assertRaises(GameAssetError):
                ScriptEnvelopeProbe().inspect(source)

    def test_summary_contains_no_raw_header_or_body(self):
        source = PrefixOnlyIO(b'OWN-prefix-and-own-text')
        result = ScriptEnvelopeProbe().inspect(source).metadata_summary()
        self.assertEqual(set(result), {'member_bytes', 'prefix_bytes_read', 'prefix_sha256',
                                      'signature', 'byte_order', 'dialogue_qualified',
                                      'write_supported', 'strings_decoded'})
        self.assertEqual(len(result['prefix_sha256']), 64)
        self.assertTrue(all(not isinstance(value, bytes) for value in result.values()))


if __name__ == '__main__':
    unittest.main()
