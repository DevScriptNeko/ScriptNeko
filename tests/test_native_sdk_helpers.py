"""Synthetic codec fixtures for public SDK 2.27 and the author-side delta checks."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack
import unittest
from unittest.mock import patch

from plugin_manifest import validate_manifest
from plugins.resource_tokyo_dark_short_png import resize_png_provider as png
from plugins.vn_hakuoki_gallery.flat_gallery_archive import digest
from scriptneko import sdk
from scriptneko.game_patches import short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches import tokyo_dark_resize_png_stock as stock
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk._scope import invocation_scope


class NativeSdkHelpersTests(unittest.TestCase):
    def test_consumers_pin_the_first_host_with_their_helpers(self):
        root = Path(__file__).resolve().parents[1] / 'plugins'
        consumers = {
            'engines': ('vn_circus_crx', 'vn_drv3', 'vn_hakuoki_gallery', 'vn_scarlet_wide',
                        'vn_silver_case_face_names', 'vn_slay_princess_atlas', 'vn_tokyo_babel_large_icons'),
            'resources': ('resource_tokyo_dark_long_png', 'resource_tokyo_dark_short_png'),
        }
        for group, plugins in consumers.items():
            for name in plugins:
                with self.subTest(name=name):
                    manifest = json.loads((root / group / name / 'plugin.json').read_bytes())
                    validate_manifest(manifest)
                    with patch.object(sdk, 'SDK_VERSION', '2.26.1'), self.assertRaisesRegex(ValueError, 'newer'):
                        validate_manifest(manifest)

    def test_gallery_validation_observes_cancellation_only_in_its_scope(self):
        invocation = sdk.Invocation(cancellation=sdk.Cancellation(lambda: True))
        with invocation_scope(invocation), self.assertRaises(sdk.PluginError) as error:
            digest(BytesIO(b'asset'))
        self.assertEqual(error.exception.code, 'cancelled')
        self.assertEqual(digest(BytesIO(b'asset')), sha256(b'asset').hexdigest())

    def test_wire_characters_and_png_framing(self):
        text = 'あŁódźい'
        self.assertEqual(sdk.decode_nightshade_shifted(sdk.encode_nightshade_shifted(text)), text)
        raw = sdk.encode_rgba_png(1, 1, bytes([42, 0, 0, 255]))
        width, height, _, records, tail = sdk.parse_png_chunks(raw)
        self.assertEqual((width, height, tail), (1, 1, b''))
        with sdk.ImageOutputBuffer(len(raw)) as output:
            output.write(sdk.PNG_SIGNATURE)
            for _, _, record in records:
                output.write(record)
            self.assertEqual(output.getvalue(), raw)
            with self.assertRaises(sdk.GameAssetError):
                output.write(b'x')

    def test_dib24_preserves_mask_and_rejects_alpha_or_extent_changes(self):
        width = 48
        header = pack('<IiiHHIIiiII', 40, width, width * 2, 1, 24, 0, 0, 0, 0, 0, 0)
        raw = header + bytes(3 * width * width + 8 * width)
        rgba = sdk.decode_dib24_icon(raw, width)
        self.assertEqual(rgba, bytes([0, 0, 0, 255]) * width**2)
        changed = bytes([11, 12, 13, 255]) + rgba[4:]
        output = sdk.encode_dib24_icon(raw, width, changed)
        offset = len(header) + 3 * width * (width - 1)
        self.assertEqual(output, raw[:offset] + bytes([13, 12, 11]) + raw[offset+3:])
        with self.assertRaises(sdk.GameAssetError):
            sdk.encode_dib24_icon(raw, width, bytes(len(rgba)))
        with self.assertRaises(sdk.GameAssetError):
            sdk.decode_dib24_icon(raw[:-1], width)

    def test_stock_geometry_boundaries(self):
        block = sdk.DELTA_BLOCK_BYTES
        for before, after, expected in (
                (block - 1, block, None), (block, block, 'edge'),
                (block, block + 1, 'midblock'), (block + 1, 2 * block + 2, 'balanced'),
                (block, 2 * block + 2, None)):
            with self.subTest(before=before, after=after):
                self.assertEqual(sdk.stock_delta_geometry(before, after), expected)

    def test_tokyo_png_transport_is_checked_against_the_host_selection(self):
        def metadata(raw):
            return {'size': len(raw), 'sha256': sha256(raw).hexdigest()}

        original = sdk.encode_rgba_png(8, 8, bytes([0, 0, 0, 255]) * 64)
        target = sdk.encode_rgba_png(8, 8, b''.join(bytes([n, 0, 0, 255]) for n in range(64)))
        revised = png.native.rebuild(original, target)
        before, after = metadata(original), metadata(revised)
        algorithm = short_stock_delta if len(original) == len(revised) else short_resize_stock_delta
        profile = dict(zip(('profile_id', 'version'), stock.PROFILE, strict=True))
        row = dict(name='fixture', path='fixture', original=before, output=after,
                   payload={'algorithm': algorithm.ALGORITHM})
        slot = (len(original), before['sha256'], png.layout_fingerprint(original, 'resize'), 'resize')
        with patch.object(png, 'roster', return_value={'fixture': slot}):
            output = BytesIO()
            stock.write(profile, row, BytesIO(original), BytesIO(revised), output, None, None)
            self.assertEqual(output.getvalue(), algorithm.encode(original, revised))
            with patch.object(png.native, 'transport', return_value='unknown'), self.assertRaises(PatchError):
                stock.write(profile, row, BytesIO(original), BytesIO(revised), BytesIO(), None, None)
