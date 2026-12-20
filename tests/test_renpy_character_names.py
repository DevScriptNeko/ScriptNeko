"""Owned synthetic RPYC, character names remain metadata on native export."""
from dataclasses import replace
from collections.abc import Mapping
import unittest
from plugins.vn_renpy_container.character_names import CharacterNamedRpyc
from plugins.vn_renpy_container.compiled import CompiledRpycLiterals,TRANSLATE_SAY_VARIANT
from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture,say,text


class CharacterNameTests(unittest.TestCase):
    def setUp(self):
        self.codec=CharacterNamedRpyc()
        self.config={'variant':TRANSLATE_SAY_VARIANT,'names':{'a':'Alice'},'definitions':{'characters.rpyc':'a'*64}}
        self.raw=fixture([say(text('Owned line'),who='a'),say(text('Owned unknown role'),who='unknown')],variant=TRANSLATE_SAY_VARIANT)

    def test_names_are_ui_metadata_and_export_preserves_native_identifiers(self):
        d=self.codec.parse(self.raw,self.config)
        self.assertEqual([u.speaker for u in d.units],['Alice','unknown'])
        self.assertEqual(self.codec.render(d,{},self.config),self.raw)
        output=self.codec.render(d,{d.units[0].key:'Owned longer line'},self.config)
        native=CompiledRpycLiterals().parse(output,{'variant':TRANSLATE_SAY_VARIANT})
        self.assertEqual([u.speaker for u in native.units],['a','unknown'])
        self.assertEqual(native.units[0].source,'Owned longer line')
        self.assertEqual(self.codec.parse(output,self.config).units[0].speaker,'Alice')

    def test_changed_snapshot_names_or_provenance_are_refused(self):
        d=self.codec.parse(self.raw,self.config)
        for altered in [{**self.config,'names':{'a':'Bob'}},{**self.config,'definitions':{'characters.rpyc':'b'*64}}]:
            with self.assertRaises(FormatError):self.codec.render(d,{},altered)
        with self.assertRaises(FormatError):
            self.codec.render(replace(d,units=(replace(d.units[0],speaker='Bob'),*d.units[1:])),{},self.config)

    def test_config_bounds_and_nonliteral_metadata_are_refused(self):
        for names in [{}, {'a':object()}, {'a':'x'*257}, {'a\n':'Alice'}]:
            with self.assertRaises(FormatError):self.codec.parse(self.raw,{**self.config,'names':names})
        for definitions in [{}, {'../characters.rpyc':'a'*64}, {'characters.rpyc':'not a digest'}]:
            with self.assertRaises(FormatError):self.codec.parse(self.raw,{**self.config,'definitions':definitions})

    def test_mutating_target_capture_cannot_swap_character_metadata(self):
        d=self.codec.parse(self.raw,self.config)
        class MutatingTargets(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter([d.units[0].key])
            def __getitem__(self,key):return 'Owned replacement'
            def items(self):
                key=d.units[0].key
                d.units=(replace(d.units[0],speaker='Bob'),*d.units[1:])
                yield key,'Owned replacement'
        with self.assertRaises(FormatError):self.codec.render(d,MutatingTargets(),self.config)

    def test_equal_display_names_do_not_merge_distinct_native_roles(self):
        config={**self.config,'names':{'a':'Alice','unknown':'Alice'}}
        d=self.codec.parse(self.raw,config)
        self.assertEqual([u.speaker for u in d.units],['Alice [a]','Alice [unknown]'])
        self.assertEqual(self.codec.render(d,{},config),self.raw)
        output=self.codec.render(d,{d.units[1].key:'Owned changed role'},config)
        self.assertEqual([u.speaker for u in self.codec.parse(output,config).units],['Alice [a]','Alice [unknown]'])
        self.assertEqual([u.speaker for u in CompiledRpycLiterals().parse(output,{'variant':TRANSLATE_SAY_VARIANT}).units],['a','unknown'])
