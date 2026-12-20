# SPDX-License-Identifier: GPL-3.0-only
from struct import pack
from unittest import TestCase
from dataclasses import replace
from scriptneko.sdk import FormatError
from plugins.vn_unity_container.investigations_qualified_text import InvestigationsQualifiedText,VARIANT,native,whole_spans
from plugins.vn_unity_container.investigations_text import records,row_words,SPT_MASK,GK1_CONTROL


def asset(body):
    name=b'Owned-script';head=pack('<i',len(name))+name;head+=bytes(-len(head)%4)
    result=head+pack('<i',len(body))+body;return result+bytes(-len(result)%4)+b'\0'*4


def fixture(game):
    a=list(map(ord,'Owned first line'));b=list(map(ord,'Owned second line'))
    if game=='gk1':
        words=a+[GK1_CONTROL,0x11,*range(14)]+b
        return asset(pack('<I4I',1,123,456,789,len(words))+b''.join(pack('<I',w) for w in words))
    words=[0xE2B0,7]+a+[0xE901]+b
    return asset(b' TPS'+pack('<4HIH',0x100,1,0,SPT_MASK,22,len(words))+pack('<I',0)+b''.join(pack('<H',w^SPT_MASK) for w in words)+pack('<H',SPT_MASK))


class QualifiedInvestigationsText(TestCase):
    def test_complete_record_noop_growth_and_opaque_commands(self):
        codec=InvestigationsQualifiedText()
        for game in ('gk1','gk2'):
            config={'variant':VARIANT,'game':game};raw=fixture(game);doc=codec.parse(raw,config)
            self.assertEqual(len(doc.units),2);self.assertTrue(all(u.speaker is None for u in doc.units))
            self.assertEqual(codec.render(doc,{},config),raw)
            targets={unit.key:'Owned longer translation '+str(index) for index,unit in enumerate(doc.units)}
            edited=codec.render(doc,targets,config);fresh=codec.parse(edited,config)
            self.assertEqual([u.source for u in fresh.units],list(targets.values()))
            before=native(raw);after=native(edited);self.assertEqual(before.prefix,after.prefix);self.assertEqual(before.suffix,after.suffix)
            oldwords=row_words(before.body,records(before.body,game)[0],game)
            newwords=row_words(after.body,records(after.body,game)[0],game)
            marker=GK1_CONTROL if game=='gk1' else 0xE901
            self.assertIn(marker,newwords)
            if game=='gk1':self.assertEqual(newwords[newwords.index(marker):newwords.index(marker)+16],oldwords[oldwords.index(marker):oldwords.index(marker)+16])

    def test_unknown_commands_control_injection_and_snapshot_mutation_rejected(self):
        codec=InvestigationsQualifiedText();config={'variant':VARIANT,'game':'gk2'};raw=fixture('gk2');doc=codec.parse(raw,config)
        for target in ('Bad\ue101control','No\0nul'):
            with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:target},config)
        with self.assertRaises(FormatError):whole_spans((ord('A'),0xE777),'gk2')
        with self.assertRaises(FormatError):codec.render(replace(doc,units=()),{},config)
        class PretendUnchanged:
            def __eq__(self,_):raise AssertionError('Foreign translation comparison must never run')
            def __ne__(self,_):raise AssertionError('Foreign translation comparison must never run')
        with self.assertRaises(FormatError):codec.render(doc,{doc.units[0].key:PretendUnchanged()},config)
