"""Small theme-aware native slider, drawn without platform Scale chrome."""
from __future__ import annotations

import math
import tkinter as tk


class NeonScale(tk.Canvas):
    """Horizontal integer Scale with a slim track and a ringed white thumb.

    The Scale options used by the overlay keep their familiar semantics, so
    ThemeBindings can recolor an existing control without replacing its variable.
    ``width`` is the control thickness, not the Canvas width. Programmatic
    variable writes update the drawing without invoking the settings callback.
    """

    _defaults = {
        'from_': 0, 'to': 100, 'orient': tk.HORIZONTAL, 'variable': None,
        'command': None, 'showvalue': False, 'bg': '#25263d', 'fg': '#ffffff',
        'troughcolor': '#3b3e57', 'activebackground': '#aa85ff',
        'highlightthickness': 0, 'bd': 0, 'width': 12, 'sliderlength': 18,
        'state': tk.NORMAL, 'length': 100, 'resolution': 1,
    }
    _aliases = {'from': 'from_', 'background': 'bg', 'foreground': 'fg',
                'borderwidth': 'bd'}

    def __init__(self, master=None, cnf=None, **kwargs):
        options = dict(cnf or {})
        options.update(kwargs)
        self._scale_options = dict(self._defaults)
        self._variable_name = self._variable_trace = None
        self._owned_variable = None
        self._redraw_id = None
        self._normalizing = False
        self._focused = self._dragging = False
        self._ready = False
        canvas_options = {}
        for key, value in options.items():
            key = self._aliases.get(key, key)
            if key in self._scale_options:
                self._scale_options[key] = value
            else:
                canvas_options[key] = value
        self._validate(self._scale_options)
        canvas_options.update(bg=self._scale_options['bg'], bd=0,
                              highlightthickness=0, height=30, width=100)
        canvas_options.setdefault('takefocus', 1)
        canvas_options.setdefault('cursor', 'hand2')
        super().__init__(master, **canvas_options)
        self._track = self.create_line(0, 0, 1, 0, width=5, capstyle=tk.ROUND)
        self._fill = self.create_line(0, 0, 1, 0, width=5, capstyle=tk.ROUND)
        self._focus_ring = self.create_oval(0, 0, 1, 1, width=1, dash=(2, 2))
        self._thumb = self.create_oval(0, 0, 1, 1, width=2)
        self._ready = True
        self._set_variable(self._scale_options['variable'])
        self._resize_request()
        for event, handler in (
            ('<Configure>', self._queue_draw),
            ('<FocusIn>', self._focus_in), ('<FocusOut>', self._focus_out),
            ('<ButtonPress-1>', self._press), ('<B1-Motion>', self._motion),
            ('<ButtonRelease-1>', self._release),
            ('<KeyPress-Left>', lambda e: self._step(-1)),
            ('<KeyPress-Down>', lambda e: self._step(-1)),
            ('<KeyPress-Right>', lambda e: self._step(1)),
            ('<KeyPress-Up>', lambda e: self._step(1)),
            ('<KeyPress-Home>', lambda e: self._endpoint('from_')),
            ('<KeyPress-End>', lambda e: self._endpoint('to')),
            ('<Destroy>', self._on_destroy),
        ):
            self.bind(event, handler, add='+')
        self._draw()

    @staticmethod
    def _validate(options):
        if str(options['orient']) != tk.HORIZONTAL:
            raise tk.TclError('NeonScale supports horizontal orientation only')
        if str(options['state']) not in (tk.NORMAL, tk.ACTIVE, tk.DISABLED):
            raise tk.TclError('state must be normal, active, or disabled')
        try:
            numbers = [float(options[key]) for key in
                       ('from_', 'to', 'width', 'sliderlength', 'length')]
            if not all(math.isfinite(value) for value in numbers):
                raise ValueError
        except (TypeError, ValueError, OverflowError) as exc:
            raise tk.TclError('NeonScale options must be finite numbers') from exc

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, str):
            key = self._aliases.get(cnf, cnf)
            if key in self._scale_options:
                return (key, key, key.title(), self._defaults[key], self.cget(key))
            return super().configure(cnf)
        options = dict(cnf or {})
        options.update(kwargs)
        if not options:
            result = super().configure()
            result.update({key: (key, key, key.title(), self._defaults[key], value)
                           for key, value in self._scale_options.items()})
            return result
        updated = dict(self._scale_options)
        canvas_options = {}
        for key, value in options.items():
            key = self._aliases.get(key, key)
            if key in updated:
                updated[key] = value
            else:
                canvas_options[key] = value
        self._validate(updated)
        variable_changed = updated['variable'] is not self._scale_options['variable']
        self._scale_options = updated
        canvas_options['bg'] = updated['bg']
        super().configure(**canvas_options)
        if self._ready:
            if variable_changed:
                self._set_variable(updated['variable'])
            self._normalize_variable()
            self._resize_request()
            self._draw()

    config = configure

    def cget(self, key):
        key = self._aliases.get(key, key)
        if key in self._scale_options:
            return self._scale_options[key]
        return super().cget(key)

    def _detach_variable(self):
        if self._variable_name and self._variable_trace:
            try:
                self.tk.call('trace', 'remove', 'variable', self._variable_name,
                             'write', self._variable_trace)
                self.deletecommand(self._variable_trace)
            except tk.TclError:
                pass
        self._variable_name = self._variable_trace = None

    def _set_variable(self, variable):
        self._detach_variable()
        if variable is None or variable == '':
            self._owned_variable = tk.IntVar(self, value=int(float(self._scale_options['from_'])))
            variable = self._owned_variable
        self._scale_options['variable'] = variable
        self._variable_name = str(variable)
        self._variable_trace = self.register(self._variable_changed)
        self.tk.call('trace', 'add', 'variable', self._variable_name,
                     'write', self._variable_trace)
        self._normalize_variable()

    def _clamp(self, value):
        start, end = (int(float(self._scale_options[key])) for key in ('from_', 'to'))
        try:
            value = float(value)
            if not math.isfinite(value):
                raise ValueError
            value = round(value)
        except (TypeError, ValueError, OverflowError):
            value = start
        return min(max(value, min(start, end)), max(start, end))

    def _normalize_variable(self):
        if self._normalizing or not self._variable_name:
            return
        try:
            raw = self.getvar(self._variable_name)
        except tk.TclError:
            raw = self._scale_options['from_']
        value = self._clamp(raw)
        if str(raw) != str(value):
            self._normalizing = True
            try:
                self.setvar(self._variable_name, value)
            finally:
                self._normalizing = False

    def _variable_changed(self, *_args):
        self._normalize_variable()
        self._queue_draw()

    def get(self):
        try:
            return self._clamp(self.getvar(self._variable_name))
        except tk.TclError:
            return self._clamp(self._scale_options['from_'])

    def set(self, value):
        value = self._clamp(value)
        if value == self.get():
            return
        self.setvar(self._variable_name, value)
        command = self._scale_options['command']
        if callable(command):
            command(str(value))
        elif command:
            self.tk.call(command, str(value))

    def _resize_request(self):
        height = max(28, int(float(self._scale_options['width'])) + 16,
                     int(float(self._scale_options['sliderlength'])) + 12)
        super().configure(width=max(30, int(float(self._scale_options['length']))), height=height)

    def _geometry(self):
        width = max(self.winfo_width(), self.winfo_reqwidth()) if self.winfo_width() <= 1 else self.winfo_width()
        height = self.winfo_height() if self.winfo_height() > 1 else self.winfo_reqheight()
        radius = min(8.0, max(5.0, float(self._scale_options['sliderlength']) / 2 - 1))
        inset = radius + 5
        return inset, max(inset, width - inset), height / 2, radius

    def _draw(self):
        # A theme update can draw immediately while a variable/geometry update
        # has already queued an idle draw. Keep one owned callback to cancel.
        if self._redraw_id is not None:
            self._root().after_cancel(self._redraw_id)
            self._redraw_id = None
        if not self._ready or not self.winfo_exists():
            return
        left, right, y, radius = self._geometry()
        start, end = (float(self._scale_options[key]) for key in ('from_', 'to'))
        fraction = (self.get() - start) / (end - start) if end != start else 0
        x = left + min(1, max(0, fraction)) * (right - left)
        disabled = str(self._scale_options['state']) == tk.DISABLED
        accent = self._scale_options['troughcolor'] if disabled else self._scale_options['activebackground']
        self.coords(self._track, left, y, right, y)
        self.itemconfigure(self._track, fill=self._scale_options['troughcolor'])
        self.coords(self._fill, left, y, x, y)
        self.itemconfigure(self._fill, fill=accent)
        self.coords(self._thumb, x-radius, y-radius, x+radius, y+radius)
        self.itemconfigure(self._thumb, fill=self._scale_options['fg'], outline=accent)
        self.coords(self._focus_ring, x-radius-4, y-radius-4, x+radius+4, y+radius+4)
        self.itemconfigure(self._focus_ring, outline=accent,
                           state=tk.NORMAL if self._focused and not disabled else tk.HIDDEN)

    def _queue_draw(self, _event=None):
        if self._ready and self._redraw_id is None:
            # The overlay cancels root jobs before destroying its widgets.
            # Register through the same owner so Tk does not later attempt to
            # delete a child command which the root already removed.
            self._redraw_id = self._root().after_idle(self._flush_draw)

    def _flush_draw(self):
        self._redraw_id = None
        self._draw()

    def _focus_in(self, _event=None):
        self._focused = True
        self._queue_draw()

    def _focus_out(self, _event=None):
        self._focused = False
        self._queue_draw()

    def _pointer(self, event):
        left, right, _y, _radius = self._geometry()
        start, end = (float(self._scale_options[key]) for key in ('from_', 'to'))
        fraction = min(1, max(0, (event.x - left) / max(1, right - left)))
        self.set(start + fraction * (end - start))

    def _press(self, event):
        if str(self._scale_options['state']) != tk.DISABLED:
            self.focus_set()
            self._dragging = True
            self._pointer(event)
        return 'break'

    def _motion(self, event):
        if self._dragging and str(self._scale_options['state']) != tk.DISABLED:
            self._pointer(event)
        return 'break'

    def _release(self, event):
        self._motion(event)
        self._dragging = False
        return 'break'

    def _step(self, direction):
        if str(self._scale_options['state']) != tk.DISABLED:
            ascending = float(self._scale_options['to']) >= float(self._scale_options['from_'])
            self.set(self.get() + direction * (1 if ascending else -1))
        return 'break'

    def _endpoint(self, key):
        if str(self._scale_options['state']) != tk.DISABLED:
            self.set(self._scale_options[key])
        return 'break'

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        self._ready = False
        self._dragging = False
        if self._redraw_id is not None:
            try:
                self._root().after_cancel(self._redraw_id)
            except tk.TclError:
                pass
            self._redraw_id = None
        self._detach_variable()
