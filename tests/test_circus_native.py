# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic Circus literal-call and selective UnityFS storage tests."""

from io import BytesIO
import struct
import unittest

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container import circus_text as text
from plugins.vn_unity_container.circus_native import CircusNativeArchive
from plugins.vn_unity_container.circus_storage import CircusBundle, Patch, pack
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT


def bundle(blocks):
    compressed = tuple(pack(item) for item in blocks)
    index = bytes(16) + struct.pack('>I', len(blocks))
    index += b''.join(struct.pack('>IIH', len(a), len(b), 3) for a, b in zip(blocks, compressed, strict=True))
    index += struct.pack('>IqqI', 1, 0, sum(map(len, blocks)), 4) + b'CAB-' + b'1' * 32 + b'\x00'
    metadata = pack(index)
    prefix = b'UnityFS\x00' + struct.pack('>I', 6) + b'5.x.x\x005.5.0f3\x00'
    size = len(prefix) + 20 + len(metadata) + sum(map(len, compressed))
    return prefix + struct.pack('>QIII', size, len(metadata), len(index), 0x43) + metadata + b''.join(compressed)


def message_fixture():
    code = []
    for speaker in range(2):
        code.extend(((4, 69), (0, speaker), (3, 1), (0, 2), (3, 1), (4, 0x20079)))
    data = (text.SIGNATURE + text.U32.pack(len(code)) + b''.join(text.CMD.pack(*item) for item in code)
            + text.U32.pack(3) + b''.join(text.pack_string(item) for item in ('One', 'Two', '<pos=-12>Sample'))
            + bytes(7))
    return text.native_textasset(text.TextAsset(text.U32.pack(4) + b'test', data), data)


class CircusSynthetic(unittest.TestCase):
    def test_shared_literal_keeps_speakers_and_second_call(self):
        codec = text.CircusMessageCodec()
        cfg = {'variant': text.VARIANT}
        raw = message_fixture()
        doc = codec.parse(raw, cfg)
        self.assertEqual([(unit.speaker, unit.source) for unit in doc.units],
                         [('One', '<pos=-12>Sample'), ('Two', '<pos=-12>Sample')])
        changed = codec.render(doc, {doc.units[1].key: '<pos=-12>Changed'}, cfg)
        after = codec.parse(changed, cfg)
        self.assertEqual(after.units[0], doc.units[0])
        self.assertEqual(after.units[1].source, '<pos=-12>Changed')
        self.assertEqual(after.units[1].speaker, 'Two')
        CircusNativeArchive.validate_dialogue(raw, changed)
        source = text.textasset(changed)
        hidden_change = text.native_textasset(source, source.payload[:-1] + b'\x01')
        with self.assertRaisesRegex(GameAssetError, 'outside its selected dialogue'):
            CircusNativeArchive.validate_dialogue(raw, hidden_change)

    def test_selective_block_patch_preserves_opaque_siblings(self):
        blocks = (b'a' * 600, b'b' * 600, b'c' * 600)
        source = BytesIO(bundle(blocks))
        codec = CircusBundle()
        state = codec.inspect(source).state
        target = BytesIO()
        codec.rebuild_blocks(source, state, (Patch(602, 605, BytesIO(b'xyz'), 0),), target)
        checked = codec.inspect(target).state
        updated = [codec.block(target, block) for block in checked.blocks]
        self.assertEqual(updated, [blocks[0], b'bbxyz' + b'b' * 595, blocks[2]])
        for i in (0, 2):
            left, right = state.blocks[i], checked.blocks[i]
            self.assertEqual(codec._read(source, left.physical, left.stored),
                             codec._read(target, right.physical, right.stored))

    def test_large_private_node_is_never_a_public_member(self):
        block = bytes(128 * 1024)
        # The input remains small because a repeated zero block compresses
        # efficiently. The outer node itself is never read as one member.
        packed = pack(block)
        count = 2049
        expanded = len(block) * count
        raw = (bytes(16) + struct.pack('>I', count) + struct.pack('>IIH', len(block), len(packed), 3) * count
               + struct.pack('>IqqI', 1, 0, expanded, 4) + b'CAB-' + b'1' * 32 + b'\x00')
        metadata = pack(raw)
        prefix = b'UnityFS\x00' + struct.pack('>I', 6) + b'5.x.x\x005.5.0f3\x00'
        size = len(prefix) + 20 + len(metadata) + count * len(packed)
        original = BytesIO(prefix + struct.pack('>QIII', size, len(metadata), len(raw), 0x43) + metadata + packed * count)
        with self.assertRaisesRegex(GameAssetError, '256 MiB'):
            PlainUnityFSArchiveCodec().inspect(original, {'variant': VARIANT})
        inner = CircusBundle().inspect(original)
        self.assertEqual(inner.members, ())
        self.assertEqual(inner.state.nodes[0].size, expanded)


if __name__ == '__main__':
    unittest.main()
