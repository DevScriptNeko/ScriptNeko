// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Text;
namespace ScriptNeko.Ocr
{
    internal static class ScreenKeysTest
    {
        private static void Check(bool ok)
        {
            if (!ok) throw new Exception("Screen key mismatch.");
        }

        public static void Main()
        {
            string root=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N"));
            string file=root+".ocr.json", table=root+".snocr";
            try
            {
                var recording=new Recording(file,false);
                recording.Add("星 \u200Bの\uFEFF 光");
                recording.SetTranslation(0,"Starlight");
                recording.Add("a part");
                recording.SetTranslation(1,"Separate");
                recording.ExportPatch(table);
                var original=new Patch(table);
                Check(original.Count==2 && original.Lookup("星の光")==null);
                File.Delete(table);
                recording.ExportPatch(table,true);
                var published=new Patch(table);
                Check(published.Count==3 && published.Lookup("星の光")=="Starlight");
                Check(published.Lookup("星 の 光")=="Starlight" && published.Lookup("星の光。")==null);
                Check(published.Lookup("a part")=="Separate" && published.Lookup("apart")==null);
                Check(published.Lookup("A part")==null && published.Lookup("a párt")==null);
                string safe=File.ReadAllText(table);
                recording.Add("星の光");
                foreach (string value in new[] {"","Other"})
                {
                    recording.SetTranslation(2,value);
                    try { recording.ExportPatch(table,true); throw new Exception("Accepted ambiguous entry"); }
                    catch (InvalidDataException ex)
                    {
                        Check(ex.Message.Contains("1 and 3") && !ex.Message.Contains("星"));
                    }
                    Check(File.ReadAllText(table)==safe);
                }
                recording.SetTranslation(2,"Starlight");
                File.Delete(table);
                recording.ExportPatch(table,true);
                Check(new Patch(table).Count==3);
                var line=new StringBuilder();
                ScreenReader.AppendLine(line,"星\u200Bの\uFEFF光");
                Check(line.ToString()=="星の光");
                Console.WriteLine("Screen keys passed: legacy, compact, blank, conflict, preservation, Latin.");
            }
            finally { File.Delete(table); File.Delete(file); }
        }
    }
}
