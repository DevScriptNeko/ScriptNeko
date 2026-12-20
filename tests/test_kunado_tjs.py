"""Owned synthetic TJS fixtures; never evaluate TJS or include game resources."""
from dataclasses import replace
import unittest
from unittest.mock import patch
from plugins.vn_kirikiri.kunado_dictionary import StaticDictionary,VARIANT
from scriptneko.sdk import FormatError

CFG={'variant':VARIANT}
def fixture():
    return (b'// Owned fixture\ntf.nowMessageLang = "owned_scene";\n'
            b'tf.langScenario = %[\n "first" => "Hello there!",\n'
            b" 'second' => 'Another line',\n"
            b' "hidden" => "Unreadable\\ncontrol",\n];\n')

class DictionaryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('network forbidden')))
        self.codec=StaticDictionary()
    def test_noop_and_exact_inert_text_edit(self):
        raw=fixture();doc=self.codec.parse(raw,CFG)
        self.assertEqual([u.source for u in doc.units],['Hello there!','Another line'])
        self.assertEqual(self.codec.render(doc,{},CFG),raw)
        out=self.codec.render(doc,{doc.units[0].key:'Owned changed text!'},CFG)
        self.assertEqual(out,raw.replace(b'Hello there!',b'Owned changed text!'))
        again=self.codec.parse(out,CFG)
        self.assertEqual([u.key for u in again.units],[u.key for u in doc.units])
        self.assertEqual(again.units[0].source,'Owned changed text!')
        self.assertEqual(again.units[1],doc.units[1])

    def test_utf8_bom_comments_and_non_latin_text(self):
        raw=b'\xef\xbb\xbf'+fixture().replace(b'Hello there!', 'こんにちは'.encode())
        doc=self.codec.parse(raw,CFG);self.assertEqual(doc.units[0].source,'こんにちは')
        self.assertTrue(self.codec.render(doc,{},CFG).startswith(b'\xef\xbb\xbf'))
        self.assertEqual(len(self.codec.parse(self.codec.render(doc,{doc.units[0].key:'Dzień dobry'},CFG),CFG).units),2)

    def test_injection_dynamic_values_and_extra_code_rejected(self):
        base=fixture()
        bad=(base.replace(b'"Hello there!"',b'@"${evil()}"'),
             base.replace(b'"Hello there!"',b'evil()'),
             base+b'run_evil();\n',
             base.replace(b"'second'",b'"first"'),
             base.replace(b'"owned_scene"',b'get_scenario()'),
             base.replace(b'// Owned fixture',b'/* nested /* bad */ */'))
        for raw in bad:
            with self.subTest(raw=raw),self.assertRaises(FormatError):self.codec.parse(raw,CFG)

    def test_unsafe_targets_and_unchanged_hidden_controls(self):
        raw=fixture();doc=self.codec.parse(raw,CFG)
        for text in (' leading','trailing ','line\nbreak','${run()}','a [tag]','a\\b','A\x00B','hi "friend"'):
            with self.subTest(value=text),self.assertRaises(FormatError):self.codec.render(doc,{doc.units[0].key:text},CFG)
        with self.assertRaises(FormatError):self.codec.render(doc,{'unknown':'Changed'},CFG)
        self.assertIn(b'Unreadable\\ncontrol',self.codec.render(doc,{doc.units[0].key:'Good text'},CFG))

    def test_forged_document_and_mapping_mutation_fail(self):
        doc=self.codec.parse(fixture(),CFG)
        with self.assertRaises(FormatError):self.codec.render(replace(doc,units=()),{},CFG)
        class Malicious(dict):
            def __getitem__(self,key):
                object.__setattr__(doc,'units',())
                return super().__getitem__(key)
        with self.assertRaises(FormatError):self.codec.render(doc,Malicious({doc.units[0].key:'Hello'}),CFG)

if __name__=='__main__':unittest.main()
