"""Tk renderer and input adapter; application state belongs to OverlayController."""
from __future__ import annotations
import re
import threading
import time
import tkinter as tk
from tkinter import colorchooser, font as tkfont, ttk, messagebox
from PIL import Image, ImageDraw, ImageTk
from native_overlay_theme import NativeThemeRegistry, ThemeBindings
from .controls import RoundedButton, RoundedPanel
from .neon_scale import NeonScale
from .window_group import NativeWindowGroup, WindowGroupError
from .windows import (KEY_COLOR, _enable_dpi_awareness, _render_grayscale_text,
                      _rgb, _startup_geometry, make_click_through)
from .spellcheck import check_text, installed_dictionaries, resolve_language
from .controller import OverlayController
from .drafts import DraftStore
from .preferences import Preferences
from .transport import NativeTransport
from .startup import StartupTimings
from scriptneko.localization import Localizations

class NativeOverlay:
    SETTINGS_MIN_HEIGHT = 300
    HEADER_HEIGHT = 38
    COLLAPSED_HEADER_HEIGHT = 6
    HEADER_REVEAL_ABOVE = 30
    HEADER_REVEAL_INSIDE = 22
    WARM_IDLE_MS = 15 * 60 * 1000
    def __init__(self, base_url: str, project_id: str, token: str = '', *, transport=None, preferences_root=None, language='en', identity=None, localizations=None, startup=None, warm_reopen=False, start_hidden=False, luna=False):
        self.startup = startup or StartupTimings()
        self.warm_reopen = bool(warm_reopen)
        self.hidden = bool(start_hidden and warm_reopen)
        self.hide_timer = None
        self.localizations = localizations or Localizations()
        self.language = language
        if luna and (transport is not None or identity is None or token or warm_reopen or start_hidden):
            raise ValueError('Local Luna recording requires a separate visible window')
        self.luna = luna
        self.transport = None if luna else (transport or NativeTransport(base_url, project_id, token))
        identity = identity if identity is not None else self.transport.handshake()
        self.startup.mark('local_recorder' if luna else 'authenticated')
        self.preferences = Preferences(identity, root=preferences_root)
        self.config_path = self.preferences.path
        self.title = f"GTR Native Overlay [{identity['server_id']}:{identity['project_id']}:{identity['actor_id']}]"
        self.theme_registry = NativeThemeRegistry()
        self.theme = self.theme_registry.themes['neko'].values
        self.theme_bindings = ThemeBindings()
        self.settings = self._load_settings()
        self.spelling_settings = dict(enabled=False, language='', revision='', dictionaries_generation=-1)
        requested_theme = self.settings.get('native_theme', 'neko')
        selected_theme = self.theme_registry.themes.get(requested_theme, self.theme_registry.themes['neko'])
        self.theme = selected_theme.values
        self.settings['native_theme'] = selected_theme.id
        if requested_theme not in self.theme_registry.themes:
            self.settings.update(self._theme_preferences())
        self.startup.mark('theme_preferences_loaded')

        _enable_dpi_awareness()
        self._layers_ready = False
        self.root = tk.Tk()
        self.root.withdraw()
        # Tk rounds physical screen dimensions to whole millimetres. Snap
        # back to integer DPI so repeated launches cannot grow the window.
        self.dpi = round(self.root.winfo_fpixels('1i'))
        self.ui_scale = self.dpi / 96
        self.HEADER_HEIGHT = self._header_height()
        self.root.attributes('-alpha', 0.0)
        self.startup.mark('tk_created')
        self.root.title(self.title)
        self._theme_configure(self.root, bg=KEY_COLOR)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.wm_attributes("-transparentcolor", KEY_COLOR)
        self.root.minsize(300, 150)

        self.backdrop = self._widget(tk.Toplevel, self.root)
        self.backdrop.withdraw()
        self.backdrop.title(f"GTR Native Overlay Background - {identity['project_name']}")
        self.backdrop.overrideredirect(True)
        self._theme_configure(self.backdrop, bg=self.theme["background"])
        self.backdrop.attributes("-topmost", True)
        self.backdrop.wm_attributes('-transparentcolor', KEY_COLOR)
        self._theme_configure(self.backdrop, bg=KEY_COLOR)
        self.backdrop_surface = self._widget(RoundedPanel, self.backdrop,
            bg=KEY_COLOR, fill=self.theme['background'], outline=self.theme['border'],
            radius=14, padding=0)
        self.backdrop_surface.pack(fill='both', expand=True)

        # The controls live in their own window.  When expanded, the header
        # grows above the content instead of pushing the dialogue down.
        self.header_window = self._widget(tk.Toplevel, self.root)
        self.header_window.withdraw()
        self.header_window.title(f"GTR Native Overlay Controls - {identity['project_name']}")
        self.header_window.overrideredirect(True)
        self._theme_configure(self.header_window, bg=KEY_COLOR)
        self.header_window.attributes("-topmost", True)
        self.header_window.wm_attributes('-transparentcolor', KEY_COLOR)

        # Colour-keyed pixels in the foreground are also transparent to mouse
        # input on Windows.  This almost invisible window sits only underneath
        # the editor, so a click cannot leak into the game below it.
        self.input_shield = self._widget(tk.Toplevel, self.root)
        self.input_shield.withdraw()
        self.input_shield.title(f"GTR Native Overlay Input - {identity['project_name']}")
        self.input_shield.overrideredirect(True)
        self._theme_configure(self.input_shield, bg=self.theme["background"])
        self.input_shield.attributes("-topmost", True)
        self.input_shield.attributes("-alpha", 0.01)

        # The source preview is colour-key transparent too. Keep a separate
        # invisible hit surface underneath it so clicks do not reach the game.
        self.source_shield = self._widget(tk.Toplevel, self.root)
        self.source_shield.withdraw()
        self.source_shield.title(f"GTR Native Overlay Source Input - {identity['project_name']}")
        self.source_shield.overrideredirect(True)
        self._theme_configure(self.source_shield, bg=self.theme["background"])
        self.source_shield.attributes("-topmost", True)
        self.source_shield.attributes("-alpha", 0.01)

        # Preferences.load validates geometry through the shared DeviceSettings
        # contract, including Tk's absolute negative coordinates (+-100).
        geometry = _startup_geometry(self.settings["geometry"],
            (self.root.winfo_screenwidth(), self.root.winfo_screenheight()),
            dpi=self.dpi, saved_dpi=self.settings.get('geometry_dpi'),
            header_height=self.HEADER_HEIGHT - self.COLLAPSED_HEADER_HEIGHT)
        self.root.geometry(geometry)
        self.backdrop.geometry(geometry)

        if luna:
            from .luna_controller import LunaController
            self.controller = LunaController(self, self.root)
        else:
            self.controller = OverlayController(self, self.transport,
                DraftStore(self.config_path.with_suffix('.drafts.json')), self.root, translate=self.tr)
        self.loading_text = False
        self.config_after_id = None
        self.render_after_id = None
        self.layer_size = None
        self.layer_geometry = None
        self.helper_geometries = {}
        self.source_size = None
        self.source_divider_layout = None
        self.translation_size = None
        self.spellcheck_after_id = None
        self.spellcheck_generation = 0
        self.spellcheck_running = False
        self.spellcheck_pending = False
        self.dictionaries = ()
        self.dictionaries_loading = False
        self.dictionaries_pending = False
        self.dictionaries_available = None
        self.dictionary_generation = 0
        self.source_text = ""
        self.source_scroll = self.source_scroll_limit = 0
        self.translation_photo = None
        self.source_photo = None
        self.edit_mode = False
        self.drag_origin = None
        self.drag_surfaces_suspended = False
        self.native_drag_group = None
        self.native_drag_base = None
        self.native_drag_size = None
        self.native_drag_failed = False
        self.resize_origin = None
        self.shield_selection_anchor = None
        self.source_shield_press = None
        self.source_copy_hovered = False
        self.settings_visible = False
        self.header_expanded = True
        self.header_pointer_left_at: float | None = None

        self._build_ui()
        if self.luna:
            from .luna_inline import LunaInline
            self.luna_inline = LunaInline(self)
            self._theme_configure(self.gear_button, command=self.luna_inline.gear)
        self._apply_settings(save=False)
        self.startup.mark('controls_built')
        self._make_backdrop_click_through()

        # A withdrawn Tk root reports 1x1 at (0,0), even after its geometry was
        # requested. Map it invisibly first; resolve layout before mapping any
        # separate native surface. No timer or user drag is required to align it.
        if not self.hidden:
            self.root.deiconify()
            # Resolve layout before mapping separately owned native surfaces.
            self.root.update()
            self._layers_ready = True
            self._sync_layers()
            self.root.update_idletasks()
            self._sync_layers()
            self.root.update_idletasks()
            self._raise_layers()
            self._apply_layer_opacity()
            self.root.focus_force()
        else:
            self.hide_timer = self.root.after(self.WARM_IDLE_MS, self.close)
        self.startup.mark('window_ready')

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Configure>", self._sync_layers)
        self.root.after(80, self._watch_header_pointer)
        self.controller.start()
        # Dictionary enumeration stays out of the startup/layout path and never
        # touches widgets from a worker. The spelling service is entirely local.
        self.root.after(0, self._refresh_dictionaries)
        if self.collapse_header_var.get():
            self.root.after(1800, self._collapse_header)

    def tr(self, key, values=None):
        """UI text shares the browser's catalog and per-key English fallback."""
        return self.localizations.text(key, self.language, values)


    def _load_settings(self) -> dict:
        defaults = {
            "geometry": "520x300+80+80",
            "background_opacity": 75,
            "text_opacity": 100,
            "window_opacity": 100,
            "font_size": self.theme["font-size"],
            "font_family": self.theme["font-family"],
            "show_speaker": True,
            "show_source": True,
            "show_navigation": True,
            "show_copy_button": True,
            "translation_color": self.theme["text"],
            "source_color": self.theme["source"],
            "speaker_color": self.theme["speaker"],
            "auto_expand_height": True,
            # New key on purpose: older native-overlay configs stored the
            # previous opt-in value as false. Auto-hide is now the default.
            "auto_hide_header": True,
        }
        return self.preferences.load(defaults)

    def _save_settings(self):
        geometry = self.root.geometry()
        if self.settings_visible and getattr(self, '_compact_height', None) and self.root.winfo_height() == self.SETTINGS_MIN_HEIGHT:
            geometry = re.sub(r'^([0-9]+x)[0-9]+', lambda m: m[1]+str(self._compact_height), geometry)
        self.settings['geometry'] = geometry
        self.settings['geometry_dpi'] = self.dpi
        try:
            self.preferences.save(self.settings)
        except OSError:
            self._set_status(self.tr('native.settingsSaveFailed'))

    def _schedule_settings_save(self) -> None:
        if self.drag_surfaces_suspended:
            return
        if self.config_after_id:
            self.root.after_cancel(self.config_after_id)
        self.config_after_id = self.root.after(250, self._save_settings)


    def _widget(self, cls, *args, **kwargs):
        return self.theme_bindings.widget(cls, *args, **kwargs)


    def _theme_configure(self, widget, **kwargs):
        self.theme_bindings.configure(widget, **kwargs)


    def _theme_preferences(self):
        return dict(font_family=self.theme['font-family'], font_size=self.theme['font-size'],
                    translation_color=self.theme['text'], source_color=self.theme['source'],
                    speaker_color=self.theme['speaker'])


    def _choose_native_theme(self, reset=False):
        # Do not rebuild widgets: text, undo history and pending saves stay intact.
        theme_id = self.theme_choices.get(self.native_theme_var.get(), 'neko')
        old_id = self.settings['native_theme']
        overrides = self.settings.setdefault('native_theme_preferences', {})
        if not isinstance(overrides, dict):
            overrides = self.settings['native_theme_preferences'] = {}
        overrides[old_id] = {key: self.settings[key] for key in self._theme_preferences()}
        self.theme = self.theme_registry.themes[theme_id].values
        self.settings['native_theme'] = theme_id
        self.theme_bindings.apply(self.theme)
        self._style_native_controls()
        self.HEADER_HEIGHT = self._header_height()
        self.header.configure(height=self.HEADER_HEIGHT - 10)
        self._fit_settings_title()
        if self.body.winfo_manager():
            self.body.pack_configure(padx=self.theme['content-padding'])
        if self.settings_frame.winfo_manager():
            self.settings_frame.pack_configure(padx=self.theme['content-padding'])
        self.translation.configure(padx=self.theme['text-padding'], pady=self.theme['text-padding'])
        self.translation.tag_configure('spell_error', foreground=self.theme['spell-error'])
        values = self._theme_preferences()
        if not reset and isinstance(overrides.get(theme_id), dict):
            values.update({k: v for k, v in overrides[theme_id].items() if k in values})
        for key, token in (('translation_color', 'text'), ('source_color', 'source'), ('speaker_color', 'speaker')):
            values[key] = self._valid_color(values[key], self.theme[token])
        try:
            values['font_size'] = max(10, min(24, int(values['font_size'])))
        except (TypeError, ValueError):
            values['font_size'] = self.theme['font-size']
        fonts = {name.casefold(): name for name in self.available_font_families}
        values['font_family'] = fonts.get(str(values['font_family']).casefold(),
            fonts.get('segoe ui', tkfont.nametofont('TkDefaultFont').actual('family')))
        for key, value in values.items():
            getattr(self, key + '_var').set(value)
        self._apply_settings()
        # Applying the palette must not expose a background in the colour-keyed
        # display mode after the editor was focused earlier.
        self.translation.configure(bg=self.theme['background'] if self.edit_mode else KEY_COLOR)
        self._set_status(self.tr('native.templatePrefix') + self.theme_registry.themes[theme_id].name)


    def _refresh_native_themes(self):
        self.theme_registry = NativeThemeRegistry()
        self.theme_choices = {f'{t.name} ({t.id})': t.id for t in self.theme_registry.themes.values()}
        self.native_theme_picker.configure(values=list(self.theme_choices))
        active = self.settings['native_theme']
        label = next((name for name, tid in self.theme_choices.items() if tid == active), 'Neko (neko)')
        self.native_theme_var.set(label)
        self._choose_native_theme()
        self.native_theme_errors.set('\n'.join(f'{key}: {value}' for key, value in self.theme_registry.errors.items()))


    def _native_theme_row(self, panel):
        self._settings_heading(panel, self.tr('native.templates'))
        self.theme_choices = {f'{t.name} ({t.id})': t.id for t in self.theme_registry.themes.values()}
        label = next(name for name, tid in self.theme_choices.items() if tid == self.settings['native_theme'])
        self.native_theme_var = tk.StringVar(value=label)
        self.native_theme_picker = ttk.Combobox(panel, textvariable=self.native_theme_var,
            values=list(self.theme_choices), state='readonly', style='Overlay.TCombobox')
        self.native_theme_picker.pack(fill='x', pady=4)
        self.native_theme_picker.bind('<<ComboboxSelected>>', lambda _event: self._choose_native_theme())
        actions = self._widget(tk.Frame, panel, bg=self.theme['settings'])
        actions.pack(fill='x', pady=4)
        self.theme_refresh = self._button(actions, self.tr('native.refreshTemplates'), self._refresh_native_themes)
        self.theme_reset = self._button(actions, self.tr('native.resetStyle'), lambda: self._choose_native_theme(reset=True))
        self.theme_refresh.configure(wrap=True)
        self.theme_reset.configure(wrap=True)
        self.theme_refresh.pack(side='left', padx=(0, 4))
        self.theme_reset.pack(side='left')
        self.native_theme_errors = tk.StringVar(value='\n'.join(f'{k}: {v}' for k, v in self.theme_registry.errors.items()))
        self._widget(tk.Label, panel, textvariable=self.native_theme_errors, wraplength=280,
            justify='left', bg=self.theme['settings'], fg=self.theme['muted']).pack(fill='x')


    def _button(self, parent, text: str, command, width: int | None = None) -> RoundedButton:
        return self._widget(RoundedButton,
            parent,
            text=text,
            command=command,
            width=width,
            bg=self.theme["button"],
            fg=self.theme["text"],
            activebackground=self.theme["button-active"],
            activeforeground=self.theme["text"],
            disabledforeground=self.theme['muted'],
            outline=self.theme['border'],
            focuscolor=self.theme['focus'],
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            font=(self.theme["ui-font-family"], 10),
            cursor="hand2",
        )


    def _fit_status(self, event) -> None:
        if event.width != getattr(self, '_status_width', None):
            self._status_width = event.width
            self.status_label.configure(wraplength=max(40, event.width - 20), justify='left')

    def _header_height(self):
        # The panel has a fixed five-pixel inset above and below its buttons.
        return max(round(self.theme['header-height'] * self.ui_scale),
                   10 + round(32 * self.ui_scale))

    def _fit_header(self, _event=None) -> None:
        # Keep a deliberately narrow saved window usable without changing
        # its text preferences. The actions share space with a counter
        # and a speaker. Explicit pixel sizes avoid rounding to whole points.
        width = self.header_content.winfo_width()
        if width <= 1:
            return
        scale = min(self.ui_scale, max(1, width / (360 if self.luna else 310)))
        compact = width < 360 * self.ui_scale
        symbol = -round(16 * scale)
        normal = -round(13 * scale)
        speaker = -round(15 * scale)
        counter = -round(10 * scale) if compact else normal
        style = (symbol, normal, speaker, counter, self.font_family_var.get(), self.theme['ui-font-family'])
        if style != getattr(self, '_header_style', None):
            self._header_style = style
            for button in (self.prev_button, self.next_button):
                self._theme_configure(button, font=('Segoe UI Symbol', symbol, 'bold'))
            for button in (self.gear_button, self.close_button):
                self._theme_configure(button, font=(self.theme['ui-font-family'], normal))
            if self.luna:
                self._theme_configure(self.ocr_button, font=(self.theme['ui-font-family'], normal, 'bold'),
                                      fg=self.theme['speaker'], padx=5)
            self._theme_configure(self.speaker_label, font=(self.font_family_var.get(), speaker, 'bold'))
            self._theme_configure(self.counter_label, font=(self.theme['ui-font-family'], counter))
            self._fit_speaker()
        if hasattr(self, '_counter'):
            current, total = self._counter
            self._theme_configure(self.counter_label,
                text=f'{current} /\n{total}' if compact else f'{current} / {total}')

    def _fit_speaker(self, _event=None) -> None:
        if not hasattr(self, '_speaker_name'):
            return
        label = self.speaker_label
        available = max(1, label.winfo_width() - 6)
        font = tkfont.Font(root=self.root, font=label.cget('font'))
        name = self._speaker_name
        if font.measure(name) > available:
            start, end = 0, len(name)
            while start < end:
                mid = (start + end + 1) // 2
                if font.measure(name[:mid] + '…') <= available:
                    start = mid
                else:
                    end = mid - 1
            name = name[:start] + '…'
        if name != label.cget('text'):
            self._theme_configure(label, text=name)

    def _set_status(self, text: str) -> None:
        """Show a readable status pill only while there is a message."""
        background, foreground = self.theme['button'], self.theme['text']
        if text and text == self.tr('native.saved'):
            background, foreground = '#12443c', '#ecfff8'
        elif text and text in self._warning_messages:
            background, foreground = '#642337', '#fff4f6'
        self._theme_configure(self.status_label, text=text, bg=background, fg=foreground)
        if text:
            if not self.status_label.winfo_manager():
                self.status_label.pack(side="left")
        else:
            self.status_label.pack_forget()


    def _copy_source_text(self) -> None:
        text = self.source_text
        if not text:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
        except tk.TclError:
            return
        message = self.tr('native.sourceCopied')
        self._set_status(message)
        self.root.after(
            1400,
            lambda: self._set_status("")
            if self.status_label.cget("text") == message
            else None,
        )


    def _source_container_resized(self, _event=None) -> None:
        size = (self.source_container.winfo_width(), self.source_container.winfo_height())
        if size == self.source_size:
            return
        self.source_size = size
        self._invalidate_native_drag()
        self._schedule_text_render()
        self.root.after_idle(self._sync_layers)

    def _source_divider_reflowed(self, _event=None) -> None:
        # Child layout can settle after its parent Configure/Map callback.
        # Reconcile this helper then, never from a drag motion/repaint loop.
        layout = (self.source_divider.winfo_width(), self.source_divider.winfo_height(),
                  self.source_divider.winfo_ismapped())
        if layout == self.source_divider_layout:
            return
        self.source_divider_layout = layout
        self._invalidate_native_drag()
        self.root.after_idle(self._sync_layers)

    def _translation_container_resized(self, _event=None) -> None:
        size = (self.translation_container.winfo_width(), self.translation_container.winfo_height())
        if size == self.translation_size:
            return
        self.translation_size = size
        self._invalidate_native_drag()
        self._schedule_text_render()
        self.root.after_idle(self._sync_layers)


    def _update_source_copy_hover(self, pointer_x: int, pointer_y: int) -> None:
        copy_hit = bool(
            self.show_copy_button_var.get()
            and self.source_text
            and self.source_copy_button.winfo_ismapped()
            and self.source_copy_button.cget('state') != tk.DISABLED
            and not self.settings_visible
            and self._source_copy_contains(pointer_x, pointer_y)
        )
        try:
            self._theme_configure(self.source_shield, cursor="hand2" if copy_hit else "arrow")
        except tk.TclError:
            pass
        if copy_hit == self.source_copy_hovered:
            return
        self.source_copy_hovered = copy_hit
        color = self.theme["copy-icon"] if copy_hit else self.theme['copy-background']
        background = self.theme["copy-background"] if copy_hit else KEY_COLOR
        self._theme_configure(self.source_copy_button,
            fg=color,
            disabledforeground=color,
            bg=background,
            outline=background,
            activebackground=self.theme['copy-background'],
            activeforeground=self.theme['copy-icon'],
            activeoutline=self.theme['copy-background'],
            cursor="hand2",
        )


    def _source_copy_contains(
        self,
        pointer_x: int,
        pointer_y: int,
    ) -> bool:
        left = self.source_copy_button.winfo_rootx()
        top = self.source_copy_button.winfo_rooty()
        right = left + self.source_copy_button.winfo_width()
        bottom = top + self.source_copy_button.winfo_height()
        return left <= pointer_x < right and top <= pointer_y < bottom


    def _source_copy_hit(self, event) -> bool:
        if (
            not self.show_copy_button_var.get()
            or not self.source_text
            or self.settings_visible
            or not self.source_copy_button.winfo_ismapped()
            or self.source_copy_button.cget('state') == tk.DISABLED
        ):
            return False
        return self._source_copy_contains(event.x_root, event.y_root)


    def _source_shield_button_press(self, event) -> str:
        copy_hit = self._source_copy_hit(event)
        self.source_shield_press = (copy_hit, event.x_root, event.y_root)
        if not copy_hit:
            self._start_drag(event)
        return "break"


    def _source_shield_drag(self, event) -> str:
        if self.source_shield_press and not self.source_shield_press[0]:
            self._drag(event)
        return "break"


    def _source_shield_button_release(self, event) -> str:
        pressed = self.source_shield_press
        self.source_shield_press = None
        self._finish_drag()
        if not pressed or not pressed[0]:
            return "break"
        _copy_hit, start_x, start_y = pressed
        if (
            abs(event.x_root - start_x) <= 7
            and abs(event.y_root - start_y) <= 7
            and self._source_copy_hit(event)
        ):
            self._copy_source_text()
        return "break"


    def _build_ui(self) -> None:
        # The header belongs to the foreground layer so it remains a reliable
        # drag target even when the backdrop is at 0%.
        self.header_surface = self._widget(RoundedPanel, self.header_window,
            bg=KEY_COLOR, fill=self.theme['button'], outline=self.theme['border'],
            radius=12, padding=5)
        self.header_surface.pack(fill='both', expand=True)
        self.header = self.header_surface.content
        self.header.configure(height=self.HEADER_HEIGHT - 10)
        self.header.pack_propagate(False)

        self.header_content = self._widget(tk.Frame, self.header, bg=self.theme["button"])
        self.header_content.pack(fill="both", expand=True)
        # Pack the critical controls first in a dedicated right-hand area so
        # Tk never clips the gear or close button when the window is narrow.
        self.header_actions = self._widget(tk.Frame, self.header_content, bg=self.theme["button"])
        self.header_actions.pack(side="right", fill="y")
        if self.luna:
            self.ocr_button = self._button(self.header_actions, "OCR", lambda: self.luna_panel.ocr.open(), 4)
            self.ocr_button.pack(side="left", padx=(0, 3))
        self.gear_button = self._button(self.header_actions, "⚙", self.toggle_settings, 2)
        self.gear_button.pack(side="left", padx=(0, 3))
        self.close_button = self._button(self.header_actions, "✕", self.hide if self.warm_reopen else self.close, 2)
        self._theme_configure(self.close_button, bg=self.theme["close"], activebackground=self.theme["close-active"])
        self.close_button.pack(side="left")

        self.header_main = self._widget(tk.Frame, self.header_content, bg=self.theme["button"])
        self.header_main.pack(side="left", fill="both", expand=True)
        self.prev_button = self._button(self.header_main, "❮", lambda: self._header_step(-1), 2)
        self._theme_configure(self.prev_button, font=("Segoe UI Symbol", 12, "bold"), padx=7, pady=3)
        self.prev_button.pack(side="left", padx=(0, 2))
        self.next_button = self._button(self.header_main, "▶", lambda: self._header_step(1), 2)
        self._theme_configure(self.next_button, fg=self.theme['speaker'])
        self._theme_configure(self.next_button, font=("Segoe UI Symbol", 12, "bold"), padx=7, pady=3)
        self.next_button.pack(side="left", padx=(0, 6))
        self.speaker_label = self._widget(tk.Label,
            self.header_main,
            text="",
            bg=self.theme["button"],
            fg=self.theme["speaker"],
            font=(self.theme["ui-font-family"], 12, "bold"),
            anchor="w",
        )
        self.speaker_label.pack(side="left", fill="x", expand=True, padx=10)
        self.counter_label = self._widget(tk.Label,
            self.header_main,
            text="— / —",
            bg=self.theme["button"],
            fg=self.theme["source"],
            font=(self.theme["ui-font-family"], 10),
        )
        self.counter_label.pack(side="left", padx=(4, 8))
        self.settings_frame = self._widget(tk.Frame, self.root, bg=self.theme["settings"])
        self.settings_toolbar = self._widget(tk.Frame, self.settings_frame, bg=self.theme["settings"], height=48)
        self.settings_toolbar.pack(fill="x", pady=(8, 8))
        self.settings_toolbar.pack_propagate(False)
        self.settings_title = self._widget(tk.Label,
            self.settings_toolbar,
            text=self.tr('native.settings'),
            bg=self.theme["settings"],
            fg=self.theme["text"],
            anchor="w",
            font=(self.theme["ui-font-family"], 13, "bold"),
            padx=0,
        )
        self.settings_done_button = self._widget(RoundedButton,
            self.settings_toolbar,
            text=self.tr('native.done'),
            command=self.toggle_settings,
            bg=self.theme["confirm-active"],
            fg=self.theme["text"],
            activebackground=self.theme["button-active"],
            activeforeground=self.theme["text"],
            relief="flat",
            bd=0,
            outline=self.theme['confirm-active'],
            focuscolor=self.theme['focus'],
            padx=18,
            pady=8,
            font=(self.theme["ui-font-family"], 10, "bold"),
            cursor="hand2",
        )
        self.settings_done_button.pack(side="right", pady=4)
        self.settings_title.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.settings_toolbar.bind('<Configure>', self._fit_settings_title)

        self.overlay_ttk_style = ttk.Style(self.root)
        try:
            self.overlay_ttk_style.theme_use("clam")
        except tk.TclError:
            pass
        self._style_native_controls()

        self.settings_scroller = self._widget(tk.Frame, self.settings_frame, bg=self.theme["settings"])
        self.settings_scroller.pack(fill="both", expand=True)
        self.settings_canvas = self._widget(tk.Canvas,
            self.settings_scroller,
            bg=self.theme["settings"],
            highlightthickness=0,
            bd=0,
        )
        self.settings_scrollbar = ttk.Scrollbar(
            self.settings_scroller,
            orient="vertical",
            command=self.settings_canvas.yview,
            style="Overlay.Vertical.TScrollbar",
        )
        self._theme_configure(self.settings_canvas, yscrollcommand=self.settings_scrollbar.set)
        self.settings_scrollbar.pack(side="right", fill="y")
        self.settings_canvas.pack(side="left", fill="both", expand=True)
        self.settings_inner = self._widget(tk.Frame, self.settings_canvas, bg=self.theme["settings"])
        self.settings_canvas_window = self.settings_canvas.create_window(
            (0, 0), window=self.settings_inner, anchor="nw"
        )
        self.settings_inner.bind("<Configure>", self._settings_content_changed)
        self.settings_canvas.bind("<Configure>", self._settings_canvas_resized)
        self.settings_content = self._widget(tk.Frame, self.settings_inner, bg=self.theme["settings"])
        self.settings_content.pack(fill="both", expand=True, padx=(0, 8), pady=(0, 8))
        self._build_settings()

        self.body = self._widget(tk.Frame, self.root, bg=KEY_COLOR)
        if self.luna:
            # A previously scheduled paint can run while the settings panel
            # still owns the viewport. Resuming a file may be the last event.
            self.body.bind('<Map>', lambda _event: self._schedule_text_render())
        self.body.pack(fill="both", expand=True, padx=self.theme["content-padding"], pady=(14, 0))
        self.source_container = self._widget(tk.Frame, self.body, bg=KEY_COLOR)
        self.source_container.pack(fill="x", pady=(0, 10))
        self.source_text_body = self._widget(tk.Frame, self.source_container, bg=KEY_COLOR)
        self.source_text_body.pack(fill='x')
        # Reserve a viewport even if the copy button requests a taller row.
        self.source_text_body.pack_propagate(False)
        self.source_label = self._widget(tk.Label,
            self.source_text_body,
            text="",
            bg=KEY_COLOR,
            anchor="nw",
            bd=0,
            highlightthickness=0,
        )
        self.source_label.pack(side="left", fill="x", expand=True)
        self.source_scroll_thumb = self._widget(tk.Frame, self.source_text_body, width=3)
        self.source_copy_button = self._widget(RoundedButton,
            self.source_text_body,
            text="",
            icon='copy',
            command=self._copy_source_text,
            width=1,
            bg=KEY_COLOR,
            fg=self.theme['copy-background'],
            activebackground=self.theme['copy-background'],
            activeforeground=self.theme['copy-icon'],
            activeoutline=self.theme['copy-background'],
            disabledforeground=self.theme['muted'],
            outline=KEY_COLOR,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=6,
            pady=4,
            font=("Segoe UI Symbol", 12, "bold"),
            cursor="hand2",
            state="disabled",
        )
        self.source_copy_button.pack(side="right", anchor="n", padx=(5, 0))
        # Keep the layout slot color-key transparent. A separate native layer
        # gives the white rule genuine 50% alpha over any game/backdrop color;
        # preblending grey in the text root would leave an opaque strip.
        self.source_divider = self._widget(tk.Frame, self.source_container, bg=KEY_COLOR, height=1)
        self.source_divider.pack(fill='x', pady=(12, 0))
        for event in ('<Configure>', '<Map>', '<Unmap>'):
            self.source_divider.bind(event, self._source_divider_reflowed)
        self.source_divider_window = self._widget(tk.Toplevel, self.root, bg='#ffffff')
        self.source_divider_window.withdraw()
        self.source_divider_window.title('GTR Native Overlay Source Divider')
        self.source_divider_window.overrideredirect(True)
        self.source_divider_window.attributes('-topmost', True)
        self.source_divider_window.attributes('-alpha', 0.0)
        # Tk rebuilds the wrapper's extended style when it first maps; setting
        # pass-through only while withdrawn would silently lose these flags.
        self.source_divider_window.bind('<Map>', lambda _event:
            make_click_through(self.source_divider_window.winfo_id()))
        self.source_container.bind("<Configure>", self._source_container_resized)

        self.translation_container = self._widget(tk.Frame, self.body, bg=KEY_COLOR)
        self.translation_container.pack(fill="both", expand=True, pady=(0, 6))
        self.translation = self._widget(tk.Text,
            self.translation_container,
            wrap="word",
            undo=True,
            bg=KEY_COLOR,
            fg=self.theme["text"],
            insertbackground=self.theme["text"],
            selectbackground=self.theme["selection"],
            selectforeground=self.theme["selection-text"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self.theme["border"],
            highlightcolor=self.theme["focus"],
            padx=self.theme["text-padding"],
            pady=self.theme["text-padding"],
            font=(self.theme["ui-font-family"], int(self.settings["font_size"])),
        )
        self.translation.place(x=0, y=0, relwidth=1, relheight=1)
        self.translation_display = self._widget(tk.Canvas,
            self.translation_container,
            bg=KEY_COLOR,
            highlightthickness=0,
            bd=0,
            cursor="xterm",
        )
        self.translation_display.place(x=0, y=0, relwidth=1, relheight=1)
        self.translation_display.tk.call("raise", self.translation_display._w)
        self.more_text_indicator = self._widget(tk.Label,
            self.translation_container,
            text=self.tr('native.moreText'),
            bg=self.theme["button"],
            fg=self.theme["text"],
            font=(self.theme["ui-font-family"], 9, "bold"),
            padx=6,
            pady=2,
            cursor="hand2",
        )
        self.more_text_indicator.bind("<ButtonPress-1>", self._show_more_text)
        self.translation.bind("<<Modified>>", self._text_modified)
        self.translation.bind("<Control-Return>", self._commit_translation)
        if self.luna:
            self.translation.bind('<Control-Down>', lambda _event: self.luna_panel.jump())
            self.translation.bind('<Alt-Left>', lambda _event: self.luna_panel.jump(-1))
            self.translation.bind('<Alt-Right>', lambda _event: self.luna_panel.jump(1))
        self.translation.bind("<FocusIn>", self._enter_edit_mode)
        self.translation.bind("<FocusOut>", self._leave_edit_mode)
        self.translation_display.bind("<ButtonPress-1>", self._display_button_press)
        if self.luna:
            self.translation_display.bind('<B1-Motion>', self._shield_drag)
            self.translation_display.bind('<ButtonRelease-1>', self._shield_button_release)
        self.translation_display.bind("<MouseWheel>", self._shield_mousewheel)
        self.translation_container.bind("<Configure>", self._translation_container_resized)
        self.translation.tag_configure("spell_error", underline=True, foreground=self.theme["spell-error"])

        self.footer = self._widget(tk.Frame, self.root, bg=KEY_COLOR, height=24)
        self.footer.pack(side="bottom", fill="x", padx=10, pady=(2, 5), before=self.body)
        self.status_label = self._widget(tk.Label,
            self.footer,
            text="",
            bg=self.theme["button"],
            fg=self.theme["text"],
            font=(self.theme["ui-font-family"], 9, "bold"),
            anchor="w",
            padx=7,
            pady=2,
        )
        self._warning_messages = {self.tr('native.' + key) for key in (
            'compareConflict', 'conflictRetained', 'connectionLost', 'invalidDraftIdentity',
            'preferencesInvalid', 'readFailed', 'saveFailed', 'settingsSaveFailed', 'dictionaryUnavailable',
        )}
        if self.luna:
            self._warning_messages.update(self.tr(key) for key in (
                'native.lunaSaveError', 'native.lunaCaptureError', 'native.lunaInvalid', 'native.lunaPortError'))
        self.footer.bind('<Configure>', self._fit_status)
        self.header_content.bind('<Configure>', self._fit_header)
        self.speaker_label.bind('<Configure>', self._fit_speaker)
        self._set_status(self.tr('native.connecting'))

        self._build_resize_handles()

        for widget in (
            self.header,
            self.header_content,
            self.header_main,
            self.header_actions,
            self.speaker_label,
            self.counter_label,
        ):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag)
        # A drag can end outside the original label/frame. Toplevel bind tags
        # still receive its release while Tk owns the pointer gesture.
        self.header_window.bind('<ButtonRelease-1>', self._finish_drag, add='+')
        self.root.bind('<ButtonRelease-1>', self._finish_drag, add='+')
        self.header.bind("<Enter>", self._header_enter)
        self.header.bind("<Leave>", self._header_leave)
        self.header_window.bind("<Enter>", self._header_enter)
        self.header_window.bind("<Leave>", self._header_leave)
        self.input_shield.bind("<ButtonPress-1>", self._shield_button_press)
        self.input_shield.bind("<B1-Motion>", self._shield_drag)
        self.input_shield.bind("<ButtonRelease-1>", self._shield_button_release)
        self.input_shield.bind("<MouseWheel>", self._shield_mousewheel)
        self.source_shield.bind("<ButtonPress-1>", self._source_shield_button_press)
        self.source_shield.bind("<B1-Motion>", self._source_shield_drag)
        self.source_shield.bind("<ButtonRelease-1>", self._source_shield_button_release)
        self.source_shield.bind("<MouseWheel>", self._scroll_source)
        self._bind_settings_mousewheel(self.settings_frame)


    def _build_resize_handles(self) -> None:
        """Add invisible native resize hit-zones without drawing an outer frame."""
        cursors = {
            "n": "sb_v_double_arrow",
            "s": "sb_v_double_arrow",
            "w": "sb_h_double_arrow",
            "e": "sb_h_double_arrow",
            "nw": "size_nw_se",
            "ne": "size_ne_sw",
            "sw": "size_ne_sw",
            "se": "size_nw_se",
        }
        self.resize_windows: dict[str, tk.Toplevel] = {}
        for direction, cursor in cursors.items():
            handle = self._widget(tk.Toplevel, self.root)
            handle.withdraw()
            handle.overrideredirect(True)
            self._theme_configure(handle, bg=self.theme["background"], cursor=cursor)
            handle.attributes("-topmost", True)
            handle.attributes("-alpha", 0.01)
            handle.bind(
                "<ButtonPress-1>",
                lambda event, d=direction: self._start_resize(event, d),
            )
            handle.bind("<B1-Motion>", self._resize)
            self.resize_windows[direction] = handle


    def _check(self, parent, text: str, variable: tk.BooleanVar) -> tk.Checkbutton:
        check = self._widget(tk.Checkbutton,
            parent,
            text=text,
            variable=variable,
            command=self._apply_settings,
            bg=self.theme["card"],
            fg=self.theme["text"],
            activebackground=self.theme["card"],
            activeforeground=self.theme["text"],
            selectcolor=self.theme["card"],
            indicatoron=False,
            compound='left',
            highlightthickness=0,
            anchor="w",
            justify="left",
            padx=0,
            pady=6,
            relief="flat",
            bd=0,
            font=(self.theme["ui-font-family"], 10),
        )
        self.settings_checkbuttons.append(check)
        return check


    def _settings_heading(self, parent, text: str, *, first: bool = False) -> None:
        background = self.theme['settings'] if parent is self.settings_content else self.theme['card']
        heading = self._widget(tk.Frame, parent, bg=background)
        heading.pack(fill="x", pady=((2 if first else 13), 9))
        self._widget(tk.Label,
            heading,
            text=text,
            bg=background,
            fg=self.theme["speaker"],
            anchor="w",
            font=(self.theme["ui-font-family"], 10, "bold"),
        ).pack(side="left")


    def _scale_row(self, parent, label: str, variable: tk.IntVar, low: int, high: int) -> None:
        row = self._widget(tk.Frame, parent, bg=self.theme["card"])
        row.pack(fill="x", pady=(4, 7))
        row.grid_columnconfigure(1, weight=1)
        label_widget = self._widget(tk.Label,
            row,
            text=label,
            bg=self.theme["card"],
            fg=self.theme["text"],
            anchor="w",
            font=(self.theme["ui-font-family"], 10),
        )
        scale = self._widget(NeonScale,
            row,
            from_=low,
            to=high,
            orient="horizontal",
            variable=variable,
            command=lambda _value: self._apply_settings(),
            showvalue=False,
            bg=self.theme["card"],
            fg=self.theme["text"],
            troughcolor=self.theme["trough"],
            activebackground=self.theme["confirm-active"],
            highlightthickness=0,
            bd=0,
            width=12,
            sliderlength=18,
        )
        value_label = self._widget(tk.Label, row, bg=self.theme["card"], fg=self.theme["text"], width=5, anchor="e",
                               font=(self.theme["ui-font-family"], 10))
        variable.trace_add("write", lambda *_args, v=variable, out=value_label: out.configure(text=f"{v.get()}%" if high == 100 else f"{v.get()}pt"))
        value_label.configure(text=f"{variable.get()}%" if high == 100 else f"{variable.get()}pt")
        self.settings_control_rows.append({
            "kind": "scale",
            "row": row,
            "label": label_widget,
            "control": scale,
            "value": value_label,
        })


    def _style_native_controls(self):
        self.overlay_ttk_style.configure(
            "Overlay.Vertical.TScrollbar",
            troughcolor=self.theme["settings"],
            background=self.theme["button"],
            bordercolor=self.theme["settings"],
            darkcolor=self.theme["button"],
            lightcolor=self.theme["button"],
            arrowcolor=self.theme["text"],
            relief="flat",
        )
        self.root.option_add("*TCombobox*Listbox.background", self.theme["button"])
        self.root.option_add("*TCombobox*Listbox.foreground", self.theme["text"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", self.theme["button-active"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", self.theme["text"])
        self.root.option_add("*TCombobox*Listbox.font", (self.theme["ui-font-family"], 10))

        self.overlay_ttk_style.configure(
            "Overlay.TCombobox",
            fieldbackground=self.theme["button"],
            background=self.theme["button"],
            foreground=self.theme["text"],
            bordercolor=self.theme["border"],
            lightcolor=self.theme["border"],
            darkcolor=self.theme["border"],
            arrowcolor=self.theme["text"],
            padding=8,
            font=(self.theme['ui-font-family'], 10),
        )
        self.overlay_ttk_style.map(
            "Overlay.TCombobox",
            fieldbackground=[("readonly", self.theme["button"])],
            foreground=[("readonly", self.theme["text"])],
            selectbackground=[("readonly", self.theme["button"])],
            selectforeground=[("readonly", self.theme["text"])],
        )
        if hasattr(self, 'settings_checkbuttons'):
            self._style_checkbuttons()

    def _style_checkbuttons(self):
        # Native indicators vary by Windows theme. These small local images
        # keep checked/unchecked states legible in both overlay palettes.
        size = max(18, round(self.root.winfo_fpixels('1p') * 15))
        images = []
        for selected in (False, True):
            scale = 3
            image = Image.new('RGB', ((size + 10) * scale, size * scale), str(self.theme['card']))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((scale, scale, (size - 1) * scale, (size - 1) * scale),
                radius=4 * scale, fill=str(self.theme['confirm-active'] if selected else self.theme['button']),
                outline=str(self.theme['focus'] if selected else self.theme['border']), width=scale)
            if selected:
                draw.line([(size * .25 * scale, size * .50 * scale),
                           (size * .43 * scale, size * .68 * scale),
                           (size * .76 * scale, size * .32 * scale)],
                          fill=str(self.theme['text']), width=2 * scale, joint='curve')
            images.append(ImageTk.PhotoImage(image.resize((size + 10, size), Image.Resampling.LANCZOS), master=self.root))
        self.checkbox_images = tuple(images)
        for check in self.settings_checkbuttons:
            check.configure(image=images[0], selectimage=images[1])


    def _font_row(self, parent) -> None:
        row = self._widget(tk.Frame, parent, bg=self.theme["card"])
        row.pack(fill="x", pady=(4, 7))
        row.grid_columnconfigure(1, weight=1)
        label_widget = self._widget(tk.Label,
            row,
            text=self.tr('native.font'),
            bg=self.theme["card"],
            fg=self.theme["text"],
            anchor="w",
            font=(self.theme["ui-font-family"], 10),
        )
        chooser = ttk.Combobox(
            row,
            textvariable=self.font_family_var,
            values=self.available_font_families,
            state="readonly",
            height=14,
            width=1,
            style="Overlay.TCombobox",
        )
        chooser.bind("<<ComboboxSelected>>", lambda _event: self._apply_settings())
        trailing_space = self._widget(tk.Label,
            row, text="", bg=self.theme["card"], width=5, font=(self.theme["ui-font-family"], 10)
        )
        self.settings_control_rows.append({
            "kind": "field",
            "row": row,
            "label": label_widget,
            "control": chooser,
            "trailing": trailing_space,
        })


    def apply_spelling_settings(self, values):
        """Consume the authorized account snapshot delivered by the native SSE/state flow."""
        if values is None or values == self.spelling_settings:
            return
        refresh_catalog = values['dictionaries_generation'] != self.spelling_settings['dictionaries_generation']
        self.spelling_settings = dict(values)
        self.spellcheck_var.set(values['enabled'])
        self._schedule_spellcheck()
        if not values['enabled']:
            self.translation.tag_remove('spell_error', '1.0', 'end')
        if refresh_catalog:
            self._refresh_dictionaries()


    def _dictionary_language(self):
        return self.spelling_settings['language'] or (self.controller.entry or {}).get('target_locale', '')


    def _effective_dictionary(self):
        return resolve_language(self._dictionary_language(), self.dictionaries)


    def _refresh_dictionaries(self):
        if self.controller.closed:
            return
        if self.dictionaries_loading:
            self.dictionaries_pending = True
            return
        self.dictionary_generation += 1
        generation = self.dictionary_generation
        self.dictionaries_loading = True
        def worker():
            try:
                dictionaries = installed_dictionaries()
                available = True
            except OSError:
                dictionaries, available = (), False
            self.controller.dispatch(lambda: self._dictionaries_loaded(generation, available, dictionaries))
        threading.Thread(target=worker, daemon=True, name='ScriptNekoDictionaries').start()


    def _dictionaries_loaded(self, generation, available, dictionaries):
        if self.controller.closed or generation != self.dictionary_generation:
            return
        self.dictionaries_loading = False
        self.dictionaries_available = available
        self.dictionaries = dictionaries
        self._schedule_spellcheck()
        if self.dictionaries_pending:
            self.dictionaries_pending = False
            self._refresh_dictionaries()


    @staticmethod
    def _valid_color(value, fallback: str) -> str:
        value = str(value or "")
        return value if re.fullmatch(r"#[0-9A-Fa-f]{6}", value) else fallback


    @staticmethod
    def _contrast_color(value: str) -> str:
        red, green, blue = (int(value[index:index + 2], 16) for index in (1, 3, 5))
        return "#101318" if red * 299 + green * 587 + blue * 114 > 145000 else "#ffffff"


    def _color_row(self, parent, label: str, variable: tk.StringVar) -> None:
        row = self._widget(tk.Frame, parent, bg=self.theme["card"])
        row.pack(fill="x", pady=(4, 7))
        row.grid_columnconfigure(1, weight=1)
        label_widget = self._widget(tk.Label,
            row,
            text=label,
            bg=self.theme["card"],
            fg=self.theme["text"],
            anchor="w",
            font=(self.theme["ui-font-family"], 10),
        )
        swatch = self._widget(RoundedButton,
            row,
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
            cursor="hand2",
            outline=self.theme['border'],
            font=(self.theme['ui-font-family'], 10),
            command=lambda: self._choose_color(label, variable),
        )
        trailing_space = self._widget(tk.Label,
            row, text="", bg=self.theme["card"], width=5, font=(self.theme["ui-font-family"], 10)
        )
        self.settings_control_rows.append({
            "kind": "field",
            "row": row,
            "label": label_widget,
            "control": swatch,
            "trailing": trailing_space,
        })

        def refresh(*_args) -> None:
            color = self._valid_color(variable.get(), self.theme["text"])
            swatch.configure(
                text=color.upper(),
                bg=color,
                fg=self._contrast_color(color),
                activebackground=color,
                activeforeground=self._contrast_color(color),
            )

        variable.trace_add("write", refresh)
        refresh()


    def _choose_color(self, label: str, variable: tk.StringVar) -> None:
        chosen = colorchooser.askcolor(
            color=variable.get(),
            parent=self.root,
            title=label,
        )[1]
        if chosen:
            variable.set(chosen)
            self._apply_settings()


    def _settings_content_changed(self, _event=None) -> None:
        self._theme_configure(self.settings_canvas, scrollregion=self.settings_canvas.bbox("all"))


    def _settings_canvas_resized(self, event) -> None:
        width = max(1, event.width)
        self.settings_canvas.itemconfigure(self.settings_canvas_window, width=width)
        self._layout_settings_sections(width)


    def _fit_settings_title(self, event=None) -> None:
        width = event.width if event else self.settings_toolbar.winfo_width()
        if width <= 1:
            return
        # Measure the actual localized button first. Keep wrapped headings
        # above the scrolling settings instead of cropping them to 48 px.
        scale = min(self.ui_scale, max(1, width / 340))
        family = self.theme['ui-font-family']
        self._theme_configure(self.settings_done_button, font=(family, -round(13 * scale), 'bold'))
        available = max(1, width - self.settings_done_button.winfo_reqwidth() - 12)
        self._theme_configure(self.settings_title, wraplength=available, justify='left',
                              font=(family, -round((14 if width < 340 else 17) * scale), 'bold'))
        height = max(48, self.settings_title.winfo_reqheight(), self.settings_done_button.winfo_reqheight() + 8)
        if height != self.settings_toolbar.winfo_reqheight():
            self.settings_toolbar.configure(height=height)

    def _layout_settings_sections(self, width: int) -> None:
        if not hasattr(self, "settings_cards"):
            return
        if hasattr(self, 'theme_refresh'):
            # The content frame reserves 8 px and each horizontal button has a 4 px gap.
            stacked = width - 8 < self.theme_refresh.winfo_reqwidth() + self.theme_reset.winfo_reqwidth() + 8
            for button in (self.theme_refresh, self.theme_reset):
                button.pack_configure(side='top' if stacked else 'left', fill='x' if stacked else 'none',
                                      padx=(0, 0 if stacked else 4), pady=2 if stacked else 0)
        columns = 2 if width >= 700 else 1
        for index, card in enumerate(self.settings_cards):
            card.grid(row=index // columns, column=index % columns, sticky="new", padx=(0 if index % columns == 0 else 8, 0), pady=(0, 10))
        for column in range(2):
            self.settings_cards_grid.grid_columnconfigure(column, weight=1 if column < columns else 0, minsize=0)
        control_width = max(160, (width - 42) // columns - 24)
        self._layout_settings_controls(control_width)


    def _settings_card(self, title: str):
        card = self._widget(RoundedPanel, self.settings_cards_grid,
            bg=self.theme['settings'], fill=self.theme['card'], outline=self.theme['border'],
            radius=12, padding=14)
        self.settings_cards.append(card)
        self._settings_heading(card.content, title, first=True)
        return card.content


    def _layout_settings_controls(self, width: int) -> None:
        # The typical overlay is 460–520 px wide. At that size a horizontal
        # label/control pair is cramped, so keep full-width stacked controls
        # until the window is genuinely wide.
        compact = width < 640 * self.ui_scale
        for check in self.settings_checkbuttons:
            check.configure(wraplength=max(100, width - 54))

        for item in self.settings_control_rows:
            label_widget = item["label"]
            control = item["control"]
            reserve = item['value'].winfo_reqwidth() + 8 if item['kind'] == 'scale' else 0
            label_widget.configure(width=0 if compact else 24,
                                   wraplength=max(64, width - reserve) if compact else 0)
            if item["kind"] == "scale":
                value = item["value"]
                if compact:
                    label_widget.grid(row=0, column=0, columnspan=2, sticky="w")
                    value.grid(row=0, column=2, sticky="e")
                    control.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(1, 0))
                else:
                    label_widget.grid(row=0, column=0, columnspan=1, sticky="w", padx=(0, 8))
                    control.grid(row=0, column=1, columnspan=1, sticky="ew")
                    value.grid(row=0, column=2, sticky="e", padx=(6, 0))
            elif compact:
                item["trailing"].grid_forget()
                label_widget.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
                control.grid(row=1, column=0, columnspan=3, sticky="ew")
            else:
                label_widget.grid(row=0, column=0, columnspan=1, sticky="w", padx=(0, 8))
                control.grid(row=0, column=1, columnspan=1, sticky="ew")
                item["trailing"].grid(row=0, column=2, sticky="e", padx=(6, 0))
        self.root.after_idle(self._settings_content_changed)


    def _settings_mousewheel(self, event) -> str:
        self.settings_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"


    def _bind_settings_mousewheel(self, widget) -> None:
        widget.bind("<MouseWheel>", self._settings_mousewheel, add="+")
        for child in widget.winfo_children():
            self._bind_settings_mousewheel(child)


    def _build_settings(self) -> None:
        self.settings_checkbuttons: list[tk.Checkbutton] = []
        self.settings_control_rows: list[dict] = []
        self.show_speaker_var = tk.BooleanVar(value=bool(self.settings["show_speaker"]))
        self.show_source_var = tk.BooleanVar(value=bool(self.settings["show_source"]))
        self.show_nav_var = tk.BooleanVar(value=bool(self.settings["show_navigation"]))
        self.show_copy_button_var = tk.BooleanVar(
            value=bool(self.settings.get("show_copy_button", True))
        )
        self.collapse_header_var = tk.BooleanVar(value=bool(self.settings["auto_hide_header"]))
        self.font_size_var = tk.IntVar(value=int(self.settings["font_size"]))
        self.available_font_families = tuple(sorted(
            {name for name in tkfont.families(self.root) if name and not name.startswith("@")},
            key=str.casefold,
        ))
        requested_font = str(self.settings.get("font_family") or "Segoe UI")
        installed_fonts = {name.casefold(): name for name in self.available_font_families}
        fallback_font = installed_fonts.get("segoe ui") or tkfont.nametofont(
            "TkDefaultFont"
        ).actual("family")
        self.font_family_var = tk.StringVar(
            value=installed_fonts.get(requested_font.casefold(), fallback_font)
        )
        self.background_opacity_var = tk.IntVar(value=int(self.settings["background_opacity"]))
        self.text_opacity_var = tk.IntVar(value=int(self.settings["text_opacity"]))
        self.window_opacity_var = tk.IntVar(value=int(self.settings["window_opacity"]))
        self.translation_color_var = tk.StringVar(
            value=self._valid_color(self.settings.get("translation_color"), self.theme["text"])
        )
        self.source_color_var = tk.StringVar(
            value=self._valid_color(self.settings.get("source_color"), self.theme["source"])
        )
        self.speaker_color_var = tk.StringVar(
            value=self._valid_color(self.settings.get("speaker_color"), self.theme["speaker"])
        )
        self.spellcheck_var = tk.BooleanVar(value=self.spelling_settings['enabled'])
        self.auto_expand_height_var = tk.BooleanVar(
            value=bool(self.settings.get("auto_expand_height", True))
        )

        if self.luna:
            from .luna_panel import LunaPanel
            self.luna_panel = LunaPanel(self)
        self.settings_cards_grid = self._widget(tk.Frame, self.settings_content, bg=self.theme["settings"])
        self.settings_cards_grid.pack(fill="x", pady=(8, 4))
        self.settings_cards = []
        panel = self._settings_card(self.tr('native.visibility'))
        self._check(panel, self.tr('native.speaker'), self.show_speaker_var).pack(fill="x", pady=1)
        self._check(panel, self.tr('native.source'), self.show_source_var).pack(fill="x", pady=1)
        self._check(panel, self.tr('native.navigationButtons'), self.show_nav_var).pack(fill="x", pady=1)
        self._check(
            panel,
            self.tr('native.copySourceButton'),
            self.show_copy_button_var,
        ).pack(fill="x", pady=1)

        panel = self._settings_card(self.tr('native.text'))
        self._font_row(panel)
        self._scale_row(panel, self.tr('native.textSize'), self.font_size_var, 10, 24)
        self._color_row(panel, self.tr('native.translationColor'), self.translation_color_var)
        self._color_row(panel, self.tr('native.sourceColor'), self.source_color_var)
        self._color_row(panel, self.tr('native.speakerColor'), self.speaker_color_var)

        panel = self._settings_card(self.tr('native.opacity'))
        self._scale_row(panel, self.tr('native.windowOpacity'), self.window_opacity_var, 40, 100)
        self._scale_row(panel, self.tr('native.backgroundOpacity'), self.background_opacity_var, 0, 100)
        self._scale_row(panel, self.tr('native.textOpacity'), self.text_opacity_var, 20, 100)

        panel = self._settings_card(self.tr('native.behavior'))
        self._check(
            panel,
            self.tr('native.autoExpand'),
            self.auto_expand_height_var,
        ).pack(fill="x", pady=1)
        self._check(
            panel,
            self.tr('native.autoHideHeader'),
            self.collapse_header_var,
        ).pack(fill="x", pady=1)
        self._native_theme_row(self.settings_content)
        self._style_checkbuttons()
        # Give controls a valid initial layout even while the settings canvas
        # is still hidden; its real width will trigger a second responsive pass.
        self._layout_settings_sections(360)


    def _apply_settings(self, save: bool = True) -> None:
        self._invalidate_native_drag()
        self.settings.update({
            "show_speaker": self.show_speaker_var.get(),
            "show_source": self.show_source_var.get(),
            "show_navigation": self.show_nav_var.get(),
            "show_copy_button": self.show_copy_button_var.get(),
            "auto_hide_header": self.collapse_header_var.get(),
            "font_size": self.font_size_var.get(),
            "font_family": self.font_family_var.get(),
            "background_opacity": self.background_opacity_var.get(),
            "text_opacity": self.text_opacity_var.get(),
            "window_opacity": self.window_opacity_var.get(),
            "translation_color": self.translation_color_var.get(),
            "source_color": self.source_color_var.get(),
            "speaker_color": self.speaker_color_var.get(),
            "auto_expand_height": self.auto_expand_height_var.get(),
        })
        self._apply_layer_opacity()
        self._theme_configure(self.translation,
            font=(self.font_family_var.get(), self.font_size_var.get()),
            fg=self.translation_color_var.get(),
            insertbackground=self.translation_color_var.get(),
        )
        self._theme_configure(self.speaker_label, fg=self.speaker_color_var.get())
        self._fit_header()
        if self.spellcheck_var.get():
            self._schedule_spellcheck()
        else:
            if self.spellcheck_after_id:
                try:
                    self.root.after_cancel(self.spellcheck_after_id)
                except tk.TclError:
                    pass
                self.spellcheck_after_id = None
            self.translation.tag_remove("spell_error", "1.0", "end")

        for widget in (self.prev_button, self.speaker_label, self.counter_label, self.next_button):
            widget.pack_forget()
        nav_state = "normal" if self.show_nav_var.get() else "disabled"
        if self.show_nav_var.get():
            self.prev_button.pack(side="left", padx=(0, 2))
            self.next_button.pack(side="left", padx=(0, 6))
            self.counter_label.pack(side="right", padx=(3, 5))
        if self.show_speaker_var.get():
            self.speaker_label.pack(side="left", fill="x", expand=True, padx=(7, 3))
        self._theme_configure(self.prev_button, state=nav_state)
        self._theme_configure(self.next_button, state=nav_state)
        self.source_copy_hovered = False
        self._theme_configure(self.source_copy_button,
            fg=self.theme['copy-background'],
            disabledforeground=self.theme['muted'],
            bg=KEY_COLOR,
            outline=KEY_COLOR,
            activebackground=self.theme['copy-background'],
            activeforeground=self.theme['copy-icon'],
            cursor="hand2",
        )
        self.source_copy_button.pack_forget()
        if self.show_copy_button_var.get():
            self.source_copy_button.pack(
                side="right", anchor="n", padx=(5, 0), before=self.source_label
            )
        else:
            self.source_shield_press = None
        if self.show_source_var.get():
            if not self.source_container.winfo_ismapped():
                self.source_container.pack(
                    fill="x", pady=(0, 10), before=self.translation_container
                )
        else:
            self.source_container.pack_forget()
        self._schedule_text_render()

        if not self.collapse_header_var.get():
            self._expand_header()
        elif save and not self.settings_visible:
            self.root.after(350, self._collapse_header)
        if save:
            self._schedule_settings_save()
        self.root.after_idle(self._sync_layers)


    def _apply_layer_opacity(self):
        whole = max(0.4, min(1.0, self.window_opacity_var.get() / 100))
        backdrop_alpha = max(0.0, min(1.0, self.background_opacity_var.get() / 100)) * whole
        # Separate text opacity retains crisp text over a translucent backdrop.
        text_alpha = max(0.2, min(1.0, self.text_opacity_var.get() / 100))
        self.backdrop.attributes('-alpha', backdrop_alpha if self._layers_ready else 0.0)
        self.root.attributes('-alpha', text_alpha if self._layers_ready else 0.0)
        self.header_window.attributes('-alpha', text_alpha if self._layers_ready and self.header_expanded else 0.0)
        self.source_divider_window.attributes('-alpha', .5 * text_alpha if self._layers_ready else 0.0)

    def _make_backdrop_click_through(self):
        make_click_through(self.backdrop.winfo_id())
        make_click_through(self.source_divider_window.winfo_id())

    def _sync_layers(self, _event=None) -> None:
        # Tk propagates child Configure events through the root bind tag. A
        # canvas/image layout must not recursively move every native helper.
        if _event is not None and _event.widget is not self.root:
            return
        if not self._layers_ready or not self.root.winfo_exists() or self.root.state() == 'withdrawn':
            return
        try:
            size = (self.root.winfo_width(), self.root.winfo_height())
            if self.native_drag_group is not None:
                if size == self.native_drag_size:
                    # Root and every mapped layer have already moved in the
                    # same native transaction. Queued Tk Configure callbacks
                    # must not move the layers one at a time afterwards.
                    return
                self._invalidate_native_drag()
            # Tk's -20 offset anchors from the right/bottom screen edge;
            # +-20 denotes an absolute negative desktop coordinate.
            geometry = f"{size[0]}x{size[1]}+{self.root.winfo_x()}+{self.root.winfo_y()}"
            self._helper_geometry(self.backdrop, geometry)
            helper_just_shown = self._map_helper(self.backdrop)
            # Moving changes no pixels inside either text layer. Keep their
            # PhotoImages instead of invoking GDI and rebuilding them on drag.
            if size != self.layer_size:
                self.layer_size = size
                self._schedule_text_render()
            self._position_header()
            helper_just_shown |= self._map_helper(self.header_window)
            if not self.drag_surfaces_suspended:
                self._position_resize_windows()
                for resize_window in self.resize_windows.values():
                    helper_just_shown |= self._map_helper(resize_window)
            if self.translation_container.winfo_ismapped() and not self.settings_visible:
                shield_width = max(1, self.translation_container.winfo_width())
                shield_height = max(1, self.translation_container.winfo_height())
                shield_x = self.translation_container.winfo_rootx()
                shield_y = self.translation_container.winfo_rooty()
                self._helper_geometry(self.input_shield,
                    f"{shield_width}x{shield_height}+{shield_x}+{shield_y}")
                helper_just_shown |= self._map_helper(self.input_shield)
            elif self.input_shield.state() != "withdrawn":
                self.input_shield.withdraw()
            if self.source_container.winfo_ismapped() and not self.settings_visible:
                source_width = max(1, self.source_container.winfo_width())
                source_height = max(1, self.source_container.winfo_height())
                source_x = self.source_container.winfo_rootx()
                source_y = self.source_container.winfo_rooty()
                self._helper_geometry(self.source_shield,
                    f"{source_width}x{source_height}+{source_x}+{source_y}")
                helper_just_shown |= self._map_helper(self.source_shield)
                divider_width = max(1, self.source_divider.winfo_width())
                divider_x = self.source_divider.winfo_rootx()
                divider_y = self.source_divider.winfo_rooty()
                self._helper_geometry(self.source_divider_window,
                    f'{divider_width}x1+{divider_x}+{divider_y}')
                helper_just_shown |= self._map_helper(self.source_divider_window)
            elif self.source_shield.state() != "withdrawn":
                self.source_shield.withdraw()
                self.source_divider_window.withdraw()
            if helper_just_shown:
                self.root.after_idle(self._finish_helper_layout)
            if geometry != self.layer_geometry:
                self.layer_geometry = geometry
                self._schedule_settings_save()
        except tk.TclError:
            return


    def _finish_helper_layout(self) -> None:
        """Reposition freshly mapped helper windows, then set z-order once."""
        self._sync_layers()
        self._raise_layers()

    def _helper_geometry(self, window, geometry: str) -> None:
        if self.helper_geometries.get(window) == geometry and window.geometry() == geometry:
            return
        window.geometry(geometry)
        self.helper_geometries[window] = geometry

    def _map_helper(self, window):
        if window.state() != 'withdrawn':
            return False
        # Geometry must be requested before the first map. Windows otherwise
        # keeps the initial (0,0) placement even when our requested cache differs.
        window.deiconify()
        return window.state() != 'withdrawn'


    def _position_header(self) -> None:
        width = max(120, self.root.winfo_width())
        height = self.HEADER_HEIGHT if self.header_expanded else self.COLLAPSED_HEADER_HEIGHT
        x = self.root.winfo_x()
        # Keep the lower edge at the same point.  Opening the controls therefore
        # uses space above the overlay and never reflows the dialogue widgets.
        y = self.root.winfo_y() - (height - self.COLLAPSED_HEADER_HEIGHT)
        self._helper_geometry(self.header_window, f"{width}x{height}+{x}+{y}")


    def _position_resize_windows(self) -> None:
        x = self.root.winfo_x()
        y = self.root.winfo_y()
        width = max(1, self.root.winfo_width())
        height = max(1, self.root.winfo_height())
        edge = 5
        corner = 8
        geometries = {
            "n": (x + corner, y, max(1, width - 2 * corner), edge),
            "s": (x + corner, y + height - edge, max(1, width - 2 * corner), edge),
            "w": (x, y + corner, edge, max(1, height - 2 * corner)),
            "e": (x + width - edge, y + corner, edge, max(1, height - 2 * corner)),
            "nw": (x, y, corner, corner),
            "ne": (x + width - corner, y, corner, corner),
            "sw": (x, y + height - corner, corner, corner),
            "se": (x + width - corner, y + height - corner, corner, corner),
        }
        for direction, (left, top, item_width, item_height) in geometries.items():
            self._helper_geometry(self.resize_windows[direction],
                f"{item_width}x{item_height}+{left}+{top}")


    def _raise_layers(self) -> None:
        """Maintain backdrop < hit shields < text < divider < floating header."""
        try:
            for resize_window in self.resize_windows.values():
                resize_window.lift(self.backdrop)
            self.input_shield.lift(self.backdrop)
            self.source_shield.lift(self.backdrop)
            self.root.lift()
            self.source_divider_window.lift(self.root)
            self.header_window.lift(self.root)
        except tk.TclError:
            pass


    def _shield_text_index(self, event) -> str:
        return self.translation.index(f"@{max(0, event.x)},{max(0, event.y)}")


    def _shield_button_press(self, event) -> str:
        if self.luna and self.luna_inline.begin():
            if not self.edit_mode or self.controller.screen is None:
                return "break"
        self._enter_edit_mode()
        index = self._shield_text_index(event)
        self.shield_selection_anchor = index
        self.translation.tag_remove("sel", "1.0", "end")
        self.translation.mark_set("insert", index)
        self.translation.focus_force()
        self._raise_layers()
        return "break"


    def _display_button_press(self, event) -> str:
        if self.luna:
            return self._shield_button_press(event)
        self._enter_edit_mode()
        index = self.translation.index(f"@{max(0, event.x)},{max(0, event.y)}")
        self.translation.tag_remove("sel", "1.0", "end")
        self.translation.mark_set("insert", index)
        self.translation.focus_force()
        return "break"


    def _show_more_text(self, _event=None) -> str:
        if self.luna and self.luna_inline.begin():
            return "break"
        self._enter_edit_mode()
        self.translation.focus_force()
        self.translation.see("end")
        return "break"


    def _enter_edit_mode(self, _event=None) -> None:
        if self.settings_visible:
            return
        self.edit_mode = True
        if self.luna:
            self.luna_inline.editing(True)
        self.translation_display.place_forget()
        self.more_text_indicator.place_forget()
        # ClearType is safe on a solid editor surface and remains crisp while
        # typing.  Transparent preview mode uses the grayscale renderer below.
        self._theme_configure(self.translation, bg=self.theme["background"])


    def _leave_edit_mode(self, _event=None) -> None:
        self.root.after(120, self.luna_inline.blur if self.luna else self._finish_edit_mode)


    def _finish_edit_mode(self) -> None:
        try:
            if self.root.focus_get() == self.translation:
                return
            self.edit_mode = False
            if self.luna:
                self.luna_inline.editing(False)
            self._theme_configure(self.translation, bg=KEY_COLOR)
            if self.translation_container.winfo_ismapped():
                self.translation_display.place(x=0, y=0, relwidth=1, relheight=1)
                self.translation_display.tk.call("raise", self.translation_display._w)
            self._schedule_text_render()
        except tk.TclError:
            return


    def _schedule_text_render(self) -> None:
        if self.render_after_id:
            return
        # Coalesce invalidations without indefinitely postponing a frame during
        # sustained resize/input. The callback consumes the newest live content.
        self.render_after_id = self.root.after(16, self._render_text_layers)


    def _scroll_source(self, event) -> str:
        step = max(1, round((self.font_size_var.get() - 3) * self.root.winfo_fpixels('1p')))
        position = self.source_scroll + (-step if event.delta > 0 else step)
        position = min(self.source_scroll_limit, max(0, position))
        if position != self.source_scroll:
            self.source_scroll = position
            self._schedule_text_render()
        return "break"

    def _source_viewport(self) -> int:
        # Source divider + its top margin (13), gap (10), target bottom (6).
        available = max(1, self.body.winfo_height() - 29)
        line = int(self.root.tk.call('font', 'metrics', self.translation.cget('font'), '-linespace'))
        reserve = line + 2 * (self.theme['text-padding'] + 1)
        return max(1, min(available * 3 // 5, available - reserve))

    def _render_text_layers(self) -> None:
        self.render_after_id = None
        try:
            if not self.body.winfo_ismapped():
                return
            points_to_pixels = float(self.root.winfo_fpixels("1p"))
            font_size = self.font_size_var.get()

            if self.show_source_var.get():
                source_width = max(1, self.source_label.winfo_width())
                viewport = self._source_viewport()
                source_result = _render_grayscale_text(
                    self.source_text,
                    source_width,
                    round(max(9, font_size - 3) * points_to_pixels),
                    self.source_color_var.get(),
                    max_height=viewport,
                    scroll_y=self.source_scroll,
                    padding=3,
                    font_family=self.font_family_var.get(),
                )
                if source_result:
                    source_ppm, source_height, overflow = source_result
                    self.source_scroll_limit = max(0, source_height - viewport)
                    self.source_scroll = min(self.source_scroll, self.source_scroll_limit)
                    # Limit the copy button's request too, including after a DPI change.
                    button = self.source_copy_button.winfo_reqheight() if self.show_copy_button_var.get() else 0
                    self.source_text_body.configure(height=min(viewport, max(source_height, button)))
                    self.source_photo = tk.PhotoImage(data=source_ppm, format="PPM")
                    self._theme_configure(self.source_label,
                        image=self.source_photo,
                        width=source_width,
                        height=min(source_height, viewport),
                    )
                    if overflow:
                        thumb = min(viewport, max(8, viewport * viewport // source_height))
                        y = (viewport - thumb) * self.source_scroll // self.source_scroll_limit
                        self.source_scroll_thumb.configure(bg=self.source_color_var.get())
                        self.source_scroll_thumb.place(relx=1, anchor='ne', y=y, height=thumb)
                        self.source_scroll_thumb.lift()
                    else:
                        self.source_scroll_thumb.place_forget()

            target_width = max(1, self.translation_container.winfo_width())
            target_height = max(1, self.translation_container.winfo_height())
            target_result = _render_grayscale_text(
                self.luna_inline.text() if self.luna else self.text(),
                target_width,
                round(font_size * points_to_pixels),
                self.translation_color_var.get(),
                height=target_height,
                padding=self.theme["text-padding"],
                font_family=self.font_family_var.get(),
            )
            if target_result:
                target_ppm, rendered_target_height, target_overflow = target_result
                self.translation_photo = tk.PhotoImage(data=target_ppm, format="PPM")
                self.translation_display.delete("all")
                self.translation_display.create_image(
                    0, 0, image=self.translation_photo, anchor="nw"
                )
                if (
                    target_overflow
                    and self.auto_expand_height_var.get()
                    and not self.settings_visible
                ):
                    missing_height = max(0, rendered_target_height - target_height)
                    if missing_height:
                        current_height = self.root.winfo_height()
                        max_height = max(
                            current_height,
                            self.root.winfo_screenheight() - max(0, self.root.winfo_y()) - 8,
                        )
                        new_height = min(max_height, current_height + missing_height)
                        if new_height > current_height:
                            self.root.geometry(
                                f"{self.root.winfo_width()}x{new_height}"
                                f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
                            )
                if target_overflow and not self.edit_mode:
                    self.more_text_indicator.place(
                        relx=1,
                        rely=1,
                        x=-7,
                        y=-7,
                        anchor="se",
                    )
                    self.more_text_indicator.tk.call(
                        "raise", self.more_text_indicator._w
                    )
                else:
                    self.more_text_indicator.place_forget()
                if self.controller.loaded:
                    self.startup.mark('first_text_rendered')
        except (tk.TclError, ValueError, OSError):
            return


    @staticmethod
    def _utf16_offset_to_python(text: str, offset: int) -> int:
        units = 0
        for index, character in enumerate(text):
            if units >= offset:
                return index
            units += 2 if ord(character) > 0xFFFF else 1
        return len(text)


    def _schedule_spellcheck(self) -> None:
        self.spellcheck_generation += 1
        self.translation.tag_remove('spell_error', '1.0', 'end')
        if self.spellcheck_after_id:
            try:
                self.root.after_cancel(self.spellcheck_after_id)
            except tk.TclError:
                pass
        self.spellcheck_after_id = None
        if not self.spellcheck_var.get():
            self.spellcheck_pending = False
            return
        self.spellcheck_after_id = self.root.after(420, self._run_spellcheck)


    def _run_spellcheck(self) -> None:
        self.spellcheck_after_id = None
        content = self.translation.get("1.0", "end-1c")
        if not content.strip() or not self.spellcheck_var.get():
            self.translation.tag_remove("spell_error", "1.0", "end")
            return
        language = self._effective_dictionary()
        if not language:
            return
        if self.spellcheck_running:
            self.spellcheck_pending = True
            return
        generation = self.spellcheck_generation
        self.spellcheck_running = True
        self.spellcheck_pending = False
        def worker() -> None:
            try:
                ranges, available = check_text(content, language), True
            except (OSError, ValueError):
                ranges, available = (), False
            self.controller.dispatch(lambda: self._spellcheck_finished(generation, content, language, available, ranges))
        threading.Thread(target=worker, daemon=True, name='ScriptNekoSpelling').start()


    def _spellcheck_finished(self, generation, content, language, available, ranges):
        self.spellcheck_running = False
        if self.controller.closed:
            return
        current = (generation == self.spellcheck_generation
                   and language == self._effective_dictionary()
                   and content == self.translation.get('1.0', 'end-1c'))
        if current:
            self._apply_spellcheck_result(content, available, ranges)
        # At most one check runs; a burst coalesces into the latest text. An
        # already scheduled debounce remains intact, so completion cannot push
        # a user's pending check further into the future.
        if self.spellcheck_pending and self.spellcheck_after_id is None and self.spellcheck_var.get():
            self.spellcheck_pending = False
            self.spellcheck_after_id = self.root.after(0, self._run_spellcheck)


    def _apply_spellcheck_result(
        self,
        checked_content: str,
        available: bool,
        ranges: list[tuple[int, int]],
    ) -> None:
        if not self.spellcheck_var.get():
            return
        if self.translation.get("1.0", "end-1c") != checked_content:
            self._schedule_spellcheck()
            return
        self.translation.tag_remove("spell_error", "1.0", "end")
        if not available:
            self._set_status(self.tr('native.dictionaryUnavailable'))
            return

        ignored_spans = [
            match.span()
            for match in re.finditer(r"\\\S+|\[[^\]]*\]", checked_content)
        ]
        for utf16_start, utf16_length in ranges:
            start = self._utf16_offset_to_python(checked_content, utf16_start)
            end = self._utf16_offset_to_python(
                checked_content, utf16_start + utf16_length
            )
            if start >= end or not any(character.isalpha() for character in checked_content[start:end]):
                continue
            if any(start < ignored_end and end > ignored_start for ignored_start, ignored_end in ignored_spans):
                continue
            self.translation.tag_add(
                "spell_error",
                f"1.0 + {start} chars",
                f"1.0 + {end} chars",
            )


    def _shield_drag(self, event) -> str:
        if self.shield_selection_anchor is not None:
            index = self._shield_text_index(event)
            self.translation.tag_remove("sel", "1.0", "end")
            if index != self.shield_selection_anchor:
                self.translation.tag_add("sel", self.shield_selection_anchor, index)
            self.translation.mark_set("insert", index)
        return "break"


    def _shield_button_release(self, _event) -> str:
        self.shield_selection_anchor = None
        return "break"


    def _shield_mousewheel(self, event) -> str:
        if self.luna and self.luna_inline.begin():
            if not self.edit_mode:
                return "break"
        else:
            self._enter_edit_mode()
            self.translation.focus_force()
        self.translation.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"


    def _start_drag(self, event) -> None:
        self._finish_drag()
        self.native_drag_failed = False
        self.drag_origin = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _invalidate_native_drag(self):
        self.native_drag_group = None
        self.native_drag_base = None
        self.native_drag_size = None

    def _finish_drag(self, _event=None) -> None:
        self.drag_origin = None
        if self.luna:
            self.luna_inline.hide_region()
        self._invalidate_native_drag()
        if not self.drag_surfaces_suspended:
            return
        self.drag_surfaces_suspended = False
        self._sync_layers()
        self._raise_layers()
        self._schedule_settings_save()


    def _drag(self, event) -> None:
        if not self.drag_origin:
            return
        if not self.drag_surfaces_suspended:
            if self.luna:
                self.luna_inline.show_region()
            # Hit zones cannot resize during an active move gesture. Moving
            # eight separate transparent HWNDs per motion was the main drag
            # cost; restore them once at the final position on release.
            self.drag_surfaces_suspended = True
            if self.config_after_id:
                self.root.after_cancel(self.config_after_id)
                self.config_after_id = None
            for resize_window in self.resize_windows.values():
                resize_window.withdraw()
        px, py, wx, wy = self.drag_origin
        x, y = wx + event.x_root - px, wy + event.y_root - py
        if not self.native_drag_failed:
            try:
                if self.native_drag_group is None:
                    # Capture native wrapper rectangles, not Tk client offsets;
                    # all visible surfaces, including the text root, belong to
                    # ONE position transaction for each mouse motion.
                    self._sync_layers()
                    widgets = [self.root, self.backdrop, self.header_window,
                               self.input_shield, self.source_shield, self.source_divider_window]
                    widgets = [widget for widget in widgets if widget.state() != 'withdrawn']
                    self.native_drag_group = NativeWindowGroup.capture(widgets)
                    self.native_drag_base = (self.root.winfo_x(), self.root.winfo_y())
                    self.native_drag_size = (self.root.winfo_width(), self.root.winfo_height())
                dx, dy = x - self.native_drag_base[0], y - self.native_drag_base[1]
                self.native_drag_group.move(dx, dy)
                for member in self.native_drag_group.members:
                    if member.widget is not self.root:
                        self.helper_geometries[member.widget] = (
                            f'{member.width}x{member.height}+{member.x + dx}+{member.y + dy}')
                return
            except WindowGroupError:
                # A failed native batch must not leave requested rectangles in
                # the geometry cache or split layers on the next frame.
                self._invalidate_native_drag()
                self.helper_geometries.clear()
                self.native_drag_failed = True
        self.root.geometry(f"+{x}+{y}")
        if self.native_drag_failed:
            self.root.after_idle(self._sync_layers)


    def _start_resize(self, event, direction: str = "se") -> None:
        self.resize_origin = (
            event.x_root,
            event.y_root,
            self.root.winfo_x(),
            self.root.winfo_y(),
            self.root.winfo_width(),
            self.root.winfo_height(),
            direction,
        )


    def _resize(self, event) -> None:
        if not self.resize_origin:
            return
        px, py, window_x, window_y, width, height, direction = self.resize_origin
        dx, dy = event.x_root - px, event.y_root - py
        new_x, new_y, new_width, new_height = window_x, window_y, width, height
        if "e" in direction:
            new_width = max(300, width + dx)
        if "s" in direction:
            new_height = max(self.SETTINGS_MIN_HEIGHT if self.settings_visible else 150, height + dy)
        if "w" in direction:
            new_width = max(300, width - dx)
            new_x = window_x + width - new_width
        if "n" in direction:
            new_height = max(self.SETTINGS_MIN_HEIGHT if self.settings_visible else 150, height - dy)
            new_y = window_y + height - new_height
        self.root.geometry(f"{new_width}x{new_height}+{new_x}+{new_y}")


    def _header_enter(self, _event=None) -> None:
        if self.drag_surfaces_suspended:
            return
        if self.collapse_header_var.get():
            self.header_pointer_left_at = None
            self._expand_header()


    def _header_leave(self, _event=None) -> None:
        if self.drag_surfaces_suspended:
            return
        if self.collapse_header_var.get() and not self.settings_visible:
            self.root.after(450, self._collapse_header)


    def _watch_header_pointer(self) -> None:
        """Reveal a fully transparent collapsed header without hover events."""
        try:
            if self.hidden:
                self.root.after(500, self._watch_header_pointer)
                return
            if self.drag_surfaces_suspended:
                self.root.after(40, self._watch_header_pointer)
                return
            pointer_x, pointer_y = self.root.winfo_pointerxy()
            self._update_source_copy_hover(pointer_x, pointer_y)
            if self.luna:
                self.luna_inline.pointer(pointer_x, pointer_y)
            if self.collapse_header_var.get() and not self.settings_visible:
                over_caption = (self.luna and self.luna_inline.live
                                and 0 <= pointer_x - self.root.winfo_rootx() < self.root.winfo_width()
                                and 0 <= pointer_y - self.root.winfo_rooty() < self.root.winfo_height())
                if self.header_expanded:
                    left = self.header_window.winfo_rootx()
                    top = self.header_window.winfo_rooty()
                    right = left + self.header_window.winfo_width()
                    bottom = top + self.header_window.winfo_height()
                    if over_caption or left <= pointer_x < right and top <= pointer_y < bottom:
                        self.header_pointer_left_at = None
                    elif self.header_pointer_left_at is None:
                        self.header_pointer_left_at = time.monotonic()
                    elif time.monotonic() - self.header_pointer_left_at >= 0.45:
                        self._collapse_header()
                else:
                    left = self.root.winfo_rootx()
                    top = self.root.winfo_rooty() - self.HEADER_REVEAL_ABOVE
                    right = left + self.root.winfo_width()
                    bottom = self.root.winfo_rooty() + self.HEADER_REVEAL_INSIDE
                    if over_caption or left <= pointer_x < right and top <= pointer_y < bottom:
                        self._expand_header()
            else:
                self.header_pointer_left_at = None
        except tk.TclError:
            return
        self.root.after(40, self._watch_header_pointer)


    def _collapse_header(self) -> None:
        if self.hidden or not self.collapse_header_var.get() or self.settings_visible or self.drag_surfaces_suspended:
            return
        try:
            pointer_x, pointer_y = self.root.winfo_pointerxy()
            if (self.luna and self.luna_inline.live
                    and 0 <= pointer_x - self.root.winfo_rootx() < self.root.winfo_width()
                    and 0 <= pointer_y - self.root.winfo_rooty() < self.root.winfo_height()):
                return
            widget = self.root.winfo_containing(pointer_x, pointer_y)
            if widget and (widget == self.header or str(widget).startswith(str(self.header))):
                return
        except tk.TclError:
            pass
        self.header_content.pack_forget()
        self.header_expanded = False
        self.header_pointer_left_at = None
        self.header_window.attributes("-alpha", 0.0)
        self._position_header()
        self._raise_layers()


    def _expand_header(self) -> None:
        if self.hidden or self.drag_surfaces_suspended:
            return
        if not self.header_content.winfo_ismapped():
            self.header_content.pack(fill="both", expand=True)
        self.header_expanded = True
        self.header_pointer_left_at = None
        text_alpha = max(0.2, min(1.0, self.text_opacity_var.get() / 100))
        self.header_window.attributes("-alpha", text_alpha)
        self._position_header()
        self._raise_layers()


    def toggle_settings(self) -> None:
        if self.luna:
            self.luna_inline.dismiss()
            self.luna_inline.hide_tip()
        self._invalidate_native_drag()
        self.settings_visible = not self.settings_visible
        # Keep scrollable preferences usable in a small overlay, then restore the editor height.
        if self.settings_visible:
            height = self.root.winfo_height()
            self._compact_height = height if height < self.SETTINGS_MIN_HEIGHT else None
            self.root.minsize(300, self.SETTINGS_MIN_HEIGHT)
        else:
            self.root.minsize(300, 150)
            if self._compact_height and self.root.winfo_height() == self.SETTINGS_MIN_HEIGHT:
                self.root.geometry(f'{self.root.winfo_width()}x{self._compact_height}')
            self._compact_height = None
        self._expand_header()
        if self.settings_visible:
            self.settings_frame.pack(fill="both", expand=True, padx=self.theme["content-padding"], pady=(4, 6), before=self.body)
            self.body.pack_forget()
        else:
            self.settings_frame.pack_forget()
            if self.luna:
                self.luna_panel.ocr.card.pack_forget()
            self.body.pack(
                fill="both",
                expand=True,
                padx=self.theme["content-padding"],
                pady=(14, 0),
                after=self.footer,
            )
            if not self.edit_mode:
                self.translation_display.place(x=0, y=0, relwidth=1, relheight=1)
                self.translation_display.tk.call("raise", self.translation_display._w)
                self._schedule_text_render()
            if self.collapse_header_var.get():
                self.root.after(350, self._collapse_header)
        self.root.after_idle(self._sync_layers)



    def text(self):
        return self.translation.get('1.0', 'end-1c')

    def replace_text(self, text, *, reset_undo=False):
        if self.luna:
            self.luna_inline.placeholder = None
        self.loading_text = True
        try:
            self.translation.configure(state='normal')
            self.translation.delete('1.0', 'end')
            self.translation.insert('1.0', text)
            if reset_undo:
                self.translation.edit_reset()
            self.translation.edit_modified(False)
        finally:
            self.loading_text = False
        self.changed()

    def present(self, incoming, index, total):
        self.startup.mark('first_state_received')
        self._speaker_name = str(incoming.get('speaker') or '')
        self._fit_speaker()
        source = incoming.get('source_text') or ''
        if source != self.source_text:
            self.source_scroll = 0
        self.source_text = source
        self._theme_configure(self.source_copy_button, state='normal' if self.source_text else 'disabled')
        self._counter = (index + 1, total)
        self._fit_header()
        self._theme_configure(self.prev_button, state='normal' if index > 0 else 'disabled')
        self._theme_configure(self.next_button, state='normal' if index + 1 < total else 'disabled')
        self.translation.configure(state='disabled' if not incoming or incoming.get('is_locked') else 'normal')
        self.changed()

    def status(self, text):
        self._set_status(text)

    def changed(self):
        self._schedule_text_render()
        self._schedule_spellcheck()

    def conflict(self, draft):
        return messagebox.askyesnocancel(self.tr('native.conflictTitle'),
            self.tr('native.conflictServer') + (draft['remote'].get('target_text') or '')[:4000]
            + self.tr('native.conflictLocal') + draft['content'][:4000]
            + self.tr('native.conflictActions'), parent=self.root)

    def _commit_translation(self, _event):
        if self.luna:
            self.controller.commit()
            return 'break'
        return self.save_now()

    def _text_modified(self, _event=None):
        if not self.translation.edit_modified():
            return
        self.translation.edit_modified(False)
        if not self.loading_text:
            self.controller.text_modified()

    def save_now(self):
        self.controller.save_now()

    def _header_step(self, delta):
        if self.luna and self.luna_inline.live and self.controller._history:
            self.luna_panel.jump(delta)
        else:
            self.navigate(delta)

    def navigate(self, delta):
        self.controller.navigate(delta)

    def hide(self):
        """Hide every native surface while keeping a draft-safe warm process."""
        if not self.warm_reopen:
            self.close()
            return
        if self.hidden or self.controller.closed:
            return
        if self.controller.dirty and self.controller.entry:
            draft = self.controller.drafts.edit(self.controller.entry, self.text())
            if not draft.get('remote'):
                self.controller.save_now()
        self._save_settings()
        self._withdraw_layers()
        self.hide_timer = self.root.after(self.WARM_IDLE_MS, self.close)

    def _withdraw_layers(self):
        if self.luna:
            self.luna_inline.hide_tip()
            self.luna_inline.hide_region()
        self.hidden = True
        self._layers_ready = False
        self.drag_origin = self.resize_origin = None
        self.drag_surfaces_suspended = False
        self._invalidate_native_drag()
        for window in (self.header_window, self.input_shield, self.source_shield,
                       self.source_divider_window, *self.resize_windows.values(), self.backdrop):
            window.withdraw()
        self.root.withdraw()

    def reopen(self, *, focus=True):
        if self.controller.closed or (self.luna and self.controller.ocr_selecting):
            return
        if not self.hidden:
            self._raise_layers()
            if focus:
                self.root.focus_force()
            return
        if self.hide_timer is not None:
            self.root.after_cancel(self.hide_timer)
            self.hide_timer = None
        self.hidden = False
        self.root.attributes('-alpha', 0.0)
        self.root.deiconify()
        self.root.update()
        if self.controller.closed or self.hidden:
            return
        self._layers_ready = True
        self._sync_layers()
        self.root.update_idletasks()
        self._sync_layers()
        self.root.update_idletasks()
        self._raise_layers()
        self._apply_layer_opacity()
        # State may have changed while all Tk surfaces were withdrawn; the
        # hidden render callback intentionally skipped painting those pixels.
        self._schedule_text_render()
        if focus:
            self.root.focus_force()

    def close(self):
        self.controller.close()

    def run(self):
        self.root.mainloop()

    def destroy(self):
        self._save_settings()
        # Render, hover, geometry and spellcheck timers belong to this Tcl
        # interpreter too. Destroying widgets alone leaves their commands queued.
        for timer in self.root.tk.call('after', 'info'):
            self.root.after_cancel(timer)
        helper_windows = [
            self.header_window,
            self.input_shield,
            self.source_shield,
            self.source_divider_window,
            *self.resize_windows.values(),
            self.backdrop,
        ]
        for window in helper_windows:
            try:
                window.destroy()
            except tk.TclError:
                pass
        try:
            self.root.destroy()
        finally:
            # Destroying layered windows emits Configure/FocusOut events. Their
            # bindings can schedule new work after the first cancellation pass.
            # Tcl survives the root widget: clear those timers before another Tk
            # interpreter pumps events and calls commands that no longer exist.
            for timer in self.root.tk.call('after', 'info'):
                self.root.after_cancel(timer)
