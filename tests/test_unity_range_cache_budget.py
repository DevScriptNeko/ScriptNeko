# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from plugins.vn_unity_container.bundle_textures import RangeReader
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from test_rewrite_unityfs import fixture


class RangeCacheBudgetTests(TestCase):
    def make_reader(self, limit=64 * 1024**2):
        raw = fixture([('owned.bin', b''.join(bytes([n]) * 512 for n in range(16)))], chunk_size=512)
        source = BytesIO(raw)
        codec = PlainUnityFSArchiveCodec()
        codec.range_cache_limit = limit
        index = codec.inspect(source, {'variant': VARIANT})
        return source, codec, index, RangeReader(source, codec, index)

    def test_large_projection_reads_each_block_once_and_keeps_chunks_bounded(self):
        from scriptneko.sdk import GameAssetError
        body = bytes(range(256)) * 1500
        for method in (0, 3):
            with self.subTest(method=method):
                source = BytesIO(fixture([('owned.bin', body)], chunk_size=131072, block_method=method))
                codec = PlainUnityFSArchiveCodec()
                index = codec.inspect(source, {'variant': VARIANT})
                reader = RangeReader(source, codec, index)
                with patch.object(codec, '_read', wraps=codec._read) as physical:
                    chunks = list(reader.iter_range(6 + 17, len(body) - 38))
                self.assertEqual(b''.join(chunks), body[17:-21])
                self.assertTrue(all(0 < len(chunk) <= 65536 for chunk in chunks))
                if method:
                    self.assertEqual(physical.call_count, len(index.state.blocks))
                self.assertLessEqual(reader.retained, codec.range_cache_limit)
                self.assertEqual(list(reader.iter_range(index.state.expanded, 0)), [])
                with self.assertRaises(GameAssetError):
                    reader.read(0, 65537)
                for offset, size in ((-1, 1), (0, -1), (1, index.state.expanded)):
                    with self.assertRaises(GameAssetError):
                        list(reader.iter_range(offset, size))

    def test_identical_blocks_at_different_positions_share_decode_but_not_reads(self):
        body = b'x' * 8192
        source = BytesIO(fixture([('owned.bin', body)], chunk_size=512, block_method=3))
        codec = PlainUnityFSArchiveCodec()
        index = codec.inspect(source, {'variant': VARIANT})
        reader = RangeReader(source, codec, index)
        with patch.object(codec, '_read', wraps=codec._read) as physical, patch.object(
                codec, '_decode', wraps=codec._decode) as decode:
            self.assertEqual(reader.read(512, 512 * 14), body[:512 * 14])
            self.assertEqual(physical.call_count, 14)
            self.assertEqual(decode.call_count, 1)

    def test_repeated_projection_reuses_more_than_four_blocks(self):
        source, codec, index, reader = self.make_reader()
        with patch.object(codec, '_decode', wraps=codec._decode) as decode:
            first = reader.read(0, index.state.expanded)
            count = decode.call_count
            self.assertGreater(count, 4)
            self.assertEqual(reader.read(0, index.state.expanded), first)
            self.assertEqual(decode.call_count, count)
        self.assertLessEqual(reader.retained, codec.range_cache_limit)

    def test_small_byte_budget_evicts_and_keeps_exact_reads(self):
        source, codec, index, reader = self.make_reader(1800)
        with patch.object(codec, '_decode', wraps=codec._decode) as decode:
            first = reader.read(0, index.state.expanded)
            count = decode.call_count
            self.assertEqual(reader.read(0, index.state.expanded), first)
            self.assertGreater(decode.call_count, count)
        self.assertLessEqual(reader.retained, 1800)

    def test_changed_compressed_source_never_reuses_stale_pixels(self):
        source, codec, index, reader = self.make_reader()
        block = index.state.blocks[0]
        before = reader.read(0, block.expanded)
        # This fixture uses a literal-only LZ4 block; replace its last literal.
        source.seek(block.physical + block.stored - 1)
        original = source.read(1)
        source.seek(-1, 1)
        source.write(bytes([original[0] ^ 255]))
        after = reader.read(0, block.expanded)
        self.assertEqual(before[:-1], after[:-1])
        self.assertEqual(before[-1] ^ 255, after[-1])
