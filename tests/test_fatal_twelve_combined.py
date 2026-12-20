"""Synthetic four-source combined profile checks; never reads a game.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_renpy_container.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS,read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace,export_workspace,inspect_sources,profile_capabilities
from scriptneko.game_patches.delta import encode,decode
from scriptneko.sdk import GameAssetError,NativePackageContext,PluginContext,decode_png_rgba,encode_rgba_png,profile_to_dict
from tests.test_rewrite_renpy_container import fixture as rpa_fixture
from tests.test_gierki_added_renpy_dialects import fixture as rpyc_fixture,say,text

ROOT=Path(os.environ.get('SN_TEST_PROJECT_ROOT',Path(__file__).resolve().parents[1])).resolve()
PROFILE_ROOT=Path(os.environ.get('SN_TEST_PROFILE_ROOT',ROOT)).resolve()
PACKAGE='profile_fatal_twelve_combined'
VARIANT='rpyc-7.3.5.606-unlocked-literals-v1'
EXPECTED={'game/images.rpa':'7d156f5f932b25812791438965f005902c2bcd3b760374af11ebf59831e9a9aa',
          'game/system.rpa':'7b9e8d8164105dc597d6fd7b4c2d9ea0edcaf6b2f5f89e8f8ce36e033f04c7c7',
          'game/tl.rpa':'124e950280bbeb38fb38922c9af7b75b53ee0df23d327f9f13d32fd1f91aad16',
          'game/scenario.rpa':'03fac5bbc8426e1710151888c36da8e8395e71e2fb8c011f8601ccb7d6555fdd'}

def current():
    folder=plugin_path(PROFILE_ROOT / 'plugins', PACKAGE)
    manifest=json.loads((folder/'plugin.json').read_text(encoding='utf-8'))
    return folder,manifest,read_profile_bundle(folder,manifest)[0]

class FatalTwelveCombined(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request',side_effect=AssertionError('No providers')))
        context=PluginContext('vn_renpy_container');setup(context)
        self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():self.assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():self.assets.register_image_codec(codec)
        for adapter in context.formats.values():self.formats.register(adapter)

    def test_exact_sources_schema_disabled_catalog_and_codecs(self):
        folder,manifest,profile=current();validate_manifest(manifest)
        Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))).validate(profile_to_dict(profile))
        self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
        self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
        self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['capabilities'],['game_profiles'])
        self.assertNotIn('entrypoint',manifest);self.assertNotIn('dependencies',manifest)
        self.assertEqual({s.name:s.sha256 for s in profile.sources},EXPECTED)
        self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
        catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
        self.assertEqual({key:catalog[key] for key in HEADER_FIELDS},{key:getattr(profile,key) for key in HEADER_FIELDS})
        self.assertEqual((catalog['platform'],catalog['distribution']),('windows','unknown'))
        for source in profile.sources:
            self.assertEqual((source.archive.codec_id,dict(source.archive.config)),
                             ('vn_renpy_container:rpa3-py2',{'variant':'rpa-3.0-python2-single-segment-v1'}))
            if source.name=='game/scenario.rpa':
                self.assertEqual(len(source.rules),29)
                for rule in source.rules:
                    self.assertEqual((rule.kind,rule.codec.codec_id,rule.codec.version,dict(rule.codec.config)),
                        ('dialogue','vn_renpy_container:rpyc-editable','1.0.0',{'variant':VARIANT}))
            else:
                self.assertTrue(all(r.kind=='image' and r.codec.codec_id=='vn_renpy_container:raster' for r in source.rules))

    def test_unrelated_source_refused_before_archive_parser(self):
        profile=current()[2];source=profile.sources[0]
        codec=self.assets.get_archive_codec(source.archive.codec_id,source.archive.version)
        with patch.object(codec,'inspect',side_effect=AssertionError('Foreign build reached parser')):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({source.name:BytesIO(b'Owned foreign build')},profile,self.assets,
                    context=NativePackageContext('en','pl'),selected_sources=[source.name],import_kinds=['image'])
        self.assertEqual(error.exception.code,'source_fingerprint')

    def test_japanese_dialogue_gate_precedes_source_inspection(self):
        profile=current()[2];source=next(s for s in profile.sources if any(r.kind=='dialogue' for r in s.rules))
        self.assertEqual(profile.source_locales,('ja',))
        codec=self.assets.get_archive_codec(source.archive.codec_id,source.archive.version)
        with patch.object(codec,'inspect',side_effect=AssertionError('Wrong locale reached native parser')):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({source.name:BytesIO(b'Owned foreign source')},profile,self.assets,
                    context=NativePackageContext('en','pl'),selected_sources=[source.name],import_kinds=['dialogue'])
        self.assertEqual(error.exception.code,'source_locale')

    def test_four_source_host_edit_reimport_noop_and_delta(self):
        product=current()[2];png=encode_rgba_png(2,2,b'\x10\x20\x30\xff'*4)
        altered=encode_rgba_png(2,2,b'\x11\x20\x30\xff'+b'\x10\x20\x30\xff'*3)
        originals={};sources=[];dialog_rule=None
        for i,source in enumerate(product.sources):
            if source.name=='game/scenario.rpa':
                dialog_rule=source.rules[0]
                native=rpyc_fixture([say(text('Owned speech'))],VARIANT)
                members=[(dialog_rule.pattern,native),('owned-unselected.bin',b'opaque')]
                selected=(dialog_rule,)
            else:
                members=[('owned/fixture-'+str(i)+'.png',png),('owned-unselected.bin',b'opaque')]
                selected=source.rules
            original=rpa_fixture(members,protocol=2);originals[source.name]=original
            sources.append(replace(source,sha256=sha256(original).hexdigest(),rules=selected))
        profile=replace(product,profile_id='owned:fatal-combined',sources=tuple(sources))
        with tempfile.TemporaryDirectory(prefix='sn-owned-fatal-combined-') as directory:
            root=Path(directory)
            work=create_workspace({name:BytesIO(raw) for name,raw in originals.items()},profile,root/'work',
                  self.assets,self.formats,context=NativePackageContext('ja','pl'),
                  import_kinds=['dialogue','image'],reserve_bytes=0)
            self.assertEqual(len(work.manifest['assets']),4)
            noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
            for name,raw in originals.items():self.assertEqual((noop.root/name).read_bytes(),raw)
            image=next(item for item in work.manifest['assets'] if item['kind']=='image')
            text_item=next(item for item in work.manifest['assets'] if item['kind']=='dialogue')
            frame=image['frames'][0];adapter=self.formats.get(dialog_rule.codec.codec_id);cfg=dict(dialog_rule.codec.config)
            doc=adapter.parse((work.root/text_item['document_path']).read_bytes(),cfg)
            changed_doc=adapter.render(doc,{doc.units[0].key:'Owned changed speech'},cfg)
            edited=export_workspace(work.root,root/'edited',self.assets,self.formats,
                    image_replacements={frame['image_path']:altered},
                    document_replacements={text_item['document_path']:changed_doc},reserve_bytes=0)
            changed={name:(edited.root/name).read_bytes() for name in originals}
            modified={name for name in originals if changed[name]!=originals[name]}
            self.assertEqual(len(modified),2);self.assertIn('game/scenario.rpa',modified)
            for name in modified:self.assertEqual(changed[name][34:len(originals[name])],originals[name][34:])
            fresh_profile=replace(profile,sources=tuple(replace(s,sha256=sha256(changed[s.name]).hexdigest()) for s in sources))
            fresh=create_workspace({name:BytesIO(raw) for name,raw in changed.items()},fresh_profile,root/'fresh',
                   self.assets,self.formats,context=NativePackageContext('ja','pl'),import_kinds=['dialogue','image'],reserve_bytes=0)
            self.assertEqual(len(fresh.manifest['assets']),4)
            fresh_text=next(item for item in fresh.manifest['assets'] if item['kind']=='dialogue')
            fresh_doc=adapter.parse((fresh.root/fresh_text['document_path']).read_bytes(),cfg)
            self.assertEqual(fresh_doc.units[0].source,'Owned changed speech')
            pixels=[decode_png_rgba((fresh.root/item['frames'][0]['image_path']).read_bytes())[2]
                    for item in fresh.manifest['assets'] if item['kind']=='image']
            self.assertEqual(pixels.count(decode_png_rgba(altered)[2]),1)
            for name in modified:
                delta,applied=BytesIO(),BytesIO()
                encode(BytesIO(originals[name]),BytesIO(changed[name]),delta,original_size=len(originals[name]),output_size=len(changed[name]))
                decode(BytesIO(originals[name]),BytesIO(delta.getvalue()),applied,original_size=len(originals[name]),output_size=len(changed[name]))
                self.assertEqual(applied.getvalue(),changed[name])

if __name__=='__main__':unittest.main(verbosity=2)
