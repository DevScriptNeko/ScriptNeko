// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed partial class MainForm
    {
        private const int EditHotkey = 514;
        private readonly Panel editor = new Panel();
        private readonly TextBox original = new TextBox(), translation = new TextBox(), location = new TextBox();
        private readonly NumericUpDown line = new NumericUpDown();
        private Button translate, previous, next, latest, export, resumeEdit, commit, untranslated;
        private Label progress, saving, feedback;
        private Control[] captureControls;
        private bool editing, loading, dirty, editRegistered;
        // Incoming OCR may advance independently while the user works through history.
        private int current = -1, selected = -1;
        internal string AutoFolder { get; set; }

        private void SetupEditor(Panel view)
        {
            captureControls = new Control[view.Controls.Count];
            view.Controls.CopyTo(captureControls, 0);
            editor.SuspendLayout();
            editor.SetBounds(0,106,640,438);
            editor.BackColor=BackColor;
            view.Controls.Add(editor);
            previous=ActionAt(editor,"Previous",24,10,106,() => MoveTo(selected-1));
            next=ActionAt(editor,"Next",138,10,80,() => MoveTo(selected+1));
            line.AccessibleName="Go to line";
            line.SetBounds(230,16,88,30);
            line.TextAlign=HorizontalAlignment.Right;
            line.Minimum=1;
            line.Maximum=1;
            line.ValueChanged+=delegate { if (!loading) MoveTo((int)line.Value-1); };
            editor.Controls.Add(line);
            progress=LabelAt(editor,"",325,10,100,38,10,false);
            latest=ActionAt(editor,"Current line",434,10,182,() => MoveTo(current));

            LabelAt(editor,"Original",24,54,170,24,10,true).ForeColor=accent;
            untranslated=ActionAt(editor,"Next untranslated",428,52,188,NextBlank);
            untranslated.Height=29;
            untranslated.Font=new Font("Segoe UI",9F,FontStyle.Bold);
            Field(original,"Original dialogue",85,78,true);
            LabelAt(editor,"Translation",24,169,152,26,10,true).ForeColor=accent;
            saving=LabelAt(editor,"",183,169,433,26,9,true);
            saving.TextAlign=ContentAlignment.MiddleRight;
            Field(translation,"Translation",199,89,false);
            translation.TextChanged+=delegate {
                if (loading || selected<0) return;
                dirty=true;
                SaveEdit();
            };
            feedback=LabelAt(editor,"",24,290,592,46,9,false);
            feedback.AutoEllipsis=true;
            feedback.AccessibleName="Editor status";
            resumeEdit=ActionAt(editor,"Resume",24,341,112,Resume);
            export=ActionAt(editor,"Export patch",146,341,166,() => {
                if (dirty) SaveCopy();
                else Export();
            });
            commit=ActionAt(editor,"Save",322,341,294,Commit);
            Style(commit,true);
            location.SetBounds(24,397,462,30);
            location.ReadOnly=true;
            location.BackColor=BackColor;
            location.BorderStyle=BorderStyle.None;
            location.Font=new Font("Segoe UI",9F);
            location.ForeColor=ink;
            location.AccessibleName="Recording path";
            editor.Controls.Add(location);
            var copy=ActionAt(editor,"Copy path",498,389,118,() => {
                if (recording!=null) Clipboard.SetText(recording.FilePath);
            });
            copy.Font=new Font("Segoe UI",9F,FontStyle.Bold);
            copy.Enabled=false;
            copy.Name="copyPath";
            editor.ResumeLayout(false);
            editor.Visible=false;
        }

        private void Field(TextBox field, string name, int top, int height, bool readOnly)
        {
            field.Multiline=true;
            field.ReadOnly=readOnly;
            field.AcceptsReturn=!readOnly;
            field.TabStop=!readOnly;
            field.AccessibleName=name;
            field.ScrollBars=ScrollBars.Vertical;
            field.BackColor=readOnly ? soft : Color.White;
            field.ForeColor=ink;
            field.Font=new Font("Segoe UI",12F);
            field.BorderStyle=BorderStyle.FixedSingle;
            field.SetBounds(24,top,592,height);
            editor.Controls.Add(field);
        }

        private string RecordingFolder()
        {
            return recording!=null ? Path.GetDirectoryName(recording.FilePath) : DefaultFolder();
        }

        private string DefaultFolder()
        {
            if (AutoFolder!=null) return AutoFolder;
            string root=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (String.IsNullOrEmpty(root)) throw new IOException("Choose New file to select a writable local folder.");
            return Path.Combine(root,"ScriptNeko","OCR","Recordings");
        }

        private void AutoRecord()
        {
            string root=DefaultFolder();
            Directory.CreateDirectory(root);
            string name="OCR-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8);
            OpenRecording(Path.Combine(root,name+".ocr.json"),false);
        }

        private void EditorVisible(bool value)
        {
            if (value && simple)
            {
                if (WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
                ShowOptions();
            }
            editing=value;
            foreach (Control control in captureControls)
                if (control.Top>=info.Top) control.Visible=!value;
            editor.Visible=value;
            Style(translate,value);
            if (value) { Style(record,false); Style(play,false); }
        }

        private void RefreshShortcuts()
        {
            hotkey.Text="Ctrl + Alt   ·   " + (registered ? "F8 start / pause" : "Use Start / Pause") +
                (player ? "" : running && !editRegistered ? "   ·   F9 busy" : "   ·   F9 edit") + "\n"+
                (running && !choiceRegistered ? "F6 unavailable" : "F6 select one choice") +
                (Manual ? "   ·   F7 read dialogue" : "") +
                "\n"+(running && !addRegistered ? "F5 busy" : "F5 add area")+
                (running && !nextRegistered ? "   ·   F10 busy" : "   ·   F10 switch areas");
        }

        private void ShowEditor()
        {
            if (running && player || !SaveEdit()) return;
            DropInline();
            if (inlineCaption!=null) inlineCaption.Clear();
            if (player) Mode(false);
            if (WindowState==FormWindowState.Minimized) WindowState=FormWindowState.Normal;
            EditorVisible(true);
            Activate();
            ShowLine(current);
            if (selected>=0) translation.Focus();
        }

        private void MoveTo(int index)
        {
            if (recording==null || index<0 || index>=recording.Count) return;
            if (SaveEdit()) ShowLine(index);
            else UpdateNumber();
        }

        private void NextBlank()
        {
            if (!SaveEdit() || recording==null) return;
            for (int i=1;i<=recording.Count;i++)
            {
                int index=(selected+i)%recording.Count;
                if (recording.TranslationAt(index).Length==0)
                {
                    ShowLine(index);
                    translation.Focus();
                    return;
                }
            }
        }

        private void UpdateNumber()
        {
            loading=true;
            try
            {
                line.Maximum=recording==null ? 1 : Math.Max(1,recording.Count);
                line.Value=Math.Max(1,selected+1);
            }
            finally { loading=false; }
        }

        private void ShowLine(int index)
        {
            selected=index;
            loading=true;
            try
            {
                original.Text=index<0 ? "Start recording or resume a saved .ocr.json file." : recording.SourceAt(index);
                translation.Text=index<0 ? "" : recording.TranslationAt(index);
                translation.Select(translation.Text.Length,0);
                translation.ClearUndo();
                dirty=false;
            }
            finally { loading=false; }
            SavedLabel();
            Hint();
            RefreshButtons();
        }

        private void Hint()
        {
            feedback.ForeColor=ink;
            feedback.Text=selected<0 ? (running && Manual ? "Return to the game and press Ctrl + Alt + F7 to save a line." :
                "Wait for two matching reads or open a previous recording with Resume.") :
                running ? "Ctrl + Enter saves and returns to the game. New lines are recorded without changing the line you are editing." :
                "Changes save automatically. Ctrl + Enter moves to the next line. Export patch includes all nonblank translations.";
        }

        private void SavedLabel()
        {
            saving.ForeColor=Color.FromArgb(29,109,91);
            saving.Text=selected<0 ? "" : recording.TranslationAt(selected).Length==0 ?
                "Original saved   ·   No translation" : "Saved";
        }

        private void RefreshEditor()
        {
            if (!ready) return;
            bool has=selected>=0;
            line.Enabled=translation.Enabled=has;
            UpdateNumber();
            progress.Text="/ "+(recording==null ? "0" : recording.Count.ToString("N0"));
            previous.Enabled=has && selected>0;
            next.Enabled=has && selected+1<recording.Count;
            latest.Enabled=current>=0 && current!=selected;
            latest.Text=latest.Enabled ? "Current line  "+(current+1) : "Current line";
            untranslated.Enabled=has && recording.TranslatedCount<recording.Count;
            export.Enabled=has && (dirty || recording.TranslatedCount>0);
            export.Text=dirty ? "Save copy" : "Export patch";
            editor.Controls["copyPath"].Enabled=recording!=null;
            resumeEdit.Enabled=!running;
            commit.Enabled=has;
            commit.Text=dirty ? "Retry save" : running ? "Save and return to game" :
                next.Enabled ? "Save and next" : "Save";
            location.Text=recording==null ? "Start a recording in the Record tab." : recording.FilePath;
        }

        private void EditorError(Exception error)
        {
            if (dirty)
            {
                saving.Text="Not saved   ·   Keep this window open";
                saving.ForeColor=Color.Maroon;
            }
            feedback.ForeColor=Color.Maroon;
            feedback.Text=error.Message;
        }

        private bool SaveEdit()
        {
            if (!dirty) return true;
            try
            {
                recording.SetTranslation(selected,translation.Text);
                dirty=false;
                SavedLabel();
                Hint();
                RefreshButtons();
                return true;
            }
            catch (Exception ex)
            {
                bool fromInline=inlineEdit!=null;
                if (fromInline) EditorVisible(true);
                Error(ex);
                if (fromInline)
                {
                    WindowState=FormWindowState.Normal;
                    Activate();
                    translation.Focus();
                }
                return false;
            }
        }

        private bool CaptureLine(string value)
        {
            bool added=recording.Add(value);
            int index=added ? recording.Count-1 : recording.IndexOf(value);
            recent.Record(index);
            if (index!=current)
            {
                current=index;
                preview.Text=value;
                if (editing && selected>=0) RefreshButtons();
                else ShowLine(current);
            }
            return added;
        }

        private void Commit()
        {
            bool retry=dirty;
            if (!SaveEdit() || retry) return;
            if (running)
            {
                Mode(false);
                WindowState=FormWindowState.Minimized;
            }
            else if (next.Enabled) { MoveTo(selected+1); translation.Focus(); }
            else { SavedLabel(); Hint(); }
        }

        private void SaveCopy()
        {
            using (var d=new SaveFileDialog { Filter="OCR dialogue|*.ocr.json", FileName="recovered.ocr.json",
                AddExtension=false, OverwritePrompt=false, RestoreDirectory=true })
            {
                if (d.ShowDialog(this)!=DialogResult.OK) return;
                string path=d.FileName;
                if (!path.EndsWith(".ocr.json",StringComparison.OrdinalIgnoreCase)) path+=".ocr.json";
                Recover(path);
            }
        }

        private void Recover(string path)
        {
            recording=recording.SaveCopy(path,selected,translation.Text);
            logFile=recording.FilePath;
            ShowLine(selected);
            feedback.Text="Saved a separate copy. Further edits go to this new file.";
        }

        private void Export()
        {
            if (!SaveEdit()) return;
            using (var d=new SaveFileDialog { Filter="OCR player patch|*.snocr", FileName="translation.snocr",
                AddExtension=true, DefaultExt="snocr", RestoreDirectory=true, OverwritePrompt=false })
            {
                if (d.ShowDialog(this)!=DialogResult.OK) return;
                if (File.Exists(d.FileName)) throw new IOException("Choose a new patch filename. The existing file is unchanged.");
                recording.ExportPatch(d.FileName,true);
                feedback.ForeColor=ink;
                feedback.Text="Patch saved. In Player, use Open patch to load "+Path.GetFileName(d.FileName)+".";
            }
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (editing && translation.Focused && keyData==(Keys.Control|Keys.Enter))
            {
                TryAction(Commit);
                return true;
            }
            return base.ProcessCmdKey(ref msg,keyData);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!SaveEdit() && MessageBox.Show(this,
                "This translation could not be saved. Close and discard the unsaved edit?",
                "ScriptNeko OCR",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)
                e.Cancel=true;
            base.OnFormClosing(e);
        }
    }
}
