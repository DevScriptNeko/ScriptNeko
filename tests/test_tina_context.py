"""Synthetic bounded context field tests; no game data."""
from pathlib import Path
from dataclasses import replace
from collections.abc import Mapping
import sys,types,importlib.util,struct,unittest
root=Path(__file__).resolve().parents[1];sys.path[:0]=[str(root/'src'),str(root)]
from plugins.vn_unity_tina_context import format as mod
from scriptneko.sdk import FormatError
cfg={'variant':mod.VARIANT,'unity_version':'2017.4.25f1','language':'en'}
def field(v):return struct.pack('<i',len(v))+v+b'\0'*(-len(v)%4)
def native(v):return field(b'owned-name')+field(v)
class Tests(unittest.TestCase):
 def setUp(self):
  self.c=mod.TinaContextFormat();self.raw=native(b'#. owned note\r\nmsgctxt "owned.key"\r\nmsgstr "Owned translation"\r\n\r\nmsgctxt "second"\r\nmsgstr "Unsafe {control}"\r\n')
 def test_noop_edit_preserves_unknown_and_non_ascii(self):
  d=self.c.parse(self.raw,cfg);self.assertEqual(len(d.units),1);self.assertEqual(self.c.render(d,{},cfg),self.raw);self.assertEqual(self.c.render(d,{d.units[0].key:d.units[0].source},cfg),self.raw)
  out=self.c.render(d,{d.units[0].key:'Edited \u65e5\u672c\u8a9e'},cfg);f=self.c.parse(out,cfg);self.assertEqual(f.units[0].source,'Edited \u65e5\u672c\u8a9e');self.assertIn(b'Unsafe {control}',out);self.assertIn(b'\r\n',out)
 def test_unsupported_syntax_duplicate_or_unknown_refuse(self):
  for raw in (b'msgctxt "id"\nmsgstr "x"\n"continued"\n',b'msgctxt "id"\nmsgstr "x"\nmsgctxt "id"\nmsgstr "y"\n',b'msgctxt "id"\nother "x"\n',b'msgctxt "id"\n',b'msgstr "orphan"\n',b'msgctxt "bad\\q"\nmsgstr "x"\n'):
   with self.subTest(raw=raw),self.assertRaises(FormatError):self.c.parse(native(raw),cfg)
 def test_targets_and_snapshot_are_guarded(self):
  d=self.c.parse(self.raw,cfg);k=d.units[0].key
  for targets in ({'fake':'test'},{k:'bad {tag}'},{k:'http://a'},{k:''},{k:42},{k:'a'*(1024*1024)}):
   with self.subTest(targets=str(type(targets[k])) if k in targets else 'unknown'),self.assertRaises(FormatError):self.c.render(d,targets,cfg)
  with self.assertRaises(FormatError):self.c.render(replace(d,units=()),{},cfg)
  with self.assertRaises(FormatError):self.c.parse(self.raw,dict(cfg,unity_version='2018.4.0f1'))
  with self.assertRaises(FormatError):self.c.parse(self.raw,dict(cfg,variant='unity2018-wee3-xml-row-utf8-v1',unity_version='2018.4.0f1'))
 def test_callback_mutation_is_detected(self):
  d=self.c.parse(self.raw,cfg)
  class Evil(Mapping):
   def __len__(self):return 1
   def __iter__(self):return iter([d.units[0].key])
   def __getitem__(self,key):object.__setattr__(d,'units',());return 'owned'
  with self.assertRaises(FormatError):self.c.render(d,Evil(),cfg)
 def test_cancellation_propagates(self):
  class Cancel:
   def check(self):raise InterruptedError('owned cancellation')
  with self.assertRaises(InterruptedError):mod.TinaContextFormat(Cancel()).parse(self.raw,cfg)
if __name__=='__main__':unittest.main()
