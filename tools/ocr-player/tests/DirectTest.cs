// SPDX-License-Identifier: GPL-3.0-only
// Only the synthetic strings below reach the editor. No screen captures.
using System;
using System.IO;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class DirectTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private static MainForm app;
        private static T Get<T>(string name)
        {
            return (T)typeof(MainForm).GetField(name,Hidden).GetValue(app);
        }
        private static void Call(string name, params object[] args)
        {
            typeof(MainForm).GetMethod(name,Hidden).Invoke(app,args);
        }
        private static void Click(string name)
        {
            var button=Get<Button>(name);
            Check(button.Visible && button.Enabled,"Unavailable: "+name);
            button.PerformClick();
        }
        private static void Check(bool state, string msg)
        {
            if (!state) throw new Exception(msg);
        }

        private static void Layout()
        {
            var view=(Panel)app.Controls[0];
            var editor=Get<Panel>("editor");
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                using (var picture=new Bitmap(view.Width,view.Height))
                {
                    view.DrawToBitmap(picture,view.ClientRectangle);
                    picture.Save(Path.Combine(Path.GetTempPath(),"translate.png"));
                }
            Check(editor.Visible && view.ClientRectangle.Contains(editor.Bounds),"Editor not visible");
            foreach (Control box in editor.Controls)
            {
                Check(editor.ClientRectangle.Contains(box.Bounds),"Outside editor: "+box.AccessibleName);
                foreach(Control other in editor.Controls)
                    if (box!=other && box.Visible && other.Visible)
                        Check(!box.Bounds.IntersectsWith(other.Bounds),"Overlap: "+box.Text+" with "+other.Text);
                if (!(box is Button || box is Label) || !box.Visible) continue;
                var text=TextRenderer.MeasureText(box.Text,box.Font,new Size(box.Width-4,int.MaxValue),
                    TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
                Check(text.Height<=box.Height && text.Width<=box.Width,"Clipped: "+box.Text);
            }
            Console.WriteLine("Editor bounds OK, client "+app.ClientSize+".");
        }

        private static void Run(string root, Form fixture)
        {
            app.AutoFolder=root;
            Check(!Get<bool>("player"),"Use a clean output folder");
            Click("more");
            Click("translate");
            var input=Get<TextBox>("translation");
            var original=Get<TextBox>("original");
            Check(!input.Enabled && !Directory.Exists(root),"Opening Translate should not start recording");
            Click("record");
            // Automatic recording without a save dialog, even before the first translation.
            var window=new WindowArea(fixture.Handle);
            Call("BindArea",window,new Rectangle(window.Client.Location,new Size(200,100)));
            Call("RefreshButtons");
            Click("toggle");
            Check(Get<bool>("running"),Get<Label>("status").Text);
            var file=Get<Recording>("recording").FilePath;
            Check(Path.GetDirectoryName(file)==root && new Recording(file,true).Count==0,"Missing automatic file");
            const string first="今夜の星空はとても美しい", second="Meet me at the old lighthouse";
            Call("CaptureLine",first);
            Check(new Recording(file,true).Count==1,"Missing untranslated original");
            Call("ShowEditor");
            Check(original.Text==first && original.ReadOnly && input.Text=="","Bad first line");
            input.Text="Jak pięknie";
            Check(new Recording(file,true).TranslationAt(0)==input.Text,"Draft not saved on change");
            Call("CaptureLine",second);
            Check(original.Text==first && input.Text=="Jak pięknie","New OCR replaced the edited line");
            input.AppendText(" dziś widać gwiazdy!");
            Check(Get<Button>("latest").Enabled,"Missing incoming line indication");
            Layout();
            Click("latest");
            Check(original.Text==second && input.Text=="","Bad current line");
            input.Text="Tekst wielowierszowy\r\n第二行 🌙";
            Check(new Recording(file,true).TranslationAt(1)==input.Text,"Multiline edit not saved");
            Click("previous");
            Check(input.Text=="Jak pięknie dziś widać gwiazdy!","Wrong row updated");
            Click("next");
            input.Clear();
            Check(new Recording(file,true).TranslationAt(1)=="","Clear failed");
            Call("CaptureLine",first);
            Check(original.Text==second && Get<Recording>("recording").Count==2,"Repetition changed selection");
            Click("latest");
            Check(original.Text==first && input.Text.Length>0,"Repeated dialogue lost translation");
            Click("untranslated");
            Check(original.Text==second && input.Text=="","Go to blank failed");
            input.Text="Spotkajmy się przy starej latarni.";
            Call("Commit");
            Check(!Get<bool>("editing") && app.WindowState==FormWindowState.Minimized,"Return to game failed");
            Call("Stop");
            app.WindowState=FormWindowState.Normal;
            Check(!Get<Button>("undo").Enabled,"Undo may discard translations");
            Call("OpenRecording",file,true);
            Click("translate");
            Get<NumericUpDown>("line").Value=1;
            Check(original.Text==first && input.Text=="Jak pięknie dziś widać gwiazdy!","Resume failed");
            var patch=Path.Combine(root,"demo.snocr");
            Get<Recording>("recording").ExportPatch(patch);
            Check(new Patch(patch).Lookup(second)=="Spotkajmy się przy starej latarni.","Export failed");
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
            {
                File.Copy(file,Path.Combine(Path.GetTempPath(),"direct.ocr.json"),true);
                File.Copy(patch,Path.Combine(Path.GetTempPath(),"direct.snocr"),true);
            }
            // An external writer must not be overwritten. Navigation must retain the unsaved draft.
            var other=new Recording(file,true);
            other.SetTranslation(0,"Druga kopia");
            input.Text="Niezapisany szkic";
            Click("next");
            Click("play");
            Check(Get<bool>("dirty") && Get<bool>("editing") && input.Text=="Niezapisany szkic" &&
                original.Text==first && new Recording(file,true).TranslationAt(0)=="Druga kopia","Lost conflict");
            string copy=Path.Combine(root,"recovery.ocr.json");
            Check(Get<Button>("export").Text=="Save copy","Missing recovery option");
            Call("Recover",copy);
            Check(!Get<bool>("dirty") && new Recording(copy,true).TranslationAt(0)=="Niezapisany szkic" &&
                new Recording(file,true).TranslationAt(0)=="Druga kopia","Failed to recover edit");
            input.AppendText("!");
            Check(new Recording(copy,true).TranslationAt(0)==input.Text,"Recovered file did not become active");
            File.Delete(copy);
            Call("OpenRecording",file,true);
            Get<NumericUpDown>("line").Value=1;
            Check(input.Text=="Druga kopia","Reopen failed");
            Click("play");
            Check(Get<bool>("player") && !Get<Panel>("editor").Visible,"Player isolation failed");
            File.Delete(file);
            File.Delete(patch);
            Directory.Delete(root);
            Console.WriteLine("Direct editor passed: auto file, edits, capture during editing, history, resume, patch, conflicts.");
        }

        [STAThread]
        private static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            int result=1;
            using (app=new MainForm((h,b,r)=>false))
            {
                app.Shown+=delegate {
                    try
                    {
                        using (var fixture=new Form { ClientSize=new Size(320,180), StartPosition=FormStartPosition.Manual,
                            Location=Screen.PrimaryScreen.WorkingArea.Location })
                            Run(Path.Combine(Path.GetTempPath(),"sn-direct-"+Guid.NewGuid().ToString("N")),fixture);
                        result=0;
                    }
                    catch (Exception ex) { Console.WriteLine(ex.ToString()); }
                    finally
                    {
                        // Do not block unattended tests with an unsaved-changes dialog on a failed assertion.
                        typeof(MainForm).GetField("dirty",Hidden).SetValue(app,false);
                        app.Close();
                    }
                };
                Application.Run(app);
            }
            return result;
        }
    }
}
