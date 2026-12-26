// SPDX-License-Identifier: GPL-3.0-only
// Interactive Windows desktop test. Build with the production manifest, the
// player's sources, and /main:ScriptNeko.Ocr.DesktopFlowTest. Run in an empty
// output directory. Optional model arguments: jpn, jpn_vert or eng (Tesseract).
// The default only renders the synthetic board into memory. For a live test on
// a dedicated test desktop pass en-US, eng, jpn or jpn_vert and --foreground.
// Never switch to a real game. Only this test's own solid, topmost board may
// reach the screenshot function. Neither the tests nor the player save pixels.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Text;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class DesktopFlowTest
    {
        private const string Japanese = "\u4eca\u591c\u306e\u661f\u7a7a\u306f\u3068\u3066\u3082\u7f8e\u3057\u3044";
        private const string English = "Meet me at the old lighthouse";
        private const string Translation = "Spotkajmy si\u0119 przy starej latarni.";
        private const BindingFlags Hidden = BindingFlags.Instance | BindingFlags.NonPublic;
        private static MainForm app;
        private static Form board;
        private static Rectangle region;
        private static Rectangle choice;
        private static bool choiceCovered;
        private static string source, code;
        private static int scans;
        private static bool blank, live, focused;

        [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr window, uint command);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);

        private static T Get<T>(object instance, string name)
        {
            return (T)instance.GetType().GetField(name, Hidden).GetValue(instance);
        }

        private static void Put(string name, object value)
        {
            app.GetType().GetField(name, Hidden).SetValue(app, value);
        }

        private static void Call(string name, params object[] args)
        {
            app.GetType().GetMethod(name, Hidden).Invoke(app, args);
        }

        private static void Require(bool ok, string detail)
        {
            if (!ok) throw new Exception(detail);
        }

        private static async Task Until(Func<bool> ready, string detail)
        {
            var watch = Stopwatch.StartNew();
            while (!ready())
            {
                if (watch.ElapsedMilliseconds > 5500)
                    throw new Exception(detail + ". Status: " + Get<Label>(app, "status").Text);
                await Task.Delay(25);
            }
        }

        private static void Draw(object sender, PaintEventArgs e)
        {
            if (blank) return;
            bool vertical = code == "jpn_vert";
            using (var font = new Font(source == Japanese ? "MS Gothic" : "Segoe UI", 36, GraphicsUnit.Pixel))
            {
                e.Graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
                if (vertical)
                    for (int i = 0; i < source.Length; ++i)
                        e.Graphics.DrawString(source[i].ToString(), font, Brushes.White, 38, 44 + i*38);
                else e.Graphics.DrawString(source, font, Brushes.White, 45, 50);
            }
        }

        private static bool OwnBoard()
        {
            return !board.IsDisposed && board.Visible && board.TopMost &&
                board.RectangleToScreen(board.ClientRectangle).Contains(region) &&
                (live ? Desktop.Active(board.Handle, board.Bounds, region) : focused);
        }

        private static async Task<string> Render(object reader, Rectangle requested)
        {
            using (var picture = new Bitmap(board.Width, board.Height))
            {
                board.DrawToBitmap(picture, board.ClientRectangle);
                Rectangle crop = board.RectangleToClient(requested);
                using (var image = picture.Clone(crop, picture.PixelFormat))
                {
                    if (reader is ScreenReader) return await ((ScreenReader)reader).ReadAsync(image);
                    return await ((TesseractReader)reader).ReadAsync(image);
                }
            }
        }

        private static void Start()
        {
            Button toggle = Get<Button>(app, "toggle");
            Require(toggle.Enabled, "Start disabled");
            toggle.PerformClick();
            Require(Get<bool>(app, "running"), "Start failed");
            var real = Get<Func<Rectangle,Task<string>>>(app, "scan");
            Put("scan", new Func<Rectangle,Task<string>>(delegate(Rectangle requested)
            {
                Require((requested == region || (!live && requested == choice && !choiceCovered))
                    && board.RectangleToScreen(board.ClientRectangle).Contains(requested)
                    && OwnBoard(), "Refusing an external window");
                if (!live)
                {
                    scans++;
                    return Render(real.Target, requested);
                }
                // Also reject small, non-activating popups between sampled points.
                int visited = 0;
                for (IntPtr other = GetWindow(board.Handle, 3); other != IntPtr.Zero; other = GetWindow(other, 3))
                {
                    Require(++visited < 1000, "Unstable Z order");
                    if (IsWindowVisible(other) && !Desktop.DisplayOverlay(other,region))
                        Require(!Desktop.WindowBounds(other).IntersectsWith(region), "Board covered");
                }
                Require(OwnBoard(), "Board moved");
                scans++;
                return real(requested);
            }));
        }

        private static void SelectRegion()
        {
            Require(OwnBoard(), "Cannot select board");
            if (live) Require(Desktop.At(region) == board.Handle, "Wrong selected window");
            // Exercise the real pixel conversion and reverse drag without taking
            // the mouse or showing the selection window over the user's desktop.
            using (var picker = new Picker())
            {
                picker.Bounds = SystemInformation.VirtualScreen;
                Point a = picker.PointToClient(region.Location);
                Point b = picker.PointToClient(new Point(region.Right, region.Bottom));
                typeof(Picker).GetField("origin", Hidden).SetValue(picker, b);
                typeof(Picker).GetField("selecting", Hidden).SetValue(picker, true);
                typeof(Picker).GetMethod("OnMouseUp", Hidden).Invoke(picker,
                    new object[] { new MouseEventArgs(MouseButtons.Left, 1, a.X, a.Y, 0) });
                Require(picker.RegionChosen == region, "Incorrect physical region");
                Put("region", picker.RegionChosen);
            }
            Call("BindArea",new WindowArea(board.Handle),region);
            Call("RefreshButtons");
        }

        private static void CheckLayout()
        {
            Panel panel = (Panel)app.Controls[0];
            Console.WriteLine("Desktop " + Screen.PrimaryScreen.WorkingArea + ", client " + app.ClientSize);
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW") == "1")
                using (var picture = new Bitmap(panel.Width, panel.Height))
                {
                    panel.DrawToBitmap(picture, panel.ClientRectangle);
                    string tab = Get<bool>(app,"player") ? "play" : "record";
                    string mode = Get<ComboBox>(app,"cadence").SelectedIndex==1 ? "-manual" : "";
                    picture.Save(Path.Combine(Path.GetTempPath(), tab + mode + ".png"));
                }
            foreach (Control control in panel.Controls)
            {
                Require(panel.ClientRectangle.Contains(control.Bounds), "Control clipped: " + control.Name);
                if (!(control is Button || control is Label) || !control.Visible) continue;
                var required = TextRenderer.MeasureText(control.Text, control.Font, new Size(control.Width-4,int.MaxValue),
                    TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
                Require(required.Height <= control.Height && required.Width <= control.Width,
                    "Text clipped: " + control.Text);
            }
        }

        private static void Hotkey(string name)
        {
            int id=(int)typeof(MainForm).GetField(name, BindingFlags.NonPublic | BindingFlags.Static).GetRawConstantValue();
            Call("WndProc", Message.Create(app.Handle,0x312,(IntPtr)id,IntPtr.Zero));
        }

        private static async Task Manual(string path)
        {
            var mode=Get<ComboBox>(app,"cadence");
            mode.SelectedIndex=1;
            CheckLayout();
            Start();
            Require(Get<bool>(app,"onceRegistered") && Get<bool>(app,"choiceRegistered"),"Manual shortcuts unavailable");
            Require(!Get<Button>(app,"areas").Enabled && !Get<Button>(app,"select").Enabled,
                "Active session allows area switching");
            int initial=scans;
            await Task.Delay(750);
            Require(scans==initial && !Get<Timer>(app,"timer").Enabled,"Automatic read in manual mode");
            Hotkey("OnceId");
            await Until(() => scans==initial+1 && !Get<bool>(app,"reading"), "F7 did not read once");
            Require(new Recording(path+".ocr.json",true).Last==source,"Manual read wasn't saved");
            var log=Get<Recording>(app,"recording");
            var alternate=Rectangle.Inflate(region,-2,-2);
            choice=alternate;
            Hotkey("ChoiceId");
            await Until(()=>scans==initial+2 && !Get<bool>(app,"reading"), "F6 did not read the crop");
            Require(log.Count==1 && Get<Label>(app,"status").Text=="Already saved.", "F6 OCR changed the source");
            int reads=0;
            var pending=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(box => {
                reads++;
                Require(box==alternate || box==region,"Unexpected selection");
                return box==alternate ? Task.FromResult("左へ") : pending.Task;
            }));
            Hotkey("ChoiceId");
            Require(log.Count==2 && log.Last=="左へ" && reads==1 && Get<Rectangle>(app,"region")==region,
                "Choice should be saved separately without replacing dialogue box");
            var choiceText=Get<InlineCaption>(app,"inlineCaption");
            Require(choiceText.Displayed && choiceText.DisplayText=="左へ" && !choiceText.Bounds.IntersectsWith(region),
                "Choice not available for in-place editing");
            choice=Rectangle.Empty;
            Hotkey("ChoiceId");
            choice=new Rectangle(board.Right+10,board.Top,80,40);
            Hotkey("ChoiceId");
            Require(reads==1,"Cancelled or outside selection captured");
            choice=alternate;
            choiceCovered=true;
            Hotkey("ChoiceId");
            await Until(()=>!Get<bool>(app,"pickingChoice"),"Choice still blocked");
            Require(reads==1,"Covered choice captured");
            choiceCovered=false;
            Hotkey("OnceId");
            Require(reads==2 && Get<bool>(app,"reading"),"Dialogue area not restored");
            focused=false;
            Call("Guard");
            focused=true;
            pending.SetResult("never record after losing focus");
            await Until(()=>!Get<bool>(app,"reading"),"Late read still active");
            Require(log.Count==2,"Stale result saved");
            focused=false;
            Hotkey("OnceId");
            Hotkey("ChoiceId");
            Require(reads==2,"Captured outside game");
            focused=true;
            var paused=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(box=>paused.Task));
            Hotkey("OnceId");
            Call("Stop");
            paused.SetResult("late result after stop");
            await Until(()=>!Get<bool>(app,"reading"),"Read did not return after pause");
            Require(log.Count==2 && !Get<bool>(app,"choiceRegistered") && !Get<bool>(app,"onceRegistered"),
                "Stop did not invalidate session");
            Call("Undo");
            Require(log.Count==1 && log.Last==source,"Undo changed the main dialogue");
            Call("Undo");
            Require(log.Count==0,"Manual test left a line in the automatic capture fixture");
            mode.SelectedIndex=0;
        }

        private static async Task ManualPlayer(string path)
        {
            var mode=Get<ComboBox>(app,"cadence");
            mode.SelectedIndex=1;
            CheckLayout();
            Start();
            byte[] before=File.ReadAllBytes(path+".ocr.json");
            int initial=scans;
            Hotkey("OnceId");
            var subtitle=Get<Subtitle>(app,"caption");
            await Until(()=>subtitle.Displayed && scans==initial+1, "Manual subtitle missing");
            Require(Get<string>(subtitle,"text")==Translation,"Wrong manual translation");
            Hotkey("ChoiceId");
            await Until(()=>scans==initial+2 && !Get<bool>(app,"reading"),"F6 player crop did not complete");
            Require(subtitle.Displayed && Get<string>(subtitle,"text")==Translation,"F6 OCR did not match");
            Put("clearAfter",1L);
            Call("Guard");
            Require(!subtitle.Displayed,"Stale manual subtitle");
            Put("scan",new Func<Rectangle,Task<string>>(box=>Task.FromResult(box==choice ? source : "別の選択肢")));
            Hotkey("ChoiceId");
            Require(subtitle.Displayed && Get<string>(subtitle,"text")==Translation,"Choice not displayed");
            Hotkey("OnceId");
            Require(!Get<bool>(app,"matched") && Get<string>(app,"lastPlayerRead")=="別の選択肢","Mismatch hidden");
            var history=Get<PlaybackHistory>(app,"playbackHistory");
            Require(history.Count==2 && history[0].Source=="別の選択肢" && history[0].Translation==null &&
                    history[1].Translation==Translation,"History lost a match or a missing line");
            Call("Stop");
            var inspect=Get<Button>(app,"inspect");
            Require(inspect.Enabled,"Missing last OCR diagnostic");
            Call("Inspect");
            Require(Get<Label>(app,"preview").Text=="別の選択肢","Wrong last OCR diagnostic");
            Require(Convert.ToBase64String(before)==Convert.ToBase64String(File.ReadAllBytes(path+".ocr.json")),
                "Player touched the recording");
            Call("OpenPatch",path+".snocr");
            Require(!inspect.Enabled && Get<string>(app,"lastPlayerRead")==null,"Patch retained old diagnostic");
            Require(history.Count==0,"Patch retained history");
            history.Add("Old","Previous game",false);
            try { Call("OpenPatch",path+".ocr.json"); throw new Exception("Invalid patch accepted"); }
            catch (TargetInvocationException e) when (e.InnerException is InvalidDataException) { }
            Require(history.Count==0 && Get<Patch>(app,"patch")==null && !Get<Button>(app,"toggle").Enabled,
                "Old patch still active following unsuccessful replacement");
            Call("OpenPatch",path+".snocr");
            Require(Get<Button>(app,"toggle").Enabled,"Could not recover with a valid patch");
            mode.SelectedIndex=0;
            Console.WriteLine("Manual OCR passed: idle, F7, F6, cancel, covered, stale, pause, choice, read-only player, diagnostic.");
        }

        private static async Task Run(string path)
        {
            Get<Button>(app,"more").PerformClick();
            var engines = Get<ComboBox>(app, "engine");
            var languages = Get<ComboBox>(app, "language");
            engines.SelectedIndex = code == "en-US" ? 0 : 1;
            int slot = Array.IndexOf(Get<string[]>(app, code == "en-US" ? "windows" : "tess"), code);
            Require(slot >= 0, "Unavailable model " + code);
            languages.SelectedIndex = slot;
            Require(!Get<bool>(app, "player"), "Use a clean test folder without translation.snocr");
            CheckLayout();
            Call("OpenRecording", path + ".ocr.json", false);
            board.Show();
            focused = true;
            board.Activate();
            board.Refresh();
            await Until(OwnBoard, "Foreground unavailable, no capture");
            await Task.Delay(220);
            SelectRegion();
            if (!live) await Manual(path);
            int automaticStart=scans;
            Start();
            await Until(() => scans >= automaticStart+3 && !Get<bool>(app, "reading"), "Three automatic reads failed");
            var log = Get<Recording>(app, "recording");
            Require(log.Count == 1 && log.Last == source, "Expected one precise saved line");
            Require(Get<Label>(app, "status").Text == "Already saved.", "Deduplication failed");
            var clickable=Get<InlineCaption>(app,"inlineCaption");
            Require(clickable.Displayed && clickable.DisplayText==source && clickable.File==log &&
                clickable.Row==0 && !clickable.Bounds.IntersectsWith(region),"Incorrect Record preview");
            Require(OwnBoard(),"Record preview took focus");
            Call("Stop");
            Require(clickable.IsDisposed && Get<InlineCaption>(app,"inlineCaption")==null,"Record preview not closed");
            Call("OpenRecording", path + ".ocr.json", true);
            log = Get<Recording>(app, "recording");
            Require(log.Count == 1 && log.Last == source && !log.CanUndo, "Resume failed");
            Get<Button>(app, "translate").PerformClick();
            Require(Get<TextBox>(app, "original").Text==source && Get<TextBox>(app, "original").ReadOnly,
                    "Editor did not show the recorded original");
            Get<TextBox>(app, "translation").Text=Translation;
            Require(new Recording(path+".ocr.json",true).TranslationAt(0)==Translation, "Translation was not saved");
            log.ExportPatch(path+".snocr");
            string data = "ScriptNekoOCR/1\n" + Key.Id(source) + "\t" +
                Convert.ToBase64String(Key.Utf8.GetBytes(Translation)) + "\n";
            Require(File.ReadAllText(path+".snocr",Key.Utf8)==data,"Incorrect native patch");
            Get<Button>(app, "play").PerformClick();
            Require(Get<bool>(app, "player"), "Player button failed");
            Require(Get<InlineEditor>(app,"inlineEdit")==null && Get<InlineCaption>(app,"inlineCaption")==null,
                "Clickable control leaked into Player");
            CheckLayout();
            Call("OpenPatch", path + ".snocr");
            Require(Get<Label>(app, "count").Text=="1 translation", "Incorrect single-item patch count");
            if (!live) await ManualPlayer(path);
            Start();
            var subtitle = Get<Subtitle>(app, "caption");
            await Until(() => subtitle.Displayed, "Translation not shown");
            Require(Get<string>(subtitle, "text") == Translation && Get<Label>(app, "preview").Text == Translation,
                "Translated text differs from patch");
            Require(!region.IntersectsWith(subtitle.Bounds) && Screen.FromRectangle(region).Bounds.Contains(subtitle.Bounds),
                "Caption overlaps capture or screen edge");
            Require(OwnBoard(), "Subtitle stole focus");
            Console.WriteLine("Board rectangle " + region + ", subtitle " + subtitle.Bounds);
            if (live)
            {
                using (var popup = new Form())
                {
                    popup.FormBorderStyle = FormBorderStyle.None;
                    popup.StartPosition = FormStartPosition.Manual;
                    popup.ShowInTaskbar = false;
                    popup.Bounds = new Rectangle(region.Left+10, region.Top+10, 28, 22);
                    popup.TopMost = true;
                    popup.Show();
                    board.Activate();
                    popup.BringToFront();
                    Require(!Desktop.Active(board.Handle, board.Bounds, region), "Overlapping popup accepted");
                    await Until(() => !subtitle.Displayed, "Visible subtitle under popup");
                    popup.Hide();
                }
                board.Activate();
                await Until(() => subtitle.Displayed, "Playback failed after popup");
            }
            focused = false;
            app.Activate();
            await Until(() => !subtitle.Displayed && !OwnBoard(), "Caption survived focus loss");
            int paused = scans;
            await Task.Delay(750);
            Require(scans == paused && !subtitle.Displayed, "Captured outside board");
            focused = true;
            board.Activate();
            await Until(() => subtitle.Displayed, "Playback did not recover");
            Require(scans >= paused + 2, "Unstable line shown on resume");
            blank = true;
            board.Refresh();
            await Until(() => !subtitle.Displayed, "Stale caption after blank text");
            blank = false;
            board.Refresh();
            await Until(() => subtitle.Displayed, "Caption did not return");
            board.Left += 5;
            await Until(() => !subtitle.Displayed, "Caption after movement");
            await Until(() => !Get<bool>(app,"running"),"Changed window did not stop capture");
            Require(Get<Rectangle>(app,"region").IsEmpty,"Stale area still selectable");
            paused = scans;
            await Task.Delay(450);
            Require(scans == paused, "Capture followed a moved window");
            Call("Stop");
            Require(subtitle.IsDisposed && Get<Subtitle>(app, "caption") == null, "Subtitle leaked");
            Console.WriteLine(code + " passed, scans=" + scans + ", deduplication, disk resume, patch, focus, blank, move, pause.");
        }

        [STAThread]
        private static int Main(string[] args)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            code = args.Length > 0 ? args[0] : "en-US";
            live = args.Length > 1 && args[1] == "--foreground";
            Console.WriteLine(live ? "Live test board" : "In-memory board with simulated foreground");
            source = code.StartsWith("jpn", StringComparison.Ordinal) ? Japanese : English;
            Require(!File.Exists(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "translation.snocr")),
                "Use a clean test folder without translation.snocr");
            string path = Path.Combine(Path.GetTempPath(), "sn-ocr-ui-" + Guid.NewGuid().ToString("N"));
            int result = 1;
            using (app = live ? new MainForm(Desktop.Active) : new MainForm((handle, bounds, box) =>
                    focused && handle == board.Handle && (region == box || (box == choice && !choiceCovered))
                    && Desktop.WindowBounds(handle) == bounds, () => choice))
            using (board = new Form())
            {
                Rectangle screen = Screen.PrimaryScreen.WorkingArea;
                Size size = code == "jpn_vert" ? new Size(165, 550) : new Size(750, 170);
                Require(screen.Width > size.Width && screen.Height > size.Height, "Screen too small");
                board.FormBorderStyle = FormBorderStyle.None;
                board.AutoScaleMode = AutoScaleMode.None;
                board.StartPosition = FormStartPosition.Manual;
                board.BackColor = Color.MidnightBlue;
                board.TopMost = true;
                board.ShowInTaskbar = false;
                board.Paint += Draw;
                // Place away from central HUDs that can obscure individual glyphs.
                board.Bounds = new Rectangle(screen.Left + (screen.Width-size.Width)/6,
                    screen.Top + (screen.Height-size.Height)/6, size.Width, size.Height);
                region = Rectangle.Inflate(board.Bounds, -20, -20);
                app.Shown += async delegate
                {
                    try { await Run(path); result = 0; }
                    catch (Exception ex) { Console.WriteLine(ex.ToString()); }
                    finally
                    {
                        board.Close();
                        app.Close();
                        if (File.Exists(path + ".ocr.json")) File.Delete(path + ".ocr.json");
                        if (File.Exists(path + ".snocr")) File.Delete(path + ".snocr");
                    }
                };
                Application.Run(app);
            }
            return result;
        }
    }
}
