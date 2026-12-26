// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // One explicit, local selection. The parent owns the recording and receives
    // only UTF-8 on the inherited pipe. Never accept screen coordinates on argv.
    internal static class ChoiceReader
    {
        private const int Cancelled=2, Empty=3, Missing=4, Unavailable=5;

        private static string[] WindowsLanguages()
        {
            try { return ScreenReader.Languages(); }
            catch (Exception) { return new string[0]; }
        }

        private static void AddLanguages(StringBuilder list,string engine,string[] codes)
        {
            foreach (var code in codes)
            {
                if (code.Length==0 || code.Length>64 || code.IndexOfAny(new[] {'\t','\n','\r'})>=0) continue;
                list.Append(engine).Append('\t').Append(code).Append('\n');
                if (list.Length>32768) throw new InvalidDataException();
            }
        }

        internal static int Run(string[] args)
        {
            try
            {
                using (var output=Console.OpenStandardOutput())
                {
                    if (args.Length==1 && args[0]=="--list-readers")
                    {
                        var list=new StringBuilder();
                        AddLanguages(list,"windows",WindowsLanguages());
                        AddLanguages(list,"tesseract",TesseractReader.Languages());
                        var data=Key.Utf8.GetBytes(list.ToString());
                        output.Write(data,0,data.Length);
                        return 0;
                    }
                    if ((args.Length!=3 && args.Length!=4) ||
                        (args[0]!="--read-choice" && args[0]!="--stream-ocr" && args[0]!="--stream-saved")) return Unavailable;
                    int mode=0;
                    if (args.Length==4 && (args[1]!="tesseract" || (args[2]!="jpn" && args[2]!="jpn_vert")
                        || args[3].Length!=1 || !Int32.TryParse(args[3],out mode) || mode<0 || mode>5)) return Unavailable;
                    bool streaming=args[0]!="--read-choice";
                    if (streaming && !LiveReader.PrivatePipes()) return Unavailable;
                    SavedRegion saved=null;
                    if (args[0]=="--stream-saved")
                    {
                        saved=LiveReader.SelectGame();
                        if (saved==null) return Cancelled;
                        if (saved.Game!=null)
                        {
                            args[1]=saved.Game.Engine==0 ? "windows" : "tesseract";
                            args[2]=saved.Game.Language;
                            mode=(int)saved.Game.Japanese;
                        }
                    }
                    Func<Rectangle,Task<string>> scan;
                    try
                    {
                        if (args[1]=="windows" && Array.IndexOf(WindowsLanguages(),args[2])>=0)
                            scan=new ScreenReader(args[2]).CaptureAsync;
                        else if (args[1]=="tesseract" && Array.IndexOf(TesseractReader.Languages(),args[2])>=0)
                            scan=new TesseractReader(args[2],(JapaneseMode)mode).CaptureAsync;
                        else return Missing;
                    }
                    catch (Exception) { return Missing; }

                    using (var picker=saved==null ? new Picker() : Picker.ForWindow())
                    {
                        if (saved==null)
                        {
                            if (streaming) picker.StreamInstructions();
                            else picker.ChoiceInstructions();
                        }
                        if (picker.ShowDialog()!=DialogResult.OK) return Cancelled;
                        picker.Hide();
                        Rectangle box=picker.RegionChosen;
                        if (saved==null && !Desktop.ValidArea(box)) return Unavailable;
                        IntPtr h=Desktop.At(box);
                        if (h==IntPtr.Zero || h==picker.Handle ||
                            (Desktop.OwnerId(h)>>32)==(Desktop.OwnerId(picker.Handle)>>32)) return Unavailable;
                        var window=new WindowArea(h);
                        if (!window.Client.Contains(box)) return Unavailable;
                        // Never activate another application's window or retarget
                        // the capture while waiting for the picker to disappear.
                        Func<bool> active=()=>window.Unchanged() && Desktop.Active(h,window.Bounds,box);
                        if (streaming)
                        {
                            using (var claim=SingleInstance.Claim(h))
                            {
                                if (claim==null) return Unavailable;
                                return LiveReader.Stream(window,box,saved,args[1],args[2],(JapaneseMode)mode,scan,output);
                            }
                        }
                        for (int i=0;i<25 && !active();i++) Thread.Sleep(35);
                        return Read(box,active,scan,output);
                    }
                }
            }
            catch (Exception) { return Unavailable; }
        }

        internal static int Read(Rectangle box, Func<bool> active, Func<Rectangle,Task<string>> scan, Stream output)
        {
            try
            {
                if (!Desktop.ValidArea(box) || !active()) return Unavailable;
                var task=scan(box);
                // Monitor focus during recognition as well as before and after it.
                bool stale=false;
                while (!task.Wait(50)) if (!active()) stale=true;
                string result=Key.Clean(task.GetAwaiter().GetResult());
                if (stale || !active()) return Unavailable;
                if (result.Length==0) return Empty;
                byte[] raw=Key.Utf8.GetBytes(result);
                output.Write(raw,0,raw.Length);
                return 0;
            }
            catch (Exception) { return Unavailable; }
        }
    }

    internal sealed partial class Picker
    {
        internal void ChoiceInstructions()
        {
            instruction="Select one choice in the game. It will be saved in Luna. Esc cancels.";
            AccessibleName=instruction;
        }
    }
}
