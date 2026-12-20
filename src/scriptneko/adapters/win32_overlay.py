"""Win32 browser-window port. Imported lazily only on Windows."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
from scriptneko.services.edits import EditError

CAPTION, LAYERED, TOPMOST = 0x00C00000, 0x00080000, 8
NO_MOVE_SIZE_FOCUS = 1 | 2 | 16


@dataclass(frozen=True)
class Binding:
    hwnd: int
    pid: int
    title: str
    marker: str
    style: int
    exstyle: int
    layer: tuple | None


class Win32Overlay:
    def __init__(self, class_names=('Chrome_WidgetWin_1',)):
        self.classes = class_names
        self.bindings = {}
        self.api = c.WinDLL('user32', use_last_error=True)
        self.callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        specs = {
            'EnumWindows': ([self.callback, w.LPARAM], w.BOOL),
            'IsWindow': ([w.HWND], w.BOOL),
            'IsWindowVisible': ([w.HWND], w.BOOL),
            'GetWindowTextW': ([w.HWND, w.LPWSTR, c.c_int], c.c_int),
            'GetClassNameW': ([w.HWND, w.LPWSTR, c.c_int], c.c_int),
            'GetWindowThreadProcessId': ([w.HWND, c.POINTER(w.DWORD)], w.DWORD),
            'GetWindowLongW': ([w.HWND, c.c_int], c.c_long),
            'SetWindowLongW': ([w.HWND, c.c_int, c.c_long], c.c_long),
            'SetPropW': ([w.HWND, w.LPCWSTR, w.HANDLE], w.BOOL),
            'GetPropW': ([w.HWND, w.LPCWSTR], w.HANDLE),
            'RemovePropW': ([w.HWND, w.LPCWSTR], w.HANDLE),
            'SetWindowPos': ([w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT], w.BOOL),
            'SetLayeredWindowAttributes': ([w.HWND, w.COLORREF, w.BYTE, w.DWORD], w.BOOL),
            'GetLayeredWindowAttributes': ([w.HWND, c.POINTER(w.COLORREF), c.POINTER(w.BYTE), c.POINTER(w.DWORD)], w.BOOL),
            'PostMessageW': ([w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL),
        }
        for name, (args, result) in specs.items():
            fn = getattr(self.api, name)
            fn.argtypes, fn.restype = args, result

    @staticmethod
    def check(result):
        if not result:
            raise c.WinError(c.get_last_error())
        return result

    def text(self, hwnd, function):
        text = c.create_unicode_buffer(512)
        getattr(self.api, function)(hwnd, text, len(text))
        return text.value

    def pid(self, hwnd):
        pid = w.DWORD()
        self.check(self.api.GetWindowThreadProcessId(hwnd, c.byref(pid)))
        return pid.value

    def matches(self, hwnd, title):
        # An exact random title plus a known browser suffix, never folder-prefix matching.
        suffixes = ('', ' - Google Chrome', ' - Microsoft Edge', ' - Brave', ' - Vivaldi', ' - Opera', ' - Chromium')
        return (self.text(hwnd, 'GetClassNameW') in self.classes
                and self.text(hwnd, 'GetWindowTextW') in tuple(title + s for s in suffixes))

    def long(self, hwnd, index, value=None):
        c.set_last_error(0)
        result = (self.api.GetWindowLongW(hwnd, index) if value is None
                  else self.api.SetWindowLongW(hwnd, index, value))
        if not result and c.get_last_error():
            raise c.WinError(c.get_last_error())
        return result

    def bind(self, title, key):
        found = []

        @self.callback
        def visit(hwnd, _):
            if self.api.IsWindowVisible(hwnd) and self.matches(hwnd, title):
                found.append(hwnd)
            return True

        self.check(self.api.EnumWindows(visit, 0))
        if len(found) > 1:
            raise EditError('conflict', 'More than one matching overlay window')
        if not found:
            return None
        hwnd = found[0]
        # A reload may lose its keepalive release. Preserve the original frame
        # when a fresh registration binds that same browser window.
        for old in list(self.bindings.values()):
            if not self.alive(old):
                self.bindings.pop(old.hwnd, None)
        if old := self.bindings.get(hwnd):
            self.restore(old)
        style, exstyle = self.long(hwnd, -16), self.long(hwnd, -20)
        layer = None
        if exstyle & LAYERED:
            color, alpha, flags = w.COLORREF(), w.BYTE(), w.DWORD()
            # Per-pixel layered windows cannot be safely converted/restored.
            self.check(self.api.GetLayeredWindowAttributes(hwnd, c.byref(color), c.byref(alpha), c.byref(flags)))
            layer = color.value, alpha.value, flags.value
        binding = Binding(hwnd, self.pid(hwnd), title, 'ScriptNeko.Overlay.' + key, style, exstyle, layer)
        self.check(self.api.SetPropW(hwnd, binding.marker, 1))
        if not self.alive(binding) or not self.matches(hwnd, title):
            self.api.RemovePropW(hwnd, binding.marker)
            raise EditError('not_found', 'Overlay window identity changed')
        self.bindings[hwnd] = binding
        return binding

    def alive(self, b):
        # Windows removes properties on destruction, even if an HWND is reused by the same process.
        return bool(self.api.IsWindow(b.hwnd) and self.api.GetPropW(b.hwnd, b.marker) == 1
                    and self.pid(b.hwnd) == b.pid)

    def apply(self, b, body):
        if not self.alive(b) or not self.matches(b.hwnd, b.title):
            raise EditError('not_found', 'Overlay window identity changed')
        hwnd = b.hwnd
        if body['action'] == 'close':
            self.check(self.api.PostMessageW(hwnd, 0x0010, 0, 0))
            # A browser may cancel close (e.g. an unsaved-changes prompt).
            # Leave its normal frame/alpha in that case, without waiting for a reply.
            self.restore(b)
            return
        if body['action'] == 'move':
            self.check(self.api.SetWindowPos(hwnd, 0, body['x'], body['y'], 0, 0, 1 | 4 | 16))
            return
        style = self.long(hwnd, -16)
        desired = (style & ~CAPTION) if body['frameless'] else ((style & ~CAPTION) | (b.style & CAPTION))
        self.long(hwnd, -16, desired)
        exstyle = self.long(hwnd, -20)
        self.long(hwnd, -20, exstyle | LAYERED)
        self.check(self.api.SetLayeredWindowAttributes(hwnd, 0, round(255 * body['opacity'] / 100), 2))
        self.check(self.api.SetWindowPos(hwnd, -1, 0, 0, 0, 0, NO_MOVE_SIZE_FOCUS | 32))

    def restore(self, b):
        if not self.alive(b):
            if self.bindings.get(b.hwnd) == b:
                self.bindings.pop(b.hwnd, None)
            return
        # A navigation may change the title; the OS marker still identifies our own binding.
        style, exstyle = self.long(b.hwnd, -16), self.long(b.hwnd, -20)
        self.long(b.hwnd, -16, (style & ~CAPTION) | (b.style & CAPTION))
        if b.layer is not None:
            self.check(self.api.SetLayeredWindowAttributes(b.hwnd, *b.layer))
        self.long(b.hwnd, -20, (exstyle & ~LAYERED) | (b.exstyle & LAYERED))
        self.check(self.api.SetWindowPos(b.hwnd, -1 if b.exstyle & TOPMOST else -2,
                                       0, 0, 0, 0, NO_MOVE_SIZE_FOCUS | 32))
        self.api.RemovePropW(b.hwnd, b.marker)
        if self.bindings.get(b.hwnd) == b:
            self.bindings.pop(b.hwnd, None)
