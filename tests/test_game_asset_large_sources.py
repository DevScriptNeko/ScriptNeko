"""Owned 4160-file/8192-boundary coverage; no installed games or live data."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from jsonschema import Draft202012Validator

from plugin_manager import PluginManager
from scriptneko.adapters.game_asset_exports import GameAssetExports
from scriptneko.adapters.native_game_uploads import NativeGameUploads
from scriptneko.formats import FormatRegistry
from scriptneko.game_application.native import GameApplicationError, _plan
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.profile_bundle import ProfileBundleError, read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (
    CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile, GameSource,
    MAX_GAME_SOURCES, NativeFile, NativePackageContext, PluginError,
    SingleFileArchiveCodec, profile_from_dict, profile_to_dict,
)

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = 'large_profiles:owned'


def generated(count):
    rules = (GameAssetRule('*', 'passthrough'),)
    sources = tuple(GameSource(f'owned/{i:04d}.bin', CodecRef('owned:file', '1.0.0',
        {'member_name': f'owned/{i:04d}.bin'}), rules) for i in range(count))
    return GameProfile(IDENTITY, '1.0.0', 'Owned source set', 'Generated', 'Synthetic', sources)


class LargeSourcesTests(unittest.TestCase):
    def test_schema_and_canonical_model_share_8192_boundary(self):
        self.assertEqual(MAX_GAME_SOURCES, 8192)
        profile = generated(MAX_GAME_SOURCES)
        raw = profile_to_dict(profile)
        schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator(schema)
        validator.validate(raw)
        self.assertEqual(len(profile_from_dict(raw).sources), MAX_GAME_SOURCES)
        raw['sources'].append({**raw['sources'][-1], 'name': 'owned/extra.bin'})
        self.assertFalse(validator.is_valid(raw))
        with self.assertRaises(GameAssetError):
            profile_from_dict(raw)

    def test_physical_count_includes_package_files_and_loose_sources(self):
        archive = CodecRef('owned:package', '1.0.0')
        rules = (GameAssetRule('*', 'passthrough'),)
        files = tuple(NativeFile(f'owned/{i}.bin') for i in range(MAX_GAME_SOURCES - 1))
        package = GamePackage(files[0].name, archive, files, rules)
        loose = GameSource('extra.bin', CodecRef('owned:file', '1.0.0'), rules)
        profile = GameProfile(IDENTITY, '1.0.0', 'Owned', 'Generated', 'Synthetic', (package, loose))
        self.assertEqual(profile_to_dict(profile_from_dict(profile_to_dict(profile))), profile_to_dict(profile))
        with self.assertRaises(GameAssetError):
            GameProfile(IDENTITY, '1.0.0', 'Owned', 'Generated', 'Synthetic',
                (package, loose, GameSource('extra2.bin', loose.archive, rules)))

    def test_data_only_large_profile_requires_explicit_sdk_221_floor(self):
        value = {'schema_version': 1, 'profiles': [profile_to_dict(generated(4160))]}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'profiles.json').write_text(json.dumps(value), encoding='utf-8')
            manifest = {'id': 'large_profiles', 'game_profiles_file': 'profiles.json',
                'game_profiles': [IDENTITY], 'min_sdk': '2.20.0'}
            with self.assertRaises(ProfileBundleError) as caught:
                read_profile_bundle(root, manifest)
            self.assertEqual(caught.exception.code, 'profile_bundle_sdk')
            manifest['min_sdk'] = '2.21.0'
            self.assertEqual(len(read_profile_bundle(root, manifest)[0].sources), 4160)
            value['profiles'][0]['sources'] = value['profiles'][0]['sources'][:4096]
            (root / 'profiles.json').write_text(json.dumps(value), encoding='utf-8')
            manifest['min_sdk'] = '2.20.0'
            self.assertEqual(len(read_profile_bundle(root, manifest)[0].sources), 4096)

    def test_executable_profile_has_the_same_sdk_floor_as_data_only_package(self):
        for minimum in ('2.20.0', '2.21.0'):
            with self.subTest(minimum=minimum), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                folder = root / 'plugins/large_profiles'
                folder.mkdir(parents=True)
                manifest = {'id': 'large_profiles', 'name': 'Owned large profile', 'version': '1.0.0',
                    'api_version': 2, 'min_sdk': minimum, 'enabled_by_default': False,
                    'entrypoint': 'plugin.py', 'capabilities': ['game_profiles'], 'game_profiles': [IDENTITY]}
                (folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
                (folder / 'plugin.py').write_text(
                    'from scriptneko.sdk import CodecRef,GameAssetRule,GameProfile,GameSource\n'
                    'def setup(context):\n'
                    ' sources=tuple(GameSource(f"owned/{i}.bin",CodecRef("owned:file","1.0.0"),'
                    '(GameAssetRule("*","passthrough"),)) for i in range(4160))\n'
                    ' context.register_game_profile(GameProfile("large_profiles:owned","1.0.0",'
                    '"Owned","Generated","Synthetic",sources))\n', encoding='utf-8')
                manager = PluginManager(root / 'plugins', data_root=root / 'state')
                try:
                    if minimum == '2.20.0':
                        with self.assertRaises(PluginError):
                            manager.load('large_profiles')
                    else:
                        context = manager.load('large_profiles')
                        self.assertEqual(len(context.game_profiles[IDENTITY].sources), 4160)
                finally:
                    manager.shutdown()

    def test_upload_delivery_and_application_admit_8192_then_refuse_excess(self):
        declarations = [{'name': f'owned/{i:04d}.bin', 'size': 1} for i in range(MAX_GAME_SOURCES)]
        self.assertEqual(len(NativeGameUploads._files(declarations)), MAX_GAME_SOURCES)
        delivery = [{'name': row['name'], 'size': 1, 'sha256': '0' * 64} for row in declarations]
        outputs, _ = GameAssetExports._bundle_outputs({'outputs': delivery})
        self.assertEqual(len(outputs), MAX_GAME_SOURCES)
        plan = {'schema_version': 1, 'project_id': 'a' * 32, 'source_import_id': 'b' * 32,
                'fingerprint': 'c' * 64, 'files': [{**row, 'path': row['name']} for row in delivery]}
        self.assertEqual(len(_plan(plan)['files']), MAX_GAME_SOURCES)
        declarations.append({'name': 'excess.bin', 'size': 1})
        with self.assertRaises(GameAssetError):
            NativeGameUploads._files(declarations)
        delivery.append({'name': 'excess.bin', 'size': 1, 'sha256': '0' * 64})
        with self.assertRaises(GameAssetError):
            GameAssetExports._bundle_outputs({'outputs': delivery})
        plan['files'].append({**delivery[-1], 'path': 'excess.bin'})
        with self.assertRaises(GameApplicationError):
            _plan(plan)
        declarations[0]['size'] = 16 * 1024**3
        with self.assertRaises(GameAssetError):
            NativeGameUploads._files(declarations[:-1])

    def test_owned_4160_source_workspace_noop_export_retains_every_source(self):
        count = 4160
        profile = generated(count)
        registry, formats = GameAssetRegistry(), FormatRegistry()
        registry.register_archive_codec(SingleFileArchiveCodec('owned:file'))
        sources = {source.name: BytesIO(bytes([index % 256])) for index, source in enumerate(profile.sources)}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = create_workspace(sources, profile, root / 'workspace', registry, formats,
                context=NativePackageContext('en', 'pl'))
            self.assertEqual(len(workspace.manifest['sources']), count)
            exported = export_workspace(workspace.root, root / 'export', registry, formats)
            self.assertEqual(len(exported.manifest['sources']), count)
            for index, source in enumerate(profile.sources):
                self.assertEqual((exported.root / source.name).read_bytes(), bytes([index % 256]))


if __name__ == '__main__':
    unittest.main()
