# SPDX-License-Identifier: GPL-3.0-only
"""Original bilingual WH text only; no native Ciconia bytes or game access."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from plugins.vn_ponscripter.ciconia_scenario import CiconiaXor84Scenario as Codec, CONFIG
from scriptneko.sdk import FormatError,PluginContext,SingleFileArchiveCodec,CodecRef,GameAssetRule,GameSource,GameProfile,NativePackageContext
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.game_patches.delta import encode,decode


def serialized(plain):return bytes(value^0x84 for value in plain)


def plain():
    return ('\ufeff*define\r\ntextgosub *owned_handler\r\n; original synthetic comments\r\n'
        '*owned_label\r\nlangjp^原文の例^\\\r\nlangen^Owned first#literal!w80Second^@^Third^\\\r\n'
        'lsp 1,"Opaque UI argument",0,0\r\n').encode('utf-8')


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.a=Codec();self.f=FormatRegistry();self.f.register(self.a)
        self.raw=serialized(plain());self.d=self.f.parse(self.a.format_id,self.raw,CONFIG)

    def test_exact_native_parse_config_public_registration_and_noops(self):
        self.assertIsNone(self.a.validate_config(CONFIG))
        context=PluginContext('vn_ponscripter');context.register_format(self.a)
        self.assertEqual(set(context.formats),{self.a.format_id})
        self.assertEqual([u.source for u in self.d.units],['Owned first#literal','Second','Third'])
        self.assertEqual(self.a.render(self.d,{},CONFIG),self.raw)
        targets={u.key:u.source for u in self.d.units}
        self.assertEqual(self.f.render(self.d,targets,CONFIG),self.raw)
        self.assertEqual(serialized(self.raw),plain())

    def test_changed_length_unicode_retains_opaque_commands_Japanese_and_controls(self):
        u=self.d.units[1];value='Changed longer Żółć 日本語'
        out=self.f.render(self.d,{u.key:value},CONFIG)
        expected=plain().replace(b'Second',value.encode())
        self.assertEqual(out,serialized(expected))
        self.assertEqual(serialized(out),expected)
        self.assertEqual([x.source for x in self.f.parse(self.a.format_id,out,CONFIG).units],
            ['Owned first#literal',value,'Third'])

    def test_empty_literal_keeps_following_keys(self):
        first,second,third=self.d.units
        out=self.f.render(self.d,{first.key:''},CONFIG)
        self.assertEqual([(u.key,u.source) for u in self.f.parse(self.a.format_id,out,CONFIG).units],
            [(second.key,second.source),(third.key,third.source)])

    def test_controls_newlines_boundary_spacing_and_invalid_unicode_refused(self):
        for value in ['injected^','@','\\','!w500','{%x}',' x','x ','x\nnew','#ff0000red','\ud800']:
            with self.subTest(value=repr(value)),self.assertRaises(FormatError):
                self.f.render(self.d,{self.d.units[0].key:value},CONFIG)

    def test_plain_or_other_serialization_is_not_an_autodetection_route(self):
        for raw in [plain(),bytes(v^1 for v in plain()),b'\xff']:
            with self.subTest(size=len(raw)),self.assertRaises(FormatError):self.a.parse(raw,CONFIG)

    def test_unknown_config_key_or_transform_parameter_refused(self):
        for config in [{},{'variant':'guess'},dict(CONFIG,key='secret'),dict(CONFIG,encoding='utf-8'),{'variant':1}]:
            with self.subTest(config=config),self.assertRaises(FormatError):self.a.parse(self.raw,config)

    def test_native_plain_digest_and_unit_snapshot_forgeries_refused(self):
        candidates=[replace(self.d,raw=self.raw+b'!'),replace(self.d,format_id='other:format'),
            replace(self.d,state=None),replace(self.d,state=replace(self.d.state,plain_digest='0'*64)),
            replace(self.d,units=(replace(self.d.units[0],source='forged'),*self.d.units[1:]))]
        for d in candidates:
            with self.subTest(identity=d.format_id),self.assertRaises(FormatError):self.a.render(d,{self.d.units[0].key:'Changed'},CONFIG)

    def test_missing_native_state_and_unit_fields_are_typed(self):
        for object_name,field in [('state','native_digest'),('document','raw'),('unit','source')]:
            d=self.a.parse(self.raw,CONFIG)
            obj=d.state if object_name=='state' else d.units[0] if object_name=='unit' else d
            object.__delattr__(obj,field)
            with self.subTest(field=field),self.assertRaises(FormatError) as caught:
                self.a.render(d,{},CONFIG)
            self.assertEqual(caught.exception.diagnostic.code,'snapshot')

    def test_wrong_gender_type_does_not_execute_equality_callback(self):
        class Hostile:
            def __eq__(self,other):raise AssertionError('Custom equality must not run')
        d=self.a.parse(self.raw,CONFIG);object.__setattr__(d.units[0],'gender',Hostile())
        with self.assertRaises(FormatError):self.a.render(d,{},CONFIG)

    def test_hostile_config_callback_cannot_mutate_native_snapshot(self):
        d=self.d
        class Hostile(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter(['variant'])
            def __getitem__(self,key):object.__setattr__(d,'raw',d.raw+b'!');return CONFIG[key]
        with self.assertRaises(FormatError):self.a.render(d,{d.units[0].key:'Changed'},Hostile())

    def test_hostile_target_callback_cannot_mutate_native_snapshot(self):
        d=self.d;key=d.units[0].key
        class Hostile(Mapping):
            def __len__(self):return 1
            def __iter__(self):return iter([key])
            def __getitem__(self,key):object.__setattr__(d.state,'plain_digest','0'*64);return 'Changed'
        with self.assertRaises(FormatError):self.a.render(d,Hostile(),CONFIG)

    def test_duplicate_or_unknown_mapping_keys_refused(self):
        key=self.d.units[0].key
        class Duplicate(Mapping):
            def __len__(self):return 2
            def __iter__(self):return iter([key,key])
            def __getitem__(self,key):return 'Changed'
        with self.assertRaises(FormatError):self.a.render(self.d,Duplicate(),CONFIG)
        with self.assertRaises(FormatError):self.a.render(self.d,{'foreign':'Changed'},CONFIG)

    def test_cancellation_and_immutable_native_size_contract(self):
        class Cancel:
            def check(self):raise InterruptedError('owned cancellation')
        with self.assertRaises(InterruptedError):Codec(Cancel()).parse(self.raw,CONFIG)
        for raw in [bytearray(self.raw),memoryview(self.raw),'not bytes']:
            with self.assertRaises(FormatError):self.a.parse(raw,CONFIG)


class ActualHostTests(unittest.TestCase):
    def test_actual_FileIO_native_import_noop_edit_fresh_delta_and_cleanup(self):
        with tempfile.TemporaryDirectory(prefix='owned-ciconia-public-') as temporary:
            root = Path(temporary)
            raw=serialized(plain());path=root/'source.dat';path.write_bytes(raw)
            a=Codec();formats=FormatRegistry();formats.register(a)
            assets=GameAssetRegistry();archive=SingleFileArchiveCodec('vn_ponscripter:loose');assets.register_archive_codec(archive)
            def profile(digest):
                return GameProfile('vn_ponscripter:owned-ciconia','1.0.0','Owned Ciconia script wrapper','Owned fixed serialization','Generated fixtures only',(
                    GameSource('pscript.dat',CodecRef(archive.codec_id,archive.version,{'member_name':'pscript.dat'}),
                        (GameAssetRule('pscript.dat','dialogue',CodecRef(a.format_id,a.version,CONFIG)),),digest),))
            source_hash=sha256(raw).hexdigest()
            with path.open('rb',buffering=0) as source:
                workspace=create_workspace({'pscript.dat':source},profile(source_hash),root/'workspace',assets,formats,
                    context=NativePackageContext('en','en'),import_kinds=['dialogue'],reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']),1)
            asset=workspace.manifest['assets'][0]
            noop=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
            self.assertEqual((noop.root/'pscript.dat').read_bytes(),raw)
            d=a.parse(raw,CONFIG);out=a.render(d,{d.units[1].key:'Owned changed longer'},CONFIG)
            edited=export_workspace(workspace.root,root/'edited',assets,formats,
                document_replacements={asset['document_path']:out},reserve_bytes=0)
            self.assertEqual((edited.root/'pscript.dat').read_bytes(),out)
            with (edited.root/'pscript.dat').open('rb',buffering=0) as source:
                fresh=create_workspace({'pscript.dat':source},profile(sha256(out).hexdigest()),root/'fresh',assets,formats,
                    context=NativePackageContext('en','en'),import_kinds=['dialogue'],reserve_bytes=0)
            again=(fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes()
            self.assertEqual(a.parse(again,CONFIG).units,a.parse(out,CONFIG).units)
            payload,applied=BytesIO(),BytesIO()
            encode(BytesIO(raw),BytesIO(out),payload,original_size=len(raw),output_size=len(out))
            decode(BytesIO(raw),BytesIO(payload.getvalue()),applied,original_size=len(raw),output_size=len(out))
            self.assertEqual(applied.getvalue(),out)
            self.assertEqual(path.read_bytes(),raw)


if __name__=='__main__':unittest.main()
