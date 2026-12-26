// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Drawing;

namespace ScriptNeko.Ocr
{
    internal static class DialogueTest
    {
        private static void Check(bool valid)
        {
            if (!valid) throw new Exception("Dialogue assertion failed.");
        }
        private static void Fails(Action action)
        {
            try { action(); }
            catch (IOException) { return; }
            catch (InvalidDataException) { return; }
            catch (FormatException) { return; }
            catch (System.Text.DecoderFallbackException) { return; }
            catch (System.Text.EncoderFallbackException) { return; }
            catch (System.Runtime.Serialization.SerializationException) { return; }
            throw new Exception("Invalid input accepted.");
        }

        private static void EditTests(string temp, string original, string[] args)
        {
            string file = Path.Combine(temp, "edited.ocr.json");
            string lookup = Path.Combine(temp, "edited.snocr");
            string invalid = Path.Combine(temp, "invalid.ocr.json");
            string unicode = "  \"Cześć\"\\\r\n今日は\t🤍\n星空\r\n  ";
            try
            {
                string v1 = File.ReadAllText(original, Key.Utf8);
                File.Copy(original, file);
                var editor = new Recording(file, true);
                Check(editor.FilePath == Path.GetFullPath(file) && editor.TranslatedCount == 0);
                Check(editor.IndexOf("   ") == -1 && editor.IndexOf(null) == -1 && editor.IndexOf("Missing") == -1);
                Check(editor.IndexOf("\tGo   right\r") == 2 && editor.SourceAt(2) == "Go right");
                Check(editor.TranslationAt(0) == "" && editor.TranslationAt(2) == "");
                Fails(() => editor.ExportPatch(lookup));
                Check(!File.Exists(lookup));
                editor.SetTranslation(0, unicode);
                editor.SetTranslation(0, unicode);
                Check(editor.TranslatedCount == 1 && editor.TranslationAt(0) == unicode);
                Check(File.ReadAllText(file, Key.Utf8).Contains("\\r\\n今日は\\t"));
                Check(new Recording(file, true).TranslationAt(0) == unicode);
                editor.SetTranslation(0, "\t \r\n\u3000");
                Check(editor.TranslatedCount == 0 && editor.TranslationAt(0) == "");
                Check(File.ReadAllText(file, Key.Utf8) == v1);
                editor.SetTranslation(0, unicode);
                editor.SetTranslation(2, "Idź w prawo");
                Check(editor.TranslatedCount == 2 && !editor.CanUndo);
                Fails(() => editor.SetTranslation(0, "Control\0"));
                Fails(() => editor.SetTranslation(0, "\ud800"));
                Fails(() => editor.SetTranslation(0, "A" + new string('\t', Key.MaxText)));
                Fails(() => editor.SetTranslation(0, "A" + new string('Ą', Key.MaxText/2)));
                Check(editor.TranslationAt(0) == unicode && editor.TranslatedCount == 2);
                var fresh = new Recording(file, true);
                Check(fresh.SourceAt(0) == editor.SourceAt(0) && fresh.SourceAt(2) == "Go right");
                Check(fresh.TranslatedCount == 2 && fresh.TranslationAt(0) == unicode && fresh.TranslationAt(1) == "");
                Check(!fresh.Add("Go right") && fresh.TranslationAt(2) == "Idź w prawo");
                Fails(() => fresh.ExportPatch(file));
                fresh.ExportPatch(lookup);
                var patch = new Patch(lookup);
                Check(patch.Count == 2 && patch.Lookup(editor.SourceAt(0)) == unicode);
                Check(patch.Lookup("Go right") == "Idź w prawo" && patch.Lookup(editor.SourceAt(1)) == null);
                Fails(() => fresh.ExportPatch(lookup));
                string table = File.ReadAllText(lookup, Key.Utf8);
                Check(table == "ScriptNekoOCR/1\n" +
                    Key.Id(editor.SourceAt(0)) + "\t" + Convert.ToBase64String(Key.Utf8.GetBytes(unicode)) + "\n" +
                    Key.Id("Go right") + "\t" + Convert.ToBase64String(Key.Utf8.GetBytes("Idź w prawo")) + "\n");
                if (args.Length == 2 && args[0] == "--edited-fixture")
                {
                    File.Copy(file, Path.Combine(args[1], "edited.ocr.json"));
                    File.Copy(lookup, Path.Combine(args[1], "edited.snocr"));
                }
                File.Delete(lookup);
                string canonical = File.ReadAllText(file, Key.Utf8);
                foreach (string value in new[] {
                    canonical.Replace("Go right", "Go left"),
                    canonical.Replace("\"translation\":\"Idź w prawo\"", "\"translation\":null"),
                    canonical.Replace("\"Idź w prawo\"", "\"\""),
                    canonical.Replace("\"Idź w prawo\"", "\"   \""),
                    canonical.Replace("\"Idź w prawo\"", "\"A\\u0000\""),
                    canonical.Replace("\"Idź w prawo\"", "\"Idź w prawo\",\"extra\":1"),
                    canonical.Replace("\"Idź w prawo\"", "17"),
                    canonical.Replace("\"Idź w prawo\"", "\"Idź w prawo\",\"translation\":\"not mine\""),
                    canonical.Replace("\"translation\"", "\"translation\" "),
                    canonical.Replace("\n", "\r\n")
                })
                {
                    File.WriteAllText(invalid, value, Key.Utf8);
                    Fails(() => new Recording(invalid, true));
                }
                fresh.SetTranslation(2, "Skręć w prawo");
                Fails(() => editor.SetTranslation(2, "W prawo"));
                Fails(() => editor.SetTranslation(1, "Stale addition"));
                Fails(() => editor.SetTranslation(0, ""));
                Fails(() => editor.ExportPatch(lookup));
                Check(!File.Exists(lookup) && editor.TranslatedCount == 2 && editor.TranslationAt(0) == unicode);
                Check(editor.TranslationAt(2) == "Idź w prawo" && editor.TranslationAt(1) == "");
                Check(new Recording(file, true).TranslationAt(2) == "Skręć w prawo");
                Check(fresh.Add("New") && fresh.CanUndo && fresh.IndexOf("New") == 3);
                fresh.SetTranslation(3, "New");
                Check(!fresh.CanUndo && fresh.TranslatedCount == 3);
                fresh.Undo();
                Check(fresh.Count == 4 && fresh.TranslationAt(3) == "New");
                fresh.SetTranslation(3, "");
                Check(fresh.CanUndo);
                fresh.Undo();
                Check(fresh.Count == 3 && fresh.IndexOf("New") == -1 && fresh.TranslatedCount == 2);
                string full = new string('\v', Key.MaxText-1) + "X";
                fresh.SetTranslation(1, full);
                Check(new Recording(file, true).TranslationAt(1) == full);
                fresh.ExportPatch(lookup);
                Check(new Patch(lookup).Lookup(fresh.SourceAt(1)) == full);
                Check(Directory.GetFiles(temp, ".sn-*.tmp").Length == 0);
            }
            finally
            {
                File.Delete(file);
                File.Delete(lookup);
                File.Delete(invalid);
            }
        }
        [STAThread]
        public static void Main(string[] args)
        {
            string jp = "今夜の星空はとても美しい", phrase = "A quote \"猫\" 🤍. C:\\example";
            string id = Key.Id(jp);
            Check(id == "54d29825f85ac15fa750b9ee82fd004a361cce0c26802312377c36f4d23c2c04");
            Check(Key.Id(" \tA\r\n\u0085\u3000part ") == Key.Id("A part"));
            Check(Key.Id("a part") != Key.Id("apart"));
            Check(Key.Id("A") != Key.Id("a"));
            Fails(() => Key.Id("\u0000"));
            Fails(() => Key.Id(new string('Ą',8193)));
            var seen = new StableLine();
            Check(seen.Observe("Half") == null && seen.Observe("Full") == null);
            Check(seen.Observe(" Full ") == "Full" && seen.Observe("") == null && seen.Observe("Full") == null);
            Check(seen.Observe("")==null && !seen.ConfirmedBlank);
            Check(seen.Observe(" \t ")==null && seen.ConfirmedBlank);
            Check(seen.Observe("Full")==null && !seen.ConfirmedBlank);
            string temp = Path.Combine(Path.GetTempPath(), "sn-ocr-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(temp);
            string file = Path.Combine(temp, "chapter.ocr.json"), lookup = Path.Combine(temp,"translation.snocr");
            try
            {
                var recording = new Recording(file,false);
                Check(!recording.CanUndo && recording.Count==0);
                Check(new Recording(file,true).Count == 0);
                Check(recording.Add(jp) && !recording.Add(jp));
                Check(recording.Add(phrase) && !recording.Add("   " + phrase + " "));
                Fails(() => new Recording(file,false));
                var resumed = new Recording(file,true);
                Check(resumed.Count==2 && !resumed.CanUndo && resumed.Last==phrase);
                Check(resumed.Add("Go left"));
                resumed.Undo();
                Check(resumed.Count==2 && resumed.Last==phrase && !resumed.CanUndo);
                Check(resumed.Add("Go right"));
                Fails(() => recording.Add("Stale"));
                Check(recording.Count==2 && new Recording(file,true).Count==3);
                EditTests(temp, file, args);
                string translation="Dziś jest pięknie.\n星空 🤍";
                string row = id+"\t"+Convert.ToBase64String(Key.Utf8.GetBytes(translation))+"\n";
                string header="ScriptNekoOCR/1\n";
                File.WriteAllText(lookup,header+row,Key.Utf8);
                var patch = new Patch(lookup);
                Check(patch.Count==1 && patch.Lookup(jp)==translation && patch.Lookup("Unrelated")==null);
                foreach (string value in new[] {"",header, "ScriptNekoOCR/2\n"+row,header+row+row,header+row.TrimEnd()+"!",header+id+"\tAAAA\n"})
                {
                    File.WriteAllText(lookup,value,Key.Utf8);
                    Fails(() => new Patch(lookup));
                }
                var screen = new Rectangle(-1920,0,1920,1080);
                var region = new Rectangle(-1700,800,1024,180);
                var spot = Subtitle.Placement(region,screen,1150,210);
                Check(!spot.IsEmpty && screen.Contains(spot) && !spot.IntersectsWith(region));
                Check(Subtitle.Placement(screen,screen,1150,50).IsEmpty);
                if (args.Length==2 && args[0]=="--fixture")
                {
                    File.Copy(file,Path.Combine(args[1],"chapter.ocr.json"));
                }
                if (args.Length==2 && args[0]=="--lookup")
                {
                    var fresh = new Patch(args[1]);
                    Check(fresh.Count == 2 && fresh.Lookup(jp)==translation && fresh.Lookup(phrase)==null);
                    Check(fresh.Lookup("Go right")=="Idź w prawo");
                }
            }
            finally
            {
                File.Delete(file);
                File.Delete(lookup);
                Directory.Delete(temp);
            }
            Console.WriteLine("Dialogue tests passed.");
        }
    }
}
