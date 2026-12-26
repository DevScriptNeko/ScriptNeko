// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace ScriptNeko.Ocr
{
    // Optional, independently installed engine. No executable, data directory or
    // command-line options are accepted from a patch, the working directory or PATH.
    internal sealed class TesseractReader
    {
        private static readonly string ProgramFiles = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        private static readonly string Install = Path.Combine(ProgramFiles, "Tesseract-OCR");
        private static readonly string Exe = Path.Combine(Install, "tesseract.exe");
        private static readonly string Models = Path.Combine(Install, "tessdata");
        private static readonly string Japanese = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "tessdata");
        // tesseract-ocr/tessdata_fast 87416418657359cb625c412a48b6e1d6d41c29bd, Apache-2.0
        private const string Horizontal = "1F5DE9236D2E85F5FDF4B3C500F2D4926F8D9449F28F5394472D9E8D83B91B4D";
        private const string Vertical = "BF1E2640954691797E2DC14F38533E601B59EE37958698AE0F0B81DC6F09C71B";
        private readonly string model;
        private readonly JapaneseMode mode;
        private readonly string data;
        private readonly ModelStore additional;
        private readonly string storage;
        private int busy;

        private static bool Plain(string path)
        {
            return (File.GetAttributes(path) & FileAttributes.ReparsePoint) == 0;
        }

        private static bool Pinned(FileStream file, string sha256)
        {
            if (file.Length == 0 || file.Length > 8000000) return false;
            using (var hash = SHA256.Create())
                return BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "") == sha256;
        }

        private static bool ApprovedFolder(string folder)
        {
            if (!Directory.Exists(folder) || !Plain(folder)) return false;
            foreach (string path in Directory.EnumerateFileSystemEntries(folder))
            {
                if (!Plain(path) || !File.Exists(path)) return false;
                switch (Path.GetFileName(path))
                {
                    case "jpn.traineddata": case "jpn_vert.traineddata":
                    case "LICENSE": case "NOTICE": case "README.md": case "SHA256SUMS.txt":
                        break;
                    default: return false;
                }
            }
            return true;
        }

        internal static bool VerifiedJapanese(string folder)
        {
            try
            {
                if (!ApprovedFolder(folder)) return false;
                using (var horizontal = File.OpenRead(Path.Combine(folder, "jpn.traineddata")))
                using (var vertical = File.OpenRead(Path.Combine(folder, "jpn_vert.traineddata")))
                    return Pinned(horizontal, Horizontal) && Pinned(vertical, Vertical);
            }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
        }

        internal static bool Available()
        {
            try
            {
                return Path.IsPathRooted(ProgramFiles) && Directory.Exists(Install) && Plain(Install) &&
                    File.Exists(Exe) && Plain(Exe);
            }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
        }

        private static string[] Installed()
        {
            var found = new List<string>();
            try
            {
                if (!Available() || !Directory.Exists(Models) || !Plain(Models))
                    return new string[0];
                foreach (string path in Directory.EnumerateFiles(Models, "*.traineddata"))
                {
                    if (!Path.GetExtension(path).Equals(".traineddata", StringComparison.OrdinalIgnoreCase)) continue;
                    string code = Path.GetFileNameWithoutExtension(path);
                    if (code.Length == 0 || code.Length > 40 || code == "equ" || code == "osd") continue;
                    bool valid = true;
                    foreach (char c in code)
                        if (!(c >= 'a' && c <= 'z') && !(c >= 'A' && c <= 'Z') &&
                            !(c >= '0' && c <= '9') && c != '_') valid = false;
                    if (valid && Plain(path) && new FileInfo(path).Length > 0) found.Add(code);
                }
            }
            catch (IOException) { return new string[0]; }
            catch (UnauthorizedAccessException) { return new string[0]; }
            found.Sort(StringComparer.Ordinal);
            return found.ToArray();
        }

        public static string[] Languages()
        {
            return Languages(Storage());
        }

        private static string Storage()
        {
            try { return PlaybackStore.Folder(); }
            catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { return null; }
        }

        internal static string[] Languages(string root)
        {
            var languages = new List<string>(Installed());
            if (!Available()) return new string[0];
            if (VerifiedJapanese(Japanese))
                foreach (string code in new[] { "jpn", "jpn_vert" })
                    if (!languages.Contains(code)) languages.Add(code);
            if (root!=null)
                foreach (var item in ModelStore.Catalog)
                    if (!languages.Contains(item.Code) && item.Installed(root)) languages.Add(item.Code);
            return languages.ToArray();
        }

        public TesseractReader(string model) : this(model,JapaneseMode.Original) { }

        internal TesseractReader(string model,JapaneseMode mode) : this(model,Storage(),mode) { }

        internal TesseractReader(string model,string root,JapaneseMode mode=JapaneseMode.Original)
        {
            string[] installed = Installed();
            if (Available() && (model == "jpn" || model == "jpn_vert") && VerifiedJapanese(Japanese))
                data = Japanese;
            else if (Array.IndexOf(installed, model) >= 0)
                data = Models;
            else
            {
                additional=ModelStore.Find(model);
                if (additional==null || !Available() || root==null || !additional.Installed(root))
                    throw new InvalidOperationException("The selected Tesseract model is not installed.");
                storage=root;
                data=additional.Folder(root);
            }
            this.model = model;
            if (model=="jpn" || model=="jpn_vert") this.mode=mode;
        }

        private void Enter()
        {
            if (Interlocked.CompareExchange(ref busy, 1, 0) != 0)
                throw new InvalidOperationException("An OCR read is already in progress.");
        }

        public async Task<string> CaptureAsync(Rectangle physicalRegion)
        {
            Enter();
            try
            {
                using (var frame = ScreenReader.Capture(physicalRegion))
                    return await Task.Run(() => Recognize(frame)).ConfigureAwait(false);
            }
            finally { Interlocked.Exchange(ref busy, 0); }
        }

        public async Task<string> ReadAsync(Bitmap frame)
        {
            if (frame == null) throw new ArgumentNullException("frame");
            Enter();
            try
            {
                ScreenReader.CheckSize(frame.Width, frame.Height);
                return await Task.Run(() => Recognize(frame)).ConfigureAwait(false);
            }
            finally { Interlocked.Exchange(ref busy, 0); }
        }

        private string Recognize(Bitmap frame)
        {
            if (mode==JapaneseMode.Original) return RecognizeVerified(frame);
            using (var prepared=JapaneseText.Prepare(frame,model=="jpn_vert",mode))
                return RecognizeVerified(prepared ?? frame);
        }

        private string RecognizeVerified(Bitmap frame)
        {
            if (data == Models) return Run(frame);
            if (additional!=null)
                using (additional.OpenVerified(storage)) return Run(frame);
            // Hold read-only handles through recognition. Recheck both files after
            // language selection so a changed model cannot be used on a later frame.
            if (!ApprovedFolder(Japanese))
                throw new InvalidOperationException("Unexpected files in the portable OCR model folder.");
            using (var horizontal = File.OpenRead(Path.Combine(Japanese, "jpn.traineddata")))
            using (var vertical = File.OpenRead(Path.Combine(Japanese, "jpn_vert.traineddata")))
            {
                if (!Pinned(horizontal, Horizontal) || !Pinned(vertical, Vertical))
                    throw new InvalidOperationException("The portable Japanese OCR models failed verification.");
                return Run(frame);
            }
        }

        private string Run(Bitmap frame)
        {
            string layout = model.EndsWith("_vert", StringComparison.Ordinal) ? "5" : "6";
            var start = new ProcessStartInfo
            {
                FileName = Exe,
                WorkingDirectory = Install,
                Arguments = "stdin stdout --tessdata-dir \"" + data + "\" -l " + model + " --psm " + layout,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            start.EnvironmentVariables.Remove("TESSDATA_PREFIX");
            start.EnvironmentVariables["PATH"] = Install + ";" + Environment.SystemDirectory;
            start.EnvironmentVariables["OMP_THREAD_LIMIT"] = "1";
            using (var png = new MemoryStream())
            using (var process = new Process { StartInfo = start })
            {
                frame.Save(png, ImageFormat.Png);
                // Under a UTF-8 console .NET Framework can otherwise prepend a BOM
                // to the binary pipe, even before StandardInput.BaseStream is read.
                // A GUI launch normally uses UTF-8 without a preamble already.
                if (Console.InputEncoding.CodePage == 65001 && Console.InputEncoding.GetPreamble().Length != 0)
                    Console.InputEncoding = new UTF8Encoding(false);
                if (!process.Start()) throw new InvalidOperationException("Tesseract could not start.");
                try
                {
                    // Drain both pipes while writing. The deadline covers a stalled input
                    // pipe as well as a recognizer that fails to finish after reading.
                    Task<string> stdout = process.StandardOutput.ReadToEndAsync();
                    Task<string> stderr = process.StandardError.ReadToEndAsync();
                    Stream stdin = process.StandardInput.BaseStream;
                    byte[] content = png.GetBuffer();
                    int count = (int)png.Length;
                    Task input = Task.Run(() =>
                    {
                        using (stdin) stdin.Write(content, 0, count);
                    });
                    if (!process.WaitForExit(12000))
                        throw new TimeoutException("Tesseract timed out. Select a smaller area around the dialogue.");
                    if (process.ExitCode != 0)
                        throw new InvalidOperationException("Tesseract could not read this image. Check the installed language model.");
                    if (!Task.WhenAll(stdout, stderr, input).Wait(2000))
                        throw new TimeoutException("Tesseract did not close the OCR data streams.");
                    var result = new StringBuilder();
                    ScreenReader.AppendLine(result, stdout.Result);
                    return result.ToString();
                }
                finally
                {
                    if (!process.HasExited)
                    {
                        try { process.Kill(); }
                        catch (InvalidOperationException) { /* Already exited. */ }
                        process.WaitForExit(2000);
                    }
                }
            }
        }
    }
}
