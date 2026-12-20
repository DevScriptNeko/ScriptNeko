# SPDX-License-Identifier: GPL-3.0-only
"""Six inert recipes and owned public-host fixtures; no installed-game reads."""
from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from plugins.vn_renpy_container.analogue_message_pages import FORMAT as ANALOGUE_MESSAGES
from plugins.vn_renpy_container.analogue_legacy_ui import FORMAT as ANALOGUE_UI, VARIANT as ANALOGUE_UI_VARIANT
from plugins.vn_renpy_container.sona_krkr_dialogue import CARET_VARIANT, FORMAT as SONA_FORMAT
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.game_patches.delta import encode as delta_encode, decode as delta_decode
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png, profile_to_dict
from tests.test_rewrite_renpy_container import fixture as rpa_fixture
from tests.test_gierki_added_renpy_dialects import fixture as rpyc_fixture, say, text
from tests.test_analogue_message_pages import FIRST as ANALOGUE_MESSAGE, fixture as analogue_fixture

ROOT=Path(__file__).resolve().parents[1]
PACKAGES={
    'profile_analogue_localization':('rpyc-6.13.11.1715-unlocked-literals-v1',2),
    'profile_sound_of_drop_localization':('rpyc-7.1.1.929-unlocked-english-percent-v2',1),
    'profile_shinrai_localization':('rpyc-7.1.0.882-unlocked-literals-v1',2),
    'profile_sekimeiya_graphics':(None,4),
    'profile_milk_outside_a_bag_localization':('rpyc-7.3.5.606-unlocked-literals-v1',1),
    'profile_sona_nyl_graphics':(None,2),
}


EDITABLE_RULES={
    'profile_sound_of_drop_localization':{'tl/english/common.rpyc','tl/english/scenario/3-03.rpyc','tl/english/scenario/S-1.rpyc'},
    'profile_shinrai_localization':{'chapter1.rpyc','chapter2.rpyc','chapter3.rpyc','chapter4.rpyc','chapter5.rpyc'},
}

DISTRIBUTIONS={'profile_analogue_localization': 'unknown', 'profile_sound_of_drop_localization': 'unknown', 'profile_shinrai_localization': 'unknown', 'profile_sona_nyl_graphics': 'unknown', 'profile_sekimeiya_graphics': 'steam', 'profile_milk_outside_a_bag_localization': 'steam'}
ANALOGUE_EN = 'analogue-message-en-v1'
ANALOGUE_MESSAGE_FILES = {f'block{i}.rpyc' for i in range(1, 13)}
ANALOGUE_UI_FILES = {'screens.rpyc', 'bonus.rpyc'}

def current(package):
    folder=plugin_path(ROOT / 'plugins', package)
    manifest=json.loads((folder/'plugin.json').read_text('utf-8'))
    return folder,manifest,read_profile_bundle(folder,manifest)[0]


def matches(rule,name):
    return fnmatchcase(name,rule.pattern) and not any(fnmatchcase(name,p)for p in rule.excludes)


class AddedRenpyProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request',side_effect=AssertionError('No providers')))
        context=PluginContext('vn_renpy_container')
        setup(context)
        self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():
            self.assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            self.assets.register_image_codec(codec)
        for adapter in context.formats.values():
            self.formats.register(adapter)

    def test_six_disabled_gpl_schema_catalog_and_exact_configs(self):
        schema=Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text('utf-8')))
        for package,(variant,count)in PACKAGES.items():
            with self.subTest(package=package):
                folder,manifest,profile=current(package)
                validate_manifest(manifest)
                self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
                self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
                minimum_sdk = {
                    'profile_analogue_localization': '2.25.1',
                    'profile_sound_of_drop_localization': '2.25.1',
                    'profile_shinrai_localization': '2.25.1',
                    'profile_milk_outside_a_bag_localization': '2.25.1',
                    'profile_sona_nyl_graphics': '2.25.1',
                }.get(package, '2.20.0')
                self.assertEqual((manifest['api_version'],manifest['min_sdk']), (2, minimum_sdk))
                self.assertIs(manifest['enabled_by_default'],False)
                self.assertEqual(manifest['capabilities'],['game_profiles'])
                self.assertNotIn('entrypoint',manifest)
                self.assertNotIn('dependencies',manifest)
                schema.validate(profile_to_dict(profile))
                header=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
                self.assertEqual({k:header[k]for k in HEADER_FIELDS},{k:getattr(profile,k)for k in HEADER_FIELDS})
                self.assertEqual((header['platform'],header['distribution']),('windows',DISTRIBUTIONS[package]))
                self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
                self.assertEqual(len(profile.sources),count)
                self.assertLessEqual(sum(len(s.rules)+sum(len(r.excludes)for r in s.rules)for s in profile.sources),256)
                text_variants=set()
                for source in profile.sources:
                    self.assertRegex(source.sha256,r'^[0-9a-f]{64}$')
                    if source.archive.codec_id=='vn_renpy_container:rpa3-py2':
                        self.assertEqual((source.archive.version,dict(source.archive.config)),
                                         ('1.0.0',{'variant':'rpa-3.0-python2-single-segment-v1'}))
                    else:
                        self.assertEqual((source.archive.codec_id,source.archive.version),('vn_renpy_container:loose','1.0.0'))
                    for rule in source.rules:
                        self.assertEqual(rule.codec.version,'1.0.0')
                        if rule.kind=='dialogue':
                            if package == 'profile_sona_nyl_graphics':
                                self.assertEqual(rule.codec.codec_id, SONA_FORMAT)
                            elif package == 'profile_analogue_localization' and rule.pattern in ANALOGUE_MESSAGE_FILES:
                                self.assertEqual(rule.codec.codec_id, ANALOGUE_MESSAGES)
                                self.assertEqual(rule.codec.config['variant'], ANALOGUE_EN)
                            elif package == 'profile_analogue_localization' and rule.pattern in ANALOGUE_UI_FILES:
                                self.assertEqual(rule.codec.codec_id, ANALOGUE_UI)
                                self.assertEqual(rule.codec.config['variant'], ANALOGUE_UI_VARIANT)
                            else:
                                self.assertEqual(rule.codec.codec_id,'vn_renpy_container:rpyc-editable'
                                    if rule.pattern in EDITABLE_RULES.get(package,set()) else 'vn_renpy_container:rpyc')
                            text_variants.add(rule.codec.config['variant'])
                            self.assertNotIn('*',rule.pattern)
                        else:
                            if package=='profile_milk_outside_a_bag_localization' and rule.pattern=='gui/mm.aseprite':
                                self.assertEqual(rule.codec.codec_id,'vn_renpy_container:aseprite-layers')
                                self.assertEqual(rule.codec.config['variant'],'aseprite-rgba-one-frame-normal-layers-v1')
                            elif package=='profile_milk_outside_a_bag_localization' and rule.pattern=='gui/icon.ico':
                                self.assertEqual(rule.codec.codec_id,'vn_renpy_container:ico-dib32')
                                self.assertEqual(rule.codec.config['variant'],'ico-dib32-alpha-zero-mask-xor-size-v2')
                            else:
                                self.assertEqual(rule.codec.codec_id,'vn_renpy_container:raster')
                                self.assertIn(rule.codec.config['format'],('png','jpeg','webp') if package=='profile_milk_outside_a_bag_localization' else ('png','jpeg'))
                expected_variant = CARET_VARIANT if package == 'profile_sona_nyl_graphics' else variant
                expected_variants = {expected_variant} if expected_variant else set()
                if package == 'profile_analogue_localization':
                    expected_variants.add(ANALOGUE_EN)
                    expected_variants.add(ANALOGUE_UI_VARIANT)
                    self.assertEqual(profile.version, '3.0.0')
                    self.assertEqual(profile.source_locales, ('en',))
                    self.assertEqual({rule.pattern for source in profile.sources for rule in source.rules
                                      if rule.codec.codec_id == ANALOGUE_MESSAGES}, ANALOGUE_MESSAGE_FILES)
                    self.assertEqual({rule.pattern for source in profile.sources for rule in source.rules
                                      if rule.codec.codec_id == ANALOGUE_UI}, ANALOGUE_UI_FILES)
                self.assertEqual(text_variants, expected_variants)

    def test_unqualified_rpy_unknown_compiled_and_opaque_formats_are_passthrough(self):
        for package in PACKAGES:
            profile=current(package)[2]
            for source in profile.sources:
                for name in ('owned/ineffective.rpy','owned/unqualified.rpyc','owned/audio.ogg',
                             'owned/movie.webm','owned/font.ttf','owned/unknown.webp'):
                    self.assertFalse(any(matches(r,name)for r in source.rules),(package,name))
        for package in ('profile_sound_of_drop_localization','profile_milk_outside_a_bag_localization'):
            for source in current(package)[2].sources:
                for name in ('script.rpyc','tl/russian/script.rpyc','tl/polish/script.rpyc','tl/french/common.rpyc'):
                    self.assertFalse(any(matches(r,name)for r in source.rules),(package,name))
        for source in current('profile_analogue_localization')[2].sources:
            self.assertFalse(any(matches(r,'block1_kr.rpyc')for r in source.rules))

    def test_all_six_owned_native_host_noop_edit_preservation_and_delta(self):
        for package,(variant,_)in PACKAGES.items():
            with self.subTest(package=package):
                profile=current(package)[2]
                original=next(s for s in profile.sources if s.archive.codec_id.endswith('rpa3-py2')
                              and any(r.kind=='image'for r in s.rules))
                image_name='owned/fixture.png'
                self.assertEqual(sum(matches(r,image_name)for r in original.rules),1)
                png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
                members=[(image_name,png),('owned/ineffective.rpy',b'Owned opaque source'),
                         ('owned/unqualified.rpyc',b'Owned opaque compiled bytes'),('owned/raw.bin',b'Owned unselected')]
                text_rule=next((r for r in original.rules if r.kind=='dialogue'),None)
                if variant:
                    self.assertIsNotNone(text_rule)
                    self.assertFalse(any(c in text_rule.pattern for c in '*?[]'))
                    members.append((text_rule.pattern,rpyc_fixture([say(text('Owned speech'))],variant)))
                if package == 'profile_analogue_localization':
                    members.append(('block1.rpyc', analogue_fixture(ANALOGUE_MESSAGE)))
                raw=rpa_fixture(members,protocol=2)
                declared=replace(original,sha256=sha256(raw).hexdigest())
                owned=replace(profile,sources=(declared,))
                with tempfile.TemporaryDirectory(prefix='sn-owned-added-renpy-')as temporary:
                    base=Path(temporary)
                    workspace=create_workspace({declared.name:BytesIO(raw)},owned,base/'workspace',self.assets,self.formats,
                        context=NativePackageContext('en','en'),import_kinds=['dialogue','image']if variant else['image'],reserve_bytes=0)
                    self.assertEqual(len(workspace.manifest['assets']),
                                     (2 if variant else 1) + (package == 'profile_analogue_localization'))
                    manifest_pin=sha256((workspace.root/'workspace.json').read_bytes()).hexdigest()
                    noop=export_workspace(workspace.root,base/'noop',self.assets,self.formats,reserve_bytes=0)
                    self.assertEqual((noop.root/declared.name).read_bytes(),raw)
                    frame=next(a for a in workspace.manifest['assets']if a['kind']=='image')['frames'][0]
                    changed_png=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
                    documents={}
                    if variant:
                        text_asset=next(a for a in workspace.manifest['assets'] if a['member_name']==text_rule.pattern)
                        adapter=self.formats.get(text_rule.codec.codec_id)
                        doc=adapter.parse((workspace.root/text_asset['document_path']).read_bytes(),dict(text_rule.codec.config))
                        documents[text_asset['document_path']]=adapter.render(doc,{doc.units[0].key:'Owned changed speech'},dict(text_rule.codec.config))
                    if package == 'profile_analogue_localization':
                        message = next(a for a in workspace.manifest['assets'] if a['member_name'] == 'block1.rpyc')
                        message_path = message['document_path']
                        message_codec = self.formats.get(ANALOGUE_MESSAGES)
                        message_doc = message_codec.parse((workspace.root / message_path).read_bytes(),
                                                          {'variant': ANALOGUE_EN})
                        documents[message_path] = message_codec.render(message_doc, {'1-A:title': 'New title'},
                                                                         {'variant': ANALOGUE_EN})
                    edited=export_workspace(workspace.root,base/'edited',self.assets,self.formats,
                        image_replacements={frame['image_path']:changed_png},document_replacements=documents,reserve_bytes=0)
                    target=(edited.root/declared.name).read_bytes()
                    self.assertEqual(target[34:len(raw)],raw[34:])
                    codec=self.assets.get_archive_codec(declared.archive.codec_id,declared.archive.version)
                    stream=BytesIO(target)
                    index=codec.inspect(stream,declared.archive.config)
                    self.assertEqual([m.name for m in index.members],[n for n,_ in members])
                    for member,(name,previous)in zip(index.members,members):
                        sink=BytesIO()
                        codec.read_member(stream,index,member.key,sink,declared.archive.config)
                        if name==image_name:
                            self.assertEqual(decode_png_rgba(sink.getvalue())[2],decode_png_rgba(changed_png)[2])
                        elif variant and name==text_rule.pattern:
                            self.assertEqual(adapter.parse(sink.getvalue(),dict(text_rule.codec.config)).units[0].source,'Owned changed speech')
                        elif package == 'profile_analogue_localization' and name == 'block1.rpyc':
                            fresh = message_codec.parse(sink.getvalue(), {'variant': ANALOGUE_EN})
                            self.assertEqual(fresh.units[0].source, 'New title')
                            self.assertEqual(fresh.units[1].speaker, 'Author')
                        else:
                            self.assertEqual(sink.getvalue(),previous)
                    self.assertEqual(sha256((workspace.root/'workspace.json').read_bytes()).hexdigest(),manifest_pin)
                    delta=BytesIO()
                    delta_encode(BytesIO(raw),BytesIO(target),delta,original_size=len(raw),output_size=len(target))
                    restored=BytesIO()
                    delta_decode(BytesIO(raw),BytesIO(delta.getvalue()),restored,original_size=len(raw),output_size=len(target))
                    self.assertEqual(restored.getvalue(),target)

    def test_foreign_same_filename_fails_before_native_parse_for_every_recipe(self):
        for package in PACKAGES:
            with self.subTest(package=package):
                profile=current(package)[2]
                source=profile.sources[0]
                codec=self.assets.get_archive_codec(source.archive.codec_id,source.archive.version)
                with patch.object(codec,'inspect',side_effect=AssertionError('Foreign source parsed')):
                    with self.assertRaises(GameAssetError)as caught:
                        inspect_sources({source.name:BytesIO(b'Owned foreign')},profile,self.assets,
                            context=NativePackageContext('en','en'),selected_sources=[source.name],import_kinds=['image'])
                self.assertEqual(caught.exception.code,'source_fingerprint')


if __name__=='__main__':
    unittest.main()
