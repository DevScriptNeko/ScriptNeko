"""Owned synthetic checks for fault profiles and bounded Ren'Py formats."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
import struct
import zlib
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
PLUGINS=Path(os.environ.get('SCRIPTNEKO_TEST_PLUGIN_DIR', ROOT/'plugins')).resolve()
sys.path[:0]=[str(ROOT/'src'),str(ROOT)]
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path, use_staged_plugins
use_staged_plugins()
from plugin_manifest import validate_manifest
from plugin_manager import PluginManager
from plugins.vn_renpy_container.plugin import setup
from scriptneko.sdk import GameAssetError,NativePackageContext,PluginContext,profile_to_dict
from scriptneko.game_assets.registry import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS,read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources,profile_capabilities
from scriptneko.formats.registry import FormatRegistry
from scriptneko.game_patches.delta import encode,decode
from plugins.vn_renpy_container.compiled import RPC2_VARIANT, LEGACY_VARIANT
from plugins.vn_renpy_container.compiled_editable import EditableCompiledRpycLiterals
from scriptneko.sdk import FormatError

def text(value):
    raw=value.encode('utf-8')
    return b'X'+struct.pack('<I',len(raw))+raw

def binary(value):
    return b'U'+bytes([len(value)])+value

def mapping(values):
    return b'}('+b''.join(binary(k.encode('ascii'))+v for k,v in values)+b'u'

def say(value):
    return b'crenpy.ast\nSay\n)\x81N'+mapping([('what',value),('who',binary(b'owned'))])+b'\x86b'

def document_fixture(records, variant):
    payload=b'\x80\x02'+mapping([('version', b'J'+struct.pack('<i',5003000)),('key',binary(b'unlocked'))])+b']('+b''.join(records)+b'e\x86.'
    active=zlib.compress(payload)
    if variant==LEGACY_VARIANT:
        return active+b'OWNED-SOURCE-MD5'
    inactive=zlib.compress(payload)
    return (b'RENPY RPC2'+struct.pack('<III',1,46,len(inactive))+struct.pack('<III',2,46+len(inactive),len(active))+bytes(12)+inactive+active+b'OWNED-SOURCE-MD5')

def archive_fixture(files):
    from plugins.vn_renpy_container.data_vm import encode_index
    body, entries=bytearray(), []
    for name, blob in files:
        entries.append((name,34+len(body),len(blob)))
        body+=blob
    index=34+len(body)
    return f'RPA-3.0 {index:016x} 00000000\n'.encode('ascii')+body+zlib.compress(encode_index(entries,0,protocol=2))

VARIANT='rpyc-fault-6.99.13-observed-unlocked-literals-v1'
PACKAGES=('profile_fault_one_dialogue','profile_fault_two_dialogue')
PROFILE_SHA256={
    'profile_fault_one_dialogue':'6dd76af47c3237f6ce208fc0b82880a79d0f3e3299439c17d1e393c719fff11d',
    'profile_fault_two_dialogue':'e9a90bba555f6da29ad9842e232dee4e3fb874175d831ecf7f8f9298112ee267',
}

class ProfileTests(unittest.TestCase):
    def setUp(self):
        context=PluginContext('vn_renpy_container');setup(context)
        self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():self.assets.register_archive_codec(codec)
        for adapter in context.formats.values():self.formats.register(adapter)

    def test_manifests_catalog_provider_and_exact_scope(self):
        manager=PluginManager(PLUGINS)
        self.addCleanup(manager.shutdown)
        self.assertEqual(manager.discovery_errors,[])
        self.assertTrue(set(PACKAGES).issubset(manager.records))
        provider=json.loads((plugin_path(PLUGINS, 'vn_renpy_container') / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(provider);self.assertGreaterEqual(tuple(map(int,provider['version'].split('.'))),(1,8,0));self.assertFalse(provider['enabled_by_default'])
        for i,pid in enumerate(PACKAGES):
            folder=plugin_path(PLUGINS, pid)
            manifest=json.loads((folder/'plugin.json').read_text(encoding='utf-8'))
            self.assertEqual(sha256((folder/'profiles.json').read_bytes()).hexdigest(),PROFILE_SHA256[pid])
            validate_manifest(manifest);self.assertFalse(manager.enabled(pid))
            self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
            profile=read_profile_bundle(folder,manifest)[0]
            Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))).validate(profile_to_dict(profile))
            catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
            self.assertEqual({k:catalog[k] for k in HEADER_FIELDS},{k:getattr(profile,k) for k in HEADER_FIELDS})
            self.assertEqual(len(profile.sources[0].rules),(4,2)[i])
            self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({'game/archive.rpa':BytesIO(b'owned unrelated source')},profile,self.assets,
                                context=NativePackageContext('und','und'))
            self.assertEqual(error.exception.code,'source_fingerprint')

    def test_owned_host_noop_edit_fresh_and_delta(self):
        for pid in PACKAGES:
            with self.subTest(profile=pid),tempfile.TemporaryDirectory(prefix='owned-fault-profile-') as folder:
                package=plugin_path(PLUGINS, pid)
                manifest=json.loads((package/'plugin.json').read_text(encoding='utf-8'))
                profile=read_profile_bundle(package,manifest)[0]
                names=[rule.pattern for rule in profile.sources[0].rules]
                docs=[(name,document_fixture([say(text('Owned fixture '+str(i)))],VARIANT)) for i,name in enumerate(names)]
                raw=archive_fixture(docs+[('opaque.bin',b'Owned unrelated bytes')])
                source=replace(profile.sources[0],sha256=sha256(raw).hexdigest())
                profile=replace(profile,sources=(source,))
                root=Path(folder)
                context=NativePackageContext('und','und')
                work=create_workspace({'game/archive.rpa':BytesIO(raw)},profile,root/'work',self.assets,self.formats,
                                      context=context,import_kinds=['dialogue'],reserve_bytes=0)
                self.assertEqual(len(work.manifest['assets']),len(names))
                noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
                self.assertEqual((noop.root/'game/archive.rpa').read_bytes(),raw)
                item=work.manifest['assets'][0]
                rule=source.rules[0];adapter=self.formats.get(rule.codec.codec_id);cfg=dict(rule.codec.config)
                document=adapter.parse((work.root/item['document_path']).read_bytes(),cfg)
                replacement=adapter.render(document,{document.units[0].key:'Owned changed'},cfg)
                changed=export_workspace(work.root,root/'changed',self.assets,self.formats,
                         document_replacements={item['document_path']:replacement},reserve_bytes=0)
                output=(changed.root/'game/archive.rpa').read_bytes()
                fresh_source=replace(source,sha256=sha256(output).hexdigest())
                fresh=create_workspace({'game/archive.rpa':BytesIO(output)},replace(profile,sources=(fresh_source,)),
                    root/'fresh',self.assets,self.formats,context=context,import_kinds=['dialogue'],reserve_bytes=0)
                self.assertEqual(len(fresh.manifest['assets']),len(names))
                match=next(x for x in fresh.manifest['assets'] if x['member_key']==item['member_key'])
                self.assertEqual(adapter.parse((fresh.root/match['document_path']).read_bytes(),cfg).units[0].source,'Owned changed')
                delta,applied=BytesIO(),BytesIO()
                encode(BytesIO(raw),BytesIO(output),delta,original_size=len(raw),output_size=len(output))
                decode(BytesIO(raw),BytesIO(delta.getvalue()),applied,original_size=len(raw),output_size=len(output))
                self.assertEqual(applied.getvalue(),output)


class VariantRegressionTests(unittest.TestCase):
    def test_supported_variants_noop_equal_and_edit(self):
        codec=EditableCompiledRpycLiterals()
        for variant in (VARIANT,RPC2_VARIANT,LEGACY_VARIANT):
            with self.subTest(variant=variant):
                cfg={'variant':variant}
                raw=document_fixture([say(text('Owned first')),say(text('Owned second'))],variant)
                doc=codec.parse(raw,cfg)
                self.assertEqual(codec.render(doc,{},cfg),raw)
                self.assertEqual(codec.render(doc,{u.key:u.source for u in doc.units},cfg),raw)
                out=codec.render(doc,{doc.units[0].key:'Owned changed'},cfg)
                fresh=codec.parse(out,cfg)
                self.assertEqual([u.source for u in fresh.units],['Owned changed','Owned second'])
                self.assertEqual(doc.state.opaque_units,fresh.state.opaque_units)
                self.assertEqual(doc.state.parent_units,fresh.state.parent_units)

    def test_unqualified_symbolic_shape_and_foreign_config_refused(self):
        codec=EditableCompiledRpycLiterals()
        cfg={'variant':VARIANT}
        raw=document_fixture([say(text('Owned')),b'cowned\nOpaque\n)\x81('+binary(b'key')+text('Opaque')+b'u'],VARIANT)
        with self.assertRaises(FormatError):
            codec.parse(raw,cfg)
        raw=document_fixture([say(text('Owned'))],VARIANT)
        doc=codec.parse(raw,cfg)
        with self.assertRaises(FormatError):
            codec.render(doc,{}, {'variant':RPC2_VARIANT})
        with self.assertRaises(FormatError):
            codec.parse(raw[:-1],cfg)
        with self.assertRaises(FormatError):
            codec.render(doc,{'unknown-key':'x'},cfg)

if __name__=='__main__':unittest.main()
