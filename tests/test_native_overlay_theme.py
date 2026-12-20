"""Native CSS contract and real Tk widgets, with windows/network suppressed."""
from pathlib import Path
import json
import sys
import tempfile
import time
import threading
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_overlay_theme import NativeThemeRegistry, ThemeError, ThemeBindings, ThemeValue, parse_css


class ThemeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = NativeThemeRegistry().themes['neko'].values

    def theme(self, css, name='custom'):
        path = self.root / name
        path.mkdir(exist_ok=True)
        (path / 'native-overlay.json').write_text(json.dumps(dict(id=name, name='Custom', api_version=1, css='style.css')))
        (path / 'style.css').write_text(css, encoding='utf-8')
        return path

    def test_defaults_and_independent_native_package(self):
        self.theme(':root { --native-text: #ffe; }')
        registry = NativeThemeRegistry(self.root)
        self.assertEqual(set(registry.themes), {'neko', 'custom'})
        self.assertEqual(registry.themes['custom'].values['text'], '#ffffee')
        self.assertEqual(registry.themes['custom'].values['background'], self.base['background'])
        self.assertFalse((self.root / 'custom/template.json').exists())

    def test_css_variables_cascade_units(self):
        theme = parse_css('''/* comment */ :root {
          --accent: rgb(10, 20, 30); --native-speaker: var(--accent);
          --native-text: white !important; --native-text: black;
          --native-font-family: "Arial"; --native-font-size: 18pt;
          --native-content-padding: 4px;
        }''', self.base)
        self.assertEqual(theme['speaker'], '#0a141e')
        self.assertEqual(theme['text'], '#ffffff')
        self.assertEqual(theme['font-family'], 'Arial')
        self.assertEqual(theme['font-size'], 18)

    def test_invalid_css_is_actionable_not_silently_ignored(self):
        for css in ('body { color: red; }', '@import "https://example.com/x.css";',
                    ':root { --native-typo: red; }', ':root { --native-text: transparent; }',
                    ':root { --native-text: #010001; }', ':root { --native-text: var(--missing); }',
                    ':root { --a: var(--b); --b: var(--a); --native-text: var(--a); }',
                    ':root { --native-font-size: 100pt; }', ':root { --native-font-size: 12px; }',
                    ':root { --native-background: url(file:///etc/passwd); }', ':root { bad }'):
            with self.subTest(css=css), self.assertRaises(ThemeError):
                parse_css(css, self.base)

    def test_invalid_package_does_not_hide_neko(self):
        path = self.theme(':root { --native-text: #fff; }')
        manifest = json.loads((path / 'native-overlay.json').read_text())
        manifest['css'] = '../outside.css'
        (path / 'native-overlay.json').write_text(json.dumps(manifest))
        registry = NativeThemeRegistry(self.root)
        self.assertEqual(set(registry.themes), {'neko'})
        self.assertIn('custom', registry.errors)

    def test_semantic_bindings_distinguish_equal_initial_colors(self):
        class Widget:
            def __init__(self, **kwargs): self.values = kwargs
            def configure(self, **kwargs): self.values.update(kwargs)
            def winfo_exists(self): return True
        bindings = ThemeBindings()
        widget = bindings.widget(Widget, bg=ThemeValue('button-active', '#33455a'),
                                 fg=ThemeValue('border', '#33455a'))
        bindings.apply({'button-active': '#ffffff', 'border': '#000000'})
        self.assertEqual(widget.values, {'bg': '#ffffff', 'fg': '#000000'})

    @unittest.skipUnless(sys.platform == 'win32', 'Native Windows widget integration')
    def test_live_theme_preserves_text_undo_and_settings(self):
        import tkinter as tk
        import scriptneko.desktop.renderer as native
        self.theme(''' :root { --native-background: #112233;
            --native-text: #ffeedd; --native-button: #123456;
            --native-border: #abcdef; --native-font-family: "Arial";
            --native-font-size: 18pt; --native-content-padding: 20px;
            --native-text-padding: 10px; }''')
        registry = NativeThemeRegistry(self.root)
        with patch.object(native, 'NativeThemeRegistry', return_value=registry), \
             patch.object(tk.Tk, 'deiconify'), patch.object(tk.Toplevel, 'deiconify'), \
             patch.object(native.NativeOverlay, '_raise_layers'), \
             patch.object(native.OverlayController, 'start'):
            overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32, preferences_root=self.root,
                transport=Mock(handshake=lambda: dict(server_id='server', project_id='project', actor_id=1, project_name='Fixture')))
            try:
                overlay.translation.insert('1.0', 'Unsaved translation')
                overlay.translation.edit_separator()
                overlay.translation.insert('end', '!')
                overlay.controller.dirty = True
                original_widget = overlay.translation
                overlay.native_theme_var.set('Custom (custom)')
                overlay._choose_native_theme()
                self.assertIs(overlay.translation, original_widget)
                self.assertEqual(overlay.translation.get('1.0', 'end-1c'), 'Unsaved translation!')
                self.assertTrue(overlay.controller.dirty)
                overlay.translation.edit_undo()
                self.assertEqual(overlay.translation.get('1.0', 'end-1c'), 'Unsaved translation')
                self.assertEqual(overlay.backdrop.cget('bg'), '#112233')
                self.assertEqual(overlay.prev_button.cget('bg'), '#123456')
                self.assertEqual(overlay.translation.cget('highlightbackground'), '#abcdef')
                self.assertEqual(overlay.translation.cget('bg'), native.KEY_COLOR)
                self.assertEqual(overlay.font_size_var.get(), 18)
                overlay.font_size_var.set(21); overlay._apply_settings()
                overlay.native_theme_var.set('Neko (neko)'); overlay._choose_native_theme()
                overlay.native_theme_var.set('Custom (custom)'); overlay._choose_native_theme()
                self.assertEqual(overlay.font_size_var.get(), 21)
                overlay._choose_native_theme(reset=True)
                self.assertEqual(overlay.font_size_var.get(), 18)
                overlay._save_settings()
                self.assertEqual(json.loads(overlay.config_path.read_text())['native_theme'], 'custom')
                (self.root / 'custom/style.css').write_text(':root { --native-background: #334455; }')
                with patch.object(native, 'NativeThemeRegistry', side_effect=lambda: NativeThemeRegistry(self.root)):
                    overlay._refresh_native_themes()
                    self.assertEqual(overlay.backdrop.cget('bg'), '#334455')
                    self.assertEqual(overlay.translation.get('1.0', 'end-1c'), 'Unsaved translation')
                    (self.root / 'custom/style.css').write_text('body { color: red; }')
                    overlay._refresh_native_themes()
                    self.assertEqual(overlay.settings['native_theme'], 'neko')
                    self.assertIn('custom', overlay.native_theme_errors.get())
            finally:
                overlay.close()

    @unittest.skipUnless(sys.platform == 'win32', 'Native Windows widget integration')
    def test_real_tk_autosave_focus_opacity_and_close_during_blocked_save(self):
        import tkinter as tk
        from scriptneko.desktop.renderer import NativeOverlay
        from scriptneko.desktop.controller import OverlayController
        from scriptneko.desktop.drafts import DraftStore
        from scriptneko.desktop.windows import _render_grayscale_text
        entry = {'id': 1, 'revision': 0, 'target_text': 'Original', 'source_text': 'Source', 'project_id':'p', 'document_id':'d'}
        saving, release = threading.Event(), threading.Event()
        def request(path, payload=None):
            if path.startswith('/state'):
                return dict(success=True, entry=entry, index=0, total=1, live_index=-1)
            saving.set()
            release.wait(5)
            return dict(success=True, entries=[entry | {'revision': 1, 'target_text': payload['content']}])
        transport = Mock(handshake=lambda: dict(server_id='test-server', project_id='test-project', actor_id=1, project_name='Fixture'), request=request, save=lambda payload:request('/save-test',payload))
        # Mapping an alpha-zero test window exercises real Tk focus without a
        # visible overlay covering the developer's desktop. No game is launched.
        with patch.object(tk.Tk, 'deiconify'), patch.object(tk.Toplevel, 'deiconify'), \
             patch.object(NativeOverlay, '_raise_layers'), patch.object(OverlayController, 'start'):
            overlay = NativeOverlay('http://127.0.0.1:1', 'b' * 32, transport=transport, preferences_root=self.root)
        try:
            overlay.root.attributes('-alpha', 0)
            overlay.root.deiconify()
            overlay.controller._drain()
            overlay.controller.apply_state(dict(success=True, entry=entry, index=0, total=1))
            overlay.controller.cancel('poll_timer')
            overlay._enter_edit_mode()
            overlay.translation.focus_force()
            overlay.root.update()
            overlay.translation.edit_separator()
            overlay.translation.insert('end', ' draft')
            overlay.root.update()
            self.assertTrue(overlay.controller.dirty)
            focus = overlay.root.focus_get()
            self.assertIs(focus, overlay.translation)
            opacity = overlay.background_opacity_var.get(), overlay.text_opacity_var.get()
            overlay.native_theme_var.set('Neko Light (neko-light)')
            overlay._choose_native_theme()
            overlay.root.update()
            self.assertIs(overlay.root.focus_get(), focus)
            self.assertEqual((overlay.background_opacity_var.get(), overlay.text_opacity_var.get()), opacity)
            self.assertEqual(overlay.text(), 'Original draft')
            self.assertEqual(str(overlay.settings_content.winfo_children()[-1].cget('textvariable')),
                             str(overlay.native_theme_errors))
            deadline = time.monotonic() + 3
            while not saving.is_set() and time.monotonic() < deadline:
                overlay.root.update()
                time.sleep(.01)
            self.assertTrue(saving.is_set(), '650ms autosave did not run')
            # Exercise actual Windows rasterization too, not merely imports.
            rendered = _render_grayscale_text('Zażółć 😀', 240, 18, '#ffffff')
            self.assertIsNotNone(rendered)
            self.assertGreater(rendered[1], 0)
            started = time.monotonic()
            overlay.close()
            self.assertLess(time.monotonic() - started, .8)
            draft = DraftStore(overlay.controller.drafts.path).get(1)
            self.assertEqual(draft['content'], 'Original draft')
            self.assertIn('operation_id', draft['request'])
        finally:
            release.set()
            if not overlay.controller.closed:
                overlay.close()


if __name__ == '__main__':
    unittest.main()
