# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from scriptneko.adapters import game_library_content as library
from scriptneko.adapters.movie_members import movie_member
from scriptneko.adapters.movie_preview import MovieSlice


class MovieProfileTests(unittest.TestCase):
    def test_external_decoder_required(self):
        installation = SimpleNamespace(store='steam', store_id='123')
        index = {'op.bk2': 'OP.bk2', 'op.mp4': 'OP.mp4'}
        data = {'123': [dict(name=name, size=1, fingerprint='a'*64) for name in index]}
        with patch.object(library, 'movie_catalog', return_value=data):
            for enabled in (False, True):
                with patch('scriptneko.adapters.bink_movie_preview.available', return_value=enabled):
                    rows = library.catalog_candidates(installation, index)
                    self.assertEqual(len(rows), 1+int(enabled))
        for tag in (b'KB2i', b'KB2j', b'KB2n', b'BIKi'):
            self.assertEqual(library.signature(BytesIO(tag), '.bk2'), tag in (b'KB2i', b'KB2j'))

    def test_unity_virtual_size_and_member_bounds(self):
        from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec
        payload = bytes(range(256))*1024
        node = SimpleNamespace(name=b'CAB-test.resource', size=len(payload), offset=0)
        idx = SimpleNamespace(state=SimpleNamespace(nodes=[node]))
        class Reader:
            def read(self, offset, count):
                assert count <= 65536
                return payload[offset:offset+count]
        row = dict(offset=1024, size=200000, storage='unity-resource', container_hash='a'*64)
        with patch.object(PlainUnityFSArchiveCodec, '_inspect', return_value=idx), \
                patch('plugins.vn_unity_container.bundle_textures.RangeReader', return_value=Reader()):
            video = movie_member(BytesIO(), row)
            self.assertIsInstance(video, MovieSlice)
            self.assertEqual(video.read(), payload[1024:201024])
            video.seek(199997)
            self.assertEqual(video.read(200), payload[201021:201024])
            with self.assertRaises(ValueError):
                movie_member(BytesIO(), row | {'size':len(payload)})
        self.assertTrue(library._movie_extent(row, 180000))
        self.assertFalse(library._movie_extent(row | {'storage':None}, 400000))
        self.assertFalse(library._movie_extent(row | {'storage':'iga-video'}, 180000))
        self.assertFalse(library._movie_extent(row | {'container_hash':'bad'}, 180000))
