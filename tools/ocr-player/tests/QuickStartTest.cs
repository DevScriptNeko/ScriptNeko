// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Drawing;
using System.Globalization;
using System.Threading;
using System.Reflection;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class QuickStartTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private static MainForm app;
        private static T Get<T>(string name) { return (T)typeof(MainForm).GetField(name,Hidden).GetValue(app); }
        private static void Call(string name, params object[] args) { typeof(MainForm).GetMethod(name,Hidden).Invoke(app,args); }
        private static void Check(bool state,string text) { if (!state) throw new Exception(text); }
        private static void Preview(string label)
        {
            var home=Get<Panel>("home");
            Check(home.Visible && !Get<Panel>("options").Visible,"Advanced controls at launch");
            Check(!Get<Button>("translate").Visible && !Get<Button>("play").Visible,"Tabs at launch");
            Check(app.ClientRectangle.Contains(home.Bounds) && !app.VerticalScroll.Visible && !app.HorizontalScroll.Visible,
                "Unexpected scrolling "+app.ClientSize+" "+home.Bounds);
            foreach(Control item in home.Controls)
            {
                if (!item.Visible) continue;
                Check(home.ClientRectangle.Contains(item.Bounds),"Outside home "+item.Text+" "+item.Bounds);
                foreach(Control other in home.Controls)
                    if (other!=item && other.Visible)
                        Check(!item.Bounds.IntersectsWith(other.Bounds),"Overlap "+item.Text+" / "+other.Text);
                if (!(item is Label || item is Button)) continue;
                var text=TextRenderer.MeasureText(item.Text,item.Font,new Size(item.Width-6,int.MaxValue),
                    TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix);
                Check(text.Height<=item.Height && text.Width<=item.Width,"Clipped "+item.Text+" "+text+" "+item.Size);
            }
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                using(var bitmap=new Bitmap(home.Width,home.Height))
                {
                    home.DrawToBitmap(bitmap,home.ClientRectangle);
                    bitmap.Save(Path.Combine(Path.GetTempPath(),label+".png"));
                }
            Console.WriteLine(label+" passed. "+home.Size);
        }
        private static void ReaderChanges(string lang)
        {
            var menu=Get<ComboBox>("gameLanguage");
            var engine=Get<ComboBox>("engine");
            var code=Get<ComboBox>("language");
            var start=Get<Button>("startNow");
            var add=Get<Button>("addLanguage");
            int installed=menu.Items.Count;
            Check(add.Visible && add.Enabled && add.Text==(lang=="pl" ? "+ Dodaj język" : "+ Add language"),"No Add language");
            var clean=new string[0];
            Call("ReplaceReaders",clean,clean);
            Check(!start.Enabled && !menu.Enabled && menu.Items.Count==0 && add.Enabled,"No-reader fallback");
            Preview("missing-"+lang);
            using (var panel=(Form)typeof(MainForm).GetMethod("LanguageHelp",Hidden).Invoke(app,null))
            {
                panel.Show(app);
                Application.DoEvents();
                var open=(Button)panel.Controls["openLanguages"];
                var refresh=(Button)panel.Controls["refreshReaders"];
                Check(open.Visible && refresh.Visible && refresh.Text==(lang=="pl" ? "Odśwież" : "Refresh"),"Missing refresh");
                foreach (Control c in panel.Controls)
                {
                    Check(panel.ClientRectangle.Contains(c.Bounds),"Outside help "+c.Text);
                    var text=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-8,int.MaxValue),
                        TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix);
                    Check(text.Height<=c.Height && text.Width<=c.Width,"Clipped help "+c.Text);
                }
                if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                    using(var image=new Bitmap(panel.ClientSize.Width,panel.ClientSize.Height))
                    {
                        using(var g=Graphics.FromImage(image)) g.Clear(panel.BackColor);
                        foreach (Control c in panel.Controls) c.DrawToBitmap(image,c.Bounds);
                        image.Save(Path.Combine(Path.GetTempPath(),"language-help-"+lang+".png"));
                    }
                refresh.PerformClick();
                Check(panel.DialogResult==DialogResult.OK,"Refresh did not confirm");
                panel.Close();
            }
            // Exercise the real modal path and local discovery. Do not invoke
            // the Windows Settings link, launch an OCR job or scan the screen.
            bool confirmed=false;
            using (var click=new System.Windows.Forms.Timer { Interval=60 })
            {
                int attempts=0;
                click.Tick+=delegate {
                    if (++attempts>35)
                    {
                        click.Stop();
                        foreach (var window in app.OwnedForms) if (window.Modal) window.Close();
                        return;
                    }
                    if (app.OwnedForms.Length!=1) return;
                    var panel=app.OwnedForms[0];
                    if (!panel.Visible) return;
                    click.Stop();
                    var refresh=panel.Controls["refreshReaders"] as Button;
                    if (refresh==null) { panel.Close(); return; }
                    confirmed=Get<bool>("configuring");
                    refresh.PerformClick();
                };
                click.Start();
                add.PerformClick();
                click.Stop();
            }
            Check(confirmed && !Get<bool>("configuring") && menu.Items.Count==installed &&
                menu.SelectedIndex==-1 && !start.Enabled,"Local refresh failed");
            Call("ReplaceReaders",new[]{"en-US","pl","ja"},new[]{"eng","pol","jpn","jpn_vert"});
            Check(menu.Items.Count==4 && menu.SelectedIndex==-1 && !start.Enabled,"Duplicates or implicit selection");
            menu.SelectedIndex=3;
            Check(start.Enabled && engine.SelectedIndex==1 && code.SelectedIndex==3,"Vertical Japanese lost");
            Call("ReplaceReaders",new[]{"pl","en-US"},new[]{"jpn_vert","eng","jpn"});
            Check(code.SelectedIndex==0 && menu.SelectedIndex==2 && engine.SelectedIndex==1,"Slot used instead of code");
            code.SelectedIndex=1;
            Call("ReplaceReaders",new[]{"en-US","pl"},new[]{"jpn","jpn_vert","eng"});
            Check(engine.SelectedIndex==1 && code.SelectedIndex==2 && menu.SelectedIndex==0,"Lost advanced selection");
            Call("ReplaceReaders",new[]{"pl","en-US"},new[]{"jpn"});
            Check(!start.Enabled && code.SelectedIndex==-1 && menu.SelectedIndex==-1,"Fallback changed the engine");
            menu.SelectedIndex=0;
            Check(engine.SelectedIndex==0 && code.SelectedIndex==0 && start.Enabled,"Cannot choose a replacement");
            foreach (string flag in new[]{"running","reading","configuring","pickingChoice"})
            {
                typeof(MainForm).GetField(flag,Hidden).SetValue(app,true);
                Call("ReplaceReaders",clean,clean);
                typeof(MainForm).GetField(flag,Hidden).SetValue(app,false);
                Check(menu.Items.Count==3 && menu.SelectedIndex==0,"Reloaded during "+flag);
            }
            Check(Get<Recording>("recording")==null,"Refresh created a recording");
            string path=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".ocr.json");
            try
            {
                var previous=new Recording(path,false);
                previous.Add("Test dialogue");
                previous.SetTranslation(0,"Przekład");
                Call("OpenRecording",path,true);
                var opened=Get<Recording>("recording");
                string before=File.ReadAllText(path);
                Call("ReplaceReaders",new[]{"en-US"},new[]{"eng"});
                Check(!start.Enabled && menu.SelectedIndex==-1 && Get<Recording>("recording")==opened &&
                    Get<int>("current")==0 && opened.TranslationAt(0)=="Przekład" &&
                    File.ReadAllText(path)==before,"Existing recording changed when its reader disappeared");
            }
            finally { File.Delete(path); }
            Console.WriteLine("Reader changes passed: "+lang);
        }
        private static void Run(string lang)
        {
            string root=Path.Combine(Path.GetTempPath(),"sn-quick-"+Guid.NewGuid().ToString("N"));
            app.AutoFolder=root;
            var button=Get<Button>("startNow");
            Check(button.Enabled && button.Text==(lang=="pl" ? "Zaznacz dialog" : "Select dialogue"),"Cannot start");
            Check(!Directory.Exists(root) && Get<Recording>("recording")==null,"Unexpected recording");
            Preview("home-"+lang);
            var menu=Get<ComboBox>("gameLanguage");
            for (int i=0;i<menu.Items.Count;i++)
            {
                menu.SelectedIndex=i;
                Check(Get<ComboBox>("language").SelectedIndex>=0 && button.Enabled,"Invalid reader");
                Check(menu.SelectedIndex==i,"Reader selection changed during engine switch");
                if (menu.Text=="Japanese" || menu.Text=="Japoński") Preview("japanese-"+lang);
            }
            menu.SelectedIndex=0;
            Get<Button>("more").PerformClick();
            Check(Get<Button>("backHome").Visible && Get<Panel>("options").Visible,"No options");
            Get<Button>("play").PerformClick();
            Check(Get<bool>("player") && !Get<Button>("toggle").Enabled,"Started without a patch");
            Get<Button>("backHome").PerformClick();
            Check(!button.Enabled,"Quick start allowed playback without a patch");
            Get<Button>("more").PerformClick();
            string file=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".snocr");
            try
            {
                File.WriteAllText(file,"ScriptNekoOCR/1\n"+Key.Id("Hello")+"\t"+
                    Convert.ToBase64String(Key.Utf8.GetBytes("Cześć"))+"\n",Key.Utf8);
                Call("OpenPatch",file);
                Get<Button>("backHome").PerformClick();
                Check(button.Enabled && Get<Rectangle>("region").IsEmpty,"Player cannot start from selection");
                Preview("player-"+lang);
                using(var fixture=new Form { ClientSize=new Size(400,200) })
                {
                    var target=new WindowArea(fixture.Handle);
                    Call("BindArea",target,Rectangle.Inflate(target.Client,-10,-10));
                    Call("RefreshButtons");
                    Preview("paused-player-"+lang);
                }
                Get<Button>("alternate").PerformClick();
                Check(!Get<bool>("player") && !Directory.Exists(root),"Switch created a recording");
                Check(new Patch(file).Lookup("Hello")=="Cześć","Changed the patch");
                using(var board=new Form {ClientSize=new Size(400,200)})
                {
                    var window=new WindowArea(board.Handle);
                    Call("BindArea",window,Rectangle.Inflate(window.Client,-10,-10));
                    Call("RefreshButtons");
                    Check(button.Enabled && Get<Button>("redraw").Visible,"Cannot reselect");
                    Preview("resume-"+lang);
                    // Render the live controls without starting capture or creating a recording.
                    foreach(var name in new[]{"running","addRegistered","nextRegistered"})
                        typeof(MainForm).GetField(name,Hidden).SetValue(app,true);
                    Call("RefreshButtons");
                    Check(Get<Button>("addArea").Visible && !Get<Button>("nextArea").Enabled &&
                        !menu.Visible,"Running layout missing area control");
                    Preview("running-"+lang);
                    Call("UseSessionArea",Rectangle.Inflate(window.Client,-40,-40));
                    Call("RefreshButtons");
                    Check(Get<Button>("nextArea").Enabled && Get<Button>("nextArea").Text.Contains("2/2"),
                        "No switch after second area");
                    Preview("two-areas-"+lang);
                    foreach(var name in new[]{"running","addRegistered","nextRegistered"})
                        typeof(MainForm).GetField(name,Hidden).SetValue(app,false);
                    Call("RefreshButtons");
                }
            }
            finally { File.Delete(file); }
            ReaderChanges(lang);
        }
        [STAThread] public static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try
            {
                foreach(string lang in new[]{"pl","en"})
                {
                    Thread.CurrentThread.CurrentUICulture=CultureInfo.GetCultureInfo(lang=="pl"?"pl-PL":"en-US");
                    using(app=new MainForm((h,b,r)=>false))
                    {
                        app.Show();
                        Application.DoEvents();
                        Run(lang);
                        app.Close();
                    }
                }
                Console.WriteLine("Quick start passed.");
                return 0;
            }
            catch(Exception e) { Console.WriteLine(e.ToString()); return 1; }
        }
    }
}
