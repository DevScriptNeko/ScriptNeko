"""Synthetic fixture exercising the staged profile; never reads game files."""
import copy
import json
import sys
import tempfile
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / 'plugins'
sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(ROOT / 'tests')]

from test_rewrite_unity_serialized import fixture as asset_fixture, texture
from test_rewrite_unityfs import fixture as bundle_fixture
from tests.profile_paths import plugin_path
from plugins.vn_unity_container.streamed_2021 import Streamed2021BundleCodec, Streamed2021ImageCodec, ENGINE
from scriptneko.sdk import GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from scriptneko.game_assets.contracts import profile_from_dict
from scriptneko.game_assets.registry import GameAssetRegistry
from scriptneko.formats.registry import FormatRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from scriptneko.game_assets.catalog import read_profile_catalog
from scriptneko.game_assets.profile_bundle import read_profile_bundle
from plugin_manifest import validate_manifest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource


class ProfileTest(unittest.TestCase):
    def test_profile_package_contract_and_catalog(self):
        package = plugin_path(HERE, 'profile_aokana_extra2_graphics')
        manifest = json.loads((package / 'plugin.json').read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        bundle = json.loads((package / 'profiles.json').read_text(encoding='utf-8'))
        schema = json.loads((ROOT / 'schemas/game-profile-bundle.schema.json').read_text(encoding='utf-8'))
        profile_schema = json.loads((ROOT / 'schemas/game-profile-v1.schema.json').read_text(encoding='utf-8'))
        registry = Registry().with_resource(profile_schema['$id'], Resource.from_contents(profile_schema))
        Draft202012Validator(schema, registry=registry).validate(bundle)
        profiles = read_profile_bundle(package, manifest)
        catalog = read_profile_catalog({'path': package, 'manifest': manifest})
        self.assertEqual(len(profiles), 1)
        entry = catalog[profiles[0].profile_id]
        for name in ('profile_id', 'version', 'name', 'engine', 'edition'):
            self.assertEqual(entry[name], getattr(profiles[0], name))

    def test_synthetic_exact_selection_rebuild_and_patch(self):
        doc = json.loads((plugin_path(HERE, 'profile_aokana_extra2_graphics') / 'profiles.json').read_text(encoding='utf-8'))['profiles'][0]
        definition = doc['sources'][0]
        selected = {19, 20, 21, 22, 23, 26}
        excluded = {24, 25, 28, 29}
        pixels = bytes(range(32))
        native = texture(width=4, height=2, pixels=pixels, streamed=True,
                         resource='sharedassets0.assets.resS', unity_version=ENGINE)
        asset, _, _ = asset_fixture([(n, 28, native) for n in sorted(selected | excluded)] +
                                    [(999, 49, b'owned synthetic opaque object')], version=22, unity_version=ENGINE)
        raw = bundle_fixture([('opaque0', b'0'), ('opaque1', b'1'), ('opaque2', b'2'),
                              ('sharedassets0.assets', asset),
                              ('sharedassets0.assets.resS', b'GAP' + pixels + b'owned opaque suffix')],
                             format_version=8, engine=ENGINE, chunk_size=257,
                             node_flags={3: 4, 4: 0}, extra_flags=0x200)
        archive, image = Streamed2021BundleCodec(), Streamed2021ImageCodec()
        registry = GameAssetRegistry()
        registry.register_archive_codec(archive)
        registry.register_image_codec(image)
        formats = FormatRegistry()
        context = NativePackageContext('ja', 'en')

        def profile(data):
            value = copy.deepcopy(doc)
            value['sources'][0]['sha256'] = sha256(data).hexdigest()
            return profile_from_dict(value)

        config = definition['archive']['config']
        def all_members(data):
            src = BytesIO(data)
            index = archive.inspect(src, config)
            result = {}
            for member in index.members:
                out = BytesIO()
                archive.read_member(src, index, member.key, out, config)
                result[member.name] = out.getvalue()
            return result

        with tempfile.TemporaryDirectory(prefix='sn-owned-extra2-') as folder:
            root = Path(folder)
            source = root / 'owned.bundle'
            source.write_bytes(raw)
            with source.open('rb', buffering=0) as stream:
                with self.assertRaises(GameAssetError):
                    create_workspace({definition['name']: stream}, profile(raw + b'changed'),
                                     root / 'wrong-hash', registry, formats, context=context,
                                     import_kinds=['image'], reserve_bytes=0)
            def load(datafile, destination, data):
                with datafile.open('rb', buffering=0) as stream:
                    return create_workspace({definition['name']: stream}, profile(data), destination, registry,
                                            formats, context=context, import_kinds=['image'], reserve_bytes=0)
            workspace = load(source, root / 'workspace', raw)
            assets = workspace.manifest['assets']
            self.assertEqual(len(assets), 6)
            self.assertEqual({rule['pattern'] for rule in definition['rules']},
                             {f'node-000003/class-28/path-p{n}.texture2d' for n in selected})
            noop = export_workspace(workspace.root, root / 'noop', registry, formats, reserve_bytes=0)
            self.assertEqual((noop.root / definition['name']).read_bytes(), raw)
            frame = assets[0]['frames'][0]
            width, height, rgba = decode_png_rgba((workspace.root / frame['image_path']).read_bytes())
            replacement = encode_rgba_png(width, height, bytes([rgba[0] ^ 1]) + rgba[1:])
            out = export_workspace(workspace.root, root / 'edited', registry, formats,
                                   image_replacements={frame['image_path']: replacement}, reserve_bytes=0)
            target = out.root / definition['name']
            built = target.read_bytes()
            self.assertNotEqual(built, raw)
            fresh = load(target, root / 'fresh', built)
            self.assertEqual(len(fresh.manifest['assets']), 6)
            old_members, new_members = all_members(raw), all_members(built)
            for n in excluded:
                key = f'node-000003/class-28/path-p{n}.texture2d'
                self.assertEqual(old_members[key], new_members[key])
            original = {x['member_key']: x for x in assets}
            for new in fresh.manifest['assets']:
                old = original[new['member_key']]
                for before, after in zip(old['frames'], new['frames'], strict=True):
                    expected = replacement if before['image_path'] == frame['image_path'] else (workspace.root / before['image_path']).read_bytes()
                    self.assertEqual((fresh.root / after['image_path']).read_bytes(), expected)
            delta, applied = root / 'delta', root / 'applied'
            with source.open('rb') as src, target.open('rb') as dst, delta.open('wb') as patch:
                encode(src, dst, patch, original_size=len(raw), output_size=len(built))
            with source.open('rb') as src, delta.open('rb') as patch, applied.open('wb') as dst:
                decode(src, patch, dst, original_size=len(raw), output_size=len(built))
            self.assertEqual(applied.read_bytes(), built)
            self.assertEqual(source.read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
