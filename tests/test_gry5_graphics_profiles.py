"""GPL-3.0-only. Owned synthetic native/host fixtures; no installed-game I/O."""
from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
import json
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
from scriptneko.game_assets.catalog import HEADER_FIELDS, read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from scriptneko.game_assets.workspace import create_workspace, export_workspace, inspect_sources, profile_capabilities
from scriptneko.game_patches.delta import decode as delta_decode, encode as delta_encode
from scriptneko.sdk import GameAssetError, NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png, profile_to_dict
from tests.test_rewrite_renpy_container import fixture

ROOT = Path(__file__).resolve().parents[1]
SCARLET = 'profile_scarlet_hollow_graphics'
OVERSIZED = 'images/_episode 3/teens/alexis/rosalina room/alexis wh neutral talk.png'


def current(package):
    folder = plugin_path(ROOT / 'plugins', package)
    manifest = json.loads((folder / 'plugin.json').read_text('utf-8'))
    return folder, manifest, read_profile_bundle(folder, manifest)[0]


def providers():
    context = PluginContext('vn_renpy_container'); setup(context)
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for codec in context.archive_codecs.values(): assets.register_archive_codec(codec)
    for codec in context.image_codecs.values(): assets.register_image_codec(codec)
    return assets, formats


def matches(rule, name):
    return fnmatchcase(name, rule.pattern) and not any(fnmatchcase(name, value) for value in rule.excludes)


class Gry5GraphicsProfiles(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('No network')))
        self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('No providers')))
        self.assets, self.formats = providers()

    def test_scarlet_inert_gpl_schema_catalog_and_exact_public_contracts(self):
        folder, manifest, profile = current(SCARLET)
        validate_manifest(manifest)
        self.assertEqual({p.name for p in folder.iterdir()}, {'plugin.json', 'profiles.json', 'profile-catalog.json', 'README.md', 'LICENSE'})
        self.assertEqual((folder / 'LICENSE').read_bytes(), (ROOT / 'LICENSE').read_bytes())
        self.assertEqual((manifest['api_version'], manifest['min_sdk']), (2, '2.20.0'))
        self.assertIs(manifest['enabled_by_default'], False)
        self.assertEqual(manifest['capabilities'], ['game_profiles'])
        self.assertNotIn('entrypoint', manifest); self.assertNotIn('dependencies', manifest)
        Draft202012Validator(json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text('utf-8'))).validate(profile_to_dict(profile))
        header = read_profile_catalog({'path': folder, 'manifest': manifest})[profile.profile_id]
        self.assertEqual({k: header[k] for k in HEADER_FIELDS}, {k: getattr(profile, k) for k in HEADER_FIELDS})
        self.assertEqual((header['platform'], header['distribution']), ('windows', 'steam'))
        self.assertEqual(profile_capabilities(profile, self.assets, self.formats), {'read': True, 'write': True, 'reason': None})
        self.assertEqual(len(profile.sources), 1)
        source = profile.sources[0]
        self.assertEqual(source.name, 'game/archive.rpa')
        self.assertEqual(source.sha256, '1dd82e3806b3be15cd209ad5ba955ea03a996519b69f8966d379b2a86205531c')
        self.assertEqual((source.archive.codec_id, source.archive.version, dict(source.archive.config)),
            ('vn_renpy_container:rpa3', '1.0.1', {'variant': 'rpa-3.0-single-segment-data-v1'}))
        self.assertEqual({(r.pattern, r.kind, r.codec.codec_id, r.codec.version) for r in source.rules},
            {('*.png', 'image', 'vn_renpy_container:raster', '1.0.0'), ('*.jpg', 'image', 'vn_renpy_container:raster', '1.0.0')})
        self.assertEqual({r.codec.config['format'] for r in source.rules}, {'png', 'jpeg'})
        self.assertIn('RPYC8', profile.description)

    def test_scarlet_rule_boundary_excludes_ineffective_source_compiled_scripts_and_large_atlas(self):
        source = current(SCARLET)[2].sources[0]
        for name in ('script.rpy', 'script.rpyc', 'screens.rpyc', 'images/opaque.webp', OVERSIZED):
            self.assertFalse(any(matches(r, name) for r in source.rules), name)
        for name in ('images/owned.png', 'gui/owned.png', 'images/owned.jpg'):
            self.assertEqual(sum(matches(r, name) for r in source.rules), 1)
        self.assertFalse(any(matches(r, 'images/owned.PNG') for r in source.rules))

    def test_scarlet_generated_protocol5_native_host_edit_preserves_opaque_bytes_and_shared_delta(self):
        profile = current(SCARLET)[2]
        png = encode_rgba_png(2, 2, b'\x10\x20\x30\xff' * 4)
        members = [('images/owned.png', png), ('script.rpy', b'Owned ineffective source, never parsed'),
                   ('script.rpyc', b'Owned RPYC8 opaque bytes'), (OVERSIZED, b'Owned excluded placeholder')]
        raw = fixture(members, protocol=5)
        source = replace(profile.sources[0], sha256=sha256(raw).hexdigest())
        owned = replace(profile, sources=(source,))
        with tempfile.TemporaryDirectory(prefix='sn-owned-gry5-rpa-') as temporary:
            root = Path(temporary)
            workspace = create_workspace({source.name: BytesIO(raw)}, owned, root / 'workspace', self.assets, self.formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 1)
            manifest_pin = sha256((workspace.root / 'workspace.json').read_bytes()).hexdigest()
            self.assertEqual(workspace.manifest['sources'][0]['sha256'], source.sha256)
            noop = export_workspace(workspace.root, root / 'noop', self.assets, self.formats, reserve_bytes=0)
            self.assertEqual((noop.root / source.name).read_bytes(), raw)
            frame = workspace.manifest['assets'][0]['frames'][0]
            changed = encode_rgba_png(2, 2, b'\x11\x20\x30\xff' + b'\x10\x20\x30\xff' * 3)
            edited = export_workspace(workspace.root, root / 'edited', self.assets, self.formats,
                image_replacements={frame['image_path']: changed}, reserve_bytes=0)
            target = (edited.root / source.name).read_bytes()
            self.assertEqual(target[34:len(raw)], raw[34:])
            codec = self.assets.get_archive_codec(source.archive.codec_id, source.archive.version)
            stream = BytesIO(target); index = codec.inspect(stream, source.archive.config)
            self.assertEqual([m.name for m in index.members], [name for name, _ in members])
            for member, (name, previous) in zip(index.members, members):
                sink = BytesIO(); codec.read_member(stream, index, member.key, sink, source.archive.config)
                if name == 'images/owned.png':
                    self.assertEqual(decode_png_rgba(sink.getvalue())[2], decode_png_rgba(changed)[2])
                else: self.assertEqual(sink.getvalue(), previous)
            self.assertEqual(sha256((workspace.root / 'workspace.json').read_bytes()).hexdigest(), manifest_pin)
            delta = BytesIO(); delta_encode(BytesIO(raw), BytesIO(target), delta, original_size=len(raw), output_size=len(target))
            restored = BytesIO(); delta_decode(BytesIO(raw), BytesIO(delta.getvalue()), restored, original_size=len(raw), output_size=len(target))
            self.assertEqual(restored.getvalue(), target)

    def test_scarlet_foreign_same_filename_fails_before_any_container_parse(self):
        profile = current(SCARLET)[2]
        source = profile.sources[0]
        codec = self.assets.get_archive_codec(source.archive.codec_id, source.archive.version)
        with patch.object(codec, 'inspect', side_effect=AssertionError('Foreign source parsed')):
            with self.assertRaises(GameAssetError) as caught:
                inspect_sources({source.name: BytesIO(b'Owned foreign source')}, profile, self.assets,
                    context=NativePackageContext('en', 'pl'), selected_sources=[source.name], import_kinds=['image'])
        self.assertEqual(caught.exception.code, 'source_fingerprint')


if __name__ == '__main__':
    unittest.main()
