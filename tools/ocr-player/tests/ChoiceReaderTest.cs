// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
namespace ScriptNeko.Ocr
{
    internal static class ChoiceReaderTest
    {
        private static void Check(bool ok)
        {
            if (!ok) throw new Exception("Unexpected reader result.");
        }

        [STAThread]
        public static void Main()
        {
            var box=new Rectangle(Screen.PrimaryScreen.Bounds.Location,new Size(120,50));
            using (var output=new MemoryStream())
            {
                int reads=0, checks=0;
                Func<Rectangle,Task<string>> scan=area=>{
                    ++reads;
                    if (area!=box) throw new Exception();
                    return Task.FromResult("  始める\n  Go  ");
                };
                Check(ChoiceReader.Read(Rectangle.Empty,()=>true,scan,output)==5);
                Check(ChoiceReader.Read(box,()=>false,scan,output)==5 && reads==0);
                Check(ChoiceReader.Read(box,()=>++checks==1,scan,output)==5 && reads==1);
                Check(ChoiceReader.Read(box,()=>true,_=>Task.FromResult(" \t "),output)==3);
                Check(ChoiceReader.Read(box,()=>true,_=>Task.FromResult("\0secret"),output)==5);
                Check(ChoiceReader.Read(box,()=>true,_=>Task.FromResult(new string('a',16385)),output)==5);
                Check(ChoiceReader.Read(box,()=>true,_=>Task.FromException<string>(new IOException()),output)==5);
                checks=0;
                Check(ChoiceReader.Read(box,()=>++checks!=2,async _=>{
                    await Task.Delay(165).ConfigureAwait(false);
                    return "private";
                },output)==5 && output.Length==0);
                Check(ChoiceReader.Read(box,()=>true,scan,output)==0 && reads==2);
                Check(Key.Utf8.GetString(output.ToArray())=="始める Go");
                Console.WriteLine("Choice reader passed: bounds, focus, cancellation of stale results, UTF-8, no partial writes.");
            }
        }
    }
}
