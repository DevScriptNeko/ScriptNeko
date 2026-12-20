# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic menu textures, opacity flags and profile input pins."""
import struct
import unittest

from plugins.vn_mages_container.sg0_dds import CONFIG, ZeroDds, surfaces
from plugins.vn_mages_container.sg0_sprites import synchronize
from plugins.vn_mages_container.steam_sprite_assets import synchronize as original
from scriptneko.sdk import GameAssetError, encode_rgba_png


def texture(mipmapped):
    if mipmapped:
        part = (124, 659463, 1536, 3200, 4915200, 1, 12, *([0]*9), 861165134, 1,
                32, 4, int.from_bytes(b'DXT5','little'), *([0]*5), 4198408, 0, 0, 0, 0)
        size = sum(((max(1,3200>>i)+3)//4)*((max(1,1536>>i)+3)//4)*16 for i in range(12))
    else:
        part = (124, 528391, 1080, 1920, 1036800, *([0]*13), 32, 4,
                int.from_bytes(b'DXT1','little'), *([0]*5), 4096, 0, 0, 0, 0)
        size = 1036800
    return b'DDS '+struct.pack('<31I',*part)+bytes(size)


class ZeroTests(unittest.TestCase):
    def setUp(self):
        self.layout = struct.pack('<II4BII4f',1,1,1,0,0,0,0,1,0,0,1,1)
        self.solid = encode_rgba_png(32,32,b'\xff'*4096)
        self.empty = encode_rgba_png(32,32,b'\0'*4096)

    def test_flagless(self):
        self.assertEqual(synchronize(self.layout,self.solid,self.empty),self.layout)
        with self.assertRaises(GameAssetError):
            original(self.layout,self.solid,self.empty)

    def test_stored_alpha(self):
        self.assertEqual(synchronize(self.layout+b'\1',self.solid,self.empty),self.layout+b'\0')
        with self.assertRaises(GameAssetError):
            synchronize(self.layout+b'\0',self.solid,self.empty)

    def test_invalid_length(self):
        for suffix in (b'\0\0',b'\1\1'):
            with self.assertRaises(GameAssetError):
                synchronize(self.layout+suffix,self.solid,self.empty)

    def test_surface_sizes(self):
        for native,expected in [(texture(False),1),(texture(True),12)]:
            self.assertEqual(len(surfaces(native)),expected)
            for raw in (native+b'\0',native[:-1],b'BAD!'+native[4:]):
                with self.assertRaises(GameAssetError):
                    surfaces(raw)

    def test_palette_preservation(self):
        native=texture(False)
        adapter=ZeroDds()
        doc=adapter.decode(native,CONFIG)
        self.assertEqual(adapter.encode(doc,{},CONFIG),native)
        with self.assertRaises(GameAssetError):
            adapter.encode(doc,{'mip-01':self.solid},CONFIG)

