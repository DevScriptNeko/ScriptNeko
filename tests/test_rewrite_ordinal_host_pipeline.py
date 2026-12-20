"""Owned colliding-image records and raw Scene transport through host workspaces."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.profile_paths import plugin_path
from plugins.vn_aquaplus_container.archive import SteamSDATCodec
from plugins.vn_aquaplus_container.archive_ordinal import VARIANT as ORDINAL
from plugins.vn_aquaplus_container.plugin import setup as aqua_setup
from plugins.vn_siglus_container.archive import VARIANT as SCENE
from plugins.vn_siglus_container.plugin import setup as siglus_setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile, GameSource,
    NativePackageContext, PluginContext, decode_png_rgba, encode_rgba_png)
from test_rewrite_aquaplus_container import fixture as sdat_fixture
from test_rewrite_siglus_opaque import fixture as scene_fixture
from test_rewrite_steam_tex import CONFIG as TEX, texture

ROOT = Path(__file__).resolve().parents[1]


class OrdinalHostPipelineTests(unittest.TestCase):
    def test_distinct_colliding_images_noop_and_one_edit_with_raw_scene_preserved(self):
        assets = GameAssetRegistry()
        for identity, setup in [('vn_siglus_container', siglus_setup), ('vn_aquaplus_container', aqua_setup)]:
            context = PluginContext(identity)
            setup(context)
            manifest = json.loads((plugin_path(ROOT / 'plugins', identity) / 'plugin.json').read_text(encoding='utf-8'))
            self.assertFalse(manifest['enabled_by_default'])
            for name in ('archive_codecs', 'image_codecs', 'formats'):
                self.assertEqual(set(manifest.get(name, [])), set(getattr(context, name)))
            for codec in context.archive_codecs.values():
                assets.register_archive_codec(codec)
            for codec in context.image_codecs.values():
                assets.register_image_codec(codec)
            self.assertFalse(context.formats)
            self.assertFalse(context.game_profiles)
        first, second = texture(), texture(rgba=b'\x10\x20\x30\xff' * 6)
        container = sdat_fixture([('own/panel.tex', first), ('OWN/PANEL.TEX', second),
                                  ('own/opaque.bin', b'Owned metadata payload')])
        # The old contract still refuses names that collide; only the explicit
        # separate ordinal transport can admit these records.
        with self.assertRaises(GameAssetError):
            SteamSDATCodec().inspect(BytesIO(container), {'variant': 'steam-filename-pack-v1'})
        scene, _ = scene_fixture(flag=1)
        native = {'Data/owned.sdat': container, 'SceneOwned.pck': scene}
        image_ref = CodecRef('vn_aquaplus_container:tex', '1.0.0', TEX)
        sources = (
            GameSource('Data/owned.sdat', CodecRef('vn_aquaplus_container:sdat-ordinal', '1.0.0',
                {'variant': ORDINAL}), (
                    GameAssetRule('records/*/*.tex', 'image', image_ref),
                    GameAssetRule('records/*/*.TEX', 'image', image_ref),
                    GameAssetRule('*', 'passthrough')), sha256(container).hexdigest()),
            GameSource('SceneOwned.pck', CodecRef('vn_siglus_container:scene-opaque', '1.0.0',
                {'variant': SCENE}), (GameAssetRule('*', 'passthrough'),), sha256(scene).hexdigest()),
        )
        profile = GameProfile('owned:ordinal-and-raw', '1.0.0', 'Owned', 'Synthetic', 'Generated', sources)
        formats = FormatRegistry()
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = create_workspace({name: BytesIO(raw) for name, raw in native.items()}, profile,
                root / 'workspace', assets, formats, context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            images = workspace.manifest['assets']
            self.assertEqual(len(images), 2)
            self.assertEqual({a['kind'] for a in images}, {'image'})
            self.assertNotEqual(images[0]['member_key'], images[1]['member_key'])
            paths = [a['frames'][0]['image_path'] for a in images]
            self.assertEqual(len(set(paths)), 2)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            for name, raw in native.items():
                self.assertEqual((noop.root / name).read_bytes(), raw)
            width, height, rgba = decode_png_rgba((workspace.root / paths[0]).read_bytes())
            replacement = encode_rgba_png(width, height, bytes([rgba[0] ^ 3]) + rgba[1:])
            changed = export_workspace(workspace.root, root / 'changed', assets, formats,
                image_replacements={paths[0]: replacement}, reserve_bytes=0)
            self.assertEqual((changed.root / 'SceneOwned.pck').read_bytes(), scene)
            ordinal = assets.get_archive_codec('vn_aquaplus_container:sdat-ordinal', '1.0.0')
            output = BytesIO((changed.root / 'Data/owned.sdat').read_bytes())
            index = ordinal.inspect(output, {'variant': ORDINAL})
            values = []
            for member in index.members:
                sink = BytesIO()
                ordinal.read_member(output, index, member.key, sink, {'variant': ORDINAL})
                values.append(sink.getvalue())
            self.assertNotEqual(values[0], first)
            self.assertEqual(values[1:], [second, b'Owned metadata payload'])
            tex = assets.get_image_codec('vn_aquaplus_container:tex', '1.0.0')
            self.assertEqual(tex.decode(values[0], TEX).frames[0].png, replacement)


if __name__ == '__main__':
    unittest.main()
