// SPDX-License-Identifier: GPL-3.0-only
// Build with build.ps1 -Test ResolutionTest. Place the approved tessdata pair
// beside the test executable. No desktop capture, UI or game files are used.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;
using System.Text;
using System.Threading.Tasks;

namespace ScriptNeko.Ocr
{
    internal static class ResolutionTest
    {
        private const string English = "Meet me at the old lighthouse";
        private const string Japanese = "今夜の星空はとても美しい";
        private static readonly Rectangle Reference = new Rectangle(47, 31, 1920, 1080);
        private static readonly Rectangle Dialogue = new Rectangle(300, 810, 1296, 180);
        private static readonly Rectangle Column = new Rectangle(1590, 90, 180, 900);

        // Independent, known game viewport in client coordinates. Never derive
        // where the text goes from the region calculated by the production code.
        private sealed class Layout
        {
            public readonly Rectangle Client, Viewport;
            public readonly bool Fit;
            public Layout(int width, int height, int left = 0, int top = 0, bool fit = true)
            {
                Client = new Rectangle(-width - 72, -43, width, height);
                Viewport = new Rectangle(left, top, width - 2*left, height - 2*top);
                Fit = fit;
            }

            public Rectangle At(Rectangle original)
            {
                return new Rectangle(Viewport.X + original.X * Viewport.Width / Reference.Width,
                    Viewport.Y + original.Y * Viewport.Height / Reference.Height,
                    original.Width * Viewport.Width / Reference.Width,
                    original.Height * Viewport.Height / Reference.Height);
            }
        }

        private static readonly Layout[] Layouts =
        {
            new Layout(1280, 720), new Layout(1920, 1080), new Layout(2560, 1440),
            new Layout(3840, 2160), new Layout(1920, 1200, top: 60),
            new Layout(3440, 1440, left: 440), new Layout(1920, 1200, fit: false)
        };

        private static void Draw(Bitmap frame, Layout layout, Rectangle box, string source, bool vertical)
        {
            int size = 36 * layout.Viewport.Height / Reference.Height;
            using (var g = Graphics.FromImage(frame))
            using (var font = new Font(source == English ? "Segoe UI" : "MS Gothic", size, GraphicsUnit.Pixel))
            {
                g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                g.Clear(Color.Black);
                g.FillRectangle(Brushes.SlateGray, layout.Viewport);
                g.FillRectangle(Brushes.MidnightBlue, box);
                if (vertical)
                {
                    for (int i = 0; i < source.Length; i++)
                        g.DrawString(source[i].ToString(), font, Brushes.White,
                            box.X + size, box.Y + size + i * (size + 2));
                }
                else g.DrawString(source, font, Brushes.White, box.X + size, box.Y + size);
            }
        }

        private static int Run(string language, Func<Bitmap, Task<string>> recognize)
        {
            bool vertical = language == "jpn_vert";
            string source = language == "en-US" ? English : Japanese;
            Rectangle selection = vertical ? Column : Dialogue;
            selection.Offset(Reference.Location);
            var saved = SavedRegion.Capture("Test", Reference, selection);
            int failed = 0;
            foreach (bool resize in new[] { false, true })
            foreach (var layout in Layouts)
            {
                Rectangle mapped = saved.Map(layout.Client, layout.Fit);
                Rectangle crop = mapped;
                crop.Offset(-layout.Client.X, -layout.Client.Y);
                Rectangle expected = layout.At(vertical ? Column : Dialogue);
                if (!layout.Client.Contains(mapped) || crop != expected)
                    throw new Exception(language + " " + layout.Client.Size + " expected " + expected + ", got " + crop);
                using (var frame = new Bitmap(layout.Client.Width, layout.Client.Height, PixelFormat.Format32bppRgb))
                {
                    if (!resize) Draw(frame, layout, expected, source, vertical);
                    else
                    {
                        using (var original=new Bitmap(Reference.Width,Reference.Height,PixelFormat.Format32bppRgb))
                        using (var graphics=Graphics.FromImage(frame))
                        {
                            Draw(original,new Layout(original.Width,original.Height),vertical ? Column : Dialogue,source,vertical);
                            graphics.Clear(Color.Black);
                            graphics.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                            graphics.DrawImage(original,layout.Viewport,0,0,original.Width,original.Height,GraphicsUnit.Pixel);
                        }
                    }
                    using (var image = frame.Clone(crop, frame.PixelFormat))
                    {
                        var stable = new StableLine();
                        string first = recognize(image).GetAwaiter().GetResult();
                        if (stable.Observe(first) != null) throw new Exception("Premature confirmation.");
                        string second = recognize(image).GetAwaiter().GetResult();
                        string confirmed = stable.Observe(second);
                        bool match = first == source && second == source && confirmed == source
                            && Key.Id(confirmed) == Key.Id(source);
                        if (!match) failed++;
                        Console.WriteLine("{0} {1}x{2} {3} crop={4} {5} [{6}] [{7}]",
                            language+(resize ? " scaled" : " rendered"), frame.Width, frame.Height, layout.Fit ? "fit" : "full",
                            crop, match ? "PASS" : "MISS", first, second);
                    }
                }
            }
            return failed;
        }

        [STAThread]
        private static int Main()
        {
            Console.OutputEncoding = new UTF8Encoding(false);
            int failed = 0, runs = 0;
            if (Array.IndexOf(ScreenReader.Languages(), "en-US") >= 0)
            {
                failed += Run("en-US", new ScreenReader("en-US").ReadAsync);
                runs++;
            }
            else Console.WriteLine("SKIP Windows OCR en-US unavailable.");
            string data = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "tessdata");
            if (TesseractReader.VerifiedJapanese(data) && Array.IndexOf(TesseractReader.Languages(), "jpn") >= 0)
            {
                foreach (string model in new[] { "jpn", "jpn_vert" })
                {
                    failed += Run(model, new TesseractReader(model).ReadAsync);
                    runs++;
                }
            }
            else Console.WriteLine("SKIP Tesseract or approved Japanese model pair unavailable.");
            int total=runs*Layouts.Length*2;
            Console.WriteLine("{0}/{1} synthetic cases matched twice.", total-failed,total);
            return failed != 0 ? 1 : runs == 0 ? 77 : 0;
        }
    }
}
