# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scriptneko.adapters import game_library_content as library
from scriptneko.adapters.movie_preview import PreviewCache


class PreviewTests(unittest.TestCase):
    def test_only_declared_files_and_installed_encoder(self):
        installation = SimpleNamespace(store='steam', store_id='123')
        index = {'op.mpg': 'OP.mpg', 'op.mp4': 'OP.mp4'}
        data = {'123': [dict(name=name, size=1, fingerprint='a'*64) for name in index]}
        with patch.object(library, 'movie_catalog', return_value=data):
            with patch.object(library, 'encoder', return_value=None):
                self.assertEqual(len(library.catalog_candidates(installation, index)), 1)
            with patch.object(library, 'encoder', return_value='ffmpeg'):
                self.assertEqual(len(library.catalog_candidates(installation, index)), 2)
                installation.store = 'other'
                self.assertFalse(library.catalog_candidates(installation, index))

    def test_cache_survives_concurrent_range_readers(self):
        cache = PreviewCache()
        def convert(source, ext, target):
            target.write_bytes(source.read())
        with patch('scriptneko.adapters.movie_preview.convert', side_effect=convert) as run:
            with cache.open('first', BytesIO(b'video1'), '.mpg') as (first, size, mime):
                self.assertEqual((size, mime), (6, 'video/mp4'))
                self.assertEqual(first.read(2), b'vi')
                with cache.open('first', None, '.mpg') as (second, _, _):
                    self.assertEqual(second.read(), b'video1')
                with cache.open('new', BytesIO(b'video2'), '.wmv') as (new, _, _):
                    self.assertEqual(new.read(), b'video2')
                self.assertEqual(first.read(), b'deo1')
            self.assertEqual(run.call_count, 2)

    def test_failed_conversion_cannot_be_cached(self):
        cache = PreviewCache()
        with patch('scriptneko.adapters.movie_preview.convert', side_effect=OSError):
            with self.assertRaises(OSError), cache.open('id', None, '.wmv'):
                self.fail('unexpected output')
        self.assertIsNone(cache.latest)
