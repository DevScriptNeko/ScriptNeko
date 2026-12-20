"""New independent components through the real host, on owned fixtures only."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from tests.profile_paths import plugin_path
from plugin_manager import PluginManager
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace, profile_capabilities
from scriptneko.game_patches.delta import BLOCK, decode, encode
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource, NativePackageContext

ROOT = Path(__file__).resolve().parents[1]


def png(color):
    output = BytesIO()
    Image.new('RGBA', (3, 2), color).save(output, 'PNG')
    return output.getvalue()


class RewriteHostPipelineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='sn-new-plugins-')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No network')))
        self.context = NativePackageContext('en', 'pl')

    def registry(self, enabled=()):
        manager = PluginManager(ROOT / 'plugins',
            config_getter=lambda: {'PLUGINS': {name: {'enabled': True} for name in enabled}})
        self.addCleanup(manager.shutdown)
        self.assertEqual(manager.discovery_errors, [])
        assets, formats = GameAssetRegistry(), FormatRegistry()
        manager.register_formats(formats)
        manager.register_game_assets(assets)
        return manager, assets, formats

    def test_new_engine_and_data_packages_are_optional_and_separately_resolved(self):
        manager, assets, formats = self.registry()
        for name in ('vn_kirikiri', 'vn_mgscript', 'profile_higurashi_onikakushi'):
            self.assertIn(name, manager.records)
            self.assertFalse(manager.enabled(name))
            self.assertIsNone(manager.records[name]['context'])
        manager, assets, formats = self.registry(('profile_higurashi_onikakushi',))
        self.assertIsNone(manager.records['vn_mgscript']['context'])
        for suffix in ('png-build-21529573', 'source-en-build-21529573'):
            profile = assets.get_profile('profile_higurashi_onikakushi:' + suffix)
            result = profile_capabilities(profile, assets, formats)
            self.assertFalse(result['read'])
            self.assertFalse(result['write'])
        _, assets, formats = self.registry(('profile_higurashi_onikakushi', 'vn_mgscript'))
        for suffix, count in (('png-build-21529573', 538), ('source-en-build-21529573', 42)):
            profile = assets.get_profile('profile_higurashi_onikakushi:' + suffix)
            self.assertEqual(len(profile.sources), count)
            self.assertTrue(all(source.sha256 and len(source.sha256) == 64 for source in profile.sources))
            self.assertEqual(profile_capabilities(profile, assets, formats),
                {'read': True, 'write': True, 'reason': None})

    def test_new_codecs_use_host_immutable_import_export_and_reversible_small_delta(self):
        _, assets, formats = self.registry(('vn_mgscript',))
        script = (b'// Owned synthetic fixture, intentionally large unchanged context\n' * 2500
            + b'void main() {\nOutputLine(NULL,"JP","Actor","Source",Line_Normal);\n}\n')
        original_png = png((15, 25, 35, 45))
        inputs = {'StreamingAssets/Scripts/own.txt': script, 'StreamingAssets/CG/own.png': original_png}
        profile = GameProfile('synthetic:rewrite', '1.0.0', 'Owned test game', 'MG source', 'Synthetic', tuple(
            GameSource(name, CodecRef('vn_mgscript:loose', '1.0.0', {'member_name': Path(name).name}),
                (GameAssetRule(Path(name).name, 'dialogue' if name.endswith('.txt') else 'image',
                    CodecRef('vn_mgscript:source', '1.0.0', {'variant': 'outputline-source-v1', 'language': 'en'})
                    if name.endswith('.txt') else CodecRef('vn_mgscript:raster', '1.0.0', {'format': 'png'})),),
                sha256(raw).hexdigest()) for name, raw in inputs.items()))
        imported = create_workspace({name: BytesIO(raw) for name, raw in inputs.items()}, profile,
            self.root / 'workspace', assets, formats, context=self.context, reserve_bytes=0)
        untouched = export_workspace(imported.root, self.root / 'untouched', assets, formats, reserve_bytes=0)
        for name, raw in inputs.items():
            self.assertEqual((untouched.root / name).read_bytes(), raw)
        text = next(a for a in imported.manifest['assets'] if a['kind'] == 'dialogue')
        image = next(a for a in imported.manifest['assets'] if a['kind'] == 'image')
        replacement_png = png((80, 90, 100, 110))
        document = formats.parse('vn_mgscript:source', script,
            {'variant': 'outputline-source-v1', 'language': 'en'})
        edited_script = formats.render(document, {'call-1': 'Changed owned dialogue'},
            {'variant': 'outputline-source-v1', 'language': 'en'})
        changed = export_workspace(imported.root, self.root / 'changed', assets, formats, reserve_bytes=0,
            document_replacements={text['document_path']: edited_script},
            image_replacements={image['frames'][0]['image_path']: replacement_png})
        expected_script = script.replace(b'"Source"', b'"Changed owned dialogue"')
        self.assertEqual((changed.root / next(iter(inputs))).read_bytes(), expected_script)
        with Image.open(changed.root / 'StreamingAssets/CG/own.png') as decoded:
            self.assertEqual(decoded.convert('RGBA').tobytes(), Image.open(BytesIO(replacement_png)).convert('RGBA').tobytes())
        for source in imported.manifest['sources']:
            self.assertEqual((imported.root / source['original_path']).read_bytes(), inputs[source['name']])
        payload = BytesIO()
        encode(BytesIO(script), BytesIO(expected_script), payload, original_size=len(script), output_size=len(expected_script))
        self.assertLess(len(payload.getvalue()), BLOCK)
        patched = BytesIO()
        decode(BytesIO(script), BytesIO(payload.getvalue()), patched, original_size=len(script), output_size=len(expected_script))
        self.assertEqual(patched.getvalue(), expected_script)

    def test_distributable_profile_contains_only_declarations_and_hashes(self):
        folder = plugin_path(ROOT / 'plugins', 'profile_higurashi_onikakushi')
        allowed = {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'}
        self.assertEqual({p.name for p in folder.iterdir() if p.is_file()}, allowed)
        self.assertEqual(json.loads((folder / 'plugin.json').read_text(encoding='utf-8'))['capabilities'], ['game_profiles'])
        raw = (folder / 'profiles.json').read_bytes()
        self.assertNotIn(b'OutputLine(', raw)
        self.assertNotIn(b'D:/', raw)
        self.assertNotIn(b'D:\\', raw)
        archive = BytesIO()
        with ZipFile(archive, 'w') as output:
            for name in sorted(allowed):
                output.writestr(name, (folder / name).read_bytes())
        from scriptneko.adapters.plugin_packages import inspect_archive
        inspected = inspect_archive(archive.getvalue(), self.root / 'unpacked')
        self.assertEqual(inspected['id'], 'profile_higurashi_onikakushi')

    def test_explicit_empty_text_exports_keep_native_controls_and_later_identities(self):
        from test_rewrite_gmd import fixture as gmd_fixture
        _, assets, formats = self.registry(('vn_mgscript', 'vn_kirikiri', 'vn_mt_gmd'))
        cases = [
            ('own.mg.txt', b'OutputLineAll(NULL,"first",0);\nOutputLineAll(NULL,"second",0);',
                'vn_mgscript:source', {'variant': 'outputline-source-v1', 'language': 'en'}, b'OutputLineAll(NULL,"",0);'),
            ('own.ks', b'first[l]\nsecond[p]\n', 'vn_kirikiri:kag',
                {'variant': 'kag-text-v1', 'encoding': 'utf-8'}, b'[l]\nsecond[p]'),
            ('own.gmd', gmd_fixture(['<Own>first<End>', 'second']), 'vn_mt_gmd:plain',
                {'variant': 'gmd2-le-label32-bucket64-plain-v1'}, b'<Own><End>\0second\0'),
        ]
        for number, (name, raw, codec, config, expected) in enumerate(cases):
            with self.subTest(codec=codec):
                profile = GameProfile('synthetic:empty', '1.0.0', 'Owned game', 'Owned synthetic format', 'Fixture', (
                    GameSource(name, CodecRef('vn_mgscript:loose', '1.0.0', {'member_name': name}),
                        (GameAssetRule(name, 'dialogue', CodecRef(codec, '1.0.0', config)),), sha256(raw).hexdigest()),))
                imported = create_workspace({name: BytesIO(raw)}, profile, self.root / ('empty-' + str(number)),
                    assets, formats, context=self.context, reserve_bytes=0)
                document = formats.parse(codec, raw, config)
                first = document.units[0].key
                edited = formats.render(document, {first: ''}, config)
                self.assertIn(expected, edited)
                path = imported.manifest['assets'][0]['document_path']
                exported = export_workspace(imported.root, self.root / ('empty-export-' + str(number)), assets, formats,
                    document_replacements={path: edited}, empty_unit_keys={path: [first]}, reserve_bytes=0)
                reparsed = formats.parse(codec, (exported.root / name).read_bytes(), config)
                self.assertEqual([(unit.key, unit.source, unit.speaker) for unit in reparsed.units],
                    [(unit.key, unit.source, unit.speaker) for unit in document.units[1:]])


if __name__ == '__main__':
    unittest.main()
