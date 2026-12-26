// SPDX-License-Identifier: GPL-3.0-only
// Only generated frames and private controls. No screen access and no synthetic system input.
using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class InlineTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private const string Source="今夜の星空はとても美しい", Target="Jak pięknie dziś widać gwiazdy!";
        private static MainForm app;
        private static Form board;
        private static Rectangle region;
        // A real pointer left over the test form must not suspend the next
        // synthetic scan. Model moving onto the caption and leaving after edit.
        private static readonly Point Away=new Point(-100000,-100000);
        private static Point pointer=Away;
        private static bool active=true;
        private static string frame=Source;
        private static int reads;
        private static string root,originalFile;
        private static T Get<T>(string name) { return (T)typeof(MainForm).GetField(name,Hidden).GetValue(app); }
        private static void Put(string name,object value) { typeof(MainForm).GetField(name,Hidden).SetValue(app,value); }
        private static void Call(string name,params object[] args) { typeof(MainForm).GetMethod(name,Hidden).Invoke(app,args); }
        private static void Check(bool ok,string detail) { if (!ok) throw new Exception(detail); }
        private static void Picture(Control view,string name)
        {
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")!="1") return;
            using (var picture=new Bitmap(view.Width,view.Height))
            {
                view.DrawToBitmap(picture,view.ClientRectangle);
                picture.Save(Path.Combine(Path.GetTempPath(),name+".png"));
            }
        }
        private static InlineCaption Card { get { return Get<InlineCaption>("inlineCaption"); } }
        private static InlineEditor Popup { get { return Get<InlineEditor>("inlineEdit"); } }
        private static OriginalTip Tip { get { return (OriginalTip)typeof(InlineCaption).GetField("hint",Hidden).GetValue(Card); } }
        // Inspect the outgoing HWND before Windows hides it. Checking only after
        // DoEvents misses a blank frame while the replacement is being built.
        private sealed class Handoff : NativeWindow,IDisposable
        {
            [DllImport("user32.dll")]
            private static extern bool GetUpdateRect(IntPtr window,IntPtr rect,bool erase);
            private readonly bool opening;
            private bool observed,ready;
            internal Handoff(Control outgoing,bool opening)
            {
                this.opening=opening;
                AssignHandle(outgoing.Handle);
            }
            private static bool Painted(Control control)
            {
                return control!=null && control.IsHandleCreated &&
                    !GetUpdateRect(control.Handle,IntPtr.Zero,false);
            }
            protected override void WndProc(ref Message msg)
            {
                // WM_WINDOWPOSCHANGING, SWP_HIDEWINDOW, or WM_DESTROY on disposal.
                if (!observed && (msg.Msg==2 || (msg.Msg==0x46 &&
                    (Marshal.ReadInt32(msg.LParam,2*IntPtr.Size+4*sizeof(int))&0x80)!=0)))
                {
                    observed=true;
                    ready=opening ? Popup!=null && Popup.Visible && Painted(Popup) &&
                        Painted(Popup.Controls["draft"]) && Popup.Controls["draft"].Visible &&
                        Popup.Bounds==Card.Bounds :
                        Card!=null && Card.Displayed && Painted(Card);
                }
                base.WndProc(ref msg);
            }
            internal void Verify()
            {
                Console.WriteLine("Before hiding {0}: observed={1}, replacement visible and painted={2}",
                    opening ? "caption" : "editor",observed,ready);
                Check(observed && ready,"Gap while swapping caption and editor. "+Get<Label>("status").Text);
            }
            public void Dispose() { if (Handle!=IntPtr.Zero) ReleaseHandle(); }
        }
        private static void Hover(bool translated)
        {
            var before=Form.ActiveForm;
            var center=new MouseEventArgs(MouseButtons.None,0,Card.Width/2,Card.Height/2,0);
            pointer=Card.PointToScreen(center.Location);
            typeof(InlineCaption).GetMethod("OnMouseMove",Hidden).Invoke(Card,new object[]{center});
            Check(Card.Cursor==Cursors.IBeam && Popup==null && Tip.Displayed==translated &&
                before==Form.ActiveForm,"Hover changed keyboard focus or original hint");
            if (!translated) return;
            Check(Tip.AccessibleName==Source && !Tip.Bounds.IntersectsWith(region) &&
                !Tip.Bounds.IntersectsWith(Card.Bounds) && Screen.FromControl(Card).WorkingArea.Contains(Tip.Bounds),
                "Original tip missing, obscured or in the OCR area");
            Picture(Tip,"inline-original-tip");
            typeof(InlineCaption).GetMethod("OnMouseLeave",Hidden).Invoke(Card,new object[]{EventArgs.Empty});
            Check(!Tip.Displayed && Tip.AccessibleName==null,"Original tip remained visible");
            typeof(InlineCaption).GetMethod("OnMouseMove",Hidden).Invoke(Card,new object[]{center});
            Check(Tip.Displayed,"Second hover did not show the original");
        }
        private static TextBox Click(Point? at=null)
        {
            Check(Card!=null && Card.Displayed && !Card.Bounds.IntersectsWith(region),"Missing or overlapping caption");
            var spot=Card.Bounds;
            var point=at ?? new Point(Card.Width/2,Card.Height/2);
            using (var handoff=new Handoff(Card,true))
            {
                typeof(InlineCaption).GetMethod("OnMouseDown",Hidden).Invoke(Card,
                    new object[]{new MouseEventArgs(MouseButtons.Left,1,point.X,point.Y,0)});
                handoff.Verify();
            }
            Application.DoEvents();
            Check(Popup!=null && Popup.Visible && !Card.Displayed,"No editor");
            Check(Popup.Bounds==spot && !Tip.Displayed,"Click moved the caption or left the old tooltip");
            if (region.Top-Screen.PrimaryScreen.WorkingArea.Top>Popup.Height+8)
                Check(!Popup.Bounds.IntersectsWith(region),"Editor covered the original");
            var input=(TextBox)Popup.Controls["draft"];
            Check(input.BorderStyle==BorderStyle.None && input.BackColor==Card.BackColor &&
                input.Font.Height==Card.Font.Height && input.Height>=input.Font.Height &&
                Popup.ClientRectangle.Contains(input.Bounds),"Text area lost its size or style");
            Check(input.GetPositionFromCharIndex(0).X==0,"First character shifted on click");
            Check(input.SelectionLength==0 && !input.Capture,"Click selected all text or held the mouse");
            return input;
        }
        private static void SelectLine(TextBox input)
        {
            Check((bool)typeof(InlineEditor).GetMethod("ProcessCmdKey",Hidden).Invoke(Popup,
                new object[]{new Message(),Keys.Control|Keys.A}),"Ctrl+A ignored");
            Check(input.SelectionStart==0 && input.SelectionLength==input.TextLength,"Ctrl+A did not select the line");
        }
        [DllImport("user32.dll",CharSet=CharSet.Unicode)]
        private static extern IntPtr SendMessage(IntPtr window,int message,IntPtr wParam,IntPtr lParam);
        private static Point Character(TextBox input,int index)
        {
            var p=input.GetPositionFromCharIndex(index);
            return new Point(p.X+1,p.Y+input.Font.Height/2);
        }
        private static void Drag(TextBox input,int from,int to)
        {
            var end=Character(input,to);
            var pos=new IntPtr((end.Y<<16)|end.X);
            Popup.StartSelection(input.PointToScreen(Character(input,from)),true);
            try
            {
                Check(input.Capture,"Drag did not reach the edit control");
                SendMessage(input.Handle,0x200,new IntPtr(1),pos);
            }
            finally { SendMessage(input.Handle,0x202,IntPtr.Zero,pos); }
            Check(!input.Capture && input.SelectionStart==Math.Min(from,to) &&
                input.SelectionLength==Math.Abs(to-from),"Drag selected the wrong fragment");
        }
        private static void KeyPress(Keys keys)
        {
            using (var handoff=new Handoff(Popup,false))
            {
                FinishWithKey(keys);
                handoff.Verify();
            }
            Application.DoEvents();
            Check(Popup==null,"Still editing");
            pointer=Away;
        }
        private static void FinishWithKey(Keys keys)
        {
            if (keys==Keys.Enter)
            {
                var input=Popup.Controls["draft"];
                var message=Message.Create(input.Handle,0x100,(IntPtr)13,IntPtr.Zero);
                Check(input.PreProcessMessage(ref message),"Enter never reached the form");
            }
            else Check((bool)typeof(InlineEditor).GetMethod("ProcessCmdKey",Hidden).Invoke(Popup,
                new object[]{new Message(),keys}),"Unhandled shortcut");
        }
        private static Task<string> Synthetic(Rectangle box)
        {
            Check(active && box==region,"Attempted scan outside simulation");
            reads++;
            return Task.FromResult(frame);
        }
        private static void Read(bool once=false) { Call("Scan",region,once); }
        private static void Geometry()
        {
            foreach (int dpi in new[]{96,144,192,240,288})
            foreach (int left in new[]{0,-1920})
            foreach (int top in new[]{0,410,820})
            {
                var screen=new Rectangle(left,-110,1920,1040);
                var box=new Rectangle(left+30,screen.Top+top,800,195);
                var spot=InlineCaption.Place(box,screen,650*dpi/96,115*dpi/96,72*dpi/96);
                Check(!spot.IsEmpty && screen.Contains(spot) && !box.IntersectsWith(spot),"Unsafe placement");
                var cursor=new Point(spot.Right-1,spot.Top+1);
                var tip=OriginalTip.Place(cursor,screen,box,spot,480,88,58,6);
                Check(!tip.IsEmpty && screen.Contains(tip) && !box.IntersectsWith(tip) &&
                    !spot.IntersectsWith(tip),"Hover overlaps OCR or covers the caption");
                Check(OriginalTip.Place(box.Location,screen,box,spot,480,88,58,6).IsEmpty,
                    "Hover appeared away from the caption");
            }
            var full=new Rectangle(-800,80,800,540);
            Check(InlineCaption.Place(full,full,480,100,60).IsEmpty,"No-space fallback");
            var narrow=new Rectangle(-800,80,510,100);
            var tall=new Rectangle(-800,188,510,432);
            var side=OriginalTip.Place(narrow.Location,full,tall,narrow,260,104,72,8);
            Check(!side.IsEmpty && full.Contains(side) && !narrow.IntersectsWith(side) && !tall.IntersectsWith(side),
                "No room found next to the caption");
            Check(OriginalTip.Place(narrow.Location,full,tall,narrow,400,104,72,8).IsEmpty,"Unsafe overlap on small screens");
            Console.WriteLine("Placement passed: 100/150/200/250/300%, left and primary displays, top/center/bottom, no space.");
        }
        private static void Run()
        {
            Geometry();
            var work=Screen.PrimaryScreen.WorkingArea;
            board.FormBorderStyle=FormBorderStyle.None;
            board.StartPosition=FormStartPosition.Manual;
            board.Bounds=new Rectangle(work.Left+50,work.Top+work.Height*2/3,Math.Min(1350,work.Width-100),128);
            board.Show();
            region=Rectangle.Inflate(board.Bounds,-10,-10);
            app.AutoFolder=root;
            Check(Get<Button>("toggle").Text=="Select and start","No single-step recording option");
            Call("BindArea",new WindowArea(board.Handle),region);
            Call("RefreshButtons");
            Call("Toggle");
            Get<Timer>("timer").Stop();
            Get<Timer>("guard").Stop();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            Check(Get<bool>("running"),"Install a reader to run InlineTest");
            var log=Get<Recording>("recording");
            originalFile=log.FilePath;
            Read();
            Check(Card==null && log.Count==0,"Single frame recorded");
            Read();
            Check(Card.Displayed && Card.DisplayText==Source && log.Count==1,"Missing original");
            Picture(Card,"inline-source");
            Hover(false);
            int heldReads=reads;
            Read();
            Check(reads==heldReads && Card.Displayed,"Live scan while pointing at caption");
            var input=Click();
            Check(input.Text==Source && new Recording(log.FilePath,true).TranslatedCount==0,"Selection saved as translation");
            Point clickPoint=Popup.PointToClient(input.PointToScreen(Character(input,3)));
            Drag(input,1,5);
            Check(input.SelectedText==Source.Substring(1,4),"Wrong source fragment");
            Picture(Popup,"inline-fragment");
            Drag(input,6,2);
            KeyPress(Keys.Escape);
            Check(log.TranslatedCount==0 && Card.DisplayText==Source,"Unchanged close wrote text");
            var delayed=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(r=>delayed.Task));
            Read();
            Check(Get<bool>("reading"),"Expected pending scan");
            input=Click(clickPoint);
            Check(input.SelectionStart==3 && input.SelectionLength==0,"First click missed the original text");
            Picture(Popup,"inline-caret");
            input.SelectedText="!";
            Check(new Recording(log.FilePath,true).TranslationAt(0)==Source.Insert(3,"!"),"Insertion overwrote the source");
            SelectLine(input);
            input.SelectedText="Jak";
            Check(new Recording(log.FilePath,true).TranslationAt(0)=="Jak","First edit not on disk");
            delayed.SetResult("never save this");
            Application.DoEvents();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            int before=reads;
            Read(true);
            Call("PickChoice");
            Call("Guard");
            Check(Popup!=null && reads==before && log.Count==1 && input.Text=="Jak","Draft replaced by other frame");
            input.Text=Target;
            Picture(Popup,"inline-edit");
            clickPoint=Popup.PointToClient(input.PointToScreen(Character(input,4)));
            Check(new Recording(log.FilePath,true).TranslationAt(0)==Target,"Translation not persisted until commit");
            KeyPress(Keys.Enter);
            Check(Card.Displayed && Card.DisplayText==Target && log.SourceAt(0)==Source,"Original or caption lost");
            Picture(Card,"inline-translation");
            for (int attempt=0;attempt<3;attempt++)
            {
                var again=Click(clickPoint);
                Check(again.SelectionStart==4 && again.Text==Target,"Reopening moved the caret");
                KeyPress(Keys.Enter);
            }
            Click(clickPoint);
            active=false;
            Call("FinishInline",false);
            Check(Popup==null && !Card.Displayed,"Caption reappeared over another app");
            active=true;
            Read(); Read();
            Check(Card.Displayed && Card.DisplayText==Target,"Translation did not return after focus");
            frame="";
            Read();
            Check(Card.Displayed && Card.DisplayText==Target,"Single missed frame hid translation");
            Read();
            Check(!Card.Displayed,"Empty read retained old caption");
            frame="次の台詞";
            Read();
            Check(!Card.Displayed,"Unstable line shown");
            Read();
            Check(Card.DisplayText==frame && log.Count==2,"Wrong next line");
            frame=Source;
            Read(); Read();
            Hover(true);
            input=Click(clickPoint);
            Check(input.SelectionStart==4,"First click missed the existing translation");
            Check(input.Text==Target && log.Count==2,"Repeated source lost translation");
            Drag(input,4,11);
            input.SelectedText="ładnie";
            Check(new Recording(log.FilePath,true).TranslationAt(0)==Target.Remove(4,7).Insert(4,"ładnie"),
                "Changing one word overwrote the rest of the translation");
            input.Clear();
            Check(new Recording(log.FilePath,true).TranslatedCount==0,"Cleared translation was retained");
            input.Text=Target;
            KeyPress(Keys.Control|Keys.Enter);
            active=false;
            Call("Guard");
            Check(!Card.Displayed,"Visible outside recording");
            active=true;
            Read(true);
            Check(Card.Displayed && Card.DisplayText==Target,"No one-shot edit");
            input=Click();
            SelectLine(input);
            input.SelectedText="Tak";
            Check((bool)typeof(InlineEditor).GetMethod("ProcessCmdKey",Hidden).Invoke(Popup,
                new object[]{new Message(),Keys.Shift|Keys.Enter}),"Newline shortcut");
            input.SelectedText="だよ";
            string expected=input.Text;
            Check(expected=="Tak\r\nだよ","Unexpected multiline content");
            var bounds=Popup.Bounds;
            input.Text=new string('a',500)+"\r\nHello";
            input.SelectionStart=input.TextLength;
            input.ScrollToCaret();
            Check(Popup.Bounds==bounds && input.ClientRectangle.Contains(
                input.GetPositionFromCharIndex(input.TextLength-1)),"Long translation lost its caret or moved the caption");
            input.Text=expected;
            Call("Stop");
            Check(Popup==null && Card==null && new Recording(log.FilePath,true).TranslationAt(0)==expected,
                  "Pause lost translation");
            frame=Source;
            Call("Toggle");
            Get<Timer>("timer").Stop();
            Get<Timer>("guard").Stop();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            Read(true);
            input=Click();
            Check(input.Text==expected && input.ClientRectangle.Contains(Character(input,1)) &&
                input.ClientRectangle.Contains(Character(input,6)),"Reopened translation should show both lines");
            Drag(input,1,6);
            Check(input.SelectedText=="ak\r\nだ","Multiline selection lost characters");
            new Recording(log.FilePath,true).SetTranslation(0,"External version");
            input.Text="My draft";
            Application.DoEvents();
            Check(!Get<bool>("running") && Get<bool>("dirty") && Get<bool>("editing") && Popup==null &&
                Get<TextBox>("translation").Text=="My draft" && Get<Button>("export").Text=="Save copy" &&
                new Recording(log.FilePath,true).TranslationAt(0)=="External version","Failed to recover external conflict");
            string copy=Path.Combine(root,"recovered.ocr.json"), patch=Path.Combine(root,"proof.snocr");
            Call("Recover",copy);
            var fresh=new Recording(copy,true);
            fresh.ExportPatch(patch,true);
            Check(fresh.SourceAt(0)==Source && new Patch(patch).Lookup(Source)=="My draft" &&
                new Patch(patch).Lookup(frame+"!")==null && fresh.TranslatedCount==1,"Invalid patch");
            Console.WriteLine("Inline passed: stable, caret at click, drag in both directions, partial replacement, Ctrl+A, original, autosave, pause, stale, empty, repeat, clear, conflict, recovery and .snocr.");
            Console.WriteLine("In-place caption passed: hover, leave, nonactivation, same bounds, scrolling, tooltip exclusion.");
        }

        [STAThread] public static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            root=Path.Combine(Path.GetTempPath(),"sn-inline-"+Guid.NewGuid().ToString("N"));
            using (board=new Form())
            using (app=new MainForm((h,b,r)=>active && h==board.Handle && r==region,()=>Rectangle.Empty,
                cursor:()=>pointer))
            {
                try { app.Show(); Run(); return 0; }
                catch(Exception ex) { Console.WriteLine(ex.ToString()); return 1; }
                finally
                {
                    Get<Timer>("timer").Stop();
                    Call("Stop");
                    if (Directory.Exists(root))
                    {
                        if (originalFile!=null && Path.GetDirectoryName(originalFile)==root)
                            File.Delete(originalFile);
                        var recording=Get<Recording>("recording");
                        if (recording!=null && Path.GetDirectoryName(recording.FilePath)==root)
                            File.Delete(recording.FilePath);
                        File.Delete(Path.Combine(root,"proof.snocr"));
                        if (Directory.GetFileSystemEntries(root).Length==0) Directory.Delete(root);
                    }
                }
            }
        }
    }
}
