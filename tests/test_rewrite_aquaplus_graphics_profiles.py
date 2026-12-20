"""Asset-free PatternFade recipes and owned native host roundtrips."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (GameAssetError, NativePackageContext, decode_png_rgba,
                           encode_rgba_png, profile_from_dict, profile_to_dict)
from test_rewrite_aquaplus_container import fixture
from test_rewrite_steam_tex import packed_tokens, parts_tail, texture

ROOT = Path(__file__).resolve().parents[1]
FOLDER = plugin_path(ROOT / 'plugins', 'profile_aquaplus_steam_graphics')
FIXED = 'steam-texture-rgba-fixed-tokens-v1'
EXPECTED = {
    '6086398': ('caafb4826047b6ad3daea53e5421ec886a1ecbcdadcbe814c94a8a873fcd4021', 90),
    '6150670': ('3d5d3eebbe27edaeb1db1479a1609269359f2719f79fed55b9f6c567b78c705e', 102),
}


class AquaplusGraphicsProfilesTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((FOLDER / 'plugin.json').read_text('utf-8'))
        self.bundle = json.loads((FOLDER / 'profiles.json').read_text('utf-8'))
        self.profiles = [profile_from_dict(value) for value in self.bundle['profiles']]

    def manager(self, root):
        manager = PluginManager(ROOT / 'plugins', data_root=root / 'plugin-data',
            config_getter=lambda: {'PLUGINS': {'vn_aquaplus_container': {'enabled': True}}})
        self.addCleanup(manager.shutdown)
        return manager

    def owned_profile(self, ordinal, raw):
        value = profile_to_dict(self.profiles[ordinal])
        value['profile_id'] = 'profile_aquaplus_steam_graphics:owned-' + str(ordinal)
        value['sources'][0]['sha256'] = sha256(raw).hexdigest()
        return profile_from_dict(value)

    def test_inert_two_recipe_package_canonical_schema_and_license(self):
        validate_manifest(self.manifest)
        self.assertEqual(self.manifest['min_sdk'], '2.20.0')
        self.assertFalse(self.manifest['enabled_by_default'])
        self.assertEqual(self.manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', self.manifest)
        self.assertEqual({p.name for p in FOLDER.iterdir()},
            {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual(self.bundle['schema_version'], 1)
        self.assertEqual(len(self.profiles), 2)
        self.assertEqual(self.manifest['game_profiles'], [p.profile_id for p in self.profiles])
        self.assertEqual([profile_to_dict(p) for p in self.profiles], self.bundle['profiles'])
        self.assertIn('MIT License', (FOLDER / 'LICENSE').read_text('utf-8'))
        self.assertLess((FOLDER / 'profiles.json').stat().st_size, 16 * 1024**2)

    def test_exact_native_source_and_fixed_token_bindings(self):
        for profile, build in zip(self.profiles, EXPECTED):
            with self.subTest(build=build):
                expected_sha, count = EXPECTED[build]
                self.assertTrue(profile.profile_id.endswith('patternfade-build-' + build))
                self.assertEqual(profile.version, '1.0.0')
                self.assertIsNone(profile.vndb_id)
                self.assertEqual(len(profile.sources), 1)
                source = profile.sources[0]
                self.assertEqual((source.name, source.sha256), ('Data/PatternFade.sdat', expected_sha))
                self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_aquaplus_container:sdat', '1.0.0'))
                self.assertEqual(dict(source.archive.config), {'variant': 'steam-filename-pack-v1'})
                self.assertEqual(len(source.rules), 1)
                rule = source.rules[0]
                self.assertEqual((rule.pattern, rule.kind), ('*.tex', 'image'))
                self.assertEqual((rule.codec.codec_id, rule.codec.version), ('vn_aquaplus_container:tex', '1.0.0'))
                self.assertEqual(dict(rule.codec.config), {'variant': FIXED})
                self.assertIn(str(count), profile.description)
                self.assertIn('arbitrary image edits can be refused', profile.description)

    def test_catalog_and_public_host_registry_resolve_without_profile_code(self):
        catalog = read_profile_catalog({'path': FOLDER, 'manifest': self.manifest})
        with TemporaryDirectory() as temporary:
            manager = self.manager(Path(temporary))
            engine = manager.load('vn_aquaplus_container')
            context = manager.load('profile_aquaplus_steam_graphics')
            self.assertFalse(context.formats)
            self.assertFalse(context.archive_codecs)
            self.assertFalse(context.image_codecs)
            for profile in self.profiles:
                self.assertEqual(profile_to_dict(context.game_profiles[profile.profile_id]), profile_to_dict(profile))
                header = catalog[profile.profile_id]
                self.assertEqual((header['platform'], header['distribution']), ('windows', 'unknown'))
                for key in ('name', 'engine', 'edition', 'version'):
                    self.assertEqual(header[key], getattr(profile, key))
                source = profile.sources[0]
                archive = engine.archive_codecs[source.archive.codec_id]
                image = engine.image_codecs[source.rules[0].codec.codec_id]
                self.assertEqual(archive.version, source.archive.version)
                self.assertEqual(image.version, source.rules[0].codec.version)
                archive.validate_config(source.archive.config)
                image.validate_config(source.rules[0].codec.config)

    def test_foreign_source_rejected_before_native_inspection(self):
        native = fixture([('owned.tex', texture(tail=parts_tail(3, 2)))])
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            manager = self.manager(base)
            manager.load('vn_aquaplus_container')
            registry = GameAssetRegistry()
            manager.register_game_assets(registry, plugin_id='vn_aquaplus_container')
            with patch.object(registry, 'inspect', side_effect=AssertionError('foreign source inspected')):
                for ordinal, profile in enumerate(self.profiles):
                    with self.subTest(ordinal=ordinal), self.assertRaises(GameAssetError) as error:
                        create_workspace({'Data/PatternFade.sdat': BytesIO(native)}, profile,
                            base / f'foreign-{ordinal}', registry, FormatRegistry(),
                            context=NativePackageContext('en', 'pl'), import_kinds=['image'])
                    self.assertEqual(error.exception.code, 'source_fingerprint')

    def test_malformed_metadata_and_foreign_inner_tail_cannot_silently_bind(self):
        for change in ('sha', 'path'):
            value = deepcopy(self.bundle['profiles'][0])
            value['sources'][0]['sha256' if change == 'sha' else 'name'] = 'f' * 63 if change == 'sha' else '../PatternFade.sdat'
            with self.subTest(change=change), self.assertRaises(GameAssetError):
                profile_from_dict(value)
        native = fixture([('owned.tex', texture(tail=b'Owned unqualified tail'))])
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            manager = self.manager(base)
            manager.load('vn_aquaplus_container')
            registry = GameAssetRegistry()
            manager.register_game_assets(registry, plugin_id='vn_aquaplus_container')
            with self.assertRaises(GameAssetError) as error:
                create_workspace({'Data/PatternFade.sdat': BytesIO(native)}, self.owned_profile(0, native),
                    base / 'malformed-tail', registry, FormatRegistry(),
                    context=NativePackageContext('en', 'pl'), import_kinds=['image'])
            self.assertEqual(error.exception.code, 'variant')

    def test_owned_host_noop_changed_export_and_opaque_member_both_recipes(self):
        pixels = b'\1\2\3\4\5\6\7\10'
        tex = texture(2, 1, pixels, tail=parts_tail(2, 1))
        opaque = b'Owned opaque payload; no game contents'
        native = fixture([('owned.tex', tex), ('owned.bin', opaque)])
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            manager = self.manager(base)
            manager.load('vn_aquaplus_container')
            registry, formats = GameAssetRegistry(), FormatRegistry()
            manager.register_game_assets(registry, plugin_id='vn_aquaplus_container')
            for ordinal in range(2):
                profile = self.owned_profile(ordinal, native)
                source_spec = profile.sources[0]
                workspace = create_workspace({source_spec.name: BytesIO(native)}, profile,
                    base / f'workspace-{ordinal}', registry, formats,
                    context=NativePackageContext('en', 'pl'), import_kinds=['image'])
                self.assertEqual(len(workspace.manifest['assets']), 1)
                self.assertTrue(workspace.manifest['native_export_supported'])
                noop = export_workspace(workspace.root, base / f'noop-{ordinal}', registry, formats)
                self.assertEqual((noop.root / source_spec.name).read_bytes(), native)
                asset = workspace.manifest['assets'][0]
                target_pixels = b'\x77' * len(pixels)
                output = export_workspace(workspace.root, base / f'changed-{ordinal}', registry, formats,
                    image_replacements={asset['frames'][0]['image_path']: encode_rgba_png(2, 1, target_pixels)})
                self.assertEqual(output.manifest['sources'][0]['changed_members'], 1)
                with (output.root / source_spec.name).open('rb') as source:
                    index = registry.inspect(source_spec.archive.codec_id, source, source_spec.archive.config)
                    for member in index.members:
                        data = BytesIO()
                        registry.read_member(source_spec.archive.codec_id, source, index, member.key, data, source_spec.archive.config)
                        if member.name.endswith('.bin'):
                            self.assertEqual(data.getvalue(), opaque)
                        else:
                            document = registry.decode(source_spec.rules[0].codec.codec_id,
                                data.getvalue(), source_spec.rules[0].codec.config)
                            self.assertEqual(decode_png_rgba(document.frames[0].png), (2, 1, target_pixels))
                            self.assertEqual(len(data.getvalue()), len(tex))
                            self.assertEqual(data.getvalue()[:48], tex[:48])

    def test_owned_host_refuses_backreference_conflict(self):
        packed, pixels = packed_tokens([1, 2, 3, 4, (4, 4)])
        tex = texture(2, 1, pixels, packed=packed, tail=parts_tail(2, 1))
        native = fixture([('owned.tex', tex)])
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            manager = self.manager(base)
            manager.load('vn_aquaplus_container')
            registry, formats = GameAssetRegistry(), FormatRegistry()
            manager.register_game_assets(registry, plugin_id='vn_aquaplus_container')
            workspace = create_workspace({'Data/PatternFade.sdat': BytesIO(native)}, self.owned_profile(0, native),
                base / 'workspace', registry, formats, context=NativePackageContext('en', 'pl'), import_kinds=['image'])
            asset = workspace.manifest['assets'][0]
            target = encode_rgba_png(2, 1, bytes([pixels[0] ^ 1]) + pixels[1:])
            with self.assertRaises(GameAssetError) as error:
                export_workspace(workspace.root, base / 'refused', registry, formats,
                    image_replacements={asset['frames'][0]['image_path']: target})
            self.assertEqual(error.exception.code, 'representability')


if __name__ == '__main__':
    unittest.main()
