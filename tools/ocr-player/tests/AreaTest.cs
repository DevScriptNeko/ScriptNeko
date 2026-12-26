// SPDX-License-Identifier: GPL-3.0-only
// Test-only windows. No desktop capture, injected keyboard input or game files.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class AreaTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private static MainForm app;
        private static Form board;
        private static Rectangle dialog,menu,other,pick;
        private static bool focused=true,covered,tip;
        private static int reads;
        private static string frame="最初の台詞";
        private static readonly string root=Path.Combine(Path.GetTempPath(),"sn-areas-"+Guid.NewGuid().ToString("N"));
        private static T Get<T>(string name) { return (T)typeof(MainForm).GetField(name,Hidden).GetValue(app); }
        private static void Put(string name,object value) { typeof(MainForm).GetField(name,Hidden).SetValue(app,value); }
        private static void Call(string name,params object[] args) { typeof(MainForm).GetMethod(name,Hidden).Invoke(app,args); }
        private static void Check(bool ok,string detail) { if (!ok) throw new Exception(detail); }
        private static InlineCaption Card { get { return Get<InlineCaption>("inlineCaption"); } }
        private static Rectangle Area { get { return Get<Rectangle>("region"); } }
        private static int Count { get { return Get<List<Rectangle>>("sessionAreas").Count; } }
        private static void Read() { Call("Scan",Area,false); }
        private static Task<string> Synthetic(Rectangle r)
        {
            Check(focused && board.Bounds.Contains(r),"Read outside synthetic target");
            reads++;
            return Task.FromResult(frame);
        }
        private static void Hotkey(string name)
        {
            var id=(int)typeof(MainForm).GetField(name,BindingFlags.Static|BindingFlags.NonPublic).GetRawConstantValue();
            Call("WndProc",Message.Create(app.Handle,0x312,(IntPtr)id,IntPtr.Zero));
        }
        private static void Start()
        {
            Call("Toggle");
            Get<Timer>("timer").Stop();
            Get<Timer>("guard").Stop();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            Check(Get<bool>("running"),"Install a reader to run AreaTest");
            // Do not depend on other programs releasing their global shortcuts.
            foreach (var key in new[]{"addRegistered","nextRegistered","choiceRegistered"})
                if (!Get<bool>(key)) Put(key,true);
        }
        private static void Hover(bool over)
        {
            if (over) typeof(InlineCaption).GetMethod("OnMouseMove",Hidden).Invoke(Card,
                new object[]{new MouseEventArgs(MouseButtons.None,0,Card.Width/2,Card.Height/2,0)});
            else typeof(InlineCaption).GetMethod("OnMouseLeave",Hidden).Invoke(Card,new object[]{EventArgs.Empty});
        }
        private static void Mark(Rectangle box) { pick=box; Hotkey("AddAreaId"); }
        private static void Next() { Hotkey("NextAreaId"); }
        private static void PickerCheck(Point start,Point end,Rectangle expected,int limit=8)
        {
            using (var popup=new Picker(new[]{dialog,menu},menu,limit))
            {
                popup.Bounds=SystemInformation.VirtualScreen;
                typeof(Picker).GetField("origin",Hidden).SetValue(popup,popup.PointToClient(start));
                typeof(Picker).GetField("selecting",Hidden).SetValue(popup,true);
                var pt=popup.PointToClient(end);
                typeof(Picker).GetMethod("OnMouseUp",Hidden).Invoke(popup,
                    new object[]{new MouseEventArgs(MouseButtons.Left,1,pt.X,pt.Y,0)});
                Check(popup.RegionChosen==expected,"Picker chose "+popup.RegionChosen+" expected "+expected);
            }
        }
        private static void Run()
        {
            var work=Screen.PrimaryScreen.WorkingArea;
            var screen=new Rectangle(-1280,-120,1280,720);
            var top=new Rectangle(-1120,-110,600,92);
            var low=new Rectangle(-1060,472,850,122);
            foreach (var first in new[]{top,low})
            {
                var between=InlineCaption.PlaceBetween(first,first==top ? low : top,screen,900,201,125);
                Check(!between.IsEmpty && screen.Contains(between) && !between.IntersectsWith(top) &&
                    !between.IntersectsWith(low),"Cannot edit choice between upper and lower areas");
            }
            Check(InlineCaption.PlaceBetween(top,top,screen,600,201,125).IsEmpty,"Overlapping areas have no gap");
            board.FormBorderStyle=FormBorderStyle.None;
            board.StartPosition=FormStartPosition.Manual;
            board.Bounds=new Rectangle(work.Left+30,work.Top+work.Height/4,Math.Min(1200,work.Width-60),
                Math.Min(650,work.Height/2));
            board.Show();
            dialog=new Rectangle(board.Left+12,board.Bottom-68,board.Width-24,54);
            menu=new Rectangle(board.Left+44,board.Top+14,board.Width-88,50);
            other=new Rectangle(board.Left+44,menu.Bottom+4,board.Width-88,50);
            var point=new Point(dialog.Left+10,dialog.Top+10);
            PickerCheck(point,point,dialog);
            var end=new Point(other.Right,other.Bottom);
            PickerCheck(end,other.Location,other);
            PickerCheck(end,other.Location,Rectangle.Empty,2);
            app.AutoFolder=root;
            Call("BindArea",new WindowArea(board.Handle),dialog);
            Call("RefreshButtons");
            Start();
            Read(); Read();
            var log=Get<Recording>("recording");
            string original=frame;
            frame=""; Read();
            Check(Card.Displayed && Card.Source==original && log.Count==1,"Single blank hid original");
            frame=original+"-"; Read();
            Check(Card.Displayed && Card.Source==original && log.Count==1,"Highlight hid previous line");
            frame=original; Read();
            Check(Card.Displayed && Card.Source==original && log.Count==1,"Removing highlight caused flicker");
            var hit=Card.Bounds;
            Check(Card.HoldsPointer(new Point(hit.Left+10,hit.Bottom+4)),"Lost line crossing gap");
            Check(Card.HoldsPointer(new Point(hit.Left+10,hit.Top+5)),"Lost line before WM_MOUSEMOVE");
            var stale=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(box=>stale.Task));
            Read();
            tip=true; Call("Guard");
            stale.SetResult("never record behind a tooltip");
            Application.DoEvents();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            int calls=reads; Read();
            Check(Card.Displayed && Card.Source==original && reads==calls && log.Count==1,
                "Popup caused capture or removed saved text");
            typeof(InlineCaption).GetMethod("OnMouseDown",Hidden).Invoke(Card,
                new object[]{new MouseEventArgs(MouseButtons.Left,1,3,3,0)});
            typeof(InlineCaption).GetMethod("OnMouseUp",Hidden).Invoke(Card,
                new object[]{new MouseEventArgs(MouseButtons.Left,1,3,3,0)});
            Check(Get<InlineEditor>("inlineEdit")!=null,"Covered pixels blocked editing a saved line");
            Call("FinishInline",false);
            Check(Card.Displayed && Card.Source==original,"Closing editor lost saved line");
            tip=false;
            Console.WriteLine("PASS: row highlight before mouse enter, crossing the gap, covered pixels, click during occlusion.");
            var delayed=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(box=>delayed.Task));
            Read();
            Check(Get<bool>("reading"),"Expected pending read");
            Hover(true);
            delayed.SetResult("");
            Application.DoEvents();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            int before=reads;
            frame=""; Read();
            frame="unexpected"; Read(); Read();
            Put("clearAfter",1L); Call("Guard");
            Check(Card.Displayed && Card.Source==original && log.Count==1 && reads==before &&
                Get<long>("clearAfter")>1,"Caption disappeared or changed on hover");
            Hover(false);
            Put("clearAfter",1L); Call("Guard");
            Check(!Card.Displayed && Get<long>("clearAfter")==0,"Timeout did not resume after hover");
            Read(); Read();
            Hover(true); focused=false; Call("Guard");
            Check(!Card.Displayed && !Card.Hovered,"Caption retained after focus loss");
            Mark(menu); Check(Area==dialog && Count==1,"Inactive game accepted new area");
            focused=true;
            Mark(Rectangle.Empty); Mark(new Rectangle(board.Right+5,board.Top,90,35));
            Mark(new Rectangle(board.Left+10,board.Top+22,8,2));
            Check(Area==dialog && Count==1,"Invalid rectangle replaced original area");
            covered=true;
            Mark(menu);
            var timeout=DateTime.UtcNow.AddSeconds(3);
            while (Get<bool>("pickingChoice") && DateTime.UtcNow<timeout) { Application.DoEvents(); System.Threading.Thread.Sleep(10); }
            Check(Area==dialog && Count==1 && !Get<bool>("pickingChoice"),"Covered area accepted");
            covered=false;
            delayed=new TaskCompletionSource<string>();
            Put("scan",new Func<Rectangle,Task<string>>(box=>delayed.Task));
            Read(); Mark(menu);
            Check(Area==menu && Count==2 && !Card.Displayed,"No switch to second area");
            delayed.SetResult("never save this");
            Application.DoEvents();
            Put("scan",new Func<Rectangle,Task<string>>(Synthetic));
            Check(log.IndexOf("never save this")<0 && !Get<bool>("reading"),"Stale read recorded");
            frame="右へ";
            Read();
            Check(!Card.Displayed,"Earlier stability carried to other box");
            Read();
            Check(Card.Displayed && Card.Source==frame && !Card.Bounds.IntersectsWith(menu),"Wrong new caption");
            typeof(InlineCaption).GetMethod("OnMouseDown",Hidden).Invoke(Card,
                new object[]{new MouseEventArgs(MouseButtons.Left,1,3,3,0)});
            typeof(InlineCaption).GetMethod("OnMouseUp",Hidden).Invoke(Card,
                new object[]{new MouseEventArgs(MouseButtons.Left,1,3,3,0)});
            var popup=Get<InlineEditor>("inlineEdit");
            Check(popup!=null,"Click did not open choice");
            var input=(TextBox)popup.Controls["draft"];
            Check(input.SelectionLength==0 && input.SelectionStart==0,"Header click selected the choice");
            input.SelectAll();
            input.SelectedText="W prawo";
            Next(); Mark(other);
            Check(Area==menu && Count==2 && Get<InlineEditor>("inlineEdit")==popup,"Switched while editing");
            Call("FinishInline",false);
            Next(); Check(Area==dialog && !Card.Displayed,"Did not return to dialogue");
            Mark(menu); Mark(other); Mark(menu);
            Check(Count==3 && Area==menu,"Duplicate rectangle added");
            Next(); Check(Area==other,"Rotation lost third area");
            Next(); Check(Area==dialog,"Rotation did not wrap");
            pick=menu;
            Hotkey("ChoiceId");
            Check(Area==dialog && Count==3 && Card.Displayed && Card.DisplayText=="W prawo","F6 replaced area");
            Hover(true); Put("clearAfter",1L); Call("Guard");
            Check(Card.Displayed && Card.DisplayText=="W prawo","Temporary choice expired on hover");
            Next();
            Check(Area==menu && !Card.Displayed && Get<long>("clearAfter")==0,"Old choice covered new area");
            Call("Stop");
            Check(!Get<bool>("nextRegistered") && !Get<bool>("addRegistered"),"Leaked shortcuts");
            Start(); Check(Count==3 && Area==menu,"Resume discarded alternate areas");
            Call("Stop");
            string patch=Path.Combine(root,"areas.snocr");
            var fresh=new Recording(log.FilePath,true);
            fresh.ExportPatch(patch,true);
            Check(new Patch(patch).Lookup(frame)=="W prawo","Lost choice on export");
            Call("Mode",true); Call("OpenPatch",patch); Call("RefreshButtons");
            Start();
            Read(); Read();
            Check(Get<Subtitle>("caption").Displayed && Card==null,"Player did not show match");
            Next();
            Check(Area==other && !Get<Subtitle>("caption").Displayed,"Old subtitle visible in new box");
            for (int i=0;i<8;i++) Mark(new Rectangle(board.Left+5+i,board.Top+5,110,55));
            Check(Count==8,"Area cap");
            Mark(dialog); Check(Area==dialog,"Cannot select a previous area at limit");
            Call("Stop");
            Call("BindArea",new WindowArea(board.Handle),other);
            Check(Count==1 && Area==other,"Reselect retained stale coordinates");
            Start(); Mark(menu);
            board.Left+=1;
            Call("Guard");
            Check(Count==0 && Area.IsEmpty && !Get<bool>("running"),"Moved game retained areas");
            Check(new Recording(log.FilePath,true).Count==fresh.Count && new Patch(patch).Lookup(frame)=="W prawo",
                "Playback changed recording or patch");
            Console.WriteLine("PASS: delayed OCR, blank, changed frame, hover, leave, timeout and focus loss.");
            Console.WriteLine("PASS: picker, add, direct switch, cycle, cancel, covered, stale, edit, F6, pause, eight areas, resize.");
            Console.WriteLine("PASS: choice translation on disk, fresh patch, read-only playback and old subtitle cleared.");
        }
        [STAThread] public static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (board=new Form())
            using (app=new MainForm((h,b,r)=>focused && h==board.Handle && board.Bounds.Contains(r) &&
                !tip && !(covered && r==menu),()=>pick,false,(h,c)=>focused && h==board.Handle))
            {
                int exit=1;
                app.Shown+=delegate
                {
                    try { Run(); exit=0; }
                    catch(Exception ex) { Console.WriteLine(ex); }
                    finally { app.Close(); }
                };
                Application.Run(app);
                foreach (string file in new[]{Get<Recording>("recording")?.FilePath,Path.Combine(root,"areas.snocr")})
                    if (file!=null && Path.GetDirectoryName(file)==root) File.Delete(file);
                if (Directory.Exists(root) && Directory.GetFileSystemEntries(root).Length==0) Directory.Delete(root);
                return exit;
            }
        }
    }
}
