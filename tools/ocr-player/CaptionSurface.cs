// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // One interactive caption. As in the desktop overlay, the glyphs have their
    // own alpha. The native edit control retains its caret, selection and IME.
    internal abstract class CaptionSurface : Form
    {
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
        private readonly Timer animation=new Timer { Interval=16 };
        private readonly CaptionBackdrop backdrop;
        private int strip, inset=-1;
        private bool expanded, shown;
        private long leaveAt;
        private CaptionStyle style;

        internal CaptionBackdrop Backdrop { get { return backdrop; } }
        internal int HiddenHeight { get { return Math.Max(0,inset); } }
        internal int HeaderHeight { get { return strip; } }
        internal bool HeaderOpen { get { return expanded; } }
        internal Func<Point> Pointer { get; set; }
        internal Point PointerPosition { get { return Pointer==null ? Cursor.Position : Pointer(); } }
        internal abstract bool MovingCaption { get; }
        internal virtual void HoverBody(Point point) { }
        internal virtual void LeaveBody() { }

        protected CaptionSurface()
        {
            backdrop=new CaptionBackdrop(this);
            animation.Tick+=delegate { Animate(); };
        }

        protected void SetupSurface(CaptionStyle next,int header,bool reveal)
        {
            style=next;
            BackColor=next.Background;
            ForeColor=next.Ink;
            TransparencyKey=next.Background;
            Opacity=next.TextOpacity/100.0;
            strip=header;
            expanded=reveal;
            leaveAt=0;
            inset=-1;
            ClipHeader(reveal ? 0 : header);
        }

        private void ClipHeader(int top)
        {
            if (top==inset) return;
            inset=top;
            // Keep the entire layout fixed. Only the visible area changes.
            Region=top==0 ? null : new Region(new Rectangle(0,top,Width,Math.Max(1,Height-top)));
            if (shown) SyncBackdrop();
        }

        internal void ShowSurface()
        {
            shown=true;
            SyncBackdrop();
            WatchPointer(PointerPosition);
        }

        internal void HideSurface()
        {
            shown=expanded=false;
            animation.Stop();
            leaveAt=0;
            backdrop.Conceal();
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            ShowSurface();
        }

        protected override void OnSizeChanged(EventArgs e)
        {
            base.OnSizeChanged(e);
            if (inset>0)
            {
                int top=inset;
                inset=-1;
                ClipHeader(top);
            }
        }

        protected override void WndProc(ref Message message)
        {
            base.WndProc(ref message);
            if (message.Msg==0x47 && shown && !IsDisposed && !Disposing) SyncBackdrop(); // WM_WINDOWPOSCHANGED
        }

        private void SyncBackdrop()
        {
            if (!shown || style==null || !IsHandleCreated || Disposing || IsDisposed) return;
            if (!IsWindowVisible(Handle)) { backdrop.Conceal(); return; }
            var box=Desktop.WindowBounds(Handle);
            int top=HiddenHeight;
            backdrop.Place(Handle,new Rectangle(box.Left,box.Top+top,box.Width,box.Height-top),style);
        }

        internal void WatchPointer(Point screen)
        {
            if (!shown || IsDisposed || Disposing) return;
            var point=PointToClient(screen);
            if (MovingCaption || (point.Y>=HiddenHeight && ClientRectangle.Contains(point)))
            {
                leaveAt=0;
                expanded=true;
                if (!MovingCaption) HoverBody(point);
            }
            else
            {
                LeaveBody();
                if (expanded)
                {
                    if (leaveAt==0) leaveAt=Stopwatch.GetTimestamp()+Stopwatch.Frequency*3/10;
                    if (Stopwatch.GetTimestamp()>=leaveAt) { expanded=false; leaveAt=0; }
                }
            }
            if (inset!=(expanded ? 0 : strip) || leaveAt!=0) animation.Start();
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            WatchPointer(Pointer==null ? PointToScreen(e.Location) : PointerPosition);
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            WatchPointer(PointerPosition);
        }

        private void Animate()
        {
            if (!shown || IsDisposed) { animation.Stop(); return; }
            WatchPointer(PointerPosition);
            int target=expanded ? 0 : strip;
            int delta=Math.Max(1,(strip+4)/5);
            if (MovingCaption) ClipHeader(0);
            else ClipHeader(Math.Max(inset-delta,Math.Min(target,inset+delta)));
            if (target==inset && (!expanded || leaveAt==0)) animation.Stop();
        }

        // Mouse down in the revealed strip must keep it still until mouse up.
        internal void RevealHeader()
        {
            expanded=true;
            leaveAt=0;
            ClipHeader(0);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                shown=false;
                animation.Dispose();
                if (backdrop!=null) backdrop.Dispose();
            }
            base.Dispose(disposing);
        }
    }

    // Colour-keyed holes between glyphs route to this non-activating surface.
    // Forward only local mouse events to the control at that same screen point.
    internal sealed class CaptionBackdrop : Form
    {
        [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr h,int id,IntPtr w,IntPtr l);
        private readonly CaptionSurface ink;
        private CaptionStyle current;
        internal bool Displayed { get { return IsHandleCreated && IsWindowVisible(Handle); } }

        internal CaptionBackdrop(CaptionSurface ink)
        {
            this.ink=ink;
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.None;
            StartPosition=FormStartPosition.Manual;
            ShowInTaskbar=false;
            DoubleBuffered=true;
        }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp=base.CreateParams;
                cp.ExStyle|=0x08000000|0x80; // NOACTIVATE | TOOLWINDOW
                return cp;
            }
        }
        internal void Place(IntPtr foreground,Rectangle rect,CaptionStyle style)
        {
            if (IsDisposed || rect.Width<=0 || rect.Height<=0) return;
            bool repaint=current!=style || !Displayed;
            if (current!=style)
            {
                current=style;
                BackColor=style.Background;
                // Zero-alpha HWNDs pass clicks to the game. Keep the minimum
                // nonzero alpha as a mouse target even for a clear background.
                Opacity=Math.Max(1.0/255,style.BackdropAlpha);
            }
            if (!SetWindowPos(Handle,foreground,rect.X,rect.Y,rect.Width,rect.Height,0x10|0x40)) return;
            if (repaint) { Invalidate(); Update(); }
        }

        internal void Conceal()
        {
            if (Displayed) SetWindowPos(Handle,IntPtr.Zero,0,0,0,0,0x80|0x10|7);
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg==0x21) { m.Result=new IntPtr(3); return; } // MA_NOACTIVATE
            if (m.Msg>=0x200 && m.Msg<=0x20a && ink!=null && !ink.IsDisposed && ink.IsHandleCreated)
            {
                if (!ink.Enabled || !IsWindowVisible(ink.Handle)) return;
                int xy=unchecked((int)m.LParam.ToInt64());
                var pt=new Point((short)xy,(short)(xy>>16));
                if (m.Msg!=0x20a) pt=PointToScreen(pt);
                var local=ink.PointToClient(pt);
                if (!ink.ClientRectangle.Contains(local) || local.Y<ink.HiddenHeight) return;
                // Native hit testing skips colour-keyed pixels, including the
                // empty part of the TextBox. Use the actual control bounds.
                Control target=ink;
                foreach (Control child in ink.Controls)
                    if (child.Visible && child.Enabled && child.Bounds.Contains(local)) { target=child; break; }
                var point=target.PointToClient(pt);
                if (m.Msg==0x200) ink.WatchPointer(ink.Pointer==null ? pt : ink.PointerPosition);
                var lp=m.Msg==0x20a ? m.LParam : new IntPtr((point.Y<<16)|(point.X&65535));
                m.Result=SendMessage(target.Handle,m.Msg,m.WParam,lp);
                if (!IsDisposed && !target.IsDisposed) Cursor=target.Cursor;
                return;
            }
            if (m.Msg==0x2a3 && ink!=null && !ink.IsDisposed) ink.WatchPointer(ink.PointerPosition);
            base.WndProc(ref m);
        }
    }
}
