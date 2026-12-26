// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class SetupPanelTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private static void Check(bool state,string why)
        {
            if (!state) throw new Exception(why);
        }

        private static void Preview(ModelPanel panel,string ui)
        {
            GC.KeepAlive(panel.Handle);
            panel.PerformLayout();
            using (var image=new Bitmap(panel.ClientSize.Width,panel.ClientSize.Height))
            {
                using (var g=Graphics.FromImage(image)) g.Clear(panel.BackColor);
                foreach (Control c in panel.Controls)
                {
                    GC.KeepAlive(c.Handle);
                    Check(panel.ClientRectangle.Contains(c.Bounds),"Outside panel "+c.Text);
                    foreach (Control other in panel.Controls)
                        Check(other==c || !c.Bounds.IntersectsWith(other.Bounds),"Overlap "+other.Text+" "+c.Text);
                    var size=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-8,int.MaxValue),
                        TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix);
                    Check(size.Height<=c.Height,"Clipped "+c.Text);
                    c.DrawToBitmap(image,c.Bounds);
                }
                if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                    image.Save(Path.Combine(Path.GetTempPath(),"setup-"+ui+".png"),System.Drawing.Imaging.ImageFormat.Png);
            }
        }

        private static void Run(string ui)
        {
            Thread.CurrentThread.CurrentUICulture=CultureInfo.GetCultureInfo(ui);
            var shell=typeof(MainForm).GetConstructor(Hidden,null,new[]{typeof(string[])},null);
            using (var owner=(MainForm)shell.Invoke(new object[]{new string[0]}))
            using (var panel=(ModelPanel)typeof(MainForm).GetMethod("BuildLanguageHelp",Hidden).Invoke(owner,new object[]{false}))
            {
                Check(!owner.Visible && !owner.IsHandleCreated && !panel.Visible,"Unexpected recorder");
                Check(!panel.HasPicker && panel.Transfer==null && panel.Requested==null,"Unexpected automatic operation");
                var status=(Label)panel.Controls["setupStatus"];
                var get=(Button)panel.Controls["getEngine"];
                var file=(Button)panel.Controls["engineFile"];
                var caption=file.Text;
                Check(get.Enabled && file.Enabled && panel.Controls["tesseractHelp"]!=null,"Missing setup option");
                Preview(panel,ui);
                foreach (string scenario in new[]{"invalid","timeout","cancel","decline","denied","missing","success","installed"})
                {
                    panel.DialogResult=DialogResult.None;
                    int tries=0,confirmations=0,launches=0;
                    bool available=scenario=="installed";
                    string path=scenario=="invalid" || scenario=="success" ? "mock.exe" : null;
                    owner.InstallReaderCore(panel,status,file,path,(local,token)=>{
                        tries++;
                        Check(!get.Enabled && file.Enabled && file.Text!=caption && local==path,"Bad transfer state");
                        if (scenario=="invalid") throw new InvalidDataException();
                        if (scenario=="timeout") throw new TimeoutException();
                        if (scenario=="cancel") panel.Transfer.Cancel();
                        return Task.FromResult<TesseractSetup>(null);
                    },form=>{
                        confirmations++;
                        Check(form==panel && panel.Transfer!=null,"Wrong confirmation owner");
                        return scenario!="decline";
                    },setup=>{
                        launches++;
                        Check(panel.Installing && !file.Enabled && !get.Enabled,"Parallel setup allowed");
                        if (scenario=="denied") throw new System.ComponentModel.Win32Exception(1223);
                        available=scenario=="success";
                        return Task.CompletedTask;
                    },()=>available).GetAwaiter().GetResult();
                    bool verified=scenario=="decline" || scenario=="denied" || scenario=="missing" || scenario=="success";
                    Check(tries==(scenario=="installed"?0:1),"Redundant transfer");
                    Check(confirmations==(verified?1:0) && launches==(verified && scenario!="decline"?1:0),"Unexpected launch "+scenario);
                    Check(available==(panel.DialogResult==DialogResult.Retry),"Refresh "+scenario);
                    Check(!panel.Installing && panel.Transfer==null && get.Enabled && file.Enabled && file.Text==caption,"Controls left locked");
                    Check(!String.IsNullOrWhiteSpace(status.Text) && panel.Requested==null,"Bad status or model download");
                }
            }
        }

        [STAThread]
        public static void Main()
        {
            Application.EnableVisualStyles();
            Run("en-US");
            Run("pl-PL");
            Console.WriteLine("Setup UI OK (English and Polish, simulated installation)");
        }
    }
}
