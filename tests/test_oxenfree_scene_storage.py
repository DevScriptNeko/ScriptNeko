# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic streaming LZMA storage test for large native scene bundles."""

from io import BytesIO
import lzma
import random
import struct
import unittest

from plugins.vn_unity_container.circus_storage import HEADER, NODE, STORAGE, pack
from plugins.vn_unity_container.oxenfree_scene_storage import OxenfreeSceneBundle
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from scriptneko.sdk import GameAssetError


def synthetic_bundle():
    chunk = random.Random(3).randbytes(64 * 1024)
    data = chunk * 513
    encoded = lzma.compress(data, format=lzma.FORMAT_ALONE, preset=1)
    packed = encoded[:5] + encoded[13:]
    metadata = (bytes(16) + struct.pack('>I', 1) + STORAGE.pack(len(data), len(packed), 65)
                + struct.pack('>I', 1) + NODE.pack(0, len(data), 4) + b'Scene\x00')
    compressed = pack(metadata)
    prefix = b'UnityFS\x00' + struct.pack('>I', 8) + b'5.x.x\x006000.0.59f2\x00'
    align1 = bytes((-len(prefix) - HEADER.size) % 16)
    align2 = bytes((-len(compressed)) % 16)
    size = len(prefix) + HEADER.size + len(align1) + len(compressed) + len(align2) + len(packed)
    return (prefix + HEADER.pack(size, len(compressed), len(metadata), 0x243) + align1
            + compressed + align2 + packed), data


class OxenfreeSceneSynthetic(unittest.TestCase):
    def test_streaming_lzma_rewrites_only_the_prepared_bytes(self):
        raw, data = synthetic_bundle()
        bundle = OxenfreeSceneBundle()
        original = BytesIO(raw)
        with self.assertRaisesRegex(GameAssetError, 'bounded decode budget'):
            PlainUnityFSArchiveCodec().inspect(original, {'variant': VARIANT})
        index = bundle.inspect(original)
        output = BytesIO()
        with bundle.expanded(original, index) as expanded:
            expanded.seek(13)
            expanded.write(b'X')
            bundle.write_scene(original, index, expanded, output)
        result = bundle.inspect(output)
        self.assertEqual(index.state.nodes, result.state.nodes)
        self.assertEqual(index.state.blocks[0].flags, result.state.blocks[0].flags)
        old_block, new_block = index.state.blocks[0], result.state.blocks[0]
        self.assertEqual(raw[old_block.physical:old_block.physical + 5],
                         output.getbuffer()[new_block.physical:new_block.physical + 5])
        with bundle.expanded(output, result) as rebuilt:
            self.assertEqual(rebuilt.read(), data[:13] + b'X' + data[14:])


if __name__ == '__main__':
    unittest.main()
