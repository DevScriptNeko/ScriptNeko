"""Move the overlay's own top-level HWNDs as one position-only Win32 batch.

Tk owns the widgets and receives the normal Windows position notifications.
This adapter never reparents, maps, raises, activates, changes opacity, or
rebuilds any widget. A group is a single drag snapshot, not a window registry.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import os


class WindowGroupError(RuntimeError):
    """The captured windows cannot safely be moved together."""


@dataclass(frozen=True)
class WindowGroupMember:
    widget: object
    hwnd: int
    x: int
    y: int
    width: int
    height: int


class _Rect(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int32) for name in ('left', 'top', 'right', 'bottom')]


_INT_MIN, _INT_MAX = -(2**31), 2**31 - 1
_GA_PARENT, _GA_ROOT = 1, 2
_GWL_STYLE, _WS_CHILD = -16, 0x40000000
# No size, z-order, activation, or owner z-order changes are permitted.
_MOVE_FLAGS = 0x0001 | 0x0004 | 0x0010 | 0x0200


def _signed_int(value: int, name: str) -> int:
    if type(value) is not int or not _INT_MIN <= value <= _INT_MAX:
        raise WindowGroupError(f'{name} must be a signed 32-bit integer')
    return value


def _configure_api(api):
    signatures = {
        'GetAncestor': ([ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p),
        'GetDesktopWindow': ([], ctypes.c_void_p),
        'IsWindow': ([ctypes.c_void_p], ctypes.c_int),
        'GetWindowThreadProcessId': ([ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)], ctypes.c_uint32),
        'GetWindowRect': ([ctypes.c_void_p, ctypes.POINTER(_Rect)], ctypes.c_int),
        'BeginDeferWindowPos': ([ctypes.c_int], ctypes.c_void_p),
        'DeferWindowPos': ([ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                           ctypes.c_uint], ctypes.c_void_p),
        'EndDeferWindowPos': ([ctypes.c_void_p], ctypes.c_int),
    }
    style_name = 'GetWindowLongPtrW' if ctypes.sizeof(ctypes.c_void_p) == 8 else 'GetWindowLongW'
    signatures[style_name] = ([ctypes.c_void_p, ctypes.c_int], ctypes.c_ssize_t)
    for name, (arguments, result) in signatures.items():
        function = getattr(api, name)
        function.argtypes, function.restype = arguments, result
    return getattr(api, style_name)


class NativeWindowGroup:
    """One immutable gesture origin and its last successfully committed offset.

    ``capture`` accepts existing Tk top-level widgets; callers select only the
    currently active overlay layers. ``move`` takes absolute signed offsets
    from that capture, never offsets from the previous motion event.
    """

    @classmethod
    def capture(cls, widgets, *, _user32=None):
        if os.name != 'nt':
            raise WindowGroupError('Native window groups require Windows')
        try:
            api = _user32 if _user32 is not None else ctypes.WinDLL('user32', use_last_error=True)
            style = _configure_api(api)
            desktop = int(api.GetDesktopWindow() or 0)
            if not desktop:
                raise WindowGroupError('The desktop window is unavailable')
            group = cls(api, style, desktop)
            members, seen = [], set()
            for widget in widgets:
                handle = group._widget_handle(widget)
                if handle in seen:
                    raise WindowGroupError('A native window appears more than once')
                group._validate_handle(handle)
                left, top, width, height = group._rect(handle)
                members.append(WindowGroupMember(widget, handle, left, top, width, height))
                seen.add(handle)
            if not members or len(members) > _INT_MAX:
                raise WindowGroupError('A native group must contain at least one window')
            group.members = tuple(members)
            return group
        except WindowGroupError:
            raise
        except Exception as error:
            raise WindowGroupError('Could not capture native overlay windows') from error

    def __init__(self, api, style, desktop):
        self._api, self._style, self._desktop = api, style, desktop
        self._pid = os.getpid()
        self._failed = False
        self.members = ()
        self.last_delta = (0, 0)

    def _widget_handle(self, widget):
        try:
            if not widget.winfo_exists() or widget.winfo_toplevel() is not widget:
                raise WindowGroupError('Only existing Tk top-level windows may be grouped')
            native_id = widget.winfo_id()
            if type(native_id) is not int or native_id <= 0 or native_id >= 2 ** (8 * ctypes.sizeof(ctypes.c_void_p)):
                raise WindowGroupError('Invalid Tk window identifier')
            handle = self._api.GetAncestor(native_id, _GA_ROOT)
            if not handle:
                raise WindowGroupError('The Tk native wrapper is unavailable')
            return int(handle)
        except WindowGroupError:
            raise
        except Exception as error:
            raise WindowGroupError('The Tk window is no longer available') from error

    def _validate_handle(self, handle):
        if not self._api.IsWindow(handle):
            raise WindowGroupError('A captured native window no longer exists')
        process_id = ctypes.c_uint32()
        if not self._api.GetWindowThreadProcessId(handle, ctypes.byref(process_id)) or process_id.value != self._pid:
            raise WindowGroupError('Only this process\'s overlay windows may be moved')
        if self._style(handle, _GWL_STYLE) & _WS_CHILD:
            raise WindowGroupError('Child HWNDs may not be moved as overlay layers')
        if self._api.GetAncestor(handle, _GA_ROOT) != handle or self._api.GetAncestor(handle, _GA_PARENT) != self._desktop:
            raise WindowGroupError('Overlay layers must be desktop top-level windows')

    def _rect(self, handle):
        value = _Rect()
        if not self._api.GetWindowRect(handle, ctypes.byref(value)):
            raise WindowGroupError('Could not read a native window rectangle')
        width, height = value.right-value.left, value.bottom-value.top
        if not 0 < width <= _INT_MAX or not 0 < height <= _INT_MAX:
            raise WindowGroupError('A native window has an invalid size')
        return value.left, value.top, width, height

    def _validate_members(self):
        if self._failed:
            raise WindowGroupError('This native drag snapshot is no longer valid')
        for member in self.members:
            if self._widget_handle(member.widget) != member.hwnd:
                raise WindowGroupError('A Tk native window was replaced during the drag')
            self._validate_handle(member.hwnd)

    @property
    def valid(self):
        try:
            self._validate_members()
            return bool(self.members)
        except Exception:
            return False

    def matches_sizes(self):
        """Whether a resize or destroyed/replaced window invalidated the snapshot."""
        try:
            self._validate_members()
            return all(self._rect(member.hwnd)[2:] == (member.width, member.height) for member in self.members)
        except Exception:
            return False

    def is_current(self):
        """Whether all members still occupy the last committed group geometry."""
        try:
            self._validate_members()
            dx, dy = self.last_delta
            return all(self._rect(member.hwnd) ==
                       (member.x+dx, member.y+dy, member.width, member.height) for member in self.members)
        except Exception:
            return False

    def move(self, dx: int, dy: int) -> None:
        """Commit a position-only batch; a failed group must be discarded.

        Win32 destroys a deferred-position object when DeferWindowPos fails.
        Consequently EndDeferWindowPos is called only with a successful final
        handle. The public last_delta changes only after a successful commit.
        """
        try:
            dx, dy = _signed_int(dx, 'dx'), _signed_int(dy, 'dy')
            self._validate_members()
            positions = [(member, _signed_int(member.x+dx, 'x'), _signed_int(member.y+dy, 'y'))
                         for member in self.members]
            if (dx, dy) == self.last_delta:
                return
            batch = self._api.BeginDeferWindowPos(len(positions))
            if not batch:
                raise WindowGroupError('Could not begin the native group move')
            for member, x, y in positions:
                batch = self._api.DeferWindowPos(batch, member.hwnd, None, x, y, 0, 0, _MOVE_FLAGS)
                if not batch:
                    raise WindowGroupError('Could not prepare the native group move')
            if not self._api.EndDeferWindowPos(batch):
                raise WindowGroupError('Could not commit the native group move')
            self.last_delta = (dx, dy)
        except WindowGroupError:
            self._failed = True
            raise
        except Exception as error:
            self._failed = True
            raise WindowGroupError('Native group movement failed') from error
