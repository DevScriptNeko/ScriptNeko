// SPDX-License-Identifier: GPL-3.0-only
// Only the test's own windows are used. No desktop or OCR capture.
using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal static class RegionPanelTest
    {
        private const BindingFlags Hidden=BindingFlags.Instance | BindingFlags.NonPublic;
        [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr handle);
        private static T Get<T>(object instance,string name)
        {
            return (T)instance.GetType().GetField(name,Hidden).GetValue(instance);
        }
        private static void Call(object instance,string name,params object[] args)
        {
            instance.GetType().GetMethod(name,Hidden).Invoke(instance,args);
        }
        private static void Check(bool state,string message)
        {
            if (!state) throw new Exception(message);
        }
        private static void Layout(RegionPanel panel,string sample)
        {
            panel.StartPosition=FormStartPosition.Manual;
            panel.Location=new Point(SystemInformation.VirtualScreen.Left-6000,0);
            panel.Opacity=0;
            panel.Show();
            panel.PerformLayout();
            foreach (Control c in panel.Controls)
            {
                Check(panel.ClientRectangle.Contains(c.Bounds),"Outside form: "+c.Text);
                foreach (Control other in panel.Controls)
                    if (other!=c && c.Visible && other.Visible)
                        Check(!c.Bounds.IntersectsWith(other.Bounds),"Overlap: "+c.Text+" and "+other.Text);
                if (!(c is Button || c is Label)) continue;
                var text=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-4,int.MaxValue),
                    TextFormatFlags.WordBreak | TextFormatFlags.NoPrefix);
                Check(text.Height<=c.Height && text.Width<=c.Width,"Clipped: "+c.Text+" "+text+" "+c.Bounds);
            }
            if (Environment.GetEnvironmentVariable("SN_OCR_TEST_PREVIEW")=="1")
                using (var picture=new Bitmap(panel.ClientSize.Width,panel.ClientSize.Height))
                {
                    using (var g=Graphics.FromImage(picture)) g.Clear(panel.BackColor);
                    foreach (Control c in panel.Controls) if (c.Visible) c.DrawToBitmap(picture,c.Bounds);
                    picture.Save(Path.Combine(Path.GetTempPath(),sample+".png"));
                }
            Console.WriteLine(sample+" layout OK, client "+panel.ClientSize+", DPI "+GetDpiForWindow(panel.Handle));
        }

        private static void Preview(SavedRegion saved,Rectangle box)
        {
            var fit=saved.Map(box,true);
            var full=saved.Map(box,false);
            Check(fit!=full,"Invalid aspect fixture");
            using (var picker=new Picker(saved,box))
            {
                Check(Get<Rectangle>(picker,"proposed")==fit && picker.RegionChosen.IsEmpty,"Automatic acceptance");
                Call(picker,"OnKeyDown",new KeyEventArgs(Keys.Space));
                Check(Get<Rectangle>(picker,"proposed")==full,"Space did not switch modes");
                Call(picker,"ProcessDialogKey",Keys.Enter);
                Check(picker.RegionChosen==full && picker.DialogResult==DialogResult.OK,"Fill confirmation");
            }
            using (var picker=new Picker(saved,box))
            {
                Call(picker,"OnKeyDown",new KeyEventArgs(Keys.Escape));
                Check(picker.RegionChosen.IsEmpty && picker.DialogResult==DialogResult.Cancel,"Cancel retained area");
            }
            using (var picker=new Picker(saved,box))
            {
                // Simulate reverse drag in physical coordinates. Do not take mouse capture.
                Rectangle next=Rectangle.Inflate(fit,-6,-2);
                foreach (Rectangle r in new[] {new Rectangle(box.Right-5,box.Top,200,64),next})
                {
                    Point a=picker.PointToClient(r.Location);
                    Point b=picker.PointToClient(new Point(r.Right,r.Bottom));
                    typeof(Picker).GetField("origin",Hidden).SetValue(picker,b);
                    typeof(Picker).GetField("selecting",Hidden).SetValue(picker,true);
                    Call(picker,"OnMouseUp",new MouseEventArgs(MouseButtons.Left,1,a.X,a.Y,0));
                    Check(picker.RegionChosen.IsEmpty,"Redraw accepted without Enter");
                    Call(picker,"OnKeyDown",new KeyEventArgs(Keys.Enter));
                    if (r!=next) Check(picker.RegionChosen.IsEmpty,"Accepted out-of-client redraw");
                }
                Check(picker.RegionChosen==next,"Adjusted preview lost");
            }
            Console.WriteLine("Fit/fill preview, explicit confirmation, cancel, outside, reverse redraw passed.");
        }

        private static void OverlayDialogs(RegionStore store,RegionStore games,WindowArea window,Rectangle area,bool polish)
        {
            var previous=Thread.CurrentThread.CurrentUICulture;
            string language=polish ? "pl-PL" : "en-US";
            try
            {
                Thread.CurrentThread.CurrentUICulture=CultureInfo.GetCultureInfo(language);
                using (var panel=new RegionPanel(store,window,area,games,name=>games.List()[0],true))
                {
                    Layout(panel,"areas-save-"+language);
                    var input=Get<TextBox>(panel,"nameBox");
                    var action=Get<Button>(panel,"saveGame");
                    Check(input.Visible && input.AccessibleName==(polish ? "Nazwa zestawu" : "Layout name") &&
                        !Get<Button>(panel,"save").Visible && !Get<ComboBox>(panel,"entries").Visible &&
                        action.Visible && panel.AcceptButton==action && !action.Enabled &&
                        action.Text==(polish ? "Zapisz zestaw" : "Save layout"),"Unexpected layout save controls");
                    input.Text="Moonlight";
                    Check(action.Enabled,"Cannot save a named layout");
                }
                using (var panel=new RegionPanel(store,window,area,games,name=>games.List()[0]))
                {
                    Layout(panel,"areas-combined-"+language);
                    Check(Get<Button>(panel,"save").Visible && Get<Button>(panel,"saveGame").Visible,
                        "Advanced area save missing");
                }
                SavedRegion chosen;
                using (var panel=new RegionPanel(store,null,Rectangle.Empty,games))
                {
                    Layout(panel,"areas-preview-"+language);
                    var use=Get<Button>(panel,"use");
                    Check(!Get<TextBox>(panel,"nameBox").Visible && !Get<Button>(panel,"save").Visible &&
                        use.Visible && use.Enabled && panel.AcceptButton==use &&
                        use.Text==(polish ? "Pokaż w grze" : "Preview in game"),"Unexpected layout load controls");
                    Check(Get<Label>(panel,"summary").Text.Contains(polish ? "Japoński" : "Japanese"),
                        "Missing local language name");
                    use.PerformClick();
                    chosen=panel.Selection;
                    Check(panel.DialogResult==DialogResult.OK && chosen.Game.Count==2,"Layout not selected");
                }
                using (var chooser=Picker.ForWindow())
                    Check(chooser.AccessibleName.Contains(polish ? "Kliknij" : "Click"),"Window hint language");
                using (var preview=new Picker(chosen,window.Client))
                {
                    Check(preview.RegionChosen.IsEmpty && preview.ConfirmedAreas==null &&
                        preview.AccessibleName.Contains(polish ? "Enter zatwierdza wszystkie" : "Enter to confirm all"),
                        "Missing explicit confirmation");
                    Call(preview,"ProcessDialogKey",Keys.Enter);
                    Check(preview.DialogResult==DialogResult.OK && preview.ConfirmedAreas.Length==2 &&
                        preview.RegionChosen==area,"Multi-area confirmation failed");
                }
                using (var preview=new Picker(chosen,new Rectangle(window.Client.Location,new Size(640,400))))
                {
                    Check(preview.AccessibleName.Contains(polish ? "Spacja" : "Space"),"Aspect ratio hint language");
                    Call(preview,"ProcessDialogKey",Keys.Space);
                    Check(preview.AccessibleName.Contains(polish ? "Całe okno" : "Fill window") &&
                        preview.RegionChosen.IsEmpty && preview.ConfirmedAreas==null,"Fit/fill auto-confirmed");
                }
                Console.WriteLine(language+" save/load controls, aspect hints and two-area confirmation passed.");
            }
            finally { Thread.CurrentThread.CurrentUICulture=previous; }
        }

        private static void Run(string root)
        {
            var store=new RegionStore(root);
            using (var window=new Form { AutoScaleMode=AutoScaleMode.None, StartPosition=FormStartPosition.Manual,
                Location=Point.Add(Screen.PrimaryScreen.WorkingArea.Location,new Size(20,25)),
                ClientSize=new Size(640,360) })
            {
                var first=new WindowArea(window.Handle);
                Check(first.Client==window.RectangleToScreen(window.ClientRectangle) &&
                    first.Client!=first.Bounds,"Window frame included in geometry");
                Rectangle selection=new Rectangle(first.Client.X+40,first.Client.Y+260,480,60);
                using (var panel=new RegionPanel(store,first,selection))
                {
                    Layout(panel,"areas-new");
                    Check(!Get<Button>(panel,"use").Enabled,"Empty load enabled");
                    var input=Get<TextBox>(panel,"nameBox");
                    var save=Get<Button>(panel,"save");
                    input.Text="   ";
                    Check(!save.Enabled && !Directory.Exists(root),"Empty name created a file");
                    input.Text="Moonlight – dialogue";
                    save.PerformClick();
                    Check(panel.DialogResult==DialogResult.OK,"Save failed");
                }
                var reopened=new RegionStore(root);
                var models=reopened.List();
                Check(models.Length==1 && models[0].Map(first.Client,false)==selection,"Local restore failed");
                var original=File.ReadAllBytes(Path.Combine(root,"regions-v1.json"));
                var games=new RegionStore(root,true);
                var menu=new Rectangle(first.Client.X+75,first.Client.Y+55,390,90);
                using (var panel=new RegionPanel(store,first,selection,games,
                    name=>GameSetup.Capture(name,first.Client,new[]{selection,menu},selection,1,"jpn",2,
                        new CaptionStyle(),new CaptionPosition(),new PlaybackStyle(),JapaneseMode.HideRuby),true))
                {
                    panel.StartPosition=FormStartPosition.Manual;
                    panel.Location=new Point(SystemInformation.VirtualScreen.Left-6000,0);
                    panel.Opacity=0;
                    panel.Show();
                    var input=Get<TextBox>(panel,"nameBox");
                    var button=Get<Button>(panel,"saveGame");
                    Check(input.Visible && button.Visible && !Get<Button>(panel,"delete").Visible &&
                        panel.ClientRectangle.Contains(button.Bounds),"Unexpected save dialog");
                    input.Text="Test layout";
                    button.PerformClick();
                    var layout=games.List()[0];
                    Check(panel.DialogResult==DialogResult.OK && layout.Game.Count==2 &&
                        layout.Game.Map(layout,first.Client,false,selection)[1]==menu &&
                        layout.Game.Japanese==JapaneseMode.HideRuby,"Live layout save failed");
                    Console.WriteLine("Shared overlay saved the reader, filters and both areas.");
                }
                OverlayDialogs(store,games,first,selection,true);
                OverlayDialogs(store,games,first,selection,false);
                window.ClientSize=new Size(640,400);
                Check(!first.Unchanged(),"Stale window accepted");
                var second=new WindowArea(window.Handle);
                using (var panel=new RegionPanel(reopened,null,Rectangle.Empty))
                {
                    Layout(panel,"areas-load");
                    Check(!Get<Button>(panel,"save").Enabled,"Can save an unbound area");
                    Get<Button>(panel,"use").PerformClick();
                    Check(panel.DialogResult==DialogResult.OK && panel.Selection.Name==models[0].Name,"Load failed");
                    Preview(panel.Selection,second.Client);
                }
                using (var app=new MainForm((h,b,r)=>false))
                {
                    app.Opacity=0;
                    app.Show();
                    var r=second.Client;
                    var area=models[0].Map(r,true);
                    Call(app,"BindArea",second,area);
                    Call(app,"RefreshButtons");
                    Check(!Get<bool>(app,"running") && Get<Rectangle>(app,"region")==area,"Unexpected capture");
                    Call(app,"Mode",true);
                    Check(Get<Button>(app,"areas").Enabled && Get<Rectangle>(app,"region")==area,"Player lost area");
                    Call(app,"Mode",false);
                    window.Left+=13;
                    Check(!second.Unchanged(),"Move was not detected");
                    Check(Get<Button>(app,"toggle").Enabled,"The fixture needs an available OCR reader");
                    Call(app,"Toggle");
                    Check(!Get<bool>(app,"running") && Get<Rectangle>(app,"region").IsEmpty,"Stale area reused");
                    Check(Get<Recording>(app,"recording")==null,"Preview created a recording");
                }
                Check(Key.Digest(original)==Key.Digest(File.ReadAllBytes(Path.Combine(root,"regions-v1.json"))),
                    "Preview changed saved area");
                foreach (int dpi in new[] {96,144,192,240,288})
                {
                    var size=new Rectangle(-3000,70,640*dpi/96,360*dpi/96);
                    Check(models[0].Map(size,false)==new Rectangle(size.Left+40*dpi/96,size.Top+260*dpi/96,
                        480*dpi/96,60*dpi/96),"Unexpected physical scaling at "+dpi);
                }
                Console.WriteLine("Window client, save, reopen, unchanged source, player, movement, 100/150/200/250/300% geometry passed.");
            }
        }

        [STAThread]
        private static int Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string root=Path.Combine(Path.GetTempPath(),"sn-areas-"+Guid.NewGuid().ToString("N"));
            try { Run(root); return 0; }
            catch(Exception ex) { Console.WriteLine(ex.ToString()); return 1; }
            finally
            {
                if (Directory.Exists(root))
                {
                    File.Delete(Path.Combine(root,"regions-v1.json"));
                    File.Delete(Path.Combine(root,"games-v1.json"));
                    Directory.Delete(root);
                }
            }
        }
    }
}
