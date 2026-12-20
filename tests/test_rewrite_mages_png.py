"""Owned raster fixtures; no game archives, resources or provider calls."""
from io import BytesIO
import json
from pathlib import Path
import unittest

from PIL import Image
from plugin_manifest import validate_manifest
from plugins.vn_mages_container.image_png import MagesPngCodec
from plugins.vn_mages_container.plugin import setup
from scriptneko.sdk import GameAssetError, PluginContext


class MagesPngTests(unittest.TestCase):
    def test_public_registration_and_explicit_config(self):
        context = PluginContext('vn_mages_container')
        setup(context)
        self.assertEqual(set(context.image_codecs), {
            'vn_mages_container:png',
            'vn_mages_container:dds-bc3-palette',
            'vn_mages_container:dds-bc3-recompress',
            'vn_mages_container:cc-sprite-png-with-opacity',
            'vn_mages_container:sg-steam-sprite-png-with-opacity',
            'vn_mages_container:sg0-steam-sprite-png-with-opacity',
            'vn_mages_container:sg0-dds-chain',
        })
        self.assertEqual(set(context.archive_codecs), {
            'vn_mages_container:mpk',
            'vn_mages_container:mpk-zlib',
            'vn_mages_container:cc-sprite-atlas-pairs',
            'vn_mages_container:sg-steam-sprite-atlas-pairs',
            'vn_mages_container:sg0-steam-sprite-atlas-pairs',
        })
        self.assertFalse(context.formats)
        self.assertFalse(context.game_profiles)
        path = Path(__file__).resolve().parents[1] / 'plugins/engines/vn_mages_container/plugin.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        validate_manifest(manifest)
        self.assertFalse(manifest['enabled_by_default'])
        self.assertEqual(set(manifest['image_codecs']), set(context.image_codecs))
        codec = context.image_codecs['vn_mages_container:png']
        for config in ({}, {'format': 'jpeg'}, {'format': 'webp'}, {'format': 'PNG'},
                       {'format': 'png', 'key': 'none'}):
            with self.assertRaises(GameAssetError):
                codec.validate_config(config)

    def test_native_noop_pixel_change_and_alpha_preservation(self):
        codec = MagesPngCodec()
        config = {'format': 'png'}
        output = BytesIO()
        Image.new('RGBA', (3, 2), (30, 60, 90, 120)).save(output, 'PNG')
        raw = output.getvalue()
        doc = codec.decode(raw, config)
        self.assertEqual(codec.encode(doc, {}, config), raw)
        frame = doc.frames[0]
        self.assertEqual(codec.encode(doc, {frame.frame_id: frame.png}, config), raw)
        with Image.open(BytesIO(frame.png)) as opened:
            pixels = opened.convert('RGBA')
            pixels.putpixel((1, 1), (200, 100, 50, 120))
            edited = BytesIO()
            pixels.save(edited, 'PNG')
        changed = codec.encode(doc, {frame.frame_id: edited.getvalue()}, config)
        self.assertNotEqual(changed, raw)
        with Image.open(BytesIO(changed)) as opened:
            self.assertEqual(opened.convert('RGBA').tobytes(), pixels.tobytes())
        with self.assertRaises(GameAssetError):
            codec.encode(doc, {'unknown': edited.getvalue()}, config)

    def test_bad_crc_and_non_png_are_refused(self):
        codec = MagesPngCodec()
        output = BytesIO()
        Image.new('RGB', (2, 2), (1, 2, 3)).save(output, 'PNG')
        raw = bytearray(output.getvalue())
        raw[29] ^= 1
        for value in (bytes(raw), b'not a PNG'):
            with self.assertRaises(GameAssetError):
                codec.decode(value, {'format': 'png'})


if __name__ == '__main__':
    unittest.main()
