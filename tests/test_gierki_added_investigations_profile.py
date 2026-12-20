"""Owned exact-recipe checks; no game reads. SPDX-License-Identifier: GPL-3.0-only."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.profile_paths import plugin_path
from plugin_manifest import validate_manifest
from plugins.vn_unity_container.bundle_textures import UnityTextureBundleCodec, VARIANT as BUNDLE
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT as PLAIN
from plugins.vn_unity_container.plugin import setup
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.packages import profile_files
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import (create_workspace, export_workspace, inspect_sources,
                                            profile_capabilities, validate_profile_context)
from scriptneko.game_patches.delta import decode, encode
from scriptneko.sdk import (GameAssetError, NativePackageContext, PluginContext, encode_rgba_png,
                            profile_from_dict, profile_to_dict)
from test_rewrite_unity_native_bundle import bundle
from test_rewrite_unity_serialized import fixture, texture

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'profile_ace_attorney_investigations_graphics'
NATIVE = PACKAGE + ':windows-local-native-v1'
FIRST_CASE = PACKAGE + ':windows-local-native-first-case-v2'
VERSION = '2022.3.17f1'


def declared_profiles():
    folder = plugin_path(ROOT / 'plugins', PACKAGE)
    manifest = json.loads((folder / 'plugin.json').read_text('utf-8'))
    return folder, manifest, {item.profile_id: item for item in read_profile_bundle(folder, manifest)}


def legacy_fixture(profile):
    # An owned one-rule fixture retains the version and codec lineage written by
    # v1 workspaces. The complete old production descriptor need not ship twice.
    values = profile_to_dict(profile)
    values.pop('source_locales')
    values['version'] = '1.0.0'
    values['sources'] = [{
        'name': 'GK12_Data/data.unity3d',
        'sha256': '63ab37ff49696db524b0b7ae343b54f3276d807c22ace6f71d40a5ac1165a759',
        'archive': {'codec_id': 'vn_unity_container:bundle-raw-textures', 'version': '1.0.0',
                    'config': {'variant': BUNDLE}},
        'rules': [{'pattern': 'node-000000/class-28/path-p15.texture2d', 'kind': 'image',
                   'codec': {'codec_id': 'vn_unity_container:texture2d-raw', 'version': '1.0.0',
                             'config': {'variant': 'texture2d-raw-player-inline-v1', 'unity_version': VERSION}}}],
    }]
    return profile_from_dict(values)


def registry():
    context = PluginContext('vn_unity_container')
    setup(context)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in context.archive_codecs.values():
        assets.register_archive_codec(codec)
    for codec in context.package_codecs.values():
        assets.register_package_codec(codec)
    for codec in context.image_codecs.values():
        assets.register_image_codec(codec)
    for adapter in context.formats.values():
        formats.register(adapter)
    return assets, formats


class InvestigationsProfileTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No provider calls')))

    def test_inert_unknown_store_catalog_exact_source_and_combined_rules(self):
        folder, manifest, profiles = declared_profiles()
        profile = profiles[NATIVE]
        self.assertEqual({path.name for path in folder.iterdir()},
                         {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        validate_manifest(manifest)
        self.assertEqual((manifest['version'], manifest['api_version'], manifest['min_sdk']), ('3.4.0', 2, '2.25.0'))
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertIs(manifest['enabled_by_default'], False)
        self.assertNotIn('entrypoint', manifest)
        self.assertNotIn('dependencies', manifest)
        self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        catalog = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
        self.assertEqual({key: catalog[key] for key in HEADER_FIELDS},
                         {key: getattr(profile, key) for key in HEADER_FIELDS})
        self.assertEqual((catalog['platform'], catalog['distribution']), ('windows', 'unknown'))
        self.assertIsNone(profile.vndb_id)
        self.assertEqual(profile.profile_id, NATIVE)
        self.assertEqual(profile.version, '3.0.0')
        self.assertEqual(profile.source_locales, ('en',))
        self.assertEqual(len(profile.sources), 1)
        source = profile.sources[0]
        self.assertEqual(source.name, 'GK12_Data/data.unity3d')
        fingerprints = {item.name: item.sha256 for item in profile_files(profile)}
        self.assertEqual(len(fingerprints), 83)
        self.assertTrue(all(digest is not None and len(digest) == 64 for digest in fingerprints.values()))
        self.assertEqual(fingerprints[source.name], '63ab37ff49696db524b0b7ae343b54f3276d807c22ace6f71d40a5ac1165a759')
        self.assertEqual(fingerprints['GK12_Data/StreamingAssets/aa/catalog.json'],
                         'a384506b4b11ba4edbad17781daba114a8ca889558bc00a7d1de83671f519c3d')
        self.assertEqual((source.archive.codec_id, source.archive.version),
                         ('vn_unity_container:investigations-all-assets', '1.0.0'))
        first_game, second_game, graphics = source.rules
        dialogues = (first_game, second_game)
        self.assertEqual(tuple(rule.pattern for rule in dialogues), ('graphics-0076/*', 'graphics-0077/*'))
        self.assertEqual(tuple(rule.codec.config['game'] for rule in dialogues), ('gk1', 'gk2'))
        self.assertTrue(all(rule.kind == 'dialogue' for rule in dialogues))
        self.assertEqual((graphics.kind, graphics.pattern, graphics.excludes),
                         ('image', '*', tuple(rule.pattern for rule in dialogues)))
        self.assertEqual([profile_to_dict(item) for item in profiles.values()],
                         json.loads((folder / 'profiles.json').read_text('utf-8'))['profiles'])
        assets, formats = registry()
        self.assertEqual(profile_capabilities(profile, assets, formats), {'read': True, 'write': True, 'reason': None})
        validate_profile_context(profile, assets, NativePackageContext('en', 'pl'))
        with self.assertRaises(GameAssetError):
            validate_profile_context(profile, assets, NativePackageContext('ja', 'pl'))
        provider = json.loads((ROOT / 'plugins/engines/vn_unity_container/plugin.json').read_text('utf-8'))
        # Compatibility depends on the pinned codec contracts and the actual
        # registry above, not an exact provider package release.
        validate_manifest(provider)
        self.assertIn(source.archive.codec_id, provider['package_codecs'])
        self.assertIn(graphics.codec.codec_id, provider['image_codecs'])
        self.assertTrue(all(rule.codec.codec_id in provider['formats'] for rule in dialogues))

    def test_first_case_recipe_adds_native_leaves_without_changing_legacy_profile(self):
        folder, manifest, profiles = declared_profiles()
        legacy, new = profiles[NATIVE], profiles[FIRST_CASE]
        self.assertEqual((new.profile_id, new.version, new.source_locales),
                         (FIRST_CASE, '3.1.0', ('en',)))
        catalogue = read_profile_catalog({'path': folder, 'manifest': manifest})
        self.assertEqual(catalogue[legacy.profile_id]['superseded_for_detection_by'],
                         {'profile_id': new.profile_id, 'version': new.version})
        prior, = legacy.sources
        source, = new.sources
        self.assertEqual(source.files[:-2], prior.files)
        self.assertEqual(len(source.files), 85)
        self.assertEqual(source.rules[:2], prior.rules[:2])
        self.assertEqual(source.archive.codec_id, 'vn_unity_container:investigations-first-case-all-assets')
        for idx, game in ((78, 'gk1'), (79, 'gk2')):
            rule = source.rules[idx-76]
            self.assertEqual((rule.pattern, rule.kind, rule.codec.config['game']),
                             (f'graphics-{idx:04d}/*', 'dialogue', game))
            self.assertEqual(rule.codec.codec_id, 'vn_unity_container:investigations-first-case-text')
            self.assertIn(rule.pattern, source.rules[-1].excludes)
        assets, formats = registry()
        self.assertEqual(profile_capabilities(new, assets, formats), {'read': True, 'write': True, 'reason': None})
        validate_profile_context(new, assets, NativePackageContext('en', 'pl'))
        with self.assertRaises(GameAssetError):
            validate_profile_context(new, assets, NativePackageContext('ja', 'pl'))

    def test_foreign_build_fails_before_native_inspection(self):
        _folder, _manifest, profiles = declared_profiles()
        profile = legacy_fixture(profiles[NATIVE])
        assets, _formats = registry()
        source = profile.sources[0]
        codec = assets.get_archive_codec(source.archive.codec_id, source.archive.version)
        with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign source reached native parser')):
            with self.assertRaises(GameAssetError) as raised:
                inspect_sources({source.name: BytesIO(b'Owned foreign edition')}, profile, assets,
                                context=NativePackageContext('en', 'pl'))
        self.assertEqual(raised.exception.code, 'source_fingerprint')

    def test_legacy_workspace_keeps_native_export_after_profile_upgrade(self):
        _folder, _manifest, profiles = declared_profiles()
        product = profiles[NATIVE]
        legacy = legacy_fixture(product)
        source = legacy.sources[0]
        pixels = b'\x10\x20\x30\xff' * 4
        opaque = b'Owned opaque native object\xff\x00'
        asset, _records, _start = fixture([(15, 28, texture(pixels=pixels, unity_version=VERSION)),
                                          (9001, 49, opaque)], version=22, unity_version=VERSION)
        raw = bundle([('Owned.assets', asset), ('owned-opaque', b'Unselected original node')],
                     method=2, engine=VERSION)
        codec = UnityTextureBundleCodec()
        index = codec.inspect(BytesIO(raw), dict(source.archive.config))
        self.assertEqual(len(index.members), 1)
        rule = replace(source.rules[0], pattern=index.members[0].name)
        owned_source = replace(source, sha256=sha256(raw).hexdigest(), rules=(rule,))
        profile = replace(legacy, sources=(owned_source,))
        assets, formats = registry()
        with tempfile.TemporaryDirectory(prefix='sn-owned-investigations-') as directory:
            root = Path(directory)
            workspace = create_workspace({source.name: BytesIO(raw)}, profile, root / 'workspace', assets, formats,
                                         context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 1)
            assets.register_game_profile(product)
            self.assertEqual(assets.get_profile(product.profile_id), product)
            with self.assertRaises(GameAssetError) as pinned:
                assets.get_profile(profile.profile_id, profile.version)
            self.assertEqual(pinned.exception.code, 'version')
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            self.assertEqual((noop.root / source.name).read_bytes(), raw)
            frame = workspace.manifest['assets'][0]['frames'][0]
            png = encode_rgba_png(2, 2, b'\x11\x20\x30\xff' * 4)
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                                      image_replacements={frame['image_path']: png}, reserve_bytes=0)
            built = (edited.root / source.name).read_bytes()
            self.assertNotEqual(built, raw)
            fresh_profile = replace(profile, sources=(replace(owned_source, sha256=sha256(built).hexdigest()),))
            fresh = create_workspace({source.name: BytesIO(built)}, fresh_profile, root / 'fresh', assets, formats,
                                     context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            fresh_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual((fresh.root / fresh_frame['image_path']).read_bytes(), png)
            native = PlainUnityFSArchiveCodec()
            native_index = native.inspect(BytesIO(built), {'variant': PLAIN})
            for name, expected in [('owned-opaque', b'Unselected original node')]:
                member = next(member for member in native_index.members if member.name == name)
                sink = BytesIO()
                native.read_member(BytesIO(built), native_index, member.key, sink, {'variant': PLAIN})
                self.assertEqual(sink.getvalue(), expected)
            member = next(member for member in native_index.members if member.name == 'Owned.assets')
            nested = BytesIO()
            native.read_member(BytesIO(built), native_index, member.key, nested, {'variant': PLAIN})
            serialized = SerializedArchiveCodec()
            config = {'variant': SERIALIZED, 'unity_version': VERSION}
            nested_index = serialized.inspect(BytesIO(nested.getvalue()), config)
            member = next(member for member in nested_index.members if member.state.class_id == 49)
            sink = BytesIO()
            serialized.read_member(BytesIO(nested.getvalue()), nested_index, member.key, sink, config)
            self.assertEqual(sink.getvalue(), opaque)
            delta, applied = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(built), delta, original_size=len(raw), output_size=len(built))
            decode(BytesIO(raw), BytesIO(delta.getvalue()), applied, original_size=len(raw), output_size=len(built))
            self.assertEqual(applied.getvalue(), built)


if __name__ == '__main__':
    unittest.main()
