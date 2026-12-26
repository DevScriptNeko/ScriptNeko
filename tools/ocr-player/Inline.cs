// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed partial class MainForm
    {
        private InlineCaption inlineCaption;
        private InlineEditor inlineEdit;
        private long editFocusDeadline;
        private Rectangle inlineRegion;
        [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr window);

        private void ShowCapture(Rectangle box)
        {
            if (player || !running || inlineEdit!=null || current<0) return;
            inlineRegion=box;
            if (inlineCaption==null)
            {
                inlineCaption=new InlineCaption(appearance,
                    (card,point)=>TryAction(()=>BeginInline(card,point)),owner=>TryAction(()=>EditAppearance(owner)));
                inlineCaption.Step=offset=>TryAction(()=>StepCaption(offset));
            }
            inlineCaption.SetHistory(recent.Count,recent.Cursor);
            inlineCaption.Pointer=pointer;
            // A one-shot choice can be outside the usual dialogue area. Avoid both.
            if (!inlineCaption.Present(recording,current,region,target,box,addRegistered))
                State(InlineCaption.Polish ? "Zapisano. Brak miejsca na napis. Naciśnij Ctrl + Alt + F9." :
                    "Saved. No space for the text. Press Ctrl + Alt + F9.");
        }

        private void BeginInline(InlineCaption card,Point press)
        {
            if (closing || player || !running || pickingChoice || inlineEdit!=null ||
                card!=inlineCaption || !card.Displayed || !CanEditSavedLine() || card.File!=recording ||
                current!=card.Row || current<0 || recording.SourceAt(current)!=card.Source || !SaveEdit()) return;
            // Invalidate even a scan that started on the previous line before the click.
            int row=card.Row;
            var file=card.File;
            string source=card.Source;
            var spot=card.Bounds;
            generation++;
            stable=new StableLine();
            temporaryArea=Rectangle.Empty;
            clearAfter=0;
            caption.Clear();
            if (selected!=row) ShowLine(row);
            var popup=new InlineEditor(spot,card.Avoid,inlineRegion,card.ScaleFactor,card.HeaderOpen,appearance,owner=>TryAction(()=>EditAppearance(owner)),
                source,file.TranslationAt(row),text=>ChangeInline(file,row,source,text),FinishInline);
            popup.Pointer=pointer;
            inlineEdit=popup;
            editFocusDeadline=Stopwatch.GetTimestamp()+Stopwatch.Frequency/2;
            popup.Deactivate+=delegate {
                if (inlineEdit==popup && !closing && !choosingStyle) BeginInvoke(new Action(()=>{
                    if (inlineEdit==popup && !choosingStyle && !popup.ContainsFocus) FinishInline(false);
                }));
            };
            popup.FormClosed+=delegate { if (inlineEdit==popup) inlineEdit=null; };
            popup.Show();
            if (inlineEdit==popup) popup.Activate();
            if (inlineEdit!=popup || !popup.Visible) return;
            popup.StartSelection(press,(Control.MouseButtons & MouseButtons.Left)!=0);
            // Show() can return before the first WM_PAINT. Keep the old surface
            // underneath until the editor and its native text box have painted.
            popup.ShowSurface();
            popup.Refresh();
            if (inlineEdit==popup && popup.Visible) card.Clear();
        }

        private void ChangeInline(Recording file,int row,string source,string value)
        {
            if (inlineEdit==null || closing || !running || player || file!=recording ||
                selected!=row || recording.SourceAt(row)!=source) return;
            // Mirror each user edit into the existing editor, including its conflict
            // recovery path. Merely selecting the source never sets a translation.
            loading=true;
            try { translation.Text=value; }
            finally { loading=false; }
            dirty=true;
            if (!SaveEdit()) return;
            bool blank=file.TranslationAt(row).Length==0;
            preview.Text=blank ? source : file.TranslationAt(row);
            if (inlineEdit!=null) inlineEdit.Saved(blank);
        }

        private void DropInline()
        {
            var popup=inlineEdit;
            inlineEdit=null;
            if (popup!=null) popup.Dispose();
        }

        private void FinishInline(bool returnToTarget)
        {
            var popup=inlineEdit;
            if (popup==null) return;
            if (returnToTarget && popup.ContainsFocus && SameWindow()) SetForegroundWindow(target);
            if (inlineEdit!=popup) return;
            // Present() paints synchronously without taking focus. Keep the
            // editor in place until the caption can cover it on the way back.
            inlineEdit=null;
            try
            {
                if (closing || !running) return;
                if (!CanEditSavedLine())
                {
                    // Closing the editor can itself give focus back to the game.
                    popup.Dispose();
                    if (closing || !running || !CanEditSavedLine()) return;
                }
                TryAction(()=>ShowCapture(inlineRegion));
            }
            finally { if (!popup.IsDisposed) popup.Dispose(); }
            if (running && !Manual && !recent.Past)
            {
                if (inlineRegion!=region) clearAfter=Stopwatch.GetTimestamp()+5*Stopwatch.Frequency;
                else stable.Observe(recording.SourceAt(current));
            }
        }
    }

    // Both the passive caption and the read-only player can show this hint. A normal
    // WinForms ToolTip may cover the OCR area and then be read as part of the game.
    internal sealed class OriginalTip : Form
    {
        [DllImport("user32.dll",SetLastError=true)]
        private static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
        private static readonly TextFormatFlags Flags=TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak|
            TextFormatFlags.TextBoxControl|TextFormatFlags.EndEllipsis;
        private string original;
        private Rectangle anchor,avoid;
        private float scale;
        private Font heading;
        internal bool Displayed { get { return IsHandleCreated && IsWindowVisible(Handle); } }
        internal OriginalTip()
        {
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.None;
            StartPosition=FormStartPosition.Manual;
            ShowInTaskbar=false;
            BackColor=Color.FromArgb(47,43,78);
            ForeColor=Color.White;
            DoubleBuffered=true;
            Opacity=.99;
        }
        protected override CreateParams CreateParams
        {
            get
            {
                var cp=base.CreateParams;
                cp.ExStyle|=0x08000000|0x00000020|0x00000080|0x00080000; // non-activating, layered, click-through
                return cp;
            }
        }
        protected override bool ShowWithoutActivation { get { return true; } }

        internal static Rectangle Place(Point cursor,Rectangle work,Rectangle avoidOCR,Rectangle caption,
                                        int width,int height,int minHeight,int gap)
        {
            if (!caption.Contains(cursor) || width>work.Width) return Rectangle.Empty;
            int x=Math.Max(work.Left,Math.Min(cursor.X+gap,work.Right-width));
            int above=caption.Top-work.Top-gap, below=work.Bottom-caption.Bottom-gap;
            if (avoidOCR.Left<x+width && avoidOCR.Right>x)
            {
                if (avoidOCR.Top>=caption.Bottom) below=Math.Min(below,avoidOCR.Top-caption.Bottom-2*gap);
                else if (avoidOCR.Bottom<=caption.Top) above=Math.Min(above,caption.Top-avoidOCR.Bottom-2*gap);
                else return Rectangle.Empty;
            }
            if (Math.Max(above,below)<minHeight)
            {
                // A caption squeezed against the top of a small screen can still
                // show the hint on the other side of the game dialogue.
                var union=Rectangle.Union(avoidOCR,caption);
                above=union.Top-work.Top-gap;
                below=work.Bottom-union.Bottom-gap;
                if (Math.Max(above,below)<minHeight)
                {
                    if (Math.Max(union.Left-work.Left,work.Right-union.Right)<width+gap || work.Height<minHeight)
                        return Rectangle.Empty;
                    int side=union.Left-work.Left>=width+gap ? union.Left-gap-width : union.Right+gap;
                    int fit=Math.Min(height,work.Height);
                    return new Rectangle(side,Math.Max(work.Top,Math.Min(cursor.Y,work.Bottom-fit)),width,fit);
                }
                caption=union;
            }
            bool up=above>=height || above>=below;
            int h=Math.Min(up ? above : below,height);
            return new Rectangle(x,up ? caption.Top-gap-h : caption.Bottom+gap,width,h);
        }

        internal void Show(string source,Rectangle avoidOCR,Rectangle caption)
        {
            ShowAt(source,avoidOCR,caption,Cursor.Position);
        }
        internal void ShowAt(string source,Rectangle avoidOCR,Rectangle caption,Point cursor)
        {
            if (String.IsNullOrEmpty(source) || !caption.Contains(cursor)) { Hide(); return; }
            if (Displayed && anchor==caption && avoid==avoidOCR && original==source) return;
            var work=Screen.FromRectangle(caption).WorkingArea;
            if (!work.Contains(cursor)) { Hide(); return; }
            Hide();
            Location=caption.Location;
            float factor=InlineCaption.ScaleFor(Handle,work);
            if (factor!=scale)
            {
                scale=factor;
                var old=heading==null ? null : Font;
                if (heading!=null) heading.Dispose();
                heading=new Font("Segoe UI",12*scale,FontStyle.Bold,GraphicsUnit.Pixel);
                Font=new Font("Segoe UI",16*scale,FontStyle.Regular,GraphicsUnit.Pixel);
                if (old!=null) old.Dispose();
            }
            int p=(int)(12*scale);
            int width=Math.Min(work.Width,(int)(460*scale));
            int header=heading.Height+2*p;
            var measured=TextRenderer.MeasureText(source,Font,new Size(Math.Max(1,width-2*p),Int32.MaxValue),Flags);
            width=Math.Min(width,Math.Max((int)(135*scale),measured.Width+2*p));
            var spot=Place(cursor,work,avoidOCR,caption,width,header+Math.Min(measured.Height,Font.Height*10),
                header+Font.Height,Math.Max(4,p/2));
            if (spot.IsEmpty) { Hide(); return; }
            original=source;
            anchor=caption;
            avoid=avoidOCR;
            AccessibleName=source;
            if (!SetWindowPos(Handle,new IntPtr(-1),spot.X,spot.Y,spot.Width,spot.Height,0x10|0x40)) { Hide(); return; }
            Invalidate();
            Update();
        }
        internal new void Hide()
        {
            if (Displayed) SetWindowPos(Handle,IntPtr.Zero,0,0,0,0,0x80|0x10|7);
            original=AccessibleName=null;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (original==null) return;
            int p=(int)(12*scale);
            var title=new Rectangle(p,p/2,Width-2*p,heading.Height+2);
            TextRenderer.DrawText(e.Graphics,InlineCaption.Polish ? "Oryginał" : "Original",heading,title,
                InlineCaption.Lavender,TextFormatFlags.NoPrefix);
            int top=p+heading.Height;
            TextRenderer.DrawText(e.Graphics,original,Font,new Rectangle(p,top,Width-p*2,Height-top-p/2),ForeColor,Flags);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing && heading!=null) { heading.Dispose(); heading=null; Font.Dispose(); }
            base.Dispose(disposing);
        }
    }

    // This is a separate mouse target for Record. Player subtitles always pass clicks through.
    internal sealed class InlineCaption : CaptionSurface
    {
        [DllImport("user32.dll",SetLastError=true)]
        private static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int height,uint flags);
        [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr h);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
        private const TextFormatFlags LineFlags=TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak|
            TextFormatFlags.TextBoxControl|TextFormatFlags.EndEllipsis|TextFormatFlags.NoPadding;
        internal static readonly Color Surface=Color.FromArgb(25,23,48), Lavender=Color.FromArgb(195,174,255),
            Mint=Color.FromArgb(113,233,200);
        private readonly Action<InlineCaption,Point> edit;
        private readonly CaptionAppearance appearance;
        private readonly Action<Form> configure;
        private readonly CaptionDrag drag;
        private CaptionStyle applied;
        internal bool Dragging { get { return drag.Active; } }
        internal override bool MovingCaption { get { return drag.Active; } }
        internal CaptureOutline Outline { get { return drag.Outline; } }
        private Rectangle readArea;
        internal static bool Polish { get { return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="pl"; } }
        private readonly OriginalTip hint=new OriginalTip();
        private Rectangle avoid;
        private Font small;
        private int pad;
        internal int Row { get; private set; }
        internal string Source { get; private set; }
        internal string DisplayText { get; private set; }
        internal Recording File { get; private set; }
        internal float ScaleFactor { get; private set; }
        internal bool Displayed { get { return IsHandleCreated && IsWindowVisible(Handle); } }
        internal bool Hovered { get; private set; }
        private long approachUntil;
        private Point lastPointer;
        internal bool HoldsPointer(Point point)
        {
            var bounds=Desktop.WindowBounds(Handle);
            long now=Stopwatch.GetTimestamp();
            // Bridge the eight-pixel gap, a row of hover highlights and a late
            // mouse message. A parked pointer outside the card must not block OCR.
            if (point!=lastPointer)
            {
                int gap=(int)(36*ScaleFactor);
                bool near=Rectangle.Inflate(bounds,gap,gap).Contains(point);
                bool toward=avoid.Contains(point) && (bounds.Bottom<=avoid.Top ?
                    point.Y<lastPointer.Y : point.Y>lastPointer.Y);
                if (near || toward) approachUntil=now+Stopwatch.Frequency*3/4;
                lastPointer=point;
            }
            return (bounds.Contains(point) && point.Y>=bounds.Top+HiddenHeight) || now<approachUntil;
        }
        internal Rectangle Avoid { get { return avoid; } }
        private bool canAdd;
        internal Action<int> Step { get; set; }
        private int total,cursor;
        private bool suggest;
        internal void SetHistory(int count,int position)
        {
            if (total==count && cursor==position) return;
            total=count;
            cursor=position;
            Invalidate();
        }
        private bool translated;
        internal InlineCaption(CaptionAppearance appearance,Action<InlineCaption,Point> edit,Action<Form> configure)
        {
            this.edit=edit;
            this.configure=configure;
            this.appearance=appearance;
            drag=new CaptionDrag(this,appearance);
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.None;
            StartPosition=FormStartPosition.Manual;
            ShowInTaskbar=false;
            BackColor=Surface;
            ForeColor=Color.White;
            DoubleBuffered=true;
            Cursor=Cursors.IBeam;
            Text=Polish ? "ScriptNeko · Kliknij, aby tłumaczyć" : "ScriptNeko · Click to translate";
        }

        internal static float ScaleFor(IntPtr target,Rectangle work)
        {
            uint dpi;
            try { dpi=GetDpiForWindow(target); }
            catch (EntryPointNotFoundException) { dpi=96; }
            return Math.Max(1f,Math.Min(Math.Min(work.Width/420f,work.Height/285f),dpi/96f));
        }

        internal static Rectangle Place(Rectangle region,Rectangle work,int w,int h,int minHeight)
        {
            int room=Math.Max(region.Top-work.Top,work.Bottom-region.Bottom)-8;
            if (room<minHeight) return Rectangle.Empty;
            return Subtitle.Placement(region,work,w,Math.Min(room,h));
        }

        // A choice high on the screen and dialogue at the bottom may leave
        // no room outside their union, even with ample room between them.
        internal static Rectangle PlaceBetween(Rectangle first,Rectangle second,Rectangle work,int w,int h,int minHeight)
        {
            if (first.Bottom>second.Top && second.Bottom>first.Top) return Rectangle.Empty;
            int top=Math.Max(work.Top,Math.Min(first.Bottom,second.Bottom)+8);
            int bottom=Math.Min(work.Bottom,Math.Max(first.Top,second.Top)-8);
            if (bottom-top<minHeight) return Rectangle.Empty;
            w=Math.Min(work.Width,w);
            h=Math.Min(bottom-top,h);
            int x=Math.Max(work.Left,Math.Min(second.Left+(second.Width-w)/2,work.Right-w));
            return new Rectangle(x,second.Top<first.Top ? top : bottom-h,w,h);
        }

        internal bool Present(Recording recording,int index,Rectangle main,IntPtr target,Rectangle box,bool addShortcut)
        {
            var region=Rectangle.Union(main,box);
            readArea=box;
            canAdd=addShortcut;
            string targetText=recording.TranslationAt(index);
            var source=recording.SourceAt(index);
            string value=targetText.Length==0 ? source : targetText;
            if (Displayed && applied==appearance.Style && File==recording && Row==index && DisplayText==value && region==avoid &&
                translated==(targetText.Length!=0)) return true;
            hint.Hide();
            avoid=region;
            Rectangle work=Screen.FromRectangle(box).WorkingArea;
            float scale=ScaleFor(target,work);
            if (scale!=ScaleFactor || applied!=appearance.Style)
            {
                ScaleFactor=scale;
                applied=appearance.Style;
                var old=small==null ? null : Font;
                if (small!=null) small.Dispose();
                small=new Font("Segoe UI",12*scale,FontStyle.Bold,GraphicsUnit.Pixel);
                var next=applied.CreateFont(scale);
                Font=next;
                // WinForms retains an equal font on opacity-only changes.
                if (!ReferenceEquals(Font,next)) next.Dispose();
                if (old!=null && !ReferenceEquals(Font,old)) old.Dispose();
                pad=(int)(16*scale);
            }
            int width=Math.Min(work.Width,Math.Max((int)(450*scale),Math.Min(region.Width,(int)(840*scale))));
            int header=small.Height+2*pad;
            int height=header+TextHeight(value,Font,width-pad*2);
            Rectangle spot=Place(region,work,width,height,header+Font.Height);
            if (main!=box && spot.Height<height)
            {
                var middle=PlaceBetween(main,box,work,width,height,header+Font.Height);
                if (middle.Height>spot.Height)
                {
                    spot=middle;
                    // Only the main region is polled after a one-shot read.
                    avoid=main;
                }
            }
            spot=appearance.Position.Restore(spot,work,avoid);
            if (spot.IsEmpty || width<320) { Clear(); return false; }
            File=recording;
            Row=index;
            Source=source;
            translated=targetText.Length!=0;
            int candidate=RecentLines.Candidate(recording,index);
            suggest=candidate>=0 && recording.TranslationAt(candidate).Length<=512;
            DisplayText=value;
            AccessibleName=translated ? (Polish ? "Kliknij, aby poprawić" : "Click to edit") :
                (Polish ? "Kliknij, aby tłumaczyć" : "Click to translate");
            SetupSurface(applied,AppearanceBox.Bottom,spot.Contains(PointerPosition));
            // Avoid SW_SHOW (activation) even on the first frame. No child controls in preview.
            if (!SetWindowPos(Handle,new IntPtr(-1),spot.X,spot.Y,spot.Width,spot.Height,0x10|0x40))
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            ShowSurface();
            Invalidate();
            Update();
            return true;
        }

        internal static int TextHeight(string value,Font font,int width)
        {
            var measured=TextRenderer.MeasureText(value,font,new Size(width,Int32.MaxValue),LineFlags);
            return Math.Max(font.Height,Math.Min(4*font.Height,measured.Height));
        }

        internal void Clear()
        {
            drag.End(false);
            HideSurface();
            Hovered=false;
            approachUntil=0;
            lastPointer=Point.Empty;
            hint.Hide();
            if (Displayed) SetWindowPos(Handle,IntPtr.Zero,0,0,0,0,0x80|0x10|7);
            Source=DisplayText=null;
            File=null;
        }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp=base.CreateParams;
                cp.ExStyle|=0x08000000|0x00000080; // No activation on hover. Still accept mouse input.
                return cp;
            }
        }
        protected override void WndProc(ref Message msg)
        {
            if (msg.Msg==0x21) { msg.Result=new IntPtr(3); return; } // MA_NOACTIVATE, deliver the click
            base.WndProc(ref msg);
        }
        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (!Displayed || File==null) return;
            hint.Hide();
            if (e.Button==MouseButtons.Left && Step!=null)
            {
                int? direction=ActionAt(e.Location);
                if (direction.HasValue)
                {
                    Capture=false;
                    Step(direction.Value);
                    return;
                }
            }
            if (e.Button==MouseButtons.Right || (e.Button==MouseButtons.Left && AppearanceBox.Contains(e.Location)))
            {
                Capture=false;
                BeginInvoke(new Action(()=>{ if (!IsDisposed && Displayed) configure(this); }));
                return;
            }
            if (e.Button!=MouseButtons.Left) return;
            if (e.Y<pad+small.Height)
            {
                RevealHeader();
                drag.Begin(this,PointToScreen(e.Location),avoid,readArea,ScaleFactor);
                return;
            }
            Capture=false;
            edit(this,PointToScreen(e.Location));
        }
        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            if (e.Button==MouseButtons.Left && drag.Active)
            {
                bool moved=drag.Moved;
                drag.End(true);
                if (!moved && Displayed && ClientRectangle.Contains(e.Location))
                    edit(this,PointToScreen(e.Location));
            }
        }
        protected override void OnMouseCaptureChanged(EventArgs e)
        {
            base.OnMouseCaptureChanged(e);
            if (!Capture && drag!=null) drag.End(false);
        }
        internal Rectangle AppearanceBox
        {
            get
            {
                int width=(int)(76*ScaleFactor);
                return new Rectangle(Width-pad-width,pad/4,width,small.Height+pad/2);
            }
        }
        private Rectangle ActionBox(int direction)
        {
            var box=AppearanceBox;
            int width=(int)(34*ScaleFactor);
            if (direction!=0) return new Rectangle(box.Left-(direction<0 ? 2 : 1)*width,box.Top,width,box.Height);
            int size=(int)(94*ScaleFactor);
            return new Rectangle(box.Left-(total>1 ? 2*width : 0)-size,box.Top,size,box.Height);
        }
        private int? ActionAt(Point point)
        {
            if (total>1 && cursor>0 && ActionBox(-1).Contains(point)) return -1;
            if (total>1 && cursor+1<total && ActionBox(1).Contains(point)) return 1;
            if (suggest && ActionBox(0).Contains(point)) return 0;
            return null;
        }
        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            if (!Displayed || small==null) return;
            if (drag.Active) { drag.Move(PointToScreen(e.Location)); return; }
            Cursor=AppearanceBox.Contains(e.Location) || ActionAt(e.Location).HasValue ? Cursors.Hand :
                e.Y<pad+small.Height ? Cursors.SizeAll : Cursors.IBeam;
            HoverBody(e.Location);
        }
        internal override void HoverBody(Point point)
        {
            Hovered=Displayed && ClientRectangle.Contains(point);
            if (!Hovered || small==null || point.Y<pad+small.Height) hint.Hide();
            else if (translated && Source!=DisplayText) hint.ShowAt(Source,avoid,Bounds,PointToScreen(point));
        }
        internal override void LeaveBody()
        {
            Hovered=false;
            hint.Hide();
        }
        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            Hovered=false;
            hint.Hide();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (DisplayText==null) return;
            var g=e.Graphics;
            var stripe=translated ? applied.Saved : applied.Accent;
            using (var b=new SolidBrush(stripe)) g.FillRectangle(b,0,0,Math.Max(3,pad/4),Height);
            var box=AppearanceBox;
            using (var b=new SolidBrush(Color.FromArgb(38,applied.Accent))) g.FillRectangle(b,box);
            TextRenderer.DrawText(g,Polish ? "Wygląd" : "Style",small,box,applied.Accent,
                TextFormatFlags.NoPrefix|TextFormatFlags.VerticalCenter|TextFormatFlags.HorizontalCenter);
            CaptionDrag.PaintGrip(g,pad,box.Top+box.Height/2,ScaleFactor,applied.Accent);
            var center=TextFormatFlags.NoPrefix|TextFormatFlags.VerticalCenter|TextFormatFlags.HorizontalCenter;
            int stop=box.Left;
            if (total>1)
            {
                stop=ActionBox(-1).Left;
                if (cursor>0) TextRenderer.DrawText(g,"❮",small,ActionBox(-1),applied.Accent,center);
                if (cursor+1<total) TextRenderer.DrawText(g,"❯",small,ActionBox(1),applied.Accent,center);
            }
            if (suggest)
            {
                stop=ActionBox(0).Left;
                TextRenderer.DrawText(g,Polish ? "Porównaj" : "Compare",small,ActionBox(0),applied.Saved,center);
            }
            var title=new Rectangle(2*pad,box.Top,Math.Max(1,stop-3*pad),box.Height);
            string label=translated ? (Polish ? "Tłumaczenie" : "Translation") : (Polish ? "Oryginał" : "Original");
            if (cursor+1<total) label=(Polish ? "Historia " : "History ")+(cursor+1)+" / "+total;
            string action=Polish ? "   ·   Dodaj obszar  Ctrl + Alt + F5" : "   ·   Add area  Ctrl + Alt + F5";
            if (canAdd && TextRenderer.MeasureText(label+action+"    "+AccessibleName,small).Width<title.Width) label+=action;
            var flags=TextFormatFlags.SingleLine|TextFormatFlags.NoPrefix|TextFormatFlags.VerticalCenter;
            TextRenderer.DrawText(g,label,small,title,stripe,flags);
            if (TextRenderer.MeasureText(label+"    "+AccessibleName,small).Width<title.Width)
                TextRenderer.DrawText(g,AccessibleName,small,title,applied.Accent,flags|TextFormatFlags.Right);
            int top=pad+small.Height;
            TextRenderer.DrawText(g,DisplayText,Font,new Rectangle(pad,top,ClientSize.Width-pad*2,
                ClientSize.Height-top-pad/2),ForeColor,LineFlags);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing) { drag.End(false); hint.Dispose(); }
            if (disposing && small!=null) { small.Dispose(); small=null; Font.Dispose(); }
            base.Dispose(disposing);
        }
    }

    internal sealed class InlineEditor : CaptionSurface
    {
        [DllImport("user32.dll",CharSet=CharSet.Unicode)]
        private static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wParam,IntPtr lParam);
        private readonly TextBox draft;
        private readonly Label saved;
        private readonly Action<bool> finish;
        private readonly OriginalTip hint=new OriginalTip();
        private readonly int pad;
        private readonly CaptionAppearance appearance;
        private readonly CaptionDrag drag;
        private readonly float scale;
        private readonly Rectangle region,readArea;
        internal override bool MovingCaption { get { return drag.Active; } }
        internal CaptureOutline Outline { get { return drag.Outline; } }
        private readonly Button styleButton;
        private Font textFont;
        internal InlineEditor(Rectangle spot,Rectangle region,Rectangle readArea,float scale,bool reveal,CaptionAppearance appearance,
                              Action<Form> configure,string source,string previous,
                              Action<string> change,Action<bool> finish)
        {
            this.finish=finish;
            this.scale=scale;
            this.region=region;
            this.readArea=readArea;
            this.appearance=appearance;
            drag=new CaptionDrag(this,appearance);
            var style=appearance.Style;
            bool pl=InlineCaption.Polish;
            Text=pl ? "ScriptNeko · Tłumaczenie" : "ScriptNeko · Translation";
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.None;
            StartPosition=FormStartPosition.Manual;
            ShowInTaskbar=false;
            TopMost=true;
            DoubleBuffered=true;
            // Keep the passive caption's bounds, font and baseline. Multiline text
            // scrolls with the caret rather than expanding into the selected area.
            Bounds=spot;
            pad=(int)(16*scale);
            Font=new Font("Segoe UI",12*scale,FontStyle.Bold,GraphicsUnit.Pixel);
            SetupSurface(style,Font.Height+pad/2+pad/4,reveal);
            var done=new Button { Text=pl ? "Gotowe" : "Done", FlatStyle=FlatStyle.Flat,
                BackColor=Color.FromArgb(107,72,225), ForeColor=Color.White, Cursor=Cursors.Hand,
                UseMnemonic=false, TabIndex=1 };
            done.FlatAppearance.BorderSize=0;
            done.SetBounds(Width-pad-(int)(78*scale),pad/4,(int)(78*scale),Font.Height+pad/2);
            done.Click+=delegate { this.finish(true); };
            Controls.Add(done);
            styleButton=new Button { Name="appearance",Text=pl ? "Wygląd" : "Style",
                FlatStyle=FlatStyle.Flat,ForeColor=style.Accent,Cursor=Cursors.Hand,TabIndex=2 };
            styleButton.FlatAppearance.BorderSize=0;
            styleButton.SetBounds(done.Left-(int)(82*scale),done.Top,(int)(76*scale),done.Height);
            styleButton.Click+=delegate { hint.Hide(); configure(this); if (!IsDisposed) draft.Focus(); };
            Controls.Add(styleButton);
            saved=new Label { Name="grip",ForeColor=style.Accent,TextAlign=ContentAlignment.MiddleLeft,AutoEllipsis=true,
                Text=pl ? "Ctrl + A   ·   Zaznacz całość" : "Ctrl + A   ·   Select all",UseMnemonic=false };
            saved.SetBounds(2*pad,done.Top,styleButton.Left-3*pad,done.Height);
            Controls.Add(saved);
            saved.Cursor=Cursors.SizeAll;
            saved.MouseDown+=StartMove;
            saved.MouseMove+=MoveHeader;
            saved.MouseUp+=EndMove;
            saved.MouseCaptureChanged+=delegate { if (!saved.Capture) drag.End(false); };
            foreach (Control part in new Control[] { saved,styleButton,done })
                part.MouseEnter+=delegate { WatchPointer(PointerPosition); };
            MouseDown+=StartMove;
            MouseMove+=MoveHeader;
            MouseUp+=EndMove;
            MouseCaptureChanged+=delegate { if (!Capture) drag.End(false); };
            textFont=style.CreateFont(scale);
            draft=new TextBox { Name="draft",AccessibleName=pl ? "Tłumaczenie" : "Translation",
                AccessibleDescription=source,Multiline=true,TabIndex=0,AcceptsReturn=true,BorderStyle=BorderStyle.None,
                Font=textFont,
                BackColor=BackColor,ForeColor=ForeColor,
                Text=previous.Length==0 ? source : previous };
            int top=pad+Font.Height;
            draft.SetBounds(pad,top,Width-2*pad,Height-top-pad/2);
            // EM_SETMARGINS. Match the no-padding text layout in the passive caption
            // instead of adding a second left inset based on the edit font.
            draft.HandleCreated+=delegate { SendMessage(draft.Handle,0xd3,new IntPtr(3),IntPtr.Zero); };
            Controls.Add(draft);
            draft.MouseEnter+=delegate { WatchPointer(PointerPosition); };
            draft.MouseHover+=delegate {
                if (!IsDisposed && !drag.Active && draft.TextLength!=0 && draft.Text!=source)
                    hint.Show(source,region,Bounds);
            };
            draft.MouseLeave+=delegate { hint.Hide(); };
            draft.MouseDown+=delegate { hint.Hide(); };
            draft.KeyDown+=delegate { hint.Hide(); };
            draft.TextChanged+=delegate { hint.Hide(); change(draft.Text); };
            ActiveControl=draft;
            draft.Select(0,0);
        }
        private void StartMove(object sender,MouseEventArgs e)
        {
            if (e.Button!=MouseButtons.Left) return;
            var handle=(Control)sender;
            if (handle==this && e.Y>=draft.Top) return;
            hint.Hide();
            RevealHeader();
            drag.Begin(handle,handle.PointToScreen(e.Location),region,readArea,scale);
        }
        private void MoveHeader(object sender,MouseEventArgs e)
        {
            if (drag.Active) drag.Move(((Control)sender).PointToScreen(e.Location));
            else if (sender==this) Cursor=e.Y<draft.Top ? Cursors.SizeAll : Cursors.Default;
        }
        private void EndMove(object sender,MouseEventArgs e)
        {
            if (e.Button==MouseButtons.Left && drag.Active) { drag.End(true); draft.Focus(); }
        }
        internal void Restyle()
        {
            var style=appearance.Style;
            var old=textFont;
            int start=draft.SelectionStart,length=draft.SelectionLength;
            var work=Screen.FromRectangle(region).WorkingArea;
            var next=style.CreateFont(scale);
            int header=Font.Height+2*pad;
            int height=header+InlineCaption.TextHeight(draft.Text,next,Width-2*pad);
            var spot=InlineCaption.Place(region,work,Width,height,header+next.Height);
            if (spot.IsEmpty) spot=CaptionPosition.Constrain(new Rectangle(Location,new Size(Width,height)),work,region);
            if (spot.IsEmpty) { next.Dispose(); return; }
            SuspendLayout();
            try
            {
                Bounds=appearance.Position.Restore(spot,work,region);
                draft.Font=next;
                textFont=draft.Font;
                if (!ReferenceEquals(next,textFont)) next.Dispose();
                SendMessage(draft.Handle,0xd3,new IntPtr(3),IntPtr.Zero);
                draft.Height=Height-draft.Top-pad/2;
                if (!ReferenceEquals(old,textFont)) old.Dispose();
                SetupSurface(style,styleButton.Bottom,HeaderOpen);
                draft.BackColor=style.Background;
                draft.ForeColor=style.Ink;
                styleButton.ForeColor=saved.ForeColor=style.Accent;
                draft.Select(start,length);
                draft.ScrollToCaret();
            }
            finally { ResumeLayout(true); }
            Refresh();
        }
        internal void StartSelection(Point press,bool held)
        {
            // The caption received the initial press. Let the native edit control
            // hit-test it and own the rest of the drag, including wrapped lines.
            var point=draft.PointToClient(press);
            if (point.Y<0) return; // A header click opens the editor only.
            int x=Math.Max(0,Math.Min(point.X,draft.ClientSize.Width-1));
            int y=Math.Min(point.Y,draft.ClientSize.Height-1);
            var position=new IntPtr((y<<16)|(x&0xffff));
            SendMessage(draft.Handle,0x201,new IntPtr(1),position); // WM_LBUTTONDOWN
            // A quick click may already be over by the time the editor appears.
            if (!held && !draft.IsDisposed)
                SendMessage(draft.Handle,0x202,IntPtr.Zero,position); // WM_LBUTTONUP
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            using (var b=new SolidBrush(saved.ForeColor)) e.Graphics.FillRectangle(b,0,0,Math.Max(3,pad/4),Height);
            CaptionDrag.PaintGrip(e.Graphics,pad,saved.Top+saved.Height/2,scale,appearance.Style.Accent);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing) { drag.End(false); hint.Dispose(); if (textFont!=null) { textFont.Dispose(); textFont=null; } }
            base.Dispose(disposing);
        }
        internal void Saved(bool blank)
        {
            saved.ForeColor=appearance.Style.Saved;
            saved.Text=InlineCaption.Polish ?
                (blank ? "Usunięto tłumaczenie" : "Zapisano   ·   Zakończ klawiszem Enter") :
                (blank ? "Translation cleared" : "Saved   ·   Enter to finish");
            Invalidate(new Rectangle(0,0,Math.Max(3,pad/4),Height));
        }
        protected override bool ProcessCmdKey(ref Message msg,Keys data)
        {
            if (data==(Keys.Control|Keys.Oemcomma)) { styleButton.PerformClick(); return true; }
            if (data==(Keys.Control|Keys.A) && draft.Focused)
            {
                draft.SelectAll();
                return true;
            }
            if (data==(Keys.Shift|Keys.Enter) && draft.Focused)
            {
                draft.SelectedText=Environment.NewLine;
                return true;
            }
            if (data==Keys.Enter || data==(Keys.Control|Keys.Enter) || data==Keys.Escape)
            {
                finish(true);
                return true;
            }
            return base.ProcessCmdKey(ref msg,data);
        }
    }
}
