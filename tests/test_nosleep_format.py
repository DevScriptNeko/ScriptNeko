"""Synthetic adapter tests only."""
from dataclasses import replace
from pathlib import Path
import sys,unittest
here=Path(__file__).resolve().parent
from scriptneko.sdk import Document,FormatError
from plugins.vn_nosleep_msgpack.format import NoSleepTextFormat,VARIANT
from plugins.vn_nosleep_msgpack.binary import unpack,read_map

class FormatTest(unittest.TestCase):
 def setUp(self):self.codec=NoSleepTextFormat();self.cfg={'variant':VARIANT};self.raw=b'\x82\xa7001_001\xa5Hello\xa7001_002\xa4<x>!'
 def test_roundtrip_and_private_noneditable(self):
  doc=self.codec.parse(self.raw,self.cfg);self.assertEqual(len(doc.units),1)
  self.assertEqual(self.codec.render(doc,{},self.cfg),self.raw)
  out=self.codec.render(doc,{doc.units[0].key:'Goodbye'},self.cfg)
  self.assertEqual([(k,v) for k,v,_,_ in read_map(unpack(out))],[('001_001','Goodbye'),('001_002','<x>!')])
  self.assertEqual(self.codec.parse(out,self.cfg).units[0].source,'Goodbye')
 def test_unknown_bad_targets(self):
  doc=self.codec.parse(self.raw,self.cfg);key=doc.units[0].key
  for target in ({'bad':'text'},{key:'<control>'},{key:'https://example.test'},{key:''}):
   with self.subTest(target=target),self.assertRaises(FormatError):self.codec.render(doc,target,self.cfg)
 def test_forged_or_mutated_document(self):
  doc=self.codec.parse(self.raw,self.cfg)
  with self.assertRaises(FormatError):self.codec.render(replace(doc,raw=b'\x80'),{},self.cfg)
  with self.assertRaises(FormatError):self.codec.render(replace(doc,units=(replace(doc.units[0],source='forged'),)),{},self.cfg)
  class DocumentSubclass(Document):pass
  with self.assertRaises(FormatError):self.codec.render(DocumentSubclass(doc.format_id,doc.raw,doc.units,doc.state),{},self.cfg)
 def test_bad_config_or_raw(self):
  for raw in (b'',b'\x81\xa1a\xc0',b'\x82\xa1a\xa1x\xa1a\xa1y'):
   with self.assertRaises(FormatError):self.codec.parse(raw,self.cfg)
  with self.assertRaises(FormatError):self.codec.parse(self.raw,{'variant':'other'})
 def test_cancelled(self):
  class Stopped:
   def check(self):raise InterruptedError('cancelled')
  with self.assertRaises(InterruptedError):NoSleepTextFormat(Stopped()).parse(self.raw,self.cfg)
 def test_canonical_edit_order(self):
  raw=b'\x82\xa7001_001\xa5Hello\xa7001_002\xa5World'
  doc=self.codec.parse(raw,self.cfg);a,b=(x.key for x in doc.units)
  self.assertEqual(self.codec.render(doc,{a:'Alpha',b:'Beta'},self.cfg),self.codec.render(doc,{b:'Beta',a:'Alpha'},self.cfg))

if __name__=='__main__':unittest.main()
