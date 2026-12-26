# SPDX-License-Identifier: GPL-3.0-only
"""Single-surface editing and the first-run action for the native Luna window."""
import time
import tkinter as tk
from tkinter import messagebox

from .windows import _monitor_work_areas, make_click_through
from .screen_feed import unobstructed
from .screen_review import review_candidate


class LunaInline:
    def __init__(self, view):
        self.view = view
        theme = view.theme
        self.live = False
        self.placeholder = None
        self.hover = None
        self.tooltip = None
        self.outline = None
        self.home = view._widget(tk.Frame, view.settings_frame, bg=theme['settings'])
        center = view._widget(tk.Frame, self.home, bg=theme['settings'])
        center.place(relx=.5, rely=.5, relwidth=.92, anchor='center')
        self.intro = view._widget(tk.Label, center, text=view.tr('native.lunaIntro'), justify='center',
                                  wraplength=250, fg=theme['text'], bg=theme['settings'])
        self.intro.pack(fill='x', pady=(0, 12))
        actions = view._widget(tk.Frame, center, bg=theme['settings'])
        actions.pack(fill='x')
        actions.columnconfigure((0, 1), weight=1, uniform='source')
        self.connect = view._button(actions, view.tr('native.lunaConnect'), view.luna_panel._toggle)
        self.screen = view._button(actions, view.tr('ocr.tab'), view.luna_panel.ocr.open)
        view._theme_configure(self.connect, bg=theme['confirm-active'], outline=theme['speaker'])
        for i, button in enumerate((self.screen, self.connect)):
            button.configure(wrap=True)
            button.grid(row=0, column=i, padx=4, sticky='ew')
        self.home.bind('<Configure>', self._fit)
        view.footer.bind('<Configure>', self._fit_footer, add='+')
        view.input_shield.configure(cursor='xterm')
        view.translation.bind('<FocusIn>', self._focus)
        view.translation.bind('<Return>', view._commit_translation)
        view.translation.bind('<Escape>', view._commit_translation)
        view.translation.bind('<Shift-Return>', self._newline)
        self.done = view._button(view.footer, view.tr('native.done') + ' ↵', view.controller.commit)
        view._theme_configure(self.done, fg=theme['speaker'], padx=8, pady=2)
        self.review = view._button(view.footer, view.tr('native.screenCompare'), self.compare)
        view._theme_configure(self.review, fg=theme['speaker'], padx=8, pady=2)

    def offer(self):
        v = self.view
        c = v.controller
        show = (c.screen is not None and not v.edit_mode and c.entry and
                review_candidate(c.recording, c.index) is not None)
        if show and not self.review.winfo_manager():
            self.review.pack(side='right', before=v.status_label if v.status_label.winfo_manager() else None)
        elif not show:
            self.review.pack_forget()

    def compare(self):
        v = self.view
        c = v.controller
        rec, index = c.recording, c.index
        match = review_candidate(rec, index)
        if match is None or v.edit_mode or c.screen is None:
            return
        # A modal prompt runs Tk callbacks. Keep the candidate fixed and
        # check it again on return, even if the recording was closed.
        old_pin, c.pinned = c.pinned, True
        text = rec.translation(match)
        try:
            approved = messagebox.askyesno(v.tr('native.screenCompare'),
                v.tr('native.screenPrompt', dict(now=rec.source(index), old=rec.source(match), target=text)),
                parent=v.root, default='no')
        finally:
            c.pinned = old_pin
        if (approved and not c.closed and c.recording is rec and index == c.index and not v.edit_mode
                and review_candidate(rec, index) == match and text == rec.translation(match)):
            v.replace_text(text, reset_undo=True)
            c.text_modified()
            self.offer()
        elif not c.closed and not old_pin and not v.edit_mode:
            c.commit()

    def _fit(self, event):
        scale = max(1, min(self.view.ui_scale, event.width / 365, event.height / 138))
        family = self.view.theme['ui-font-family']
        self.view._theme_configure(self.intro, font=(family, -round(scale * 15)),
                                   wraplength=max(1, round(event.width * .79) - 8))
        self.intro.pack_configure(pady=(0, round(12 * scale)))
        for button in (self.connect, self.screen):
            self.view._theme_configure(button, font=(family, -round(scale * 14), 'bold'),
                                       radius=round(8 * scale), padx=4, pady=round(8 * scale))

    def avoid_selection(self, box, others=()):
        root = self.view.root
        root.update_idletasks()
        rect = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        position = unobstructed(rect, box, _monitor_work_areas(), others)
        if position is not None:
            root.geometry(f'+{position[0]}+{position[1]}')

    def show_region(self):
        """Only trace the active area while the editor is moving."""
        feed = self.view.controller.screen
        if feed is None or feed.current is None or self.outline is not None:
            return
        x, y, w, h = feed.current
        self.hide_tip()
        line = self.outline = tk.Toplevel(self.view.root)
        line.withdraw()
        line.overrideredirect(True)
        line.configure(background='#b39aff')
        line.attributes('-topmost', True)
        line.attributes('-transparentcolor', '#010203')
        line.attributes('-alpha', .69)
        line.bind('<Map>', lambda _: make_click_through(line.winfo_id()))
        tk.Frame(line, background='#010203').pack(padx=2, pady=2, fill='both', expand=True)
        line.geometry(f'{w+4}x{h+4}+{x-2}+{y-2}')
        line.deiconify()

    def hide_region(self):
        if self.outline is not None:
            self.outline.destroy()
            self.outline = None

    def _fit_footer(self, event):
        scale = max(1, min(self.view.ui_scale, event.width / 375))
        family = self.view.theme['ui-font-family']
        for button in (self.done, self.review):
            self.view._theme_configure(button, font=(family, -round(13 * scale)))
        self.view._theme_configure(self.view.status_label, font=(family, -round(12 * scale), 'bold'))
        room = self.done.winfo_reqwidth() if self.done.winfo_manager() else 0
        self.view.status_label.configure(wraplength=max(40, event.width - room - 20))

    def welcome(self, *, retry=False):
        v = self.view
        if not v.settings_visible:
            v.toggle_settings()
        if (not retry and v.root.winfo_height() == round(300 * v.ui_scale)
                and v.root.winfo_width() == round(520 * v.ui_scale)):
            height = max(v.SETTINGS_MIN_HEIGHT, round(180 * v.ui_scale))
            v.root.geometry(f'{v.root.winfo_width()}x{height}')
        self.intro.configure(text=v.tr('native.lunaRetry') if retry else v.tr('native.lunaIntro'))
        self.home.place(x=0, y=0, relwidth=1, relheight=1)
        self.home.lift()
        # Hidden controls should not remain keyboard targets behind the card.
        v.settings_toolbar.pack_forget()
        v.settings_scroller.pack_forget()
        v.prev_button.pack_forget()
        v.next_button.pack_forget()
        v.counter_label.pack_forget()
        v._speaker_name = 'ScriptNeko  ·  OCR + Luna'
        v._fit_speaker()
        if not retry:
            v.status('')

    def dismiss(self):
        if not self.home.winfo_manager():
            return False
        v = self.view
        self.home.place_forget()
        v.settings_toolbar.pack(fill='x', pady=8)
        v.settings_scroller.pack(fill='both', expand=True)
        v._apply_settings(save=False)
        if self.connect == v.root.focus_get():
            v.root.focus_set()
        return True

    def gear(self):
        if not self.dismiss():
            self.view.toggle_settings()

    def start(self):
        v = self.view
        # A fresh 520 × 300 window used to reserve a whole extra source row.
        # Keep custom dimensions when a translator has resized the overlay.
        height = max(v.SETTINGS_MIN_HEIGHT, round(180 * v.ui_scale))
        if (not self.live and v.root.winfo_height() == height
                and v.root.winfo_width() == round(520 * v.ui_scale)):
            compact = max(150, round(115 * v.ui_scale))
            if v.settings_visible and compact < v.SETTINGS_MIN_HEIGHT:
                v._compact_height = compact
            else:
                v.root.geometry(f'{v.root.winfo_width()}x{compact}')
        if not self.live:
            v.show_source_var.set(False)
            self.live = True
        self.dismiss()
        if not v.show_source_var.get():
            v.source_container.pack_forget()
        v.root.after_idle(v._sync_layers)

    def text(self):
        v = self.view
        value = v.text()
        if value:
            return value
        if self.live and not v.show_source_var.get():
            return v.source_text
        return v.tr('native.lunaType') if v.controller.entry else ''

    def _focus(self, event):
        # A focus transfer may precede the click or follow focus_force().
        # Only the first transition should select the placeholder/draft.
        if not self.view.edit_mode and not self.begin(focus=False):
            self.view._enter_edit_mode(event)

    def begin(self, *, focus=True):
        v = self.view
        if not self.live:
            return False
        if not v.controller.entry or v.settings_visible:
            return True
        if not v.edit_mode:
            v._raise_layers()
            v._enter_edit_mode()
            self.select_line()
            v.status(v.tr('native.lunaFinish'))
        if focus:
            v.translation.focus_force()
        return True

    def select_line(self):
        v = self.view
        if not v.text():
            # A selection can be replaced in one keystroke. Merely opening the
            # editor must never count as a translation or pollute its undo stack.
            source = v.controller.entry['source_text']
            v.replace_text(source, reset_undo=True)
            self.placeholder = source
        if v.controller.screen is None:
            v.translation.tag_add('sel', '1.0', 'end-1c')
        else:
            v.translation.tag_remove('sel', '1.0', 'end')
        v.translation.mark_set('insert', 'end-1c')
        v.translation.see('1.0')

    def editing(self, active):
        if not self.live:
            return
        if active:
            self.hide_tip()
            self.review.pack_forget()
            label = self.view.status_label
            self.done.pack(side='right', before=label if label.winfo_manager() else None)
        else:
            self.done.pack_forget()
            if self.placeholder is not None and self.view.text() == self.placeholder:
                self.view.replace_text('', reset_undo=True)

    def blur(self):
        v = self.view
        if (self.live and v.edit_mode and not v.settings_visible and not v.hidden
                and not v.controller.closed and v.root.focus_get() is None):
            v.controller.commit(focus=False)
        else:
            v._finish_edit_mode()

    def target(self):
        value = self.view.text()
        if self.placeholder is not None and value == self.placeholder and not self.view.translation.edit_modified():
            return ''
        self.placeholder = None
        return value

    def _newline(self, event):
        field = event.widget
        if field.tag_ranges('sel'):
            field.replace('sel.first', 'sel.last', '\n')
        else:
            field.insert('insert', '\n')
        field.see('insert')
        return 'break'

    def hide_tip(self):
        self.hover = None
        if self.tooltip is not None and self.tooltip.state() != 'withdrawn':
            self.tooltip.withdraw()

    def pointer(self, x, y):
        v = self.view
        box = v.translation_container
        if not (self.live and not v.settings_visible and not v.edit_mode and v.controller.entry
                and v.controller.entry['target_text'] and box.winfo_ismapped()
                and 0 <= x - box.winfo_rootx() < box.winfo_width()
                and 0 <= y - box.winfo_rooty() < box.winfo_height()):
            self.hide_tip()
            return
        if self.hover is None or self.hover[0] != v.source_text:
            self.hide_tip()
            self.hover = (v.source_text, time.monotonic())
        elif time.monotonic() - self.hover[1] >= .28 and (
                self.tooltip is None or self.tooltip.state() == 'withdrawn'):
            self._show_tip(x, y)

    def _show_tip(self, x, y):
        v = self.view
        if self.tooltip is None:
            tip = self.tooltip = tk.Toplevel(v.root)
            tip.withdraw()
            tip.overrideredirect(True)
            tip.attributes('-topmost', True)
            tip.attributes('-alpha', .98)
            tip.bind('<Map>', lambda _: make_click_through(tip.winfo_id()))
            self.label = v._widget(tk.Label, tip, fg=v.theme['text'], bg=v.theme['button'],
                                   padx=12, pady=8, justify='left', anchor='nw', highlightthickness=1,
                                   highlightbackground=v.theme['border'])
            self.label.pack(fill='both', expand=True)
        left, top, right, bottom = next((area for area in _monitor_work_areas()
                                        if area[0] <= x < area[2] and area[1] <= y < area[3]),
                                       (0, 0, v.root.winfo_screenwidth(), v.root.winfo_screenheight()))
        # Render only the current source, never the translated text or a new
        # frame captured in the background while this line is pinned.
        self.label.configure(text=v.source_text, font=(v.font_family_var.get(), 12),
                             wraplength=max(1, min(right - left - 40, round(400 * v.ui_scale))))
        width = min(right - left, self.label.winfo_reqwidth())
        height = min(max(1, (bottom - top) // 3), self.label.winfo_reqheight())
        tx = max(left, min(x + 12, right - width))
        ty = y + round(21 * v.ui_scale)
        if ty + height > bottom:
            ty = max(top, y - height - 12)
        self.tooltip.geometry(f'{width}x{height}+{tx}+{ty}')
        self.tooltip.deiconify()
