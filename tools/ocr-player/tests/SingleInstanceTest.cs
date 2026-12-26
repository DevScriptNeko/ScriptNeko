// SPDX-License-Identifier: GPL-3.0-only
// Only use unique test events. Never close or activate a running user session.
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class SingleInstanceTest
    {
        private static void Check(bool ok,string detail) { if (!ok) throw new Exception(detail); }

        private static void LaunchAgain(string scope)
        {
            using (var child=Process.Start(new ProcessStartInfo(Application.ExecutablePath,scope) {
                UseShellExecute=false,CreateNoWindow=true }))
            {
                Check(child.WaitForExit(6000) && child.ExitCode==0,"Second process created another form");
            }
        }

        private static void Exercise(string scope)
        {
            int created=0;
            Exception failure=null;
            bool resumed=false;
            SingleInstance.Run(scope,()=>{
                created++;
                var main=new MainForm((h,b,r)=>false);
                main.Shown+=async delegate {
                    try
                    {
                        main.WindowState=FormWindowState.Minimized;
                        Check(main.WindowState==FormWindowState.Minimized,"Could not minimize test form");
                        await System.Threading.Tasks.Task.Run(()=>LaunchAgain(scope));
                        for(int i=0;i<80 && main.WindowState==FormWindowState.Minimized;i++)
                            await System.Threading.Tasks.Task.Delay(40);
                        resumed=main.WindowState==FormWindowState.Normal && main.Visible;
                        Check(resumed && !main.IsDisposed,"Existing window was not restored");
                    }
                    catch (Exception ex) { failure=ex; }
                    finally { main.Close(); }
                };
                return main;
            });
            if (failure!=null) throw failure;
            Check(created==1 && resumed,"Unexpected number of recorder windows");
        }

        [STAThread] public static int Main(string[] args)
        {
            string token="Test."+Guid.NewGuid().ToString("N");
            try
            {
                if (args.Length!=0)
                {
                    Guid id;
                    if (args.Length!=1 || !args[0].StartsWith("Test.",StringComparison.Ordinal) ||
                        !Guid.TryParseExact(args[0].Substring(5),"N",out id)) return 2;
                    SingleInstance.Run(args[0],()=>{throw new Exception("Duplicate startup");});
                    return 0;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                var folder=Path.Combine(Path.GetTempPath(),token);
                var other=Path.Combine(folder,"Other");
                var patch="translation.snocr";
                Directory.CreateDirectory(other);
                try
                {
                    var plain=SingleInstance.Scope(folder);
                    Check(plain==SingleInstance.Scope(other),"Separate copies started independent recorders");
                    File.WriteAllText(Path.Combine(folder,patch),"fixture");
                    File.WriteAllText(Path.Combine(other,patch),"fixture");
                    Check(SingleInstance.Scope(folder)!=plain && SingleInstance.Scope(folder)!=SingleInstance.Scope(other),
                        "Different patch directories must stay independent");
                }
                finally
                {
                    File.Delete(Path.Combine(folder,patch));
                    File.Delete(Path.Combine(other,patch));
                    Directory.Delete(other);
                    Directory.Delete(folder);
                }
                Exercise(token);
                Exercise(token);
                Console.WriteLine("SingleInstanceTest passed: second process, restore, restart, separate player folders.");
                return 0;
            }
            catch(Exception e) { Console.WriteLine(e); return 1; }
        }
    }
}
