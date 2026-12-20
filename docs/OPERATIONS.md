# Installation and operations

ScriptNeko uses one application for Windows desktop and Linux/server deployments. The default local port is **20134**; application files and user data are separate. Start with the [installation guide](en/getting-started/installation.md). Historical R01/E10/V3 reports describe the exact packages they tested, not every later release.

## Offline distribution

Extract the complete offline ZIP. On Windows run `ScriptNeko.exe`; on Linux run `sh Start.sh`. Keep `system/app/` with `system/runtime/`. Both x64 runtimes and selected dependencies are bundled; ordinary startup does not run pip, uv or a downloader. Windows requires x64; Linux requires x86-64 and glibc 2.34 or newer. The recorded Linux acceptance uses Ubuntu 24.04/WSL; other distributions are not automatically certified. See [distribution](en/operations/distribution.md).

Windows graphical startup shows a logo/splash and opens the default browser once its own server is ready. The tray menu opens the browser or exits the owned process. Closing a browser tab does not stop the server. `system/launcher/Start.ps1` is an optional automation helper. Explicit diagnostic/recovery commands retain console support. Use `--profile team --no-browser` for headless operation.

First launch opens a browser setup wizard for the administrator, interface language, display mode and palette. Passwords require at least 15 characters. Setup requires the complete short-lived loopback link; its capability is a URL fragment, never a query parameter. A remote operator can use an SSH loopback tunnel. Once an administrator exists, including an inactive account, setup stays closed. [First account and recovery](en/administration/users-and-sharing.md).

To test setup independently, choose syntax matching your terminal:

```powershell
.\ScriptNeko.exe --data-dir "$env:TEMP\ScriptNeko-wizard-test-1" --port 20135
```

```bat
.\ScriptNeko.exe --data-dir "%TEMP%\ScriptNeko-wizard-test-1" --port 20135
```

PowerShell expands `$env:TEMP`; CMD expands `%TEMP%`. A literal `$env:TEMP` in CMD is not a valid Windows folder path. Use a fresh test directory, not deletion of your normal database. Stop the test instance before using another fresh directory or choose an unused port.

Online AI, web research, tunnels and repositories still need configured services/network access. Bundled libraries supply neither API keys nor offline versions of hosted models.

## Source checkout and online bootstrap

The source/developer installation remains available. Extract trusted code into a new writable directory, not over an active installation:

```powershell
.\Install.ps1 -Profile desktop -Gemini
.\Start.ps1
```

The installer downloads pinned uv 0.13.0 from its official release and checks the script's SHA-256, then obtains managed CPython 3.14.8 and installs `uv.lock`. `.runtime`/`.venv` belong to that code copy. Do not move a virtual environment; rerun the installer. Final CPython `>=3.14.8,<3.15` is required; alpha/beta/RC are rejected. `Start.ps1` validates with a stdlib `-I -S` helper before `.pth` hooks, administrator setup or application imports. Existing older environments require installation again. Windows PowerShell 5.1 is sufficient without administrator privileges; follow your administrator's policy for running scripts.

First-run browser setup is the current default. Explicit offline bootstrap/recovery tools are for deliberate operator use and prompt without password echo. Later launches preserve accounts. Ctrl+C stops a console server. One process owns a data directory even if another port is selected. Windows reserves the address/port before Waitress; another directory cannot bind the same endpoint either. Restart closes previous connections before rebinding, with no forced port sharing. IPv4/IPv6/localhost coverage is recorded in [M06 results](development/M06_RESULTS.md).

```powershell
.\Start.ps1 -DataDir 'D:\ScriptNeko data' -Port 20134
```

Selection order: explicit `-DataDir`/`--data-dir`, `SCRIPTNEKO_DATA_DIR`, platform default. Windows defaults to `%LOCALAPPDATA%\ScriptNekoV3\data`, or `~/AppData/Local/ScriptNekoV3/data` if LOCALAPPDATA is absent. Linux uses `$XDG_DATA_HOME/scriptneko-v3`, otherwise `~/.local/share/scriptneko-v3`. Nearby config/database files never change this selection. An explicit empty path is invalid. Relative paths resolve against the invoking working directory; shortcuts/services should use absolute paths.

Before upgrading, identify the actual old data directory. Starting without it may create a separate empty installation. The installer neither moves data nor updates shortcuts. Do not copy only config into new code.

Inspect selection without starting a server, reading a database or creating a directory:

```powershell
.venv\Scripts\python.exe app.py --print-data-dir
.venv\Scripts\python.exe app.py --data-dir 'D:\ScriptNeko data' --print-data-dir
```

Bootstrap/server print the selected path before writes. `Start.ps1` resolves it once and forwards it to both. Check the path before creating accounts. [Data-directory contract](development/DATA_DIRECTORY.md).

## Dependency profiles and Linux

| Profile | uv command | Purpose |
| --- | --- | --- |
| server | `uv sync --locked --no-dev --extra server` | Web UI, Waitress and HTTP plugins. |
| desktop | `uv sync --locked --no-dev --extra desktop` | Server features plus standard-interpreter Tk/Win32 on Windows. |
| Gemini | Add `--extra gemini` | Google SDK for that provider. |
| dev | `uv sync --locked` | Tests, Ruff, Waitress and provider-test Gemini SDK. |

The desktop profile does not invent a pip dependency for Tk; the interpreter provides it and the installer checks it. ChatGPT/DeepSeek use host HTTP dependencies. Missing Gemini extra produces a plugin error. If an older installation enabled Gemini, either include its extra or explicitly disable it before backup. Upgrade checks requirements of every enabled plugin. Current installers also expose optional MCP/game-assets extras; select all required extras when reinstalling because synchronization may remove unselected ones.

With final Python 3.14.8 and uv 0.13.0 on Linux:

```sh
uv sync --locked --no-dev --extra server
uv run --locked --no-dev --extra server python app.py --data-dir "$HOME/.local/share/scriptneko-v3"
```

For the offline package, use bundled `Start.sh` instead; it needs no dependency installation. Native Windows overlay is unavailable on Linux; browser overlay remains. [Linux/server setup](en/operations/server.md), [historical fresh Linux acceptance](development/R01_LINUX_RESULTS.md). A configured CI job is not proof that remote CI ran.

## Project creation, exports and extensions

Empty project creation writes ownership evidence under `project-creations`. After 503 refresh the catalog first: commit may have succeeded without acknowledgement. Repeated creation with an occupied folder returns 409 rather than creating a second identity. Startup preserves committed projects and removes only unchanged empty directories owned by a rolled-back creation. `Project creation requires storage recovery` requires preserving the directory/journal, not editing IDs or deleting folders. Foreign files or staging without evidence require review. Controlled backup/data migration reconcile validated journals only in their working copy.

After stopping the server, inspect derived exports:

```sh
uv run --locked python tools/export_inventory.py --data-dir '<data-directory>'
```

The read-only report compares `exports/{document_id}` against metadata/current projection, including changed/unknown/missing copies and measured bytes. It does not clear history/receipts or run migrations. `matches_current_projection` means byte equality, not deletion authorization.

Derived exports are limited to 4 GiB per installation/1 GiB per project. Automatic retention keeps the two newest generated snapshots per document; historical/unrecognized files remain and count toward storage. At the limit an edit remains committed while export may stay `pending`. Inspect inventory and preserve needed snapshots before retry. [Export contract](development/PROJECT_EXPORTS.md).

To resume interrupted ZIP import, reopen the saved wizard draft with the same administrator and select the same ZIP. Keep name, folder and upload ID. The host verifies ownership/content and completes registration or returns its receipt. Never change identity to force retry. Conflicts may mean changed files, missing journals or copied directories. Preserve data and `import-recovery`; do not rewrite IDs. New format 2 backup/restore carries verified pending-import ownership. Format 1 backups remain readable but do not authorize automatic resumption of a published pending import. Staging names alone do not prove deletion ownership. [Import contract](development/PROJECT_IMPORTS.md).

Create a project, select its source/target languages and matching recipe/provider, import files and inspect preview before translation. Translation-provider keys belong in Global Settings → Translation → AI providers; other integration settings remain under Plugins. Edits use revision checks; exports use current translations in the document format.

Trusted extensions belong in their supported plugin/appearance installation location. Restart and enable plugins; choose web themes under Appearance and native themes in native options. Plugin code runs with process privileges. Carry your compatible extensions into an updated installation; verify with [plugin SDK](PLUGINS.md) and [appearance contract](APPEARANCE.md).

A synthetic end-to-end source-installation smoke test, without keys/private projects/paid services:

```powershell
.venv\Scripts\python.exe tools\release_smoke.py 'D:\Receipts\new-smoke'
```

The new output directory contains project→provider→edit→export→backup→upgrade→restore verification, including theme/device preferences. It does not launch a game.

## Local, LAN and tunnels

Local defaults to loopback. Explicit source-installation LAN sharing:

```powershell
.\Start.ps1 -Profile team -BindHost 0.0.0.0 -DataDir 'D:\ScriptNeko data'
```

Team disables Local Device, hooks, native launch and operations requiring direct loopback. The web editor/browser overlay remain. Accounts/project permissions still apply; guests need deliberate project activation. Never share the administrator account.

One Waitress process uses 32 threads. Socket.IO uses HTTP long polling; WebSocket upgrade is disabled because this server does not support it. The tested profile is a small team, not a large-organization capacity guarantee. Do not run multiple workers against one data directory or a shared network filesystem.

Cloudflare Quick Tunnel is optional. Starting the server does not create a tunnel; an administrator enables the plugin and generates a link. Use team profile for public sharing even when the tunnel connects to 127.0.0.1.

Persistent public access needs TLS at a reverse proxy; bind the app to loopback and do not expose its port to the internet. While stopped, configure `SESSION_COOKIE_SECURE:true` and exact `TRUSTED_PROXY_NETWORKS`, never 0.0.0.0/0. The proxy must replace untrusted forwarding headers, preserve public Host, set X-Forwarded-Proto/For, disable stream buffering and allow at least 60-second timeouts. The host trusts scheme only from declared peers, never identity headers.

A Linux test behind actual nginx/TLS:

```sh
python tools/verify_team_tls.py --output /tmp/neko-tls-new-run --nginx /path/to/nginx
```

It requires server dependencies/nginx/openssl, a new output directory and uses synthetic data/certificates on loopback. It verifies login, CSRF, heartbeat, edit conflict, reconnect and member revocation, installs no system CA and closes owned processes. [Evidence and limits](development/R02_TEAM_TLS_RESULTS.md).

## Backup and recovery

Stop the server, native overlay and external writers. Current factories/maintenance tools respect `.scriptneko.lock`; older code/external editors may not. Do not delete the lock file: the OS releases its lock after process death while the file remains. Independent servers need independent data directories.

From the **currently used code**:

```powershell
.venv\Scripts\python.exe tools\installation.py backup --data-dir 'D:\ScriptNeko data' --output 'D:\Backups\neko-before-update.zip'
.venv\Scripts\python.exe tools\installation.py verify 'D:\Backups\neko-before-update.zip'
.venv\Scripts\python.exe tools\installation.py restore 'D:\Backups\neko-before-update.zip' --to 'D:\Recovered\neko'
```

Backup includes the SQLite database through its backup API (including WAL), config, projects.json, installation-id, projects, recipes, plugin_data, devices, bin and allowlisted code. Empty directories remain; logs/interpreter caches are excluded. SHA-256 detects corruption; restore also validates SQLite and migration registry. Integrity is not an author signature. Never run an unknown backup.

Read-only identity preflight with an owned backup:

```powershell
.venv\Scripts\python.exe tools\installation.py preflight --data-dir 'D:\ScriptNeko data' --backup 'D:\Backups\neko-identity.zip' --output 'D:\Reports\identity.json'
```

The stopped installation's lease protects WAL copying, archive validation and read-only inspection of a private database copy. Reports expose counts, opaque identity/row hashes, integrity/FKs, relation maps and blocker codes; no content, accounts/folders, config or secrets. Backup/report names must be new, and reports outside the data directory. Exit 0 means no detected blockers, 2 means a report with blockers, 1 means tool failure; backup remains with exit 2. `ready` evaluates supported schema relations, not deployment authorization or completion of unrelated work.

Backups contain private data, configuration secrets/password hashes and drafts. They are not support reports/public bundles. Destination files/restore directories must not exist. After validation backup publication uses an atomic same-filesystem hardlink; unsupported hardlinks fail rather than silently changing semantics. Use a local target, then move the completed ZIP to your backup storage. POSIX ZIPs start 0600 even under permissive umask and retain that mode. Windows protection follows destination-directory ACLs. Verify/restore accept only STORED/DEFLATED ZIP methods and validate entries before reading manifests/decompressing.

Restore creates `code/` and `data/`. Run the restored code's installer, then Start with the full restored data path. Rollback restores **both** from the same backup: never point older code at a newer database or run old/restored copies as one installation. [Data adoption](development/DATA_ADOPTION.md).

Backups include interrupted native-import journals in devices. Resume only with unchanged sources; deleting the journal does not repair a partially recovered pair. Historical `.done`/`.progress` markers are adopted once into SQLite; uncertain files surface errors rather than automatically invoking AI. Inspect the upgraded copy with `python tools/queue_migration.py --data-dir '<data-directory>' report`. [Queue reconciliation and explicit renewed-cost consent](development/QUEUE_MIGRATION.md).

## Updates

1. Extract new code to a new directory. Add compatible custom plugins/themes and selected dependencies. Do not copy `.venv`.
2. Stop the old installation and create/verify its backup using old code.
3. From the new code/environment, prepare a separate candidate:

```powershell
.venv\Scripts\python.exe tools\installation.py upgrade 'D:\Backups\neko-before-update.zip' --to 'D:\Candidates\neko-new'
```

4. The tool restores staging, replaces code, runs factory/migrations in a separate process, and checks active plugins/theme. It starts neither HTTP, queue nor paid translation. Trusted plugin setup may run migrations. Failure/timeout does not publish the candidate or change the original; the original ZIP remains the rollback point.
5. Install/start `neko-new/code` against `neko-new/data`, then verify projects, exports and settings. The operator switches deliberately; the tool neither restarts the old process nor rewrites shortcuts.

`UPGRADE.json` binds backup hash, code and schema. A killed tool may leave `.scriptneko-recovery-*` staging, which is not a ready installation. Retry from backup into a new target; never merge partial staging into active data. Rollback loses post-backup changes unless separately recovered.

## Diagnostics and acceptance

`GET /healthz` exposes only ready/not_ready.503 can indicate shutdown, unreadable database or supervisor heartbeat older than 15 seconds; brief startup 503 is normal. Administrators choose checks under Global Settings → Diagnostics. `GET /api/v1/operations/support` lists options; `POST /api/v1/operations/support/reports` creates a private ZIP. Paid AI checks are off by default. [Support contract/retention](development/SUPPORT_DIAGNOSTICS.md).

```powershell
.venv\Scripts\python.exe tools\installation.py diagnose --data-dir 'D:\ScriptNeko data' --output 'D:\Reports\support.json'
```

The offline CLI reports runner `not_observed`, not a guessed process state. Its allowlist excludes config, logs, project names/content, paths, users, tokens and provider exception text. It never overwrites an existing report. API logs rotate at 5 MiB and error logs at 2 MiB with three backups each.

The online bootstrap package uses `python tools/build_release.py output/scriptneko.zip`. Its default compact layout places runnable files and the user handbook under `system/app/`; developer/security reports and tests are not loose application files. The same package includes complete preferred source, tests and build material in `system/app/ScriptNeko-source.zip`. Extract that archive into a separate directory for development. `--layout source` instead builds a flat full-source package. Equal allowlisted bytes yield equal ZIPs regardless of mtime. `RELEASE.json` records version/hashes; installation data, Node, venv and historical translator copies are excluded. A standard wheel is not the full user distribution. Offline packaging has separate native-runtime/build requirements. GPL licensing and third-party provenance are documented in [Third party](THIRD_PARTY.md) and repository licensing files; a successful build is not blanket publication clearance.

For a source release, run verification using its own extracted interpreter, from any working directory:

```powershell
& 'D:\ScriptNeko release\.venv\Scripts\python.exe' -I 'D:\ScriptNeko release\tools\verify_installation.py' --profile desktop --gemini --output 'D:\Receipts\new-desktop'
```

Use `--gemini` only if installed. Linux minimal server equivalent:

```sh
'/opt/ScriptNeko release/.venv/bin/python' -I '/opt/ScriptNeko release/tools/verify_installation.py' --profile server --output "$HOME/new-server-receipt"
```

Output must be new. Verification checks release hashes, interpreter/import provenance and selected dependencies, then synthetic project/translation/edit/export/recovery/server/backup flows. It ignores private SCRIPTNEKO settings/data. Receipt binds the manifest hash. Failures, missing SDK and timeout return nonzero without hiding other results.

Restart acceptance uses owned local/team fixtures, spaced data paths, two restarts, session retention and stale-command rejection. Source Windows uses PowerShell; Linux uses source launcher. Receipts are `restart-local/receipt.json`/`restart-team/receipt.json`. It never addresses an existing installation and closes owned child groups after parent replacement/exit.

```powershell
& 'D:\ScriptNeko release\.venv\Scripts\python.exe' -I 'D:\ScriptNeko release\tools\verify_restart.py' --launcher powershell --profile local --output 'D:\Receipts\new-restart'
```

Linux uses `--launcher source`. [Restart evidence](development/R02_RESTART_RESULTS.md). QA artifacts contain machine paths and synthetic workspaces; do not publish whole directories as support reports. CI retains receipts/logs, not databases/runtimes/recovery archives. A configured release-installation job is not proof it ran on both OSs.

## Operational recovery by subsystem

### Attachments, V11

Admin diagnostics expose `unfinished_uploads`, `pending_events`, `pending_cleanup`, `cleanup_errors`, without content/names/paths. Increasing cleanup errors require checking storage/permissions, not deleting receipts/queues or images by filename. Supervisor retries after at least 30 seconds; incomplete reservations older than 24 hours may be cleaned. The same worker recovers persisted operations. Logical deletion removes API visibility immediately even if unlink waits. Refresh events may repeat. Back up database and attachments together. Test V10→V11 on a copy. [Attachment contract](development/ATTACHMENTS.md).

### Document import and synchronization

Clients process at most 25 sources per batch; files commit individually. A partial result is not one project-wide rollback. Stop waits for the current batch. Timeout may follow commits: retry sync without forcing conflict overwrite. Manual import retains plan/choices and retries the same apply; 409 requires a new preview and review. Never delete receipts/baselines to force retries. `import_hook_invalidation_failed` means import committed but a cache/signal effect failed; normal apply retry retries invalidation. Old plans lacking context require a new preview. [Document imports](development/DOCUMENT_IMPORTS.md).

### Chat, V12

Back up the complete installation before upgrading. V12 adds chat_operations/chat_outbox and group revision; it neither rewrites history nor queues old messages. V11 code cannot read V12; rollback restores a matched backup. Refresh browser tabs after removed endpoints change. Support counters are `chat.pending_events`/`chat.delivery_errors`. `chat_delivery_failed` retries after at least 30 seconds; `chat_outbox_unavailable` concerns the worker. An offline recipient alone does not guarantee a delivery retry; HTTP history remains authoritative after reconnect. Never clear receipts/outbox manually. [Chat](development/CHAT.md).

### Guest entry

Current entry is `POST /api/v1/projects/{project_id}/guest-session`; old guest_login is removed. Refresh pages after process updates. This change required no database migration/forced guest logout; current flags/hash are rechecked when using grants. The in-process 20 attempts/IP/minute limit is shared across projects. 429 requires waiting; 503`guest_verification_unavailable` is a safe verification failure. Reset the challenge before explicit retry. [Guest entry and password rotation](development/GUEST_ENTRY.md).

### Local system browser-overlay window

Window frame/opacity/position controls require Windows, local profile, direct localhost and an active authorized account. Team/proxy/guest access is rejected. Callers register a separate v1 instance and cannot submit an arbitrary HWND/title. Refresh after restart and regenerate old BAT launchers that used title scanning. Controlled shutdown restores styles; a crash may require manually closing the browser window. A 503 response uses safe `overlay_window_os_failure`/`overlay_window_restore_failed` codes, not private desktop data. No native-renderer/database change was involved. [Overlay windows](development/OVERLAY_WINDOWS.md).

### Presence protocol

Refresh editor tabs after deployment. Old editor_presence_*/editor_wave/chat_join/presence_update/wave_received/user_status have no aliases; clients use `presence.v1.*`/`account.v1.*`. Restart clears only in-memory presence; reconnect restores selection. [Contract/ACK/schema](development/PRESENCE.md).

`presence_command_unavailable`/`realtime_authorization_unavailable` never open delivery after failure. Safe ACKs omit exception text. Socket handshake cookies are snapshots: changing account/guest grant over HTTP requires reconnect. Password changes, deactivation and current ACLs are checked independently on commands/delivery. Logout alone is not global revocation of every existing socket.

### Review and recipes

Removed `/review/get_data` is replaced by explicit preparation and paged [review-document reads](development/REVIEW_DOCUMENTS.md). Refresh dashboard/translator.409 means snapshot changed: reload preserving drafts.413 means 10,000 entries/16 MiB; data is not truncated. Preparation timeout does not prove no commit; retry recalculates without replacing existing translations. External conflicts require explicit resolution.

Recipe sources use recipe-sources/v1: 8 MiB, explicit encoding, no assigned recipe. Use smaller samples for 413 or choose correct encoding. Occupied folders conflict for create/import even outside database. [Recipe sources](development/RECIPE_SOURCES.md). Local decoding uses `/api/v1/recipes/samples/decode`, is read-only, administrator-only and limited to 8 MiB. [Recipe previews](development/RECIPE_PREVIEWS.md). Preserve revision/receipt records and tombstones during manual repairs; stop/back up first. Share recipe JSON through the wizard. [Recipe storage](development/RECIPES.md).

Verification timeout also terminates owned children (Windows process tree/POSIX process group); failed cleanup cannot be accepted as successful verification.

### Interrupted project retirement

Startup reconciles `project-retirements/{project_id}`: restore the folder if retirement did not commit, or finish committed quarantine cleanup. Never edit intent.json. 204 means retired even if an OS-locked quarantined file remains. Normal startup retries after release. Diagnostics record `Project retirement recovery pending` and project ID. Page refresh is not a cleanup command; another DELETE on a retired project returns 404.

On storage-recovery startup failure, preserve the entire directory and stop external writers. Review intent, database state, original folder and quarantine together. Do not resolve collisions/replaced inodes by deleting journals or changing identities. Preserve both versions for provenance review. Controlled backup/migrate-data reject unverified state; for valid intents they repair only the working copy, leaving source intact. [Retirement contract](development/PROJECT_LIST_AND_RETIREMENT.md).
