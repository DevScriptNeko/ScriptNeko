# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from struct import unpack_from
from unittest import TestCase
from scriptneko.sdk import FormatError
from plugins.vn_bgi.literal_runs import BgiLiteralRuns,VARIANT,OPAQUE_VARIANT
from plugins.vn_bgi.scenario import BgiScenario,SUFFIX_VARIANT
from plugins.vn_bgi import dsc
from tests.test_rewrite_bgi_grammar import compiled
from tests.test_rewrite_bgi_scenario import fixture
from tests.test_rewrite_bgi_dsc import fixture as envelope

CFG={'variant':VARIANT,'envelope':'plain'}


class BgiLiteralRunsTests(TestCase):
    def test_multiple_runs_same_pointer_grow_together_and_keep_native_separators(self):
        raw,_=compiled([(3,('Owned name',)),(3,('  Owned first\uf8f1second & third 90% fourth\ue493 <  ',)),(0x140,()),(3,('Other speaker',)),(3,('Last unchanged.',)),(0x140,()),(0x1b,())])
        c=BgiLiteralRuns()
        for native,cfg in ((raw,CFG),(envelope(raw,len(raw),len(raw)),dict(CFG,envelope='dsc1'))):
            doc=c.parse(native,cfg)
            self.assertEqual([u.source for u in doc.units],['Owned first','second','third','fourth','Last unchanged.'])
            self.assertEqual([u.speaker for u in doc.units],['Owned name']*4+['Other speaker'])
            self.assertEqual(c.render(doc,{},cfg),native)
            self.assertEqual(c.render(doc,{u.key:u.source for u in doc.units},cfg),native)
            targets={doc.units[0].key:'A much longer first part',doc.units[2].key:'A longer third part',doc.units[-1].key:'The ordinary message also grows.'}
            updated=c.render(doc,targets,cfg);after=c.parse(updated,cfg)
            self.assertEqual([(u.key,u.source,u.speaker) for u in after.units],[(u.key,targets.get(u.key,u.source),u.speaker) for u in doc.units])
            message=doc.state.messages[0];script=dsc.decode(updated).data if cfg['envelope']=='dsc1' else updated
            pointer=doc.state.inner.state.code_base+unpack_from('<i',script,message.operand)[0]
            end=script.index(0,pointer)
            self.assertEqual(script[pointer:end],'  A much longer first part\uf8f1second & A longer third part 90% fourth\ue493 <  '.encode('cp932'))
            allowed={message.operand+i for i in range(4)}|{doc.state.inner.state.spans[0].operand+i for i in range(4)}
            self.assertTrue(all(script[i]==v for i,v in enumerate(raw) if i not in allowed))

    def test_unknown_control_tag_placeholder_and_undecodable_stay_opaque(self):
        messages=['Text\nother','Text\x15other','Text\x06other','Text <B>other</B>','Text [font option]','Text %s other','Text &name other','Text $var other','Text\ue494other','90%','Good 90% prose','A & B']
        raw,_=fixture(messages);doc=BgiLiteralRuns().parse(raw,CFG)
        self.assertEqual([u.source for u in doc.units],['Good','prose','A','B'])
        self.assertEqual(doc.state.opaque_messages,10)
        bad=raw.replace(b'Text %s other',b'\xf5 ext other  ')
        with self.assertRaises(FormatError):BgiLiteralRuns().parse(bad,CFG)
        cfg=dict(CFG,variant=OPAQUE_VARIANT);doc=BgiLiteralRuns().parse(bad,cfg)
        self.assertEqual([u.source for u in doc.units],['Good','prose','A','B'])

    def test_legacy_unchanged_and_targets_cannot_supply_separators(self):
        raw,_=fixture(['Good\ue493other','Ordinary <']);c=BgiLiteralRuns();doc=c.parse(raw,CFG)
        self.assertEqual([u.source for u in BgiScenario().parse(raw,dict(CFG,variant=SUFFIX_VARIANT)).units],['Ordinary'])
        for text in ('Invalid%','Invalid&','Invalid\ue493','Invalid\n','Invalid<','Unrepresentable\u017a',''):
            with self.subTest(text=text),self.assertRaises(FormatError):c.render(doc,{doc.units[0].key:text},CFG)
        with self.assertRaises(FormatError):c.render(replace(doc,state=None),{},CFG)

    def test_branch_entry_cannot_acquire_literal_or_speaker(self):
        raw,_=compiled([(1,(16,)),(3,('Owned\ue493part',)),(0x140,()),(0x1b,())])
        self.assertEqual(BgiLiteralRuns().parse(raw,CFG).units,())

    def test_callbacks_cannot_mutate_snapshot(self):
        raw,_=fixture(['Owned\ue493part']);c=BgiLiteralRuns();doc=c.parse(raw,CFG)
        class Evil(dict):
            def items(self):
                object.__setattr__(doc,'state',None)
                return super().items()
        with self.assertRaises(FormatError):c.render(doc,Evil(),CFG)
