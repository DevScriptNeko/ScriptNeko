// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed class CaptionStyle
    {
        internal readonly string Family;
        internal readonly int Points, Opacity, Palette, BackgroundOpacity, TextOpacity;
        // As in the Luna overlay, dim the backdrop independently of the ink.
        internal double BackdropAlpha { get { return Opacity*BackgroundOpacity/10000.0; } }
        private readonly PlaybackStyle colors;
        internal Color Ink { get { return colors.Ink; } }
        internal Color Background { get { return Palette==0 ? InlineCaption.Surface : colors.Background; } }
        internal Color Accent { get { return Palette==3 ? Color.FromArgb(85,51,170) : InlineCaption.Lavender; } }
        internal Color Saved { get { return Palette==3 ? Color.FromArgb(0,104,75) : InlineCaption.Mint; } }

        internal CaptionStyle(string family="Segoe UI",int points=14,int opacity=100,int palette=0,
            int backgroundOpacity=75,int textOpacity=100)
        {
            if (string.IsNullOrWhiteSpace(family) || family.Length>64 || family[0]=='@' ||
                points<10 || points>32 || opacity<30 || opacity>100 ||
                backgroundOpacity<0 || backgroundOpacity>100 || textOpacity<20 || textOpacity>100)
                throw new InvalidDataException("Invalid caption settings.");
            foreach (char c in family) if (Char.IsControl(c)) throw new InvalidDataException("Invalid font name.");
            Family=family; Points=points; Opacity=opacity; Palette=palette;
            BackgroundOpacity=backgroundOpacity; TextOpacity=textOpacity;
            colors=new PlaybackStyle(palette:palette);
        }

        internal Font CreateFont(float scale)
        {
            float px=(float)Math.Round(Points*96f/72)*scale;
            try { return new Font(Family,px,FontStyle.Regular,GraphicsUnit.Pixel); }
            catch (ArgumentException) { return new Font("Segoe UI",px,FontStyle.Regular,GraphicsUnit.Pixel); }
        }
    }

    // One shared set of local preferences for the live caption and its text box.
    // The player is read-only and keeps its separate click-through preferences.
    internal sealed class CaptionAppearance
    {
        internal const string Filename="caption-v1.dat";
        internal CaptionStyle Style=new CaptionStyle();
        internal CaptionPosition Position=new CaptionPosition();
        private string folder;
        internal bool Unsaved { get; private set; }

        internal void Load(string root)
        {
            folder=root;
            Style=new CaptionStyle();
            Position.Reset();
            try
            {
                string path=Path.Combine(folder,Filename);
                PlaybackStore.CheckPath(folder);
                PlaybackStore.CheckPath(path);
                using (var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete))
                using (var r=new BinaryReader(stream,Key.Utf8))
                {
                    if (stream.Length<9 || stream.Length>202) return;
                    int version=r.ReadByte();
                    if (version!=1 && version!=2) return;
                    int points=r.ReadByte(), opacity=r.ReadByte(), palette=r.ReadByte();
                    int x=r.ReadInt16(), y=r.ReadInt16();
                    int background=version==2 ? r.ReadByte() : 75;
                    int text=version==2 ? r.ReadByte() : 100;
                    string family=Key.Utf8.GetString(r.ReadBytes((int)(stream.Length-stream.Position)));
                    Style=new CaptionStyle(family,points,opacity,palette,background,text);
                    Position=new CaptionPosition(x,y);
                }
            }
            catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { }
        }
        internal void Save()
        {
            if (folder==null) return;
            try
            {
                PlaybackStore.WriteSettings(folder,Filename,stream=>{
                    using (var w=new BinaryWriter(stream,Key.Utf8,true))
                    {
                        w.Write((byte)2);
                        w.Write((byte)Style.Points);
                        w.Write((byte)Style.Opacity);
                        w.Write((byte)Style.Palette);
                        w.Write((short)Position.X);
                        w.Write((short)Position.Y);
                        w.Write((byte)Style.BackgroundOpacity);
                        w.Write((byte)Style.TextOpacity);
                        w.Write(Key.Utf8.GetBytes(Style.Family));
                    }
                });
                Unsaved=false;
            }
            catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { Unsaved=true; }
        }
    }

    // A caption must not get inside its own input pixels, even for one frame.
    internal sealed class CaptionDrag
    {
        [DllImport("user32.dll")]
        private static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        private readonly Form window;
        private readonly CaptionAppearance appearance;
        private Control grip;
        private Rectangle work,avoid,origin;
        private Rectangle source;
        private float scale;
        internal CaptureOutline Outline { get; private set; }
        private Point down;
        private bool moved;
        internal bool Active { get { return grip!=null; } }
        internal bool Moved { get { return moved; } }

        internal CaptionDrag(Form window,CaptionAppearance appearance)
        {
            this.window=window;
            this.appearance=appearance;
        }
        internal static void PaintGrip(Graphics graphics,int left,int center,float scale,Color color)
        {
            int d=Math.Max(2,(int)(2.4f*scale)),step=(int)(4.5f*scale);
            using (var brush=new SolidBrush(color))
                for (int x=0;x<2;x++) for (int y=-1;y<2;y++)
                    graphics.FillEllipse(brush,left+x*step,center+y*step-d/2,d,d);
        }
        internal void Begin(Control handle,Point screen,Rectangle area,Rectangle readArea,float dpiScale)
        {
            End(false);
            source=readArea;
            scale=dpiScale;
            origin=window.Bounds;
            down=screen;
            avoid=area;
            work=Screen.FromRectangle(area).WorkingArea;
            moved=false;
            grip=handle;
            handle.Capture=true;
        }
        internal void Move(Point screen)
        {
            if (!Active) return;
            int dx=screen.X-down.X,dy=screen.Y-down.Y;
            if (!moved && Math.Abs(dx)<SystemInformation.DragSize.Width/2 &&
                Math.Abs(dy)<SystemInformation.DragSize.Height/2) return;
            if (Outline==null)
            {
                moved=true;
                Outline=new CaptureOutline();
                Outline.ShowAround(source,scale);
            }
            var next=origin;
            next.Offset(dx,dy);
            next=CaptionPosition.Constrain(next,work,avoid);
            if (!next.IsEmpty && next!=window.Bounds)
                SetWindowPos(window.Handle,IntPtr.Zero,next.X,next.Y,0,0,0x15);
        }
        internal void End(bool remember)
        {
            if (!Active) return;
            var handle=grip;
            grip=null;
            if (Outline!=null) { Outline.Dispose(); Outline=null; }
            if (handle.Capture) handle.Capture=false;
            if (remember && moved)
            {
                appearance.Position.Remember(window.Bounds,work);
                appearance.Save();
            }
        }
    }

    internal sealed partial class MainForm
    {
        private readonly CaptionAppearance appearance=new CaptionAppearance();
        private bool choosingStyle;

        private void EditAppearance(Form owner)
        {
            if (player || closing || choosingStyle || pickingChoice || configuring) return;
            bool home=owner==this;
            if (!home && (!running || !SameWindow() || (owner!=inlineEdit && !CanEditSavedLine()))) return;
            choosingStyle=true;
            generation++;
            stable=new StableLine();
            try
            {
                bool applied=false;
                using (var panel=new CaptionPanel(appearance.Style,Polish))
                {
                    // This owner never activates on mouse input. Hand focus back
                    // only if our dialog still owns it when dismissed.
                    if (owner==inlineCaption)
                        panel.FormClosing+=delegate(object sender,FormClosingEventArgs e) {
                            if (!e.Cancel && !closing && running && SameWindow() &&
                                Desktop.EditingTarget(target,panel.Handle)) SetForegroundWindow(target);
                        };
                    if (panel.ShowDialog(owner)==DialogResult.OK)
                    {
                        applied=true;
                        appearance.Style=panel.Style;
                        if (panel.ResetPosition) appearance.Position.Reset();
                        appearance.Save();
                        if (appearance.Unsaved)
                            State(Ui("Caption settings apply to this session only.","Ustawienia napisu działają tylko w tej sesji."));
                    }
                }
                if (home || !running || closing || !SameWindow()) return;
                if (owner==inlineEdit)
                {
                    if (applied) inlineEdit.Restyle();
                }
                else if (owner==inlineCaption)
                {
                    if (Desktop.EditingTarget(target,owner.Handle)) SetForegroundWindow(target);
                    if (CanEditSavedLine()) ShowCapture(inlineRegion);
                    else PauseCapture();
                }
                if (clearAfter!=0) clearAfter=System.Diagnostics.Stopwatch.GetTimestamp()+5*System.Diagnostics.Stopwatch.Frequency;
            }
            finally { choosingStyle=false; }
        }
    }
}
