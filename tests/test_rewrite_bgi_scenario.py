# SPDX-License-Identifier: GPL-3.0-only
"""Owned V1 bytecode and message pointers; no original script or engine code."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from plugins.vn_bgi import dsc, scenario
from plugins.vn_bgi.dsc_archive import BgiArc20Dsc1Codec
from scriptneko.sdk import (Cancellation, CodecRef, FormatError, GameAssetRule,
    GameProfile, GameSource, NativePackageContext, PluginError)
from tests.test_rewrite_bgi_cbg1 import own_archive
from tests.test_rewrite_bgi_dsc import ARC, fixture as dsc_fixture

PLAIN={'variant':scenario.VARIANT,'envelope':'plain'}


def fixture(messages=None, *, shared_name=False):
    messages=['\u3000Owned first. ','Owned second.']if messages is None else messages
    body=struct.pack('<I',1)+b'owned\0'+struct.pack('<I',0)
    padding=(-(28+4+len(body)))%16
    header=scenario.MAGIC+struct.pack('<I',4+len(body)+padding)+body+bytes(padding)
    code=bytearray();references=[];message_operands=[];calls=[]
    def op(value,*args):
        start=len(code);code.extend(struct.pack('<I',value))
        if args:code.extend(struct.pack('<'+'i'*len(args),*args))
        return start
    branch=op(1,0);op(0x16)
    debug=op(0x7f,0,1);references.append((debug+4,b'Owned debug filename'))
    name=messages[0]if shared_name else'Owned speaker'
    for message in messages:
        for value in (1,1,0):op(0,value)
        offset=op(3,0);references.append((offset+4,name.encode('cp932')))
        offset=op(3,0);references.append((offset+4,message.encode('cp932')));message_operands.append(offset+4)
        calls.append(op(0x140))
    terminal=op(0x1b);struct.pack_into('<i',code,branch+4,terminal)
    pool=bytearray();addresses={}
    for operand,value in references:
        if value not in addresses:
            addresses[value]=len(code)+len(pool);pool.extend(value+b'\0')
        struct.pack_into('<i',code,operand,addresses[value])
    raw=header+code+pool
    return raw,{'base':len(header),'padding_start':len(header)-padding,'branch_operand':len(header)+4,
                'operands':[len(header)+offset for offset in message_operands],'calls':calls,'code_bytes':len(code)}


class BgiScenarioTests(unittest.TestCase):
    def setUp(self):self.adapter=scenario.BgiScenario()

    def test_plain_and_dsc_snapshot_units_and_exact_noops(self):
        raw,_=fixture()
        for config,native in ((PLAIN,raw),(scenario.CONFIG,dsc_fixture(raw,len(raw),len(raw)))):
            with self.subTest(envelope=config['envelope']):
                document=self.adapter.parse(native,config)
                self.assertEqual([unit.source for unit in document.units],['Owned first.','Owned second.'])
                self.assertTrue(all(unit.speaker == 'Owned speaker' for unit in document.units))
                self.assertEqual(self.adapter.render(document,{},config),native)
                self.assertEqual(self.adapter.render(document,{unit.key:unit.source for unit in document.units},config),native)

    def test_append_patches_only_selected_operand_and_preserves_aliased_name(self):
        raw,meta=fixture(['Aliased source.','Aliased source.'],shared_name=True)
        document=self.adapter.parse(raw,PLAIN)
        changed=self.adapter.render(document,{document.units[0].key:'First translation.',document.units[1].key:'Other translation.'},PLAIN)
        patched=set()
        for offset in meta['operands']:patched.update(range(offset,offset+4))
        self.assertTrue(all(changed[n]==value for n,value in enumerate(raw)if n not in patched))
        self.assertGreater(len(changed),len(raw))
        self.assertEqual([unit.source for unit in self.adapter.parse(changed,PLAIN).units],['First translation.','Other translation.'])
        self.assertIn(b'Aliased source.\0',changed)

    def test_native_prefix_suffix_spaces_remain_literal(self):
        raw,meta=fixture(['\u3000 Owned. \u3000'])
        document=self.adapter.parse(raw,PLAIN)
        changed=self.adapter.render(document,{document.units[0].key:'Changed.'},PLAIN)
        at=meta['base']+struct.unpack_from('<i',changed,meta['operands'][0])[0]
        self.assertEqual(changed[at:],('\u3000 Changed. \u3000').encode('cp932')+b'\0')

    def test_markup_escape_format_and_control_messages_are_opaque(self):
        messages=['Owned literal.','<ruby>opaque','A&B','[opaque]','Escape\\n','Format%1','Line\nBreak']
        raw,_=fixture(messages);document=self.adapter.parse(raw,PLAIN)
        self.assertEqual([unit.source for unit in document.units],['Owned literal.'])
        self.assertEqual(document.state.opaque_messages,6)

    def test_unknown_keys_control_injection_spacing_and_cp932_loss_refused(self):
        raw,_=fixture();document=self.adapter.parse(raw,PLAIN);key=document.units[0].key
        for text in ('', ' Leading','Trailing ','New\ncommand','<script>','[ruby]','A&B','%x','\u0105'):
            with self.subTest(text=text),self.assertRaises(FormatError):self.adapter.render(document,{key:text},PLAIN)
        with self.assertRaises(FormatError):self.adapter.render(document,{'unknown':'Owned'},PLAIN)

    def test_unknown_opcode_or_truncated_instruction_is_not_guessed(self):
        raw,meta=fixture();changed=bytearray(raw);struct.pack_into('<I',changed,meta['base'],0xffffffff)
        with self.assertRaises(FormatError):self.adapter.parse(bytes(changed),PLAIN)
        with self.assertRaises(FormatError):self.adapter.parse(raw[:meta['base']+4],PLAIN)

    def test_code_targets_require_real_instruction_starts(self):
        raw,meta=fixture()
        for target in (-1,1,2**30):
            changed=bytearray(raw);struct.pack_into('<i',changed,meta['branch_operand'],target)
            with self.subTest(target=target),self.assertRaises(FormatError):self.adapter.parse(bytes(changed),PLAIN)

    def test_string_targets_cannot_enter_header_code_or_leave_native_pool(self):
        raw,meta=fixture()
        for target in (-1,0,len(raw),2**30):
            changed=bytearray(raw);struct.pack_into('<i',changed,meta['operands'][0],target)
            with self.subTest(target=target),self.assertRaises(FormatError):self.adapter.parse(bytes(changed),PLAIN)
        with self.assertRaises(FormatError):self.adapter.parse(raw[:-1],PLAIN)

    def test_header_extent_names_and_nonzero_alignment_fail(self):
        raw,meta=fixture();cases=[b'X'+raw[1:]]
        for length in (0,1,2**30):
            changed=bytearray(raw);struct.pack_into('<I',changed,28,length);cases.append(bytes(changed))
        changed=bytearray(raw);changed[meta['padding_start']]=1;cases.append(bytes(changed))
        for changed in cases:
            with self.subTest(size=len(changed)),self.assertRaises(FormatError):self.adapter.parse(changed,PLAIN)

    def test_branch_directly_into_message_call_keeps_that_call_opaque(self):
        raw,meta=fixture(['Owned message.']);changed=bytearray(raw)
        struct.pack_into('<i',changed,meta['branch_operand'],meta['calls'][0])
        self.assertEqual(self.adapter.parse(bytes(changed),PLAIN).units,())

    def test_forced_public_private_and_api_mutations_are_refused(self):
        raw,_=fixture();document=self.adapter.parse(raw,PLAIN)
        forged=[replace(document,api_version=True),replace(document,format_id='other'),
                replace(document,state=replace(document.state,code_base=True)),
                replace(document,units=(replace(document.units[0],source='Other'),)+document.units[1:])]
        for value in forged:
            with self.subTest(value=value.api_version),self.assertRaises(FormatError):self.adapter.render(value,{},PLAIN)

    def test_mapping_callbacks_cannot_replace_checked_native_bytes(self):
        raw,_=fixture();document=self.adapter.parse(raw,PLAIN);key=document.units[0].key
        class Hostile(Mapping):
            def items(self):
                object.__setattr__(document,'raw',b'Forged public native bytes')
                return [(key,'Changed literal.')]
            def __iter__(self):return iter((key,))
            def __len__(self):return 1
            def __getitem__(self,value):return'Changed literal.'
        output=self.adapter.render(document,Hostile(),PLAIN)
        self.assertTrue(output.startswith(scenario.MAGIC))
        self.assertEqual(self.adapter.parse(output,PLAIN).units[0].source,'Changed literal.')

    def test_cancellation_and_document_unit_budgets_are_effective(self):
        raw,_=fixture()
        with self.assertRaises(PluginError):scenario.BgiScenario(Cancellation(lambda:True)).parse(raw,PLAIN)
        with patch.object(scenario,'MAX_UNITS',1),self.assertRaises(FormatError):self.adapter.parse(raw,PLAIN)
        with patch.object(scenario,'MAX_BYTES',32),self.assertRaises(FormatError):self.adapter.parse(raw,PLAIN)

    def test_owned_public_host_dialogue_import_noop_edit_and_native_export(self):
        from scriptneko.formats import FormatRegistry
        from scriptneko.game_assets import GameAssetRegistry
        from scriptneko.game_assets.workspace import create_workspace,export_workspace
        script,_=fixture(['Owned dialogue.']);native=dsc_fixture(script,len(script),len(script))
        opaque=dsc_fixture(b'Owned opaque',12,12)
        raw=own_archive([('owned',native),('opaque',opaque)])
        assets,formats=GameAssetRegistry(),FormatRegistry();assets.register_archive_codec(BgiArc20Dsc1Codec());formats.register(self.adapter)
        profile=GameProfile('owned:bgi1','1.0.0','Owned','BGI','Synthetic',
            (GameSource('owned.arc',CodecRef(BgiArc20Dsc1Codec.codec_id,'1.0.0',ARC),
             (GameAssetRule('owned','dialogue',CodecRef(self.adapter.format_id,'1.0.0',scenario.CONFIG)),),sha256(raw).hexdigest()),))
        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-bgi1-host-')as directory:
            root=Path(directory);workspace=create_workspace({'owned.arc':BytesIO(raw)},profile,root/'workspace',assets,formats,
                context=NativePackageContext('en','en'),reserve_bytes=0)
            untouched=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((untouched.root/'owned.arc').read_bytes(),raw)
            document=self.adapter.parse(native,scenario.CONFIG);changed=self.adapter.render(document,{document.units[0].key:'Changed dialogue.'},scenario.CONFIG)
            asset=workspace.manifest['assets'][0]
            edited=export_workspace(workspace.root,root/'edited',assets,formats,
                document_replacements={asset['document_path']:changed},reserve_bytes=0)
            output=(edited.root/'owned.arc').read_bytes();codec=BgiArc20Dsc1Codec();index=codec.inspect(BytesIO(output),ARC);sink=BytesIO()
            codec.read_member(BytesIO(output),index,index.members[0].key,sink,ARC)
            self.assertEqual(self.adapter.parse(sink.getvalue(),scenario.CONFIG).units[0].source,'Changed dialogue.')


if __name__=='__main__':unittest.main()
