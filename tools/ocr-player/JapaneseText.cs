// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    [Flags]
    internal enum JapaneseMode { Original=0, HideRuby=1, LightText=2, DarkText=4 }

    // Optional image-only cleanup for Tesseract jpn and jpn_vert. Never guess a
    // missing word or strip kana from the recognized string.
    internal static class JapaneseText
    {
        internal static bool Supported(string code) { return code=="jpn" || code=="jpn_vert"; }

        internal static bool Valid(JapaneseMode mode)
        {
            var contrast=mode & ~JapaneseMode.HideRuby;
            return contrast==JapaneseMode.Original || contrast==JapaneseMode.LightText || contrast==JapaneseMode.DarkText;
        }

        private struct Band
        {
            internal int Start, End, Left, Right, Count;
            internal int Height { get { return End-Start+1; } }
            internal int Width { get { return Right-Left+1; } }
        }

        // Null means "read the unchanged frame". The caller owns a returned copy.
        internal static Bitmap Prepare(Bitmap frame,bool vertical,JapaneseMode mode)
        {
            var contrast=mode & ~JapaneseMode.HideRuby;
            if (mode==JapaneseMode.Original || !Valid(mode)) return null;
            int width=frame.Width, height=frame.Height;
            ScreenReader.CheckSize(width,height);
            var pixels=new byte[width*height];
            var row=new byte[width*4];
            var bounds=new Rectangle(0,0,width,height);
            bool styled=contrast!=JapaneseMode.Original;
            bool light=contrast==JapaneseMode.LightText;
            int totalDark=0;
            var source=frame.LockBits(bounds,ImageLockMode.ReadOnly,PixelFormat.Format32bppRgb);
            try
            {
                int i=0;
                for (int y=0;y<height;++y)
                {
                    Marshal.Copy(IntPtr.Add(source.Scan0,y*source.Stride),row,0,row.Length);
                    for (int j=0;j<row.Length;j+=4)
                    {
                        byte gray;
                        if (styled)
                        {
                            // Favor white/black lettering over saturated scenery.
                            int low=Math.Min(row[j],Math.Min(row[j+1],row[j+2]));
                            int high=Math.Max(row[j],Math.Max(row[j+1],row[j+2]));
                            int tint=high-low;
                            gray=(byte)(light ? Math.Max(0,low-tint) : Math.Min(255,high+tint));
                        }
                        else
                        {
                            gray=(byte)((29*row[j]+150*row[j+1]+77*row[j+2])>>8);
                            if (gray<128) ++totalDark;
                        }
                        pixels[i++]=gray;
                    }
                }
            }
            finally { frame.UnlockBits(source); }

            // Dark ink on white for Tesseract. A ramp from ~25% to ~60% of the
            // tonal range keeps antialiased punctuation near outlined glyphs.
            if (!styled) light=totalDark>pixels.Length/2;
            int ink=0;
            for (int i=0;i<pixels.Length;++i)
            {
                int v=light ? 255-pixels[i] : pixels[i];
                if (styled) v=Math.Max(0,Math.Min(255,(v-65)*3));
                if (v<128) ++ink;
                pixels[i]=(byte)v;
            }
            if (ink<32 || ink>pixels.Length/3) return null;
            if ((mode & JapaneseMode.HideRuby)!=0)
            {
                bool removed=RemoveRuby(pixels,width,height,vertical);
                if (!styled && !removed) return null;
            }
            if (vertical && styled) SupportFineStrokes(pixels,width,height);
            var output=new Bitmap(width,height,PixelFormat.Format32bppRgb);
            try
            {
                var target=output.LockBits(bounds,ImageLockMode.WriteOnly,PixelFormat.Format32bppRgb);
                try
                {
                    int i=0;
                    for (int y=0;y<height;++y)
                    {
                        for (int j=0;j<row.Length;j+=4)
                        {
                            row[j]=row[j+1]=row[j+2]=pixels[i++];
                            row[j+3]=255;
                        }
                        Marshal.Copy(row,0,IntPtr.Add(target.Scan0,target.Stride*y),row.Length);
                    }
                }
                finally { output.UnlockBits(target); }
                return output;
            }
            catch { output.Dispose(); throw; }
        }

        // Thin strokes in small outlined columns can become disconnected at
        // Tesseract's greyscale threshold. Darken midtones only when
        // a single narrow column contains mostly one-pixel runs. This leaves
        // white space and solid ink unchanged and never enlarges the frame.
        private static void SupportFineStrokes(byte[] pixels,int width,int height)
        {
            int left=width,right=-1,thin=0,runs=0;
            for (int y=0;y<height;++y)
            {
                for (int x=0;x<width;++x)
                {
                    if (pixels[y*width+x]>=128) continue;
                    int start=x;
                    while (x+1<width && pixels[y*width+x+1]<128) ++x;
                    if (x==start) ++thin;
                    ++runs;
                    left=Math.Min(left,start);
                    right=Math.Max(right,x);
                    if (right-left>=28) return;
                }
            }
            if (runs<48 || thin*5<runs*3 || right-left<12) return;
            // Very light faces have little solid ink left after edge filtering.
            // Preserve more of their antialiasing without dilating nearby marks.
            var ramp=thin*4>=runs*3 ? FineInk : RegularInk;
            for (int i=0;i<pixels.Length;i++) pixels[i]=ramp[pixels[i]];
        }

        private static readonly byte[] FineInk=ToneCurve(3.5), RegularInk=ToneCurve(1.3);

        private static byte[] ToneCurve(double gamma)
        {
            var ramp=new byte[256];
            for (int i=0;i<ramp.Length;i++)
                ramp[i]=(byte)Math.Round(255*Math.Pow(i/255.0,gamma));
            return ramp;
        }

        // Project perpendicular to the reading direction, starting above a
        // horizontal row or to the right of a vertical column. A clear gap is
        // required: touching marks and glyphs are deliberately left in place.
        private static bool RemoveRuby(byte[] pixels,int width,int height,bool vertical)
        {
            int across=vertical ? width : height, along=vertical ? height : width;
            int step=vertical ? width : 1;
            var bands=new List<Band>();
            for (int line=0;line<across;++line)
            {
                int at=vertical ? width-1-line : line*width;
                int left=along,right=-1,count=0;
                for (int j=0;j<along;++j,at+=step)
                    if (pixels[at]<128)
                    {
                        if (j<left) left=j;
                        right=j;
                        ++count;
                    }
                if (count==0) continue;
                var band=new Band { Start=line,End=line,Left=left,Right=right,Count=count };
                if (bands.Count>0 && bands[bands.Count-1].End+1==line)
                {
                    var previous=bands[bands.Count-1];
                    band.Start=previous.Start;
                    band.Left=Math.Min(left,previous.Left);
                    band.Right=Math.Max(right,previous.Right);
                    band.Count+=previous.Count;
                    bands[bands.Count-1]=band;
                }
                else bands.Add(band);
            }
            bool changed=false;
            for (int i=0;i+1<bands.Count;++i)
            {
                var note=bands[i];
                var text=bands[i+1];
                int gap=text.Start-note.End-1;
                if (text.Height<18 || text.Width<text.Height*3 ||
                    note.Height<6 || note.Height*100>text.Height*54 || gap>text.Height/2 ||
                    note.Left<text.Left-note.Height || note.Right>text.Right+note.Height ||
                    note.Width<note.Height*2 || note.Width*10>text.Width*9 ||
                    note.Count*4>text.Count || note.Count<note.Height*2) continue;
                for (int line=note.Start;line<=note.End;++line)
                {
                    int at=(vertical ? width-1-line : line*width)+note.Left*step;
                    int gapAt=(vertical ? width-2-note.End : (note.End+1)*width)+note.Left*step;
                    for (int j=0;j<note.Width;++j,at+=step,gapAt+=step) pixels[at]=pixels[gapAt];
                }
                changed=true;
                ++i;
            }
            return changed;
        }
    }

    internal sealed partial class MainForm
    {
        private readonly ComboBox japaneseStyle=new ComboBox();
        private readonly CheckBox hideRuby=new CheckBox();
        private Label japaneseLabel;

        private bool JapaneseReader
        {
            get
            {
                int slot=language.SelectedIndex;
                return engine.SelectedIndex==1 && slot>=0 && slot<tess.Length && JapaneseText.Supported(tess[slot]);
            }
        }

        private JapaneseMode JapaneseOptions
        {
            get
            {
                if (!JapaneseReader) return JapaneseMode.Original;
                var mode=japaneseStyle.SelectedIndex==1 ? JapaneseMode.LightText :
                    japaneseStyle.SelectedIndex==2 ? JapaneseMode.DarkText : JapaneseMode.Original;
                return hideRuby.Checked ? mode|JapaneseMode.HideRuby : mode;
            }
            set
            {
                var contrast=value & ~JapaneseMode.HideRuby;
                japaneseStyle.SelectedIndex=contrast==JapaneseMode.LightText ? 1 :
                    contrast==JapaneseMode.DarkText ? 2 : 0;
                hideRuby.Checked=(value & JapaneseMode.HideRuby)!=0;
            }
        }

        private void SetupJapanese(Panel view)
        {
            japaneseLabel=LabelAt(view,Ui("Text style","Styl napisów"),24,219,119,35,9,true);
            japaneseStyle.Name="japaneseStyle";
            japaneseStyle.AccessibleName=japaneseLabel.Text;
            japaneseStyle.DropDownStyle=ComboBoxStyle.DropDownList;
            japaneseStyle.SetBounds(150,224,225,32);
            japaneseStyle.Items.AddRange(new[] {Ui("Original","Oryginał"),
                Ui("Light letters","Jasne litery"),Ui("Dark letters","Ciemne litery")});
            hideRuby.Name="hideRuby";
            hideRuby.Text=Ui("Ignore furigana","Pomiń furiganę");
            hideRuby.SetBounds(390,219,226,35);
            view.Controls.Add(japaneseStyle);
            view.Controls.Add(hideRuby);
            JapaneseOptions=JapaneseMode.Original;
        }

        private void RefreshJapanese()
        {
            bool show=JapaneseReader && !editing;
            tip.Visible=!show && !editing;
            japaneseLabel.Visible=japaneseStyle.Visible=hideRuby.Visible=show;
            japaneseStyle.Enabled=hideRuby.Enabled=show && !running && !reading && !configuring && !pickingChoice;
        }
    }
}
