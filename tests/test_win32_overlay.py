"""Real Win32 acceptance using only our own off-screen synthetic windows."""
import os
import unittest


@unittest.skipUnless(os.name == 'nt', 'Windows API acceptance')
class Win32OverlayTests(unittest.TestCase):
    def setUp(self):
        import ctypes as c
        from ctypes import wintypes as w
        from scriptneko.adapters.win32_overlay import Win32Overlay
        self.c, self.w = c, w
        self.native = Win32Overlay(class_names=('Static',))
        self.api = self.native.api
        self.api.CreateWindowExW.argtypes = [w.DWORD,w.LPCWSTR,w.LPCWSTR,w.DWORD,c.c_int,c.c_int,c.c_int,c.c_int,w.HWND,w.HMENU,w.HINSTANCE,w.LPVOID]
        self.api.CreateWindowExW.restype = w.HWND
        self.api.DestroyWindow.argtypes = [w.HWND]; self.api.DestroyWindow.restype = w.BOOL
        self.api.ShowWindow.argtypes = [w.HWND,c.c_int]
        self.api.SetWindowTextW.argtypes = [w.HWND,w.LPCWSTR]
        self.api.GetWindowRect.argtypes = [w.HWND,c.POINTER(w.RECT)]
        self.api.GetForegroundWindow.restype = w.HWND
        self.api.PeekMessageW.argtypes = [c.POINTER(w.MSG),w.HWND,w.UINT,w.UINT,w.UINT]
        self.api.DispatchMessageW.argtypes = [c.POINTER(w.MSG)]
        self.api.DispatchMessageW.restype = w.LPARAM
        self.windows = []
        self.title = 'ScriptNeko Overlay [synthetic-window-test]'

    def window(self, title=None, style=0x00CF0000, exstyle=0):
        hwnd = self.api.CreateWindowExW(exstyle, 'Static', title or self.title, style,
                                       -30000,-30000,240,120,None,None,None,None)
        self.assertTrue(hwnd)
        self.windows.append(hwnd)
        self.api.ShowWindow(hwnd,4)  # SW_SHOWNOACTIVATE; never show on the user's monitors.
        return hwnd

    def tearDown(self):
        for hwnd in self.windows:
            if self.api.IsWindow(hwnd): self.api.DestroyWindow(hwnd)

    def test_exact_title_class_and_ambiguity(self):
        from scriptneko.adapters.win32_overlay import Win32Overlay
        from scriptneko.services.edits import EditError
        self.window(self.title+' extra')
        self.assertIsNone(self.native.bind(self.title,'test'))
        hwnd = self.window(self.title+' - Google Chrome')
        self.assertIsNone(Win32Overlay().bind(self.title,'production-class'))
        binding = self.native.bind(self.title,'test')
        self.assertEqual(binding.hwnd,hwnd)
        self.native.restore(binding)
        self.window()
        with self.assertRaisesRegex(EditError,'More than one'):
            self.native.bind(self.title,'test')

    def test_style_move_restore_preserve_focus_and_original_bits(self):
        from scriptneko.adapters.win32_overlay import CAPTION,LAYERED,TOPMOST
        hwnd = self.window()
        focus = self.api.GetForegroundWindow()
        binding = self.native.bind(self.title,'style')
        for opacity in (40,75,100):
            self.native.apply(binding, {'action':'style','opacity':opacity,'frameless':True})
            color,alpha,flags=self.w.COLORREF(),self.w.BYTE(),self.w.DWORD()
            self.assertTrue(self.api.GetLayeredWindowAttributes(hwnd,self.c.byref(color),self.c.byref(alpha),self.c.byref(flags)))
            self.assertEqual(alpha.value,round(255*opacity/100))
            self.assertFalse(self.native.long(hwnd,-16)&CAPTION)
        self.native.apply(binding,{'action':'style','opacity':80,'frameless':False})
        self.assertEqual(self.native.long(hwnd,-16)&CAPTION,binding.style&CAPTION)
        self.native.apply(binding,{'action':'move','x':-28000,'y':-28000})
        rect=self.w.RECT();self.api.GetWindowRect(hwnd,self.c.byref(rect))
        self.assertEqual((rect.left,rect.top),(-28000,-28000))
        self.assertEqual(self.api.GetForegroundWindow(),focus)
        # Navigation changes title; disposal must still restore the bound window.
        self.api.SetWindowTextW(hwnd,'synthetic navigation')
        self.native.restore(binding)
        self.assertEqual(self.native.long(hwnd,-16)&CAPTION,binding.style&CAPTION)
        self.assertEqual(self.native.long(hwnd,-20)&(LAYERED|TOPMOST),binding.exstyle&(LAYERED|TOPMOST))
        self.assertFalse(self.native.alive(binding))

    def test_existing_alpha_captionless_frame_and_lost_marker(self):
        from scriptneko.adapters.win32_overlay import CAPTION,LAYERED
        from scriptneko.services.edits import EditError
        hwnd=self.window(style=0x80000000,exstyle=LAYERED)
        self.assertTrue(self.api.SetLayeredWindowAttributes(hwnd,0,123,2))
        binding=self.native.bind(self.title,'layered')
        self.native.apply(binding,{'action':'style','opacity':40,'frameless':False})
        self.assertFalse(self.native.long(hwnd,-16)&CAPTION)
        self.native.restore(binding)
        color,alpha,flags=self.w.COLORREF(),self.w.BYTE(),self.w.DWORD()
        self.api.GetLayeredWindowAttributes(hwnd,self.c.byref(color),self.c.byref(alpha),self.c.byref(flags))
        self.assertEqual(alpha.value,123)
        binding=self.native.bind(self.title,'new')
        self.api.RemovePropW(hwnd,binding.marker)
        self.assertFalse(self.native.alive(binding))
        with self.assertRaises(EditError): self.native.apply(binding,{'action':'close'})
        self.assertTrue(self.api.IsWindow(hwnd))

    def test_close_is_posted_without_waiting_or_foreground_and_destroy_invalidates_binding(self):
        hwnd=self.window()
        binding=self.native.bind(self.title,'close')
        focus=self.api.GetForegroundWindow()
        self.native.apply(binding,{'action':'close'})
        # Posting, not SendMessage or focus polling: the window still exists until our pump.
        self.assertTrue(self.api.IsWindow(hwnd))
        self.assertEqual(self.api.GetForegroundWindow(),focus)
        message=self.w.MSG()
        while self.api.PeekMessageW(self.c.byref(message),hwnd,0,0,1):
            self.api.DispatchMessageW(self.c.byref(message))
        self.assertFalse(self.api.IsWindow(hwnd))
        self.assertFalse(self.native.alive(binding))
        self.native.restore(binding)  # Already destroyed is a safe no-op.

    def test_reload_without_release_restores_original_before_binding_again(self):
        from scriptneko.adapters.win32_overlay import CAPTION,LAYERED
        hwnd=self.window()
        old=self.native.bind(self.title,'before-reload')
        self.native.apply(old,{'action':'style','opacity':40,'frameless':True})
        self.api.SetWindowTextW(hwnd,'new registration title')
        new=self.native.bind('new registration title','after-reload')
        self.assertFalse(self.native.alive(old))
        self.assertEqual(new.style&CAPTION,old.style&CAPTION)
        self.assertEqual(new.exstyle&LAYERED,old.exstyle&LAYERED)
        self.native.restore(new)
