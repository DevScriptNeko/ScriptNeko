# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import unpack_from
from unittest import TestCase

from plugins.vn_bgi import scenario
from plugins.vn_bgi.dsc import decode as decode_dsc
from scriptneko.sdk import FormatError
from tests.test_rewrite_bgi_grammar import compiled
from tests.test_rewrite_bgi_scenario import fixture,PLAIN
from tests.test_rewrite_bgi_dsc import fixture as envelope

CONFIG={'variant':scenario.SUFFIX_VARIANT,'envelope':'plain'}


class BgiOpaqueSuffixTests(TestCase):
    def setUp(self):
        self.codec=scenario.BgiScenario()

    def test_prefix_grows_and_entire_native_suffix_is_immutable(self):
        raw,meta=fixture(['\u3000Owned prefix.\u3000 < <  ','Unchanged.'])
        for native,config in ((raw,CONFIG),(envelope(raw,len(raw),len(raw)),dict(CONFIG,envelope='dsc1'))):
            doc=self.codec.parse(native,config)
            self.assertEqual([u.source for u in doc.units],['Owned prefix.','Unchanged.'])
            self.assertEqual(doc.state.spans[0].suffix,'\u3000 < <  '.encode('cp932'))
            self.assertEqual(self.codec.render(doc,{},config),native)
            self.assertEqual(self.codec.render(doc,{u.key:u.source for u in doc.units},config),native)
            target=self.codec.render(doc,{doc.units[0].key:'A substantially longer owned prefix.'},config)
            changed=self.codec.parse(target,config)
            self.assertEqual(changed.units[0].source,'A substantially longer owned prefix.')
            self.assertEqual(changed.state.spans[0].suffix,doc.state.spans[0].suffix)
            self.assertEqual(changed.units[1].source,'Unchanged.')
            self.assertEqual(changed.units[0].speaker,doc.units[0].speaker)
            script=decode_dsc(target).data if config['envelope']=='dsc1' else target
            positions=set(range(doc.state.spans[0].operand,doc.state.spans[0].operand+4))
            self.assertTrue(all(script[n]==value for n,value in enumerate(raw) if n not in positions))
            pointer=doc.state.code_base+unpack_from('<i',script,doc.state.spans[0].operand)[0]
            self.assertEqual(script[pointer:], '\u3000A substantially longer owned prefix.\u3000 < <  '.encode('cp932')+b'\0')

    def test_legacy_variants_remain_strict_and_cannot_render_suffix_snapshot(self):
        raw,_=fixture(['Owned <','Unchanged.'])
        suffix_doc=self.codec.parse(raw,CONFIG)
        for variant in (scenario.VARIANT,scenario.OPAQUE_VARIANT):
            config=dict(PLAIN,variant=variant)
            self.assertEqual([u.source for u in self.codec.parse(raw,config).units],['Unchanged.'])
            with self.assertRaises(FormatError):self.codec.render(suffix_doc,{},config)

    def test_unknown_inline_controls_and_suffix_without_prose_remain_opaque(self):
        messages=['Owned <B','Inline < operand','Owned %s <','Owned\n <','<<<','\u3000 < ','Owned > <','Good <']
        raw,_=fixture(messages)
        doc=self.codec.parse(raw,CONFIG)
        self.assertEqual([u.source for u in doc.units],['Good'])
        self.assertEqual(doc.state.opaque_messages,7)
        raw,_=fixture(['Good'+'<'*(scenario.MAX_OPAQUE_SUFFIX+1)])
        self.assertEqual(self.codec.parse(raw,CONFIG).units,())

    def test_targets_cannot_introduce_controls_or_non_cp932_text(self):
        raw,_=fixture(['Owned <']);doc=self.codec.parse(raw,CONFIG)
        for value in ('Changed<','Changed\n','Changed%s','Changed&','changed \u017a',''):
            with self.subTest(value=value),self.assertRaises(FormatError):
                self.codec.render(doc,{doc.units[0].key:value},CONFIG)
        with self.assertRaises(FormatError):
            self.codec.render(replace(doc,state=replace(doc.state,spans=())),{},CONFIG)

    def test_opaque_source_variant_does_not_decode_invalid_pool_entries(self):
        raw,_=fixture(['Owned <','Other message'])
        raw=raw.replace(b'Other message',b'\xf5 ther messag')
        with self.assertRaises(FormatError):self.codec.parse(raw,CONFIG)
        config=dict(CONFIG,variant=scenario.OPAQUE_SUFFIX_VARIANT)
        doc=self.codec.parse(raw,config)
        self.assertEqual([u.source for u in doc.units],['Owned'])
        changed=self.codec.render(doc,{doc.units[0].key:'Changed'},config)
        self.assertIn(b'\xf5 ther messag',changed)
        self.assertEqual(self.codec.parse(changed,config).state.spans[0].suffix,b' <')

    def test_branch_entry_and_nonliteral_name_do_not_acquire_guessed_context(self):
        raw,_=compiled([(3,('Name<',)),(3,('Owned <',)),(0x140,()),(0x1b,())])
        self.assertIsNone(self.codec.parse(raw,CONFIG).units[0].speaker)
        raw,_=compiled([(1,(16,)),(3,('Owned <',)),(0x140,()),(0x1b,())])
        self.assertEqual(self.codec.parse(raw,CONFIG).units,())
