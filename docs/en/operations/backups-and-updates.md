# Backups and updates

[Manual index](../README.md) · [Troubleshooting](diagnostics.md)

A project ZIP is not a full installation backup. Recovery needs the database,
configuration, project/source storage, attachments and relevant installation
state together. Backups can contain credentials and private content; protect
them like the original data.

## Find your active data directory

Do this **before** copying any files. Start in the folder of the release you currently use. Include the same launch options as usual, especially a custom `--data-dir`. Write down the printed path and the release version.

Windows PowerShell

```powershell
.\ScriptNeko.exe --print-data-dir
```

Linux shell

```sh
sh Start.sh --print-data-dir
```

The example below uses three different locations. Replace the first path with your actual result and choose unused destinations for the other two. If the printed location is unexpected, check the shortcut or service options before continuing.

| Location on Windows | Purpose |
| --- | --- |
| `D:\ScriptNeko data` | Active installation data, the input to the backup |
| `D:\Backups\neko-before-update.zip` | New archive kept outside the installation |
| `D:\Recovered\neko` | New directory for the restore test |

## What to keep separately

- **Downloaded plugins.** The backup includes plugin state in `plugin_data/`
  and the bundled application code. It omits packages installed under
  `plugins/` in the data directory. Keep the original trusted ZIPs, package
  versions and a separate copy of that folder while the installation is stopped.
  An enabled plugin missing from the new installation can block upgrade validation.
- **Game files and movies.** Keep the original game installation, local video
  files and any exported subtitles. Movies stored by a browser stay in that
  browser profile. A saved subtitle track can be [reconnected](../features/videos.md#open-or-reconnect-a-video).
- **The matching release.** Retain the offline ZIP for restoring the launchers
  and runtimes. Keep backups outside the application and data directories.

## Create and verify

Stop the server, native overlay and any tools writing to that installation.
Use the version that last opened the data directory. For an offline package,
open a terminal in the top-level folder and use the bundled interpreter. The operation does not start the web server or
install dependencies.

```powershell
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py backup --data-dir 'D:\ScriptNeko data' --output 'D:\Backups\neko-before-update.zip'
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py verify 'D:\Backups\neko-before-update.zip'
```

On Linux:

```sh
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/installation.py \
  backup --data-dir /srv/scriptneko/data --output /srv/backups/neko-before-update.zip
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/installation.py \
  verify /srv/backups/neko-before-update.zip
```

For a source checkout, run its `.venv` interpreter and `tools/installation.py`
from the application directory instead. Destination files must be new.
The supported backup tool coordinates the installation lock and SQLite backup
state; copying a live database file alone is not equivalent.

### Check project identities before upgrading

As an alternative to the backup command, `preflight` creates and verifies a
new backup and checks the copied database for project identity conflicts.
Choose new file names outside the data directory.

```powershell
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py preflight --data-dir 'D:\ScriptNeko data' --backup 'D:\Backups\neko-preflight.zip' --output 'D:\Backups\neko-preflight.json'
```

If the report says `ready: false` (exit code 2), keep the backup and
investigate the listed conflicts before upgrading. The check leaves the
original data unchanged. A passing result still requires candidate testing.

### Test the backup before switching over

Record the application version and the data directory printed by `--print-data-dir`. Use a separate destination for the restore. Check that the restored copy contains the expected projects and that at least one dialogue, one attachment and one export can be opened where applicable. Keep the original installation stopped and intact until these checks pass.

## Restore safely

```powershell
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py restore 'D:\Backups\neko-before-update.zip' --to 'D:\Recovered\neko'
```

On Linux, use the same commands with the bundled interpreter.

```sh
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/installation.py \
  restore /srv/backups/neko-before-update.zip --to /srv/recovered/neko
```

Restore into a new directory and review its result. Never merge unknown backups
into a running installation. Hash verification detects corruption against the
manifest; it does not make an untrusted archive safe or prove its author.

The result has paired `code/` and `data/` directories. The backup does not copy
the offline package's outer launchers or native runtime directories. Retain a
verified matching package and explicitly select the restored `data/` directory
when starting it. The application source capsule travels with the backed-up
code inventory.

### Open the restored copy

Use the matching release you kept. Point it at the **data** subdirectory of the restored copy. Run just the command for your platform.

```powershell
.\ScriptNeko.exe --data-dir 'D:\Recovered\neko\data'
```

```sh
sh Start.sh --data-dir /srv/recovered/neko/data --profile local --no-browser
```

Sign in with an existing restored account. Open a known project and check the filename, entry key, saved translation and history of one recent edit. Compare an attachment and export a test document to a separate folder. If you get first-time setup or an empty workspace, stop that copy and check the selected path. Keep your original installation intact.

## Update

1. Use `--print-data-dir` with the old launch options to find the **actual data directory**.
2. Stop it and make a verified backup with the old code.
3. Extract the new offline release to a separate code directory and verify the
   package. Its runtime is included. For a source-bootstrap release, install
   its locked environment and all required extras instead.
4. From the new package, use its upgrade tool to prepare a separate candidate:

```powershell
.\system\runtime\windows-x86_64\python.exe -I -B system\app\tools\installation.py upgrade 'D:\Backups\neko-before-update.zip' --to 'D:\Candidates\neko-new'
```

On Linux, use the same upgrade tool.

```sh
system/runtime/linux-x86_64/bin/python3 -I -B system/app/tools/installation.py \
  upgrade /srv/backups/neko-before-update.zip --to /srv/candidates/neko-new
```

5. Check `UPGRADE.json` in the candidate folder. Start the new package with
   the candidate’s `data/` directory. Check installed plugins, sign in, open a
   project and test editing and export before switching over.

```powershell
.\ScriptNeko.exe --data-dir 'D:\Candidates\neko-new\data'
```

```sh
sh Start.sh --data-dir /srv/candidates/neko-new/data --profile local --no-browser
```

Migrations can change the schema. Do not point older code at already migrated
data to roll back. Restore the verified pre-update backup into another new
location. Work done after the backup needs separate recovery.

## Import and job recovery

Keep source files and the same draft/operation after an interrupted import.
Recovery journals and command receipts distinguish a committed result from an
unpublished attempt. Do not delete unknown staging directories or rewrite IDs
to force success. Uncertain paid AI calls require billing/state reconciliation,
not automatic retry.

See [diagnostics](diagnostics.md) for a privacy-conscious report and
[project packages](../features/export-and-patch.md#portable-project-packages) for moving editable project
content between installations.
