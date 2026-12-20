"""Small double-buffered Win32 splash; uses only the Windows system APIs.
SPDX-License-Identifier: GPL-3.0-only
"""
import ctypes as c
from ctypes import wintypes as w
import math
import json
from pathlib import Path
import re
import sys
import threading
import time
import tomllib

WIDTH, HEIGHT = 472, 267
# Compact panel, about 30% smaller than the previous 675 x 382 layout. One
# uniform scale serves vectors, artwork, typography and native hit testing.
DESIGN_WIDTH, DESIGN_HEIGHT = 1350, 764
LAYOUT_SCALE = WIDTH / DESIGN_WIDTH
RIGHT_COLUMN = (618, 1312)
MINIMIZE = (1213, 18, 1271, 65)
CLOSE = (1282, 18, 1333, 65)
OPEN_ACTION = (654, 464, 982, 520)
EXIT_ACTION = (1019, 464, 1277, 520)
MASCOT_BOUNDS = (60, 120, 558, 644)
FRAME_RADIUS = 52
SCENE_SAMPLES = 2


def application_version(*,source_root=None,frozen_root=None):
    """Read the exact app version, never the independent patcher version."""
    try:
        if frozen_root is not None or (source_root is None and getattr(sys,'frozen',False)):
            folder=Path(frozen_root)if frozen_root is not None else Path(sys._MEIPASS)
            raw=(folder/'scriptneko-version.json').read_bytes()
            if len(raw)>4096:return ''
            value=json.loads(raw).get('version')
        else:
            folder=Path(source_root)if source_root is not None else Path(__file__).resolve().parents[1]
            value=tomllib.loads((folder/'pyproject.toml').read_text('utf8'))['project']['version']
        return value if isinstance(value,str)and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}',value)else''
    except(OSError,ValueError,KeyError,TypeError,AttributeError):return ''


def composition_scale(dpi=96, work_width=None, work_height=None):
    device=max(1,float(dpi)/96)
    if work_width is not None:device=min(device,(work_width-40)/WIDTH)
    if work_height is not None:device=min(device,(work_height-40)/HEIGHT)
    return max(.5,device)*LAYOUT_SCALE


def contain_rect(width, height, bounds):
    """Center an image inside bounds using one aspect-preserving scale."""
    if width<=0 or height<=0:raise ValueError('Positive image dimensions required')
    left,top,right,bottom=bounds
    scale=min((right-left)/width,(bottom-top)/height)
    fitted_width,fitted_height=width*scale,height*scale
    return left+(right-left-fitted_width)/2,top+(bottom-top-fitted_height)/2,fitted_width,fitted_height


def wordmark_positions(measure, left=RIGHT_COLUMN[0], right=RIGHT_COLUMN[1], *,version_width=0,gap=0):
    """Center the two color runs as one word; both use one measured baseline."""
    prefix, suffix = measure('Script'), measure('Neko')
    total=prefix+suffix+(gap+version_width if version_width else 0)
    start = (left + right - total) / 2
    return start, start + prefix, total


def control_at(x, y, *, ready=False, error=False, tray=True):
    def inside(box):
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]
    if inside(MINIMIZE):return 'minimize'
    if inside(CLOSE):return 'close-error' if error else 'stop'
    if ready and not tray:
        if inside(OPEN_ACTION):return 'open'
        if inside(EXIT_ACTION):return 'stop'
    if error and inside(EXIT_ACTION):return 'close-error'
    return None


class NativeCanvas:
    """Antialiased vectors/PNG decode through the Windows-provided GDI+ API."""
    class RECTF(c.Structure):
        _fields_=[('x',c.c_float),('y',c.c_float),('width',c.c_float),('height',c.c_float)]
    class POINTF(c.Structure):
        _fields_=[('x',c.c_float),('y',c.c_float)]
    class STARTUP(c.Structure):
        _fields_=[('version',w.UINT),('callback',c.c_void_p),('background',w.BOOL),('codecs',w.BOOL)]

    def __init__(self, logo):
        self.api=c.WinDLL('gdiplus',use_last_error=True)
        pointer=c.c_void_p; output=c.POINTER(pointer); floating=c.c_float; integer=c.c_int
        bindings=[
            ('GdiplusStartup',[c.POINTER(c.c_size_t),c.POINTER(self.STARTUP),pointer]),
            ('GdipCreateFromHDC',[w.HDC,output]),('GdipDeleteGraphics',[pointer]),
            ('GdipSetSmoothingMode',[pointer,integer]),('GdipSetInterpolationMode',[pointer,integer]),
            ('GdipSetPixelOffsetMode',[pointer,integer]),
            ('GdipSetCompositingMode',[pointer,integer]),
            ('GdipCreateBitmapFromHBITMAP',[w.HBITMAP,w.HPALETTE,output]),
            ('GdipCreateBitmapFromScan0',[integer,integer,integer,integer,pointer,output]),
            ('GdipGetImageGraphicsContext',[pointer,output]),('GdipGraphicsClear',[pointer,w.DWORD]),
            ('GdipCreateTexture',[pointer,integer,output]),('GdipFlush',[pointer,integer]),
            ('GdipLoadImageFromFile',[w.LPCWSTR,output]),('GdipDisposeImage',[pointer]),
            ('GdipGetImageWidth',[pointer,c.POINTER(w.UINT)]),('GdipGetImageHeight',[pointer,c.POINTER(w.UINT)]),
            ('GdipDrawImageRectRectI',[pointer,pointer]+[integer]*9+[pointer,pointer,pointer]),
            ('GdipCreateSolidFill',[w.DWORD,output]),('GdipDeleteBrush',[pointer]),
            ('GdipCreateLineBrushFromRect',[c.POINTER(self.RECTF),w.DWORD,w.DWORD,integer,integer,output]),
            ('GdipFillRectangle',[pointer,pointer,floating,floating,floating,floating]),
            ('GdipFillEllipse',[pointer,pointer,floating,floating,floating,floating]),
            ('GdipCreatePath',[integer,output]),('GdipDeletePath',[pointer]),
            ('GdipAddPathArc',[pointer]+[floating]*6),('GdipClosePathFigure',[pointer]),
            ('GdipAddPathBezier',[pointer]+[floating]*8),
            ('GdipFillPath',[pointer,pointer,pointer]),
            ('GdipCreatePen1',[w.DWORD,floating,integer,output]),('GdipDeletePen',[pointer]),
            ('GdipDrawPath',[pointer,pointer,pointer]),
            ('GdipDrawLine',[pointer,pointer]+[floating]*4),
            ('GdipFillPolygon',[pointer,pointer,c.POINTER(self.POINTF),integer,integer]),
        ]
        for name,args in bindings:
            fn=getattr(self.api,name);fn.argtypes=args;fn.restype=integer
        self.api.GdiplusShutdown.argtypes=[c.c_size_t];self.api.GdiplusShutdown.restype=None
        self.token=c.c_size_t();self.check(self.api.GdiplusStartup(c.byref(self.token),c.byref(self.STARTUP(1,None,False,False)),None))
        self.logo=pointer()
        if self.api.GdipLoadImageFromFile(str(logo),c.byref(self.logo))!=0:self.logo=None
        self.logo_size=None
        if self.logo:
            width,height=w.UINT(),w.UINT()
            if (self.api.GdipGetImageWidth(self.logo,c.byref(width))==0 and
                    self.api.GdipGetImageHeight(self.logo,c.byref(height))==0 and
                    0<width.value<=4096 and 0<height.value<=4096):
                self.logo_size=(width.value,height.value)
            else:self.api.GdipDisposeImage(self.logo);self.logo=None

    @staticmethod
    def check(status):
        if status:raise OSError('Windows graphics operation failed ('+str(status)+')')

    def graphics(self, dc):
        output=c.c_void_p();self.check(self.api.GdipCreateFromHDC(dc,c.byref(output)))
        self.api.GdipSetSmoothingMode(output,4);self.api.GdipSetInterpolationMode(output,7)
        self.api.GdipSetPixelOffsetMode(output,4)
        return output

    def resample(self, bitmap, dc, width, height, source_width, source_height):
        image=c.c_void_p();self.check(self.api.GdipCreateBitmapFromHBITMAP(bitmap,None,c.byref(image)))
        gp=None
        try:
            gp=self.graphics(dc)
            self.check(self.api.GdipDrawImageRectRectI(gp,image,0,0,width,height,0,0,source_width,source_height,2,None,None,None))
        finally:
            if gp:self.api.GdipDeleteGraphics(gp)
            self.api.GdipDisposeImage(image)

    def brush(self, color, box=None, vertical=False):
        output=c.c_void_p()
        if isinstance(color,tuple):
            x,y,right,bottom=box;rect=self.RECTF(x,y,right-x,bottom-y)
            self.check(self.api.GdipCreateLineBrushFromRect(c.byref(rect),color[0],color[1],1 if vertical else 0,0,c.byref(output)))
        else:self.check(self.api.GdipCreateSolidFill(color,c.byref(output)))
        return output

    def shape(self, gp, box, color, *, radius=0, ellipse=False, border=None, vertical=False, width=1):
        brush=self.brush(color,box,vertical);path=None;pen=None
        x,y,right,bottom=box;ww,hh=right-x,bottom-y
        try:
            if radius:
                path=c.c_void_p();self.check(self.api.GdipCreatePath(0,c.byref(path)))
                r=min(radius,ww/2,hh/2)
                for xx,yy,start in [(x,y,180),(right-2*r,y,270),(right-2*r,bottom-2*r,0),(x,bottom-2*r,90)]:
                    self.check(self.api.GdipAddPathArc(path,xx,yy,2*r,2*r,start,90))
                self.api.GdipClosePathFigure(path);self.check(self.api.GdipFillPath(gp,brush,path))
                if border:
                    pen=c.c_void_p();self.check(self.api.GdipCreatePen1(border,width,2,c.byref(pen)))
                    self.check(self.api.GdipDrawPath(gp,pen,path))
            else:
                fn=self.api.GdipFillEllipse if ellipse else self.api.GdipFillRectangle
                self.check(fn(gp,brush,x,y,ww,hh))
        finally:
            if pen:self.api.GdipDeletePen(pen)
            if path:self.api.GdipDeletePath(path)
            self.api.GdipDeleteBrush(brush)

    def line(self, gp, points, color, width=1):
        pen=c.c_void_p();self.check(self.api.GdipCreatePen1(color,width,2,c.byref(pen)))
        try:
            for a,b in zip(points,points[1:]):self.check(self.api.GdipDrawLine(gp,pen,*a,*b))
        finally:self.api.GdipDeletePen(pen)

    def polygon(self, gp, points, color):
        brush=self.brush(color);array=(self.POINTF*len(points))(*(self.POINTF(*point) for point in points))
        try:self.check(self.api.GdipFillPolygon(gp,brush,array,len(points),0))
        finally:self.api.GdipDeleteBrush(brush)

    def curve(self, gp, start, segments, color, bounds):
        """Closed cubic shapes for the reference's smooth organic glass light."""
        path=c.c_void_p();self.check(self.api.GdipCreatePath(0,c.byref(path)))
        brush=self.brush(color,bounds)
        try:
            previous=start
            for first,second,end in segments:
                self.check(self.api.GdipAddPathBezier(path,*previous,*first,*second,*end));previous=end
            self.api.GdipClosePathFigure(path);self.check(self.api.GdipFillPath(gp,brush,path))
        finally:self.api.GdipDeleteBrush(brush);self.api.GdipDeletePath(path)

    def close(self):
        if self.logo:self.api.GdipDisposeImage(self.logo);self.logo=None
        self.logo_size=None
        if self.token:self.api.GdiplusShutdown(self.token);self.token=c.c_size_t()


class NativeFrame:
    """Persistent opaque GDI frame plus a native premultiplied-alpha edge.

    GDI text can clear alpha bytes. A GDI+ texture of the opaque RGB bitmap
    restores the entire interior to alpha255 before antialiasing just the
    rounded boundary into the PARGB surface. No Python pixel scan per frame.
    """
    class HEADER(c.Structure):
        _fields_=[('size',w.DWORD),('width',w.LONG),('height',w.LONG),('planes',w.WORD),
                  ('bits',w.WORD),('compression',w.DWORD),('image_size',w.DWORD),
                  ('xppm',w.LONG),('yppm',w.LONG),('used',w.DWORD),('important',w.DWORD)]
    class BLEND(c.Structure):
        _fields_=[('operation',c.c_ubyte),('flags',c.c_ubyte),('opacity',c.c_ubyte),('alpha',c.c_ubyte)]

    def __init__(self, splash, reference, width, height, radius):
        self.g,self.cv=splash.g,splash.canvas;self.width,self.height=width,height
        self.rgb_dc=self.rgb_bitmap=self.rgb_previous=None
        self.alpha_dc=self.alpha_bitmap=self.alpha_previous=None
        self.image=self.graphics=self.path=None;self.pixels=c.c_void_p()
        self.initialized=False
        g=self.g;cv=self.cv
        scale=width/DESIGN_WIDTH
        self.dynamic=tuple(round(value*scale)for value in (610,230,1320,704))
        g.CreateDIBSection.argtypes=[w.HDC,c.POINTER(self.HEADER),w.UINT,c.POINTER(c.c_void_p),w.HANDLE,w.DWORD]
        g.CreateDIBSection.restype=w.HBITMAP
        try:
            self.rgb_dc=g.CreateCompatibleDC(reference);self.rgb_bitmap=g.CreateCompatibleBitmap(reference,width,height)
            if not self.rgb_dc or not self.rgb_bitmap:raise OSError('Cannot allocate splash RGB frame')
            self.rgb_previous=g.SelectObject(self.rgb_dc,self.rgb_bitmap)
            self.alpha_dc=g.CreateCompatibleDC(reference)
            header=self.HEADER(c.sizeof(self.HEADER),width,-height,1,32,0,width*height*4,0,0,0,0)
            self.alpha_bitmap=g.CreateDIBSection(reference,c.byref(header),0,c.byref(self.pixels),None,0)
            if not self.alpha_dc or not self.alpha_bitmap:raise OSError('Cannot allocate splash alpha frame')
            self.alpha_previous=g.SelectObject(self.alpha_dc,self.alpha_bitmap)
            self.image=c.c_void_p();cv.check(cv.api.GdipCreateBitmapFromScan0(width,height,width*4,0xE200B,self.pixels,c.byref(self.image)))
            self.graphics=c.c_void_p();cv.check(cv.api.GdipGetImageGraphicsContext(self.image,c.byref(self.graphics)))
            cv.check(cv.api.GdipSetSmoothingMode(self.graphics,4));cv.check(cv.api.GdipSetPixelOffsetMode(self.graphics,4))
            self.path=c.c_void_p();cv.check(cv.api.GdipCreatePath(0,c.byref(self.path)))
            r=min(radius,width/2,height/2)
            for x,y,start in [(0,0,180),(width-2*r,0,270),(width-2*r,height-2*r,0),(0,height-2*r,90)]:
                cv.check(cv.api.GdipAddPathArc(self.path,x,y,2*r,2*r,start,90))
            cv.check(cv.api.GdipClosePathFigure(self.path))
        except BaseException:self.close();raise

    def composite(self):
        cv=self.cv;image=c.c_void_p();brush=c.c_void_p()
        cv.check(cv.api.GdipCreateBitmapFromHBITMAP(self.rgb_bitmap,None,c.byref(image)))
        try:
            if self.initialized:
                # SourceCopy on the opaque GDI+ snapshot restores glyph alpha;
                # GDI AlphaBlend can optimize to a raw copy and retain alpha0.
                left,top,right,bottom=self.dynamic
                cv.check(cv.api.GdipSetCompositingMode(self.graphics,1))
                cv.check(cv.api.GdipSetInterpolationMode(self.graphics,5))
                cv.check(cv.api.GdipDrawImageRectRectI(self.graphics,image,left,top,right-left,bottom-top,
                    left,top,right-left,bottom-top,2,None,None,None))
                cv.check(cv.api.GdipFlush(self.graphics,1))
                return self.alpha_dc
            cv.check(cv.api.GdipCreateTexture(image,4,c.byref(brush)))
            cv.check(cv.api.GdipGraphicsClear(self.graphics,0))
            cv.check(cv.api.GdipFillPath(self.graphics,brush,self.path))
            cv.check(cv.api.GdipFlush(self.graphics,1))
            self.initialized=True
        finally:
            if brush:cv.api.GdipDeleteBrush(brush)
            cv.api.GdipDisposeImage(image)
        return self.alpha_dc

    def close(self):
        cv=self.cv;g=self.g
        if self.path:cv.api.GdipDeletePath(self.path);self.path=None
        if self.graphics:cv.api.GdipDeleteGraphics(self.graphics);self.graphics=None
        if self.image:cv.api.GdipDisposeImage(self.image);self.image=None
        for prefix in ('rgb','alpha'):
            dc=getattr(self,prefix+'_dc');bitmap=getattr(self,prefix+'_bitmap');old=getattr(self,prefix+'_previous')
            if dc and old:g.SelectObject(dc,old)
            if bitmap:g.DeleteObject(bitmap);setattr(self,prefix+'_bitmap',None)
            if dc:g.DeleteDC(dc);setattr(self,prefix+'_dc',None)


class Splash:
    """Own all window/GDI objects on the caller thread; workers update state only."""
    def __init__(self, icon, *, polish=False):
        self.icon_path = str(Path(icon).resolve())
        self.polish = polish
        self.version = application_version()
        self.lock = threading.Lock()
        self.status = 'Uruchamianie aplikacji' if polish else 'Starting your workspace'
        self.detail = 'Przygotowujemy lokalne środowisko.' if polish else 'Preparing your local environment.'
        self.done = False
        self.ready = False
        self.error = False
        self.hidden = False
        self.hwnd = None
        self.started = time.monotonic()
        self.on_open = self.on_stop = lambda: None
        self.tray = None
        self.tray_ready = False
        self.request_show = False
        self.canvas = None
        self.background = None
        self.frame = None
        self._bind()

    def update(self, status, detail=''):
        with self.lock:
            self.status, self.detail = status, detail

    def finish(self):
        with self.lock:
            self.ready = True
            self.status = 'ScriptNeko jest gotowe' if self.polish else 'ScriptNeko is ready'
            self.detail = 'Aplikacja działa lokalnie. Steruj nią przez ikonę obok zegara.' if self.polish else 'Your local workspace is running. Use the icon beside the clock to open or exit.'

    def close(self):
        with self.lock:
            self.done = True

    def set_callbacks(self, open_workspace, stop):
        self.on_open, self.on_stop = open_workspace, stop

    def fail(self, status, detail):
        with self.lock:
            self.status, self.detail, self.error = status, detail, True
            self.ready = False
            self.request_show = True

    def restarting(self):
        with self.lock:
            self.ready = self.tray_ready = False
            self.request_show = True

    def _bind(self):
        self.u = c.WinDLL('user32', use_last_error=True)
        self.g = c.WinDLL('gdi32', use_last_error=True)
        self.k = c.WinDLL('kernel32', use_last_error=True)
        self.proc_type = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        class WNDCLASS(c.Structure):
            _fields_ = [('style', w.UINT), ('proc', self.proc_type), ('cls_extra', c.c_int),
                        ('wnd_extra', c.c_int), ('instance', w.HINSTANCE), ('icon', w.HICON),
                        ('cursor', w.HANDLE), ('background', w.HBRUSH), ('menu', w.LPCWSTR), ('name', w.LPCWSTR)]
        class PAINT(c.Structure):
            _fields_ = [('dc', w.HDC), ('erase', w.BOOL), ('rect', w.RECT),
                        ('restore', w.BOOL), ('update', w.BOOL), ('reserved', c.c_byte * 32)]
        self.WNDCLASS, self.PAINT = WNDCLASS, PAINT
        bindings = [
            (self.k, 'GetModuleHandleW', [w.LPCWSTR], w.HMODULE),
            (self.u, 'RegisterClassW', [c.POINTER(WNDCLASS)], w.WORD),
            (self.u, 'CreateWindowExW', [w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,c.c_void_p], w.HWND),
            (self.u, 'DefWindowProcW', [w.HWND,w.UINT,w.WPARAM,w.LPARAM], c.c_ssize_t),
            (self.u, 'LoadImageW', [w.HINSTANCE,w.LPCWSTR,w.UINT,c.c_int,c.c_int,w.UINT], w.HANDLE),
            (self.u, 'LoadCursorW', [w.HINSTANCE,c.c_void_p], w.HANDLE),
            (self.u, 'BeginPaint', [w.HWND,c.POINTER(PAINT)], w.HDC),
            (self.u, 'EndPaint', [w.HWND,c.POINTER(PAINT)], w.BOOL),
            (self.u, 'FillRect', [w.HDC,c.POINTER(w.RECT),w.HBRUSH], c.c_int),
            (self.u, 'DrawTextW', [w.HDC,w.LPCWSTR,c.c_int,c.POINTER(w.RECT),w.UINT], c.c_int),
            (self.u, 'DrawIconEx', [w.HDC,c.c_int,c.c_int,w.HICON,c.c_int,c.c_int,w.UINT,w.HBRUSH,w.UINT], w.BOOL),
            (self.u, 'SetTimer', [w.HWND,c.c_size_t,w.UINT,c.c_void_p], c.c_size_t),
            (self.u, 'KillTimer', [w.HWND,c.c_size_t], w.BOOL),
            (self.u, 'ShowWindow', [w.HWND,c.c_int], w.BOOL),
            (self.u, 'UpdateWindow', [w.HWND], w.BOOL),
            (self.u, 'GetMessageW', [c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT], w.BOOL),
            (self.u, 'TranslateMessage', [c.POINTER(w.MSG)], w.BOOL),
            (self.u, 'DispatchMessageW', [c.POINTER(w.MSG)], c.c_ssize_t),
            (self.u, 'InvalidateRect', [w.HWND,c.POINTER(w.RECT),w.BOOL], w.BOOL),
            (self.u, 'DestroyWindow', [w.HWND], w.BOOL),
            (self.u, 'DestroyIcon', [w.HICON], w.BOOL),
            (self.u, 'PostQuitMessage', [c.c_int], None),
            (self.u, 'UnregisterClassW', [w.LPCWSTR,w.HINSTANCE], w.BOOL),
            (self.u, 'CreatePopupMenu', [], w.HMENU),
            (self.u, 'AppendMenuW', [w.HMENU,w.UINT,c.c_size_t,w.LPCWSTR], w.BOOL),
            (self.u, 'TrackPopupMenu', [w.HMENU,w.UINT,c.c_int,c.c_int,c.c_int,w.HWND,c.c_void_p], w.UINT),
            (self.u, 'DestroyMenu', [w.HMENU], w.BOOL),
            (self.u, 'SetForegroundWindow', [w.HWND], w.BOOL),
            (self.u, 'GetCursorPos', [c.POINTER(w.POINT)], w.BOOL),
            (self.u, 'ScreenToClient', [w.HWND,c.POINTER(w.POINT)], w.BOOL),
            (self.u, 'UpdateLayeredWindow', [w.HWND,w.HDC,c.POINTER(w.POINT),c.POINTER(w.SIZE),w.HDC,c.POINTER(w.POINT),w.DWORD,c.POINTER(NativeFrame.BLEND),w.DWORD], w.BOOL),
            (self.g, 'CreateSolidBrush', [w.DWORD], w.HBRUSH),
            (self.g, 'CreateCompatibleDC', [w.HDC], w.HDC),
            (self.g, 'CreateCompatibleBitmap', [w.HDC,c.c_int,c.c_int], w.HBITMAP),
            (self.g, 'SelectObject', [w.HDC,w.HGDIOBJ], w.HGDIOBJ),
            (self.g, 'DeleteObject', [w.HGDIOBJ], w.BOOL),
            (self.g, 'DeleteDC', [w.HDC], w.BOOL),
            (self.g, 'SetTextColor', [w.HDC,w.DWORD], w.DWORD),
            (self.g, 'SetBkMode', [w.HDC,c.c_int], c.c_int),
            (self.g, 'SetTextAlign', [w.HDC,w.UINT], w.UINT),
            (self.g, 'SetTextCharacterExtra', [w.HDC,c.c_int], c.c_int),
            (self.g, 'GetTextExtentPoint32W', [w.HDC,w.LPCWSTR,c.c_int,c.POINTER(w.SIZE)], w.BOOL),
            (self.g, 'TextOutW', [w.HDC,c.c_int,c.c_int,w.LPCWSTR,c.c_int], w.BOOL),
            (self.g, 'BitBlt', [w.HDC,c.c_int,c.c_int,c.c_int,c.c_int,w.HDC,c.c_int,c.c_int,w.DWORD], w.BOOL),
            (self.g, 'CreateFontW', [c.c_int]*5+[w.DWORD]*8+[w.LPCWSTR], w.HFONT),
            (self.g, 'GdiFlush', [], w.BOOL),
        ]
        for library, name, args, result in bindings:
            fn = getattr(library,name); fn.argtypes, fn.restype = args, result

    def tray_icon(self, operation=0):
        class NOTIFYICON(c.Structure):
            _fields_=[('size',w.DWORD),('hwnd',w.HWND),('id',w.UINT),('flags',w.UINT),
                      ('message',w.UINT),('icon',w.HICON),('tip',w.WCHAR*128),
                      ('state',w.DWORD),('mask',w.DWORD),('info',w.WCHAR*256),
                      ('version',w.UINT),('title',w.WCHAR*64),('info_flags',w.DWORD),
                      ('guid',c.c_byte*16),('balloon',w.HICON)]
        shell=c.WinDLL('shell32',use_last_error=True)
        shell.Shell_NotifyIconW.argtypes=[w.DWORD,c.POINTER(NOTIFYICON)]
        shell.Shell_NotifyIconW.restype=w.BOOL
        data=NOTIFYICON();data.size=c.sizeof(data);data.hwnd=self.hwnd
        data.id=1;data.flags=7;data.message=0x8015;data.icon=self.icon
        data.tip='ScriptNeko — '+('Running' if self.ready else 'Starting')
        if not shell.Shell_NotifyIconW(operation,c.byref(data)) and operation==0:
            return False  # Keep the visible window as the lifecycle fallback.
        self.tray=data
        return True

    def tray_menu(self):
        menu=self.u.CreatePopupMenu()
        try:
            self.u.AppendMenuW(menu,0 if self.ready else 1,1001,'Otwórz ScriptNeko' if self.polish else 'Open ScriptNeko')
            self.u.AppendMenuW(menu,0,1002,'Zakończ ScriptNeko' if self.polish else 'Exit ScriptNeko')
            point=w.POINT();self.u.GetCursorPos(c.byref(point));self.u.SetForegroundWindow(self.hwnd)
            selected=self.u.TrackPopupMenu(menu,0x100|0x80,point.x,point.y,0,self.hwnd,None)
            if selected==1001:self.on_open()
            elif selected==1002:self.on_stop()
        finally:
            self.u.DestroyMenu(menu)

    @staticmethod
    def rgb(color):
        return color[0] | color[1] << 8 | color[2] << 16

    def fill(self, dc, box, color):
        brush = self.g.CreateSolidBrush(self.rgb(color))
        try:
            self.u.FillRect(dc, c.byref(w.RECT(*map(self.px,box))), brush)
        finally:
            self.g.DeleteObject(brush)

    def text(self, dc, text, box, size, color=(238,235,252), weight=400, flags=0, spacing=0):
        font = self.g.CreateFontW(-self.px(size),0,0,0,weight,0,0,0,1,0,0,5,0,'Segoe UI')
        old = self.g.SelectObject(dc,font)
        self.g.SetBkMode(dc,1);self.g.SetTextColor(dc,self.rgb(color))
        previous_spacing=self.g.SetTextCharacterExtra(dc,self.px(spacing))
        try:
            self.u.DrawTextW(dc,text,-1,c.byref(w.RECT(*map(self.px,box))),flags | 0x800)
        finally:
            self.g.SetTextCharacterExtra(dc,previous_spacing)
            self.g.SelectObject(dc,old);self.g.DeleteObject(font)

    def wordmark(self, dc):
        font=self.g.CreateFontW(-self.px(72),0,0,0,700,0,0,0,1,0,0,5,0,'Segoe UI')
        old=self.g.SelectObject(dc,font);alignment=self.g.SetTextAlign(dc,24)
        self.g.SetBkMode(dc,1)
        def measure(value):
            size=w.SIZE();self.g.GetTextExtentPoint32W(dc,value,len(value),c.byref(size))
            return size.cx/self.scale
        small=None
        try:
            version='v'+self.version if getattr(self,'version','')else''
            version_width=0
            if version:
                small=self.g.CreateFontW(-self.px(21),0,0,0,500,0,0,0,1,0,0,5,0,'Segoe UI')
                self.g.SelectObject(dc,small);version_width=measure(version);self.g.SelectObject(dc,font)
            start,suffix,_=wordmark_positions(measure,version_width=version_width,gap=16)
            baseline=self.px(148)
            self.g.SetTextColor(dc,self.rgb((251,249,255)))
            self.g.TextOutW(dc,self.px(start),baseline,'Script',6)
            colors=[(181,162,255),(196,148,255),(215,139,249),(230,143,242)]
            for index,letter in enumerate('Neko'):
                self.g.SetTextColor(dc,self.rgb(colors[index]))
                self.g.TextOutW(dc,self.px(suffix+measure('Neko'[:index])),baseline,letter,1)
            if version:
                version_x=suffix+measure('Neko')+16
                self.g.SelectObject(dc,small);self.g.SetTextColor(dc,self.rgb((194,178,222)))
                self.g.TextOutW(dc,self.px(version_x),baseline,version,len(version))
        finally:
            self.g.SetTextAlign(dc,alignment);self.g.SelectObject(dc,old);self.g.DeleteObject(font)
            if small:self.g.DeleteObject(small)

    def _scene(self, screen):
        """Supersample static edges once; animation reuses the final-size cache."""
        scale=self.scale
        try:
            self.scale=scale*SCENE_SAMPLES
            self._static_scene(screen)
        finally:self.scale=scale
        high=self.background;self.background=None
        dc=bitmap=previous=None
        try:
            dc=self.g.CreateCompatibleDC(screen)
            bitmap=self.g.CreateCompatibleBitmap(screen,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT))
            previous=self.g.SelectObject(dc,bitmap)
            self.g.GdiFlush()
            self.canvas.resample(high[1],dc,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT),
                round(DESIGN_WIDTH*scale*SCENE_SAMPLES),round(DESIGN_HEIGHT*scale*SCENE_SAMPLES))
            self.background=(dc,bitmap,previous)
            return dc
        except BaseException:
            if dc and previous:self.g.SelectObject(dc,previous)
            if bitmap:self.g.DeleteObject(bitmap)
            if dc:self.g.DeleteDC(dc)
            raise
        finally:
            if high:
                self.g.SelectObject(high[0],high[2]);self.g.DeleteObject(high[1]);self.g.DeleteDC(high[0])

    def _static_scene(self, screen):
        """Draw the unchanged layout at the selected cache sampling scale."""
        dc=self.g.CreateCompatibleDC(screen)
        bitmap=self.g.CreateCompatibleBitmap(screen,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT))
        previous=self.g.SelectObject(dc,bitmap);self.background=(dc,bitmap,previous)
        gp=self.canvas.graphics(dc);cv=self.canvas
        box=lambda values:tuple(value*self.scale for value in values)
        points=lambda values:[(x*self.scale,y*self.scale)for x,y in values]
        def shape(values,color,**kw):
            if 'radius'in kw:kw['radius']*=self.scale
            cv.shape(gp,box(values),color,**kw)
        def line(values,color,width=1):cv.line(gp,points(values),color,width*self.scale)
        def curve(start,segments,color,bounds):
            cv.curve(gp,points([start])[0],[[points([point])[0]for point in segment]for segment in segments],color,box(bounds))
        def ray(start,end):
            line([start,end],0xFFD8B5FF,12)
            for x,y in (start,end):shape((x-6,y-6,x+6,y+6),0xFFD8B5FF,ellipse=True)
        try:
            # Organic purple glass light, not the former window-pane motif.
            shape((0,0,DESIGN_WIDTH,DESIGN_HEIGHT),(0xFF8064D1,0xFF1B1F38))
            shape((0,0,DESIGN_WIDTH,DESIGN_HEIGHT),(0x0D9D75E0,0x4C211E3D),vertical=True)
            for index in range(28):
                radius=340-index*9
                shape((170-radius,260-radius,170+radius,260+radius),0x05D9BAFF,ellipse=True)
            curve((0,0),[
                ((120,0),(280,0),(418,0)),
                ((370,60),(365,116),(266,121)),
                ((130,120),(31,184),(0,330)),
                ((0,220),(0,100),(0,0))],(0xFFB593F5,0xFF9A73E0),(0,0,418,330))
            curve((0,641),[
                ((80,493),(244,414),(408,480)),
                ((482,521),(492,698),(565,764)),
                ((380,764),(160,764),(0,764)),
                ((0,725),(0,680),(0,641))],0x1E392C91,(0,425,565,764))
            # Center the unmodified mascot in the complete left column.
            if cv.logo and cv.logo_size:
                width,height=cv.logo_size
                x,y,ww,hh=contain_rect(width,height,MASCOT_BOUNDS)
                cv.check(cv.api.GdipDrawImageRectRectI(gp,cv.logo,self.px(x),self.px(y),self.px(ww),self.px(hh),0,0,width,height,2,None,None,None))
            ray((463,140),(470,119));ray((485,156),(502,138));ray((513,170),(531,164))
            # Status content rests directly on the window; no outer panel.
            shape((653,312,747,406),(0xE6A177E9,0xCA5C478F),radius=25,border=0xBDAD85E5,width=1.5*self.scale)
            for offset,color in [(20,0xFFC4A0FF),(10,0xFFDEC2FF),(0,0xFFF0DBFF)]:
                cv.polygon(gp,points([(676,346+offset),(701,331+offset),(726,346+offset),(701,361+offset)]),color)
            line([(654,558),(1277,558)],0x557B639C,1.5)
            # Subtitle rules, functional native controls and luminous frame.
            line([(716,185),(757,185)],0xA79777C7,2)
            line([(1178,185),(1221,185)],0xA79777C7,2)
            line([(1234,40),(1255,40)],0xFFE9DEFC,3)
            line([(1298,30),(1318,50)],0xFFE9DEFC,3)
            line([(1318,30),(1298,50)],0xFFE9DEFC,3)
            # One outline follows the same outer radius as the alpha contour.
            # Inset one + radius(R-1) + half a two-unit stroke share one edge.
            shape((1,1,DESIGN_WIDTH-1,DESIGN_HEIGHT-1),0x003C2B62,radius=FRAME_RADIUS-1,border=0xCFD4B8FF,width=2*self.scale)
        finally:cv.api.GdipDeleteGraphics(gp)
        if not cv.logo and self.icon:
            x,y,width,height=contain_rect(256,256,MASCOT_BOUNDS)
            self.u.DrawIconEx(dc,self.px(x),self.px(y),self.icon,self.px(width),self.px(height),0,None,3)
        self.wordmark(dc)
        self.text(dc,'GAME LOCALIZATION WORKSPACE',(RIGHT_COLUMN[0],173,RIGHT_COLUMN[1],207),20,(215,196,244),flags=1,spacing=2)
        self.text(dc,'TŁUMACZ · POPRAWIAJ · WSPÓŁPRACUJ'if self.polish else'TRANSLATE · REVIEW · COLLABORATE',
                  (654,588,1277,638),22,(230,220,246),500,flags=1)
        return dc

    def draw(self, dc):
        background=self.background[0] if self.background else self._scene(dc)
        self.g.BitBlt(dc,0,0,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT),background,0,0,0x00CC0020)
        with self.lock:
            status,detail,error,ready=self.status,self.detail,self.error,self.ready
        gp=self.canvas.graphics(dc)
        try:
            if ready and not self.tray:
                for bounds in (OPEN_ACTION,EXIT_ACTION):
                    self.canvas.shape(gp,tuple(v*self.scale for v in bounds),(0xE28D65DC,0xDE614B9E),radius=self.px(10),border=0x8AAE8AE4)
            elif error:
                self.canvas.shape(gp,tuple(v*self.scale for v in EXIT_ACTION),0xDE7958BA,radius=self.px(10),border=0x8AAE8AE4)
            else:
                self.canvas.shape(gp,tuple(v*self.scale for v in (654,474,1277,496)),0xA4433A75,radius=self.px(11),border=0x779B83DA)
                phase=(time.monotonic()-self.started)%2.4/2.4
                at=654+(623-210)*(.5-.5*math.cos(phase*math.tau))
                self.canvas.shape(gp,tuple(v*self.scale for v in (at-4,470,at+214,500)),0x188C61F9,radius=self.px(15))
                self.canvas.shape(gp,tuple(v*self.scale for v in (at,475,at+210,495)),(0xFFBAA8FF,0xFFF0D7FF),radius=self.px(10),border=0xC9EFDAFF)
        finally:self.canvas.api.GdipDeleteGraphics(gp)
        self.text(dc,status,(777,317,1290,364),34,(251,237,246) if error else (250,247,255),600,0x10)
        self.text(dc,detail,(777,369,1280,431),22,(214,197,237),400,0x10)
        if ready and not self.tray:
            self.text(dc,'Otwórz' if self.polish else 'Open',(654,471,982,518),26,weight=600,flags=1)
            self.text(dc,'Zakończ' if self.polish else 'Exit',(1019,471,1277,518),26,weight=600,flags=1)
        elif error:self.text(dc,'Zamknij' if self.polish else 'Close',(1019,471,1277,518),26,weight=600,flags=1)

    def paint(self, hwnd):
        ps = self.PAINT(); screen = self.u.BeginPaint(hwnd,c.byref(ps))
        try:
            if self.frame is None:
                self.frame=NativeFrame(self,screen,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT),FRAME_RADIUS*self.scale)
            self.draw(self.frame.rgb_dc);self.g.GdiFlush()
            source=self.frame.composite();size=w.SIZE(self.frame.width,self.frame.height);origin=w.POINT(0,0)
            blend=NativeFrame.BLEND(0,0,255,1)
            if not self.u.UpdateLayeredWindow(hwnd,None,None,c.byref(size),source,c.byref(origin),0,c.byref(blend),2):
                raise c.WinError(c.get_last_error())
        finally:self.u.EndPaint(hwnd,c.byref(ps))

    def run(self):
        try:
            self.u.SetProcessDpiAwarenessContext.argtypes=[c.c_void_p]
            self.u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
        except (AttributeError,OSError):
            pass
        dpi=96
        try:
            self.u.GetDpiForSystem.restype=w.UINT
            dpi=self.u.GetDpiForSystem()
        except AttributeError:
            pass
        work=w.RECT()
        self.u.SystemParametersInfoW(0x30,0,c.byref(work),0)
        self.scale=composition_scale(dpi,work.right-work.left,work.bottom-work.top)
        self.px=lambda v:round(v*self.scale)
        logo=(Path(sys._MEIPASS)/'scriptneko-mascot.png' if getattr(sys,'frozen',False)
              else Path(__file__).resolve().parent/'launcher_assets/scriptneko-mascot.png')
        self.canvas=NativeCanvas(logo)
        self.icon=self.u.LoadImageW(None,self.icon_path,1,self.px(256),self.px(256),0x10)
        instance=self.k.GetModuleHandleW(None)
        name='ScriptNekoStartup_'+str(id(self))
        self.callback=self.proc_type(self._proc)
        wc=self.WNDCLASS(0,self.callback,0,0,instance,self.icon,self.u.LoadCursorW(None,c.c_void_p(32512)),None,None,name)
        if not self.u.RegisterClassW(c.byref(wc)):
            raise c.WinError(c.get_last_error())
        x=work.left+(work.right-work.left-self.px(DESIGN_WIDTH))//2
        y=work.top+(work.bottom-work.top-self.px(DESIGN_HEIGHT))//2
        try:
            self.hwnd=self.u.CreateWindowExW(0x40000|0x80000,name,'ScriptNeko — Starting',0x80000000|0x10000000,x,y,self.px(DESIGN_WIDTH),self.px(DESIGN_HEIGHT),None,None,instance,None)
            if not self.hwnd:
                raise c.WinError(c.get_last_error())
            try:
                # The alpha surface/one painted outline own the corners. Do not
                # add Windows' different-radius frame around that contour.
                dwm=c.WinDLL('dwmapi'); corner=c.c_int(1); border=w.DWORD(0xFFFFFFFE)
                dwm.DwmSetWindowAttribute.argtypes=[w.HWND,w.DWORD,c.c_void_p,w.DWORD]
                dwm.DwmSetWindowAttribute(self.hwnd,33,c.byref(corner),4)
                dwm.DwmSetWindowAttribute(self.hwnd,34,c.byref(border),4)
            except (OSError,AttributeError):
                pass
            self.u.SetTimer(self.hwnd,1,80,None)
            self.tray_icon()
            # The first ShowWindow may honor a launching shell's hidden startup
            # hint. This is the explicitly requested UI, never a console window.
            self.u.ShowWindow(self.hwnd,5);self.u.ShowWindow(self.hwnd,5);self.u.UpdateWindow(self.hwnd)
            msg=w.MSG()
            while self.u.GetMessageW(c.byref(msg),None,0,0)>0:
                self.u.TranslateMessage(c.byref(msg));self.u.DispatchMessageW(c.byref(msg))
        finally:
            if self.tray:self.tray_icon(2)
            self.u.UnregisterClassW(name,instance)
            if self.icon:self.u.DestroyIcon(self.icon)
            if self.frame:self.frame.close();self.frame=None
            if self.background:
                dc,bitmap,previous=self.background
                self.g.SelectObject(dc,previous);self.g.DeleteObject(bitmap);self.g.DeleteDC(dc)
                self.background=None
            if self.canvas:self.canvas.close();self.canvas=None

    def _proc(self, hwnd, message, wp, lp):
        if message==0xF:
            self.paint(hwnd);return 0
        if message==0x14:return 1
        if message==0x113:
            with self.lock:
                done,ready,show=self.done,self.ready,self.request_show
                self.request_show=False
            if show:
                self.hidden=False;self.u.ShowWindow(hwnd,5)
                if self.tray:self.tray_icon(1)
            if done:self.u.DestroyWindow(hwnd)
            elif ready and not self.tray_ready and self.tray:
                self.hidden=True;self.tray_ready=True;self.u.ShowWindow(hwnd,0);self.tray_icon(1)
            elif not self.hidden:self.u.InvalidateRect(hwnd,None,False)
            return 0
        if message==0x8015:
            if lp==0x203 and self.ready:self.on_open()
            elif lp==0x205:self.tray_menu()
            return 0
        if message==0x202:
            x,y=(lp&0xffff)/self.scale,((lp>>16)&0xffff)/self.scale
            action=control_at(x,y,ready=self.ready,error=self.error,tray=bool(self.tray))
            if action=='open':self.on_open()
            elif action=='stop':self.on_stop()
            elif action=='close-error':self.u.DestroyWindow(hwnd)
            elif action=='minimize':self.hidden=True;self.u.ShowWindow(hwnd,6)
            return 0
        if message==0x84:
            point=w.POINT(c.c_short(lp&0xffff).value,c.c_short((lp>>16)&0xffff).value)
            self.u.ScreenToClient(hwnd,c.byref(point))
            x,y=point.x/self.scale,point.y/self.scale
            return 2 if 0<y<190 and not control_at(x,y,ready=self.ready,error=self.error,tray=bool(self.tray)) else 1
        if message==0x10:
            if self.error:self.u.DestroyWindow(hwnd)
            else:self.on_stop()
            return 0
        if message==2:
            self.u.KillTimer(hwnd,1);self.u.PostQuitMessage(0);return 0
        return self.u.DefWindowProcW(hwnd,message,wp,lp)
