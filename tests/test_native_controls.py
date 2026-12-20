"""Native rounded widgets: withdrawn Tk only, no server or user preferences."""
from pathlib import Path
import sys
import tkinter as tk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_overlay_theme import ThemeBindings, ThemeValue
from scriptneko.desktop.controls import RoundedButton, RoundedPanel


class NativeControlsTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f'Native Tk unavailable: {error}')
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_button_api_theme_and_disabled_invocation(self):
        calls = []
        bindings = ThemeBindings()
        button = bindings.widget(RoundedButton, self.root, text='Zapisz',
            command=lambda: calls.append('save'), bg=ThemeValue('button', '#24283e'),
            fg=ThemeValue('text', '#fafaff'), activebackground='#393253', width=4)
        button.pack()
        button.invoke()
        self.assertEqual(calls, ['save'])
        self.assertIsInstance(button.cget('bg'), ThemeValue)
        bindings.apply({'button': '#334455', 'text': '#ddeeff'})
        self.assertEqual(button.cget('background'), '#334455')
        self.assertEqual(button.itemcget(button._surface, 'fill'), '#334455')
        self.assertEqual(button.itemcget(button._label, 'fill'), '#ddeeff')
        button.configure(state='disabled')
        self.assertEqual(button.invoke(), '')
        self.assertEqual(calls, ['save'])
        button.config({'state': 'normal', 'text': 'Gotowe'})
        self.assertEqual(button['text'], 'Gotowe')
        self.assertEqual(button.configure('text')[-1], 'Gotowe')
        self.assertEqual(len(button.find_all()), 2)

    def test_variable_sizing_switching_and_trace_cleanup(self):
        variable = tk.StringVar(self.root, 'Krótko')
        button = RoundedButton(self.root, textvariable=variable)
        small = button.winfo_reqwidth()
        variable.set('Znacznie dłuższa nazwa przycisku')
        self.root.update_idletasks()
        self.assertGreater(button.winfo_reqwidth(), small)
        self.assertEqual(button.itemcget(button._label, 'text'), variable.get())
        self.assertEqual(len(variable.trace_info()), 1)
        other = tk.StringVar(self.root, 'Inne')
        button.configure(textvariable=other)
        self.assertEqual(variable.trace_info(), [])
        self.assertEqual(len(other.trace_info()), 1)
        button.destroy()
        self.assertEqual(other.trace_info(), [])
        other.set('Zmiana po usunięciu jest bezpieczna')
        self.root.update_idletasks()

    def test_keyboard_hover_focus_repaint_without_item_accumulation(self):
        calls = []
        button = RoundedButton(self.root, text='Akcja', command=lambda: calls.append(1),
                               bg='#24283e', activebackground='#443366', focuscolor='#bb88ff')
        button._enter()
        self.root.update_idletasks()
        self.assertEqual(button.itemcget(button._surface, 'fill'), '#443366')
        button._focus_in()
        self.root.update_idletasks()
        self.assertEqual(button.itemcget(button._surface, 'outline'), '#bb88ff')
        button._key_press()
        button._key_release()
        button._return()
        self.assertEqual(calls, [1, 1])
        button.configure(state='disabled')
        button._key_press()
        button._key_release()
        button._return()
        self.assertEqual(calls, [1, 1])
        for _ in range(5):
            button._draw()
        self.assertEqual(len(button.find_all()), 2)

    def test_copy_icon_uses_visible_vector_strokes_through_hover_disable_and_theme(self):
        # Inspect the real Canvas items, not just the Button-compatible options:
        # a near-black text glyph is not a hidden item on a colour-keyed window.
        key = '#010001'
        self.root.configure(bg=key)
        bindings = ThemeBindings()
        button = bindings.widget(RoundedButton, self.root, icon='copy', text='',
            bg=key, outline=key,
            fg=ThemeValue('copy-background', '#e7e9f5'),
            disabledforeground=ThemeValue('copy-background', '#e7e9f5'),
            activeforeground=ThemeValue('copy-icon', '#30374d'),
            activebackground=ThemeValue('copy-background', '#e7e9f5'),
            activeoutline=ThemeValue('copy-background', '#e7e9f5'))
        self.assertEqual(len(button._icon_items), 2)
        self.assertEqual(button.itemcget(button._label, 'state'), 'hidden')
        self.assertEqual(button.itemcget(button._label, 'text'), '')
        for item in button._icon_items:
            self.assertEqual(button.type(item), 'line')
            self.assertEqual(button.itemcget(item, 'state'), 'normal')
            self.assertEqual(button.itemcget(item, 'fill'), '#e7e9f5')
        self.assertEqual(button.itemcget(button._surface, 'fill'), key)
        self.assertEqual(tk.Canvas.cget(button, 'background'), key)

        button._enter()
        self.root.update_idletasks()
        self.assertEqual(button.itemcget(button._surface, 'fill'), '#e7e9f5')
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#30374d')
        button._leave()
        self.root.update_idletasks()
        self.assertEqual(button.itemcget(button._surface, 'fill'), key)
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#e7e9f5')

        button._enter()
        button.configure(state='disabled')
        self.root.update_idletasks()
        self.assertEqual(button.itemcget(button._surface, 'fill'), key)
        self.assertEqual(tk.Canvas.cget(button, 'cursor'), 'arrow')
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#e7e9f5')
            self.assertEqual(button.itemcget(item, 'state'), 'normal')

        bindings.apply({'copy-background': '#f4f5ff', 'copy-icon': '#242a40'})
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#f4f5ff')
        button.configure(state='normal')
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#242a40')
        self.assertEqual(button.itemcget(button._surface, 'fill'), '#f4f5ff')
        button._leave()
        self.root.update_idletasks()
        for item in button._icon_items:
            self.assertEqual(button.itemcget(item, 'fill'), '#f4f5ff')
        self.assertEqual(button.itemcget(button._surface, 'fill'), key)
        self.assertEqual(button.itemcget(button._label, 'state'), 'hidden')
        self.assertEqual(tk.Canvas.cget(button, 'background'), key)

    def test_copy_icon_can_be_removed_and_restored_without_stale_or_accumulated_items(self):
        button = RoundedButton(self.root, text='Kopiuj')
        self.assertEqual(button._icon_items, ())
        self.assertEqual(len(button.find_all()), 2)
        button.configure(icon='copy', text='')
        icon_items = button._icon_items
        all_items = button.find_all()
        self.assertEqual(len(all_items), 4)
        for _ in range(8):
            button.configure(icon='', text='Kopiuj')
            self.assertEqual(button.itemcget(button._label, 'state'), 'normal')
            self.assertEqual(button.itemcget(button._label, 'text'), 'Kopiuj')
            for item in icon_items:
                self.assertEqual(button.itemcget(item, 'state'), 'hidden')
            button.configure(icon='copy', text='')
            button._draw()
            self.assertEqual(button._icon_items, icon_items)
            self.assertEqual(button.find_all(), all_items)
            self.assertEqual(button.itemcget(button._label, 'state'), 'hidden')
            self.assertEqual(button.itemcget(button._label, 'text'), '')
            for item in icon_items:
                self.assertEqual(button.itemcget(item, 'state'), 'normal')

    def test_panel_tracks_content_height_and_theme_surface(self):
        bindings = ThemeBindings()
        panel = bindings.widget(RoundedPanel, self.root, bg='#101020',
            fill=ThemeValue('settings', '#222233'), outline=ThemeValue('border', '#444466'),
            padding=12, radius=14)
        panel.pack(fill='x')
        label = tk.Label(panel.content, text='Sekcja ustawień')
        label.pack()
        self.root.update_idletasks()
        self.assertGreaterEqual(panel.winfo_reqheight(), label.winfo_reqheight() + 24)
        original_height = panel.winfo_reqheight()
        tk.Label(panel.content, text='Kolejny wiersz').pack()
        # A withdrawn window emits no Configure event. Queue the same handler
        # explicitly instead of ever mapping a native window in this test.
        panel._queue_layout()
        self.root.update_idletasks()
        self.assertGreater(panel.winfo_reqheight(), original_height)
        bindings.apply({'settings': '#334455', 'border': '#778899'})
        self.root.update_idletasks()
        self.assertEqual(panel.cget('fill'), '#334455')
        self.assertEqual(panel.content.cget('bg'), '#334455')
        self.assertEqual(panel.itemcget(panel._surface, 'outline'), '#778899')
        self.assertEqual(len(panel.find_all()), 2)

    def test_global_root_timer_cancellation_preserves_command_ownership(self):
        # NativeOverlay cancels interpreter jobs from the root before tearing
        # down its windows. Commands must belong to that same root, otherwise
        # tkinter would later try to delete stale child-owned registrations.
        panel = RoundedPanel(self.root)
        button = RoundedButton(panel.content, text='Akcja')
        button.pack()
        button._queue_draw()
        panel._queue_layout()
        self.assertTrue(self.root.tk.call('after', 'info'))
        for timer in self.root.tk.call('after', 'info'):
            self.root.after_cancel(timer)
        panel.destroy()
        self.assertFalse(self.root.tk.call('after', 'info'))


if __name__ == '__main__':
    unittest.main()
