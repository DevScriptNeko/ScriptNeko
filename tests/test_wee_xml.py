"""Owned XML fixtures; no native assets, names, game data, or network."""
import unittest
from plugins.vn_unity_wee_xml import wee_xml as x

class XMLTests(unittest.TestCase):
 def setUp(self):
  self.raw=(b'<?xml version="1.0" encoding="UTF-8"?>\r\n<document script="owned&gt;fixture" lang="en">\n'
            b'<row line="1"><character>A</character><translation>Owned &amp; safe</translation></row>\n'
            b'<row line="2"><translation>Bad [control]</translation></row>\n'
            b'<row line="x"><translation>Last</translation></row></document>')
 def test_noop_equal_byte_preservation_and_escaped_edit(self):
  units=x.parse(self.raw,'en');self.assertEqual([u.value for u in units],['Owned & safe','Last'])
  self.assertEqual([u.speaker for u in units], ['A', None])
  self.assertEqual(x.render(self.raw,'en',{}),self.raw)
  self.assertEqual(x.render(self.raw,'en',{u.key:u.value for u in units}),self.raw)
  result=x.render(self.raw,'en',{units[0].key:'New & safe'})
  self.assertEqual(result,self.raw.replace(b'Owned &amp; safe',b'New &amp; safe'))
  self.assertEqual([(u.value,u.speaker) for u in x.parse(result,'en')],[('New & safe','A'),('Last',None)])
 def test_reject_unknown_controls_and_key(self):
  key=x.parse(self.raw,'en')[0].key
  for value in ('','\n','[x]','<x>','{x}','a_b','%s','a\\n','a|b','https://example.org','x\u200dy','\ud800'):
   with self.subTest(value=value),self.assertRaises(x.InvalidXML):x.render(self.raw,'en',{key:value})
  with self.assertRaises(x.InvalidXML):x.render(self.raw,'en',{'wrong':'hi'})
 def test_decl_language_grammar_and_entities_refused(self):
  for raw,lang in ((self.raw,'ja'),
      (b'<!DOCTYPE document [<!ENTITY x "evil">]><document script="x" lang="en"/>','en'),
      (b'<document script="x" lang="en"><row line="1"><translation>foo</translation><translation>bar</translation></row></document>','en'),
      (b'<document script="x" lang="en"><row line="1"><translation>foo</translation></row><row line="1"><translation>bar</translation></row></document>','en'),
      (b'<document script="x" lang="en"><row line="1">bad<translation>foo</translation></row></document>','en'),
      (b'<?xml version="1.1"?><document script="x" lang="en"/>','en')):
   with self.subTest(raw=raw[:50]),self.assertRaises(x.InvalidXML):x.parse(raw,lang)
 def test_comment_and_cdata_are_opaque(self):
  raw=(b'<document script="x" lang="en"><row line="1"><translation>a<!--x-->b</translation></row>'
       b'<row line="2"><translation><![CDATA[text]]></translation></row>'
       b'<row line="3"><translation>visible</translation></row></document>')
  self.assertEqual([u.value for u in x.parse(raw,'en')],['visible'])
 def test_empty_self_closing_and_bom(self):
  raw=b'\xef\xbb\xbf<document script="x" lang="en"><row line="1"><translation/></row><row line="2"><translation>Hi</translation></row></document>'
  unit=x.parse(raw,'en')[0];self.assertEqual(unit.key,'row-000002');self.assertEqual(x.render(raw,'en',{}),raw)
  self.assertEqual(x.render(raw,'en',{unit.key:'Bye'}),raw.replace(b'Hi',b'Bye'))
 def test_utf16_declaration_in_utf8_unicode_text_preserves_original_bytes(self):
  raw='<?xml version="1.0" encoding="utf-16"?><document script="x" lang="ja"><row line="1"><character>美</character><translation>猫です</translation></row></document>'.encode('utf-8')
  unit=x.parse(raw,'ja')[0];self.assertEqual(unit.value,'猫です');self.assertEqual(x.render(raw,'ja',{}),raw)
  out=x.render(raw,'ja',{unit.key:'犬です'});self.assertEqual(out,raw.replace('猫です'.encode(),'犬です'.encode()));self.assertIn(b'encoding="utf-16"',out)
  self.assertEqual(x.parse(out,'ja')[0].value,'犬です')
 def test_render_checks_total_bound_before_join(self):
  raw=(b'<document script="x" lang="en">'+b''.join(b'<row line="%d"><translation>ok</translation></row>'%i for i in range(40))+b'</document>')
  units=x.parse(raw,'en')
  with self.assertRaises(x.InvalidXML):x.render(raw,'en',{u.key:'&'*x.MAX_VALUE for u in units})
 def test_replacements_and_language_types_are_strict(self):
  class Language(str):pass
  with self.assertRaises(x.InvalidXML):x.parse(self.raw,Language('en'))
  class Replacements(dict):pass
  with self.assertRaises(x.InvalidXML):x.render(self.raw,'en',Replacements())
if __name__=='__main__':unittest.main()
