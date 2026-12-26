// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;

namespace ScriptNeko.Ocr
{
    // Only store coordinates relative to the original client area. A preset
    // cannot identify a window, grant capture permission or select a desktop.
    [DataContract]
    internal sealed partial class SavedRegion
    {
        [DataMember(IsRequired=true)] private string name;
        [DataMember(IsRequired=true)] private int width;
        [DataMember(IsRequired=true)] private int height;
        [DataMember(IsRequired=true)] private int left;
        [DataMember(IsRequired=true)] private int top;
        [DataMember(IsRequired=true)] private int boxWidth;
        [DataMember(IsRequired=true)] private int boxHeight;

        public string Name { get { return name; } }
        public int Width { get { return width; } }
        public int Height { get { return height; } }
        public Rectangle Box { get { return new Rectangle(left, top, boxWidth, boxHeight); } }
        public override string ToString() { return Game==null ? Name : Name+"  ·  "+Game.Count+" ▢"; }

        private SavedRegion() { }

        private static void CheckClient(Rectangle client)
        {
            if (client.Width <= 0 || client.Height <= 0 ||
                (long)client.Left + client.Width > int.MaxValue || (long)client.Top + client.Height > int.MaxValue)
                throw new InvalidDataException("Choose a visible game window.");
        }

        private static void CheckSelection(Rectangle client, Rectangle box)
        {
            CheckClient(client);
            if (box.Width < 30 || box.Height < 12 || box.Width > 10000 || box.Height > 10000 ||
                (long)box.Width * box.Height > 9000000 || box.Left < client.Left || box.Top < client.Top ||
                (long)box.Left + box.Width > client.Right || (long)box.Top + box.Height > client.Bottom)
                throw new InvalidDataException("Select a dialogue area inside the game window at this resolution.");
        }

        internal void Validate()
        {
            if (!RegionStore.ValidName(name)) throw new InvalidDataException("Invalid area name.");
            CheckSelection(new Rectangle(0, 0, width, height), Box);
            if (Game!=null) Game.Validate(this);
        }

        public static SavedRegion Capture(string name, Rectangle client, Rectangle selection)
        {
            if (!RegionStore.ValidName(name))
                throw new InvalidDataException("Enter an area name of 1 to 60 characters.");
            CheckSelection(client, selection);
            return new SavedRegion {
                name = name, width = client.Width, height = client.Height,
                left = selection.Left - client.Left, top = selection.Top - client.Top,
                boxWidth = selection.Width, boxHeight = selection.Height
            };
        }

        public bool DifferentAspect(Rectangle client)
        {
            CheckClient(client);
            return (long)client.Width * height != (long)client.Height * width;
        }

        // Scale both edges from the original client. Rounding width and origin
        // separately can push a right-aligned selection outside the client.
        private static int Edge(int offset, int source, int target, int numerator, int denominator)
        {
            decimal centered = target * (decimal)denominator + (2m * offset - source) * numerator;
            return (int)Math.Round(centered / (2m * denominator), MidpointRounding.AwayFromZero);
        }

        public Rectangle Map(Rectangle client, bool fit)
        {
            CheckClient(client);
            int nx = client.Width, dx = width, ny = client.Height, dy = height;
            if (fit)
            {
                if ((long)nx * dy > (long)ny * dx) { nx = ny; dx = dy; }
                else { ny = nx; dy = dx; }
            }
            Rectangle result = Rectangle.FromLTRB(
                client.Left + Edge(left, width, client.Width, nx, dx),
                client.Top + Edge(top, height, client.Height, ny, dy),
                client.Left + Edge(left + boxWidth, width, client.Width, nx, dx),
                client.Top + Edge(top + boxHeight, height, client.Height, ny, dy));
            CheckSelection(client, result);
            return result;
        }
    }

    internal sealed class RegionStore
    {
        private const int Limit = 128;
        private readonly bool games;
        private int MaxBytes { get { return (games ? 512 : 96) * 1024; } }
        private readonly string root, path;

        public RegionStore(string directory,bool gameLayouts=false)
        {
            games = gameLayouts;
            root = Path.GetFullPath(directory);
            path = Path.Combine(root, games ? "games-v1.json" : "regions-v1.json");
        }

        public static bool ValidName(string name)
        {
            if (string.IsNullOrWhiteSpace(name) || name.Length > 60) return false;
            for (int i = 0; i < name.Length; ++i)
            {
                char c = name[i];
                if (char.IsControl(c) || c == '\u2028' || c == '\u2029') return false;
                if (char.IsSurrogate(c))
                {
                    if (!char.IsSurrogatePair(name, i)) return false;
                    ++i;
                }
            }
            return true;
        }

        private static InvalidDataException Invalid()
        {
            return new InvalidDataException("The saved OCR areas are damaged or unsupported. The file was left unchanged.");
        }

        private static void CheckLocation(string location)
        {
            if ((File.GetAttributes(location) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Use the original OCR area folder and file.");
        }

        private DataContractJsonSerializer Serializer()
        {
            return new DataContractJsonSerializer(typeof(SavedRegion[]),
                new DataContractJsonSerializerSettings { MaxItemsInObjectGraph = 1 + Limit * (games ? 80 : 9) });
        }

        private byte[] Serialize(SavedRegion[] entries)
        {
            using (var output = new MemoryStream())
            {
                Serializer().WriteObject(output, entries);
                if (output.Length > MaxBytes) throw Invalid();
                return output.ToArray();
            }
        }

        private SavedRegion[] Load(out bool exists)
        {
            exists = false;
            byte[] data;
            try
            {
                CheckLocation(root);
                CheckLocation(path);
                using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete))
                {
                    if (file.Length < 2 || file.Length > MaxBytes) throw Invalid();
                    using (var reader = new BinaryReader(file))
                    {
                        data = reader.ReadBytes((int)file.Length);
                        if (data.Length != file.Length) throw Invalid();
                    }
                }
            }
            catch (FileNotFoundException) { return new SavedRegion[0]; }
            catch (DirectoryNotFoundException) { return new SavedRegion[0]; }
            SavedRegion[] entries;
            try
            {
                using (var input = new MemoryStream(data, false))
                    entries = (SavedRegion[])Serializer().ReadObject(input);
            }
            catch (SerializationException) { throw Invalid(); }
            if (entries == null || entries.Length > Limit) throw Invalid();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var entry in entries)
            {
                if (entry == null || games != (entry.Game != null) || !seen.Add(entry.Name)) throw Invalid();
                entry.Validate();
            }
            // Reject trailing data, unknown fields and lossy coercions before
            // an update could silently overwrite the original file.
            if (Key.Digest(data) != Key.Digest(Serialize(entries))) throw Invalid();
            exists = true;
            return entries;
        }

        public SavedRegion[] List()
        {
            var entries = Load(out _);
            Array.Sort(entries, (a, b) => StringComparer.OrdinalIgnoreCase.Compare(a.Name, b.Name));
            return entries;
        }

        public void Save(SavedRegion entry)
        {
            if (entry == null) throw new ArgumentNullException("entry");
            if (games != (entry.Game != null)) throw Invalid();
            entry.Validate();
            Update(entry.Name, entry);
        }

        public void Delete(string name)
        {
            if (!ValidName(name)) throw new InvalidDataException("Invalid area name.");
            Update(name, null);
        }

        private void Update(string name, SavedRegion entry)
        {
            Directory.CreateDirectory(root);
            CheckLocation(root);
            // Serialize read-modify-write across open recorder instances.
            using (new FileStream(path + ".lock", FileMode.CreateNew, FileAccess.Write,
                                  FileShare.None, 1, FileOptions.DeleteOnClose))
            {
                bool exists;
                var entries = new List<SavedRegion>(Load(out exists));
                int index = entries.FindIndex(row => StringComparer.OrdinalIgnoreCase.Equals(row.Name, name));
                if (entry == null)
                {
                    if (index < 0) return;
                    entries.RemoveAt(index);
                }
                else if (index >= 0) entries[index] = entry;
                else
                {
                    if (entries.Count >= Limit) throw new InvalidDataException("Delete a saved area before adding another (128 maximum).");
                    entries.Add(entry);
                }

                byte[] data = Serialize(entries.ToArray());
                string temp = Path.Combine(root, ".regions-" + Guid.NewGuid().ToString("N") + ".tmp");
                bool created = false;
                try
                {
                    using (var file = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    {
                        created = true;
                        file.Write(data, 0, data.Length);
                        file.Flush(true);
                    }
                    if (exists) File.Replace(temp, path, null);
                    else File.Move(temp, path);
                    created = false;
                }
                finally
                {
                    if (created) File.Delete(temp);
                }
            }
        }
    }
}
