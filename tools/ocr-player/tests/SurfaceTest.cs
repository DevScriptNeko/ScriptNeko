// SPDX-License-Identifier: GPL-3.0-only
// Only synthetic controls, text and messages addressed to this test's HWNDs.
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.Windows.Forms;
namespace ScriptNeko.Ocr
{
    internal static class SurfaceTest
    {
        [DllImport("user32.dll")] private static extern IntPtr WindowFromPoint(Point p);
        [DllImport("user32.dll")] private static extern IntPtr SendMessage(IntPtr h,int id,IntPtr button,IntPtr pos);
        private const string Source="Meet me at the old lighthouse tonight.";
        private static Point away=new Point(-4500,-4500), cursor=away;
        private static Rectangle area;
        private static Form board;
        private static void Check(bool ok,string detail) { if (!ok) throw new Exception(detail); }
        private static void WaitFor(Func<bool> done,string reason)
        {
            var clock=Stopwatch.StartNew();
            while (!done() && clock.ElapsedMilliseconds<2500)
            {
                Application.DoEvents();
                System.Threading.Thread.Sleep(10);
            }
            Check(done(),reason);
        }
        private static void Send(Control c,int id,Point screen)
        {
            var xy=c.PointToClient(screen);
            SendMessage(c.Handle,id,new IntPtr(id==0x201?1:0),new IntPtr((xy.X&65535)|(xy.Y<<16)));
        }
        private static void Hover(CaptionSurface c,bool inside)
        {
            var bounds=c.Bounds;
            cursor=inside ? new Point(bounds.Right-26,bounds.Bottom-14) : away;
            c.WatchPointer(cursor);
            WaitFor(()=>inside ? c.HeaderOpen && c.HiddenHeight==0 : !c.HeaderOpen &&
                c.HiddenHeight==c.HeaderHeight && c.Backdrop.Top-c.Top==c.HiddenHeight,"Header did not move");
            Check(c.Bounds==bounds && c.Backdrop.Bottom==bounds.Bottom && c.Backdrop.Width==bounds.Width &&
                c.Backdrop.Left==bounds.Left,"Text moved or backdrop misaligned");
        }
        private static void Hit(CaptionSurface surface,Point screen)
        {
            IntPtr hit=WindowFromPoint(screen);
            Check(hit==surface.Backdrop.Handle,"Blank space leaked to another window or backdrop not clickable");
            Send(surface.Backdrop,0x201,screen);
            if (!surface.Backdrop.IsDisposed && surface.Backdrop.Displayed) Send(surface.Backdrop,0x202,screen);
        }

        private static void Exercise(string path)
        {
            var log=new Recording(path,false);
            log.Add(Source);
            var style=new CaptionAppearance();
            style.Style=new CaptionStyle("Segoe UI",15,100,0,34,100);
            bool tapped=false;
            using(var card=new InlineCaption(style,(sender,point)=>tapped=true,w=>{}))
            {
                card.Pointer=()=>cursor;
                bool ok=card.Present(log,0,area,board.Handle,area,false);
                Check(ok && card.Displayed && card.Backdrop.Displayed && !card.HeaderOpen && card.HiddenHeight>0,
                    "Preview not initially collapsed");
                int height=card.HiddenHeight;
                var textPoint=new Point(card.Right-18,card.Bottom-17);
                Check(WindowFromPoint(new Point(card.Left+23,card.Top+4))==board.Handle,"Hidden area caught mouse");
                Check(card.Opacity==1 && Math.Abs(card.Backdrop.Opacity-0.34)<0.005,"Text and background opacity coupled");
                Hover(card,true);
                Check(card.Backdrop.Bounds==card.Bounds && card.Region==null,"Header revealed incompletely");
                Hover(card,false);
                WaitFor(()=>card.HiddenHeight==height,"Preview not fully closed");
                Hit(card,textPoint);
                Check(tapped,"Blank click missed");
                var start=card.Bounds;
                style.Style=new CaptionStyle("Segoe UI",15,100,0,0,100);
                Check(card.Present(log,0,area,board.Handle,area,false),"No clear card");
                Check(card.Backdrop.Opacity>0 && card.Backdrop.Opacity<=1.0/255,"Transparent click target lost");
                tapped=false;
                Hit(card,textPoint);
                Check(tapped,"Clear preview cannot be clicked");
                card.Clear();
                Check(!card.Backdrop.Displayed,"Stale backdrop");
                using(var popup=new InlineEditor(start,area,area,card.ScaleFactor,false,style,w=>{},
                    Source,"",s=>{},b=>{}))
                {
                    popup.Pointer=()=>cursor;
                    popup.Show();
                    WaitFor(()=>popup.Visible && popup.Backdrop.Displayed,"Editor absent");
                    var draft=(TextBox)popup.Controls["draft"];
                    Point baseline=draft.PointToScreen(draft.GetPositionFromCharIndex(0));
                    Hover(popup,true);
                    Hover(popup,false);
                    WaitFor(()=>popup.HiddenHeight==height,"Editor did not close header");
                    Check(baseline==draft.PointToScreen(draft.GetPositionFromCharIndex(0)),"Shifted baseline");
                    var whitespace=draft.PointToScreen(new Point(draft.Width-8,draft.Height-4));
                    Hit(popup,whitespace);
                    if (draft.Capture) Send(draft,0x202,whitespace);
                    Check(draft.SelectionLength==0 && draft.SelectionStart>0,"Clear editor did not place caret");
                    Check(popup.Opacity==1 && popup.Backdrop.Opacity<=1.0/255,"Editor not transparent");
                    style.Style=new CaptionStyle("Segoe UI",15,100,0,34,100);
                    popup.Restyle();
                    draft.Select(5,2);
                    Hover(popup,true);
                    Check(draft.SelectedText=="me","Hover lost selection");
                    Check(popup.Opacity==1 && Math.Abs(popup.Backdrop.Opacity-0.34)<0.005,"Editor opacity mismatch");
                    var press=new Point(popup.Left+draft.Left/2,popup.Top+8);
                    Check(WindowFromPoint(press)==popup.Backdrop.Handle,"Header gap not clickable");
                    Send(popup.Backdrop,0x201,press);
                    Send(popup,0x200,new Point(press.X+52,press.Y-56));
                    Check(popup.Outline!=null && popup.Outline.Displayed && popup.Backdrop.Bounds==popup.Bounds,
                        "Drag lost outline or background");
                    Send(popup,0x202,press);
                    Check(!popup.MovingCaption && popup.Outline==null && draft.SelectedText=="me","Drop lost input");
                    var shade=popup.Backdrop;
                    popup.Close();
                    Check(shade.IsDisposed,"Orphan layer");
                }
            }
        }
        [STAThread] public static int Main()
        {
            string path=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".ocr.json");
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (board=new Form())
            {
                try
                {
                    var work=Screen.PrimaryScreen.WorkingArea;
                    board.StartPosition=FormStartPosition.Manual;
                    board.FormBorderStyle=FormBorderStyle.None;
                    board.TopMost=true;
                    board.Bounds=new Rectangle(work.Left+15,work.Top+16,Math.Min(1710,work.Width-30),Math.Min(1060,work.Height-32));
                    area=new Rectangle(board.Left+120,board.Top+board.Height*2/3,Math.Min(1200,board.Width-240),100);
                    board.BackColor=Color.FromArgb(63,107,149);
                    board.Paint+=delegate(object sender,PaintEventArgs e) {
                        var local=board.RectangleToClient(area);
                        using(var f=new Font("Segoe UI",16))
                            TextRenderer.DrawText(e.Graphics,Source,f,local,Color.White,TextFormatFlags.VerticalCenter|TextFormatFlags.HorizontalCenter);
                    };
                    board.Show();
                    board.Refresh();
                    Application.DoEvents();
                    Exercise(path);
                    Console.WriteLine("SurfaceTest passed: hover, collapse, baseline, clear hit target, native caret, selection, outline, aligned layers and disposal.");
                    return 0;
                }
                catch(Exception e) { Console.WriteLine(e); return 1; }
                finally { board.Close(); if (File.Exists(path)) File.Delete(path); }
            }
        }
    }
}
