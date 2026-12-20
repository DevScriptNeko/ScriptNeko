"""Owned incremental XXH64 vectors and block boundaries; no game/network."""
from array import array
import random
import unittest
from unittest.mock import patch

from plugins.vn_luca.checksum import XXH64, xxh64

MASK = (1 << 64) - 1


def owned_vector_buffer(size):
    # Numerical input-sequence facts from author cli/xsum_sanity_check.c
    # (per-file GPL-2.0-or-later, unlike the BSD2 library). No CLI implementation
    # is incorporated: this own loop generates the prescribed mathematical
    # sequence for comparison with public numerical reference vectors.
    value, result = 2654435761, bytearray()
    for _ in range(size):
        result.append(value >> 56)
        value = value * 11400714785074694797 & MASK
    return bytes(result)


class Xxh64Tests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))

    def test_official_seed_zero_short_and_striped_vectors(self):
        raw = owned_vector_buffer(222)
        for size, expected in ((0, 0xef46db3751d8e999), (1, 0xe934a84adb052768),
                               (4, 0x9136a0dca57457ee), (14, 0x8282dcc4994e35c8),
                               (222, 0xb641ae8cb691c174)):
            for step in (1, 2, 3, 4, 7, 8, 15, 16, 31, 32, 33, 64, 65536):
                with self.subTest(size=size, step=step):
                    hasher = XXH64()
                    for position in range(0, size, step):
                        hasher.update(raw[position:min(size, position + step)])
                        self.assertLess(len(hasher._tail), 32)
                    self.assertEqual(hasher.intdigest(), expected)
                    self.assertEqual(hasher.digest(), expected.to_bytes(8, 'big'))
                    self.assertEqual(hasher.hexdigest(), f'{expected:016x}')
                    self.assertEqual(xxh64(raw[:size]), expected)

    def test_all_splits_around_stripe_and_tail_boundaries(self):
        raw = owned_vector_buffer(513)
        for size in (0, 1, 3, 4, 7, 8, 9, 15, 16, 23, 24, 25, 31, 32, 33,
                     63, 64, 65, 95, 96, 97, 127, 128, 129, 255, 256, 257, 513):
            expected = xxh64(raw[:size])
            for split in range(size + 1):
                with self.subTest(size=size, split=split):
                    hasher = XXH64().update(raw[:split]).update(b'').update(raw[split:size])
                    self.assertEqual(hasher.intdigest(), expected)
                    self.assertLess(len(hasher._tail), 32)

    def test_digest_does_not_finalize_or_mutate_state_and_update_is_chainable(self):
        raw, hasher = owned_vector_buffer(1024), XXH64()
        for position in range(0, len(raw), 17):
            self.assertIs(hasher.update(raw[position:position + 17]), hasher)
            expected = xxh64(raw[:position + 17])
            self.assertEqual(hasher.intdigest(), expected)
            self.assertEqual(hasher.intdigest(), expected)
            self.assertEqual(hasher.digest(), expected.to_bytes(8, 'big'))
            self.assertEqual(hasher.hexdigest(), f'{expected:016x}')

    def test_input_buffers_are_consumed_and_not_retained(self):
        for length in (0, 1, 31, 32, 33, 64, 65):
            original = owned_vector_buffer(length)
            mutable = bytearray(original)
            hasher = XXH64().update(mutable)
            mutable[:] = b'Z' * length
            self.assertEqual(hasher.intdigest(), xxh64(original))
            self.assertEqual(XXH64().update(memoryview(original)).intdigest(), xxh64(original))
        words = array('I', [1, 2, 3, 4, 5, 6, 7, 8, 9])
        self.assertEqual(XXH64().update(memoryview(words)).intdigest(), xxh64(words.tobytes()))

    def test_invalid_buffers_do_not_change_state_or_accept_a_seed(self):
        hasher = XXH64().update(b'Owned prefix')
        before = hasher.intdigest()
        for invalid in ('text', None, [1, 2, 3], memoryview(b'abcdef')[::2]):
            with self.subTest(invalid=type(invalid)), self.assertRaises(TypeError):
                hasher.update(invalid)
            self.assertEqual(hasher.intdigest(), before)
        with self.assertRaises(TypeError):
            XXH64(123)

    def test_large_stream_random_chunking_and_bounded_retained_tail(self):
        raw, randomizer = owned_vector_buffer(262145), random.Random(0x64c0de)
        expected = xxh64(raw)
        for _ in range(8):
            hasher, position = XXH64(), 0
            while position < len(raw):
                step = randomizer.randrange(1, 65537)
                hasher.update(raw[position:position + step])
                self.assertLess(len(hasher._tail), 32)
                position += step
            self.assertEqual(hasher.intdigest(), expected)


if __name__ == '__main__':
    unittest.main()
