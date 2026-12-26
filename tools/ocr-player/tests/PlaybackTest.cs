// SPDX-License-Identifier: GPL-3.0-only
// Compile with build.ps1 -Test PlaybackTest. Synthetic lines only. No desktop capture.
using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class PlaybackTest
    {
        [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Point pt);
        [DllImport("user32.dll")] private static extern bool GetLayeredWindowAttributes(
            IntPtr h, out uint key, out byte opacity, out uint flags);
        [DllImport("user32.dll")] private static extern bool SetWindowPos(
            IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);

        private static void Check(bool value,string message)
        {
            if (!value) throw new Exception(message);
        }

        private static T Get<T>(object instance,string name)
        {
            return (T)instance.GetType().GetField(name,BindingFlags.NonPublic|BindingFlags.Instance).GetValue(instance);
        }

        private static void Preferences(string root)
        {
            string folder=Path.Combine(root,"fresh");
            var defaults=PlaybackStore.Load(folder);
            Check(defaults.Points==18 && defaults.Opacity==94 && defaults.Palette==0 &&
                !defaults.Original && !defaults.Below && !Directory.Exists(folder),"Defaults wrote a file");
            var preferred=new PlaybackStyle(31,83,2,true,true);
            PlaybackStore.Save(folder,preferred);
            var style=PlaybackStore.Load(folder);
            Check(style.Points==31 && style.Opacity==83 && style.Palette==2 &&
                style.Below && style.Original,"Failed to restore settings");
            Check(style.WithSize(18).Points==18 && style.Points==31 && style.WithSize(18).Original,"Size override");
            string[] files=Directory.GetFiles(folder);
            Check(files.Length==1 && File.ReadAllBytes(files[0]).Length==5,"Extra saved data");
            PlaybackStore.Save(folder,defaults);
            Check(!PlaybackStore.Load(folder).Original && Directory.GetFiles(folder).Length==1,"Replacing settings");
            foreach (var bytes in new[] { new byte[0], new byte[]{2,31,83,2,1}, new byte[]{1,31,0,2,1},
                new byte[]{1,0,83,2,1}, new byte[]{1,31,83,5,1}, new byte[]{1,31,83,2,4}, new byte[10000] })
            {
                File.WriteAllBytes(files[0],bytes);
                Check(!PlaybackStore.Load(folder).Original && PlaybackStore.Load(folder).Points==18,"Bad file accepted");
                Check(Convert.ToBase64String(bytes)==Convert.ToBase64String(File.ReadAllBytes(files[0])),"File rewritten");
            }
            File.Delete(files[0]);
            Directory.Delete(folder);
            Console.WriteLine("Settings: defaults without writes, round trip, replacement, invalid and oversized files passed.");
        }

        private static PlaybackHistory History()
        {
            var h=new PlaybackHistory();
            for (int i=0;i<100;i++) h.Add("A","Start",false);
            h.Add("B",null,true);
            h.Add("B",null,false);
            h.Add("A","Start",false);
            Check(h.Count==3 && h[0].Source=="A" && h[1].Translation==null && h[2].Source=="A","Duplicate handling");
            for (int i=0;i<200;i++) h.Add("Line "+i,"Translated",false);
            Check(h.Count==64 && h[0].Source=="Line 199" && h[63].Source=="Line 136","History bounds");
            h.Clear();
            Check(h.Count==0,"History clear");
            h.Add("月がきれいですね。","Ale piękny księżyc.",false);
            h.Add("気をつけて。",null,true);
            Console.WriteLine("History: repeated frames, A-B-A, missed matches, newest-first order and memory bound passed.");
            return h;
        }

        private static void Appearance(PlaybackHistory h)
        {
            var style=new PlaybackStyle(22,87,1,true,true);
            using (var panel=new PlaybackPanel(style,h))
            {
                panel.Opacity=0;
                panel.Show();
                Application.DoEvents();
                var recent=Get<ComboBox>(panel,"recent");
                var details=Get<TextBox>(panel,"details");
                Check(details.Parent.ClientRectangle.Contains(details.Bounds),"History details overflow");
                Check(details.ReadOnly && details.Text.Contains("気をつけて。") && details.Text.Contains("No match"),
                    "Missed line not visible");
                recent.SelectedIndex=1;
                Check(details.Text.Contains("Ale piękny księżyc.") && details.Text.Contains("月がきれいですね。"),
                    "Translation not shown");
                var colors=Get<ComboBox>(panel,"palette");
                var sample=Get<Label>(panel,"sample");
                for (int i=0;i<colors.Items.Count;i++)
                {
                    colors.SelectedIndex=i;
                    Check(sample.ForeColor==panel.Style.Ink && sample.BackColor==panel.Style.Background &&
                        sample.ForeColor!=sample.BackColor, "Color preview");
                }
                Get<NumericUpDown>(panel,"points").Value=44;
                Check(sample.Font.SizeInPoints==44 && panel.Style.Points==44,"Preview size");
                foreach (Control control in panel.Controls)
                {
                    Check(panel.DisplayRectangle.Contains(control.Bounds),"Clipped: "+control.Text);
                    foreach (Control other in panel.Controls)
                        Check(control==other || !control.Bounds.IntersectsWith(other.Bounds),"Overlap: "+control.Text);
                    if (!(control is Button || control is Label || control is CheckBox)) continue;
                    var bounds=TextRenderer.MeasureText(control.Text,control.Font,
                        new Size(control.Width-4,int.MaxValue),TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak);
                    Check(bounds.Height<=control.Height && bounds.Width<=control.Width,"Clipped text: "+control.Text);
                }
                Get<NumericUpDown>(panel,"points").Value=22;
                colors.SelectedIndex=1;
                recent.SelectedIndex=0;
                if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                    using (var bitmap=new Bitmap(panel.Width,panel.Height))
                    {
                        panel.DrawToBitmap(bitmap,new Rectangle(Point.Empty,panel.Size));
                        using (var image=bitmap.Clone(new Rectangle(
                            Point.Subtract(panel.PointToScreen(Point.Empty),new Size(panel.Location)),
                            panel.ClientSize),bitmap.PixelFormat))
                            image.Save(Path.Combine(Path.GetTempPath(),"playback.png"));
                    }
                Console.WriteLine("Panel: "+panel.ClientSize+", missed match details, style and layout passed.");
            }
        }

        private static void Captions()
        {
            Rectangle screen=new Rectangle(-1920,-200,1920,1080);
            Rectangle region=new Rectangle(-1650,290,1000,120);
            Check(Subtitle.Placement(region,screen,900,80).Bottom<region.Top,"Default side");
            Check(Subtitle.Placement(region,screen,900,80,true).Top>region.Bottom,"Lower side");
            region.Y=screen.Bottom-region.Height-2;
            Check(Subtitle.Placement(region,screen,900,80,true).Bottom<region.Top,"Lower fallback");
            Check(Subtitle.Placement(screen,screen,900,80,true).IsEmpty,"Area obscured");
            screen=Screen.PrimaryScreen.Bounds;
            region=new Rectangle(screen.Left+30,screen.Top+screen.Height/2-30,screen.Width-60,60);
            using (var plain=new Subtitle(12))
            {
                Check(Math.Abs(plain.Opacity-.94)<.01 && plain.ForeColor==Color.White,"Caption defaults");
                plain.Opacity=0;
                plain.SetPlayback(region,"行く","Idę");
                Check(plain.Displayed && Get<string>(plain,"text")=="Idę","Old translation changed");
                var cursor=new Point(plain.Left+plain.Width/2,plain.Top+8);
                plain.UpdateHoverAt(cursor);
                var tip=Get<OriginalTip>(plain,"hoverTip");
                Check(tip.Displayed && tip.AccessibleName=="行く" && !tip.Bounds.IntersectsWith(region),
                    "Player did not show the recognized original");
                plain.UpdateHoverAt(region.Location);
                Check(!tip.Displayed,"Stale player tooltip after leaving caption");
                plain.SetPlayback(region,"行きます","Idę");
                plain.UpdateHoverAt(cursor);
                Check(tip.Displayed && tip.AccessibleName=="行きます","Repeated translation kept stale original");
                plain.SetPlayback(region,"行くな",null);
                Check(!plain.Displayed,"Stale caption after no match");
                Check(!tip.Displayed,"Stale tooltip after no match");
            }
            using (var caption=new Subtitle(new PlaybackStyle(10,82,3,true,true)))
            {
                Check(caption.ForeColor==Color.Black && caption.BackColor==Color.White &&
                    Math.Abs(caption.Opacity-.82)<.01,"Appearance");
                caption.Opacity=0;
                caption.SetPlayback(region,"行く","Idę");
                Check(caption.Displayed && Get<string>(caption,"text").Contains("行く") &&
                    Get<string>(caption,"text").Contains("Idę") && !caption.Bounds.IntersectsWith(region),
                    "Bilingual caption");
                caption.SetPlayback(region,"行くな",null);
                Check(caption.Displayed && Get<string>(caption,"text").Contains("Original (no match)") &&
                    Get<string>(caption,"text").Contains("行くな"),"No-match original missing");
                caption.SetPlayback(region,new string('X',5000),"Idę");
                Check(caption.Displayed && Get<string>(caption,"text")=="Idę","No translation fallback");
                caption.SetPlayback(region,new string('X',5000),null);
                Check(!caption.Displayed,"Too-long original not hidden");
            }
            Console.WriteLine("Captions: placement, fallback, bilingual and untranslated text passed.");
        }

        private static void ClickThrough()
        {
            Rectangle screen=Screen.PrimaryScreen.WorkingArea;
            var box=new Rectangle(screen.Left+50,screen.Top+screen.Height/2,screen.Width-100,30);
            // Probe the window underneath the text. Do not send clicks or inspect other apps.
            using (var board=new Form { FormBorderStyle=FormBorderStyle.None, ShowInTaskbar=false })
            {
                Check(SetWindowPos(board.Handle,new IntPtr(-1),box.Left+box.Width/2-50,box.Top-150,
                    100,150,0x10 | 0x40),"Could not place synthetic board");
                foreach (int opacity in new[]{94,100})
                using (var caption=new Subtitle(new PlaybackStyle(10,opacity)))
                {
                    caption.SetPlayback(box,"A","B");
                    Application.DoEvents();
                    var center=new Point(caption.Left+caption.Width/2,caption.Top+caption.Height/2);
                    Check(board.Bounds.Contains(center),"Board does not cover test point");
                    uint key,flags;
                    byte alpha;
                    bool layered=GetLayeredWindowAttributes(caption.Handle,out key,out alpha,out flags);
                    bool passed=WindowFromPoint(center)==board.Handle;
                    Console.WriteLine("Opacity {0}%: layered={1}, alpha={2}, click-through={3}",opacity,layered,alpha,passed);
                    Check(layered && (flags&2)!=0 && (opacity!=100 || alpha==255) && passed,
                        "Subtitle blocked the selected window at "+opacity+"%");
                }
            }
        }

        [STAThread]
        public static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string root=Path.Combine(Path.GetTempPath(),"sn-caption-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            Preferences(root);
            Appearance(History());
            Captions();
            ClickThrough();
            Directory.Delete(root);
            Console.WriteLine("Player tests passed.");
        }
    }
}
