// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // The sample uses local text only. Settings are applied by the owner on OK.
    internal sealed class CaptionPanel : Form
    {
        private readonly ComboBox family=new ComboBox(), palette=new ComboBox();
        private readonly NumericUpDown points=new NumericUpDown(), opacity=new NumericUpDown();
        private readonly NumericUpDown backgroundOpacity=new NumericUpDown(), textOpacity=new NumericUpDown();
        private readonly TrackBar slider=new TrackBar(), backgroundSlider=new TrackBar(), textSlider=new TrackBar();
        private readonly CheckBox reset=new CheckBox();
        private readonly Panel body=new Panel { Dock=DockStyle.Fill,AutoScroll=true };
        private readonly Sample sample=new Sample();
        private readonly float scale;
        private readonly Font normal, bold;
        private bool updating;

        internal CaptionStyle Style { get; private set; }
        internal bool ResetPosition { get; private set; }

        internal CaptionPanel(CaptionStyle initial,bool polish)
        {
            SuspendLayout();
            AutoScaleMode=AutoScaleMode.None;
            StartPosition=FormStartPosition.Manual;
            FormBorderStyle=FormBorderStyle.FixedDialog;
            MaximizeBox=MinimizeBox=ShowInTaskbar=false;
            TopMost=true;
            Text=polish ? "ScriptNeko  ·  Wygląd napisu" : "ScriptNeko  ·  Caption appearance";
            BackColor=Color.FromArgb(249,248,255);
            ForeColor=Color.FromArgb(36,28,66);
            var work=Screen.FromPoint(Cursor.Position).WorkingArea;
            // Create the handle on the correct monitor before querying its DPI.
            Location=new Point(work.Left+work.Width/2-Width/2,work.Top+work.Height/2-Height/2);
            scale=InlineCaption.ScaleFor(Handle,work);
            normal=new Font("Segoe UI",13.5F*scale,FontStyle.Regular,GraphicsUnit.Pixel);
            bold=new Font("Segoe UI",13.5F*scale,FontStyle.Bold,GraphicsUnit.Pixel);
            Font=normal;
            int width=Math.Min(Px(424),work.Width-(Width-ClientSize.Width));
            int height=Math.Min(Px(454),work.Height-(Height-ClientSize.Height));
            ClientSize=new Size(width,height);
            Location=new Point(work.Left+(work.Width-Width)/2,work.Top+(work.Height-Height)/2);
            var actions=new Panel { Dock=DockStyle.Bottom,Height=Px(62) };
            Controls.Add(body);
            Controls.Add(actions);
            body.SuspendLayout();
            body.AutoScrollMinSize=new Size(0,Px(391));
            int right=width-Px(18)-(height<Px(453) ? SystemInformation.VerticalScrollBarWidth : 0);
            int left=Px(18), split=right-Px(98);

            sample.Text=polish ? "Dobry wieczór." : "Good evening.";
            sample.AccessibleRole=AccessibleRole.StaticText;
            sample.Name="sample";
            sample.SetBounds(left,Px(16),right-left,Px(76));
            body.Controls.Add(sample);

            var fonts=new SortedSet<string>(StringComparer.CurrentCultureIgnoreCase) { "Segoe UI" };
            foreach (var face in FontFamily.Families)
            {
                using (face)
                {
                    try
                    {
                        string name=face.Name;
                        if (!String.IsNullOrWhiteSpace(name) && name.Length<=64 && name[0]!='@' &&
                            face.IsStyleAvailable(FontStyle.Regular)) fonts.Add(name);
                    }
                    catch (ArgumentException) { } // Unsupported local face.
                }
            }
            family.BeginUpdate();
            foreach (var name in fonts) family.Items.Add(name);
            family.EndUpdate();
            family.MaxDropDownItems=9;
            family.IntegralHeight=true;
            Field(family,"family",polish ? "Czcionka" : "Font",left,104,split-left-Px(12));
            points.Minimum=10;
            points.Maximum=32;
            Field(points,"points",polish ? "Rozmiar (pt)" : "Size (pt)",split,104,right-split);
            palette.Items.AddRange(polish ?
                new[] { "Neko", "Biel na czerni", "Bursztyn na czerni", "Czerń na bieli" } :
                new[] { "Neko", "White on black", "Amber on black", "Black on white" });
            Field(palette,"palette",polish ? "Kolory" : "Colors",left,170,right-left);

            string opacityTitle=polish ? "Krycie (%)" : "Opacity (%)";
            var title=new Label { Text=opacityTitle,Font=bold,TextAlign=ContentAlignment.MiddleLeft };
            title.SetBounds(left,Px(230),right-left,Px(22));
            body.Controls.Add(title);
            OpacityRow(opacity,slider,"opacity",polish ? "Okno" : "Window",opacityTitle,30,left,256,right);
            OpacityRow(backgroundOpacity,backgroundSlider,"backgroundOpacity",polish ? "Tło" : "Background",
                opacityTitle,0,left,288,right);
            OpacityRow(textOpacity,textSlider,"textOpacity",polish ? "Tekst" : "Text",opacityTitle,20,left,320,right);
            reset.Name="resetPosition";
            reset.Text=polish ? "Przywróć automatyczne położenie" : "Restore automatic placement";
            reset.SetBounds(left,Px(352),right-left,Px(32));
            reset.Cursor=Cursors.Hand;
            body.Controls.Add(reset);

            int gap=Px(8), buttonWidth=Math.Min(Px(108),(width-2*left-2*gap)/3);
            var defaults=ActionAt(actions,"defaults",polish ? "Domyślne" : "Defaults",left,buttonWidth,false);
            var cancel=ActionAt(actions,"cancel",polish ? "Anuluj" : "Cancel",width-left-2*buttonWidth-gap,buttonWidth,false);
            var apply=ActionAt(actions,"apply",polish ? "Zastosuj" : "Apply",width-left-buttonWidth,buttonWidth,true);
            CancelButton=cancel;
            cancel.DialogResult=DialogResult.Cancel;
            AcceptButton=apply;
            apply.Click+=delegate { UpdatePreview(); ResetPosition=reset.Checked; DialogResult=DialogResult.OK; };
            defaults.Click+=delegate { SetValues(new CaptionStyle()); reset.Checked=true; };
            family.SelectedIndexChanged+=delegate { UpdatePreview(); };
            palette.SelectedIndexChanged+=delegate { UpdatePreview(); };
            points.ValueChanged+=delegate { UpdatePreview(); };
            SetValues(initial);
            body.ResumeLayout(true);
            ResumeLayout(true);
        }

        private int Px(int units) { return (int)Math.Round(units*scale); }

        private void OpacityRow(NumericUpDown value,TrackBar track,string name,string text,string title,
            int minimum,int left,int top,int right)
        {
            int start=left+Px(92), split=right-Px(72);
            var label=new Label { Text=text,TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false };
            label.SetBounds(left,Px(top),start-left,Px(26));
            body.Controls.Add(label);
            track.Name=name+"Slider";
            value.Name=name;
            value.AccessibleName=track.AccessibleName=text+" · "+title;
            value.Minimum=track.Minimum=minimum;
            value.Maximum=track.Maximum=100;
            track.AutoSize=false;
            track.TickStyle=TickStyle.None;
            track.LargeChange=5;
            track.Cursor=Cursors.Hand;
            track.SetBounds(start,Px(top),split-start-Px(8),Px(30));
            value.SetBounds(split,Px(top),right-split,Px(26));
            body.Controls.Add(track);
            body.Controls.Add(value);
            track.ValueChanged+=delegate { if (!updating) value.Value=track.Value; };
            value.ValueChanged+=delegate { UpdatePreview(); };
        }

        private void Field(Control control,string name,string title,int x,int y,int width)
        {
            var label=new Label { Text=title,Font=bold,TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false };
            label.SetBounds(x,Px(y),width,Px(22));
            body.Controls.Add(label);
            control.AccessibleName=title;
            control.Name=name;
            if (control is ComboBox list) list.DropDownStyle=ComboBoxStyle.DropDownList;
            control.SetBounds(x,Px(y+24),width,Px(30));
            body.Controls.Add(control);
        }

        private Button ActionAt(Panel parent,string name,string text,int x,int width,bool primary)
        {
            var purple=Color.FromArgb(94,57,207);
            var button=new Button { Name=name,Text=text,FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,Font=bold,
                ForeColor=primary ? Color.White : purple,BackColor=primary ? purple : Color.FromArgb(236,231,255) };
            button.FlatAppearance.BorderSize=0;
            button.SetBounds(x,Px(8),width,Px(38));
            parent.Controls.Add(button);
            return button;
        }

        private void SetValues(CaptionStyle style)
        {
            updating=true;
            family.SelectedIndex=family.FindStringExact(style.Family);
            if (family.SelectedIndex<0) family.SelectedItem="Segoe UI";
            points.Value=style.Points;
            palette.SelectedIndex=style.Palette;
            opacity.Value=style.Opacity;
            backgroundOpacity.Value=style.BackgroundOpacity;
            textOpacity.Value=style.TextOpacity;
            updating=false;
            UpdatePreview();
        }

        private void UpdatePreview()
        {
            if (updating || family.SelectedIndex<0 || palette.SelectedIndex<0) return;
            updating=true;
            try
            {
                slider.Value=(int)opacity.Value;
                backgroundSlider.Value=(int)backgroundOpacity.Value;
                textSlider.Value=(int)textOpacity.Value;
                Style=new CaptionStyle((string)family.SelectedItem,(int)points.Value,slider.Value,palette.SelectedIndex,
                    backgroundSlider.Value,textSlider.Value);
                sample.SetStylePreview(Style,scale);
            }
            finally { updating=false; }
        }

        private sealed class Sample : Panel
        {
            private CaptionStyle style;
            private Font type;
            internal Sample() { DoubleBuffered=true; }
            internal void SetStylePreview(CaptionStyle next,float scale)
            {
                if (style==null || style.Family!=next.Family || style.Points!=next.Points)
                {
                    if (type!=null) type.Dispose();
                    type=next.CreateFont(scale);
                }
                style=next;
                AccessibleName=Text;
                Invalidate();
            }
            protected override void OnPaint(PaintEventArgs e)
            {
                if (style==null || ClientSize.Width<=0 || ClientSize.Height<=0) return;
                // Draw the same backdrop twice: first without text, then with
                // the glyphs. Blending these RGB frames fades only the ink.
                using (var layer=new Bitmap(Width,Height,System.Drawing.Imaging.PixelFormat.Format32bppRgb))
                {
                    int alpha=(int)Math.Round(style.Opacity*style.BackgroundOpacity*255.0/10000);
                    using (var g=Graphics.FromImage(layer))
                    using (var bg=new LinearGradientBrush(ClientRectangle,Color.FromArgb(91,108,157),
                        Color.FromArgb(227,194,225),20F))
                    using (var shade=new SolidBrush(Color.FromArgb(alpha,style.Background)))
                    {
                        g.FillRectangle(bg,ClientRectangle);
                        g.FillRectangle(shade,ClientRectangle);
                    }
                    if (style.TextOpacity<100) e.Graphics.DrawImageUnscaled(layer,0,0);
                    using (var g=Graphics.FromImage(layer))
                    using (var accent=new SolidBrush(style.Accent))
                    {
                        g.FillRectangle(accent,0,0,Math.Max(3,Height/18),Height);
                        TextRenderer.DrawText(g,Text,type,ClientRectangle,style.Ink,TextFormatFlags.NoPrefix|
                            TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.SingleLine|
                            TextFormatFlags.EndEllipsis);
                    }
                    if (style.TextOpacity==100) e.Graphics.DrawImageUnscaled(layer,0,0);
                    else using (var attributes=new System.Drawing.Imaging.ImageAttributes())
                    {
                        attributes.SetColorMatrix(new System.Drawing.Imaging.ColorMatrix { Matrix33=style.TextOpacity/100F });
                        e.Graphics.DrawImage(layer,ClientRectangle,0,0,Width,Height,GraphicsUnit.Pixel,attributes);
                    }
                }
            }
            protected override void Dispose(bool disposing)
            {
                if (disposing && type!=null) type.Dispose();
                base.Dispose(disposing);
            }
        }

        protected override void Dispose(bool disposing)
        {
            base.Dispose(disposing);
            if (disposing) { normal?.Dispose(); bold?.Dispose(); }
        }
    }
}
