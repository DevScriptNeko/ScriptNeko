# SPDX-License-Identifier: GPL-3.0-only
from unittest import TestCase
from plugins.vn_nosleep_msgpack.somnium2_literal_map import Somnium2LiteralMap,CONFIG
from plugins.vn_nosleep_msgpack.text_controls import controls
from plugins.vn_nosleep_msgpack.binary import string
from test_somnium2_native_links import packed
from scriptneko.sdk import FormatError

class SomniumControlsTests(TestCase):
 def test_private_use_glyphs_cannot_be_removed_reordered_or_inserted(self):
  codec=Somnium2LiteralMap();source='Press \ue001 then \ue002'
  doc=codec.parse(packed({'001_001':source}),CONFIG);key=doc.units[0].key
  target='Choose \ue001 followed by \ue002'
  self.assertEqual(codec.parse(codec.render(doc,{key:target},CONFIG),CONFIG).units[0].source,target)
  for unsafe in ('Choose then \ue002','Choose \ue002 then \ue001',target+'\ue003'):
   with self.subTest(target=unsafe),self.assertRaises(FormatError):codec.render(doc,{key:unsafe},CONFIG)
 def test_native_tags_printf_and_invisible_spans_survive_translated_prose(self):
  codec=Somnium2LiteralMap();source='[name]Hello <b>world</b> %s 100%~\u200b\nNext'
  raw=packed({'001_001':source,'opaque':'Unchanged metadata'})
  doc=codec.parse(raw,CONFIG);self.assertEqual(len(doc.units),1);self.assertEqual(codec.render(doc,{},CONFIG),raw)
  target='[name]Translated <b>message</b> %s 90%~\u200b\nAfter'
  result=codec.render(doc,{doc.units[0].key:target},CONFIG);fresh=codec.parse(result,CONFIG)
  self.assertEqual(fresh.units[0].source,target)
  for unsafe in (target.replace('%s','%d'),target.replace('[name]','[other]'),target.replace('\u200b',''),target+'<new>',target.replace('\n','')):
   with self.subTest(target=unsafe),self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:unsafe},CONFIG)
 def test_nested_or_unclosed_control_spans_are_preserved_as_opaque(self):
  self.assertEqual(controls('before [outer [inner]] after'),('[outer [inner]]',))
  self.assertEqual(controls('before [unclosed tail'),('[unclosed tail',))
  codec=Somnium2LiteralMap();doc=codec.parse(packed({'001_001':'before [unclosed tail'}),CONFIG)
  with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:'after [changed'},CONFIG)
