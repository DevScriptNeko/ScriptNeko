// SPDX-License-Identifier: GPL-3.0-only
// Only generated frames, temporary preferences and the fixture's own controls.
using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class CaptionTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance|BindingFlags.NonPublic;
        private const string Source="Meet me at the old lighthouse tonight.";
        private static readonly string Root=Path.Combine(Path.GetTempPath(),"sn-caption-"+Guid.NewGuid().ToString("N"));
        private static MainForm app;
        private static Rectangle region;
        private static int reads;
        [DllImport("user32.dll")]
        private static extern bool GetLayeredWindowAttributes(IntPtr handle,out uint key,out byte alpha,out uint flags);
        private static void CheckOutline(CaptureOutline ring)
        {
            Check(ring!=null && ring.Displayed && ring.Bounds.Contains(region) &&
                ring.Region.IsVisible(0,0) && !ring.Region.IsVisible(ring.RectangleToClient(region)),
                "Outline missing or inside OCR rectangle");
        }
        private static void VerifyOpacity(CaptionSurface window,int percent)
        {
            uint key,flags;
            byte alpha;
            Check(GetLayeredWindowAttributes(window.Handle,out key,out alpha,out flags) &&
                (flags&1)!=0 && (window.Opacity==1 || ((flags&2)!=0 && Math.Abs(alpha-window.Opacity*255)<=1)),
                "Unexpected native text opacity");
            byte shade=0;
            Check(window.Backdrop.Displayed &&
                GetLayeredWindowAttributes(window.Backdrop.Handle,out key,out shade,out flags) &&
                (flags&2)!=0 && Math.Abs(shade-percent*2.55)<=1,"Unexpected native background opacity");
            Console.WriteLine("{0}: background {1}% (alpha {2}), text alpha {3}",window.GetType().Name,percent,shade,alpha);
        }
        private static T Get<T>(string name) { return (T)typeof(MainForm).GetField(name,Hidden).GetValue(app); }
        private static void Call(string name,params object[] args) { typeof(MainForm).GetMethod(name,Hidden).Invoke(app,args); }
        private static void Check(bool ok,string detail) { if (!ok) throw new Exception(detail); }
        private static T Find<T>(Control owner,string name) where T:Control
        {
            return (T)owner.Controls.Find(name,true)[0];
        }
        private static void Mouse(Control c,string type,int x,int y)
        {
            c.GetType().GetMethod("OnMouse"+type,Hidden).Invoke(c,
                new object[]{new MouseEventArgs(MouseButtons.Left,1,x,y,0)});
        }
        private static void Render(Control c,string name)
        {
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")!="1") return;
            using (var picture=new Bitmap(c.ClientSize.Width,c.ClientSize.Height))
            {
                if (c is CaptionPanel)
                {
                    using (var g=Graphics.FromImage(picture)) g.Clear(c.BackColor);
                    foreach (Control child in c.Controls) child.DrawToBitmap(picture,child.Bounds);
                }
                else c.DrawToBitmap(picture,c.ClientRectangle);
                picture.Save(Path.Combine(Path.GetTempPath(),"caption-"+name+".png"));
            }
        }

        private static void Geometry()
        {
            int cases=0;
            foreach (int left in new[]{-2560,0})
            foreach (int dpi in new[]{96,144,192,240,288})
            foreach (int width in new[]{800,1280,1920,2560})
            {
                var work=new Rectangle(left,-110,width,width*9/16);
                var scan=new Rectangle(left+width/5,work.Top+work.Height/2,width*3/5,work.Height/6);
                int w=Math.Min(width,360*dpi/96),h=Math.Min(work.Height/4,80*dpi/96);
                for (int i=-1;i<=5;i++)
                for (int j=-1;j<=5;j++)
                {
                    var requested=new Rectangle(left+width*i/4,work.Top+work.Height*j/4,w,h);
                    var fit=CaptionPosition.Constrain(requested,work,scan);
                    Check(!fit.IsEmpty && work.Contains(fit) && !fit.IntersectsWith(scan),"Drag crossed input or display");
                    var pos=new CaptionPosition();
                    pos.Remember(fit,work);
                    Check(pos.Restore(requested,work,scan)==fit,"Position changed on next line");
                    var other=new Rectangle(50,80,width*2,width);
                    var next=pos.Restore(requested,other,Rectangle.Empty);
                    Check(other.Contains(next),"Moved off another monitor");
                    cases++;
                }
            }
            var screen=new Rectangle(0,0,800,600);
            Check(CaptionPosition.Constrain(new Rectangle(0,0,80,40),screen,screen).IsEmpty,"Overlapping fallback");
            Check(new CaptionPosition(11000,0).Pinned==false,"Bad position");
            Console.WriteLine("Position: {0} cases at 100/150/200/250/300%, edges, negative origins, protected OCR and resolution changes.",cases);
        }

        private static void Store()
        {
            var a=new CaptionAppearance();
            a.Load(Root);
            Check(!a.Position.Pinned && a.Style.Points==14 && !Directory.Exists(Root),"Created settings on load");
            a.Position.Remember(new Rectangle(80,60,200,100),new Rectangle(0,0,1000,700));
            a.Style=new CaptionStyle("Arial",21,64,2,34,93);
            a.Save();
            var b=new CaptionAppearance();
            b.Load(Root);
            Check(b.Style.Family=="Arial" && b.Style.Points==21 && b.Style.Opacity==64 && b.Style.Palette==2 &&
                b.Style.BackgroundOpacity==34 && b.Style.TextOpacity==93 &&
                b.Position.X==1000 && b.Position.Y==1000 && !a.Unsaved,"Lost appearance on restart");
            var path=Path.Combine(Root,CaptionAppearance.Filename);
            File.WriteAllBytes(path,new byte[]{1,17,93,2,0,0,0,0,65,114,105,97,108});
            b.Load(Root);
            Check(b.Style.Family=="Arial" && b.Style.Points==17 && b.Style.Opacity==93 &&
                b.Style.BackgroundOpacity==75 && b.Style.TextOpacity==100 && b.Position.Pinned,"v1 migration");
            foreach (var bytes in new[]{new byte[0],new byte[500],new byte[]{1,17,50,2,0,0,0,0,255},
                new byte[]{1,9,50,2,0,0,0,0,65},new byte[]{1,17,0,2,0,0,0,0,65}})
            {
                File.WriteAllBytes(path,bytes);
                b.Load(Root);
                Check(!b.Position.Pinned && b.Style.Points==14 && b.Style.Family=="Segoe UI" && b.Style.Opacity==100 &&
                    File.ReadAllBytes(path).Length==bytes.Length,"Invalid settings not isolated");
            }
            b.Save();
            Console.WriteLine("Saved font, size, palette, opacity and position. Corrupt and missing preferences handled.");
        }

        private static void Panel(bool polish)
        {
            using (var dialog=new CaptionPanel(new CaptionStyle(),polish))
            {
                dialog.Show();
                Application.DoEvents();
                var work=Screen.FromControl(dialog).WorkingArea;
                Check(work.Contains(dialog.Bounds),"Off-screen settings");
                foreach (string button in new[]{"apply","cancel","defaults"})
                {
                    var action=Find<Button>(dialog,button);
                    Check(action.Visible && action.Parent.ClientRectangle.Contains(action.Bounds) &&
                        dialog.ClientRectangle.Contains(dialog.RectangleToClient(action.RectangleToScreen(action.ClientRectangle))),
                        "Clipped action: "+button);
                }
                Find<ComboBox>(dialog,"family").SelectedItem="Arial";
                Find<NumericUpDown>(dialog,"points").Value=22;
                Find<TrackBar>(dialog,"opacitySlider").Value=65;
                Find<TrackBar>(dialog,"backgroundOpacitySlider").Value=52;
                Find<TrackBar>(dialog,"textOpacitySlider").Value=96;
                Find<ComboBox>(dialog,"palette").SelectedIndex=2;
                Check(dialog.Style.Family=="Arial" && dialog.Style.Points==22 && dialog.Style.Opacity==65 &&
                    dialog.Style.Palette==2 && Find<NumericUpDown>(dialog,"opacity").Value==65 &&
                    dialog.Style.BackgroundOpacity==52 && dialog.Style.TextOpacity==96,"Live preview");
                Render(dialog,polish ? "style-pl" : "style-en");
                Find<Button>(dialog,"defaults").PerformClick();
                Check(dialog.Style.Points==14 && dialog.Style.Opacity==100 && dialog.Style.Palette==0 &&
                    dialog.Style.BackgroundOpacity==75 && dialog.Style.TextOpacity==100 &&
                    Find<CheckBox>(dialog,"resetPosition").Checked,"Defaults");
                Find<Button>(dialog,"apply").PerformClick();
                Check(dialog.DialogResult==DialogResult.OK && dialog.ResetPosition,"Apply");
            }
        }
        private static void Settings(Action open,bool cancel,int pointSize,int alpha,int palette,bool reset=false,
            int background=100,int text=100)
        {
            Exception failure=null;
            bool shown=false;
            int before=reads;
            using (var timer=new Timer { Interval=45 })
            {
                timer.Tick+=delegate {
                    var form=Form.ActiveForm as CaptionPanel;
                    if (form==null)
                        foreach (Form f in Application.OpenForms) if (f is CaptionPanel) form=(CaptionPanel)f;
                    if (form==null) return;
                    timer.Stop();
                    shown=true;
                    try
                    {
                        Call("Guard");
                        Call("Scan",region,false);
                        Check(Get<bool>("choosingStyle") && reads==before,"Read while choosing style");
                        Find<ComboBox>(form,"family").SelectedItem="Arial";
                        Find<NumericUpDown>(form,"points").Value=pointSize;
                        Find<NumericUpDown>(form,"opacity").Value=alpha;
                        Find<NumericUpDown>(form,"backgroundOpacity").Value=background;
                        Find<NumericUpDown>(form,"textOpacity").Value=text;
                        Find<ComboBox>(form,"palette").SelectedIndex=palette;
                        Find<CheckBox>(form,"resetPosition").Checked=reset;
                        Find<Button>(form,cancel ? "cancel" : "apply").PerformClick();
                    }
                    catch (Exception ex) { failure=ex; form.DialogResult=DialogResult.Cancel; }
                };
                timer.Start();
                open();
                Application.DoEvents();
                timer.Stop();
            }
            if (failure!=null) throw failure;
            Check(shown && !Get<bool>("choosingStyle") && Get<bool>("running"),"Settings did not return");
        }
        private static void Live(Form board)
        {
            var work=Screen.PrimaryScreen.WorkingArea;
            board.FormBorderStyle=FormBorderStyle.None;
            board.StartPosition=FormStartPosition.Manual;
            board.Bounds=new Rectangle(work.Left+50,work.Top+work.Height*2/3,Math.Min(1350,work.Width-100),128);
            board.Show();
            region=Rectangle.Inflate(board.Bounds,-10,-10);
            app.AutoFolder=Root;
            var prefs=Get<CaptionAppearance>("appearance");
            prefs.Load(Root);
            Call("BindArea",new WindowArea(board.Handle),region);
            Call("RefreshButtons");
            Call("Toggle");
            Get<Timer>("timer").Stop();
            Get<Timer>("guard").Stop();
            using (var competing=SingleInstance.Claim(board.Handle))
                Check(competing==null,"Another overlay could acquire the same board");
            using (var other=SingleInstance.Claim(app.Handle))
                Check(other!=null,"Independent source blocked");
            typeof(MainForm).GetField("scan",Hidden).SetValue(app,new Func<Rectangle,Task<string>>(box=>{
                Check(box==region,"Unexpected scan area");
                reads++;
                return Task.FromResult(Source);
            }));
            Call("Scan",region,false); Call("Scan",region,false);
            var card=Get<InlineCaption>("inlineCaption");
            Check(card!=null && card.Displayed,"No caption");
            var original=card.Bounds;
            var handle=card.Handle;
            var hit=card.AppearanceBox;
            int x=hit.Top+12,y=hit.Top+hit.Height/2;
            Mouse(card,"Down",x,y);
            Mouse(card,"Move",x+90,y-64);
            var outline=card.Outline;
            CheckOutline(outline);
            int held=reads;
            Call("Scan",region,false);
            Check(held==reads,"Read while dragging");
            Mouse(card,"Up",x,y);
            Check(outline.IsDisposed && card.Outline==null,"Leftover capture frame");
            Check(card.Displayed && card.Handle==handle && Get<InlineCaption>("inlineCaption")==card,
                "Preview was replaced while moving");
            Check(!card.Dragging && prefs.Position.Pinned && card.Top==original.Top-64 &&
                card.Left==Math.Min(original.Left+90,work.Right-card.Width) && !card.Bounds.IntersectsWith(region) &&
                Get<InlineEditor>("inlineEdit")==null,"Caption drag or activation");
            var saved=new CaptionAppearance();
            saved.Load(Root);
            Check(saved.Position.Pinned && saved.Position.Restore(original,work,region)==card.Bounds,"Caption position not saved");
            Action menu=()=>Mouse(card,"Down",hit.Left+10,hit.Top+10);
            Settings(menu,true,21,72,2);
            Check(prefs.Style.Opacity==100 && card.Displayed,"Cancel changed style or hid preview");
            Settings(menu,false,21,72,2,false,100,72);
            Check(card.Displayed && card.Font.Name=="Arial" && card.ForeColor==prefs.Style.Ink &&
                Math.Abs(card.Opacity-.72)<.01 && !card.Bounds.IntersectsWith(region),"Caption style not applied");
            VerifyOpacity(card,72);
            Render(card,"custom");
            Mouse(card,"Down",card.Width/3,card.Height*2/3);
            Application.DoEvents();
            var popup=Get<InlineEditor>("inlineEdit");
            Check(popup!=null && popup.Bounds==card.Bounds && !card.Displayed,"No aligned editor");
            var draft=Find<TextBox>(popup,"draft");
            Check(draft.Font.Name=="Arial" && draft.Font.Height==card.Font.Height && draft.SelectionLength==0 &&
                Math.Abs(popup.Opacity-.72)<.01,"Editor did not inherit caption style");
            VerifyOpacity(popup,72);
            draft.Select(5,2);
            draft.SelectedText="us";
            draft.Select(5,2);
            var grip=Find<Label>(popup,"grip");
            var editHandle=popup.Handle;
            var hint=(OriginalTip)typeof(InlineEditor).GetField("hint",Hidden).GetValue(popup);
            var spot=popup.Bounds;
            Mouse(grip,"Down",10,8);
            Mouse(grip,"Move",60,-40);
            outline=popup.Outline;
            CheckOutline(outline);
            Check(!card.Displayed && popup.Visible && popup.Handle==editHandle && !hint.Displayed,
                "More than one caption while moving the editor");
            Mouse(grip,"Up",10,8);
            Check(outline.IsDisposed && popup.Outline==null,"Leftover editor capture frame");
            app.RestoreSession();
            Check(!card.Displayed && popup.Visible && popup.Handle==editHandle && !hint.Displayed &&
                Get<InlineEditor>("inlineEdit")==popup,"Restoring during edit left a second caption");
            Check(popup.Top==spot.Top-48 && draft.SelectedText=="us" && !popup.Bounds.IntersectsWith(region),"Drag lost draft");
            var dragged=popup.Bounds;
            Settings(()=>Find<Button>(popup,"appearance").PerformClick(),true,16,85,3,true);
            Check(draft.SelectedText=="us" && popup.Bounds==dragged && prefs.Position.Pinned &&
                prefs.Style.Opacity==72,"Cancel disturbed a draft");
            Settings(()=>Find<Button>(popup,"appearance").PerformClick(),false,16,85,3,false,100,85);
            Check(Get<InlineEditor>("inlineEdit")==popup && draft.SelectedText=="us" && draft.BackColor==Color.White &&
                draft.ForeColor==Color.Black && Math.Abs(popup.Opacity-.85)<.01 && draft.Text==Source.Replace("me ","us "),
                "Changing style lost draft or selection");
            VerifyOpacity(popup,85);
            Render(popup,"editor");
            var log=Get<Recording>("recording");
            Check(new Recording(log.FilePath,true).TranslationAt(0)==draft.Text,"Draft not saved");
            var changed=popup.Bounds;
            Call("FinishInline",false);
            Check(popup.IsDisposed && card.Displayed && card.Handle==handle,"Orphaned editor or duplicate preview");
            Console.WriteLine("Editor {0} caption {1}, displayed={2}, alpha={3}, same text={4}",changed,
                card.Bounds,card.Displayed,card.Opacity,card.DisplayText==Source.Replace("me ","us "));
            Check(card.Displayed && card.Bounds==changed && card.DisplayText==Source.Replace("me ","us ") &&
                Math.Abs(card.Opacity-.85)<.01,"Caption failed to inherit style from editor");
            VerifyOpacity(card,85);
            Settings(menu,false,14,100,0,true);
            saved.Load(Root);
            Check(!saved.Position.Pinned && card.Displayed && card.Opacity==1,"Automatic placement not restored");
            Call("Stop");
            using (var resumed=SingleInstance.Claim(board.Handle))
                Check(resumed!=null && card.IsDisposed,"Source or caption left behind when paused");
            Console.WriteLine("Only one caption during moves, activation and save. Exclusive source until pause.");
            Console.WriteLine("Active recorder: move, hold, reopen position, cancel, apply, edit, move editor, restyle, save, reset passed.");
        }
        [STAThread] public static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            using (var board=new Form())
            using (app=new MainForm((h,b,r)=>h==board.Handle && r==region,()=>Rectangle.Empty,
                foreground:(h,c)=>h==board.Handle,cursor:()=>new Point(-99999,-99999)))
            {
                try
                {
                    Geometry(); Store(); Panel(true); Panel(false); app.Show(); Live(board);
                    Console.WriteLine("CaptionTest passed.");
                    return 0;
                }
                catch(Exception ex) { Console.WriteLine(ex); return 1; }
                finally
                {
                    var recording=Get<Recording>("recording");
                    Call("Stop");
                    if (recording!=null && Path.GetDirectoryName(recording.FilePath)==Root) File.Delete(recording.FilePath);
                    if (Directory.Exists(Root))
                    {
                        File.Delete(Path.Combine(Root,CaptionAppearance.Filename));
                        if (Directory.GetFileSystemEntries(Root).Length==0) Directory.Delete(Root);
                    }
                }
            }
        }
    }
}
