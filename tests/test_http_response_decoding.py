"""Actual requests streaming must reject oversized chunk lines and finish Deflate."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


class HttpResponseDecodingTests(unittest.TestCase):
    def probe(self, case):
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('http_decoding_fixture.py')), case],
                                capture_output=True, text=True, encoding='utf-8', timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        decoded = json.loads(result.stdout)
        self.assertTrue(decoded['port_released'])
        return decoded

    def test_oversized_chunk_line_is_rejected_without_buffering_full_payload(self):
        result = self.probe('invalid-chunk')
        self.assertFalse(result['returned'])
        self.assertEqual(result['error'], 'ChunkedEncodingError')
        self.assertTrue(all(size < 1024 * 1024 for size in result['invalid_line_bytes']))

    def test_trailing_deflate_finishes_and_preserves_decoded_body(self):
        result = self.probe('trailing-deflate')
        self.assertTrue(result['returned'])
        self.assertTrue(result['correct'])
        self.assertEqual(result['bytes'], 512 * 1024)

    def test_valid_chunked_plain_gzip_and_deflate_roundtrip(self):
        for case in ('plain', 'gzip', 'deflate'):
            with self.subTest(case=case):
                result = self.probe(case)
                self.assertTrue(result['returned'])
                self.assertTrue(result['correct'])
