// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed class PlaybackStyle
    {
        internal readonly int Points, Opacity, Palette;
        internal readonly bool Below, Original;
        internal static readonly string[] Names = { "Neko", "White on black", "Amber on black", "Black on white" };
        private static readonly Color[] Backgrounds = { Color.FromArgb(18,16,38), Color.Black, Color.Black, Color.White };
        private static readonly Color[] Inks = { Color.White, Color.White, Color.FromArgb(255,221,94), Color.Black };
        internal Color Background { get { return Backgrounds[Palette]; } }
        internal Color Ink { get { return Inks[Palette]; } }

        internal PlaybackStyle(int points=18, int opacity=94, int palette=0, bool below=false, bool original=false)
        {
            if (points<10 || points>44 || opacity<40 || opacity>100 || palette<0 || palette>=Names.Length)
                throw new InvalidDataException("Invalid subtitle settings.");
            Points=points;
            Opacity=opacity;
            Palette=palette;
            Below=below;
            Original=original;
        }

        internal PlaybackStyle WithSize(int points)
        {
            return new PlaybackStyle(points,Opacity,Palette,Below,Original);
        }
    }

    // Fixed-size local preferences. Patches and recordings never supply a settings path or contents.
    internal static class PlaybackStore
    {
        private const string Filename="subtitles-v1.dat";

        internal static string Folder()
        {
            string root=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (String.IsNullOrEmpty(root)) throw new IOException("Local settings are unavailable.");
            return Path.Combine(root,"ScriptNeko","OCR");
        }

        internal static void CheckPath(string path)
        {
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint)!=0)
                throw new IOException("Choose a local settings folder.");
        }

        internal static PlaybackStyle Load(string folder)
        {
            try
            {
                string path=Path.Combine(folder,Filename);
                CheckPath(folder);
                CheckPath(path);
                using (var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read|FileShare.Delete))
                {
                    if (file.Length!=5 || file.ReadByte()!=1) return new PlaybackStyle();
                    int points=file.ReadByte(), opacity=file.ReadByte(), palette=file.ReadByte(), flags=file.ReadByte();
                    if (flags<0 || flags>3) return new PlaybackStyle();
                    return new PlaybackStyle(points,opacity,palette,(flags&1)!=0,(flags&2)!=0);
                }
            }
            catch (Exception ex) when (Unavailable(ex)) { return new PlaybackStyle(); }
        }

        internal static bool Unavailable(Exception ex)
        {
            return ex is IOException || ex is InvalidDataException || ex is UnauthorizedAccessException
                || ex is System.Security.SecurityException || ex is ArgumentException || ex is NotSupportedException;
        }

        internal static void Save(string folder, PlaybackStyle style)
        {
            WriteSettings(folder,Filename,file=>{
                file.WriteByte(1);
                file.WriteByte((byte)style.Points);
                file.WriteByte((byte)style.Opacity);
                file.WriteByte((byte)style.Palette);
                file.WriteByte((byte)((style.Below ? 1 : 0) | (style.Original ? 2 : 0)));
            });
        }

        internal static void WriteSettings(string folder,string name,Action<Stream> write)
        {
            Directory.CreateDirectory(folder);
            CheckPath(folder);
            string path=Path.Combine(folder,name);
            string temp=Path.Combine(folder,".subtitles-"+Guid.NewGuid().ToString("N")+".tmp");
            bool own=false;
            try
            {
                using (var file=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                {
                    own=true;
                    write(file);
                    file.Flush(true);
                }
                if (File.Exists(path))
                {
                    CheckPath(path);
                    File.Replace(temp,path,null);
                }
                else File.Move(temp,path);
                own=false;
            }
            finally { if (own) File.Delete(temp); }
        }
    }

    internal sealed class PlaybackHistory
    {
        internal const int Limit=64;
        internal sealed class Entry
        {
            internal readonly string Source, Translation;
            private readonly bool manual;

            internal Entry(string source,string translation,bool once)
            {
                Source=source;
                Translation=translation;
                manual=once;
            }

            public override string ToString()
            {
                string label=Source.Length<=70 ? Source : Source.Substring(0,Char.IsHighSurrogate(Source[69]) ? 69 : 70)+"…";
                return (Translation==null ? "No match" : "Matched")+(manual ? " · Manual" : "")+"   —   "+label;
            }
        }

        private readonly List<Entry> lines=new List<Entry>();
        internal int Count { get { return lines.Count; } }
        internal Entry this[int index] { get { return lines[index]; } }
        internal void Clear() { lines.Clear(); }

        internal void Add(string source,string translation,bool once)
        {
            if (String.IsNullOrEmpty(source)) return;
            if (Count>0 && lines[0].Source==source && lines[0].Translation==translation) return;
            if (Count==Limit) lines.RemoveAt(Limit-1);
            lines.Insert(0,new Entry(source,translation,once));
        }
    }

    internal sealed partial class MainForm
    {
        private Button playbackOptions;
        private PlaybackStyle playbackStyle=new PlaybackStyle();
        private readonly PlaybackHistory playbackHistory=new PlaybackHistory();

        private void SetupPlayback(Panel view)
        {
            playbackOptions=ActionAt(view,"View && history",267,16,154,delegate {
                if (player) EditPlayback();
                else EditAppearance(this);
            });
            playbackOptions.Height=34;
            playbackOptions.AccessibleName="Subtitle settings and recent lines";
            playbackOptions.Visible=false;
        }

        private void LoadPlayback()
        {
            try { playbackStyle=PlaybackStore.Load(PlaybackStore.Folder()); }
            catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { playbackStyle=new PlaybackStyle(); }
            size.Value=playbackStyle.Points;
        }

        private void EditPlayback()
        {
            if (!player || running || reading || closing || configuring || pickingChoice) return;
            configuring=true;
            try
            {
                using (var panel=new PlaybackPanel(playbackStyle.WithSize((int)size.Value),playbackHistory))
                {
                    if (panel.ShowDialog(this)!=DialogResult.OK) return;
                    playbackStyle=panel.Style;
                    size.Value=playbackStyle.Points;
                    State("Subtitle settings applied. Press Start to resume playback.");
                }
            }
            finally { configuring=false; }
        }

        private void ClearPlaybackHistory() { playbackHistory.Clear(); }

        private Subtitle NewPlayerSubtitle()
        {
            return new Subtitle(playbackStyle.WithSize((int)size.Value));
        }

        private void ShowPlayback(string source,string translation,bool once)
        {
            playbackHistory.Add(source,translation,once);
            caption.SetPlayback(region,source,translation);
            if (!temporaryArea.IsEmpty)
                caption.SetHoverSource(source,translation,Rectangle.Union(region,temporaryArea));
        }
    }

    internal sealed class PlaybackPanel : Form
    {
        private readonly ComboBox palette=new ComboBox(), side=new ComboBox(), recent=new ComboBox();
        private readonly NumericUpDown points=new NumericUpDown(), opacity=new NumericUpDown();
        private readonly CheckBox original=new CheckBox();
        private readonly TextBox details=new TextBox();
        private readonly Label sample;
        private Font sampleFont;

        internal PlaybackStyle Style
        {
            get { return new PlaybackStyle((int)points.Value,(int)opacity.Value,palette.SelectedIndex,
                side.SelectedIndex==1,original.Checked); }
        }

        internal PlaybackPanel(PlaybackStyle style,PlaybackHistory history)
        {
            SuspendLayout();
            AutoScaleDimensions=new SizeF(96,96);
            AutoScaleMode=AutoScaleMode.Dpi;
            Font=new Font("Segoe UI",10F);
            Text="ScriptNeko OCR";
            StartPosition=FormStartPosition.CenterParent;
            ShowInTaskbar=false;
            AutoScroll=true;
            MaximizeBox=MinimizeBox=false;
            BackColor=Color.FromArgb(249,248,255);
            ForeColor=Color.FromArgb(36,28,66);
            ClientSize=new Size(596,538);

            LabelAt("Subtitles",20,10,556,36,16,true);
            LabelAt("Colors",20,52,174,25);
            LabelAt("Position",204,52,150,25);
            LabelAt("Size (pt)",364,52,87,25);
            LabelAt("Opacity (%)",462,52,114,25);
            Dropdown(palette,"Subtitle colors",20,79,174);
            palette.Items.AddRange(PlaybackStyle.Names);
            palette.SelectedIndex=style.Palette;
            Dropdown(side,"Preferred position",204,79,150);
            side.Items.AddRange(new[] { "Above dialogue","Below dialogue" });
            side.SelectedIndex=style.Below ? 1 : 0;
            Number(points,"Subtitle size in points",364,87,10,44,style.Points);
            Number(opacity,"Window opacity in percent",462,114,40,100,style.Opacity);
            original.Text="Show the original too, even when there is no match";
            original.Checked=style.Original;
            original.SetBounds(20,114,556,32);
            Controls.Add(original);
            sample=LabelAt("",20,152,556,94);
            sample.TextAlign=ContentAlignment.MiddleCenter;
            sample.Text="Aa   星空";
            palette.SelectedIndexChanged+=delegate { Preview(); };
            points.ValueChanged+=delegate { Preview(); };

            LabelAt("Recent lines",20,257,205,36,13,true);
            LabelAt("Last 64 lines in memory until you open a patch or exit.",228,257,348,36,9);
            Dropdown(recent,"Recent lines, newest first",20,301,556);
            recent.SelectedIndexChanged+=delegate {
                var item=recent.SelectedItem as PlaybackHistory.Entry;
                if (item!=null)
                    details.Text=item.Source+Environment.NewLine+Environment.NewLine+
                        (item.Translation ?? "No match. Check the dialogue area, language and punctuation.");
            };
            details.Multiline=true;
            details.ReadOnly=true;
            details.BackColor=Color.White;
            details.ScrollBars=ScrollBars.Vertical;
            var area=new Panel();
            area.SetBounds(20,336,556,94);
            details.Dock=DockStyle.Fill;
            details.AccessibleName="Original text and translation";
            area.Controls.Add(details);
            Controls.Add(area);
            details.ForeColor=ForeColor;
            for (int i=0;i<history.Count;i++) recent.Items.Add(history[i]);
            recent.Enabled=history.Count>0;

            LabelAt("Opacity applies to the whole caption. Only Save on this PC remembers settings.",20,438,556,30,9);
            var cancel=ActionAt("Cancel",20,117,false);
            cancel.DialogResult=DialogResult.Cancel;
            CancelButton=cancel;
            var apply=ActionAt("Apply for session",147,202,false);
            apply.DialogResult=DialogResult.OK;
            var save=ActionAt("Save on this PC",359,217,true);
            save.Click+=delegate {
                try
                {
                    PlaybackStore.Save(PlaybackStore.Folder(),Style);
                    DialogResult=DialogResult.OK;
                }
                catch (Exception ex) when (PlaybackStore.Unavailable(ex))
                {
                    MessageBox.Show(this,"Could not save local settings. Choose Apply for session to continue.",
                        "ScriptNeko OCR",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                }
            };
            ResumeLayout(false);
            PerformLayout();
            Preview();
            if (recent.Enabled) recent.SelectedIndex=0;
            else details.Text="Play a few lines, then pause to review the recognized text here.";
        }

        private Label LabelAt(string text,int x,int y,int width,int height,float pt=10F,bool bold=false)
        {
            var label=new Label { Text=text, UseMnemonic=false, TextAlign=ContentAlignment.MiddleLeft,
                Font=new Font("Segoe UI",pt,bold ? FontStyle.Bold : FontStyle.Regular) };
            label.SetBounds(x,y,width,height);
            Controls.Add(label);
            return label;
        }

        private Button ActionAt(string text,int x,int width,bool primary)
        {
            var button=new Button { Text=text, FlatStyle=FlatStyle.Flat, Cursor=Cursors.Hand,
                Font=new Font("Segoe UI",10F,FontStyle.Bold), ForeColor=primary ? Color.White : Color.FromArgb(94,57,207),
                BackColor=primary ? Color.FromArgb(94,57,207) : Color.FromArgb(236,231,255) };
            button.FlatAppearance.BorderSize=0;
            button.SetBounds(x,477,width,41);
            Controls.Add(button);
            return button;
        }

        private void Dropdown(ComboBox box,string name,int x,int y,int width)
        {
            box.DropDownStyle=ComboBoxStyle.DropDownList;
            box.AccessibleName=name;
            box.SetBounds(x,y,width,32);
            Controls.Add(box);
        }

        private void Number(NumericUpDown field,string name,int x,int width,int min,int max,int value)
        {
            field.AccessibleName=name;
            field.SetBounds(x,79,width,32);
            field.Minimum=min;
            field.Maximum=max;
            field.Value=value;
            Controls.Add(field);
        }

        private void Preview()
        {
            var style=Style;
            sample.BackColor=style.Background;
            sample.ForeColor=style.Ink;
            Font old=sampleFont;
            sampleFont=new Font("Segoe UI",style.Points,FontStyle.Regular);
            sample.Font=sampleFont;
            if (old!=null) old.Dispose();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && sampleFont!=null) sampleFont.Dispose();
            base.Dispose(disposing);
        }
    }
}
