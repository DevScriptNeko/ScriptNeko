# SPDX-License-Identifier: GPL-3.0-only
"""Redistributable synthetic fixtures. No game installation or UnityPy needed."""
from pathlib import Path
import struct
import unittest
from .dialogue import pack,FormatError
from .ui import UI
from .package import tex,GameAssetError

class Synthetic(unittest.TestCase):
    def test_literal_and_overflow(self):
        many=['key%d\tinput\tEnglish {0}'%i for i in range(17)]
        many.append('extra\tinput\t\tOverflow')
        raw=pack('AdvErrorMsg')+pack('\ufeffKey\tJapanese\tEnglish\r\n'+'\r\n'.join(many)+'\r\n')
        cfg={'table':'AdvErrorMsg'}
        codec=UI()
        doc=codec.parse(raw,cfg)
        self.assertEqual(len(doc.units),18)
        self.assertEqual(codec.render(doc,{},cfg),raw)
        self.assertEqual(doc.units[-1].key,'overflow-018')
        edit=codec.render(doc,{'overflow-018':'Zapas','english-001':'Tekst {0}'},cfg)
        again=codec.parse(edit,cfg)
        self.assertEqual(again.units[0].source,'Tekst {0}')
        self.assertIn(b'extra\tinput\t\tZapas\r\n',edit)
        for invalid in ('','missing','extra {1}','\t{0}','\n{0}'):
            with self.assertRaises(FormatError):
                codec.render(doc,{'english-001':invalid},cfg)
        with self.assertRaises(FormatError):
            codec.parse(raw[:-4],cfg)

    def test_single_rgba_pixel(self):
        raw=bytearray(4+88+4+40)
        struct.pack_into('<6I',raw,12,1,1,4,0,4,1)
        struct.pack_into('<II',raw,44,1,2)
        struct.pack_into('<I',raw,88,4)
        raw[92:96]=bytes((100,25,35,255))
        item=tex(bytes(raw),'test.assets',0)
        self.assertEqual((item.start,item.count,item.geometry,item.streamed),(92,4,(1,1,1),False))
        for pos in (12,20,24,44,88,len(raw)-1):
            broken=bytearray(raw)
            broken[pos]^=1
            with self.assertRaises(GameAssetError):tex(bytes(broken),'test.assets',0)
