# SPDX-License-Identifier: GPL-3.0-only
"""Redistributable synthetic script fixtures, independent of the installed game."""
import unittest
from struct import pack
from scriptneko.sdk import FormatError
from plugins.vn_bgi import dsc,scenario
from plugins.vn_sugar_text.plugin import Story,Auxiliary,VARIANT

CFG={'variant':VARIANT,'envelope':'dsc1'}

def fixture(body,role=b'A & B'):
    header=scenario.MAGIC+pack('<I',20)+bytes(16)
    code=pack('<8I',0,0,3,32,3,33+len(role),0x140,0x1b)
    script=header+code+role+b'\0'+body+b'\0'
    widths=bytes([8])*256+bytes(256)
    frame=dsc.MAGIC+pack('<4I',0,len(script),len(script),0)+dsc._representation(widths,0,True)
    return frame+script

class SugarSynthetic(unittest.TestCase):
    def test_group_and_markers(self):
        codec=Story()
        initial=fixture(b'One <I>two</i>\nthree< ')
        doc=codec.parse(initial,CFG)
        self.assertEqual([u.source for u in doc.units],['One','two','three'])
        self.assertEqual({u.speaker for u in doc.units},{'A & B'})
        self.assertEqual(codec.render(doc,{},CFG),initial)
        edit=codec.render(doc,{doc.units[1].key:'many words'},CFG)
        self.assertIn(b'One <I>many words</i>\nthree< ',dsc.decode(edit).data)
        self.assertEqual([u.speaker for u in codec.parse(edit,CFG).units],['A & B']*3)
        for text in ['<B>', 'control\n', 'name & name', '%s', '']:
            with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:text},CFG)

    def test_unqualified_controls(self):
        raw=fixture(b'One <unknown>two</unknown>')
        self.assertEqual(Story().parse(raw,CFG).units,())
        with self.assertRaises(FormatError):Auxiliary().parse(raw,{'member':'op_skip'})
