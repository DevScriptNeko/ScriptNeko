// SPDX-License-Identifier: GPL-3.0-only
// Compile with ScreenReader.cs and the same framework references as the player.
// Uses only synthetic bitmaps. Invalid screen requests must fail before CopyFromScreen.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Text;

namespace ScriptNeko.Ocr
{
    internal static class ScreenReaderTest
    {
        private static void Equal(string expected, string actual)
        {
            if (actual != expected)
                throw new Exception("Expected [" + expected + "], got [" + actual + "]");
        }

        private static void Reject<T>(Action action) where T : Exception
        {
            try { action(); }
            catch (T) { return; }
            throw new Exception("Expected " + typeof(T).Name);
        }

        [STAThread]
        private static int Main()
        {
            StringBuilder output = new StringBuilder();
            ScreenReader.AppendLine(output, "  A new\t\tstory ");
            ScreenReader.AppendLine(output, " ");
            ScreenReader.AppendLine(output, " begins. ");
            Equal("A new story begins.", output.ToString());
            output.Clear();
            ScreenReader.AppendLine(output, "\u4eca \u591c \u306e \u661f ");
            ScreenReader.AppendLine(output, "\u7a7a \u306f\u3001");
            ScreenReader.AppendLine(output, "A new story\u3002 ");
            Equal("\u4eca\u591c\u306e\u661f\u7a7a\u306f\u3001A new story\u3002", output.ToString());
            Reject<InvalidOperationException>(delegate { new ScreenReader("not-a-language"); });
            string[] installed = ScreenReader.Languages();
            Console.WriteLine("Installed OCR languages: " + String.Join(", ", installed));
            string en = Array.Find(installed, x => x.StartsWith("en-", StringComparison.OrdinalIgnoreCase));
            if (en == null) { Console.WriteLine("English OCR unavailable, skipping image tests."); return 77; }
            var reader = new ScreenReader(en);
            Reject<ArgumentNullException>(delegate { reader.ReadAsync(null).GetAwaiter().GetResult(); });
            Reject<ArgumentOutOfRangeException>(delegate { reader.CaptureAsync(Rectangle.Empty).GetAwaiter().GetResult(); });
            Reject<ArgumentOutOfRangeException>(delegate
            {
                reader.CaptureAsync(new Rectangle(Int32.MaxValue, 0, 40, 100)).GetAwaiter().GetResult();
            });
            Reject<ArgumentOutOfRangeException>(delegate
            {
                reader.CaptureAsync(new Rectangle(0, 0, Int32.MaxValue, 100)).GetAwaiter().GetResult();
            });
            Reject<ArgumentOutOfRangeException>(delegate
            {
                reader.CaptureAsync(new Rectangle(0, 0, 5000, 3000)).GetAwaiter().GetResult();
            });
            foreach (bool dark in new[] { false, true })
            using (var picture = new Bitmap(739, 191, dark ? PixelFormat.Format32bppRgb : PixelFormat.Format24bppRgb))
            using (var font = new Font("Segoe UI", 40, FontStyle.Regular, GraphicsUnit.Pixel))
            {
                using (var g = Graphics.FromImage(picture))
                    g.Clear(dark ? Color.MidnightBlue : Color.White);
                Equal("", reader.ReadAsync(picture).GetAwaiter().GetResult());
                using (var g = Graphics.FromImage(picture))
                {
                    g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                    Brush ink = dark ? Brushes.White : Brushes.Black;
                    g.DrawString("Meet me at the", font, ink, 25, 30);
                    g.DrawString("old lighthouse", font, ink, 25, 90);
                }
                for (int i = 0; i < 3; ++i)
                    Equal("Meet me at the old lighthouse", reader.ReadAsync(picture).GetAwaiter().GetResult());
            }
            Console.WriteLine("ScreenReader tests passed.");
            return 0;
        }
    }
}
