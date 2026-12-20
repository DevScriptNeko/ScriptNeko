# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic ARC20 surface checks. No installed game files required."""
from contextlib import contextmanager, nullcontext
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from test_rewrite_bgi_cbg1 import ARC, own_archive, own_image
from plugins.vn_sugar_cbg.plugin import Batch1, Batch2
from scriptneko.sdk import GameAssetError


class SugarBatchTests(TestCase):
    def setUp(self):
        self.codec = Batch1()
        self.image = own_image()[0]
        self.raw = own_archive([(f'file{i}', self.image) for i in range(6)])
        self.source = BytesIO(self.raw)
        self.index = self.codec.inspect(self.source, ARC)
        self.keys = tuple(item.key for item in self.index.members)

    def test_batch_uses_two_directory_checks_and_retains_order(self):
        buffers = {}

        @contextmanager
        def output(key):
            buffers[key] = BytesIO()
            yield buffers[key]

        with patch.object(self.codec, 'inspect', wraps=self.codec.inspect) as checked:
            self.codec.read_members(self.source, self.index, self.keys[::-1], output, ARC)
            self.assertEqual(checked.call_count, 2)
        self.assertEqual(tuple(buffers), self.keys[::-1])
        self.assertTrue(all(b.getvalue() == self.image for b in buffers.values()))

    def test_reject_bad_key_duplicate_and_source_alias(self):
        for keys in (('invalid',), self.keys[:1]*2, self.keys):
            with self.subTest(keys=keys), self.assertRaises(GameAssetError):
                self.codec.read_members(self.source, self.index, keys, lambda k: nullcontext(self.source), ARC)
        self.assertEqual(self.source.getvalue(), self.raw)

    def test_reject_source_mutation_on_last_callback(self):
        for offset in (16, self.index.members[0].state.offset+48):
            source = BytesIO(self.raw)

            @contextmanager
            def output(key):
                yield BytesIO()
                if key == self.keys[-1]:
                    source.seek(offset)
                    source.write(bytes([self.raw[offset] ^ 1]))

            with self.subTest(offset=offset), self.assertRaises(GameAssetError):
                self.codec.read_members(source, self.index, self.keys, output, ARC)

    def test_reject_cbg1_as_cbg2(self):
        codec = Batch2()
        config = dict(ARC, variant="arc20-raw-v1")
        index = codec.inspect(self.source, config)
        with self.assertRaises(GameAssetError):
            codec.read_members(self.source, index, self.keys, lambda k: nullcontext(BytesIO()), config)
