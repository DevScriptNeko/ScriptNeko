# SPDX-License-Identifier: GPL-3.0-only
from random import Random
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_unity_container.lz4_block import decode, _decode_python, literals
from scriptneko.sdk import GameAssetError


class Lz4AccelerationTests(TestCase):
    def outcome(self, codec, raw, expected, limit=1024**2):
        try:
            return ('bytes', codec(raw, expected, limit, lambda: None))
        except GameAssetError as error:
            return ('error', error.code)

    def test_real_optional_compressor_modes_match_independent_decoder(self):
        from lz4.block import compress
        rng = Random(391)
        for size in (1, 14, 255, 4096, 131072):
            for plain in (b'A' * size, (bytes(range(251)) * (size // 251 + 1))[:size], rng.randbytes(size)):
                for mode in ('default', 'high_compression'):
                    packed = compress(plain, store_size=False, mode=mode)
                    with self.subTest(size=size, mode=mode):
                        self.assertEqual(_decode_python(packed, size, 1024**2, lambda: None), plain)
                        self.assertEqual(decode(packed, size, 1024**2, lambda: None), plain)

    def test_mutated_blocks_retain_exact_acceptance_and_results(self):
        from lz4.block import compress
        rng = Random(781)
        seeds = [literals(b''), literals(b'owned'), compress(bytes(range(251)) * 20, store_size=False),
                 compress(b'abc' * 1000, store_size=False)]
        cases = [(b'', 0), (b'\x10', 1), (b'\x00\x00\x00', 4)]
        for packed, expected in zip(seeds, (0, 5, 5020, 3000), strict=True):
            for _ in range(160):
                raw = bytearray(packed)
                for _ in range(rng.randrange(1, 4)):
                    raw[rng.randrange(len(raw))] = rng.randrange(256)
                cases.append((bytes(raw), max(0, expected + rng.choice((-1, 0, 0, 1)))))
        for raw, expected in cases:
            with self.subTest(raw=raw[:8], size=expected):
                self.assertEqual(self.outcome(decode, raw, expected), self.outcome(_decode_python, raw, expected))

    def test_absent_optional_dependency_uses_original_implementation(self):
        plain = bytes(range(256)) * 4
        with patch.dict('sys.modules', {'lz4.block': None}):
            self.assertEqual(decode(literals(plain), len(plain), 4096, lambda: None), plain)

    def test_original_budget_type_and_cancellation_guards_remain(self):
        for raw, expected, limit in ((bytearray(b'\x00'), 0, 1), (b'\x00', True, 1),
                                     (b'\x00', 1025, 2048), (b'\x10a', 1, 0)):
            with self.subTest(expected=expected):
                self.assertEqual(self.outcome(decode, raw, expected, limit), self.outcome(_decode_python, raw, expected, limit))
        def cancel():
            raise RuntimeError('owned cancellation')
        with self.assertRaisesRegex(RuntimeError, 'owned cancellation'):
            decode(literals(b'abc'), 3, 4096, cancel)

    def test_native_output_must_match_declared_size(self):
        with patch('lz4.block.decompress', return_value=b'too long'):
            with self.assertRaises(GameAssetError):
                decode(literals(b'abc'), 3, 4096, lambda: None)
