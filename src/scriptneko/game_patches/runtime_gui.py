"""Compact offline Tk patch installer. Filesystem writes belong to install.py."""
from __future__ import annotations

import base64
from hashlib import sha256
from pathlib import Path
from queue import Empty, Queue
import re
import struct
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .errors import PatchError
from .reader import checked_stream, load_release
from .runtime_strings import catalog
from .source_delivery import BRAND_RESOURCE_DIRECTORY, SOURCE_NAME, save_source


BACKGROUND = '#101322'
SURFACE = '#1b2035'
FIELD = '#242a43'
TEXT = '#f0edff'
MUTED = '#b5b5cf'
BORDER = '#373b59'
DEFAULT_ACCENT = '#9674ed'
_DEFAULT_COLORS = {'background': BACKGROUND, 'surface': SURFACE, 'field': FIELD,
                   'text': TEXT, 'muted': MUTED, 'border': BORDER,
                   'accent_text': '#ffffff'}


def error_message(error: BaseException, locale='en') -> str:
    """Never display an exception containing paths, plugin output or traceback."""
    copy = catalog(locale)
    if isinstance(error, PatchError) and error.code == 'source_changed' and error.differences:
        # Only bounded, validated game-relative names, never a system path.
        names = [name if len(name) <= 68 else '…' + name[-67:] for name in error.differences[:3]]
        if len(error.differences) > len(names):
            names.append('…')
        return copy['partial_repair'].format(count=len(error.differences)) + '\n' + '\n'.join(names)
    errors = copy['errors']
    return errors.get(getattr(error, 'code', 'unavailable'), errors['unavailable'])


def _color(value, fallback):
    return value if isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value) else fallback


def _mix(first, second, fraction):
    return '#' + ''.join(f'{round(int(first[index:index + 2], 16) * (1 - fraction) + int(second[index:index + 2], 16) * fraction):02x}'
                         for index in (1, 3, 5))


def _set_window_icon(root):
    """Use the same trusted artwork as the executable, never patch/game data."""
    directory = (Path(sys._MEIPASS) / BRAND_RESOURCE_DIRECTORY
                 if getattr(sys, 'frozen', False)
                 else Path(__file__).resolve().parents[3] / 'tools/launcher_assets')
    try:
        image = tk.PhotoImage(master=root, file=str(directory / 'scriptneko-icon.png'))
        root.iconphoto(True, image)
        # Tk keeps only the image name. Retain the object for the window's life.
        root._scriptneko_icon = image
    except (OSError, tk.TclError):
        pass
    if sys.platform == 'win32':
        try:
            root.iconbitmap(default=str(directory / 'scriptneko.ico'))
        except (OSError, tk.TclError):
            pass


class PatchInstaller:
    def __init__(self, root: tk.Tk, package_dir: Path, manifest: dict):
        self.root, self.package_dir, self.manifest = root, package_dir, manifest
        self.branding = manifest.get('branding', {})
        self.locale = manifest.get('locale', 'en')
        self.copy = catalog(self.locale)
        self.events: Queue = Queue()
        self.cancel_request, self.can_cancel = threading.Event(), threading.Event()
        self.busy = False
        self.operation = ''
        self.banner_image = None
        self.info_window = None
        self.notebook = None
        self.pages = {}
        self.folder = tk.StringVar(root)
        self.backup = tk.BooleanVar(root, value=True)
        self.status = tk.StringVar(root)
        self.detail = tk.StringVar(root)
        self.progress = tk.DoubleVar(root)
        self.accent = _color(self.branding.get('accent'), DEFAULT_ACCENT)
        overrides = self.branding.get('colors', {})
        self.colors = {key: _color(overrides.get(key), fallback) for key, fallback in _DEFAULT_COLORS.items()}
        self.colors['progress'] = _color(overrides.get('progress'), self.accent)
        self._layout()
        self.folder.trace_add('write', self._folder_changed)
        self._timer = self.root.after(70, self._poll)
        self.root.bind('<Destroy>', self._on_destroy, add='+')

    def _on_destroy(self, event):
        if event.widget is self.root and self._timer is not None:
            self.root.after_cancel(self._timer)
            self._timer = None

    def _poll(self):
        self._timer = None
        self._drain()
        self._timer = self.root.after(70, self._poll)

    def _layout(self):
        root, colors, copy = self.root, self.colors, self.copy
        background, surface, field = (colors[key] for key in ('background', 'surface', 'field'))
        text, muted, border = (colors[key] for key in ('text', 'muted', 'border'))
        title = self.branding.get('title') or copy['title']
        root.title(title)
        root.configure(background=background)
        root.protocol('WM_DELETE_WINDOW', self._close)
        root.resizable(False, True)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 10), background=background, foreground=text)
        style.configure('Patch.TFrame', background=background)
        style.configure('Surface.Patch.TFrame', background=surface)
        style.configure('Patch.TLabel', background=background, foreground=text)
        style.configure('Muted.Patch.TLabel', background=background, foreground=muted, font=('Segoe UI', 10))
        style.configure('Status.Patch.TLabel', background=background, foreground=text, font=('Segoe UI Semibold', 11))
        style.configure('Title.Patch.TLabel', background=background, foreground=text, font=('Segoe UI Semibold', 22))
        style.configure('Patch.TEntry', fieldbackground=field, foreground=text, insertcolor=text,
                        bordercolor=border, lightcolor=border, darkcolor=border, padding=(11, 10))
        style.map('Patch.TEntry', fieldbackground=[('disabled', surface)], foreground=[('disabled', muted)])
        style.configure('Patch.TButton', background=field, foreground=muted, bordercolor=border,
                        lightcolor=border, darkcolor=border, padding=(14, 10), focusthickness=1, focuscolor=self.accent)
        style.map('Patch.TButton', background=[('active', _mix(field, text, .08)), ('disabled', surface)],
                  foreground=[('disabled', _mix(muted, background, .4))])
        style.configure('Primary.Patch.TButton', background=self.accent, foreground=colors['accent_text'],
                        bordercolor=self.accent, lightcolor=self.accent, darkcolor=self.accent)
        style.map('Primary.Patch.TButton', background=[('active', self.accent), ('disabled', surface)],
                  foreground=[('disabled', _mix(muted, background, .4))])
        style.configure('Info.Patch.TButton', font=('Segoe UI Symbol', 14), padding=(10, 5))
        style.configure('Patch.TCheckbutton', background=background, foreground=muted, padding=(0, 4),
                        indicatorbackground=field, indicatorforeground=colors['accent_text'],
                        indicatorcolor=self.accent, indicatormargin=(0, 0, 7, 0))
        style.map('Patch.TCheckbutton', background=[('active', background)],
                  foreground=[('disabled', _mix(muted, background, .4))],
                  indicatorbackground=[('selected', self.accent), ('!selected', field)])
        style.configure('Patch.TNotebook', background=background, borderwidth=0, bordercolor=border,
                        lightcolor=border, darkcolor=border, tabmargins=(0, 0, 0, 8))
        style.configure('Patch.TNotebook.Tab', background=surface, foreground=muted, padding=(10, 8),
                        bordercolor=border, lightcolor=border, darkcolor=border)
        style.map('Patch.TNotebook.Tab', background=[('selected', field)], foreground=[('selected', text)],
                  bordercolor=[('selected', self.accent), ('!selected', border)],
                  lightcolor=[('selected', border), ('!selected', border)],
                  darkcolor=[('selected', border), ('!selected', border)])
        style.configure('Patch.Vertical.TScrollbar', background=field, troughcolor=surface,
                        bordercolor=surface, lightcolor=surface, darkcolor=surface, arrowcolor=muted,
                        arrowsize=12, gripsize=0)
        style.map('Patch.Vertical.TScrollbar', background=[('active', _mix(field, text, .08))])
        style.configure('Patch.Horizontal.TProgressbar', background=colors['progress'], troughcolor=field,
                        bordercolor=field, lightcolor=colors['progress'], darkcolor=colors['progress'], thickness=6)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        banner = self.branding.get('banner')
        if banner:
            # Decode only the verified, bounded host-produced raster. Subsample
            # once to the exact client width, without a new runtime dependency.
            with checked_stream(self.package_dir, banner['path'], banner) as stream:
                raw = stream.read(2 * 1024**2 + 1)
            if (len(raw) != banner['size'] or len(raw) > 2 * 1024**2
                    or sha256(raw).hexdigest() != banner['sha256']
                    or raw[:16] != b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'
                    or len(raw) < 24 or struct.unpack('>II', raw[16:24]) != (1160, 290)):
                raise PatchError('invalid_banner')
            self.banner_image = tk.PhotoImage(master=root, data=base64.b64encode(raw).decode('ascii')).subsample(2)
            self.banner_label = tk.Label(root, image=self.banner_image, borderwidth=0, highlightthickness=0, background=background)
            self.banner_label.grid(row=0, column=0, sticky='ew')
        body = ttk.Frame(root, style='Patch.TFrame', padding=(24, 18, 24, 18))
        self.body = body
        body.grid(row=1, column=0, sticky='nsew')
        body.columnconfigure(0, weight=1)
        body.rowconfigure(6, weight=1)
        display_title = title if len(title) <= 72 else title[:69].rstrip() + '…'
        ttk.Label(body, text=display_title, style='Title.Patch.TLabel', wraplength=532).grid(row=0, column=0, sticky='w')
        version, author = self.branding.get('version', ''), self.branding.get('author', '')
        metadata = ' · '.join(value for value in (copy['version'].format(version=version) if version else '', author) if value)
        if metadata:
            ttk.Label(body, text=metadata, style='Muted.Patch.TLabel', wraplength=532).grid(row=1, column=0, sticky='w', pady=(3, 0))
        self.welcome = tk.Text(body, wrap='word', height=3, width=1, font=('Segoe UI', 10), background=background,
                               foreground=muted, relief='flat', borderwidth=0, padx=0, pady=0,
                               highlightthickness=0, exportselection=False, takefocus=True, cursor='arrow')
        self._welcome(self.branding.get('welcome', ''))
        location = ttk.Frame(body, style='Patch.TFrame')
        location.grid(row=3, column=0, sticky='ew', pady=(16, 0))
        location.columnconfigure(0, weight=1)
        ttk.Label(location, text=copy['folder'], style='Patch.TLabel').grid(row=0, column=0, sticky='w', pady=(0, 7))
        self.folder_input = ttk.Entry(location, textvariable=self.folder, style='Patch.TEntry')
        self.folder_input.grid(row=1, column=0, sticky='ew')
        # A small code-native outline stays legible with every author palette;
        # no emoji font, external icon asset or image library is required.
        self.folder_icon = tk.BitmapImage(master=root, foreground=muted, data='''
#define folder_width 16
#define folder_height 14
static unsigned char folder_bits[] = {
0x00,0x00,0x7c,0x00,0x82,0x00,0x02,0x3f,0x02,0x40,0x02,0x40,0x02,0x40,
0x02,0x40,0x02,0x40,0x02,0x40,0x02,0x40,0x02,0x40,0xfe,0x7f,0x00,0x00};
''')
        self.pick_button = ttk.Button(location, text=copy['choose'], image=self.folder_icon, compound='left',
                                      command=self._pick_folder, style='Patch.TButton')
        self.pick_button.grid(row=1, column=1, padx=(8, 0))
        self.backup_input = ttk.Checkbutton(body, text=copy['backup'], variable=self.backup, style='Patch.TCheckbutton')
        self.backup_input.grid(row=4, column=0, sticky='w', pady=(11, 0))
        self.progress_frame = ttk.Frame(body, style='Patch.TFrame')
        self.progress_frame.grid(row=5, column=0, sticky='ew', pady=(14, 0))
        self.progress_frame.columnconfigure(0, weight=1)
        ttk.Label(self.progress_frame, textvariable=self.status, style='Status.Patch.TLabel', wraplength=532).grid(row=0, column=0, sticky='w', pady=(0, 6))
        self.progress_bar = ttk.Progressbar(self.progress_frame, variable=self.progress, maximum=100,
                                            style='Patch.Horizontal.TProgressbar')
        self.progress_bar.grid(row=1, column=0, sticky='ew')
        ttk.Label(self.progress_frame, textvariable=self.detail, style='Muted.Patch.TLabel').grid(row=2, column=0, sticky='w', pady=(4, 0))
        self.progress_frame.grid_remove()
        buttons = ttk.Frame(body, style='Patch.TFrame')
        self.footer = buttons
        buttons.grid(row=7, column=0, sticky='ew', pady=(22, 0))
        buttons.columnconfigure(1, weight=1)
        self.info_button = ttk.Button(buttons, text='ⓘ', width=2, command=self._info, style='Info.Patch.TButton', takefocus=True)
        self.info_button.grid(row=0, column=0, sticky='w')
        self.cancel_button = ttk.Button(buttons, text=copy['cancel'], style='Patch.TButton', command=self._cancel, width=9)
        self.cancel_button.grid(row=0, column=2, padx=(8, 8))
        self.install_button = ttk.Button(buttons, text=copy['install'], style='Primary.Patch.TButton', command=lambda: self._start('install'), width=13)
        self.install_button.grid(row=0, column=3)
        # Maintenance controls remain available through Information and share
        # the exact busy lock used by the main install action.
        self.restore_button = self.recover_button = None
        root.update_idletasks()
        height = max(430 if not banner else 550, root.winfo_reqheight())
        root.geometry(f'580x{height}')
        root.minsize(580, height)

    def _welcome(self, value):
        self.welcome.configure(state='normal')
        self.welcome.delete('1.0', 'end')
        self.welcome.insert('1.0', value)
        self.welcome.configure(state='disabled')
        if value.strip():
            self.welcome.grid(row=2, column=0, sticky='ew', pady=(20, 0))
        else:
            self.welcome.grid_remove()

    def _info(self):
        if self.info_window is not None and self.info_window.winfo_exists():
            self.info_window.lift()
            self.info_window.focus_set()
            return
        colors, copy = self.colors, self.copy
        window = tk.Toplevel(self.root)
        self.info_window = window
        window.title(copy['info'])
        window.configure(background=colors['background'])
        window.transient(self.root)
        window.minsize(500, 280)
        window.geometry('540x520')
        window.columnconfigure(0, weight=1)
        content = ttk.Frame(window, style='Patch.TFrame', padding=20)
        content.grid(row=0, column=0, sticky='nsew')
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)
        entries = [(key, self.branding.get(key, '')) for key in ('instructions', 'changelog', 'credits')
                   if self.branding.get(key, '').strip()]
        if self.manifest.get('extras'):
            entries.append(('extras', copy['extras_help'] + '\n\n' +
                            '\n'.join(item['path'] for item in self.manifest['extras'])))
        self.pages = {}
        self.notebook = None
        if entries:
            notebook = ttk.Notebook(content, style='Patch.TNotebook')
            self.notebook = notebook
            notebook.grid(row=0, column=0, sticky='nsew', pady=(0, 16))
            for key, value in entries:
                panel = ttk.Frame(notebook, style='Surface.Patch.TFrame')
                panel.columnconfigure(0, weight=1)
                panel.rowconfigure(0, weight=1)
                text = tk.Text(panel, wrap='word', height=7, width=1, font=('Segoe UI', 10),
                               background=colors['surface'], foreground=colors['muted'], relief='flat',
                               padx=14, pady=12, spacing1=2, spacing3=4, highlightthickness=0,
                               takefocus=True, exportselection=False)
                scroll = ttk.Scrollbar(panel, orient='vertical', command=text.yview, style='Patch.Vertical.TScrollbar')
                text.configure(yscrollcommand=scroll.set)
                text.insert('1.0', value)
                text.configure(state='disabled')
                text.grid(row=0, column=0, sticky='nsew')
                scroll.grid(row=0, column=1, sticky='ns')
                notebook.add(panel, text=copy[key])
                self.pages[key] = text
        else:
            window.geometry('540x350')
        ttk.Label(content, text=copy['advanced'], style='Patch.TLabel').grid(row=1, column=0, sticky='w')
        ttk.Label(content, text=copy['maintenance'], style='Muted.Patch.TLabel', wraplength=490).grid(row=2, column=0, sticky='w', pady=(6, 10))
        maintenance = ttk.Frame(content, style='Patch.TFrame')
        maintenance.grid(row=3, column=0, sticky='ew')
        maintenance.columnconfigure(0, weight=1)
        maintenance.columnconfigure(1, weight=1)
        self.restore_button = ttk.Button(maintenance, text=copy['restore'], style='Patch.TButton', command=lambda: self._start('restore'))
        self.restore_button.grid(row=0, column=0, sticky='ew', padx=(0, 4))
        self.recover_button = ttk.Button(maintenance, text=copy['recover'], style='Patch.TButton', command=lambda: self._start('recover'))
        self.recover_button.grid(row=0, column=1, sticky='ew', padx=(4, 0))
        source = ttk.Frame(content, style='Patch.TFrame')
        source.grid(row=4, column=0, sticky='ew', pady=(14, 0))
        source.columnconfigure(0, weight=1)
        ttk.Label(source, text=copy['source_help'], style='Muted.Patch.TLabel',
                  wraplength=310).grid(row=0, column=0, sticky='w', padx=(0, 10))
        self.source_button = ttk.Button(source, text=copy['save_source'], command=self._save_source,
                                        style='Patch.TButton')
        self.source_button.grid(row=0, column=1, sticky='e')
        footer = ttk.Frame(content, style='Patch.TFrame')
        footer.grid(row=5, column=0, sticky='ew', pady=(14, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Button(footer, text=copy['close'], command=window.destroy, style='Patch.TButton').grid(row=0, column=0, sticky='e')
        self._set_busy(self.busy)
        window.lift()

    def _save_source(self):
        destination = filedialog.asksaveasfilename(parent=self.info_window or self.root,
            title=self.copy['save_source'], initialfile=SOURCE_NAME, defaultextension='.zip',
            filetypes=[('ZIP', '*.zip')], confirmoverwrite=False)
        if not destination:
            return
        try:
            save_source(destination)
        except (PatchError, OSError) as error:
            messagebox.showerror(self.copy['save_source'], error_message(error, self.locale),
                                 parent=self.info_window or self.root)
        else:
            messagebox.showinfo(self.copy['save_source'], self.copy['source_saved'],
                                parent=self.info_window or self.root)

    def _folder_changed(self, *_):
        # A previous result refers to the previous folder. Handle typing and
        # Browse identically, without touching or probing the selected path.
        if self.busy:
            return
        if self.status.get() in (self.copy['installed'], self.copy['installed_no_restore']):
            self._welcome(self.branding.get('welcome', ''))
        self._show_status(self.copy['folder_ready' if self.folder.get().strip() else 'choose_first'], bar=False)

    def _show_status(self, value, *, bar=True):
        self.status.set(value)
        if bar:
            self.progress_bar.grid()
        else:
            self.progress.set(0)
            self.detail.set('')
            self.progress_bar.grid_remove()
        self.progress_frame.grid()
        self.root.update_idletasks()
        needed = self.root.winfo_reqheight()
        self.root.minsize(580, max(self.root.minsize()[1], needed))
        if self.root.winfo_height() < needed:
            self.root.geometry(f'580x{needed}')

    def _pick_folder(self):
        selected = filedialog.askdirectory(parent=self.root, title=self.copy['pick_folder'], mustexist=True)
        if selected:
            self.folder.set(selected)

    def _set_busy(self, busy):
        self.busy = busy
        for widget in (self.install_button, self.restore_button, self.recover_button, self.pick_button, self.folder_input, self.backup_input):
            if widget is not None and widget.winfo_exists():
                widget.configure(state='disabled' if busy else 'normal')
        # Idle Cancel closes the window. In flight it cancels only while the
        # transaction permits it; commit/recovery can never be interrupted.
        cancel = not busy or self.can_cancel.is_set() and not self.cancel_request.is_set()
        self.cancel_button.configure(state='normal' if cancel else 'disabled')

    def _start(self, operation):
        if self.busy:
            return
        if self.info_window is not None and self.info_window.winfo_exists():
            self.info_window.destroy()
        value = self.folder.get().strip()
        if not value:
            self._show_status(self.copy['choose_first'], bar=False)
            self.folder_input.focus_set()
            return
        # No guessed destination, executable launch or server call is permitted.
        game_dir = Path(value)
        self._welcome(self.branding.get('welcome', ''))
        self.operation = operation
        self.cancel_request.clear()
        if operation == 'recover':
            self.can_cancel.clear()
        else:
            self.can_cancel.set()
        self.progress.set(0)
        self.detail.set('')
        self._show_status(self.copy['phases']['checking'])
        backup = self.backup.get()
        self._set_busy(True)
        threading.Thread(target=self._worker, args=(operation, game_dir, backup), name='ScriptNekoPatchWorker', daemon=False).start()

    def _checkpoint(self):
        if self.can_cancel.is_set() and self.cancel_request.is_set():
            raise PatchError('aborted')

    def _on_progress(self, value):
        phase = value.get('phase', '')
        allowed = value.get('cancellable', phase not in {'committing', 'rolling_back', 'recovery_required', 'completed'})
        if self.operation == 'recover' or not allowed:
            self.can_cancel.clear()
        else:
            self.can_cancel.set()
        self.events.put(('progress', dict(value)))

    def _worker(self, operation, game_dir, backup):
        try:
            from .install import install_release, recover_release, restore_originals
            if operation == 'install':
                result = install_release(self.package_dir, game_dir, backup=backup, on_progress=self._on_progress, checkpoint=self._checkpoint)
            elif operation == 'restore':
                result = restore_originals(self.package_dir, game_dir, on_progress=self._on_progress, checkpoint=self._checkpoint)
            else:
                result = recover_release(self.package_dir, game_dir, on_progress=self._on_progress)
            self.events.put(('done', result))
        except Exception as error:
            self.events.put(('error', error_message(error, self.locale)))

    def _drain(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'progress':
                    self._show_status(self.copy['phases'].get(value.get('phase'), self.copy['processing']))
                    done, total = value.get('done', 0), value.get('total', 0)
                    if isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0:
                        self.progress.set(max(0, min(100, done * 100 / total)))
                        self.detail.set(f'{self.progress.get():.0f}%')
                    self.cancel_button.configure(state='normal' if self.can_cancel.is_set() and not self.cancel_request.is_set() else 'disabled')
                elif kind == 'done':
                    self._set_busy(False)
                    self.progress.set(100)
                    self.detail.set('')
                    message = self.copy['installed'] if self.operation == 'install' else self.copy['restored']
                    if self.operation == 'install' and self.branding.get('completion'):
                        self._welcome(self.branding['completion'])
                    if self.operation == 'install' and value.get('restoreAvailable') is False:
                        message = self.copy['installed_no_restore']
                    elif self.operation == 'recover':
                        key = {'none': 'no_interruption', 'completed': 'cleanup_completed',
                               'recovered': 'recovered'}.get(value.get('status'))
                        message = self.copy[key] if key else self.copy['errors']['unavailable']
                    self._show_status(message)
                elif kind == 'error':
                    self._set_busy(False)
                    self.detail.set('')
                    self._show_status(value, bar=False)
        except Empty:
            pass

    def _cancel(self):
        if not self.busy:
            self._close()
        elif self.can_cancel.is_set():
            self.cancel_request.set()
            self.cancel_button.configure(state='disabled')
            self._show_status(self.copy['cancel_pending'])

    def _close(self):
        if self.busy:
            if self.can_cancel.is_set():
                self._cancel()
            else:
                self._show_status(self.copy['close_locked'])
            return
        self.root.destroy()


def run_gui(package_dir: Path) -> int:
    root = tk.Tk()
    root.withdraw()
    _set_window_icon(root)
    manifest = {}
    try:
        manifest = load_release(package_dir)
        icon = manifest.get('branding', {}).get('icon')
        if icon:
            from .reader import checked_stream, MAX_ICON
            with checked_stream(package_dir, icon['path'], icon) as stream:
                raw_icon = stream.read(MAX_ICON + 1)
            import base64
            custom_icon = tk.PhotoImage(master=root, data=base64.b64encode(raw_icon).decode('ascii'))
            root.iconphoto(True, custom_icon)
            root._scriptneko_icon = custom_icon
        PatchInstaller(root, package_dir, manifest)
    except Exception as error:
        locale = manifest.get('locale', 'en')
        messagebox.showerror(catalog(locale)['title'], error_message(error, locale), parent=root)
        root.destroy()
        return 1
    root.deiconify()
    root.mainloop()
    return 0
