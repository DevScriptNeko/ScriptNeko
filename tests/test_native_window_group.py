"""Fast adapter failure tests and an invisible Windows/Tk geometry check."""
from __future__ import annotations

import ctypes
import os
import sys
import unittest
from unittest.mock import Mock, patch

from scriptneko.desktop import window_group as native


class FakeWidget:
    def __init__(self, native_id):
        self.native_id, self.exists = native_id, True

    def winfo_exists(self):
        return self.exists

    def winfo_toplevel(self):
        return self

    def winfo_id(self):
        return self.native_id


class FakeApi:
    def __init__(self):
        self.desktop = 7
        self.handles = [0x100001001, 0x100001002]
        self.rects = dict(zip(self.handles, [(80, 140, 760, 360), (80, 106, 760, 38)]))
        self.parents = dict.fromkeys(self.handles, self.desktop)
        self.styles = dict.fromkeys(self.handles, 0)
        self.pids = dict.fromkeys(self.handles, os.getpid())
        self.wrappers = dict(zip((100, 200), self.handles))
        self.pending = []
        self.GetAncestor = Mock(side_effect=self.ancestor)
        self.GetDesktopWindow = Mock(return_value=self.desktop)
        self.IsWindow = Mock(side_effect=lambda handle: handle in self.rects)
        self.GetWindowThreadProcessId = Mock(side_effect=self.process)
        self.GetWindowLongPtrW = Mock(side_effect=lambda handle, index: self.styles[handle])
        self.GetWindowLongW = Mock(side_effect=lambda handle, index: self.styles[handle])
        self.GetWindowRect = Mock(side_effect=self.rectangle)
        self.BeginDeferWindowPos = Mock(return_value=0x100000999)
        self.DeferWindowPos = Mock(side_effect=self.defer)
        self.EndDeferWindowPos = Mock(side_effect=self.end)

    def ancestor(self, handle, kind):
        if kind == 2:
            return self.wrappers.get(handle, handle)
        return self.parents[handle]

    def process(self, handle, target):
        ctypes.cast(target, ctypes.POINTER(ctypes.c_uint32)).contents.value = self.pids[handle]
        return 12

    def rectangle(self, handle, target):
        value = ctypes.cast(target, ctypes.POINTER(native._Rect)).contents
        x, y, width, height = self.rects[handle]
        value.left, value.top, value.right, value.bottom = x, y, x+width, y+height
        return 1

    def defer(self, batch, handle, z_order, x, y, width, height, flags):
        self.pending.append((handle, x, y))
        return batch+1

    def end(self, batch):
        for handle, x, y in self.pending:
            _, _, width, height = self.rects[handle]
            self.rects[handle] = (x, y, width, height)
        self.pending.clear()
        return 1


class NativeWindowGroupTests(unittest.TestCase):
    def setUp(self):
        self.platform = patch.object(native.os, 'name', 'nt')
        self.platform.start()
        self.addCleanup(self.platform.stop)
        self.api = FakeApi()
        self.widgets = [FakeWidget(100), FakeWidget(200)]

    def capture(self):
        return native.NativeWindowGroup.capture(self.widgets, _user32=self.api)

    def test_capture_uses_native_wrapper_geometry_and_full_width_handles(self):
        group = self.capture()
        self.assertEqual(group.last_delta, (0, 0))
        self.assertEqual(group.members[0], native.WindowGroupMember(self.widgets[0], self.api.handles[0], 80, 140, 760, 360))
        self.assertIsInstance(group.members, tuple)
        self.assertTrue(group.valid)
        self.assertTrue(group.matches_sizes())
        self.assertTrue(group.is_current())
        self.assertIs(self.api.DeferWindowPos.restype, ctypes.c_void_p)
        self.assertIs(self.api.BeginDeferWindowPos.restype, ctypes.c_void_p)
        self.assertIs(self.api.DeferWindowPos.argtypes[0], ctypes.c_void_p)

    def test_move_is_one_position_only_batch_and_offsets_are_absolute(self):
        group = self.capture()
        previous_commit = []
        original_end = self.api.EndDeferWindowPos.side_effect
        self.api.EndDeferWindowPos.side_effect = lambda batch: (previous_commit.append(group.last_delta), original_end(batch))[1]
        group.move(-160, -200)
        self.assertEqual(group.last_delta, (-160, -200))
        self.assertEqual(previous_commit, [(0, 0)])
        self.assertEqual(self.api.rects[self.api.handles[0]], (-80, -60, 760, 360))
        self.assertEqual(self.api.BeginDeferWindowPos.call_args.args, (2,))
        for call in self.api.DeferWindowPos.call_args_list:
            self.assertEqual(call.args[2], None)
            self.assertEqual(call.args[5:7], (0, 0))
            self.assertEqual(call.args[7], 0x0001 | 0x0004 | 0x0010 | 0x0200)
        self.assertEqual(self.api.EndDeferWindowPos.call_count, 1)
        self.assertEqual(self.api.EndDeferWindowPos.call_args.args, (0x10000099B,))
        group.move(15, 10)
        self.assertEqual(self.api.rects[self.api.handles[0]], (95, 150, 760, 360))
        self.assertTrue(group.is_current())

    def test_same_delta_does_not_schedule_a_native_move(self):
        group = self.capture()
        group.move(0, 0)
        self.api.BeginDeferWindowPos.assert_not_called()
        group.move(1, 2)
        group.move(1, 2)
        self.assertEqual(self.api.BeginDeferWindowPos.call_count, 1)

    def test_non_windows_rejected(self):
        with patch.object(native.os, 'name', 'posix'), self.assertRaises(native.WindowGroupError):
            self.capture()

    def test_empty_and_duplicate_groups_rejected(self):
        for widgets in ([], [self.widgets[0], self.widgets[0]]):
            with self.subTest(widgets=widgets), self.assertRaises(native.WindowGroupError):
                native.NativeWindowGroup.capture(widgets, _user32=self.api)

    def test_invalid_tk_widget_rejected(self):
        for widget in (FakeWidget(0), FakeWidget(True), FakeWidget(-1), FakeWidget(2**100), object()):
            with self.subTest(widget=widget), self.assertRaises(native.WindowGroupError):
                native.NativeWindowGroup.capture([widget], _user32=self.api)
        self.widgets[0].exists = False
        with self.assertRaises(native.WindowGroupError):
            self.capture()

    def test_tk_child_widget_is_not_promoted_to_its_top_level(self):
        child = FakeWidget(123)
        child.winfo_toplevel = lambda: self.widgets[0]
        with self.assertRaises(native.WindowGroupError):
            native.NativeWindowGroup.capture([child], _user32=self.api)

    def test_foreign_process_child_and_non_desktop_parent_rejected(self):
        handle = self.api.handles[0]
        cases = [(self.api.pids, handle, os.getpid()+1),
                 (self.api.styles, handle, 0x40000000), (self.api.parents, handle, self.api.handles[1])]
        for mapping, key, bad_value in cases:
            good_value = mapping[key]
            mapping[key] = bad_value
            with self.subTest(value=bad_value), self.assertRaises(native.WindowGroupError):
                self.capture()
            mapping[key] = good_value

    def test_failed_native_handle_and_rectangle_rejected(self):
        for function in (self.api.IsWindow, self.api.GetWindowThreadProcessId,
                         self.api.GetWindowRect, self.api.GetDesktopWindow):
            with self.subTest(function=function):
                old_side_effect, old_return = function.side_effect, function.return_value
                function.side_effect, function.return_value = None, 0
                with self.assertRaises(native.WindowGroupError):
                    self.capture()
                function.side_effect, function.return_value = old_side_effect, old_return

    def test_invalid_native_size_rejected(self):
        for size in ((0, 10), (10, 0), (-1, 10)):
            self.api.rects[self.api.handles[0]] = (0, 0, *size)
            with self.subTest(size=size), self.assertRaises(native.WindowGroupError):
                self.capture()

    def test_begin_failure_never_defers_or_ends(self):
        group = self.capture()
        self.api.BeginDeferWindowPos.return_value = 0
        with self.assertRaises(native.WindowGroupError):
            group.move(2, 3)
        self.api.DeferWindowPos.assert_not_called()
        self.api.EndDeferWindowPos.assert_not_called()
        self.assertEqual(group.last_delta, (0, 0))
        self.assertFalse(group.valid)

    def test_defer_failure_never_ends_invalid_batch(self):
        group = self.capture()
        self.api.DeferWindowPos.side_effect = [0x100000888, 0]
        with self.assertRaises(native.WindowGroupError):
            group.move(2, 3)
        self.api.EndDeferWindowPos.assert_not_called()
        self.assertEqual(group.last_delta, (0, 0))
        self.assertFalse(group.valid)

    def test_end_failure_does_not_publish_the_new_delta(self):
        group = self.capture()
        self.api.EndDeferWindowPos.side_effect, self.api.EndDeferWindowPos.return_value = None, 0
        with self.assertRaises(native.WindowGroupError):
            group.move(2, 3)
        self.assertEqual(group.last_delta, (0, 0))
        self.assertFalse(group.valid)

    def test_bad_integer_or_coordinate_overflow_rejected_before_begin(self):
        for delta in ((True, 1), (1, False), (1.5, 0), ('1', 0), (2**31, 0), (0, -(2**31)-1), (2**31-1, 0)):
            group = self.capture()
            with self.subTest(delta=delta), self.assertRaises(native.WindowGroupError):
                group.move(*delta)
            self.assertEqual(group.last_delta, (0, 0))
            self.api.BeginDeferWindowPos.assert_not_called()

    def test_destroyed_and_replaced_widgets_cannot_be_moved(self):
        group = self.capture()
        self.widgets[0].exists = False
        self.assertFalse(group.valid)
        self.assertFalse(group.matches_sizes())
        self.assertFalse(group.is_current())
        with self.assertRaises(native.WindowGroupError):
            group.move(5, 5)
        self.api.BeginDeferWindowPos.assert_not_called()
        self.widgets[0].exists = True
        group = self.capture()
        self.widgets[0].native_id = 200
        with self.assertRaises(native.WindowGroupError):
            group.move(5, 5)

    def test_process_change_after_capture_is_rejected_before_begin(self):
        group = self.capture()
        self.api.pids[self.api.handles[0]] = os.getpid()+1
        self.assertFalse(group.valid)
        with self.assertRaises(native.WindowGroupError):
            group.move(5, 5)
        self.api.BeginDeferWindowPos.assert_not_called()

    def test_size_and_external_position_changes_are_detected(self):
        group = self.capture()
        self.api.rects[self.api.handles[0]] = (81, 140, 760, 360)
        self.assertFalse(group.is_current())
        self.assertTrue(group.matches_sizes())
        self.api.rects[self.api.handles[0]] = (80, 140, 761, 360)
        self.assertFalse(group.is_current())
        self.assertFalse(group.matches_sizes())

    def test_unexpected_api_error_is_wrapped_and_group_cannot_be_reused(self):
        group = self.capture()
        self.api.BeginDeferWindowPos.side_effect = OSError('fixture')
        with self.assertRaises(native.WindowGroupError):
            group.move(1, 1)
        self.assertFalse(group.valid)
        self.api.BeginDeferWindowPos.reset_mock()
        with self.assertRaises(native.WindowGroupError):
            group.move(2, 2)
        self.api.BeginDeferWindowPos.assert_not_called()


@unittest.skipUnless(sys.platform == 'win32', 'Invisible real HWND test requires Windows/Tk')
class RealNativeWindowGroupTests(unittest.TestCase):
    def test_real_group_moves_negative_coordinates_without_text_opacity_or_focus_changes(self):
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        windows = [root]
        try:
            for index in range(2):
                window = root if index == 0 else tk.Toplevel(root)
                if index:
                    windows.append(window)
                window.withdraw()
                window.overrideredirect(True)
                window.attributes('-alpha', 0.0)
                window.attributes('-disabled', True)
                window.geometry(f'320x{120 if index == 0 else 30}+60+{100-index*30}')
                label = tk.Label(window, text=f'Unchanged text {index}')
                label.pack(fill='both', expand=True)
                window.deiconify()
            root.update()
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            foreground = user32.GetForegroundWindow()
            labels = [window.winfo_children()[0] for window in windows]
            texts = [label.cget('text') for label in labels]
            offsets = [(label.winfo_rootx()-root.winfo_x(), label.winfo_rooty()-root.winfo_y()) for label in labels]
            group = native.NativeWindowGroup.capture(windows)
            for dx, dy in ((-180, -240), (15, -150), (-300, 20), (40, 60)):
                group.move(dx, dy)
                # No update() is needed for the WM_WINDOWPOS notifications.
                for member in group.members:
                    self.assertEqual((member.widget.winfo_x(), member.widget.winfo_y()), (member.x+dx, member.y+dy))
                self.assertTrue(group.is_current())
                root.update()
                self.assertEqual([(label.winfo_rootx()-root.winfo_x(), label.winfo_rooty()-root.winfo_y()) for label in labels], offsets)
                self.assertEqual([label.cget('text') for label in labels], texts)
                self.assertEqual([float(window.attributes('-alpha')) for window in windows], [0.0, 0.0])
                self.assertEqual(user32.GetForegroundWindow(), foreground)
            root.geometry('321x120+100+160')
            root.update()
            self.assertFalse(group.matches_sizes())
            self.assertFalse(group.is_current())
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
