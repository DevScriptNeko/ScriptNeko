"""Generated-only profile and host checks; never reads an installed game.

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
from scriptneko.sdk import GameAssetError,NativePackageContext,PluginContext,profile_to_dict
from tests.test_rewrite_renpy_container import fixture as rpa_fixture
from tests.test_gierki_added_renpy_dialects import fixture as rpyc_fixture,say,text

ROOT=Path(os.environ.get('SN_TEST_PROJECT_ROOT',Path(__file__).resolve().parents[1])).resolve()
PROFILE_ROOT=Path(os.environ.get('SN_TEST_PROFILE_ROOT',ROOT)).resolve()
PACKAGE='profile_fatal_twelve_dialogues'
VARIANT='rpyc-7.3.5.606-unlocked-literals-v1'
SOURCE_SHA='03fac5bbc8426e1710151888c36da8e8395e71e2fb8c011f8601ccb7d6555fdd'

def current():
    folder=plugin_path(PROFILE_ROOT / 'plugins', PACKAGE)
    manifest=json.loads((folder/'plugin.json').read_text(encoding='utf-8'))
    return folder,manifest,read_profile_bundle(folder,manifest)[0]

class FatalTwelveProfile(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request',side_effect=AssertionError('No providers')))
        context=PluginContext('vn_renpy_container');setup(context)
        self.assets,self.formats=GameAssetRegistry(),FormatRegistry()
        for codec in context.archive_codecs.values():self.assets.register_archive_codec(codec)
        for adapter in context.formats.values():self.formats.register(adapter)

    def test_disabled_exact_schema_catalog_and_all_explicit_rules(self):
        folder,manifest,profile=current();validate_manifest(manifest)
        Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))).validate(profile_to_dict(profile))
        self.assertEqual({p.name for p in folder.iterdir()},{'plugin.json','profiles.json','profile-catalog.json','README.md','LICENSE'})
        self.assertEqual((folder/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
        self.assertFalse(manifest['enabled_by_default']);self.assertEqual(manifest['capabilities'],['game_profiles'])
        self.assertNotIn('entrypoint',manifest);self.assertNotIn('dependencies',manifest)
        catalog=read_profile_catalog({'path':folder,'manifest':manifest})[profile.profile_id]
        self.assertEqual({key:catalog[key] for key in HEADER_FIELDS},{key:getattr(profile,key) for key in HEADER_FIELDS})
        self.assertEqual((catalog['platform'],catalog['distribution']),('windows','unknown'))
        self.assertEqual(profile_capabilities(profile,self.assets,self.formats),{'read':True,'write':True,'reason':None})
        source,=profile.sources
        self.assertEqual((source.name,source.sha256),('game/scenario.rpa',SOURCE_SHA))
        self.assertEqual((source.archive.codec_id,dict(source.archive.config)),
                         ('vn_renpy_container:rpa3-py2',{'variant':'rpa-3.0-python2-single-segment-v1'}))
        self.assertEqual(len(source.rules),29)
        self.assertEqual(len({rule.pattern for rule in source.rules}),29)
        for rule in source.rules:
            self.assertTrue(rule.pattern.startswith('scenario/') and rule.pattern.endswith('.rpyc'))
            self.assertFalse(any(c in rule.pattern for c in '*?[]'))
            self.assertEqual((rule.kind,rule.codec.codec_id,rule.codec.version,dict(rule.codec.config)),
                ('dialogue','vn_renpy_container:rpyc-editable','1.0.0',{'variant':VARIANT}))

    def test_unrelated_build_refused_before_archive_parser(self):
        profile=current()[2];source=profile.sources[0]
        codec=self.assets.get_archive_codec(source.archive.codec_id,source.archive.version)
        with patch.object(codec,'inspect',side_effect=AssertionError('Foreign build reached parser')):
            with self.assertRaises(GameAssetError) as error:
                inspect_sources({source.name:BytesIO(b'Owned foreign build')},profile,self.assets,
                                context=NativePackageContext('en','pl'),import_kinds=['dialogue'])
        self.assertEqual(error.exception.code,'source_fingerprint')

    def test_synthetic_host_import_equal_edit_reimport_and_delta(self):
        product=current()[2];source=product.sources[0];rule=source.rules[0]
        native=rpyc_fixture([say(text('Owned speech'))],VARIANT)
        original=rpa_fixture([(rule.pattern,native),('owned-unselected.bin',b'opaque')],protocol=2)
        source=replace(source,sha256=sha256(original).hexdigest(),rules=(rule,))
        profile=replace(product,profile_id='owned:fatal-test',sources=(source,))
        with tempfile.TemporaryDirectory(prefix='sn-owned-fatal-') as directory:
            root=Path(directory)
            work=create_workspace({source.name:BytesIO(original)},profile,root/'work',self.assets,self.formats,
                                  context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
            self.assertEqual(len(work.manifest['assets']),1)
            noop=export_workspace(work.root,root/'noop',self.assets,self.formats,reserve_bytes=0)
            self.assertEqual((noop.root/source.name).read_bytes(),original)
            item=work.manifest['assets'][0];adapter=self.formats.get(rule.codec.codec_id)
            document=adapter.parse((work.root/item['document_path']).read_bytes(),dict(rule.codec.config))
            self.assertEqual(adapter.render(document,{document.units[0].key:document.units[0].source},dict(rule.codec.config)),native)
            changed_doc=adapter.render(document,{document.units[0].key:'Owned new speech'},dict(rule.codec.config))
            changed=export_workspace(work.root,root/'changed',self.assets,self.formats,
                    document_replacements={item['document_path']:changed_doc},reserve_bytes=0)
            output=(changed.root/source.name).read_bytes();self.assertEqual(output[34:len(original)],original[34:])
            changed_profile=replace(profile,sources=(replace(source,sha256=sha256(output).hexdigest()),))
            fresh=create_workspace({source.name:BytesIO(output)},changed_profile,root/'fresh',self.assets,self.formats,
                                   context=NativePackageContext('en','pl'),import_kinds=['dialogue'],reserve_bytes=0)
            fresh_doc=adapter.parse((fresh.root/fresh.manifest['assets'][0]['document_path']).read_bytes(),dict(rule.codec.config))
            self.assertEqual(fresh_doc.units[0].source,'Owned new speech')
            delta,applied=BytesIO(),BytesIO()
            encode(BytesIO(original),BytesIO(output),delta,original_size=len(original),output_size=len(output))
            decode(BytesIO(original),BytesIO(delta.getvalue()),applied,original_size=len(original),output_size=len(output))
            self.assertEqual(applied.getvalue(),output)

if __name__=='__main__':unittest.main(verbosity=2)
