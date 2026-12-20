"""Synthetic proof for isolated, opt-in English percent-token variant."""
import unittest
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,say,text,record
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals, KINDRED_SPEAKER_VARIANT
oldcfg={'variant':'rpyc-7.1.3.1092-unlocked-literals-v1'}
cfg={'variant':'rpyc-7.1.3.1092-unlocked-python-percent-v2'}

class KindredPercentCandidateTests(unittest.TestCase):
 def setUp(self):self.codec=CompiledRpycLiterals()
 def make(self,value):return fixture([say(text(value))],variant=cfg['variant'])
 def test_opt_in_preserves_token_bytes_and_old_variant_remains_readonly(self):
  value='Owned %s %r %d %b %H %M %% %(name)s [tag] {b}word{/b}'
  raw=self.make(value);old=CompiledRpycLiterals().parse(raw,oldcfg);doc=self.codec.parse(raw,cfg)
  self.assertFalse(old.state.spans[0].editable);self.assertTrue(doc.state.spans[0].editable)
  self.assertEqual(self.codec.render(doc,{},cfg),raw)
  encoded=self.codec.render(doc,{doc.units[0].key:value+' translated'},cfg)
  self.assertEqual(self.codec.parse(encoded,cfg).units[0].source,value+' translated')
 def test_removed_added_reordered_or_unknown_tokens_are_rejected(self):
  value='Owned %s %r %d %b %H %M %% %(name)s [tag]'
  doc=self.codec.parse(self.make(value),cfg);key=doc.units[0].key
  for target in (value.replace('%s','',1),value+' %s',value.replace('%s %r','%r %s'),
                 value.replace('%s','%q',1),value.replace('%s','%1s',1),value.replace('%s','\\%s',1)):
   with self.subTest(target=target),self.assertRaises(FormatError) as error:self.codec.render(doc,{key:target},cfg)
   self.assertEqual(error.exception.diagnostic.code,'control')
  for token in ('%s','%r','%d','%b','%H','%M'):
   for replacement in ('',token+token):
    with self.subTest(token=token,replacement=replacement),self.assertRaises(FormatError) as error:
     self.codec.render(doc,{key:value.replace(token,replacement,1)},cfg)
    self.assertEqual(error.exception.diagnostic.code,'control')
 def test_unknown_percent_forms_stay_readonly(self):
  for value in ('Owned %q','Owned %1s','Owned %s and 50% complete','Owned \\%s'):
   doc=self.codec.parse(self.make(value),cfg)
   self.assertFalse(doc.state.spans[0].editable)

class KindredSpeakerTests(unittest.TestCase):
    def test_explicit_identifier_only_with_unmodified_percent_tokens(self):
        names = ('人物', 'écrivain', 'a.b', 'who()', 'not a name')
        raw = fixture([record('Say', [('who', text(name)), ('what', text('Owned %s ' + str(i)))])
                       for i, name in enumerate(names)], variant=cfg['variant'])
        codec = CompiledRpycLiterals()
        old = codec.parse(raw, cfg)
        current = {'variant': KINDRED_SPEAKER_VARIANT}
        doc = codec.parse(raw, current)
        self.assertEqual([u.speaker for u in old.units], [None] * len(names))
        self.assertEqual([u.speaker for u in doc.units], [*names[:2], None, None, None])
        self.assertEqual([s.editable for s in old.state.spans], [s.editable for s in doc.state.spans])
        out = codec.render(doc, {doc.units[0].key: 'Edited %s'}, current)
        first = codec.parse(out, current).units[0]
        self.assertEqual((first.source, first.speaker), ('Edited %s', names[0]))


if __name__=='__main__':unittest.main()
