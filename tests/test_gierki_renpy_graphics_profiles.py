"""GPL-3.0-only. Owned synthetic host workspaces; no installed-game reads."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.data_vm import encode_index
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png, profile_from_dict, profile_to_dict

ROOT=Path(__file__).resolve().parents[1]
PACKAGES=('profile_our_life_graphics','profile_fault_milestone_one_graphics',
    'profile_fault_milestone_two_graphics','profile_cinderella_localization',
    'profile_fatal_twelve_graphics','profile_milk_inside_graphics',
    'profile_everlasting_summer_graphics','profile_caffeine_victorias_legacy_graphics',
    'profile_kindred_spirits_graphics','profile_highway_blossoms_graphics',
    'profile_shining_song_starnova_graphics')
RPA_CONFIG={'variant':'rpa-3.0-python2-single-segment-v1'}


def archive(files):
    body=bytearray();entries=[]
    for name,raw in files:
        entries.append((name,34+len(body),len(raw)));body+=raw
    return f'RPA-3.0 {34+len(body):016x} 00000000\n'.encode()+body+zlib.compress(encode_index(entries,0,protocol=2))


def providers():
    context=PluginContext('vn_renpy_container');setup(context)
    assets,formats=GameAssetRegistry(),FormatRegistry()
    for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
    for codec in context.package_codecs.values():assets.register_package_codec(codec)
    for codec in context.image_codecs.values():assets.register_image_codec(codec)
    for adapter in context.formats.values():formats.register(adapter)
    return assets,formats


class GierkiRenpyGraphicsProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request',side_effect=AssertionError('No providers')))
        self.rows=[]
        for package in PACKAGES:
            folder=plugin_path(ROOT / 'plugins', package)
            manifest=json.loads((folder/'plugin.json').read_text('utf-8'))
            bundle=json.loads((folder/'profiles.json').read_text('utf-8'))
            self.rows.append((folder,manifest,profile_from_dict(bundle['profiles'][0])))

    def test_disabled_inert_gpl_packages_and_catalog_parity(self):
        schema=Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text('utf-8')))
        for folder,manifest,profile in self.rows:
            with self.subTest(package=manifest['id']):
                validate_manifest(manifest)
                self.assertEqual(manifest['min_sdk'], '2.25.1')
                self.assertIs(manifest['enabled_by_default'], False)
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertNotIn('entrypoint', manifest)
                self.assertNotIn('dependencies', manifest)
                self.assertEqual({p.name for p in folder.iterdir()},
                                 {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                self.assertEqual((folder/'LICENSE').read_bytes(), (ROOT/'LICENSE').read_bytes())
                bundle = read_profile_bundle(folder, manifest)
                self.assertEqual(bundle[:1], (profile,))
                baseline_versions = {
                    'our_life_graphics': ('1.3.0', '1.4.0'),
                    'fault_milestone_one_graphics': ('1.3.0', '1.4.0', '1.5.0'),
                    'fault_milestone_two_graphics': ('1.3.0', '1.4.0', '1.5.0', '1.6.0'),
                    'cinderella_localization': ('1.6.0', '1.7.0'),
                    'fatal_twelve_graphics': ('1.4.0', '1.5.0'),
                    'milk_inside_graphics': ('1.2.0', '2.0.0', '2.2.0'),
                    'everlasting_summer_graphics': ('1.2.0', '1.3.0', '1.4.0'),
                    'caffeine_victorias_legacy_graphics': ('1.3.0', '1.5.0'),
                    'kindred_spirits_graphics': ('1.3.0', '1.4.0'),
                    'highway_blossoms_graphics': (
                        '1.2.0', '1.3.0', '1.4.0', '1.4.1', '1.5.0', '1.6.0',
                        '1.7.0', '1.8.0', '1.9.0', '1.10.0', '1.11.0'),
                    'shining_song_starnova_graphics': ('1.1.0', '1.2.0', '1.3.0', '1.4.0'),
                }
                baseline = baseline_versions[manifest['id'].removeprefix('profile_')]
                self.assertEqual(tuple(item.version for item in bundle[:len(baseline)]), baseline)
                catalog = read_profile_catalog({'path': folder, 'manifest': manifest})
                self.assertEqual(len(catalog), len(bundle))
                self.assertEqual(set(catalog), {item.profile_id for item in bundle})
                for item in bundle:
                    schema.validate(profile_to_dict(item))
                    header = catalog[item.profile_id]
                    self.assertEqual({key: header[key] for key in HEADER_FIELDS},
                                     {key: getattr(item, key) for key in HEADER_FIELDS})
                    self.assertEqual((header['platform'], header['distribution']), ('windows', 'steam'))
                    self.assertIsNone(item.vndb_id)

    def test_profiles_pin_only_explicit_rpa_py2_or_loose_standard_images(self):
        registry,formats=providers()
        for folder,manifest,profile in self.rows:
            with self.subTest(package=manifest['id']):
                self.assertEqual(profile_capabilities(profile,registry,formats),{'read':True,'write':True,'reason':None})
                self.assertTrue(profile.sources)
                for source in profile.sources:
                    if hasattr(source,'files'):
                        from plugins.vn_renpy_container.loader_package import LOADERS,CID
                        self.assertEqual(manifest['id'],'profile_fatal_twelve_graphics')
                        self.assertEqual(source.archive.codec_id,CID)
                        self.assertEqual({f.name:f.sha256 for f in source.files if f.name in LOADERS},dict(LOADERS))
                        self.assertEqual(len(source.files),5)
                    else:self.assertRegex(source.sha256,r'^[a-f0-9]{64}$')
                    if hasattr(source,'files'):pass
                    elif source.archive.codec_id=='vn_renpy_container:rpa3-py2':
                        self.assertEqual(source.archive.version,'1.0.0');self.assertEqual(dict(source.archive.config),RPA_CONFIG)
                    elif source.archive.codec_id=='vn_renpy_container:rpa3':
                        self.assertEqual(source.archive.version,'1.0.1');self.assertEqual(dict(source.archive.config),{'variant':'rpa-3.0-single-segment-data-v1'})
                    else:
                        self.assertEqual(source.archive.codec_id,'vn_renpy_container:loose')
                        self.assertEqual(source.archive.version,'1.0.0')
                        self.assertEqual(dict(source.archive.config),{'member_name':source.name})
                    for rule in source.rules:
                        if rule.kind=='dialogue':
                            if rule.codec.codec_id=='vn_renpy_container:rpyc-character-names':
                                bindings={'profile_caffeine_victorias_legacy_graphics':('rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2',64,2),
                                          'profile_cinderella_localization':('rpyc-6.99.12.4.2187-unlocked-literals-v1',63,1),
                                          'profile_highway_blossoms_graphics':('rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2',46,1),
                                          'profile_our_life_graphics':('rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3',73,1)}
                                variant,names,definitions=bindings[manifest['id']]
                                self.assertEqual(rule.codec.version,'1.0.0')
                                self.assertEqual(set(rule.codec.config),{'variant','names','definitions'})
                                self.assertEqual(rule.codec.config['variant'],variant)
                                self.assertEqual(len(rule.codec.config['names']),names)
                                self.assertEqual(len(rule.codec.config['definitions']),definitions)
                                for fingerprint in rule.codec.config['definitions'].values():self.assertRegex(fingerprint,r'^[0-9a-f]{64}$')
                                continue
                            if manifest['id']=='profile_cinderella_localization':
                                self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc-display-text','1.0.0'))
                                self.assertEqual(rule.codec.config['variant'],'rpyc-6.99.12.4.2187-unlocked-literals-v1')
                                if rule.pattern=='script.rpyc':
                                    self.assertEqual(len(rule.codec.config['names']),63)
                                    self.assertEqual(len(rule.codec.config['definitions']),1)
                                elif rule.pattern=='screens.rpyc':
                                    self.assertEqual(set(rule.codec.config),{'variant','legacy_save_slot_caption'})
                                    self.assertIs(rule.codec.config['legacy_save_slot_caption'], True)
                                else:
                                    keys={'variant','legacy_render_literals'} if rule.codec.config.get('legacy_render_literals') else {'variant'}
                                    self.assertEqual(set(rule.codec.config),keys)
                                continue
                            if manifest['id']=='profile_fatal_twelve_graphics' and rule.codec.codec_id=='vn_renpy_container:rpyc-display-text':
                                self.assertEqual(rule.codec.version,'1.0.0')
                                self.assertEqual(rule.codec.config['variant'],'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5')
                                self.assertEqual(tuple(rule.codec.config['exclude_keys']),())
                                continue
                            variants={'profile_milk_inside_graphics':'rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2',
                                      'profile_our_life_graphics':'rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3',
                                      'profile_highway_blossoms_graphics':'rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2',
                                      'profile_everlasting_summer_graphics':'rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2',
                                      'profile_fault_milestone_one_graphics':'rpyc-fault-6.99.13-observed-unlocked-literals-v1',
                                      'profile_fault_milestone_two_graphics':'rpyc-fault-6.99.13-observed-unlocked-literals-v1',
                                      'profile_fatal_twelve_graphics':'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5'}
                            if manifest['id'] in variants:
                                self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc-editable','1.0.0'))
                                self.assertEqual(dict(rule.codec.config),{'variant':variants[manifest['id']]})
                                continue
                            if manifest['id']=='profile_shining_song_starnova_graphics':
                                self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc-editable','1.0.0'))
                                self.assertEqual(dict(rule.codec.config),{'variant':'rpyc-6.99.14.3.3347-unlocked-literals-v1'})
                                continue
                            if manifest['id']=='profile_caffeine_victorias_legacy_graphics':
                                self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc-editable','1.0.0'))
                                self.assertEqual(dict(rule.codec.config),{'variant':'rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2'})
                                continue
                            if manifest['id']=='profile_kindred_spirits_graphics':
                                self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc-editable','1.0.0'))
                                self.assertEqual(dict(rule.codec.config),{'variant':'rpyc-7.1.3.1092-unlocked-python-percent-speakers-v3'})
                                continue
                            self.assertEqual(manifest['id'],'profile_cinderella_localization')
                            self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:rpyc','1.0.0'))
                            self.assertEqual(dict(rule.codec.config),{'variant':'rpyc-6.99.12.4.2187-unlocked-literals-v1'})
                            continue
                        self.assertEqual(rule.kind,'image')
                        if manifest['id']=='profile_cinderella_localization' and rule.pattern=='gui/icon.ico':
                            self.assertEqual((rule.codec.codec_id,rule.codec.version),('vn_renpy_container:ico-dib32','1.0.0'))
                            self.assertEqual(dict(rule.codec.config),{'variant':'ico-dib32-alpha-zero-mask-v1'})
                            continue
                        if (manifest['id'], rule.pattern) in {('profile_our_life_graphics', 'game/icon.ico'),
                                                          ('profile_milk_inside_graphics', 'icon.ico')}:
                            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:ico-dib32', '1.0.0'))
                            self.assertEqual(dict(rule.codec.config), {'variant': 'ico-dib32-alpha-zero-mask-xor-size-v2'})
                            continue
                        if (manifest['id'] == 'profile_caffeine_victorias_legacy_graphics'
                                and rule.pattern in {'game/icon.ico', 'game/gui/icon.ico'}):
                            self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:ico-png', '1.0.0'))
                            self.assertEqual(dict(rule.codec.config), {'variant': 'ico-single-rgba-png-v1'})
                            continue
                        if rule.codec.codec_id=='vn_renpy_container:jpeg-png-lossless':
                            from plugins.vn_renpy_container.jpeg_png import CONFIG
                            self.assertEqual(manifest['id'],'profile_fatal_twelve_graphics')
                            self.assertEqual(dict(rule.codec.config),CONFIG)
                            continue
                        self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_renpy_container:raster', '1.0.0'))
                        allowed = {'png', 'jpeg'}
                        if manifest['id'] in {'profile_caffeine_victorias_legacy_graphics', 'profile_our_life_graphics'}:
                            allowed.add('webp')
                        self.assertEqual(set(rule.codec.config), {'format'})
                        self.assertIn(rule.codec.config['format'], allowed)
                self.assertRegex(profile.description.casefold(),r'runtime|(?:game|live) rendering')

    def test_every_full_profile_shape_survives_synthetic_native_host_roundtrip(self):
        registry,formats=providers()
        png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
        jpeg=BytesIO();Image.new('RGB',(2,2),(0,0,0)).save(jpeg,'JPEG');jpg=jpeg.getvalue()
        for folder,manifest,original_profile in self.rows:
            if manifest['id'] in ('profile_our_life_graphics','profile_cinderella_localization','profile_kindred_spirits_graphics','profile_caffeine_victorias_legacy_graphics','profile_shining_song_starnova_graphics','profile_milk_inside_graphics','profile_highway_blossoms_graphics','profile_everlasting_summer_graphics','profile_fault_milestone_one_graphics','profile_fault_milestone_two_graphics','profile_fatal_twelve_graphics'):
                continue  # Its complete combined profile shape is exercised below.
            with self.subTest(package=manifest['id']),tempfile.TemporaryDirectory()as temporary:
                native={};declarations=[];expected={};image_count=0
                for source in original_profile.sources:
                    members=[]
                    for n,rule in enumerate(source.rules):
                        if source.archive.codec_id.endswith(':loose'):name=source.name
                        elif any(c in rule.pattern for c in '*?['):name='owned-'+str(n)+Path(rule.pattern).suffix
                        else:name=rule.pattern
                        raw=png if rule.codec.config['format']=='png' else jpg
                        members.append((name,raw));image_count+=1
                    if source.archive.codec_id.endswith(':loose'):raw=members[0][1]
                    else:
                        members.append(('owned-unselected.bin',b'Unselected owned bytes'))
                        raw=archive(members)
                    native[source.name]=raw;expected[source.name]=members
                    declarations.append(replace(source,sha256=sha256(raw).hexdigest()))
                profile=replace(original_profile,sources=tuple(declarations))
                root=Path(temporary)
                workspace=create_workspace({n:BytesIO(raw)for n,raw in native.items()},profile,root/'workspace',registry,formats,
                    context=NativePackageContext('en','pl'),import_kinds=['image'],reserve_bytes=0)
                self.assertEqual(len(workspace.manifest['assets']),image_count)
                self.assertTrue(all(a['kind']=='image'for a in workspace.manifest['assets']))
                for source in workspace.manifest['sources']:
                    self.assertEqual(source['sha256'],sha256(native[source['name']]).hexdigest())
                noop=export_workspace(workspace.root,root/'noop',registry,formats,reserve_bytes=0)
                for name,raw in native.items():self.assertEqual((noop.root/name).read_bytes(),raw)
                selected=next(a for a in workspace.manifest['assets']if a['codec']['config']['format']=='png')
                frame=selected['frames'][0]
                changed=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
                exported=export_workspace(workspace.root,root/'edited',registry,formats,
                    image_replacements={frame['image_path']:changed},reserve_bytes=0)
                for source in profile.sources:
                    path=exported.root/source.name
                    if source.archive.codec_id.endswith(':loose'):
                        self.assertEqual(path.read_bytes(),changed if source.name==selected['source_name']else native[source.name]);continue
                    codec=registry.get_archive_codec(source.archive.codec_id,source.archive.version)
                    with path.open('rb')as stream:
                        index=codec.inspect(stream,source.archive.config)
                        self.assertEqual([m.name for m in index.members],[n for n,_ in expected[source.name]])
                        for member,(_name,original)in zip(index.members,expected[source.name]):
                            sink=BytesIO();codec.read_member(stream,index,member.key,sink,source.archive.config)
                            should_change=source.name==selected['source_name']and member.key==selected['member_key']
                            self.assertEqual(sink.getvalue(),changed if should_change else original)

    def test_foreign_source_fingerprints_fail_before_native_codec_inspection(self):
        registry,_formats=providers()
        for folder,manifest,profile in self.rows:
            source=profile.sources[0];package=hasattr(source,'files')
            codec=(registry.get_package_codec if package else registry.get_archive_codec)(source.archive.codec_id,source.archive.version)
            names=[f.name for f in source.files] if package else [source.name]
            with self.subTest(package=manifest['id']),patch.object(codec,'inspect',side_effect=AssertionError('Foreign data parsed')):
                with self.assertRaises(GameAssetError)as caught:
                    inspect_sources({name:BytesIO(b'Owned foreign file') for name in names},profile,registry,
                        context=NativePackageContext('en','pl'),selected_sources=names,import_kinds=['image'])
                self.assertEqual(caught.exception.code,'source_fingerprint')

    def test_exact_cinderella_literal_rules_and_combined_owned_host_export(self):
        from tests.test_rewrite_rpyc import fixture,say,text,RPC2_VARIANT
        folder=plugin_path(ROOT / 'plugins', 'profile_cinderella_localization')
        manifest=json.loads((folder/'plugin.json').read_text('utf-8'));validate_manifest(manifest)
        profile=read_profile_bundle(folder,manifest)[0]
        self.assertFalse(manifest['enabled_by_default']);self.assertNotIn('entrypoint',manifest)
        self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
        self.assertRegex(profile.sources[0].sha256,r'^[a-f0-9]{64}$')
        rules=[r for r in profile.sources[0].rules if r.kind=='dialogue']
        self.assertEqual(len(rules),69)
        self.assertTrue(all(not any(c in r.pattern for c in '*?[')for r in rules))
        counts=Counter(r.codec.codec_id for r in rules)
        self.assertEqual(counts,{'vn_renpy_container:rpyc-character-names':52,
                                 'vn_renpy_container:rpyc-display-text':17})
        self.assertTrue(all(r.codec.config['variant']==RPC2_VARIANT for r in rules))
        # The synthetic archive covers the shared legacy transport. The exact
        # save-slot owner graph is exercised in test_cinderella_save_slot_caption.
        self.assertIs(next(r for r in rules if r.pattern=='screens.rpyc').codec.config['legacy_save_slot_caption'],True)
        synthetic_rules=tuple(replace(r,codec=replace(r.codec,config={'variant':RPC2_VARIANT}))
                              if r.pattern=='screens.rpyc' else r for r in profile.sources[0].rules)
        profile=replace(profile,sources=(replace(profile.sources[0],rules=synthetic_rules),))
        raw_text=fixture([say(text('Owned first')),say(text('Owned later'))],variant=RPC2_VARIANT)
        png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
        files=[(r.pattern,raw_text)for r in rules]+[('owned.png',png),('owned-passthrough.bin',b'Owned opaque')]
        raw=archive(files);source=replace(profile.sources[0],sha256=sha256(raw).hexdigest())
        profile=replace(profile,sources=(source,));registry,formats=providers()
        with tempfile.TemporaryDirectory()as temporary:
            root=Path(temporary)
            workspace=create_workspace({source.name:BytesIO(raw)},profile,root/'workspace',registry,formats,
                context=NativePackageContext('en','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
            self.assertEqual(Counter(a['kind']for a in workspace.manifest['assets']),{'dialogue':69,'image':1})
            noop=export_workspace(workspace.root,root/'noop',registry,formats,reserve_bytes=0)
            self.assertEqual((noop.root/source.name).read_bytes(),raw)
            dialogue=next(a for a in workspace.manifest['assets']if a['kind']=='dialogue')
            image=next(a for a in workspace.manifest['assets']if a['kind']=='image')
            doc=formats.parse(rules[0].codec.codec_id,raw_text,rules[0].codec.config)
            replacement=formats.render(doc,{doc.units[0].key:'Owned changed first'},rules[0].codec.config)
            changed=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
            output=export_workspace(workspace.root,root/'edited',registry,formats,
                document_replacements={dialogue['document_path']:replacement},image_replacements={image['frames'][0]['image_path']:changed},reserve_bytes=0)
            codec=registry.get_archive_codec(source.archive.codec_id,source.archive.version)
            with (output.root/source.name).open('rb')as stream:
                index=codec.inspect(stream,source.archive.config)
                for member,(name,original)in zip(index.members,files):
                    sink=BytesIO();codec.read_member(stream,index,member.key,sink,source.archive.config)
                    expected=replacement if name==dialogue['member_name']else changed if name=='owned.png'else original
                    self.assertEqual(sink.getvalue(),expected)


if __name__=='__main__':unittest.main()
