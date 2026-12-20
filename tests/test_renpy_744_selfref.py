"""Synthetic candidate tests; no production changes or game data."""
import unittest
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,record,sequence,text,say
V='rpyc-7.4.4.1439-unlocked-literals-menu-selfref-v2';CFG={'variant':V}
EXPECT=True
def row(caption):return caption+text('owned condition')+sequence([])+b'\x87'
def build(extra=(),caption=None,start=b'h\x01'):
 menu=record('Menu',[('statement_start',start),('items',sequence([row(caption or text('Owned choice'))]))],memo=b'q\x01')
 return fixture([menu,*extra],variant=V)
def span_for(document,value):
 return next((u,s) for u,s in zip(document.units,document.state.spans,strict=True) if u.source==value)
class SelfReferenceCandidate(unittest.TestCase):
 def setUp(self):self.codec=CompiledRpycLiterals()
 def test_exact_self_reference(self):
  raw=build();doc=self.codec.parse(raw,CFG);unit,span=span_for(doc,'Owned choice')
  self.assertEqual(span.editable,EXPECT)
  if EXPECT:
   out=self.codec.render(doc,{unit.key:'Owned modified choice'},CFG);self.assertEqual(self.codec.parse(out,CFG).units[0].source,'Owned modified choice')
  else:
   with self.assertRaises(FormatError):self.codec.render(doc,{unit.key:'Owned modified choice'},CFG)
 def test_neighbor_config_remains_readonly(self):
  doc=self.codec.parse(build(),{'variant':'rpyc-7.4.4.1439-unlocked-literals-v1'})
  self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_external_opaque_scalar_alias_stays_readonly(self):
  raw=build(extra=(record('Python',[('code',b'h\x02')]),),caption=text('Owned choice')+b'q\x02')
  doc=self.codec.parse(raw,CFG);self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_external_reference_to_entire_menu_stays_readonly(self):
  raw=build(extra=(record('Python',[('code',b'h\x01')]),))
  doc=self.codec.parse(raw,CFG);self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_nonself_cycle_stays_readonly(self):
  other=say(text('Other speech'),tail=(('next',b'h\x01'),))
  raw=build(start=other);doc=self.codec.parse(raw,CFG)
  self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_self_edge_in_other_runtime_remains_readonly(self):
  doc=self.codec.parse(build(),{'variant':'rpyc-7.4.4.1439-unlocked-literals-v1'})
  self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_self_edge_in_unqualified_field_remains_readonly(self):
  menu=record('Menu',[('other_field',b'h\x01'),('items',sequence([row(text('Owned choice'))]))],memo=b'q\x01')
  doc=self.codec.parse(fixture([menu],variant=V),CFG)
  self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_external_reference_to_menu_row_remains_readonly(self):
  menu=record('Menu',[('statement_start',b'h\x01'),('items',sequence([row(text('Owned choice'))+b'q\x02'])),('other_field',b'h\x02')],memo=b'q\x01')
  doc=self.codec.parse(fixture([menu],variant=V),CFG)
  self.assertFalse(span_for(doc,'Owned choice')[1].editable)
 def test_admitted_choice_preserves_controls(self):
  raw=build(caption=text('Owned [person]'));doc=self.codec.parse(raw,CFG);unit,span=span_for(doc,'Owned [person]')
  if EXPECT:
   out=self.codec.render(doc,{unit.key:'Owned [person] edited'},CFG)
   self.assertEqual(self.codec.parse(out,CFG).units[0].source,'Owned [person] edited')
  with self.assertRaises(FormatError):self.codec.render(doc,{unit.key:'Removed tag'},CFG)
 def test_unrelated_control_corruption_refused(self):
  raw=build();doc=self.codec.parse(raw,CFG);unit,_=span_for(doc,'Owned choice')
  with self.assertRaises(FormatError):self.codec.render(doc,{unit.key:'Bad [injected]'},CFG)


class UnknownVariant(unittest.TestCase):
 def test_unknown_variant_rejected(self):
  with self.assertRaises(FormatError):CompiledRpycLiterals().parse(build(),{'variant':'rpyc-unqualified'})
if __name__=='__main__':unittest.main()
