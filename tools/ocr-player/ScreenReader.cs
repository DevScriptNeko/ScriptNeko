// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.WindowsRuntime;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;

namespace ScriptNeko.Ocr
{
    // This class never opens a game process. Its only source is the visible, selected rectangle.
    internal sealed class ScreenReader
    {
        private readonly OcrEngine engine;
        private int busy;

        public static string[] Languages()
        {
            var available = OcrEngine.AvailableRecognizerLanguages;
            string[] tags = new string[available.Count];
            for (int i = 0; i < tags.Length; ++i)
                tags[i] = available[i].LanguageTag;
            return tags;
        }

        public ScreenReader(string languageTag)
        {
            foreach (var language in OcrEngine.AvailableRecognizerLanguages)
            {
                if (!String.Equals(language.LanguageTag, languageTag, StringComparison.OrdinalIgnoreCase))
                    continue;
                engine = OcrEngine.TryCreateFromLanguage(language);
                if (engine != null) return;
                break;
            }
            throw new InvalidOperationException("Install the selected OCR language in Windows Settings or choose an installed language.");
        }

        internal static void CheckSize(int width, int height)
        {
            if (width <= 0 || height <= 0 || width > 10000 || height > 10000 ||
                (long)width * height > 9000000)
                throw new ArgumentOutOfRangeException("size", "Select a smaller area around the dialogue.");
        }

        // The player sets per-monitor DPI awareness before creating any windows.
        // Capture immediately. A queued capture could run after a pause or a region change.
        public async Task<string> CaptureAsync(Rectangle physicalRegion)
        {
            Enter();
            try
            {
                using (var frame = Capture(physicalRegion))
                    return await RecognizeAsync(frame).ConfigureAwait(false);
            }
            finally { Interlocked.Exchange(ref busy, 0); }
        }

        internal static Bitmap Capture(Rectangle area)
        {
            CheckSize(area.Width, area.Height);
            Rectangle bounds = Screen.FromPoint(area.Location).Bounds;
            if (area.Left < bounds.Left || area.Top < bounds.Top ||
                (long)area.Left + area.Width > bounds.Right ||
                (long)area.Top + area.Height > bounds.Bottom)
                throw new ArgumentOutOfRangeException("physicalRegion", "Select an area within one display.");
            var frame = new Bitmap(area.Width, area.Height, PixelFormat.Format32bppRgb);
            try
            {
                using (var canvas = Graphics.FromImage(frame))
                    canvas.CopyFromScreen(area.Location, Point.Empty, area.Size, CopyPixelOperation.SourceCopy);
                return frame;
            }
            catch
            {
                frame.Dispose();
                throw;
            }
        }

        public async Task<string> ReadAsync(Bitmap bitmap)
        {
            if (bitmap == null) throw new ArgumentNullException("bitmap");
            Enter();
            try
            {
                CheckSize(bitmap.Width, bitmap.Height);
                return await RecognizeAsync(bitmap).ConfigureAwait(false);
            }
            finally { Interlocked.Exchange(ref busy, 0); }
        }

        private void Enter()
        {
            if (Interlocked.CompareExchange(ref busy, 1, 0) != 0)
                throw new InvalidOperationException("An OCR read is already in progress.");
        }

        private async Task<string> RecognizeAsync(Bitmap frame)
        {
            if (frame.Width > OcrEngine.MaxImageDimension || frame.Height > OcrEngine.MaxImageDimension)
                throw new ArgumentOutOfRangeException("frame", "Select a smaller area around the dialogue.");
            using (var bitmap = ForRecognition(frame))
            {
                var result = await engine.RecognizeAsync(bitmap).AsTask().ConfigureAwait(false);
                var line = new StringBuilder();
                foreach (var part in result.Lines)
                    AppendLine(line, part.Text);
                return line.ToString();
            }
        }

        // Gray8 avoids the undefined alpha channel of GDI screen copies. Normalize dark
        // dialogue boxes to dark-on-light while preserving the original anti-aliasing.
        private static SoftwareBitmap ForRecognition(Bitmap frame)
        {
            int width = frame.Width, height = frame.Height;
            byte[] gray = new byte[width * height];
            byte[] row = new byte[width * 4];
            long total = 0;
            var data = frame.LockBits(new Rectangle(0, 0, width, height),
                ImageLockMode.ReadOnly, PixelFormat.Format32bppRgb);
            try
            {
                int offset = 0;
                for (int y = 0; y < height; ++y)
                {
                    Marshal.Copy(IntPtr.Add(data.Scan0, y * data.Stride), row, 0, row.Length);
                    for (int x = 0; x < row.Length; x += 4)
                    {
                        byte luma = (byte)((29 * row[x] + 150 * row[x + 1] + 77 * row[x + 2]) >> 8);
                        gray[offset++] = luma;
                        total += luma;
                    }
                }
            }
            finally { frame.UnlockBits(data); }
            if (total < 128L * gray.Length)
                for (int i = 0; i < gray.Length; ++i) gray[i] = (byte)(255 - gray[i]);
            return SoftwareBitmap.CreateCopyFromBuffer(gray.AsBuffer(), BitmapPixelFormat.Gray8,
                width, height, BitmapAlphaMode.Ignore);
        }

        // Some recognizers insert spaces between Japanese glyphs. Collapse these and
        // wrapped line breaks, retaining spaces between adjacent Latin words.
        internal static void AppendLine(StringBuilder output, string text)
        {
            bool separator = output.Length != 0;
            foreach (char c in text)
            {
                if (Char.IsWhiteSpace(c) || c=='\u200B' || c=='\uFEFF') { separator = true; continue; }
                if (separator && output.Length > 0 && !Compact(c) && !Compact(output[output.Length - 1]))
                    output.Append(' ');
                output.Append(c);
                separator = false;
            }
        }

        private static bool Compact(char c)
        {
            return (c >= '\u3000' && c <= '\u30ff') || (c >= '\u3400' && c <= '\u9fff') ||
                (c >= '\uf900' && c <= '\ufaff') || (c >= '\uff01' && c <= '\uff9f');
        }
    }
}
