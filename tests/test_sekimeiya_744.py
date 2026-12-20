"""Owned synthetic fixtures for the explicit Ren'Py 7.4.4 variant."""
import unittest
from plugins.vn_renpy_container import compiled as C
from plugins.vn_renpy_container.compiled_editable import EditableCompiledRpycLiterals
from scriptneko.sdk import FormatError
import test_rewrite_rpyc as F
V='rpyc-7.4.4.1439-unlocked-literals-v1';CFG={'variant':V}
class Tests(unittest.TestCase):
 def fixture(self):
  payload=F.payload([F.say(F.text('Owned text'),tail=[('serial',b'I1611876338180604\n')]),F.say(F.text('Second owned'))]);return F.fixture([],variant=V,inner=payload)
 def test_noop_edit_reparse_opaque_and_ascii_int(self):
  raw=self.fixture();codec=EditableCompiledRpycLiterals();d=codec.parse(raw,CFG);self.assertEqual(codec.render(d,{},CFG),raw)
  edited=codec.render(d,{d.units[0].key:'Owned edit'},CFG);new=codec.parse(edited,CFG);self.assertEqual(new.units[0].source,'Owned edit')
  before,after=C._frame(raw,V),C._frame(edited,V);self.assertEqual((before.inactive,before.trailer),(after.inactive,after.trailer));self.assertIn(b'I1611876338180604\n',after.payload)
 def test_unknown_variant_and_opaque_change_refuse(self):
  raw=self.fixture();c=EditableCompiledRpycLiterals();d=c.parse(raw,CFG)
  with self.assertRaises(FormatError): c.parse(raw,{'variant':'rpyc-7.4.4-unknown'})
  with self.assertRaises(FormatError): c.render(d,{'fake':'something'},CFG)

if __name__ == '__main__':
 unittest.main()
