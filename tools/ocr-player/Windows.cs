// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class Desktop
    {
        [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Point pt);
        [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr h, uint kind);
        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr window, uint command);
        [DllImport("user32.dll", EntryPoint="GetWindowLongW")] private static extern int GetWindowLong(IntPtr h, int kind);
        [DllImport("user32.dll")] private static extern bool GetLayeredWindowAttributes(
            IntPtr h, out uint key, out byte opacity, out uint flags);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("dwmapi.dll")] private static extern int DwmGetWindowAttribute(
            IntPtr window, uint attribute, out uint value, uint size);
        [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr h, out NativeRect bounds);
        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr h, out NativeRect bounds);
        [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr h, ref Point p);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] internal static extern bool RegisterHotKey(IntPtr h, int id, uint flags, uint key);
        [DllImport("user32.dll")] internal static extern bool UnregisterHotKey(IntPtr h, int id);
        [StructLayout(LayoutKind.Sequential)]
        private struct NativeRect { public int Left, Top, Right, Bottom; }
        internal static Rectangle WindowBounds(IntPtr h)
        {
            NativeRect b;
            return GetWindowRect(h, out b) ? Rectangle.FromLTRB(b.Left, b.Top, b.Right, b.Bottom) : Rectangle.Empty;
        }

        internal static Rectangle ClientBounds(IntPtr h)
        {
            NativeRect b;
            if (h==IntPtr.Zero || !GetClientRect(h,out b)) return Rectangle.Empty;
            var start=new Point(b.Left,b.Top);
            var end=new Point(b.Right,b.Bottom);
            if (!ClientToScreen(h,ref start) || !ClientToScreen(h,ref end)) return Rectangle.Empty;
            return Rectangle.FromLTRB(Math.Min(start.X,end.X),Math.Min(start.Y,end.Y),
                                      Math.Max(start.X,end.X),Math.Max(start.Y,end.Y));
        }

        internal static ulong OwnerId(IntPtr h)
        {
            uint pid;
            uint tid=GetWindowThreadProcessId(h,out pid);
            return tid==0 || pid==0 ? 0 : ((ulong)pid<<32) | tid;
        }

        internal static bool ValidArea(Rectangle r)
        {
            return r.Width>=30 && r.Height>=12 && r.Width<=10000 && r.Height<=10000 &&
                   (long)r.Width*r.Height<=9000000 && Screen.FromPoint(r.Location).Bounds.Contains(r);
        }

        // Treat screen sharing, focus and a moved window as independent concerns.
        // Never follow the cursor or inspect process memory.
        internal static IntPtr At(Rectangle region)
        {
            IntPtr target = IntPtr.Zero;
            foreach (int x in new[] { region.Left, region.Left + region.Width / 2, region.Right - 1 })
                foreach (int y in new[] { region.Top, region.Top + region.Height / 2, region.Bottom - 1 })
                {
                    IntPtr current = GetAncestor(WindowFromPoint(new Point(x, y)), 2);
                    if (current == IntPtr.Zero || (target != IntPtr.Zero && target != current)) return IntPtr.Zero;
                    target = current;
                }
            return target;
        }

        // A monitor-sized, colour-keyed, click-through HUD also covers the
        // desktop by bounds alone. Capture uses SRCCOPY without CAPTUREBLT.
        // This exception is deliberately narrow. Ordinary popups still pause OCR.
        internal static bool DisplayOverlay(IntPtr h, Rectangle region)
        {
            const int layered = 0x80000, transparent = 0x20, noActivate = 0x08000000;
            const int mask = layered | transparent | noActivate;
            if ((GetWindowLong(h,-20) & mask) != mask) return false;
            uint key, flags;
            byte opacity;
            if (!GetLayeredWindowAttributes(h, out key, out opacity, out flags) || (flags & 1)==0)
                return false;
            var bounds = WindowBounds(h);
            return bounds == Screen.FromRectangle(region).Bounds || bounds == SystemInformation.VirtualScreen;
        }

        // A saved line is independent of the pixels underneath it. This check is
        // for its editor only. Never use it to authorize a screen capture.
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr h);
        internal static bool EditingTarget(IntPtr target,IntPtr card)
        {
            var foreground=GetForegroundWindow();
            return foreground!=IntPtr.Zero && (foreground==target || foreground==card) &&
                IsWindowVisible(target) && !IsIconic(target);
        }

        internal static bool Active(IntPtr handle, Rectangle bounds, Rectangle region)
        {
            if (handle == IntPtr.Zero || GetForegroundWindow() != handle ||
                WindowBounds(handle) != bounds || At(region) != handle) return false;
            // A small toast may overlap the selection without covering any probe point.
            int budget = 1024;
            for (IntPtr other = GetWindow(handle, 3); other != IntPtr.Zero; other = GetWindow(other, 3))
            {
                if (--budget == 0) return false;
                if (!IsWindowVisible(other) || !WindowBounds(other).IntersectsWith(region)) continue;
                if (DisplayOverlay(other, region)) continue;
                uint cloaked;
                if (DwmGetWindowAttribute(other, 14, out cloaked, 4) != 0 || cloaked == 0) return false;
            }
            return GetForegroundWindow() == handle;
        }
    }

    internal sealed partial class Picker : Form
    {
        private Point origin;
        private bool selecting;
        public Rectangle RegionChosen { get; private set; }

        private string instruction;

        internal Picker(bool choice=false)
        {
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            TopMost = true;
            Bounds = SystemInformation.VirtualScreen;
            BackColor = Color.FromArgb(22,16,50);
            Opacity = 0.39;
            Cursor = Cursors.Cross;
            DoubleBuffered = true;
            KeyPreview = true;
            instruction=choice ? "Select one choice in the same game window.  Esc to cancel." :
                                 "Drag around the dialogue, then return to the game.  Esc to cancel.";
            if (System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="pl")
                instruction=choice ? "Zaznacz jedną odpowiedź w oknie gry.  Esc anuluje." :
                                     "Zaznacz tekst i wróć do gry.  Esc anuluje.";
            if (!choice) instruction+=InlineCaption.Polish ? "\nCtrl + Alt + F5 dodaje obszar w trakcie gry." :
                "\nCtrl + Alt + F5 adds an area during play.";
            AccessibleName = instruction;
        }
        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            Bounds = SystemInformation.VirtualScreen;
            Activate();
        }
        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (PreviewKey(e)) return;
            if (e.KeyCode == Keys.Escape) DialogResult = DialogResult.Cancel;
            base.OnKeyDown(e);
        }
        protected override void OnMouseDown(MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left) { DialogResult = DialogResult.Cancel; return; }
            if (chooseWindow)
            {
                RegionChosen=new Rectangle(PointToScreen(e.Location),new Size(1,1));
                Capture=true;
                return;
            }
            selecting = true;
            Capture = true;
            origin = e.Location;
            RegionChosen = Rectangle.Empty;
            Invalidate();
        }
        protected override void OnMouseMove(MouseEventArgs e)
        {
            if (!selecting) return;
            RegionChosen = Rectangle.FromLTRB(Math.Min(origin.X,e.X), Math.Min(origin.Y,e.Y),
                Math.Max(origin.X,e.X), Math.Max(origin.Y,e.Y));
            Invalidate();
        }
        protected override void OnMouseUp(MouseEventArgs e)
        {
            if (chooseWindow && e.Button==MouseButtons.Left && !RegionChosen.IsEmpty)
            {
                Capture=false;
                DialogResult=DialogResult.OK;
                return;
            }
            if (!selecting) return;
            OnMouseMove(e);
            selecting = false;
            Capture = false;
            Rectangle r = RectangleToScreen(RegionChosen);
            if (sessionBoxes!=null)
            {
                if (r.Width<6 && r.Height<6) r=SessionHit(PointToScreen(origin));
                else if (full) r=Rectangle.Empty;
            }
            if (!Desktop.ValidArea(r) || (suggestion!=null && !clientArea.Contains(r)))
            {
                RegionChosen = Rectangle.Empty;
                if (suggestion!=null) proposed=Rectangle.Empty;
                Invalidate();
                return;
            }
            if (suggestion!=null)
            {
                proposed=r;
                adjusted=true;
                AccessibleName=Instructions();
                RegionChosen=Rectangle.Empty;
                Invalidate();
                return;
            }
            RegionChosen = r;
            DialogResult = DialogResult.OK;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (suggestion!=null && !selecting) { PaintProposal(e.Graphics); return; }
            if (sessionBoxes!=null) PaintSessionAreas(e.Graphics);
            if (selecting && !RegionChosen.IsEmpty)
            {
                e.Graphics.FillRectangle(Brushes.MediumPurple, RegionChosen);
                using (var edge = new Pen(Color.White, 4))
                    e.Graphics.DrawRectangle(edge, RegionChosen);
            }
            else
                foreach (Screen s in Screen.AllScreens)
                    using (var font = new Font("Segoe UI", 18, FontStyle.Bold))
                    {
                        Point p = PointToClient(s.Bounds.Location);
                        var band = new Rectangle(p.X+15,p.Y+30,s.Bounds.Width-30,s.Bounds.Height/3);
                        TextRenderer.DrawText(e.Graphics, instruction,
                            font, band, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.WordBreak);
                    }
        }
    }

    internal sealed class Subtitle : Form
    {
        [DllImport("user32.dll", SetLastError=true)]
        private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int w, int h, uint flags);
        [DllImport("user32.dll", SetLastError=true)]
        private static extern bool SetLayeredWindowAttributes(IntPtr window, uint key, byte alpha, uint flags);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        public bool Displayed { get { return IsHandleCreated && IsWindowVisible(Handle); } }
        public void Clear()
        {
            hoverSource=null;
            if (hoverTip!=null) hoverTip.Hide();
            text = null;
            if (Displayed) SetWindowPos(Handle, IntPtr.Zero, 0, 0, 0, 0, 0x80 | 0x10 | 7);
        }
        private const TextFormatFlags Flags = TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix |
            TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.TextBoxControl;
        private string text;
        private string hoverSource;
        private Rectangle hoverAvoid;
        private OriginalTip hoverTip;
        internal void UpdateHover()
        {
            UpdateHoverAt(Cursor.Position);
        }
        internal void UpdateHoverAt(Point cursor)
        {
            if (hoverSource!=null && Displayed && Bounds.Contains(cursor))
            {
                if (hoverTip==null) hoverTip=new OriginalTip();
                hoverTip.ShowAt(hoverSource,hoverAvoid,Bounds,cursor);
            }
            else if (hoverTip!=null) hoverTip.Hide();
        }
        private readonly Font type;
        private readonly bool below, original;
        public Subtitle(float points) : this(new PlaybackStyle((int)points)) { }
        internal Subtitle(PlaybackStyle style)
        {
            Text = "ScriptNeko subtitles";
            AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            DoubleBuffered = true;
            BackColor = style.Background;
            ForeColor = style.Ink;
            Opacity = style.Opacity / 100.0;
            below=style.Below;
            original=style.Original;
            type = new Font("Segoe UI", style.Points, FontStyle.Regular, GraphicsUnit.Point);
        }
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            // WinForms stops managing the layered style at full opacity. Keep it
            // with alpha 255 so mouse input still goes through to the game.
            if (Opacity==1.0 && !SetLayeredWindowAttributes(Handle,0,255,2))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
        }
        protected override void WndProc(ref Message m)
        {
            if (m.Msg == 0x21) { m.Result = new IntPtr(3); return; } // MA_NOACTIVATE
            if (m.Msg == 0x46 && m.LParam != IntPtr.Zero)
            {
                int offset = 2 * IntPtr.Size + 4 * sizeof(int);
                int flags = Marshal.ReadInt32(m.LParam, offset);
                Marshal.WriteInt32(m.LParam, offset, flags | 0x10); // SWP_NOACTIVATE
            }
            base.WndProc(ref m);
        }
        protected override CreateParams CreateParams
        {
            get
            {
                var cp = base.CreateParams;
                cp.ExStyle |= 0x08000000 | 0x00000020 | 0x00000080 | 0x00080000;
                return cp;
            }
        }
        internal static Rectangle Placement(Rectangle box, Rectangle screen, int desiredWidth, int desiredHeight,
                                            bool preferBelow=false)
        {
            int w = Math.Min(screen.Width, desiredWidth);
            int x = Math.Max(screen.Left, Math.Min(box.Left + box.Width / 2 - w / 2, screen.Right - w));
            int margin = 8;
            int up = box.Top - screen.Top - margin, down = screen.Bottom - box.Bottom - margin;
            if (up >= desiredHeight && (!preferBelow || down < desiredHeight))
                return new Rectangle(x, box.Top - desiredHeight - margin, w, desiredHeight);
            if (down >= desiredHeight) return new Rectangle(x, box.Bottom + margin, w, desiredHeight);
            return Rectangle.Empty;
        }
        // A second line is optional. Never hide a translation because the
        // original would overlap the selected dialogue or extend off screen.
        internal void SetPlayback(Rectangle box,string source,string translation)
        {
            SetHoverSource(source,translation,box);
            if (original && !String.IsNullOrEmpty(source))
            {
                string combined=String.IsNullOrEmpty(translation)
                    ? "Original (no match)  ·  "+source
                    : "Original  ·  "+source+Environment.NewLine+translation;
                if (TryLine(box,combined)) return;
            }
            SetLine(box,translation);
        }

        internal void SetHoverSource(string source,string translation,Rectangle avoid)
        {
            string next=String.IsNullOrEmpty(translation) || source==translation ? null : source;
            if (hoverTip!=null && (hoverSource!=next || hoverAvoid!=avoid)) hoverTip.Hide();
            hoverSource=next;
            hoverAvoid=avoid;
        }

        public void SetLine(Rectangle box, string value)
        {
            if (string.IsNullOrEmpty(value)) { Clear(); return; }
            if (TryLine(box,value)) return;
            Clear();
            throw new InvalidOperationException("Make room for subtitles above or below the dialogue, or use a smaller font.");
        }

        private bool TryLine(Rectangle box,string value)
        {
            if (value == text && Displayed) return true;
            Rectangle screen = Screen.FromRectangle(box).Bounds;
            int w = Math.Min(screen.Width, Math.Max(box.Width, Math.Min(screen.Width * 2/3, 960)));
            Size measured = TextRenderer.MeasureText(value, type, new Size(w-36, int.MaxValue), Flags);
            Rectangle spot = Placement(box, screen, w, measured.Height + 28, below);
            if (spot.IsEmpty || measured.Width > w-30) return false;
            text = value;
            // Form.Show can activate the window even with ShowWithoutActivation
            // on the first frame. Show and position it with SWP_NOACTIVATE instead.
            if (!SetWindowPos(Handle,new IntPtr(-1),spot.X,spot.Y,spot.Width,spot.Height,0x10 | 0x40))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            Invalidate();
            return true;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            using (var accent = new SolidBrush(Color.FromArgb(170,139,255)))
                e.Graphics.FillRectangle(accent,0,0,4,Height);
            TextRenderer.DrawText(e.Graphics,text,type,new Rectangle(16,10,Width-32,Height-20),ForeColor,Flags);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                if (hoverTip!=null) hoverTip.Dispose();
                type.Dispose();
            }
            base.Dispose(disposing);
        }
    }
}
