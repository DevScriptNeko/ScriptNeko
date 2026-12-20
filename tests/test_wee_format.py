"""Synthetic format/host security fixtures; no game assets or network."""
from dataclasses import replace
from collections.abc import Mapping
import struct,unittest
from scriptneko.sdk import FormatError
from plugins.vn_unity_wee_xml.format import WeeXmlFormat,VARIANT,WEE3_VARIANT
from plugins.vn_unity_wee_xml.textasset_v17 import decode
CFG={'variant':VARIANT,'unity_version':'2018.4.36f1','language':'ja'}

def native(text):
 def field(raw):
  result=struct.pack('<i',len(raw))+raw
  return result+bytes((-len(result))%4)
 return field(b'owned-name')+field(text)

class FormatTests(unittest.TestCase):
 def setUp(self):
  self.f=WeeXmlFormat();self.xml=('<?xml version="1.0" encoding="utf-16"?><document script="owned" lang="ja">'
   '<row line="first"><character>美</character><translation>猫です</translation></row>'
   '<row line="second"><translation>bad [ctl]</translation></row></document>').encode()
  self.raw=native(self.xml)
 def test_native_noop_equal_and_unicode_edit(self):
  doc=self.f.parse(self.raw,CFG);self.assertEqual(len(doc.units),1)
  self.assertEqual(self.f.render(doc,{},CFG),self.raw);self.assertEqual(self.f.render(doc,{doc.units[0].key:doc.units[0].source},CFG),self.raw)
  out=self.f.render(doc,{doc.units[0].key:'犬です'},CFG);orig=decode(self.raw);fresh=decode(out)
  self.assertEqual(fresh.prefix,orig.prefix);self.assertEqual(fresh.bom,orig.bom)
  self.assertEqual(fresh.text,orig.text.replace('猫です','犬です'));self.assertIn('encoding="utf-16"',fresh.text)
  self.assertEqual(self.f.parse(out,CFG).units[0].source,'犬です')
 def test_invalid_targets_or_snapshot_are_rejected(self):
  doc=self.f.parse(self.raw,CFG);key=doc.units[0].key
  for value in ('', 'bad [x]', 'a_b','http://example.org','line\nnext','a\\n','\ud800'):
   with self.subTest(value=value),self.assertRaises(FormatError):self.f.render(doc,{key:value},CFG)
  for targets in ({'unknown':'hi'},{key:1}):
   with self.assertRaises(FormatError):self.f.render(doc,targets,CFG)
  with self.assertRaises(FormatError):self.f.render(replace(doc,units=()),{},CFG)
  with self.assertRaises(FormatError):self.f.render(doc,{},dict(CFG,language='en'))
  with self.assertRaises(FormatError):self.f.render(doc,{key:'x'*(8*1024*1024)},CFG)
  with self.assertRaises(FormatError):self.f.render(replace(doc,units=(replace(doc.units[0],source='x'*(8*1024*1024)),)),{},CFG)
 def test_configuration_capture_is_bounded(self):
  class TooMany(Mapping):
   def __len__(self):return 1000000000
   def __iter__(self):return iter(())
   def __getitem__(self,key):raise KeyError(key)
   def items(self):
    for i in range(1000000000):yield str(i),'x'
  with self.assertRaises(FormatError):self.f.parse(self.raw,TooMany())
 def test_wee3_explicit_version_pair(self):
  cfg=dict(CFG,variant=WEE3_VARIANT,unity_version='2018.4.0f1')
  doc=self.f.parse(self.raw,cfg);self.assertEqual(self.f.render(doc,{},cfg),self.raw)
  out=self.f.render(doc,{doc.units[0].key:'犬です'},cfg)
  self.assertEqual(self.f.parse(out,cfg).units[0].source,'犬です')
  with self.assertRaises(FormatError):self.f.parse(self.raw,dict(cfg,unity_version='2018.4.36f1'))
  with self.assertRaises(FormatError):self.f.parse(self.raw,dict(CFG,unity_version='2018.4.0f1'))
 def test_callback_mutation_is_detected(self):
  doc=self.f.parse(self.raw,CFG)
  class Evil(Mapping):
   def __len__(self):return 1
   def __iter__(self):return iter([doc.units[0].key])
   def __getitem__(self,key):
    object.__setattr__(doc,'units',())
    return 'owned'
  with self.assertRaises(FormatError):self.f.render(doc,Evil(),CFG)
 def test_cancellation_and_hostile_xml(self):
  class Stopped(Exception):pass
  class Cancel:
   def __init__(self):self.count=0
   def check(self):
    self.count+=1
    if self.count==3:raise Stopped()
  with self.assertRaises(Stopped):WeeXmlFormat(Cancel()).parse(self.raw,CFG)
  raw=native(b'<!DOCTYPE document [<!ENTITY x "a">]><document script="s" lang="ja"/>')
  with self.assertRaises(FormatError):self.f.parse(raw,CFG)
if __name__=='__main__':unittest.main()
