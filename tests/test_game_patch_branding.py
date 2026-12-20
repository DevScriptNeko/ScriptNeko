"""Headless checks for trusted patcher artwork and its preferred source."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from scriptneko.game_patches import runtime_gui
from scriptneko.game_patches.source_delivery import (
    BRAND_FILES, BRAND_RESOURCE_DIRECTORY, MAX_SOURCE_BYTES, SOURCE_FILES,
)

ROOT = Path(__file__).resolve().parents[1]


class PatcherBrandingTests(unittest.TestCase):
    def test_source_and_frozen_windows_use_identical_artwork_and_inherit_to_dialogs(self):
        for frozen in (False, True):
            root, image = Mock(), object()
            resources = ROOT / 'synthetic-frozen-resources'
            expected = resources / BRAND_RESOURCE_DIRECTORY if frozen else ROOT / 'tools/launcher_assets'
            with self.subTest(frozen=frozen), patch.object(sys, 'frozen', frozen, create=True), \
                    patch.object(sys, '_MEIPASS', str(resources), create=True), \
                    patch.object(sys, 'platform', 'win32'), \
                    patch.object(runtime_gui.tk, 'PhotoImage', return_value=image) as photo:
                runtime_gui._set_window_icon(root)
                photo.assert_called_once_with(master=root, file=str(expected / 'scriptneko-icon.png'))
                root.iconphoto.assert_called_once_with(True, image)
                root.iconbitmap.assert_called_once_with(default=str(expected / 'scriptneko.ico'))
                self.assertIs(root._scriptneko_icon, image)

    def test_png_and_windows_icon_are_independent_fallbacks(self):
        root = Mock()
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(runtime_gui.tk, 'PhotoImage', side_effect=tk.TclError('unavailable')):
            runtime_gui._set_window_icon(root)
        root.iconphoto.assert_not_called()
        root.iconbitmap.assert_called_once()
        root = Mock()
        root.iconbitmap.side_effect = tk.TclError('unavailable')
        with patch.object(sys, 'platform', 'win32'), \
                patch.object(runtime_gui.tk, 'PhotoImage', return_value=object()):
            runtime_gui._set_window_icon(root)
        root.iconphoto.assert_called_once()

    def test_icons_are_set_before_manifest_loading_or_error_dialog_without_creating_tk(self):
        root, package, calls = Mock(), Path('synthetic-patch.exe'), []
        with patch.object(runtime_gui.tk, 'Tk', return_value=root), \
                patch.object(runtime_gui, '_set_window_icon', side_effect=lambda value: calls.append(('icon', value))), \
                patch.object(runtime_gui, 'load_release', side_effect=lambda value: calls.append(('load', value)) or {}), \
                patch.object(runtime_gui, 'PatchInstaller') as controller:
            self.assertEqual(runtime_gui.run_gui(package), 0)
        self.assertEqual(calls, [('icon', root), ('load', package)])
        controller.assert_called_once_with(root, package, {})

    def test_preferred_source_contains_exact_artwork_renderer_inputs_and_licensing(self):
        required = {'appearance/neko/logo.svg', 'appearance/neko/logo-transparent.svg',
                    'appearance/neko/logo-mascot.svg', *BRAND_FILES,
                    'tools/launcher_assets/scriptneko-mascot.png',
                    'tools/launcher_assets/PROVENANCE.json', 'tools/derive_brand_logo.py',
                    'tools/build_launcher_assets.cjs', 'package.json', 'pnpm-lock.yaml',
                    'docs/licenses/ASSETS.md', 'docs/licenses/assets.json'}
        self.assertTrue(required.issubset(SOURCE_FILES))
        self.assertEqual(len(SOURCE_FILES), len(set(SOURCE_FILES)))
        self.assertEqual(MAX_SOURCE_BYTES, 8 * 1024**2)
        self.assertLess(sum((ROOT / name).stat().st_size for name in required), 512 * 1024)
        provenance = json.loads((ROOT / 'tools/launcher_assets/PROVENANCE.json').read_text('utf-8'))
        for name, key in ((BRAND_FILES[0], 'icon_sha256'), (BRAND_FILES[1], 'png_sha256'),
                          ('appearance/neko/logo.svg', 'source_sha256'),
                          ('appearance/neko/logo-transparent.svg', 'display_source_sha256')):
            self.assertEqual(sha256((ROOT / name).read_bytes()).hexdigest(), provenance[key])
        self.assertNotIn('appearance/neko/head.svg', SOURCE_FILES)

    def test_ico_has_all_seven_png_images_from_the_pinned_main_executable_icon(self):
        raw = (ROOT / BRAND_FILES[0]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         '3e834e9883dd67b38e4ec399e0b8d0c8b492af64a3ddea84703885c207893395')
        self.assertEqual(struct.unpack_from('<HHH', raw), (0, 1, 7))
        sizes = []
        end = 6 + 7 * 16
        for index in range(7):
            width, height, colors, reserved, planes, bits, size, offset = struct.unpack_from('<BBBBHHII', raw, 6 + index * 16)
            width, height = width or 256, height or 256
            self.assertEqual((width, height, colors, reserved, planes, bits), (width, width, 0, 0, 1, 32))
            self.assertEqual(offset, end)
            png = raw[offset:offset + size]
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack_from('>II', png, 16), (width, height))
            sizes.append(width)
            end += size
        self.assertEqual(sizes, [16, 24, 32, 48, 64, 128, 256])
        self.assertEqual(end, len(raw))


if __name__ == '__main__':
    unittest.main()
