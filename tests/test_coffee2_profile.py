"""Metadata and provider closure for the disabled native Coffee 2 profile."""
from pathlib import Path
import json
import shutil
import tempfile
import unittest
from jsonschema import Draft202012Validator
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import profile_capabilities,validate_profile_context
from scriptneko.sdk import GameAssetError,NativePackageContext,profile_to_dict

ROOT=Path(__file__).resolve().parents[1]
FOLDER=plugin_path(ROOT / 'plugins', 'profile_coffee_talk2_localization')

class Coffee2Profile(unittest.TestCase):
    def test_pinned_metadata_schema_and_explicit_native_scope(self):
        manifest=json.loads((FOLDER/'plugin.json').read_text(encoding='utf-8'));validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(manifest['capabilities'],['game_profiles'])
        self.assertEqual((FOLDER/'LICENSE').read_bytes(),(ROOT/'LICENSE').read_bytes())
        profile=read_profile_bundle(FOLDER,manifest)[0]
        Draft202012Validator(json.loads((ROOT/'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))).validate(profile_to_dict(profile))
        self.assertEqual(profile.vndb_id,'v38812');self.assertEqual(len(profile.sources),2)
        files=[f for source in profile.sources for f in source.files]
        self.assertEqual(len(files),65)
        self.assertTrue(all(len(f.sha256)==64 for f in files))
        selected=[r for source in profile.sources for r in source.rules]
        self.assertEqual(sum(r.kind=='dialogue' for r in selected),25)
        self.assertEqual(sum(r.kind=='image' for r in selected),1)
        self.assertTrue(profile.sources[0].archive.config['enable_polish_when_ui_complete'])
        self.assertIn('831 positive game-specific Texture2D images',profile.description)
        self.assertEqual(profile.sources[1].archive.codec_id,'vn_unity_container:coffee2-native-game-graphics')
        catalog=read_profile_catalog({'path':FOLDER,'manifest':manifest})[profile.profile_id]
        self.assertEqual((catalog['platform'],catalog['distribution'],catalog['vndb_id']),('windows','unknown','v38812'))
        self.assertNotIn('D:\\',json.dumps(profile_to_dict(profile)))

    def test_isolated_provider_registration_and_language_gate(self):
        with tempfile.TemporaryDirectory(prefix='owned-coffee2-profile-') as temp:
            root=Path(temp);plugins=root/'plugins';plugins.mkdir()
            for name in ('vn_unity_container','vn_coffee2_localization','profile_coffee_talk2_localization'):
                shutil.copytree(plugin_path(ROOT / 'plugins', name),plugins/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            manager=PluginManager(plugins,config_getter=lambda:{},data_root=root/'data')
            try:
                self.assertFalse(manager.discovery_errors)
                assets,formats=GameAssetRegistry(),FormatRegistry()
                for name in ('vn_unity_container','vn_coffee2_localization'):
                    context=manager.load(name)
                    for codec in context.archive_codecs.values():assets.register_archive_codec(codec)
                    for codec in context.package_codecs.values():assets.register_package_codec(codec)
                    for codec in context.image_codecs.values():assets.register_image_codec(codec)
                    for codec in context.formats.values():formats.register(codec)
                context=manager.load('profile_coffee_talk2_localization')
                profile=next(iter(context.game_profiles.values()))
                self.assertEqual(profile_capabilities(profile,assets,formats),{'read':True,'write':True,'reason':None})
                validate_profile_context(profile,assets,NativePackageContext('en','pl'))
                with self.assertRaises(GameAssetError):validate_profile_context(profile,assets,NativePackageContext('en','ja'))
            finally:self.assertEqual(manager.shutdown(),[])

if __name__=='__main__':unittest.main(verbosity=2)
