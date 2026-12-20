"""Synthetic preservation tests for the qualified positional %s variant."""
import unittest
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,say,text,record
V='rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5';CFG={'variant':V};OLD={'variant':'rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4'}
class PercentString(unittest.TestCase):
 def setUp(self):self.codec=CompiledRpycLiterals()
 def doc(self,value):return self.codec.parse(fixture([say(text(value))],variant=V),CFG)
 def test_preserves_positional_percent_s_and_other_controls(self):
  d=self.doc('A %s B %% C %(name)s [tag]');u=d.units[0];self.assertTrue(d.state.spans[0].editable)
  self.assertFalse(self.codec.parse(d.raw,OLD).state.spans[0].editable)
  changed=self.codec.render(d,{u.key:'X %s Y %% Z %(name)s [tag]'},CFG);self.assertEqual(self.codec.parse(changed,CFG).units[0].source,'X %s Y %% Z %(name)s [tag]')
 def test_cannot_remove_add_or_reorder_tokens(self):
  d=self.doc('A %s B %% C %(name)s');u=d.units[0]
  for value in ('A B %% C %(name)s','A %s %s B %% C %(name)s','A %% B %s C %(name)s','A %d B %% C %(name)s'):
   with self.subTest(value=value),self.assertRaises(FormatError):self.codec.render(d,{u.key:value},CFG)
 def test_unrecognized_percent_forms_remain_readonly(self):
  for value in ('A %d B','A %r B','A %03s B','A \\%s B','A % B'):
   with self.subTest(value=value):self.assertFalse(self.doc(value).state.spans[0].editable)
 def test_escaped_percent_is_one_token_not_a_placeholder(self):
  d=self.doc('A %%s B');u=d.units[0];self.assertTrue(d.state.spans[0].editable)
  with self.assertRaises(FormatError):self.codec.render(d,{u.key:'A %s B'},CFG)
 def test_independent_opaque_alias_still_blocks(self):
  data=fixture([say(text('A %s B')+b'q\x02'),record('Python',[('code',b'h\x02')])],variant=V);d=self.codec.parse(data,CFG);self.assertFalse(d.state.spans[0].editable)
if __name__=='__main__':unittest.main()
