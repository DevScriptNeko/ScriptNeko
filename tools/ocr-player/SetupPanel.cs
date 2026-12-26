// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed partial class MainForm
    {
        private bool ChooseLanguage(bool standalone,out string requested)
        {
            requested=null;
            bool refreshed=false;
            while (true)
            {
                using (var panel=LanguageHelp())
                {
                    if (standalone)
                    {
                        panel.StartPosition=FormStartPosition.CenterScreen;
                        panel.ShowInTaskbar=true;
                        panel.TopMost=true;
                    }
                    var result=standalone ? panel.ShowDialog() : panel.ShowDialog(this);
                    if (result==DialogResult.Retry)
                    {
                        tess=TesseractReader.Languages();
                        refreshed=true;
                        continue;
                    }
                    requested=panel.Requested;
                    return result==DialogResult.OK || refreshed;
                }
            }
        }

        private void AddSetup(ModelPanel panel)
        {
            LabelAt(panel,Ui("Add Tesseract OCR","Dodaj Tesseract OCR"),22,13,380,36,14,true);
            var info=LabelAt(panel,Ui(
                "Read Japanese and more languages offline. Get the official Windows installer from GitHub or select it on disk.",
                "Czytaj po japońsku i w innych językach offline. Pobierz oficjalny instalator z GitHuba lub wskaż plik z dysku."),
                22,51,380,69,10,false);
            info.Name="setupStatus";
            var note=LabelAt(panel,"Tesseract 5.5.3  ·  Windows x64  ·  25.3 MiB",22,121,380,27,9,false);
            note.ForeColor=accent;
            var get=ActionAt(panel,Ui("Get installer","Pobierz instalator"),22,155,235,delegate {});
            get.Name="getEngine";
            Style(get,true);
            var file=ActionAt(panel,Ui("From file","Z pliku"),267,155,135,delegate {});
            file.Name="engineFile";
            var help=ActionAt(panel,Ui("Manual installation guide","Instrukcja instalacji ręcznej"),22,202,380,delegate {
                try
                {
                    using (Process.Start(new ProcessStartInfo(
                        "https://tesseract-ocr.github.io/tessdoc/Installation.html#windows") { UseShellExecute=true })) { }
                }
                catch (Exception ex) when (SetupError(ex))
                {
                    info.Text="https://tesseract-ocr.github.io/tessdoc/Installation.html#windows";
                }
            });
            help.Name="tesseractHelp";
            get.Click+=async delegate {
                await InstallReader(panel,info,file,null);
            };
            file.Click+=async delegate {
                if (panel.Transfer!=null) { panel.Transfer.Cancel(); return; }
                string path;
                try
                {
                    using (var dialog=new OpenFileDialog {
                        Title=Ui("Select the Tesseract 5.5.3 x64 installer","Wybierz instalator Tesseract 5.5.3 x64"),
                        Filter="Tesseract 5.5.3 x64 (*.exe)|*.exe",CheckFileExists=true,
                        Multiselect=false,RestoreDirectory=true,DereferenceLinks=false })
                    {
                        if (dialog.ShowDialog(panel)!=DialogResult.OK) return;
                        path=dialog.FileName;
                    }
                }
                catch (Exception ex) when (SetupError(ex))
                {
                    info.Text=Ui("Unable to select a file. Try another location.",
                        "Nie można wybrać pliku. Spróbuj w innej lokalizacji.");
                    return;
                }
                await InstallReader(panel,info,file,path);
            };
        }

        private static bool SetupError(Exception ex)
        {
            return ex is IOException || ex is InvalidDataException || ex is WebException ||
                ex is Win32Exception || ex is UnauthorizedAccessException || ex is ArgumentException ||
                ex is InvalidOperationException || ex is NotSupportedException || ex is TimeoutException ||
                ex is OperationCanceledException || ex is System.Security.SecurityException ||
                ex is System.Security.Cryptography.CryptographicException;
        }

        private static bool ConfirmSetup(ModelPanel panel)
        {
            return MessageBox.Show(panel,Ui(
                "Installer verified. Open Tesseract 5.5.3 now?\n\nChoose “Install for anyone using this computer” and keep the default Program Files folder. Windows may ask for administrator approval.",
                "Instalator sprawdzony. Otworzyć Tesseract 5.5.3?\n\nWybierz instalację dla wszystkich użytkowników i pozostaw domyślny folder Program Files. Windows może poprosić o zgodę administratora."),
                "Tesseract OCR",MessageBoxButtons.OKCancel,MessageBoxIcon.Information,
                MessageBoxDefaultButton.Button2)==DialogResult.OK;
        }

        // This is the only setup launch. No shell command, elevation request,
        // unattended switches, user-provided location or patch-supplied argument.
        private static async Task RunSetup(TesseractSetup setup)
        {
            using (var file=setup.OpenVerified())
            using (var child=Process.Start(new ProcessStartInfo(setup.FileName) {
                UseShellExecute=true,WorkingDirectory=Path.GetDirectoryName(setup.FileName) }))
            {
                if (child==null) throw new InvalidOperationException();
                await Task.Run(()=>child.WaitForExit());
            }
        }

        private Task InstallReader(ModelPanel panel,Label info,Button cancel,string local)
        {
            return InstallReaderCore(panel,info,cancel,local,TesseractSetup.PrepareAsync,
                ConfirmSetup,RunSetup,TesseractReader.Available);
        }

        internal async Task InstallReaderCore(ModelPanel panel,Label info,Button cancel,string local,
            Func<string,CancellationToken,Task<TesseractSetup>> prepare,Func<ModelPanel,bool> confirm,
            Func<TesseractSetup,Task> install,Func<bool> available)
        {
            if (panel.Transfer!=null || running || reading || closing || pickingChoice) return;
            if (available()) { panel.DialogResult=DialogResult.Retry; return; }
            var original=cancel.Text;
            var onTop=panel.TopMost;
            using (var transfer=new CancellationTokenSource())
            {
                panel.Transfer=transfer;
                foreach (Control control in panel.Controls)
                    if (control is Button && control!=cancel) control.Enabled=false;
                cancel.Text=Ui("Cancel","Anuluj");
                info.ForeColor=ink;
                info.Text=local==null ? Ui("Downloading and verifying the installer…","Pobieranie i sprawdzanie instalatora…")
                                      : Ui("Checking the installer…","Sprawdzanie instalatora…");
                try
                {
                    transfer.CancelAfter(TimeSpan.FromMinutes(2));
                    using (var setup=await prepare(local,transfer.Token))
                    {
                        transfer.Token.ThrowIfCancellationRequested();
                        if (panel.IsDisposed) return;
                        transfer.CancelAfter(Timeout.Infinite);
                        if (!confirm(panel))
                        {
                            info.Text=Ui("Installation cancelled. Windows OCR is still available.",
                                "Anulowano instalację. Nadal możesz korzystać z OCR w Windows.");
                            return;
                        }
                        transfer.Token.ThrowIfCancellationRequested();
                        if (available()) { panel.DialogResult=DialogResult.Retry; return; }
                        panel.Installing=true;
                        cancel.Enabled=false;
                        panel.TopMost=false;
                        info.Text=Ui("Finish setup in the Tesseract window. Languages will refresh automatically.",
                            "Dokończ instalację w oknie Tesseract. Lista języków odświeży się automatycznie.");
                        await install(setup);
                    }
                    if (panel.IsDisposed) return;
                    if (available()) panel.DialogResult=DialogResult.Retry;
                    else info.Text=Ui("Tesseract was not found. Install for all users in Program Files, then select Refresh.",
                        "Nie znaleziono Tesseracta. Zainstaluj go dla wszystkich w Program Files i kliknij Odśwież.");
                }
                catch (Exception ex) when (SetupError(ex))
                {
                    if (panel.IsDisposed) return;
                    info.ForeColor=Color.Maroon;
                    if (transfer.IsCancellationRequested || ex is OperationCanceledException ||
                        (ex is Win32Exception native && native.NativeErrorCode==1223))
                        info.Text=Ui("Cancelled or timed out. Try again.","Anulowano lub upłynął limit czasu. Spróbuj ponownie.");
                    else if (ex is InvalidDataException)
                        info.Text=Ui("Incorrect installer. Choose the official Tesseract 5.5.3 x64 file.",
                            "Nieprawidłowy instalator. Wybierz oficjalny plik Tesseract 5.5.3 x64.");
                    else if (ex is WebException || ex is TimeoutException)
                        info.Text=Ui("Could not download from GitHub. Try again or choose From file.",
                            "Pobieranie z GitHuba nie powiodło się. Spróbuj ponownie lub wybierz Z pliku.");
                    else info.Text=Ui("Could not open the installer. Check permissions or use the manual guide.",
                        "Nie można otworzyć instalatora. Sprawdź uprawnienia lub użyj instrukcji instalacji.");
                }
                finally
                {
                    panel.Transfer=null;
                    panel.Installing=false;
                    if (!panel.IsDisposed)
                    {
                        panel.TopMost=onTop;
                        cancel.Text=original;
                        foreach (Control control in panel.Controls) control.Enabled=true;
                    }
                }
            }
        }
    }
}
