// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("ScriptNeko OCR")]
[assembly: AssemblyDescription("Local dialogue recorder, translation editor and subtitle player")]
[assembly: AssemblyCompany("ScriptNeko")]
[assembly: AssemblyProduct("ScriptNeko OCR")]
[assembly: AssemblyVersion("1.0.0.0")]

namespace ScriptNeko.Ocr
{
    internal static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args.Length==1 && args[0]=="--add-model") return MainForm.RunModelPanel();
            if (args.Length!=0) return ChoiceReader.Run(args);
            try
            {
                SingleInstance.Run(SingleInstance.Scope(AppDomain.CurrentDomain.BaseDirectory),()=>new MainForm());
                return 0;
            }
            catch (Exception ex) { MessageBox.Show(ex.Message, "ScriptNeko OCR", MessageBoxButtons.OK, MessageBoxIcon.Error); return 1; }
        }
    }

    internal sealed partial class MainForm : Form
    {
        private readonly Color ink = Color.FromArgb(36,28,66), accent = Color.FromArgb(94,57,207);
        private readonly Color soft = Color.FromArgb(236,231,255);
        private readonly Label info, preview, status, filename, area, tip, hotkey, count;
        private readonly Button record, play, primary, secondary, undo, select, toggle, inspect;
        private readonly ComboBox engine = new ComboBox(), language = new ComboBox(), cadence = new ComboBox();
        private readonly NumericUpDown size = new NumericUpDown();
        private readonly Timer timer = new Timer { Interval = 320 };
        private readonly Timer guard = new Timer { Interval = 80 };
        private string[] windows, tess;
        private Recording recording;
        private Patch patch;
        private string patchFile, logFile;
        private Func<Rectangle,Task<string>> scan;
        private readonly Func<IntPtr,Rectangle,Rectangle,bool> active;
        private readonly Func<IntPtr,IntPtr,bool> editingTarget;
        private readonly Func<Point> pointer;
        private readonly Func<Rectangle> selectChoice;
        private readonly Func<Rectangle> selectExtra;
        [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr window,int command);
        private Rectangle region, targetBounds;
        private IntPtr target;
        private Subtitle caption;
        private StableLine stable;
        private bool player, running, reading, registered, closing, ready;
        private bool onceRegistered, choiceRegistered, pickingChoice;
        private const int OnceId = 515, ChoiceId = 516;
        private Rectangle temporaryArea;
        private long clearAfter;
        private string lastPlayerRead;
        private bool matched;
        private bool Manual { get { return cadence.SelectedIndex==1; } }
        private int generation;
        private const int HotkeyId = 513;
        private const string NoFocus = "Waiting for the selected window. Return to it, or select the area again if the window moved.";

        internal MainForm() : this(Desktop.Active,null,true,Desktop.EditingTarget,()=>Cursor.Position) { }
        internal MainForm(Func<IntPtr,Rectangle,Rectangle,bool> activeWindow, Func<Rectangle> choicePicker=null,
            bool loadUserPlayback=false, Func<IntPtr,IntPtr,bool> foreground=null, Func<Point> cursor=null)
        {
            active = activeWindow;
            editingTarget=foreground;
            pointer=cursor;
            selectChoice = choicePicker ?? SelectChoice;
            selectExtra = choicePicker ?? SelectSessionArea;
            SuspendLayout();
            Text = "ScriptNeko OCR";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            Font = new Font("Segoe UI", 10F);
            BackColor = Color.FromArgb(249,248,255);
            ForeColor = ink;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleDimensions = new SizeF(96,96);
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScroll = true;
            ClientSize = new Size(640, 572);
            MinimumSize = new Size(310, 240);
            var view = options = new Panel { Width=640, Height=572, Location=Point.Empty, BackColor=BackColor };
            view.SuspendLayout();
            Controls.Add(view);
            var title = LabelAt(view, "ScriptNeko", 24, 12, 168, 42, 21, true);
            title.ForeColor = ink;
            backHome=ActionAt(view,Ui("Back","Wróć"),182,16,76,ShowHome);
            backHome.Height=34;
            backHome.Font=new Font("Segoe UI",9F,FontStyle.Bold);
            count = LabelAt(view, "", 426, 19, 192, 31, 10, true);
            count.TextAlign = ContentAlignment.MiddleRight;
            record = ActionAt(view, "Record", 24, 66, 190, () => Mode(false));
            translate = ActionAt(view, "Translate", 225, 66, 190, ShowEditor);
            play = ActionAt(view, "Player", 426, 66, 190, () => Mode(true));
            cadence.SetBounds(24,115,192,32);
            cadence.DropDownStyle=ComboBoxStyle.DropDownList;
            cadence.AccessibleName="Capture mode";
            cadence.Items.AddRange(new[] { "Automatic", "Hotkey only", "Auto-switch areas" });
            cadence.SelectedIndex=0;
            cadence.SelectedIndexChanged+=delegate { CaptureHint(); };
            view.Controls.Add(cadence);
            info = LabelAt(view, "", 228, 107, 388, 48, 9, false);
            LabelAt(view, "OCR engine", 24, 159, 174, 24, 9, true);
            LabelAt(view, "Source language", 210, 159, 248, 24, 9, true);
            LabelAt(view, "Subtitles (pt)", 491, 159, 124, 24, 9, true);
            Combo(view, engine, "OCR engine", 24, 172);
            Combo(view, language, "Source language", 210, 266);
            size.SetBounds(491,185,125,32);
            size.Minimum=10; size.Maximum=44; size.Value=18;
            size.AccessibleName="Subtitle font size";
            view.Controls.Add(size);
            tip = LabelAt(view, "", 24,215,592,42,9,false);
            tip.ForeColor=Color.FromArgb(80,71,112);
            SetupJapanese(view);
            primary = ActionAt(view, "", 24,265,151, Choose);
            secondary = ActionAt(view, "Resume", 185,265,113, Resume);
            undo = ActionAt(view, "Undo last", 308,265,134, Undo);
            inspect = ActionAt(view, "Check last OCR", 185,265,257, Inspect);
            select = ActionAt(view, Ui("Select region","Zaznacz"), 452,265,164, Pick);
            filename = LabelAt(view,"",24,310,252,27,9,true);
            filename.AutoEllipsis = true;
            area = LabelAt(view, "No area selected",280,310,160,27,9,false);
            area.TextAlign = ContentAlignment.MiddleRight;
            areas = ActionAt(view,Ui("Saved areas","Obszary"),452,309,164,ManageAreas);
            areas.Height=31;
            areas.Font=new Font("Segoe UI",9F,FontStyle.Bold);
            preview = LabelAt(view, "",24,347,592,76,11,false);
            preview.BackColor=Color.White;
            preview.Padding=new Padding(12,5,12,5);
            preview.AutoEllipsis=true;
            preview.Click+=delegate { if (!player && current>=0) TryAction(ShowEditor); };
            status = LabelAt(view,"",24,429,592,54,10,false);
            status.AutoEllipsis=true;
            toggle = ActionAt(view, "Start",24,493,206,Toggle);
            Style(toggle,false);
            hotkey=LabelAt(view,"",244,482,372,62,9,false);
            SetupPlayback(view);
            SetupEditor(view);
            LabelAt(view, "Local only   ·   Player is read-only   ·   Keep private windows outside the area",
                    24,544,593,24,8,false);
            AcceptButton = null;
            windows = new string[0];
            try { windows = ScreenReader.Languages(); }
            catch (Exception) { /* Windows OCR optional on some desktop installations. */ }
            tess = TesseractReader.Languages();
            SetupHome();
            engine.Items.AddRange(new[] {"Windows OCR", "Tesseract 5"});
            engine.SelectedIndexChanged += delegate { RefreshLanguages(); };
            language.SelectedIndexChanged += delegate { RefreshButtons(); };
            timer.Tick += delegate { ReadNextArea(); };
            guard.Tick += delegate { Guard(); };
            view.SizeChanged += delegate { CenterView(view); };
            ClientSizeChanged += delegate { CenterView(simple ? home : view); };
            Shown += delegate {
                CenterView(simple ? home : view);
                registered = Desktop.RegisterHotKey(Handle, HotkeyId, 0x4003, (uint)Keys.F8);
                RefreshShortcuts();
            };
            engine.SelectedIndex = windows.Length == 0 ? 1 : 0;
            if (loadUserPlayback)
            {
                LoadPlayback();
                try { appearance.Load(PlaybackStore.Folder()); }
                catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { }
            }
            ready=true;
            string local = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "translation.snocr");
            ResumeLayout(false);
            PerformLayout();
            view.ResumeLayout(false);
            Mode(File.Exists(local));
            if (player) TryAction(() => OpenPatch(local));
            ShowHome();
        }

        private void CenterView(Panel view)
        {
            if (view==null || view!=(simple ? home : options)) return;
            if (ClientSize.Width >= view.Width && ClientSize.Height >= view.Height)
                view.Location = new Point((ClientSize.Width-view.Width)/2,(ClientSize.Height-view.Height)/2);
            else if (view.Left > 0 || view.Top > 0) view.Location = Point.Empty;
        }
        private void Combo(Control view, ComboBox box, string name, int x, int w)
        {
            box.SetBounds(x,185,w,32);
            box.DropDownStyle=ComboBoxStyle.DropDownList;
            box.AccessibleName=name;
            view.Controls.Add(box);
        }
        private Label LabelAt(Control view, string value, int x, int y, int w, int h, float points, bool bold)
        {
            var label = new Label { Text=value, Font = new Font("Segoe UI", points,
                bold ? FontStyle.Bold : FontStyle.Regular), TextAlign=ContentAlignment.MiddleLeft, UseMnemonic=false };
            label.SetBounds(x,y,w,h);
            view.Controls.Add(label);
            return label;
        }
        private void Style(Button b, bool chosen)
        {
            b.ForeColor = chosen ? Color.White : accent;
            b.BackColor = chosen ? accent : soft;
            b.FlatAppearance.BorderSize = 0;
        }
        private Button ActionAt(Control view, string title, int x, int y, int w, Action action)
        {
            var b = new Button { Text=title, FlatStyle=FlatStyle.Flat, Cursor=Cursors.Hand,
                Font=new Font("Segoe UI",10F,FontStyle.Bold) };
            b.SetBounds(x,y,w,38);
            Style(b, false);
            b.Click += delegate { TryAction(action); };
            view.Controls.Add(b);
            return b;
        }
        private void TryAction(Action action)
        {
            try { action(); }
            catch (Exception ex) { Error(ex); }
        }
        private void Error(Exception ex)
        {
            Stop();
            status.Text = ex.Message;
            status.ForeColor = Color.Maroon;
            UpdateHome();
            if (editing) EditorError(ex);
        }
        private void State(string value)
        {
            status.ForeColor = ink;
            status.Text = value;
            if (simple && !running) UpdateHome();
        }
        private string[] Codes { get { return engine.SelectedIndex == 1 ? tess : windows; } }
        private void RefreshLanguages()
        {
            language.Items.Clear();
            foreach (string code in Codes)
            {
                string name = code;
                if (code=="jpn") name = "Japanese (horizontal)";
                else if (code=="jpn_vert") name = "Japanese (vertical)";
                else if (code=="eng") name = "English";
                else if (engine.SelectedIndex == 0)
                    try { name = System.Globalization.CultureInfo.GetCultureInfo(code).EnglishName; }
                    catch (ArgumentException) { }
                language.Items.Add(name + (name==code ? "" : "  ·  " + code));
            }
            if (language.Items.Count>0) language.SelectedIndex=0;
            tip.Text = engine.SelectedIndex == 0 ?
                "Missing a language? Use Back → Add language to see installation options and refresh the list." :
                "Requires Tesseract 5 in Program Files. Use Back → Add language for more models or extract the full ZIP for Japanese.";
            RefreshButtons();
        }
        private void Mode(bool playback)
        {
            if (editing && !SaveEdit()) return;
            if (running && playback != player) return;
            EditorVisible(false);
            player = playback;
            Style(play,player);
            Style(record,!player);
            CaptureHint();
            primary.Text=player ? "Open patch" : "New file";
            secondary.Visible=undo.Visible=!player;
            inspect.Visible=player;
            playbackOptions.Visible=true;
            playbackOptions.Text=player ? "View && history" : Ui("Appearance","Wygląd");
            playbackOptions.AccessibleName=player ? "Subtitle settings and recent lines" : playbackOptions.Text;
            State(player ? "Select the text box in a windowed or borderless game. Press Esc to cancel selection." :
                "Choose the original language, then Select and start. Drag around the dialogue. Esc cancels.");
            preview.Text = player ? "Translations appear beside the selected area." :
                current >= 0 ? recording.SourceAt(current) : "Recognized text appears here.";
            RefreshShortcuts();
            RefreshButtons();
        }
        private void CaptureHint()
        {
            info.Text = cadence.SelectedIndex==2 ? "Ctrl + Alt + F5 adds areas. When text disappears, OCR checks the other areas." : Manual ?
                (player ? "Press Ctrl + Alt + F7 for one subtitle. No automatic scans." :
                          "Press Ctrl + Alt + F7 to read once. Click the text to translate.") :
                (player ? "Match the translator’s engine and area. Subtitles appear after two matching reads." :
                          "Click the on-screen text to translate. Edits save as you type.");
            RefreshShortcuts();
        }
        private void Inspect()
        {
            if (!player || String.IsNullOrEmpty(lastPlayerRead)) return;
            preview.Text=lastPlayerRead;
            State(matched ? "Last OCR matched a translation." :
                "Text recognized, but no exact match. Check the region, punctuation and language.");
        }
        private void RefreshButtons()
        {
            if (!ready) return;
            RefreshJapanese();
            bool available=player ? patch != null : recording != null;
            int total = patch == null ? 0 : patch.Count;
            count.Text = player ? total.ToString("N0") + (total == 1 ? " translation" : " lookup keys") :
                (recording == null ? "0 saved lines" : recording.TranslatedCount.ToString("N0")+" / "+recording.Count.ToString("N0")+" translated");
            string name=available ? Path.GetFileName(player ? patchFile : logFile) :
                player ? "Choose a file" : "New recording on Start";
            filename.AccessibleName=name;
            if (name.Length>26)
            {
                var parts=System.Globalization.StringInfo.ParseCombiningCharacters(name);
                if (parts.Length>26) name=name.Substring(0,parts[10])+"…"+name.Substring(parts[parts.Length-13]);
            }
            filename.Text=name;
            area.Text=region.IsEmpty ? "No area selected" : sessionAreas.Count>1 ? "Area "+AreaPosition :
                region.Width+" × "+region.Height+" px";
            area.AccessibleDescription=region.IsEmpty ? "" : region.ToString();
            play.Enabled=engine.Enabled=language.Enabled=select.Enabled=primary.Enabled=secondary.Enabled=cadence.Enabled=!running;
            areas.Enabled=select.Enabled=!running && !reading && !configuring && !pickingChoice;
            playbackOptions.Enabled=areas.Enabled;
            inspect.Enabled=player && !running && !String.IsNullOrEmpty(lastPlayerRead);
            record.Enabled=translate.Enabled=!running || !player;
            undo.Enabled=!running && !player && recording!=null && recording.CanUndo;
            size.Enabled=player && !running;
            preview.Cursor=!player && current>=0 ? Cursors.Hand : Cursors.Default;
            toggle.Enabled=running || ((!player || available) && language.SelectedIndex>=0 && !reading);
            Style(toggle,toggle.Enabled);
            toggle.Text=running ? "Pause" : region.IsEmpty ? "Select and start" : "Start";
            RefreshEditor();
            UpdateHome();
        }
        private void Choose()
        {
            if (player)
            {
                using (var d = new OpenFileDialog { Filter="OCR patch|*.snocr", RestoreDirectory=true })
                    if (d.ShowDialog(this)==DialogResult.OK) OpenPatch(d.FileName);
                return;
            }
            using (var d = new SaveFileDialog { Filter="OCR dialogue|*.ocr.json", FileName="dialogue.ocr.json",
                AddExtension=false, OverwritePrompt=false, RestoreDirectory=true })
            {
                if (d.ShowDialog(this)!=DialogResult.OK) return;
                string path = d.FileName;
                if (!path.EndsWith(".ocr.json",StringComparison.OrdinalIgnoreCase)) path+=".ocr.json";
                if (File.Exists(path)) throw new IOException("That file already exists. Choose Resume or a different name.");
                OpenRecording(path,false);
            }
        }
        private void Resume()
        {
            if (!SaveEdit()) return;
            using (var d = new OpenFileDialog { Filter="OCR dialogue|*.ocr.json", RestoreDirectory=true,
                InitialDirectory=RecordingFolder() })
                if (d.ShowDialog(this)==DialogResult.OK) OpenRecording(d.FileName,true);
        }
        private void OpenRecording(string path, bool resume)
        {
            if (!SaveEdit()) return;
            recording=new Recording(path,resume);
            recent.Reset();
            recordingWindow=bound;
            recordingLayout=layoutName;
            logFile=recording.FilePath;
            current=recording.Count-1;
            ShowLine(current);
            preview.Text=recording.Count==0 ? "Waiting for the first line." : recording.Last;
            State("Ready to record. Pause before importing the file. Choose Resume to continue later.");
            RefreshButtons();
        }
        private void Undo()
        {
            if (!SaveEdit() || !recording.CanUndo) return;
            recording.Undo();
            recent.Reset();
            current=recording.Count-1;
            ShowLine(current);
            preview.Text=recording.Last;
            State("Removed the last new line from this session.");
            RefreshButtons();
        }
        private void OpenPatch(string path)
        {
            patch=null;
            patchFile=null;
            ClearPlaybackHistory();
            lastPlayerRead=null;
            matched=false;
            preview.Text="No patch loaded.";
            RefreshButtons();
            patch=new Patch(path);
            patchFile=path;
            preview.Text="Patch loaded. Only matching lines will appear.";
            State("Select just the dialogue. Keep the name and controls out unless the translator included them.");
            RefreshButtons();
        }
        private bool IsActive()
        {
            return SameWindow() && active(target,targetBounds,region) && (temporaryArea.IsEmpty ||
                (bound.Client.Contains(temporaryArea) && active(target,targetBounds,temporaryArea)));
        }
        private void Toggle()
        {
            if (!Visible || !Enabled || configuring) return;
            if (!SaveEdit()) return;
            if (running) { Stop(); return; }
            if (!toggle.Enabled || reading || pickingChoice) return;
            bool selectAndStart=region.IsEmpty;
            if (selectAndStart)
            {
                Pick();
                if (region.IsEmpty || closing) return;
            }
            if (!SameWindow()) { InvalidateArea(); return; }
            captureOwner=SingleInstance.Claim(target);
            if (captureOwner==null)
                throw new InvalidOperationException(Ui("Another OCR window is reading this game. Pause it first.",
                    "Inne okno OCR już czyta tę grę. Najpierw wstrzymaj w nim odczyt."));
            string code=Codes[language.SelectedIndex];
            if (engine.SelectedIndex==1) scan=new TesseractReader(code,JapaneseOptions).CaptureAsync;
            else scan=new ScreenReader(code).CaptureAsync;
            if (Manual)
            {
                onceRegistered=Desktop.RegisterHotKey(Handle,OnceId,0x4003,(uint)Keys.F7);
                if (!onceRegistered)
                    throw new InvalidOperationException("Ctrl + Alt + F7 is busy. Free the shortcut or choose Automatic.");
            }
            choiceRegistered=Desktop.RegisterHotKey(Handle,ChoiceId,0x4003,(uint)Keys.F6);
            if (player)
            {
                lastPlayerRead=null;
                preview.Text="";
                caption=NewPlayerSubtitle();
            }
            else
            {
                if (NewRecordingRequired()) AutoRecord();
                recordingWindow=bound;
                recordingLayout=layoutName;
                caption=new Subtitle(12);
                editRegistered=Desktop.RegisterHotKey(Handle,EditHotkey,0x4003,(uint)Keys.F9);
            }
            stable=new StableLine();
            generation++;
            running=true;
            addRegistered=Desktop.RegisterHotKey(Handle,AddAreaId,0x4003,(uint)Keys.F5);
            nextRegistered=Desktop.RegisterHotKey(Handle,NextAreaId,0x4003,(uint)Keys.F10);
            RefreshShortcuts();
            if (editing) Hint();
            if (!Manual) timer.Start();
            guard.Start();
            State(NoFocus);
            RefreshButtons();
            // Return focus while the picker owner is still active. After minimizing
            // it, Windows may have handed focus to an unrelated application.
            bool ownFocus=Form.ActiveForm==this;
            if ((selectAndStart || (simple && ownFocus)) && SameWindow()) SetForegroundWindow(target);
            if (selectAndStart || ownFocus) ShowWindow(Handle,7); // SW_SHOWMINNOACTIVE
        }
        private bool CanEditSavedLine()
        {
            if (player || !SameWindow()) return false;
            if (editingTarget==null) return IsActive();
            var card=inlineCaption!=null && inlineCaption.Displayed ? inlineCaption.Handle : IntPtr.Zero;
            return editingTarget(target,card);
        }

        private void PauseCapture()
        {
            // Hovering a file can put a tooltip over the selected pixels. Drop
            // in-flight work, but keep the saved recorder row in the same window.
            bool keep=inlineCaption!=null && inlineCaption.Displayed && CanEditSavedLine();
            if (!keep && inlineCaption!=null) inlineCaption.Clear();
            if (!keep) clearAfter=0;
            if (status.Text!=NoFocus)
            {
                generation++;
                temporaryArea=Rectangle.Empty;
                stable=new StableLine();
                if (caption!=null) caption.Clear();
                if (player) preview.Text="";
                State(NoFocus);
            }
        }
        private void Stop()
        {
            generation++;
            running=false;
            DropInline();
            if (inlineCaption!=null) { inlineCaption.Dispose(); inlineCaption=null; }
            timer.Stop();
            guard.Stop();
            clearAfter=0;
            temporaryArea=Rectangle.Empty;
            if (onceRegistered) Desktop.UnregisterHotKey(Handle,OnceId);
            if (choiceRegistered) Desktop.UnregisterHotKey(Handle,ChoiceId);
            if (addRegistered) Desktop.UnregisterHotKey(Handle,AddAreaId);
            if (nextRegistered) Desktop.UnregisterHotKey(Handle,NextAreaId);
            addRegistered=nextRegistered=false;
            onceRegistered=choiceRegistered=false;
            if (editRegistered) Desktop.UnregisterHotKey(Handle,EditHotkey);
            editRegistered=false;
            RefreshShortcuts();
            if (caption!=null) { caption.Dispose(); caption=null; }
            if (captureOwner!=null) { captureOwner.Dispose(); captureOwner=null; }
            scan=null;
            State(player ? (lastPlayerRead==null ? "Player paused. No complete text read yet." :
                matched ? "Player paused. Last line matched." :
                "Player paused. No match for the last line. Choose Check last OCR to see it.") :
                "Paused. Open Translate to review your saved lines.");
            if (editing) Hint();
            RefreshButtons();
        }
        // Keep the exact row under the pointer available for editing, even if an
        // older asynchronous read completes between WM_MOUSEMOVE and the click.
        private bool HoldingLine
        {
            get
            {
                if (player || inlineCaption==null || !inlineCaption.Displayed) return false;
                if (inlineCaption.Dragging || recent.Past) return true;
                if (pointer==null) return inlineCaption.Hovered;
                // The timer or a completed read can run before WM_MOUSEMOVE.
                return inlineCaption.HoldsPointer(pointer());
            }
        }

        private void Guard()
        {
            if (!running || pickingChoice || choosingStyle) return;
            if (!SameWindow()) { InvalidateArea(); return; }
            if (inlineCaption!=null && inlineCaption.Dragging)
            {
                if (!CanEditSavedLine()) PauseCapture();
                return;
            }
            if (inlineEdit!=null)
            {
                // A popup that never acquired focus may get no Deactivate.
                inlineEdit.WatchPointer(pointer==null ? Cursor.Position : pointer());
                if (!inlineEdit.ContainsFocus && Stopwatch.GetTimestamp()>=editFocusDeadline)
                    FinishInline(false);
                return;
            }
            if (!IsActive()) { PauseCapture(); return; }
            if (inlineCaption!=null && inlineCaption.Displayed && pointer!=null) inlineCaption.WatchPointer(pointer());
            if (player && caption!=null) caption.UpdateHover();
            if (HoldingLine)
            {
                if (clearAfter!=0) clearAfter=Stopwatch.GetTimestamp()+5*Stopwatch.Frequency;
                return;
            }
            if (clearAfter!=0 && Stopwatch.GetTimestamp()>=clearAfter)
            {
                caption.Clear();
                if (inlineCaption!=null) inlineCaption.Clear();
                clearAfter=0;
                if (player) preview.Text="";
            }
            if (Manual && status.Text==NoFocus)
                State("Ready. Press Ctrl + Alt + F7 to read the selected dialogue.");
        }

        private static Rectangle SelectChoice()
        {
            using (var picker=new Picker(true))
                return picker.ShowDialog()==DialogResult.OK ? picker.RegionChosen : Rectangle.Empty;
        }

        private void PickChoice() { PickLiveArea(false,false,false); }

        private async void PickLiveArea(bool remember,bool cycle,bool fromHome)
        {
            if (!running || closing || pickingChoice || inlineEdit!=null || !SameWindow() ||
                (inlineCaption!=null && inlineCaption.Dragging)) return;
            if (cycle && sessionAreas.Count<2) return;
            if (fromHome && Form.ActiveForm!=this) return;
            if (!fromHome && !active(target,targetBounds,region)) return;
            pickingChoice=true;
            int epoch=++generation;
            stable=new StableLine();
            clearAfter=0;
            temporaryArea=Rectangle.Empty;
            caption.Clear();
            if (inlineCaption!=null) inlineCaption.Clear();
            if (player) preview.Text="";
            Rectangle choice=Rectangle.Empty;
            try
            {
                if (fromHome)
                {
                    SetForegroundWindow(target);
                    ShowWindow(Handle,7);
                    for (int i=0;i<20 && running && !closing && generation==epoch;i++)
                    {
                        if (SameWindow() && active(target,targetBounds,region)) break;
                        await Task.Delay(35);
                    }
                    if (!running || closing || generation!=epoch || !SameWindow() || !active(target,targetBounds,region)) return;
                }
                choice=cycle ? sessionAreas[(sessionAreas.IndexOf(region)+1)%sessionAreas.Count] :
                    remember ? selectExtra() : selectChoice();
                if (!Desktop.ValidArea(choice) || !SameWindow() || !bound.Client.Contains(choice)) return;
                // The picker took focus. Wait briefly for the selected game to
                // regain it. Never change the target or follow another window.
                for (int i=0;i<20 && running && !closing && generation==epoch;i++)
                {
                    if ((remember || !reading) && SameWindow() && active(target,targetBounds,region) && active(target,targetBounds,choice))
                    {
                        if (remember) UseSessionArea(choice);
                        break;
                    }
                    await Task.Delay(35);
                }
            }
            catch (Exception ex) { if (!closing) Error(ex); return; }
            finally { pickingChoice=false; if (!closing && (!running || remember)) RefreshButtons(); }
            if (!remember && running && !closing && epoch==generation) Scan(choice,true);
        }

        private void ReadOnce()
        {
            if (Manual && !pickingChoice) Scan(region,true);
        }

        private async void Scan(Rectangle box, bool once)
        {
            if (reading || !running || closing || pickingChoice || choosingStyle || inlineEdit!=null || box.IsEmpty ||
                (inlineCaption!=null && inlineCaption.Dragging)) return;
            if (once)
            {
                recent.Break();
                caption.Clear();
                if (inlineCaption!=null) inlineCaption.Clear();
                clearAfter=0;
                stable=new StableLine();
                if (player) preview.Text="";
            }
            if (!once && HoldingLine) return;
            temporaryArea=box==region ? Rectangle.Empty : box;
            if (!IsActive()) { temporaryArea=Rectangle.Empty; PauseCapture(); return; }
            int epoch=generation;
            reading=true;
            try
            {
                State("Reading the selected dialogue area…");
                string text=await scan(box);
                if (closing || !running || generation!=epoch) return;
                if (inlineCaption!=null && inlineCaption.Dragging) { stable=new StableLine(); return; }
                if (!IsActive()) { PauseCapture(); return; }
                if (!once && HoldingLine) { stable=new StableLine(); return; }
                bool clear;
                string confirmed=ConfirmFrame(box,text,once,out clear);
                if (String.IsNullOrEmpty(confirmed))
                {
                    if (player) { caption.Clear(); preview.Text=""; }
                    // A transient row highlight can change a punctuation mark
                    // or hide all text. Confirm blanks exactly like new lines.
                    if (clear) recent.Break();
                    if (inlineCaption!=null && clear) inlineCaption.Clear();
                    State(once ? "No text recognized. Try again." : "Waiting for two matching reads.");
                    if (once) Feedback("No text recognized.");
                    return;
                }
                if (player)
                {
                    string value=patch.Lookup(confirmed);
                    lastPlayerRead=confirmed;
                    matched=value!=null;
                    ShowPlayback(confirmed,value,once);
                    if (once && !matched && !caption.Displayed) Feedback("No matching subtitle.");
                    else if (once) clearAfter=Stopwatch.GetTimestamp()+5*Stopwatch.Frequency;
                    preview.Text=value ?? "";
                    State(matched ? "Translation matched." : "Text recognized, no exact match. Pause to check the last OCR result.");
                }
                else
                {
                    bool added=CaptureLine(confirmed);
                    State(added ? "Saved to " + Path.GetFileName(logFile) : "Already saved.");
                    ShowCapture(box);
                    if (once && !Manual) clearAfter=Stopwatch.GetTimestamp()+5*Stopwatch.Frequency;
                }
            }
            catch (Exception ex)
            {
                if (!closing && generation==epoch)
                {
                    Error(ex);
                    WindowState=FormWindowState.Normal;
                }
            }
            finally
            {
                reading=false;
                temporaryArea=Rectangle.Empty;
                if (!closing && !running) RefreshButtons();
            }
        }
        private void Feedback(string text)
        {
            // A small screen may have no room for a status toast. Capture and
            // persistence still succeed, and the same result is in the window.
            try { caption.SetLine(region,text); }
            catch (InvalidOperationException) { return; }
            clearAfter=Stopwatch.GetTimestamp()+Stopwatch.Frequency*3/2;
        }
        protected override void WndProc(ref Message m)
        {
            if (m.Msg==0x312 && choosingStyle) return;
            if (m.Msg==0x312 && m.WParam.ToInt32()==OnceId && onceRegistered) { ReadOnce(); return; }
            if (m.Msg==0x312 && m.WParam.ToInt32()==ChoiceId && choiceRegistered) { PickChoice(); return; }
            if (m.Msg==0x312 && m.WParam.ToInt32()==AddAreaId && addRegistered) { PickLiveArea(true,false,false); return; }
            if (m.Msg==0x312 && m.WParam.ToInt32()==NextAreaId && nextRegistered) { PickLiveArea(true,true,false); return; }
            if (m.Msg==0x312 && m.WParam.ToInt32()==HotkeyId) { TryAction(Toggle); return; }
            if (m.Msg==0x312 && m.WParam.ToInt32()==EditHotkey && editRegistered)
            {
                TryAction(ShowEditor);
                return;
            }
            base.WndProc(ref m);
        }
        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            closing=true;
            Stop();
            if (registered) Desktop.UnregisterHotKey(Handle,HotkeyId);
            timer.Dispose();
            guard.Dispose();
            base.OnFormClosed(e);
        }
    }
}
