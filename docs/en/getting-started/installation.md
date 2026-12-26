# Installation and first sign-in

[Manual index](../README.md) · [First translation](first-translation.md)

## Offline package

**Joining someone else's project?** [Open their invitation](shared-project.md) in a browser. Install ScriptNeko only if you will host your own workspace.

Use the offline ZIP for your operating system. **Download** opens the [ScriptNeko repository on GitHub](https://github.com/DevScriptNeko/ScriptNeko). Look under **Releases** for a packaged ZIP when available. GitHub’s automatic **Source code** archives require a separate development setup.

### Start on Windows

1. Extract the entire **Windows x64** ZIP to a new folder with a short path, such as `C:\ScriptNeko`.
2. Open that folder. Check that you can see **ScriptNeko.exe** and the **system** folder together. Double-click **ScriptNeko.exe** once.
3. Wait for the browser to open. [Create your first account](#first-account), or sign in with your existing account. If the browser stays closed, [use the tray icon](#windows-startup-and-stopping).

The extracted package includes an offline copy of the user instructions at `system/app/docs/site/index.html`.

**Using Screen OCR?** Check whether the game's language is already available in the [native overlay](../features/screen-ocr.md#start-translating). You can use Windows OCR or [add Tesseract and language models](../features/screen-ocr.md#install-tesseract-and-add-a-language). The Japanese bundle contains models and requires a separate reader. For an offline PC, bring the installer and model files with you.

**Only playing a subtitle patch?** [Open the supplied Windows player](../features/screen-ocr.md#play-a-translation). You can skip the workspace setup.

### Start on Linux

Use the package that includes **Linux x86-64**. Extract it to a new directory, open a terminal there and run `sh Start.sh`. The included runtime requires glibc 2.34 or newer. ARM and musl-based distributions need a different runtime. A Windows-only ZIP cannot start on Linux.

Wait for the browser to open and [create the administrator account](#first-account). For a machine without a desktop, follow the [server setup guide](../operations/server.md#browser-setup-on-a-headless-server).

### Before an update

Stop the old copy from its tray icon and follow [Backups and updates](../operations/backups-and-updates.md) before launching a different version with the same project data.

The package includes Python and the application libraries. Starting it does
not download dependencies. Online AI, external metadata, sharing tunnels and
plugin catalogues require access to their services. Some [movie previews](../features/videos.md#local-previews-for-older-games)
also require a separate decoder.

## First account

Choose the [interface language](../reference/interface-languages.md).
   Enter your administrator username and the same password twice
   (15–1,024 characters). Select **Continue**.

On **Your workspace**, choose the color palette and display mode.
   A fresh setup defaults to light mode. Select **Create workspace**.

When **Projects** opens, choose **Create first project** on an empty workspace or **New project** if you already have projects. You can now start a translation.

- [Practice on three lines](../features/import-json.md) without a game or an AI account.
- [Select a Steam game](first-translation.md) on the local Windows PC.
- [Choose a game folder](first-project.md#choose-a-game-folder) for a standalone release, trial or an installation outside the library.
- [Resume an unfinished project](first-project.md#resume-a-draft) with the same account.

Later launches keep your account. At **Welcome back**, enter your username and password and choose **Sign in**.

If the account was created but saving preferences or automatic sign-in failed,
use the normal sign-in page with that account. Change your appearance in Settings. If the setup link has expired and no administrator exists, stop ScriptNeko and relaunch it to obtain a fresh link.

Never give collaborators the administrator password. Create separate accounts
and assign project permissions under [Users and sharing](../administration/users-and-sharing.md).
If you forget the password, follow [offline administrator recovery](../administration/users-and-sharing.md#forgotten-administrator-password).

## Startup options

For everyday Windows use, the tray menu below is enough. [Advanced setup](#advanced-setup) covers separate test workspaces and servers.

### Windows startup and stopping

Double-click `ScriptNeko.exe`. Its logo and splash show startup milestones while
the local application initializes. Ordinary startup does not show a black console
or scan every release file. For a full integrity scan, run `.\ScriptNeko.exe --verify-package` in PowerShell from the extracted folder.
The splash waits for the launched server's readiness before finishing.

If the browser does not appear, use the tray icon to reopen it. The default
address for an existing installation is `http://127.0.0.1:20134/`. A new
installation needs the complete setup link instead. For startup errors,
see [Diagnostics](../operations/diagnostics.md#when-the-browser-does-not-open).

After startup, the ScriptNeko icon remains in the Windows notification area.
Use **Open ScriptNeko** to return to the browser or **Exit ScriptNeko** to stop the local
application. Closing a browser tab alone leaves the local server running.
The tray controls only the process started by that launcher.

`system/launcher/Start.ps1` is an optional helper for PowerShell automation and
parameters. It is not another installation step and is not required for daily
use. Explicit diagnostics and administrator recovery retain console/output
support. Ordinary graphical startup shows only the splash before the browser opens.

## Advanced setup

Skip this section if you can already open your projects and do not need a separate installation.

### Try the first-run wizard again safely

Start a separate test installation from the extracted package directory.
Choose the example for your terminal.

PowerShell:

```powershell
.\ScriptNeko.exe --data-dir "$env:TEMP\ScriptNeko-wizard-test-1" --port 20135
```

Command Prompt (CMD):

```bat
.\ScriptNeko.exe --data-dir "%TEMP%\ScriptNeko-wizard-test-1" --port 20135
```

`$env:TEMP` is PowerShell syntax. `%TEMP%` is CMD syntax. A literal `$env:TEMP`
in the printed data directory indicates that the PowerShell example was entered
in CMD. The colon is invalid in that folder name and can produce WinError 123.
Use the matching example so the shell expands a real absolute path.

The new data directory has no administrator, so the browser opens setup. Your
normal account and projects remain in their existing directory. To replay after
creating the test administrator, exit that test instance from its tray icon and
use another fresh directory, such as `ScriptNeko-wizard-test-2`. If the chosen
port is occupied, select another unused loopback port. Do not delete the normal
database to force first setup.

### Browser setup on a server

For a headless local launch, pass
`--no-browser` to `ScriptNeko.exe` or `Start.sh`. The optional PowerShell
wrapper uses `-NoBrowser`. The team profile never opens the browser.

In console mode, the launcher prints a first-run link valid for 30 minutes. Its token is in
the URL fragment, removed by the setup page and sent only in a request header.
Opening `/setup` without that complete link cannot create an administrator.
The setup endpoint accepts only a direct loopback browser connection. It rejects
LAN peers, proxy forwarding headers and misleading Host names. Once any
administrator exists, including an inactive account, first setup stays closed.

For a remote Linux host, open an SSH loopback tunnel for this one-time wizard. Replace `user@server` with your SSH login and hostname.

```sh
ssh -L 20134:127.0.0.1:20134 user@server
```

Then open the complete link printed by the server in your own browser. An
alternative for unattended deployment is the explicit offline bootstrap tool.
Do not publish the setup link, enter it in a public proxy URL, or put its secret
in a query parameter. A restarted unconfigured launcher issues a fresh link.

## Keep data separate from application files

| Platform | Default data directory |
| --- | --- |
| Windows | `%LOCALAPPDATA%\ScriptNekoV3\data` |
| Linux | `$XDG_DATA_HOME/scriptneko-v3`, otherwise `~/.local/share/scriptneko-v3` |

An explicit data directory takes precedence over `SCRIPTNEKO_DATA_DIR`, which
takes precedence over the platform default. Console startup prints the selected directory. To check the selected path without
starting a server, run `.\ScriptNeko.exe --print-data-dir` or
`sh Start.sh --print-data-dir` without any path override. Use an absolute path in shortcuts and services.

To check a custom Windows data location before opening it, run the first command below. The second launches the app using that location.

```powershell
.\ScriptNeko.exe --data-dir 'D:\ScriptNeko data' --print-data-dir
.\ScriptNeko.exe --data-dir 'D:\ScriptNeko data'
```

On Linux use `sh Start.sh --data-dir /srv/scriptneko/data`.
A blank installation
can mean a different data directory is in use. If setup appears unexpectedly, check the selected path before creating an account or project. For project data, use a supported filesystem such as NTFS or ext4. An exFAT data directory can prevent an import.

## Other deployment modes

- [Linux/server installation](../operations/server.md) uses the same application.
- [Updates and recovery](../operations/backups-and-updates.md) require a verified backup.
- [Licenses and source](../reference/licenses.md) explains the included source archive.
