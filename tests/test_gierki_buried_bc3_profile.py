from io import BytesIO
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'pyproject.toml').is_file() and (p / 'schemas').is_dir())
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from tests.profile_paths import plugin_path
from jsonschema import Draft202012Validator
from plugin_manifest import validate_manifest
from plugins.vn_unity_container.bc3_bundle import Bc3UnityTextureBundleCodec
from plugins.vn_unity_container.texture_bc3 import Bc3TextureCodec
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import inspect_sources, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, profile_to_dict

FOLDER = Path(os.environ.get('SCRIPTNEKO_BURIED_PROFILE_DIR', str(plugin_path(ROOT / 'plugins', 'profile_buried_bc3')))).resolve()


class StagedProfileTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_bytes())
        self.profile = read_profile_bundle(FOLDER, self.manifest)[0]

    def test_disabled_canonical_package_and_catalog(self):
        validate_manifest(self.manifest)
        self.assertEqual({p.name for p in FOLDER.iterdir()},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertEqual((FOLDER / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        raw = json.loads((FOLDER / 'profiles.json').read_bytes())['profiles'][0]
        self.assertEqual(raw, profile_to_dict(self.profile))
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_bytes())).validate(raw)
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})[self.profile.profile_id]
        self.assertEqual({k: catalog[k] for k in HEADER_FIELDS}, {k: getattr(self.profile, k) for k in HEADER_FIELDS})

    def test_exact_provider_and_wrong_source_refusal(self):
        assets, formats = GameAssetRegistry(), FormatRegistry()
        assets.register_archive_codec(Bc3UnityTextureBundleCodec())
        assets.register_image_codec(Bc3TextureCodec())
        self.assertEqual(profile_capabilities(self.profile, assets, formats), {'read': True, 'write': True, 'reason': None})
        source = self.profile.sources[0]
        self.assertEqual(len(source.rules), 1)
        self.assertEqual(source.rules[0].pattern, 'node-000000/class-28/path-p2494037319327350013.texture2d')
        with self.assertRaises(GameAssetError) as error:
            inspect_sources({source.name: BytesIO(b'owned wrong source')}, self.profile, assets,
                            context=NativePackageContext('und', 'und'))
        self.assertEqual(error.exception.code, 'source_fingerprint')


if __name__ == '__main__':
    unittest.main()
