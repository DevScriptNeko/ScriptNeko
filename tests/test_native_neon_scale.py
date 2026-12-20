"""Real Tk control checks use a withdrawn window and no native overlay."""
from pathlib import Path
import sys
import tkinter as tk
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scriptneko.desktop.neon_scale import NeonScale
from native_overlay_theme import ThemeBindings, ThemeValue


class NeonScaleTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk unavailable: {exc}')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.variable = tk.IntVar(self.root, value=16)
        self.calls = []
        self.scale = NeonScale(self.root, from_=10, to=24, variable=self.variable,
                               command=self.calls.append)

    def test_variable_range_change_and_trace_cleanup(self):
        self.assertEqual(self.scale.get(), 16)
        self.variable.set(50)
        self.assertEqual(self.variable.get(), 24)
        self.assertEqual(self.calls, [])
        self.scale.configure(from_=0, to=100)
        self.scale.set(75.4)
        self.assertEqual(self.variable.get(), 75)
        self.assertEqual(self.calls, ['75'])
        self.scale.set(75)
        self.assertEqual(self.calls, ['75'])
        new_variable = tk.IntVar(self.root, value=40)
        self.scale.config(variable=new_variable)
        self.assertFalse(self.variable.trace_info())
        self.assertTrue(new_variable.trace_info())
        new_variable.set(45)
        # The overlay shuts down by cancelling root jobs before children.
        # A cancelled draw must not leave a child-owned Tcl command behind.
        pending = self.scale._redraw_id
        self.assertIsNotNone(pending)
        self.root.after_cancel(pending)
        self.scale.destroy()
        self.assertFalse(new_variable.trace_info())
        new_variable.set(77)

    def test_pointer_drag_and_disabled_keyboard(self):
        left, right, _y, _radius = self.scale._geometry()
        self.scale._press(SimpleNamespace(x=left))
        self.assertEqual(self.scale.get(), 10)
        self.scale._motion(SimpleNamespace(x=right + 100))
        self.assertEqual(self.scale.get(), 24)
        self.scale._release(SimpleNamespace(x=(left + right) / 2))
        self.assertEqual(self.scale.get(), 17)
        self.scale._step(-1)
        self.assertEqual(self.scale.get(), 16)
        self.scale._endpoint('to')
        self.assertEqual(self.scale.get(), 24)
        self.scale.configure(state=tk.DISABLED)
        self.scale._endpoint('from_')
        self.scale._press(SimpleNamespace(x=left))
        self.assertEqual(self.scale.get(), 24)
        self.scale.configure(state=tk.NORMAL)
        self.scale._endpoint('from_')
        self.assertEqual(self.scale.get(), 10)

    def test_theme_changes_recolor_in_place_without_value_change(self):
        bindings = ThemeBindings()
        bindings.track(self.scale, dict(bg=ThemeValue('settings', '#25263d'),
                                       fg=ThemeValue('text', '#ffffff'),
                                       troughcolor=ThemeValue('trough', '#3b3e57'),
                                       activebackground=ThemeValue('speaker', '#aa85ff')))
        bindings.apply(dict(settings='#121522', text='#fafafa',
                            trough='#444455', speaker='#bb77ff'))
        self.assertEqual(self.scale.get(), 16)
        self.assertEqual(self.scale.cget('background'), '#121522')
        self.assertEqual(self.scale.itemcget(self.scale._thumb, 'fill'), '#fafafa')
        self.assertEqual(self.scale.itemcget(self.scale._thumb, 'outline'), '#bb77ff')
        self.assertEqual(self.scale.itemcget(self.scale._track, 'fill'), '#444455')
        self.assertEqual(self.scale.winfo_reqwidth(), 100)
        self.assertEqual(self.scale.winfo_reqheight(), 30)
        self.scale._focus_in()
        self.scale._draw()
        self.assertEqual(self.scale.itemcget(self.scale._focus_ring, 'state'), tk.NORMAL)
        self.scale._focus_out()
        self.scale._draw()
        self.assertEqual(self.scale.itemcget(self.scale._focus_ring, 'state'), tk.HIDDEN)
        self.assertEqual(self.calls, [])

    def test_degenerate_reversed_and_invalid_range(self):
        self.scale.configure(from_=24, to=10)
        self.scale._endpoint('from_')
        self.scale._step(1)
        self.assertEqual(self.scale.get(), 23)
        self.scale.configure(from_=5, to=5)
        self.scale.set(100)
        self.assertEqual(self.scale.get(), 5)
        self.scale._draw()
        with self.assertRaises(tk.TclError):
            self.scale.configure(to=float('inf'))
        self.assertEqual(self.scale.cget('to'), 5)


if __name__ == '__main__':
    unittest.main()
