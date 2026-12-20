# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic split PNAP descriptors and opaque trailer preservation."""
import hashlib
from io import BytesIO
import unittest

from plugins.vn_advhd_plain.pnap import PnapImageCodec, VARIANT
from plugins.vn_advhd_plain.wings import split, merge, WingsArchive, CONFIG
from scriptneko.sdk import GameAssetError, encode_rgba_png
from tests.test_rewrite_advhd_plain import fixture
from tests.test_rewrite_advhd_pnap import owned_pnap


class WingsTests(unittest.TestCase):
    def setUp(self):
        self.tail=b'Uninterpreted bytes'
        self.spec=(3,2,hashlib.sha256(self.tail).hexdigest())
        self.original=owned_pnap()+self.tail

    def test_roundtrip(self):
        parts,tail=split(self.original,self.spec)
        self.assertEqual(len(parts),2)
        self.assertEqual(tail,self.tail)
        self.assertEqual(merge(self.original,self.spec,{}),self.original)
        codec=PnapImageCodec()
        cfg={'variant':VARIANT}
        frame=codec.decode(parts[1],cfg)
        edited=codec.encode(frame,{frame.frames[0].frame_id:encode_rgba_png(1,1,b'\x08\x09\x10\xff')},cfg)
        self.assertNotEqual(parts[1],edited)
        result=merge(self.original,self.spec,{1:edited})
        self.assertEqual(split(result,self.spec),([parts[0],edited],tail))

    def test_opaque_tail_rejected_if_changed(self):
        with self.assertRaises(GameAssetError):
            split(self.original[:-1],self.spec)

    def test_descriptor_mutation_rejected(self):
        parts,_=split(self.original,self.spec)
        patch=bytearray(parts[1])
        patch[24]^=1
        with self.assertRaises(GameAssetError):
            merge(self.original,self.spec,{1:bytes(patch)})

    def test_wrong_archive_rejected(self):
        with self.assertRaises(GameAssetError):
            WingsArchive().inspect(BytesIO(fixture([('owned.pna',self.original)])),CONFIG)

