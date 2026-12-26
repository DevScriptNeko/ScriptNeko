// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // Drag feedback only. Dispose before resuming OCR, whose visibility guard
    // deliberately considers the entire window bounds, including the hole.
    internal sealed class CaptureOutline : Form
    {
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll",SetLastError=true)]
        private static extern bool SetWindowPos(IntPtr window,IntPtr after,int x,int y,int w,int h,uint flags);
        private Rectangle outlined;

        internal CaptureOutline()
        {
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.None;
            StartPosition=FormStartPosition.Manual;
            ShowInTaskbar=false;
            BackColor=Color.FromArgb(195,174,255);
            Opacity=0.88;
        }

        internal bool Displayed { get { return IsHandleCreated && IsWindowVisible(Handle); } }
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams
        {
            get
            {
                var cp=base.CreateParams;
                // WS_EX_NOACTIVATE | TOOLWINDOW | LAYERED | TRANSPARENT
                cp.ExStyle|=0x08000000|0x80|0x80000|0x20;
                return cp;
            }
        }

        internal void ShowAround(Rectangle source,float scale)
        {
            int edge=Math.Max(1,Math.Min(6,(int)Math.Round(1.5*scale)));
            var outer=Rectangle.Inflate(source,edge,edge);
            if (Displayed && Bounds==outer && source==outlined) return;
            if (Displayed) SetWindowPos(Handle,IntPtr.Zero,0,0,0,0,0x80|0x10|7);
            if (source.Width<=0 || source.Height<=0) return;
            Bounds=outer;
            var ring=new Region(new Rectangle(Point.Empty,outer.Size));
            ring.Exclude(new Rectangle(edge,edge,source.Width,source.Height));
            Region=ring;
            outlined=source;
            // HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
            if (!SetWindowPos(Handle,new IntPtr(-1),outer.X,outer.Y,outer.Width,outer.Height,0x10|0x40))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            Invalidate();
            Update();
        }
    }
}
