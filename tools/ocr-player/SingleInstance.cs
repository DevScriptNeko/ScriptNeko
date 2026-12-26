// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Threading;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    // One recorder per interactive session. A distributed patch needs its own
    // player, otherwise opening game B's shortcut could show game A's patch.
    internal static class SingleInstance
    {
        internal static string Scope(string directory)
        {
            if (!File.Exists(Path.Combine(directory,"translation.snocr"))) return "Recorder";
            var root=Path.GetFullPath(directory).TrimEnd('\\','/').ToUpperInvariant();
            return "Player."+Key.Digest(Key.Utf8.GetBytes(root));
        }

        internal static void Run(string scope,Func<MainForm> create)
        {
            // The event exists before the UI starts. A second launch during
            // initialization is remembered without creating another form.
            bool first;
            using (var wake=new EventWaitHandle(false,EventResetMode.AutoReset,
                @"Local\ScriptNeko.OCR.Window.v1."+scope,out first))
            {
                if (!first) { wake.Set(); return; }
                using (var main=create())
                using (var requests=new System.Windows.Forms.Timer { Interval=180 })
                {
                    requests.Tick+=delegate {
                        if (wake.WaitOne(0)) main.RestoreSession();
                    };
                    main.Shown+=delegate { requests.Start(); };
                    Application.Run(main);
                }
            }
        }

        // Separate player folders and the recorder can coexist, but two
        // sessions must not paint over the same source window.
        internal static EventWaitHandle Claim(IntPtr target)
        {
            if (target==IntPtr.Zero) throw new ArgumentException("Missing capture window.");
            bool first;
            var claim=new EventWaitHandle(false,EventResetMode.ManualReset,
                @"Local\ScriptNeko.OCR.Capture.v1."+target.ToInt64().ToString("X"),out first);
            if (first) return claim;
            claim.Dispose();
            return null;
        }
    }

    internal sealed partial class MainForm
    {
        private EventWaitHandle captureOwner;

        internal void RestoreSession()
        {
            if (closing || IsDisposed) return;
            // Keep selection, draft, area picker and preferences intact.
            for (int i=Application.OpenForms.Count-1;i>=0;i--)
            {
                Form dialog=Application.OpenForms[i];
                if (dialog.Modal && dialog.Visible && dialog.Enabled)
                {
                    dialog.Activate();
                    return;
                }
            }
            if (inlineEdit!=null && inlineEdit.Visible && inlineEdit.Enabled)
            {
                inlineEdit.Activate();
                return;
            }
            if (!Enabled || !Visible) return;
            if (WindowState==FormWindowState.Minimized) ShowWindow(Handle,9); // SW_RESTORE
            Activate();
        }
    }
}
