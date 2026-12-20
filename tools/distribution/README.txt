ScriptNeko — one application for Windows and Linux

Extract the entire ZIP into a new, writable folder with a short path.
The first installation requires internet access. Use these instructions for
this online package. The offline guide describes a different launcher.

Windows
  Open PowerShell in the extracted folder. Run these commands in order:
    .\Install.ps1 -Profile desktop -GameAssets
    .\Start.ps1

  The installer downloads Python and the locked dependencies. -GameAssets
  includes optional packages used by native game profiles. Wait for the
  installer to finish successfully before starting the application.

Linux
  Install uv 0.13.0. From the extracted folder, run:
    (cd system/app && uv sync --locked --no-dev --extra server --extra game-assets --python 3.14.8) && sh Start.sh

  Open the local address printed by ScriptNeko and finish browser setup.
  Launch options are shared with the application CLI, including --data-dir,
  --profile local|team, --host and --port. Local access is the default.

Folder guide
  system/app/ contains the shared application, built-in resources and user manual.
  ScriptNeko-source.zip beside app.py contains the complete editable source,
  build material, tests and internal development documentation. Extract it into
  a separate new directory when you need those files.
  Installed user plugins, projects, configuration and database are kept in the
  selected data directory, independently of this application directory.
  The default Windows data location is %LOCALAPPDATA%/ScriptNekoV3/data.
  The default Linux data location is $XDG_DATA_HOME/scriptneko-v3, or
  ~/.local/share/scriptneko-v3 when XDG_DATA_HOME is not set.

This is an online source-bootstrap package. A self-contained offline application
launcher named ScriptNeko.exe is not included. ScriptNekoPatcher.exe inside the
application is the separate game-patch installer, not an application launcher.

Manual: system/app/docs/site/index.html
First launch: use the Windows or Linux commands above.
Backup/update: system/app/docs/site/operations/backups-and-updates.html
Source and licenses: SOURCE.txt and system/app/LICENSING.md
Exact product version and file hashes: RELEASE.json

Run maintenance tools from system/app with its .venv interpreter.
Keep system/app together. Updates must preserve the selected user data directory
and use the documented backup and recovery process.
