# SPDX-License-Identifier: GPL-3.0-only
"""Original SC3 adapter fixtures and public FormatRegistry operations only."""
from collections.abc import Mapping
from dataclasses import replace
import struct
import unittest

from plugins.vn_mages_sc3.scenario import Sc3Adapter, VARIANT, SPEAKER_VARIANT
from plugins.vn_mages_sc3 import core
from scriptneko.sdk import FormatError
from scriptneko.formats.registry import FormatRegistry
from test_rewrite_mages_sc3_core import fixture


def configuration(charset=' ABabc123!?é\ue000'):
    return {'variant':VARIANT,'charset':charset,'duplicate_policy':'last-code-v1','pua_policy':'opaque-native-code-v1'}


def native(text,config=None):
    config=config or configuration()
    return b''.join((0x8000+config['charset'].index(c)).to_bytes(2,'big') for c in text)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.a=Sc3Adapter();self.c=configuration();self.r=FormatRegistry();self.r.register(self.a)

    def parse(self,raw,c=None):return self.r.parse(self.a.format_id,raw,self.c if c is None else c)
    def render(self,doc,targets,c=None):return self.r.render(doc,targets,self.c if c is None else c)

    def test_public_parse_and_empty_equal_byte_noops(self):
        self.assertIsNone(self.a.validate_config(self.c))
        raw=fixture([b'\x01'+native('Ab')+b'\x02'+native('abc')+b'\xff'])
        d=self.parse(raw)
        self.assertEqual([u.source for u in d.units],['Ab','abc'])
        self.assertEqual([u.key for u in d.units],['sc3:0:1','sc3:0:2'])
        self.assertEqual(self.render(d,{}),raw)
        self.assertEqual(self.render(d,{u.key:u.source for u in d.units}),raw)
        self.assertTrue(all(u.speaker is None and u.gender=='unknown' for u in d.units))

    def test_explicit_native_speaker_keeps_label_opaque_and_body_key_stable(self):
        config = dict(self.c, variant=SPEAKER_VARIANT)
        raw = fixture([b'\x01' + native('Ab') + b'\x02' + native('abc') + b'\xff'])
        document = self.parse(raw, config)
        unit, = document.units
        self.assertEqual((unit.key, unit.source, unit.speaker), ('sc3:0:2', 'abc', 'Ab'))
        self.assertEqual(self.render(document, {}, config), raw)
        changed = self.render(document, {unit.key: 'Abc123!?'}, config)
        self.assertTrue(changed[len(raw):].startswith(b'\x01' + native('Ab') + b'\x02'))
        fresh, = self.parse(changed, config).units
        self.assertEqual((fresh.key, fresh.source, fresh.speaker), (unit.key, 'Abc123!?', 'Ab'))

    def test_changed_length_append_preserves_all_old_body_command_tail(self):
        raw=fixture([b'\x02'+native('Ab')+b'\xff',native('abc')+b'\xff'])
        d=self.parse(raw);out=self.render(d,{d.units[0].key:'Abc123!?'})
        old=core.scan(raw);new=core.scan(out)
        self.assertEqual(out[old.index.table_end:len(raw)],raw[old.index.table_end:])
        self.assertEqual(out[:old.index.table_start],raw[:old.index.table_start])
        self.assertEqual(new.index.offsets[1],old.index.offsets[1])
        self.assertEqual(new.index.offsets[0],len(raw))
        self.assertEqual([u.source for u in self.parse(out).units],['Abc123!?','abc'])

    def test_aliases_edit_together_keys_stable(self):
        raw=fixture([native('Ab')+b'\xff',native('abc')+b'\xff'],entries=[1,0,1])
        d=self.parse(raw);self.assertEqual([u.key for u in d.units],['sc3:0:0','sc3:1:0'])
        out=self.render(d,{'sc3:0:0':'Ab'})
        before,after=core.scan(raw),core.scan(out)
        self.assertEqual(after.index.offsets[0],after.index.offsets[2])
        self.assertEqual(after.index.offsets[1],before.index.offsets[1])

    def test_control_expression_and_parameters_are_retained(self):
        controls=b'\x0c\x12\x34\x04\x80\x00\x00\x15\x01\x00\x00'
        raw=fixture([native('Ab')+controls+native('abc')+b'\xff'])
        d=self.parse(raw);out=self.render(d,{d.units[0].key:'A'})
        a,b=core.scan(raw),core.scan(out)
        self.assertEqual(core.control_signature(raw,a.regions[0]),core.control_signature(out,b.regions[0]))

    def test_empty_literal_has_stable_following_control_ordinal(self):
        raw=fixture([native('Ab')+b'\x02'+native('abc')+b'\xff'])
        d=self.parse(raw);out=self.render(d,{d.units[0].key:''})
        self.assertEqual([(u.key,u.source) for u in self.parse(out).units],[('sc3:0:1','abc')])

    def test_remove_every_text_token_keeps_control_only_string(self):
        d=self.parse(fixture([b'\x02'+native('abc')+b'\xff']))
        out=self.render(d,{d.units[0].key:''})
        self.assertEqual(self.parse(out).units,())

    def test_unknown_source_code_refused(self):
        with self.assertRaises(FormatError) as e:self.parse(fixture([b'\x90\x00\xff']))
        self.assertEqual(e.exception.diagnostic.code,'unknown_character_code')

    def test_polish_unrepresentable_has_clear_error_and_no_result(self):
        d=self.parse(fixture([native('Ab')+b'\xff']))
        with self.assertRaises(FormatError) as e:self.render(d,{d.units[0].key:'łą'})
        self.assertEqual(e.exception.diagnostic.code,'unrepresentable_character')

    def test_no_space_fullwidth_or_case_normalization(self):
        c=configuration(' AaＡａ　')
        raw=fixture([native(' AＡaａ　',c)+b'\xff']);d=self.parse(raw,c)
        self.assertEqual(d.units[0].source,' AＡaａ　')
        out=self.render(d,{d.units[0].key:'　ａaＡA '},c)
        self.assertEqual(self.parse(out,c).units[0].source,'　ａaＡA ')

    def test_duplicate_unicode_equal_preserves_old_code_changed_last_policy(self):
        c=configuration('ABA')
        raw=fixture([b'\x80\x00\xff']);d=self.parse(raw,c)
        self.assertEqual(self.render(d,{d.units[0].key:'A'},c),raw)
        out=self.render(d,{d.units[0].key:'AA'},c)
        self.assertEqual(out[len(raw):],b'\x80\x02\x80\x02\xff')

    def test_opaque_pua_native_placeholder_preserves_code_order(self):
        raw=fixture([native('A\ue000b')+b'\xff']);d=self.parse(raw)
        code=0x8000+self.c['charset'].index('\ue000')
        marker='\u27e6SC3:'+format(code,'04X')+'\u27e7'
        self.assertEqual(d.units[0].source,'A'+marker+'b')
        out=self.render(d,{d.units[0].key:'abc'+marker+'A'})
        self.assertIn(code.to_bytes(2,'big'),out[len(raw):])
        self.assertEqual(self.parse(out).units[0].source,'abc'+marker+'A')

    def test_opaque_pua_cannot_remove_change_or_inject(self):
        d=self.parse(fixture([native('A\ue000b')+b'\xff']))
        for value in ['Ab','A\u27e6SC3:0000\u27e7b','A\ue000b','A\u27e6bad\u27e7b']:
            with self.subTest(value=value),self.assertRaises(FormatError):self.render(d,{d.units[0].key:value})

    def test_unknown_and_hostile_target_keys(self):
        d=self.parse(fixture([native('Ab')+b'\xff']))
        with self.assertRaises(FormatError):self.render(d,{'sc3:99:0':'Ab'})
        with self.assertRaises(FormatError):self.a.render(d,[(d.units[0].key,'Ab')],self.c)

    def test_snapshot_raw_unit_state_and_format_forgery(self):
        d=self.parse(fixture([native('Ab')+b'\xff']))
        for forged in [replace(d,raw=d.raw+b'!'),replace(d,format_id='other:sc3'),
                replace(d,units=(replace(d.units[0],source='not native'),)),replace(d,state=None)]:
            with self.subTest(forged=forged.format_id),self.assertRaises(FormatError):
                self.a.render(forged,{d.units[0].key:'abc'},self.c)

    def test_changed_config_does_not_reinterpret_document(self):
        d=self.parse(fixture([native('Ab')+b'\xff']))
        with self.assertRaises(FormatError):self.render(d,{d.units[0].key:'abc'},configuration('BAabc'))

    def test_config_callbacks_cannot_mutate_snapshot(self):
        d=self.parse(fixture([native('Ab')+b'\xff']));base=self.c
        class Mutator(Mapping):
            def __len__(self):return len(base)
            def __iter__(self):return iter(base)
            def __getitem__(self,key):
                object.__setattr__(d,'raw',d.raw+b'!')
                return base[key]
        with self.assertRaises(FormatError):self.a.render(d,{d.units[0].key:'abc'},Mutator())

    def test_target_callbacks_cannot_mutate_snapshot(self):
        d=self.parse(fixture([native('Ab')+b'\xff']));key=d.units[0].key
        class Mutator(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter([key])
            def __getitem__(self,k):
                object.__setattr__(d.units[0],'source','forged')
                return 'abc'
        with self.assertRaises(FormatError):self.a.render(d,Mutator(),self.c)

    def test_configuration_bounds_and_known_policies(self):
        for c in [{},dict(self.c,extra='x'),dict(self.c,charset=''),dict(self.c,charset='A\0B'),
                dict(self.c,charset='A\u27e6B'),dict(self.c,charset='A\ud800'),dict(self.c,charset='A'*32513),
                dict(self.c,duplicate_policy='guess'),dict(self.c,pua_policy='translate')]:
            with self.subTest(keys=list(c)),self.assertRaises(FormatError):self.parse(fixture([]),c)

    def test_cancellation_is_used_by_scan_and_render(self):
        class Cancel:
            def check(self):raise RuntimeError('owned cancellation')
        with self.assertRaisesRegex(RuntimeError,'owned cancellation'):
            Sc3Adapter(Cancel()).parse(fixture([native('Ab')+b'\xff']),self.c)

    def test_zero_slot_and_eof_empty_alias(self):
        self.assertEqual(self.parse(fixture([])).units,())
        raw=bytearray(fixture([b''],trailer=b''));d=self.parse(bytes(raw))
        self.assertEqual(d.units,())

    def test_changed_string_preserves_unrelated_eof_aliases(self):
        raw=fixture([native('Ab')+b'\xff',b''],entries=[1,0,1],trailer=b'')
        before=core.scan(raw);d=self.parse(raw)
        self.assertEqual([u.key for u in d.units],['sc3:1:0'])
        out=self.render(d,{'sc3:1:0':'abc123'})
        fresh=core.scan(out)
        self.assertEqual(fresh.index.offsets[0],len(out))
        self.assertEqual(fresh.index.offsets[2],len(out))
        self.assertEqual(fresh.index.offsets[1],len(raw))
        self.assertTrue(next(r for p,r in zip(fresh.index.strings,fresh.regions) if p.owner==0).empty_eof)
        self.assertEqual([(u.key,u.source) for u in self.parse(out).units],[('sc3:1:0','abc123')])
        self.assertEqual(out[before.index.table_end:len(raw)],raw[before.index.table_end:])


if __name__=='__main__':unittest.main()
