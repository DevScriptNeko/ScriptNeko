// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // This identity is valid only for the current selection. Never serialize it.
    internal sealed class WindowArea
    {
        internal readonly IntPtr Handle;
        internal readonly Rectangle Bounds, Client;
        private readonly ulong owner;
        internal WindowArea(IntPtr h)
        {
            Handle=h;
            owner=Desktop.OwnerId(h);
            Bounds=Desktop.WindowBounds(h);
            Client=Desktop.ClientBounds(h);
            if (owner==0 || Client.Width<30 || Client.Height<12 || !Bounds.Contains(Client) || !Unchanged())
                throw new InvalidOperationException(InlineCaption.Polish ?
                    "Wybierz widoczne okno gry i nie przesuwaj go podczas zaznaczania." :
                    "Choose a visible game window. Keep it still while selecting.");
        }
        internal bool Unchanged()
        {
            return owner==Desktop.OwnerId(Handle) && Bounds==Desktop.WindowBounds(Handle)
                && Client==Desktop.ClientBounds(Handle);
        }
        internal bool SameOwner(WindowArea other)
        {
            return other!=null && SameIdentity(Handle,owner,other.Handle,other.owner);
        }
        internal static bool SameIdentity(IntPtr previous,ulong owner,IntPtr current,ulong currentOwner)
        {
            return previous!=IntPtr.Zero && owner!=0 && previous==current && owner==currentOwner;
        }
    }

    internal sealed partial class MainForm
    {
        private WindowArea bound;
        private readonly Button areas;
        private bool configuring;
        private const int AddAreaId=517, NextAreaId=518, AreaLimit=GameSetup.Limit;
        private bool addRegistered,nextRegistered;
        // Absolute rectangles live only for this exact client window and layout.
        // The named, relative presets in RegionStore are independent of this list.
        private readonly List<Rectangle> sessionAreas=new List<Rectangle>();
        private string AreaPosition { get { return (sessionAreas.IndexOf(region)+1)+"/"+sessionAreas.Count; } }
        internal static string AreaLanguage(string code) { return ReaderName(code); }

        private Rectangle SelectSessionArea()
        {
            using (var picker=new Picker(sessionAreas.ToArray(),region,AreaLimit))
                return picker.ShowDialog()==DialogResult.OK ? picker.RegionChosen : Rectangle.Empty;
        }

        private void UseSessionArea(Rectangle box)
        {
            if (!sessionAreas.Contains(box))
            {
                if (sessionAreas.Count>=AreaLimit) return;
                sessionAreas.Add(box);
            }
            region=box;
            lastPlayerRead=null;
            matched=false;
            State(Ui("Area ","Obszar ")+AreaPosition);
        }

        private bool SameWindow()
        {
            return bound!=null && bound.Unchanged();
        }

        private void InvalidateArea()
        {
            sessionAreas.Clear();
            region=Rectangle.Empty;
            targetBounds=Rectangle.Empty;
            target=IntPtr.Zero;
            bound=null;
            if (running) Stop();
            else RefreshButtons();
            State(Ui("The window changed. Load or select an area again, then press Start.",
                "Okno się zmieniło. Wczytaj lub zaznacz obszar ponownie i kliknij Start."));
        }

        private void BindArea(WindowArea window, Rectangle selected)
        {
            if (running || reading || closing || !window.Unchanged() || !Desktop.ValidArea(selected) ||
                !window.Client.Contains(selected))
                throw new InvalidOperationException(Ui("Keep the full selection inside the game window on one display.",
                    "Zaznacz cały obszar w jednym oknie gry na jednym ekranie."));
            if (!window.SameOwner(bound))
            {
                layoutName=null;
                ClearPlaybackHistory();
                lastPlayerRead=null;
                matched=false;
            }
            bound=window;
            target=window.Handle;
            targetBounds=window.Bounds;
            region=selected;
            sessionAreas.Clear();
            sessionAreas.Add(region);
            State(Ui("Area ready. Press Start to read.", "Obszar jest gotowy. Kliknij Start, aby rozpocząć odczyt."));
        }

        private void Pick() { ConfigureArea(false); }
        private void ManageAreas() { ConfigureArea(true); }

        private void ConfigureArea(bool manage)
        {
            if (configuring || reading || running || pickingChoice || closing) return;
            configuring=true;
            try
            {
                SavedRegion suggestion=null;
                if (manage)
                {
                    if (bound!=null && !SameWindow()) InvalidateArea();
                    string root=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                    if (String.IsNullOrEmpty(root)) throw new IOException(Ui("Local settings unavailable. Select an area manually.",
                        "Ustawienia lokalne są niedostępne. Zaznacz obszar ręcznie."));
                    string folder=Path.Combine(root,"ScriptNeko","OCR");
                    var store=new RegionStore(folder);
                    using (var panel=new RegionPanel(store,bound,region,new RegionStore(folder,true),Snapshot))
                    {
                        if (panel.ShowDialog(this)!=DialogResult.OK) return;
                        suggestion=panel.Selection;
                        if (panel.SavedGame!=null)
                        {
                            layoutName=panel.SavedGame;
                            if (recordingLayout==null && recordingWindow!=null && recordingWindow.SameOwner(bound))
                                recordingLayout=layoutName;
                        }
                        if (suggestion==null)
                        {
                            State(Ui("Saved on this PC. Press Start when ready.",
                                "Zapisano na tym komputerze. Kliknij Start, aby rozpocząć."));
                            return;
                        }
                        if (suggestion.Game!=null) suggestion.Game.Reader(windows,tess);
                    }
                }
                Hide();
                using (var pick=suggestion==null ? new Picker() : Picker.ForWindow())
                {
                    if (pick.ShowDialog()!=DialogResult.OK) return;
                    pick.Hide();
                    Rectangle selected=pick.RegionChosen;
                    IntPtr h=Desktop.At(selected);
                    if (h==IntPtr.Zero || h==pick.Handle || h==Handle ||
                        (Desktop.OwnerId(h)>>32)==(Desktop.OwnerId(Handle)>>32))
                        throw new InvalidOperationException(Ui("Select the dialogue inside one game window.",
                            "Zaznacz dialog w jednym oknie gry."));
                    var window=new WindowArea(h);
                    if (!window.Client.Contains(selected))
                        throw new InvalidOperationException(Ui("Click inside the game, away from the title bar and borders.",
                            "Kliknij wewnątrz gry, z dala od paska tytułu i krawędzi."));
                    if (suggestion!=null)
                    {
                        using (var previewArea=new Picker(suggestion,window.Client))
                        {
                            if (previewArea.ShowDialog()!=DialogResult.OK) return;
                            previewArea.Hide();
                            selected=previewArea.RegionChosen;
                            if (suggestion.Game!=null)
                            {
                                RestoreGame(suggestion,previewArea.ConfirmedAreas,window);
                                return;
                            }
                        }
                    }
                    if (Desktop.At(selected)!=h)
                        throw new InvalidOperationException(Ui("The selected area is covered. Clear it and try again.",
                            "Odsłoń zaznaczony obszar i spróbuj ponownie."));
                    BindArea(window,selected);
                }
            }
            finally
            {
                configuring=false;
                if (!closing)
                {
                    if (!Visible) { Show(); Activate(); }
                    if (bound!=null && !SameWindow()) InvalidateArea();
                    RefreshButtons();
                }
            }
        }
    }

    internal sealed class RegionPanel : Form
    {
        private readonly RegionStore store,games;
        private readonly Func<string,SavedRegion> snapshot;
        private readonly WindowArea current;
        private readonly Rectangle area;
        private readonly ComboBox entries=new ComboBox();
        private readonly TextBox nameBox=new TextBox();
        private readonly Label summary;
        private readonly Button use, delete, save, saveGame;
        internal SavedRegion Selection { get; private set; }
        internal string SavedGame { get; private set; }

        internal RegionPanel(RegionStore store, WindowArea current, Rectangle area,
            RegionStore games=null,Func<string,SavedRegion> snapshot=null,bool saveOnly=false)
        {
            this.store=store;
            this.games=games;
            this.snapshot=snapshot;
            this.current=current;
            this.area=area;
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
            bool loadOnly=games!=null && current==null;
            bool single=saveOnly || loadOnly;
            ClientSize=new Size(500,single ? 256 : games==null ? 392 : 444);
            var heading=Caption(loadOnly ? Ui("Load saved areas","Wczytaj zapisane obszary") :
                Ui("Saved areas","Zapisane obszary"),20,10,460,37,15,true);
            var prompt=Caption(Ui("Choose a saved area or layout.","Wybierz zapisany obszar lub zestaw."),20,49,460,30);
            entries.SetBounds(20,84,460,32);
            entries.AccessibleName=Ui("Saved areas and layouts","Zapisane obszary i zestawy");
            entries.DropDownStyle=ComboBoxStyle.DropDownList;
            entries.DropDownWidth=550;
            entries.FormattingEnabled=true;
            entries.Format+=delegate(object sender,ListControlConvertEventArgs e) {
                var saved=e.ListItem as SavedRegion;
                if (saved!=null) e.Value=saved.Name+(saved.Game==null ? "" : Ui("  ·  Layout","  ·  Zestaw"));
            };
            Controls.Add(entries);
            summary=Caption("",20,115,460,28);
            use=ButtonAt(Ui("Preview in game","Pokaż w grze"),20,150,305,true);
            use.Click+=delegate { Selection=Chosen; if (Selection!=null) DialogResult=DialogResult.OK; };
            delete=ButtonAt(Ui("Delete","Usuń"),337,150,143,false);
            delete.Click+=delegate {
                var old=Chosen;
                if (old==null) return;
                string question=old.Game==null ? Ui("Delete this area from this PC?","Usunąć ten obszar z komputera?") :
                    Ui("Delete this layout from this PC?","Usunąć ten zestaw z komputera?");
                if (Confirm(question+"\n\n"+old.Name))
                    TryStore(()=> { (old.Game==null ? store : games).Delete(old.Name); Reload(); });
            };

            if (saveOnly)
            {
                heading.Text=Ui("Save layout","Zapisz zestaw");
                prompt.Text=Ui("Save all areas, the game language and overlay style.",
                    "Zapisz wszystkie obszary, język gry i wygląd nakładki.");
                entries.Visible=summary.Visible=use.Visible=delete.Visible=false;
                Caption(Ui("Layout name","Nazwa zestawu"),20,84,460,27,10,true);
            }
            else if (!loadOnly)
            {
                Caption(Ui("Save your selection","Zapisz zaznaczenie"),20,206,460,28,11,true);
                Caption(current==null ? Ui("Select an area before saving.","Najpierw zaznacz obszar w grze.") :
                    Ui("Enter a name, e.g. “Moonlight”.","Wpisz nazwę, np. „Moonlight”."),20,236,460,31);
            }
            nameBox.SetBounds(20,single ? 115 : 276,single ? 460 : 305,32);
            nameBox.AccessibleName=saveOnly ? Ui("Layout name","Nazwa zestawu") : Ui("Area or layout name","Nazwa obszaru lub zestawu");
            nameBox.MaxLength=60;
            nameBox.Enabled=current!=null;
            nameBox.Visible=!loadOnly;
            Controls.Add(nameBox);
            save=ButtonAt(games==null ? Ui("Save area","Zapisz obszar") :
                Ui("Area only","Tylko obszar"),337,single ? 150 : 270,143,games==null);
            save.Visible=!single;
            save.Enabled=false;
            save.Click+=delegate { TryStore(SaveArea); };
            if (games!=null && !loadOnly)
            {
                if (!saveOnly)
                    Caption(Ui("All areas, OCR settings and overlay style.",
                        "Wszystkie obszary, ustawienia OCR i wygląd nakładki."),20,317,305,41,9);
                saveGame=ButtonAt(Ui("Save layout","Zapisz zestaw"),saveOnly ? 20 : 337,
                    saveOnly ? 150 : 319,saveOnly ? 305 : 143,true);
                saveGame.Enabled=false;
                saveGame.Click+=delegate { TryStore(SaveGame); };
            }
            nameBox.TextChanged+=delegate {
                save.Enabled=!single && CanSave();
                if (saveGame!=null) saveGame.Enabled=CanSave();
            };

            int footer=single ? 199 : games==null ? 325 : 377;
            Caption(loadOnly ? Ui("Click inside the game, then confirm the areas with Enter.",
                "Kliknij w oknie gry, a potem zatwierdź obszary klawiszem Enter.") :
                Ui("Only on this PC. No screenshots or dialogue.","Tylko na tym komputerze. Bez zrzutów ekranu i dialogów."),
                20,footer,saveOnly ? 460 : 305,50,9);
            var close=ButtonAt(saveOnly ? Ui("Cancel","Anuluj") : Ui("Close","Zamknij"),
                337,saveOnly ? 150 : footer+5,143,false);
            CancelButton=close;
            close.DialogResult=DialogResult.Cancel;
            if (saveOnly)
            {
                AcceptButton=saveGame;
                ActiveControl=nameBox;
            }
            else
            {
                entries.SelectedIndexChanged+=delegate { ShowDetails(); };
                summary.SizeChanged+=delegate { ShowDetails(); };
                Reload();
                if (loadOnly) AcceptButton=use;
            }
            ResumeLayout(false);
            PerformLayout();
        }

        private static string Ui(string english,string polish) { return InlineCaption.Polish ? polish : english; }

        private Label Caption(string text,int x,int y,int w,int h,float points=10,bool bold=false)
        {
            var label=new Label { Text=text, UseMnemonic=false, TextAlign=ContentAlignment.MiddleLeft,
                Font=new Font("Segoe UI",points,bold ? FontStyle.Bold : FontStyle.Regular) };
            label.SetBounds(x,y,w,h);
            Controls.Add(label);
            return label;
        }

        private Button ButtonAt(string text,int x,int y,int w,bool primary)
        {
            Color accent=Color.FromArgb(94,57,207);
            var button=new Button { Text=text, Font=new Font("Segoe UI",10,FontStyle.Bold),
                FlatStyle=FlatStyle.Flat, Cursor=Cursors.Hand,
                BackColor=primary ? accent : Color.FromArgb(236,231,255),
                ForeColor=primary ? Color.White : accent };
            button.FlatAppearance.BorderSize=0;
            button.EnabledChanged+=delegate {
                button.BackColor=!button.Enabled ? Color.FromArgb(235,234,242) :
                    primary ? accent : Color.FromArgb(236,231,255);
            };
            button.SetBounds(x,y,w,38);
            Controls.Add(button);
            return button;
        }

        private SavedRegion Chosen { get { return entries.SelectedItem as SavedRegion; } }

        private void Reload()
        {
            var items=store.List();
            entries.Items.Clear();
            if (games!=null) entries.Items.AddRange(games.List());
            entries.Items.AddRange(items);
            entries.Enabled=entries.Items.Count>0;
            if (entries.Enabled) entries.SelectedIndex=0;
            ShowDetails();
        }

        private void ShowDetails()
        {
            var item=Chosen;
            use.Enabled=delete.Enabled=item!=null;
            if (item==null)
            {
                summary.Text=Ui("No saved areas yet.","Nie masz jeszcze zapisanych obszarów.");
                return;
            }
            if (item.Game==null)
            {
                summary.Text=item.Box.Width+" × "+item.Box.Height+" px  ·  "+
                    Ui("Window ","Okno ")+item.Width+" × "+item.Height+" px";
                return;
            }
            var game=item.Game;
            string mode=game.Cadence==2 ? Ui("Auto-switch","Przełączanie") :
                game.Cadence==1 ? Ui("Hotkey","Skrót") : Ui("Automatic","Automatycznie");
            string count=game.Count==1 ? Ui("1 area","1 obszar") :
                game.Count+Ui(" areas",game.Count<5 ? " obszary" : " obszarów");
            string first=count+"  ·  ";
            string last="  ·  "+(game.Engine==0 ? "Windows OCR" : "Tesseract")+"  ·  "+mode;
            string language=MainForm.AreaLanguage(game.Language);
            string details=first+language+last;
            summary.Text=TextRenderer.MeasureText(details,summary.Font).Width>summary.Width-8 ? first+language : details;
            summary.AutoEllipsis=true;
        }

        private bool CanSave()
        {
            return current!=null && RegionStore.ValidName(nameBox.Text.Trim());
        }

        private void SaveGame()
        {
            if (!CanSave() || games==null || snapshot==null) return;
            string name=nameBox.Text.Trim();
            foreach (var old in games.List())
                if (String.Equals(old.Name,name,StringComparison.OrdinalIgnoreCase) &&
                    !Confirm(Ui("Replace all saved areas and settings for this layout?",
                        "Zastąpić wszystkie obszary i ustawienia tego zestawu?")+"\n\n"+old.Name)) return;
            games.Save(snapshot(name));
            SavedGame=name;
            DialogResult=DialogResult.OK;
        }

        private void SaveArea()
        {
            if (!CanSave()) return;
            string name=nameBox.Text.Trim();
            foreach (var old in store.List())
                if (String.Equals(old.Name,name,StringComparison.OrdinalIgnoreCase) &&
                    !Confirm(Ui("Replace this saved area?","Zastąpić zapisany obszar?")+"\n\n"+old.Name)) return;
            if (!current.Unchanged()) throw new IOException(Ui("The window changed. Select the area again.",
                "Okno się zmieniło. Zaznacz obszar ponownie."));
            store.Save(SavedRegion.Capture(name,current.Client,area));
            DialogResult=DialogResult.OK;
        }

        private bool Confirm(string message)
        {
            return MessageBox.Show(this,message,Text,MessageBoxButtons.YesNo,MessageBoxIcon.Question,
                MessageBoxDefaultButton.Button2)==DialogResult.Yes;
        }

        private void TryStore(Action action)
        {
            try { action(); }
            catch (Exception ex) { MessageBox.Show(this,ex.Message,Text,MessageBoxButtons.OK,MessageBoxIcon.Warning); }
        }
    }

    internal sealed partial class Picker
    {
        private readonly Rectangle[] sessionBoxes;
        private readonly Rectangle currentBox;
        private readonly bool full;

        internal Picker(Rectangle[] boxes,Rectangle current,int limit) : this()
        {
            sessionBoxes=boxes;
            currentBox=current;
            full=boxes.Length>=limit;
            instruction=InlineCaption.Polish ?
                (full ? "Masz już "+limit+" obszarów. Kliknij jeden z nich." : "Obrysuj nowy tekst lub kliknij zaznaczony obszar.")+
                    "   Ctrl + Alt + F10 zmienia obszar.   Esc anuluje." :
                (full ? "All "+limit+" areas are in use. Click one to switch." : "Drag around new text or click an existing area.")+
                    "   Ctrl + Alt + F10 cycles areas.   Esc cancels.";
            AccessibleName=instruction;
        }

        private void PaintSessionAreas(Graphics graphics)
        {
            using (var font=new Font("Segoe UI",13,FontStyle.Bold))
            for (int i=0;i<sessionBoxes.Length;i++)
            {
                var box=RectangleToClient(sessionBoxes[i]);
                var color=sessionBoxes[i]==currentBox ? Color.SpringGreen : Color.White;
                using (var pen=new Pen(color,3)) graphics.DrawRectangle(pen,box);
                var tag=new Rectangle(box.Left,box.Top,Math.Min(2*font.Height,box.Width),font.Height+4);
                graphics.FillRectangle(Brushes.Black,tag);
                TextRenderer.DrawText(graphics,(i+1).ToString(),font,tag,color,TextFormatFlags.HorizontalCenter);
            }
        }

        private Rectangle SessionHit(Point point)
        {
            Rectangle hit=Rectangle.Empty;
            foreach (var box in sessionBoxes)
                if (box.Contains(point) && (hit.IsEmpty || box.Width*box.Height<hit.Width*hit.Height)) hit=box;
            return hit;
        }

        private bool chooseWindow, fit=true, adjusted;
        private readonly SavedRegion suggestion;
        private readonly Rectangle clientArea;
        private Rectangle proposed;
        internal Rectangle[] ConfirmedAreas { get; private set; }

        private Rectangle[] ProposedAreas()
        {
            if (suggestion.Game==null || proposed.IsEmpty) return null;
            try
            {
                var boxes=suggestion.Game.Map(suggestion,clientArea,fit,proposed);
                foreach (var box in boxes) if (!Desktop.ValidArea(box)) return null;
                return boxes;
            }
            catch (InvalidDataException) { return null; }
        }

        internal static Picker ForWindow()
        {
            return new Picker(InlineCaption.Polish ?
                "Kliknij w oknie gry, aby zobaczyć obszary.  Esc anuluje." :
                "Click inside the game to preview the areas.  Esc cancels.");
        }

        private Picker(string message) : this()
        {
            chooseWindow=true;
            instruction=message;
            AccessibleName=instruction;
            Cursor=Cursors.Hand;
        }

        internal Picker(SavedRegion saved,Rectangle client) : this()
        {
            suggestion=saved;
            clientArea=client;
            Project();
        }

        private void Project()
        {
            adjusted=false;
            try { proposed=suggestion.Map(clientArea,fit); }
            catch (InvalidDataException) { proposed=Rectangle.Empty; }
            if (!Desktop.ValidArea(proposed)) proposed=Rectangle.Empty;
            AccessibleName=Instructions();
            Invalidate();
        }

        private string Instructions()
        {
            bool different=suggestion.DifferentAspect(clientArea);
            bool pl=InlineCaption.Polish;
            string mode=adjusted ? (pl ? "Własne zaznaczenie" : "Custom selection") :
                !different ? (pl ? "Dopasowano do okna" : "Scaled to window") :
                fit ? (pl ? "Z zachowaniem proporcji" : "Fit with black bars") :
                (pl ? "Całe okno" : "Fill window");
            string action;
            var game=suggestion.Game;
            if (proposed.IsEmpty)
                action=pl ? "Zaznacz tekst w oknie gry." : "Drag around the text in the game.";
            else if (game!=null && ProposedAreas()==null)
                action=pl ? "Zestaw nie pasuje. Zmień rozmiar okna lub zaznacz ponownie." :
                    "Layout does not fit. Resize the window or select the area again.";
            else
            {
                action=game==null || game.Count==1 ? (pl ? "Enter zatwierdza obszar." : "Press Enter to confirm the area.") :
                    (pl ? "Enter zatwierdza wszystkie obszary." : "Press Enter to confirm all areas.");
                action+=pl ? " Przeciągnij, aby zmienić zaznaczenie." : " Drag to redraw the selection.";
                if (game!=null && game.Cadence==2)
                    mode+=pl ? "  ·  Automatyczne przełączanie" : "  ·  Auto-switch on";
            }
            return mode+(different ? (pl ? "  ·  Spacja zmienia dopasowanie" : "  ·  Space switches fit / fill") : "")+
                "\n"+action+(pl ? "  Esc anuluje." : "  Esc cancels.");
        }

        private bool PreviewKey(KeyEventArgs e)
        {
            if (suggestion==null || selecting) return false;
            if (e.KeyCode==Keys.Space && suggestion.DifferentAspect(clientArea))
            {
                fit=!fit;
                Project();
            }
            else if (e.KeyCode==Keys.Enter)
            {
                if (!Desktop.ValidArea(proposed) || !clientArea.Contains(proposed)) return true;
                if (suggestion.Game!=null)
                {
                    ConfirmedAreas=ProposedAreas();
                    if (ConfirmedAreas==null) return true;
                }
                RegionChosen=proposed;
                DialogResult=DialogResult.OK;
            }
            else return false;
            e.SuppressKeyPress=true;
            return true;
        }

        protected override bool ProcessDialogKey(Keys key)
        {
            if (key==Keys.Escape) { DialogResult=DialogResult.Cancel; return true; }
            if (PreviewKey(new KeyEventArgs(key))) return true;
            return base.ProcessDialogKey(key);
        }

        private void PaintProposal(Graphics g)
        {
            var monitor=Screen.FromRectangle(proposed.IsEmpty ? clientArea : proposed).Bounds;
            Rectangle box=RectangleToClient(proposed);
            var view=RectangleToClient(monitor);
            using (var outline=new Pen(Color.FromArgb(188,151,255),3))
                g.DrawRectangle(outline,RectangleToClient(clientArea));
            Rectangle[] all=ProposedAreas();
            if (all!=null)
            {
                using (var extra=new Pen(Color.SpringGreen,3))
                foreach (var other in all)
                    if (other!=proposed) g.DrawRectangle(extra,RectangleToClient(other));
            }
            if (!proposed.IsEmpty)
            {
                using (var light=new Pen(Color.White,6))
                using (var dark=new Pen(Color.FromArgb(67,21,222),2))
                {
                    g.DrawRectangle(light,box);
                    g.DrawRectangle(dark,box);
                }
            }
            string message=Instructions();
            using (var font=new Font("Segoe UI",12,FontStyle.Bold))
            {
                const TextFormatFlags flags=TextFormatFlags.NoPrefix | TextFormatFlags.WordBreak |
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter;
                int width=Math.Max(100,view.Width-48);
                int height=TextRenderer.MeasureText(g,message,font,new Size(width,int.MaxValue),flags).Height+32;
                int top=view.Top+10;
                if (!proposed.IsEmpty && box.Top<top+height && view.Bottom-box.Bottom>box.Top-view.Top)
                    top=view.Bottom-height-10;
                if (all!=null)
                {
                    // Prefer an unoccupied band so the user can check every edge.
                    int best=int.MaxValue;
                    for (int candidate=view.Top+10;candidate<=view.Bottom-height-10;candidate+=8)
                    {
                        var bandCandidate=new Rectangle(view.Left,candidate,view.Width,height);
                        int overlaps=0;
                        foreach (var other in all)
                            if (bandCandidate.IntersectsWith(RectangleToClient(other))) overlaps++;
                        if (overlaps<best) { best=overlaps; top=candidate; }
                        if (best==0) break;
                    }
                }
                Rectangle band=new Rectangle(view.Left+12,top,width+24,height);
                g.FillRectangle(Brushes.Black,band);
                TextRenderer.DrawText(g,message,font,Rectangle.Inflate(band,-12,-8),Color.White,flags);
            }
        }
    }
}
