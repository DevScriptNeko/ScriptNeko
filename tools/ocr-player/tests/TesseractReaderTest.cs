// SPDX-License-Identifier: GPL-3.0-only
// Build with TesseractReader.cs and ScreenReader.cs. For Japanese tests place
// the approved tessdata folder alongside this test executable as for the player.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;

namespace ScriptNeko.Ocr
{
    internal static class TesseractReaderTest
    {
        private static void Reject<T>(Action action) where T : Exception
        {
            try { action(); }
            catch (T) { return; }
            throw new Exception("Expected " + typeof(T).Name);
        }

        private static void Read(string code, int size, bool dark)
        {
            bool vertical = code == "jpn_vert";
            bool en = code == "eng";
            const string line = "\u4eca\u591c\u306e\u661f\u7a7a\u306f\u3068\u3066\u3082\u7f8e\u3057\u3044";
            string expected = en ? "Meet me at the old lighthouse" : line;
            using (var picture = new Bitmap(vertical ? 122 : 850, vertical ? 850 : 191, PixelFormat.Format32bppRgb))
            using (var font = new Font(en ? "Segoe UI" : "MS Gothic", size, GraphicsUnit.Pixel))
            {
                using (var g = Graphics.FromImage(picture))
                {
                    g.Clear(dark ? Color.MidnightBlue : Color.White);
                    g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                    Brush ink = dark ? Brushes.White : Brushes.Black;
                    if (vertical)
                    {
                        for (int i = 0; i < line.Length; ++i)
                            g.DrawString(line[i].ToString(), font, ink, 18, 24 + i * (size + 2));
                    }
                    else if (en)
                    {
                        g.DrawString("Meet me at the", font, ink, 25, 30);
                        g.DrawString("old lighthouse", font, ink, 25, 90);
                    }
                    else g.DrawString(line, font, ink, 10, 20);
                }
                string read = new TesseractReader(code).ReadAsync(picture).GetAwaiter().GetResult();
                if (read != expected)
                    throw new Exception(code + " " + size + "px dark=" + dark + ", got [" + read + "]");
            }
        }

        [STAThread]
        private static int Main()
        {
            foreach (string invalid in new[] { null, "", "osd", "eng+osd", "-l eng", "..\\eng", "eng\" -c" })
                Reject<InvalidOperationException>(delegate { new TesseractReader(invalid); });
            string[] installed = TesseractReader.Languages();
            Console.WriteLine("Installed Tesseract models: " + String.Join(", ", installed));
            if (Array.IndexOf(installed, "eng") < 0)
            {
                Console.WriteLine("English model unavailable, skipping image tests.");
                return 77;
            }
            var reader = new TesseractReader("eng");
            Reject<ArgumentNullException>(delegate { reader.ReadAsync(null).GetAwaiter().GetResult(); });
            Reject<ArgumentOutOfRangeException>(delegate { reader.CaptureAsync(Rectangle.Empty).GetAwaiter().GetResult(); });
            Reject<ArgumentOutOfRangeException>(delegate
            {
                reader.CaptureAsync(new Rectangle(Int32.MaxValue, 0, 40, 100)).GetAwaiter().GetResult();
            });
            using (var picture = new Bitmap(739, 191))
            {
                using (var surface = Graphics.FromImage(picture)) surface.Clear(Color.White);
                if (reader.ReadAsync(picture).GetAwaiter().GetResult() != "")
                    throw new Exception("Expected a blank OCR result.");
            }
            var watch = Stopwatch.StartNew();
            int count = 0;
            string models = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "tessdata");
            bool portable = TesseractReader.VerifiedJapanese(models);
            Console.WriteLine("Verified Japanese pair: " + portable);
            foreach (string code in new[] { "eng", "jpn", "jpn_vert" })
            {
                if (Array.IndexOf(installed, code) < 0)
                {
                    if (portable) throw new Exception("Verified model was not detected.");
                    Console.WriteLine("Skipping absent model " + code);
                    continue;
                }
                foreach (int size in new[] { 24, 36, 48 })
                    foreach (bool dark in new[] { false, true })
                    {
                        Read(code, size, dark);
                        ++count;
                    }
            }
            Console.WriteLine("Tesseract tests passed, {0} text panels in {1} ms.", count, watch.ElapsedMilliseconds);
            return 0;
        }
    }
}
