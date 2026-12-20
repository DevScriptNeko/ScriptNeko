"""Small native Tk controls with rounded surfaces and no browser dependency.

The public options remain compatible with the Button/ThemeBindings interface.
Canvas items are updated in place; repainting happens only after input, theme,
text or geometry changes, never from a polling animation.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont


def _rounded_points(width, height, radius, inset=1):
    left = top = float(inset)
    right, bottom = max(left, width - inset), max(top, height - inset)
    radius = max(0, min(float(radius), (right - left) / 2, (bottom - top) / 2))
    return (left + radius, top, right - radius, top, right, top,
            right, top + radius, right, bottom - radius, right, bottom,
            right - radius, bottom, left + radius, bottom, left, bottom,
            left, bottom - radius, left, top + radius, left, top)


class RoundedButton(tk.Canvas):
    """A canvas-drawn Button with familiar configure/cget/invoke semantics.

    ``bg`` is the button fill; its corner pixels use its parent's background.
    ``width``/``height`` are minimum text characters/lines, as with tk.Button.
    ``outline``, ``activeoutline``, ``focuscolor`` and ``radius`` are optional
    visual extensions. Existing ThemeValue strings are retained unchanged.
    """
    _defaults = {
        'text': '', 'textvariable': '', 'command': None,
        'fg': '#edf0ff', 'bg': '#272c43', 'activeforeground': '#ffffff',
        'activebackground': '#383455', 'disabledforeground': '#7c829b',
        'font': 'TkDefaultFont', 'width': 0, 'height': 0,
        'padx': 12, 'pady': 6, 'state': tk.NORMAL, 'cursor': 'hand2',
        'relief': tk.FLAT, 'bd': 0, 'highlightthickness': 0,
        'highlightbackground': '#3a405b', 'highlightcolor': '#aa8aff',
        'outline': '#3a405b', 'activeoutline': '', 'focuscolor': '',
        'radius': 9, 'anchor': tk.CENTER, 'justify': tk.CENTER,
        'icon': '', 'wrap': False,
        'underline': -1, 'overrelief': tk.FLAT, 'default': tk.NORMAL,
    }
    _aliases = {'background': 'bg', 'foreground': 'fg', 'borderwidth': 'bd'}

    def __init__(self, master=None, cnf=None, **kwargs):
        options = dict(cnf or {})
        options.update(kwargs)
        self._button_options = dict(self._defaults)
        self._hovered = self._pressed = self._focused = False
        self._redraw_id = None
        self._variable_name = self._variable_trace = None
        self._measure_font = None
        self._ready = False
        canvas_options = {}
        for key, value in options.items():
            key = self._aliases.get(key, key)
            if key in self._button_options:
                self._button_options[key] = value
            else:
                canvas_options[key] = value
        canvas_options.setdefault('takefocus', 1)
        self._takefocus_option = canvas_options['takefocus']
        canvas_options.update(highlightthickness=0, bd=0, relief=tk.FLAT,
                              width=1, height=1)
        super().__init__(master, **canvas_options)
        # Overlay shutdown cancels all interpreter jobs through the root. Keep
        # their Tcl command ownership there too, rather than leaving stale
        # child command registrations after a global root.after_cancel().
        self._scheduler = self._root()
        self._surface = self.create_polygon(0, 0, 1, 0, 1, 1, smooth=True,
                                            splinesteps=24, width=1)
        self._label = self.create_text(0, 0, anchor=tk.CENTER)
        self._icon_items = ()
        self._ready = True
        for event, handler in (
            ('<Configure>', self._queue_draw), ('<Enter>', self._enter),
            ('<Leave>', self._leave), ('<ButtonPress-1>', self._press),
            ('<ButtonRelease-1>', self._release), ('<FocusIn>', self._focus_in),
            ('<FocusOut>', self._focus_out), ('<KeyPress-space>', self._key_press),
            ('<KeyRelease-space>', self._key_release),
            ('<KeyPress-Return>', self._return), ('<Destroy>', self._on_destroy),
        ):
            self.bind(event, handler, add='+')
        self._set_variable(self._button_options['textvariable'])
        self._resize_request()
        self._draw()

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, str):
            key = self._aliases.get(cnf, cnf)
            if key in self._button_options:
                return (key, key, key.title(), self._defaults[key], self.cget(key))
            return super().configure(cnf)
        options = dict(cnf or {})
        options.update(kwargs)
        if not options:
            result = super().configure()
            result.update({key: (key, key, key.title(), self._defaults[key], value)
                           for key, value in self._button_options.items()})
            return result
        canvas_options = {}
        for key, value in options.items():
            key = self._aliases.get(key, key)
            if key in self._button_options:
                if key == 'state' and str(value) not in (tk.NORMAL, tk.ACTIVE, tk.DISABLED):
                    raise tk.TclError(f'bad state "{value}": must be active, disabled, or normal')
                self._button_options[key] = value
                if key == 'textvariable' and self._ready:
                    self._set_variable(value)
            else:
                canvas_options[key] = value
                if key == 'takefocus':
                    self._takefocus_option = value
        if canvas_options:
            super().configure(**canvas_options)
        if self._ready:
            if self._disabled():
                self._pressed = False
            self._resize_request()
            self._draw()

    config = configure

    def cget(self, key):
        key = self._aliases.get(key, key)
        if key in self._button_options:
            return self._button_options[key]
        return super().cget(key)

    def invoke(self):
        if self._disabled():
            return ''
        command = self._button_options['command']
        if callable(command):
            return command()
        if command:
            return self.tk.call('eval', command)
        return ''

    __getitem__ = cget

    def _disabled(self):
        return str(self._button_options['state']) == tk.DISABLED

    def _set_variable(self, variable):
        if self._variable_name and self._variable_trace:
            try:
                self.tk.call('trace', 'remove', 'variable', self._variable_name,
                             'write', self._variable_trace)
            except tk.TclError:
                pass
            self.deletecommand(self._variable_trace)
        self._variable_name = self._variable_trace = None
        if variable:
            self._variable_name = str(variable)
            if not self.tk.call('info', 'exists', self._variable_name):
                self.tk.globalsetvar(self._variable_name, self._button_options['text'])
            self._variable_trace = self._register(self._variable_changed)
            self.tk.call('trace', 'add', 'variable', self._variable_name,
                         'write', self._variable_trace)

    def _variable_changed(self, *_):
        if self._ready:
            self._resize_request()
            self._queue_draw()

    def _text(self):
        if self._variable_name:
            try:
                return str(self.tk.globalgetvar(self._variable_name))
            except tk.TclError:
                pass
        return str(self._button_options['text'])

    def _resize_request(self):
        options = self._button_options
        self._measure_font = tkfont.Font(root=self, font=options['font'])
        lines = self._text().split('\n')
        width = max((self._measure_font.measure(line) for line in lines), default=0)
        width = max(width, self._measure_font.measure('0') * float(options['width'] or 0))
        height = self._measure_font.metrics('linespace') * max(len(lines), float(options['height'] or 0))
        super().configure(width=max(1, round(width + self._pixels(options['padx']) * 2 + 2)),
                          height=max(1, round(height + self._pixels(options['pady']) * 2 + 2)))

    def _pixels(self, value):
        return self.winfo_pixels(value) if isinstance(value, str) else float(value)

    def _queue_draw(self, _event=None):
        if self._ready and self._redraw_id is None:
            self._redraw_id = self._scheduler.after_idle(self._draw)

    def _draw(self):
        if not self._ready:
            return
        if self._redraw_id is not None:
            self._scheduler.after_cancel(self._redraw_id)
            self._redraw_id = None
        options = self._button_options
        try:
            outside = self.master.cget('bg')
        except tk.TclError:
            outside = options['bg']
        super().configure(bg=outside, cursor='arrow' if self._disabled() else options['cursor'],
                          takefocus=0 if self._disabled() else self._takefocus_option)
        width = max(self.winfo_width(), int(float(super().cget('width')))) if self.winfo_width() <= 1 else self.winfo_width()
        height = max(self.winfo_height(), int(float(super().cget('height')))) if self.winfo_height() <= 1 else self.winfo_height()
        active = not self._disabled() and (self._hovered or self._pressed or str(options['state']) == tk.ACTIVE)
        fill = options['activebackground'] if active else options['bg']
        foreground = (options['disabledforeground'] if self._disabled() else
                      options['activeforeground'] if active else options['fg'])
        outline = (options['focuscolor'] or options['highlightcolor']) if self._focused and not self._disabled() else (
            options['activeoutline'] or options['outline'] if active else options['outline'])
        self.coords(self._surface, *_rounded_points(width, height, options['radius']))
        self.itemconfigure(self._surface, fill=fill, outline=outline,
                           width=2 if self._focused and not self._disabled() else 1)
        self.coords(self._label, width / 2, height / 2 + (1 if self._pressed else 0))
        self.itemconfigure(self._label, text=self._text(), fill=foreground,
                           font=options['font'], justify=options['justify'])
        if options['wrap']:
            # Keep the natural width for the parent's row/column decision.
            # Tk wraps translated text using the actual font and available pixels.
            self.itemconfigure(self._label, width=max(1, width - 2 * self._pixels(options['padx']) - 2))
            _, top, _, bottom = self.bbox(self._label)
            needed = round(bottom - top + 2 * self._pixels(options['pady']) + 2)
            if needed != self.winfo_reqheight():
                super().configure(height=needed)
        if options['icon'] == 'copy':
            # Vector strokes never pass through a font fallback/ClearType
            # renderer on the Windows colour-keyed overlay.
            self.itemconfigure(self._label, state='hidden')
            if not self._icon_items:
                self._icon_items = tuple(self.create_line(0, 0, 0, 0, width=1.8,
                    joinstyle='round', capstyle='round') for _ in range(2))
            size = min(16, max(10, min(width, height) - 10))
            left, top = (width - size) / 2, (height - size) / 2
            offset = size * .28
            self.coords(self._icon_items[0], left, top + size - offset,
                left, top, left + size - offset, top)
            self.coords(self._icon_items[1], left + offset, top + offset,
                left + size, top + offset, left + size, top + size,
                left + offset, top + size, left + offset, top + offset)
            for item in self._icon_items:
                self.itemconfigure(item, fill=foreground, state='normal')
        else:
            self.itemconfigure(self._label, state='normal')
            for item in self._icon_items:
                self.itemconfigure(item, state='hidden')

    def _enter(self, _event=None):
        self._hovered = True
        self._queue_draw()

    def _leave(self, _event=None):
        self._hovered = False
        self._queue_draw()

    def _press(self, _event=None):
        if not self._disabled():
            self.focus_set()
            self._pressed = True
            self._queue_draw()

    def _release(self, event):
        pressed, self._pressed = self._pressed, False
        self._queue_draw()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def _focus_in(self, _event=None):
        self._focused = True
        self._queue_draw()

    def _focus_out(self, _event=None):
        self._focused = self._pressed = False
        self._queue_draw()

    def _key_press(self, _event=None):
        if not self._disabled():
            self._pressed = True
            self._queue_draw()
        return 'break'

    def _key_release(self, _event=None):
        pressed, self._pressed = self._pressed, False
        self._queue_draw()
        if pressed:
            self.invoke()
        return 'break'

    def _return(self, _event=None):
        self.invoke()
        return 'break'

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        self._ready = False
        if self._redraw_id is not None:
            self._scheduler.after_cancel(self._redraw_id)
            self._redraw_id = None
        self._set_variable('')


class RoundedPanel(tk.Canvas):
    """Rounded, auto-height native surface containing a normal ``content`` frame.

    Pack/grid children into ``panel.content``. ``bg`` is the exterior colour;
    ``fill`` and ``outline`` describe the card. Height follows content naturally
    and width follows the geometry manager, with no timer or nested scrollbar.
    """
    _defaults = {'fill': '#1d2338', 'outline': '#363c55', 'radius': 14, 'padding': 12}

    def __init__(self, master=None, cnf=None, **kwargs):
        options = dict(cnf or {})
        options.update(kwargs)
        self._panel_options = {key: options.pop(key, default) for key, default in self._defaults.items()}
        self._layout_id = None
        self._ready = False
        options.setdefault('highlightthickness', 0)
        options.setdefault('bd', 0)
        options.setdefault('height', 1)
        options.setdefault('width', 1)
        if 'bg' not in options and 'background' not in options:
            try:
                options['bg'] = master.cget('bg')
            except (AttributeError, tk.TclError):
                options['bg'] = '#111625'
        super().__init__(master, **options)
        self._scheduler = self._root()
        self._surface = self.create_polygon(0, 0, 1, 0, 1, 1, smooth=True,
                                            splinesteps=24, width=1)
        self.content = tk.Frame(self, bg=self._panel_options['fill'], bd=0,
                                highlightthickness=0)
        self._window = self.create_window(0, 0, window=self.content, anchor=tk.NW)
        self._ready = True
        self.bind('<Configure>', self._queue_layout, add='+')
        self.content.bind('<Configure>', self._queue_layout, add='+')
        self.bind('<Destroy>', self._on_destroy, add='+')
        self._queue_layout()

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, str):
            if cnf in self._panel_options:
                return (cnf, cnf, cnf.title(), self._defaults[cnf], self.cget(cnf))
            return super().configure(cnf)
        options = dict(cnf or {})
        options.update(kwargs)
        if not options:
            result = super().configure()
            result.update({key: (key, key, key.title(), self._defaults[key], value)
                           for key, value in self._panel_options.items()})
            return result
        for key in tuple(options):
            if key in self._panel_options:
                self._panel_options[key] = options.pop(key)
        if options:
            super().configure(**options)
        if self._ready:
            self.content.configure(bg=self._panel_options['fill'])
            self._queue_layout()

    config = configure

    def cget(self, key):
        if key in self._panel_options:
            return self._panel_options[key]
        return super().cget(key)

    def _queue_layout(self, _event=None):
        if self._ready and self._layout_id is None:
            # Let pending child pack/grid requests settle first, even while the
            # root is withdrawn and therefore emits no child Configure event.
            self._layout_id = self._scheduler.after_idle(self._defer_layout)

    def _defer_layout(self):
        if self._ready:
            self._layout_id = self._scheduler.after_idle(self._layout)

    def _layout(self):
        self._layout_id = None
        if not self._ready:
            return
        padding = self.winfo_pixels(self._panel_options['padding'])
        width = self.winfo_width()
        if width <= 1:
            width = max(1, self.content.winfo_reqwidth() + padding * 2)
        inner_width = max(1, width - padding * 2)
        if int(float(self.itemcget(self._window, 'width') or 0)) != inner_width:
            self.itemconfigure(self._window, width=inner_width)
        self.coords(self._window, padding, padding)
        wanted_height = max(1, self.content.winfo_reqheight() + padding * 2)
        if int(float(super().cget('height'))) != wanted_height:
            super().configure(height=wanted_height)
        height = max(wanted_height, self.winfo_height())
        self.coords(self._surface, *_rounded_points(width, height, self._panel_options['radius']))
        self.itemconfigure(self._surface, fill=self._panel_options['fill'],
                           outline=self._panel_options['outline'])

    def _on_destroy(self, event):
        if event.widget is self:
            self._ready = False
            if self._layout_id is not None:
                self._scheduler.after_cancel(self._layout_id)
                self._layout_id = None

    __getitem__ = cget
