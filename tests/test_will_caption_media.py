# SPDX-License-Identifier: GPL-3.0-only
"""Exercise sequential prepared clips on tiny stand-in bytes without media tools."""
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scriptneko.adapters import will_caption_media as media
from scriptneko.game_assets.contracts import GameAssetError


class PreparedMovieTests(TestCase):
    def exercise(self, corrupt):
        movie = 'sample.mp4'
        name = media.PATH + movie
        stock = b'abcdefgh'
        expected = dict(size=len(stock), sha256=sha256(stock).hexdigest())
        with TemporaryDirectory() as folder:
            original = Path(folder) / movie
            original.write_bytes(stock)
            results = []
            calls = []
            def verify(previous, edited, donor, raw, facts, *args):
                calls.append(raw)
                edited.write_bytes(raw + b'x')
                results.append(edited)
                return [(0, 0, len(stock))]
            def copy(*args):
                if results and corrupt:
                    results[-1].write_bytes(b'z' * (len(stock) + 1))
            selected = {i: (dict(source=original, path=str(i), **expected),
                            dict(movie=movie, frames=[i], **expected)) for i in [3, 1]}
            with patch.object(media, 'selections', return_value=selected), \
                    patch.object(media, 'trusted_tools', return_value=nullcontext(None)), \
                    patch.object(media, 'checked_copy', side_effect=copy), \
                    patch.object(media, 'verify', side_effect=verify), \
                    media.prepare({}, {}, [dict(name=name, **expected)], {name: original}, [],
                                  folder, lambda: None) as (files, _):
                self.assertEqual(calls, [stock, stock + b'x'])
                self.assertEqual(files[0]['path'].read_bytes(), stock + b'xx')
                self.assertEqual(files[0]['sha256'], sha256(stock + b'xx').hexdigest())
                self.assertEqual(files[0]['will_caption_stock_copy_ranges'], [(0, 0, len(stock))])

    def test_verifies_the_previous_clip_before_composing_the_next_one(self):
        self.exercise(False)

    def test_changed_intermediate_with_same_size_is_rejected(self):
        with self.assertRaises(GameAssetError) as failure:
            self.exercise(True)
        self.assertEqual(failure.exception.code, 'source_changed')
