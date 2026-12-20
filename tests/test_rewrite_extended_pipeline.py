"""Owned fixtures verify new formats through the public host workspace pipeline."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest

from tests.profile_paths import plugin_path
from plugins.vn_aquaplus_container.plugin import setup as aqua_setup
from plugins.vn_reallive.plugin import setup as g00_setup
from plugins.vn_renpy_container.plugin import setup as renpy_setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetRule, GameProfile, GameSource,
    NativePackageContext, PluginContext, SingleFileArchiveCodec, decode_png_rgba, encode_rgba_png)
from test_rewrite_g00_extended import TYPE1, TYPE2, indexed, regions
from test_rewrite_rpyc import LEGACY, fixture as rpyc_fixture, say, text
from test_rewrite_steam_tex import CONFIG as TEX_CONFIG, texture

ROOT = Path(__file__).resolve().parents[1]


class ExtendedPipelineTests(unittest.TestCase):
    def providers(self):
        assets, formats = GameAssetRegistry(), FormatRegistry()
        for identity, setup in [('vn_aquaplus_container', aqua_setup),
                                ('vn_reallive', g00_setup), ('vn_renpy_container', renpy_setup)]:
            context = PluginContext(identity)
            setup(context)
            manifest = json.loads((plugin_path(ROOT / 'plugins', identity) / 'plugin.json').read_text(encoding='utf-8'))
            self.assertFalse(manifest['enabled_by_default'])
            for key in ('formats', 'image_codecs', 'archive_codecs'):
                self.assertEqual(set(manifest.get(key, [])), set(getattr(context, key)))
            for codec in context.archive_codecs.values():
                assets.register_archive_codec(codec)
            for codec in context.image_codecs.values():
                assets.register_image_codec(codec)
            for adapter in context.formats.values():
                formats.register(adapter)
        assets.register_archive_codec(SingleFileArchiveCodec('owned:file'))
        return assets, formats

    def test_loose_dialogue_palette_regions_and_tex_import_noop_and_edited_export(self):
        assets, formats = self.providers()
        native = {'owned/script.rpyc': rpyc_fixture([say(text('Owned sentence.'))]),
                  'owned/palette.g00': indexed(), 'owned/regions.g00': regions(),
                  'owned/texture.tex': texture(), 'owned/opaque.bin': b'Owned opaque bytes.'}
        kinds = {'rpyc': ('dialogue', 'vn_renpy_container:rpyc', LEGACY),
                 'palette': ('image', 'vn_reallive:g00-extended', {'variant': TYPE1}),
                 'regions': ('image', 'vn_reallive:g00-extended', {'variant': TYPE2}),
                 'tex': ('image', 'vn_aquaplus_container:tex', TEX_CONFIG)}
        sources = []
        for name, raw in native.items():
            key = 'rpyc' if name.endswith('.rpyc') else 'tex' if name.endswith('.tex') else Path(name).stem
            if key in kinds:
                kind, identity, config = kinds[key]
                rule = GameAssetRule('*', kind, CodecRef(identity, '1.0.0', config))
            else:
                rule = GameAssetRule('*', 'passthrough')
            sources.append(GameSource(name, CodecRef('owned:file', '1.0.0', {'member_name': name}),
                                      (rule,), sha256(raw).hexdigest()))
        profile = GameProfile('owned:extended', '1.0.0', 'Owned pipeline', 'Synthetic', 'Generated', tuple(sources))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = create_workspace({name: BytesIO(raw) for name, raw in native.items()}, profile,
                root / 'workspace', assets, formats, context=NativePackageContext('en', 'pl'), reserve_bytes=0)
            self.assertEqual(len(workspace.manifest['assets']), 4)
            noop = export_workspace(workspace.root, root / 'noop', assets, formats, reserve_bytes=0)
            for name, raw in native.items():
                self.assertEqual((noop.root / name).read_bytes(), raw)
            document = next(asset for asset in workspace.manifest['assets'] if asset['kind'] == 'dialogue')
            adapter = formats.get('vn_renpy_container:rpyc')
            parsed = adapter.parse(native['owned/script.rpyc'], LEGACY)
            following = adapter.render(parsed, {parsed.units[0].key: 'Owned longer replacement!'}, LEGACY)
            images = [asset for asset in workspace.manifest['assets'] if asset['kind'] == 'image']
            replacements = {}
            for image in images:
                for frame in image['frames']:
                    path = frame['image_path']
                    width, height, rgba = decode_png_rgba((workspace.root / path).read_bytes())
                    if frame['frame_id'] == 'palette':
                        pixels = rgba[4:8] + rgba[4:]
                    else:
                        pixels = bytes([rgba[0] ^ 7]) + rgba[1:]
                    replacements[path] = encode_rgba_png(width, height, pixels)
                    # One region change must preserve the second native region.
                    if frame['frame_id'].startswith('region-'):
                        break
            edited = export_workspace(workspace.root, root / 'edited', assets, formats,
                document_replacements={document['document_path']: following}, image_replacements=replacements,
                reserve_bytes=0)
            self.assertEqual((edited.root / 'owned/script.rpyc').read_bytes(), following)
            self.assertEqual((edited.root / 'owned/opaque.bin').read_bytes(), native['owned/opaque.bin'])
            for name in ('owned/palette.g00', 'owned/regions.g00', 'owned/texture.tex'):
                self.assertNotEqual((edited.root / name).read_bytes(), native[name])
            self.assertEqual(sum(row['changed_members'] for row in edited.manifest['sources']), 4)


if __name__ == '__main__':
    unittest.main()
