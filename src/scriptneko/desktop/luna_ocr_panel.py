# SPDX-License-Identifier: GPL-3.0-only
"""One-shot and continuous OCR controls for the local overlay."""

import tkinter as tk
from tkinter import ttk

from .controls import RoundedPanel
from .luna_ocr import OcrJob


class OcrPanel:
    def __init__(self, view, recording_card):
        self.view = view
        self.controller = view.controller
        self.recording_card = recording_card
        self.selected = None
        self._width = 0
        self._compact = False
        theme = view.theme
        self.card = view._widget(RoundedPanel, view.settings_content, bg=theme['settings'],
                                 fill=theme['card'], outline=theme['border'], radius=12, padding=14)
        body = self.card.content
        font = (theme['ui-font-family'], 10)
        self.title = view._widget(tk.Label, body, text=view.tr('native.lunaOcrTitle'), font=(*font, 'bold'),
                                  bg=theme['card'], fg=theme['speaker'], anchor='w', justify='left')
        self.title.pack(fill='x', pady=(2, 9))
        self.languages = view._widget(ttk.Combobox, body, style='Overlay.TCombobox', state='disabled',
                                      font=font, width=1, height=10)
        self.languages.pack(fill='x', pady=(0, 5))
        self.languages.bind('<<ComboboxSelected>>', self._select)
        self.filters = view._widget(tk.Frame, body, bg=theme['card'])
        self.style = view._widget(ttk.Combobox, self.filters, style='Overlay.TCombobox', state='readonly',
                                  values=[view.tr(k) for k in ('native.screenOriginal', 'native.screenLight',
                                          'native.screenDark')], width=1, font=font)
        self.style.current(0)
        self.style.pack(side='left', fill='x', expand=True)
        self.ignore_ruby = tk.BooleanVar(master=body, value=False)
        self.ruby = view._widget(tk.Checkbutton, self.filters, text=view.tr('native.screenRuby'),
                                 bg=theme['card'], fg=theme['text'], selectcolor=theme['button'],
                                 font=font, variable=self.ignore_ruby)
        self.ruby.pack(side='right')
        self.live = view._button(body, view.tr('native.screenStart'), self._toggle_live)
        self.live.configure(wrap=True)
        view._theme_configure(self.live, bg=theme['confirm-active'], outline=theme['speaker'])
        self.live.pack(fill='x', pady=(0, 4))
        self.areas = view._widget(tk.Frame, body, bg=theme['card'])
        self.area_buttons = {}
        for column, action in enumerate(('open', 'add', 'next', 'save')):
            label = view.tr('native.screenArea' + action.capitalize())
            button = view._button(self.areas, label, lambda key=action: self._area(key))
            button.configure(wrap=True)
            self.area_buttons[action] = button
            if column:
                self.areas.grid_columnconfigure(column-1, weight=1, uniform='area')
                button.grid(row=0, column=column-1, sticky='nsew', padx=1)
            else:
                button.grid(row=0, column=0, columnspan=3, sticky='nsew')
        self.read = view._button(body, view.tr('native.lunaOcrRead'), self._read)
        self.read.configure(wrap=True)
        view._theme_configure(self.read, bg=theme['button-active'], outline=theme['speaker'])
        self.read.pack(fill='x')
        self.info = view._widget(tk.Label, body, wraplength=250, font=font, bg=theme['card'], fg=theme['text'],
                                 anchor='w', justify='left')
        self.info.pack(fill='x', pady=6)
        actions = view._widget(tk.Frame, body, bg=theme['card'])
        actions.pack(fill='x')
        self.add = view._button(actions, view.tr('native.lunaOcrAddLanguage'), self._add_language)
        self.refresh = view._button(actions, view.tr('native.lunaOcrRefresh'), self.controller.start_ocr)
        for column, button in enumerate((self.add, self.refresh)):
            actions.grid_columnconfigure(column, weight=1, uniform='pair')
            button.configure(wrap=True)
            button.grid(row=0, column=column, sticky='nsew', padx=(0, 4) if not column else 0)
        body.bind('<Configure>', self._layout, add='+')

    def _layout(self, event):
        # A saved 300 px overlay may be reopened on a 300% display.
        if event.width <= 1 or self._width == event.width:
            return
        self._width = event.width
        wrap = max(1, event.width - 6)
        scale = min(self.view.ui_scale, max(1, event.width / 340))
        font = (self.view.theme['ui-font-family'], -round(13 * scale))
        self.view._theme_configure(self.title, font=(*font, 'bold'), wraplength=wrap)
        self.view._theme_configure(self.info, font=font, wraplength=wrap)
        for control in (self.languages, self.style, self.ruby, self.live, self.read, self.add, self.refresh,
                        *self.area_buttons.values()):
            self.view._theme_configure(control, font=font)
        compact = event.width < 300 * scale
        if compact != self._compact:
            self._compact = compact
            self._labels()

    def _labels(self):
        readers = self.controller.readers
        self.languages.configure(values=[self._name(reader) for reader in readers])
        if self.selected in readers:
            self.languages.current(readers.index(self.selected))

    def open(self):
        if self.controller.ocr_selecting:
            return
        self.view.luna_inline.dismiss()
        if self.view.edit_mode and self.controller.entry:
            self.controller.pinned = True
        if not self.view.settings_visible:
            self.view.toggle_settings()
        self.card.pack(fill='x', before=self.recording_card, pady=(4, 6))
        self.view.settings_canvas.yview_moveto(0)
        if self.controller.readers and self.controller.ocr_job is None:
            self.ready()
        else:
            self.controller.start_ocr()

    def _select(self, _event):
        index = self.languages.current()
        if 0 <= index < len(self.controller.readers):
            self.selected = self.controller.readers[index]
            self._filters()

    def _filters(self):
        if self.selected in self.controller.readers and self.selected in (
                ('tesseract', 'jpn'), ('tesseract', 'jpn_vert')):
            self.filters.pack(fill='x', before=self.live, pady=(0, 5))
            return self.style.current()*2 + int(self.ignore_ruby.get())
        self.filters.pack_forget()
        return 0

    def _read(self):
        if self.selected in self.controller.readers:
            self.view.luna_panel._run(lambda: self.controller.start_ocr(self.selected, mode=self._filters()))

    def _toggle_live(self):
        self.view.luna_panel._run(lambda: self.controller.toggle_screen(self.selected, self._filters()))

    def _area(self, action):
        ctrl = self.controller
        if action == 'open':
            if ctrl.screen is None and self.selected in ctrl.readers:
                self.view.luna_panel._run(lambda: ctrl.toggle_screen(self.selected, self._filters(), saved=True))
        else:
            self.view.luna_panel._run(lambda: ctrl.configure_screen(action))

    def _add_language(self):
        ctrl = self.controller
        if ctrl.closed or ctrl.ocr_job is not None or ctrl.screen is not None:
            return
        ctrl.ocr_job = OcrJob(None, ctrl.dispatch, self._model_done, add_model=True)
        self.busy()
        try:
            ctrl.ocr_job.start()
        except RuntimeError:
            self._model_done(ctrl.ocr_job, 5, None)

    def _model_done(self, job, code, selected):
        ctrl = self.controller
        if ctrl.closed or ctrl.ocr_job is not job:
            return
        ctrl.ocr_job = None
        if code:
            self.ready(code)
            return
        if selected is not None:
            self.selected = selected
        ctrl.start_ocr()

    def busy(self):
        self.areas.pack_forget()
        self.languages.configure(state='disabled')
        self.read.configure(state='disabled')
        self.live.configure(state='disabled')
        self.add.configure(state='disabled')
        self.refresh.configure(state='disabled')
        self.info.configure(text=self.view.tr('native.lunaOcrLoading'))

    def _name(self, reader):
        engine, code = reader
        name = 'Windows' if engine == 'windows' else 'Tesseract'
        if self._compact:
            return f'{code} · {name}'
        label = {
            'ja': self.view.tr('native.lunaOcrJpn'), 'jpn': self.view.tr('native.lunaOcrJpn'),
            'jpn_vert': self.view.tr('native.lunaOcrVertical'),
            'en': 'English', 'eng': 'English', 'pl': 'Polski', 'pol': 'Polski',
        }.get(code.lower().partition('-')[0])
        return f'{name} · {label} ({code})' if label else f'{name} · {code}'

    def ready(self, code=0):
        readers = self.controller.readers
        self.refresh.configure(state='normal')
        if readers:
            if self.selected not in readers:
                self.selected = next((r for r in readers if r[1] == 'jpn' or r[1].split('-')[0] == 'ja'),
                                     readers[0])
            self._labels()
            self.languages.configure(state='readonly')
            self.read.configure(state='normal')
        else:
            self._labels()
            self.languages.set('')
            self.languages.configure(state='disabled')
            self.read.configure(state='disabled')
        tr = self.view.tr
        live = self.controller.screen is not None
        if readers and (not live or self.controller.screen.areas):
            self.areas.pack(fill='x', before=self.read, pady=(0, 4))
            for action, button in self.area_buttons.items():
                if (action == 'open') == live:
                    button.grid_remove()
                else:
                    button.grid()
            if live:
                feed = self.controller.screen
                total = len(feed.areas)
                if total > 1 and feed.current in feed.areas:
                    position = feed.areas.index(feed.current) + 1
                    self.area_buttons['next'].configure(text=f"{tr('native.screenAreaNext')} · {position}/{total}",
                                                        state='normal')
                else:
                    self.area_buttons['next'].grid_remove()
        else:
            self.areas.pack_forget()
        self.add.configure(state='disabled' if live else 'normal')
        self._filters()
        self.ruby.configure(state='disabled' if live else 'normal')
        self.style.configure(state='disabled' if live else 'readonly')
        self.live.configure(text=tr('native.screenStop' if live else 'native.screenStart'),
                            state='normal' if live or readers else 'disabled')
        if live:
            self.languages.configure(state='disabled')
            self.refresh.configure(state='disabled')
        if code == 6:
            text = tr('native.lunaOcrTimeout')
        elif code == 3:
            text = tr('native.lunaOcrEmpty')
        elif code == 4 or (not code and not readers):
            text = tr('native.lunaOcrMissing')
        elif code not in (0, 2):
            text = tr('native.lunaOcrWindow') if readers else tr('native.lunaOcrUnavailable')
        else:
            text = tr('native.screenHint')
        self.info.configure(text=text)
