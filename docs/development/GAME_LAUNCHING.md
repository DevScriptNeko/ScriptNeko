# Launching a project's game on the local Windows host

## Implementation plan

1. Add a compact **Run game** menu immediately after **Apply translation** in the
   editor. The first use asks the user to choose an executable in the native
   Windows file dialog. Choosing a file never starts it.
2. Keep this capability in the host, outside engine plugins and project data.
   Store the shared game root and executable binding per project and administrator in this local
   installation. Do not include machine paths or launch authority in project
   exports, imports, plugin payloads, or browser storage.
3. Require an active administrator, a direct loopback connection, the normal
   authenticated browser session and CSRF protection. Remote access must not
   open a dialog or start a process on the server. No HTTP command may accept
   an executable path, command line, arguments, working directory or URI.
4. Use a native picker with an EXE filter. Validate the selected local executable,
   reject network and linked paths, and bind its identity and checksum. Recheck
   before launching; a changed binary requires another explicit selection.
5. Launch only after the separate explicit **Run** action, with a fixed executable
   path, no shell, no user-supplied arguments, and its own parent as working
   directory. Avoid passing ScriptNeko credentials into the child environment.
   Do not register games as server-owned children killed during server shutdown.
6. Give native selection and launch commands stable operation IDs. A lost HTTP
   acknowledgement must not cause an automatic second launch. Show progress and
   the result without a permanent background polling loop. A process being
   started does not prove that its game window opened successfully.
7. Verify focused service and HTTP authorization tests with injected pickers and
   process launchers. Check desktop, tablet and mobile menus in light and dark
   themes using an isolated browser fixture. Never execute an installed game or
   open a real native picker as part of automated verification.

Library metadata is not enough to safely guess the correct executable: games
can contain launchers, uninstallers and several binary variants. The initial
implementation therefore uses explicit native selection for all projects,
including games originally discovered in Steam, GOG or Epic. Future store launch
support must use a trusted documented store launch binding, not a command line
read from an imported project or an arbitrary executable found in a folder.

## Native host implementation

`scriptneko.adapters.local_game_launcher.LocalGameLauncher` is the application
port. Its constructor accepts a private installation directory, an
`authorize(actor_id, project_id)` callback, and optional injected picker,
initial-directory resolver, process-launcher and executor ports. Production wiring uses
`data_root/game-launcher`; this directory is outside all project exports.

The public methods are:

| Method | Result |
| --- | --- |
| `location(actor, project_id)` | Shared root name, executable filename and opaque installation revision |
| `select(actor, project_id, operation_id)` | Durable asynchronous selection receipt; does not launch |
| `select_directory(actor, project_id, operation_id)` | Native folder selection updates the same binding |
| `launch(actor, project_id, operation_id, expected_revision=...)` | Durable asynchronous explicit launch receipt tied to the displayed installation |
| `lease_directory(actor, project_id, expected_revision=...)` | Private application lease excludes overlapping launch, selection and application |
| `status(actor, project_id, operation_id)` | Owner-bound current receipt |
| `events(actor, project_id, operation_id)` | Receipt revisions and `None` heartbeats; ends at a terminal state |
| `clear(actor, project_id)` | Removes the EXE; preserves the game root and idempotency receipts |
| `stop()` | Stops new work and closes the native chooser; never terminates a game |

Project and operation IDs are exactly 32 lowercase hexadecimal characters.
Actor IDs are positive integers. The only public operation fields are
`success`, `operation_id`, `kind`, `state`, `revision`, `binding` and `error`.
No response includes a path, file identity, checksum, environment or command
line. Errors use fixed messages without native exception details.

Selection states are `selecting`, then `selected`, `cancelled` or `failed`.
Launch states are `launching`, then `launched`, `failed` or `uncertain`.
`launched` means CreateProcess returned; it does not confirm that a game window
opened, DRM succeeded or the process remained running.

The SQLite ledger uses `synchronous=FULL` transactions. The complete launch
intent is committed before the process port is entered. Replaying an existing
operation returns its receipt and never schedules another process. After a
server restart, unfinished launch commands become `uncertain`; unfinished
selections fail without reopening a native dialog. The same reconciliation
runs after a worker loses its final database acknowledgement, so recovered
storage cannot leave the event stream waiting forever. An exception after
entering the launch port is conservatively uncertain, including an OS error.

The ledger retains operation IDs rather than pruning them and accidentally
allowing a historical retry to launch again. It has a hard limit of 100,000
operations, at most four in-process queued/running actions, one native chooser
and one pending action for each account/project binding. Capacity exhaustion
refuses new work. Clearing an executable binding retains the launch ledger.
The runtime owns this adapter and its executor under the installation's normal
exclusive data-directory lifecycle.

`local_game_native.pinned_executable` uses the existing handle-relative local
path implementation. The new `open_readonly(..., prevent_changes=True)` mode
holds every ancestor and the selected file with Windows `FILE_SHARE_READ`,
denying writes and deletion during inspection and CreateProcess. Reparse
points, junctions, UNC/device paths, remote drives, DOS aliases, alternate
streams and non-regular files fail closed. The executable is never reopened
after validation through an unpinned ancestor chain.

The file must have an `.exe` suffix and valid bounded DOS/PE headers: supported
machine type, executable rather than DLL characteristics, coherent optional
header, GUI/console subsystem and section bounds. Inspection streams SHA-256 in
1 MiB chunks with a 2 GiB executable limit. The binding records the checksum
and file identity, size and modification time. Launch repeats this inspection
and requires an exact match; replacing a binary with identical bytes still
requires explicit selection because its identity changed.

The native picker uses `GetOpenFileNameW` with `FILEMUSTEXIST`, `PATHMUSTEXIST`,
`NOCHANGEDIR`, an EXE filter and no shortcut dereferencing. Its title and filter
are language neutral; Windows supplies the localized native controls.

Before queueing a new selection or reading an import directory, the host calls
`picker.capture_context()`. This returns an immutable native browser identity
or `None`, kept only in memory. The worker calls the single picker contract
`picker(initial_directory=directory, context=context)`; it never recaptures a
different foreground window after filesystem I/O. Browser identity is based on
the actual foreground root HWND, PID, interactive Windows session and Chromium/
Firefox native window class, including Electron's in-app browser. No window
handle, title, process name or path comes from a browser request.

When that same browser is still foreground, it becomes the dialog's native
owner, keeping the picker above it even if Windows denies a foreground request.
The hook raises only this process's dialog at initialization and `CDN_INITDONE`.
It uses neither TOPMOST nor input-thread attachment, and does not steal focus
after the user switches applications. Shutdown cancels only the owned native
dialog. Windows foreground restrictions still apply to activation.

The optional `initial_directory(actor_id, project_id)` callback is wired to
`GameAssetProjects.launch_directory`. On the first selection it supplies the
original installation root from a ready, project-bound local library import,
after validating the private source evidence and local no-reparse directory.
On later selections, the shared remembered game root takes precedence. A nested
EXE such as `bin/x64/game.exe` retains a containing game root rather than moving
application destinations into the binary directory.
A missing or invalid directory falls back to the next candidate or the native
default; authorization revocation still prevents opening the picker. Browser
uploads, ZIP files and portable project imports do not expose an absolute source
path and cannot provide this hint. The project storage folder is never used as
an invented game installation directory.

For a valid hint, the picker seeds `lpstrFile` with the absolute directory plus
`*.exe` and leaves `lpstrInitialDir` unset. This documented priority avoids the
Windows 7+ common-dialog MRU rule reopening another project's last folder.
The directory is revalidated just before the native call. It remains a browsing
hint, never an automatically selected executable or a launch grant.

Process creation uses `[absolute_executable]`, explicit
`executable=absolute_executable`, `shell=False`, its parent as `cwd`, closed
inherited handles and no additional arguments. Standard streams are detached.
An environment allowlist keeps ordinary Windows system/user directories and
runtime variables. Arbitrary vendor API keys, `SCRIPTNEKO_*`, Python injection
variables and custom credentials are not inherited. Games are deliberately not
registered with the server's owned-child termination list.

The initial feature does not provide launch arguments, elevation, store URI
launching, process supervision or automatic executable discovery. Selecting a
binary is an explicit local administrator decision, not a malware verdict; its
normal DLL/plugin loading remains the game's own execution behavior.

## Focused verification

`tests/test_local_game_launcher.py` uses synthetic PE files and fake picker and
launcher ports. Its cases cover explicit selection, cancellation, actor and
project ownership, revocation, changed hashes and identities, restart recovery,
idempotency, queue/history limits, SSE revisions, scheduler/database failures,
shutdown and environment/argument isolation. A Windows-specific case obtains a
real native read lease over a synthetic file and confirms that writing,
renaming the EXE and renaming its parent are denied until the lease closes.
The test never executes that synthetic file. One separate Windows loader case
copies the system `where.exe` utility into a disposable directory and starts
only that copy without arguments or a visible console while retaining the
read lease. This verifies that the lease permits CreateProcess, in addition to
rejecting writes and replacement. Eight existing local-library path cases also
pass with the extended read-only primitive.

No automated test opens the native picker or executes an installed game.
Browser and HTTP tests use injected host ports as well.

Primary platform references:

- [CreateProcessW](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessw)
- [OPENFILENAMEW](https://learn.microsoft.com/en-us/windows/win32/api/commdlg/ns-commdlg-openfilenamew)
- [Owned window ordering](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features)
- [SetForegroundWindow restrictions](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setforegroundwindow)
- [CDN_INITDONE](https://learn.microsoft.com/en-us/windows/win32/dlgbox/cdn-initdone)

## Editor integration and verification

The Neko editor shows the launch menu next to **Apply translation** for
administrators. Opening the menu performs a read only. **Choose EXE** starts a
native selection operation; **Run** is a separate command. The menu also permits
changing or forgetting the saved executable. Engine import support is not a
prerequisite for launching a manually configured project.

`static/editor-game-launch.js` uses the existing browser account/project scope
to save the pending operation ID, kind and exact non-private command fields in
session storage before a POST. Launch intent includes the displayed installation
revision; no path or executable bytes are stored in the browser.
If that write fails, it refuses to send the command. A reload or lost response
is reconciled with GET of the same operation. If GET confirms that no receipt
exists, an explicit **Retry original command** click may resubmit the identical
ID and immutable intent. There is no automatic resubmission. Definite
4xx command rejections retire the pending ID; network failures and ambiguous
server errors retain it for **Check result**. Native progress uses SSE only while
the operation is active, with no periodic idle refresh. A terminal `uncertain`
receipt warns the user to check the game window before another explicit launch.

The launch action is disabled while the application controller reports that it
is applying translations. Host leases also serialize overlapping installations
across projects and accounts, including queued launches. This coordinates the editor's actions; it
does not prevent games or external mod tools being started independently. The
existing application menu still requires closing the game before replacing files.

The frontend has a strict checked-JavaScript boundary in
`docs/editor-game-launch.d.ts`. Its required controls are published in Theme DOM
API 2, share Neko's existing game-action menu styling, and use separate English
and Polish locale messages with the normal English fallback for other catalogs.
Desktop menus close on an outside click or Escape. Tablet/mobile controls fit the
existing project-tools sheet and retain 44 px interactive targets.

Focused verification:

```text
python -m unittest discover -s tests -p test_local_game_launcher.py
python -m unittest discover -s tests -p test_game_native_picker.py
python -m unittest discover -s tests -p test_game_launch_directory.py
python -m unittest discover -s tests -p test_game_launch_http.py
pnpm test:game:launch:ui
pnpm test:types
```

Browser tests cover explicit selection/start, saved binding changes, cancellation,
storage denial, remote and non-admin access, SSE, interrupted acknowledgements,
reload recovery and definite command rejection without a stuck pending action.
Geometry and hit testing cover EN 1366/900/390 px in both themes and PL 1170/390 px.
An existing real-OPFS application test also checks the shared styles and streamed
application with backup on synthetic archive bytes. All native picker operations
in browser and HTTP tests are injected; no installed game is launched or written.
