"""GPL-3.0-only. Inert recipes and owned native fixtures; no game I/O."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_luca.plugin import setup as luca_setup
from plugins.vn_unity_container.plugin import setup as unity_setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.sdk import FormatError, GameAssetError, GamePackage, NativePackageContext, PluginContext, encode_rgba_png, profile_from_dict, profile_to_dict
from tests.test_rewrite_luca_descriptor import fixture as pak_fixture
from tests.test_rewrite_luca_script import message
from tests.test_rewrite_unity_serialized import fixture as serialized_fixture, texture, text as unity_text

ROOT=Path(__file__).resolve().parents[1]
PACKAGES={
    'profile_kanon':'vn_luca',
    'profile_lunaria':'vn_luca',
    'profile_christmas_tina_graphics':'vn_unity_container',
    'profile_opus_starsong_graphics':'vn_unity_container',
}

def current(package):
    folder=plugin_path(ROOT / 'plugins', package)
    manifest=json.loads((folder/'plugin.json').read_text('utf-8'))
    return folder,manifest,read_profile_bundle(folder,manifest)[0]

def providers(engine):
    context=PluginContext(engine)
    (luca_setup if engine=='vn_luca' else unity_setup)(context)
    assets,formats=GameAssetRegistry(),FormatRegistry()
    for item in context.archive_codecs.values():assets.register_archive_codec(item)
    for item in context.package_codecs.values():assets.register_package_codec(item)
    for item in context.image_codecs.values():assets.register_image_codec(item)
    for item in context.formats.values():formats.register(item)
    return assets,formats

def owned_streamed_texture(version,pixels,resource):
    if not version.startswith('2017.'):
        return texture(pixels=pixels,streamed=True,resource=resource,unity_version=version)
    # Independent 2017 fixture: this layout predates the streaming-priority
    # field used by the shared 2018+ test helper. No native game bytes.
    header=unity_text('Owned legacy texture')+struct.pack('<iB',-1,0)
    header+=bytes(-len(header)%4)
    header+=struct.pack('<5i',2,2,len(pixels),4,1)+b'\0'
    header+=bytes(-len(header)%4)
    header+=struct.pack('<2i',1,2)+bytes(32)+struct.pack('<iII',0,3,len(pixels))
    return header+unity_text(resource)

class GierkiAddedLucaUnityProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request',side_effect=AssertionError('No model/API requests')))

    def test_canonical_five_file_inert_gpl_profiles_and_release_uncertainty(self):
        schema=Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text('utf-8')))
        for package,engine in PACKAGES.items():
            with self.subTest(package=package):
                folder,manifest,profile=current(package)
                self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
                validate_manifest(manifest)
                self.assertEqual(manifest['api_version'],2)
                self.assertGreaterEqual(tuple(map(int,manifest['min_sdk'].split('.'))),(2,20,0))
                self.assertEqual(manifest['capabilities'],['game_profiles'])
                self.assertIs(manifest['enabled_by_default'],False)
                self.assertNotIn('entrypoint',manifest)
                self.assertNotIn('dependencies',manifest)
                self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
                value=json.loads((folder/'profiles.json').read_text('utf-8'))['profiles'][0]
                self.assertEqual(profile_to_dict(profile),value)
                schema.validate(value)
                catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
                self.assertEqual({k:catalog[k] for k in HEADER_FIELDS},{k:getattr(profile,k) for k in HEADER_FIELDS})
                self.assertEqual(catalog.get('vndb_id'),profile.vndb_id)
                self.assertEqual(catalog['platform'],'windows')
                self.assertIn(catalog['distribution'],('steam','unknown'))
                assets,formats=providers(engine)
                self.assertEqual(profile_capabilities(profile,assets,formats),{'read':True,'write':True,'reason':None})
                for source in profile.sources:
                    self.assertLessEqual(len(source.rules),256)
                    for native in source.files if type(source) is GamePackage else (source,):
                        self.assertRegex(native.sha256,r'^[0-9a-f]{64}$')
                    for rule in source.rules:
                        self.assertIn(rule.kind,('dialogue','image'))
                        self.assertRegex(rule.codec.version,r'^\d+\.\d+\.\d+$')
                        self.assertTrue(rule.codec.codec_id.startswith(engine+':'))
                readme=(folder/'README.md').read_text('utf-8')
                self.assertRegex(readme.lower(),r'\b(?:unverified|not tested|outside the verified scope)\b')

    def test_disabled_discovery_registers_data_without_loading_plugin_code(self):
        with tempfile.TemporaryDirectory() as temporary:
            manager=PluginManager(ROOT/'plugins',data_root=Path(temporary),config_getter=lambda:{})
            self.addCleanup(manager.shutdown)
            with patch('importlib.util.spec_from_file_location',side_effect=AssertionError('No profile entrypoint')):
                for package in PACKAGES:
                    self.assertFalse(manager.enabled(package))
                    context=manager.load(package)
                    manifest=json.loads((plugin_path(ROOT / 'plugins', package)/'plugin.json').read_text('utf-8'))
                    self.assertEqual(set(context.game_profiles),set(manifest['game_profiles']))
                    self.assertFalse(context.archive_codecs)
                    self.assertFalse(context.package_codecs)
                    self.assertFalse(context.formats)
                    self.assertFalse(manager.enabled(package))

    def test_foreign_sources_fail_fingerprint_before_provider_inspection(self):
        for package,engine in PACKAGES.items():
            with self.subTest(package=package):
                _folder,_manifest,profile=current(package)
                source=profile.sources[0];assets,formats=providers(engine)
                codec=assets.get_package_codec(source.archive.codec_id,source.archive.version) if type(source) is GamePackage else assets.get_archive_codec(source.archive.codec_id,source.archive.version)
                names=[f.name for f in source.files] if type(source) is GamePackage else [source.name]
                with patch.object(codec,'inspect',side_effect=AssertionError('Untrusted source reached codec')):
                    with self.assertRaises(GameAssetError) as caught:
                        inspect_sources({n:BytesIO(b'Owned foreign edition') for n in names},profile,assets,context=NativePackageContext('en','pl'),selected_sources=names)
                self.assertEqual(caught.exception.code,'source_fingerprint')

    def test_owned_luca_profile_contract_preserves_opaque_members_and_refuses_growth(self):
        for package in ('profile_kanon','profile_lunaria'):
            with self.subTest(package=package):
                _folder,_manifest,product=current(package)
                # Exercise the fixed-slot legacy codec independently of newer
                # full voice/package recipes and their larger source graphs.
                owned=profile_to_dict(product)
                owned['sources']=[{'name':'SCRIPT.PAK','sha256':'0'*64,
                    'archive':{'codec_id':'vn_luca:pak','version':'1.1.0',
                               'config':{'variant':'luca-pak-xxh64-v1','name_encoding':'utf-8'}},
                    'rules':[{'pattern':'owned.script','kind':'dialogue',
                              'codec':{'codec_id':'vn_luca:script','version':'1.0.0',
                                       'config':{'variant':'luca-script-steam-literals-fixed-v1','language':'en'}}}]}]
                product=profile_from_dict(owned)
                source=product.sources[0]
                rule=source.rules[0]
                raw=pak_fixture([(rule.pattern,message()),('owned-opaque',b'\xffOWNED\x00opaque')])
                owned_source=replace(source,rules=(rule,),sha256=sha256(raw).hexdigest())
                profile=replace(product,profile_id='owned:'+package,sources=(owned_source,))
                assets,formats=providers('vn_luca');adapter=formats.get('vn_luca:script')
                with tempfile.TemporaryDirectory() as temporary:
                    root=Path(temporary)
                    workspace=create_workspace({source.name:BytesIO(raw)},profile,root/'workspace',assets,formats,context=NativePackageContext('en','pl'),reserve_bytes=0)
                    self.assertEqual(len(workspace.manifest['assets']),1)
                    noop=export_workspace(workspace.root,root/'noop',assets,formats,reserve_bytes=0)
                    self.assertEqual((noop.root/source.name).read_bytes(),raw)
                    doc=adapter.parse(message(),dict(rule.codec.config))
                    changed=adapter.render(doc,{doc.units[0].key:'Nowe!'},dict(rule.codec.config))
                    item=workspace.manifest['assets'][0]
                    edited=export_workspace(workspace.root,root/'edited',assets,formats,document_replacements={item['document_path']:changed},reserve_bytes=0)
                    native=assets.get_archive_codec(source.archive.codec_id,source.archive.version)
                    with (edited.root/source.name).open('rb') as stream:
                        index=native.inspect(stream,source.archive.config)
                        opaque=next(m for m in index.members if m.name=='owned-opaque');sink=BytesIO()
                        native.read_member(stream,index,opaque.key,sink,source.archive.config)
                        self.assertEqual(sink.getvalue(),b'\xffOWNED\x00opaque')
                    with self.assertRaises(FormatError) as caught:adapter.render(doc,{doc.units[0].key:'A longer owned target'},dict(rule.codec.config))
                    self.assertEqual(caught.exception.diagnostic.code,'relocation_required')

    def test_owned_unity_exact_version_package_host_and_opaque_body(self):
        for package in ('profile_christmas_tina_graphics','profile_opus_starsong_graphics'):
            with self.subTest(package=package):
                _folder,_manifest,product=current(package)
                if package == 'profile_opus_starsong_graphics':
                    # The published recipe now has a complete mixed package.
                    # Retain this independent legacy generic-codec fixture;
                    # its stronger new package is covered separately.
                    owned = profile_to_dict(product)
                    owned['sources'] = [{
                        'name': 'owned-opus.assets',
                        'files': [{'name': n, 'sha256': '0' * 64} for n in ('owned-opus.assets', 'owned-opus.assets.resS')],
                        'package': {'codec_id': 'vn_unity_container:serialized-textures', 'version': '1.0.0',
                                    'config': {'variant': 'serialized-raw-textures-ress-inline-v1',
                                               'unity_version': '2020.3.35f1', 'asset_file': 'owned-opus.assets',
                                               'resource_files': ['owned-opus.assets.resS']}},
                        'rules': [{'pattern': '*.texture2d', 'kind': 'image',
                                   'codec': {'codec_id': 'vn_unity_container:texture2d-raw', 'version': '1.0.0',
                                             'config': {'variant': 'texture2d-raw-player-inline-v1', 'unity_version': '2020.3.35f1'}}}]}]
                    product = profile_from_dict(owned)
                source=product.sources[0];self.assertIs(type(source),GamePackage)
                config=dict(source.archive.config);version=config['unity_version']
                resource=config['resource_files'][0]
                pixels=b'\x10\x20\x30\xff'*4
                # The default codec writes inline pixels. Streamed edits use
                # separately qualified game packages, not this generic path.
                from plugins.vn_unity_container.texture import describe
                descriptor=owned_streamed_texture(version,pixels,Path(resource).name)
                layout=describe(descriptor,version,len(descriptor))
                inline=bytearray(descriptor[:layout.pixel_offset]);struct.pack_into('<i',inline,layout.pixel_offset-4,len(pixels))
                raw,_records,start=serialized_fixture([(7,28,bytes(inline)+pixels),(9001,49,b'OWNED opaque object')],version=17 if version.startswith('2017.') else 22,unity_version=version)
                originals={source.name:raw,resource:b'pre'+pixels+b'OWNED opaque sidecar'}
                data=profile_to_dict(product);data['profile_id']='owned:'+package;data['sources']=data['sources'][:1]
                for f in data['sources'][0]['files']:f['sha256']=sha256(originals[f['name']]).hexdigest()
                profile=profile_from_dict(data);assets,formats=providers('vn_unity_container')
                with tempfile.TemporaryDirectory() as temporary:
                    root=Path(temporary)
                    workspace=create_workspace({n:BytesIO(v) for n,v in originals.items()},profile,root/'workspace',assets,formats,context=NativePackageContext('en','pl'),reserve_bytes=0)
                    self.assertEqual(len(workspace.manifest['assets']),1)
                    frame=workspace.manifest['assets'][0]['frames'][0]
                    changed=encode_rgba_png(2,2,b'\x11\x20\x30\xff'*4)
                    edited=export_workspace(workspace.root,root/'edited',assets,formats,image_replacements={frame['image_path']:changed},reserve_bytes=0)
                    self.assertEqual((edited.root/resource).read_bytes(),originals[resource])
                    self.assertEqual((edited.root/source.name).read_bytes()[start:len(raw)],raw[start:])

if __name__=='__main__':unittest.main()
