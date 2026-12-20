# SPDX-License-Identifier: GPL-3.0-only
"""Owned alpha image through the actual reusable loose-resource host route."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from plugins.resource_loose_raster.plugin import setup
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.game_patches.delta import encode, decode
from scriptneko.sdk import (PluginContext, NativePackageContext, profile_from_dict,
                            decode_png_rgba, encode_rgba_png)


class LooseRasterHostTests(unittest.TestCase):
    def test_alpha_native_noop_edit_reimport_and_patch_delta(self):
        context = PluginContext('resource_loose_raster')
        setup(context)
        registry, formats = GameAssetRegistry(), FormatRegistry()
        for codec in context.archive_codecs.values():
            registry.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            registry.register_image_codec(codec)
        raw = encode_rgba_png(2, 1, bytes([20, 30, 40, 0, 50, 60, 70, 128]))
        changed = encode_rgba_png(2, 1, bytes([21, 30, 40, 0, 50, 60, 70, 128]))
        name = 'owned resources/alpha.png'

        def profile(data):
            return profile_from_dict({'profile_id': 'owned_loose:alpha', 'version': '1.0.0',
                'name': 'Owned transparent image', 'engine': 'Loose raster resources',
                'edition': 'Invented fixture', 'sources': [{'name': name, 'sha256': sha256(data).hexdigest(),
                    'archive': {'codec_id': 'resource_loose_raster:single-file', 'version': '1.0.0',
                                'config': {'member_name': name}}, 'rules': [{'pattern': name, 'kind': 'image',
                    'codec': {'codec_id': 'resource_loose_raster:raster', 'version': '1.0.0',
                              'config': {'format': 'png'}}}]}]})

        with tempfile.TemporaryDirectory(prefix='scriptneko-owned-loose-raster-') as temporary:
            root = Path(temporary)
            workspace = create_workspace({name: BytesIO(raw)}, profile(raw), root / 'workspace', registry, formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            frame = workspace.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((workspace.root / frame['image_path']).read_bytes()), decode_png_rgba(raw))
            noop = export_workspace(workspace.root, root / 'noop', registry, formats, reserve_bytes=0)
            self.assertEqual((noop.root / name).read_bytes(), raw)
            edited = export_workspace(workspace.root, root / 'edited', registry, formats,
                image_replacements={frame['image_path']: changed}, reserve_bytes=0)
            native = (edited.root / name).read_bytes()
            self.assertEqual(decode_png_rgba(native), decode_png_rgba(changed))
            fresh = create_workspace({name: BytesIO(native)}, profile(native), root / 'reimport', registry, formats,
                context=NativePackageContext('en', 'pl'), import_kinds=['image'], reserve_bytes=0)
            fresh_frame = fresh.manifest['assets'][0]['frames'][0]
            self.assertEqual(decode_png_rgba((fresh.root / fresh_frame['image_path']).read_bytes()), decode_png_rgba(changed))
            patch, restored = BytesIO(), BytesIO()
            encode(BytesIO(raw), BytesIO(native), patch, original_size=len(raw), output_size=len(native))
            decode(BytesIO(raw), BytesIO(patch.getvalue()), restored, original_size=len(raw), output_size=len(native))
            self.assertEqual(restored.getvalue(), native)


if __name__ == '__main__':
    unittest.main()
