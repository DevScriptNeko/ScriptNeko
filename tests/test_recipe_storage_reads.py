"""Real recipe I/O remains bounded, current and contained without a full app."""
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

from scriptneko.adapters.recipe_storage import MAX_FILE_BYTES, read_bytes
from scriptneko.services.recipes import RecipeError


class RecipeStorageReadTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name)
        self.root = self.parent / 'recipes'
        self.root.mkdir()
        self.path = self.root / 'synthetic.json'

    def test_tiny_record_has_small_memory_cost_with_actual_production_cap(self):
        raw = b'{"synthetic":"' + b'x' * 4096 + b'"}'
        self.path.write_bytes(raw)
        tracemalloc.start()
        try:
            result = read_bytes(self.path, self.root, MAX_FILE_BYTES)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result, raw)
        self.assertLess(peak, 2 * 1024 * 1024,
                        'A tiny recipe must not allocate the full 51 MiB storage cap')

    def test_exact_caps_multichunk_bytes_and_fresh_replacement_are_preserved(self):
        for size in (0, 1, 65535, 65536, 65537, 2 * 65536 + 3):
            raw = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
            self.path.write_bytes(raw)
            with self.subTest(size=size):
                self.assertEqual(read_bytes(self.path, self.root, size), raw)
                if size:
                    with self.assertRaises(RecipeError) as error:
                        read_bytes(self.path, self.root, size - 1)
                    self.assertEqual(error.exception.code, 'too_large')
        # Same-size offline edits must be visible on the next ordinary read.
        self.path.write_bytes(b'first')
        self.assertEqual(read_bytes(self.path, self.root, 5), b'first')
        self.path.write_bytes(b'other')
        self.assertEqual(read_bytes(self.path, self.root, 5), b'other')

    def test_growth_after_stat_is_rejected_by_the_extra_byte_guard(self):
        self.path.write_bytes(b'x')
        original_open = Path.open

        def grow_then_open(path, *args, **kwargs):
            if path == self.path and args == ('rb',):
                with original_open(path, 'ab') as stream:
                    stream.write(b'y' * 64)
            return original_open(path, *args, **kwargs)

        with patch.object(Path, 'open', grow_then_open), self.assertRaises(RecipeError) as error:
            read_bytes(self.path, self.root, 32)
        self.assertEqual(error.exception.code, 'too_large')
        self.assertEqual(self.path.stat().st_size, 65)

    def test_outside_recipe_path_is_rejected_before_reading(self):
        outside = self.parent / 'outside.json'
        outside.write_bytes(b'private synthetic bytes')
        with self.assertRaises(RecipeError) as error:
            read_bytes(outside, self.root, MAX_FILE_BYTES)
        self.assertEqual(error.exception.code, 'invalid')


if __name__ == '__main__':
    unittest.main()
