"""Real Windows/Tk/GDI layout: moving retains pixels; resize and edits refresh."""
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@unittest.skipUnless(sys.platform == 'win32', 'Native Windows/Tk integration')
class NativeLayoutTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import scriptneko.desktop.renderer as native
        self.native = native
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        transport = Mock(handshake=lambda: dict(server_id='layout-server',
            project_id='layout-project', actor_id=1, project_name='Fixture'))
        transport.request.side_effect = AssertionError('No network in native layout fixture')
        transport.save.side_effect = AssertionError('No network saves in native layout fixture')
        # The real widget tree/GDI is mapped at alpha zero. Test preferences,
        # network and visible helper windows never touch a user's installation.
        original_attributes = tk.Wm.wm_attributes
        def invisible_attributes(window, *values):
            if len(values) > 1 and values[0] == '-alpha':
                values = ('-alpha', 0.0, *values[2:])
            return original_attributes(window, *values)
        self.patches = [patch.object(tk.Wm, 'attributes', invisible_attributes),
                        patch.object(tk.Wm, 'wm_attributes', invisible_attributes),
                        patch.object(tk.Misc, 'focus_force'),
                        patch.object(native.NativeOverlay, '_raise_layers'),
                        patch.object(native.NativeOverlay, '_refresh_dictionaries'),
                        patch.object(native.OverlayController, 'schedule_poll'),
                        patch.object(native.OverlayController, 'start')]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
            transport=transport, preferences_root=Path(self.temporary.name))
        self.addCleanup(self.overlay.close)
        self.overlay.root.attributes('-alpha', 0)
        # Call the actual Tcl command while constructor visibility is patched.
        self.overlay.root.tk.call('wm', 'deiconify', self.overlay.root._w)
        self.overlay.controller.apply_state(dict(success=True, index=0, total=1,
            entry=dict(id=1, revision=0, project_id='layout-project', document_id='d',
                       target_text='A real translation draft', source_text='Zażółć — source 😀')))
        self.pump(.28)

    def pump(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.overlay.root.update()
            time.sleep(.005)

    def test_drag_retains_photoimages_and_resize_and_edit_invalidate_them(self):
        overlay = self.overlay
        self.assertIsNotNone(overlay.source_photo)
        self.assertIsNotNone(overlay.translation_photo)
        initial_photos = overlay.source_photo, overlay.translation_photo
        with patch.object(self.native, '_render_grayscale_text',
                          wraps=self.native._render_grayscale_text) as raster:
            for step in range(40):
                overlay.root.geometry(f'+{80 + step * 2}+{80 + step}')
                overlay.root.update()
            self.pump(.10)
            self.assertEqual(raster.call_count, 0,
                'Position-only changes must reuse GDI text and PhotoImages')
            self.assertEqual((overlay.source_photo, overlay.translation_photo), initial_photos)
            self.assertEqual(overlay.helper_geometries[overlay.backdrop], overlay.root.geometry())
            width, height = overlay.root.winfo_width(), overlay.root.winfo_height()
            overlay.root.geometry(f'{width + 80}x{height}+80+80')
            self.pump(.15)
            self.assertGreaterEqual(raster.call_count, 2)
            self.assertIsNot(overlay.translation_photo, initial_photos[1])
            raster.reset_mock()
            overlay.translation.insert('end', ' changed')
            self.pump(.10)
            self.assertGreaterEqual(raster.call_count, 2)
            self.assertTrue(overlay.text().endswith(' changed'))

    def test_compact_overlay_wraps_status_and_preserves_settings_controls(self):
        overlay = self.overlay
        overlay.language = 'pl'
        overlay.collapse_header_var.set(False)
        overlay.root.geometry('320x400+40+100')
        overlay.present(dict(speaker='Jan', source_text='Zdanie.'), 12, 41566)
        overlay.status(overlay.tr('native.compareConflict'))
        self.pump(.22)
        self.assertIn('41566', overlay.counter_label.cget('text'))
        self.assertLessEqual(overlay.status_label.winfo_reqwidth(), overlay.footer.winfo_width())
        self.assertEqual(overlay.speaker_label.cget('text'), 'Jan')
        overlay.toggle_settings()
        self.pump(.18)
        self.assertGreaterEqual(overlay.settings_done_button.winfo_width(), overlay.settings_done_button.winfo_reqwidth())
        self.assertGreaterEqual(overlay.theme_reset.winfo_width(), overlay.theme_reset.winfo_reqwidth())
        refresh, reset = overlay.theme_refresh, overlay.theme_reset
        # At 96 DPI both labels can fit side by side even in a 320 px window.
        if reset.winfo_y() == refresh.winfo_y():
            self.assertGreaterEqual(refresh.winfo_width(), refresh.winfo_reqwidth())
            self.assertGreaterEqual(reset.winfo_x(), refresh.winfo_x() + refresh.winfo_width())
            self.assertLessEqual(reset.winfo_x() + reset.winfo_width(), reset.master.winfo_width())
            # Exercise the stacked layout even when the host uses smaller fonts.
            overlay._layout_settings_sections(refresh.winfo_reqwidth() + reset.winfo_reqwidth() - 1)
            overlay.root.update_idletasks()
        self.assertGreaterEqual(reset.winfo_y(), refresh.winfo_y() + refresh.winfo_height())
        overlay.toggle_settings()
        overlay.auto_expand_height_var.set(False)
        overlay.root.geometry('300x150+40+100')
        self.pump(.12)
        overlay.toggle_settings()
        self.pump(.12)
        self.assertGreaterEqual(overlay.root.winfo_height(), overlay.SETTINGS_MIN_HEIGHT)
        overlay.toggle_settings()
        self.pump(.12)
        self.assertEqual(overlay.root.winfo_height(), 150)

    def test_header_and_localized_settings_fit_saved_and_default_widths(self):
        overlay = self.overlay
        overlay.collapse_header_var.set(False)
        overlay._expand_header()
        overlay.present(dict(speaker='player', source_text='Zdanie.'), 12, 41566)
        overlay.settings_title.configure(text='Ustawienia nakładki')
        overlay.settings_done_button.configure(text='Gotowe')
        for width in (320, 520, round(520 * overlay.dpi / 96)):
            with self.subTest(width=width):
                overlay.root.geometry(f'{width}x400+40+180')
                self.pump(.16)
                self.assertTrue(overlay.speaker_label.winfo_ismapped())
                self.assertEqual(overlay.speaker_label.cget('text'), 'player')
                for button in (overlay.gear_button, overlay.close_button,
                               overlay.prev_button, overlay.next_button):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
                    self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                overlay.toggle_settings()
                self.pump(.16)
                for widget in (overlay.settings_done_button, overlay.settings_title):
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight())
                    self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
                overlay.toggle_settings()
                self.pump(.08)
        overlay._save_settings()
        self.assertEqual(overlay.preferences.load({})['geometry_dpi'], overlay.dpi)

    def test_theme_action_labels_wrap_and_recover_on_resize(self):
        overlay = self.overlay
        buttons = overlay.theme_refresh, overlay.theme_reset
        # Exercise wrapping even when the host runs at 96 DPI.
        labels = ('Refresh available overlay templates', 'Reset the current overlay style')
        for button, label in zip(buttons, labels):
            button.configure(text=label)
        overlay.toggle_settings()
        wide = sum(button.winfo_reqwidth() for button in buttons) + 160
        for width in (300, wide, 320):
            with self.subTest(width=width):
                overlay.root.geometry(f'{width}x500+40+100')
                self.pump(.18)
                for button, label in zip(buttons, labels):
                    self.assertEqual(button.itemcget(button._label, 'text'), label)
                    left, top, right, bottom = button.bbox(button._label)
                    self.assertGreaterEqual(min(left, top), 0)
                    self.assertLessEqual(right, button.winfo_width())
                    self.assertLessEqual(bottom, button.winfo_height())
                if width == wide:
                    self.assertEqual(buttons[0].winfo_y(), buttons[1].winfo_y())
                    self.assertLessEqual(buttons[0].winfo_x() + buttons[0].winfo_width(), buttons[1].winfo_x())
                else:
                    self.assertGreaterEqual(buttons[1].winfo_y(), buttons[0].winfo_y() + buttons[0].winfo_height())

    def test_settings_cards_reflow_and_theme_selection_stays_after_all_cards(self):
        overlay = self.overlay
        self.assertEqual(len(overlay.settings_cards), 4)
        for card in overlay.settings_cards:
            self.assertIsInstance(card, self.native.RoundedPanel)
        for width, columns in [(360, 1), (720, 2), (320, 1)]:
            overlay._layout_settings_sections(width)
            for index, card in enumerate(overlay.settings_cards):
                placement = card.grid_info()
                self.assertEqual(int(placement['row']), index // columns)
                self.assertEqual(int(placement['column']), index % columns)
        children = overlay.settings_content.pack_slaves()
        self.assertLess(children.index(overlay.settings_cards_grid),
                        children.index(overlay.native_theme_picker))

    def test_rounded_settings_cards_and_controls_fit_narrow_and_wide_viewports(self):
        overlay = self.overlay
        # Settings changes must remain invisible in this real-widget fixture.
        with patch.object(overlay, '_apply_layer_opacity'):
            overlay.toggle_settings()
            for width in (320, 520, 780, 1000):
                with self.subTest(width=width):
                    overlay.root.geometry(f'{width}x700+80+80')
                    self.pump(.12)
                    grid = overlay.settings_cards_grid
                    for card in overlay.settings_cards:
                        self.assertGreater(card.winfo_width(), 160)
                        self.assertGreater(card.content.winfo_width(), 130)
                        self.assertGreaterEqual(card.winfo_x(), 0)
                        self.assertLessEqual(card.winfo_x() + card.winfo_width(), grid.winfo_width())
                    for row in overlay.settings_control_rows:
                        control = row['control']
                        self.assertGreater(control.winfo_width(), 20)
                        self.assertGreaterEqual(control.winfo_x(), 0)
                        self.assertLessEqual(control.winfo_x() + control.winfo_width(),
                                             control.master.winfo_width())

    def test_source_toggle_keeps_compact_order_without_headings_and_retains_draft(self):
        overlay = self.overlay
        original_translation = overlay.translation
        original_text = overlay.text()
        self.assertFalse(hasattr(overlay, 'source_heading'))
        self.assertFalse(hasattr(overlay, 'translation_heading'))
        self.assertEqual(overlay.source_divider.cget('bg'), self.native.KEY_COLOR)
        self.assertEqual(overlay.source_divider_window.cget('bg'), '#ffffff')
        with patch.object(overlay, '_apply_layer_opacity'):
            for visible in (False, True, False, True):
                overlay.show_source_var.set(visible)
                overlay._apply_settings(save=False)
                self.pump(.04)
                children = overlay.body.pack_slaves()
                self.assertEqual(overlay.source_container in children, visible)
                if visible:
                    self.assertEqual(children.index(overlay.source_container) + 1,
                                     children.index(overlay.translation_container))
                    self.assertEqual(overlay.source_text_body.winfo_y(), 0,
                                     'Source starts immediately, without a heading row')
                    self.assertEqual(overlay.source_divider_window.state(), 'normal')
                    self.assertEqual(overlay.source_divider_window.winfo_height(), 1)
                    self.assertEqual(overlay.source_divider_window.winfo_y(),
                                     overlay.source_divider.winfo_rooty())
                else:
                    self.assertEqual(children.index(overlay.translation_container), 0)
                    self.assertEqual(overlay.source_divider_window.state(), 'withdrawn')
                self.assertIs(overlay.translation, original_translation)
                self.assertEqual(overlay.text(), original_text)

    def test_source_divider_has_half_text_alpha_over_every_backdrop_and_theme(self):
        import ctypes
        overlay = self.overlay
        # The fixture forces actual windows invisible. Record requested alpha,
        # without exposing a helper or changing the user's running overlay.
        for theme in ('Neko (neko)', 'Neko Light (neko-light)'):
            overlay.native_theme_var.set(theme)
            overlay._choose_native_theme()
            self.assertEqual(overlay.source_divider_window.cget('bg'), '#ffffff')
            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(overlay.source_divider_window.winfo_id(), 2)
            style = user32.GetWindowLongW(hwnd, -20)
            self.assertEqual(style & (0x20 | 0x08000000), 0x20 | 0x08000000,
                             'The divider must pass through input and never activate')
            for background in (0, 75, 100):
                for text in (20, 40, 100):
                    with self.subTest(theme=theme, background=background, text=text):
                        overlay.background_opacity_var.set(background)
                        overlay.text_opacity_var.set(text)
                        with patch.object(overlay.source_divider_window, 'attributes') as alpha:
                            overlay._apply_layer_opacity()
                        alpha.assert_called_once_with('-alpha', .5 * text / 100)
        overlay.toggle_settings()
        self.pump(.04)
        self.assertEqual(overlay.source_divider_window.state(), 'withdrawn')
        overlay.toggle_settings()
        self.pump(.04)
        self.assertEqual(overlay.source_divider_window.state(), 'normal')

    def test_account_spelling_settings_apply_without_duplicate_dictionary_controls(self):
        from scriptneko.desktop.spellcheck import Dictionary
        overlay = self.overlay
        overlay.controller.entry['target_locale'] = 'pl'
        overlay._dictionaries_loaded(overlay.dictionary_generation, True,
            (Dictionary('pl-PL', 'Polish'), Dictionary('en-GB', 'English (UK)')))
        self.assertFalse(hasattr(overlay, 'dictionary_picker'))
        self.assertFalse(hasattr(overlay, 'dictionary_refresh_button'))
        overlay.apply_spelling_settings(dict(enabled=True, language='', revision='0'*64, dictionaries_generation=-1))
        self.assertTrue(overlay.spellcheck_var.get())
        self.assertEqual(overlay._effective_dictionary(), 'pl-PL')
        overlay.apply_spelling_settings(dict(enabled=True, language='en-GB', revision='1'*64, dictionaries_generation=-1))
        self.assertEqual(overlay._effective_dictionary(), 'en-GB')
        overlay._dictionaries_loaded(overlay.dictionary_generation, True, (Dictionary('pl-PL', 'Polish'),))
        self.assertIsNone(overlay._effective_dictionary())
        overlay._save_settings()
        self.assertNotIn('spellcheck_language', overlay.preferences.load({}))
        self.assertNotIn('spellcheck', overlay.preferences.load({}))

    def test_windows_error_ranges_highlight_the_word_after_non_bmp_characters(self):
        from scriptneko.desktop.spellcheck import check_text, installed_dictionaries, resolve_language
        dictionaries = installed_dictionaries()
        if not (language := resolve_language('pl', dictionaries)):
            self.skipTest('Polish spelling dictionary is not installed')
        overlay = self.overlay
        content = '😀 To jest prawdziwa próba ortografii zzzzxyz.'
        overlay.translation.delete('1.0', 'end')
        overlay.translation.insert('1.0', content)
        overlay.spellcheck_var.set(True)
        overlay._apply_spellcheck_result(content, True, check_text(content, language))
        tagged = overlay.translation.tag_ranges('spell_error')
        self.assertEqual(len(tagged), 2)
        self.assertEqual(overlay.translation.get(tagged[0], tagged[1]), 'zzzzxyz')

    def test_child_configure_is_ignored_and_pending_render_is_not_postponed(self):
        overlay = self.overlay
        with patch.object(overlay, '_helper_geometry', wraps=overlay._helper_geometry) as helper:
            overlay._sync_layers(SimpleNamespace(widget=overlay.translation))
            self.assertEqual(helper.call_count, 0)
        with patch.object(self.native, '_render_grayscale_text',
                          wraps=self.native._render_grayscale_text) as raster:
            overlay._schedule_text_render()
            scheduled = overlay.render_after_id
            for _ in range(30):
                overlay._schedule_text_render()
                self.assertEqual(overlay.render_after_id, scheduled)
            self.pump(.07)
            self.assertGreaterEqual(raster.call_count, 2)
        overlay._update_source_copy_hover(overlay.source_container.winfo_rootx() + 1,
                                          overlay.source_container.winfo_rooty() + 1)
        self.assertFalse(overlay.source_copy_hovered,
                         'Moving over source text must not highlight the copy button')
        self.assertEqual(overlay.source_copy_button.cget('fg'), '#e7e9f5')
        button = overlay.source_copy_button
        center_x = button.winfo_rootx() + button.winfo_width() // 2
        center_y = button.winfo_rooty() + button.winfo_height() // 2
        overlay._update_source_copy_hover(center_x, center_y)
        self.assertTrue(overlay.source_copy_hovered)
        self.assertEqual(overlay.source_copy_button.cget('fg'), '#30374d')
        self.assertEqual(overlay.source_copy_button.cget('bg'), '#e7e9f5')
        self.assertEqual(overlay.source_copy_button.cget('activeforeground'), '#30374d')
        self.assertEqual(overlay.source_copy_button.cget('activebackground'), '#e7e9f5')
        overlay._update_source_copy_hover(button.winfo_rootx() - 1, center_y)
        self.assertFalse(overlay.source_copy_hovered,
                         'The old padded hit region must not activate hover')
        self.assertEqual(overlay.source_copy_button.cget('fg'), '#e7e9f5')
        overlay._update_source_copy_hover(center_x, center_y)
        self.assertTrue(overlay.source_copy_hovered)
        overlay._update_source_copy_hover(-10000, -10000)
        self.assertFalse(overlay.source_copy_hovered)
        self.assertEqual(overlay.source_copy_button.cget('fg'), '#e7e9f5')
        for option in ('bg', 'outline'):
            self.assertEqual(overlay.source_copy_button.cget(option), self.native.KEY_COLOR)
        self.assertEqual(button.cget('activebackground'), '#e7e9f5')
        self.assertEqual(button.cget('activeforeground'), '#30374d')

    def test_copy_hit_uses_exact_button_position_without_waiting_for_hover_poll(self):
        overlay = self.overlay
        button = overlay.source_copy_button
        left, top = button.winfo_rootx(), button.winfo_rooty()
        width, height = button.winfo_width(), button.winfo_height()
        center = SimpleNamespace(x_root=left + width // 2, y_root=top + height // 2)
        overlay._update_source_copy_hover(-10000, -10000)
        self.assertFalse(overlay.source_copy_hovered)
        self.assertTrue(overlay._source_copy_hit(center),
                        'A direct click must work before the next hover poll')
        for x, y in ((left - 1, center.y_root), (left + width, center.y_root),
                     (center.x_root, top - 1), (center.x_root, top + height)):
            with self.subTest(x=x, y=y):
                self.assertFalse(overlay._source_copy_hit(SimpleNamespace(x_root=x, y_root=y)))
        with patch.object(overlay, '_copy_source_text') as copied:
            overlay._source_shield_button_press(center)
            overlay._source_shield_button_release(center)
            copied.assert_called_once_with()
        for unavailable in ('source', 'option', 'settings', 'disabled'):
            with self.subTest(unavailable=unavailable):
                source, option, settings = overlay.source_text, overlay.show_copy_button_var.get(), overlay.settings_visible
                state = button.cget('state')
                try:
                    if unavailable == 'source':
                        overlay.source_text = ''
                    elif unavailable == 'option':
                        overlay.show_copy_button_var.set(False)
                    elif unavailable == 'settings':
                        overlay.settings_visible = True
                    else:
                        button.configure(state='disabled')
                    self.assertFalse(overlay._source_copy_hit(center))
                finally:
                    overlay.source_text = source
                    overlay.show_copy_button_var.set(option)
                    overlay.settings_visible = settings
                    button.configure(state=state)

    def test_drag_suspends_resize_windows_once_and_release_restores_them(self):
        overlay = self.overlay
        overlay.collapse_header_var.set(False)
        overlay._expand_header()
        self.pump(.06)
        handles = tuple(overlay.resize_windows.values())
        self.assertTrue(all(handle.state() == 'normal' for handle in handles))
        origin = (overlay.root.winfo_x(), overlay.root.winfo_y())
        overlay._start_drag(SimpleNamespace(x_root=100, y_root=100))
        initial_photos = overlay.source_photo, overlay.translation_photo
        with patch.object(overlay, '_helper_geometry', wraps=overlay._helper_geometry) as geometry, \
                patch.object(overlay, '_map_helper', wraps=overlay._map_helper) as mapper, \
                patch.object(self.native, '_render_grayscale_text', wraps=self.native._render_grayscale_text) as raster:
            for step in range(12):
                overlay._drag(SimpleNamespace(x_root=110 + step, y_root=120 + step))
                overlay.root.update()
                self.assertTrue(overlay.drag_surfaces_suspended)
                self.assertTrue(all(handle.state() == 'withdrawn' for handle in handles))
            self.assertFalse(any(call.args[0] in handles for call in geometry.call_args_list))
            self.assertFalse(any(call.args[0] in handles for call in mapper.call_args_list))
            self.assertEqual(raster.call_count, 0)
            self.assertEqual((overlay.source_photo, overlay.translation_photo), initial_photos)
            # Root bindtag also receives release from content/label descendants.
            overlay.translation_container.event_generate('<ButtonRelease-1>', x=2, y=2)
            self.pump(.06)
        self.assertIsNone(overlay.drag_origin)
        self.assertFalse(overlay.drag_surfaces_suspended)
        self.assertEqual((overlay.root.winfo_x(), overlay.root.winfo_y()),
                         (origin[0] + 21, origin[1] + 31))
        self.assertTrue(all(handle.state() == 'normal' for handle in handles))
        for handle in handles:
            self.assertEqual(handle.geometry(), overlay.helper_geometries[handle])
        # The handles remain usable for an actual resize immediately afterwards.
        width = overlay.root.winfo_width()
        overlay._start_resize(SimpleNamespace(x_root=200, y_root=200), 'e')
        overlay._resize(SimpleNamespace(x_root=240, y_root=200))
        self.pump(.08)
        self.assertEqual(overlay.root.winfo_width(), width + 40)

    def test_header_window_and_source_shield_release_finish_drag(self):
        overlay = self.overlay
        overlay.collapse_header_var.set(False)
        overlay._expand_header()
        self.pump(.04)
        for release_widget in (overlay.header_window, overlay.source_shield):
            with self.subTest(release_widget=str(release_widget)):
                # Source starts moving only outside its copy hit target.
                press = SimpleNamespace(x_root=overlay.source_container.winfo_rootx() + 2,
                                        y_root=overlay.source_container.winfo_rooty() + 2)
                if release_widget is overlay.source_shield:
                    overlay._source_shield_button_press(press)
                    overlay._source_shield_drag(SimpleNamespace(x_root=press.x_root + 15,
                                                               y_root=press.y_root + 12))
                else:
                    overlay._start_drag(press)
                    overlay._drag(SimpleNamespace(x_root=press.x_root + 15, y_root=press.y_root + 12))
                self.pump(.03)
                self.assertTrue(overlay.drag_surfaces_suspended)
                release_widget.event_generate('<ButtonRelease-1>', x=2, y=2)
                self.pump(.04)
                self.assertIsNone(overlay.drag_origin)
                self.assertFalse(overlay.drag_surfaces_suspended)
                self.assertTrue(all(handle.state() == 'normal' for handle in overlay.resize_windows.values()))
                self.assertIsNone(overlay.source_shield_press)

    def test_drag_and_helpers_keep_absolute_negative_coordinates_and_restore_them(self):
        overlay = self.overlay
        # This assertion concerns geometry, independently of the user's current
        # pointer position and the automatic hover-header collapse timer.
        overlay.collapse_header_var.set(False)
        overlay._expand_header()
        overlay.root.geometry('520x300+80+5')
        self.pump(.07)
        overlay.drag_origin = (100, 100, 80, 5)
        overlay._drag(SimpleNamespace(x_root=-20, y_root=80))
        self.pump(.07)
        overlay._finish_drag()
        self.pump(.04)
        self.assertEqual((overlay.root.winfo_x(), overlay.root.winfo_y()), (-40, -15))
        header_y = -15 - (overlay.HEADER_HEIGHT - overlay.COLLAPSED_HEADER_HEIGHT)
        self.assertEqual(overlay.helper_geometries[overlay.header_window],
                         f'520x{overlay.HEADER_HEIGHT}+-40+{header_y}')
        self.assertTrue(overlay.helper_geometries[overlay.backdrop].endswith('+-40+-15'))
        self.assertEqual(overlay.helper_geometries[overlay.resize_windows['nw']], '8x8+-40+-15')
        for helper, expected in [(overlay.header_window, (-40, header_y)),
                                 (overlay.resize_windows['nw'], (-40, -15))]:
            helper.attributes('-alpha', 0)
            helper.tk.call('wm', 'deiconify', helper._w)
            self.pump(.03)
            self.assertEqual((helper.winfo_x(), helper.winfo_y()), expected)
        overlay._save_settings()
        overlay.close()
        restored = self.native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
            transport=overlay.transport, preferences_root=Path(self.temporary.name))
        try:
            restored.root.attributes('-alpha', 0)
            restored.root.tk.call('wm', 'deiconify', restored.root._w)
            restored.root.update()
            self.assertEqual((restored.root.winfo_x(), restored.root.winfo_y()), (-40, -15))
        finally:
            restored.close()


class GeometryValidationTests(unittest.TestCase):
    def test_default_and_saved_geometry_scale_once_and_fit_work_area(self):
        from scriptneko.desktop.windows import _startup_geometry
        screen = (3840, 2160)
        areas = [(0, 0, *screen)]
        for dpi in (96, 144, 192, 216, 240, 288):
            with self.subTest(dpi=dpi):
                header = round(48 * dpi / 96) - 6
                geometry = _startup_geometry('520x300+80+80', screen, work_areas=areas,
                                             dpi=dpi, header_height=header)
                self.assertEqual(geometry, f'{round(520*dpi/96)}x{round(300*dpi/96)}+80+{max(80,header)}')
                self.assertEqual(_startup_geometry(geometry, screen, work_areas=areas, dpi=dpi,
                                                    saved_dpi=dpi, header_height=header), geometry)
        custom = '640x420+100+180'
        self.assertEqual(_startup_geometry(custom, screen, work_areas=areas, dpi=288), custom)
        self.assertEqual(_startup_geometry(custom, screen, work_areas=areas, dpi=288, saved_dpi=144),
                         '1280x840+100+180')
        self.assertEqual(_startup_geometry('520x300+80+80', screen, work_areas=areas,
                                           dpi=288, saved_dpi=288, header_height=138), '520x300+80+138')
        self.assertEqual(_startup_geometry('520x300+80+80', (1280, 720), work_areas=[(0, 0, 1280, 680)],
                                           dpi=288, header_height=138), '1280x542+0+138')

    def test_startup_geometry_restores_disconnected_monitor_and_keeps_negative_monitor(self):
        from scriptneko.desktop.windows import _startup_geometry
        areas = [(-1920, -200, 0, 880), (0, 0, 1920, 1040)]
        self.assertEqual(_startup_geometry('520x300+-1800+-100', (1920, 1080),
                                          work_areas=areas), '520x300+-1800+-100')
        self.assertEqual(_startup_geometry('520x300+-40+-15', (1920, 1080),
                                          work_areas=areas), '520x300+-40+-15')
        self.assertEqual(_startup_geometry('520x300+4500+200', (1920, 1080),
                                          work_areas=areas), '520x300+1400+200')
        self.assertEqual(_startup_geometry('520x300-80-20', (1920, 1080),
                                          work_areas=areas), '520x300+1320+760')

    def test_tk_absolute_and_edge_relative_coordinates_and_malformed_forms(self):
        from scriptneko.settings import DeviceSettings
        for geometry in ['520x300+-80+-20', '520x300-80+20', '520x300+80-20', '520x300+0+0']:
            self.assertEqual(DeviceSettings.parse({'geometry': geometry}).geometry, geometry)
        for geometry in ['520x300--80+20', '520x300+80', 'bad', '520x300+80+20;command']:
            with self.assertRaises(ValueError):
                DeviceSettings.parse({'geometry': geometry})


if __name__ == '__main__':
    unittest.main()
