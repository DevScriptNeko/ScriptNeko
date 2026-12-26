# SPDX-License-Identifier: GPL-3.0-only
"""Recording and playback-file controls inside the native overlay's settings."""

import tkinter as tk
from tkinter import filedialog, messagebox

from .controls import RoundedPanel
from .luna_ocr_panel import OcrPanel


class LunaPanel:
    def __init__(self, view):
        self.view = view
        self.controller = view.controller
        theme = view.theme
        card = view._widget(RoundedPanel, view.settings_content, bg=theme['settings'],
                            fill=theme['card'], outline=theme['border'], radius=12, padding=14)
        card.pack(fill='x', pady=(4, 6))
        self.ocr = OcrPanel(view, card)
        body = card.content
        view._settings_heading(body, 'LunaTranslator', first=True)
        font = (theme['ui-font-family'], 10)
        label = dict(font=font, bg=theme['card'], fg=theme['text'], anchor='w', justify='left')
        row = view._widget(tk.Frame, body, bg=theme['card'])
        row.pack(fill='x')
        view._widget(tk.Label, row, text=view.tr('v3.design.hook.port'), **label).pack(side='left')
        self.port = tk.StringVar(master=body, value='2333')
        self.input = view._widget(tk.Entry, row, textvariable=self.port, font=font, width=6,
                                  fg=theme['text'], bg=theme['button'], insertbackground=theme['text'],
                                  disabledbackground=theme['card'], disabledforeground=theme['muted'],
                                  relief='flat', highlightthickness=1, highlightbackground=theme['border'],
                                  highlightcolor=theme['focus'])
        self.input.pack(side='left', padx=8, ipady=4)
        self.toggle = view._button(row, view.tr('native.lunaStart'), self._toggle)
        view._theme_configure(self.toggle, bg=theme['button-active'], outline=theme['speaker'])
        self.toggle.pack(fill='x', expand=True)
        self.input.bind('<Return>', lambda _: self._toggle())
        self.info = view._widget(tk.Label, body, wraplength=250, **label)
        self.info.pack(fill='x', pady=(5, 6))
        self.info.bind('<Configure>', lambda e: self.info.configure(wraplength=max(1, e.width - 6)))
        grid = view._widget(tk.Frame, body, bg=theme['card'])
        grid.pack(fill='x')
        for col in (0, 1):
            grid.grid_columnconfigure(col, weight=1, uniform='pair')
        actions = [(view.tr('native.lunaOpen'), self._open),
                   (view.tr('native.lunaNew'), lambda: self._run(self.controller.select)),
                   (view.tr('native.lunaSaveCopy'), lambda: self._save(False)),
                   (view.tr('native.lunaExport'), lambda: self._save(True)),
                   (view.tr('native.lunaCopy'), self._copy_path),
                   (view.tr('native.lunaFollow'), self._follow),
                   (view.tr('native.lunaBack'), lambda: self.jump(-1)),
                   (view.tr('native.lunaForward'), lambda: self.jump(1))]
        self.buttons = []
        for i, (text, action) in enumerate(actions):
            button = view._button(grid, text, action)
            button.configure(wrap=True)
            button.grid(row=i // 2, column=i % 2, sticky='nsew', padx=(0, 3) if i % 2 == 0 else (3, 0), pady=3)
            self.buttons.append(button)
        self.untranslated = view._button(grid, view.tr('native.lunaNextBlank'), self.jump)
        self.untranslated.configure(wrap=True)
        self.untranslated.grid(row=4, column=0, columnspan=2, sticky='ew', pady=3)
        self._state = None

    def jump(self, delta=None):
        moved = self.controller.next_untranslated() if delta is None else self.controller.revisit(delta)
        if moved:
            if self.view.settings_visible:
                self.view.toggle_settings()
            if not self.view.luna_inline.live:
                self.view.translation.focus_set()
        return 'break'

    def refresh(self):
        c = self.controller
        rec = c.recording
        active = c.receiver is not None
        back, forward = c.can_revisit(-1), c.can_revisit(1)
        has_blank = bool(rec and rec.translated_count < len(rec))
        state = (active, rec, bool(rec), bool(rec and rec.translated_count), c.dirty, back, forward, has_blank)
        if state == self._state:
            return
        self._state = state
        self.toggle.configure(text=self.view.tr('native.lunaPause') if active else self.view.tr('native.lunaStart'))
        self.input.configure(state='disabled' if active else 'normal')
        self.info.configure(text=rec.path.name if rec is not None else self.view.tr('native.lunaHint'))
        for button, enabled in zip(self.buttons, (True, True, rec is not None, rec and rec.translated_count,
                                                  rec is not None, bool(rec), back, forward), strict=True):
            button.configure(state='normal' if enabled else 'disabled')
        self.untranslated.configure(state='normal' if has_blank else 'disabled')

    def _toggle(self):
        if self.controller.receiver is not None:
            self.controller.pause()
            return
        value = self.port.get().strip()
        if not (value.isascii() and value.isdigit() and len(value) <= 5 and 1 <= int(value) <= 65535):
            self.view.status(self.view.tr('native.lunaPortError'))
            return
        self._run(lambda: self.controller.listen(int(value)))

    def _run(self, action):
        try:
            return action()
        except (OSError, ValueError) as exc:
            details = getattr(exc, 'current', None)
            if isinstance(details, dict) and details.get('reason') == 'ocr_spacing':
                message = self.view.tr('native.lunaSpacing', dict(first=details['first'], second=details['second']))
            else:
                message = self.view.tr('native.lunaFileError')
            messagebox.showerror('Luna', message, parent=self.view.root)
            return False

    def _follow(self):
        self.controller.commit()
        if not self.controller.pinned and self.view.settings_visible:
            self.view.toggle_settings()

    def _copy_path(self):
        self.view.root.clipboard_clear()
        self.view.root.clipboard_append(str(self.controller.recording.path))
        self.view.status(self.view.tr('native.lunaCopied'))

    def _open(self):
        path = filedialog.askopenfilename(parent=self.view.root, initialdir=str(self.controller.directory),
                                          filetypes=[('ScriptNeko OCR', '*.ocr.json')])
        if path and self._run(lambda: self.controller.select(path)) and self.controller.recording:
            self.view.toggle_settings()

    def _save(self, export):
        ext = '.snocr' if export else '.ocr.json'
        path = filedialog.asksaveasfilename(parent=self.view.root, initialdir=str(self.controller.recording.path.parent),
                                            defaultextension=ext, filetypes=[('ScriptNeko', '*' + ext)])
        if path:
            action = self.controller.export if export else self.controller.save_copy
            if self._run(lambda: action(path)) and export:
                self.view.status(self.view.tr('native.lunaExported'))
