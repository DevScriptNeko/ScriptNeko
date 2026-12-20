"""Frozen G00 recipe metadata only; never reads the installed games.

Owned mixed-format workspace edits live in test_rewrite_extended_pipeline;
codec-specific geometry/alias/palette tests live in test_rewrite_g00_extended.
"""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_reallive.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import ProfileBundleError, read_profile_bundle, validate_profile_sdk
from scriptneko.game_assets.workspace import create_workspace, profile_capabilities
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, profile_from_dict, profile_to_dict
from tools.game_profile_catalogs import run

ROOT = Path(__file__).resolve().parents[1]
PLANETARIAN = 'profile_planetarian_hd_es_graphics'
REWRITE = 'profile_rewrite_plus_graphics'
# Admission-only hashes independently checked against the completed source
# bindings seal. Public tests need neither that private report nor game files.
EXPECTED = {
    PLANETARIAN: {
        'suffix': 'g00-build-9521431', 'minimum': '2.20.0', 'physical': 61, 'images': 61, 'opaque': 0, 'frames': 300,
        'sources_sha256': '13bcfc34fef36f1bd195837526c5322ed161ff1e124f00f6c30b284b5e5d24e4',
        'variants': {'g00-type0-v1': 7, 'g00-type2-single-region-v1': 6, 'g00-type2-regions-v1': 48},
    },
    REWRITE: {
        'suffix': 'g00-build-9931954', 'minimum': '2.21.0', 'physical': 4160, 'images': 4159, 'opaque': 1, 'frames': 9893,
        'sources_sha256': '37a99d5a2654d46f3d306829fe13fc6e9f39c83cd2340e516b327aa6cc8be83d',
        'variants': {'g00-type0-v1': 885, 'g00-type2-single-region-v1': 2667, 'g00-type2-regions-v1': 154,
                     'g00-type1-indexed-v1': 185, 'g00-type1-indexed-flush-v1': 28,
                     'g00-type2-regions-flush-v1': 10, 'g00-type2-linked-regions-v1': 227,
                     'g00-type2-sparse-regions-v1': 3},
    },
}
OLD_VARIANTS = {'g00-type0-v1', 'g00-type2-single-region-v1'}


class G00GameProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifests, cls.bundles, cls.profiles = {}, {}, {}
        for package in EXPECTED:
            folder = plugin_path(ROOT / 'plugins', package)
            cls.manifests[package] = json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))
            cls.bundles[package] = json.loads((folder / 'profiles.json').read_text(encoding='utf-8'))
            cls.profiles[package] = profile_from_dict(cls.bundles[package]['profiles'][0])

    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No requests')))

    def providers(self):
        context = PluginContext('vn_reallive')
        setup(context)
        assets = GameAssetRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        return assets, FormatRegistry()

    def test_inert_data_only_packages_schema_canonical_bundles_and_sdk_minimum(self):
        validator = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8')))
        for package, expected in EXPECTED.items():
            with self.subTest(package=package):
                folder, manifest, profile = plugin_path(ROOT / 'plugins', package), self.manifests[package], self.profiles[package]
                validate_manifest(manifest)
                self.assertEqual(manifest['version'], '1.0.0')
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertEqual(manifest['min_sdk'], expected['minimum'])
                self.assertIs(manifest['enabled_by_default'], False)
                self.assertNotIn('entrypoint', manifest)
                self.assertEqual(manifest['game_profiles_file'], 'profiles.json')
                self.assertEqual(manifest['game_profiles'], [package + ':' + expected['suffix']])
                self.assertEqual({path.name for path in folder.iterdir()},
                                 {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                self.assertTrue(all(path.is_file() and not path.is_symlink() for path in folder.iterdir()))
                self.assertEqual(self.bundles[package]['schema_version'], 1)
                self.assertEqual(len(self.bundles[package]['profiles']), 1)
                self.assertEqual(profile_to_dict(profile), self.bundles[package]['profiles'][0])
                validator.validate(self.bundles[package]['profiles'][0])
                self.assertEqual(read_profile_bundle(folder, manifest), (profile,))
                self.assertIn('MIT License', (folder / 'LICENSE').read_text(encoding='utf-8'))

    def test_exact_all_physical_fingerprints_and_variant_counts_match_frozen_admission(self):
        for package, expected in EXPECTED.items():
            with self.subTest(package=package):
                profile = self.profiles[package]
                sources = profile_to_dict(profile)['sources']
                raw = json.dumps(sources, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                self.assertEqual(sha256(raw).hexdigest(), expected['sources_sha256'])
                self.assertEqual(len(sources), expected['physical'])
                names = [source.name for source in profile.sources]
                self.assertEqual(names, sorted(names))
                self.assertEqual(len(names), len(set(names)))
                counts = Counter(rule.kind for source in profile.sources for rule in source.rules)
                self.assertEqual(dict(counts), {'image': expected['images'], **({'passthrough': expected['opaque']} if expected['opaque'] else {})})
                variants = Counter(rule.codec.config['variant'] for source in profile.sources for rule in source.rules if rule.kind == 'image')
                self.assertEqual(dict(variants), expected['variants'])
                self.assertEqual(sum(variants.values()) + expected['opaque'], expected['physical'])
                for claim in (f"{expected['physical']} physical sources", f"{expected['images']} qualified G00 images",
                              f"{expected['frames']} SDK frame views", f"{expected['opaque']} explicitly opaque"):
                    self.assertIn(claim, profile.description)
                self.assertIn('not every native image', profile.description)
        # The invalid image extent has an admitted, opaque transport binding;
        # its body is never passed to an image codec by this recipe.
        opaque = [source for source in self.profiles[REWRITE].sources if source.rules[0].kind == 'passthrough']
        self.assertEqual(len(opaque), 1)
        self.assertEqual((opaque[0].rules[0].pattern, opaque[0].rules[0].codec), ('*', None))

    def test_each_source_has_one_explicit_single_file_and_correct_versioned_image_variant(self):
        assets, formats = self.providers()
        for package, profile in self.profiles.items():
            with self.subTest(package=package):
                self.assertEqual(profile.version, '1.0.0')
                self.assertIsNone(profile.vndb_id)
                self.assertEqual(profile_capabilities(profile, assets, formats), {'read': True, 'write': True, 'reason': None})
                for source in profile.sources:
                    self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_reallive:single-file', '1.0.0'))
                    self.assertEqual(dict(source.archive.config), {'member_name': source.name})
                    self.assertRegex(source.sha256, r'^[0-9a-f]{64}$')
                    self.assertEqual(Path(source.name).suffix.lower(), '.g00')
                    self.assertEqual(len(source.rules), 1)
                    rule = source.rules[0]
                    self.assertEqual((rule.pattern, rule.excludes), ('*', ()))
                    if rule.kind == 'image':
                        variant = rule.codec.config['variant']
                        self.assertEqual(dict(rule.codec.config), {'variant': variant})
                        expected = ('vn_reallive:g00', '1.0.1') if variant in OLD_VARIANTS else ('vn_reallive:g00-extended', '1.0.0')
                        self.assertEqual((rule.codec.codec_id, rule.codec.version), expected)
                        codec = assets.get_image_codec(*expected)
                        self.assertEqual(codec.variant(rule.codec.config), variant)
                    else:
                        self.assertEqual((rule.kind, rule.codec), ('passthrough', None))

    def test_large_rewrite_bundle_cannot_claim_the_old_sdk_floor(self):
        validate_profile_sdk((self.profiles[PLANETARIAN],), '2.20.0')
        validate_profile_sdk((self.profiles[REWRITE],), '2.21.0')
        with self.assertRaises(ProfileBundleError) as caught:
            read_profile_bundle(plugin_path(ROOT / 'plugins', REWRITE), self.manifests[REWRITE] | {'min_sdk': '2.20.0'})
        self.assertEqual(caught.exception.code, 'profile_bundle_sdk')

    def test_catalog_release_parity_and_profile_discovery_import_no_code_or_activation(self):
        self.assertEqual(run(ROOT / 'plugins', only=list(EXPECTED)), {'plugins': 2, 'profiles': 2, 'errors': []})
        with TemporaryDirectory() as temporary, patch('importlib.util.spec_from_file_location', side_effect=AssertionError('Data profile imported code')):
            manager = PluginManager(ROOT / 'plugins', data_root=Path(temporary), config_getter=lambda: {})
            self.addCleanup(manager.shutdown)
            for package, profile in self.profiles.items():
                folder, manifest = plugin_path(ROOT / 'plugins', package), self.manifests[package]
                header = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
                self.assertEqual({field: header[field] for field in HEADER_FIELDS}, {field: getattr(profile, field) for field in HEADER_FIELDS})
                self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
                self.assertNotIn('vndb_id', header)
                self.assertFalse(manager.enabled(package))
                context = manager.load(package)
                self.assertEqual(tuple(context.game_profiles), (profile.profile_id,))
                self.assertEqual(profile_to_dict(context.game_profiles[profile.profile_id]), profile_to_dict(profile))
                self.assertFalse(context.formats or context.archive_codecs or context.image_codecs)
                self.assertIsNone(context.host)
                self.assertIsNone(context.data_dir)
                self.assertFalse(manager.enabled(package))
                self.assertFalse(manager.enabled('vn_reallive'))

    def test_original_fingerprint_refuses_owned_foreign_input_before_archive_or_pixel_decoder(self):
        assets, formats = self.providers()
        # Cover every explicit variant and the opaque source; not just the
        # first (usually type0) physical file in each large recipe.
        for package, profile in self.profiles.items():
            representatives = {}
            for source in profile.sources:
                rule = source.rules[0]
                role = (rule.kind, None if rule.codec is None else rule.codec.config['variant'])
                representatives.setdefault(role, source)
            self.assertEqual(len(representatives), len(EXPECTED[package]['variants']) + EXPECTED[package]['opaque'])
            with TemporaryDirectory() as temporary, ExitStack() as guards:
                guards.enter_context(patch.object(assets, 'inspect', side_effect=AssertionError('Foreign source reached archive reader')))
                guards.enter_context(patch.object(assets, 'decode', side_effect=AssertionError('Foreign source reached image decoder')))
                for ordinal, (role, source) in enumerate(representatives.items()):
                    destination = Path(temporary) / f'foreign-{ordinal}'
                    with self.subTest(package=package, role=role), self.assertRaises(GameAssetError) as caught:
                        create_workspace({source.name: BytesIO(b'Owned foreign bytes; no image data')}, profile,
                                         destination, assets, formats, context=NativePackageContext('en', 'pl'),
                                         selected_sources=[source.name], import_kinds=['image'], reserve_bytes=0)
                    self.assertEqual(caught.exception.code, 'source_fingerprint')
                    self.assertFalse(destination.exists())


if __name__ == '__main__':
    unittest.main()
