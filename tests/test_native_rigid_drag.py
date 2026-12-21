"""Real Windows/Tk rigid dragging, with isolated drafts and invisible surfaces.

These are geometry/lifecycle regressions, not claims about compositor FPS. Every
native alpha setter is forced to zero, and no user preferences or network is used.
"""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@unittest.skipUnless(sys.platform == 'win32', 'Real Windows/Tk integration')
class NativeRigidDragTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import scriptneko.desktop.renderer as native
        self.native = native
        self.temporary = tempfile.TemporaryDirectory(prefix='scriptneko-rigid-drag-')
        self.addCleanup(self.temporary.cleanup)
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        identity = dict(server_id='rigid-drag-fixture', project_id='fixture',
                        actor_id=1, project_name='Isolated drag regression')
        self.transport = Mock(handshake=lambda: identity)
        self.transport.request.side_effect = AssertionError('No network in drag fixture')
        self.transport.save.side_effect = AssertionError('No network saves in drag fixture')
        original_attributes = tk.Wm.wm_attributes

        def invisible_attributes(window, *values):
            if len(values) > 1 and values[0] == '-alpha':
                values = ('-alpha', 0.0, *values[2:])
            return original_attributes(window, *values)

        for item in (
            patch.object(tk.Wm, 'attributes', invisible_attributes),
            patch.object(tk.Wm, 'wm_attributes', invisible_attributes),
            patch.object(tk.Misc, 'focus_force'),
            patch.object(native.NativeOverlay, '_refresh_dictionaries'),
            patch.object(native.NativeOverlay, '_watch_header_pointer'),
            patch.object(native.OverlayController, 'start'),
            patch.object(native.OverlayController, 'schedule_poll'),
            patch.object(native.OverlayController, 'save_now'),
        ):
            self.patches.enter_context(item)
        self.overlay = native.NativeOverlay('http://127.0.0.1:1', 'b' * 32,
            transport=self.transport, identity=identity,
            preferences_root=Path(self.temporary.name))
        self.addCleanup(self.overlay.close)
        self.overlay.collapse_header_var.set(False)
        self.overlay.auto_expand_height_var.set(False)
        self.overlay._expand_header()
        self.overlay.root.geometry('760x480+80+120')
        self.overlay.controller.apply_state(dict(success=True, index=0, total=1,
            entry=dict(id=77, revision=3, project_id='fixture', document_id='scene',
                speaker='Fixture', source_text='Behind me lies the pitch black ocean.',
                target_text='Za mną rozciąga się czarny ocean.', target_locale='pl')))
        self.pump(.16)
        self.assertTrue(all(window.state() == 'normal' for window in self.surfaces()))

    def tearDown(self):
        self.assertEqual(self.transport.request.call_count, 0)
        self.assertEqual(self.transport.save.call_count, 0)

    def pump(self, seconds=.045):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.overlay.root.update()
            time.sleep(.003)

    def surfaces(self):
        overlay = self.overlay
        return (overlay.root, overlay.backdrop, overlay.header_window,
                overlay.source_shield, overlay.input_shield, overlay.source_divider_window)

    @staticmethod
    def geometry(window):
        return (window.winfo_x(), window.winfo_y(),
                window.winfo_width(), window.winfo_height())

    def snapshot(self):
        return {window: self.geometry(window) for window in self.surfaces()
                if window.state() == 'normal'}

    def assert_translated(self, before, dx, dy):
        for window, (x, y, width, height) in before.items():
            with self.subTest(surface=window.title()):
                self.assertEqual(self.geometry(window), (x + dx, y + dy, width, height))

    def start(self, x=200, y=220):
        self.overlay._start_drag(SimpleNamespace(x_root=x, y_root=y))

    def move(self, x, y):
        self.overlay._drag(SimpleNamespace(x_root=x, y_root=y))

    def test_every_visible_layer_moves_in_same_transaction_before_tk_event_pump(self):
        overlay = self.overlay
        before = self.snapshot()
        self.assertEqual(len(before), 6, 'The fixture must exercise every visible layer')
        self.start()
        photos = (overlay.source_photo, overlay.translation_photo)
        with patch.object(overlay.root, 'geometry', wraps=overlay.root.geometry) as tk_geometry, \
                patch.object(overlay, '_helper_geometry', wraps=overlay._helper_geometry) as helper, \
                patch.object(self.native, '_render_grayscale_text',
                             wraps=self.native._render_grayscale_text) as raster:
            self.move(235, 247)
            # Deliberately before root.update(): no one layer may wait for the
            # root's queued Configure event to catch up with the foreground.
            self.assert_translated(before, 35, 27)
            # The initial group capture may first reconcile existing Tk layout.
            # Only later move notifications must bypass sequential sync.
            preparation_calls = helper.call_count
            for step in range(6):
                overlay.root.update()
                self.move(240 + step, 250 + step)
                self.assert_translated(before, 40 + step, 30 + step)
            overlay.root.update()
            self.assertEqual(tk_geometry.call_count, 0,
                'Native movement must include root rather than moving it earlier via Tk')
            self.assertEqual(helper.call_count, preparation_calls,
                'Queued move Configure events must not sequentially move helper HWNDs')
            self.assertEqual(raster.call_count, 0)
            self.assertEqual((overlay.source_photo, overlay.translation_photo), photos)
        overlay._finish_drag()
        self.pump()
        self.assert_translated(before, 45, 35)
        for handle in overlay.resize_windows.values():
            self.assertEqual(handle.state(), 'normal')
            self.assertEqual(handle.geometry(), overlay.helper_geometries[handle])

    def test_edit_mode_preserves_text_selection_undo_and_local_draft(self):
        overlay = self.overlay
        overlay._enter_edit_mode()
        overlay.translation.insert('end', ' — local draft 😀')
        self.pump(.035)
        overlay.controller.cancel('save_timer')
        overlay.translation.tag_add('sel', '1.0', '1.2')
        overlay.translation.mark_set('insert', '1.2')
        content = overlay.text()
        selection = overlay.translation.tag_ranges('sel')
        draft = dict(overlay.controller.drafts.get(77))
        widget = overlay.translation
        self.assertTrue(overlay.controller.dirty)
        self.start()
        self.move(255, 275)
        self.assertEqual(overlay.text(), content)
        self.assertIs(overlay.translation, widget)
        self.assertTrue(overlay.edit_mode)
        self.assertEqual(overlay.translation.tag_ranges('sel'), selection)
        self.assertEqual(overlay.translation.index('insert'), '1.2')
        self.assertEqual(overlay.controller.drafts.get(77), draft)
        overlay._finish_drag()
        self.pump(.035)
        self.assertTrue(overlay.controller.dirty)
        self.assertEqual(overlay.text(), content)
        self.assertEqual(overlay.controller.drafts.get(77), draft)
        overlay.translation.edit_undo()
        self.assertNotEqual(overlay.text(), content, 'Moving must retain the existing undo history')

    def test_settings_group_does_not_map_hidden_text_hit_surfaces(self):
        overlay = self.overlay
        overlay.toggle_settings()
        self.pump(.08)
        before = self.snapshot()
        self.assertEqual(set(before), {overlay.root, overlay.backdrop, overlay.header_window})
        self.start()
        self.move(235, 245)
        self.assert_translated(before, 35, 25)
        self.assertEqual(overlay.source_shield.state(), 'withdrawn')
        self.assertEqual(overlay.input_shield.state(), 'withdrawn')
        self.assertEqual(overlay.source_divider_window.state(), 'withdrawn')
        overlay.root.update()
        self.assert_translated(before, 35, 25)
        overlay._finish_drag()
        self.pump(.035)
        self.assertTrue(overlay.settings_visible)
        self.assertEqual(overlay.source_shield.state(), 'withdrawn')
        self.assertEqual(overlay.input_shield.state(), 'withdrawn')
        self.assertEqual(overlay.source_divider_window.state(), 'withdrawn')

    def test_live_source_layout_and_root_resize_rebase_active_group(self):
        overlay = self.overlay
        self.start()
        self.move(220, 240)
        self.pump(.025)
        overlay.root.geometry('820x560+100+140')
        incoming = dict(overlay.controller.entry,
            source_text='Longer live source with several wrapped lines. ' * 10,
            speaker='Updated fixture speaker')
        overlay.present(incoming, 0, 1)
        self.pump(.10)
        before = self.snapshot()
        self.assertEqual(before[overlay.root][2:], (820, 560))
        self.assertGreater(before[overlay.source_shield][3], 30)
        self.assertEqual(overlay.source_text, incoming['source_text'])
        self.move(260, 260)
        # The pending gesture's origin still targets +140,+160. New helper
        # offsets and dimensions must come from the changed live widget layout.
        self.assert_translated(before, 40, 20)
        overlay._finish_drag()
        self.pump()
        self.assert_translated(before, 40, 20)

    def test_source_only_layout_change_invalidates_offsets_without_root_resize(self):
        overlay = self.overlay
        self.start()
        self.move(220, 240)
        self.pump(.025)
        original_root_size = self.geometry(overlay.root)[2:]
        original_input_y = overlay.input_shield.winfo_y()
        incoming = dict(overlay.controller.entry,
            source_text='New source metadata wraps to extra lines in the existing window. ' * 8)
        overlay.present(incoming, 0, 1)
        self.pump(.10)
        self.assertEqual(self.geometry(overlay.root)[2:], original_root_size)
        self.assertTrue(overlay.translation.winfo_ismapped())
        self.assertEqual(overlay.input_shield.state(), 'normal')
        self.assertNotEqual(overlay.input_shield.winfo_y(), original_input_y,
            'The fixture must change source/input offsets without resizing root')
        before = self.snapshot()
        self.move(240, 255)
        self.assert_translated(before, 20, 15)
        overlay.root.update()
        self.assert_translated(before, 20, 15)
        overlay._finish_drag()
        self.pump(.055)
        self.assert_translated(before, 20, 15)

    def test_long_source_scrolls_without_displacing_the_editor(self):
        overlay = self.overlay
        for dpi in (96, 144, 192, 240, 288):
            # Tk scaling is private to this invisible test interpreter.
            overlay.root.tk.call('tk', 'scaling', dpi / 72)
            for expand in (False, True):
                with self.subTest(dpi=dpi, auto_expand=expand):
                    self.check_long_source(expand)

    def check_long_source(self, expand):
        overlay = self.overlay
        overlay.auto_expand_height_var.set(expand)
        overlay.root.geometry('760x480+80+120')
        overlay.present(dict(overlay.controller.entry, source_text='Wrapped text. ' * 200), 0, 1)
        self.pump(.16)
        self.assertTrue(overlay.translation.winfo_ismapped())
        self.assertEqual(overlay.input_shield.state(), 'normal')
        line = int(overlay.root.tk.call('font','metrics',overlay.translation.cget('font'),'-linespace'))
        self.assertGreaterEqual(overlay.translation.winfo_height(), line + 2 * overlay.theme['text-padding'])
        self.assertGreater(overlay.source_scroll_limit, 0)
        self.assertLessEqual(overlay.source_photo.height(), overlay._source_viewport())
        overlay._scroll_source(SimpleNamespace(delta=-120))
        self.pump(.06)
        self.assertGreater(overlay.source_scroll, 0)
        overlay._enter_edit_mode()
        overlay.translation.insert('end', '!')
        self.assertTrue(overlay.text().endswith('!'))
        overlay.present(dict(overlay.controller.entry, source_text='Short'), 0, 1)
        self.pump(.10)
        self.assertEqual(overlay.source_scroll, 0)
        self.assertFalse(overlay.source_scroll_thumb.winfo_ismapped())

    def test_negative_coordinates_persist_and_later_tk_resize_keeps_position(self):
        overlay = self.overlay
        before = self.snapshot()
        self.start()
        self.move(-80, 50)
        self.assert_translated(before, -280, -170)
        overlay._finish_drag()
        self.pump()
        self.assertEqual((overlay.root.winfo_x(), overlay.root.winfo_y()), (-200, -50))
        overlay._save_settings()
        self.assertEqual(overlay.preferences.load({})['geometry'], '760x480+-200+-50')
        overlay.root.geometry('800x500+-200+-50')
        self.pump(.08)
        self.assertEqual(self.geometry(overlay.root), (-200, -50, 800, 500))
        self.assertEqual(self.geometry(overlay.backdrop), self.geometry(overlay.root))
        overlay._start_resize(SimpleNamespace(x_root=100, y_root=100), 'e')
        overlay._resize(SimpleNamespace(x_root=125, y_root=100))
        self.pump(.08)
        self.assertEqual(self.geometry(overlay.root), (-200, -50, 825, 500))

    def test_press_release_without_motion_does_not_hide_or_reposition_layers(self):
        overlay = self.overlay
        before = self.snapshot()
        handles = tuple(overlay.resize_windows.values())
        with patch.object(overlay, '_helper_geometry', wraps=overlay._helper_geometry) as helper:
            self.start()
            self.assertFalse(overlay.drag_surfaces_suspended)
            self.assertTrue(all(handle.state() == 'normal' for handle in handles))
            overlay._finish_drag()
            self.assertIsNone(overlay.drag_origin)
            self.assertFalse(overlay.drag_surfaces_suspended)
            self.assertEqual(helper.call_count, 0)
        self.assert_translated(before, 0, 0)

    def assert_native_failure_falls_back(self, operation):
        overlay = self.overlay
        before = self.snapshot()
        with patch.object(self.native.NativeWindowGroup, operation,
                          side_effect=self.native.WindowGroupError('Injected native failure')) as failure:
            self.start()
            self.move(240, 250)
            self.pump(.04)
            self.assertTrue(failure.called)
            self.assertTrue(overlay.native_drag_failed)
            self.assertIsNone(overlay.native_drag_group)
            self.assert_translated(before, 40, 30)
            # The fallback remains usable for the remainder of this gesture.
            self.move(245, 255)
            self.pump(.035)
            self.assert_translated(before, 45, 35)
            overlay._finish_drag()
            self.pump(.035)
        self.assertTrue(all(handle.state() == 'normal'
                            for handle in overlay.resize_windows.values()))
        self.assertEqual(overlay.text(), 'Za mną rozciąga się czarny ocean.')
        # A transient native error must not disable the fast path permanently.
        retry_before = self.snapshot()
        self.start()
        self.move(212, 233)
        self.assert_translated(retry_before, 12, 13)
        self.assertFalse(overlay.native_drag_failed)
        overlay._finish_drag()
        self.pump(.035)
        self.assert_translated(retry_before, 12, 13)

    def test_capture_error_falls_back_without_losing_text_or_final_geometry(self):
        self.assert_native_failure_falls_back('capture')

    def test_move_error_falls_back_without_losing_text_or_final_geometry(self):
        self.assert_native_failure_falls_back('move')


if __name__ == '__main__':
    unittest.main()
