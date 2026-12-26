// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.IO;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed class ModelPanel : Form
    {
        internal string Requested;
        internal bool HasPicker;
        internal bool Installing;
        internal CancellationTokenSource Transfer;

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (Transfer!=null && e.CloseReason==CloseReason.UserClosing)
            {
                if (!Installing) Transfer.Cancel();
                DialogResult=DialogResult.None;
                e.Cancel=true;
            }
            base.OnFormClosing(e);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && Transfer!=null) Transfer.Cancel();
            base.Dispose(disposing);
        }
    }

    internal sealed partial class MainForm
    {
        // The native overlay needs only the language dialog. Running the normal
        // constructor would also load a neighbouring patch and prepare recording.
        private MainForm(string[] installedModels)
        {
            BackColor=Color.FromArgb(249,248,255);
            tess=installedModels;
        }

        internal static int RunModelPanel()
        {
            if (!Environment.UserInteractive) return 5;
            try
            {
                using (var owner=new MainForm(TesseractReader.Languages()))
                {
                    string requested;
                    if (!owner.ChooseLanguage(true,out requested)) return 2;
                    using (var output=Console.OpenStandardOutput())
                        return WriteModel(requested,output);
                }
            }
            catch (Exception) { return 5; }
        }

        // Empty success requests a normal refresh after visiting Windows settings.
        internal static int WriteModel(string code,Stream output)
        {
            if (code==null) return 0;
            if (ModelStore.Find(code)==null) return 5;
            var bytes=Key.Utf8.GetBytes("tesseract\t"+code+"\n");
            output.Write(bytes,0,bytes.Length);
            return 0;
        }

        private void UseModel(string code)
        {
            if (!CanChangeReaders) return;
            int slot=Array.IndexOf(tess,code);
            if (slot<0)
            {
                Error(new IOException(Ui("Language unavailable. Refresh the list.",
                    "Język niedostępny. Odśwież listę.")));
                return;
            }
            syncing=true;
            try
            {
                engine.SelectedIndex=1;
                language.SelectedIndex=slot;
            }
            finally { syncing=false; }
            State("");
            RefreshButtons();
        }

        private void AddModelPicker(ModelPanel panel,bool available)
        {
            if (!available)
            {
                AddSetup(panel);
                return;
            }
            panel.HasPicker=true;
            var picker=new ComboBox { Name="modelLanguage",DropDownStyle=ComboBoxStyle.DropDownList,
                AccessibleName=Ui("Tesseract language","Język Tesseract") };
            picker.SetBounds(22,109,380,30);
            panel.Controls.Add(picker);
            int firstMissing=-1;
            foreach (var model in ModelStore.Catalog)
            {
                bool present=Array.IndexOf(tess,model.Code)>=0;
                string detail=present ? Ui("Installed","Zainstalowano") : (model.Length/1000000.0).ToString("0.0")+" MB";
                if (!present && firstMissing<0) firstMissing=picker.Items.Count;
                picker.Items.Add(ReaderName(model.Code)+"  ·  "+detail);
            }
            var detailText=LabelAt(panel,"",22,141,380,60,9,false);
            detailText.Name="modelDetails";
            var use=ActionAt(panel,"",22,207,214,delegate { });
            use.Name="getModel";
            Style(use,true);
            string offlineLabel=Ui("From file…","Z pliku…");
            var offline=ActionAt(panel,offlineLabel,246,207,156,delegate { });
            offline.Name="importModel";
            picker.SelectedIndexChanged+=delegate {
                var item=ModelStore.Catalog[picker.SelectedIndex];
                bool present=Array.IndexOf(tess,item.Code)>=0;
                use.Text=present ? Ui("Use language","Użyj języka") : Ui("Download and use","Pobierz i użyj");
                offline.Enabled=!present;
                detailText.ForeColor=ink;
                detailText.Text=present ? Ui("Tesseract is ready to read this language offline.",
                    "Tesseract może już czytać ten język offline.") :
                    Ui("Download from GitHub or choose a local file. Text and images stay on your PC.",
                       "Pobierz z GitHuba lub wybierz plik z dysku. Tekst i obrazy zostają na komputerze.")+
                    "\nTesseract  ·  "+item.FileName;
            };
            picker.SelectedIndex=Math.Max(firstMissing,0);
            use.Click+=async delegate {
                var item=ModelStore.Catalog[picker.SelectedIndex];
                if (Array.IndexOf(tess,item.Code)>=0)
                {
                    panel.Requested=item.Code;
                    panel.DialogResult=DialogResult.OK;
                    return;
                }
                await InstallModel(panel,item,null,detailText,offline,offlineLabel);
            };
            offline.Click+=async delegate {
                if (panel.Transfer!=null) { panel.Transfer.Cancel(); return; }
                var item=ModelStore.Catalog[picker.SelectedIndex];
                string fileName;
                try
                {
                    using (var dialog=new OpenFileDialog {
                        Title=Ui("Choose ","Wybierz ")+item.FileName,
                        Filter=item.FileName+"|"+item.FileName+"|Tesseract (*.traineddata)|*.traineddata",
                        CheckFileExists=true,RestoreDirectory=true,DereferenceLinks=false })
                    {
                        if (dialog.ShowDialog(panel)!=DialogResult.OK) return;
                        fileName=dialog.FileName;
                    }
                }
                catch (Exception ex) when (PlaybackStore.Unavailable(ex) ||
                    ex is System.Runtime.InteropServices.ExternalException)
                {
                    detailText.Text=Ui("Could not open the file. Try another location.",
                        "Nie można otworzyć pliku. Spróbuj w innej lokalizacji.");
                    return;
                }
                await InstallModel(panel,item,fileName,detailText,offline,offlineLabel);
            };
        }

        private async Task InstallModel(ModelPanel panel,ModelStore item,string source,Label message,
            Button cancel,string offlineLabel)
        {
            if (panel.Transfer!=null || running || reading || closing || pickingChoice) return;
            using (var transfer=new CancellationTokenSource())
            {
                panel.Transfer=transfer;
                foreach (Control control in panel.Controls)
                    if (control is ComboBox || (control is Button && control!=cancel)) control.Enabled=false;
                cancel.Text=Ui("Cancel","Anuluj");
                message.ForeColor=ink;
                message.Text=source==null ? Ui("Downloading and verifying…","Pobieranie i sprawdzanie…") :
                    Ui("Verifying the file…","Sprawdzanie pliku…");
                try
                {
                    transfer.CancelAfter(TimeSpan.FromSeconds(60));
                    await Task.Run(delegate {
                        string root=PlaybackStore.Folder();
                        if (source==null) item.Download(root,transfer.Token);
                        else item.Import(root,source,transfer.Token);
                    });
                    if (!panel.IsDisposed)
                    {
                        panel.Requested=item.Code;
                        panel.DialogResult=DialogResult.OK;
                    }
                }
                catch (Exception ex) when (PlaybackStore.Unavailable(ex) || ex is WebException ||
                    ex is OperationCanceledException || ex is InvalidOperationException)
                {
                    if (panel.IsDisposed) return;
                    message.ForeColor=Color.Maroon;
                    if (transfer.IsCancellationRequested)
                        message.Text=Ui("Cancelled or timed out. Try again.","Anulowano lub upłynął limit czasu. Spróbuj ponownie.");
                    else if (ex is InvalidDataException)
                        message.Text=Ui("File verification failed. Choose the correct version or download it here.",
                            "Nieprawidłowy plik. Wybierz właściwą wersję lub pobierz ją tutaj.")+"\n"+item.FileName;
                    else if (ex is WebException)
                        message.Text=Ui("GitHub is unavailable. Try again or choose a local file.",
                            "Brak połączenia z GitHubem. Spróbuj ponownie lub wybierz plik z dysku.");
                    else message.Text=Ui("Could not save this language. Check disk space and folder permissions.",
                        "Nie można zapisać języka. Sprawdź wolne miejsce i uprawnienia do folderu.");
                }
                finally
                {
                    panel.Transfer=null;
                    if (!panel.IsDisposed)
                    {
                        foreach (Control control in panel.Controls) control.Enabled=true;
                        cancel.Text=offlineLabel;
                    }
                }
            }
        }
    }
}
