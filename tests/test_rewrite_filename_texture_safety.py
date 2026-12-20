# SPDX-License-Identifier: GPL-3.0-only
"""Independent owned Texture compression and atomic retained-budget checks."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import struct
import unittest
from unittest.mock import patch

from plugins.vn_filename_texture.texture import TextureImageCodec, CONFIG
from test_rewrite_filename_texture import fixture


class TextureSafetyTests(unittest.TestCase):
    def test_nonzero_overlapping_lz77_uses_independent_expected_bytes(self):
        native = b'LZ77' + struct.pack('<III', 12, 0xabcdef01, 17) + b'\x10ABC\x03\x06'
        codec = TextureImageCodec()
        self.assertEqual(codec.lz77(native, 12), b'ABCABCABCABC')
        image = codec.decode(fixture(width=3, payload=native), CONFIG)
        bgra = b'ABCABCABCABC'
        expected = b''.join(bytes((bgra[p + 2], bgra[p + 1], bgra[p], bgra[p + 3])) for p in range(0, 12, 4))
        self.assertEqual(image.state.rgba, expected)

    def test_concurrent_cache_insertions_obey_one_entry_payload_budget(self):
        import plugins.vn_filename_texture.texture as module
        raws = [fixture(pixels=bytes((n, n + 1, n + 2, 255)) * 2) for n in range(4)]
        codec = TextureImageCodec()
        first = codec.native(raws[0])
        budget = len(raws[0]) + len(first.rgba) + len(first.metadata) + 512
        codec = TextureImageCodec()
        barrier = Barrier(4)

        def run(raw):
            barrier.wait(timeout=10)
            for _ in range(4):
                result = codec.native(raw)
                self.assertEqual(result.raw, raw)

        with patch.object(module, 'MAX_CACHE_BYTES', budget), ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, raws))
            self.assertLessEqual(codec._cache_bytes, budget)
            self.assertLessEqual(len(codec._cache), 1)
            self.assertEqual(codec._cache_bytes, sum(value[0] for value in codec._cache.values()))


if __name__ == '__main__':
    unittest.main()
