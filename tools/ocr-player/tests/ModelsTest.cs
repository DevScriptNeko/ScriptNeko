// SPDX-License-Identifier: GPL-3.0-only
// Build with -Test ModelsTest. By default run offline, using the shipped Japanese
// model. Optional arguments: a directory of catalog files, then --download-vie
// to explicitly test one real GitHub transfer in a temporary directory.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class ModelsTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private static void Check(bool state,string why)
        {
            if (!state) throw new Exception(why);
        }
        private static void Reject<T>(Action action) where T:Exception
        {
            try { action(); } catch (T) { return; }
            throw new Exception("Expected "+typeof(T).Name);
        }

        private static void Catalog()
        {
            using (var output=new MemoryStream())
            {
                Check(MainForm.WriteModel(null,output)==0 && output.Length==0,"Refresh returned a model");
                Check(MainForm.WriteModel("../path",output)==5 && output.Length==0,"Unlisted model emitted");
                Check(MainForm.WriteModel("chi_sim_vert",output)==0 &&
                    Key.Utf8.GetString(output.ToArray())=="tesseract\tchi_sim_vert\n","Wrong model protocol");
            }
            var codes=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var item in ModelStore.Catalog)
            {
                Check(codes.Add(item.Code) && ModelStore.Find(item.Code)==item,"Duplicate code");
                Check(item.Length>0 && item.Length<=8000000,"Unsafe size");
            }
            foreach (string code in new[]{"jpn","jpn_vert","chi_sim","chi_tra","chi_sim_vert",
                "chi_tra_vert","kor","kor_vert","eng","pol","vie","tha","ara","tur"})
                Check(ModelStore.Find(code)!=null,"Missing "+code);
            foreach (string code in new[]{null,"","..\\jpn","osd","jpn+eng","eng -l ita","jpn.traineddata","https://example.org"})
                Check(ModelStore.Find(code)==null,"Untrusted code: "+code);
        }

        private static void Verify(string root,string source)
        {
            var jpn=ModelStore.Find("jpn");
            var original=Path.Combine(source,jpn.FileName);
            var none=CancellationToken.None;
            var cancelled=new CancellationToken(true);
            Reject<OperationCanceledException>(()=>jpn.Import(root,original,cancelled));
            Reject<OperationCanceledException>(()=>jpn.Download(root,cancelled));
            Check(!jpn.Installed(root),"Cancelled import wrote a file");
            var wrong=Path.Combine(root,"wrong.traineddata");
            File.WriteAllBytes(wrong,new byte[9]);
            Reject<InvalidDataException>(()=>jpn.Import(root,wrong,none));
            var bad=File.ReadAllBytes(original);
            bad[13]^=1;
            File.WriteAllBytes(wrong,bad);
            Reject<InvalidDataException>(()=>jpn.Import(root,wrong,none));
            Check(!jpn.Installed(root),"Corrupt file accepted");
            int count=0;
            foreach (var item in ModelStore.Catalog)
            {
                var file=Path.Combine(source,item.FileName);
                if (!File.Exists(file)) continue;
                item.Import(root,file,none);
                Check(item.Installed(root),"Missing "+item.Code);
                ++count;
            }
            Console.WriteLine("Verified offline imports: "+count);
            var folder=jpn.Folder(root);
            var target=Path.Combine(folder,jpn.FileName);
            Reject<InvalidDataException>(()=>jpn.Import(root,wrong,none));
            Check(jpn.Installed(root),"Bad import corrupted existing language");
            using (jpn.OpenVerified(root)) Reject<IOException>(()=>File.WriteAllBytes(target,bad));
            File.WriteAllBytes(target,bad);
            Check(!jpn.Installed(root),"Tampered model accepted");
            jpn.Import(root,original,none);
            Check(jpn.Installed(root),"Repair failed");
            File.WriteAllText(Path.Combine(folder,"config"),"");
            Check(!jpn.Installed(root),"Extra files accepted");
            Reject<IOException>(()=>jpn.Import(root,original,none));
            Check(Directory.GetFiles(Path.Combine(root,"Models"),"*.tmp").Length==0,"Temporary file left");
        }

        private static void Menu(string ui)
        {
            Thread.CurrentThread.CurrentUICulture=CultureInfo.GetCultureInfo(ui);
            var shell=typeof(MainForm).GetConstructor(Hidden,null,new[]{typeof(string[])},null);
            using (var owner=(MainForm)shell.Invoke(new object[]{new[]{"eng"}}))
            using (var panel=(ModelPanel)typeof(MainForm).GetMethod("LanguageHelp",Hidden).Invoke(owner,null))
            {
                Check(!owner.Visible && !owner.IsHandleCreated && !panel.Visible,"Standalone picker opened the recorder");
                Check(panel.Transfer==null && panel.Requested==null,"Standalone picker started a download");
                Check(panel.Controls["refreshReaders"]!=null,"Missing standalone refresh");
            }
            using (var app=new MainForm((_,area,window)=>false))
            {
                var type=typeof(MainForm);
                type.GetMethod("ReplaceReaders",Hidden).Invoke(app,new object[]{new[]{"en-US","pl"},new[]{"eng","pol","chi_sim_vert"}});
                var engine=(ComboBox)type.GetField("engine",Hidden).GetValue(app);
                var lang=(ComboBox)type.GetField("language",Hidden).GetValue(app);
                var use=type.GetMethod("UseModel",Hidden);
                use.Invoke(app,new object[]{"pol"});
                Check(engine.SelectedIndex==1 && lang.SelectedIndex==1,"Windows duplicate stole selected model");
                use.Invoke(app,new object[]{"chi_sim_vert"});
                Check(engine.SelectedIndex==1 && lang.SelectedIndex==2,"Vertical model lost");
                Check(type.GetField("recording",Hidden).GetValue(app)==null,"Language selection started recording");
                using (var panel=(ModelPanel)type.GetMethod("LanguageHelp",Hidden).Invoke(app,null))
                {
                    if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                    {
                        // Create the native handles without showing or activating any form.
                        GC.KeepAlive(panel.Handle);
                        panel.PerformLayout();
                        using (var image=new Bitmap(panel.ClientSize.Width,panel.ClientSize.Height))
                        {
                            using (var g=Graphics.FromImage(image)) g.Clear(panel.BackColor);
                            foreach (Control c in panel.Controls)
                            {
                                GC.KeepAlive(c.Handle);
                                var size=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-8,int.MaxValue),
                                    TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix);
                                Check(panel.ClientRectangle.Contains(c.Bounds),"Outside dialog: "+c.Text);
                                Check(size.Width<=c.Width && size.Height<=c.Height,"Clipped: "+c.Text+" "+size+" "+c.Size);
                                c.DrawToBitmap(image,c.Bounds);
                            }
                            image.Save(Path.Combine(Path.GetTempPath(),"models-"+ui+".png"));
                        }
                    }
                    if (!panel.HasPicker) return;
                    var combo=(ComboBox)panel.Controls["modelLanguage"];
                    var button=(Button)panel.Controls["getModel"];
                    var read=(Button)panel.Controls["importModel"];
                    Check(combo.Items.Count==ModelStore.Catalog.Count,"Incomplete model menu");
                    Check(button.Text==(ui=="pl" ? "Pobierz i użyj" : "Download and use") && read.Enabled,"No download option");
                    combo.SelectedIndex=ModelStore.Catalog.IndexOf(ModelStore.Find("pol"));
                    Check(!read.Enabled && button.Text==(ui=="pl" ? "Użyj języka" : "Use language"),"Unneeded download");
                    combo.SelectedIndex=ModelStore.Catalog.IndexOf(ModelStore.Find("chi_tra_vert"));
                    Check(read.Enabled && !combo.Text.Contains("chi_tra"),"Untranslated language");
                    Check(panel.Transfer==null && panel.Requested==null,"Selection contacted the network");
                    using (var noEngine=new ModelPanel())
                    {
                        type.GetMethod("AddModelPicker",Hidden).Invoke(app,new object[]{noEngine,false});
                        Check(noEngine.Controls["tesseractHelp"]!=null && noEngine.Controls["getModel"]==null,
                            "Missing engine still offered downloads");
                    }
                }
            }
        }

        private static void Network(string root)
        {
            var item=ModelStore.Find("vie");
            using (var timeout=new CancellationTokenSource(60000)) item.Download(root,timeout.Token);
            Check(item.Installed(root),"Bad network download");
            Console.WriteLine("Verified remote vie, "+item.Length+" bytes");
            if (!TesseractReader.Available()) return;
            Check(Array.IndexOf(TesseractReader.Languages(root),item.Code)>=0,"Missing from OCR readers");
            var reader=new TesseractReader(item.Code,root);
            using (var frame=new Bitmap(400,96))
            {
                using (var g=Graphics.FromImage(frame)) g.Clear(Color.White);
                Check(reader.ReadAsync(frame).GetAwaiter().GetResult()=="","Blank OCR result expected");
                if (Array.IndexOf(TesseractReader.Languages(null),item.Code)<0)
                {
                    File.WriteAllBytes(Path.Combine(item.Folder(root),item.FileName),new byte[1]);
                    Reject<InvalidDataException>(()=>reader.ReadAsync(frame).GetAwaiter().GetResult());
                    Check(Array.IndexOf(TesseractReader.Languages(root),item.Code)<0,"Changed model still listed");
                }
            }
        }

        [STAThread]
        private static int Main(string[] args)
        {
            var source=args.Length>0 ? args[0] : Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"tessdata");
            string root=Path.Combine(Path.GetTempPath(),"sn-models-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            try
            {
                Catalog();
                Verify(root,source);
                if (args.Length==2 && args[1]=="--download-vie") Network(Path.Combine(root,"download"));
                Application.EnableVisualStyles();
                Menu("pl");
                Menu("en");
                Console.WriteLine("Model tests passed.");
                return 0;
            }
            finally { Directory.Delete(root,true); }
        }
    }
}
