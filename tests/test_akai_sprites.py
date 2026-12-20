# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import lzma
import struct
import unittest

from plugins.vn_unity_container.extended_bundle import LargeSpriteBundle, PlainUnityFSArchiveCodec
from plugins.vn_unity_container.lz4_block import literals
from plugins.resource_akai_stream.plugin import LargeStream, Stream
from scriptneko.sdk import GameAssetError, encode_rgba_png


def bundle(stream_name=b"CAB-test.resS", flags=65):
    raw = b"cab!" + bytes(range(8))
    framed = lzma.compress(raw, format=lzma.FORMAT_ALONE)
    block = framed[:5] + framed[13:]
    index = bytes(16) + struct.pack(">iIIHi", 1, len(raw), len(block), flags, 2)
    index += struct.pack(">qqI", 0, 4, 4) + b"CAB-test\0"
    index += struct.pack(">qqI", 4, 8, 0) + stream_name + b"\0"
    packed = literals(index)
    header = b"UnityFS\0" + struct.pack(">I", 8) + b"5.x.x\x002020.3.43f1\0"
    body = bytearray(header + struct.pack(">QIII", 0, len(packed), len(index), 579))
    body += bytes(-len(body)%16) + packed
    body += bytes(-len(body)%16) + block
    struct.pack_into(">Q",body,len(header),len(body))
    return BytesIO(body)


class LargeArt(unittest.TestCase):
    def test_explicit_bounds(self):
        self.assertEqual(PlainUnityFSArchiveCodec._block_limit(1),32<<20)
        self.assertEqual(LargeSpriteBundle._block_limit(1),96<<20)
        cfg = dict(width=7200,height=3000,channels=4)
        LargeStream().validate_config(cfg)
        with self.assertRaises(GameAssetError):
            Stream().validate_config(cfg)
        with self.assertRaises(GameAssetError):
            LargeStream().validate_config(dict(cfg,height=5000))

    def test_strict_pair(self):
        codec = LargeSpriteBundle()
        cfg = dict(variant=codec.variant)
        for data in (bundle(b"unrelated.resS"),bundle(flags=1)):
            with self.assertRaises(GameAssetError):
                codec.inspect(data,cfg)

    def test_synthetic_edit(self):
        codec = LargeSpriteBundle()
        cfg = dict(variant=codec.variant)
        src = bundle()
        idx = codec.inspect(src,cfg)
        key = idx.members[1].key
        raw = BytesIO()
        codec.read_member(src,idx,key,raw,cfg)
        img = LargeStream()
        opt = dict(width=1,height=2,channels=4)
        doc = img.decode(raw.getvalue(),opt)
        pixels = bytes(range(11,19))
        data = img.encode(doc,{"0-0":encode_rgba_png(1,2,pixels)},opt)
        output = BytesIO()
        codec.rebuild(src,idx,{key:BytesIO(data)},output,cfg)
        check = BytesIO()
        codec.read_member(output,codec.inspect(output,cfg),key,check,cfg)
        self.assertEqual(check.getvalue(),pixels[4:]+pixels[:4])

