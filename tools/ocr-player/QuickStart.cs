// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed partial class MainForm
    {
        private Panel options, home;
        private Button backHome, more, startNow, alternate, redraw;
        private Label heading, guidance, languageTitle;
        private Button addArea, nextArea, addLanguage;
        private CheckBox autoSwitch;
        private readonly ComboBox gameLanguage=new ComboBox();
        private readonly List<ReaderChoice> readers=new List<ReaderChoice>();
        private bool simple, syncing;

        private static bool Polish { get { return CultureInfo.CurrentUICulture.TwoLetterISOLanguageName=="pl"; } }
        private static string Ui(string english,string polish) { return Polish ? polish : english; }

        private sealed class ReaderChoice
        {
            internal int Engine, Slot;
            internal string Name;
            public override string ToString() { return Name; }
        }

        // Keep the exact reader when returning from advanced settings. In the
        // short list, prefer an installed Windows reader for duplicate languages.
        private static string ReaderName(string code)
        {
            if (code=="jpn_vert") return Ui("Japanese (vertical)","Japoński (pionowo)");
            if (code=="jpn" || code=="ja" || code=="ja-JP") return Ui("Japanese","Japoński");
            if (code=="chi_sim" || code=="zh-CN" || code=="zh-Hans") return Ui("Chinese (simplified)","Chiński uproszczony");
            if (code=="chi_tra" || code=="zh-TW" || code=="zh-Hant") return Ui("Chinese (traditional)","Chiński tradycyjny");
            if (code=="chi_sim_vert") return Ui("Chinese (simplified, vertical)","Chiński uproszczony (pionowo)");
            if (code=="chi_tra_vert") return Ui("Chinese (traditional, vertical)","Chiński tradycyjny (pionowo)");
            if (code=="kor_vert") return Ui("Korean (vertical)","Koreański (pionowo)");
            if (code=="kor" || code=="ko" || code=="ko-KR") return Ui("Korean","Koreański");
            if (code=="eng" || code=="en" || code=="en-US") return Ui("English","Angielski");
            if (code=="pol" || code=="pl" || code=="pl-PL") return Ui("Polish","Polski");
            try
            {
                CultureInfo culture=null;
                if (code.Length==3)
                    foreach (var item in CultureInfo.GetCultures(CultureTypes.NeutralCultures))
                        if (item.ThreeLetterISOLanguageName==code) { culture=item; break; }
                if (culture==null) culture=CultureInfo.GetCultureInfo(code);
                var name=Polish ? culture.DisplayName : culture.EnglishName;
                if (!String.IsNullOrEmpty(name))
                    return Char.ToUpper(name[0],CultureInfo.CurrentUICulture)+name.Substring(1);
            }
            catch (ArgumentException) { }
            return code;
        }

        private void FillReaderMenu()
        {
            readers.Clear();
            gameLanguage.Items.Clear();
            for (int kind=0;kind<2;kind++)
            {
                var codes=kind==0 ? windows : tess;
                for (int i=0;i<codes.Length;i++)
                {
                    string name=ReaderName(codes[i]);
                    if (readers.Exists(r=>r.Name==name)) continue;
                    var choice=new ReaderChoice { Engine=kind, Slot=i, Name=name };
                    readers.Add(choice);
                    gameLanguage.Items.Add(choice);
                }
            }
        }

        private bool CanChangeReaders
        {
            get { return !running && !reading && !configuring && !closing && !pickingChoice && !syncing; }
        }

        private void ReplaceReaders(string[] installedWindows,string[] installedTess)
        {
            if (!CanChangeReaders) return;
            int slot=language.SelectedIndex;
            string prior=slot>=0 && slot<Codes.Length ? Codes[slot] : null;
            syncing=true;
            try
            {
                windows=installedWindows;
                tess=installedTess;
                FillReaderMenu();
                RefreshLanguages();
                // RefreshLanguages normally picks the first item. A missing model
                // must never silently change the game language or OCR engine.
                language.SelectedIndex=prior==null ? -1 : Array.IndexOf(Codes,prior);
            }
            finally { syncing=false; }
            State("");
            RefreshButtons();
        }

        private ModelPanel LanguageHelp()
        {
            return BuildLanguageHelp(TesseractReader.Available());
        }

        private ModelPanel BuildLanguageHelp(bool available)
        {
            var panel=new ModelPanel { Text=Ui("Add language","Dodaj język"),ShowInTaskbar=false,
                FormBorderStyle=FormBorderStyle.FixedDialog,StartPosition=FormStartPosition.CenterParent,
                MinimizeBox=false,MaximizeBox=false,BackColor=BackColor,ForeColor=ink,AutoScroll=true };
            panel.SuspendLayout();
            panel.AutoScaleDimensions=new SizeF(96,96);
            panel.AutoScaleMode=AutoScaleMode.Dpi;
            panel.Font=new Font("Segoe UI",10F);
            panel.ClientSize=new Size(424,384);
            if (available)
            {
                LabelAt(panel,Ui("Which language is on screen?","W jakim języku jest gra?"),22,13,380,36,14,true);
                LabelAt(panel,Ui("OCR reads the text in the game. You can type your translation in any language.",
                    "OCR odczytuje tekst w grze. Tłumaczenie możesz wpisywać w dowolnym języku."),22,51,380,49,10,false);
            }
            AddModelPicker(panel,available);
            var steps=LabelAt(panel,Ui("Or install OCR in Windows language options. Come back here and click Refresh.",
                "Możesz też zainstalować OCR w opcjach języka w Windows. Wróć tutaj i kliknij Odśwież."),22,253,380,63,10,false);
            var open=ActionAt(panel,Ui("Windows languages","Języki w Windows"),22,323,211,delegate {
                try
                {
                    using (System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(
                        "ms-settings:regionlanguage") { UseShellExecute=true })) { }
                }
                catch (Exception ex) when (ex is System.ComponentModel.Win32Exception ||
                    ex is InvalidOperationException || ex is System.Security.SecurityException)
                {
                    steps.Text=Ui("In Windows Settings, choose Time & language → Language options. Install OCR, then click Refresh.",
                        "Ustawienia Windows → Czas i język → Opcje języka. Zainstaluj OCR i kliknij Odśwież.");
                }
            });
            open.Name="openLanguages";
            var refresh=ActionAt(panel,Ui("Refresh","Odśwież"),244,323,158,delegate { panel.DialogResult=DialogResult.OK; });
            refresh.Name="refreshReaders";
            Style(refresh,false);
            panel.AcceptButton=refresh;
            panel.KeyPreview=true;
            panel.KeyDown+=delegate(object sender,KeyEventArgs e) {
                if (e.KeyCode!=Keys.Escape) return;
                e.SuppressKeyPress=true;
                if (panel.Transfer==null) panel.DialogResult=DialogResult.Cancel;
                else if (!panel.Installing) panel.Transfer.Cancel();
            };
            panel.Load+=delegate {
                var work=Screen.FromControl(this).WorkingArea;
                panel.Size=new Size(Math.Min(panel.Width,work.Width),Math.Min(panel.Height,work.Height));
            };
            panel.ResumeLayout(true);
            return panel;
        }

        private void AddLanguage()
        {
            if (!CanChangeReaders) return;
            string requested;
            configuring=true;
            try
            {
                if (!ChooseLanguage(false,out requested)) return;
            }
            finally { configuring=false; }
            if (!CanChangeReaders) return;
            string[] installed;
            try { installed=ScreenReader.Languages(); }
            catch (Exception) { installed=new string[0]; }
            ReplaceReaders(installed,TesseractReader.Languages());
            if (requested!=null) UseModel(requested);
        }

        private void SetupHome()
        {
            home=new Panel { Size=new Size(424,274), BackColor=BackColor, Visible=false };
            home.SuspendLayout();
            Controls.Add(home);
            var logo=new PictureBox { SizeMode=PictureBoxSizeMode.Zoom, Image=Icon.ToBitmap() };
            logo.SetBounds(25,23,42,42);
            logo.Disposed+=delegate { logo.Image.Dispose(); };
            home.Controls.Add(logo);
            heading=LabelAt(home,"",78,19,325,48,18,true);
            guidance=LabelAt(home,"",25,70,374,47,10,false);
            guidance.AutoEllipsis=true;
            var caption=Ui("Game language","Język gry");
            languageTitle=LabelAt(home,caption,25,117,133,23,10,true);
            addLanguage=ActionAt(home,Ui("+ Add language","+ Dodaj język"),20,140,135,AddLanguage);
            addLanguage.Font=new Font("Segoe UI",9F,FontStyle.Bold);
            addLanguage.BackColor=home.BackColor;
            addLanguage.FlatAppearance.MouseOverBackColor=soft;
            addLanguage.TextAlign=ContentAlignment.MiddleLeft;
            addLanguage.Height=27;
            addLanguage.TabIndex=2;
            addArea=ActionAt(home,"",25,121,182,()=>PickLiveArea(true,false,true));
            nextArea=ActionAt(home,"",217,121,182,()=>PickLiveArea(true,true,true));
            autoSwitch=new CheckBox { Text=Ui("Switch between dialogue and choices","Przełączaj dialogi i wybory"),
                Font=new Font("Segoe UI",10F,FontStyle.Bold),Visible=false,Cursor=Cursors.Hand };
            autoSwitch.SetBounds(25,92,374,25);
            home.Controls.Add(autoSwitch);
            autoSwitch.CheckedChanged+=delegate {
                if (syncing || sessionAreas.Count<2 || Manual || pickingChoice || choosingStyle ||
                    inlineEdit!=null || configuring || closing) return;
                generation++;
                stable=new StableLine();
                cadence.SelectedIndex=autoSwitch.Checked ? 2 : 0;
                UpdateHome();
            };
            gameLanguage.SetBounds(161,124,238,34);
            gameLanguage.AccessibleName=caption;
            gameLanguage.DropDownStyle=ComboBoxStyle.DropDownList;
            gameLanguage.Font=new Font("Segoe UI",11F);
            FillReaderMenu();
            gameLanguage.SelectedIndexChanged+=delegate {
                if (!CanChangeReaders || gameLanguage.SelectedIndex<0) return;
                var pick=readers[gameLanguage.SelectedIndex];
                engine.SelectedIndex=pick.Engine;
                language.SelectedIndex=pick.Slot;
                State("");
            };
            home.Controls.Add(gameLanguage);
            startNow=ActionAt(home,"",25,171,374,delegate {
                if (!running && !region.IsEmpty && !SameWindow()) InvalidateArea();
                Toggle();
            });
            startNow.Font=new Font("Segoe UI",12F,FontStyle.Bold);
            startNow.Height=48;
            startNow.TabIndex=0;
            gameLanguage.TabIndex=1;
            alternate=ActionAt(home,"",19,228,198,delegate {
                if (player) Mode(false);
                else if (recording==null) Resume();
                else ShowEditor();
            });
            redraw=ActionAt(home,Ui("Reselect","Zmień obszar"),175,228,114,delegate {
                Pick();
            });
            more=ActionAt(home,Ui("More options","Więcej opcji"),290,228,116,ShowOptions);
            foreach (var link in new[]{alternate,redraw,more})
            {
                link.BackColor=home.BackColor;
                link.FlatAppearance.MouseOverBackColor=soft;
                link.Font=new Font("Segoe UI",9F,FontStyle.Bold);
                link.Height=34;
            }
            alternate.TabIndex=3;
            redraw.TabIndex=4;
            more.TabIndex=5;
            home.SizeChanged+=delegate { CenterView(home); };
            home.ResumeLayout(false);
        }

        private void ShowView(bool quick)
        {
            simple=quick;
            var view=quick ? home : options;
            var old=quick ? options : home;
            SuspendLayout();
            AutoScrollPosition=Point.Empty;
            old.Visible=false;
            old.Location=Point.Empty;
            view.Visible=true;
            if (WindowState==FormWindowState.Normal)
            {
                var work=Screen.FromControl(this).WorkingArea;
                var frame=SizeFromClientSize(view.Size);
                var center=new Point(Left+Width/2,Top+Height/2);
                Size=new Size(Math.Min(work.Width,frame.Width),Math.Min(work.Height,frame.Height));
                if (IsHandleCreated)
                    Location=new Point(Math.Max(work.Left,Math.Min(work.Right-Width,center.X-Width/2)),
                        Math.Max(work.Top,Math.Min(work.Bottom-Height,center.Y-Height/2)));
            }
            CenterView(view);
            ResumeLayout(true);
        }

        private void ShowHome()
        {
            if (!SaveEdit()) return;
            if (editing) Mode(player);
            ShowView(true);
            UpdateHome();
            startNow.Select();
        }

        private void ShowOptions()
        {
            ShowView(false);
            backHome.Select();
        }

        private void UpdateHome()
        {
            if (!simple || !ready || closing || syncing) return;
            syncing=true;
            try
            {
                bool hasReader=language.SelectedIndex>=0 && language.SelectedIndex<Codes.Length;
                string chosen=hasReader ? ReaderName(Codes[language.SelectedIndex]) : "";
                gameLanguage.SelectedIndex=readers.FindIndex(r=>r.Name==chosen);
                addLanguage.Enabled=!running && !reading && !configuring && !pickingChoice;
                gameLanguage.Enabled=addLanguage.Enabled && readers.Count>0;
                gameLanguage.Visible=languageTitle.Visible=addLanguage.Visible=!running;
                addArea.Visible=nextArea.Visible=running;
                addArea.Enabled=!pickingChoice;
                addArea.Text=sessionAreas.Count>=AreaLimit ? Ui("Select area","Wybierz obszar") :
                    Ui("+ Add area","+ Dodaj obszar");
                nextArea.Text=sessionAreas.Count>1 ? Ui("Switch","Przełącz")+"  ·  "+AreaPosition :
                    Ui("Area 1/1","Obszar 1/1");
                nextArea.Enabled=sessionAreas.Count>1 && !pickingChoice;
                bool showSwitch=sessionAreas.Count>1 && !Manual && status.ForeColor!=Color.Maroon && hasReader &&
                    (!player || patch!=null);
                autoSwitch.Visible=showSwitch;
                autoSwitch.Enabled=!pickingChoice && !choosingStyle && inlineEdit==null && !configuring;
                autoSwitch.Checked=SwitchAreas;
                guidance.Height=(showSwitch ? autoSwitch.Top : autoSwitch.Bottom)-guidance.Top;
                bool selectedArea=!region.IsEmpty;
                heading.Text=player ? Ui("Play with subtitles","Graj z napisami") : Ui("Translate a game","Tłumacz grę");
                startNow.Text=running ? Ui("Pause","Wstrzymaj") :
                    selectedArea ? Ui("Resume","Wznów") : Ui("Select dialogue","Zaznacz dialog");
                startNow.Enabled=toggle.Enabled && !configuring;
                Style(startNow,startNow.Enabled);
                redraw.Visible=selectedArea && !running;
                redraw.Enabled=select.Enabled;
                alternate.Text=player ? (selectedArea ? Ui("Translate","Tłumacz") : Ui("Translate it myself","Tłumacz samodzielnie")) : recording==null ?
                    Ui("Open recording","Otwórz nagranie") : Ui("My translations","Moje tłumaczenia");
                alternate.Enabled=!running || !player;
                alternate.Width=redraw.Visible ? redraw.Left-alternate.Left : more.Left-alternate.Left;
                alternate.TextAlign=ContentAlignment.MiddleLeft;
                more.TextAlign=ContentAlignment.MiddleRight;
                more.Enabled=!configuring;
                guidance.ForeColor=Color.FromArgb(78,68,109);
                if (status.ForeColor==Color.Maroon)
                {
                    guidance.ForeColor=Color.Maroon;
                    guidance.Text=status.Text;
                }
                else if (!hasReader)
                    guidance.Text=readers.Count==0 ? Ui("No OCR languages found. Click Add language to get started.",
                        "Brak języków OCR. Kliknij Dodaj język, aby rozpocząć.") :
                        Ui("Choose the language of the text in your game.","Wybierz język tekstu w grze.");
                else if (player && patch==null)
                    guidance.Text=Ui("Open a subtitle patch in More options.","Wczytaj plik z napisami w opcjach.");
                else if (showSwitch)
                    guidance.Text=running ? (nextRegistered ? Ui("Ctrl + Alt + F10 switches areas.","Ctrl + Alt + F10 zmienia obszar.") :
                        Ui("Use Switch to change areas.","Zmień obszar przyciskiem Przełącz.")) :
                        Ui("Save via More options → Saved areas.","Zapisz w Więcej opcji → Obszary.");
                else if (running && (!addRegistered || !nextRegistered))
                    guidance.Text=Ui("A shortcut is busy. Use the buttons below to change areas.",
                        "Skrót jest zajęty. Zmień obszar przyciskami poniżej.");
                else if (Manual)
                    guidance.Text=Ui("Press Ctrl + Alt + F7 to read one line.","Naciśnij Ctrl + Alt + F7, aby odczytać jedną kwestię.");
                else if (running)
                    guidance.Text=player ? Ui("Return to the game to see subtitles.","Wróć do gry, aby zobaczyć napisy.") :
                        Ui("Drag the header to move the caption. Click the text to edit. Changes save automatically.",
                           "Przeciągnij nagłówek, aby przesunąć napis. Kliknij tekst, aby go poprawić. Zapis jest automatyczny.");
                else if (player && selectedArea && !String.IsNullOrEmpty(lastPlayerRead) && !matched)
                    guidance.Text=Ui("No match. Check the game language and select only the dialogue.",
                                     "Brak pasującego napisu. Sprawdź język gry i zaznacz sam tekst.");
                else if (player)
                    guidance.Text=selectedArea ? Ui("Hover over a subtitle to see the original.","Najedź na napis, aby zobaczyć oryginał.") :
                        Ui("Drag around the dialogue in the game. Subtitles will appear automatically.",
                           "Obrysuj tekst w grze. Napisy pojawią się automatycznie.");
                else
                    guidance.Text=selectedArea ? Ui("Click to edit. Drag to select a word. Hover to see the original.",
                                                     "Kliknij, aby pisać. Przeciągnij, aby zaznaczyć. Najedź na przekład, aby zobaczyć oryginał.") :
                        Ui("Draw a box around the dialogue in the game. Click the caption to edit it.",
                           "Obrysuj tekst w grze. Kliknij w miejscu, które chcesz poprawić.");
                guidance.AccessibleDescription=guidance.Text;
            }
            finally { syncing=false; }
        }
    }
}
