# SPDX-License-Identifier: GPL-3.0-only
"""Exact inert recipes and complete owned recipe shapes; no game files are read."""
from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from PIL import Image
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from plugins.vn_kirikiri.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.sdk import PluginContext, NativePackageContext, encode_rgba_png, decode_png_rgba, profile_to_dict
from test_rewrite_xp3 import fixture, chain_fixture


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    'profile_seven_days_graphics': {
        'data.xp3': '743027e7084e2ad402a03f9b5bdbb35377a6a36af0c443191b73f28f137a4f75'},
    'profile_chrono_jotter_localization': {
        'Data.xp3': 'bd416a5fd48c97a4f0920356bdeb6a8fb2948470b9e04609ad0955f14be4731b',
        'face.xp3': '0bc7645ca4f788df0d619f57cb0e032296f1a76fe2ffdf6e9c0033b13f0d4c73',
        'others.xp3': '7ae7c88f435ec8f4c499ea09931a5b421cceaf09f949d2f03f22ff9097447f19',
        'rule.xp3': '418c722ff7bf5a9aa3823ff5ec6c696c769bc27e9300919341c0ee8bec4bc741'},
}


def providers():
    context = PluginContext('vn_kirikiri')
    setup(context)
    registry, formats = GameAssetRegistry(), FormatRegistry()
    for codec in context.archive_codecs.values():
        registry.register_archive_codec(codec)
    for codec in context.image_codecs.values():
        registry.register_image_codec(codec)
    for adapter in context.formats.values():
        formats.register(adapter)
    return registry, formats


class XP3ExactGameProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No providers')))

    def profiles(self):
        for identity in EXPECTED:
            folder = plugin_path(ROOT / 'plugins', identity)
            manifest = json.loads((folder / 'plugin.json').read_text('utf-8'))
            profile, = read_profile_bundle(folder, manifest)
            yield identity, folder, manifest, profile

    def test_disabled_five_file_gpl_exact_source_catalog_and_codec_contracts(self):
        schema = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text('utf-8')))
        catalog_schema = Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-catalog.schema.json').read_text('utf-8')))
        registry, formats = providers()
        for identity, folder, manifest, profile in self.profiles():
            with self.subTest(package=identity):
                validate_manifest(manifest)
                self.assertEqual({p.name for p in folder.iterdir()},
                    {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
                self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
                self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.20.0'))
                self.assertIs(manifest['enabled_by_default'], False)
                self.assertEqual(manifest['capabilities'], ['game_profiles'])
                self.assertNotIn('entrypoint', manifest)
                self.assertNotIn('dependencies', manifest)
                schema.validate(profile_to_dict(profile))
                catalog_schema.validate(json.loads((folder / 'profile-catalog.json').read_text('utf-8')))
                header = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
                self.assertEqual({key: header[key] for key in HEADER_FIELDS},
                                 {key: getattr(profile, key) for key in HEADER_FIELDS})
                self.assertEqual((header['platform'], header['distribution']), ('unknown', 'unknown'))
                self.assertEqual({s.name: s.sha256 for s in profile.sources}, EXPECTED[identity])
                self.assertEqual(profile_capabilities(profile, registry, formats),
                                 {'read': True, 'write': True, 'reason': None})
                text = []
                for source in profile.sources:
                    self.assertEqual((source.archive.codec_id, source.archive.version), ('vn_kirikiri:xp3', '1.0.0'))
                    variant = 'standard-unprotected-chain-v1' if identity == 'profile_seven_days_graphics' else 'standard-unprotected-v1'
                    self.assertEqual(dict(source.archive.config), {'variant': variant})
                    self.assertLessEqual(len(source.rules) + sum(len(r.excludes) for r in source.rules), 256)
                    for rule in source.rules:
                        self.assertEqual(rule.codec.version, '1.0.0')
                        if rule.kind == 'dialogue':
                            self.assertEqual(identity, 'profile_chrono_jotter_localization')
                            self.assertNotIn('*', rule.pattern)
                            self.assertNotIn('?', rule.pattern)
                            self.assertEqual((rule.codec.codec_id, dict(rule.codec.config)),
                                ('vn_kirikiri:kag', {'variant': 'kag-text-v1', 'encoding': 'utf-16-le'}))
                            self.assertFalse(rule.excludes)
                            text.append(rule.pattern)
                        else:
                            self.assertEqual(rule.kind, 'image')
                            self.assertIn((rule.codec.codec_id, rule.codec.config['format']),
                                          (('vn_kirikiri:png', 'png'), ('vn_kirikiri:jpeg', 'jpeg')))
                        self.assertFalse(fnmatchcase('owned/unselected.tjs', rule.pattern))
                self.assertEqual(len(text), 0 if identity == 'profile_seven_days_graphics' else 41)
                self.assertFalse(any(fnmatchcase('gsys/plugin/eruby.ks', p) for p in text))

    def test_complete_recipe_shapes_roundtrip_owned_graphics_text_and_opaque_native_peers(self):
        registry, formats = providers()
        png = encode_rgba_png(2, 1, bytes([20, 30, 40, 255, 50, 60, 70, 128]))
        changed_png = encode_rgba_png(2, 1, bytes([21, 30, 40, 255, 50, 60, 70, 128]))
        buffer = BytesIO()
        Image.new('RGB', (2, 1), (0, 0, 0)).save(buffer, 'JPEG')
        jpg = buffer.getvalue()
        for identity, _folder, _manifest, original_profile in self.profiles():
            originals, sources, expected_assets = {}, [], 0
            for source in original_profile.sources:
                members = []
                for number, rule in enumerate(source.rules):
                    if rule.kind == 'dialogue':
                        name = rule.pattern.replace('[[]', '[').replace('[]]', ']')
                        raw = b'\xff\xfe' + 'Owned synthetic text[p]\r\n'.encode('utf-16-le')
                    else:
                        name = 'owned/resource-' + str(number) + ('.png' if rule.codec.config['format'] == 'png' else '.jpg')
                        raw = png if rule.codec.config['format'] == 'png' else jpg
                    self.assertTrue(fnmatchcase(name, rule.pattern))
                    members.append((name, [(0, raw)]))
                    expected_assets += 1
                members.append(('owned/unselected.tjs', [(0, b'Owned opaque script bytes; never interpreted')]))
                raw = (chain_fixture([[], members], [False, True])
                       if source.archive.config['variant'].endswith('-chain-v1') else fixture(members, zipped_index=True))
                originals[source.name] = raw
                sources.append(replace(source, sha256=sha256(raw).hexdigest()))
            profile = replace(original_profile, sources=tuple(sources), edition='Owned invented recipe-shape fixture')
            with self.subTest(package=identity), tempfile.TemporaryDirectory(prefix='owned-xp3-profile-') as temporary:
                root = Path(temporary)
                workspace = create_workspace({n: BytesIO(raw) for n, raw in originals.items()}, profile,
                    root / 'workspace', registry, formats, context=NativePackageContext('en', 'pl'), reserve_bytes=0)
                self.assertEqual(len(workspace.manifest['assets']), expected_assets)
                noop = export_workspace(workspace.root, root / 'noop', registry, formats, reserve_bytes=0)
                for name, raw in originals.items():
                    self.assertEqual((noop.root / name).read_bytes(), raw)
                image = next(a for a in workspace.manifest['assets'] if a['kind'] == 'image' and a['codec']['config']['format'] == 'png')
                changes = {image['frames'][0]['image_path']: changed_png}
                document = next((a for a in workspace.manifest['assets'] if a['kind'] == 'dialogue'), None)
                texts = {}
                if document:
                    texts[document['document_path']] = b'\xff\xfe' + 'Owned changed text[p]\r\n'.encode('utf-16-le')
                edited = export_workspace(workspace.root, root / 'edited', registry, formats,
                    image_replacements=changes, document_replacements=texts, reserve_bytes=0)
                for source in profile.sources:
                    before, after = originals[source.name], (edited.root / source.name).read_bytes()
                    codec = registry.get_archive_codec('vn_kirikiri:xp3', '1.0.0')
                    index = codec.inspect(BytesIO(after), source.archive.config)
                    opaque = next(m for m in index.members if m.name == 'owned/unselected.tjs')
                    result = BytesIO()
                    codec.read_member(BytesIO(after), index, opaque.key, result, source.archive.config)
                    self.assertEqual(result.getvalue(), b'Owned opaque script bytes; never interpreted')
                    if before != after:
                        self.assertEqual(before[19:], after[19:len(before)])
                source = next(s for s in profile.sources if s.name == image['source_name'])
                native = (edited.root / source.name).read_bytes()
                codec = registry.get_archive_codec('vn_kirikiri:xp3', '1.0.0')
                index = codec.inspect(BytesIO(native), source.archive.config)
                payload = BytesIO()
                codec.read_member(BytesIO(native), index, image['member_key'], payload, source.archive.config)
                rendered = registry.decode('vn_kirikiri:png', payload.getvalue(), {'format': 'png'}, version='1.0.0')
                self.assertEqual(decode_png_rgba(rendered.frames[0].png), decode_png_rgba(changed_png))
                if document:
                    source = next(s for s in profile.sources if s.name == document['source_name'])
                    native = (edited.root / source.name).read_bytes()
                    index = codec.inspect(BytesIO(native), source.archive.config)
                    payload = BytesIO()
                    codec.read_member(BytesIO(native), index, document['member_key'], payload, source.archive.config)
                    parsed = formats.parse('vn_kirikiri:kag', payload.getvalue(),
                                           {'variant': 'kag-text-v1', 'encoding': 'utf-16-le'})
                    self.assertEqual([unit.source for unit in parsed.units], ['Owned changed text'])

    def test_isolated_manager_registers_only_the_intended_provider_and_inert_profiles(self):
        with tempfile.TemporaryDirectory(prefix='owned-xp3-registration-') as temporary:
            root = Path(temporary)
            plugins = root / 'plugins'
            plugins.mkdir()
            packages = ('vn_kirikiri', *EXPECTED)
            for package in packages:
                shutil.copytree(plugin_path(ROOT / 'plugins', package), plugins / package,
                                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            manager = PluginManager(plugins, config_getter=lambda: {}, data_root=root / 'isolated-data')
            try:
                self.assertFalse(manager.discovery_errors)
                self.assertEqual(set(manager.records), set(packages))
                manager.load('vn_kirikiri')
                for package in EXPECTED:
                    self.assertEqual(len(manager.load(package).game_profiles), 1)
            finally:
                self.assertEqual(manager.shutdown(), [])


if __name__ == '__main__':
    unittest.main()
