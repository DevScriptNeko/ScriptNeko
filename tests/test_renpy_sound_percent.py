"""Synthetic proof for isolated, opt-in English percent-token variant."""
import unittest
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,say,text
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals
oldcfg={'variant':'rpyc-7.1.1.929-unlocked-literals-v1'}
cfg={'variant':'rpyc-7.1.1.929-unlocked-english-percent-v2'}

class SoundPercentTests(unittest.TestCase):
 def setUp(self):self.codec=CompiledRpycLiterals()
 def make(self,value):return fixture([say(text(value))],variant=cfg['variant'])
 def test_opt_in_preserves_token_bytes_and_old_variant_remains_readonly(self):
  value='Owned %s %r %d %m %Y %H %M %% %(name)s [tag] {b}word{/b}'
  raw=self.make(value);old=CompiledRpycLiterals().parse(raw,oldcfg);doc=self.codec.parse(raw,cfg)
  self.assertFalse(old.state.spans[0].editable);self.assertTrue(doc.state.spans[0].editable)
  self.assertEqual(self.codec.render(doc,{},cfg),raw)
  encoded=self.codec.render(doc,{doc.units[0].key:value+' translated'},cfg)
  self.assertEqual(self.codec.parse(encoded,cfg).units[0].source,value+' translated')
 def test_removed_added_reordered_or_unknown_tokens_are_rejected(self):
  value='Owned %s %r %d %m %Y %H %M %% %(name)s [tag]'
  doc=self.codec.parse(self.make(value),cfg);key=doc.units[0].key
  for target in (value.replace('%s','',1),value+' %s',value.replace('%s %r','%r %s'),
                 value.replace('%s','%q',1),value.replace('%s','%1s',1),value.replace('%s','\\%s',1)):
   with self.subTest(target=target),self.assertRaises(FormatError) as error:self.codec.render(doc,{key:target},cfg)
   self.assertEqual(error.exception.diagnostic.code,'control')
  for token in ('%s','%r','%d','%m','%Y','%H','%M'):
   for replacement in ('',token+token):
    with self.subTest(token=token,replacement=replacement),self.assertRaises(FormatError) as error:
     self.codec.render(doc,{key:value.replace(token,replacement,1)},cfg)
    self.assertEqual(error.exception.diagnostic.code,'control')
 def test_unknown_percent_forms_stay_readonly(self):
  for value in ('Owned %q','Owned %1s','Owned %s and 50% complete','Owned \\%s'):
   doc=self.codec.parse(self.make(value),cfg)
   self.assertFalse(doc.state.spans[0].editable)

if __name__=='__main__':unittest.main()
