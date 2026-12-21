"""Win32 and GDI adapter. Loaded only by the desktop client."""
import ctypes
import hashlib
import os
import re

KEY_COLOR = "#010001"
_mutex_handle = None


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.c_ushort),
        ("biBitCount", ctypes.c_ushort),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("bmiHeader", _BitmapInfoHeader), ("bmiColors", ctypes.c_uint32 * 3)]


class _Rect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def _rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))


def _render_grayscale_text(
    text: str,
    width: int,
    pixel_height: int,
    color: str,
    *,
    height: int | None = None,
    max_height: int | None = None,
    scroll_y: int = 0,
    padding: int = 0,
    font_family: str = "Segoe UI",
) -> tuple[bytes, int, bool] | None:
    """Render wrapped GDI text with grayscale AA into a colour-keyed PPM."""
    if os.name != "nt" or width < 1:
        return None
    gdi32 = ctypes.windll.gdi32
    user32 = ctypes.windll.user32
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.CreateFontW.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.c_wchar_p,
    ]
    gdi32.CreateFontW.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = ctypes.c_int
    gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
    gdi32.DeleteDC.restype = ctypes.c_int
    gdi32.SetTextColor.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    gdi32.SetBkColor.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    gdi32.SetBkMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.DrawTextW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_int,
        ctypes.POINTER(_Rect),
        ctypes.c_uint,
    ]
    user32.DrawTextW.restype = ctypes.c_int
    hdc = gdi32.CreateCompatibleDC(None)
    if not hdc:
        return None

    ANTIALIASED_QUALITY = 4
    DEFAULT_CHARSET = 1
    OUT_DEFAULT_PRECIS = 0
    CLIP_DEFAULT_PRECIS = 0
    DEFAULT_PITCH = 0
    FF_DONTCARE = 0
    font = gdi32.CreateFontW(
        -max(1, int(pixel_height)),
        0,
        0,
        0,
        400,
        0,
        0,
        0,
        DEFAULT_CHARSET,
        OUT_DEFAULT_PRECIS,
        CLIP_DEFAULT_PRECIS,
        ANTIALIASED_QUALITY,
        DEFAULT_PITCH | FF_DONTCARE,
        font_family or "Segoe UI",
    )
    if not font:
        gdi32.DeleteDC(hdc)
        return None
    old_font = gdi32.SelectObject(hdc, font)

    DT_LEFT = 0x0000
    DT_TOP = 0x0000
    DT_WORDBREAK = 0x0010
    DT_EDITCONTROL = 0x2000
    DT_NOPREFIX = 0x0800
    DT_CALCRECT = 0x0400
    flags = DT_LEFT | DT_TOP | DT_WORDBREAK | DT_EDITCONTROL | DT_NOPREFIX
    content_width = max(1, width - padding * 2)
    measure = _Rect(0, 0, content_width, 0)
    user32.DrawTextW(hdc, text or " ", -1, ctypes.byref(measure), flags | DT_CALCRECT)
    rendered_height = max(pixel_height + 3, measure.bottom) + padding * 2
    bitmap_height = max(1, int(height if height is not None else rendered_height))
    if max_height is not None:
        # The source can be many screens tall. Rasterize just its viewport.
        bitmap_height = min(bitmap_height, max(1, max_height))
        scroll_y = max(0, min(scroll_y, rendered_height - bitmap_height))

    info = _BitmapInfo()
    info.bmiHeader.biSize = ctypes.sizeof(_BitmapInfoHeader)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -bitmap_height  # top-down rows
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0  # BI_RGB
    bits = ctypes.c_void_p()
    gdi32.CreateDIBSection.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_BitmapInfo),
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    gdi32.CreateDIBSection.restype = ctypes.c_void_p
    bitmap = gdi32.CreateDIBSection(hdc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    if not bitmap or not bits.value:
        gdi32.SelectObject(hdc, old_font)
        gdi32.DeleteObject(font)
        gdi32.DeleteDC(hdc)
        return None
    old_bitmap = gdi32.SelectObject(hdc, bitmap)

    key_red, key_green, key_blue = _rgb(KEY_COLOR)
    key_pixel = bytes((key_blue, key_green, key_red, 0))
    ctypes.memmove(bits, key_pixel * (width * bitmap_height), width * bitmap_height * 4)
    red, green, blue = _rgb(color)
    gdi32.SetTextColor(hdc, red | (green << 8) | (blue << 16))
    gdi32.SetBkColor(hdc, key_red | (key_green << 8) | (key_blue << 16))
    gdi32.SetBkMode(hdc, 1)  # TRANSPARENT
    bottom = rendered_height if max_height is not None else bitmap_height
    draw_rect = _Rect(padding, padding - scroll_y, width - padding, bottom - padding - scroll_y)
    user32.DrawTextW(hdc, text or "", -1, ctypes.byref(draw_rect), flags)

    raw = ctypes.string_at(bits, width * bitmap_height * 4)
    rgb_data = bytearray(width * bitmap_height * 3)
    # Extended slices convert complete colour channels in C. A Python loop over
    # every pixel used to dominate repaint time for normal 520x300 overlays.
    rgb_data[0::3] = raw[2::4]
    rgb_data[1::3] = raw[1::4]
    rgb_data[2::3] = raw[0::4]
    ppm = f"P6\n{width} {bitmap_height}\n255\n".encode("ascii") + bytes(rgb_data)

    gdi32.SelectObject(hdc, old_bitmap)
    gdi32.SelectObject(hdc, old_font)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteObject(font)
    gdi32.DeleteDC(hdc)
    # Return the natural wrapped-text height even when the bitmap was clipped
    # to a requested viewport. The overlay uses it to grow the window exactly
    # enough to reveal the complete translation.
    return ppm, rendered_height, rendered_height > bitmap_height


def _enable_dpi_awareness() -> None:
    """Prevent Windows from bitmap-scaling Tk text on high-DPI displays."""
    if os.name != "nt":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (Windows 10+).
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def _monitor_work_areas():
    """Physical work rectangles, including monitors left/above the primary."""
    if os.name != 'nt':
        return []
    class MonitorInfo(ctypes.Structure):
        _fields_ = [('size', ctypes.c_uint32), ('monitor', _Rect),
                    ('work', _Rect), ('flags', ctypes.c_uint32)]
    user32 = ctypes.windll.user32
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MonitorInfo)]
    user32.GetMonitorInfoW.restype = ctypes.c_bool
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.POINTER(_Rect), ctypes.c_ssize_t)
    areas = []
    @callback_type
    def visit(monitor, _dc, _rect, _data):
        info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            areas.append((info.work.left, info.work.top, info.work.right, info.work.bottom))
        return True
    user32.EnumDisplayMonitors(None, None, visit, 0)
    return areas


def _startup_geometry(geometry, screen_size, *, work_areas=None, dpi=96, saved_dpi=None,
                      header_height=32):
    """Restore reachable geometry; preserve absolute negative desktop positions."""
    match = re.fullmatch(r'(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)', geometry)
    if not match:
        raise ValueError('Invalid Tk geometry')
    width, height = map(int, match.group(1, 2))
    # Legacy custom sizes are physical pixels with no known source DPI.
    # Only the original default can be safely treated as a 96-DPI template.
    if type(saved_dpi) is not int or not 48 <= saved_dpi <= 960:
        saved_dpi = 96 if (width, height) == (520, 300) else dpi
    resized = dpi != saved_dpi
    if resized:
        width = max(300, round(width * dpi / saved_dpi))
        height = max(150, round(height * dpi / saved_dpi))
    def coordinate(value, screen, extent):
        return screen - extent - int(value[1:]) if value.startswith('-') else int(value[1:])
    x = coordinate(match[3], screen_size[0], width)
    y = coordinate(match[4], screen_size[1], height)
    areas = _monitor_work_areas() if work_areas is None else work_areas
    areas = areas or [(0, 0, *screen_size)]
    def overlap(area):
        left, top, right, bottom = area
        return max(0, min(x + width, right) - max(x, left)) * max(0, min(y + height, bottom) - max(y, top))
    # Keep absolute positions (including negative monitor coordinates) when
    # a saved layout still fits. Reserve space above the editor for controls.
    area = max(areas, key=overlap)
    disconnected = overlap(area) < 48 * 32
    if disconnected:
        area = min(areas, key=lambda a: (max(a[0] - x, 0, x - a[2])) ** 2
                   + (max(a[1] - y, 0, y - a[3])) ** 2)
    left, top, right, bottom = area
    # A legacy position may have allowed for a much shorter header.
    # Preserve intentionally negative origins on multi-monitor desktops.
    if top <= y < top + header_height:
        y = top + header_height
    if resized or disconnected or width > right - left or height + header_height > bottom - top:
        width = min(width, right - left)
        height = min(height, max(150, bottom - top - header_height))
        x = min(max(x, left), right - width)
        y = min(max(y, top + header_height), max(top, bottom - height))
    return f'{width}x{height}+{x}+{y}'


def _acquire_single_instance(folder: str) -> bool:
    """Keep one native overlay per project, including launches from a BAT."""
    global _mutex_handle
    if os.name != "nt":
        return True
    name = "Local\\GTRNativeOverlay_" + hashlib.sha256(folder.encode("utf-8")).hexdigest()
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _mutex_handle = kernel32.CreateMutexW(None, False, name)
    return bool(_mutex_handle) and kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def _window_with_title(title: str, *, pid: int | None = None) -> int | None:
    """Find an already running copy so launcher clicks do not duplicate it."""
    if os.name != "nt":
        return None
    user32 = ctypes.windll.user32
    found: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.EnumWindows.argtypes = [enum_proc, ctypes.c_void_p]
    user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]

    @enum_proc
    def visit(hwnd, _lparam):
        if pid is not None:
            owner = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value != pid:
                return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title and user32.IsWindowVisible(hwnd):
                found.append(int(hwnd))
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def _surface_existing_window(hwnd: int) -> None:
    if not hwnd or os.name != "nt":
        return
    user32 = ctypes.windll.user32
    user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # HWND_TOPMOST, NOMOVE, NOSIZE and SHOWWINDOW.
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)


def _close_owned_window(hwnd: int) -> None:
    """Request normal draft-preserving shutdown of a verified native child."""
    if not hwnd or os.name != 'nt':
        return
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE, never terminate the process.



def make_click_through(widget_id):
    if os.name != 'nt':
        return
    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    hwnd = user32.GetAncestor(widget_id, 2)
    style = user32.GetWindowLongW(hwnd, -20)
    user32.SetWindowLongW(hwnd, -20, style | 0x20 | 0x80 | 0x08000000)
