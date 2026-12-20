"""Owned graph tests for exact Menu-to-Say statement-start reference."""
import unittest
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,record,say,text,sequence
V='rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3';CFG={'variant':V};PREV={'variant':'rpyc-7.5.3.22090809-py2-unlocked-literals-v1'}
def build(extra=(),say_tail=(),menu_tail=(),text_node=None,start=b'h\x01'):
 speech=say(text_node or text('Owned [name]'),memo=b'q\x01',tail=(('statement_start',b'h\x01'),*say_tail))
 menu=record('Menu',[('statement_start',start),('items',sequence([])),*menu_tail])
 return fixture([speech,menu,*extra],variant=V)
def target(doc):return next((u,s) for u,s in zip(doc.units,doc.state.spans,strict=True) if u.source=='Owned [name]')
class MenuStartSay(unittest.TestCase):
 def setUp(self):self.codec=CompiledRpycLiterals()
 def test_known_say_target_is_editable_and_old_config_is_readonly(self):
  data=build();doc=self.codec.parse(data,CFG);unit,span=target(doc);self.assertTrue(span.editable);self.assertFalse(target(self.codec.parse(data,PREV))[1].editable)
  out=self.codec.render(doc,{unit.key:'Edited [name]'},CFG);self.assertEqual(self.codec.parse(out,CFG).units[0].source,'Edited [name]')
 def test_external_opaque_reference_still_taints(self):
  doc=self.codec.parse(build(extra=(record('Python',[('code',b'h\x01')]),)),CFG);self.assertFalse(target(doc)[1].editable)
 def test_other_menu_field_cannot_expose_the_say(self):
  doc=self.codec.parse(build(menu_tail=(('other',b'h\x01'),)),CFG);self.assertFalse(target(doc)[1].editable)
 def test_other_say_field_cannot_self_reference(self):
  doc=self.codec.parse(build(say_tail=(('other',b'h\x01'),)),CFG);self.assertFalse(target(doc)[1].editable)
 def test_shared_literal_is_still_tainted(self):
  doc=self.codec.parse(build(text_node=text('Owned [name]')+b'q\x02',extra=(record('Python',[('code',b'h\x02')]),)),CFG);self.assertFalse(target(doc)[1].editable)
 def test_unknown_target_containing_say_is_still_tainted(self):
  unknown=record('Python',[('code',b'h\x01')]);doc=self.codec.parse(build(start=unknown),CFG);self.assertFalse(target(doc)[1].editable)
 def test_controls_preserved(self):
  doc=self.codec.parse(build(),CFG);unit,_=target(doc)
  with self.assertRaises(FormatError):self.codec.render(doc,{unit.key:'Removed'},CFG)
if __name__=='__main__':unittest.main()
