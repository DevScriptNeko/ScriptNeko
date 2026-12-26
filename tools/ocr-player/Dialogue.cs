// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;
using System.Text;

namespace ScriptNeko.Ocr
{
    internal static class Key
    {
        public const int Limit = 100000;
        public const int MaxText = 16384;
        public const int MaxFile = 32 * 1024 * 1024;
        public static readonly Encoding Utf8 = new UTF8Encoding(false, true);

        // The same language-neutral, pinned whitespace table as the Python exporter.
        // Leave case, punctuation, and spaces between words intact.
        internal static string Clean(string text)
        {
            var result = new StringBuilder();
            bool gap = false;
            foreach (char c in text)
            {
                if ((c >= '\t' && c <= '\r') || c == ' ' || c == '\u0085' || c == '\u00a0' ||
                    c == '\u1680' || (c >= '\u2000' && c <= '\u200b') || c == '\u2028' ||
                    c == '\u2029' || c == '\u202f' || c == '\u205f' || c == '\u3000' || c == '\ufeff')
                {
                    gap = result.Length > 0;
                    continue;
                }
                if (char.IsControl(c)) throw new InvalidDataException("Invalid control character.");
                if (gap) result.Append(' ');
                result.Append(c);
                gap = false;
            }
            if (Utf8.GetByteCount(result.ToString()) > MaxText)
                throw new InvalidDataException("The selected text is too long. Select a smaller area.");
            return result.ToString();
        }

        public static string Digest(byte[] bytes)
        {
            using (var h = SHA256.Create())
                return BitConverter.ToString(h.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
        }

        public static string Id(string text)
        {
            string value = Clean(text);
            if (value.Length == 0) throw new InvalidDataException("Empty dialogue.");
            return Digest(Utf8.GetBytes(value));
        }

        public static byte[] ReadFile(string path)
        {
            using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (file.Length < 1 || file.Length > MaxFile)
                    throw new InvalidDataException("Expected a file of up to 32 MiB.");
                byte[] data = new byte[(int)file.Length];
                int position = 0;
                while (position < data.Length)
                {
                    int read = file.Read(data, position, data.Length - position);
                    if (read == 0) throw new EndOfStreamException();
                    position += read;
                }
                return data;
            }
        }
    }

    // Only resume canonical recorder files. Never silently rewrite an arbitrary
    // JSON document (for instance an edited export with additional fields).
    internal sealed class Recording
    {
        [DataContract]
        private sealed class Entry
        {
            [DataMember(IsRequired=true)] public string id { get; set; }
            [DataMember(IsRequired=true)] public string text { get; set; }
            [DataMember] public string translation { get; set; }
        }

        private const string Head = "{\"entries\":[\n";
        private const string Tail = "\n]}\n";
        private readonly List<Entry> entries = new List<Entry>();
        private readonly Dictionary<string,int> indices = new Dictionary<string,int>(StringComparer.Ordinal);
        private readonly string path;
        private string previousDigest;
        private int initialCount;
        public string FilePath { get { return path; } }
        public int Count { get { return entries.Count; } }
        public int TranslatedCount { get; private set; }
        public bool CanUndo { get { return Count > initialCount && TranslationAt(Count-1).Length == 0; } }
        public string Last { get { return Count > 0 ? SourceAt(Count-1) : ""; } }
        public string SourceAt(int index) { return entries[index].text; }
        public string TranslationAt(int index) { return entries[index].translation ?? ""; }

        public int IndexOf(string source)
        {
            if (string.IsNullOrEmpty(source)) return -1;
            string value = Key.Clean(source);
            int index;
            return value.Length > 0 && indices.TryGetValue(Key.Id(value), out index) ? index : -1;
        }

        public Recording(string filename, bool resume)
        {
            path = Path.GetFullPath(filename);
            if (!path.EndsWith(".ocr.json", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Choose a .ocr.json recording.");
            if (!resume)
            {
                Save(true);
                return;
            }
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Select the original recording file.");
            byte[] data = Key.ReadFile(path);
            string body = Key.Utf8.GetString(data);
            if (!body.StartsWith(Head, StringComparison.Ordinal) || !body.EndsWith(Tail, StringComparison.Ordinal) ||
                body.Length < Head.Length + Tail.Length) throw Invalid();
            var reader = new DataContractJsonSerializer(typeof(Entry), new DataContractJsonSerializerSettings {MaxItemsInObjectGraph = 4});
            int start = Head.Length;
            int last = body.Length - Tail.Length;
            while (start < last)
            {
                int end = body.IndexOf('\n', start);
                // At most two escaped characters per source byte and six per
                // translation byte (vertical tab is encoded as \u000b).
                if (end <= start || end-start > 8 * Key.MaxText + 128 || Count >= Key.Limit) throw Invalid();
                string row = body.Substring(start, end-start-(end == last ? 0 : 1));
                Entry entry;
                using (var input = new MemoryStream(Key.Utf8.GetBytes(row), false))
                    entry = (Entry)reader.ReadObject(input);
                if (entry == null || string.IsNullOrEmpty(entry.text) || entry.id != Key.Id(entry.text) ||
                    indices.ContainsKey(entry.id) || entry.text != Key.Clean(entry.text)) throw Invalid();
                if (entry.translation != null)
                {
                    if (ValidateTranslation(entry.translation).Length == 0) throw Invalid();
                    ++TranslatedCount;
                }
                indices.Add(entry.id, Count);
                entries.Add(entry);
                start = end+1;
            }
            initialCount = Count;
            previousDigest = Key.Digest(data);
            if (Key.Digest(Serialize()) != previousDigest) throw Invalid();
        }

        private static InvalidDataException Invalid()
        {
            return new InvalidDataException("Open an unmodified recording made with ScriptNeko OCR.");
        }

        private static string ValidateTranslation(string value)
        {
            if (value == null) throw new ArgumentNullException("value");
            if (value.Length > Key.MaxText || Key.Utf8.GetByteCount(value) > Key.MaxText)
                throw new InvalidDataException("The translation exceeds 16 KiB.");
            // Validate controls and omit whitespace-only targets as in ocr_patch.py.
            // Preserve all spacing, punctuation and line breaks in nonblank values.
            return Key.Clean(value).Length == 0 ? "" : value;
        }

        private static string Escape(string value)
        {
            return value.Replace("\\","\\\\").Replace("\"","\\\"").Replace("\t","\\t")
                .Replace("\r","\\r").Replace("\n","\\n").Replace("\f","\\f").Replace("\v","\\u000b");
        }

        private byte[] Serialize(int editedIndex=-1, string editedText=null)
        {
            var output = new StringBuilder(Head);
            for (int i = 0; i < Count; ++i)
            {
                if (i > 0) output.Append(",\n");
                Entry entry = entries[i];
                output.Append("{\"id\":\"").Append(entry.id).Append("\",\"text\":\"");
                output.Append(Escape(entry.text)).Append('"');
                string text=i==editedIndex ? editedText : entry.translation;
                if (!String.IsNullOrEmpty(text))
                    output.Append(",\"translation\":\"").Append(Escape(text)).Append('"');
                output.Append('}');
            }
            byte[] data = Key.Utf8.GetBytes(output.Append(Tail).ToString());
            if (data.Length > Key.MaxFile) throw new InvalidDataException("Start a new recording (32 MiB limit).");
            return data;
        }

        private void Save(bool create)
        {
            byte[] data = Serialize();
            string digest = Key.Digest(data);
            Write(path, data, create);
            previousDigest = digest;
        }

        // A recovery copy is an explicit fork of the in-memory session. It
        // must never replace a file or require the original to still exist.
        public Recording SaveCopy(string destination, int index, string value)
        {
            if (index<0 || index>=Count) throw new ArgumentOutOfRangeException("index");
            string copy=Path.GetFullPath(destination);
            if (!copy.EndsWith(".ocr.json",StringComparison.OrdinalIgnoreCase) ||
                String.Equals(copy,path,StringComparison.OrdinalIgnoreCase))
                throw new IOException("Choose a different .ocr.json file.");
            Write(copy,Serialize(index,ValidateTranslation(value)),true,false);
            return new Recording(copy,true);
        }

        private void Write(string destination, byte[] data, bool create, bool checkOriginal=true)
        {
            string temp = Path.Combine(Path.GetDirectoryName(destination), ".sn-" + Guid.NewGuid().ToString("N") + ".tmp");
            bool own = false;
            try
            {
                using (var file = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    own = true;
                    file.Write(data, 0, data.Length);
                    file.Flush(true);
                }
                if (checkOriginal && previousDigest != null && ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0 ||
                    Key.Digest(Key.ReadFile(path)) != previousDigest))
                    throw new IOException("Recording changed in another window. Reopen it before continuing.");
                if (create) File.Move(temp, destination);
                else File.Replace(temp, destination, null);
                own = false;
            }
            finally
            {
                if (own) File.Delete(temp);
            }
        }

        public void SetTranslation(int index, string value)
        {
            Entry entry = entries[index];
            string old = TranslationAt(index);
            value = ValidateTranslation(value);
            if (value == old) return;
            entry.translation = value;
            try { Save(false); }
            catch { entry.translation = old; throw; }
            if (old.Length == 0) ++TranslatedCount;
            if (value.Length == 0) --TranslatedCount;
        }

        private static void AppendKey(StringBuilder output, string id, string translation, ref int count)
        {
            if (++count > Key.Limit) throw new InvalidDataException("More than 100,000 OCR lookup keys.");
            output.Append(id).Append('\t')
                .Append(Convert.ToBase64String(Key.Utf8.GetBytes(translation))).Append('\n');
            // Header, hexadecimal identifiers and base64 use one byte per character.
            if (output.Length > Key.MaxFile) throw new InvalidDataException("The patch exceeds 32 MiB.");
        }

        public void ExportPatch(string filename, bool screenKeys=false)
        {
            string destination = Path.GetFullPath(filename);
            if (!destination.EndsWith(".snocr", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Choose a .snocr filename.");
            if (TranslatedCount == 0)
                throw new InvalidDataException("Translate at least one recorded line first.");
            var output = new StringBuilder("ScriptNekoOCR/1\n");
            int count=0;
            var groups=new Dictionary<string,int>(StringComparer.Ordinal);
            var aliases=new List<string>();
            for (int i=0;i<entries.Count;i++)
            {
                var entry=entries[i];
                if (!String.IsNullOrEmpty(entry.translation))
                {
                    if (entry.id != Key.Id(entry.text) || ValidateTranslation(entry.translation).Length == 0)
                        throw Invalid();
                    AppendKey(output,entry.id,entry.translation,ref count);
                }
                if (!screenKeys) continue;
                var normalized=new StringBuilder();
                ScreenReader.AppendLine(normalized,entry.text);
                string screen=Key.Id(normalized.ToString());
                int first;
                if (groups.TryGetValue(screen,out first))
                {
                    if ((entries[first].translation ?? "") != (entry.translation ?? ""))
                        throw new InvalidDataException("OCR cannot distinguish the spacing of lines "+
                            (first+1)+" and "+(i+1)+". Give both the same translation or leave both blank.");
                }
                else
                {
                    groups.Add(screen,i);
                    if (!indices.ContainsKey(screen) && !String.IsNullOrEmpty(entry.translation))
                        aliases.Add(screen);
                }
            }
            foreach (string screen in aliases)
                AppendKey(output,screen,entries[groups[screen]].translation,ref count);
            Write(destination, Key.Utf8.GetBytes(output.ToString()), true);
        }

        public bool Add(string text)
        {
            text = Key.Clean(text);
            if (text.Length == 0) return false;
            string id = Key.Id(text);
            if (indices.ContainsKey(id)) return false;
            if (Count >= Key.Limit) throw new InvalidDataException("Start a new file (100,000 lines).");
            indices.Add(id, Count);
            entries.Add(new Entry { id=id, text=text });
            try { Save(false); }
            catch { indices.Remove(id); entries.RemoveAt(Count-1); throw; }
            return true;
        }

        public void Undo()
        {
            if (!CanUndo) return;
            Entry last = entries[Count-1];
            entries.RemoveAt(Count-1);
            try { Save(false); }
            catch { entries.Add(last); throw; }
            indices.Remove(last.id);
        }
    }

    internal sealed class Patch
    {
        private readonly Dictionary<string,string> words = new Dictionary<string,string>(StringComparer.Ordinal);
        public int Count { get { return words.Count; } }
        public Patch(string filename)
        {
            using (var reader = new StringReader(Key.Utf8.GetString(Key.ReadFile(filename))))
            {
                if (reader.ReadLine() != "ScriptNekoOCR/1") throw Invalid();
                string row;
                while ((row = reader.ReadLine()) != null)
                {
                    if (Count >= Key.Limit || row.Length < 69 || row.Length > 21913 || row[64] != '\t') throw Invalid();
                    string key = row.Substring(0,64);
                    foreach (char c in key) if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) throw Invalid();
                    if (words.ContainsKey(key)) throw Invalid();
                    string value = row.Substring(65);
                    byte[] data = Convert.FromBase64String(value);
                    if (data.Length > Key.MaxText || Convert.ToBase64String(data) != value) throw Invalid();
                    string translated = Key.Utf8.GetString(data);
                    if (Key.Clean(translated).Length == 0) throw Invalid();
                    words.Add(key,translated);
                }
            }
            if (Count == 0) throw Invalid();
        }
        private static InvalidDataException Invalid()
        {
            return new InvalidDataException("Invalid or empty translation.snocr file.");
        }
        public string Lookup(string source)
        {
            string value;
            return Key.Clean(source).Length > 0 && words.TryGetValue(Key.Id(source), out value) ? value : null;
        }
    }

    internal sealed class StableLine
    {
        private string previous;
        public bool ConfirmedBlank { get; private set; }
        public string Observe(string frame)
        {
            string text = Key.Clean(frame);
            ConfirmedBlank=text.Length==0 && previous==text;
            bool stable = text.Length > 0 && text == previous;
            previous = text;
            return stable ? text : null;
        }
    }
}
