// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class JapaneseTextTest
    {
        private const string First="今夜の星空はとても美しい";
        private const string Second="明日は駅前で会いましょう。";
        private static string Line=First;
        private static int before,after,attempts,losses,clean;
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;

        private static void Check(bool state,string text)
        {
            if (!state) throw new Exception(text);
        }

        private static void Boundaries()
        {
            using (var frame=new Bitmap(320,130,PixelFormat.Format32bppRgb))
            using (var g=Graphics.FromImage(frame))
            {
                foreach (var note in new[]{new Rectangle(40,20,50,8),new Rectangle(40,52,50,8),
                    new Rectangle(40,32,154,24),new Rectangle(40,53,8,2),new Rectangle(250,46,26,10)})
                {
                    g.Clear(Color.White);
                    g.FillRectangle(Brushes.Black,20,60,160,24);
                    g.FillRectangle(Brushes.Black,note);
                    Check(JapaneseText.Prepare(frame,false,JapaneseMode.HideRuby)==null,
                        "A distant, touching, full-size or misplaced band was removed");
                }
                g.Clear(Color.White);
                g.FillRectangle(Brushes.Black,20,60,160,24);
                g.FillRectangle(Brushes.Black,40,44,40,10);
                Check(JapaneseText.Prepare(frame,false,JapaneseMode.LightText|JapaneseMode.DarkText)==null,
                    "Conflicting polarities should be ignored");
                Check(JapaneseText.Prepare(frame,true,JapaneseMode.HideRuby)==null,"Wrong reading direction");
                using (var result=JapaneseText.Prepare(frame,false,JapaneseMode.HideRuby))
                {
                    Check(result!=null && result.GetPixel(52,45).R==255,"Small adjacent band remains");
                    Check(result.GetPixel(52,61).R==0 && frame.GetPixel(52,45).R==0,"Main text or input changed");
                }
            }
        }

        private static void Layouts()
        {
            string root=Path.Combine(Path.GetTempPath(),"sn-japanese-"+Guid.NewGuid().ToString("N"));
            string file=Path.Combine(root,"games-v1.json");
            Directory.CreateDirectory(root);
            try
            {
                var store=new RegionStore(root,true);
                var client=new Rectangle(0,0,800,600);
                var box=new Rectangle(25,440,750,128);
                var defaults=GameSetup.Capture("Default",client,new[]{box},box,1,"jpn",0,
                    new CaptionStyle(),new CaptionPosition(),new PlaybackStyle());
                store.Save(defaults);
                Check(!File.ReadAllText(file).Contains("Japanese"),"Default layout changed");
                Check(new RegionStore(root,true).List()[0].Game.Japanese==JapaneseMode.Original,"Old layout altered");
                var selected=JapaneseMode.HideRuby|JapaneseMode.LightText;
                var preset=GameSetup.Capture("Novel",client,new[]{box},box,1,"jpn_vert",1,
                    new CaptionStyle(),new CaptionPosition(),new PlaybackStyle(),selected);
                store.Save(preset);
                var entries=new RegionStore(root,true).List();
                Check(Array.Find(entries,e=>e.Name=="Novel").Game.Japanese==selected,"Options lost");
                string good=File.ReadAllText(file);
                foreach (string bad in new[]{good.Replace("\"Japanese\":3","\"Japanese\":6"),
                    good.Replace("\"Japanese\":3","\"Japanese\":8"),good.Replace("jpn_vert","eng"),
                    good.Replace("\"Engine\":1","\"Engine\":0")})
                {
                    Check(bad!=good,"Malformed test fixture");
                    File.WriteAllText(file,bad,Key.Utf8);
                    try { store.List(); throw new Exception("Invalid Japanese mode accepted"); }
                    catch (InvalidDataException) { }
                    Check(File.ReadAllText(file)==bad,"Read modified invalid file");
                }
            }
            finally { File.Delete(file); Directory.Delete(root); }
        }

        private static void Controls(string ui)
        {
            Thread.CurrentThread.CurrentUICulture=CultureInfo.GetCultureInfo(ui);
            using (var app=new MainForm((_,area,window)=>false))
            {
                var type=typeof(MainForm);
                var options=type.GetProperty("JapaneseOptions",Hidden);
                var style=(ComboBox)type.GetField("japaneseStyle",Hidden).GetValue(app);
                var label=(Label)type.GetField("japaneseLabel",Hidden).GetValue(app);
                var ruby=(CheckBox)type.GetField("hideRuby",Hidden).GetValue(app);
                var engine=(ComboBox)type.GetField("engine",Hidden).GetValue(app);
                var language=(ComboBox)type.GetField("language",Hidden).GetValue(app);
                type.GetMethod("ReplaceReaders",Hidden).Invoke(app,new object[]{new[]{"ja"},new[]{"eng","jpn","jpn_vert"}});
                type.GetMethod("ShowOptions",Hidden).Invoke(app,null);
                engine.SelectedIndex=1;
                language.SelectedIndex=1;
                Check(style.Enabled && ruby.Enabled && !ruby.Checked && style.SelectedIndex==0,"Default filters");
                Check(ruby.Text==(ui=="pl" ? "Pomiń furiganę" : "Ignore furigana"),"Language");
                style.SelectedIndex=2;
                ruby.Checked=true;
                Check((JapaneseMode)options.GetValue(app)==(JapaneseMode.DarkText|JapaneseMode.HideRuby),"Options not applied");
                language.SelectedIndex=0;
                Check(!style.Enabled && !ruby.Enabled && (JapaneseMode)options.GetValue(app)==JapaneseMode.Original,"English leaked");
                engine.SelectedIndex=0;
                Check(!style.Enabled && !ruby.Enabled && (JapaneseMode)options.GetValue(app)==JapaneseMode.Original,"Windows leaked");
                engine.SelectedIndex=1;
                language.SelectedIndex=2;
                options.SetValue(app,JapaneseMode.LightText|JapaneseMode.HideRuby);
                Check(style.Enabled && style.SelectedIndex==1 && ruby.Checked,"Restored options");
                foreach (string flag in new[]{"running","reading","configuring","pickingChoice","editing"})
                {
                    type.GetField(flag,Hidden).SetValue(app,true);
                    type.GetMethod("RefreshJapanese",Hidden).Invoke(app,null);
                    Check(!style.Enabled && !ruby.Enabled,"Enabled while "+flag);
                    type.GetField(flag,Hidden).SetValue(app,false);
                }
                type.GetMethod("RefreshJapanese",Hidden).Invoke(app,null);
                if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                {
                    GC.KeepAlive(app.Handle);
                    app.PerformLayout();
                    var panel=style.Parent;
                    using (var image=new Bitmap(panel.Width,panel.Height))
                    {
                        using (var g=Graphics.FromImage(image)) g.Clear(app.BackColor);
                        foreach (Control c in new Control[]{label,style,ruby})
                        {
                            GC.KeepAlive(c.Handle);
                            Check(panel.ClientRectangle.Contains(c.Bounds),"Outside advanced panel");
                            Check(TextRenderer.MeasureText(c.Text,c.Font).Width<c.Width,"Clipped "+c.Text);
                            c.DrawToBitmap(image,c.Bounds);
                        }
                        var crop=Rectangle.Union(Rectangle.Union(label.Bounds,style.Bounds),ruby.Bounds);
                        using (var strip=image.Clone(crop,image.PixelFormat))
                            strip.Save(Path.Combine(Path.GetTempPath(),"japanese-options-"+ui+".png"));
                    }
                }
            }
        }

        private static Bitmap Draw(string family,int size,bool vertical,bool ruby,bool styled,bool light)
        {
            int length=size*Line.Length+102,extent=size*3+12;
            var frame=new Bitmap(vertical ? extent : length,vertical ? length : extent,PixelFormat.Format32bppRgb);
            using (var font=new Font(family,size,GraphicsUnit.Pixel))
            using (var note=new Font(family,size*0.40f,GraphicsUnit.Pixel))
            using (var g=Graphics.FromImage(frame))
            {
                g.TextRenderingHint=TextRenderingHint.AntiAliasGridFit;
                g.SmoothingMode=SmoothingMode.AntiAlias;
                var ink=light ? Brushes.White : Brushes.Black;
                g.Clear(light ? Color.MidnightBlue : Color.White);
                if (styled)
                {
                    using (var bg=new LinearGradientBrush(new Rectangle(0,0,frame.Width,frame.Height),
                        Color.FromArgb(95,102,148),Color.FromArgb(195,148,121),vertical ? 90 : 0))
                        g.FillRectangle(bg,0,0,frame.Width,frame.Height);
                    using (var border=new Pen(light ? Color.Black : Color.White,size/8f) { LineJoin=LineJoin.Round })
                    using (var shape=new GraphicsPath())
                    {
                        if (vertical)
                            for (int i=0;i<Line.Length;++i)
                                shape.AddString(Line[i].ToString(),font.FontFamily,0,size,new PointF(size,24+i*(size+2)),StringFormat.GenericDefault);
                        else shape.AddString(Line,font.FontFamily,0,size,new PointF(10,size),StringFormat.GenericDefault);
                        g.DrawPath(border,shape);
                        g.FillPath(ink,shape);
                    }
                }
                else if (vertical)
                {
                    for (int i=0;i<Line.Length;++i)
                        g.DrawString(Line[i].ToString(),font,ink,size,24+i*(size+2));
                }
                else g.DrawString(Line,font,ink,10,size);
                if (ruby)
                {
                    string kana=Line==First ? "こんや" : "あした";
                    string stars=Line==First ? "ほしぞら" : "えきまえ";
                    if (vertical)
                    {
                        for (int i=0;i<kana.Length;++i)
                            g.DrawString(kana[i].ToString(),note,ink,2.29f*size,25+i*size/2);
                        for (int i=0;i<stars.Length;++i)
                            g.DrawString(stars[i].ToString(),note,ink,2.29f*size,25+3*(size+2)+i*size/2);
                    }
                    else
                    {
                        g.DrawString(kana,note,ink,15,size*0.62f);
                        g.DrawString(stars,note,ink,10+3*size,size*0.62f);
                    }
                }
            }
            return frame;
        }

        private static void Compare(string family,int size,bool vertical,bool ruby,bool styled,bool light)
        {
            string code=vertical ? "jpn_vert" : "jpn";
            string id=family+"-"+size+(vertical?"-v":"-h")+(ruby?"-ruby":"")+(styled?"-style":"")+(light?"-light":"-dark");
            var mode=ruby ? JapaneseMode.HideRuby : JapaneseMode.Original;
            if (styled) mode|=light ? JapaneseMode.LightText : JapaneseMode.DarkText;
            using (var frame=Draw(family,size,vertical,ruby,styled,light))
            {
                var old=new TesseractReader(code).ReadAsync(frame).GetAwaiter().GetResult();
                Check(JapaneseText.Prepare(frame,vertical,JapaneseMode.Original)==null,"Changed default");
                using (var changed=JapaneseText.Prepare(frame,vertical,mode==JapaneseMode.Original ? JapaneseMode.HideRuby : mode))
                {
                    if (mode==JapaneseMode.Original)
                    {
                        Check(changed==null,"Removed clean text "+id);
                        clean++;
                        return;
                    }
                    var result=new TesseractReader(code,mode).ReadAsync(frame).GetAwaiter().GetResult();
                    if (old==Line) before++;
                    if (result==Line) after++;
                    if (old==Line && result!=Line) losses++;
                    attempts++;
                    Console.WriteLine("{0}: {1} -> {2}{3}",id,old==Line?"pass":old,result==Line?"pass":result,changed==null?" (skipped)":"");
                    if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                    {
                        frame.Save(Path.Combine(Path.GetTempPath(),id+".png"));
                        if (changed!=null) changed.Save(Path.Combine(Path.GetTempPath(),id+"-prepared.png"));
                    }
                }
            }
        }

        private static void MoreVertical()
        {
            // Different sentences, including punctuation. Run both polarities
            // with a thin, a regular, a medium and a proportional Japanese font.
            string[] samples={"君の名前を教えてください。","放課後は図書館で待っている。",
                "時間がないから急ごう。","誰もいない教室に戻った。"};
            int total=0,raw=0,filtered=0,lost=0;
            foreach (string family in new[]{"Yu Gothic","Yu Gothic Light","Yu Gothic Medium","MS PGothic"})
            {
                using (var probe=new Font(family,24,GraphicsUnit.Pixel))
                    if (!String.Equals(probe.Name,family,StringComparison.OrdinalIgnoreCase))
                    {
                        Console.WriteLine("Unavailable font: "+family);
                        continue;
                    }
                for (int i=0;i<samples.Length;i++)
                {
                    Line=samples[i];
                    foreach (bool light in new[]{false,true})
                    {
                        int size=i%2==0 ? 24 : 28;
                        var mode=light ? JapaneseMode.LightText : JapaneseMode.DarkText;
                        using (var frame=Draw(family,size,true,false,true,light))
                        {
                            var original=new TesseractReader("jpn_vert").ReadAsync(frame).GetAwaiter().GetResult();
                            var result=new TesseractReader("jpn_vert",mode).ReadAsync(frame).GetAwaiter().GetResult();
                            ++total;
                            if (original==Line) ++raw;
                            if (result==Line) ++filtered;
                            if (original==Line && result!=Line) ++lost;
                            Console.WriteLine("Extra;{0};{1};{2};{3};{4};{5}",family,size,light?"light":"dark",
                                Line,original==Line?"pass":original,result==Line?"pass":result);
                        }
                    }
                }
            }
            Console.WriteLine("Extra vertical: original {0}/{2}, styled {1}/{2}, lost {3}.",raw,filtered,total,lost);
            Check(total>0 && lost==0 && filtered>raw,"Additional vertical OCR regression");
        }

        [STAThread]
        private static int Main()
        {
            Console.OutputEncoding=System.Text.Encoding.UTF8;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Boundaries();
            Layouts();
            Controls("pl");
            Controls("en");
            Console.WriteLine("Japanese filter layout roundtrip, legacy formats and hidden PL/EN UI passed.");
            foreach (var tag in new[]{"jpn","jpn_vert"})
                if (Array.IndexOf(TesseractReader.Languages(),tag)<0) return 77;
            MoreVertical();
            foreach (int size in new[]{24,36})
            {
                Line=size==36 ? First : Second;
                foreach (bool vertical in new[]{false,true})
                foreach (bool light in new[]{false,true})
                    foreach (var family in new[]{"MS Gothic","Yu Gothic"})
                    {
                        Compare(family,size,vertical,false,false,light);
                        Compare(family,size,vertical,true,false,light);
                        Compare(family,size,vertical,false,true,light);
                        Compare(family,size,vertical,true,true,light);
                    }
            }
            Console.WriteLine("Exact before {0}/{2}, after {1}/{2}; regressions {3}, clean preserved {4}.",before,after,attempts,losses,clean);
            Check(losses==0 && after>before && after>=attempts*3/4,"OCR regression or insufficient gain");
            return 0;
        }
    }
}
