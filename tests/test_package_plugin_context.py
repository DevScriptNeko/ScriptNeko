"""Package API 2 discovery, setup gates and explicit lazy context forwarding."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from plugin_manager import PluginManager
from plugin_manifest import validate_manifest
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.plugins import PluginPackageCodec
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginError


CONTEXT = NativePackageContext('en', 'pl')
MANIFEST = {
    'id': 'fixture', 'name': 'Generated package fixture', 'version': '1.0.0',
    'api_version': 2, 'min_sdk': '2.16.0', 'enabled_by_default': True,
    'capabilities': ['package_codecs'], 'package_codecs': ['fixture:package'],
}
PLUGIN = '''from scriptneko.sdk import (ArchiveIndex, ArchiveMember, GameAssetError,
    native_context_to_dict)
calls = []
class Package:
    api_version = 2
    codec_id = 'fixture:package'
    version = '1.0.0'
    can_write = True
    def validate_context(self, config, *, context):
        pair = native_context_to_dict(context)
        calls.append(('validate', pair))
    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        pair = native_context_to_dict(context)
        calls.append(('inspect', pair))
        return ArchiveIndex(self.codec_id, (ArchiveMember('0', 'story.txt', 3),), pair)
    def read_member(self, sources, index, key, output, config, *, context):
        pair = native_context_to_dict(context)
        if pair != index.state:
            raise GameAssetError('conflict', 'Package context differs')
        calls.append(('read', pair))
        sources['a.bin'].seek(0)
        output.write(sources['a.bin'].read(3))
    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        pair = native_context_to_dict(context)
        if pair != index.state:
            raise GameAssetError('conflict', 'Package context differs')
        calls.append(('rebuild', pair))
        for name, source in sources.items():
            source.seek(0)
            outputs[name].write(source.read(3))
def setup(context):
    context.register_package_codec(Package())
'''
PROFILE_PLUGIN = '''from scriptneko.sdk import (CodecRef, GameAssetRule,
    GamePackage, GameProfile, NativeFile)
def setup(context):
    context.register_game_profile(GameProfile(
        'fixture:profile', '1.0.0', 'Generated', 'Generated engine', 'Synthetic', (
            GamePackage('a.bin', CodecRef('other:package', '1.0.0'),
                (NativeFile('a.bin'), NativeFile('b.bin')),
                (GameAssetRule('*', 'passthrough'),)),)))
'''


class PackagePluginContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'fixture'
        self.folder.mkdir()

    def manager(self, manifest=MANIFEST, source=PLUGIN):
        (self.folder / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
        (self.folder / 'plugin.py').write_text(source, encoding='utf-8')
        manager = PluginManager(self.root)
        self.addCleanup(manager.shutdown)
        return manager

    def test_manifest_rejects_package_declaration_before_setup_below_sdk216(self):
        validate_manifest(MANIFEST)
        for minimum in ('2.0.0', '2.13.0', '2.15.0'):
            with self.subTest(min_sdk=minimum):
                manifest = MANIFEST | {'min_sdk': minimum}
                with self.assertRaisesRegex(ValueError, 'min_sdk 2.16.0'):
                    validate_manifest(manifest)
                manager = self.manager(manifest, "raise AssertionError('Must not execute old package')")
                self.assertFalse(manager.records)
                self.assertEqual(len(manager.discovery_errors), 1)
                self.assertIn('min_sdk 2.16.0', manager.discovery_errors[0]['error'])

    def test_package_profile_without_own_codec_still_requires_sdk216_at_setup(self):
        manifest = MANIFEST | {'capabilities': ['game_profiles'], 'game_profiles': ['fixture:profile']}
        manifest.pop('package_codecs')
        old = self.manager(manifest | {'min_sdk': '2.15.0'}, PROFILE_PLUGIN)
        with self.assertRaises(PluginError):
            old.load('fixture')
        self.assertIsNone(old.records['fixture']['context'])
        current = self.manager(manifest, PROFILE_PLUGIN)
        self.assertEqual(set(current.load('fixture').game_profiles), {'fixture:profile'})

    def test_api1_package_cannot_register_under_new_manifest(self):
        manager = self.manager(source=PLUGIN.replace('api_version = 2', 'api_version = 1'))
        with self.assertRaises(PluginError):
            manager.load('fixture')
        self.assertIsNone(manager.records['fixture']['context'])

    def test_explicit_lazy_package_proxy_forwards_context_for_every_operation(self):
        manager = self.manager()
        registry = GameAssetRegistry()
        manager.register_game_assets(registry)
        codec = registry.get_package_codec('fixture:package')
        self.assertIs(type(codec), PluginPackageCodec)
        self.assertEqual(codec.api_version, 2)
        self.assertIsNone(manager.records['fixture']['context'])
        registry.validate_package_context('fixture:package', {}, context=CONTEXT)
        sources = {'a.bin': BytesIO(b'abc'), 'b.bin': BytesIO(b'def')}
        index = registry.inspect_package('fixture:package', sources, context=CONTEXT)
        member = BytesIO()
        registry.read_package_member('fixture:package', sources, index, '0', member, context=CONTEXT)
        self.assertEqual(member.getvalue(), b'abc')
        outputs = {name: BytesIO() for name in sources}
        registry.rebuild_package('fixture:package', sources, index, {}, outputs, context=CONTEXT)
        self.assertEqual({name: stream.getvalue() for name, stream in outputs.items()},
                         {'a.bin': b'abc', 'b.bin': b'def'})
        registered = manager.load('fixture').package_codecs['fixture:package']
        calls = registered.inspect.__globals__['calls']
        self.assertTrue({'validate', 'inspect', 'read', 'rebuild'} <= {name for name, _ in calls})
        self.assertTrue(all(pair == {'source_locale': 'en', 'target_locale': 'pl'} for _, pair in calls))
        wrong = NativePackageContext('en', 'es-ES')
        untouched = BytesIO()
        with self.assertRaises(GameAssetError) as caught:
            registry.read_package_member('fixture:package', sources, index, '0', untouched, context=wrong)
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(untouched.getvalue(), b'')


if __name__ == '__main__':
    unittest.main()
