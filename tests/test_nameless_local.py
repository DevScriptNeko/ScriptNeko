# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import sys,struct,io
workspace=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(workspace/'plugins/engines'))
try:
 from vn_nameless import archive,text,texture
finally:
 sys.path.pop(0)
import unittest
from unittest.mock import patch
from scriptneko.sdk import FormatError,GameAssetError,encode_rgba_png,decode_png_rgba

def field(data):
 return struct.pack('<I',len(data))+data+bytes(-len(data)%4)

def asset(name,body):
 return field(name.encode('ascii'))+field(body.encode('utf8'))+bytes(4)

class LocalTables(unittest.TestCase):
 def test_messages(self):
  before=asset('messageListENG','0;line \n1;(AM 08:31)\\Hello\n10006;(PM 2:26)Hello')
  fmt=text.Tables()
  doc=fmt.parse(before,text.CFG)
  self.assertEqual(len(doc.units),2)
  self.assertEqual(fmt.render(doc,{},text.CFG),before)
  self.assertEqual(fmt.render(doc,{doc.units[1].key:'Dzień dobry!'},text.CFG),
                   asset('messageListENG','0;line \n1;(AM 08:31)\\Hello\n10006;(PM 2:26)Dzień dobry!'))
  for bad in ['bad\\text','bad;time','bad\nline']:
   with self.assertRaises(FormatError):fmt.render(doc,{doc.units[0].key:bad},text.CFG)

 def test_books(self):
  fmt=text.Tables()
  doc=fmt.parse(asset('sinbiEng','10;::Sample.\nSecond line.\n%\t\n20;::Next.\n%'),text.CFG)
  self.assertEqual([u.speaker for u in doc.units],['Shinbi']*3)
  with self.assertRaises(FormatError):fmt.render(doc,{doc.units[0].key:'%'},text.CFG)
  with self.assertRaises(FormatError):fmt.parse(asset('otherEng','10;::Sample.\n%'),text.CFG)

 def test_ui(self):
  fmt=text.Tables()
  doc=fmt.parse(asset('ENG','now\\KW1.0\ncharName:sion\\Zion\nmnum:erri:1\\1000015\nmemory:erri:1\\Intro\n'),text.CFG)
  self.assertEqual([u.source for u in doc.units],['Zion','Intro'])

 def test_container(self):
  for base in (112,0):
   start=base+128;slot=base+40
   obj=asset('ENG','Q1A1:Select.')
   meta=bytearray(start)
   struct.pack_into('>II',meta,base+8,9,128)
   struct.pack_into('<III',meta,slot,7,0,len(obj))
   archive.patch(meta,base,start+len(obj))
   records=((7,slot,start,len(obj),'ENG'),)
   info=(base,start+len(obj),start,archive.masked(meta,base,records),records)
   with patch.dict(archive.LAYOUT,{'demo':info}):
    arc=archive.V9();cfg={'file':'demo'}
    src=io.BytesIO(meta+obj)
    idx=arc.inspect(src,cfg)
    out=io.BytesIO()
    arc.rebuild(src,idx,{},out,cfg)
    self.assertEqual(src.getvalue(),out.getvalue())
    good=asset('ENG','Q1A1:Wypróbuj tę opcję.')
    out=io.BytesIO()
    arc.rebuild(src,idx,{'7':io.BytesIO(good)},out,cfg)
    idx2=arc.inspect(out,cfg)
    buffer=io.BytesIO()
    arc.read_member(out,idx2,'7',buffer,cfg)
    self.assertEqual(buffer.getvalue(),good)
    with self.assertRaises(GameAssetError):
     arc.rebuild(src,idx,{'7':io.BytesIO(asset('ENG','Q1A2:Select.'))},io.BytesIO(),cfg)
    with self.assertRaises(GameAssetError):arc.inspect(io.BytesIO(meta+obj[:-1]),cfg)

 def test_texture(self):
  original=field(b'fixture')+struct.pack('<14I',2,2,12,3,65536,*([0]*8),12)+bytes(range(12))
  tex=texture.Texture()
  doc=tex.decode(original,texture.CFG)
  self.assertEqual(tex.encode(doc,{},texture.CFG),original)
  rgba=bytes(range(16))
  expected=tex.encode(doc,{'texture':encode_rgba_png(2,2,rgba)},texture.CFG)
  self.assertEqual(texture.pixels(expected),(2,2,rgba))
  with self.assertRaises(GameAssetError):tex.encode(doc,{'texture':encode_rgba_png(1,1,rgba[:4])},texture.CFG)
  with self.assertRaises(GameAssetError):tex.decode(original[:-1],texture.CFG)

if __name__=='__main__':unittest.main()