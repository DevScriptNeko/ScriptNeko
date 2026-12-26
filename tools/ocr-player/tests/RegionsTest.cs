// SPDX-License-Identifier: GPL-3.0-only
// Only synthetic rectangles and a private, per-run temporary folder.
using System;
using System.Drawing;
using System.IO;
using System.Text;

namespace ScriptNeko.Ocr
{
    internal static class RegionsTest
    {
        private static int assertions;

        private static void Check(bool value, string description)
        {
            if (!value) throw new Exception(description);
            ++assertions;
        }

        private static void Reject(Action action)
        {
            try { action(); }
            catch (InvalidDataException) { ++assertions; return; }
            catch (IOException) { ++assertions; return; }
            throw new Exception("Invalid operation succeeded.");
        }

        private static SavedRegion Example(string name)
        {
            return SavedRegion.Capture(name, new Rectangle(-3267,-2153,1600,900),
                new Rectangle(-3067,-1453,1200,150));
        }

        private static void Geometry()
        {
            var preset = Example("会話");
            Check(preset.Name == "会話" && preset.ToString() == preset.Name, "Name changed");
            Check(preset.Width == 1600 && preset.Height == 900 && preset.Box == new Rectangle(200,700,1200,150),
                  "Client-relative rectangle");
            Check(preset.Map(new Rectangle(-3267,-2153,1600,900), true) == new Rectangle(-3067,-1453,1200,150),
                  "Round trip on monitor above and to left");
            var scaled = new Rectangle(-2048,25,1920,1080);
            Check(!preset.DifferentAspect(scaled), "Same aspect");
            Check(preset.Map(scaled, false) == new Rectangle(-1808,865,1440,180), "120 percent");
            Check(preset.Map(scaled, true) == preset.Map(scaled, false), "No bars at same aspect");
            Check(preset.Map(new Rectangle(0,0,2400,1350), true) == new Rectangle(300,1050,1800,225),
                  "150 percent");
            Check(preset.Map(new Rectangle(503,-880,4800,2700), false) == new Rectangle(1103,1220,3600,450),
                  "300 percent");
            var taller = new Rectangle(80,-120,1600,1200);
            Check(preset.DifferentAspect(taller), "Letterbox aspect change");
            Check(preset.Map(taller, true) == new Rectangle(280,730,1200,150), "Top and bottom bars");
            Check(preset.Map(taller, false) == new Rectangle(280,813,1200,200), "Stretch tall");
            var wider = new Rectangle(-2280,10,2200,900);
            Check(preset.Map(wider, true) == new Rectangle(-1780,710,1200,150), "Side bars");
            Check(preset.Map(wider, false) == new Rectangle(-2005,710,1650,150), "Stretch wide");
            var source = new Rectangle(0,0,800,600);
            var right = SavedRegion.Capture("right",source,new Rectangle(399,0,401,600));
            var left = SavedRegion.Capture("left",source,new Rectangle(0,0,399,600));
            var odd = new Rectangle(-7,-17,1365,767);
            Check(left.Map(odd,false).Right == right.Map(odd,false).Left && right.Map(odd,false).Right == odd.Right,
                  "Edges must stay adjacent");
            Check(left.Map(odd,true).Right == right.Map(odd,true).Left && right.Map(odd,true).Bottom == odd.Bottom,
                  "Centered edges must stay adjacent");
            Check(preset.Map(scaled,true) == new Rectangle(-1808,865,1440,180), "Mapping must not compound");
            Check(preset.Map(new Rectangle(int.MinValue,-20,1600,900),false).X == int.MinValue + 200, "Negative X");
            var minimum = new Rectangle(770,588,30,12);
            Check(SavedRegion.Capture("min",source,minimum).Map(source,true) == minimum, "Minimum selection");
            var maximum = new Rectangle(-2048,0,3000,3000);
            Check(SavedRegion.Capture("max",maximum,maximum).Map(maximum,false) == maximum, "Maximum area");
            var oversized = new Rectangle(0,0,10001,12);
            Reject(() => SavedRegion.Capture("wide",oversized,oversized));
            Reject(() => SavedRegion.Capture("narrow",new Rectangle(0,0,30,10001),new Rectangle(0,0,30,10001)));
            Reject(() => SavedRegion.Capture("bad",new Rectangle(int.MaxValue-5,0,100,100),maximum));
            Reject(() => SavedRegion.Capture("bad",source,new Rectangle(0,0,29,100)));
            Reject(() => SavedRegion.Capture("bad",source,new Rectangle(0,0,100,11)));
            Reject(() => SavedRegion.Capture("bad",source,new Rectangle(-1,0,100,100)));
            Reject(() => SavedRegion.Capture("bad",source,new Rectangle(0,501,100,100)));
            Reject(() => SavedRegion.Capture("bad",source,new Rectangle(int.MaxValue,0,60,30)));
            Reject(() => SavedRegion.Capture("bad",new Rectangle(0,0,4000,3000),new Rectangle(0,0,4000,3000)));
            Reject(() => preset.Map(Rectangle.Empty,true));
            Reject(() => preset.Map(new Rectangle(0,0,32,12),true));
            Reject(() => preset.Map(new Rectangle(0,0,20480,12000),false));
            Reject(() => preset.Map(new Rectangle(int.MaxValue,0,800,600),false));
            Reject(() => preset.DifferentAspect(Rectangle.Empty));
            Console.WriteLine("Client offsets, scaling, aspect fit, edge rounding and invalid bounds passed.");
        }

        private static void Storage(string folder)
        {
            var store = new RegionStore(folder);
            Check(store.List().Length == 0 && !Directory.Exists(folder), "Reads should not create folders");
            foreach (string value in new[] { null, "", "   ", "a\nb", "a\0b", "\u0085", "\u2028", "\ud800", new string('A',61) })
            {
                Check(!RegionStore.ValidName(value), "Bad name accepted");
                Reject(() => Example(value));
            }
            Check(RegionStore.ValidName(new string('語',60)) && RegionStore.ValidName("会話💬"), "Allowed names");
            store.Save(Example("会話💬"));
            store.Save(Example("Main"));
            store.Save(Example("../route: 1"));
            string path = Path.Combine(folder,"regions-v1.json");
            var json = File.ReadAllText(path);
            Check(!json.Contains("-3267") && !json.Contains("-2153") &&
                  !json.Contains("-3067") && !json.Contains("-1453"), "Absolute coordinates persisted");
            Check(Directory.GetFiles(folder).Length == 1 && Directory.GetDirectories(folder).Length == 0,
                  "Names must not become paths");
            var client = new Rectangle(1,2,800,600);
            var selection = new Rectangle(43,75,231,123);
            var second = new RegionStore(folder);
            second.Save(SavedRegion.Capture("MAIN",client,selection));
            var entries = store.List();
            Check(entries.Length == 3 && Array.Find(entries, e => e.Name == "MAIN").Map(client,false) == selection,
                  "Case-insensitive replacement or reload failed");
            Check(Array.Find(entries, e => e.Name == "会話💬") != null, "Unicode lost");
            store.Delete("mAiN");
            store.Delete("missing");
            Check(second.List().Length == 2, "Deletion");
            string lockFile = path + ".lock";
            using (new FileStream(lockFile,FileMode.CreateNew,FileAccess.Write,FileShare.None,1,FileOptions.DeleteOnClose))
            {
                Reject(() => second.Save(Example("concurrent")));
                Reject(() => second.Delete("会話💬"));
                Check(store.List().Length == 2, "Concurrent access damaged data");
            }
            using (new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read))
                Reject(() => store.Save(Example("blocked")));
            Check(store.List().Length == 2 && Directory.GetFiles(folder).Length == 1, "Failed write left changes");
            store.Delete("../route: 1");
            store.Delete("会話💬");
            Check(store.List().Length == 0, "Empty file reload");
            for (int i=0; i<128; ++i) store.Save(Example(i.ToString("D3") + new string('文',57)));
            Check(store.List().Length == 128, "Limit should include 128 entries");
            Reject(() => store.Save(Example("overflow")));
            store.Save(Example("001"+new string('文',57)));
            Check(store.List().Length == 128, "Existing entry update at the limit");
            store.Delete("001"+new string('文',57));
            store.Save(Example("ok"));
            Check(store.List().Length == 128, "Add after delete");
            Console.WriteLine("UTF-8, bounds, case-insensitive update, writer exclusion and 128-entry limit passed.");

            File.Delete(path);
            store.Save(Example("Title"));
            string valid = File.ReadAllText(path);
            string item = valid.Substring(1,valid.Length-2);
            foreach (string invalid in new[] {
                "", "!", "{}", "null", "[null]", "[{}]", "[]garbage",
                valid.Substring(0,valid.Length - 1), valid.Replace("\"left\":200","\"left\":-1"),
                valid.Replace("\"left\":200","\"left\":2147483648"),
                valid.Replace("\"left\":200","\"left\":2147483647"),
                valid.Replace("\"left\":200","\"left\":\"200\""),
                valid.Replace("\"left\":200","\"left\":200,\"left\":200"),
                valid.Replace("\"left\":200","\"left\":null"),
                valid.Replace("\"width\":1600","\"width\":1"),
                valid.Replace("\"Title\"","\"A\\nB\""),
                valid.Replace("\"Title\"","\"Title\",\"unexpected\":\"private\""),
                "[" + item + "," + item.Replace("Title","title") + "]", new string('x',100000)
            })
            {
                Check(invalid!=valid, "Test input mutation failed");
                File.WriteAllText(path,invalid,new UTF8Encoding(false));
                Reject(() => store.List());
                Reject(() => store.Save(Example("overwrite")));
                Reject(() => store.Delete("Title"));
                Check(File.ReadAllText(path) == invalid && Directory.GetFiles(folder).Length == 1,
                      "Corrupt file modified or temporary left behind");
            }
            var badUtf8 = Encoding.UTF8.GetBytes(valid);
            badUtf8[valid.IndexOf("Title",StringComparison.Ordinal)] = 0xff;
            File.WriteAllBytes(path,badUtf8);
            Reject(() => store.Save(Example("bad UTF-8")));
            Check(Key.Digest(File.ReadAllBytes(path)) == Key.Digest(badUtf8),"Invalid UTF-8 was rewritten");
            Console.WriteLine("Malformed, truncated, oversized, duplicate and out-of-bounds inputs preserved.");
        }

        private static void Main()
        {
            Geometry();
            string temp = Path.Combine(Path.GetTempPath(), "sn-region-" + Guid.NewGuid().ToString("N"));
            try
            {
                Storage(temp);
                Console.WriteLine("RegionsTest passed, {0} checks.", assertions);
            }
            finally
            {
                if (Directory.Exists(temp))
                {
                    File.Delete(Path.Combine(temp, "regions-v1.json"));
                    Directory.Delete(temp);
                }
            }
        }
    }
}
